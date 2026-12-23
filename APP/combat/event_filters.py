"""Which events an ability answers, as data.

The engine publishes every event through typed_reactions.on_event as {kind, actor (who did it), subject (whom it happened
to), source_id, ...}. A line in an ability's data names the kind and any of these limits; all of them must hold:

  by, on          who did it, and to whom, seen from the owner: self, ally, team (self or ally), servant (a creature the owner
                  summoned), retinue (self or servant), enemy, other, any, or a
                  group of its own creatures (summons.of_group: "beast_ally", "mount", "spirit", "pack")
  "aimed" is an attack about to be rolled: what it gives the attacker counts for that roll ("attacked": it is declared).

  within_ft       how close the subject is to the owner; by_within_ft: how close whoever did it is; or_mark: these are
                  also counted from whatever bears this mark of the owner within 60 feet of them;
                  wider: [[state, feet], ...]: that much instead while the owner is in this state
  weapon          true: only a weapon or unarmed attack
  of              only these abilities (mechanic ids; a base ability stands for its options too), or "weapon",
                  "unarmed", "ranged" (any ranged attack), "shove", "grapple", "paired_lead" (a weapon of a pair),
                  "paired_strike" (the other weapon's answer), "path_feature" (any of its Path and Subpath features), or a tag the ability has
  with            a weapon that is any of these: a property it has ("finesse", "light"), a damage type it deals, its weapon
                  family ("staff"), "metal", or its printed Weapon Form ("blade form"); "hooking+disarming": both
  without         a weapon that has none of these properties; "unarmed": not an Unarmed Strike
  action          own_action: dodge, disengage, opportunity_attack or paired_strike
  method          the Weapon Method is one of these ("Hooking", or one use of it: "Hooking: Pull")
  new_family      true: this weapon is of another family than the one it attacked with before
  aspects         only techniques of these Aspects ("tianxia.aspect.sabers"); ["any"]: of whatever Aspect
  technique       true: only an ability its user activates, not a plain weapon attack
  modified_by     the technique was used with one of these modifiers (a Modulation)
  tagged          only techniques whose record bears a tag with one of these words in it ("Domain", "Realm Evolution")
  voice           true: only an ability that needs its user's voice
  again           true: only a mark the creature already bore, placed anew
  item            true: only the use of a consumable
  powered         true: only a technique or attack that costs Cultivation Points, or a free one of an Aspect
  forces_save     only an ability whose targets make a save with one of these (["DEX"])
  from_save       only damage from a save it just failed, with one of these abilities (["DEX", "CON"]), or ["any"]
  scoped          true: only the kinds of technique the owner's Foundation names (its pool row's "scope")
  melee           true: not a ranged attack; false: a ranged one
  opportunity     true: it is an opportunity attack
  area            true: the technique in flight strikes an area; or the shapes it may have (["line", "cone"])
  alone           true: the technique in flight targets only one creature
  augments        [[...], [...]]: the technique carries one of each of these lists of improvements
  carries         the technique in flight has an effect of one of these kinds ("teleport", "invisible"), or "buff": a benefit for its own side
  critical        true: the actor's last attack roll was a critical hit
  types           damage types
  against         what the save was against, or what a technique can bring (condition names, "forced_movement", "damage:cold", its
                  Aspect); abilities: STR, DEX, ...
  conditions      the condition gained is one of these names
  walked_ft       the owner walked at least this far since its latest turn began
  own_turn        true: only on the owner's turn
  foe_within_ft   an enemy the owner can see is this close
  behind          true: the owner stands nearer than the subject to whoever did it
  around_face     the owner has a Shield Face up, and this comes from a side it does not cover
  inside          the owner stands in an area of its own of this name ("darkness")
  margin          the attack hit or missed by no more than this
  advantage       whether the attack was rolled with Advantage; unseen: true: its target could not see the attacker
  gained_by       "pool_gained" only: the kinds of event that gave the point
  hindered        whether the attack was rolled with Disadvantage or against cover
  answered_with   the owner answered this attack with one of these abilities
  hits            {"least": 2, "of": [...]}: the owner has hit this creature that often this turn, with these abilities;
                  "anyone": true: whoever they hit
  natural         the die showed one of these ([1], [20])
  pushed, blocked true: a push (not a pull); a push or pull that something solid stopped
  spent           what the activation this belongs to has cost whoever did it: a resource id, or any of several
  support         "support" only: "healing", "temp_hp" or "damage_reduction"
  paid            true: only a technique its user pays CP for
  harmed          true: the trap that went off cost it Hit Points or a failed save
  least           at least this much, a number or "pb" (CP paid, HP regained or lost, feet moved)
  self, subject   a state each must be in, or several: the name of a condition (prone, dodging), hidden (when it attacked), stalking (hidden, or
                   concealed in a way its "hidden_also" rule counts), obscured,
                   unmoved (this turn), dashed (this turn), flying, sheltered (behind cover from an enemy, or Prone when its turn began), shielded, shieldless,
                   empty_handed (no weapon and no Shield), focused (holds Martial Focus), down (at 0 HP), bloodied, below_half, wounded (below its maximum HP), cannot_heal, concentrating, pressed_us (it harmed,
                  moved or hampered the owner since the start of the owner's previous turn), hurt_team (it damaged the
                  owner or an ally since the owner's last turn ended), hurt_us (the owner), hit_before (an earlier attack of the
                  owner damaged it, since the start of the owner's previous turn), beside_ally (an ally of the owner is within 30 feet),
                  near_ally (an ally of the owner is within 5 feet of it), held (the owner is grappling it), grappling (it is grappling somebody),
                  in_line (beside another of the owner's team), hemmed (within the melee reach of two of them),
                  marked (it bears a mark the owner placed), "marked <mark>" (it bears the owner's mark of this name), "marked 2 <mark>" (that many),
                  "inside <area>" / "near <area>" (in, or in or beside, an area
                  of the owner of this name; "inside any": in any of its areas), "near 15 <area>" (within that many feet of it), "ringed 3 <area>" (at least
                  that many areas of the owner of this name have their center within 10 feet), "not <state>",
                  "crowded 10" (another enemy of the owner is within that many feet of it),
                  outdoors, settlement, lamplight (in_place), out_of_reach (no foe it could walk up to this turn), "short by 10" (with
                  that many feet less it could not), "corpse 10" (one lies within that many feet), cannot_heal,
                  a word for any of several ("states" in combat/rules/typed_conditions.json: aligned),
                  "my <group>" (one of the owner's creatures: beast_ally, mount, spirit, pack),
                  "beset 2 <group>" (that many of them threaten it), "with 30 <group>" (one of them is within
                  that many feet of it), unmounted, under_mount (smaller than the owner's mount),
                  "larger 2" (at least two sizes larger than the owner), mount_ready (it rides a mount that has not acted this turn),
                  "wielding <words of ``with``, comma between>", "<state>|<state>" (either),
                  on_foot (no Fly or Swim Speed), in_metal (metal armour or a Shield), bears_metal (that, or a metal weapon),
                  temp_hp (it has Temporary HP), caught (the technique being used is aimed at it), kindled
  actor           a state (as for self, subject) whoever did it must be in
  path_near       {"area": ..., "feet": 5}: the straight way from whoever did it to its subject passes this near an area of the owner
  repeats         a condition on whoever did it: the technique is the one it used just before that was put on it; true: it also
                  used this technique on its previous turn
  lasting         true: the technique lasts longer than a round
  attack          false: only a technique that makes no attack roll (one that does is over when it hits or misses)
  strikes         true: only an act that makes an attack, deals damage or forces a save
  prepared        the owner holds a prepared attack of this name that waits for one of ``for`` (prepared_attack.py)
  kinds           creature kinds of the subject
  mark_count      the subject holds at least this many of the owner's ``mark``
  to              "actor": the effects go to whoever did it, not to whom it happened
  while           only while the owner is in this named state (a "state" effect started it); unless: only while it is not
  about           "actor": whoever did it is the subject: the line's limits and effects read that creature; "struck": in a
                  collision, the creature the moved one was driven into; "attacker": whoever dealt the damage a Reaction
                  reduced ("damage_reduced")
  into            "creature": only a collision with a creature
  to_half         true: "damage_reduced" that stopped at least half of the damage
  pool_below      {"resource_id": ..., "than": 1 or "pb" or "double_pb" or "half" (of its maximum)}: the owner holds less than this of that resource
  pool_from       the same, turned round: the owner holds this much of it or more
"""
from __future__ import annotations

