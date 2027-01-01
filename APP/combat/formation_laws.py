"""What a sealed page does while it lies in an array.

A page is data in ``combat/rules/formations.json``: ``does`` holds its Law, ``wished`` what changes when its Wish is met.
Both are facts the ring asks for (``clock``, ``salt``, ``shaft`` ...), rows for the map (``inside``) and one row per event:

    {"who": "enemy" | "ally" | "any", "gate": [...], "out": [...], "save": "CON", "touch": "Harm", "effects": [...],
     "do": a name of DOES, "limit": times a round, "fight": once a fight, "noted": only creatures on that list,
     "stay": turn ends in a row inside, "anywhere": also outside, "down": only at 0 Hit Points}

Events: enter, leave, start, end, owner_turn, pulsed, touched, harmed (it hurt an ally inside), hurts (it dealt damage from
inside), down (somebody fell to 0 inside), dies."""

from . import zones, object_interaction, keyed_fields, formation_gates as gates
from .needle import cell_id, numbers_of, step_to
from .movement_passage import incapacitated
from .roll_modifiers import cp_pool
from .save_context import pick
from .state_events import record_zone_update
from .stealth import INVISIBLE
from .trades import formations as rules


def is_kind(a, kinds):
    from .creature_types import matches

    return matches(a, kinds)


def fact(r, name, otherwise=None):
    return next((law[name] for law in r["laws"] if name in law), otherwise)


def ruled(e, z, a, word):
    """A word of the array's own inside rules that holds for this creature now."""
    return next((row["rule"][word] for row in z.trigger_profile.get("inside") or ()
                 if word in (row.get("rule") or {}) and zones.continuous_rule_applies(e, z, a, row)), None)


def settle(z):
    """Work out which Laws and Wishes hold, and what they change for everybody who stands inside."""
    r = z.trigger_profile["ring"]
    r["laws"] = [
        {"name": name, **page.get("does", {}), **(page.get("wished", {}) if r["active"].get(page.get("wish_gate"), {}).get("virtue") == page.get("wish_virtue", 0) else {})}
        for name, page in r["laid"].items()
    ]
    rows = [dict(row, page=True) for row in rules.RULES["inside"] if row.get("needs") is None or r.get(row["needs"])]
    rows += [dict(row, page=True) for law in r["laws"] for row in law.get("inside", ())]
    z.trigger_profile["inside"] = [row for row in z.trigger_profile.get("inside") or () if not row.get("page")] + rows


def happen(e, z, event, a, *, by=None, gate=None, start=None, inside=True):
    r = z.trigger_profile["ring"]
    for law in list(r["laws"]):
        row = law.get(event)
        if not row or not z.active:
            continue
        side = "enemy" if gates.foe(e, z, a) else "ally"
        if row.get("who", "any") not in ("any", side) or not inside and not row.get("anywhere"):
            continue
        here = gate or gates.gate(z, a.position)
        if "gate" in row and here not in row["gate"] or here in row.get("out", ()) or row.get("down") and a.current_hp:
            continue
        if "noted" in row:
            if a.entity_id not in r.get(row["noted"], ()):
                continue
            r[row["noted"]].remove(a.entity_id)
        if r.get("stay", {}).get(a.entity_id, 0) < row.get("stay", 0):
            continue
        if not free(e, z, f"{law['name']}:{event}", row):
            continue
        if row.get("save") and saved(e, z, a, row["save"]):
            continue
        if row.get("touch"):
            mode = row.get("mode")
            if row.get("unfought") and by is not None and fought(e, by):
                mode = None
            gates.resolve(e, z, a, row["touch"], mode=mode)
        if row.get("effects") and a.active:
            keyed_fields.apply(e, z, a, row["effects"])
        if row.get("do"):
            DOES[row["do"]](e, z, a, row, by=by, start=start)


