"""Taking, choosing and spending a pulse from one failed save."""

from dataclasses import replace

from .path_numbers import _rows
from .save_context import pick
from .turn_uses import current_turn_key
from .event_filters import _in_state
from .typed_executor import run_effects, active, CP_POOLS


def spare(engine, target, source, intent):
    """Decide at zero HP, while the ordinary life-state rule can still leave the creature unconscious."""
    from .creature_types import matches
    if not intent:
        return False
    actor = engine.state.actors[intent.actor_id]
    for rule in _rows(engine, actor, "spare_on_zero"):
        if not source.split("#")[0].endswith(tuple(rule["of"])) or actor.team_id == target.team_id or not matches(target, ["living"]):
            continue
        if actor.turn_flags.get("spared") != current_turn_key(engine) and pick(engine, actor, "spare", rule["name"],
                [rule["name"]], subject=target, intent=intent):
            actor.turn_flags["spared"] = current_turn_key(engine)
            actor.turn_flags["forgo"] = target.entity_id
            return True
    return False


def leave(ctx, who):
    from .stealth import can_hide
    rule, = _rows(ctx.engine, ctx.actor, "spare_on_zero")
    target = ctx.engine.state.actors[who]
    hide = can_hide(ctx.engine, ctx.actor) and pick(ctx.engine, ctx.actor, "leave", rule["name"], ["Move", "Hide"],
            subject=target, intent=ctx.intent, optional=False) == ["Hide"]
    run_effects(replace(ctx, target=target, targets=[target]), rule["hide" if hide else "effects"])


def augment(ctx, target, branch):
    pool = "resource:core.chakra"
    for rule in _rows(ctx.engine, ctx.actor, "augment_save"):
        if ctx.damage_cache.get("augmented") or ctx.actor.resources[pool] < rule["cp"] or not _in_state(ctx.engine, ctx.actor, target, rule["when"]):
            continue
        if pick(ctx.engine, ctx.actor, "augment", rule["name"], [rule["name"]], subject=target, intent=ctx.intent):
            ctx.engine._spend_resource(ctx.actor, pool, rule["cp"], ctx.source)
            ctx.damage_cache["augmented"] = target.entity_id
            return [*branch, {"type": "damage", "applies_to": "target", "dice": {"count": rule["more"], "sides": 8},
                              "damage_types": next(r["damage_types"] for r in branch if r["type"] == "damage")}, *rule["effects"]]
    return branch


def catch_pulse(ctx, row):
    """Remember the pre-damage source, including a creature that will fall to this damage."""
    engine, actor, target = ctx.engine, ctx.actor, ctx.target
    if actor.turn_flags.get("took_pulse") == current_turn_key(engine) or not _in_state(engine, actor, target, "living enemy"):
        return
    if _rows(engine, actor, "bloodied_only") and target.current_hp * 2 > target.maximum_hp:
        return
    ctx.damage_cache.setdefault("sources", {})[target.entity_id] = target.display_name


def _pulse_options(ctx, feed):
    from .typed_reactions import can_react
    from .effect_kinds import _weapon_targets
    engine, actor, target = ctx.engine, ctx.actor, ctx.target
    pb = ctx.numbers["pb"]
    choices = {}
    if actor.current_hp > pb:
        choices = {item["label"]: {**item, "hp": pb} for item in feed["options"]}
        if (actor.turn_flags.get("once_per_round:stolen") != engine.state.round_number and target.reaction_available
                and can_react(engine, target) and _weapon_targets(engine, actor, None, unarmed="too")):
            attack = feed["attack_label"]
            choices[attack] = {"hp": pb, "attack": True, "effects": []}
            if actor.current_hp > 2 * pb:
                choices.update({attack + " + " + item["label"]: {**item, "attack": True, "hp": 2 * pb} for item in feed["options"]})
    for option in _rows(engine, actor, "pulse_choice"):
        price = 1 if option.get("bitter") else pb + option.get("hp", 0)
        if (price >= actor.current_hp and not option.get("bitter")) or actor.resources.get("resource:core.chakra", 0) < option.get("cp", 0):
            continue
        if option.get("once") and actor.turn_flags.get("once_per_round:scene." + option["feature_id"]):
            continue
        choices[option["name"]] = {**option, "hp": price}
    choices[feed["bitter_label"]] = {"hp": 2 * pb, "bitter": True, "effects": []}
    return choices