from typing import Any

WEAPON_ATTACKS = {"weapon", "unarmed"}


BUFFS = {"ac_bonus", "speed", "resistance", "immunity", "damage_modifier", "damage_reduction", "advantage", "save_bonus", "roll_modifier",
         "general_flight", "temp_hp", "state", "extra_damage"}


def _carries(engine: Any, wanted: list[str]) -> bool:
    """Whether the technique in flight has an effect of one of these kinds. "buff": a benefit for its user's own side."""
    flight = getattr(engine, "_typed_pending_technique", None)
    if not flight:
        return False
    friendly = {"self", "ally"}
    if all(t is None or t.team_id == flight["context"].actor.team_id for t in flight["context"].targets):
        friendly.add("target")

    def has(value: Any) -> bool:
        if isinstance(value, list):
            return any(has(one) for one in value)
        if not isinstance(value, dict):
            return False
        kind = value.get("type")
        return kind in wanted or kind == "condition" and value.get("condition") in wanted \
            or "buff" in wanted and kind in BUFFS and value.get("applies_to") in friendly \
            or any(has(value.get(key)) for key in ("effects", "options", "on_success"))

    return has(flight["context"].typed.get("effects"))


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


def _sheltered(engine: Any, who: Any) -> bool:
    """Whether it began the turn Prone (it stands up as the turn starts), or is behind cover from an enemy."""
    for event in reversed(engine.events):
        if event.event_type == "TURN_ENDED":
            break
        if event.event_type == "STOOD_UP" and event.actor_id == who.entity_id:
            return True
    return _in_state(engine, who, who, "prone") or any(
        foe.active and foe.team_id != who.team_id and engine._cover_bonus_actor_to_actor(foe, who) for foe in engine.state.actors.values())


