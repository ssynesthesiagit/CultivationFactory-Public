"""Charges follow an object between bearers. A Release uses the bearer's turn and the maker's numbers."""
from dataclasses import replace

from .path_numbers import _rows
from .turn_uses import current_turn_key
from .typed_executor import run_effects
from .carry import possessions, object_id, transfer_object, PLANT, held_possessions, free_hands, holding_hands
from .reaction_moment import Answer, Moment, offer
from .reaction_plan import for_chooser, off
from .target_knowledge import can_see
from .read_queries import shared_query


def stores(engine, maker, bearer=None, use=None, amount=1):
    """Keep the charge on its maker. Only the current bearer can spend it."""
    if bearer and use and use != "strike" and bearer.turn_flags.get("released") == current_turn_key(engine):
        return []
    items = shared_query(engine, ("vessels", id(maker)), lambda: [
        c for c in maker.conditions.values() if "vessel" in c.data], refs=(maker,))
    if not bearer or not items:
        return items

    def held():
        carried = {i["object"] for i in possessions(engine, bearer)}
        hands = free_hands(engine, bearer)
        gripped = {i["object"] for i in held_possessions(engine, bearer)}
        return {c.instance_id for c in items if c.data["worn_by"] == bearer.entity_id or
                not c.data["shared"] and c.data["vessel"] in (gripped if c.data["grip"] or c.data.get("small") and not hands else carried)}

    own = shared_query(engine, ("borne", id(maker), id(bearer)), held, refs=(maker, bearer))
    return [c for c in items if c.data["charges"] >= amount and (not use or use in c.data["allows"])
            and (c.instance_id in own or c.data["shared"] and use and bearer.team_id == maker.team_id
                 and engine._distance_actor_to_actor(bearer, maker) <= c.data["shared"] and can_see(engine, bearer, maker))]


def retire(engine, key, source, *, shared_only=False):
    for maker in engine.state.actors.values():
        for item in stores(engine, maker):
            if item.data["vessel"] == key and (not shared_only or item.data["shared"]):
                engine._remove_condition(maker, item.condition_id, source)
                _sync_bearers(engine, source)


def nearby_items(engine, maker, who, distance, *, armor=False):
    return {item.instance_id: (item, ally) for ally in engine.state.actors.values()
            if ally.team_id == who.team_id and engine._distance_actor_to_actor(who, ally) <= distance
            for item in stores(engine, maker, ally) if not armor or item.data["armor"]}


def available(engine, maker, bearer, use, *, weapon=None, unarmed=False):
    """Ordinary charges first, then a willing lender's armor against the bearer's matching gear."""
    held = stores(engine, maker, bearer, use)
    if bearer is maker or bearer.team_id != maker.team_id or bearer.turn_flags.get("released") == current_turn_key(engine):
        return held
    for rule in _rows(engine, maker, "lend_charge"):
        if maker.turn_flags.get("once_per_round:lend") == engine.state.round_number or engine._distance_actor_to_actor(maker, bearer) > rule["range_ft"]:
            continue
        spec, = _rows(engine, maker, "chargeable")
        if use in spec["base"] and any(use in spec["items"][k]["allows"] and
                (not (weapon or unarmed) or obj == weapon or unarmed and spec["items"][k].get("unarmed"))
                for obj, (_, kinds, _) in chargeable(engine, maker, bearer, {}).items() for k in kinds):
            held.extend(v for v in stores(engine, maker, maker) if v.data["armor"])
    return held


def shared_guard(maker, who):
    return any(c.source_actor_id == maker.entity_id and (c.data.get("rule") or {}).get("shared_guard") for c in who.conditions.values())


def protectors(engine, maker, target, use):
    from .typed_reactions import can_react
    group = shared_guard(maker, target)
    return {a.entity_id: a for a in engine.state.actors.values() if a.team_id == target.team_id and can_react(engine, a)
            and (engine._distance_actor_to_actor(a, target) <= 5 and available(engine, maker, a, use)
                 or group and shared_guard(maker, a) and stores(engine, maker) and a.turn_flags.get("released") != current_turn_key(engine))}


def choose(ctx, bearer, choices, prompt, optional=False, *, preferred=None):
    from .save_context import pick
    if not choices:
        return None
    keys = list(choices)
    if len(keys) == 1 and not optional:
        return keys[0]
    return next(iter(pick(ctx.engine, bearer, "equipment", ctx.action.display_name, keys, labels=choices,
                          subject=bearer, choose=prompt, optional=optional, preferred=preferred or keys[:1], intent=ctx.intent)), None)


def item_labels(items):
    return {v.instance_id: v.data["label"] + f" ({v.data['charges']})" + (" • Brimming" + f" {v.data['brim']}d10" * (v.data["brim"] > 1) if v.data["brim"] else "") for v in items}


def choose_item(ctx, who, items, optional=False):
    key = choose(ctx, who, item_labels(items), "Choose a charged item.", optional)
    return next((v for v in items if v.instance_id == key), None)


def unattended(engine, maker, reach):
    from .carry import carrying_of, item_of
    from .gate2_runtime_models import Position
    for owner in engine.state.actors.values():
        for held in owner.conditions.values():
            if spot := held.data.get("dropped_at"):
                if engine._distance_actor_to_cell(maker, Position(**spot)) <= reach:
                    original = held.data.get("owner") or owner.entity_id
                    item = item_of(carrying_of(engine, original), key=held.data.get("item_key"), weapon_action=held.data.get("disables_action"))
                    if item:
                        yield {**item, "object": object_id(original, item["key"]), "ground": True}


