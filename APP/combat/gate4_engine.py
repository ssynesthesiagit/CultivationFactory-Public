from __future__ import annotations

from typing import Any, Callable

from .gate2_engine import Gate2Engine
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
        from . import carry, stealth

        keep = []
        for candidate in out:
            if candidate.metadata.get('lazy_action'):
                # An action header has no selected target/origin. Candidate
                # vetoes run on its exact native expansion, never this offer.
                keep.append(candidate)
                continue
            # The engine rules that narrow what a fighter may do now (candidate_vetoed below).
            if not candidate.metadata.get('placement_picker') and (actor_ := self.state.actors.get(candidate.actor_id)) is not None and \
                    candidate_vetoed(self, actor_, candidate, self.action_catalog.get(candidate.source_definition_id)):
                plugin_denial('candidate_unavailability', self, actor_, self.action_catalog.get(candidate.source_definition_id), candidate, stage=2)
                continue
            parameters = getattr(self.action_catalog.get(candidate.source_definition_id), "parameters", None) or {}
            wanted, item, sneak, shape = (parameters.get("requires_wall"), parameters.get("item_action"), parameters.get("stealth"),
                                          parameters.get("shape_costs"))
            actor = self.state.actors.get(candidate.actor_id) if (wanted or item or sneak or shape) else None
            if sneak == "hide" and (actor is None or not stealth.can_hide(self, actor, parameters.get("hide_inside"))):
                deny(candidate.source_definition_id, 'HIDE', 'You cannot hide here while an enemy can see you.', stage=2)
                continue
            if sneak == "search" and (actor is None or not stealth.can_search(self, actor)):
                deny(candidate.source_definition_id, 'SEARCH', 'There is no hidden enemy you can search for now.', stage=2)
                continue
            if shape and (actor is None or any(actor.resources.get(resource, 0) < int(amount) for resource, amount in shape.items())):
                from .action_legality import cannot_pay
                if actor is not None:
                    cannot_pay(self, actor, candidate.source_definition_id, shape, stage=2)
                continue
            if wanted and (actor is None or breachable(self, actor, wanted) is None):
                deny(candidate.source_definition_id, 'WALL', 'There is no suitable wall within reach to work on.', stage=2)
                continue
            if item == "drop" and (actor is None or not carry.can_drop(self, actor, parameters.get("item_key"))):
                deny(candidate.source_definition_id, 'DROP', 'You cannot drop worn armour or items you are not carrying.', stage=2)
                continue
            if item == "pickup" and (actor is None or not carry.can_pick_up(self, actor, parameters.get("item_key"))):
                deny(candidate.source_definition_id, 'PICKUP', 'This item is not available for you to pick up here.', stage=2)
                continue
            keep.append(candidate)
        from .destination_labels import distinguish_teleport_heights
        return distinguish_teleport_heights(keep)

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
        from .ext import afflictions, guard_broken, item_cultivation, next_attack_ac, shield_possession

        return super()._ac_modifier(target) + bonus + sum(int(value or 0) for value in (
            afflictions.ac(self, target), guard_broken.armor_class(self, target),
            item_cultivation.refinement_ac(self, target), next_attack_ac.armor_class(self, target),
            shield_possession.shield_in_hand(self, target)))

    def _resolve_leave_reach(self, mover, previous, nxt, intent, *, ignore_oa_from=()):
        from . import motion

        motion.leaving_reach(self, mover, previous, nxt)  # Current Between Steps
        return super()._resolve_leave_reach(mover, previous, nxt, intent, ignore_oa_from=ignore_oa_from)

    def _raw_cover_bonus_actor_to_actor(self, actor, target):
        # Three-Quarters Cover (docket 2026-09-28): a line through a Dune Wall or Wind Wall gives +5, not the grid's +2
        # (combat/zones.py sync_walls); the attacker still takes its best clear line. An aura may give cover of its own
        # (Yokozuna Presence: an ally's body in the way; combat/ext/docket_terrain.aura_cover); the best cover counts.
        bonus = super()._raw_cover_bonus_actor_to_actor(actor, target)
        deep = self.__dict__.get("_cover_three_quarters")
        if bonus and deep:
            from .shot_geometry import source_cells
            from .effect_cover import terrain_bonus
            cells = self._actor_volume if actor.position.z or target.position.z or self.grid.finite_heights else self._actor_cells
            bonus = terrain_bonus(self, source_cells(self, actor, target), cells(target), deep=True)
        from .ext.docket_terrain import aura_cover

        aura = aura_cover(self, actor, target)
        return bonus if aura is None else max(bonus, int(aura))

    def _action_candidates(self, actor, action, *, intent=None):
        from . import lazy_menu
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
            from .ext import docket_walls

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
            from .ext.teleport_steps import anchor_denial, landing_cells, landings, teleport_requirement, self_teleport_action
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
        from . import motion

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
        # picker (combat/ext/teleport_steps.destinations) offers, so a
        # save-bound or canonical menu gains those elevated choices too.
        # Never drop a level to make the list shorter (no truncation rule).
        levels = range(self.grid.altitude_ceiling_z + 1) if self.grid.finite_heights else (0,)
        from .falling import can_stand
        from .ext.teleport_steps import anchor_denial, landing_cells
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
        from . import lazy_menu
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
        self._gate4_reaction_cache = {}
        self.gate4_reaction_decision_records = []
        from . import motion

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


