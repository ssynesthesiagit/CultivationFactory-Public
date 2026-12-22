from __future__ import annotations

from copy import deepcopy

from fastapi.testclient import TestClient

from app.api import _character_creation_api_view, create_app
from character_creation.service import CharacterCreationExecutionService
from character_builder.service import CharacterBuilderService
from path_method_authority import CANONICAL_PATH_IDS




def test_method_compatibility_is_bounded_and_shared_with_initial_creation_authority(catalog_environment):
    service = CharacterBuilderService(catalog_environment["db"])

    empty = service.method_compatibility([])
    assert empty["schema"] == "TianxiaFoundry.CharacterBuilderMethodCompatibility.v1"
    assert empty["selected_path_ids"] == []
    assert empty["compatible_methods"]
    # Owner ruling 2026-09-25: the Method must grant AP to exactly the
    # required Paths; the compatible set below is checked by that predicate.
    assert empty["authority"]["predicate"]

    required = [CANONICAL_PATH_IDS[0], CANONICAL_PATH_IDS[1]]
    result = service.method_compatibility(required)
    assert result["selected_path_ids"] == required
    assert result["selected_paths"] == ["Body Refining", "Qi Cultivation"]
    assert result["compatible_methods"]
    for method in result["compatible_methods"]:
        assert set(method["supported_path_ids"]) == set(required)
        assert method["access_required"] is (not method["initial_creation_selectable"])
        assert method["direct_access"] is method["initial_creation_selectable"]
        assert method["route_configurable"] is bool(method["owner_route_options"])
        assert method["access_authorized"] is method["direct_access"]
        assert method["exact_access_record_present"] is False
    assert any(not method["initial_creation_selectable"] for method in result["compatible_methods"])


def test_method_compatibility_endpoint_enforces_request_contract(catalog_environment):
    app = create_app(catalog_environment["settings"])
    with TestClient(app) as client:
        token = client.get("/api/session").json()["token"]
        headers = {"X-Foundry-Token": token}
        response = client.post(
            "/api/character-builder/method-compatibility",
            headers=headers,
            json={"selected_path_ids": [CANONICAL_PATH_IDS[0]]},
        )
        assert response.status_code == 200
        payload = response.json()
        assert payload["selected_path_ids"] == [CANONICAL_PATH_IDS[0]]
        assert all(
            row["access_required"] is (not row["initial_creation_selectable"])
            for row in payload["compatible_methods"]
        )
        assert any(not row["initial_creation_selectable"] for row in payload["compatible_methods"])
        assert payload["authority"]["authority_snapshot_sha256"]

        too_many = client.post(
            "/api/character-builder/method-compatibility",
            headers=headers,
            json={"selected_path_ids": list(CANONICAL_PATH_IDS) + [CANONICAL_PATH_IDS[0]]},
        )
        assert too_many.status_code == 422
        assert too_many.json()["error"]["code"] == "REQUEST_SCHEMA_INVALID"

        extra = client.post(
            "/api/character-builder/method-compatibility",
            headers=headers,
            json={"selected_path_ids": [], "inferred_method_ids": ["synthetic.method"]},
        )
        assert extra.status_code == 422
        assert extra.json()["error"]["code"] == "REQUEST_SCHEMA_INVALID"