def _related(engine: Any, owner: Any, who: Any, relation: str) -> bool:
    if who is None:
        return False
    own, friend = who is owner, who.team_id == owner.team_id
    servant = (who.summon or {}).get("owner") == owner.entity_id
    stands = {"self": own, "ally": friend and not own, "team": friend, "enemy": not friend, "other": not own, "any": True,
              "servant": servant, "retinue": own or servant}.get(relation)
    if stands is None:
        from .summons import of_group

        return of_group(engine, owner, who, relation)
    return stands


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


def kindled(engine: Any, owner: Any, who: Any) -> bool:
    """Burning, marked as Kindled, standing in Fire Terrain, or hurt by Fire since the start of the owner's last turn."""
    from . import zones

    if any(condition.condition_id in ("condition:typed.burning", "condition:typed.kindled") for condition in who.conditions.values()) or any(
            "fire terrain" in (zone.trigger_profile.get("terrain") or ()) and zones._inside(engine, who, zone) for zone in zones.typed_zones(engine)):
        return True
    starts = 0
    for event in reversed(engine.events):
        if event.event_type == "TURN_STARTED" and event.actor_id == owner.entity_id:
            starts += 1
            if starts == 2:
                return False
        if event.event_type == "DAMAGE_COMMITTED" and who.entity_id in (event.target_ids or ()) \
                and str((event.payload or {}).get("damage_type") or "").upper() == "FIRE":
            return True
    return False


def _hurt(engine: Any, owner: Any, doer: Any, hurt: set[str]) -> bool:
    """Whether doer damaged one of them since the owner's last turn ended."""
    for event in reversed(engine.events):
        if event.event_type == "TURN_ENDED" and event.actor_id == owner.entity_id:
            return False
        if event.event_type == "DAMAGE_COMMITTED" and event.actor_id == doer.entity_id and hurt & set(event.target_ids or ()):
            return True
    return False


def _hit_before(engine: Any, owner: Any, other: Any) -> bool:
    """Whether an attack or ability before the one being settled damaged it, since the owner's previous turn began."""
    starts, settled = 0, False
    for event in reversed(engine.events):
        starts += event.event_type == "TURN_STARTED" and event.actor_id == owner.entity_id
        if starts == 2:
            return False
        if settled and event.event_type == "DAMAGE_COMMITTED" and event.actor_id == owner.entity_id and other.entity_id in (event.target_ids or ()):
            return True
        settled = settled or event.event_type == "ATTACK_ROLLED" and event.actor_id == owner.entity_id
    return False


def _attack(engine: Any, actor: Any) -> list[Any]:
    """The log from the actor's latest attack roll on."""
    for index in range(len(engine.events) - 1, -1, -1):
        if engine.events[index].event_type == "ATTACK_ROLLED" and engine.events[index].actor_id == actor.entity_id:
            return engine.events[index:]
    return []


def _failed_save(engine: Any, who: Any, source: Any, abilities: list[str]) -> bool:
    """Whether its latest save was against this source, with one of these abilities, and failed."""
    roll = next((event for event in reversed(engine.events) if event.event_type == "SAVE_ROLLED" and event.actor_id == who.entity_id), None)
    return roll is not None and roll.source_definition_id == source and not roll.payload["success"] \
        and (abilities == ["any"] or str(roll.payload["reason"]).rsplit(":", 1)[-1] in abilities)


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


def _changed_family(engine: Any, actor: Any) -> bool:
    """Whether its latest attack is with another family of weapon than the weapon attack before it."""
    from .typed_reactions import _typed

    families = (family for event in reversed(engine.events) if event.event_type == "ATTACK_ROLLED" and event.actor_id == actor.entity_id
                for family in [(_typed(engine, event.source_definition_id).get("weapon") or {}).get("weapon_family")] if family)
    latest = next(families, None)
    return next(families, latest) != latest


def _short(engine: Any, who: Any, less: int) -> bool:
    return all(engine._distance_actor_to_actor(who, foe) > who.movement_remaining_ft - less + 5 for foe in engine.state.actors.values()
               if foe.active and foe.team_id != who.team_id)


