"""Pure voluntary movement geometry, shared by native movement and rider pathfinders.

Passage alone never grants an occupied destination, passage through walls,
or knowledge of unseen creatures. Stopped transit returns to the last free cell.

A passage grant is one cost plus the occupied voxels it covers
--------------------------------------------------------------
Each grant is a cost ('free'/'difficult') and the voxels it covers, or None to
cover the whole footprint. Several grants union their volumes, an unrestricted
grant covers the whole footprint outright, and a voxel several grants cover
keeps the cheapest cost.
"""
from .motion import passage
from .relations import ALLY, relation
from .source_compilation import has_trait
from .movement_passage import free_through, passable
from .movement_routes import route_permission
from .typed_executor import condition_rules
from .read_queries import shared_query


def _cost(value):
    if value not in ('free', 'difficult'):
        raise ValueError('A passage grant must be free or difficult')
    return value


def grants(engine, mover, occupant, *, preview=False):
    """Every passage grant for one occupant, as (cost, scope) pairs.

    A None scope means the whole occupied footprint. Order carries no meaning:
    grants union rather than compete. ``preview`` no longer adds grants.
    """
    if solid(mover) and relation(engine, mover, occupant) != ALLY and has_trait(engine, occupant, 'bars_incorporeal'):
        return []
    out = []
    if passable(engine, mover, occupant):
        out.append(('free' if free_through(engine, mover, occupant) else 'difficult', None))
    for reply in (named_through(engine, mover, occupant), through(engine, mover, occupant),
                  passage(engine, mover, occupant), route_permission(engine, mover, occupant)):
        if reply is not None:
            out.append((_cost(reply), None))
    return out


def _ground(cell):
    """The map projection of an occupied voxel, for ground pathfinding."""
    return (cell[0], cell[1])


def _volume(cell):
    """The occupied voxel itself, for height-aware consumers."""
    return cell


def _covered(engine, mover, occupant, cells, *, keys=_ground, unimpeded=False, preview=False):
    """Return {cell: cost} for each of ``cells`` some current grant covers.

    Each grant is applied to its own scope, so one provider's subset never
    removes another provider's right. ``cells`` is the occupancy the caller is
    actually resolving -- the ground projection or the exact volume -- so a
    grant is never read against a different creature space than the one the
    caller priced. A creator that ignores difficult terrain pays no surcharge,
    matching the shared ignores_difficult query.
    """
    out = {}
    for cost, scope in grants(engine, mover, occupant, preview=preview):
        covered = cells if scope is None else cells & {keys(cell) for cell in scope}
        for cell in covered:
            if cost == 'free' or cell not in out:
                out[cell] = cost
    if unimpeded:
        out = {cell: 'free' for cell in out}
    return out


def _held_line(engine, mover, other):
    """Rule ``no_passing``: whoever put it on the mover, and that creature's allies beside it, let the mover through nowhere."""
    from .typed_executor import condition_rule_instances
    for held, rule in condition_rule_instances(mover, engine=engine):
        holder = engine.state.actors.get(held.source_actor_id) if rule.get('no_passing') else None
        if holder is not None and (other.entity_id == holder.entity_id
                                   or other.team_id == holder.team_id and engine._distance_actor_to_actor(holder, other) <= 5):
            return True
    return False


def geometry(engine, mover, *, observed=False):
    """Return blocked, forbidden endpoints, extra difficult cells and permissions.

    An explicit free grant wins over a difficult grant, but cannot remove map
    terrain costs. Unseen contacts stay blocked until actually observed.
    """
    occupied = engine._occupied_cells_except(mover.entity_id, observed=observed)
    from . import phasing
    from .target_knowledge import actors_for, knowledge
    from .motion import ignores_difficult
    actors = actors_for(engine, mover) if observed else engine.state.actors.values()
    unimpeded = ignores_difficult(engine, mover)
    allowed, blocked, difficult, record = set(), set(), set(), {}
    for other in actors:
        if not other.active or other.entity_id == mover.entity_id or engine._shared_occupancy_pair(mover.entity_id, other.entity_id):
            continue
        known = knowledge(engine, mover, engine.state.actors[other.entity_id])
        if known is None or known.mode != 'DIRECT':
            # Candidate geometry must not reveal them; actual execution must
            # retain their collision so native contact can stop and locate them.
            continue
        cells = set(engine._actor_cells(other))
        costs = _covered(engine, mover, other, cells, unimpeded=unimpeded, preview=observed)
        if not costs or _held_line(engine, mover, other):
            blocked |= cells
            continue
        allowed |= set(costs)
        difficult |= {cell for cell, cost in costs.items() if cost == 'difficult'}
        record[other.entity_id] = 'free' if 'free' in costs.values() else 'difficult'
    end_blocked = set()
    for who in record:
        end_blocked |= set(engine._actor_cells(engine.state.actors[who])) & allowed
    matter = phasing.solids(engine, mover)
    end_blocked |= matter
    if not unimpeded and not isinstance(phasing._rule(mover), dict):
        difficult |= matter
    return (occupied - allowed) | blocked, end_blocked, difficult, record


