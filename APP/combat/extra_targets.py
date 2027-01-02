"""More creatures than the one aimed at, "up to N creatures of your choice".

  extra_targets  {"count": "pb" | "double_pb" | 3, "count_by_cl": [[lo, hi, n]], "sight": true, "range_ft": 60, "range_ft_by_cl": [[lo, hi, ft]], "bearing_mark": "<mark>", "in_my_zone": true, "within_ft_of_first": 10, "within_ft_of_first_by_cl": [[lo, hi, ft]], "effects": [...]}

"Target: Creatures of your choice up to your Proficiency Bonus ... Each target must be able to perceive you and must make a Wisdom saving throw" (Face That
Halts the Army); "Creatures of your choice up to twice your Proficiency Bonus that can perceive you" (Beauty Beyond Form).  The table offers such an ability
against one creature at a time (the one the user aims at); the existing bounded choice transport selects up to ``count`` creatures
within ``range_ft`` (the ability's own range by default; "reach": the user's melee reach, "thrown": how far its thrown weapon goes) that can perceive the user (``sight``, default on). Allies and the user are eligible
unless ``who`` is "hostile"; ``area_only`` limits the choice to the compiled area; ``prefer``: "all_hostile" makes every eligible hostile
creature (up to ``count``) the default pick instead of the aimed one alone, "nearest" whoever stands nearest to the aimed one, "toughest" whoever has the most Hit Points left. Each chosen creature receives the nested effects.
``hops`` repeats a move and fresh pick, paying ``price`` after the prepaid first step. ``beside_mark`` permits a marked
arrival and lifting one mark instead; a different failed target gains the ``grant``. ``longer`` changes the maximum
in its state and can ``gather`` marks from failed recipients onto one of them before ``then``.
``party`` chooses one source of this user’s named state and takes all its bearers in place of the single pick.
``captive`` restricts the pool to the bound object’s holder; ``willing`` asks each included creature for consent.
``between`` (feet): only who stands on the straight line from the user to the first, farther than that from both.
``remember_as`` names the chosen secondary target for a later save's ``also_linked`` on this event only.
The aimed creature is the default, not an instruction to affect additional creatures. A
target that cannot perceive the user is left out (the aimed one too: nothing happens to it).  Nothing else about the effects changes, so each target
makes its own saving throw.  ``within_ft_of_first`` additionally requires each chosen creature to stand within that many feet of the aimed creature
(excluding it unless ``exclude_first`` is false), for a clause that picks the extra creature next to the first one rather than next to the user; the aimed creature keeps its
own effects either way. ``first: "host"`` measures from the old host on return, not from where the user emerges.  ``mark_reach`` ({"mark", "ft"}): so much farther when either of the two bears that mark of the user.  ``within_ft_of_first_by_cl`` replaces that distance in a Cultivation Level band ("15 feet at CL 11"), read the same way as
``range_ft_by_cl``.  ``choose``: false takes every one of them unasked ("creatures within 10 feet of it": a burst).  ``behind_first``
({"shape": "cone", "size_ft": 15}) takes the creatures in that area running on behind the aimed one, away from the user; ``half_damage``: they
take half.  ``chain``: one after the other, each measured from the one before ("leap to up to PB targets, each within 30 feet
of the previous"); ``stops_unless``: no further than the first that is not in this state now.  Inert without the key.  Read by combat/effect_kinds.py (the EFFECTS registry).
The pool first goes through the one selector (combat/target_selection.py) for ``who``/``requires_mark``/
``requires_condition``; ``affected`` (the user, or one the use that raised the event is aimed at); ``bearing_mark``, ``in_my_zone`` (true: in an area of the user; "beside": in or within 5 feet of one;
"ended <area name>": where that area lay when it ended), ``held`` (it is in the user's own space away from the fight),
``range_from_user: "left"`` measures from the footprint at the start of the latest movement.
``beside_departure`` (next to where the user stood before this teleport; "or_arrival": or to where it stands now),
``reached_on_the_way`` (it came within ``range_ft`` as the user walked this turn; "reach" there is the user's melee reach), ``beside_the_way``
(it was within ``range_ft`` of any square of that walk) and ``near_summon`` ({"summon": group, "within_ft": N}: beside one of the user's own creatures of that group; ``near_my_zone`` is the same for an area)
``from`` (["self", "first", "<area ability>"]: with ``area``, the user picks where the shape starts, itself, the struck creature or one
of its areas ("mark:<name>": whatever bears that mark of the user, "summon:<group>": its creatures, "allies"), and which creature it points at; ``to``: the
same words, for a line that runs from one of these places to one of those, no farther apart than the area is long; ``beyond_ft`` continues past the end by that many feet;
``may_include_first``: it may catch the struck creature too); ``through: "left"`` aims through the user's previous space, ``if_harmed``
({"least": 2, "effects": [...]}: when that many of them lost Hit Points to it),
``burst`` ({"name", "within_ft", "radius_ft"}: whoever is this near to a point the user picks)
``spend_places``: choose and erase one named mark within ``endpoints_ft`` (its saved cell is the destination of ``then``),
or two with a line ``area`` (``along`` and ``midpoint`` place zone specs on the cut and at its middle, even without victims).
``covering_origins``: aim an area from each of "targets", or from "first" (with ``behind_first``, add an optional aim if
``extra_if`` holds there); take their union once, with ``overlap_disadvantage`` on saves where two origins cover the creature.
``pair`` ({"area": "beacon", "within_ft": 60}) spends one area per creature, as its center ("leave": 1 keeps one standing);
``deal`` ("pool_spent"): so many pieces are shared out among the chosen, one or more each, as the user likes; to the effects ``pool_spent`` is how many this one got;
``one_hand: true`` takes one gripping hand's occupants; with ``fewest`` nothing happens below that number; ``after_protected``: the ally this Reaction shields is the first of the ``count``;
and ``requires_state`` (a state of event_filters, or any of several; one that is a list needs all of its states) are checked per creature in ``eligible`` below.
"""
import copy
from dataclasses import replace
from typing import Any

