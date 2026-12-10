from __future__ import annotations

import io
import json
from pathlib import Path
import zipfile

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api import create_app
from app.core import FoundryError, Settings, canonical_json, sha256_bytes, sha256_file
from app.models import (
    FinalCharacterApprovalChallengeRequest,
    FinalCharacterApproveRequest,
    FinalCharacterMaterializeRequest,
)
from security.local_identity import DeterministicTestPrincipalProvider


ROOT = Path(__file__).resolve().parents[1]
PROJECT_ID = "project.final-character.api"


@pytest.mark.parametrize(
    ("model", "required"),
    [
        (FinalCharacterApprovalChallengeRequest, {"ttl_seconds": 300}),
        (
            FinalCharacterApproveRequest,
            {"challenge_id": "challenge.api", "nonce": "nonce.api"},
        ),
        (
            FinalCharacterMaterializeRequest,
            {"review_record_id": "final-review." + "a" * 64},
        ),
    ],
)
def test_final_character_mutations_forbid_server_owned_fields(model, required) -> None:
    with pytest.raises(ValidationError):
        model(
            **required,
            path="/tmp/client-controlled",
            binding={"candidate_sha256": "b" * 64},
            provider="client-provider",
            evidence_id="client-evidence",
        )


def test_final_character_api_routes_are_typed_and_share_bound_dependencies(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = create_app(
        Settings.from_env(ROOT, tmp_path / "data"),
        principal_provider=DeterministicTestPrincipalProvider(),
    )
    workflow = app.state.final_character_workflow
    factory_authoring = app.state.factory_authoring

    assert workflow.principal_provider is app.state.principal_provider
    assert factory_authoring.principal_provider is app.state.principal_provider
    assert factory_authoring.final_character_workflow is workflow
    assert factory_authoring.integrity is workflow.integrity

    dispatch: dict[str, tuple[object, ...]] = {}

    def fake_preview(project_id: str) -> dict[str, str]:
        dispatch["preview"] = (project_id,)
        return {"status": "NOT_READY", "project_id": project_id}

    def fake_challenge(project_id: str, ttl_seconds: int = 300) -> dict[str, object]:
        dispatch["challenge"] = (project_id, ttl_seconds)
        return {"status": "ISSUED", "project_id": project_id}

    def fake_approve(project_id: str, challenge_id: str, nonce: str) -> dict[str, str]:
        dispatch["approve"] = (project_id, challenge_id, nonce)
        return {"status": "APPROVED", "project_id": project_id}

    def fake_materialize(project_id: str, review_record_id: str) -> dict[str, str]:
        dispatch["materialize"] = (project_id, review_record_id)
        return {"status": "MATERIALIZED", "project_id": project_id}

    monkeypatch.setattr(
        workflow,
        "preview_current_triplet",
        fake_preview,
    )
    monkeypatch.setattr(
        workflow,
        "issue_review_challenge",
        fake_challenge,
    )
    monkeypatch.setattr(
        workflow,
        "approve_current_triplet",
        fake_approve,
    )
    monkeypatch.setattr(
        workflow,
        "materialize_current_triplet",
        fake_materialize,
    )

    expected_paths = {
        f"/api/characters/{{project_id}}/factory-workspace/final-character/{suffix}"
        for suffix in ("preview", "approval-challenge", "approve", "materialize")
    }
    assert expected_paths <= {route.path for route in app.routes}

    headers = {"x-foundry-token": app.state.session_token}
    with TestClient(app) as client:
        assert client.get(
            f"/api/characters/{PROJECT_ID}/factory-workspace/final-character/preview"
        ).status_code == 200

        assert client.post(
            f"/api/characters/{PROJECT_ID}/factory-workspace/final-character/approval-challenge",
            headers=headers,
            json={"ttl_seconds": 300, "path": "/tmp/ignored"},
        ).status_code == 422
        assert client.post(
            f"/api/characters/{PROJECT_ID}/factory-workspace/final-character/approval-challenge",
            headers=headers,
            json={"ttl_seconds": 321},
        ).status_code == 200

        assert client.post(
            f"/api/characters/{PROJECT_ID}/factory-workspace/final-character/approve",
            headers=headers,
            json={
                "challenge_id": "challenge.api",
                "nonce": "nonce.api",
                "binding": {"candidate_sha256": "b" * 64},
                "reviewer": "client-reviewer",
                "evidence_id": "client-evidence",
            },
        ).status_code == 422
        assert client.post(
            f"/api/characters/{PROJECT_ID}/factory-workspace/final-character/approve",
            headers=headers,
            json={"challenge_id": "challenge.api", "nonce": "nonce.api"},
        ).status_code == 200

        assert client.post(
            f"/api/characters/{PROJECT_ID}/factory-workspace/final-character/materialize",
            headers=headers,
            json={
                "review_record_id": "final-review." + "a" * 64,
                "output_root": "/tmp/ignored",
            },
        ).status_code == 422
        assert client.post(
            f"/api/characters/{PROJECT_ID}/factory-workspace/final-character/materialize",
            headers=headers,
            json={"review_record_id": "final-review." + "a" * 64},
        ).status_code == 200

    assert dispatch == {
        "preview": (PROJECT_ID,),
        "challenge": (PROJECT_ID, 321),
        "approve": (PROJECT_ID, "challenge.api", "nonce.api"),
        "materialize": (PROJECT_ID, "final-review." + "a" * 64),
    }


def test_final_character_api_redacts_foundry_error_paths_but_keeps_diagnostics(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = create_app(
        Settings.from_env(ROOT, tmp_path / "data"),
        principal_provider=DeterministicTestPrincipalProvider(),
    )
    workflow = app.state.final_character_workflow
    secret = tmp_path / "private" / "nested" / "server-file.json"
    secret.parent.mkdir(parents=True)
    secret.write_text("diagnostic fixture\n", encoding="utf-8")
    message = f"review store failed at {secret}"
    details = {
        "path": str(secret),
        "nested": {"cause": f"retrying {secret}", "paths": [str(secret), {"again": str(secret)}]},
    }

    def fail(_project_id: str, _ttl_seconds: int = 300) -> dict[str, object]:
        raise FoundryError("FINAL_CHARACTER_REVIEW_STORE_INVALID", message, details=details, status_code=409)

    monkeypatch.setattr(workflow, "issue_review_challenge", fail)
    route = f"/api/characters/{PROJECT_ID}/factory-workspace/final-character/approval-challenge"
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.post(
            route,
            headers={"x-foundry-token": app.state.session_token},
            json={"ttl_seconds": 300},
        )

    assert response.status_code == 409
    assert str(secret) not in response.text
    body = response.json()
    assert body["error"]["code"] == "FINAL_CHARACTER_REVIEW_STORE_INVALID"
    assert body["error"]["message"] == "review store failed at <server-path>"
    assert body["error"]["details"] == {
        "path": "<server-path>",
        "nested": {"cause": "retrying <server-path>", "paths": ["<server-path>", {"again": "<server-path>"}]},
    }
    with app.state.db.connection() as conn:
        row = conn.execute(
            "SELECT message, details_json FROM recent_errors WHERE code=? ORDER BY error_id DESC LIMIT 1",
            ("FINAL_CHARACTER_REVIEW_STORE_INVALID",),
        ).fetchone()
    assert row is not None
    assert str(secret) in row["message"]
    assert str(secret) in row["details_json"]


def test_final_character_api_redacts_unexpected_error_paths_but_keeps_diagnostics(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = create_app(
        Settings.from_env(ROOT, tmp_path / "data"),
        principal_provider=DeterministicTestPrincipalProvider(),
    )
    workflow = app.state.final_character_workflow
    secret = tmp_path / "private" / "unexpected" / "server-file.json"
    secret.parent.mkdir(parents=True)
    secret.write_text("diagnostic fixture\n", encoding="utf-8")

    def fail(_project_id: str, _review_record_id: str) -> dict[str, object]:
        raise RuntimeError(f"unexpected failure at {secret} and {secret / 'child.json'}")

    monkeypatch.setattr(workflow, "materialize_current_triplet", fail)
    route = f"/api/characters/{PROJECT_ID}/factory-workspace/final-character/materialize"
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.post(
            route,
            headers={"x-foundry-token": app.state.session_token},
            json={"review_record_id": "final-review." + "a" * 64},
        )

    assert response.status_code == 500
    assert str(secret) not in response.text
    body = response.json()
    assert body["error"]["code"] == "UNEXPECTED_ERROR"
    assert body["error"]["message"] == "An unexpected local application error occurred."
    assert body["error"]["details"] == "unexpected failure at <server-path> and <server-path>"
    with app.state.db.connection() as conn:
        row = conn.execute(
            "SELECT message FROM recent_errors WHERE code=? ORDER BY error_id DESC LIMIT 1",
            ("UNEXPECTED_ERROR",),
        ).fetchone()
    assert row is not None
    assert str(secret) in row["message"]


def test_gm_screen_export_status_export_and_download_end_to_end(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Drive the real gm-export routes through TestClient.

    Only the upstream character sheet is stubbed; the portable-package
    audit, the GM export copy and the download FileResponse are the app's.
    """
    from character_sheet.service import CharacterSheetService

    def zip_bytes(members: dict[str, bytes]) -> bytes:
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for name, data in members.items():
                archive.writestr(name, data)
        return buffer.getvalue()

    identity = {
        "event_count": 1,
        "event_head_hash": "e" * 64,
        "replay_state_hash": "f" * 64,
        "content_lock_hash": "c" * 64,
        "canonical_project_hash": "d" * 64,
    }
    embedded_project = zip_bytes(
        {
            "manifest.json": canonical_json(
                {"project_id": PROJECT_ID, "latest_event_hash": identity["event_head_hash"],
                 "state_hash": identity["replay_state_hash"],
                 "content_lock_hash": identity["content_lock_hash"],
                 "canonical_project_hash": identity["canonical_project_hash"],
                 "event_count": identity["event_count"]}
            ).encode("utf-8"),
            "project.json": canonical_json({"revision": 8}).encode("utf-8"),
        }
    )
    members = {
        "PACKAGE_MANIFEST.json": canonical_json(
            {"schema_version": "TianxiaFoundry.PortableCharacterPackage.v1",
             "canonical_project_export": "source/Character_Project.tianxia-project.zip",
             "canonical_project_export_sha256": sha256_bytes(embedded_project),
             "project_id": PROJECT_ID, "project_revision": 8, **identity}
        ).encode("utf-8"),
        "READINESS.json": canonical_json({"gm_export_available": True}).encode("utf-8"),
        "Tianxia_GM_Character_Model_v1.json": canonical_json(
            {"schema_version": "Tianxia_GM_Character_Model_v1",
             "identity": {"display_name": "Synthetic Candidate"}}
        ).encode("utf-8"),
        "Tianxia_GM_Character_View_Model_v2.json": canonical_json({"schema_version": "v2"}).encode("utf-8"),
        "Character_Master_Ledger.json": canonical_json(
            {"character": {"name": "Synthetic Candidate"}}
        ).encode("utf-8"),
        "source/Character_Project.tianxia-project.zip": embedded_project,
    }
    members["SHA256SUMS.txt"] = "".join(
        f"{sha256_bytes(data)}  {name}\n" for name, data in sorted(members.items())
    ).encode("utf-8")
    package_bytes = zip_bytes(members)

    settings = Settings.from_env(ROOT, tmp_path / "data")
    portable_dir = settings.data_dir / "portable_characters" / PROJECT_ID
    portable_dir.mkdir(parents=True)
    verified_package = portable_dir / "verified_GM_Screen.zip"
    verified_package.write_bytes(package_bytes)
    (portable_dir / "current.json").write_text(
        canonical_json(
            {"status": "GM_SCREEN_SOURCE_CONSUMER_VERIFIED",
             "package_path": str(verified_package),
             "package_sha256": sha256_file(verified_package),
             "native_or_interactive_acceptance": "NOT_RUN", "combat": "NOT_ATTEMPTED"}
        ),
        encoding="utf-8",
    )

    def fake_sheet(_service, project_id, *, compact=False):
        assert project_id == PROJECT_ID
        return {
            "name": "Synthetic Candidate",
            "build_status": "CHARACTER_SHEET_READY",
            "gm_export": {"available": True, "blockers": []},
        }

    monkeypatch.setattr(CharacterSheetService, "sheet", fake_sheet)
    app = create_app(
        settings, principal_provider=DeterministicTestPrincipalProvider(),
    )
    route_paths = {route.path for route in app.routes}
    assert {
        "/api/characters/{project_id}/gm-export/status",
        "/api/characters/{project_id}/gm-export",
        "/api/characters/{project_id}/gm-export/download",
    } <= route_paths

    filename = "covgmexp1_GM_Screen.zip"
    with TestClient(app) as client:
        status_response = client.get(f"/api/characters/{PROJECT_ID}/gm-export/status")
        assert status_response.status_code == 200
        status = status_response.json()
        assert status["project_id"] == PROJECT_ID
        assert status["available"] is True
        assert status["blockers"] == []
        assert status["readiness"] == "GM_READY_SOURCE_VERIFIED"
        assert status["source_consumer_verified"] is True
        assert status["verified_package"]["sha256"] == sha256_file(verified_package)

        export_response = client.post(
            f"/api/characters/{PROJECT_ID}/gm-export",
            headers={"x-foundry-token": app.state.session_token},
            json={"filename": filename},
        )
        assert export_response.status_code == 200
        exported = export_response.json()
        assert exported["exported"] is True
        assert exported["project_id"] == PROJECT_ID
        assert exported["filename"] == filename
        assert exported["sha256"] == sha256_file(verified_package)
        assert exported["bytes"] == len(package_bytes)
        assert exported["entry_count"] == len(members)
        assert exported["checksum_count"] == len(members) - 1
        assert exported["readiness"] == "GM_READY_SOURCE_VERIFIED"
        assert exported["download_url"] == (
            f"/api/characters/{PROJECT_ID}/gm-export/download?filename={filename}"
        )
        exported_path = (
            settings.exports_dir / "CharacterBuilder" / "GM_Screen_Characters" / filename
        )
        assert exported_path.read_bytes() == package_bytes

        download_response = client.get(exported["download_url"])
        assert download_response.status_code == 200
        assert download_response.headers["content-type"].startswith("application/zip")
        assert filename in download_response.headers["content-disposition"]
        assert sha256_bytes(download_response.content) == exported["sha256"]
        with zipfile.ZipFile(io.BytesIO(download_response.content)) as archive:
            assert set(archive.namelist()) == set(members)
            manifest = json.loads(archive.read("PACKAGE_MANIFEST.json"))
            assert manifest["schema_version"] == "TianxiaFoundry.PortableCharacterPackage.v1"
            assert manifest["project_id"] == PROJECT_ID
            assert manifest["project_revision"] == 8
            ledger = json.loads(archive.read("Character_Master_Ledger.json"))
            assert ledger["character"]["name"] == "Synthetic Candidate"
            model = json.loads(archive.read("Tianxia_GM_Character_Model_v1.json"))
            assert model["identity"]["display_name"] == "Synthetic Candidate"
