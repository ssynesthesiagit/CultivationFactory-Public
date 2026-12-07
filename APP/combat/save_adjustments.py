"""Phased, numeric post-roll saves, shared by ordinary saves and life_state.

No engine post-roll save bonus remains (STRIPALL), so ``adjust`` keeps the roll.
"""


def payable(engine, actor, resource_id, amount, *, source_id):
    """Read-only affordability including the shared prior-event resource veto."""
    from .ext.prior_event_resources import prior_event_only
    return actor.resources.get(resource_id, 0) >= amount and prior_event_only(
        engine, actor, resource_id, amount, {'source_id': source_id}) is not False


def declared_outcome(engine, target, roll):
    """Read-only: the forced outcome already attached to this exact roll, or None.

    A forced save is recorded at draw time (d20 rewrite) and only consumed by
    save_result_outcome after the adjustments. Entity-level overrides are not
    read here: they can outlive the roll that set them.
    """
    forced = (getattr(engine, '_d20_forced_native_saves', None) or {}).get(roll.roll_id)
    if forced and forced.get('target_id') == target.entity_id and forced.get('outcome') in ('success', 'failure'):
        return forced['outcome']
    return None


def adjust(engine, target, ability, dc, roll, source_id, *, context=None, phase=None):
    """The roll after optional post-roll save bonuses: none remain, so it is unchanged.

    Kept for the ordinary-save (gate2_engine) and death-save (life_state) callers.
    """
    if phase not in (None, 'before_outcome', 'after_failure'):
        raise ValueError('unknown save adjustment phase')
    return roll
