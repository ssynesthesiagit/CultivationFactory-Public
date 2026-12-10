"""Owner's 2026-10-06 targeting ruling, shared by recipients and attacks.

Sight delegates to target_knowledge/senses (the tabletop fog policy). Effect
paths reuse effect_cover.rays' physical geometry, ignoring visual obscurement.
Candidate generation, attack resolution and area origins use this one policy.
"""
from .gate2_runtime_models import DiceSpec
from functools import lru_cache
import json
from pathlib import Path
from .read_queries import pure


@lru_cache(maxsize=1)
def rules():
    return json.loads((Path(__file__).parent / 'rules' / 'targeting.json').read_text())


POLICY_KEYS = ('concealment_miss_percent', 'total_concealment_miss_percent')
LEGACY_POLICY = {'concealment_miss_percent': 20, 'total_concealment_miss_percent': 50}


def policy(engine):
    """Fight-scoped settings shared by attacks, menus and zone hover cards.

    The creation event binds the configured integers without changing the state
    schema. Saved settings are data, independent of the installed source files.
    Engines without saved history (including portable previews) use rule data.
    """
    bound = None
    for event in reversed(getattr(engine, 'events', ())):
        if event.event_type == 'MATCH_CREATED':
            bound = event.payload.get('targeting_policy')
            break
    return dict(bound if bound is not None else rules())


def remembered_square_label(engine, actor, target):
    """General candidate wording; an optional percentage follows fight policy."""
    percent = policy(engine).get('total_concealment_miss_percent', 0)
    from .attack_modes import presentation_modes
    modes = presentation_modes(engine, actor, target)
    if modes == {'ADVANTAGE', 'DISADVANTAGE'}:
        mode = 'normal roll: your Advantage cancels it'
    elif modes == {'DISADVANTAGE'}:
        mode = 'Disadvantage'
    elif modes == {'ADVANTAGE'}:
        mode = 'Advantage'
    else:
        mode = 'normal roll: no Disadvantage applies'
    label = (f'Attack the square where you last saw {target.display_name} — '
             f'{mode}; a miss if nobody is there')
    if percent > 0:
        label += f'; {percent}% miss chance because you cannot see the target'
    return label


def line_of_effect(engine, actor, *, target=None, destination=None):
    """Any clear footprint ray, including finite-height solid obstacles."""
    from .effect_cover import rays
    starts = engine._effect_volume(actor)
    ends = engine._actor_volume(target) if target is not None else (destination,)
    if target is not None:
        from .shot_geometry import route, valid
        routed = route(engine, actor, target)
        if routed and routed.get('surface_contacts'):
            # The route validator owns declared projectile surface contacts;
            # ordinary routes still require clear sight on every segment.
            return valid(engine, actor, target, routed)
        if routed:
            from .gate2_runtime_models import Position
            path = [Position(**p) for p in routed['path']]
            return all(next(rays(engine, (a,), (b,), purpose='effect'), None) is not None
                       for a, b in zip(path, path[1:]))
    return next(rays(engine, starts, ends, purpose='effect'), None) is not None


def directional_area_aim(action):
    """Whether a cell selects only the direction of a self-originating area.

    A self-originating line or cone uses its aim cell only to choose a direction;
    the effect itself propagates from the actor and area geometry clips it at
    solid obstacles. A placed line or cone starts at the selected cell, so that
    cell is an actual origin. Explicit typed sight requirements still apply.
    """
    parameters = action.parameters or {}
    typed = parameters.get('typed') or {}
    area = typed.get('area') or {}
    return (area.get('shape') in {'line', 'cone'} and not area.get('placed')
            and typed.get('requires_seen_origin') is not True
            and not typed.get('requires_seen_target')
            and not parameters.get('requires_seen_target'))


def aim_requires_line_of_effect(action):
    """Whether choosing a cell requires a clear effect path to that cell."""
    return not directional_area_aim(action)


def activation_geometry(engine, actor, target, action, *, destination=None):
    """Optional pre-attack movement geometry; knowledge/relations remain native.

    The provider (move_attack) must prove a legal route and an attack from the SAME reachable
    square, with real reach and line of effect. ``destination`` is the known
    square of a remembered target, so no provider reads a hidden creature's
    current position. None preserves ordinary geometry.
    This query is not consulted by actual attack resolution.
    """
    from .ext.move_attack import activation_geometry as move_attack_geometry
    reply = move_attack_geometry(engine, actor, target, action, destination=destination)
    if reply is not None and type(reply) is not bool:
        raise ValueError("activation_target_geometry must return bool or None")
    return reply