def _repeats(engine: Any, actor: Any, name: str | bool, event: dict[str, Any]) -> bool:
    from .typed_reactions import _typed

    if name is True:
        turns = 0
        for one in reversed(engine.events):
            turns += one.event_type == "TURN_STARTED" and one.actor_id == actor.entity_id
            if turns == 2:
                return False
            if turns == 1 and one.event_type == "INTENT_ACCEPTED" and one.actor_id == actor.entity_id:
                used = _typed(engine, one.source_definition_id)
                if (used.get("option_of") or used.get("source")) == event.get("source_id"):
                    return True
        return False
    held = next((one for one in actor.conditions.values() if one.condition_id.endswith("." + name)), None)
    used = held and next((_typed(engine, one.source_definition_id) for one in reversed(engine.events) if one.event_type == "INTENT_ACCEPTED"
                          and one.actor_id == actor.entity_id and one.sequence < held.applied_sequence), None)
    return bool(used) and (used.get("option_of") or used.get("source")) == event.get("source_id")


def weapon_words(typed: dict[str, Any]) -> set[str]:
    """What this attack's weapon is called: its properties and armory tags, as its Weapon Methods read them, and its damage types."""
    from .factory_compiler import FORMS, _groups, _weapon_words

    weapon = typed.get("weapon") or {}
    if not weapon:
        return set()
    from .carry import is_metal

    return {str(kind).lower() for kind in weapon.get("damage_types") or ()} | {
        f"{FORMS.get(str(typed.get('source') or '').rsplit('.', 1)[-1])} form".lower()} | _weapon_words(
        {"proficiency": {"groups": _groups()}}, str(typed.get("source") or ""), str(weapon.get("properties") or "")) | (
        {"metal"} if is_metal(weapon.get("implement_id")) else set())


def _names(typed: dict[str, Any]) -> set[Any]:
    from .attack_delivery import is_ranged
    from .typed_reactions import _source_attack_kinds

    kinds = _source_attack_kinds(typed)
    ranged = any(is_ranged({"attack_kind": kind}, typed.get("range_ft"), typed.get("weapon")) for kind in kinds)
    return kinds | {"ranged" if ranged else None} | {tag.lower() for tag in typed.get("tags") or ()} | {
        typed.get("source"), str(typed.get("unarmed_option") or "").split("_")[0], 
                 {"answer": "paired_strike", "lead": "paired_lead"}.get(typed.get("pair_role"))}


def _cp_cost(engine: Any, source_id: Any) -> int:
    from .typed_executor import CP_POOLS

    action = engine.action_catalog.get(source_id)
    return sum(amount for resource, amount in (action.costs if action else ()) if resource in CP_POOLS)


def suits(typed: dict[str, Any], words: set[str]) -> bool:
    """Whether this weapon attack is made with a weapon any of these words names."""
    from .factory_compiler import in_group

    own = weapon_words(typed)
    return any(all(part in own or in_group(typed, part) for part in word.split("+")) for word in words)


def weapons_in_hand(engine: Any, who: Any) -> list[Any]:
    """The attacks of the weapons it holds."""
    from .carry import weapon_grips
    from .catalog_queries import owned_actions

    held = weapon_grips(engine, who)
    return [action for action in owned_actions(engine, who.entity_id) if action.source_definition_id in held]


def brings(typed: dict[str, Any] | None) -> set[str]:
    """What a technique can do to those it reaches: the conditions and damage types in its data, and its Aspect."""
    from .typed_executor import _walk_rows

    typed = typed or {}
    found = {str(typed.get("aspect") or "")}
    for row in _walk_rows(typed.get("effects")):
        found |= {str(row.get("condition") or ""), *(f"damage:{kind}" for kind in row.get("damage_types") or ())}
    return {name.lower() for name in found if name and name != "none"}


PLACES = ("outdoors", "settlement", "lamplight")


def in_place(engine: Any, who: Any, place: str) -> bool:
    """Whether it stands in such a place: what the map says it is ("places"), outdoors also means under no roof, and
    lamplight that a light source makes its square brighter than the map is by itself."""
    from .lighting import _roofed_cells, ambient, base

    if place == "lamplight":
        own = ambient(engine)
        roofed = (who.position.x, who.position.y) in _roofed_cells(engine)
        return base(engine, who.position.x, who.position.y) > own["indoor_level" if roofed else "level"]
    places = (engine.battlefield_document or {}).get("places") or ()
    if place == "outdoors":
        return "indoors" not in places and (who.position.x, who.position.y) not in _roofed_cells(engine)
    return place in places


def _any_of() -> dict[str, list[str]]:
    """Printed words for being in any one of several states ("Aligned"): combat/rules/typed_conditions.json "states"."""
    from .typed_executor import rules

    return rules()["states"]