def free(e, z, key, row):
    """``fight``: the first time only; ``limit``: so often each round."""
    counts = z.trigger_profile["ring"].setdefault("counts", {})
    if row.get("fight"):
        if key in counts:
            return False
        counts[key] = True
    elif limit := row.get("limit"):
        when, n = counts.get(key) or (0, 0)
        n = n if when == e.state.round_number else 0
        if n >= limit:
            return False
        counts[key] = [e.state.round_number, n + 1]
    return True


def saved(e, z, a, ability):
    r = z.trigger_profile["ring"]
    result = e._roll_save(a, ability, r["dc"], z.source_definition_id, extra_mode=gates.save_mode(e, z, a) if r["country"] else None)
    return result is not None and result.total >= r["dc"]


def fought(e, a):
    return any(ev.event_type == "ATTACK_ROLLED" and ev.actor_id == a.entity_id for ev in e.events)


# ---- laying a page


def lay(ctx, z, pages, costless, people=False):
    e, owner, r = ctx.engine, ctx.actor, z.trigger_profile["ring"]
    pool = cp_pool(owner)
    gone = gates.used(e, owner, "laid")
    ready = {
        name: page for name, page in pages.items()
        if name not in gone and (costless or page["cp"] <= owner.resources[pool]) and bool(page.get("does", {}).get("people")) == people
    }
    if not ready:
        return
    foes = [a for a in keyed_fields.occupants(e, z) if gates.foe(e, z, a)]
    best = sorted(ready, key=lambda name: -ready[name]["step"])[: r["seats"]] if foes else []
    chosen = gates.choose(
        e, owner, "lay_page", "Lay a diagram", ready, best, list(ready), intent=ctx.intent, maximum=min(len(ready), r["seats"]),
        labels={name: name if costless else f"{name} ({page['cp']} CP)" for name, page in ready.items()},
    )
    for name in chosen:
        page = ready[name]
        own = "lots" in page
        if not costless and page["cp"] > owner.resources[pool] or r["laid"] and (own or any("lots" in p for p in r["laid"].values())):
            continue
        if page["cp"] and not costless:
            e._spend_resource(owner, pool, page["cp"], ctx.source)
        r["laid"][name] = page
        if own:
            r["lots"] = {g: l for g, l in r["lots"].items() if "flag" in l} | page["lots"]
        if page["step"] == 5:
            r["deeds"].append("legendary")


def opened(ctx, z):
    """What a page puts on the ground at once."""
    e, owner, r = ctx.engine, ctx.actor, z.trigger_profile["ring"]
    if cells := fact(r, "second"):
        options = {cell_id(c): c for c in e.grid.cells_in_radius(z.center, 12)
                   if e.grid.distance_ft(z.center, c) > 5 * z.radius_cells}
        far = [a for a in e.state.actors.values() if a.active and gates.foe(e, z, a) and not zones.actor_inside_zone(e, a, z)]
        near = sorted(options, key=lambda k: min((e.grid.distance_ft(options[k], a.position) for a in far), default=0))
        chosen = pick(e, owner, "second_well", "The second ring", list(options), subject=owner, optional=False, preferred=near[:1],
                      automatic_options=near[:1], prompt="Where does the second ring lie?")
        c = options[chosen[0]]
        r["well"] = [c.x, c.y]
        z.affected_cells = tuple(dict.fromkeys((*z.affected_cells, *e.grid.cells_in_radius(c, cells))))
    if n := fact(r, "figures"):
        names = pick(e, owner, "figures", "The Scarecrow Watch", rules.GATES, subject=owner, optional=False, minimum=n, maximum=n,
                     preferred=["Rest", "Life", "Open"], automatic_options=["Rest", "Life", "Open"],
                     prompt="In which three gates do the straw figures stand?")
        r["straw"] = {}
        for g in names:
            obj = object_interaction.place(
                ctx, dict(name="Straw Figure", kind="figure", ac=10, hp="1", auxiliary=True, native_lifecycle=True),
                zone_ids=[z.zone_id], position=gates.node_at(z, g))
            r["straw"][g] = obj.object_id


