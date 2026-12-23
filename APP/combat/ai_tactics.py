"""Dao-first Tricky turn scoring, without engine access or speculative legality.

Projection seam: owned_profile(engine, actor) reads the acting creature's
sheet and tactical facts about the perceived roster. DecisionContext carries
only the detached results.
Planner seam: TurnPlan(context).score(candidate, legacy_score) evaluates every
legal option using only that profile and the perception-filtered context.
No engine clone, transport, hidden roster, random sampling or menu truncation.

Action, bonus-action and movement share the same focus, resource allowance and
best affordable attack range. Setup is sequenced ahead of its follow-up; every
step is re-planned after native execution, rather than issuing speculative
intents. Reactions retain the existing native trigger/extension policy; resource
allowance reserves their printed price. MASTERMIND extends this planner through
ai_mastermind; TRICKY uses this implementation without score changes.
"""
from __future__ import annotations

from typing import Any, Callable, NamedTuple

from .gate4_models import ComponentScore
from .relations import relation, ENEMY, ALLY
from .gate2_grid import SquareGrid
from .ai_tiers import effective_tier
from .gate2_runtime_models import CandidateKind
from .knowledge_policy import enabled, roster
from .rider_value import LASTING_KINDS, damage_against


def _creates_darkness(engine, actor, action):
    """Whether an owned ability makes Darkness, answered by the light model's darkness_maker (spec §9)."""
    from .lighting import darkness_maker
    return bool((darkness_maker(engine, actor, action) or {}).get("creates_darkness"))


def _xyz(position):
    from .lighting import _position_of  # the light model's own square projection (combat/lighting.py)
    where = _position_of(position)
    return (where.x, where.y, where.z)


def _ends_this_turn(row):
    duration = row.get("duration")
    return (duration.get("kind") if isinstance(duration, dict) else duration) == "until_end_of_turn"


def _effects(rows):
    """Every effect row, nested ones included. A nested key holds a list of effect rows; a bare value such as the
    end_effect's own `on_success: "suppress"` is a setting, not a row, so it is not descended into."""
    for row in rows:
        if not isinstance(row, dict):
            continue
        yield row
        for key in ("on_hit", "effects", "on_fail", "on_success"):
            nested = row.get(key)
            if isinstance(nested, list):
                yield from _effects(nested)


def _plain_zone_effects(value):
    """Prove only plain zones/marks; unknown extension effects keep native hints.

    In particular, the absence of a standard damage node does NOT prove an
    extension-owned domain or custom trigger harmless. Inspect nested triggers
    too, not just the ordinary attack/save outcome branches.
    """
    if isinstance(value, list):
        return all(_plain_zone_effects(v) for v in value)
    if isinstance(value, dict):
        return (value.get("type") in {None, "zone", "mark"}
                and all(_plain_zone_effects(v) for v in value.values()))
    return True


def _one_hostile(value):
    """Scoring-only recipient projection for one perceived hostile in an area.

    Reuses rider_value's supported semantics; never alters execution, counts
    allies as hostile, or claims an unobserved area contains a creature.
    """
    if isinstance(value, list):
        return [_one_hostile(row) for row in value]
    if isinstance(value, dict):
        return {key: ("target" if key == "applies_to" and item in
                      ("creatures_in_area", "enemies_in_area") else _one_hostile(item))
                for key, item in value.items()}
    return value


def _own_prerequisites(engine, actor, action):
    """Range-planning readiness from own state, never a legality substitute.

    Mirrors the native prerequisite gates the planner can see from its own
    creature: turn flags, disabled weapons, a taken weapon the creature still
    holds, and hand/grip possession. A stowed or lost weapon must not set the
    turn's range. Native candidate generation and execution remain the only
    legal authority.

    A declared condition requirement is read with the engine's own matcher
    (combat/condition_requirements.py), so a plain printed name such as "prone"
    matches the carried condition:typed.prone or condition:core.prone exactly as
    the table does; the two must never disagree about whether an action is ready.
    """
    from .condition_requirements import condition_present
    from .carry import weapon_allowed
    params = action.parameters
    required = params.get("requires_condition")
    absent = params.get("requires_absent_condition")
    flags = [*params.get("requires_turn_flags", ())]
    if params.get("requires_turn_flag"):
        flags.append(params["requires_turn_flag"])
    held = params.get("requires_held_weapon")
    if held and not any(c.data.get("disables_action") == held and c.data.get("held_by") == actor.entity_id
                        for other in engine.state.actors.values() for c in other.conditions.values()):
        return False
    return not (
        (required and not condition_present(actor, required)) or (absent and condition_present(actor, absent))
        or any(not actor.turn_flags.get(flag) for flag in flags)
        or (params.get("blocked_by_turn_flag") and actor.turn_flags.get(params["blocked_by_turn_flag"]))
        or any(c.data.get("disables_action") == action.source_definition_id.split("#")[0]
               for c in actor.conditions.values())
        or weapon_allowed(engine, actor, action) is False
        or any(actor.resources.get(rid, 0) < int(amount)
               for rid, amount in params.get("requires_resource", {}).items()))


# Effect rows that actually deliver damage. A compiled row may carry an
# expected_damage price for the planner without striking at all (Pick up the
# disarmed weapon is priced at the weapon's damage), so the damage number alone
# cannot decide whether a row is an attack.
STRIKE_KINDS = frozenset({"attack", "save", "damage", "conditional_damage",
                          "extra_damage", "half_damage", "arc_damage"})
# A plug-in damaging action whose handler delivers damage through its own effect
# kind (not in STRIKE_KINDS) declares that fact on its compiled parameters with
# delivers_strike=True. Recovery and utility rows never declare it, so a priced
# recovery row stays non-attack, while every custom attack keeps its real reach.


def _position_key(position):
    return f"{position.x},{position.y},{position.z}"


def _flank_positions(engine, actor, known_actors, foes, candidates, own_frame):
    """Project native flanking outcomes without exposing hidden actors to scorers."""
    from .flanking import flanks
    from .read_queries import read_frame

    # A projected copy can be a remembered or position-only figure. Neither
    # gives the planner a live flank partner's conditions or senses.
    live = engine.state.actors
    personal = {a.entity_id for a in own_frame.creatures if a.mode == "DIRECT"} if own_frame is not None else None

    def known_live(a):
        return live.get(a.entity_id) is a and (personal is None or a.entity_id in personal)

    partners = tuple(a for a in known_actors if a.active and a.entity_id != actor.entity_id
                     and known_live(a) and relation(engine, actor, a) == ALLY)
    targets = tuple(a for a in foes if known_live(a))
    if not partners or not targets:
        return {}
    positions = {_position_key(c.destination): c.destination for c in candidates
                 if c.kind == "MOVE" and c.destination is not None}
    positions[_position_key(actor.position)] = actor.position
    result = {}
    with read_frame(engine):
        for key, position in positions.items():
            projected = actor if position == actor.position else actor.model_copy(update={"position": position})
            flanked = sorted(target.entity_id for target in targets
                             if flanks(engine, projected, target, allies=partners))
            if flanked:
                result[key] = flanked
    return result


