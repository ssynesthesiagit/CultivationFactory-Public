"""The activation frame shared by native and typed actions.

The frame lives only for this activation, never in catalogs. No engine
pre-payment admission or declaration provider remains (STRIPALL), so it carries
the accepted action unchanged and no damage/forced-movement limits.
"""
from contextlib import contextmanager, nullcontext
from copy import deepcopy


class InterceptionError(ValueError):
    """A declaration error must roll back, even inside generic reaction adapters."""


def redirected_action(action, target_kind):
    """Change recipient domain while retaining the original harmful nature."""
    parameters = action.parameters
    if action.target_kind == 'HOSTILE_ENTITY' or parameters.get('harmful') is True:
        parameters = {**parameters, 'harmful': True}
    return action.model_copy(update={'target_kind': target_kind, 'parameters': parameters})


def named_ability(action):
    """Use the bound typed source's authority record, never cost or weapon delivery."""
    from .typed_numbers import authority_mechanics
    typed = action.parameters.get('typed') or {}
    sources = (typed.get('source'), typed.get('immortal_from'), typed.get('forged_from'))
    return any(source in authority_mechanics() for source in sources if source)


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


@contextmanager
def native_reaction(engine, actor, target, row, *, settle_on_exit=True):
    """Declare/account a source-owned specialized reaction, then report success.

    Used by Earth responses and Water defenses. The caller checks eligibility
    and consent before entering and pays/applies its native effects only when
    the yielded Context is not None. Normal exit reports completion; exceptions
    report none. ``row`` uses generic_reaction_context's feature_id/name/numbers/
    costs schema. No source id has special semantics here. A multi-phase effect
    delivered by later event hooks sets settle_on_exit=False, retains capture()
    beside that effect and resumes it through paid_relocation.completion_scope.
    Transaction settlement is a fallback when no later phase remains.
    """
    from .typed_reactions import generic_reaction_context
    from .gate2_runtime_models import CandidateKind
    from .paid_relocation import technique_completed
    from .ext.activation_requirements import generic_row_below_printed_gate
    from .ext.cultivation_limits import reaction_alignment
    from .ext.reaction_economy import allowed as economy_allowed
    from .ext.response_limits import reaction_allowed
    from .ext.spatial_absence import reactions as present_to_react
    # Every row permission answers (none short-circuits); any False refuses the row.
    replies = (generic_row_below_printed_gate(engine, actor, row), reaction_alignment(engine, actor, row),
               economy_allowed(engine, actor, row), reaction_allowed(engine, actor, row),
               present_to_react(engine, actor, row))
    if any(reply is False for reply in replies):
        yield None
        return
    intent = getattr(engine, '_active_intent', None)
    ctx = generic_reaction_context(engine, actor, target, row, intent)
    candidate = engine._candidate(CandidateKind.REACTION, actor, row['feature_id'],
        ctx.action.display_name, target_ids=(target.entity_id,) if target is not None else ())
    with activation(engine, actor, ctx.action, candidate, intent,
                    settle_on_exit=settle_on_exit) as (declared, _, _):
        replies = (generic_row_below_printed_gate(engine, actor, row), reaction_alignment(engine, actor, row),
                   economy_allowed(engine, actor, row), reaction_allowed(engine, actor, row),
                   present_to_react(engine, actor, row))
        if any(reply is False for reply in replies):
            yield None
            return
        ctx.action = declared
        ctx.typed = deepcopy(declared.parameters['typed'])
        yield ctx
        technique_completed(ctx)


def frame(engine, actor_id, source):
    """Public declaration context for this actor/source's active resolution.

    Includes the actual ActionDefinition, even for a reaction not in the sealed
    catalog. Native child attacks can use it for display/decision provenance.
    The activation restores its parent on exit or pause; nothing is persisted.
    """
    row = getattr(engine, '_interception_frame', None)
    return row if row and row['actor_id'] == actor_id and row['source_id'] == source else {}


def damage_amount(engine, actor_id, source, roll_id, amount):
    row = frame(engine, actor_id, source)
    reduction = row.get('damage_roll_reduction', 0)
    if not reduction:
        return amount
    first = row.setdefault('first_damage_roll_id', roll_id)
    return max(0, amount - reduction) if first == roll_id else amount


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
