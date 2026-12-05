"""Regression checks proving migrated runtime readers never open the legacy Factory zip."""
from __future__ import annotations

import json
import shutil
import zipfile
from pathlib import Path

import pytest

from app.core import FoundryError
from canonical_catalog.service import CanonicalCatalogAuthorityService
from combat import area_recipient_rules
from factory_authoring.command4_actions import produce_action_documents
from factory_authoring.command4_provider import (
    Command4ProviderAuthoring,
    _command4_unauthorable_record_ids,
)
from tests.command4_provider_fixture_support import seal_command4_workspace

APP = Path(__file__).resolve().parents[1]


def _forbid_zip(monkeypatch: pytest.MonkeyPatch) -> None:
    def _blocked(*args, **kwargs):
        raise AssertionError("Runtime reader must not open the legacy Factory zip")

    monkeypatch.setattr(zipfile, "ZipFile", _blocked)
    monkeypatch.setattr(zipfile, "is_zipfile", _blocked)


def test_martial_catalogue_reads_committed_index_without_zip(monkeypatch: pytest.MonkeyPatch) -> None:
    _forbid_zip(monkeypatch)
    area_recipient_rules.martial_catalogue.cache_clear()
    spheres, aliases, features, uncertain = area_recipient_rules.martial_catalogue()

    assert len([row for row in spheres.values() if row["martial"]]) == 31

    p2b_entries = json.loads(
        (APP / "non_sphere_authority/authority/Tianxia_Subpath_Tradition_Index_Master_P2B.json").read_text(
            encoding="utf-8"
        )
    )["entries"]
    assert len(p2b_entries) == 156

    owner_entries = [
        entry
        for path in sorted((APP / "non_sphere_authority/authority/owner_subpaths.d").glob("*.json"))
        for entry in json.loads(path.read_text(encoding="utf-8"))["entries"]
    ]

    def _classify(entries: list[dict]) -> tuple[set[str], dict[str, list[str]]]:
        martial_ids: set[str] = set()
        uncertain_map: dict[str, list[str]] = {}
        for row in entries:
            identity = row["identity"]
            linked = identity.get("sphere_synergies", identity.get("sphere_lean", []))
            # Bible APP/authority/bible/03_paths_and_subpaths/01_body_refining_subpaths.md:1-3:
            # "Body Refining Subpaths (42 Martial Schools)" ("disciplined martial school").
            martial = row["owning_path_id"] == "tianxia.path.body_refining" or (
                bool(linked)
                and all(
                    spheres.get(aliases.get(name.casefold()), {}).get("martial") for name in linked
                )
            )
            for feature in row["feature_progression"]:
                fid = feature["canonical_id"]
                if martial:
                    martial_ids.add(fid)
                else:
                    uncertain_map[fid] = linked
        return martial_ids, uncertain_map

    expected_p2b_martial, expected_p2b_uncertain = _classify(p2b_entries)
    expected_owner_martial, expected_owner_uncertain = _classify(owner_entries)
    p2b_fids = expected_p2b_martial | set(expected_p2b_uncertain)

    assert (features & p2b_fids) == expected_p2b_martial
    assert {fid: uncertain[fid] for fid in expected_p2b_uncertain} == expected_p2b_uncertain
    subpath_martial = {fid for fid in features if fid.startswith("tianxia.subpath.")}
    assert subpath_martial == (expected_p2b_martial | expected_owner_martial)
    assert uncertain == {**expected_p2b_uncertain, **expected_owner_uncertain}
    assert area_recipient_rules.is_martial(
        {"source": "tianxia.subpath.body.heaven_binding_chain_body.feature.heaven_binding_prison"}
    )
    # Bible APP/authority/bible/03_paths_and_subpaths/01_body_refining_subpaths.md:1-3:
    # "Body Refining Subpaths (42 Martial Schools)" — a Body subpath with mixed
    # martial and non-martial synergies still counts as martial.
    assert area_recipient_rules.is_martial(
        {"source": "tianxia.subpath.body.flesh_crucible.feature.titanic_frame"}
    )


