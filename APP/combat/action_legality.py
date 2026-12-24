"""Read-only legality explanations shared by native checks and Table's rider.

Independent queries run the real candidate pipeline on an isolated copy,
including the Gate4 filters. CombatService observes its existing checked pass
and retains transient explanations alongside the candidate cache. Both use the
same context-local observer; diagnostics never change candidate identity.
"""
from contextvars import ContextVar
from contextlib import contextmanager
from copy import deepcopy
from typing import Any
from .read_queries import candidate_pass
from . import action_variants, armour, light_sources, mark_limits, voluntary_movement

_QUERY = ContextVar('action_availability', default=None)


@contextmanager
def observe(engine):
    """Collect refusals during CombatService's existing candidate pass.

    This uses the same observer as an independent query, without replacing any
    engine method or running another candidate pass.
    """
    observations = {source: {} for source in engine.action_catalog}
    token = _QUERY.set(observations)
    try:
        with candidate_pass(engine):
            yield observations
    finally:
        _QUERY.reset(token)


def signature(engine):
    """The fight's own revision and who controls each seat: what the retained answers were worked out from.

    Every change to a fight advances one of these counters (fight_host relies on the same rule).
    """
    state = engine.state
    return (state.state_version, state.event_sequence, state.roll_counter,
            dict(getattr(engine, 'typed_control_modes', {})))


def remember(engine, candidates, observations):
    """Build a read-only diagnostic frame from the checked menu, never fight state."""
    actor_id = engine.state.current_actor_id
    available = {(c.actor_id, c.source_definition_id) for c in candidates}
    target_available = {(c.actor_id, c.source_definition_id, target_id)
                        for c in candidates for target_id in c.target_ids}
    # A discovery header is an offer to inspect an action, exempt from target
    # and plug-in vetoes, so it is not an availability answer. Remember which
    # sources were offered that way: their frame answers must not be reused
    # (_candidates). Every other source in the frame was decided by the same
    # early checks a real pass runs, so its answer stays usable.
    discovery = frozenset(candidate.source_definition_id for candidate in candidates
                          if (candidate.metadata or {}).get('lazy_action'))
    frame = (signature(engine), actor_id,
             {source: _answer(engine, actor_id, source, available, observation)
              for source, observation in observations.items()},
             target_available, observations, discovery)
    engine._cf_availability = frame
    return frame


def explaining():
    """True only while an explanation query runs; refusal text is computed then alone."""
    return _QUERY.get() is not None


def deny(source, code, reason, *, stage=0, details=None):
    """Return the usual empty candidate list, recording only an active query.

    Target alternatives precede final candidate filters. If a candidate reaches
    a later stage, report the first refusal there rather than an earlier rejected
    alternative target. This never changes check order or candidate membership.
    """
    observations = _QUERY.get()
    query = observations.get(source) if observations is not None else None
    if query is not None and stage > query.get('stage', -1):
        query.update(stage=stage, result={'available': False, 'code': code, 'reason': reason})
        if details is not None:
            query['result']['details'] = details
    return []


def action_vetoed(engine, actor, action):
    """Whether an actor-and-ability rule refuses every candidate of this action.

    Only the rules that never read the candidate run here (see the partition in
    ``_candidate_rules``), so the candidate argument is None. A loop over one
    action's candidates asks this once before the loop and passes the answer to
    ``vetoed`` for each candidate, instead of repeating the same checks for
    every target or square.
    """
    return any(rule(engine, actor, None, action) is False for rule in _action_rules())


def vetoed(engine, actor, candidate, action, *, action_blocked=None):
    """Whether an engine rule leaves this candidate out of what the fighter is offered now.

    The rules are asked in their fixed order and stop at the first refusal. No
    candidate rule records a refusal reason (none calls ``deny``, ``plugin_denial``
    or ``cannot_pay``): the caller records it after this returns, so observe()
    reasons are the same either way. Shared by attack_declaration.can_target and
    flight_decision.native_attack_candidates.

    ``action_blocked`` is the ``action_vetoed`` answer a candidate loop computed
    once for this actor and action. True refuses the candidate at once; False
    asks only the candidate-level rules (in their usual relative order); None,
    the default for single-candidate callers, asks every rule as before.
    """
    if action_blocked is True:
        return True
    if action_blocked is False:
        return any(rule(engine, actor, candidate, action) is False
                   for rule in _candidate_only_rules())
    return any(rule(engine, actor, candidate, action) is False for rule in _candidate_rules())


