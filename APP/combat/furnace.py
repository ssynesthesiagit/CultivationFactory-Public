"""Alchemy in a fight: the furnace on the map, its Boil, the belt and the fires' Bite.

A pill is data: the ``fight`` rows of its cell in rules/alchemy.json, filled with the pill's own
numbers and run by the general effects. Only committed spends of ``resource:item.alchemy.*`` come back
to the player's record, through settle().
"""

import json
from copy import deepcopy
from dataclasses import replace

from .trades.alchemy import CELLS, FIRES, RULES, _active, _hands, _has, _key, _lines, _loop, _state, free_pill

BOIL = "resource:alchemy.boil"
POT = "Field Furnace"
BELT = "resource:item.alchemy."
TEMPER = "condition:typed.temper"
ASPECT = "tianxia.aspect.alchemy"
BITE = [1, 2, 3, 4, 6]
LAID = ("dealt_weapon_hit", "received_melee_hit", "bloodied")


# ---- What a pill does ---------------------------------------------------------------------------


def _packet(kind, count, sides):
    return dict(type="damage", applies_to="target", damage_types=[kind.lower()], dice=dict(count=count, sides=sides))


def _save(ability, fail, success=(), **more):
    return dict(type="save", ability=ability, dc="technique_save_dc", applies_to="target", on_fail=fail, on_success=list(success), **more)


def _fill(x, p, words):
    """The printed row with this pill's own dice, points, time, tier and Phase."""
    if isinstance(x, list):
        return [_fill(y, p, words) for y in x]
    if not isinstance(x, dict):
        return words.get(x, x) if isinstance(x, str) else x
    x = {k: _fill(v, p, words) for k, v in x.items()}
    if x.pop("pill", None):
        n, sides = p["dice"]
        x["flat"] = p["bonus"] + n * sides * p["maximum"]
        if not p["maximum"]:
            x["dice"] = dict(count=n, sides=sides)
    if "points" in x:
        x["flat"] = int(x.pop("points") * p["scale"])
    if "type" in x and x["type"] not in ("bearer_action", "if_target_state"):
        x.setdefault("applies_to", "target")
    return x


def pill_rows(p, sheet):
    """The effect rows of a pill, and whether nobody wants it."""
    if not p["tier"]:
        return [], False
    if p["mistake"]:
        mistake, side = RULES["mistakes"][p["virtue"]], "hot" if p["lean"] > 0 else "cold"
        rows, foe = mistake["fight"][side], side in mistake["foe"]
    elif p["recipe"]:
        rows, foe = RULES["recipes"][p["recipe"]].get("fight", []), False
    else:
        cell = CELLS[p["virtue"], p["tier"]]
        rows, foe = cell["fight"], cell["virtue"] in ("Binds", "Kills")
    saint = p["virtue"] == "Mends" and not p["recipe"] and _has(sheet, "medicine_saint")
    if saint:
        p = dict(p, bonus=p["bonus"] + _key(sheet))
    tier, kind = p["tier"], RULES["phases"][p["phase"]]["damage"].lower()
    words = {"$phase": kind, "$T": tier, "$Td8": f"{tier}d8", "$rounds": dict(kind="rounds", amount=tier),
             "$minutes": dict(kind="rounds", amount=10 * tier), "$time": dict(kind="rounds", amount=p["duration"])}
    rows = _fill(rows, p, words)
    if saint:
        rows.append(dict(type="advantage", roll_target=dict(kind="save", abilities=["CON"], next=True), applies_to="target",
                         duration="until_removed"))
    if p.get("second"):
        more, other = pill_rows(p["second"], sheet)
        rows, foe = rows + more, foe or other
    return rows, foe