def turned(e, z):
    """What goes round with the ring besides the Nodes."""
    r = z.trigger_profile["ring"]
    for g, oid in (r.get("straw") or {}).items():
        if not (obj := e.state.objects[oid]).destroyed:
            e._update_object(obj.model_copy(update={"position": gates.node_at(z, g)}), z.source_definition_id, z.owner_id)
    for key in r.get("pit", {}):
        a = e.state.actors[key]
        cells = gates.cells_of(e, z, ["Death"])
        if a.active and cells and gates.gate(z, a.position) != "Death":
            gates.quietly(e, z, a, min(cells, key=lambda c: e.grid.distance_ft(c, gates.node_at(z, "Death"))))


# ---- Patterns that bend attacks (inside rules ``long_way`` and ``decoy``)


def patterned(e, word):
    """(area, its row) for every standing area whose inside rules have this word."""
    return [(z, row) for z in e.state.zones.values() if z.active for row in z.trigger_profile.get("inside") or () if word in (row.get("rule") or {})]


def crossed(e, attacker, target):
    """Long Corridor: the name of a hostile array through which more than so many feet of this line run."""
    for z, row in patterned(e, "long_way"):
        if zones.continuous_rule_applies(e, z, attacker, row) and target.team_id != attacker.team_id:
            cells = {(c.x, c.y) for c in z.affected_cells}
            if 5 * sum(c in cells for c in e.grid.ray_cells(attacker.position, target.position)) > row["rule"]["long_way"]:
                return row["name"]


def hinders(e, attacker, target):
    """Names of the Patterns that give this attack Disadvantage."""
    names = [name] if (name := crossed(e, attacker, target)) else []
    for z, row in patterned(e, "decoy"):
        if (z.trigger_profile.get("decoy_round") != e.state.round_number and attacker.team_id != target.team_id
                and zones.actor_inside_zone(e, target, z) and not zones.actor_inside_zone(e, attacker, z)
                and zones.continuous_rule_applies(e, z, target, row)):
            names.append(row["name"])
    return names


def attacked(e, attacker, target):
    """Double in the Pond: the first attack of the round from outside has been made."""
    for z, _ in patterned(e, "decoy"):
        if attacker.team_id != target.team_id and zones.actor_inside_zone(e, target, z) and not zones.actor_inside_zone(e, attacker, z):
            z.trigger_profile["decoy_round"] = e.state.round_number
            record_zone_update(e, z)


# ---- what single Laws do


def shut(e, z, a):
    """Gates this creature can't enter: what a Wish closes, and a gate that has been cut out."""
    r = z.trigger_profile.get("ring")
    if not r or "laws" not in r:
        return []
    names = [r["cut"]["gate"]] if "cut" in r else []
    if (row := fact(r, "shut")) and is_kind(a, row["kinds"]):
        names.append(row["gate"])
    return names


def led_elsewhere(e, z, a, g):
    """The Bride's Seven Doors: an enemy that enters one gate comes out of another."""
    r, owner = z.trigger_profile["ring"], e.state.actors[z.owner_id]
    if not (n := fact(r, "bride")) or not gates.foe(e, z, a) or not free(e, z, "bride", {"limit": n}):
        return False
    options = {cell_id(c): c for c in gates.cells_of(e, z, [x for x in rules.GATES if x != g])}
    best = max(options, key=lambda k: gates.worth(e, z, a, gates.gate(z, options[k])), default=None)
    gain = best and gates.worth(e, z, a, gates.gate(z, options[best])) > gates.worth(e, z, a, g)
    chosen = gates.choose(e, owner, "bride", "The Bride's Seven Doors", options, [best] if gain else [], subject=a,
                          labels={k: f"{gates.gate(z, c)} at {c.x},{c.y}" for k, c in options.items()},
                          prompt=f"{a.display_name} enters {g}. Where does it come out?")
    if not chosen:
        z.trigger_profile["ring"]["counts"]["bride"][1] -= 1
        return False
    cell = options[chosen[0]]
    gates.quietly(e, z, a, cell)
    gates.resolve(e, z, a, gates.gate(z, cell))
    return True


