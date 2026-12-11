"""Keep a Concentration technique going without Concentration (the general ``persist_without_concentration`` effect).

A persisted copy's area stops being tied to the Concentration (its own duration still runs: the zone's
``duration_rounds``); the conditions and modifiers that last as long as that copy (CONCENTRATION_END, wherever they
are filed) are put back with the rest of the technique's printed duration instead (combat/ext/effect_durations.py
round clock; an hour or longer lasts the fight); then the Concentration ends, leaving all of that standing.
Conditions retain their instance identity via the evented update API, preserving dependent HP grants and
permissions; conversion is neither removal nor a new grant. Every change is an ordinary evented condition / zone
record, so a saved fight replays it. The caster keeps a record of what was kept: a ``persisted_technique``
condition lasting as long (data: technique, source, the copy's start, the kept condition and modifier ids);
``persisted(engine, actor, technique)`` lists them oldest first and ``end_persisted`` ends one early with all it kept.

The old add-on (the per-ability augment table, the Glamer tag reader and its buttons) is kept read-only in
reference/addons/combat/ext/persist_augment.py (STRIPALL 2026-12-07).
"""

from __future__ import annotations

import copy
from typing import Any


RECORD = "condition:typed.persisted_technique"


def _copies(engine: Any, actor: Any, technique: str) -> list[tuple[str | None, Any]]:
    """(held condition instance id or None for the current one, ConcentrationState), oldest first, of this technique's copies."""
    from .. import concentration

    rows = [(iid, state) for iid, state in concentration.held(actor)]
    if actor.concentration is not None:
        rows.append((None, actor.concentration))
    return [(iid, state) for iid, state in rows
            if concentration.technique_of(engine, state.source_definition_id) == technique]


def _pool(actor: Any) -> str | None:
    from ..roll_modifiers import cp_pool

    return cp_pool(actor)


def _cost(engine: Any, actor: Any, eff: dict[str, Any]) -> int:
    value = int(eff.get("cp", 2))
    if type(value) is not int or value < 0:
        raise ValueError("Persistence price must be a nonnegative integer")
    return value


def _start_round(engine: Any, sequence: int) -> int:
    """The round a copy began in: the last turn start at or before its CONCENTRATION_STARTED."""
    round_number = int(engine.state.round_number)
    for event in reversed(engine.events):
        if int(getattr(event, "sequence", 0) or 0) > int(sequence):
            continue
        if event.event_type == "TURN_STARTED":
            return int((event.payload or {}).get("round") or round_number)
    return round_number


def _expiry(engine: Any, action: Any, started_sequence: int) -> str:
    """The rest of the technique's printed duration, counted from when its copy began."""
    from .. import typed_executor
    from . import effect_durations

    duration = dict(((getattr(action, "parameters", None) or {}).get("typed") or {}).get("duration") or {})
    kind = str(duration.get("kind") or "")
    per_unit = (typed_executor.rules().get("duration_rounds") or {}).get(kind)
    if isinstance(per_unit, int) and per_unit >= 1:
        total = max(1, int(duration.get("amount") or 1)) * per_unit
        left = total - (int(engine.state.round_number) - _start_round(engine, started_sequence))
        return effect_durations.round_token(engine, max(1, left))
    return typed_executor.duration_expiry(engine, {**duration, "concentration": False}) or "UNTIL_REMOVED"


