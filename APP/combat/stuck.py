"""Things stuck in a creature: the weapon, arrow or claw that hit it stays in its body until it is pulled out.

Each is one condition that names the body ("stuck_in") and what it costs to pull it out ("pull"): a weapon's is the Disarmed condition of its
owner, a claw's the Grappled condition of the creature it belongs to, an arrow's lies on the body itself. They take 5 ft each off its Speed.

{"type": "stick", "room": 2, "refinement": 1, "bodies": true}   in answer to a hit: what hit it stays in, unless that many are in already or its
                                       refinement is higher; "bodies": claws and fists too, and the creature is Grappled
{"type": "pull_stuck", "effects": [...], "lands": true, "pays_once": true}   the creature takes the damage of one of them and has it in hand.
                                       "effects" are done with it at once (damage dice marked "pulled" are its dice), "lands": and it lies at
                                       the target afterwards; "pays_once": it can't hurt the creature again
{"type": "pull_free"}                  on a button for others (combat/blessings.py): the creature pulls its own out of whoever gave the button,
                                       in place of one attack of its Action, and makes the others
"""
from __future__ import annotations

from typing import Any

from .read_queries import shared_query

BODY, ARROW, PAID = "condition:typed.grappled", "condition:typed.stuck_arrow", "condition:typed.paid_wound"


def _all(engine: Any) -> dict[str, list[tuple[Any, Any]]]:
    found: dict[str, list[tuple[Any, Any]]] = {}
    for bearer in engine.state.actors.values():
        for held in bearer.conditions.values():
            if body := held.data.get("stuck_in"):
                found.setdefault(body, []).append((bearer, held))
    return found


def things(engine: Any, body: Any) -> list[tuple[Any, Any]]:
    """(whose condition, the condition) of everything that is stuck in this creature."""
    return shared_query(engine, ("stuck_things",), lambda: _all(engine)).get(body.entity_id, [])


def _struck_with(engine: Any, source: str, striker: Any) -> tuple[str | None, dict[str, Any]]:
    """The weapon an attack was made with (its owner's action), or the striker for its own body, and that attack's typed data."""
    from .weapon_delivery import weapon_identity

    action = engine.action_catalog.get(source)
    base = action and engine.action_catalog.get(weapon_identity(engine, source, action.parameters.get("typed") or {}, action.parameters))
    if base is None:
        return None, {}
    typed = base.parameters.get("typed") or {}
    if ".natural." in base.source_definition_id:
        return striker.entity_id, typed
    return (base.parameters.get("requires_held_weapon") or base.source_definition_id) if ".weapon." in base.source_definition_id else None, typed


def paid(engine: Any, body: Any, source: str, striker: Any) -> bool:
    """Whether this body has paid for the thing already: it can't hurt it again."""
    had = {held.data["thing"] for held in body.conditions.values() if held.condition_id == PAID}
    return bool(had) and _struck_with(engine, source, striker)[0] in had


def stick(ctx: Any, row: dict[str, Any]) -> None:
    from .event_filters import weapon_words
    from .typed_executor import _reapply_weapon_state, _reweigh

    engine, body, striker = ctx.engine, ctx.actor, ctx.engine._event_told["actor"]
    thing, typed = _struck_with(engine, engine._event_told["source_id"], striker)
    weapon = typed.get("weapon") or {}
    if thing is None or len(things(engine, body)) >= row["room"] or weapon.get("refinement", 0) > row["refinement"]:
        return
    own_body = thing == striker.entity_id
    if own_body and not row.get("bodies"):
        return
    dice = weapon["damage"]
    data = {"stuck_in": body.entity_id, "thing": thing, "pull": {"count": dice["count"], "sides": dice["sides"], "kind": str(weapon["damage_type"]).lower()}}
    if own_body:
        engine._apply_condition(striker, BODY, ctx.source, body.entity_id, expires_on="UNTIL_REMOVED",
                                data={**data, "what": f"{striker.display_name}'s fist", "escape_dc": ctx.numbers["save_dc"], "reach_ft": 5})
    elif "ammunition" in weapon_words(typed):
        engine._apply_condition(body, ARROW, ctx.source, body.entity_id, expires_on="UNTIL_REMOVED",
                                data={**data, "what": "an arrow", "label": "An arrow is stuck in it"})
    else:
        name = engine.action_catalog[thing].display_name.removesuffix(" attack")
        owner = engine.state.actors[engine.action_catalog[thing].owner_id]
        data.update(disables_action=thing, held_by=body.entity_id, what=name, label=f"{name} is stuck in {body.display_name}")
        lost = next((iid for iid, held in owner.conditions.items() if held.data.get("disables_action") == thing), None)
        if lost:  # thrown, or in the hands of somebody else
            _reapply_weapon_state(ctx, owner, lost, {**{k: v for k, v in owner.conditions[lost].data.items() if k != "dropped_at"}, **data})
        else:
            engine._apply_condition(owner, "condition:typed.disarmed", ctx.source, body.entity_id, expires_on="UNTIL_REMOVED", data=data)
        _reweigh(ctx)


