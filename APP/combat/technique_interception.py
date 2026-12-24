"""The activation frame shared by native and typed actions.

The frame lives only for this activation, never in catalogs. No engine
pre-payment admission or declaration provider remains (STRIPALL), so it carries
the accepted action unchanged and no damage/forced-movement limits.
"""
from contextlib import contextmanager, nullcontext


class InterceptionError(ValueError):
    """A declaration error must roll back, even inside generic reaction adapters."""


@contextmanager
def activation(engine, user, action, candidate, intent, *, caller_pays=False, relocation_continuation=False,
               settle_on_exit=True, response=None):
    from .paid_relocation import activation as relocation_activation

    # Ordinary declarations belong to the accepted foreground activation.
    # A separately accepted reaction owns its payments, effects and late falls.
    # A declared free follow-up to the current named ability is still part of
    # that ability, including interception choices and any additional payment.
    ownership = relocation_activation(engine, user, action.source_definition_id,
                                      independent=candidate.kind.value == 'REACTION',
                                      continuation=relocation_continuation)
    if response is None:
        response = candidate.kind.value == "REACTION"
    response_scope = (engine._response_consequence(user, action.source_definition_id, "accepted reaction")
                      if response else nullcontext())
    with response_scope, ownership:
        old = getattr(engine, '_interception_frame', None)
        # No engine admission or declaration provider remains (STRIPALL): the
        # activation is never canceled, rewritten or limited before payment.
        engine._interception_frame = {'actor_id': user.entity_id, 'source_id': action.source_definition_id,
                                     'action': action}
        try:
            yield action, candidate, False
            if settle_on_exit:
                from .paid_relocation import settle_activation
                settle_activation(engine, action.source_definition_id, intent)
        finally:
            engine._interception_frame = old


def frame(engine, actor_id, source):
    """Public declaration context for this actor/source's active resolution.

    Includes the actual ActionDefinition, even for a reaction not in the sealed
    catalog. Native child attacks can use it for display/decision provenance.
    The activation restores its parent on exit or pause; nothing is persisted.
    """
    row = getattr(engine, '_interception_frame', None)
    return row if row and row['actor_id'] == actor_id and row['source_id'] == source else {}


def damage_amount(engine, actor_id, source, roll_id, amount):
    """What a damage roll comes to after the responses that weakened this use: "halve" every roll, "cut" the first."""
    actor = engine.state.actors.get(actor_id)
    for held in actor.conditions.values() if actor is not None else ():
        if held.condition_id != CONDITION or held.data.get('source') != source \
                or held.data.get('intent_id') != getattr(getattr(engine, '_active_intent', None), 'intent_id', None):
            continue
        if held.data.get('halve'):
            amount //= 2
        if held.data.get('cut') and held.data.setdefault('cut_roll', roll_id) == roll_id:
            amount = max(0, amount - held.data['cut'])
    return amount


def movement_distance(engine, actor_id, source, recipient_id, distance):
    """Remaining movement budget for this activation and recipient (query only)."""
    row = frame(engine, actor_id, source)
    if 'movement_cap_ft' not in row:
        return distance
    used = row.get('movement_used_ft', {}).get(recipient_id, 0)
    return min(distance, max(0, row['movement_cap_ft'] - used))


def movement_committed(engine, actor_id, source, recipient_id, distance):
    """Account only movement actually committed or granted; never saved state."""
    row = frame(engine, actor_id, source)
    if 'movement_cap_ft' in row:
        used = row.setdefault('movement_used_ft', {})
        used[recipient_id] = used.get(recipient_id, 0) + distance


def forced_distance(engine, actor_id, source, distance, recipient_id=None):
    limited = min(distance, frame(engine, actor_id, source).get('forced_cap_ft', distance))
    return movement_distance(engine, actor_id, source, recipient_id or actor_id, limited)




