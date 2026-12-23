"""Which events an ability answers, as data.

The engine publishes every event through typed_reactions.on_event as {kind, actor (who did it), subject (whom it happened
to), source_id, ...}. A line in an ability's data names the kind and any of these limits; all of them must hold:

  by, on          who did it, and to whom, seen from the owner: self, ally, team (self or ally), enemy, other, any
  within_ft       how close the subject is to the owner; by_within_ft: how close whoever did it is
  weapon          true: only a weapon or unarmed attack
  of              only these abilities (mechanic ids; a base ability stands for its options too), or "weapon",
                  "unarmed", "shove", "grapple", "paired_strike" (the other weapon's answer)
  with            a weapon that is any of these: a property it has ("finesse", "light"), a damage type it deals
                  or its weapon family ("staff")
  aspects         only techniques of these Aspects ("tianxia.aspect.sabers")
  voice           true: only an ability that needs its user's voice
  item            true: only the use of a consumable
  scoped          true: only the kinds of technique the owner's Foundation names (its pool row's "scope")
  melee           true: not a ranged attack; false: a ranged one
  opportunity     true: it is an opportunity attack
  critical        true: the actor's last attack roll was a critical hit
  types           damage types
  against         what the save was against (condition names, "forced_movement"); abilities: STR, DEX, ...
  walked_ft       the owner walked at least this far since its latest turn began
  own_turn        true: only on the owner's turn
  foe_within_ft   an enemy the owner can see is this close
  around_face     the owner has a Shield Face up, and this comes from a side it does not cover
  inside          the owner stands in an area of its own of this name ("darkness")
  margin          the attack hit or missed by no more than this
  advantage       whether the attack was rolled with Advantage; unseen: true: its target could not see the attacker
  answered_with   the owner answered this attack with one of these abilities
  hits            {"least": 2, "of": [...]}: the owner has hit this creature that often this turn, with these abilities;
                  "anyone": true: whoever they hit
  natural         the die showed one of these ([1], [20])
  least           at least this much (CP paid, HP regained)
  self, subject   a state each must be in, or several: the name of a condition (prone, dodging), hidden (when it attacked), obscured,
                  unmoved (this turn), shieldless, bloodied, below_half, wounded (below its maximum HP), pressed_us (it harmed,
                  moved or hampered the owner since the start of the owner's previous turn), hurt_team (it damaged the
                  owner or an ally since the owner's last turn ended), beside_ally (an ally of the owner is within 30 feet),
                  marked (it bears a mark the owner placed), "inside <area>" / "near <area>" (in, or in or beside, an area
                  of the owner of this name), "near 15 <area>" (within that many feet of it)
  actor           a state (as for self, subject) whoever did it must be in
  prepared        the owner holds a prepared attack of this name that waits for one of ``for`` (prepared_attack.py)
  kinds           creature kinds of the subject
  to              "actor": the effects go to whoever did it, not to whom it happened
  while           only while the owner is in this named state (a "state" effect started it); unless: only while it is not
  about           "actor": whoever did it is the subject: the line's limits and effects read that creature
  pool_below      {"resource_id": ..., "than": 1 or "pb" or "double_pb"}: the owner holds less than this of that resource
"""
from __future__ import annotations

from typing import Any

WEAPON_ATTACKS = {"weapon", "unarmed"}


def scope(engine: Any, owner: Any) -> dict[str, Any]:
    """The kinds of technique the owner's Foundation names: {"aspects": [...], "weapon": bool}."""
    return next((row["scope"] for row in engine.typed_passive_rows.get(owner.entity_id, ()) if row.get("scope")), {})


def in_scope(engine: Any, owner: Any, typed: dict[str, Any]) -> bool:
    """Whether this technique or attack is one the owner's Foundation names."""
    from .typed_reactions import _source_attack_kinds

    wanted = scope(engine, owner)
    return bool(wanted.get("weapon") and WEAPON_ATTACKS & _source_attack_kinds(typed)) or typed.get("aspect") in wanted.get("aspects", ())


def walked_ft(engine: Any, actor: Any) -> int:
    """How far it has walked since its latest turn began; being moved and teleporting are not walking."""
    from .movement_history import willing_route

    steps = 0
    for event in reversed(engine.events):
        if event.event_type == "TURN_STARTED" and event.actor_id == actor.entity_id:
            break
        payload = event.payload or {}
        if event.event_type == "MOVEMENT_COMMITTED" and event.actor_id == actor.entity_id and not payload.get("forced") and not payload.get("teleport"):
            steps += max(0, len(willing_route(payload)) - 1)
    return steps * engine.grid.square_size_ft