_CANDIDATE_RULES = None
_ACTION_RULES = None
_CANDIDATE_ONLY_RULES = None


def _candidate_rules():
    """The candidate rules, in their fixed order (one list, shared by vetoed/vetoing).

    Built once and bound for the life of the process: the plug-in rule
    functions are fixed at import, so rebuilding the tuple on every call was
    pure waste (7,669 calls per cold menu in the owner's profile).

    The same build partitions the list for ``action_vetoed``: the action-level
    rules are the ones that never read the candidate (actor and ability only),
    and every other rule stays candidate-level because it reads the target,
    the square, the path, the candidate kind or its options. A rule that reads
    the candidate for only some actions stays candidate-level whole.
    """
    global _CANDIDATE_RULES, _ACTION_RULES, _CANDIDATE_ONLY_RULES
    if _CANDIDATE_RULES is not None:
        return _CANDIDATE_RULES
    from . import factory_compiler, granted_movement, object_rules
    from . import alternative_payments, creature_types, event_filters, movement_budget, speech, targeting
    from . import (
        carry, recipients, loadout, prepared_actions, action_text as escape_options,
        critical_attacks as attack_modifiers, effect_cover as docket_walls, ability_checks, attack_reach,
        spatial_areas, posture, action_availability, area_safety, paid_relocation, life_state, relations, mounts,
        objects, effect_choose_from, equipment_properties as ammunition,
    )
    from . import save_adjustments
    from . import typed_executor
    from . import zones
    from . import technique_interception as activation_requirements
    from . import zones as lingering_areas
    from . import turn_uses as once_per_creature
    from . import typed_executor as restraint_riders
    from . import typed_executor as spatial_absence
    from . import terrain_materials
    from . import terrain_patches
    from . import technique_interception
    from . import divisions
    from . import effect_eligibility
    from . import suppression
    from . import item_uses
    from . import penalty_instances
    from . import physiology
    from . import turn_uses
    _CANDIDATE_RULES = (
        action_availability.barred,
        activation_requirements.candidate_ready,
        ammunition.ammunition_choice,
        ammunition.projectiles_payable,
        area_safety.only_where_something_is,
        area_safety.centred_on_remains,
        area_safety.on_own_ground,
        attack_modifiers.enabled_variant,
        attack_modifiers.possessed_setting,
        relations.gate,
        terrain_patches.clear_allowed,
        terrain_materials.source_in_range,
        creature_types.kind_candidate_allowed,
        creature_types.candidate_allowed,
        technique_interception.candidate_alignment,
        dazed_one_action,
        dazed_move_blocked,
        docket_walls.wall_candidates,
        divisions.candidate_allowed,
        effect_eligibility.candidate_allowed,
        effect_eligibility.open_to,
        effect_eligibility.fresh,
        effect_choose_from.offered_when_it_does_something,
        carry.require_free_hands,
        escape_options._allowed,
        turn_uses._offered_while_the_state_lasts,
        granted_movement.visible_destination,
        posture.hide_grapple_without_part,
        item_uses.destroyed_delivery,
        life_state.dead_candidates,
        lingering_areas.offered,
        prepared_actions.regain_allowed,
        mounts.offered,
        event_filters.needs_met,
        mounts.fear_allows_saddle_choice,
        voluntary_movement.gate,
        movement_budget.movement_allowed,
        penalty_instances.supported_targets,
        no_bonus_actions,
        no_attacks,
        no_area_outside,
        summon_requires_command,
        no_dash,
        object_rules.expression_permission,
        objects.candidate_allowed,
        once_per_creature.action_allowed,
        alternative_payments.legacy_option_admission,
        physiology.physiology_candidate_allowed,
        zones.a_line_aimed_at_its_user_own_square,
        zones.only_from_inside,
        light_sources.state_light_allowed,
        attack_reach.offered,
        save_adjustments.repeat_candidate,
        effect_eligibility.offered,
        turn_uses.candidate_allowed,
        restraint_riders.escape_allowed,
        ability_checks.relevant_scene_check,
        ability_checks.active_escape_choice,
        armour.equip_allowed,
        spatial_absence.candidates,
        action_variants.rest_left,
        suppression.barred,
        speech.voiceless,
        mark_limits.needs_enough,
        typed_executor.state_range_candidates,
        spatial_areas.surface_target,
        spatial_areas.moving_surface,
        targeting.mark_target_admission,
        factory_compiler.not_twice_on_one_creature,
        paid_relocation.player_candidate,
        terrain_patches.repair_allowed,
        loadout.offered,
        turn_uses.nick_extra_attack_available,
        targeting.nonally_willing_candidates,
    )
    # Action-level partition (see the docstring above): each rule here takes
    # its answer from the engine, the actor and the action alone, and never
    # reads its candidate argument. Checked rule by rule against the bodies
    # in combat/ (ext/ and the engine modules that now own the folded rules);
    # a rule that reads the candidate for any action (a target, a
    # destination, the candidate kind, a path) is not listed. Each name here
    # is the exact object in _CANDIDATE_RULES above.
    action_level = {
        action_availability.barred,
        activation_requirements.candidate_ready,
        ammunition.ammunition_choice,
        ammunition.projectiles_payable,
        attack_modifiers.enabled_variant,
        attack_modifiers.possessed_setting,
        terrain_materials.source_in_range,
        terrain_patches.clear_allowed,
        technique_interception.candidate_alignment,
        dazed_one_action,
        effect_eligibility.candidate_allowed,
        carry.require_free_hands,
        turn_uses._offered_while_the_state_lasts,
        posture.hide_grapple_without_part,
        item_uses.destroyed_delivery,
        lingering_areas.offered,
        prepared_actions.regain_allowed,
        light_sources.state_light_allowed,
        turn_uses.candidate_allowed,
        restraint_riders.escape_allowed,
        ability_checks.relevant_scene_check,
        ability_checks.active_escape_choice,
        armour.equip_allowed,
        action_variants.rest_left,
        speech.voiceless,
        typed_executor.state_range_candidates,
        terrain_patches.repair_allowed,
        loadout.offered,
        turn_uses.nick_extra_attack_available,
        summon_requires_command,
    }
    _ACTION_RULES = tuple(rule for rule in _CANDIDATE_RULES if rule in action_level)
    _CANDIDATE_ONLY_RULES = tuple(rule for rule in _CANDIDATE_RULES if rule not in action_level)
    return _CANDIDATE_RULES