def candidate_vetoed(engine, actor, candidate, action) -> bool:
    """Whether an engine rule leaves ``candidate`` out of what ``actor`` is offered now.

    A rule answers False to leave the choice out and None to keep it; every rule runs. Shared by this engine's menu
    and the table's destination preview (combat/tabletop_service.py preview_destination).
    """
    from .ext import (
        ability_lockout, activation_requirements, ammunition, area_suppression, attack_modifiers, charm_rules,
        clearable_growth, creature_kinds, creature_targeting, cultivation_limits, dazed_restriction, docket_walls,
        effect_denial, effect_transfer, end_effect, equipment_hands, escape_options, free_uses, general_save_movement,
        grapple_parts, item_lifecycle, life_state, lingering_areas, martial_focus_action, mounts, move_limits,
        movement_safety, next_damage_bonus, no_bonus_actions, no_dash, object_subjects, objects, once_per_creature,
        option_payments, physiology, placed_areas, printed_light, reach_bonus, repeat_saves, resist_ability,
        response_limits, restraint_riders, scoped_checks, shield_training, spatial_absence, special_attacks, speech,
        stacking_marks, states, surface_areas, target_eligibility, target_limits, teleport_steps, terrain_repair,
        thrown_equipment, treasure_consumables, utilize_end, weapon_mastery, willing_targets, zone_mover)

    args = (engine, actor, candidate, action)
    return any(reply is False for reply in (
        ability_lockout.barred(*args),
        activation_requirements.candidate_ready(*args),
        ammunition.ammunition_choice(*args),
        ammunition.projectiles_payable(*args),
        area_suppression.only_where_something_is(*args),
        attack_modifiers.enabled_variant(*args),
        attack_modifiers.possessed_setting(*args),
        charm_rules.gate(*args),
        clearable_growth.clear_allowed(*args),
        creature_kinds.kind_candidate_allowed(*args),
        creature_targeting.candidate_allowed(*args),
        cultivation_limits.candidate_alignment(*args),
        dazed_restriction.dazed_one_action(*args),
        docket_walls.wall_candidates(*args),
        effect_denial.candidate_allowed(*args),
        effect_transfer.offered_only_when_something_can_move(*args),
        end_effect.offered_only_against_something_to_end(*args),
        equipment_hands.require_free_hands(*args),
        escape_options._allowed(*args),
        free_uses._offered_while_the_state_lasts(*args),
        general_save_movement.visible_destination(*args),
        grapple_parts.hide_grapple_without_part(*args),
        item_lifecycle.destroyed_delivery(*args),
        life_state.dead_candidates(*args),
        lingering_areas.offered(*args),
        martial_focus_action.regain_allowed(*args),
        mounts.offered(*args),
        mounts.fear_allows_saddle_choice(*args),
        move_limits.gate(*args),
        movement_safety.movement_allowed(*args),
        next_damage_bonus.supported_targets(*args),
        no_bonus_actions.no_bonus_actions(*args),
        no_dash.no_dash(*args),
        object_subjects.expression_permission(*args),
        objects.candidate_allowed(*args),
        once_per_creature.action_allowed(*args),
        option_payments.legacy_option_admission(*args),
        physiology.physiology_candidate_allowed(*args),
        placed_areas.a_line_aimed_at_its_user_own_square(*args),
        printed_light.state_light_allowed(*args),
        reach_bonus.offered(*args),
        repeat_saves.bell_candidate(*args),
        resist_ability.offered(*args),
        response_limits.candidate_allowed(*args),
        restraint_riders.escape_allowed(*args),
        scoped_checks.relevant_scene_check(*args),
        scoped_checks.active_escape_choice(*args),
        shield_training.equip_allowed(*args),
        spatial_absence.candidates(*args),
        special_attacks.rest_left(*args),
        speech.voiceless(*args),
        stacking_marks.needs_enough(*args),
        states.state_range_candidates(*args),
        surface_areas.surface_target(*args),
        surface_areas.moving_surface(*args),
        target_eligibility.mark_target_admission(*args),
        target_limits.not_twice_on_one_creature(*args),
        teleport_steps.player_candidate(*args),
        terrain_repair.repair_allowed(*args),
        thrown_equipment.offered(*args),
        treasure_consumables._stock_gate(*args),
        utilize_end.utilize_candidates(*args),
        weapon_mastery.nick_extra_attack_available(*args),
        willing_targets.nonally_willing_candidates(*args),
        zone_mover.mover_aim(*args),
    ))