def _related(owner: Any, who: Any, relation: str) -> bool:
    if who is None:
        return False
    own, friend = who is owner, who.team_id == owner.team_id
    return {"self": own, "ally": friend and not own, "team": friend, "enemy": not friend, "other": not own, "any": True}[relation]


def _pressed(engine: Any, owner: Any, other: Any) -> bool:
    starts = 0
    for event in reversed(engine.events):
        if event.event_type == "TURN_STARTED" and event.actor_id == owner.entity_id:
            starts += 1
            if starts == 2:
                return False
        if event.actor_id == other.entity_id and owner.entity_id in (event.target_ids or ()) \
                and event.event_type in ("DAMAGE_COMMITTED", "CONDITION_APPLIED", "MOVEMENT_COMMITTED"):
            return True
        if event.event_type == "CONDITION_APPLIED" and event.actor_id == owner.entity_id \
                and (event.payload or {}).get("source_actor_id") == other.entity_id:
            return True
    return False


def _hurt_team(engine: Any, owner: Any, other: Any) -> bool:
    team = {actor.entity_id for actor in engine.state.actors.values() if actor.team_id == owner.team_id}
    for event in reversed(engine.events):
        if event.event_type == "TURN_ENDED" and event.actor_id == owner.entity_id:
            return False
        if event.event_type == "DAMAGE_COMMITTED" and event.actor_id == other.entity_id and team & set(event.target_ids or ()):
            return True
    return False


def _attack(engine: Any, actor: Any) -> list[Any]:
    """The log from the actor's latest attack roll on."""
    for index in range(len(engine.events) - 1, -1, -1):
        if engine.events[index].event_type == "ATTACK_ROLLED" and engine.events[index].actor_id == actor.entity_id:
            return engine.events[index:]
    return []


def _margin(engine: Any, actor: Any) -> int:
    from .attack_outcomes import attack_outcome

    index = len(engine.events) - len(_attack(engine, actor))
    roll = engine.events[index].payload
    return abs(roll["modified_total"] - (attack_outcome(engine, actor.entity_id, index) or {}).get("armor_class", roll["target_ac"]))


def _was_hidden(engine: Any, who: Any) -> bool:
    """Hidden now, or until the attack it is making gave it away."""
    from .stealth import HIDDEN, hidden

    return bool(hidden(who)) or any(event.event_type == "CONDITION_REMOVED" and who.entity_id in (event.target_ids or ())
                                    and (event.payload or {}).get("condition_id") == HIDDEN for event in _attack(engine, who))


def _hits(engine: Any, actor: Any, subject: Any, of: list[str] | None, anyone: bool = False) -> int:
    """How many of its attacks this turn damaged the subject (or anyone)."""
    from .typed_reactions import _typed

    count, counted = 0, True
    for event in reversed(engine.events):
        if event.event_type == "TURN_STARTED":
            break
        if event.actor_id != actor.entity_id or not anyone and subject.entity_id not in (event.target_ids or ()):
            continue
        if event.event_type == "DAMAGE_COMMITTED":
            counted = False
        elif event.event_type == "ATTACK_ROLLED":
            count += not counted and (not of or bool(_names(_typed(engine, event.source_definition_id)) & set(of)))
            counted = True
    return count


def weapon_words(typed: dict[str, Any]) -> set[str]:
    weapon = typed.get("weapon") or {}
    words = {word.strip().lower() for word in [*str(weapon.get("properties") or "").split(","), *(weapon.get("damage_types") or ())]}
    return words | {"reach" for word in words if word.startswith("reach")}  # "Reach 10", "Reach 15"


def _names(typed: dict[str, Any]) -> set[Any]:
    from .typed_reactions import _source_attack_kinds

    return _source_attack_kinds(typed) | {typed.get("source"), str(typed.get("unarmed_option") or "").split("_")[0], "paired_strike" if typed.get("pair_role") == "answer" else None}