def _action_rules():
    """The action-level subset of ``_candidate_rules``, in the same relative order."""
    _candidate_rules()
    return _ACTION_RULES


def _candidate_only_rules():
    """The candidate-level subset of ``_candidate_rules``, in the same relative order."""
    _candidate_rules()
    return _CANDIDATE_ONLY_RULES


def vetoing(engine, actor, candidate, action):
    """Sorted qualified names of the candidate rules that refuse this candidate now.

    The diagnostic behind gate4_engine's empty-menu recovery receipt and the
    movement-preview refusal report: same rules, same order of asking, as
    ``vetoed``; only the names of the False answers are kept.
    """
    refused = []
    for rule in _candidate_rules():
        if rule(engine, actor, candidate, action) is False:
            refused.append(f"{rule.__module__}.{rule.__name__}")
    return tuple(sorted(set(refused)))


def plugin_denial(point, engine, actor, action, *args, stage=1):
    """Record the denied permission's plain refusal reason during an explanation query.

    ``point`` names the refused permission (candidate_unavailability or
    recipient_unavailability). Only a refused candidate
    has engine explanations (weapon hands, Martial Focus, a special attack's rest);
    every refusal otherwise records the general reason.
    """
    query = _QUERY.get()
    if query is None or action is None or action.source_definition_id not in query:
        return
    replies = []
    if point == 'candidate_unavailability':
        from .carry import explain_weapon_hands
        from .prepared_actions import regain_refused
        from .action_variants import rest_left_explained
        replies = [reply for reply in (explain_weapon_hands(engine, actor, *args, action),
                                       regain_refused(engine, actor, *args, action),
                                       rest_left_explained(engine, actor, *args, action))
                   if reply is not None]
    for reply in replies:
        if not isinstance(reply, str) or not reply.strip():
            raise ValueError(f'{point} requires a nonempty player-facing string or None')
    deny(action.source_definition_id, point.upper(), replies[0] if replies else
         'This action has no eligible choice under its current restrictions.', stage=stage)


