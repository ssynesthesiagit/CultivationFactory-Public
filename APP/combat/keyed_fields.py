"""Keyed fields. The roster, counters and opening snapshots travel with the zone."""

from path_keys import CP_POOLS
from . import zones
from .state_events import record_zone_update
from .save_context import pick
from .roll_modifiers import cp_pool


def fields(engine):
    for z in engine.state.zones.values():
        if z.active and "keys" in z.trigger_profile:
            yield z, z.trigger_profile["profile"]


def keyed(z, actor):
    return actor.entity_id in z.trigger_profile["keys"]


def occupants(e, z):
    return [a for a in e.state.actors.values() if a.active and zones.actor_inside_zone(e, a, z)]


def apply(e, z, target, effects):
    from .typed_executor import run_effects

    owner, source = e.state.actors[z.owner_id], z.source_definition_id
    ctx = zones.context(e, owner, source, z.trigger_profile["numbers"], [target], action=e.action_catalog.get(source) or zones._area_action(z, owner))
    run_effects(ctx, effects)


def saved(e, z, target, ability):
    dc = z.trigger_profile["numbers"]["save_dc"]
    roll = e._roll_save(target, ability, dc, z.source_definition_id)
    return roll is not None and roll.total >= dc


def open_field(ctx, z):
    from .needle import ask
    from .save_context import checkpoint_id, CHOICE

    e, owner, data = ctx.engine, ctx.actor, z.trigger_profile
    p = data["profile"]
    data["numbers"] = dict(data["numbers"], save_dc=max(p["minimum_dc"], ctx.numbers["save_dc"]))
    data["source_profile"]["save_dc"] = data["numbers"]["save_dc"]
    options = {a.entity_id: a.display_name for a in e.state.actors.values() if a.active}
    friends = [k for k in options if e.state.actors[k].team_id == owner.team_id][: p["key_limit"]]
    data["keys"] = ask(
        e,
        ctx.intent,
        checkpoint_id(e, "keys", owner.entity_id, owner.entity_id),
        owner,
        CHOICE + "keys",
        list(options),
        labels=options,
        name=data["name"],
        prompt=f"Who is keyed to {data['name']}? Choose up to {p['key_limit']}.",
        preferred=friends,
        automatic_options=friends,
        maximum=min(len(options), p["key_limit"]),
        default_count=len(friends),
        allow_decline=True,
    )
    names = ", ".join(options[k] for k in data["keys"]) or "nobody"
    eye = data["centre_object"]
    zones.note(
        e,
        ctx.source,
        owner,
        f"{owner.display_name} opens {data['name']}. Keyed: {names}. The eye has AC {eye['ac']} and {eye['hp']} Hit Points.",
    )
    conflicts = [
        old
        for old, _ in fields(e)
        if e.grid.distance_ft(old.center, z.center) <= old.trigger_profile["size_ft"] + data["size_ft"]
    ]
    for old, _ in list(fields(e)):
        if old in conflicts or old.owner_id == z.owner_id:
            zones.remove(e, old, "OVERLAP" if old in conflicts else "REPLACED")
    if conflicts:
        zones.note(e, ctx.source, owner, "The arrays overlap and both go out.")
        return False
    attach_layer(ctx, z)
    if p.get("restore_on_close"):
        data["opening"] = {
            a.entity_id: dict(place=a.position.model_dump(mode="json"), hit_points=a.current_hp)
            for a in occupants(e, z)
            if keyed(z, a)
        }
    if cycle := p.get("cycle"):
        (first,) = pick(e, owner, "season", data["name"], list(cycle), subject=owner, optional=False)
        data["next_phase"] = list(cycle).index(first)
    return True