def _with(value: Any, pull: dict[str, Any]) -> Any:
    """The effects with the dice of what was pulled out in the place of those marked "pulled"."""
    if isinstance(value, list):
        return [_with(one, pull) for one in value]
    if not isinstance(value, dict):
        return value
    if (value.get("dice") or {}).get("pulled"):
        return {**value, "dice": {"count": pull["count"], "sides": pull["sides"]}, "damage_types": [pull["kind"]]}
    return {key: _with(one, pull) for key, one in value.items()}


def wound(ctx: Any, body: Any, held: Any) -> None:
    """What it costs the body to have this one pulled out."""
    from dataclasses import replace

    from .typed_executor import run_effects

    if any(c.condition_id == PAID and c.data["thing"] == held.data["thing"] for c in body.conditions.values()):
        return
    pull = held.data["pull"]
    run_effects(replace(ctx, target=body, targets=[body]), [{"type": "damage", "applies_to": "target", "unreducible": True, "damage_types": [pull["kind"]],
                                                            "dice": {"count": pull["count"], "sides": pull["sides"]}}])


def _best(one: tuple[Any, Any]) -> tuple[bool, bool, int]:
    """What the computer pulls out first: the heaviest weapon; it lets nobody go as long as there is something else."""
    dice = one[1].data["pull"]
    return "disables_action" not in one[1].data, one[1].condition_id == BODY, -dice["count"] * (dice["sides"] + 1)


def free(ctx: Any, row: dict[str, Any]) -> None:
    from .action_variants import attacks_of
    from .effect_kinds import granted_weapon_attack
    from .typed_executor import block_recover_weapon

    engine, body = ctx.engine, ctx.engine.state.actors[ctx.typed["giver"]]
    held = next(held for bearer, held in things(engine, body) if bearer is ctx.actor)
    wound(ctx, body, held)
    if held.condition_id == BODY:
        engine._remove_condition_instance(ctx.actor, held.instance_id, ctx.source)
    else:
        block_recover_weapon(ctx, {"weapon": held.data["thing"]})
    for _ in range(attacks_of(engine, ctx.actor) - 1):
        granted_weapon_attack(ctx, {})


def outlook(engine: Any, actor: Any, giver: str | None) -> dict[str, Any]:
    """What pulling would mean now, for the computer: the damage it does and to whom, the blow with what is in hand then, and whether no more
    would stick."""
    body = engine.state.actors[giver or actor.entity_id]
    inside = sorted((one for one in things(engine, body) if body is actor or one[0] is actor), key=_best)
    if not inside or body is actor and inside[0][1].condition_id == BODY:
        return {}
    held, rooms = inside[0][1], [line["room"] for row in engine.typed_passive_rows[body.entity_id] for line in row.get("effects") or () if line["type"] == "stick"]
    dice, mine = held.data["pull"], [(key, engine.action_catalog[key].parameters) for key in actor.action_ids]
    spent = any(c.condition_id == PAID and c.data["thing"] == held.data["thing"] for c in body.conditions.values())
    return {"pulls": {"hurts": 0 if spent else dice["count"] * (dice["sides"] + 1) // 2, "body": body.entity_id, "full": body is actor and len(inside) >= max(rooms, default=0),
                      "arms": max((int(row["expected_damage"]) for key, row in mine if held.data["thing"] in (key, row.get("requires_held_weapon"))), default=0)}}


def pull(ctx: Any, row: dict[str, Any]) -> None:
    from .save_context import pick
    from .typed_executor import _reapply_weapon_state, _reweigh, run_effects

    engine, body = ctx.engine, ctx.actor
    inside = {held.instance_id: (bearer, held) for bearer, held in sorted(things(engine, body), key=_best) if not row.get("effects") or held.condition_id != BODY}
    chosen = pick(engine, body, "pull_stuck", ctx.action.display_name, list(inside), labels={key: held.data["what"] for key, (_, held) in inside.items()},
                  subject=body, optional=False, choose="What do you pull out of yourself?") if len(inside) > 1 else list(inside)
    if not chosen:
        return
    bearer, held = inside[chosen[0]]
    if held.condition_id == BODY:  # it lets the creature go, which costs nothing
        engine._remove_condition_instance(bearer, held.instance_id, ctx.source)
    else:
        wound(ctx, body, held)
        if "disables_action" in held.data:
            data = {key: value for key, value in held.data.items() if key not in ("stuck_in", "thing", "pull", "label")}
            if row.get("lands"):
                del data["held_by"]
                data["dropped_at"] = ctx.target.position.model_dump(mode="json")
            _reapply_weapon_state(ctx, bearer, held.instance_id, data)
        else:
            engine._remove_condition_instance(bearer, held.instance_id, ctx.source)
        _reweigh(ctx)
    if row.get("pays_once") and not any(c.condition_id == PAID and c.data["thing"] == held.data["thing"] for c in body.conditions.values()):
        engine._apply_condition(body, PAID, ctx.source, body.entity_id, expires_on="UNTIL_REMOVED",
                                data={"thing": held.data["thing"], "label": f"{held.data['what'].capitalize()} can't hurt it again"})
    if row.get("effects") and body.active:
        run_effects(ctx, _with(row["effects"], held.data["pull"]))
