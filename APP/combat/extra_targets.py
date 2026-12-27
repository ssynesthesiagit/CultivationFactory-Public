"""More creatures than the one aimed at, "up to N creatures of your choice".

  extra_targets  {"count": "pb" | "double_pb" | 3, "count_by_cl": [[lo, hi, n]], "sight": true, "range_ft": 60, "range_ft_by_cl": [[lo, hi, ft]], "bearing_mark": "<mark>", "in_my_zone": true, "within_ft_of_first": 10, "within_ft_of_first_by_cl": [[lo, hi, ft]], "effects": [...]}

"Target: Creatures of your choice up to your Proficiency Bonus ... Each target must be able to perceive you and must make a Wisdom saving throw" (Face That
Halts the Army); "Creatures of your choice up to twice your Proficiency Bonus that can perceive you" (Beauty Beyond Form).  The table offers such an ability
against one creature at a time (the one the user aims at); the existing bounded choice transport selects up to ``count`` creatures
within ``range_ft`` (the ability's own range by default; "reach": the user's melee reach, "thrown": how far its thrown weapon goes) that can perceive the user (``sight``, default on). Allies and the user are eligible
unless ``who`` is "hostile"; ``area_only`` limits the choice to the compiled area; ``prefer``: "all_hostile" makes every eligible hostile
creature (up to ``count``) the default pick instead of the aimed one alone. Each chosen creature receives the nested effects.
The aimed creature is the default, not an instruction to affect additional creatures. A
target that cannot perceive the user is left out (the aimed one too: nothing happens to it).  Nothing else about the effects changes, so each target
makes its own saving throw.  ``within_ft_of_first`` additionally requires each chosen creature to stand within that many feet of the aimed creature
(and never to be it), for a clause that picks the extra creature next to the first one rather than next to the user; the aimed creature keeps its
own effects either way.  ``mark_reach`` ({"mark", "ft"}): so much farther when either of the two bears that mark of the user.  ``within_ft_of_first_by_cl`` replaces that distance in a Cultivation Level band ("15 feet at CL 11"), read the same way as
``range_ft_by_cl``.  ``choose``: false takes every one of them unasked ("creatures within 10 feet of it": a burst).  ``behind_first``
({"shape": "cone", "size_ft": 15}) takes the creatures in that area running on behind the aimed one, away from the user; ``half_damage``: they
take half.  ``chain``: one after the other, each measured from the one before ("leap to up to PB targets, each within 30 feet
of the previous"); ``stops_unless``: no further than the first that is not in this state now.  Inert without the key.  Read by combat/effect_kinds.py (the EFFECTS registry).
The pool first goes through the one selector (combat/target_selection.py) for ``who``/``requires_mark``/
``requires_condition``; ``affected`` (the user, or one the use that raised the event is aimed at); ``bearing_mark``, ``in_my_zone`` (true: in an area of the user; "beside": in or within 5 feet of one;
"ended <area name>": where that area lay when it ended), ``held`` (it is in the user's own space away from the fight),
``beside_departure`` (next to where the user stood before this teleport; "or_arrival": or to where it stands now),
``reached_on_the_way`` (it came within ``range_ft`` as the user walked this turn; "reach" there is the user's melee reach), ``beside_the_way``
(it was within ``range_ft`` of any square of that walk) and ``near_summon`` ({"summon": group, "within_ft": N}: beside one of the user's own creatures of that group; ``near_my_zone`` is the same for an area)
``from`` (["self", "first", "<area ability>"]: with ``area``, the user picks where the shape starts, itself, the struck creature or one
of its areas ("mark:<name>": whatever bears that mark of the user, "summon:<group>": its creatures, "allies"), and which creature it points at; ``to``: the
same words, for a line that runs from one of these places to one of those, no farther apart than the area is long;
``may_include_first``: it may catch the struck creature too), ``if_harmed``
({"least": 2, "effects": [...]}: when that many of them lost Hit Points to it),
``burst`` ({"name", "within_ft", "radius_ft"}: whoever is this near to a point the user picks)
``pair`` ({"area": "beacon", "within_ft": 60}) spends one area per creature, as its center ("leave": 1 keeps one standing);
``one_hand: true`` takes one gripping hand's occupants; with ``fewest`` nothing happens below that number; ``after_protected``: the ally this Reaction shields is the first of the ``count``;
and ``requires_state`` (a state of event_filters, or any of several; one that is a list needs all of its states) are checked per creature in ``eligible`` below.
"""
import copy
from dataclasses import replace
from typing import Any



