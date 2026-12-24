"""An ability used outside its owner's ordinary buttons: a technique it saw and may repeat, a talent it holds for one use, or one of
its own set aside beforehand.

``take_ability`` (an effect): the technique being answered can be used once by whoever answered it, with the numbers of the
ability that took it and at no further cost, while the row lasts. Not a Secret Inheritance, a Domain, or a Reaction.

``imprint`` (a field of a record: the effects each use adds): when the fight starts the owner picks one finished talent it does
not know, of an Aspect it knows, and may use it once.

``prepare_technique`` (an effect; ``name``, ``who`` "ally": it may give it to one of its side): the user picks one of its own
techniques, and its bearer may use it once with the user's numbers and without its Cultivation Points.

A trap that ``holds`` a technique (combat/traps.py): it is paid for as the trap is laid, and ``release_technique`` lets it go
from there at whoever set the trap off. If it needs Concentration the trap keeps it up: one at a time, damage to the trap calls
for a Cultivation Check, and the technique ends with the trap.

Which techniques: ``max_cp``, ``economies``, and ``longest`` "minute" (none that lasts longer, and only one with a target or an area).
"""
from __future__ import annotations

import copy
from typing import Any

PREFIX = "system:borrowed."
HELD = "condition:typed.borrowed_ability"
QI = "resource:core.qi"
_OWN_LIMITS = ("requires_condition", "needs", "needs_target", "blocked_by_turn_flag", "target_requires_state")


def _repeatable(action: Any) -> bool:
    from .observer_information import is_secret_inheritance

    parameters = action.parameters or {}
    typed = parameters.get("typed") or {}
    zones = [row.get("shape_spec") or {} for row in typed.get("effects") or [] if row.get("type") == "zone"]
    return bool(typed.get("effects") and typed.get("aspect")) and not parameters.get("basic") and action.economy != "REACTION" \
        and not is_secret_inheritance(action) and not any("domain" in str(spec.get("name") or "").lower() for spec in zones)


def take_ability(ctx: Any, eff: dict[str, Any]) -> None:
    from .typed_executor import run_effects

    action = ctx.engine._typed_pending_technique["context"].action
    if _repeatable(action):
        run_effects(ctx, [{"type": "condition", "condition": "borrowed_ability", "applies_to": "self", "duration": eff["duration"], "condition_data": {
            "label": f"{action.display_name}: you may use it once", "ability": f"{PREFIX}{ctx.actor.entity_id}.{action.source_definition_id}"}}])


def techniques(engine: Any, actor: Any, row: dict[str, Any]) -> list[Any]:
    """The Qi techniques of its own that this row lets the actor set aside."""
    from .observer_information import is_secret_inheritance

    out = []
    for key in actor.action_ids:
        action = engine.action_catalog[key]
        typed, costs = (action.parameters or {}).get("typed") or {}, dict(action.costs)
        lasts, aim = typed.get("duration") or {}, action.target_kind
        if typed.get("weapon") or not typed.get("effects") or not typed.get("aspect") or not (typed.get("qi_powered") or costs.get(QI)) or costs.get(QI, 0) > row["max_cp"] \
                or action.economy.value not in row["economies"] or action.variant and action.variant.base_key != key \
                or action.parameters.get("inert") or is_secret_inheritance(action) or any("trap" in effect or effect.get("type") == "summon" for effect in typed["effects"]):
            continue
        if row.get("longest") and (lasts.get("kind") not in ("instant", "rounds", "minutes", "turn") and not str(lasts.get("kind")).startswith("until_")
                                   or lasts.get("kind") == "minutes" and lasts["amount"] > 1 or aim == "SELF" and not typed.get("area")):
            continue
        out.append(action)
    return out


def _pick(ctx: Any, options: list[Any], name: str) -> Any:
    from .save_context import pick

    if not options:
        return None
    by_id = {action.source_definition_id: action for action in options}
    ranked = sorted(by_id, key=lambda key: -sum(amount for _pool, amount in by_id[key].costs))
    chosen = pick(ctx.engine, ctx.actor, "choice:set_aside", name, ranked, subject=ctx.actor, preferred=ranked[:1], optional=True,
                  labels={key: action.display_name for key, action in by_id.items()}, trigger=f"{name}: which technique?")
    return by_id[chosen[0]] if chosen else None


def set_aside(ctx: Any, row: dict[str, Any], name: str) -> str | None:
    """The technique a trap is to hold, paid for now."""
    engine, actor = ctx.engine, ctx.actor
    action = _pick(ctx, [one for one in techniques(engine, actor, row) if engine._can_pay(actor, one.costs, source_id=one.source_definition_id)], name)
    if action is None:
        return None
    engine._spend_costs(actor, action.costs, action.source_definition_id)
    return action.source_definition_id


