"""Why a button is refused, naming the thing that is missing.

A candidate rule answers only yes or no.  Each one has its sentence here, read from the same data the rule reads;
``action_legality.plugin_denial`` asks for it while it explains a refusal.  A new rule needs a line in ``_why``.
"""
from __future__ import annotations

import re
from typing import Any

from .condition_names import condition_label
from .event_filters import _any_of
from .resource_labels import resource_name

# State words that describe the creature itself ("be Restrained"); any other unknown word is a state or ability that must be up.
_ADJECTIVES = frozenset(
    "asleep bleeding blessed bloodied blinded bound buried charmed concentrating cursed deafened drowsing drowsy flying "
    "frightened grappled grappling hidden incapacitated invisible lawful mounted obscured paralyzed petrified poisoned "
    "possessed possessing prone restrained silenced sleeping stunned unconscious uphill".split())
# The fixed words of event_filters._in_state, as what follows "must".
_PHRASES = {
    "aboard": "be taken along by whoever offers this", "pushing_the_wheelbarrow": "have somebody in the wheelbarrow",
    "acting": "be on your turn", "airborne enemy": "be an enemy in the air", "ally": "be an ally", "answer available": "still have your paired strike",
    "area_up": "have an area of yours standing", "armed": "be holding a weapon", "armor nearby": "have armor within 5 feet",
    "armored": "wear armor", "creature_attachment": "be carried by another", "flying": "be flying", "ringing metal": "carry ringing metal",
    "at a threshold": "stand at a door, gate, window or area edge", "before attacks": "not have attacked yet this turn",
    "began_surprised": "have started the fight surprised", "below_half": "be below half its Hit Points",
    "beside_ally": "have an ally within 30 feet", "beside_object": "have an object beside you", "beside_obstacle": "stand beside an obstacle",
    "beside_wall": "have a wall or other solid face in reach", "breath_dependent": "need to breathe",
    "bright light": "be in bright light", "can guard with charge": "have a charged guard", "can hide": "be able to hide",
    "can strike with charge": "have a charged weapon to strike with", "can_react": "still have your Reaction",
    "cannot_heal": "be unable to heal", "caught": "be a target of the technique being used", "charge nearby": "have a charged item within 5 feet",
    "cl under quarter": "be under a quarter of your Cultivation Level", "commanding": "have a war standard up or a called creature fighting for you",
    "covered": "be behind cover from an enemy", "cracked_weapon": "hold a cracked weapon", "crossed": "be an enemy you moved through this turn",
    "crossed a threshold": "have just crossed a door, gate, window or area edge", "crossed enemy": "have moved through an enemy this turn",
    "damaged this fight": "have been damaged by you this fight", "damaged this turn": "have been damaged by you this turn",
    "dashed": "have Dashed this turn", "departed": "have moved away from you", "dodge": "be Dodging", "dodging": "be Dodging",
    "down": "be at 0 Hit Points", "draw range": "be within your drawing range", "empty_handed": "have an empty hand", "enemy": "be an enemy",
    "fewer hp": "have fewer Hit Points than you", "focused": "hold Martial Focus", "fooled": "be fooled by your false images",
    "free_hand": "have a free hand", "friend": "be you or an ally", "grounded": "stand on the ground",
    "has implement": "carry an implement that can take a charge", "has prisoner": "be holding a prisoner",
    "hampered": "be under a hostile effect", "hears": "be able to hear you", "hearing": "be able to hear you", "heavy_armor": "wear heavy armor",
    "held": "be held by you", "held reach": "be within your reach", "hemmed": "be within reach of two of your side",
    "holding harm": "have Held Harm waiting", "holding vessel": "hold a vessel", "hovering": "be hovering", "hit die left": "have a Hit Die left", "wheels 3": "have three open Wheels",
    "holding harm": "have Held Harm waiting", "holding vessel": "hold a vessel", "hovering": "be hovering",
    "dangerous ground beside": "be within 5 feet of ground that harms whoever enters it", "concentrating a round on music": "have Concentrated on a Music technique for a full round",
    "hurried": "have moved more than half your Speed", "hurt_team": "have damaged you or an ally since your last turn",
    "hurt_us": "have damaged you since your last turn", "illuminated": "be lit",
    "in_line": "stand beside an ally", "in_metal": "be in metal armor or behind a metal Shield", "bears_metal": "carry or wear metal",
    "bears_wood": "carry a weapon that is not metal", "in_solid": "be inside something solid", "in_strike_reach": "be within your weapon's reach", "within half reach": "be nearer than half your weapon's reach",
    "in_water": "be in water", "came into water": "have just entered water", "left water": "have just left water",
    "known personally": "be known to you personally", "lamplight": "be in lamplight", "settlement": "be in a settlement",
    "storm": "be in a storm", "outdoors": "be outdoors", "last_standing": "be the last of your side still up",
    "light_worn_only": "carry only light things", "linked": "share a benefit with an ally", "living": "be alive",
    "living enemy": "be a living enemy", "low_light": "be in dim light or darkness", "lower_cl": "have a lower Cultivation Level than you",
    "lower_realm": "be of a lower Mythic Realm than you", "magical_darkness": "be in magical darkness", "marked": "bear a mark of yours",
    "medium_size": "be Medium", "metal_armor": "wear metal armor", "misled": "not see through to your true body",
    "mount_ready": "ride a mount that has not acted this turn", "near_ally": "have an ally within 5 feet", "on_foot": "have no Fly or Swim Speed",
    "openable": "have a closed system you can force open", "other_form": "have another Weapon Form to strike with",
    "out_of_reach": "have no enemy you could walk up to this turn", "paired": "hold a pair of weapons",
    "passenger": "be small enough to ride along", "passenger nearby": "have an ally beside you small enough to carry",
    "prepared": "have spent your last turn in place", "pressed_us": "have harmed, moved or hampered you since your last turn",
    "reaction spent": "have used your Reaction", "bonus action spent": "have used your Bonus Action", "sealed": "have a cultivation system suppressed",
    "seen by companion": "be seen by an ally", "sees enemy": "see an enemy", "self": "be you", "sheltered": "be behind cover from an enemy",
    "shielded": "hold a Shield", "shieldless": "hold no Shield", "speed 0": "have Speed 0", "spent": "have no Cultivation Points left",
    "no_cp": "have no Cultivation Points left", "spent_half": "be below half your Cultivation Points",
    "spirit_body": "be a ghost, a spirit or another bodiless creature", "stalking": "be hidden or stalking",
    "standard in hand": "hold your standard", "standing in danger": "stand in a dangerous area", "still": "not have moved since your last turn",
    "struck_with_cracked": "have last attacked with a cracked weapon", "summoned": "be a commanded creature", "surprised": "be surprised",
    "team": "be you or an ally", "teleport_barred": "be unable to teleport", "temp_hp": "have temporary Hit Points",
    "three quarters cover": "have three-quarters cover", "unacted": "not have had a turn yet", "unarmored": "wear no armor",
    "under_mount": "be smaller than the mount", "unheard": "be out of your hearing", "unmounted": "not be mounted",
    "unmoved": "not have moved this turn", "unseen": "be out of your sight", "unsighted": "not see you", "unwounded": "be at full Hit Points",
    "wounded": "have lost Hit Points",
}
_NOT = {"unseen": "be in your sight", "unsighted": "see you", "unheard": "be in your hearing", "unmoved": "have moved this turn",
        "unacted": "have had a turn", "still": "have moved since your last turn", "unmounted": "be mounted"}