def _in_state(engine: Any, owner: Any, who: Any, state: str | list[str]) -> bool:
    from .effect_eligibility import STATES, holds

    if isinstance(state, list):
        return all(_in_state(engine, owner, who, one) for one in state)
    if "|" in state:
        return any(_in_state(engine, owner, who, one) for one in state.split("|"))
    if state.startswith("not "):
        return not _in_state(engine, owner, who, state[4:])
    if state in _any_of():
        return any(_in_state(engine, owner, who, one) for one in _any_of()[state])
    if state == "hidden":
        return _was_hidden(engine, who)
    if state == "stalking":
        from .stealth import stalks

        return _was_hidden(engine, who) or stalks(engine, who)
    if state in PLACES:
        return in_place(engine, who, state)
    if state == "kindled":
        return kindled(engine, owner, who)
    if state == "obscured":
        from .motion import obscured

        return obscured(engine, who)
    if state == "flying":
        from .falling import remains_aloft

        return who.position.z > 0 and remains_aloft(engine, who)
    if state == "in_water":
        from .swimming import in_water

        return in_water(engine, who, who.position)
    if state in ("armored", "metal_armor"):
        from .armour import wears_body_armor

        return wears_body_armor(engine, who, *([("medium", "heavy")] if state == "metal_armor" else []))
    if state == "dashed":  # it has used a Dash this turn
        from .flight import dash_count

        return dash_count(who) > 0
    if state == "armed":
        from .carry import weapon_grips

        return bool(weapon_grips(engine, who))
    if state == "on_foot":
        from .movement_speeds import speed

        return not (speed(engine, who, "fly") or speed(engine, who, "swim"))
    if state == "unmoved":
        return not walked_ft(engine, who)
    if state == "sheltered":
        return _sheltered(engine, who)
    if state == "cannot_heal":
        return any(m.target_field == "healing_reduction" and m.value == "none" for m in who.modifiers.values())
    if state == "wounded":
        return who.current_hp < who.maximum_hp
    if state == "focused":
        return int(who.resources.get("resource:core.martial_focus") or 0) > 0
    if state == "down":
        return who.current_hp <= 0
    if state.startswith("wielding "):
        return any(suits(action.parameters["typed"], set(state[9:].split(","))) for action in weapons_in_hand(engine, who))
    if state in ("shielded", "shieldless"):
        from .armour import wielding_a_shield

        return wielding_a_shield(engine, who) == (state == "shielded")
    if state == "empty_handed":
        return _in_state(engine, owner, who, "shieldless") and not weapons_in_hand(engine, who)
    if state == "concentrating":
        return who.concentration is not None
    if state in ("in_metal", "bears_metal"):
        from .carry import bears_metal

        return bears_metal(engine, who, worn_only=state == "in_metal")
    if state == "temp_hp":
        return who.temporary_hp > 0
    if state == "unwounded":
        return who.current_hp >= who.maximum_hp
    if state == "marked":
        from .typed_executor import bears_mark

        return bears_mark(who, owner.entity_id)
    if state.startswith("marked "):  # "marked 2 contagion token": that many of them
        from .mark_limits import count
        from .typed_executor import bears_mark

        number, _, mark = state[7:].partition(" ")
        return count(engine, owner, who, mark) >= int(number) if number.isdigit() else bears_mark(who, owner.entity_id, state[7:])
    if state == "held":
        from .hold_position import grappled_by

        return who in grappled_by(engine, owner)
    if state == "grappling":
        from .hold_position import grappled_by

        return bool(grappled_by(engine, who))
    if state.startswith("inside "):
        from . import zones

        return any(zones._inside(engine, who, zone) for zone in zones.owned(engine, owner, state[7:]))
    if state.startswith("severity "):  # it stands in the owner's weather of that Severity or worse
        from . import zones

        return any(zones.severity(engine, zone, who) >= int(state[9:]) and zones._inside(engine, who, zone)
                   for zone in zones.typed_zones(engine) if zone.owner_id == owner.entity_id)
    if state.startswith("near "):
        feet, _, area = state[5:].partition(" ")
        return near(engine, owner, who, area, int(feet)) if feet.isdigit() else near(engine, owner, who, state[5:])
    if state.startswith("ringed "):
        from . import zones

        least, _, area = state[7:].partition(" ")
        squares = 10 // engine.grid.square_size_ft
        return sum(max(abs(who.position.x - zone.center.x), abs(who.position.y - zone.center.y)) <= squares
                   for zone in zones.owned(engine, owner, area)) >= int(least)
    if state.startswith("corpse "):  # "corpse 10": one lies within that many feet
        from .area_safety import is_corpse

        return any(is_corpse(body) and engine._distance_actor_to_actor(who, body) <= int(state[7:]) for body in engine.state.actors.values())
    if state == "cannot_heal":
        from .typed_executor import healing_denied

        return healing_denied(who)
    if state.startswith("repeatable "):  # "repeatable poisoned,diseased": one of them is held, with a saving throw to repeat
        from .save_adjustments import repeatable

        return bool(repeatable(who, tuple(state[11:].split(","))))
    if state == "transformation":
        from .effect_endings import of_kind

        return any(of_kind(engine, who, held, state) for held in who.conditions.values())
    if state.startswith("my "):
        return _related(engine, owner, who, state[3:])
    if state.startswith("beset "):
        _, least, group = state.split(" ")
        return _threatening(engine, owner, who, group) >= int(least)
    if state.startswith("with "):
        from .summons import nearest

        _, feet, group = state.split(" ")
        return nearest(engine, owner, group, who, int(feet)) is not None
    if state.startswith("larger "):
        from .dynamic_size import CATEGORIES, current_category

        return CATEGORIES.index(current_category(engine, who)) >= CATEGORIES.index(current_category(engine, owner)) + int(state[7:])
    if state == "mount_ready":
        return _in_state(engine, owner, who, "mounted") and not who.turn_flags.get("mount_action_used")
    if state in ("unmounted", "under_mount"):
        from .mounts import mount_of

        mount = mount_of(engine, owner)
        return mount_of(engine, who) is None if state == "unmounted" else mount is not None and len(
            engine._actor_cells(who)) < len(engine._actor_cells(mount))
    if state == "out_of_reach":
        return _short(engine, who, 0)
    if state.startswith("short by "):
        return _short(engine, who, int(state[9:])) and not _short(engine, who, 0)
    if state == "caught":
        technique = (getattr(engine, "_typed_pending_technique", None) or {}).get("context")
        return technique is not None and any(who is target for target in technique.targets)
    if state == "pressed_us":
        return _pressed(engine, owner, who)
    if state == "hurt_team":
        return _hurt(engine, owner, who, {actor.entity_id for actor in engine.state.actors.values() if actor.team_id == owner.team_id})
    if state == "hurt_us":
        return _hurt(engine, owner, who, {owner.entity_id})
    if state == "hit_before":
        return _hit_before(engine, owner, who)
    if state == "near_ally":
        return any(ally.active and ally is not owner and ally.team_id == owner.team_id and engine._distance_actor_to_actor(ally, who) <= 5
                   for ally in engine.state.actors.values())
    if state.startswith("crowded "):  # "crowded 10": another enemy of the owner stands within that many feet of it
        return any(other.active and other is not who and other.team_id != owner.team_id and engine._distance_actor_to_actor(other, who) <= int(state[8:])
                   for other in engine.state.actors.values())
    if state == "in_line":
        return any(ally.active and ally is not who and ally.team_id == owner.team_id and engine._distance_actor_to_actor(ally, who) <= 5
                   for ally in engine.state.actors.values())
    if state == "hemmed":
        from .typed_reactions import physical_melee_reach

        return sum(ally.active and ally.team_id == owner.team_id and engine._distance_actor_to_actor(ally, who) <= (
            physical_melee_reach(engine, ally) or 5) for ally in engine.state.actors.values()) > 1
    if state == "beside_ally":
        return any(ally.active and ally is not owner and ally.team_id == owner.team_id and min(
            engine._distance_actor_to_actor(ally, who), engine._distance_actor_to_actor(ally, owner)) <= 30
            for ally in engine.state.actors.values())
    if state not in STATES:
        from .typed_executor import slug

        name = "." + slug(state)  # a condition by its id, a named state also as it is printed
        return any(condition.condition_id.endswith(name) for condition in who.conditions.values())
    return holds(who, state)