@pure
def reason(engine, actor, target, action):
    """Pure recipient denial; self and area recipients are unaffected."""
    from .target_knowledge import perceives_target, is_attack, knowledge, sight_bypassed
    if target is actor or action.target_kind in {'SELF', 'SELF_OR_CELL', 'CELL'}:
        return None
    bypassed = sight_bypassed(engine, actor, target, action, include_hooks=False)
    if not is_attack(action) and not bypassed and not perceives_target(engine, actor, target, action):
        return "Can't target: no line of sight."
    known = knowledge(engine, actor, target, action)
    if known is None:
        return "Can't target: no line of sight or known square to attack."
    clear = activation_geometry(engine, actor, target, action,
                                destination=known.position if known.mode == 'LAST_OBSERVED' else None)
    if clear is False:
        return "Can't target: no legal move within this ability's movement brings the target within attack reach and line of effect."
    if clear is None and not bypassed:
        clear = (line_of_effect(engine, actor, destination=known.position) if known.mode == 'LAST_OBSERVED'
                 else line_of_effect(engine, actor, target=target))
    if clear is False:
        return "Can't target: no line of effect; a solid obstacle blocks the path."
    return None


@pure
def in_range(engine, actor, target, action, known=None):
    """Recipient and portable range queries measure a remembered aim, never hidden movement."""
    from .target_knowledge import knowledge
    from .attack_reach import maximum
    known = known or knowledge(engine, actor, target, action)
    if known is None:
        return False
    if known.mode == 'LAST_OBSERVED':
        approach = activation_geometry(engine, actor, target, action, destination=known.position)
        if approach is not None:
            return approach
        limit = maximum(engine, actor, action)
        return limit is None or engine._effect_distance_to_cell(actor, known.position) <= limit
    approach = activation_geometry(engine, actor, target, action)
    return approach if approach is not None else engine._target_in_range(actor, target, action)


def required_mark(action):
    import re

    from .ext.ability_source import mechanic_of
    parameters = getattr(action, 'parameters', None) or {}
    typed = parameters.get('typed') or {}
    if typed.get('target_requires_mark'):
        return str(typed['target_requires_mark'])
    if parameters.get('target_requires_condition'):
        return None  # Explicit reviewed eligibility already has the engine's gate.
    source = mechanic_of(action)
    if not source:
        return None
    from .rule_help import printed_rule_text

    match = re.search(r'^Target:\s*One creature(?: within range)? (?:bearing|with) your ([^\n.]+)\.?\s*$',
                      printed_rule_text(source), re.MULTILINE | re.IGNORECASE)
    if not match:
        match = re.search(r'^Choose one creature carrying your ([^\n.]+)\.',
                          printed_rule_text(source), re.MULTILINE | re.IGNORECASE)
    if not match:
        return None
    names = [name.strip().rstrip('.') for name in match.group(1).split(' or ')]
    # Preserve the original named-Mark grammar, also accepting named Trace and
    # Radiance's two printed mark names; never interpret arbitrary target prose.
    if not all(re.fullmatch(r'(?:[\w -]+ (?:Mark|Trace|Imprint)|Glow|Dawnmark)', name, re.I) for name in names):
        return None
    return names[0] if len(names) == 1 else names


def mark_target_contract(action, info):
    import copy

    mark = required_mark(action)
    if not mark or isinstance(mark, list) or (action.parameters or {}).get('target_requires_condition'):
        return None
    from .typed_executor import mark_condition_id

    parameters = copy.deepcopy(action.parameters)
    parameters['typed']['target_requires_mark'] = mark
    parameters['target_requires_condition'] = mark_condition_id(mark, action.owner_id)
    return action.model_copy(update={'parameters': parameters})


def mark_target_admission(engine, actor, candidate, action):
    if (getattr(action, 'parameters', None) or {}).get('target_requires_condition'):
        return None  # Preserve the existing reviewed engine contract.
    mark = required_mark(action)
    if not mark:
        return None
    from .typed_executor import bears_mark

    subjects = [engine.state.actors.get(t) for t in candidate.target_ids]
    names = mark if isinstance(mark, list) else [mark]
    if not subjects or any(t is None or not any(bears_mark(t, actor.entity_id, name) for name in names) for t in subjects):
        return False
    return None


def record_targeting_policy(engine):
    for event in engine.events:
        if event.event_type == 'MATCH_CREATED':
            from .knowledge_policy import KEY, VERSION
            event.payload[KEY] = VERSION
            event.payload['targeting_policy'] = {key: rules().get(key, 0) for key in POLICY_KEYS}
            return


