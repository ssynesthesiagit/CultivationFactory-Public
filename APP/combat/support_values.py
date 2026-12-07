"""Source-bound scalar transport for support effects.

Native HP grants, typed reaction reductions and Water Shield use this public
interface. Producers supply the actual provider, beneficiary and method, before
their ordinary caps. No engine support provider remains (STRIPALL), so every
value keeps its original signed amount.
"""
from dataclasses import dataclass
from functools import lru_cache
import json


@dataclass(frozen=True)
class SupportValue:
    actor_id: str
    beneficiary_id: str
    source_id: str
    kind: str
    value: int
    value_id: str = ''


@dataclass(frozen=True)
class SupportRollSource:
    """An actual held roll benefit, published by its owning plug-in.

    Shared by Returning Source Guard and Foundation scalar support. This is
    transient provenance, not a new condition or a persisted allowance.
    """
    actor_id: str
    source_id: str
    purpose: str


def roll_sources(engine, subject, context):
    """Scoped held roll benefits: no engine provider publishes one (STRIPALL), so none."""
    return []


@lru_cache(maxsize=1)
def method_catalog():
    """Read the shipped authority, shared by source-aware support providers."""
    from .factory_compiler import TYPED_AUTHORITY
    return json.loads(TYPED_AUTHORITY.read_bytes())['mechanics']


def method_of(engine, actor, source_id):
    """Resolve an owned native action or passive to its authoritative method.

    A free-form Aspect label does not establish method provenance. Passive and
    triggered callers may use their actual feature id; actions must belong to
    this actor's accepted compiled action catalogue.
    """
    from .alternative_payments import owned
    action = engine.action_catalog.get(source_id)
    if action is not None:
        if action.owner_id != actor.entity_id or source_id not in actor.action_ids:
            return None
        method = str((action.parameters.get('typed') or {}).get('source') or '').split('#')[0]
    else:
        method = str(source_id).split('#')[0]
    row = (action.parameters.get('typed') or {}).get('support_method') if action is not None else None
    if action is None:
        for field in ('typed_passive_rows', 'typed_reaction_rows'):
            row = next((r.get('support_method') for r in getattr(engine, field, {}).get(actor.entity_id, ())
                        if r.get('feature_id') == method and r.get('support_method')), row)
    # Runtime labels cannot manufacture source membership. The production
    # compile hooks seal source facts before the accepted bundle hash is made.
    if row is None or not owned(engine, actor, source_id if action else method):
        return None
    return method, row


def source_snapshot(method):
    """Primitive provenance sealed by compile hooks, consumed by method_of."""
    row = method_catalog().get(method)
    if row is None:
        return None
    return {key: row.get(key) for key in ('name', 'sphere_id', 'foundation_id', 'source')}


def resolve_save_bonus(engine, actor, beneficiary, source_id, purpose, value=0):
    """Select one source-owned contribution to the actual recipient save."""
    selected = value + offered_bonus(engine, actor, beneficiary, source_id, purpose, value, consume=True)
    settled(engine, actor, beneficiary, source_id, purpose, value, selected, selected)
    return selected


def offered_bonus(engine, actor, beneficiary, source_id, kind, value, *, consume, value_id=''):
    """Strict scalar additions: no engine provider offers one (STRIPALL), so 0.

    A signed base is never clamped before selection.
    """
    if type(value) is not int:
        raise ValueError('Support values must be integers')
    return 0


def settled(engine, actor, beneficiary, source_id, kind, original, selected, result, *, value_id=''):
    """Final native consumption after ordinary caps: no engine subscriber remains
    (STRIPALL), so this only checks the integers its callers pass."""
    if any(type(value) is not int for value in (original, selected, result)):
        raise ValueError('Support value results must be integers')


def resolve_reduction(engine, actor, beneficiary, source_id, value, pending, *, value_id=''):
    """Resolve one rolled/flat reduction and its actual capped damage prevention."""
    selected = value + offered_bonus(engine, actor, beneficiary, source_id,
                                     'damage_reduction', value, consume=True, value_id=value_id)
    result = min(pending, max(0, selected))
    settled(engine, actor, beneficiary, source_id, 'damage_reduction', value, selected, result, value_id=value_id)
    return max(0, selected)


def reduction_terms(engine, actor, beneficiary, source_id, portions):
    """Opt-in folding of one reduction's signed printed arithmetic.

    No engine provider opts in (STRIPALL), so the generic reaction producer's
    already drawn terms are never folded: always None.
    """
    return None


def committed_reduction(engine, actor, beneficiary, source_id, pending, reduced, portions, damage_type):
    """Select once after native consent/payment, without redrawing query dice.

    Update the caller's ordinary carry budget with the selected value. Only
    currently applicable filters offer a scalar; the remaining parts retain
    their source-owned future packet semantics.
    """
    before = sum(max(0, value) for value, types in portions if not types or damage_type in types)
    selected = []
    for index, (value, types) in enumerate(portions):
        if not types or damage_type in types:
            value = resolve_reduction(engine, actor, beneficiary, source_id, value, pending,
                                      value_id=f'part:{index}')
        selected.append((value, types))
    after = sum(max(0, value) for value, types in selected if not types or damage_type in types)
    portions[:] = selected
    return max(0, reduced - (after - before))


def condition_purpose(condition):
    """Read represented consequences for native suppression/check consumers.

    Unknown causes remain unknown. Names are condition identities and sealed
    origin-save category tags, never ability labels or affinity guesses.
    """
    name = str(getattr(condition, 'condition_id', '')).removeprefix('condition:typed.')
    data = getattr(condition, 'data', None) or {}
    tags = {name, *map(str, (data.get('origin_save') or {}).get('named') or ()),
            *map(str, (data.get('repeat_save') or {}).get('named') or ())}
    tags.update(tag.removeprefix('category:') for tag in tuple(tags))
    scopes = (
        ('concentration', {'concentration_mode', 'concentration'}),
        ('rhythm', {'technique_rhythm', 'rhythm'}),
        ('backlash', {'turbulent', 'backlash', 'qi_backlash', 'qi_deviation'}),
        ('drain', {'drain', 'life_drain', 'necrotic_drain', 'spiritual_drain'}),
        ('fear', {'frightened', 'fear', 'fear_darkness', 'fear_death', 'fear_cold'}),
        ('curse_pressure', {'curse', 'cursed', 'curse_pressure'}),
        ('spiritual_exhaustion', {'spiritual_exhaustion', 'spiritual_depletion'}),
    )
    return next((kind for kind, names in scopes if tags & names), None)


def condition_purpose_from(engine, actor, beneficiary, source_id, condition):
    """Resolve the represented consequence of one selected harm.

    The native end_effect check is the production caller. No engine provider
    asks the table for an unknown scene fact (STRIPALL), so an unrepresented
    consequence stays unknown (None).
    """
    return condition_purpose(condition)


def healing_offer(engine, beneficiary, source_id, actor_id, value):
    """Shared signed healing offer; native and explicit restoration callers.

    Native restrictions still own denial and interception. A previously chosen
    scalar is reserved in the enclosing transaction, so a caller that already
    ran stored reductions cannot add it again at the HP commit boundary.
    """
    actor = engine.state.actors.get(actor_id)
    from .typed_executor import healing_denied
    if (actor is None or beneficiary.current_hp >= beneficiary.maximum_hp
            or healing_denied(beneficiary)):
        return value
    return value + offered_bonus(engine, actor, beneficiary, source_id, 'healing', value, consume=True)