def prepare(ctx: Any, row: dict[str, Any]) -> None:
    from .prefight import pick_creature
    from .typed_executor import run_effects

    engine, holder = ctx.engine, ctx.actor
    action = _pick(ctx, techniques(engine, holder, row), row["name"])
    if action is None:
        return
    if row.get("who") == "ally":
        holder = pick_creature(engine, ctx.intent, holder, [one for one in engine.state.actors.values() if one.active and one.team_id == holder.team_id],
                               checkpoint=f"prepared:{row['name']}", choice_id="choice:prepared_holder", prompt=f"{row['name']}: who carries it?",
                               name=row["name"], feature_id=ctx.source, preferred=holder)
    run_effects(ctx.__class__(engine, ctx.actor, ctx.action, ctx.intent, ctx.typed, [holder], holder), [{
        "type": "condition", "condition": _bearing(row), "applies_to": "target", "duration": "until_removed", "condition_data": {
            "label": f"{row['name']}: {action.display_name}", "ability": _prepared(row, holder.entity_id, action)}}])


def _bearing(row: dict[str, Any]) -> str:
    return "borrowed_ability." + row["name"].lower().replace(" ", "_")


def _prepared(row: dict[str, Any], holder_id: str, action: Any) -> str:
    return f"system:{_bearing(row)}.{holder_id}.{action.source_definition_id}"


def go_off(ctx: Any, action: Any, place: Any, targets: list[Any], spot: Any) -> None:
    """A technique goes off from ``place`` at these targets, or on ``spot``, as its owner's own."""
    from . import action_geometry
    from .gate2_runtime_models import ActionIntent, LegalCandidate
    from .typed_executor import resolve_typed

    engine, owner = ctx.engine, ctx.actor
    aim = {"target_ids": () if action.target_kind in ("SELF", "CELL") else tuple(one.entity_id for one in targets),
           "destination": spot if action.target_kind == "CELL" else None}
    intent = (ctx.intent or ActionIntent(intent_id=f"go_off:{engine.state.event_sequence + 1}", decision_id="go_off", candidate_id="go_off",
                                         state_version=engine.state.state_version, actor_id=owner.entity_id)).model_copy(update=aim)
    origin = {"id": "go_off", "label": "where it goes off", "position": {"x": place.x, "y": place.y, "z": place.z}, "fixed": 1}
    with action_geometry.activate(engine, owner, action.source_definition_id, origin, action=action):
        resolve_typed(engine, owner, targets[0] if aim["target_ids"] else owner, action, LegalCandidate.model_construct(**aim), intent)


def release(ctx: Any, row: dict[str, Any]) -> None:
    """The technique this trap holds goes off there, at the creature that set it off."""
    from . import zones
    from .effect_kinds import republish

    engine, owner, zone, target = ctx.engine, ctx.actor, ctx.damage_cache["_delayed_zone"], ctx.target
    action = engine.action_catalog[zone.trigger_profile["trap"]["technique"]]
    typed, source = action.parameters["typed"], action.source_definition_id
    keeps = bool((typed.get("duration") or {}).get("concentration"))
    if keeps:
        action = action.model_copy(update={"parameters": {**action.parameters, "typed": {**typed, "duration": {**typed["duration"], "concentration": False}}}})
        for other in zones.typed_zones(engine):
            if other.owner_id == owner.entity_id and other.trigger_profile.get("maintains"):
                zones.remove(engine, other, "REPLACED")
    began = engine.state.event_sequence + 1
    go_off(ctx, action, zone.center, [target], target.position)
    if keeps:
        zone.trigger_profile = {**zone.trigger_profile, "triggers": [], "maintains": {"source": source, "began": began}}
        zone.created_round, zone.duration_rounds = engine.state.round_number, 10
        republish(engine, zone, ctx.source)
        for made in zones.typed_zones(engine):
            if made.source_definition_id == source and int(made.zone_id.rsplit(":", 1)[-1]) >= began:
                made.trigger_profile = {**made.trigger_profile, "with_area": zone.zone_id}
                republish(engine, made, source)


