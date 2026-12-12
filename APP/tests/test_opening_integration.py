from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.api import create_app
from app.core import Database, FoundryError, Settings
from opening_ui import server as server_module
from opening_ui.server import CampaignService, UiError
from portable_character.level0 import BACKGROUND_ID, SOURCE_PACK_RELATIVE, build_mortal_level0_package
import portable_character.service as portable_service_module
from portable_character.service import PortableCharacterPackageService
from product_bootstrap import ProductBootstrapService
from services.factory_dm_v0.gameplay.character_adapter import admission_from_trusted_portable_package
from services.factory_dm_v0.gameplay.models import EngineError
from services.factory_dm_v0.gameplay.profile import identity, manifest, validate_profile
from services.factory_dm_v0.gameplay.trusted_producer import AUTHORITY_PACK_PATH, audit_exact_package


APP_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def mortal_package(tmp_path_factory: pytest.TempPathFactory) -> Path:
    output = tmp_path_factory.mktemp("opening-package") / "mortal.zip"
    report = build_mortal_level0_package(
        output,
        character_id="opening-integration-mortal",
        display_name="Opening Integration Mortal",
    )
    assert report["valid"] is True
    return output


def service(tmp_path: Path, package: Path, *, allow_local_tests: bool = False) -> CampaignService:
    return CampaignService(
        data_root=tmp_path / "campaign",
        package_path=package,
        allow_local_tests=allow_local_tests,
    )


def test_current_creator_package_is_freshly_audited_and_admitted(mortal_package: Path) -> None:
    checked = audit_exact_package(mortal_package)
    assert checked["manifest"]["build_profile"] == "MORTAL_LEVEL0_SOURCE_VALIDATED"
    assert checked["authority"]["identity"]["cultivation_level"] == 0
    assert all(value == 0 for value in checked["authority"]["paths"]["attainment"].values())

    admission = admission_from_trusted_portable_package(str(mortal_package))
    assert admission["authority_kind"] == "validated_portable_export"
    assert admission["character_id"] == "opening-integration-mortal"
    assert admission["contract"]["profile"] == identity()
    assert admission["portable_evidence"]["authority_pack_sha256"] == sha256(
        (APP_ROOT / AUTHORITY_PACK_PATH).read_bytes()
    ).hexdigest()

    wrong_profile_digest = manifest()
    wrong_profile_digest["digest"] = "0" * 64
    with pytest.raises(EngineError) as failure:
        validate_profile(wrong_profile_digest)
    assert failure.value.code == "PROFILE_OR_HANDLER_MISMATCH"


def test_mortal_level0_preview_is_valid_but_opening_only(tmp_path: Path, mortal_package: Path) -> None:
    settings = Settings.from_env(APP_ROOT, tmp_path / "factory-data")
    ProductBootstrapService(settings).run()
    preview = PortableCharacterPackageService(Database(settings)).preview_for_factory(mortal_package)

    assert preview["package_valid"] is True
    assert preview["environment_ready"] is True
    assert preview["can_import"] is False
    assert preview["blocking_prerequisites"] == [{
        "code": "MORTAL_LEVEL0_OPENING_ONLY",
        "message": "This valid mortal level-0 package is available through the server-owned /opening route; ordinary Character import requires a complete project package.",
    }]
    assert "/opening" in preview["owner_message"]
    assert "complete project package" in preview["owner_message"]


def _database_rows(db: Database) -> dict[str, list[tuple[object, ...]]]:
    with db.connection() as conn:
        table_names = [
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
            ).fetchall()
        ]
        quoted = {name: name.replace('"', '""') for name in table_names}
        return {
            name: [tuple(row) for row in conn.execute(f'SELECT * FROM "{quoted[name]}"').fetchall()]
            for name in table_names
        }


