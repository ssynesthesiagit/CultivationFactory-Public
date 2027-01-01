"""An ability used outside its owner's ordinary buttons: a technique it saw and may repeat, a talent it holds for one use, or one of
its own set aside beforehand.

``take_ability`` (an effect): the technique being answered can be used once by whoever answered it, with the numbers of the
ability that took it and at no further cost, while the row lasts. Not a Secret Inheritance, a Domain, a Reaction, or one that works with
what only its owner has (``_OWNERS``). ``seen``: one the target used this fight; the target loses it for as long, and it is used as often
as its cost is paid. ``from`` "all": every technique of the target, which keeps them, each at its cost and under its own conditions
(``to`` "target": the target gets the user's instead); "concentration": the one it is concentrating on.

``imprint`` (a field of a record: the effects each use adds): when the fight starts the owner picks one finished talent it does
not know, of an Aspect it knows, and may use it once.

``expression`` (a field of a record: ``realm`` "base", "Mortal", "Foundation", "Core Formation"): the bonded spirit knows one ability
of that realm of its Nature Aspects (the character's lasting choice, ``pick_of``), picked when the fight starts. A base ability is a
Bonus Action, a talent an Action, and a Bonus Action too in the state a record names (``quick_in``). What the character owns for
the ability that calls the spirit holds for these as well. "nature" among the ``damage_types`` means the types these Aspects deal, Force or Psychic
where they deal none but physical ones, and a menu's option with ``each_nature`` stands once for each of them.

``prepare_technique`` (an effect; ``name``, ``who`` "ally": it may give it to one of its side): the user picks one of its own
techniques, and its bearer may use it once with the user's numbers and without its Cultivation Points.
``pay_now``: prepay the whole action including its price (if not in the costs, pay that too). ``economy`` sets the
bearer’s action; ``origins`` names the writer’s areas the bearer may start from.

``holds`` (a field of a record, with a build choice of the same id): the character knows the chosen technique too and pays
it in Qi (:func:`held_record`).

``cast_technique`` (an effect; ``attack``: only one that attacks): the acting creature uses one of its own techniques now, out of
its turn: it aims as on its turn and pays what the technique costs, but no action. ``readied``: this one; ``paid``: already. ``at`` "target":
at the creature the row is about; ``from``: it starts from another place, in the words an area's "center" has ("target": where the creature the row is
about stands, "left": where the user's latest movement began, "departure", "impact"); ``again``: although it was used this turn; ``damage``: with at least these dice.
``reuse_paid``: use_kept selects this many units from a previous damage roll's record_spent instead of spending again.
``size_ft`` changes the size of the borrowed area. ``anywhere``: its square is chosen freely, not only under a creature.
One that starts from areas of its user does so here too; ``another``: once from each it has not started from in this use ("Assault Mode attacks with both").
``places``: from each of the user's areas of this name instead (including normally self-centered areas), ``count``: so many different ones, each from another of them, and ``both``: effects on every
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
import re
from collections import Counter
from functools import lru_cache
from pathlib import Path
from typing import Any

from .relation_models import opposed

PREFIX = "system:borrowed."
HELD = "condition:typed.borrowed_ability"
QI = "resource:core.qi"
_OWN_LIMITS = ("requires_condition", "needs", "needs_target", "target_requires_state")
_OWNERS = ("summon", "command_summons", "ring_", "catch_pulse")  # these effects work with the owner's own creatures, gates or Pulse


def _repeatable(action: Any) -> bool:
    from .factory_compiler import _every_row
    from .observer_information import is_secret_inheritance

    parameters = action.parameters or {}
    typed = parameters.get("typed") or {}
    zones = [row.get("shape_spec") or {} for row in typed.get("effects") or [] if row.get("type") == "zone"]
    return bool(typed.get("effects") and typed.get("aspect")) and not parameters.get("basic") and not parameters.get("wall_attack") \
        and action.economy != "REACTION" \
        and not is_secret_inheritance(action) and not any("domain" in str(spec.get("name") or "").lower() for spec in zones) \
        and not any(str(row.get("type")).startswith(_OWNERS) for row in _every_row(typed["effects"]))


def take_ability(ctx: Any, eff: dict[str, Any]) -> None:
    from .typed_executor import run_effects

    if eff.get("record"):
        from .pending_damage import current
        from .event_filters import in_flight
        from .save_context import pick
        from .source_expressions import cultivation_check
        from .factory_compiler import _every_row
        from .observer_information import is_secret_inheritance

        packet = current(ctx.engine)
        action = ctx.engine.action_catalog.get(packet.source_id)
        typed = action and action.parameters.get("typed")
        if not typed or not typed.get("aspect"):
            return
        rows = list(_every_row(typed["effects"]))
        source = ctx.engine.state.actors[packet.source_actor_id]
        numbers = typed["numbers"]
        flight = in_flight(ctx.engine)
        points = flight.numbers["_cp_cost"] if flight and flight.source == packet.source_id else 0
        cost = max(2, (points + 1) // 2)
        severe = any((e.get("condition") or e.get("type")) in eff["severe"] for e in rows)
        if any(e.get("type") in {"take_ability", "summon", "reduce_to_zero", "gain_resource"} for e in rows):
            severe = False
        if severe and ctx.actor.resources[QI] >= cost and pick(ctx.engine, ctx.actor, "copy", eff["name"], ["copy"], subject=source,
                labels={"copy": f"{eff['name']} ({cost} Qi)"}, preferred=["copy"]):
            if (numbers["cl"] <= ctx.numbers["cl"] and not is_secret_inheritance(action)
                    or cultivation_check(ctx.engine, ctx.actor, ctx.numbers, numbers["save_dc"], ctx.source, foe=action)):
                ctx.engine._spend_resource(ctx.actor, QI, cost, ctx.source)
                return run_effects(ctx, [{**eff["record"], "condition_data": {**eff["record"]["condition_data"], "copied": packet.source_id}}])
        return run_effects(ctx, [eff["area" if typed.get("area") else "single"]])
    if eff.get("from"):
        taker, giver = (ctx.target, ctx.actor) if eff.get("to") == "target" else (ctx.actor, ctx.target)
        wanted = [giver.concentration and giver.concentration.source_definition_id] if eff["from"] == "concentration" else giver.action_ids
        keys = [key for one in wanted if (key := f"{PREFIX}{taker.entity_id}.{one}") in ctx.engine.action_catalog]
        if keys:
            run_effects(ctx, [{"type": "condition", "condition": "borrowed_ability", "applies_to": eff.get("to", "self"), "duration": eff["duration"], "condition_data": {
                "label": f"The techniques of {giver.display_name}" if eff["from"] == "all" else f"{ctx.engine.action_catalog[wanted[0]].display_name}: you may use it",
                "abilities": keys}}])
        return
    if eff.get("lost"):  # a technique somebody has just lost its Concentration on: for half its cost, in this pool, the user goes on with it at once
        from .save_context import pick
        from .typed_executor import CP_POOLS

        key, engine = f"{PREFIX}{ctx.actor.entity_id}.{eff['lost']}", ctx.engine
        if key in engine.action_catalog:
            cost = (sum(amount for pool, amount in engine.action_catalog[eff["lost"]].costs if pool in CP_POOLS) + 1) // 2
            if ctx.actor.resources[eff["pool"]] >= cost and pick(engine, ctx.actor, "go_on", eff["name"], ["go"], subject=ctx.target, preferred=["go"],
                    labels={"go": f"Go on with {engine.action_catalog[eff['lost']].display_name} ({cost})"}):
                engine._spend_resource(ctx.actor, eff["pool"], cost, ctx.source)
                cast_technique(ctx, {"readied": key, "paid": True, "name": eff["name"]})
        return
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
    Cultivation Attack or a talent of those realms, whatever it costs. ``resource_id``: only those paid for from this pool. A trap’s ``holds`` has no effect type."""
    from .event_filters import _names
    from .factory_compiler import _every_row
    from .observer_information import is_secret_inheritance
    from .typed_numbers import authority_mechanics

    if row.get("stock"):
        return [engine.action_catalog[k] for k in actor.action_ids
                if "stock" in engine.action_catalog[k].parameters and "joined" not in engine.action_catalog[k].parameters]
    if row.get("prepared"):  # the live single-use copy keeps its unwaived costs and its own consumption effect
        return [engine.action_catalog[c.data["ability"]] for c in actor.conditions.values() if c.condition_id == "condition:typed." + _bearing(row)]
    if row.get("readied"):
        return [engine.action_catalog[row["readied"]]]
    out = []
    for key in actor.action_ids:
        action = engine.action_catalog[key]
        typed, costs = (action.parameters or {}).get("typed") or {}, dict(action.costs)
        lasts, aim = typed.get("duration") or {}, action.target_kind
        if row.get("attack") and not any(one.get("type") == "attack" for one in _every_row(typed.get("effects"))):
            continue
        if row.get("resource_id") and not row.get("pay_now") and row["resource_id"] not in costs:
            continue
        if row.get("at_one") and (aim != "HOSTILE_ENTITY" or (typed.get("area") or {}).get("size_ft")):  # only what is aimed at one enemy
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
            if record["kind"] == "base_ability":
                from .typed_reactions import _source_attack_kinds
                if not any(kind.startswith("cultivation") for kind in _source_attack_kinds(typed)):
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
        if pool := row.get("recorded_in"):
            from .kept_kinds import kept
            recorded = kept(engine, actor, pool)
            out = [a for a in out if a.parameters["typed"]["aspect"].rsplit(".", 1)[-1].upper() in recorded]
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


