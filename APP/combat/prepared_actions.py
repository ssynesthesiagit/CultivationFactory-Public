"""Supplemental catalog actions, among them the Ready action.

Supplemental actions use their own economy through the normal candidate gates.

Ready: the fighter spends its Action, says what it will do (one attack, an ability of its own that costs an Action, a teleport of its
own, or a move up to its Speed) and which moment it waits for (:func:`_moments`: the reaction events the game already announces). It then holds a
condition that carries reaction rows of its own (``data["answers"]``, read by typed_reactions._generic_rows), so when that moment
comes the ordinary reaction question is asked, and "yes" spends its Reaction. An ability is paid for as it is readied, and one that
is no weapon attack is held with Concentration. Not used by the start of its next turn, it is gone. The computer readies its
strongest blow when it does not know where any enemy is (:func:`best_blow`), for the moment one shows itself.
"""
from .state_events import remember_recorded_event

READY = "system:combat.ready"
READIED = "condition:typed.readied"
READY_TEXT = ("Decide now, act later: choose one attack, an ability that costs an Action, a teleport of yours or a move, and what you wait for, such as "
              "an enemy coming within reach or an enemy attacking you. When it happens you are asked, and doing it takes your Reaction. An ability is "
              "paid for now and, unless it is a weapon attack, held with Concentration. If it has not happened by your next turn, it is lost.")
MOMENTS = {"enters_range", "creature_acted", "leaves_reach"}


def additional_sources(engine, actor):
    """The supplemental catalog actions offered beyond the actor's own, once each, in order."""
    from .terrain_patches import offer_clear_action
    from .object_interaction import offer_doors, USE, targets
    from .action_text import _offered as offer_escape
    from .typed_executor import affected_actions
    from .terrain_patches import offer_repair
    from . import blessings, borrowed_abilities, souls
    from .zones import lent_actions
    seen = set(actor.action_ids)
    out = []
    if USE in engine.action_catalog and targets(engine, actor, engine.action_catalog[USE]):
        out.append(USE)
    for source_ids in (souls.offer(engine, actor), offer_clear_action(engine, actor), offer_doors(engine, actor), offer_escape(engine, actor),
                       offer_regain(engine, actor), offer_ready(engine, actor), affected_actions(engine, actor), offer_repair(engine, actor),
                       blessings.offered(engine, actor), borrowed_abilities.offered(engine, actor), lent_actions(engine, actor)):
        for source_id in source_ids or ():
            if source_id not in seen:
                seen.add(source_id)
                out.append(source_id)
    return out


def candidates(engine, actor, *, sources=None, intent=None):
    """Supplemental discovery, optionally restricted to selected source IDs.

    ``intent`` carries an exact-choice query's identity hints through to each
    supplemental action's own generator, so an End Turn (or any other) binding
    query never builds unrelated actions' targets or areas.
    """
    offered = []
    for source_id in additional_sources(engine, actor):
        if sources is not None and source_id not in sources:
            continue
        offered.extend(engine._action_candidates(actor, engine.action_catalog[source_id], intent=intent))
    return offered


def install_ready(engine):
    from .gate2_runtime_models import ActionDefinition
    engine.action_catalog[READY] = ActionDefinition(
        source_definition_id=READY, display_name='Ready', owner_id='*', economy='ACTION', resolution_kind='TYPED', target_kind='SELF', parameters={
            'typed': {'effects': [{'type': 'ready'}], 'numbers': {}, 'riders': []},
            'description': READY_TEXT})


def offer_ready(engine, actor):
    from .needle import answerable
    from .stealth import foes
    from .target_knowledge import located
    return [READY] if answerable(engine, actor) or not any(located(engine, actor, foe) for foe in foes(engine, actor)) else []


