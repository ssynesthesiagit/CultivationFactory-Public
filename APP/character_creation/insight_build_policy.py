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
