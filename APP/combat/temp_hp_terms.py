"""Pure Temporary HP term grouping shared by execution and AI support queries."""
from __future__ import annotations
import json
from typing import Any


def lose(engine, actor, source, source_actor_id, why, *, maximum=None):
    """Remove up to the stated amount, or the whole pool."""
    before = actor.temporary_hp
    amount = min(before, maximum) if maximum is not None else before
    actor.temporary_hp -= amount
    if amount:
        engine._append_event('TEMP_HP_GRANTED', source, actor_id=source_actor_id, target_ids=(actor.entity_id,),
                             payload={'offered': 0, 'before': before, 'after': actor.temporary_hp, 'removed_by': why})
    return amount


def is_temp_hp_term(effect: dict[str, Any]) -> bool:
    """One term of a Temporary HP sum: an amount from a named formula (PB, CL, the key modifier) or from dice.
    Not a row that restates the whole printed amount ("text:...") and not a bare flat one (the alternatives
    of a realm table), which stay grants of their own."""
    formula = str(effect.get("formula") or "")
    return effect.get("type") == "temp_hp" and not effect.get("deferred") and (
        bool(effect.get("dice") or effect.get("dice_by_cl")) or (bool(formula) and formula != "none" and not formula.startswith("text:")))


def fold_temp_hp(effects: list[dict[str, Any]], anchor: dict[str, Any], folded: set[int], *, eligible) -> dict[str, Any]:
    """The typing splits "Temporary HP equal to your Proficiency Bonus + your Path key ability modifier" into a row
    per term, and the engine keeps only the largest grant, so Coagulate gave 4 where it printed 4 + 4.
    The anchor row carries every term of the same grant as ``parts`` and the other rows are skipped.  Rows that
    repeat one term (a model and a model_v2 row for the same "PB") count once."""
    if not is_temp_hp_term(anchor):
        return anchor
    terms: dict[str, dict[str, Any]] = {}
    rows: list[dict[str, Any]] = []
    for row in effects:
        if (isinstance(row, dict) and is_temp_hp_term(row) and row.get("applies_to") == anchor.get("applies_to")
                and row.get("modifier_once") == anchor.get("modifier_once") and eligible(row)):
            rows.append(row)
            terms.setdefault(json.dumps([row.get(key) for key in ("formula", "dice", "dice_by_cl", "flat")], sort_keys=True), row)
    if len(terms) < 2:
        return anchor
    folded.update(id(row) for row in rows)
    return {**anchor, "parts": list(terms.values())}


def advance_grant(current, payload, source, sequence):
    """The grant identity ``current`` becomes after one recorded ``TEMP_HP_GRANTED``.

    ``current`` is ``None`` or a ``(source_definition_id, pool it put there, sequence, expires)`` record,
    and the return value is the same shape. ``expires`` is the source effect's persisted exact-turn
    deadline (``deadline_name``), or ``None`` when the grant has no printed end. Only a receipt that
    actually raised the pool (``after > before``) establishes a new identity -- the engine keeps the
    larger pool (combat/gate2_engine.py ``_grant_temp_hp`` writes ``temporary_hp = max(before,
    offered)``), so a smaller or equal offer is rejected and the creature is still holding the grant it
    had. A receipt that emptied the pool leaves no grant at all; every other receipt leaves ``current``
    exactly as it was.
    """
    payload = payload or {}
    before, after = int(payload.get("before") or 0), int(payload.get("after") or 0)
    if after > before:
        return (str(source or ""), after, int(sequence), payload.get("expires"))
    if after < before and after == 0:
        return None
    return current


def deadline_name(engine, expires_on, *, source_actor_id, holder_id):
    """The persisted exact-turn name for a grant's printed end, or ``None`` when it has no clock.

    ``expires_on`` is an engine expiry name (``effect_expiry``). Names this module's turn-clock family
    already stores are kept as written; the sealed engine's own names are converted to that family here,
    while the source and holder turn counters are still current, so a later reader compares exact turns
    instead of re-answering "whose next turn is it now". ``UNTIL_REMOVED``, Concentration and any
    unknown name have no exact clock and answer ``None`` (the grant outlives nothing by time).
    """
    from .effect_endings import END_AT, START_AT, parse, parse_round

    name = str(expires_on or "")
    if not name or name in ("UNTIL_REMOVED", "CONCENTRATION_END"):
        return None
    if parse(name) is not None or parse_round(name) is not None:
        return name
    actors = engine.state.actors
    source = actors.get(str(source_actor_id or ""))
    holder = actors.get(str(holder_id or ""))
    if name == "END_OF_CURRENT_TURN":
        actor = actors.get(str(engine.state.current_actor_id or ""))
        return None if actor is None else f"{END_AT}:{actor.entity_id}:{int(actor.turns_started)}"
    if name == "START_OF_SOURCE_NEXT_TURN" and source is not None:
        return f"{START_AT}:{source.entity_id}:{int(source.turns_started) + 1}"
    if name == "END_OF_HOLDER_NEXT_TURN" and holder is not None:
        return f"{END_AT}:{holder.entity_id}:{int(holder.turns_started) + 1}"
    if name.startswith("END_OF_SOURCE_TURN_AT:"):
        number = name.rsplit(":", 1)[-1]
        return f"{END_AT}:{source.entity_id}:{int(number)}" if source is not None and number.isdigit() else None
    if name in ("START_OF_TARGET_NEXT_TURN", "END_OF_TARGET_NEXT_TURN") and holder is not None:
        edge = START_AT if name.startswith("START") else END_AT
        return f"{edge}:{holder.entity_id}:{int(holder.turns_started) + 1}"
    return None


