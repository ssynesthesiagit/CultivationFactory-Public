"""Open rings travel on the same zones as their pattern layers.

A ring is plain data in ``zone.trigger_profile["ring"]``. What the sealed pages add to it are rows of
``combat/rules/formations.json`` that combat/formation_laws.py runs; rings made of people or hung on one enemy are
combat/formation_people.py; the great acts on a ring are combat/formation_deeds.py."""

from copy import deepcopy

from . import zones, object_interaction, keyed_fields
from .control_modes import ai_controlled
from .gate2_runtime_models import DiceSpec
from .needle import cell_id, numbers_of, step_to
from .state_events import record_zone_update
from .trades import formations as rules
from .event_filters import _in_state
from .save_context import pick
from .roll_modifiers import cp_pool

WORTH = {"Death": 6, "Harm": 4, "Block": 2, "Fright": 2, "View": 0, "Rest": -1, "Life": -3, "Open": -1}


def equip(bundle, items, sheet):
    """What a master of the gates brings to the fight. Without a trade record the ring is bare, but it opens."""
    readers = [
        action["parameters"]["typed"]
        for action in bundle["action_catalog"]
        if any(e["type"] == "ring_action" and e.get("read") for e in action["parameters"].get("typed", {}).get("effects", []))
    ]
    if not readers:
        return
    record = next((item["record"] for item in items if item["kind"] == "trades"), {})
    f = record.get("formations", {})
    kit = f.get("set") or dict(kind="", flags={}, hungry=0)
    cl = bundle["cl"]

    def has(name):
        return rules.has(sheet, name)

    spirit = kit.get("spirit") if not kit.get("hungry") and "owner" not in kit else None
    torn = f.get("torn", [])
    bundle["actor_template"]["maximum_hp"] += sum(p.get("max_hp", 0) for p in f.get("payments", []) if p["cl"] == cl)
    gear = dict(
        cut=bool(f.get("dead")),
        experienced=has("i_have_been_here_before"),
        dig=has("dig_where_it_hurts"),
        counts=has("counts_doors"),
        thumb=has("a_thumb_on_the_ring"),
        wheel=has("two_hands_on_one_wheel"),
        country=has("the_country_has_a_ring"),
        lid=has("the_sky_is_a_lid"),
        yard=has("drill_yard_throat"),
        drilled=f.get("drilled"),
        kit=dict(
            own="set" in f,
            price=max(
                1,
                1
                + sum(cl >= n for n in (5, 10, 15, 15, 21))
                - (has("house_on_a_vein") and bool(f.get("veins", {}).get(f.get("on_vein")))),
            ),
            lots={g: l for g, l in f.get("arrangement", {}).items() if l.get("flag") not in torn},
            pages={
                name: rules.RULES["diagrams"].get(name, f["known"][name])
                for name in f.get("ready", [])
                if f["known"][name].get("min_cl", 1) <= cl and name not in f.get("spent", {}).get("pages", [])
            },
            seats=1 + has("ninth_seat"),
            plate=kit["kind"] == "plate",
            vein=f.get("veins", {}).get(f.get("on_vein"), {}).get("phase"),
            spirit=spirit,
            read_bonus=2 * (kit["kind"] == "pegs") + 3 * (spirit == "Water"),
            backwards=has("the_ring_runs_backwards"),
            reverse=has("left_handed_ring"),
            swaps=has("two_gates_have_moved"),
            doubled=has("one_ring_inside_another"),
            doorless=has("doorless_scripture"),
            keyed=has("gate_keeper"),
            friends=has("the_gates_know_my_friends"),
            hungry=kit.get("hungry", 0) >= 3,
            spare=[dict(l, shelf=i) for i, l in enumerate(record.get("lots", ()))] if has("something_in_the_ground") else [],
            life=f.get("spent", {}).get("life", []),
            fed=f.get("spent", {}).get("fed", []),
            turns=(1 + (sum(bool(x) for x in kit["flags"].values()) >= 7) + has("ninth_seat")) if spirit else 0,
        ),
    )
    for typed in readers:
        typed["gate_reader"] = gear
    for row in bundle["action_catalog"]:
        typed = row["parameters"].get("typed", {})
        if gear["dig"] and typed in readers:
            row["economy"] = "BONUS_ACTION"
        spec = typed.get("zone_spec") or {}
        if (spec.get("profile") or {}).get("counts_as") != "array" or spec["shape"] not in ("sphere", "circle"):
            continue
        if kit["kind"] == "flags" and row.get("concentration") and row.get("range_ft") in (30, 60):
            row["range_ft"] += 30
            typed["range_ft"] = row["range_ft"]
        if spirit == "Wood":
            spec["size_ft"] += 5
            row["radius_ft"] = spec["size_ft"]
        typed["ring_choice"] = True


# ---- asking


def choose(e, owner, key, name, options, best=(), unasked=(), **kw):
    """A person sees every option; the computer takes the ``best`` ones, and declines when there is none."""
    if not options:
        return []
    kw.setdefault("subject", owner)
    best = list(best if ai_controlled(e, owner) else unasked)
    return pick(e, owner, key, name, list(options), automatic_options=best, preferred=best, **kw)


def rings(e):
    return [z for z in e.state.zones.values() if z.active and "ring" in z.trigger_profile]


def own_rings(e, a):
    return [z for z in rings(e) if z.owner_id == a.entity_id]


def foe(e, z, a):
    """Whether this ring takes the creature for an enemy. A stolen ring has changed sides."""
    return (e.state.actors[z.owner_id].team_id != a.team_id) != bool(z.trigger_profile["ring"].get("stolen"))


def reader(e, a):
    for key in a.action_ids:
        data = e.action_catalog[key].parameters.get("typed", {}).get("gate_reader")
        if data:
            return data
    return {}


