"""What a fighter with ``field_rules`` does in a fight beyond its own abilities: pickups that stand
on squares of the map, pieces taken with a hit, and marks that ripen with its turns.

The owned records give the rules and effects (factory_compiler joins them into one ``field_rules``
passive). What lasts is kept in turn flags with ``_round_`` in their name, which a new turn keeps:
``PICKUPS`` {cell: [kind, ...]} (one entry for each use left), ``TIMER`` the ripening mark, ``STORED``
dice waiting for the next hit, ``TAKEN`` {creature: pieces}, ``WORN`` {"creature|piece": last round}.
An area of the owner whose ``profile`` has ``field`` grows a pickup each turn (``scatter``) and makes
pieces free (``free_pieces``).
"""

from copy import deepcopy

from . import needle
from .d20_rewrite import pool_id
from .gate2_engine import _roll
from .history_feed import note

PICKUPS = "field_round_pickups"
TIMER = "field_round_mark"
STORED = "field_round_hit"
TAKEN = "field_round_taken"
WORN = "field_round_worn"


def fielders(engine):
    """{actor id: its field rules}; empty in a fight without any, which every hook asks first."""
    rows = engine.typed_passive_rows
    held = engine.__dict__.get("_field_rules")
    if held is None or held[0] is not rows or held[1] != len(rows):
        rules = {key: row for key, passives in rows.items() for row in passives if row["block"] == "field_rules"}
        held = engine.__dict__["_field_rules"] = (rows, len(rows), rules)
    return held[2]


def run(engine, owner, target, source, effects, name=None):
    from .typed_reactions import _run_generic_effects

    row = {"feature_id": source, "numbers": needle.numbers_of(engine, owner), "effects": effects, "free": True,
           **({"name": name} if name else {})}
    return _run_generic_effects(engine, owner, target, row, effects, engine._active_intent)


def enemies(engine, actor, feet):
    return [other for other in engine.state.actors.values() if other.active and other.team_id != actor.team_id
            and engine._distance_actor_to_actor(actor, other) <= feet]


def grounds(engine, owner, key):
    """The owner's areas whose profile's ``field`` has ``key``."""
    from .zones import typed_zones

    return [zone for zone in typed_zones(engine) if zone.owner_id == owner.entity_id
            and ((zone.trigger_profile.get("profile") or {}).get("field") or {}).get(key)]


def sure(engine, actor, target, name):
    """Whether its check of that name against this creature needs no roll: one that has ripened, or of a kind it has dressed."""
    from .creature_types import matches
    from .typed_executor import active

    rule = fielders(engine).get(actor.entity_id, {})
    return rule.get("sure_for") == name and target is not None and (
        active(engine, target, "ripened") or bool(rule.get("knows_dressed")) and matches(target, rule.get("dressed", ())))


# ---------------------------------------------------------------- what comes home
def trade_gain(ctx, effect):
    """One Lot of the creature for the harvester, once from each use on each creature. The Factory files it after the step."""
    from .creature_types import labels

    target, kept = ctx.target, ctx.actor.turn_flags.setdefault("field_round_lots", [])
    key = f"{ctx.source}|{target.entity_id}"
    if key in kept:
        return
    kept.append(key)
    numbers = needle.numbers_of(ctx.engine, target)
    _gained(ctx.engine, ctx.actor, ctx.source, f"{ctx.actor.display_name} has one Lot of {target.display_name}.", dict(
        item="lot", quality=effect["quality"], name=f"{effect.get('label', 'Essence')} of {target.display_name}", kinds=sorted(labels(target)),
        level=numbers["cl"], cl=ctx.numbers["cl"], pb=ctx.numbers["pb"], resists=list(target.damage_resistances),
        movement="fly" if target.fly_speed_ft else "swim" if target.swim_speed_ft else "burrow" if target.burrow_speed_ft else ""))


def _gained(engine, actor, source, text, payload):
    engine._append_event("TRADE_GAINED", source, actor_id=actor.entity_id, payload=payload)
    note(engine, source, actor, text)


