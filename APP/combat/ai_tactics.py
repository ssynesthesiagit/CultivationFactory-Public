"""What a computer-played fighter knows of itself before it chooses, and what it leaves alone.

owned_profile(engine, actor) reads the acting creature's own sheet and what it perceives; the decision context carries
only the result, and combat/ai_worth.py says from it what each legal move is worth. The restraint half below keeps free
settings, friendly reactions and walks that lead nowhere from being repeated.
"""
from __future__ import annotations

from collections import Counter
from typing import Any, Callable, NamedTuple

from .relation_models import is_foe, opposed
from .gate4_models import ComponentScore
from .relations import relation, ENEMY, ALLY
from .gate2_grid import SquareGrid
from .gate2_runtime_models import CandidateKind, Position
from .read_queries import invariant_query, shared_query
from .knowledge_policy import enabled, roster
from .rider_value import EXPECTED_HARM, FULL_SHELTER, LASTING_KINDS, STAYS, _level_eligible, damage_against, estimate_rider_utility, sheltered, stays
from .settings_service import is_setting_action
from .lighting import darkness_maker
from .action_text import way_out
from .event_filters import technique, techniques_used
from .condition_requirements import condition_present
from .typed_executor import mark_condition_id, rules, slug
from .carry import weapon_allowed
from .weapon_delivery import holds_taken, weapon_identity
from .roll_modifiers import standing
from . import beats, concentration, creature_attachment, field_pickups, many_bodies, mark_limits, sideways_fall, stuck
from .d20_rewrite import only_die
from .damage_allocation import stood_by
from .effect_rows import walk_effects
from .typed_amounts import average_amount, formula_value


def _creates_darkness(engine, actor, action):
    """Whether an owned ability makes Darkness, answered by the light model's darkness_maker (spec §9)."""
    return bool((darkness_maker(engine, actor, action) or {}).get("creates_darkness"))


def boost(info, strike):
    """What an edge for this turn adds to the strike after it, as a part of that strike."""
    if hit := info.get("on_hit"):
        return hit[1] / strike["damage"] if strike.get("origin") in hit[0] else 0
    if roll := info.get("roll"):
        return .3 if roll == "save" and strike.get("save") or roll == "attack" and strike.get("attack_bonus") is not None else 0
    if extra := info.get("extra"):
        return extra[0] / strike["damage"] if set(extra[1]).intersection(strike.get("elements", ())) else 0
    return .3


def _ends_this_turn(row):
    duration = row.get("duration")
    return (duration.get("kind") if isinstance(duration, dict) else duration) == "until_end_of_turn"


def _spent_soon(row):
    """It is gone with this turn or with the next roll: it belongs before a strike."""
    return _ends_this_turn(row) or (row.get("roll_target") or {}).get("next")


def _effects(rows):
    """Every effect row, nested ones included. A nested key holds a list of effect rows; a bare value such as the
    end_effect's own `on_success: "suppress"` is a setting, not a row, so it is not descended into. What a button
    ("bearer_action") does is weighed when its bearer may press it."""
    for row in rows:
        if not isinstance(row, dict):
            continue
        yield row
        if row.get("type") == "bearer_action":
            continue
        for key in ("on_hit", "effects", "on_fail", "on_success"):
            nested = row.get(key)
            if isinstance(nested, list):
                yield from _effects(nested)


def _leaves(actor, effects):
    """{condition id: the mark's row or None}: what these rows leave standing on whom they are aimed at."""
    names = {}
    for row in effects:
        if row.get("applies_to") not in ("self", "ally", "allies"):
            if row["type"] == "mark" and row.get("mark"):
                names[mark_condition_id(row["mark"], actor.entity_id)] = row
            elif row["type"] in ("condition", "ongoing") and row.get("condition"):
                names[f"condition:typed.{str(row['condition']).lower()}"] = None
            elif row["type"] == "state" and row.get("applies_to"):
                names["condition:typed.state." + slug(str(row["name"]))] = None
    return names


def _bears(engine, actor, foe, leaves, numbers):
    """Whether all of that stands on this foe already and nothing of it can go deeper."""
    held = {c.condition_id: c for c in engine.state.actors[foe.entity_id].conditions.values()} if leaves else {}
    return bool(leaves) and all(
        key in held and int(held[key].data.get("count") or 1) >= (
            mark_limits.most(engine, actor, foe, mark, numbers) if mark else
            (rules()["conditions"].get(key.removeprefix("condition:typed.")) or {}).get("deepens", [[1]])[-1][0])
        for key, mark in leaves.items())


def _before(engine, actor, other):
    """Who has a turn after this fighter's and before the other's."""
    order = engine.state.initiative_order
    mine = order.index(actor.entity_id)
    order = [*order[mine + 1:], *order[:mine]]
    return order[:order.index(other)]


def _ground_harm(actor, triggers, typed, waking=()):
    """What an area does to whoever starts its turn there or walks in, by the states its maker has or is about to take."""
    from .factory_compiler import _expected_damage

    def now(rows):
        for row in rows:
            if row.get("type") == "if_state" and row.get("applies_to") == "self":
                held = any(name in waking or condition_present(actor, "condition:typed.state." + name) for name in row["names"])
                yield from now(row.get("effects" if held else "otherwise") or ())
            else:
                yield row
    return sum(_expected_damage(list(now(row["effects"])), typed["numbers"]) for row in triggers or () if {"start", "enter"} & set(row["on"]))


def _spared(engine, actor, triggers, foes):
    """The enemies an area's harm is not for where they stand: it only meets creatures in some state ("is")."""
    from .event_filters import _in_state
    return {foe.entity_id for foe in foes if all(
        row.get("is") and not _in_state(engine, actor, engine.state.actors[foe.entity_id], row["is"]) for row in triggers if row.get("effects"))}


def _own_states(typed):
    return {row["name"] for row in typed.get("effects") or () if row["type"] == "state" and row.get("applies_to") == "self" and "name" in row}


def _laid_harm(engine, actor, source, typed, foes):
    """The harm of the area an action lays, now and once the actor's other actions have woken the rest of it, and which enemies
    already stand in the actor's own one or are spared by it."""
    from .ai_worth import NEXT_TURN
    from .zones import actor_inside_zone
    triggers = (typed.get("zone_spec") or {}).get("triggers")
    if not triggers:
        return None
    later = set().union(*(_own_states(engine.action_catalog[key].parameters.get("typed") or {}) for key in actor.action_ids if key in engine.action_catalog))
    harm = (1 - NEXT_TURN) * _ground_harm(actor, triggers, typed) + NEXT_TURN * _ground_harm(actor, triggers, typed, later)
    spared = _spared(engine, actor, triggers, foes)
    return harm and [harm, [foe.entity_id for foe in foes if foe.entity_id in spared or any(
        zone.active and (zone.owner_id, zone.source_definition_id) == (actor.entity_id, source)
        and actor_inside_zone(engine, engine.state.actors[foe.entity_id], zone) for zone in engine.state.zones.values())]]


def _woken_harm(engine, actor, typed, foes):
    """The harm a state taken on wakes in an area of the actor's that already stands, and the enemies inside; or that of the lines
    between the areas an action lays."""
    from .zones import actor_inside_zone, places
    if (typed.get("zone_spec") or {}).get("along"):
        from .joined_areas import best_ends
        ends = next(row["zone_spec"] for row in typed["effects"] if (row.get("zone_spec") or {}).get("joins"))
        under = best_ends(engine, actor, typed["zone_spec"]["along"], ends["joins"]["feet"], list(places(engine, actor, ends)[1].values()),
                          [engine.state.actors[foe.entity_id] for foe in foes], ends["count"])[1]
        return [_ground_harm(actor, typed["zone_spec"]["triggers"], typed), sorted(under - _spared(engine, actor, typed["zone_spec"]["triggers"], foes))]
    waking = _own_states(typed)
    for zone in engine.state.zones.values() if waking else ():
        if zone.active and zone.owner_id == actor.entity_id:
            triggers = zone.trigger_profile.get("triggers")
            harm = _ground_harm(actor, triggers, typed, waking) - _ground_harm(actor, triggers, typed)
            if harm > 0:
                return [harm, [foe.entity_id for foe in foes if actor_inside_zone(engine, engine.state.actors[foe.entity_id], zone)]]
    return None


def _moved_harm(engine, actor, typed, foes, aimed):
    """What moving one of the actor's areas that hurts whoever stands in it would change: its harm, the enemies inside now, and those
    inside then, by the creature it is moved onto (None: wherever most of them stand). Last, whom its lines go over on the way."""
    from .gate2_engine import _best_destination, area_destinations, areas_meant, covered_from
    row = next((row for row in typed.get("effects") or () if row["type"] == "move_typed_area"), None)
    if row and row.get("sweeps"):
        from .joined_areas import best_sweep
        from .zones import owned
        light = next(iter(owned(engine, actor, row["sweeps"])), None)
        spared = light and _spared(engine, actor, light.trigger_profile["triggers"], foes)
        swept = light and best_sweep(engine, actor, row, [engine.state.actors[foe.entity_id] for foe in foes if foe.entity_id not in spared])[2]
        return [_ground_harm(actor, light.trigger_profile["triggers"], {"numbers": light.trigger_profile["numbers"]}), [], {}, swept] if swept else None
    zone = next(iter(areas_meant(engine, actor, row)), None) if row else None
    harm = zone and _ground_harm(actor, zone.trigger_profile.get("triggers"), typed)
    if not harm:
        return None

    def under(cells):
        return [foe.entity_id for foe in foes if cells & set(engine._actor_cells(foe))]
    if row.get("beside") == "center":
        then = {key: under(covered_from(engine, zone, engine.state.actors[key].position)) for key in aimed}
    else:
        best = _best_destination(engine, actor, zone, area_destinations(engine, zone, int(row.get("distance_ft") or 0))[0])
        then = {None: under(covered_from(engine, zone, best)) if best else []}
    return [harm, under({(cell.x, cell.y) for cell in zone.affected_cells}), then]


def _coming(engine, actor, typed, foes):
    """What an area does when its maker's next turn starts, and to whom it does not."""
    from .factory_compiler import _expected_damage
    triggers = [row for row in typed["zone_spec"].get("triggers") or () if "owner_start" in row["on"]]
    harm = sum(_expected_damage(row["effects"], typed["numbers"]) for row in triggers)
    return harm and [harm, [], sorted(_spared(engine, actor, triggers, foes))]


def _bursts(engine, actor):
    """What the actor's actions do to whoever stands in an area of its own, by the ability that lays it or by its name."""
    from .factory_compiler import _expected_damage
    found = {}
    for key in actor.action_ids:
        action = engine.action_catalog.get(key)
        typed = action.parameters.get("typed") or {} if action else {}
        for row in typed.get("effects") or ():
            if row["type"] == "each_area" and row.get("occupants") in ("enemy", "any") and (harm := _expected_damage(row["effects"], typed["numbers"])):
                found[row.get("area_source") or row["area"].lower()] = [harm, [list(pair) for pair in action.costs]]
    return found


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


def _picks_enemies(row):
    """An effect that finds the creatures it strikes by itself, whomever its ability is aimed at."""
    if not isinstance(row, dict):
        return False
    if row.get("type") == "each_area":
        return row.get("occupants") in ("enemy", "any")
    if row.get("type") == "granted_weapon_attack":  # its own blow at whomever it reaches
        return not row.keys() & {"at", "by", "commanded", "summon", "instead"}
    return row.get("type") == "extra_targets" and row.get("who") != "ally" and (
        row.get("who") == "hostile" or any(e.get("type") in _AGAINST for e in _effects(row.get("effects") or [])))


def _inside_own(engine, actor, row, bodies):
    """Who of them stands in the areas of the actor's own that an "each_area" row reaches."""
    from .effect_kinds import own_areas
    from .event_filters import touches

    areas = own_areas(engine, actor, row)
    return [body.entity_id for body in bodies if touches(engine, engine.state.actors[body.entity_id], areas, row.get("beside_ft", 0))]


