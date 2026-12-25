"""Observed targeting shared by native attacks, typed attacks and controllers.

Only creation and committed transactions record observations. Candidate/context
reads are pure. A remembered location is an aim, never an assertion that a
creature still occupies it. Historical states without observations know no square.
"""
from __future__ import annotations

from dataclasses import dataclass
from contextlib import contextmanager
from itertools import takewhile
from typing import Any

from . import senses
from .candidate_knowledge import active, perceived_ids, target_allowed
from .gate2_runtime_models import Position
from .read_queries import pure, memo, invariant_query, read_frame
from .shot_geometry import sight_action
from .space import point
from .stealth import hidden


OBSERVATIONS_AFTER = 'observations_after'
PERSONAL_OBSERVATIONS = 'personal_observations'
OBSERVATION_RECEIPT_KEYS = frozenset({OBSERVATIONS_AFTER, PERSONAL_OBSERVATIONS})

# Authoritative pre-damage snapshots are for mechanical consumers only. Strip
# them before reference filtering so an unseen observer cannot hide visible damage.
_PRIVATE_RECEIPT_FIELDS = {'target_conditions_before', 'target_perceived_by', 'target_active_before'}


@dataclass(frozen=True)
class Knowledge:
    mode: str
    position: Position
    # Current geometry does not imply knowledge of the creature's hidden sheet.
    # Keep DIRECT targeting semantics so every legal unseen attack stays offered.
    position_only: bool = False


def concealed(target: Any) -> bool:
    return bool(hidden(target) or any(c.condition_id == 'condition:typed.invisible' for c in target.conditions.values()))


@pure
def can_see(engine: Any, viewer: Any, target: Any) -> bool:
    permitted = perceived_ids(engine)
    if permitted is not None and target.entity_id not in permitted:
        return False
    # Sight depends on both squares, not only on who is looking and who is seen:
    # a route query projects one creature object across many positions inside
    # one read-only frame. Retain the queried objects too, so a short-lived
    # projected actor's identity cannot be recycled for another footprint.
    return memo(engine, ('can_see', permitted, id(viewer), point(viewer.position),
                         id(target), point(target.position), sight_action(engine, viewer)),
                lambda: (viewer, target, viewer.entity_id == target.entity_id or
                         senses.perceives(engine, viewer, target, locate_concealed=True)))[2]


@pure
def located(engine: Any, viewer: Any, target: Any) -> bool:
    """Current perception by sight or a pinpointing sense; never remembered aim.

    Shared by observation and perception-triggered reactions. A caller may project
    an earlier footprint with model_copy for a step trigger.
    """
    if not target_allowed(engine, target):
        return False
    return bool(can_see(engine, viewer, target) or senses.pinpoints(engine, viewer, target))


def requires_sight(action: Any) -> bool:
    typed = action.parameters.get('typed') or {}
    return bool(typed.get('requires_seen_target') or action.parameters.get('requires_seen_target'))


def perceives_target(engine: Any, viewer: Any, target: Any, action: Any) -> bool:
    """Current creature perception under an action's explicit targeting contract.

    Default is sight. Compilers may seal requires_perception=True for printed
    perceived-creature selectors; pinpointing senses then suffice, not memories
    or team-shared positions. Explicit seen-target requirements retain priority.
    This never grants sight or waives range/effect-path checks.
    """
    typed = action.parameters.get('typed') or {}
    if typed.get('requires_perception') is True and not requires_sight(action):
        return located(engine, viewer, target)
    return can_see(engine, viewer, target)


def is_attack(action: Any) -> bool:
    typed = action.parameters.get('typed') or {}
    return action.attack_bonus is not None or any(effect.get('type') == 'attack' for effect in typed.get('effects', []))


def _unseen_target_clause(action: Any) -> dict[str, Any] | None:
    typed = (getattr(action, 'parameters', None) or {}).get('typed') or {}
    target_spec = typed.get('target')
    if not isinstance(target_spec, dict):
        source = str(typed.get('option_of') or typed.get('source') or '').split('#', 1)[0]
        if source:
            from .typed_numbers import authority_mechanics
            target_spec = (authority_mechanics().get(source) or {}).get('target')
    clause = target_spec.get('unseen_exception') if isinstance(target_spec, dict) else None
    return clause if isinstance(clause, dict) else None


def _unseen_clause_allows(engine: Any, viewer: Any, target: Any, action: Any) -> bool:
    clause = _unseen_target_clause(action)
    if clause is None:
        return False
    owner_id = getattr(action, 'owner_id', None)
    if owner_id is not None and owner_id != viewer.entity_id:
        return False
    if not engine._looks_on(viewer) or not engine._on_battlefield(target) or not target_allowed(engine, target):
        return False
    mark = clause.get('mark')
    if not mark or clause.get('owner', 'caster') != 'caster':
        return False
    range_ft = clause.get('range_ft')
    if range_ft is not None and engine._distance_actor_to_actor(viewer, target) > int(range_ft):
        return False
    from .typed_executor import bears_mark
    if not bears_mark(target, viewer.entity_id, str(mark)):
        return False
    blocked_by = clause.get('blocked_by') or ()
    if isinstance(blocked_by, str):
        blocked_by = (blocked_by,)
    return not any(
        c.source_definition_id and (c.data or {}).get(flag) == 1
        for flag in blocked_by
        for c in target.conditions.values()
    )


