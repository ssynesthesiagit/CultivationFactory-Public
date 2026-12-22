from __future__ import annotations

import json

import httpx
import pytest

from app.core import FoundryError
from ai_provider.secrets import InMemorySecretStore
from ai_provider.service import AIProviderService
from character_builder import CharacterBuilderService
from character_creation.service import CharacterCreationExecutionService
from non_aspect_authority import NonAspectAuthorityService
from project_store.service import ProjectStore


def test_method_planning_matrix_covers_all_102_with_simple_server_projected_routes(fresh_db):
    records = NonAspectAuthorityService(fresh_db).method_catalog(initial_creation=True)["records"]
    assert len(records) == 102
    assert {row["method_id"] for row in records} == {f"METHOD-{index:03d}" for index in range(1, 103)}
    assert all(row["method_planning"]["preference_allowed"] for row in records)
    assert all(row["method_planning"]["auto_allowed"] for row in records)
    assert all(row["method_planning"]["required_record"]["authority_type"] == "method_access" for row in records)
    assert all(row["method_planning"]["exact_selection_available"] for row in records)
    assert sum(row["method_planning"]["direct_initial_acquisition_available"] for row in records) == 2
    assert all(row["method_planning"]["source_reference"]["method_record_sha256"] for row in records)
    assert all(
        option["choice_id"].startswith("route-") and option["label"]
        for row in records for option in row["method_planning"]["owner_route_options"]
    )


def test_exact_method_choice_blocks_without_route_then_materializes_server_authority(catalog_environment):
    fresh_db = catalog_environment["db"]
    builder = CharacterBuilderService(fresh_db)
    methods = {
        row["choice_id"]: row
        for row in next(category for category in builder.options()["categories"] if category["slot_id"] == "method_choice")["choices"]
    }
    method = methods["METHOD-002"]
    base = {
        "working_name": "Exact Method access route",
        "concept": "Owner-bound route compilation",
        "target_cl": 1, "power_band": "rival/boss", "source_reference": None,
        "creation_mode": "detailed", "ability_scores": {},
        "selections": {"method_choice": ["METHOD-002"]},
        "method_planning_mode": "EXACT",
    }
    with pytest.raises(FoundryError) as exc:
        builder.create_project(**base)
    assert exc.value.code == "CHARACTER_METHOD_LEARNING_ROUTE_REQUIRED"

    access = method["method_planning"]
    created = builder.create_project(**base, method_route_choice=access["owner_route_options"][0]["choice_id"], method_learning_note="Met during the first journey.")
    assert created["character_sheet"]["non_aspect_state"]["primary_method_id"] is None
    assert created["character_sheet"]["planning_preferences"]["method_exact_choice_id"] == "METHOD-002"
    project = ProjectStore(fresh_db).get_project(created["project_id"])
    envelope = project.get("project") or project
    locks = {row["field"]: row["value"] for row in envelope["user_locks"]}
    internal = locks["character_sheet.method_access_plan"]
    assert internal["route_type"] == access["owner_route_options"][0]["typed_route"]
    assert internal["source_route_sha256"] == access["owner_route_options"][0]["source_route_sha256"]
    assert internal["owner_annotation"] == "Met during the first journey."
    assert internal["source_reference"]["method_record_sha256"]
    assert internal["route_commitment_sha256"]

    execution = object.__new__(CharacterCreationExecutionService)
    execution.db = fresh_db
    execution.projects = ProjectStore(fresh_db)
    run = {"run_id": "cg1.run.method-access", "project_id": created["project_id"]}
    receipt = execution._materialize_method_hard_lock(run, fresh_db)
    assert receipt["primary_method_id"] == "METHOD-002"
    assert execution._materialize_method_hard_lock(run, fresh_db) == receipt
    state = NonAspectAuthorityService(fresh_db).get_state(created["project_id"])
    assert state["primary_method_id"] == "METHOD-002"
    evidence = next(row for row in state["access_source_records"] if row["authority_type"] == "method_access")
    assert evidence["route_type"] == internal["route_type"]
    assert evidence["source_reference"] == internal["source_reference"]
    assert evidence["method_registry_commitment_sha256"] == internal["method_registry_commitment_sha256"]


def test_custom_method_route_requires_and_persists_owner_explanation(catalog_environment):
    service = NonAspectAuthorityService(catalog_environment["db"])
    method = next(row for row in service.method_catalog(initial_creation=True)["records"] if row["method_id"] == "METHOD-002")
    custom = next(row for row in method["method_planning"]["owner_route_options"] if row["typed_route"] == "CUSTOM_DOCUMENTED_ROUTE")
    with pytest.raises(FoundryError) as exc:
        service.resolve_initial_method_access("METHOD-002", route_choice=custom["choice_id"], owner_annotation=" ")
    assert exc.value.code == "CHARACTER_METHOD_CUSTOM_EXPLANATION_REQUIRED"
    plan = service.resolve_initial_method_access(
        "METHOD-002", route_choice=custom["choice_id"], owner_annotation="Taught by a wandering archivist.",
    )
    assert plan["route_type"] == "CUSTOM_DOCUMENTED_ROUTE"
    assert plan["owner_annotation"] == "Taught by a wandering archivist."
    assert plan["source_route_sha256"] == custom["source_route_sha256"]


def test_owner_connection_test_uses_deepseek_mock_and_never_returns_secret(fresh_db):
    observed = {}

    def handler(request: httpx.Request) -> httpx.Response:
        observed["authorization"] = request.headers.get("authorization")
        observed["body"] = json.loads(request.content)
        return httpx.Response(200, json={
            "choices": [{"message": {"content": '{"connection":"ok"}'}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
        })

    secret = "test-" + "k" * 19  # synthetic key; built so no literal credential assignment appears
    service = AIProviderService(fresh_db, transport=httpx.MockTransport(handler), secret_store=InMemorySecretStore(secret))
    service.configure(
        enabled=True, model="deepseek-v4-flash", thinking_mode="disabled", max_output_tokens=1024,
        timeout_seconds=30, data_sharing_acknowledged=True, acknowledged_by="Owner Test",
    )
    assert service.status()["readiness_state"] == "CONNECTION_NOT_TESTED"
    assert service.status()["ready"] is False
    result = service.test_connection()
    assert result["status"] == "PASS" and result["secret_returned"] is False
    assert service.status()["readiness_state"] == "READY"
    assert service.status()["ready"] is True
    assert secret not in json.dumps(result)
    assert observed["authorization"] == f"Bearer {secret}"
    assert observed["body"]["model"] == "deepseek-v4-flash"