def alignment_admitted(engine, actor, typed):
    # No native restriction, no extra source lookup or eligibility work on the
    # hot menu/AI path. Only this explicit producer writes the canonical row.
    if not any(c.condition_id == "condition:typed.cultivation_limit" for c in actor.conditions.values()):
        return None
    from .cultivation_access import alignment_available
    from .technique_alignment import eligible
    from .typed_numbers import authority_mechanics
    source = authority_mechanics().get(typed.get("source") or typed.get("feature_id")) or {}
    profile = {"aspect": source.get("aspect_id"), "tags": source.get("tags") or [],
               "elemental_alignments": source.get("elemental_alignments") or [], **typed}
    options = eligible(profile)
    if options and not any(alignment_available(engine, actor, element) for element in options):
        return False
    return None


def candidate_alignment(engine, actor, candidate, action):
    return alignment_admitted(engine, actor, (getattr(action, "parameters", None) or {}).get("typed") or {})


def reaction_alignment(engine, actor, row):
    return alignment_admitted(engine, actor, row)


def apply_limit(ctx, row):
    from .typed_executor import effect_subjects, effect_expiry
    from .technique_alignment import ELEMENTS
    rule = {}
    if "cl_cap" in row:
        if type(row["cl_cap"]) is not int or not 0 <= row["cl_cap"] <= 20:
            raise ValueError("An effective cultivation level must be an integer from 0 to 20")
        rule["cultivation_cl_cap"] = row["cl_cap"]
    if "element" in row:
        if row["element"] not in ELEMENTS:
            raise ValueError("An elemental suppression needs a printed element")
        rule["suppressed_element"] = row["element"]
    if not rule or not row.get("duration") and not row.get("expires_on"):
        raise ValueError("A cultivation restriction needs an explicit limit and duration")
    label = (f"Cultivation limited to level {row['cl_cap']}" if "cl_cap" in row
             else f"{row['element'].title()} techniques suppressed")
    for target in effect_subjects(ctx, row, harmful=True):
        ctx.engine._apply_condition(target, "condition:typed.cultivation_limit", ctx.source, ctx.actor.entity_id,
            expires_on=effect_expiry(ctx, row, target, condition=True),
            data={"rule": rule, "source_cl": int(ctx.numbers.get("cl") or 0), "label": label})


# Pre-spend dependencies for owned actions and generic reactions.
#
# Compiled typed metadata may supply requires_compiled_actions: exact
# action IDs that must exist in this actor's action_ids and the action catalogue.
# It may also supply min_cl: a printed "Prerequisite: CL N+" construction gate,
# read against the actor's own compiled Cultivation Level (typed numbers.cl,
# baked when the character was compiled).
# Reaction activation.requires_any_state lists alternative condition names (matched by
# condition_requirements) or "falling" (the native falling.required predicate).
# compile_reaction carries the list into the row; row_allowed checks it before
# consent, rolls or payment. Missing metadata is inert.
#
# Candidate regeneration and reaction admission check before any payment. A generic
# reaction row carries the same gate on row_allowed, the path _can_trigger consults for
# every generic row, so a plug-in that admits its own row without _subject_ok reads it too
# (Thousand-Grain Grip answering the escape check). This is not a substitute implementation
# for a missing action (for example Tumble). Absent metadata leaves older fights and
# unrelated characters unchanged.
def min_cl_ready(actor, row, *, engine=None):
    """"Prerequisite: CL N+" on its own: False below the printed gate, else None (no opinion)."""
    min_cl = row.get('min_cl')
    if min_cl is None:
        return None
    cl = int((row.get('numbers') or {}).get('cl') or 1)
    if engine is not None:
        from .cultivation_access import effective_cl
        cl = effective_cl(engine, actor, cl)
    if cl < int(min_cl):
        return False  # this character is below the printed gate.
    return None


def dependencies_ready(engine, actor, row):
    """Pure readiness shared by primary and reaction admission."""
    below_gate = min_cl_ready(actor, row, engine=engine)
    if below_gate is False:
        return below_gate
    required = row.get('requires_compiled_actions')
    if required is None:
        return None
    owned = set(engine.actor_templates[actor.entity_id].action_ids)
    if not isinstance(required, list) or not required or any(
            not isinstance(source, str) or source not in owned or source not in engine.action_catalog
            for source in required):
        return False
    return None


def candidate_ready(engine, actor, candidate, action):
    return dependencies_ready(engine, actor, (getattr(action, 'parameters', None) or {}).get('typed') or {})


