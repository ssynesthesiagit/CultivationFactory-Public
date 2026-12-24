from __future__ import annotations

from copy import deepcopy
from types import SimpleNamespace
from pathlib import Path

import pytest

from app.core import canonical_json, sha256_file
import character_creation.production_release as production_release_module
from character_creation.production_release import CharacterProductionReleaseAdapter
from factory_authoring.command5_profile import CharacterGMCommand5Profile
from portable_character.service import (
    GM_MODEL_NAME,
    GM_VIEW_NAME,
    _normalise_display_container,
)



PROJECT_ID = "project.reviewed-overlay"
PROJECT_REVISION = 7


def _refresh_checksums(root: Path) -> None:
    files = {
        path.relative_to(root).as_posix(): sha256_file(path)
        for path in sorted(root.rglob("*"))
        if path.is_file() and path.name != "SHA256SUMS.txt"
    }
    (root / "SHA256SUMS.txt").write_text(
        "\n".join(f"{digest}  {relative}" for relative, digest in files.items()) + "\n",
        encoding="utf-8",
    )


def _service() -> CharacterGMCommand5Profile:
    return object.__new__(CharacterGMCommand5Profile)


def _state_validation_service(
    tmp_path: Path, *, gm_export: object, gm_classification: str = "OWNER_RATIFIED_GM_AUTHORING",
) -> CharacterGMCommand5Profile:
    base = tmp_path / "state-base"
    (base / "Command_4").mkdir(parents=True)
    manifest = {
        "project_id": PROJECT_ID,
        "project_revision": PROJECT_REVISION,
        "workspace_status": "FACTORY_COMMAND_1_TO_4_WORKSPACE_COMPLETE",
        "required_training_source_coverage": ["training.record.1"],
        "character_sheet_sha256": "sheet-sha",
    }
    manifest["gm_authoring_profile"] = {"classification": gm_classification}
    (base / "Workspace_Manifest.json").write_text(canonical_json(manifest), encoding="utf-8")
    (base / "Command_4/Training_Sources.json").write_text(
        canonical_json({"training_sources": [{"record_ids": ["training.record.1"]}]}), encoding="utf-8"
    )
    (base / "Command_4/Composite_Playbooks.json").write_text(canonical_json({"playbooks": []}), encoding="utf-8")
    (base / "Command_4/Dao_I_Ching_GM_Authoring.json").write_text(
        canonical_json({
            "classification": gm_classification,
            "dao": {"mechanical_effects": []},
            "i_ching": {"mechanical_effects": []},
        }),
        encoding="utf-8",
    )
    (base / "Command_4/Descriptive_AI_Behavior.json").write_text(
        canonical_json({"not_executable_controller_policy": True, "controller_policy_registered": False}),
        encoding="utf-8",
    )
    (base / "Validation").mkdir()
    (base / "Validation/C2B2_Workspace.validation.json").write_text(canonical_json({"valid": True}), encoding="utf-8")
    _refresh_checksums(base)

    sheet_response = {
        "owner_character_sheet": {},
        "readiness": {
            "advancement": "ADVANCEMENT_READY",
            "character_sheet": "CHARACTER_SHEET_READY",
            "combat": "NOT_ATTEMPTED",
        },
        "gm_export": gm_export,
        "sheet_artifact": {"sha256": "sheet-sha"},
    }
    service = _service()
    service.select_profile = lambda _profile_id: ({"profile_id": "CHARACTER_GM_MODEL"}, "p" * 64)
    service.projects = SimpleNamespace(get_project=lambda _project_id: {"project": {"project_id": PROJECT_ID, "revision": PROJECT_REVISION}})
    service.sheets = SimpleNamespace(sheet=lambda _project_id: sheet_response)
    service._workspace_identity = lambda _project_id: (
        {"workspace_sha256": "sealed-state", "workspace_id": "workspace-state"},
        base,
        manifest,
    )
    return service


