from __future__ import annotations

import json
import io
import re
import shutil
import zipfile
from copy import deepcopy
from types import SimpleNamespace
from pathlib import Path

import pytest

from app.core import FoundryError, canonical_json, sha256_bytes, sha256_file, sha256_json
import factory_authoring.command5_profile as command5_profile_module
import character_creation.production_release as production_release_module
from character_creation.production_release import CharacterProductionReleaseAdapter
from factory_authoring.command4_provider import Command4ProviderAuthoring
from factory_authoring.command5_profile import CharacterGMCommand5Profile, R2K_REQUIRED_SIDECAR_NAMES
from portable_character.service import (
    GM_MODEL_NAME,
    GM_VIEW_NAME,
    LEGACY_GM_MODEL_NAME,
    PortableCharacterPackageService,
    _normalise_display_container,
)

from tests.command4_provider_fixture_support import synthetic_field_domains, with_fixture_mechanics


PROJECT_ID = "project.reviewed-overlay"
PROJECT_REVISION = 7
_SCOPE = "Command 4 action-authoring execution surface only; no global combat readiness claim."
_OMIT_COMMAND4_RECEIPT = object()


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


def _tree_hash(root: Path) -> str:
    files = {
        path.relative_to(root).as_posix(): sha256_file(path)
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }
    return sha256_json(files)


def _overlay_fixture(
    tmp_path: Path,
    *,
    candidate_count: int = 11,
    procedure_index: int | None = 3,
) -> tuple[Path, Path, dict]:
    base = tmp_path / "base"
    (base / "Command_4").mkdir(parents=True)
    (base / "Workspace_Manifest.json").write_text(
        canonical_json({
            "project_id": PROJECT_ID,
            "project_revision": PROJECT_REVISION,
            "workspace_status": "FACTORY_COMMAND_1_TO_4_WORKSPACE_COMPLETE",
        }),
        encoding="utf-8",
    )
    candidates = []
    unresolved = []
    action_number = 0
    for index in range(1, candidate_count + 1):
        is_procedure = procedure_index == index
        if is_procedure:
            record_id = "procedure.record.1"
        else:
            action_number += 1
            record_id = f"action.record.{action_number}"
        action_type = "procedure" if is_procedure else "action"
        action_id = "action." + sha256_json({"record_id": record_id})[:24]
        source_text = (
            f"#### {'Procedure' if is_procedure else 'Action'} {index}\n"
            f"Action Type: {'Procedure' if is_procedure else 'Action'}\n"
            f"Cost: None\nRange: Self\nTarget: Self\nRoll: No roll\n"
            f"Effect: A complete {'procedure' if is_procedure else 'action'} effect.\n"
            "Failure: No failure\nDuration: Instantaneous\nLimit: No limit\nCounterplay: No counterplay"
        )
        candidates.append(with_fixture_mechanics({
            "action_id": action_id,
            "action_type": action_type,
            "bucket": action_type,
            "counterplay": "No counterplay",
            "cost": "None",
            "duration": "Instantaneous",
            "effect": f"A complete {'procedure' if is_procedure else 'action'} effect.",
            "failure": "No failure",
            "full_description": source_text,
            "limit": "No limit",
            "missing_fields": [],
            "name": f"{'Procedure' if is_procedure else 'Action'} {index}",
            "range": "Self",
            "record_id": record_id,
            "resource_costs": [],
            "resource_gains": [],
            "resource_requirements": [],
            "roll_save_check": "No roll",
            "source_packet_ids": [f"packet.synthetic.{index}"],
            "target": "Self",
            "timing": "Action",
        }))
        unresolved.append({"action_id": action_id, "missing_fields": [], "record_id": record_id})
    (base / "Command_4/Action_Authoring_Candidates.json").write_text(
        canonical_json({
            "schema_version": "TianxiaFoundry.Command4ActionAuthoringCandidates.v1",
            "candidates": candidates,
        }),
        encoding="utf-8",
    )
    (base / "Command_4/Complete_Action_Surface.json").write_text(
        canonical_json({
            "schema_version": "TianxiaFoundry.Command4CompleteActionSurface.v1",
            "unresolved": unresolved,
        }),
        encoding="utf-8",
    )
    _refresh_checksums(base)
    authoring = Command4ProviderAuthoring(workspace_root=base)
    prepared = authoring.prepare(PROJECT_ID)
    response_sha256 = "d" * 64
    response = {
        "schema": authoring.response_schema,
        "request_sha256": prepared["request_sha256"],
        "source_workspace_sha256": prepared["source_workspace_sha256"],
        "quotes": [],
        "signature_loadout_record_ids": [
            str(row["record_id"])
            for row in prepared["candidates"]
            if row.get("action_type") != "procedure"
        ][:10],
    }
    validated = authoring._validate_response(prepared, response)
    surface = authoring._surface(prepared, validated, response_sha256)
    workspace_sha256 = prepared["source_workspace_sha256"]

    overlay = tmp_path / "overlay"
    shutil.copytree(base, overlay)
    request_sha256 = prepared["request_sha256"]
    (overlay / "Command_4/Complete_Action_Surface.json").write_text(canonical_json(surface), encoding="utf-8")
    (overlay / "Command_4/Provider_Action_Authoring_Audit.json").write_text(
        canonical_json({
            "execution_authority": True,
            "global_combat_readiness": False,
            "provider_id": "local",
            "purpose": "factory_command4_action_authoring",
            "request_sha256": request_sha256,
            "response_sha256": response_sha256,
            "schema": "TianxiaFoundry.Command4ProviderAudit.v1",
            "source_workspace_sha256": workspace_sha256,
        }),
        encoding="utf-8",
    )
    (overlay / "Validation").mkdir()
    (overlay / "Validation/Command4_Provider.validation.json").write_text(
        canonical_json({
            "execution_authority": True,
            "request_sha256": request_sha256,
            "response_sha256": response_sha256,
            "schema": "TianxiaFoundry.Command4ProviderAuthoringEvidence.v1",
            "valid": True,
        }),
        encoding="utf-8",
    )
    overlay_id = sha256_json({
        "request_sha256": request_sha256,
        "response_sha256": response_sha256,
        "source_workspace_sha256": workspace_sha256,
    })
    (overlay / "Command4_Provider_Overlay_Manifest.json").write_text(
        canonical_json({
            "overlay_id": overlay_id,
            "request_sha256": request_sha256,
            "response_sha256": response_sha256,
            "schema": "TianxiaFoundry.Command4ProviderOverlayManifest.v1",
            "scope": _SCOPE,
            "source_workspace_sha256": workspace_sha256,
        }),
        encoding="utf-8",
    )
    _refresh_checksums(overlay)
    return base, overlay, surface


def _service() -> CharacterGMCommand5Profile:
    return object.__new__(CharacterGMCommand5Profile)


def _deterministic_overlay_fixture(tmp_path: Path) -> tuple[Path, Path]:
    base, _unused_overlay, _surface = _overlay_fixture(tmp_path)
    result = Command4ProviderAuthoring(workspace_root=base).materialize_deterministic(
        PROJECT_ID,
        tmp_path / "deterministic-output",
    )
    return base, Path(result["overlay_path"])