def test_character_creation_api_view_uses_bounded_owner_projection_and_eight_screen_state():
    run = {
        "run_id": "run-owner-view",
        "project_id": "project-owner-view",
        "status": "READY_FOR_REVIEW",
        "request": {
            "request_sha256": "request-hash",
            "content_lock_hash": "content-hash",
            "delegated_choice_envelope": {
                "choices_by_slot": {
                    "method_choice": {"method-1": {"name": "Measured Method"}},
                    "foundation_choice": {"foundation-1": {"name": "Iron Foundation"}},
                    "subpath_choice": {"subpath-1": {"name": "Cinder Tradition"}},
                },
                "owner_locks": {"by_slot": {"path_choice": [CANONICAL_PATH_IDS[1]]}},
                "path_method_authority": {
                    "method_access_by_id": {
                        "method-1": {
                            "route_configurable": True,
                            "access_authorized": False,
                            "exact_access_record_present": False,
                        },
                    },
                },
            },
        },
        "response": {"response_sha256": "response-hash"},
        "final_plan": {
            "target_cl": 20,
            "resolution": {
                "selected_path_ids": [CANONICAL_PATH_IDS[1]],
                "actual_advancing_path_ids": [CANONICAL_PATH_IDS[1]],
                "method_granted_path_ids": [CANONICAL_PATH_IDS[1]],
                "method_id": "method-1",
                "foundation_id": "foundation-1",
                "selected_choices_by_slot": {"subpath_choice": ["subpath-1"]},
                "provenance": [{"slot_id": "method_choice", "choice_id": "method-1", "provenance": "owner", "status": "accepted"}],
            },
        },
        "dry_run": {
            "schema": "TianxiaFoundry.CompiledCharacterCandidate.v3",
            "preview": {
                "target_cl": 20,
                "compiled": {
                    "character_sheet": {
                        "owner_character_sheet": {
                            "identity": {"display_name": "Jiang Yun", "concept": "A test concept", "cultivation_level": 20, "realm": "Ascendant"},
                             "path_and_subpath": {"path": {"name": "Qi Cultivation"}, "subpath": {"name": "Cinder Tradition"}, "paths": [{"path_id": CANONICAL_PATH_IDS[1], "status": "ACTIVE", "attainment": 9}]},
                            "method": {"name": "Measured Method"},
                            "foundation": {"name": "Iron Foundation"},
                            "selected_record_sections": {
                                "aspect": [{"record_id": "aspect-1", "name": "Flame Aspect"}],
                                "talent": [
                                    {"record_id": "talent-free", "name": "Free Flame Talent", "acquisition_route": "new_aspect_bonus_talent_acquisition"},
                                    {"record_id": "talent-ordinary", "name": "Ordinary Flame Talent", "acquisition_route": "level_talent_acquisition"},
                                ],
                            },
                            "aspects_and_talents": {"automatic_aspect_components": [{"name": "Heat Sense"}]},
                        },
                    },
                },
            },
        },
        "outputs": {},
        "validation": {},
        "transport": {},
        "blockers": [],
        "warnings": [],
        "quality": {"status": "CLEAN"},
        "commit": {},
        "action_availability": {},
        "owner_descriptive_fields": {"resolved": {}, "proposed": {}},
    }

    canonical_sheet = deepcopy(run["dry_run"]["preview"]["compiled"]["character_sheet"])
    canonical_sheet["owner_character_sheet"]["selected_record_sections"]["aspect"][0]["name"] = "Canonical Flame Aspect"
    run["dry_run"]["artifacts"] = {"character_sheet": canonical_sheet}

    view = _character_creation_api_view(run)
    assert view["owner_view"]["display_state"] == {"status": "READY_FOR_REVIEW", "step": 4, "label": "Ready For Review"}
    assert view["owner_view"]["next_legal_action"]["target_step"] == 4
    assert view["owner_view"]["identity"]["target_cl"] == 20
    assert view["owner_view"]["paths"][1]["state"] == "advancing"
    assert view["owner_view"]["paths"][1]["attainment"] == 9
    assert view["owner_view"]["method"]["name"] == "Measured Method"
    assert view["owner_view"]["method"]["route_configurable"] is True
    assert view["owner_view"]["method"]["access_authorized"] is False
    assert view["owner_view"]["method"]["exact_access_record_present"] is False
    assert view["owner_view"]["scratch_candidate"]["sheet"]["aspects"] == [{"name": "Canonical Flame Aspect"}]
    assert view["owner_view"]["scratch_candidate"]["sheet"]["free_talents"] == [{"name": "Free Flame Talent", "acquisition": "free"}]
    assert view["owner_view"]["scratch_candidate"]["sheet"]["ordinary_talents"] == [{"name": "Ordinary Flame Talent", "acquisition": "ordinary"}]
    assert "compiled" not in view["dry_run"]["preview"]
    assert "final_plan" not in view
    assert view["diagnostics"]["final_plan"]["target_cl"] == 20
    assert "resolution" not in view["diagnostics"]["final_plan"]