def chargeable(engine, maker, bearer, row):
    from .armour import catalog
    kinds = _rows(engine, maker, "chargeable")[0]["items"]
    choices = {}
    limits = _rows(engine, maker, "item_limit")
    standard = _rows(engine, maker, "standard")[0] if row.get("shared") else None
    taken = {c.data["vessel"] for c in stores(engine, maker)} if standard else set()
    grip = {i["object"] for i in held_possessions(engine, bearer)} if standard or row.get("drive") else set()
    items = possessions(engine, bearer)
    if bearer is maker and "touch" in row and not row.get("first_full"):
        items += list(unattended(engine, maker, 5 if row["touch"] else 30))
    for item in items:
        name = (catalog().get(item.get("item_id")) or item).get("name", item["name"])
        kind = "weapon" if item.get("weapon_action") else "shield" if item.get("shield") else "armor" if item.get("kind") == "armor" else ""
        text = (name + " " + item["key"]).lower()
        if standard:
            if item["object"] not in grip or item["object"] in taken or not any(word in text for word in standard["standards"]):
                continue
            fits = {standard["raised_as"]}
        else:
            fits = {k for k, spec in kinds.items() if k == kind or any(word in text for word in spec["words"])}
        if row.get("drive"):
            fits = {k for k in fits if kinds[k].get("drive") and (item["object"] in grip or not kinds[k].get("grip") and (not kinds[k].get("small") or free_hands(engine, bearer)))}
        if row.get("stored"):
            fits.intersection_update(row["items"])
        for rule in limits:
            if rule.get("items"):
                fits.intersection_update(rule["items"])
            if rule.get("uses"):
                fits = {k for k in fits if set(kinds[k]["allows"]).intersection(rule["uses"])}
        if fits:
            choices[item["object"]] = (name + (" (ground)" if item.get("ground") else ""), fits, item["key"])
    if row.get("touch") and not row.get("stored") and not any(t.get("items") for t in limits):
        for rule in _rows(engine, maker, "worn_charge"):
            slots = rule.get("per_target", 1)
            for i in range(slots):
                suffix = f" {i + 1}" if slots > 1 else ""
                choices[bearer.entity_id + suffix] = (rule["name"] + suffix, {rule["role"]}, None)
    return choices


def charge(ctx, row):
    engine, maker = ctx.engine, ctx.actor
    bearer = maker if row.get("applies_to") == "self" else ctx.target or maker
    choices = chargeable(engine, maker, bearer, row)
    gifts = {}
    if row.get("touch") and bearer is not maker and engine._distance_actor_to_actor(bearer, maker) <= 5:
        gifts = chargeable(engine, maker, maker, {k: v for k, v in row.items() if k != "touch"})
        choices.update({k: (name + " (hand over)", kinds, item) for k, (name, kinds, item) in gifts.items()})

    key = choose(ctx, maker, {k: v[0] for k, v in choices.items()}, "Choose an item to charge.")
    if not key:
        return
    name, kinds, item = (gifts if key in gifts else choices)[key]
    if not item:
        retire(engine, key, ctx.source)
    owned = [v for v in stores(engine, maker) if not v.data.get("shared")]
    old = next((v for v in stores(engine, maker) if v.data["vessel"] == key or row.get("shared") and v.data.get("shared")), None)
    roles = _rows(engine, maker, "chargeable")[0]["items"]
    small = any(roles[k].get("small") for k in kinds)
    limit = ctx.numbers["pb"]
    for rule in _rows(engine, maker, "item_limit"):
        if rule.get("small") and (small or any(v.data.get("small") for v in owned)):
            limit += rule["bonus"]
        if small and key in gifts and rule.get("prime_on_handoff") and engine.state.current_actor_id == maker.entity_id and maker.turn_flags.get("once_per_round:handoff") != engine.state.round_number:
            if choose(ctx, maker, {"prime": "Make Brimming"}, rule["name"], True):
                maker.turn_flags["once_per_round:handoff"] = engine.state.round_number
                row = {**row, "brim": 1}
    if not old and not row.get("shared") and len(owned) >= limit:
        old = choose_item(ctx, maker, owned)
    if old:
        engine._remove_condition(maker, old.condition_id, ctx.source)
    if key in gifts:
        _give(ctx, item, key)
    _fill(ctx, row, bearer, key, name, kinds, item)
    _sync_bearers(engine, ctx.source)
    if bearer is not maker:
        run_effects(ctx, row.get("after", []))


