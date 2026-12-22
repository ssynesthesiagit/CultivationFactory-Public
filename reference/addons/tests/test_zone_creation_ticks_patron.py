"""Archived by MAINREDEMBER1 (2026-12-09): the Avatar of the Element Patron-aura
test from APP/tests/test_zone_creation_ticks.py, moved unchanged.

STRIPALL (STRIP0B, 0917575344) moved the payload builder this test drives --
choose_payload in combat/ext/zone_tick_producers.py and choose_patron in
combat/ext/shugenja_prayer.py -- to reference/addons/, read-only and never
imported. No live provider answers choice:needle.shugenja_patron, and the
compiled zone_spec carries triggers=[] with only the dead patron_aura
profile flag, so the test cannot pass on the live engine. It stays here as
accepted debt until the Shugenja Patron is restored as typed data.
"""

import pytest

from combat import placement_menu
from tests.worker2_support import FOE, fixture, reload, settle, turn


@pytest.mark.parametrize('patron', ['air', 'cold', 'earth', 'fire', 'lightning', 'metal', 'water', 'wood'])
def test_patron_aura_is_built_without_a_creation_save_and_survives_reload(tmp_path, patron):
    mid = 'tianxia.subpath.qi.shugenja.feature.avatar_of_the_element'
    # Printed: "A hostile creature makes the aura’s save when it enters for
    # the first time during a turn or starts there."
    combat, table, match = fixture(tmp_path, [mid], cl=20, ask=False,
                                  seed='ZONETICK1-PATRON-' + patron, owner_dc=100,
                                  foe_position={'x': 5, 'y': 6})
    engine = combat._load_session(match).engine
    hp = engine.state.actors[FOE].current_hp
    with placement_menu.query():
        choice = next(c for c in engine.legal_candidates()
                      if c.display_name.startswith('Avatar of the Element'))
    settle(table, match, choice.candidate_id,
           picks={'choice:needle.shugenja_patron': [patron]})
    engine = reload(tmp_path, match)
    assert engine.state.actors[FOE].current_hp == hp
    [zone] = [z for z in engine.state.zones.values() if z.active]
    [trigger] = zone.trigger_profile['triggers']
    assert trigger['on'] == ['enter', 'start']
    assert len(trigger['effects']) == 1, 'Only the recorded Patron saves; never all eight table rows'
    turn(table, match, FOE)
    engine = reload(tmp_path, match)
    assert engine.state.actors[FOE].current_hp < hp