def _name(slug: Any) -> str:
    """A state, mark or area as the player reads it."""
    text = str(slug).strip().lstrip("$")
    if text.startswith("resource:"):
        return resource_name(text)
    if "," in text:
        return _or([_name(part) for part in text.split(",")])
    if any(letter.isupper() for letter in text):
        return text
    if " " in text:
        return " ".join(word if word in ("of", "the", "and", "a", "at", "in", "on", "to") else word.capitalize() for word in text.split())
    return condition_label("condition:typed.state." + text.replace("_s_", "'s_"))


def _or(parts: list[str]) -> str:
    parts = list(dict.fromkeys(parts))
    return parts[0] if len(parts) == 1 else f"{', '.join(parts[:-1])} or {parts[-1]}"


def _either(parts: list[str]) -> str:
    """"be A, B or C" rather than "be A or be B or be C"."""
    head = parts[0].partition(" ")[0] + " "
    if all(part.startswith(head) for part in parts):
        parts = [parts[0], *(part[len(head):] for part in parts[1:])]
    return _or(parts)


def _your(area: str) -> str:
    name = _name(area)
    return name if name.split()[0].lower() in ("a", "an", "the") else f"your {name}"


def _item(record: str) -> str:
    from factory_authoring.record_display import record_display

    return record_display(record)["title"]


def _shape(record: str, number: str) -> str:
    """"use <ability> as its <option>": one printed option of an ability, by its place in the list."""
    from .typed_numbers import authority_mechanics

    ability = authority_mechanics()[record]
    return f"use {ability['name']} as its {ability['options'][int(number)]['label'].partition(' (')[0]}"


def _marks(count: str, mark: str) -> str:
    name = " or ".join(_name(one).removesuffix(" Mark") for one in mark.split("+"))
    if count == "pb":
        return f"bear as many of your {name} marks as your Proficiency Bonus"
    return f"bear {count} of your {name} marks" if count else f"bear your {name} mark"


def _near_one(side: str, count: str | None, feet: str, held: str) -> str:
    kind = ("allies" if count else "an ally") if side.startswith("friend") else ("enemies" if count else "an enemy")
    return f"have {count + ' ' if count else ''}{kind} within {feet} feet (that creature must {need(held)})"


def _group(feet: str, group: str, count: str | None) -> str:
    if feet == "command":
        return f"command {count or 1} {_name(group)}"
    return f"have your {_name(group)}" + ("" if feet == "0" else f" within {feet} feet")