def _fill(ctx, row, bearer, key, name, kinds, item):
    from .typed_executor import effect_expiry
    engine, maker = ctx.engine, ctx.actor
    count = ctx.formula(row["amount"]) if isinstance(row["amount"], str) else row["amount"]
    roles = _rows(engine, maker, "chargeable")[0]["items"]
    allows = {use for k in kinds for use in roles[k]["allows"]}
    for rule in _rows(engine, maker, "item_limit"):
        if rule.get("uses"):
            allows.intersection_update(rule["uses"])
        if rule.get("voice"):
            allows.add("voice")
    if row.get("first_full"):
        prior = next((v for v in stores(engine, maker) if v.data["vessel"] == ctx.damage_cache.get("primed")), None)
        if not prior or choose(ctx, maker, {"keep": "Keep " + prior.data["label"], "move": "Make " + name + " Brimming"}, bearer.display_name) == "move":
            if prior:
                change_charge(ctx, maker, prior)
            ctx.damage_cache["primed"] = key
            row = {**row, "brim": 1}
    engine._apply_condition(maker, "condition:typed.charged." + key, ctx.source, maker.entity_id,
        expires_on=effect_expiry(ctx, row, maker, condition=True), data={
            "vessel": key, "label": name, "small": any(roles[k].get("small") for k in kinds), "charges": count, "capacity": count, "numbers": ctx.numbers,
            "brim": row.get("brim", 0), "worn_by": bearer.entity_id if not item else None, "shared": row.get("shared"),
            "allows": ["stored"] if row.get("stored") else row.get("allows", sorted(allows)), "kinds": sorted(kinds),
            "grip": any(roles[k].get("grip") for k in kinds), "armor": any(roles[k].get("armor") for k in kinds), "unarmed": any(roles[k].get("unarmed") for k in kinds)})


def _sync_bearers(engine, source):
    from .zones import sync_inside
    if engine.state.zones:
        sync_inside(engine, source)


def change_charge(ctx, maker, item, delta=0, *, brim=0):
    """``brim``: how many d10 the vessel brims with now, never fewer than before (0: it is spent)."""
    data = item.data
    brim = brim and max(brim, data["brim"])
    count = min(data["capacity"], data["charges"] + delta)
    if count:
        ctx.engine._update_condition_data(maker, item, {**data, "charges": count, "brim": brim}, ctx.source)
    else:
        ctx.engine._remove_condition(maker, item.condition_id, ctx.source)
        _sync_bearers(ctx.engine, ctx.source)


def prime(ctx, row):
    from .typed_executor import default_subjects
    maker = ctx.actor
    for who in default_subjects(ctx, row):
        if row.get("unused") and who.turn_flags.get("released") == current_turn_key(ctx.engine):
            continue
        choices = [v for v in stores(ctx.engine, maker, who) if v.data["brim"] < (3 if row.get("unused") else 1) or row.get("release")]
        if item := choose_item(ctx, who, choices, optional=True):
            if row.get("release") and who.turn_flags.get("released") != current_turn_key(ctx.engine) and choose(
                    ctx, who, {"spend": row["release"]["label"], "prime": "Make Brimming"}, "Choose a benefit.") == "spend":
                discharge(replace(ctx, actor=who, target=who, targets=[who]), row["release"], maker=maker, item=item, relay=False)
            else:
                change_charge(ctx, maker, item, brim=item.data["brim"] + 1 if row.get("unused") else 1)


def pay_item(ctx, row):
    """A technique price is separate from a Release. All charges come from a single item."""
    if row.get("nearby"):
        held = nearby_items(ctx.engine, ctx.actor, ctx.actor, row["nearby"], armor=True)
        item = choose_item(ctx, ctx.actor, [v for v, _ in held.values()])
        ctx.damage_cache["paid_by"] = held[item.instance_id][1].entity_id
    else:
        item = choose_item(ctx, ctx.actor, stores(ctx.engine, ctx.actor, ctx.actor, amount=row["amount"]))
    if item:
        full = item.data["brim"]
        change_charge(ctx, ctx.actor, item, -row["amount"])
        run_effects(ctx, row.get("full" if full else "ordinary", []))


