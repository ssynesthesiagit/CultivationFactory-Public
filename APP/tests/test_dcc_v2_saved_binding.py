"""Saved v2 route bindings remain readable when new runs use v3."""
from pathlib import Path
import json

from fastapi.testclient import TestClient
from app.api import create_app
from app.core import Database, Settings, canonical_json, sha256_json
from character_creation.creative_controller import (
    DETERMINISTIC_CREATIVE_CONTROLLER, build_active_controller_route_binding,
    build_route_binding,
)
from character_creation.creative_controller.route_persistence import build_controller_event

ROOT = Path(__file__).resolve().parents[1]


def _db(tmp_path: Path) -> Database:
    db = Database(Settings.from_env(ROOT, tmp_path / "data"))
    db.migrate()
    now = "2026-09-02T00:00:00Z"
    with db.transaction() as conn:
        conn.execute(
            """INSERT INTO projects(
               project_id,working_name,status,revision,created_at,updated_at,
               target_factory_version,target_candidate_schema_version,target_gm_screen_version,
               catalog_build_hash,quality_target,project_json,
               compatibility_projection_status,compile_status,consumer_verification_status)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                "p",
                "P",
                "draft",
                0,
                now,
                now,
                "x",
                "x",
                "x",
                None,
                "x",
                canonical_json({"project_id": "p", "revision": 0}),
                "x",
                "x",
                "x",
            ),
        )
    return db


def _run(db: Database, run_id: str, *, request: dict | None = None) -> None:
    now = "2026-09-02T00:00:00Z"
    with db.transaction() as conn:
        conn.execute(
            """INSERT INTO character_creation_runs(
               run_id,project_id,starting_revision,execution_mode,idempotency_key,
               request_json,status,created_at,updated_at)
               VALUES(?,?,?,?,?,?,?,?,?)""",
            (
                run_id,
                "p",
                0,
                "MANUAL_CHAT",
                f"key-{run_id}",
                canonical_json(request or {}),
                "WAITING_FOR_RESPONSE",
                now,
                now,
            ),
        )


class _Projects:
    def __init__(self, db: Database):
        self.db = db

    def get_project(self, project_id: str) -> dict:
        with self.db.connection() as conn:
            row = conn.execute(
                "SELECT revision,project_json FROM projects WHERE project_id=?",
                (project_id,),
            ).fetchone()
        project = json.loads(row["project_json"])
        project["revision"] = row["revision"]
        project.setdefault("content_lock", {"lock_hash": "a" * 64})
        return {"project": project}


class _Provider:
    def __init__(self) -> None:
        self.status_calls = 0

    def status(self) -> dict:
        self.status_calls += 1
        raise AssertionError("the inactive DCC route must not inspect provider readiness")


class _ActiveProvider(_Provider):
    """Static selected-AI seam; every transport-shaped method is forbidden."""

    def __init__(self, identity_sha256: str = "c" * 64, *, available: bool = True) -> None:
        super().__init__()
        self.identity_sha256 = identity_sha256
        self.available = available
        self.identity_calls = 0
        self.complete_calls = 0

    def selected_ai_identity(self) -> dict[str, str | None]:
        self.identity_calls += 1
        if not self.available:
            return {
                "selected_ai_identity_sha256": None,
                "selected_ai_identity_state": "UNAVAILABLE_WITHOUT_PROVIDER_INVOCATION",
            }
        return {
            "selected_ai_identity_sha256": self.identity_sha256,
            "selected_ai_identity_state": "AVAILABLE_STATIC",
        }

    def complete_json(self, *_args: object, **_kwargs: object) -> None:
        self.complete_calls += 1
        raise AssertionError("active DCC start must not invoke provider transport")


def _active_stub_service(db: Database) -> tuple[object, _ActiveProvider]:
    from character_creation.service import CharacterCreationExecutionService

    provider = _ActiveProvider()
    service = CharacterCreationExecutionService(
        db,
        stage1=None,
        provider=provider,
        project_store=_Projects(db),
        owner_principal="route-test-owner",
    )

    def complete(_project_id: str, *_args: object, controller_route: str, **_kwargs: object) -> dict:
        binding = (
            build_active_controller_route_binding(provider=provider)
            if controller_route == DETERMINISTIC_CREATIVE_CONTROLLER
            else build_route_binding(controller_route, provider=provider)
        )
        request = {
            "schema": "TianxiaFoundry.CharacterCreationPlanRequest.v3",
            "project_id": "p",
            "project_revision": 0,
            "content_lock_hash": "a" * 64,
            "controller_route": controller_route,
            "controller_route_binding": binding,
        }
        request["request_sha256"] = service.request_payload_sha256(request)
        return request

    service._complete_request = complete
    return service, provider




def test_saved_v2_binding_list_read_and_new_v3_run(tmp_path: Path) -> None:
    db = _db(tmp_path)
    service, provider = _active_stub_service(db)
    unsigned = build_active_controller_route_binding(provider=provider)
    unsigned.pop("binding_sha256")
    unsigned.update({
        "schema": "TianxiaFoundry.ControllerRouteBinding.v2",
        "version": 2,
        "publication_receipt_sha256": "1" * 64,
        "content_snapshot_sha256": "2" * 64,
        "semantic_authority_bundle_sha256": "3" * 64,
        "source_rights_authority_sha256": "4" * 64,
    })
    binding = {**unsigned, "binding_sha256": sha256_json(unsigned)}
    request = {
        "schema": "TianxiaFoundry.CharacterCreationPlanRequest.v3",
        "project_id": "p", "project_revision": 0, "content_lock_hash": "a" * 64,
        "controller_route": DETERMINISTIC_CREATIVE_CONTROLLER,
        "controller_route_binding": binding,
    }
    request["request_sha256"] = service.request_payload_sha256(request)
    _run(db, "saved-v2", request=request)
    timestamp = "2026-09-02T00:00:00Z"
    state_hash = sha256_json({
        "schema": "TianxiaFoundry.ControllerRouteState.v1",
        "run_id": "saved-v2", "project_id": "p",
        "route_mode": binding["route_mode"], "activation_policy": binding["activation_policy"],
        "binding_sha256": binding["binding_sha256"], "state": "AUTHORITY_FROZEN",
    })
    event = build_controller_event(
        run_id="saved-v2", project_id="p", route_binding_sha256=binding["binding_sha256"],
        ordinal=1, event_type="ROUTE_BOUND", previous_event_sha256=None,
        subject_sha256=binding["binding_sha256"], state_sha256_before=state_hash,
        state_sha256_after=state_hash,
        payload={"route_mode": binding["route_mode"], "state": "AUTHORITY_FROZEN"},
        created_at=timestamp,
    )
    with db.transaction() as conn:
        conn.execute(
            "INSERT INTO dcc_controller_run_bindings(run_id,project_id,route_mode,binding_json,binding_sha256,request_sha256,state,created_at) VALUES(?,?,?,?,?,?,?,?)",
            ("saved-v2", "p", binding["route_mode"], canonical_json(binding),
             binding["binding_sha256"], request["request_sha256"], "INACTIVE", timestamp),
        )
        columns = ("event_id", "run_id", "project_id", "route_binding_sha256", "ordinal",
                   "event_type", "previous_event_sha256", "subject_sha256", "state_sha256_before",
                   "state_sha256_after", "event_sha256", "created_at")
        conn.execute(
            "INSERT INTO dcc_controller_events(" + ",".join(columns) + ",event_json) VALUES(" +
            ",".join("?" for _ in range(len(columns) + 1)) + ")",
            tuple(event[column] for column in columns) + (canonical_json(event),),
        )
    app = create_app(db.settings)
    with TestClient(app) as client:
        listing = client.get("/api/projects/p/character-creation/runs")
        assert listing.status_code == 200, listing.text
        assert any(run["run_id"] == "saved-v2" for run in listing.json()["runs"])
        single = client.get("/api/character-creation/runs/saved-v2")
        assert single.status_code == 200, single.text
        assert single.json()["run_id"] == "saved-v2"

    created = service.start(
        "p",
        execution_mode="STANDARD_API",
        idempotency_key="new-v3-run-123",
        controller_route=DETERMINISTIC_CREATIVE_CONTROLLER,
    )
    new_id = created["run_id"]
    with db.connection() as conn:
        new_binding = json.loads(conn.execute(
            "SELECT binding_json FROM dcc_controller_run_bindings WHERE run_id=?", (new_id,)
        ).fetchone()[0])
    assert new_binding["schema"] == "TianxiaFoundry.ControllerRouteBinding.v3"
    assert new_binding["version"] == 3