def _validate_fixture_overlay(service: CharacterGMCommand5Profile, base: Path, overlay: Path) -> tuple[Path, dict]:
    manifest = json.loads((base / "Workspace_Manifest.json").read_text(encoding="utf-8"))
    return service._validate_reviewed_overlay(
        PROJECT_ID,
        project={"revision": PROJECT_REVISION},
        workspace_status={"workspace_sha256": _tree_hash(base)},
        base_workspace=base,
        base_manifest=manifest,
        reviewed_overlay_root=overlay,
    )


def _rebind_overlay_request(overlay: Path, request_sha256: str, *, deterministic: bool) -> None:
    manifest_path = overlay / "Command4_Provider_Overlay_Manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    response_sha256 = manifest["response_sha256"]
    source_workspace_sha256 = manifest["source_workspace_sha256"]
    identity = {
        "source_workspace_sha256": source_workspace_sha256,
        "request_sha256": request_sha256,
        "response_sha256": response_sha256,
    }
    if deterministic:
        identity["resolution_mode"] = "deterministic_closed_world"
    manifest["request_sha256"] = request_sha256
    manifest["overlay_id"] = sha256_json(identity)
    manifest_path.write_text(canonical_json(manifest), encoding="utf-8")
    for relative in (
        "Command_4/Provider_Action_Authoring_Audit.json",
        "Validation/Command4_Provider.validation.json",
    ):
        path = overlay / relative
        value = json.loads(path.read_text(encoding="utf-8"))
        value["request_sha256"] = request_sha256
        path.write_text(canonical_json(value), encoding="utf-8")
    surface_path = overlay / "Command_4/Complete_Action_Surface.json"
    surface = json.loads(surface_path.read_text(encoding="utf-8"))
    surface["request_sha256"] = request_sha256
    surface["provenance"]["request_sha256"] = request_sha256
    surface_path.write_text(canonical_json(surface), encoding="utf-8")
    _refresh_checksums(overlay)


def test_reviewed_overlay_consumes_materialize_deterministic_output(tmp_path: Path) -> None:
    base, overlay = _deterministic_overlay_fixture(tmp_path)
    result_root, receipt = _validate_fixture_overlay(_service(), base, overlay)
    assert result_root == overlay.resolve()
    assert receipt["provider_id"] == "server_deterministic"
    assert receipt["record_count"] == 11
    manifest = json.loads((overlay / "Command4_Provider_Overlay_Manifest.json").read_text(encoding="utf-8"))
    assert manifest["overlay_id"] == overlay.name
    assert manifest["resolution_mode"] == "deterministic_closed_world"


def test_reviewed_overlay_accepts_exact_rederived_legacy_provider_request(tmp_path: Path) -> None:
    base, overlay, _surface = _overlay_fixture(tmp_path)
    prepared = Command4ProviderAuthoring(workspace_root=base).prepare(PROJECT_ID)
    legacy_request = prepared["legacy_provider_request_sha256"]
    assert legacy_request != prepared["request_sha256"]
    assert "legacy_provider_request_sha256" not in prepared["prompt_text"]
    assert "legacy_provider_request_sha256" not in canonical_json(prepared["response_schema"])
    _rebind_overlay_request(overlay, legacy_request, deterministic=False)
    _result_root, receipt = _validate_fixture_overlay(_service(), base, overlay)
    assert receipt["request_sha256"] == legacy_request


def test_reviewed_overlay_rejects_legacy_request_for_under_ten_provider_domain(tmp_path: Path) -> None:
    base, overlay, _surface = _overlay_fixture(tmp_path, candidate_count=9)
    prepared = Command4ProviderAuthoring(workspace_root=base).prepare(PROJECT_ID)
    assert len(prepared["signature_loadout_eligible_record_ids"]) == 8
    _rebind_overlay_request(overlay, prepared["legacy_provider_request_sha256"], deterministic=False)
    with pytest.raises(FoundryError) as error:
        _validate_fixture_overlay(_service(), base, overlay)
    assert error.value.code == "CHARACTER_GM_REVIEWED_OVERLAY_SOURCE_MISMATCH"
    assert error.value.details["eligible_action_count"] == 8
    assert error.value.details["loadout_count"] == 8


def test_reviewed_overlay_rejects_forged_legacy_request_identity(tmp_path: Path) -> None:
    base, overlay, _surface = _overlay_fixture(tmp_path)
    _rebind_overlay_request(overlay, "f" * 64, deterministic=False)
    with pytest.raises(FoundryError) as error:
        _validate_fixture_overlay(_service(), base, overlay)
    assert error.value.code == "CHARACTER_GM_REVIEWED_OVERLAY_SOURCE_MISMATCH"


def test_reviewed_overlay_deterministic_mode_requires_current_request_identity(tmp_path: Path) -> None:
    base, overlay = _deterministic_overlay_fixture(tmp_path)
    prepared = Command4ProviderAuthoring(workspace_root=base).prepare(PROJECT_ID)
    _rebind_overlay_request(overlay, prepared["legacy_provider_request_sha256"], deterministic=True)
    with pytest.raises(FoundryError) as error:
        _validate_fixture_overlay(_service(), base, overlay)
    assert error.value.code == "CHARACTER_GM_REVIEWED_OVERLAY_SOURCE_MISMATCH"


@pytest.mark.parametrize("mutation", ["provider_id_only", "missing_marker", "mixed_marker"])
def test_reviewed_overlay_deterministic_provenance_is_complete_and_agreeing(tmp_path: Path, mutation: str) -> None:
    base, overlay = _deterministic_overlay_fixture(tmp_path)
    deterministic_only = {"finish_reason", "resolution_mode", "provider_calls", "model", "usage"}
    paths = [
        overlay / "Command4_Provider_Overlay_Manifest.json",
        overlay / "Command_4/Provider_Action_Authoring_Audit.json",
        overlay / "Validation/Command4_Provider.validation.json",
    ]
    surface_path = overlay / "Command_4/Complete_Action_Surface.json"
    if mutation == "provider_id_only":
        for path in paths:
            value = json.loads(path.read_text(encoding="utf-8"))
            for key in deterministic_only:
                value.pop(key, None)
            path.write_text(canonical_json(value), encoding="utf-8")
        surface = json.loads(surface_path.read_text(encoding="utf-8"))
        for key in deterministic_only:
            surface["provenance"].pop(key, None)
        surface_path.write_text(canonical_json(surface), encoding="utf-8")
    elif mutation == "missing_marker":
        value = json.loads(paths[-1].read_text(encoding="utf-8"))
        value.pop("resolution_mode", None)
        paths[-1].write_text(canonical_json(value), encoding="utf-8")
    else:
        value = json.loads(paths[-1].read_text(encoding="utf-8"))
        value["resolution_mode"] = "provider"
        paths[-1].write_text(canonical_json(value), encoding="utf-8")
    _refresh_checksums(overlay)
    with pytest.raises(FoundryError) as error:
        _validate_fixture_overlay(_service(), base, overlay)
    assert error.value.code in {
        "CHARACTER_GM_REVIEWED_OVERLAY_MANIFEST_INVALID",
        "CHARACTER_GM_REVIEWED_OVERLAY_AUDIT_INVALID",
        "CHARACTER_GM_REVIEWED_OVERLAY_VALIDATION_INVALID",
        "CHARACTER_GM_REVIEWED_OVERLAY_SURFACE_INVALID",
    }


