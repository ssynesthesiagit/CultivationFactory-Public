"""Pure source-authorized readings shared by table and automatic-seat contexts.

A reading must validate that exact viewer's durable source and its live subject.
No audience/team expansion occurs here, and no reading is copied into public
events or another seat's input.
"""
from __future__ import annotations


def readings(engine, viewer):
    """No engine source supplies private readings yet: an empty list."""
    return []


def event_value(event, field, default=None):
    """One committed event field, for native models and journal dictionaries."""
    return event.get(field, default) if isinstance(event, dict) else getattr(event, field, default)


def event_audience(engine, event):
    """Intersection of explicit source audiences; None preserves public history.

    Shared by target_knowledge.recent_events and the public tabletop feed.
    This projects retained native inputs; it adds no fact, clock or journal row.
    """
    payload = event_value(event, 'payload', {}) or {}
    return (frozenset(event_value(event, 'target_ids', ()) or ())
            if event_value(event, 'event_type') == 'CONDITION_REMOVED' and payload.get('concealed')
            else None)
