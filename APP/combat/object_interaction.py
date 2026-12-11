"""One evented free-interaction budget shared by ordinary doors and weapon grabs.

The existing once-per-turn receipt is an integer and replays through the reducer;
the existing turn-start reset removes it. No state changes until a consumer claims it.
"""

from itertools import product

from .history_feed import note
from .object_rules import label, simple_door_state

SCOPE = 'system:object_interaction'
FLAG = 'once_per_turn:' + SCOPE


def used(actor):
    """Whether this actor has spent its free object interaction this turn."""
    return actor.turn_flags.get(FLAG) == actor.turns_started


def claim(engine, actor, source):
    """Record the same persisted receipt regardless of which interaction used it."""
    if used(actor):
        raise ValueError('Your free object interaction has already been used this turn.')
    actor.turn_flags[FLAG] = int(actor.turns_started)
    engine._append_event('ONCE_PER_TURN_CLAIMED', source, actor_id=actor.entity_id,
                         payload={'scope': SCOPE, 'turns_started': int(actor.turns_started)})



def install_doors(engine):
    from .gate2_runtime_models import ActionDefinition
    rows = (getattr(engine, 'battlefield_document', None) or {}).get('map_objects') or []
    if not any(simple_door_state(row) is not None for row in rows):
        return
    for operation, payment in product(('open', 'close'), ('free', 'utilize')):
        source = f'system:door.{operation}.{payment}'
        engine.action_catalog[source] = ActionDefinition(
            source_definition_id=source,
            display_name=f'{operation.title()} Door ({"free interaction" if payment == "free" else "Utilize action"})',
            owner_id='*', economy='NONE' if payment == 'free' else 'ACTION',
            resolution_kind='TYPED', target_kind='OBJECT', range_ft=5,
            parameters={'door_interaction': operation, 'door_payment': payment, 'player_only': True,
                        # Match-start catalog entries bypass the compiler's owned-builder seal.
                        'free_primary': payment == 'free',
                        'description': f'{operation.title()} an unlocked, unstuck door within 5 feet. '
                        + ('Uses your one free object interaction this turn.' if payment == 'free'
                           else 'Uses your Action because your free object interaction is already used.')})


def offer_doors(engine, actor):
    return [source for source in ('system:door.open.free', 'system:door.close.free',
                                 'system:door.open.utilize', 'system:door.close.utilize')
            if source in engine.action_catalog and door_targets(engine, actor, engine.action_catalog[source])]


def describe_door(action):
    params = action.get('parameters') or {}
    return params.get('description') if params.get('door_interaction') else None


def door_targets(engine, actor, action):
    params = action.parameters or {}
    operation = params.get('door_interaction')
    if not operation:
        return []
    if used(actor) != (params['door_payment'] == 'utilize'):
        return []
    result = []
    for obj in engine.state.objects.values():
        state = simple_door_state(obj.component or {})
        if (state is None or obj.destroyed or state['door_locked'] or state['door_jammed']
                or bool(state['door_open']) == (operation == 'open')
                or (operation == 'close' and closing_blocked(engine, obj))):
            continue
        result.append(obj.object_id)
    return result


def interact(engine, actor, action, obj, candidate, intent):
    params = action.parameters or {}
    if not params.get('door_interaction'):
        return None
    if obj.object_id not in door_targets(engine, actor, action):
        raise ValueError('This door interaction is no longer available.')
    opening = params['door_interaction'] == 'open'
    change_door(engine, actor, obj, opening, action.source_definition_id)
    if params['door_payment'] == 'free':
        claim(engine, actor, action.source_definition_id)
    note(engine, action.source_definition_id, actor,
         f'{actor.display_name} {"opens" if opening else "closes"} {label(obj)} '
         f'using {"their free object interaction" if params["door_payment"] == "free" else "their Utilize action"}.',
         targets=(obj.object_id,))
    return True


def closing_blocked(engine, obj):
    """A closing door must not occupy a creature or another standing object."""
    from .object_geometry import target_cells
    cells = {(p.x, p.y) for p in target_cells(engine, obj)}
    return (any(cells.intersection(engine.grid.footprint_cells(a.position, engine._footprint(a)))
                for a in engine.state.actors.values() if a.active)
            or any(cells.intersection((p.x, p.y) for p in target_cells(engine, other))
                   and (obj.position.z == other.position.z
                        or (obj.position.z * 5 < other.position.z * 5 + (other.height_ft or 5)
                            and other.position.z * 5 < obj.position.z * 5 + (obj.height_ft or 5)))
                   for other in engine.state.objects.values()
                   if other.object_id != obj.object_id and not other.destroyed))


def change_door(engine, actor, obj, opening, source):
    """Event the integer door state and immediately rebuild movement/sight/effect blockers."""
    from . import zones
    state = simple_door_state(obj.component or {})
    if state is None or obj.destroyed:
        raise ValueError("This is not a simple door.")
    if state['door_locked']:
        raise ValueError("Locked: this door cannot be opened or closed by simple interaction.")
    if state['door_jammed']:
        raise ValueError("Stuck: this door cannot be opened or closed by simple interaction.")
    if not opening and closing_blocked(engine, obj):
        raise ValueError("There is no space to close this door: a creature or object is in the opening.")
    component = {**obj.component, 'door_open': int(opening), 'blocks': not opening}
    engine._update_object(obj.model_copy(update={'component': component}), source, actor.entity_id)
    zones.sync_walls(engine)
