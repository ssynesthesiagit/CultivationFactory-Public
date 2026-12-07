"""General opt-in additions to positive Temporary HP offers before interception."""


def offered_bonus(engine, subject, amount, source_id=None, source_actor_id=None, *, consume, original_amount=None, offer_cap=None):
    total = 0
    actor = engine.state.actors.get(source_actor_id)
    if actor is not None and offer_cap != 0:
        from .support_values import offered_bonus as support_bonus
        total += support_bonus(engine, actor, subject, source_id, 'temporary_hp',
                               amount if original_amount is None else original_amount, consume=consume)
    return total
