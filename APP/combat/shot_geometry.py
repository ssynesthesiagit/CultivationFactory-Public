"""Scoped attack routes and cover reduction; never moves or reveals an actor.

Routes bind integer cells to the accepted candidate. Consumers identify the
ability permitting a route; ordinary routes must have clear segments. Explicit
ignore_sight routes are for source-backed attacks that need location, not sight.
"""
from contextlib import contextmanager
from copy import deepcopy
from .relation_models import opposed
from .gate2_runtime_models import Position
from .attack_reach import maximum
from .effect_cover import rays


@contextmanager
def scope(engine, actor, action, bound=None):
    old = getattr(engine, '_shot_geometry', None)
    engine._shot_geometry = {'actor_id':actor.entity_id,'action':action,'bound':bound}
    try:
        yield
    finally:
        engine._shot_geometry = old


def action(engine, actor):
    frame = getattr(engine, '_shot_geometry', None)
    return frame['action'] if frame and frame['actor_id']==actor.entity_id else None


@contextmanager
def attack_scope(engine, actor, source_id):
    current=action(engine,actor)
    if current is not None and current.source_definition_id==source_id:
        yield
    else:
        old=getattr(engine,'_shot_geometry',None)
        engine._shot_geometry=None
        try:
            yield
        finally:
            engine._shot_geometry=old


def valid(engine, actor, target, row):
    path=[Position(**p) for p in row['path']]
    from .action_geometry import point
    if path[0] != point(engine, actor) or path[-1] != target.position:
        return False
    if row.get('ignore_sight'):
        return True  # the owning provider must enforce its printed barrier exceptions
    if any(engine.grid.terrain_at(p, 'BLOCKED') or engine.grid.terrain_at(p, 'SIGHT_BLOCKED')
           for p in path[1:-1]):
        return False
    return all(engine.grid.line_of_sight(a,b) for a,b in zip(path,path[1:]))


def route(engine, actor, target, supplied_action=None):
    frame=getattr(engine,'_shot_geometry',None)
    if supplied_action is not None and (action(engine,actor) is None or action(engine,actor).source_definition_id!=supplied_action.source_definition_id):
        with scope(engine,actor,supplied_action):
            return route(engine,actor,target)
    if not frame or frame['actor_id']!=actor.entity_id:
        return None
    bound=frame.get('bound')
    if bound and bound.get('target_id')==target.entity_id and bound.get('route'):
        return bound['route']
    return bent(engine,actor,target,frame['action'])


def sight_action(engine, viewer):
    """The ability whose own way round a corner may show the viewer more than its eyes do; None: every ability sees alike."""
    frame=getattr(engine,'_shot_geometry',None)
    if not frame or frame['actor_id']!=viewer.entity_id or not ((frame.get('bound') or {}).get('route') or bends(viewer, frame['action'])):
        return None
    return str(frame['action'].source_definition_id)


def bends(actor, action):
    """How often this ability's shots turn (condition rule ``bends``); only a ranged weapon attack's do."""
    from .typed_executor import condition_rules
    typed=(action.parameters or {}).get('typed') or {}
    if not typed.get('weapon') or int(typed.get('range_ft') or 0)<=5:
        return 0
    return max((row.get('bends') or 0 for row in condition_rules(actor)),default=0)


