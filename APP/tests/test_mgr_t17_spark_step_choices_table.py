"""Spark Step's AI choice through native table actions. The chosen-creature
exemption pause lived in the stripped lightning riders add-on (reference/addons)."""
from combat.gate5_service import CombatService
from tests.h1_support import ROOT
from tests.r1i_service_support import OWNER, fixture, force_ai_candidate

GATHER = "TAL_LIGHTNING_GATHER_CHARGE"
SPARK = "TAL_LIGHTNING_SPARK_STEP"


def _self_gather(table, mid, engine):
    """Select Charge Yourself and assert the compiled option identity."""
    for group in table.state(mid)["menu"]["actions"]:
        source_id = group.get("source_definition_id")
        action = engine.action_catalog.get(source_id)
        typed = ((action.parameters or {}).get("typed") or {}) if action else {}
        if typed.get("option_label") == "Charge Yourself":
            assert typed["option_label"] == "Charge Yourself"
            return next(o["candidate_id"] for o in group["options"] if OWNER in o.get("target_ids", []))
    raise AssertionError("compiled Charge Yourself option not found")


def test_ai_owner_automatically_resolves_owned_spark_step(tmp_path):
    combat, table, mid, _, _ = fixture(tmp_path, [GATHER, SPARK], owner_cl=4)
    cid = _self_gather(table, mid, combat._load_session(mid).engine)
    force_ai_candidate(combat, mid, OWNER, cid)
    result = table.auto_step(mid, 0, [])
    assert result["status"] == "COMMITTED", result
    loaded = CombatService(ROOT, tmp_path)._load_session(mid)
    assert loaded.engine.state.actors[OWNER].position.model_dump(mode="json") != {"x": 3, "y": 6, "z": 0}
    assert loaded.mechanical.replay()["status"] == "PASS"