def sight_bypassed(engine: Any, viewer: Any, target: Any, action: Any, *, include_hooks: bool = True) -> bool:
    """Pure owned sight exception, shared by menus and resolution checkpoints.

    Data-driven ``target.unseen_exception`` clauses apply to both admission and
    knowledge. ``include_hooks`` is kept for callers; no other sight exception
    remains, so it no longer changes the answer.
    This never changes can_see, observations, or range limits.
    """
    if action is None:
        return False
    return _unseen_clause_allows(engine, viewer, target, action)


@pure
def knowledge(engine: Any, viewer: Any, target: Any, action: Any = None) -> Knowledge | None:
    if viewer is target:
        return Knowledge('DIRECT', target.position)  # Self-use needs no outside perception.
    if not engine._looks_on(viewer) or not engine._on_battlefield(target) or not target_allowed(engine, target):
        return None
    if sight_bypassed(engine, viewer, target, action):
        return Knowledge('DIRECT', target.position)
    if action is not None and not is_attack(action) and not perceives_target(engine, viewer, target, action):
        return None
    # Personal estimates belong to explicit AI queries, never native/manual
    # targeting or the execution of a chosen intent.
    if active(engine):
        return personal_target(engine, viewer, target)
    if viewer.team_id == target.team_id:
        return Knowledge('DIRECT', target.position)  # The table shares teammates' current locations.
    if located(engine, viewer, target):
        return Knowledge('DIRECT', target.position)
    if action is not None and not is_attack(action):
        return None
    position = engine.state.observations.get(viewer.team_id, {}).get(target.entity_id)
    return Knowledge('LAST_OBSERVED', position) if position is not None else None


def personal_memory(engine: Any) -> tuple[int, dict]:
    """(the event it was last written with, what each fighter has seen and been hurt by itself), put together from the
    changes the events carry. A creature still in sight is as fresh as that event."""
    at, receipt, memory = getattr(engine, '_personal_memory', (-1, None, {}))
    events = engine.events
    if at >= len(events) or at >= 0 and events[at].payload.get(PERSONAL_OBSERVATIONS) is not receipt:
        at, memory = -1, {}  # an action taken back: read them again
    for index in range(at + 1, len(events)):
        receipt = events[index].payload.get(PERSONAL_OBSERVATIONS)
        if receipt is None:
            continue
        at, memory = index, dict(memory)
        for viewer_id, change in receipt.items():
            if change is None:
                memory.pop(viewer_id, None)
                continue
            rows = {**memory.get(viewer_id, {}).get('creatures', {}), **change['creatures']}
            memory[viewer_id] = {'creatures': {cid: row for cid, row in rows.items() if row}, 'harms': change['harms']}
        engine._personal_memory = (at, receipt, memory)
    return events[at].sequence if at >= 0 else 0, memory


def write_personal_changes(engine: Any, changes: dict) -> None:
    """Write what is new in the fighters' memories into the current event, over what an earlier look put there."""
    event = engine.events[-1]
    written = event.payload.get(PERSONAL_OBSERVATIONS, {})
    engine.events[-1] = event.model_copy(update={'payload': {**event.payload, PERSONAL_OBSERVATIONS: {
        **written, **{viewer_id: change and {**change, 'creatures': {**(written.get(viewer_id) or {}).get('creatures', {}), **change['creatures']}}
                      for viewer_id, change in changes.items()}}}})


def observe(engine: Any) -> None:
    """Record perceived positions and opt-in freshness; never follow concealment."""
    with read_frame(engine):  # nothing moves while everyone looks, so the light and who sees whom are worked out once
        _observe(engine)


def _observe(engine: Any) -> None:
    from .knowledge_policy import renew_search_observations
    refresh = renew_search_observations(engine)
    if refresh is not None and type(refresh) is not bool:
        raise ValueError('target_observation_refresh must return None or a boolean')
    renew = refresh is True
    changes: dict[str, dict[str, dict[str, int]]] = {}
    viewers = [actor for actor in engine.state.actors.values() if actor.active and actor.life_state in (None, "CONSCIOUS")]
    for target in engine.state.actors.values():
        for side in sorted({viewer.team_id for viewer in viewers if viewer.team_id != target.team_id}):
            if not any(located(engine, viewer, target) for viewer in viewers if viewer.team_id == side):
                continue
            old = engine.state.observations.get(side, {}).get(target.entity_id)
            if old == target.position and not renew:
                continue
            engine.state.observations.setdefault(side, {})[target.entity_id] = target.position.model_copy()
            changes.setdefault(side, {})[target.entity_id] = target.position.model_dump(mode='json')
    if changes:
        event = engine.events[-1] if engine.events else None
        transaction = getattr(engine, '_transaction_id', None)
        if event is None or (transaction is not None and event.transaction_id != transaction):
            engine._append_event('TARGETS_OBSERVED', 'system:combat.observation', payload={'observations': changes})
        else:
            # Keep ordinary event numbers, candidate tie-breaks and roll identities
            # unchanged. Enrich this transaction's final event, never an older one.
            engine.events[-1] = event.model_copy(update={'payload': {**event.payload, OBSERVATIONS_AFTER: changes}})

    # What each fighter has seen and been hurt by itself, for the computer's choices; queries never write memories.
    write_personal_changes(engine, record_personal(engine))


