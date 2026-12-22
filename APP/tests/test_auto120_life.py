"""AUTO120 Life: eligibility gates that the printed text requires, at the table.

Every case drives the real ability through ``TabletopService`` and then cold-reloads the saved
session, so each assertion reads committed fight state rather than an in-memory shortcut.  The
cases differ in what they commit: the offer-time gates below commit the setup action and then read
which casts the table offers, while the cast cases (the Life-Seal Reach permission cases and the
restraint cases) commit the ability itself and assert its effect.
"""
import pytest

from tests.worker2_support import ALLY, fixture, reload

P = 'tianxia.talent.life.'


def _named(engine, name, target):
    return [c for c in engine.legal_candidates()
            if getattr(engine.action_catalog.get(c.source_definition_id), 'display_name', '') == name
            and c.target_ids == (target,)]






@pytest.mark.parametrize('owned,expected', [(False, False), (True, True)])
def test_esoteric_vitality_lifts_mend_undead_construct_limit(tmp_path, owned, expected):
    """"Mend the Pulse has no effect on undead or constructs unless a talent says otherwise."

    Esoteric Vitality: "Mend the Pulse ... can affect undead, constructs, animated objects,
    and artificial bodies that possess an animating pattern."
    """
    def as_construct(bundles):
        bundles[1]['actor_template']['creature_types'] = ['Construct']

    talents = [P + 'esoteric_vitality'] if owned else []
    combat, table, mid = fixture(tmp_path, talents, bundle_transform=as_construct, seed=f'AUTO120-EV{int(owned)}')
    engine = reload(tmp_path, mid)
    assert engine.state.actors[ALLY].creature_types == ('Construct',)
    assert bool(_named(engine, 'Mend the Pulse', ALLY)) is expected