def test_candidate_compaction_preserves_identity_owner_sheet_and_full_evidence():
    artifacts = {
        "character_sheet": {
            "owner_character_sheet": {
                "identity": {"display_name": "Jiang Yun"},
                "selected_record_sections": {"aspect": [{"record_id": "aspect-1", "name": "Flame Aspect"}]},
            },
        },
        "projection": {"status": "VERIFIED"},
    }
    candidate = {
        "schema": "TianxiaFoundry.CompiledCharacterCandidate.v3",
        "candidate_identity": "candidate-id",
        "identities": {"character_sheet": "sheet-id", "projection": "projection-id"},
        "artifacts": deepcopy(artifacts),
        "preview": {
            "compiled": deepcopy(artifacts),
            "readiness": {
                "character_sheet": {
                    "service": "character_sheet",
                    "identity": "sheet-id",
                    "verification_status": "VERIFIED",
                    "receipt": deepcopy(artifacts["character_sheet"]),
                },
                "projection": {
                    "service": "projection",
                    "identity": "projection-id",
                    "verification_status": "VERIFIED",
                    "receipt": deepcopy(artifacts["projection"]),
                },
            },
        },
    }
    candidate_identity = candidate["candidate_identity"]
    identities = deepcopy(candidate["identities"])

    compacted = CharacterCreationExecutionService._compact_candidate_for_persistence(candidate)

    assert compacted["candidate_identity"] == candidate_identity
    assert compacted["identities"] == identities
    assert compacted["artifacts"] == artifacts
    assert "compiled" not in compacted["preview"]
    assert all("receipt" not in row for row in compacted["preview"]["readiness"].values())
    assert compacted["preview"]["readiness"]["character_sheet"]["artifact_key"] == "character_sheet"
    assert compacted["preview"]["readiness"]["projection"]["artifact_key"] == "projection"

    run = {
        "run_id": "evidence-run",
        "project_id": "evidence-project",
        "status": "READY_FOR_REVIEW",
        "request": {},
        "response": {},
        "validation": {},
        "transport": {},
        "dry_run": {
            "schema": "TianxiaFoundry.CharacterCreationDryRun.v3",
            "candidate_identity": candidate_identity,
            "identities": identities,
            "artifacts": deepcopy(compacted["artifacts"]),
            "preview": deepcopy(compacted["preview"]),
        },
        "outputs": {},
        "blockers": [],
        "warnings": [],
        "quality": {},
        "attempt_history": [],
    }
    service = CharacterCreationExecutionService.__new__(CharacterCreationExecutionService)
    service.get = lambda _run_id: run
    service.recovery = lambda _project_id: {"active_run": None, "latest_run": None}
    service._next_action_for_status = lambda _run: {"action": "none"}
    evidence = service.evidence("evidence-run")
    assert evidence["dry_run"]["artifacts"] == artifacts


def test_cancelled_owner_state_stays_on_the_single_review_step_without_changing_legacy_stage():
    # One-page review (owner request 2026-09-13): steps 5-8 are no longer owner
    # screens, so a cancelled run is reported on the review page, step 4.
    run = {"status": "CANCELLED", "request": {}, "final_plan": {}, "dry_run": {}, "outputs": {}}
    owner = _character_creation_api_view(run)["owner_view"]
    assert CharacterCreationExecutionService._owner_stage_for_status("CANCELLED") == 4
    assert CharacterCreationExecutionService._stage_for_status("CANCELLED") == 2
    assert owner["display_state"]["step"] == 4
    assert owner["next_legal_action"]["target_step"] == 1
    assert owner["next_legal_action"]["label"] == "Start a deliberate new build"
