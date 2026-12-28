"""An ability used outside its owner's ordinary buttons: a technique it saw and may repeat, a talent it holds for one use, or one of
its own set aside beforehand.

``take_ability`` (an effect): the technique being answered can be used once by whoever answered it, with the numbers of the
ability that took it and at no further cost, while the row lasts. Not a Secret Inheritance, a Domain, or a Reaction. ``seen``: one the
target used this fight; the target loses it for as long, and it is used as often as its cost is paid.

``imprint`` (a field of a record: the effects each use adds): when the fight starts the owner picks one finished talent it does
not know, of an Aspect it knows, and may use it once.

``expression`` (a field of a record: ``realm`` "base", "Mortal", "Foundation", "Core Formation"): the bonded spirit knows one ability
of that realm of its Nature Aspects (the character's lasting choice, ``pick_of``), picked when the fight starts. A base ability is a
Bonus Action, a talent an Action, and a Bonus Action too in the state a record names (``quick_in``). What the character owns for
the ability that calls the spirit holds for these as well. "nature" among the ``damage_types`` means the types these Aspects deal, Force or Psychic
where they deal none but physical ones, and a menu's option with ``each_nature`` stands once for each of them.

``prepare_technique`` (an effect; ``name``, ``who`` "ally": it may give it to one of its side): the user picks one of its own
techniques, and its bearer may use it once with the user's numbers and without its Cultivation Points.

``holds`` (a field of a record, with a build choice of the same id): the character knows the chosen technique too and pays
it in Qi (:func:`held_record`).

``cast_technique`` (an effect; ``attack``: only one that attacks): the acting creature uses one of its own techniques now, out of
its turn: it aims as on its turn and pays what the technique costs, but no action. ``readied``: this one; ``paid``: already. ``at`` "target":
at the creature the row is about; ``from``: it starts from another place, in the words an area's "center" has ("target": where the creature the row is
about stands, "left": where the user's latest movement began, "departure", "impact"); ``again``: although it was used this turn; ``damage``: with at least these dice.
One that starts from areas of its user does so here too; ``another``: once from each it has not started from in this use ("Assault Mode attacks with both").
``places``: from each of the user's areas of this name instead, ``count``: so many different ones, each from another of them, and ``both``: effects on every
enemy they all catch, before each goes off. ``after_damage`` runs once per cast with those actually damaged as its area roster and
``$event:aspect`` from the cast. ``qi``: only what is paid in Qi.

A trap that ``holds`` a technique (combat/traps.py): it is paid for as the trap is laid, and ``release_technique`` lets it go
from there at whoever set the trap off. ``of``: only these abilities ("<ability>#<option>": that option of it; "consumable": the items it carries). If it needs Concentration the trap keeps it up: one at a time, damage to the trap calls
for a Cultivation Check, and the technique ends with the trap.

Which techniques: ``max_cp``, ``economies``, and ``longest`` "minute" (none that lasts longer, and only one with a target or an area).
"""
from __future__ import annotations

import copy
import json
from collections import Counter
from functools import lru_cache
from pathlib import Path
from typing import Any

from .relation_models import opposed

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

    if eff.get("seen"):
        from .action_availability import key_of, lock, used

        action = _pick(ctx, [one for _, key in used(ctx.engine, ctx.target) for one in [ctx.engine.action_catalog[key]] if _repeatable(one)], ctx.action.display_name)
        if action is None:
            return
        lock(ctx, ctx.target, key_of(action), action.source_definition_id, eff)
    else:
        action = ctx.engine._typed_pending_technique["context"].action
    if _repeatable(action):
        run_effects(ctx, [{"type": "condition", "condition": "borrowed_ability", "applies_to": "self", "duration": eff["duration"], "condition_data": {
            "label": f"{action.display_name}: you may use it" + ("" if eff.get("seen") else " once"), "ability": f"{PREFIX}{ctx.actor.entity_id}.{action.source_definition_id}"}}])