def _in_state(engine: Any, owner: Any, who: Any, state: str | list[str]) -> bool:
    from .effect_eligibility import STATES, holds

    if isinstance(state, list):
        return all(_in_state(engine, owner, who, one) for one in state)
    if state == "hidden":
        return _was_hidden(engine, who)
    if state == "obscured":
        from .motion import obscured

        return obscured(engine, who)
    if state == "unmoved":
        return not walked_ft(engine, who)
    if state == "wounded":
        return who.current_hp < who.maximum_hp
    if state == "shieldless":
        from .armour import wielding_a_shield

        return not wielding_a_shield(engine, who)
    if state == "unwounded":
        return who.current_hp >= who.maximum_hp
    if state == "marked":
        from .typed_executor import bears_mark

        return bears_mark(who, owner.entity_id)
    if state.startswith("inside "):
        from . import zones

        return any(zones._inside(engine, who, zone) for zone in zones.owned(engine, owner, state[7:]))
    if state.startswith("near "):
        feet, _, area = state[5:].partition(" ")
        return near(engine, owner, who, area, int(feet)) if feet.isdigit() else near(engine, owner, who, state[5:])
    if state.startswith("repeatable "):  # "repeatable poisoned,diseased": one of them is held, with a saving throw to repeat
        from .save_adjustments import repeatable

        return bool(repeatable(who, tuple(state[11:].split(","))))
    if state == "pressed_us":
        return _pressed(engine, owner, who)
    if state == "hurt_team":
        return _hurt_team(engine, owner, who)
    if state == "beside_ally":
        return any(ally.active and ally is not owner and ally.team_id == owner.team_id and min(
            engine._distance_actor_to_actor(ally, who), engine._distance_actor_to_actor(ally, owner)) <= 30
            for ally in engine.state.actors.values())
    if state not in STATES:
        return any(condition.condition_id.endswith("." + state) for condition in who.conditions.values())
    return holds(who, state)


def _holds_state(engine: Any, owner: Any, name: str) -> bool:
    from .typed_executor import active

    return active(engine, owner, name) is not None


def ready(engine: Any, owner: Any, line: dict[str, Any]) -> bool:
    """The line's limits on the owner alone: they hold or not whatever the event is."""
    if line.get("foe_within_ft"):
        from .target_knowledge import can_see

        if not any(foe.active and foe.team_id != owner.team_id and engine._distance_actor_to_actor(owner, foe) <= line["foe_within_ft"]
                   and can_see(engine, owner, foe) for foe in engine.state.actors.values()):
            return False
    if line.get("inside"):
        from . import zones

        if not any(zones._inside(engine, owner, zone) for zone in zones.owned(engine, owner, line["inside"])):
            return False
    if line.get("pool_below"):
        than, pb = line["pool_below"]["than"], line["numbers"]["pb"]
        if owner.resources.get(line["pool_below"]["resource_id"], 0) >= {"pb": pb, "double_pb": 2 * pb}.get(than, than):
            return False
    if line.get("prepared"):
        from .prepared_attack import waits

        if not waits(owner, line):
            return False
    return not (line.get("while") and not _holds_state(engine, owner, line["while"])
                or line.get("unless") and _holds_state(engine, owner, line["unless"])
                or line.get("own_turn") and engine.state.current_actor_id != owner.entity_id
                or line.get("walked_ft") and walked_ft(engine, owner) < line["walked_ft"]
                or line.get("self") and not _in_state(engine, owner, owner, line["self"]))


def _answered_with(engine: Any, owner: Any, attacker: Any, abilities: list[str]) -> bool:
    """Whether the owner used one of these abilities on the attack being settled: declared before its roll, or after it."""
    rolls = 0
    for event in reversed(engine.events):
        if (event.event_type == "REACTION_RESOLVED" and event.actor_id == owner.entity_id and event.source_definition_id in abilities
                and attacker.entity_id in event.target_ids and rolls == (event.payload.get("checkpoint") == "ATTACK_DECLARED")):
            return True
        rolls += event.event_type == "ATTACK_ROLLED" and event.actor_id == attacker.entity_id
        if rolls == 2 or event.event_type == "TURN_STARTED":
            return False
    return False


def beside_own_zone(engine: Any, owner: Any, who: Any) -> bool:
    """In, or within 5 feet of, any area of the owner."""
    from . import zones

    return _touches(engine, who, [zone for zone in zones.typed_zones(engine) if zone.owner_id == owner.entity_id])


def near(engine: Any, owner: Any, who: Any, area: str, feet: int = 5) -> bool:
    """In, or within this many feet of, an area of the owner of this name."""
    from . import zones

    return _touches(engine, who, zones.owned(engine, owner, area), feet)


def _touches(engine: Any, who: Any, areas: list[Any], feet: int = 5) -> bool:
    from . import zones

    x, y, z = who.position.x, who.position.y, who.position.z
    reach = feet // engine.grid.square_size_ft
    steps = range(-reach, reach + 1)
    around = [who.position.model_copy(update={"x": x + dx, "y": y + dy, "z": z}) for dx in steps for dy in steps]
    return any(zones._inside(engine, who, zone, at) for zone in areas for at in around)