def _count(ctx: Any, row: dict[str, Any], options: int) -> int:
    """The printed count, by CL band first (``count_by_cl``): "any" takes every eligible creature; a paid or
    pb/double_pb/int count goes through the one selector (target_selection.target_count). At least one is chosen."""
    from .target_selection import target_count
    from .typed_amounts import by_cl

    if "count" not in row and "count_by_cl" not in row:
        return 1
    value = by_cl(row.get("count_by_cl"), ctx.numbers, row.get("count"))
    if value is None:
        return 1
    if value == "any":
        return options
    return max(1, target_count(ctx, {"count": value}))


def extra_targets(ctx: Any, row: dict[str, Any]) -> None:
    from .event_filters import _in_state

    if not row.get("chain"):
        _pick(ctx, row)
        return
    reached = [ctx.target]
    for _ in range(_count(ctx, row, len(ctx.engine.state.actors))):
        chosen = _pick(replace(ctx, target=reached[-1], targets=[reached[-1]]), {**row, "count": 1}, reached)
        if not chosen:
            return
        reached += chosen
        if row.get("stops_unless") and not _in_state(ctx.engine, ctx.actor, chosen[0], row["stops_unless"]):
            return


def _burst_center(ctx: Any, burst: dict[str, Any]) -> Any:
    """The point the user puts a burst on ("one point within 120 feet"), when no action was aimed for it."""
    from .gate2_engine import MOVE_QUESTION, _legal_center
    from .needle import cell_id
    from .save_context import pick

    engine, me = ctx.engine, ctx.actor
    foes = [other.position for other in engine.state.actors.values() if other.active and other.team_id != me.team_id]
    cells = {cell_id(cell): cell for cell in engine.grid.cells_in_radius(me.position, burst["within_ft"] // engine.grid.square_size_ft)
             if _legal_center(engine, cell)}
    order = sorted(cells, key=lambda key: (min((engine.grid.distance_ft(cells[key], foe) for foe in foes), default=0), key))
    chosen = pick(engine, me, MOVE_QUESTION + "burst", burst["name"], order, subject=me, preferred=order[:1], optional=False,
                  labels={key: f"Put it at {cell.x},{cell.y}" for key, cell in cells.items()},
                  trigger=f"{burst['name']}: a point within {burst['within_ft']} feet", prompt_context={"action_name": burst["name"]})
    return cells[chosen[0]]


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


def _aimed_shape(ctx: Any, row: dict[str, Any], first: Any) -> tuple[Any, bool]:
    """Where a shape with several starting places ("from") starts and points, as the user picks it: (the test whether a square is in
    it, whether the struck creature counts). ``to: ["targets"]`` counts paths for ``overlap``; ``midpoint: true`` sets the pull center.
    ``endpoints_ft`` limits both places (e.g. 120). It starts out on the pick that catches the most enemies and the fewest friends."""
    from .needle import CHOICE, ask, checkpoint_id
    from .typed_executor import in_area

    engine, me = ctx.engine, ctx.actor
    starts = _places(ctx, row["from"], first)
    bodies = [other for other in engine.state.actors.values() if other.active]
    aims = _places(ctx, row["to"], first) if row.get("to") else [(foe.display_name, foe.position) for foe in bodies if foe.team_id != me.team_id]
    ways = {}
    for place, (label, at) in enumerate(starts):
        for goal, (toward, aim) in enumerate(aims):
            area = row["area"]
            if row.get("endpoints_ft") and max(engine._distance_actor_to_cell(me, cell) for cell in (at, aim)) > row["endpoints_ft"]:
                continue
            if row.get("to"):
                area = {**area, "size_ft": engine.grid.distance_ft(at, aim)}
            if aim == at or area["size_ft"] > row["area"].get("size_ft", area["size_ft"]):
                continue
            inside = lambda cell, at=at, aim=aim, area=area: in_area(engine, at, aim, cell, area)
            caught = [other for other in bodies if other is not me and inside(other.position)]
            for struck in (False, True) if row.get("may_include_first") and first in caught and label != first.display_name else (False,):
                count = sum((1 if other.team_id != me.team_id else 0) for other in caught if struck or other is not first)
                text = f"From {label} {'to' if row.get('to') else 'toward'} {toward}" + (f", {first.display_name} too" if struck else "") + f" ({count} caught)"
                ways[f"{place}:{goal}:{int(struck)}"] = (count, text, inside, struck, at, aim)
    if row.get("to") == ["targets"]:
        return lambda cell: sum(way[2](cell) for way in ways.values()), True
    if not ways:
        return (lambda cell: False), False
    best = max(ways, key=lambda key: ways[key][0])
    picked = ask(engine, ctx.intent, checkpoint_id(engine, "shape", ctx.source, me.entity_id), me, CHOICE + "shape", list(ways),
                 labels={key: way[1] for key, way in ways.items()}, preferred=[best], minimum=1, maximum=1, name=row.get("choice_name") or ctx.action.display_name,
                 prompt=f"{row.get('choice_name') or ctx.action.display_name}: choose where it starts and where it points")
    _, _, inside, struck, at, aim = ways[picked[0]]
    if row.get("midpoint"):
        ctx.typed["_area_centre"] = ((at.x + aim.x) // 2, (at.y + aim.y) // 2)
    return inside, struck


def feet_from_user(engine: Any, actor: Any, action: Any, row: dict[str, Any]) -> int | None:
    """How far from its user such a row looks: 0 where an area already found sets the bounds, None without a weapon to throw."""
    from .attack_reach import melee_reach
    from .weapon_delivery import own_strike

    feet = row.get("range_ft", action.range_ft)
    if feet == "thrown":
        throw = own_strike(engine, actor, "thrown")
        return throw and throw.range_ft
    return melee_reach(engine, actor) if feet == "reach" else int(feet or 0)


ASKS = frozenset({"bearing_mark", "in_my_zone", "near_summon", "near_my_zone", "held", "requires_state"})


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


def _pick(ctx: Any, row: dict[str, Any], reached: Any = ()) -> list[Any]:
    """``each: true`` resolves the effects separately for each chosen target, e.g. one area per bearer."""
    from . import stealth
    from .event_filters import walked_routes
    from .typed_amounts import by_cl
    from .typed_executor import mark_condition_id, run_effects

    engine, actor = ctx.engine, ctx.actor
    # The already-aimed creature: the first real actor among the context's targets.  Some callers hand
    # ``ctx.target`` a fixture or non-actor entry, which would silently make every "within N feet of the
    # first target" test fail; falling through to the target list keeps those lanes working.
    first = next((subject for subject in (ctx.target, *(ctx.targets or ()))
                  if getattr(subject, "entity_id", None) in engine.state.actors), None)
    reach = feet_from_user(engine, actor, ctx.action, row)
    if reach is None:
        return
    reach = int(by_cl(row.get("range_ft_by_cl"), ctx.numbers, reach))
    if row.get("action_reach"):
        from .attack_reach import maximum
        reach = int(maximum(engine, actor, ctx.action) or 0)
    sight = row.get("sight", True)
    # "Choose one additional creature within 10 feet of the target" (Nine-Needle Cascade): the extra
    # creature is picked relative to the already-aimed one, not to the user, so it gets its own,
    # independent distance test.  General: any "another creature near your first target" clause uses it.
    near_first = by_cl(row.get("within_ft_of_first_by_cl"), ctx.numbers, row.get("within_ft_of_first"))
    # A clause that measures the extra creature from the already-aimed one ("within 10 feet of the
    # target") is not bounded by how far the extra creature stands from the user, so such a row turns
    # the user-distance test off with ``range_from_user: false``.  Absent, behaviour is unchanged.
    from_user = row.get("range_from_user", True)
    # "In a 60-foot cone toward the attacker": the shape starts at the user and points at the already-aimed creature.
    shape = None
    if row.get("from"):
        ctx = replace(ctx, typed=dict(ctx.typed))
        inside, struck = _aimed_shape(ctx, row, first)
        shape = {(other.position.x, other.position.y): hits for other in engine.state.actors.values()
                 if other.active and (hits := inside(other.position)) and (struck or other is not first)}
    elif row.get("area"):
        from .typed_executor import area_cells
        shape = {(cell.x, cell.y) for cell in area_cells(engine, actor.position, first.position, row["area"])}

    burst = _burst_center(ctx, row["burst"]) if row.get("burst") else None
    behind = None
    if row.get("behind_first") and first is not None:
        from .typed_executor import in_area

        at, by = first.position, actor.position
        beyond = at.model_copy(update={"x": 2 * at.x - by.x, "y": 2 * at.y - by.y, "z": 2 * at.z - by.z})
        behind = lambda other: in_area(engine, at, beyond, other.position, row["behind_first"])

    def away(other: Any) -> int:  # from where the technique starts now, which need not be the user
        return engine.grid.distance_between_cell_sets_ft(engine._effect_volume(actor), engine._actor_volume(other))

    def jump(other: Any) -> int:  # "Your arcs jump +10 feet farther when chaining to or from" a marked creature
        longer = row.get("mark_reach")
        marked = longer and any(mark_condition_id(longer["mark"], actor.entity_id) == c.condition_id for one in (first, other) for c in one.conditions.values())
        return int(near_first) + (longer["ft"] if marked else 0)

    shielded = ctx.typed.get("protects") if row.get("after_protected") else None

    def eligible(other: Any) -> bool:
        from .effect_eligibility import resists, ability_id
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
        return other.active and not resists(actor.entity_id, other, ability_id(ctx), "immune") and (not from_user or not reach or away(other) <= reach) and (
            not near_first or (first is not None and other is not first and engine._distance_actor_to_actor(first, other) <= jump(other))) and (
            not sight or other is actor or (stealth.sees(engine, other, actor) and engine._line_of_sight_actor_to_actor(actor, other)))

    if row.get("held"):  # whoever the user holds in a space of its own
        ctx.damage_cache["_reaches_held"] = True
    pool = list(ctx.targets) if row.get("area_only") else list(engine.state.actors.values())
    if row.get("one_hand"):
        from .posture import _holds
        pool = [who for who, _ in _holds(engine, actor, one_hand=ctx.action.display_name)]
    from .target_selection import select_targets, spend_extras
    relation = {key: row[key] for key in ("who", "requires_mark", "requires_condition") if key in row}
    pool = select_targets(ctx, relation, pool)
    others = sorted((other for other in pool if eligible(other)),
                    key=lambda other: (away(other), other.entity_id))
    from . import needle

    options = [other.entity_id for other in others]
    count = _count(ctx, row, len(options)) - bool(shielded)
    if pair := row.get("pair"):
        from . import zones
        mine = [zone for zone in zones.owned(engine, actor, pair["area"], inside=pair.get("inside"))
                if "within_ft" not in pair or engine._distance_actor_to_cell(actor, zone.center) <= pair["within_ft"]]
        count = min(count, len(mine) - pair.get("leave", 0))
        if count <= 0:
            return []
    preferred = [first.entity_id] if first is not None and first.entity_id in options else [other.entity_id for other in others if other.team_id != actor.team_id][:1]
    default_count = None
    automatic = True
    default = "first"
    prefer, side = row.get("prefer"), row.get("automatic_recipients")
    automatic_ids = None
    if prefer == "hostile_or_decline":
        automatic_ids = [other.entity_id for other in others if other.team_id != actor.team_id]
        preferred = automatic_ids[:count]
        automatic = bool(preferred)
        default = "first" if preferred else "decline"
        default_count = len(preferred)
    elif prefer in ("all_hostile", "all"):
        preferred = list(dict.fromkeys([*preferred, *[other.entity_id for other in others if prefer == "all" or other.team_id != actor.team_id]]))[:count]
        default_count = len(preferred)
    if side in {"enemies", "allies", "allies_and_self"}:
        automatic_ids = [other.entity_id for other in others
                         if (other.team_id != actor.team_id if side == "enemies"
                             else other.team_id == actor.team_id and
                             (side == "allies_and_self" or other is not actor))]
    nth = ctx.damage_cache["_picks"] = ctx.damage_cache.get("_picks", 0) + 1  # one use may ask twice with nothing happening in between
    ids = options if row.get("choose") is False else needle.ask(engine, ctx.intent, needle.checkpoint_id(engine, "BEAUTY_TARGETS", ctx.source, nth), actor,
                     "choice:needle.beauty_targets", options, labels={other.entity_id: other.display_name for other in others},
                     prompt=(str(row["choice_prompt"]).format(action=ctx.action.display_name, actor=actor.display_name,
                              first=first.display_name if first else "the original creature") if row.get("choice_prompt") else
                             f"{ctx.action.display_name}: {actor.display_name} chooses creatures affected by this action"),
                     name=str(row.get("choice_name") or ctx.action.display_name), preferred=preferred, minimum=0, maximum=count, allow_decline=True,
                     default_count=default_count, automatic=automatic, default=default, automatic_options=automatic_ids)
    chosen = [engine.state.actors[entity_id] for entity_id in ids if entity_id in options][:count]
    if len(chosen) < row.get("fewest", 0):
        return []
    spend_extras(ctx, row, len(chosen))
    if pair and chosen:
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
        ctx.damage_cache["_first_target"] = first.entity_id if first is not None else ""
        before = {other.entity_id: other.current_hp + other.temporary_hp for other in chosen}
        for group in ([[other] for other in chosen] if row.get("each") else [chosen]):
            effects = row["overlap"] if row.get("overlap") and shape[group[0].position.x, group[0].position.y] > 1 else row.get("effects")
            run_effects(replace(ctx, targets=group, target=group[0] if len(group) == 1 else None,
                                damage_divisor=2 if row.get("half_damage") else ctx.damage_divisor), copy.deepcopy(effects or []))
        harmed = row.get("if_harmed")
        if harmed and sum(other.current_hp + other.temporary_hp < before[other.entity_id] for other in chosen) >= harmed["least"]:
            run_effects(ctx, copy.deepcopy(harmed["effects"]))
    return chosen