def bent(engine, actor, target, action):
    """The shortest way round what stands between them for a ranged weapon attack of one whose shots bend (condition rule
    ``bends``: how often), turning at most 90 degrees at the corners of walls, or off an enemy whose AC the roll must also beat
    (rule ``bends_off``). None: the straight way is open, or no way is."""
    from .typed_executor import condition_rules

    turns_left=bends(actor, action)
    if not turns_left:
        return None
    rules=condition_rules(actor)
    clear=lambda a,b: engine.grid.line_of_sight(a,b) and next(rays(engine,(a,),(b,),purpose='effect'),None) is not None
    start,end=actor.position,target.position
    if clear(start,end):
        return None
    walls={*engine.grid.blocked,*engine.grid.opaque}
    walls|={(cell.x,cell.y) for zone in engine.state.zones.values() if zone.active and zone.trigger_profile.get('wall') for cell in zone.affected_cells}
    free=lambda x,y: 0<=x<engine.grid.width and 0<=y<engine.grid.height and (x,y) not in walls
    corners=sorted({(x+dx,y+dy) for x,y in walls for dx in (-1,1) for dy in (-1,1) if free(x+dx,y+dy) and free(x+dx,y) and free(x,y+dy)})
    corners=[Position(x=x,y=y,z=start.z) for x,y in corners]
    armor={(foe.position.x,foe.position.y):foe.armor_class for foe in engine.state.actors.values()
           if any(row.get('bends_off') for row in rules) and foe.active and opposed(foe, actor) and foe is not target}
    corners+=[Position(x=x,y=y,z=start.z) for x,y in armor]
    turns=lambda a,b,c: (b.x-a.x)*(c.x-b.x)+(b.y-a.y)*(c.y-b.y)>=0
    feet=lambda path: sum(engine.grid.distance_ft(a,b) for a,b in zip(path,path[1:]))
    far=maximum(engine,actor,action)
    paths=[(start,)]
    for _ in range(turns_left):
        longer={}
        for path in paths:
            for corner in corners:
                if corner in path or len(path)>1 and not turns(path[-2],path[-1],corner) or not clear(path[-1],corner):
                    continue
                way=(*path,corner)
                if feet(way)<=far and (corner not in longer or feet(way)<feet(longer[corner])):
                    longer[corner]=way
        ends=[(*path,end) for path in longer.values() if turns(path[-2],path[-1],end) and clear(path[-1],end)]
        ends=[path for path in ends if feet(path)<=far]
        if ends:
            way=min(ends,key=feet)
            return {'path':[point.model_dump(mode='json') for point in way],'label':'The shot bends round what stands in the way.',
                    'off_ac':max((armor.get((point.x,point.y),0) for point in way[1:-1]),default=0)}
        paths=list(longer.values())
    return None


def length(engine,row):
    """Chebyshev travel in feet, rounding up once after summing exact legs."""
    from math import ceil
    points=[Position(**p) for p in row['path']]
    return ceil(sum(engine.grid.distance_ft(a,b) for a,b in zip(points,points[1:])))


def attack_distance(engine, actor, target):
    """Range-mode distance for an active route; ordinary attacks keep their origin."""
    row=route(engine,actor,target)
    return length(engine,row) if row else engine._effect_distance(actor,target)


def long_range_shot(engine, actor, target, typed):
    """Return distance and weapon ranges when an attack is past normal range."""
    if not typed.get('long_range_ft'):
        return None
    distance = attack_distance(engine, actor, target)
    from .attack_reach import farther
    normal = farther(engine, actor, int(typed.get('range_ft') or 0), typed)
    if distance > normal:
        if typed.get('thrown_equipment'):
            from .typed_executor import condition_rules
            if any(row.get('thrown_no_long_penalty') for row in condition_rules(actor, engine=engine)):
                return None
        return distance, normal, typed['long_range_ft']
    return None


def sight(engine,actor,target):
    row=route(engine,actor,target)
    return valid(engine,actor,target,row) if row else None


def valid_for_attack(engine, actor, target):
    """Recheck accepted endpoints/segments after reactions; never bind a new route."""
    frame=getattr(engine,'_shot_geometry',None)
    if not frame or frame['actor_id']!=actor.entity_id:
        return True
    bound=frame.get('bound')
    if bound and bound.get('route'):
        return bound.get('target_id')==target.entity_id and valid(engine,actor,target,bound['route'])
    row=route(engine,actor,target)
    return row is None or valid(engine,actor,target,row)


def source_cells(engine,actor,target):
    if not valid_for_attack(engine,actor,target):
        return ()
    row=route(engine,actor,target)
    if row:
        # Invalid accepted geometry never becomes a straight shot for cover.
        last = [Position(**p) for p in row['path']][-2]
        return ((last.x,last.y,last.z),) if last.z else ((last.x,last.y),)
    from .action_geometry import point
    if point(engine, actor).z or target.position.z or engine.grid.finite_heights:
        return engine._effect_volume(actor)
    return engine._effect_cells(actor)


def reduce_cover(engine,actor,target,cover,mode=None):
    from .effect_cover import reduction
    steps=reduction(engine,actor,target,cover,mode)
    levels=[0,2,5,99]
    if not steps:
        return cover
    level=next((i for i,value in enumerate(levels) if cover<=value),3)
    return levels[max(0,level-steps)]


def receipt(engine,actor,target):
    row=route(engine,actor,target)
    raw=engine._raw_cover_bonus_actor_to_actor(actor,target)
    final=reduce_cover(engine,actor,target,raw)
    if not row and final==raw:
        return {}
    return {'shot_geometry':{'target_id':target.entity_id,'route':deepcopy(row),'cover_before':raw,'cover_after':final}}