def reaction_ready(engine, actor, subject, row):
    return dependencies_ready(engine, actor, row)


def compile_state_requirement(row, info):
    states = ((info.get('mechanic') or {}).get('activation') or {}).get('requires_any_state')
    return {**row, 'requires_any_state': list(states)} if states is not None else None


def state_requirement_ready(engine, actor, row):
    """A typed OR of the actor's conditions and native falling state; absent is inert."""
    states = row.get('requires_any_state')
    if states is None:
        return None
    from .condition_requirements import condition_present
    from .falling import required

    return None if any(required(engine, actor) if state == 'falling' else condition_present(actor, state)
                       for state in states) else False


def generic_row_below_printed_gate(engine, actor, row):
    """The printed CL gate on a generic reaction row, on the admission path every generic row takes.

    ``_can_trigger`` consults row_allowed for every generic row (combat/typed_reactions.py), so a
    plug-in that admits its own row through _can_trigger instead of _subject_ok still reads the
    gate: Thousand-Grain Grip, which offers the burier's compiled "moved" row on its Action
    escape check (combat/ext/sand_burial.py _offer_grip). Absent min_cl, inert.
    """
    if min_cl_ready(actor, row, engine=engine) is False:
        return False
    return state_requirement_ready(engine, actor, row)


# Opt-in cancel/roll modes bound to the exact pending typed activation.
#
# Cancellation uses the executor's existing paid-counter protocol. Roll policies
# are evented conditions keyed by the triggering intent and action; unrelated
# attacks, reaction saves, and subsequent uses never borrow them. Completion
# removes the exact instance; an interrupted activation's fallback current-turn
# expiry is native. Historical rows without this effect remain inert.
from typing import Any

CONDITION = 'condition:typed.pending_technique_modes'


def apply(ctx: Any, row: dict) -> None:
    engine = ctx.engine
    pending = getattr(engine, '_typed_pending_technique', None) or {}
    target = ctx.target
    intent = getattr(engine, '_active_intent', None)
    source = getattr(engine, '_active_action_source_id', None)
    if row.get('shelters'):  # the creature aimed at is one the technique's save is asked of
        user = engine.state.actors.get(pending.get('actor', ''))
        if user is not None and intent is not None and source:
            engine._apply_condition(user, CONDITION, ctx.source, ctx.actor.entity_id, expires_on='END_OF_CURRENT_TURN',
                data={'intent_id': intent.intent_id, 'source': source, 'save_mode': row['save_mode'], 'saver': target.entity_id,
                      'label': f'{ctx.action.display_name}: {target.display_name} is sheltered from this technique'})
        return
    from .typed_executor import _effect_dice, _roll

    answered = pending.get('actor') or (getattr(engine, '_typed_pending_attack', None) or {}).get('attacker')
    if target is None or answered != target.entity_id or intent is None or not source:
        if target is not None and row.get('otherwise'):  # nothing pending: no d20 Test to hinder
            from .typed_executor import run_effects
            run_effects(ctx, [dict(r) for r in row['otherwise']])
        return
    if row.get('cancel'):
        if row.get('refund'):  # "abandon ... before paying its cost": what was paid comes back
            give_back(ctx)
        engine._typed_countered = True
        return
    if row.get('less'):  # the technique's first damage or healing roll is this much lower
        from .typed_executor import _roll
        frame(engine, target.entity_id, source)['damage_roll_reduction'] = _roll(ctx, ctx.dice(row['less']), 'WEAKEN')
    engine._apply_condition(target, CONDITION, ctx.source, ctx.actor.entity_id,
        expires_on='END_OF_CURRENT_TURN', data={'intent_id': intent.intent_id,
            'source': source, 'attack_mode': row.get('attack_mode'), 'save_mode': row.get('save_mode'),
            'saver': ctx.actor.entity_id if row.get('own_save') else None, 'after': row.get('after'), 'otherwise': row.get('otherwise'), 'numbers': dict(ctx.numbers),
            'halve': row.get('halve'), 'cut': _roll(ctx, ctx.dice(_effect_dice(ctx, row), formula=row.get('formula')), 'REDUCTION') if row.get('dice') else 0,
            'label': f'{ctx.action.display_name}: ' + ('its damage is halved' if row.get('halve') else 'its damage is reduced' if row.get('dice')
                                                       else 'this technique has Disadvantage on attacks; its targets have Advantage on saves')})