def cannot_pay(engine, actor, source, totals, *, alternatives_checked=False, stage=0):
    observations = _QUERY.get()
    if observations is None or source not in observations:
        return
    from .resource_labels import exhausted_uses_reason, resource_name
    missing = [(rid, int(amount), actor.resources.get(rid, 0)) for rid, amount in totals.items()
               if actor.resources.get(rid, 0) < int(amount)]
    parts = [f'{amount} {resource_name(rid)} (you have {held})' for rid, amount, held in missing]
    uses = any(rid.startswith('resource:uses.') for rid, _, _ in missing)
    reason = 'Requires ' + ', '.join(parts) + ('; no affordable alternative payment is available.'
                                             if alternatives_checked else ' for this action.')
    if uses:
        reason += ' ' + exhausted_uses_reason() + '.'
    deny(source, 'USE_LIMIT' if uses else 'COST', reason,
         stage=stage, details={'costs': [[rid, amount] for rid, amount in totals.items()]})


def query(engine, actor_id, source_id):
    """Return availability of this exact source in the current decision context."""
    return query_many(engine, actor_id, (source_id,))[source_id]


def query_target(engine, actor_id, source_id, target_id):
    """Explain one exact source/target pair using the isolated candidate pipeline."""
    return query_targets(engine, actor_id, ((source_id, target_id),))[(source_id, target_id)]


def available_targets_for_actor(engine, actor_id, source_ids, *, during_attack=False):
    """Return legal (action, target) pairs for a named actor in an isolated view.

    Unlike query/query_targets this answers candidates for an actor who may not
    own the current turn. During an ongoing attack sequence, action economy has
    already been spent to start that sequence; ``during_attack`` restores only
    the action availability needed to evaluate alternative attack targets.
    It uses the same candidate pipeline, clears the live reaction provider, and
    never mutates the caller's fight state.
    """
    sources = tuple(dict.fromkeys(source_ids))
    if not sources:
        return set()
    copied = deepcopy(engine)
    copied._gate4_reaction_provider = None
    if during_attack:
        # A fresh alternative-target enumeration must not inherit the already
        # selected candidate or its bound projectile route from the live strike.
        copied._active_candidate = None
        copied._shot_geometry = None
    actor = copied.state.actors.get(actor_id)
    if actor is None:
        return set()
    copied.state.current_actor_id = actor_id
    if during_attack:
        actor.action_available = True
    try:
        copied.state.current_slot_index = copied.state.initiative_order.index(actor_id)
    except (AttributeError, ValueError):
        return set()
    # This is an action-target query, not a movement menu. Generating moves
    # here can query opportunity permissions, which may themselves need this
    # same answer while an attack is resolving.
    from .lazy_menu import query as lazy_projection
    from .placement_menu import exhaustive
    with candidate_pass(copied), exhaustive(), lazy_projection(False):
        candidates = copied._generate_legal_candidates(sources=frozenset(sources))
    return {(candidate.source_definition_id, target_id)
            for candidate in candidates if candidate.actor_id == actor_id
            and candidate.source_definition_id in sources
            for target_id in (candidate.target_ids or ())}


def _candidates(engine):
    """One real candidate pass for availability, never a discovery header.

    A lazy menu header is an offer to inspect an action, not a legal execution
    candidate (combat/lazy_menu.py): headers are generated before target,
    destination and plug-in vetoes run, and are exempt from them on purpose.
    Asking "can this action be used now?" inside a lazy projection therefore
    counted headers as availability, so every surface that reads the menu
    (engine legality, the sheet's greyed rows, the table's button reasons, the
    planner) could be told a header was usable while its expansion was refused.
    Availability has one source: this pass, with discovery turned off.
    """
    from .lazy_menu import query as lazy_projection
    with lazy_projection(False):
        return engine.legal_candidates()


