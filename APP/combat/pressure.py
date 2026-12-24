"""A pool that fills during a fight (a Foundation's one point, a subpath's Charges or Beats) and body-pressure saves, as data.

Rows in the character's typed_passives (combat/rules/feature_blocks.d, compiled by typed_reactions.compile_blocks):

  generate    gain 1 of ``resource_id`` (up to ``max``, once a round, or with "per": "turn" once a turn) after an event that
              one of the ``on`` lines names (combat/event_filters.py); ``max`` and a line's ``least`` may be "pb". ``refresh``: gaining it again while held renews its time.
              ``expires``: "end_of_next_turn" -- gone at the end of the owner's next turn (one gained on its own turn
              lasts through the following one); null keeps it. ``exclude_own_spend``: not from an ability this pool paid for
  save_bonus  +``bonus`` to a save of ``abilities`` against ``against`` (conditions, or "forced_movement"), once a round

What an event gives comes after that event, so it cannot pay for the same event (combat/activation_payments.py).
"""

from __future__ import annotations

from typing import Any

CLOCK = "pressure_round_clock"  # a turn flag: kept across turns ("_round_") and restored when a saved fight is reloaded


def _rows(engine: Any, actor: Any, block: str) -> list[dict[str, Any]]:
    return [row for row in (getattr(engine, "typed_passive_rows", {}) or {}).get(actor.entity_id, []) if row.get("block") == block]


def _clock(engine: Any, actor: Any) -> dict[str, Any]:
    """Per-resource bookkeeping kept on the fighter. It lives in a turn flag whose key survives turn resets: a fight
    reloads by replaying its events, which restore turn flags but not a condition's data changed in place."""
    return actor.turn_flags.setdefault(CLOCK, {})


def generate(engine: Any, actor: Any, row: dict[str, Any], event: dict[str, Any]) -> None:
    """Gain, or for a ``refresh`` row renew, the pool when the event is one of the row's."""
    from .event_filters import _in_state, fits

    resource = row["resource_id"]
    entry = _clock(engine, actor).get(resource) or {}
    now = f"{engine.state.round_number}:{engine.state.current_actor_id}" if row["per"] == "turn" else engine.state.round_number
    clock = "round" + row.get("own_clock", "")  # "from each trigger no more than once per round"
    if resource not in actor.resources or actor.current_hp <= 0 or entry.get(clock) == now \
            or row.get("unless") and _in_state(engine, actor, actor, row["unless"]):
        return
    held = actor.resources[resource] >= (row["max"] or actor.resource_maximums[resource])
    if held and not row["refresh"] and not row.get("overflow") or not any(line["event"] == event["kind"] and fits(engine, actor, line, event) for line in row["on"]):
        return
    if row.get("exclude_own_spend"):
        from .paid_relocation import current_activation

        activation = current_activation(engine)
        if activation is not None and activation.actor_id == actor.entity_id and dict(activation.payments).get(resource, 0) > 0:
            return
    if not held:
        engine._gain_resource(actor, resource, 1, f"passive:{row['feature_id']}")
    schedule_expiry(engine, actor, resource, row["expires"])
    _clock(engine, actor).setdefault(resource, {})[clock] = now
    if not held or row.get("overflow"):  # "when you would gain it at maximum"
        from .typed_reactions import on_event

        cause = next((who for who in (event.get("subject"), event.get("actor")) if who is not None and who is not actor), actor)
        on_event(engine, {"kind": "pool_full" if held else "pool_gained", "pool": resource, "gained_by": event["kind"], "actor": actor, "subject": cause, "source_id": row["feature_id"]})