def _found(engine, actor, action, rows, foes):
    """The enemies such rows would strike from here, nearest first: all of them, or the nearest one where the row counts them."""
    from .extra_targets import ASKS, feet_from_user, fits

    found = {}
    for row in rows:
        if row["type"] == "maturing_mark":
            found.update(dict.fromkeys(foe.entity_id for foe in foes if _distance(actor.position, foe.position) <= row["radius"]))
            continue
        if row["type"] == "granted_weapon_attack":
            from .effect_kinds import _weapon_targets
            reached = {other.entity_id for _, other in _weapon_targets(engine, actor, melee=bool(row.get("melee")), unarmed=row.get("unarmed") or False).values()}
            found.update(dict.fromkeys(sorted((foe.entity_id for foe in foes if foe.entity_id in reached),
                                              key=lambda key: _distance(actor.position, engine.state.actors[key].position))[:1]))
            continue
        if row.get("occupants"):
            found.update(dict.fromkeys(_inside_own(engine, actor, row, foes)))
            continue
        if row.get("from") and row.get("to") == row["from"] and row["from"][0].startswith("mark:"):
            # A line joining marks has zero search radius. Use the same best aim as the choice.
            from .extra_targets import _aimed_shape
            from .typed_executor import Context

            bodies = [engine.state.actors[foe.entity_id] for foe in foes]
            inside, _ = _aimed_shape(Context(engine, actor, action, None, {}, []), row, actor, preview=bodies)
            found.update(dict.fromkeys(foe.entity_id for foe in foes if inside(foe.position)))
            continue
        feet = feet_from_user(engine, actor, action, row)
        near = sorted((_distance(actor.position, foe.position), foe.entity_id) for foe in foes if fits(engine, actor, engine.state.actors[foe.entity_id], row))
        within = [foe for away, foe in near if (away <= feet if feet else ASKS & row.keys())]
        found.update(dict.fromkeys(within if row.get("count") == "any" else within[:1]))
    return list(found)


def _takes(engine, actor, row, numbers):
    """What such a row does to one whom it strikes: a granted attack is made with the creature's own weapon."""
    from .factory_compiler import _expected_damage
    from .weapon_delivery import own_strike

    if row["type"] != "granted_weapon_attack":
        return _expected_damage(row.get("effects") or [], numbers)
    return int(own_strike(engine, actor, "weapon").parameters["expected_damage"]) + _expected_damage(row.get("on_hit") or [], numbers)


def _own_blow(engine, one):
    """One more blow with its own weapon, to a creature that fights with it: nothing to one whose free arts hit harder."""
    from .weapon_delivery import own_strike

    arts = (action.parameters.get("expected_damage") or 0 for action in map(engine.action_catalog.get, one.action_ids)
            if action and not action.costs and action.target_kind == "HOSTILE_ENTITY" and not (action.parameters.get("typed") or {}).get("weapon"))
    strike = own_strike(engine, one, "weapon")  # none: a body without a blow of its own
    return blow if strike and (blow := int(strike.parameters["expected_damage"])) >= max(arts, default=0) else 0


def _reached(engine, actor, action, rows, foes, aimed):
    """Whom these rows would take in as well, for each foe it can be aimed at."""
    from .extra_targets import _chain, _pick
    from .typed_executor import Context

    pool = [engine.state.actors[foe.entity_id] for foe in foes]
    return {first.entity_id: [other.entity_id for row in rows for other in (_chain if row.get("chain") else _pick)(
        Context(engine, actor, action, None, action.parameters["typed"], [first], first), row, preview=pool)] for first in pool if first.entity_id in aimed}


def _jumps(engine, actor, action, rows, foes, aimed):
    """Damage to other known enemies, measured from the foe aimed at: 0 to those it only hinders."""
    from .factory_compiler import _expected_damage, _other_targets
    from .rider_value import estimate_rider_utility

    numbers, found = action.parameters["typed"]["numbers"], {}
    for row in rows:
        if _other_targets(row, numbers):
            damage = _expected_damage(row.get("effects") or [], numbers)
            if damage or estimate_rider_utility({"effects": row.get("effects") or [], "numbers": numbers}, target_kind="HOSTILE_ENTITY"):
                for first, others in _reached(engine, actor, action, [row], foes, aimed).items():
                    hurt = found.setdefault(first, {})
                    hurt.update({other: hurt.get(other, 0) + damage for other in others})
    return found


def _one_hostile(value):
    """Scoring-only recipient projection for one perceived hostile in an area.

    Reuses rider_value's supported semantics; never alters execution, counts
    allies as hostile, or claims an unobserved area contains a creature.
    """
    if isinstance(value, list):
        return [found for row in value for found in (_one_hostile(row["effects"]) if _picks_enemies(row) and "effects" in row else [_one_hostile(row)])]
    if isinstance(value, dict):
        return {key: ("target" if key == "applies_to" and item in
                      ("creatures_in_area", "other_creatures_in_area", "enemies_in_area", "chosen_enemies_in_area") else _one_hostile(item))
                for key, item in value.items()}
    return value


def _on_the_ground(actor, action):
    """Where the weapon lies that this action would pick up again."""
    spot = next((c.data["dropped_at"] for c in actor.conditions.values() if c.data.get("dropped_at")
                 and c.data.get("disables_action") == action.parameters.get("requires_disabled_action")), None)
    return {"lies_at": Position(x=spot["x"], y=spot["y"], z=spot.get("z", 0))} if spot else {}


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
    from .action_legality import action_vetoed
    if action_vetoed(engine, actor, action):
        return False
    params = action.parameters
    required = params.get("requires_condition")
    absent = params.get("requires_absent_condition")
    flags = [*params.get("requires_turn_flags", ())]
    if params.get("requires_turn_flag"):
        flags.append(params["requires_turn_flag"])
    held = params.get("requires_held_weapon")
    if held and not holds_taken(engine, actor, held):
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


_AGAINST = frozenset({"attack", "save", "damage", "forced_movement"})  # what is done against the creature it is aimed at
# Effect rows that actually deliver damage. A compiled row may carry an
# expected_damage price for the planner without striking at all (Pick up the
# disarmed weapon is priced at the weapon's damage), so the damage number alone
# cannot decide whether a row is an attack.
STRIKE_KINDS = frozenset({"attack", "save", "damage",
                          "extra_damage", "half_damage", "arc_damage"})
# A plug-in damaging action whose handler delivers damage through its own effect
# kind (not in STRIKE_KINDS) declares that fact on its compiled parameters with
# delivers_strike=True. Recovery and utility rows never declare it, so a priced
# recovery row stays non-attack, while every custom attack keeps its real reach.


def _works_against(rows):
    """Whether it goes against whoever it is aimed at: it strikes or forces a save, or puts something hindering on it."""
    from .condition_tone import hurts, rule_for

    aimed = [row for row in rows if row.get("applies_to") in {None, "target"}]
    done = _effects(row for row in rows if row.get("type") != "on_event" and row.get("who") != "hostile")
    return any(row.get("type") in _AGAINST for row in aimed) or any(
        row.get("harmful") or row.get("type") == "condition" and row.get("applies_to") in {None, "target"}
        and hurts(rule_for(str(row.get("condition")), row.get("condition_data"))) for row in done)


def _position_key(position):
    return f"{position.x},{position.y},{position.z}"


def _soul_moves(engine, actor, foes, candidates):
    """What each move changes for the chase, measured against the current square."""
    from . import souls
    flying = souls.soul(actor)
    targets = []
    for foe in foes:
        other = engine.state.actors[foe.entity_id]
        if flying:
            if souls.can_hunt(engine, other, actor):
                targets.append(other)
        elif (state := souls.view(other)) and not state["holder"] and souls.can_hunt(engine, actor, other):
            targets.append(other)
    if not targets:
        return {}

    def place(who):
        distance = min(engine._distance_actor_to_actor(who, foe) for foe in targets)
        if flying:
            safe = not any(engine._line_of_sight_actor_to_actor(foe, who) for foe in targets)
        else:
            safe = any(souls.in_reach(engine, who, foe) for foe in targets)
        return safe, distance

    here, before = place(actor)
    moved = actor.model_copy()
    moves = {}
    for move in candidates:
        if move.kind == "MOVE":
            moved.position = move.destination
            there, after = place(moved)
            moves[move.candidate_id] = [there - here, after - before]
    return {"soul_moves": moves}


def _lost_from(engine, actor, foes, candidates):
    """For every square it could walk to: the foes it knows the place of now and would lose there (behind a wall, or deafened by the dark)."""
    if not foes or not (actor.action_available or actor.bonus_action_available):
        return {}
    from .read_queries import read_frame
    from .target_knowledge import can_see, located
    from .zones import current_inside_grants
    result = {}
    there = actor.model_copy()  # one stand-in for every square: what does not depend on the place is asked once
    with read_frame(engine):
        for spot in {_position_key(c.destination): c.destination for c in candidates if c.kind == "MOVE" and c.destination}.values():
            there.position = spot
            lost = [foe for foe in foes if not can_see(engine, there, foe)]
            if lost and not any(row.get("muffles") for _zone, row in current_inside_grants(engine, there).values()):
                lost = [foe for foe in lost if not located(engine, there, foe)]
            if lost:
                result[_position_key(spot)] = [foe.entity_id for foe in lost]
    return result


def _flank_positions(engine, actor, known_actors, foes, candidates, own_frame):
    """Project native flanking outcomes without exposing hidden actors to scorers."""
    from .flanking import flanking_squares
    from .read_queries import read_frame

    # A projected copy can be a remembered or position-only figure. Neither
    # gives the planner a live flank partner's conditions or senses.
    live = engine.state.actors
    personal = {a.entity_id for a in own_frame.creatures if a.mode == "DIRECT"} if own_frame is not None else None

    def known_live(a):
        if personal is not None and a.entity_id not in personal:
            return False
        current = live.get(a.entity_id)
        if current is a:
            return True
        # A reloaded read frame can hold a detached copy of every actor.
        # Confirm the same disclosure that actors_for used before accepting
        # an exact copy. A position-only or stale record is never sufficient.
        if current is None or current != a:
            return False
        from .target_knowledge import knowledge
        sight = knowledge(engine, actor, current)
        return bool(sight and sight.mode == "DIRECT" and not sight.position_only)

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
        for target in sorted(targets, key=lambda a: a.entity_id):
            for square in flanking_squares(engine, actor, target, positions.values(), allies=partners):
                result.setdefault(_position_key(square), []).append(target.entity_id)
    return result


def _modifier_limit(engine, actor, typed, effects):
    """Project the owner's remaining uses of an optional rider, without spending it."""
    modifier = (typed.get("modifier") or {}).get("id") if isinstance(typed.get("modifier"), dict) else None
    if not modifier or not typed.get("variant_of"):
        return {}
    effect = next((e for e in effects if e.get("modifier_once") == modifier), None)
    if not effect:
        return {}
    from .effect_eligibility import condition_rules, modifier_gate, modifier_key, once_gate
    remaining = 0
    if not modifier_gate(engine, actor, effect):
        remaining = 1
        if (not once_gate(engine, actor, modifier_key(effect), effect["modifier_once_period"])
                and any(modifier in (row.get("used_twice") or ()) for row in condition_rules(actor))):
            remaining += 1
    result = {"rider_limit": [modifier, remaining], "plain": typed["variant_of"]}
    if effect.get("type") == "disadvantage" and (effect.get("roll_target") or {}).get("kind") == "concentration":
        result["break_focus"] = True
    if effect.get("type") == "ignore_resistance":
        result["pierces"] = True
    return result


