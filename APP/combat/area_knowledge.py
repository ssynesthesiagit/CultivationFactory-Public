"""Area policy shared by candidate origins, collateral labels and risk previews.

Execution uses the real engine. Preview callers get a separate, read-only
engine/state projection built from target_knowledge's public actor view, so
remembered footprints never follow live hidden movement. No methods are patched.
"""
from copy import copy
from .read_queries import invariant_memo, shared_query
from .targeting import directional_area_aim
from .senses import perceives_cell

STAMP = 'area_knowledge_policy'


def saved_policy(events):
    """Read the creation setting; an absent optional stamp means the zero policy."""
    for event in reversed(events):
        kind = event.event_type if hasattr(event, 'event_type') else event['event_type']
        if kind == 'MATCH_CREATED':
            payload = event.payload if hasattr(event, 'payload') else event.get('payload', {})
            value = payload.get(STAMP)
            if value is not None:
                if type(value) is not int or value not in (0, 1):
                    raise ValueError('The saved area targeting rules are invalid.')
                return value
    return 0


def enabled(engine):
    return _binding(engine, STAMP, saved_policy) == 1


def _binding(engine, name, reader):
    """Read a sealed event binding once per read-only enumeration revision.

    Shared by policy and origin-permission queries. Recorded changes, event-list
    replacement/appends and the next menu refresh it; outside enumeration the
    ordinary reader runs every time. Retain the list to prevent identity reuse.
    Errors never cache, and cached permission dictionaries stay private here.
    """
    events = engine.events
    return invariant_memo(engine, ('area_binding', name, id(events), len(events)),
                          lambda: (events, reader(events)))[1]


def requires_seen_origin(action):
    """A placed area needs a point its user sees, unless its data says otherwise."""
    return (action.parameters.get('typed') or {}).get('requires_seen_origin', True)


def needs_sight(engine, action):
    """A direction is not a point origin; a placed area may need a visible square."""
    return not directional_area_aim(action) and enabled(engine) and requires_seen_origin(action)


def origin_allowed(engine, actor, action, destination):
    """A zone may require one of ``ground_state`` at the aim (["natural 0 wood"]) or one of ``own_ground`` on the user's square (["wielding staff"]);
    an area ``on_pickup`` is aimed at one of the user's own pickups."""
    from .event_filters import _in_state

    if ((action.parameters.get("typed") or {}).get("area") or {}).get("on_pickup"):
        from .field_pickups import PICKUPS
        from .needle import cell_id
        if cell_id(destination) not in actor.turn_flags.get(PICKUPS, ()):
            return False
    zone = (action.parameters.get("typed") or {}).get("zone_spec") or {}
    if zone.get("ground_state"):
        aim = actor.model_copy(update={"position": destination})
        if not any(_in_state(engine, actor, aim, state) for state in zone["ground_state"]) and (
                destination != actor.position or not any(_in_state(engine, actor, actor, state) for state in zone["own_ground"])):
            return False
    return not needs_sight(engine, action) or perceives_cell(engine, actor, destination)


def preview_engine(engine, actor):
    """Pure knowledge projection; never pass this engine to execution.

    Every area square of one candidate menu asks for the same projection: it is built once in a pass over the menu.
    """
    if not enabled(engine):
        return engine

    def build():
        from .target_knowledge import actors_for
        view = copy(engine)
        view.state = engine.state.model_copy(update={
            'actors': {other.entity_id: other for other in actors_for(engine, actor)}})
        return view

    return shared_query(engine, ('area_preview', actor.entity_id), build)


def record_area_knowledge_policy(engine):
    for event in engine.events:
        if event.event_type == 'MATCH_CREATED':
            event.payload[STAMP] = 1
            return
