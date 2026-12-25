"""Classify a reaction's printed trigger text into a canonical kind (owner 2026-09-25).

Reviewed reactions carry canonical ``activation.trigger_events`` and
``activation.trigger_qualifiers`` sealed by the builder against their exact source trigger. Presentation changes never alter those
mechanics. For unsealed/injected records, ``activation.trigger`` remains a legacy
free-text fallback: only a fraction are phrased simply enough to run without
a human reading the card (marks, terrain, stance, and equipment preconditions
cannot be checked generically).  This module recognizes the small set of clean,
common phrasings -- data in ``combat/rules/reaction_trigger_phrases.json``,
owner-editable -- and classifies everything else as ``unsupported`` rather than
guess.  A record whose printed sentence is not safe to parse (or whose export copy
rewrites printed prose) may declare the same event in ``activation.trigger_reading``
(reviewed_final.d; one event, or a list when the trigger names several, as in
``trigger_readings.jsonl``'s ``events``), which :func:`readings_for` uses before any prose is read.
Filters that ARE checked at runtime: melee/ranged, "you can see" style
awareness (recorded but not enforced -- the engine does not track visibility),
and a "within N feet" range.  Anything else the trigger mentions is not
verified, matching how every other building block in this combat engine keeps
its policy simple (combat/typed_reactions.py's module docstring).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path
from typing import Any

from rule_files import rule_json

from .trigger_overlay import from_model as _overlay_from_model, kind_for_event, own_action as _overlay_own_action
from .trigger_overlay import lookup as _overlay_lookup, model_row as _overlay_model_row, rows_by_text

RULES_PATH = Path(__file__).resolve().parent / "rules" / "reaction_trigger_phrases.json"
SUMMONS_PATH = RULES_PATH.parent / "summons.json"

# Kinds an engine hook actually runs (combat/typed_reactions.py). ally_hit/ally_attacked/
# ally_missed/ally_damaged are offered to other active Factory fighters on the target's own
# team (combat/typed_reactions.py's on_attacked/on_attack_hit/on_attack_missed/on_damage);
# drop_to_zero/bloodied fire from the damage hook, condition_gained from block_condition,
# technique_targets/technique_used from resolve_typed, and critical_hit/natural_1 from the
# attack-hit/miss hooks (owner 2026-09-26). "moved" has no hook and stays non-runnable.
RUNNABLE_KINDS = frozenset({
    "attacked", "hit", "missed", "damaged", "save",
    "ally_hit", "ally_attacked", "ally_missed", "ally_damaged", "ally_critical_hit",
    "drop_to_zero", "bloodied", "condition_gained", "critical_hit", "natural_1",
    "technique_targets", "technique_used",
    # The character's own acts (owner 2026-09-26): typed_reactions.on_own_event, mostly resource generation.
    "own_hit", "own_kill", "own_save_failed",
    # A foe is struck by you or an ally ("where": who struck it); the striker is the reaction's "ally".
    "creature_hit",
    # R2 (owner 2026-09-26: pushes and throws): being pushed or pulled -- yourself or an ally -- and an ally gaining a condition.
    "forced_moved", "ally_forced_moved", "ally_condition_gained",
    "push_stopped",  # what always holds it firm left nothing of a push or pull
    # R3-R5 (owner 2026-09-26): actions, reactions and rolls of creatures in range; turn starts, initiative, moving into or
    # out of range and reach; grapples; an ally about to drop to 0; one effect damaging several creatures; own follow-ups.
    "creature_acted", "reaction_used", "own_ability", "creature_d20", "creature_nat", "own_d20_fail", "own_save_succeeded",
    "creature_attack_missed", "creature_turn_start", "ally_turn_start", "own_turn_start", "enters_range", "leaves_reach",
    "moves_in_reach",  # from one square within reach to another
    "creature_acts", "leaves_space",  # before the act, and before the step (prepared_attack.py)
    "initiative", "grapple_failed", "strength_contest_failed", "ally_grapple_succeeded", "multi_damage", "ally_drop_to_zero", "own_action",
    # Step 8 (owner 2026-09-26): another creature moves, drops to 0 HP, saves, or regains HP (typed_reactions.on_creature_event).
    "moved", "teleported", "stood_up", "any_drop_to_zero", "creature_save_failed", "creature_save_succeeded", "healed",
    # Riders lane 2 (2026-09-29): a creature gains the Hidden or Invisible condition (combat/stealth.py fires it).
    "became_hidden",
    # A creature opens a lasting area; {"walled": true} reads a Barrier with Hit Points only (zones.place_zone).
    "area_made",
    "temp_hp_gained", "cp_restored", "benefit_gained",
    "teleported_another", "stole",  # the actor teleported somebody else, took an object from somebody. on_event rows only.
    # EVENTSEAM1 (owner 2026-12-08): a mark is spent. combat/typed_executor.block_spend_mark emits it
    # after the mark is removed, so an on_event rider can read "when you spend X Mark".
    "spend_mark",
    # EVENTSEAM2 (Karpal 2026-12-11): a turn ends (a Reaction may answer it too), a mark is placed, an effect ends.
    "turn_start", "turn_end", "mark_applied", "effect_ended",
    # A Foundation's or Aspect's pool gains its point (pressure.generate). on_event rows only.
    "pool_gained",
    "pool_raised",  # a named pool went up, however ("when you would gain Corruption"); "amount" is what it gained. on_event rows only.
    "save_forced",  # it makes a creature save, before the roll
    "pool_full",  # it would gain a point of a pool that is at its maximum
    "delivered",  # an attack carried a technique to its target ("conducts"). on_event rows only.
    # The Way of Unmaking: an Overdraw was made, a Ruin Backlash was suffered (unmaking.py). on_event rows only.
    "overdraw", "ruin_backlash",
    # A contest is decided, seen from whoever made it (a feint, a disarm, a theft): actor, subject its opponent. on_event rows only.
    "check_won", "check_lost",
    # Healing, Temporary HP or a damage reduction is about to land (typed_reactions.support_added). on_event rows only.
    "support",
    # A creature starts a technique on one it may not aid (no_ally_help). on_event rows only.
    "aid_barred",
    # The actor's push or pull slams the subject into a surface or a creature (Impact Collision). on_event rows only.
    "collided",
    # A Weapon Method was used on a hit, and its saving throw failed; the event's "method" names it. on_event rows only.
    "weapon_method", "method_landed",
    # A creature (the actor) gets out of a grapple or another hold; the subject held it. on_event rows only.
    "escaped",
    # A creature walks past another, through its space or within 5 feet: at each step (typed_reactions.on_passed), actor the walker. on_event rows only.
    "passed",
    # A creature walked out of another's reach: the other side of leaves_reach, actor the walker. on_event rows only.
    "left_reach", "entered_reach",
    # A creature phasing through matter comes out of it, or can go no further inside and is moved out ("ejected": on_event rows only) (combat/phasing.py).
    "emerged", "ejected",
    # A trap goes off, or only clicks (combat/traps.py).
    "trap_triggered", "trap_clicked", "sigil_triggered",
    # A wall is struck, about to break, or broken (effect_cover._damage): actor whoever did it, subject the wall's owner.
    "structure_damaged", "structure_destroyed", "structure_would_break", "object_would_break", "cracked",
    # A creature moved through another's space (creature_passage.entered): actor the mover, subject the one passed.
    "passed_through",
    # A creature failed its roll to get out of a hold (posture.stayed_held): actor the held one, subject its holder.
    "escape_failed",
    # A rule of the creature's own kept part of a hostile drain from it (path_numbers.drain_reduction).
    "drain_reduced",
    # A creature steps over a line between two joined areas (joined_areas.stepped). on_event rows only.
    "line_crossed",
    # A creature failed a death saving throw, before the failure counts (life_state.death_save).
    "death_save_failed",
    # A creature starts a fall of 10 feet or more (falling.settle), before it drops.
    "starts_falling",
    # A creature lands after falling, or comes down by itself, before the fall does its damage (falling.came_down). "amount": the feet.
    "descends",
    # Damage is about to end its Concentration ("set_outcome" success keeps it), or its Shield to shatter ("prevent_crack").
    "losing_concentration", "shield_breaking",
    # The character unraveled a pattern, or stopped a technique as it was cast. on_event rows only.
    "pattern_unwoven", "technique_countered",
    # A creature comes into an area that is about to do something to it, of the map or of an enemy (zones._fire).
    "enters_hazard",
})

_SIGHT_RE = re.compile(r"\b(?:that )?you can (?:see|perceive|hear)\b|\byou are aware of\b|\bthat can (?:see|hear)\b")
_RANGE_RE = re.compile(r"within (\d+) feet(?: of (?:you|yourself|one of your \w+))?")
_LEADING_WHEN = re.compile(r"^when\s+", re.I)

# Owner 2026-09-26 ("make sure the mechanics aren't damaged"): checkable limits parsed from the
# ORIGINAL printed trigger, alongside its kind -- combat/rules/reaction_trigger_phrases.json's "limits".
_SAVE_ABILITY_CLAUSE_RE = re.compile(
    r"((?:strength|dexterity|constitution|intelligence|wisdom|charisma)"
    r"(?:(?:,\s*|\s+)(?:or\s+|and\s+)?(?:strength|dexterity|constitution|intelligence|wisdom|charisma))*)"
    r"\s+saving throw", re.I)

# The reactor's own resource/state phrases: "while you have X", "already have X", "while holding
# (pre-existing) X", "X is active", "have X available". Matched against the trigger with a leading
# When/While/After/Before dropped first (so a sentence-initial capitalized connector is never mistaken
# for part of the capitalized resource name, e.g. "When Orbiting Guard is active").
_LEADING_CONNECTOR_RE = re.compile(r"^(?:when|while|after|before)\s+", re.I)
_RESOURCE_NAME = r"[A-Z][\w'-]*(?:\s+[A-Z][\w'-]*)*"
_RESOURCE_PREFIX_RE = re.compile(
    rf"(?i:while\s+(?:you\s+)?already\s+have|already\s+have|while\s+holding(?:\s+pre-existing)?|while\s+you\s+have)"
    rf"\s+({_RESOURCE_NAME})")
_RESOURCE_AVAILABLE_RE = re.compile(rf"(?i:have)\s+({_RESOURCE_NAME})\s+(?i:available)\b")
_RESOURCE_ACTIVE_RE = re.compile(rf"({_RESOURCE_NAME})\s+(?i:is\s+active)\b")


def _save_abilities(core: str) -> frozenset[str]:
    """Ability names immediately before "saving throw" (empty when none is named: a bare "saving
    throw" or "the selected saving throw" -- picked elsewhere -- fires on any save)."""
    match = _SAVE_ABILITY_CLAUSE_RE.search(core)
    if not match:
        return frozenset()
    abbreviations = rules()["limits"]["save_abilities"]
    return frozenset(abbr for name, abbr in abbreviations.items() if re.search(rf"\b{name}\b", match.group(1)))


def _damage_types(core: str) -> frozenset[str]:
    """Named damage types anywhere in the trigger (owner 2026-09-26): enforced only for
    damaged/ally_damaged/drop_to_zero/bloodied, where the incoming type is actually known."""
    return frozenset(word.upper() for word in rules()["limits"]["damage_types"] if re.search(rf"\b{word}\b", core))


def _conditions(core: str) -> frozenset[str]:
    """Named conditions anywhere in the trigger, for a condition_gained row."""
    return frozenset(word for word in rules()["limits"]["conditions"] if re.search(rf"\b{word}\b", core))


def _requires_resource(trigger: str) -> str | None:
    """The printed name of a resource/state the reactor must hold (owner 2026-09-26), or None. Just the
    name as printed -- combat/factory_compiler.py resolves it to a real resource id per character."""
    stripped = _LEADING_CONNECTOR_RE.sub("", trigger.strip())
    for pattern in (_RESOURCE_PREFIX_RE, _RESOURCE_AVAILABLE_RE, _RESOURCE_ACTIVE_RE):
        match = pattern.search(stripped)
        if match:
            return match.group(1)
    return None


# A "bearing your <Mark>"/"a marked creature" subject (owner 2026-09-26): the triggering creature must
# carry a mark this reactor placed (combat/typed_executor.py's block_mark). Parsed from the ORIGINAL
# printed trigger, same layer as the limits above -- combat/factory_compiler.py hands the name straight
# to combat/typed_reactions.py's bears_mark, no per-character resolution needed.
_MARK_NAME_RE = re.compile(r"bearing (?:one of )?your ((?:[A-Z][\w'-]*\s*){1,4})"
                           r"(?=\s+(?:hits?|misses?|targets?|makes?|uses?|moves?|deals?|forces?|within|succeeds?|fails?|regains?"
                           r"|dies|drops?|attacks?|casts?|would|ends?|starts?|begins?|enters?|leaves?|takes?)\b|[.,;]|$)")
_MARKED_CREATURE_RE = re.compile(r"\ba marked creature\b|\bwith (?:a|one of your) marks?\b", re.I)
# Step 8: "a creature with a Fracture Mark", "with your Tension Mark", "a Resonance Marked creature".
_WITH_MARK_RE = re.compile(r"\bwith (?:a|an|your|one of your) ((?:[A-Z][\w'-]*\s+){1,3}(?:Mark|Trace))s?\b")
_ZONE_LOS_RE = re.compile(r"line of sight passes through your ((?:[A-Z][\w'-]*\s*){1,4})(?=[.,;]|$)")
_NAMED_MARKED_RE = re.compile(r"\b((?:(?!(?:A|An|The)\s)[A-Z][\w'-]*\s+){1,3})Marked (?:creature|target)\b")
# Step 15: "Your Marked Star hits you" -- the creature bearing your Star Mark.
_YOUR_MARKED_RE = re.compile(r"\b[Yy]our Marked ([A-Z][\w'-]*)\b(?! (?:creature|target)\b)")


def _requires_mark(trigger: str) -> str | None:
    """The printed mark name a "bearing your X" subject names, "*" for a bare "a marked creature", or
    None when the trigger does not gate on a mark at all."""
    match = _MARK_NAME_RE.search(trigger or "")
    if match:
        name = re.sub(r"\s+", " ", match.group(1)).strip()
        return name[:-1] if len(name) > 1 and name[-1] == "s" and name[-2] != "s" else name
    match = _WITH_MARK_RE.search(trigger or "")
    if match:
        return re.sub(r"\s+", " ", match.group(1)).strip()
    match = _NAMED_MARKED_RE.search(trigger or "")
    if match:
        return re.sub(r"\s+", " ", match.group(1)).strip() + " Mark"
    match = _YOUR_MARKED_RE.search(trigger or "")
    if match:
        return match.group(1) + " Mark"
    if _MARKED_CREATURE_RE.search(trigger or ""):
        return "*"
    return None


# Printed bond forms with no summon creature of their own today (Bible, Spirit
# Intercession: "your bonded spirit, hosted vessel, or spirit shrine"): naming
# them here keeps the restriction right if such a creature reaches the table.
_BOND_FORM_GROUPS = {"hosted vessel": "hosted_vessel", "spirit shrine": "spirit_shrine"}


@lru_cache(maxsize=None)
def _summon_groups_by_name(path: Path) -> dict[str, str]:
    """Summon creature printed name (lowercase) to summon group, from summons.json data."""
    creatures = rule_json(path)["creatures"]
    return {**_BOND_FORM_GROUPS, **{creature["name"].lower(): group for group, creature in creatures.items() if creature.get("name")}}


def _subject_summon_groups(trigger: str) -> frozenset[str]:
    """Summon groups a trigger names as the protected subject ("your bonded spirit, ...").

    Only a possessive naming ("your <creature>") activates the restriction; every
    creature name printed in that trigger then counts, so a list after the first
    possessive ("your bonded spirit, hosted vessel, or spirit shrine") is included.
    Empty when the trigger names no owned creature: the row then answers any ally,
    as before. Enforced for ally_* rows in combat/typed_reactions.py.
    """
    text = (trigger or "").lower()
    names = _summon_groups_by_name(SUMMONS_PATH)
    present = {group for name, group in names.items() if re.search(rf"\b{re.escape(name)}\b", text)}
    if not present:
        return frozenset()
    if not any(re.search(rf"\byour {re.escape(name)}\b", text) for name, group in names.items() if group in present):
        return frozenset()
    return frozenset(present)


def rules() -> dict[str, Any]:
    return rule_json(RULES_PATH)


@dataclass(frozen=True)
class TriggerMatch:
    kind: str
    melee_only: bool = False
    ranged_only: bool = False
    requires_sight: bool = False
    range_ft: int | None = None
    natural_reach: bool = False
    melee_reach: bool = False               # the range is how far the reactor's melee attack reaches
    crosses: str | None = None              # whoever triggers it is in, or steps into or out of (moved, at_step), the reactor's own area of this name
    # Owner 2026-09-26 ("make sure the mechanics aren't damaged"): limits parsed from the printed
    # trigger that combat can actually check. save_abilities/damage_types/conditions empty means the
    # trigger named none, so the row is unrestricted on that axis (unchanged behavior).
    # requires_resource is the printed NAME only; combat/factory_compiler.py resolves it per character.
    save_abilities: frozenset[str] = frozenset()
    damage_types: frozenset[str] = frozenset()
    conditions: frozenset[str] = frozenset()
    requires_resource: str | None = None
    # Owner 2026-09-26: a specific printed mark name, "*" for any of the reactor's own marks (a bare
    # "marked creature"), or None -- combat/typed_reactions.py's attacked/hit/missed/technique_used
    # hooks enforce it (only kinds where the triggering creature is a fixed, single other actor).
    requires_mark: str | None = None
    requires_zone_los: str | None = None  # named, reactor-owned zone intersecting source-to-subject sight line
    # A reading of the trigger (authority/typed_mechanics/trigger_readings.jsonl): the limits combat checks for it, beyond the ones above.
    includes_self: bool | None = None       # "you or an ally"; None: the compiler reads the printed phrase
    any_subject: bool = False               # an ally_* kind that answers any creature ("damages a creature other than you")
    allies_only: bool = False               # only allies of the reactor (a willing creature, an ally's technique)
    self_only: bool = False                 # only the reactor (enters YOUR reach)
    mark_on: str = "source"                 # requires_mark is checked on the triggering creature or on the "subject"
    subject_summon_groups: frozenset[str] = frozenset()  # ally_* only: the protected subject must be the reactor's own summon of one of these groups ("your bonded spirit, ..."); empty = any ally
    opportunity_only: bool = False          # an attacked row only for an opportunity attack
    min_move_ft: int = 0
    at_step: bool = False                   # moved / enters_range: answered at the step that meets it, not after the whole move
    source_within_reach: bool = False       # the damaging creature is within the reactor's reach
    requires_hearing_technique: bool = False  # a spoken technique (one whose targets must hear)
    rolls: frozenset[str] = frozenset()     # creature_d20: attack / save / check
    outcome: str | None = None
    toward: bool = False
    needs: str | None = None                # an effect combat does not have yet; the row is not compiled
    economies: frozenset[str] = frozenset()  # creature_acted: ACTION / BONUS_ACTION / REACTION
    natural: frozenset[int] = frozenset()    # creature_nat: 1 and/or 20
    action: str | None = None               # own_action: dodge / opportunity_attack / paired_strike
    source_name: str | None = None          # own_ability: after the reactor's own named ability fires
    min_cost: int = 0                       # technique_used: the technique costs at least this much
    grappling: bool = False                 # own_turn_start: only while grappling a creature
    where: dict[str, Any] | None = None     # further limits on the event (combat/event_filters.py)
    reading: str | None = None

    @property
    def runnable(self) -> bool:
        return self.kind in RUNNABLE_KINDS and not self.needs


def _clean(trigger: str) -> str:
    text = _LEADING_WHEN.sub("", trigger.strip()).lower().replace("’", "'")
    text = re.sub(r"\.$", "", text)
    return re.sub(r"\s+", " ", text).strip()


def _strip_filters(text: str) -> tuple[str, bool, int | None]:
    sight = bool(_SIGHT_RE.search(text))
    text = _SIGHT_RE.sub("", text)
    match = _RANGE_RE.search(text)
    range_ft = int(match.group(1)) if match else None
    text = _RANGE_RE.sub("", text)
    return re.sub(r"\s+", " ", text).strip(), sight, range_ft


_SOURCE_IN_REACH = re.compile(r"^(?:a|an|one|the|any)?\s*(?:hostile |enemy )?(?:creature|enemy|attacker|foe)s?\b[^,.;]{0,40}?\bwithin (?:your )?reach\b")


def _gain_kinds(trigger: str) -> list[str]:
    """Direct creature-gain triggers; preserve unrelated/mixed event readings."""
    first = re.search(r"\b(regains?|gains?|receives?|hits?|moves?|spends?|uses?|fails?|succeeds?|forces?|ends?|becomes?|makes?|takes?)\b",
                      trigger, re.I)
    if not first or first.group(1).lower() not in {"regain", "regains", "gain", "gains", "receive", "receives"}:
        return []
    kinds = []
    if re.search(r"\bregains? (?:hit points|hp)\b|\breceives? (?:supernatural )?healing\b", trigger, re.I):
        kinds.append("healed")
    if re.search(r"\bgains? temporary (?:hit points|hp)\b", trigger, re.I):
        kinds.append("temp_hp_gained")
    if re.search(r"\bgains?\b.*\b(?:damage reduction|AC bonus|Speed bonus|Resistance|Invisible|cost reduction)\b", trigger, re.I):
        kinds.append("benefit_gained")
    return kinds


def classify_trigger(trigger: str | None) -> TriggerMatch:
    """The trigger's canonical kind, plus the filters recorded for it (unsupported if empty/None)."""
    if not trigger or trigger == "None":
        return TriggerMatch(kind="unsupported")
    core, sight, range_ft = _strip_filters(_clean(trigger))
    filters = {"requires_sight": sight, "range_ft": range_ft, "melee_only": "melee" in core, "ranged_only": "ranged" in core,
               "save_abilities": _save_abilities(core), "damage_types": _damage_types(core), "conditions": _conditions(core),
               "requires_resource": _requires_resource(trigger), "requires_mark": _requires_mark(trigger),
               "requires_zone_los": (re.sub(r"\s+", " ", zone.group(1)).strip() if (zone := _ZONE_LOS_RE.search(trigger)) else None),
               "subject_summon_groups": _subject_summon_groups(trigger),
               # "A creature within your reach misses you" (Hammer Rebuke, Counter Palm; owner playtest 2026-09-29: they
               # answered attacks from across the map): the triggering creature must be within the reactor's reach.
               "source_within_reach": bool(_SOURCE_IN_REACH.match(core))}
    gains = _gain_kinds(core)
    if gains:
        return TriggerMatch(kind=gains[0], **filters)
    data = rules()
    for kind in data["kind_order"]:
        if any(re.search(pattern, core) for pattern in data["kinds"].get(kind, [])):
            return TriggerMatch(kind=kind, **filters)
    return TriggerMatch(kind="unsupported", **filters)


_SELF_OBJECT = re.compile(r"\b(?:hits|misses|attacks|targets|damages|strikes)\s+you\b", re.I)
_OTHERS_TOO = re.compile(r"\byou or\b|\ballies\b|\ban ally\b|\bwilling creature\b|\bnear to you\b", re.I)
_YOU_OR_ALLY = re.compile(r"\byou or (?:an? |another |one )?(?:ally|allies)\b", re.I)


def trigger_qualifiers(trigger: str | None, printed: str | None, use_limit: str | None) -> dict[str, Any]:
    """Shared compiler/builder fallback qualifiers, derived before presentation edits.

    factory_compiler consumes these alongside reviewed events; the authority
    sealer stores them for every reviewed trigger. Preserve the legacy split:
    an evidence-derived generator cue supplies resource/zone and once gates,
    while the printed trigger supplies self/movement/hearing qualifications.
    """
    plain = classify_trigger(trigger)
    text = str(printed or "")
    limit = f"{trigger or ''} {use_limit or ''}"
    once = ("round" if re.search(r"\bonce (?:per|each) round\b|\bonce_per_round\b|\bthe first time each round\b", limit, re.I)
            else "turn" if re.search(r"\bonce (?:per|each|on each of your) turns?\b|\bonce_per_turn\b|\bthe first time each turn\b", limit, re.I)
            else None)
    return {
        "requires_resource": plain.requires_resource,
        "requires_zone_los": plain.requires_zone_los,
        "min_move_ft": int(next(iter(re.findall(r"\bmoves? at least (\d+) f(?:ee)?t", text, re.I)), 0)),
        "movement_measure": "turn" if re.search(r"\bduring (?:a|the|this) turn\b", text, re.I) else None,
        "includes_self": bool(re.search(r"\byou or (?:an? |another |one )?(?:ally|allies|creature)", text, re.I)),
        "reactor_hears": bool(re.search(r"\byou can (?:see or |perceive or )?hear\b", text, re.I)),
        "once": once,
    }


def _both(match: TriggerMatch, trigger: str | None) -> TriggerMatch:
    """"You or an ally ..." is the ally kind, whose row also answers the reactor's own event
    (includes_self, combat/factory_compiler.py) -- so it covers both (owner 2026-09-26 review)."""
    if match.kind in ("attacked", "hit", "missed", "damaged") and _YOU_OR_ALLY.search(trigger or ""):
        return replace(match, kind=f"ally_{match.kind}")
    return match


_CREATURE_KIND_TEXT = {
    "creature_save_failed": (re.compile(r"\bfails? (?:a|its|the|their) saving throw", re.I), re.compile(r"\byou(?: to)? fail\b", re.I)),
    "creature_save_succeeded": (re.compile(r"\bsucceeds? on (?:a|its|the|their) saving throw", re.I), None),
    # A plain move; a trigger bound to terrain or state combat does not track ("enters your Molten Terrain", "Buried
    # by your Sand talent", "flies") stays unsupported.
    "moved": (re.compile(r"\bmoves\b", re.I),
              re.compile(r"\byour (?:[A-Z][\w'-]* )*(?:Terrain|Spaces?|Line|Mantle|Field|Domain|Zone|Web|Array)\b|\bBuried\b|\bfl(?:y|ies)\b"
                         r"|\bburrows?\b|\bYour (?:[A-Z][\w'-]* )*Target\b")),
    "any_drop_to_zero": (re.compile(r"\b(?:drops? to 0|reduced to 0|dies)\b", re.I), re.compile(r"\bwould (?:drop|be reduced)\b", re.I)),
    "healed": (re.compile(r"\bregains? (?:hit points|hp)\b|\breceives? (?:supernatural )?healing\b", re.I), None),
}


_UNCHECKED_STATE = re.compile(r"\b(?:that|who) (?:is|are|you (?:damaged|hit|struck))\b|\binvolved in\b", re.I)


READINGS_PATH = Path(__file__).resolve().parents[1] / "authority" / "typed_mechanics" / "trigger_readings.jsonl"
_READING_FIELDS = {"range_ft", "natural_reach", "melee_reach", "crosses", "melee_only", "ranged_only", "includes_self", "any_subject", "self_only", "mark_on", "opportunity_only",
                   "min_move_ft", "source_within_reach", "requires_hearing_technique", "requires_sight", "outcome",
                   "toward", "needs", "requires_mark", "requires_zone_los", "requires_resource", "action", "source_name", "min_cost", "grappling", "at_step", "where"}


def _match_from_event(event: dict[str, Any], reading: str) -> TriggerMatch:
    fields = {key: event[key] for key in _READING_FIELDS if key in event}
    return TriggerMatch(kind=str(event["kind"]), reading=reading, allies_only=bool(event.get("allies")),
                        save_abilities=frozenset(event.get("save_abilities") or ()), damage_types=frozenset(str(kind).upper() for kind in event.get("damage_types") or ()),
                        conditions=frozenset(event.get("conditions") or ()), rolls=frozenset(event.get("rolls") or ()),
                        economies=frozenset(event.get("economies") or ()), natural=frozenset(event.get("natural") or ()),
                        subject_summon_groups=frozenset(event.get("subject_summon_groups") or ()), **fields)


#: A reviewed record's own trigger classification: ``activation.classification`` in the typed authority
#: (reviewed_final.d), ``{"kinds": [...], plus any TriggerMatch limit field}``. The reviewed typing is the source
#: of truth for what the reaction answers, exactly like the typed ``requires_sight``/``requires_shield`` qualifiers
#: in combat/factory_compiler.py: a record that types it is not re-classified from its printed sentence, so the
#: answer cannot change because the sentence was reworded.
CLASSIFICATION = "classification"
_CLASSIFICATION_FIELDS = frozenset({
    "melee_only", "ranged_only", "requires_sight", "range_ft", "save_abilities", "damage_types", "conditions",
    "requires_resource", "requires_mark", "requires_zone_los", "includes_self", "any_subject", "allies_only",
    "self_only", "mark_on", "opportunity_only", "min_move_ft", "source_within_reach",
    "requires_hearing_technique", "rolls", "outcome", "toward", "needs", "economies", "natural", "action",
    "source_name", "min_cost", "grappling", "subject_summon_groups", "where"})
_CLASSIFICATION_SETS = frozenset({"save_abilities", "damage_types", "conditions", "rolls", "economies", "natural",
                                  "subject_summon_groups"})


def typed_classifications(mechanic: dict[str, Any]) -> list[TriggerMatch] | None:
    """The reviewed trigger classification typed in the record, or None to read the printed trigger.

    ``activation.classification.kinds`` lists every kind the printed trigger answers; any ``TriggerMatch`` limit
    field beside it (``range_ft``, ``save_abilities``, ``melee_only``, ...) types that limit too. Limits left out
    still come from the printed sentence, so a record may type only its kinds.
    """
    activation = mechanic.get("activation") or {}
    typed = activation.get(CLASSIFICATION)
    if not isinstance(typed, dict):
        return None
    kinds = typed.get("kinds")
    if not isinstance(kinds, (list, tuple)) or not kinds:
        return None
    fields = {}
    for name in _CLASSIFICATION_FIELDS:
        if name in typed:
            value = typed[name]
            fields[name] = frozenset(value or ()) if name in _CLASSIFICATION_SETS else value
    base = classify_trigger(activation.get("trigger"))
    return [replace(base, kind=str(kind), **fields) for kind in kinds]


def declared_reading(mechanic: dict[str, Any]) -> list[TriggerMatch] | None:
    """The record's own reviewed declaration of what its printed trigger means, one TriggerMatch per event,
    or None.

    A typed record may carry ``activation.trigger_reading`` (authority/typed_mechanics/reviewed_final.d):
    the same event shape as a trigger_readings row (``kind`` plus limits such as ``range_ft``,
    ``includes_self`` or ``requires_sight``, and optionally the ``reading`` sentence). A trigger that names
    two events ("targets you with an attack or harmful effect") declares a list, as a trigger_readings row
    does in its ``events`` -- the engine has a separate hook for each. The compiler then knows the engine
    events without reading the printed prose, which matters for the public test copy: its export rewrites
    printed prose into pseudo-words, so a sentence-only trigger classified there would drop the whole
    reaction (and the ability's tests). It is a declaration, not a guess: the owner's sentence stays in
    ``activation.trigger`` for display, and the reviewed reading stays here.
    """
    activation = mechanic.get("activation") or {}
    row = activation.get("trigger_reading")
    rows = row if isinstance(row, list) else [row]
    matches = [_match_from_event(event, str(event.get("reading") or ""))
               for event in rows if isinstance(event, dict) and event.get("kind")]
    return matches or None


def readings_for(mechanic: dict[str, Any]) -> list[TriggerMatch] | None:
    """Return the reviewed events for this mechanic's current printed trigger.

    A declaration in typed data or sealed ``activation.trigger_events`` is
    authoritative even if display prose is rewritten. Otherwise, the reviewed
    row is keyed by mechanic id and the exact trigger hash, so edited prose does
    not inherit stale semantics; absent a row, the phrase classifier decides.
    """
    activation = mechanic.get("activation") or {}
    trigger = str(activation.get("trigger") or "")
    declared = declared_reading(mechanic)
    if declared is not None:
        return declared
    identity = str(mechanic.get("mechanic_id"))
    row = rows_by_text(READINGS_PATH).get((identity, (mechanic.get("source") or {}).get("text_sha256") or ""))
    # Sealed event grammar is mechanics, not display prose. Keep an available
    # legacy reading's descriptive label while executing the sealed events.
    # This path serves Yang completion/Overkindled and other reviewed readings.
    if activation.get("trigger_events") is not None:
        return [_match_from_event(event, (row or {}).get("reading") or "") for event in activation["trigger_events"]]
    if row is None:
        return None
    return [_match_from_event(event, row.get("reading") or "") for event in row.get("events") or []]


def classify_mechanic_all(mechanic: dict[str, Any]) -> list[TriggerMatch]:
    """Every trigger kind the reaction answers: its typed classification, its reading's events, else the classified kind."""
    typed = typed_classifications(mechanic)
    if typed is not None:
        return typed
    readings = readings_for(mechanic)
    if readings is not None:
        return readings or [TriggerMatch(kind="unsupported")]
    trigger = (mechanic.get("activation") or {}).get("trigger") or ""
    # Recovery alternatives name different moments. A temporary-HP phrase
    # must never make a buff-only trigger answer an ordinary HP regain.
    kinds = _gain_kinds(trigger)
    if kinds:
        base = classify_mechanic(mechanic)
        return [replace(base, kind=kind) for kind in kinds]
    return [classify_mechanic(mechanic)]


def classify_mechanic(mechanic: dict[str, Any]) -> TriggerMatch:
    typed = typed_classifications(mechanic)
    if typed is not None:
        return next((match for match in typed if match.runnable), typed[0])
    readings = readings_for(mechanic)
    if readings is not None:
        # A reading (owner 2026-09-26) is deliberate: its first runnable event stands for the reaction.
        return next((match for match in readings if match.runnable), readings[0] if readings else TriggerMatch(kind="unsupported"))
    trigger = (mechanic.get("activation") or {}).get("trigger")
    result = _both(_classify_mechanic(mechanic, trigger), trigger)
    sanity = _CREATURE_KIND_TEXT.get(result.kind)
    if sanity is not None and (not sanity[0].search(trigger or "") or (sanity[1] is not None and sanity[1].search(trigger or ""))
                               or _UNCHECKED_STATE.search(trigger or "")):
        # Step 8 (owner 2026-09-26): the printed trigger must say it ("forces you to fail a saving throw" is not another
        # creature's failed save) and name no state combat cannot check ("a creature that is Off-Rhythm from you").
        return replace(result, kind="unsupported")
    return result


def _classify_mechanic(mechanic: dict[str, Any], trigger: str | None) -> TriggerMatch:
    base = classify_trigger(trigger)
    if base.kind in {"temp_hp_gained", "benefit_gained"}:
        return base  # explicit gain vocabulary wins over stale normalization
    # Owner 2026-09-26 ("make sure the mechanics aren't damaged"): the reactor's own hit or miss
    # ("After you hit ...") is never an attack on the reactor, whatever the phrase classifier matched.
    reading = _overlay_model_row(mechanic.get("mechanic_id"), (mechanic.get("source") or {}).get("text_sha256"))
    if reading is not None and _overlay_own_action(reading) and not base.kind.startswith("own_"):
        return replace(base, kind="unsupported")
    # Owner 2026-09-26: the normalized-trigger overlay (tools/normalize_triggers.py), matched to this
    # mechanic's *current* trigger text.
    row = _overlay_lookup(mechanic.get("mechanic_id"), (mechanic.get("source") or {}).get("text_sha256"))
    if row is None:
        return base
    kind = kind_for_event(row["event"], row.get("subject"))
    # A DeepSeek-normalized trigger can correct the phrase classifier (it read the whole trigger); the
    # rule-based rows only fill gaps, and neither turns a working kind into "unsupported".
    if kind == "unsupported" or (base.kind != "unsupported" and not _overlay_from_model(row)):
        return base
    # "A creature within reach misses you" is the reactor's own event: the model reading must not widen it to any ally
    # (owner playtest 2026-09-29: Counter Palm answered a miss on a teammate; Iron Forearm Guard had the same reading).
    if base.kind in ("attacked", "hit", "missed", "damaged") and kind == f"ally_{base.kind}" and _SELF_OBJECT.search(trigger or "") \
            and not _OTHERS_TOO.search(trigger or ""):
        return base
    return replace(base, kind=kind)


def distribution(mechanics: dict[str, Any]) -> dict[str, int]:
    """How many reactions in the authority fall into each trigger kind (owner report)."""
    data = rules()
    counts = {kind: 0 for kind in [*data["kind_order"], "unsupported"]}
    for mechanic in mechanics.values():
        if (mechanic.get("activation") or {}).get("economy") != "reaction" or mechanic.get("compiled_by_plugin"):
            continue
        # Owner 2026-09-26: the overlay above can return a kind outside this module's fixed kind_order
        # (a canonical event with no engine hook yet, e.g. "drop_to_zero"); count it too rather than
        # raise, so this report stays the owner's source for which new kinds are worth wiring next.
        match = classify_mechanic(mechanic)
        # A reading whose moment exists but needs an effect combat lacks (Intercepting Strike's attack-off) is not run.
        kind = match.kind if match.runnable or match.kind not in RUNNABLE_KINDS else "unsupported"
        counts[kind] = counts.get(kind, 0) + 1
    return counts
