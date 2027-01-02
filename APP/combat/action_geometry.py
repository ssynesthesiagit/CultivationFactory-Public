"""Scoped activation geometry; shared by native menus, attacks and typed areas.

An origin changes effect geometry, never the actor's physical position, footprint,
movement, auras or reaction reach. Candidate identity binds the selected record.
"""
import math
from contextlib import contextmanager
from .gate2_runtime_models import Position
from .many_bodies import swarm
from .space import point as coordinates


@contextmanager
def activate(engine, actor, source, record, *, action=None):
    old = getattr(engine, '_effect_origin', None)
    # Nested blocks of the same activation share its limited-origin budget.
    if record and old and old == (actor.entity_id, source, record):
        yield
        return
    old_action = getattr(engine, '_effect_origin_action', None)
    engine._effect_origin_action = action
    engine._effect_origin = (actor.entity_id, source, record) if record else None
    try:
        yield
    finally:
        engine._effect_origin = old
        engine._effect_origin_action = old_action


def record_for(engine, actor, source=None):
    active = getattr(engine, '_effect_origin', None)
    return active[2] if (active and active[0] == actor.entity_id
                         and (source is None or active[1] == source)) else None


def point(engine, actor):
    row = record_for(engine, actor)
    return Position(**row['position']) if row else actor.position


def cells(engine, actor):
    row = record_for(engine, actor)
    if row and (body := engine.state.actors.get(row["id"])) and swarm(body):
        return engine._actor_cells(body)
    return {(row['position']['x'], row['position']['y'])} if row else engine._actor_cells(actor)


def distance(engine, actor, target):
    row = record_for(engine, actor)
    if row and row.get('carried'):
        return 0 if target.entity_id == row['carried'] else 10 ** 6
    if row and row.get('holder'):
        return engine._distance_actor_to_cell(actor, point(engine, actor)) if row['holder'] == target.entity_id else 10 ** 6
    if row and row.get('stands_for'):  # what strikes the area strikes the creature it stands for, wherever that is
        from .event_filters import _in_state

        return engine.grid.distance_ft(actor.position, actor.position.model_copy(update=row['position'])) if _in_state(engine, actor, target, row['stands_for']) else 10 ** 6
    if row and row.get('inside'):
        from .zones import _inside
        if not _inside(engine, target, engine.state.zones[row['id']]):
            return 10 ** 6
    if row and (row.get('moves_ft') or row.get('anywhere')):  # it goes to its target first: the distance is what is left after that
        return engine.grid.distance_between_cell_sets_ft({_xy(approach(engine, actor, row, target))}, engine._actor_cells(target))
    if not row:
        return engine._distance_actor_to_actor(actor, target)
    if point(engine, actor).z or target.position.z:
        return engine.grid.distance_between_cell_sets_ft(volume(engine, actor), engine._actor_volume(target))
    return engine.grid.distance_between_cell_sets_ft(cells(engine, actor), engine._actor_cells(target))


def _xy(cell):
    return cell.x, cell.y


def _area_origin(zone, moves_ft, anywhere=False, stands_for=None):
    from .gate2_engine import _area_label

    return {'id': zone.zone_id, 'label': _area_label(zone),
            'position': {'x': zone.center.x, 'y': zone.center.y, 'z': zone.center.z}, **({'moves_ft': int(moves_ft)} if moves_ft else {}),
            **({'anywhere': 1} if anywhere or stands_for else {}), **({'stands_for': stands_for} if stands_for else {})}


def approach(engine, actor, row, target):
    """Where an area that moves up to ``moves_ft`` before it strikes ends: the first square next to the target, or else
    the nearest to it, that its own movement and the leash to its owner allow."""
    from .gate2_engine import area_destinations

    zone = engine.state.zones[row['id']]
    body = engine._actor_cells(target)
    if row.get('anywhere'):
        from .zones import area_cells

        cells = area_cells(engine, zone)
    else:
        cells, _ = area_destinations(engine, zone, row['moves_ft'])  # nearest first
    return min((zone.center, *cells), key=lambda cell: max(5, engine.grid.distance_between_cell_sets_ft({_xy(cell)}, body)))


