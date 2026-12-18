"""Normalized-trigger overlay lookup (owner 2026-09-26): a reversible layer over
combat/reaction_triggers.py's free-text classifier.

Built by tools/normalize_triggers.py (or, while Command Code usage was exhausted, hand-normalized
by the agent -- see each row's "model" field) from
authority/typed_mechanics/trigger_normalization.jsonl. Each row rewrites one mechanic's trigger into
the shared canonical grammar (docs/rules/TRIGGER_NORMALIZATION_REVIEW.md) and records the
agent-assigned canonical event id, grounded in that mechanic's own trigger text (no invented
numbers, marks, or events -- see tools/normalize_triggers.py's validator).

combat/reaction_triggers.py's classify_mechanic prefers an approved row here, keyed by
(mechanic_id, sha256 of the mechanic's printed source text) so an edited text silently falls
back to the old free-text path until it is renormalized. Rows carry typed fields only
(event/subject/range/mark); a row the typed fields cannot honour is event "other" (GM handling).
Rows with confidence "low" or
intent_changed=True are kept in the file (for the owner's review doc) but never used automatically:
"approved" is only true for confidence high/medium with intent_changed False.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

OVERLAY_PATH = Path(__file__).resolve().parents[1] / "authority" / "typed_mechanics" / "trigger_normalization.jsonl"
_CACHE: dict[str, Any] = {}


def from_model(row: dict[str, Any]) -> bool:
    return "deepseek" in str(row.get("model") or "")


import re

# The reactor's own action ("When you hit ...", "After you miss ..."): not an attack on the reactor
# (owner 2026-09-26 check: the rewrite mapped 15 of these to "an attack hits you").
# Rows carry typed fields only (event, subject, range_ft, attack_filter, mark_name): the stored
# trigger phrase is gone (OLDDATAALL5), so enforceability is decided once here from those fields.
# A row whose event/subject pair maps to no kind is GM handling, never a wider firing.
_MARK_RE = re.compile(r"\bbearing your\b|\ba marked\b|\bwith a mark\b", re.I)
_MARK_KINDS = frozenset({"attacked", "hit", "missed", "technique_used"})


def own_action(row: dict[str, Any]) -> bool:
    return str(row.get("event") or "") == "own_action"


def enforceable(row: dict[str, Any]) -> bool:
    """True when the row's typed event and subject map to a runnable kind (see kind_for_event).

    A reactor's own-action row is never enforceable here: the classifier's own-action guard
    in reaction_triggers handles it, as before."""
    if own_action(row):
        return False
    return kind_for_event(str(row.get("event") or ""), row.get("subject")) != "unsupported"


def usable(row: dict[str, Any]) -> bool:
    """A rule-based row needs its own approval; a model row is used at high or medium confidence even
    when it says it simplified the wording (the owner asked for normalized wording that keeps the
    intent; the review doc lists those first)."""
    if row.get("event") in (None, "", "other"):
        return False  # the grammar's catch-all: nothing for combat to key off
    if not enforceable(row):
        return False
    if from_model(row):
        return str(row.get("confidence") or "") in ("high", "medium")
    return bool(row.get("approved", False))

# Canonical event id -> reaction_triggers.py "kind". attacked/hit/missed/damaged/save are the kinds
# runnable today (RUNNABLE_KINDS); the rest keep their own name rather than folding into an existing
# kind, so the owner's distribution report shows real counts once an engine hook exists for them
# "other" -- the grammar's explicit
# catch-all for wording it cannot express -- maps to "unsupported", matching the old classifier's
# default for anything it does not recognize.
EVENT_TO_KIND = {
    "attacked": "attacked",
    "hit": "hit",
    "missed": "missed",
    "damaged": "damaged",
    # save_made and save_failed both land on the classifier's one existing "save" kind (its regexes
    # already treat "you fail a saving throw" and "you make a saving throw" the same way); a
    # bare "succeeds" is new behavior with no engine hook yet, so it keeps its own name.
    "save_made": "save",
    "save_failed": "save",
    "save_succeeded": "save_succeeded",
    "drop_to_zero": "drop_to_zero",
    "bloodied": "bloodied",
    "condition_gained": "condition_gained",
    "technique_targets": "technique_targets",
    "technique_used": "technique_used",
    "critical_hit": "critical_hit",
    "natural_1": "natural_1",
    "moved": "moved",
    "own_action": "own_action",
    "other": "unsupported",
}


def _load() -> dict[tuple[str, str], dict[str, Any]]:
    mtime = (OVERLAY_PATH.stat().st_mtime_ns if OVERLAY_PATH.is_file() else None,)
    if _CACHE.get("mtime") != mtime:
        rows: dict[tuple[str, str], dict[str, Any]] = {}
        if OVERLAY_PATH.is_file():
            for line in OVERLAY_PATH.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    row = json.loads(line)
                    rows[(row["mechanic_id"], row["text_sha256"])] = row
        _CACHE.update(mtime=mtime, rows=rows)
    return _CACHE["rows"]


def lookup(mechanic_id: str | None, source_text_sha256: str | None) -> dict[str, Any] | None:
    """The approved normalization row for this mechanic's current printed text, or None.

    None if there is no row, the row is not approved, or the stored hash no longer matches
    the mechanic's source text hash (the printed text changed since it was normalized).
    """
    if not mechanic_id:
        return None
    row = _load().get((mechanic_id, source_text_sha256 or ""))
    if row is None or not usable(row):
        return None
    return row


_ALLY_KINDS = {"attacked": "ally_attacked", "hit": "ally_hit", "missed": "ally_missed", "damaged": "ally_damaged"}
_GENERIC_CREATURES = {"a creature", "a hostile creature", "one creature", "an enemy", "another creature", "a creature you can see",
                      "a creature you can perceive", "a hostile creature you can see", "any creature"}


def model_row(mechanic_id: str | None, source_text_sha256: str | None) -> dict[str, Any] | None:
    """The model row for this mechanic's current printed text, used or not (it also tells the
    phrase classifier when a trigger has a limit combat can't check)."""
    row = _load().get((mechanic_id or "", source_text_sha256 or ""))
    return row if row is not None and from_model(row) else None


