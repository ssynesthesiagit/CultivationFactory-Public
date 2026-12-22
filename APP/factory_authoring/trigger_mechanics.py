"""Reviewed trigger event sealing, shared by the typed-authority builder and its
synthetic source-binding regressions. Runtime reaction_triggers consumes the
sealed activation.trigger_events/trigger_qualifiers instead of parsing presentation prose.
"""
from __future__ import annotations

import copy


def seal_trigger_events(mechanics: dict[str, dict], readings: dict[tuple[str, str], dict]) -> None:
    """Copy the current source trigger's reviewed event grammar and limits from its reading row.

    A record without a reading row keeps the events typed in its own reviewed record; one with neither
    leaves the phrase classifier in charge.
    """
    from combat.reaction_triggers import trigger_qualifiers

    for key, mechanic in mechanics.items():
        activation = mechanic.get("activation") or {}
        trigger_hash = (mechanic.get("source") or {}).get("text_sha256")
        row = readings.get((key, trigger_hash))
        if row is not None:
            activation["trigger_events"] = copy.deepcopy(row.get("events") or [])
            activation["trigger_qualifiers"] = trigger_qualifiers(activation.get("trigger"), activation.get("trigger"),
                                                               mechanic.get("use_limit"))