def went_home(engine, creature):
    """A called beast that leaves alive may give its promise again."""
    owner = engine.state.actors[creature.summon["owner"]]
    back = fielders(engine).get(owner.entity_id, {}).get("promise_back")
    if back and creature.summon["source"] == back["of"] and _roll(engine, owner.entity_id, "1d6", "PROMISE") >= back["from"]:
        owner.resources["resource:item.harvest.beast_promise"] += 1
        _gained(engine, owner, back["of"], f"{creature.display_name} gives {owner.display_name} its promise again.", {"item": "promise"})


# ---------------------------------------------------------------- pickups
def _place(engine, owner, rule, cell, kind=None):
    kinds = list(rule["pickups"])
    kind = kind or kinds[_roll(engine, owner.entity_id, f"1d{len(kinds)}", "FIELD_PICKUP") - 1]
    owner.turn_flags.setdefault(PICKUPS, {})[cell] = [kind]
    note(engine, rule["pickups_source"], owner, f"A {kind} {rule['pickup_name']} comes up.")


def aims(owner, action):
    """Where an area that can only start at the owner's own pickups may be aimed."""
    if ((action.parameters.get("typed") or {}).get("area") or {}).get("on_pickup"):
        for cell in owner.turn_flags.get(PICKUPS, ()):
            x, y, z = needle.parse_cell(cell)
            yield owner.position.model_copy(update={"x": x, "y": y, "z": z})


def _open(engine, owner, cells):
    """The empty ground squares among these."""
    full, taken = {*engine._occupied_cells_except(owner.entity_id), *engine._actor_cells(owner)}, owner.turn_flags.get(PICKUPS, {})
    ground = [cell.model_copy(update={"z": 0}) for cell in cells if (cell.x, cell.y) not in full]
    return [cell for cell in ground if needle.cell_id(cell) not in taken and not engine.grid.terrain_at(cell, "BLOCKED")]


def scatter(engine, owner, rule, count):
    """That many pickups on empty squares in range, at random."""
    options = _open(engine, owner, needle.free_cells(engine, owner, rule["radius"]))
    for _ in range(min(count, len(options))):
        at = _roll(engine, owner.entity_id, f"1d{len(options)}", "FIELD_POSITION") if len(options) > 1 else 1
        _place(engine, owner, rule, needle.cell_id(options.pop(at - 1)))


def grow(engine, owner, rule, cells, kind=None):
    """One pickup on an empty square of ``cells`` the owner chooses; the computer's stands at its feet, toward an enemy."""
    cells = _open(engine, owner, cells)
    if not cells:
        return
    feet, foes = engine.grid.distance_ft, [foe.position for foe in enemies(engine, owner, 600)]
    cells.sort(key=lambda cell: (feet(cell, owner.position), min((feet(cell, foe) for foe in foes), default=0), cell.y, cell.x))
    spots = {needle.cell_id(cell): {"x": cell.x, "y": cell.y, "z": cell.z} for cell in cells}
    name = rule["pickup_name"].capitalize()
    picked = needle.ask(engine, engine._active_intent, needle.checkpoint_id(engine, "field_grow", owner.entity_id, str(len(spots))), owner,
                        "choice:needle.field_grow", list(spots), name=name, space_cells=spots,
                        labels={key: f"{spot['x']},{spot['y']}" for key, spot in spots.items()},
                        prompt=f"{name}: choose the square where it comes up.")
    _place(engine, owner, rule, picked[0] if picked else next(iter(spots)), kind)


def collect(engine, actor, point):
    """Whoever enters the square of a friend's pickup has it at once, one a turn."""
    if not (rules := fielders(engine)) or actor.turn_flags.get("picked_here"):
        return
    cell = needle.cell_id(point)
    for key, rule in rules.items():
        owner = engine.state.actors[key]
        if owner.team_id == actor.team_id and cell in owner.turn_flags.get(PICKUPS, ()):
            actor.turn_flags["picked_here"] = True
            run(engine, owner, actor, rule["pickups_source"], rule["pickups"][_use(owner, cell)], rule["pickup_name"].capitalize())
            return