def query_targets(engine, actor_id, source_target_pairs):
    """Explain exact source/target pairs in one isolated candidate pass."""
    pairs = tuple(dict.fromkeys((source, target) for source, target in source_target_pairs))
    if not pairs:
        return {}
    # Table state has already checked the complete candidate set to build the
    # active menu. Reuse that exact pass for object-target explanations instead
    # of deep-copying the engine and enumerating every ability a second time.
    # The revision rejects this path after any change to the fight;
    # standalone callers retain the isolated fallback below.
    frame = getattr(engine, '_cf_availability', None)
    sources = {source for source, _ in pairs}
    if (frame is not None and frame[1] == actor_id
            and all(source in frame[4] for source in sources)
            and not (sources & frame[5])
            and frame[0] == signature(engine)):
        return _answer_targets(engine, actor_id, pairs, frame[3], frame[4])

    copied = deepcopy(engine)
    # A legality query cannot request a reaction or reuse live provider closures.
    copied._gate4_reaction_provider = None
    observations = {source_id: {} for source_id, _ in pairs}
    token = _QUERY.set(observations)
    try:
        candidates = _candidates(copied)
    finally:
        _QUERY.reset(token)
    available = {(candidate.actor_id, candidate.source_definition_id, target_id)
                 for candidate in candidates for target_id in candidate.target_ids}
    return _answer_targets(copied, actor_id, pairs, available, observations)


def _answer_targets(engine, actor_id, pairs, available, observations):
    """Apply the shared object-target policy to cached or isolated observations."""
    actor = engine.state.actors.get(actor_id)
    from .object_interaction import door_targets
    from .object_interaction import targets as property_targets
    from .object_rules import expression_targets
    from .objects import object_targets
    sources = {source for source, _ in pairs}
    targets_by_source = {}
    for source_id in sources:
        action = engine.action_catalog.get(source_id)
        targets_by_source[source_id] = ({target_id for targets in (
                                             door_targets(engine, actor, action), property_targets(engine, actor, action),
                                             expression_targets(engine, actor, action), object_targets(engine, actor, action))
                                         if targets is not None for target_id in targets}
                                        if actor is not None and action is not None else set())
    source_wide = {}
    # These restrictions are checked before target enumeration and apply to
    # every target. Other observed refusals may belong to only one object.
    for source_id in sources:
        observation = observations.get(source_id, {})
        result = observation.get('result')
        source_wide[source_id] = (observation if result and result.get('code')
                                  in {'ACTION', 'BONUS_ACTION', 'COST', 'USE_LIMIT'} else {})
    answers = {}
    for source_id, target_id in pairs:
        if target_id not in targets_by_source[source_id]:
            answers[(source_id, target_id)] = {'available': False, 'reason': None, 'code': 'NOT_TARGETED'}
            continue
        target_available = ({(actor_id, source_id)} if (actor_id, source_id, target_id) in available else set())
        answers[(source_id, target_id)] = _answer(
            engine, actor_id, source_id, target_available, source_wide[source_id])
    return answers


def query_many(engine, actor_id, source_ids):
    """Answer independent source queries with one isolated candidate pass.

    Shared by the single-source API and Table's button explanations. Each source
    has its own rejection stage and result. No intent or player decision is
    executed. Refusals are reused only when an observed candidate pass has the exact same revision
    and control modes. Other callers still get an isolated fresh pass.
    """
    observations = {source: {} for source in source_ids}
    if not observations:
        return {}
    frame = getattr(engine, '_cf_availability', None)
    if (frame is not None and frame[1] == actor_id
            and all(source in frame[2] for source in observations)
            and not (set(observations) & frame[5])
            and frame[0] == signature(engine)):
        return {source: deepcopy(frame[2][source]) for source in observations}
    copied = deepcopy(engine)
    # A legality query cannot request a reaction or reuse live provider closures.
    copied._gate4_reaction_provider = None
    token = _QUERY.set(observations)
    try:
        candidates = _candidates(copied)
    finally:
        _QUERY.reset(token)
    available = {(c.actor_id, c.source_definition_id) for c in candidates}
    return {source: _answer(copied, actor_id, source, available, observation)
            for source, observation in observations.items()}