def schedule_expiry(engine: Any, actor: Any, resource: str, expires: str | None,
                    temporary: tuple[int, int] | None = None) -> None:
    """Arm an explicitly timed gain, including generic reaction gains.

    Only end_of_next_turn and one_minute opt in. Integer clock fields share the existing
    pressure lifecycle and survive table commits and cold reloads. ``temporary`` is (held before, gained) for
    Temporary CP: only what was gained, and is still unspent, goes away; it is spent before the real points.
    """
    if expires in ("end_of_next_turn", "one_minute"):
        entry = _clock(engine, actor).setdefault(resource, {})
        # The newest arming owns the clock. A Returning Field timed gain may
        # still carry expires_after_turn; leaving it beside ends_left would
        # let a stale counter expire a later, untimed Dew gain.
        entry.pop("expires_after_turn", None)
        entry["ends_left"] = 10 if expires == "one_minute" else 2 if engine.state.current_actor_id == actor.entity_id else 1
        if temporary:
            base, amount = entry.get("temporary") or temporary
            entry["temporary"] = [min(base, temporary[0]), amount + temporary[1] if "temporary" in entry else amount]


def on_turn_ended(engine: Any, actor: Any) -> None:
    """Waiting damage lands, and a Pulse that lasts until the end of its holder's next turn runs out."""
    from . import deferred_damage

    deferred_damage.on_turn_ended(engine, actor)
    clock = actor.turn_flags.get(CLOCK) or {}
    for resource, entry in list(clock.items()):
        if isinstance(entry, dict) and 'expires_after_turn' in entry:
            if actor.turns_started < int(entry['expires_after_turn']):
                continue
            del entry['expires_after_turn']
            held = int(actor.resources.get(resource, 0) or 0)
            if held > 0:
                engine._spend_resource(actor, resource, held, 'passive:resource_clock.expired')
            continue
        if not isinstance(entry, dict) or "ends_left" not in entry:
            continue
        entry["ends_left"] = int(entry["ends_left"]) - 1
        if entry["ends_left"] <= 0:
            del entry["ends_left"]
            held = int(actor.resources.get(resource, 0) or 0)
            if "temporary" in entry:
                base, amount = entry.pop("temporary")
                held = min(amount, max(0, held - base))
            if held > 0:
                engine._spend_resource(actor, resource, held, "passive:resource_clock.expired")


def after_damage(engine: Any, event: Any) -> None:
    """Publish damage once the whole hit has landed."""
    from .hit_settlement import after_damage as defer_notification
    from .typed_reactions import on_event

    if defer_notification(engine, lambda: after_damage(engine, event)):
        return
    payload, source = event.payload or {}, engine.state.actors.get(event.actor_id or "")
    amount = int(payload.get("hp_damage") or 0) + int(payload.get("temporary_hp_absorbed") or 0)
    if amount <= 0 or source is None:
        return
    for target_id in event.target_ids or ():
        if target_id in engine.state.actors:
            on_event(engine, {"kind": "damaged", "actor": source, "subject": engine.state.actors[target_id], "amount": amount,
                              "damage_type": payload.get("damage_type"), "source_id": event.source_definition_id})


def save_advantage(engine: Any, actor: Any, ability: str, against: set[str]) -> bool:
    """Always-on Advantage on a save against these conditions (Tempered Flesh, Meridian Reinforcement: "defense" rows of kind
    "save_advantage"; an empty ``abilities`` list is any save; "forced_movement+mind" is a save against both)."""
    from . import typed_reactions

    wanted = {value.lower() for value in against}
    from .event_filters import _in_state

    return any(row.get("kind") == "save_advantage" and (not row.get("abilities") or str(ability or "").upper()[:3] in row["abilities"])
               and any(set(words.split("+")) <= wanted for words in row.get("against") or [])
               and (not row.get("requires_self") or _in_state(engine, actor, actor, row["requires_self"]))
               for row in typed_reactions._rows(engine, actor.entity_id, "defense"))


def save_bonus(engine: Any, actor: Any, ability: str, against: set[str]) -> tuple[int, str | None]:
    """(bonus, feature id) for a save against body pressure, once a round."""
    for row in _rows(engine, actor, "save_bonus"):
        if str(ability or "").upper()[:3] not in [str(value).upper()[:3] for value in row.get("abilities") or []]:
            continue
        if not {str(value).lower() for value in row.get("against") or []} & {value.lower() for value in against}:
            continue
        clock = _clock(engine, actor)
        key = f"save_bonus:{row['feature_id']}"
        if clock.get(key) == engine.state.round_number:
            continue
        clock[key] = engine.state.round_number
        return int(row.get("bonus") or 0), str(row["feature_id"])
    return 0, None