def best_blow(engine, actor):
    """What the computer readies against an enemy it cannot find: (key, what it is likely to do, its cost), or None. An attack can still be
    aimed at an unseen enemy that has just struck; nothing it gets back only by a Long Rest waits for a moment that may not come."""
    from .target_knowledge import is_attack
    from .weapon_delivery import ready_weapons
    from .attack_reach import current_reach

    best = None
    for key, (_name, feet, _effect, costs, _ability) in _acts(engine, actor).items():
        forms = ready_weapons(engine, actor).values() if key == 'attack' else [engine.action_catalog[key]] if key in engine.action_catalog else ()
        for action in forms:
            typed = action.parameters.get('typed') or {}
            held = key != 'attack' and not typed.get('weapon')  # with Concentration, which the enemy's blows may break
            if action.target_kind == 'SELF' or held and actor.concentration or 'long' in str(typed.get('use_limit')).lower():
                continue
            damage = (action.parameters.get('expected_damage') or 0) * (.5 if held else 1) * (1 if key == 'attack' or is_attack(action) else .5)
            # A foe showing itself need not come close enough to touch.
            reach = current_reach(engine, actor, action) if key == 'attack' else feet
            damage *= min(1, (reach or 0) / 30)
            if damage > (best[1] if best else 0):
                best = (key, damage, costs)
    return best


def _acts(engine, actor):
    """What the fighter can ready: key -> (name, how far it reaches in feet or None, the effect that does it, its cost, the ability
    it is one way to use)."""
    from .action_legality import action_vetoed
    from .ai_tactics import _own_prerequisites
    from .attack_reach import current_reach
    from .borrowed_abilities import techniques
    from .weapon_delivery import ready_weapons, triggered_melee_weapon

    armed = ready_weapons(engine, actor)
    weapons = list(armed.values()) or [one for one in [triggered_melee_weapon(engine, actor, unarmed=True)] if one]
    acts = {}
    if weapons:
        acts['attack'] = ('One attack', max(current_reach(engine, actor, weapon) for weapon in weapons),
                          {'type': 'granted_weapon_attack', 'at': 'target', 'unarmed': not armed}, (), 'attack')
    acts['move'] = ('Move up to your Speed', None, {'type': 'rider_step', 'distance_ft': 'speed'}, (), 'move')
    hops = [action for action in map(engine.action_catalog.get, actor.action_ids) if action.economy in ('ACTION', 'BONUS_ACTION') and action.target_kind == 'SELF'
            and any(row.get('type') == 'teleport' for row in (action.parameters.get('typed') or {}).get('effects') or ())]
    for action in hops + techniques(engine, actor, {'type': 'cast_technique', 'economies': ['ACTION'], 'any': True}):
        key, typed = action.source_definition_id, action.parameters['typed']
        if not action.parameters.get('targeting_variant_of') and engine._can_pay(actor, action.costs, source_id=key) \
                and _own_prerequisites(engine, actor, action) and not action_vetoed(engine, actor, action):  # it goes off at a creature
            acts[key] = (action.display_name, None if action in hops else action.range_ft or action.reach_ft or (typed.get('area') or {}).get('size_ft'),
                         {'type': 'cast_technique', 'readied': key, 'name': action.display_name}, action.costs,
                         typed.get('option_of') or (action.variant.base_key if action.variant else key))
    return acts


