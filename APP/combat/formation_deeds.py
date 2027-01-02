"""The great acts on an open ring: read it, name its gates, cut one out, open the ninth, and what the newer Patterns do with it."""

from dataclasses import replace

from . import keyed_fields, object_interaction, zones, formation_gates as gates
from .effect_endings import found
from .needle import cell_id, numbers_of
from .save_context import pick
from .state_events import record_zone_update
from .trades import formations as rules

PHASE_HARM = dict(zip(rules.PHASES, ("PIERCING", "FIRE", "BLUDGEONING", "SLASHING", "COLD")))


def enemies(e, z):
    return [a for a in keyed_fields.occupants(e, z) if gates.foe(e, z, a)]


def mine(ctx, feet=None):
    """The ring of the user's own that this act is for: the one with the most enemies in it, unless the user says otherwise."""
    e, owner = ctx.engine, ctx.actor
    open_rings = {z.zone_id: z for z in gates.own_rings(e, owner) if not {"people", "one"} & z.trigger_profile["ring"].keys()
                  and (feet is None or e._distance_actor_to_cell(owner, z.center) <= feet)}
    if not open_rings:
        zones.note(e, ctx.source, owner, "There is no open ring within reach.")
        return None
    best = max(open_rings, key=lambda k: len(enemies(e, open_rings[k])))
    key, = pick(e, owner, "ring_area", ctx.action.display_name, list(open_rings), subject=owner, optional=False, preferred=[best],
                automatic_options=[best], intent=ctx.intent,
                labels={k: f"{z.trigger_profile['name']} at {z.center.x},{z.center.y}" for k, z in open_rings.items()})
    return open_rings[key]


# ---- Read the Gates


def read(ctx, row):
    e, a = ctx.engine, ctx.actor
    near = {z.zone_id: z for z in gates.rings(e) if "one" not in z.trigger_profile["ring"]
            and e._distance_actor_to_cell(a, z.center) <= row["feet"] + 5 * z.radius_cells}
    if not near:
        return zones.note(e, ctx.source, a, "There is no open ring within reach.")
    strange = [k for k, z in near.items() if len(z.trigger_profile["ring"]["knows"].get(a.entity_id, ())) < 8] or list(near)
    key, = pick(e, a, "ring_area", ctx.action.display_name, list(near), subject=a, optional=False, preferred=strange[:1],
                automatic_options=strange[:1], intent=ctx.intent,
                labels={k: f"{e.state.actors[z.owner_id].display_name} at {z.center.x},{z.center.y}" for k, z in near.items()})
    z = near[key]
    r, gear = z.trigger_profile["ring"], gates.reader(e, a)
    dc, modes = r["dc"] + r["read_bonus"], ["DISADVANTAGE"] if r["temper"] == 0 else []
    total = gates.check(e, a, ctx.source, modes=modes)
    if total < dc and gear.get("counts") and not any(a.entity_id in other.trigger_profile["ring"].get("rerolled", ()) for other in gates.rings(e)) \
            and pick(e, a, "reread", "Count the doors again", ["Reroll"], subject=a):
        r.setdefault("rerolled", []).append(a.entity_id)
        total = gates.check(e, a, ctx.source, modes=modes)
    text = f"{total} against {dc}."
    if total >= dc:
        if a.entity_id != z.owner_id:
            r.setdefault("readers", []).append(a.entity_id)
        gates.learn(e, z, a)
        order = "backwards" if r["dir"] < 0 else "clockwise"
        text += f" Rest lies {rules.DIRECTIONS[r['rest']]}, and from there the ring runs {order}."
        if r["swap"]:
            text += f" {r['swap'][0]} and {r['swap'][1]} have changed places."
    zones.note(e, ctx.source, a, text)
    record_zone_update(e, z)


# ---- Name the Gate, One Door Is Real


