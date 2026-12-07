"""Apply a reviewed linger_area option to one of the owner's concentrated areas."""

from __future__ import annotations

from typing import Any

from . import effect, hook, present_if

KEY = "lingering_area"


def _technique(engine: Any, source_id: str) -> str:
    action = engine.action_catalog.get(str(source_id))
    typed = ((getattr(action, "parameters", None) or {}).get("typed") or {}) if action is not None else {}
    return str(typed.get("option_of") or typed.get("source") or "")


def held_areas(engine: Any, actor: Any, record: str) -> list[Any]:
    """This actor's areas from ``record`` that its Concentration still holds."""
    return [zone for _key, zone in sorted(engine.state.zones.items()) if zone.active and zone.owner_id == actor.entity_id
            and zone.concentration_link and _technique(engine, zone.source_definition_id) == record]


@hook("compile_actions")
def actions(info: dict[str, Any]) -> list[Any] | None:
    from ..factory_compiler import RESOURCE_IDS
    from ..gate2_runtime_models import ActionDefinition, EconomyKind

    made = []
    # The area itself (zone_spec) is written after this hook runs (factory_compiler._zone_abilities): the ability's own action is enough.
    have = {str(((row.parameters or {}).get("typed") or {}).get("source") or "") for row in info.get("actions") or []}
    pool = RESOURCE_IDS.get(str(info.get("primary") or "qi"), "resource:core.qi")
    for record in sorted(have.intersection(info.get("owned_ids") or [])):
        mechanic = info["mechanics"].get(record) or {}
        option = next((entry for entry in mechanic.get("options") or []
                       if any(row.get("type") == "linger_area" for row in entry.get("effects") or [])), None)
        if option is None:
            continue
        name, area = option["label"], mechanic["name"]
        cost = option["cost"][0][0]["amount"]
        typed = {"effects": option["effects"], "numbers": dict(info["numbers"]),
                 "duration": {"kind": "instant"}, "riders": [], "coverage": "FULL", "source": f"{KEY}:{record}"}
        made.append(ActionDefinition(
            source_definition_id=f"action:typed.{info['short']}.{KEY}.{record}", display_name=f"{name} ({cost} CP)",
            owner_id=info["actor_id"], economy=EconomyKind.NONE, resolution_kind="TYPED", target_kind="SELF",
            costs=((pool, cost),),
            parameters={"typed": typed, "expected_damage": 0, "player_only": True, KEY: record, "area_name": area, "augment_name": name,
                        "description": (f"On your turn, without using an action, spend {cost} cultivation points: your "
                                        f"{area} stays for the rest of its duration without your Concentration.")}))
    return made or None


@hook("candidate_allowed", present=present_if(parameters={KEY}))
def offered(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    record = ((getattr(action, "parameters", None) or {}).get(KEY)) if action is not None else None
    if not record:
        return None
    return None if engine.state.current_actor_id == actor.entity_id and held_areas(engine, actor, record) else False


def _release(engine: Any, actor: Any, zone: Any, source: str) -> None:
    """End the Concentration that holds ``zone`` without ending the zone."""
    from .. import concentration

    current = actor.concentration
    if current is not None and current.zone_id == zone.zone_id:
        concentration.end_copy(engine, actor, current.started_sequence, "LINGERING", retain_zone=True)
        return
    for _instance_id, state in concentration.held(actor):
        if state.zone_id != zone.zone_id:
            continue
        concentration.end_copy(engine, actor, state.started_sequence, "LINGERING", retain_zone=True)
        return


@effect("linger_area")
def linger(ctx: Any, row: dict[str, Any]) -> None:
    from .needle import CHOICE, ask, checkpoint_id

    engine, actor = ctx.engine, ctx.actor
    record = str(row.get("record") or "")
    parameters = ctx.action.parameters
    name, area = parameters["augment_name"], parameters["area_name"]
    zones = held_areas(engine, actor, record)
    if not zones:
        return
    zone = zones[0]
    if len(zones) > 1:
        labels = {z.zone_id: f"{area} centred at ({z.center.x}, {z.center.y})" for z in zones}
        picked = ask(engine, ctx.intent, checkpoint_id(engine, "LINGER", actor.entity_id), actor, CHOICE + KEY, list(labels),
                     labels=labels, name=name, feature_id=record,
                     prompt=f"{name}: which of {actor.display_name}'s areas stays without Concentration?")
        zone = next((z for z in zones if z.zone_id in picked), zone)
    _release(engine, actor, zone, ctx.source)
    zone.concentration_link = False
    engine._append_event("ZONE_CREATED", zone.source_definition_id, actor_id=zone.owner_id, payload={"zone": zone.model_dump(mode="json")})
    ctx.rider(f"{name}: {actor.display_name}'s {area} at ({zone.center.x}, {zone.center.y}) now lasts for the rest "
              "of its duration without Concentration.")