def _moments(engine, actor, feet):
    """What it can wait for: key -> (words, the reaction moment, or each of them). ``feet``: how far the readied act reaches (None: a move or a teleport)."""
    from .typed_reactions import opportunity_reach

    reach = int(opportunity_reach(engine, actor) or 5)
    far = feet if feet and feet > reach else None
    near = {'kind': 'enters_range', 'at_step': True, 'in_sight': True}
    acted = {'kind': 'creature_acted', 'range_ft': feet, 'requires_sight': True}
    at_you = {'kind': 'creature_acted', 'at_owner': True}
    return {'near': (f'an enemy comes within {reach} feet of you', {**near, 'range_ft': reach}),
            **({'close': ('an enemy comes within 30 feet of you', {**near, 'range_ft': 30})} if not feet else {}),
            **({'view': (f'an enemy comes into view, or within {far} feet of you', {**near, 'range_ft': far})} if far else {}),
            'at_you': ('an enemy has attacked you or caught you with an ability (after it hits or misses)', at_you),
            **({'shows': ('an enemy shows itself: it comes into view, or has attacked you', {**near, 'range_ft': feet}, at_you)} if feet else {}),
            'attacks': ('an enemy has attacked anyone', {**acted, 'where': {'weapon': True}}),
            'technique': ('an enemy has used a Technique', {**acted, 'where': {'technique': True}}),
            **({'away': ('an enemy moves out of your reach', {'kind': 'leaves_reach'})} if far or not feet else {})}


def ready(ctx, _row):
    from .needle import answerable
    from .save_context import pick
    from .source_compilation import _traits
    from .typed_executor import run_effects

    engine, actor = ctx.engine, ctx.actor
    acts, ways = _acts(engine, actor), {}
    blow = None if answerable(engine, actor) else best_blow(engine, actor)
    for key, act in acts.items():  # an ability with several uses is one line, and is then asked which
        ways.setdefault(act[4], []).append(key)
    key = pick(engine, actor, 'choice:ready_act', 'Ready', list(ways), subject=actor, optional=False, prompt='What will you do?',
               preferred=blow and [acts[blow[0]][4]],
               labels={one: _name(engine, acts, keys) for one, keys in ways.items()})[0]
    if len(ways[key]) > 1:
        ways = ways[key]
        key = pick(engine, actor, 'choice:ready_way', 'Ready', ways, subject=actor, optional=False, prompt='Which use of it?', preferred=blow and [blow[0]],
                   labels={one: acts[one][0] for one in ways})[0]
    else:
        key = ways[key][0]
    name, feet, effect, costs, _ability = acts[key]
    moments = _moments(engine, actor, feet)
    words, *whens = moments[pick(engine, actor, 'choice:ready_moment', 'Ready', list(moments), subject=actor, optional=False,
                                 preferred=blow and ['shows'], prompt=f'{name}: when will you do it?', labels={one: f'When {row[0]}' for one, row in moments.items()})[0]]
    lasts = 'until_start_of_next_turn'
    if blow:
        effect['at'] = 'target'  # at the enemy that showed itself
    if key in engine.action_catalog:
        weapon = engine.action_catalog[key].parameters['typed'].get('weapon')
        effect['paid'] = not weapon or not any(_traits(engine, actor, 'readied_unpaid'))
        if effect['paid']:
            engine._spend_costs(actor, costs, key)
        if not weapon:
            from .concentration import limit_duration
            engine._start_concentration(actor, READY)
            limit_duration(ctx.__class__(engine, actor, ctx.action, ctx.intent, {**ctx.typed, 'duration': {'kind': lasts}}, [actor], actor), {})
            lasts = 'concentration'
    run_effects(ctx, [{'type': 'condition', 'condition': 'readied', 'applies_to': 'self', 'duration': lasts, 'condition_data': {
        'label': f'Readied: {name}, when {words}', 'answers': [{
            'feature_id': READY, 'block': 'generic', 'name': f'Ready: {name}', 'ask': True, 'costs': [], 'numbers': {}, **moment,
            'effects': [{'type': 'release_ready', 'act': effect}]} for moment in whens]}}])


def _name(engine, acts, keys):
    """The ability these are the uses of, without the words of any one use."""
    first = acts[keys[0]][0]
    option = keys[0] in engine.action_catalog and engine.action_catalog[keys[0]].parameters['typed'].get('option_label')
    return first.removesuffix(f': {option}') if len(keys) > 1 else first