def lessen(ctx: Any, row: dict) -> None:
    """The technique being answered arrives incomplete: without conditions (``no_conditions``) or damage (``no_damage``), for no more than a round
    (``one_round``), easier to resist (``save_mode``), without its effects of these kinds (``without``; ``brief``: only those that
    last no longer than a round), with half their feet (``half_feet``), past the creature
    that this row chose (``spares``), not at all when it reaches farther than its range less ``shorter_ft``, over half its area (``half_area``),
    or only at the start of its user's next turn (``delay``; "turn": once the current turn is over)."""
    if row.get('save_mode'):
        apply(ctx, {'save_mode': row['save_mode']})
    flight = ctx.engine._typed_pending_technique['context']
    if row.get('spares'):
        flight.targets[:] = [t for t in flight.targets if t is not ctx.target]
        return
    if row.get('shorter_ft') or row.get('half_area') or row.get('delay'):
        _reshape(ctx.engine, flight, row)
        return
    incoming = flight.typed
    incoming['effects'] = lessened(incoming.get('effects') or [], row)
    if row.get('one_round'):
        incoming.update(_brief(incoming))


DELAYED = 'condition:typed.delayed_technique'


def _reshape(engine: Any, flight: Any, row: dict) -> None:
    from .action_geometry import point
    from .typed_executor import in_area

    user, typed = flight.actor, flight.typed
    start = point(engine, user)
    aim = getattr(flight.intent, 'destination', None) or flight.damage_cache.get('_checkpoint_aim')
    if row.get('delay'):
        when, words = ('END_OF_CURRENT_TURN', 'when this turn ends') if row['delay'] == 'turn' else ('START_OF_SOURCE_NEXT_TURN', 'at the start of its next turn')
        engine._apply_condition(user, DELAYED, flight.source, user.entity_id, expires_on=when, unavoidable=True,
                                data={'label': f'{flight.action.display_name} takes effect {words}', 'on_expire': typed.get('effects'),
                                      'technique': typed, 'targets': [t.entity_id for t in flight.targets if t is not None],
                                      'intent': flight.intent.model_dump(mode='json')})
        engine._typed_countered = True
    elif row.get('shorter_ft'):
        feet = int(typed.get('range_ft') or flight.action.range_ft or 0) - row['shorter_ft']
        flight.targets[:] = [t for t in flight.targets if t is user or engine._distance_actor_to_actor(user, t) <= feet]
        engine._typed_countered = bool(aim and engine.grid.distance_ft(start, aim) > feet) or not flight.targets and not aim
    elif (typed.get('area') or {}).get('size_ft'):
        typed['area'] = {**typed['area'], 'size_ft': max(5, int(typed['area']['size_ft']) // 2)}
        typed['effects'] = _half_areas(typed.get('effects') or [])
        if typed.get('zone_spec'):
            typed['zone_spec'] = {**typed['zone_spec'], 'size_ft': max(5, int(typed['zone_spec'].get('size_ft') or 5) // 2)}
        flight.targets[:] = [t for t in flight.targets if in_area(engine, start, aim or start, t.position, typed['area'])]


def _half_areas(effects: list) -> list:
    return [{**effect, 'distance_ft': int(effect['distance_ft']) // 2} if effect.get('type') == 'zone' and effect.get('distance_ft') else effect
            for effect in effects]


def resume(engine: Any, user: Any, held: Any) -> None:
    """A delayed technique takes effect now, on whoever it was aimed at and still stands."""
    from .gate2_runtime_models import ActionIntent
    from .typed_executor import Context, run_effects

    typed = held.data['technique']
    targets = [engine.state.actors[key] for key in held.data['targets'] if engine.state.actors[key].active]
    if targets or not held.data['targets']:
        run_effects(Context(engine, user, engine.action_catalog[held.source_definition_id], ActionIntent(**held.data['intent']), typed,
                            targets, targets[0] if targets else None, {}), typed.get('effects') or [])


def give_back(ctx: Any) -> None:
    """What the technique being answered cost is returned, never more than was paid."""
    from .technique_costs import refund

    action = ctx.engine._typed_pending_technique['context'].action
    for resource, amount in action.costs:
        refund(ctx.engine, ctx.target, action.source_definition_id, action.costs, resource, int(amount), ctx.source)


ONE_ROUND = {'kind': 'rounds', 'amount': 1, 'concentration': False}


def lasts(duration: Any) -> bool:
    """Whether a duration, as an ability or one of its effects states it, is longer than a round."""
    from .typed_executor import duration_round_count

    held = duration if isinstance(duration, dict) else {'kind': duration}
    return bool(held.get('concentration')) or held.get('kind') in ('concentration', 'scene', 'until_removed') \
        or (duration_round_count(str(held.get('kind')), held.get('amount')) or 0) > 1


def _brief(held: dict) -> dict:
    """The durations of an ability or effect, and of the area it makes, cut to a round."""
    made = {'duration': dict(ONE_ROUND)} if lasts(held.get('duration')) else {}
    if held.get('zone_spec'):
        made['zone_spec'] = {**held['zone_spec'], **_brief(held['zone_spec'])}
    return made


def lessened(effects: list, row: dict) -> list:
    """A copy of the technique's effects as they arrive: without what they would hinder a creature with (``no_conditions``),
    or with nothing that outlasts a round (``one_round``)."""
    from .typed_executor import HINDRANCES

    made = []
    for effect in effects:
        if not isinstance(effect, dict):
            made.append(effect)
            continue
        if row.get('no_damage') and effect.get('type') in ('damage', 'extra_damage'):
            continue
        if row.get('no_conditions') and effect.get('type') in HINDRANCES and effect.get('applies_to') != 'self':
            continue
        if effect.get('type') in row.get('without', ()) and not (row.get('brief') and lasts(effect.get('duration'))):
            continue
        effect = {name: lessened(value, row) if isinstance(value, list) else value for name, value in effect.items()}
        if effect.get('type') in row.get('half_feet', ()):
            effect['distance_ft'] = int(effect['distance_ft']) // 2
        if row.get('one_round'):
            effect.update(_brief(effect))
            if effect.get('expires_on') in ('CONCENTRATION_END', 'END_OF_SCENE', 'UNTIL_REMOVED'):
                effect = {**effect, 'expires_on': None, 'duration': dict(ONE_ROUND)}
        made.append(effect)
    return made


def policies(ctx: Any):
    return [c for c in ctx.actor.conditions.values() if c.condition_id == CONDITION
            and c.data.get('intent_id') == getattr(ctx.intent, 'intent_id', None)
            and c.data.get('source') == ctx.source]


def attack_mode(ctx: Any, target: Any) -> str | None:
    for c in policies(ctx):
        if c.data.get('attack_mode'):
            c.data['used'] = True  # the technique did roll an attack
            return c.data['attack_mode']
    return None


def save_mode(ctx: Any, subject: Any, ability: str, named: Any) -> dict | None:
    modes = [c.data['save_mode'] for c in policies(ctx) if c.data.get('save_mode')
             and c.data.get('saver') in (None, subject.entity_id)]
    if 'SUCCESS' in modes:  # "one ally passes": the outcome is settled whatever the die says
        ctx.engine._typed_roll_outcome = {**(getattr(ctx.engine, '_typed_roll_outcome', None) or {}), subject.entity_id: 'success'}
        modes.remove('SUCCESS')
    return {'modes': modes} if modes else None


def finished(ctx: Any) -> None:
    from .condition_requirements import remove_instance
    from .typed_executor import run_effects
    from .typed_reactions import generic_reaction_context
    for c in policies(ctx):
        # "resolve it normally, then ..." runs the after rows; a technique that never rolled
        # its d20 Test also runs the otherwise rows (no Reactions).
        after = list(c.data.get('after') or []) + ([] if c.data.get('used') else list(c.data.get('otherwise') or []))
        if not after:
            remove_instance(ctx.engine, ctx.actor, c.instance_id, ctx.source)
            continue
        # Mirror effect_kinds.finish, the proven deferred-row runner: the policy instance
        # comes off first, inside the same response-consequence scope, and the rows run in
        # a generic reaction context (reacting creature acts, technique's user is the
        # affected target, technique's intent rides along) only while that creature stands.
        owner = ctx.engine.state.actors.get(c.source_actor_id)
        with ctx.engine._response_consequence(owner, c.source_definition_id, "after_technique"):
            remove_instance(ctx.engine, ctx.actor, c.instance_id, ctx.source)
            if owner is None or not owner.active:
                continue
            inner = generic_reaction_context(ctx.engine, owner, ctx.actor,
                {"feature_id": c.source_definition_id, "effects": after,
                 "numbers": c.data.get('numbers') or {}}, ctx.intent)
            run_effects(inner, [dict(row) for row in after])


def voice_trigger(engine: Any, reactor: Any, other: Any, row: dict) -> bool | None:
    """Opt-in voice predicates narrow the classifier's broad technique route."""
    def needs(value):
        if isinstance(value, dict):
            return (value.get('type') == 'pending_technique_result' and value.get('requires_voice')) or any(needs(v) for v in value.values())
        return any(needs(v) for v in value) if isinstance(value, list) else False
    if not needs(row.get('effects') or []):
        return None
    from . import speech, senses
    from .typed_executor import cant_hear
    pending = getattr(engine, '_typed_pending_technique', None) or {}
    action = engine.action_catalog.get(getattr(engine, '_active_action_source_id', ''))
    typed = (getattr(action, 'parameters', None) or {}).get('typed') or {}
    if other is None or pending.get('actor') != other.entity_id or not (speech.needs_voice(action) or typed.get('requires_hearing')):
        return False
    # This response answers a perceived vocal declaration, never an unheard
    # hidden action. Native sight/pinpointing or an unobstructed audible voice
    # supplies that perception; no hidden tactical roster is consulted.
    seen = senses.perceives(engine, reactor, other, locate_concealed=True)
    heard = not cant_hear(reactor) and not speech.silenced(other) and engine._line_of_sight_actor_to_actor(reactor, other)
    return None if seen or heard else False


def owns_result(row: dict) -> bool:
    def visit(value):
        if isinstance(value, dict):
            return value.get('type') == 'pending_technique_result' or any(visit(v) for v in value.values())
        return any(visit(v) for v in value) if isinstance(value, list) else False
    return visit(row.get('effects') or [])


def consent(engine: Any, row: dict, reactor: Any, checkpoint: str) -> bool | None:
    if not owns_result(row):
        return None
    from .needle import ask, checkpoint_id
    from .choice_presentation import action_context
    from .alternative_payments import quote
    pending = getattr(engine, '_typed_pending_technique', None) or {}
    caster = engine.state.actors.get(pending.get('actor', ''))
    source = getattr(engine, '_active_action_source_id', '')
    action = engine.action_catalog.get(source)
    if caster is None or action is None:
        return False
    chosen = ask(engine, getattr(engine, '_active_intent', None),
        checkpoint_id(engine, 'pending_technique_consent', reactor.entity_id, source), reactor,
        'choice:needle.pending_technique_consent', ['answer'], labels={'answer': 'Spend Reaction and ' + quote(row.get('costs') or [])},
        allow_decline=True, automatic=False, default='decline', name=row.get('name', 'Technique response'),
        feature_id=row['feature_id'], target_id=caster.entity_id,
        prompt_context=action_context(engine, caster, source, caster),
        prompt=f"{row.get('name', 'Technique response')}: {caster.display_name} uses {action.display_name}. Spend your Reaction and {quote(row.get('costs') or [])}? A failed Constitution save stops that technique with its cost spent; a success gives its attacks Disadvantage and its targets Advantage on saves. Decline to let it resolve normally.")
    return 'answer' in chosen


def choosers(engine: Any) -> tuple[str, ...]:
    return tuple(aid for aid, rows in engine.typed_reaction_rows.items() if any(owns_result(row) for row in rows))