def override(ctx, row):
    """Until the master's next turn every gate is the named one (``enemy``), or only one of them is a way out (``escape``)."""
    e, a = ctx.engine, ctx.actor
    if not (z := mine(ctx, row["feet"])):
        return
    r, inside = z.trigger_profile["ring"], enemies(e, z)
    empty = min(row["choices"], key=lambda g: sum(gates.gate(z, t.position) == g for t in inside))
    best = "Death" if row["override"] == "enemy" and any(t.entity_id not in r["death"] for t in inside) else empty if row["override"] == "escape" else "Harm"
    chosen, = pick(e, a, "ring_gate", ctx.action.display_name, row["choices"], subject=a, optional=False, preferred=[best],
                   automatic_options=[best], intent=ctx.intent)
    r.update(override=row["override"], chosen=chosen)
    for target in inside:
        if row.get("burst"):
            held = keyed_fields.saved(e, z, target, row["save"])
            gates.harm(e, z, target, gates.roll(e, z, *row["burst"]) // (1 + held))
        else:
            r["touched"].pop(target.entity_id, None)
            gates.resolve(e, z, target, chosen)
    record_zone_update(e, z)


def ring_action(ctx, row):
    read(ctx, row) if row.get("read") else override(ctx, row)


# ---- Cut a Gate Out


def ring_cut(ctx, row):
    """One gate is taken out of the ring with the ground and everybody in it, until the end of the master's next turn."""
    e, owner = ctx.engine, ctx.actor
    if not (z := mine(ctx, row["feet"])):
        return
    r, where = z.trigger_profile["ring"], {}
    for a in keyed_fields.occupants(e, z):
        where.setdefault(gates.gate(z, a.position), []).append(a)
    full = [g for g in rules.GATES if any(gates.foe(e, z, a) for a in where.get(g, ()))] or rules.GATES
    best = max(full, key=lambda g: sum(gates.foe(e, z, a) for a in where.get(g, ())))
    g, = pick(e, owner, "ring_gate", ctx.action.display_name, rules.GATES, subject=owner, optional=False, preferred=[best],
              automatic_options=[best], intent=ctx.intent, labels={k: f"{k} ({len(where.get(k, ()))} inside)" for k in rules.GATES})
    beside = [rules.GATES[(rules.GATES.index(g) + i) % 8] for i in (1, -1)]
    for a in where.get(g, ()):
        one = replace(ctx, targets=[a], target=a)
        if not gates.foe(e, z, a):
            if gates.pick(e, a, "stay_in", "The gate is cut out", ["Go with the ground"], subject=a, automatic=False,
                          prompt="Go with the ground, untouched, until it comes back? Decline to step out of it."):
                _run(one, [dict(type="spatial_absence", applies_to="target", duration="until_end_of_your_next_turn", incapacitated=True)])
            else:
                _out(e, z, a, beside)
        elif gates.formation_laws.saved(e, z, a, "CHA"):
            _out(e, z, a, beside)
            gates.harm(e, z, a, gates.roll(e, z, *row["dice"]) // 2)
        else:
            _run(one, [dict(type="spatial_absence", applies_to="target", duration="until_end_of_your_next_turn", incapacitated=True,
                            on_return=row["on_return"])])
    r["cut"] = dict(gate=g, turn=owner.turns_started)
    record_zone_update(e, z)


def _run(ctx, effects):
    from .typed_executor import run_effects

    run_effects(ctx, effects)


def _out(e, z, a, names):
    cells = gates.cells_of(e, z, names)
    if cells:
        gates.quietly(e, z, a, min(cells, key=lambda c: e.grid.distance_ft(c, a.position)))


def sew(e, z):
    """The end of a master's turn: a gate that was cut out on an earlier one is back."""
    r = z.trigger_profile["ring"]
    if e.state.actors[z.owner_id].turns_started > r["cut"]["turn"]:
        del r["cut"]
        record_zone_update(e, z)


# ---- The Gate Nobody Hung


def ring_ninth(ctx, row):
    e, owner = ctx.engine, ctx.actor
    if not (z := mine(ctx, row["feet"])):
        return
    z.trigger_profile["ring"]["ninth"] = dict(dice=row["dice"], through=[])
    record_zone_update(e, z)
    for a in keyed_fields.occupants(e, z):
        if e.grid.distance_ft(a.position, z.center) <= 10:
            through_the_ninth(e, z, a)


def through_the_ninth(e, z, a):
    """An ally may go back to this morning. An enemy has to, once for each use, unless it holds its ground or doesn't fit."""
    r, owner, source = z.trigger_profile["ring"], e.state.actors[z.owner_id], z.source_definition_id
    if a.entity_id in r["ninth"]["through"]:
        return
    if not gates.foe(e, z, a):
        rested = a.maximum_hp  # what a Long Rest leaves one with
        held = [iid for iid, c in a.conditions.items() if c.source_actor_id in e.state.actors and gates.foe(e, z, e.state.actors[c.source_actor_id])]
        if (held or a.current_hp < rested) and pick(e, a, "ninth", "The ninth gate", ["Go through"], subject=a,
                                                    prompt="Go through, and be as you were this morning?"):
            r["ninth"]["through"].append(a.entity_id)
            for kind, key, item in found(e, a, {"select": "hostile"}):
                if kind == "condition":
                    e._remove_condition_instance(a, key, source)
            e._heal(a, rested - a.current_hp, source, z.owner_id)
        return
    r["ninth"]["through"].append(a.entity_id)
    record_zone_update(e, z)
    held = gates.formation_laws.saved(e, z, a, "CHA")
    if not held and a.current_hp <= 2 * owner.current_hp:
        zones.note(e, source, a, f"{a.display_name} goes through the ninth gate, and wakes where it woke this morning.")
        keyed_fields.apply(e, z, a, [dict(type="leaves_fight", applies_to="target")])
    else:
        gates.harm(e, z, a, gates.roll(e, z, *r["ninth"]["dice"]) // (1 + held), "PSYCHIC")


# ---- Crack the Vein


def crack_lines(e, owner, row):
    """Every line from an Eye or a Node within reach: {label: squares}, {label: the enemies on it}."""
    foes = [a for a in e.state.actors.values() if a.active and a.team_id != owner.team_id]
    lines = {}
    for z in zones.owned(e, owner, "array"):
        for p in (post.position for post in object_interaction.standing_posts(e, z.zone_id)):
            if e._distance_actor_to_cell(owner, p) > row["feet"]:
                continue
            for d, (dx, dy) in zip(rules.DIRECTIONS, rules.OFFSETS):
                cells = [p.model_copy(update={"x": p.x + i * dx + k * dy, "y": p.y - i * dy + k * dx}) for i in range(1, row["length"] // 5 + 1) for k in (0, 1)]
                lines[f"{cell_id(p)} {d}"] = [c for c in cells if e.grid.in_bounds((c.x, c.y))]
    return lines, {k: [a for a in foes if any(e._distance_actor_to_cell(a, c) == 0 for c in cells)] for k, cells in lines.items()}


def ring_crack(ctx, row):
    """The ground opens along a line from the Eye or a Node."""
    e, owner = ctx.engine, ctx.actor
    lines, caught = crack_lines(e, owner, row)
    if not lines:
        return zones.note(e, ctx.source, owner, "No Eye or Node of yours is within reach.")
    best = max(lines, key=lambda k: len(caught[k]))
    way, = pick(e, owner, "crack_line", "Crack the Vein", list(lines), subject=owner, optional=False, preferred=[best], automatic_options=[best],
                intent=ctx.intent, labels={k: f"From {k.rsplit(' ', 1)[0]} to the {k.rsplit(' ', 1)[1]} ({len(caught[k])} enemies)" for k in lines})
    kit = gates.reader(e, owner)["kit"]
    types = list(dict.fromkeys(["FORCE", *(PHASE_HARM[l["phase"]] for l in kit["lots"].values())]))
    kind, = pick(e, owner, "crack_type", "What comes up", types, subject=owner, optional=False, intent=ctx.intent)
    n, sides = row["dice"]
    for a in caught[way]:
        held = e._roll_save(a, "DEX", ctx.numbers["save_dc"], ctx.source)
        amount = e.roller.roll(gates.DiceSpec(count=n + 2 * bool(kit["vein"]), sides=sides, modifier=0), actor_id=owner.entity_id, reason=ctx.source)
        e._record_roll(amount)
        e._commit_damage(a, amount.total // (1 + (held is not None and held.total >= ctx.numbers["save_dc"])), kind, ctx.source, owner.entity_id, None,
                         reaction_depth=0)
    if lines[way]:
        zones.place(e, owner, source=ctx.source, tag="crack", cells=lines[way], name="Cracked Vein", difficult="hostile", duration_rounds=10,
                    numbers=ctx.numbers)


# ---- the newer Patterns


def ring_wall(ctx, row):
    """Paper Wall: along the line between two neighbouring gates, from the Eye to the edge."""
    e, owner = ctx.engine, ctx.actor
    z = zones.owned(e, owner, "array")[0]
    foes = [a for a in e.state.actors.values() if a.active and a.team_id != owner.team_id]
    lines = {}
    for i, d in enumerate(rules.DIRECTIONS):  # between two gates one axis runs straight and the other leans by 22.5 degrees
        (ax, ay), (bx, by) = rules.OFFSETS[i + i % 2 - 8 * (i == 7)], rules.OFFSETS[i + 1 - i % 2]
        cells = [z.center.model_copy(update={"x": z.center.x + n * ax + round(n * 0.414) * (bx - ax), "y": z.center.y - n * ay - round(n * 0.414) * (by - ay)})
                 for n in range(1, z.radius_cells + 1)]
        lines[d] = [c for c in cells if zones.free_square(e, c)]
    between = {d: sum(any(c in cells for c in _sight(e, owner, a)) for a in foes) for d, cells in lines.items()}
    best = max(lines, key=between.get)
    way, = pick(e, owner, "wall_line", "Paper Wall", list(lines), subject=owner, optional=False, preferred=[best], automatic_options=[best],
                intent=ctx.intent, labels={d: f"Between {d} and {rules.DIRECTIONS[(i + 1) % 8]}" for i, d in enumerate(lines)})
    if lines[way]:
        zones.create(ctx, {**row["zone"], "cells": tuple(lines[way])}, at=lines[way][0])


def _sight(e, a, b):
    return [a.position.model_copy(update={"x": x, "y": y}) for x, y in e.grid.ray_cells(a.position, b.position)]


def ring_beads(ctx, row):
    """Counting Frame: every bead is a die."""
    e = ctx.engine
    z = next((z for z in gates.own_rings(e, ctx.actor) if z.trigger_profile["ring"].get("beads")), None)
    if z is None or not ctx.targets:
        return zones.note(e, ctx.source, ctx.actor, "The frame is empty.")
    r = z.trigger_profile["ring"]
    n, r["beads"] = r["beads"], 0
    record_zone_update(e, z)
    sides = 6 + 2 * sum(r["cl"] >= cl for cl in (5, 10, 15))
    for a in ctx.targets:
        gates.harm(e, z, a, gates.roll(e, z, n, sides) // (1 + gates.formation_laws.saved(e, z, a, "DEX")))


def ring_again(ctx, row):
    """Second Bell: the last gate that touched it rings again, all but Death."""
    e = ctx.engine
    for z in gates.own_rings(e, ctx.actor):
        last = z.trigger_profile["ring"].get("last", {})
        for a in ctx.targets:
            if (g := last.get(a.entity_id)) and g != "Death" and zones.actor_inside_zone(e, a, z):
                hits = z.trigger_profile["ring"]["touched"].get(a.entity_id, [])
                if g in hits:
                    hits.remove(g)
                gates.resolve(e, z, a, g)


# ---- what the computer expects of them


def prospects(e, a, row, known):
    """What an act on a ring would do now, for a computer: ``catches`` {enemy: expected damage}, ``ring_gain`` how much better
    the gates would stand (formation_gates.WORTH), ``reads`` whether there is a ring to read."""
    mean = lambda dice, times=1: dice[0] * times * (dice[1] + 1) // 2 * 3 // 4  # a save halves it about every other time
    kind, n = row["type"], rules.gate_dice(numbers_of(e, a)["cl"])
    if kind in ("ring_wall", "ring_step"):
        return {}
    if row.get("read"):
        return {"catches": {}, "reads": "rest" not in (gates.approach(e, a) or {"rest": 0})}
    if kind == "ring_crack":
        caught = crack_lines(e, a, row)[1]
        return {"catches": {t.entity_id: mean(row["dice"]) for t in max(caught.values(), key=len, default=())}}
    if kind == "ring_door":
        return {"catches": {t: mean(n, 4) for t in known}}
    if kind == "ring_people":
        members = len([t for t in gates.formation_people.drilled(e, a)]) + 1
        return {"catches": {t: mean(n, min(8, members) / 2) if members > 2 else 0 for t in known}}
    own = [z for z in gates.own_rings(e, a) if "one" not in z.trigger_profile["ring"]]
    if kind == "ring_people_turn":
        return {"catches": {}, "ring_gain": max((gates.formation_people.turn_gain(e, z) for z in own if "people" in z.trigger_profile["ring"]), default=0)}
    own = [z for z in own if "people" not in z.trigger_profile["ring"]]
    if kind == "ring_turn":
        r = own[0].trigger_profile["ring"] if own else None
        return {"ring_gain": max(gates.score(e, own[0], r["rest"] + i, r["dir"]) for i in (-1, 0, 1)) - gates.score(e, own[0], r["rest"], r["dir"])} if own else {}
    caught = {}
    for z in own:
        r, inside = z.trigger_profile["ring"], enemies(e, z)
        if kind == "ring_cut":
            full = {}
            for t in inside:
                full.setdefault(gates.gate(z, t.position), []).append(t)
            reached = {t.entity_id: mean(row["dice"]) for t in max(full.values(), key=len, default=())}
        elif kind == "ring_ninth":
            reached = {t.entity_id: t.current_hp if t.current_hp <= 2 * a.current_hp else mean(row["dice"]) for t in inside
                       if e.grid.distance_ft(t.position, z.center) <= 10}
        elif kind == "ring_beads":
            reached = {t.entity_id: mean([r.get("beads", 0), 6 + 2 * sum(r["cl"] >= cl for cl in (5, 10, 15))]) for t in inside}
        elif kind == "ring_again":
            reached = {t.entity_id: mean(n) for t in inside if r.get("last", {}).get(t.entity_id) == "Harm"}
        elif row.get("burst"):
            reached = {t.entity_id: mean(row["burst"]) for t in inside}
        else:
            reached = {t.entity_id: mean(n, 2 if t.entity_id in r["death"] else 4) for t in inside}
        caught = max(caught, reached, key=lambda c: sum(c.values()))
    return {"catches": caught}