def _answer(copied, actor_id, source_id, available, observation):
    if (actor_id, source_id) in available:
        return {'available': True, 'reason': None}
    def no(code, reason):
        return {'available': False, 'code': code, 'reason': reason}
    state = copied.state
    if state.terminal_result is not None:
        return no('FINISHED', 'The fight has ended.')
    actor = state.actors.get(actor_id)
    if actor is None:
        return no('ACTOR', 'This fighter is not in the fight.')
    if state.setup_tasks:
        return no('SETUP', 'Finish the fight setup choices before taking an action.')
    if state.pending_resolution is not None:
        return no('PENDING', 'Finish the current follow-up choice before taking another action.')
    if state.current_actor_id != actor_id:
        return no('TURN', "Wait for this fighter's turn.")
    if not actor.active or actor.life_state in ('DYING', 'STABLE'):
        return no('INACTIVE', 'This fighter cannot act while inactive or dying.')
    from .typed_executor import condition_rules
    if any(row.get('no_actions') for row in condition_rules(actor)):
        return no('NO_ACTIONS', 'A current condition prevents this fighter from taking actions.')
    if 'result' in observation:
        return deepcopy(observation['result'])
    action = copied.action_catalog.get(source_id)
    shared_action = (action is not None and action.owner_id == '*'
                     and source_id.startswith('system:')
                     and (action.parameters or {}).get('player_only') is True)
    if action is None or source_id not in actor.action_ids and not source_id.startswith('system:combat.') and not shared_action:
        return no('NOT_OWNED', 'This fighter does not have this action.')
    distance = range_reason(copied, actor, action)
    if distance is not None:
        return no('TARGET_RANGE', distance)
    return no('NO_CANDIDATE', 'No eligible target or position is currently available for this action.')


def range_reason(engine, actor, action):
    """Plain text when distance is the only blocker, else None.

    Shared by recipient refusals and the fallback. Only creatures the actor
    currently perceives count, so a remembered but unseen foe never shows up.
    The nearest one is measured the way the attack is: its route when it has
    one, otherwise 3D distance including altitude.
    """
    from .attack_reach import maximum, melee
    from .relations import relation, ALLY, ENEMY
    from .shot_geometry import attack_distance
    from .target_knowledge import knowledge
    kind = action.target_kind
    limit = maximum(engine, actor, action)
    if limit is None:
        return None
    if kind == 'CELL' and (action.parameters or {}).get('any_cell'):
        # Any-cell actions use the same grid, distance and sight checks as the
        # candidate builder. Diagnose only visible, clear squares so this stays
        # a distance-only explanation and never infers hidden occupants.
        from .gate2_runtime_models import Position
        from .senses import perceives_cell
        distances = []
        for y in range(engine.grid.height):
            for x in range(engine.grid.width):
                cell = Position(x=x, y=y)
                if (not perceives_cell(engine, actor, cell)
                        or not engine._line_of_sight_actor_to_cell(actor, cell)):
                    continue
                distance = engine._distance_actor_to_cell(actor, cell)
                if distance <= limit:
                    return None
                distances.append(distance)
        if not distances:
            return None
        nearest = min(distances)
        height = f', counting your {actor.position.z * engine.grid.square_size_ft} ft height' if actor.position.z else ''
        return f'Out of range: the nearest square you can see is {nearest} ft away (range {limit} ft){height}.'
    if kind not in {'HOSTILE_ENTITY', 'HOSTILE_ENTITY_OR_SELF', 'ALLY_OR_SELF', 'ANY_CREATURE'}:
        return None
    def wanted(other):
        if other is actor or not other.active:
            return False
        if kind in {'HOSTILE_ENTITY', 'HOSTILE_ENTITY_OR_SELF'}:
            return relation(engine, other, actor) == ENEMY
        if kind == 'ALLY_OR_SELF':
            return relation(engine, other, actor) == ALLY
        return True
    seen = [other for other in engine.state.actors.values()
            if wanted(other) and (known := knowledge(engine, actor, other, action)) is not None
            and known.mode == 'DIRECT']
    if not seen:
        return None
    nearest = min(attack_distance(engine, actor, other) for other in seen)
    if nearest <= limit:
        return None
    height = f', counting your {actor.position.z * engine.grid.square_size_ft} ft height' if actor.position.z else ''
    if melee(action):
        return f'No target within reach ({limit} ft); the nearest is {nearest} ft away{height}.'
    return f'Out of range: the nearest target you know of is {nearest} ft away (range {limit} ft){height}.'