def observe_event(engine, event_type: str, kwargs: dict[str, Any], *, nested: bool = False) -> None:
    """Deliver one recorded event to the engine's event observers, in their fixed order.

    ``kwargs`` is the event's own keywords plus its ``source_definition_id`` and ``originating_event``; every observer
    gets the same dict. ``nested`` (an event recorded while another is being delivered) reaches only the observers that
    follow nested events. A retained update and a setting choice's own intent are not delivered. Each observer runs
    through typed_reactions.dispatch, so a Reaction interrupted inside it contributes nothing.
    """
    from .ext.retained_updates import is_retained_update
    from .ext.setting_choices import setting_intent_event

    if is_retained_update(event_type, kwargs.get("payload") or {}) or setting_intent_event(engine, event_type):
        return
    from .ext import (
        ability_lockout, afflictions, ai_restraint, ammunition, area_suppression, attack_defenses, attack_reduction,
        attack_scope, axes_second_pass, benefit_suppression, bound_objects, charm_rules, concentration_copies,
        concentration_duration, concentration_modifiers, condition_lifecycle, d20_rewrite, damage_taken_bonus,
        deferred_hit_state, ends_if_incapacitated, escape_options, exposed, field_rules, granted_movement,
        grapple_parts, grapple_range, guard_broken, hold_escapes, life_state, linked_holds, mounts, movement_safety,
        next_attack_ac, next_attack_damage, next_damage_bonus, object_subjects, objects, ongoing_effects,
        opportunity_attack_mode, placed, prior_event_resources, resource_capacity, rider_repeat_groups,
        riders_shared, spatial_absence, spirit_assets, states, summon_policies, system_bookkeeping, temp_hp_grants,
        thrown_equipment, weapon_roll_penalty, yang_recovery)
    from .typed_reactions import dispatch

    args = (engine, event_type, kwargs)
    # These two settle the event's own grant before any other observer reads it.
    dispatch(prior_event_resources._grant_is_held_in_its_own_event, *args)
    dispatch(granted_movement.granted_path_committed, *args)
    if not nested:
        dispatch(ability_lockout.reused_before, *args)
        dispatch(afflictions.remove_companions, *args)
        dispatch(ai_restraint.reset_setting_history, *args)
    dispatch(ammunition.spend_on_strike, *args)
    if not nested:
        dispatch(area_suppression.binding_restores, *args)
        dispatch(area_suppression.area_ended, *args)
    dispatch(attack_defenses.bind_native_roll, *args)
    if not nested:
        dispatch(attack_reduction.native_reduction, *args)
        dispatch(attack_scope.record_roll, *args)
    dispatch(axes_second_pass.consume, *args)
    if not nested:
        dispatch(benefit_suppression.binding_restores, *args)
        dispatch(benefit_suppression.concentration_restores, *args)
        dispatch(bound_objects._event, *args)
    dispatch(charm_rules.after_event, *args)
    if not nested:
        dispatch(concentration_copies.one_of_a_kind, *args)
        dispatch(concentration_duration.concentration_ended, *args)
        dispatch(concentration_modifiers.concentration_ended, *args)
    dispatch(condition_lifecycle.impose_persistent_companions, *args)
    dispatch(condition_lifecycle.end_concentration_on_incapacitation, *args)
    dispatch(d20_rewrite.after_rewrite, *args)
    if not nested:
        dispatch(damage_taken_bonus.rolled, *args)
        dispatch(deferred_hit_state.migrate_spent, *args)
        dispatch(ends_if_incapacitated.ends_when_incapacitated_or_moves, *args)
        dispatch(escape_options._event, *args)
        dispatch(exposed.became_hidden, *args)
    dispatch(field_rules.destroyed_patch, *args)
    if not nested:
        dispatch(grapple_parts.reconcile_body_eligibility, *args)
    dispatch(grapple_range.moved_out_of_reach, *args)
    if not nested:
        dispatch(guard_broken.spend, *args)
        dispatch(hold_escapes._repeat_save, *args)
    dispatch(life_state._events, *args)
    if not nested:
        dispatch(linked_holds.release_dependents, *args)
        dispatch(mounts.on_event, *args)
    dispatch(mounts.on_prone_applied, *args)
    if not nested:
        dispatch(movement_safety.interrupted_movement, *args)
        dispatch(next_attack_ac.consume, *args)
        dispatch(next_attack_damage.roll_seen, *args)
        dispatch(next_damage_bonus.committed, *args)
        dispatch(object_subjects.relationship_events, *args)
        dispatch(objects._event, *args)
    dispatch(ongoing_effects.ongoing_damage_save, *args)
    if not nested:
        dispatch(opportunity_attack_mode.opportunity_attack_spent, *args)
        dispatch(placed.squares_passed_through, *args)
    dispatch(resource_capacity.synchronize, *args)
    dispatch(rider_repeat_groups.anchor_removed, *args)
    if not nested:
        dispatch(riders_shared.singleton_temp_hp, *args)
    dispatch(spatial_absence.ending, *args)
    if not nested:
        dispatch(spirit_assets.shared_health, *args)
        dispatch(states.end_incapacitated_states, *args)
    dispatch(summon_policies.record_summon_duration, *args)
    if not nested:
        dispatch(system_bookkeeping.record_recovery, *args)
    dispatch(temp_hp_grants.end_timed_grant, *args)
    dispatch(thrown_equipment.release_on_roll, *args)
    if not nested:
        dispatch(weapon_roll_penalty.spend_penalty, *args)
        dispatch(yang_recovery.recovery, *args)