# The parametrized words: (pattern, what follows "must").
_FORMS = tuple((re.compile(pattern), said) for pattern, said in (
    (r"marked places (\d+) (\d+) (.+)", lambda n, feet, mark: f"have marked {n} place{'' if n == '1' else 's'} within {feet} feet with your {_name(mark)}"),
    (r"marked (?:(\d+|pb) )?(.+)", lambda n, mark: _marks(n or "", mark)),
    (r"(friends?|foes?) (?:(?<=s )(\d+) )?(\d+) (.+)", _near_one),
    (r"with (\d+|command) (\S+)(?: (\d+))?", _group),
    (r"kind (.+)", lambda kind: "be alive" if kind == "living" else f"be {'an' if kind[0] in 'aeiou' else 'a'} {kind.replace('_', ' ')}"),
    (r"inside friendly (.+)", lambda area: f"be inside an allied {_name(area)}"),
    (r"inside eyes (.+)", lambda area: f"be inside the ring of {_your(area)}"),
    (r"inside (?:my )?any", lambda: "be inside one of your areas"),
    (r"inside (?:my )?(.+)", lambda area: f"be inside {_your(area)}"),
    (r"near origin (\d+) (.+)", lambda feet, mark: f"be within {feet} feet of where your {_name(mark)} was placed"),
    (r"strayed (\d+) (.+)", lambda feet, name: f"be more than {feet} feet from where it was {_name(name)}"),
    (r"(?:near|by|object) (\d+) (.+)", lambda feet, name: f"be within {feet} feet of {_name(name)}"),
    (r"near (.+)", lambda area: f"be in or beside {_your(area)}"),
    (r"within (\d+)", lambda feet: f"be within {feet} feet"),
    (r"connected \d+ \d+ (.+)", lambda area: f"be near a linked {_name(area)}"),
    (r"departure (\d+) (.+)", lambda feet, area: f"teleport from within {feet} feet of {_your(area)}"),
    (r"severity (\d+)(?: (.+))?", lambda level, name: f"be in your {_name(name or 'weather')} of Severity {level} or worse"),
    (r"standing (\d+) (.+)", lambda n, area: f"have {n} {_name(area)} standing"),
    (r"standing (.+)", lambda area: f"have {_your(area)} standing"),
    (r"ringed (\d+) (.+)", lambda n, area: f"have {n} of your {_name(area)} around it"),
    (r"(closed|enclosed) (.+)", lambda how, area: f"be enclosed by your {_name(area)}"),
    (r"entered (.+)", lambda area: f"have just entered {_your(area)}"),
    (r"left (.+)", lambda area: f"have just teleported out of {_your(area)}"),
    (r"end_of_trail (.+)", lambda area: f"have walked along {_your(area)}"),
    (r"separated (\d+) (.+)", lambda feet, name: f"be more than {feet} feet from the other end of your {_name(name)}"),
    (r"partner (\d+) (.+)", lambda feet, mark: f"be within {feet} feet of the other bearer of your {_name(mark)} mark"),
    (r"(approached|orbited|departed) (.+)", lambda way, mark:
        f"have moved 10 feet or more {dict(approached='toward', orbited='around', departed='away from')[way]} {'you' if mark == 'me' else _your(mark)}"),
    (r"away from (.+)", lambda area: f"have moved away from {_your(area)}"),
    (r"previous (.+)", lambda state: f"have had to {need(state)} before its last step"),
    (r"neared (\d+)", lambda feet: f"be {feet} feet closer to you than at the start of your turn"),
    (r"wielding (.+)", lambda words: "be wielding " + " and ".join(
        ("no " + one[4:] if one.startswith("not ") else one) for one in words.replace("_", " ").replace(",", " or ").split("+"))),
    (r"my (.+)", lambda group: _PHRASES.get(group) or f"be your {_name(group)}"),
    (r"gave (.+)", lambda state: f"have {_name(state)} on somebody"),
    (r"owns mark (.+)", lambda mark: f"have placed your {_name(mark)} mark"),
    (r"(?:holds|holding) (\d+) (.+)", lambda n, pool: f"hold at least {n} {_name(pool)}"),
    (r"full of (.+)", lambda pool: f"have your {_name(pool)} full"),
    (r"alike (\d+) (.+)", lambda n, pool: f"keep {n} {_name(pool)} of one kind"),
    (r"distinct (\d+) (.+)", lambda n, pool: f"keep {n} {_name(pool)} of different kinds"),
    (r"kept (\S+) (.+)", lambda kind, pool: f"keep {_name(kind)} in your {_name(pool)}"),
    (r"struck (\d+)", lambda n: f"have made {'a weapon attack' if n == '1' else n + ' weapon attacks'} this turn"),
    (r"riders (\d+) (.+)", lambda n, group: f"have been hit with {n} different {group} riders this turn"),
    (r"moved (\d+)(?: in (.+))?", lambda feet, held: f"have moved at least {feet} feet this turn"),
    (r"(leapt|descended|passed) (\d+)", lambda how, feet:
        f"have {dict(leapt='leapt', descended='come down', passed='run along a wall for')[how]} at least {feet} feet this turn"),
    (r"charged (\d+)", lambda feet: f"have moved {feet} feet in a straight line this turn"),
    (r"charge (.+)", lambda feet: "be within reach of your charge"),
    (r"feet (\d+)", lambda feet: f"have at least {feet} feet of movement left"),
    (r"short by (\d+)", lambda feet: f"be reachable only with {feet} more feet of movement"),
    (r"natural (\d+) (.+)", lambda feet, kind: f"be {'on or beside' if feet == '0' else f'within {feet} feet of'} natural {kind}"),
    (r"(on|beside) ground (.+)", lambda where, kinds: f"stand {'on' if where == 'on' else 'next to'} {_name(kinds).lower()} ground"),
    (r"(?:cl below|lower) (\d+)", lambda n: f"be at least {n} Cultivation Levels below you"),
    (r"cl above (\d+)", lambda n: f"be at least {n} Cultivation Levels above you"),
    (r"at most (\d+) hp", lambda n: f"be at {n} Hit Point{'' if n == '1' else 's'} or fewer"),
    (r"can pay (\d+)", lambda n: f"have more than {n} Hit Points"),
    (r"charges (\d+)", lambda n: f"carry an item with at least {n} charge{'' if n == '1' else 's'}"),
    (r"beside (\d+)", lambda n: f"have {'an enemy' if n == '1' else n + ' enemies'} next to it"),
    (r"low (\d+)", lambda n: f"be no more than {n} feet above the ground"),
    (r"overhead (\d+)", lambda n: f"be at least {n} feet higher than you"),
    (r"beneath (\d+)", lambda n: f"be at least {n} feet lower than you"),
    (r"grounded (\d+)", lambda n: f"be no more than {n} feet above firm ground"),
    (r"side (.+)", lambda way: f"stand to your {way}"),
    (r"in_line (\d+)", lambda feet: f"stand within {feet} feet of an ally"),
    (r"above ally (\d+) (\d+)", lambda up, feet: f"be {up} feet above an ally within {feet} feet"),
    (r"corpse (\d+)", lambda n: f"have a corpse within {n} feet"),
    (r"crowded (\d+)", lambda n: f"have another enemy of yours within {n} feet"),
    (r"unwatched (\d+)", lambda n: f"have no enemy within {n} feet that can see you"),
    (r"guarded (\d+)", lambda n: f"have an ally of its own within {n} feet"),
    (r"barrier within (\d+)", lambda n: f"have a barrier within {n} feet"),
    (r"repairable (\d+)", lambda n: "have a damaged structure in reach"),
    (r"commander within (\d+)", lambda n: f"have its commander within {n} feet of you"),
    (r"mount moved (\d+)", lambda n: f"have ridden {n} feet on that mount this turn"),
    (r"larger (\d+)", lambda n: f"be at least {n} size{'s' if n != '1' else ''} larger than you"),
    (r"size (.+)", lambda size: f"be {size} or smaller"),
    (r"natural_armor (\d+)", lambda n: f"have natural armor of Armor Class {n} or more"),
    (r"(int|str) (\d+)", lambda which, n: f"have {dict(int='Intelligence', str='Strength')[which]} {n} or lower"),
    (r"(?:doubly )?(resists|immune) (.+)", lambda how, kind: f"{'resist' if how == 'resists' else 'be immune to'} {_name(kind)}"),
    (r"absent (.+)", lambda group: f"have a {_name(group)} away from the field"),
    (r"uncommanded (.+)", lambda group: f"have a {_name(group)} you have not commanded"),
    (r"beset (\d+) (.+)", lambda n, group: f"be within reach of {n} of your {_name(group)}"),
    (r"tied (.+)", lambda name: f"be tied by your {_name(name)}"),
    (r"tethered(?: to me)?", lambda: "be held by your tether"),
    (r"held by (\d+) (.+)", lambda feet, held: f"be held by someone within {feet} feet who must {need(held)}"),
    (r"held with (.+)", lambda name: f"be Grappled by your {_name(name)}"),
    (r"grappling \d+", lambda: "be grappling"),
    (r"lodged (.+)", lambda name: f"have your {_name(name)} lodged in it"),
    (r"other end (.+)", lambda name: f"hold the other end of your {_name(name)}"),
    (r"original of (.+)", lambda name: f"be the original of your {_name(name)}"),
    (r"stage (.+)", lambda name: f"have had {_name(name)} opened by you"),
    (r"owner (.+)", lambda state: need(state)),
    (r"any_ally (.+)", lambda held: f"have an ally (that ally must {need(held)})"),
    (r"any_enemy (.+)", lambda held: f"have an enemy (that enemy must {need(held)})"),
    (r"near_ally (.+)", lambda held: f"have an ally within 5 feet (that ally must {need(held)})"),
    (r"witnessed (\d+)", lambda n: "have witnessed an ability you can borrow"),
    (r"saved (.+)", lambda name: f"have made a {_name(name)} saving throw this turn"),
    (r"spent this turn (.+)", lambda pool: f"have spent {_name(pool)} this turn"),
    (r"paid (.+)", lambda pool: f"have paid {_name(pool)} for this technique"),
    (r"protected by (.+)", lambda name: f"be protected by {_name(name)}"),
    (r"blessed (\d+)", lambda n: f"have {n} beneficial effects"),
    (r"hit this turn(?: with (.+))?", lambda arm: f"have been hit by your {arm + ' weapon' if arm else 'attack'} this turn"),
    (r"hit (this round|in two rounds|this fight)", lambda when: f"have been hit by your attack {when.replace('in two rounds', 'in the last two rounds')}"),
    (r"your effect (.+)", lambda words: f"bear your {_either([_name(one) for one in words.split()])} effect"),
    (r"effect (.+)", lambda words: f"bear a {_either([_name(one) for one in words.split()])} effect"),
    (r"bears (.+)", lambda mark: f"bear a {_name(mark).removesuffix(' Mark')} mark"),
    (r"knows (.+)", lambda name: f"know {_name(name)}"),
    (r"borne \S+ ([^#\s]+)\S*", lambda item: f"have your {_item(item)} in hand or worn"),
    (r"debt \w+\.(\w+)\.\w+", lambda body: f"have harm waiting in your {_name(body.replace('_', ' '))}"),
    (r"[A-Z]+_BASE_([A-Z_]+)", lambda words: f"have {_name(words.lower().replace('_', ' '))} active"),
    (r"([^#\s]+#\w+)#opt(\d+)", _shape),
    (r"hurt_allies (.+)", lambda held: f"have damaged you or an ally since your last turn (that ally must {need(held)})"),
    (r"affected by (.+)", lambda families: "be under your " + _or(
        [_name(one) for one in families.split(",") if not one.isupper() and not one.startswith("TAL_")] or ["effect"])),
))