def travel(engine, actor, target, source):
    """The active origin moves to where it strikes from. Whether it had to move."""
    from .gate2_engine import put_area

    row = record_for(engine, actor)
    if not row or not row.get('moves_ft'):
        return False
    zone, cell = engine.state.zones[row['id']], approach(engine, actor, row, target)
    flies = _xy(cell) != _xy(zone.center)
    if flies:
        put_area(engine, zone, cell, source)
    return flies


def here(engine, actor):
    """The areas the effects start from now ("area": "here"): the one whose attack or turn this is."""
    row = record_for(engine, actor)
    return [engine.state.zones[row['id']]] if row and row['id'] in engine.state.zones else []


def moved(engine, zone):
    """An area went elsewhere: what starts from it now starts there."""
    active = getattr(engine, '_effect_origin', None)
    if active and active[2]['id'] == zone.zone_id:
        engine._effect_origin = (*active[:2], _area_origin(zone, active[2].get('moves_ft'), active[2].get('anywhere')))


def volume(engine, actor):
    """Activation origin in three dimensions; an unshifted creature keeps its body."""
    row = record_for(engine, actor)
    return {coordinates(point(engine, actor))} if row else engine._actor_volume(actor)


def choices(engine, actor, action):
    """Every place this action may start from: the user's own body (None) first, unless a row says "only" the others do."""
    rows = ((action.parameters or {}).get('typed') or {}).get('effects') or ()
    own = [] if any(row.get('type') == 'origin_choice' and row.get('only') for row in rows) else [None]
    return [*own, *origins(engine, actor, action)]


def _lent(engine, actor, action):
    """The "origin_choice" row a state on the user ("lends_origin") gives a technique that is not Self only; one with an
    "aspect" gives it to that Aspect's techniques (or a list: Aspects, or the start of the ids of the abilities meant), "of" to those
    abilities (ids, tags, "path_feature", "weapon", "unarmed"), "weapons" to a weapon group. One that is "friendly" serves no technique aimed at an
    enemy, a "touch" one only those of 5 feet or less; a "mark" is one of whoever gave the state. A permission that lasts one turn is used up by
    the technique, a standing one is not; one with "uses_up" ends with its first use, and so does the mark or area it started from; its "then"
    effects follow before that. "saved_cell" keeps a zone center ("trigger": the expended area; "protected": the ally defended)
    for the state's "grant" or the named "prepared" copy only."""
    from .cost_reductions import quote
    typed = (action.parameters or {}).get('typed')
    if not typed or action.target_kind == 'SELF':
        return ()
    own = [row for row in typed.get('effects') or () if row.get('type') == 'origin_choice']
    return [{**row, 'by': held.source_actor_id, **({'lent': key} if row.get('carried') or row.get('uses_up') or row.get('once') or (held.expires_on or '').startswith('END_OF_') else {})}
            for key, held in actor.conditions.items()
            if (row := (held.data or {}).get('lends_origin')) and row.get('area_source') != typed.get('source') and _lent_to(row, action, typed)
            and (not row.get('paying') or any(pool == row['paying'] and price for pool, price in quote(engine, actor, action.source_definition_id, action.costs)[0]))
            and not (row.get('once') and (engine.state.current_actor_id != actor.entity_id or actor.turn_flags.get('typed_once_turn:' + key)))
            and not any(mine.get('only') or all(mine.get(place) == row.get(place) for place in ('area_source', 'area', 'summon', 'mark')) for mine in own)]


