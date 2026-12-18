from __future__ import annotations

from .relations import relation, ALLY, ENEMY
from .read_queries import candidate_pass

import copy
import json
import uuid
from contextlib import contextmanager, nullcontext
from pathlib import Path
from typing import Any, Iterable

from .canonical import canonical_sha256
from .choice_authority import choice_authority_status, choice_domains_for, validate_option_selection
from .diagnostics import ActionRefused, RecoveryDisposition, error
from .control_flow import CheckpointError, RESPONSE_FRAME, ResponseFailure
from .footprint_registry import ACTOR_FOOTPRINTS, resolve_actor_footprint
from .footprints import ActorFootprintDefinition
from .gate2_grid import SquareGrid
from .gate2_rolls import DeterministicRollAuthority
from .gate2_runtime_content import ACTIONS, ACTORS, BASIC_MELEE, REACTION_PARAMETERS, AN, BAI, CUI, LEE, LING
from .gate2_runtime_models import (
    ActionDefinition,
    ActionIntent,
    ActorState,
    CandidateAreaProjection,
    CandidateKind,
    CombatEvent,
    ConditionInstance,
    ConcentrationState,
    DiceSpec,
    EconomyKind,
    LegalCandidate,
    MatchState,
    ModifierInstance,
    PendingResolution,
    Position,
    ReactionDecision,
    RollRecord,
    RuntimeExport,
    TerminalKind,
    TerminalResult,
    ZoneState,
)

SYSTEM_MATCH = "system:combat.match"
SYSTEM_INITIATIVE = "system:combat.initiative"
SYSTEM_TURN = "system:combat.turn"
SYSTEM_MOVE = "system:combat.movement"
SYSTEM_HAZARD = "system:battlefield.qi_hazard"
SYSTEM_OPPORTUNITY = "system:combat.opportunity_attack"
SYSTEM_CONCENTRATION = "system:combat.concentration"
SYSTEM_DEFEAT = "system:combat.nonlethal_defeat"
SYSTEM_VICTORY = "system:combat.victory"
SYSTEM_ACTIONS = ("system:combat.dodge", "system:combat.dash", "system:combat.disengage")
SYSTEM_EXPIRATION = "system:combat.expiration"
SYSTEM_COMPANION_DEFAULT = "system:combat.companion_default"

GATE1_REGISTRY_SHA256 = "c3ed7fa15650d105fe375a2b6f3a1caf00a5ebc01ea8ffc1c23608dea6d403b1"

# The one d4 that Qi hazard damage and the 1d4 attack penalty roll.
ONE_D4 = DiceSpec(count=1, sides=4, modifier=0)
# "Cannot benefit from half cover". The engine applies and reads it; plug-ins import this name.
NO_HALF_COVER = "condition:core.no_half_cover"


def ai_candidate_vetoed(engine: Any, actor: ActorState, candidate: LegalCandidate, action: ActionDefinition | None) -> bool:
    """Whether an engine rule keeps a computer-run fighter from choosing this candidate (the player still may).

    Every rule is asked (no short-circuit, as the ai_candidate_allowed hook did); a rule vetoes by returning False.
    """
    from . import ai_tactics
    from . import spatial_areas, area_safety, life_state, mounts
    from . import carry

    args = (engine, actor, candidate, action)
    replies = (
        ai_tactics.restraint(*args),
        area_safety.ai_only_against_foes(*args),
        carry.ai_grip_choice(*args),
        life_state.dead_ai(*args),
        mounts.offered_ai(*args),
        spatial_areas.useful_translation(*args),
    )
    return any(reply is False for reply in replies)


def turn_start_rules(engine, actor) -> None:
    """The engine's start-of-turn rules, in gate2's fixed order.

    Each rule runs through typed_reactions.dispatch (the boundary the old
    turn_start hook dispatch used). Stops at once when the fight is over:
    checked before the first rule and after every rule that sets
    ``terminal_result``.
    """
    from . import (
        object_rules, senses, zones, condition_text, save_context, on_hit_data, terrain_materials, life_state,
        relations, objects, effect_endings,
    )
    from . import typed_executor as spatial_absence
    from . import typed_executor
    from . import penalty_instances
    from . import area_safety
    from . import settings_service
    from . import terrain_patches
    from . import object_interaction
    from . import item_uses
    from .typed_reactions import dispatch

    def over() -> bool:
        return engine.state.terminal_result is not None

    if over():
        return
    dispatch(condition_text.periodic, engine, actor)
    if over():
        return
    dispatch(life_state._turn_start, engine, actor)
    if over():
        return
    dispatch(area_safety._turn_started, engine, actor)
    if over():
        return
    dispatch(periodic_damage, engine, actor)
    if over():
        return
    dispatch(turn_restores, engine, actor)
    if over():
        return
    dispatch(relations.turn_start, engine, actor)
    if over():
        return
    dispatch(senses.senses_end, engine, actor)
    if over():
        return
    dispatch(terrain_materials.aura_expires, engine, actor)
    if over():
        return
    dispatch(effect_endings.turn_started, engine, actor)
    if over():
        return
    dispatch(effect_endings.suppressed_effects_return_at_start, engine, actor)
    if over():
        return
    dispatch(zones.patch_ends, engine, actor)
    if over():
        return
    dispatch(on_hit_data.expired_singleton_hp, engine, actor)
    if over():
        return
    dispatch(typed_executor.reconcile_turn, engine, actor)
    if over():
        return
    dispatch(penalty_instances.sweep, engine, actor)
    if over():
        return
    dispatch(object_rules.start_expiry, engine, actor)
    if over():
        return
    dispatch(objects._turn_start, engine, actor)
    if over():
        return
    dispatch(objects.expire_marks, engine, actor)
    if over():
        return
    dispatch(save_context.ongoing_turn_start, engine, actor)
    if over():
        return
    dispatch(typed_executor.start, engine, actor)
    if over():
        return
    dispatch(settings_service.ai_setting_defaults_at_turn_start, engine, actor)
    if over():
        return
    dispatch(spatial_absence.retry_return, engine, actor)


def _turn_end_event(engine, actor) -> None:
    """EVENTSEAM2: on_event rows hear "turn_end" before the turn's own cleanups run."""
    from .typed_reactions import on_event
    on_event(engine, {"kind": "turn_end", "actor": actor, "subject": actor})


def turn_end_rules(engine, actor) -> None:
    """The engine's end-of-turn rules, in gate2's fixed order, each through typed_reactions.dispatch.

    No terminal check: the ending turn's own cleanup runs to its end.
    """
    from . import (
        asset_anchor_runtime, object_rules, penalty_instances, save_context, typed_executor,
        prefight as spirit_traditions, action_text as escape_options, condition_text, area_safety, on_hit_data,
        effect_endings,
    )
    from .typed_reactions import dispatch

    dispatch(_turn_end_event, engine, actor)
    dispatch(condition_text.repeat_one, engine, actor)
    dispatch(spirit_traditions.restore_suppressed, engine, actor)
    dispatch(area_safety._turn_ended, engine, actor)
    dispatch(turn_end_restores, engine, actor)
    dispatch(repeat_saves, engine, actor)
    dispatch(reroll_burns, engine, actor)
    dispatch(effect_endings.turn_ended, engine, actor)
    dispatch(effect_endings.suppressed_effects_return, engine, actor)
    dispatch(escape_options._free_try, engine, actor)
    dispatch(on_hit_data.expired_singleton_hp, engine, actor)
    dispatch(typed_executor.reconcile_turn, engine, actor)
    dispatch(penalty_instances.sweep, engine, actor)
    dispatch(object_rules.end_expiry, engine, actor)
    dispatch(save_context.repeat_ended, engine, actor)
    dispatch(asset_anchor_runtime.asset_movement, engine, actor)


# ---- ash_talents effects, folded in by EXTFOLD-gate2 ----
# General typed effects for turn-start damage states and moving an owned area. Each effect type is
# usable by any ability whose typed row names it; the rows carry the dice, damage types, area and
# reach, so nothing here names an ability.
#
# periodic_damage_state: a "... takes <dice> damage at the start of each of its turns" state that
# outlives the activation that made it. The damage is delivered through the ordinary typed path, so
# damage reactions, the attack/defence type choice, damage_dealt subscribers and ordinary death all
# answer it. A requires_condition row field is the printed prerequisite that anchors the state,
# checked from the holder's own conditions by the same source and caster.
#
# move_typed_area: a "move one of your <areas> up to N feet" line. Either question (which area, then
# which square) may be declined, leaving every area where it was; an automatic_use answerer still
# answers both by itself. destination_map_pick below is the map-click presentation for its square.

PERIODIC = "condition:typed.periodic_damage_state."
MOVE_QUESTION = "move_area_to:"
AREA_QUESTION = MOVE_QUESTION + "which_area:"
MAP_PICK = "choice:needle." + MOVE_QUESTION


def _states(holder: Any) -> list[Any]:
    return [row for row in holder.conditions.values() if str(row.condition_id).startswith(PERIODIC)]


def periodic_damage_state(ctx: Any, eff: dict[str, Any]) -> None:
    """Store the printed turn-start damage on its subject; ``periodic_damage`` below delivers it."""
    from . import typed_executor as te
    from .typed_executor import remove_conditions

    rows = copy.deepcopy(eff.get("damage") or ([eff] if eff.get("dice") else []))
    rows = [row for row in rows if row.get("dice") or row.get("flat")]
    if not rows:
        return
    for holder in te._default_subject(ctx, eff, harmful=True):
        name = PERIODIC + te._mark_slug(str(eff.get("name") or "turn-start damage"))
        remove_conditions(ctx.engine, holder, ctx.source, ctx.actor.entity_id, name)
        ctx.engine._apply_condition(holder, name, ctx.source, ctx.actor.entity_id,
                                    expires_on=te.effect_expiry(ctx, eff, holder, condition=True),
                                    data={"rows": rows, "numbers": dict(ctx.numbers),
                                          "requires_condition": str(eff.get("requires_condition") or ""),
                                          "label": str(eff.get("label") or "damaged at the start of each of its turns")})


def _anchored(holder: Any, condition: Any, data: dict[str, Any]) -> bool:
    """Whether the printed condition this damage hangs on is still on the holder. Same source, same
    caster, so one creature's own condition never satisfies another's."""
    from . import typed_executor as te

    wanted = str(data.get("requires_condition") or "")
    if not wanted:
        return True
    return any(row.condition_id == te.CONDITION_PREFIX + wanted
               and row.source_definition_id == condition.source_definition_id
               and row.source_actor_id == condition.source_actor_id
               for row in holder.conditions.values())


def periodic_damage(engine: Any, actor: Any) -> None:
    """"At the start of each of its turns, take <dice> damage": real damage, rolled and delivered here.

    A creature's printed anchor condition must still be on it, and the damage goes through the
    ordinary typed path, so its own damage reactions, the best of a listed choice of damage types
    and the damage-dealt riders all answer exactly as they would to a spell."""
    from . import typed_executor as te
    from .gate2_runtime_models import ActionIntent
    from .damage_context import lasting

    for instance_id, condition in list(actor.conditions.items()):
        data = condition.data or {}
        if (not str(condition.condition_id).startswith(PERIODIC) or not actor.active
                or instance_id not in actor.conditions or not _anchored(actor, condition, data)):
            continue
        rows = data.get("rows") or []
        source = engine.state.actors.get(condition.source_actor_id)
        action = engine.action_catalog.get(condition.source_definition_id)
        if not rows or source is None or action is None:
            continue
        # The damage belongs to the ability that put the state on, so its save DC, key modifier and
        # CL stay the ones it was cast with; the intent is the turn-boundary packet that lets the
        # holder's own reactions answer.
        intent = ActionIntent(intent_id=f"periodic-damage:{engine.state.event_sequence}",
                              actor_id=source.entity_id, decision_id="periodic-damage",
                              candidate_id=action.source_definition_id,
                              state_version=engine.state.state_version, target_ids=(actor.entity_id,))
        with lasting(engine, condition.source_definition_id):
            te.run_effects(te.Context(engine, source, action, intent, {"numbers": data.get("numbers") or {}},
                                      [actor], actor, {}), rows)
        if not actor.active:
            return


def _areas_of(engine: Any, owner: Any, base_id: str) -> list[Any]:
    """The owner's own active areas created by ``base_id`` (every modifier variant of it included)."""
    from . import zones

    made = {aid for aid, action in engine.action_catalog.items()
            if str((((action.parameters or {}).get("typed") or {}).get("source")) or "") == base_id}
    return [zone for zone in zones.typed_zones(engine)
            if zone.owner_id == owner.entity_id and zone.active and zone.source_definition_id in made]


def _legal_center(engine: Any, cell: Any) -> bool:
    """Whether an area may be centred on this square: on the map and not inside a wall. An area moves,
    so nothing standing there refuses it -- only the battlefield does."""
    grid = engine.grid
    return 0 <= cell.x < grid.width and 0 <= cell.y < grid.height and (cell.x, cell.y) not in grid.blocked


def area_destinations(engine: Any, zone: Any, feet: int) -> tuple[list[Any], dict[Any, int]]:
    """Every legal square ``zone`` may be moved to within ``feet``, and how far each one is.

    A printed reach is a choice of *any* square within it, so this is the whole square neighbourhood
    of that reach, not the first square along each of eight rays. Ordered nearest first, then north
    to south and west to east, so a table reads it as a list and an AI takes the first."""
    reach = max(0, int(feet) // max(1, int(engine.grid.square_size_ft)))
    cells = [cell for cell in engine.grid.cells_in_radius(zone.center, reach)
             if (cell.x, cell.y) != (zone.center.x, zone.center.y) and _legal_center(engine, cell)]
    return sorted(cells, key=lambda cell: (engine.grid.distance_ft(zone.center, cell), cell.y, cell.x)), {
        cell: engine.grid.distance_ft(zone.center, cell) for cell in cells}


def _best_destination(engine: Any, owner: Any, zone: Any, cells: list[Any], *, perceived_only: bool = False) -> Any:
    """Where an unanswered area move puts the area: over as many enemies as the printed reach
    allows, otherwise the nearest legal square. An AI's standing preference, never a rule."""
    from . import zones, senses

    def enemies(cell: Any) -> int:
        covered = {(c.x, c.y) for c in zones._cells(engine, cell, {"size_ft": zone.trigger_profile.get("size_ft"),
                                                                   "shape": zone.trigger_profile.get("shape"),
                                                                   "spreads": zone.trigger_profile.get("spreads")})}
        return sum(1 for other in engine.state.actors.values()
                   if other.active and other.team_id != owner.team_id
                   and (not perceived_only or senses.perceives(engine, owner, other))
                   and covered & set(engine._actor_cells(other)))

    return max(cells, key=lambda cell: (enemies(cell), -engine.grid.distance_ft(zone.center, cell))) if cells else None


def move_typed_area(ctx: Any, eff: dict[str, Any]) -> None:
    """"As a Bonus Action, move one of your <areas> up to N feet." Either question may be declined, and
    declining either one leaves the area where it is."""
    from . import zones
    from . import needle
    from .save_context import pick
    from .effect_kinds import republish

    engine, owner = ctx.engine, ctx.actor
    mine = _areas_of(engine, owner, str(eff.get("area_source") or ""))
    feet = int(eff.get("distance_ft") or 0)
    if not mine or feet <= 0:
        ctx.rider(f"{ctx.action.display_name}: you have no area of that kind to move.")
        return
    zone = mine[0]
    key = MOVE_QUESTION + str(eff.get("choice") or "area")
    if len(mine) > 1:  # more than one area of that kind: which one moves is the owner's first choice
        named = {area.zone_id: _area_label(area, where=True) for area in mine}
        chosen_area = pick(engine, owner, AREA_QUESTION + str(eff.get("choice") or "area"),
                           str(eff.get("label") or ctx.action.display_name), list(named), subject=owner,
                           labels=named, preferred=list(named)[:1], optional=True,
                           trigger=f"{ctx.action.display_name}: which of your areas to move up to {feet} feet")
        if not chosen_area:
            ctx.rider(f"{ctx.action.display_name}: you leave your {_area_label(mine[0])} areas where they are.")
            return
        zone = next(area for area in mine if area.zone_id == chosen_area[0])
    cells, distances = area_destinations(engine, zone, feet)
    if not cells:
        ctx.rider(f"{ctx.action.display_name}: there is nowhere within {feet} feet to move that area to.")
        return
    options = [needle.cell_id(cell) for cell in cells]
    name = _area_label(zone)
    label = _area_label(zone, where=True)
    labels = {needle.cell_id(cell): f"Move {label} to {cell.x},{cell.y} ({distances[cell]} feet)" for cell in cells}
    best = _best_destination(engine, owner, zone, cells, perceived_only=bool(eff.get("perceived_aim")))
    chosen = pick(engine, owner, key, str(eff.get("label") or ctx.action.display_name),
                  options, subject=owner, labels=labels,
                  preferred=[needle.cell_id(best)] if best is not None else None, optional=True,
                  trigger=f"{ctx.action.display_name}: move {label} up to {feet} feet",
                  prompt_context={"action_name": ctx.action.display_name})
    if not chosen:
        ctx.rider(f"{ctx.action.display_name}: you leave {label} where it is.")
        return
    cell = next(one for one in cells if needle.cell_id(one) == chosen[0])
    before = (zone.center.x, zone.center.y)
    zone.center = cell
    zone.affected_cells = zones._cells(engine, cell, {"size_ft": zone.trigger_profile.get("size_ft"),
                                                       "shape": zone.trigger_profile.get("shape"),
                                                       "spreads": zone.trigger_profile.get("spreads")})
    republish(engine, zone, ctx.source)
    from .history_feed import note

    note(engine, ctx.source, owner, f"{owner.display_name} moves {name} from {before[0]},{before[1]} to "
                                   f"{cell.x},{cell.y} ({distances[cell]} feet).")


def _area_label(zone: Any, where: bool = False) -> str:
    """The area's printed name, for a prompt that never shows an internal id.

    ``where`` adds the square the area covers. Two of one caster's own areas of a kind share a printed
    name, so a menu of them can only be told apart by where each one is.
    """
    name = str((zone.trigger_profile or {}).get("name") or "the area")
    return f"{name} centred on {zone.center.x},{zone.center.y}" if where else name


def destination_map_pick(engine: Any, choice: dict, context: dict) -> dict[str, Any] | None:
    """The square a ``move_typed_area`` row moves its area to is a place, so it is picked by clicking
    the map. Presentation only: the squares, their option ids and their labels are the transport's.
    Inert for every other question in the game, for an AI combatant and for a fight nobody is
    answering."""
    if not str((context or {}).get("reaction_source_id") or "").startswith(MAP_PICK):
        return None
    if not choice.get("options") or int(choice.get("maximum") or 0) > 1:
        return None
    return {"instruction": "Click a highlighted square to move the area there, or press Esc to leave it where it is.",
            "cancel_label": "Leave it here"}


# ---- blood_riders effects, folded in by EXTFOLD-gate2 ----
# Generic typed effect types: the flat/nested marker lookup (effect_marker), evented HP loss
# (lose_hp, the hp_cost effect), regain_half_dealt, heal_to_half, ac_becomes and the fresh-each-turn
# rolled_burn with its turn-end reroll. Each is inert unless a typed row names it.


def _marker(typed: dict[str, Any], name: str) -> dict[str, Any] | None:
    stack = list(typed.get("effects") or [])
    while stack:
        row = stack.pop()
        if isinstance(row, dict):
            if row.get("type") == name:
                return row
            for key in ("on_hit", "on_fail", "on_success", "effects"):
                stack.extend(row.get(key) or [])
    return None


def effect_marker(typed: dict[str, Any], name: str) -> dict[str, Any] | None:
    """Shared lookup for flat/nested legacy Court markers."""
    return _marker(typed, name)


def lose_hp(engine: Any, actor: Any, amount: int, source: str, *, floor: int = 0) -> int:
    """HP loss that ignores Resistance, reductions and Temporary HP."""
    amount = max(0, min(int(amount), actor.current_hp - floor))
    if amount <= 0:
        return 0
    actor.current_hp -= amount
    engine._append_event("DAMAGE_COMMITTED", source, actor_id=actor.entity_id, target_ids=(actor.entity_id,), payload={
        "rolled_or_pending_damage": amount, "reduced_to": amount, "temporary_hp_absorbed": 0, "hp_damage": amount,
        "damage_type": "SELF", "remaining_hp": actor.current_hp})
    if actor.concentration is not None and actor.active:
        engine._concentration_check(actor, amount)
    return amount


def hp_cost(ctx: Any, eff: dict[str, Any]) -> None:
    lose_hp(ctx.engine, ctx.actor, int(eff.get("amount") or 0), f"{ctx.source}.hp_cost")


def regain_half_dealt(ctx: Any, eff: dict[str, Any]) -> None:
    """A failed save: "Take <damage> and you regain HP equal to half the damage dealt" -- the damage
    the failed branch just dealt this creature (after its save roll); a success regains nothing
    (the row sits in on_fail only)."""
    from .typed_executor import block_healing

    target = ctx.target
    if target is None or not ctx.actor.active:
        return
    events = ctx.engine.events
    start = next((i for i in range(len(events) - 1, -1, -1) if events[i].event_type == "SAVE_ROLLED" and events[i].actor_id == target.entity_id), None)
    if start is None:
        return
    dealt = sum(int(e.payload.get("hp_damage") or 0) + int(e.payload.get("temporary_hp_absorbed") or 0) for e in events[start:]
                if e.event_type == "DAMAGE_COMMITTED" and target.entity_id in (e.target_ids or ()) and e.actor_id == ctx.actor.entity_id)
    if dealt // 2 > 0:
        block_healing(ctx, {"type": "healing", "applies_to": "self", "flat": dealt // 2, "evidence": "you regain HP equal to half the damage dealt"})


def heal_to_half(ctx: Any, eff: dict[str, Any]) -> None:
    from .typed_executor import block_healing

    actor = ctx.actor
    room = max(0, actor.maximum_hp // 2 - actor.current_hp)
    amount = min(int(ctx.formula(eff.get("formula") or "pb") or 0), room)
    if amount > 0:
        block_healing(ctx, {"type": "healing", "applies_to": "self", "flat": amount, "evidence": str(eff.get("evidence") or "")})


def ac_becomes(ctx: Any, eff: dict[str, Any]) -> None:
    """"AC becomes 15": the difference to 15 from the AC it has now, for the effect's duration."""
    from .typed_executor import block_ac_bonus
    from .condition_text import ac as affliction_ac
    from .armour import guard_broken_armor_class as broken_ac
    from .item_uses import refinement_ac
    from .penalty_instances import armor_class as next_ac
    from .path_numbers import ac as path_ac
    from .armour import shield_ac_take_back

    actor = ctx.actor
    current = int(actor.armor_class) + int(ctx.engine._ac_modifier(actor)) + sum(int(v) for v in (affliction_ac(ctx.engine, actor), broken_ac(ctx.engine, actor), refinement_ac(ctx.engine, actor), next_ac(ctx.engine, actor), path_ac(ctx.engine, actor), shield_ac_take_back(ctx.engine, actor)) if isinstance(v, int))
    delta = int(eff.get("amount") or 0) - current
    if delta:
        block_ac_bonus(ctx, {**{k: v for k, v in eff.items() if k != "amount"}, "type": "ac_bonus", "applies_to": "self", "flat": delta})


def _roll(engine: Any, actor_id: str, dice: str, reason: str) -> int:
    from .gate2_runtime_models import DiceSpec

    count, sides = (int(part) for part in dice.split("d"))
    roll = engine.roller.roll(DiceSpec(count=count, sides=sides, modifier=0), actor_id=actor_id, reason=reason)
    engine._record_roll(roll)
    return int(roll.total)


def rolled_burn(ctx: Any, eff: dict[str, Any]) -> None:
    """"Take 3d8 damage at the start of each turn": the engine's own start-of-turn Burn, its dice
    rolled fresh for each turn (the next turn's roll is made when the holder's turn ends)."""
    from .typed_executor import effect_expiry
    from . import stances

    target = ctx.target
    dice = f"{int(eff['dice']['count'])}d{int(eff['dice']['sides'])}"
    if target is None or not target.active:
        return
    name = f"condition:typed.{stances.slug(eff.get('name') or ctx.action.display_name)}"
    ctx.engine._apply_condition(target, name, ctx.source, ctx.actor.entity_id, expires_on=effect_expiry(ctx, eff, target, condition=True),
                                data={"burn": _roll(ctx.engine, ctx.actor.entity_id, dice, f"BURN:{ctx.source}"), "burn_dice": dice,
                                      "type": str(eff.get("damage_type") or "necrotic").upper(),
                                      "label": f"{eff.get('name') or ctx.action.display_name}: {dice} {str(eff.get('damage_type') or 'necrotic').title()} damage at the start of each of its turns"})


def reroll_burns(engine: Any, actor: Any) -> None:
    """The next turn's roll, re-announced as the same condition instance (a saved fight replays the new roll; the repeat-save group
    that owns the instance keeps it)."""
    for iid, condition in list(actor.conditions.items()):
        dice = (condition.data or {}).get("burn_dice")
        if not dice:
            continue
        roll = _roll(engine, condition.source_actor_id or actor.entity_id, str(dice), f"BURN:{condition.source_definition_id}")
        actor.conditions[iid] = condition.model_copy(update={"data": {**condition.data, "burn": roll}})
        from .state_events import record_instance_update

        record_instance_update(engine, actor, "condition", iid, actor.conditions[iid])


class Gate2Engine:
    """Bounded Gate 2 deterministic combat engine.

    Runtime execution consumes typed ActionDefinition and lock artifacts only. It never
    interprets character prose or exposes a generic arbitrary-delta mutation function.
    """

    # intent_id of the typed activation whose effects were stored, set only while its activation_end hooks run
    # (combat/ext/ai_restraint.py reads it to tell a real declaration from a canceled one). None otherwise.
    _activation_stored_intent: str | None = None

    # General lifecycle capability; subclasses that dispatch turn_start while
    # recording TURN_STARTED opt out of the initialization fallback.
    turn_start_via_events = False
    # The candidate_allowed hook is honored here unless a subclass applies it in
    # its own generation pass (Gate 4 does, together with availability journaling).
    applies_plugin_candidate_vetoes = True

    def __init__(
        self,
        source_root: Path,
        *,
        match_seed: str,
        maximum_rounds: int = 20,
        actor_footprints: dict[str, ActorFootprintDefinition] | None = None,
        genesis_setup: dict[str, dict[str, object]] | None = None,
        roster_setup: dict[str, object] | None = None,
        runtime_authority: dict[str, Any] | None = None,
        typed_bundles: tuple[dict[str, Any], ...] = (),
        battlefield: dict[str, Any] | None = None,
        _binding_state: MatchState | None = None,
    ):
        from . import object_interaction, settings_service, terrain_patches
        self.source_root = Path(source_root)
        # A Factory test fight may use its own arena (saved with the match).
        self.battlefield_document = copy.deepcopy(battlefield) if battlefield else None
        self.grid = SquareGrid(battlefield) if battlefield else SquareGrid.load(self.source_root / "combat_gate1/generated/Battlefield.json")
        self.action_catalog = dict(ACTIONS)
        self.actor_templates = dict(ACTORS)
        self.reaction_parameters = copy.deepcopy(REACTION_PARAMETERS)
        self.runtime_authority = None
        self.runtime_actor_ids: set[str] = set()
        self._ignore_resistance_sources: set[str] = set()
        self._persistent_match_created = True
        if runtime_authority:
            from .portable_runtime_authority import PortableRuntimeAuthority
            authority = PortableRuntimeAuthority.model_validate(runtime_authority)
            bundle = authority.runtime_bundle()
            self.runtime_authority = authority
            self.runtime_actor_ids.add(authority.runtime_actor_id)
            self.actor_templates[authority.runtime_actor_id] = bundle.actor_template
            for row in bundle.action_catalog:
                if row.source_definition_id in self.action_catalog:
                    raise ValueError(f"C3D_RUNTIME_ACTION_ID_COLLISION:{row.source_definition_id}")
                self.action_catalog[row.source_definition_id] = row
            for reaction_id, params in bundle.reaction_parameters.items():
                if reaction_id in self.reaction_parameters and self.reaction_parameters[reaction_id] != params:
                    raise ValueError(f"C3D_RUNTIME_REACTION_ID_COLLISION:{reaction_id}")
                self.reaction_parameters[reaction_id] = copy.deepcopy(params)
        # Compiled Factory characters (combat/factory_compiler.py).
        self.typed_actor_ids: set[str] = set()
        self.typed_bundle_documents: tuple[dict[str, Any], ...] = tuple(typed_bundles)
        # Passive/reaction building blocks per Factory fighter (combat/typed_reactions.py).
        self.typed_reaction_rows: dict[str, list[dict[str, Any]]] = {}
        self.typed_passive_rows: dict[str, list[dict[str, Any]]] = {}
        self._typed_roll_outcome: dict[str, str] = {}
        self._typed_negated: set[tuple[str, str]] = set()
        # Summoned creatures and companions, by creature id (combat/summons.py).
        self.summon_records: dict[str, dict[str, Any]] = {}
        self._summon_skip = False
        for bundle in typed_bundles:
            from .factory_compiler import register_bundle
            actor_id = register_bundle(self.actor_templates, self.action_catalog, bundle)
            self.typed_actor_ids.add(actor_id)
            self.typed_reaction_rows[actor_id] = list(bundle.get("typed_reactions") or [])
            self.typed_passive_rows[actor_id] = list(bundle.get("typed_passives") or [])
            if bundle.get("summons"):
                from . import summons
                summons.register(self, bundle)
        supplied_footprints = actor_footprints or ACTOR_FOOTPRINTS
        self.actor_footprints: dict[str, ActorFootprintDefinition] = {}
        for actor_id in self.actor_templates:
            definition = supplied_footprints.get(actor_id)
            if actor_id in self.summon_records and not (actor_footprints and actor_id in actor_footprints):
                definition = self.__dict__.get('_summon_footprints', {}).get(actor_id)
            if definition is None and (actor_id in self.runtime_actor_ids or actor_id in self.typed_actor_ids):
                from .footprints import native_actor_footprint
                definition = native_actor_footprint(actor_id, self.actor_templates[actor_id].size_category)
            if definition is None:
                definition, _ = resolve_actor_footprint(actor_id)
            self.actor_footprints[actor_id] = definition.model_copy(deep=True)
        lock_path = self.source_root / "combat_gate2/generated/Gate2_Executable_Mechanics_Lock.json"
        defaults_path = self.source_root / "combat_gate2/generated/Gate2_Universal_Combat_Defaults_Lock.json"
        lock = json.loads(lock_path.read_text(encoding="utf-8"))
        defaults = json.loads(defaults_path.read_text(encoding="utf-8"))
        if lock.get("material_unresolved_count") != 0 or lock.get("status") != "PASS":
            raise error(
                "GATE2_MECHANICS_LOCK_BLOCKED",
                "The Gate 2 mechanics lock is not executable.",
                phase="MATCH_CREATION", subsystem="MECHANICS_LOCK",
                recommended_action="Resolve every material mechanics gap and regenerate the lock.",
            )
        self.mechanics_lock_sha256 = lock.get("calculated_sha256") or canonical_sha256(lock)
        self.universal_defaults_lock_sha256 = defaults.get("calculated_sha256") or canonical_sha256(defaults)
        self.events: list[CombatEvent] = []
        self.rolls: list[RollRecord] = []
        self.roller = DeterministicRollAuthority(match_seed)
        self._transaction_id: str | None = None
        self._transaction_result_version = 0
        self._active_intent_id = "system:create"
        self._active_intent: ActionIntent | None = None
        self._commanded_cui_this_turn = False
        # True only while a turn's start-of-turn effects run, before its
        # TURN_STARTED is recorded; the journal carries the fact otherwise.
        self._turn_starting = False
        self._roster_setup = dict(roster_setup or {})
        self.state = self._create_match(match_seed, maximum_rounds) if _binding_state is None else _binding_state
        self.roller.before_d20 = self._prepare_d20
        self.roller.after_d20 = self._rewrite_d20
        if _binding_state is not None:
            return
        if genesis_setup:
            self._apply_genesis_setup(genesis_setup)
        if any((bundle.get("prefight") or {}).get("picks") for bundle in typed_bundles):
            from . import prefight
            prefight.cast_all(self)

        # Genesis seeding, once, when the fight is made, in the order the old
        # match_start hook ran its genesis providers: these write MatchState or
        # stamp MATCH_CREATED, so they must never run on a reload. Binding runs
        # on every engine build, a reload included, and writes no MatchState.
        from . import area_knowledge, carry, knowledge_policy, objects, settings_service, terrain_occlusion
        from .granted_movement import record_policy
        from .targeting import record_targeting_policy

        knowledge_policy.record_search_policy(self)
        area_knowledge.record_area_knowledge_policy(self)
        objects.seed(self)
        record_policy(self)
        record_targeting_policy(self)
        terrain_occlusion.record_terrain_occlusion(self)
        settings_service.recorded_sheet_presets(self)  # was priority 50
        carry.ready_starting_equipment(self)  # was priority 90
        settings_service.ai_setting_defaults_at_match_start(self)  # was priority 100
        self._bind_engine()
        if not self.state.setup_tasks:
            self._open_first_turn()

    @classmethod
    def from_boundary(cls, source_root: Path, state: MatchState, events: list[CombatEvent],
                      rolls: list[RollRecord], *, commanded_cui_this_turn: bool,
                      take_state: bool = False, **inputs):
        """Restore a boundary; take_state transfers an already detached state to the engine."""
        engine = cls(source_root, match_seed=state.match_seed, maximum_rounds=state.maximum_rounds,
                     _binding_state=state if take_state else state.model_copy(deep=True), **inputs)
        engine.events = events
        from .terrain_occlusion import saved_policy
        engine.grid.bind_occluder_policy(saved_policy(events))
        engine.rolls = rolls
        engine.roller.counter = state.roll_counter
        engine._transaction_result_version = state.state_version
        engine._active_intent_id = "system:resume"
        engine._commanded_cui_this_turn = commanded_cui_this_turn
        engine._bind_engine()
        return engine

    def _bind_engine(self) -> None:
        """Engine-local installs for every build, a reload included.

        Actions, map geometry, walls and policy fields only: nothing here
        writes into MatchState or publishes an event, so binding a reloaded
        engine leaves its saved state and journal untouched.
        """
        from . import object_interaction, terrain_patches
        from .prepared_actions import install_regain
        from . import action_text as escape_options
        from .terrain_occlusion import bind_roofs
        from . import typed_executor as restraint_riders
        from .zones import sync_walls

        terrain_patches.add_clear_action(self)
        object_interaction.install_doors(self)
        escape_options._install(self)
        install_regain(self)
        sync_walls(self)
        restraint_riders.escape_action(self)
        bind_roofs(self.grid, self.battlefield_document or {})
        terrain_patches.add_repair(self)

    def _apply_genesis_setup(self, setup: dict[str, dict[str, object]]) -> None:
        """Apply already validated owner setup before genesis is sealed."""
        occupied: set[tuple[int, int]] = set()
        for actor_id in sorted(setup):
            actor = self.state.actors[actor_id]
            row = setup[actor_id]
            pos = Position.model_validate(row["placement"])
            footprint = self._footprint(actor_id)
            if not self.grid.placement_legal(pos, footprint=footprint, occupied_cells=occupied):
                raise ValueError(f"C3C_GENESIS_PLACEMENT_INVALID:{actor_id}")
            occupied.update(self.grid.footprint_cells(pos, footprint))
            actor.position = pos
            for resource_id, value in dict(row.get("resources") or {}).items():
                if resource_id not in actor.resource_maximums:
                    raise ValueError(f"C3C_GENESIS_RESOURCE_UNKNOWN:{actor_id}:{resource_id}")
                amount = int(value)
                if amount < 0 or amount > actor.resource_maximums[resource_id]:
                    raise ValueError(f"C3C_GENESIS_RESOURCE_INVALID:{actor_id}:{resource_id}")
                actor.resources[resource_id] = amount

    # ------------------------------------------------------------------
    # Typed footprint authority
    # ------------------------------------------------------------------
    def _footprint(self, actor: ActorState | str) -> ActorFootprintDefinition:
        actor_id = actor if isinstance(actor, str) else actor.entity_id
        definition = self.actor_footprints.get(actor_id)
        if definition is None:
            definition, _ = resolve_actor_footprint(actor_id)
            self.actor_footprints[actor_id] = definition.model_copy(deep=True)
        state = getattr(self, "state", None)
        current = state.actors.get(actor_id) if state is not None else None
        if current is not None and current.transformed_size_category is not None:
            from .dynamic_size import shape
            return shape(definition, current.transformed_size_category)
        return definition

    def _actor_cells(
        self,
        actor: ActorState,
        position: Position | None = None,
    ) -> tuple[tuple[int, int], ...]:
        return self._footprint(actor).occupied_cells(position or actor.position)

    def _actor_volume(self, actor: ActorState, position: Position | None = None):
        """Occupied 3D cells; _actor_cells remains the documented map projection."""
        from .space import volume
        return volume(position or actor.position, self._footprint(actor))

    def _vertical_overlap(self, actor: ActorState, other: ActorState, position: Position | None = None) -> bool:
        z = (position or actor.position).z
        if z == other.position.z:
            return True
        return (z < other.position.z + self._footprint(other).width_cells
                and other.position.z < z + self._footprint(actor).width_cells)

    def _occupied_volumes_except(self, actor_id: str, *, observed: bool = False, ignore_actor_ids=()):
        """Occupancy for a native creature/object body; observed queries need a creature."""
        from .target_knowledge import actors_for, knowledge
        from .space import point
        actor = self.state.actors.get(actor_id)
        if actor is None and (observed or actor_id not in self.state.objects):
            raise ValueError("Observed occupancy requires a known creature; actual occupancy requires a native subject")
        occupied = set()
        if observed:
            for saved in list(actor.turn_flags.get('unseen_blockers', {}).values()) + list(actor.turn_flags.get('unseen_contact_cells', [])):
                occupied.add(point(Position.model_validate(saved)))
        others = actors_for(self, actor) if observed else self.state.actors.values()
        for other in others:
            if not other.active or not self._on_battlefield(other) or other.entity_id == actor_id or other.entity_id in ignore_actor_ids or (actor is not None and self._shared_occupancy_pair(actor_id, other.entity_id)):
                continue
            known = knowledge(self, actor, self.state.actors[other.entity_id]) if observed else None
            if known is None or known.mode != 'LAST_OBSERVED':
                occupied.update(self._actor_volume(other))
        return occupied

    def _summons_of(self, actor: ActorState, group: str) -> list[ActorState]:
        from . import summons
        return summons.owned_by(self, actor.entity_id, group)

    def _summons_commandable(self, actor: ActorState, action: ActionDefinition) -> bool:
        from . import summons
        return bool(summons.commandable(self, actor, action.parameters["summon_command"]))

    def _on_battlefield(self, actor: ActorState) -> bool:
        """Pure opt-in spatial presence; life/initiative remain independent."""
        from .typed_executor import presence
        return presence(self, actor) is not False

    def _occupied_cells_except(self, actor_id: str, *, observed: bool = False) -> set[tuple[int, int]]:
        occupied: set[tuple[int, int]] = set()
        if observed:
            viewer = self.state.actors[actor_id]
            low, high = viewer.position.z, viewer.position.z + self._footprint(viewer).width_cells
            occupied.update((position['x'], position['y']) for position in
                            viewer.turn_flags.get('unseen_blockers', {}).values() if low <= position.get('z', 0) < high)
            occupied.update((position['x'], position['y']) for position in
                            viewer.turn_flags.get('unseen_contact_cells', []) if low <= position.get('z', 0) < high)
        from .target_knowledge import actors_for
        actors = actors_for(self, self.state.actors[actor_id]) if observed else self.state.actors.values()
        for other in actors:
            if other.active and self._on_battlefield(other) and other.entity_id != actor_id and not self._shared_occupancy_pair(actor_id, other.entity_id):
                if not self._vertical_overlap(self.state.actors[actor_id], other):
                    continue
                from .target_knowledge import knowledge
                known = knowledge(self, self.state.actors[actor_id], self.state.actors[other.entity_id]) if observed else None
                if known is not None and known.mode == 'LAST_OBSERVED':
                    continue  # a remembered square is a guess, not confirmed occupancy
                else:
                    occupied.update(self._actor_cells(other))
        return occupied

    def _shared_occupancy_pair(self, left_id: str, right_id: str):
        """A validated mount pair waives mutual collision."""
        from .mounts import shared_space

        left, right = self.state.actors[left_id], self.state.actors[right_id]
        if not left.active or not right.active or left_id == right_id:
            return None
        pair = shared_space(self, left, right)
        if pair is None:
            return None
        rider, mount = self.state.actors[pair["rider_id"]], self.state.actors[pair["mount_id"]]
        if len(self._actor_cells(rider)) < len(self._actor_cells(mount)):
            return rider, mount
        return None

    def _distance_actor_to_actor(
        self,
        actor: ActorState,
        target: ActorState,
        *,
        actor_position: Position | None = None,
        target_position: Position | None = None,
    ) -> int:
        cells = self._actor_volume if (actor_position or actor.position).z or (target_position or target.position).z else self._actor_cells
        return self.grid.distance_between_cell_sets_ft(
            cells(actor, actor_position),
            cells(target, target_position),
        )

    def _distance_actor_to_cell(
        self,
        actor: ActorState,
        cell: Position,
        *,
        actor_position: Position | None = None,
    ) -> int:
        # Same Chebyshev minimum over occupied cells as the cell-set distance,
        # without building the sets. A footprint whose cells fill its bounds
        # (every production footprint) clamps the target into the rectangle;
        # other validated shapes keep the exact per-cell minimum over the
        # stored relative cells. The 3D volume stacks height=max(span_x,
        # span_y) layers on the anchor z (see space._volume).
        anchor = actor_position or actor.position
        footprint = self._footprint(actor)
        rel = footprint.occupied_relative_cells
        if not rel:
            raise ValueError("distance requires two non-empty cell sets")
        ax, ay, az = anchor.x, anchor.y, anchor.z
        tx, ty, tz = cell.x, cell.y, cell.z
        width, height = footprint.width_cells, footprint.height_cells
        if len(rel) == width * height:
            dx = max(ax - tx, tx - (ax + width - 1), 0)
            dy = max(ay - ty, ty - (ay + height - 1), 0)
            if az or tz:
                top = az + max(width, height) - 1
                dz = max(az - tz, tz - top, 0)
                cells = max(dx, dy, dz)
            else:
                cells = max(dx, dy)
        elif az or tz:
            xs = [c.x for c in rel]
            ys = [c.y for c in rel]
            top = az + max(max(xs) - min(xs) + 1, max(ys) - min(ys) + 1) - 1
            dz = max(az - tz, tz - top, 0)
            cells = min(
                max(abs(ax + c.x - tx), abs(ay + c.y - ty), dz) for c in rel
            )
        else:
            cells = min(
                max(abs(ax + c.x - tx), abs(ay + c.y - ty)) for c in rel
            )
        return cells * self.grid.square_size_ft

    def _effect_cells(self, actor):
        from .action_geometry import cells
        return cells(self, actor)

    def _effect_volume(self, actor):
        from .action_geometry import volume
        return volume(self, actor)

    def _effect_distance(self, actor, target):
        from .action_geometry import distance
        return distance(self, actor, target)

    def _effect_distance_to_cell(self, actor, cell):
        return self.grid.distance_between_cell_sets_ft(self._effect_volume(actor), (cell,))

    def _line_of_sight_actor_to_actor(
        self,
        actor: ActorState,
        target: ActorState,
    ) -> bool:
        from .shot_geometry import sight
        alternate = sight(self, actor, target)
        if alternate is not None:
            return alternate
        from .action_geometry import point
        elevated = point(self, actor).z or target.position.z or self.grid.finite_heights
        cells = self._actor_volume if elevated else self._actor_cells
        return self.grid.line_of_sight_between_cell_sets(
            self._effect_volume(actor) if elevated else self._effect_cells(actor),
            cells(target),
            obscured_cells=self._obscured_cells(),
        )

    def _line_of_sight_actor_to_cell(
        self,
        actor: ActorState,
        cell: Position,
    ) -> bool:
        from .action_geometry import point
        elevated = point(self, actor).z or cell.z or self.grid.finite_heights
        return self.grid.line_of_sight_between_cell_sets(
            self._effect_volume(actor) if elevated else self._effect_cells(actor),
            (cell,),
            obscured_cells=self._obscured_cells(),
        )

    def _cover_bonus_actor_to_actor(self, actor: ActorState, target: ActorState) -> int:
        from .shot_geometry import reduce_cover
        return reduce_cover(self, actor, target, self._raw_cover_bonus_actor_to_actor(actor, target))

    def _raw_cover_bonus_actor_to_actor(self, actor: ActorState, target: ActorState) -> int:
        from .shot_geometry import source_cells
        from .action_geometry import point
        cells = self._actor_volume if point(self, actor).z or target.position.z or self.grid.finite_heights else self._actor_cells
        from .effect_cover import terrain_bonus
        return terrain_bonus(self, source_cells(self, actor, target), cells(target))

    def cover_from(self, origin_cells, source_actor_id, target, *, purpose='effect', target_cells=None):
        """Pure shared cover query from explicit cells; see ext's spatial-save contract."""
        from .effect_cover import query
        return query(self, origin_cells, source_actor_id, target, purpose=purpose, target_cells=target_cells)

    def _footprint_intersects(
        self,
        actor: ActorState,
        cells: Iterable[Position | tuple[int, int]],
        *,
        position: Position | None = None,
    ) -> bool:
        from .space import point
        return bool(set(self._actor_volume(actor, position)) & {point(cell) for cell in cells})

    def _path_intersects_cells(
        self,
        actor: ActorState,
        path: Iterable[Position],
        cells: set[tuple[int, int]],
    ) -> bool:
        return any(self._footprint_intersects(actor, cells, position=position) for position in path)

    # ------------------------------------------------------------------
    # Match creation and transactions
    # ------------------------------------------------------------------
    def _create_match(self, seed: str, maximum_rounds: int) -> MatchState:
        selected_primary = tuple(self._roster_setup.get("primary_actor_ids") or (AN, LEE, LING, BAI))
        if len(selected_primary) < 2 or len(set(selected_primary)) != len(selected_primary):
            raise ValueError("C3C_DYNAMIC_ROSTER_INVALID")
        unknown = set(selected_primary) - set(self.actor_templates)
        if unknown:
            raise ValueError(f"C3C_DYNAMIC_ROSTER_UNKNOWN:{sorted(unknown)}")
        included = list(selected_primary)
        if BAI in selected_primary:
            included.append(CUI)
        team_overrides = dict(self._roster_setup.get("team_by_actor") or {})
        if BAI in selected_primary:
            team_overrides[CUI] = team_overrides.get(BAI, self.actor_templates[BAI].team_id)
        actors: dict[str, ActorState] = {}
        for entity_id in included:
            template = self.actor_templates[entity_id]
            supplied_positions = dict(self._roster_setup.get("starting_positions") or {})
            if entity_id in supplied_positions:
                pos = Position.model_validate(supplied_positions[entity_id])
            elif entity_id in self.grid.starting_positions:
                pos = self.grid.starting_positions[entity_id]
            else:
                occupied = {tuple((a.position.x, a.position.y)) for a in actors.values()}
                pos = next(
                    Position(x=x, y=y)
                    for y in range(self.grid.height)
                    for x in range(self.grid.width)
                    if (x, y) not in self.grid.blocked and (x, y) not in occupied
                )
            # An authenticated continuation may retain existing points above a
            # reduced capacity. The bound authorizes only those initial points.
            setup = next((b.get('journey_setup') or {} for b in self.typed_bundle_documents
                          if b.get('actor_id') == entity_id), {})
            retained = setup.get('resource_retained_excess') or {}
            pools = {r.resource_id: r for r in template.resources}
            if (not isinstance(retained, dict) or any(key not in pools or type(value) is not int
                    or value != pools[key].initial or value <= pools[key].maximum for key, value in retained.items())):
                raise ValueError('Invalid retained resource continuation')
            actors[entity_id] = ActorState(
                entity_id=entity_id, display_name=template.display_name,
                size_category=template.size_category,
                ai_tier=template.ai_tier or "TRICKY",
                creature_types=template.creature_types,
                team_id=str(team_overrides.get(entity_id, template.team_id)),
                primary_combatant=template.primary_combatant, owner_id=template.owner_id,
                projection_sha256=template.projection_sha256, armor_class=template.armor_class,
                maximum_hp=template.maximum_hp, position=pos,
                current_hp=min(template.maximum_hp, template.initial_hp) if template.initial_hp is not None else template.maximum_hp,
                speed_ft=template.speed_ft, movement_remaining_ft=template.speed_ft,
                fly_speed_ft=template.fly_speed_ft, climb_speed_ft=template.climb_speed_ft, hover=template.hover,
                swim_speed_ft=template.swim_speed_ft, burrow_speed_ft=template.burrow_speed_ft,
                initiative_bonus=template.initiative_bonus, dexterity_score=template.dexterity_score,
                strength_score=template.strength_score,
                proficiency_bonus=template.proficiency_bonus, saving_throws=dict(template.saving_throws),
                resources={r.resource_id: r.initial for r in template.resources},
                resource_maximums={r.resource_id: r.maximum for r in template.resources},
                action_ids=template.action_ids, reaction_ids=template.reaction_ids,
                passive_ids=template.passive_ids if entity_id in self.runtime_actor_ids else (),
                augment_ids=template.augment_ids if entity_id in self.runtime_actor_ids else (),
                damage_resistances=template.damage_resistances if entity_id in self.runtime_actor_ids else (),
                turn_flags={'resource_round_retained_excess:' + key: value for key, value in retained.items()},
            )
        init_rows: list[tuple[int, int, int, str]] = []
        initiative_rolls: list[RollRecord] = []
        for entity_id in selected_primary:
            actor = actors[entity_id]
            roll = self.roller.d20(modifier=actor.initiative_bonus, actor_id=entity_id, reason="INITIATIVE")
            self._record_roll(roll)
            initiative_rolls.append(roll)
            init_rows.append((roll.total, actor.initiative_bonus, actor.dexterity_score, entity_id))
        init_rows.sort(key=lambda row: (-row[0], -row[1], -row[2], row[3]))
        order = [row[3] for row in init_rows]
        if self.summon_records:
            from . import summons  # each summoner's creatures act right after it (owner 2026-09-27)
            summons.add_to_match(self, actors, order, team_overrides)
        # The accepted Gate 2 identity is seed + roster; teams are part of it only where a fighter's team differs from
        # its own (a dynamic roster), so the retained fight keeps its match id (owner-approved repair, 2026-09-26).
        teams = {entity_id: team for entity_id, team in sorted(team_overrides.items())
                 if entity_id in actors and team != self.actor_templates[entity_id].team_id}
        from .relation_models import Relations
        relations = Relations.model_validate(self._roster_setup['relations']) if self._roster_setup.get('relations') else None
        identity = {"seed": seed, "actors": sorted(actors), **({"teams": teams} if teams else {}),
                    **({'relations': relations.model_dump(mode='json')} if relations is not None else {})}
        state = MatchState(
            match_id=f"match:{canonical_sha256(identity)[:24]}",
            match_seed=seed, gate1_registry_snapshot_sha256=GATE1_REGISTRY_SHA256,
            mechanics_lock_sha256=self.mechanics_lock_sha256,
            universal_defaults_lock_sha256=self.universal_defaults_lock_sha256,
            initiative_order=order, current_actor_id=order[0],
            actors=actors, maximum_rounds=maximum_rounds, relations=relations,
            rules=dict(self._roster_setup.get("rules") or {}),
            # Initiative is rolled before the state exists (_record_roll cannot move its cursor yet): without this the
            # sealed state says 0 rolls were made, and recovery of a failed first commit re-rolls from the wrong point.
            roll_counter=self.roller.counter,
        )
        self.state = state
        # Transactional initialization sees the complete roster before any
        # observation, setup task or first-turn trigger: journey effects and snapshots, then spare Shields.
        from . import journey
        from . import journey as journey_effects
        from . import armour
        journey_effects.setup(self)
        restored_journey = journey.setup_journey(self) is True
        armour.carry_spare_shields(self)
        self._initial_turn_hooks_requested = restored_journey
        battlefield = self.battlefield_document or json.loads((self.source_root / "combat_gate1/generated/Battlefield.json").read_text(encoding="utf-8"))
        self._append_event("MATCH_CREATED", SYSTEM_MATCH, payload={
            **({"Cui_first_class": True} if CUI in actors else {}),
            "actors": sorted(actors), "battlefield_id": battlefield.get("stable_id"), "match_id": state.match_id,
            **({"rules": dict(state.rules)} if state.rules else {}),
        })
        from .target_knowledge import observe
        observe(self)
        # The creation record the accepted Gate 2 run kept: each initiative roll, then round 1.
        for roll in initiative_rolls:
            self._append_event("INITIATIVE_ROLLED", SYSTEM_INITIATIVE, actor_id=roll.actor_id, payload=roll.model_dump(mode="json"))
        from .fight_setup import collect
        self.state.setup_tasks = collect(self)
        return self.state

    def _open_first_turn(self) -> None:
        self._append_event("ROUND_STARTED", SYSTEM_TURN, payload={"round": self.state.round_number})
        self._system_start_turn(initial=True)

    @contextmanager
    def _response_consequence(self, actor, source_id, step):
        """Run response work under the smallest existing rollback scope.

        A delayed consequence opens no new savepoint: intervening action work
        already depended on it. Error provenance outlives this execution frame
        so an outer observational dispatcher cannot turn it into success.
        """
        frame = (getattr(actor, "entity_id", None), source_id, step)
        token = RESPONSE_FRAME.set(frame)
        try:
            yield
        except Exception as exc:
            if isinstance(exc, ResponseFailure):
                raise
            raise ResponseFailure(source_id, frame[0], step, exc) from exc
        finally:
            RESPONSE_FRAME.reset(token)

    def _record_action_refusal(self, refused, intent):
        """Publish the one diagnostic receipt after the action has unwound."""
        previous = self._transaction_id, self._transaction_result_version
        self._transaction_id = f"txn:{self.state.event_sequence + 1:08d}:{uuid.uuid5(uuid.NAMESPACE_URL, intent.intent_id).hex[:12]}"
        self._transaction_result_version = self.state.state_version
        try:
            self._record_event("GM_RIDER", "system:combat.action",
                               actor_id=intent.actor_id, trigger_or_intent_id=intent.intent_id,
                               payload={"rider": refused.diagnostic.explanation, "automated": True})
        finally:
            self._transaction_id, self._transaction_result_version = previous

    @contextmanager
    def _transaction(self, source_definition_id: str, intent_id: str, actor_id: str, *, settle_before_victory: bool = False):
        from .control_flow import ControllerPause
        from .zones import sync_walls

        if self._transaction_id is not None:
            raise error(
                "GATE2_NESTED_FOREGROUND_TRANSACTION",
                "A foreground resolution transaction is already active.",
                phase="RESOLUTION", subsystem="TRANSACTION", entity_id=actor_id,
                source_definition=source_definition_id,
                recommended_action="Finish or roll back the active transaction before retrying.",
                recovery=RecoveryDisposition.RETRY,
            )
        state_before = self.state.model_copy(deep=True)
        events_before = list(self.events)
        rolls_before = list(self.rolls)
        roller_counter_before = self.roller.counter
        catalog_before = dict(self.action_catalog)
        transaction_id = f"txn:{self.state.event_sequence + 1:08d}:{uuid.uuid5(uuid.NAMESPACE_URL, intent_id).hex[:12]}"
        self._transaction_id = transaction_id
        self._transaction_result_version = self.state.state_version + 1
        self._active_intent_id = intent_id
        try:
            from .paid_relocation import transaction
            with transaction(self, self.state.actors.get(actor_id), source_definition_id):
                # An action owes its own effects and completion hooks even if
                # one of its packets drops the last opponent. Release the hold
                # inside rollback scope, before publishing the transaction.
                with self.victory_deferred() if settle_before_victory else nullcontext():
                    yield transaction_id
                    from .falling import settle
                    settle(self, source_definition_id)
                    from .target_knowledge import observe
                    observe(self)
                self._assert_invariants()
                self.state.state_version = self._transaction_result_version
                self.state.roll_counter = self.roller.counter
        except (Exception, ControllerPause) as exc:
            self.state = state_before
            self.events = events_before
            self.rolls = rolls_before
            self.roller.counter = roller_counter_before
            self.action_catalog = catalog_before
            # Geometry is derived from the restored fight, not a second snapshot.
            sync_walls(self)
            if not isinstance(exc, ResponseFailure):
                raise
            # Persistent callers publish the refusal after their enclosing
            # intent (including END_TURN's acceptance receipt) has unwound.
            step = {
                "accepted reaction": "a reaction",
                "reaction effects": "a reaction",
                "after damage": "an effect after damage",
                "after_technique": "an effect after the technique",
                "technique completion": "the technique",
                "d20 response": "a roll response",
                "d20 finalizer": "a roll response",
                "d20 rewrite": "a roll adjustment",
                "d20_rewritten": "a roll adjustment",
                "d20_bonus": "a roll bonus",
                "d20 bonus completion": "a roll bonus",
                "opposed save finalizer": "a saving throw response",
            }.get(exc.step, "a required step")
            refusal = error(
                "GATE2_ACTION_REFUSED", f"Action refused: {step} could not finish ({exc.cause}). No part of the action was kept.",
                phase="RESOLUTION", subsystem="TRANSACTION", entity_id=actor_id,
                source_definition=exc.source_id,
                recommended_action="Choose another action or ask the GM to resolve the failed step.",
                recovery=RecoveryDisposition.RETRY,
                details={"failed_step": exc.step, "failed_source": exc.source_id,
                         "error_type": type(exc.cause).__name__, "error": str(exc.cause)},
            )
            raise ActionRefused(refusal.diagnostic) from exc
        finally:
            self._transaction_id = None
            self._transaction_result_version = self.state.state_version
            self._active_intent_id = "system"

    def _record_event(self, event_type, source_definition_id, *, actor_id=None,
                      target_ids=(), payload=None, trigger_or_intent_id=None):
        """Append one journal receipt; gameplay delivery is owned by _append_event.

        A refusal is a diagnostic after rollback. Recording it cannot run new
        gameplay callbacks and mutate the fight that was just restored.
        """
        sequence = len(self.events) + 1
        event = CombatEvent(
            sequence=sequence,
            state_version=self._transaction_result_version,
            event_type=event_type,
            source_definition_id=source_definition_id,
            trigger_or_intent_id=trigger_or_intent_id or self._active_intent_id,
            transaction_id=self._transaction_id or "txn:match-creation",
            actor_id=actor_id,
            target_ids=tuple(target_ids),
            payload=payload or {},
        )
        self.events.append(event)
        self.state.event_sequence = sequence
        return event

    def _append_event(
        self,
        event_type: str,
        source_definition_id: str,
        *,
        actor_id: str | None = None,
        target_ids: Iterable[str] = (),
        payload: dict[str, Any] | None = None,
        trigger_or_intent_id: str | None = None,
        _ended_effect: dict[str, Any] | None = None,
    ) -> CombatEvent:
        if not source_definition_id:
            raise ValueError("all events require source_definition_id")
        target_ids = tuple(target_ids)
        if event_type == 'MOVEMENT_COMMITTED' and actor_id in self.state.actors:
            from .target_knowledge import located
            mover = self.state.actors[actor_id]
            sides = {viewer.team_id for viewer in self.state.actors.values()
                     if relation(self, viewer, mover) == ALLY or located(self, viewer, mover)}
            payload = {**(payload or {}), 'observed_by': sorted(sides)}
            path = payload.get('path')
            if path and not payload.get('teleport'):
                points = [Position.model_validate(point) for point in path]
                payload['distance_ft'] = sum(self.grid.distance_ft(a, b) for a, b in zip(points, points[1:]))
        if event_type == "HEALING_APPLIED":
            for target_id in target_ids:
                healed = self.state.actors.get(target_id)
                from .typed_executor import healing_denied
                if healed is not None and healing_denied(healed):
                    # Some native healers commit HP directly, so the recorded
                    # healing checkpoint must enforce a live area restriction too.
                    before = int((payload or {}).get('before', healed.current_hp))
                    healed.current_hp = min(healed.current_hp, before)
                    payload = {**(payload or {}), 'after': healed.current_hp,
                               'blocked_log': f'{healed.display_name} cannot regain Hit Points while this effect applies.'}
                if healed is not None and healed.life_state is not None and healed.current_hp > 0:
                    self._set_life_state(healed, None, source_definition_id)
        event = self._record_event(event_type, source_definition_id, actor_id=actor_id,
                                   target_ids=target_ids, payload=payload,
                                   trigger_or_intent_id=trigger_or_intent_id)
        from .paid_relocation import observe_falls
        observe_falls(self)
        from . import maximum_hp
        maximum_hp.on_event(self, event)
        from .prepared_actions import on_event
        on_event(self, event)
        if event_type in {"CONDITION_APPLIED", "CONDITION_REMOVED"}:
            from .dynamic_size import sync
            sync(self, source_definition_id)
        if event_type in {"CONDITION_APPLIED", "CONDITION_REMOVED", "MODIFIER_APPLIED", "MODIFIER_REMOVED", "TURN_STARTED", "ROUND_STARTED", "ACTOR_DEFEATED", "LIFE_STATE_CHANGED"}:
            from .falling import settle
            settle(self, source_definition_id)
        if event_type == 'CONDITION_REMOVED':
            from .movement_budget import condition_removed
            condition_removed(self, event, _ended_effect)
        from .state_events import dispatch
        dispatch(self, event)
        from .effect_endings import dispatch as dispatch_ending, is_ending_event
        if is_ending_event(self, event):
            dispatch_ending(self, event, _ended_effect)
        observe_falls(self)
        return event

    def _record_roll(self, roll: RollRecord) -> None:
        self.rolls.append(roll)
        if hasattr(self, "state"):
            self.state.roll_counter = self.roller.counter

    def _prepare_d20(self, request):
        """Fixed-natural consent before a draw.

        ``before_d20`` providers (roll_checkpoints.prepare_d20) may consent to a
        fixed natural result and return a prepared RollRecord. Returning None
        means "draw ordinarily".
        """
        return None

    def _rewrite_d20(self, roll: RollRecord) -> RollRecord:
        from .roll_checkpoints import rewrite_d20
        from .roll_reasons import attach
        return attach(self, rewrite_d20(self, roll))

    # ------------------------------------------------------------------
    # Turn lifecycle
    # ------------------------------------------------------------------
    def _system_start_turn(self, *, initial: bool = False) -> None:
        actor = self.state.actors[self.state.current_actor_id]
        actor.turns_started += 1
        # Lapsed and orphaned summons leave, then a fight left only to stable opponents is resolved.
        from .life_state import resolve_stable_opponents
        expire_summons(self, actor)
        dismiss_orphans(self, actor)
        resolve_stable_opponents(self, actor)
        # A boundary subscriber may end combat before this turn begins.
        if self.state.terminal_result is not None:
            return
        from .turn_uses import reset_at_turn_start
        reset_at_turn_start(self)
        actor.action_available = actor.active and actor.life_state in (None, "CONSCIOUS")
        actor.bonus_action_available = actor.active and actor.life_state in (None, "CONSCIOUS")
        actor.reaction_available = actor.active and actor.life_state in (None, "CONSCIOUS")
        actor.movement_remaining_ft = 0 if actor.life_state in ("DYING", "STABLE") else self._effective_speed(actor)
        actor.turn_flags = {
            key: value for key, value in actor.turn_flags.items()
            if "_round_" in key or key.startswith("once_per_round:")
        }
        from .flight import begin_turn
        begin_turn(self, actor)
        self._commanded_cui_this_turn = False
        from .movement_budget import start_turn
        # This turn opens before its own start-of-turn effects run, so an effect
        # that ends the fight closes this turn with its one TURN_ENDED, and no
        # turn starts after MATCH_ENDED (review MUTUALKO1F14). TURN_STARTED is
        # recorded only when the fight goes on; after a reload, the journal
        # itself (TURN_STARTED with no later TURN_ENDED) is what says a turn is
        # open, never engine state left over from before the save.
        self._turn_starting = True
        try:
            self._expire_for_checkpoint("START_OF_TURN", actor.entity_id)
            start_turn(self, actor)
        finally:
            self._turn_starting = False
        if self.state.terminal_result is not None:
            return  # _end_match closed this turn with its TURN_ENDED; nothing starts after a match ends
        self._append_event("TURN_STARTED", SYSTEM_TURN, actor_id=actor.entity_id, payload={
            "round": self.state.round_number,
            "slot": self.state.current_slot_index,
            "initial": initial,
        })
        # A turn-start hook may have ended the fight (the last enemy fell to a
        # start-of-turn effect). That turn's own end-of-turn cleanup already ran
        # with MATCH_ENDED; no further turn starts (lead 2026-10-21).
        if self.state.terminal_result is not None:
            return
        # Explicit initialization can require first-turn triggers in Gate2
        # genesis before controller upgrade. Event-delivering engines already
        # dispatched them, and ordinary fights retain their existing genesis.
        if (initial and getattr(self, '_initial_turn_hooks_requested', False)
                and not self.turn_start_via_events):
            self._turn_start_rules(actor)
        if self.state.terminal_result is not None:
            return
        if getattr(self, "typed_actor_ids", None) and self.state.terminal_result is None:
            from . import typed_reactions  # a turn begins: marked foes, allies in an aura, "initiative is rolled" (R5)
            typed_reactions.on_turn_start(self, actor)
        if actor.active:
            self._resolve_zone_triggers(actor, checkpoint="AT_TURN_START")
        if actor.entity_id == BAI and not actor.active and self.state.actors[CUI].active:
            self._cui_guard_and_rescue_default()
        if self.summon_records and self.state.terminal_result is None:
            from . import summons  # an uncommanded or absent creature's turn passes by itself
            self._summon_skip = summons.on_turn_start(self, actor)

    def _turn_start_rules(self, actor: ActorState) -> None:
        turn_start_rules(self, actor)

    def _turn_end_rules(self, actor: ActorState) -> None:
        turn_end_rules(self, actor)

    def _open_turn_actor(self) -> str | None:
        """The creature whose turn is in progress, read from the recorded journal.

        A turn opens with its start-of-turn effects and closes with its one
        TURN_ENDED, both events of the fight journal (``_turn_starting`` covers
        the one moment with no event yet: the start-of-turn effects of a turn
        whose TURN_STARTED is appended only afterwards, if the fight goes on).
        Reading it back from the journal, instead of remembering it in engine
        state, is what makes a fight saved mid-turn and resumed close its ending
        turn exactly like the same fight played through (review MUTUALKO1F14).
        """
        if self._turn_starting:
            return self.state.current_actor_id
        from .gate3_reducer import open_turn_actor
        return open_turn_actor(self.events)

    def _close_turn(self, actor_id: str) -> None:
        """Settle the entire turn boundary before checking victory."""
        with self.victory_deferred():
            actor = self.state.actors[actor_id]
            if actor_id == LING:
                self._resolve_zone_triggers_for_owner_end(LING)
            if actor_id == BAI and actor.active and self.state.actors[CUI].active and not self._commanded_cui_this_turn:
                self._cui_default_dodge()
            self._expire_for_checkpoint("END_OF_TURN", actor_id)
            self._append_event("TURN_ENDED", SYSTEM_TURN, actor_id=actor_id, payload={"round": self.state.round_number})
            if getattr(self, "_ext_event_depth", 0) > 0:
                self._turn_end_rules(actor)

    def end_turn(self, intent_id: str = "system:end-turn") -> None:
        if self.state.setup_tasks:
            raise ValueError('Finish fight setup before ending a turn.')
        if self.state.terminal_result is not None:
            return  # the ending turn is already closed; no further turn starts
        actor_id = self.state.current_actor_id
        with self._transaction(SYSTEM_TURN, intent_id, actor_id):
            self._close_turn(actor_id)
            if self.state.terminal_result is not None:
                return
            while True:
                self.state.current_slot_index += 1
                if self.state.current_slot_index >= len(self.state.initiative_order):
                    self.state.current_slot_index = 0
                    self.state.round_number += 1
                    if self.state.round_number > self.state.maximum_rounds:
                        self._end_match(TerminalKind.DRAW_DURATION, None, "Maximum round limit reached.")
                        return
                    self._append_event("ROUND_STARTED", SYSTEM_TURN, payload={"round": self.state.round_number})
                self.state.current_actor_id = self.state.initiative_order[self.state.current_slot_index]
                self._summon_skip = False
                from .turn_decisions import omits_turn
                if omits_turn(self, self.state.current_actor_id):
                    # A nominal initiative slot still owns deadlines, but is not
                    # a creature turn: no resets, saves, menus or turn callbacks.
                    from .effect_endings import nominal_slot
                    nominal_slot(self, self.state.actors[self.state.current_actor_id])
                    if self.state.terminal_result is not None:
                        return
                    continue
                self._system_start_turn()
                from .turn_decisions import passes_without_decision
                if (not self._summon_skip and not passes_without_decision(self, self.state.current_actor_id)
                        or self.state.terminal_result is not None):
                    break
                # Keep normal boundaries for expiry/death saves, then pass a
                # creature's turn if it cannot decide or its summon rule passes it.
                self._summon_skip = False
                skipped = self.state.current_actor_id
                self._close_turn(skipped)
                if self.state.terminal_result is not None:
                    return

    # ------------------------------------------------------------------
    # Candidate generation and intent validation
    # ------------------------------------------------------------------
    def action_availability(self, actor_id: str, source_id: str) -> dict:
        """Pure explanation from the actual current candidate-generation checks."""
        from .action_legality import query
        return query(self, actor_id, source_id)

    def action_target_availability(self, actor_id: str, source_id: str, target_id: str) -> dict:
        """Pure explanation for one exact source and target pair."""
        from .action_legality import query_target
        return query_target(self, actor_id, source_id, target_id)

    def action_target_availabilities(self, actor_id: str, source_target_pairs) -> dict:
        """The same target-scoped explanations, sharing one isolated candidate pass."""
        from .action_legality import query_targets
        return query_targets(self, actor_id, source_target_pairs)

    def action_availabilities(self, actor_id: str, source_ids) -> dict:
        """The same independent explanations, sharing one read-only query pass."""
        from .action_legality import query_many
        return query_many(self, actor_id, source_ids)

    def legal_candidates(self) -> tuple[LegalCandidate, ...]:
        return self._generate_legal_candidates()

    def deciding_actor(self):
        """The one actor every legal row of this state belongs to; None once the fight is over.

        Fight setup is the current actor's; a pending resolution (a reaction window) is its own actor's; otherwise the
        current actor's turn. The native generator and the decision identity both read it here.
        """
        if self.state.terminal_result is not None:
            return None
        if self.state.pending_resolution is not None and not self.state.setup_tasks:
            return self.state.actors[self.state.pending_resolution.actor_id]
        return self.state.actors[self.state.current_actor_id]

    def action_sources(self, actor) -> tuple[str, ...]:
        """Every catalog action the native generator walks for actor, in its order: supplemental, own, then system."""
        from .prepared_actions import additional_sources
        return (*additional_sources(self, actor), *actor.action_ids, *SYSTEM_ACTIONS)

    def decision_id(self, actor) -> str:
        """The decision this state asks of actor; every candidate it offers carries it."""
        return f"decision:{self.state.state_version}:{actor.entity_id}:{self.state.event_sequence}"

    def _generate_legal_candidates(self, intent=None, *, sources=None) -> tuple[LegalCandidate, ...]:
        """Native generator, optionally narrowed to an intent's identity hints.

        This is fresh generation, never an issued-candidate cache. Pending/setup
        choices retain full generation. All final execution checks still apply.
        """
        actor = self.deciding_actor()
        if actor is None:
            return ()
        if self.state.setup_tasks:
            from .fight_setup import SOURCE
            return (self._candidate(CandidateKind.ACTION, actor, SOURCE, 'Finish fight setup'),)
        if self.state.pending_resolution is not None:
            return self._pending_candidates(actor)
        if not actor.active or actor.life_state in ("DYING", "STABLE"):
            return (self._candidate(CandidateKind.END_TURN, actor, SYSTEM_TURN, "End inactive turn"),)
        candidates: list[LegalCandidate] = []
        if sources is None and (intent is None or self._identity_matches(intent, CandidateKind.MOVE, actor, SYSTEM_MOVE)):
            candidates.extend(self._movement_candidates(actor, intent=intent))
        from . import posture
        stand_cost = posture.standing_cost(self, actor)
        if sources is None and stand_cost is not None:
            ordinary_cost = posture.standing_cost(self, actor, include_offers=False, check_budget=False)
            candidates.append(self._candidate(CandidateKind.ACTION, actor, posture.SOURCE,
                f'Stand up — spend {stand_cost} feet of movement; end Prone',
                metadata={'standing_cost_ft': stand_cost,
                          'standing_ordinary_cost_ft': ordinary_cost,
                          'standing_discount_conditional': ordinary_cost is not None and stand_cost < ordinary_cost}))
        from .typed_executor import condition_rules
        acting = not any(row.get("no_actions") for row in condition_rules(actor))
        if acting and (sources is None or any(source not in actor.action_ids for source in sources)):
            from .prepared_actions import candidates as prepared_candidates
            # Supplemental catalog actions enforce their own Action/Bonus/free
            # economy. Ready declarations retain their separate Action gate.
            # Pass the query's own narrowing through: a source-scoped expansion
            # and an exact-intent binding build only what they are asked for.
            candidates.extend(c for c in prepared_candidates(self, actor, sources=sources, intent=intent)
                              if sources is None or c.source_definition_id in sources)
        for source_id in actor.action_ids if acting else ():
            if sources is not None and source_id not in sources:
                continue
            action = self.action_catalog[source_id]
            candidates.extend(self._action_candidates(actor, action, intent=intent))
        for source_id in SYSTEM_ACTIONS if acting else ():
            if sources is not None and source_id not in sources:
                continue
            candidates.extend(self._action_candidates(actor, self.action_catalog[source_id], intent=intent))
        from .hold_position import used as hold_used
        if sources is None and not hold_used(actor):
            candidates.append(self._candidate(CandidateKind.HOLD_POSITION, actor, "system:combat.hold_position", "Hold position"))
        if sources is None:
            candidates.append(self._candidate(CandidateKind.END_TURN, actor, SYSTEM_TURN, "End turn"))
        # The general candidate rules ("leave that choice out of what the fighter
        # is offered now, player and AI alike") apply to this engine too. Without
        # them, options whose own rule says they are dormant (e.g. a scene check
        # with no live relevance) stayed in every Gate-2 seat's menu; the AI then
        # picked such a free, no-progress action forever and never ended its turn.
        if candidates and self.applies_plugin_candidate_vetoes:
            from .action_legality import action_vetoed, vetoed as candidate_vetoed

            kept = []
            # Candidates arrive grouped by action (each action's rows were
            # generated together above), so the actor-and-ability vetoes are
            # asked once per action and reused for its rows; the key check
            # keeps the answer right wherever the grouping changes.
            checked = None
            blocked = False
            for candidate in candidates:
                if candidate.metadata.get("placement_picker") or candidate.metadata.get("lazy_action"):
                    # A lazy action header is not an issued choice: its vetoes run on the
                    # expansion (ext.py "Human lazy discovery") and again at commit.
                    kept.append(candidate)
                    continue
                owner = self.state.actors.get(candidate.actor_id) or actor
                action = self.action_catalog.get(candidate.source_definition_id)
                key = (owner.entity_id, candidate.source_definition_id)
                if key != checked:
                    checked = key
                    blocked = action_vetoed(self, owner, action)
                if not candidate_vetoed(self, owner, candidate, action,
                                        action_blocked=blocked):
                    kept.append(candidate)
            candidates = kept
        from .movement_routes import ordered_candidates
        return ordered_candidates(candidates)

    def _pending_candidates(self, actor: ActorState) -> tuple[LegalCandidate, ...]:
        pending = self.state.pending_resolution
        assert pending is not None
        out = []
        for source_id in pending.follow_up_candidates:
            if source_id == "talent:lee_jia.spark_step":
                occupied_cells = self._occupied_cells_except(actor.entity_id)
                reachable = self.grid.reachable(
                    actor.position,
                    movement_ft=10,
                    occupied_cells=occupied_cells,
                    difficult_cells=self._hostile_difficult_cells(actor),
                    footprint=self._footprint(actor),
                )
                visible_hostiles = tuple(sorted(
                    a.entity_id
                    for a in self.state.actors.values()
                    if a.active
                    and relation(self, a, actor) == ENEMY
                    and self._line_of_sight_actor_to_actor(actor, a)
                ))
                for destination, (path, cost) in reachable.items():
                    out.append(self._candidate(
                        CandidateKind.OPTIONAL_RIDER, actor, source_id,
                        f"Spark Step to {destination.x},{destination.y}",
                        destination=destination, path=path, movement_cost_ft=cost,
                        option_ids=visible_hostiles,
                        metadata={"pending_transaction_id":pending.transaction_id,"nonprovoking_from_one_visible_creature":True},
                    ))
                continue
            option_ids: tuple[str, ...] = ()
            if source_id == "action:bai_meizhen.moon_disc_descent":
                option_ids = ("RADIANT", "FORCE", "BLUDGEONING")
            targets_by_follow_up = pending.context.get("targets_by_follow_up", {})
            offered_targets = tuple(targets_by_follow_up.get(source_id, pending.target_ids))
            for target_id in offered_targets:
                out.append(self._candidate(
                    CandidateKind.OPTIONAL_RIDER,
                    actor,
                    source_id,
                    f"Use optional rider {source_id} on {target_id}",
                    target_ids=(target_id,),
                    option_ids=option_ids,
                    metadata={"pending_transaction_id": pending.transaction_id},
                ))
        out.append(self._candidate(
            CandidateKind.TAKE_NO_OPTIONAL_ACTION,
            actor,
            "system:combat.take_no_optional_action",
            "Take no optional action",
            metadata={"pending_transaction_id": pending.transaction_id},
        ))
        return tuple(sorted(out, key=lambda c: c.candidate_id))

    def _dropped_weapons_near(self, actor: ActorState) -> list[tuple[ActorState, str]]:
        """Other creatures' dropped weapons within 5 ft of this actor: (owner, condition instance id), nearest first."""
        found = []
        for owner in self.state.actors.values():
            if owner.entity_id == actor.entity_id:
                continue
            for iid, c in owner.conditions.items():
                spot = c.data.get("dropped_at")
                if c.data.get("disables_action") and isinstance(spot, dict) and self._within_reach_of_cell(actor, spot):
                    found.append((self._distance_actor_to_cell(actor, Position(x=int(spot["x"]), y=int(spot["y"]))), iid, owner))
        return [(owner, iid) for _, iid, owner in sorted(found, key=lambda row: (row[0], row[1]))]

    def _within_reach_of_cell(self, actor: ActorState, cell: Any) -> bool:
        if not isinstance(cell, dict):
            return True
        return self._distance_actor_to_cell(actor, Position(x=int(cell["x"]), y=int(cell["y"]))) <= 5

    def _dragged_by(self, actor: ActorState) -> list[tuple[ActorState, int]]:
        """Creatures a typed grapple lets this actor drag, with the grapple's reach (2024 Grappled: "Movable")."""
        out = []
        for _, other in self._actor_event_items():
            if other.entity_id != actor.entity_id and other.active:
                grip = next((c for _, c in self._event_items(other.conditions) if c.condition_id == "condition:typed.grappled"
                             and c.source_actor_id == actor.entity_id and c.data.get("reach_ft") is not None), None)
                if grip is not None:
                    out.append((other, int(grip.data["reach_ft"])))
        return out

    def _drag_multiplier(self, actor: ActorState) -> int:
        """Each foot of movement costs 1 extra foot while dragging, unless the creature is two or more sizes smaller."""
        from .dynamic_size import CATEGORIES, current_category
        from .dynamic_size import steps
        rank = CATEGORIES.index(current_category(self, actor)) + steps(self, actor, "act", {"carrying"})
        return 2 if any(CATEGORIES.index(current_category(self, other)) > rank - 2
                        for other, _ in self._dragged_by(actor)) else 1

    def _drag_along(self, actor: ActorState) -> tuple[dict[str, list[Position]], bool]:
        """Pull each grappled creature one square at a time toward its grappler until it is back within reach."""
        moved: dict[str, list[Position]] = {}
        stopped = False
        for other, reach in self._dragged_by(actor):
            for _ in range(64):
                if not actor.active or not other.active:
                    break
                if self._distance_actor_to_actor(actor, other) <= reach:
                    break
                options = [Position(x=other.position.x + dx, y=other.position.y + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)
                           if (dx or dy) and other.position.x + dx >= 0 and other.position.y + dy >= 0]
                if actor.position.z or other.position.z:
                    from itertools import product
                    options = [Position(x=other.position.x+dx, y=other.position.y+dy, z=other.position.z+dz)
                               for dx,dy,dz in product((-1,0,1), repeat=3) if (dx or dy or dz)
                               and min(other.position.x+dx, other.position.y+dy, other.position.z+dz) >= 0]
                    legal = [cell for cell in options if self.grid.volume_step_legal(other.position, cell,
                        occupied_cells=self._occupied_volumes_except(other.entity_id), footprint=self._footprint(other))
                        and self.grid.distance_ft(cell, actor.position) < self.grid.distance_ft(other.position, actor.position)]
                else:
                    legal = [cell for cell in options if self.grid.step_legal(other.position, cell, occupied_cells=self._occupied_cells_except(other.entity_id),
                                                                                 footprint=self._footprint(other))]
                if not legal:
                    break
                best = min(legal, key=lambda cell: (self.grid.distance_ft(cell, actor.position), cell.y, cell.x))
                moved.setdefault(other.entity_id, [other.position]).append(best)
                previous = other.position
                other.position = best
                from .movement_paths import landed_forced_step
                if landed_forced_step(self, other, previous, best):
                    stopped = True
                    break
            # The mover already committed this step. A landing may stop the
            # next step, but every remaining hold must still settle this one.
            if not actor.active or not other.active or self._distance_actor_to_actor(actor, other) > reach:
                stopped = True
                for iid, condition in self._event_items(other.conditions):
                    if condition.condition_id == 'condition:typed.grappled' and condition.source_actor_id == actor.entity_id:
                        del other.conditions[iid]
                        self._append_event('CONDITION_REMOVED', condition.source_definition_id,
                            actor_id=actor.entity_id, target_ids=(other.entity_id,),
                            payload={'condition_id': condition.condition_id, 'instance_id': iid,
                                     'reason': 'DRAG_CANNOT_RETAIN_HOLD'})
                        self._append_event('GM_RIDER', condition.source_definition_id,
                            actor_id=actor.entity_id, target_ids=(other.entity_id,),
                            payload={'rider': f'{actor.display_name} releases {other.display_name}: the hold cannot be maintained after this step.'})
        return moved, stopped

    def movement_explanation(self, actor_id: str, destination: Position | None = None) -> dict[str, Any]:
        """Read-only reasons for movement restrictions; never movement permission."""
        from .movement_explanations import describe
        return describe(self, actor_id, destination)

    def _movement_candidates(self, actor: ActorState, *, recorded=None, intent=None,
                             movement_grant_ft: int | None = None) -> list[LegalCandidate]:
        """Share pure queries for this enumeration; a caller's open pass is joined (candidate_pass is re-entrant)."""
        with candidate_pass(self):
            return self._native_movement_candidates(actor, recorded=recorded, intent=intent,
                                                    movement_grant_ft=movement_grant_ft)

    def _native_movement_candidates(self, actor: ActorState, *, recorded=None, intent=None,
                                    movement_grant_ft: int | None = None) -> list[LegalCandidate]:
        """Build native movement candidates with an optional independent query budget.

        ``movement_grant_ft`` replaces the ordinary movement pool only for this
        read-only enumeration; the commit still validates its own grant.
        """
        from .read_queries import read_frame
        # Only route construction shares reads. Candidate annotations and real
        # movement retain their own scopes; no actor/map is edited in this one.
        with read_frame(self):
            recorded = recorded or getattr(self, '_recorded_route_candidate', None)
            from . import flight, posture
            from .movement_costs import surcharge, walk_edge_surcharge
            extra_cost = surcharge(self, actor)
            spatial = bool(actor.position.z or flight.profile(self, actor).speed_ft or actor.turn_flags.get("flight_movement_overrun_ft"))
            from .movement_speeds import can_move, speed as mode_speed
            spatial |= any(mode_speed(self, actor, mode) for mode in ('swim', 'burrow'))
            from .roof_movement import profile as climbing_profile
            if self.grid.roof_surfaces or self.grid.terrain_spans.get('WATER') or climbing_profile(self, actor).virtual_wall:
                # Roof maps share one priced spatial route representation on the
                # ground and above it, including drag and a remaining Climb Speed.
                spatial = True
            query_budget_ft = flight.allowance(self, actor, 'walk', movement_grant_ft)
            if (query_budget_ft <= 0 and not spatial and not flight.mode_credit(self, actor, 'jump')) or not can_move(self, actor):
                return []
            from .creature_passage import geometry
            occupied_cells, end_blocked, extra_difficult, passage = geometry(self, actor, observed=True)
            difficult = self._hostile_difficult_cells(actor) | extra_difficult
            from .voluntary_movement import edge_predicate
            restriction = edge_predicate(self, actor)
            from .movement_routes import native_selector
            from . import lazy_menu
            # Keep native path tie selection: jump run-up can depend on the route,
            # even when the table is only asking for endpoint prices.
            selector = None if recorded is not None else native_selector(self, actor)
            limited = None
            if not spatial:
                from .passage_routes import reachable as receipt_routes
                limited = receipt_routes(self, actor, query_budget_ft, path_selector=selector)
            reachable = flight.reachable(self, actor, grant_ft=movement_grant_ft, path_selector=selector) if spatial else limited if limited is not None else self.grid.reachable(
                actor.position,
                movement_ft=query_budget_ft // self._drag_multiplier(actor),
                extra_step_cost_ft=extra_cost,
                edge_surcharge=walk_edge_surcharge(self, actor),
                occupied_cells=occupied_cells,
                difficult_cells=difficult,
                end_blocked_cells=end_blocked,
                footprint=self._footprint(actor),
                extra_step_multiplier=posture.walking_extra(self, actor),
                path_selector=selector,
                **({'edge_allowed': restriction} if restriction is not None else {}),
            )
            from .movement_routes import merge_modes, traversal_routes
            alternatives = list(getattr(reachable, 'alternatives', ()))
            for traversal in traversal_routes(self, actor, grant_ft=movement_grant_ft, path_selector=selector):
                merge_modes(reachable, traversal, alternatives)
            # AI seats gain the same supported high-jump landings as players;
            # ordinary unsupported up-and-fall jumps remain manual.
            if posture.allows_jumping(actor):
                # A single-destination intent query only ever reads jump
                # landings on that destination; price just those routes.
                jumps = flight.jumps(self, actor, reachable, grant_ft=movement_grant_ft,
                                     destinations=(frozenset((intent.destination,))
                                                   if intent is not None and intent.destination is not None
                                                   else None))
                if (getattr(self, "typed_control_modes", {}).get(actor.entity_id) in {"LOCAL_AUTO", "API_AUTO"}
                        and not any(c.data.get('jump_allow_unsupported') for c in flight.credit_rows(self, actor, 'jump'))):
                    from .falling import supported
                    jumps = {destination: route for destination, route in jumps.items()
                             if supported(self, actor, destination)}
                merge_modes(reachable, jumps, alternatives)
        out = []
        from . import movement_menu
        price_only = lazy_menu.active(self) and movement_menu.active()
        tactical = not price_only and actor.entity_id in getattr(self, "typed_actor_ids", set())
        from .target_knowledge import actors_for
        observed = {} if price_only else {a.entity_id: a for a in actors_for(self, actor)}
        hostiles = [a for a in observed.values() if a.active and relation(self, a, actor) == ENEMY] if tactical else []
        from .voluntary_movement import fear_sources, path_allowed
        fears = fear_sources(self, actor)
        reaction_cache = {}  # discarded after this one actor's movement query
        opportunity_cache = {}  # projected eligibility, one unchanged actor/menu only
        ranged_threats = {}  # immutable descriptors, scoped to this observed-actor query
        from .zones import hazard_test
        zone_hazard = None if price_only else hazard_test(self, actor)
        hazard_by_cell = {}  # one movement query, shared path prefixes only
        def dangerous(position):
            cell = (position.x, position.y, position.z)
            if cell not in hazard_by_cell:
                hazard_by_cell[cell] = zone_hazard(position)
            return hazard_by_cell[cell]
        routes = [(destination, route, False) for destination, route in reachable.items()]
        routes.extend((destination, route, True) for destination, route in alternatives
                      if recorded is None or destination != recorded.destination)
        for destination, route, route_bound in routes:
            if intent is not None and destination != intent.destination:
                continue
            path, cost = route[:2]
            mode = route[2] if len(route) > 2 else "walk"
            if extra_cost and len(route) == 2:
                cost *= self._drag_multiplier(actor)
            if recorded is not None and destination == recorded.destination:
                from .movement_routes import validate_path
                recorded_mode = recorded.metadata.get('movement_mode', 'walk')
                recorded_cost = validate_path(self, actor, recorded.canonical_path, recorded_mode)
                if recorded_cost != recorded.movement_cost_ft:
                    raise ValueError('The recorded route has a different movement cost')
                path, cost, mode = recorded.canonical_path, recorded_cost, recorded_mode
            can_jump_down = False
            if self.grid.roof_surfaces:
                from .roof_movement import valid_drop
                can_jump_down = valid_drop(self, actor, path)
                if can_jump_down and mode == "walk" and not flight.profile(self, actor).speed_ft:
                    mode = "jump_down"
            if not path_allowed(self, actor, path, sources=fears):
                continue
            # A table highlight needs prices/endpoints, not AI threat scores or
            # issued candidates. Execution/AI never enter this request scope.
            if (intent is None and recorded is None and movement_grant_ft is None
                    and getattr(self, 'typed_control_modes', {}).get(actor.entity_id, 'MANUAL')
                    not in {'LOCAL_AUTO', 'API_AUTO'}
                    and movement_menu.collect(self, actor, destination, path, cost, mode, can_jump_down,
                                               route_bound, passage)):
                continue
            metadata = {
                "compressed_path": [p.model_dump(mode="json") for p in self.grid.compress_path(path)],
                "reaction_exposure": self._movement_reaction_exposure(actor, path, cache=reaction_cache),
                "hazard_exposure": self._path_intersects_cells(
                    actor, path[1:], self.grid.qi_hazard
                ),
            }
            if route_bound or (recorded is not None and destination == recorded.destination
                               and recorded.metadata.get('explicit_movement_path')):
                metadata.update(explicit_movement_path=True, movement_mode=mode)
            if passage:
                metadata['creature_passage'] = passage
            if zone_hazard is not None:
                exposed = any(dangerous(position) for position in path[1:])
                metadata['zone_hazard_exposure'] = exposed
                metadata['hazard_exposure'] = metadata['hazard_exposure'] or exposed
            if mode != "walk" or (
                    self.grid.roof_surfaces and any(p.z for p in path)):
                metadata.update(movement_mode=mode, altitude_ft=destination.z * 5)
            if can_jump_down:
                metadata['can_jump_down'] = True
            if recorded is None or 'expected_opportunity_attacks' in recorded.metadata:
                from .movement_routes import threat_metadata
                if actor.entity_id in getattr(self, 'typed_actor_ids', set()):
                    metadata.update(threat_metadata(self, actor, path, cache=opportunity_cache, reactors=tuple(observed.values())))
                    if 'expected_opportunity_attacks' in metadata:
                        metadata['reaction_exposure'] = [r['actor_id'] for r in metadata['expected_opportunity_attacks']]
            if tactical and hostiles:
                # Factory fighters' AI weighs cover and being surrounded (fixture fights unchanged).
                nearest = min(hostiles, key=lambda h: self.grid.distance_ft(destination, h.position))
                from .directional_cover import tactical_cover
                from .attack_provenance import ranged_attacks
                if nearest.entity_id not in ranged_threats:
                    ranged_threats[nearest.entity_id] = tuple(ranged_attacks(self, nearest))
                metadata["cover_from_nearest_hostile"] = tactical_cover(
                    self, nearest, actor, destination, ranged_threats.get(nearest.entity_id))
                metadata["adjacent_hostiles"] = sum(1 for h in hostiles if self.grid.distance_ft(destination, h.position) <= 5)
            out.append(self._candidate(
                CandidateKind.MOVE, actor, SYSTEM_MOVE,
                f"{mode.replace('_', ' ').title()} to {destination.x},{destination.y} at {destination.z * 5} ft." if mode != "walk" else f"Move to {destination.x},{destination.y}",
                destination=destination,
                path=path,
                movement_cost_ft=cost,
                metadata=metadata,
            ))
        return out

    def _action_candidates(self, actor: ActorState, action: ActionDefinition, *, intent=None) -> list[LegalCandidate]:
        from . import lazy_menu
        if intent is None and lazy_menu.active(self):
            return self._action_candidates_impl(actor, action)
        out = []
        for _ in self._origin_scopes(actor, action):
            if intent is None or any(self._identity_matches(intent, kind, actor, action.source_definition_id)
                                     for kind in (CandidateKind.ACTION, CandidateKind.BONUS_ACTION)):
                out.extend(self._action_candidates_at_origin(actor, action, intent=intent))
        return out

    def _origin_scopes(self, actor: ActorState, action: ActionDefinition):
        """Enter each origin the native generator walks for action, in order: the body, then every effect origin.

        A candidate's identity is hashed inside its origin's scope, so anything that re-derives an identity walks here.
        """
        from .action_geometry import activate, origins
        with activate(self, actor, action.source_definition_id, None):
            choices = [None, *origins(self, actor, action)]
        for origin in choices:
            with activate(self, actor, action.source_definition_id, origin):
                yield origin

    def _action_candidates_at_origin(self, actor: ActorState, action: ActionDefinition, *, intent=None) -> list[LegalCandidate]:
        from .shot_geometry import scope
        with scope(self, actor, action):
            return self._action_candidates_impl(actor, action, intent=intent)

    def _action_candidates_impl(self, actor: ActorState, action: ActionDefinition, *, intent=None) -> list[LegalCandidate]:
        from . import lazy_menu, object_interaction, object_rules
        from .action_legality import deny
        source = action.source_definition_id
        if action.economy == EconomyKind.ACTION and not actor.action_available:
            return deny(source, 'ACTION', 'Your action has already been used this turn.')
        if action.economy == EconomyKind.BONUS_ACTION and not actor.bonus_action_available:
            return deny(source, 'BONUS_ACTION', 'Your Bonus Action has already been used this turn.')
        if action.economy == EconomyKind.REACTION:
            # A Reaction is only offered through its own trigger window (a foe leaving reach,
            # damage application, ...), never as a primary turn intent -- for AI and human
            # seats alike. Trigger handlers pay through their reaction-spending
            # path, including any printed additional-reaction or free-use grants.
            return deny(source, 'REACTION', 'Use this Reaction when its trigger occurs; it is not an action on your turn.')
        from .primary_intents import allows_primary
        if not allows_primary(action):
            return deny(source, 'PARENT_OPTION', 'Choose this option when you use its ability; it cannot be used by itself.')
        if not self._can_pay(actor, action.costs, source_id=action.source_definition_id):
            return []
        req_condition = action.parameters.get("requires_condition")
        if req_condition and not self._has_condition(actor, req_condition):
            # Name the missing condition (SHEETAVAIL2): the sheet's greyed row, the table's hover and the
            # refusal for a click all read this sentence, so a player sees which stance is required
            # ("You must be Prone to use this.") rather than that something unnamed is missing. The name is the
            # one the condition pill already shows (combat/presentation.condition_label), so no ability keeps a
            # second spelling; an id that yields no readable name keeps the generic sentence.
            from .presentation import condition_label
            named = condition_label(req_condition)
            if named and named != 'Effect':
                return deny(source, 'REQUIRES_CONDITION', f'You must be {named} to use this.')
            return deny(source, 'REQUIRES_CONDITION', 'The required effect or stance is not active on you.')
        req_flag = action.parameters.get("requires_turn_flag")
        if req_flag and not actor.turn_flags.get(req_flag):
            return deny(source, 'REQUIRES_TURN_FLAG', 'The required earlier action or trigger has not happened this turn.')
        if any(not actor.turn_flags.get(flag) for flag in action.parameters.get("requires_turn_flags") or ()):
            return deny(source, 'REQUIRES_TURN_FLAGS', 'Complete the required earlier attacks or triggers this turn.')
        # A weapon knocked away by a typed Disarm (owner 2026-09-26): its attacks wait until it is picked up, and only
        # then is picking it up offered.
        from .weapon_delivery import weapon_disabled
        if weapon_disabled(actor, action.source_definition_id):
            return deny(source, 'WEAPON_DISABLED', 'The weapon needed for this action is unavailable; recover it before attacking with it.')
        needs_disabled = action.parameters.get("requires_disabled_action")
        if needs_disabled and not any(c.data.get("disables_action") == needs_disabled and isinstance(c.data.get("dropped_at"), dict)
                                      and self._within_reach_of_cell(actor, c.data.get("dropped_at")) for c in actor.conditions.values()):
            return deny(source, 'DROPPED_WEAPON', 'Your dropped weapon must be within 5 feet and not held by another creature.')
        if action.parameters.get("requires_dropped_nearby") and not self._dropped_weapons_near(actor):
            return deny(source, 'NO_DROPPED_WEAPON', 'There is no dropped weapon within 5 feet to pick up.')
        held = action.parameters.get("requires_held_weapon")  # another fighter's weapon this actor took
        if held and not any(c.data.get("disables_action") == held and c.data.get("held_by") == actor.entity_id
                            for other in self.state.actors.values() for c in other.conditions.values()):
            return deny(source, 'HELD_WEAPON', 'You are not holding the weapon required for this action.')
        absent = action.parameters.get("requires_absent_condition")
        if absent and self._has_condition(actor, absent):
            return deny(source, 'BLOCKING_CONDITION', 'An effect already on you prevents this action.')
        blocked_flag = action.parameters.get("blocked_by_turn_flag")
        if blocked_flag and actor.turn_flags.get(blocked_flag):
            return deny(source, 'TURN_LIMIT', 'This action or its triggering benefit has already been used this turn.')
        if any(actor.resources.get(rid, 0) < int(amount) for rid, amount in (action.parameters.get("requires_resource") or {}).items()):
            from .resource_labels import resource_name
            needs = ', '.join(f'{amount} {resource_name(rid)}' for rid, amount in action.parameters['requires_resource'].items()
                              if actor.resources.get(rid, 0) < int(amount))
            return deny(source, 'RESOURCE_PREREQUISITE', f'You must have {needs} available before using this action.')
        if action.parameters.get("requires_grappling") and not self._dragged_by(actor):
            return deny(source, 'GRAPPLE', 'You must be grappling a creature before dragging it.')
        if action.parameters.get("summon_command") and not self._summons_commandable(actor, action):
            return deny(source, 'SUMMON_COMMAND', 'No active summon of this group is within command range and still able to receive this command.')
        if action.parameters.get("summon_group") and any(
                row.active and row.summon["status"] == "present" for row in self._summons_of(actor, action.parameters["summon_group"])):
            return deny(source, 'SUMMON_PRESENT', 'A summon of this group is already present.')
        band = action.parameters.get("hp_band")  # e.g. a Painted Formation's weaker assault below half its Hit Points
        if band and (actor.current_hp * 2 > actor.maximum_hp) != (band == "above_half"):
            return deny(source, 'HP_BAND', 'This action requires you to be ' + ('above half your maximum HP.' if band == 'above_half' else 'at half your maximum HP or less.'))
        if action.source_definition_id in {"action:an_eui.paired_bi_shou_assault", "action:an_eui.first_arm"} and self._has_condition(actor, "condition:an_eui.bi_shou_primary_unusable"):
            return deny(source, 'PRIMARY_WEAPON', 'Your primary weapon is unavailable.')
        kind = CandidateKind.ACTION if action.economy == EconomyKind.ACTION else CandidateKind.BONUS_ACTION
        if intent is None and lazy_menu.active(self) and lazy_menu.defer(action):
            return [lazy_menu.header(self, actor, action, kind)]
        if action.source_definition_id == "action:lee_jia.gather_charge":
            return self._gather_charge_candidates(actor, action, kind)
        if action.source_definition_id == "action:bai_meizhen.command_cui":
            return self._command_cui_candidates(actor, action, kind)
        from .recipients import allowed
        if action.target_kind in {"SELF", "SELF_OR_CELL"} and not allowed(self, actor, actor, action):
            return []
        if action.target_kind == "SELF":
            options = tuple(action.parameters.get("options", ()))
            if action.source_definition_id == "action:an_eui.ruin_tempered_armament_quick":
                options = ("PRIMARY_WEAPON", "PAIRED_WEAPONS")
            options = tuple(option for option in options if self._option_payable(actor, action.source_definition_id, option))
            return [self._candidate(kind, actor, action.source_definition_id, action.display_name, target_ids=(actor.entity_id,), option_ids=options)]
        if action.target_kind == "SELF_OR_CELL":
            options = ("SELF", "CELL")
            return [self._candidate(kind, actor, action.source_definition_id, action.display_name, target_ids=(actor.entity_id,), option_ids=options)]
        if action.target_kind == "VISIBLE_ACTIVE_PATTERN":
            patterns = [z.source_definition_id for z in self.state.zones.values() if z.active and z.owner_id != actor.entity_id]
            return [self._candidate(kind, actor, action.source_definition_id, action.display_name, option_ids=tuple(sorted(patterns)))] if patterns else deny(source, 'NO_PATTERN', 'There is no active enemy pattern to affect.')
        if action.target_kind == "CELL":
            out = []
            from . import candidate_knowledge
            from . import cell_placement
            from .targeting import aim_requires_line_of_effect, line_of_effect
            from .area_knowledge import enabled as area_knowledge_enabled, origin_allowed
            placement = cell_placement.profile(self, actor, action)
            max_cells = (action.range_ft or 0) // self.grid.square_size_ft
            radius_cells = (action.radius_ft or 0) // self.grid.square_size_ft
            from .target_knowledge import actors_for
            from itertools import product
            levels = sorted({0, actor.position.z} | {other.position.z for other in actors_for(self, actor)})
            from .placement_menu import axes
            xs, ys, zs = axes(self.grid, intent, levels)
            for y in ys:
                for x, z in product(xs, zs):
                    pos = Position(x=x, y=y, z=z)
                    if intent is not None and pos != intent.destination:
                        continue
                    # Some utility actions target an empty square. Their owner
                    # may require that automatic controllers only receive
                    # destinations the acting creature can perceive; manual
                    # player menus retain the full printed choice set.
                    if (action.parameters.get("ai_requires_perceived_destination")
                            and candidate_knowledge.active(self)
                            and not candidate_knowledge.aim_allowed(self, actor, pos, action)):
                        continue
                    if (
                        self._effect_distance_to_cell(actor, pos) <= max_cells * self.grid.square_size_ft
                        and (not aim_requires_line_of_effect(action)
                             or line_of_effect(self, actor, destination=pos))
                        and origin_allowed(self, actor, action, pos)
                    ):
                        area = None
                        if action.radius_ft is not None:
                            area = CandidateAreaProjection(
                                center=pos,
                                radius_cells=radius_cells,
                                affected_cells=self.grid.cells_in_radius(pos, radius_cells),
                            )
                        metadata = None
                        shape, safety, warning = {}, {}, ''
                        if placement is not None:
                            if not cell_placement.legal(self, actor, action, pos, placement=placement, preview=True):
                                continue
                            metadata = cell_placement.metadata(self, actor, action, placement=placement)
                        elif action.resolution_kind == "TYPED":
                            # Typed area abilities: only squares whose area catches an enemy,
                            # and the AI's damage estimate counts the enemies caught.
                            shape = (action.parameters.get("typed") or {}).get("area") or {}
                            if shape.get("size_ft"):
                                # Counted in the shape it lands in (owner 2026-09-26, step 13): a line or cone
                                # runs from the caster through this square, not a circle around it.
                                from .area_safety import preview

                                caught, safety, warning = preview(self, actor, action, pos,
                                                                  actors=candidate_knowledge.roster(self))
                            else:
                                caught = self._typed_hostiles_within(actor, pos, action.radius_ft or 0)
                            if not caught:
                                if not area_knowledge_enabled(self) and not (action.parameters.get("typed") or {}).get("zone_spec"):
                                    continue
                                # Players may legally blast a seen empty square. Knowledge-only
                                # empty-area metadata keeps the existing AI filter inert there.
                                # Cell actions that are not area effects (for example, a teleport landing)
                                # can opt out of this AI-only empty-area marker with ai_empty_area_filter=False.
                                if action.parameters.get("ai_empty_area_filter", True):
                                    metadata = {"expected_damage": 0, "hostiles_in_area": 0, "empty_area": True}
                            else:
                                metadata = {"expected_damage": int(action.parameters.get("expected_damage") or 0) * caught,
                                            "hostiles_in_area": caught}
                        if action.resolution_kind == 'TYPED' and shape.get('size_ft'):
                            metadata = {**(metadata or {}), **safety}
                        else:
                            warning = ''
                        # Estimate using observed occupants first. Empty damage
                        # areas need no additional terrain sight query.
                        if ((action.radius_ft is not None or (action.parameters.get('typed') or {}).get('area'))
                                and not candidate_knowledge.aim_allowed(self, actor, pos, action)):
                            continue
                        out.append(self._candidate(
                            kind, actor, action.source_definition_id,
                            f"{action.display_name} at {x},{y}" + (f" — {warning}" if warning else ''),
                            destination=pos, area=area, metadata=metadata,
                        ))
                        from .placement_menu import representative
                        root = representative(self, actor, action, out[-1], intent=intent)
                        if root is not None:
                            return [root]
            return out or deny(source, 'NO_AREA', 'No square within range has a clear line of effect and an eligible target or permits this area effect.')
        if action.target_kind in {"HOSTILE_ENTITY", "HOSTILE_ENTITY_OR_SELF"}:
            targets = [a for a in self.state.actors.values() if relation(self, a, actor) == ENEMY]
            if action.target_kind == "HOSTILE_ENTITY_OR_SELF":
                targets.append(actor)
        elif action.target_kind == "ALLY_OR_SELF":
            targets = [a for a in self.state.actors.values() if a.active and relation(self, a, actor) == ALLY]
        elif action.target_kind == "ANY_CREATURE":
            targets = list(self.state.actors.values())
        else:
            targets = []
        out = []
        for target in targets:
            if intent is not None and intent.target_ids != (target.entity_id,):
                continue
            if not allowed(self, actor, target, action, allow_remembered=True):
                continue
            from .target_knowledge import Knowledge, knowledge
            # An owned visibility exception has already passed the shared
            # recipient contract; it may identify an otherwise unknown creature.
            known = knowledge(self, actor, target, action) or Knowledge('DIRECT', target.position)
            options = tuple(action.parameters.get("modes", action.parameters.get("options", ())))
            if action.source_definition_id == "action:an_eui.scouring_destruction_blast":
                options = ("DEEPEN",) + tuple(action.parameters.get("break_guard_options", ()))
            if action.source_definition_id == "action:an_eui.first_arm":
                options = tuple(action.parameters.get("break_guard_options", ()))
            options = tuple(option for option in options if self._option_payable(actor, action.source_definition_id, option))
            from .shot_geometry import receipt as shot_receipt
            remembered = known.mode == 'LAST_OBSERVED'
            from .targeting import remembered_square_label
            out.append(self._candidate(kind, actor, action.source_definition_id, action.display_name,
                target_ids=(target.entity_id,), option_ids=options,
                destination=known.position if remembered else None,
                metadata={'target_knowledge': known.mode, 'expected_damage': 0,
                          'target_label': remembered_square_label(self, actor, target)} if remembered else shot_receipt(self, actor, target)))
        from . import object_rules, objects

        object_ids = set()
        for ids in (object_interaction.door_targets(self, actor, action), object_interaction.targets(self, actor, action),
                    object_rules.expression_targets(self, actor, action), objects.object_targets(self, actor, action)):
            if ids is not None:
                object_ids.update(ids)
        for object_id in sorted(object_ids):
            if intent is not None and intent.target_ids != (object_id,):
                continue
            obj = self.state.objects.get(object_id)
            if obj is None or obj.destroyed:
                continue
            # Attackable objects carry AC/HP; an action that merely centers an area on an
            # object (reviewed typed `object_recipient`) needs neither.
            if (obj.ac is None or obj.current_hp is None) and not (action.parameters.get("typed") or {}).get("object_recipient"):
                continue
            from .attack_reach import maximum as attack_maximum
            maximum = attack_maximum(self, actor, action)
            from .object_geometry import target_cells
            # One occupied square must satisfy BOTH constraints. A near hidden
            # end cannot borrow sight from a visible end outside this action's range.
            if not any((maximum is None or self._effect_distance_to_cell(actor, cell) <= maximum)
                       and self._line_of_sight_actor_to_cell(actor, cell)
                       for cell in target_cells(self, obj)):
                continue
            options = tuple(option for option in action.parameters.get("modes", action.parameters.get("options", ()))
                            if self._option_payable(actor, action.source_definition_id, option))
            out.append(self._candidate(kind, actor, action.source_definition_id, action.display_name,
                                       target_ids=(object_id,), option_ids=options, metadata={"object_target": True}))
        return out

    # Options whose resolution spends a resource: offered only while payable, so
    # a fighter who runs dry mid-fight is never handed an option it cannot pay.
    OPTION_COSTS: dict[tuple[str, str], dict[str, int]] = {
        ("action:an_eui.scouring_destruction_blast", "DEEPEN"): {"resource:an_eui.stamina": 1},
        ("action:an_eui.ruin_tempered_armament_quick", "PAIRED_WEAPONS"): {"resource:an_eui.stamina": 1},
    }

    def _typed_hostiles_within(self, actor: ActorState, center: Position, radius_ft: int) -> int:
        from .target_knowledge import actors_for
        return sum(1 for other in actors_for(self, actor)
                   if other.active and relation(self, other, actor) == ENEMY
                   and self.grid.distance_ft(center, other.position) <= radius_ft)

    def _option_payable(self, actor: ActorState, source_id: str, option: str) -> bool:
        costs = self.OPTION_COSTS.get((source_id, option), {})
        return all(actor.resources.get(resource_id, 0) >= amount for resource_id, amount in costs.items())

    def _command_cui_candidates(
        self,
        actor: ActorState,
        action: ActionDefinition,
        kind: CandidateKind,
    ) -> list[LegalCandidate]:
        """Generate one exact legal candidate family per Cui command mode.

        The Gate 5 parent exposed STRIKE, DODGE, DASH, and HOLD over one shared
        HOSTILE_ENTITY_OR_SELF target domain.  That allowed a STRIKE option to
        inherit Bai Meizhen as its target.  Gate 5.1 binds each mode to its own
        legal target shape while preserving the accepted nested Cui activation.
        """
        cui = self.state.actors[CUI]
        if not cui.active:
            from .action_legality import deny
            return deny(action.source_definition_id, 'COMPANION_INACTIVE', 'Your companion is inactive and cannot receive a command.')

        def command_visible(target: ActorState) -> bool:
            from .target_knowledge import knowledge
            known = knowledge(self, actor, target)
            if known is None or known.mode != 'DIRECT':
                return False  # an order to chase a creature cannot disclose its hidden destination
            if not self._target_in_range(actor, target, action):
                return False
            return self._line_of_sight_actor_to_actor(actor, target)

        out: list[LegalCandidate] = []
        actors = sorted(self.state.actors.values(), key=lambda row: row.entity_id)

        # STRIKE is hostile-only.  The exact hostile target is bound into the
        # candidate and the single option remains visible in every interface.
        for target in actors:
            if not target.active or relation(self, target, cui) != ENEMY or target.entity_id == CUI:
                continue
            if not command_visible(target):
                continue
            out.append(self._candidate(
                kind,
                actor,
                action.source_definition_id,
                "Command Cui — Strike",
                target_ids=(target.entity_id,),
                option_ids=("STRIKE",),
                metadata={"command_mode":"STRIKE", "target_domain":"ACTIVE_HOSTILE"},
            ))

        # DODGE and HOLD are self-contained companion commands.  DODGE names
        # Cui explicitly; HOLD has no external target because the resolver
        # operates directly on Cui in both cases.
        out.append(self._candidate(
            kind,
            actor,
            action.source_definition_id,
            "Command Cui — Dodge",
            target_ids=(CUI,),
            option_ids=("DODGE",),
            metadata={"command_mode":"DODGE", "target_domain":"CUI_ONLY"},
        ))
        out.append(self._candidate(
            kind,
            actor,
            action.source_definition_id,
            "Command Cui — Hold",
            option_ids=("HOLD",),
            metadata={"command_mode":"HOLD", "target_domain":"CUI_ONLY"},
        ))

        # DASH preserves the accepted target-directed movement implementation.
        # Any active non-Cui actor may be the objective; no attack is resolved.
        # Binding the objective position also keeps hostile DASH candidates
        # identity-distinct from hostile STRIKE candidates without changing the
        # global candidate identity contract.
        for target in actors:
            if not target.active or target.entity_id == CUI:
                continue
            if not command_visible(target):
                continue
            out.append(self._candidate(
                kind,
                actor,
                action.source_definition_id,
                "Command Cui — Dash",
                target_ids=(target.entity_id,),
                destination=target.position,
                option_ids=("DASH",),
                metadata={"command_mode":"DASH", "target_domain":"ACTIVE_NON_CUI_OBJECTIVE"},
            ))
        return out

    def _candidate(
        self,
        kind: CandidateKind,
        actor: ActorState,
        source_definition_id: str,
        display_name: str,
        *,
        target_ids: Iterable[str] = (),
        destination: Position | None = None,
        path: tuple[Position, ...] = (),
        movement_cost_ft: int = 0,
        option_ids: Iterable[str] = (),
        area: CandidateAreaProjection | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> LegalCandidate:
        # Query-only observed geometry. No view is active during execution or
        # historical/player menu generation (combat/candidate_knowledge.py).
        from .candidate_knowledge import roster
        typed_action = self.action_catalog.get(source_definition_id)
        # Query-only structured identity travels to human and model/AI lists.
        # It is deliberately absent from _candidate_identity and all legality.
        if typed_action is not None and typed_action.variant is not None:
            metadata = {**(metadata or {}), "variant": typed_action.variant.model_dump(mode="json")}
        if typed_action is not None and typed_action.resolution_kind == "TYPED" and "expected_damage" not in (metadata or {}):
            expected = int(typed_action.parameters.get("expected_damage") or 0)
            if typed_action.target_kind == "SELF" and typed_action.radius_ft:
                # Areas centred on the user count the enemies inside.
                expected *= self._typed_hostiles_within(actor, actor.position, typed_action.radius_ft)
            metadata = {**(metadata or {}), "expected_damage": expected}
        if typed_action is not None and typed_action.resolution_kind == "TYPED":
            utility = typed_action.parameters.get('rider_utility')
            if type(utility) is int and utility:
                metadata = {**(metadata or {}), 'rider_utility': utility}
        from .relations import enabled
        if typed_action is not None and enabled(self) and int((metadata or {}).get('expected_damage') or 0) > 0:
            shape = (typed_action.parameters.get('typed') or {}).get('area') or {}
            if shape.get('size_ft'):
                from .typed_executor import _area_targets
                from .area_knowledge import preview_engine
                view = preview_engine(self, actor)
                caught = sum(relation(view, actor, other) != ENEMY for other in _area_targets(view, actor, destination, shape, actors=roster(self)))
                if caught:
                    metadata = {**(metadata or {}), 'nonenemy_area_count': caught}
        if (typed_action is not None and typed_action.target_kind == 'SELF'
                and ((typed_action.parameters.get('typed') or {}).get('area') or {}).get('size_ft')):
            from .area_safety import preview
            safety = preview(self, actor, typed_action, destination, actors=roster(self))
            if safety is not None:
                _, extra, warning = safety
                metadata = {**(metadata or {}), **extra}
                if warning:
                    display_name += f' — {warning}'
        identity = self._candidate_identity(kind, actor, source_definition_id, target_ids, destination)
        decision_id = identity['decision_id']
        if (metadata or {}).get('explicit_movement_path'):
            identity['movement_path'] = [p.model_dump(mode='json') for p in path]
            identity['movement_mode'] = metadata.get('movement_mode', 'walk')
        origin = identity.get('effect_origin')
        if origin:
            metadata = {**(metadata or {}), 'effect_origin': origin}
            display_name += f" from {origin['label']} ({origin['position']['x']},{origin['position']['y']})"
        candidate_id = f"candidate:{canonical_sha256(identity)[:24]}"
        typed_options = tuple(option_ids)
        domains = choice_domains_for(source_definition_id, typed_options, kind=kind)
        status = choice_authority_status(typed_options, domains)
        return LegalCandidate(
            candidate_id=candidate_id,
            decision_id=decision_id,
            state_version=self.state.state_version,
            kind=kind,
            actor_id=actor.entity_id,
            source_definition_id=source_definition_id,
            display_name=display_name,
            target_ids=tuple(target_ids),
            destination=destination,
            canonical_path=path,
            movement_cost_ft=movement_cost_ft,
            option_ids=typed_options,
            choice_domains=domains,
            choice_authority_status=status,
            area=area,
            metadata=metadata or {},
        )

    def _candidate_identity(self, kind, actor, source_definition_id, target_ids, destination):
        """Shared identity for native objects and untrusted intent query hints."""
        decision_id = self.decision_id(actor)
        identity = {
            "decision_id": decision_id,
            "kind": kind.value,
            "actor_id": actor.entity_id,
            "source_definition_id": source_definition_id,
            "target_ids": list(target_ids),
            "destination": destination.model_dump(mode="json") if destination else None,
            "state_version": self.state.state_version,
        }
        from .action_geometry import record_for
        origin = record_for(self, actor, source_definition_id)
        if origin:
            identity['effect_origin'] = origin
        return identity

    def _identity_matches(self, intent, kind, actor, source):
        identity = self._candidate_identity(kind, actor, source, intent.target_ids, intent.destination)
        return intent.candidate_id == f"candidate:{canonical_sha256(identity)[:24]}"

    def _placement_root_candidates(self, intent, actor, *, accept=None) -> tuple[LegalCandidate, ...]:
        """Placement-picker root rows whose identity binds the intent to a source.

        Shared by candidates_for_intent (exact persistence/recovery binding)
        and Gate4ControllerEngine.candidate_for_click (the click-time twin):
        both match _identity_matches over action_sources in every origin
        scope, then regenerate those sources under the placeholder query. Roots
        are generated only for a targetless intent. accept filters the rows
        (the click path quotes decision, version, actor and destination; the
        intent path defaults to its own candidate id); only rows the native
        generator marked as placement pickers are returned.
        """
        if actor is None or intent.destination is not None:
            return ()
        matched_sources = frozenset(
            source for source in self.action_sources(actor)
            if any(self._identity_matches(intent, kind, actor, source)
                   for _ in self._origin_scopes(actor, self.action_catalog[source])
                   for kind in CandidateKind))
        if not matched_sources:
            return ()
        from .placement_menu import query
        keep = accept or (lambda row: row.candidate_id == intent.candidate_id)
        with query():
            return tuple(row for row in self._generate_legal_candidates(sources=matched_sources)
                         if row.metadata.get('placement_picker') and keep(row))

    @contextmanager
    def _reuse_legal_candidates(self, candidates):
        """Legacy persistence scope; execution now always regenerates its choice.

        Kept for saved-fight callers in the Gate3 lock. Supplied objects are never
        retained or used as authority, including during nested state mutations.
        """
        yield

    def candidates_for_intent(self, intent: ActionIntent) -> tuple[LegalCandidate, ...]:
        """Exact persistence/recovery binding for ordinary and explicit GM commands.

        Actor/AI menus never offer a relation command. The owner-facing service
        builds it; actor/provider payloads cannot supply relation_change.
        """
        if intent.table_fact is not None:
            if intent.relation_change is not None:
                raise ValueError('Use one owner command at a time.')
            from .table_facts import command_candidate
            return (command_candidate(self, intent.table_fact),)
        if intent.relation_change is not None:
            from .relations import command_candidate
            return (command_candidate(self, intent.relation_change),)
        if intent.movement_path is not None:
            from .movement_routes import explicit_candidate
            return (explicit_candidate(self, intent.actor_id, intent.movement_path, intent.movement_mode or 'walk'),)
        if intent.movement_mode is not None:
            raise ValueError('A movement mode requires a chosen route')
        from .candidate_knowledge import binding_candidates
        prepared = binding_candidates(self)
        if prepared is not None:
            return prepared
        # Ordinary choices already carry enough identity to regenerate just
        # their native action: preview, PREPARE and resolution each validate
        # afresh. Picker roots bind through their source.
        matched = tuple(c for c in self._generate_legal_candidates(intent) if c.candidate_id == intent.candidate_id)
        if matched:
            return matched
        if intent.destination is None:
            roots = self._placement_root_candidates(intent, self.deciding_actor())
            if roots:
                return roots
        # Malformed/stale identity hints must preserve the native mismatch error
        # and candidate metadata, rather than pretending the ID never existed.
        matched = tuple(c for c in self._generate_legal_candidates() if c.candidate_id == intent.candidate_id)
        if (matched or self.state.terminal_result is not None or self.state.pending_resolution is not None
                or intent.state_version != self.state.state_version):
            # A stale intent can never bind, so it needs no projected query.
            return matched
        # A known-square area or personal-knowledge move can be absent from the
        # real-roster preview when remembered or unseen creatures occupy that
        # space. Validate that exact candidate again through the pure AI view,
        # then execute against the actual roster.
        from .candidate_knowledge import query
        with query(self):
            projected = self.legal_candidates()
        return tuple(c for c in projected if c.candidate_id == intent.candidate_id
                     and c.destination is not None
                     and (c.kind == CandidateKind.MOVE
                          or (c.source_definition_id in self.action_catalog
                              and (self.action_catalog[c.source_definition_id].parameters.get('typed') or {}).get('area'))))

    def bind_recorded_move(self, intent, binding):
        """Replay/recovery only: validate the journal's route, never reroute it.

        Absence of route fields preserves old intent serialization and identity.
        The recorded route is revalidated by fresh generation on execute.
        """
        recorded = LegalCandidate.model_validate(binding)
        if recorded.kind != CandidateKind.MOVE or intent.movement_path is not None:
            return None
        previous = getattr(self, '_recorded_route_candidate', None)
        self._recorded_route_candidate = recorded
        try:
            candidates = self.legal_candidates()
            candidate = next((c for c in candidates if c.candidate_id == intent.candidate_id), None)
            if candidate is None:
                from .candidate_knowledge import query
                with query(self):
                    candidate = next((c for c in self.legal_candidates() if c.candidate_id == intent.candidate_id), None)
        finally:
            self._recorded_route_candidate = previous
        if candidate is not None and candidate.model_dump(mode='json') == binding:
            self._recorded_intent_route = recorded
        return candidate

    def execute_intent(self, intent: ActionIntent) -> None:
        from . import posture
        if self.state.terminal_result is not None:
            raise self._intent_error("GATE2_MATCH_TERMINAL", "The match is already terminal.", intent)
        self._prepared_candidates = None  # single use, including failures
        recorded = self.__dict__.pop('_recorded_intent_route', None)
        previous = getattr(self, '_recorded_route_candidate', None)
        if recorded is not None and recorded.candidate_id == intent.candidate_id:
            self._recorded_route_candidate = recorded
        try:
            candidates = {c.candidate_id: c for c in self.candidates_for_intent(intent)}
        finally:
            self._recorded_route_candidate = previous
        candidate = candidates.get(intent.candidate_id)
        if candidate is None:
            raise self._intent_error("GATE2_STALE_OR_ILLEGAL_CANDIDATE", "The candidate is not legal in the current state.", intent)
        if intent.state_version != self.state.state_version or intent.decision_id != candidate.decision_id:
            raise self._intent_error("GATE2_STALE_INTENT", "The action intent was generated from a stale state version or decision point.", intent)
        expected_actor_id = self.state.pending_resolution.actor_id if self.state.pending_resolution is not None else self.state.current_actor_id
        if intent.actor_id != expected_actor_id or intent.actor_id != candidate.actor_id:
            raise self._intent_error("GATE2_WRONG_ACTOR", "The intent actor is not the current decision owner.", intent)
        if tuple(intent.target_ids) != candidate.target_ids:
            raise self._intent_error("GATE2_TARGET_MISMATCH", "The intent targets do not match the selected legal candidate.", intent)
        if intent.destination != candidate.destination:
            raise self._intent_error("GATE2_DESTINATION_MISMATCH", "The intent destination does not match the selected legal candidate.", intent)
        option_findings = validate_option_selection(candidate, intent.option_ids)
        if option_findings:
            raise self._intent_error(
                "GATE2_INVALID_OPTION",
                f"The intent option composition is not legal for the selected candidate: {', '.join(option_findings)}.",
                intent,
            )
        if (
            candidate.source_definition_id == "action:bai_meizhen.command_cui"
            and tuple(intent.option_ids) != candidate.option_ids
        ):
            raise self._intent_error(
                "GATE5_CUI_COMMAND_MODE_MISMATCH",
                "The Cui command intent must select the one exact mode bound to its legal candidate.",
                intent,
            )
        actor = self.state.actors[intent.actor_id]
        self._active_intent = intent
        self._active_candidate = candidate
        self._active_action_source_id = candidate.source_definition_id
        settle_action = (
            candidate.kind in {CandidateKind.ACTION, CandidateKind.BONUS_ACTION, CandidateKind.OPTIONAL_RIDER}
            and candidate.source_definition_id != 'system:combat.fight_setup'
            and intent.relation_change is None and intent.table_fact is None
        )
        try:
            with self._transaction(candidate.source_definition_id, intent.intent_id, actor.entity_id,
                                   settle_before_victory=settle_action):
                before_acceptance = self.state.event_sequence
                self._append_event("INTENT_ACCEPTED", candidate.source_definition_id, actor_id=actor.entity_id, target_ids=candidate.target_ids, payload={
                    "candidate_id": candidate.candidate_id,
                    "kind": candidate.kind.value,
                    "option_ids": list(intent.option_ids),
                })
                if intent.relation_change is not None:
                    from .relations import apply_change
                    apply_change(self, intent.relation_change)
                    return
                if intent.table_fact is not None:
                    from .table_facts import apply
                    apply(self, intent.table_fact)
                    return
                if candidate.source_definition_id == 'system:combat.fight_setup':
                    from .fight_setup import resolve
                    resolve(self, intent)
                    self._open_first_turn()
                elif candidate.source_definition_id == 'system:combat.stand_up':
                    posture.stand_up(self, actor)
                elif candidate.kind == CandidateKind.MOVE:
                    self._resolve_movement(actor, candidate, intent, interrupt_after=before_acceptance)
                elif candidate.kind in {CandidateKind.ACTION, CandidateKind.BONUS_ACTION}:
                    completed = True
                    if candidate.source_definition_id.startswith("system:combat.ready:"):
                        from .prepared_actions import prepare
                        prepare(self, actor, candidate)
                    else:
                        action = self.action_catalog[candidate.source_definition_id]
                        from .technique_interception import activation
                        typed_activation = getattr(action.resolution_kind, "value", action.resolution_kind) == "TYPED"
                        stored = False
                        try:
                            with activation(self, actor, action, candidate, intent) as (action, resolved_candidate, canceled):
                                completed = not canceled
                                if completed:
                                    completed = self._resolve_action(actor, action, resolved_candidate, intent) is not False
                                if completed:
                                    self._run_final_riders("resolution_final", self, actor, action, resolved_candidate, intent)
                                stored = completed
                        finally:
                            if typed_activation:
                                from .ai_tactics import note_free_setting
                                # Records whether this activation completed, so the AI restraint note can tell a real
                                # resolution from a canceled, vetoed or failed declaration. Saved and restored rather
                                # than cleared, so a nested completion inside it cannot erase the outer activation's mark.
                                previous_mark = self._activation_stored_intent
                                self._activation_stored_intent = intent.intent_id if stored else None
                                # Includes declarations canceled before _resolve_action, as well as counter,
                                # start-veto and exception exits. This is the general transient-state boundary
                                # for accepted foreground typed Actions and Bonus Actions only.
                                # Nested follow-ups and reactions do not reach it.
                                try:
                                    note_free_setting(self, actor, action, candidate, intent)
                                finally:
                                    self._activation_stored_intent = previous_mark
                    if completed and getattr(self, "typed_actor_ids", None) and self.state.terminal_result is None:
                        from . import (
                            typed_reactions  # "a marked creature completes an Action ..." (R3, owner 2026-09-26),
                        )
                        typed_reactions.on_action_completed(self, actor, candidate.kind.value, candidate.source_definition_id)
                elif candidate.kind == CandidateKind.OPTIONAL_RIDER:
                    self._resolve_optional_rider(actor, candidate, intent)
                elif candidate.kind == CandidateKind.TAKE_NO_OPTIONAL_ACTION:
                    self._append_event("OPTIONAL_ACTION_DECLINED", candidate.source_definition_id, actor_id=actor.entity_id)
                    self.state.pending_resolution = None
                elif candidate.kind == CandidateKind.HOLD_POSITION:
                    from .hold_position import claim
                    claim(self, actor)
                    self._append_event("HOLD_POSITION_COMMITTED", candidate.source_definition_id, actor_id=actor.entity_id)
                elif candidate.kind == CandidateKind.END_TURN:
                    pass
                else:
                    raise self._intent_error("GATE2_UNSUPPORTED_CANDIDATE_KIND", "Unsupported candidate kind.", intent)
            if candidate.kind == CandidateKind.END_TURN:
                self._active_turn_advancing = True
                try:
                    self.end_turn(intent.intent_id)
                finally:
                    self._active_turn_advancing = False
        finally:
            self._active_intent = None
            self._active_candidate = None
            self._active_action_source_id = None

    # ------------------------------------------------------------------
    # Movement and opportunity/hazard handling
    # ------------------------------------------------------------------
    def _run_final_riders(self, point: str, *args: Any) -> None:
        """Engine final riders: after a completed resolution (``resolution_final``: watched-ability lockouts) and after
        settled attack damage (``attack_damage_final``: attached Concentration saves, attack-reduction records).

        Riders return None and cannot rewrite a declared terminal result.
        """
        previous = getattr(self, "_final_rider_active", False)
        terminal = self.state.terminal_result.model_copy(deep=True) if self.state.terminal_result is not None else None
        self._final_rider_active = True
        try:
            if point == "resolution_final":
                from .action_availability import reused_after
                replies = (reused_after(*args),)
            else:
                from .attached_concentration import attached_concentration_save
                from .typed_reactions import finish
                replies = (attached_concentration_save(*args), finish(*args))
            if any(reply is not None for reply in replies):
                raise ValueError(f"{point} must return None")
            if terminal is not None and self.state.terminal_result != terminal:
                raise ValueError("final riders cannot rewrite a declared terminal result")
        finally:
            self._final_rider_active = previous

    def _voluntary_step_allowed(self, actor: ActorState, previous: Position, destination: Position) -> bool:
        from .voluntary_movement import blocking_source
        source = blocking_source(self, actor, previous, destination)
        if source is None:
            return True
        self._append_event("PASSIVE_TRIGGERED", SYSTEM_MOVE, actor_id=actor.entity_id,
                           payload={"log": f"{actor.display_name} stops: Frightened prevents a step closer to {source.display_name} while that creature is visible."})
        return False
    def _record_movement_collision(self, actor: ActorState, destination: Position) -> None:
        """An accepted move stops before an obstructed step without charging it."""
        from .target_knowledge import movement_contact
        if not movement_contact(self, actor, destination):
            self._append_event("PASSIVE_TRIGGERED", SYSTEM_MOVE, actor_id=actor.entity_id,
                               payload={"log": "Movement stopped before a blocked space.",
                                        "attempted_destination": destination.model_dump(mode="json")})

    def move_path(self, actor: ActorState, path: tuple[Position, ...], source: str, *,
                  kind: str = 'willing', feet: int | None = None, intent: ActionIntent | None = None,
                  provokes: bool = True, ignore_oa_from: tuple[str, ...] = (),
                  source_actor_id: str | None = None) -> int:
        """Recorded plug-in path execution; see combat.movement_paths for its contract."""
        from .movement_paths import resolve
        return resolve(self, actor, path, source, kind=kind, feet=feet, intent=intent,
                       provokes=provokes, ignore_oa_from=ignore_oa_from, source_actor_id=source_actor_id)

    def grant_movement(self, actor: ActorState, path: tuple[Position, ...], source: str, *,
                       feet: int, intent: ActionIntent | None = None, provokes: bool = True,
                       ignore_oa_from: tuple[str, ...] = (), mode: str | None = None) -> int:
        """Native granted path entry for Patrol, Interpose and selective exemptions."""
        from .granted_movement import resolve_path
        return resolve_path(self, actor, path, source, feet=feet, intent=intent,
                            provokes=provokes, ignore_oa_from=ignore_oa_from, mode=mode)

    def _resolve_movement(self, actor: ActorState, candidate: LegalCandidate, intent: ActionIntent, *,
                          granted_ft: int | None = None, ignore_oa_from: tuple[str, ...] = (),
                          grant_source: str | None = None, interrupt_after: int | None = None,
                          movement_context: dict | None = None) -> None:
        from .movement_sequences import sequence
        with sequence(self, actor, context=movement_context):
            self._resolve_movement_sequence(actor, candidate, intent, granted_ft=granted_ft,
                ignore_oa_from=ignore_oa_from, grant_source=grant_source, interrupt_after=interrupt_after)

    def _resolve_movement_sequence(self, actor, candidate, intent, *, granted_ft=None,
                                   ignore_oa_from=(), grant_source=None, interrupt_after=None):
        from .movement_steps import opportunity_policy
        with opportunity_policy(self, actor, ignore_oa_from, candidate.canonical_path):
            self._resolve_movement_with_policy(actor, candidate, intent, granted_ft=granted_ft,
                ignore_oa_from=ignore_oa_from, grant_source=grant_source, interrupt_after=interrupt_after)

    def _resolve_movement_with_policy(self, actor: ActorState, candidate: LegalCandidate, intent: ActionIntent, *,
                          granted_ft: int | None = None, ignore_oa_from: tuple[str, ...] = (),
                          grant_source: str | None = None, interrupt_after: int | None = None) -> None:
        if granted_ft is not None and (type(granted_ft) is not int or granted_ft < 0):
            raise ValueError('granted movement requires nonnegative integer feet')
        from .movement_speeds import can_move
        if granted_ft is not None and not can_move(self, actor):
            return
        if interrupt_after is not None and int(actor.turn_flags.get("movement_interrupted_sequence", 0)) > interrupt_after:
            # A prepared response to INTENT_ACCEPTED already ended this move.
            # Its displacement/payment receipts stand; do not validate or charge
            # a path bound to the actor's space before that response.
            self._append_event("MOVEMENT_COMMITTED", grant_source or SYSTEM_MOVE, actor_id=actor.entity_id,
                payload={"destination": actor.position.model_dump(mode="json"),
                         "path": [actor.position.model_dump(mode="json")], "cost_ft": 0,
                         "planned_cost_ft": candidate.movement_cost_ft, "interrupted": True})
            return
        from . import flight
        mode = str(candidate.metadata.get("movement_mode") or ("fly" if any(p.z for p in candidate.canonical_path) and flight.profile(self, actor).speed_ft else "walk"))
        # A separate grant only constrains the creature whose grant is active.
        # Nested movement by a reaction target, and native grants made outside
        # the extension scope, use the caller's declared grant. Ordinary moves
        # still use their own remaining allowance.
        active_grant = getattr(self, "_granted_movement_budget", None)
        if not isinstance(active_grant, dict) or active_grant.get("actor") is not actor:
            active_grant = None
        spent_ft = 0
        paid_ft = 0
        def budget(previous, destination) -> int:
            left = None
            if granted_ft is not None:
                # Only the active grant owned by this mover can reduce its pool.
                remaining_grant = (granted_ft if active_grant is None else
                                   min(granted_ft, int(active_grant.get("grant", granted_ft))))
                left = remaining_grant - spent_ft
            return flight.edge_allowance(self, actor, previous, destination, mode, left)
        def spend_step_rider(feet):
            nonlocal spent_ft
            if type(feet) is not int or feet < 0 or feet > budget(previous, nxt):
                return False
            if granted_ft is None:
                flight.spend(actor, feet)
            else:
                spent_ft += feet
                if active_grant is not None and not active_grant.get('exposed'):
                    actor.movement_remaining_ft = max(0, actor.movement_remaining_ft - feet)
            from types import MappingProxyType
            current_step = getattr(self, '_movement_step_context', None) or {}
            if current_step.get('actor_id') == actor.entity_id:
                self._movement_step_context = MappingProxyType({**current_step, 'allowance_ft': budget(previous, nxt)})
            return True
        path = candidate.canonical_path
        if not path or path[0] != actor.position or path[-1] != candidate.destination:
            raise self._intent_error("GATE2_MOVEMENT_PATH_INVALID", "The movement candidate path is invalid.", intent)
        if len(path) > 1:
            limits = tuple(flight.path_limits(self, actor, path, mode, grant_ft=granted_ft))
            if limits[0] <= 0 or candidate.movement_cost_ft > max(limits):
                raise self._intent_error("GATE2_MOVEMENT_BUDGET_EXCEEDED", "Movement exceeds the remaining movement budget.", intent)
        if mode == "jump" and not flight.valid_jump(self, actor, path, preview=True):
            raise self._intent_error("GATE2_MOVEMENT_PATH_INVALID", "That high jump exceeds this creature's jump height.", intent)
        from .roof_movement import valid_climb, valid_drop
        if mode == "climb" and not valid_climb(self, actor, path):
            raise self._intent_error("GATE2_MOVEMENT_PATH_INVALID", "Start a climb from a supported space or your existing grip.", intent)
        if mode == "jump_down" and not valid_drop(self, actor, path):
            raise self._intent_error("GATE2_MOVEMENT_PATH_INVALID", "Jump down by stepping from a supported edge into open space.", intent)
        if mode == "climb":
            # A virtual-wall grip is recorded before the first step, so no
            # settlement during the route can drop the climber mid-route.
            from .roof_movement import hold_virtual_wall
            hold_virtual_wall(self, actor, path)
        jump_receipts = flight.prepare(self, actor, mode, path)
        climb_checked = False
        previous = actor.position
        traversed = [path[0]]
        forced_steps = 0  # route squares at the end the mover did not choose (a Deny Passage separation)
        # A separation during this walk is recorded by this walk's receipt alone (boundary_passage.separate skips its own record).
        from .creature_passage import geometry, finish, entered
        occupied_cells, end_blocked, extra_difficult, passage = geometry(self, actor)
        difficult = self._hostile_difficult_cells(actor) | extra_difficult
        drag = self._drag_multiplier(actor)
        dragged: dict[str, list[Position]] = {}
        interruptions = []
        stop_sequence = int(actor.turn_flags.get("movement_interrupted_sequence", 0)) if interrupt_after is None else interrupt_after
        # Native movement scope: plug-ins ask movement_scope(actor_id) while these steps,
        # and the reactions and opportunity attacks they provoke, resolve.
        with self._movement_scope(actor, grant_source or SYSTEM_MOVE, mode, granted_ft is not None), self._walking_as(actor):
            for nxt in path[1:]:
                if int(actor.turn_flags.get("movement_interrupted_sequence", 0)) > stop_sequence:
                    break
                if not self._voluntary_step_allowed(actor, previous, nxt):
                    break
                if mode == 'jump' and nxt.z > path[0].z and not flight.valid_jump(self, actor, [*traversed,nxt]):
                    self._append_event('PASSIVE_TRIGGERED', grant_source or SYSTEM_MOVE, actor_id=actor.entity_id,
                        payload={'log': f'{actor.display_name} stops here: they cannot jump that high with their current jump distance.'})
                    break
                # Earlier movement hazards/reactions can move another creature too.
                occupied_cells, end_blocked, extra_difficult, passage = geometry(self, actor)
                difficult = self._hostile_difficult_cells(actor) | extra_difficult
                if not flight.step_allowed(self, actor, previous, nxt, mode=mode):
                    self._record_movement_collision(actor, nxt)
                    break
                step_cost = flight.step_cost(self, actor, previous, nxt, mode, difficult)
                if step_cost > budget(previous, nxt):
                    self._append_event("PASSIVE_TRIGGERED", grant_source or SYSTEM_MOVE, actor_id=actor.entity_id,
                        payload={"log": f"{actor.display_name} stops here: the next step costs {step_cost} feet of movement, "
                                        f"but only {budget(previous, nxt)} feet remain."})
                    break
                from .typed_executor import condition_rules
                prone_before = any(row.get("ends_on_stand_up") for row in condition_rules(actor))
                from .movement_steps import checkpoint
                denied = checkpoint(self, actor, previous, nxt, intent, point='movement_attempt',
                    travelled_ft=(len(traversed) - 1) * self.grid.square_size_ft,
                    remaining_ft=(len(path) - len(traversed)) * self.grid.square_size_ft,
                    destination=candidate.destination, allowance_ft=budget(previous, nxt), mode=mode,
                    granted=granted_ft is not None, spend_ft=spend_step_rider)
                if denied:
                    interruptions.extend(denied)
                    # A denial can move the mover off its route (Deny Passage separation). The receipt's
                    # route must end on the square the mover actually ends on, and that last leg is forced:
                    # it is not willing movement (movement_clock.willing_route drops it).
                    if actor.position != traversed[-1]:
                        traversed.append(actor.position)
                        forced_steps += 1
                    break
                # An attempt response can displace the mover without a stop receipt.
                # Its separate movement is already recorded; include the endpoint in
                # this interrupted route without counting that leg as willing travel.
                if actor.position != previous:
                    traversed.append(actor.position)
                    forced_steps += 1
                    self._append_event("PASSIVE_TRIGGERED", grant_source or SYSTEM_MOVE, actor_id=actor.entity_id,
                        payload={"log": f"{actor.display_name}'s planned movement stops after being moved to a different space."})
                # Do not open stale leave-reach OAs.
                if (int(actor.turn_flags.get("movement_interrupted_sequence", 0)) > stop_sequence
                        or not actor.active or (self.state.terminal_result is not None and not getattr(self, "_final_rider_active", False))
                        or not can_move(self, actor) or actor.position != previous or budget(previous, nxt) <= 0
                        or (not prone_before and any(row.get("ends_on_stand_up") for row in condition_rules(actor)))):
                    break
                self._resolve_leave_reach(actor, previous, nxt, intent, ignore_oa_from=ignore_oa_from)
                # Reactions can incapacitate, displace or immobilise the mover, or
                # change terrain, occupancy and drag costs. Never charge the old step.
                if (int(actor.turn_flags.get("movement_interrupted_sequence", 0)) > stop_sequence
                        or not actor.active or (self.state.terminal_result is not None and not getattr(self, "_final_rider_active", False))
                        or not can_move(self, actor) or actor.position != previous
                        or (not prone_before and any(row.get("ends_on_stand_up") for row in condition_rules(actor)))):
                    break
                if not self._voluntary_step_allowed(actor, previous, nxt):
                    break
                occupied_cells, end_blocked, extra_difficult, passage = geometry(self, actor)
                # The step gate owns terrain legality, including material traversal.
                # Only recheck the additional endpoint occupancy restriction here.
                endpoint_legal = True
                if nxt == path[-1]:
                    if mode == 'walk' and not path[0].z:
                        endpoint_legal = not (set(self._actor_cells(actor, nxt)) & end_blocked)
                    else:
                        from .creature_passage import endpoint_volumes
                        endpoint_legal = not (set(self._actor_volume(actor, nxt)) & endpoint_volumes(self, actor))
                if (not flight.step_allowed(self, actor, previous, nxt, mode=mode)
                        or not endpoint_legal):
                    self._record_movement_collision(actor, nxt)
                    break
                difficult = self._hostile_difficult_cells(actor) | extra_difficult
                drag = self._drag_multiplier(actor)
                step_cost = flight.step_cost(self, actor, previous, nxt, mode, difficult)
                if step_cost > budget(previous, nxt):
                    break
                if mode == "climb" and not climb_checked:
                    from .roof_movement import climb_check, needs_check
                    if needs_check(self, actor, previous, nxt):
                        climb_checked = True
                        if not climb_check(self, actor, previous, nxt, intent):
                            if granted_ft is None:
                                flight.spend(actor, step_cost)
                                paid_ft += step_cost
                            spent_ft += step_cost
                            break
                if granted_ft is None:
                    paid_ft += flight.spend_mode(self, actor, step_cost, mode, previous, nxt)
                spent_ft += step_cost
                actor.position = nxt
                if mode == "climb" or self.grid.roof_surfaces or actor.climbing:
                    from .falling import supported
                    actor.climbing = mode == "climb" and not supported(self, actor)
                traversed.append(nxt)
                entered(self, actor, previous, intent)
                from .movement_steps import checkpoint
                interruption = checkpoint(self, actor, previous, nxt, intent,
                    travelled_ft=(len(traversed) - 1) * self.grid.square_size_ft,
                    remaining_ft=(len(path) - len(traversed)) * self.grid.square_size_ft,
                    destination=candidate.destination, allowance_ft=budget(previous, nxt), mode=mode,
                    granted=granted_ft is not None)
                if interruption:
                    interruptions.extend(interruption)
                previous = nxt
                dragged_steps, drag_stopped = self._drag_along(actor)
                for other_id, steps in dragged_steps.items():  # the grappled creature comes along
                    dragged.setdefault(other_id, [steps[0]]).extend(steps[1:])
                self._resolve_qi_hazard(actor)
                self._resolve_zone_entry_triggers(actor)
                self._remove_zone_leave_conditions(actor)
                if (int(actor.turn_flags.get("movement_interrupted_sequence", 0)) > stop_sequence
                        or interruption or drag_stopped or not actor.active or actor.position != nxt or (self.state.terminal_result is not None and not getattr(self, "_final_rider_active", False))
                        or not can_move(self, actor)
                        or (not prone_before and any(row.get("ends_on_stand_up") for row in condition_rules(actor)))):
                    break
        willing_ft = (len(traversed) - 1 - forced_steps) * self.grid.square_size_ft
        finish(self, actor, traversed, intent, mode=mode)
        from .movement_sequences import receipt
        self._append_event("MOVEMENT_COMMITTED", grant_source or SYSTEM_MOVE, actor_id=actor.entity_id, payload={
            "destination": actor.position.model_dump(mode="json"),
            "path": [p.model_dump(mode="json") for p in traversed],
            "cost_ft": paid_ft if granted_ft is None else 0,
            **({"movement_credit_spent_ft": spent_ft - paid_ft} if granted_ft is None and spent_ft != paid_ft else {}),
            **({"granted_cost_ft": spent_ft} if granted_ft is not None else {}),
            # Native walking and a separately granted move are chosen by the
            # mover. Receipts always state that consent so passive listeners
            # never have to infer willingness from a missing field.
            "forced": False,
            # A move that exempts every creature from Opportunity Attacks provoked nothing (a printed
            # "without provoking" move such as Empty Cup's); the receipt says so for passive listeners.
            **({"without_provoking": True} if set(self.state.actors) <= set(ignore_oa_from) else {}),
            **({"forced_steps": forced_steps, "separation": True} if forced_steps else {}),
            **({'movement_selections': receipt(self, actor)} if receipt(self, actor) else {}),
            **({"reaction": True} if grant_source is not None and granted_ft is not None else {}),
            "planned_cost_ft": candidate.movement_cost_ft,
            **({'jump_taken': int(any(p.z > path[0].z for p in traversed)
                                    or (candidate.destination.z == path[0].z and len(traversed) > 1))}
               if mode == 'jump' else {}),
            "interrupted": tuple(traversed) != tuple(path),
            **({"interruptions": interruptions} if interruptions else {}),
            **({"movement_mode": mode, "altitude_ft": actor.position.z * 5} if mode != "walk" else {}),
        })
        flight.commit(self, actor, mode, jump_receipts, traversed)
        if mode == "jump" and actor.position.z > path[0].z:
            self._append_event("PASSIVE_TRIGGERED", grant_source or SYSTEM_MOVE, actor_id=actor.entity_id,
                payload={"log": f"{actor.display_name} jumps {5 * (actor.position.z - path[0].z)} ft. up."})
        if mode == "fly" and actor.position.z != path[0].z:
            direction = "up" if actor.position.z > path[0].z else "down"
            self._append_event("PASSIVE_TRIGGERED", grant_source or SYSTEM_MOVE, actor_id=actor.entity_id,
                payload={"log": f"{actor.display_name} flies {direction} to {actor.position.z * 5} ft."})
        from .falling import settle, drop
        if mode == "climb" and len(traversed) > 1:
            self._append_event("PASSIVE_TRIGGERED", grant_source or SYSTEM_MOVE, actor_id=actor.entity_id,
                payload={"log": f"{actor.display_name} climbs to {actor.position.z * 5} ft."})
        if mode == "jump_down":
            drop(self, actor, intent)
        else:
            settle(self, grant_source or SYSTEM_MOVE, intent)
        for other_id, steps in dragged.items():
            self._append_event("MOVEMENT_COMMITTED", SYSTEM_MOVE, actor_id=other_id, payload={
                "destination": self.state.actors[other_id].position.model_dump(mode="json"),
                "path": [p.model_dump(mode="json") for p in steps], "cost_ft": 0, "forced": True, "dragged_by": actor.entity_id})
        if getattr(self, "typed_actor_ids", None) and actor.active and self.state.terminal_result is None and willing_ft > 0:
            from . import typed_reactions  # "when a creature within your Speed moves willingly" (owner 2026-09-26)
            typed_reactions.on_creature_event(self, actor, "moved", moved_ft=willing_ft)
            typed_reactions.on_moved_geometry(self, actor, traversed[0], traversed[-1], zones_handled=True)

    @contextmanager
    def _walking_as(self, actor: ActorState):
        """Names the mover of the walk in progress. Restored on every exit, so an error mid-walk cannot leave it set."""
        outer = getattr(self, "_walking_mover_id", None)
        self._walking_mover_id = actor.entity_id
        try:
            yield
        finally:
            self._walking_mover_id = outer

    @contextmanager
    def _movement_scope(self, actor: ActorState, source_id: str, mode: str, granted: bool):
        """Transient, never saved: unwinds on pauses and errors with the move itself."""
        scopes = self.__dict__.setdefault("_movement_scopes", [])
        scopes.append({"actor_id": actor.entity_id, "source_id": source_id, "mode": mode, "granted": granted})
        try:
            yield
        finally:
            scopes.pop()

    def movement_scope(self, actor_id: str) -> dict[str, Any] | None:
        """Public seam: the innermost native move this actor is making right now, or None.

        Covers _resolve_movement's steps, including movement_attempt/step
        checkpoints and the opportunity attacks those steps provoke. Returns a
        copy {actor_id, source_id, mode, granted}; None before validation and
        after MOVEMENT_COMMITTED. Pure query: never stored in saved state.
        """
        for scope in reversed(self.__dict__.get("_movement_scopes") or ()):
            if scope["actor_id"] == actor_id:
                return dict(scope)
        return None

    def _resolve_leave_reach(self, mover: ActorState, previous: Position, nxt: Position, intent: ActionIntent, *,
                             ignore_oa_from: tuple[str, ...] = ()) -> None:
        from . import typed_reactions
        from .paid_relocation import activation as relocation_activation
        if mover.turn_flags.get("disengaged"):
            return
        # A separately exempt step cannot consume protection saved for a later
        # ordinary step. Partial exemptions still leave other enemies eligible.
        if ignore_oa_from and all(a.entity_id in ignore_oa_from
                for a in self.state.actors.values() if a.active and relation(self, a, mover) == ENEMY):
            return
        free = int(mover.turn_flags.get("oa_free_ft") or 0)
        if free > 0:  # movement an ability granted "without provoking" (owner 2026-09-27), spent square by square
            mover.turn_flags["oa_free_ft"] = max(0, free - self.grid.square_size_ft)
            return
        eligible = []
        projected = mover.model_copy(update={'position': previous})
        for _, hostile in self._actor_event_items():
            if hostile.entity_id in ignore_oa_from:
                continue
            if not hostile.active or relation(self, hostile, mover) != ENEMY:
                continue
            if bool(projected.turn_flags.get('disengaged')):
                continue  # protection also suppresses spent-Reaction notices
            waiver_row = typed_reactions.opportunity_reaction_row(self, hostile)
            if not hostile.reaction_available and not typed_reactions.reaction_waived(self, hostile, waiver_row):
                row = typed_reactions._opportunity_row(self, hostile) if hostile.entity_id in getattr(self, "typed_actor_ids", set()) else None
                from .attack_reach import opportunity_distance
                reach = opportunity_distance(self, hostile, row) if row else 5
                if row is not None and self._distance_actor_to_actor(mover, hostile, actor_position=previous) <= reach < self._distance_actor_to_actor(mover, hostile, actor_position=nxt):
                    # Say why no opportunity attack came.
                    self._append_event("REACTION_DECLINED", SYSTEM_OPPORTUNITY, actor_id=hostile.entity_id, target_ids=(mover.entity_id,),
                                       payload={"checkpoint": "LEAVE_REACH", "reason": "its reaction was already used this round"})
                continue
            if hostile.entity_id in getattr(self, "typed_actor_ids", set()):
                reach = self._typed_opportunity_reach(hostile)  # its best melee weapon's reach (owner 2026-09-26)
                if reach is None:
                    continue
            else:
                params = self.reaction_parameters.get("reaction:core.opportunity_attack", {}) if hostile.entity_id in self.runtime_actor_ids else BASIC_MELEE.get(hostile.entity_id, {})
                reach = params.get("reach_ft", 5)
            if (
                self._distance_actor_to_actor(
                    mover, hostile, actor_position=previous
                ) <= reach
                and self._distance_actor_to_actor(
                    mover, hostile, actor_position=nxt
                ) > reach
            ):
                eligible.append(hostile)
        admitted = set(self.opportunity_eligible(mover, previous, nxt, ignore_oa_from=ignore_oa_from, free_ft=0))
        for reactor in sorted(eligible, key=self._initiative_rank):
            if reactor.entity_id not in admitted:
                continue
            waiver_row = typed_reactions.opportunity_reaction_row(self, reactor)
            if not typed_reactions._can_react(self, reactor, waiver_row):
                continue
            if reactor.entity_id in getattr(self, "typed_actor_ids", set()):
                # A Factory fighter follows its reaction plan (combat/typed_reactions.py) rather than the fixture AI.
                if not typed_reactions.wants_opportunity_attack(self, reactor, mover):
                    continue
                with typed_reactions.reaction_dispatch(), typed_reactions.reaction_resolution(self, reactor, waiver_row["action_id"], independent=True):
                    self._append_event("REACTION_WINDOW_OPENED", SYSTEM_OPPORTUNITY, actor_id=mover.entity_id, target_ids=(reactor.entity_id,), payload={"checkpoint":"LEAVE_REACH"})
                    typed_reactions.spend_reaction(self, reactor, waiver_row)
                    typed_reactions.opportunity_attack(self, reactor, mover, intent, trigger="movement")
                    self._append_event("REACTION_RESOLVED", SYSTEM_OPPORTUNITY, actor_id=reactor.entity_id, target_ids=(mover.entity_id,))
                    if not mover.active:
                        break
                    continue
            decision = self._reaction_decision(intent, "LEAVE_REACH", reactor.entity_id, SYSTEM_OPPORTUNITY)
            self._append_event("REACTION_WINDOW_OPENED", SYSTEM_OPPORTUNITY, actor_id=mover.entity_id, target_ids=(reactor.entity_id,), payload={"checkpoint":"LEAVE_REACH"})
            if decision is None or decision.selection == "DECLINE":
                self._append_event("REACTION_DECLINED", SYSTEM_OPPORTUNITY, actor_id=reactor.entity_id, target_ids=(mover.entity_id,))
                continue
            with typed_reactions.reaction_dispatch(), typed_reactions.reaction_resolution(self, reactor, SYSTEM_OPPORTUNITY, independent=True):
                typed_reactions.spend_reaction(self, reactor, waiver_row)
                typed_reactions.opportunity_attack(self, reactor, mover, intent, trigger="movement")
                self._append_event("REACTION_RESOLVED", SYSTEM_OPPORTUNITY, actor_id=reactor.entity_id, target_ids=(mover.entity_id,))
                if not mover.active:
                    break


    def _resolve_qi_hazard(self, actor: ActorState) -> None:
        if not self._footprint_intersects(actor, self.grid.qi_hazard):
            return
        key = f"qi_hazard_round:{self.state.round_number}:turn:{self.state.current_actor_id}"
        if actor.turn_flags.get(key):
            return
        actor.turn_flags[key] = True
        roll = self.roller.d20(modifier=actor.saving_throws.get("DEX", 0), actor_id=actor.entity_id, reason="QI_HAZARD_DEX_SAVE",
                               mode=self.direct_save_mode(actor, "DEX", 12, SYSTEM_HAZARD))
        self._record_roll(roll)
        self._append_event("SAVE_ROLLED", SYSTEM_HAZARD, actor_id=actor.entity_id, payload=roll.model_dump(mode="json"))
        if roll.total < 12:
            dmg = self.roller.roll(ONE_D4, actor_id=actor.entity_id, reason="QI_HAZARD_DAMAGE")
            self._record_roll(dmg)
            self._append_event("DAMAGE_ROLLED", SYSTEM_HAZARD, actor_id=actor.entity_id, payload=dmg.model_dump(mode="json"))
            self._commit_damage(actor, dmg.total, "QI_DISRUPTION", SYSTEM_HAZARD, actor.entity_id, None, reaction_depth=0)

    # ------------------------------------------------------------------
    # Action resolution
    # ------------------------------------------------------------------
    def _resolve_action(self, actor: ActorState, action: ActionDefinition, candidate: LegalCandidate, intent: ActionIntent) -> bool | None:
        from .placement_menu import resolve
        candidate, intent = resolve(self, actor, action, candidate, intent)
        from .action_geometry import activate, valid
        origin = candidate.metadata.get('effect_origin')
        with activate(self, actor, action.source_definition_id, origin):
            if not valid(self, actor, action):
                raise self._intent_error("ORIGIN_UNAVAILABLE", "The selected origin is no longer available.", intent)
            if origin:
                self._append_event("PASSIVE_TRIGGERED", action.source_definition_id, actor_id=actor.entity_id,
                    payload={'effect_origin': origin, 'log': f"{actor.display_name} uses {action.display_name} from {origin['label']}. No extra movement is used."})
            return self._resolve_action_at_origin(actor, action, candidate, intent)

    def _resolve_action_at_origin(self, actor: ActorState, action: ActionDefinition, candidate: LegalCandidate, intent: ActionIntent) -> bool | None:
        from .shot_geometry import scope, route, valid
        bound = candidate.metadata.get('shot_geometry')
        with scope(self, actor, action, bound):
            if bound and bound.get('route'):
                target = self.state.actors[bound['target_id']]
                if not valid(self, actor, target, route(self, actor, target)):
                    raise self._intent_error('SHOT_PATH_CHANGED', 'The chosen projectile path is no longer clear.', intent)
                self._append_event('PASSIVE_TRIGGERED', action.source_definition_id, actor_id=actor.entity_id,
                    target_ids=candidate.target_ids, payload={'shot_geometry': bound, 'log': bound['route']['label']})
            return self._resolve_action_impl(actor, action, candidate, intent)

    def _resolve_action_impl(self, actor: ActorState, action: ActionDefinition, candidate: LegalCandidate, intent: ActionIntent) -> bool | None:
        from .attack_completion import deferred
        with deferred(self, enabled=action.resolution_kind not in {'ATTACK', 'MULTI_ATTACK', 'TYPED'}):
            return self._resolve_action_effect(actor, action, candidate, intent)

    def _resolve_action_effect(self, actor: ActorState, action: ActionDefinition, candidate: LegalCandidate, intent: ActionIntent) -> bool | None:
        from . import object_interaction, object_rules
        self._consume_economy(actor, action)
        self._spend_costs(actor, action.costs, action.source_definition_id)
        # Payment can deliver damage or conditions through recorded event riders.
        # Costs stay spent, but an incapacitated payer cannot complete the action.
        from .typed_executor import condition_rules
        if not actor.active or actor.life_state not in {None, 'CONSCIOUS'} or any(row.get("no_actions") for row in condition_rules(actor)):
            self._append_event("PASSIVE_TRIGGERED", action.source_definition_id, actor_id=actor.entity_id,
                               payload={"log": f"{actor.display_name} cannot finish this action after paying its cost."})
            return False
        from .technique_interception import frame
        if frame(self, actor.entity_id, action.source_definition_id).get('range_delta_ft'):
            maximum = action.range_ft if action.range_ft is not None else action.reach_ft
            distant = maximum is not None and ((candidate.destination is not None
                and self._effect_distance_to_cell(actor, candidate.destination) > maximum)
                or any(not self._target_in_range(actor, self.state.actors[tid], action)
                       for tid in candidate.target_ids if tid in self.state.actors))
            if distant:
                self._append_event('PASSIVE_TRIGGERED', action.source_definition_id, actor_id=actor.entity_id,
                    payload={'log': f'{action.display_name} cannot reach its chosen target after its range was reduced. Its activation cost is spent.'})
                return
        if candidate.target_ids and candidate.target_ids[0] in self.state.objects:
            from . import object_rules, objects

            obj = self.state.objects[candidate.target_ids[0]]
            if not obj.destroyed and any(result is True for result in (
                    object_interaction.interact(self, actor, action, obj, candidate, intent),
                    object_interaction.resolve(self, actor, action, obj, candidate, intent),
                    object_rules.expression_action(self, actor, action, obj, candidate, intent),
                    objects.object_action(self, actor, action, obj, candidate, intent))):
                return
            raise self._intent_error("OBJECT_ACTION_UNHANDLED", "No object resolver accepted this action.", intent)
        target = self.state.actors[candidate.target_ids[0]] if candidate.target_ids else None
        if target is not None and action.resolution_kind != 'TYPED':
            from .target_knowledge import location_missed
            if location_missed(self, actor, target, action.source_definition_id):
                return  # costs/economy are spent; no effects or reactions target an absent creature
        if actor.entity_id in self.runtime_actor_ids and action.resolution_kind.startswith("C3AR_"):
            from .character_runtime_adapter import CharacterCombatRuntimeEngine, RuntimeActionRequest
            runtime = CharacterCombatRuntimeEngine.__new__(CharacterCombatRuntimeEngine)
            runtime.__dict__.update(self.__dict__)
            request = RuntimeActionRequest(
                request_id=intent.intent_id,
                actor_id=actor.entity_id,
                action_id=action.source_definition_id,
                target_id=candidate.target_ids[0] if candidate.target_ids else None,
                destination=candidate.destination,
                option_ids=intent.option_ids,
                object_ids=getattr(intent, "object_ids", ()),
                condition_instance_id=getattr(intent, "condition_instance_id", None),
                penalty_id=getattr(intent, "penalty_id", None),
                source_effect_dc=getattr(intent, "source_effect_dc", None),
                reaction_decisions=intent.reaction_decisions,
            )
            runtime._dispatch_action(action, actor, target, request, intent)
            self.__dict__.update(runtime.__dict__)
            return
        if action.source_definition_id == "action:an_eui.scouring_destruction_blast" and "DEEPEN" in intent.option_ids:
            self._spend_resource(actor, "resource:an_eui.stamina", 1, action.source_definition_id)
            action = action.model_copy(update={"damage": action.damage.model_copy(update={"count": 3})})
        target = target or actor
        kind = action.resolution_kind
        if kind == "ATTACK":
            self._resolve_attack_action(actor, target, action, intent)
        elif kind == "MULTI_ATTACK":
            from .attack_notifications import can_strike
            from .attack_completion import can_continue
            for index in range(action.attack_count):
                if not can_strike(actor) or not can_continue(self, actor) or not target.active or self.state.terminal_result is not None:
                    break
                self._resolve_attack_action(actor, target, action, intent, attack_index=index + 1)
            if action.parameters.get("qualifies_paired_strike"):
                actor.turn_flags["paired_strike_enabled"] = True
        elif kind == "ATTACK_THEN_SAVE":
            self._resolve_attack_then_save(actor, target, action, intent)
        elif kind == "SAVE_DAMAGE":
            self._resolve_save_damage(actor, target, action, intent)
        elif kind == "STATE":
            self._resolve_state_action(actor, action, intent)
        elif kind == "FIRST_ARM":
            self._resolve_first_arm(actor, target, action, intent)
        elif kind == "STOMPING_STEP":
            self._resolve_stomping_step(actor, action, intent)
        elif kind == "GATHER_CHARGE":
            self._resolve_gather_charge(actor, action, intent)
        elif kind == "LIGHTNING_LASH":
            self._resolve_lightning_lash(actor, target, action, intent)
        elif kind == "COUNTERCURRENT":
            self._resolve_countercurrent(actor, action, intent)
        elif kind == "NOCTURNE_ZONE":
            self._resolve_zone_action(actor, action, candidate.destination, intent, zone_kind="NOCTURNE")
        elif kind == "BLACKWATER_ZONE":
            self._resolve_zone_action(actor, action, candidate.destination, intent, zone_kind="BLACKWATER")
        elif kind == "KEEP_MEASURE":
            self._resolve_keep_measure(actor, target, action)
        elif kind == "COMMAND_CUI":
            self._resolve_command_cui(actor, target, action, intent)
        elif kind == "SEA_RISEN_BEARING":
            self._resolve_sea_risen_bearing(actor, action)
        elif kind == "WATER_LASH":
            moon_sea_available_before = actor.resources.get("resource:bai_meizhen.moon_sea_radiance", 0) >= 1
            hit, target, allowed = self._resolve_attack_action(actor, target, action, intent, with_target=True)
            if not allowed or self.state.terminal_result is not None:
                return
            if hit and target.active:
                self._apply_condition(target, "condition:bai_meizhen.soaked", action.source_definition_id, actor.entity_id, expires_on="END_OF_BAI_NEXT_TURN")
                follow_ups = ["action:bai_meizhen.water_whip"]
                if moon_sea_available_before:
                    follow_ups.append("action:bai_meizhen.moon_disc_descent")
                self._open_follow_up_window(actor, target, action.source_definition_id, intent, follow_ups)
                self._maybe_gain_moon_sea(actor, "VISIBLE_MANIFESTATION_HIT", action.source_definition_id)
        elif kind == "CUI_STRIKE":
            self._resolve_cui_strike(actor, target, action, intent)
        elif kind == "DODGE":
            self._apply_condition(actor, "condition:core.dodge", action.source_definition_id, actor.entity_id, expires_on="START_OF_SELF_NEXT_TURN")
        elif kind == "DASH":
            actor.movement_remaining_ft += self._effective_speed(actor)
            from .flight import dash
            dash(self, actor)
            actor.turn_flags["dash_used"] = True
        elif kind == "DISENGAGE":
            actor.turn_flags["disengaged"] = True
        elif kind == "TYPED":
            # Data-driven abilities (combat/typed_executor.py).
            from .typed_executor import resolve_typed
            typed_target = self.state.actors[candidate.target_ids[0]] if candidate.target_ids else None
            resolve_typed(self, actor, typed_target, action, candidate, intent)
        else:
            raise self._intent_error("GATE2_UNSUPPORTED_RESOLUTION_KIND", f"Unsupported resolution kind {kind}.", intent)

    def _resolve_attack_action(self, actor: ActorState, target: ActorState, action: ActionDefinition, intent: ActionIntent, attack_index: int = 1, *, with_target: bool = False):
        # Native MULTI_ATTACK actions re-enter this method once per strike. Recheck
        # the shared attack_allowed contract here so an effect triggered by an
        # earlier strike can stop a later one without regenerating menu candidates.
        # The with_target result includes an explicit allowed flag: refusal is
        # distinct from a miss, since callers such as FIRST_ARM have miss effects.
        from .typed_executor import Context
        typed = (action.parameters or {}).get("typed") or {}
        if getattr(action.economy, "value", action.economy) != "REACTION":
            from . import loadout, equipment_properties as ammunition
            from .attack_reach import attack_in_current_reach
            from . import carry
            effect = next((row for row in typed.get("effects") or []
                           if isinstance(row, dict) and row.get("type") == "attack"), {})
            ctx = Context(self, actor, action, intent, typed, [target], target)
            # Ammunition, free hands, current reach and a held thrown weapon; every rule answers, False refuses.
            if False in (ammunition.ammunition_strike(ctx, target, effect),
                         carry.require_attack_hands(ctx, target, effect),
                         attack_in_current_reach(ctx, target, effect),
                         loadout.held(ctx, target, effect)):
                return (False, target, False) if with_target else False
        spec = {
            "source_definition_id": action.source_definition_id,
            "attack_bonus": action.attack_bonus,
            "damage": action.damage,
            "damage_type": action.damage_type,
            "range_ft": action.range_ft,
            "reach_ft": action.reach_ft,
            "parameters": action.parameters,
        }
        hit = self._resolve_attack_spec(actor, target, spec, intent, source_definition_id=action.source_definition_id, attack_index=attack_index)
        return (hit, self.state.actors[spec["resolved_target_id"]], True) if with_target else hit

    def _resolve_attack_spec(
        self, actor: ActorState, target: ActorState, spec: dict[str, Any], intent: ActionIntent,
        *, reaction_depth: int = 0, source_definition_id: str, attack_index: int = 1, notify: bool = True,
    ) -> bool:
        from .action_geometry import attack
        from .shot_geometry import attack_scope
        spec['attack_roll_occurred'] = False
        spec.pop('concealment_missed', None)
        with attack(self, actor, source_definition_id), attack_scope(self, actor, source_definition_id):
            from .technique_interception import frame, activation
            if not frame(self, actor.entity_id, source_definition_id):
                original = self.action_catalog.get(source_definition_id)
                action = (original.model_copy(update={'costs': (), 'economy': EconomyKind.NONE,
                          'range_ft': spec.get('range_ft'), 'reach_ft': spec.get('reach_ft')}) if original else
                          ActionDefinition(source_definition_id=source_definition_id, display_name='Reaction attack',
                            owner_id=actor.entity_id, economy=EconomyKind.NONE, resolution_kind='ATTACK',
                            target_kind='HOSTILE_ENTITY', range_ft=spec.get('range_ft'), reach_ft=spec.get('reach_ft')))
                candidate = self._candidate(CandidateKind.REACTION, actor, source_definition_id, action.display_name,
                                            target_ids=(target.entity_id,))
                with activation(self, actor, action, candidate, intent, response=reaction_depth > 0) as (declared, chosen, canceled):
                    if canceled:
                        return False
                    adjusted = dict(spec)
                    adjusted['range_ft'], adjusted['reach_ft'] = declared.range_ft, declared.reach_ft
                    redirected = self.state.actors[chosen.target_ids[0]]
                    if redirected is not target:
                        adjusted.pop('target_check', None)
                    hit = self._resolve_attack_spec(actor, redirected, adjusted, intent,
                        reaction_depth=reaction_depth, source_definition_id=source_definition_id,
                        attack_index=attack_index, notify=notify)
                    spec.update(adjusted)
                    return hit
            from .target_knowledge import location_missed
            if location_missed(self, actor, target, source_definition_id, attack_index):
                return False
            from .pending_damage import resources
            before_hit_resources = resources(self)
            hit, resolved = self._resolve_attack_packet(actor, target, spec, intent, reaction_depth=reaction_depth,
                source_definition_id=source_definition_id, attack_index=attack_index,
                consume_target_modes=notify)
            if notify and (spec['attack_roll_occurred'] or spec.get('concealment_missed')):
                from .attack_notifications import notify as notify_result
                notify_result(self, actor, resolved, spec, intent, source_definition_id, hit, attack_index)
                from .attack_completion import notify as complete_attack
                complete_attack(self, actor, resolved, spec, intent, source_definition_id, hit, attack_index)
            return hit

    def _resolve_attack_packet(
        self,
        actor: ActorState,
        target: ActorState,
        spec: dict[str, Any],
        intent: ActionIntent,
        *,
        reaction_depth: int = 0,
        source_definition_id: str,
        attack_index: int = 1,
        consume_target_modes: bool = True,
    ) -> tuple[bool, ActorState]:
        # A strike owns its receipt; an unrolled later strike cannot borrow one.
        spec.pop('attack_roll_id', None)
        spec.pop('resolved_attack_context', None)
        for key in ('attack_redirected_from', 'resolved_target_hp_before', 'resolved_target_was_active'):
            spec.pop(key, None)
        with self.d20_scope({"kind": "attack", "actor_id": actor.entity_id, "target_id": target.entity_id,
                             "spec": spec, "source_id": source_definition_id, "source_actor_id": actor.entity_id,
                             "attack_index": attack_index}):
            from .attack_reach import spec_maximum
            declared_reach = spec_maximum(self, actor, source_definition_id, spec)
            extended_reach = declared_reach > int(spec.get('range_ft') or spec.get('reach_ft') or 5)
            if not spec.get("declaration_done"):
                from .attack_declaration import declare
                original = target
                target, cover = declare(self, actor, target, source_definition_id, intent, attack_index,
                                        range_ft=declared_reach,
                                        context=spec.get("checkpoint_context"))
                spec["declaration_cover"] = cover
                if target is not original:
                    spec.pop("target_check", None)
            spec["resolved_target_id"] = target.entity_id
            from .targeting import attack_line_of_effect
            from .action_geometry import valid_for_source
            check = spec.get("target_check") or (lambda: valid_for_source(self, actor, source_definition_id)
                                                 and self._effect_distance(actor, target) <=
                                                 spec_maximum(self, actor, source_definition_id, spec)
                                                 and attack_line_of_effect(self, actor, target, source_definition_id))
            checkpoint_results = self._attack_checkpoint(actor, target, source_definition_id, intent,
                                                         attack_index, {**(spec.get("checkpoint_context") or {}),
                                                                        "ranged": spec.get("range_ft") is not None})
            from .target_knowledge import location_missed
            if location_missed(self, actor, target, source_definition_id, attack_index):
                return False, target
            if not valid_for_source(self, actor, source_definition_id):
                self._append_event("GM_RIDER", source_definition_id, actor_id=actor.entity_id, target_ids=(target.entity_id,),
                                   payload={"rider": "The chosen origin moved or is no longer available; the attack misses."})
                return False, target
            from .technique_interception import frame
            range_changed = frame(self, actor.entity_id, source_definition_id).get('range_delta_ft')
            from .shot_geometry import valid_for_attack
            if not valid_for_attack(self, actor, target):
                self._append_event("PASSIVE_TRIGGERED", source_definition_id, actor_id=actor.entity_id,
                                   target_ids=(target.entity_id,),
                                   payload={"log": "The chosen projectile path is no longer clear or no longer reaches the defender; the attack misses."})
                return False, target
            if (checkpoint_results or range_changed or extended_reach or spec.get('target_check')) and not check():
                self._append_event("GM_RIDER", source_definition_id, actor_id=actor.entity_id, target_ids=(target.entity_id,),
                                   payload={"rider": "The defender moved out of the attack's reach or sight; the attack misses."})
                return False, target
            mirror_trace_available_before = actor.entity_id == LING and actor.resources.get("resource:ling_qi.mirror_trace", 0) >= 1
            from .targeting import attack_missed
            if attack_missed(self, actor, target, source_definition_id, attack_index, spec=spec):
                return False, target
            moon_sea_available_before = actor.entity_id == BAI and actor.resources.get("resource:bai_meizhen.moon_sea_radiance", 0) >= 1
            ancestral_available_before = actor.entity_id == BAI and actor.resources.get("resource:bai_meizhen.ancestral_resonance", 0) >= 1 and not actor.turn_flags.get("bloodline_strike_used_this_turn")
            from . import attack_modes
            attack_kind = str(spec.get("attack_profile") or (spec.get("parameters") or {}).get("attack_kind") or "")
            typed_attack = spec.get("typed") or {}
            from .attack_delivery import is_ranged
            ranged_attack = is_ranged(attack_kind, spec.get("range_ft"), typed_attack.get("weapon"))
            removed_modes = attack_modes.removed(self, actor, target, ranged_attack, attack_modes.roll_attack(self, actor, target))
            chosen_modes = attack_modes.chosen(self, source_definition_id, spec)
            mode_sources = set()
            mode = self._attack_mode(actor, target, removed=removed_modes,
                                    ranged=ranged_attack,
                                    provenance=attack_modes.provenance_for(self, actor, target, source_definition_id),
                                    contributions=mode_sources, chosen_modes=chosen_modes)
            from .roll_reasons import remember, later_source
            remember(self, getattr(mode, 'mode_sources', ()))
            later_receipts = []
            if checkpoint_results:
                # A declaration may substitute a flat penalty when the attack
                # already has Disadvantage. Resolve against the pre-checkpoint
                # mode once; several subscribers cannot change each other's test.
                from .attack_modes import disadvantage_alternatives
                checkpoint_results, penalty = disadvantage_alternatives(checkpoint_results, mode)
                spec["attack_bonus"] = int(spec.get("attack_bonus") or 0) + penalty
                filtered_checkpoints = attack_modes.checkpoint_results(checkpoint_results, removed_modes)
                from .choice_checkpoints import roll_modes
                mode = roll_modes(mode, filtered_checkpoints)
                # Carry each later contributor's display attribution through the
                # composition (review 2026-10-16 finding 2), so a checkpoint
                # answer cancelling an earlier effect explains the cancellation.
                later_receipts.extend(later_source(self, row) for row in filtered_checkpoints)
            from .native_reactions import roll_mode
            mode = roll_mode(self, actor.entity_id, source_definition_id, mode,
                             contributions=mode_sources,
                             checkpoints=attack_modes.checkpoint_results(checkpoint_results, removed_modes),
                             reasons=later_receipts)
            remember(self, [row for row in later_receipts if row])
            from .paid_relocation import activation as relocation_activation, capture, causal_scope
            spirit_intercession_owner = None
            if target.entity_id == CUI and self._eligible_spirit_intercession(target):
                dec = self._reaction_decision(intent, "ALLY_OR_COMPANION_ATTACKED", BAI, "reaction:bai_meizhen.spirit_intercession")
                self._append_event("REACTION_WINDOW_OPENED", "reaction:bai_meizhen.spirit_intercession", actor_id=actor.entity_id, target_ids=(target.entity_id,), payload={"checkpoint":"ALLY_OR_COMPANION_ATTACKED"})
                if dec and dec.selection == "USE":
                    with relocation_activation(self, self.state.actors[BAI], "reaction:bai_meizhen.spirit_intercession", independent=True):
                        spirit_intercession_owner = capture(self)
                        mode = "DISADVANTAGE"
                        self.state.actors[BAI].reaction_available = False
                        self._append_event("REACTION_RESOLVED", "reaction:bai_meizhen.spirit_intercession", actor_id=BAI, target_ids=(target.entity_id,), payload={"attack_mode":"DISADVANTAGE"})
                        self._maybe_gain_moon_sea(self.state.actors[BAI], "PROTECTION_EVENT", "reaction:bai_meizhen.spirit_intercession")
                else:
                    self._append_event("REACTION_DECLINED", "reaction:bai_meizhen.spirit_intercession", actor_id=BAI, target_ids=(target.entity_id,))
            attack_bonus = int(spec.get("attack_bonus") or 0)
            from . import critical_attacks
            from .history_text import history_name
            named_action = self.action_catalog.get(source_definition_id)
            spec['attack_name'] = history_name(source_definition_id,
                {source_definition_id: named_action.display_name} if named_action else {})
            spec["attack_roll_mode"] = mode
            critical_threshold = critical_attacks.lowest(self, actor, target, spec)
            if critical_threshold != 20:
                spec["critical_threshold"] = critical_threshold
            else:
                spec.pop('critical_threshold', None)
            attack_roll = self.roller.d20(modifier=attack_bonus, actor_id=actor.entity_id, reason=f"ATTACK:{source_definition_id}:{attack_index}", mode=mode)
            self._record_roll(attack_roll)
            attack_modes.spend_incoming_advantage(self, actor, target)
            attack_modes.spend_shared_next_attack(self, actor, target)
            spec['attack_roll_occurred'] = True
            spec['attack_roll_id'] = attack_roll.roll_id
            spec['attack_natural_result'] = attack_roll.natural_result
            attack_penalty = self._consume_attack_modifiers(actor, target)
            # Native rolls spend target-specific next-roll benefits before any
            # damage or nested hit aftermath can grant/use a fresh one. Typed
            # callers retain their later, Context-aware consumption phase.
            if consume_target_modes:
                from .attack_modes import consume_targeted_next_attack
                consume_targeted_next_attack(self, actor, target)
            total = attack_roll.total + attack_penalty
            cover, effective_ac = self._attack_defense(actor, target, spec, source_definition_id)
            natural = attack_roll.natural_result or 0
            automatic_hit = natural >= critical_threshold
            provisional_hit = critical_attacks.hits(natural, total, effective_ac, critical_threshold)
            self._append_event("ATTACK_ROLLED", source_definition_id, actor_id=actor.entity_id, target_ids=(target.entity_id,), payload={
                **attack_roll.model_dump(mode="json"),
                "modified_total": total,
                "target_ac": effective_ac,
                "cover_bonus": cover,
                "provisional_hit": provisional_hit,
                **({"chosen_attack_modes": sorted(chosen_modes)} if chosen_modes else {}),
                **({"attack_mode_removed": sorted(removed_modes)} if removed_modes else {}),
                **({"critical_threshold": critical_threshold} if critical_threshold != 20 else {}),
            })
            from .attack_outcomes import forced_miss
            forced = forced_miss(self, actor, target, source_definition_id, attack_index, attack_roll, checkpoint_results)
            # The attack was rolled, so its printed after-roll responses (Active Defense) still
            # apply even when a before_attack reply forces the final miss; the forced outcome below is kept.
            from .typed_reactions import on_attack_rolled
            rolled_ac = on_attack_rolled(self, actor, target, spec, intent)
            if rolled_ac:
                effective_ac += rolled_ac
                provisional_hit = critical_attacks.hits(natural, total, effective_ac, critical_threshold)
                from .attack_outcomes import record_attack_outcome
                record_attack_outcome(self, actor, effective_ac, source_definition_id)
                self._append_event('REACTION_RESOLVED', source_definition_id, actor_id=target.entity_id,
                    target_ids=(target.entity_id,), payload={'checkpoint':'AFTER_ATTACK_ROLL_DEFENSES',
                    'ac_bonus':rolled_ac,'new_ac':effective_ac,'hit_after_recheck':provisional_hit})
            if forced:
                provisional_hit = False
            correction_attempted = False
            correction_damage = 0
            miss_outcome_attempted = False
            def correct_at_ac(pending_total, defense_ac):
                nonlocal total, correction_damage, correction_attempted
                if forced or natural == 1 or correction_attempted:
                    return pending_total
                correction_attempted = True
                correction_damage = 0
                return pending_total
            def replace_at_ac(pending_total, defense_ac):
                nonlocal miss_outcome_attempted
                if forced or miss_outcome_attempted:
                    return False
                miss_outcome_attempted = True
                return False
            if not provisional_hit and not forced and natural != 1:
                total = correct_at_ac(total, effective_ac)
                provisional_hit = critical_attacks.hits(natural, total, effective_ac, critical_threshold)
            if not provisional_hit and not forced:
                provisional_hit = replace_at_ac(total, effective_ac)
            if provisional_hit and target.entity_id in self.typed_actor_ids:
                from .typed_reactions import on_attack_hit
                effective_ac, provisional_hit = on_attack_hit(self, actor, target, spec, total, natural, effective_ac,
                                                               correct_ac_miss=correct_at_ac,
                                                               replace_ac_miss=replace_at_ac)
            if provisional_hit and target.entity_id == LING and spec.get("range_ft") is not None:
                dec = self._reaction_decision(intent, "ATTACK_HIT_BEFORE_DAMAGE", LING, "reaction:ling_qi.qi_armor")
                self._append_event("REACTION_WINDOW_OPENED", "reaction:ling_qi.qi_armor", actor_id=actor.entity_id, target_ids=(target.entity_id,), payload={"checkpoint":"ATTACK_HIT_BEFORE_DAMAGE"})
                if dec and dec.selection == "USE" and self._reaction_usable(LING, "reaction:ling_qi.qi_armor"):
                    with relocation_activation(self, self.state.actors[LING], "reaction:ling_qi.qi_armor", independent=True):
                        armor = self.reaction_parameters["reaction:ling_qi.qi_armor"]
                        self._spend_resource(self.state.actors[LING], armor["resource"], armor["cost"], "reaction:ling_qi.qi_armor")
                        self.state.actors[LING].reaction_available = False
                        effective_ac += armor["ac_bonus"]
                        provisional_hit = automatic_hit or total >= effective_ac
                        self._append_event("REACTION_RESOLVED", "reaction:ling_qi.qi_armor", actor_id=LING, target_ids=(target.entity_id,), payload={"ac_bonus":armor["ac_bonus"],"new_ac":effective_ac,"hit_after_recheck":provisional_hit})
                        if not provisional_hit:
                            from .attack_outcomes import correct_ac_defense
                            total, provisional_hit = correct_ac_defense(total, effective_ac, natural, spec, correct_at_ac)
                            if not provisional_hit:
                                provisional_hit = replace_at_ac(total, effective_ac)
                else:
                    self._append_event("REACTION_DECLINED", "reaction:ling_qi.qi_armor", actor_id=LING, target_ids=(target.entity_id,))
            if not provisional_hit:
                if target.entity_id == LING and relation(self, actor, target) == ENEMY:
                    self._maybe_gain_mirror_trace("HOSTILE_ATTACK_MISS", source_definition_id)
                if target.entity_id in {BAI, CUI} and relation(self, actor, target) == ENEMY:
                    self._maybe_gain_moon_sea(self.state.actors[BAI], "FAILED_HOSTILE_CONTEST", source_definition_id)
                return False, target
            if target.entity_id == CUI:
                intercession = self._reaction_decision(intent, "ALLY_OR_COMPANION_ATTACKED", BAI, "reaction:bai_meizhen.spirit_intercession")
                if intercession and intercession.selection == "USE":
                    bai = self.state.actors[BAI]
                    scope = (causal_scope(self, spirit_intercession_owner) if spirit_intercession_owner is not None else
                             relocation_activation(self, bai, "reaction:bai_meizhen.spirit_intercession", independent=True))
                    with scope:
                        if "SPEND_QI" in intercession.option_ids and bai.resources.get("resource:bai_meizhen.qi", 0) >= 1:
                            self._spend_resource(bai, "resource:bai_meizhen.qi", 1, "reaction:bai_meizhen.spirit_intercession")
                        else:
                            self._gain_resource(bai, "resource:bai_meizhen.cui_bond_strain", 1, "reaction:bai_meizhen.spirit_intercession")
            critical_qualified = critical_attacks.qualifies(self, actor, target, spec, attack_roll, intent, critical_threshold)
            critical = critical_attacks.resolve(self, actor, target, spec, attack_roll, intent,
                                                source_definition_id, critical_threshold, qualified=critical_qualified)
            if critical and target.entity_id in self.typed_actor_ids:
                from .typed_reactions import offer_critical_hit
                offer_critical_hit(self, actor, target)
            from .damage_context import AttackDamage
            attack_context = AttackDamage(source_definition_id, actor.entity_id, target.entity_id,
                attack_index, attack_roll.roll_id, natural, total, critical,
                kind=str((spec.get('parameters') or {}).get('attack_kind') or 'other'),
                critical_cancelled=critical_qualified and not critical)
            spec['resolved_attack_context'] = attack_context
            spec['hit_snapshots'] = {}
# Main's typed delivery seam: confirmed hit, before any damage.
            # The caller owns the context and transactional choice transport.
            before_damage = spec.get('before_attack_damage')
            if before_damage is not None:
                before_damage(self, actor, target, spec, attack_context)
            # The branch's transient packet preparation: after hit/critical
            # choices and snapshots, immediately before this strike's actual
            # damage draw. Fixed/no-damage packets bypass roll-only providers;
            # absent callbacks preserve the native resolver's predecessor
            # behaviour. Both seams run before the same damage draw and neither
            # consumes the other's state.
            prepare_damage = spec.get("prepare_damage_roll")
            if prepare_damage is not None and spec.get("damage") is not None and spec.get("fixed_damage") is None:
                prepare_damage(self, actor, target, spec)
            damage_spec = spec.get("damage")
            if damage_spec is None:
                return True, target
            fixed = spec.get("fixed_damage")
            damage_roll = self.roller.roll(damage_spec, actor_id=actor.entity_id, reason=f"DAMAGE:{source_definition_id}:{attack_index}", critical=critical, fixed_damage=fixed)
            self._record_roll(damage_roll)
            damage_total = damage_roll.total + (0 if spec.get('normal_damage_replaced') else correction_damage)
            if not spec.get('normal_damage_replaced') and critical and actor.entity_id == AN and self._has_condition(actor, "condition:an_eui.ruin_tempered"):
                extra = self.roller.roll(damage_spec.model_copy(update={"count":2,"sides":6,"modifier":0}), actor_id=actor.entity_id, reason="RUIN_TEMPERED_CRITICAL")
                self._record_roll(extra)
                damage_total += extra.total
            from .technique_interception import damage_amount
            damage_total = damage_amount(self, actor.entity_id, source_definition_id, damage_roll.roll_id, damage_total)
            self._append_event("DAMAGE_ROLLED", source_definition_id, actor_id=actor.entity_id, target_ids=(target.entity_id,), payload={
                **damage_roll.model_dump(mode="json"), "critical":critical, "combined_total":damage_total,
            })
            weapon_charge = next((c for _, c in self._event_items(actor.conditions) if c.condition_id == "condition:lee_jia.lightning_charge.held_weapon"), None)
            if weapon_charge is not None and not spec.get('normal_damage_replaced'):
                damage_total += actor.proficiency_bonus
                self._append_event("DAMAGE_ROLLED", "resource:lee_jia.lightning_charge", actor_id=actor.entity_id, target_ids=(target.entity_id,), payload={"fixed_lightning_damage":actor.proficiency_bonus,"discharge":"HELD_WEAPON_NEXT_HIT"})
                self._remove_lightning_charge_condition(actor, weapon_charge.instance_id, "WEAPON_HIT_DISCHARGE")
            damage_type = spec.get("damage_type") or "UNTYPED"
            components=spec.get('damage_components') or ()
            if components:
                components=((damage_total,damage_type),*components)
                damage_total=sum(n for n,_ in components)
            hp_damage = self._commit_damage(target, damage_total, damage_type, source_definition_id, actor.entity_id, intent,
                reaction_depth=reaction_depth, attack_context=attack_context, components=components)
            if self.state.terminal_result is not None:
                return True, target
            if hp_damage > 0 and spec.get("parameters", {}).get("severance_generation"):
                self._maybe_gain_severance(actor)
            if target.active:
                if mirror_trace_available_before:
                    self._open_follow_up_window(actor, target, source_definition_id, intent, ["action:ling_qi.reflection_cut"])
                if actor.entity_id == BAI and source_definition_id != "action:bai_meizhen.water_lash":
                    follow_ups: list[str] = []
                    if moon_sea_available_before:
                        follow_ups.append("action:bai_meizhen.moon_disc_descent")
                    if ancestral_available_before and source_definition_id in {"action:bai_meizhen.numbing_venom_palm", "action:bai_meizhen.blackwater_serpent_court"}:
                        follow_ups.append("action:bai_meizhen.bloodline_strike")
                    self._open_follow_up_window(actor, target, source_definition_id, intent, follow_ups)
            if actor.entity_id == BAI and hp_damage > 0:
                self._maybe_gain_moon_sea(actor, "VISIBLE_MANIFESTATION_HIT", source_definition_id)
            return True, target

    def _resolve_attack_then_save(self, actor: ActorState, target: ActorState, action: ActionDefinition, intent: ActionIntent) -> None:
        from .attack_completion import deferred
        with deferred(self):
            self._resolve_attack_then_save_effect(actor, target, action, intent)

    def _resolve_attack_then_save_effect(self, actor: ActorState, target: ActorState, action: ActionDefinition, intent: ActionIntent) -> None:
        hit, target, allowed = self._resolve_attack_action(actor, target, action, intent, with_target=True)
        if not allowed or self.state.terminal_result is not None or not hit or not target.active or action.save is None:
            return
        save = self._roll_save(target, action.save.ability, action.save.dc, action.source_definition_id,
                               checkpoint_context={"actor_id": actor.entity_id},
)
        if save is None:
            return
        failed = save.total < action.save.dc
        if action.source_definition_id == "action:an_eui.scouring_destruction_blast" and failed:
            self._apply_condition(target, "condition:core.reaction_denied", action.source_definition_id, actor.entity_id, expires_on="START_OF_TARGET_NEXT_TURN")
            option = intent.option_ids[0] if intent.option_ids else "AC_MINUS_1"
            if option == "AC_MINUS_1":
                self._add_modifier(target, action.source_definition_id, "armor_class", "ADD", -1, "ALL_ATTACKS", expires_on="START_OF_TARGET_NEXT_TURN")
            elif option == "NEXT_ATTACK_ADVANTAGE":
                self._add_modifier(target, action.source_definition_id, "incoming_attack_mode", "ADVANTAGE", 1, "NEXT_ATTACK", expires_on="CONSUMED")
            elif option == "NO_HALF_COVER":
                self._apply_condition(target, NO_HALF_COVER, action.source_definition_id, actor.entity_id, expires_on="START_OF_TARGET_NEXT_TURN")
        elif action.source_definition_id == "action:bai_meizhen.numbing_venom_palm":
            if failed:
                self._apply_dose(target, action.source_definition_id, actor.entity_id)
                self._apply_condition(target, "condition:core.reaction_denied", action.source_definition_id, actor.entity_id, expires_on="START_OF_BAI_NEXT_TURN")
                self._add_modifier(target, action.source_definition_id, "speed_ft", "ADD", -10, "ALL_MOVEMENT", expires_on="START_OF_BAI_NEXT_TURN")
            else:
                self._add_modifier(target, action.source_definition_id, "speed_ft", "ADD", -5, "ALL_MOVEMENT", expires_on="START_OF_BAI_NEXT_TURN")

    def _resolve_save_damage(self, actor: ActorState, target: ActorState, action: ActionDefinition, intent: ActionIntent) -> None:
        assert action.save and action.damage
        save = self._roll_save(target, action.save.ability, action.save.dc, action.source_definition_id,
                               checkpoint_context={"actor_id": actor.entity_id},
)
        if save is None:
            return
        damage_roll = self.roller.roll(action.damage, actor_id=actor.entity_id, reason=f"DAMAGE:{action.source_definition_id}")
        self._record_roll(damage_roll)
        self._append_event("DAMAGE_ROLLED", action.source_definition_id, actor_id=actor.entity_id, target_ids=(target.entity_id,), payload=damage_roll.model_dump(mode="json"))
        failed = save.total < action.save.dc
        from .technique_interception import damage_amount
        total = damage_amount(self, actor.entity_id, action.source_definition_id, damage_roll.roll_id, damage_roll.total)
        amount = total if failed else total // 2
        self._commit_damage(target, amount, action.damage_type or "UNTYPED", action.source_definition_id, actor.entity_id, intent, reaction_depth=0)
        if self.state.terminal_result is not None:
            return
        if failed and action.parameters.get("fail_modifier") == "NEXT_ATTACK_DISADVANTAGE":
            self._add_modifier(target, action.source_definition_id, "attack_mode", "DISADVANTAGE", 1, "NEXT_ATTACK", expires_on="END_OF_TARGET_NEXT_TURN_OR_CONSUMED")
        if failed and action.parameters.get("fail_modifier") == "NEXT_ATTACK_SUBTRACT_1D4":
            self._add_modifier(target, action.source_definition_id, "attack_roll", "SUBTRACT_DIE", "1d4", "NEXT_ATTACK", expires_on="START_OF_LING_NEXT_TURN_OR_CONSUMED")

    def _resolve_state_action(self, actor: ActorState, action: ActionDefinition, intent: ActionIntent) -> None:
        if action.concentration:
            self._start_concentration(actor, action.source_definition_id)
        if action.source_definition_id == "action:an_eui.ruin_tempered_armament_quick":
            if "PAIRED_WEAPONS" in intent.option_ids:
                self._spend_resource(actor, "resource:an_eui.stamina", 1, action.source_definition_id)
            self._apply_condition(actor, "condition:an_eui.ruin_tempered", action.source_definition_id, actor.entity_id, expires_on="CONCENTRATION_END")

    def _resolve_first_arm(self, actor: ActorState, target: ActorState, action: ActionDefinition, intent: ActionIntent) -> None:
        hit, target, allowed = self._resolve_attack_action(actor, target, action, intent, with_target=True)
        if not allowed:
            return
        if not hit:
            miss_damage = self.roller.roll(action.damage.model_copy(update={"count":1,"sides":6,"modifier":0}), actor_id=actor.entity_id, reason="FIRST_ARM_MISS_SELF_DAMAGE")
            self._record_roll(miss_damage)
            self._append_event("DAMAGE_ROLLED", action.source_definition_id, actor_id=actor.entity_id, target_ids=(actor.entity_id,), payload={**miss_damage.model_dump(mode="json"),"unavoidable":True,"reason":"ON_MISS"})
            self._commit_damage(actor, miss_damage.total, "UNAVOIDABLE", action.source_definition_id, actor.entity_id, None, reaction_depth=0)
        else:
            extra = self.roller.roll(action.damage.model_copy(update={"count":3,"sides":6,"modifier":0}), actor_id=actor.entity_id, reason="FIRST_ARM_EXTRA_DAMAGE")
            self._record_roll(extra)
            self._append_event("DAMAGE_ROLLED", action.source_definition_id, actor_id=actor.entity_id, target_ids=(target.entity_id,), payload=extra.model_dump(mode="json"))
            self._commit_damage(target, extra.total, "SLASHING_DESTRUCTION", action.source_definition_id, actor.entity_id, intent, reaction_depth=0)
            if target.active:
                save = self._roll_save(target, "DEX", 14, action.source_definition_id)
                if save is not None and save.total < 14:
                    self._apply_condition(target, "condition:core.reaction_denied", action.source_definition_id, actor.entity_id, expires_on="START_OF_TARGET_NEXT_TURN")
                    option = intent.option_ids[0] if intent.option_ids else "AC_MINUS_1"
                    if option == "AC_MINUS_1":
                        self._add_modifier(target, action.source_definition_id, "armor_class", "ADD", -1, "ALL_ATTACKS", expires_on="START_OF_TARGET_NEXT_TURN")
                    elif option == "NEXT_ATTACK_ADVANTAGE":
                        self._add_modifier(target, action.source_definition_id, "incoming_attack_mode", "ADVANTAGE", 1, "NEXT_ATTACK", expires_on="CONSUMED")
                    elif option == "NO_HALF_COVER":
                        self._apply_condition(target, NO_HALF_COVER, action.source_definition_id, actor.entity_id, expires_on="START_OF_TARGET_NEXT_TURN")
        self_save = self._roll_save(actor, "CON", 14, action.source_definition_id)
        if self_save.total < 14 and actor.active:
            backlash = self.roller.roll(action.damage.model_copy(update={"count":1,"sides":6,"modifier":0}), actor_id=actor.entity_id, reason="FIRST_ARM_SELF_CON_FAILURE")
            self._record_roll(backlash)
            self._append_event("DAMAGE_ROLLED", action.source_definition_id, actor_id=actor.entity_id, target_ids=(actor.entity_id,), payload={**backlash.model_dump(mode="json"),"unavoidable":True,"reason":"SELF_CON_FAILURE"})
            self._commit_damage(actor, backlash.total, "UNAVOIDABLE", action.source_definition_id, actor.entity_id, None, reaction_depth=0)
        integrity = self.roller.d20(modifier=actor.saving_throws.get("CON",0), actor_id=actor.entity_id, reason="FIRST_ARM_WEAPON_INTEGRITY_CON")
        self._record_roll(integrity)
        self._append_event("SAVE_ROLLED", action.source_definition_id, actor_id=actor.entity_id, target_ids=("weapon:an_eui.bi_shou_primary",), payload={**integrity.model_dump(mode="json"),"dc":14,"success":integrity.total>=14,"integrity_check":True})
        if integrity.total < 14:
            self._apply_condition(actor, "condition:an_eui.bi_shou_primary_unusable", action.source_definition_id, actor.entity_id, expires_on="UNTIL_REPAIRED")
        self._remove_condition(actor, "condition:an_eui.ruin_tempered", action.source_definition_id)
        self._end_concentration(actor, "FIRST_ARM_CONSUMED")

    def _resolve_stomping_step(self, actor: ActorState, action: ActionDefinition, intent: ActionIntent) -> None:
        option = intent.option_ids[0] if intent.option_ids else "DASH"
        if option == "DASH":
            actor.movement_remaining_ft += self._effective_speed(actor)
            from .flight import dash
            dash(self, actor)
            actor.turn_flags["stomping_step_dash"] = True
        elif option == "DISENGAGE":
            actor.turn_flags["disengaged"] = True
        else:
            raise self._intent_error("GATE2_INVALID_STOMPING_OPTION", "Stomping Step requires DASH or DISENGAGE.", intent)

    def _resolve_gather_charge(self, actor: ActorState, action: ActionDefinition, intent: ActionIntent) -> None:
        if actor.resources["resource:lee_jia.lightning_charge"] >= 3:
            self._end_oldest_lightning_charge(actor)
        if intent.destination is not None:
            self._create_space_lightning_charge(actor, intent.destination, action.source_definition_id)
        elif intent.target_ids:
            target = self.state.actors[intent.target_ids[0]]
            kind = "SELF" if target.entity_id == actor.entity_id else "WILLING_CREATURE"
            self._create_actor_lightning_charge(actor, target, kind, action.source_definition_id)
        elif "HELD_WEAPON" in intent.option_ids:
            self._create_actor_lightning_charge(actor, actor, "HELD_WEAPON", action.source_definition_id)
        else:
            self._create_actor_lightning_charge(actor, actor, "SELF", action.source_definition_id)
        if actor.entity_id in intent.target_ids or "SELF" in intent.option_ids:
            self.state.pending_resolution = PendingResolution(
                transaction_id=self._transaction_id or "",
                source_definition_id=action.source_definition_id,
                intent_id=intent.intent_id,
                actor_id=actor.entity_id,
                target_ids=(actor.entity_id,),
                stage="SPARK_STEP_OPTION",
                follow_up_candidates=["talent:lee_jia.spark_step"],
                context={"maximum_movement_ft":10},
            )

    def _resolve_lightning_lash(self, actor: ActorState, target: ActorState, action: ActionDefinition, intent: ActionIntent) -> None:
        mode = intent.option_ids[0] if intent.option_ids else "CHARGE"
        hit, target, allowed = self._resolve_attack_action(actor, target, action, intent, with_target=True)
        if not allowed or not hit:
            return
        if mode == "CHARGE":
            self._gain_resource(actor, "resource:lee_jia.lightning_charge", 1, action.source_definition_id)
        elif mode == "JOLT":
            self._apply_condition(target, "condition:lee_jia.jolted", action.source_definition_id, actor.entity_id, expires_on="START_OF_LEE_NEXT_TURN")
        elif mode == "FLASH":
            self._apply_condition(target, "condition:lee_jia.flash_exposed", action.source_definition_id, actor.entity_id, expires_on="START_OF_LEE_NEXT_TURN")
        elif mode == "ARC":
            adjacent = [
                a
                for a in self.state.actors.values()
                if a.active
                and relation(self, a, target) == ALLY
                and a.entity_id != target.entity_id
                and self._distance_actor_to_actor(a, target) <= 5
            ]
            if adjacent:
                secondary = sorted(adjacent, key=lambda a: a.entity_id)[0]
                self._commit_damage(secondary, int(action.parameters["arc_damage"]), "LIGHTNING", action.source_definition_id, actor.entity_id, intent, reaction_depth=0)
        else:
            raise self._intent_error("GATE2_INVALID_LIGHTNING_LASH_MODE", "Lightning Lash mode is invalid.", intent)
        actor.movement_remaining_ft += int(action.parameters.get("spark_step_ft", 0))

    def _resolve_countercurrent(self, actor: ActorState, action: ActionDefinition, intent: ActionIntent) -> None:
        pattern = intent.option_ids[0] if intent.option_ids else None
        if not pattern:
            raise self._intent_error("GATE2_PATTERN_REQUIRED", "Countercurrent requires one visible active pattern.", intent)
        self._apply_condition(actor, "condition:lee_jia.countercurrent_read", action.source_definition_id, actor.entity_id, expires_on="END_OF_LEE_NEXT_TURN", data={"pattern":pattern})

    def _resolve_zone_action(self, actor: ActorState, action: ActionDefinition, center: Position | None, intent: ActionIntent, *, zone_kind: str) -> None:
        if center is None:
            raise self._intent_error("GATE2_ZONE_CENTER_REQUIRED", "A zone action requires a legal center cell.", intent)
        self._start_concentration(actor, action.source_definition_id)
        zone_id = f"zone:{action.source_definition_id}:{self.state.event_sequence + 1}"
        cells = self.grid.cells_in_radius(center, (action.radius_ft or 0) // self.grid.square_size_ft)
        zone = ZoneState(
            zone_id=zone_id,
            source_definition_id=action.source_definition_id,
            owner_id=actor.entity_id,
            center=center,
            radius_cells=(action.radius_ft or 0)//self.grid.square_size_ft,
            affected_cells=cells,
            concentration_link=True,
            duration_rounds=10,
            created_round=self.state.round_number,
            trigger_profile={"kind":zone_kind},
        )
        self.state.zones[zone_id] = zone
        actor.concentration = ConcentrationState(source_definition_id=action.source_definition_id, zone_id=zone_id, started_sequence=self.state.event_sequence + 1)
        self._append_event("ZONE_CREATED", action.source_definition_id, actor_id=actor.entity_id, payload={"zone":zone.model_dump(mode="json")})
        with self.victory_deferred():
            for target in sorted(self.state.actors.values(), key=lambda a:a.entity_id):
                if target.active and relation(self, target, actor) == ENEMY and self._in_zone(target, zone):
                    self._resolve_zone_effect(zone, target, checkpoint="ON_APPEAR")

    def _resolve_keep_measure(self, actor: ActorState, target: ActorState, action: ActionDefinition) -> None:
        self._apply_condition(target, "condition:ling_qi.keep_the_measure", action.source_definition_id, actor.entity_id, expires_on="START_OF_LING_AFTER_10_TURNS")
        if not self._has_condition(target, "condition:ling_qi.keep_measure_temp_hp_consumed"):
            self._grant_temp_hp(target, 7, action.source_definition_id, actor.entity_id)
            self._apply_condition(target, "condition:ling_qi.keep_measure_temp_hp_consumed", action.source_definition_id, actor.entity_id, expires_on="UNTIL_SHORT_REST")

    def _resolve_sea_risen_bearing(self, actor: ActorState, action: ActionDefinition) -> None:
        self._grant_temp_hp(actor, int(action.parameters["temp_hp"]), action.source_definition_id, actor.entity_id)
        zone_id = f"zone:{action.source_definition_id}:{self.state.event_sequence + 1}"
        cells = self.grid.cells_in_radius_of_cells(
            self._actor_cells(actor),
            int(action.parameters["radius_ft"]) // self.grid.square_size_ft,
        )
        zone = ZoneState(
            zone_id=zone_id, source_definition_id=action.source_definition_id, owner_id=actor.entity_id,
            center=actor.position, radius_cells=int(action.parameters["radius_ft"]) // self.grid.square_size_ft,
            affected_cells=cells, concentration_link=False, duration_rounds=1, created_round=self.state.round_number,
            trigger_profile={"kind":"SEA_RISEN", "speed_delta":int(action.parameters["speed_delta"]), "expires":"START_OF_BAI_NEXT_TURN"},
        )
        self.state.zones[zone_id] = zone
        self._append_event("ZONE_CREATED", action.source_definition_id, actor_id=actor.entity_id, payload={"zone":zone.model_dump(mode="json")})

    def _resolve_command_cui(self, actor: ActorState, target: ActorState, action: ActionDefinition, intent: ActionIntent) -> None:
        cui = self.state.actors[CUI]
        if not cui.active:
            raise self._intent_error("GATE2_CUI_INACTIVE", "Cui cannot be commanded while inactive.", intent)
        option = intent.option_ids[0] if intent.option_ids else ""
        if option == "STRIKE" and (
            not target.active
            or relation(self, target, cui) != ENEMY
            or target.entity_id == cui.entity_id
        ):
            raise self._intent_error(
                "GATE5_CUI_STRIKE_TARGET_NOT_HOSTILE",
                "Cui Strike requires one active hostile target and cannot target Cui or an ally.",
                intent,
            )
        self._remove_condition(cui, "condition:core.dodge", action.source_definition_id)
        self._commanded_cui_this_turn = True
        if option == "STRIKE":
            self._move_cui_toward(target, max_distance_ft=cui.speed_ft)
            if self._distance_actor_to_actor(cui, target) <= 5 and target.active:
                self._resolve_cui_strike(cui, target, ACTIONS["action:bai_cui.companion_strike"], intent)
        elif option == "DODGE":
            self._apply_condition(cui, "condition:core.dodge", action.source_definition_id, actor.entity_id, expires_on="START_OF_CUI_NEXT_ACTIVATION")
        elif option == "DASH":
            self._move_cui_toward(target, max_distance_ft=cui.speed_ft * 2)
        elif option == "HOLD":
            self._append_event("HOLD_POSITION_COMMITTED", action.source_definition_id, actor_id=CUI)
        else:
            raise self._intent_error("GATE2_INVALID_CUI_COMMAND", "Cui command option is invalid.", intent)

    def _resolve_cui_strike(self, actor: ActorState, target: ActorState, action: ActionDefinition, intent: ActionIntent) -> None:
        hit, target, allowed = self._resolve_attack_action(actor, target, action, intent, with_target=True)
        if allowed and hit and target.active:
            save = self._roll_save(target, "CON", 15, action.source_definition_id)
            if save.total < 15 and not actor.turn_flags.get("dose_applied_this_activation"):
                self._apply_dose(target, action.source_definition_id, actor.entity_id)
                actor.turn_flags["dose_applied_this_activation"] = True

    def _resolve_optional_rider(self, actor: ActorState, candidate: LegalCandidate, intent: ActionIntent) -> None:
        pending = self.state.pending_resolution
        if pending is None or candidate.source_definition_id not in pending.follow_up_candidates:
            raise self._intent_error("GATE2_OPTIONAL_RIDER_WINDOW_CLOSED", "The optional rider trigger window is closed.", intent)
        target = self.state.actors[candidate.target_ids[0]]
        source_id = candidate.source_definition_id
        if source_id == "talent:lee_jia.spark_step":
            if candidate.destination is None:
                raise self._intent_error("GATE2_SPARK_STEP_DESTINATION_REQUIRED", "Spark Step requires an offered destination.", intent)
            ignored = intent.option_ids[0] if intent.option_ids else None
            if ignored:
                actor.turn_flags["spark_step_ignore_oa_from"] = ignored
            actor.movement_remaining_ft += candidate.movement_cost_ft
            self._resolve_movement(actor, candidate, intent)
            actor.turn_flags.pop("spark_step_ignore_oa_from", None)
        elif source_id == "action:bai_meizhen.water_whip":
            self._spend_resource(actor, "resource:bai_meizhen.qi", 1, source_id)
            save = self._roll_save(target, "STR", 15, source_id)
            if save.total < 15:
                self._apply_condition(target, "condition:core.grappled", source_id, actor.entity_id, expires_on="END_OF_BAI_NEXT_TURN", data={"escape_dc":15})
                self._maybe_gain_ancestral_resonance(actor, "GRAPPLE", source_id)
        elif source_id == "action:ling_qi.reflection_cut":
            self._spend_resource(actor, "resource:ling_qi.mirror_trace", 1, source_id)
            self._remove_condition(actor, "condition:ling_qi.mirror_trace_window", source_id)
            self._commit_damage(target, 3, "PSYCHIC", source_id, actor.entity_id, intent, reaction_depth=0)
        elif source_id == "action:bai_meizhen.moon_disc_descent":
            self._spend_resource(actor, "resource:bai_meizhen.moon_sea_radiance", 1, source_id)
            self._remove_condition(actor, "condition:bai_meizhen.moon_sea_radiance_window", source_id)
            damage_type = intent.option_ids[0] if intent.option_ids else "RADIANT"
            self._commit_damage(target, 7, damage_type, source_id, actor.entity_id, intent, reaction_depth=0)
            if target.active:
                self._add_modifier(target, source_id, "speed_ft", "ADD", -10, "ALL_MOVEMENT", expires_on="START_OF_BAI_NEXT_TURN")
        elif source_id == "action:bai_meizhen.bloodline_strike":
            self._spend_resource(actor, "resource:bai_meizhen.ancestral_resonance", 1, source_id)
            roll = self.roller.roll(ACTIONS["action:ling_qi.sound_resonant_note"].damage.model_copy(update={"count":1,"sides":8,"modifier":0}), actor_id=actor.entity_id, reason="BLOODLINE_STRIKE_DAMAGE")
            self._record_roll(roll)
            self._append_event("DAMAGE_ROLLED", source_id, actor_id=actor.entity_id, target_ids=(target.entity_id,), payload=roll.model_dump(mode="json"))
            self._commit_damage(target, roll.total, "POISON", source_id, actor.entity_id, intent, reaction_depth=0)
            actor.turn_flags["bloodline_strike_used_this_turn"] = True
        else:
            raise self._intent_error("GATE2_UNKNOWN_OPTIONAL_RIDER", "Unknown optional rider.", intent)
        self._complete_follow_up(source_id)

    def _open_follow_up_window(
        self, actor: ActorState, target: ActorState, source_id: str, intent: ActionIntent | None, follow_ups: Iterable[str]
    ) -> None:
        offered = [item for item in follow_ups if item]
        if not offered or not target.active or self.state.terminal_result is not None:
            return
        pending = self.state.pending_resolution
        if pending is None:
            pending = PendingResolution(
                transaction_id=self._transaction_id or "", source_definition_id=source_id,
                intent_id=intent.intent_id if intent else self._active_intent_id, actor_id=actor.entity_id,
                target_ids=(target.entity_id,), stage="OPTIONAL_RIDER", follow_up_candidates=[],
                context={"targets_by_follow_up":{}},
            )
            self.state.pending_resolution = pending
        if pending.actor_id != actor.entity_id:
            return
        target_map = pending.context.setdefault("targets_by_follow_up", {})
        for follow_up in offered:
            if follow_up not in pending.follow_up_candidates:
                pending.follow_up_candidates.append(follow_up)
            targets = target_map.setdefault(follow_up, [])
            if target.entity_id not in targets:
                targets.append(target.entity_id)
        pending.target_ids = tuple(sorted(set(pending.target_ids + (target.entity_id,))))

    def _complete_follow_up(self, source_id: str) -> None:
        pending = self.state.pending_resolution
        if pending is None:
            return
        pending.follow_up_candidates = [item for item in pending.follow_up_candidates if item != source_id]
        pending.context.get("targets_by_follow_up", {}).pop(source_id, None)
        if not pending.follow_up_candidates:
            self.state.pending_resolution = None

    def _maybe_gain_mirror_trace(self, trigger: str, source_id: str) -> bool:
        ling = self.state.actors[LING]
        key = f"once_per_round:mirror_trace:{self.state.round_number}"
        if not ling.active or ling.resources.get("resource:ling_qi.mirror_trace", 0) >= 1 or ling.turn_flags.get(key):
            return False
        ling.turn_flags[key] = True
        self._gain_resource(ling, "resource:ling_qi.mirror_trace", 1, "passive:ling_qi.mirror_trace")
        self._apply_condition(ling, "condition:ling_qi.mirror_trace_window", "passive:ling_qi.mirror_trace", LING, expires_on="END_OF_LING_NEXT_TURN", data={"trigger":trigger,"source":source_id,"generated_transaction":self._transaction_id})
        return True

    def _maybe_gain_moon_sea(self, actor: ActorState, trigger: str, source_id: str) -> bool:
        if actor.entity_id != BAI or source_id in {"action:bai_meizhen.sea_risen_bearing", "action:bai_meizhen.moon_disc_descent", "reaction:bai_meizhen.sea_moon_interposition"}:
            return False
        key = f"once_per_round:moon_sea:{self.state.round_number}"
        if not actor.active or actor.resources.get("resource:bai_meizhen.moon_sea_radiance", 0) >= 1 or actor.turn_flags.get(key):
            return False
        actor.turn_flags[key] = True
        self._gain_resource(actor, "resource:bai_meizhen.moon_sea_radiance", 1, "resource:bai_meizhen.moon_sea_radiance")
        self._apply_condition(actor, "condition:bai_meizhen.moon_sea_radiance_window", "resource:bai_meizhen.moon_sea_radiance", BAI, expires_on="END_OF_BAI_NEXT_TURN", data={"trigger":trigger,"source":source_id,"generated_transaction":self._transaction_id})
        return True

    def _maybe_gain_ancestral_resonance(self, actor: ActorState, trigger: str, source_id: str) -> bool:
        if actor.entity_id != BAI or not actor.active or actor.turn_flags.get("ancestral_resonance_gain_this_turn"):
            return False
        actor.turn_flags["ancestral_resonance_gain_this_turn"] = True
        self._gain_resource(actor, "resource:bai_meizhen.ancestral_resonance", 1, "resource:bai_meizhen.ancestral_resonance")
        self._append_event("RESOURCE_TRIGGERED", "resource:bai_meizhen.ancestral_resonance", actor_id=BAI, payload={"trigger":trigger,"source":source_id})
        return True

    # ------------------------------------------------------------------
    # Reactions and damage
    # ------------------------------------------------------------------
    def damage_context(self):
        """Immutable attack provenance for this packet, or None for other damage."""
        return getattr(self, '_damage_packet_context', None)

    def _commit_damage(self, target, amount, damage_type, source_definition_id, source_actor_id, intent,
                       *, reaction_depth, attack_context=None, pressure_kind='damage', source_flags=(),
                       components=(), receipt=None, damage_label=None):
        """Return legacy HP damage; optionally fill a caller-owned finalized receipt.

        Portable attack/area consumers need damage dealt, including Temporary HP,
        without inferring it from mutable HP or searching nested damage events.
        Absent receipt leaves ordinary callers unchanged; this is never saved.
        """
        from .damage_context import AttackDamage
        if attack_context is not None and (not isinstance(attack_context, AttackDamage)
                or attack_context.source_id != source_definition_id
                or attack_context.attacker_id != source_actor_id or attack_context.target_id != target.entity_id):
            raise ValueError('attack damage context must identify this damage packet')
        if components:
            if (not isinstance(components,(list,tuple)) or any(not isinstance(c,(list,tuple)) or len(c)!=2
                    or type(c[0]) is not int or c[0]<0 or type(c[1]) is not str or not c[1] for c in components)
                    or sum(c[0] for c in components)!=amount):
                raise ValueError('Damage components must name each nonnegative amount and sum to the native packet')
        previous_label = getattr(self, '_damage_packet_label', None)
        self._damage_packet_label = damage_label
        previous = self.damage_context()
        self._damage_packet_context = attack_context  # nested non-attack packets explicitly clear it
        try:
            from .pending_damage import scope
            with scope(self, target, amount, damage_type, source_definition_id, source_actor_id,
                       pressure_kind=pressure_kind, source_flags=source_flags):
                return self._commit_damage_packet(target, amount, damage_type, source_definition_id, source_actor_id,
                    intent, reaction_depth=reaction_depth, components=components, receipt=receipt)
        finally:
            self._damage_packet_context = previous
            self._damage_packet_label = previous_label

    def _commit_damage_packet(
        self,
        target: ActorState,
        amount: int,
        damage_type: str,
        source_definition_id: str,
        source_actor_id: str,
        intent: ActionIntent | None,
        *,
        reaction_depth: int,
        components=(),
        receipt: dict[str, int] | None = None,
    ) -> int:
        from . import typed_reactions
        pending = max(0, amount)
        # A mixed hit's components must add up to the packet's value: an increase lands on the first
        # component, and a decrease is taken off the components in order so none goes negative.
        if components:
            delta = pending - sum(n for n, _ in components)
            if delta > 0:
                first, kind = components[0]
                components = ((first + delta, kind), *components[1:])
            elif delta < 0:
                need, parts = -delta, []
                for n, kind in components:
                    taken = min(n, need)
                    need -= taken
                    parts.append((n - taken, kind))
                components = tuple(parts)
        from .pending_damage import current
        packet = current(self)
        bypass_temp = packet is not None and 'bypass_temporary_hp' in packet.source_flags
        def temporary_buffer():
            return 0 if bypass_temp else target.temporary_hp
        typed_target = target.entity_id in getattr(self, "typed_actor_ids", set())
        additional = None if typed_target else typed_reactions.additional_defenses(self, target, damage_type, source_definition_id, source_actor_id)
        if not components and target.entity_id in getattr(self, "runtime_actor_ids", set()) and not additional:
            from .character_runtime_adapter import CharacterCombatRuntimeEngine
            runtime = CharacterCombatRuntimeEngine.__new__(CharacterCombatRuntimeEngine)
            runtime.__dict__.update(self.__dict__)
            pending = CharacterCombatRuntimeEngine._apply_damage_resistance(runtime, target, pending, damage_type, source_definition_id)
            self.__dict__.update(runtime.__dict__)
        typed_kind = str(damage_type).upper()
        if components:
            pending,defended_components=typed_reactions.defend_components(self,target,components,source_definition_id,source_actor_id,native=not typed_target)
            damage_type='MIXED'
        elif typed_target or additional:  # one defense application, including opt-in native conditions
            pending = typed_reactions.defend(self, target, pending, typed_kind, source_definition_id, source_actor_id,
                                             additional=additional, native=not typed_target)
        elif any(m.target_field == "damage_immunity" and str(m.value) == typed_kind for m in target.modifiers.values()):
            pending = 0
        elif any(m.target_field == "damage_resistance" and str(m.value) == typed_kind for m in target.modifiers.values()):
            pending //= 2
        self._append_event("REACTION_WINDOW_OPENED", source_definition_id, actor_id=source_actor_id, target_ids=(target.entity_id,), payload={"checkpoint":"DAMAGE_APPLICATION","pending_damage":pending,"reaction_depth":reaction_depth})
        if intent is not None and reaction_depth <= 2:
            if typed_target:
                pending = typed_reactions.on_damage(self, target, pending, reaction_depth, source_definition_id, source_actor_id,
                                                    defer_zero_hp=True)
            else:
                pending = self._resolve_damage_reaction(target, pending, intent, reaction_depth)
        if pending < 0:
            pending = 0
        from .damage_allocation import available_temporary_hp
        available_temp = available_temporary_hp(self, target, pending, source_actor_id,
                                                source_id=source_definition_id, damage_type=damage_type)
        bypass_temp = available_temp == 0 and target.temporary_hp > 0
        # Final reductions after defenses: native attack reduction carried by the target, and no damage to or from a
        # creature that is away from the battlefield.
        from . import typed_executor as spatial_absence
        defended = pending
        for answer in (typed_reactions.native_carry(self, target, defended, damage_type, source_definition_id,
                                                     source_actor_id, intent),
                       spatial_absence.damage(self, target, defended, damage_type, source_definition_id,
                                              source_actor_id, intent)):
            if answer is None:
                continue
            reduced = answer["amount"]
            if type(reduced) is not int or not 0 <= reduced <= defended:
                raise ValueError("final_damage requires bounded integer damage")
            pending = min(pending, reduced)
        if getattr(self, "_fall_packet", None) is not None:
            from .falling import remaining_packet
            pending = remaining_packet(self, target, pending, damage_type, source_definition_id, intent)
        # Typed substitutions see the packet after legacy rescues and reductions.
        pending = typed_reactions.on_damage_final(self, target, pending, damage_type,
            source_definition_id, source_actor_id, intent, reaction_depth=reaction_depth)
        temp_absorb = 0 if bypass_temp else min(target.temporary_hp, pending)
        target.temporary_hp -= temp_absorb
        hp_damage = pending - temp_absorb
        if receipt is not None:
            receipt.update(damage_dealt=pending, hp_damage=hp_damage, temporary_hp_absorbed=temp_absorb)
        initial_damage_excess = max(0, hp_damage - target.current_hp)
        hp_before = target.current_hp
        before_blow = {
            "standing_before": int(target.active and target.life_state in (None, "CONSCIOUS") and hp_before > 0),
            "bloodied_before": int(hp_before * 2 <= target.maximum_hp),
            "condition_ids_before": sorted(c.condition_id for c in target.conditions.values()),
        }
        # The packet's sealed source flags ride on its receipt.
        receipt_facts = receipt_flags(self, target, source_definition_id, source_actor_id) or {}
        target.current_hp = max(0, target.current_hp - hp_damage)
        from .pending_damage import current as current_pending_damage
        packet = current_pending_damage(self)
        pressure_receipt = ({'pressure_kind': packet.pressure_kind}
                            if packet is not None and packet.pressure_kind != 'damage' else {})
        from .damage_context import packet_metadata
        self._append_event("DAMAGE_COMMITTED", source_definition_id, actor_id=source_actor_id, target_ids=(target.entity_id,), payload={
            **packet_metadata(self, source_definition_id, self.damage_context(), getattr(self, "_damage_packet_label", None)),
            **pressure_receipt,
            "rolled_or_pending_damage": amount,
            **({'damage_components':[{'amount':n,'damage_type':kind} for n,kind in components],
                'defended_components':[{'amount':n,'damage_type':kind} for n,kind in defended_components]} if components else {}),
            "reduced_to": pending,
            "temporary_hp_absorbed": temp_absorb,
            "hp_damage": hp_damage,
            # Event consumers can distinguish a new drop from damage to an
            # already-down creature without reconstructing prior state.
            "hp_before": hp_before,
            **before_blow,
            "damage_type": damage_type,
            "remaining_hp": target.current_hp,
            **receipt_facts,
        })
        if pending > 0 and target.concentration is not None and target.active:
            from .attached_concentration import defer
            # An attached attack packet's save waits for the attack's combined damage (attack_damage_final).
            if not defer(self, target, pending, source_actor_id, source_definition_id):
                self._concentration_check(target, pending, source_actor_id=source_actor_id,
                                          damage_source_id=source_definition_id)
        if target.current_hp == 0 and target.active:
            self._defeat(target, source_definition_id, initial_damage_excess=initial_damage_excess)
        self._check_victory()
        return hp_damage

    def _resolve_damage_reaction(self, target: ActorState, pending: int, intent: ActionIntent, reaction_depth: int) -> int:
        if target.entity_id in getattr(self, "typed_actor_ids", set()):
            from .typed_reactions import on_damage
            return on_damage(self, target, pending, reaction_depth)
        if any("reaction:fire.fire_ward" in actor.reaction_ids for actor in self.state.actors.values()) and hasattr(self, "runtime_actor_ids"):
            from .character_runtime_adapter import CharacterCombatRuntimeEngine
            runtime = CharacterCombatRuntimeEngine.__new__(CharacterCombatRuntimeEngine)
            runtime.__dict__.update(self.__dict__)
            result = CharacterCombatRuntimeEngine._resolve_damage_reaction(runtime, target, pending, intent, reaction_depth)
            self.__dict__.update(runtime.__dict__)
            if result != pending:
                return result
        candidates: list[tuple[str, str]] = []
        if target.entity_id == AN:
            candidates += [(AN,"reaction:an_eui.sheath_bone_guard"),(AN,"reaction:core.stamina_guard")]
        if target.entity_id == LING:
            candidates += [(LING,"reaction:ling_qi.false_image_guard")]
        ling = self.state.actors.get(LING)
        if ling is not None and relation(self, target, ling) == ALLY and self._distance_actor_to_actor(ling, target) <= 30:
            candidates += [(LING,"reaction:ling_qi.rhythmic_guard")]
        bai = self.state.actors.get(BAI)
        if bai is not None and relation(self, target, bai) == ALLY and self._distance_actor_to_actor(bai, target) <= 30:
            candidates += [(BAI,"reaction:bai_meizhen.water_shield"),(BAI,"reaction:bai_meizhen.sea_moon_interposition")]
        candidates.sort(key=lambda row:(0 if row[0]==target.entity_id else 1,self._initiative_rank(self.state.actors[row[0]]),row[1]))
        for reactor_id, reaction_id in candidates:
            if not self._reaction_usable(reactor_id,reaction_id):
                continue
            decision = self._reaction_decision(intent,"DAMAGE_APPLICATION",reactor_id,reaction_id)
            if decision is None or decision.selection == "DECLINE":
                continue
            reactor = self.state.actors[reactor_id]
            from .paid_relocation import activation as relocation_activation

            from .typed_reactions import reaction_dispatch, reaction_resolution, _notify_reaction_committed
            with reaction_dispatch(), reaction_resolution(self, reactor, reaction_id, independent=True):
                reduction = 0
                if reaction_id == "reaction:core.stamina_guard":
                    maximum = min(reactor.proficiency_bonus, reactor.resources.get("resource:an_eui.stamina",0))
                    if not 1 <= decision.spend <= maximum:
                        raise self._intent_error("GATE2_INVALID_STAMINA_GUARD_SPEND", "Stamina Guard spend is outside the legal range.", intent)
                    reactor.reaction_available = False
                    self._spend_resource(reactor,"resource:an_eui.stamina",decision.spend,reaction_id)
                    _notify_reaction_committed(self, reactor, {"feature_id": reaction_id})
                    for index in range(decision.spend):
                        roll = self.roller.roll(ACTIONS["action:ling_qi.sound_resonant_note"].damage.model_copy(update={"count":1,"sides":10,"modifier":0}), actor_id=reactor_id, reason=f"STAMINA_GUARD_REDUCTION:{index+1}")
                        self._record_roll(roll)
                        reduction += roll.total
                elif reaction_id == "reaction:an_eui.sheath_bone_guard":
                    reactor.reaction_available = False
                    self._spend_resource(reactor,"resource:an_eui.severance_edge",1,reaction_id)
                    _notify_reaction_committed(self, reactor, {"feature_id": reaction_id})
                    reduction=6
                elif reaction_id == "reaction:ling_qi.false_image_guard":
                    reactor.reaction_available = False
                    self._spend_resource(reactor,"resource:ling_qi.mirror_trace",1,reaction_id)
                    _notify_reaction_committed(self, reactor, {"feature_id": reaction_id})
                    reduction=7
                elif reaction_id == "reaction:ling_qi.rhythmic_guard":
                    reactor.reaction_available = False
                    self._spend_resource(reactor,"resource:ling_qi.qi",1,reaction_id)
                    _notify_reaction_committed(self, reactor, {"feature_id": reaction_id})
                    roll=self.roller.roll(ACTIONS["action:ling_qi.sound_resonant_note"].damage.model_copy(update={"count":1,"sides":8,"modifier":4}),actor_id=reactor_id,reason="RHYTHMIC_GUARD_REDUCTION");self._record_roll(roll);reduction=roll.total
                elif reaction_id == "reaction:bai_meizhen.water_shield":
                    reactor.reaction_available = False
                    self._spend_resource(reactor,"resource:bai_meizhen.qi",1,reaction_id)
                    _notify_reaction_committed(self, reactor, {"feature_id": reaction_id})
                    roll=self.roller.roll(ACTIONS["action:ling_qi.sound_resonant_note"].damage.model_copy(update={"count":1,"sides":10,"modifier":4}),actor_id=reactor_id,reason="WATER_SHIELD_REDUCTION");self._record_roll(roll);reduction=roll.total
                    self._maybe_gain_moon_sea(reactor, "PROTECTION_EVENT", reaction_id)
                elif reaction_id == "reaction:bai_meizhen.sea_moon_interposition":
                    reactor.reaction_available = False
                    self._spend_resource(reactor,"resource:bai_meizhen.moon_sea_radiance",1,reaction_id)
                    _notify_reaction_committed(self, reactor, {"feature_id": reaction_id})
                    reduction=10 if "DIRECT_CONTEST" in decision.option_ids else 7
                reactor.reaction_available=False
                reduced=max(0,pending-reduction)
                self._append_event("REACTION_RESOLVED",reaction_id,actor_id=reactor_id,target_ids=(target.entity_id,),payload={"checkpoint":"DAMAGE_APPLICATION","spend":decision.spend,"reduction":reduction,"pending_before":pending,"pending_after":reduced,"reaction_depth":reaction_depth})
                return reduced
        self._append_event("REACTION_DECLINED",source_definition_id="system:combat.damage_reaction_window",actor_id=target.entity_id,payload={"pending_damage":pending})
        return pending

    # ------------------------------------------------------------------
    # Conditions, modifiers, concentration, zones, companion defaults
    # ------------------------------------------------------------------
    def _apply_condition(self, target: ActorState, condition_id: str, source_id: str, source_actor_id: str, *, expires_on: str | None, data: dict[str,Any] | None=None, unavoidable: bool=False) -> None:
        """Event a condition; an explicit unavoidable rule bypasses prevention only."""
        from .typed_executor import CONDITION_PREFIX, condition_immune
        if not unavoidable and condition_id.startswith(CONDITION_PREFIX) and condition_immune(self, target, condition_id[len(CONDITION_PREFIX):]):
            self._append_event('PASSIVE_TRIGGERED', source_id, actor_id=source_actor_id, target_ids=(target.entity_id,),
                               payload={'log': f'{target.display_name} is immune to {condition_id[len(CONDITION_PREFIX):].replace("_", " ").title()}.'})
            return
        condition_data = dict(data or {})
        # Reaction-denying conditions suppress an available Reaction without
        # spending it. Persist the pre-suppression state on the condition so
        # removal can restore only a Reaction that was actually still available.
        # Overlapping denials inherit this bit from the existing suppression.
        rules = {}
        if condition_id.startswith(CONDITION_PREFIX):
            from .typed_executor import rules as condition_rules
            rules = condition_rules()["conditions"].get(condition_id[len(CONDITION_PREFIX):], {})
        denies_reaction = bool((condition_data.get("rule") or {}).get("no_reactions") or rules.get("no_reactions"))
        if denies_reaction:
            inherited = any(bool((held.data or {}).get("reaction_suppression_restore"))
                            for held in target.conditions.values())
            condition_data["reaction_suppression_restore"] = bool(inherited or target.reaction_available)
        instance_id=f"condition-instance:{condition_id}:{target.entity_id}:{self.state.event_sequence+1}"
        target.conditions[instance_id]=ConditionInstance(instance_id=instance_id,condition_id=condition_id,source_definition_id=source_id,source_actor_id=source_actor_id,target_id=target.entity_id,applied_sequence=self.state.event_sequence+1,expires_on=expires_on,data=condition_data)
        self._append_event("CONDITION_APPLIED",source_id,actor_id=source_actor_id,target_ids=(target.entity_id,),payload={"condition_id":condition_id,"instance_id":instance_id,"expires_on":expires_on})

    def _update_condition_data(self, target: ActorState, condition: ConditionInstance, data: dict[str, Any], source_id: str,
                               *, expires_on: Any = ...) -> None:
        """Update one retained instance; optionally replace its expiry without renewing it.

        Omitted expiry preserves the existing deadline. Explicit None removes it.
        Persistence augments can detach a condition from Concentration while
        preserving the instance identity used by dependent grants/permissions.
        CONDITION_UPDATED carries the changed fields through Gate 3 replay;
        consumers that trigger on CONDITION_APPLIED therefore see only new conditions.
        """
        if target.conditions.get(condition.instance_id) is not condition:
            raise ValueError("condition update requires the live instance owned by its target")
        condition.data = dict(data)
        if expires_on is not ...:
            condition.expires_on = expires_on
        self._append_event("CONDITION_UPDATED", source_id, actor_id=condition.source_actor_id,
            target_ids=(target.entity_id,), payload={"condition_id":condition.condition_id,
                "instance_id":condition.instance_id, "data":dict(condition.data),
                **({"expires_on": expires_on} if expires_on is not ... else {})})

    def _remove_condition(self,target:ActorState,condition_id:str,source_id:str) -> None:
        for iid,condition in self._event_items(target.conditions):
            if condition.condition_id==condition_id:
                self._remove_condition_instance(target, iid, source_id, expected=condition)

    def _remove_condition_instance(self, target: ActorState, instance_id: str, source_id: str, **kwargs: Any) -> bool:
        """General exact-instance ending, shared by manual and deadline callers."""
        from .effect_endings import remove_instance
        return remove_instance(self, target, "condition", instance_id, source_id, **kwargs)

    def _remove_modifier_instance(self, target: ActorState, modifier_id: str, source_id: str, **kwargs: Any) -> bool:
        """General exact-instance modifier ending with the same subscribers."""
        from .effect_endings import remove_instance
        return remove_instance(self, target, "modifier", modifier_id, source_id, **kwargs)

    def short_rest(self, actor_id: str) -> None:
        """The rest boundary: end every effect on ``actor_id`` whose printed lifetime is a short rest.

        General seam for the rest-scoped expiry name ``UNTIL_SHORT_REST`` (used by more than one
        ability, e.g. Body Refining's Blooming Body Temporary HP); the name and its one rule live in
        combat/effect_endings.ends_at_short_rest, shared with a saved fight's rest boundary. A fight contains no short rest,
        so the table calls this when a scene ends; a fight that never rests keeps the effect. Every
        removal goes through the ordinary ending path, so subscribers and saved-fight replay agree.
        """
        from .effect_endings import ends_at_short_rest

        actor = self.state.actors.get(actor_id)
        if actor is None:
            return
        for instance_id, condition in self._event_items(actor.conditions):
            if ends_at_short_rest(condition.expires_on):
                self._remove_condition_instance(actor, instance_id, SYSTEM_EXPIRATION,
                                                payload={"condition_id": condition.condition_id, "checkpoint": "SHORT_REST"},
                                                expected=condition, expiring=True)
        for modifier_id, modifier in self._event_items(actor.modifiers):
            if ends_at_short_rest(modifier.expires_on):
                self._remove_modifier_instance(actor, modifier_id, SYSTEM_EXPIRATION,
                                               payload={"modifier_id": modifier_id, "checkpoint": "SHORT_REST"},
                                               expected=modifier, expiring=True)

    def _reconcile_reaction_after_condition_removal(self, target: ActorState, removed: list[ConditionInstance]) -> None:
        """Release Reaction suppression when its final typed denial ends."""
        if not any(bool((held.data or {}).get("reaction_suppression_restore")) for held in removed):
            return
        from .typed_executor import condition_rules
        if not any(rule.get("no_reactions") for rule in condition_rules(target)):
            target.reaction_available = True

    def _add_modifier(self,target:ActorState,source_id:str,target_field:str,operation:str,value:int|str,applies_to:str,*,expires_on:str|None,source_actor_id:str|None=None,application_id:str|None=None,origin_save:dict[str,int|str]|None=None,movement_mode:str|None=None) -> str:
        """Add a modifier; explicit ownership supports off-turn named effects.

        Omitted ownership retains the ordinary current-turn attribution.
        Optional origin_save retains the actual native ability/DC, never a
        guessed DC from the caster's later statistics; absent on ordinary rows.
        Optional movement_mode scopes a Speed modifier to one native mode and
        is recorded in both state and event; None preserves legacy WALK scope.
        """
        modifier_owner = source_actor_id or self.state.current_actor_id
        mid=f"modifier:{source_id}:{target.entity_id}:{self.state.event_sequence+1}"
        target.modifiers[mid]=ModifierInstance(modifier_id=mid,source_definition_id=source_id,source_actor_id=modifier_owner,target_id=target.entity_id,target_field=target_field,operation=operation,value=value,applies_to=applies_to,application_id=application_id,origin_save=origin_save,movement_mode=movement_mode,expires_on=expires_on)
        self._append_event("MODIFIER_APPLIED",source_id,actor_id=modifier_owner,target_ids=(target.entity_id,),payload={"modifier_id":mid,"target_field":target_field,"operation":operation,"value":value,"expires_on":expires_on,**({"movement_mode":movement_mode} if movement_mode is not None else {})})
        return mid

    def _heal(self, target: ActorState, amount: int, source_id: str, source_actor_id: str | None,
              *, notify_healed: bool = False) -> int:
        """Commit one HP grant after caller-owned stored reductions; never revive implicitly."""
        from .typed_executor import healing_pending
        from .support_values import healing_offer
        amount = healing_offer(self, target, source_id, source_actor_id, amount)
        amount = healing_pending(self, target, amount, self.state.actors.get(source_actor_id), source_id, "hp")
        before = target.current_hp
        target.current_hp = min(target.maximum_hp, before + amount)
        if notify_healed and target.current_hp > before:
            from .typed_reactions import on_creature_event
            on_creature_event(self, target, "healed")
        self._append_event("HEALING_APPLIED", source_id, actor_id=source_actor_id, target_ids=(target.entity_id,),
                           payload={"offered": amount, "before": before, "after": target.current_hp})
        return target.current_hp - before

    def _grant_temp_hp(self,target:ActorState,amount:int,source_id:str,source_actor_id:str,
                       *, original_amount:int|None=None, offer_cap:int|None=None,
                       expires:str|None=None) -> None:
        # ``expires`` is the source effect's persisted exact-turn deadline
        # (combat/temp_hp_terms.py ``deadline_name``), recorded on the grant receipt so a later
        # reader can tell whether the granting effect is still active. Grants without a printed end
        # pass nothing and last until depleted.
        from .typed_executor import condition_rules
        if any(rule.get('temp_hp_denied') for rule in condition_rules(target)):
            self._append_event('PASSIVE_TRIGGERED', source_id, actor_id=source_actor_id, target_ids=(target.entity_id,),
                payload={'log': f'{target.display_name} cannot gain Temporary Hit Points while this effect applies.'})
            return
        from .temp_hp_offers import offered_bonus
        if offer_cap is not None and (type(offer_cap) is not int or offer_cap < 0):
            raise ValueError('Temporary HP offer cap must be a nonnegative integer')
        amount += offered_bonus(self, target, amount, source_id, source_actor_id, consume=True,
                                original_amount=original_amount, offer_cap=offer_cap)
        if offer_cap is not None:
            amount = min(amount, offer_cap)
        from .typed_executor import healing_pending
        amount = healing_pending(self, target, amount, self.state.actors.get(source_actor_id), source_id, "temp_hp")
        before=target.temporary_hp;target.temporary_hp=max(before,amount)
        payload={"offered":amount,"before":before,"after":target.temporary_hp}
        if expires:
            payload["expires"]=str(expires)
        self._append_event("TEMP_HP_GRANTED",source_id,actor_id=source_actor_id,target_ids=(target.entity_id,),payload=payload)

    def _start_concentration(self,actor:ActorState,source_id:str) -> None:
        # Several at once by Cultivation Level (owner 2026-09-29, combat/concentration.py): one more at the limit ends the one
        # held longest; the current one is held, not ended. The same technique again takes one more slot like any other.
        from . import concentration
        if actor.concentration is not None:
            limit=concentration.limit(self,actor)
            if limit<=1:
                self._end_concentration(actor,"REPLACED")
            else:
                held=concentration.held(actor)
                while held and 1+len(held)>=limit:
                    concentration.end_held(self,actor,held[0][0],"REPLACED");held=held[1:]
                concentration.hold_current(self,actor)
        actor.concentration=ConcentrationState(source_definition_id=source_id,started_sequence=self.state.event_sequence+1)
        self._append_event("CONCENTRATION_STARTED",source_id,actor_id=actor.entity_id)

    def _end_concentration(self,actor:ActorState,reason:str) -> None:
        if actor.concentration is None:return
        conc=actor.concentration
        # Detach this exact copy before a zone or other ending subscriber can
        # re-enter Concentration cleanup. The local snapshot retains ownership.
        actor.concentration=None
        if conc.zone_id and conc.zone_id in self.state.zones:
            from .zones import remove
            remove(self, self.state.zones[conc.zone_id], reason)
        from . import concentration  # the ones it still holds (combat/concentration.py)
        concentration.end_conditions(self,actor,conc.source_definition_id,conc.started_sequence,reason)  # this copy's own, not another copy's
        concentration.end_summons(self,actor,conc.source_definition_id,reason)  # a Concentration summon (the Painted Beast) leaves with it
        self._append_event("CONCENTRATION_ENDED",conc.source_definition_id,actor_id=actor.entity_id,payload={"reason":reason,"started_sequence":conc.started_sequence})
        if reason in {"ENTITY_DEFEATED", "DYING"}:concentration.end_all_held(self,actor,reason)
        elif reason!="REPLACED":concentration.resume_latest(self,actor)

    def _concentration_check(self,actor:ActorState,hp_damage:int, *, source_actor_id=None, damage_source_id=None,
                             owed_sequence: int | None = None) -> None:
        dc=max(10,hp_damage//2)
        from . import concentration  # Advantage/Disadvantage on Concentration saves (owner 2026-09-29, Breath Seal ...)
        mode_sources = []
        # owed_sequence: the save was already due when this damage landed (combat/attached_concentration.py);
        # a one-use mode applied after that moment belongs to the following save.
        damage_packet = None
        if damage_source_id is not None:
            from types import SimpleNamespace
            damage_packet = SimpleNamespace(target_id=actor.entity_id, source_id=damage_source_id,
                                            source_actor_id=source_actor_id, transaction_id=None)
        modes, support_bonus = concentration.save_contributions(self, actor, reasons=mode_sources,
                                                                 owed_sequence=owed_sequence,
                                                                 damage_packet=damage_packet)
        roll=self._roll_save(actor,"CON",dc,SYSTEM_CONCENTRATION,
                            roll_context={"source_actor_id": source_actor_id, "damage_source_id": damage_source_id,
                                          "save_modes": sorted(modes), 'additional_bonus': support_bonus,
                                          'mode_sources': mode_sources})
        # Native Concentration consumes the same explicit result override as typed saves.
        from .paid_relocation import preserve_pending
        preserve_pending(self, "_typed_roll_outcome")
        outcome = self._typed_roll_outcome.pop(actor.entity_id, None)
        failed = outcome == "failure" if outcome in ("success", "failure") else roll.total < dc
        if failed:
            self._end_concentration(actor,"FAILED_DAMAGE_CHECK")

    def _resolve_zone_triggers(self,actor:ActorState,*,checkpoint:str) -> None:
        with self.victory_deferred():
            for zone in sorted(self.state.zones.values(),key=lambda z:z.zone_id):
                owner = self.state.actors.get(zone.owner_id)
                if zone.trigger_profile.get("kind") not in {"BLACKWATER", "SEA_RISEN"} or owner is None:
                    continue
                if zone.active and self._in_zone(actor,zone) and relation(self, owner, actor) == ENEMY:
                    if checkpoint=="AT_TURN_START" and zone.trigger_profile.get("kind")=="BLACKWATER":self._resolve_zone_effect(zone,actor,checkpoint=checkpoint)
                    elif checkpoint=="AT_TURN_START" and zone.trigger_profile.get("kind")=="SEA_RISEN":self._resolve_zone_effect(zone,actor,checkpoint=checkpoint)

    def _resolve_zone_entry_triggers(self,actor:ActorState) -> None:
        from .damage_context import AREA, delivering

        with self.victory_deferred():
            for zone in sorted(self.state.zones.values(),key=lambda z:z.zone_id):
                if not zone.active or not self._in_zone(actor, zone):
                    continue
                if zone.trigger_profile.get("kind") == "CHARGE_SPACE" and actor.entity_id != zone.owner_id:
                    source = "resource:lee_jia.lightning_charge"
                    with delivering(self, source, hazard=AREA, area=zone.zone_id):
                        self._commit_damage(actor, 3, "LIGHTNING", source, zone.owner_id, None, reaction_depth=0)
                    self._remove_lightning_charge_zone(zone, "FIRST_ENTRY_DISCHARGE")
                elif zone.trigger_profile.get("kind") in {"BLACKWATER", "SEA_RISEN"} and \
                        (owner := self.state.actors.get(zone.owner_id)) is not None and relation(self, owner, actor) == ENEMY:
                    self._resolve_zone_effect(zone,actor,checkpoint="ON_ENTER_ZONE")

    def _resolve_zone_triggers_for_owner_end(self,owner_id:str) -> None:
        with self.victory_deferred():
            for zone in sorted(self.state.zones.values(),key=lambda z:z.zone_id):
                if zone.active and zone.owner_id==owner_id and zone.trigger_profile.get("kind")=="NOCTURNE":
                    for target in sorted(self.state.actors.values(),key=lambda a:a.entity_id):
                        if target.active and relation(self, target, self.state.actors[owner_id]) == ENEMY and self._in_zone(target,zone):self._resolve_zone_effect(zone,target,checkpoint="AT_TURN_END")

    def _resolve_zone_effect(self,zone:ZoneState,target:ActorState,*,checkpoint:str) -> None:
        owner = self.state.actors[zone.owner_id]
        trace_available_before = owner.entity_id == LING and owner.resources.get("resource:ling_qi.mirror_trace", 0) >= 1
        moon_available_before = owner.entity_id == BAI and owner.resources.get("resource:bai_meizhen.moon_sea_radiance", 0) >= 1
        ancestral_available_before = owner.entity_id == BAI and owner.resources.get("resource:bai_meizhen.ancestral_resonance", 0) >= 1 and not owner.turn_flags.get("bloodline_strike_used_this_turn")
        key=f"{self.state.round_number}:{self.state.current_actor_id}"
        stable_key = int(canonical_sha256({"key": key})[:12], 16)
        if zone.per_turn_triggered.get(target.entity_id)==stable_key:return
        zone.per_turn_triggered[target.entity_id]=stable_key
        if zone.trigger_profile.get("kind")=="BLACKWATER":
            save=self._roll_save(target,"CON",15,zone.source_definition_id)
            dmg=self.roller.roll(ACTIONS[zone.source_definition_id].damage,actor_id=owner.entity_id,reason=f"ZONE_DAMAGE:{zone.zone_id}");self._record_roll(dmg)
            amount=dmg.total if save.total<15 else dmg.total//2
            from .damage_context import AREA, delivering

            # Appearing under a creature is the placing cast's own damage.
            delivery = (nullcontext() if checkpoint == "ON_APPEAR" else
                        delivering(self, zone.source_definition_id, hazard=AREA, area=zone.zone_id))
            with delivery:
                self._commit_damage(target, amount, "POISON", zone.source_definition_id, owner.entity_id,
                                    self._active_intent, reaction_depth=0)
            if save.total<15 and target.active:
                if moon_available_before:
                    self._open_follow_up_window(owner, target, zone.source_definition_id, self._active_intent, ["action:bai_meizhen.moon_disc_descent"])
                if ancestral_available_before:
                    self._open_follow_up_window(owner, target, zone.source_definition_id, self._active_intent, ["action:bai_meizhen.bloodline_strike"])
                self._apply_dose(target,zone.source_definition_id,owner.entity_id)
                self._apply_condition(target,"condition:core.reaction_denied",zone.source_definition_id,owner.entity_id,expires_on="LEAVE_ZONE_OR_START_OF_NEXT_TURN")
                self._maybe_gain_moon_sea(owner, "FAILED_HOSTILE_CONTEST", zone.source_definition_id)
        elif zone.trigger_profile.get("kind")=="NOCTURNE":
            save=self._roll_save(target,"WIS",15,zone.source_definition_id)
            if save.total<15:
                if trace_available_before:
                    self._open_follow_up_window(owner, target, zone.source_definition_id, self._active_intent, ["action:ling_qi.reflection_cut"])
                self._maybe_gain_mirror_trace("HOSTILE_FAILED_SAVE", zone.source_definition_id)
                self._apply_condition(target,"condition:ling_qi.nocturne_hindered",zone.source_definition_id,owner.entity_id,expires_on="LEAVE_ZONE_OR_CONCENTRATION_END",data={"speed_delta":-10,"reaction_denied":True})
        elif zone.trigger_profile.get("kind")=="SEA_RISEN":
            self._add_modifier(target, zone.source_definition_id, "speed_ft", "ADD", int(zone.trigger_profile.get("speed_delta", -5)), "ALL_MOVEMENT", expires_on="END_OF_CURRENT_TURN")

    def _remove_zone_leave_conditions(self, actor: ActorState) -> None:
        active_zone_sources = {zone.source_definition_id for zone in self.state.zones.values() if zone.active and self._in_zone(actor, zone)}
        for iid, condition in self._event_items(actor.conditions):
            if condition.expires_on in {"LEAVE_ZONE_OR_START_OF_NEXT_TURN", "LEAVE_ZONE_OR_CONCENTRATION_END"} and condition.source_definition_id not in active_zone_sources:
                del actor.conditions[iid]
                self._append_event("CONDITION_REMOVED", SYSTEM_EXPIRATION, actor_id=actor.entity_id, target_ids=(actor.entity_id,), payload={"instance_id":iid,"condition_id":condition.condition_id,"reason":"LEFT_ZONE"})

    def _cui_default_dodge(self) -> None:
        cui=self.state.actors[CUI]
        self._remove_condition(cui,"condition:core.dodge",SYSTEM_COMPANION_DEFAULT)
        self._apply_condition(cui,"condition:core.dodge",SYSTEM_COMPANION_DEFAULT,BAI,expires_on="START_OF_CUI_NEXT_ACTIVATION")
        self._append_event("COMPANION_DEFAULT_APPLIED",SYSTEM_COMPANION_DEFAULT,actor_id=CUI,payload={"behavior":"DODGE_AND_HOLD"})

    def _cui_guard_and_rescue_default(self) -> None:
        cui=self.state.actors[CUI]
        self._remove_condition(cui,"condition:core.dodge",SYSTEM_COMPANION_DEFAULT)
        active_allies=[a for a in self.state.actors.values() if a.active and relation(self, a, cui) == ALLY and a.primary_combatant]
        if active_allies:
            target=min(active_allies,key=lambda a:(a.current_hp/a.maximum_hp,a.entity_id))
            self._move_cui_toward(target,max_distance_ft=cui.speed_ft)
        self._apply_condition(cui,"condition:core.dodge",SYSTEM_COMPANION_DEFAULT,CUI,expires_on="START_OF_CUI_NEXT_ACTIVATION")
        self._append_event("COMPANION_DEFAULT_APPLIED",SYSTEM_COMPANION_DEFAULT,actor_id=CUI,payload={"behavior":"GUARD_AND_RESCUE"})

    def _move_cui_toward(self,target:ActorState,*,max_distance_ft:int) -> None:
        cui=self.state.actors[CUI]
        reachable=self.grid.reachable(
            cui.position,
            movement_ft=max_distance_ft,
            occupied_cells=self._occupied_cells_except(CUI),
            difficult_cells=self._hostile_difficult_cells(cui),
            footprint=self._footprint(cui),
        )
        if not reachable:return
        ranked=sorted(
            reachable.items(),
            key=lambda row:(
                self._distance_actor_to_actor(cui, target, actor_position=row[0]),
                row[1][1],
                row[0].y,
                row[0].x,
            ),
        )
        dest,(path,cost)=ranked[0];cui.position=dest
        self._append_event("MOVEMENT_COMMITTED","action:bai_meizhen.command_cui",actor_id=CUI,payload={"destination":dest.model_dump(mode="json"),"path":[p.model_dump(mode="json") for p in path],"cost_ft":cost})

    # ------------------------------------------------------------------
    # Atomic mutation helpers and invariants
    # ------------------------------------------------------------------
    def _spend_costs(self,actor:ActorState,costs:Iterable[tuple[str,int]],source_id:str) -> None:
        quoted = self.effective_costs(actor, source_id, costs)
        for rid,amount in quoted:self._spend_resource(actor,rid,amount,source_id)

    def effective_costs(self, actor, source_id, listed_costs, *, reduced_costs=None):
        """Public pure cost query for native and plug-in affordability/payment."""
        from .technique_costs import effective
        return effective(self, actor, source_id, listed_costs, reduced_costs)

    def _spend_resource(self,actor:ActorState,resource_id:str,amount:int,source_id:str) -> None:
        current=actor.resources.get(resource_id)
        if current is None or amount<0 or current<amount:raise error("GATE2_RESOURCE_UNDERFLOW",f"{actor.display_name} cannot spend {amount} {resource_id}.",phase="RESOLUTION",subsystem="RESOURCE",entity_id=actor.entity_id,source_definition=source_id,recommended_action="Choose a legal candidate with an affordable cost.",recovery=RecoveryDisposition.RETRY)
        actor.resources[resource_id]=current-amount
        retention_key = 'resource_round_retained_excess:' + resource_id
        if retention_key in actor.turn_flags:
            if actor.resources[resource_id] <= actor.resource_maximums[resource_id]:
                actor.turn_flags.pop(retention_key)
            else:
                actor.turn_flags[retention_key] = actor.resources[resource_id]
        from .paid_relocation import payment
        payment(self, actor, resource_id, amount, source_id)
        self._append_event("RESOURCE_SPENT",source_id,actor_id=actor.entity_id,payload={"resource_id":resource_id,"amount":amount,"remaining":actor.resources[resource_id]})
        if actor.resources[resource_id] == 0 and resource_id == "resource:ling_qi.mirror_trace":
            self._remove_condition(actor, "condition:ling_qi.mirror_trace_window", source_id)
        if actor.resources[resource_id] == 0 and resource_id == "resource:bai_meizhen.moon_sea_radiance":
            self._remove_condition(actor, "condition:bai_meizhen.moon_sea_radiance_window", source_id)

    def _set_resource_maximum(self, actor: ActorState, resource_id: str, maximum: int, source_id: str,
                              *, retain_excess: bool = False) -> None:
        """Event a pool capacity change; explicit sources may retain excess holdings.

        Default clamps as before. Retention does not authorize further gains
        above capacity or choose which source-qualified records to discard.
        """
        if resource_id not in actor.resources or type(maximum) is not int or maximum < 0:
            raise ValueError("invalid resource maximum")
        from .resource_labels import resource_name
        previous = actor.resource_maximums[resource_id]
        current = actor.resources[resource_id] if retain_excess else min(actor.resources[resource_id], maximum)
        if previous == maximum and actor.resources[resource_id] == current:
            return
        actor.resource_maximums[resource_id] = maximum
        actor.resources[resource_id] = current
        retention_key = 'resource_round_retained_excess:' + resource_id
        if retain_excess and current > maximum:
            actor.turn_flags[retention_key] = current
        else:
            actor.turn_flags.pop(retention_key, None)
        self._append_event("RESOURCE_MAXIMUM_CHANGED", source_id, actor_id=actor.entity_id,
                           payload={"resource_id": resource_id, "previous": previous,
                                    "maximum": maximum, "current": current,
                                    **({'retained_excess': current} if retain_excess and current > maximum else {}),
                                    "log": f"{actor.display_name}: maximum {resource_name(resource_id)} is now {maximum}; {current} points remain."})

    def _gain_resource(self,actor:ActorState,resource_id:str,amount:int,source_id:str,*,cost_source_id:str|None=None) -> None:
        current=actor.resources.get(resource_id);maximum=actor.resource_maximums.get(resource_id)
        if current is None or maximum is None or amount<0:raise ValueError("unknown resource")
        from .typed_executor import CP_POOLS, condition_rules
        blocked_cp = amount > 0 and resource_id in CP_POOLS and any(row.get("no_cp_regain") for row in condition_rules(actor))
        if blocked_cp:
            from .resource_labels import resource_name
            self._append_event("GM_RIDER", source_id, actor_id=actor.entity_id, target_ids=(actor.entity_id,),
                               payload={"automated": True, "rider": f"{actor.display_name} cannot regain {resource_name(resource_id)} right now: {amount} not regained."})
            return
        gained=min(amount,max(0,maximum-current));actor.resources[resource_id]=current+gained
        if cost_source_id is not None:
            from .paid_relocation import refund
            refund(self, actor, resource_id, gained, cost_source_id)
        self._append_event("RESOURCE_GAINED",source_id,actor_id=actor.entity_id,payload={"resource_id":resource_id,"requested":amount,"gained":gained,"current":actor.resources[resource_id],
            **({"cost_source_id": cost_source_id} if cost_source_id is not None else {})})

    def _consume_economy(self,actor:ActorState,action:ActionDefinition) -> None:
        if action.economy==EconomyKind.ACTION:
            if not actor.action_available:raise ValueError("action unavailable")
            actor.action_available=False
        elif action.economy==EconomyKind.BONUS_ACTION:
            if not actor.bonus_action_available:raise ValueError("bonus action unavailable")
            actor.bonus_action_available=False
        elif action.economy==EconomyKind.REACTION:
            if not actor.reaction_available:raise ValueError("reaction unavailable")
            actor.reaction_available=False

    def _set_life_state(self, target: ActorState, state: str | None, source_id: str, *, initial_damage_excess: int | None = None) -> None:
        """Evented lifecycle seam; no healing or refunded economy is implied."""
        if state not in {None, "DYING", "STABLE", "CONSCIOUS"}:
            raise ValueError("unknown life state")
        if not target.active or (state is not None and target.current_hp != 0) or (state is None and target.current_hp <= 0):
            raise ValueError("life state does not match active creature HP")
        fresh_conscious = state == 'CONSCIOUS' and target.life_state is None
        target.life_state = state
        if state in ("DYING", "STABLE"):
            target.action_available = target.bonus_action_available = target.reaction_available = False
            target.movement_remaining_ft = 0
            self._end_concentration(target, "DYING")
        self._append_event("LIFE_STATE_CHANGED", source_id, actor_id=target.entity_id,
                           payload={"life_state": state, **({'fresh_zero_hp': True,
                               'initial_damage_excess': initial_damage_excess} if fresh_conscious else {})})

    def _defeat(self,target:ActorState,source_id:str, *, final: bool = False, initial_damage_excess: int | None = None) -> None:
        if not final and target.current_hp == 0 and target.life_state is None:
            # The fight's 0-HP rule (combat/life_state.py) may keep the creature dying, stable or conscious.
            from .life_state import zero_hp
            answer = zero_hp(self, target, source_id, self._active_intent)
            if answer is not None:
                if answer not in {"DYING", "STABLE", "CONSCIOUS"}:
                    raise ValueError("the zero_hp rule must choose DYING, STABLE or CONSCIOUS")
                self._set_life_state(target, answer, source_id, initial_damage_excess=initial_damage_excess)
                return
        if not final and target.life_state is not None:
            return  # further 0-HP damage is evented; the life-state rule owns death/failure rules
        target.life_state = None
        target.current_hp=0;target.active=False;target.action_available=False;target.bonus_action_available=False;target.reaction_available=False;target.movement_remaining_ft=0
        self._end_concentration(target,"ENTITY_DEFEATED")
        if target.summon is not None:
            from . import summons  # a destroyed creature leaves the map
            summons.on_defeat(self,target)
        self._append_event("ENTITY_DEFEATED",SYSTEM_DEFEAT,actor_id=target.entity_id,payload={"nonlethal":True,"defeating_source":source_id})

    @contextmanager
    def victory_deferred(self):
        """Resolve an atomic action or effect before deciding the match.

        Area effects are simultaneous: a recipient defeated early (including the
        effect's own user) must not end combat before the remaining recipients
        resolve. While held, victory checks are recorded as pending; when the
        outermost hold completes normally the ordinary check runs once, so a
        batch that defeats both sides ends as DRAW_SIMULTANEOUS. An exception
        (pause or rollback) discards the pending check with the transaction.
        Transient engine attributes only; no saved state.
        """
        depth = getattr(self, "_victory_hold", 0)
        self._victory_hold = depth + 1
        completed = False
        try:
            yield
            completed = True
        finally:
            self._victory_hold = depth
            if not depth:
                pending, self._victory_pending = getattr(self, "_victory_pending", False), False
                if completed and pending:
                    self._check_victory()

    def _check_victory(self) -> None:
        if self.state.terminal_result is not None:return
        if getattr(self, "_victory_hold", 0):
            self._victory_pending = True
            return
        from .victory import decide
        decision=decide(self)
        if decision is not None:
            with self.victory_deferred():
                open_actor = self._open_turn_actor()
                if open_actor:
                    self._victory_pending = True  # Keep the decision visible to turn-close hooks.
                    self._close_turn(open_actor)
                self._victory_pending = False
            decision = decide(self)
            if decision is not None:
                self._seal_match(*decision)

    def _end_match(self,kind:TerminalKind,winning_team_id:str|None,reason:str) -> None:
        if self.state.terminal_result is not None:return
        with self.victory_deferred():
            open_actor = self._open_turn_actor()
            if open_actor:
                self._close_turn(open_actor)
            self._victory_pending = False
        self._seal_match(kind, winning_team_id, reason)

    def _seal_match(self,kind:TerminalKind,winning_team_id:str|None,reason:str) -> None:
        # Scene-bound object expressions and conditions end before MATCH_ENDED,
        # keeping that event terminal.
        from . import object_rules
        from . import source_authority
        object_rules.scene_expiry(self)
        source_authority.scene_conditions_end(self)
        # A sealed match has no open decision.
        self.state.pending_resolution = None
        terminal=TerminalResult(kind=kind,winning_team_id=winning_team_id,reason=reason,event_sequence=self.state.event_sequence+1)
        self.state.terminal_result=terminal
        self._append_event("MATCH_ENDED",SYSTEM_VICTORY,payload=terminal.model_dump(mode="json"))

    def _assert_invariants(self) -> None:
        occupied: set[tuple[int, int, int]] = set()
        occupants = []
        for actor in self.state.actors.values():
            if not 0<=actor.current_hp<=actor.maximum_hp:raise ValueError("HP invariant")
            if actor.temporary_hp<0 or actor.movement_remaining_ft<0:raise ValueError("nonnegative invariant")
            for rid,value in actor.resources.items():
                # Explicitly retained excess is bounded by the same turn-flag the
                # validator and spend path honour; it never raises live capacity.
                retained=actor.turn_flags.get('resource_round_retained_excess:'+rid,0)
                if not 0<=value<=max(actor.resource_maximums[rid],retained):raise ValueError(f"resource invariant {rid}")
            if actor.active and self._on_battlefield(actor):
                # Destroyed/inactive actors leave the map. Their retained anchor
                # is replay data, not occupied or traversable geometry.
                actor_cells = set(self._actor_volume(actor))
                if not actor_cells:
                    raise ValueError("empty footprint invariant")
                temporary_transit = False
                if not temporary_transit and not self.grid.volume_legal(actor.position, footprint=self._footprint(actor)):
                    raise ValueError("footprint position invariant")
                if occupied & actor_cells:
                    for other in occupants:
                        if not set(self._actor_volume(other)) & actor_cells:
                            continue
                        pair = self._shared_occupancy_pair(actor.entity_id, other.entity_id)
                        if pair is None or not set(self._actor_volume(pair[0])) <= set(self._actor_volume(pair[1])):
                            if not temporary_transit:
                                raise ValueError("occupied footprint invariant")
                occupied.update(actor_cells)
                occupants.append(actor)
            if not actor.active and (actor.action_available or actor.bonus_action_available):raise ValueError("inactive economy invariant")
        if [e.sequence for e in self.events]!=list(range(1,len(self.events)+1)):raise ValueError("event sequence invariant")
        if self.state.pending_resolution and self.state.pending_resolution.reaction_depth>2:raise ValueError("reaction depth invariant")

    # ------------------------------------------------------------------
    # Utility calculations
    # ------------------------------------------------------------------
    @contextmanager
    def d20_scope(self, context):
        """Ephemeral native roll metadata; immutable stack ownership survives previews.

        A nested check scope for the same actor and reason keeps the caller's own
        metadata (check kind, purpose, hazards) that it does not restate, so a
        provider reading the current d20 context during the draw still sees it; an
        unrelated nested roll, of another kind, actor or reason, still starts from
        its own fields alone.
        """
        frame = dict(context)
        if frame.get("kind") not in {"save", "attack", "check"}:
            raise ValueError("d20_scope requires a save, attack or check kind")
        previous = getattr(self, "_d20_scopes", ())
        outer = previous[-1] if previous else None
        if (outer is not None and frame.get("kind") == "check" and outer.get("kind") == "check"
                and frame.get("actor_id") == outer.get("actor_id")
                and frame.get("reason") == outer.get("reason")):
            frame = {**outer, **frame}
            # Own receipt list: receipts of this nested check must not leak into the outer roll (review F16R2 #1).
            frame["mode_sources"] = list(outer.get("mode_sources", ()))
        self._d20_scopes = previous + (frame,)
        try:
            yield
        finally:
            self._d20_scopes = previous
            # Release the roll's transient save adjustments and native attack declaration, even on a pause.
            from .attack_provenance import end_native_declaration
            from .d20_rewrite import clear_save_scratch
            clear_save_scratch(self, frame)
            end_native_declaration(self, frame)

    def d20_context(self, roll=None):
        """Read-only context for the current d20; unknown metadata stays None."""
        frames = getattr(self, "_d20_scopes", ())
        frame = frames[-1] if frames else None
        if roll is not None and frame is not None:
            expected = frame.get("reason")
            if expected is None:
                suffix = frame.get("ability") if frame["kind"] == "save" else frame.get("attack_index", 1)
                expected = (f"{frame['kind'].upper()}:{frame.get('source_id')}:{suffix}"
                            if frame["kind"] != "check" else f"CHECK:{frame.get('source_id')}")
            if frame.get("actor_id") != roll.actor_id or expected != roll.reason:
                frame = None
        if frame is None:
            if roll is None or roll.natural_result is None:
                return None
            reason = str(roll.reason or "")
            if reason.startswith("SAVE:"):
                source, _, ability = reason[5:].rpartition(":")
                frame = {"kind": "save", "actor_id": roll.actor_id, "target_id": roll.actor_id,
                         "source_id": source, "ability": ability}
            elif reason.startswith("ATTACK:"):
                source, _, _index = reason[7:].rpartition(":")
                frame = {"kind": "attack", "actor_id": roll.actor_id, "source_id": source}
            elif reason.startswith("CHECK:"):
                frame = {"kind": "check", "actor_id": roll.actor_id, "source_id": reason[6:]}
            else:
                return None
        # damage_source_id is the exact damage/effect that required this save
        # (combat/gate2_engine.py _concentration_check), distinct from the
        # enclosing active action when a reaction interrupted it.
        keys = ("kind", "actor_id", "target_id", "ability", "skill", "dc", "ac", "source_id",
                "source_actor_id", "damage_source_id", "attack_index", "triggering_action_id",
                "triggering_actor_id", "include_stored_save_bonuses", "save_damage_at_stake")
        result = {key: frame.get(key) for key in keys}
        if frame.get("check_kind") is not None:
            result["check_kind"] = frame["check_kind"]
        if "hazards" in frame:
            result["hazards"] = list(frame.get("hazards") or ())
        if frame.get('used_tool') is not None:
            result['used_tool'] = dict(frame['used_tool'])
        active = getattr(self, "_active_intent", None)
        result["triggering_action_id"] = result["triggering_action_id"] or getattr(self, "_active_action_source_id", None)
        result["triggering_actor_id"] = result["triggering_actor_id"] or (active.actor_id if active else None)
        result["named"] = list(frame.get("named") or ())
        result["save_modes"] = list(frame.get("save_modes") or ())
        result['mode_sources'] = [dict(row) for row in frame.get('mode_sources', ())]
        from copy import deepcopy
        result.update({key: deepcopy(frame.get(key)) for key in
                       ('effect_origin', 'effect_origin_cells', 'area', 'save_geometry')})
        result['effect_origin_kind'] = frame.get('effect_origin_kind', 'unknown')
        spec = frame.get("spec")
        result["spec"] = None
        result["attack_delivery"] = None
        if spec is not None:
            result["target_id"] = spec.get("resolved_target_id") or result["target_id"]
            result["spec"] = {key: spec[key] for key in ("range_ft", "reach_ft", "attack_bonus", "declaration_cover", "resolved_target_id", "critical_threshold", "attack_name")
                              if key in spec}
            actor = self.state.actors.get(result["actor_id"])
            target = self.state.actors.get(result["target_id"])
            if actor is not None:
                from .attack_provenance import describe
                result["attack_delivery"] = describe(self, actor, spec, result["source_id"])["delivery"]
            if actor is not None and target is not None:
                _, result["ac"] = self._attack_defense(actor, target, spec, result["source_id"])
        from .native_reactions import context as reaction_context
        reaction = reaction_context(self, result["actor_id"], result["source_id"])
        if reaction and result["kind"] == "attack":
            result.update(economy="REACTION", reaction_source_id=reaction["reaction_source_id"])
        return result

    def _attack_defense(self, actor, target, spec, source_id=None):
        """The shared, current AC calculation used by both d20 context and hit resolution."""
        cover = 0
        if spec.get("range_ft") is not None:
            cover = self._raw_cover_bonus_actor_to_actor(actor, target)
            if self._has_condition(target, NO_HALF_COVER):
                cover = 0
        cover = max(cover, spec.get("declaration_cover", 0))
        from .directional_cover import cover_bonus
        from .attack_provenance import describe
        cover = cover_bonus(self, actor, target, ranged=spec.get("range_ft") is not None,
                            base=cover, attack=describe(self, actor, spec, source_id))
        from .shot_geometry import reduce_cover
        cover = reduce_cover(self, actor, target, cover)
        return cover, target.armor_class + cover + self._ac_modifier(target)

    def _attack_checkpoint(self, actor, target, source_id, intent, attack_index=1, context=None):
        """Before an attack roll: a charmed attacker's failed declaration, Guard Broken's record of the attack and the
        weapon-roll penalty's Disadvantage. Every rule answers; the replies that are not None are returned."""
        from . import penalty_instances
        from . import relations
        from . import armour
        context = {**(context or {}), "actor_id": actor.entity_id, "target_id": target.entity_id,
                   "source_id": source_id, "attack_index": attack_index}
        replies = (relations.declare(self, actor, target, intent, context),
                   armour.note_attack(self, actor, target, intent, context),
                   penalty_instances.penalty_mode(self, actor, target, intent, context))
        return [reply for reply in replies if reply is not None]

    def roll_check(self, *, modifier: int, actor_id: str, reason: str,
                   ability: str = "", skill: str | None = None, modes=(),
                   against_creature=None, hazards=()) -> RollRecord:
        """Draw a check after resolving native and independent mode sources together.

        Callers supply unresolved ADVANTAGE/DISADVANTAGE contributions, never a
        previously cancelled NORMAL. Unknown ability/skill stays unnamed; ALL
        rules still apply. This query never consumes conditions: the existing
        post-draw checkpoint owns next-roll consumption, including cancellation.
        Record the returned roll and outcome in the caller's existing event shape.
        """
        from .typed_executor import check_modes
        from .source_expressions import combine_modes

        actor = self.state.actors[actor_id]
        with self.d20_scope({'kind': 'check', 'actor_id': actor_id, 'reason': reason,
                             'ability': ability, 'skill': skill}):
            sources = check_modes(actor, ability, skill, engine=self,
                                  against_creature=against_creature, hazards=tuple(hazards))
            sources.update(m for m in modes if m in {"ADVANTAGE", "DISADVANTAGE"})
            from .roll_reasons import remember, source, condition_source
            remember(self, [source(self, m, effect='Check-specific effect') for m in modes])
            from .typed_executor import condition_rule_instances
            for condition, row in condition_rule_instances(actor, engine=self):
                table = row.get('check_mode') or {}
                for key in (ability, skill, 'ALL'):
                    mode = table.get(key) if key else None
                    if mode in {'ADVANTAGE', 'DISADVANTAGE'}:
                        remember(self, [condition_source(self, actor, row, mode,
                            f'{ability or "ability"} check', condition=condition)])
            known = {r['kind'].upper() for r in self._d20_scopes[-1].get('mode_sources', ())}
            remember(self, [source(self, m, effect='Check-specific effect') for m in sources - known])
            return self.roller.d20(modifier=modifier, actor_id=actor_id, reason=reason,
                                   mode=combine_modes(sources))

    def direct_attack_mode(self, actor: ActorState, target: ActorState | None = None, *, modes=()) -> str:
        """Resolve native modes for an auxiliary attack, including attacks on objects.

        Supply independent unresolved modes. Creature targets use the normal
        attack query; objects supply no incoming creature rules. Querying never
        consumes an allowance; an actual d20 draw uses the shared checkpoint.
        """
        from .source_expressions import combine_modes
        sources = set(modes)
        from .roll_reasons import ExplainedMode, source, condition_source
        receipts = [source(self, m, effect='Attack-specific effect') for m in modes if m in {'ADVANTAGE', 'DISADVANTAGE'}]
        if target is not None:
            self._attack_mode(actor, target, contributions=sources, reasons=receipts)
        else:
            from .condition_requirements import roll_rules
            for condition, row in roll_rules(self, actor, with_sources=True):
                mode = row.get('attacks_have')
                sources.add(mode)
                if mode in {'ADVANTAGE', 'DISADVANTAGE'}:
                    receipts.append(condition_source(self, actor, row, mode, 'your attack roll', condition=condition))
            sources.update(m.value for m in actor.modifiers.values()
                           if m.target_field == "attack_mode" and not m.consumed)
        return ExplainedMode(combine_modes(sources), receipts)

    def _save_mode_contributions(self, target, ability, dc, source_id, context):
        """Collect independent native modes and numeric grants exactly once.

        Mode-only callers set context.mode_only so providers consume matching
        next-save modes without selecting or spending a numeric support value.
        Cancellation belongs to the caller after all sources have contributed.
        A provider may return a bare mode (or list) or an attributed dict
        reply. Both produce a receipt, so every independent grant stays listed
        on the roll (review 2026-10-16 finding 3; review F9RSC finding 1).
        """
        from .zones import conditional_concentration
        from .path_numbers import native_passive_save_mode
        from .save_adjustments import native_advantage
        from .roll_reasons import source
        # Conditional Concentration Disadvantage, retained hazard-scope Advantage, then named-condition grants.
        supplied = [mode for mode in (conditional_concentration(self, target, ability, dc, source_id, context),
                                      native_passive_save_mode(self, target, ability, dc, source_id, context))
                    if mode is not None]
        bonus = 0
        try:
            grant = native_advantage(self, target, ability, dc, source_id, context)
        except CheckpointError:
            raise
        except Exception as exc:  # a failed paid grant rolls its save back (was a checkpoint hook)
            raise CheckpointError(f'save_mode_contributions: {exc}') from exc
        if grant is not None:
            if (not isinstance(grant, dict) or set(grant) != {'bonus', 'modes'}
                    or type(grant['bonus']) is not int or not isinstance(grant['modes'], (list, tuple))
                    or any(mode not in ('ADVANTAGE', 'DISADVANTAGE') for mode in grant['modes'])):
                raise CheckpointError('Save mode contributions require integer bonus and explicit modes')
            bonus += grant['bonus']
            supplied.extend(grant['modes'])
        modes = set()
        receipts = []
        for value in supplied:
            if value is None:
                continue
            if isinstance(value, dict):
                granted = value.get('mode')
                if granted not in ('ADVANTAGE', 'DISADVANTAGE'):
                    raise ValueError('save_mode must return None, a mode, or a list/tuple of modes')
                modes.add(granted)
                if isinstance(value.get('effect'), str) and isinstance(value.get('why'), str):
                    receipts.append(source(self, granted, effect=value['effect'],
                                           owner=value.get('owner'), why=value['why']))
                else:
                    receipts.append(source(self, granted, effect='Save-specific effect',
                                           why=f'{ability} saving throw'))
                continue
            values = value if isinstance(value, (list, tuple)) else (value,)
            if any(mode not in ('ADVANTAGE', 'DISADVANTAGE') for mode in values):
                raise ValueError('save_mode must return None, a mode, or a list/tuple of modes')
            modes.update(values)
            # An anonymous grant (bare mode) keeps its own receipt even when an
            # earlier named source already gives the same kind (review F9RSC finding 1).
            receipts.extend(source(self, mode, effect='Save-specific effect', why=f'{ability} saving throw')
                            for mode in values)
        return modes, bonus, receipts

    def direct_save_mode(self, target: ActorState, ability: str, dc: int, source_id: str, *, modes=()) -> str:
        """Native mode query for raw saves whose caller owns special outcome handling.

        Combine independent sources before cancellation. This does not introduce
        ordinary automatic failure into exceptional saves (such as a dead body's
        continuity save), nor create an extra save event. Matching next-save
        mode grants are consumed once; numeric support values are not spent.
        """
        from .condition_requirements import roll_rules
        from .source_expressions import combine_modes
        sources = set(modes)
        from .roll_reasons import ExplainedMode, source, condition_source, unique_sources
        receipts = [source(self, m, effect='Save-specific effect') for m in modes if m in {'ADVANTAGE', 'DISADVANTAGE'}]
        for condition, row in roll_rules(self, target, with_sources=True):
            mode = (row.get('save_mode') or {}).get(ability)
            sources.add(mode)
            if mode in {'ADVANTAGE', 'DISADVANTAGE'}:
                receipts.append(condition_source(self, target, row, mode, f'{ability} saving throw', condition=condition))
        sources.intersection_update({"ADVANTAGE", "DISADVANTAGE"})
        context = {**(self.d20_context() or {}), "kind": "save", "actor_id": target.entity_id,
                   "target_id": target.entity_id, "ability": ability, "dc": dc,
                   "source_id": source_id, "save_modes": sorted(sources), "mode_only": True}
        supplied, _bonus, supplied_receipts = self._save_mode_contributions(target, ability, dc, source_id, context)
        sources.update(supplied)
        receipts.extend(source(self, m, effect='Save-specific effect', why=f'{ability} saving throw')
                        for m in supplied)
        return ExplainedMode(combine_modes(sources), unique_sources([r for r in receipts if r] + supplied_receipts))

    def _roll_save(self,target:ActorState,ability:str,dc:int,source_id:str,extra_mode:str|None=None,
                   *, checkpoint_context=None, roll_context=None,
                   outcome_receipt=None, receipt_source_id: str | None = None,
                   defer_save_settlement: bool = False) -> RollRecord | None:
        """Resolve a native save; an optional caller-owned outcome_receipt gets
        the numeric total before a forced outcome and its provider provenance.
        This transient receipt lets settlement distinguish support from rescue
        without changing the effective total returned to legacy consumers.
        A repeat-grant may identify itself on the receipt while the actual
        saving effect keeps its native classification, caster and save hooks.

        ``defer_save_settlement`` is for callers whose own reactions can still
        change this save's outcome (typed saves): the settled_save_roll_bonus
        hook then runs once, after those reactions, in
        typed_executor.settle_typed_save instead of here. Every save roll is
        offered the hook exactly once, from exactly one of the two.
        """
        source_action = self.action_catalog.get(source_id)
        source_actor_id = ((roll_context or {}).get("source_actor_id") or (checkpoint_context or {}).get("actor_id")
                           or (source_action.owner_id if source_action is not None else None))
        with self.d20_scope({**(roll_context or {}), "kind": "save", "actor_id": target.entity_id,
                             "target_id": target.entity_id, "ability": ability, "dc": dc, "source_id": source_id,
                             "source_actor_id": source_actor_id}):
            from .roll_reasons import remember
            remember(self, (roll_context or {}).get('mode_sources', ()))
            contributed_modes = set((roll_context or {}).get('save_modes') or [])
            if extra_mode in {"ADVANTAGE","DISADVANTAGE"}:
                contributed_modes.add(extra_mode)
            charge = next((c for _, c in self._event_items(target.conditions) if c.condition_id in {"condition:lee_jia.lightning_charge.self","condition:lee_jia.lightning_charge.willing_creature"}), None)
            if ability == "DEX" and charge is not None:
                contributed_modes.add('ADVANTAGE')
            from .typed_executor import condition_rules
            auto_fail=False
            from .condition_requirements import roll_rules
            for condition, row in roll_rules(self, target, with_sources=True):
                typed_mode=(row.get("save_mode") or {}).get(ability)
                if typed_mode in {'ADVANTAGE', 'DISADVANTAGE'}:
                    contributed_modes.add(typed_mode)
                    from .roll_reasons import remember, condition_source
                    remember(self, [condition_source(self, target, row, typed_mode, f'{ability} saving throw', condition=condition)])
                if typed_mode=="AUTO_FAIL":auto_fail=True
            mode_context = {**self.d20_context(), 'save_modes': sorted(contributed_modes)}
            supplied_modes, source_bonus, supplied_receipts = self._save_mode_contributions(target, ability, dc, source_id, mode_context)
            contributed_modes.update(supplied_modes)
            if any(ability.upper() in (row.get('no_save_advantage') or []) for row in condition_rules(target)):
                contributed_modes.discard('ADVANTAGE')
            mode = next(iter(contributed_modes)) if len(contributed_modes) == 1 else 'NORMAL'
            from .roll_reasons import remember, source
            known = {r['kind'].upper() for r in self._d20_scopes[-1].get('mode_sources', ())}
            remember(self, [source(self, m, effect='Save-specific effect', why=f'{ability} saving throw')
                            for m in contributed_modes - known])
            # Every provider grant keeps its own receipt: attributed replies
            # name their ability; anonymous grants stay listed so removing a
            # named source cannot appear to remove the only stated cause
            # (review 2026-10-16 finding 3).
            remember(self, [r for r in supplied_receipts if r])
            self._d20_scopes[-1]['mode_sources'] = [r for r in self._d20_scopes[-1].get('mode_sources', ())
                                                   if r['kind'].upper() in contributed_modes]
            self._d20_scopes[-1]['mode_sources'] = [r for r in self._d20_scopes[-1].get('mode_sources', ())
                                                   if r['kind'].upper() in contributed_modes]
            # Save-bonus statuses on repeat/legacy saves (the typed route already applies them).
            from .save_adjustments import native_save_bonus
            status_bonus = native_save_bonus(self, target, ability, dc, source_id, self._active_intent) or 0
            if type(status_bonus) is not int:
                raise ValueError('save_bonus must return None or an integer')
            # Spatial cover on a Dexterity save: the printed cover rule, applied once here from this save's frozen
            # origin (spatial_context in roll_context). Unknown origins and other abilities get none.
            save_scope = self.d20_context() or {}
            origins = save_scope.get('effect_origin_cells') or []
            contributions = {}
            if ability == 'DEX' and save_scope.get('effect_origin_kind', 'unknown') != 'unknown' and origins:
                cover = self.cover_from(origins, save_scope.get('source_actor_id'), target)['bonus']
                if cover:
                    contributions['cover'] = cover
            detailed_bonus = sum(contributions.values())
            additional_bonus = (roll_context or {}).get('additional_bonus', 0)
            if type(additional_bonus) is not int:
                raise ValueError('Save additional_bonus must be an integer')
            modifier = target.saving_throws.get(ability, 0) + status_bonus + detailed_bonus + source_bonus + additional_bonus
            roll=self.roller.d20(modifier=modifier,actor_id=target.entity_id,reason=f"SAVE:{source_id}:{ability}",mode=mode)
            if auto_fail:
                roll=roll.model_copy(update={"total":-1})
                self._append_event("SAVE_AUTO_FAILED",source_id,actor_id=target.entity_id,payload={"ability":ability})
            self._record_roll(roll)
            true_name_used = False
            if target.entity_id == LING and target.resources.get("resource:ling_qi.mirror_trace", 0) >= 1 and self._active_intent is not None:
                decision = self._reaction_decision(self._active_intent, "SAVE_RESULT_BEFORE_DECLARED", LING, "action:ling_qi.true_name_witness")
                if decision is not None and decision.selection == "USE":
                    from .paid_relocation import activation as relocation_activation

                    with relocation_activation(self, target, "action:ling_qi.true_name_witness", independent=True):
                        self._spend_resource(target, "resource:ling_qi.mirror_trace", 1, "action:ling_qi.true_name_witness")
                        roll = roll.model_copy(update={"modifier":roll.modifier + 3, "total":roll.total + 3})
                        true_name_used = True
                        self._append_event("REACTION_RESOLVED", "action:ling_qi.true_name_witness", actor_id=LING, target_ids=(LING,), payload={"checkpoint":"SAVE_RESULT_BEFORE_DECLARED","bonus":3,"source_save":source_id})
            if target.entity_id in getattr(self, "typed_actor_ids", set()):
                from .typed_reactions import on_save
                roll = on_save(self, target, ability, dc, roll, source_id)
            outcome_details = {}
            # A forced outcome staged for exactly this d20 (combat/ext/d20_rewrite.py).
            from .d20_rewrite import native_forced_save
            outcome = native_forced_save(self, target, ability, dc, roll, source_id, self._active_intent)
            if outcome is not None:
                if (not isinstance(outcome, dict) or outcome.get("outcome") not in {"success", "failure"}
                        or not isinstance(outcome.get("source_id"), str) or not outcome["source_id"]):
                    raise ValueError("save_result_outcome requires outcome and source_id")
                effective = max(dc, roll.total) if outcome["outcome"] == "success" else min(dc - 1, roll.total)
                delta = effective - roll.total
                outcome_details = {"forced_outcome": outcome["outcome"], "outcome_source_id": outcome["source_id"],
                                   "total_before_outcome": roll.total}
                # Numeric legacy consumers receive the declared outcome too;
                # the original draw remains in the recorded roll/rewrite receipt.
                roll = roll.model_copy(update={"total": effective, "modifier": roll.modifier + delta})
            settled = self._typed_roll_outcome.get(target.entity_id)
            failed = settled == "failure" if settled in ("success", "failure") else roll.total < dc
            if outcome_receipt is not None:
                outcome_receipt.update({"total_before_outcome": roll.total, **outcome_details})
            self._append_event("SAVE_ROLLED",receipt_source_id or source_id,actor_id=target.entity_id,payload={**roll.model_dump(mode="json"),"dc":dc,"success":(self._typed_roll_outcome.get(target.entity_id) == "success"
                if self._typed_roll_outcome.get(target.entity_id) in ("success", "failure") else roll.total>=dc),"true_name_witness":true_name_used,
                **({'save_bonus_contributions': contributions} if contributions else {}), **outcome_details,
                **({'original_save_source_id': source_id} if receipt_source_id else {})})
            if ability == "DEX" and charge is not None:
                self._remove_lightning_charge_condition(target, charge.instance_id, "DEX_SAVE_DISCHARGE")
            return roll

    def _attack_mode(self,actor:ActorState,target:ActorState, *, removed=None, provenance=None, contributions=None, masked=None, chosen_modes=(), ranged=None, reasons=None) -> str:
        from . import attack_modes
        from .typed_executor import condition_rules
        from .target_knowledge import can_see
        masked = masked or {}
        removed = attack_modes.removed(self, actor, target) if removed is None else removed
        provenance = provenance or {}
        actor_modes = [m for mid, m in self._event_items(actor.modifiers) if provenance.get(mid) not in removed]
        target_modes = [m for mid, m in self._event_items(target.modifiers) if provenance.get(mid) not in removed]
        from .roll_reasons import source, effect_name, condition_source
        receipts = []
        for holder, modifiers, fields in ((actor, actor_modes, ('attack_mode', 'attack_mode_vs')),
                                          (target, target_modes, ('incoming_attack_mode',))):
            for modifier in modifiers:
                value = str(modifier.value)
                if modifier.consumed or modifier.target_field not in fields:
                    continue
                if modifier.target_field == 'attack_mode_vs' and value.partition(':')[2] != target.entity_id:
                    continue
                stated = provenance.get(modifier.modifier_id)
                if isinstance(stated, tuple) and len(stated) == 3 and all(isinstance(part, str) for part in stated):
                    # Attributed strike contribution from typed_executor: (effect, owner, why).
                    receipts.append(source(self, value.partition(':')[0],
                        effect=stated[0], owner=stated[1], why=stated[2]))
                else:
                    receipts.append(source(self, value.partition(':')[0],
                        effect=effect_name(self, modifier.source_definition_id), owner=holder,
                        why='attacks against this target' if holder is target else 'your attack roll'))
        disadvantage=any(m.target_field=="attack_mode" and m.value=="DISADVANTAGE" and not m.consumed for m in actor_modes)
        advantage=any(m.target_field=="incoming_attack_mode" and m.value=="ADVANTAGE" and not m.consumed for m in target_modes)
        advantage=advantage or any(m.target_field=="attack_mode" and m.value=="ADVANTAGE" and not m.consumed for m in actor_modes)
        disadvantage=disadvantage or any(m.target_field=="incoming_attack_mode" and m.value=="DISADVANTAGE" and not m.consumed for m in target_modes)
        # Vex (owner 2026-09-26): Advantage on the next attack against that one creature.
        advantage=advantage or any(m.target_field=="attack_mode_vs" and m.value==f"ADVANTAGE:{target.entity_id}" for m in actor_modes)
        # Guarding Method: its next attack against that one creature has Disadvantage.
        disadvantage=disadvantage or any(m.target_field=="attack_mode_vs" and m.value==f"DISADVANTAGE:{target.entity_id}" for m in actor_modes)
        # Grappled (2024): Disadvantage on attacks against anyone but the grappler.
        from .typed_executor import CONDITION_PREFIX, rules as typed_rules
        table=typed_rules()["conditions"]
        for _, c in self._event_items(actor.conditions):
            if c.condition_id.startswith(CONDITION_PREFIX) and target.entity_id!=c.source_actor_id:
                mode=table.get(c.condition_id[len(CONDITION_PREFIX):],{}).get("attacks_others_have")
                advantage=advantage or mode=="ADVANTAGE"
                disadvantage=disadvantage or mode=="DISADVANTAGE"
                receipts.append(source(self, mode, effect='Grappled', owner=actor,
                                       why='attacking a creature other than your grappler'))
        # Typed conditions: what each one does is data (combat/rules/typed_conditions.json).
        for condition, row in attack_modes.condition_rows(actor, removed, incoming=False, engine=self, masked=masked.get(actor.entity_id, ()), with_sources=True):
            receipts.append(condition_source(self, actor, row, row.get('attacks_have'), 'your attack roll', condition=condition))
            if ranged is False:
                receipts.append(condition_source(self, actor, row, row.get('melee_attacks_have'), 'your melee attack roll', condition=condition))
            advantage=advantage or row.get("attacks_have")=="ADVANTAGE"
            disadvantage=disadvantage or row.get("attacks_have")=="DISADVANTAGE"
            if ranged is False:
                advantage=advantage or row.get("melee_attacks_have")=="ADVANTAGE"
                disadvantage=disadvantage or row.get("melee_attacks_have")=="DISADVANTAGE"
        for condition, row in attack_modes.condition_rows(target, removed, incoming=True, engine=self, masked=masked.get(target.entity_id, ()), with_sources=True):
            receipts.append(condition_source(self, target, row, row.get('attacked_with'), 'attacks against this creature', condition=condition))
            advantage=advantage or row.get("attacked_with")=="ADVANTAGE"
            disadvantage=disadvantage or row.get("attacked_with")=="DISADVANTAGE"
            visible_mode = row.get('attacked_with_if_attacker_visible')
            if visible_mode and can_see(self, target, actor):
                receipts.append(condition_source(self, target, row, visible_mode, 'the target can see the attacker', condition=condition))
                advantage=advantage or visible_mode=='ADVANTAGE'
                disadvantage=disadvantage or visible_mode=='DISADVANTAGE'
            if row.get("attacked_within_5ft") or row.get("attacked_beyond_5ft"):  # Prone: Advantage only from 5 ft
                mode=row.get("attacked_within_5ft") if self._distance_actor_to_actor(actor,target)<=5 else row.get("attacked_beyond_5ft")
                receipts.append(condition_source(self, target, row, mode,
                    'target is within 5 feet' if self._distance_actor_to_actor(actor,target)<=5 else 'target is more than 5 feet away', condition=condition))
                advantage=advantage or mode=="ADVANTAGE"
                disadvantage=disadvantage or mode=="DISADVANTAGE"
        for mode, cause, reason in attack_modes.geometry_modes(self, actor, target, ranged, provenance=provenance):
            if f'{mode}:{cause}' in removed:
                continue
            advantage = advantage or mode == 'ADVANTAGE'
            disadvantage = disadvantage or mode == 'DISADVANTAGE'
            receipts.append(reason or source(self, mode, effect='Visibility' if cause == 'obscured' else 'Attack geometry',
                why='attacker cannot see the target clearly' if mode == 'DISADVANTAGE' and cause == 'obscured'
                else 'the target cannot see the attacker' if mode == 'ADVANTAGE' else 'the attack path imposes this mode'))
# Main's source-independent, pure mode contributions and the chosen typed
        # modes compose before cancellation.
        advantage = advantage or "ADVANTAGE" in chosen_modes
        disadvantage = disadvantage or "DISADVANTAGE" in chosen_modes
        from .roll_reasons import source as mode_source
        if "ADVANTAGE" in removed:advantage=False
        receipts = [r for r in receipts if r and not (r['kind'] == 'advantage' and 'ADVANTAGE' in removed)]
        # Chosen and bare contributions each stay stated: unique_sources
        # collapses only literally identical rows, never a distinct same-kind
        # source (review 2026-10-16 finding 3).
        receipts.extend(mode_source(self, m, effect='Chosen attack effect', owner=actor,
                                    why='choosing this ability accepts this roll mode')
                        for m in chosen_modes)
        known = {r['kind'].upper() for r in receipts}
        for active, mode in ((advantage, 'ADVANTAGE'), (disadvantage, 'DISADVANTAGE')):
            if active and mode not in known and mode not in chosen_modes:
                if not any(r['kind'].upper() == mode and r['effect'] == 'Attack-specific effect' for r in receipts):
                    receipts.append(source(self, mode, effect='Attack-specific effect',
                                           why='applies to this roll'))
        receipts = [r for r in receipts if r and not (r['kind'] == 'advantage' and not advantage)
                    and not (r['kind'] == 'disadvantage' and not disadvantage)]
        if reasons is not None:
            reasons.extend(r for r in receipts if r not in reasons)
        if contributions is not None:
            contributions.update(mode for active, mode in ((advantage, "ADVANTAGE"), (disadvantage, "DISADVANTAGE")) if active)
        from .roll_reasons import ExplainedMode
        return ExplainedMode('NORMAL' if disadvantage == advantage else 'ADVANTAGE' if advantage else 'DISADVANTAGE', receipts)

    def _consume_attack_modifiers(self,actor:ActorState,target:ActorState | None = None) -> int:
        """Consume next-roll modifiers only after the d20, including exact targets."""
        delta=0
        for mid,m in self._event_items(actor.modifiers):
            if m.target_field=="attack_roll" and m.operation=="SUBTRACT_DIE" and not m.consumed:
                roll=self.roller.roll(ONE_D4,actor_id=actor.entity_id,reason="ATTACK_PENALTY_1D4");self._record_roll(roll);delta-=roll.total
                del actor.modifiers[mid];self._append_event("MODIFIER_REMOVED",m.source_definition_id,actor_id=actor.entity_id,payload={"modifier_id":mid,"reason":"CONSUMED"})
            elif m.target_field=="attack_mode" and not m.consumed:
                del actor.modifiers[mid];self._append_event("MODIFIER_REMOVED",m.source_definition_id,actor_id=actor.entity_id,payload={"modifier_id":mid,"reason":"CONSUMED"})
            elif (target is not None and m.target_field == 'attack_mode_vs' and not m.consumed
                  and m.applies_to == 'NEXT_ATTACK'
                  and m.value in (f'ADVANTAGE:{target.entity_id}', f'DISADVANTAGE:{target.entity_id}')):
                del actor.modifiers[mid]
                self._append_event('MODIFIER_REMOVED',m.source_definition_id,actor_id=actor.entity_id,
                    payload={'modifier_id':mid,'reason':'CONSUMED'})
        return delta

    def _ac_modifier(self,target:ActorState) -> int:
        return sum(int(m.value) for m in target.modifiers.values() if m.target_field=="armor_class" and m.operation=="ADD")

    def _effective_speed(self,actor:ActorState) -> int:
        # One composition for every engine class (genesis, expiry and Gate4 reads
        # must agree). The base reading below is the input it composes on.
        from .speed_contributions import effective_speed
        return effective_speed(self, actor)

    def base_speed(self,actor:ActorState) -> int:
        if actor.life_state in ("DYING", "STABLE"):return 0
        if self._has_condition(actor,"condition:core.grappled"):return 0
        from .typed_executor import condition_rules
        if any(row.get("speed_zero") for row in condition_rules(actor)):return 0
        from .motion import speed_adjustment
        return max(0, actor.speed_ft + speed_adjustment(self, actor))

    def _has_condition(self,actor:ActorState,condition_id:str) -> bool:
        """True when the actor carries this condition, named either by instance id or by plain name.

        A parameter may name the condition ("prone") instead of pinning one instance id: the same
        stance arrives as condition:typed.prone or condition:core.prone depending on which runtime
        applied it, and an ability that declares a printed requirement (Capoeira Spin,
        combat/ext/athletics.py) has to match either without picking a runtime. A 'condition:' id
        still matches exactly; a plain name matches the carried id's name segment (never a scope
        word such as "state"). The matcher is shared with the AI planner -- see
        combat/condition_requirements.py -- so legality and planning cannot disagree.
        """
        from .condition_requirements import condition_present
        return condition_present(actor, condition_id)
    def _can_pay(self,actor:ActorState,costs:Iterable[tuple[str,int]],*,source_id:str|None=None) -> bool:
        quoted = self.effective_costs(actor, source_id, costs) if source_id is not None else tuple(costs)
        totals = {}
        for rid, amount in quoted:totals[rid] = totals.get(rid, 0) + amount
        if all(actor.resources.get(rid,0)>=amount for rid,amount in totals.items()):
            return True
        if source_id is None:
            return False
        from .action_legality import cannot_pay
        cannot_pay(self, actor, source_id, totals, alternatives_checked=True)
        return False
    def _target_in_range(self,actor:ActorState,target:ActorState,action:ActionDefinition) -> bool:
        from .attack_reach import maximum
        max_ft=maximum(self,actor,action)
        from .action_geometry import valid as origin_valid
        if not origin_valid(self, actor, action):
            return False
        from .shot_geometry import route, valid, length
        routed = route(self, actor, target, action)
        if routed:
            return valid(self, actor, target, routed) and (max_ft is None or length(self, routed) <= max_ft)
        return max_ft is None or self._effect_distance(actor, target) <= max_ft
    def _obscured_cells(self) -> set[tuple[int,int]]:
        zones = [zone for zone in self.state.zones.values() if zone.active and zone.trigger_profile.get("kind")=="NOCTURNE"]
        if not self.grid.finite_heights and not any(a.position.z for a in self.state.actors.values()) and not any(z.center.z for z in zones):
            return {(p.x,p.y) for zone in zones for p in zone.affected_cells}
        return {(p.x,p.y,height) for zone in zones for p in zone.affected_cells
                for height in range(max(0, zone.center.z-zone.radius_cells), zone.center.z+zone.radius_cells+1)}
    def _hostile_difficult_cells(self,actor:ActorState) -> set[tuple[int,int]]:
        cells={(p.x,p.y) for z in self.state.zones.values() if z.active and z.trigger_profile.get("kind")=="BLACKWATER" and (owner := self.state.actors.get(z.owner_id)) is not None and relation(self, owner, actor) == ENEMY for p in z.affected_cells}
        from . import zones  # a typed ability's difficult terrain, for all or for its creator's foes (owner 2026-09-27)
        # Painted map terrain is derived, not stored in state.zones; it costs extra on its own too.
        if any(z.active and z.trigger_profile.get("kind")=="TYPED" for z in self.state.zones.values()) or zones.map_zones(self):
            cells|=zones.difficult_cells(self,actor)
        return cells
    def _in_zone(self,actor:ActorState,zone:ZoneState) -> bool:
        from .spatial_areas import zone_contains
        return zone_contains(self, actor, zone)
    @staticmethod
    def _event_items(rows: dict[str, Any], *, order: Iterable[str] = ()) -> list[tuple[str, Any]]:
        """Snapshot an event traversal in persisted order, never map insertion order.

        Effect instances use their stable map keys as the tie-breaker.
        The snapshot retains the existing mutation-during-traversal semantics.
        """
        ranks = {key: index for index, key in enumerate(order)}
        return sorted(rows.items(), key=lambda row: (ranks.get(row[0], len(ranks)), row[0]))

    def _actor_event_items(self) -> list[tuple[str, ActorState]]:
        """Roster order from persisted initiative rolls, then companions and summons."""
        primary = [roll.actor_id for roll in self.rolls if roll.reason == "INITIATIVE"]
        primary_ids = set(primary)
        # The original roster adds non-rolling companions before summoned creatures.
        companions = sorted(key for key, actor in self.state.actors.items()
                            if key not in primary_ids and actor.summon is None)
        return self._event_items(self.state.actors, order=dict.fromkeys((*primary, *companions, *self.state.initiative_order)))

    def _initiative_rank(self,actor:ActorState) -> int:
        try:return self.state.initiative_order.index(actor.entity_id)
        except ValueError:return len(self.state.initiative_order)+1
    def _typed_opportunity_reach(self,actor:ActorState) -> int|None:
        from . import typed_reactions
        return typed_reactions.opportunity_reach(self, actor)
    def opportunity_eligible(self, mover, previous, nxt, *, ignore_oa_from=(), free_ft=None, reactors=None, cache=None):
        """Pure shared leave-reach query at a projected mover position.

        Reuses reaction economy, waivers, plans, perception and exemptions.
        Ask-me is eligible but never asks here; execution owns that checkpoint.
        free_ft is the projected remaining per-step exemption, not a mutation.
        Native footprint distances accept explicit positions, so an isolated
        projected actor is built lazily only for an actual leave-reach edge.
        All position-sensitive protection/ability queries still receive that
        deep copy; distant route edges never copy the mover's full runtime data.
        """
        from . import typed_reactions
        if (int(mover.turn_flags.get('oa_free_ft') or 0) if free_ft is None else free_ft) > 0:
            return ()
        projected = None
        cache = {} if cache is None else cache
        eligible = []
        for hostile in self.state.actors.values() if reactors is None else reactors:
            if hostile.entity_id in ignore_oa_from or not hostile.active or relation(self, hostile, mover) != ENEMY:
                continue
            if hostile.entity_id not in cache:
                row = typed_reactions.opportunity_reaction_row(self, hostile)
                reach = None
                if typed_reactions._can_react(self, hostile, row):
                    if hostile.entity_id in getattr(self, 'typed_actor_ids', set()):
                        reach = self._typed_opportunity_reach(hostile)
                    else:
                        params = self.reaction_parameters.get('reaction:core.opportunity_attack', {}) if hostile.entity_id in self.runtime_actor_ids else BASIC_MELEE.get(hostile.entity_id, {})
                        reach = params.get('reach_ft', 5)
                cache[hostile.entity_id] = reach
            reach = cache[hostile.entity_id]
            if reach is None:
                continue
            # The caller's cache belongs to one unchanged mover/menu query.
            # Each cell occurs on many DAG edges; price its footprint distance
            # once per reactor, preserving the same 3D leave-reach predicate.
            def distance(position):
                key = ('oa_distance', mover.entity_id, hostile.entity_id,
                       position.x, position.y, position.z)
                if key not in cache:
                    cache[key] = self._distance_actor_to_actor(mover, hostile, actor_position=position)
                return cache[key]
            if not distance(previous) <= reach < distance(nxt):
                continue
            if projected is None:
                projected = mover.model_copy(deep=True, update={'position': previous})
            if bool(projected.turn_flags.get('disengaged')):
                continue
            if projected.turn_flags.get('spark_step_ignore_oa_from') == hostile.entity_id or self._opportunity_refused(hostile, projected):
                continue
            if hostile.entity_id in getattr(self, 'typed_actor_ids', set()) and not typed_reactions.wants_opportunity_attack(self, hostile, projected, ask=False):
                continue
            eligible.append(hostile.entity_id)
        return tuple(sorted(eligible))

    def _opportunity_refused(self, reactor: ActorState, mover: ActorState) -> bool:
        """Whether an engine rule refuses this Opportunity Attack: charm, a creature-passage protection, granted
        movement that does not provoke, a destroyed weapon, a saber passage or a creature away from the battlefield.
        Every rule answers (as the opportunity_allowed hook did); False refuses."""
        from . import creature_passage, item_uses, relations
        from . import granted_movement
        from . import typed_executor
        from . import typed_executor as spatial_absence
        replies = (relations.opportunity(self, reactor, mover),
                   creature_passage.protection(self, reactor, mover),
                   granted_movement.exempt(self, reactor, mover),
                   item_uses.destroyed_opportunity(self, reactor, mover),
                   typed_executor.passage_no_opportunity(self, reactor, mover),
                   spatial_absence.opportunity(self, reactor, mover))
        return any(reply is False for reply in replies)

    def _movement_reaction_exposure(self,actor:ActorState,path:tuple[Position,...],*,cache=None) -> list[str]:
        """Pure reach preview; an optional cache belongs to ONE actor/menu query."""
        exposed=[]
        from .target_knowledge import actors_for
        if cache is None:
            cache = {}
        if 'reactors' not in cache:
            reactors = []
            for hostile in actors_for(self, actor):
                if hostile.active and relation(self, hostile, actor) == ENEMY and hostile.reaction_available:
                    if hostile.entity_id in getattr(self,"typed_actor_ids",set()):
                        reach=self._typed_opportunity_reach(hostile)
                        if reach is None:continue
                    else:
                        reach=BASIC_MELEE.get(hostile.entity_id,{}).get("reach_ft",5)
                    reactors.append((hostile, reach))
            cache['reactors'] = reactors
        for hostile, reach in cache['reactors']:
            # Legacy exposure is a historical coarse threat estimate. Keep
            # its bytes unless the typed per-reactor protection path applies.
            if hostile.entity_id in getattr(self, 'typed_actor_ids', set()) and bool(actor.turn_flags.get('disengaged')):
                continue
            def within(position):
                key = (hostile.entity_id, position.x, position.y, position.z)
                if key not in cache:
                    cache[key] = self._distance_actor_to_actor(actor, hostile, actor_position=position) <= reach
                return cache[key]
            if any(within(a) and not within(b) for a,b in zip(path,path[1:])):
                exposed.append(hostile.entity_id)
        return sorted(exposed)
    def _reaction_decision(self,intent:ActionIntent,checkpoint:str,reactor_id:str,reaction_id:str, *, context:dict|None=None) -> ReactionDecision|None:
        from .choice_checkpoints import dynamic_choice
        handled, decision = dynamic_choice(self, intent, checkpoint, reactor_id, reaction_id, context)
        if handled:return decision
        matches=[d for d in intent.reaction_decisions if d.checkpoint==checkpoint and d.reactor_id==reactor_id and d.reaction_source_id==reaction_id]
        if len(matches)>1:raise self._intent_error("GATE2_DUPLICATE_REACTION_DECISION","A reaction was selected more than once.",intent)
        return matches[0] if matches else None
    def _reaction_usable(self,reactor_id:str,reaction_id:str) -> bool:
        from .typed_reactions import can_react
        reactor=self.state.actors[reactor_id]
        if not can_react(self,reactor):return False
        params=self.reaction_parameters.get(reaction_id,{})
        resource=params.get("resource");cost=params.get("cost",1)
        if resource and reactor.resources.get(resource,0)<cost:return False
        if reaction_id=="reaction:ling_qi.rhythmic_guard" and not any(self._has_condition(a,"condition:ling_qi.keep_the_measure") for a in self.state.actors.values()):return False
        return True
    def _eligible_spirit_intercession(self,target:ActorState) -> bool:
        bai=self.state.actors[BAI]
        return (
            target.entity_id==CUI
            and bai.active
            and bai.reaction_available
            and not self._has_condition(bai,"condition:core.reaction_denied")
            and self._distance_actor_to_actor(bai, target) <= 30
        )
    def _maybe_gain_severance(self,actor:ActorState) -> None:
        if actor.resources.get("resource:an_eui.severance_edge",0)>=1:return
        key=f"severance_generated_round_{self.state.round_number}"
        if actor.turn_flags.get(key):return
        actor.turn_flags[key]=True;self._gain_resource(actor,"resource:an_eui.severance_edge",1,"passive:an_eui.severance_edge")
    def _apply_dose(self,target:ActorState,source_id:str,source_actor_id:str) -> None:
        existing=[c for _, c in self._event_items(target.conditions) if c.condition_id=="condition:bai_meizhen.dose_mark"]
        if existing:
            existing[0].stacks+=1
            self._append_event("CONDITION_APPLIED",source_id,actor_id=source_actor_id,target_ids=(target.entity_id,),payload={"condition_id":"condition:bai_meizhen.dose_mark","stacks":existing[0].stacks})
        else:self._apply_condition(target,"condition:bai_meizhen.dose_mark",source_id,source_actor_id,expires_on="UNTIL_REMOVED")
        bai=self.state.actors[BAI]
        self._maybe_gain_ancestral_resonance(bai, "POISON_OR_MARK", source_id)

    def _gather_charge_candidates(self, actor: ActorState, action: ActionDefinition, kind: CandidateKind) -> list[LegalCandidate]:
        out = [self._candidate(kind, actor, action.source_definition_id, "Gather Charge — Self", target_ids=(actor.entity_id,), option_ids=("SELF",))]
        out.append(self._candidate(kind, actor, action.source_definition_id, "Gather Charge — Held Weapon", option_ids=("HELD_WEAPON",)))
        for ally in sorted(self.state.actors.values(), key=lambda a:a.entity_id):
            if (
                ally.active
                and relation(self, ally, actor) == ALLY
                and ally.entity_id != actor.entity_id
                and self._distance_actor_to_actor(actor, ally) <= 60
                and self._line_of_sight_actor_to_actor(actor, ally)
            ):
                out.append(self._candidate(kind, actor, action.source_definition_id, f"Gather Charge — {ally.display_name}", target_ids=(ally.entity_id,), option_ids=("WILLING_CREATURE",)))
        occupied = {
            cell
            for a in self.state.actors.values()
            if a.active
            for cell in self._actor_cells(a)
        }
        for y in range(self.grid.height):
            for x in range(self.grid.width):
                pos=Position(x=x,y=y)
                if (
                    (x,y) not in occupied
                    and (x,y) not in self.grid.blocked
                    and self._distance_actor_to_cell(actor, pos) <= 60
                    and self._line_of_sight_actor_to_cell(actor, pos)
                ):
                    out.append(self._candidate(kind,actor,action.source_definition_id,f"Gather Charge — Space {x},{y}",destination=pos,option_ids=("SPACE",)))
        return out

    def _lightning_charge_count(self) -> int:
        conditions=sum(1 for a in self.state.actors.values() for c in a.conditions.values() if c.condition_id.startswith("condition:lee_jia.lightning_charge."))
        zones=sum(1 for z in self.state.zones.values() if z.active and z.trigger_profile.get("kind")=="CHARGE_SPACE")
        return conditions+zones

    def _synchronize_lightning_charge_resource(self, lee: ActorState) -> None:
        lee.resources["resource:lee_jia.lightning_charge"] = min(3, self._lightning_charge_count())

    def _create_actor_lightning_charge(self, lee: ActorState, target: ActorState, kind: str, source_id: str) -> None:
        condition_id=f"condition:lee_jia.lightning_charge.{kind.lower()}"
        self._apply_condition(target,condition_id,source_id,lee.entity_id,expires_on="START_OF_LEE_NEXT_TURN",data={"charge_kind":kind,"created_sequence":self.state.event_sequence+1})
        self._synchronize_lightning_charge_resource(lee)

    def _create_space_lightning_charge(self, lee: ActorState, destination: Position, source_id: str) -> None:
        zone_id=f"zone:lee_jia.lightning_charge:{self.state.event_sequence+1}"
        zone=ZoneState(zone_id=zone_id,source_definition_id=source_id,owner_id=lee.entity_id,center=destination,radius_cells=0,affected_cells=(destination,),concentration_link=False,duration_rounds=1,created_round=self.state.round_number,trigger_profile={"kind":"CHARGE_SPACE","created_sequence":self.state.event_sequence+1})
        self.state.zones[zone_id]=zone
        self._append_event("ZONE_CREATED",source_id,actor_id=lee.entity_id,payload={"zone":zone.model_dump(mode="json")})
        self._synchronize_lightning_charge_resource(lee)

    def _end_oldest_lightning_charge(self, lee: ActorState) -> None:
        condition_rows=[]
        for actor in self.state.actors.values():
            for iid,c in actor.conditions.items():
                if c.condition_id.startswith("condition:lee_jia.lightning_charge."):
                    condition_rows.append((c.applied_sequence,"condition",actor,iid))
        zone_rows=[(int(z.trigger_profile.get("created_sequence",0)),"zone",z,None) for z in self.state.zones.values() if z.active and z.trigger_profile.get("kind")=="CHARGE_SPACE"]
        rows=sorted(condition_rows+zone_rows,key=lambda row:(row[0],row[1]))
        if not rows:return
        _,kind,obj,iid=rows[0]
        if kind=="condition":self._remove_lightning_charge_condition(obj,iid,"CAP_REPLACEMENT")
        else:self._remove_lightning_charge_zone(obj,"CAP_REPLACEMENT")
        self._synchronize_lightning_charge_resource(lee)

    def _remove_lightning_charge_condition(self,target:ActorState,instance_id:str,reason:str) -> None:
        if self._remove_condition_instance(target, instance_id, "resource:lee_jia.lightning_charge", actor_id=LEE,
                                           payload={"instance_id":instance_id,"reason":reason}):
            self._synchronize_lightning_charge_resource(self.state.actors[LEE])

    def _remove_lightning_charge_zone(self,zone:ZoneState,reason:str) -> None:
        if zone.active:
            zone.active=False
            self._append_event("ZONE_REMOVED","resource:lee_jia.lightning_charge",actor_id=LEE,payload={"zone_id":zone.zone_id,"reason":reason})
            self._synchronize_lightning_charge_resource(self.state.actors[LEE])

    def _expire_all_lightning_charges(self,lee:ActorState) -> None:
        for _, target in self._actor_event_items():
            for iid,c in self._event_items(target.conditions):
                if c.condition_id.startswith("condition:lee_jia.lightning_charge."):
                    self._remove_lightning_charge_condition(target,iid,"START_OF_LEE_NEXT_TURN")
        for _, zone in self._event_items(self.state.zones):
            if zone.active and zone.trigger_profile.get("kind")=="CHARGE_SPACE":self._remove_lightning_charge_zone(zone,"START_OF_LEE_NEXT_TURN")
        self._synchronize_lightning_charge_resource(lee)

    def _expire_for_checkpoint(self,checkpoint:str,actor_id:str, *, nominal: bool = False) -> None:
        actor=self.state.actors[actor_id]
        if checkpoint=="START_OF_TURN" and actor_id==LEE:
            self._expire_all_lightning_charges(actor)
        if checkpoint=="START_OF_TURN" and actor_id==BAI:
            for _, zone in self._event_items(self.state.zones):
                if zone.active and zone.owner_id==BAI and zone.trigger_profile.get("kind")=="SEA_RISEN":
                    from .zones import remove
                    remove(self, zone, "START_OF_BAI_NEXT_TURN")
        # Which creature's turn start a "next turn" name waits for: SELF and TARGET wait for the
        # creature carrying the row (the holder), never the applier. SOURCE names are not here:
        # _expire_typed_for_checkpoint below already waits for the applier alone. The named-
        # character and end-of-turn names keep their legacy source-or-holder sweep.
        holder_start={"START_OF_SELF_NEXT_TURN","START_OF_TARGET_NEXT_TURN"}
        tokens={
            "START_OF_TURN":{f"START_OF_{'BAI' if actor_id==BAI else 'LEE' if actor_id==LEE else 'LING' if actor_id==LING else 'AN'}_NEXT_TURN"},
            "END_OF_TURN":{"END_OF_CURRENT_TURN","END_OF_TARGET_NEXT_TURN_OR_CONSUMED",f"END_OF_{'BAI' if actor_id==BAI else 'LEE' if actor_id==LEE else 'LING' if actor_id==LING else 'AN'}_NEXT_TURN"},
        }[checkpoint]
        def due(expires_on, source_actor_id, target_id):
            if checkpoint=="START_OF_TURN" and expires_on in holder_start:
                return target_id==actor_id
            return expires_on in tokens and (source_actor_id==actor_id or target_id==actor_id or expires_on=="END_OF_CURRENT_TURN")
        for _, target in self._actor_event_items():
            for iid,c in self._event_items(target.conditions):
                if due(c.expires_on, c.source_actor_id, target.entity_id):
                    def expire_resource():
                        if c.condition_id=="condition:ling_qi.mirror_trace_window":
                            before=target.resources.get("resource:ling_qi.mirror_trace",0);target.resources["resource:ling_qi.mirror_trace"]=0
                            self._append_event("RESOURCE_EXPIRED","resource:ling_qi.mirror_trace",actor_id=target.entity_id,payload={"before":before,"after":0})
                        if c.condition_id=="condition:bai_meizhen.moon_sea_radiance_window":
                            before=target.resources.get("resource:bai_meizhen.moon_sea_radiance",0);target.resources["resource:bai_meizhen.moon_sea_radiance"]=0
                            self._append_event("RESOURCE_EXPIRED","resource:bai_meizhen.moon_sea_radiance",actor_id=target.entity_id,payload={"before":before,"after":0})
                    self._remove_condition_instance(target, iid, SYSTEM_EXPIRATION, actor_id=actor_id,
                        payload={"instance_id":iid,"condition_id":c.condition_id,"checkpoint":checkpoint},
                        expected=c, expiring=True, before_event=expire_resource)
            for mid,m in self._event_items(target.modifiers):
                if due(m.expires_on, m.source_actor_id, target.entity_id):
                    self._remove_modifier_instance(target, mid, SYSTEM_EXPIRATION, actor_id=actor_id,
                        payload={"modifier_id":mid,"checkpoint":checkpoint}, expected=m, expiring=True)
        self._expire_typed_for_checkpoint(checkpoint, actor_id, nominal=nominal)

    def resolve_repeat_save(self, holder: ActorState, iid: str, c: Any, repeat: dict[str, Any], checkpoint: str, *,
                            extra_mode: str | None = None, roll_source: str | None = None) -> None:
        """Resolve a condition's turn- or event-triggered repeat save.

        Public delivery seam: pass the exact held instance and its original
        ability/DC, plus a descriptive trigger checkpoint. Optional extra_mode
        and roll_source let an external repeat grant apply its printed roll mode
        and identify the grant in the log. Save-bonus statuses apply to the roll
        (combat/save_adjustments.py); a success removes the exact instance.
        """
        from .save_adjustments import native_repeat_scope
        dc = int(repeat.get("dc") or 10)
        named = [c.condition_id.rsplit(':', 1)[-1].rsplit('.', 1)[-1]]
        # Serialized consequence tags belong to this exact condition's repeat,
        # not to all saves in its source action. Missing tags preserve behavior.
        tags = repeat.get('named') or []
        if not isinstance(tags, (list, tuple)) or any(not isinstance(tag, str) for tag in tags):
            raise ValueError('repeat_save.named must be a list of consequence tags')
        named = list(dict.fromkeys([*named, *tags]))
        with native_repeat_scope(self, {"holder_id": holder.entity_id, "source_definition_id": c.source_definition_id}):
            roll = self._roll_save(holder, str(repeat.get("ability") or "CON"), dc, c.source_definition_id,
                                   extra_mode=extra_mode,
                                   **({'receipt_source_id': roll_source} if roll_source else {}),
                                   roll_context={'source_actor_id': c.source_actor_id, 'named': named,
                                                 'include_stored_save_bonuses': True})
            if roll.total >= dc and iid in holder.conditions:
                payload = {"instance_id": iid, "condition_id": c.condition_id, "checkpoint": checkpoint, "repeat_save": True}
                self._remove_condition_instance(holder, iid, c.source_definition_id, actor_id=holder.entity_id,
                                                payload=payload, expected=c)

    def _expire_typed_for_checkpoint(self,checkpoint:str,actor_id:str, *, nominal: bool = False) -> None:
        """Typed abilities' expiry names whose turn it is (owner 2026-09-26). The legacy names above still end at the
        source's *or* the holder's turn, so a Grappled put on an enemy ended with the attacker's own turn and never
        reached the enemy's. START_OF_SOURCE_NEXT_TURN: the start of the applier's next turn. END_OF_HOLDER_NEXT_TURN: the
        end of the affected creature's turn. STAND_UP (Prone): it stands at the start of its turn for half its speed,
        unless its speed is 0."""
        from .effect_endings import skipped_expiry_slots
        from .damage_context import lasting
        def source_turn_over(row,holder):  # Count nominal expiry slots without counting creature turns.
            token, source_id = row.expires_on, row.source_actor_id
            return checkpoint=="END_OF_TURN" and str(token or "").startswith("END_OF_SOURCE_TURN_AT:") and source_id==actor_id and \
                self.state.actors[actor_id].turns_started + skipped_expiry_slots(holder, row)>=int(str(token).split(":")[1])
        holder_now=self.state.actors[actor_id]
        for iid,c in self._event_items(holder_now.conditions):
            if nominal or iid not in holder_now.conditions or not holder_now.active:
                continue
            if checkpoint=="START_OF_TURN" and c.data.get("burn"):  # Tianxia Burn: damage at the start of its turn
                with lasting(self, c.source_definition_id):
                    self._commit_damage(holder_now, int(c.data["burn"]), str(c.data.get("type") or "FIRE"),
                                        c.source_definition_id, c.source_actor_id, None, reaction_depth=0)
            repeat=c.data.get("repeat_save") or {}
            if repeat and {"START_OF_TURN":"start","END_OF_TURN":"end"}[checkpoint]==repeat.get("when","end") and holder_now.active:
                # "Repeats the saving throw at the end of each of its turns, ending the effect on a success."
                self.resolve_repeat_save(holder_now, iid, c, repeat, checkpoint)
        for _, target in self._actor_event_items():
            for iid,c in self._event_items(target.conditions):
                ends=(checkpoint=="START_OF_TURN" and c.expires_on=="START_OF_SOURCE_NEXT_TURN" and c.source_actor_id==actor_id) or (
                    checkpoint=="END_OF_TURN" and c.expires_on=="END_OF_HOLDER_NEXT_TURN" and target.entity_id==actor_id) or \
                    source_turn_over(c,target)
                deadline_ends = ends
                if checkpoint=="START_OF_TURN" and c.data.get("reach_ft") is not None:
                    # A grapple ends when the grappler is down or the grappled creature is out of its reach.
                    holder=self.state.actors.get(c.source_actor_id)
                    ends=ends or holder is None or not holder.active or self._distance_actor_to_actor(holder,target)>int(c.data["reach_ft"])
                if ends:
                    self._remove_condition_instance(target, iid, SYSTEM_EXPIRATION, actor_id=actor_id,
                        payload={"instance_id":iid,"condition_id":c.condition_id,"checkpoint":checkpoint},
                        expected=c, expiring=deadline_ends)
            for mid,m in self._event_items(target.modifiers):
                if (checkpoint=="START_OF_TURN" and m.expires_on=="START_OF_SOURCE_NEXT_TURN" and m.source_actor_id==actor_id) or (
                        checkpoint=="END_OF_TURN" and m.expires_on=="END_OF_HOLDER_NEXT_TURN" and target.entity_id==actor_id) or \
                        source_turn_over(m,target):
                    self._remove_modifier_instance(target, mid, SYSTEM_EXPIRATION, actor_id=actor_id,
                        payload={"modifier_id":mid,"checkpoint":checkpoint}, expected=m, expiring=True)
        if checkpoint == "START_OF_TURN" and not nominal:
            # Expiring restrictions affect this turn's allowance. Standing up spends
            # that refreshed allowance, after all speed modifiers have expired.
            speed = self._effective_speed(holder_now)
            from .movement_budget import turn_allowance
            holder_now.movement_remaining_ft = turn_allowance(self, holder_now, speed)
            from .posture import stand_up
            stand_up(self, holder_now)

    def _intent_error(self,code:str,explanation:str,intent:ActionIntent):
        return error(code,explanation,phase="INTENT_VALIDATION",subsystem="GATE2_ENGINE",entity_id=intent.actor_id,recommended_action="Regenerate legal candidates from the current state and select one exact candidate.",recovery=RecoveryDisposition.RETRY,details={"intent_id":intent.intent_id,"candidate_id":intent.candidate_id,"state_version":intent.state_version})

    # ------------------------------------------------------------------
    # Canonical export
    # ------------------------------------------------------------------
    def export(self) -> RuntimeExport:
        final_state=self.state.model_dump(mode="json",by_alias=True)
        event_docs=[e.model_dump(mode="json") for e in self.events]
        return RuntimeExport(
            final_state=final_state,
            events=tuple(self.events),
            rolls=tuple(self.rolls),
            canonical_state_sha256=canonical_sha256(final_state),
            canonical_event_log_sha256=canonical_sha256(event_docs),
        )
    def _update_object(self, obj, source_id: str, actor_id: str | None = None, *, payload: dict[str, Any] | None = None) -> None:
        """Evented upsert; the reducer uses the same validated complete record.

        Explicit component.map_marker=1 routes nonphysical image/decoy records
        to map_images, leaving physical-object occupancy and target consumers
        untouched. Absent opt-in retains the ordinary objects collection.
        """
        from .gate2_runtime_models import RuntimeObjectState
        from .item_uses import object_record

        # A retired (destroyed) inventory item cannot be recreated by a stale projection.
        replacement = object_record(obj, self)
        if replacement is not None:
            obj = replacement
        obj = RuntimeObjectState.model_validate(obj.model_dump(mode="json"))
        collection = self.state.map_images if (obj.component or {}).get("map_marker") == 1 else self.state.objects
        collection[obj.object_id] = obj
        self._append_event("OBJECT_UPDATED", source_id, actor_id=actor_id,
                           target_ids=(obj.object_id,), payload={**(payload or {}), "object": obj.model_dump(mode="json")})


def receipt_flags(engine, target, source_id, source_actor_id):
    from . import pending_damage
    packet = pending_damage.current(engine)
    if packet is None or not packet.source_flags:
        return None
    return {'source_flags': sorted(packet.source_flags)}


# --- Temporary benefit suppression, folded from APP/combat/ext/benefit_suppression.py (ENGINLIVE5).
from .cost_reductions import PREFIX as REDUCTION, resource
from .source_expressions import source_label


SUPPRESSED = "condition:typed.benefit_suppressed"
_FIELDS = {"armor_class": "AC bonus", "armor_class_vs_melee": "AC bonus against melee", "armor_class_vs_ranged": "AC bonus against ranged",
           "speed_ft": "Speed bonus", "damage_resistance": "Resistance", "damage_immunity": "Immunity", "condition_immunity": "condition immunity",
           "incoming_attack_mode": "attacks against it at Disadvantage"}
_PERMANENT = ("", None, "UNTIL_REMOVED")


def _beneficial(modifier: Any) -> bool:
    field, value = modifier.target_field, modifier.value
    if field.startswith(REDUCTION):
        return modifier.expires_on not in _PERMANENT and type(value) is int and value > 0
    if field not in _FIELDS or modifier.expires_on in _PERMANENT:
        return False
    if field.startswith("armor_class") or field == "speed_ft":
        return isinstance(value, int) and value > 0
    if field == "incoming_attack_mode":
        return str(value).upper() == "DISADVANTAGE"
    return True


def _name(modifier: Any) -> str:
    """The plain-language name of one beneficial modifier, before "from <source>"."""
    from .resource_labels import resource_name

    field, value = modifier.target_field, modifier.value
    if field.startswith(REDUCTION):
        return f"cost reduction ({value} points off {resource_name(resource(field))})"
    if field in ("damage_resistance", "damage_immunity", "condition_immunity"):
        return f"{_FIELDS[field]} {value}"
    return f"{_FIELDS[field]} +{value}" if isinstance(value, int) else _FIELDS[field]


def _made_after(engine: Any, holder: Any, key: str, since: int | None) -> bool:
    if since is None:
        return True
    return any((event.payload or {}).get("modifier_id") == key or (event.payload or {}).get("instance_id") == key
               for event in engine.events[since:] if holder.entity_id in (event.target_ids or ()))


def benefits(engine: Any, creature: Any, fields: list[str] | None = None, since: int | None = None) -> list[dict[str, str]]:
    out = []
    for key, modifier in creature.modifiers.items():
        if _beneficial(modifier) and (not fields or modifier.target_field in fields) and _made_after(engine, creature, key, since):
            name = source_label(engine, modifier.source_definition_id)
            explanation = {"damage_resistance": "halves that damage", "damage_immunity": "prevents that damage",
                           "condition_immunity": "prevents that condition", "speed_ft": "extra feet of movement"}.get(modifier.target_field)
            out.append({"id": f"modifier:{key}", "label": f"{_name(modifier)} from {name}"
                        + (f" ({explanation})" if explanation else "")})
    if not fields:
        for key, condition in creature.conditions.items():
            if condition.condition_id == "condition:typed.invisible" and condition.expires_on not in _PERMANENT and _made_after(engine, creature, key, since):
                out.append({"id": f"condition:{key}", "label": f"Invisible from {source_label(engine, condition.source_definition_id)}"})
            elif (condition.data or {}).get('temporary_benefit') == 1 and condition.expires_on not in _PERMANENT and _made_after(engine, creature, key, since):
                out.append({'id': f'condition:{key}', 'label': str(condition.data.get('label') or source_label(engine, condition.source_definition_id))})
    return out


def _take(engine: Any, holder: Any, benefit_id: str, source: str) -> tuple[str, Any] | None:
    kind, _, key = benefit_id.partition(":")
    if kind == "modifier" and key in holder.modifiers:
        model = holder.modifiers.pop(key)
        engine._append_event("MODIFIER_REMOVED", model.source_definition_id, actor_id=model.source_actor_id, target_ids=(holder.entity_id,),
                             payload={"modifier_id": key, "reason": "SUPPRESSED", "by": source})
        return "modifier", model
    if kind == "condition" and key in holder.conditions:
        model = holder.conditions[key]
        if not engine._remove_condition_instance(holder, key, source, actor_id=model.source_actor_id,
                payload={"condition_id": model.condition_id, "instance_id": key, "reason": "SUPPRESSED"}, expected=model):
            return None
        return "condition", model
    return None


def cancel(engine: Any, holder: Any, benefit_id: str, source: str) -> bool:
    return _take(engine, holder, benefit_id, source) is not None


def consume_suppressed_conditions(engine: Any, holder: Any, condition_id: str) -> int:
    """Consume matching stored conditions; the caller owns their trigger semantics."""
    consumed = 0
    for held in list(holder.conditions.values()):
        if held.condition_id != SUPPRESSED:
            continue
        data = held.data or {}
        model = data.get("model") or {}
        if data.get("kind") != "condition" or not isinstance(model, dict) or model.get("condition_id") != condition_id:
            continue
        consumed += int(cancel(engine, holder, "condition:" + held.instance_id, held.source_definition_id))
    return consumed


def suppress(engine: Any, owner: Any, holder: Any, benefit_id: str, until: str, source: str, repeat: dict[str, Any] | None = None,
             label: str = "", *, bindings: list[dict[str, str]] | None = None) -> bool:
    from .effect_endings import lifetime

    model = holder.modifiers.get(benefit_id.partition(":")[2]) or holder.conditions.get(benefit_id.partition(":")[2])
    if model is None:
        return False
    clock = lifetime(engine, holder, model)
    taken = _take(engine, holder, benefit_id, source)
    if taken is None:
        return False
    kind, model = taken
    engine._apply_condition(holder, SUPPRESSED, source, owner.entity_id, expires_on="UNTIL_REMOVED",
                            data={"label": label or "A benefit is suppressed", "kind": kind, "model": model.model_dump(mode="json"),
                                  "lifetime": clock, "until": until, "owner_turn": int(owner.turns_started),
                                  "holder_turn": int(holder.turns_started), **({"repeat_save": dict(repeat)} if repeat else {}),
                                  **({"bindings": bindings} if bindings else {})})
    return True


def _give_back(engine: Any, holder: Any, key: str, condition: Any, reason: str,
               clock: dict[str, Any] | None = None) -> None:
    from .effect_endings import restore, saved_lifetime

    if not engine._remove_condition_instance(holder, key, "system:benefit_suppression",
            payload={"condition_id": SUPPRESSED, "instance_id": key, "reason": reason}, expected=condition):
        return
    data = condition.data or {}
    if data.get("kind") == "component":
        from .effect_endings import alive
        model = data.get("model") or {}
        parent = holder.conditions.get(model.get("instance_id"))
        if parent is not None and alive(engine, saved_lifetime(holder, condition)):
            _set_component(engine, holder, parent, str(model["path"]), model["value"], condition.source_definition_id)
        return
    restore(engine, holder, data.get("model") or {},
            clock if clock is not None else saved_lifetime(holder, condition),
            modifier=data.get("kind") == "modifier")
    if data.get("kind") == "condition":
        restored = holder.conditions.get((data.get("model") or {}).get("instance_id"))
        if restored is not None and (restored.data or {}).get("reaction_suppression_restore") is not None:
            engine._update_condition_data(holder, restored,
                {**restored.data, "reaction_suppression_restore": _unspent_reaction(holder, restored)}, condition.source_definition_id)
            holder.reaction_available = False


def binding_live(engine: Any, binding: dict[str, str]) -> bool:
    """Whether an exact condition instance still holds a source suppression."""
    actor = engine.state.actors.get(binding["actor"])
    return actor is not None and binding["instance"] in actor.conditions


def suppress_sources(engine: Any, owner: Any, producer: Any, binding: Any, matches: Any,
                     source: str, label: str) -> None:
    """Suspend a producer's ongoing contributions while ``binding`` exists.

    Shared by system suppressors (Hollow Field). ``matches(source_id)`` selects
    provenance, not the recipient: effects on allies are suspended too, while
    another caster's copy is untouched. Captured lifetimes continue to pass.
    Multiple bindings share one snapshot and restoration waits for all of them.
    Areas use area_safety's same binding contract.
    """
    from . import area_safety

    ref = {"actor": producer.entity_id, "instance": binding.instance_id}
    for zone in list(engine.state.zones.values()):
        if not zone.active or zone.owner_id != producer.entity_id or not matches(zone.source_definition_id):
            continue
        held = next((row for row in area_safety.records(zone) if row.get("bindings")), None)
        if held is not None:
            if ref not in held["bindings"]:
                area_safety.add_binding(engine, zone, held, ref)
        else:
            area_safety.suppress(engine, owner, zone, "UNTIL_REMOVED", source, bindings=[ref])
    for holder in list(engine.state.actors.values()):
        for marker in list(holder.conditions.values()):
            data = marker.data or {}
            model = data.get("model") or {}
            if (marker.condition_id == SUPPRESSED and data.get("until") == "binding"
                    and model.get("source_actor_id") == producer.entity_id
                    and matches(str(model.get("source_definition_id") or ""))
                    and ref not in data.get("bindings", [])):
                engine._update_condition_data(holder, marker,
                    {**data, "bindings": [*data.get("bindings", []), ref]}, source)
        for kind, rows in (("condition", holder.conditions), ("modifier", holder.modifiers)):
            for key, model in list(rows.items()):
                if (model.source_actor_id == producer.entity_id
                        and matches(model.source_definition_id)
                        and not (kind == "condition" and model.condition_id == SUPPRESSED)):
                    suppress(engine, owner, holder, f"{kind}:{key}", "binding", source,
                             label=label, bindings=[ref])


def binding_restores(engine: Any, event_type: str, kwargs: dict[str, Any]) -> None:
    """Release captured effects only after their last exact binding ends."""
    if event_type != "CONDITION_REMOVED":
        return
    for holder, key, marker in _rows(engine):
        data = marker.data or {}
        if data.get("until") == "binding" and not any(binding_live(engine, ref) for ref in data.get("bindings", [])):
            _give_back(engine, holder, key, marker, "SUPPRESSION_ENDED")


def _unspent_reaction(holder: Any, excluded: Any) -> bool:
    """An active denial may hold an unspent Reaction even while availability is false.

    The restored row's saved bit belongs to its old suppression, not the current
    Reaction. Only the holder and other live denials can supply the new bit.
    """
    return bool(holder.reaction_available or any(
        held is not excluded and (held.data or {}).get("reaction_suppression_restore")
        for held in holder.conditions.values()))


def _set_component(engine: Any, holder: Any, parent: Any, path: str, value: Any, source: str) -> None:
    import copy
    data = copy.deepcopy(parent.data or {})
    node = data
    keys = path.split(".")
    for key in keys[:-1]:
        node = node.setdefault(key, {})
    if value is None:
        node.pop(keys[-1], None)
    else:
        node[keys[-1]] = value
    previous = parent.model_copy(deep=True) if path == "rule.no_reactions" else None
    if path == "rule.no_reactions":
        if value:
            data["reaction_suppression_restore"] = _unspent_reaction(holder, parent)
        else:
            # A suppressed field no longer owns a withheld Reaction. Reconcile
            # from its old snapshot, then discard the bit so later parent removal
            # cannot refund a Reaction spent during the suppression window.
            data.pop("reaction_suppression_restore", None)
    engine._update_condition_data(holder, parent, data, source)
    if path == "rule.no_reactions":
        if value:
            holder.reaction_available = False
        else:
            engine._reconcile_reaction_after_condition_removal(holder, [previous])


def suppress_component(engine: Any, owner: Any, holder: Any, instance_id: str, path: str,
                       until: str, source: str, label: str = "") -> bool:
    """Suppress exactly one field without removing its composite parent or companions.

    Reuses the ordinary suppression clock and marker. Absent fields are inert;
    restoration never creates an expired/replaced parent or overwrites siblings.
    """
    import copy
    from .effect_endings import lifetime
    parent = holder.conditions.get(instance_id)
    node = parent.data if parent is not None else {}
    for key in path.split("."):
        node = node.get(key) if isinstance(node, dict) else None
    if node is None:
        return False
    clock, value = lifetime(engine, holder, parent), copy.deepcopy(node)
    _set_component(engine, holder, parent, path, None, source)
    engine._apply_condition(holder, SUPPRESSED, source, owner.entity_id, expires_on="UNTIL_REMOVED",
                            data={"label": label or "One penalty is suppressed", "kind": "component",
                                  "model": {"instance_id": instance_id, "path": path, "value": value},
                                  "lifetime": clock, "until": until, "owner_turn": int(owner.turns_started),
                                  "holder_turn": int(holder.turns_started)})
    return True


def _rows(engine: Any) -> list[tuple[Any, str, Any]]:
    return [(holder, key, c) for holder in engine.state.actors.values() for key, c in list(holder.conditions.items()) if c.condition_id == SUPPRESSED]


def turn_restores(engine: Any, actor: Any) -> None:
    for holder, key, condition in _rows(engine):
        data = condition.data or {}
        if (data.get("until") == "owner_turn" and condition.source_actor_id == actor.entity_id) or \
                (data.get("until") == "holder_turn" and holder.entity_id == actor.entity_id):
            _give_back(engine, holder, key, condition, "DURATION_ENDED")


def turn_end_restores(engine: Any, actor: Any, *, nominal: bool = False) -> None:
    """"until the end of the holder's next turn": the holder's NEXT turn, not the one in progress when the effect was
    applied. ``holder_turn`` records how many turns the holder had already taken, so the row comes back at the end of
    the first turn after that -- which is the target's next turn whether the effect was applied before or after it."""
    from .effect_endings import custom_turn_due
    for holder, key, condition in _rows(engine):
        data = condition.data or {}
        if data.get("until") != "holder_turn_end" or holder.entity_id != actor.entity_id:
            continue
        if custom_turn_due(actor, int(data.get("holder_turn") or 0) + 1, holder.turn_flags, key, nominal=nominal):
            _give_back(engine, holder, key, condition, "DURATION_ENDED")


def nominal_benefits(engine: Any, actor: Any, checkpoint: str) -> None:
    if checkpoint == "START_OF_TURN":
        turn_restores(engine, actor)
    else:
        turn_end_restores(engine, actor, nominal=True)
    # Erode-denied discounts last only as long as their original modifier.
    from .effect_endings import alive, saved_lifetime
    for holder, key, condition in _rows(engine):
        if (condition.data or {}).get("until") != "benefit_lifetime":
            continue
        # saved_lifetime consumes the skipped-slot/expired flags. Reuse this exact
        # snapshot for both the expiry decision and restoration, or a skipped source
        # turn can make an expired benefit appear live on the second read.
        clock = saved_lifetime(holder, condition)
        if not alive(engine, clock):
            _give_back(engine, holder, key, condition, "DURATION_ENDED", clock=clock)


def repeat_saves(engine: Any, actor: Any) -> None:
    for holder, key, condition in _rows(engine):
        rule = (condition.data or {}).get("repeat_save")
        if holder is not actor or not rule or not holder.active:
            continue
        roll = engine._roll_save(holder, str(rule["ability"]).upper(), int(rule["dc"]), condition.source_definition_id)
        if roll is not None and roll.total >= int(rule["dc"]):
            _give_back(engine, holder, key, condition, "SAVE_SUCCEEDED")


def concentration_restores(engine: Any, event_type: str, kwargs: dict[str, Any]) -> None:
    if event_type != "CONCENTRATION_ENDED":
        return
    """Activation-specific: with two copies of the same technique (one current, one held), only the rows the ended
    copy made come back (combat/concentration.py copies/owner_copy/made_at, as Space Prison does). A single copy,
    or an ending without started_sequence, restores every row of that technique as before."""
    from .concentration import copies, made_at, owner_copy

    event = kwargs.get("originating_event")
    source = kwargs.get("source_definition_id") or getattr(event, "source_definition_id", "")
    owner = engine.state.actors.get(kwargs.get("actor_id"))
    started = (kwargs.get("payload") or {}).get("started_sequence")
    starts = copies(owner, source, started) if owner is not None and started is not None else []
    for holder, key, condition in _rows(engine):
        if (condition.data or {}).get("until") == "concentration" and condition.source_actor_id == kwargs.get("actor_id") \
                and condition.source_definition_id == source:
            if len(starts) > 1 and owner_copy(made_at(key, condition), starts) != int(started):
                continue  # another, still-active copy of this technique made it
            _give_back(engine, holder, key, condition, "CONCENTRATION_ENDED")


# --- Summon lifetime expiry, folded from APP/combat/ext/summon_lifetime.py (ENGINLIVE5).
#: The one lifetime word combat/rules/summons.json may put in a source, and the reason the creature
#: leaves with its summoner. An absent or different value is inert: the creature keeps whatever
#: lifetime its own printed text already gives it.
ENDS_WITH_SUMMONER = 'ends_with_summoner'


def expire_summons(engine, actor, *, checkpoint=None):
    """No deadline in the saved summon record means no new behavior or event."""
    from .effect_endings import stored_token_due
    from .summons import dismiss
    for creature in tuple(engine.state.actors.values()):
        record = creature.summon
        if (record and creature.active and record.get('status') == 'present'
                and record.get('expires_on') and stored_token_due(engine, record['expires_on'], creature.turn_flags,
                    'summon_lifetime', actor=actor if checkpoint else None, checkpoint=checkpoint)):
            dismiss(engine, creature, 'DURATION_ENDED',
                    log=f"{creature.display_name}'s {record.get('duration_text', 'duration')} is up; it disappears.")


def nominal_summons(engine, actor, checkpoint):
    expire_summons(engine, actor, checkpoint=checkpoint)


def _summoner_out_of_the_fight(engine, record) -> bool:
    """True when the fighter this creature was printed to obey has been defeated: gone from the
    fight with no Hit Points left.  Unconscious at 0 Hit Points is not that -- that fighter has not
    left, so its creatures have not lost their summoner.  A missing or creature owner answers False.
    This reads the fight, never the rules, so a fight saved before any lifetime policy existed (its
    summon records carry an ``owner`` but no ``lifetime``) answers False through the policy check in
    ``dismiss_orphans`` and every old summon stays exactly where it was."""
    owner = engine.state.actors.get(record.get('owner') or '')
    if owner is None or owner.summon is not None:
        return False  # a missing or creature owner is not a defeated summoner
    return not owner.active and owner.primary_combatant and owner.current_hp <= 0


def dismiss_orphans(engine, actor):
    """A creature whose own printed lifetime says it ends with its summoner leaves the map when that
    summoner falls.  Every other creature is untouched: a record with no ``lifetime`` (which includes
    every fight saved before this rule) and a source that never asked for it both do nothing here,
    so a living summoner, a trained beast, a timed ritual and an old save are all left as they are."""
    from .summons import dismiss
    for creature in tuple(engine.state.actors.values()):
        record = creature.summon
        if (record and creature.active and record.get('status') == 'present'
                and record.get('lifetime') == ENDS_WITH_SUMMONER and _summoner_out_of_the_fight(engine, record)):
            owner = engine.state.actors[record['owner']]
            dismiss(engine, creature, 'OWNER_DEFEATED',
                    log=f"{creature.display_name} leaves the map: {owner.display_name}, who called it here, "
                        f"is out of the fight.")
