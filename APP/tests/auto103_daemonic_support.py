"""Demon Seed and turn-cycle helpers shared by the daemonic review tests.

Copied verbatim from the donor test module moved to reference/addons/tests.
The donor imported its turn-ending helper through a moved test module; here
it comes from its APP home instead. Used by the daemonic fix-round, daemonic
second-pass and ironroot test modules.
"""
from tests.table_act_support import end_turn
from tests.worker2_support import settle


def cycle(table, mid, actor):
    """Wait for ``actor``'s NEXT turn: the open menu may still belong to whoever acted last."""
    for _ in range(16):
        end_turn(table, mid)
        if table.state(mid)['menu']['actor_id'] == actor:
            return
    raise AssertionError(f'{actor} never receives another turn')


def sow(combat, table, mid):
    """Put Demon Seed up, the printed gate on the whole talent."""
    engine = combat._load_session(mid).engine
    rows = [c for c in engine.legal_candidates()
            if getattr(engine.action_catalog.get(c.source_definition_id), 'display_name', '') == 'Demon Seed']
    assert rows, 'Demon Seed is a printed action on its owner'
    settle(table, mid, rows[0].candidate_id)