def roll(e, z, n, sides):
    result = e.roller.roll(DiceSpec(count=n, sides=sides, modifier=0), actor_id=z.owner_id, reason=z.source_definition_id)
    e._record_roll(result)
    return result.total


def check(e, a, source, **kw):
    n = numbers_of(e, a)
    result = e.roll_check(modifier=n["pb"] + n.get("key_mod", 0), actor_id=a.entity_id, reason=source, **kw)
    e._record_roll(result)
    return result.total


def harm(e, z, a, amount, kind="FORCE"):
    return e._commit_damage(a, amount, kind, z.source_definition_id, z.owner_id, None, reaction_depth=0)


# ---- where the gates stand


def spot(z, p, rest=None, dir=None):
    """(gate, whether it is one of an outer ring) at a square; of a doubled array the nearer centre counts."""
    r = z.trigger_profile["ring"]
    if "one" in r:
        return r["one"], False
    rest, dir = r["rest"] if rest is None else rest, r["dir"] if dir is None else dir
    x, y = z.center.x, z.center.y
    if (well := r.get("well")) and max(abs(p.x - well[0]), abs(p.y - well[1])) <= 2 and max(abs(p.x - x), abs(p.y - y)) > z.radius_cells:
        x, y = well
    dx, dy = p.x - x, y - p.y
    outer = bool(r.get("inner")) and max(abs(dx), abs(dy)) > r["inner"]
    if outer:
        rest, dir = r["outer"]
    return rules.gate_at(dx, dy, rest, dir, r["swap"]), outer


def gate(z, p):
    return spot(z, p)[0]


def stands(e, z, a):
    """The gate a creature stands in, or None when it is not in the array."""
    return gate(z, a.position) if zones.actor_inside_zone(e, a, z) else None


def kind(r):
    return ("Rest", "Open") if r["doorless"] else rules.KIND


def node_at(z, g):
    r = z.trigger_profile["ring"]
    if g in r["swap"]:
        g = r["swap"][1 - r["swap"].index(g)]
    dx, dy = rules.OFFSETS[(r["rest"] + rules.GATES.index(g) * r["dir"]) % 8]
    x, y = z.center.x + 2 * dx, z.center.y - 2 * dy
    return min(z.affected_cells, key=lambda c: max(abs(c.x - x), abs(c.y - y)))  # at the edge of the map: as near as there is ground


def cells_of(e, z, names):
    return [c for c in z.affected_cells if gate(z, c) in names and zones.free_square(e, c)]


def worth(e, z, a, g):
    """What one touch of this gate is worth to the ring's master."""
    if foe(e, z, a):
        lot = z.trigger_profile["ring"]["active"].get(g)
        return WORTH.get(g, 0) + (lot["weight"] / 4 if lot and g not in rules.KIND else 0)
    return {"Rest": 1, "Open": 0.5, "Life": 3 if a.current_hp < a.maximum_hp else 0}.get(g, 0)


def score(e, z, rest, dir):
    return sum(worth(e, z, a, spot(z, a.position, rest, dir)[0]) for a in keyed_fields.occupants(e, z))


# ---- opening


def fresh(ctx, lots):
    """A closed ring with everything its master brings to it."""
    kit = reader(ctx.engine, ctx.actor)["kit"]
    r = rules.ring(ctx.numbers["cl"], ctx.numbers["save_dc"], dict(lots), 0, 1, [], kit["spirit"], kit["vein"])
    carried = ("seats", "plate", "read_bonus", "reverse", "doorless", "keyed", "friends", "hungry", "spare", "turns")
    return deepcopy(r | {key: kit[key] for key in carried}) | dict(
        laid={}, laws=[], deeds=[], country=False, inner=0,
        life=[*kit["life"], *used(ctx.engine, ctx.actor, "life")], fed=[*kit["fed"], *used(ctx.engine, ctx.actor, "fed")])