def concealment_percent(engine, actor, target):
    """Optional fight-bound visual concealment check; absent/zero is inert."""
    from .target_knowledge import can_see
    from . import senses, zones
    configured = policy(engine)
    if not any(configured.get(key, 0) for key in POLICY_KEYS):
        return 0
    if not can_see(engine, actor, target):
        return configured.get('total_concealment_miss_percent', 0)
    if senses.perceives_without_sight(engine, actor, target):
        return 0
    for zone in concealment_zones(engine):
        profile = zone.trigger_profile
        lightly_obscured = (profile.get('lightly_obscured') is True or profile.get('obscured') == 'light'
                            or (profile.get('visual') or {}).get('light') == 'dim')
        if lightly_obscured and zones._inside(engine, target, zone):
            return configured.get('concealment_miss_percent', 0)
        if (actor.entity_id in profile.get('lightly_obscured_viewer_ids', ())
                and zones._inside(engine, target, zone)):
            return configured.get('concealment_miss_percent', 0)
        # Smoke's chosen allies see its heavy veil as lightly obscured.
        if profile.get('obscured') == 'heavy' and profile.get('team_sees') and zones._inside(engine, target, zone):
            owner = engine.state.actors.get(zone.owner_id)
            if owner is not None and owner.team_id == actor.team_id and actor.entity_id != owner.entity_id:
                return configured.get('concealment_miss_percent', 0)
    return 0


def concealment_zones(engine):
    """Active stored, map and hook zones, regardless of their producer's kind.

    Only attack resolution calls this query; it adds no table-refresh work.
    Deduplicate typed stored zones already included by the shared zone query.
    """
    from . import zones
    represented = {zone.zone_id: zone for zone in zones.typed_zones(engine)}
    represented.update((zone.zone_id, zone) for zone in engine.state.zones.values() if zone.active)
    return represented.values()


def concealment_missed(engine, actor, target, source, index=1):
    """One evented percentile roll per attack attempt, before its d20 roll."""
    percent = concealment_percent(engine, actor, target)
    if not percent:
        return False
    roll = engine.roller.roll(DiceSpec(count=1, sides=100, modifier=0),
                              actor_id=actor.entity_id, reason='CONCEALMENT_MISS_CHANCE')
    engine._record_roll(roll)
    missed = roll.total <= percent
    from .target_knowledge import can_see
    engine._append_event('PASSIVE_TRIGGERED', source, actor_id=actor.entity_id,
        target_ids=(target.entity_id,), payload={'roll_id': roll.roll_id, 'attack_index': index,
        'miss_chance_percent': percent, 'missed': missed,
        'log': f'{actor.display_name} attacks {target.display_name} with {percent}% miss chance '
               f'because the target is {"unseen" if not can_see(engine, actor, target) else "partly obscured"}: '
               f'rolled {roll.total} out of 100; ' + ('the attack misses before the attack roll.' if missed else 'make the attack roll.')})
    return missed


def attack_line_of_effect(engine, actor, target, source):
    """Area attacks need effect to their origin; area selection clips propagation.

    Creature attacks use the defender ray. CELL Aspects use the chosen cell;
    self emanations and directional areas originate at the acting source.
    """
    action = engine.action_catalog.get(source)
    if action is not None and action.target_kind in {'SELF', 'SELF_OR_CELL', 'CELL'}:
        area = (action.parameters.get('typed') or {}).get('area') or {}
        if area.get('size_ft') or action.radius_ft is not None:
            from .action_geometry import point
            candidate = getattr(engine, '_active_candidate', None)
            origin = point(engine, actor)
            if (area.get('shape', 'sphere') not in {'line', 'cone', 'wall'}
                    and candidate is not None and candidate.actor_id == actor.entity_id
                    and candidate.source_definition_id == source and candidate.destination is not None):
                origin = candidate.destination
            return line_of_effect(engine, actor, destination=origin)
    return line_of_effect(engine, actor, target=target)


def attack_missed(engine, actor, target, source, index=1, *, spec=None):
    """Native and portable final targeting checkpoint; no d20 on failure.

    An optional transient spec['before_attack_d20'] callback receives
    (engine, actor, target, spec) only after all targeting checks pass. It may
    shape that upcoming roll or pause for consent; absent callbacks are inert.
    This seam is shared by every typed attack, never persisted in fight state.
    """
    from .target_knowledge import location_missed
    if location_missed(engine, actor, target, source, index):
        return True
    if not attack_line_of_effect(engine, actor, target, source):
        engine._append_event('PASSIVE_TRIGGERED', source, actor_id=actor.entity_id,
            payload={'log': 'The attack misses: a solid obstacle blocks line of effect.'})
        return True
    missed = concealment_missed(engine, actor, target, source, index)
    if missed and spec is not None:
        spec['concealment_missed'] = True  # An actual miss, with no attack d20.
    if not missed and spec is not None and spec.get('before_attack_d20'):
        spec['before_attack_d20'](engine, actor, target, spec)
    return missed