def _lent_to(row, action, typed):
    from .event_filters import _names

    if row.get('holder'):
        from .typed_reactions import _source_attack_kinds
        return bool(_source_attack_kinds(typed))
    if row.get('friendly') and action.target_kind == 'HOSTILE_ENTITY' or row.get('touch') and (action.range_ft or 0) > 5:
        return False
    if {*_names(typed), typed.get('option_of')} & set(row.get('of') or ()):
        return True
    if typed.get('weapon'):  # a weapon only from where its own row says: by name ("of"), or as a weapon group ("weapons")
        from .event_filters import suits

        return bool(row.get('weapons')) and suits(typed, {row['weapons']}) \
            and any(effect.get('type') == 'attack' for effect in typed.get('effects') or ())  # a group or one item, and its attacks
    wanted = [row['aspect']] if isinstance(row.get('aspect'), str) else row.get('aspect') or ()
    names = (str(typed.get('aspect') or ''), str(typed.get('source') or ''))
    return not (wanted or row.get('of') or row.get('weapons')) or any(name.startswith(word) for name in names for word in wanted)


def origins(engine, actor, action):
    """Other places this action may start from: each "origin_choice" row offers every creature or place bearing the user's
    mark, or every creature of its "summon" group or kin (combat/summons.py) within the reach of the user's command, or every area of the
    user's own that "area_source" made or that is called "area" (its centre; with "linked_ft" only one with another of them that near), which may first move "moves_ft" toward its target; "anywhere": any point of
    the area, so the one nearest the target; "another": only one that has made no attack this turn. "ground_ft": a point of the ground within that reach; with "natural",
    only of such ground of the map itself ("water"). "stands_for": a state; an attack on that area, measured from the user's own body, lands on the
    creature in that state and on nobody else. A summon with ``pair`` (e.g. {"resource":"resource:core.qi", "amount":1,
    "free_while":"awakened", "area_source":"ward"}) can project a Qi area with another origin once per turn. "object": "Ward" starts there; "holder" aims at its prisoner through it while both are "inside" the area.
    "holding" ("stored_art"): only a creature that holds this ability in that condition may serve as its origin."""
    from .typed_executor import condition_rules

    if "image_deed" in ((action.parameters.get("typed") or {}).get("tags") or ()):
        from .dao_image import origins as image_origins
        return image_origins(engine, actor, action)
    if any(row.get('cut_off') or row.get('no_remote_origin') for row in condition_rules(actor)):
        return []
    out = []
    if "stock" in action.parameters and action.target_kind != "SELF":
        from .living_sources import origins as call_origins
        out.extend(call_origins(engine, actor))
    typed = (action.parameters or {}).get('typed') or {}
    pair = None
    for row in (*(typed.get('effects') or ()), *_lent(engine, actor, action)):
        if row.get('type') != 'origin_choice':
            continue
        maker = engine.state.actors.get(row.get('by'), actor)
        if row.get('saved_cell'):
            if row.get('grant') and (action.parameters.get('free_use') or {}).get('state') != row['grant']:
                continue
            if row.get('prepared') and not any(c.condition_id == 'condition:typed.borrowed_ability.' + row['prepared']
                    and c.data['ability'] == action.source_definition_id and c.source_actor_id == maker.entity_id for c in actor.conditions.values()):
                continue
            if 'carried' in row:
                from .cost_reductions import quote
                if not any(key == row['lent'] and saved for key, saved in quote(engine, actor, action.source_definition_id, action.costs)[1]):
                    continue
                moved = set()
                for event in engine.events[row['since']:]:
                    if event.event_type == 'INTENT_ACCEPTED':
                        break
                    if event.event_type == 'MOVEMENT_COMMITTED' and event.actor_id != actor.entity_id:
                        moved.add(event.actor_id)
                for key in sorted(moved):
                    other = engine.state.actors[key]
                    if engine._distance_actor_to_actor(actor, other) <= row['carried']:
                        out.append({'id': 'carried:' + key, 'label': other.display_name, 'position': actor.position.model_dump(), 'carried': key, 'fixed': 1})
            if step := row.get('spacing_ft'):
                from .gate2_runtime_models import Position
                center = Position(**row['position'])
                for dx in (-1, 0, 1):
                    for dy in (-1, 0, 1):
                        x, y = center.x + dx * step // engine.grid.square_size_ft, center.y + dy * step // engine.grid.square_size_ft
                        if 0 <= x < engine.grid.width and 0 <= y < engine.grid.height:
                            out.append({'id': f"saved:{x},{y}", 'label': f"{row['label']} {x},{y}", 'position': {**row['position'], 'x': x, 'y': y}, 'fixed': 1})
                continue
            out.append({'id': 'saved:' + row['label'], 'label': row['label'], 'position': row['position'], **({'fixed': 1} if 'carried' in row else {})})
            continue
        if row.get('object'):
            from . import object_interaction, zones
            for obj in object_interaction.set_up(engine, maker, row['object']):
                place = {'id': obj.object_id, 'label': obj.component['name'], 'position': obj.position.model_dump()}
                if row.get('holder'):
                    held = engine.state.actors[object_interaction.bound(obj)['holder']]
                    if not any(zones._inside(engine, held, zone) and obj.position in zone.affected_cells for zone in zones.owned(engine, maker, row['inside'])):
                        continue
                    place['holder'] = held.entity_id
                out.append({**place, 'then': row['then']} if row.get('then') else place)
            continue
        if row.get('ground_ft'):
            out.extend(record for record in _ground_points(engine, actor, action, row['ground_ft'], row.get('natural')) if record not in out)
            continue
        if row.get('area_source') or row.get('area'):
            from . import zones
            from .area_safety import suppressed
            from .event_filters import arms_used
            from .gate2_engine import _areas_of, in_leash

            areas = _areas_of(engine, maker, row['area_source']) if row.get('area_source') else zones.owned(engine, maker, row['area'])
            if row.get("paired"):
                areas = [z for z in areas if not suppressed(z) and engine._distance_actor_to_cell(actor, z.center) <= row["within_ft"]]
                if len(areas) < 2:
                    continue
            struck = arms_used(engine, actor, this_turn=True, misses=True) if row.get('another') else ()
            out.extend({**_area_origin(zone, row.get('moves_ft'), row.get('anywhere'), row.get('stands_for')), **({'lent': row['lent']} if row.get('lent') else {}),
                        **({'inside': True} if row.get('inside') else {})} for zone in areas
                       if in_leash(engine, zone, zone.center) and not suppressed(zone) and not (row.get('another') and zone.zone_id in struck)
                       and (not row.get('within_ft') or engine._distance_actor_to_cell(actor, zone.center) <= row['within_ft'])
                       and (not row.get('linked_ft') or any(engine.grid.distance_ft(zone.center, other.center) <= row['linked_ft'] for other in areas if other is not zone)))
            continue
        if row.get('pair'):
            pair, group = row['pair'], row['summon']
        lent = {'lent': row['lent']} if row.get('lent') and row.get('uses_up') else {}
        out.extend({**record, **lent} for record in marked_places(engine, actor, row) if record not in out and (
            not row.get('holding') or any(held.condition_id == 'condition:typed.' + row['holding'] and held.data['ability'] == action.parameters['typed']['source']
                                          for held in engine.state.actors[record['id']].conditions.values())))
    if pair and typed.get('area') and not actor.turn_flags.get('paired_origin'):
        from .activation_settlement import profile
        from .typed_executor import active
        from itertools import combinations

        amount = 0 if active(engine, actor, pair['free_while']) else pair['amount']
        if profile(engine, actor, action)['qi_powered'] and engine._can_pay(actor, (*action.costs, (pair['resource'], amount)), source_id=action.source_definition_id):
            places = [place for place in out if (summon := engine.state.actors.get(place['id'])) and (summon.summon or {}).get('group') == group
                      or (zone := engine.state.zones.get(place['id'])) and zone.source_definition_id == pair['area_source']]
            if not any(row.get('only') for row in typed['effects']):
                places.append({'id': actor.entity_id, 'label': 'you', 'position': actor.position.model_dump()})
            out.extend({**one, 'label': f"{one['label']} and {two['label']}", 'second': two,
                        'resource': pair['resource'], 'amount': amount} for one, two in combinations(places, 2))
    return out