def actors_for(engine: Any, viewer: Any) -> list[Any]:
    """Controller geometry. Unknown enemies are absent; remembered enemies have no live hidden stats.

    One candidate pass shares the answer for one unchanged viewer and knowledge
    scope. Remembered enemies are projected copies, so rebuilding them per
    sampled square also invalidated every downstream perception key; sharing the
    projection lets sight/obscurement answers for those copies be reused too.
    Callers receive a fresh list of read-only actor records.
    """
    key = ('actors_for', id(viewer), viewer.entity_id, point(viewer.position),
           bool(active(engine)), perceived_ids(engine))
    return list(invariant_query(engine, key, lambda: _actors_for(engine, viewer), refs=(viewer,)))


def _actors_for(engine: Any, viewer: Any) -> list[Any]:
    result = []
    for target in engine.state.actors.values():
        known = knowledge(engine, viewer, target)
        if known is None:
            continue
        if known.mode == 'DIRECT' and not known.position_only:
            result.append(target)
        else:
            maximum = 100 if known.position_only else engine.actor_templates[target.entity_id].maximum_hp
            result.append(target.model_copy(update={'position': known.position, 'current_hp': maximum, 'maximum_hp': maximum,
                'active': True, 'life_state': None,
                'temporary_hp': 0, 'armor_class': 0, 'speed_ft': 0, 'movement_remaining_ft': 0,
                'action_available': False, 'bonus_action_available': False, 'reaction_available': False,
                'resources': {}, 'conditions': {}, 'concentration': None}))
    return result


def movement_contact(engine: Any, viewer: Any, destination: Position) -> bool:
    """Stop a failed path step on an unperceived creature, recording contact cells.

    Match the grid's destination and both diagonal side placements, using the
    mover's complete footprint. Execution calls this for each failed path step;
    a blocker may have become located since the whole path was accepted.
    """
    from itertools import combinations
    from .space import point, position
    start, end = point(viewer.position), point(destination)
    axes = [i for i in range(3) if start[i] != end[i]]
    placements = [position(tuple(end[i] if i in selected else start[i] for i in range(3)))
                  for size in range(1, len(axes)+1) for selected in combinations(axes, size)]
    spatial = bool(viewer.position.z or destination.z or any(a.position.z for a in engine.state.actors.values() if a.active))
    occupied = engine._actor_volume if spatial else engine._actor_cells
    cells = {cell for anchor in placements for cell in occupied(viewer, position=anchor)}
    def encoded(cell):
        return position(cell).model_dump(mode="json")
    found = False
    all_concealed = True
    for target in engine.state.actors.values():
        if (target.entity_id == viewer.entity_id or not target.active or not engine._on_battlefield(target)
                or engine._shared_occupancy_pair(viewer.entity_id, target.entity_id)
                or not cells.intersection(occupied(target))):
            continue
        # Darkness, obstructed sight and missing senses can hide an ordinary
        # creature too. Physical contact confirms occupancy in every such case.
        if not concealed(target) and located(engine, viewer, target):
            continue
        engine.state.observations.setdefault(viewer.team_id, {})[target.entity_id] = target.position.model_copy()
        # Until the next turn, don't offer another path through a square that
        # just physically blocked this mover. This avoids repeated zero-foot moves.
        viewer.turn_flags.setdefault('unseen_blockers', {})[target.entity_id] = target.position.model_dump(mode='json')
        # Contact proves these occupied cells, not the rest of a concealed
        # creature's footprint. Use the same mover/obstacle geometry as execution.
        contacted = cells.intersection(occupied(target))
        learned = {(p['x'], p['y'], p.get('z', 0)) if spatial else (p['x'], p['y'])
                   for p in viewer.turn_flags.get('unseen_contact_cells', [])}
        viewer.turn_flags['unseen_contact_cells'] = [
            encoded(cell) for cell in sorted(learned | contacted)]
        engine._append_event('TARGETS_OBSERVED', 'system:combat.observation', actor_id=viewer.entity_id,
            payload={'observations': {viewer.team_id: {target.entity_id: target.position.model_dump(mode='json')}},
                     'contacted_cells': [encoded(cell) for cell in sorted(contacted)]})
        found = True
        all_concealed = all_concealed and concealed(target)
    if found:
        engine._append_event('PASSIVE_TRIGGERED', 'system:combat.move', actor_id=viewer.entity_id,
            payload={'log': ('Movement stopped on contact with a concealed creature. You now know the occupied space.'
                             if all_concealed else
                             'Movement stopped on contact with an unseen creature. You now know the occupied space.')})
    return found


