"""Build advice shared by guided menus, Stage plans and seeded generation.

This is an automatic-build preference, not an acquisition rule. Menus and
Stage 2 still enforce printed prerequisites and exactly one branch per level;
owner-selected ability improvements are never replaced.
"""

from functools import lru_cache
from pathlib import Path
import re

from rule_files import rule_json


@lru_cache(maxsize=1)
def printed_insight_rules():
    """Owner rules used for advice when frozen choices carry short summaries."""
    return rule_json(Path(__file__).resolve().parents[1] / "authority/typed_mechanics/rules_text.json")


# Shared, data-driven evidence that a character will use an Insight's printed
# benefit.  Tiers rank the evidence; none of them is an acquisition rule.
INSIGHT_USE_TIERS = {"synergy": 3, "path": 2, "resource": 2, "combat": 1}
PATH_RESOURCES = {
    "tianxia.path.qi_cultivation": "Qi",
    "tianxia.path.body_refining": "Stamina",
    "tianxia.path.spirit_awakening": "Resonance",
}
# Every owned Aspect talent is activated with Cultivation Points.
ASPECT_RESOURCE_PATTERN = r"\bCP\b|Cultivation Points?"
# Paragraphs about downtime, travel, training, pills, spirit stones or hours-long
# procedures are not combat or resource use. A benefit is downtime-only when
# no other paragraph shows use; mixed benefits keep their combat/resource use.
DOWNTIME_BENEFIT_PATTERN = (r"downtime|while traveling|training|\bpills?\b|spirit stones?|\bgp\b|"
                            r"Cultivation Checks? (?:made )?to\b|uninterrupted hours|session (?:immediately )?fails")
# A sentence that only forbids something ("It never functions during
# Initiative", "you cannot take Reactions") is a restriction, not a use. A
# session-based recharge or expiry ("before your next Full Cultivation Session")
# is not downtime: the benefit itself is still used in play.
RESTRICTION_PATTERN = r"\b(?:cannot|can't|never|does not|do not|fails?)\b"
COMBAT_USE_WORDS = {"attack roll": "attack rolls", "saving throw": "saving throws", "armor class": "Armor Class",
                    "ac": "Armor Class", "damage": "damage", "hit points": "Hit Points", "temporary hp": "temporary Hit Points",
                    "initiative": "initiative", "reaction": "Reactions", "bonus action": "Bonus Actions",
                    "resistance": "resistance"}
_SYNERGY_KINDS = {"aspect", "talent", "subpath", "tradition"}
_REALM_WORDS = ("mortal", "foundation", "core formation", "nascent soul", "realm")


@lru_cache(maxsize=None)
def _words(value):
    return " ".join(re.sub(r"^tianxia\.(?:aspect|path|subpath|tradition|talent)\.|[._\-]+|\baspect\b", " ",
                           str(value).lower()).split())


def _printed_text(row):
    text = row.get("full_rules_text") or row.get("description") or ""
    if row.get("source"):
        text = printed_insight_rules().get(row.get("choice_id") or row.get("record_id"), text)
    return text


def unverified_prerequisites(row, present_ids):
    """Printed prerequisite clauses the build cannot show it meets.

    Typed prerequisites are enforced by the menus. A printed clause that names
    nothing typed or owned (a bond, a package, a feature) is unverifiable, so an
    automatic build does not recommend the Insight; owners may still pick it.
    """
    clauses = _prerequisite_clauses(_printed_text(row))
    if not clauses:
        return []
    known = [_words(relation.get("target_id")) for relation in row.get("prerequisites") or []
             if isinstance(relation, dict) and relation.get("target_id")]
    known = [name for name in (*known, *map(_words, present_ids)) if name]
    names = "\n".join(known)
    return [clause for clause, options in clauses
            if not any(option in names or any(name in option for name in known) for option in options)]