def resolve_pulse(ctx, row):
    engine, actor = ctx.engine, ctx.actor
    from .gate2_engine import lose_hp
    sources = ctx.damage_cache.pop("sources", {})
    if row.get("draw") and (spared := actor.turn_flags.pop("forgo", None)):
        return leave(ctx, spared)
    if not sources or actor.turn_flags.get("took_pulse") == current_turn_key(engine):
        return
    chosen = pick(engine, actor, "source", ctx.action.display_name, list(sources), labels=sources, subject=actor,
                  optional=bool(row.get("optional")), choose="Choose the source.", intent=ctx.intent) if len(sources) > 1 or row.get("optional") else list(sources)
    if not chosen:
        return
    target = engine.state.actors[chosen[0]]
    ctx = replace(ctx, target=target, targets=[target])
    feed, = _rows(engine, actor, "pulse_feed")
    actor.turn_flags["took_pulse"] = current_turn_key(engine)
    run_effects(replace(ctx, effect_source=feed["feature_id"]), feed["taken"])
    run_effects(ctx, row.get("before", []))
    if row.get("draw") and _exposed(engine, actor, target):
        for opening in _rows(engine, actor, "pulse_opening"):
            run_effects(ctx, opening["effects"])
    options = _pulse_options(ctx, feed)
    key, = pick(engine, actor, "pulse", feed["name"], list(options), subject=target, optional=False, intent=ctx.intent,
                labels={k: f"{k} ({v['hp']} HP, {v.get('cp', 0)} CP)" for k, v in options.items()})
    use = options[key]
    if use.get("once"):
        actor.turn_flags["once_per_round:scene." + use["feature_id"]] = True
    if use.get("cp"):
        engine._spend_resource(actor, "resource:core.chakra", use["cp"], ctx.source)
    if use["hp"]:
        lose_hp(engine, actor, use["hp"], ctx.source, tests_concentration=False)
        if not actor.current_hp:
            engine._defeat(actor, ctx.source)
            engine._check_victory()
            return
        if key == feed["bitter_label"]:
            from .typed_reactions import on_amount
            on_amount(engine, dict(kind="hp_paid", actor=actor, subject=actor, amount=use["hp"], source_id=feed["feature_id"]))
    if use.get("bitter"):
        run_effects(ctx, use["effects"])
    else:
        _spend_pulse(ctx, row, use, feed, set(sources) - {target.entity_id} if row.get("spread") else set())
    before = len(engine.events)
    run_effects(ctx, row.get("finish", []))
    if row.get("drag") and not use.get("bitter"):
        from .movement_history import willing_route
        route = [step for e in engine.events[before:] if e.actor_id == actor.entity_id and e.event_type == "MOVEMENT_COMMITTED"
                 and not e.payload.get("forced") and not e.payload.get("teleport")
                 for step in willing_route(e.payload)]
        if len(route) > 1:
            drag(ctx, row, sources, route)


def _spend_pulse(ctx, row, use, feed, others):
    from .typed_reactions import spend_reaction
    engine, actor, target = ctx.engine, ctx.actor, ctx.target
    if use.get("attack"):
        actor.turn_flags["once_per_round:stolen"] = engine.state.round_number
        spend_reaction(engine, target, {"feature_id": ctx.source, "name": feed["name"]})
        ctx.rider(f"{actor.display_name} spent {target.display_name}'s Reaction to make an immediate attack.")
    if ctx.damage_cache.get("augmented") == target.entity_id and target.temporary_hp and pick(
            engine, actor, "strip", ctx.action.display_name, ["Take Temporary HP"], subject=target, intent=ctx.intent):
        _strip(ctx, 2 * ctx.numbers["pb"], False)
    for rider in _rows(engine, actor, "pulse_rider"):
        if rider.get("requires") and not _in_state(engine, actor, actor, rider["requires"]):
            continue
        if rider.get("transfer"):
            transfer_condition(ctx, rider, others)
        run_effects(ctx, rider["effects"])
    effects = use["effects"]
    if use.get("wheel") and use["wheel"] in feed["foundation"] and (bonus := _rows(engine, actor, "foundation_bonus")):
        first = effects[0]
        from .target_knowledge import located
        if pick(engine, actor, "foundation_bonus", feed["name"], [bonus[0]["label"]], subject=target,
                intent=ctx.intent, automatic=not located(engine, actor, target)):
            run_effects(ctx, bonus[0]["instead"])
        elif first["type"] == "temp_hp":
            effects = [{**first, "flat": ctx.numbers["pb"]}, *effects[1:]]
        elif first.get("recipient"):
            grant, *rest = first["effects"]
            effects = [{**first, "effects": [{**grant, "self_bonus": ctx.numbers["pb"]}, *rest]}]
        else:
            run_effects(ctx, bonus[0]["effects"])
    if use.get("spread") and len(effects) > 1:
        ctx.damage_cache["source_target"] = target.entity_id
    bought = replace(ctx, effect_source=use.get("feature_id", feed["feature_id"]))  # the same theft twice renews, whatever caught the pulse
    run_effects(bought, effects)
    if others and use.get("spread"):
        _share_loss(bought, others, [effect for effect in effects if effect["type"] != "extra_targets"])
    run_effects(ctx, row.get("after", []))
    if use.get("attack"):
        run_effects(ctx, [feed["strike"]])


