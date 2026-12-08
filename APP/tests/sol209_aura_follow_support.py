"""Re-homed aura-follow helpers for APP tests (REFHELPB3).

The donor test module moved to reference/addons/tests/; its remaining APP
importers (test_aura_log_1_move_no_zone_created.py,
test_mgr_t14_following_zone_events.py) keep the same helpers here.
fixture/candidate/OWNER/FOE/SECOND are the r1i_service_support harness the
donor itself re-exported. Imports nothing under reference/.
"""
from combat import zones
from combat.gate5_service import CombatService
from tests.h1_support import ROOT
from tests.r1i_service_support import fixture, candidate, OWNER, FOE, SECOND

COURT = "tianxia.talent.yang.yang_domain_court_of_unfinished_noon"

def fresh(tmp_path, mid):
    session = CombatService(ROOT, tmp_path)._load_session(mid)
    assert session.verify()["status"] == "PASS"
    assert session.mechanical.replay()["status"] == "PASS"
    return session.engine



def owned_zone(engine, actor=OWNER):
    return next(z for z in zones.typed_zones(engine) if z.owner_id == actor)



def move(table, mid, commit, x, y):
    menu = table.state(mid)["menu"]
    option = next(m for m in menu["moves"] if m["destination"] == {"x": x, "y": y})
    assert commit(option["candidate_id"])["status"] == "COMMITTED"