def no_foe_in_range(engine, actor, action):
    """The same answer for an action whose targets are not listed yet: no enemy its user knows of is in range, from any
    place the action may start."""
    from .action_geometry import activate, choices
    from .relations import ENEMY, relation
    from .target_knowledge import knowledge
    from .targeting import in_range
    if action is None or action.target_kind != 'HOSTILE_ENTITY':
        return None
    foes = [(foe, known) for foe in engine.state.actors.values()
            if foe.active and relation(engine, foe, actor) == ENEMY and (known := knowledge(engine, actor, foe, action)) is not None]
    reason = None
    for origin in choices(engine, actor, action) if foes else ():
        with activate(engine, actor, action.source_definition_id, origin, action=action):
            if any(in_range(engine, actor, foe, action, known) for foe, known in foes):
                return None
            reason = reason or range_reason(engine, actor, action)
    return reason

# --- Folded from combat.ext.dazed_restriction, combat.ext.no_bonus_actions and combat.ext.no_dash (ENGINEIN2D).

# Every condition id a printed Daze uses in the game today.
DRUNKEN_DAZED = "condition:typed.drunken_dazed"
PRESSURE_POINT_DAZED = "condition:typed.pp_dazed"
BRUTE_DAZED = "condition:typed.brute_dazed"
IDS = (DRUNKEN_DAZED, PRESSURE_POINT_DAZED, BRUTE_DAZED)


def holds(actor: Any) -> bool:
    """Whether ``actor`` currently bears any printed Daze."""
    return any(row.condition_id in IDS for row in (getattr(actor, "conditions", None) or {}).values())


def _move_or_action_only(engine: Any, actor: Any) -> bool:
    """Whether a borne Daze carries the printed move-or-action restriction.

    Printed Dazes differ: most allow an Action or a Bonus Action, but the
    Brute Daze (Crushing Collision, Bible 12_brute.md:86) allows only Move
    or Action. The condition's own rule row in typed_conditions.json says
    which (``move_or_action_only``), read through the general condition
    reader, so a new printed Daze variant is data, not a new gate.
    """
    from .typed_executor import condition_rules

    return any(rule.get("move_or_action_only") for rule in condition_rules(actor))


def _has_moved(engine: Any, actor: Any) -> bool:
    """Whether the actor has spent any of this turn's movement on a willing move."""
    speed = int(engine._effective_speed(actor))
    return int(getattr(actor, "movement_remaining_ft", speed) or 0) < speed


