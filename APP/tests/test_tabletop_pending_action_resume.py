"""A saved Ask-me pause can be recovered from a newly constructed table service."""
import json
import pytest

from combat.gate5_service import CombatService
from combat.tabletop_service import TabletopService
from tests.h1_support import ROOT
from combat.tabletop import TabletopError
from tests.test_hunt5_player_choices import fixture, FOE




def reopen(table, data):
    combat = CombatService(ROOT, data)
    # Keep the fixture's deterministic AI policy; all transport/session state is new.
    combat.controller = table.combat.controller
    return TabletopService(combat, data)




def resume(table, mid, pending, answers):
    return getattr(table, pending["method"])(mid, **pending["request"], reactions=answers)


def commit_count(table, mid):
    return sum(json.loads(line).get("record_type") == "COMMIT"
               for line in (table._match_dir(mid) / "Journal.ndjson").read_text().splitlines() if line.strip())












def test_step_api_model_preserves_binding_and_partial_binding_is_rejected(tmp_path):
    from app.models import TabletopStepRequest
    combat, table, mid, _, _ = fixture(tmp_path, "AIR_BASE_GATHER_CURRENT")
    combat.set_controller_mode(mid, actor_id=FOE, controller_mode="LOCAL_AUTO")
    menu = table.state(mid)["menu"]
    body = TabletopStepRequest(decision_id=menu["decision_id"], state_version=menu["state_version"])
    assert body.model_dump()["decision_id"] == menu["decision_id"]
    count = commit_count(table, mid)
    with pytest.raises(TabletopError):
        table.auto_step(mid, 0, [], body.decision_id, None)
    assert commit_count(table, mid) == count