def strongest(engine: Any, actor: Any, row: dict[str, Any], numbers: dict[str, int]) -> int:
    """The average damage of the best technique of this row that the actor can pay for now, for the computer's judgement."""
    from .factory_compiler import _expected_damage
    from .typed_amounts import formula_value

    most = {"max_cp": formula_value(row["max_cp"], numbers)[0]} if "max_cp" in row else {}
    return max((_expected_damage(one.parameters["typed"]["effects"], one.parameters["typed"]["numbers"]) for one in techniques(engine, actor, {**row, **most})
                if engine._can_pay(actor, one.costs, source_id=one.source_definition_id)), default=0)


def hold_technique(ctx: Any, row: dict[str, Any]) -> None:
    """The user pays for one of its techniques now (the filters of ``techniques``) and keeps it in this state of its own ("state": a whole row)
    until ``cast_technique`` with ``held_in`` lets it go; the state's end loses it."""
    from .typed_executor import active, run_effects

    most = {"max_cp": ctx.formula(row["max_cp"])} if "max_cp" in row else {}
    if key := set_aside(ctx, {**row, **most}, ctx.action.display_name):
        run_effects(ctx, [row["state"]])
        held = active(ctx.engine, ctx.actor, row["state"]["name"])
        ctx.engine._update_condition_data(ctx.actor, held, {
            **held.data, "technique": key, "label": f"{held.data['label']}: {ctx.engine.action_catalog[key].display_name}"}, ctx.source)