def recent_events(engine: Any, viewer: Any, events: Any) -> tuple[dict, ...]:
    """Project the journal without internal state snapshots or hidden spatial events.

    Raw events remain authoritative on disk. Removing old spatial events from a
    currently concealed actor is deliberately conservative; it cannot reveal a
    hidden path through an earlier event's embedded reducer state.
    """
    concealed_ids = {target.entity_id for target in engine.state.actors.values()
                     if target.team_id != viewer.team_id and concealed(target)}
    from .knowledge_policy import enabled
    restricted = enabled(engine)
    opponent_ids = {target.entity_id for target in engine.state.actors.values() if target.team_id != viewer.team_id}
    unknown_ids = {target.entity_id for target in engine.state.actors.values()
                   if target.entity_id in opponent_ids and knowledge(engine, viewer, target) is None} if restricted else set()
    from .private_information import event_audience
    result = []
    from .table_facts import SOURCE as table_fact_source
    for event in events:
        audience = event_audience(engine, event)
        if audience is not None and viewer.entity_id not in audience:
            continue
        if event.event_type == 'TABLE_FACT_RECORDED' or event.source_definition_id == table_fact_source:
            continue  # protected provenance is never an actor/model observation
        # Owner-only learned observations use observer_information. Even their
        # owner receives that permitted projection, never internal source/toxin
        # identity through a model's recent-events context.
        if 'private_information' in event.payload:
            continue
        audience = event.payload.get('audience_actor_ids')
        if audience is not None and viewer.entity_id not in audience:
            continue
        if event.event_type == 'TARGETS_OBSERVED':
            continue
        if restricted and (event.actor_id in unknown_ids or unknown_ids.intersection(event.target_ids)):
            continue
        document = event.model_dump(mode='json')
        if event.event_type == 'MOVEMENT_COMMITTED' and viewer.team_id not in event.payload.get('observed_by', []):
            continue
        if event.actor_id in concealed_ids:
            continue
        document['payload'] = {key: value for key, value in document['payload'].items()
                               if not key.startswith('gate3_') and key not in
                               OBSERVATION_RECEIPT_KEYS | _PRIVATE_RECEIPT_FIELDS}
        referenced = payload_actor_ids(document['payload'], opponent_ids) if restricted else set()
        if unknown_ids.intersection(referenced):
            continue
        if event.event_type == 'MOVEMENT_COMMITTED':
            # A seen endpoint does not prove every intervening square was seen.
            document['payload'].pop('path', None)
            document['payload'].pop('observed_by', None)
        if concealed_ids.intersection(event.target_ids):
            document['payload'] = {}  # a targeted effect may carry its hidden recipient's geometry
        if restricted and (event.actor_id in opponent_ids or opponent_ids.intersection(event.target_ids) or referenced):
            # Payments and initiative rolls are private even if the actor is seen.
            # Clear their prose too: logs can repeat amounts removed from keys.
            if event.event_type in {'RESOURCE_SPENT', 'RESOURCE_GAINED', 'RESOURCE_RESTORED', 'RESOURCE_EXPIRED', 'INITIATIVE_ROLLED'}:
                document['payload'] = {}
            else:
                document['payload'] = public_opponent_payload(document['payload'])
        result.append(document)
    return tuple(result)


def payload_actor_ids(value: Any, actor_ids: set[str]) -> set[str]:
    """Find creature references outside reducer snapshots, including nested subjects."""
    if isinstance(value, str):
        return {value} if value in actor_ids else set()
    if isinstance(value, dict):
        return set().union(*(payload_actor_ids(item, actor_ids) for item in value.values()))
    if isinstance(value, (list, tuple)):
        return set().union(*(payload_actor_ids(item, actor_ids) for item in value))
    return set()


def public_opponent_payload(value: Any) -> Any:
    """Recursive public journal projection; never mutate authoritative payloads."""
    # Non-resource outcomes (for example damage soak and interception) also
    # carry payments under "spend"; retain their public outcome fields.
    private = {'amount', 'amount_spent', 'spend', 'spent', 'remaining', 'resources', 'resource_remaining',
               'dice', 'die', 'roll', 'rolls', 'modifier', 'modifiers', 'initiative', 'initiative_bonus',
               'roll_counter', 'roll_counter_before', 'roll_counter_after', 'expires_on', 'expires_at',
               'expiry', 'duration', 'created_round', 'created_turn', 'data', 'conditions_after',
               'counter_start', 'counter_end', 'roll_id', *_PRIVATE_RECEIPT_FIELDS}
    if isinstance(value, dict):
        return {key: public_opponent_payload(item) for key, item in value.items()
                if key not in private and not any(word in key.lower() for word in
                    ('expir', 'remaining', 'amount_spent', 'roll_counter', 'initiative'))}
    if isinstance(value, list):
        return [public_opponent_payload(item) for item in value]
    return value