def straw(e, target):
    """The Scarecrow Watch: whether a figure beside the ally takes the blow."""
    for z in gates.rings(e):
        r = z.trigger_profile["ring"]
        if gates.foe(e, z, target):
            continue
        for g, oid in (r.get("straw") or {}).items():
            obj = e.state.objects[oid]
            if obj.destroyed or e._distance_actor_to_cell(target, obj.position) > 5 or gates.roll(e, z, 1, 6) > 3:
                continue
            e._update_object(obj.model_copy(update={"destroyed": True, "current_hp": 0}), z.source_definition_id, z.owner_id)
            zones.note(e, z.source_definition_id, e.state.actors[z.owner_id], f"The blow goes into the straw figure beside {target.display_name}.")
            attacker = e.state.actors.get(getattr(e._active_intent, "actor_id", None))
            if attacker and fact(r, "straw_frightens"):
                gates.resolve(e, z, attacker, "Fright")
            return True
    return False


def veiled(e, target):
    """The Widow's Veil: nobody's blow reaches an ally that lies at 0 Hit Points inside."""
    return not target.current_hp and any(
        fact(z.trigger_profile["ring"], "veil") and not gates.foe(e, z, target) and zones.actor_inside_zone(e, target, z)
        for z in gates.rings(e))


def sitting(e, z):
    """Nobody in the Chair: whether its master sits, or sits down now for 10 feet of movement."""
    r, owner = z.trigger_profile["ring"], e.state.actors[z.owner_id]
    if not fact(r, "no_eye"):
        return False
    if r.get("seated"):
        return True
    if (owner.movement_remaining_ft < 10 or e._distance_actor_to_cell(owner, z.center) > 5
            or not gates.choose(e, owner, "chair", "The empty chair", ["Sit down"], prompt="Sit down in the chair for 10 feet of movement?")):
        return False
    owner.movement_remaining_ft -= 10
    if owner.position != z.center and zones.free_square(e, z.center):
        gates.quietly(e, z, owner, z.center)
    listed(e, z, "seated", [owner.entity_id])
    return True


def stand_up(e, z, owner):
    """The start of its master's turn: get up from the chair, or stay."""
    if z.trigger_profile["ring"].get("seated") and gates.choose(e, owner, "stand_up", "The chair", ["Get up"], prompt="Get up from the chair?"):
        listed(e, z, "seated", [])


def listed(e, z, name, who):
    """Put creatures on one of the ring's lists; the inside rows with this ``listed`` name follow."""
    z.trigger_profile["ring"][name] = who
    record_zone_update(e, z)
    zones.sync_inside(e, z.source_definition_id)


def fall_in(e, z, a):
    """The Well-Digger's Mistake: down the shaft. It goes round with the ring, and who can fly leaves it at once."""
    r = z.trigger_profile["ring"]
    if a.entity_id in r.get("pit", {}):
        return
    gates.harm(e, z, a, gates.roll(e, z, 3, 6), "BLUDGEONING")
    if a.active:
        listed(e, z, "pit", {**r.get("pit", {}), a.entity_id: fact(r, "shaft")})


def climb(e, z, a):
    """The end of its turn in the shaft: half its Speed upwards."""
    from .ability_checks import ability_modifier, skill_bonus
    from .movement_speeds import speed

    r = z.trigger_profile["ring"]
    if incapacitated(a):
        return
    up = a.speed_ft // 2
    if speed(e, a, "fly"):
        up = r["pit"][a.entity_id]
    elif dc := fact(r, "shaft_check"):
        result = e.roll_check(modifier=skill_bonus(e, a, "Athletics", ability_modifier(a, "STR", engine=e)), actor_id=a.entity_id,
                              reason=z.source_definition_id, ability="STR")
        e._record_roll(result)
        up *= result.total >= dc
    left = r["pit"][a.entity_id] - up
    zones.note(e, z.source_definition_id, a, f"{a.display_name} climbs out of the shaft." if left <= 0 else f"{a.display_name} is {left} feet down in the shaft.")
    listed(e, z, "pit", {key: feet for key, feet in {**r["pit"], a.entity_id: left}.items() if feet > 0})