def kind_for_event(event: str, subject: str | None = "you") -> str:
    """The runnable kind for a normalized trigger.  The subject matters (owner 2026-09-26 merge review):
    "an ally takes damage" is the ally hook, not the reactor taking damage; triggers about other,
    unidentified creatures stay unsupported. A creature "bearing your Mark" or "marked" is tracked now
    (combat/typed_executor.py's block_mark) for the four kinds whose triggering creature is a single
    fixed other actor -- combat/typed_reactions.py's bears_mark enforces it at runtime."""
    who = str(subject or "you").strip().lower()
    if who in ("", "you"):
        return EVENT_TO_KIND.get(event, "unsupported")
    if who.startswith("an ally") or who.startswith("you or an ally"):
        return _ALLY_KINDS.get(event, "unsupported")
    if event in ("attacked", "hit", "missed") and _MARK_RE.search(who):
        return EVENT_TO_KIND[event]
    # Step 8 (owner 2026-09-26): any creature in range -- typed_reactions offers a harmful reaction only against a
    # hostile creature and a helpful one only for you or an ally.
    creature = who in _GENERIC_CREATURES or who.startswith("a creature within") or who.startswith("one creature within")
    if creature and event in _ALLY_KINDS:
        return _ALLY_KINDS[event]
    if creature and event == "moved":
        return "moved"
    if (creature or _MARK_RE.search(who)) and event == "drop_to_zero":
        return "any_drop_to_zero"
    if (creature or _MARK_RE.search(who)) and event in ("save_failed", "save_succeeded"):
        return "creature_" + event
    # "a creature / a hostile creature uses a technique" only: marked, willing or specific creatures need
    # state combat doesn't track, and the hook answers hostile techniques.
    if event == "technique_used" and (who in ("a creature", "a hostile creature", "one creature", "an enemy") or _MARK_RE.search(who)):
        return EVENT_TO_KIND[event]
    return "unsupported"
