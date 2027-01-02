"""Which events an ability answers, as data.

The engine publishes every event through typed_reactions.on_event as {kind, actor (who did it), subject (whom it happened
to), source_id, ...}. A line in an ability's data names the kind and any of these limits; all of them must hold:

  by, on          who did it, and to whom, seen from the owner: self, ally, team (self or ally), servant (a creature the owner
                  summoned), retinue (self or servant), master (whoever summoned the owner), enemy, other, any, or a
                  group of its own creatures (summons.of_group: "beast_ally", "mount", "spirit", "pack")
  "concentration_failed": a damage check ended the owner’s concentration; "of" names the ended technique.
  "aimed" is an attack about to be rolled: what it gives the attacker counts for that roll ("attacked": it is declared).

  "mark_removed" (an escape action; conditions names the mark), "wall_opened" and "bound_object_broken" name the owner
  as actor and the remover, solver or freed creature as subject;
  "technique_used" offers its first target as "to": "first" and "heal_prevented" includes healing a standing modifier denied in full.
  to_another      true: whoever did it did it to another creature than itself
  helped          true: the subject healed, shielded or protected whoever did it earlier in this fight
  accepted        true: "damage_reduced" by taking the damage for the protected creature
  within_ft       how close the subject is to the owner; by_within_ft: how close whoever did it is ("reach": within the owner's melee reach; "weapon_range": within range of a held weapon, or in reach of bare hands); by_beyond_ft: farther than this; or_mark: these are
                  also counted from whatever bears this mark of the owner within 60 feet of them; apart_ft: how close the two are to each other;
                  wider: [[state, feet], ...]: that much instead while the owner is in this state
  weapon          true: only a weapon or unarmed attack
  of              only these abilities (mechanic ids; a base ability stands for its options too, "<id>#pulse_of_rage" is one option), or "weapon",
                  "unarmed", "ranged" (any ranged attack), "shove", "grapple", "paired_lead" (a weapon of a pair),
                  "paired_strike" (the other weapon's answer), "path_feature" (any of its Path and Subpath features), "conducted" (a technique carried by a
                  weapon or the Domain Armament), or a tag the ability has
  with            a weapon that is any of these ("a+not b": the first and not the second): a property it has ("finesse", "light"), a damage type it deals, its weapon
                  family ("staff"), its own name ("duan_jian"), "metal", or its printed Weapon Form ("blade form"); "hooking+disarming": both
  without         a weapon that has none of these properties; "unarmed": not an Unarmed Strike
  action          own_action: dodge, disengage, opportunity_attack, paired_strike, or paired_rhythm (both weapons of a pair hit)
  method          the Weapon Method is one of these ("Hooking", or one use of it: "Hooking: Pull")
  recordable      a damage type, area shape or secondary effect can be kept; expresses: the kept pool suits this activation
  recorded_in     "memory": only the technique whose effect the owner ended to gain this state
  ended_on_save   true: this repeat save ended its effect
  weapon_of       only the weapon one of the owner's states was given for ("signature_weapon", see chosen_weapon)
  new_weapon      true: it has not hit with this kind of weapon in this fight yet; false: it has
  new_family      true: this weapon is of another family than the one it hit with before (false: of the same); on_it: than the one that hit this creature before
  other_weapon    true: another weapon, or another of its Domain Armaments, than the one its latest hit before this was made with; "delivered": than the one that delivered its latest technique this turn
  against_last_aspect  on_event: pair this hit's Aspect with the subject's last technique (e.g. {"water":"fire"}); "$event:last_aspect" is the latter.
  new_aspect      true: an Aspect technique with a CP cost, of another Aspect than its user's last one; ``also_counts`` names a qualifying zero-cost technique
  aspects         only techniques of these Aspects ("tianxia.aspect.sabers") or Subpaths ("tianxia.subpath.qi.poison_cultivator"), and attacks with a
                  weapon Aspect's own weapons; ["any"]: of whatever Aspect
  technique       true: only an ability its user activates, not a plain weapon attack
  slows           whether the technique itself reduces Speed by a number of feet
  modified_by     the technique was used with one of these modifiers (a Modulation)
  plain           true: not the farther or wider button of a technique (factory_compiler._grown)
  tagged          only techniques whose record bears a tag with one of these words in it ("Domain", "Realm Evolution")
  voice           true: only an ability that needs its user's voice
  again           true: only a mark the creature already bore, placed anew
  item            true: only the use of a consumable
  powered         true: only a technique or attack that costs Cultivation Points, or a free one of an Aspect; false: only one that does not
  moves           true: only an ability that moves its user
  forces_save     only an ability whose targets make a save with one of these (["DEX"])
  from_save       only damage from a save it just failed, with one of these abilities (["DEX", "CON"]), or ["any"]
  supernatural    true: not a plain weapon's or a fall's damage
  opened          true: only an ability of a closed cultivation system that its user has forced open (action_availability.open_system)
  scoped          true: only the kinds of technique the owner's Foundation names (its pool row's "scope")
  melee           true: not a ranged attack or technique; false: a ranged one
  opportunity     true: it is an opportunity attack
  area            true: the technique in flight strikes an area; or the shapes it may have (["line", "cone"])
  alone           true: the technique in flight targets only one creature; false: more than one
  augments        [[...], [...]]: the technique carries one of each of these lists of improvements
  carries         the technique in flight (or the one whose effect ended) has an effect of one of these kinds ("teleport", "invisible", "transformation"), "buff": a benefit for its own side, "defense": one that protects it,
                  or "cure": the end of a condition
  critical        true: the actor's last attack roll was a critical hit
  types           damage types: of the damage, or where the event deals none (a failed save) those its ability deals
  same_type       whether the damage is of the type that hurt the creature the last time before
  type_state      "adapted" or "not adapted": the owner is (not) in its state for the event's own damage type or condition ("adapted_fire")
  against         what the save was against, or what a technique can bring (condition names, "forced_movement", "damage:cold", its
                  Aspect); abilities: STR, DEX, ...
  conditions      the condition gained is one of these names
  walked_ft       the owner walked at least this far since its latest turn began; "over_half_speed": more than half its Speed
                  credit: add the feet held in this state on the subject during the owner's turn (walked_since_<state> stores steps)
  straight_ft     one straight run of this length since its latest turn began
  spent_this_round {"resource_id": ..., "least": 4}: the owner has spent that much of it since its last turn began (on its own turn: the one before)
                  plus_states: each named state the owner holds counts as one more point spent
  own_turn        true: only on the owner's turn
  foe_within_ft   an enemy the owner can see is this close ("foe_is": and in this state, "bloodied")
  foes_over       (with foe_within_ft) more such enemies than the owner's modifier in this ability, at least one: "WIS"
  behind          true: the owner stands nearer than the subject to whoever did it
  around_face     the owner has a Shield Face up, and this comes from a side it does not cover (false: through that Face)
  inside          the owner stands in an area of its own of this name ("darkness")
  margin          the attack hit or missed by no more than this
  short_by        creature_d20: the attack, save or check missed or failed by at least this
  advantage / disadvantage  whether the attack was rolled with that mode; unseen: true: its target could not see the attacker
                  (or cannot tell it from its false images); or_self: a state of the owner that counts as unseen too;
                  or_unheard: the target not hearing the attack also qualifies
  gained_by       "pool_gained" only: the kinds of event that gave the point; pool: which pool it went into
  pool            "pool_full" only: the pool (its full id) that could hold no more
  hindered        whether the attack was rolled with Disadvantage or against cover
  weakest         save_forced: the save is the worst the creature has among these abilities
  answered_with   the owner answered this attack with one of these abilities, or one that "stands_for" it
  hits            {"least": 2, "of": [...]}: the owner has hit this creature that often this turn, with these abilities; {"foes": 2}: it has damaged that many creatures this turn;
                  "anyone": true: whoever they hit; "weapons": 2: with that many different weapons (see other_weapon);
                  "origins": 2, "group": "pack": hits from that many different creatures of this group in this action
  natural         the die showed one of these ([1], [20]), an "even" or an "odd" number
  pushed, blocked true: a push (false: a pull); a push or pull that something solid stopped
  spent           what the activation this belongs to has cost whoever did it: a resource id, or any of several
  support         "support" only: "healing", "temp_hp" or "damage_reduction"
  paid            true: only a technique its user pays CP for
  harmed          true: the trap that went off cost it Hit Points or a failed save
  below           less than this amount (10: movement shorter than 10 feet)
  least           at least this much (check_won/check_lost: the margin), a number, "pb" or "half_hp": half the Hit Points it had (CP paid, HP regained or lost, feet moved)
  beyond          more than this much
  rose            the healing brought the creature back from 0 Hit Points
  self, subject   a state each must be in, or several: the name of a condition (prone, dodging), "ally", "team", "enemy" (of the owner), hidden (when it attacked), stalking (hidden, or
                   concealed in a way its "hidden_also" rule counts), obscured,
                   paired_origin (the act has two starting places), at_origin (it is the creature the owner is acting from), breath_dependent (it needs breath),
                   elsewhere (its attack or technique in flight starts from another place than its own space), "origin flying" (from a creature in that state), "at most 50 hp" (it has that many Hit Points or fewer),
                   "full of fate_tension" (that pool of its is at its maximum), acted (its Action is spent),
                   unmoved (this turn), still (since its last turn ended), unacted (no turn yet in the first round), surprised (until its first turn ends), began_surprised, dashed (this turn), flying, sheltered (behind cover from an enemy, or Prone when its turn began), shielded, shieldless,
                   empty_handed (no weapon and no Shield), cracked_weapon (holds one with a Crack), struck_with_cracked (last attack used one), free_hand (at least one), stuck (a weapon, an arrow or a claw is in it, combat/stuck.py), "stuck in owner" (its weapon or its claw), paired (holds a pair of weapons), focused (holds Martial Focus), down (at 0 HP), bloodied, below_half, wounded (below its maximum HP), spent_half (below half of its Cultivation Points), cannot_heal, concentrating, pressed_us (it harmed,
                  moved or hampered the owner since the start of the owner's previous turn), hurt_team (it damaged the
                  owner or an ally since the owner's last turn ended), hurt_us (the owner), "hit this round" / "hit in two rounds" / "hit this fight" (an attack of the owner hit it since then), hit_before (an earlier attack of the
                  owner damaged it, since the start of the owner's previous turn), bled (anybody did, in that time), beside_ally (an ally of the owner is within 30 feet),
                  near_ally (an ally of the owner is within 5 feet of it), any_ally <state> (one in that state anywhere), any_enemy <state> (an enemy of the owner), "gave <state>" (somebody still standing bears this state of the owner's making), held (the owner is grappling it), "held by 30 marked Grip" (a holder within 30 feet bears the owner's mark), grappling (it is grappling somebody),
                  in_line (beside another of the owner's team; "in_line 10": within 10 feet), "repairable 5" (a damaged structure is in reach), beside_object (something stands beside it), beside_wall (a face it could hold is in reach), hemmed (within the melee reach of two of them),
                  marked (it bears a mark the owner placed), "marked <mark>" (it bears the owner's mark of this name), "marked 2 <mark>" (that many), "bears <mark>" (anybody's),
                  "reaction spent", "bonus action spent", "leapt 10" (it has jumped that many feet this turn), "passed 10" (it has walked that many right beside a wall,
                  pillar or larger creature), "inside <area>" / "near <area>" (in, or in or beside, an area
                  of the owner of this name; "inside any": in any of its areas), "near 15 <area>" (within that many feet of it, or of a
                  creature that bears the owner's mark of this name), "connected 10 60 <area>" (near one linked to another), "departure 5 <area>" (teleported from beside its center), "by 15 <area>" (of its center, or of an object of this name the owner set up), "object 60 <name>" (the owner has one standing within reach), "foe 60 <state>", "foes 2 60 <state>" or "friend 30 <state>" (an enemy or teammate of the owner in that state is that close to it), "owner <state>" (the owner is in it), "partner 60 <mark>" (of the other creature that shares this mark),
                  "separated 20 <link>" (farther apart than this, both bearing the named ongoing link from one use), "left <area>" (it has just teleported out of one), "ringed 3 <area>" (at least
                  that many areas of the owner of this name have their center within 10 feet), "not <state>",
                  "within 5" (it is that many feet or less from the owner), in_strike_reach (the owner's melee weapon reaches it), "within half reach" (nearer than half that), "unwatched 120" (no enemy of it within that many feet can see it), "crowded 10" (another enemy of the owner is within that many feet of it),
                  "through 2" (reached through two creatures, each within 5 feet of the next, and no fewer),
                  "approached <mark>", "orbited <mark>", "departed <mark>" (it has walked 10 feet or more this turn and ends nearer to, about as
                  far from, or farther from where whatever bears the owner's mark or area of that name stood at the start; "me": the owner),
                  in_water, "came into water" (its latest movement began outside),
                  "at a threshold" (a step from it leads over the edge of an area or through a door, gate or window), "crossed a threshold"
                  (its latest movement did),
                  "by 60 <mark>" (another creature that bears the owner's mark of this name is that near to it),
                  outdoors, settlement, lamplight, storm (in_place), out_of_reach (no foe it could walk up to this turn), "short by 10" (with
                  that many feet less it could not), "corpse 10" (one lies within that many feet), cannot_heal,
                  a word for any of several ("states" in combat/rules/typed_conditions.json: aligned),
                  "kind undead" (that kind of creature), "absent <group>" (one of its summons is spatially absent), "my <group>" (one of the owner's creatures: beast_ally, mount, spirit, pack),
                  "beset 2 <group>" (that many of them threaten it), "with 30 <group>" (one of them is within
                  that many feet of it), unmounted, under_mount (smaller than the owner's mount), people for a ring (two who have drilled with who),
                  unsighted (it cannot see the owner), unseen and unheard (the owner cannot see or hear it, respectively), "feet 5" (it has that much of its movement left this turn),
                  unacted (its first turn has not come), "used a technique" (with an Action this turn), "failed its save" (against what the owner did this turn), "moved 10" (at least that many feet since its latest turn began), hurried (more than half its Speed),
                  "charged 20" (its latest walk this turn had a straight stretch that long), "moved 10 in <state>" (... since it entered that state of its own), "side north" (it stands on that side of the owner),
                  "descended 10" (that many feet down since then, falling or not),
                  commanding (a war standard's aura is up around it, or a creature it called fights for it),
                  "low 15" (no more than that many feet above the ground),
                  "overhead 5" / "beneath 10" (at least that many feet higher / lower than the owner),
                  "has prisoner" (it holds a creature in a space of its own),
                  "tied <name>" (an end of a link the owner tied: links.py), "tethered to me" (the owner's tether holds it), tethered (that, or their chain, whip, rope or hook reaches it),
                  "larger 2" (at least two sizes larger than the owner), "size Large" (Large or smaller), "borne <item key> <part>" (it has that
                  item where the part works: in hand or worn, not suppressed), "owns only <item key>" (no weapon, armour or other treasure on it), "owns no weapon", lower_cl (a lower Cultivation Level than the owner's), lower_realm (a lower Mythic Realm), "mount moved 20" (that mount has carried it that far), mount_ready (it rides a mount that has not acted this turn),
                  "wielding <words of ``with``, comma between>", "<state>|<state>" (either),
                  "3 of <state>|<state>|<state>" (at least that many of them),
                  "holding 3 <pool>" (at least that many points of it),
                  "struck 2" (the owner has made that many weapon or Armament attacks against it this turn; of the owner itself:
                  that many weapon attacks against anybody), conducting (the technique just used is carried by an attack),
                  "alike 2 <pool>" / "distinct 2 <pool>" (that many points remember the same / different damage types),
                  "riders 2 Form" (the owner hit it with that many different riders of this group this turn),
                  "affected by wards,curses" (an effect or area of the owner, by source id endings before #options),
                  "kept fire <name>" (it keeps such a unit under that name, kept_kinds.py),
                  other_form (it can strike with another Weapon Form than its latest attack's; an Unarmed Strike is a Form),
                  on_foot (no Fly or Swim Speed), in_metal (metal armour or a Shield), bears_metal (that, or a metal weapon),
                  bears_wood (a weapon that is not metal),
                  grounded (on firm ground; "grounded 10": at most that many feet above it), "beside 2" (that many of its enemies stand
                  next to it), "on ground ash,fire" / "beside ground ash,fire" (it stands on ground of such a kind, or in or next to it), "holding harm" (damage waits in its Held Harm), "from dreams" (it bears a condition that an ability of this Aspect gave it),
                  fooled (cannot tell the owner from its false images), misled (no Truesight or Blindsight of it reaches the owner),
                  spent (no Cultivation Points left), sealed (one of its cultivation systems is suppressed), "has paid technique" (one with a price in Cultivation Points that isn't locked), "lower 6" (that many
                  Cultivation Levels below the owner), "holds 10 corruption" (at least that many points of this pool), "int 7" (an Intelligence score of 7 or lower; "str 12" likewise),
                  "immune cold" / "immune poisoned" (that damage type or condition), "resists fire" (it has that Resistance), "cl under quarter" (its
                  Cultivation Level is under a quarter of the owner's), "natural_armor 18" (a creature of a kind other than Humanoid, unarmoured, AC that high),
                  "magical_darkness" (it stands in one), "teleport_barred" (something already keeps it from teleporting),
                  "natural 60 water" (the map itself has such ground within that many feet: rules/terrain.json "natural_ground"),
                  "hampered cp" (an effect on it is of this category of "end_effect": cp, speech, movement, ...), hampered (a Condition or a technique's effect that a foe put on it),
                  "within 10" (that many feet from the owner), friend (the owner or one of its side), acting (it is its turn), area_up (an area it made stands),
                  linked (it shares a benefit with its own side), "cl below 6" / "cl above 3" (at least that many Cultivation Levels
                  lower or higher than the owner), no_cp (it has no Cultivation Points left), can_react (it still has its Reaction),
                  hears (it can hear the owner), temp_hp (it has Temporary HP), blessed (it bears a helpful effect that could be ended), caught (the technique being used is aimed at it), kindled
  actor           a state (as for self, subject) whoever did it must be in
  path_near       {"area": ..., "feet": 5}: the straight way from whoever did it to its subject passes this near an area of the owner
  leaving         leaves_space only: asked on the step out of the owner's area of this name, not as the move begins
  repeats         a condition on whoever did it: the technique is the one it used just before that was put on it; true: it also
                  used this technique on its previous turn
  lasting         true: the technique lasts longer than a round
  attack          false: only a technique that makes no attack roll (one that does is over when it hits or misses)
  strikes         true: only an act that makes an attack, deals damage or forces a save
  prepared        the owner holds a prepared attack of this name that waits for one of ``for`` (prepared_attack.py)
  prepared_by_me  only a copy the owner prepared under this name ("Inscription")
  kinds           creature kinds of the subject ("living": neither undead nor construct)
  mark_count      the subject holds at least this many of the owner's ``mark``
  to              "actor": the effects go to whoever did it, not to whom it happened; "origin": to the creature it acted from; "captive": to the creature held by the object it started from
  while           only while the owner is in this named state (a "state" effect started it); unless: only while it is not
  about           "actor": whoever did it is the subject: the line's limits and effects read that creature; "struck": in a
                  collision, the creature the moved one was driven into; "attacker": whoever dealt the damage a Reaction
                  reduced ("damage_reduced")
  provoking       true: only a move that may provoke an opportunity attack from the owner (no Disengage, no protection from them)
  gait            the move is made one of these ways: walk, fly, jump, climb, burrow
  walled          true: only an area that is a barrier with Hit Points ("area_made")
  line            "line_crossed": a line of the owner's with an area of this name at one of its ends; "two allies": any line
                  between two of the owner's side, both within ``within_ft`` of the owner
  into            "creature" or "surface": what the moving creature collided with
  to_half         true: "damage_reduced" that stopped at least half of the damage
  to_bloodied     true: "damaged" that has just made the subject Bloodied
  gift_gone       true: "damaged" that used up the last of the Temporary HP the owner gave the subject
  pool_below      {"resource_id": ... ("cp": its own CP pool), "than": 1 or "pb" or "double_pb" or "half" (of its maximum)}: the owner holds less than this of that resource
  kept            a pool of the owner whose units remember a damage type (kept_kinds.py) holds the type being dealt
  cost_most       0 or "pb": at most this printed CP cost; cost_least: at least so many CP are printed for it
  pool_from       the same, turned round: the owner holds this much of it or more
"""
from __future__ import annotations

