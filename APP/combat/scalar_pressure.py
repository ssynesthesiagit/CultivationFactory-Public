"""Public non-HP value settlement for typed resource loss and numeric healing penalties.

Consumers supply an actual integer outcome and its declared cause. This never
converts damage, boolean prohibitions, percentages or private facts into points.
"""
from .resource_labels import resource_name

# Pressure kinds that reach this seam. Shared with the Devouring Return receiver
# (ext/foundation_combat.py) so both agree on what a reducible value is.
PRESSURE_KINDS = frozenset({'drain', 'origin_theft', 'healing_denied', 'source_corruption'})


def pressure_label(pressure_kind, value_id):
    """Player-facing name for a settled value, naming the drained resource.

    ``value_id`` is the resource id for drain/origin-theft/source-corruption
    pressure, and a non-resource id for numeric healing penalties.
    """
    if pressure_kind == 'healing_denied':
        return 'healing penalty'
    resource = resource_name(value_id)
    return {'drain': f'{resource} loss', 'origin_theft': f'origin theft of {resource}',
            'source_corruption': f'{resource} lost to source corruption'}[pressure_kind]


def settle(engine, target, amount, *, pressure_kind, source_id, source_actor_id,
           value_id, cause, intent, source_flags=()):
    """Return the actual remaining value: no engine reducer applies, so the
    original value, with no event or cost."""
    if type(amount) is not int or amount < 0:
        raise ValueError('Scalar pressure requires a nonnegative integer value')
    if any(not isinstance(flag, str) or not flag for flag in frozenset(source_flags)):
        raise ValueError('Scalar source flags must be public names')
    return amount