def lying(engine, actor=None):
    """(owner, its rules, x, y, kinds) of every pickup on the map, or of those this creature may take."""
    return [(engine.state.actors[key], rule, *needle.parse_cell(cell)[:2], kinds) for key, rule in fielders(engine).items()
            if actor is None or engine.state.actors[key].team_id == actor.team_id
            for cell, kinds in engine.state.actors[key].turn_flags.get(PICKUPS, {}).items()]


def _use(owner, cell):
    """Take one use from a pickup; the last one clears the square."""
    uses = owner.turn_flags[PICKUPS][cell]
    kind = uses.pop(0)
    if not uses:
        del owner.turn_flags[PICKUPS][cell]
    return kind


def _aim(ctx):
    return getattr(ctx.intent, "destination", None) or ctx.damage_cache["_checkpoint_aim"]


def burst(ctx, effect):
    """The pickup at the aim is used up, and its kind decides the damage and what follows a failed save."""
    from .typed_executor import run_effects

    kind = _use(ctx.actor, needle.cell_id(_aim(ctx)))
    save = deepcopy(effect["effects"][0])
    save["on_fail"][0]["damage_types"] = [effect["types"][kind]]
    save["on_fail"].append(effect["riders"][kind])
    run_effects(ctx, [save])


def flush(ctx, effect):
    """Each of the user's pickups in the area has one more use."""
    from .typed_executor import area_cells

    cells = {(cell.x, cell.y) for cell in area_cells(ctx.engine, ctx.actor.position, _aim(ctx), ctx.typed["area"])}
    for cell, uses in ctx.actor.turn_flags.get(PICKUPS, {}).items():
        spot = needle.position_of(cell)
        if (spot.x, spot.y) in cells:
            uses.append(uses[-1])


# ---------------------------------------------------------------- the ripening mark
def mark(ctx, effect):
    """One creature hangs, or with ``shared`` every enemy within ``radius`` does.

    ``again_for``: cut or overripe it begins anew, for so many turns of its owner."""
    ctx.actor.turn_flags[TIMER] = dict(effect, source=ctx.source, name=ctx.action.display_name, stage=0,
                                       target=None if effect.get("shared") else ctx.target.entity_id)


def _hanging(engine, actor, timer):
    """The creatures a cut would reach now."""
    if timer["target"]:
        target = engine.state.actors[timer["target"]]
        return [target] if target.active else []
    return enemies(engine, actor, timer["radius"])


def _ripen(engine, actor, rule):
    """At the end of its owner's turn a mark ripens by one; past its last stage it is over or begins anew."""
    timer = actor.turn_flags[TIMER]
    left = timer["again_for"] = timer.get("again_for", 0) - 1
    last = timer["stage"] == len(timer["stages"])
    if last and rule.get("extra_turn") and not actor.turn_flags.get("field_round_extended"):
        actor.turn_flags["field_round_extended"] = True
    elif left == 0 or last and left < 0 or timer["target"] and not _hanging(engine, actor, timer):
        del actor.turn_flags[TIMER]
        return
    elif last:
        timer["stage"] = 0
    else:
        timer["stage"] += 1
    if timer["target"]:
        run(engine, actor, engine.state.actors[timer["target"]], timer["source"], timer["refresh"])


def _cut(ctx, target, rule):
    """After a hit its owner may cut what hangs."""
    from .factory_compiler import _expected_damage
    from .typed_executor import run_effects

    engine, actor, timer = ctx.engine, ctx.actor, ctx.actor.turn_flags[TIMER]
    hanging = _hanging(engine, actor, timer)
    if not timer["stage"] or target not in hanging or timer["target"] and ctx.typed.get("source") not in rule["cuts"]:
        return
    effects = [timer["stages"][timer["stage"] - 1]]
    last = timer["stage"] == len(timer["stages"])
    ripe = last or target.current_hp <= _expected_damage(effects, ctx.numbers)
    options = ["Cut", "Let it hang"]
    if needle.ask(engine, engine._active_intent, needle.checkpoint_id(engine, "field_cut", actor.entity_id, target.entity_id), actor,
                  "choice:needle.field_cut", options, name=timer["name"], target_id=target.entity_id,
                  preferred=options if ripe else options[::-1],
                  prompt=f"{timer['name']}: ripe {timer['stage']} of {len(timer['stages'])}. Cut now?") != ["Cut"]:
        return
    if timer.get("again_for", 0) > 0:
        timer["stage"] = 0
    else:
        del actor.turn_flags[TIMER]
    if timer["target"]:
        run_effects(ctx, effects)
    else:
        for foe in hanging:
            run(engine, actor, foe, timer["source"], effects, timer["name"])