def _threatening(engine: Any, owner: Any, who: Any, group: str) -> int:
    """How many of the owner's creatures of this group, able to act, have it within their reach."""
    from .movement_passage import incapacitated
    from .typed_reactions import physical_melee_reach

    return sum(actor.active and not incapacitated(actor) and _related(engine, owner, actor, group)
               and engine._distance_actor_to_actor(actor, who) <= (physical_melee_reach(engine, actor) or 5)
               for actor in engine.state.actors.values())


def needs_met(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    """A button whose activation "needs" a state of its user ("mounted", "with 60 spirit") is offered only in it, and one
    with "needs_target" only at a creature in that state ("larger 2")."""
    asks = (action.parameters or {}) if action is not None else {}
    if asks.get("needs") and not _in_state(engine, actor, actor, asks["needs"]):
        return False
    target = engine.state.actors.get(candidate.target_ids[0]) if candidate.target_ids else None
    return False if asks.get("needs_target") and target is not None and not _in_state(engine, actor, target, asks["needs_target"]) else None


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
    for limit, holds_enough in (("pool_below", False), ("pool_from", True)):
        if line.get(limit):
            pool, than, pb = line[limit]["resource_id"], line[limit]["than"], owner.proficiency_bonus
            if (owner.resources.get(pool, 0) >= {"pb": pb, "double_pb": 2 * pb, "half": owner.resource_maximums.get(pool, 0) / 2}.get(than, than)) != holds_enough:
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
                and attacker.entity_id in event.target_ids and rolls == (event.payload.get("checkpoint") in ("ATTACK_DECLARED", "D20_PENDING"))):
            return True
        rolls += event.event_type == "ATTACK_ROLLED" and event.actor_id == attacker.entity_id
        if rolls == 2 or event.event_type == "TURN_STARTED":
            return False
    return False


def beside_own_zone(engine: Any, owner: Any, who: Any) -> bool:
    """In, or within 5 feet of, any area of the owner."""
    from . import zones

    return touches(engine, who, [zone for zone in zones.typed_zones(engine) if zone.owner_id == owner.entity_id])