def volume_geometry(engine, mover, *, observed=False):
    """Height-aware transit occupancy and difficult volumes for flight consumers.

    Only current observed passage grants remove an occupant. Contact blockers and
    other creatures remain; callers use raw occupancy to reject occupied stops.
    """
    from .motion import ignores_difficult
    unimpeded = ignores_difficult(engine, mover)
    record = geometry(engine, mover, observed=observed)[3]
    occupied = engine._occupied_volumes_except(mover.entity_id, observed=observed)
    permitted_volumes, difficult = set(), set()
    for who in record:
        costs = _covered(engine, mover, engine.state.actors[who],
                         set(engine._actor_volume(engine.state.actors[who])),
                         keys=_volume, unimpeded=unimpeded, preview=observed)
        permitted_volumes |= set(costs)
        difficult |= {cell for cell, cost in costs.items() if cost == 'difficult'}
    occupied -= permitted_volumes
    return occupied, difficult


def endpoint_volumes(engine, mover, *, observed=False):
    """Native 3D endpoint collisions.

    Flight, roof walking, climbing and jumping use this query. Transit grants
    never remove endpoint collisions. Terrain and hidden/remembered contacts
    retain their ordinary authority.
    """
    return engine._occupied_volumes_except(mover.entity_id, observed=observed)


def finish(engine, mover, traversed):
    """A reaction stopping transit cannot leave overlapping creatures on the map.

    Return along the already traversed path to its last unoccupied placement,
    retaining movement already spent. The correction is part of the recorded move.
    Callers capture willing distance before recovery extends the path: returning
    to a free space cannot qualify willing-movement triggers or Afterimage.
    """
    # Inactive creatures have no occupied volume. In particular, dying during
    # transit can end a rider/mount sharing grant: the surviving mount then
    # occupies every traversed cell, but the dead rider needs no free endpoint.
    if not mover.active:
        return
    from . import phasing
    from .terrain_materials import placement_legal
    if placement_legal(engine, mover, mover.position):
        return
    passage = returning(mover)
    if not passage and phasing.ejected(engine, mover):
        traversed.append(mover.position)
        return
    # Where the move began is always free to go back to: a wall that closed behind the mover opens for it again.
    i = next((i for i in range(len(traversed) - 2, 0, -1) if placement_legal(engine, mover, traversed[i])), 0)
    mover.position = traversed[i]
    traversed.extend(reversed(traversed[i:-1]))
    if passage:
        from .typed_reactions import generic_reaction_context
        from .typed_executor import run_effects
        engine._remove_condition(mover, passage.condition_id, passage.source_definition_id)
        run_effects(generic_reaction_context(engine, mover, mover, {"feature_id": passage.source_definition_id,
                    "numbers": passage.data["numbers"]}), passage.data["rule"]["interrupted"])
    engine._append_event('PASSIVE_TRIGGERED', 'system:combat.move', actor_id=mover.entity_id,
        payload={'log': f'{mover.display_name} cannot stop in the occupied or blocked space and returns to the last free space.'})


def entered(engine, mover, previous, intent):
    """Transactional passage notices for the step just taken.

    The first-entry notices run once, when a mover's volume begins overlapping
    a creature it may pass through.
    """
    from . import phasing, typed_reactions
    from .motion import crossed_hostile
    from .movement_routes import consume_crossing
    before, after = set(engine._actor_volume(mover, previous)), set(engine._actor_volume(mover))
    for other in sorted(engine.state.actors.values(), key=lambda a: a.entity_id):
        if not other.active or other.entity_id == mover.entity_id:
            continue
        cells = set(engine._actor_volume(other))
        if cells & before and not cells & after and (held := returning(mover)) and mover.turn_flags.get("crossed:" + other.entity_id) == held.instance_id:
            typed_reactions.on_event(engine, {"kind": "left_space", "actor": mover, "subject": other,
                                            "source_id": "system:combat.move"})
        if cells & after and not cells & before and grants(engine, mover, other):
            named_entered(engine, mover, other, intent)
            remember_crossing(engine, mover, other, intent)
            if held := returning(mover):
                mover.turn_flags["crossed:" + other.entity_id] = held.instance_id
            crossed_hostile(engine, mover, other, intent)
            consume_crossing(engine, mover, other, intent)
            typed_reactions.on_event(engine, {"kind": "passed_through", "actor": mover, "subject": other, "source_id": "system:combat.move",
                                            "heading": (mover.position.x - previous.x, mover.position.y - previous.y), "from": previous.model_dump(mode="json")})
    phasing.stepped(engine, mover, previous)