def grow(e, z, a, row, **_):
    """The City That Ate Its Wall."""
    if z.radius_cells < 24:
        z.radius_cells = min(24, z.radius_cells + row["cells"])
        z.trigger_profile["size_ft"] = z.radius_cells * 5
        z.affected_cells = zones.area_cells(e, z)
        record_zone_update(e, z)
        zones.sync_inside(e, z.source_definition_id)
    for eye in object_interaction.standing_posts(e, z.zone_id):
        if row.get("eye") and not object_interaction.bound(eye).get("auxiliary"):
            e._update_object(eye.model_copy(update={"current_hp": min(eye.maximum_hp, eye.current_hp + row["eye"])}),
                             z.source_definition_id, z.owner_id)


def toll(e, z, a, row, **_):
    pool = cp_pool(a)
    if pool and a.resources[pool]:
        e._spend_resource(a, pool, 1, z.source_definition_id)
    else:
        gates.harm(e, z, a, gates.roll(e, z, 2, 8))
    if row.get("gain") and keyed_fields.once(e, z, "toll"):
        owner = e.state.actors[z.owner_id]
        e._gain_resource(owner, cp_pool(owner), 1, z.source_definition_id)


def owe(e, z, a, row, **_):
    debts = z.trigger_profile["ring"].setdefault("debts", [])
    if a.entity_id not in debts:
        debts.append(a.entity_id)
        record_zone_update(e, z)


def frame(e, z, owner, row, **_):
    """The Debt Collector's Wish: an ally bleeds a little, and an enemy owes it."""
    r = z.trigger_profile["ring"]
    inside = keyed_fields.occupants(e, z)
    friends = [a for a in inside if not gates.foe(e, z, a)]
    enemies = {a.entity_id: a.display_name for a in inside if gates.foe(e, z, a) and a.entity_id not in r.get("debts", ())}
    pb = numbers_of(e, owner)["pb"]
    strong = [a for a in friends if a.current_hp > 4 * pb]
    chosen = friends and gates.choose(
        e, owner, "frame", "Say that the enemy did it", enemies, list(enemies)[:1] if strong else [], labels=enemies,
        prompt=f"Hurt an ally for {pb} and lay it at an enemy's door?")
    if chosen:
        who = {a.entity_id: a.display_name for a in friends}
        victim, = pick(e, owner, "framed_ally", "Who bleeds", list(who), subject=owner, labels=who, optional=False,
                       preferred=[max(friends, key=lambda a: a.current_hp).entity_id])
        gates.harm(e, z, e.state.actors[victim], pb)
        owe(e, z, e.state.actors[chosen[0]], row)


def other_well(e, z, a, row, **_):
    """Two Wells: from the Rest of one ring into the Rest of the other, for 5 feet."""
    r = z.trigger_profile["ring"]
    if e.state.current_actor_id != a.entity_id or a.movement_remaining_ft < 5:
        return
    far = {cell_id(c): c for c in gates.cells_of(e, z, ["Rest"]) if e.grid.distance_ft(c, a.position) > 5 * z.radius_cells}
    if chosen := gates.choose(e, a, "other_well", "The other well", far, prompt="Step into the Rest of the other ring for 5 feet?"):
        a.movement_remaining_ft -= 5
        gates.quietly(e, z, a, far[chosen[0]])


def smuggle(e, z, a, row, **_):
    """The Smuggler's Turnstile: gone from sight until it attacks; the Wish lets it out of whichever edge it likes."""
    z.trigger_profile["ring"].setdefault("smuggled", []).append(a.entity_id)
    edge = {(c.x, c.y) for c in z.affected_cells}
    out = {cell_id(n): n for c in z.affected_cells for n in e.grid.cells_in_radius(c, 1)
           if (n.x, n.y) not in edge and zones.free_square(e, n)} if row.get("any_edge") else {}
    if chosen := gates.choose(e, a, "any_edge", "Come out elsewhere", out, prompt="Come out of another edge of the array?"):
        gates.quietly(e, z, a, out[chosen[0]])