def prepare(ctx: Any, row: dict[str, Any]) -> None:
    """``exchange`` ("$pick"): replace this preparation with a known technique of a different Aspect, at its usual cost."""
    from .d20_rewrite import pool_id
    from .prefight import pick_creature
    from .typed_executor import run_effects

    engine, owner = ctx.engine, ctx.actor
    if row.get("stock"):
        from .living_sources import lend
        return lend(ctx, row)
    pool, price = (row["resource_id"], row["price"]) if row.get("resource_id") else (pool_id(owner, "cp"), row.get("price_cp") or 0)
    # "max 1 active per half your Proficiency Bonus" (``count``): that many are made, each for another creature
    for number in range(max(1, ctx.numbers["pb"] // 2) if row.get("count") == "half_pb" else 1):
        if price and owner.resources.get(pool, 0) < price:
            return
        holder = owner
        choices = techniques(engine, owner, row)
        if row.get("pay_now"):
            choices = [a for a in choices if engine._can_pay(owner, _paid_now(row, a), source_id=a.source_definition_id)]
        action = _pick(ctx, choices, row["name"] + (f" ({number + 1})" if number else ""),
                       automatic=not price)  # a computer keeps its CP for the fight
        if action is None:
            return
        if row.get("exchange"):
            run_effects(ctx, [{"type": "remove_condition", "applies_to": "self", "condition": _bearing(row)}])
            if action.parameters["typed"]["source"] == row["exchange"]:
                return
            if bridge := row.get("bridge"):
                from .action_geometry import point
                from .typed_executor import active
                held = active(engine, owner, bridge["state"])
                origin = {"type": "origin_choice", "saved_cell": True, "label": bridge["label"],
                          "position": point(engine, owner).model_dump(), "prepared": _bearing(row).split(".")[-1],
                          "carried": bridge["carried"], "since": next((i + 1 for i in reversed(range(len(engine.events)))
                          if engine.events[i].event_type == "INTENT_ACCEPTED"), 0)}
                engine._update_condition_data(owner, held, {**held.data, "lends_origin": origin}, ctx.source)
        if row.get("who") == "ally":
            free = [one for one in engine.state.actors.values() if one.active and one.team_id == owner.team_id and _bearing(row) not in _borne(one)]
            if not free:
                return
            holder = pick_creature(engine, ctx.intent, owner, free, checkpoint=f"prepared:{row['name']}:{number}", choice_id="choice:prepared_holder",
                                   prompt=f"{row['name']}: who carries it?", name=row["name"], feature_id=ctx.source, preferred=free[0])
        if row.get("pay_now"):
            engine._spend_costs(owner, _paid_now(row, action), action.source_definition_id)
        if price and not (row.get("pay_now") and pool in dict(action.costs)):
            engine._spend_resource(owner, pool, price, ctx.source)
        run_effects(ctx.__class__(engine, ctx.actor, ctx.action, ctx.intent, ctx.typed, [holder], holder), [{
            "type": "condition", "condition": _bearing(row), "applies_to": "target", "duration": "until_removed", "condition_data": {
                "label": f"{row['name']}: {action.display_name}", "ability": action.source_definition_id if row.get("exchange") else _prepared(row, holder.entity_id, action)}}])


def _paid_now(row: dict[str, Any], action: Any) -> tuple:
    """What setting this technique aside costs ("pay_now"): its price, or half of it, rounded up."""
    return tuple((pool, -(-amount // 2)) for pool, amount in action.costs) if row["pay_now"] == "half" else action.costs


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


def share_active(ctx, row):
    """Grant one active technique's timed personal benefits and penalties, not its activation or costs."""
    from dataclasses import replace
    from .typed_executor import run_effects

    choices = [ctx.engine.action_catalog[c.source_definition_id] for c in ctx.actor.conditions.values()
               if c.condition_id == "condition:typed.state." + row["state"] and c.source_definition_id in ctx.engine.action_catalog]
    if action := _pick(ctx, choices, row["name"]):
        effects = [{**effect, "duration": row["duration"]} for effect in action.parameters["typed"]["effects"]
                   if effect.get("duration") and effect.get("applies_to") == "self"]
        run_effects(replace(ctx, actor=ctx.target), effects)
        run_effects(ctx, row["then"])


def witnesses(engine, actor, reach):
    from .factory_compiler import _every_row
    from .observer_information import is_secret_inheritance
    seen = {}
    for event in reversed(engine.events):
        if event.actor_id == actor.entity_id and event.event_type == "TURN_ENDED":
            break
        who, action = engine.state.actors.get(event.actor_id), engine.action_catalog.get(event.source_definition_id)
        if not who or who is actor or not action or engine._distance_actor_to_actor(actor, who) > reach:
            continue
        kinds = {kind for e in _every_row((action.parameters.get("typed") or {}).get("effects")) for kind in (e.get("type"), e.get("condition")) if isinstance(kind, str)}
        if event.event_type == "ATTACK_ROLLED" or (event.event_type == "INTENT_ACCEPTED" and kinds & {"movement", "teleport", "rider_step"} and not is_secret_inheritance(action)):
            seen[who.display_name + ": " + action.display_name] = action, kinds, event.event_type
    return seen


def secondaries(ctx, spec):
    """Borrow one effect from a known technique of another Aspect, paying its price and surcharge."""
    from .kept_kinds import traits
    from .typed_reactions import _technique_types

    flight = ctx.engine._typed_pending_technique["context"]
    for action in techniques(ctx.engine, ctx.actor, {**spec, "type": "cast_technique", "economies": ["ACTION", "BONUS_ACTION"]}):
        typed = action.parameters["typed"]
        if typed["aspect"] == flight.typed["aspect"] or any(pool != QI for pool, _ in action.costs):
            continue
        if (need := action.parameters.get("requires_condition")) and not ctx.engine._has_condition(ctx.actor, need):
            continue
        price = dict(action.costs).get(QI, 0) + spec["surcharge"]
        options = list(spec["guard"])
        if _technique_types(flight.typed):
            parts = {kind: {"type": "damage", "damage_types": [kind], "dice": spec["damage"]} for kind in _technique_types(typed)}
            for name, trait in traits(typed).items():
                if trait.get("type") == "forced_movement" and isinstance(trait["distance_ft"], int):
                    parts[name] = {**trait, "distance_ft": min(trait["distance_ft"], spec["distance_ft"])}
            options.extend({"label": name.title(), "effects": [{"type": "use_kept", "secondary": part}]} for name, part in parts.items())
        for option in options:
            yield {**option, "label": f"{action.display_name}: {option['label']} ({price} Qi)", "costs": [[QI, price]]}


def witnessed(ctx, row):
    from .typed_executor import run_effects
    from .save_context import pick
    engine, actor = ctx.engine, ctx.actor
    seen = witnesses(engine, actor, row["range_ft"])
    if seen and (choice := pick(engine, actor, "witnessed", ctx.action.display_name, list(seen), subject=actor, optional=False)):
        action, kinds, event = seen[choice[0]]
        if event == "ATTACK_ROLLED":
            blow = copy.deepcopy(row["strike"])
            from .weapon_delivery import own_strike
            if own_strike(engine, actor, "ranged"):
                blow["strike_with"] = "ranged"
            menu = blow["on_hit"].pop()
            menu["options"] = [opt for opt in menu["options"] if opt["requires_kind"] in kinds]
            run_effects(ctx, [{**blow, "on_hit": blow["on_hit"] + ([menu] if menu["options"] else [])}])
        else:
            cast_technique(ctx, {"readied": action.source_definition_id, "name": action.display_name, "paid": True, "own_numbers": True})


def ordered_casts(ctx, row):
    """Resolve distinct sibling options from their bearers, before and after the user's own option."""
    from .effect_endings import remove_instance
    from .save_context import pick
    from .speech import silenced

    engine, owner = ctx.engine, ctx.actor
    if not row.get('resume'):
        origins = {a.entity_id: (a, state) for a in engine.state.actors.values() if a.active and a.team_id == owner.team_id
                   and a != owner and not silenced(a) for state in a.conditions.values()
                   if state.source_actor_id == owner.entity_id and state.condition_id in row['bearers']}
        if not origins:
            return
        order = pick(engine, owner, 'order', row['name'], [owner.entity_id, *origins], subject=owner,
                     labels={key: engine.state.actors[key].display_name for key in [owner.entity_id, *origins]},
                     maximum=min(len(origins), row['count']) + 1, choose='Choose voices in order. Omit yourself to go first.')
        actions = {a.source_definition_id: a for a in techniques(engine, owner, row) if a.source_definition_id != ctx.source}
        queue = ctx.damage_cache['pending_casts'] = []
        for key in order:
            if key == owner.entity_id:
                queue.append(None)
            elif actions and (answer := pick(engine, owner, 'cast', row['name'], list(actions), subject=origins[key][0],
                                             labels={k: a.display_name for k, a in actions.items()})):
                queue.append((*origins[key], actions.pop(answer[0])))
        if owner.entity_id not in order:
            return
    queue = ctx.damage_cache.get('pending_casts')
    while queue:
        if not (part := queue.pop(0)):
            return
        bearer, state, action = part
        if not bearer.active or silenced(bearer) or state.instance_id not in bearer.conditions:
            continue
        remove_instance(engine, bearer, 'condition', state.instance_id, ctx.source)
        cast = action.model_copy(deep=True)
        effects = cast.parameters['typed']['effects']
        effects[:] = [e for e in effects if e['type'] != row['type']]
        go_off(ctx, cast, _start(bearer.position), [owner], None)


def choose_preparation(ctx, row):
    pool = row["resource_id"]
    if ctx.actor.resources.get(pool):
        action = _pick(ctx, techniques(ctx.engine, ctx.actor, row), row["name"])
        if action:
            ctx.engine._spend_costs(ctx.actor, [(pool, 1)], ctx.source)
            ctx.typed["payment"][pool] = action.source_definition_id


def cast_technique(ctx: Any, row: dict[str, Any]) -> None:
    """With ``by`` "target" that creature uses one of the giver's techniques, choosing its own aim.
    ``from: "actor"`` starts it from the event actor while keeping the giver’s numbers.
    ``claimant`` names a mark this cast places for the protected creature to claim (spend_mark.heal_claimant).
    ``held_in``: the technique this state of the user holds (hold_technique), already paid for.
    ``pass_on`` lets each recipient of a marked group benefit redirect its share to another member.
    ``waive_charges``: true pays everything but the first property's charges.
    ``pair``: two floating items ("area") offer a second property (grant "title", e.g. "Quick Use") from either origin."""
    from . import action_geometry, zones
    from .save_context import pick
    from .typed_executor import run_effects

    from .typed_reactions import can_react, spend_reaction

    if held := row.get("held_by_origin"):
        origin = action_geometry.record_for(ctx.engine, ctx.actor)
        carrier = ctx.engine.state.actors[origin["id"]]
        record = next(c for c in carrier.conditions.values() if c.condition_id == "condition:typed." + held)
        row = {**row, "readied": record.data["copied"], "origin": origin}
    if pool := row.get("readied_from"):
        row = {**row, "readied": ctx.typed["payment"][pool]}
    if name := row.get("held_in"):
        from .typed_executor import active
        if (held := active(ctx.engine, ctx.actor, name)) is None:
            return
        ctx.engine._remove_condition_instance(ctx.actor, held.instance_id, ctx.source)
        row = {**row, "readied": held.data["technique"], "paid": True}
    if row.get("at") == "here":  # place it exactly where this effect starts, even on empty ground
        action = _pick(ctx, techniques(ctx.engine, ctx.actor, row), row["name"])
        if action:
            spot = action_geometry.point(ctx.engine, ctx.actor)
            go_off(ctx, action, {**_start(spot), "free_shapes": row.get("free_shapes")}, [ctx.actor], spot)
        return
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
        if row.get("persist"):
            from . import concentration
            concentration.hold_current(engine, actor)
        go_off(ctx, action, start, [target], spot)
        if row.get("held_by_origin"):
            engine._remove_condition_instance(carrier, record.instance_id, ctx.source)
        if row.get("persist"):
            from .effect_kinds import persist
            if actor.concentration and actor.concentration.source_definition_id == action.source_definition_id:
                persist(ctx, {"name": row["name"], "technique": concentration.technique_of(engine, action.source_definition_id), "until_released": True, "cp": 0})
            concentration.resume_latest(engine, actor)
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
    if row.get("from") == "trap":
        starts = [_start(ctx.damage_cache["_delayed_zone"].center)]
    elif row.get("from") in ("target", "actor"):  # keep the creature, not just its square, as the origin of its hits
        origin = ctx.target if row["from"] == "target" else engine.state.actors[engine._event_doer]
        starts = [dict(_start(origin.position), id=origin.entity_id, label=origin.display_name)]
    else:
        starts = [_start(zones.zone_center(ctx, {"center": row["from"]}, None))] if row.get("from") else None
    if row.get("held_by_origin"):
        starts = [{**row["origin"], "fixed": 1}]
    if row.get("panels"):
        starts = [_start(p) for p in row["panels"]]
    if row.get("summon"):  # issue the technique from the summoned creature, not the user's own position
        starts = [{**place, "fixed": 1} for place in action_geometry.marked_places(engine, actor, row)]
    other_mark = row.get("other_origin_mark")
    if other_mark:  # a single-target technique through one creature can repeat through another
        from .typed_executor import bears_mark
        origin = engine._active_candidate.metadata.get("effect_origin")
        if not origin:  # not a declared cast from one of the creatures
            return None
        starts = [spot for spot in starts if spot["id"] != origin["id"]]
    if row.get("different_allies") or other_mark:  # exclude the original recipient
        starts = [spot for spot in starts if all(spot["id"] != origin["id"] for _, origin, *_ in before)]
        original = next(event for event in reversed(engine.events) if event.event_type == "INTENT_ACCEPTED")
        already = {*original.target_ids, *(target.entity_id for _, _, target, _ in before)}
    if row.get("items"):
        from .event_filters import _names

        starts = [row["origin"]]
        previous = _names(before[0][0].parameters["typed"]) if before else set()
        available = {name for item in row["items"] if not previous.intersection((item["item"], item["key"]))
                     for name in (item["item"], item["key"])}
    if row.get("installed"):
        zone, = action_geometry.here(engine, actor)
        made = engine.action_catalog[zone.source_definition_id]
        installed = zone.trigger_profile.get("installed") or [made.display_name.partition(": ")[2]]
        starts = [action_geometry._area_origin(zone, None)]
    if row.get("places") and (row["places"] != "moved" or ctx.damage_cache["areas_moved"]):  # no destination selected: aim normally
        used = {start["id"] for _action, start, *_ in before}
        places = ([engine.state.zones[key] for key in ctx.damage_cache["areas_moved"]] if row["places"] == "moved"
                  else zones.owned(engine, actor, row["places"]))
        starts = [{**action_geometry._area_origin(zone, None), "fixed": 1} for zone in places if zone.zone_id not in used]
    used = _started_from(engine, actor) if row.get("another") else ()
    for action in techniques(engine, ctx.target if row.get("by") == "target" else actor, row):
        if row.get("different_allies") or other_mark:
            if action.source_definition_id != original.source_definition_id:
                continue
            if other_mark and (len(original.target_ids) != 1 or action.parameters["typed"].get("area")):
                continue
        elif any(action.parameters["typed"].get("source") == other.parameters["typed"].get("source") for other, *_ in before):
            continue
        if row.get("installed") and action.display_name not in installed:
            continue
        if row.get("places") and action.target_kind == "SELF" and not action.parameters["typed"].get("area"):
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
        if row.get("again") and not row.get("readied"):  # repeat the activation, not a command of its summoned creature or a free copy
            if action.parameters.get("summon_command") or action.parameters.get("free_use"):
                continue
            action = action.model_copy(update={"costs": tuple(cost for cost in action.costs if not cost[0].startswith("resource:uses."))})
        if row.get("damage") or row.get("reuse_paid") or row.get("size_ft"):
            action = action.model_copy(update={"parameters": copy.deepcopy(action.parameters)})
            typed = action.parameters["typed"]
            if row.get("size_ft") and typed.get("area"):
                typed["area"]["size_ft"] = row["size_ft"]
                if typed["area"].get("centered_on_self"):
                    action = action.model_copy(update={"range_ft": row["size_ft"]})
            if row.get("reuse_paid"):
                for effect in _every_row(typed["effects"]):
                    if effect.get("type") == "use_kept":
                        effect.update(count=row["reuse_paid"], distinct=False, paid_kinds=ctx.damage_cache["paid_kinds", effect["resource_id"]])
        if row.get("damage"):
            at_least(action.parameters["typed"]["effects"], row["damage"])
        if row.get("pass_on"):
            action = action.model_copy(deep=True)
            for effect in action.parameters["typed"]["effects"]:
                if effect.get("requires_mark") == row["pass_on"]:
                    effect["pass_on"] = True
        if row.get("resist_from"):
            from .typed_executor import active
            from .typed_reactions import _typed, _technique_types

            held = active(engine, actor, row["resist_from"])
            if held and (kinds := _technique_types(_typed(engine, held.data["rule"]["recorded"]))):
                action = action.model_copy(deep=True)
                for obj in _every_row(action.parameters["typed"]["effects"]):
                    if obj.get("type") == "bound_object":
                        obj["resist"] = [*obj.get("resist", []), *pick(engine, actor, "resist", obj["name"], kinds, subject=actor, optional=False)]
        if reach_ft := row.get("reach_ft"):
            action = action.model_copy(update={"range_ft": reach_ft, "parameters": copy.deepcopy(action.parameters)})
            action.parameters["typed"]["range_ft"] = reach_ft
        if row.get("own_numbers"):
            action = action.model_copy(deep=True, update={"owner_id": actor.entity_id, "costs": ()})
            copied = action.parameters["typed"]
            copied["numbers"].update(ctx.numbers)
            for part in [copied, *_every_row(copied["effects"])]:
                duration = part.get("duration")
                if isinstance(duration, dict) and (duration.get("kind") in ("hours", "days", "permanent")
                        or duration.get("kind") == "minutes" and duration["amount"] > 1):
                    part["duration"] = {"kind": "minutes", "amount": 1}
        ways[source] = action
        free = action.model_copy(update={"economy": EconomyKind.NONE, **({"costs": ()} if row.get("paid") else {}), "parameters": {
            **action.parameters, "free_primary": True, **({"blocked_by_turn_flag": None} if row.get("again") else {})}})
        calls = row.get("anywhere") or any(one.get("type") == "summon" for one in _every_row(action.parameters["typed"]["effects"]))  # it needs a free square
        if area := row.get("place_inside"):
            calls = True
            cells = {cell for zone in zones.owned(engine, actor, area) for cell in zone.affected_cells}
        with only_at(None if calls else [one.position for one in bodies]):
            found = [] if starts is not None else [(aim, aim.metadata.get("effect_origin")) for aim in engine._action_candidates(actor, free)]
            for start in starts or ():
                with action_geometry.activate(engine, actor, source, start, action=free):
                    found += [(aim, start) for aim in engine._action_candidates_at_origin(actor, free)]
        for aim, start in found:
            if start and aim.destination:
                from .typed_executor import aim_gives_direction
                if not aim_gives_direction(free.parameters["typed"].get("area"), actor.position.model_copy(update=start["position"]), aim.destination):
                    continue
            if row.get("another") and (not start or start["id"] in used):
                continue
            if calls and aim.destination:
                if area and aim.destination not in cells:
                    continue
                aims.setdefault(source, {})[cell_id(aim.destination)] = (0, start, aim.destination)
                continue
            at = [actor] if action.target_kind == "SELF" else [engine.state.actors[key] for key in aim.target_ids if key in engine.state.actors] or \
                [one for one in bodies if one.position == aim.destination]
            for one in at:
                if other_mark and (one.entity_id in already or not opposed(one, actor) or not bears_mark(one, actor.entity_id, other_mark)):
                    continue
                if row.get("different_allies") and (one.entity_id in already or one.team_id != actor.team_id or one.entity_id == start["id"]):
                    continue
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
    takers: dict[str, tuple[Any, str]] = {}  # their numbers, and what the copies are called
    by_owner = [(action.owner_id, (action.parameters or {}).get("typed") or {}) for action in actions]
    reactions = getattr(engine, "typed_reaction_rows", {})
    standing = getattr(engine, "typed_passive_rows", {})
    for owner, row in [*by_owner, *((who, row) for rows in (reactions, standing) for who, own in rows.items() for row in own)]:
        for take in _every_row(row.get("effects")):
            if take.get("type") != "take_ability" or take.get("record"):
                continue
            takers[owner] = (row["numbers"], "stolen" if take.get("seen") else "borrowed" if take.get("from") else "")
            if take.get("to") == "target":  # its friends use the owner's with their own numbers
                friends = [one.entity_id for one in engine.state.actors.values() if one.team_id == engine.state.actors[owner].team_id and one.entity_id != owner]
                takers.update({who: (typed["numbers"], "borrowed") for who, typed in by_owner if who in friends and typed.get("numbers")})
    for owner, rows in reactions.items():
        for row in [*rows, *engine.typed_passive_rows.get(owner, ())]:
            for effect in _every_row(row.get("effects")):
                if terms := (effect.get("rule") or {}).get("repay"):
                    from .gate2_runtime_models import ActionDefinition, EconomyKind
                    key = "action:typed.repay." + owner
                    engine.action_catalog[key] = ActionDefinition(
                        source_definition_id=key, display_name=terms["label"], owner_id="*", target_kind="SELF",
                        economy=EconomyKind(terms["economy"]), resolution_kind="TYPED",
                        parameters={"typed": {"effects": [{"type": "repay_hp", "to": owner}], "numbers": row["numbers"],
                                              "duration": {"kind": "instant"}}, "expected_damage": 0})
                if effect.get("type") == "prepare_technique" and not effect.get("exchange"):
                    _install_prepared(engine, engine.state.actors[owner], effect)
    for action in actions:
        for effect in (action.parameters.get("typed") or {}).get("effects", ()):
            if effect.get("type") == "prepare_technique" and (effect.get("stock") or effect.get("pay_now")):
                _install_prepared(engine, engine.state.actors[action.owner_id], effect)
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
                "display_name": f"{action.display_name} ({keeps or 'reproduced'})",
                "parameters": {**{name: value for name, value in action.parameters.items() if keeps == "borrowed" or name not in _OWN_LIMITS}, "typed": typed}})


def _install_prepared(engine: Any, owner: Any, row: dict[str, Any]) -> None:
    """Each technique this row may set aside, for each creature that may carry it: without its prepaid cost.
    With ``spent_state`` ("empty") the copy stays but cannot be used again until that state ends."""
    from .gate2_runtime_models import EconomyKind

    holders = [owner] if row.get("who") != "ally" else [one for one in engine.state.actors.values() if one.team_id == owner.team_id]
    for action in techniques(engine, owner, row):
        for holder in holders:
            if row.get("stock") and holder is owner:
                continue
            key = _prepared(row, holder.entity_id, action)
            spend = {"type": "remove_condition", "applies_to": "self", "condition": _bearing(row)}
            parameters = action.parameters
            if row.get("stock"):
                parameters = {**parameters, "lent_stock": [owner.entity_id, parameters["stock"]]}
                del parameters["stock"]
            if row.get("replaces_attack"):
                parameters = {**parameters, "replaces_attack": 1}
            if row.get("spent_state"):
                spend = {"type": "state", "applies_to": "self", "name": row["spent_state"], "duration": "until_removed"}
                parameters = {**parameters, "needs": [*(parameters.get("needs") or []), "not " + row["spent_state"]]}
            typed = {**parameters["typed"], "prepared_by": [owner.entity_id, row["name"]] if row.get("resource_id") else None, "effects": [spend, *parameters["typed"]["effects"]]}
            if row.get("origins"):
                typed["effects"].append({"type": "origin_choice", "area": "|".join(row["origins"]), "by": owner.entity_id, "anywhere": True})
            engine.action_catalog[key] = action.model_copy(update={
                "economy": EconomyKind(row["economy"]) if row.get("economy") else action.economy,
                "source_definition_id": key, "owner_id": holder.entity_id, "display_name": f"{action.display_name} ({row['name']})", "variant": None,
                "costs": () if row.get("stock") or row.get("realms") or row.get("pay_now") else tuple(cost for cost in action.costs if cost[0] != row.get("resource_id", QI)), "parameters": {**parameters, "typed": typed}})


def prepared_actions(engine, actor, name):
    """Action preparations the owner can transfer to a wall."""
    return {c.data["ability"]: c for holder in engine.state.actors.values() for c in holder.conditions.values()
            if c.source_actor_id == actor.entity_id and c.condition_id == HELD + "." + name.lower().replace(" ", "_")
            and engine.action_catalog[c.data["ability"]].economy.value == "ACTION"}


def offered(engine: Any, actor: Any) -> list[str]:
    choices = [key for held in actor.conditions.values() if held.condition_id.startswith(HELD)
               for key in (held.data.get("abilities") or [held.data["ability"]])]
    for held in actor.conditions.values():
        if terms := held.data.get("rule", {}).get("repay"):
            owner = engine.state.actors[held.source_actor_id]
            if owner.active and engine.grid.distance_ft(actor.position, owner.position) <= terms["range_ft"]:
                choices.append("action:typed.repay." + owner.entity_id)
    return choices


def repay_hp(ctx, row):
    from dataclasses import replace
    from .gate2_engine import hp_cost
    owner = ctx.engine.state.actors[row["to"]]
    held = next(c for c in ctx.actor.conditions.values() if c.source_actor_id == owner.entity_id and c.data.get("rule", {}).get("repay"))
    ctx.engine._remove_condition_instance(ctx.actor, held.instance_id, ctx.source)
    hp_cost(replace(ctx, target=owner, targets=[owner]), {"amount": 1, "restore_times": 1})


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
    return record.get("kind") == kind and activation.get("economy") in ("action", "bonus_action") \
        and not record.get("split_into") and not activation.get("requires_state") \
        and not any(record.get(part) for part in ("upgrades", "modifier", "answers", "while_active", "state")) \
        and "secret" not in f"{record['name']} {record.get('tags')}".lower() and bool(record.get("effects") or record.get("options")) \
        and not any(row.get("type") == "on_event" for row in _every_row(record))


@lru_cache(maxsize=None)
def _chapter(path: str) -> list[str]:
    return (Path(__file__).resolve().parents[1] / path).read_text().splitlines()


def talent_level(record: dict[str, Any]) -> int:
    """An individual talent can require a higher CL than its Realm."""
    source = record["source"]
    lines = _chapter(source["path"])[source["line"] - 1:source["end_line"]]
    level = {"Mortal": 1, "Foundation": 5, "Core Formation": 10, "Nascent Soul": 15,
             "Void": 21, "Heavenly Emperor": 31}[_realm(record)]
    for line in lines:
        if match := re.match(r"\*\*Prerequisites?:\*\*.*?\bCL (\d+)", line):
            return max(level, int(match[1]))
    return level


@lru_cache(maxsize=None)
def _realms(path: str) -> list[tuple[int, str]]:
    """Where each realm's talents begin in an Aspect's chapter: (line, realm), the last first."""
    lines = _chapter(path)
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
    if not keys or (calls := mechanics[keys[0]]["pick_of"]) not in ids:  # a version of the Aspect may do without it
        return ids, mechanics
    aspects = [f"tianxia.aspect.{name}" for name in mechanics[calls]["picked"].split("+")]
    needs = [*_listed(mechanics[calls]["activation"].get("needs")),
             *(state for key in ids for state in mechanics.get(key, {}).get("expression_needs", ()))]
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
            changed[calls]["activation"] = {**changed[calls]["activation"], "requires_state": "expression", "needs": needs}
        for ability, record in mechanics.items() if realm else ():
            if record.get("aspect_id") not in aspects or not _button_of_its_own(record, "base_ability" if realm == "base" else "talent") or _realm(record) != realm:
                continue
            state = f"expression_{len(added)}"
            copied = {**copy.deepcopy(record), "name": f"{record['name']} (spirit)", "granted_with": None, "effects": copy.deepcopy(record.get("effects") or [])}
            copied["activation"].update(economy="bonus_action" if realm == "base" else "action", requires_state=state, needs=needs)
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
        if isinstance(node, dict) and node.get("realms") and calls in node.get("of", []):
            return {**node, "of": [*node["of"], *(key for key, record in added.items() if _realm(record) in node["realms"])]}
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
        from .typed_numbers import cost
        imprint = mechanics[key]["imprint"]
        rotating = isinstance(imprint, dict)
        menu: dict[str, list[dict[str, Any]]] = {}
        for talent, record in list(mechanics.items()):
            if talent in ids or "::" in talent or record.get("aspect_id") not in known or not (_button_of_its_own(record) or rotating and _button_of_its_own(record, "base_ability")):
                continue
            if rotating and (_realm(record) not in imprint["realms"] or record.get("cost") and cost(record, "cp") not in range(imprint["max_cp"] + 1)):
                continue
            state = f"imprint_{len(added)}"
            spent = [] if rotating else [{"type": "remove_condition", "applies_to": "self", "condition": "state." + state}, *imprint]
            copied = held_record(record, {}) if rotating else {**copy.deepcopy(record), "name": f"{record['name']} (imprinted)", "use_limit": None, "granted_with": None}
            copied["activation"]["requires_state"] = state
            if copied.get("options"):
                copied["options"] = [{**option, "effects": [*spent, *(option.get("effects") or [])]} for option in copied["options"]]
            copied["effects"] = [*spent, *(copied.get("effects") or [])]
            added.append(f"{key}::{talent}")
            mechanics[added[-1]] = copied
            menu.setdefault(record["aspect_id"].rpartition(".")[2].replace("_", " ").title(), []).append(
                {"label": record["name"], "effects": [{"type": "state", "name": state, "applies_to": "self", "duration": "until_start_of_your_next_turn" if rotating else "until_removed",
                                                        "label": record["name"] if rotating else f"Imprinted: {record['name']}"}]})
        pick = {"type": "choose_effects", "applies_to": "self", "count": 1}
        choice = {**pick, "name": imprint["name"] if rotating else "Imprint: which Aspect", "options": []}
        for aspect, options in sorted(menu.items()):
            lesson = {**pick, "name": f"{aspect}: which talent" if rotating else "Imprint: which talent", "options": options}
            option = {"label": aspect, "effects": [lesson]}
            if rotating:
                option["while"] = f"kept {aspect.lower().replace(' ', '_')} {imprint['pool']}"
                lesson["learn"] = 2
            choice["options"].append(option)
        event = {"type": "on_event", "event": "initiative", "by": "self", "effects": [choice]}
        if rotating:
            event.update(event="own_turn_start", **{"while": imprint["while"]})
        mechanics[key] = {**mechanics[key], "effects": [*(mechanics[key].get("effects") or []), event]}
    return [*ids, *added], mechanics


def chosen_loan(ctx, row):
    """Choose one compiled talent for the lifetime of a condition this user gave the bearer."""
    from .save_context import pick
    owner, ally, engine = ctx.actor, ctx.target, ctx.engine
    known = {r['feature_id']: r['name'] for r in [*engine.typed_passive_rows.get(owner.entity_id, ()), *engine.typed_reaction_rows.get(owner.entity_id, ())]
             if r.get('feature_id') in row['of']}
    for held in ally.conditions.values():
        if held.source_actor_id == owner.entity_id and held.condition_id == 'condition:typed.' + row['condition'] and not held.data.get('loan'):
            choice = pick(engine, owner, 'chosen_loan', ctx.action.display_name, list(known), labels=known, subject=ally, optional=False) if known else []
            loan = {**row, 'feature': next(iter(choice), None)}
            engine._update_condition_data(ally, held, {**held.data, 'loan': loan}, ctx.source)
            return


def loans(engine, actor):
    for held in actor.conditions.values():
        if terms := held.data.get('loan'):
            owner = engine.state.actors[held.source_actor_id]
            if not terms.get('within_ft') or engine._distance_actor_to_actor(owner, actor) <= terms['within_ft']:
                yield owner, terms


def shared_mark(engine, actor, target, mark):
    from .typed_executor import bears_mark
    return bears_mark(target, actor.entity_id, mark) or any(t.get('share_mark') == mark and bears_mark(target, owner.entity_id, mark) for owner, t in loans(engine, actor))


def loan_rows(engine, actor):
    for owner, terms in loans(engine, actor):
        for row in [*engine.typed_passive_rows.get(owner.entity_id, ()), *engine.typed_reaction_rows.get(owner.entity_id, ())]:
            if row.get('feature_id') == terms['feature']:
                yield row


def name_family(ctx, row):
    """Bind one distinct wielded family to each selected recipient's mark."""
    from .event_filters import weapons_in_hand
    from .save_context import pick
    from .typed_executor import mark_condition_id, run_effects
    for bearer in ctx.targets:
        ctx = ctx.on_hit_context(bearer)
        named = ctx.damage_cache.setdefault('_families', [])
        options = {a.parameters['typed']['weapon']['weapon_family'] for a in weapons_in_hand(ctx.engine, ctx.target)}
        if choices := sorted(options.difference(named)):
            family, = pick(ctx.engine, ctx.target, 'family', ctx.action.display_name, choices, subject=ctx.target, optional=False)
            named.append(family)
            run_effects(ctx, [row['grant']])
            for mark in ctx.target.conditions.values():
                if mark.condition_id == mark_condition_id(row['grant']['mark'], ctx.actor.entity_id):
                    ctx.engine._update_condition_data(ctx.target, mark, {**mark.data, 'family': family}, ctx.source)