def near(engine: Any, owner: Any, who: Any, area: str, feet: int = 5) -> bool:
    """In, or within this many feet of, an area of the owner of this name, or a creature of the owner that counts as one."""
    from . import summons, zones

    return touches(engine, who, zones.owned(engine, owner, area), feet) or any(
        engine._distance_actor_to_actor(one, who) <= feet for one in summons.counted_as(engine, owner, area))


def touches(engine: Any, who: Any, areas: list[Any], feet: int = 5, cells: list[tuple[int, int, int]] | None = None) -> bool:
    from . import zones

    reach = feet // engine.grid.square_size_ft
    steps = range(-reach, reach + 1)
    around = [who.position.model_copy(update={"x": x + dx, "y": y + dy, "z": z})
              for x, y, z in cells or [(who.position.x, who.position.y, who.position.z)] for dx in steps for dy in steps]
    return any(zones._inside(engine, who, zone, at) for zone in areas for at in around)


def _costs_cp(engine: Any, event: dict[str, Any]) -> bool:
    from .typed_executor import CP_POOLS

    action = engine.action_catalog.get(event.get("source_id"))
    return any(resource in CP_POOLS for resource, _amount in getattr(action, "costs", ()))


def _between(start: Any, end: Any) -> list[tuple[int, int, int]]:
    """The spaces a straight shot passes, both ends included."""
    steps = max(abs(end.x - start.x), abs(end.y - start.y), abs(end.z - start.z), 1)
    return [tuple(round(getattr(start, axis) + (getattr(end, axis) - getattr(start, axis)) * step / steps) for axis in "xyz")
            for step in range(steps + 1)]


