from __future__ import annotations

from typing import Any, Callable

from . import resource_costs, typed_reactions
from .fight_setup import SOURCE as SETUP
from .gate2_engine import Gate2Engine
from .history_feed import note
from .gate2_runtime_content import ACTIONS, AN, BAI, LING
from .gate2_runtime_models import ActionIntent, CandidateKind, Position, ReactionDecision
from .read_queries import candidate_pass

ReactionProvider = Callable[[dict[str, Any]], tuple[ReactionDecision | None, dict[str, Any] | None]]


class Gate4ControllerEngine(Gate2Engine):
    """Gate 2 mechanics with a controller-owned checkpoint reaction seam.

    No Gate 2 mutation or legality code is replaced. Scripted embedded reactions
    remain authoritative when present. A configured provider is consulted only
    when the accepted ActionIntent did not embed the exact reaction decision.
    """

    turn_start_via_events = True
    # _generate_legal_candidates below applies candidate_allowed itself, with
    # availability journaling; the base pass must not run it a second time.
    applies_plugin_candidate_vetoes = False

    def __init__(self, *args, **kwargs):
        self._gate4_reaction_provider: ReactionProvider | None = None
        self._gate4_reaction_cache: dict[tuple[str, str, str], ReactionDecision | None] = {}
        self.gate4_reaction_decision_records: list[dict[str, Any]] = []
        self._gate4_pending_damage: int | None = None
        self._gate4_damaged_target_id: str | None = None
        super().__init__(*args, **kwargs)

    # Walls raised in the fight (owner 2026-09-27, combat/zones.py sync_walls): the grid follows the fight's zones. A
    # zone can end inside the engine (a broken Concentration), so the grid is brought up to date whenever a zone ends
    # and before the moves are listed (a clone or a reloaded fight starts from the map's own grid).
    def _append_event(self, event_type: str, *args: Any, **kwargs: Any) -> Any:
        result = super()._append_event(event_type, *args, **kwargs)
        from .effect_endings import is_ending_event
        depth = getattr(self, "_ext_event_depth", 0)
        suppressed = depth == 0 and getattr(self, "_ext_in_event", False)
        if is_ending_event(self, result):
            pass  # Gate2 delivered every ending subscriber, including nested endings.
        elif not suppressed and depth < 8:
            # The engine's event observers (combat/ext modules): every event, and turn boundaries.
            if depth == 0:
                self._ext_event_limit_logged = False
            self._ext_event_depth = depth + 1
            self._ext_in_event = True
            try:
                observe_event(self, event_type, {**kwargs, "source_definition_id": result.source_definition_id,
                                                 "originating_event": result}, nested=depth > 0)
                actor = self.state.actors.get(kwargs.get("actor_id") or "")
                if depth == 0 and actor is not None and event_type == "TURN_STARTED":
                    turn_started(self, actor)
                elif depth == 0 and actor is not None and event_type == "TURN_ENDED":
                    turn_ended(self, actor)
            finally:
                self._ext_event_depth = depth
                self._ext_in_event = depth > 0
        elif not suppressed and not getattr(self, "_ext_event_limit_logged", False):
            self._ext_event_limit_logged = True
            super()._append_event("GM_RIDER", result.source_definition_id, actor_id=result.actor_id,
                                 target_ids=result.target_ids,
                                 payload={"rider": "Nested event delivery stopped at depth 8.", "depth_limit": 8})
        if event_type == "RESOURCE_GAINED" and (kwargs.get("payload") or {}).get("resource_id") == "resource:named.black_vein_strain":
            from . import unmaking  # Ruin Backlash at 6 Black Vein Strain (owner 2026-09-28)

            actor = self.state.actors.get(kwargs.get("actor_id") or "")
            if actor is not None:
                unmaking.after_strain_gained(self, actor, str(args[0]) if args else "strain")
        if event_type == "CONDITION_REMOVED" and (kwargs.get("payload") or {}).get("condition_id") == "condition:typed.ruin_channel" \
                and (kwargs.get("payload") or {}).get("checkpoint"):
            from . import unmaking  # a Ruin Channel that ends unspent costs PB self-damage

            actor = self.state.actors.get(kwargs.get("actor_id") or "")
            if actor is not None:
                unmaking.channel_fizzled(self, actor, int(actor.turn_flags.get("ruin_channel_round_pb") or 2))
        if event_type in ("DAMAGE_COMMITTED", "TURN_ENDED"):
            from . import pressure  # Foundation resources: Golden Sea Pulse (owner 2026-09-28)

            if event_type == "DAMAGE_COMMITTED" and self.events:
                pressure.after_damage(self, result)
                if self.__dict__.get("_typed_after_commit"):
                    from .typed_reactions import flush_after_commit

                    for target_id in result.target_ids or ():
                        flush_after_commit(self, target_id)  # a hold-at-1-HP reaction's Temporary HP, after the hit
            elif event_type == "TURN_ENDED" and (kwargs.get("actor_id") or "") in self.state.actors:
                pressure.on_turn_ended(self, self.state.actors[kwargs["actor_id"]])
                from . import stances

                stances.on_turn_ended(self, self.state.actors[kwargs["actor_id"]])  # the Second Ruin Form's Strain
        # Zone and summon aftermath is part of the native ending checkpoint.
        from .paid_relocation import observe_falls
        observe_falls(self)
        return result

    def legal_candidates(self):
        # A pure enumeration owns transient extension/query indexes. Execution
        # and each later menu always get a fresh scope, including direct callers.
        with candidate_pass(self):
            return self._generate_legal_candidates()

    def action_candidates_for_sources(self, sources):
        """Fresh legal action options for a chooser; no moves, ranking or state projection.

        Uses the same native generation and vetoes as the complete menu. Sources
        narrow discovery only; ownership, loadouts, costs and targets still apply.
        """
        from .placement_menu import exhaustive
        with candidate_pass(self), exhaustive():
            return self._generate_legal_candidates(sources=frozenset(sources))

    def _generate_legal_candidates(self, intent=None, *, sources=None):
        """Apply the native loadout/terrain/veto rules to fresh targeted queries."""
        from .action_legality import vetoed

        from . import loadout
        from .zones import breachable, sync_walls

        sync_walls(self)
        # Only the augment combination each fighter has chosen (combat/loadout.py): the others stay out of the list the
        # engine builds, so many augments don't multiply the squares an area ability is offered at.
        narrowed = {}
        from .action_legality import deny, plugin_denial
        for actor in self.state.actors.values():
            drop = loadout.hidden(self, actor)
            if drop:
                for source in drop:
                    deny(source, 'LOADOUT', 'This version is not in your chosen set of ability improvements; use the selected version or change your selection.')
                narrowed[actor.entity_id] = actor.action_ids
                actor.action_ids = tuple(action_id for action_id in actor.action_ids if action_id not in drop)
        from . import motion

        try:
            with motion.terrain_for(self, self.state.actors.get(self.state.current_actor_id or "")):  # Unimpeded Positioning
                out = super()._generate_legal_candidates(intent, sources=sources)
        finally:
            for actor_id, action_ids in narrowed.items():
                self.state.actors[actor_id].action_ids = action_ids
        # "Force through the wall" / "Work the Puzzle Wall" only beside a wall the fighter may try; "Drop" what it holds,
        # "Pick up" what it dropped within 5 feet (combat/carry.py).
        # Hide only when no enemy can see it; Search only while an enemy is hidden (combat/stealth.py); a talent choice for
        # an area only when it can pay for it (combat/zones.py _shaped).
        # Ask each action's actor-and-ability vetoes once and pass the answer
        # through the same per-row predicate the click check uses.
        from .action_legality import action_vetoed
        keep = []
        checked = None
        blocked = False
        for candidate in out:
            key = (candidate.actor_id, candidate.source_definition_id)
            if key != checked:
                checked = key
                owner = self.state.actors.get(candidate.actor_id)
                blocked = action_vetoed(self, owner, self.action_catalog.get(candidate.source_definition_id)) if owner is not None else False
            if self._candidate_survives_gate4_filters(candidate, action_blocked=blocked):
                keep.append(candidate)
        from .destination_labels import distinguish_teleport_heights
        return distinguish_teleport_heights(keep)

    def _candidate_survives_gate4_filters(self, candidate, *, action_blocked=None) -> bool:
        """Whether one generated row survives this engine's post-generation filters.

        This is the one per-row predicate behind the full menu
        (``_generate_legal_candidates`` above) and the single-candidate click
        check (``candidate_for_click``): the plug-in vetoes (combat/action_legality.vetoed,
        which includes the ``supports_grips`` hand gates) plus the hide/search,
        shape-payment, wall and item-carry refusals. Each test reads only this
        row, the actor it belongs to and the unchanged state, in the same order
        and with the same refusal recordings as the menu loop. Lazy discovery
        headers (``lazy_action``) are not issued choices and always survive;
        placement roots (``placement_picker``) skip the veto pass exactly as
        the menu loop skips it. Loadout narrowing happened before generation
        and is not re-applied here: a row this engine generated already
        reflects it. ``action_blocked`` is the menu loop's once-per-action
        ``action_vetoed`` answer for this row's actor and source; the click
        check omits it and ``vetoed`` asks every rule for that one row.
        """
        from .action_legality import deny, plugin_denial, vetoed
        from . import carry, stealth
        from .zones import breachable

        if candidate.metadata.get('lazy_action'):
            # An action header has no selected target/origin. Candidate
            # vetoes run on its exact native expansion, never this offer.
            return True
        # The engine rules that narrow what a fighter may do now (combat/action_legality.vetoed).
        if not candidate.metadata.get('placement_picker') and (actor_ := self.state.actors.get(candidate.actor_id)) is not None and \
                vetoed(self, actor_, candidate, self.action_catalog.get(candidate.source_definition_id), action_blocked=action_blocked):
            plugin_denial('candidate_unavailability', self, actor_, self.action_catalog.get(candidate.source_definition_id), candidate, stage=2)
            return False
        parameters = getattr(self.action_catalog.get(candidate.source_definition_id), "parameters", None) or {}
        wanted, item, sneak, shape = (parameters.get("requires_wall"), parameters.get("item_action"), parameters.get("stealth"),
                                      parameters.get("shape_costs"))
        actor = self.state.actors.get(candidate.actor_id) if (wanted or item or sneak or shape) else None
        if sneak == "hide" and (actor is None or not stealth.can_hide(self, actor, parameters.get("hide_inside"))):
            deny(candidate.source_definition_id, 'HIDE', 'You cannot hide here while an enemy can see you.', stage=2)
            return False
        if sneak == "search" and (actor is None or not stealth.can_search(self, actor)):
            deny(candidate.source_definition_id, 'SEARCH', 'There is no hidden enemy you can search for now.', stage=2)
            return False
        if shape and (actor is None or any(actor.resources.get(resource, 0) < int(amount) for resource, amount in shape.items())):
            from .action_legality import cannot_pay
            if actor is not None:
                cannot_pay(self, actor, candidate.source_definition_id, shape, stage=2)
            return False
        if wanted and (actor is None or breachable(self, actor, wanted) is None):
            deny(candidate.source_definition_id, 'WALL', 'There is no suitable wall within reach to work on.', stage=2)
            return False
        if item == "drop" and (actor is None or not carry.can_drop(self, actor, parameters.get("item_key"))):
            deny(candidate.source_definition_id, 'DROP', 'You cannot drop worn armour or items you are not carrying.', stage=2)
            return False
        if item == "pickup" and (actor is None or not carry.can_pick_up(self, actor, parameters.get("item_key"))):
            deny(candidate.source_definition_id, 'PICKUP', 'This item is not available for you to pick up here.', stage=2)
            return False
        return True

    def candidate_for_click(self, candidate_id: str, *, decision_id: str | None = None,
                            state_version: int | None = None, actor_id: str | None = None,
                            target_ids: tuple[str, ...] | None = None,
                            destination: Any = None):
        """The one generated row for a clicked candidate id, or None when it is not legal now.

        The click-time twin of ``candidates_for_intent``'s per-intent binding,
        sharing its narrowing order. Generation is pruned first by the
        intent's own identity hints (targetless rows, the pending and setup
        lists), then by placement roots for the sources whose identity
        matches, then movement endpoints, then one non-CELL source at a time
        with concrete rows and an early exit, and finally exact-cell identity
        binding for concrete CELL rows (composed actions, expanded cells,
        legacy exact-cell ids). Every pass runs through
        ``_generate_legal_candidates`` (with ``lazy_menu.query(False)`` and,
        for concrete rows, ``placement_menu.exhaustive()``), so an outer
        ``placement_menu.query()`` or lazy-menu scope can never hide concrete
        rows and every row found has survived the same post-generation filters
        the full menu applies (``_candidate_survives_gate4_filters``); the
        direct movement pass applies that predicate itself. The row must also
        match the quoted decision, state version, actor, targets and
        destination exactly when the caller quotes them. Native endpoint MOVE
        ids omit the path; the caller keeps its route rules.
        """
        from . import lazy_menu, loadout, motion, movement_menu, placement_menu
        from .gate2_runtime_models import ActionIntent

        def matches(row) -> bool:
            return (row.candidate_id == candidate_id
                    and (decision_id is None or row.decision_id == decision_id)
                    and (state_version is None or row.state_version == state_version)
                    and (actor_id is None or row.actor_id == actor_id)
                    and (target_ids is None or tuple(row.target_ids) == tuple(target_ids))
                    and (destination is None or row.destination == destination))

        actor = self.deciding_actor()
        if actor is None:
            return None
        if ((decision_id is not None and decision_id != self.decision_id(actor))
                or (state_version is not None and state_version != self.state.state_version)
                or (actor_id is not None and actor_id != actor.entity_id)):
            return None
        hint = ActionIntent(intent_id='intent:click', candidate_id=candidate_id,
                            decision_id=decision_id or '', state_version=state_version or 0,
                            actor_id=actor_id or actor.entity_id, target_ids=tuple(target_ids or ()),
                            destination=destination)
        with candidate_pass(self), lazy_menu.query(False):
            # Identity-pruned generation: targetless rows and the whole pending
            # or setup list (those generators ignore the hint, as in
            # candidates_for_intent).
            for row in self._generate_legal_candidates(hint):
                if matches(row):
                    return row
            if (self.state.setup_tasks or self.state.pending_resolution is not None
                    or not actor.active or actor.life_state in ("DYING", "STABLE")):
                return None
            # Placement roots bind through their source, under the placeholder query.
            for row in self._placement_root_candidates(hint, actor, accept=matches):
                return row
            # Movement endpoints: the clicked destination is not quoted on this
            # path, so the reachable endpoints are the rows to match against.
            with motion.terrain_for(self, self.state.actors.get(self.state.current_actor_id or "")), \
                    movement_menu.suspend():
                move_rows = self._movement_candidates(actor, intent=hint if destination is not None else None)
            for row in move_rows:
                if matches(row) and self._candidate_survives_gate4_filters(row):
                    return row
            from .typed_executor import condition_rules
            if any(row.get("no_actions") for row in condition_rules(actor)):
                return None
            hidden = loadout.hidden(self, actor)
            own = set(actor.action_ids)
            sources = [s for s in self.action_sources(actor) if not (s in hidden and s in own)]
            non_cell = [s for s in sources if self.action_catalog[s].target_kind != 'CELL']
            cell = [s for s in sources if self.action_catalog[s].target_kind == 'CELL']
            # One source at a time, concrete rows, stopping at the hit.
            # Exhaustive so an outer placement_menu.query() never collapses a
            # concrete row into a placeholder; non-CELL sources run first so
            # clicks on attacks, self-actions and system actions never scan a
            # map grid.
            with placement_menu.exhaustive():
                for source in non_cell:
                    for row in self._generate_legal_candidates(sources=frozenset((source,))):
                        if matches(row):
                            return row
            if cell and candidate_id.startswith('candidate:') and (target_ids is None or tuple(target_ids) == ()):
                return self._cell_candidate_for_click(actor, cell, hint, matches)
        return None

    def _cell_candidate_for_click(self, actor, sources, hint, matches):
        """Bind one concrete CELL candidate by its identity hash, then validate that square natively.

        A table click carries ``candidate_id`` without a destination, so Step 1's
        intent hint cannot match a concrete CELL row (composed actions, expanded
        cells, or legacy exact-cell ids). Matching the pure identity hash over
        each in-range cell locates the single ``(source, destination)`` pair
        without running area geometry, sight or vetoes across the rest of the
        map; that one square then runs through ``_generate_legal_candidates``
        under ``placement_menu.exhaustive()``. Wall actions whose tactical AI
        metadata ranks squares against each other regenerate that single wall
        source exhaustively instead.
        """
        from . import placement_menu
        from .canonical import canonical_sha256
        from .gate2_runtime_models import EconomyKind
        from .target_knowledge import actors_for

        digest = hint.candidate_id.removeprefix('candidate:')
        levels = None
        width, height = self.grid.width, self.grid.height
        square_ft = self.grid.square_size_ft
        matched = None
        for source in sources:
            action = self.action_catalog[source]
            if action.economy == EconomyKind.REACTION:
                continue
            if action.economy == EconomyKind.ACTION and not actor.action_available:
                continue
            if action.economy == EconomyKind.BONUS_ACTION and not actor.bonus_action_available:
                continue
            kind = CandidateKind.ACTION if action.economy == EconomyKind.ACTION else CandidateKind.BONUS_ACTION
            any_cell = action.resolution_kind == 'TYPED' and bool((action.parameters or {}).get('any_cell'))
            reach = max(0, int(action.range_ft or 0) // square_ft)
            for _ in self._origin_scopes(actor, action):
                if any_cell:
                    fp = self._actor_cells(actor)
                    xs = range(max(0, min(p[0] for p in fp) - reach), min(width, max(p[0] for p in fp) + reach + 1))
                    ys = range(max(0, min(p[1] for p in fp) - reach), min(height, max(p[1] for p in fp) + reach + 1))
                    zs = (0,)
                else:
                    if levels is None:
                        levels = sorted({0, actor.position.z} | {other.position.z for other in actors_for(self, actor)})
                    volume = self._effect_volume(actor)
                    xs = range(max(0, min(p[0] for p in volume) - reach), min(width, max(p[0] for p in volume) + reach + 1))
                    ys = range(max(0, min(p[1] for p in volume) - reach), min(height, max(p[1] for p in volume) + reach + 1))
                    zs = levels
                identity = self._candidate_identity(kind, actor, source, (), None)
                for z in zs:
                    for y in ys:
                        for x in xs:
                            identity['destination'] = {'x': x, 'y': y, 'z': z} if z else {'x': x, 'y': y}
                            if canonical_sha256(identity)[:24] == digest:
                                matched = (source, action, Position(x=x, y=y, z=z))
                                break
                        if matched is not None:
                            break
                    if matched is not None:
                        break
                if matched is not None:
                    break
            if matched is not None:
                break
        if matched is None:
            return None
        source, action, pos = matched
        is_wall = (action.resolution_kind == 'TYPED'
                   and bool((((action.parameters or {}).get('typed') or {}).get('zone_spec') or {}).get('wall')))
        with placement_menu.exhaustive():
            if is_wall:
                rows = self._generate_legal_candidates(sources=frozenset((source,)))
            else:
                cell_hint = hint.model_copy(update={'destination': pos})
                rows = self._generate_legal_candidates(cell_hint, sources=frozenset((source,)))
        for row in rows:
            if matches(row):
                return row
        return None

    def _effective_speed(self, actor):
        from .speed_contributions import effective_speed

        return effective_speed(self, actor)

    def _attack_mode(self, actor, target, *, removed=None, provenance=None, contributions=None, chosen_modes=(), ranged=None, reasons=None):
        # Senses (combat/senses.py, docket 2026-09-28): a Hidden or Invisible creature's Advantage and Disadvantage do not
        # count against a creature that sees it with Blindsight or Truesight, nor a Blinded creature's toward one its
        # Blindsight reaches. Pass a pure projection; visibility reads the real state.
        from . import senses

        masked = senses.masked_conditions(self, actor, target) if (actor.conditions or target.conditions) else {}
        return super()._attack_mode(actor, target, masked=masked, removed=removed, provenance=provenance, contributions=contributions, chosen_modes=chosen_modes, ranged=ranged, reasons=reasons)

    def _grant_temp_hp(self, target, *args, **kwargs):
        if any(c.condition_id == "condition:typed.no_temp_hp" for c in target.conditions.values()):
            return None  # Empty Vitality, Nullifying Strike (owner 2026-09-28)
        return super()._grant_temp_hp(target, *args, **kwargs)

    def _ac_modifier(self, target):
        # Always-on Armor Class from a character's passives (owner 2026-09-28): Body Conditioning's +1 while holding Martial
        # Focus; armour-bound ones (Mountain-Pattern Shell, Tempered Flesh) are filtered when the character is compiled.
        from . import typed_reactions

        bonus = 0
        for row in typed_reactions._rows(self, target.entity_id, "defense"):
            if row.get("kind") == "ac" and (not row.get("martial_focus") or target.resources.get("resource:core.martial_focus", 0) >= 1):
                bonus += int(row.get("amount") or 0)
        from .item_uses import refinement_ac
        from . import condition_text
        from . import armour, attack_provenance
        from . import concentration
        from . import penalty_instances
        from . import zones
        from . import typed_executor
        from . import summons

        return super()._ac_modifier(target) + bonus + sum(int(value or 0) for value in (
            condition_text.ac(self, target), armour.guard_broken_armor_class(self, target),
            refinement_ac(self, target), penalty_instances.armor_class(self, target),
            armour.shield_ac_take_back(self, target)))

    def _resolve_leave_reach(self, mover, previous, nxt, intent, *, ignore_oa_from=()):
        from . import motion
        motion.leaving_reach(self, mover, previous, nxt)  # Current Between Steps
        return super()._resolve_leave_reach(mover, previous, nxt, intent, ignore_oa_from=ignore_oa_from)

    def _raw_cover_bonus_actor_to_actor(self, actor, target):
        # Three-Quarters Cover (docket 2026-09-28): a line through a Dune Wall or Wind Wall gives +5, not the grid's +2
        # (combat/zones.py sync_walls); the attacker still takes its best clear line. An aura may give cover of its own
        # (Yokozuna Presence: an ally's body in the way; combat/terrain_materials.aura_cover); the best cover counts.
        bonus = super()._raw_cover_bonus_actor_to_actor(actor, target)
        deep = self.__dict__.get("_cover_three_quarters")
        if bonus and deep:
            from .shot_geometry import source_cells
            from .effect_cover import terrain_bonus
            cells = self._actor_volume if actor.position.z or target.position.z or self.grid.finite_heights else self._actor_cells
            bonus = terrain_bonus(self, source_cells(self, actor, target), cells(target), deep=True)
        from .terrain_materials import aura_cover

        aura = aura_cover(self, actor, target)
        return bonus if aura is None else max(bonus, int(aura))

    def _action_candidates(self, actor, action, *, intent=None):
        from . import lazy_menu, motion
        if (intent is None and lazy_menu.active(self)
                and not (action.resolution_kind == 'TYPED' and action.target_kind == 'CELL'
                         and (action.parameters or {}).get('any_cell'))):
            return super()._action_candidates(actor, action)
        if action.resolution_kind == "TYPED" and action.target_kind == "CELL" and (action.parameters or {}).get("any_cell"):
            return self._any_cell_candidates(actor, action, intent=intent)
        # Teleport uses the native self candidate as a template. CELL wall
        # queries can score one explicit placement without rebuilding a menu.
        typed = (action.parameters or {}).get('typed') or {}
        from .typed_executor import teleport_reach
        fallback = intent is not None and (
            action.resolution_kind == 'TYPED' and teleport_reach(self, actor, action) is not None)
        if fallback and intent is not None:
            from .action_geometry import activate, origins
            with activate(self, actor, action.source_definition_id, None):
                choices = [None, *origins(self, actor, action)]
            matches = False
            for origin in choices:
                with activate(self, actor, action.source_definition_id, origin):
                    matches |= any(self._identity_matches(intent, kind, actor, action.source_definition_id)
                                   for kind in (CandidateKind.ACTION, CandidateKind.BONUS_ACTION))
            if not matches:
                return []
        out = super()._action_candidates(actor, action, intent=None if fallback else intent)
        if out and action.resolution_kind == "TYPED" and ((action.parameters or {}).get("typed") or {}).get("zone_spec", {}).get("wall"):
            from . import effect_cover as docket_walls

            out = docket_walls.tactical(self, actor, action, out)  # where the built-in AI would raise a wall (docket 2026-09-28)
        reach = teleport_reach(self, actor, action) if out and action.resolution_kind == "TYPED" else None
        if reach is None:
            return out
        # A self-teleport (owner 2026-09-28, Empty Step) is aimed at an unoccupied square the user can see within reach.
        base = out[0]
        from .candidate_knowledge import active as knowledge_query
        if knowledge_query(self):
            # AI uses the same legal landings as the player's picker. Keep the
            # historical enumeration below for canonical/save-bound menus.
            # landings(), not destinations(): this method's caller applies candidate_allowed once to each offer below.
            from .paid_relocation import anchor_denial, landing_cells, landings, teleport_requirement, self_teleport_action
            if not self_teleport_action(action):
                return []  # Shared placement flags are not self teleports.
            from .zones import hazard_test
            cells = landings(self, actor, reach, action=action,
                                 where=teleport_requirement(action.parameters.get('typed') or {}))
            if not cells and landing_cells(self, actor, action) is not None:
                return anchor_denial(self, actor, action, base)
            hazard = hazard_test(self, actor, movement_mode="teleport")
            return [self._candidate(base.kind, actor, action.source_definition_id,
                                    f'{action.display_name} to {pos.x},{pos.y}',
                                    target_ids=(actor.entity_id,), destination=pos, option_ids=base.option_ids,
                                    metadata={'expected_damage': 0, 'teleport': True,
                                              **({'hazard_exposure': True} if hazard and hazard(pos) else {})}) for pos in cells]

        typed_ = (action.parameters or {}).get("typed") or {}
        where = typed_.get("teleport_where") or next((row.get("where") for row in typed_.get("effects") or []
                                                      if isinstance(row, dict) and row.get("type") == "teleport" and row.get("where")), None)
        if where == "darkness" and not motion.obscured(self, actor):
            from .action_legality import deny
            return deny(action.source_definition_id, 'DARKNESS', 'You must be standing in darkness to use this movement.')
        from .candidate_knowledge import active as observed_query
        occupied = self._occupied_volumes_except(actor.entity_id, observed=observed_query(self))
        footprint = self._footprint(actor)
        # Height-aware (owner 2026-10-13, A2R23): on a finite-height map this
        # loop ADDS the elevated standing levels to the legal destinations, not
        # only the ground floor. They are the same real landings the shared
        # picker (combat/paid_relocation.destinations) offers, so a
        # save-bound or canonical menu gains those elevated choices too.
        # Never drop a level to make the list shorter (no truncation rule).
        levels = range(self.grid.altitude_ceiling_z + 1) if self.grid.finite_heights else (0,)
        from .falling import can_stand
        from .paid_relocation import anchor_denial, landing_cells
        anchors = landing_cells(self, actor, action)
        if anchors is None:
            spots = ((x, y, z) for z in levels for y in range(self.grid.height) for x in range(self.grid.width))
        else:  # a printed anchor rule: walk only its cells, in the same (z, y, x) order
            spots = sorted((c for c in anchors if c[2] in levels and 0 <= c[1] < self.grid.height and 0 <= c[0] < self.grid.width),
                           key=lambda c: (c[2], c[1], c[0]))
        squares = []
        for x, y, z in spots:
            pos = Position(x=x, y=y, z=z)
            if (pos == actor.position or self._distance_actor_to_cell(actor, pos) > reach
                    or not self.grid.volume_legal(pos, footprint=footprint, occupied_cells=occupied)
                    or not can_stand(self, actor, pos)
                    or (where == "darkness" and not motion.obscured_at(self, pos))):
                continue
            if not self._line_of_sight_actor_to_cell(actor, pos):
                continue
            squares.append(self._candidate(base.kind, actor, action.source_definition_id, f"{action.display_name} to {x},{y}",
                                           target_ids=(actor.entity_id,), destination=pos, option_ids=base.option_ids,
                                           metadata={"expected_damage": 0, "teleport": True}))
        if not squares and anchors is not None:
            return anchor_denial(self, actor, action, base)
        if not squares:
            from .action_legality import deny
            return deny(action.source_definition_id, 'TELEPORT_DESTINATION', 'There is no unoccupied destination within range that meets this movement’s destination rules.')
        return squares

    def _any_cell_candidates(self, actor, action, *, intent=None):
        """A typed ability aimed at any square in range and sight, creature or not (Rolling Blackout moves a Darkness
        there); a plug-in narrows the squares (combat/ext candidate_allowed)."""
        from . import lazy_menu
        from .gate2_runtime_models import CandidateKind, EconomyKind

        from .action_legality import deny, cannot_pay
        if action.economy == EconomyKind.ACTION and not actor.action_available:
            return deny(action.source_definition_id, 'ACTION', 'Your action has already been used this turn.')
        if action.economy == EconomyKind.BONUS_ACTION and not actor.bonus_action_available:
            return deny(action.source_definition_id, 'BONUS_ACTION', 'Your Bonus Action has already been used this turn.')
        if not self._can_pay(actor, action.costs):
            totals = {}
            for rid, amount in action.costs:
                totals[rid] = totals.get(rid, 0) + amount
            cannot_pay(self, actor, action.source_definition_id, totals)
            return []
        kind = CandidateKind.ACTION if action.economy == EconomyKind.ACTION else CandidateKind.BONUS_ACTION
        if intent is None and lazy_menu.active(self):
            return [lazy_menu.header(self, actor, action, kind)]
        from .candidate_knowledge import aim_allowed
        out = []
        from .placement_menu import axes
        xs, ys, _ = axes(self.grid, intent, (0,))
        for y in ys:
            for x in xs:
                pos = Position(x=x, y=y)
                if intent is not None and (pos != intent.destination or not self._identity_matches(intent, kind, actor, action.source_definition_id)):
                    continue
                if self._distance_actor_to_cell(actor, pos) <= int(action.range_ft or 0) and self._line_of_sight_actor_to_cell(actor, pos):
                    if not aim_allowed(self, actor, pos):
                        continue
                    # Non-area cell actions may opt out of the AI-only empty-area marker.
                    metadata = ({"expected_damage": 0, "hostiles_in_area": 0, "empty_area": True}
                                if action.parameters.get("ai_empty_area_filter", True) else {})
                    out.append(self._candidate(kind, actor, action.source_definition_id, f"{action.display_name} at {x},{y}", destination=pos,
                                               metadata=metadata))
                    from .placement_menu import representative
                    root = representative(self, actor, action, out[-1], intent=intent)
                    if root is not None:
                        return [root]
        return out

    def set_reaction_provider(self, provider: ReactionProvider | None) -> None:
        self._gate4_reaction_provider = provider

    def execute_intent(self, intent: ActionIntent) -> None:
        from . import motion
        self._gate4_reaction_cache = {}
        self.gate4_reaction_decision_records = []

        try:
            with motion.terrain_for(self, self.state.actors.get(intent.actor_id)):
                super().execute_intent(intent)
        finally:
            self._gate4_pending_damage = None
            self._gate4_damaged_target_id = None

    def _reaction_decision(
        self,
        intent: ActionIntent,
        checkpoint: str,
        reactor_id: str,
        reaction_id: str,
        *, context: dict | None = None,
    ) -> ReactionDecision | None:
        from .choice_checkpoints import dynamic_choice

        # Carry the active event receipt into extension choices opened by a
        # reaction consent call, just as the ordinary reaction provider does.
        dynamic_context = context
        trigger = getattr(self, "_reaction_trigger", None)
        if dynamic_context is None and isinstance(trigger, dict) and checkpoint.split("@", 1)[0] in (
                trigger.get("checkpoint"), "TYPED:" + str(trigger.get("checkpoint") or "")):
            dynamic_context = {key: value for key, value in trigger.items() if key != "checkpoint"}
        handled, decision = dynamic_choice(self, intent, checkpoint, reactor_id, reaction_id, dynamic_context)
        if handled:
            return decision
        embedded = super()._reaction_decision(intent, checkpoint, reactor_id, reaction_id)
        if embedded is not None or self._gate4_reaction_provider is None:
            return embedded
        key = (checkpoint, reactor_id, reaction_id)
        if key in self._gate4_reaction_cache:
            return self._gate4_reaction_cache[key]
        target_id = None
        attacker_id = None
        provisional_hit = None
        if self._active_intent is not None:
            attacker_id = self._active_intent.actor_id
            if self._active_intent.target_ids:
                target_id = self._active_intent.target_ids[0]
        if checkpoint == "DAMAGE_APPLICATION":
            target_id = self._gate4_damaged_target_id or target_id
        if checkpoint == "LEAVE_REACH":
            target_id = intent.actor_id
        if checkpoint == "ATTACK_HIT_BEFORE_DAMAGE":
            provisional_hit = True
        spend_options: list[int] = []
        if reaction_id == "reaction:core.stamina_guard":
            reactor = self.state.actors[reactor_id]
            maximum = min(
                reactor.proficiency_bonus,
                reactor.resources.get("resource:an_eui.stamina", 0),
            )
            spend_options = list(range(1, maximum + 1))
        legal_option_ids: list[str] = []
        if reaction_id == "reaction:bai_meizhen.sea_moon_interposition":
            legal_option_ids = ["DIRECT_CONTEST"]
        elif reaction_id == "reaction:bai_meizhen.spirit_intercession":
            legal_option_ids = ["SPEND_QI"]
        request = {
            "checkpoint": checkpoint,
            "reactor_id": reactor_id,
            "reaction_source_id": reaction_id,
            "protected_target_id": target_id,
            "damaged_target_id": target_id if checkpoint == "DAMAGE_APPLICATION" else None,
            "attacking_actor_id": attacker_id,
            "provisional_hit": provisional_hit,
            "pending_damage": self._gate4_pending_damage,
            "legal_reaction_ids": [reaction_id],
            "spend_options": spend_options,
            "legal_option_ids": legal_option_ids,
        }
        from .reaction_trigger import contextual_request
        decision, record = self._gate4_reaction_provider(contextual_request(self, request))
        if decision is not None and (
            decision.checkpoint != checkpoint
            or decision.reactor_id != reactor_id
            or decision.reaction_source_id != reaction_id
        ):
            raise self._intent_error(
                "CONTROLLER_REACTION_CONTEXT_INVALID",
                "The controller returned a reaction for another checkpoint or reactor.",
                intent,
            )
        self._gate4_reaction_cache[key] = decision
        if record is not None:
            self.gate4_reaction_decision_records.append(record)
        return decision


    def _resolve_optional_rider(self, actor, candidate, intent: ActionIntent) -> None:
        # Gate 4 exposes Spark Step to autonomous control. The accepted Gate 2
        # implementation dereferenced a target before entering its targetless
        # Spark Step branch; handle that exact typed rider before delegating.
        if candidate.source_definition_id == "talent:lee_jia.spark_step":
            pending = self.state.pending_resolution
            if pending is None or candidate.source_definition_id not in pending.follow_up_candidates:
                raise self._intent_error(
                    "GATE2_OPTIONAL_RIDER_WINDOW_CLOSED",
                    "The optional rider trigger window is closed.", intent,
                )
            if candidate.destination is None:
                raise self._intent_error(
                    "GATE2_SPARK_STEP_DESTINATION_REQUIRED",
                    "Spark Step requires an offered destination.", intent,
                )
            ignored = intent.option_ids[0] if intent.option_ids else None
            if ignored:
                actor.turn_flags["spark_step_ignore_oa_from"] = ignored
            actor.movement_remaining_ft += candidate.movement_cost_ft
            self._resolve_movement(actor, candidate, intent)
            actor.turn_flags.pop("spark_step_ignore_oa_from", None)
            self._complete_follow_up(candidate.source_definition_id)
            return
        super()._resolve_optional_rider(actor, candidate, intent)

    def _resolve_damage_reaction(
        self,
        target,
        pending: int,
        intent: ActionIntent,
        reaction_depth: int,
    ) -> int:
        self._gate4_pending_damage = pending
        self._gate4_damaged_target_id = target.entity_id
        try:
            return super()._resolve_damage_reaction(target, pending, intent, reaction_depth)
        finally:
            self._gate4_pending_damage = None
            self._gate4_damaged_target_id = None


# Gate 5 empty-menu recovery and its transactional, replayable explanation
# (moved from combat/ext/system_bookkeeping.py, FOLDEXT3).
# Gate 5 uses recovery_candidates for system choices only. The event subscriber
# records provenance after INTENT_ACCEPTED, never while a menu is being listed.
# No ability is singled out and ordinary, non-vetoed system choices are inert.
def recovery_candidates(engine: Any) -> tuple[Any, ...]:
    """Copy base setup/End Turn choices with a pure receipt for the empty menu.

    The service calls this only after native filtering returns no choices. Attach
    provenance to transient candidate metadata, not engine state: event acceptance
    changes sequence-based candidate IDs, so attribution must travel with the
    selected pre-state candidate rather than be recomputed inside the transaction.
    """
    from .gate2_engine import Gate2Engine

    recovered = []
    # The base generator itself: Gate2Engine.legal_candidates now delegates to the polymorphic
    # _generate_legal_candidates (f9d871746), whose Gate 4 override applies candidate_allowed -- the very vetoes this
    # recovery exists to survive. Gate 4 opts out of the base pass's vetoes (applies_plugin_candidate_vetoes).
    for candidate in Gate2Engine._generate_legal_candidates(engine):
        if candidate.source_definition_id != SETUP and candidate.kind.value != 'END_TURN':
            continue
        actor = engine.state.actors[candidate.actor_id]
        from .action_legality import vetoing

        vetoes = vetoing(engine, actor, candidate,
                         engine.action_catalog.get(candidate.source_definition_id))
        choice = 'Finish fight setup' if candidate.source_definition_id == SETUP else 'End Turn'
        receipt = {'recovery': 'empty_candidate_menu', 'recovered_source': candidate.source_definition_id,
                   'vetoing_plugins': list(vetoes),
                   'log': f'{choice} was restored for {actor.display_name} because a game rule hid every available choice. '
                          'Only this setup or turn-ending choice was restored; no ability or resource cost was changed.'}
        recovered.append(candidate.model_copy(update={'metadata': {
            **candidate.metadata, 'system_candidate_recovery': receipt}}))
    return tuple(recovered)


def recovery_provenance(engine: Any, candidate: Any) -> dict[str, Any] | None:
    """Pure receipt for Gate 5's decision record and the accepted-intent event."""
    if candidate is None or not (candidate.source_definition_id == SETUP or candidate.kind.value == 'END_TURN'):
        return None
    receipt = candidate.metadata.get('system_candidate_recovery')
    if receipt is None:
        return None
    return {**receipt, 'vetoing_plugins': list(receipt['vetoing_plugins'])}


def record_recovery(engine: Any, event_type: str, kwargs: dict[str, Any]) -> None:
    if event_type != 'INTENT_ACCEPTED':
        return
    candidate = getattr(engine, '_active_candidate', None)
    provenance = recovery_provenance(engine, candidate)
    if provenance is not None:
        provenance = dict(provenance)
        log = provenance.pop('log')
        note(engine, 'system:combat.candidate_recovery', candidate.actor_id, log, **provenance)


# Next attacks softened, and abilities ending on Incapacitated (EXTFOLD-gate4):
# the general kinds behind the typed rows {"type": "next_attack_damage", ...}
# and {"type": "ends_if_incapacitated", ...}. The finish step lives in
# attack_provenance.resolving and the reduction step in typed_reactions.defend,
# the callers that own those steps; they read the two constants below.

NEXT_ATTACK_DAMAGE = "condition:typed.next_attack_damage"
NEXT_ATTACK_DAMAGE_SEEN = "_round_next_attack_damage_seen"


def _next_attack_damage_amount(ctx: Any, row: dict[str, Any]) -> int:
    value = row.get("amount")
    pb = int(ctx.numbers.get("pb") or 2)
    if isinstance(value, (int, float)):
        return int(value)
    text = str(value or "pb").lower().replace(" ", "_")
    return pb * 2 if text in ("twice_pb", "2pb", "double_pb") else pb


def apply_next_attack_damage(ctx: Any, row: dict[str, Any]) -> None:
    """The target's next attack roll before the end of its next turn deals reduced damage.

    ``{"type": "next_attack_damage", "applies_to": "target", "amount": "twice_pb",
    "duration": "until_end_of_next_turn"}`` puts the condition on the affected creature
    (``amount``: a number, "pb" or "twice_pb" -- the Proficiency Bonus is the user's).
    Its next attack roll is the first one it makes after that: a miss uses it up; a hit
    has its damage reduced (the attack's own damage, the first packet it deals, never
    below 0) and uses it up; it also ends at the printed deadline. Only an attack roll
    is affected -- a save technique or a damage-over-time tick the creature causes is not.
    The reduction is taken in typed_reactions.defend, before transfers or recipient
    defenses. Deterministic and evented: the condition is applied and removed with the
    engine's own methods; the seen note is a turn flag whose key contains ``_round_``
    (restored on reload).
    """
    from .condition_requirements import refresh_owned
    from .typed_executor import _default_subject, effect_expiry

    amount = _next_attack_damage_amount(ctx, row)
    # The label (the condition pill) says what it does; the name is the printed option it was chosen as
    # (Bell-Ringing Body Shot's "Softened blows"), which the fight log calls it by.
    data = {"amount": amount, "label": f"Its next attack roll deals {amount} less damage"}
    if row.get("option"):
        data["name"] = str(row["option"])
    for target in _default_subject(ctx, row, harmful=True):
        refresh_owned(ctx.engine, target, NEXT_ATTACK_DAMAGE, ctx.actor.entity_id, ctx.source)
        ctx.engine._apply_condition(target, NEXT_ATTACK_DAMAGE, ctx.source, ctx.actor.entity_id, expires_on=effect_expiry(ctx, row, target, condition=True),
                                    data=dict(data))


def next_attack_damage_roll_seen(engine: Any, event_type: str, kwargs: dict[str, Any]) -> None:
    """The holder's attack roll: a second one finds the condition already used (no roll it made is affected but the first); a miss
    uses it up now."""
    if event_type != "ATTACK_ROLLED":
        return
    from .attack_provenance import current
    from .condition_requirements import remove_instance

    holder = engine.state.actors.get(kwargs.get("actor_id") or "")
    if holder is None:
        return
    seen = set(str(holder.turn_flags.get(NEXT_ATTACK_DAMAGE_SEEN) or "").split("|"))
    pending = []
    for held in list(holder.conditions.values()):
        if held.condition_id != NEXT_ATTACK_DAMAGE:
            continue
        if held.instance_id in seen and held.data.get("attack_roll_id"):
            if current(engine) is None:
                remove_instance(engine, holder, held.instance_id, "system:next_attack_damage.consumed")
                continue
            # A nested roll cannot steal a reduction bound to its parent roll.
            pending.append(held.instance_id)
            continue
        if held.instance_id in seen or not (kwargs.get("payload") or {}).get("provisional_hit"):
            remove_instance(engine, holder, held.instance_id, "system:next_attack_damage.consumed")
        else:
            pending.append(held.instance_id)
    if pending:
        holder.turn_flags[NEXT_ATTACK_DAMAGE_SEEN] = "|".join(pending)
        payload = kwargs.get("payload") or {}
        for instance_id in pending:
            if holder.conditions[instance_id].data.get("attack_roll_id"):
                continue
            holder.conditions[instance_id].data.update(
                attack_roll_id=str(payload["roll_id"]),
                attack_source=str(payload["reason"]).removeprefix("ATTACK:").rsplit(":", 1)[0],
                attack_target=str(next(iter(kwargs.get("target_ids") or ()), "")))
    else:
        holder.turn_flags.pop(NEXT_ATTACK_DAMAGE_SEEN, None)


ENDS_IF_INCAPACITATED = "condition:typed.ends_if_incapacitated."


def _ends_if_slug(source: str) -> str:
    return "".join(ch if ch.isalnum() else "_" for ch in str(source))[-80:]


def apply_ends_if_incapacitated(ctx: Any, row: dict[str, Any]) -> None:
    """An ability that "ends early if you become Incapacitated" (also on willing move, if ``also_on_move``).

    ``{"type": "ends_if_incapacitated", "applies_to": "self"}`` anywhere in the ability's effects
    puts a marker on the user for as long as the ability lasts (the ability's own duration;
    Concentration included). When the user gains the Incapacitated condition -- or any state
    that includes it -- everything that ability put on anyone comes off: its conditions, its
    modifiers, its areas, the Concentration it held, and the marker. ``also_on_move`` also ends
    it the first time the user moves on its own (forced or dragged movement is not willing).
    """
    from .typed_executor import _default_subject, effect_expiry

    for holder in _default_subject(ctx, {**row, "applies_to": row.get("applies_to") or "self"}, harmful=False):
        marker = ENDS_IF_INCAPACITATED + _ends_if_slug(ctx.source)
        ctx.engine._remove_condition(holder, marker, ctx.source)  # again: the new use's own
        ctx.engine._apply_condition(holder, marker, ctx.source, ctx.actor.entity_id, expires_on=effect_expiry(ctx, row, holder, condition=True),
                                    data={"label": "Ends early if you become Incapacitated" + (" or willingly move" if row.get("also_on_move") else ""),
                                          "also_on_move": bool(row.get("also_on_move"))})


def _ends_if_markers(actor: Any) -> list[Any]:
    return [condition for condition in actor.conditions.values() if condition.condition_id.startswith(ENDS_IF_INCAPACITATED)]


def end_ability(engine: Any, holder: Any, source: str, why: str) -> None:
    """Take off everything the ability ``source`` (used by ``holder``) put on anyone, and its area and Concentration."""
    concentration = getattr(holder, "concentration", None)
    if concentration is not None and concentration.source_definition_id == source:
        engine._end_concentration(holder, why.upper().replace(" ", "_"))
    for other in sorted(engine.state.actors.values(), key=lambda row: row.entity_id):
        for iid, row in list(other.conditions.items()):
            if row.source_definition_id == source and row.source_actor_id == holder.entity_id:
                del other.conditions[iid]
                engine._append_event("CONDITION_REMOVED", source, actor_id=holder.entity_id, target_ids=(other.entity_id,),
                                     payload={"condition_id": row.condition_id, "instance_id": iid, "reason": why.upper().replace(" ", "_")})
        for mid, row in list(other.modifiers.items()):
            if row.source_definition_id == source and row.source_actor_id == holder.entity_id:
                del other.modifiers[mid]
                engine._append_event("MODIFIER_REMOVED", source, actor_id=holder.entity_id, target_ids=(other.entity_id,),
                                     payload={"modifier_id": mid, "reason": why.upper().replace(" ", "_")})
    from . import zones

    for zone in sorted(engine.state.zones.values(), key=lambda row: row.zone_id):
        if zone.active and zone.source_definition_id == source and zone.owner_id == holder.entity_id:
            zones.remove(engine, zone, why.upper().replace(" ", "_"))


def _ends_if_incapacitated(actor: Any) -> bool:
    from .needle import incapacitated

    return incapacitated(actor)


def ends_when_incapacitated_or_moves(engine: Any, event_type: str, kwargs: dict[str, Any]) -> None:
    if event_type == "CONDITION_APPLIED":
        holder = engine.state.actors.get(next(iter(kwargs.get("target_ids") or ()), ""))
        if holder is None or not _ends_if_incapacitated(holder):
            return
        for marker in _ends_if_markers(holder):
            note(engine, marker.source_definition_id, holder, f"{holder.display_name} is Incapacitated: the ability ends.")
            end_ability(engine, holder, marker.source_definition_id, "incapacitated")
    elif event_type == "MOVEMENT_COMMITTED":
        holder = engine.state.actors.get(kwargs.get("actor_id") or "")
        payload = kwargs.get("payload") or {}
        if holder is None or payload.get("forced") or payload.get("dragged_by") or len(payload.get("path") or []) < 2:
            return
        for marker in _ends_if_markers(holder):
            if (marker.data or {}).get("also_on_move"):
                note(engine, marker.source_definition_id, holder, f"{holder.display_name} moved willingly: the ability ends.")
                end_ability(engine, holder, marker.source_definition_id, "willingly moved")


def observe_event(engine, event_type: str, kwargs: dict[str, Any], *, nested: bool = False,
                  deliver=typed_reactions.dispatch) -> None:
    from . import armour
    """Deliver one recorded event to the engine's event observers, in their fixed order.

    ``kwargs`` is the event's own keywords plus its ``source_definition_id`` and ``originating_event``; every observer
    gets the same dict. ``nested`` (an event recorded while another is being delivered) reaches only the observers that
    follow nested events. A retained update and a setting choice's own intent are not delivered. Each observer runs
    through ``deliver`` (typed_reactions.dispatch by default, so a Reaction interrupted inside
    it contributes nothing; effect_endings passes its checkpoint wrapper).
    """
    from . import (
        attack_provenance, concentration, granted_movement, object_interaction, penalty_instances, summons,
        typed_executor, zones,
    )
    from .state_events import is_retained_update
    from .settings_service import setting_intent_event
    from . import equipment_properties as ammunition

    if is_retained_update(event_type, kwargs.get("payload") or {}) or setting_intent_event(engine, event_type):
        return
    from . import (
        gate2_engine, object_rules, stealth, asset_anchor_runtime, loadout, action_text as escape_options,
        action_availability, condition_requirements, condition_text, area_safety, on_hit_data, life_state,
        relations, mounts, d20_rewrite, objects,
    )
    from . import armour
    from . import save_context
    from . import stealth
    from . import typed_executor as spatial_absence
    from . import (
        activation_payments, ai_tactics, attack_provenance, movement_budget, native_reactions,
        recovery_admission, temp_hp_terms, posture,
    )

    args = (engine, event_type, kwargs)
    # These two settle the event's own grant before any other observer reads it.
    deliver(activation_payments._grant_is_held_in_its_own_event, *args)
    deliver(granted_movement.granted_path_committed, *args)
    if not nested:
        deliver(action_availability.reused_before, *args)
        deliver(condition_text.remove_companions, *args)
        deliver(ai_tactics.reset_setting_history, *args)
    deliver(ammunition.spend_on_strike, *args)
    if not nested:
        deliver(area_safety.binding_restores, *args)
        deliver(area_safety.area_ended, *args)
    deliver(attack_provenance.bind_native_roll, *args)
    if not nested:
        deliver(typed_reactions.native_reduction, *args)
        deliver(attack_provenance.record_roll, *args)
    deliver(native_reactions.consume, *args)
    if not nested:
        deliver(gate2_engine.binding_restores, *args)
        deliver(gate2_engine.concentration_restores, *args)
        deliver(object_interaction._event, *args)
    deliver(relations.after_event, *args)
    if not nested:
        deliver(concentration.one_of_a_kind, *args)
        deliver(concentration.concentration_ended, *args)
        deliver(concentration.end_modifiers_on_ended, *args)
    deliver(condition_requirements.impose_persistent_companions, *args)
    deliver(condition_requirements.end_concentration_on_incapacitation, *args)
    deliver(d20_rewrite.after_rewrite, *args)
    if not nested:
        deliver(penalty_instances.rolled, *args)
        deliver(ends_when_incapacitated_or_moves, *args)
        deliver(escape_options._event, *args)
        deliver(stealth.became_hidden, *args)
    deliver(zones.destroyed_patch, *args)
    if not nested:
        deliver(posture.reconcile_body_eligibility, *args)
    deliver(typed_executor.moved_out_of_reach, *args)
    if not nested:
        deliver(armour.spend, *args)
        deliver(posture._repeat_save, *args)
    deliver(life_state._events, *args)
    if not nested:
        deliver(typed_executor.release_dependents, *args)
        deliver(mounts.on_event, *args)
    deliver(mounts.on_prone_applied, *args)
    if not nested:
        deliver(movement_budget.interrupted_movement, *args)
        deliver(penalty_instances.consume, *args)
        deliver(next_attack_damage_roll_seen, *args)
        deliver(penalty_instances.committed, *args)
        deliver(object_rules.relationship_events, *args)
        deliver(objects._event, *args)
    deliver(save_context.ongoing_damage_save, *args)
    if not nested:
        deliver(native_reactions.opportunity_attack_spent, *args)
        deliver(zones.squares_passed_through, *args)
    deliver(resource_costs.synchronize, *args)
    deliver(save_context.anchor_removed, *args)
    if not nested:
        deliver(on_hit_data.singleton_temp_hp, *args)
    deliver(spatial_absence.ending, *args)
    if not nested:
        deliver(asset_anchor_runtime.shared_health, *args)
        deliver(typed_executor.end_incapacitated_states, *args)
    deliver(summons.record_summon_duration, *args)
    if not nested:
        deliver(record_recovery, *args)
    deliver(temp_hp_terms.end_timed_grant, *args)
    deliver(loadout.release_on_roll, *args)
    if not nested:
        deliver(penalty_instances.spend_penalty, *args)
        deliver(recovery_admission.recovery, *args)


def turn_started(engine, actor) -> None:
    """Start-of-turn upkeep for ``actor``: gate2_engine.turn_start_rules (the one list)."""
    from .gate2_engine import turn_start_rules

    turn_start_rules(engine, actor)


def turn_ended(engine, actor) -> None:
    """End-of-turn upkeep for ``actor``: gate2_engine.turn_end_rules (the one list)."""
    from .gate2_engine import turn_end_rules

    turn_end_rules(engine, actor)