import itertools
from typing import Any
from path_keys import CP_POOLS, QI_CULTIVATION
from .relation_models import is_foe, is_friend, opposed
from .source_expressions import is_path_or_subpath_feature
from .mark_limits import count

WEAPON_ATTACKS = {"weapon", "weapon_ranged", "unarmed"}


BUFFS = {"ac_bonus", "speed", "resistance", "immunity", "damage_modifier", "damage_reduction", "advantage", "save_bonus", "roll_modifier",
         "general_flight", "temp_hp", "state", "extra_damage"}
DEFENSES = {"ac_bonus", "resistance", "immunity", "damage_reduction", "temp_hp", "save_bonus"}


def shows(die: int, wanted: Any) -> bool:
    """Whether the number on the die is one of these, or an "even" or "odd" one."""
    return die % 2 == ("even", "odd").index(wanted) if isinstance(wanted, str) else die in wanted


def widest(engine: Any, owner: Any, line: dict[str, Any], limit: str) -> int:
    """How many feet this limit of a line allows now, with what "wider" gives the owner in a state."""
    from .attack_reach import maximum, melee_reach

    if line[limit] == "weapon_range":
        return max((maximum(engine, owner, weapon) for weapon in weapons_in_hand(engine, owner)), default=melee_reach(engine, owner))
    return max([melee_reach(engine, owner) if line[limit] == "reach" else line[limit],
                *(feet for state, feet in line.get("wider") or () if _in_state(engine, owner, owner, state))])


def _carries(engine: Any, wanted: list[str], event: dict[str, Any]) -> bool:
    """Whether the technique in flight, the one just finished, or the one whose effect ended, has an effect of one of these
    kinds. "buff": a benefit for its user's own side; "defense": one that protects it. "typed_damage": one dealing a named damage type."""
    from .effect_eligibility import contains_denied
    from .effect_endings import defends
    from .typed_reactions import _technique_types, _typed

    if event.get("kind") == "effect_ended":
        return contains_denied(_typed(engine, event.get("source_id")).get("effects"), set(wanted))
    flight = getattr(engine, "_typed_pending_technique", None)
    if flight:
        user, targets, typed = flight["context"].actor, flight["context"].targets, flight["context"].typed
    else:
        user, targets, typed = event.get("actor"), [event.get("subject")], event.get("typed") or _typed(engine, event.get("source_id"))
    friendly = {"self", "ally"}
    if all(t is None or t.team_id == user.team_id for t in targets):
        friendly.add("target")

    def has(value: Any) -> bool:
        if isinstance(value, list):
            return any(has(one) for one in value)
        if not isinstance(value, dict):
            return False
        kind = value.get("type")
        if "cure" in wanted and kind in ("remove_condition", "end_effect") and not str(value.get("condition") or "").startswith("state."):
            return True
        return kind in wanted or value.get("effect_kind") in wanted or kind == "condition" and value.get("condition") in wanted \
            or "buff" in wanted and kind in BUFFS and value.get("applies_to") in friendly \
            or "defense" in wanted and value.get("applies_to") in friendly and (kind in DEFENSES or defends(value.get("rule") or {})) \
            or any(has(value.get(key)) for key in ("effects", "options", "on_success", "while_active"))

    return "typed_damage" in wanted and bool(_technique_types(typed)) or has(typed.get("effects"))


def raised_barrier(engine: Any, actor: Any) -> Any:
    """The newest area of this creature, when it is a barrier with Hit Points."""
    from .effect_cover import stats

    zone = next((zone for zone in reversed(list(engine.state.zones.values())) if zone.active and zone.owner_id == actor.entity_id), None)
    return zone if zone is not None and stats(zone) else None


def scope(engine: Any, owner: Any) -> dict[str, Any]:
    """The kinds of technique the owner's Foundation names: {"aspects": [...], "weapon": bool}."""
    return next((row["scope"] for row in engine.typed_passive_rows.get(owner.entity_id, ()) if row.get("scope")), {})


def in_scope(engine: Any, owner: Any, typed: dict[str, Any]) -> bool:
    """Whether this technique or attack is one the owner's Foundation names."""
    return in_pool_scope(scope(engine, owner), typed)


def in_pool_scope(wanted, typed):
    from .typed_reactions import _source_attack_kinds

    return bool(wanted.get("weapon") and WEAPON_ATTACKS & _source_attack_kinds(typed)) or typed.get("aspect") in wanted.get("aspects", ())


def walked_routes(engine: Any, actor: Any, since: str = "TURN_STARTED", *, after: int = 0) -> list[list[Any]]:
    """The squares of each walk it made since its latest turn began (or ended: ``since``), the latest walk first; being moved and
    teleporting are not walking."""
    from .movement_history import willing_route

    routes = []
    for event in reversed(engine.events):
        if event.event_type == since and event.actor_id == actor.entity_id or event.sequence <= after:
            break
        payload = event.payload or {}
        if event.event_type == "MOVEMENT_COMMITTED" and event.actor_id == actor.entity_id and not payload.get("forced") and not payload.get("teleport"):
            routes.append(willing_route(payload))
    return routes


def walked_ft(engine: Any, actor: Any, state: str = "") -> int:
    """How far it has walked since its latest turn began, or since it entered this state of its own."""
    began = next((held.applied_sequence for held in actor.conditions.values() if held.condition_id.endswith(f"state.{state}")), 0) if state else 0
    return sum(max(0, len(route) - 1) for route in walked_routes(engine, actor, after=began)) * engine.grid.square_size_ft


def straight_ft(engine: Any, actor: Any) -> int:
    """The longest straight stretch of its latest walk since its latest turn began."""
    from .movement_history import willing_route

    for event in reversed(engine.events):
        if event.event_type == "TURN_STARTED" and event.actor_id == actor.entity_id:
            return 0
        payload = event.payload or {}
        if event.event_type == "MOVEMENT_COMMITTED" and event.actor_id == actor.entity_id and not payload.get("forced") and not payload.get("teleport"):
            route = willing_route(payload)
            steps = [(b.x - a.x, b.y - a.y) for a, b in zip(route, route[1:])]
            return max((len(list(run)) for _, run in itertools.groupby(steps)), default=0) * engine.grid.square_size_ft
    return 0


def _sheltered(engine: Any, who: Any) -> bool:
    """Whether it began the turn Prone (it stands up as the turn starts), or is behind cover from an enemy."""
    for event in reversed(engine.events):
        if event.event_type == "TURN_ENDED":
            break
        if event.event_type == "STOOD_UP" and event.actor_id == who.entity_id:
            return True
    return _in_state(engine, who, who, "prone") or _in_state(engine, who, who, "covered")


def _related(engine: Any, owner: Any, who: Any, relation: str) -> bool:
    """``enemy or hazard`` also accepts damage from a trap, area or ongoing effect."""
    if relation == "enemy or hazard":
        from .damage_context import frame

        return bool(frame(engine)["hazard"]) or who is not None and is_foe(engine, owner, who)
    if who is None:
        return False
    own, friend = who is owner, is_friend(engine, owner, who)
    servant = (who.summon or {}).get("owner") == owner.entity_id
    stands = {"self": own, "ally": friend and not own, "team": friend, "enemy": is_foe(engine, owner, who), "other": not own, "any": True,
              "servant": servant, "retinue": own or servant, "master": (owner.summon or {}).get("owner") == who.entity_id}.get(relation)
    if stands is None:
        from .summons import of_group

        return of_group(engine, owner, who, relation)
    return stands


def _same_type(engine: Any, event: dict[str, Any]) -> bool:
    """Of the type of its last damage before this; a creature that nobody has hurt yet has none."""
    hurt = [e.payload["damage_type"] for e in reversed(engine.events) if e.event_type == "DAMAGE_COMMITTED" and event["subject"].entity_id in e.target_ids and e.payload["hp_damage"]]
    return len(hurt) > 1 and hurt[0] == hurt[1]


def commander(engine: Any, who: Any) -> Any:
    """Whose will this creature acts on: who called it here, else who charmed it."""
    if who.summon:
        return engine.state.actors.get(who.summon["owner"])
    held = next((row for row in who.conditions.values() if row.condition_id.removeprefix("condition:typed.") in ("charmed", "captivated", "commanded")), None)
    return engine.state.actors.get(held.source_actor_id) if held is not None else None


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


def _dealt(engine: Any, owner: Any, doer: Any, prefix: str, kind: str = "") -> bool:
    """Whether doer struck the owner with something the owner has such a state against, or bears the owner's note that it is
    to count as having done so ("dealt": the kind; a wound of an ally the owner learned from)."""
    lead = f"condition:typed.state.{prefix}_"
    to = {kind} if kind else {held.condition_id[len(lead):] for held in owner.conditions.values() if held.condition_id.startswith(lead)}
    if any(held.source_actor_id == owner.entity_id and (held.data or {}).get("dealt") in to for held in doer.conditions.values()):
        return True
    return bool(to) and any(
        event.actor_id == doer.entity_id and event.event_type == "DAMAGE_COMMITTED" and owner.entity_id in (event.target_ids or ())
        and str(event.payload.get("damage_type")).lower() in to
        or event.actor_id == doer.entity_id and event.event_type == "CONDITION_APPLIED" and owner.entity_id in (event.target_ids or ())
        and str(event.payload.get("condition_id")).rsplit(".", 1)[-1] in to for event in engine.events)


def _bled(engine: Any, owner: Any, who: Any) -> bool:
    """Whether anybody damaged it since the owner's previous turn began."""
    starts = 0
    for event in reversed(engine.events):
        starts += event.event_type == "TURN_STARTED" and event.actor_id == owner.entity_id
        if starts == 2:
            return False
        if event.event_type == "DAMAGE_COMMITTED" and who.entity_id in (event.target_ids or ()) and event.payload.get("hp_damage"):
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


HIT_WITHIN = {"hit this round": 1, "hit in two rounds": 2, "hit this fight": 0}


def _hit_within(engine: Any, owner: Any, other: Any, turns: int) -> bool:
    """Whether an attack of the owner hit it since the latest, or the one before, of the owner's turns began (0: in this fight)."""
    starts = 0
    for event in reversed(engine.events):
        starts += event.event_type == "TURN_STARTED" and event.actor_id == owner.entity_id
        if turns and starts == turns:
            return False
        if event.event_type == "ATTACK_ROLLED" and event.actor_id == owner.entity_id and other.entity_id in event.target_ids and event.payload["provisional_hit"]:
            return True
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


def _short_by(engine: Any, actor: Any, event: dict[str, Any]) -> int:
    if event.get("short_by") is not None:
        return event["short_by"]
    roll = next(row for row in reversed(engine.events) if row.event_type in ("ATTACK_ROLLED", "SAVE_ROLLED") and row.actor_id == actor.entity_id)
    return _margin(engine, actor) if roll.event_type == "ATTACK_ROLLED" else (roll.payload.get("dc") or 0) - roll.payload["total"]


def perception(engine: Any, actor: Any, target: Any) -> dict[str, bool]:
    """Record exceptions on the attack roll, before the hit reveals the attacker or impairs the target."""
    from .senses import false_images
    from .speech import can_hear_from
    from .target_knowledge import can_see

    result = {}
    if not can_see(engine, target, actor) or false_images(engine, target, actor):
        result["unseen"] = True
    if not can_hear_from(engine, actor, target):
        result["unheard"] = True
    return result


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


def _foes_damaged(engine: Any, actor: Any) -> set[str]:
    """The creatures it damaged this turn."""
    found: set[str] = set()
    for event in reversed(engine.events):
        if event.event_type == "TURN_STARTED":
            break
        if event.actor_id == actor.entity_id and event.event_type == "DAMAGE_COMMITTED":
            found.update(i for i in event.target_ids if i in engine.state.actors and engine.state.actors[i].team_id != actor.team_id)
    return found


def _spent_this_round(engine: Any, owner: Any, resource_id: str) -> int:
    from .typed_executor import pool_of

    spent, pool, turns = 0, pool_of(owner, resource_id), 1 + (engine.state.current_actor_id == owner.entity_id)
    for event in reversed(engine.events):
        turns -= event.event_type == "TURN_STARTED" and event.actor_id == owner.entity_id
        if not turns:
            break
        if event.event_type == "RESOURCE_SPENT" and event.actor_id == owner.entity_id and event.payload["resource_id"] == pool:
            spent += event.payload["amount"]
    return spent


def weapon_form(typed: dict[str, Any]) -> str:
    """The Weapon Form this attack is made in ("blade", "hafted" ...; "unarmed" for a bare body, "none" for a thing without one)."""
    from .factory_compiler import FORMS, weapon_item

    source = str(typed.get("weapon_source") or "").rsplit(".", 1)[-1] or weapon_item(typed)
    return "unarmed" if source == "unarmed_strike" else str(FORMS.get(source)).lower()