def _ground_points(engine, actor, action, reach_ft, natural=None):
    """The points of the ground within ``ground_ft`` that the user sees and from which the action reaches somebody better than from
    its own body: for each creature that is out of range or behind something, the nearest square with a clear line to it."""
    grid, out = engine.grid, []
    seen = [cell for cell in grid.cells_in_radius(actor.position, reach_ft // grid.square_size_ft) if engine._line_of_sight_actor_to_cell(actor, cell)]
    if natural:
        from .event_filters import natural_ground

        seen = [cell for cell in seen if natural_ground(engine, cell, natural)]
    for other in engine.state.actors.values():
        if not other.active or other is actor or engine._distance_actor_to_actor(actor, other) <= action.range_ft and grid.line_of_sight(
                actor.position, other.position) and not grid.cover_bonus(actor.position, other.position):
            continue
        clear = [cell for cell in seen if 0 < grid.distance_ft(cell, other.position) <= action.range_ft and grid.line_of_sight(cell, other.position)
                 and not grid.cover_bonus(cell, other.position)]
        if clear:
            cell = min(clear, key=lambda one: (grid.distance_ft(one, other.position), one.x, one.y))
            out.append({'id': f'ground:{cell.x},{cell.y}', 'label': 'the ground', 'position': {'x': cell.x, 'y': cell.y, 'z': cell.z}})
    return out


def spend_lent(engine, actor, action, origin, intent):
    """An object origin runs its "then" effects (e.g. break it); a state that lent the origin is used up: what follows from it, then the place and the state are gone."""
    from .condition_requirements import remove_instance
    from .typed_executor import Context, run_effects

    if origin.get('then'):
        cache = {'_object': engine.state.objects[origin['id']]}
        run_effects(Context(engine, actor, action, intent, action.parameters['typed'], [actor], actor, cache), origin['then'])
        return
    row = actor.conditions[origin['lent']].data['lends_origin']
    if row.get('once'):
        actor.turn_flags['typed_once_turn:' + origin['lent']] = True
        return
    if row.get('uses_up'):
        source = actor.conditions[origin['lent']].source_definition_id
        typed = {**action.parameters['typed'], 'source': source, 'effects': row.get('then') or []}
        run_effects(Context(engine, actor, action, intent, typed, [actor], actor, {}), typed['effects'])
        if row.get('mark'):
            use_up(engine, actor, action.source_definition_id, row['mark'])
    if origin['lent'] in actor.conditions:
        remove_instance(engine, actor, origin['lent'], action.source_definition_id)


def marked_places(engine, actor, row):
    """The creatures of one "origin_choice" row, or the creatures and places bearing its mark, within the user's reach ("reach_ft"; without one,
    wherever the user perceives them); "state": only those in this state (combat/event_filters.py), alone: everybody in it; "self": while the user is in it."""
    from .event_filters import _in_state
    from .senses import perceives
    from .typed_executor import bears_mark, condition_rules

    out = []
    if row.get('self') and not _in_state(engine, actor, actor, row['self']):
        return out
    for other in engine.state.actors.values():
        if not other.active or other is actor and not (row.get('mark') and row.get('only')):
            continue  # "only": a mark on the user itself is one of the places, not just where it stands
        if other is not actor and any(rule.get('no_remote_origin') for rule in condition_rules(other)):
            continue
        if row.get('summon'):
            mine = other.summon or {}
            if mine.get('owner') != actor.entity_id or row['summon'] not in (mine['group'], mine.get('command_group'), mine.get('kin'), mine.get('family')):
                continue
            reach_ft = mine['command_range_ft']
        elif bears_mark(other, row.get('by') or actor.entity_id, row['mark']) if row.get('mark') else row.get('state'):  # a lent origin: the lender's mark
            reach_ft = row.get('reach_ft', math.inf)
        else:
            continue
        if row.get('state') and not _in_state(engine, actor, other, row['state']):
            continue
        # Reach is measured from the user's own body, whatever origin is active.
        flat = not (actor.position.z or other.position.z)
        feet = engine.grid.distance_between_cell_sets_ft(
            engine._actor_cells(actor) if flat else engine._actor_volume(actor),
            engine._actor_cells(other) if flat else engine._actor_volume(other))
        if feet > reach_ft or not perceives(engine, actor, other):
            continue
        record = {'id': other.entity_id, 'label': other.display_name,
                  'position': {'x': other.position.x, 'y': other.position.y, 'z': other.position.z}}
        if record not in out:
            out.append(record)
    if row.get('mark'):
        from .zones import typed_zones

        body = engine._actor_cells(actor)
        out.extend(_area_origin(zone, None, len(marks) > 1) for zone in typed_zones(engine)
                   if zone.owner_id == actor.entity_id and (marks := _marks(zone, row['mark']))
                   and engine.grid.distance_between_cell_sets_ft(body, {_xy(cell) for cell in marks}) <= row.get('reach_ft', math.inf))
    return out


def use_up(engine, actor, source, mark, *, place=None):
    """The active origin's mark, or the area that bears it, is spent on what started from there."""
    from .mark_limits import spend
    from .zones import remove

    row = place or record_for(engine, actor)
    if row['id'] in engine.state.zones:
        remove(engine, engine.state.zones[row['id']], 'USED')
    else:
        from .typed_reactions import on_event

        bearer = engine.state.actors[row['id']]
        if spend(engine, actor, bearer, mark, source):
            on_event(engine, {"kind": "spend_mark", "actor": actor, "subject": bearer, "mark": mark, "amount": 1, "source_id": source})


def gap_ft(engine, actor, other, mark=None):
    """How far a creature is from the actor or, with ``mark``, from the nearest thing within 60 feet that bears that mark of theirs."""
    near = engine._distance_actor_to_actor(actor, other)
    for place in marked_places(engine, actor, {"mark": mark, "reach_ft": 60}) if mark else ():
        cells = engine.state.zones[place["id"]].affected_cells if place.get("anywhere") else [other.position.model_copy(update=place["position"])]
        near = min(near, *(engine.grid.distance_ft(cell, other.position) for cell in cells))
    return near
def _marks(zone, mark):
    """Where a place that bears this mark counts as it: its centre, or each of its squares if it "counts_as" one."""
    from .zones import _kinds

    return zone.affected_cells if mark in _kinds(zone.trigger_profile) else [zone.center] * (zone.trigger_profile.get('mark') == mark)


def mark_cells(engine, actor, mark):
    """The squares of the creatures and places that bear the user's mark."""
    from .typed_executor import bears_mark
    from .zones import typed_zones

    return [other.position for other in engine.state.actors.values()
            if other is not actor and other.active and bears_mark(other, actor.entity_id, mark)] + [
        cell for zone in typed_zones(engine) if zone.owner_id == actor.entity_id for cell in _marks(zone, mark)]


def marked_partner(engine, owner_id, mark, holder):
    """Of the other creatures that bear this owner's mark, the one nearest to the holder: the other side of a tie."""
    from .typed_executor import bears_mark

    return min((other for other in engine.state.actors.values() if other.entity_id != holder.entity_id and other.active and bears_mark(other, owner_id, mark)),
               key=lambda other: (engine.grid.distance_ft(holder.position, other.position), other.entity_id), default=None)


def valid(engine, actor, action):
    row = record_for(engine, actor, action.source_definition_id)
    if row is None or row.get('fixed'):  # fixed: what goes off by itself, from where it lies
        return True
    # An origin chosen earlier must still be on offer (the mark may have ended, the creature may have moved).
    with activate(engine, actor, action.source_definition_id, None):
        return row in origins(engine, actor, action)


def valid_for_source(engine, actor, source):
    if record_for(engine, actor, source) is None:
        return True
    action = engine.action_catalog.get(source) or getattr(engine, '_effect_origin_action', None)
    return action is not None and action.source_definition_id == source and valid(engine, actor, action)


@contextmanager
def attack(engine, actor, source):
    """The attack's own effects keep its origin; an attack from another source inside it starts at its own user."""
    with activate(engine, actor, source, record_for(engine, actor, source)):
        yield