def test_provisional_gm_guidance_does_not_block_the_command4_profile(tmp_path: Path) -> None:
    """Owner ruling 2026-09-13: a build that passes the inner gates is not held for GM authoring."""
    legacy_export = {"available": False, "blockers": ["pending"]}
    service = _state_validation_service(
        tmp_path, gm_export=legacy_export, gm_classification="PROVISIONAL_GM_GUIDANCE",
    )
    result = service.validate_command4(PROJECT_ID)
    assert result["valid"] is True
    assert result["diagnostics"] == []
    assert result["gm_guidance_status"] == "PROVISIONAL"
    assert result["gm_export_available"] is False
    # Ratified guidance keeps its own status; nothing else changes.
    service = _state_validation_service(tmp_path / "ratified", gm_export=legacy_export)
    assert service.validate_command4(PROJECT_ID)["gm_guidance_status"] == "OWNER_RATIFIED"


def _production_compile_harness(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    authoring_receipt: dict,
) -> tuple[CharacterProductionReleaseAdapter, dict[str, object]]:
    calls: dict[str, object] = {"command5": 0, "command6": 0, "factory_build": 0, "events": []}
    package = tmp_path / "portable.zip"
    package.write_bytes(b"portable-package")
    workspace = tmp_path / "command5-workspace"
    workspace.mkdir()

    class FakeProfile:
        def __init__(self, _db: object, *, factory_root: Path):
            calls["factory_root"] = factory_root

        def validate_command4(self, *_args: object, **_kwargs: object) -> dict:
            raise AssertionError("production compile must not prevalidate Command 4")

        def command5(self, project_id: str, **kwargs: object) -> dict:
            calls["command5"] = int(calls["command5"]) + 1
            calls["events"].append("command5")
            return {
                "project_id": project_id,
                "workspace": str(workspace),
                "candidate_sha256": "c" * 64,
                "gm_model_sha256": "m" * 64,
                "character_gm_command4": {"valid": True, "source": "command5"},
            }

    class FakeFactoryAuthoring:
        def __init__(self, _db: object):
            pass

        def build(self, _project_id: str) -> dict:
            calls["factory_build"] = int(calls["factory_build"]) + 1
            calls["events"].append("factory_build")
            return authoring_receipt

    class FakeVerifier:
        def __init__(self, *_args: object, **_kwargs: object):
            pass

        def command6(self, *_args: object, **_kwargs: object) -> dict:
            calls["command6"] = int(calls["command6"]) + 1
            return {
                "portable_character_zip": str(package),
            }

    monkeypatch.setattr(production_release_module, "CharacterGMCommand5Profile", FakeProfile)
    monkeypatch.setattr(production_release_module, "FactoryAuthoringWorkspaceService", FakeFactoryAuthoring)
    monkeypatch.setattr(production_release_module, "ProjectionVerifier", FakeVerifier)

    adapter = object.__new__(CharacterProductionReleaseAdapter)
    adapter.db = SimpleNamespace(settings=SimpleNamespace(root_dir=tmp_path))
    adapter.portable = SimpleNamespace(
        audit=lambda _package: {
            "sha256": "a" * 64,
            "member_inventory": [],
            "member_inventory_sha256": "b" * 64,
            "checksum_manifest": {},
            "crc_validation": {},
        }
    )
    adapter.readiness = lambda: {"ready": True, "factory": {"factory_root": str(tmp_path / "factory-root")}}
    return adapter, calls