from .relation_models import opposed



def _count(ctx: Any, row: dict[str, Any], options: int) -> int:
    """The printed count, by CL band first (``count_by_cl``): "any" takes every eligible creature; a paid or
    pb/double_pb/int count goes through the one selector (target_selection.target_count). A paid count may have no free targets."""
    from .target_selection import target_count
    from .typed_amounts import by_cl

    if "count" not in row and "count_by_cl" not in row:
        return 1
    value = by_cl(row.get("count_by_cl"), ctx.numbers, row.get("count"))
    if value is None:
        return 1
    if value == "any":
        return options
    count = target_count(ctx, {"count": value})
    return count if isinstance(value, dict) else max(1, count)


def hops(ctx: Any, row: dict[str, Any]) -> None:
    from .event_filters import _in_state
    from . import mark_limits, paid_relocation
    from .save_context import pick
    from .typed_executor import run_effects

    engine, actor, price = ctx.engine, ctx.actor, row["price"]
    longer = row.get("longer") or {}
    if longer and not _in_state(engine, actor, actor, longer["state"]):
        longer = {}
    beside = row.get("beside_mark") or {}
    mark = beside.get("mark")
    reached = []
    for step in range(longer.get("hops", row["hops"])):
        bearer = ctx.target if not step and row.get("first_mark") else None
        paid = not step and not bearer
        if step and beside:
            choices = {t.entity_id: t.display_name for t in engine.state.actors.values() if t.active and opposed(t, actor)
                       and mark_limits.count(engine, actor, t, mark) and engine._distance_actor_to_actor(actor, t) <= beside["within_ft"]}
            if choices and (chosen := pick(engine, actor, "beside", mark, list(choices), subject=actor, labels=choices,
                                           preferred=list(choices)[:1], prompt=f"Arrive beside a creature bearing {mark}?")):
                bearer = engine.state.actors[chosen[0]]
        lift = bearer and not paid and (not actor.resources.get(price) or pick(engine, actor, "lift", mark, [mark],
                    subject=bearer, preferred=[mark], prompt=f"Spend a {mark} instead?"))
        if not (paid or lift or actor.resources.get(price)):
            break
        move = row["move"]
        if bearer:
            move = {**move, "distance_ft": beside["within_ft"], "destination_filter": lambda p: engine._distance_actor_to_cell(bearer, p) <= 5}
        if not paid_relocation.reaction_teleport(ctx, move):
            break
        if lift:
            mark_limits.spend(engine, actor, bearer, mark, ctx.source)
        elif not paid:
            engine._spend_costs(actor, ((price, 1),), ctx.source)
        for other in _pick(ctx, row, reached):
            reached.append(other)
            if lift and other is not bearer and other.entity_id in ctx.damage_cache.get("failed_recipients:" + row["failed"], ()):
                run_effects(ctx.on_hit_context(other), [row["grant"]])
    if longer:
        run_effects(ctx, longer["then"])


def extra_targets(ctx: Any, row: dict[str, Any]) -> None:
    if mark := row.get("split_attack"):  # an answer to technique_used; only double its strikes, not payment or benefits
        from .typed_executor import bears_mark, run_effects

        cast = ctx.engine._typed_pending_technique["context"]
        if len(cast.targets) != 1 or cast.typed.get("area") or not bears_mark(cast.targets[0], ctx.actor.entity_id, mark):
            return
        attacks = [one for one in cast.typed["effects"] if one["type"] == "attack"]
        if attacks:
            run_effects(cast, [{"type": "spend_mark", "mark": mark, "applies_to": "target"}])
            extra = {key: value for key, value in row.items() if key != "split_attack"}
            extra["effects"] = [{**one, "continues_hit": True} for one in attacks]
            cast.typed["effects"] = [*cast.typed["effects"], extra]
        return
    if row.get("spend_places"):
        return _spend_places(ctx, row)
    if row.get("different"):
        reached = ctx.damage_cache.setdefault("_different", [])
        reached.extend(_pick(ctx, row, reached))
        return
    if not row.get("chain"):
        if not _pick(ctx, row) and row.get("otherwise"):
            from .typed_executor import run_effects
            run_effects(ctx, row["otherwise"])
        if (row.get("burst") or {}).get("shorten") and "_remaining" in ctx.damage_cache:
            from .typed_executor import _area_targets
            from .action_geometry import activate
            cast = ctx.engine._typed_pending_technique["context"]
            aim = cast.damage_cache["_checkpoint_aim"]
            start = ctx.damage_cache["_remaining"][0]
            origin = {"id": cast.actor.entity_id, "position": start.model_dump(), "fixed": 1}
            with activate(ctx.engine, cast.actor, cast.source, origin):
                cast.targets[:] = _area_targets(ctx.engine, cast.actor, aim, cast.typed["area"], typed=cast.typed)
            cast.target = cast.targets[0] if len(cast.targets) == 1 else None
        return
    _chain(ctx, row)