def seen(e, z, a):
    """A smuggled ally has attacked."""
    z.trigger_profile["ring"]["smuggled"].remove(a.entity_id)
    for iid, c in list(a.conditions.items()):
        if c.condition_id == INVISIBLE and c.source_definition_id == z.source_definition_id:
            e._remove_condition_instance(a, iid, z.source_definition_id)


def block_back(e, z, a, row, start=None, **_):
    """The Drover's Pen: who is blocked on the way out has not left."""
    held = any((c.data.get("rule") or {}).get("speed_zero") and c.source_definition_id == z.source_definition_id for c in a.conditions.values())
    if held and a.active and zones.free_square(e, start):
        gates.quietly(e, z, a, start)


def steady(e, z, a, row, **_):
    from .life_state import stabilize

    stabilize(e, a, z.source_definition_id)


def under_the_veil(e, z, a, row, **_):
    healed = z.trigger_profile["ring"].setdefault("veiled", [])
    if a.entity_id not in healed:
        healed.append(a.entity_id)
        n, sides = z.trigger_profile["ring"]["dice"]
        e._heal(a, gates.roll(e, z, n, sides), z.source_definition_id, z.owner_id)


def give_up(e, z, a, row, **_):
    """A Gate for the Beaten: it may walk out of the fight, unharmed and without harming anybody."""
    from .control_modes import ai_controlled

    if a.current_hp * 2 > a.maximum_hp:
        return
    weary = a.current_hp * 4 <= a.maximum_hp
    if not (weary if ai_controlled(e, a) else pick(e, a, "give_up", "A Gate for the Beaten", ["Give up"], subject=a, automatic=False,
                                                   prompt="Leave the fight unharmed, and harm none of them for a year and a day?")):
        return
    zones.note(e, z.source_definition_id, a, f"{a.display_name} gives up and walks out through the Open Gate."
               + (" One treasure or weapon of the master's choice stays behind." if row.get("leaves") else ""))
    keyed_fields.apply(e, z, a, [dict(type="leaves_fight", applies_to="target")])


def rise(e, z, a, row, **_):
    """The Graveyard Shift: an enemy that dies inside stands up as a Node."""
    from dataclasses import replace

    r, owner = z.trigger_profile["ring"], e.state.actors[z.owner_id]
    g = gates.gate(z, a.position)
    if g is None or g in r.get("graves", {}):
        return
    lots = {phase: {**r["lots"], g: rules.lot(4, phase, "Kills")} for phase in rules.PHASES}
    broken = [x for x in r["broken"] if x != g]
    best = max(lots, key=lambda phase: len(rules.balance(lots[phase], broken, r["spirit"], r["vein"])["active"]))
    phase, = pick(e, owner, "grave_phase", f"{a.display_name} stands up", list(lots), subject=owner, optional=False,
                  preferred=[best], automatic_options=[best], prompt="Of which Phase is the Lot it has become?")
    ctx = replace(zones.context(e, owner, z.source_definition_id, z.trigger_profile["numbers"]), targets=[])
    old = r["nodes"].pop(g, None)
    gates.bury(ctx, z, g, name=f"{a.display_name}, standing", position=a.position)
    r.setdefault("graves", {})[g] = r["nodes"][g]
    if old:
        r.setdefault("under", {})[g] = old
    r.update(lots=lots[phase], broken=broken)
    r.update(rules.balance(r["lots"], r["broken"], r["spirit"], r["vein"]))
    settle(z)
    record_zone_update(e, z)