def held_grant(events, entity_id):
    """(source_definition_id, pool it put there, sequence, expires) of the grant ``entity_id`` holds, or None.

    Stop at the latest receipt that raised or emptied the pool; a rejected offer does not replace it.
    """
    for event in reversed(events):
        if event.event_type != "TEMP_HP_GRANTED" or entity_id not in (event.target_ids or ()):
            continue
        grant = advance_grant(None, event.payload, event.source_definition_id, event.sequence)
        if grant or event.payload.get("before") and not event.payload.get("after"):
            return grant
    return None



LIFETIME = 'condition:typed.temp_hp_lifetime'


def _capture_lifetime(ctx, row):
    from contextlib import contextmanager
    @contextmanager
    def capture():
        first = len(ctx.engine.events)
        yield
        from .typed_executor import effect_expiry
        grants = [e for e in ctx.engine.events[first:] if e.event_type == 'TEMP_HP_GRANTED'
                  and e.source_definition_id == ctx.source and e.actor_id == ctx.actor.entity_id
                  and int(e.payload.get('after') or 0) > int(e.payload.get('before') or 0)]
        for grant in grants:
            for aid in grant.target_ids:
                actor = ctx.engine.state.actors[aid]
                expires = effect_expiry(ctx, row, actor, condition=True, fallback=None)
                if expires in (None, '', 'UNTIL_REMOVED'):
                    continue
                ctx.engine._apply_condition(actor, LIFETIME, ctx.source, ctx.actor.entity_id,
                    expires_on=expires, data={'grant_sequence': grant.sequence,
                    'source_cl': int(ctx.numbers.get('cl') or 0),
                    'label': 'Temporary HP duration'})
    return capture()


def capture_timed_grant(ctx, row):
    """Every timed native Temporary HP grant keeps its printed clock, in every fight.

    The printed duration is a rule of the row, not of whichever creature happens to be on the map, so
    the same pool expires the same way with or without a Maw Feast owner present.
    """
    if row.get('type') != 'temp_hp' or not (row.get('expires_on') or row.get('duration')):
        return None
    return _capture_lifetime(ctx, row)


def end_with_the_pool(engine, event_type, kwargs):
    """What lasts only as long as a creature's Temporary HP (``expires_on``: TEMP_HP_GONE) ends when the last of them is gone."""
    if event_type not in ('DAMAGE_COMMITTED', 'TEMP_HP_GRANTED'):
        return
    for aid in kwargs.get('target_ids') or ():
        actor = engine.state.actors[aid]
        if actor.temporary_hp > 0:
            continue
        for iid, held in list(actor.conditions.items()):
            if held.expires_on == 'TEMP_HP_GONE':
                engine._remove_condition_instance(actor, iid, held.source_definition_id, actor_id=aid, expected=held, expiring=True,
                    payload={'instance_id': iid, 'condition_id': held.condition_id, 'checkpoint': 'TEMP_HP_GONE'})
        for mid, held in list(actor.modifiers.items()):
            if held.expires_on == 'TEMP_HP_GONE':
                engine._remove_modifier_instance(actor, mid, held.source_definition_id, actor_id=aid, expected=held, expiring=True,
                    payload={'modifier_id': mid, 'checkpoint': 'TEMP_HP_GONE'})


def end_timed_grant(engine, event_type, kwargs):
    end_with_the_pool(engine, event_type, kwargs)
    ended = kwargs.get('ended_effect') or {}
    if event_type != 'CONDITION_REMOVED' or ended.get('condition_id') != LIFETIME:
        return
    for aid in kwargs.get('target_ids') or ():
        actor = engine.state.actors[aid]
        grant = held_grant(engine.events, aid)
        if grant is None or grant[2] != ended['data']['grant_sequence'] or actor.temporary_hp <= 0:
            continue
        lose(engine, actor, ended['source_definition_id'], ended['source_actor_id'], 'Its original duration ended')