@contextmanager
def attack_aim(engine: Any, actor: Any, target: Any, action: Any):
    """Freeze a nested weapon attack's own aim inside an accepted transaction.

    Free melee and improvised attacks use this instead of inheriting the outer
    action's candidate. The receipt is transient, nestable and restored on
    consent pauses/errors; no candidate, observations or saved state are changed.
    Resolution still uses the shared empty-square and concealment rules.
    """
    previous = getattr(engine, '_nested_attack_aim', None)
    engine._nested_attack_aim = (actor.entity_id, target.entity_id,
                                action.source_definition_id, knowledge(engine, actor, target, action))
    try:
        yield
    finally:
        engine._nested_attack_aim = previous


def location_missed(engine: Any, actor: Any, target: Any, source_id: str, index: int = 1) -> bool:
    """Resolve a frozen accepted aim before defender reactions or creature effects."""
    candidate = getattr(engine, '_active_candidate', None)
    action = engine.action_catalog.get(source_id)
    nested = getattr(engine, '_nested_attack_aim', None)
    if nested is not None and nested[:3] == (actor.entity_id, target.entity_id, source_id):
        from types import SimpleNamespace
        known = nested[3]
        candidate = SimpleNamespace(actor_id=actor.entity_id, source_definition_id=source_id,
            target_ids=(target.entity_id,), destination=known.position if known else None,
            metadata={'target_knowledge': known.mode if known else 'LAST_OBSERVED'})
    if candidate is not None and (candidate.actor_id != actor.entity_id or candidate.source_definition_id != source_id):
        return False
    lost_sight = (action is not None and not is_attack(action) and requires_sight(action) and not can_see(engine, actor, target)
                  and not sight_bypassed(engine, actor, target, action))
    aimed = candidate is not None and candidate.metadata.get('target_knowledge') == 'LAST_OBSERVED' and target.entity_id in candidate.target_ids
    destination = candidate.destination if aimed else None
    if (not aimed and action is not None and is_attack(action)
            and action.target_kind not in {'SELF', 'SELF_OR_CELL', 'CELL'}
            and not located(engine, actor, target)):
        # A visible declaration can become unseen during a reaction. Never
        # follow the new hidden position; use the last committed observation.
        destination = engine.state.observations.get(actor.team_id, {}).get(target.entity_id)
        aimed = destination is not None
    absent = not engine._on_battlefield(target) or (aimed and (destination is None or not target.active or destination != target.position))
    if not lost_sight and not absent:
        return False
    engine._append_event('ATTACK_LOCATION_MISSED', source_id, actor_id=actor.entity_id,
        payload={'destination': destination.model_dump(mode='json') if destination else None,
                 'attack_index': index, 'reason': 'LOST_SIGHT' if lost_sight else 'EMPTY_REMEMBERED_SQUARE',
                 'text': (f'{actor.display_name} cannot see {target.display_name} anymore; the attack misses.' if lost_sight else
                          f'{actor.display_name} attacks the square where they last saw {target.display_name}, but hits nothing.')})
    return True


# --- Folded from APP/combat/ext/ai_movement.py (ENGINEIN2D).
import os
from .ai_observation import (OwnKnowledgeFrame, KnownCreature, KnownSquare,
                              ObservedHarm)
from .canonical import canonical_sha256
from .gate4_models import ComponentScore
from .walk_features import movement_features, occupied_harm


def walking_attacks(engine, viewer, candidates, known_actors, frame, policy):
    """Default-on AI walk forecasts (not gated by CF_COMBAT_AI_SLICES_1_2).

    Cost contract: at most ground_decision.POSITION_LIMIT (8) isolated engine-copy
    projections per decision, measured by test_aiwalk1_timing.py against a
    stated CPU budget. Human menu ranking also builds this metadata (gate5
    menu_ranking_context uses for_ai=True, ai_veto=False); it is presentation-only
    and never changes a player's legal candidates or the choice made.
    """
    from .ground_decision import attack_values
    return attack_values(engine, viewer, candidates, known_actors, frame, policy)


def enabled():
    return os.environ.get('CF_COMBAT_AI_SLICES_1_2') == '1'


def policy_goal(policy, sheet):
    if not enabled():
        return None
    from .ai_observation import goal_from_sheet
    return {'goal_description': goal_from_sheet(sheet)}


def personal_target(engine, viewer, target):
    """What this creature itself knows of another: its own senses and memories, never what only its side has seen."""
    if located(engine, viewer, target):
        return Knowledge('DIRECT', target.position)
    prior = personal_memory(engine)[1].get(viewer.entity_id, NOTHING)['creatures'].get(target.entity_id)
    if prior:
        x, y, z = prior['position']
        return Knowledge('LAST_OBSERVED', Position(x=x, y=y, z=z))
    return None


NOTHING = {'creatures': {}, 'harms': {}}