def item_effects(ctx, maker, data, row):
    from copy import deepcopy
    from .effect_rows import walk_effects
    effects = deepcopy(row["effects"])
    handoff = 0
    for trait in _rows(ctx.engine, maker, "item_bonus"):
        if trait.get("bloodied") and ctx.target.current_hp * 2 > ctx.target.maximum_hp:
            continue
        if trait.get("ally_only") and ctx.actor is maker or trait.get("wheel") and trait["wheel"] not in trait["open_wheels"]:
            continue
        if row["use"] in trait["uses"] and (not trait.get("items") or set(trait["items"]).intersection(data["kinds"])):
            handoff = trait.get("pass_after_move", handoff)
            if trait.get("prime_instead"):
                carried = {i["object"] for i in possessions(ctx.engine, ctx.actor)}
                others = {v.instance_id: v for v in stores(ctx.engine, maker)
                          if v.data["vessel"] in carried and v.data["vessel"] != data["vessel"] and not v.data["brim"]}
                labels = {k: "Make " + v.data["label"] + " Brimming instead of adding 1d10" for k, v in others.items()}
                if key := choose(ctx, ctx.actor, labels, "Give up the extra die?", True):
                    change_charge(ctx, maker, others[key], brim=1)
                    continue
            for effect in walk_effects(effects):
                if effect.get("saturation"):
                    effect["dice"]["count"] += trait.get("dice", 0)
                    effect["flat"] = effect.get("flat", 0) + ctx.formula(trait.get("bonus", "none"))
            if trait.get("extra_ft"):
                for option in effects[0]["on_fail"][0]["options"]:
                    option["effects"][0]["distance_ft"] += trait["extra_ft"]
                effects[0]["on_fail"].extend(trait["effects"])
            else:
                effects.extend(trait.get("effects", []))
            if trait.get("reduce"):
                from .typed_reactions import park
                attacker = ctx.engine._event_told["actor"].entity_id
                park(ctx.target, attacker, ctx.formula(trait["reduce"]), ctx.source, engine=ctx.engine)
                if brace := trait.get("brace"):
                    ctx.target.turn_flags["brace"] = (ctx.engine._active_intent.intent_id, attacker, brace)
    bonus = []
    if data["brim"]:
        rolls = [eff for eff in walk_effects(effects) if eff.get("saturation")]
        options = ({"die": f"Add {data['brim']}d10"} if rolls else {}) | {"move": "Move 10 feet"}
        preferred = None
        if feet := row.get("brim_push"):
            from .ai_worth import preferred_effects
            options["push"] = f"Push the target {feet} feet"
            push = {"type": "forced_movement", "applies_to": "target", "distance_ft": feet}
            die = {**rolls[0], "dice": {"count": data["brim"], "sides": 10}, "flat": 0}
            preferred = preferred_effects(ctx, ctx.actor, ctx.target, {"die": {"effects": [die]}, "push": {"effects": [push]}})
        benefit = choose(ctx, ctx.actor, options, "Spend the Brimming benefit.", preferred=preferred)
        if benefit == "push":
            bonus.append(push)
        elif benefit == "die":
            rolls[0]["dice"]["count"] += data["brim"]
        else:
            bonus.append({"type": "rider_step", "applies_to": "self", "now": True, "no_oa": True, "distance_ft": 10})
    run_effects(ctx, effects + bonus)
    if handoff and ctx.engine._distance_actor_to_actor(maker, ctx.actor) <= handoff:
        held = {i["object"] for i in held_possessions(ctx.engine, maker)}
        gifts = {v.data["vessel"]: "Hand over " + v.data["label"] for v in stores(ctx.engine, maker) if v.data["vessel"] in held}
        if key := choose(ctx, maker, gifts, "Hand a vessel to " + ctx.actor.display_name + "?", True):
            hand_over(replace(ctx, actor=maker, target=ctx.actor), {"vessel": key})


def _striking_items(engine, maker, bearer):
    from .item_uses import weapon_item
    from .typed_executor import current_strike
    action = engine.action_catalog.get(engine._event_told["source_id"])
    if not action or "typed" not in action.parameters:
        return []
    owner, key = weapon_item(engine, bearer, action)
    unarmed = any(e.get("attack_kind") == "unarmed" for e in action.parameters["typed"]["effects"])
    weapon = object_id(owner, key) if key else None
    matches = [v for v in available(engine, maker, bearer, "strike", weapon=weapon, unarmed=unarmed)
               if v.data["vessel"] == weapon or unarmed and v.data["unarmed"] or (weapon or unarmed) and (v.data["shared"] or v.data["armor"])]

    if any(not (v.data["shared"] or v.data["armor"]) for v in matches) and (strike := current_strike(engine)) and any(matches[0].data["numbers"]["cl"] >= t["from_cl"]
            for t in _rows(engine, maker, "charged_weapons")):
        strike["scratch"]["magical"] = True
    return matches


def discharge(ctx, row, *, maker=None, item=None, relay=True):
    from .typed_reactions import spend_reaction
    engine = ctx.engine
    maker = maker or engine.state.actors[ctx.typed.get("giver", ctx.actor.entity_id)]
    bearer = engine._event_told["actor"] if row.get("strike") else ctx.actor
    matches = _striking_items(engine, maker, bearer) if row.get("strike") else None
    if not row.get("protect") and bearer.turn_flags.get("released") == current_turn_key(engine):
        return
    if row.get("protect"):
        guards = protectors(engine, maker, ctx.target, row["use"])

        pick = choose(ctx, maker, {k: a.display_name for k, a in guards.items()}, "Who will protect the target?", True)
        if not pick:
            return
        bearer = guards[pick]
        if bearer is not maker and not offer(ctx, bearer, "ASKED_TO_GUARD", does=f"Spend a charge to guard {ctx.target.display_name}."):
            return
        row = {**row, "reaction": {"feature_id": ctx.source, "name": ctx.action.display_name}}
    if item is None:
        options = matches if matches is not None else available(engine, maker, bearer, row["use"])
        if row.get("protect") and shared_guard(maker, ctx.target) and shared_guard(maker, bearer):
            options.extend(v for a in engine.state.actors.values() if shared_guard(maker, a)
                           for v in stores(engine, maker, a) if v not in options)

        item = choose_item(ctx, bearer, options, optional=bool(row.get("strike")))
    if not item:
        return
    if item.data["armor"] and item not in stores(engine, maker, bearer) and not shared_guard(maker, bearer):
        maker.turn_flags["once_per_round:lend"] = engine.state.round_number
    if row.get("reaction"):
        spend_reaction(engine, bearer, row["reaction"])
    bearer.turn_flags["released"] = current_turn_key(engine)
    child = replace(ctx, actor=bearer, typed={**ctx.typed, "numbers": item.data["numbers"]})
    data = item.data
    change_charge(ctx, maker, item, -1)
    item_effects(child, maker, data, row)
    if reach := row.get("pass_on_success"):
        allies = {a.entity_id: a.display_name for a in engine.state.actors.values() if a is not bearer and a.active
                  and a.team_id == bearer.team_id and engine._distance_actor_to_actor(bearer, a) <= reach}
        if give := choose(child, bearer, allies, "Hand over the tool? Remaining charges make it Brimming.", True):
            hand_over(replace(child, target=engine.state.actors[give]), data)
            if data["charges"] > 1:
                change_charge(child, maker, item, brim=1)
    if data["worn_by"] and row.get("prime_other_mark") and bearer.turn_flags.get("once_per_round:prime_mark") != engine.state.round_number:
        others = [v for v in stores(engine, maker, bearer) if v.data["worn_by"] == bearer.entity_id and v is not item and not v.data["brim"]]
        if other := choose_item(child, bearer, others, optional=True):
            bearer.turn_flags["once_per_round:prime_mark"] = engine.state.round_number
            change_charge(child, maker, other, brim=1)
    if row.get("handoff") and bearer is not child.target and choose(child, bearer, {"give": "Pass the item"}, "Hand the item to the recipient?", True):
        hand_over(child, data)

    start = bearer.position
    if relay and not answer_release(child, maker, data, row, item):
        pass_charge(child, maker, data["vessel"], start, row.get("from_target"))