def _share_loss(ctx, others, effects):
    if pick(ctx.engine, ctx.actor, "spread", ctx.action.display_name, ["Affect the other failed saves"],
            subject=ctx.target, intent=ctx.intent):
        for key in sorted(others):
            target = ctx.engine.state.actors[key]
            run_effects(replace(ctx, target=target, targets=[target]), [{**effect, "copy_loss": True} for effect in effects])


def _exposed(engine, actor, target):
    if _in_state(engine, actor, target, "frightened"):
        return True
    for event in reversed(engine.events):
        if event.event_type == "TURN_ENDED" and event.actor_id == actor.entity_id:
            break
        if event.event_type == "DAMAGE_COMMITTED" and event.actor_id == target.entity_id and actor.entity_id in event.target_ids:
            return True
    return False


def transfer_speed(ctx, row):
    taken = sum(m.value for m in ctx.target.modifiers.values() if m.target_field == "speed_ft" and m.source_definition_id == ctx.source)
    amount = min(row["feet"], ctx.engine._effective_speed(ctx.target) - taken)
    if amount:
        loss = {"type": "speed", "applies_to": "target", "amount": -amount, "duration": row["duration"]}
        run_effects(ctx, [loss])
        if not row.get("copy_loss"):
            run_effects(ctx, [{**loss, "applies_to": "self", "amount": amount},
                        {"type": "rider_step", "applies_to": "self", "now": True, "no_oa_from_target": True, "distance_ft": amount}])


def borrow_die(ctx, row):
    from .typed_executor import _spent_hit_dice, run_effects
    amount = _spent_hit_dice(ctx, {"hit_dice": 1}, ctx.target, "HIT_DIE")
    if amount:
        run_effects(ctx, [{"type": "save_bonus", "applies_to": who, "flat": delta, "first": True, "duration": row["duration"]}
                          for who, delta in [("target", -amount), ("self", amount)]])


def transfer_pool(ctx, row):
    engine, actor, target = ctx.engine, ctx.actor, ctx.target
    pool = "resource:core.chakra"
    wanted = min(actor.resource_maximums[pool] - actor.resources[pool], ctx.formula("pb") if row["amount"] == "pb" else row["amount"])
    held = [k for k in CP_POOLS if target.resources.get(k) and (row.get("marrow") or k in engine._event_told["spent"])]
    amount = 0
    if held and (wanted or not row.get("marrow")):
        key, = pick(engine, actor, "pool", ctx.action.display_name, held, subject=target, optional=False, intent=ctx.intent)
        amount = min(wanted if row.get("marrow") else row["amount"], target.resources[key])
        if row.get("marrow") and amount > 1:
            take, = pick(engine, actor, "take", ctx.action.display_name, [str(n) for n in range(amount, -1, -1)],
                         subject=target, optional=False, intent=ctx.intent)
            amount = int(take)
        engine._spend_resource(target, key, amount, ctx.source)
    if row.get("marrow") and amount < wanted and pick(engine, actor, "marrow", ctx.action.display_name,
            ["Become Dazed to regain the balance"], subject=actor, intent=ctx.intent):
        run_effects(ctx, row["marrow"])
        amount = wanted
    if amount and wanted:
        engine._gain_resource(actor, pool, min(wanted, amount), ctx.source)