def walk_dead(e, z, owner, row, **_):
    """The Graveyard's Wish: on each of its master's turns one of the dead walks into another gate."""
    r = z.trigger_profile["ring"]
    ways = {}
    for g, oid in r.get("graves", {}).items():
        obj = e.state.objects[oid]
        if not obj.destroyed:
            for to in rules.GATES:
                if to not in r["lots"] and e.grid.distance_ft(obj.position, gates.node_at(z, to)) <= 30:
                    ways[f"{g}>{to}"] = f"From {g} into {to}"
    if chosen := gates.choose(e, owner, "walk_dead", "The dead walk", ways, labels=ways):
        g, to = chosen[0].split(">")
        r["lots"][to] = r["lots"].pop(g)
        r["graves"][to] = r["nodes"][to] = r["graves"].pop(g)
        r["nodes"].pop(g)
        r.update(rules.balance(r["lots"], r["broken"], r["spirit"], r["vein"]))
        settle(z)
        gates.turn(e, z, 0)


def age(e, z, a, row, **_):
    """The Tax Year: ten years older, and the Wish takes the weariness off an ally."""
    r = z.trigger_profile["ring"]
    r.setdefault("aged", {})[a.entity_id] = r.get("aged", {}).get(a.entity_id, 0) + 10
    zones.note(e, z.source_definition_id, a, f"{a.display_name} is ten years older.")
    if row.get("relief"):
        tired = [t for t in keyed_fields.occupants(e, z) if not gates.foe(e, z, t) and gates.gate(z, t.position) == "Life"]
        if tired:
            keyed_fields.apply(e, z, tired[0], row["relief"])


def hang(e, z, owner, row, **_):
    """The Washing Line of Heaven: one condition from every ally inside, onto one enemy."""
    from .effect_endings import _has_ongoing_harm, found

    inside = keyed_fields.occupants(e, z)
    enemies = {a.entity_id: a.display_name for a in sorted((a for a in inside if gates.foe(e, z, a)),
                                                           key=lambda a: e._distance_actor_to_cell(a, z.center))}
    if not enemies:
        return
    key = next(iter(enemies))
    if row.get("choose") and (chosen := gates.choose(e, owner, "line", "The Washing Line", enemies, [key], [key], labels=enemies)):
        key = chosen[0]
    enemy = e.state.actors[key]
    for ally in (a for a in inside if not gates.foe(e, z, a)):
        held = {key: c for kind, key, c in found(e, ally, {"select": "hostile"}) if kind == "condition"
                and (row.get("choose") or not _has_ongoing_harm((c.data or {}).get("ongoing_effects")))}
        if not held:
            continue
        iid, = pick(e, owner, "wash:" + ally.entity_id, f"Off {ally.display_name}", list(held), subject=ally, optional=False,
                    labels={k: c.data.get("label") or c.condition_id.split(".")[-1].split(":")[-1].replace("_", " ") for k, c in held.items()})
        c = held[iid]
        e._remove_condition_instance(ally, iid, z.source_definition_id, expected=c, actor_id=owner.entity_id)
        if not saved(e, z, enemy, "CHA"):
            dc = z.trigger_profile["ring"]["dc"]
            e._apply_condition(enemy, c.condition_id, z.source_definition_id, owner.entity_id,
                               expires_on=f"ROUND:{e.state.round_number + 10}", data={**c.data, "repeat_save": {"ability": "CHA", "dc": dc}})


def buried(e, z, a, row, **_):
    """Everyone You Buried: somebody steps out of the Death Gate and goes for the nearest enemy."""
    enemies = [t for t in keyed_fields.occupants(e, z) if gates.foe(e, z, t)]
    if not enemies:
        return
    target = min(enemies, key=lambda t: e._distance_actor_to_cell(t, gates.node_at(z, "Death")))
    held = saved(e, z, target, row["by"])
    gates.harm(e, z, target, gates.roll(e, z, *row["dice"]) // (1 + held), "NECROTIC")
    if row.get("asks"):
        zones.note(e, z.source_definition_id, a, f"It looks at {a.display_name} first. You may ask it one question, and it has to answer.")


DOES = {f.__name__: f for f in (grow, toll, owe, frame, other_well, smuggle, block_back, steady, under_the_veil, give_up, rise,
                                walk_dead, age, hang, buried)}