def pass_charge(ctx, maker, prior, start, from_target=False):
    from .typed_executor import active
    engine, bearer = ctx.engine, ctx.actor
    flag = "once_per_round:pass_charge"
    if bearer.turn_flags.get(flag) == engine.state.round_number:
        return
    for rule in _rows(engine, maker, "pass_charge"):
        reach = rule["range_ft"]
        releases = [rule["release"]]
        for bonus in _rows(engine, maker, "extend_relay"):
            if active(engine, maker, bonus["state"]) and engine._distance_actor_to_actor(bearer, maker) <= bonus["range_ft"]:
                reach = bonus["range_ft"]
                releases.extend(bonus["releases"])
        allies = {a.entity_id: a for a in engine.state.actors.values() if a is not bearer and a.active and a.team_id == bearer.team_id
                  and (engine._distance_actor_to_actor(bearer, a) <= reach or engine._distance_actor_to_cell(a, start) <= reach
                       or from_target and engine._distance_actor_to_actor(ctx.target, a) <= reach)
                  and (len(releases) == 1 or engine._distance_actor_to_actor(a, maker) <= reach or engine._distance_actor_to_actor(a, bearer) <= rule["range_ft"])
                  and any(not v.data["shared"] and v.data["vessel"] != prior for v in stores(engine, maker, a))}
        chosen = choose(ctx, bearer, {k: a.display_name for k, a in allies.items()}, rule["name"], True)
        if chosen:
            ally = allies[chosen]
            item = choose_item(ctx, ally, [v for v in stores(engine, maker, ally) if v.data["vessel"] != prior])
            choices = {"prime": "Make Brimming"}
            if ally.turn_flags.get("released") != current_turn_key(engine):
                choices.update({r["use"]: r["label"] for r in releases})
            pick = choose(ctx, ally, choices, f"{rule['name']}: make {item.data['label']} Brimming, spend a charge now or decline to leave it unchanged.", True)
            if not pick:
                return
            bearer.turn_flags[flag] = engine.state.round_number
            if pick == "prime":
                change_charge(ctx, maker, item, brim=1)
            else:
                discharge(replace(ctx, actor=ally, target=ally, targets=[ally]), next(r for r in releases if r["use"] == pick),
                          maker=maker, item=item, relay=False)


def refill_items(ctx, row):
    engine = ctx.engine
    for who in engine.state.actors.values():
        if engine._distance_actor_to_actor(ctx.actor, who) <= row["range_ft"]:
            for item in stores(engine, ctx.actor, who):
                if item.data["charges"] < item.data["capacity"]:
                    change_charge(ctx, ctx.actor, item, 1, brim=item.data["brim"])


def empty_item(ctx, row):
    from .typed_executor import default_subjects
    for who in default_subjects(ctx, row):
        if item := choose_item(ctx, who, [v for v, _ in nearby_items(ctx.engine, ctx.actor, who, row["nearby"]).values()]):
            change_charge(ctx, ctx.actor, item, -item.data["charges"])


def _in_release_range(engine, maker, bearer, rule):
    from .summons import of_group
    if not can_see(engine, maker, bearer):
        return False
    if engine._distance_actor_to_actor(bearer, maker) <= rule["range_ft"]:
        return True
    return any(trait["of"] == rule["feature_id"] and any(
        of_group(engine, maker, other, "spirit") and can_see(engine, maker, other)
        and engine._distance_actor_to_actor(bearer, other) <= rule["range_ft"] for other in engine.state.actors.values())
        for trait in _rows(engine, maker, "bonded_range"))


def answer_release(ctx, maker, data, row, item):
    """The maker may answer the Release of another bearer. Whether the charge was relayed."""
    bearer = ctx.actor
    return bearer is not maker and bearer.team_id == maker.team_id and Moment(
        ctx.engine, "ITEM_RELEASED", _release_answers, {"actor_id": bearer.entity_id, "target_id": bearer.entity_id, "source_id": ctx.source},
        ctx=ctx, maker=maker, data=data, row=row, item=item, intent=ctx.intent).run()


