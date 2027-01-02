"""One continuing summon across changes of body. The owner's bond holds shared
progress and lifetime. Only a present body (or the wearer) supplies an origin."""

from __future__ import annotations

from . import summons
from .history_feed import note
from .needle import ask, checkpoint_id, cell_id, step_to, free_cells
from .read_queries import pure
from .relation_models import opposed

BOND = "condition:typed.state.summon_bond"
FORM = "condition:typed.state.called_form"


def families(ids, mechanics):
    for family, spec in summons.rules()["form_families"].items():
        if spec["source"] in ids:
            traits = {}
            for key in ids:
                row = mechanics.get(key, {}).get("form_trait", {})
                if row.get("family") == family:
                    traits.update(row)
            yield family, spec, traits


def compile_actions(actions, ids, mechanics, sheet):
    for family, spec, traits in families(ids, mechanics):
        for index, action in enumerate(actions):
            typed = action.parameters.get("typed") or {}
            if traits.get("cast_from") and any(e.get("family_hit") == family for e in typed.get("effects", ())):
                typed["effects"].append({"type": "origin_choice", "summon": family})
            for row in typed.get("effects") or ():
                if row.get("type") != "summon_form" or row["family"] != family:
                    continue
                numbers = typed["numbers"]
                op = row["operation"]
                if op == "change":
                    action.parameters["ai_state_transition"] = True
                action.parameters["summon_form"] = {**row, "traits": traits}
                if op in ("call", "change", "independent", "awaken", "wear"):
                    count, sides = dice_at(spec["dice"], numbers["cl"])
                    action.parameters["expected_damage"] = count * (sides + 1) // 2 + numbers["key_mod"]
                if row.get("price"):
                    price = summons._value(row["price"], numbers)
                    actions[index] = action.model_copy(update={"costs": ((action.costs[0][0], price),)})


def dice_at(table, level):
    return summons._dice(next(v for k, v in reversed(table.items()) if int(k) <= level))


def bond(owner):
    return next((c.data for c in owner.conditions.values() if c.condition_id == BOND), None)


def bonds(engine):
    for owner in engine.state.actors.values():
        if owner.primary_combatant and owner.conditions and (data := bond(owner)):
            yield owner, data


def origins(engine, owner, data):
    return [engine.state.actors[k] for k in data["bodies"]] if data["bodies"] else [owner]


def spec_of(data):
    return summons.rules()["form_families"][data["family"]]


def value(data, formula):
    return summons._value(formula, {**data["numbers"], "key": data["numbers"]["key_mod"]})


def has_rule(actor, key):
    return next((c.data["rule"][key] for c in actor.conditions.values() if c.data.get("rule", {}).get(key)), None)


def allowed(engine, actor, form):
    op = form["operation"]
    data = bond(actor)
    if op == "independent":
        return not any(b.active for b in summons.owned_by(engine, actor.entity_id, form["group"]))
    if op == "renew":
        return True
    if op == "call":
        return not data and not has_rule(actor, "cannot_call")
    if not data or data.get("awake"):
        return False
    if op == "change":
        return True
    return not data.get("wearing") and (op != "wear" or bool(data["bodies"])) and engine._distance_actor_to_actor(
        actor, origins(engine, actor, data)[0]
    ) <= form["reach"]


def free_change(engine, owner, form):
    data = bond(owner)
    if not data:
        return False
    traits = data["traits"]
    body = origins(engine, owner, data)[0]
    return (
        traits.get("first_free")
        and not data.get("previous")
        or has_rule(owner, "echo_arrival")
        or data["numbers"]["cl"] >= 21
        and engine._distance_actor_to_actor(owner, body) <= 30
        or bool(domain(engine, owner, data, body))
    )


def domain(engine, owner, data, body):
    name = data["traits"].get("domain")
    return next(
        (
            z
            for z in engine.state.zones.values()
            if name
            and z.active
            and z.owner_id == owner.entity_id
            and z.trigger_profile.get("name") == name
            and engine._in_zone(body, z)
        ),
        None,
    )


def pick(engine, owner, name, labels, *, select=None, optional=False, use=True, cells=None, count=1, says=None):
    result = ask(
        engine,
        getattr(engine, "_active_intent", None),
        checkpoint_id(engine, name, owner.entity_id),
        owner,
        "choice:needle.form",
        list(labels),
        labels=labels,
        name=name,
        prompt=says or name,
        required=not optional,
        allow_decline=optional,
        automatic=use,
        default="first" if use else "decline",
        preferred=[select] if select else [],
        minimum=count,
        maximum=count,
        space_cells=cells,
    )
    return result if count > 1 else next(iter(result), None)


def offer(engine, owner, data, key, name, cost=0, *, use=True, reaction=False):
    from .resource_costs import of
    from .typed_reactions import can_react

    if reaction and (not owner.reaction_available or not can_react(engine, owner)):
        return False
    pool = of(owner, at_least=cost)
    if cost and not pool:
        return False
    says = spec_of(data)["says"].get(key) if "family" in data else None
    if not pick(engine, owner, name, {key: name + (f" ({cost} CP)" if cost else "")}, optional=True, use=use, says=says):
        return False
    if cost:
        engine._spend_resource(owner, pool, cost, data["source"])
    if reaction:
        owner.reaction_available = False
    note(engine, data["source"], owner, f"{owner.display_name} chooses to {name[0].lower() + name[1:]}.")
    return True