def made_with(engine: Any, actor: Any, source: str) -> dict[str, str]:
    """What an attack that is no plain weapon attack is made with, told in its ATTACK_ROLLED event: the area it comes from (a Domain
    Armament) or the weapon a power strikes with."""
    from .action_geometry import record_for

    origin = record_for(engine, actor)
    arm = origin["id"] if origin else getattr(engine, "_struck_with", {}).get(source)
    return {"made_with": arm} if arm else {}


def arms_used(engine: Any, actor: Any, subject: Any = None, this_turn: bool = False, misses: bool = False, upto: str | None = None, group: str | None = None, with_weapon: str = "") -> list[str]:
    """The weapons and Armaments its attacks hit with, latest first: the subject or anybody, since the turn began or in the whole fight
    (``upto``: up to its latest attack with this ability; others may have come in between)."""
    from .weapon_delivery import weapon_identity

    used = []
    for event in reversed(engine.events):
        if group and event.event_type == "INTENT_ACCEPTED" and event.actor_id == actor.entity_id:
            break
        if this_turn and event.event_type == "TURN_STARTED":
            break
        if event.event_type != "ATTACK_ROLLED" or event.actor_id != actor.entity_id or subject is not None and subject.entity_id not in event.target_ids:
            continue
        if upto and event.source_definition_id != upto:
            continue
        upto = None
        action = engine.action_catalog.get(event.source_definition_id)
        typed = action.parameters.get("typed") or {} if action is not None else {}
        arm = event.payload.get("made_with") or typed.get("weapon") and weapon_identity(engine, action.source_definition_id, typed, action.parameters, owner_id=actor.entity_id)
        if with_weapon and not suits(typed, {with_weapon}):
            continue
        if group and (arm not in engine.state.actors or not _related(engine, actor, engine.state.actors[arm], group)):
            continue
        if arm and (event.payload["provisional_hit"] or misses):
            used.append(str(arm).split("#")[0])
    return used


def _changed_family(engine: Any, actor: Any, subject: Any = None) -> bool:
    """Whether its latest weapon hit (on this creature) was with another family of weapon than the one before it."""
    from .typed_reactions import _typed

    families = (family for event in reversed(engine.events) if event.event_type == "ATTACK_ROLLED" and event.actor_id == actor.entity_id
                and event.payload.get("provisional_hit") and (subject is None or subject.entity_id in event.target_ids)
                for family in [(_typed(engine, event.source_definition_id).get("weapon") or {}).get("weapon_family")] if family)
    latest = next(families, None)
    return next(families, latest) != latest


def _hit_with_before(engine: Any, actor: Any, source_id: str) -> bool:
    """Whether it has already hit with this kind of weapon in this fight (every jian is one kind; so is its bare body)."""
    from .typed_reactions import _typed

    kind = lambda source: (_typed(engine, source).get("weapon") or {}).get("implement_id") or source  # noqa: E731
    return any(event.event_type == "ATTACK_ROLLED" and event.actor_id == actor.entity_id and event.payload.get("provisional_hit")
               and kind(event.source_definition_id) == kind(source_id) for event in engine.events)


def used_aspects(engine: Any, actor: Any, *, also_counts: str | None = None) -> list[str | None]:
    """The Aspect of each qualifying act, in order. A free use counts by its printed cost."""
    from .typed_reactions import _typed

    return [typed.get("aspect") if _cp_cost(engine, str(one.source_definition_id).split("+free")[0]) or
            also_counts and (typed.get("option_of") or typed.get("source")) == also_counts else None
            for one in engine.events if one.event_type == "INTENT_ACCEPTED" and one.actor_id == actor.entity_id
            for typed in [_typed(engine, one.source_definition_id)]]


def _changed_aspect(engine: Any, actor: Any, line: dict[str, Any]) -> bool:
    now, before = (aspects := used_aspects(engine, actor, also_counts=line.get("also_counts")))[-1:], [aspect for aspect in aspects[:-1] if aspect][-1:]
    return bool(before) and now != [None] and now != before


def _short(engine: Any, who: Any, less: int) -> bool:
    return all(engine._distance_actor_to_actor(who, foe) > who.movement_remaining_ft - less + 5 for foe in engine.state.actors.values()
               if foe.active and opposed(foe, who))


def last_turn(engine: Any, actor: Any, ago: int = 1, *, done: bool = False) -> set[str]:
    """The buttons the creature pressed on its previous turn (``ago`` 0: on its latest one; ``done``: without the act under way)."""
    turns, pressed, now = 0, set(), getattr(done and engine._active_intent, "candidate_id", None)
    for one in reversed(engine.events):
        turns += one.event_type == "TURN_STARTED" and one.actor_id == actor.entity_id
        if turns > ago:
            break
        if turns == ago and one.event_type == "INTENT_ACCEPTED" and one.actor_id == actor.entity_id and one.payload["candidate_id"] != now:
            pressed.add(one.source_definition_id)
    return pressed


def technique(action: Any) -> str | None:
    """The technique this button uses, in any of its forms; None for a plain attack or an everyday action."""
    typed = (action.parameters or {}).get("typed") or {}
    return None if typed.get("weapon") and not typed.get("delivered_by") else typed.get("option_of") or typed.get("source")


def techniques_used(engine: Any, actor: Any) -> set[str]:
    """The techniques its Actions were on this turn; one that it only begins is not used yet."""
    used = (engine.action_catalog.get(key) for key in last_turn(engine, actor, 0, done=True))
    return {technique(action) for action in used if action is not None and action.economy == "ACTION"} - {None}


def _repeats(engine: Any, actor: Any, name: str | bool, event: dict[str, Any]) -> bool:
    """A technique is known by its own id, a plain attack by its button."""
    from .typed_reactions import _typed

    if name is True:
        before = last_turn(engine, actor)
    else:
        held = next((one for one in actor.conditions.values() if one.condition_id.endswith("." + name)), None)
        before = held and [next((one.source_definition_id for one in reversed(engine.events) if one.event_type == "INTENT_ACCEPTED"
                                 and one.actor_id == actor.entity_id and one.sequence < held.applied_sequence), "")]
    return any(event.get("source_id") in (one, used.get("option_of") or used.get("source")) for one in before or () for used in (_typed(engine, one),))


def weapon_words(typed: dict[str, Any]) -> set[str]:
    """What this attack's weapon is called: its own name ("jian"), its properties and armory tags, as its Weapon Methods read them, and its damage types."""
    from .factory_compiler import _groups, _weapon_words

    weapon = typed.get("weapon") or {}
    if not weapon:
        return set()
    from .carry import is_metal

    item = weapon.get("implement_id") or str(typed.get("weapon_source") or typed.get("source") or "")
    return {str(kind).lower() for kind in weapon.get("damage_types") or ()} | {
        f"{weapon_form(typed)} form", item.split(".")[-1], str(weapon.get("key") or "").lower()} | _weapon_words(
        {"proficiency": {"groups": _groups()}}, item, str(weapon.get("properties") or "")) | (
        {"metal"} if is_metal(weapon.get("implement_id")) else set())


# A technique carried by the floating Domain Armament ("conducts") is an attack of that Armament too.
ARMAMENT = QI_CULTIVATION + ".feature.domain_armament#"
CARRIERS = {"armament": ARMAMENT + "assault"}


def _from_armament(typed: dict[str, Any]) -> bool:
    """Whether the ability strikes only from its user's Domain Armament: a command of it, so a Domain Armament Attack."""
    return any(row.get("type") == "origin_choice" and row.get("only") and row.get("area_source") == ARMAMENT + "manifest" for row in typed.get("effects") or ())


def _names(typed: dict[str, Any]) -> set[Any]:
    from .condition_requirements import _ranged
    from .typed_reactions import _source_attack_kinds

    kinds = _source_attack_kinds(typed)
    return kinds | {"ranged" if _ranged(typed) else None} | {"path_feature" if is_path_or_subpath_feature(typed.get("source")) else None} | {tag.lower() for tag in typed.get("tags") or ()} | {
        typed.get("source"), typed.get("made_by"), typed.get("option_of"), CARRIERS["armament"] if _from_armament(typed) else None, f"{typed.get('option_of')}#{str(typed.get('option_label')).lower().replace(' ', '_')}",
        str(typed.get("unarmed_option") or "").split("_")[0], CARRIERS.get(typed.get("carried_by")), "conducted" if typed.get("carries") else None,
                 {"answer": "paired_strike", "lead": "paired_lead"}.get(typed.get("pair_role"))}


def _cp_cost(engine: Any, source_id: Any) -> int:
    action = engine.action_catalog.get(source_id)
    return sum(amount for resource, amount in (action.costs if action else ()) if resource in CP_POOLS)


def suits(typed: dict[str, Any], words: set[str], wielder: Any = None) -> bool:
    """Whether this weapon attack is made with a weapon any of these words names."""
    from .factory_compiler import in_group

    own = weapon_words(typed)
    if wielder and (typed.get("weapon") or {}).get("key") in wielder.turn_flags.get("drawn", {}):
        own.add("drawn")
    return any(all(part[4:] not in own if part.startswith("not ") else part in own or in_group(typed, part) for part in word.split("+")) for word in words)


def _struck_with(engine: Any, source_id: str, words: set[str]) -> bool:
    """Whether the blow a structure took is one of these: a weapon word of what this action swings at it, the ability itself, or its Aspect."""
    from .typed_reactions import _typed

    typed = _typed(engine, source_id)
    return bool({*_names(typed), typed.get("object_weapon_group"), typed.get("aspect")} & words) or suits(_typed(engine, typed.get("object_weapon_source")) or typed, words)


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


PLACES = ("outdoors", "settlement", "lamplight", "storm")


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


def linked(engine: Any, who: Any, other: Any = None) -> bool:
    """It shares a benefit with its own side: something an ally put on it, something it put on an ally, an ally's area it stands
    in, or an area of its own that moves with it or holds an ally."""
    from .zones import _inside, cut_off, follows_now, typed_zones

    side = {a.entity_id: a for a in engine.state.actors.values() if a.active and a.team_id == who.team_id and a is not who}
    if other is not None:
        if other.entity_id not in side:
            return False
        shared = {(c.source_actor_id, c.source_definition_id) for c in other.conditions.values() if c.source_actor_id in side}
        if any(c.source_actor_id == other.entity_id or (c.source_actor_id, c.source_definition_id) in shared for c in who.conditions.values()) or any(
                c.source_actor_id == who.entity_id for c in other.conditions.values()):
            return True
        return any(zone.owner_id in {*side, who.entity_id} and all(not cut_off(engine, zone, end) and (
            zone.owner_id == end.entity_id or _inside(engine, end, zone)) for end in (who, other)) for zone in typed_zones(engine))
    if any(held.source_actor_id in side for held in who.conditions.values()) or any(
            held.source_actor_id == who.entity_id for ally in side.values() for held in ally.conditions.values()):
        return True
    return any(not cut_off(engine, zone, who) and (
        zone.owner_id == who.entity_id and (follows_now(engine, zone) or any(_inside(engine, ally, zone) for ally in side.values()))
        or zone.owner_id in side and _inside(engine, who, zone)) for zone in typed_zones(engine))


def in_flight(engine: Any) -> Any:
    """The technique being used: about to take effect, or taking effect now."""
    return (getattr(engine, "_typed_pending_technique", None) or {}).get("context") or getattr(engine, "_typed_running", None)


def _bodies_between(engine, owner, who):
    """How many creatures a push passes through from the owner to this one, each within 5 feet of the next; None: no such row."""
    left = [one for one in engine.state.actors.values() if one.active and one is not owner]
    row, count = [owner], 0
    while row:
        row = [one for one in left if any(engine._distance_actor_to_actor(one, last) <= 5 for last in row)]
        if who in row:
            return count
        left = [one for one in left if one not in row]
        count += 1
    return None