def _shares(ctx: Any, row: dict[str, Any], chosen: list[Any]) -> dict[str, int]:
    """How many of the pieces to ``deal`` each of them gets: one at least, the last whatever is left. The computer deals evenly."""
    from .save_context import pick

    left, shares = ctx.formula(row["deal"]), {}
    for waiting, other in zip(range(len(chosen) - 1, -1, -1), chosen):
        most = left - waiting
        shares[other.entity_id] = int(pick(ctx.engine, ctx.actor, "deal", ctx.action.display_name, [str(n) for n in range(1, most + 1)], subject=other, optional=False,
                                           preferred=[str(-(-left // (waiting + 1)))], prompt=f"{ctx.action.display_name}: how many of {left} for {other.display_name}?")[0]) if waiting and most > 1 else most
        left -= shares[other.entity_id]
    return shares


def _chain(ctx, row, preview=None):
    from .event_filters import _in_state

    reached = [ctx.target]
    for _ in range(_count(ctx, row, len(ctx.engine.state.actors))):
        chosen = _pick(replace(ctx, target=reached[-1], targets=[reached[-1]]), {**row, "count": 1}, reached, preview=preview)
        if not chosen:
            break
        reached += chosen
        if row.get("stops_unless") and not _in_state(ctx.engine, ctx.actor, chosen[0], row["stops_unless"]):
            break
    return reached[1:]


def _burst_center(ctx: Any, burst: dict[str, Any], inside=None) -> Any:
    """The point the user puts a burst on ("one point within 120 feet"), when no action was aimed for it."""
    from .gate2_engine import MOVE_QUESTION, _legal_center
    from .needle import cell_id
    from .save_context import pick

    engine, me = ctx.engine, ctx.actor
    if burst.get("at") == "breach":
        return engine._broken_at
    foes = [other.position for other in engine.state.actors.values() if other.active and opposed(other, me)]
    cells = {cell_id(cell): cell for cell in engine.grid.cells_in_radius(me.position, burst["within_ft"] // engine.grid.square_size_ft)
             if _legal_center(engine, cell) and (inside is None or cell in inside.affected_cells)}
    if burst.get("shorten"):
        from .action_geometry import point
        from .typed_executor import _shape_origin, in_area
        cast = engine._typed_pending_technique["context"]
        start, area = point(engine, cast.actor), cast.typed["area"]
        aim = cast.damage_cache["_checkpoint_aim"]
        origin = _shape_origin(start, aim, area)
        cells = {k: p for k, p in cells.items() if p != origin and in_area(engine, start, aim, p, area)
                 and engine._line_of_sight_actor_to_cell(me, p)}
        if not cells:
            return None
    order = sorted(cells, key=lambda key: (min((engine.grid.distance_ft(cells[key], foe) for foe in foes), default=0), key))
    chosen = pick(engine, me, MOVE_QUESTION + "burst", burst["name"], order, subject=me, preferred=order[:1], optional=False,
                  labels={key: f"Put it at {cell.x},{cell.y}" for key, cell in cells.items()},
                  trigger=f"{burst['name']}: a point within {burst['within_ft']} feet", prompt_context={"action_name": burst["name"]})
    spot = cells[chosen[0]]
    if burst.get("shorten"):
        size = min(area["size_ft"], engine.grid.distance_ft(origin, spot))
        cast.typed["area"] = {**area, "size_ft": size}
        if spec := cast.typed.get("zone_spec"):
            cast.typed["zone_spec"] = {**spec, "size_ft": size}
        ctx.damage_cache["_remaining"] = start, aim, cast.typed["area"]
    return spot


def _places(ctx: Any, words: list[str], first: Any) -> list[tuple[str, Any]]:
    """(label, position) of everything these words name: where a shape may start, or end."""
    from .action_geometry import marked_places
    from .gate2_engine import _areas_of
    from .gate2_runtime_models import Position
    from .zones import owned

    engine, me, out = ctx.engine, ctx.actor, []
    for word in words:
        kind, _, name = word.partition(":")
        if word == "self":
            out.append(("you", me.position))
        elif word == "first":
            out.append((first.display_name, first.position))
        elif word == "targets":
            out += [(other.display_name, other.position) for other in ctx.targets]
        elif word == "allies":
            out += [(other.display_name, other.position) for other in engine.state.actors.values()
                    if other.active and other is not me and other.team_id == me.team_id]
        elif kind in ("mark", "summon"):
            out += [(place["label"], Position(**place["position"])) for place in marked_places(engine, me, {kind: name, "reach_ft": 1000})]
        else:
            out += [(zone.trigger_profile.get("name") or "your area", zone.center) for zone in _areas_of(engine, me, word) or owned(engine, me, word)]
    return out


def _aimed_shape(ctx: Any, row: dict[str, Any], first: Any, *, covering=None, bodies=None, preview=None) -> tuple[Any, bool]:
    """Where a shape with several starting places ("from") starts and points, as the user picks it: (the test whether a square is in
    it, whether the struck creature counts). ``to: ["targets"]`` counts paths for ``overlap`` and lays ``along`` terrain on their union; ``midpoint: true`` sets the pull center.
    ``endpoints_ft`` limits both places (e.g. 120). It starts out on the pick that catches the most enemies and the fewest friends."""
    from .needle import CHOICE, ask, checkpoint_id
    from .typed_executor import in_area

    engine, me = ctx.engine, ctx.actor
    area = row.get("area") or row["behind_first"]
    independent = covering is not None
    if independent:
        from .needle import cell_id

        starts = [(first.display_name, first.position)]
        aims = [(cell_id(cell), cell) for cell in engine.grid.cells_in_radius(first.position, area["size_ft"] // engine.grid.square_size_ft)]
    else:
        starts = _places(ctx, row["from"], first)
        bodies = preview if preview is not None else [other for other in engine.state.actors.values() if other.active]
        aims = _places(ctx, row["to"], first) if row.get("to") else [(foe.display_name, foe.position) for foe in bodies if opposed(foe, me)]
    ways = {}
    for place, (label, at) in enumerate(starts):
        for goal, (toward, aim) in enumerate(aims):
            if row.get("endpoints_ft") and max(engine._distance_actor_to_cell(me, cell) for cell in (at, aim)) > row["endpoints_ft"]:
                continue
            if row.get("to"):
                area = {**area, "size_ft": engine.grid.distance_ft(at, aim)}
            if aim == at or row.get("to") and area["size_ft"] > row["area"].get("size_ft", area["size_ft"]):
                continue
            if row.get("beyond_ft"):
                area = {**area, "size_ft": area["size_ft"] + row["beyond_ft"]}
            enemies = fresh = 0
            hits_first = False
            for other in bodies:
                if other is me or not in_area(engine, at, aim, other.position, area):
                    continue
                if independent and not covering[other.entity_id]:
                    fresh += 1
                if other is first:
                    hits_first = True
                elif opposed(other, me):
                    enemies += 1
            include = row.get("may_include_first") and hits_first and label != first.display_name
            for struck in (False, True) if include else (independent,):
                count = enemies + int(struck and hits_first and opposed(first, me))
                score = (fresh, count) if independent else count
                text = f"From {label} {'to' if row.get('to') else 'toward'} {toward}" + (f", {first.display_name} too" if struck and not independent else "")
                key = toward if independent else f"{place}:{goal}:{int(struck)}"
                ways[key] = (score, f"{text} ({count} caught)", area, struck, at, aim)
    if row.get("to") == ["targets"]:
        if terrain := row.get("along"):
            from .terrain_patches import create_patch
            from .typed_executor import area_cells

            cells = {(p.x, p.y, p.z): p for _, _, area, _, at, aim in ways.values() for p in area_cells(engine, at, aim, area)}
            if cells:
                create_patch(engine, owner_id=me.entity_id, source=ctx.source, center=me.position, radius_ft=0,
                             cells=cells.values(), effect=terrain, numbers=ctx.numbers)
        return lambda cell: sum(in_area(engine, at, aim, cell, area) for _, _, area, _, at, aim in ways.values()), True
    if not ways:
        return (lambda cell: False), False
    best = max(ways, key=lambda key: ways[key][0])
    if preview is not None:
        _, _, area, struck, at, aim = ways[best]
        return lambda cell: in_area(engine, at, aim, cell, area), struck
    name = row.get("choice_name") or ctx.action.display_name
    prompt = f"Aim from {first.display_name} at {at.x},{at.y}" if independent else f"{name}: choose where it starts and where it points"
    picked = ask(engine, ctx.intent, checkpoint_id(engine, "shape", ctx.source, (first if independent else me).entity_id), me, CHOICE + "shape", list(ways),
                 labels={key: way[1] for key, way in ways.items()}, preferred=[best], minimum=0 if row.get("extra_if") else 1,
                 maximum=1, allow_decline=bool(row.get("extra_if")), name=name, prompt=prompt)
    if not picked:
        return (lambda cell: False), False
    _, _, area, struck, at, aim = ways[picked[0]]
    if row.get("midpoint"):
        ctx.typed["_area_centre"] = ((at.x + aim.x) // 2, (at.y + aim.y) // 2)
    return lambda cell: in_area(engine, at, aim, cell, area), struck


def feet_from_user(engine: Any, actor: Any, action: Any, row: dict[str, Any]) -> int | None:
    """How far from its user such a row looks: 0 where an area already found sets the bounds, None without a weapon to throw."""
    from .attack_reach import melee_reach
    from .weapon_delivery import own_strike

    if row.get("wider"):
        from .event_filters import widest
        return widest(engine, actor, row, "range_ft")
    feet = row.get("range_ft", action.range_ft)
    if feet == "thrown":
        throw = own_strike(engine, actor, "thrown")
        return throw and throw.range_ft
    return melee_reach(engine, actor) if feet == "reach" else int(feet or 0)


ASKS = frozenset({"bearing_mark", "in_my_zone", "near_summon", "near_my_zone", "held", "requires_state"})


def _spend_places(ctx: Any, row: dict[str, Any]) -> None:
    """``spend_places``: one marked place is erased and "then" follows there, or two are, and the line between them strikes."""
    from . import action_geometry, needle, zones
    from .gate2_runtime_models import Position
    from .typed_executor import run_effects

    engine, me, mark = ctx.engine, ctx.actor, row["spend_places"]
    by_id = {place["id"]: place for place in action_geometry.marked_places(engine, me, {"mark": mark, "reach_ft": row["endpoints_ft"], "only": True})}
    count = 2 if row.get("area") else 1
    if len(by_id) < count:
        return
    picked = needle.ask(engine, ctx.intent, needle.checkpoint_id(engine, "places", ctx.source), me, needle.CHOICE + "places",
                        list(by_id), labels={key: place["label"] for key, place in by_id.items()}, name=ctx.action.display_name,
                        prompt=f"Choose {count} {mark} to erase", minimum=count, maximum=count, default_count=count, required=True)
    cells = [Position(**by_id[key]["position"]) for key in picked]
    if count == 2:
        _pick(ctx, row, segment=cells)
    for key in picked:
        action_geometry.use_up(engine, me, ctx.source, mark, place=by_id[key])
    if count == 1:
        run_effects(replace(ctx, destination=cells[0]), row["then"])
        return
    a, b = cells
    middle = Position(x=(a.x + b.x) // 2, y=(a.y + b.y) // 2, z=(a.z + b.z) // 2)
    if row.get("along"):
        line = [Position(x=x, y=y) for x, y in engine.grid.ray_cells(a, b)]
        zones.create(replace(ctx, damage_cache={}), {**row["along"], "cells": line}, at=middle)
    if row.get("midpoint"):
        zones.create(replace(ctx, damage_cache={}), row["midpoint"], at=middle)


def fits(engine: Any, actor: Any, other: Any, row: dict[str, Any]) -> bool:
    """Whether the creature bears the mark, is in the state and stands by the area or creature of the user that the row asks for."""
    from .event_filters import _in_state, beside_own_zone
    from .summons import nearest
    from .typed_executor import bears_mark, held_away, in_own_zone
    from .zones import owned

    if row.get("bearing_mark") and not bears_mark(other, actor.entity_id, row["bearing_mark"]):
        return False
    if row.get("in_my_zone") and not (beside_own_zone(engine, actor, other) if row["in_my_zone"] == "beside" else
                                      in_own_zone(engine, actor, other, row["in_my_zone"])):
        return False
    if row.get("near_summon") and nearest(engine, actor, row["near_summon"]["summon"], other, row["near_summon"]["within_ft"]) is None:
        return False
    beside = row.get("near_my_zone")  # {"name": area, "within_ft": 15}: this near the middle of one of them
    if beside and all(engine._distance_actor_to_cell(other, area.center) > beside["within_ft"] for area in owned(engine, actor, beside["name"])):
        return False
    if row.get("held") and not held_away(other, actor.entity_id):
        return False
    asked = row.get("requires_state")
    return not asked or any(_in_state(engine, actor, other, state) for state in ([asked] if isinstance(asked, str) else asked))


def next_behind(ctx: Any, origin: Any, through: Any, feet: int) -> Any:
    """The nearest creature within ``feet`` behind ``through``, on the line that comes from ``origin``; None without one."""
    from dataclasses import replace

    return next(iter(_pick(replace(ctx, actor=origin, target=through, targets=[through]), {
        "who": "any", "count": 1, "choose": False, "prefer": "nearest", "range_from_user": False, "sight": False, "exclude_first": True,
        "exclude_self": True, "behind_first": {"shape": "line", "size_ft": feet}, "effects": []}) or ()), None)


def _pick(ctx: Any, row: dict[str, Any], reached: Any = (), *, segment=None, preview=None) -> list[Any]:
    """``each: true`` resolves the effects separately for each chosen target, e.g. one area per bearer."""
    from . import needle, stealth
    from .event_filters import walked_routes
    from .typed_amounts import by_cl
    from .typed_executor import mark_condition_id, run_effects

    engine, actor = ctx.engine, ctx.actor
    # The already-aimed creature: the first real actor among the context's targets.  Some callers hand
    # ``ctx.target`` a fixture or non-actor entry, which would silently make every "within N feet of the
    # first target" test fail; falling through to the target list keeps those lanes working.
    first = next((subject for subject in (ctx.target, *(ctx.targets or ()))
                  if getattr(subject, "entity_id", None) in engine.state.actors), None)
    if row.get("first") == "doer":
        first = engine.state.actors[engine._event_doer]
    if row.get("first") == "host":
        first = engine.state.actors[ctx.typed["host"]]
    reach = feet_from_user(engine, actor, ctx.action, row)
    if reach is None:
        return
    reach = int(by_cl(row.get("range_ft_by_cl"), ctx.numbers, reach))
    if row.get("within_aura") and any(c.data.get("rule", {}).get("remote_touch") for c in ctx.actor.conditions.values()):
        reach = row["within_aura"]
    if row.get("action_reach"):
        from .attack_reach import maximum
        reach = int(maximum(engine, actor, ctx.action) or 0)
    sight = row.get("sight", True)
    # "Choose one additional creature within 10 feet of the target" (Nine-Needle Cascade): the extra
    # creature is picked relative to the already-aimed one, not to the user, so it gets its own,
    # independent distance test.  General: any "another creature near your first target" clause uses it.
    near_first = by_cl(row.get("within_ft_of_first_by_cl"), ctx.numbers, row.get("within_ft_of_first"))
    if near_first == "reach" and first is not None:
        from .attack_reach import natural_reach_ft
        near_first = natural_reach_ft(engine, first)
    # A clause that measures the extra creature from the already-aimed one ("within 10 feet of the
    # target") is not bounded by how far the extra creature stands from the user, so such a row turns
    # the user-distance test off with ``range_from_user: false``.  Absent, behaviour is unchanged.
    from_user = row.get("range_from_user", True)
    if from_user == "left":
        from .movement_history import latest_start
        departure = latest_start(engine, actor)
    # A single additional target can be picked in either radius.
    if row.get("or_near_summon"):
        from .summons import owned_by
        centers = owned_by(engine, actor.entity_id, row["or_near_summon"])
    # "In a 60-foot cone toward the attacker": the shape starts at the user and points at the already-aimed creature.
    shape = None
    if segment:
        from .typed_executor import area_cells
        area = {**row["area"], "size_ft": engine.grid.distance_ft(*segment)}
        shape = {(cell.x, cell.y) for cell in area_cells(engine, *segment, area)}
    elif row.get("from"):
        ctx = replace(ctx, typed=dict(ctx.typed))
        inside, struck = _aimed_shape(ctx, row, first)
        shape = {(other.position.x, other.position.y): hits for other in engine.state.actors.values()
                 if other.active and (hits := inside(other.position)) and (struck or other is not first)}
    elif row.get("area") and not row.get("covering_origins"):
        from .typed_executor import area_cells
        from .movement_history import latest_start
        aim = latest_start(engine, actor) if row.get("through") == "left" else first.position
        shape = {(cell.x, cell.y) for cell in area_cells(engine, actor.position, aim, row["area"])}

    burst = _burst_center(ctx, row["burst"]) if row.get("burst") else None
    if row.get("burst") and burst is None:
        return []
    behind = None
    if row.get("behind_first") and first is not None:
        from .typed_executor import in_area

        at, by = first.position, actor.position
        beyond = at.model_copy(update={"x": 2 * at.x - by.x, "y": 2 * at.y - by.y, "z": 2 * at.z - by.z})
        behind = lambda other: in_area(engine, at, beyond, other.position, row["behind_first"])

    line = set(engine.grid.effect_ray_cells(actor.position, first.position)) if "between" in row else None

    def away(other: Any) -> int:  # from where the technique starts now, which need not be the user
        if from_user == "either":
            return min(engine._distance_actor_to_actor(center, other) for center in (actor, first))
        if from_user == "left":
            return engine._distance_actor_to_actor(actor, other, actor_position=departure)
        if row.get("range_from_user"):
            return engine._distance_actor_to_actor(actor, other)
        return engine.grid.distance_between_cell_sets_ft(engine._effect_volume(actor), engine._actor_volume(other))

    def jump(other: Any) -> int:  # "Your arcs jump +10 feet farther when chaining to or from" a marked creature
        longer = row.get("mark_reach")
        marked = longer and any(mark_condition_id(longer["mark"], actor.entity_id) == c.condition_id for one in (first, other) for c in one.conditions.values())
        return int(near_first) + (longer["ft"] if marked else 0)

    shielded = ctx.typed.get("protects") if row.get("after_protected") else None

    stamp = f"once_per_round:recipient:{ctx.source}"

    def eligible(other: Any) -> bool:
        from .effect_eligibility import resists, ability_id
        if row.get("hear_first"):
            from .speech import can_hear_from
            if not can_hear_from(engine, first, other, ctx.source):
                return False
        if row.get("once_per_round") and other.turn_flags.get(stamp) == engine.state.round_number:
            return False
        if row.get("passed") and other.entity_id not in ctx.damage_cache.get("_passed", ()):
            return False
        if behind is not None and (other is first or not behind(other)):
            return False
        if burst is not None and engine._distance_actor_to_cell(other, burst) > row["burst"]["radius_ft"]:
            return False
        if shielded and other.entity_id == shielded:
            return False
        if row.get("affected") and other is not actor:  # "you or one affected ally": whom the triggering use is aimed at
            pending = (getattr(engine, "_typed_pending_technique", None) or {}).get("context")
            if pending is None or other not in pending.targets:
                return False
        if row.get("exclude_self") and other is actor or row.get("exclude_first") and other is first or other in reached \
                or row.get("exclude_doer") and other.entity_id == getattr(engine, "_event_doer", None):  # "a different ally" than the one who acted
            return False
        if shape is not None and (other.position.x, other.position.y) not in shape or not fits(engine, actor, other, row):
            return False
        if line is not None and (line.isdisjoint(engine._actor_volume(other))
                                 or min(engine._distance_actor_to_actor(end, other) for end in (actor, first)) <= row["between"]):
            return False
        if row.get("beside_departure") and engine._distance_actor_to_cell(other, ctx.damage_cache.get(("teleport_departure", ctx.source), actor.position)) > 5 \
                and not (row["beside_departure"] == "or_arrival" and engine._distance_actor_to_actor(other, actor) <= 5):
            return False
        if row.get("reached_on_the_way") and not any(engine._distance_actor_to_cell(other, cell) > reach
                                                     for route in walked_routes(engine, actor) for cell in route):
            return False
        if row.get("beside_the_way") and not any(engine._distance_actor_to_cell(other, cell) <= reach
                                                 for route in [*walked_routes(engine, actor), [actor.position]] for cell in route):
            return False
        if row.get("legal_recipient"):
            from .recipients import allowed
            if not allowed(engine, actor, other, ctx.action):
                return False
        if row.get("requires_perception") and other is not actor:
            from .senses import perceives

            if not perceives(engine, actor, other) or not engine._line_of_sight_actor_to_actor(actor, other):
                return False
        # No "who" test here: the pool below already went through the one selector (target_selection),
        # which is the single relation filter for hostile/ally/self/any.
        # An enemy just struck down stays active until its fall is told to the end.
        return other.active and not (other.current_hp <= 0 and opposed(actor, other)) and not resists(actor.entity_id, other, ability_id(ctx), "immune") and (not from_user or not reach or away(other) <= reach
                or row.get("or_near_first") and engine._distance_actor_to_actor(first, other) <= reach) and (
            not near_first or (first is not None and (other is not first or not row.get("exclude_first", True)) and (
                engine._distance_actor_to_actor(first, other) <= jump(other) or row.get("or_near_summon") and any(
                    engine._distance_actor_to_actor(center, other) <= jump(other) for center in centers)))) and (
            not sight or other is actor or (stealth.sees(engine, other, actor) and engine._line_of_sight_actor_to_actor(actor, other)))

    if row.get("held"):  # whoever the user holds in a space of its own
        ctx.damage_cache["_reaches_held"] = True
    pool = list(ctx.targets) if row.get("area_only") else list(engine.state.actors.values())
    if preview is not None:
        pool = preview
    if row.get("captive"):
        from .object_interaction import bound

        captive = bound(ctx.damage_cache["_object"])["holder"]
        pool = [other for other in pool if other.entity_id == captive]
    if row.get("one_hand"):
        from .posture import _holds
        pool = [who for who, _ in _holds(engine, actor, one_hand=ctx.action.display_name)]
    from .target_selection import select_targets, spend_extras
    relation = {key: row[key] for key in ("who", "needs_target", "requires_mark", "requires_condition") if key in row}
    pool = select_targets(ctx, relation, pool)

    if row.get("covering_origins"):
        from .event_filters import _in_state
        from .typed_executor import absent

        bodies = [other for other in pool if other.active and not absent(other)]
        covering = {other.entity_id: {first.entity_id} if behind and (other is first or behind(other)) else set() for other in bodies}
        behind = None
        for origin in ctx.targets if row["covering_origins"] == "targets" else [first]:
            if row.get("extra_if") and not _in_state(engine, actor, origin, row["extra_if"]):
                continue
            inside, _ = _aimed_shape(ctx, row, origin, covering=covering, bodies=bodies)
            for other in bodies:
                if inside(other.position):
                    covering[other.entity_id].add(origin.entity_id)
        pool = [other for other in bodies if covering[other.entity_id]]
        if row.get("overlap_disadvantage"):
            ctx = replace(ctx, typed={**ctx.typed, "overlap": [who for who, sources in covering.items() if len(sources) > 1]})

    others = sorted((other for other in pool if eligible(other)),
                    key=lambda other: (away(other), other.entity_id))

    if row.get("initiative_order"):
        order = {key: index for index, key in enumerate(engine.state.initiative_order)}
        others.sort(key=lambda other: order[other.entity_id])
    if row.get("party"):
        from .save_context import pick
        from .typed_executor import PREFIX

        parties = {}
        for other in others:
            for held in other.conditions.values():
                if held.source_actor_id == actor.entity_id and held.condition_id == PREFIX + row["party"]:
                    parties.setdefault(held.source_definition_id, []).append(other)
        if not parties:
            return []
        labels = {key: engine.action_catalog[key].display_name for key in parties}
        selected = pick(engine, actor, "party", row["choice_name"], list(parties), subject=actor, labels=labels, optional=False)
        others, row = parties[selected[0]], {**row, "choose": False, "count": "any"}
    options = [other.entity_id for other in others]
    count = _count(ctx, row, len(options)) - bool(shielded)
    if pair := row.get("pair"):
        from . import zones
        mine = [zone for zone in zones.owned(engine, actor, pair["area"], inside=pair.get("inside"))
                if "within_ft" not in pair or engine._distance_actor_to_cell(actor, zone.center) <= pair["within_ft"]]
        count = min(count, len(mine) - pair.get("leave", 0))
    if count <= 0 or not options:
        return []
    if preview is not None:
        return others[:count]
    preferred = [first.entity_id] if first is not None and first.entity_id in options else [other.entity_id for other in others if opposed(other, actor)][:1]
    default_count = None
    automatic = True
    default = "first"
    prefer, side = row.get("prefer"), row.get("automatic_recipients")
    automatic_ids = None
    if prefer == "nearest":  # with "choose": false it simply goes there
        from .action_geometry import point
        others.sort(key=lambda other: engine.grid.distance_ft(point(engine, first), point(engine, other)))
        options = [other.entity_id for other in others]
        preferred = options[:count]
    elif prefer == "toughest":  # the most Hit Points left
        others.sort(key=lambda other: -other.current_hp)
        options = [other.entity_id for other in others]
        preferred = options[:count]
    elif prefer == "wounded":  # whoever has lost the most Hit Points
        others.sort(key=lambda other: other.current_hp - other.maximum_hp)
        options = [other.entity_id for other in others]
        preferred = options[:1]
    elif prefer in ("ally", "ready"):
        preferred = [a.entity_id for a in others if a.action_available and (prefer == "ready" or a is not actor)][:count]
    elif prefer == "hostile_or_decline":
        automatic_ids = [other.entity_id for other in others if opposed(other, actor)]
        preferred = automatic_ids[:count]
        automatic = bool(preferred)
        default = "first" if preferred else "decline"
        default_count = len(preferred)
    elif prefer in ("all_hostile", "all"):
        preferred = list(dict.fromkeys([*preferred, *[other.entity_id for other in others if prefer == "all" or opposed(other, actor)]]))[:count]
        default_count = len(preferred)
    if side in {"enemies", "allies", "allies_and_self"}:
        automatic_ids = [other.entity_id for other in others
                         if (opposed(other, actor) if side == "enemies"
                             else other.team_id == actor.team_id and
                             (side == "allies_and_self" or other is not actor))]
    nth = ctx.damage_cache["_picks"] = ctx.damage_cache.get("_picks", 0) + 1  # one use may ask twice with nothing happening in between
    chooser = first if row.get("chooser") == "first" else actor
    required = bool(row.get("required"))
    if unless := row.get("required_unless"):
        from .event_filters import _in_state
        required = not _in_state(engine, actor, actor, unless)
    if not required and (prefer == "otherwise" or prefer == "ready" and not preferred):
        default, automatic = "decline", False
    ids = options if row.get("choose") is False else needle.ask(engine, ctx.intent, needle.checkpoint_id(engine, "BEAUTY_TARGETS", ctx.source, nth), chooser,
                     "choice:needle.beauty_targets", options, labels={other.entity_id: other.display_name for other in others},
                     prompt=(str(row["choice_prompt"]).format(action=ctx.action.display_name, actor=actor.display_name,
                              first=first.display_name if first else "the original creature") if row.get("choice_prompt") else
                             f"{ctx.action.display_name}: {chooser.display_name} chooses creatures affected by this action"),
                     name=str(row.get("choice_name") or ctx.action.display_name), preferred=preferred, minimum=int(required), maximum=count, required=required, allow_decline=not required,
                     default_count=default_count, automatic=automatic, default=default, automatic_options=automatic_ids)
    chosen = [engine.state.actors[entity_id] for entity_id in ids if entity_id in options][:count]
    if saved := ctx.damage_cache.get("keep_choice"):
        saved.update(target=chosen[0] if chosen else first, effects=row["effects"] if chosen else [], who=row["who"])
    if len(chosen) < row.get("fewest", 0):
        return []
    if row.get("once_per_round"):
        for other in chosen:
            other.turn_flags[stamp] = engine.state.round_number
    if chosen and row.get("remember_as"):
        engine._event_told[row["remember_as"]] = chosen[0]
    spend_extras(ctx, row, len(chosen))
    if row.get("willing"):
        from .targeting import _offer

        for other in chosen:
            _offer(ctx, row, other)
    elif pair and chosen:
        picked = zones._given_up(ctx, mine, len(chosen))
        if not pair.get("on_arrival"):
            for zone in picked:
                zones.remove(engine, zone, "SPENT")
        for other, zone in zip(chosen, picked):
            typed = {**ctx.typed, "_area_centre": (zone.center.x, zone.center.y)}
            single = replace(ctx, typed=typed, target=other, targets=[other], destination=zone.center, damage_cache=ctx.damage_cache.copy())
            if pair.get("on_arrival"):
                start = other.position
                run_effects(single, pair["on_arrival"])
                if other.position == start:
                    continue
                zones.remove(engine, zone, "SPENT")
                single.damage_cache["teleport_departure", ctx.source] = start
            run_effects(single, row["effects"])
    elif chosen:
        if mark := row.get("pool_marks"):
            from .mark_limits import count as marks
            total = sum(marks(engine, actor, engine.state.actors[key], mark) for key in ctx.damage_cache.get("_line_struck", ()))
            ctx = replace(ctx, damage_cache={**ctx.damage_cache, "_pooled_marks": {mark.lower(): total}})
        ctx.damage_cache["_first_target"] = first.entity_id if first is not None else ""
        ctx.damage_cache["_picked"] = len(chosen)
        if row.get("own_roster"):  # whoever the area of the ability is for
            ctx = replace(ctx, typed={**ctx.typed, "area": None})
        before = {other.entity_id: other.current_hp + other.temporary_hp for other in chosen}
        if parent := row.get("parent_state"):
            from .typed_executor import active
            held = active(engine, ctx.actor, parent)
            existing = {iid for other in chosen for iid in other.conditions}
        if row.get("pass_on"):  # each chosen creature can give its own share to another member, even outside the burst
            from .save_context import pick

            members = select_targets(ctx, relation, (one for one in engine.state.actors.values() if one.active))
            for index, giver in enumerate(chosen):
                labels = {one.entity_id: one.display_name for one in members if one is not giver}
                if labels and (recipient := pick(engine, giver, "pass_on", ctx.action.display_name, list(labels), subject=giver,
                                                  labels=labels, prompt="Give your benefit to another member?", automatic=False)):
                    chosen[index] = engine.state.actors[recipient[0]]
        if "deal" in row:
            shares = _shares(ctx, row, chosen)
        for group in ([[other] for other in chosen] if row.get("each") or row.get("pass_on") or "deal" in row else [chosen]):
            if mark := row.get("current_mark"):
                from .typed_executor import bears_mark
                from .stealth import sees
                quarry = next((a for a in engine.state.actors.values() if bears_mark(a, actor.entity_id, mark)), None)
                if not quarry:
                    break
                if not sees(engine, group[0], quarry):
                    continue
                ctx.damage_cache["_first_target"] = quarry.entity_id
            if "deal" in row:
                ctx = replace(ctx, typed={**ctx.typed, "numbers": {**ctx.numbers, "pool_spent": shares[group[0].entity_id]}})
            effects = row["overlap"] if row.get("overlap") and shape[group[0].position.x, group[0].position.y] > 1 else row.get("effects")
            run_effects(replace(ctx, targets=group, target=group[0] if len(group) == 1 else None,
                                damage_divisor=2 if row.get("half_damage") else ctx.damage_divisor), copy.deepcopy(effects or []))
        if parent:
            for other in chosen:
                for iid in other.conditions.keys() - existing:
                    child = other.conditions[iid]
                    if child.source_definition_id == ctx.source:
                        child.data["ends_with_instance"] = held.instance_id
        harmed = row.get("if_harmed")
        if harmed and sum(other.current_hp + other.temporary_hp < before[other.entity_id] for other in chosen) >= harmed["least"]:
            run_effects(ctx, copy.deepcopy(harmed["effects"]))
    return chosen