def _spending_and_style(action, typed, effects, actor):
    """Own-sheet facts for sequencing, without searching display names or effect prose."""
    details = {}
    grip = action.parameters.get("equipment_grip")
    if grip and grip["held"] and action.economy.value == "NONE" and not action.costs:
        details["draw"] = grip["weapon"]
    if typed.get("weapon"):
        if typed["weapon"].get("attack_delivery") == "ranged":
            details["ranged"] = True
        elif typed["weapon"].get("attack_delivery") == "melee":
            details["melee"] = True
        if typed.get("opens"):
            details["opens"] = list(typed["opens"])
        if typed.get("pair_role") == "answer" and typed.get("uses"):
            details["uses"] = list(typed["uses"])
        if typed.get("thrown_equipment") and typed.get("long_range_ft") and typed.get("option_of"):
            details["throws"] = typed["option_of"]
            if typed["thrown_equipment"].get("returning_inscription"):
                details["returning"] = True
    if isinstance(typed.get("aspect"), str):
        details["aspect"] = typed["aspect"]
    if action.target_kind in {"OBJECT", "SELF", "ALLY_OR_SELF", "ALLY", "CELL"}:
        details["aim"] = action.target_kind
    area = typed.get("area") or {}
    if isinstance(area, dict) and area:
        size = action.radius_ft or area.get("size_ft")
        if isinstance(size, int) and size > 0:
            details["area"] = {
                "size": size, "shape": area.get("shape"), "centred": bool(area.get("centered_on_self")),
                "safe": area.get("harmful_recipients") == "hostile",
                "exclude_self": bool(area.get("exclude_self")),
            }
    if typed.get("long_range_ft") and isinstance(typed.get("range_ft"), int):
        details["normal"] = typed["range_ft"]
        details["ranged"] = True
    if action.economy.value == "NONE":
        details["free"] = True
    # Some powers strike at departure, at arrival, or jump to bystanders
    # around the first recipient. Keep the order and the printed bounds.
    arrived = False
    for row in typed.get("effects") or ():
        if not isinstance(row, dict):
            continue
        if row.get("type") == "teleport":
            arrived = True
        if (not _picks_enemies(row) or row.get("who") != "hostile"
                or row.get("requires_state") or row.get("requires_mark") or row.get("beside_the_way")):
            continue
        if not any(e.get("type") == "damage" for e in _effects(row.get("effects", ()))):
            continue
        if action.target_kind == "HOSTILE_ENTITY":
            anchor = "target"
            feet = row.get("within_ft_of_first")
            cl = (typed.get("numbers") or {}).get("cl", 1)
            for low, high, value in row.get("within_ft_of_first_by_cl", ()):
                if low <= cl <= high:
                    feet = value
            if feet is None and row.get("range_from_user") is False:
                feet = row.get("range_ft")
        elif action.target_kind == "SELF":
            anchor = "end" if arrived else "start"
            feet = row.get("range_ft")
        else:
            continue
        count = row.get("count", 1)
        if count == "pb":
            count = (typed.get("numbers") or {}).get("pb", 1)
        if isinstance(feet, int) and feet > 0 and (isinstance(count, int) or count == "any"):
            details.setdefault("pulses", []).append([anchor, feet, count])
    for effect in effects:
        kind = effect.get("type")
        if kind == "by_parity" and effect.get("of") == "hp" and effect.get("applies_to") == "self":
            for gift in effect["odd" if actor.current_hp % 2 else "even"]:
                if gift["type"] in ("healing", "temp_hp"):
                    details[gift["type"]] = average_amount(gift, typed["numbers"])
        if kind == "damage" and (effect.get("current_hp") or effect.get("hp_remainder")):
            details["hp_damage"] = effect.get("hp_remainder", 0)
        if kind == "if_target_state" and effect.get("states") == ["temp_hp"] and effect.get("otherwise"):
            from .factory_compiler import _expected_damage
            details["unshielded_damage"] = _expected_damage(effect["otherwise"], typed["numbers"])
        if kind == "rider_damage_state" and effect.get("dealt_melee_hit") and effect.get("applies_to") == "self":
            from .factory_compiler import _expected_damage
            details["next_melee"] = _expected_damage(effect["dealt_melee_hit"], typed["numbers"])
        if kind == "maturing_mark" and "field_round_mark" not in actor.turn_flags:  # a second one would end the first
            from .factory_compiler import _expected_damage
            details["delayed_damage"] = _expected_damage(effect["stages"][1:2], typed["numbers"])
        # A timer on an enemy is worth a future hit, never an immediate finishing blow.
        if kind in ("state", "rider_damage_state") and (effect.get("to_chosen_target") or action.target_kind == "HOSTILE_ENTITY" and effect.get("applies_to") == "target"):
            if later := effect.get("own_turn_start") or effect.get("on_expire"):
                from .factory_compiler import _expected_damage
                details["delayed_damage"] = details.get("delayed_damage", 0) + _expected_damage(later, typed["numbers"])
        if kind == "ongoing" and effect.get("turn_start_effects") and action.target_kind != "SELF" and effect.get("applies_to") != "self":
            from .factory_compiler import _expected_damage  # what gnaws at it from turn to turn; whichever it picks costs it about as much as what hurts it most
            details["delayed_damage"] = details.get("delayed_damage", 0) + int(stays(effect) * _expected_damage([row for tick in effect["turn_start_effects"] for row in (
                max((option["effects"] for option in tick["options"]), key=lambda rows: _expected_damage(rows, typed["numbers"])) if tick.get("chooser") == "target" else (tick,))], typed["numbers"]))
        if kind == "damage_reduction" and effect.get("next"):
            amount = average_amount(effect, typed["numbers"])
            limited = effect.get("damage_types") or effect.get("ranged_only") or effect.get("melee_only")
            details["held_guard"] = amount / 2 if limited else amount
        if kind == "granted_weapon_attack" and effect.get("instead"):
            from .factory_compiler import _expected_damage
            details["lends"] = _expected_damage(effect["instead"], typed["numbers"])
        if kind == "on_event" and effect.get("by") == "self" and effect.get("event") in ("own_hit", "damaged", "turn_end"):
            from .factory_compiler import _expected_damage  # while it lasts its own blows hurt more, or its own turns hurt it
            own = effect["event"] == "turn_end"
            rows = [{**row, "applies_to": "target"} for row in effect["effects"] if (row.get("applies_to") == "self") == own]
            details["turn_costs" if own else "turn_harm"] = details.get("turn_costs" if own else "turn_harm", 0) + _expected_damage(rows, typed["numbers"])
        if kind == "hp_cost" and effect.get("applies_to") != "owner":
            details["own_life"] = (actor.current_hp + 1) // 2 if effect.get("half_current") else average_amount(effect, typed["numbers"])
        if (kind == "extra_targets" and effect.get("who") == "any" and effect.get("choose") is False
                and effect.get("count") == "any" and effect.get("within_ft_of_first")):
            from .factory_compiler import _expected_damage
            damage = _expected_damage(effect["effects"], typed["numbers"])
            if damage:
                details.setdefault("blasts", []).append((effect["within_ft_of_first"], damage))
        if kind == "attack" and effect.get("attack_kind") in {"cultivation_ranged", "ranged", "ranged_weapon", "weapon_ranged"}:
            details["ranged"] = True
        if kind == "attack" and effect.get("attack_kind") in {"cultivation_melee", "melee", "unarmed", "weapon_melee", "melee weapon"}:
            details["melee"] = True
        if kind == "save" and isinstance(effect.get("ability"), str):
            details.setdefault("save", effect["ability"])
        if (kind == "creature_bar" and effect.get("applies_to") == "self"
                and isinstance(effect.get("bar"), dict) and effect["bar"].get("attack") == "any"
                and (effect.get("bar") or {}).get("saves")):
            details["bars_offence"] = True
        if (effect.get("rule") or (effect.get("condition_data") or {}).get("rule") or {}).get("harms_nobody") and effect.get("applies_to") == "self" and action.economy.value == "ACTION":
            details["bars_offence"] = True
        if kind == "state" and effect.get("rule", {}).get("full_healing"):
            details["full_healing"] = effect["rule"]["full_healing"]
        if kind == "state" and effect.get("applies_to") == "self" and {"no_attacks", "bars_damage_types"} <= (effect.get("rule") or {}).keys():
            details["bars_offence"] = True
        if kind == "state" and effect.get("rule", {}).get("fatal_expiry"):
            details["fatal_expiry"] = effect["rule"]
        if kind == "end_effect" and effect.get("applies_to") == "self":
            removes = effect.get("conditions") or ()
            if any(held.data.get("returns_to") and held.condition_id.removeprefix("condition:typed.") in removes
                   for held in actor.conditions.values()):
                details["return_to_body"] = True
        if kind == "teleport" and effect.get("applies_to") == "self":
            details["teleport"] = True
        if kind == "half_damage":
            details["half"] = True
        if kind == "attack" and effect.get("attack_kind") in {"weapon", "unarmed", "natural", "ranged_weapon"}:
            details["physical"] = True
        if effect.get("event") == "own_hit" and effect.get("of") and action.target_kind == "SELF":
            from .factory_compiler import _expected_damage
            details["on_hit"] = [effect["of"], _expected_damage(effect["effects"], typed["numbers"])]
        if effect.get("roll_target") and _spent_soon(effect):
            theirs, rolled = effect.get("applies_to") == "target", effect["roll_target"]["kind"]
            details["roll"] = {(False, "attack", "advantage"): "attack", (True, "incoming_attack", "advantage"): "attack",
                               (True, "save", "disadvantage"): "save"}.get((theirs, rolled, kind), "no strike")
        if kind == "extra_damage" and effect.get("deferred") and _ends_this_turn(effect):
            details["extra"] = [average_amount(effect, typed["numbers"]), effect.get("damage_types", [])]
        if kind == "attack" and isinstance(effect.get("count"), int):
            details["strikes"] = max(details.get("strikes", 1), effect["count"])
        if kind == "damage" and effect.get("damage_types"):
            details["elements"] = list(dict.fromkeys((*details.get("elements", ()), *effect["damage_types"])))
        if kind == "path_passive" and effect.get("kind") == "reach_bonus":
            details["extend"] = True
        if effect.get("applies_to") != "self":
            continue
        if kind == "movement":
            feet = effect.get("distance_ft")
            if feet == "speed" or isinstance(feet, int) and feet > 0:
                details["stride"] = actor.speed_ft if feet == "speed" else feet
            if effect.get("no_opportunity_attacks"):
                details["disengages"] = True
        if kind == "condition" and effect.get("condition") == "prone":
            details["kneel"] = True
    return details


def _exposed_bodies(engine, actor):
    """Only personally visible bodies that transfer damage to an enemy, and an enemy's vessel with somebody inside.

    The body is on the board. Never project the travelling spirit's identity,
    location, health, duration, or private reaction options.
    """
    from .object_interaction import bound
    from .senses import perceives_object
    from .typed_executor import RETURN

    vessels = {held.data.get("container") for other in engine.state.actors.values() for held in other.conditions.values()
               if held.condition_id == RETURN}
    result = {}
    for obj in getattr(engine.state, "objects", {}).values():
        record = not obj.destroyed and bound(obj) or {}
        if not (record.get("shares_hp") or obj.object_id in vessels) or not perceives_object(engine, actor, obj):
            continue
        owner = engine.state.actors.get(record.get("owner"))
        if owner is not None and relation(engine, actor, owner) == ENEMY:
            result[obj.object_id] = [obj.position.x, obj.position.y, obj.position.z]
    return result


def _search_chance(engine, actor, missing, typed, effects, info):
    """Estimate coverage of personal sightings using the senses this action grants."""
    from . import senses
    from .space import position

    kinds = senses.rules()["kinds"]
    grants = [(name, feet) for e in effects if e.get("applies_to") == "self"
              for name, feet in (e.get("rule") or {}).get("senses", {}).items()]
    grants.extend((e["sense"], senses._range(e, typed["numbers"]["cl"])) for e in effects
                  if e.get("type") == "gain_sense" and e.get("applies_to") != "ally")

    def covers(point, name, feet):
        kind = kinds[name]
        if _distance(actor.position, point) > feet:
            return False
        return kind.get("pinpoints") or kind.get("sees_hidden") and (
            "walls" in kind["through"] or engine.grid.line_of_sight(actor.position, position(point)))

    if grants:
        if any(covers(a.position, name, feet) for a in missing for name, feet in grants):
            return .5
        # Close first, while the action to exploit a short-lived sense is still available.
        return 0. if actor.movement_remaining_ft else .25
    if info.get("area") and missing:
        # A sweep already ruled out these remembered squares. Walk before spending an area on them.
        live = senses.of(engine, actor, unrestricted_only=True)
        if all(any(covers(a.position, name, row["range_ft"]) for name, row in live.items()) for a in missing):
            return 0.
    return .5 if any(_distance(actor.position, a.position) <= max(30, info["range"]) for a in missing) else .25


def _remembered_guesses(engine, actor, known_actors, own_frame):
    from .senses import perceives_cell

    # Check the actual last sighting in this observer's frame. The team
    # roster may place the same creature in a different square. Consulting
    # that square can change the answer after saving and restoring a fight.
    if own_frame is not None:
        return sorted(a.entity_id for a in own_frame.creatures
                      if a.mode == "LAST_OBSERVED" and a.relation == ENEMY
                      and not perceives_cell(engine, actor, Position(x=a.position[0], y=a.position[1], z=a.position[2])))
    return sorted(a.entity_id for a in known_actors if a.active and relation(engine, actor, a) == ENEMY
                  and not perceives_cell(engine, actor, a.position))


def long_rest(row):
    return "long rest" in str(row.get("use_limit")).lower().replace("_", " ")