MARK = 'condition:typed.creature_passage'
NAMED = 'condition:typed.named_creature_passage'


def returning(mover):
    return next((c for c in mover.conditions.values() if c.data.get("rule", {}).get("return_strike")), None)


def begin_passage(ctx, subject, name):
    from dataclasses import replace
    from .path_numbers import _rows
    from .typed_executor import active, block_release_grapple, run_effects

    child = replace(ctx, actor=subject, targets=[subject], target=subject)
    block_release_grapple(child, {})
    held = active(ctx.engine, subject, name)
    for trait in _rows(ctx.engine, subject, "passage"):
        held.data["rule"].update(trait.get("rule", {}))
        if trait.get("bloodied") and (subject.current_hp * 2 > subject.maximum_hp or subject.turn_flags.get("passage_bonus")):
            continue
        if trait.get("bloodied"):
            subject.turn_flags["passage_bonus"] = True
        run_effects(child, trait.get("effects", []))


def come_back(engine, actor, source):
    """Release the passage before touching an object or taking a hold."""
    if held := returning(actor):
        engine._remove_condition(actor, held.condition_id, source)
        return held


def return_strike(ctx, target, ranged, spec):
    """The melee attack that brings its maker back: easier against who was crossed on this turn, or who a passage trait
    of the maker names by its state ("open_to": "marked loosened")."""
    from .armour import shield_bonus_earning
    from .attack_provenance import grant
    from .event_filters import _in_state
    from .path_numbers import _rows
    from .typed_executor import run_effects

    held = come_back(ctx.engine, ctx.actor, ctx.source)
    if held and not ranged:
        open_to = False
        for trait in _rows(ctx.engine, ctx.actor, "passage"):
            if after := trait.get("after_strike"):
                spec.setdefault("after_attack", []).append(lambda hit, rows=after: run_effects(ctx, rows))
            open_to = open_to or bool(trait.get("open_to")) and _in_state(ctx.engine, ctx.actor, target, trait["open_to"])
        if open_to or ctx.actor.turn_flags.get("crossed:" + target.entity_id) == held.instance_id:
            grant(spec, target, held.source_definition_id, -shield_bonus_earning(ctx.engine, target))
            return True
    return False


def named_permission(engine, mover, occupant):
    c = next((c for c in mover.conditions.values() if c.condition_id == NAMED
              and c.data.get('target_id') == occupant.entity_id), None)
    if c is not None and (not c.data.get('entered') or
            set(engine._actor_volume(mover)) & set(engine._actor_volume(occupant))):
        return c
    return None


def named_through(engine, mover, occupant):
    return 'difficult' if named_permission(engine, mover, occupant) is not None else None


def named_entered(engine, mover, occupant, intent):
    c = named_permission(engine, mover, occupant)
    if c is None or c.data.get('entered'):
        return
    c.data['entered'] = 1
    engine._append_event('CONDITION_APPLIED', c.source_definition_id, actor_id=mover.entity_id,
        target_ids=(mover.entity_id,), payload={'condition_id': NAMED, 'instance_id': c.instance_id,
            'source_actor_id': c.source_actor_id, 'expires_on': c.expires_on, 'data': dict(c.data)})


def start(ctx, row):
    """Stamp the mover with this turn's passage grant.

    A row may name ``requires_mark``: the grant (and the Opportunity Attack
    denial remember_crossing records from it) then covers only occupants the
    mover has marked with that mark -- Thread Through the Crowd's "creatures
    connected to your Thread Lines", where the connection is the Thread Line
    mark. Rows without the key keep the whole-footprint grant they have today.
    """
    from .typed_executor import default_subjects, effect_expiry
    requires = str(row.get('requires_mark') or '')
    label = ('Pass through creatures bearing your ' + requires + ' and stop in a free square. Passing through a creature costs twice the movement unless you ignore difficult terrain.'
             if requires else
             'Pass through creatures and stop in a free square. Passing through a creature costs twice the movement unless you ignore difficult terrain.')
    data = {'label': label, 'mode': 'difficult', 'no_oa': row.get('no_oa', 'crossed')}
    if requires:
        data['requires_mark'] = requires
    if row.get('solid'):
        data.update(solid=True, label='Move through creatures and solid objects as difficult terrain. A Force Barrier still stops you.')
    for mover in default_subjects(ctx, row):
        ctx.engine._apply_condition(mover, MARK, ctx.source, ctx.actor.entity_id,
            expires_on=effect_expiry(ctx, row, mover, condition=True), data=data)