def _pass_on(engine, actor, fallen, rule):
    """What hung fell: the nearest creature its owner has read within 30 feet of it hangs in its place."""
    from .typed_executor import bears_mark

    timer = actor.turn_flags.get(TIMER, {})
    if timer.get("target") == fallen.entity_id and "again_for" in timer:
        read = [foe for foe in enemies(engine, actor, 10 ** 6) if engine._distance_actor_to_actor(fallen, foe) <= 30
                and (rule.get("waive_mark") or bears_mark(foe, actor.entity_id, "Weak Point"))]
        if read:
            timer["target"] = min(read, key=lambda foe: engine._distance_actor_to_actor(fallen, foe)).entity_id


# ---------------------------------------------------------------- pieces
def store_hit(ctx, effect):
    """Dice for the bearer's next hit; with ``reduce``, dice off its next damage, within a minute."""
    from .typed_executor import _effect_dice

    who = ctx.actor if effect["applies_to"] == "self" else ctx.target
    who.turn_flags.setdefault(STORED, []).append(
        dict(dice=_effect_dice(ctx, effect), flat=effect.get("flat", 0), types=effect.get("damage_types"), reduce=effect.get("reduce"),
             by=(ctx.actor if effect.get("reduce") else who).entity_id, turns=10))


def _worn(engine, owner, bearer):
    """The pieces that still sit on a creature."""
    worn = owner.turn_flags.get(WORN, {})
    return [key for key, until in worn.items() if key.split("|")[0] == bearer.entity_id and until >= engine.state.round_number]


def _menu(engine, actor, target, rule, price):
    """Every piece not yet taken from this creature, and who could wear it."""
    taken = actor.turn_flags.get(TAKEN, {}).get(target.entity_id, ())
    held = actor.resources.get(pool_id(actor, "cp"), 0)
    options = []
    for name, rows in rule["pieces"].items():
        if name in taken:
            continue
        loss = [row for row in rows if row.get("applies_to") != "self"]
        ways = [(name, price, rows)]
        if name in rule.get("worn", ()):
            ways += [(f"{name}, sewn on {'yourself' if who is actor else who.display_name}", price + rule["wear"],
                      [dict(type="wear_piece", applies_to="self", piece=name, bearer=who.entity_id, effects=rule["worn"][name]), *loss])
                     for who in engine.state.actors.values() if who.active and who.team_id == actor.team_id
                     and engine._distance_actor_to_actor(actor, who) <= 5 and len(_worn(engine, actor, who)) < 2]
        options += [dict(label=label, effects=[*effects, dict(type="piece_taken", applies_to="self", piece=name)],
                         **({"costs": [["cp", cost]]} if cost else {})) for label, cost, effects in ways if cost <= held]
    return dict(type="choose_effects", name=rule["pieces_name"], count=1, allow_decline=True, options=options)


def take_piece(ctx, effect):
    """One piece beside the turn's ordinary one, for nothing more."""
    if rule := fielders(ctx.engine).get(ctx.actor.entity_id, {}):
        if rule.get("pieces") and ctx.target.active:
            _take(ctx.engine, ctx.actor, ctx.target, rule, 0)


def _take(engine, actor, target, rule, price):
    menu = _menu(engine, actor, target, rule, price)
    if menu["options"]:
        run(engine, actor, target, rule["pieces_source"], [menu], rule["pieces_name"])


def piece_taken(ctx, effect):
    engine, actor = ctx.engine, ctx.actor
    actor.turn_flags.setdefault(TAKEN, {}).setdefault(ctx.target.entity_id, []).append(effect["piece"])
    rule = fielders(engine)[actor.entity_id]
    if rule.get("waive_mark") and rule.get("pickups"):  # one comes up beside the creature
        grow(engine, actor, rule, needle.free_cells(engine, ctx.target, 5))