def _in_state(engine: Any, owner: Any, who: Any, state: str | list[str]) -> bool:
    """``inside friendly <ground>`` includes allied areas. A named area in e.g. "severity 2 rain weather" restricts the check to that weather.
    "marked places 2 60 beacon": at least two distinct marked positions within 60 feet."""
    from .effect_eligibility import STATES, holds

    if isinstance(state, dict):
        from .typed_executor import in_own_zone
        return in_own_zone(engine, owner, who, state["in_my_zone"])
    if isinstance(state, list):
        return all(_in_state(engine, owner, who, one) for one in state)
    if state[:1].isdigit():  # "3 of <state>|<state>|..."
        least, _, some = state.partition(" of ")
        return sum(_in_state(engine, owner, who, one) for one in some.split("|")) >= int(least)
    if state.startswith("any_enemy "):
        return any(foe.active and opposed(foe, owner) and _in_state(engine, owner, foe, state[10:]) for foe in engine.state.actors.values())
    if state.startswith("near origin "):
        from .typed_executor import mark_condition_id
        _, _, feet, name = state.split(" ", 3)
        return any(c.condition_id == mark_condition_id(name, owner.entity_id) and (zone := engine.state.zones[c.data["origin_zone"]]).active
                   and engine._distance_actor_to_cell(who, zone.center) <= int(feet) for c in who.conditions.values())
    if state.startswith("other end "):
        from .typed_executor import active
        link = active(engine, owner, state[10:])
        return bool(link and link.data["other_end"] == who.entity_id)
    if state.startswith("original of "):
        from .typed_executor import active
        entry = active(engine, owner, "kept_" + state[12:])
        return bool(entry and who.entity_id in entry.data["owners"])
    if state == "has prisoner":  # still holding at least one creature in a space of its own
        from .typed_executor import held_away

        return any(held_away(other, who.entity_id) for other in engine.state.actors.values())
    if state.startswith("level "):
        from .source_expressions import numbers_of
        return numbers_of(engine, who)["cl"] >= int(state[6:])
    if state.startswith("territory holds "):  # the owner's own object of this name stands in its Dao Territory
        from .mythic import _body_of
        from .object_interaction import set_up
        ground = (_body_of(engine, owner) or {}).get("territories", ())
        return any(pot.position in zone.affected_cells for pot in set_up(engine, owner, state[16:]) for zone in engine.state.zones.values()
                   if zone.active and zone.owner_id == owner.entity_id and zone.source_definition_id in ground)
    if state.startswith("knows "):
        return any(state[6:] in brings(engine.action_catalog[key].parameters.get("typed")) for key in who.action_ids)
    if state == "known personally":
        from .target_knowledge import personal_target
        return personal_target(engine, owner, who) is not None
    if state == "seen by companion":
        from .target_knowledge import can_see
        return any(friend.active and friend is not owner and friend.team_id == owner.team_id and can_see(engine, friend, who)
                   for friend in engine.state.actors.values())
    if state.startswith(("effect ", "your effect ")):
        from .effect_endings import found
        return any(not state.startswith("your ") or item.source_actor_id == owner.entity_id
                   for _, _, item in found(engine, who, {"select": "any", "conditions": state.split("effect ")[1].split()}))
    if state == "standing in danger":
        from .zones import hurts_at_start
        return hurts_at_start(engine, who)
    if state == "hears":
        from .speech import can_hear_from
        return can_hear_from(engine, owner, who)
    if state == "other_form":
        from .weapon_delivery import own_strike

        return own_strike(engine, who, "other_form") is not None
    if "|" in state:
        return any(_in_state(engine, owner, who, one) for one in state.split("|"))
    if state.startswith("not "):
        return not _in_state(engine, owner, who, state[4:])
    if state in ("self", "ally", "team", "enemy"):  # a willing creature is one of the team
        return _related(engine, owner, who, state)
    if state in _any_of():
        return any(_in_state(engine, owner, who, one) for one in _any_of()[state])
    if state.startswith("full of "):
        from .d20_rewrite import pool_id

        pool = pool_id(who, state[8:]) or ""  # whoever has no such pool has no room in it
        return who.resources.get(pool, 0) >= who.resource_maximums.get(pool, 0)
    if state == "realm origin":
        from .source_expressions import numbers_of
        return numbers_of(engine, owner)["cl"] >= 36
    if state == "near living or spirit":
        from .summons import of_group
        return of_group(engine, owner, who, "spirit") or (engine._distance_actor_to_actor(owner, who) <= 30
            and _in_state(engine, owner, who, "living"))
    if state in ("has implement", "can strike with charge", "can guard with charge", "armor nearby", "charge nearby"):
        from .item_charges import available, chargeable, nearby_items, protectors
        if state == "can strike with charge":
            return bool(available(engine, owner, who, "strike"))
        if state == "can guard with charge":
            return bool(protectors(engine, owner, who, "guard"))
        if state in ("armor nearby", "charge nearby"):
            return bool(nearby_items(engine, owner, who, 5, armor=state == "armor nearby"))
        return bool(chargeable(engine, owner, who, {"drive": True}))
    if state == "holding vessel":
        from .item_charges import chargeable, held_possessions
        vessels = chargeable(engine, owner, who, {})
        return any(item["object"] in vessels for item in held_possessions(engine, who))
    if state == "standard in hand":
        from .item_charges import chargeable
        from .path_numbers import _rows
        return any(chargeable(engine, owner, owner, row) for row in _rows(engine, owner, "standard"))
    if state in ("living", "living enemy"):
        from .creature_types import matches
        return who.current_hp > 0 and matches(who, ["living"]) and (state == "living" or opposed(who, owner))
    if state == "draw range":
        from .path_numbers import _rows
        from .pulses import _exposed
        limits = _rows(engine, owner, "draw_limit")
        opening = _rows(engine, owner, "pulse_opening")
        reach = limits[0]["range_ft"] if limits else opening[0]["range_ft"] if opening and _exposed(engine, owner, who) else 30
        return engine._distance_actor_to_actor(owner, who) <= reach
    if state.startswith("can pay "):
        return who.current_hp > int(state[8:])
    if state.startswith("charges "):
        from .item_charges import stores
        return bool(stores(engine, owner, who, amount=int(state[8:])))
    if state == "crossed or unseen":
        return _was_hidden(engine, owner) or _in_state(engine, owner, who, "crossed")
    if state.startswith("covered "):
        from .stealth import foes
        return all(engine.cover_from(engine._actor_volume(enemy), enemy.entity_id, who)["bonus"] >= 5
                   or not engine._line_of_sight_actor_to_actor(enemy, who)
                   for enemy in foes(engine, who) if engine._distance_actor_to_actor(enemy, who) <= int(state.split()[1]))
    if state.startswith("unwatched "):
        from .stealth import watchers
        from .target_knowledge import can_see
        return not any(engine._distance_actor_to_actor(enemy, who) <= int(state.split()[1]) and can_see(engine, enemy, who) for enemy in watchers(engine, who))
    if state == "crossed enemy":
        return any(opposed(who, other) and who.turn_flags.get("crossed:" + other.entity_id) for other in engine.state.actors.values())
    if state == "crossed":
        return bool(owner.turn_flags.get("crossed:" + who.entity_id))
    if state == "hidden":
        return _was_hidden(engine, who)
    if state == "fooled":
        from .senses import false_images

        return false_images(engine, who, owner)
    if state == "misled":  # no sense of it finds the owner's true body
        from .senses import sees_true_body

        return not sees_true_body(engine, who, owner)
    if state == "hearing":  # the subject can hear the owner
        from .speech import can_hear_from, silenced
        return not silenced(owner) and can_hear_from(engine, owner, who)
    if state == "unheard":
        from .speech import can_hear_from
        return not can_hear_from(engine, who, owner)
    if state in ("unsighted", "unseen"):
        from .target_knowledge import can_see

        return not (can_see(engine, who, owner) if state == "unsighted" else can_see(engine, owner, who))
    if state.startswith("feet "):
        return who.movement_remaining_ft >= int(state[5:])
    if state == "stalking":
        from .stealth import stalks

        return _was_hidden(engine, who) or stalks(engine, who)
    if state in PLACES:
        return in_place(engine, who, state)
    if state == "kindled":
        return kindled(engine, owner, who)
    if state == "openable":  # a system of its own is closed that the owner can help it force open
        from .action_availability import openable

        return bool(openable(engine, owner, who))
    if state == "unacted":
        return not who.turns_started
    if state == "used a technique":
        return bool(techniques_used(engine, who))
    if state == "failed its save":
        from itertools import takewhile
        pressed = last_turn(engine, owner, 0)
        turn = takewhile(lambda e: not (e.event_type == "TURN_STARTED" and e.actor_id == owner.entity_id), reversed(engine.events))
        return any(e.event_type == "SAVE_ROLLED" and e.actor_id == who.entity_id and e.source_definition_id in pressed and not e.payload["success"] for e in turn)
    if state == "damaged this turn":
        return who.entity_id in _foes_damaged(engine, owner)
    if state == "hit this turn" or state.startswith("hit this turn with "):
        return bool(arms_used(engine, owner, who, this_turn=True, with_weapon=state.removeprefix("hit this turn").removeprefix(" with ")))
    if state == "damaged this fight":
        return any(e.event_type == "DAMAGE_COMMITTED" and e.actor_id == owner.entity_id and who.entity_id in e.target_ids
                   and e.payload.get("hp_damage") for e in engine.events)
    if state in HIT_WITHIN:  # an attack of the owner hit it since that many of the owner's turns began
        return _hit_within(engine, owner, who, HIT_WITHIN[state])
    if state == "emerged":
        from .movement_history import _turn_paths
        from .movement_speeds import speed

        # The board records ground movement. A burrower can spend its last ground route underground.
        return next((p.get("movement_mode", "walk") in ("walk", "burrow") and all(not cell.z for cell in path)
                     and p["cost_ft"] <= speed(engine, who, "burrow") for p, path in _turn_paths(engine, who)), False)
    if state.startswith("descended "):
        from .movement_history import descended_ft

        return descended_ft(engine, who) >= int(state[10:])
    if state.startswith(("leapt ", "passed ")):
        from .movement_history import leapt_ft, passed_ft

        return (leapt_ft if state.startswith("leapt ") else passed_ft)(engine, who) >= int(state.split()[1])
    if state == "hurried":
        from .movement_speeds import speed

        return 2 * walked_ft(engine, who) > speed(engine, who, "walk")
    if state.startswith("moved "):
        feet, _since, held = state[6:].partition(" in ")
        return walked_ft(engine, who, held) >= int(feet)
    if state.startswith("side "):
        across, down = who.position.x - owner.position.x, who.position.y - owner.position.y
        toward = {"east": across, "west": -across, "south": down, "north": -down}[state[5:]]
        return toward > 0 and toward >= max(abs(across), abs(down))
    if state == "cursed":  # it bears a foe's curse, or an oath, vow or pact
        from .effect_endings import _named, of_kind

        return any(of_kind(engine, who, held, "curse") or _named(engine, held, ("curse", "oath", "vow", "pact")) for held in who.conditions.values())
    if state == "speed 0":
        return engine._effective_speed(who) <= 0
    if state == "commanding":
        from .terrain_materials import commands

        return commands(engine, who)
    if state == "obscured":
        from .motion import obscured

        return obscured(engine, who)
    if state == "hovering":
        from .flight import profile
        return profile(engine, who).hover
    if state == "airborne enemy":
        from .falling import supported
        return opposed(who, owner) and not supported(engine, who)
    if state == "ringing metal":
        from .senses import ringing_items
        return bool(ringing_items(engine, who))
    if state == "sees enemy":
        from .senses import seen_enemies
        return bool(seen_enemies(engine, who))
    if state == "flying":
        from .falling import remains_aloft

        return who.position.z > 0 and remains_aloft(engine, who)
    if state == "grounded" or state.startswith("grounded "):  # "grounded 10": at most that many feet above firm ground
        from .motion import firm_ground
        return (who.position.z * 5 <= int(state[9:] or 0) and not _in_state(engine, owner, who, "incorporeal")
                and (not _in_state(engine, owner, who, "in_water") or firm_ground(engine, who, "water")))
    if state.startswith(("beside ground ", "on ground ")):  # "beside ground fire,smoke": in or next to ground of one of these kinds
        where, _, kinds = state.partition(" ground ")
        return _on_ground(engine, who, set(kinds.split(",")), 1 if where == "beside" else 0)
    if state.startswith("beside "):  # "beside 2": at least that many of its enemies stand next to it
        return sum(other.active and opposed(other, who) and engine._distance_actor_to_actor(other, who) <= 5
                   for other in engine.state.actors.values()) >= int(state[7:])
    if state.startswith("low "):
        from .falling import plan_distance

        return plan_distance(engine, who) <= int(state[4:])
    if state in ("in_water", "came into water", "left water"):
        from .movement_history import latest_start
        from .swimming import in_water

        wet = in_water(engine, who, who.position)
        if state == "in_water":
            return wet
        from .movement_steps import route
        path = route(engine, who).get("path") or ()
        index = path.index(who.position) if who.position in path else 0
        before = path[index - 1] if index else latest_start(engine, who)
        return wet == (state == "came into water") and wet != in_water(engine, who, before)
    if state.startswith(("cl below ", "cl above ")):  # "cl below 6": its Cultivation Level is at least 6 lower than the owner's
        from .source_authority import effective_level

        gap = effective_level(engine, owner) - effective_level(engine, who)
        return (gap if state.startswith("cl below ") else -gap) >= int(state.split()[2])
    if state == "light_worn_only":
        from .carry import overloaded_now, possessions
        return not overloaded_now(engine, who) and all(item.get("worn") and item.get("category") not in ("medium", "heavy")
                                                       for item in possessions(engine, who))
    if state == "medium_size":
        from .dynamic_size import base_category
        return base_category(engine, who) == "Medium"
    if state == "reflective_medium":
        from .carry import occupancy
        return any(item.startswith(("weapon:", "shield:")) for hand in occupancy(engine, who).values() for item in hand) or _in_state(engine, owner, who, "in_water")
    if state == "no_cp":  # it has no Cultivation Points left
        return not any(who.resources.get(pool) for pool in CP_POOLS)
    if state == "can_react":  # it still has its Reaction
        from .typed_executor import condition_rules
        from .typed_reactions import reaction_denied

        return who.reaction_available and not reaction_denied(who) and not any(rule.get("no_reactions") for rule in condition_rules(who))
    if state == "linked":
        return linked(engine, who)
    if state in ("armored", "heavy_armor", "over_light_armor"):
        from .armour import wears_body_armor

        return wears_body_armor(engine, who, *({"heavy_armor": [("heavy",)], "over_light_armor": [("medium", "heavy")]}.get(state, [])))
    if state == "metal_armor":  # the body armour it wears is metal (hide and padding are not)
        from .armour import is_worn_body_armor
        from .carry import _not_metal, carrying_of, is_metal, item_location

        return any(is_worn_body_armor(item) and is_metal(item.get("item_id")) and item.get("material_id") not in _not_metal()
                   and item_location(engine, who, item) == (who.entity_id, "worn") for item in (carrying_of(engine, who.entity_id) or {}).get("items") or ())
    if state in ("surprised", "began_surprised"):  # until its first turn ends; for the whole fight
        from .fight_setup import SURPRISED, surprised

        return surprised(engine, who) or state == "began_surprised" and SURPRISED in who.turn_flags
    if state == "unacted":  # the first round, and it has not had a turn yet
        return engine.state.round_number == 1 and not who.turns_started
    if state == "dashed":  # it has used a Dash this turn
        from .flight import dash_count

        return dash_count(who) > 0
    if state == "armed":
        from .carry import supports_grips, weapon_grips
        from .typed_executor import _best_weapon_action

        return bool(weapon_grips(engine, who) if supports_grips(engine, who) else _best_weapon_action(engine, who))
    if state == "on_foot":
        from .movement_speeds import speed

        return not (speed(engine, who, "fly") or speed(engine, who, "swim"))
    if state == "unmoved":
        return not walked_ft(engine, who)
    if state.startswith("charged "):
        return straight_ft(engine, who) >= int(state[8:])
    if state == "passenger nearby":
        return any(a.active and a is not who and a.team_id == who.team_id and engine._distance_actor_to_actor(who, a) <= 5
                   and _in_state(engine, who, a, "passenger") for a in engine.state.actors.values())
    if state == "aboard":
        from .creature_attachment import carrier
        return carrier(engine, who) is owner
    if state == "passenger":
        from .creature_attachment import carrier
        from .dynamic_size import current_category, CATEGORIES
        return (CATEGORIES.index(current_category(engine, who)) <= CATEGORIES.index(current_category(engine, owner))
                and not carrier(engine, who) and not carrier(engine, owner)
                and not any(carrier(engine, other) is owner for other in engine.state.actors.values()))
    if state == "standing partner":
        from .posture import prone_conditions, standing_cost
        down, up = (owner, who) if prone_conditions(owner) else (who, owner)
        return not prone_conditions(up) and up.current_hp > 0 and standing_cost(engine, down, cost=0) is not None
    if state == "last_standing":  # nobody else of its side is still up
        return not any(other.active and other.current_hp > 0 and other.team_id == who.team_id and other.entity_id != who.entity_id
                       for other in engine.state.actors.values())
    if state == "can hide":
        from .stealth import can_hide
        return can_hide(engine, who)
    if state == "three quarters cover":
        return any(foe.active and opposed(foe, who) and engine._cover_bonus_actor_to_actor(foe, who) == 5
                   for foe in engine.state.actors.values())
    if state == "covered":  # behind cover from an enemy
        return any(foe.active and opposed(foe, who) and engine._cover_bonus_actor_to_actor(foe, who)
                   for foe in engine.state.actors.values())
    if state.startswith("kind "):  # "kind spirit": what sort of creature it is
        from .creature_types import matches

        return matches(who, state[5:])
    if state == "spirit_body":  # ghost, spirit, projection, haunt, possession entity, or incorporeal
        from .creature_types import matches

        return _in_state(engine, owner, who, "incorporeal") or matches(who, ("ghost", "spirit", "projection", "projected soul", "haunt", "possession entity"))
    if state.startswith("doubly resists "):  # Resistance to this damage type from two sources ("if you already have it, ... instead")
        from .typed_reactions import _rows

        kind = state[15:].upper()
        return sum(row.get("kind", "resistance") == "resistance" and kind in [str(name).upper() for name in row.get("damage_types") or []]
                   for block in ("resistance", "defense") for row in _rows(engine, who.entity_id, block)) + sum(
                       m.target_field == "damage_resistance" and str(m.value) == kind for m in who.modifiers.values()) > 1
    if state == "harmed too":  # the technique that is answered ("technique_harmed") damaged it
        return who.entity_id in engine._event_told["reached"]
    if state == "prepared":  # the last completed turn was spent in place
        ended = False
        for event in reversed(engine.events):
            if event.actor_id != who.entity_id:
                continue
            if ended and event.event_type in ("TURN_STARTED", "MOVEMENT_COMMITTED"):
                return event.event_type == "TURN_STARTED"
            ended |= event.event_type == "TURN_ENDED"
        return False
    if state == "still":
        return not any(len(route) > 1 for route in walked_routes(engine, who, "TURN_ENDED"))
    if state == "fewer hp":
        return who.current_hp < owner.current_hp
    if state == "more hp":
        return who.current_hp > owner.current_hp
    if state.startswith("highest "):  # "highest 120": nobody within that many feet of the owner stands higher (altitude, then standing up, then size)
        from .dynamic_size import CATEGORIES, current_category

        around = [other for other in engine.state.actors.values() if other.active and engine._distance_actor_to_actor(owner, other) <= int(state[8:])]
        height = lambda other: (other.position.z, not _in_state(engine, owner, other, "prone"), CATEGORIES.index(current_category(engine, other)))  # noqa: E731
        return who in around and height(who) == max(map(height, around))
    if state.startswith("at most "):  # "at most 50 hp"; "at most 6*cl hp": six for each of the owner's levels
        from .unmaking import cultivation_level

        number, _, each_level = state.split()[2].partition("*")
        return who.current_hp <= int(number) * (cultivation_level(engine, owner) if each_level else 1)
    if state == "breath_dependent":
        from .physiology import trait
        return trait(who, state)
    if state in ("at_origin", "elsewhere", "paired_origin") or state.startswith("origin "):
        from .action_geometry import record_for

        if state == "at_origin":
            return (record_for(engine, owner) or {}).get("id") == who.entity_id
        place = record_for(engine, who)
        if state == "paired_origin":
            return bool(place and place.get("second"))
        return place is not None and (state == "elsewhere" or place.get("state") == state[7:] or place["id"] in engine.state.actors
                                      and _in_state(engine, owner, engine.state.actors[place["id"]], state[7:]))
    if state == "sheltered":
        return _sheltered(engine, who)
    if state == "cannot_heal":
        return any(m.target_field == "healing_reduction" and m.value == "none" for m in who.modifiers.values())
    if state == "wounded":
        return who.current_hp < who.maximum_hp
    if state.startswith("this round "):
        return who.turn_flags.get("once_per_round:fact." + state[11:]) == engine.state.round_number
    if state.startswith("above_half "):
        pool = "resource:core." + state.split()[1]
        return 2 * who.resources[pool] > who.resource_maximums[pool]
    if state.startswith("spent_half "):
        pool = "resource:core." + state.split()[1]
        return 2 * who.resources[pool] < who.resource_maximums[pool]
    if state == "spent_half":
        return any(2 * who.resources[pool] < who.resource_maximums[pool] for pool in CP_POOLS if pool in who.resources)
    if state == "focused":
        return int(who.resources.get("resource:core.martial_focus") or 0) > 0
    if state == "can_react":
        return who.reaction_available
    if state == "acted":
        return not who.action_available
    if state == "down":
        return who.current_hp <= 0
    if state.startswith("riders "):
        _, least, group = state.split(" ")
        return sum(key.startswith(f"rider:{who.entity_id}:{group}:") for key in owner.turn_flags) >= int(least)
    if state.startswith(("alike ", "distinct ")):
        from .kept_kinds import kept

        how, least, pool = state.split(" ")
        kinds = kept(engine, who, pool)
        if how == "distinct":
            return len(set(kinds)) >= int(least)
        return max(map(kinds.count, kinds), default=0) >= int(least)
    if state.startswith("kept "):
        from .kept_kinds import kept

        _, kind, name = state.split(" ")
        return kind.upper() in kept(engine, who, name)
    if state.startswith("struck "):
        if who is owner:
            used = [arm for arm in arms_used(engine, owner, this_turn=True, misses=True) if not arm.startswith("zone:")]
        else:
            used = arms_used(engine, owner, who, this_turn=True, misses=True)
        return len(used) >= int(state.split(" ")[1])
    if state == "conducting":
        return bool((engine._event_told.get("typed") or {}).get("carried_by"))
    if state == "beside_obstacle":
        from .routes import DIRECTIONS
        return any((who.position.x + x, who.position.y + y) in engine.grid.blocked for x, y in DIRECTIONS)
    if state.startswith("debt "):
        from .deferred_damage import held
        return held(who, state[5:]) > 0
    if state == "holding harm":
        from .deferred_damage import capacity, held

        return held(who, capacity(engine, who)[0]) > 0
    if state.startswith("holding "):
        _, least, pool = state.split(" ")
        return int(who.resources.get(pool) or 0) >= int(least)
    if state == "displaying":
        from .carry import held_possessions
        import re
        from .typed_executor import condition_rules
        focus = {word for rule in condition_rules(who) for word in rule.get("focus_items", ())}
        return any(focus.intersection(re.findall(r"\w+", item["name"].lower())) for item in held_possessions(engine, who))
    if state.startswith("wielding "):
        return any(suits(action.parameters["typed"], set(state[9:].split(",")), who) for action in weapons_in_hand(engine, who))
    if state.startswith("tied "):
        from .links import links

        return bool(links(engine, owner, who, state[5:]))
    if state == "held reach":
        return engine._distance_actor_to_actor(owner, who) <= widest(engine, owner, {"within_ft": "weapon_range"}, "within_ft")
    if state.startswith("witnessed "):
        from .borrowed_abilities import witnesses
        return bool(witnesses(engine, who, int(state.split()[1])))
    if state.startswith("saved "):
        for event in reversed(engine.events):
            if event.event_type == "TURN_STARTED":
                break
            if event.event_type == "SAVE_ROLLED" and event.actor_id == who.entity_id and event.payload.get("success") and event.payload["reason"].endswith(":" + state[6:]):
                return True
        return False
    if state == "drew blood":  # it has taken Hit Points from somebody else since its latest turn began
        for event in reversed(engine.events):
            if event.actor_id == who.entity_id:
                if event.event_type == "TURN_STARTED":
                    break
                if event.event_type == "DAMAGE_COMMITTED" and event.payload.get("hp_damage") and {*event.target_ids} - {who.entity_id}:
                    return True
        return False
    if state == "before attacks":
        for event in reversed(engine.events):
            if event.event_type == "TURN_STARTED":
                break
            if event.actor_id == who.entity_id and event.event_type == "ATTACK_ROLLED":
                return False
        return True
    if state == "answer available":
        return not who.turn_flags.get("pair:committed") and not who.turn_flags.get("pair:paired_target")
    if state == "paired":
        held = {row.source_definition_id.split("#")[0]: row.parameters["typed"]["weapon"] for row in weapons_in_hand(engine, who)
                if row.parameters["typed"].get("pair_role")}
        return len(held) > 1 or any("Paired" in weapon["properties"].split(", ") for weapon in held.values())
    if state in ("tethered", "tethered to me"):
        from .attack_reach import current_reach
        from .voluntary_movement import tether_to

        return tether_to(engine, owner, who) is not None or state == "tethered" and any(
            suits(action.parameters["typed"], {"flexible", "returning line", "hooking"})
            and engine._distance_actor_to_actor(owner, who) <= current_reach(engine, owner, action) for action in weapons_in_hand(engine, owner))
    if state in ("shielded", "shieldless"):
        from .armour import wielding_a_shield

        return wielding_a_shield(engine, who) == (state == "shielded")
    if state == "empty_turn":
        return bool(who.turn_flags.get(state))
    if state.startswith("beats under "):  # "beats under pb": that many turns between the others it has not had yet this round
        from .beats import had
        from .source_expressions import numbers_of
        from .typed_amounts import formula_value
        return had(engine, who) < formula_value(state[12:], numbers_of(engine, owner))[0]
    if state == "stuck in owner":  # its weapon or its claw
        from .stuck import things
        return any(bearer is who for bearer, _ in things(engine, owner))
    if state == "stuck":  # a weapon, an arrow or a claw is in it
        from .stuck import things
        return bool(things(engine, who))
    if state == "unarmored":
        from .armour import wears_body_armor

        return not wears_body_armor(engine, who)
    if state == "free_hand":
        from .carry import free_hands

        return bool(free_hands(engine, who))
    if state == "empty_handed":
        return _in_state(engine, owner, who, "shieldless") and not weapons_in_hand(engine, who)
    if state in ("cracked_weapon", "struck_with_cracked"):
        from .carry import weapon_grips
        from .item_uses import CRACK, last_weapon

        weapons = [last_weapon(engine, who)] if state == "struck_with_cracked" else weapon_grips(engine, who)
        held = {CRACK + weapon.replace("action:typed.", "") for weapon in weapons}
        return any(row.condition_id in held for row in who.conditions.values())
    if state == "dangerous ground beside":
        from .terrain_patches import dangers
        return bool(dangers(engine, who))
    if state == "concentrating":
        return who.concentration is not None
    if state.startswith("concentrating a round on "):  # "... on music": a technique of that Aspect, held since before its last turn
        from .typed_reactions import _typed
        held = who.concentration
        return held is not None and str(_typed(engine, held.source_definition_id).get("aspect") or "").endswith("." + state[25:].replace(" ", "_")) and any(
            event.event_type == "TURN_STARTED" and event.actor_id == who.entity_id and event.sequence > held.started_sequence for event in reversed(engine.events))
    if state in ("in_metal", "bears_metal"):
        from .carry import bears_metal

        return bears_metal(engine, who, worn_only=state == "in_metal")
    if state == "bears_wood":
        from .carry import carrying_of, is_metal

        return any(item.get("weapon_action") and not is_metal(item.get("item_id")) for item in (carrying_of(engine, who.entity_id) or {}).get("items") or [])
    if state == "blessed" or state.startswith("blessed "):
        from .effect_endings import found

        return len(found(engine, who, {"select": "beneficial"})) >= int(state.partition(" ")[2] or 1)
    if state.startswith("protected by "):
        from .effect_endings import found

        return bool(found(engine, who, {"select": "any", "kinds": [state[13:]], "spares_secret": True}))
    if state == "carries_gun":
        from .living_sources import roster
        return bool(roster(engine, who))
    if state == "temp_hp":
        return who.temporary_hp > 0
    if state.startswith("paid "):  # the technique it is using cost it some of that pool
        from .paid_relocation import paid

        return state[5:] in paid(engine, who)
    if state.startswith("spent this turn "):
        for entry in reversed(engine.events):
            if entry.event_type == "TURN_STARTED":
                break
            if entry.event_type == "RESOURCE_SPENT" and entry.actor_id == who.entity_id and entry.payload["resource_id"] == state[16:]:
                return True
        return False
    if state == "spent":  # it has no Cultivation Points left
        from .roll_modifiers import cp_pool

        return not who.resources.get(cp_pool(who) or "")
    if state.startswith("holds "):  # "holds 10 corruption": at least that many points of this pool; "holds held_in_price cp": as many as that state holds
        from .d20_rewrite import pool_id
        from .typed_executor import held_in

        _word, least, pool = state.split(" ", 2)
        return who.resources.get(pool_id(who, pool) or "", 0) >= (held_in(engine, who, least) if least.startswith("held_in_") else int(least))
    if state == "has paid technique":  # one that costs Cultivation Points and isn't locked
        from .action_availability import paid_techniques

        return bool(paid_techniques(engine, who))
    if state == "hit die left":
        from .giving import hit_dice_left
        return hit_dice_left(engine, who) > 0
    if state.startswith("wheels "):  # "wheels 3": at least that many open Wheels
        from .wheel_moves import rules
        return len((rules(engine, who) or {}).get("order", ())) >= int(state.split()[1])
    if state == "sealed":  # one of its cultivation systems is suppressed
        return any(c.condition_id.startswith("condition:typed.system_sealed_") for c in who.conditions.values())
    if state.startswith("lower "):  # "lower 6": at least that many Cultivation Levels below the owner
        from .source_authority import effective_level

        return effective_level(engine, owner) - effective_level(engine, who) >= int(state[6:])
    if state.startswith(("int ", "str ")):  # "int 7": an Intelligence score of 7 or lower
        from .ability_checks import ability_modifier

        return ability_modifier(who, state[:3].upper(), engine=engine) <= (int(state[4:]) - 10) // 2
    if state.startswith(("immune ", "resists ")):
        from .typed_executor import condition_immune
        from .typed_reactions import _defenses

        word, _, name = state.partition(" ")
        found = _defenses(engine, who, name, None, None)
        return found["resist" if word == "resists" else "immune"] or word == "immune" and condition_immune(engine, who, name)
    if state == "cl under quarter":
        from .source_authority import effective_level

        return effective_level(engine, who) < effective_level(engine, owner) // 4
    if state.startswith("natural_armor "):
        from .armour import wears_body_armor
        from .creature_types import types_for

        return bool(set(types_for(who)) - {"humanoid"}) and who.armor_class >= int(state.split()[1]) and not wears_body_armor(engine, who)
    if state in ("bright light", "illuminated"):
        from .lighting import BRIGHT, DIM, seen_level
        return seen_level(engine, None, who.position) >= (BRIGHT if state == "bright light" else DIM)
    if state == "low_light":  # ambient dim or dark, independent of the viewer’s senses
        from . import lighting
        return lighting.base(engine, who.position.x, who.position.y) < lighting.BRIGHT
    if state == "magical_darkness":
        from .zones import _inside, heavy_zones, scope

        return any((zone.trigger_profile.get("visual") or {}).get("darkness") and scope(engine, zone) != "ordinary"
                   and _inside(engine, who, zone) for zone in heavy_zones(engine))
    if state == "teleport_barred":
        from .typed_executor import teleport_blocked

        return teleport_blocked(who)
    if state == "unwounded":
        return who.current_hp >= who.maximum_hp
    if state == "marked":
        from .typed_executor import bears_mark

        return bears_mark(who, owner.entity_id)
    if state == "linked by harm":
        from .deeds import harm_done
        return bool(harm_done(engine, owner, who) or harm_done(engine, who, owner))
    if state.startswith(("previous ", "away from ")) or state == "departed":
        from .movement_steps import route
        path = route(engine, who).get("path")
        if not path:
            return False  # asked of somebody who is not walking
        previous = path[path.index(who.position) - 1]
        if state.startswith("previous "):
            return _in_state(engine, owner, who.model_copy(update={"position": previous}), state[9:])
        from .movement_history import goes
        if state == "departed":
            return goes(engine, state, previous, who.position, owner.position)
        from . import zones
        cells = [cell for area in zones.owned(engine, owner, state[10:]) for cell in area.affected_cells]
        return min(engine.grid.distance_ft(who.position, c) for c in cells) > min(engine.grid.distance_ft(previous, c) for c in cells)
    if state.startswith("lodged "):
        from .mark_limits import _mark

        return bool((mark := _mark(owner, who, state[7:])) and mark.data.get("lodged"))
    if state.startswith("marked places "):
        from .action_geometry import marked_places
        least, reach, mark = state[14:].split(" ", 2)
        places = marked_places(engine, owner, {"mark": mark, "reach_ft": int(reach)})
        return len({tuple(place["position"].values()) for place in places}) >= int(least)
    if state.startswith("marked "):  # "marked 2 contagion token": that many of them
        from .borrowed_abilities import shared_mark

        number, _, mark = state[7:].partition(" ")
        if number == "pb":  # as many as the owner's Proficiency Bonus
            return count(engine, owner, who, mark) >= owner.proficiency_bonus
        if number.isdigit() and "+" in mark:  # both free and set-aside units count toward a threshold
            return sum(count(engine, owner, who, name) for name in mark.split("+")) >= int(number)
        return count(engine, owner, who, mark) >= int(number) if number.isdigit() else shared_mark(engine, owner, who, state[7:])
    if state.startswith("bears "):
        from .typed_executor import bears_mark

        return any(bears_mark(who, maker, state[6:]) for maker in engine.state.actors)
    if state.startswith("charge "):
        from .prepared_attack import _charge_path
        from .attack_reach import melee_reach
        reach = melee_reach(engine, owner)
        return engine._distance_actor_to_actor(owner, who) <= reach or bool(_charge_path(engine, owner, who, reach, {"distance_ft": state[7:], "ignore_target": True}, {}))
    if state.startswith("held with "):
        from .typed_reactions import _typed
        return any(c.condition_id == "condition:typed.grappled" and c.source_actor_id == owner.entity_id and state[10:] in _names(_typed(engine, c.source_definition_id)) for c in who.conditions.values())
    if state.startswith("held by "):
        from .posture import is_hold

        feet, state = state[8:].split(" ", 1)
        return any((is_hold(c.condition_id) or c.condition_id.removeprefix("condition:typed.") in ("possessed", "swallowed", "engulfed"))
                   and (maker := engine.state.actors.get(c.source_actor_id)) and _in_state(engine, owner, maker, ["within " + feet, state])
                   for c in who.conditions.values())
    if state == "held":
        from .hold_position import grappled_by

        return who in grappled_by(engine, owner)
    if state == "grappling" or state.startswith("grappling "):
        from .hold_position import grappled_by

        return len(grappled_by(engine, who)) >= int(state[10:] or 1)
    if state == "reaction spent":
        return not who.reaction_available
    if state == "bonus action spent":
        return not who.bonus_action_available
    if state.startswith("affected by "):
        from . import zones

        families = tuple(state[12:].split(","))
        return any(c.source_actor_id == owner.entity_id and c.source_definition_id.partition("#")[0].endswith(families) for c in (*who.conditions.values(), *who.modifiers.values())) or any(
            z.source_definition_id.partition("#")[0].endswith(families) and zones._inside(engine, who, z) for z in zones.owned(engine, owner, "any"))
    if state.startswith("inside eyes "):
        from . import joined_areas, zones
        eyes = [z for z in zones.owned(engine, owner, state[12:]) if z.trigger_profile.get("eye")]
        if len(eyes) != 2:
            return False
        ring = [engine.state.zones[k] for k in eyes[0].trigger_profile["eye"]]
        return all(z.active for z in ring) and all(joined_areas.inside_ring(ring, p) for p in (eyes[0].center, eyes[1].center, who.position))
    if state.startswith("inside friendly "):
        from . import zones
        return any(zones.allied_to(engine, zone, who) and state[16:] in zones.ground_names(zone) and zones._inside(engine, who, zone)
                   for zone in zones.typed_zones(engine))
    if state.startswith("inside "):
        from . import zones

        return any(who.entity_id not in zone.trigger_profile.get("spared_ids", ()) and zones._inside(engine, who, zone)
                   for zone in zones.owned(engine, owner, state[7:]))
    if state.startswith("entered "):  # just crossed into the owner's area by step or teleport
        from . import zones
        from .movement_steps import route

        jump = getattr(engine, "_teleporting", None)
        if jump and jump[0] == who.entity_id:
            before = jump[1]
        else:
            path = route(engine, who).get("path") or ()
            if who.position not in path or not (index := path.index(who.position)):
                return False
            before = path[index - 1]
        return any(zones._inside(engine, who, zone) and not zones._inside(engine, who, zone, before)
                   for zone in zones.owned(engine, owner, state[8:]))
    if state.startswith("left "):  # it has just teleported out of such an area
        from . import zones

        gone, areas = getattr(engine, "_teleporting", None), zones.owned(engine, owner, state[5:])
        return bool(gone and gone[0] == who.entity_id and any(zones._inside(engine, who, zone, gone[1]) for zone in areas)
                    and not any(zones._inside(engine, who, zone) for zone in areas))
    if state.startswith("standing "):  # the owner's area of that name is there ("Requirement: Command Banner active")
        from . import zones

        least, _, name = state[9:].partition(" ")
        if least.isdigit():
            return len(zones.owned(engine, owner, name)) >= int(least)
        return bool(zones.owned(engine, owner, state[9:]))
    if state.startswith("closed "):  # the lines between the owner's areas of this name close in some ground
        from .joined_areas import ground_within

        return bool(ground_within(engine, owner, state[7:]))
    if state.startswith("enclosed "):  # the lines between the owner's areas of this name close around it
        from .joined_areas import enclosed

        return enclosed(engine, owner, who, state[9:])
    if state == "within half reach":  # nearer than half the length of what the owner fights with
        return 2 * engine._distance_actor_to_actor(owner, who) < widest(engine, owner, {"reach": "weapon_range"}, "reach")
    if state.startswith("within "):  # "within 10": that close to the owner
        return engine._distance_actor_to_actor(owner, who) <= int(state[7:])
    if state == "friend":  # the owner or one of its side
        return owner.team_id == who.team_id
    if state == "area_up":  # an area of its making stands
        from . import zones

        return any(zone.owner_id == who.entity_id for zone in zones.typed_zones(engine))
    if state == "acting":  # it is its turn
        return engine.state.current_actor_id == who.entity_id
    if state.startswith("strayed "):  # "strayed 30 creased": farther than that from the place this state of the owner's keeps (``keep_place``)
        from .blessings import held

        _, feet, name = state.split(" ", 2)
        kept = held(who, name, owner.entity_id)
        return bool(kept) and engine._distance_actor_to_cell(who, who.position.model_copy(update=kept.data["place"])) > int(feet)
    if state.startswith("neared "):  # "neared 20": the owner has ended this many feet closer to it than it began its turn
        from .movement_history import turn_start_cell

        return engine.grid.distance_ft(turn_start_cell(engine, owner), who.position) - engine.grid.distance_ft(owner.position, who.position) >= int(state[7:])
    if state.startswith(("approached ", "orbited ", "departed ")):
        from . import zones
        from .movement_history import goes, turn_start_cell
        from .typed_executor import bears_mark

        way, _, mark = state.partition(" ")
        return walked_ft(engine, who) >= 10 and any(
            goes(engine, way, turn_start_cell(engine, who), who.position, point)
            for point in ([turn_start_cell(engine, owner)] if mark == "me" else [
                *(turn_start_cell(engine, one) for one in engine.state.actors.values() if one.active and bears_mark(one, owner.entity_id, mark)),
                *(zone.center for zone in zones.owned(engine, owner, mark))]))
    if state.startswith("separated "):
        _, feet, name = state.split(" ", 2)
        links = [c.data["link"] for c in who.conditions.values() if c.source_actor_id == owner.entity_id
                 and (c.data or {}).get("link") and c.data["link"][0] == name]
        return bool(links) and any(other.active and other is not who and engine._distance_actor_to_actor(who, other) > int(feet)
                                   and any(c.source_actor_id == owner.entity_id and (c.data or {}).get("link") in links
                                           for c in other.conditions.values()) for other in engine.state.actors.values())
    if state.startswith("partner "):
        from .action_geometry import marked_partner

        _, feet, mark = state.split(" ", 2)
        partner = marked_partner(engine, owner.entity_id, mark, who)
        if partner is not None and engine._distance_actor_to_actor(who, partner) <= int(feet):
            return True
    if state in ("at a threshold", "crossed a threshold"):
        from . import zones
        from .movement_history import latest_start

        return zones.at_threshold(engine, who) if state[0] == "a" else zones.crosses_threshold(engine, who, latest_start(engine, who), who.position)
    if state.startswith("severity "):  # it stands in the owner's weather of that Severity or worse
        from . import zones

        level, _, name = state[9:].partition(" ")
        return any(zones.severity(engine, zone, who) >= int(level) and zones._inside(engine, who, zone)
                   for zone in zones.owned(engine, owner, name or "any"))
    if state.startswith("end_of_trail "):
        from . import zones
        trails = zones.owned(engine, owner, state.split(" ", 1)[1])
        walks = walked_routes(engine, who)
        return bool(trails and walks and len(walks[0]) > 1 and walks[0][-1] == who.position
                    and all(cell in trails[-1].affected_cells for cell in walks[0][:-1]))
    if state.startswith("near "):
        feet, _, area = state[5:].partition(" ")
        return near(engine, owner, who, area, int(feet)) if feet.isdigit() else near(engine, owner, who, state[5:])
    if state.startswith(("foe ", "foes ", "friend ", "friends ")):
        side, _, rest = state.partition(" ")
        least, rest = rest.split(" ", 1) if side.endswith("s") else ("1", rest)
        feet, held = rest.split(" ", 1)
        nearby = (other.active and other.current_hp > 0 and (other.team_id == owner.team_id) == side.startswith("friend")
                  and engine._distance_actor_to_actor(who, other) <= int(feet) and _in_state(engine, owner, other, held) for other in engine.state.actors.values())
        return any(nearby) if least == "1" else sum(nearby) >= int(least)
    if state.startswith("natural "):  # "natural 60 water": such ground of the map itself is that close, not what somebody made
        feet, kind = state[8:].split(" ")
        return natural_ground(engine, who.position, kind, int(feet))
    if state.startswith("owner "):  # "owner procession": the owner itself is in that state
        return _in_state(engine, owner, owner, state[6:])
    if state.startswith("connected "):
        from . import zones

        return bool(zones.owned(engine, owner, state[10:], linked_from=who))
    if state.startswith(("by ", "object ", "departure ")):  # "by 5 guiding lantern": the center of such an area, an object of that name it set there, or another bearer of that mark is that close
        from . import zones
        from .object_interaction import set_up
        from .typed_executor import bears_mark

        what, feet, name = state.split(" ", 2)
        if what == "object":
            return bool(set_up(engine, owner, name, within_ft=int(feet)))
        if what == "departure":
            gone = engine._teleporting
            return bool(gone and gone[0] == who.entity_id and any(engine.grid.distance_ft(gone[1], zone.center) <= int(feet)
                        for zone in zones.owned(engine, owner, name)))
        places = [zone.center for zone in zones.owned(engine, owner, name)] + [obj.position for obj in set_up(engine, owner, name, broken=True)]
        return any(max(abs(who.position.x - at.x), abs(who.position.y - at.y)) * engine.grid.square_size_ft <= int(feet) for at in places) or any(
            one is not who and bears_mark(one, owner.entity_id, name) and engine._distance_actor_to_actor(one, who) <= int(feet) for one in engine.state.actors.values())
    if state.startswith("ringed "):
        from . import zones

        least, _, area = state[7:].partition(" ")
        squares = 10 // engine.grid.square_size_ft
        return sum(max(abs(who.position.x - zone.center.x), abs(who.position.y - zone.center.y)) <= squares
                   for zone in zones.owned(engine, owner, area) if zone.affected_cells) >= int(least)
    if state == "summoned":  # a creature somebody commands
        return who.summon is not None
    if state.startswith("commander within "):  # whoever commands it is that close to the owner
        master = commander(engine, who)
        return master is not None and master.active and engine._distance_actor_to_actor(owner, master) <= int(state[17:])
    if state == "in_solid":
        from .creature_passage import in_solid

        return in_solid(engine, who)
    if state.startswith("corpse "):  # "corpse 10": one lies within that many feet
        from .area_safety import is_corpse

        return any(is_corpse(body) and engine._distance_actor_to_actor(who, body) <= int(state[7:]) for body in engine.state.actors.values())
    if state == "cannot_heal":
        from .typed_executor import healing_denied

        return healing_denied(who) is not None
    if state.startswith("repeatable "):  # "repeatable poisoned,diseased": one of them is held, with a saving throw to repeat
        from .save_adjustments import repeatable

        return bool(repeatable(who, tuple(state[11:].split(","))))
    if state.startswith("unrepeated "):  # ... with a saving throw the effect itself never lets it repeat
        from .save_adjustments import repeatable

        return any(not (held.data or {}).get("repeat_save") for _iid, held in repeatable(who, tuple(state[11:].split(","))))
    if state.startswith("dealt "):  # "dealt adapted": this fight it dealt the owner a damage type, or gave it a condition, the owner is "adapted_<that>" to
        return _dealt(engine, owner, who, state[6:])
    if state.startswith("from "):
        from .typed_reactions import _aspect

        return any(_aspect(held.source_definition_id).endswith("." + state[5:]) for held in who.conditions.values())
    if state == "hampered" or state.startswith("hampered "):  # "hampered cp": something that "end_effect" counts in this category is on it
        from .effect_endings import found
        from .held_moments import ORDINARY_CONDITIONS

        return bool(found(engine, who, {"select": "any", "categories": [state[9:]]} if state[9:] else {"select": "hostile", "kinds": ["any"], "conditions": ORDINARY_CONDITIONS}))
    if state == "transformation":
        from .effect_endings import of_kind

        return any(of_kind(engine, who, held, state) for held in who.conditions.values())
    if state.startswith("kind "):
        from .creature_types import matches

        return matches(who, [state[5:]])
    if state.startswith("absent "):
        from .summons import owned_by
        from .typed_executor import absent
        return any(absent(creature) for creature in owned_by(engine, who.entity_id, state[7:]))
    if state.startswith("my "):
        return _related(engine, owner, who, state[3:])
    if state.startswith("beset "):
        _, least, group = state.split(" ")
        return _threatening(engine, owner, who, group) >= int(least)
    if state.startswith("uncommanded "):
        from .summons import owned_by
        return any(a.active and not a.summon["commanded"] for a in owned_by(engine, owner.entity_id, state[12:]))
    if state.startswith("with "):
        from .summons import in_command, nearest

        _, feet, group, *minimum = state.split(" ")
        if feet == "command":
            return len(in_command(engine, owner, group)) >= (int(minimum[0]) if minimum else 1)
        return nearest(engine, owner, group, who, int(feet)) is not None
    if state.startswith("size "):  # "size Large": Large or smaller, as it stands now
        from .dynamic_size import CATEGORIES, current_category

        return CATEGORIES.index(current_category(engine, who)) <= CATEGORIES.index(state[5:])
    if state.startswith("borne "):  # "borne <item key> <part id>": an item part's own gate (treasure_equipment.bound)
        from .treasure_equipment import borne

        return borne(engine, who, *state.split(" ")[1:])
    if state.startswith(("owns only ", "owns no weapon")):  # whoever's weapon, armour or other treasure is on it counts
        from . import carry

        only = state[10:] if state.startswith("owns only ") else None
        return not any(carry.item_location(engine, holder, item)[0] == who.entity_id and (holder is not who or item["key"] != only)
                       for holder in engine.state.actors.values() for item in (carry.carrying_of(engine, holder.entity_id) or {}).get("items") or ()
                       if item.get("weapon_action") or only and (item.get("treasure") or item["kind"] == "armor"))
    if state.startswith("larger "):
        from .dynamic_size import CATEGORIES, current_category

        return CATEGORIES.index(current_category(engine, who)) >= CATEGORIES.index(current_category(engine, owner)) + int(state[7:])
    if state in ("lower_realm", "no_higher_realm"):
        from .mythic import realm
        from .unmaking import cultivation_level

        gap = realm(cultivation_level(engine, who)) - realm(cultivation_level(engine, owner))
        return gap <= 0 if state == "no_higher_realm" else gap < 0
    if state == "lower_cl":
        from .unmaking import cultivation_level

        return cultivation_level(engine, who) < cultivation_level(engine, owner)
    if state.startswith("mount moved "):
        from .mounts import _mount_movement_spent, mount_of

        mount = mount_of(engine, who)
        return mount is not None and _mount_movement_spent(who, mount) >= int(state[12:])
    if state == "mount_ready":
        return _in_state(engine, owner, who, "mounted") and not who.turn_flags.get("mount_action_used")
    if state == "people for a ring":  # two who have drilled with them, beside themselves
        from .formation_people import drilled

        return len(drilled(engine, who)) >= 2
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
        technique = in_flight(engine)
        return technique is not None and any(who is target for target in technique.targets)
    if state == "pressed_us":
        return _pressed(engine, owner, who)
    if state.startswith("hurt_allies "):
        return _hurt(engine, owner, who, {ally.entity_id for ally in engine.state.actors.values() if ally is owner or
                     ally.team_id == owner.team_id and _in_state(engine, owner, ally, state[12:])})
    if state == "hurt_team":
        return _hurt(engine, owner, who, {actor.entity_id for actor in engine.state.actors.values() if actor.team_id == owner.team_id})
    if state == "hurt_us":
        return _hurt(engine, owner, who, {owner.entity_id})
    if state == "bled":
        return _bled(engine, owner, who)
    if state == "hit_before":
        return _hit_before(engine, owner, who)
    if state == "near_ally" or state.startswith(("near_ally ", "any_ally ")):
        which, _, wanted = state.partition(" ")
        return any(ally.active and ally is not owner and ally.team_id == owner.team_id
                   and (which == "any_ally" or engine._distance_actor_to_actor(ally, who) <= 5)
                   and (not wanted or _in_state(engine, owner, ally, wanted))
                   for ally in engine.state.actors.values())
    if state == "in_strike_reach":
        from .attack_reach import maximum
        from .weapon_delivery import own_strike

        strike = own_strike(engine, owner, "weapon")
        return engine._distance_actor_to_actor(owner, who) <= max(5, maximum(engine, owner, strike) or 0 if strike else 0)
    if state.startswith("within "):  # "within 5": that close to the owner
        return engine._distance_actor_to_actor(owner, who) <= int(state[7:])
    if state.startswith("gave "):  # somebody standing bears this state of the owner's making
        return any(other.active and held.source_actor_id == owner.entity_id and held.condition_id.endswith("." + state[5:])
                   for other in engine.state.actors.values() for held in other.conditions.values())
    if state.startswith("owns mark "):
        from .typed_executor import bears_mark
        return any(bears_mark(other, owner.entity_id, state[10:]) for other in engine.state.actors.values())
    if state == "donor ready":
        from .giving import hit_dice_left
        if owner.turn_flags.get("typed_once_turn:donation") or (owner.current_hp <= owner.proficiency_bonus and not hit_dice_left(engine, owner)):
            return False
        reach = max((held.data.get("rule", {}).get("remote_touch", 5) for held in owner.conditions.values()), default=5)
        return any(a is not owner and a.team_id == owner.team_id and a.current_hp < a.maximum_hp
                   and engine._distance_actor_to_actor(owner, a) <= reach and _in_state(engine, owner, a, "kind living")
                   for a in engine.state.actors.values())
    if state.startswith("stage "):
        return any(state[6:] in held.data.get("opened", ()) and held.source_actor_id == owner.entity_id for held in who.conditions.values())
    if state.startswith("guarded "):
        return any(other.active and other.current_hp > 0 and other is not who and other.team_id == who.team_id
                   and not _in_state(engine, owner, other, "unconscious") and engine._distance_actor_to_actor(other, who) <= int(state[8:])
                   for other in engine.state.actors.values())
    if state.startswith("through "):  # "through 2": two creatures stand between the owner and it, each within 5 feet of the next
        return _bodies_between(engine, owner, who) == int(state[8:])
    if state.startswith("crowded "):  # "crowded 10": another enemy of the owner stands within that many feet of it; "crowded 10 drowsy": one in that state
        feet, _, wanted = state[8:].partition(" ")
        return any(other.active and other is not who and opposed(other, owner) and engine._distance_actor_to_actor(other, who) <= int(feet)
                   and (not wanted or _in_state(engine, owner, other, wanted)) for other in engine.state.actors.values())
    if state == "beside_wall":  # "within reach of a solid surface": a face it could hold (combat/roof_movement.faces)
        from .roof_movement import faces

        return bool(faces(engine, who, who.position, include_virtual=False))
    if state == "repairable_ground":
        from .terrain_patches import terrain_repair_options
        return bool(terrain_repair_options(engine, who, bare=True))
    if state.startswith("transfer hp "):
        from . import zones
        from .effect_cover import WALL_KEY
        gates = zones.owned(engine, who, state[12:])
        return len(gates) > 1 and any(z.trigger_profile.get(WALL_KEY) for z in gates)
    if state.startswith("repairable "):
        from .effect_cover import repairable
        return bool(repairable(engine, who, int(state.split()[1])))
    if state == "beside_object":
        return any(not thing.destroyed and engine._distance_actor_to_cell(who, thing.position) <= 5 for thing in engine.state.objects.values())
    if state == "in_line" or state.startswith("in_line "):  # "in_line 10": within that many feet
        return any(ally.active and ally is not who and ally.team_id == owner.team_id
                   and engine._distance_actor_to_actor(ally, who) <= int(state[8:] or 5)
                   for ally in engine.state.actors.values())
    if state == "hemmed":
        from .typed_reactions import physical_melee_reach

        return sum(ally.active and ally.team_id == owner.team_id and engine._distance_actor_to_actor(ally, who) <= (
            physical_melee_reach(engine, ally) or 5) for ally in engine.state.actors.values()) > 1
    if state.startswith("barrier within "):
        from . import zones
        from .effect_cover import stats, sections_of, hit_points_left
        feet = int(state.split()[-1])
        return any(engine._distance_actor_to_cell(who, c) <= feet and hit_points_left(z, c) > 0
                   for z in zones.typed_zones(engine) if stats(z) for c in sections_of(z))
    if state.startswith(("overhead ", "beneath ")):
        way, feet = state.split()
        return (who.position.z - owner.position.z) * engine.grid.square_size_ft * (1 if way == "overhead" else -1) >= int(feet)
    if state.startswith("above ally "):
        height, radius = map(int, state.split()[2:])
        return any(ally.active and ally is not who and ally.team_id == who.team_id and
                   (who.position.z - ally.position.z) * engine.grid.square_size_ft >= height and
                   engine._distance_actor_to_actor(who, ally) <= radius for ally in engine.state.actors.values())
    if state == "beside_ally":
        return any(ally.active and ally is not owner and ally.team_id == owner.team_id and min(
            engine._distance_actor_to_actor(ally, who), engine._distance_actor_to_actor(ally, owner)) <= 30
            for ally in engine.state.actors.values())
    if state == "incapacitated":  # also Stunned, Paralyzed, Petrified and Unconscious
        from .movement_passage import incapacitated

        return incapacitated(who)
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