def _release_answers(m):
    from .typed_reactions import can_react, spend_reaction
    engine, ctx, maker, bearer, data, row, item = m.engine, m.ctx, m.maker, m.ctx.actor, m.data, m.row, m.item
    pool = "resource:core.chakra"
    for rule in _rows(engine, maker, "on_release"):
        key = rule["feature_id"]
        if off(engine, maker.entity_id, rule) or not can_react(engine, maker):
            continue
        if rule.get("once") and maker.turn_flags.get("once_per_round:" + key) == engine.state.round_number:
            continue
        if rule.get("items") and not set(rule["items"]).intersection(data["kinds"]):
            continue
        if rule.get("restore") and (row["use"] != rule["use"] or data["charges"] != 1):
            continue
        if maker.resources[pool] < rule["cp"] or not _in_release_range(engine, maker, bearer, rule):
            continue
        others = {}
        if rule.get("relay"):
            others = {a.entity_id: a.display_name for a in engine.state.actors.values() if a not in (maker, bearer) and a.team_id == maker.team_id
                      and a.active and engine._distance_actor_to_actor(bearer, a) <= 30 and stores(engine, maker, a)}
            if not others or engine.state.current_actor_id != bearer.entity_id:
                continue
        if not (used := (yield Answer({**rule, "costs": [{"resource_id": pool, "amount": rule["cp"]}]}, maker,
                                      choose=others, usual=next(iter(others), "")))):
            continue
        if rule.get("once"):
            maker.turn_flags["once_per_round:" + key] = engine.state.round_number
        engine._spend_resource(maker, pool, rule["cp"], key)
        spend_reaction(engine, maker, rule)
        child = replace(ctx, actor=maker, target=bearer, targets=[bearer])
        if rule.get("restore"):
            engine._apply_condition(maker, item.condition_id, item.source_definition_id, maker.entity_id, expires_on=item.expires_on,
                                    data={**data, "charges": min(rule["restore"], data["capacity"]), "brim": 0})
            _sync_bearers(engine, ctx.source)
            run_effects(child, [{**attack, "with_object": data["vessel"]} for attack in rule["effects"]])
        else:
            run_effects(child, rule["effects"])
        if rule.get("relay"):
            ally = engine.state.actors[used]
            _relay_release(replace(child, target=ally, targets=[ally]), rule)
            return True
    return False


def _openings(engine, maker, ally, economies):
    """What that bearer can release without waiting for a trigger: an attack with a charged weapon or wraps, or a button."""
    offered = {item.instance_id: ("Attack with " + item.data["label"], item, None)
               for item in stores(engine, maker, ally) if "strike" in item.data["allows"]}
    for button in _rows(engine, maker, "releases"):
        for action in button["effects"]:
            if action["economy"] in economies and stores(engine, maker, ally, action["use"]):
                offered[action["use"]] = (action["name"], None, action)
    return offered


def _release(ctx, maker, ally, opening, attack, *, reaction=None, brim=False):
    """One such Release, made now. ``brim``: the vessel it comes from is Brimming for it."""
    from .event_filters import _in_state
    from .typed_reactions import spend_reaction
    engine = ctx.engine
    name, item, button = opening
    if button:
        targets = {a.entity_id: a for a in engine.state.actors.values() if a.active and
                   (not button.get("needs_target") or _in_state(engine, ally, a, button["needs_target"])) and
                   (a.team_id == ally.team_id) == (button["target"] == "ally") and engine._distance_actor_to_actor(ally, a) <= button["range_ft"]}
        selected = choose(ctx, ally, {k: a.display_name for k, a in targets.items()}, name)
        if not selected:
            return
        item = choose_item(ctx, ally, available(engine, maker, ally, button["use"]))
    if brim:
        change_charge(ctx, maker, item, brim=1)
    if button:
        target = targets[selected]
        discharge(replace(ctx, actor=ally, target=target, targets=[target]), {**button["effects"][0], "reaction": reaction}, maker=maker, item=item, relay=False)
    else:
        if reaction:
            spend_reaction(engine, ally, reaction)
        run_effects(ctx, [{**attack, **({"unarmed": True} if item.data["unarmed"] else {"with_object": item.data["vessel"]})}])


def _relay_release(ctx, rule):
    """The second bearer may attack with its charged weapon or make a bonus Release, ending the chain."""
    maker, ally = ctx.actor, ctx.target
    run_effects(ctx, rule["effects"])
    offered = _openings(ctx.engine, maker, ally, ("bonus_action",))
    key = offered and offer(ctx, ally, "RELEASE_RELAYED", choose={k: v[0] for k, v in offered.items()})
    if key:
        _release(ctx, maker, ally, offered[key], rule["answer"], reaction=rule)


def release_now(ctx, row):
    """Each target bearing one of the user's charged vessels makes a Brimming Release at once, besides the one of its turn. A vessel whose
    Release would have to wait for its moment becomes Brimming instead."""
    engine, maker = ctx.engine, ctx.actor
    for ally in ctx.targets:
        made = ally.turn_flags.pop("released", None)
        offered = _openings(engine, maker, ally, ("bonus_action", "action"))
        key = choose(ctx, ally, {k: v[0] for k, v in offered.items()} or {"prime": "Make Brimming"}, "Choose the Release to make now.")
        if key == "prime":
            change_charge(ctx, maker, choose_item(ctx, ally, stores(engine, maker, ally)), brim=1)
        else:
            _release(replace(ctx, target=ally, targets=[ally]), maker, ally, offered[key], row["attack"], brim=1)
        ally.turn_flags["released"] = made