def test_mortal_level0_direct_import_is_opening_only_and_non_mutating(
    tmp_path: Path, mortal_package: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = Settings.from_env(APP_ROOT, tmp_path / "factory-data")
    ProductBootstrapService(settings).run()
    db = Database(settings)
    importer = PortableCharacterPackageService(db)
    before = _database_rows(db)

    def unexpected_product_readiness(*_args, **_kwargs):
        pytest.fail("opening-only import must reject before product readiness or project work")

    monkeypatch.setattr(portable_service_module.ProductReadinessService, "report", unexpected_product_readiness)
    with pytest.raises(FoundryError) as failure:
        importer.import_into_factory(mortal_package)

    assert failure.value.code == "MORTAL_LEVEL0_OPENING_ONLY"
    assert failure.value.status_code == 409
    assert _database_rows(db) == before


def test_namespaced_route_uses_app_session_and_server_authority(
    tmp_path: Path, mortal_package: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TIANXIA_OPENING_PACKAGE", str(mortal_package))
    settings = Settings.from_env(APP_ROOT, tmp_path / "factory-data")
    app = create_app(settings)

    with TestClient(app) as client:
        assert client.get("/").status_code == 200
        assert "/opening" in client.get("/").text
        assert client.get("/opening").status_code == 200
        session = client.get("/api/opening/session")
        assert session.status_code == 200
        assert session.json()["configured"] is True
        token = client.get("/api/session").json()["token"]

        denied = client.post("/api/opening/launch", json={}, headers={"X-Foundry-Token": "wrong"})
        assert denied.status_code == 403
        assert denied.json()["error"]["code"] == "CSRF_TOKEN_REQUIRED"

        launched = client.post("/api/opening/launch", json={}, headers={"X-Foundry-Token": token})
        assert launched.status_code == 200
        state = launched.json()["state"]
        assert state["actor"]["hp"] == 7
        assert "paths" not in state["actor"]
        profile = app.state.opening_runtime.service.controller.view()["gameplay"]["profile"]
        assert profile == manifest()

        forged = client.post(
            "/api/opening/action",
            json={
                "action": "take_starter_item",
                "request_id": "opening-forged",
                "expected_revision": state["revision"],
                "actor_id": "other",
            },
            headers={"X-Foundry-Token": token},
        )
        assert forged.status_code == 400
        assert forged.json()["error"]["code"] == "INVALID_REQUEST_FIELDS"

        accepted = client.post(
            "/api/opening/action",
            json={
                "action": "take_starter_item",
                "request_id": "opening-route-take",
                "expected_revision": state["revision"],
            },
            headers={"X-Foundry-Token": token},
        )
        assert accepted.status_code == 200
        assert accepted.json()["state"]["inventory"][0]["instance_id"] == "starter-token"


def test_save_pointer_failure_keeps_canonical_state_retryable(tmp_path: Path, mortal_package: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    campaign = service(tmp_path, mortal_package)
    initial = campaign.launch()["state"]
    original_atomic = server_module._atomic_json
    failed = {"value": True}

    def fail_latest(path: Path, value: dict) -> None:
        if path == campaign.latest_path and failed["value"]:
            failed["value"] = False
            raise OSError("injected pointer write failure")
        original_atomic(path, value)

    monkeypatch.setattr(server_module, "_atomic_json", fail_latest)
    with pytest.raises(UiError) as failure:
        campaign.action({
            "action": "take_starter_item",
            "request_id": "opening-save-retry",
            "expected_revision": initial["revision"],
        })
    assert failure.value.code == "SAVE_FAILED"
    assert campaign.player_projection()["revision"] == initial["revision"]
    assert campaign.player_projection()["inventory"] == []
    assert len(list(campaign.revisions_root.glob("event-*"))) >= 2

    monkeypatch.setattr(server_module, "_atomic_json", original_atomic)
    retry = campaign.action({
        "action": "take_starter_item",
        "request_id": "opening-save-retry",
        "expected_revision": initial["revision"],
    })
    assert retry["duplicate"] is False
    assert retry["state"]["inventory"] == [{
        "instance_id": "starter-token", "label": "Woven gate token", "quantity": 1,
    }]
    reopened = service(tmp_path, mortal_package)
    assert reopened.player_projection() == retry["state"]


def test_request_log_failure_recovers_controller_receipt_after_reopen(
    tmp_path: Path, mortal_package: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    campaign = service(tmp_path, mortal_package)
    initial = campaign.launch()["state"]
    original_atomic = server_module._atomic_json
    failed = {"value": True}

    def fail_request_log(path: Path, value: dict) -> None:
        if path == campaign.requests_path and failed["value"]:
            failed["value"] = False
            raise OSError("injected request-log write failure")
        original_atomic(path, value)

    monkeypatch.setattr(server_module, "_atomic_json", fail_request_log)
    first = campaign.action({
        "action": "take_starter_item",
        "request_id": "opening-request-log-retry",
        "expected_revision": initial["revision"],
    })
    assert first["duplicate"] is False
    assert first["request_log_persisted"] is False

    monkeypatch.setattr(server_module, "_atomic_json", original_atomic)
    reopened = service(tmp_path, mortal_package)
    recovered = reopened.action({
        "action": "take_starter_item",
        "request_id": "opening-request-log-retry",
        "expected_revision": initial["revision"],
    })
    assert recovered["duplicate"] is True
    assert recovered["state"] == first["state"]


# Run the server-owned selection, admission and replay in a new interpreter each
# time; an in-process profile cache could hide source drift.
_RUN_OPENING = """\
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path.cwd()))
from app.core import Settings
from opening_ui.integration import OpeningRuntime
from opening_ui.server import UiError
from services.factory_dm_v0.gameplay.character_adapter import AdmissionError, admission_from_trusted_portable_package

operation, data_dir, package = sys.argv[1], Path(sys.argv[2]), sys.argv[3]
try:
    if operation == "admission":
        admission_from_trusted_portable_package(package)
        value = {"admitted": True}
    else:
        value = {"state": OpeningRuntime(Settings.from_env(Path.cwd(), data_dir)).call(operation)["state"]}
except (UiError, AdmissionError) as exc:
    print(json.dumps({"ok": False, "code": exc.code, "message": str(exc)}))
    sys.exit(3)
print(json.dumps({"ok": True, "value": value}))
"""


def _run(install: Path, data_dir: Path, operation: str, package: Path) -> dict[str, Any]:
    completed = subprocess.run(
        [sys.executable, "-I", "-B", "-c", _RUN_OPENING, operation, str(data_dir), str(package)],
        cwd=install, text=True, capture_output=True, timeout=180,
    )
    try:
        payload = json.loads(completed.stdout)
    except json.JSONDecodeError:
        raise AssertionError(f"{operation} produced no result: {completed.stderr[-2000:]}")
    return {**payload, "exit_code": completed.returncode}


def _scratch_install(destination: Path) -> Path:
    install = destination / "APP"
    install.mkdir()
    for entry in APP_ROOT.iterdir():
        target = install / entry.name
        if entry.name in {"catalog", "portable_character", "services"}:
            shutil.copytree(entry, target, ignore=shutil.ignore_patterns("__pycache__"))
        elif entry.is_dir():
            # Unchanged, read-only resources need not be copied into scratch.
            target.symlink_to(entry, target_is_directory=True)
        else:
            shutil.copy2(entry, target)
    return install


def _campaign(data_dir: Path, *, source: Path | None = None) -> Path:
    """Lay out the one server-discovered package under a campaign data dir."""

    package_dir = data_dir / "portable_characters" / "test-mortal"
    if source is None:
        package_dir.mkdir(parents=True)
        package = package_dir / "current.zip"
        build_mortal_level0_package(package, character_id="test-mortal", display_name="Test Mortal")
        (package_dir / "current.json").write_text(
            json.dumps({"package_sha256": sha256(package.read_bytes()).hexdigest()}), encoding="utf-8",
        )
        return package
    data_dir.mkdir(parents=True)
    shutil.copytree(source / "portable_characters", package_dir.parent)
    return package_dir / "current.zip"


def test_opening_admission_and_save_bind_data_not_source(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TIANXIA_OPENING_PACKAGE", raising=False)
    monkeypatch.delenv("FACTORY_OPENING_UI_PACKAGE", raising=False)
    install = _scratch_install(tmp_path)
    saved = tmp_path / "saved"
    package = _campaign(saved)

    launched = _run(install, saved, "launch", package)
    assert launched["ok"] is True, launched
    state = launched["value"]["state"]

    # Source bytes with no effect on the authority data must not invalidate the
    # save or admission: an edit to any pinned producer file used to make main
    # refuse a package it had just accepted.
    for relative in ("portable_character/service.py", "services/factory_dm_v0/gameplay/rules.py"):
        with (install / relative).open("ab") as source_file:
            source_file.write(b"\n# Source bytes changed; no data changed.\n")

    reopened = _run(install, saved, "reopen", package)
    assert reopened["ok"] is True, reopened
    assert reopened["value"]["state"] == state

    # A new campaign can still be admitted after the same source-only edits.
    fresh = tmp_path / "fresh"
    fresh_package = _campaign(fresh, source=saved)
    assert _run(install, fresh, "launch", fresh_package)["ok"] is True

    # Different authority data is refused by the check that re-derives the whole
    # level-0 authority with the installed producer.
    pack = install / SOURCE_PACK_RELATIVE
    authority = json.loads(pack.read_bytes())
    authority["records"][BACKGROUND_ID]["stage2_authority"]["ability_adjustment"]["cap"] += 1
    pack.write_text(json.dumps(authority), encoding="utf-8")

    refused = _run(install, saved, "admission", package)
    assert refused["exit_code"] != 0
    assert refused["code"] == "PORTABLE_EXPORT_TRUST_FAILED"
    assert "LEVEL0_DERIVED_AUTHORITY_MISMATCH" in refused["message"]

    # A save made from the previous data is refused, not silently replayed.
    assert _run(install, saved, "reopen", package)["code"] == "OPENING_CAMPAIGN_UNAVAILABLE"