def personal_creatures(engine, viewer, previous, since):
    from .relations import relation, ENEMY
    memory = {cid: {**row, 'mode': 'LAST_OBSERVED', 'observed_sequence': since} if row['mode'] == 'DIRECT' else row
              for cid, row in previous.items()}
    for target in engine.state.actors.values():
        if target.entity_id == viewer.entity_id:
            continue
        direct = located(engine, viewer, target)
        if not engine._on_battlefield(target) or not target.active and relation(engine, viewer, target) == ENEMY:
            if direct:
                memory.pop(target.entity_id, None)  # it sees that this enemy is gone: nothing left to look for or fight
            continue
        if direct:
            memory[target.entity_id] = {'entity_id': target.entity_id,
                'name': target.display_name, 'position': list(point(target.position)),
                'observed_sequence': engine.events[-1].sequence, 'mode': 'DIRECT',
                'relation': relation(engine, viewer, target)}
    return memory


def attributed_harms(engine, viewer, previous, since):
    """Match own area triggers to damage; never interpret unrelated hits.

    Only events after ``since`` are read. Keeping a prior harm after losing
    sight is conservative memory, never a claim that the area remains active.
    """
    from .senses import perceives_cell
    # Retain at most one further personal turn without renewed damage. This
    # advisory memory must not discourage a cleared square indefinitely.
    memory = {key: value for key, value in previous.items()
              if value.get('own_turn', 0) + 1 >= viewer.turns_started}
    pending = None
    for event in reversed(tuple(takewhile(lambda event: event.sequence > since, reversed(engine.events)))):
        if event.event_type == 'PASSIVE_TRIGGERED':
            pending = event.payload.get('zone_id') if (
                viewer.entity_id in event.target_ids and
                event.payload.get('moment') == 'start') else None
        elif event.event_type == 'DAMAGE_COMMITTED':
            damage = max(0, int(event.payload.get('reduced_to') or 0))
            if pending and damage and viewer.entity_id in event.target_ids:
                zone = engine.state.zones.get(pending)
                cells = []
                complete = False
                # Missing visibility authority and invisible areas cannot grant
                # geometry. Observed damage alone grants just the occupied cell.
                visual = (zone.trigger_profile.get('visual') or {}) if zone else {}
                # Native painted terrain has a perceived physical footprint.
                # A material/colour alone on an arbitrary area does not prove
                # that its boundary is visible (e.g. an invisible poison veil).
                if (zone and zone.trigger_profile.get('terrain') and
                        visual.get('material') and not visual.get('invisible')):
                    cells = [list(point(cell)) for cell in zone.affected_cells
                             if perceives_cell(engine, viewer, cell)]
                    complete = bool(cells) and len(cells) == len(zone.affected_cells)
                memory[pending] = {'position': list(point(viewer.position)),
                    'damage': damage, 'sequence': event.sequence,
                    'own_turn': viewer.turns_started,
                    'cells': cells, 'complete_boundary': int(complete)}
            pending = None
    return memory


def record_personal(engine):
    """What each fighter's memory has that the events do not say yet; None for one that keeps none (it is down)."""
    since, memory = personal_memory(engine)
    viewers = [actor for actor in engine.state.actors.values() if actor.active]
    changes = {viewer_id: None for viewer_id in memory if viewer_id not in {viewer.entity_id for viewer in viewers}}
    for viewer in viewers:
        before = memory.get(viewer.entity_id, NOTHING)
        seen = personal_creatures(engine, viewer, before['creatures'], since)
        rows = {cid: seen.get(cid) for cid in dict.fromkeys((*before['creatures'], *seen))
                if _without_time(seen.get(cid)) != _without_time(before['creatures'].get(cid))}
        harms = attributed_harms(engine, viewer, before['harms'], since)
        if rows or harms != before['harms'] or viewer.entity_id not in memory:
            changes[viewer.entity_id] = {'creatures': rows, 'harms': harms}
    return changes


def _without_time(row):
    """A creature in sight is seen at every event: only where it is and what it is there can be new."""
    return row and {key: value for key, value in row.items() if key != 'observed_sequence'}