def arrive(e, z):
    from . import summons
    from .typed_executor import ABSENT

    owner, data = e.state.actors[z.owner_id], z.trigger_profile
    p = data["profile"]
    if height := p.get("lift_ft"):
        shift(e, z, 0, 0, height // 5)
    if group := p.get("summon_group"):
        data["guards"] = summons.summon(e, owner, group, z.source_definition_id, beside=(z.center, data["size_ft"]))
        record_zone_update(e, z)
    if trap := p.get("imprison"):
        target = next((a for a in occupants(e, z) if a.position == z.center), None)
        if target is None or saved(e, z, target, trap["save"]):
            zones.remove(e, z, "SAVED")
            return
        data.update(captive=target.entity_id, failures=1, brief=target.current_hp > trap["hp_multiple"] * owner.current_hp)
        e._apply_condition(
            target,
            ABSENT,
            z.source_definition_id,
            z.owner_id,
            expires_on="UNTIL_REMOVED",
            data={"label": data["name"], "prison_zone": z.zone_id},
        )
        record_zone_update(e, z)
    if p.get("travel_to_anchor"):
        zones.note(
            e,
            z.source_definition_id,
            owner,
            "The table resolves travel to the last laid gate.",
            [a for a in occupants(e, z) if keyed(z, a)],
        )
        zones.remove(e, z, "SPENT")


def close(e, z):
    from . import former_states, life_state, summons

    data, owner = z.trigger_profile, e.state.actors[z.owner_id]
    if data["profile"].get("lift_ft"):
        shift(e, z, 0, 0, -z.center.z, settle=True)
    if data.get("layer"):
        for iid, c in list(owner.conditions.items()):
            if c.source_definition_id == z.source_definition_id and c.condition_id.startswith("condition:typed.state."):
                e._remove_condition_instance(owner, iid, z.source_definition_id)
    for k in data.get("guards", ()):
        if e.state.actors[k].active:
            summons.dismiss(e, e.state.actors[k], "AREA_ENDED")
    if k := data.get("captive"):
        target = e.state.actors[k]
        if data.get("sealed"):
            zones.note(e, z.source_definition_id, owner, f"{target.display_name} remains sealed inside the seed.")
        else:
            for iid, c in list(target.conditions.items()):
                if c.data.get("prison_zone") == z.zone_id:
                    e._remove_condition_instance(target, iid, z.source_definition_id)
    if opening := data.get("opening"):
        ctx = zones.context(e, owner, z.source_definition_id, data["numbers"])
        for k, then in opening.items():
            a = e.state.actors[k]
            if life_state.is_dead(a) or not a.current_hp:
                life_state._revive(e, a, then["hit_points"], ctx.source, actor_id=z.owner_id)
            for what in ("place", "hit_points"):
                former_states._restore(ctx, a, then, what, 0)


def paid(e, a, pool, amount):
    if pool not in CP_POOLS or not amount:
        return
    from .formation_gates import hostile_fields
    for z in hostile_fields(e, a, "grind"):
        if once(e, z, "grind"):
            owner = e.state.actors[z.owner_id]
            e._gain_resource(owner, cp_pool(owner), 2, z.source_definition_id)
    for z, p in fields(e):
        if (rate := p.get("healing_per_cp")) and not keyed(z, a) and zones.actor_inside_zone(e, a, z):
            recipients = [t for t in occupants(e, z) if keyed(z, t)]
            if recipients:
                e._heal(min(recipients, key=lambda t: t.current_hp), rate * amount, z.source_definition_id, z.owner_id)


def once(e, z, key):
    if z.trigger_profile.get(key) == e.state.round_number:
        return False
    z.trigger_profile[key] = e.state.round_number
    record_zone_update(e, z)
    return True


def intercept(e, target):
    for z, p in fields(e):
        if (
            p.get("intercept_hits")
            and keyed(z, target)
            and zones.actor_inside_zone(e, target, z)
            and once(e, z, "blocked:" + target.entity_id)
        ):
            zones.note(e, z.source_definition_id, z.owner_id, f"The attack hits a paper copy of {target.display_name}.")
            return True
    from .formation_laws import straw

    return straw(e, target)


def follow_hit(e, actor, target):
    for z, p in list(fields(e)):
        if (
            (hit := p.get("follow_hit"))
            and keyed(z, actor)
            and zones.actor_inside_zone(e, actor, z)
            and once(e, z, "followed")
        ):
            apply(e, z, target, [hit])


def divide(e, target, amount, kind, by, depth):
    for z, p in fields(e):
        if p.get("share_damage") and keyed(z, target) and zones.actor_inside_zone(e, target, z):
            others = [a for a in occupants(e, z) if a != target and keyed(z, a)]
            share, extra = divmod(amount, 1 + len(others))
            for i, a in enumerate(others, 1):
                if part := share + (i < extra):
                    e._commit_damage(
                        a,
                        part,
                        kind,
                        z.source_definition_id,
                        by,
                        None,
                        reaction_depth=depth + 1,
                        source_flags=("unreducible", "transferred"),
                    )
            return share + bool(extra)
    from .formation_people import divide as among_members

    return among_members(e, target, amount, by, depth)


def end_turn(e, a):
    for z, p in list(fields(e)):
        data = z.trigger_profile
        if data.get("captive") == a.entity_id:
            if data["brief"] or saved(e, z, a, p["imprison"]["save"]):
                zones.remove(e, z, "ESCAPED")
            else:
                data["failures"] += 1
                if data["failures"] >= p["imprison"]["failures"]:
                    data["sealed"] = True
                    record_zone_update(e, z)
                    zones.remove(e, z, "SEALED")
                else:
                    record_zone_update(e, z)
        if p.get("wrap_save") and not keyed(z, a) and zones.actor_inside_zone(e, a, z) and saved(e, z, a, p["wrap_save"]):
            data.setdefault("escaped", []).append(a.entity_id)
            record_zone_update(e, z)


def start_turn(e, z, a):
    data = z.trigger_profile
    p = data["profile"]
    owner = e.state.actors[z.owner_id]
    if a == owner:
        if feet := p.get("lift_ft"):
            steer(e, z, owner, feet)
        if cycle := p.get("cycle"):
            phase = list(cycle)[data["next_phase"]]
            data["next_phase"] = (data["next_phase"] + 1) % len(cycle)
            record_zone_update(e, z)
            zones.note(e, z.source_definition_id, owner, f"{phase} begins.")
            for t in occupants(e, z):
                if keyed(z, t) == (cycle[phase][0]["type"] == "healing"):
                    apply(e, z, t, cycle[phase])
        if move := p.get("reposition"):
            reposition(e, z, owner, move)
    if not zones.actor_inside_zone(e, a, z) or keyed(z, a):
        return
    if (n := p.get("drain_cp")) and (pool := cp_pool(a)) and not saved(e, z, a, p["drain_save"]):
        loss = min(n, a.resources[pool])
        if loss:
            e._spend_resource(a, pool, loss, z.source_definition_id)
            if (gain := cp_pool(owner)) and once(e, z, "regained"):
                e._gain_resource(owner, gain, loss, z.source_definition_id)


def reposition(e, z, owner, move):
    from .needle import cell_id
    from .movement_paths import to_nearest_space
    from .terrain_materials import placement_legal

    choices = {a.entity_id: a for a in occupants(e, z)}
    if not choices:
        return
    selected = pick(
        e,
        owner,
        "move_bodies",
        z.trigger_profile["name"],
        list(choices),
        subject=owner,
        maximum=min(len(choices), move["count"]),
        labels={k: a.display_name for k, a in choices.items()},
    )
    for k in selected:
        a = choices[k]
        if a.team_id != owner.team_id and saved(e, z, a, move["save"]):
            continue
        spaces = {
            cell_id(c): c
            for c in z.affected_cells
            if e.grid.distance_ft(a.position, c) <= move["feet"] and placement_legal(e, a, c)
        }
        if spaces and (to := pick(e, owner, "place_body", a.display_name, list(spaces), subject=a)):
            to_nearest_space(e, a, z.source_definition_id, by=owner, near=spaces[to[0]])


def attach_layer(ctx, z):
    """Borrow one compiled pattern, including its state for the ordinary pulse."""
    from .typed_executor import run_effects

    owner, e = ctx.actor, ctx.engine
    layers = {}
    for key in owner.action_ids:
        action = e.action_catalog[key]
        t = action.parameters.get("typed") or {}
        spec = t.get("zone_spec") or {}
        if t.get("option_label") and (spec.get("profile") or {}).get("counts_as") == "array":
            layers[key] = t
    if not layers:
        return
    chosen = pick(
        e,
        owner,
        "layer",
        "Add a Pattern Layer",
        list(layers),
        subject=owner,
        labels={k: t["option_label"] for k, t in layers.items()},
    )
    if not chosen:
        return
    t = layers[chosen[0]]
    data = z.trigger_profile
    data["profile"]["counts_as"] = "array"
    spec = t["zone_spec"]
    from copy import deepcopy

    for key in ("triggers", "inside"):
        data[key].extend(deepcopy(spec[key]))
    data["difficult"] = data.get("difficult") or spec.get("difficult")
    run_effects(ctx, [dict(row, duration="until_removed") for row in t["effects"] if row["type"] == "state"])
    data["layer"] = t["option_label"]


def attack_finished(e, actor):
    for z, p in fields(e):
        if (
            keyed(z, actor)
            and zones.actor_inside_zone(e, actor, z)
            and any(row.get("rule", {}).get("unseen_until_attack") for row in z.trigger_profile["inside"])
        ):
            z.trigger_profile.setdefault("revealed", {})[actor.entity_id] = actor.turns_started
            record_zone_update(e, z)
            zones.sync_inside(e, z.source_definition_id)


def confined(z, a):
    data = z.trigger_profile
    return a.entity_id in data.get("guards", ()) or (
        data["profile"].get("wrap_save") and not keyed(z, a) and a.entity_id not in data.get("escaped", ())
    )


def crossed(e, z, a, start, end):
    from .movement_paths import to_nearest_space

    if not confined(z, a):
        return
    if a.entity_id in z.trigger_profile.get("guards", ()):
        spot = start
    else:
        spot = min(z.affected_cells, key=lambda c: (c.x + end.x - 2 * z.center.x) ** 2 + (c.y + end.y - 2 * z.center.y) ** 2)
    to_nearest_space(e, a, z.source_definition_id, by=e.state.actors[z.owner_id], near=spot)


def shift(e, z, dx, dy, dz, *, settle=False):
    from .movement_paths import to_nearest_space

    owner = e.state.actors[z.owner_id]
    riders = occupants(e, z)

    def moved(c):
        return c.model_copy(update={"x": c.x + dx, "y": c.y + dy, "z": max(0, c.z + dz)})

    zones._recenter(e, z, moved(z.center), z.owner_id)
    for a in sorted(riders, key=lambda a: a.position.x * dx + a.position.y * dy, reverse=True):
        to_nearest_space(e, a, z.source_definition_id, by=owner, near=moved(a.position))
    if not settle:
        zones.sync_inside(e, z.source_definition_id)


def steer(e, z, owner, feet):
    from .needle import ask, cell_id, checkpoint_id
    from .save_context import CHOICE, intent_for

    here = z.center
    riders = occupants(e, z)
    options = {
        cell_id(c): c
        for c in e.grid.cells_in_radius(here, feet // 5)
        if all(e.grid.in_bounds((a.position.x + c.x - here.x, a.position.y + c.y - here.y)) for a in riders)
    }
    chosen = ask(
        e,
        intent_for(e),
        checkpoint_id(e, "steer", z.owner_id, z.owner_id),
        owner,
        CHOICE + "steer",
        list(options),
        name=z.trigger_profile["name"],
        prompt="Move the ground where?",
        allow_decline=True,
        default="decline",
    )
    if chosen:
        dest = options[chosen[0]]
        shift(e, z, dest.x - here.x, dest.y - here.y, 0)


def swallowed(e, target, kind, source, by, intent):
    from .formation_laws import veiled

    if veiled(e, target):
        return True
    action = e.action_catalog.get(source)
    area = action and (action.parameters.get("typed") or {}).get("area")
    for z, p in fields(e):
        if not zones.actor_inside_zone(e, target, z):
            continue
        if p.get("extinguish") and kind == "FIRE":
            return True
        if not p.get("absorb") or not keyed(z, target):
            continue
        enemy = e.state.actors.get(by)
        if kind != "LIGHTNING" and not (area and enemy and enemy.team_id != target.team_id):
            continue
        data = z.trigger_profile
        stamp = [intent.intent_id, source] if intent else [e.state.event_sequence, source]
        if stamp == data.get("swallowed"):
            return True
        if data.get("absorbed", 0) < p["absorb"]:
            data["swallowed"] = stamp
            data["absorbed"] = data.get("absorbed", 0) + 1
            record_zone_update(e, z)
            zones.note(
                e,
                z.source_definition_id,
                z.owner_id,
                f"{data['name']} swallows the blow ({data['absorbed']} of {p['absorb']}).",
            )
            return True
    return False


def charged(e, source):
    return next(
        (
            z
            for z, p in fields(e)
            if z.source_definition_id == source
            and z.trigger_profile.get("absorbed") == p["absorb"]
            and not z.trigger_profile.get("released")
        ),
        None,
    )


def release_action(base, p):
    from copy import deepcopy

    effect = deepcopy(p["release"])
    dice = effect["on_fail"][0]["dice"]
    dice["count"] *= p["absorb"]
    t = base.parameters["typed"]
    typed = {
        "source": t["source"],
        "ability": t["ability"],
        "numbers": dict(t["numbers"], save_dc=max(t["numbers"]["save_dc"], p["minimum_dc"])),
        "effects": [effect],
        "weapon": None,
        "range_ft": p["release_ft"],
        "duration": {"kind": "instant"},
    }
    return base.model_copy(
        update={
            "source_definition_id": base.source_definition_id + "#release",
            "display_name": "Release " + base.display_name,
            "target_kind": "HOSTILE_ENTITY",
            "radius_ft": None,
            "range_ft": p["release_ft"],
            "costs": (),
            "parameters": {
                "typed": typed,
                "field_release": base.source_definition_id,
                "expected_damage": dice["count"] * (dice["sides"] + 1) // 2,
            },
        }
    )


def recall(e, target):
    from .typed_reactions import can_react, spend_reaction
    from .needle import ask, checkpoint_id
    from .save_context import CHOICE, intent_for

    for z, p in list(fields(e)):
        opening = z.trigger_profile.get("opening")
        owner = e.state.actors[z.owner_id]
        if not opening or target.entity_id not in opening or not can_react(e, owner):
            continue
        if target.current_hp >= opening[target.entity_id]["hit_points"]:
            continue
        if ask(
            e,
            intent_for(e),
            checkpoint_id(e, "return", z.owner_id, target.entity_id),
            owner,
            CHOICE + "return",
            ["Return"],
            name=z.trigger_profile["name"],
            prompt="Spend your Reaction to return everyone now?",
            allow_decline=True,
            default="decline",
            automatic_options=["Return"] if not target.current_hp else [],
        ):
            if spend_reaction(e, owner, {"feature_id": z.source_definition_id}):
                zones.remove(e, z, "SPENT")