def nearby(engine, target, kind):
    for maker in engine.state.actors.values():
        for rule in sorted(_rows(engine, maker, kind), key=lambda r: -r.get("minimum", 0)):
            for bearer in engine.state.actors.values():
                if bearer.team_id == target.team_id and engine._distance_actor_to_actor(target, bearer) <= 5:
                    yield maker, bearer, rule


def aid_check(engine, target, roll, dc, tool):
    """A charged tool adds to a failed check."""
    from .typed_reactions import generic_reaction_context
    for maker, bearer, rule in nearby(engine, target, "check_charge"):
        options = [v for v in available(engine, maker, bearer, rule["use"])
                   if not tool or v.data["vessel"] == object_id(tool["owner"], tool["key"]) or v.data["armor"]]
        if not options:
            continue
        ctx = generic_reaction_context(engine, bearer, target, {**rule, "numbers": options[0].data["numbers"]})
        if item := choose_item(ctx, bearer, options, optional=True):
            return _aided(ctx, maker, item, rule, roll, dc, tool=tool)
    return roll


def save_answers(m):
    """A bearer's Reaction and charge add to the failed save of a creature beside it."""
    from .typed_reactions import can_react, generic_reaction_context
    engine, target = m.engine, m.target
    for maker, bearer, rule in nearby(engine, target, "save_charge"):
        rule = for_chooser(engine, bearer, rule)
        if m.ability != rule["ability"] or off(engine, bearer.entity_id, rule) or not can_react(engine, bearer):
            continue
        labels = item_labels(items := available(engine, maker, bearer, rule["use"]))
        if items and (used := (yield Answer(rule, bearer, choose=labels, usual=items[0].instance_id))):
            ctx = generic_reaction_context(engine, bearer, target, {**rule, "numbers": items[0].data["numbers"]})
            m.roll = _aided(ctx, maker, next(v for v in items if v.instance_id == used), rule, m.roll, m.dc, saves=True)
            return


def _aided(ctx, maker, item, rule, roll, dc, *, tool=None, saves=False):
    """The roll with the charge's bonus, and what the charge does besides."""
    from .typed_executor import _roll, after_save_success
    bonus = max(0, rule.get("minimum", 0) - roll.natural_result) + _roll(ctx, ctx.dice(rule["dice"]), "CHECK_BONUS")
    if tool and rule.get("trained"):
        from .table_growth import granted_tool_keys
        if granted_tool_keys([item.data["label"]]).intersection(rule["trained"]):
            bonus += rule["pb"]
    effects = rule.get("effects", []) if roll.total + bonus >= dc else []
    if effects and saves and after_save_success(ctx, effects):
        effects = []
    give = rule.get("pass_on_success") if tool and roll.total + bonus >= dc and not item.data["armor"] else None
    discharge(ctx, {"use": rule["use"], "reaction": rule if saves else None, "effects": effects, "pass_on_success": give}, maker=maker, item=item)
    return roll.model_copy(update={"modifier": roll.modifier + bonus, "total": roll.total + bonus})


def damage_answers(m):
    """A bearer's Reaction and charge give a creature beside it Resistance to this damage."""
    from .typed_reactions import can_react, generic_reaction_context
    engine, target, kind = m.engine, m.target, m.damage_type
    for maker, bearer, rule in nearby(engine, target, "resist_charge"):
        rule = for_chooser(engine, bearer, rule)
        if kind not in rule["types"] or off(engine, bearer.entity_id, rule) or not can_react(engine, bearer):
            continue
        labels = item_labels(items := stores(engine, maker, bearer, rule["use"]))
        if items and (used := (yield Answer(rule, bearer, choose=labels, usual=items[0].instance_id))):
            discharge(generic_reaction_context(engine, bearer, target, rule),
                      {"use": rule["use"], "reaction": rule, "handoff": rule["handoff"], "effects": [{"type": "resistance",
                       "applies_to": "target", "duration": rule["duration"], "damage_types": [kind.lower()]}]},
                      maker=maker, item=next(v for v in items if v.instance_id == used))
            m.pending //= 2
            return


def picked_up(ctx, weapon):
    """An item's maker may answer a new bearer taking a charged weapon."""
    Moment(ctx.engine, "ITEM_PICKED_UP", _pickup_answers, {"actor_id": ctx.actor.entity_id, "target_id": ctx.actor.entity_id},
           bearer=ctx.actor, weapon=weapon, intent=ctx.intent).run()


def _pickup_answers(m):
    from .typed_reactions import can_react, spend_reaction, generic_reaction_context
    from .item_uses import weapon_item

    engine, bearer = m.engine, m.bearer
    for maker in engine.state.actors.values():
        if maker.team_id == bearer.team_id:
            continue
        for trait in _rows(engine, maker, "charged_weapons"):
            if off(engine, maker.entity_id, trait) or not can_react(engine, maker) or not can_see(engine, maker, bearer) \
                    or engine._distance_actor_to_actor(maker, bearer) > trait["range_ft"]:
                continue
            owner, key = weapon_item(engine, bearer, engine.action_catalog[m.weapon])
            for item in stores(engine, maker):
                if item.data["vessel"] == object_id(owner, key) and (yield Answer(trait, maker)):
                    child = generic_reaction_context(engine, maker, bearer, {**trait, "numbers": item.data["numbers"]})
                    spend_reaction(engine, maker, trait)
                    change_charge(child, maker, item, -1)
                    run_effects(child, [trait["save"]])
                    return