def choose_cell(engine, owner, label, cells, preferred, optional=False):
    options = {cell_id(p): p for p in cells}
    chosen = pick(
        engine,
        owner,
        label,
        {k: f"({p.x}, {p.y})" for k, p in options.items()},
        select=cell_id(preferred),
        optional=optional,
        cells={k: p.model_dump(mode="json") for k, p in options.items()},
    )
    return options.get(chosen)


def move(engine, owner, mover, feet, source, *, away=True, optional=True, label="Move without provoking"):
    cells = free_cells(engine, mover, feet)
    foes = [a for a in engine.state.actors.values() if a.active and opposed(a, mover)]

    def score(p):
        distance = min((engine.grid.distance_ft(p, a.position) for a in foes), default=0)
        return (distance if away else -distance, cells[p])

    spot = choose_cell(engine, owner, label, cells, max(cells, key=score), optional)
    if spot:
        step_to(engine, mover, spot, source)


def place(engine, owner, body, action, reach, aim, center=None):
    from .cell_placement import legal

    plan = action.model_copy(
        update={"target_kind": "CELL", "range_ft": reach if center is None else 999, "parameters": {"cell_placement": {}}}
    )
    footprint = engine._footprint(body)
    cells = pure(lambda engine: [
        p
        for p in engine.grid.cells_in_radius(center or owner.position, reach // 5)
        if legal(engine, owner, plan, p, placement=(footprint, body), preview=True)
    ])(engine)
    if not cells:
        return None
    best = min(cells, key=lambda p: (engine.grid.distance_ft(aim, p), engine.grid.distance_ft(owner.position, p)))
    return choose_cell(engine, owner, f"Where does {body.display_name} appear?", cells, best)


def context(engine, owner, data, targets=(), *, caster=None):
    from .typed_executor import Context

    source = engine.action_catalog[data["source"]]
    return Context(
        engine,
        caster or owner,
        source,
        getattr(engine, "_active_intent", None),
        {"numbers": data["numbers"], "source": source.parameters["typed"]["source"], "duration": {"kind": "instant"}},
        list(targets),
        targets[0] if len(targets) == 1 else None,
    )


def nearby(engine, owner, body, radius, allies=False):
    return [
        a
        for a in engine.state.actors.values()
        if a.active and a is not body and opposed(a, owner) != allies and engine._distance_actor_to_actor(body, a) <= radius
    ]


def held(body, who):
    return any(c.source_actor_id == body.entity_id and c.condition_id.endswith(".grappled") for c in who.conditions.values())


def pulse(engine, owner, body, data, row, *, arriving=False):
    """Resolve a form's effects from its own footprint, with its owner's save DC."""
    from .typed_executor import run_effects, duration_expiry
    from .dynamic_size import CATEGORIES, current_category

    src = data["source"]
    if row.get("first_hit"):
        data["first_hit"] = row["first_hit"]
        return
    if row.get("ground_patch"):
        from .terrain_patches import create_patch

        create_patch(
            engine,
            owner_id=owner.entity_id,
            source=src,
            center=body.position,
            radius_ft=row["radius"],
            cells=engine.grid.cells_in_radius(body.position, row["radius"] // 5),
            effect={"difficult": "hostile", "duration": {"kind": "minutes", "amount": 1}},
            numbers=data["numbers"],
        )
        return
    targets = nearby(engine, owner, body, row["radius"], row.get("allies", False))
    if row.get("ground"):
        targets = [t for t in targets if not t.position.z]
    if row.get("maximum_size"):
        targets = [t for t in targets if CATEGORIES.index(current_category(engine, t)) <= CATEGORIES.index(row["maximum_size"])]
    if row.get("held"):
        targets = [t for t in targets if held(body, t) and t.entity_id != data.get("inside")]
    if row.get("one") and targets:
        key = pick(engine, owner, "Choose a creature", {a.entity_id: a.display_name for a in targets})
        targets = [engine.state.actors[key]]
    for index, target in enumerate(targets):
        if row.get("shield"):
            engine._grant_temp_hp(target, value(data, row["shield"]), src, owner.entity_id)
        if row.get("expose"):
            engine._add_modifier(
                target,
                src,
                "incoming_attack_mode",
                "SET",
                "ADVANTAGE",
                "NEXT_ATTACK",
                expires_on=duration_expiry(engine, {"kind": "minutes", "amount": 1}),
                source_actor_id=owner.entity_id,
            )
        if row.get("carry"):
            move(engine, owner, target, row["carry"], src, label="Where should the passenger land?")
        if row.get("throw"):
            release(engine, body, target, src)
            move(engine, owner, target, row["throw"], src, optional=False, label="Where should it land?")
        if row.get("throw") or row.get("die_damage"):
            count, sides = dice_at(spec_of(data)["dice"], data["numbers"]["cl"])
            run_effects(
                context(engine, owner, data, [target]),
                [harm(count if row.get("throw") else 1, sides, row.get("die_damage", "bludgeoning"))],
            )
        if row.get("effects"):
            caster = body if row.get("maximum_size") or row.get("push") else owner
            if arriving and not index and data["traits"].get("first_save") and row["effects"][0]["type"] == "save":
                engine._apply_condition(
                    target,
                    FORM + ".save",
                    src,
                    owner.entity_id,
                    expires_on=None,
                    data={"rule": {"save_against": {"mode": "DISADVANTAGE", "next": True}}},
                )
            run_effects(context(engine, owner, data, [target], caster=caster), row["effects"])


def harm(count, sides, kind="force"):
    return dict(type="damage", applies_to="target", dice=dict(count=count, sides=sides), damage_types=[kind])


def save(ability, fail, half=False):
    return dict(
        type="save",
        applies_to="target",
        ability=ability,
        dc="technique_save_dc",
        on_fail=fail,
        on_success=[{"type": "half_damage", "applies_to": "target"}] if half else [],
    )


def release(engine, body, target, source):
    for iid, c in list(target.conditions.items()):
        if c.source_actor_id == body.entity_id and (c.condition_id.endswith(".grappled") or c.data.get("engulfed")):
            engine._remove_condition_instance(target, iid, source)
            if c.data.get("engulfed"):
                engine._apply_condition(target, "condition:typed.prone", source, body.entity_id, expires_on=None)


def remove(engine, actor, kind, src):
    for iid, c in list(actor.conditions.items()):
        if c.condition_id == kind:
            engine._remove_condition_instance(actor, iid, src)


def departed(engine, body, destroyed=False):
    from .typed_executor import duration_expiry

    owner = engine.state.actors[body.owner_id]
    data = bond(owner)
    if not data or body.entity_id not in data["bodies"]:
        return
    src = data["source"]
    remove(engine, owner, BOND, src)
    for other in origins(engine, owner, data):
        for who in engine.state.actors.values():
            release(engine, other, who, src)
    if destroyed and (death := data["traits"].get("on_death")) and engine._distance_actor_to_actor(owner, body) <= 60:
        pulse(engine, owner, body, data, death)
        engine._apply_condition(
            owner,
            FORM + ".remains",
            src,
            owner.entity_id,
            expires_on=duration_expiry(engine, {"kind": "minutes", "amount": 1}),
            data={"label": "Gather the scattered remains", "rule": {"rebirth": data["traits"]["rebirth"]}},
        )


def dismiss(engine, owner, data, reason):
    if data["bodies"]:
        for body in origins(engine, owner, data):
            summons.dismiss(engine, body, reason)
    else:
        remove(engine, owner, BOND, data["source"])
        remove(engine, owner, FORM, data["source"])


def step_off(engine, owner, data):
    """A worn Shape has a body of its own again, beside its wearer."""
    remove(engine, owner, FORM, data["source"])
    data["bodies"] = data.pop("stored")
    data.pop("wearing")
    for body in origins(engine, owner, data):
        body.position = summons._free_anchor_near(engine, owner.position, engine.state.actors, engine._footprint(body))
        body.active = True
        body.summon["status"] = "present"


def show(engine, owner, data):
    """State on the card and state read by the rules come from the same stages."""
    spec, traits, n = spec_of(data), data["traits"], data["stage"]
    form = spec["forms"][data["group"]]
    stages = [] if data.get("wearing") else spec["stages"][:n]
    rule, names = {}, []
    for stage in stages:
        rule.update(stage.get("rule", {}))
        names.append(stage["name"] + " — " + stage["description"])
    if n == traits.get("peak") and not data.get("wearing"):
        rule["save_against"] = {"mode": "ADVANTAGE"}
    if types := [data[key] for key in ("element", "learned") if data.get(key)]:
        rule["damage_resistances"] = types
    speeds = {}
    bonus = sum(s.get("speed", 0) for s in stages)
    for group in (data["group"], data.get("secondary")):
        if not group:
            continue
        row = spec["forms"][group]
        for field in ("fly_speed_ft", "climb_speed_ft", "burrow_speed_ft", "swim_speed_ft"):
            if row.get(field):
                speeds[field] = max(speeds.get(field, 0), row[field] + bonus)
        if row.get("hover"):
            speeds["flight_hover"] = True
        if row.get("senses"):
            rule["senses"] = {**rule.get("senses", {}), **{r["sense"]: r["range_ft"] for r in row["senses"]}}
    data["rule"] = {}
    if traits.get("shared_sight") or n >= traits.get("mental", 99):
        data["rule"]["save_against"] = {
            "against": ["charmed", "frightened"] + (["possessed", "transformed"] if n >= traits.get("mental", 99) else [])
        }
    data.pop("share_family_senses", None)
    if data["bodies"] and (n or traits.get("shared_sight")):
        data.update(share_family_senses=data["family"], sense=spec["stages"][0]["share"], all_senses=traits.get("shared_sight"))
    if data.get("cloud"):
        rule["cloud_radius"] = traits["cloud_radius"]
    if traits.get("steady"):
        data["rule"].update(saves_against_it="DISADVANTAGE", saves_against_of=["grapple", "shove"])
    for body in origins(engine, owner, data):
        label = form["name"] + " · " + (f"{n} {spec['counter']}" + ("s" if n != 1 else "") if n else "unformed")
        card = {
            "label": label,
            "reading": " ".join(names),
            "rule": rule,
            **speeds,
            "ac": traits["peak_ac"] if n == traits.get("peak") else 0,
            "speed_delta": bonus,
        }
        if data.get("wearing"):
            card["rule"] = {}
            card["ac"] = 0
        elif data.get("element"):
            card["attack_types"] = [data["element"]]
        if data.get("imitated") and not data.get("wearing"):
            card["ac"] += max(0, data["copied_ac"] - body.armor_class)
            rule["damage_resistances"] = [*rule.get("damage_resistances", []), *data["copied_resist"]]
            rule["damage_immunities"] = data["copied_immune"]
            rule["disadvantage_from"] = data["imitated"]
            card["label"] += " · " + engine.state.actors[data["imitated"]].display_name
        if body.summon:
            body.summon.update(stage=n, openings=names)
        remove(engine, body, FORM, data["source"])
        engine._apply_condition(body, FORM, data["source"], owner.entity_id, expires_on=None, data=card, unavoidable=True)


def grow(engine, owner, data, steps=1, *, force=False):
    spec, traits = spec_of(data), data["traits"]
    body = origins(engine, owner, data)[0]
    for _ in range(steps):
        n = data["stage"]
        if n >= len(spec["stages"]):
            break
        stage = spec["stages"][n]
        if stage.get("awaken") and not force:
            enemies = nearby(engine, owner, body, spec["burst_radius"])
            if not offer(
                engine,
                owner,
                data,
                "wake",
                f"Open the {stage['name']} and wake",
                use=len(enemies) >= 2 or body.current_hp * 4 <= body.maximum_hp,
            ):
                break
        data["stage"] += 1
        note(engine, data["source"], owner, f"{body.display_name} gains {spec['counter']} {n + 1}, the {stage['name']}.")
        if traits.get("growth_shield") and owner.turn_flags.get("once_per_round:stage_shield") != engine.state.round_number:
            owner.turn_flags["once_per_round:stage_shield"] = engine.state.round_number
            engine._grant_temp_hp(owner, value(data, traits["growth_shield"]), data["source"], owner.entity_id)
        if stage.get("awaken"):
            data["awake"] = True
            if body is not owner:
                for origin in origins(engine, owner, data):
                    engine._heal(origin, origin.maximum_hp, data["source"], owner.entity_id)
                    origin.summon["commanded"] = True
            from .senses import perceives

            targets = [t for t in nearby(engine, owner, body, spec["fear"]) if perceives(engine, t, body)]
            from .typed_executor import run_effects

            for target in targets:
                run_effects(
                    context(engine, owner, data, [target]),
                    [
                        save(
                            "wis",
                            [
                                dict(
                                    type="condition",
                                    condition="frightened",
                                    applies_to="target",
                                    duration="one_minute",
                                    repeat_save={"ability": "WIS", "when": "end"},
                                )
                            ],
                        )
                    ],
                )
    show(engine, owner, data)


def resolve(ctx, row):
    from .gate2_engine import lose_hp

    engine, owner = ctx.engine, ctx.actor
    form = ctx.action.parameters["summon_form"]
    traits, op = form["traits"], row["operation"]
    old = bond(owner)
    if op == "awaken":
        old.update(extra=old["stage"], per_stage=row["per_stage"])
        grow(engine, owner, old, len(spec_of(old)["stages"]) - old["stage"], force=True)
        return
    if op == "wear":
        body = origins(engine, owner, old)[0]
        old.update(wearing=True, stored=old["bodies"], bodies=[])
        for key in old["stored"]:
            part = engine.state.actors[key]
            part.active = False
            part.summon["status"] = "worn"
        engine._grant_temp_hp(owner, body.current_hp // 2, ctx.source, owner.entity_id)
        show(engine, owner, old)
        return
    data = dict(family=row["family"], source=ctx.source, numbers=ctx.numbers, traits=traits, stage=0, bodies=[])
    spec = spec_of(data)
    from .ai_tactics import preferred_form
    from .target_knowledge import actors_for

    foes = [a for a in actors_for(engine, owner) if a.active and opposed(a, owner)]
    aim = min(foes, key=lambda a: a.current_hp).position if foes else owner.position
    if op == "independent":
        body = summons.owned_by(engine, owner.entity_id, row["group"])[0]
        spot = place(engine, owner, body, ctx.action, row["reach"], aim)
        if spot:
            if old:
                dismiss(engine, owner, old, "SUPERSEDED")
            body.team_id = owner.team_id
            arrive(engine, owner, data, body, spot)
            body.summon.update(checks=0, unbound=False, called_turn=owner.turns_started)
            pulse(engine, owner, body, data, summons.rules()["creatures"][row["group"]]["arrival"])
        return
    changing = op == "change"
    if changing and old.get("wearing"):
        step_off(engine, owner, old)
    forms = spec["forms"]
    known = list(forms)
    if traits.get("known"):
        study = next((c for c in owner.conditions.values() if c.data.get("known_forms")), None)
        if study is None:
            known = pick(
                engine, owner, "Choose the forms you know", {g: f["name"] for g, f in forms.items()}, count=traits["known"]
            )
            engine._apply_condition(
                owner,
                FORM + ".known",
                ctx.source,
                owner.entity_id,
                expires_on=None,
                data={"label": "Familiar forms", "known_forms": known},
            )
        else:
            known = study.data["known_forms"]
    choices = {k: forms[k] for k in known if not changing or k != old["group"]}
    preferred, aim = preferred_form(engine, owner, choices, foes, aim)
    labels = {key: f"{f['name']} — {f['summary']}" for key, f in choices.items()}
    group = pick(engine, owner, "Choose a form", labels, select=preferred)
    data.update(group=group, arrival=group, departure=group, label=spec["name"] + " · " + forms[group]["name"])
    bodies = summons.owned_by(engine, owner.entity_id, group)
    worn = traits.get("worn")
    reach = traits.get("reach", row["reach"]) if op != "renew" else row["reach"]
    if not worn:
        spot = place(engine, owner, bodies[0], ctx.action, reach, aim, ctx.intent.destination if op == "renew" else None)
        if not spot:
            return
    if (
        traits.get("compose")
        and not has_rule(owner, "composed")
        and offer(engine, owner, data, "compose", "Combine three forms", use=False)
    ):
        others = {k: forms[k]["name"] for k in known if k != group}
        data["arrival"] = pick(engine, owner, "Choose the arrival", others)
        others.pop(data["arrival"])
        data["departure"] = pick(engine, owner, "Choose the departure", others)
        engine._apply_condition(
            owner,
            FORM + ".composed",
            ctx.source,
            owner.entity_id,
            expires_on=None,
            data={"label": "Combined forms", "rule": {"composed": True}},
        )
    if traits.get("secondary") and offer(
        engine, owner, data, "secondary", "Add a second form", traits["secondary"], use=len(foes) > 1 and not changing
    ):
        data["secondary"] = pick(engine, owner, "Choose the second form", {k: forms[k]["name"] for k in known if k != group})
    if traits.get("elements"):
        data["element"] = pick(
            engine, owner, "Choose a damage type", {k: k.title() for k in traits["elements"]}, says=spec["says"]["element"]
        )
    if (
        traits.get("cloud")
        and forms[group].get("half_attacks")
        and offer(engine, owner, data, "cloud", "Spread into a cloud", traits["cloud"])
    ):
        data["cloud"] = True
    if (
        traits.get("imitate")
        and (seen := [a for a in foes if engine._distance_actor_to_actor(owner, a) <= 60])
        and offer(engine, owner, data, "imitate", "Copy an enemy", traits["imitate"], use=not changing and len(foes) == 1)
    ):
        key = pick(engine, owner, "Whose face?", {a.entity_id: a.display_name for a in seen})
        other = engine.state.actors[key]
        from .typed_reactions import defense_display

        defenses = defense_display(engine, other)
        dealt = {
            e.payload["damage_type"]
            for e in engine.events
            if e.actor_id == key and e.event_type == "DAMAGE_COMMITTED" and e.payload["hp_damage"] and key not in e.target_ids
        }
        if dealt:
            data["copied_type"] = pick(engine, owner, "Choose a damage type they have dealt", {k: k.title() for k in sorted(dealt)})
        data.update(
            imitated=key,
            copied_ac=other.armor_class + engine._ac_modifier(other),
            copied_resist=[r["damage_type"].upper() for r in defenses["resistances"] if "damage_type" in r],
            copied_immune=[r["damage_type"].upper() for r in defenses["immunities"] if "damage_type" in r],
        )
    revert = (
        changing
        and traits.get("revert")
        and not owner.turn_flags.get("reverted")
        and old.get("previous") == group
        and offer(engine, owner, data, "revert", "Return to the previous form without opening it", use=False)
    )
    if changing:
        before = origins(engine, owner, old)[0]
        pulse(engine, owner, before, old, forms[old["departure"]]["departure"])
        note(engine, ctx.source, owner, f"The {forms[old['group']]['name']} comes apart.")
        data.update(previous=old["group"], stage=old["stage"], deadline=old["deadline"])
        for field in ("wounded_round", "learned", "ally_round"):
            if field in old:
                data[field] = old[field]
        if not worn:
            data["hp"] = min(before.maximum_hp, before.current_hp + value(data, row["heal"]))
        if revert:
            owner.turn_flags["reverted"] = True
            if ctx.intent and ctx.intent.actor_id == owner.entity_id and not free_change(engine, owner, form):
                engine._gain_resource(owner, ctx.action.costs[0][0], 1, ctx.source)
        if traits.get("change_harm"):
            lose_hp(engine, owner, value(data, traits["change_harm"]), ctx.source)
    else:
        from .typed_executor import duration_expiry

        data["deadline"] = duration_expiry(engine, {"kind": "minutes", "amount": 1})
    if old:
        dismiss(engine, owner, old, "REPLACED")
    if worn:
        body = owner
        if not changing:
            engine._grant_temp_hp(owner, value(data, spec["base"]["hp"]) // 2, ctx.source, owner.entity_id)
    else:
        body = bodies[0]
        arrive(engine, owner, data, body, spot)
        if traits.get("divide") and offer(
            engine, owner, data, "divide", "Split into two bodies", traits["divide"], use=not changing
        ):
            other = place(engine, owner, bodies[1], ctx.action, 15, aim, spot)
            if other:
                arrive(engine, owner, data, bodies[1], other)
    engine._apply_condition(owner, BOND, ctx.source, owner.entity_id, expires_on=None, data=data)
    data = bond(owner)
    initial = row.get("initial", 0) or (6 if data["numbers"]["cl"] >= 40 else has_rule(owner, "rebirth") or 0)
    if not changing:
        remove(engine, owner, FORM + ".remains", ctx.source)
    grow(engine, owner, data, (0 if revert else traits.get("change_growth", 1)) if changing else initial)
    note(engine, ctx.source, owner, f"The {forms[group]['name']} gathers at ({body.position.x}, {body.position.y}).")
    for k in (data["arrival"], data.get("secondary")):
        if k:
            pulse(engine, owner, body, data, forms[k]["arrival"], arriving=True)
    if (
        changing
        and has_rule(owner, "echo_arrival")
        and not owner.turn_flags.get("echoed")
        and offer(engine, owner, data, "echo", "Repeat the arrival here")
    ):
        owner.turn_flags["echoed"] = True
        pulse(engine, owner, owner, data, forms[data["arrival"]]["arrival"], arriving=True)
    if (
        not worn
        and traits.get("exchange")
        and offer(engine, owner, data, "swap", "Trade places", traits["exchange"], use=owner.current_hp * 3 < owner.maximum_hp)
    ):
        swap(engine, owner, body, ctx.source)
    if changing and traits.get("change_step") and not owner.turn_flags.get("stepped_on_change"):
        owner.turn_flags["stepped_on_change"] = True
        move(engine, owner, owner, traits["change_step"], ctx.source)


def swap(engine, one, two, source):
    a, b = one.position, two.position
    step_to(engine, one, b, source)
    step_to(engine, two, a, source)


def arrive(engine, owner, data, body, spot):
    action = engine.action_catalog[data["source"]].model_copy(
        update={
            "target_kind": "CELL",
            "range_ft": 999,
            "parameters": {
                "cell_placement": {
                    "width_cells": engine._footprint(body).width_cells,
                    "height_cells": engine._footprint(body).height_cells,
                }
            },
        }
    )
    summons.summon(
        engine,
        owner,
        body.summon["group"],
        data["source"],
        destination=spot,
        action=action,
        slot=body,
        duration={"kind": "minutes", "amount": 1},
    )
    if "deadline" in data:
        body.summon["expires_on"] = data["deadline"]
    body.current_hp = data.get("hp", body.maximum_hp)
    data["bodies"].append(body.entity_id)


def strike(ctx, effect, dice, kinds):
    if effect.get("family_hit"):
        if enhanced := has_rule(ctx.actor, "enhance_shot"):
            dice = dice.model_copy(update={"count": enhanced["count"], "sides": enhanced["sides"]})
    elif data := bond(ctx.engine.state.actors[ctx.actor.owner_id]):
        bonus = sum(s.get("extra", 0) for s in spec_of(data)["stages"][: data["stage"]])
        dice = dice.model_copy(update={"count": dice.count + bonus + data.get("first_hit", 0)})
        if data.get("element"):
            kinds = [data["element"]]
    return dice, kinds


def after_hit(engine, actor, target, source, attack):
    from .typed_executor import run_effects
    from .gate2_engine import lose_hp

    action = engine.action_catalog.get(source)
    effects = action.parameters.get("typed", {}).get("effects", ()) if action else ()
    for owner, data in list(bonds(engine)):
        traits, spec = data["traits"], spec_of(data)
        body = origins(engine, owner, data)[0]
        if actor is owner and any(e.get("family_hit") == data["family"] for e in effects):
            if (
                traits.get("hit_growth")
                and not owner.turn_flags.get("hit_growth")
                and owner.current_hp > owner.proficiency_bonus
                and engine._distance_actor_to_actor(owner, target) <= 60
                and offer(engine, owner, data, "hit_growth", "Bore another opening", use=data["stage"] < 6)
            ):
                owner.turn_flags["hit_growth"] = True
                lose_hp(engine, owner, value(data, traits["hit_growth"]), source)
                grow(engine, owner, data)
            from .action_geometry import record_for

            origin = record_for(engine, actor, source)
            if (
                traits.get("cast_from")
                and origin
                and origin["id"] in data["bodies"]
                and engine._distance_actor_to_actor(engine.state.actors[origin["id"]], target) <= 5
            ):
                body = engine.state.actors[origin["id"]]
                move(engine, owner, body, traits["cast_from"], source, away=False)
        if actor.entity_id in data["bodies"]:
            data.pop("first_hit", None)
            if traits.get("peak") == data["stage"] and not actor.turn_flags.get("peak_step"):
                actor.turn_flags["peak_step"] = True
                move(engine, owner, owner, traits["peak_step"], source)
            if (
                traits.get("engulf")
                and held(actor, target)
                and not data.get("inside")
                and offer(engine, owner, data, "engulf", "Swallow the captive", traits["engulf"])
            ):
                data["inside"] = target.entity_id
                engine._apply_condition(
                    target,
                    FORM + ".inside",
                    source,
                    actor.entity_id,
                    expires_on=None,
                    data={
                        "engulfed": True,
                        "label": "Swallowed",
                        "rule": {
                            "speed_zero": True,
                            "attacks_have": "DISADVANTAGE",
                            "attacked_with": "ADVANTAGE",
                            "eyes_away": True,
                            "cover_except_source": 99,
                            "save_against": {"abilities": ["DEX"], "mode": "DISADVANTAGE"},
                        },
                    },
                )
            for key, kind in (("learn", data.get("learned")), ("imitate", data.get("copied_type"))):
                if kind:
                    run_effects(
                        context(engine, owner, data, [target], caster=actor), [harm(*summons._dice(traits[key + "_dice"]), kind)]
                    )
        elif (
            actor is owner
            and not data["bodies"]
            and not attack.get("ranged")
            and (data.get("wearing") or not owner.turn_flags.get("worn_hit"))
        ):
            owner.turn_flags["worn_hit"] = True
            count, sides = dice_at(spec["dice"], data["numbers"]["cl"])
            count = (
                1
                if data.get("wearing")
                else count + sum(s.get("extra", 0) for s in spec["stages"][: data["stage"]]) + data.pop("first_hit", 0)
            )
            run_effects(context(engine, owner, data, [target]), [harm(count, sides)])
        elif (
            actor is not owner
            and traits.get("ally_growth")
            and not opposed(actor, owner)
            and opposed(owner, target)
            and data.get("ally_round") != engine.state.round_number
            and engine._distance_actor_to_actor(body, target) <= traits["ally_growth"]
            and offer(engine, owner, data, "ally_growth", "Open on an ally’s hit")
        ):
            data["ally_round"] = engine.state.round_number
            grow(engine, owner, data)


def protect(engine, target, attacker, amount, source):
    from .gate2_engine import _roll

    for owner, data in bonds(engine):
        traits = data["traits"]
        if data.get("awake") or data.get("wearing"):
            continue
        if target.entity_id in data["bodies"] or (target is owner and traits.get("worn")):
            if spec_of(data)["forms"][data["group"]].get("half_attacks"):
                amount //= 2
            if (
                traits.get("intercept")
                and engine._distance_actor_to_actor(owner, target) <= 60
                and offer(
                    engine,
                    owner,
                    data,
                    "intercept",
                    "Change before the hit",
                    traits["intercept"],
                    use=amount >= target.current_hp,
                    reaction=True,
                )
            ):
                count, sides = dice_at(spec_of(data)["dice"], data["numbers"]["cl"])
                reduction = _roll(engine, owner.entity_id, f"{count}d{sides}", "REDUCTION") + value(data, "key")
                return target, max(0, amount - reduction), (owner, False)
        elif (
            traits.get("substitute")
            and data["bodies"]
            and not opposed(owner, target)
            and engine._distance_actor_to_actor(owner, target) <= 120
        ):
            if offer(
                engine,
                owner,
                data,
                "substitute",
                "Take the hit in their place",
                traits["substitute"],
                use=amount >= target.current_hp,
                reaction=True,
            ):
                body = origins(engine, owner, data)[0]
                swap(engine, target, body, source)
                return body, amount, (owner, True)
    return target, amount, None


def wounded(engine, target, attacker, amount, kind, attack, change):
    if amount and target.active and opposed(attacker, target):
        for owner, data in list(bonds(engine)):
            traits = data["traits"]
            if data.get("inside") == attacker.entity_id and target.entity_id in data["bodies"]:
                key = (engine.state.round_number, engine.state.current_actor_id)
                data["inside_damage"] = amount + (data.get("inside_damage", 0) if data.get("inside_turn") == list(key) else 0)
                data["inside_turn"] = list(key)
                if data["inside_damage"] >= value(data, "cl"):
                    release(engine, target, attacker, data["source"])
                    data.pop("inside")
            if (
                not data.get("wearing")
                and attack
                and attack.component == "primary"
                and target in origins(engine, owner, data)
                and data.get("wounded_round") != engine.state.round_number
            ):
                data["wounded_round"] = engine.state.round_number
                grow(engine, owner, data)
            if (
                traits.get("learn")
                and not opposed(target, owner)
                and engine._distance_actor_to_actor(owner, attacker) <= 60
                and kind != data.get("learned")
                and offer(engine, owner, data, "learn", f"Learn {kind.lower()} damage", traits["learn"], reaction=True)
            ):
                data["learned"] = kind
                show(engine, owner, data)
    if change and target.active and (data := bond(change[0])):
        owner, counter = change
        action = next(
            engine.action_catalog[k]
            for k in owner.action_ids
            if engine.action_catalog[k].parameters.get("summon_form", {}).get("operation") == "change"
        )
        ctx = context(engine, owner, {**data, "source": action.source_definition_id})
        resolve(ctx, action.parameters["summon_form"])
        if counter:
            extra_attacks(engine, origins(engine, owner, bond(owner))[0], 1, attacker)


def extra_attacks(engine, actor, count, foe=None):
    from .typed_executor import Context, block_attack

    for key in actor.action_ids:
        action = engine.action_catalog[key]
        typed = action.parameters.get("typed", {})
        attack = next((e for e in typed.get("effects", ()) if e["type"] == "attack"), None)
        if not attack or action.costs or action.economy.value != "ACTION":
            continue
        enemies = nearby(engine, actor, actor, action.range_ft or 5)
        if foe and foe not in enemies or not enemies:
            continue
        target = foe or min(enemies, key=lambda a: a.current_hp)
        ctx = Context(engine, actor, action, getattr(engine, "_active_intent", None), typed, [target], target)
        block_attack(ctx, {**attack, "count": count, "count_by_cl": []})
        return


def begin_turn(engine, actor):
    from .typed_executor import run_effects
    from .effect_endings import stored_token_due

    if not actor.active:
        return
    for owner, data in list(bonds(engine)):
        spec, traits = spec_of(data), data["traits"]
        if (
            actor is owner
            and not data["bodies"]
            and stored_token_due(engine, data["deadline"], owner.turn_flags, "summon_lifetime")
        ):
            dismiss(engine, owner, data, "DURATION_ENDED")
            continue
        if actor.entity_id == data.get("inside"):
            run_effects(context(engine, owner, data, [actor], caster=origins(engine, owner, data)[0]), [traits["inside_damage"]])
        for body in origins(engine, owner, data):
            if (
                data.get("cloud")
                and opposed(owner, actor)
                and engine._distance_actor_to_actor(body, actor) <= traits["cloud_radius"]
            ):
                run_effects(context(engine, owner, data, [actor]), [traits["cloud_damage"]])
            if body is not actor or data.get("wearing"):
                continue
            if zone := domain(engine, owner, data, body):
                cells = [
                    p
                    for p in zone.affected_cells
                    if engine.grid.volume_legal(
                        p, footprint=engine._footprint(actor), occupied_cells=engine._occupied_cells_except(actor.entity_id)
                    )
                ]
                if cells:
                    best = min(
                        cells,
                        key=lambda p: min(
                            (
                                engine.grid.distance_ft(p, a.position)
                                for a in engine.state.actors.values()
                                if a.active and opposed(a, owner)
                            ),
                            default=0,
                        ),
                    )
                    if spot := choose_cell(engine, owner, "Step across the domain", cells, best, True):
                        step_to(engine, body, spot, data["source"])
            for stage in spec["stages"][: data["stage"]]:
                if stage.get("regen") and actor.current_hp < actor.maximum_hp:
                    engine._heal(actor, value(data, stage["regen"]), data["source"], owner.entity_id)
                    if actor.summon:
                        summons.share_hp(engine, actor, data["source"])
            if data.get("awake") and actor.summon:
                actor.summon["commanded"] = True
                engine._apply_condition(
                    actor,
                    FORM + ".awake",
                    data["source"],
                    owner.entity_id,
                    expires_on="END_OF_CURRENT_TURN",
                    data={"label": "Awake", "rule": {"next_attack_count": spec["attacks"]}},
                )
    for body in summons.owned_by(engine, actor.entity_id):
        record = body.summon
        if body.active and record.get("binding") and not record.get("unbound") and record["called_turn"] < actor.turns_started:
            binding_check(engine, actor, body)


def binding_check(engine, owner, body):
    from .on_hit_data import roll_aspect
    from .gate2_engine import lose_hp

    record = body.summon
    rule = record["binding"]
    src = next(
        k for k in owner.action_ids if engine.action_catalog[k].parameters.get("summon_form", {}).get("group") == record["group"]
    )
    data = dict(source=src, numbers=engine.action_catalog[src].parameters["typed"]["numbers"])
    dc = rule["dc"] + record["checks"] * rule["step"]
    hp = value(data, rule["blood"])
    if value(data, "cl") >= 36 and any(
        z.active and z.owner_id == owner.entity_id and z.trigger_profile.get("name") == rule["domain"] and engine._in_zone(body, z)
        for z in engine.state.zones.values()
    ):
        return
    if owner.current_hp > hp and offer(
        engine, owner, data, "blood", f"Pay {hp} HP to hold the circle", use=dc >= 21 and owner.current_hp > 2 * hp
    ):
        lose_hp(engine, owner, hp, src)
        return
    record["checks"] += 1
    if roll_aspect(context(engine, owner, data), "Cultivation Check", dc, foe=body).total < dc:
        record["unbound"] = True
        body.team_id = "team:unbound." + body.entity_id.split(".")[-2]
        note(engine, src, owner, f"The circle breaks. {body.display_name} turns on the nearest creature.")


def finish_turn(engine, actor):
    from .typed_executor import run_effects

    for owner, data in list(bonds(engine)):
        spec, traits, src = spec_of(data), data["traits"], data["source"]
        body = origins(engine, owner, data)[0]
        if actor is not body:
            continue
        data.pop("first_hit", None)
        if not data.get("awake"):
            continue
        data.pop("awake")
        if body is owner:
            extra_attacks(engine, owner, spec["attacks"])
        count, sides = dice_at(spec["burst"], value(data, "cl"))
        damage = [harm(count + traits.get("extra_burst", 0), sides)]
        if extra := data.pop("extra", 0):
            damage.append(harm(extra, data["per_stage"]))
        note(engine, src, owner, f"{body.display_name} releases a burst of force.")
        for target in nearby(engine, owner, body, spec["burst_radius"]):
            run_effects(context(engine, owner, data, [target]), [save("dex", [*damage, *spec["burst_leaves"]], True)])
        permanent = value(data, "cl") >= 40
        if (
            permanent
            or traits.get("survive")
            and not has_rule(owner, "survived")
            and offer(engine, owner, data, "survive", "Stay after the burst")
        ):
            data["stage"] = traits.get("survive", 3)
            show(engine, owner, data)
            if not permanent:
                engine._apply_condition(
                    owner,
                    FORM + ".survived",
                    src,
                    owner.entity_id,
                    expires_on=None,
                    data={"label": "Survived the burst", "rule": {"survived": True}},
                )
        else:
            if body is owner:
                owner.temporary_hp = 0
                engine._apply_condition(
                    owner,
                    FORM + ".spent",
                    src,
                    owner.entity_id,
                    expires_on="END_OF_SELF_NEXT_TURN",
                    data={"label": "Spent", "rule": {"cannot_call": True}},
                )
            dismiss(engine, owner, data, "BURST")
