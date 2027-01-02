"""A Move's place in a circuit belongs to its user, across actions and answers."""
from copy import deepcopy
from dataclasses import replace

from .save_context import pick, pick_creature
from .creature_types import matches
from .control_modes import ai_controlled
from .target_knowledge import can_see
from .read_queries import shared_query

LAST = "once_per_round:last_move"
CREDIT = "once_per_round:free_form"


def form_values(cl, pb):
    n = 1 + (cl >= 5) + (cl >= 10) + (cl >= 15) + (cl >= 21)
    return {"$cl": cl, "$pb": pb, "$N": n, "$extra": n + 1, "$step": n * 5, "$double_step": n * 10,
            "$protect": pb + n, "$shield": cl if cl >= 21 else 10 if cl >= 17 else 5,
            "$guard": n * (2 if cl >= 36 else 1), "$force": 3 if cl >= 17 else 2,
            "$dice": 1 + min(4, cl // 5)}


def rank_values(rank):
    """What a call of this rank prints, rank 1 being 1."""
    return {"$rank": rank, "$reach": rank * 10, "$length": rank * 5, "$less": rank - 1, "$twice": 2 * (rank - 1), "$distance": 20 * (rank - 1)}


def gun_values(level):
    """What a keeper's own features print at this Gun level."""
    claw = next((dice for low, dice in ((15, "2d10"), (10, "2d8"), (5, "1d10"), (3, "1d8")) if level >= low), None)
    return {"$cloud": 20 if level >= 14 else 10, "$claw": claw, "$shell": 3 * level, "$cloud_dice": min(4, 1 + level // 5)}


def read_values(cl, pb):
    """For an ability read without a fighter's own Wheels or Gun: the owner's level stands in for all of them."""
    values = form_values(cl, pb)
    return {**values, **rank_values(min(4, values["$N"])), **gun_values(cl)}


def fill_form(value, values):
    if isinstance(value, dict):
        if "by_rank" in value:
            return value["by_rank"][values["$rank"] - 1]
        return {k: fill_form(v, values) for k, v in value.items()}
    if isinstance(value, list):
        return [fill_form(v, values) for v in value]
    return deepcopy(values[value]) if value in values else value


def rules(engine, actor):
    return shared_query(engine, ("circuit", actor.entity_id), lambda: next(
        (row for row in engine.typed_passive_rows.get(actor.entity_id, ()) if row["block"] == "circuit"), None))


def status(rule, flags, turn):
    """The coin stays put across rounds. Move and direction uses expire."""
    return {"last": flags.get(LAST), "credit": rule["moves"].get(flags.get(CREDIT)),
            "used": [wheel for source, wheel in rule["moves"].items() if flags.get("once_per_round:typed." + source) == turn],
            "directions": [name for name in ("Rising", "Falling") if flags.get("once_per_round:" + name) == turn]}


def compile_circuit(index, ranks, ids, mechanics, numbers):
    """Bind the printed order once, independently of the order in which Wheels opened."""
    moves = {row["move"]: name for name, row in index.items() if name in ranks["open"]}
    grants = {k: v for key in ids for k, v in mechanics.get(key, {}).get("circuit", {}).items()}
    if blood := grants.get("blood"):
        source = next(key for key in ids if "blood" in mechanics.get(key, {}).get("circuit", {}))
        blood.update(source=source, path=mechanics[source]["path_id"], state="condition:typed.state." + source.split(".")[-1])
    if "ally_shield" in grants:
        grants["ally_shield_source"] = next(key for key in ids if "ally_shield" in mechanics.get(key, {}).get("circuit", {}))
    for cl, gifts in grants.pop("levels", {}).items():
        if numbers["cl"] >= int(cl):
            grants.update(gifts)
    if not moves or "rise" not in grants:
        return
    if "fall" in grants:
        from .factory_compiler import _DAMAGE_TYPES
        for effect in grants["fall"]:
            if effect.get("damage_types") == ["all"]:
                effect["damage_types"] = list(_DAMAGE_TYPES)
    if "hit_dice" in grants and "hit" in grants:
        grants["hit"].update(dice=grants["hit_dice"], damage_bonus_group=grants["hit_group"])
    if grants.get("waive"):
        grant = next(key for key in ids if mechanics[key].get("circuit", {}).get("waive"))
        mechanics[grant]["free_moves"] = list(moves)
    for source, name in moves.items():
        deep = index[name]["deepened"]
        if deep in ids:
            deepen(mechanics[source], mechanics[deep].get("circuit", {}))
    return {"block": "circuit", "feature_id": next(key for key in ids if mechanics.get(key, {}).get("circuit")),
            "moves": moves, "order": list(moves.values()), "center": ranks["center"], "primary": ranks["open"][0], "numbers": numbers, **grants}


def burning(engine, actor):
    if 0 < actor.current_hp * 2 <= actor.maximum_hp:
        return (rules(engine, actor) or {}).get("blood")


def unsheltered(engine, actor, source, giver):
    blood = giver == actor.entity_id and burning(engine, actor)
    if blood:
        action = engine.action_catalog.get(source)
        feature = action.parameters.get("typed", {}).get("source", source) if action else source
        return feature.startswith(blood["path"] + ".")


def sync(engine, actor):
    """The visible state follows actual HP, including loss paid outside damage resolution."""
    from .temp_hp_terms import held_grant, lose
    blood = (rules(engine, actor) or {}).get("blood")
    if not blood:
        return
    state, source = blood["state"], blood["source"]
    if engine._has_condition(actor, state):
        if not burning(engine, actor):
            engine._remove_condition(actor, state, source)
    elif burning(engine, actor):
        grant = actor.temporary_hp and held_grant(engine.events, actor.entity_id)
        if grant and unsheltered(engine, actor, grant[0], engine.events[grant[2] - 1].actor_id):
            lose(engine, actor, source, actor.entity_id, blood["name"])
        engine._apply_condition(actor, state, source, actor.entity_id, expires_on=None,
                                unavoidable=True, data={"name": blood["name"], "hp_state": True})


def heat(ctx, subject, kind, *, strike=None, melee=False):
    """Add to the confirmed hit or the Move's roll before its save divisor."""
    from .typed_executor import _roll
    actor, engine = ctx.actor, ctx.engine
    blood = burning(engine, actor)
    if not blood or actor is subject:
        return 0
    flag = "typed_once_turn:" + blood["source"]
    if actor.turn_flags.get(flag):
        return 0
    moves = rules(engine, actor)["moves"]
    if not (melee or ctx.typed.get("source") in moves or ctx.typed.get("source") == blood["strike"] or
            strike and any(source in moves for source, _ in strike.get("component_sources", ()))):
        return 0
    actor.turn_flags[flag] = True
    amount = _roll(replace(ctx, effect_source=blood["source"]), ctx.dice(blood["dice"]), "DAMAGE",
                   critical=ctx.critical_hit, damage_label=blood["name"])
    if strike is None:
        return amount
    strike.setdefault("damage_components", []).append((amount, kind))
    strike.setdefault("component_sources", []).append((blood["source"], {}))


def prices(engine, actor, source, costs):
    """Move prices after waivers. The last HP is never available."""
    from .typed_reactions import _holds
    blood = costs and burning(engine, actor)
    if not blood or source not in rules(engine, actor)["moves"] or actor.turn_flags.get(CREDIT) == source:
        return
    (pool, points), = costs
    hp = points * blood["hp_each"]
    if not hp or hp >= actor.current_hp or ai_controlled(engine, actor) and (actor.current_hp - hp) * 5 < actor.maximum_hp:
        return
    return {**({"points": f"{points} CP"} if _holds(engine, actor, pool, points) else {}), "blood": f"{hp} HP"}


def payment(engine, actor, name, options, *, attack=False):
    if len(options) == 1:
        return next(iter(options))
    if ai_controlled(engine, actor):
        return "blood" if attack or "points" not in options else "points"
    choice = pick(engine, actor, "move_price", name, list(options), labels=options, subject=actor,
                  optional=False, prompt=f"{name} — how will you pay?",
                  prompt_context={"cost": " or ".join(options.values())})
    return choice[0] if choice else None


def pay_hp(engine, actor, source, points):
    from .gate2_engine import lose_hp
    from .typed_reactions import on_amount
    blood = burning(engine, actor)
    amount = lose_hp(engine, actor, points * blood["hp_each"], source + ".hp_cost", floor=1)
    on_amount(engine, {"kind": "hp_paid", "actor": actor, "subject": actor, "amount": amount, "source_id": blood["source"]})


def fund(engine, actor, action, spend):
    from .cost_reductions import quote, cut_used
    source = action.source_definition_id
    costs, used = quote(engine, actor, source, action.costs)
    options = prices(engine, actor, action.parameters["typed"]["move_source"], costs)
    if options:
        if not spend:
            return True
        if payment(engine, actor, action.display_name, options, attack=action.parameters.get("expected_damage", 0) > 0) == "blood":
            from .technique_interception import frame
            frame(engine, actor.entity_id, source)["paid_hp"] = True
            pay_hp(engine, actor, source, costs[0][1])
            for key, points in used:
                cut_used(engine, actor, key, points, source)
            return True


def deepen(row, gifts):
    if feet := gifts.get("gather_ft"):
        solo, pair = row["options"]
        pair["range"]["feet"] = feet
        for form in (solo, pair):
            form["effects"][0].update(gifts)
    if feet := gifts.get("reach_ft"):
        strike, vent = row["effects"][0], row["answers"][0]["effects"]
        strike["reach_ft"] = feet
        push, leap, _ = vent[1]["options"]
        for effect in (strike["on_hit"][1], push["effects"][0]):
            effect["follow_step"] = {"now": True, "no_oa": True, "closer": True, "toward": "target"}
        leap["effects"][0]["leap_ft"] = feet
        strike["on_hit"].insert(1, gifts["burn"])
        vent.insert(1, gifts["burn"])
    if gifts.get("ally_shield"):
        row["effects"][1]["ally_shield"] = gifts["ally_shield"]
        row["effects"].insert(0, gifts["revive"])
    if gifts.get("stop"):
        shout = row["options"][1]
        shout["effects"][0]["on_fail"][1]["rule"]["speed_zero"] = True
        row["answers"] = [{**shout, "activation": gifts["stop"]}]
    if gifts.get("watch"):
        for form in row["options"]:
            form["effects"][0]["next_attack"]["watch"] = True
    if gifts.get("spare"):
        row["blocks"][0]["spare"] = True
        row["effects"][0]["roll_target"]["spare"] = True


def _context(engine, actor, action, target):
    from .typed_executor import Context
    return Context(engine, actor, action, engine._active_intent, dict(action.parameters["typed"]), [target], target)


def _target(ctx, key, people):
    choices = {one.entity_id: one.display_name for one in people}
    if not choices:
        return
    answer = pick(ctx.engine, ctx.actor, key, ctx.action.display_name, list(choices), labels=choices,
                  subject=ctx.actor, prompt=key)
    if answer:
        return ctx.engine.state.actors[answer[0]]


def _action(engine, actor, source):
    return next(a for key in actor.action_ids if (a := engine.action_catalog[key]).parameters.get("typed", {}).get("source") == source
                and not a.parameters.get("free_use"))


def wheel_use(ctx, row):
    position, order = row["position"], row["order"]
    last = ctx.actor.turn_flags.get(LAST)
    wheels = {"lowest": order[:1], "middle": order[1:-1], "end": order[:1] + order[-1:], "any": order,
              "above": order[order.index(last) + 1:] if last in order else order}.get(position, [position])  # "above": higher than the last one used
    victim = ctx.typed["protects"] if row.get("companion") else None
    paid = None if position in ("middle", "end") else bool(victim)
    if grant(ctx.engine, ctx.actor, wheels, ctx.action.display_name, paid=paid, victim=victim,
             extra=bool(row.get("extra")), pay=row.get("pay")) and row.get("then"):
        from .typed_executor import run_effects
        run_effects(ctx, row["then"])


def barred(actor, wheel=None):
    """Whether something on it forbids it this Wheel's Move now, or any Wheel's ("second": it may use one on its turn, and no more)."""
    from .typed_executor import condition_rules
    return any((no := rule.get("no_wheel_moves")) and (no != "second" or actor.turn_flags.get("used_move")) or (closed := rule.get("closed_wheel")) and wheel in (None, closed)
               for rule in condition_rules(actor))


def nail_shut(ctx, row):
    """One open Wheel has no Move for the rest of the fight, and another's can be used twice a round."""
    from .typed_executor import run_effects
    engine, actor, order = ctx.engine, ctx.actor, row["order"]
    primary = rules(engine, actor)["primary"]

    def choose(wheels, preferred, prompt):
        return pick(engine, actor, "wheel", ctx.action.display_name, wheels, labels={w: w.replace("_", " ").title() for w in wheels},
                    subject=actor, optional=False, preferred=[preferred], prompt=prompt)[0]
    shut = choose(order, next(w for w in reversed(order) if w != primary), "Which Wheel do you nail shut?")
    rest = [w for w in order if w != shut]
    double = choose(rest, primary if primary in rest else rest[0], "Which Wheel's Move can you use twice a round?")
    run_effects(ctx, [{"type": "state", "applies_to": "self", "name": "one_wheel_shut", "label": "One Wheel is nailed shut", "duration": "until_end_of_scene",
                       "rule": {"closed_wheel": shut, "double_wheel": double}}])


def doubled(actor, wheel):
    from .typed_executor import condition_rules
    return any(rule.get("double_wheel") == wheel for rule in condition_rules(actor))


def buttons(engine, actor, wheels, paid, extra, pay, between):
    from .gate2_runtime_models import EconomyKind
    from .turn_uses import _available_grant
    for key in actor.action_ids:
        button = engine.action_catalog[key]
        form = button.parameters.get("typed") or {}
        if form.get("move") not in wheels:
            continue
        if between:
            offer = button.parameters.get("free_use")
            if (between == "bonus" and button.economy == EconomyKind.BONUS_ACTION
                    or between == "free" and offer and _available_grant(engine, actor, offer)):
                yield button
        elif button.economy == EconomyKind.BONUS_ACTION and (paid is None or form["paid_form"] == paid):
            form = {**form, "extra_use": extra}
            if not pay:
                form["numbers"] = {**form["numbers"], "_cp_cost": 0}
            yield button.model_copy(update={"economy": EconomyKind.NONE, "costs": button.costs if pay else (),
                    "parameters": {**button.parameters, "free_primary": True, "typed": form}})


def grant(engine, actor, wheels, name, *, paid=False, victim=None, extra=False, pay=False,
          between=False, prompt=None, complete=False):
    """Pick one legal form and target, then declare it through the ordinary action window."""
    from .gate2_runtime_models import ActionIntent
    from .turn_uses import candidate_allowed
    options, labels = {}, {}
    wheels = [wheel for wheel in wheels if not barred(actor, wheel)]
    for action in buttons(engine, actor, wheels, paid, extra, pay, between):
        for candidate in engine._action_candidates(actor, action):
            if candidate_allowed(engine, actor, candidate, action) is False:
                continue
            if victim and candidate.target_ids != (victim,):
                continue
            options[candidate.candidate_id] = action, candidate
            labels[candidate.candidate_id] = " — ".join([action.display_name, *(engine.state.actors[i].display_name for i in candidate.target_ids)])
    if not options:
        return False
    choice = list(options) if victim and not pay else pick(
        engine, actor, "between" if between else "move", name, list(options), labels=labels,
        subject=actor, prompt=prompt, automatic=not between or ai_controlled(engine, actor))
    if not choice:
        return False
    action, candidate = options[choice[0]]
    intent = ActionIntent(intent_id=f"move:{engine.state.event_sequence + 1}", actor_id=actor.entity_id,
                          decision_id=candidate.decision_id, candidate_id=candidate.candidate_id, state_version=engine.state.state_version,
                          target_ids=candidate.target_ids, destination=candidate.destination)
    stamp = "once_per_round:complete"
    if complete:
        actor.turn_flags[stamp] = engine.state.round_number
    played = engine._play_action(actor, action, candidate, intent)
    if complete and not played:
        del actor.turn_flags[stamp]
    return played


def _direction(ctx, rule, last, now, order):
    actor, engine = ctx.actor, ctx.engine
    if not last or len(order) == 1 or last == now and (now in rule["center"] or doubled(actor, now)):
        options = [word for word in ("Rising", "Falling") if _free(ctx, rule, word)]
        if len(options) > 1:
            return pick(engine, actor, "direction", ctx.action.display_name, options, subject=actor, optional=False,
                        prompt="Rise to step after the Move, or fall to protect someone first?")[0]
        return next(iter(options), None)
    if last != now:
        direction = "Rising" if order.index(last) < order.index(now) else "Falling"
        if _free(ctx, rule, direction):
            return direction


def _free(ctx, rule, direction):
    """Once a round each. ``rise_again``: while the blood burns a second Rising, for this many Hit Points. ``falls_only_burning``: no Falling before that."""
    actor, turn = ctx.actor, ctx.engine.state.round_number
    fresh, blood = actor.turn_flags.get("once_per_round:" + direction) != turn, burning(ctx.engine, actor)
    if direction == "Falling":
        return fresh and (blood or not rule.get("falls_only_burning"))
    return fresh or blood and actor.current_hp > rule.get("rise_again", actor.current_hp) and actor.turn_flags.get("once_per_round:Rising twice") != turn


def begin(ctx, source):
    engine, actor = ctx.engine, ctx.actor
    flags, turn = actor.turn_flags, engine.state.round_number
    if flags.get(CREDIT) == source and ctx.action.costs:
        del flags[CREDIT]
    rule = rules(engine, actor)
    if not ctx.typed.get("extra_use"):
        first = "once_per_round:first." + source
        again = rule and doubled(actor, rule["moves"][source]) and flags.get(first) != turn
        flags[first if again else "once_per_round:typed." + source] = turn
    if not rule:
        return
    order = rule["order"]
    now, last = rule["moves"][source], flags.get(LAST)
    direction = _direction(ctx, rule, last, now, order)
    flags[LAST] = now
    flags["used_move"] = True
    if rule.get("forged_type"):
        flags["next_forged_type"] = rule["forged_type"]
    flags["once_per_round:moved_since"] = actor.turns_started + (engine.state.current_actor_id != actor.entity_id)
    if direction:
        if flags.get("once_per_round:" + direction) == turn:
            from .gate2_engine import lose_hp
            flags["once_per_round:Rising twice"] = turn
            lose_hp(engine, actor, rule["rise_again"], ctx.source)
        flags["once_per_round:" + direction] = turn
    shield = rule.get("shield", 0) if last and last != now or now in rule["center"] else 0
    protect(ctx, rule, direction, shield)
    opposite = None
    if rule.get("shield") and last in (order[0], order[-1]) and now in order[1:-1]:
        opposite = order[-1] if last == order[0] else order[0]
    return rule, direction, opposite


def protect(ctx, rule, direction, shield):
    from .typed_executor import run_effects
    engine, actor = ctx.engine, ctx.actor
    sheltered = not burning(engine, actor)
    amount = shield = shield * sheltered
    if direction == "Falling" and rule.get("protect_all"):  # every ally near instead of one creature, and what else it gives each
        for friend in allies_in_order(engine, actor, rule["protect_ft"])[1:]:
            engine._grant_temp_hp(friend, rule["protect"], ctx.source, actor.entity_id)
            stand(ctx, friend)
            run_effects(replace(ctx, actor=friend, target=friend, targets=[friend]), rule["protect_all"])
    elif direction == "Falling":
        falling = rule["protect"]
        target = pick_creature(ctx, "protect", rule["protect_ft"], include_self=True, optional=False,
                               prompt=f"Falling: who gains {falling} temporary HP and can stand up?")
        if target is actor:
            amount += falling * sheltered
        else:
            engine._grant_temp_hp(target, falling, ctx.source, actor.entity_id)
        stand(ctx, target)
    if amount:
        engine._grant_temp_hp(actor, amount, ctx.source, actor.entity_id)
        if rule.get("territory"):
            share(ctx, rule, amount, direction)
    if shield and rule.get("on_shield"):
        effect, = rule["on_shield"]
        if direction == "Falling":
            hp, step = effect["effects"]
            effect = {**effect, "effects": [hp, *rule["falling_release"], step]}
        run_effects(ctx, [effect])
    if direction and rule.get("on_direction"):
        run_effects(replace(ctx, target=actor, targets=[actor]), rule["on_direction"])
    if direction == "Falling" and rule.get("on_falling"):
        run_effects(replace(ctx, target=actor, targets=[actor]), rule["on_falling"])


def stand(ctx, subject):
    from .typed_executor import run_effects
    if any(c.condition_id.endswith(".prone") for c in subject.conditions.values()):
        run_effects(replace(ctx, actor=subject, target=subject, targets=[subject]), [{"type": "stand_up", "applies_to": "self"}])


def finish(ctx, move):
    if not move:
        return
    from .typed_executor import run_effects
    rule, direction, opposite = move
    actor, engine = ctx.actor, ctx.engine
    if opposite and actor.turn_flags.get("once_per_round:complete") != engine.state.round_number:
        if grant(engine, actor, [opposite], ctx.action.display_name, complete=True) and rule.get("assist_ft"):
            assist(ctx, rule, opposite == rule["order"][-1])
    if direction == "Rising":
        run_effects(replace(ctx, target=actor, targets=[actor]), rule["rise"])
        if rule.get("strike"):
            run_effects(ctx, [rule["strike"]])
    if rule.get("read") and actor.turn_flags.get("once_per_round:read") != engine.state.round_number:
        action = _action(engine, actor, rule["read"])
        target = _target(ctx, action.display_name, [a for a in sorted(engine.state.actors.values(), key=lambda x: x.team_id == actor.team_id) if a.active and matches(a, ["living"])
                         and engine._distance_actor_to_actor(actor, a) <= action.range_ft and (actor is a or can_see(engine, actor, a))])
        if target:
            actor.turn_flags["once_per_round:read"] = engine.state.round_number
            reading = _context(engine, actor, action, target)
            run_effects(reading, action.parameters["typed"]["effects"])
            if not rule.get("deep_read") and 0 < target.current_hp * 2 <= target.maximum_hp:
                from .granted_movement import step
                step(reading, {"now": True, "distance_ft": 5, "toward": "target", "closer": True, "no_oa": True})


def answer(engine, actor, row, target):
    rule = rules(engine, actor)
    source = row["feature_id"]
    if rule and source in rule["moves"]:
        ctx = _context(engine, actor, _action(engine, actor, source), target)
        if actor.turn_flags.get(CREDIT) == source:
            del actor.turn_flags[CREDIT]
        return ctx, begin(ctx, source)
    return None, None


def protected(ctx, target, amount):
    stand(ctx, target)
    ctx.engine._grant_temp_hp(target, amount, rules(ctx.engine, ctx.actor)["ally_shield_source"], ctx.actor.entity_id)


def initiative(engine, actor):
    sync(engine, actor)
    rule = rules(engine, actor)
    if rule and rule.get("opening"):
        keep = rule.get("keep_credit")
        prompt = "Use your primary Move now and save the paid form's cost?" if keep else "Use your primary Move now or save the paid form's cost?"
        if not grant(engine, actor, [rule["primary"]], actor.display_name, prompt=prompt) or keep:
            actor.turn_flags[CREDIT] = next(key for key, wheel in rule["moves"].items() if wheel == rule["primary"])


def brace(engine, actor, protected, attacker, row):
    from .typed_reactions import _run_generic_effects
    ward = row["brace"]
    protected.turn_flags["brace"] = (engine._active_intent.intent_id, attacker.entity_id, ward["conditions"])
    near = min((actor, protected), key=lambda x: engine._distance_actor_to_actor(x, attacker))
    if engine._distance_actor_to_actor(near, attacker) <= ward["catch_ft"]:
        _run_generic_effects(engine, near, attacker, row, [
            {"type": "state", "applies_to": "target", "name": "caught", "duration": "until_start_of_your_next_turn",
             "rule": {"held_within_ft": ward["catch_ft"]}}])


def allies_in_order(engine, actor, feet):
    return [actor, *(a for key in engine.state.initiative_order if (a := engine.state.actors[key]) is not actor and a.active
                     and a.team_id == actor.team_id and engine._distance_actor_to_actor(actor, a) <= feet)]


def assist(ctx, rule, climb):
    from .typed_executor import run_effects
    engine, actor = ctx.engine, ctx.actor
    extended = "once_per_round:scene.extend"
    if rule.get("extend_ft") and not actor.turn_flags.get(extended) and pick(
            engine, actor, "extend", ctx.action.display_name, ["Everyone in range"], subject=actor):
        actor.turn_flags[extended] = True
        recipients = allies_in_order(engine, actor, rule["extend_ft"])
    else:
        ally = pick_creature(ctx, "assist", rule["assist_ft"])
        recipients = [ally] if ally else []
    for who in recipients:
        effects = rule["climb" if climb else "fall"]
        if not climb and actor in recipients:
            effects = [rule["end_one"], *effects]
        run_effects(replace(ctx, actor=who, target=who, targets=[who]), effects)


def melee_hit(engine, actor, target, critical):
    flags = actor.turn_flags
    if engine.state.current_actor_id != actor.entity_id or flags.get("once_per_round:moved_since") != actor.turns_started or flags.get("circuit_hit"):
        return
    rule = rules(engine, actor)
    if rule.get("hit"):
        from .typed_executor import run_effects
        flags["circuit_hit"] = True
        ctx = _context(engine, actor, _action(engine, actor, next(iter(rule["moves"]))), target)
        hit = rule["hit"]
        if feet := rule.get("trade_step_ft"):
            from .granted_movement import step
            allies = [a for a in engine.state.actors.values() if a.active and a is not actor and a.team_id == actor.team_id
                      and engine._distance_actor_to_actor(a, target) <= feet]
            move = {"now": True, "no_oa": True, "distance_ft": feet, "beside_target": "melee", "label": "Move into melee reach"}
            eligible = []
            for ally in allies:
                offer = {}
                step(replace(ctx, actor=ally), {**move, "offer": offer})
                if offer:
                    eligible.append(ally)
            if ally := _target(ctx, f"Give up one die for an ally to move up to {feet} feet into melee reach?", eligible):
                hit = {**hit, "dice": {**hit["dice"], "count": hit["dice"]["count"] - 1}}
                step(replace(ctx, actor=ally), move)
        run_effects(replace(ctx, critical_hit=critical), [hit, *rule.get("splash", []), *rule.get("after_hit", [])])


def watch(engine, mover):
    from .typed_executor import run_effects, context
    from .typed_reactions import can_react
    for held in list(mover.conditions.values()):
        shot = held.data.get("next_attack", {})
        if shot.get("watch"):
            watchers = [engine.state.actors[shot["shooter"]]]
        elif held.data.get("rule", {}).pop("watch_team", False):
            team = engine.state.actors[held.source_actor_id].team_id
            watchers = [a for a in engine.state.actors.values() if a.team_id == team]
        else:
            continue
        for shooter in watchers:
            if shooter.active and can_react(engine, shooter):
                ctx = context(engine, shooter, held.source_definition_id, [mover])
                run_effects(replace(ctx, intent=engine._active_intent), [{"type": "granted_weapon_attack", "unarmed": "too",
                           "at": "target", "optional": True, "spends": "reaction"}])


def shared_saves(engine, results):
    """Hold only the group whose members may take their best natural roll."""
    for result in results:
        if not any(rule.get("share_die") for rule in result[-1] or ()):
            yield result
            continue
        pending = [result, *results]
        best = {}
        for item in pending:
            for grant in item[-1] or ():
                if grant.get("share_die"):
                    owner = grant["actor_id"]
                    best[owner] = max(item[-2].natural_result, best.get(owner, 0))
        for item in pending:
            roll = item[-2]
            die = max([roll.natural_result, *(best[g["actor_id"]] for g in item[-1] or () if g.get("share_die"))])
            if die > roll.natural_result:
                from .history_feed import note
                source = next(g["source_id"] for g in item[-1] if g.get("share_die") and best[g["actor_id"]] == die)
                note(engine, source, item[0], f"{item[0].display_name} uses the shared {die} instead of {roll.natural_result}.")
                roll = roll.model_copy(update={"total": roll.total + die - roll.natural_result, "natural_result": die})
            yield *item[:-2], roll, item[-1]
        return


def share(ctx, rule, amount, direction):
    from .typed_executor import CONDITION_PREFIX, rules as typed_rules, run_effects
    from .zones import owned, _inside
    engine, actor = ctx.engine, ctx.actor
    fields = owned(engine, actor, rule["territory"])
    allies = [a for a in engine.state.actors.values() if a is not actor and a.active and a.team_id == actor.team_id
              and any(_inside(engine, a, field) for field in fields)]
    if not allies:
        return
    flags, turn = actor.turn_flags, engine.state.round_number
    if rule.get("world") and flags.get("once_per_round:world") != turn:
        flags["once_per_round:world"] = turn
        for ally in allies:
            engine._grant_temp_hp(ally, amount, ctx.source, actor.entity_id)
            names = [name for c in ally.conditions.values()
                     if (name := c.condition_id.removeprefix(CONDITION_PREFIX)) in typed_rules()["bible"]]
            if names:
                run_effects(replace(ctx, actor=ally, target=ally, targets=[ally]), [
                    {"type": "remove_condition", "applies_to": "self", "conditions": names, "count": 1}])
    if flags.get("once_per_round:river") != turn and (ally := _target(ctx, "Who moves with you?", allies)):
        flags["once_per_round:river"] = turn
        if not rule.get("world"):
            engine._grant_temp_hp(ally, amount, ctx.source, actor.entity_id)
        effects = [rule["share_step"]] + ([rule["share_strike"]] if direction == "Rising" else [])
        run_effects(replace(ctx, actor=ally, target=ally, targets=[ally]), effects)


def counter(engine, owner, target, source):
    from .typed_executor import run_effects
    rule = rules(engine, owner)
    if rule and rule.get("counter") and source in rule["moves"]:
        ctx = _context(engine, owner, _action(engine, owner, source), target)
        stand(ctx, target)
        choice = pick(engine, target, "counter", ctx.action.display_name, ["Move", "Attack"], subject=target)
        if choice:
            run_effects(replace(ctx, actor=target), [rule["counter"][int(choice[0] == "Attack")]])


def decree(ctx, row):
    rule = rules(ctx.engine, ctx.actor)
    if rule and rule.get("decree"):
        wheel = rule["moves"][rule["decree"]]
        grant(ctx.engine, ctx.actor, [wheel], ctx.action.display_name, paid=True, victim=(ctx.target or ctx.targets[0]).entity_id)


def between_attacks(ctx):
    engine, actor = ctx.engine, ctx.actor
    rule = rules(engine, actor)
    if not rule or not rule.get("between"):
        return
    start = actor.position
    free = rule.get("waive") and any(buttons(engine, actor, rule["order"], None, False, True, "free"))
    if grant(engine, actor, rule["order"], ctx.action.display_name, between="free" if free else "bonus",
             prompt="Use a Move between attacks without a Bonus Action?" if free else "Use a Bonus Action Move between attacks?") and actor.position != start:
        from .effect_kinds import draw_weapon
        draw_weapon(ctx, {"applies_to": "self", "stow": True, "keep": ctx.typed.get("variant_of") or ctx.source})  # these attacks' own weapon stays in hand