@pure
def observation_frame(engine, viewer, candidates, policy):
    from .senses import perceives_cell
    since, known_before = personal_memory(engine)
    prior = known_before.get(viewer.entity_id, NOTHING)
    memory = personal_creatures(engine, viewer, prior['creatures'], since)
    harms = attributed_harms(engine, viewer, prior['harms'], since)
    # Recheck current visibility after reload; old DIRECT receipts are memories.
    creatures = tuple(KnownCreature(**row) for _, row in sorted(memory.items()))
    positions = {point(viewer.position)} | {point(p) for c in candidates
                                         if c.kind == 'MOVE' for p in c.canonical_path}
    positions.update(point(c.destination) for c in candidates if c.kind == 'MOVE' and c.destination is not None)
    # Perception includes every occupied cell along a multi-cell creature's
    # route, not just its anchor. Hazard geometry must retain native footprints.
    positions.update(cell for c in candidates if c.kind == 'MOVE'
                     for p in c.canonical_path for cell in engine._actor_volume(viewer, p))
    objectives = set()
    positions.update(objectives)
    from .lighting import declared, own_light, seen_level
    # Light is knowledge only where this creature perceives the square; a map that declares no light keeps the old frame.
    lit = declared(engine)
    if lit:
        # A known creature's square carries the light its attack reads (spec §9.2); only creatures this viewer already
        # knows add squares, so no hidden creature's square enters the frame.
        positions.update(tuple(row.position) for row in creatures)
    squares = []
    for xyz in sorted(positions):
        position = Position(x=xyz[0], y=xyz[1], z=xyz[2])
        known = perceives_cell(engine, viewer, position)
        squares.append(KnownSquare(position=xyz, known=known,
            light=seen_level(engine, viewer, position) if known and lit else None,
            cover=known and engine.grid.terrain_at(position, 'SIMPLE_COVER'),
            objective=known and xyz in objectives,
            hazard=known and xyz[2] == 0 and xyz[:2] in engine.grid.qi_hazard,
            difficult=known and engine.grid.base_movement_cost.get(xyz[:2], 1) > 1))
    template = engine.actor_templates[viewer.entity_id]
    data = dict(actor_id=viewer.entity_id, position=point(viewer.position), hp=viewer.current_hp,
        maximum_hp=viewer.maximum_hp, movement_ft=viewer.movement_remaining_ft, own_turn=viewer.turns_started,
        resources=tuple(sorted(viewer.resources.items())), abilities=tuple(sorted(set(template.action_ids) | set(viewer.action_ids))),
        goal=policy.goal_description, creatures=creatures, squares=tuple(squares),
        harms=tuple(ObservedHarm(**h) for _, h in sorted(harms.items())),
        footprint_offsets=tuple(tuple(cell[i] - point(viewer.position)[i] for i in range(3))
                                for cell in engine._actor_volume(viewer)),
        # The body knows its own square's level and the lights it carries (spec §9.1).
        ambient=seen_level(engine, viewer, viewer.position) if lit else None,
        own_light=tuple((row['name'], row['bright_ft'], row['dim_ft']) for row in own_light(engine, viewer)) if lit else ())
    # Observation timestamps of DIRECT actors use the latest journal sequence;
    # global hidden activity must not invalidate the own-knowledge revision.
    for row in creatures:
        if row.mode == 'DIRECT':
            data['creatures'] = tuple(c.model_copy(update={'observed_sequence': 0})
                if c.mode == 'DIRECT' else c for c in creatures)
            break
    frame = OwnKnowledgeFrame(revision='', **data)
    return frame.model_copy(update={'revision': canonical_sha256(frame.model_dump(exclude={'revision'}))})


def perceived_hazard_zones(engine, viewer):
    """Project physically perceived terrain; never invent unseen boundaries.

    Native terrain carries its source-backed entry/cross/distance effects.
    Arbitrary invisible areas or a colour alone grant no terrain knowledge.
    A partially seen line grants no guessed endpoints for a crossing query.
    """
    from .senses import perceives_cell
    from .zones import typed_zones
    result = []
    for zone in typed_zones(engine):
        profile = zone.trigger_profile
        visual = profile.get('visual') or {}
        if not (profile.get('terrain') and visual.get('material')) or visual.get('invisible'):
            continue
        cells = tuple(p for p in zone.affected_cells if perceives_cell(engine, viewer, p))
        if not cells:
            continue
        projected = dict(profile)
        if profile.get('shape') == 'line' and len(cells) != len(zone.affected_cells):
            projected['triggers'] = [dict(t, on=[m for m in t.get('on', ()) if m != 'cross'])
                                     for t in profile.get('triggers', ())]
        result.append(zone.model_copy(update={'affected_cells': cells, 'trigger_profile': projected}))
    return tuple(result)


def movement_hazards(engine, viewer, candidates, frame):
    from .zones import hazard_test
    hazards = tuple(Position(x=s.position[0], y=s.position[1], z=s.position[2])
                    for s in frame.squares if s.hazard)
    remembered = tuple(Position(x=p[0], y=p[1], z=p[2]) for h in frame.harms
                       if h.position != frame.position for p in h.cells)
    # Native query omits occupied entry/start zones but keeps line crossing and
    # cumulative distance risks. It evaluates the creature's entire footprint.
    zone_risk = hazard_test(engine, viewer, zone_states=perceived_hazard_zones(engine, viewer))
    risk_by_cell = {}
    def dangerous(p):
        xyz = point(p)
        if xyz not in risk_by_cell:
            risk_by_cell[xyz] = bool(zone_risk and zone_risk(p))
        return risk_by_cell[xyz]
    result = {}
    for candidate in candidates:
        if candidate.kind != 'MOVE':
            continue
        path = candidate.canonical_path[1:]
        zone_exposure = any(dangerous(p) or engine._footprint_intersects(viewer, remembered, position=p)
                            for p in path)
        exposure = zone_exposure or any(engine._footprint_intersects(viewer, hazards, position=p) for p in path)
        result[candidate.candidate_id] = {'hazard_exposure': exposure, 'zone_hazard_exposure': zone_exposure}
    return result


