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
its turn: it aims as on its turn and pays what the technique costs, but no action. ``readied``: this one; ``paid``: already.

A trap that ``holds`` a technique (combat/traps.py): it is paid for as the trap is laid, and ``release_technique`` lets it go
from there at whoever set the trap off. ``of``: only these abilities (or "consumable": the items it carries). If it needs Concentration the trap keeps it up: one at a time, damage to the trap calls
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
    ability or a talent of those realms, whatever it costs."""
    from .observer_information import is_secret_inheritance
    from .typed_numbers import authority_mechanics

    if row.get("readied"):
        return [engine.action_catalog[row["readied"]]]
    out = []
    for key in actor.action_ids:
        action = engine.action_catalog[key]
        typed, costs = (action.parameters or {}).get("typed") or {}, dict(action.costs)
        lasts, aim = typed.get("duration") or {}, action.target_kind
        if row.get("of"):  # these abilities, whatever they cost ("consumable": the items it carries)
            source = str(typed.get("source") or "")
            if any(source == name or name == "consumable" and source.startswith("consumable.") for name in row["of"]) and not action.parameters.get("inert"):
                out.append(action)
            continue
        if row.get("realms"):  # "a Mortal talent or base Cultivation Attack"
            record = authority_mechanics().get(str(typed.get("source") or "")) or {}
            if not record.get("aspect_id") or _realm(record) not in row["realms"]:
                continue
        elif not (typed.get("qi_powered") or costs.get(QI) or row["type"] == "cast_technique") or not row.get("any") and costs.get(QI, 0) > row["max_cp"]:
            continue
        if typed.get("weapon") and not (row.get("any") and typed.get("source") in authority_mechanics()) or action.parameters.get("basic") or not typed.get("effects") or not (typed.get("aspect") or row.get("any")) \
                or action.economy.value not in row["economies"] or action.variant and action.variant.base_key != key and not row.get("any") \
                or action.parameters.get("inert") or is_secret_inheritance(action) or any("trap" in effect or effect.get("type") == "summon" for effect in typed["effects"]):
            continue
        if row.get("longest") and (lasts.get("kind") not in ("instant", "rounds", "minutes", "turn") and not str(lasts.get("kind")).startswith("until_")
                                   or lasts.get("kind") == "minutes" and lasts["amount"] > 1 or aim == "SELF" and not typed.get("area")):
            continue
        out.append(action)
    return out


def _pick(ctx: Any, options: list[Any], name: str, *, automatic: bool = True) -> Any:
    from .save_context import pick

    if not options:
        return None
    by_id = {action.source_definition_id: action for action in options}
    ranked = sorted(by_id, key=lambda key: -sum(amount for _pool, amount in by_id[key].costs))
    chosen = pick(ctx.engine, ctx.actor, "choice:set_aside", name, ranked, subject=ctx.actor, preferred=ranked[:1], optional=True,
                  labels={key: action.display_name for key, action in by_id.items()}, trigger=f"{name}: which technique?", automatic=automatic)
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
    from .d20_rewrite import pool_id
    from .prefight import pick_creature
    from .typed_executor import run_effects

    engine, owner = ctx.engine, ctx.actor
    pool, price = pool_id(owner, "cp"), row.get("price_cp") or 0
    # "max 1 active per half your Proficiency Bonus" (``count``): that many are made, each for another creature
    for number in range(max(1, ctx.numbers["pb"] // 2) if row.get("count") == "half_pb" else 1):
        if price and owner.resources.get(pool, 0) < price:
            return
        holder = owner
        action = _pick(ctx, techniques(engine, owner, row), row["name"] + (f" ({number + 1})" if number else ""),
                       automatic=not price)  # a computer keeps its CP for the fight
        if action is None:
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
                "label": f"{row['name']}: {action.display_name}", "ability": _prepared(row, holder.entity_id, action)}}])


def cast_technique(ctx: Any, row: dict[str, Any]) -> None:
    from .factory_compiler import _every_row
    from .gate2_runtime_models import EconomyKind
    from .save_context import pick

    engine, actor, aims = ctx.engine, ctx.actor, {}
    for action in techniques(engine, actor, row):
        if row.get("attack") and not any(one.get("type") == "attack" for one in _every_row(action.parameters["typed"]["effects"])):
            continue
        free = action.model_copy(update={"economy": EconomyKind.NONE, "parameters": {**action.parameters, "free_primary": True}, **({"costs": ()} if row.get("paid") else {})})
        for aim in engine._action_candidates(actor, free):
            at = [actor] if action.target_kind == "SELF" else [engine.state.actors[key] for key in aim.target_ids] or \
                [one for one in engine.state.actors.values() if one.active and one.position == aim.destination]
            for one in at:
                aims.setdefault(action.source_definition_id, {}).setdefault(one.entity_id, aim.destination)
    if row.get("readied"):
        action = engine.action_catalog[row["readied"]] if aims else None
    else:
        action = _pick(ctx, [engine.action_catalog[key] for key in aims], row["name"])
    if action is None:
        return
    reach = aims[action.source_definition_id]
    ids = sorted(reach, key=lambda key: (engine.state.actors[key].team_id == actor.team_id, engine._distance_actor_to_actor(actor, engine.state.actors[key])))
    at = ids[0] if len(ids) == 1 else pick(
        engine, actor, "choice:technique_at", action.display_name, ids, subject=actor, preferred=ids[:1], optional=False,
        labels={key: engine.state.actors[key].display_name for key in ids}, prompt=f"{action.display_name}: at whom?")[0]
    if not row.get("paid"):
        engine._spend_costs(actor, action.costs, action.source_definition_id)
    go_off(ctx, action, actor.position, [engine.state.actors[at]], reach[at])


def _borne(actor: Any) -> set[str]:
    return {held.condition_id.removeprefix("condition:typed.") for held in actor.conditions.values()}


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
    action = engine.action_catalog[row["technique"]]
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
    takers = {action.owner_id: (action.parameters["typed"]["numbers"], bool(row.get("seen"))) for action in actions
              for row in _every_row(((action.parameters or {}).get("typed") or {}).get("effects")) if row.get("type") == "take_ability"}
    for owner, rows in getattr(engine, "typed_reaction_rows", {}).items():
        takers.update({owner: (row["numbers"], bool(e.get("seen"))) for row in rows for e in _every_row(row.get("effects")) if e.get("type") == "take_ability"})
        for row in [*rows, *engine.typed_passive_rows.get(owner, ())]:
            for effect in _every_row(row.get("effects")):
                if effect.get("type") == "prepare_technique":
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
    """Each technique this row may set aside, for each creature that may carry it: at no Cultivation Points, and gone once used."""
    holders = [owner] if row.get("who") != "ally" else [one for one in engine.state.actors.values() if one.team_id == owner.team_id]
    for action in techniques(engine, owner, row):
        for holder in holders:
            key = _prepared(row, holder.entity_id, action)
            typed = {**action.parameters["typed"], "effects": [{"type": "remove_condition", "applies_to": "self", "condition": _bearing(row)},
                                                               *action.parameters["typed"]["effects"]]}
            engine.action_catalog[key] = action.model_copy(update={
                "source_definition_id": key, "owner_id": holder.entity_id, "display_name": f"{action.display_name} ({row['name']})", "variant": None,
                "costs": () if row.get("realms") else tuple(cost for cost in action.costs if cost[0] != QI), "parameters": {**action.parameters, "typed": typed}})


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
                                                                  "activation": {**copied["activation"], "economy": "bonus_action", "needs": form}}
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