def need(state: Any) -> str:
    """A requirement state (event_filters._in_state's words) as what follows "must"."""
    if isinstance(state, dict):
        return f"be inside {_your(state['in_my_zone'])}"
    if isinstance(state, list):
        return " and ".join(dict.fromkeys(need(one) for one in state))
    state = str(state)
    head, _, rest = state.partition(" ")
    if head.isdigit() and rest.startswith("of "):
        return f"meet {head} of these: " + "; ".join(need(one) for one in rest[3:].split("|"))
    if "|" in state:
        return _either([need(one) for one in state.split("|")])
    if head == "not":
        return _NOT.get(rest) or "not " + need(rest)
    if state in _PHRASES:
        return _PHRASES[state]
    if state in _ADJECTIVES:
        return "be " + condition_label("condition:typed." + state)
    if state in _any_of():
        return _either([need(one) for one in _any_of()[state]])
    for pattern, said in _FORMS:
        if found := pattern.fullmatch(state):
            return said(*found.groups())
    return f"have {_name(state)} active"


def _held(actor: Any, key: str) -> str:
    """The conditions on the fighter whose rule is ``key``."""
    from .typed_executor import condition_rule_instances

    names = [condition_label(held.condition_id) for held, rule in condition_rule_instances(actor) if rule.get(key)]
    return " and ".join(dict.fromkeys(names)) or "A condition on you"