def owned_profile(engine, actor, known_actors=(), candidates=(), *, own_frame=None):
    """Own-sheet and current cover receipt, using only the projected known roster."""
    from .target_knowledge import located
    tier = effective_tier(actor, getattr(engine, "ai_tier_overrides", {}))
    condition_definitions = {}
    if tier == "MASTERMIND":
        from .typed_executor import rules
        condition_definitions = rules()["conditions"]
    foes = [a for a in known_actors if a.active and relation(engine, actor, a) == ENEMY
            and located(engine, actor, engine.state.actors[a.entity_id])]
    nearest = min(foes, key=lambda a: (_distance(actor.position, a.position), a.entity_id), default=None)
    # Cover is a geometric estimate, not knowledge of an opponent's hidden weapon list.
    cover = engine.grid.cover_bonus(nearest.position, actor.position) if nearest else 0
    from . import loadout
    actions = {}
    offered = {c.source_definition_id for c in candidates if c.actor_id == actor.entity_id}
    # Augment variants the chosen loadout does not currently offer are not options.
    hidden = loadout.hidden(engine, actor)
    sources = dict.fromkeys((*actor.action_ids, *offered))
    from .read_queries import read_frame
    with read_frame(engine):
        for aid in sources:
            if aid in hidden and aid not in offered:
                continue
            action = engine.action_catalog.get(aid)
            if action is None or action.parameters.get("inert") or action.parameters.get("player_only"):
                continue
            typed = action.parameters.get("typed") or {}
            effects = list(_effects(typed.get("effects") or ()))
            damage = action.parameters.get("expected_damage")
            if damage is None:
                d = action.damage
                damage = (d.count * (d.sides + 1) // 2 + d.modifier) * action.attack_count if d else 0
            elif foes and action.parameters.get("gated_damage"):
                damage = max(damage_against(action, actor.entity_id, engine.state.actors[foe.entity_id]) for foe in foes)
            utility = int(action.parameters.get("rider_utility") or 0)
            kinds = {e.get("type") for e in effects}
            non_damage_zone = ("zone" in kinds and _plain_zone_effects(typed)
                               if tier == "MASTERMIND" else False)
            if non_damage_zone:
                damage = 0
            conditions = [e.get("condition") or e.get("condition_id") for e in effects if e.get("type") == "condition"]
            # Only source-backed effect categories, never ability-name heuristics.
            control = utility
            area_control = 0
            if damage and (typed.get("area") or action.radius_ft):
                from .rider_value import estimate_rider_utility
                area_control = estimate_rider_utility(_one_hostile(typed), target_kind="HOSTILE_ENTITY",
                                                     economy=action.economy.value, source_id=typed.get("source") or action.source_definition_id)
            hit_percent = (75 if any(e.get("type") == "half_damage" for e in effects) else 50) if "save" in kinds else (65 if "attack" in kinds or action.attack_bonus is not None else 100)
            setup = bool(not damage and action.target_kind == "SELF" and
                         kinds & (LASTING_KINDS | {"modifier", "weapon_buff", "buff"}))
            # Recovery and utility rows (Pick up, Escape a grapple) keep their damage
            # price for scoring but must never become the turn's attack: their
            # nominal reach would plan the turn's movement and pull the fighter into
            # contact instead of using the strike it already has from here.
            strike = bool(damage) and (action.damage is not None or action.attack_bonus is not None
                                       or bool(kinds & STRIKE_KINDS)
                                       or bool(action.parameters.get("delivers_strike")))
            actions[aid] = {
                "damage": max(0, int(damage)), "attack": strike, "control": control,
                "creates_darkness": _creates_darkness(engine, actor, action),
                "area_control": area_control, "hit_percent": hit_percent,
                "ready": _own_prerequisites(engine, actor, action),
                "range": int(action.range_ft or action.reach_ft or 5),
                "attack_bonus": (action.attack_bonus if action.attack_bonus is not None else
                                 ((typed.get("numbers") or {}).get("attack_bonus") if "attack" in kinds else None)),
                "costs": [list(pair) for pair in action.costs],
                "economy": action.economy.value, "setup": setup,
                "defense": action.resolution_kind == "DODGE",
                "guard": action.resolution_kind in {"DODGE", "DISENGAGE"},
                "conditions": [c for c in conditions if isinstance(c, str)],
                **({"non_damage_zone": non_damage_zone,
                    "terrain": bool(typed.get("zone_spec", {}).get("terrain")),
                    "reaction_denial": ("reaction_denied" in kinds or any(
                        condition_definitions.get(str(c).removeprefix("condition:typed."), {}).get("no_reactions")
                        for c in conditions))}
                   if tier == "MASTERMIND" else {}),
            }
    # What helps only the rest of this turn (a Feint's Advantage) belongs before a strike, and is worth nothing after the last.
    strikes = {info["economy"] for aid, info in actions.items() if aid in offered and info["attack"]}
    for aid, info in actions.items():
        rows = (engine.action_catalog[aid].parameters.get("typed") or {}).get("effects")
        if info["control"] and rows and all(_ends_this_turn(row) for row in rows):
            info.update({"setup": True} if strikes - {info["economy"]} else {"control": 0, "too_late": True})
    active = {c.source_definition_id for c in actor.conditions.values()}
    active.update(m.source_definition_id for m in actor.modifiers.values() if not m.consumed)
    if actor.concentration:
        active.add(actor.concentration.source_definition_id)
    # Own reaction prices only; nothing about unseen attackers.
    reserve = {}
    if actor.reaction_available:
        for rid in actor.reaction_ids:
            action = engine.action_catalog.get(rid)
            if action:
                for resource, cost in action.costs:
                    reserve[resource] = max(reserve.get(resource, 0), cost)
    simulation = {}
    if tier == "MASTERMIND" and not actor.summon:
        from .ai_lookahead import own_snapshot
        from .ai_mastermind import MastermindPlan
        if MastermindPlan.use_lookahead and not getattr(engine, "ai_projection", False):
            snapshot = own_snapshot(engine, actor, candidates)
            if snapshot is not None:
                simulation = {"simulation": snapshot}
    flank_positions = _flank_positions(engine, actor, known_actors, foes, candidates, own_frame)
    return {**simulation, **({"projection": True} if getattr(engine, "ai_projection", False) else {}),
            **({"flank_positions": flank_positions} if flank_positions else {}),
            **({"instinct": True} if actor.summon else {}), "tier": tier,
            "actions": actions, "maximums": dict(actor.resource_maximums),
            "active_sources": sorted(active), "reaction_reserve": reserve, "current_cover": int(cover),
            "located_hostiles": sorted(a.entity_id for a in foes)}


def dao_note(context):
    dao = next((r for r in context.policy.role if r.startswith("Dao:")), None)
    return dao or "Dao: no Aspect profile; general combat tactics"


def choice_explanation(context, candidate, score):
    """Plain decision receipt; numeric accounting stays in structured scores."""
    if candidate.kind == "MOVE":
        purpose = "improve attack range, cover or safety"
    elif candidate.kind in {"END_TURN", "HOLD_POSITION"}:
        purpose = "no better attack or useful move remains"
    elif any(p.component == "tactics" for p in score.components):
        info = context.tactics.get("actions", {}).get(candidate.source_definition_id, {})
        count = int(candidate.metadata.get("hostiles_in_area") or 0)
        if count:
            purpose = f"affects {count} {'enemy' if count == 1 else 'enemies'}; best damage and useful effects for this turn"
        elif info.get("damage"):
            purpose = "best damage and useful effects for the resources left"
        elif info.get("defense"):
            purpose = "protect yourself until your next turn while no useful attack is offered"
        else:
            purpose = "prepare a useful effect or help a creature that needs it"
    else:
        purpose = score.components[0].explanation.rstrip(".")  # one rule settled the choice: its own words
    play = next((p.explanation for p in score.components if p.component == "mastermind_play"), "")
    return (play + " " if play else "") + f"{dao_note(context)}. Chose {candidate.display_name}: {purpose}."


def annotate_flight(engine, candidates, actor_id, known_actors, *, budget=None):
    """Defer expensive prospective flight facts until forced standing is done.

    The native menu and standing cost remain authoritative. Mastermind keeps
    every candidate, selects the controller's existing high-priority standing
    action, then replans from the new posture. Other tiers use the unchanged
    flight projection, including its expiry/support safety decisions.
    """
    actor = engine.state.actors[actor_id]
    if (effective_tier(actor, getattr(engine, "ai_tier_overrides", {})) == "MASTERMIND"
            and not actor.summon and any("standing_cost_ft" in c.metadata for c in candidates)):
        return candidates
    from .flight_decision import annotate
    return annotate(engine, candidates, actor_id, known_actors, budget=budget)


def preparation_budget(context):
    """Optional menu-refinement work budget, not a limit on legal candidates.

    Same admission as the planner factory: personal built-in Mastermind only.
    Ordinary, human and model contexts retain their existing preview ordering.
    Returns None (unbounded) for those, else a fresh deterministic WorkBudget.
    """
    if (context.tactics.get("tier") == "MASTERMIND" and not context.bystander
            and not context.tactics.get("instinct") and context.own_knowledge is not None):
        from .ai_mastermind import PLACEMENT_STEPS
        from .work_budget import WorkBudget
        return WorkBudget(PLACEMENT_STEPS)
    return None


def make_plan(context):
    """Planner factory for complete scoring and optional bounded verification.

    Default-inert: ordinary seats retain TurnPlan, without Mastermind imports,
    transport, simulation, or changed Tricky weights. The controller supplies
    only its immutable knowledge projection, never the live engine.
    """
    # Human/read-only contexts are not personal AI observations. Never send
    # their team-wide projection to proposals or speculative verification.
    if (context.tactics.get("tier") == "MASTERMIND" and not context.bystander
            and not context.tactics.get("instinct") and context.own_knowledge is not None):
        from .ai_mastermind import MastermindPlan
        return MastermindPlan(context)
    return TurnPlan(context)


def _distance(a, b):
    return SquareGrid.distance_cells(a, b) * 5


class TurnPlan:
    """One immutable decision's joint goals, reused for all candidates/options."""
    def __init__(self, context):
        self.context = context
        self.profile = context.tactics
        self.enabled = bool(self.profile) and not context.bystander
        self.actor = next(a for a in context.actors if a.entity_id == context.active_actor_id)
        p = context.policy
        resource = p.stress_resource or {}
        maximum = int(resource.get("maximum") or 0)
        current = self.actor.resources.get(resource.get("resource_id"), maximum)
        triggers = p.stress_triggers or {}
        stressed = (self.actor.current_hp * 100 <= self.actor.maximum_hp * triggers.get("hp_pct", 0)
                    or maximum and current * 100 <= maximum * triggers.get("resource_pct", 0))
        self.weights = (p.stress_weights if stressed else None) or p.weights
        self.bands = (p.stress_range_bands_ft if stressed else None) or p.preferred_range_bands_ft or ((5, 30),)
        self.foes = [a for a in context.actors if a.active and relation(context, self.actor, a) == ENEMY]
        self.allies = [a for a in context.actors if a.active and a.entity_id != self.actor.entity_id
                       and relation(context, self.actor, a) == ALLY]
        # Light is read only from this creature's own perceived squares (spec §9.1); unseen squares stay unknown.
        frame = getattr(context, "own_knowledge", None)
        self.squares = {tuple(s.position): s for s in frame.squares} if frame else {}
        self.ambient = frame.ambient if frame else None
        self.has_frame = frame is not None
        self.perceived_ids = {c.entity_id for c in frame.creatures if c.mode == "DIRECT"} if frame else set()
        self.actions = self.profile.get("actions", {})
        self._resource_prices = {}
        self._conflicts = {}
        self.low = self.actor.current_hp * 100 <= self.actor.maximum_hp * int(p.low_hp_behavior.get("critical_defense", 20))
        self.focus = max(self.foes, key=lambda a: (self.target_value(a), a.entity_id), default=None)
        attacks = [(self.ability_value(info), aid, info) for aid, info in self.actions.items()
                   if info["damage"] and info.get("attack", True) and info.get("ready", True)
                   and self.affordable(info)
                   and ((info["economy"] == "ACTION" and self.actor.action_available)
                        or (info["economy"] == "BONUS_ACTION" and self.actor.bonus_action_available))]
        # When attacks are spent, retain the owned best range for next turn.
        if not attacks:
            attacks = [(self.ability_value(info), aid, info) for aid, info in self.actions.items()
                       if info["damage"] and info.get("attack", True) and info.get("ready", True)
                       and info["economy"] in {"ACTION", "BONUS_ACTION"} and self.affordable(info)]
        best = max(attacks, default=None, key=lambda row: (row[0], row[1]))
        self.attack_range = best[2]["range"] if best else self.bands[0][1]
        self.best_attack_value = best[0] if best else 0
        self.best_attack_id = best[1] if best else None
        # A guard should yield only when a legal move can actually put the best
        # owned strike in reach this turn. With no movement left (or a foe too
        # far away) ending the turn guarded is the right play; dashing into
        # reach without the action to strike just hands over a free attack.
        self.reaches_this_turn = bool(self.focus) and any(
            c.kind == "MOVE" and c.destination is not None and self.range_error(c.destination) == 0
            for c in context.legal_candidates)
        # Strikes offered from the current square: a move that enables an owned strike the
        # square cannot offer is the enabling follow-up, even when another strike is offered.
        self.offered_strikes = {c.source_definition_id for c in context.legal_candidates
                                if c.kind in {"ACTION", "BONUS_ACTION"}
                                and self.actions.get(c.source_definition_id, {}).get("damage")
                                and self.actions[c.source_definition_id].get("attack", True)
                                and not c.metadata.get("placement_ai_unavailable")
                                and c.metadata.get("target_knowledge") != "LAST_OBSERVED"}
        # Offered strikes, for joint action+bonus resource conflicts (targets are scored per candidate).
        # Resource conflicts depend on ability/economy, not on its many legal
        # aims. Retain every candidate in the controller; share only this fact.
        unique_offers = {}
        for c in context.legal_candidates:
            if (c.kind in {"ACTION", "BONUS_ACTION"} and c.source_definition_id in self.actions
                    and self.actions[c.source_definition_id]["damage"]
                    and self.actions[c.source_definition_id].get("attack", True)
                    and not c.metadata.get("placement_ai_unavailable")
                    and c.metadata.get("target_knowledge") != "LAST_OBSERVED"):
                unique_offers.setdefault((c.kind, c.source_definition_id), (c, self.actions[c.source_definition_id]))
        self.offers = tuple(unique_offers.values())
        self.has_strike = any(c.kind in {"ACTION", "BONUS_ACTION"} and
                              self.actions.get(c.source_definition_id, {}).get("attack", False)
                              and not c.metadata.get("placement_ai_unavailable")
                              and c.metadata.get("target_knowledge") != "LAST_OBSERVED"
                              for c in context.legal_candidates)

    def affordable(self, info):
        return all(self.actor.resources.get(rid, 0) >= cost for rid, cost in info["costs"])

    def target_value(self, target):
        # Only personally perceived/projected facts; no catalogue enemy builds.
        p = self.context.policy
        wound = (target.maximum_hp - target.current_hp) * 100 // max(1, target.maximum_hp)
        value = wound * p.target_priorities.get("LOW_HP_PRIMARY", 20) // 100
        if target.entity_id == self.context.team_behavior.focus_target_id:
            value += p.target_priorities.get("FOCUS_TARGET", 12)
        if target.concentration_source_id:
            value += self.weights.get("finish", 1)
        # A threatening foe adjacent to a wounded perceived friend merits pressure.
        value += sum(self.weights.get("ally_support", 1) for ally in self.allies
                     if ally.current_hp * 2 < ally.maximum_hp and _distance(ally.position, target.position) <= 5)
        return value - _distance(self.actor.position, target.position) // 15

    def resource_price(self, info):
        key = tuple(tuple(pair) for pair in info.get("costs", ()))
        if key in self._resource_prices:
            return self._resource_prices[key]
        penalty = 0
        for rid, cost in info.get("costs", ()):
            current = self.actor.resources.get(rid, 0)
            maximum = self.profile.get("maximums", {}).get(rid, current)
            # Four-round soft fight budget. Reaction reservation is soft too:
            # a decisive finishing attack can still spend it.
            turns = max(1, 5 - self.context.round_number)
            allowance = max(1, current // turns)
            reserve = max(self.context.policy.resource_reserves.get(rid, 0),
                          self.profile.get("reaction_reserve", {}).get(rid, 0))
            penalty += cost + max(0, cost - allowance) * 2
            if current - cost < reserve:
                penalty += min(6, maximum)
        price = penalty * self.weights.get("resource_use", 1)
        self._resource_prices[key] = price
        return price

    def rival_conflict(self, candidate):
        """Value an ACTION and a BONUS_ACTION forfeit when they share a resource pool and cannot both be paid.

        Only one of two competing strikes can be spent, so the weaker one's value is
        the opportunity cost of the stronger; the stronger keeps its margin.
        """
        key = (candidate.kind, candidate.source_definition_id)
        if key in self._conflicts:
            return self._conflicts[key]
        info = self.actions[candidate.source_definition_id]
        costs = {rid: int(cost) for rid, cost in info["costs"]}
        if not costs:
            return 0
        value = self.gross_value(info)
        worst = 0
        for other, rival_info in self.offers:
            if (other.kind == candidate.kind or other.source_definition_id == candidate.source_definition_id
                    or not {c.kind for c in (candidate, other)} == {"ACTION", "BONUS_ACTION"}):
                continue
            rival = {rid: int(cost) for rid, cost in rival_info["costs"]}
            shared = costs.keys() & rival.keys()
            if not shared or all(self.actor.resources.get(rid, 0) >= costs.get(rid, 0) + rival.get(rid, 0)
                                 for rid in shared):
                continue
            worst = max(worst, min(value, self.gross_value(rival_info)))
        self._conflicts[key] = worst
        return worst

    def ability_value(self, info, target=None):
        return self.gross_value(info, target) - self.resource_price(info)

    def gross_value(self, info, target=None):
        chance = info.get("hit_percent", 65)
        if target and target.armor_class and info.get("attack_bonus") is not None:
            chance = max(5, min(95, (21 + info["attack_bonus"] - target.armor_class) * 5))
        control_weight = self.context.policy.tactic_weights.get("control", self.weights.get("immediate_effect", 1))
        return (info.get("damage", 0) * chance * self.weights.get("immediate_effect", 1) // 100
                + info.get("control", 0) * control_weight + self.darkness_value(info, target))

    def darkness_value(self, info, target=None):
        """Spec §9.2 attack and light-denial terms, from perceived squares only. With no observation frame (the AI
        slices flag is off, or the creature has no own knowledge) nothing is perceived, so these terms score nothing."""
        weight = self.context.policy.tactic_weights.get("darkness", 0)
        if not weight or not self.has_frame:
            return 0
        value = 0
        if target is not None and info.get("damage"):
            # Whether the creature can still perceive the target is a creature-level answer (KnownCreature, DIRECT);
            # the square's light only says whether it stands in Dark for this creature (spec §9.2).
            perceived = target.entity_id in self.perceived_ids
            square = self.squares.get(_xyz(target.position))
            if not perceived:
                value -= weight
            elif square is not None and square.light == 0:
                value += weight
        # Making Darkness is worth it when a foe stands in bright light and this creature does not (its own square).
        if info.get("creates_darkness") and self.ambient is not None and self.ambient < 2:
            own = self.squares.get(_xyz(self.actor.position))
            foe_in_bright = any(getattr(self.squares.get(_xyz(a.position)), "light", None) == 2 for a in self.foes)
            if foe_in_bright and getattr(own, "light", None) != 2:
                value += weight
        return value

    def light_position_value(self, destination):
        """Spec §9.2 position terms for a destination square; unseen squares carry the unseen_ground cost."""
        tactic = self.context.policy.tactic_weights
        square = self.squares.get(_xyz(destination))
        if square is None:
            return 0
        if not square.known:
            return -tactic.get("unseen_ground", 0) * 4
        darkness = tactic.get("darkness", 0)
        # A square the creature perceives is inside its own sense reach (KnownSquare.known, spec §9.2).
        if square.light == 0:
            return darkness
        if square.light == 2:
            value = tactic.get("brightness", 0)
            # Spec §9.2 "a foe has line of sight", answered from this creature's knowledge: a foe it perceives (DIRECT)
            # within 60 ft (_distance is in feet). The detached planner reads no engine sight line, so the spec is
            # amended to say this; a hidden foe never moves the position value.
            if any(_distance(destination, a.position) <= 60 for a in self.foes if a.entity_id in self.perceived_ids):
                value -= darkness // 2
            return value
        return 0

    def range_error(self, position):
        if not self.focus:
            return 0
        distance = _distance(position, self.focus.position)
        # Dao positioning is authoritative, capped by the best affordable
        # attack's reach. It never buys an ideal Dao range with no attack.
        hi = min(self.attack_range, max(b[1] for b in self.bands))
        lo = min(hi, min(b[0] for b in self.bands))
        return max(0, lo - distance, distance - hi)

    def flanks(self, position, target):
        return target is not None and target.entity_id in self.profile.get("flank_positions", {}).get(
            _position_key(position), ())

    def movement_value(self, candidate):
        if not candidate.destination:
            return -80
        if not self.focus:
            # No hostile is perceived, so this plan has no range goal to move for.
            # A fixed veto here would outrank the character's own typed action
            # priorities (LOCK11: a neutral move ties with END_TURN and only an
            # explicit improvement picks it), so leave the native score to decide.
            return None
        before, after = self.range_error(self.actor.position), self.range_error(candidate.destination)
        value = (before - after) * max(1, self.weights.get("position", 1)) + self.light_position_value(candidate.destination)
        # No reward for walking within an equally good band. Arrival can unlock
        # this turn's best action, but does not assert LoS/LoE legality.
        # Arrival into the best owned range is the enabling follow-up only when this square cannot offer that strike.
        if before and not after and self.actor.action_available and self.best_attack_id not in self.offered_strikes:
            value += max(0, self.best_attack_value)
        now = sum(_distance(self.actor.position, a.position) <= 5 for a in self.foes)
        then = sum(_distance(candidate.destination, a.position) <= 5 for a in self.foes)
        if self.low:
            value += (now - then) * self.context.policy.tactic_weights.get("withdraw", self.weights.get("survival", 1)) * 5
        value -= max(0, then - 1) * self.weights.get("surround_avoid", 1) * 4
        cover_gain = int(bool(candidate.metadata.get("cover_from_nearest_hostile"))) - int(bool(self.profile.get("current_cover")))
        value += cover_gain * self.weights.get("cover", 0) * 4
        flank_gain = int(self.flanks(candidate.destination, self.focus)) - int(self.flanks(self.actor.position, self.focus))
        value += flank_gain * self.weights.get("ally_support", 1)
        risk = self.weights.get("avoidable_risk", 1)
        value -= int(bool(candidate.metadata.get("hazard_exposure") or candidate.metadata.get("zone_hazard_exposure"))) * risk * 18
        value -= len(candidate.metadata.get("reaction_exposure", ())) * risk * 8
        return value - max(1, candidate.movement_cost_ft // 5)

    def with_self_followups(self, scores, candidates):
        """Compare safe move + remaining self action, not move vs action.

        A safe, useful approach can precede an offered defensive guard; the
        next decision checks guard legality again. Other self actions keep their
        own priority rather than lending it to an unrelated move.
        """
        if not self.enabled or self.has_strike:
            return scores
        followups = {}
        for score in scores:
            c = candidates[score.candidate_id]
            # Preparation bonuses keep their existing before-movement priority.
            # Carry only an action; do not speculate that a setup bonus commutes.
            if (c.kind != "ACTION" or c.destination is not None
                    or not self.actions.get(c.source_definition_id, {}).get("guard")
                    or self.actions.get(c.source_definition_id, {}).get("setup")
                    or c.metadata.get("placement_picker") or c.metadata.get("self_harm")
                    or any(t != self.actor.entity_id for t in c.target_ids)
                    or any(p.component in {"free_preparation", "posture", "placement_admission"} for p in score.components)
                    or self.actions.get(c.source_definition_id, {}).get("damage")
                    or c.metadata.get("expected_damage")):
                continue
            followups[c.kind] = max(followups.get(c.kind, 0), score.total)
        carry = sum(followups.values())
        if carry <= 0:
            return scores
        # Protected native receipts (search, flight safety/expiry) keep their
        # authoritative total: adding the guard carry would lift a search move
        # over the equal-priority standing action a prone searcher must take.
        protected = {"flight_support", "flight_expiry", "search_unknown_opponent",
                     "posture", "free_preparation", "placement_admission"}
        result = []
        for score in scores:
            c = candidates[score.candidate_id]
            safe = not (c.metadata.get("hazard_exposure") or c.metadata.get("zone_hazard_exposure")
                        or c.metadata.get("reaction_exposure"))
            if (c.kind == "MOVE" and safe and score.total > 0
                    and not any(p.component in protected for p in score.components)):
                component = ComponentScore(component="move_then_self_action", value=carry,
                    explanation=dao_note(self.context) + ". Improve position safely, then keep the offered action for yourself.")
                score = score.model_copy(update={"total": score.total + carry,
                    "components": (*score.components, component)})
            result.append(score)
        return result

    def score(self, candidate, legacy):
        if not self.enabled:
            return legacy
        # Native safety, support expiry, search, standing and free setup remain
        # authoritative. Those short-circuit receipts must not be reweighted.
        protected = {"flight_support", "flight_expiry", "search_unknown_opponent", "posture",
                     "free_preparation", "placement_admission"}
        if any(c.component in protected for c in legacy.components):
            return legacy
        if candidate.metadata.get("placement_evaluation"):
            from .gate2_runtime_models import LegalCandidate
            preview = LegalCandidate.model_validate(candidate.metadata["placement_evaluation"])
            return self.score(preview, legacy).model_copy(update={"candidate_id": candidate.candidate_id})
        remove = set()
        value = 0
        reason = "Balance the Dao's effect, target, follow-up and remaining fight resources."
        if candidate.kind == "MOVE":
            # Native flight scoring already measures range/safety with actual
            # prospective geometry. Keep it rather than infer aerial reach.
            remove = {"position", "tactical_position", "avoidable_risk", "survival", "policy_sequence"}
            if candidate.metadata.get("flight_tactics"):
                from .gate4_controller import native_flight_position_value
                remove.remove("avoidable_risk")
                native = next((c.value for c in legacy.components if c.component == "flight_position"), 0)
                desired = native_flight_position_value(candidate, approach_melee=(
                    not self.has_strike and min(self.attack_range, max(hi for _, hi in self.bands)) <= 5
                    and (not self.low or not self.allies)))
                value = desired - native - max(1, candidate.movement_cost_ft // 5)
                if (self.actor.action_available and self.best_attack_value
                        and self.best_attack_id not in self.offered_strikes
                        and self.range_error(self.actor.position) > 0
                        and self.range_error(candidate.destination) == 0):
                    # Same enabling follow-up as movement_value: this route puts
                    # the best owned strike in reach while the current square
                    # cannot offer it, so the turn's attack rides on the move.
                    value += self.best_attack_value
                progress = (self.range_error(self.actor.position)
                            - self.range_error(candidate.destination))
                gains_cover = candidate.metadata.get("cover_from_nearest_hostile") and not self.profile.get("current_cover")
                if value > 0 and progress <= 0 and not gains_cover:
                    # The approach reward is per candidate; without a per-turn
                    # memory it paid again for every one-square hop and
                    # altitude change, so a flier could shuffle in place for a
                    # whole turn. A positive flight value now requires closing
                    # the error to the best affordable attack (or gaining
                    # cover); otherwise it is a no-progress step.
                    value = -max(1, candidate.movement_cost_ft // 5)
                if candidate.metadata.get("zone_hazard_exposure") and not candidate.metadata.get("hazard_exposure"):
                    value -= 18 * self.weights.get("avoidable_risk", 1)
            else:
                value = self.movement_value(candidate)
                if value is None:
                    return legacy
            reason = "Move only to improve attack range, cover, an ally's flank, or safety."
        elif candidate.kind in {"END_TURN", "HOLD_POSITION"}:
            remove = {"policy_sequence"}
            value = -10 if candidate.kind == "HOLD_POSITION" else 0
        else:
            info = self.actions.get(candidate.source_definition_id)
            guard = bool(info and info.get("guard"))
            # No strike is offered only because the best attack is out of reach,
            # and there is no ally who could close instead. A guard then only
            # stalls the fight to the round cap (round-4 flier draws: both sides
            # at about 10 HP, ten feet apart, Dodging every turn). A creature
            # that clearly leads the HP race has no reason to force the
            # exchange, so it may keep the guard (round-4 melee seed 3: 50 vs
            # 15 HP, waiting kept the win while closing traded it away).
            ahead = bool(self.focus) and self.actor.current_hp * 4 >= self.focus.current_hp * 5
            closing = (guard and not self.has_strike and not self.allies
                       and self.range_error(self.actor.position) > 0 and not ahead
                       and self.reaches_this_turn)
            if guard and self.has_strike and not self.allies:
                # Alone on its side, guarding cannot win the fight: nobody else
                # will land the killing blow. Pressing the offered strike is the
                # only path to victory, so both the guard's policy priority and
                # the low-HP survival bonus must not outrank it. (Round-4 bench:
                # every melee/flier loss was Tricky guarding from about 40% HP
                # until it died without ever attacking again.)
                remove |= {"character_policy", "survival"}
            elif closing:
                remove |= {"character_policy", "survival"}
            elif guard and self.has_strike and not self.low:
                # The Dao's guard preference is a fallback for when nothing can
                # strike, or the creature is critical. While an attack is on
                # offer, the defensive action must not outrank it on priority.
                remove.add("character_policy")
            if self.has_strike and candidate.source_definition_id in _NOT_A_STRIKE:
                # Spending the Action on Dash (or Dodge/Disengage when their
                # guard info is absent) forfeits the offered strike, so its
                # policy priority must not outrank that strike either.
                remove.add("character_policy")
            if info and info.get("defense") and not self.has_strike:
                # A blind Dash spends the attack before discovering whether a
                # creature is there. Explore with normal movement first (the
                # native search receipt retains priority), then protect yourself
                # until next turn instead of sprinting into an unknown attack.
                # Dao survival still determines how strongly to prefer this.
                if not closing:
                    value += 6 * self.weights.get("survival", 1)
                reason = "Protect yourself until your next turn; no useful attack is offered here."
            if info and (info["damage"] or info["control"] or info.get("area_control")
                         or info.get("setup") or info.get("too_late") or candidate.metadata.get("useful_recovery") is not None):
                # Unknown native effects keep their existing estimate; a zero
                # own-sheet hint must not erase a supported control/area value.
                # Native option/placement receipts refine the owned ability's
                # estimate (e.g. number of perceived creatures in an area).
                info = {**info, "damage": int(candidate.metadata.get("expected_damage", info["damage"]) or 0),
                        "control": max(info["control"],
                                       info.get("area_control", 0) if candidate.metadata.get("hostiles_in_area") else 0)}
                remove = {"immediate_effect", "resource_use", "rider_utility"}
                target = next((a for a in self.foes if a.entity_id in candidate.target_ids), None)
                if candidate.metadata.get("target_knowledge") == "LAST_OBSERVED":
                    # A remembered square is a possible aim, not a known hit,
                    # wounded foe or control target.
                    value = -self.resource_price(info)
                else:
                    value = self.ability_value(info, target)
                    if target:
                        value += self.target_value(target)
                    # Areas have a square aim, not target_ids. Price their
                    # actual known recipients as well: otherwise an affordable
                    # stronger release can never earn the Dao's finishing
                    # preference. Remembered creatures earn no HP prediction.
                    damage_by_id = candidate.metadata.get("hostile_damage_by_id", {})
                    for foe in self.foes:
                        if (foe.entity_id not in damage_by_id or
                                foe.entity_id not in self.profile.get("located_hostiles", ())):
                            continue
                        value += self.target_value(foe)
                        if damage_by_id[foe.entity_id] >= foe.current_hp + foe.temporary_hp:
                            value += 20 * self.weights.get("finish", 1) * info.get("hit_percent", 65) // 100
                    if info.get("setup"):
                        repeated = (candidate.source_definition_id in self.profile.get("active_sources", ())
                                    or any(c in self.actor.conditions for c in info.get("conditions", ())))
                        if repeated:
                            value = -1000
                            remove |= {"character_policy", "policy_sequence"}
                        elif self.actor.action_available and self.has_strike and candidate.kind == "BONUS_ACTION":
                            # The strike that follows it carries its target's worth as well.
                            value += max(0, self.best_attack_value) + (max(0, self.target_value(self.focus)) if self.focus else 0) + self.context.policy.tactic_weights.get("setup", self.weights.get("character_policy", 1))
                    if info.get("too_late"):
                        value = -1000
                        remove |= {"character_policy", "policy_sequence"}
                    support = candidate.metadata.get("useful_recovery") or ()
                    if support:
                        remove.add("ally_support")
                    value += sum((int(r["healing_hp"]) + int(r["temporary_hp"])) * (
                        self.weights.get("immediate_effect", 1) +
                        (self.weights.get("ally_support", 1) if r["target_id"] != self.actor.entity_id else 0))
                        for r in support)
        components = [c for c in legacy.components if c.component not in remove]
        components.append(ComponentScore(component="tactics", value=int(value),
                                         explanation=dao_note(self.context) + ". " + reason))
        if candidate.kind in {"ACTION", "BONUS_ACTION"} and self.actions.get(candidate.source_definition_id, {}).get("damage"):
            conflict = self.rival_conflict(candidate)
            if conflict:
                components.append(ComponentScore(component="joint_turn_conflict", value=-int(conflict),
                    explanation=dao_note(self.context) + ". A competing action or bonus strike uses the same resources this turn; only one can be paid."))
        return legacy.model_copy(update={"components": tuple(components), "total": sum(c.value for c in components)})


# ---- folded from combat/ext/ai_restraint.py (ENGINEIN3B) ----
_MEMO = "_ai_close_in_memo"  # on the engine, not in the game: what the last decision worked out (see _close_in)
_STRIKE_MEMO = "_ai_strike_memo"  # likewise, for whether the summon has an attack to make (see _can_strike)
_FREE_SETTING = "ai_restraint_setting:"  # turn-scoped declaration history; values are persisted integers
_STAY = (CandidateKind.END_TURN, CandidateKind.HOLD_POSITION)
_DASH = "system:combat.dash"
_NOT_A_STRIKE = ("system:combat.dodge", "system:combat.disengage", _DASH)  # what the engine offers in place of an attack

_HARMFUL = {"attack", "damage", "extra_damage", "save", "forced_movement"}


def spare_friendly_reaction_subject(engine: Any, reactor: Any, other: Any, row: dict[str, Any]) -> bool | None:
    """Automatic optional retaliation never harms an ally or neutral creature.

    Manual Ask-me remains the player's choice. Free mandatory passives and
    defensive benefits retain their rules. No row ID or ability name is used.
    """
    if other is None or (row.get('free') and not row.get('optional')) or row.get('reaction_target') == 'creature_in_reach':
        return None
    if row.get('ask') and reactor.entity_id in (getattr(engine, 'typed_ask_reactors', ()) or ()):
        return None
    from .relations import relation, ENEMY
    if relation(engine, reactor, other) == ENEMY:
        return None
    from .area_safety import harmful_recipients
    from .gate2_runtime_models import ActionDefinition, EconomyKind
    from .typed_executor import Context
    typed = {'source': row['feature_id'], 'effects': row.get('effects') or [],
             'numbers': row.get('numbers') or {}, 'duration': {'kind': 'instant'},
             'triggering_source_id': other.entity_id}
    action = ActionDefinition(source_definition_id=row['feature_id'], display_name=row.get('name') or 'Reaction',
        owner_id=reactor.entity_id, economy=EconomyKind.REACTION, resolution_kind='TYPED',
        target_kind='HOSTILE_ENTITY', parameters={'typed': typed})
    ctx = Context(engine, reactor, action, None, typed, [other], other)
    if other.entity_id in harmful_recipients(ctx, typed['effects']):
        return False
    return None


def _action_effects(action: Any) -> list[dict[str, Any]]:
    typed = ((getattr(action, "parameters", None) or {}).get("typed") or {})
    return [e for e in typed.get("effects") or [] if isinstance(e, dict)]


def _self_only(action: Any) -> bool:
    """Cast on itself, touching no enemy now: a retaliation it carries (Sand Shell hurts an attacker) or a bonus to its own
    damage (Battle Cadence) is part of the buff, not an attack. An action that targets SELF has no other target, so an effect
    aimed at "the target" is aimed at the actor: a damage rider that fires on a later hit (Lightning-God Body's
    extra_damage) is part of the buff too, and re-casting it while it lasts only spent the pool (hunt 74)."""
    if getattr(action, "target_kind", "") != "SELF":
        return False
    return not any(e.get("type") in ("attack", "save") or
                   (e.get("type") in _HARMFUL and e.get("applies_to") not in (None, "self", "target", "attacker"))
                   for e in _action_effects(action))


def _has_own_attack(engine: Any, actor: Any) -> bool:
    if any("disarmed" in c.condition_id for c in actor.conditions.values()):
        # A natural weapon or Iron Fist strike keeps it armed; the shared 1 + Strength Unarmed Strike does not (an improvised
        # weapon hits harder, and grabbing one is a free object interaction).
        return any(".natural." in a.source_definition_id and ((a.parameters or {}).get("typed") or {}).get("source") != "unarmed_strike"
                   for a in engine.action_catalog.values() if a.owner_id == actor.entity_id)
    return any(a.owner_id == actor.entity_id and ".improvised." not in a.source_definition_id
               and ((a.parameters or {}).get("typed") or {}).get("weapon") for a in engine.action_catalog.values())


def _reach_ft(engine: Any, actor: Any) -> int:
    """How far its own attacks against an enemy reach."""
    return max((int(a.range_ft or 5) for a in engine.action_catalog.values()
                if a.owner_id == actor.entity_id and str(a.target_kind).endswith("HOSTILE_ENTITY")), default=5)


def _enemy_in_reach(engine: Any, actor: Any) -> bool:
    reach = _reach_ft(engine, actor)
    return any(other.active and other.team_id != actor.team_id and engine._distance_actor_to_actor(actor, other) <= reach
               for other in roster(engine, actor))


def _has_attack(engine: Any, actor: Any) -> bool:
    """It has an action against an enemy at all; a Ghost Lantern has none, so nothing sends it toward one."""
    return any(a.owner_id == actor.entity_id and str(a.target_kind).endswith("HOSTILE_ENTITY") for a in engine.action_catalog.values())


def _nearest_ft(engine: Any, actor: Any, foe_ids: tuple[str, ...], at: Any = None, *, known_roster: Any = None) -> int:
    """How far the nearest of the enemies is from the actor's footprint, standing where it is or at ``at``."""
    known = {other.entity_id: other for other in (roster(engine, actor) if known_roster is None else known_roster)}
    return min((engine._distance_actor_to_actor(actor, known[foe_id], actor_position=at)
                for foe_id in foe_ids if foe_id in known), default=10**9)


class _Walk(NamedTuple):
    foe_ids: tuple[str, ...]  # the enemies still up (ids: a transaction that fails puts back copies of the actors)
    here: int  # feet to the nearest of them now
    reach: int  # feet its own attacks reach
    hazard: Callable[[Any], bool] | None  # whether a step ending at a position exposes it to a zone's damage (None: none would)
    offered: bool  # some step on the menu ends nearer than that, and not perilous (see _step)
    known_roster: tuple[Any, ...] | None = None  # immutable decision-local geometry, never saved


def _step(engine: Any, actor: Any, walk: _Walk, destination: Any) -> tuple[int, bool]:
    """How far the nearest enemy is from ``destination``, and whether ending a step there is perilous: in a zone that would
    hurt it (one it does not stand in already) with nothing to strike at -- no enemy in reach from there, or no Action left
    to strike with -- so the damage comes at the start of its next turn for nothing."""
    nearest = _nearest_ft(engine, actor, walk.foe_ids, destination, known_roster=walk.known_roster)
    return nearest, walk.hazard is not None and walk.hazard(destination) and not (actor.action_available and nearest <= walk.reach)


def _toward(engine: Any, actor: Any, walk: _Walk, destination: Any) -> bool:
    nearest, perilous = _step(engine, actor, walk, destination)
    return nearest < walk.here and not perilous


def _dash_opens_a_step(engine: Any, actor: Any, walk: _Walk) -> bool:
    """Whether the Movement a Dash adds would let it take a step toward the enemy that the menu has none of now (round the
    end of a wall, the last square of difficult ground); in a dead end it opens nothing and the Dash only spends its Action.
    Listed as the engine lists a move (combat/gate2_engine.py _movement_candidates), with the Movement it would then have."""
    speed = engine._effective_speed(actor)
    if speed <= 0:
        return False
    cells = engine.grid.reachable(actor.position, movement_ft=(actor.movement_remaining_ft + speed) // engine._drag_multiplier(actor),
                                  occupied_cells=engine._occupied_cells_except(actor.entity_id, observed=enabled(engine)),
                                  difficult_cells=engine._hostile_difficult_cells(actor), footprint=engine._footprint(actor))
    # The Dash takes its Action, so from a square in a zone that would hurt it there is nothing to strike with, in reach or not.
    return any(_nearest_ft(engine, actor, walk.foe_ids, cell, known_roster=walk.known_roster) < walk.here
               and not (walk.hazard is not None and walk.hazard(cell)) for cell in cells)


def _close_in(engine: Any, actor: Any, candidate: Any) -> _Walk | None:
    """What an acting summon with Movement left, an attack of its own and no enemy in reach has to walk toward; None when
    it has nothing to close in on. Asked about every candidate of a decision (a move list runs to hundreds), so it is
    worked out once per decision and kept on the engine (not in the game state, nothing saved or replayed)."""
    key = (candidate.decision_id, actor.entity_id, actor.movement_remaining_ft, actor.position.x, actor.position.y, enabled(engine))
    memo = getattr(engine, _MEMO, None)
    if memo is not None and memo[0] == key:
        return memo[1]
    walk = None
    if _has_attack(engine, actor) and not _enemy_in_reach(engine, actor):
        foes = tuple(other for other in roster(engine, actor) if other.active and other.team_id != actor.team_id)
        foe_ids = tuple(other.entity_id for other in foes)
        if foe_ids:
            from . import zones

            # Snapshot the knowledge projection once, not for every movement cell.
            # Historical fights still resolve IDs against the restored real roster.
            known = tuple(other.model_copy(deep=True) for other in foes) if enabled(engine) else None
            walk = _Walk(foe_ids, _nearest_ft(engine, actor, foe_ids, known_roster=known), _reach_ft(engine, actor),
                         zones.hazard_test(engine, actor), False, known)
            # The menu's own steps (frightened, grappled, walled in: whatever the engine leaves out is not counted).
            walk = walk._replace(offered=any(move.kind == CandidateKind.MOVE and move.actor_id == actor.entity_id and move.destination is not None
                                             and _toward(engine, actor, walk, move.destination) for move in engine.legal_candidates()))
    setattr(engine, _MEMO, (key, walk))
    return walk


def _is_strike(engine: Any, actor: Any, candidate: Any) -> bool:
    """An attack of its own on an enemy that the AI's menu keeps (combat/gate4_context.py for_ai drops what is inert or
    player-only, an area aimed at no one and a teleport; _allowed drops what it would not cast again), so the menu is never
    left without it."""
    if candidate.kind != CandidateKind.ACTION or candidate.actor_id != actor.entity_id or not candidate.target_ids:
        return False
    action = engine.action_catalog.get(candidate.source_definition_id)
    if action is None or action.owner_id != actor.entity_id or not str(action.target_kind).endswith("HOSTILE_ENTITY"):
        return False
    parameters, metadata = action.parameters or {}, candidate.metadata or {}
    if parameters.get("inert") or parameters.get("player_only") or metadata.get("empty_area") or metadata.get("teleport"):
        return False
    return _allowed(engine, actor, candidate, action) is not False  # (an attack is no step or Dodge, so this does not come back here)


def _can_strike(engine: Any, actor: Any) -> bool:
    """Whether the summon has an attack it can make right now: its Action to use and one of its own attacks legal against an
    enemy (in reach, in sight, not the creature that charmed it). Asked about every candidate of a decision (a move list runs
    to hundreds), so it is worked out once and kept on the engine, as _close_in does, under the decision's own numbers."""
    key = (engine.state.state_version, engine.state.event_sequence, actor.entity_id, actor.action_available,
           actor.movement_remaining_ft, actor.position.x, actor.position.y, enabled(engine))
    memo = getattr(engine, _STRIKE_MEMO, None)
    if memo is not None and memo[0] == key:
        return memo[1]
    strike = actor.action_available and _enemy_in_reach(engine, actor) and any(_is_strike(engine, actor, c) for c in engine.legal_candidates())
    setattr(engine, _STRIKE_MEMO, (key, strike))
    return strike


def note_free_setting(engine: Any, actor: Any, action: Any, candidate: Any, intent: Any) -> None:
    """Remember this free declaration, not an actor-wide allowance.

    Different source/target declarations are independent. Repeating one without
    intervening gameplay is still legal, but must not outrank taking a turn.
    Manual declarations participate too, so handing control to AI cannot loop.
    activation_end also runs for a declaration that was canceled, vetoed or
    failed. Only a declaration whose activation completed counts; the engine
    marks that before this hook runs. A sub-choice the person or AI declined
    still completes the declaration, so it still counts.
    """
    if getattr(engine, "_activation_stored_intent", None) != getattr(intent, "intent_id", None):
        return
    if _is_free_setting(action):
        actor.turn_flags[setting_history_key(candidate)] = 1


def _is_free_setting(action: Any) -> bool:
    """Classify real free selections, not inert rules references, for AI history."""
    from .settings_service import is_setting_action
    return is_setting_action(action) and not action.parameters.get("inert")


def setting_history_key(candidate: Any) -> str:
    """Stable identity of a declaration, independent of decision/state versions."""
    from .canonical import canonical_sha256
    return _FREE_SETTING + canonical_sha256({
        "source": candidate.source_definition_id, "targets": list(candidate.target_ids)})


def reset_setting_history(engine: Any, event_type: str, kwargs: dict[str, Any]) -> None:
    """A non-setting intent (an action, a bonus action, a move) reopens setup after gameplay. Accepting a free
    setting_only declaration is not gameplay: it keeps the history of every other declaration, so A, B, A cannot
    loop back to A as if it were new."""
    if event_type != "INTENT_ACCEPTED":
        return
    if _is_free_setting(engine.action_catalog.get(kwargs.get("source_definition_id"))):
        return
    actor = engine.state.actors.get(kwargs.get("actor_id"))
    if actor is not None:
        for key in list(actor.turn_flags):
            if key.startswith(_FREE_SETTING):
                del actor.turn_flags[key]


def free_setting_metadata(actor: Any, candidate: Any, action: Any) -> dict[str, int]:
    """AI-only projection of its own declaration history; never removes a choice."""
    if _is_free_setting(action) and actor.turn_flags.get(setting_history_key(candidate)):
        return {"ai_repeated_setting": 1}
    return {}


# Same cliff as a repeated committed Hold (combat/gate4_controller.py `special -= 10000`): a repeat sorts below any act or End turn.
REPEATED_SETTING_PENALTY = 10000


def repeated_setting_value(context: Any, candidate: Any, option_ids: tuple[str, ...]) -> Any:
    """An already-made free selection has no new preparation value."""
    if not candidate.metadata.get("ai_repeated_setting"):
        return None
    from .gate4_models import ComponentScore
    return (ComponentScore(component="repeated_setting", value=-REPEATED_SETTING_PENALTY,
        explanation="This declaration was already made; act or end the turn before repeating setup."),)


def restraint(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    try:
        return _allowed(engine, actor, candidate, action)
    except Exception:  # never let a restraint rule stop the AI from choosing
        return None


def _price(costs: Any) -> int:
    return sum(int(cost) for _pool, cost in costs)


def _allowed(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    source = candidate.source_definition_id
    summon = actor.summon or {}
    acting = summon.get("commanded") or summon.get("command") == "free"  # commanded now, or a tamed beast that needs none
    if source in ("system:combat.dodge", "system:combat.disengage") and acting and actor.movement_remaining_ft > 0 \
            and not _enemy_in_reach(engine, actor) and (not enabled(engine) or any(
                other.active and other.team_id != actor.team_id for other in roster(engine, actor))):
        return False  # it closes in rather than Dodge or Disengage where no enemy can reach it (the command would be wasted)
    kind = getattr(candidate, "kind", None)
    if acting and (kind == CandidateKind.MOVE or kind in _STAY or source in _NOT_A_STRIKE) and _can_strike(engine, actor):
        return False  # it has an attack to make: no step, Dodge, Dash or ended turn in its place (the attack itself stays)
    if acting and actor.movement_remaining_ft > 0 and (kind == CandidateKind.MOVE or kind in _STAY or source == _DASH):
        walk = _close_in(engine, actor, candidate)
        if walk is not None:
            if kind == CandidateKind.MOVE and candidate.destination is not None:
                nearest, perilous = _step(engine, actor, walk, candidate.destination)
                if perilous or (walk.offered and nearest >= walk.here):
                    return False  # into a zone that would hurt it with nothing to strike at, or a step that leaves it no nearer
            elif walk.offered:
                if kind in _STAY:
                    return False  # it walks toward the enemy rather than end its turn (or Hold) with one out of reach
            elif source == _DASH and not _dash_opens_a_step(engine, actor, walk):
                return False  # no step toward the enemy even with the Movement a Dash adds: it would only spend its Action
    if action is None:
        return None
    if free_setting_metadata(actor, candidate, action):
        return None  # a repeated free declaration is a scoring preference (repeated_setting), never a veto
    if source.endswith(".improvised.grab"):
        return not _has_own_attack(engine, actor)
    from . import concentration

    typed = (action.parameters or {}).get("typed") or {}
    # A persistent hazard under a teammate can hurt it every turn. Instant
    # areas retain the scorer's tradeoff; delayed hazards require a safe aim.
    if typed.get('zone_spec') and int((candidate.metadata or {}).get('unavoidable_allies_in_area') or 0):
        return False
    technique = concentration.technique_of(engine, source)
    same = lambda other: bool(other) and concentration.technique_of(engine, str(other)) == technique  # noqa: E731
    # Recipient-aware Melds already passed senses' grant/upgrade check.
    # Holding the same technique does not make a new recipient or a paid HP
    # offer redundant. Keep that admission authoritative in the AI context too.
    if (action.parameters or {}).get("meld_runtime") != 2 and (typed.get("duration") or {}).get("concentration") and any(same(held) for held in concentration.sources(actor)):
        return False
    if (typed.get("duration") or {}).get("concentration") and not concentration.free_slot(engine, actor):
        # Starting it ends one it holds: not for something that costs no more than that one did.
        held = [engine.action_catalog[other].costs for other in concentration.sources(actor) if other in engine.action_catalog]
        if held and _price(action.costs) <= min(map(_price, held)):
            return False
    if (action.parameters or {}).get("summon_group"):
        from .summons import called
        creatures = called(engine, actor, action.parameters["summon_group"])
        if creatures and all(creature.active and creature.current_hp * 2 >= creature.maximum_hp for creature in creatures):
            return False  # calling it again would only bring back the creature that already stands there
    def same_activation(zone: Any) -> bool:
        if not same(zone.source_definition_id):
            return False
        origin = engine.action_catalog.get(zone.source_definition_id)
        # A technique may expose different operations on its persistent object.
        # Sharing its source does not make directing it another activation of
        # the action that created it. Preserve the old restraint when an older
        # saved zone has no catalogued creation action to compare.
        return origin is None or tuple(e.get("type") for e in _action_effects(origin)) == tuple(e.get("type") for e in _action_effects(action))

    zones = [z for z in getattr(engine.state, "zones", {}).values()
             if z.active and z.owner_id == actor.entity_id and same_activation(z)]
    if zones:
        from .target_knowledge import actors_for
        hostiles = {(a.position.x, a.position.y) for a in actors_for(engine, actor) if a.active and a.team_id != actor.team_id}
        catching = any((cell.x, cell.y) in hostiles for zone in zones for cell in zone.affected_cells)
        if catching or not int((candidate.metadata or {}).get("hostiles_in_area") or 0):
            return False
    if _self_only(action):
        effects = _action_effects(action)
        if actor.temporary_hp >= max(1, actor.maximum_hp // 10) and \
                any(e.get("type") == "temp_hp" and e.get("applies_to") in (None, "self") for e in effects):
            return False  # recast once the shell is nearly gone
        if not action.parameters.get('ai_state_transition') and (
                any(c.source_actor_id == actor.entity_id and same(c.source_definition_id) for c in actor.conditions.values()) or
                any(same(m.source_definition_id) and not m.consumed for m in actor.modifiers.values())):
            return False
    elif len(candidate.target_ids) == 1 and not action.parameters.get("expected_damage"):
        effects = _action_effects(action)
        subject = engine.state.actors.get(candidate.target_ids[0])
        if (subject is not None and not any(e.get("stacking") or e.get("type") in ("attack", "healing", "temp_hp") for e in effects)
                and any(c.source_actor_id == actor.entity_id and same(c.source_definition_id) for c in subject.conditions.values())):
            return False  # what it would leave on that creature is still there
    return None