def _strip(ctx, maximum, all_temp):
    from .typed_executor import block_strip_temp_hp
    actual = min(maximum, ctx.target.temporary_hp)
    block_strip_temp_hp(ctx, {"applies_to": "target", **({} if all_temp else {"formula": "double_pb"})})
    if actual:
        ctx.engine._grant_temp_hp(ctx.actor, actual, ctx.source, ctx.actor.entity_id)


def intercept_gain(ctx, row):
    engine, actor = ctx.engine, ctx.actor
    from .gate2_engine import lose_hp
    event = engine._event_told
    if event["kind"] not in ("healed", "temp_hp_gained"):
        return
    for rider in _rows(engine, actor, "intercept_gain"):
        if actor.resources["resource:core.chakra"] >= rider["cp"] and pick(engine, actor, "intercept", rider["name"],
                [rider["name"]], subject=ctx.target, intent=ctx.intent):
            engine._spend_resource(actor, "resource:core.chakra", rider["cp"], ctx.source)
            maximum = 2 * ctx.numbers["cl"]
            if event["kind"] == "temp_hp_gained":
                _strip(ctx, maximum, True)
            else:
                taken = lose_hp(engine, ctx.target, min(maximum, event["amount"]), ctx.source)
                engine._grant_temp_hp(actor, taken, ctx.source, actor.entity_id)

def transfer_condition(ctx, rule, others):
    engine, actor = ctx.engine, ctx.actor
    marker = active(engine, actor, rule["requires"])
    held = next((c for c in actor.conditions.values() if c.source_definition_id == marker.source_definition_id and
                 c.condition_id == "condition:typed." + rule["transfer"]), None)
    if not held:
        return
    engine._remove_condition_instance(actor, held.instance_id, ctx.source)
    recipients = [ctx.target]
    if others and rule.get("spread") and pick(engine, actor, "spread", ctx.action.display_name,
            ["Affect the other failed saves"], subject=ctx.target, intent=ctx.intent):
        recipients.extend(engine.state.actors[k] for k in sorted(others))
    for target in recipients:
        run_effects(replace(ctx, target=target, targets=[target]), rule["passes"])


def other_end(ctx, row):
    held = active(ctx.engine, ctx.actor, row["state"])
    source = ctx.engine.state.actors[held.data["other_end"]]
    if source.active and ctx.engine._distance_actor_to_actor(ctx.actor, source) <= row["range_ft"]:
        run_effects(replace(ctx, target=source, targets=[source]), row["effects"])


def help_source(ctx, row):
    from .save_context import help_advantage
    source = ctx.engine.state.actors[ctx.damage_cache["source_target"]]
    if pick(ctx.engine, ctx.target, "help", ctx.action.display_name, ["Help against " + source.display_name],
            subject=source, intent=ctx.intent):
        help_advantage(replace(ctx, actor=ctx.target, target=source, targets=[source]), row)


def drag(ctx, row, sources, route):
    from .movement_paths import forced_steps
    engine, actor = ctx.engine, ctx.actor
    held = [key for key in sources if any(c.source_definition_id == ctx.source and c.condition_id == "condition:typed." + row["drag"]
                                          for c in engine.state.actors[key].conditions.values())]
    if not held:
        return
    choice = pick(engine, actor, "drag", ctx.action.display_name, held, labels=sources, subject=actor, intent=ctx.intent,
                  maximum=len(held), preferred=held)
    start = route[0]
    # Move the leading creatures first so the ones behind can follow through vacated squares.
    dx, dy = route[1].x - start.x, route[1].y - start.y
    def ahead(key):
        pos = engine.state.actors[key].position
        return pos.x * dx + pos.y * dy
    for key in sorted(choice, key=ahead, reverse=True):
        target = engine.state.actors[key]
        steps = [target.position.model_copy(update={"x": target.position.x + cell.x - start.x, "y": target.position.y + cell.y - start.y})
                 for cell in route[1:]]
        forced_steps(engine, target, steps, ctx.source, ctx.intent, len(steps), source_actor_id=actor.entity_id)