def dazed_one_action(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    """A Dazed creature may take either an Action or a Bonus Action, not both.

    A move-or-action Daze (see ``_move_or_action_only``) instead allows only
    its Move or its Action: no Bonus Action, and no Action once it has moved.
    """
    from .typed_executor import condition_rules

    dazed = holds(actor)
    if action is None or not dazed and not any(rule.get("one_act") for rule in condition_rules(actor)):  # Creeping Lethargy: that alone
        return None
    economy = str(getattr(getattr(action, "economy", None), "value", getattr(action, "economy", "")) or "")
    if economy.endswith("REACTION"):
        return False if dazed else None
    if _move_or_action_only(engine, actor):
        if economy.endswith("BONUS_ACTION"):
            return False
        if economy.endswith("ACTION") and _has_moved(engine, actor):
            return False
        return None
    if economy.endswith("BONUS_ACTION") and not actor.action_available:
        return False
    if economy.endswith("ACTION") and not economy.endswith("BONUS_ACTION") and not actor.bonus_action_available:
        return False
    return None


def dazed_move_blocked(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    """A move-or-action Dazed creature that has taken its Action cannot also move.

    Dash and Disengage are Actions, and moving on the movement they grant is
    that one Action choice being spent, so those moves stay legal: the
    engine stamps ``dash_used`` / ``disengaged`` on the turn when they resolve
    (gate2_engine).
    """
    kind = str(getattr(getattr(candidate, "kind", None), "value", getattr(candidate, "kind", "")) or "")
    if kind != "MOVE" or not holds(actor) or not _move_or_action_only(engine, actor):
        return None
    flags = getattr(actor, "turn_flags", None) or {}
    if flags.get("dash_used") or flags.get("disengaged"):
        return None
    return False if not actor.action_available else None


def dazed_no_reaction(engine: Any, reactor: Any, other: Any) -> bool | None:
    """A Dazed creature cannot take Reactions."""
    return False if holds(reactor) else None


def no_attacks(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    if action is None or action.target_kind not in ("HOSTILE_ENTITY", "CELL") or not actor.conditions:
        return None
    from .event_filters import suits
    from .typed_executor import condition_rule_instances
    from .weapon_delivery import weapon_identity

    typed = (action.parameters or {}).get("typed") or {}
    rules = [rule for held, rule in condition_rule_instances(actor)  # one tied to a weapon speaks of that weapon only
             if not (held.data or {}).get("weapon") or held.data["weapon"] == weapon_identity(engine, action.source_definition_id, typed, action.parameters)]
    broken = {word for rule in rules for word in rule.get("weapon_loses") or ()} - {"reach"}  # no shot, or no throw, with a broken weapon
    if any(rule.get("no_attacks") and (typed.get("weapon") or rule["no_attacks"] != "weapon") for rule in rules):  # "weapon": only attacks with one are refused
        return False
    if suits(typed, {word for rule in rules for word in rule.get("no_attacks_with") or ()}):  # "cannot use two-handed weapons"
        return False
    return False if broken and int(typed.get("range_ft") or 0) > 5 and suits(typed, broken) else None


def no_area_outside(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    """A creature held so that it reaches nobody (condition rule ``target_within_ft`` 0, Void Prison) strikes no area either."""
    if action is None or not actor.conditions or not (((action.parameters or {}).get("typed") or {}).get("area") or {}).get("size_ft"):
        return None
    from .typed_executor import condition_rules

    return False if any(rule.get("target_within_ft") == 0 for rule in condition_rules(actor)) else None


CONDITION = "condition:typed.no_bonus_actions"


def no_bonus_actions(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    if action is not None and str(action.economy) == "ACTION" and actor.conditions:
        from .typed_executor import condition_rules

        return False if any(rule.get("loses_action") for rule in condition_rules(actor)) else None
    if str(getattr(candidate, "kind", "")) != "BONUS_ACTION" or not actor.conditions:
        return None
    return False if any(row.condition_id == CONDITION for row in actor.conditions.values()) else None


def summon_requires_command(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    """A stat-block attack an improvement lets its creature make only under its owner's command this round
    (the ``summon_requires_command`` parameter combat/summons.py stamps from an attack row's
    ``requires_command``: Animated Shadow's strike is made "on your Bonus Action"). Withheld from the
    menu until the command lands; the creature's other actions keep their own economy."""
    if action is None or not (getattr(action, "parameters", None) or {}).get("summon_requires_command"):
        return None
    record = getattr(actor, "summon", None) or {}
    return None if record.get("commanded") else False


_BARRED = {"system:combat.dash": "no_dash", "system:combat.disengage": "no_disengage"}


def no_dash(engine: Any, actor: Any, candidate: Any, action: Any) -> bool:
    rule_name = _BARRED.get(candidate.source_definition_id)
    typed = (getattr(action, "parameters", None) or {}).get("typed") or {}
    if any(row.get("distance_ft") == "dash_reach" and row.get("applies_to") in (None, "self")
           for row in typed.get("effects") or []):
        rule_name = "no_dash"
    if rule_name is None:
        return True
    from .typed_executor import condition_rules

    return not any(rule.get(rule_name) for rule in condition_rules(actor))