def needs_met(engine: Any, actor: Any, _candidate: Any, action: Any) -> bool | None:
    """A button whose activation "needs" a state of its user ("mounted", "with 60 spirit") is offered only in it."""
    needs = action.parameters.get("needs") if action is not None else None
    if needs and isinstance(needs[0], str) and needs[0].startswith("marked foes in range "):
        from .attack_reach import maximum
        from .typed_executor import bears_mark
        count, mark = needs[0][len("marked foes in range "):].split(" ", 1)
        reach = maximum(engine, actor, action)
        if sum(1 for one in engine.state.actors.values() if one.active and one.team_id != actor.team_id
               and bears_mark(one, actor.entity_id, mark) and engine._distance_actor_to_actor(actor, one) <= reach) < int(count):
            return False
        needs = needs[1:]
    return False if needs and not _in_state(engine, actor, actor, needs) else None


def target_needs_met(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    """A button with "needs_target" is offered only at a creature in that state ("larger 2")."""
    asks = (action.parameters or {}) if action is not None else {}
    target = engine.state.actors.get(candidate.target_ids[0]) if candidate.target_ids else None
    return False if asks.get("needs_target") and target is not None and not _in_state(engine, actor, target, asks["needs_target"]) else None


def _holds_state(engine: Any, owner: Any, name: str) -> bool:
    from .typed_executor import active

    return any(active(engine, owner, one) is not None for one in name.split("|"))


def ready(engine: Any, owner: Any, line: dict[str, Any], subject: Any = None) -> bool:
    """The line's limits on its owner, including distance credited against the event subject."""
    if line.get("foe_within_ft"):
        from .ability_checks import ability_modifier
        from .target_knowledge import can_see

        state = line.get("foe_is")
        if state == "as_target":  # the same requirement as the extra_targets selection after payment
            state = line["effects"][0]["requires_state"]
        near = sum(1 for foe in engine.state.actors.values() if foe.active and opposed(foe, owner)
                   and engine._distance_actor_to_actor(owner, foe) <= line["foe_within_ft"] and can_see(engine, owner, foe)
                   and (not state or _in_state(engine, owner, foe, state)))
        if near <= (max(1, ability_modifier(owner, line["foes_over"], engine=engine)) if line.get("foes_over") else 0):
            return False
    if line.get("inside"):
        from . import zones

        if not any(zones._inside(engine, owner, zone) for zone in zones.owned(engine, owner, line["inside"])):
            return False
    for limit, holds_enough in (("pool_below", False), ("pool_from", True)):
        if line.get(limit):
            from .typed_executor import pool_of

            pool, than, pb = pool_of(owner, line[limit]["resource_id"]), line[limit]["than"], owner.proficiency_bonus
            if (owner.resources.get(pool, 0) >= {"pb": pb, "double_pb": 2 * pb, "half": owner.resource_maximums.get(pool, 0) / 2}.get(than, than)) != holds_enough:
                return False
    if price := line.get("spent_this_round"):
        paid = _spent_this_round(engine, owner, price["resource_id"])
        if price.get("plus_states") and engine.state.current_actor_id == owner.entity_id:
            paid += sum(_holds_state(engine, owner, name) for name in price["plus_states"])
        if paid < price["least"]:
            return False
    if line.get("walked_ft") == "over_half_speed":
        if not _in_state(engine, owner, owner, "hurried"):
            return False
    elif line.get("walked_ft"):
        feet = walked_ft(engine, owner)
        if line.get("credit") and subject and engine.state.current_actor_id == owner.entity_id:
            from .typed_executor import active
            held = active(engine, subject, line["credit"])
            if held and held.source_actor_id == owner.entity_id:
                feet += held.data["holds"]
        if feet < line["walked_ft"]:
            return False
    if line.get("straight_ft") and straight_ft(engine, owner) < line["straight_ft"]:
        return False
    if line.get("prepared"):
        from .prepared_attack import waits

        if not waits(owner, line):
            return False
    return not (line.get("while") and not _holds_state(engine, owner, line["while"])
                or line.get("unless") and _holds_state(engine, owner, line["unless"])
                or line.get("own_turn") and engine.state.current_actor_id != owner.entity_id
                or line.get("self") and not _in_state(engine, owner, owner, line["self"]))


def _answered_with(engine: Any, owner: Any, attacker: Any, abilities: list[str], unrolled: bool) -> bool:
    """Whether the owner used one of these abilities on the attack being settled: declared before its roll, or after it."""
    from .typed_reactions import _typed

    rolls, roll_id = int(unrolled), None  # a miss before the roll still settles the declared attack
    for event in reversed(engine.events):
        if (event.event_type == "REACTION_RESOLVED" and event.actor_id == owner.entity_id
                and (event.source_definition_id in abilities or event.payload.get("stands_for") in abilities or _typed(engine, event.source_definition_id).get("stands_for") in abilities)
                and attacker.entity_id in event.target_ids and rolls == (event.payload.get("checkpoint") in ("ATTACK_DECLARED", "D20_PENDING"))):
            return True
        if (event.event_type == "D20_REWRITTEN" and event.source_definition_id in abilities
                and event.payload["user_id"] == owner.entity_id and event.payload["result"]["roll_id"] == roll_id):
            return True
        if event.event_type == "ATTACK_ROLLED" and event.actor_id == attacker.entity_id and not event.payload.get("kept_roll"):
            rolls, roll_id = rolls + 1, event.payload["roll_id"]
        if rolls == 2 or event.event_type == "TURN_STARTED":
            return False
    return False


def beside_own_zone(engine: Any, owner: Any, who: Any) -> bool:
    """In, or within 5 feet of, any area of the owner."""
    from . import zones

    return touches(engine, who, [zone for zone in zones.typed_zones(engine) if zone.owner_id == owner.entity_id])


def near(engine: Any, owner: Any, who: Any, area: str, feet: int | None = None) -> bool:
    """In, or beside, an area of the owner of this name or a creature of the owner that counts as one. With ``feet``: within
    that many of it, or of a creature that bears the owner's mark of this name."""
    from . import summons, zones
    from .typed_executor import bears_mark

    return touches(engine, who, zones.owned(engine, owner, area), feet or 5) or any(
        engine._distance_actor_to_actor(one, who) <= (feet or 5) for one in summons.counted_as(engine, owner, area)) or feet is not None and any(
        bears_mark(one, owner.entity_id, area) and engine._distance_actor_to_actor(one, who) <= feet for one in engine.state.actors.values())


def _on_ground(engine: Any, who: Any, kinds: set[str], beside: int) -> bool:
    """Whether an area or map ground of one of these kinds is where it stands, or up to that many squares beside it: by the name of
    its terrain, by its material, by a word of the area's own name ("Smoke Pellet"), or by the damage type it deals."""
    from . import terrain_materials, zones

    def dealt(rows: Any) -> set[str]:
        if isinstance(rows, dict):
            own = {str(kind).lower() for kind in rows.get("damage_types") or ()} if rows.get("type") == "damage" else set()
            return own.union(*map(dealt, rows.values()))
        return set().union(*map(dealt, rows)) if isinstance(rows, (list, tuple)) else set()

    def words(zone: Any) -> set[str]:
        profile = zone.trigger_profile
        named = [*(profile.get("terrain") or ()), *(str((profile.get(part) or {}).get("material")) for part in ("wall", "visual"))]
        return dealt(profile).union(str(profile.get("name")).lower().replace("-", " ").split(), *(name.split() for name in named))

    if touches(engine, who, [zone for zone in zones.typed_zones(engine) if kinds & words(zone)], beside * engine.grid.square_size_ft):
        return True
    x, y, z = who.position.x, who.position.y, who.position.z
    return any(kinds & {row["material"]} for dx in range(-beside, beside + 1) for dy in range(-beside, beside + 1)
               for row in terrain_materials.query(engine, (x + dx, y + dy, z)))


def natural_ground(engine: Any, at: Any, kind: str, feet: int = 0) -> bool:
    """Whether the map has ground of this kind (rules/terrain.json "natural_ground") within that many feet of this square: a floor
    or a named terrain it is drawn with, a tree, or an object of such a material."""
    from .zones import terrain_rules

    names, reach = set(terrain_rules()["natural_ground"][kind]), feet // engine.grid.square_size_ft
    document, x, y = engine.battlefield_document or {}, at.x, at.y
    close = lambda cell: max(abs(cell[0] - x), abs(cell[1] - y)) <= reach  # noqa: E731
    if kind == "support" and (any(close(cell) for cell in engine.grid.blocked) or any(
            not obj.destroyed and obj.object_kind in names and close((obj.position.x, obj.position.y)) for obj in engine.state.objects.values())):
        return True
    if kind == "water" and any(close(cell) for cell in engine.grid.terrain_spans.get("WATER", {})):
        return True
    grounds = document.get("grounds") or ()
    if any(close(cell) for row in grounds if row["name"] in names for cell in row["cells"]):
        return True
    if document.get("base_ground") in names:  # what shows wherever nothing else is drawn
        drawn = {tuple(cell) for row in grounds for cell in row["cells"]}
        if any((i, j) not in drawn for i in range(max(0, x - reach), min(engine.grid.width, x + reach + 1))
               for j in range(max(0, y - reach), min(engine.grid.height, y + reach + 1))):
            return True
    return any(not thing.destroyed and (thing.component or {}).get("material") in names and close((thing.position.x, thing.position.y)) for thing in engine.state.objects.values())


def touches(engine: Any, who: Any, areas: list[Any], feet: int = 5, cells: list[tuple[int, int, int]] | None = None) -> bool:
    from . import zones

    if not areas:
        return False
    reach, grid = feet // engine.grid.square_size_ft, engine.grid
    around = [who.position.model_copy(update={"x": i, "y": j, "z": z})
              for x, y, z in cells or [(who.position.x, who.position.y, who.position.z)]
              for i in range(max(0, x - reach), min(grid.width, x + reach + 1)) for j in range(max(0, y - reach), min(grid.height, y + reach + 1))]
    return any(zones._inside(engine, who, zone, at) for zone in areas for at in around)


def _costs_cp(engine: Any, event: dict[str, Any]) -> bool:
    action = engine.action_catalog.get(event.get("source_id"))
    paid = ((event.get("typed") or {}).get("numbers") or {}).get("_cp_cost")  # a menu's own button is known by its ability's id
    return bool(paid) or any(resource in CP_POOLS for resource, _amount in getattr(action, "costs", ()))


def _between(start: Any, end: Any) -> list[tuple[int, int, int]]:
    """The spaces a straight shot passes, both ends included."""
    steps = max(abs(end.x - start.x), abs(end.y - start.y), abs(end.z - start.z), 1)
    return [tuple(round(getattr(start, axis) + (getattr(end, axis) - getattr(start, axis)) * step / steps) for axis in "xyz")
            for step in range(steps + 1)]


def _provokes(engine: Any, owner: Any, mover: Any) -> bool:
    from .typed_reactions import opportunity_permitted_against

    return opportunity_permitted_against(engine, owner, mover, uses_reaction=False)


def path_near(engine, owner, actor, subject, near):
    """Whether the straight way from ``actor`` to ``subject`` passes ``near["feet"]`` from an area ``near["area"]`` of the owner."""
    from . import zones

    return touches(engine, actor, zones.owned(engine, owner, near["area"]), near["feet"], _between(actor.position, subject.position))


def weapon_stamp(engine, owner, label, event):
    from .typed_reactions import _typed
    from .weapon_delivery import weapon_identity
    source = event.get("source_id")
    arm = getattr(engine, "_struck_with", {}).get(source) or source
    key = weapon_identity(engine, arm, _typed(engine, arm), getattr(engine.action_catalog.get(arm), "parameters", None))
    from .item_charges import held_possessions, stamps
    held = stamps(owner, label)
    return next(((owner, held[item["object"]]) for item in held_possessions(engine, event["actor"])
                 if item.get("weapon_action") == key and item["object"] in held), None)


def fits(engine: Any, owner: Any, line: dict[str, Any], event: dict[str, Any]) -> bool:
    """Whether the event is one the line names. ``had_condition: "hidden"`` checks the subject before damage;
    ``as: {"fire": ["flame"]}`` maps damage to the names in ``kept``; ``approached_ft: 10`` counts steps closer to its subject."""
    from .paid_relocation import paid

    actor, subject = event.get("actor"), event.get("subject") or event.get("actor")
    if course := line.get("course"):
        from .movement_history import off_course
        if not off_course(engine, owner, actor, course):
            return False
    if line.get("other_source") and actor is subject:
        return False
    if name := line.get("successor"):
        from .object_interaction import successors
        if not successors(engine, owner, name):
            return False
    if line.get("across_water") and _in_state(engine, owner, actor, "in_water") == _in_state(engine, owner, subject, "in_water"):
        return False
    if not ready(engine, owner, line, subject):
        return False
    if line.get("see_source"):
        from .target_knowledge import can_see
        if not actor or not can_see(engine, owner, actor):
            return False
    if check := line.get("reaction_check"):
        row = engine._typed_answered_reaction["row"]
        if not any(check in (effect.get("name"), effect.get("reduction_check")) for effect in row["effects"]):
            return False
    if line.get("had_condition") and "condition:typed." + line["had_condition"] not in event["condition_ids_before"]:
        return False
    if line.get("approached_ft"):
        from .movement_history import approached_ft

        if approached_ft(engine, owner, subject) < line["approached_ft"]:
            return False
    if line.get("behind") and engine._distance_actor_to_actor(actor, owner) >= engine._distance_actor_to_actor(actor, subject):
        return False
    if line.get("around_face") is not None:
        from .effect_cover import FACE, face_cover

        if not any(held.condition_id == FACE for held in owner.conditions.values()) or bool(face_cover(engine, actor, owner)) is line["around_face"]:
            return False
    if line.get("by") and not _related(engine, owner, actor, line["by"]) or line.get("on") and not _related(engine, owner, subject, line["on"]):
        return False
    if line.get("apart_ft") and engine._distance_actor_to_actor(actor, subject) > line["apart_ft"]:
        return False
    if line.get("to_another") and actor is subject or line.get("accepted") and not event.get("accepted"):
        return False
    if line.get("helped"):
        from .deeds import helped

        if not helped(engine, subject, actor):
            return False
    if line.get("own_summon") and not _related(engine, owner, subject, line["own_summon"]):
        return False  # the event happens to the owner's own creature of this group
    if line.get("path_near") and not path_near(engine, owner, actor, subject, line["path_near"]):
        return False
    if line.get("near_summon"):  # {"summon": group, "within_ft": from the event's subject, "or_owner": true: or this near the owner}
        from .summons import nearest

        row = line["near_summon"]
        if nearest(engine, owner, row["summon"], subject, row.get("within_ft")) is None and not (
                row.get("or_owner") and engine._distance_actor_to_actor(owner, subject) <= row["within_ft"]):
            return False
    from .action_geometry import gap_ft

    for limit, who in (("within_ft", subject), ("by_within_ft", actor)):
        if line.get(limit) and gap_ft(engine, owner, who, line.get("or_mark")) > widest(engine, owner, line, limit):
            return False
    if line.get("by_beyond_ft") and gap_ft(engine, owner, actor) <= line["by_beyond_ft"]:
        return False
    if line.get("supernatural"):
        from .typed_reactions import _counts_as_mundane, _typed

        if _counts_as_mundane(engine, _typed(engine, event.get("source_id")), None, event.get("source_id")):
            return False
    if line.get("provoking") and (actor.turn_flags.get("disengaged") or not _provokes(engine, owner, actor)):
        return False
    if line.get("gait"):
        from .movement_steps import context

        if (event.get("gait") or context(engine, actor).get("mode")) not in line["gait"]:
            return False
    if line.get("line") and (event.get("line_owner") != owner.entity_id or line["line"] not in event["line"]):
        return False
    if "into" in line and (line["into"] == "creature") != (event.get("struck") is not None):
        return False
    if line.get("pool") and event.get("pool") != line["pool"]:
        return False
    if line.get("walled") and raised_barrier(engine, actor) is None:
        return False
    if line.get("gained_by") and event.get("gained_by") not in line["gained_by"]:
        return False
    if line.get("support") and event.get("support") != line["support"]:
        return False
    if any(line.get(limit) for limit in ("weapon", "scoped", "powered", "of", "prepared_by_me", "aspects", "with", "without", "paid", "technique", "supernatural", "modified_by", "tagged", "opened", "plain")) or line.get("powered") is False:
        from .action_availability import is_opened
        from .chosen_system import system_of
        from .factory_compiler import with_aspect_weapon
        from .typed_reactions import _aspect, _source_attack_kinds, _typed

        typed = event.get("typed") or _typed(engine, event.get("via") or event.get("source_id"))  # via: the action that delivered a named rider
        aspect = typed.get("aspect") or _aspect(event.get("source_id"))
        ability = str(event.get("source_id")).removeprefix("passive:").split("+")[0]
        # A power that strikes with a weapon in hand counts as an attack with that weapon.
        arm = _typed(engine, getattr(engine, "_struck_with", {}).get(event.get("source_id"))) or typed
        attack = WEAPON_ATTACKS & _source_attack_kinds(arm)
        if line.get("supernatural"):
            origin = typed.get("source") or ability
            if not (typed.get("aspect") or typed.get("forged_from") or origin.startswith(("tianxia.", "insight.", "treasure:"))):
                return False
        if line.get("technique") and (not typed or typed.get("weapon") and not typed.get("delivered_by")):
            return False
        if line.get("dealt_aspects") and _typed(engine, event.get("dealt_by")).get("aspect") not in line["dealt_aspects"]:  # the aspect of what dealt the damage
            return False
        if line.get("weapon") and not attack \
                or line.get("prepared_by_me") and typed.get("prepared_by") != [owner.entity_id, line["prepared_by_me"]] \
                or line.get("aspects") and not (aspect and line["aspects"] == ["any"] or aspect in line["aspects"]
                                             or system_of(str(typed.get("source") or ability)) in line["aspects"] or any(with_aspect_weapon(typed, own) for own in line["aspects"])) \
                or line.get("with") and not (_struck_with(engine, event["struck_with"], set(line["with"])) if event.get("struck_with") else suits(event.get("strike") or arm, set(line["with"]), actor)) \
                or line.get("without") and (weapon_words(event.get("strike") or arm) | attack) & set(line["without"]) \
                or line.get("of") and not ((_names(typed) | _names(arm) | {ability}
                                            | {"path_feature" if is_path_or_subpath_feature(event.get("source_id")) else None}) & set(line["of"])
                                           or not event.get("ranged") and suits(event.get("strike") or arm, {w[6:] for w in line["of"] if str(w).startswith("melee:")})) \
                or line.get("plain") and typed.get("grown") \
                or line.get("modified_by") and not {(typed.get("modifier") or {}).get(key) for key in ("id", "name")} & set(line["modified_by"]) \
                or line.get("powered") is not None and line["powered"] != bool(typed.get("qi_powered") or _costs_cp(engine, event)) \
                or line.get("tagged") and not any(word in tag for tag in typed.get("tags") or () for word in line["tagged"]) \
                or line.get("opened") and not is_opened(actor, str(typed.get("source") or event.get("source_id")), aspect) \
                or line.get("scoped") and not in_scope(engine, owner, {**typed, "aspect": aspect}):
            return False
        if line.get("paid") and not (any(pool in CP_POOLS for pool in event["paid"]) if "paid" in event else _cp_cost(engine, event.get("via") or event.get("source_id"))):
            return False
    if line.get("seen_target") and (not event.get("first") or event["first"] is actor or not event["typed"].get("requires_seen_target")):
        return False
    if act := line.get("action"):
        if event.get("action") not in (act if isinstance(act, (list, tuple, set)) else (act,)):
            return False
    if line.get("method") and not {event["method"], event["method"].split(":")[0]} & set(line["method"]):
        return False
    if line.get("recorded_in"):
        from .concentration import technique_of
        from .typed_executor import active

        held = active(engine, owner, line["recorded_in"])
        if not held or event["source_id"] != technique_of(engine, held.data["rule"]["recorded"]):
            return False
    if line.get("weapon_of_actor") and not weapon_stamp(engine, owner, line["weapon_of_actor"], event):
        return False
    if line.get("weapon_of"):
        from .typed_executor import active
        from .typed_reactions import _typed
        from .weapon_delivery import weapon_identity

        chosen, source = active(engine, owner, line["weapon_of"]), event.get("source_id")
        arm = getattr(engine, "_struck_with", {}).get(source) or source  # a power or a Reaction strikes with a weapon in hand
        if chosen is None or weapon_identity(engine, arm, _typed(engine, arm), getattr(engine.action_catalog.get(arm), "parameters", None)) not in (chosen.data.get("weapons") or [chosen.data["weapon"]]):
            return False
    if line.get("other_weapon"):
        arms = arms_used(engine, actor, this_turn=line["other_weapon"] == "this_turn", upto=event.get("source_id"))
        before = [actor.turn_flags.get("delivered_with")] if line["other_weapon"] == "delivered" else arms[1:2]
        if not arms or before in ([], [None], arms[:1]):
            return False
    if "new_weapon" in line and line["new_weapon"] == _hit_with_before(engine, actor, event.get("source_id")):
        return False
    if "new_family" in line and line["new_family"] != _changed_family(engine, actor, subject if line.get("on_it") else None):
        return False
    if line.get("new_aspect") and not _changed_aspect(engine, actor, line):
        return False
    if "attack" in line or line.get("strikes"):
        from .typed_reactions import _typed
        from .typed_executor import _walk_rows

        does = {row.get("type") for row in _walk_rows((event.get("typed") or _typed(engine, event.get("source_id"))).get("effects"))}
        if ("attack" in line and line["attack"] != event.get("attack", "attack" in does)
                or line.get("strikes") and not (event.get("attack") or does & {"attack", "damage", "save"})):
            return False
    if "slows" in line:  # whether what did it already reduces Speed by its own words
        from .typed_reactions import _typed
        from .typed_executor import _walk_rows

        rows = _walk_rows((event.get("typed") or _typed(engine, event.get("source_id"))).get("effects"))
        if line["slows"] != any(row.get("type") == "speed" and int(row.get("flat") or 0) < 0 for row in rows):
            return False
    if "cost_most" in line or "cost_least" in line:
        cost = _cp_cost(engine, str(event.get("via") or event.get("source_id")).split("+free")[0])
        most = line.get("cost_most")
        if cost < line.get("cost_least", 0) or most is not None and cost > (owner.proficiency_bonus if most == "pb" else most):
            return False
    if line.get("kept"):
        from .kept_kinds import kept

        if line.get("as"):
            flight = in_flight(engine)
            names = {event["damage_type"].lower()} if event.get("damage_type") else {
                name.removeprefix("damage:").rsplit(".", 1)[-1] for name in brings(flight.typed if flight else event.get("typed"))}
            kinds = {kind.upper() for name in names for kind in line["as"].get(name, ())}
            if not kinds and line.get("or"):
                kinds.add(line["or"].upper())
        else:
            kinds = {event["damage_type"]}
        if kinds.isdisjoint(kept(engine, owner, line["kept"])):
            return False
    if line.get("item") and ".treasure.consumable." not in str(event.get("source_id")):
        return False
    if line.get("voice"):
        from .speech import record_needs_voice, needs_voice

        source = event.get("source_id")
        action = engine.action_catalog.get(source)
        if not (needs_voice(action) if action else record_needs_voice(source)):
            return False
    if line.get("moves"):
        from .typed_reactions import _typed

        if not any(row.get("type") in ("movement", "teleport", "speed") and row.get("applies_to", "self") == "self"
                   for row in _typed(engine, event.get("source_id")).get("effects") or ()):
            return False
    if line.get("forces_save"):
        from .typed_reactions import _typed

        if not any(row.get("type") == "save" and str(row.get("ability")).upper() in line["forces_save"]
                   for row in _typed(engine, event.get("source_id")).get("effects") or ()):
            return False
    if line.get("from_save") and not _failed_save(engine, subject, event.get("source_id"), line["from_save"]):
        return False
    if "area" in line:
        flight = in_flight(engine)
        shape = (flight.typed if flight else event.get("typed") or {}).get("area") or {}
        if bool(shape.get("size_ft")) != bool(line["area"]) or isinstance(line["area"], list) and shape.get("shape") not in line["area"]:
            return False
    if line.get("alone") is not None:  # only one creature is its target; a weapon attack never has more
        flight = in_flight(engine)
        if (not flight or len(flight.targets) == 1) != line["alone"]:
            return False
    if line.get("augments"):
        from .typed_reactions import _typed

        used = set(_typed(engine, event.get("source_id")).get("augments") or ())
        if not all(used & set(group) for group in line["augments"]):
            return False
    if line.get("recordable") or line.get("expresses"):
        from .kept_kinds import traits
        from .typed_executor import active
        from .typed_reactions import _technique_types

        pending = getattr(engine, "_typed_pending_technique", None)
        if not pending:
            return False
        used = pending["context"].typed
        if line.get("recordable") and not (_technique_types(used) or traits(used)):
            return False
        if pool := line.get("expresses"):
            entry = active(engine, owner, "kept_" + pool)
            area = used.get("area") or {}
            trait = entry.data.get("trait", {}) if entry else {}
            shape = trait.get("shape")
            suitable = area.get("size_ft") and area.get("shape") != shape if shape else _technique_types(used)
            if not entry or not suitable and trait.get("applies_to") != "self":
                return False
    if line.get("carries") and not _carries(engine, line["carries"], event):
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
    if "pushed" in line and line["pushed"] != event.get("pushed"):
        return False
    if any(line.get(limit) and not event.get(limit) for limit in ("blocked", "rose")):
        return False
    if line.get("again") and not event.get("again"):  # a mark it already bore is placed anew
        return False
    if line.get("roll_kinds") and event.get("roll_kind") not in line["roll_kinds"]:
        return False
    if line.get("natural") and not shows(event.get("natural"), line["natural"]):
        return False
    if line.get("least") and int(event.get("amount") or 0) < (line["numbers"]["pb"] if line["least"] == "pb" else
                                                              (subject.current_hp + 1) // 2 if line["least"] == "half_hp" else line["least"]):
        return False
    if "below" in line and event["amount"] >= line["below"]:
        return False
    if "beyond" in line and int(event.get("amount") or 0) <= line["beyond"]:
        return False
    if line.get("spent") and not {*([line["spent"]] if isinstance(line["spent"], str) else line["spent"])} & {*(event.get("spent") or paid(engine, actor))}:  # a resource id, or any of several
        return False
    if line.get("harmed") and not event.get("harmed"):
        return False
    if line.get("to_zero") is not None and (event.get("left") == 0) is not line["to_zero"]:  # "damage_reduced": nothing (false: something) is left of the damage
        return False
    if line.get("already_bloodied") and (subject.current_hp + event["amount"]) * 2 > subject.maximum_hp:
        return False
    if line.get("farther"):
        from .movement_history import latest_start
        if engine._distance_actor_to_actor(owner, actor) <= engine._distance_actor_to_cell(owner, latest_start(engine, actor)):
            return False
    if line.get("to_bloodied") and not event["subject"].current_hp * 2 <= event["subject"].maximum_hp < (event["subject"].current_hp + event["amount"]) * 2:
        return False
    if line.get("gift_gone"):
        from .temp_hp_terms import held_grant
        grant = event.get("absorbed") and not subject.temporary_hp and held_grant(engine.events, subject.entity_id)
        if not grant or next(e.actor_id for e in reversed(engine.events) if e.sequence == grant[2]) != owner.entity_id:
            return False
    if line.get("to_half") and event.get("amount", 0) < event.get("left", 0):  # "damage_reduced": at least half of it was stopped
        return False
    if line.get("margin") and _margin(engine, actor) > line["margin"]:
        return False
    if line.get("short_by") and _short_by(engine, actor, event) < line["short_by"]:
        return False
    if "advantage" in line or "disadvantage" in line:
        mode = event["mode"] if "mode" in event else _attack(engine, actor)[0].payload.get("mode")
        if any((mode == key.upper()) != line[key] for key in ("advantage", "disadvantage") if key in line):
            return False
    if line.get("weakest") and (event["ability"] not in line["weakest"] or subject.saving_throws.get(event["ability"], 0)
                                > min(subject.saving_throws.get(ability, 0) for ability in line["weakest"])):
        return False
    if "hindered" in line:
        roll = _attack(engine, actor)[0].payload
        if (roll.get("mode") == "DISADVANTAGE" or bool(roll.get("cover_bonus"))) != line["hindered"]:
            return False
    if line.get("lasting"):
        from .technique_interception import lasts
        from .typed_reactions import _typed

        ended = event.get("source_id") if event.get("kind") == "effect_ended" else None
        if not lasts((event.get("typed") or _typed(engine, ended or getattr(engine, "_active_action_source_id", ""))).get("duration")):
            return False
    if line.get("answered_with") and not _answered_with(engine, owner, actor, line["answered_with"], (event.get("attack_spec") or {}).get("unrolled", False)):
        return False
    if line.get("hits") and line["hits"].get("origins") and len(set(arms_used(engine, owner, subject, group=line["hits"]["group"]))) < line["hits"]["origins"]:
        return False
    if line.get("hits") and line["hits"].get("weapons") and len(set(arms_used(engine, owner, subject, this_turn=True))) < line["hits"]["weapons"]:
        return False
    if line.get("hits") and line["hits"].get("least") and _hits(engine, owner, subject, line["hits"].get("of"), line["hits"].get("anyone")) < line["hits"]["least"]:
        return False
    if line.get("hits") and line["hits"].get("foes") and len(_foes_damaged(engine, owner) | {subject.entity_id}) < line["hits"]["foes"]:
        return False
    if line.get("unseen") and not (line.get("or_self") and _in_state(engine, owner, actor, line["or_self"])):
        senses = _attack(engine, actor)[0].payload if event.get("kind") == "own_hit" else perception(engine, actor, subject)
        if not senses.get("unseen") and not (line.get("or_unheard") and senses.get("unheard")):
            return False
    if line.get("types"):
        from .typed_reactions import _technique_types, _typed

        if not {str(event["damage_type"]).lower()} & {*line["types"]} if event.get("damage_type") else \
                not {*_technique_types(_typed(engine, event.get("source_id")))} & {*line["types"]}:
            return False
    if "same_type" in line and line["same_type"] is not _same_type(engine, event):
        return False
    if line.get("type_state"):
        no, name = ("not ", line["type_state"][4:]) if line["type_state"].startswith("not ") else ("", line["type_state"])
        if not _in_state(engine, owner, owner, f"{no}{name}_{event.get('damage_type') or event.get('condition')}".lower()):
            return False
    if line.get("ended_on_save") and not event.get("ended_on_save"):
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
        if count(engine, owner, subject, line["mark"]) < line["mark_count"]:
            return False
    if line.get("kinds"):
        from .creature_types import matches

        return matches(subject, line["kinds"])
    return True