def persist(ctx: Any, eff: dict[str, Any]) -> None:
    from .. import concentration
    from ..condition_requirements import remove_instance

    engine, actor, technique = ctx.engine, ctx.actor, str(eff.get("technique") or "")
    copies = _copies(engine, actor, technique)
    pool, cp = _pool(actor), _cost(engine, actor, eff)
    if not copies or pool is None or int(actor.resources.get(pool, 0)) < cp:
        ctx.rider(f"{eff.get('name')}: you are not concentrating on it, or cannot pay {cp} CP.")
        return
    held_iid, state = copies[-1]
    source = state.source_definition_id
    action = engine.action_catalog.get(source)
    engine._spend_resource(actor, pool, cp, ctx.source)
    if eff.get("rounds") is not None:
        from .effect_durations import round_token
        expires = round_token(engine, int(eff["rounds"]))
    else:
        expires = _expiry(engine, action, int(state.started_sequence))
    starts = concentration.copies(actor, source)
    mine = lambda row_id, row: concentration.owner_copy(concentration.made_at(row_id, row), starts) == int(state.started_sequence)  # noqa: E731
    # 1. Its area stays for its own duration.
    if state.zone_id and state.zone_id in engine.state.zones:
        zone = engine.state.zones[state.zone_id]
        zone.concentration_link = False
        engine._append_event("ZONE_CREATED", zone.source_definition_id, actor_id=zone.owner_id, payload={"zone": zone.model_dump(mode="json")})
        state.zone_id = None
    # 2. What lasts as long as the copy lasts for the rest of the duration instead.
    kept: dict[str, list[list[str]]] = {"conditions": [], "modifiers": []}
    for holder in engine.state.actors.values():
        before_c, before_m = set(holder.conditions), set(holder.modifiers)
        for iid, row in list(holder.conditions.items()):
            data = dict(row.data or {})
            if row.source_definition_id == source and row.expires_on == "CONCENTRATION_END" and mine(iid, row):
                # Detach both representations before ending concentration;
                # otherwise the legacy flag reader removes the kept marker.
                if data.get("concentration") is True and data.get("source") == source:
                    data.update(concentration=False, label=str(data.get("label") or "").replace(" (Concentration)", ""))
                engine._update_condition_data(holder, row, copy.deepcopy(data), ctx.source, expires_on=expires)
                kept["conditions"].append([holder.entity_id, iid])
            elif data.get("concentration") is True and data.get("source") == source:  # a legacy concentration-flagged record
                data.update(concentration=False, label=str(data.get("label") or "").replace(" (Concentration)", ""))
                engine._update_condition_data(holder, row, data, ctx.source)
                kept["conditions"].append([holder.entity_id, iid])
        for mid, row in list(holder.modifiers.items()):
            if row.source_definition_id == source and row.expires_on == "CONCENTRATION_END" and mine(mid, row):
                del holder.modifiers[mid]
                engine._append_event("MODIFIER_REMOVED", ctx.source, actor_id=actor.entity_id, target_ids=(holder.entity_id,),
                                     payload={"modifier_id": mid, "reason": "PERSISTED"})
                engine._add_modifier(holder, row.source_definition_id, row.target_field, row.operation, row.value, row.applies_to,
                                     expires_on=expires)
        kept["conditions"] += [[holder.entity_id, iid] for iid in sorted(set(holder.conditions) - before_c)]
        kept["modifiers"] += [[holder.entity_id, mid] for mid in sorted(set(holder.modifiers) - before_m)]
    # 3. The Concentration ends; what it held stays.
    name = getattr(action, "display_name", None) or eff.get("name")
    engine._apply_condition(actor, RECORD, source, actor.entity_id, expires_on=expires,
                            data={"technique": technique, "source": source, "started": int(state.started_sequence), "kept": kept,
                                  "label": f"{name}: kept without Concentration ({eff.get('name')})"})
    if held_iid is None:
        engine._end_concentration(actor, "PERSISTED")
    else:
        remove_instance(engine, actor, held_iid, ctx.source)
    duration_text = (f"now remains active for {int(eff['rounds']) // 10} minute(s) "
                     if eff.get("rounds") is not None else "now lasts for the rest of its duration ")
    engine._append_event("PASSIVE_TRIGGERED", ctx.source, actor_id=actor.entity_id, target_ids=(actor.entity_id,),
                         payload={"text": f"{eff.get('name')}: {actor.display_name}'s {name} {duration_text}"
                                          f"without Concentration ({cp} CP)."})


def persisted(engine: Any, actor: Any, technique: str) -> list[tuple[str, Any]]:
    """(record instance id, record) of this technique's copies kept without Concentration that still stand, oldest first."""
    rows = [(iid, row) for iid, row in actor.conditions.items() if row.condition_id == RECORD and (row.data or {}).get("technique") == technique]
    return sorted(rows, key=lambda pair: int((pair[1].data or {}).get("started") or 0))


def end_persisted(engine: Any, actor: Any, record_iid: str, source: str, reason: str) -> None:
    """End one kept copy early: the conditions and modifiers it kept, then its record."""
    from ..condition_requirements import remove_instance

    record = actor.conditions.get(record_iid)
    if record is None:
        return
    kept = (record.data or {}).get("kept") or {}
    for holder_id, iid in kept.get("conditions") or []:
        holder = engine.state.actors.get(holder_id)
        if holder is not None and iid in holder.conditions:
            remove_instance(engine, holder, iid, source)
    for holder_id, mid in kept.get("modifiers") or []:
        holder = engine.state.actors.get(holder_id)
        if holder is not None and mid in holder.modifiers:
            del holder.modifiers[mid]
            engine._append_event("MODIFIER_REMOVED", source, actor_id=actor.entity_id, target_ids=(holder.entity_id,),
                                 payload={"modifier_id": mid, "reason": reason})
    remove_instance(engine, actor, record_iid, source)
