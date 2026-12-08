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
    from .ext.reaction_economy import allowed as economy_allowed
    from .turn_uses import reaction_allowed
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




def alignment_admitted(engine, actor, typed):
    # No native restriction, no extra source lookup or eligibility work on the
    # hot menu/AI path. Only this explicit producer writes the canonical row.
    if not any(c.condition_id == "condition:typed.cultivation_limit" for c in actor.conditions.values()):
        return None
    from .cultivation_access import alignment_available
    from .technique_alignment import eligible
    from .typed_numbers import authority_mechanics
    source = authority_mechanics().get(typed.get("source") or typed.get("feature_id")) or {}
    profile = {"sphere": source.get("sphere_id"), "tags": source.get("tags") or [],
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