def fits(engine: Any, owner: Any, line: dict[str, Any], event: dict[str, Any]) -> bool:
    """Whether the event is one the line names."""
    if not ready(engine, owner, line):
        return False
    actor, subject = event.get("actor"), event.get("subject") or event.get("actor")
    if line.get("around_face"):
        from .effect_cover import FACE, face_cover

        if not any(held.condition_id == FACE for held in owner.conditions.values()) or face_cover(engine, actor, owner):
            return False
    if line.get("by") and not _related(owner, actor, line["by"]) or line.get("on") and not _related(owner, subject, line["on"]):
        return False
    if line.get("own_summon"):  # the event happens to the owner's own creature of this group
        mine = subject.summon or {}
        if mine.get("owner") != owner.entity_id or mine.get("group") != line["own_summon"]:
            return False
    if line.get("near_summon"):  # {"summon": group, "within_ft": from the event's subject}
        from .summons import nearest

        if nearest(engine, owner, line["near_summon"]["summon"], subject, line["near_summon"].get("within_ft")) is None:
            return False
    for limit, who in (("within_ft", subject), ("by_within_ft", actor)):
        if line.get(limit) and engine._distance_actor_to_actor(owner, who) > line[limit]:
            return False
    if any(line.get(limit) for limit in ("weapon", "scoped", "of", "aspects", "with")):
        from .factory_compiler import in_group
        from .typed_reactions import _source_attack_kinds, _typed

        typed = _typed(engine, event.get("via") or event.get("source_id"))  # via: the action that delivered a named rider
        attack = WEAPON_ATTACKS & _source_attack_kinds(typed)
        if line.get("weapon") and not attack or line.get("aspects") and typed.get("aspect") not in line["aspects"] \
                or line.get("with") and not (weapon_words(typed) & set(line["with"]) or any(in_group(typed, word) for word in line["with"])) \
                or line.get("of") and not (_names(typed) | {str(event.get("source_id")).removeprefix("passive:")}) & set(line["of"]) \
                or line.get("scoped") and not in_scope(engine, owner, typed):
            return False
    if line.get("item") and ".treasure.consumable." not in str(event.get("source_id")):
        return False
    if line.get("voice"):
        from .speech import record_needs_voice

        if not record_needs_voice(event.get("source_id")):
            return False
    if line.get("critical"):
        roll = _attack(engine, actor)[:1]
        if not roll or roll[0].payload["natural_result"] < roll[0].payload.get("critical_threshold", 20):
            return False
    if line.get("opportunity"):
        from .typed_reactions import current_opportunity_attacker

        if current_opportunity_attacker(engine) != actor.entity_id:
            return False
    if "melee" in line and line["melee"] == bool(event.get("ranged")):
        return False
    if line.get("natural") and event.get("natural") not in line["natural"]:
        return False
    if line.get("least") and int(event.get("amount") or 0) < line["least"]:
        return False
    if line.get("spent") and not {*([line["spent"]] if isinstance(line["spent"], str) else line["spent"])} & {*(event.get("spent") or ())}:  # "paid": a resource id, or any of several
        return False
    if line.get("to_zero") and event.get("left") != 0:  # "damage_reduced": nothing is left of the damage
        return False
    if line.get("margin") and _margin(engine, actor) > line["margin"]:
        return False
    if "advantage" in line and (_attack(engine, actor)[0].payload.get("mode") == "ADVANTAGE") != line["advantage"]:
        return False
    if line.get("answered_with") and not _answered_with(engine, owner, actor, line["answered_with"]):
        return False
    if line.get("hits") and _hits(engine, owner, subject, line["hits"].get("of"), line["hits"].get("anyone")) < line["hits"]["least"]:
        return False
    if line.get("unseen") and not _was_hidden(engine, actor):
        from .target_knowledge import can_see

        if can_see(engine, subject, actor):
            return False
    if line.get("types") and str(event.get("damage_type") or "").lower() not in line["types"]:
        return False
    if line.get("against") and not set(line["against"]) & {str(name).lower() for name in event.get("against") or ()}:
        return False
    if line.get("abilities") and str(event.get("ability") or "").upper()[:3] not in line["abilities"]:
        return False
    if line.get("subject") and not _in_state(engine, owner, subject, line["subject"]):
        return False
    if line.get("actor") and not _in_state(engine, owner, actor, line["actor"]):
        return False
    if line.get("kinds"):
        from .creature_types import matches

        return matches(subject, line["kinds"])
    return True
