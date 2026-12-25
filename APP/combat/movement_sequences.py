"""Scoped feature selection for one accepted movement sequence.

Consumers: native movement, motion passives and Athletics. No selection means
no restriction. Bind inside movement_begin or teleport_begin; nested moves and pauses restore the
enclosing scope. A primitive receipt on MOVEMENT_COMMITTED survives reload.
"""
from contextlib import contextmanager


@contextmanager
def sequence(engine, actor, *, context=None):
    old = getattr(engine, '_movement_sequence', None)
    old_context = getattr(engine, '_movement_context', None)
    engine._movement_sequence = {'actor_id': actor.entity_id}
    engine._movement_context = dict(context or {})
    try:
        yield
    finally:
        engine._movement_sequence = old
        engine._movement_context = old_context


def enabled(engine, actor, feature_id):
    scope = getattr(engine, '_movement_sequence', None) or {}
    if scope.get('actor_id') != actor.entity_id:
        return True
    return all(feature_id not in row['available'] or feature_id in row['selected']
               for key, row in scope.items() if key != 'actor_id')


def receipt(engine, actor):
    scope = getattr(engine, '_movement_sequence', None) or {}
    if scope.get('actor_id') != actor.entity_id:
        return {}
    return {key: list(row['selected']) for key, row in scope.items() if key != 'actor_id'}