def keeps_up(engine: Any, zone: Any, damage: int) -> None:
    """The trap was damaged while it keeps a technique up: a Concentration save with its maker's Cultivation Check."""
    from . import prefight, zones
    from .on_hit_data import roll_aspect

    owner = engine.state.actors[zone.owner_id]
    ctx = prefight.context(engine, owner, engine.action_catalog[zone.trigger_profile["maintains"]["source"]], [owner], zone.trigger_profile["numbers"])
    dc = max(10, damage // 2)
    if roll_aspect(ctx, "Cultivation Check", dc).total < dc:
        zones.remove(engine, zone, "FAILED_DAMAGE_CHECK")


def let_go(engine: Any, zone: Any, reason: str) -> None:
    """The trap that kept a technique up is gone, and the technique with it."""
    from . import concentration

    owner, kept = engine.state.actors[zone.owner_id], zone.trigger_profile["maintains"]
    concentration.end_conditions(engine, owner, kept["source"], kept["began"], reason)
    concentration.end_modifiers(engine, owner, kept["source"], reason, kept["began"])


def install(engine: Any) -> None:
    """For each creature that can take an ability, its own copy of every technique the others have (:func:`offered`)."""
    from .factory_compiler import _every_row

    actions = list(engine.action_catalog.values())
    takers = {action.owner_id: action.parameters["typed"]["numbers"] for action in actions
              if any(row.get("type") == "take_ability" for row in _every_row(((action.parameters or {}).get("typed") or {}).get("effects")))}
    for owner, rows in getattr(engine, "typed_reaction_rows", {}).items():
        takers.update({owner: row["numbers"] for row in rows if any(e.get("type") == "take_ability" for e in _every_row(row.get("effects")))})
        for row in [*rows, *engine.typed_passive_rows.get(owner, ())]:
            for effect in _every_row(row.get("effects")):
                if effect.get("type") == "prepare_technique":
                    _install_prepared(engine, engine.state.actors[owner], effect)
    for owner, numbers in takers.items():
        for action in actions:
            if action.owner_id in (owner, "*") or not _repeatable(action):
                continue
            key = f"{PREFIX}{owner}.{action.source_definition_id}"
            typed = {**action.parameters["typed"], "numbers": numbers, "use_limit": None}
            typed["effects"] = [{"type": "remove_condition", "applies_to": "self", "condition": "borrowed_ability"}, *typed["effects"]]
            engine.action_catalog[key] = action.model_copy(update={
                "source_definition_id": key, "owner_id": owner, "costs": (), "display_name": f"{action.display_name} (reproduced)",
                "parameters": {**{name: value for name, value in action.parameters.items() if name not in _OWN_LIMITS}, "typed": typed}})


def _install_prepared(engine: Any, owner: Any, row: dict[str, Any]) -> None:
    """Each technique this row may set aside, for each creature that may carry it: at no Cultivation Points, and gone once used."""
    holders = [owner] if row.get("who") != "ally" else [one for one in engine.state.actors.values() if one.team_id == owner.team_id]
    for action in techniques(engine, owner, row):
        for holder in holders:
            key = _prepared(row, holder.entity_id, action)
            typed = {**action.parameters["typed"], "effects": [{"type": "remove_condition", "applies_to": "self", "condition": _bearing(row)},
                                                               *action.parameters["typed"]["effects"]]}
            engine.action_catalog[key] = action.model_copy(update={
                "source_definition_id": key, "owner_id": holder.entity_id, "display_name": f"{action.display_name} ({row['name']})", "variant": None,
                "costs": tuple(cost for cost in action.costs if cost[0] != QI), "parameters": {**action.parameters, "typed": typed}})


def offered(engine: Any, actor: Any) -> list[str]:
    return [held.data["ability"] for held in actor.conditions.values() if held.condition_id.startswith(HELD)]


def with_imprints(ids: list[str], mechanics: dict[str, Any]) -> tuple[list[str], dict[str, Any]]:
    """The owned records with each ``imprint`` filled in: a button for every talent it may hold, there while that one is picked."""
    from .factory_compiler import _every_row

    keys = [key for key in ids if (mechanics.get(key) or {}).get("imprint")]
    if not keys:
        return ids, mechanics
    known = {(mechanics.get(key) or {}).get("aspect_id") for key in ids} - {None}
    added, mechanics = [], dict(mechanics)
    for key in keys:
        menu: dict[str, list[dict[str, Any]]] = {}
        for talent, record in list(mechanics.items()):
            if talent in ids or "::" in talent or record.get("kind") != "talent" or record.get("aspect_id") not in known or record["coverage"] != "FULL" \
                    or (record.get("activation") or {}).get("economy") not in ("action", "bonus_action") or record.get("split_into") \
                    or record["activation"].get("requires_state") or any(record.get(part) for part in ("upgrades", "modifier", "answers", "while_active", "state")) \
                    or "secret" in f"{record['name']} {record.get('tags')}".lower() \
                    or not (record.get("effects") or record.get("options")) or any(row.get("type") == "on_event" for row in _every_row(record)):
                continue
            state = f"imprint_{len(added)}"
            spent = [{"type": "remove_condition", "applies_to": "self", "condition": "state." + state}, *mechanics[key]["imprint"]]
            copied = {**copy.deepcopy(record), "name": f"{record['name']} (imprinted)", "use_limit": None, "granted_with": None}
            copied["activation"]["requires_state"] = state
            if copied.get("options"):
                copied["options"] = [{**option, "effects": [*spent, *(option.get("effects") or [])]} for option in copied["options"]]
            copied["effects"] = [*spent, *(copied.get("effects") or [])]
            added.append(f"{key}::{talent}")
            mechanics[added[-1]] = copied
            menu.setdefault(record["aspect_id"].rpartition(".")[2].replace("_", " ").title(), []).append(
                {"label": record["name"], "effects": [{"type": "state", "name": state, "applies_to": "self", "duration": "until_removed",
                                                        "label": f"Imprinted: {record['name']}"}]})
        pick = {"type": "choose_effects", "applies_to": "self", "count": 1}
        mechanics[key] = {**mechanics[key], "effects": [*(mechanics[key].get("effects") or []), {
            "type": "on_event", "event": "initiative", "by": "self", "effects": [
                {**pick, "name": "Imprint: which Aspect", "options": [
                    {"label": aspect, "effects": [{**pick, "name": "Imprint: which talent", "options": options}]} for aspect, options in sorted(menu.items())]}]}]}
    return [*ids, *added], mechanics