@lru_cache(maxsize=None)
def _prerequisite_clauses(text):
    """((clause, its alternatives), ...) of a printed prerequisite, without levels and Realms."""
    match = re.search(r"\*\*Prerequisites?:\*\*\s*([^\n]*)", text)
    if not match:
        return ()
    # The Bible prints prerequisite, Ability Bonus and Repeatable as one
    # middle-dot separated header line; the prerequisite clause ends at the
    # next printed field (the cat3 compiler splits the same way).
    prerequisite_text = re.split(r"\s+[\u00b7|]\s+", match.group(1), maxsplit=1)[0]
    found = []
    for clause in re.split(r",|;|\band\b", prerequisite_text.rstrip(". ")):
        clause = _words(re.sub(r"\bCL\s*\d+\+?", "", clause, flags=re.I))
        if clause and not any(word in clause for word in _REALM_WORDS):
            found.append((clause, tuple(option.strip() for option in re.split(r"\bor\b", clause) if option.strip())))
    return tuple(found)


def insight_use(row, present_ids, names=None):
    """``(tier, reason)`` when the build will use the printed benefit, else None.

    Shared by the linear menus and the read-only build audit. Owned Aspect,
    Talent, Subpath or Tradition prerequisites prove synergy; a typed Path
    prerequisite proves Path synergy; a resource the build has, or a combat
    statistic, proves use. A +1 alone, an unverifiable printed prerequisite or
    a downtime-only benefit is not use.
    """
    present = set(present_ids)
    authority = row.get("stage2_authority") or {}
    relations = list(row.get("prerequisites") or []) + list(row.get("parent_relationships") or [])
    synergy = set(authority.get("owning_canonical_aspect_ids") or [])
    paths = set()
    for relation in relations:
        if isinstance(relation, dict) and isinstance(relation.get("target_id"), str):
            if relation.get("kind") in _SYNERGY_KINDS:
                synergy.add(relation["target_id"])
            elif relation.get("kind") == "path":
                paths.add(relation["target_id"])
    # Strip the score and access paragraphs: those are not cultivation benefits.
    paragraphs = [paragraph for paragraph in _printed_text(row).split("\n\n")
                  if paragraph.strip(" -*#\n") and not any(word in paragraph.lower() for word in
                                                         ("ability increase", "prerequisite", "repeatable"))]
    if not paragraphs or unverified_prerequisites(row, present):
        return None
    downtime = [paragraph for paragraph in paragraphs if re.search(DOWNTIME_BENEFIT_PATTERN, paragraph, re.I)]
    active = " ".join(sentence for paragraph in paragraphs if paragraph not in downtime
                      for sentence in re.split(r"(?<=[.;])\s+|\n", paragraph)
                      if not re.search(RESTRICTION_PATTERN, sentence, re.I))
    use = _active_use(active, present)
    if synergy:
        owned = sorted(synergy & present)
        if not owned or (downtime and use is None):
            return None  # Not owned, or a downtime-only project/training benefit.
        name = (names or {}).get(owned[0]) or _display_words(owned[0])
        return INSIGHT_USE_TIERS["synergy"], f"builds on your {name}" + (f"; {use[1]}" if use else "")
    if use is not None and paths & present:
        # Path synergy ranks above generic use, but still needs a used benefit.
        path = sorted(paths & present)[0]
        name = (names or {}).get(path) or _display_words(path)
        return INSIGHT_USE_TIERS["path"] + 0.5, f"{name} Path; {use[1]}"
    return use


def _display_words(value):
    """Readable fallback for an id with no display row (never a raw code name)."""
    return _words(re.sub(r"^TAL_", "", str(value))).title()


def _active_use(text, present):
    """``(tier, plain description)`` of a resource or combat use, else None."""
    for path, resource in PATH_RESOURCES.items():
        if path in present and re.search(r"\b" + resource + r"\b", text, re.I):
            return INSIGHT_USE_TIERS["resource"], f"uses your {resource}"
    owns_aspect = any(value.startswith("tianxia.aspect.") for value in present)
    if owns_aspect and re.search(ASPECT_RESOURCE_PATTERN, text):
        return INSIGHT_USE_TIERS["resource"], "spends or restores Cultivation Points for your Aspect talents"
    found = [label for word, label in COMBAT_USE_WORDS.items()
             if re.search(r"\b" + re.escape(word) + r"s?\b", text, re.I)]
    if found:
        return INSIGHT_USE_TIERS["combat"], "in combat: " + ", ".join(dict.fromkeys(found[:2]))
    return None


def used_insight_benefit(row, present_ids, names=None):
    """Compatibility wrapper used by the read-only audit."""
    return insight_use(row, present_ids, names) is not None


def _modifier(score):
    return (score - 10) // 2