def destination_details(context):
    """Public EMBEDMENU adapter: all ids with perceived square text and value.

    Pass destination_provider(context) as menu_rank.rank_menu's documented
    destination_provider(moves). This layer never ranks UI or calls embeddings.
    """
    frame = context.own_knowledge
    if frame is None:
        return {}
    squares = {s.position: s for s in frame.squares}
    return {c.candidate_id: {
        'description': f'Move using {c.movement_cost_ft} feet of movement. ' + squares[point(c.destination)].description(),
        'score': sum(movement_features(frame, c).values()),
        'features': movement_features(frame, c)} for c in context.legal_candidates
        if c.kind == 'MOVE' and c.destination is not None}


def destination_provider(context):
    details = destination_details(context)
    def scores(moves):
        return {row['candidate_id']: details.get(row['candidate_id'], {}).get('score', 0)
                for row in moves}
    scores.descriptions = {cid: row['description'] for cid, row in details.items()}
    return scores


def walk_attack_order(context, rows):
    """Default-on AI walk forecast order; NOT gated by CF_COMBAT_AI_SLICES_1_2.

    Runs for every AI ordinary non-bystander decision that carries walk_attack
    metadata. It keeps every legal destination, best forecast endpoint first.
    """
    if context.bystander or not any(c.metadata.get('walk_attack') for c in rows):
        return None
    if any(c.metadata.get('flight_tactics') for c in context.legal_candidates):
        # Flight order belongs to the controller's flight branch (score before
        # truncate); moving rows here would push native flight routes out.
        return None
    forecast = sorted((c for c in rows if c.metadata.get('walk_attack')), key=lambda c: (
        -int(c.metadata.get('walk_attack', {}).get('gain', 0)),
        c.movement_cost_ft, c.candidate_id))
    rest = [c for c in rows if not c.metadata.get('walk_attack')]
    return tuple(c.candidate_id for c in forecast + rest)


def movement_order(context, rows):
    walk = walk_attack_order(context, rows)
    if walk is not None:
        return walk
    # Flight order belongs to the flight branch (score before truncate) on both the
    # default and the CF_COMBAT_AI_SLICES_1_2 path: never replace it with a ranking.
    if any(c.metadata.get('flight_tactics') for c in context.legal_candidates):
        return None
    if not enabled() or context.own_knowledge is None or context.bystander:
        return None
    frame = context.own_knowledge
    features = {c.candidate_id: movement_features(frame, c) for c in rows}
    ranked = sorted(rows, key=lambda c: (-sum(features[c.candidate_id].values()), c.candidate_id))
    # Protect escape, baseline (cheap route), cover and native flight purposes
    # in the first five, then retain ALL other destinations in ranked order.
    prefix = []
    def reserve(candidate):
        if candidate and candidate not in prefix:
            prefix.append(candidate)
    reserve(next((c for c in ranked if features[c.candidate_id].get('escape', 0) > 0), None))
    reserve(min(rows, key=lambda c: (c.movement_cost_ft, c.candidate_id), default=None))
    reserve(next((c for c in ranked if features[c.candidate_id].get('cover', 0) > 0), None))
    reserve(next((c for c in ranked if c.metadata.get('movement_mode') == 'fly'
                  and c.destination.z != frame.position[2]), None))
    for candidate in ranked:
        if len(prefix) >= 5:
            break
        reserve(candidate)
    return tuple(c.candidate_id for c in prefix + [c for c in ranked if c not in prefix])


def movement_value(context, candidate, option_ids):
    forecast = candidate.metadata.get('walk_attack') if candidate.kind == 'MOVE' else None
    components = ()
    if forecast and not context.bystander:
        from .gate4_controller import posture_weights, stress_reason
        weights = posture_weights(context, stress_reason(context))
        components = (ComponentScore(component='walk_attack',
            value=int(forecast['gain']) * weights.get('immediate_effect', 1),
            explanation='This walk brings a stronger attack against a perceived foe into reach this turn. '
                        'Choose and pay for the attack separately after moving.'),)
    if not enabled() or context.own_knowledge is None or context.bystander:
        return components or None
    frame = context.own_knowledge
    if candidate.kind == 'MOVE':
        features = movement_features(frame, candidate)
        explanation = ('Leave the square where an area hurt you. Unseen area boundaries and destination safety remain unknown.'
                       if features.get('escape') else 'Move toward a personally observed creature or observed cover.')
        # Native flight reach/support value is already included by the core.
        value = sum(v for name, v in features.items() if name != 'flight')
        return components + (ComponentScore(component='personal_movement', value=value, explanation=explanation),)
    damage = occupied_harm(frame)
    # Staying value belongs only to ending/holding, not every attack (which may
    # be followed by an escape in this same turn).
    if damage and candidate.kind in ('END_TURN', 'HOLD_POSITION'):
        return (ComponentScore(component='observed_area_stay', value=-min(100, damage * 6),
            explanation='Ending here risks another area hit based on damage you personally suffered.'),)
    return None