def solid(mover):
    """Whether it passes through solid matter too (``solid``: Incorporeal)."""
    return any(c.condition_id == MARK and c.data.get('solid') for c in mover.conditions.values())


def own_grid(engine, mover):
    """The battle grid for this creature's own movement. With a ``solid`` passage walls and rock are only slow ground
    (gate2_engine._hostile_difficult_cells); a wall that ``stops_incorporeal`` (a Force Barrier) still stands."""
    if not solid(mover):
        return engine.grid
    from copy import copy
    from .zones import typed_zones
    stands = {(cell.x, cell.y) for zone in typed_zones(engine)
              if (zone.trigger_profile.get('wall') or {}).get('stops_incorporeal') for cell in zone.affected_cells}
    grid = copy(engine.grid)
    grid.blocked = frozenset(grid.blocked & stands)
    for name in ('terrain_spans', 'terrain_heights'):
        rows = getattr(grid, name)
        setattr(grid, name, {**rows, 'BLOCKED': {cell: row for cell, row in (rows.get('BLOCKED') or {}).items() if cell in stands}})
    return grid


def in_solid(engine, who):
    return not engine.grid.volume_legal(who.position, footprint=engine._footprint(who))


def emerge(engine, event, ended):
    """Whoever loses its ``solid`` passage inside solid matter, or was a swarm among others, comes out in the nearest open space."""
    from .terrain_materials import placement_legal
    swarm = ((ended or {}).get('data', {}).get('rule') or {}).get('swarm')
    if not swarm and (event.payload or {}).get('condition_id') != MARK:
        return
    for actor_id in event.target_ids:
        who = engine.state.actors[actor_id]
        if not who.active or (placement_legal(engine, who, who.position) if swarm else solid(who) or not in_solid(engine, who)):
            continue
        taken, footprint = engine._occupied_volumes_except(actor_id), engine._footprint(who)
        cells = [who.position.model_copy(update={'x': x, 'y': y}) for x in range(engine.grid.width) for y in range(engine.grid.height)]
        out = min((cell for cell in cells if engine.grid.volume_legal(cell, footprint=footprint, occupied_cells=taken)),
                  key=lambda cell: (engine.grid.distance_ft(who.position, cell), cell.y, cell.x))
        path = [who.position, out]
        who.position = out
        engine._append_event('MOVEMENT_COMMITTED', event.source_definition_id, actor_id=actor_id, payload={
            'destination': out.model_dump(mode='json'), 'path': [cell.model_dump(mode='json') for cell in path], 'cost_ft': 0, 'forced': True})


def _scope_met(mover, occupant, data):
    """Whether this grant's occupant scope covers ``occupant``.

    A grant stamped with ``requires_mark`` covers only occupants bearing the
    mover's mark of that name; every reader of the grant (through,
    remember_crossing, protection) applies the same scope, so a crossing made
    for another reason never feeds a scoped grant's Opportunity Attack denial.
    """
    requires = (data or {}).get('requires_mark')
    if not requires:
        return True
    from .typed_executor import bears_mark
    return bears_mark(occupant, mover.entity_id, str(requires))


def through(engine, mover, occupant):
    if shared_query(engine, ("free_passage", id(mover)), lambda: any(rule.get("free_passage") for rule in condition_rules(mover)), refs=(mover,)):
        return "free"
    if mover.turn_flags.get("through_enemies") and mover.team_id != occupant.team_id:
        return "free"
    for c in mover.conditions.values():
        if c.condition_id != MARK:
            continue
        if not _scope_met(mover, occupant, c.data):
            continue
        return (c.data or {}).get('mode')
    return None


def protection(engine, reactor, mover):
    height = (mover.position.z - reactor.position.z) * engine.grid.square_size_ft
    if any(rule.get("free_passage") == "no_oa" or rule.get("no_oa_below_ft") and height >= rule["no_oa_below_ft"]
           for rule in condition_rules(mover)):
        return False
    for condition in mover.conditions.values():
        if condition.condition_id != MARK:
            continue
        if not _scope_met(mover, reactor, condition.data):
            continue
        if condition.data['no_oa'] == 'all' or reactor.entity_id in condition.data.get('crossed', []):
            return False
    return None