def fits(engine: Any, owner: Any, line: dict[str, Any], event: dict[str, Any]) -> bool:
    """Whether the event is one the line names."""
    from .paid_relocation import paid

    if not ready(engine, owner, line):
        return False
    actor, subject = event.get("actor"), event.get("subject") or event.get("actor")
    if line.get("behind") and engine._distance_actor_to_actor(actor, owner) >= engine._distance_actor_to_actor(actor, subject):
        return False
    if line.get("around_face"):
        from .effect_cover import FACE, face_cover

        if not any(held.condition_id == FACE for held in owner.conditions.values()) or face_cover(engine, actor, owner):
            return False
    if line.get("by") and not _related(engine, owner, actor, line["by"]) or line.get("on") and not _related(engine, owner, subject, line["on"]):
        return False
    if line.get("own_summon") and not _related(engine, owner, subject, line["own_summon"]):
        return False  # the event happens to the owner's own creature of this group
    if line.get("path_near"):
        from . import zones

        if not touches(engine, actor, zones.owned(engine, owner, line["path_near"]["area"]), line["path_near"]["feet"],
                        _between(actor.position, subject.position)):
            return False
    if line.get("near_summon"):  # {"summon": group, "within_ft": from the event's subject}
        from .summons import nearest

        if nearest(engine, owner, line["near_summon"]["summon"], subject, line["near_summon"].get("within_ft")) is None:
            return False
    from .action_geometry import gap_ft

    for limit, who in (("within_ft", subject), ("by_within_ft", actor)):
        if line.get(limit) and gap_ft(engine, owner, who, line.get("or_mark")) > max(
                [line[limit], *(feet for state, feet in line.get("wider") or () if _in_state(engine, owner, owner, state))]):
            return False
    if line.get("into") and event.get("struck") is None:
        return False
    if line.get("gained_by") and event.get("gained_by") not in line["gained_by"]:
        return False
    if line.get("support") and event.get("support") != line["support"]:
        return False
    if any(line.get(limit) for limit in ("weapon", "scoped", "powered", "of", "aspects", "with", "without", "paid", "technique", "modified_by", "tagged")):
        from .source_expressions import is_path_or_subpath_feature
        from .typed_reactions import _aspect, _source_attack_kinds, _typed

        typed = event.get("typed") or _typed(engine, event.get("via") or event.get("source_id"))  # via: the action that delivered a named rider
        aspect = typed.get("aspect") or _aspect(event.get("source_id"))
        attack = WEAPON_ATTACKS & _source_attack_kinds(typed)
        if line.get("technique") and (not typed or typed.get("weapon") and not typed.get("delivered_by")):
            return False
        if line.get("weapon") and not attack or line.get("aspects") and not aspect or line.get("aspects") and line["aspects"] != ["any"] and aspect not in line["aspects"] \
                or line.get("with") and not suits(typed, set(line["with"])) \
                or line.get("without") and (weapon_words(typed) | attack) & set(line["without"]) \
                or line.get("of") and not (_names(typed) | {str(event.get("source_id")).removeprefix("passive:")}
                                            | {"path_feature" if is_path_or_subpath_feature(event.get("source_id")) else None}) & set(line["of"]) \
                or line.get("modified_by") and (typed.get("modifier") or {}).get("id") not in line["modified_by"] \
                or line.get("powered") and not (typed.get("qi_powered") or _costs_cp(engine, event)) \
                or line.get("tagged") and not any(word in tag for tag in typed.get("tags") or () for word in line["tagged"]) \
                or line.get("scoped") and not in_scope(engine, owner, typed):
            return False
        if line.get("paid") and not _cp_cost(engine, event.get("via") or event.get("source_id")):
            return False
    if line.get("action") and line["action"] != event.get("action"):
        return False
    if line.get("method") and not {event["method"], event["method"].split(":")[0]} & set(line["method"]):
        return False
    if line.get("new_family") and not _changed_family(engine, actor):
        return False
    if "attack" in line or line.get("strikes"):
        from .typed_reactions import _typed
        from .typed_executor import _walk_rows

        does = {row.get("type") for row in _walk_rows((event.get("typed") or _typed(engine, event.get("source_id"))).get("effects"))}
        if line.get("attack", "attack" in does) != ("attack" in does) or line.get("strikes") and not does & {"attack", "damage", "save"}:
            return False
    if line.get("item") and ".treasure.consumable." not in str(event.get("source_id")):
        return False
    if line.get("voice"):
        from .speech import record_needs_voice

        if not record_needs_voice(event.get("source_id")):
            return False
    if line.get("forces_save"):
        from .typed_reactions import _typed

        if not any(row.get("type") == "save" and str(row.get("ability")).upper() in line["forces_save"]
                   for row in _typed(engine, event.get("source_id")).get("effects") or ()):
            return False
    if line.get("from_save") and not _failed_save(engine, subject, event.get("source_id"), line["from_save"]):
        return False
    if line.get("area"):  # the technique in flight strikes an area
        flight = getattr(engine, "_typed_pending_technique", None)
        shape = (flight["context"].typed.get("area") or {}) if flight else {}
        if not shape.get("size_ft") or line["area"] is not True and shape.get("shape") not in line["area"]:
            return False
    if line.get("alone") and len(engine._typed_pending_technique["context"].targets) != 1:
        return False
    if line.get("augments"):
        from .typed_reactions import _typed

        used = set(_typed(engine, event.get("source_id")).get("augments") or ())
        if not all(used & set(group) for group in line["augments"]):
            return False
    if line.get("carries") and not _carries(engine, line["carries"]):
        return False
    if line.get("repeats") and not _repeats(engine, actor, line["repeats"], event):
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
    if any(line.get(limit) and not event.get(limit) for limit in ("pushed", "blocked")):
        return False
    if line.get("again") and not event.get("again"):  # a mark it already bore is placed anew
        return False
    if line.get("natural") and event.get("natural") not in line["natural"]:
        return False
    if line.get("least") and int(event.get("amount") or 0) < (line["numbers"]["pb"] if line["least"] == "pb" else line["least"]):
        return False
    if line.get("spent") and not {*([line["spent"]] if isinstance(line["spent"], str) else line["spent"])} & {*(event.get("spent") or paid(engine, actor))}:  # a resource id, or any of several
        return False
    if line.get("harmed") and not event.get("harmed"):
        return False
    if line.get("to_zero") and event.get("left") != 0:  # "damage_reduced": nothing is left of the damage
        return False
    if line.get("to_half") and event.get("amount", 0) < event.get("left", 0):  # "damage_reduced": at least half of it was stopped
        return False
    if line.get("margin") and _margin(engine, actor) > line["margin"]:
        return False
    if "advantage" in line and ((event["mode"] if "mode" in event else _attack(engine, actor)[0].payload.get("mode")) == "ADVANTAGE") != line["advantage"]:
        return False
    if "hindered" in line:
        roll = _attack(engine, actor)[0].payload
        if (roll.get("mode") == "DISADVANTAGE" or bool(roll.get("cover_bonus"))) != line["hindered"]:
            return False
    if line.get("lasting"):
        from .technique_interception import lasts
        from .typed_reactions import _typed

        if not lasts((event.get("typed") or _typed(engine, getattr(engine, "_active_action_source_id", ""))).get("duration")):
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
    if "repeat" in line and line["repeat"] != bool(event.get("repeat")):
        return False
    if line.get("against") and not set(line["against"]) & {str(name).lower() for name in event.get("against") or ()}:
        return False
    if line.get("conditions") and event.get("condition") not in line["conditions"]:
        return False
    if line.get("abilities") and str(event.get("ability") or "").upper()[:3] not in line["abilities"]:
        return False
    if line.get("subject") and not _in_state(engine, owner, subject, line["subject"]):
        return False
    if line.get("actor") and not _in_state(engine, owner, actor, line["actor"]):
        return False
    if line.get("mark_count"):
        from .mark_limits import count

        if count(engine, owner, subject, line["mark"]) < line["mark_count"]:
            return False
    if line.get("kinds"):
        from .creature_types import matches

        return matches(subject, line["kinds"])
    return True