def open_ring(ctx, z):
    """Hang the gates on a new array, if its master wants them and can pay. A Territory has them for nothing."""
    e, owner = ctx.engine, ctx.actor
    gear = reader(e, owner)
    country = bool((z.trigger_profile.get("profile") or {}).get("territory"))
    if "kit" not in gear or country and not gear.get("country"):  # somebody else's Set Array: a plain one
        return
    kit, pool = gear["kit"], cp_pool(owner)
    free = country or _in_state(e, owner, owner, "gates_free")
    price = 0 if free else kit["price"]
    if not free and owner.resources.get(pool, 0) < price:
        return
    r = z.trigger_profile["ring"] = fresh(ctx, {g: l for g, l in kit["lots"].items() if not (country and g == "Eye")})
    r["country"] = country
    ways = {d: (i, 1) for i, d in enumerate(rules.DIRECTIONS)}
    if kit["backwards"]:
        ways |= {d + " reversed": (i, -1) for i, d in enumerate(rules.DIRECTIONS)}
    best = max(ways, key=lambda w: score(e, z, *ways[w]))
    pays = free or score(e, z, *ways[best]) >= 4 and owner.resources[pool] >= price + 2
    chosen = choose(
        e, owner, "rest_gate", "Open the Gates", ways, [best] if pays else [], list(ways)[:1] if kit["own"] else (),
        intent=ctx.intent,
        prompt=f"Open the gates for {price} CP? Choose where Rest lies, or decline for a plain array.",
    )
    if not chosen:
        z.trigger_profile.pop("ring")
        return
    r["rest"], r["dir"] = ways[chosen[0]]
    if price:
        e._spend_resource(owner, pool, price, ctx.source)
    if kit["swaps"]:
        r["swap"] = choose(
            e, owner, "swap_gates", "Two gates change places", rules.GATES, maximum=2, minimum=2, intent=ctx.intent,
            prompt="Which two gates change places until the array closes? Decline to leave them.",
        )
    if kit["doubled"] and not country and z.radius_cells >= 4 and (free or owner.resources[pool] >= 4):
        second = choose(
            e, owner, "outer_rest", "One ring inside another", rules.DIRECTIONS, rules.DIRECTIONS[:1],
            intent=ctx.intent, prompt=f"Hang an outer ring as well{'' if free else ' for 4 CP'}? Choose where its Rest lies.",
        )
        if second:
            if not free:
                e._spend_resource(owner, pool, 4, ctx.source)
            r.update(inner=z.radius_cells // 2, outer=[rules.DIRECTIONS.index(second[0]), -r["dir"]])
    if not country:
        formation_laws.lay(ctx, z, kit["pages"], free)
    r.update(rules.balance(r["lots"], [], r["spirit"], r["vein"]))
    formation_laws.settle(z)
    for actor in e.state.actors.values():
        if actor is owner or r["keyed"] and actor.team_id == owner.team_id:
            r["knows"][actor.entity_id] = rules.GATES.copy()
    for g in r["lots"]:
        if g != "Eye" and not country:
            bury(ctx, z, g)
    formation_laws.opened(ctx, z)


def bury(ctx, z, g, name="Formation Node", hp="2*cl", position=None):
    r = z.trigger_profile["ring"]
    obj = object_interaction.place(
        ctx,
        dict(name=name, kind="node", ac=13, hp=hp, auxiliary=True, native_lifecycle=True, immune=["POISON", "PSYCHIC"]),
        zone_ids=[z.zone_id],
        position=position or node_at(z, g),
    )
    r["nodes"][g] = obj.object_id


def used(e, owner, key):
    """What the owner's other rings of this fight have already given, once between Short Rests."""
    return [x for z in e.state.zones.values() if z.owner_id == owner.entity_id
            for x in z.trigger_profile.get("ring", {}).get(key, ())]


def fallen(e, z, obj):
    """A Node is gone: its Lot is silent, and Wishes that hung on it go out."""
    r = z.trigger_profile["ring"]
    for g, oid in r["nodes"].items():
        if oid == obj.object_id:
            r["broken"].append(g)
            r.update(rules.balance(r["lots"], r["broken"], r["spirit"], r["vein"]))
            formation_laws.settle(z)
            record_zone_update(e, z)


# ---- turning


def turn(e, z, steps, reverse=False):
    r = z.trigger_profile["ring"]
    r["rest"] = (r["rest"] + steps) % 8
    if r["inner"]:
        r["outer"][0] = (r["outer"][0] - steps) % 8
    if reverse and r["reverse"]:
        r.update(dir=-r["dir"], reverse=False, knows={z.owner_id: rules.GATES.copy()})
    for name, oid in r["nodes"].items():
        obj = e.state.objects[oid]
        if not obj.destroyed:
            e._update_object(obj.model_copy(update={"position": node_at(z, name)}), z.source_definition_id, z.owner_id)
    record_zone_update(e, z)
    formation_laws.turned(e, z)
    zones.sync_inside(e, z.source_definition_id)


def best_turn(e, z, options):
    """The computer's choice among step counts: only a turn that helps its side."""
    r = z.trigger_profile["ring"]
    now = score(e, z, r["rest"], r["dir"])
    top = max(options, key=lambda o: score(e, z, r["rest"] + int(o.split()[0]), r["dir"] * (-1 if "reverse" in o else 1)))
    return [top] if score(e, z, r["rest"] + int(top.split()[0]), r["dir"] * (-1 if "reverse" in top else 1)) > now else []


def turn_by(e, z, limit, key, name, master=None, ctx=None):
    """Ask for a turn of up to ``limit`` steps. False when another master took the wheel."""
    r = z.trigger_profile["ring"]
    owner = master or e.state.actors[z.owner_id]
    if limit <= 0:
        return True
    if master is None and wrested(e, z, limit):
        return False
    options = [str(i) for i in range(-limit, limit + 1) if i]
    if r["reverse"] and master is None:
        options += [i + " reverse" for i in options]
    best = best_turn(e, z, options)
    if master is not None:  # a stranger turns it against the ring's own side
        now = score(e, z, r["rest"], r["dir"])
        worst = min(options, key=lambda o: score(e, z, r["rest"] + int(o), r["dir"]))
        best = [worst] if score(e, z, r["rest"] + int(worst), r["dir"]) < now else []
    chosen = choose(
        e, owner, key, name, options, best, intent=ctx and ctx.intent,
        prompt="How many steps clockwise? Negative turns left. Decline to leave it still.",
    )
    if chosen:
        turn(e, z, int(chosen[0].split()[0]), "reverse" in chosen[0])
    return True


def wrested(e, z, limit):
    """Another master may put their hands on the wheel: a contest for the turn, and for the Pulse that came with it."""
    from .typed_reactions import can_react, spend_reaction

    r, owner = z.trigger_profile["ring"], e.state.actors[z.owner_id]
    for a in e.state.actors.values():
        if not a.active or a.team_id == owner.team_id or not reader(e, a).get("wheel"):
            continue
        pool = cp_pool(a)
        if a.resources.get(pool, 0) < 2 or not can_react(e, a) or e._distance_actor_to_cell(a, z.center) > 120:
            continue
        if not choose(e, a, "wheel", "Two Hands on One Wheel", ["Take the wheel"], ["Take the wheel"],
                      prompt=f"Spend your Reaction and 2 CP to wrest the ring from {owner.display_name}?"):
            continue
        if not spend_reaction(e, a, {"feature_id": z.source_definition_id}):
            continue
        e._spend_resource(a, pool, 2, z.source_definition_id)
        mine, theirs = check(e, a, z.source_definition_id), check(e, owner, z.source_definition_id)
        if mine <= theirs:
            learn(e, z, a)
            zones.note(e, z.source_definition_id, a, f"{a.display_name} loses the wheel, and learns the gates.")
            continue
        zones.note(e, z.source_definition_id, a, f"{a.display_name} takes the wheel. The Pulse is lost.")
        turn_by(e, z, limit, "stolen_turn", "Turn their ring", master=a)
        if mine >= theirs + 5:
            r["stolen"] = True
            record_zone_update(e, z)
        return True
    return False


def learn(e, z, a):
    """One who has read the gates tells its side."""
    for ally in e.state.actors.values():
        if ally.team_id == a.team_id:
            z.trigger_profile["ring"]["knows"][ally.entity_id] = rules.GATES.copy()
    record_zone_update(e, z)


def pulse(ctx, row):
    """The first half of every Pulse: move and turn one open ring, before the Pattern does its part."""
    e, owner = ctx.engine, ctx.actor
    mine = [z for z in zones.owned(e, owner, "array") if "ring" in z.trigger_profile and not z.trigger_profile["ring"]["country"]]
    if not mine:
        return
    z = mine[0]
    if len(mine) > 1:
        labels = {z.zone_id: f"{z.trigger_profile['name']} at {z.center.x},{z.center.y}" for z in mine}
        best = max(mine, key=lambda z: len([a for a in keyed_fields.occupants(e, z) if foe(e, z, a)]))
        key, = pick(e, owner, "pulse_ring", "Which array", list(labels), subject=owner, labels=labels, optional=False,
                    intent=ctx.intent, preferred=[best.zone_id], automatic_options=[best.zone_id])
        z = e.state.zones[key]
    r = z.trigger_profile["ring"]
    if r["plate"] or "walk" in r["hooks"]:
        relocate(e, z, 10 if r["cl"] >= 10 or not r["plate"] else 5)
    if r["spare"]:
        rebury(e, z, owner)
    if not formation_laws.fact(r, "clock"):
        heat = r["temper"] or 0
        n = 1 + (r["cl"] >= 10) + (r["cl"] >= 15) + (heat >= 3) - (heat <= -3)
        if not turn_by(e, z, n, "turn_ring", "Turn the ring", ctx=ctx):
            ctx.missed_target_ids = [t.entity_id for t in ctx.targets]
            ctx.targets, ctx.target = [], None
            return
        turn_by(e, z, formation_laws.fact(r, "turn_again", 0), "extra_turn", "Turn again")
        if formation_laws.sitting(e, z):
            turn_by(e, z, n, "chair_turn", "Turn again from the chair")
    formation_laws.happen(e, z, "pulsed", owner)


def rebury(e, z, owner):
    """Something in the Ground: a buried Lot against one that is carried."""
    r = z.trigger_profile["ring"]
    swaps = {
        f"{i}>{g}": f"{rules.named(l)} under {g}"
        for i, l in enumerate(r["spare"]) for g in r["nodes"] if g not in r["broken"] and g in r["lots"]
    }
    chosen = choose(e, owner, "rebury", "Something in the Ground", swaps, labels=swaps,
                    prompt="Put one of the Lots you carry under a gate? The one that lies there goes into your bag.")
    if chosen:
        i, g = chosen[0].split(">")
        old, new = r["lots"][g], r["spare"].pop(int(i))
        r["lots"][g] = new
        r["spare"].append(old)
        r.setdefault("reburied", {})[g] = new
        r.update(rules.balance(r["lots"], r["broken"], r["spirit"], r["vein"]))
        formation_laws.settle(z)
        record_zone_update(e, z)


def relocate(e, z, feet):
    options = {cell_id(c): c for c in e.grid.cells_in_radius(z.center, feet // 5) if c != z.center}
    owner = e.state.actors[z.owner_id]

    def caught(c):
        return sum((1 if foe(e, z, a) else -0.5) for a in e.state.actors.values()
                   if a.active and e.grid.distance_ft(a.position, c) <= 5 * z.radius_cells)

    best = max(options, key=lambda k: caught(options[k]))
    answer = choose(e, owner, "move_ring", "Move the array", options,
                    [best] if caught(options[best]) > caught(z.center) else [])
    if answer:
        zones._recenter(e, z, options[answer[0]], z.owner_id)
        turn(e, z, 0)


# ---- touching


def arrive(e, a, start=None, end=None):
    """A creature starts its turn (no ``start``) or has moved: the gate it is in now touches it."""
    if not (open_rings := rings(e)):
        return
    here, touching = end or a.position, []
    for z in open_rings:
        r = z.trigger_profile["ring"]
        if a.entity_id in r.get("exchanging", ()) or r.get("anchor") not in (None, a.entity_id):
            continue
        if "people" in r:
            formation_people.began(e, z, a) if start is None else formation_people.ran(e, z, a, start, here)
            continue
        if start is None:
            began(e, z, a)
            if not z.active:
                continue
        was = start is not None and zones._inside(e, a, z, start)
        now = zones._inside(e, a, z, here)
        if start is None:
            formation_laws.happen(e, z, "start", a, inside=now)
        elif now and not was:
            formation_laws.happen(e, z, "enter", a)
        elif was and not now:
            leave(e, z, a, start)
            if not z.active:
                continue
        if now and "ninth" in r and e.grid.distance_ft(here, z.center) <= 10 and (start is None or e.grid.distance_ft(start, z.center) > 10):
            formation_deeds.through_the_ninth(e, z, a)
        if now and a.active and (start is None or not was or spot(z, start) != spot(z, here)):
            touching.append(z)
    if not touching or not a.active:
        return
    standing = [z for z in open_rings if z.active and not z.trigger_profile["ring"]["country"] and zones._inside(e, a, z, here)]
    first = max(reversed(standing), key=lambda z: z.trigger_profile["ring"]["cl"]) if standing else None
    stood = a.position
    for z in touching:
        if z is not first and not z.trigger_profile["ring"]["country"]:
            continue
        if a.position != stood or not a.active:
            return
        g, outer = spot(z, here)
        if start is not None and formation_laws.led_elsewhere(e, z, a, g):
            continue
        if foe(e, z, a):
            thumb(e, z, a)
            g, outer = spot(z, here)
        resolve(e, z, a, g, outer=outer)


def began(e, z, a):
    """Any creature's turn begins: clocks and spirits turn the ring, and its master's new turn wipes the touches."""
    r, owner = z.trigger_profile["ring"], e.state.actors[z.owner_id]
    if a is owner:
        r["touched"].clear()
        for key in ("override", "stolen", "chosen", "ninth", "halved"):
            r.pop(key, None)
        r["rounds"] = r.get("rounds", 0) + 1
        if r["hungry"] and r["rounds"] > 1:
            r.update(hungry=False, ate=True)
        record_zone_update(e, z)
    if clock := formation_laws.fact(r, "clock"):
        r["ticks"] = r.get("ticks", 0) + 1
        turn(e, z, clock if r["ticks"] % 3 == 0 else 1)
    elif r["turns"] > 0 and choose_spirit(e, z):
        r["turns"] -= 1
    if a is not owner:
        return
    formation_laws.stand_up(e, z, a)
    if r["country"]:
        turn_by(e, z, 4, "country_turn", "Turn the ring of your country")
    formation_laws.happen(e, z, "owner_turn", a)
    if z.active and "Eye" in r["lots"] and zones.actor_inside_zone(e, a, z):
        resolve(e, z, a, "Eye")


def choose_spirit(e, z):
    before = z.trigger_profile["ring"]["rest"]
    lost = not turn_by(e, z, 4, "spirit_turn", "The spirit turns the ring")
    return lost or z.trigger_profile["ring"]["rest"] != before


def thumb(e, z, a):
    from .typed_reactions import can_react, spend_reaction

    r, owner = z.trigger_profile["ring"], e.state.actors[z.owner_id]
    pool = cp_pool(owner)
    if (not reader(e, owner).get("thumb") or formation_laws.fact(r, "clock") or owner.resources.get(pool, 0) < 1
            or not can_react(e, owner) or e._distance_actor_to_actor(owner, a) > 120):
        return
    now = worth(e, z, a, gate(z, a.position))
    gains = {o: worth(e, z, a, spot(z, a.position, r["rest"] + int(o))[0]) for o in ("1", "-1")}
    best = max(gains, key=gains.get)
    labels = {"1": "One step clockwise", "-1": "One step back"}
    chosen = choose(e, owner, "thumb", "A Thumb on the Ring", labels, [best] if gains[best] > now + 1 else [], labels=labels,
                    subject=a, prompt=f"{a.display_name} is about to be touched. Spend your Reaction and 1 CP to turn the ring first?")
    if chosen and spend_reaction(e, owner, {"feature_id": z.source_definition_id}):
        e._spend_resource(owner, pool, 1, z.source_definition_id)
        turn(e, z, int(chosen[0]))


def save_mode(e, z, a, mode=None):
    """Everything that bends a save against the gates of this ring."""
    r, owner = z.trigger_profile["ring"], e.state.actors[z.owner_id]
    modes = {mode} if mode else set()
    if reader(e, a).get("experienced") and owner is not a:
        modes.add("ADVANTAGE")
    if r["country"]:
        from .source_authority import effective_level
        if effective_level(e, a) <= r["cl"] - 3:
            modes.add("DISADVANTAGE")
    before = r.setdefault("saves", {}).get(a.entity_id)
    if before == e.state.round_number and (again := formation_laws.ruled(e, z, a, "second_gate_save")):
        modes.add(again)
    r["saves"][a.entity_id] = e.state.round_number
    return modes.pop() if len(modes) == 1 else None


def resolve(e, z, a, g, *, outer=False, mode=None, save_ability=None):
    """One gate touches one creature."""
    owner, r = e.state.actors[z.owner_id], z.trigger_profile["ring"]
    enemy, personal, source = foe(e, z, a), reader(e, a), z.source_definition_id
    if r.get("override") == "escape" and g:
        g = "Open" if g == r["chosen"] else "Death"
    if enemy and r.get("override") == "enemy":
        g = r["chosen"]
    if g in rules.KIND and personal.get("cut"):
        return
    if enemy and (g == "Life" and not r["doorless"] and (r["keyed"] or formation_laws.fact(r, "life_spares"))
                  or g in rules.KIND and r["friends"]):
        return
    if g == "Block" and opened(e, z, a):
        return

    def save(ability, dc):
        result = e._roll_save(a, ability.upper(), dc, source, extra_mode=save_mode(e, z, a, mode))
        return result is not None and result.total >= dc

    radiant = bool((dead := formation_laws.fact(r, "salt")) and g in ("Death", "Harm", "Block", "Fright") and formation_laws.is_kind(a, dead))
    hit = rules.touch(r, a.entity_id, g, enemy or r["hungry"], save, lambda n, s: roll(e, z, n, s), radiant=radiant, outer=outer)
    if not hit:
        return
    if personal.get("experienced") and a.entity_id not in r.setdefault("informed", []):
        r["informed"].append(a.entity_id)
        zones.note(e, source, a, "The ring runs " + ("backwards" if r["dir"] < 0 else "clockwise")
                   + (f", and {r['swap'][0]} and {r['swap'][1]} have changed places." if r["swap"] else ", and every gate is in its place."))
    record_zone_update(e, z)
    zones.note(e, source, owner, f"{g} touches {a.display_name}.")
    if enemy:
        count_deeds(e, z, a, g)
        if g in rules.KIND:  # a kind gate lets go of what a Pulse holds
            for iid, held in list(a.conditions.items()):
                if held.data.get("lasts_inside") == "array":
                    e._remove_condition_instance(a, iid, source)
    formation_laws.happen(e, z, "touched", a, gate=g)
    if hit["damage"]:
        dealt = harm(e, z, a, hit["damage"], hit["kind"])
        if enemy and dealt and "doctor" in r["hooks"] and keyed_fields.once(e, z, "doctor"):
            if friends := [t for t in keyed_fields.occupants(e, z) if not foe(e, z, t)]:
                e._heal(min(friends, key=lambda t: t.current_hp), dealt // 2, source, z.owner_id)
    if hit["healing"]:
        e._heal(a, hit["healing"], source, z.owner_id)
    if g == "Rest":
        e._grant_temp_hp(a, numbers_of(e, owner)["pb"], source, z.owner_id)
    if g == "Open":
        r.setdefault("opened", {})[a.entity_id] = zones._turn_key(e)
        for iid, held in list(a.conditions.items()):
            if held.source_definition_id == source and (held.data.get("rule") or {}).keys() & {"speed_zero", "no_leaving"}:
                e._remove_condition_instance(a, iid, source)
    effects = [dict(row, applies_to="target") for row in rules.RULES["touches"].get(hit.get("condition") or g, [])
               if a.active and (hit.get("condition") or g in rules.KIND)]
    virtue, w, hostile = hit.get("virtue"), hit.get("weight", 0), hit.get("failed", False)
    if virtue:
        data = rules.RULES["virtues_in_gates"][rules.VIRTUES.index(virtue)]
        for effect in data.get("unkind" if hostile else "kind", []):
            effect = {"duration": "until_start_of_its_next_turn", **effect, "applies_to": "target"}
            for field, each in effect.pop("per_weight", {}).items():  # "2 x W", "W"
                effect[field] = each * w
            effects.append(effect)
    if hit.get("condition") == "Death" and hostile and formation_laws.fact(r, "shaft"):
        formation_laws.fall_in(e, z, a)
    if virtue == "Turns":
        exchange(e, z, a, hostile)
    elif virtue == "Carries":
        carry(e, z, a, owner if hostile else a, hostile, teleport=not hostile)
    elif virtue == "Opens" and not hostile:
        carry(e, z, a, a, False)
    elif virtue == "Feeds" and (pool := cp_pool(a)):
        if hostile:
            e._spend_resource(a, pool, min(a.resources[pool], 1 + (w >= 8)), source)
        elif a.entity_id not in r["fed"]:
            r["fed"].append(a.entity_id)
            e._gain_resource(a, pool, w // 2, source)
            record_zone_update(e, z)
    if effects and a.active:
        keyed_fields.apply(e, z, a, effects)
    if enemy:
        bead(e, z, a)


def count_deeds(e, z, a, g):
    """What a witness would tell of this touch (ranks one and four of the trade)."""
    r = z.trigger_profile["ring"]
    r["last"] = {**r.get("last", {}), a.entity_id: g}
    visited = r.setdefault("visited", {}).setdefault(a.entity_id, [])
    if g not in visited:
        visited.append(g)
    key = str(zones._turn_key(e))
    if r.get("turn_key") != key:
        r.update(turn_key=key, turn_hits={})
    hits = r["turn_hits"].setdefault(a.entity_id, [])
    hits.append(g)
    for deed, done in (("four", len(visited) >= 4), ("two", len(hits) >= 2)):
        if done and deed not in r["deeds"]:
            r["deeds"].append(deed)
    record_zone_update(e, z)


def bead(e, z, a):
    """Counting Frame: one bead a turn, up to the master's Proficiency Bonus."""
    r, owner = z.trigger_profile["ring"], e.state.actors[z.owner_id]
    if formation_laws.ruled(e, z, a, "beads") and r.get("bead_turn") != zones._turn_key(e):
        r.update(bead_turn=zones._turn_key(e), beads=min(numbers_of(e, owner)["pb"], r.get("beads", 0) + 1))
        record_zone_update(e, z)


def opened(e, z, a):
    """Open has touched it this turn: nothing in this array slows it, holds it or keeps it in."""
    return z.trigger_profile["ring"].get("opened", {}).get(a.entity_id) == zones._turn_key(e)


def sheltered(e, z, a, rule=None):
    """What this array may not do to an enemy now: anything in Rest, holding it once Open has touched it."""
    r = z.trigger_profile.get("ring")
    if not r or not foe(e, z, a):
        return False
    if zones.actor_inside_zone(e, a, z) and gate(z, a.position) == "Rest" and not r.get("override"):
        return not (rule or {}).get("gate")
    return opened(e, z, a) and bool(((rule or {}).get("rule") or {}).keys() & {"no_leaving", "save_to_cross", "speed_zero", "no_dash"} or (rule or {}).get("slows"))


def exchange(e, z, a, hostile):
    from .summon_forms import swap

    owner, r = e.state.actors[z.owner_id], z.trigger_profile["ring"]
    others = {t.entity_id: t.display_name for t in keyed_fields.occupants(e, z) if t is not a and (not hostile or foe(e, z, t))}
    chosen = choose(e, owner if hostile else a, "turns", "Exchange places", others, labels=others, subject=a)
    if not chosen:
        return
    other = e.state.actors[chosen[0]]
    if hostile or pick(e, other, "willing", "Exchange places", [a.display_name], subject=a):
        r["exchanging"] = [a.entity_id, other.entity_id]
        swap(e, a, other, z.source_definition_id)
        r.pop("exchanging")
        record_zone_update(e, z)


def quietly(e, z, a, cell):
    """Put a creature somewhere without any gate of this ring touching it for it."""
    r = z.trigger_profile["ring"]
    r["exchanging"] = [a.entity_id]
    step_to(e, a, cell, z.source_definition_id)
    r.pop("exchanging", None)


def carry(e, z, a, chooser, forced, teleport=False):
    from .movement_paths import resolve as move

    if teleport:
        options = {cell_id(c): c for c in cells_of(e, z, kind(z.trigger_profile["ring"])) if gate(z, c) != gate(z, a.position)}
        life = [k for k, c in options.items() if gate(z, c) == "Life"] if a.current_hp < a.maximum_hp else []
        if chosen := choose(e, chooser, "carry", "Move to another kind gate", options, life[:1], subject=a):
            step_to(e, a, options[chosen[0]], z.source_definition_id)
        return
    for i in range(2):
        here = a.position
        options = {cell_id(c): c for c in e.grid.cells_in_radius(here, 1)
                   if c != here and c in z.affected_cells and zones.free_square(e, c)}
        best = sorted(options, key=lambda k: -worth(e, z, a, gate(z, options[k])))[:1] if forced else []
        chosen = choose(e, chooser, f"step_{i}", "Move inside the ring", options, best, best, subject=a)
        if not chosen:
            break
        dest = options[chosen[0]]
        move(e, a, [here, dest], z.source_definition_id, kind="forced" if forced else "granted", feet=5, provokes=False,
             source_actor_id=z.owner_id)
        if a.position != dest or not a.active:
            break


def leave(e, z, a, start):
    r, g = z.trigger_profile["ring"], gate(z, start)
    if a.entity_id == z.owner_id and formation_laws.fact(r, "no_eye"):
        return formation_people.over(e, z, "The chair stands empty, and its array is gone.")
    formation_laws.happen(e, z, "leave", a, gate=g, start=start)
    if (z.active and foe(e, z, a) and g != "Open" and not opened(e, z, a) and "return" in r["hooks"]
            and keyed_fields.once(e, z, "return") and not keyed_fields.saved(e, z, a, "INT")):
        opposite = start.model_copy(update={"x": 2 * z.center.x - start.x, "y": 2 * z.center.y - start.y})
        if zones.free_square(e, opposite):
            step_to(e, a, opposite, z.source_definition_id)


# ---- what the rest of the fight asks


def protected(e, obj, attacker):
    """Whether the Eye can't be damaged from where the attacker stands."""
    held = object_interaction.bound(obj)
    if not held or held.get("auxiliary"):
        return False
    for z in rings(e):
        if z.zone_id in held["zones"]:
            r = z.trigger_profile["ring"]
            if formation_laws.fact(r, "no_eye") or r["closed"] or not attacker or not zones.actor_inside_zone(e, attacker, z):
                return True
            g, outer = spot(z, attacker.position)
            return outer or g not in (*kind(r), *(["View"] if reader(e, attacker).get("dig") else []))
    return False


def dig(e, a, obj):
    """Dig Where It Hurts: once on its own turn, more damage against an Eye, a Node or an Anchor."""
    held = object_interaction.bound(obj)
    if (not a or not held or obj.object_kind not in ("BOUND_EYE", "BOUND_NODE", "BOUND_ANCHOR") or not reader(e, a).get("dig")
            or e.state.current_actor_id != a.entity_id or a.turn_flags.get("dug")):
        return []
    a.turn_flags["dug"] = True
    cl = numbers_of(e, a)["cl"]
    result = e.roller.roll(DiceSpec(count=3 + 2 * sum(cl >= n for n in (10, 15, 20)), sides=8, modifier=0), actor_id=a.entity_id, reason="DIG")
    e._record_roll(result)
    return [(result.total, "FORCE")]


def approach(e, a):
    """What a computer knows of the ring it is caught in. A single touch is a compass bearing, not the real order."""
    for z in rings(e):
        r = z.trigger_profile["ring"]
        if "people" in r or "one" in r or r["country"] or not foe(e, z, a) or not zones.actor_inside_zone(e, a, z):
            continue
        here = dict(x=z.center.x, y=z.center.y, radius=z.radius_cells)
        known = r["knows"].get(a.entity_id, [])
        if len(known) == 8:
            return here | dict(rest=r["rest"], dir=r["dir"], swap=r["swap"])
        if not known:
            return here
        first = known[0]
        physical = r["swap"][1 - r["swap"].index(first)] if first in r["swap"] else first
        rest = (r["rest"] + r["dir"] * rules.GATES.index(physical) - rules.GATES.index(first)) % 8
        return here | dict(rest=rest, dir=1, swap=[])


def escape_score(compass, p):
    dx, dy = p.x - compass["x"], compass["y"] - p.y
    distance = max(abs(dx), abs(dy))
    if distance > compass["radius"]:
        return 12
    if "rest" not in compass:
        return distance - compass["radius"]
    name = rules.gate_at(dx, dy, compass["rest"], compass["dir"], compass["swap"])
    return 10 if name in rules.KIND else -10 if name in ("Death", "Harm") else 0


def hostile_fields(e, a, hook):
    return [z for z in rings(e) if hook in z.trigger_profile["ring"]["hooks"] and foe(e, z, a) and zones.actor_inside_zone(e, a, z)]


def reaction_allowed(e, a):
    return all(not keyed_fields.once(e, z, "breath") or keyed_fields.saved(e, z, a, "CHA") for z in hostile_fields(e, a, "breath"))


def screened(e, viewer, target):
    for z in rings(e):
        if not foe(e, z, viewer):
            continue
        r = z.trigger_profile["ring"]
        if "screen" in r["hooks"] and zones.actor_inside_zone(e, viewer, z) != zones.actor_inside_zone(e, target, z):
            return True
        if formation_laws.fact(r, "veil") and not target.current_hp and zones.actor_inside_zone(e, target, z):
            return True
    return False


def heard(e, event):
    """Every event of the fight passes here while an area stands (typed_reactions.on_event)."""
    kind_, actor, subject = event["kind"], event.get("actor"), event.get("subject")
    if kind_ in ("hit", "missed") and actor is not None and subject is not None:
        formation_laws.attacked(e, actor, subject)
    for z in rings(e):
        r = z.trigger_profile["ring"]
        if "people" in r or "one" in r:
            formation_people.heard(e, z, event)
            continue
        if kind_ == "turn_end":
            inside = zones.actor_inside_zone(e, subject, z)
            r.setdefault("stay", {})[subject.entity_id] = r.get("stay", {}).get(subject.entity_id, 0) + 1 if inside else 0
            formation_laws.happen(e, z, "end", subject, inside=inside)
            if subject.entity_id in r.get("pit", ()):
                formation_laws.climb(e, z, subject)
            if subject.entity_id == z.owner_id and "cut" in r:
                formation_deeds.sew(e, z)
        elif kind_ == "damaged" and actor is not None and subject is not None and foe(e, z, actor):
            if not foe(e, z, subject) and zones.actor_inside_zone(e, subject, z):
                formation_laws.happen(e, z, "harmed", actor, by=subject)
            if zones.actor_inside_zone(e, actor, z):
                formation_laws.happen(e, z, "hurts", actor, by=subject)
        elif kind_ in ("hit", "missed") and actor is not None and actor.entity_id in r.get("smuggled", ()):
            formation_laws.seen(e, z, actor)
        if kind_ in ("hit", "creature_hit") and actor is not None and not foe(e, z, actor) and foe(e, z, subject) and zones.actor_inside_zone(e, subject, z):
            bead(e, z, subject)
        elif kind_ == "dies" and zones.actor_inside_zone(e, subject, z):
            formation_laws.happen(e, z, "dies", subject)
        elif kind_ == "any_drop_to_zero" and zones._inside(e, subject, z, subject.position):
            if subject.entity_id == z.owner_id and formation_laws.fact(r, "no_eye"):
                formation_people.over(e, z, "Nobody is left for the chair. The array is gone.")
                continue
            if foe(e, z, subject) and r["spirit"] == "Fire" and not r.get("praised"):
                r.update(praised=True, turns=r["turns"] + 1)
                record_zone_update(e, z)
            formation_laws.happen(e, z, "down", subject)


def count_doors(e, a):
    """Counts Doors: the name of the nearest gate when Initiative is rolled."""
    if not reader(e, a).get("counts"):
        return
    for z in rings(e):
        r = z.trigger_profile["ring"]
        cells = [c for c in z.affected_cells if gate(z, c)]
        if foe(e, z, a) and cells and e._distance_actor_to_cell(a, near := min(cells, key=lambda c: e._distance_actor_to_cell(a, c))) <= 60:
            known = r["knows"].setdefault(a.entity_id, [])
            if gate(z, near) not in known:
                known.insert(0, gate(z, near))
            record_zone_update(e, z)
            zones.note(e, z.source_definition_id, a, f"The gate nearest to {a.display_name} is {gate(z, near)}.")


def ring_step(ctx, row):
    """A floor that slants: the target slides along the array's own direction."""
    from .movement_paths import resolve as move

    for z in zones.owned(ctx.engine, ctx.actor, "array"):
        if "slide" not in z.trigger_profile:
            continue
        dx, dy = rules.OFFSETS[z.trigger_profile["slide"]]
        for target in ctx.targets:
            p = target.position
            if zones.actor_inside_zone(ctx.engine, target, z):
                move(ctx.engine, target, [p, p.model_copy(update={"x": p.x + dx, "y": p.y - dy})], ctx.source, kind="forced",
                     feet=row["distance_ft"], source_actor_id=ctx.actor.entity_id)
        break


def settle_zone(items, zone):
    """Only called by the item store on a committed zone snapshot."""
    r = zone["trigger_profile"]["ring"]
    record = next((i["record"] for i in items if i["kind"] == "trades"), None)
    if record is None or "formations" not in record:
        return False
    f = record["formations"]
    before = repr(record)
    for name in r["broken"]:
        flag = r["lots"][name].get("flag")
        if flag is not None and flag not in f.setdefault("torn", []):
            f["torn"].append(flag)
    for name in r["crossings"]:
        if name not in f.setdefault("crossings", []):
            f["crossings"].append(name)
            f["ap"] = f.get("ap", 0) + 100
    if r.get("ate"):
        f["set"].update(hungry=0, treated=f["day"])
    for name, new in r.get("reburied", {}).items():
        new = {k: v for k, v in new.items() if k != "shelf"}
        old = f["arrangement"].get(name)
        if new in record["lots"] and old != new:
            record["lots"].remove(new)
            if old and "flag" not in old:
                record["lots"].append(old)
            f["arrangement"][name] = new
    spent = f.setdefault("spent", dict(pages=[], life=[], fed=[]))
    for key, names in (("pages", list(r["laid"])), ("life", r["life"]), ("fed", r["fed"])):
        spent[key] += [n for n in names if n not in spent[key]]
    for deed in r["deeds"]:
        if deed not in f.get("deeds", []):
            rules.witness(record, None, None, deed=deed)
    return repr(record) != before


from . import formation_deeds, formation_laws, formation_people  # noqa: E402  (they build on the ring above)
