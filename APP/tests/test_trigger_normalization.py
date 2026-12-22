"""Trigger normalization overlay (owner 2026-09-26): one shared canonical grammar for every reaction /
triggered feature's trigger, so combat can classify them reliably. This is a reversible overlay --
combat/trigger_overlay.py, consulted by combat/reaction_triggers.py's classify_mechanic -- built from
authority/typed_mechanics/trigger_normalization.jsonl (tools/normalize_triggers.py). It never edits the
rulebook sources, the catalog, or character creation.
"""
from __future__ import annotations

import json

from combat import trigger_overlay
from combat.reaction_triggers import classify_mechanic


# ------------------------------------------------------------------ overlay lookup (combat/trigger_overlay.py)
def _write_overlay(tmp_path, rows):
    path = tmp_path / "trigger_normalization.jsonl"
    with path.open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row) + "\n")
    return path


def _row(mechanic_id, source_text_sha256, event, approved=True, **extra):
    # Rows are typed fields keyed by the mechanic printed source text hash (OLDDATAALL5):
    # the lookup no longer hashes any stored trigger phrase.
    return {
        "mechanic_id": mechanic_id, "text_sha256": source_text_sha256,
        "event": event, "approved": approved, **extra,
    }


def test_kind_for_event_maps_saves_to_the_one_existing_save_kind():
    assert trigger_overlay.kind_for_event("save_made") == "save"
    assert trigger_overlay.kind_for_event("save_failed") == "save"
    assert trigger_overlay.kind_for_event("hit") == "hit"
    assert trigger_overlay.kind_for_event("other") == "unsupported"
    assert trigger_overlay.kind_for_event("nonsense") == "unsupported"
    assert trigger_overlay.kind_for_event("drop_to_zero") == "drop_to_zero"  # new kind, kept distinct for future wiring


# ------------------------------------------------------------------ classify_mechanic prefers the overlay
def test_classify_mechanic_uses_an_approved_overlay_row_over_the_old_classifier(tmp_path, monkeypatch):
    # The old free-text classifier cannot recognize this odd phrasing at all (would be "unsupported"),
    # but the overlay says it is a clean "damaged" trigger.
    trigger = "You would suffer harm from a hostile source"
    path = _write_overlay(tmp_path, [_row("ODD_WORDING_TEST", "hash-odd", "damaged")])
    monkeypatch.setattr(trigger_overlay, "OVERLAY_PATH", path)
    trigger_overlay._CACHE.clear()
    mechanic = {"mechanic_id": "ODD_WORDING_TEST", "source": {"text_sha256": "hash-odd"},
                "activation": {"economy": "reaction", "trigger": trigger}}
    match = classify_mechanic(mechanic)
    assert match.kind == "damaged"
    assert match.runnable


def test_classify_mechanic_falls_back_when_no_overlay_row_exists(tmp_path, monkeypatch):
    path = _write_overlay(tmp_path, [])
    monkeypatch.setattr(trigger_overlay, "OVERLAY_PATH", path)
    trigger_overlay._CACHE.clear()
    mechanic = {"mechanic_id": "NEVER_NORMALIZED", "activation": {"economy": "reaction", "trigger": "You fail a saving throw."}}
    match = classify_mechanic(mechanic)
    assert match.kind == "save"


def test_classify_mechanic_still_reports_filters_from_the_original_text(tmp_path, monkeypatch):
    # The minimal edit only overrides "kind"; melee/ranged/range/sight filters still come from the
    # original free-text parse (classify_trigger), whether or not the overlay fires.
    trigger = "A creature within 30 feet hits you with a ranged attack"
    path = _write_overlay(tmp_path, [_row("FILTERS_TEST", "hash-filters", "hit")])
    monkeypatch.setattr(trigger_overlay, "OVERLAY_PATH", path)
    trigger_overlay._CACHE.clear()
    mechanic = {"mechanic_id": "FILTERS_TEST", "source": {"text_sha256": "hash-filters"},
                "activation": {"economy": "reaction", "trigger": trigger}}
    match = classify_mechanic(mechanic)
    assert match.kind == "hit"
    assert match.range_ft == 30
    assert match.ranged_only is True


def test_rewrites_that_would_break_a_mechanic_are_not_used():
    """Check that the trigger normalization does not damage the mechanics."""
    from combat.trigger_overlay import enforceable, own_action, usable

    # Rows are typed fields only (OLDDATAALL5): enforceability is the typed event/subject
    # mapping (kind_for_event), decided once in trigger_overlay.enforceable.
    base = {"model": "deepseek/deepseek-v4.1-flash via commandcode", "confidence": "high", "event": "hit", "subject": "you"}
    # A reactor's own hit is its own event kind, never a usable attack-on-you row.
    assert own_action({**base, "event": "own_action"}) and not usable({**base, "event": "own_action"})
    assert enforceable({**base, "event": "damaged"})
    # A marked creature is tracked for the hit/attacked/missed kinds.
    assert enforceable({**base, "event": "hit", "subject": "a creature bearing your Storm Mark"})
    # A row whose typed fields map to no kind goes to GM handling, never a wider firing.
    assert not enforceable({**base, "event": "other"})
    assert not enforceable({**base, "event": "damaged", "subject": "the wizard's tower"})