def test_reviewed_overlay_rejects_claimed_deterministic_non_singleton_domain(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    base, overlay = _deterministic_overlay_fixture(tmp_path)
    from factory_authoring import command4_provider as command4_provider_module

    surface_path = overlay / "Command_4/Complete_Action_Surface.json"
    surface = json.loads(surface_path.read_text(encoding="utf-8"))
    surface["actions"][0]["authoring_field_packets"]["effect"] = {
        "value": "First complete source-backed effect.",
        "authority": "provider",
        "evidence": None,
    }
    surface_path.write_text(canonical_json(surface), encoding="utf-8")
    _refresh_checksums(overlay)

    original_prepare = command4_provider_module.Command4ProviderAuthoring.prepare

    def forged_prepare(authoring: Command4ProviderAuthoring, project_id: str) -> dict:
        prepared = original_prepare(authoring, project_id)
        candidate = prepared["candidates"][0]
        candidate["fixture_mechanics"]["fields"]["effect"] = [
            "First complete source-backed effect.",
            "Second complete source-backed effect.",
        ]
        candidate["effect"] = None
        candidate["missing_fields"] = ["effect"]
        prepared["provider_authorable_fields_by_record_id"][candidate["record_id"]] = ["effect"]
        record_id = candidate["record_id"]
        domain = command4_provider_module._provider_field_domain(candidate, "effect")
        prepared["provider_field_domains_by_record_id"][record_id]["effect"] = domain
        prepared["provider_field_domain_bindings_by_record_id"][record_id] = {
            **command4_provider_module._field_domain_identity(candidate),
            "fields": {"effect": domain["options"]},
            "option_records": {"effect": domain["option_records"]},
            "selection_tokens": {"effect": domain["selection_tokens"]},
            "token_to_option": {"effect": domain["token_to_option"]},
        }
        return prepared

    monkeypatch.setattr(command4_provider_module.Command4ProviderAuthoring, "prepare", forged_prepare)
    with pytest.raises(FoundryError) as error:
        _validate_fixture_overlay(_service(), base, overlay)
    assert error.value.code in {
        "CHARACTER_GM_REVIEWED_OVERLAY_SOURCE_INVALID",
        "CHARACTER_GM_REVIEWED_OVERLAY_SURFACE_INVALID",
    }


def test_reviewed_overlay_accepts_exact_surface_and_preserves_mid_ledger_procedure(tmp_path: Path) -> None:
    base, overlay, surface = _overlay_fixture(tmp_path)
    service = _service()
    manifest = json.loads((base / "Workspace_Manifest.json").read_text(encoding="utf-8"))
    result_root, provenance = service._validate_reviewed_overlay(
        PROJECT_ID,
        project={"revision": PROJECT_REVISION},
        workspace_status={"workspace_sha256": _tree_hash(base)},
        base_workspace=base,
        base_manifest=manifest,
        reviewed_overlay_root=overlay,
    )
    assert result_root == overlay.resolve()
    assert provenance["record_count"] == 11
    assert provenance["action_count"] == 10
    assert provenance["procedure_count"] == 1
    assert provenance["overlay_id"] == json.loads((overlay / "Command4_Provider_Overlay_Manifest.json").read_text())["overlay_id"]
    assert json.loads((overlay / "Command_4/Complete_Action_Surface.json").read_text()) == surface


@pytest.mark.parametrize("provider_id", ["local", "lemonade", "agent", "unsupported"])
def test_reviewed_overlay_provider_allowlist_preserves_agent_hash_binding(tmp_path: Path, provider_id: str) -> None:
    base, overlay, _ = _overlay_fixture(tmp_path)
    path = overlay / "Command_4/Provider_Action_Authoring_Audit.json"
    audit = json.loads(path.read_text())
    audit["provider_id"] = provider_id
    path.write_text(canonical_json(audit), encoding="utf-8")
    _refresh_checksums(overlay)
    if provider_id == "unsupported":
        with pytest.raises(FoundryError) as error:
            _validate_fixture_overlay(_service(), base, overlay)
        assert error.value.code == "CHARACTER_GM_REVIEWED_OVERLAY_AUDIT_INVALID"
        return
    result, provenance = _validate_fixture_overlay(_service(), base, overlay)
    assert result == overlay.resolve() and provenance["action_count"] == 10
    if provider_id == "agent":
        audit["request_sha256"] = "e" * 64
        path.write_text(canonical_json(audit), encoding="utf-8")
        _refresh_checksums(overlay)
        with pytest.raises(FoundryError) as error:
            _validate_fixture_overlay(_service(), base, overlay)
        assert error.value.code == "CHARACTER_GM_REVIEWED_OVERLAY_HASH_BINDING_INVALID"


@pytest.mark.parametrize("mutation", ["surface", "audit", "manifest"])
def test_reviewed_overlay_tamper_fails_closed(tmp_path: Path, mutation: str) -> None:
    base, overlay, _surface_value = _overlay_fixture(tmp_path)
    if mutation == "surface":
        changed = json.loads((overlay / "Command_4/Complete_Action_Surface.json").read_text())
        changed["global_combat_readiness"] = True
        (overlay / "Command_4/Complete_Action_Surface.json").write_text(canonical_json(changed), encoding="utf-8")
    elif mutation == "audit":
        changed = json.loads((overlay / "Command_4/Provider_Action_Authoring_Audit.json").read_text())
        changed["request_sha256"] = "e" * 64
        (overlay / "Command_4/Provider_Action_Authoring_Audit.json").write_text(canonical_json(changed), encoding="utf-8")
    else:
        changed = json.loads((overlay / "Command4_Provider_Overlay_Manifest.json").read_text())
        changed["source_workspace_sha256"] = "e" * 64
        (overlay / "Command4_Provider_Overlay_Manifest.json").write_text(canonical_json(changed), encoding="utf-8")
    _refresh_checksums(overlay)
    manifest = json.loads((base / "Workspace_Manifest.json").read_text(encoding="utf-8"))
    with pytest.raises(FoundryError):
        _service()._validate_reviewed_overlay(
            PROJECT_ID,
            project={"revision": PROJECT_REVISION},
            workspace_status={"workspace_sha256": _tree_hash(base)},
            base_workspace=base,
            base_manifest=manifest,
            reviewed_overlay_root=overlay,
        )


@pytest.mark.parametrize("mutation", ["request", "record", "source", "packet"])
def test_reviewed_overlay_forged_source_contract_fails_closed(tmp_path: Path, mutation: str) -> None:
    base, overlay, _surface_value = _overlay_fixture(tmp_path)
    surface_path = overlay / "Command_4/Complete_Action_Surface.json"
    surface = json.loads(surface_path.read_text())
    first = surface["actions"][0]
    record_id = first["record_id"]
    if mutation == "request":
        forged_request = "e" * 64
        manifest_path = overlay / "Command4_Provider_Overlay_Manifest.json"
        manifest = json.loads(manifest_path.read_text())
        manifest["request_sha256"] = forged_request
        manifest["overlay_id"] = sha256_json({
            "request_sha256": forged_request,
            "response_sha256": manifest["response_sha256"],
            "source_workspace_sha256": manifest["source_workspace_sha256"],
        })
        manifest_path.write_text(canonical_json(manifest), encoding="utf-8")
        for relative in (
            "Command_4/Provider_Action_Authoring_Audit.json",
            "Validation/Command4_Provider.validation.json",
        ):
            path = overlay / relative
            value = json.loads(path.read_text())
            value["request_sha256"] = forged_request
            path.write_text(canonical_json(value), encoding="utf-8")
        surface["request_sha256"] = forged_request
        surface["provenance"]["request_sha256"] = forged_request
    elif mutation == "record":
        first["name"] = "Forged record name"
    elif mutation == "source":
        forged_source = "f" * 64
        first["mechanics_sha256"] = forged_source
        surface["mechanics_sha256_by_record_id"][record_id] = forged_source
        surface["provenance"]["mechanics_sha256_by_record_id"][record_id] = forged_source
    else:
        first["source_rule_ids"] = ["packet.forged"]
        first["source_packet_ids"] = ["packet.forged"]
    surface_path.write_text(canonical_json(surface), encoding="utf-8")
    _refresh_checksums(overlay)
    manifest = json.loads((base / "Workspace_Manifest.json").read_text(encoding="utf-8"))
    with pytest.raises(FoundryError):
        _service()._validate_reviewed_overlay(
            PROJECT_ID,
            project={"revision": PROJECT_REVISION},
            workspace_status={"workspace_sha256": _tree_hash(base)},
            base_workspace=base,
            base_manifest=manifest,
            reviewed_overlay_root=overlay,
        )


def _symlink_or_skip(link: Path, target: Path, *, directory: bool = False) -> None:
    try:
        link.symlink_to(target, target_is_directory=directory)
    except OSError as exc:  # pragma: no cover - platform-specific test environment
        pytest.skip(f"symbolic links are unavailable: {exc}")


def test_reviewed_overlay_root_and_base_symlinks_fail_before_resolution(tmp_path: Path) -> None:
    base, overlay, _surface_value = _overlay_fixture(tmp_path)
    manifest = json.loads((base / "Workspace_Manifest.json").read_text())
    base_link = tmp_path / "base-link"
    _symlink_or_skip(base_link, base, directory=True)
    with pytest.raises(FoundryError) as base_error:
        _service()._validate_reviewed_overlay(
            PROJECT_ID,
            project={"revision": PROJECT_REVISION},
            workspace_status={"workspace_sha256": _tree_hash(base)},
            base_workspace=base_link,
            base_manifest=manifest,
            reviewed_overlay_root=overlay,
        )
    assert base_error.value.code == "CHARACTER_GM_REVIEWED_OVERLAY_BASE_SYMLINK"

    overlay_link = tmp_path / "overlay-link"
    _symlink_or_skip(overlay_link, overlay, directory=True)
    with pytest.raises(FoundryError) as overlay_error:
        _service()._validate_reviewed_overlay(
            PROJECT_ID,
            project={"revision": PROJECT_REVISION},
            workspace_status={"workspace_sha256": _tree_hash(base)},
            base_workspace=base,
            base_manifest=manifest,
            reviewed_overlay_root=overlay_link,
        )
    assert overlay_error.value.code == "CHARACTER_GM_REVIEWED_OVERLAY_SYMLINK"


def test_reviewed_overlay_nested_symlink_is_rejected(tmp_path: Path) -> None:
    base, overlay, _surface_value = _overlay_fixture(tmp_path)
    nested_link = overlay / "nested-link"
    _symlink_or_skip(nested_link, overlay / "Workspace_Manifest.json")
    manifest = json.loads((base / "Workspace_Manifest.json").read_text())
    with pytest.raises(FoundryError) as error:
        _service()._validate_reviewed_overlay(
            PROJECT_ID,
            project={"revision": PROJECT_REVISION},
            workspace_status={"workspace_sha256": _tree_hash(base)},
            base_workspace=base,
            base_manifest=manifest,
            reviewed_overlay_root=overlay,
        )
    assert error.value.code == "CHARACTER_GM_REVIEWED_OVERLAY_CHECKSUMS_INVALID"


def _state_validation_service(
    tmp_path: Path, *, gm_screen: str, gm_export: object, gm_classification: str = "OWNER_RATIFIED_GM_AUTHORING",
) -> tuple[CharacterGMCommand5Profile, Path]:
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
    verified = tmp_path / "verified-overlay"
    shutil.copytree(base, verified)
    input_overlay = tmp_path / "input-overlay"
    shutil.copytree(base, input_overlay)

    sheet_response = {
        "owner_character_sheet": {},
        "readiness": {
            "advancement": "ADVANCEMENT_READY",
            "character_sheet": "CHARACTER_SHEET_READY",
            "gm_screen": gm_screen,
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
    service._validate_reviewed_overlay = lambda *_args, **_kwargs: (
        verified,
        {"overlay_id": "a" * 64},
    )
    service._test_base_root = base
    service._test_verified_root = verified
    return service, input_overlay


@pytest.mark.parametrize(
    ("gm_screen", "gm_export"),
    [
        ("NOT_ATTEMPTED", {"available": True, "readiness": "NOT_ATTEMPTED", "source_consumer_verified": False, "blockers": []}),
        ("NOT_ATTEMPTED", {"available": False, "readiness": "NOT_ATTEMPTED", "source_consumer_verified": True, "blockers": ["pending"]}),
        ("GM_READY_SOURCE_VERIFIED", {"available": False, "readiness": "GM_READY_SOURCE_VERIFIED", "source_consumer_verified": True, "blockers": []}),
        ("GM_READY_SOURCE_VERIFIED", {"available": True, "readiness": "GM_READY_SOURCE_VERIFIED", "source_consumer_verified": False, "blockers": []}),
        ("GM_READY_SOURCE_VERIFIED", {"available": True, "readiness": "GM_READY_SOURCE_VERIFIED", "source_consumer_verified": True, "blockers": ["stale"]}),
        ("GM_READY_SOURCE_VERIFIED", {"available": True, "readiness": "GM_READY", "source_consumer_verified": True, "blockers": []}),
        ("GM_READY", {"available": True, "readiness": "GM_READY_SOURCE_VERIFIED", "source_consumer_verified": True, "blockers": []}),
    ],
)
def test_reviewed_overlay_rejects_partial_prior_consumer_states(
    tmp_path: Path,
    gm_screen: str,
    gm_export: dict[str, object],
) -> None:
    service, overlay = _state_validation_service(tmp_path, gm_screen=gm_screen, gm_export=gm_export)
    with pytest.raises(FoundryError) as error:
        service.validate_command4(PROJECT_ID, reviewed_overlay_root=overlay)
    assert error.value.code == "CHARACTER_GM_COMMAND4_BLOCKED"
    assert any(
        row.get("code") == "CHARACTER_GM_REVIEWED_OVERLAY_CONSUMER_STATE_INVALID"
        for row in (error.value.details or {}).get("diagnostics", [])
    )


@pytest.mark.parametrize(
    ("gm_screen", "gm_export", "context"),
    [
        ("NOT_ATTEMPTED", {"available": False, "readiness": "NOT_ATTEMPTED", "source_consumer_verified": False, "blockers": ["pending"]}, "legacy_not_attempted"),
        ("GM_READY_SOURCE_VERIFIED", {"available": True, "readiness": "GM_READY_SOURCE_VERIFIED", "source_consumer_verified": True, "blockers": []}, "prior_source_verified"),
    ],
)
def test_reviewed_overlay_accepts_only_complete_consumer_context(
    tmp_path: Path,
    gm_screen: str,
    gm_export: dict[str, object],
    context: str,
) -> None:
    service, overlay = _state_validation_service(tmp_path, gm_screen=gm_screen, gm_export=gm_export)
    result = service.validate_command4(PROJECT_ID, reviewed_overlay_root=overlay)
    assert result["valid"] is True
    assert result["gm_export_available"] is False
    assert result["reviewed_command4_overlay"]["overlay_id"] == "a" * 64
    assert CharacterGMCommand5Profile._reviewed_consumer_context({"gm_screen": gm_screen}, gm_export) == context


def test_provisional_gm_guidance_does_not_block_the_command4_profile(tmp_path: Path) -> None:
    """Owner ruling 2026-09-13: a build that passes the inner gates is not held for GM authoring."""
    legacy_export = {"available": False, "readiness": "NOT_ATTEMPTED", "source_consumer_verified": False, "blockers": ["pending"]}
    service, _overlay = _state_validation_service(
        tmp_path, gm_screen="NOT_ATTEMPTED", gm_export=legacy_export, gm_classification="PROVISIONAL_GM_GUIDANCE",
    )
    result = service.validate_command4(PROJECT_ID)
    assert result["valid"] is True
    assert result["diagnostics"] == []
    assert result["gm_guidance_status"] == "PROVISIONAL"
    assert result["gm_export_available"] is False
    # Ratified guidance keeps its own status; nothing else changes.
    service, _overlay = _state_validation_service(tmp_path / "ratified", gm_screen="NOT_ATTEMPTED", gm_export=legacy_export)
    assert service.validate_command4(PROJECT_ID)["gm_guidance_status"] == "OWNER_RATIFIED"


def test_default_command4_still_rejects_prior_consumer_context(tmp_path: Path) -> None:
    service, _overlay = _state_validation_service(
        tmp_path,
        gm_screen="GM_READY_SOURCE_VERIFIED",
        gm_export={"available": True, "readiness": "GM_READY_SOURCE_VERIFIED", "source_consumer_verified": True, "blockers": []},
    )
    with pytest.raises(FoundryError) as error:
        service.validate_command4(PROJECT_ID)
    assert error.value.code == "CHARACTER_GM_COMMAND4_BLOCKED"
    assert any(row.get("code") == "CHARACTER_GM_FALSE_CONSUMER_READINESS" for row in (error.value.details or {}).get("diagnostics", []))


def test_explicit_validation_reads_only_verified_overlay_content_root(tmp_path: Path) -> None:
    service, overlay = _state_validation_service(
        tmp_path,
        gm_screen="GM_READY_SOURCE_VERIFIED",
        gm_export={"available": True, "readiness": "GM_READY_SOURCE_VERIFIED", "source_consumer_verified": True, "blockers": []},
    )
    forged_training = {"training_sources": [{"record_ids": ["caller.forged"]}]}
    (service._test_base_root / "Command_4/Training_Sources.json").write_text(canonical_json(forged_training), encoding="utf-8")
    (overlay / "Command_4/Training_Sources.json").write_text(canonical_json(forged_training), encoding="utf-8")
    result = service.validate_command4(PROJECT_ID, reviewed_overlay_root=overlay)
    assert result["valid"] is True
    assert result["training_coverage_count"] == 1


def test_command5_consumes_one_detached_snapshot_after_input_mutation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    base, overlay, _surface_value = _overlay_fixture(tmp_path)
    manifest = json.loads((base / "Workspace_Manifest.json").read_text())
    service = _service()
    calls: dict[str, object] = {}
    service.select_profile = lambda _profile_id: ({}, "p" * 64)

    real_validate = service._validate_reviewed_overlay

    def validate_profile(
        project_id: str,
        *,
        profile_id: str,
        reviewed_overlay_root: Path | None = None,
        _workspace_snapshot: Path | None = None,
        _workspace_status_snapshot: dict | None = None,
        _workspace_manifest_snapshot: dict | None = None,
    ) -> dict:
        calls["profile_validation"] = (project_id, profile_id, reviewed_overlay_root)
        assert isinstance(reviewed_overlay_root, Path)
        assert reviewed_overlay_root.resolve() != overlay.resolve()
        changed = json.loads((overlay / "Command_4/Complete_Action_Surface.json").read_text())
        changed["actions"][0]["name"] = "mutated original after snapshot"
        (overlay / "Command_4/Complete_Action_Surface.json").write_text(canonical_json(changed), encoding="utf-8")
        _refresh_checksums(overlay)
        _verified_root, receipt = real_validate(
            project_id,
            project={"revision": PROJECT_REVISION},
            workspace_status=_workspace_status_snapshot or {"workspace_sha256": _tree_hash(base)},
            base_workspace=_workspace_snapshot or base,
            base_manifest=_workspace_manifest_snapshot or manifest,
            reviewed_overlay_root=reviewed_overlay_root,
        )
        return {"valid": True, "reviewed_command4_overlay": receipt}

    service.validate_command4 = validate_profile
    service.projects = SimpleNamespace(get_project=lambda _project_id: {"project": {"project_id": PROJECT_ID, "revision": PROJECT_REVISION}})
    service.sheets = SimpleNamespace(sheet=lambda _project_id: {"owner_character_sheet": {}})
    service._workspace_identity = lambda _project_id: (
        {"workspace_sha256": _tree_hash(base)},
        base,
        manifest,
    )
    def fake_build(project_id: str, **kwargs: object) -> dict:
        source = kwargs["source_workspace"]
        assert isinstance(source, Path)
        snapshot_surface = json.loads((source / "Command_4/Complete_Action_Surface.json").read_text())
        calls["snapshot_name"] = snapshot_surface["actions"][0]["name"]
        calls["source_workspace"] = source
        calls["reviewed_overlay"] = kwargs["reviewed_overlay"]
        return {"project_id": project_id, "reviewed_command4_overlay": kwargs["reviewed_overlay"]}

    service._command5_build_from_source = fake_build
    result = service.command5(PROJECT_ID, output_root=tmp_path / "command5", reviewed_overlay_root=overlay)
    assert result["project_id"] == PROJECT_ID
    assert calls["profile_validation"][0:2] == (PROJECT_ID, "CHARACTER_GM_MODEL")
    assert isinstance(calls["profile_validation"][2], Path)
    assert calls["snapshot_name"] != "mutated original after snapshot"
    assert isinstance(calls["source_workspace"], Path)
    assert not calls["source_workspace"].exists()
    assert not (tmp_path / "command5").exists()
    receipt = result["reviewed_command4_overlay"]
    staging_parent = calls["source_workspace"].parent

    def walk(value: object):
        if isinstance(value, dict):
            for key, item in value.items():
                yield key, item
                yield from walk(item)
        elif isinstance(value, list):
            for item in value:
                yield from walk(item)

    assert all(key not in {"overlay_path", "verified_snapshot_path"} for key, _item in walk(receipt))
    assert all(
        str(path) not in str(item)
        for _key, item in walk(receipt)
        for path in (staging_parent, calls["source_workspace"])
    )


def _production_compile_harness(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    command4_receipt: object,
    default_authoring_receipt: object | None = None,
) -> tuple[CharacterProductionReleaseAdapter, dict[str, object], object]:
    calls: dict[str, object] = {"command5": 0, "command6": 0, "factory_build": 0, "events": []}
    overlay = tmp_path / "reviewed-overlay"
    overlay.mkdir(parents=True)
    package = tmp_path / "portable.zip"
    package.write_bytes(b"portable-package")
    workspace = tmp_path / "command5-workspace"
    workspace.mkdir()
    command5_receipt = command4_receipt

    class FakeProfile:
        def __init__(self, _db: object, *, factory_root: Path):
            calls["factory_root"] = factory_root

        def validate_command4(self, *_args: object, **_kwargs: object) -> dict:
            raise AssertionError("explicit production compile must not prevalidate Command 4")

        def command5(self, project_id: str, **kwargs: object) -> dict:
            calls["command5"] = int(calls["command5"]) + 1
            calls["events"].append("command5")
            calls["command5_overlay"] = kwargs.get("reviewed_overlay_root")
            command5 = {
                "project_id": project_id,
                "workspace": str(workspace),
                "candidate_sha256": "c" * 64,
                "gm_model_sha256": "m" * 64,
            }
            if command5_receipt is not _OMIT_COMMAND4_RECEIPT:
                command5["character_gm_command4"] = command5_receipt
            return command5

    class FakeFactoryAuthoring:
        def __init__(self, _db: object):
            pass

        def build(self, _project_id: str) -> dict:
            calls["factory_build"] = int(calls["factory_build"]) + 1
            calls["events"].append("factory_build")
            if default_authoring_receipt is None:
                raise AssertionError("explicit production compile must not build the sealed base")
            return default_authoring_receipt

    class FakeVerifier:
        def __init__(self, *_args: object, **_kwargs: object):
            pass

        def command6(self, *_args: object, **_kwargs: object) -> dict:
            calls["command6"] = int(calls["command6"]) + 1
            return {
                "portable_character_zip": str(package),
                "consumer_report": {"status": "GM_SCREEN_SOURCE_CONSUMER_VERIFIED"},
            }

    class FakeSheet:
        def __init__(self, _db: object):
            pass

        def sheet(self, _project_id: str) -> dict:
            return {}

    monkeypatch.setattr(production_release_module, "CharacterGMCommand5Profile", FakeProfile)
    monkeypatch.setattr(production_release_module, "FactoryAuthoringWorkspaceService", FakeFactoryAuthoring)
    monkeypatch.setattr(production_release_module, "ProjectionVerifier", FakeVerifier)
    monkeypatch.setattr(production_release_module, "CharacterSheetService", FakeSheet)

    adapter = object.__new__(CharacterProductionReleaseAdapter)
    adapter.db = SimpleNamespace(settings=SimpleNamespace(root_dir=tmp_path))
    adapter.gm_export = SimpleNamespace(_gm_screen_root=lambda: tmp_path / "gm-root")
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
    adapter._command5_model_proof = lambda _command5: {}
    adapter._package_model_proof = lambda _package: {}
    adapter._clean_import_proof = lambda *_args, **_kwargs: {
        "first": {},
        "second": {},
        "character_sheet": {},
        "gm_model": {},
        "consumer": {},
        "combat": {},
    }
    return adapter, calls, overlay


def test_production_explicit_overlay_skips_build_and_derives_command5_receipt(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    command4_receipt = {"valid": True, "reviewed_command4_overlay": {"overlay_id": "a" * 64}, "nested": {"values": ["sealed"]}}
    adapter, calls, overlay = _production_compile_harness(tmp_path, monkeypatch, command4_receipt=command4_receipt)
    result = adapter.compile("project.reviewed-overlay", output_root=tmp_path / "release", reviewed_overlay_root=overlay)
    assert calls["command5"] == 1
    assert calls["command6"] == 1
    assert calls["command5_overlay"] == overlay
    assert result["factory_authoring"] == command4_receipt
    assert result["factory_authoring"] is not command4_receipt
    result["factory_authoring"]["nested"]["values"].append("release-only")
    assert command4_receipt["nested"]["values"] == ["sealed"]


@pytest.mark.parametrize("receipt_case", ["omitted", "none", "list", "string"])
def test_production_explicit_overlay_invalid_command5_receipt_fails_before_command6(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    receipt_case: str,
) -> None:
    receipt = {
        "omitted": _OMIT_COMMAND4_RECEIPT,
        "none": None,
        "list": [],
        "string": "not-an-object",
    }[receipt_case]
    adapter, calls, overlay = _production_compile_harness(tmp_path, monkeypatch, command4_receipt=receipt)
    with pytest.raises(FoundryError) as error:
        adapter.compile("project.reviewed-overlay", output_root=tmp_path / "release", reviewed_overlay_root=overlay)
    assert error.value.code == "CG1_COMMAND5_VALIDATION_RECEIPT_MISSING"
    assert calls["command5"] == 1
    assert calls["command6"] == 0


def test_production_default_path_builds_once_before_command5_and_uses_exact_receipt(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    default_receipt = {"valid": True, "source": "factory-authoring", "nested": {"values": ["sealed"]}}
    adapter, calls, overlay = _production_compile_harness(
        tmp_path,
        monkeypatch,
        command4_receipt={"valid": True, "source": "command5"},
        default_authoring_receipt=default_receipt,
    )
    result = adapter.compile("project.reviewed-overlay", output_root=tmp_path / "release")
    assert calls["events"] == ["factory_build", "command5"]
    assert calls["factory_build"] == 1
    assert calls["command5"] == 1
    assert calls["command5_overlay"] is None
    assert result["factory_authoring"] == default_receipt
    assert result["factory_authoring"] is default_receipt
    assert overlay.is_dir()


def test_production_explicit_overlay_preserves_fail_after_checkpoints(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    command4_receipt = {"valid": True}
    adapter, calls, overlay = _production_compile_harness(tmp_path / "factory-authoring", monkeypatch, command4_receipt=command4_receipt)
    with pytest.raises(RuntimeError, match="forced production failure after factory_authoring"):
        adapter.compile("project.reviewed-overlay", output_root=tmp_path / "release-before", reviewed_overlay_root=overlay, fail_after="factory_authoring")
    assert calls["command5"] == 0
    assert calls["command6"] == 0

    adapter, calls, overlay = _production_compile_harness(tmp_path / "command5", monkeypatch, command4_receipt=command4_receipt)
    with pytest.raises(RuntimeError, match="forced production failure after command5"):
        adapter.compile("project.reviewed-overlay", output_root=tmp_path / "release-after", reviewed_overlay_root=overlay, fail_after="command5")
    assert calls["command5"] == 1
    assert calls["command6"] == 0


def test_command5_projects_reviewed_surface_and_all_r2k_sidecars(tmp_path: Path) -> None:
    base, overlay, surface = _overlay_fixture(tmp_path)
    playbook = {
        "classification": "DISPLAY_ONLY_NOT_EXECUTION_AUTHORITY",
        "playbooks": [{
            "classification": "DISPLAY_ONLY_NOT_EXECUTION_AUTHORITY",
            "playbook_id": "display.synthetic",
            "record_bindings": [{"record_id": surface["actions"][0]["record_id"]}],
            "sequence": ["must-not-be-executed"],
        }],
    }
    (overlay / "Command_4/Composite_Playbooks.json").write_text(canonical_json(playbook), encoding="utf-8")

    action_surface = surface
    profile = _service()
    profile._models = lambda **_kwargs: (
        {
            "actions": [],
            "diagnostics": {},
            "equipment_resources_states": {"equipment": [], "states": []},
            "leveling_ledger": [],
            "background_origin": {},
            "foundation": {},
            "method": {},
            "dao_i_ching": {"dao": {}, "i_ching": {}},
            "training_sources": [],
            "forged_techniques": [],
            "forged_techniques_none_state": {"state": "none", "source_backed": True},
            "preserved_forged_expressions": [],
            "emergency_technique_seeds": [],
            "recorded_arts": [],
            "recorded_arts_none_state": {"state": "none", "source_backed": True},
            "immortal_arts": [],
            "immortal_arts_none_state": {"state": "none", "source_backed": True},
            "ai_behavior": {},
        },
            {"actions": []},
        {"rows": [{"tab_id": "actions", "value": []}]},
    )
    profile._validate_models = lambda *_args: {"valid": True}

    class _ProjectionStub:
        def __init__(self) -> None:
            self.values = {
                "Character_Master_Ledger.json": {
                    "features": [], "aspects": [], "talents": [], "advancement": {"levels": []},
                },
                "Rules_Selection_Packets.json": {"packets": []},
                "Projection_Coverage_Report.json": {
                    "required_provenance_complete": True,
                    "unproven_required_nodes": [],
                    "blocked_required_sections": [],
                },
                "Projection_Diagnostics.json": {"valid": True, "diagnostics": []},
                "Projection_Provenance_Map.json": {},
            }

        def artifact(self, _project_id: str, name: str) -> Path:
            path = tmp_path / name
            path.write_text(canonical_json(self.values[name]), encoding="utf-8")
            return path

    profile.projections = _ProjectionStub()
    surfaces = profile._surfaces(
        project={"project_id": PROJECT_ID, "revision": PROJECT_REVISION},
        sheet_response={"owner_character_sheet": {}},
        workspace_root=overlay,
        workspace_status={"workspace_sha256": _tree_hash(base)},
        profile={},
        profile_contract_sha="p" * 64,
        command4={"status": "PASS"},
    )
    required_sidecars = {
        "Character_Master_Ledger.json", "Tianxia_GM_Character_Model_v1.json", "Tianxia_GM_Character_View_Model_v2.json",
        "Equipment_Ledger.json", "Equipment_Ledger_Legacy.json", "Selected_Item_GM_Projection.json", "Item_Execution_Coverage.json",
        "Selected_Rule_Execution_Coverage.json", "Feature_Coverage_Manifest.json", "Path_Feature_Coverage.json", "Subpath_Feature_Coverage.json",
        "Insight_Execution_Coverage.json", "Companion_Execution_Coverage.json", "Source_CL_and_Realm_Suppression.json", "Modifier_Ledger.json",
        "Procedure_Ledger.json", "Passive_Statistic_Ledger.json", "Permission_Record_Ledger.json", "Complete_Action_Surface.json",
        "State_Effect_Registry.json", "Leveling_Ledger.json", "Rules_Selection_Packets.json", "GM_Screen_Display_Rows.json",
        "GM_Screen_Projection_Rows.json", "Semantic_Validation_Report.json", "Signature_Loadout.json",
    }
    assert required_sidecars <= set(surfaces)
    assert len(surfaces["Complete_Action_Surface.json"]["actions"]) == len(action_surface["actions"])
    assert "Composite_Playbook.json" not in surfaces
    assert len(surfaces["Signature_Loadout.json"]["actions"]) == 10
    assert set(surfaces["GM_Screen_Tab_Expectation_Manifest.json"]["expected_counts"]) == {
        "level_rows", "aspects", "talents", "actions", "training_sources", "forged_techniques",
        "preserved_forged_expressions", "emergency_technique_seeds", "recorded_arts", "immortal_arts", "equipment", "states",
    }
    assert surfaces["GM_Screen_Tab_Expectation_Manifest.json"]["expected_counts"]["equipment"] == 0
    semantic = surfaces["Semantic_Validation_Report.json"]
    assert semantic["schema"] == "HF05ZVK-R1F.SemanticValidationReport.v1"
    assert semantic["verdict"] == "PASS_HF05ZVK_R1F_SEMANTIC_VALIDATION"
    assert semantic["release_ready"] is True
    tampered_surface = deepcopy(action_surface)
    tampered_surface["global_combat_readiness"] = True
    blocked_signature, blocked_signature_proven = CharacterGMCommand5Profile._signature_loadout_projection(tampered_surface)
    blocked_semantic = CharacterGMCommand5Profile._semantic_report(
        surfaces["Character_Master_Ledger.json"],
        surfaces["Rules_Selection_Packets.json"],
        surfaces["Projection_Coverage_Report.json"],
        surfaces["Projection_Diagnostics.json"],
        tampered_surface,
        blocked_signature,
        blocked_signature_proven,
    )
    assert blocked_semantic["release_ready"] is False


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


def test_portable_build_rejects_missing_exact_v1_source_model(tmp_path: Path) -> None:
    candidate = tmp_path / "candidate.zip"
    with zipfile.ZipFile(candidate, "w") as archive:
        archive.writestr("PACKAGE_MANIFEST.json", "{}")
        archive.writestr(GM_VIEW_NAME, "{}")
    project_export = tmp_path / "project-export.zip"
    project_export.write_bytes(b"unused because the v1 source check is first")
    with pytest.raises(FoundryError) as error:
        PortableCharacterPackageService.build(
            candidate_zip=candidate,
            project_export=project_export,
            output_zip=tmp_path / "portable.zip",
            consumer_identity={},
        )
    assert error.value.code == "PORTABLE_CHARACTER_LEGACY_MODEL_MISSING"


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


def test_portable_audit_requires_exact_v1_source_member(tmp_path: Path) -> None:
    target = tmp_path / "missing-v1.zip"
    with zipfile.ZipFile(target, "w") as archive:
        for name in ("PACKAGE_MANIFEST.json", "SHA256SUMS.txt", GM_MODEL_NAME, GM_VIEW_NAME, "READINESS.json"):
            archive.writestr(name, b"{}")
        archive.writestr("source/Character_Project.tianxia-project.zip", b"not inspected after required-member check")
    with pytest.raises(FoundryError) as error:
        PortableCharacterPackageService.audit(target)
    assert error.value.code == "PORTABLE_CHARACTER_PACKAGE_INCOMPLETE"
    assert "Tianxia_GM_Character_Model_v1.json" in (error.value.details or {}).get("missing", [])


def test_portable_audit_accepts_legacy_v1_root_without_v2_root(tmp_path: Path) -> None:
    nested_manifest = {
        "project_id": "legacy-project",
        "latest_event_hash": "event-head",
        "state_hash": "state-hash",
        "content_lock_hash": "content-hash",
        "canonical_project_hash": "canonical-hash",
        "event_count": 0,
    }
    nested_project = {"revision": 7}
    embedded_buffer = io.BytesIO()
    with zipfile.ZipFile(embedded_buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("manifest.json", canonical_json(nested_manifest).encode("utf-8"))
        archive.writestr("project.json", canonical_json(nested_project).encode("utf-8"))
    embedded_project = embedded_buffer.getvalue()
    files = {
        "PACKAGE_MANIFEST.json": canonical_json(
            {
                "schema_version": "TianxiaFoundry.PortableCharacterPackage.v1",
                "canonical_project_export": "source/Character_Project.tianxia-project.zip",
                "canonical_project_export_sha256": sha256_bytes(embedded_project),
                "project_id": nested_manifest["project_id"],
                "project_revision": nested_project["revision"],
                "event_count": nested_manifest["event_count"],
                "event_head_hash": nested_manifest["latest_event_hash"],
                "replay_state_hash": nested_manifest["state_hash"],
                "content_lock_hash": nested_manifest["content_lock_hash"],
                "canonical_project_hash": nested_manifest["canonical_project_hash"],
            }
        ).encode("utf-8"),
        GM_VIEW_NAME: b'{"schema_version":"Tianxia_GM_Character_View_Model_v2"}',
        LEGACY_GM_MODEL_NAME: b'{"schema_version":"Tianxia_GM_Character_Model_v1"}',
        "READINESS.json": b"{}",
        "source/Character_Project.tianxia-project.zip": embedded_project,
    }
    files["SHA256SUMS.txt"] = (
        "\n".join(f"{sha256_bytes(payload)}  {name}" for name, payload in sorted(files.items())) + "\n"
    ).encode("utf-8")
    target = tmp_path / "legacy-v1.zip"
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, payload in files.items():
            archive.writestr(name, payload)

    audit = PortableCharacterPackageService.audit(target)

    assert audit["valid"] is True
    assert audit["checksum_count"] == len(files) - 1
    assert audit["manifest"]["project_id"] == "legacy-project"


def test_r2k_sidecar_constant_matches_bundled_renderer_contract() -> None:
    bundle = Path(__file__).resolve().parents[1] / "gm_screen" / "HF05ZUI_R2K3_HF3_W1_CoreStats_GMScreen.zip"
    with zipfile.ZipFile(bundle) as archive:
        runtime = archive.read("r2i-phase2e.js").decode("utf-8")
    match = re.search(r"const SIDECARE_NAMES=\[(.*?)\];", runtime, re.DOTALL)
    assert match is not None
    bundled_names = tuple(re.findall(r'"([^"\\]+\.json)"', match.group(1)))
    assert bundled_names == R2K_REQUIRED_SIDECAR_NAMES
    assert len(R2K_REQUIRED_SIDECAR_NAMES) == 26


@pytest.mark.parametrize("entry_kind", ["file", "directory"])
def test_descriptor_snapshot_rejects_nested_symlink_race_and_copies_no_outside_bytes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    entry_kind: str,
) -> None:
    source = tmp_path / "source"
    source.mkdir()
    outside = tmp_path / "outside"
    if entry_kind == "file":
        entry = source / "payload.txt"
        entry.write_text("sealed", encoding="utf-8")
        outside.write_text("outside-secret", encoding="utf-8")
        trigger_name = "payload.txt"
    else:
        entry = source / "nested"
        entry.mkdir()
        (entry / "payload.txt").write_text("sealed", encoding="utf-8")
        outside.mkdir()
        (outside / "secret.txt").write_text("outside-secret", encoding="utf-8")
        trigger_name = "nested"

    original_open = command5_profile_module.os.open
    swapped = False

    def race_open(path: object, flags: int, mode: int = 0o777, *, dir_fd: int | None = None) -> int:
        nonlocal swapped
        if not swapped and dir_fd is not None and path == trigger_name:
            if entry_kind == "directory":
                shutil.rmtree(entry)
            else:
                entry.unlink()
            entry.symlink_to(outside, target_is_directory=entry_kind == "directory")
            swapped = True
        return original_open(path, flags, mode, dir_fd=dir_fd)

    monkeypatch.setattr(command5_profile_module.os, "open", race_open)
    destination = tmp_path / "snapshot"
    with pytest.raises(FoundryError) as error:
        CharacterGMCommand5Profile._snapshot_tree_no_follow(
            source,
            destination,
            code_prefix="TEST_SNAPSHOT",
        )
    assert error.value.code == "TEST_SNAPSHOT_SOURCE_CHANGED"
    assert swapped is True
    assert not destination.exists()
    assert not any(destination == path or destination in path.parents for path in tmp_path.rglob("*"))


def test_descriptor_snapshot_rejects_destination_symlink_replacement_and_cleans_staging(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = tmp_path / "source"
    nested = source / "nested"
    nested.mkdir(parents=True)
    (nested / "payload.txt").write_text("sealed", encoding="utf-8")
    outside = tmp_path / "outside"
    outside.mkdir()
    destination = tmp_path / "snapshot"
    original_mkdir = command5_profile_module.os.mkdir
    swapped = False

    def race_mkdir(path: object, mode: int = 0o777, *, dir_fd: int | None = None) -> None:
        nonlocal swapped
        original_mkdir(path, mode, dir_fd=dir_fd)
        if not swapped and dir_fd is not None and path == "nested":
            shutil.rmtree(destination / "nested")
            (destination / "nested").symlink_to(outside, target_is_directory=True)
            swapped = True

    monkeypatch.setattr(command5_profile_module.os, "mkdir", race_mkdir)
    with pytest.raises(FoundryError) as error:
        CharacterGMCommand5Profile._snapshot_tree_no_follow(
            source,
            destination,
            code_prefix="TEST_SNAPSHOT",
        )
    assert error.value.code == "TEST_SNAPSHOT_DESTINATION_CHANGED"
    assert swapped is True
    assert list(outside.iterdir()) == []
    assert not destination.exists()
    assert not destination.is_symlink()


def test_base_snapshot_race_is_rejected_and_private_pair_staging_is_cleaned(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    base, overlay, _surface = _overlay_fixture(tmp_path)
    outside = tmp_path / "outside-base"
    outside.write_text("outside-secret", encoding="utf-8")
    entry = base / "Workspace_Manifest.json"
    original_open = command5_profile_module.os.open
    swapped = False

    def race_open(path: object, flags: int, mode: int = 0o777, *, dir_fd: int | None = None) -> int:
        nonlocal swapped
        if not swapped and dir_fd is not None and path == "Workspace_Manifest.json":
            entry.unlink()
            entry.symlink_to(outside)
            swapped = True
        return original_open(path, flags, mode, dir_fd=dir_fd)

    monkeypatch.setattr(command5_profile_module.os, "open", race_open)
    with pytest.raises(FoundryError) as error:
        CharacterGMCommand5Profile._snapshot_reviewed_inputs(
            base,
            overlay,
            output_root=tmp_path / "command5",
        )
    assert error.value.code == "CHARACTER_GM_REVIEWED_OVERLAY_BASE_SOURCE_CHANGED"
    assert swapped is True
    assert not list(tmp_path.glob(".reviewed-command4-*"))
