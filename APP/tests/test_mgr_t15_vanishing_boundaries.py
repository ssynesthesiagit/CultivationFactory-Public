"""Native Ninpo Adept source access, the CL14 record and the automatic seat."""
import json
from pathlib import Path

import pytest

from app.core import FoundryError
from combat.gate4_adapters import ManualControllerAdapter
from tests.test_ns1r_non_aspect_authority import (
    _authority_template_db, authority as ns1r_authority, insert_project, QI, BODY,
)
from non_aspect_authority.service import NonAspectAuthorityService
from tests.ns1r_evidence_helpers import ap_award, commit_authority_event
from tests.vanishing_native_support import setup, held, is_vanishing, VANISH
from tests.worker2_support import OWNER, settle, reload

PARENT = "tianxia.subpath.qi.ninpo_adept"
# The native NS1R producer authenticates these dynamic identity-map inputs.
# Literal real paths let the safe exporter retain the actual source closure.
NS1R_INPUTS = (
    "non_aspect_authority/authority/Background_Core_Authority_v1.json",
    "non_aspect_authority/authority/Exact_Named_Method_Foundation_Overrides_v0_6.json",
    "non_aspect_authority/authority/Foundation_Runtime_Authority_v0_4C.json",
    "non_aspect_authority/authority/Foundation_Trait_Reference_v0_6.json",
    "non_aspect_authority/authority/Tianxia_Compatibility_Result_v0_6.schema.json",
    "non_aspect_authority/authority/Tianxia_Exact_Named_Overrides_v0_6.schema.json",
    "non_aspect_authority/authority/Tianxia_Foundation_Traits_v0_6.schema.json",
    "non_aspect_authority/authority/Tianxia_Foundations_Unified_Transparent_GM_Screen_Catalog_v0_4C.md",
    "non_aspect_authority/authority/Tianxia_Method_Compatibility_Traits_v0_6.schema.json",
    "non_aspect_authority/authority/Tianxia_Method_Registry_v0_6.schema.json",
    "non_aspect_authority/authority/Tianxia_Methods_Typed_Registry_v0_6.json",
    "non_aspect_authority/authority/Tianxia_Path_Index_Master_P2A.json",
    "non_aspect_authority/authority/Tianxia_Subpath_Tradition_Index_Master_P2B.json",
    "non_aspect_authority/authority/Tianxia_Trait_Provenance_v0_6.schema.json",
    "non_aspect_authority/authority/body_refining.path_index.p2a.json",
    "non_aspect_authority/authority/open_ended_compatibility_resolver.py",
    "non_aspect_authority/authority/qi_cultivation.path_index.p2a.json",
    "non_aspect_authority/authority/spirit_awakening.path_index.p2a.json",
)


@pytest.fixture
def authority_without_background(tmp_path, monkeypatch, _authority_template_db):
    # This project selects no Background. Public copies scramble the unrelated
    # CAT2 prose join; retain real Path and Subpath authority for this test.
    monkeypatch.setattr(NonAspectAuthorityService, "_build_background_route_authority", lambda self: {})
    return ns1r_authority.__wrapped__(tmp_path, _authority_template_db)


def test_native_scripture_access_and_cl14_record(authority_without_background):
    root = Path(__file__).resolve().parents[1]
    identities = json.loads((root / "non_aspect_authority/authority/NS1R_AUTHORITY_IDENTITIES.json").read_text())
    assert {Path(path).name for path in NS1R_INPUTS} == set(identities["files"])
    service, db = authority_without_background
    project = "vanishing-source-access"
    insert_project(db, project, target_cl=14)
    service.initialize_for_project(project, target_cl=14, path_ids=[QI], method_id="METHOD-001")
    with pytest.raises(FoundryError) as wrong_path:
        service.select_subpath(project, BODY, PARENT)
    assert wrong_path.value.code == "NS1R_PATH_SUBPATH_MISMATCH"
    with pytest.raises(FoundryError) as low:
        service.select_subpath(project, QI, PARENT)
    assert low.value.code == "NS1R_SUBPATH_CL3_REQUIRED"
    service.allocate_advancement(project, {QI: 13},
        evidence_id=ap_award(db, service, project, "METHOD-001", 14, 13), idempotency_key="vanishing-cl14")
    with pytest.raises(FoundryError) as no_scripture:
        service.select_subpath(project, QI, PARENT)
    assert no_scripture.value.code == "NS1R_RESTRICTED_TRADITION_ACCESS_REQUIRED"
    # A validated durable native authority event; never a GM-done flag.
    access = commit_authority_event(db, service, project, "subpath_access", {"selection_id": PARENT})
    state = service.select_subpath(project, QI, PARENT, access_source_records=[access])
    assert next(p for p in state["paths"] if p["path_id"] == QI)["subpath_or_tradition_id"] == PARENT
    record = service.project_locked_subpath_catalog_record(PARENT)
    stage2 = record["compatibility"]["factory"]["stage2_authority"]
    feature = next(row for row in stage2["feature_progression"] if row["canonical_id"] == VANISH)
    assert stage2["owning_path_id"] == QI
    assert feature["granted_at_cl"] == 14
    assert service.get_state(project)["access_source_records"]


def test_automatic_seat_can_choose_vanishing_without_a_model(tmp_path):
    combat, table, mid = setup(tmp_path, ask=False)
    combat.set_controller_mode(mid, actor_id=OWNER, controller_mode="LOCAL_AUTO")
    engine = combat._load_session(mid).engine
    chosen = next(c for c in engine.legal_candidates()
                  if c.source_definition_id in engine.action_catalog
                  and is_vanishing(c.source_definition_id))
    real = combat.controller

    class SelectedController:
        def choose_primary_action(self, context):
            return ManualControllerAdapter(lambda _: (chosen.candidate_id, ())).choose_primary_action(context)

        def __getattr__(self, name):
            return getattr(real, name)

    combat.controller = SelectedController()
    try:
        settle(table, mid, chosen.candidate_id, auto=True)
    finally:
        combat.controller = real
    assert held(reload(tmp_path, mid).state.actors[OWNER], "invisible")