def turn_started(engine, actor) -> None:
    """Start-of-turn upkeep for ``actor`` (TURN_STARTED), in its fixed order; it stops as soon as the fight is over."""
    from .ext import (
        afflictions, area_suppression, ash_talents, benefit_suppression, charm_rules, docket_senses, docket_terrain,
        effect_durations, end_effect, field_rules, life_state, linked_holds, next_damage_bonus, object_subjects,
        objects, ongoing_effects, rider_damage_states, riders_shared, setting_choices, spatial_absence)
    from .typed_reactions import dispatch

    def over() -> bool:
        return engine.state.terminal_result is not None

    if over():
        return
    dispatch(afflictions.periodic, engine, actor)
    if over():
        return
    dispatch(area_suppression._turn_started, engine, actor)
    if over():
        return
    dispatch(ash_talents.periodic_damage, engine, actor)
    if over():
        return
    dispatch(benefit_suppression.turn_restores, engine, actor)
    if over():
        return
    dispatch(charm_rules.turn_start, engine, actor)
    if over():
        return
    dispatch(docket_senses.senses_end, engine, actor)
    if over():
        return
    dispatch(docket_terrain.aura_expires, engine, actor)
    if over():
        return
    dispatch(effect_durations.turn_started, engine, actor)
    if over():
        return
    dispatch(end_effect.suppressed_effects_return_at_start, engine, actor)
    if over():
        return
    dispatch(field_rules.patch_ends, engine, actor)
    if over():
        return
    dispatch(life_state._turn_start, engine, actor)
    if over():
        return
    dispatch(linked_holds.reconcile_turn, engine, actor)
    if over():
        return
    dispatch(next_damage_bonus.sweep, engine, actor)
    if over():
        return
    dispatch(object_subjects.start_expiry, engine, actor)
    if over():
        return
    dispatch(objects._turn_start, engine, actor)
    if over():
        return
    dispatch(objects.expire_marks, engine, actor)
    if over():
        return
    dispatch(ongoing_effects.ongoing_turn_start, engine, actor)
    if over():
        return
    dispatch(rider_damage_states.start, engine, actor)
    if over():
        return
    dispatch(riders_shared.expired_singleton_hp, engine, actor)
    if over():
        return
    dispatch(setting_choices.ai_setting_defaults_at_turn_start, engine, actor)
    if over():
        return
    dispatch(spatial_absence.retry_return, engine, actor)


