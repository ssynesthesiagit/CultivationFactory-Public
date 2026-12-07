"""Senses for a while (combat/senses.py does the seeing).

Engine part only (STRIPALL 2026-12-07): timed sense grants -- an ability whose combat/rules/senses.json grant is
"active" holds each sense as a Sense condition for its duration (or while its Concentration lasts); effect
``gain_sense`` grants a typed sense for the ability's duration; expiry at the start of the holder's turn; and the status
description of the stored senses. The old add-on (with the Way of Darkness Meld actions and ``meld_set``) is kept
read-only in reference/addons/combat/ext/docket_senses.py.
"""

from __future__ import annotations

from typing import Any

from . import effect, hook
from .. import concentration


def _grant(ctx: Any, sense: str, feet: int, *, duration: dict[str, Any], against: list[str] | None = None,
           requires_condition: str | None = None, requires_condition_data: dict[str, Any] | None = None) -> None:
    from .. import senses
    from .effect_durations import until_round

    if feet <= 0:
        return
    engine, actor = ctx.engine, ctx.actor
    for iid, condition in list(actor.conditions.items()):  # using it again renews it
        if condition.condition_id == senses.SENSE and (condition.data or {}).get("source") == ctx.source and (condition.data or {}).get("sense") == sense:
            actor.conditions.pop(iid)
            engine._append_event("CONDITION_REMOVED", ctx.source, actor_id=actor.entity_id, target_ids=(actor.entity_id,),
                                 payload={"condition_id": condition.condition_id, "instance_id": iid})
    concentration = bool(duration.get("concentration"))
    until = None if concentration else until_round(engine, duration)
    label = f"{sense.replace('_', ' ').title()} {feet} ft"
    engine._apply_condition(actor, senses.SENSE, ctx.source, actor.entity_id, expires_on="UNTIL_REMOVED",
                            data={"sense": sense, "range_ft": feet, "source": ctx.source, "label": label, "concentration": concentration,
                                  **({"until_round": until} if until is not None else {}),
                                  **({"against_conditions": list(against)} if against else {}),
                                  **({"requires_condition": requires_condition} if requires_condition else {}),
                                  **({"requires_condition_data": dict(requires_condition_data)} if requires_condition_data else {})})


@hook("technique_used")
def sense_while_active(ctx: Any) -> None:
    """An ability whose text gives a sense for its duration (combat/rules/senses.json grants with when "active")."""
    from .. import senses

    typed = ctx.typed or {}
    record = str(typed.get("option_of") or typed.get("source") or "")
    grant = (senses.rules().get("grants") or {}).get(record)
    if not grant or grant.get("when") != "active" or not ctx.actor.active:
        return
    duration = dict(grant.get("duration") or typed.get("duration") or {})
    cl = int((ctx.numbers or {}).get("cl") or 1)
    for row in grant.get("senses") or []:
        _grant(ctx, str(row["sense"]), senses._range(row, cl), duration=duration, against=row.get("against_conditions"))


@effect("gain_sense")
def gain_sense(ctx: Any, eff: dict[str, Any]) -> None:
    """A typed sense for the ability's duration; requires_condition binds it to live owner state."""
    from .. import senses

    if eff.get("expend") == "martial_focus":
        if ctx.actor.resources.get(senses.MARTIAL_FOCUS, 0) < 1:
            ctx.rider("No Martial Focus to expend.")
            return
        ctx.engine._spend_resource(ctx.actor, senses.MARTIAL_FOCUS, 1, ctx.source)
    feet = senses._range(eff, int((ctx.numbers or {}).get("cl") or 1))
    _grant(ctx, str(eff.get("sense") or ""), feet, duration=dict((ctx.typed or {}).get("duration") or {}),
           requires_condition=str(eff["requires_condition"]) if eff.get("requires_condition") else None,
           requires_condition_data=eff.get("requires_condition_data"))


@hook("nominal_slot_boundary")
def nominal_senses_end(engine: Any, actor: Any, checkpoint: str) -> None:
    if checkpoint == "START_OF_TURN":
        senses_end(engine, actor)


@hook("turn_start")
def senses_end(engine: Any, actor: Any) -> None:
    """A sense held for a while ends when its time is up (checked at the start of its holder's turn) or with the
    Concentration that held it."""
    from .. import senses

    for iid, condition in list(actor.conditions.items()):
        if condition.condition_id != senses.SENSE:
            continue
        data = condition.data or {}
        over = data.get("until_round") is not None and engine.state.round_number >= int(data["until_round"])
        dropped = data.get("concentration") and not concentration.concentrating_on(actor, data.get("source"))  # current or held
        if over or dropped:
            actor.conditions.pop(iid)
            engine._append_event("CONDITION_REMOVED", str(data.get("source") or "senses"), actor_id=actor.entity_id, target_ids=(actor.entity_id,),
                                 payload={"condition_id": condition.condition_id, "instance_id": iid, "reason": "ended"})


@hook("status_description")
def sense_status_description(engine: Any, holder: Any, row: dict[str, Any], data: dict[str, Any]) -> dict[str, str] | None:
    """Describe only this plug-in's stored senses/Melds; printed talent text is supplied by the shared builder."""
    from .. import senses

    if row.get("condition_id") == senses.MELD and data.get("end_clock") and data.get("talent") in (
            "TAL_DARK_DARKVISION", "TAL_DARK_CLEARSIGHT", "TAL_DARK_FEED_ON_DARKNESS"):
        return {"handling": "The table applies this Meld to its recipient for its duration, while its creator concentrates unless made Persistent."}
    if row.get("condition_id") == senses.MELD and data.get("talent") in (senses.rules().get("melds") or {}).get("talents", []):
        return {"handling": "The table applies this Meld's implemented sight, immunity, Hide or attack effects; other printed permissions are GM rulings."}
    if row.get("condition_id") == senses.SENSE and data.get("sense") and data.get("range_ft"):
        return {"text": f"{str(data['sense']).replace('_', ' ').title()} out to {data['range_ft']} feet.",
                "handling": "The table uses this sense when checking visibility and targeting."}
    return None