def _crossings(engine, actor, foes, candidates):
    """Only buy passage if a walk through the creature opens a new destination."""
    from . import creature_passage, motion, movement_costs, posture, voluntary_movement
    stops = {c.destination for c in candidates if c.kind == "MOVE"}
    budget = actor.movement_remaining_ft // engine._drag_multiplier(actor)
    for foe in foes:
        if _distance(actor.position, foe.position) + 5 > budget or not engine._effective_speed(actor):
            continue
        occupied, ends, slow, _ = creature_passage.geometry(engine, actor, observed=True)
        through = set(engine._actor_cells(foe))
        paths = engine.grid.reachable(actor.position, movement_ft=budget, footprint=engine._walking_footprint(actor),
            occupied_cells=occupied - through, end_blocked_cells=ends | through,
            difficult_cells=engine._hostile_difficult_cells(actor) | slow | (set() if motion.ignores_difficult(engine, actor) else through),
            extra_step_cost_ft=movement_costs.surcharge(engine, actor), extra_step_multiplier=posture.walking_extra(engine, actor),
            edge_surcharge=movement_costs.walk_edge_surcharge(engine, actor), edge_allowed=voluntary_movement.edge_predicate(engine, actor))
        if any(p not in stops and foe.position in path for p, (path, _) in paths.items()):
            yield foe.entity_id


def _strike_aims(engine, actor, move, hit, foes, known):
    """Use the ordinary placement preview at known enemies in reach."""
    from .area_safety import preview
    from .recipients import allowed
    for foe in foes:
        if engine._distance_actor_to_actor(actor, foe) > max(5, hit["range"]):  # into the next space it steps
            continue
        if "area" not in hit:
            if "finds" in hit or allowed(engine, actor, foe, move):
                yield {foe.entity_id: hit["damage"]}
            continue
        centred = hit["area"]["centred"]
        if not centred and not engine.grid.line_of_sight(actor.position, foe.position):
            continue
        _, facts, _ = preview(engine, actor, move, actor.position if centred else foe.position, actors=known, foes_only=True)
        caught = facts.get("hostile_damage_by_id") or {f.entity_id: 0 for f in foes if f.entity_id in facts.get("creatures_in_area", ())}
        if caught and not facts.get("unavoidable_allies_in_area"):
            yield caught
            if len(caught) == len(foes):
                break
        if centred:
            break


def _followups(engine, actor, actions, offered, locked, foes, known):
    """Match a preparation to attacks requiring the state it grants its user."""
    from .typed_executor import slug, duration_round_count, duration_turn
    from .mythic import _body_of
    # A turn of ordinary attacks already includes the passive minimum on its first hit.
    body = _body_of(engine, actor)
    floor = body["dice"]["count"] * (body["dice"]["sides"] + 1) // 2 if body else 0
    for key in offered & actions.keys():
        action = engine.action_catalog[key]
        typed = action.parameters.get("typed") or {}
        effects = typed.get("effects") or ()
        options = [option for e in effects if e.get("type") == "choose_effects" for option in e.get("options") or ()]
        for row in _effects([*effects, *options]):
            ended = "not " + str(row.get("condition")).removeprefix("state.")
            if row.get("type") == "remove_condition" and row.get("applies_to") == "self" and ended in locked:  # it frees them for one more use
                actions[key].setdefault("strike_floor", floor)
                actions[key]["other_benefits"] = False
                for aid in locked[ended]:
                    actions[key].setdefault("unlocks", {})[aid] = (2, 0, list(_strike_aims(engine, actor, engine.action_catalog[aid], actions[aid], foes, known)))
            if row.get("type") != "state" or row.get("applies_to", "self") != "self":
                continue
            name = slug(row.get("name") or action.display_name)
            if name not in locked:
                continue
            duration = row.get("duration") or typed.get("duration")
            clock = duration if isinstance(duration, dict) else {"kind": duration}
            kind = clock["kind"]
            turns = duration_round_count(kind, clock.get("amount"), typed.get("numbers"))
            if turn := duration_turn(kind):
                turns = 1 + (turn[0] == "end")
            elif kind == "until_end_of_turn":
                turns = 1
            rule = (row.get("rule") or {}).get(name, {})
            loss = actor.maximum_hp // rule["break_divisor"] if "break_divisor" in rule else 0
            actions[key]["absorption"] = rule.get("hp", 0)
            actions[key]["strike_floor"] = floor
            actions[key]["other_benefits"] = any(e["type"] in LASTING_KINDS - {"state", "choose_effects"} for e in effects)
            for aid in locked[name]:
                aims = list(_strike_aims(engine, actor, engine.action_catalog[aid], actions[aid], foes, known))
                actions[key].setdefault("unlocks", {})[aid] = (turns, loss, aims)


def _laid(engine, actor, effects, payouts, numbers):
    """What the marks an art lays will pay out later, and the harm they do as they grow; the computer buys as many as it can."""
    bought = next((min(e["maximum"], actor.resources.get(e["resource_id"], 0)) for e in effects if e["type"] == "spend_pool_scaled" and e.get("maximum")), 0)
    return sum(formula_value(e.get("count") or 1, {**numbers, "pool_spent": bought})[0] * payouts[e["mark"].lower()][0] + (payouts[e["mark"].lower()][1] or 0) / 2
               for e in effects if e["type"] == "mark" and e["mark"].lower() in payouts)


def _paid_in_marks(typed, mark, held):
    """The harm of an art that takes every one of these marks from its target and deals dice for each."""
    from .factory_compiler import _expected_damage
    from .resource_costs import per_unit_rows
    numbers = typed["numbers"]
    return _expected_damage([row for e in typed["effects"] for row in (per_unit_rows(e, held, numbers) if e.get("mark") == mark and "per_unit" in e else [e])], numbers)


def _mark_payouts(engine, actor, aids):
    """What a mark is worth in harm, what a hit each turn adds to its bearer's wounds and what an own art that takes them all deals,
    and the harm that comes with every further one: {mark: (paid, grows)}."""
    from .factory_compiler import _expected_damage
    from .resource_costs import per_unit_rows
    pays, grows = Counter(), {}
    for row in engine.typed_passive_rows.get(actor.entity_id, ()):
        if row.get("event") in ("own_hit", "hit") and row.get("once") == "turn" and str(row.get("subject")).startswith("marked "):
            pays[row["subject"][7:].lower()] += STAYS * _expected_damage(row["effects"], row["numbers"])
    for aid in aids & engine.action_catalog.keys():
        typed = engine.action_catalog[aid].parameters.get("typed") or {}
        rows = [*_effects(typed.get("effects") or ())]
        for row in [*rows, *_effects(later for state in rows if state["type"] == "state" for later in state.get("on_expire") or ())]:
            if row["type"] == "spend_mark" and row.get("all") is True and "per_unit" in row:
                one, two = (_expected_damage(per_unit_rows(row, held, typed["numbers"]), typed["numbers"]) for held in (1, 2))
                pays[row["mark"].lower()] += two - one
            elif row["type"] == "on_event" and row["event"] == "turn_start":
                grows.update({e["mark"].lower(): _expected_damage(row["effects"], typed["numbers"]) for e in row["effects"] if e["type"] == "mark"})
    return {mark: (paid, grows.get(mark)) for mark, paid in pays.items()}


def _barred(engine, who, rule, known):
    """How much of its next turn a rule takes from a creature, by what anybody can see: what it holds and how far off its enemies are."""
    if (rule.get("attacks_against") or {}).get("state") in ("more hp", "fewer hp"):  # whom the blows favour: those with less life, or with more
        others = [foe for foe in known if foe.active and is_foe(engine, who, foe)]
        weaker = sum((foe.current_hp < who.current_hp) - (foe.current_hp > who.current_hp) for foe in others) / max(1, len(others))
        return .4 * weaker * (1 if (rule["attacks_against"]["state"] == "more hp") == (rule["attacks_against"]["mode"] == "ADVANTAGE") else -1)
    from .event_filters import weapons_in_hand
    armed = weapons_in_hand(engine, who)
    shoots = any((weapon.range_ft or 0) > 10 for weapon in armed)
    far = min((_distance(who.position, foe.position) for foe in known if foe.active and is_foe(engine, who, foe)), default=0)
    nowhere = rule.get("farther_ft", 0) + far > 120 or "step_extra_ft" in rule and not shoots and far > 5 + engine._effective_speed(who) * 5 / (5 + rule["step_extra_ft"])
    return max(.5 if rule.get("no_attacks") == ("weapon" if armed else "body") or nowhere and far > 5 else 0, .5 if "target_within_ft" in rule and shoots and far > rule["target_within_ft"] else 0,
               .5 if "speed_at_most" in rule and not shoots and far > rule["speed_at_most"] + 5 else 0, .4 if rule.get("no_cp_spend") else 0)


