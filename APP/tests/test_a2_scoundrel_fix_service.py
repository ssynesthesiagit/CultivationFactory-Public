"""Review regressions through table session execution, journal commit and cold reload."""
import pytest
from combat.gate5_service import CombatService
from combat.tabletop_service import TabletopService
from combat.ext import hand_occupancy
from tests import auto11_service_support as S
from tests.test_a2_scoundrel_service import cold, TALENTS, reply

KEY = 'tianxia.mortal.weapon.qiang'
STEAL = ['TAL_SCOUNDREL_STEAL', 'TAL_SCOUNDREL_DIRTY_TRICK']


def victim_turn(combat, table, mid):
    # Continue through a genuinely new service/session after the relocation.
    fresh = CombatService(combat.source_root, combat.userdata_root)
    assert fresh.replay(mid)['status'] == 'PASS'
    table = TabletopService(fresh, combat.userdata_root)
    for _ in range(16):
        if table.state(mid)['menu']['actor_id'] == S.VICTIM:
            return fresh, table
        S.play(table, mid, table.state(mid)['menu']['end_turn'])
    pytest.fail('Victim turn never arrived')


def relocate(table, mid, location):
    def answer(prompt):
        source = prompt['context']['reaction_source_id']
        if source.endswith('steal_objects'):
            return 'reposition:' + KEY
        if source.endswith('steal_location'):
            if location == 'hand':
                return next(o['id'] for o in prompt['choice']['options'] if o['id'].startswith('hand:'))
            return location
        return None
    response, _ = S.play(table, mid, S.candidate(table, mid, 'STEAL', target=S.VICTIM), answer=answer)
    assert response['status'] == 'COMMITTED'