def test_production_default_path_builds_once_before_command5_and_uses_exact_receipt(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    default_receipt = {"valid": True, "source": "factory-authoring", "nested": {"values": ["sealed"]}}
    adapter, calls = _production_compile_harness(tmp_path, monkeypatch, authoring_receipt=default_receipt)
    result = adapter.compile("project.reviewed-overlay", output_root=tmp_path / "release")
    assert calls["events"] == ["factory_build", "command5"]
    assert calls["factory_build"] == 1
    assert calls["command5"] == 1
    assert result["factory_authoring"] is default_receipt


def test_display_normalization_keeps_source_model_and_typed_none_metadata(tmp_path: Path) -> None:
    source = {
        "schema": "Tianxia_GM_Character_Model_v2",
        "equipment_resources_states": {
            "equipment": {"state": "none", "reason": "No equipment"},
            "resources": {"stamina": {"definitions": [{"resource_id": "stamina", "current": 1}]}},
            "states": {"status": "none", "typed_definitions": []},
        },
    }
    before = deepcopy(source)
    display = _normalise_display_container(source)
    assert source == before
    assert display["equipment_resources_states"]["equipment"] == []
    assert display["equipment_resources_states"]["equipment_none_state"]["state"] == "none"
    assert display["equipment_resources_states"]["resources"] == [{"resource_id": "stamina", "current": 1}]
    assert display["equipment_resources_states"]["states"] == []
    assert display["metadata"]["display_normalization_only"] is True


def test_display_normalization_uses_schema_identifier_for_source_path() -> None:
    view = {
        "schema": "Tianxia_GM_Character_View_Model_v2",
        "schema_version": "2.0.0",
        "equipment_resources_states": {},
    }
    model = {
        "schema": "Tianxia_GM_Character_Model_v2",
        "schema_version": "2.0.0",
        "equipment_resources_states": {},
    }

    assert _normalise_display_container(view)["metadata"]["source_model_path"] == (
        f"source/C2B3_{GM_VIEW_NAME}"
    )
    assert _normalise_display_container(model)["metadata"]["source_model_path"] == (
        f"source/C2B3_{GM_MODEL_NAME}"
    )


def test_command5_v1_keeps_typed_source_container_for_default_models(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    (workspace / "Command_4").mkdir(parents=True)
    for name, value in {
        "Training_Sources.json": {"training_sources": []},
        "Composite_Playbooks.json": {"playbooks": []},
        "Dao_I_Ching_GM_Authoring.json": {
            "classification": "OWNER_RATIFIED_GM_AUTHORING",
            "dao": {"mechanical_effects": []},
            "i_ching": {"mechanical_effects": []},
        },
        "Descriptive_AI_Behavior.json": {
            "not_executable_controller_policy": True,
            "controller_policy_registered": False,
        },
    }.items():
        (workspace / "Command_4" / name).write_text(canonical_json(value), encoding="utf-8")
    source_snapshot = {
        "identity": {"character_id": "c1"},
        "ability_scores_and_statistics": {"primary_resource": {"resource_id": "qi", "current": 2}},
        "explicit_none_systems": {
            "equipment": {"state": "none", "source_backed": True, "reason": "No equipment"},
            "foundation": {"state": "none", "source_backed": True},
            "method": {"state": "none", "source_backed": True},
            "manuals": {"state": "none", "source_backed": True},
            "forged_techniques": {"state": "none", "source_backed": True},
            "immortal_arts": {"state": "none", "source_backed": True},
        },
        "selected_record_sections": {},
        "advancement_history": {"levels": []},
        "current_cl": 5,
    }
    sheet_response = {
        "owner_character_sheet": source_snapshot,
        "sheet_artifact": {"sha256": "s" * 64},
    }
    profile = _service()
    gm_model, view, _tabs = profile._models(
        project={"project_id": PROJECT_ID, "revision": PROJECT_REVISION},
        sheet_response=sheet_response,
        workspace_root=workspace,
        workspace_status={"workspace_sha256": "w" * 64},
        profile={"profile_version": "test"},
        profile_contract_sha="p" * 64,
        command4={"status": "PASS"},
    )
    assert source_snapshot["ability_scores_and_statistics"]["primary_resource"] == {"resource_id": "qi", "current": 2}
    for model in (gm_model, view):
        ers = model["equipment_resources_states"]
        assert ers["equipment"] == {"state": "none", "source_backed": True, "reason": "No equipment"}
        assert ers["resources"] == {"qi_maximum": {"resource_id": "qi", "current": 2}}
        assert ers["states"] == {"status": "PENDING_COMBAT_EXECUTION", "typed_definitions": []}
    display_ers = profile._display_resource_container(source_snapshot)
    assert display_ers["equipment"] == []
    assert display_ers["equipment_none_state"]["state"] == "none"
    assert display_ers["resources"] == [{"resource_id": "qi", "current": 2}]