def can_release(engine, actor, foe, row):
    """Whether what the computer readied can be aimed at this enemy now; if not, it keeps waiting."""
    from .effect_kinds import _weapon_targets

    act = row['effects'][0]['act']
    if act.get('at') != 'target':
        return True
    if act['type'] == 'granted_weapon_attack':
        return bool(_weapon_targets(engine, actor, foe, unarmed=act['unarmed']))
    action = engine.action_catalog[act['readied']]
    free = action.model_copy(update={'economy': 'NONE', 'costs': (), 'parameters': {**action.parameters, 'free_primary': True}})
    return any(foe.entity_id in aim.target_ids or aim.destination == foe.position for aim in engine._action_candidates(actor, free))


def release(ctx, row):
    """The moment came and the fighter takes it: what it readied happens, and is no longer held."""
    from .concentration import copies, end_copy
    from .typed_executor import run_effects

    engine, actor = ctx.engine, ctx.actor
    for started in copies(actor, READY):
        end_copy(engine, actor, started, 'RELEASED')
    run_effects(ctx, [row['act'], {'type': 'remove_condition', 'applies_to': 'self', 'condition': 'readied'}])


def on_event(engine, event):
    # Gate 2 passes the exact recorded event here before Gate 4 extension delivery; a
    # damage packet repeats that at its settlement.
    remember_recorded_event(engine, event)
    from .hit_settlement import after_damage
    if event.event_type == 'DAMAGE_COMMITTED':
        after_damage(engine, lambda: on_event(engine, event))


from .history_feed import note

REGAIN = 'system:martial_focus.regain'
FOCUS = 'resource:core.martial_focus'
HELD = 'You already hold Martial Focus.'
NO_POOL = 'You have no Martial Focus to regain.'


def _has_pool(actor) -> bool:
    return actor.resource_maximums.get(FOCUS, 0) > 0


def _below_max(actor) -> bool:
    return actor.resources.get(FOCUS, 0) < actor.resource_maximums.get(FOCUS, 0)


def install_regain(engine):
    from .gate2_runtime_models import ActionDefinition
    # The initial roster during saved-fight reconstruction can differ from the
    # loaded state. Install the definition independently; offer_regain gates actors.
    engine.action_catalog[REGAIN] = ActionDefinition(
        source_definition_id=REGAIN, display_name='Regain Martial Focus', owner_id='*',
        economy='ACTION', resolution_kind='TYPED', target_kind='SELF', parameters={
            'typed': {'effects': [{'type': 'martial_focus_regain'}], 'numbers': {}, 'riders': []},
            'description': 'Spend your Action to regain 1 Martial Focus. You must be below your maximum.'})


def offer_regain(engine, actor):
    if REGAIN not in engine.action_catalog or not actor.active or not _has_pool(actor):
        return []
    return [REGAIN]


def regain_allowed(engine, actor, candidate, action):
    if action is None or action.source_definition_id != REGAIN:
        return None
    return bool(_has_pool(actor) and _below_max(actor))


def regain_refused(engine, actor, candidate, action):
    if action is None or action.source_definition_id != REGAIN:
        return None
    if not _has_pool(actor):
        return NO_POOL
    return None if _below_max(actor) else HELD


def regain_header_refused(engine, actor, action):
    # A compact-menu header is offered before candidate_allowed runs; this source-wide refusal explains it.
    if action is None or action.source_definition_id != REGAIN:
        return None
    if not _has_pool(actor):
        return NO_POOL
    return None if _below_max(actor) else HELD


def regain(ctx, row):
    engine, actor = ctx.engine, ctx.actor
    if not _has_pool(actor) or not _below_max(actor):
        ctx.found_nothing(row, HELD if _has_pool(actor) else NO_POOL)
        return
    before = actor.resources.get(FOCUS, 0)
    engine._gain_resource(actor, FOCUS, 1, ctx.source)
    if actor.resources.get(FOCUS, 0) > before:
        note(engine, ctx.source, actor, f'{actor.display_name} regains 1 Martial Focus.')