def _half(rows):
    out = []
    for row in rows:
        row = dict(row)
        if "dice" in row:
            row["dice"] = dict(row["dice"], count=row["dice"]["count"] // 2)
        if "flat" in row and row["type"] in ("healing", "damage", "gain_resource", "temp_hp"):
            row["flat"] //= 2
        out.append(row)
    return out


def _dose(p, sheet):
    """One pill ready for a hand: its rows on its road, whom it reaches, and what the talents read of it."""
    raw, foe = pill_rows(p, sheet)
    road = RULES["roads"][p["road"]]
    how = road["fight"]
    if not raw or not how:
        return None
    eaten = how == "eat"
    lifted = [r for r in raw if r["type"] == "bearer_action"]
    plain = rows = [r for r in raw if r["type"] != "bearer_action"]
    if p["lean"] in (2, 3):
        rows = [*rows, _packet("fire", p["step"], 6)]
    if foe and not eaten and rows[0]["type"] != "save":
        rows = [_save("con", rows, [dict(type="half_damage")] if p["dice"] else [], disadvantage=p["disadvantage"])]
    if p["lean"] in (-2, -3):
        rows = [dict(type="state", name="a cold pill", label="A cold pill, not yet begun", applies_to="target",
                     expires_on="START_OF_TARGET_NEXT_TURN", on_expire=rows)]
    if how == "smoke":
        rows = [dict(type="if_target_state", otherwise=rows)]
    if how in LAID:
        dosed = rows

        def laid(*more):
            return dict(type="rider_damage_state", applies_to="target", name=p["name"], once=True,
                        duration="until_removed", **{how: [*dosed, *more]})

        rows = [laid()]
        for _ in range(p.get("hits", 1) - 1):
            rows = [laid(dict(rows[0], applies_to="self"))]
    if p["road"] == "Binds":
        rows = [*rows, dict(type="state", applies_to="target", name="the other half", duration="until_removed", ends_if_unconscious=True)]
    if eaten and road["targets"] > 1:
        rows = [*rows, dict(type="extra_targets", who="ally", count=road["targets"] - 1, range_ft=30, exclude_first=True, exclude_self=False, effects=rows)]
    strong = next((r for r in plain if r["type"] == "damage"), None)
    phase = RULES["phases"][p["phase"]]["damage"]
    worth = strong and strong.get("flat", 0) + ("dice" in strong and strong["dice"]["count"] * (strong["dice"]["sides"] + 1) / 2)
    return dict(
        rows=rows + lifted,
        listens=RULES["recipes"].get(p["recipe"], {}).get("listens", ()),
        target="CELL" if how == "smoke" else "HOSTILE_ENTITY" if foe and how == "throw" else "ALLY_OR_SELF",
        alchemy=dict(
            dose=True, eaten=eaten and not foe, foe=foe or p["mistake"], any=True, mouth=p["road"] == "Mends",
            held=foe and (eaten or how == "bloodied") and not p["mistake"], heals=p["virtue"] == "Mends", tier=p["tier"], half=_half(plain),
            # The Doctor Goes First: at least 10d10 of its Phase.
            sick=[strong if worth and worth >= 55 else _packet(phase, 10, 10), *(r for r in plain if r is not strong)],
        ),
    )


# ---- Before the first turn ------------------------------------------------------------------------


def carried(items):
    return next((i["record"].get("alchemy") for i in items if i["kind"] == "trades"), None)


def body(template, items):
    """What many pills and a burst did to the body. Maximum HP: ``trades.maximum_hp``."""
    a = carried(items)
    if not a:
        return template
    return template.model_copy(
        update={
            "armor_class": template.armor_class + 2 * (a["impurity"] >= 12),
            "speed_ft": max(0, template.speed_ft - 5 * ("Earth" in a["burns"])),
        }
    )


def _fires(a):
    """What each burning fire's Bite is: dice, colour, the Fight lines' rows and their odd ways."""
    out = []
    for f in a["fires"]:
        if _active(f, a["day"]):
            lines = [FIRES[name] for name in _lines(f, "fight")]
            odd = {}
            for line in lines:
                odd.update(line.get("bite", {}))
            out.append(dict(kind="cold" if FIRES[f["name"]]["temper"] < 0 else "fire", dice=BITE[f["stage"] - 1],
                            effects=[r for line in lines for r in line.get("effects", [])], **odd))
    return out


def gifts(items):
    """The abilities that the burning fires lend: their Fight lines that answer something."""
    a = carried(items)
    names = [name for f in a["fires"] if _active(f, a["day"]) for name in _lines(f, "fight")] if a else ()
    return {"alchemy.fire." + name: FIRES[name]["ability"] for name in names if "ability" in FIRES[name]}


def _each(rows, kind):
    """Every row of this kind, however deep."""
    if isinstance(rows, dict):
        if rows.get("type") == kind:
            yield rows
        rows = list(rows.values())
    if isinstance(rows, list):
        for row in rows:
            yield from _each(row, kind)


def buttons(actions, resources, passives, items, sheet, actor_id, numbers, primary, mechanics):
    from .factory_compiler import RESOURCE_IDS, _expected_damage
    from .gate2_runtime_models import ActionDefinition, EconomyKind, ResourceDefinition

    if ASPECT not in sheet.get("aspects_and_talents", {}).get("aspect_record_ids", []):
        return
    a = carried(items)
    saved = a is not None
    if not saved:
        a = _state({}, sheet)
    if not a["rank"]:
        return
    short = actor_id.split(".")[-1]
    fires = _fires(a)
    failed_save = dict(fires=fires, **next(row["temper"] for row in mechanics.values() if "temper" in row))
    spares = any(FIRES[f["name"]].get("spares") for f in a["fires"])

    def pool(key, n=1, maximum=1):
        resources.append(ResourceDefinition(resource_id=key, initial=n, maximum=maximum))

    def add(key, name, target, feet, effects, costs=(), economy="BONUS_ACTION", *, dc=None, radius=0, text="", alchemy=None, **params):
        source = f"action:typed.{short}.{key}"
        typed = dict(source=source, aspect=ASPECT, effects=effects, range_ft=feet, on_failed_save=failed_save,
                     numbers=dict(numbers, save_dc=dc or numbers["save_dc"]), duration=dict(kind="instant", concentration=False))
        if radius:
            typed["area"] = dict(shape="sphere", size_ft=radius)
        if spares:
            typed["hold_at_1hp"] = RULES["spares"]
        actions.append(
            ActionDefinition(
                source_definition_id=source, radius_ft=radius or None, display_name=name, owner_id=actor_id, economy=economy,
                resolution_kind="TYPED", target_kind=target, range_ft=feet, costs=costs,
                parameters=dict(typed=typed, expected_damage=_expected_damage(effects, typed["numbers"]),
                                **({"description": text} if text else {}), **({"alchemy": alchemy} if alchemy else {}), **params),
            )
        )

    stand = next(row for row in mechanics.values() if "stand" in row.get("workshop", {}))
    shop = stand["workshop"]
    thrown = set()
    for action in list(actions):
        typed = action.parameters.get("typed") or {}
        if typed.get("aspect") != ASPECT:
            continue
        typed["on_failed_save"] = failed_save
        if spares:
            typed["hold_at_1hp"] = RULES["spares"]
        for row in _each(typed["effects"], "bite"):
            row["fires"] = fires
        if saved:
            for row in _each(typed["effects"], "spend_resource"):
                if row["resource_id"].startswith(BELT):
                    pool(row["resource_id"])
        rule = dict(mechanics.get(typed.get("source"), {}).get("workshop", ()))
        for row in _each(typed["effects"], "belt_pill"):
            if not row.get("optional"):
                rule["pill"] = row["only"]
        if rule.get("fire") and not fires:
            actions.remove(action)
            continue
        if rule:
            action.parameters["alchemy"] = rule
        label = shop["throws"].get(typed.get("source")) or typed.get("option_label")
        if typed.get("source") in shop["throws"] and not action.costs and label not in thrown:
            thrown.add(label)
            ladle = action.target_kind == "ALLY_OR_SELF" or action.target_kind == "ALLY"
            how = shop["ladle" if ladle else "spit"]
            feet = how["pot"][0] + how["pot"][1]
            actions.append(
                action.model_copy(
                    update=dict(
                        source_definition_id=f"action:typed.{short}.pot.{label.replace(' ', '_')}", economy=EconomyKind.BONUS_ACTION,
                        display_name=how["name"] if ladle else f"{how['name']}: {label}", range_ft=feet, costs=((BOIL, how["boil"]),),
                        parameters=dict(deepcopy(action.parameters), typed=dict(deepcopy(typed), range_ft=feet), alchemy=dict(pot=how["pot"])),
                    )
                )
            )

    if _has(sheet, "pill_hall_traditionalist"):  # only the furnace still throws for it
        actions[:] = [x for x in actions if (x.parameters.get("typed") or {}).get("source") not in shop["throws"] or "pot" in x.parameters.get("alchemy", {})]
    ate, heard = {}, []

    def dose(key, p, price, count, maximum):
        ready = _dose(p, sheet)
        if not ready:
            return False
        pool(price, count, maximum)
        rows = ready["rows"]
        if saved and ready["target"] == "ALLY_OR_SELF":
            mark = f"{BELT}ate.{p['impurity']}.{p['virtue']}"
            ate[mark] = ate.get(mark, 0) + maximum
            rows = [*rows, dict(type="spend_resource", resource_id=mark, flat=1, applies_to="target", requires_state="self")]
        road = RULES["roads"][p["road"]]
        pair = a.get("virtue", {}).get("virtues", [])
        if p["virtue"] in pair and not p.get("second") and not p["mistake"] and not p["recipe"]:
            other = next(v for v in pair if v != p["virtue"])
            cell = CELLS[other, max(1, p["tier"])]
            second = _dose(dict(p, virtue=other, dice=cell["dice"], duration=cell["duration"] or 0), sheet)
            if second:
                rows = [*rows, dict(type="once_a_turn", key="thirteenth", effects=second["rows"])]
        for row in ready["listens"]:
            if row not in heard:
                heard.append(row)
                passives.append(dict(row, block="on_event", feature_id=ASPECT, name=p["name"], numbers=dict(numbers)))
        more = dict(player_only=True) if p["mistake"] and ready["alchemy"]["eaten"] else {}
        add("treasure.consumable.alchemy." + key, "Belt: " + p["name"], ready["target"], road["range"], rows, [(price, 1)],
            road["action"].upper(), dc=p["dc"], radius=road["area"], text=p["effect"], alchemy=ready["alchemy"], **more)
        return True

    twins = {}
    for p in a["belt"]:
        twins.setdefault(json.dumps({k: v for k, v in p.items() if k != "loop"}, sort_keys=True), []).append(p)
    for same in twins.values():
        loop = same[0]["loop"]
        dose(f"loop.{loop}", same[0], f"{BELT}loop.{loop}", len(same), len(same))

    passives.append(dict(block="on_event", event="initiative", by="self", feature_id=ASPECT, name="Alchemy", numbers=dict(numbers),
                         effects=_first(a, sheet, numbers, saved)))
    if saved:
        if a["impurity"] >= 9:
            pool(BELT + "hollow", 0 if a["used"].get("hollow") else 1)
            add("hollow", "The Hollow Fills", "SELF", 0, [dict(type="gain_resource", resource_id="cp", flat=2 * numbers["pb"],
                                                              applies_to="self")], [(BELT + "hollow", 1)], "NONE", free_primary=True)
        if "Wood" in a["burns"]:
            lots = next(i["record"]["lots"] for i in items if i["kind"] == "trades")
            for step in sorted({l["step"] for l in lots}):
                price = f"{BELT}raw.{step}"
                pool(price, n := sum(l["step"] == step for l in lots), n)
                add(f"raw.{step}", f"Eat a raw {RULES['grades'][step - 1]['grade']} Lot", "SELF", 0,
                    [dict(type="healing", dice=dict(count=step, sides=8), applies_to="self")], [(price, 1)], "ACTION")

    if a["furnace"]:
        pages, seen = {}, set()
        for i, page in enumerate(a["book"]):
            p = page["pill"]
            facts = p["virtue"], p["road"], p["step"], p["phase"]
            if p["virtue"] == "Feeds" or p["recipe"] or facts in seen:
                continue
            p = free_pill(page, numbers["cl"])
            if dose(f"fresh.{i}", dict(p, name=p["name"] + ", fresh"), f"{BELT}fresh.{i}", 0, numbers["pb"]):
                seen.add(facts)
                pool(f"{BELT}done.{i}.{numbers['cl']}", numbers["pb"], numbers["pb"])
                pages[str(i)] = p["name"]
        if pages:
            add("done", shop["done"]["name"], "SELF", 0, [dict(type="fill_loop", pages=pages, cl=numbers["cl"])],
                [(BOIL, shop["done"]["boil"])], alchemy=dict(pot=shop["done"]["pot"], loops=numbers["pb"]))
        pool(BOIL, 0, 3)
    for key, n in ate.items():
        pool(key, n, n)
    if a["furnace"] and not _hands(a):
        pool("resource:alchemy.place")
        if saved:
            pool(BELT + "crack")
        condition, obj = shop["stand"]
        if not saved:
            obj = dict(obj, on_destroyed=[])
        if a["furnace"]["spirit"] == "The Widow":
            obj = dict(obj, hp=(5 + a["furnace"]["scars"]) * numbers["cl"])
        add("place", POT, "CELL", stand["range"]["feet"], [condition, obj], [("resource:alchemy.place", 1)], cell_placement={})


def _first(a, sheet, numbers, saved):
    """What is already at work in the body when the fight starts: Impurity, Burns, a marriage, pills eaten earlier."""
    rule = {}
    bodies = RULES["bodies"]
    steps = [step for step in bodies["impurity"] if a["impurity"] >= int(step)]
    for part in [*(bodies["impurity"][s] for s in steps), *(bodies["burns"].get(b, {}) for b in a["burns"]),
                 *([bodies["married"]] if _hands(a) else [])]:
        rule.update(part)
    rows = []
    if rule:
        rows.append(dict(type="state", name="a body of pills", label="What the pills have made of you", rule=rule,
                         applies_to="self", duration="until_removed"))
    rows += [r for b in a["burns"] for r in bodies["glow"].get(b, [])]
    for eaten in a["active"]:
        if eaten["wait"]:
            continue
        p = dict(eaten["pill"], duration=int(eaten["hours"] * 600))
        found = _dose(p, sheet)["rows"] if p["road"] in ("Wakes", "Turns") and not p["mistake"] else pill_rows(p, sheet)[0]
        rows += [dict(r, applies_to="self") for r in found if r["type"] not in ("bearer_action", "healing", "gain_resource", "damage")]
    return rows


# ---- The effect kinds ------------------------------------------------------------------------------


def _doses(engine, actor, only):
    """The belt pills in reach of this hand."""
    catalog = (engine.action_catalog[key] for key in actor.action_ids if ".alchemy." in key)
    return [x for x in catalog if x.parameters.get("alchemy", {}).get(only) and engine._can_pay(actor, x.costs)]


def _put(x, words):
    """The rows a talent hangs on the pill it took: "$half", "$sick"."""
    if isinstance(x, list):
        return [z for y in x for z in (words[y] if isinstance(y, str) and y in words else [_put(y, words)])]
    return {k: _put(v, words) for k, v in x.items()} if isinstance(x, dict) else x


def belt_pill(ctx, row):
    """One pill from the belt, which ``only`` narrows: "eaten", "foe" (it kills or is a mistake) or "any". It works on the target as
    from the hand, unless the talent ``spend``s it; then come its own rows."""
    from .borrowed_abilities import _start, go_off
    from .save_context import pick
    from .typed_executor import run_effects

    e, actor = ctx.engine, ctx.actor
    target = row.get("applies_to") != "self" and ctx.target or actor
    found = {x.source_definition_id: x for x in _doses(e, actor, row["only"])}
    if not found:
        return
    hurt = target.current_hp * 2 <= target.maximum_hp
    best = sorted(found, key=lambda k: (found[k].parameters["alchemy"]["heals"] != hurt,
                                        found[k].parameters["alchemy"]["tier"] * (1 if row.get("cheapest") else -1)))
    chosen = pick(e, actor, "pill", ctx.action.display_name, best, labels={k: x.display_name for k, x in found.items()}, subject=target,
                  preferred=best[:1], optional=bool(row.get("optional")), choose="Choose the pill.")
    if not chosen:
        return
    action = found[chosen[0]]
    e._spend_costs(actor, action.costs, action.source_definition_id)
    if not row.get("spend"):
        go_off(ctx, action, _start(actor.position), [target], target.position)
    pill = action.parameters["alchemy"]
    run_effects(ctx, _put(row.get("then", []), {"$half": pill["half"], "$sick": pill["sick"], "$half_sick": _half(pill["sick"])}))


def fill_loop(ctx, row):
    """Done: one free pill from the book drops into an empty loop."""
    from .save_context import pick

    e, actor, pages = ctx.engine, ctx.actor, row["pages"]
    page = pick(e, actor, "page", ctx.action.display_name, list(pages), labels=pages, subject=actor, optional=False)[0]
    e._spend_resource(actor, f"{BELT}done.{page}.{row['cl']}", 1, ctx.source)
    e._gain_resource(actor, f"{BELT}fresh.{page}", 1, ctx.source)


def blow_missed(ctx, row):
    """The blow that has just struck the target never landed."""
    from .typed_executor import run_effects

    blow = next(x.payload for x in reversed(ctx.engine.events) if x.event_type == "DAMAGE_COMMITTED" and ctx.target.entity_id in x.target_ids)
    run_effects(ctx, [dict(type="healing", applies_to="target", flat=blow["hp_damage"])])


def rise(ctx, row):
    """Up ``feet`` on each of the bearer's turns, ``times`` times; nothing but the pill holds it there."""
    from .falling import displace
    from .typed_executor import run_effects

    displace(ctx.engine, ctx.target, row["feet"] // 5, ctx.source, settle_after=False)
    if row["times"] > 1:
        run_effects(ctx, [dict(type="general_flight", applies_to="target", speed_ft=5, expires_on="END_OF_TARGET_NEXT_TURN"),
                          dict(type="state", name="rising", label="Rising", applies_to="target", expires_on="START_OF_TARGET_NEXT_TURN",
                               on_expire=[dict(row, times=row["times"] - 1)])])


def bite_rows(ctx, fires):
    """The Fire's Bite of every fire, its Fight lines, and how far the Temper moves with them."""
    from .gate2_rolls import DiceSpec
    from .typed_executor import active

    rows, step = [], 0
    for f in fires:
        dice, who = f["dice"] + 2 * bool(active(ctx.engine, ctx.actor, "fire_out")), "target"
        if f.get("die"):
            roll = ctx.engine.roller.roll(DiceSpec(count=1, sides=f["die"]), actor_id=ctx.actor.entity_id, reason="FIRE_BITE")
            ctx.engine._record_roll(roll)
            dice *= 1 + (roll.total == f["die"])
            who = "self" if roll.total == 1 else who
        hurt = dict(_packet(f["kind"], dice, 6), applies_to=who, **({"ignore_resistance": True} if f.get("ignore_resistance") else {}))
        rows += [hurt, *f["effects"]]
        if f.get("heal"):
            rows.append(dict(type="healing", applies_to="self", formula="half_dealt"))
        if f.get("share"):
            rows.append(dict(type="extra_targets", who="hostile", count=2, within_ft_of_first=f["share"], half_damage=True, effects=[hurt]))
        step += f.get("temper", 0)
    return rows, step


def bite(ctx, row):
    from .typed_executor import run_effects

    rows, step = bite_rows(ctx, row["fires"])
    run_effects(ctx, [*rows, *([dict(type="temper", step=step)] if step else [])])


def occupants(ctx, row):
    """The same for others near the user's own object ``object``: allies who share, or more enemies for a larger furnace."""
    from .relation_models import opposed
    from .save_context import pick
    from .typed_executor import run_effects

    e, pot = ctx.engine, _pot_on_map(ctx.engine, ctx.actor)
    others = {
        x.entity_id: x.display_name
        for x in e.state.actors.values()
        if x.active
        and x is not ctx.target
        and (x.team_id == ctx.actor.team_id if row.get("allies") else opposed(ctx.actor, x))
        and e._distance_actor_to_cell(x, pot.position) <= row["reach"]
    }
    chosen = others and pick(e, ctx.actor, "object", ctx.action.display_name, list(others), labels=others, subject=ctx.target,
                             preferred=list(others), maximum=row["count"])
    for key in chosen or ():
        run_effects(ctx.on_hit_context(e.state.actors[key]), row["effects"])


def furnace_becomes(ctx, row):
    """Another size and hardness for the furnace on the map; a user who is its own furnace keeps its own."""
    for pot in _pots(ctx.engine, ctx.actor):
        hp = ctx.formula(row["hp"])
        ctx.engine._update_object(pot.model_copy(update={"maximum_hp": hp, "current_hp": hp, "ac": row.get("ac", pot.ac)}),
                                  ctx.source, ctx.actor.entity_id)


def fire_walk(ctx, row):
    """The user's area ``area`` goes up to ``distance_ft``: ``effects`` for each enemy on its way, and one ally there may swallow a pill."""
    from .gate2_engine import area_destinations, put_area
    from .relation_models import opposed
    from .save_context import pick
    from .typed_executor import run_effects
    from .zones import owned

    e, user = ctx.engine, ctx.actor
    for fire in owned(e, user, row["area"].lower()):
        cells, _ = area_destinations(e, fire, row["distance_ft"])
        bodies = [x for x in e.state.actors.values() if x.active and x is not user and not e._distance_actor_to_cell(x, fire.center) > row["distance_ft"]]
        ways = {}
        for cell in cells:
            way = {*e.grid.ray_cells(fire.center, cell), (cell.x, cell.y)} - {(fire.center.x, fire.center.y)}
            if met := [x for x in bodies if way & set(e._actor_cells(x))]:
                ways[f"{cell.x},{cell.y}"] = cell, met
        if not ways:
            return
        best = max(ways, key=lambda k: sum(opposed(user, x) for x in ways[k][1]))
        labels = {k: "Through " + ", ".join(x.display_name for x in met) + f" to ({k})" for k, (_, met) in ways.items()}
        cell, met = ways[pick(e, user, "fire", ctx.action.display_name, list(ways), labels=labels, subject=user, preferred=[best], optional=False)[0]]
        put_area(e, fire, cell, ctx.source)
        for x in met:
            run_effects(ctx.on_hit_context(x), row["effects"] if opposed(user, x) else
                        [dict(type="belt_pill", only="eaten", optional=True)])


def last_type(ctx, row):
    """Its ``effects`` with "$last" for the damage type that the target dealt last."""
    from .typed_executor import run_effects

    kind = next((e.payload["damage_type"].lower() for e in reversed(ctx.engine.events)
                 if e.event_type == "DAMAGE_COMMITTED" and e.actor_id == ctx.target.entity_id), "force")
    run_effects(ctx, _put(row["effects"], {"$last": [kind]}))


def keep_rows(ctx, row):
    """The user keeps these ``effects`` as its state ``state``; a row that only names the state spends them on the target."""
    from .typed_executor import CONDITION_PREFIX, active, run_effects

    if "effects" in row:
        ctx.engine._apply_condition(ctx.actor, CONDITION_PREFIX + "state." + row["state"], ctx.source, ctx.actor.entity_id, expires_on="UNTIL_REMOVED",
                                    data=dict(label=row["label"], rule={}, kept=row["effects"]))
    else:
        held = active(ctx.engine, ctx.actor, row["state"])
        ctx.engine._remove_condition_instance(ctx.actor, held.instance_id, held.source_definition_id)
        run_effects(ctx, held.data["kept"])


def in_place_of(ctx, row):
    """Its ``effects`` with another actor (``actor``: "target", or "giver" of the button pressed) or on the user itself (``target``: "user")."""
    from .typed_executor import run_effects

    if who := row.get("actor"):
        ctx = replace(ctx, actor=ctx.target if who == "target" else ctx.engine.state.actors[ctx.typed["giver"]])
    run_effects(ctx.on_hit_context(ctx.actor) if row.get("target") else ctx, row["effects"])


def _temper(ctx, step):
    """Move the target's Temper. Two steps from the middle it is ill for a minute, or until a save at the end of its turn; each
    further step the same way makes it worse, three times at most, and a step the other way cures it."""
    from .reaction_spent import take
    from .typed_executor import clock_expiry

    e, target = ctx.engine, ctx.target
    old = next((c for c in target.conditions.values() if c.condition_id == TEMPER), None)
    before = old.data["value"] if old else 0
    if not step:
        return
    if old:
        e._remove_condition_instance(target, old.instance_id, ctx.source)
    way = 1 if step > 0 else -1
    if abs(before) < 2 or before * way < 0 and abs(step) > 2:
        value = max(-2, min(2, before + step))
    else:
        value = way * min(5, abs(before) + min(2, abs(step))) if before * way > 0 else 0
    if not value:
        return
    data, worse = dict(value=value, label={-1: "Cool", 1: "Warm"}.get(value), rule={}), abs(value) - 2
    if worse >= 0:
        data.update(label=("Fever" if way > 0 else "Chill") + ("", ", worse", ", much worse", ", as bad as it gets")[worse], numbers=dict(ctx.numbers),
                    repeat_save=dict(ability="CON", when="end", dc=int(ctx.numbers["save_dc"])),
                    rule=dict(concentration_mode="DISADVANTAGE", no_reactions=True) if way > 0 else dict(speed_halved=True, no_bonus_actions=True))
    if worse > 0:
        data["ongoing_effects"] = [dict(type="damage", applies_to="target", flat=worse * ctx.numbers["pb"], damage_types=["fire" if way > 0 else "cold"])]
    e._apply_condition(target, TEMPER, ctx.source, ctx.actor.entity_id, data=data,
                       expires_on=clock_expiry(e, "one_minute") if worse >= 0 else "UNTIL_REMOVED")
    if value >= 2:
        take(e, target, ctx.source, lost=True)


def temper(ctx, row):
    """``step`` toward hot; ``choose`` lets the user say which way (4 steps: ill at once)."""
    from .save_context import pick

    step = row["step"]
    if row.get("choose"):
        names = {"hot": "Fever", "cold": "Chill"} if step > 1 else {"hot": "Warmer", "cold": "Colder"}
        step *= 1 if pick(ctx.engine, ctx.actor, "temper", ctx.action.display_name, list(names), labels=names, subject=ctx.target,
                          optional=False)[0] == "hot" else -1
    _temper(ctx, step)


def once_a_turn(ctx, row):
    from .effect_eligibility import once_gate
    from .typed_executor import run_effects

    if ctx.engine.state.current_actor_id == ctx.actor.entity_id and not once_gate(ctx.engine, ctx.actor, row["key"], "turn"):
        once_gate(ctx.engine, ctx.actor, row["key"], "turn", spend=True)
        run_effects(ctx, row["effects"])


# ---- The furnace on the map ------------------------------------------------------------------------


def _pots(engine, actor):
    from .object_interaction import set_up

    return [pot for pot in set_up(engine, actor, POT) if pot is not actor]


def _pot_on_map(engine, actor):
    """The user's Field Furnace: the one it set up, or itself while it is its own."""
    from .object_interaction import set_up

    return next(iter(set_up(engine, actor, POT)), None)


def _inside(engine, actor):
    for c in actor.conditions.values():
        if c.condition_id == "condition:typed.spatial_absence":
            action = engine.action_catalog.get(c.source_definition_id)
            if action and "inside" in action.parameters.get("alchemy", {}):
                return action


def _occupied(engine, actor):
    return any((inside := _inside(engine, x)) and inside.owner_id == actor.entity_id for x in engine.state.actors.values())


def available(engine, actor, candidate, action):
    rule = action.parameters.get("alchemy") if action else None
    if not rule:
        return None
    targets = [engine.state.actors[key] for key in candidate.target_ids]
    if rule.get("held") or rule.get("other") and actor in targets:
        return False
    if rule.get("dose") and not rule["mouth"] and any(not x.current_hp for x in targets):
        return False
    if rule.get("pill") and not _doses(engine, actor, rule["pill"]):
        return False
    if "loops" in rule and sum(n for k, n in actor.resources.items() if k.startswith((BELT + "loop.", BELT + "fresh."))) >= rule["loops"]:
        return False
    if reach := rule.get("pot"):
        pot = _pot_on_map(engine, actor)
        if not pot or engine._distance_actor_to_cell(actor, pot.position) > reach[0] or _occupied(engine, actor):
            return False
        if any(engine._distance_actor_to_cell(x, pot.position) > reach[1] for x in targets):
            return False
        if candidate.destination and engine._distance_actor_to_cell(actor, candidate.destination) > sum(reach):
            return False
        if rule.get("sizes") and any(x.size_category not in rule["sizes"] for x in targets):
            return False
    return None


def start(engine, actor):
    """The furnace's Boil at the start of its owner's turn, and what a prisoner suffers at the start of its own."""
    if (
        BOIL in actor.resources
        and (pot := _pot_on_map(engine, actor))
        and engine._distance_actor_to_cell(actor, pot.position) <= 30
        and not _occupied(engine, actor)
    ):
        court = max((engine.action_catalog[z.source_definition_id].parameters.get("alchemy", {}).get("boil", 1)
                     for z in engine.state.zones.values()
                     if z.active and z.owner_id == actor.entity_id and pot.position in z.affected_cells
                     and z.source_definition_id in engine.action_catalog), default=1)
        engine._gain_resource(actor, BOIL, court, "system:boil")
    if actor.conditions and (inside := _inside(engine, actor)):
        from .typed_executor import Context, run_effects

        ctx = Context(engine, engine.state.actors[inside.owner_id], inside, None, inside.parameters["typed"], [actor], actor)
        run_effects(ctx, [inside.parameters["alchemy"]["inside"], dict(type="temper", step=1)])


def failed(ctx, effects):
    """A creature failed a save against Alchemy: the Boil, the Bite and the Temper, before a fresh coat can be spent."""
    from .effect_eligibility import once_gate

    e, user = ctx.engine, ctx.actor
    if BOIL in user.resources and _pot_on_map(e, user) and not _occupied(e, user) and not once_gate(e, user, "boil", "round"):
        once_gate(e, user, "boil", "round", spend=True)
        e._gain_resource(user, BOIL, 1, ctx.source)
    kind = next((r["damage_types"][0].lower() for r in effects if r.get("damage_types")), "")
    rule = ctx.typed["on_failed_save"]
    step, extra = int(kind in rule["hot"]) - int(kind in rule["cold"]), []
    if rule["fires"] and e.state.current_actor_id == user.entity_id and not once_gate(e, user, "bite", "turn"):
        once_gate(e, user, "bite", "turn", spend=True)
        extra, more = bite_rows(ctx, rule["fires"])
        step += more
    extra.append(dict(type="temper", step=step))
    index = next((i for i, r in enumerate(effects) if r["type"] == "next_damage_taken_bonus"), len(effects))
    return [*effects[:index], *extra, *effects[index:]]


# ---- Back to the record ------------------------------------------------------------------------------


def settle(items, resource):
    """One committed spend of ``resource:item.alchemy.*``."""
    record = next(i["record"] for i in items if i["kind"] == "trades")
    a = record["alchemy"]
    what, _, rest = resource.removeprefix(BELT).partition(".")
    if what == "crack":
        p = a["furnace"]
        if p["name"] != "The Honest Kettle":
            p["cracks"] += 1
            if p["cracks"] > 2 * (p["step"] - 1):
                a["shard"] = p
                a["furnace"] = None
    elif what == "loop":
        first = next(p for p in a["belt"] if p["loop"] == int(rest))
        a["belt"].remove([p for p in a["belt"] if dict(p, loop=0) == dict(first, loop=0)][-1])
    elif what == "done":
        page, cl = map(int, rest.split("."))
        _loop(a, dict(free_pill(a["book"][page], cl), fresh=page))
    elif what == "fresh":
        a["belt"].remove(next(p for p in a["belt"] if p.get("fresh") == int(rest)))
    elif what == "ate":
        impurity, virtue = rest.split(".")
        a["impurity"] += int(impurity)
        a["dry"] = 0
        if virtue == "Opens":
            a["used"]["cp"] = True
    elif what == "hollow":
        a["used"]["hollow"] = True
    elif what == "raw":
        record["lots"].remove(next(l for l in record["lots"] if l["step"] == int(rest)))