def wear_piece(ctx, effect):
    bearer = ctx.engine.state.actors[effect["bearer"]]
    ctx.actor.turn_flags.setdefault(WORN, {})[f"{bearer.entity_id}|{effect['piece']}"] = ctx.engine.state.round_number + 10
    run(ctx.engine, ctx.actor, bearer, ctx.source, effect["effects"])


def hit(ctx, target):
    """After a hit: what was stored for it, the cut, then a piece."""
    if not (rules := fielders(ctx.engine)):
        return
    from .typed_executor import bears_mark, run_effects

    engine, actor = ctx.engine, ctx.actor
    flags, rule = actor.turn_flags, rules.get(actor.entity_id)
    if stored := [bonus for bonus in flags.get(STORED, ()) if not bonus["reduce"]]:
        flags[STORED] = [bonus for bonus in flags[STORED] if bonus["reduce"]]
        run_effects(ctx, [dict(type="damage", applies_to="target", dice=bonus["dice"], flat=bonus["flat"],
                               damage_types=bonus["types"] or ["slashing"]) for bonus in stored])
    if rule is None:
        return
    if TIMER in flags:
        _cut(ctx, target, rule)
    if rule.get("pieces") and not flags.get("piece_taken") and target.active and (
            rule.get("waive_mark") or bears_mark(target, actor.entity_id, rule["requires"])):
        from .zones import _inside

        free = any(_inside(engine, target, zone) for zone in grounds(engine, actor, "free_pieces"))
        before = len(flags.get(TAKEN, {}).get(target.entity_id, ()))
        _take(engine, actor, target, rule, 0 if free else rule["price"])
        flags["piece_taken"] = len(flags.get(TAKEN, {}).get(target.entity_id, ())) > before


# ---------------------------------------------------------------- the moments of a fight
def opening(engine, actor):
    """Initiative: the first pickups come up, and one creature may be read."""
    if not (rule := fielders(engine).get(actor.entity_id)):
        return
    if rule.get("scatter"):
        scatter(engine, actor, rule, rule["scatter"])
    if rule.get("opening_check") and (foes := enemies(engine, actor, rule["reach"])):
        from .save_context import pick

        names = {foe.entity_id: foe.display_name for foe in foes}
        for key in pick(engine, actor, "field_read", rule["opening_check_name"], list(names), subject=actor, labels=names, choose="Choose one enemy."):
            run(engine, actor, engine.state.actors[key], rule["opening_check_source"], [rule["opening_check"]], rule["opening_check_name"])


def event(engine, actor, kind):
    if not (rules := fielders(engine)):
        return
    rule = rules.get(actor.entity_id)
    if kind == "turn_end":
        for holder in engine.state.actors.values():
            if STORED in holder.turn_flags:
                for bonus in holder.turn_flags[STORED]:
                    bonus["turns"] -= bonus["by"] == actor.entity_id
                holder.turn_flags[STORED] = [bonus for bonus in holder.turn_flags[STORED] if bonus["turns"]]
        if rule and TIMER in actor.turn_flags:
            _ripen(engine, actor, rule)
    elif kind == "creature_turn_start":
        collect(engine, actor, actor.position)
        if rule and rule.get("pickups"):
            _own_turn(engine, actor, rule)
    else:
        for key, rule in rules.items():
            owner = engine.state.actors[key]
            _pass_on(engine, owner, actor, rule)
            if rule.get("scatter") and owner.active and engine._distance_actor_to_actor(owner, actor) <= rule["radius"]:
                _place(engine, owner, rule, needle.cell_id(actor.position))


def _own_turn(engine, actor, rule):
    from .typed_executor import active

    for zone in grounds(engine, actor, "scatter"):
        grow(engine, actor, rule, zone.affected_cells)
    if rule.get("grow_in_state") and active(engine, actor, rule["grow_in_state"]):
        from .save_context import pick

        kind = pick(engine, actor, "field_kind", rule["pickup_name"].capitalize(), list(rule["pickups"]), subject=actor, optional=False,
                    preferred=["Wood" if actor.current_hp * 2 <= actor.maximum_hp else "Fire"], choose="Choose its Phase.")
        grow(engine, actor, rule, needle.free_cells(engine, actor, 5), kind[0])