def prepare(ctx, row):
    """Set aside one minute per vessel before Initiative, then roll for the tools still in hand."""
    engine, maker = ctx.engine, ctx.actor
    pool = "resource:core.chakra"
    maximum = row["maximum"] + (ctx.numbers["cl"] >= row["upgrade"])
    for _ in range(ctx.numbers["pb"]):
        choices = {"0": "Finish preparation", **{str(n): f"Prepare {n} charges" for n in range(1, 1 + min(maximum, maker.resources[pool]))}}
        amount = int(choose(ctx, maker, choices, "Charge a vessel before the fight?"))
        if not amount:
            break
        allies = {a.entity_id: a for a in engine.state.actors.values() if a.team_id == maker.team_id and chargeable(engine, maker, a, row)}
        key = choose(ctx, maker, {k: a.display_name for k, a in allies.items()}, "Who carries it?")
        if not key:
            break
        engine._spend_resource(maker, pool, amount, ctx.source)
        charge(replace(ctx, target=allies[key], targets=[allies[key]]), {**row, "amount": amount})
    for rule in _rows(engine, maker, "check_charge"):
        if rule.get("initiative"):
            initiative(ctx, rule)


def initiative(ctx, row):
    from .typed_executor import _roll
    from .fight_setup import raise_initiative
    holdings = [(who, [v for v in stores(ctx.engine, ctx.actor, who) if row["use"] in v.data["allows"]])
                for who in ctx.engine.state.actors.values()]
    for who, tools in holdings:
        if item := choose_item(ctx, who, tools, optional=True):
            change_charge(ctx, ctx.actor, item, -1)
            child = replace(ctx, actor=who)
            raise_initiative(child, {"flat": _roll(child, child.dice(row["dice"]), "INITIATIVE_BONUS")})
            allies = {a.entity_id: a.display_name for a in ctx.engine.state.actors.values() if a is not who and
                      a.team_id == who.team_id and ctx.engine._distance_actor_to_actor(who, a) <= row["range_ft"]}
            if give := choose(ctx, who, allies, "Hand over the tool?", True):
                hand_over(replace(child, target=ctx.engine.state.actors[give]), item.data)


def _give(ctx, key, identity):
    item = next(i for i in possessions(ctx.engine, ctx.actor) if i["object"] == identity)
    hands = free_hands(ctx.engine, ctx.target)
    location = "hand:" + hands[0] if len(hands) >= holding_hands(ctx.engine, item.get("weapon_action") or "") else "carried"
    transfer_object(ctx, {"from": "thief", "as": PLANT, "item": key, "object": identity, "ability": ctx.action.display_name,
                          "object_locations": True, "object_location": location})


def hand_over(ctx, data):
    key = next(i["key"] for i in possessions(ctx.engine, ctx.actor) if i["object"] == data["vessel"])
    _give(ctx, key, data["vessel"])
    _sync_bearers(ctx.engine, ctx.source)


def stamps(maker, pool):
    return {c.data["object"]: c for c in maker.conditions.values() if c.data.get("stamp") == pool}


def stamp(ctx, row):
    """One print per physical object, independent of the object's charges and current bearer."""
    from .save_context import pick
    from .typed_executor import condition_rules
    engine, maker, pool = ctx.engine, ctx.actor, row["resource_id"]
    old = stamps(maker, pool)
    limit = row.get("keep") or max((r.get("stamp_limit", 1) for r in condition_rules(maker)), default=1)
    maker.resource_maximums[pool] = limit
    if not row.get("keep"):
        people = [ctx.target] if not row.get("range_ft") else [a for a in engine.state.actors.values()
                  if a.active and a.team_id == maker.team_id and engine._distance_actor_to_actor(maker, a) <= row["range_ft"]]
        excluded = maker.turn_flags.get("broken_stamp") if row.get("different") else None
        choices = {it["object"]: (a, it) for a in people for it in held_possessions(engine, a) if it["object"] != excluded
                   if (it.get("shield") or it.get("weapon_action")) and it["object"] not in old}
        if not choices:
            return
        labels = {key: a.display_name + " · " + it["name"] for key, (a, it) in choices.items()}
        count = min(row.get("count", 1), len(choices))
        for key in pick(engine, maker, "stamp", ctx.action.display_name, list(choices), subject=maker, labels=labels,
                        preferred=list(choices)[:count], maximum=count, optional=False):
            bearer, it = choices[key]
            engine._apply_condition(maker, "condition:typed.stamp." + key, ctx.source, maker.entity_id, expires_on="UNTIL_REMOVED",
                                    data={"stamp": pool, "object": key, "label": labels[key], "protected": row.get("protected")})
            run_effects(ctx, [{"type": "gain_resource", "applies_to": "self", "resource_id": pool, "flat": 1}])
    current = stamps(maker, pool)
    if len(current) > limit:
        keep = pick(engine, maker, "keep", ctx.action.display_name, list(current), subject=maker, minimum=limit, maximum=limit,
                    labels={k: c.data["label"] for k, c in current.items()}, preferred=list(current)[-limit:], optional=False)
        for key in current.keys() - set(keep):
            engine._remove_condition_instance(maker, current[key].instance_id, ctx.source)
        maker.resources[pool] = limit