def turn_ended(engine, actor) -> None:
    """End-of-turn upkeep for ``actor`` (TURN_ENDED), in its fixed order."""
    from .ext import (
        afflictions, area_suppression, benefit_suppression, blood_riders, effect_durations, effect_transfer,
        end_effect, escape_options, linked_holds, next_damage_bonus, object_subjects, rider_repeat_groups,
        riders_shared, spirit_assets, spirit_traditions)
    from .typed_reactions import dispatch

    dispatch(afflictions.repeat_one, engine, actor)
    dispatch(area_suppression._turn_ended, engine, actor)
    dispatch(benefit_suppression.turn_end_restores, engine, actor)
    dispatch(benefit_suppression.repeat_saves, engine, actor)
    dispatch(blood_riders.reroll_burns, engine, actor)
    dispatch(effect_durations.turn_ended, engine, actor)
    dispatch(effect_transfer.held_effects_go_back, engine, actor)
    dispatch(end_effect.suppressed_effects_return, engine, actor)
    dispatch(escape_options._free_try, engine, actor)
    dispatch(linked_holds.reconcile_turn, engine, actor)
    dispatch(next_damage_bonus.sweep, engine, actor)
    dispatch(object_subjects.end_expiry, engine, actor)
    dispatch(rider_repeat_groups.repeat_ended, engine, actor)
    dispatch(riders_shared.expired_singleton_hp, engine, actor)
    dispatch(spirit_assets.asset_movement, engine, actor)
    dispatch(spirit_traditions.restore_suppressed, engine, actor)