def owned_profile(engine, actor, known_actors=(), candidates=(), *, own_frame=None):
    """Own-sheet and current cover receipt, using only the projected known roster."""
    from .gate2_engine import ac_now
    from .living_sources import harms_nobody, sole_foe
    from .summons import commandable
    from creation.menus import finds
    from .event_filters import _in_state
    from .stealth import foes as enemies, veil
    from .target_knowledge import can_see, located, needs_sight
    foes = [a for a in known_actors if a.active and relation(engine, actor, a) == ENEMY
            and located(engine, actor, engine.state.actors[a.entity_id])]
    missing = [a for a in own_frame.creatures if a.relation == ENEMY and a.mode == "LAST_OBSERVED"] if own_frame else []
    from .event_filters import _bled
    under_fire = not foes and _bled(engine, actor, actor)
    guesses = [] if foes else _remembered_guesses(engine, actor, known_actors, own_frame)
    reported = [a.entity_id for a in missing if engine.events[a.observed_sequence - 1].event_type == "TARGETS_OBSERVED"
                and not any(e.actor_id == actor.entity_id and e.event_type == "INTENT_ACCEPTED"
                            for e in engine.events[a.observed_sequence:])]
    nearest = min(foes, key=lambda a: (_distance(actor.position, a.position), a.entity_id), default=None)
    # Cover is a geometric estimate, not knowledge of an opponent's hidden weapon list.
    cover = engine.grid.cover_bonus(nearest.position, actor.position) if nearest else 0
    from . import loadout
    from .prepared_actions import READY, best_blow
    from .turn_uses import _offered_while_the_state_lasts
    actions, locked, opens, bursts = {}, {}, {}, _bursts(engine, actor)
    from .event_filters import _in_state, fits
    overflow = {}
    for row in engine.typed_passive_rows.get(actor.entity_id, ()):
        if row.get("event") == "turn_end" and isinstance(row.get("actor"), list):
            for test in row["actor"]:
                if isinstance(test, str) and test.startswith("above_half ") and _in_state(engine, actor, actor, row["actor"]):
                    pool = "resource:core." + test.split()[1]
                    excess = actor.resources[pool] - actor.resource_maximums[pool] // 2
                    overflow[pool] = (excess, sum(e["amount"] for e in row["effects"] if e["type"] == "hp_cost"))
    offered = {c.source_definition_id for c in candidates if c.actor_id == actor.entity_id}
    allies = {actor.entity_id, *(a.entity_id for a in known_actors if relation(engine, actor, a) == ALLY)}
    friendly = {c.source_definition_id for c in candidates if allies.intersection(c.target_ids)}
    # Augment variants the chosen loadout does not currently offer are not options.
    hidden = loadout.hidden(engine, actor)
    sources = dict.fromkeys((*actor.action_ids, *offered))
    withstood = _withstood(engine, actor, foes)
    suffered = dict.fromkeys(EXPECTED_HARM, 0) | _suffered(engine, actor, allies)
    payouts = _mark_payouts(engine, actor, sources.keys())
    judges = [(owner, row) for owner in engine.state.actors.values() if owner.active for row in engine.typed_passive_rows.get(owner.entity_id, ())
              if row["block"] == "on_event" and row["event"] == "creature_acts"]
    from .read_queries import read_frame
    with read_frame(engine):
        for aid in sources:
            if aid in hidden and aid not in offered:
                continue
            action = engine.action_catalog.get(aid)
            if action is None or action.parameters.get("inert") or action.parameters.get("player_only"):
                continue
            if "stock" in action.parameters:
                # Price the same action, bonus action or free follow-up that the live menu offers.
                from .living_sources import offer
                action = offer(engine, actor, action)
            typed = action.parameters.get("typed") or {}
            effects = [e for e in _effects(typed.get("effects") or ()) if _level_eligible(e, typed.get("numbers") or {})]
            damage = action.parameters.get("expected_damage")
            if damage is None:
                d = action.damage
                damage = (d.count * (d.sides + 1) // 2 + d.modifier) * action.attack_count if d else 0
            elif foes and action.parameters.get("gated_damage"):
                damage = max(damage_against(action, actor.entity_id, engine.state.actors[foe.entity_id]) for foe in foes)
            utility = int(action.parameters.get("rider_utility") or 0)
            kinds = {e.get("type") for e in effects}
            surer = 0
            if damage and "attack" in kinds:  # what its own rules add to every roll with this weapon
                weapon = weapon_identity(engine, aid, typed, action.parameters, owner_id=action.owner_id)
                surer = standing(engine, actor, "attack", weapon)
                damage += standing(engine, actor, "damage", weapon) * sum(int(e.get("count") or 1) for e in effects if e.get("type") == "attack")
            if gathers := next((e["summon"] for e in effects if e.get("type") == "gather"), None):  # every dice once for each body
                from .summons import in_command
                damage *= len(in_command(engine, actor, gathers))
            non_damage_zone = "zone" in kinds and _plain_zone_effects(typed)
            lies_in_wait = damage if any(e.get("trap") for e in effects) else 0
            if spread := next((e["count"] for e in effects if e.get("ask_place") and e.get("triggers") and e.get("count")), 0):
                lies_in_wait = damage * max(1, spread // 3)  # of several small areas set down at once, one in three is trodden on
            if non_damage_zone:
                damage = 0
            later = {id(row) for e in effects if e.get("type") == "on_event" for row in _effects(e["effects"])}
            conditions = [e.get("condition") or e.get("condition_id") for e in effects if e.get("type") == "condition" and id(e) not in later]
            leaves = _leaves(actor, [e for e in effects if id(e) not in later])
            # Only source-backed effect categories, never ability-name heuristics.
            control = utility
            area_control = 0
            # Aimed at nobody: it picks the enemies around by itself.
            around = [e for e in effects if _picks_enemies(e) or e["type"] == "maturing_mark" and e.get("shared")] if action.target_kind != "HOSTILE_ENTITY" else []
            if around or (damage or "save" in kinds) and (typed.get("area") or action.radius_ft):
                area_control = estimate_rider_utility(_one_hostile(typed), target_kind="HOSTILE_ENTITY",
                                                     economy=action.economy.value, source_id=typed.get("source") or action.source_definition_id)
            bite = next((e["dice"]["sides"] for e in effects if e["type"] == "damage" and (e.get("dice") or {}).get("count_formula") == "bodies_each"), 0)
            found = _found(engine, actor, action, around, foes) if around else []
            if any(e["type"] == "granted_weapon_attack" for e in around):
                damage = sum(_takes(engine, actor, e, typed["numbers"]) for e in around)
            wounds = {}
            if damage and len(rows := [e for e in typed["effects"] if e in around]) > 1:  # each row strikes its own: what every enemy would take
                for row in rows:
                    for key in _found(engine, actor, action, [row], foes):
                        wounds[key] = wounds.get(key, 0) + _takes(engine, actor, row, typed["numbers"])
            if bite:  # its bodies divide themselves among those in its own space
                damage = many_bodies.within_reach(engine, actor) * (bite + 1) / 2 / max(1, len(found))
            hit_percent = (75 if any(e.get("type") == "half_damage" for e in effects) else 50) if kinds & {"save", "contest_against"} else (65 if kinds & {"attack", "granted_weapon_attack"} or action.attack_bonus is not None else 100)
            # A defence can hurt a foe later through its aura or a trigger without striking anyone now.
            setup = action.target_kind == "SELF" and bool(
                not damage and kinds & (LASTING_KINDS | {"modifier", "weapon_buff", "buff"})
                or not around and kinds & {"ac_bonus", "resistance", "immunity", "general_flight"} and _self_only(action))
            # Recovery and utility rows (Pick up, Escape a grapple) keep their damage
            # price for scoring but must never become the turn's attack: their
            # nominal reach would plan the turn's movement and pull the fighter into
            # contact instead of using the strike it already has from here.
            strike = bool(damage) and not setup and (action.damage is not None or action.attack_bonus is not None
                                       or bool(kinds & STRIKE_KINDS)
                                       or bool(action.parameters.get("delivers_strike")))
            style = _spending_and_style(action, typed, effects, actor)
            if lies_in_wait:
                style["lies_in_wait"] = lies_in_wait
            field = (typed.get("zone_spec") or {}).get("profile") or {}
            if typed.get("ring_choice") and action.target_kind == "CELL":
                damage += 4 + 4 * min(8, 1 + typed["numbers"]["cl"] // 5)
            if field.get("key_limit") or typed.get("ring_choice") and action.target_kind == "CELL":
                style["field"] = {"radius": typed["zone_spec"]["size_ft"], "protection": field.get("protection", 0),
                                  "healing": field.get("healing_per_cp", 0), "damage": max(0, damage - 4),
                                  "control": field.get("control", 0),
                                  "overlap": [(z.center.model_dump(), z.radius_cells * 5) for z in engine.state.zones.values()
                                              if z.active and "keys" in z.trigger_profile]}
            if aid in offered:
                for effect in effects:
                    if str(effect.get("type")).startswith("ring_"):
                        from .formation_deeds import prospects
                        style.update(prospects(engine, actor, effect, [foe.entity_id for foe in foes]))
            if kinds & {"first_turn", "set_terms"}:
                from .factory_compiler import _expected_damage
                later = next(e for e in effects if e["type"] in ("first_turn", "set_terms"))
                shares = next((min(e["count"], len(foes)) for e in effects if e["type"] == "extra_targets"), 1)
                chance = .5 if later["type"] == "set_terms" else 1
                style["delayed_damage"] = _expected_damage(later["consequence"], typed["numbers"]) * shares * chance
            if action.target_kind == "HOSTILE_ENTITY" and action.economy.value == "NONE" and any(e.get("type") == "rider_step" and e.get("closer") for e in effects):
                style["leaps"] = True
            if row := next((e for e in effects if e.get("type") == "hold_technique" or e.get("type") == "cast_technique" and e.get("at") == "target" and "held_in" not in e), None):
                from .borrowed_abilities import strongest
                style["casts"] = strongest(engine, actor, row, typed["numbers"])
            if any(e.get("type") == "ability_lockout" and e.get("pick") == "seen" for e in effects):  # the worst each enemy has shown so far
                from .action_availability import expected, used
                style["shuts"] = {foe.entity_id: max((expected(engine, one) for _, one in used(engine, foe, attacks=True)), default=0) for foe in foes}
            if "settle_terms" in kinds:
                from .factory_compiler import _expected_damage
                style["debts"] = {
                    foe.entity_id: _expected_damage(terms["consequence"], typed["numbers"])
                    for foe in foes for held in engine.state.actors[foe.entity_id].conditions.values()
                    if held.source_actor_id == actor.entity_id
                    for terms in held.data.get("on_expire", ()) if terms["type"] == "settle_terms"}
            if "recall_die" in kinds:
                from .echoes import answers
                ask = next(e for e in effects if e["type"] == "recall_die")
                values = [value for _, _, value in answers(engine, actor, known_actors, ask)]
                gain = sum(values) if ask.get("every") else max(values, default=0)
                control = max(0, gain) * ask.get("uses", 1)
            if "bank_harm" in kinds:
                from .echoes import wounds as harm_of_last_turn
                store = next(e for e in effects if e["type"] == "bank_harm")
                if store.get("radius_ft"):
                    history = harm_of_last_turn(engine, store.get("previous"), known_actors)
                    style["echo"] = [(p.model_dump(), amount) for p, amount in history]
                    style["echo_limit"] = [store["radius_ft"], store["divisor"], store["cap"]]
            if kinds <= {"remove_condition", "extra_targets", "end_areas"} and any(e["type"] == "remove_condition" and e["applies_to"] == "self" and str(e.get("condition")).startswith("state.") for e in effects):
                style["too_late"] = True  # it only puts down what its user put up
            stays_on = [e for e in effects if e["type"] in LASTING_KINDS - {"extra_targets"} and "records" not in e]
            if not damage and stays_on and all(map(sheltered, stays_on)):
                met = suffered.keys() & set().union(*map(sheltered, stays_on))
                control = max(control, *(round(FULL_SHELTER * sum(suffered.get(kind, 0) for kind in sheltered(e))) for e in stays_on if e["type"] != "advantage"), 0) if met else 0
                style.update({"for_willing": True} if met else {"too_late": True})  # from what no enemy here has shown, nobody needs shelter
            if kinds & {"veil", "pass_mark", "unvisited_step"}:
                control = max(control, 3 if "veil" in kinds else 2)
            if "release_harm" in kinds:
                from .typed_executor import active
                spend = next(e for e in effects if e["type"] == "release_harm")
                stored = active(engine, actor, spend["name"])
                if stored and not spend.get("extend"):
                    charge, = stored.data["on_expire"]
                    style["scaled"] = charge["amount"] // spend.get("divisor", 1)
                    if spend.get("relocate"):
                        style["release_radius"] = spend.get("radius_ft", charge.get("radius_ft"))
            if any(e.get("type") == "open_route" and e.get("length") for e in effects):
                style["opens_walls"] = True
            if unit := action.parameters.get("per_unit"):
                style["scaled"] = actor.resources.get(unit[0], 0) * unit[1] // 2
            for effect in effects:  # blows its own creature strikes for it
                if effect["type"] == "granted_weapon_attack" and effect.get("summon"):
                    style["scaled"] = style.get("scaled", 0) + sum(int(creature.summon.get("expected_damage") or 0) for creature in commandable(engine, actor, effect["summon"]))
            if action.target_kind == "HOSTILE_ENTITY" and any(e["type"] == "granted_weapon_attack" and e.get("by") == "target" and not e.keys() & {"at", "against"} for e in effects):
                style["turns_it"] = True
            if action.parameters.get("needs_command"):
                # The compiler prices two attacks. Count a command now if free, plus half a turn for the next.
                damage *= .75 if actor.bonus_action_available and action.economy.value != "BONUS_ACTION" else .25
            for effect in effects:
                rule = effect.get("rule") or {}
                if effect.get("worth"):
                    style["worth"] = effect["worth"] if _in_state(engine, actor, actor, effect["worth"].get("while", [])) else {"tenths": 0}
                if effect["type"] == "bearer_action" and (more := sum(e["type"] == "granted_weapon_attack" and _level_eligible(e, typed["numbers"]) for e in effect["effects"])):  # its bearer strikes more often in each turn
                    style["blows"] = {one.entity_id: more * _own_blow(engine, one) for one in known_actors if relation(engine, actor, one) != ENEMY}
                if kind := rule.get("source_kind") or (effect.get("only") if effect.get("type") == "another_action" else None):
                    style["prepares_kind"] = kind
                    style["benefit"] = 1 if effect.get("only") else .5 if rule.get("drain") else .25
                if rule.get("extra_actions"):  # the best other technique it can still pay
                    price = dict(action.costs)
                    style["turn_of"] = max((int(a.parameters.get("expected_damage") or 0) for key in actor.action_ids if (a := engine.action_catalog[key]).economy.value == "ACTION"
                                            and technique(a) not in {None, *techniques_used(engine, actor)}
                                            and all(actor.resources.get(pool, 0) >= amount + price.get(pool, 0) for pool, amount in a.costs)), default=0)
                if rule.get("damage_divisor"):
                    control = max(control, 8)
                if rule.get("mistakes", {}).get("source") == "ALLY":
                    style["fools"] = True
                if rule.get("empty_turns"):  # its own turn against those its enemies will give it
                    most = next(line["most"] for e in effects if e["type"] == "bearer_action" for line in e["effects"] if line["type"] == "beat")
                    style["beats"] = min(formula_value(most, typed["numbers"])[0], .6 * sum(_distance(actor.position, foe.position) <= 30 for foe in foes))
            if around and "blinded" in conditions:
                area_control = max(area_control, 6)
            if "stock" in action.parameters:
                style["source_kind"] = "stock"
            if overflow:
                style["avoids_loss"] = sum(min(1, n / excess) * loss for k, n in action.costs
                                           if k in overflow for excess, loss in [overflow[k]])
            given = [e for e in effects if e.get("applies_to") == "target"]
            if aid in offered and action.target_kind == "HOSTILE_ENTITY":
                opens[aid] = leaves
            actions[aid] = {
                **style, "origin": typed.get("source"), "conditional": _offered_while_the_state_lasts(engine, actor, None, action) is False,
                **_modifier_limit(engine, actor, typed, effects),
                "damage": max(0, int(damage) + style.get("scaled", 0)), "attack": strike, "control": control,
                "creates_darkness": _creates_darkness(engine, actor, action),
                "area_control": area_control, "hit_percent": hit_percent,
                "ready": _own_prerequisites(engine, actor, action),
                **_on_the_ground(actor, action),
                **({"needs_sight": True} if action.target_kind not in ("SELF", "CELL") and needs_sight(action) else {}),
                "range": 0 if bite else style["area"]["size"] if style.get("area", {}).get("centred") else int(action.range_ft or action.reach_ft or 5),
                "attack_bonus": (action.attack_bonus if action.attack_bonus is not None else
                                 typed["numbers"]["attack_bonus"] + surer if "attack_bonus" in (typed.get("numbers") or {}) and kinds & {"attack", "recover_weapon"} else None),
                **({"save_dc": typed["numbers"]["save_dc"]} if "save" in style and "save" in kinds else {}),
                "costs": [list(pair) for pair in action.costs],
                "economy": action.economy.value, "setup": setup,
                "defense": action.resolution_kind == "DODGE",
                "guard": action.resolution_kind in {"DODGE", "DISENGAGE"},
                "long_rest": long_rest(typed),
                "conditions": [c for c in conditions if isinstance(c, str)],
                **({"laid": laid} if (laid := [foe.entity_id for foe in foes if _bears(engine, actor, foe, leaves, typed.get("numbers"))]) else {}),
                **({"form_outcome": form_outcome(engine, actor, form, damage, foes)} if (form := action.parameters.get("summon_form")) else {}),
                **({"commands": sum(int(creature.summon.get("expected_damage") or 0) for e in effects if e["type"] == "command_summons"
                                    for creature in commandable(engine, actor, e["group"]))} if "command_summons" in kinds else {}),
                **(stuck.outlook(engine, actor, (action.parameters.get("blessing") or {}).get("giver")) if "pull_stuck" in kinds or "pull_free" in kinds else {}),
                **(sideways_fall.outlook(engine, actor, fall) if (fall := next((e for e in effects if e["type"] == "fall_sideways"), None)) else {}),
                **({"passenger": "boards" if any(e.get("into") for e in effects) else True} if any(e.get("passenger") for e in effects) else {}),
                **({"frees": out[0], "own_life": out[1]} if (out := way_out(engine, actor, action))[0] else {}),
                **({"lets_go": not any(creature_attachment.carrier(engine, other) and actor in (other, creature_attachment.carrier(engine, other)) and other.concentration
                                       for other in engine.state.actors.values())} if "climb_out" in kinds else {}),
                **({"quiets": sum(relation(engine, actor, engine.state.actors[one]) == ALLY and engine.state.actors[one].active for one in _before(engine, actor, giver))}
                   if (giver := (action.parameters.get("blessing") or {}).get("giver")) and any((e.get("rule") or {}).get("items_suppressed") for e in effects) else {}),
                **({"cleanses": True} if any(e["type"] == "end_effect" for e in typed.get("on_payment", ()))
                   or any(e["type"] == "remove_condition" and e.get("applies_to") == "self" and c.condition_id.endswith(tuple(e.get("conditions") or [str(e["condition"])]))
                          and relation(engine, actor, engine.state.actors[c.source_actor_id]) == ENEMY
                          for e in effects for c in actor.conditions.values() if c.source_actor_id) else {}),  # it takes an enemy's work off itself
                **({"calls": True} if damage and "summon" in kinds else {}),
                **({"lands": _lands(engine, actor, aid, typed, effects, withstood)} if damage and withstood and typed else {}),
                # It mends whoever it is aimed at: never something to use on a foe.
                **({"heals": True} if not damage and any(
                    e.get("type") in {"healing", "temp_hp"} and e.get("applies_to") in {None, "target", "ally", "allies"}
                    for e in effects) else {}),
                **({"puts": _stranded(engine, foes, strand["distance_ft"])} if (strand := next((e for e in effects if e.get("strand")), None)) else {}),
                **({"lays_down": True} if any(e["type"] == "remove_condition" and e.get("applies_to") == "self" for e in effects) and harms_nobody(engine, actor) else {}),
                **({"for_willing": True} if typed.get("unwilling_save") and not any(e.get("strand") for e in effects) or not damage and given and (
                    any((e.get("rule") or {}).get("condition_immunities") for e in given) or {e["type"] for e in given} <= {"if_condition", "remove_condition", "read_creature"}) else {}),  # an Aegis, a cleansing, a look at its blood: no gain on a foe
                "non_damage_zone": non_damage_zone,
                **({"searches": True} if action.parameters.get("stealth") == "search" and any(
                    veil(engine, actor, foe, search=True) for foe in enemies(engine, actor)) else {}),
                **({"finds": found} if around else {}),
                **({"wounds": wounds} if wounds else {}),
                **({"finds_friends": swept} if damage and (swept := [one for row in around if row.get("occupants") == "any" for one in _inside_own(
                    engine, actor, row, [a for a in known_actors if a.entity_id in allies])]) else {}),
                **({"many_bodies": True} if any((e.get("rule") or {}).get("swarm") for e in effects) else {}),
                **({"harms_friend": True} if aid in friendly and action.target_kind != "SELF" and not typed.get("area") and (
                    _works_against(typed["effects"]) if effects else strike) else {}),
            }
            if laid := _laid_harm(engine, actor, aid, typed, foes):
                actions[aid]["lays"] = laid
            if typed.get("zone_spec") and (burst := bursts.get(typed["source"]) or bursts.get(action.display_name.lower()) or _coming(engine, actor, typed, foes)):
                actions[aid]["primes"] = burst
            if woken := _woken_harm(engine, actor, typed, foes):
                actions[aid]["wakes"] = woken
            if aid in offered and (moved := _moved_harm(engine, actor, typed, foes, {key for c in candidates if c.source_definition_id == aid for key in c.target_ids})):
                actions[aid]["moves_harm"] = moved
            if "soul_hunt" in kinds and effects[0]["verb"] == "imprison":
                from .target_knowledge import recent_events
                captives = {c.target_ids[0] for c in candidates if c.source_definition_id == aid}
                blows = (e for e in engine.events if e.event_type == "DAMAGE_COMMITTED" and e.actor_id in captives
                         and actor.entity_id in e.target_ids and e.payload["hp_damage"] > 0)
                actions[aid]["grudges"] = sorted({e["actor_id"] for e in recent_events(engine, actor, blows)})
            if "beat" in kinds and "beats" not in style:  # one more turn for its user, or for whoever gave it this button
                drummer = typed.get("giver") or actor.entity_id
                actions[aid]["turn_of"] = max((int(a.parameters.get("expected_damage") or 0) for a in engine.action_catalog.values()
                                               if a.owner_id == drummer and a.economy.value == "ACTION"), default=0)
                if drummer != actor.entity_id:
                    actions[aid]["friend_pays"] = (drummer, sum(average_amount(e, typed["numbers"]) for e in effects if e["type"] == "hp_cost"))
            for owner, row in judges if aid in offered else ():
                if fits(engine, owner, row, {"kind": "creature_acts", "actor": actor, "source_id": aid, "paid": dict(action.costs), "typed": typed}):
                    from .factory_compiler import _expected_damage
                    actions[aid]["judged"] = _expected_damage(row["effects"], row["numbers"])
            if "reopen_wound" in kinds:  # worth what the foe's largest fresh wound took
                from .former_states import fresh_wounds
                most = formula_value(next(e["most"] for e in effects if e["type"] == "reopen_wound"), typed["numbers"])[0]
                actions[aid]["wounds"] = {foe.entity_id: min(most, max((n for n, _ in fresh_wounds(engine, actor, engine.state.actors[foe.entity_id], aid).values()), default=0)) for foe in foes}
            store = next((e for e in effects if e["type"] == "spend_pool_scaled" and e["resource_id"].startswith("held_in_")), None)
            if store and any(e.get("formula") == "pool_spent" and e["type"] == "damage" for e in store["effects"]):  # a stored amount is dealt
                from .typed_executor import held_in
                held = min(held_in(engine, actor, store["resource_id"]), formula_value(store["maximum_formula"], typed["numbers"])[0])
                actions[aid]["wounds"] = {foe.entity_id: held for foe in foes}
            if laid := _laid(engine, actor, effects, payouts, typed.get("numbers")):
                actions[aid]["delayed_damage"] = actions[aid].get("delayed_damage", 0) + laid
            if taken := next((e["mark"] for e in effects if e["type"] == "spend_mark" and "per_unit" in e), None):  # more dice for each of its marks there
                from .mark_limits import count
                held = {foe.entity_id: count(engine, actor, engine.state.actors[foe.entity_id], taken) for foe in foes}
                actions[aid]["wounds"] = {key: int(damage) + _paid_in_marks(typed, taken, n) - _paid_in_marks(typed, taken, 0) for key, n in held.items()}
                each, further = payouts.get(taken.lower(), (0, None))
                if further is not None:  # left alone they grow, and as likely as not they are torn out before the next turn
                    actions[aid]["ripens"] = {key: further + (n + 1) * each // 2 for key, n in held.items()}
            if undo := next((e for e in effects if e["type"] == "unweave_patterns" and "per_unit" in e), None):  # its side's marks for sure, a foe's working by the check
                from .area_safety import given_up, patterns_on
                each, most = undo["per_unit"]["count"] * (undo["per_unit"]["sides"] + 1) / 2, formula_value(undo["count"], typed["numbers"])[0]
                sure = lambda item: 1 if engine.state.actors[item.source_actor_id].team_id == actor.team_id else .5
                actions[aid]["wounds"] = {foe.entity_id: int(damage + each * min(most, sum(sure(item) for _, item in patterns_on(engine, engine.state.actors[foe.entity_id])
                                                                                          if given_up(actor, engine.state.actors[item.source_actor_id], item)))) for foe in foes}
            if any(e.get("formula") == "last_dealt" for e in effects):
                from .typed_executor import last_dealt
                actions[aid]["wounds"] = {foe.entity_id: last_dealt(engine, actor) for foe in foes}
            if found := next(((e, row["rule"]) for e in effects if e["type"] == "zone" for row in e.get("inside") or () if row.get("who") == "any" and row.get("rule")), None):
                zone, rule = found
                size = (typed.get("area") or zone.get("area") or {}).get("size_ft") or 0
                actions[aid]["bars"] = sum((1 if who in foes else -1) * _barred(engine, who, rule, known_actors) for who in known_actors
                                           if who.active and who is not actor and _distance(actor.position, who.position) <= size)
            if action.target_kind == "CELL" and (ground := [e for e in effects if e["type"] == "zone"]):  # what it takes from an enemy that stands in it, and what it does there later: on that one's turn, or by its own button
                rules = [row["rule"] for e in ground for row in e.get("inside") or () if row.get("who") == "hostile" and row.get("rule")]
                laws = [{"no_attacks": "weapon"} if row.get("weapon") else {"no_cp_spend": True} for owner, row in judges
                        if owner is actor and any(f"inside {(zone.get('name') or action.display_name).lower()}" in str(row["actor"]) for zone in ground)]  # they bind its own side as well: whoever fights with nothing better than a weapon, and all who spend
                actions[aid]["hampers"] = {
                    **{foe.entity_id: max((_barred(engine, foe, rule, known_actors) for rule in rules + laws), default=0) for foe in foes},
                    **{one.entity_id: -max((_barred(engine, one, rule, known_actors) for rule in laws if "no_cp_spend" in rule or _own_blow(engine, one)), default=0)
                       for one in known_actors if one.active and one not in foes}}
                buttons = (engine.action_catalog[key] for key in sources if key.startswith(aid + "+"))
                from .factory_compiler import _expected_damage
                actions[aid]["pays_out"] = .75 * (sum(int(button.parameters.get("expected_damage") or 0) for button in buttons if any(
                    str(e.get("requires_state")).startswith("inside ") for e in button.parameters["typed"]["effects"])) + sum(
                    _expected_damage(row["effects"], typed["numbers"]) for e in ground for row in e.get("triggers") or () if row.get("effects") and row.get("who") not in ("self", "ally") and {"start", "end", "traverse"} & set(row["on"])))
            if aid in offered and effects and finds(typed["effects"]):
                chance = _search_chance(engine, actor, missing, typed, effects, actions[aid]) if missing or not foes else 0.
                actions[aid]["locate"] = chance * (.5 if "save" in kinds else 1.)
            if aid in offered and any(e.get("type") == "creature_passage" and e.get("requires_mark") for e in effects):
                actions[aid]["crossings"] = list(_crossings(engine, actor, foes, candidates))
            if aid in offered and "extra_targets" in kinds and action.target_kind == "HOSTILE_ENTITY" and (damage or control):
                aimed = {key for c in candidates if c.source_definition_id == aid for key in c.target_ids}
                if jumps := _jumps(engine, actor, action, effects, foes, aimed):
                    actions[aid]["jumps"] = jumps
                    actions[aid].pop("pulses", None)
            if aid in offered and (bleeds := next((e for e in typed.get("effects") or () if e["type"] == "on_event" and e["event"] == "damaged" and e.get("to") == "subject"
                                                   and e["effects"][0]["type"] == "extra_targets"), None)):  # hurt one of those it binds, and the others bleed too: in its own turn and in each friend's
                from .factory_compiler import _expected_damage
                bound = _reached(engine, actor, action, [e for e in typed["effects"] if e["type"] == "extra_targets" and e.get("chain")], foes, {key for c in candidates if c.source_definition_id == aid for key in c.target_ids})
                actions[aid]["jumps"] = {first: dict.fromkeys((first, *others), 0) for first, others in bound.items()}
                actions[aid]["bleeds"] = _expected_damage(bleeds["effects"][0]["effects"], typed["numbers"]) * sum(one.active and relation(engine, actor, one) != ENEMY for one in known_actors)
            if aid in offered and (row := next((e for e in effects if "between" in e), None)):
                from .extra_targets import _pick
                from .factory_compiler import _expected_damage
                from .typed_executor import Context
                hurt = _expected_damage(row["effects"], typed["numbers"])
                ends = [engine.state.actors[key] for c in candidates if c.source_definition_id == aid for key in c.target_ids]
                actions[aid]["jumps"] = {end.entity_id: {one.entity_id: hurt for one in _pick(
                    Context(engine, actor, action, None, typed, [end], end), row, preview=[engine.state.actors[a.entity_id] for a in known_actors])} for end in ends}
            if actions[aid].get("uses") and weapon_allowed(engine, actor, action) is True:
                # Both weapons are in hand. The matching lead attack still
                # has to set the turn flag before the reply can be selected.
                actions[aid]["paired"] = True
            need = action.parameters.get("requires_condition")
            if need and (strike or control and action.target_kind == "HOSTILE_ENTITY") and not condition_present(actor, need):
                for state in need.removeprefix("condition:typed.state.").split("|"):
                    locked.setdefault(state, []).append(aid)
            if damage:
                for need in action.parameters.get("needs") or ():  # barred until that state of its own begins, or with "not <state>" ends
                    if str(need).startswith("not ") == condition_present(actor, "condition:typed.state." + str(need).removeprefix("not ")):
                        locked.setdefault(need, []).append(aid)
        if locked and (foes or under_fire):
            _followups(engine, actor, actions, offered, locked, foes, known_actors)
    # Some own arts ask for a target that is held, marked or on the ground: what brings an enemy there is worth half of what the best of them
    # does beyond the best already at hand, in points of control, as against one with a life like its own.
    from .ai_worth import CONTROL, LIFE
    points = {aid: info["control"] + LIFE * min(1, info["damage"] / actor.maximum_hp) / CONTROL for aid, info in actions.items()}
    at_hand, asks = {}, {}
    for aid in offered & actions.keys():
        at_hand[actions[aid]["economy"]] = max(at_hand.get(actions[aid]["economy"], 0), points[aid])
    for aid, info in actions.items():
        needs = engine.action_catalog[aid].parameters
        need, words = needs.get("target_requires_condition") or (), needs.get("target_requires_state") or ()
        for state in [*([need] if isinstance(need, str) else need),
                      *("condition:typed." + word for line in ([words] if isinstance(words, str) else words) for word in line.split("|"))]:
            asks[state] = max(asks.get(state, 0), points[aid] - at_hand.get(info["economy"], 0))
    for aid, leaves in opens.items():
        actions[aid]["control"] += max((asks.get(state, 0) for state in leaves), default=0) / 2
    # What helps the rest of this turn or the next roll (a Feint's Advantage) belongs before a strike; what ends with the turn is worth nothing after the last.
    strikes = {info["economy"] for aid, info in actions.items() if aid in offered and info["attack"]}
    for aid, info in actions.items():
        rows = (engine.action_catalog[aid].parameters.get("typed") or {}).get("effects")
        if (info.get("on_hit") and info["on_hit"][1]) or (info["control"] and rows and all(map(_spent_soon, rows))):
            if strikes - {info["economy"]}:
                info.update({"setup": True, "this_turn": True})
            elif info.get("on_hit") or all(map(_ends_this_turn, rows)):
                info.update({"control": 0, "too_late": True})
    # A release delivers the already aimed technique, not an empty self action.
    for aid, info in actions.items():
        for row in (engine.action_catalog[aid].parameters.get("typed") or {}).get("effects") or ():
            if row.get("type") != "release_delayed" or not row.get("state"):
                continue
            for held in actor.conditions.values():
                if held.condition_id == "condition:typed.state." + row["state"] and held.source_definition_id in actions:
                    targets = [foe.entity_id for foe in foes if foe.entity_id in held.data["targets"]]
                    if targets:
                        original = actions[held.source_definition_id]
                        info.update({k: original[k] for k in ("damage", "control", "attack", "hit_percent", "attack_bonus", "save", "half", "elements") if k in original})
                        info["finds"] = targets
    from .living_sources import followups
    followups(engine, actor, actions, offered)
    active = {c.source_definition_id for c in actor.conditions.values()}
    active.update(m.source_definition_id for m in actor.modifiers.values() if not m.consumed)
    if actor.concentration and not _broken_free(engine, actor, actor.concentration.source_definition_id):
        active.add(actor.concentration.source_definition_id)
        held = actions.get(actor.concentration.source_definition_id, {})
        for aid, info in actions.items():
            ends = any(row["type"] == "end_concentration" and row.get("applies_to", "self") == "self"
                       for row in (engine.action_catalog[aid].parameters.get("typed") or {}).get("effects") or ())
            if engine.action_catalog[aid].concentration or ends:  # another takes its place, or this one lets it go
                info.update({"lost_worth": held["worth"]} if "worth" in held else {"lost_area": held["lays"]} if "lays" in held
                            else {"lost": held.get("damage") or 2 * held.get("control", 0)})
    if not foes and READY in actions:
        from .typed_reactions import can_react, _uses_reaction
        blow = best_blow(engine, actor) if can_react(engine, actor) else None
        # Other automatic answers may spend the Reaction before the foe shows itself.
        competing = any(_uses_reaction(row) and row["block"] != "opportunity"
                        for row in engine.typed_reaction_rows.get(actor.entity_id, ()))
        actions[READY].update(readied=blow[1] * (.5 if competing else 1) if blow else 0, costs=blow[2] if blow else ())
    flank_positions = _flank_positions(engine, actor, known_actors, foes, candidates, own_frame)
    bodies = _exposed_bodies(engine, actor)
    pickups = [] if actor.turn_flags.get("picked_here") else [[x, y] for _owner, _rule, x, y, _kinds in field_pickups.lying(engine, actor)]
    # What the actor can spend on defence instead of its next technique.
    from .typed_reactions import _rows, soak_dice
    guards = {}
    for row in _rows(engine, actor.entity_id, "damage_soak"):
        dice, sides = soak_dice(engine, actor, row)
        guards[row["resource_id"]] = [row["max_spend"], dice * (sides + 1) / 2]
    from .source_authority import effective_level
    levels = {key: level for key in sorted({actor.entity_id, *(a.entity_id for a in known_actors)})
              if (level := effective_level(engine, engine.state.actors[key])) != 1}
    from .formation_gates import approach
    return {**({"compass": bearing} if (bearing := approach(engine, actor)) else {}), **_soul_moves(engine, actor, foes, candidates), **({"levels": levels} if levels else {}), "map_centre": [engine.grid.width // 2, engine.grid.height // 2, 0],
            **({"under_fire": True} if under_fire else {}),
            **({"guards": guards} if guards else {}),
            **({"sole_foe": only.entity_id} if (only := sole_foe(engine, actor)) else {}),
            **({"harms_nobody": True} if harms_nobody(engine, actor) else {}),
            **({"drums": drums} if (drums := [foe.entity_id for foe in foes if beats.answers(engine, engine.state.actors[foe.entity_id], actor)]) else {}),
            **({"flank_positions": flank_positions} if flank_positions else {}),
            **({"exposed_bodies": bodies} if bodies else {}),
            **({"pickups": pickups} if pickups else {}),
            **({"instinct": True} if actor.summon else {}),
            "more_fights": getattr(engine, "more_fights", False),
            "renewing": renewing(engine, actor, strikes),
            "actions": actions, "maximums": dict(actor.resource_maximums),
            "active_sources": sorted(active), "current_cover": int(cover),
            "guesses": guesses, "reported": reported,
            "lost_from": _lost_from(engine, actor, [engine.state.actors[a.entity_id] for a in foes], candidates),
            "unseen": [a.entity_id for a in foes if not can_see(engine, actor, engine.state.actors[a.entity_id])],
            # How hurt and how well guarded a foe in sight looks: life left (none once it is down), most life, Armor Class.
            # What one blow takes of a foe made of many bodies, and how many an area takes.
            "swarms": {foe.entity_id: [who.maximum_hp / row["of"], row["area"]] for foe in (actor, *foes)
                       if (row := many_bodies.swarm_row(who := engine.state.actors[foe.entity_id]))},
            "numbers": {a.entity_id: [die, a.saving_throws] for a in (actor, *foes) if (die := only_die(a))},
            "foes": [[foe.entity_id, foe.current_hp and stood_by(engine, foe) + foe.temporary_hp, foe.maximum_hp, ac_now(engine, foe)]
                     for foe in sorted((engine.state.actors[a.entity_id] for a in foes), key=lambda a: a.entity_id)]}


def _stranded(engine, foes, feet):
    """The foes that can be set down within this distance on ground that hurts them."""
    from .paid_relocation import destinations
    from .zones import hazard_test
    return [foe.entity_id for foe in foes if (who := engine.state.actors[foe.entity_id])
            and (hurts := hazard_test(engine, who, movement_mode="teleport")) and any(map(hurts, destinations(engine, who, feet)))]


def renewing(engine, actor, strikes=True):
    """The pools that fill again by themselves each round."""
    from .typed_reactions import _rows
    return sorted({e["resource_id"] for row in _rows(engine, actor.entity_id, "on_event")
                   if not row.get("while") and (row.get("event") == "own_turn_start" or row.get("event") == "own_hit" and strikes)
                   for e in row.get("effects", ()) if e.get("type") == "gain_resource" and e.get("flat", 0) >= actor.resource_maximums.get(e["resource_id"], 1)})


def dao_note(context):
    dao = next((r for r in context.policy.role if r.startswith("Dao:")), None)
    return dao or "Dao: no Aspect profile; general combat tactics"


def choice_explanation(context, candidate, score):
    """Plain decision receipt; numeric accounting stays in structured scores."""
    best = max(score.components, key=lambda part: part.value, default=None)
    purpose = best.explanation.rstrip(".") if best and best.value > 0 else "nothing else would help now"
    return f"{dao_note(context)}. Chose {candidate.display_name}: {purpose}."


def annotate_flight(engine, candidates, actor_id, known_actors, *, budget=None):
    """The facts of flying moves, once the flier stands: whoever lies prone stands up first and plans from there."""
    actor = engine.state.actors[actor_id]
    if not actor.summon and any("standing_cost_ft" in c.metadata for c in candidates):
        return candidates
    from .flight_decision import annotate
    return annotate(engine, candidates, actor_id, known_actors, budget=budget)


def preparation_budget(context):
    """How far the squares of area abilities are looked into, never which moves are legal. Only a computer player's own
    choice is limited; None is no limit."""
    if not context.bystander and not context.tactics.get("instinct") and context.own_knowledge is not None:
        from .ai_mastermind import PLACEMENT_STEPS
        from .work_budget import WorkBudget
        return WorkBudget(PLACEMENT_STEPS)
    return None


def make_plan(context):
    """What each move of this decision is worth (combat/ai_worth.py)."""
    from .ai_worth import Worth
    return Worth(context)


def _distance(a, b):
    return SquareGrid.distance_cells(a, b) * 5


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
    extra_damage) is part of the buff too, and re-casting it while it lasts only spent the pool."""
    if getattr(action, "target_kind", "") != "SELF":
        return False
    return not any(e.get("type") in ("attack", "save") or
                   (e.get("type") in _HARMFUL and e.get("applies_to") not in (None, "self", "target", "attacker"))
                   for e in _action_effects(action))


def _has_own_attack(engine: Any, actor: Any) -> bool:
    return shared_query(engine, ("has_own_attack", actor.entity_id), lambda: _own_attack(engine, actor))


def _own_attack(engine: Any, actor: Any) -> bool:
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
    return any(other.active and opposed(other, actor) and engine._distance_actor_to_actor(actor, other) <= reach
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
        foes = tuple(other for other in roster(engine, actor) if other.active and opposed(other, actor))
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
    if _free_switch(action):
        actor.turn_flags["ai_switch:" + candidate.source_definition_id] = 1
    elif _is_free_setting(action):
        actor.turn_flags[setting_history_key(candidate)] = 1


def _free_switch(action):
    return (action and action.economy == "NONE" and action.target_kind == "SELF" and not action.costs
            and any(row.get("type") == "state" and row.get("ends")
                    for row in _effects((action.parameters.get("typed") or {}).get("effects", ()))))


def _is_free_setting(action: Any) -> bool:
    """Classify real free selections, not inert rules references, for AI history."""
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
    if actor.turn_flags.get("ai_switch:" + candidate.source_definition_id) or (
            _is_free_setting(action) and actor.turn_flags.get(setting_history_key(candidate))):
        return {"ai_repeated_setting": 1}
    return {}


# Same cliff as a repeated committed Hold (combat/gate4_controller.py `special -= 10000`): a repeat sorts below any act or End turn.
REPEATED_SETTING_PENALTY = 10000


def repeated_setting_value(context: Any, candidate: Any, option_ids: tuple[str, ...]) -> Any:
    """An already-made free selection has no new preparation value."""
    if not candidate.metadata.get("ai_repeated_setting"):
        return None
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
                other.active and opposed(other, actor) for other in roster(engine, actor))):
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

    typed = (action.parameters or {}).get("typed") or {}
    # A persistent hazard under a teammate can hurt it every turn. Instant
    # areas retain the scorer's tradeoff; delayed hazards require a safe aim.
    if typed.get('zone_spec') and int((candidate.metadata or {}).get('unavoidable_allies_in_area') or 0):
        return False
    # A different landing is not a different activation. Only whether the aim
    # catches a foe remains relevant to recasting a technique already in play.
    targets = getattr(candidate, "target_ids", ())
    catches = bool(int((candidate.metadata or {}).get("hostiles_in_area") or 0))
    key = ("ai_activation", id(actor), id(action), source, targets, catches)
    return invariant_query(engine, key, lambda: _activation_allowed(engine, actor, action, source, targets, catches),
                           refs=(actor, action))


def _broken_free(engine, actor, source):
    """Whether what it concentrates on was a hold and nobody is held: every victim has saved, and nothing of it stands."""
    typed = (getattr(engine.action_catalog.get(source), "parameters", None) or {}).get("typed") or {}
    return any(row.get("repeat_save") for e in typed.get("effects") or () if e["type"] != "on_event" for row in walk_effects([e])) and not any(
        zone.active and zone.owner_id == actor.entity_id and zone.source_definition_id == source for zone in engine.state.zones.values()) and not any(
        row.source_actor_id == actor.entity_id and concentration.of_technique(engine, row.source_definition_id, source)
        for who in engine.state.actors.values() if who is not actor for row in (*who.conditions.values(), *who.modifiers.values()))


def _activation_allowed(engine, actor, action, source, targets, catches):
    typed = (action.parameters or {}).get("typed") or {}
    technique = concentration.technique_of(engine, source)
    same = lambda other: bool(other) and concentration.technique_of(engine, str(other)) == technique  # noqa: E731
    lasts = lambda other: (((getattr(other, "parameters", None) or {}).get("typed") or {}).get("duration") or {}).get("kind")  # noqa: E731
    def again(other: Any) -> bool:
        """Made by another cast of this, not by the art whose step, pulse or order this is (Mirror-Step beside its Incarnation)."""
        return same(other) and lasts(engine.action_catalog.get(str(other), action)) == lasts(action)
    # Recipient-aware Melds already passed senses' grant/upgrade check.
    # Holding the same technique does not make a new recipient or a paid HP
    # offer redundant. Keep that admission authoritative in the AI context too.
    sources = [other for other in concentration.sources(actor) if not _broken_free(engine, actor, other)] if (typed.get("duration") or {}).get("concentration") else []
    if (action.parameters or {}).get("meld_runtime") != 2 and any(map(same, sources)):
        return False
    if sources and not concentration.free_slot(engine, actor):
        # Starting it ends one it holds: not for something that costs no more than that one did.
        held = [engine.action_catalog[other].costs for other in sources if other in engine.action_catalog]
        if held and _price(action.costs) <= min(map(_price, held)):
            return False
    if (action.parameters or {}).get("summon_group"):
        from .summons import called
        creatures = called(engine, actor, action.parameters["summon_group"])
        if creatures and all(creature.active and creature.current_hp * 2 >= creature.maximum_hp for creature in creatures):
            return False  # calling it again would only bring back the creature that already stands there
    def same_activation(zone: Any) -> bool:
        if action.parameters.get("ai_state_transition") or not same(zone.source_definition_id):
            return False
        origin = engine.action_catalog.get(zone.source_definition_id)
        # A technique may expose different operations on its persistent object.
        # Sharing its source does not make directing it another activation of
        # the action that created it. Preserve the old restraint when an older
        # saved zone has no catalogued creation action to compare.
        return origin is None or tuple(e.get("type") for e in _action_effects(origin)) == tuple(e.get("type") for e in _action_effects(action))

    zones = [z for z in getattr(engine.state, "zones", {}).values()
             if z.active and z.owner_id == actor.entity_id and same_activation(z)]
    if zones and not (typed.get("duration") or {}).get("concentration"):  # (one it no longer holds has ended, whatever it left standing)
        from .target_knowledge import actors_for
        hostiles = {(a.position.x, a.position.y) for a in actors_for(engine, actor) if a.active and opposed(a, actor)}
        catching = any((cell.x, cell.y) in hostiles for zone in zones for cell in zone.affected_cells)
        if catching or not catches:
            return False
    if _self_only(action):
        effects = _action_effects(action)
        if action.parameters.get("blessing") or effects and all(e["type"] == "end_effect" for e in effects):
            return None  # Ending an active effect, or pressing the button it gives, is not another cast of it.
        if actor.temporary_hp >= max(1, actor.maximum_hp // 10) and \
                any(e.get("type") == "temp_hp" and e.get("applies_to") in (None, "self") for e in effects):
            return False  # recast once the shell is nearly gone
        if not action.parameters.get('ai_state_transition') and (
                any(c.source_actor_id == actor.entity_id and again(c.source_definition_id) for c in actor.conditions.values()) or
                any(again(m.source_definition_id) and not m.consumed for m in actor.modifiers.values())):
            return False
    elif len(targets) == 1 and not action.parameters.get("expected_damage"):
        effects = _action_effects(action)
        subject = engine.state.actors.get(targets[0])
        if (subject is not None and not any(e.get("stacking") or e.get("type") in ("attack", "healing", "temp_hp", "spend_mark") for e in effects)
                and any(c.source_actor_id == actor.entity_id and again(c.source_definition_id) for c in subject.conditions.values())):
            return False  # what it would leave on that creature is still there
    return None


def damage_factor(profile, dealer, target):
    from .source_authority import damage_multiplier
    levels = profile.get("levels", {})
    return damage_multiplier(levels.get(dealer, 1), levels.get(target, 1))


def _withstood(engine, actor, foes):
    """The kinds of harm this fighter has seen land on a foe that does not take them like anybody else: {foe: {kind, ...}}."""
    from .target_knowledge import recent_events
    from .typed_reactions import damage_factor as taken
    ids = {foe.entity_id for foe in foes}
    landed = {(e.target_ids[0], e.payload["damage_type"]): e for e in engine.events
              if e.event_type == "DAMAGE_COMMITTED" and e.target_ids and e.target_ids[0] in ids and e.payload.get("damage_type")}
    found = {}
    for event in recent_events(engine, actor, landed.values()):
        foe, kind = event["target_ids"][0], event["payload"].get("damage_type")  # no kind: the foe hides now
        if kind and taken(engine, engine.state.actors[foe], kind, None, None) != 1:
            found.setdefault(foe, set()).add(kind)
    return found


def _suffered(engine, actor, allies):
    """What this fighter has seen others bring upon its side: {kind of harm or condition: its share of all the damage}."""
    from .target_knowledge import recent_events
    brought = (e for e in engine.events if e.event_type in ("DAMAGE_COMMITTED", "CONDITION_APPLIED")
               and e.actor_id not in allies and allies.intersection(e.target_ids))
    harm = Counter()
    for event in recent_events(engine, actor, brought):
        what = event["payload"]
        harm[str(what.get("damage_type") or what.get("condition_id")).rsplit(".", 1)[-1].lower()] += what.get("hp_damage") or 0
    return {kind: amount / (harm.total() or 1) for kind, amount in harm.items()}


def _lands(engine, actor, aid, typed, effects, withstood):
    """The share of an art's harm that reaches each foe it has seen withstand such harm; what it has not seen counts in full."""
    from .typed_executor import damage_choices
    from .typed_reactions import damage_factor as taken
    packets = []
    for effect in effects:
        if effect.get("type") not in ("damage", "extra_damage") or effect.get("applies_to") == "self":
            continue
        if effect.get("weapon_damage"):
            weapon = typed.get("weapon") or {}  # none: it takes the weapon of the strike it answers, and only then is the kind known
            if die := weapon.get("damage"):
                packets.append((weapon.get("fixed_damage", die["count"] * (die["sides"] + 1) / 2 + die["modifier"]), damage_choices(effect, weapon)))
        elif effect.get("damage_types"):
            packets.append((average_amount(effect, typed["numbers"]), [kind.upper() for kind in effect["damage_types"]]))
    whole = sum(amount for amount, _kinds in packets)
    return {foe: sum(amount * max(taken(engine, engine.state.actors[foe], kind, aid, actor.entity_id) if kind in seen else 1 for kind in kinds)
                     for amount, kinds in packets) / whole for foe, seen in withstood.items()} if whole else {}


def preferred_form(engine, owner, choices, foes, aim):
    """Price each immediate effect where it can actually reach somebody."""
    from .target_knowledge import actors_for
    friends = [a for a in actors_for(engine, owner) if a.active and a.primary_combatant and a.team_id == owner.team_id]
    def nearby(a):
        return sum(engine._distance_actor_to_actor(a, other) <= 10 for other in foes)
    def score(form, target):
        effect = form["arrival"]
        crowd = nearby(target)
        if effect.get("first_hit"):
            return 9 if target not in friends and target.current_hp * 2 < target.maximum_hp else 1
        if effect.get("carry"):
            return 10 if target in friends and nearby(target) and target.current_hp * 2 <= target.maximum_hp else -1
        if target in friends:
            return -1
        if form.get("cover"):
            return 8 if crowd > 1 and any(engine._distance_actor_to_actor(friend, target) <= 10 for friend in friends) else 2
        if effect.get("ground"):
            return 7 if any((engine.action_catalog[k].range_ft or 0) > 10 for k in target.action_ids) else 3
        if effect.get("maximum_size"):
            return 6 if crowd == 1 and target.current_hp * 2 >= target.maximum_hp else 2
        return 4 * crowd
    if not foes:
        return next(iter(choices)), aim
    _, group, target = max(((score(form, t), group, t) for group, form in choices.items() for t in [*foes, *friends]),
                           key=lambda item: item[0])
    return group, target.position


def form_outcome(engine, owner, form, damage, foes):
    from .summon_forms import bond, spec_of, dice_at
    active = bond(owner)
    operation = form["operation"]
    if operation == "independent":
        return damage * 2 + 58 * len(foes)
    if operation == "call":
        return damage * 2 + 5
    if not active:
        return 0
    spec = spec_of(active)
    if operation == "awaken":
        count, sides = dice_at(spec["burst"], active["numbers"]["cl"])
        return damage * 2 + count * (sides + 1) * .38 * len(foes)
    if operation == "change":
        departure = spec["forms"][active["departure"]]["departure"]
        gain = 3 + 2 * bool(departure) + (4 if active["stage"] < 6 else 0)
        return damage + gain
    return damage // 2 if operation == "wear" and owner.current_hp * 2 < owner.maximum_hp else 0