def remember_crossing(engine, mover, occupant, intent):
    for instance_id, condition in mover.conditions.items():
        if condition.condition_id != MARK or condition.data['no_oa'] != 'crossed':
            continue
        if not _scope_met(mover, occupant, condition.data):
            continue
        crossed = sorted(set(condition.data.get('crossed', [])) | {occupant.entity_id})
        condition.data['crossed'] = crossed
        engine._append_event('CONDITION_APPLIED', condition.source_definition_id, actor_id=mover.entity_id,
            target_ids=(mover.entity_id,), payload={'condition_id': MARK, 'instance_id': instance_id,
                'expires_on': condition.expires_on, 'crossed': crossed,
                'log': f'{mover.display_name} passes through {occupant.display_name}; that creature cannot make an Opportunity Attack against {mover.display_name} for this passage.'})


def escape_hold(ctx, row):
    """Test the holder's save DC before the granted movement, then let the mover draw it along."""
    from .source_expressions import cultivation_check, numbers_of
    from .save_context import pick
    actor, engine = ctx.actor, ctx.engine
    grips = {c.source_actor_id: c for c in actor.conditions.values() if c.condition_id.split(".")[-1] in row["conditions"]
             and c.source_actor_id in engine.state.actors}
    if not grips or actor.resources[row["pool"]] < row["cp"]:
        return
    choice = pick(engine, actor, "hold", row["label"], list(grips), subject=actor, intent=ctx.intent,
                  labels={k: engine.state.actors[k].display_name for k in grips}, choose="Choose a hold to escape.")
    if choice:
        other = engine.state.actors[choice[0]]
        engine._spend_resource(actor, row["pool"], row["cp"], ctx.source)
        if cultivation_check(engine, actor, ctx.numbers, numbers_of(engine, other)["save_dc"], ctx.source, foe=grips[choice[0]]):
            engine._remove_condition(actor, grips[choice[0]].condition_id, ctx.source)
            ctx.damage_cache["after_step"] = (other, row["effects"])


def pull_through(ctx, subject, feet):
    """The pull can traverse its user's square, never end there."""
    from .movement_paths import resolve
    from .terrain_materials import placement_legal

    engine, actor = ctx.engine, ctx.actor
    a, b = actor.position, subject.position
    path = [b, a]
    for i in range(1, 1 + feet // engine.grid.square_size_ft):
        cell = a.model_copy(update={"x": a.x + i*(a.x-b.x), "y": a.y + i*(a.y-b.y)})
        if not placement_legal(engine, subject, cell):
            break
        path.append(cell)
    if len(path) > 2:
        resolve(engine, subject, path, ctx.source, kind="forced", source_actor_id=actor.entity_id, through=True, intent=ctx.intent)


def ignore_push(ctx, row):
    from .save_context import pick
    if not row.get("optional") or pick(ctx.engine, ctx.actor, "resist", ctx.action.display_name, ["Ignore push or pull"], subject=ctx.actor):
        attacker = ctx.typed.get("triggering_source_id") or ctx.target.entity_id
        ctx.actor.turn_flags["brace"] = (ctx.engine._active_intent.intent_id, attacker, ["forced_movement"])


def wrist(ctx, row):
    from .typed_executor import run_effects
    actor, engine, other = ctx.actor, ctx.engine, ctx.target
    hit = engine.damage_context()
    spec = ctx.typed.get("triggering_attack_spec")
    if not ((hit and hit.kind == "melee") or (spec and not spec.get("attack_is_ranged"))):
        return
    if engine._distance_actor_to_actor(other, actor) <= row["range_ft"]:
        run_effects(ctx, row["effects"])


def draw_ally(ctx, start, row):
    from .movement_paths import resolve
    from .save_context import pick

    actor, engine = ctx.actor, ctx.engine
    if not any(c.data.get("rule", {}).get("no_opportunity_attacks") and c.source_actor_id == actor.entity_id
               for c in ctx.target.conditions.values()):
        return
    allies = {a.entity_id: a for a in engine.state.actors.values() if a is not actor and a.active
              and a.team_id == actor.team_id and engine._distance_actor_to_cell(a, start) <= row["range_ft"]}
    if allies and (who := pick(engine, actor, "pull", ctx.action.display_name, list(allies), subject=actor,
                               labels={k: a.display_name for k, a in allies.items()})):
        ally = allies[who[0]]
        resolve(engine, ally, [ally.position, start], ctx.source, kind="forced", source_actor_id=actor.entity_id)