def _params(action: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    parameters = (action.parameters or {}) if action is not None else {}
    return parameters, parameters.get("typed") or {}


def _needs(engine, actor, candidate, action):
    needs = _params(action)[0].get("needs")
    if isinstance(needs, list) and needs and str(needs[0]).startswith("marked foes in range "):
        count, _, mark = needs[0][len("marked foes in range "):].partition(" ")
        rest = needs[1:]
        return f"You need {count} enemies in range bearing your {_name(mark)}" + (f", and you must {need(rest)}." if rest else ".")
    return f"You must {need(needs)}."


def _spend_mark(engine, actor, candidate, action):
    from .effect_eligibility import _walk

    rows = [row for row in _walk(_params(action)[1].get("effects")) if row.get("type") == "spend_mark" and not row.get("anyone")]
    wanted = [f"{row.get('count') or 1} of your {_name(row['mark']).removesuffix(' Mark')} marks" for row in rows]
    who = "You" if rows and all(row.get("applies_to") == "self" for row in rows) else "The target"
    return f"{who} must bear {_either(wanted)} for this to spend."


def _wall(engine, actor, candidate, action):
    parameters, typed = _params(action)
    wall = (typed.get("zone_spec") or {}).get("wall") or {}
    if parameters.get("wall_attack"):
        return "No wall is in reach to attack."
    if parameters.get("wall_plan") == "wall_clear":
        return "You have not marked any wall squares yet."
    if parameters.get("wall_plan"):
        return "There is no free square left to add to your wall."
    if name := wall.get("release_prepared"):
        return f"You have no prepared {_name(name)} to release."
    if wall.get("placement") == "doorway":
        return "No door, gate or doorway is in reach to set it in."
    return "No square in range has a surface or anchors that can hold the wall."


def _objects(engine, actor, candidate, action):
    if _params(action)[0].get("object_area"):
        return "No object that it can damage would be inside the area."
    return "No object that it can affect is in reach."


def _own_ground(engine, actor, candidate, action):
    area = _params(action)[1].get("area") or {}
    if area.get("needs_foe"):
        return "No square in range would catch an enemy in the area."
    if area.get("on_own"):
        return f"It can only be placed on your own {_either([_name(one) for one in str(area['on_own']).split('|')])}; none is in range."
    return "It needs an unbroken surface from you to the spot, and no such spot is in range."


def _state_range(engine, actor, candidate, action):
    parameters, _ = _params(action)
    if rule := parameters.get("state_range_rule"):
        return f"{_either([_name(one) for one in rule.get('states', [rule.get('state')])])} must be active on you."
    if pool := parameters.get("short_while_holding"):
        if actor.resources.get(pool, 0):
            return f"While you hold {resource_name(pool)}, use the longer-range button of this attack."
    return "While your reach is changed, use the button of this attack that shows the new range."


def _free_use(engine, actor, candidate, action):
    if _params(action)[0].get("distinct_source") and not _params(action)[0].get("free_use"):
        return "You have already used this one this turn."
    return f"This free use is only open after what grants it ({action.display_name}); none is waiting."


def _useless(engine, actor, candidate, action):
    effects = _params(action)[1].get("effects") or []
    for effect in effects:
        if effect.get("type") == "remove_condition" and (named := effect.get("condition") or effect.get("conditions")):
            return f"No one it can reach has {_either([condition_label(one) for one in ([named] if isinstance(named, str) else named)])} to remove."
        if effect.get("requires_mark"):
            return f"No target it can reach bears your {_name(effect['requires_mark'])} mark."
        if effect.get("requires_state"):
            return f"To have any effect, the creature must {need(effect['requires_state'])}."
    return "It would change nothing right now: there is nothing here for it to act on."


def _reach(engine, actor, candidate, action):
    parameters, typed = _params(action)
    if typed.get("through_after_move"):
        return "Only after you move this turn, at a creature 10 feet away with another creature between you."
    from .attack_reach import MARK

    rule = parameters.get(MARK) or {}
    if rule.get("menu_variant"):
        return "Only for a target that is beyond your normal reach and inside the longer one."
    for state in ("while", "state", "requires_state"):
        if rule.get(state):
            return f"For the longer reach you must {need(rule[state])}."
    return "No target is where this longer reach applies."


def _kind(engine, actor, candidate, action):
    rows = [row for row in _params(action)[1].get("effects") or [] if row.get("only_kind") or row.get("unless_kind")]
    only = [kind for row in rows for kind in _listed(row.get("only_kind"))]
    barred = [kind for row in rows for kind in _listed(row.get("unless_kind"))]
    if only:
        return f"No target in range will do: it must be {_either([str(kind).replace('_', ' ') for kind in only])}."
    return f"It does not work on {_either([str(kind).replace('_', ' ') for kind in barred])}, and no other target is in range."


def _listed(value: Any) -> list[Any]:
    return [] if not value else value if isinstance(value, list) else [value]


def _inside(engine, actor, candidate, action):
    typed = _params(action)[1]
    if typed.get("target_inside"):
        return f"The target must be inside your {_name(typed['target_inside'])}."
    where = typed.get("requires_inside")
    if isinstance(where, dict):
        return f"You must bear the {where['mark']} mark and stand in its {_name(where['area'])} with a {where['object']} in it."
    return f"You must be inside {_name(where)}." if where else "This use is not yours to make."


def _line(engine, actor, candidate, action):
    area = _params(action)[1].get("area") or {}
    if mark := area.get("includes_mark"):
        return f"The area must include a creature bearing your {_name(mark).removesuffix(' Mark')} mark."
    return "Aim away from your own square."


def _escape(engine, actor, candidate, action):
    if _params(action)[0].get("escape_option") == "help":
        return "No ally beside you is held by anything you can help them out of."
    return "Nothing is holding you that this could get you out of."


def _once_each(engine, actor, candidate, action):
    return f"Every target in reach has already had {action.display_name} used on it as often as it allows."


def _payment(engine, actor, candidate, action):
    from .alternative_payments import target_mark_prices

    if marks := target_mark_prices(action):
        return f"The target must bear your {_either([_name(one) for one in _listed(marks)])} to pay for this."
    return "You cannot pay either price of this right now."


def _mount(engine, actor, candidate, action):
    role = _params(action)[0].get("mount_role")
    if role:
        return "This needs you to be riding a mount that can still do it this turn."
    return "Your mount makes this move for you; use its own button."


def _tags(engine, actor, candidate, action):
    tags = _params(action)[1].get("tags") or ()
    if "unfold" in tags:
        return "Your Dao Image is already out, or your Action is spent."
    if "presence" in tags:
        return "No weaker enemy is in sight."
    if "image_deed" in tags:
        return "Your Dao Image must be out, and it acts once a turn."
    if "dismiss_image" in tags:
        return "Dismissing your Dao Image needs it out, your Action, your Bonus Action and your full movement."
    return "While your Dao Image is out, you cannot take this."


def _scene(engine, actor, candidate, action):
    return f"Nothing in this scene calls for this check ({_name(_params(action)[0].get('scene_check_purpose'))})."


def _drawn(engine, actor, candidate, action):
    drawn = _params(action)[1]["drawn_from"]
    names = _either([_name(one).lower() for one in drawn["of"]])
    return f"No {names} is in reach to draw from." if drawn["there"] else f"There is {names} in reach: use the button that draws from it."


def _shield(engine, actor, candidate, action):
    from .armour import equipment_mode

    if equipment_mode(action) == "doff":
        return "Your Shield is not on."
    return "To put your Shield on you must carry it, have it off, wield no other and have a free hand."


def _furnace(engine, actor, candidate, action):
    from .furnace import _doses, _occupied, _pot_on_map

    rule = action.parameters["alchemy"]
    if rule.get("held"):
        return "This pill harms whoever swallows it. Only an art that puts it into a foe can use it."
    if rule.get("pill") and not _doses(engine, actor, rule["pill"]):
        return "You have none of this pill left."
    if rule.get("pot"):
        if not (pot := _pot_on_map(engine, actor)):
            return "Your furnace does not stand on the map."
        if _occupied(engine, actor):
            return "Somebody is inside your furnace."
        if engine._distance_actor_to_cell(actor, pot.position) > rule["pot"][0]:
            return f"You must be within {rule['pot'][0]} feet of your furnace."
        return f"Nobody it can take is within {rule['pot'][1]} feet of your furnace."
    if "loops" in rule:
        return "Every loop of your belt is full."
    return "Nobody in range can take it."


def _why() -> dict[str, Any]:
    """{rule's "module.function": its sentence, or the function that says it}."""
    return {
        "event_filters.needs_met": _needs,
        "armour.equip_allowed": _shield,
        "furnace.available": _furnace,
        "event_filters.target_needs_met": lambda e, a, c, x: f"No target in range will do: it must {need(_params(x)[0]['needs_target'])}.",
        "effect_cover.wall_candidates": _wall,
        "objects.candidate_allowed": _objects,
        "turn_uses._offered_while_the_state_lasts": _free_use,
        "typed_executor.state_range_candidates": _state_range,
        "effect_choose_from.offered_when_it_does_something": _useless,
        "attack_reach.offered": _reach,
        "mark_limits.needs_enough": _spend_mark,
        "area_safety.only_where_something_is": "No square in range holds an area or construct this could act on.",
        "area_safety.centred_on_remains": "No remains are in range to centre it on.",
        "area_safety.on_own_ground": _own_ground,
        "creature_types.kind_candidate_allowed": _kind,
        "save_adjustments.repeat_candidate": "No one in reach has an effect with a saving throw this could answer.",
        "zones.only_from_inside": _inside,
        "zones.offered": "You can hold no more of these areas; end one first, or wait for your turn.",
        "zones.a_line_aimed_at_its_user_own_square": _line,
        "life_state.dead_candidates": "The target is dead or not dead as this needs: a soul-return reaches only the recently dead, everything else only the living.",
        "terrain_materials.source_in_range": _drawn,
        "dao_image.allowed": _tags,
        "mounts.offered": _mount,
        "mounts.fear_allows_saddle_choice": "There is no safe space to move to, or your mount will not carry you there now.",
        "ability_checks.relevant_scene_check": _scene,
        "ability_checks.active_escape_choice": "Nothing holding you calls for this check.",
        "action_availability.barred": lambda e, a, c, x: "Something on you bars this ability, or your Speed is too low for it.",
        "technique_interception.candidate_ready": lambda e, a, c, x: f"This needs Cultivation Level {_params(x)[1].get('min_cl')}.",
        "equipment_properties.ammunition_choice": "You have none of that ammunition left.",
        "equipment_properties.projectiles_payable": "You do not have enough ammunition for this.",
        "critical_attacks.enabled_variant": "Turn on its attack option first.",
        "critical_attacks.possessed_setting": "You do not have the attack this option changes.",
        "relations.gate": lambda e, a, c, x: "Something on you (silence, a seal or a one-thing-only effect) stops this.",
        "terrain_patches.clear_allowed": "There is no patch of terrain in reach to clear.",
        "terrain_patches.repair_allowed": "There is no damaged terrain in reach to repair.",
        "action_legality.dazed_one_action": lambda e, a, c, x: f"{_held(a, 'one_move_or_act')} allows only one thing this turn, and you have had it.",
        "action_legality.dazed_move_blocked": lambda e, a, c, x: "You have used your one choice this turn, so you cannot move.",
        "divisions.candidate_allowed": "A dividing barrier is between you and that target.",
        "effect_eligibility.candidate_allowed": "Something on you denies this kind of effect.",
        "effect_eligibility.open_to": "That creature's protection is closed to you.",
        "effect_eligibility.fresh": lambda e, a, c, x: f"{_held(a, 'no_repeats')} allows no repeats.",
        "effect_eligibility.offered": "The target is immune to this.",
        "carry.require_free_hands": "Your hands are not free for this.",
        "action_text._allowed": _escape,
        "granted_movement.visible_destination": "You cannot see that square.",
        "posture.hide_grapple_without_part": "You have no free hand or limb to grapple with.",
        "item_uses.destroyed_delivery": "The item this uses has been destroyed.",
        "prepared_actions.regain_allowed": "That pool is already full.",
        "voluntary_movement.gate": "Something holds you from moving that way.",
        "movement_budget.movement_allowed": "You cannot move there: your Speed or the way does not allow it.",
        "action_legality.no_bonus_actions": lambda e, a, c, x: "A condition on you takes this away this turn.",
        "action_legality.mends_only_with": lambda e, a, c, x: "You can't give anybody Hit Points in this way now.",
        "weapon_delivery.drawable": "You can draw this only once a round, out of the hand of somebody near you whom you see, with your own hands free and no weapon on you.",
        "action_legality.only_actions": lambda e, a, c, x: f"{_held(a, 'only_actions')} leaves you no hand for that.",
        "action_legality.no_attacks": lambda e, a, c, x: "A condition on you stops that attack.",
        "action_legality.no_area_outside": lambda e, a, c, x: f"{_held(a, 'target_within_ft')} keeps your areas from reaching outside.",
        "action_legality.summon_requires_command": "Command it first.",
        "action_legality.no_dash": lambda e, a, c, x: f"{_held(a, 'no_dash')} stops you from doing that.",
        "turn_uses.action_allowed": _once_each,
        "factory_compiler.not_twice_on_one_creature": _once_each,
        "alternative_payments.legacy_option_admission": _payment,
        "physiology.physiology_candidate_allowed": "No target in range has a body this works on.",
        "light_sources.state_light_allowed": "The light is already set that way, or it cannot be changed now.",
        "typed_executor.escape_allowed": "Nothing is restraining you.",
        "typed_executor.candidates": "While you are away from the field, you can only use what affects yourself.",
        "action_variants.rest_left": "Nothing is left of it this turn.",
        "suppression.barred": "A suppressing area stops this Aspect here.",
        "speech.voiceless": "You cannot speak, and this needs your voice.",
        "spatial_areas.surface_target": "It needs a creature or square standing on a surface.",
        "spatial_areas.moving_surface": "There is no area of yours that can be moved there.",
        "targeting.mark_target_admission": lambda e, a, c, x: f"No creature in range will do: it must bear your {_either([_name(one) for one in _listed(_params(x)[1].get('target_requires_mark'))] or ['marked'])} mark.",
        "paid_relocation.player_candidate": "There is no legal space to land in.",
        "turn_uses.candidate_allowed": "You have already used this as often as it allows for now.",
        "turn_uses.nick_extra_attack_available": "You have made that extra attack this turn.",
        "loadout.offered": "The weapon this needs is not in your hands.",
    }


def why(engine: Any, actor: Any, candidate: Any, action: Any) -> str | None:
    """The sentence of the first candidate rule that refuses this candidate; None when no rule does."""
    from .action_legality import _candidate_rules

    sentences = _why()
    for rule in _candidate_rules():
        if rule(engine, actor, candidate, action) is False:
            said = sentences[f"{rule.__module__.rpartition('.')[2]}.{rule.__name__}"]
            return said(engine, actor, candidate, action) if callable(said) else said
    return None


def unoffered(engine: Any, actor: Any, action: Any) -> str | None:
    """Why no candidate was made at all, so no rule had one to refuse: what the button itself asks for."""
    from .event_filters import needs_met

    parameters, typed = _params(action)
    if needs_met(engine, actor, None, action) is False:
        return _needs(engine, actor, None, action)
    required = parameters.get("requires_condition")
    if required and not engine._has_condition(actor, required):
        return parameters.get("requirement_text") or f"{condition_label(required)} must be active on you to use this."
    if action.target_kind == "OBJECT" or action.source_definition_id.endswith("#object"):
        return "No object it can affect is in reach."
    if wanted := parameters.get("target_requires_condition"):
        return f"No creature in range has {condition_label(wanted)}."
    effects = {effect.get("type") for effect in typed.get("effects") or ()}
    if "origin_choice" in effects:
        return "Nothing of yours that it can start from is in range of a target."
    if wanted := parameters.get("target_requires_state") or parameters.get("needs_target"):
        return f"No creature in range will do: it must {need(wanted)}."
    return None