def techniques(engine: Any, actor: Any, row: dict[str, Any]) -> list[Any]:
    """The techniques of its own that this row lets the actor set aside: Qi ones of up to ``max_cp``, or (``realms``) a base
    ability or a talent of those realms, whatever it costs. ``resource_id``: only those paid for from this pool. A trap’s ``holds`` has no effect type."""
    from .event_filters import _names
    from .factory_compiler import _every_row
    from .observer_information import is_secret_inheritance
    from .typed_numbers import authority_mechanics

    if row.get("readied"):
        return [engine.action_catalog[row["readied"]]]
    out = []
    for key in actor.action_ids:
        action = engine.action_catalog[key]
        typed, costs = (action.parameters or {}).get("typed") or {}, dict(action.costs)
        lasts, aim = typed.get("duration") or {}, action.target_kind
        if row.get("attack") and not any(one.get("type") == "attack" for one in _every_row(typed.get("effects"))):
            continue
        if row.get("resource_id") and row["resource_id"] not in costs:
            continue
        if row.get("of"):  # these abilities, whatever they cost ("consumable": the items it carries)
            source = str(typed.get("source") or "")
            if (_names(typed) & set(row["of"]) or "consumable" in row["of"] and source.startswith("consumable.")) and not action.parameters.get("inert"):
                out.append(action)
            continue
        if row.get("qi") and not costs.get(QI):
            continue
        if row.get("realms"):  # "a Mortal talent or base Cultivation Attack"
            record = authority_mechanics().get(str(typed.get("source") or "")) or {}
            if not record.get("aspect_id") or _realm(record) not in row["realms"]:
                continue
        elif not (typed.get("qi_powered") or costs.get(QI) or row.get("resource_id") or row.get("type") == "cast_technique") or not row.get("any") and costs.get(QI, 0) > row["max_cp"]:
            continue
        if typed.get("weapon") and not (row.get("any") and typed.get("source") in authority_mechanics()) or action.parameters.get("basic") or not typed.get("effects") or not (typed.get("aspect") or row.get("any")) \
                or action.economy.value not in row["economies"] or action.variant and action.variant.base_key != key and not row.get("any") \
                or action.parameters.get("inert") or is_secret_inheritance(action) or any("trap" in effect or effect.get("type") == "summon" for effect in typed["effects"]):
            continue
        if row.get("longest") and (lasts.get("kind") not in ("instant", "rounds", "minutes", "turn") and not str(lasts.get("kind")).startswith("until_")
                                   or lasts.get("kind") == "minutes" and lasts["amount"] > 1 or aim == "SELF" and not typed.get("area")):
            continue
        out.append(action)
    if row.get("exchange"):
        held = next((one for one in actor.conditions.values() if one.condition_id.endswith(_bearing(row))), None)
        previous = engine.action_catalog[held.data["ability"]].parameters["typed"]["aspect"] if held else authority_mechanics()[row["exchange"]]["aspect_id"]
        return [one for one in out if one.parameters["typed"]["aspect"] != previous]
    return out


def _pick(ctx: Any, options: list[Any], name: str, *, automatic: bool = True) -> Any:
    from .save_context import pick

    if not options:
        return None
    by_id = {action.source_definition_id: action for action in options}
    ranked = sorted(by_id, key=lambda key: -sum(amount for _pool, amount in by_id[key].costs))
    chosen = pick(ctx.engine, ctx.actor, "choice:set_aside", name, ranked, subject=ctx.actor, preferred=ranked[:1], optional=True,
                  labels={key: action.display_name for key, action in by_id.items()}, prompt=f"{name}: which technique?", automatic=automatic)
    return by_id[chosen[0]] if chosen else None


def set_aside(ctx: Any, row: dict[str, Any], name: str) -> str | None:
    """The technique a trap is to hold, paid for now."""
    engine, actor = ctx.engine, ctx.actor
    action = _pick(ctx, [one for one in techniques(engine, actor, row) if not one.parameters.get("targeting_variant_of")  # it goes off at a creature
                          and engine._can_pay(actor, one.costs, source_id=one.source_definition_id)], name)
    if action is None:
        return None
    engine._spend_costs(actor, action.costs, action.source_definition_id)
    return action.source_definition_id