def test_canonical_catalog_service_loads_without_zip(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    _forbid_zip(monkeypatch)
    monkeypatch.setattr(CanonicalCatalogAuthorityService, "_GLOBAL_DATA_CACHE", {})

    no_zip_root = tmp_path / "app_without_zip"
    target_dir = no_zip_root / "catalog_authority" / "cat3" / "generated"
    target_dir.mkdir(parents=True)
    source_authority = APP / "catalog_authority" / "cat3" / "generated" / "catalog_authority.v1.json"
    staged_authority = target_dir / "catalog_authority.v1.json"
    try:
        staged_authority.symlink_to(source_authority)
    except OSError:
        shutil.copy2(source_authority, staged_authority)

    isolated_service = CanonicalCatalogAuthorityService(no_zip_root)
    isolated_data = isolated_service._load()
    assert not hasattr(isolated_service, "factory_zip")

    app_service = CanonicalCatalogAuthorityService(APP)
    app_data = app_service._load()
    assert not hasattr(app_service, "factory_zip")

    assert isolated_data["counts"]["canonical_spheres"] == 85
    assert isolated_data["counts"] == app_data["counts"]
    assert (
        isolated_data["document"]["registry_commitment_sha256"]
        == app_data["document"]["registry_commitment_sha256"]
    )
    assert len(isolated_data["spheres"]) == 85
    assert len(isolated_data["talents"]) == len(app_data["talents"]) > 0


def test_command4_default_service_verifies_typed_mechanics_without_zip(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    _forbid_zip(monkeypatch)

    def _forbid_cat3(*args, **kwargs):
        raise AssertionError("Command 4 must not read CAT3 to authorize typed actions")

    monkeypatch.setattr(CanonicalCatalogAuthorityService, "_load", _forbid_cat3)
    formula_id = "ALCHEMY_BASE_FIELD_FORMULA"
    quench_id = "BLACKSMITH_BASE_QUENCH_THE_MARK"
    operation_id = "tianxia.path.no_zip.operation.incomplete"
    names = {
        formula_id: "Field Formula",
        quench_id: "Quench the Mark",
        operation_id: "Incomplete Path operation",
    }
    packets = [
        {"packet_id": f"packet.{record_id}", "record_id": record_id}
        for record_id in names
    ]
    cards = {
        record_id: {
            "record_id": record_id,
            "display_name": name,
            "full_description": f"Display text for {name}.",
            "source_packet_ids": [f"packet.{record_id}"],
        }
        for record_id, name in names.items()
    }
    # A native operation missing an effect is still display-only, not a
    # provider-authorable action. The producer, not the provider, omits Quench.
    cards[operation_id]["native_operation_source_binding"] = {
        "action_type": "action",
        "printed_cost": "None",
        "action_fields": {"range": "Self", "target": "You", "duration": "Instant"},
    }
    documents = produce_action_documents(cards.values(), acquisition_packets=packets)
    candidates = documents["Action_Authoring_Candidates.json"]["candidates"]
    assert {row["record_id"] for row in candidates} == {formula_id, operation_id}
    assert _command4_unauthorable_record_ids(candidates) == frozenset({operation_id})

    root = tmp_path / "sealed"
    seal_command4_workspace(root, documents, packets)
    prepared = Command4ProviderAuthoring(workspace_root=root).prepare("project.test")
    assert [row["record_id"] for row in prepared["candidates"]] == [formula_id]

    # Reseal matching candidate and ready rows with the wrong typed hash. The
    # workspace checksums are valid, but they cannot replace the R1 identity.
    formula = next(row for row in candidates if row["record_id"] == formula_id)
    bad_identity = {**formula["mechanics_source"], "typed_row_sha256": "0" * 64}
    formula["mechanics_source"] = bad_identity
    (ready,) = documents["Complete_Action_Surface.json"]["actions"]
    ready["mechanics_source"] = bad_identity
    tampered_root = tmp_path / "tampered"
    seal_command4_workspace(tampered_root, documents, packets)
    with pytest.raises(FoundryError) as caught:
        Command4ProviderAuthoring(workspace_root=tampered_root).prepare("project.test")
    assert caught.value.code == "COMMAND4_PROVIDER_FIELD_DOMAIN_BINDING_INVALID"
    assert caught.value.details["record_id"] == formula_id
