"""Rings that have no ground: an array made of people around one enemy, and a single gate hung on one.

Both are zones that ride on their enemy (``anchor_id``). A ring of people holds ``people`` = {member: gate}; a worn door
holds ``one`` = its gate. Everything a touch does is formation_gates.resolve."""

from . import zones, formation_gates as gates
from .movement_passage import incapacitated
from .realm_bands import next_realm
from .state_events import record_zone_update
from .trades import formations as rules

STAGES = ((9, 15, 4), (7, 10, 3), (5, 5, 2), (3, 1, 1))  # serving, the master's CL, the line of the table


def quarry(e, z):
    return e.state.actors[z.trigger_profile["anchor_id"]]


def hang_on(ctx, target, r, *, name, size_ft, held, **extra):
    """An anchored ring around one creature."""
    e = ctx.engine
    cells = [target.position, *(c for c in e.grid.cells_in_radius(target.position, size_ft // 5) if c != target.position)]
    return zones.place(e, ctx.actor, source=ctx.source, tag="gates", cells=cells, name=name, numbers=ctx.numbers, anchor_id=target.entity_id,
                       concentration=held, duration_rounds=10, shape="circle", size_ft=size_ft, radial_volume=True, extra=dict(ring=r, **extra))


def over(e, z, why):
    owner = e.state.actors[z.owner_id]
    zones.note(e, z.source_definition_id, owner, why)
    if z.concentration_link and owner.concentration:
        e._end_concentration(owner, "ARRAY_ENDED")
    else:
        zones.remove(e, z, "ARRAY_ENDED")


# ---- an array made of people


def drilled(e, owner):
    """Who may be given a gate: with a trade record only those who have drilled, else everybody on its side."""
    roster = gates.reader(e, owner).get("drilled")
    return [a for a in e.state.actors.values() if a.active and a.team_id == owner.team_id and a is not owner
            and (roster is None or a.display_name in roster or (a.summon or {}).get("owner") == owner.entity_id)]


def call(ctx, row):
    """Stand Where I Tell You: everybody gets a gate by name, and the ring goes where its enemy goes."""
    e, owner, target = ctx.engine, ctx.actor, ctx.target
    gear = gates.reader(e, owner)
    members = sorted(drilled(e, owner), key=lambda a: e._distance_actor_to_actor(a, target))[:8]
    if len(members) < 8:
        members.append(owner)
    wanted = [*(g for g in rules.GATES if g in gear["kit"]["lots"]), "Harm", "Block", "Death", "Fright", "Life", "Rest", "View", "Open"]
    people = {}
    for a in members:
        free = [g for g in rules.GATES if g not in people.values()]
        usual = next(g for g in wanted if g in free)
        g, = gates.pick(e, owner, "gate_of:" + a.entity_id, f"The gate of {a.display_name}", free, subject=a, optional=False,
                        preferred=[usual], automatic_options=[usual], intent=ctx.intent)
        people[a.entity_id] = g
    r = gates.fresh(ctx, {g: l for g, l in gear["kit"]["lots"].items() if g in people.values()})
    r.update(people=people, inner=0, spare=[], swap=[])
    z = hang_on(ctx, target, r, name="Array of People", size_ft=30, held=bool(ctx.action.concentration), profile={"counts_as": "array"})
    gates.formation_laws.lay(ctx, z, gear["kit"]["pages"], False, people=True)
    gates.formation_laws.settle(z)
    if gear.get("yard"):
        for a in members:
            e._grant_temp_hp(a, r["cl"], ctx.source, owner.entity_id)
    record_zone_update(e, z)
    check(e, z)


def handed(z, step):
    """Who holds which gate once every gate has gone on by ``step`` members."""
    people = z.trigger_profile["ring"]["people"]
    order = sorted(people, key=lambda key: rules.GATES.index(people[key]))
    return {key: people[order[(i + step) % len(order)]] for i, key in enumerate(order)}


def standing(e, z, step):
    """How much the gates are worth that stand beside the enemy then."""
    return sum(gates.WORTH[g] for key, g in handed(z, step).items() if e._distance_actor_to_actor(e.state.actors[key], quarry(e, z)) <= 5)


def turn_gain(e, z):
    return max(standing(e, z, 1), standing(e, z, -1)) - standing(e, z, 0)


def turn_people(ctx, row):
    """Every gate goes on to the next member."""
    e, owner = ctx.engine, ctx.actor
    z = next((z for z in gates.own_rings(e, owner) if "people" in z.trigger_profile["ring"]), None)
    if z is None:
        return
    way, = gates.pick(e, owner, "turn_people", "Hand the gates on", ["1", "-1"], subject=owner, optional=False, intent=ctx.intent,
                      labels={"1": "To the next", "-1": "To the one before"}, preferred=[max(("1", "-1"), key=lambda w: standing(e, z, int(w)))])
    z.trigger_profile["ring"]["people"].update(handed(z, int(way)))
    record_zone_update(e, z)


def serving(e, z, middle=None):
    """The members that count now: conscious, within 30 feet, alone in their eighth of the ring around the quarry's square."""
    middle = middle or quarry(e, z).position
    eighths = {}
    for key in z.trigger_profile["ring"]["people"]:
        a = e.state.actors[key]
        if a.active and a.current_hp > 0 and not incapacitated(a) and e.grid.distance_ft(a.position, middle) <= 30:
            eighths.setdefault(rules.direction(a.position.x - middle.x, middle.y - a.position.y), []).append(key)
    return {d: keys[0] for d, keys in eighths.items() if len(keys) == 1}


def strength(e, z, middle=None):
    """How many serve; the master is the ninth when eight others do."""
    n, owner = len(serving(e, z, middle)), e.state.actors[z.owner_id]
    near = owner.active and owner.entity_id not in z.trigger_profile["ring"]["people"] and e._distance_actor_to_actor(owner, quarry(e, z)) <= 60
    return n + (n == 8 and near)


def stage(e, z, middle=None):
    n, cl = strength(e, z, middle), z.trigger_profile["ring"]["cl"]
    return next((line for least, needs, line in STAGES if n >= least and cl >= needs), 0)


def bonus(e, actor, own):
    """Levels a serving member counts as higher (source_authority.effective_level): one, two, or the way to the next realm."""
    line = max((stage(e, z) for z in e.state.zones.values() if z.active and actor.entity_id in z.trigger_profile.get("ring", {}).get("people", ())
                 and actor.entity_id in serving(e, z).values()), default=0)
    return line if line < 3 else next_realm(own) - own


def check(e, z):
    if z.active and strength(e, z) < 3:
        over(e, z, "Fewer than three stand in their places. The array of people falls apart.")


def began(e, z, a):
    """A creature's turn begins: a serving member with a kind gate is touched by it, or lets somebody beside it have the touch."""
    r, owner = z.trigger_profile["ring"], e.state.actors[z.owner_id]
    if a is owner:
        r["touched"].clear()
    if a is quarry(e, z) and stage(e, z) >= 3:
        gates.keyed_fields.apply(e, z, a, [dict(type="ongoing", condition="ringed_in", rule={"no_disengage": True}, applies_to="target",
                                                duration="until_end_of_current_turn", label="Ringed in")])
    if a.entity_id in serving(e, z).values() and (g := r["people"][a.entity_id]) in gates.kind(r):
        near = {t.entity_id: t.display_name for t in e.state.actors.values()
                if t.active and t.team_id == a.team_id and e._distance_actor_to_actor(a, t) <= 10}
        worst = min(near, key=lambda key: e.state.actors[key].current_hp / e.state.actors[key].maximum_hp) if g == "Life" else a.entity_id
        who, = gates.pick(e, a, "kind_touch", f"{g} touches", list(near), subject=a, labels=near, optional=False, preferred=[worst],
                          automatic_options=[worst])
        gates.resolve(e, z, e.state.actors[who], g)


def ran(e, z, a, start, end):
    """Seven: when the enemy leaves an eighth of the ring, the member who stands there may strike at it."""
    r = z.trigger_profile["ring"]
    if a is not quarry(e, z) or r.get("ran") == zones._turn_key(e) or e.state.current_actor_id != a.entity_id or stage(e, z, start) < 3:
        return
    member = serving(e, z, start).get(rules.direction(end.x - start.x, start.y - end.y))
    if member:
        r["ran"] = zones._turn_key(e)
        strike(e, z, e.state.actors[member], a)


def strike(e, z, member, target):
    from dataclasses import replace

    from .effect_kinds import granted_weapon_attack

    ctx = replace(zones.context(e, member, z.source_definition_id, z.trigger_profile["numbers"], [target]), target=member)
    ctx.damage_cache["_first_target"] = target.entity_id
    granted_weapon_attack(ctx, dict(by="target", commanded=True, at="first", melee=True, unarmed="too"))


def touched_by(e, z, member, target):
    """The member's gate touches the quarry, kind gates apart."""
    r = z.trigger_profile["ring"]
    g = r["people"].get(member.entity_id)
    if target is quarry(e, z) and g and g not in gates.kind(r) and member.entity_id in serving(e, z).values():
        gates.resolve(e, z, target, g, mode="DISADVANTAGE" if stage(e, z) == 4 else None)


def divide(e, target, amount, by, depth):
    """Five share a blow of the quarry by halves; Nine Beggars take a mortal one whole. Returns what is left of it."""
    from .gate2_engine import lose_hp

    for z in gates.rings(e):
        r = z.trigger_profile["ring"]
        if target.entity_id not in r.get("people", ()) or not amount:
            continue
        others = {key: e.state.actors[key].display_name for key in serving(e, z).values() if key != target.entity_id}
        strong = sorted(others, key=lambda key: -e.state.actors[key].current_hp)
        if (most := gates.formation_laws.fact(r, "bowl")) and others and amount >= target.current_hp + target.temporary_hp:
            safe = [key for key in strong if e.state.actors[key].current_hp > amount // most + 1][:most]
            chosen = gates.choose(e, e.state.actors[strong[0]], "bowl:" + target.entity_id, "One Bowl", others, safe[:most], maximum=most, labels=others,
                                  prompt=f"{target.display_name} is about to fall. Who loses {amount} Hit Points instead?")
            if chosen:
                share, extra = divmod(amount, len(chosen))
                for i, key in enumerate(chosen):
                    lose_hp(e, e.state.actors[key], share + (i < extra), z.source_definition_id)
                return 0
        if by == z.trigger_profile["anchor_id"] and stage(e, z) >= 2 and others and amount > 1:
            best = strong[:1] if e.state.actors[strong[0]].current_hp > target.current_hp else []
            if r.get("halved") != e.state.round_number and (chosen := gates.choose(
                    e, e.state.actors[z.owner_id], "halve:" + target.entity_id, "Take half of it", others, best, labels=others,
                    prompt=f"{target.display_name} takes {amount}. Who takes half?")):
                r["halved"] = e.state.round_number
                record_zone_update(e, z)
                e._commit_damage(e.state.actors[chosen[0]], amount // 2, "FORCE", z.source_definition_id, by, None, reaction_depth=depth + 1)
                amount -= amount // 2
    return amount


def fallen(e, z, a):
    """Drill Yard Throat: a fallen member's gate goes to somebody who has none."""
    r, owner = z.trigger_profile["ring"], e.state.actors[z.owner_id]
    if a.entity_id not in r["people"] or not gates.reader(e, owner).get("yard"):
        return
    idle = {t.entity_id: t.display_name for t in [*drilled(e, owner), owner] if t.entity_id not in r["people"]
            and e._distance_actor_to_actor(t, quarry(e, z)) <= 30}
    if chosen := gates.choose(e, owner, "hand_over", f"The gate of {a.display_name}", idle, list(idle)[:1], labels=idle):
        r["people"][chosen[0]] = r["people"].pop(a.entity_id)
        record_zone_update(e, z)


# ---- one gate, worn


def wear(ctx, row):
    """Wear This Door: one unkind gate hangs on one enemy and goes where it goes."""
    e, owner, lots = ctx.engine, ctx.actor, gates.reader(ctx.engine, ctx.actor)["kit"]["lots"]
    options = ["Death", "Harm", "Block", "Fright"]
    g, = gates.pick(e, owner, "worn_gate", "Wear This Door", options, subject=ctx.target, optional=False, intent=ctx.intent,
                    preferred=["Death"], automatic_options=["Death"])
    r = gates.fresh(ctx, {g: lots[g]} if g in lots else {})
    r.update(one=g, anchor=ctx.target.entity_id, inner=0, spare=[], swap=[])
    hang_on(ctx, ctx.target, r, name=f"The {g} Gate", size_ft=0, held=False)


# ---- events


def heard(e, z, event):
    r, kind, actor, subject = z.trigger_profile["ring"], event["kind"], event.get("actor"), event.get("subject")
    if "one" in r:
        if kind == "any_drop_to_zero" and subject.entity_id == r["anchor"] or (
                kind == "turn_end" and subject.entity_id == r["anchor"] and gates.formation_laws.saved(e, z, subject, "CHA")):
            over(e, z, f"{subject.display_name} is rid of the door.")
        return
    if kind in ("hit", "creature_hit") or kind == "creature_save_failed" and event.get("source_id") != z.source_definition_id:
        if actor is not None and subject is not None:
            touched_by(e, z, actor, subject)
    elif kind == "any_drop_to_zero":
        if subject is quarry(e, z):
            return over(e, z, "The array has nobody left to stand around.")
        fallen(e, z, subject)
        check(e, z)
    elif kind == "turn_end":
        check(e, z)