def prepare(ctx: Any, row: dict[str, Any]) -> None:
    """``exchange`` ("$pick"): replace this preparation with a known technique of a different Aspect, at its usual cost."""
    from .d20_rewrite import pool_id
    from .prefight import pick_creature
    from .typed_executor import run_effects

    engine, owner = ctx.engine, ctx.actor
    pool, price = (row["resource_id"], row["price"]) if row.get("resource_id") else (pool_id(owner, "cp"), row.get("price_cp") or 0)
    # "max 1 active per half your Proficiency Bonus" (``count``): that many are made, each for another creature
    for number in range(max(1, ctx.numbers["pb"] // 2) if row.get("count") == "half_pb" else 1):
        if price and owner.resources.get(pool, 0) < price:
            return
        holder = owner
        action = _pick(ctx, techniques(engine, owner, row), row["name"] + (f" ({number + 1})" if number else ""),
                       automatic=not price)  # a computer keeps its CP for the fight
        if action is None:
            return
        if row.get("exchange"):
            run_effects(ctx, [{"type": "remove_condition", "applies_to": "self", "condition": _bearing(row)}])
            if action.parameters["typed"]["source"] == row["exchange"]:
                return
        if row.get("who") == "ally":
            free = [one for one in engine.state.actors.values() if one.active and one.team_id == owner.team_id and _bearing(row) not in _borne(one)]
            if not free:
                return
            holder = pick_creature(engine, ctx.intent, owner, free, checkpoint=f"prepared:{row['name']}:{number}", choice_id="choice:prepared_holder",
                                   prompt=f"{row['name']}: who carries it?", name=row["name"], feature_id=ctx.source, preferred=free[0])
        if price:
            engine._spend_resource(owner, pool, price, ctx.source)
        run_effects(ctx.__class__(engine, ctx.actor, ctx.action, ctx.intent, ctx.typed, [holder], holder), [{
            "type": "condition", "condition": _bearing(row), "applies_to": "target", "duration": "until_removed", "condition_data": {
                "label": f"{row['name']}: {action.display_name}", "ability": action.source_definition_id if row.get("exchange") else _prepared(row, holder.entity_id, action)}}])


def ready_casts(ctx: Any, triggers: list) -> None:
    """Choose a field's attack at placement. Each trigger still checks aim and pays for the cast."""
    for trigger in triggers:
        for row in list(trigger.get("effects") or []):
            if row.get("type") != "cast_technique" or row.get("readied") != "choose":
                continue
            choices = [a for a in techniques(ctx.engine, ctx.actor, {**row, "readied": None})
                       if a.target_kind == "HOSTILE_ENTITY" and a.source_definition_id != ctx.source]
            action = _pick(ctx, choices, row["name"])
            if action:
                row["readied"] = action.source_definition_id
            else:
                trigger["effects"].remove(row)


def cast_technique(ctx: Any, row: dict[str, Any]) -> None:
    """With ``by`` "target" that creature uses one of the giver's techniques, choosing its own aim.
    ``claimant`` names a mark this cast places for the protected creature to claim (spend_mark.heal_claimant).
    ``waive_charges``: true pays everything but the first property's charges.
    ``pair``: two floating items ("area") offer a second property (grant "title", e.g. "Quick Use") from either origin."""
    from . import action_geometry, zones
    from .save_context import pick
    from .typed_executor import run_effects

    from .typed_reactions import can_react, spend_reaction

    if row.get("reaction") and not can_react(ctx.engine, ctx.target):
        return
    if row.get("by") == "target" or row.get("reaction"):
        ctx = ctx.on_hit_context(ctx.actor, actor=ctx.target)
    engine, actor, casts = ctx.engine, ctx.actor, []
    pair = row.get("pair")
    if pair and len(areas := zones.owned(engine, actor, pair["area"])) == 2:
        origins = {area.zone_id: {**action_geometry._area_origin(area, None), "fixed": 1} for area in areas}
        chosen = pick(engine, actor, "choice:pair_origin", pair["name"], list(origins), subject=actor,
                      labels={key: origin["label"] for key, origin in origins.items()}, prompt="Use both from where?")
        if chosen:
            row = {**row, "count": 2, "origin": origins[chosen[0]], "items": [area.trigger_profile["profile"] for area in areas]}
    while len(casts) < row.get("count", 1) and (cast := _aimed(ctx, row, casts)):
        casts.append(cast)
    if pair and len(casts) == 2:
        first = pick(engine, actor, "choice:pair_order", pair["name"], ["first", "second"], subject=actor, optional=False,
                     labels={key: cast[0].display_name for key, cast in zip(("first", "second"), casts)}, prompt="Which resolves first?")
        if first == ["second"]:
            casts.reverse()
    reached = [_caught(engine, actor, *cast) for cast in casts] if row.get("both") else [[]]
    twice = [other for other in reached[0] if opposed(other, actor) and all(other in some for some in reached[1:])] if len(reached) > 1 else []
    for action, start, target, spot in casts:
        if not target.active or not row.get("paid") and not engine._can_pay(actor, action.costs, source_id=action.source_definition_id):
            continue
        if row.get("reaction") and not spend_reaction(engine, actor, {"feature_id": action.source_definition_id, "name": action.display_name}):
            continue
        if not row.get("paid"):
            with action_geometry.activate(engine, actor, action.source_definition_id, start, action=action):
                engine._spend_costs(actor, action.costs, action.source_definition_id)
        for other in twice:
            run_effects(ctx.on_hit_context(other), copy.deepcopy(row["both"]))
        before = engine.state.event_sequence
        go_off(ctx, action, start, [target], spot)
        if row.get("after_damage"):
            from dataclasses import replace
            from .gate2_engine import dealt_since
            from .typed_reactions import _of_event

            damaged = [one for one in engine.state.actors.values() if one.active and
                       dealt_since(engine, actor, one, "INTENT_ACCEPTED", actor, source=action.source_definition_id)]
            run_effects(replace(ctx, targets=damaged, target=None), _of_event(row["after_damage"], action.parameters))
        if row.get("claimant"):
            from .typed_executor import mark_condition_id

            name = mark_condition_id(row["claimant"], actor.entity_id)
            for held in target.conditions.values():
                if held.condition_id == name and held.applied_sequence > before:
                    engine._update_condition_data(target, held, {**held.data, "claimant": ctx.typed["protects"]}, ctx.source)
        if row.get("waive_charges"):
            from .typed_reactions import on_action_completed
            on_action_completed(engine, actor, action.economy.value, action.source_definition_id)
    if casts and row.get("another"):
        cast_technique(ctx, row)


def _caught(engine: Any, actor: Any, action: Any, start: dict[str, Any], target: Any, spot: Any) -> list[Any]:
    """Whom a technique that goes off from there at this creature or spot reaches."""
    from . import action_geometry
    from .typed_executor import _area_targets

    typed = action.parameters["typed"]
    if not (typed.get("area") or {}).get("size_ft"):
        return [target]
    with action_geometry.activate(engine, actor, action.source_definition_id, start, action=action):
        return _area_targets(engine, actor, spot or target.position, typed["area"], typed=typed)


def _started_from(engine: Any, actor: Any) -> set[str]:
    """The areas and creatures something of the actor's has started from since its latest action began."""
    out = set()
    for event in reversed(engine.events):
        if event.actor_id == actor.entity_id:
            if (event.payload or {}).get("effect_origin"):
                out.add(event.payload["effect_origin"]["id"])
            if event.event_type == "INTENT_ACCEPTED":
                break
    return out


def _aimed(ctx: Any, row: dict[str, Any], before: list[Any]) -> tuple[Any, dict[str, Any], Any, Any] | None:
    """The technique its user picks, where it starts, at whom and at which square; None: it uses none. ``before``: those picked already."""
    from . import action_geometry, zones
    from .factory_compiler import _every_row, at_least
    from .gate2_engine import MOVE_QUESTION
    from .gate2_runtime_models import EconomyKind
    from .needle import cell_id
    from .placement_menu import only_at
    from .save_context import pick

    engine, actor, aims, ways = ctx.engine, ctx.actor, {}, {}
    bodies = [one for one in engine.state.actors.values() if one.active]
    starts = [_start(zones.zone_center(ctx, {"center": row["from"]}, None))] if row.get("from") else None
    if row.get("from") == "target":  # keep the creature, not just its square, as the origin of its hits
        starts[0].update(id=ctx.target.entity_id, label=ctx.target.display_name)
    if row.get("items"):
        from .event_filters import _names

        starts = [row["origin"]]
        previous = _names(before[0][0].parameters["typed"]) if before else set()
        available = {name for item in row["items"] if not previous.intersection((item["item"], item["key"]))
                     for name in (item["item"], item["key"])}
    if row.get("places"):
        used = {start["id"] for _action, start, *_ in before}
        starts = [{**action_geometry._area_origin(zone, None), "fixed": 1} for zone in zones.owned(engine, actor, row["places"]) if zone.zone_id not in used]
    used = _started_from(engine, actor) if row.get("another") else ()
    for action in techniques(engine, ctx.target if row.get("by") == "target" else actor, row):
        if any(action.parameters["typed"].get("source") == other.parameters["typed"].get("source") for other, *_ in before) or row.get("places") and action.target_kind == "SELF":
            continue
        source = action.source_definition_id
        if row.get("items") and not available.intersection(_names(action.parameters["typed"])):
            continue
        if row.get("waive_charges"):
            grant = action.parameters.get("free_use")
            if before and (not grant or grant.get("title") != row["pair"]["title"]) or not before and grant:
                continue
            if not before:
                costs = tuple(cost for cost in action.costs if not cost[0].startswith("resource:item."))
                if costs == action.costs:
                    continue
                action = action.model_copy(update={"costs": costs})
        if row.get("again"):  # repeat the activation, not a command of its summoned creature or a free copy
            if action.parameters.get("summon_command") or action.parameters.get("free_use"):
                continue
            action = action.model_copy(update={"costs": tuple(cost for cost in action.costs if not cost[0].startswith("resource:uses."))})
        if row.get("damage"):
            action = action.model_copy(update={"parameters": copy.deepcopy(action.parameters)})
            at_least(action.parameters["typed"]["effects"], row["damage"])
        if row.get("resist_from"):
            from .typed_executor import active
            from .typed_reactions import _typed, _technique_types

            held = active(engine, actor, row["resist_from"])
            if held and (kinds := _technique_types(_typed(engine, held.data["rule"]["recorded"]))):
                action = action.model_copy(deep=True)
                for obj in _every_row(action.parameters["typed"]["effects"]):
                    if obj.get("type") == "bound_object":
                        obj["resist"] = [*obj.get("resist", []), *pick(engine, actor, "resist", obj["name"], kinds, subject=actor, optional=False)]
        ways[source] = action
        free = action.model_copy(update={"economy": EconomyKind.NONE, **({"costs": ()} if row.get("paid") else {}), "parameters": {
            **action.parameters, "free_primary": True, **({"blocked_by_turn_flag": None} if row.get("again") else {})}})
        calls = any(one.get("type") == "summon" for one in _every_row(action.parameters["typed"]["effects"]))  # it needs a free square
        with only_at(None if calls else [one.position for one in bodies]):
            found = [] if starts is not None else [(aim, aim.metadata.get("effect_origin")) for aim in engine._action_candidates(actor, free)]
            for start in starts or ():
                with action_geometry.activate(engine, actor, source, start, action=free):
                    found += [(aim, start) for aim in engine._action_candidates_at_origin(actor, free)]
        for aim, start in found:
            if row.get("another") and (not start or start["id"] in used):
                continue
            if calls and aim.destination:
                aims.setdefault(source, {})[cell_id(aim.destination)] = (0, start, aim.destination)
                continue
            at = [actor] if action.target_kind == "SELF" else [engine.state.actors[key] for key in aim.target_ids if key in engine.state.actors] or \
                [one for one in bodies if one.position == aim.destination]
            for one in at:
                if one is ctx.target or row.get("at") != "target" or action.target_kind == "SELF":
                    far = engine.grid.distance_ft(actor.position.model_copy(update=start["position"]), one.position) if start else -1  # its own body first, then the nearest
                    best = aims.setdefault(source, {}).get(one.entity_id)
                    if best is None or far < best[0]:
                        aims[source][one.entity_id] = (far, start, aim.destination)
    if row.get("readied") or row.get("another"):
        action = next((ways[key] for key in aims), None)
    else:
        action = _pick(ctx, [ways[key] for key in aims], row["name"])
    if action is None:
        return None
    reach = aims[action.source_definition_id]
    who = engine.state.actors
    if not reach.keys() & who.keys():
        name, foes = action.display_name, [one.position for one in bodies if opposed(one, actor)]
        ids = sorted(reach, key=lambda key: min((engine.grid.distance_ft(reach[key][2], foe) for foe in foes), default=0))
        at = pick(engine, actor, MOVE_QUESTION + "place", name, ids, subject=actor, preferred=ids[:1], optional=True,
                  labels={key: f"Put it at {reach[key][2].x},{reach[key][2].y}" for key in ids}, trigger=f"{name}: where?", prompt_context={"action_name": name})
        return (action, reach[at[0]][1] or _start(actor.position), actor, reach[at[0]][2]) if at else None
    ids = sorted(reach, key=lambda key: (who[key].team_id == actor.team_id, engine._distance_actor_to_actor(actor, who[key])))
    at = ids[0] if len(ids) == 1 else pick(
        engine, actor, "choice:technique_at", action.display_name, ids, subject=actor, preferred=ids[:1], optional=False,
        labels={key: who[key].display_name for key in ids}, prompt=f"{action.display_name}: at whom?")[0]
    _far, start, spot = reach[at]
    return action, {**start, "fixed": 1} if start else _start(actor.position), who[at], spot


def _borne(actor: Any) -> set[str]:
    return {held.condition_id.removeprefix("condition:typed.") for held in actor.conditions.values()}


def _bearing(row: dict[str, Any]) -> str:
    return "borrowed_ability." + row["name"].lower().replace(" ", "_")


def _prepared(row: dict[str, Any], holder_id: str, action: Any) -> str:
    return f"system:{_bearing(row)}.{holder_id}.{action.source_definition_id}"


def _start(place: Any) -> dict[str, Any]:
    return {"id": "go_off", "label": "where it goes off", "position": {"x": place.x, "y": place.y, "z": place.z}, "fixed": 1}


def go_off(ctx: Any, action: Any, start: dict[str, Any], targets: list[Any], spot: Any) -> None:
    """A technique goes off from there (:func:`_start`, or an area's origin) at these targets, or on ``spot``, as its owner's own."""
    from . import action_geometry
    from .gate2_runtime_models import ActionIntent, LegalCandidate
    from .typed_executor import resolve_typed

    engine, owner = ctx.engine, ctx.actor
    aim = {"target_ids": () if action.target_kind in ("SELF", "CELL") else tuple(one.entity_id for one in targets),
           "destination": spot if action.target_kind == "CELL" else None}
    intent = (ctx.intent or ActionIntent(intent_id=f"go_off:{engine.state.event_sequence + 1}", decision_id="go_off", candidate_id="go_off",
                                         state_version=engine.state.state_version, actor_id=owner.entity_id)).model_copy(update=aim)
    with action_geometry.activate(engine, owner, action.source_definition_id, start, action=action):
        if start["id"] in engine.state.zones:
            engine._append_event("PASSIVE_TRIGGERED", action.source_definition_id, actor_id=owner.entity_id, payload={
                "effect_origin": start, "log": f"{owner.display_name} uses {action.display_name} from {start['label']}."})
        resolve_typed(engine, owner, targets[0] if aim["target_ids"] else owner, action, LegalCandidate.model_construct(**aim), intent)


def release(ctx: Any, row: dict[str, Any]) -> None:
    """The technique goes off at the triggering creature. ``fixed``: leave its areas here instead of moving with the caster."""
    from . import zones
    from .effect_kinds import republish

    engine, owner, zone, target = ctx.engine, ctx.actor, ctx.damage_cache["_delayed_zone"], ctx.target
    action = engine.action_catalog[row["technique"]]
    if row.get("fixed"):
        action = action.model_copy(deep=True)
        for effect in action.parameters["typed"]["effects"]:
            if effect["type"] == "zone":
                effect["zone_spec"].pop("anchor_id")
    typed, source = action.parameters["typed"], action.source_definition_id
    keeps = bool((typed.get("duration") or {}).get("concentration"))
    if keeps:
        action = action.model_copy(update={"parameters": {**action.parameters, "typed": {**typed, "duration": {**typed["duration"], "concentration": False}}}})
        for other in zones.typed_zones(engine):
            if other.owner_id == owner.entity_id and other.trigger_profile.get("maintains"):
                zones.remove(engine, other, "REPLACED")
    began = engine.state.event_sequence + 1
    go_off(ctx, action, _start(zone.center), [target], target.position)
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
    takers = {action.owner_id: (action.parameters["typed"]["numbers"], bool(row.get("seen"))) for action in actions
              for row in _every_row(((action.parameters or {}).get("typed") or {}).get("effects")) if row.get("type") == "take_ability"}
    for owner, rows in getattr(engine, "typed_reaction_rows", {}).items():
        takers.update({owner: (row["numbers"], bool(e.get("seen"))) for row in rows for e in _every_row(row.get("effects")) if e.get("type") == "take_ability"})
        for row in [*rows, *engine.typed_passive_rows.get(owner, ())]:
            for effect in _every_row(row.get("effects")):
                if effect.get("type") == "prepare_technique" and not effect.get("exchange"):
                    _install_prepared(engine, engine.state.actors[owner], effect)
    for owner, (numbers, keeps) in takers.items():
        for action in actions:
            if action.owner_id in (owner, "*") or not _repeatable(action):
                continue
            key = f"{PREFIX}{owner}.{action.source_definition_id}"
            typed = {**action.parameters["typed"], "numbers": numbers, "use_limit": None}
            if not keeps:
                typed["effects"] = [{"type": "remove_condition", "applies_to": "self", "condition": "borrowed_ability"}, *typed["effects"]]
            engine.action_catalog[key] = action.model_copy(update={
                "source_definition_id": key, "owner_id": owner, "costs": action.costs if keeps else (),
                "display_name": f"{action.display_name} ({'stolen' if keeps else 'reproduced'})",
                "parameters": {**{name: value for name, value in action.parameters.items() if name not in _OWN_LIMITS}, "typed": typed}})


def _install_prepared(engine: Any, owner: Any, row: dict[str, Any]) -> None:
    """Each technique this row may set aside, for each creature that may carry it: without its prepaid cost.
    With ``spent_state`` ("empty") the copy stays but cannot be used again until that state ends."""
    holders = [owner] if row.get("who") != "ally" else [one for one in engine.state.actors.values() if one.team_id == owner.team_id]
    for action in techniques(engine, owner, row):
        for holder in holders:
            key = _prepared(row, holder.entity_id, action)
            spend = {"type": "remove_condition", "applies_to": "self", "condition": _bearing(row)}
            parameters = action.parameters
            if row.get("spent_state"):
                spend = {"type": "state", "applies_to": "self", "name": row["spent_state"], "duration": "until_removed"}
                parameters = {**parameters, "needs": [*(parameters.get("needs") or []), "not " + row["spent_state"]]}
            typed = {**parameters["typed"], "prepared_by": [owner.entity_id, row["name"]] if row.get("resource_id") else None, "effects": [spend, *parameters["typed"]["effects"]]}
            engine.action_catalog[key] = action.model_copy(update={
                "source_definition_id": key, "owner_id": holder.entity_id, "display_name": f"{action.display_name} ({row['name']})", "variant": None,
                "costs": () if row.get("realms") else tuple(cost for cost in action.costs if cost[0] != row.get("resource_id", QI)), "parameters": {**parameters, "typed": typed}})


def offered(engine: Any, actor: Any) -> list[str]:
    return [held.data["ability"] for held in actor.conditions.values() if held.condition_id.startswith(HELD)]


def held_record(record: dict[str, Any], how: dict[str, Any]) -> dict[str, Any]:
    """A technique known for a while (a record's ``holds``): its Cultivation Points are Qi; ``state``: only in that state; ``limit``: that often."""
    made = json.loads(json.dumps(record).replace('"resource": "cp"', '"resource": "qi"'))
    if how.get("state"):
        made["activation"] = {**made["activation"], "requires_state": how["state"]}
    if how.get("limit"):
        made["use_limit"] = how["limit"]
    return made


def _button_of_its_own(record: dict[str, Any], kind: str = "talent") -> bool:
    """A finished ability that is one button and needs nothing else its owner knows."""
    from .factory_compiler import _every_row

    activation = record.get("activation") or {}
    return record.get("kind") == kind and record["coverage"] == "FULL" and activation.get("economy") in ("action", "bonus_action") \
        and not record.get("split_into") and not activation.get("requires_state") \
        and not any(record.get(part) for part in ("upgrades", "modifier", "answers", "while_active", "state")) \
        and "secret" not in f"{record['name']} {record.get('tags')}".lower() and bool(record.get("effects") or record.get("options")) \
        and not any(row.get("type") == "on_event" for row in _every_row(record))


@lru_cache(maxsize=None)
def _realms(path: str) -> list[tuple[int, str]]:
    """Where each realm's talents begin in an Aspect's chapter: (line, realm), the last first."""
    lines = (Path(__file__).resolve().parents[1] / path).read_text().splitlines()
    return [(number, line.removeprefix("## ").partition(" Realm Talents")[0]) for number, line in enumerate(lines, 1) if line.startswith("## ") and " Realm Talents" in line][::-1]


def _realm(record: dict[str, Any]) -> str:
    return "base" if record["kind"] == "base_ability" else next(
        (realm for line, realm in _realms(record["source"]["path"]) if line <= record["source"]["line"]), "")


def _nature_damage(aspects: list[str], mechanics: dict[str, Any]) -> list[str]:
    from .factory_compiler import _every_row

    dealt = Counter(kind for record in mechanics.values() if record.get("aspect_id") in aspects for row in _every_row([record.get("effects"), record.get("options")])
                    if row.get("type") == "damage" for kind in row.get("damage_types") or [])
    return [kind for kind in ("acid", "cold", "fire", "lightning", "necrotic", "poison", "radiant", "thunder") if dealt[kind] > 1] or ["force", "psychic"]


def with_expressions(ids: list[str], mechanics: dict[str, Any], sheet: dict[str, Any]) -> tuple[list[str], dict[str, Any]]:
    """The owned records with what a bonded spirit does through them filled in: a button for each ability it may know, there while that one is picked."""
    from .factory_compiler import _listed
    keys = [key for key in ids if (mechanics.get(key) or {}).get("expression")]
    if not keys:
        return ids, mechanics
    calls = mechanics[keys[0]]["pick_of"]
    aspects = [f"tianxia.aspect.{name}" for name in mechanics[calls]["picked"].split("+")]
    kinds = _nature_damage(aspects, mechanics)

    def natural(node: Any, kinds: list[str] = kinds) -> Any:
        if isinstance(node, list) and "nature" in node:
            return list(dict.fromkeys([*(kind for kind in node if kind != "nature"), *kinds]))
        if isinstance(node, list):
            return [made for value in node for made in (
                [{**natural(value, [kind]), "label": kind.title()} for kind in kinds] if isinstance(value, dict) and value.get("each_nature")
                else [natural(value, kinds)])]
        return {name: natural(value, kinds) for name, value in node.items()} if isinstance(node, dict) else node

    learned = (sheet.get("aspects_and_talents") or {}).get("learned_talent_record_ids") or []
    quick = [mechanics[key]["expression"]["quick_in"] for key in keys if mechanics[key]["expression"].get("quick_in")]
    added: dict[str, Any] = {}
    changed = {key: natural(mechanics[key]) for key in ids if (mechanics.get(key) or {}).get("aspect_id") == mechanics[calls]["aspect_id"]}
    for key in keys:
        realm, options = mechanics[key]["expression"].get("realm"), []
        if realm == "base":
            options.append({"label": "An attack of its Nature", "effects": [{"type": "state", "name": "expression", "applies_to": "self", "duration": "until_removed", "label": "Your spirit attacks with its Nature"}]})
            changed[calls]["activation"] = {**changed[calls]["activation"], "requires_state": "expression"}
        for ability, record in mechanics.items() if realm else ():
            if record.get("aspect_id") not in aspects or not _button_of_its_own(record, "base_ability" if realm == "base" else "talent") or _realm(record) != realm:
                continue
            state = f"expression_{len(added)}"
            copied = {**copy.deepcopy(record), "name": f"{record['name']} (spirit)", "granted_with": None, "effects": copy.deepcopy(record.get("effects") or [])}
            copied["activation"].update(economy="bonus_action" if realm == "base" else "action", requires_state=state, needs=mechanics[calls]["activation"].get("needs"))
            added[f"{calls}::{key}::{ability}"] = copied
            if realm != "base":
                for form in quick:
                    added[f"{calls}::{key}::{ability}+{form}"] = {**copied, "name": f"{record['name']} (spirit, Bonus Action)",
                                                                  "activation": {**copied["activation"], "economy": "bonus_action", "needs": [*_listed(copied["activation"]["needs"]), form]}}
            aspect = record["aspect_id"].rpartition(".")[2].replace("_", " ").title()
            options.append({"label": f"{record['name']} ({aspect})" if len(aspects) > 1 else record["name"], "effects": [
                {"type": "state", "name": state, "applies_to": "self", "duration": "until_removed", "label": f"Your spirit knows {record['name']}"}]})
        if options:
            changed[key]["effects"] = [*(changed[key].get("effects") or []), {"type": "on_event", "event": "initiative", "by": "self", "effects": [
                {"type": "choose_effects", "applies_to": "self", "count": min(len(options), max(1, learned.count(key))), "name": mechanics[key]["name"], "options": options}]}]

    def also(node: Any) -> Any:
        if isinstance(node, list):
            return [*node, *added] if calls in node else [also(value) for value in node]
        return {name: also(value) for name, value in node.items()} if isinstance(node, dict) else node

    return [*ids, *added], {**mechanics, **{key: also(record) for key, record in changed.items()}, **added}


def with_imprints(ids: list[str], mechanics: dict[str, Any]) -> tuple[list[str], dict[str, Any]]:
    """The owned records with each ``imprint`` filled in: a button for every talent it may hold, there while that one is picked."""
    keys = [key for key in ids if (mechanics.get(key) or {}).get("imprint")]
    if not keys:
        return ids, mechanics
    known = {(mechanics.get(key) or {}).get("aspect_id") for key in ids} - {None}
    added, mechanics = [], dict(mechanics)
    for key in keys:
        menu: dict[str, list[dict[str, Any]]] = {}
        for talent, record in list(mechanics.items()):
            if talent in ids or "::" in talent or record.get("aspect_id") not in known or not _button_of_its_own(record):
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
