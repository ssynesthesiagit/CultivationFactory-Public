"""Regression checks proving migrated runtime readers never open the legacy Factory zip."""
from __future__ import annotations

import json
import re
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

    # Expected martial Aspects come from the committed Path-access index the loader reads, with the same
    # printed type rule, not from a literal count: the public copy scrambles those type strings.
    printed = json.loads((APP / "authority/Tianxia_Sphere_Path_Access_R1.json").read_text(encoding="utf-8"))["spheres"]
    expected_martial = {
        sid for sid, row in printed.items() if re.match(r"(?:Hybrid\s+)?Martial\b", row["type"], re.I)
    }
    assert {sid for sid, row in spheres.items() if row["martial"]} == expected_martial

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


def test_core_methods_resolve_exact_sections_without_factory(monkeypatch: pytest.MonkeyPatch) -> None:
    from bible_sections import STORE_PATH, section_store
    from catalog.service import CoreCatalogImporter
    from character_creation.constructed_arts.sources import published_section

    _forbid_zip(monkeypatch)
    path_open = Path.open

    def open_without_bible(path, *args, **kwargs):
        if path.is_relative_to(APP / "authority/bible"):
            raise AssertionError(f"Runtime Method lookup opened the source Bible: {path}")
        return path_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", open_without_bible)
    registry_path = APP / "non_sphere_authority/authority/Tianxia_Methods_Typed_Registry_v0_6.json"
    registry = json.loads(registry_path.read_bytes())
    records = list(CoreCatalogImporter._methods())
    book = records[0]["source"]["path"]
    sections = section_store(STORE_PATH)[book]
    assert {row["text"].splitlines()[0] for row in sections.values()} == {
        f"### {row['method_id']} — {row['name']}" for row in registry["methods"]
    }
    assert len(records) == registry["counts"]["legacy_methods"]
    assert {record["record_id"] for record in records} == {
        row["method_id"] for row in registry["methods"] if row["status"] == "LEGACY_METHOD_TYPED_CANDIDATE"
    }
    for record in records:
        source = record["raw_record"]["source"]
        assert record["summary"] == published_section(None, source)
        assert record["source"] == {key: source[key] for key in ("path", "anchor", "source_hash")}

    first = next(row for row in records if row["record_id"] == "METHOD-001")
    locator = first["raw_record"]["source"]
    assert (locator["line_start"], locator["line_end"]) == (55, 58)
    assert first["summary"].startswith("### METHOD-001 — Outer Gate Root Method\n")
    assert published_section(None, {**locator, "section_sha256": "0" * 64}) == ""


@pytest.mark.parametrize(("chapter", "anchor", "record_id"), [
    ("59_scoundrel.md", "line:56", "TAL_SCOUNDREL_HIDDEN_TOOL_CACHE"),
    ("71_sword.md", "line:69", "TAL_SWORD_SWORD_QI_STEP"),
])
def test_inline_packet_cites_its_containing_section(tmp_path, monkeypatch, chapter, anchor, record_id):
    from bible_sections import STORE_PATH, anchored_section
    from catalog.service import CoreCatalogImporter
    from contracts.canonical import normalize_core_catalog_record, _event_source_evidence
    from projector.v3_bridge import _display

    _forbid_zip(monkeypatch)
    (tmp_path / "FACTORY_MANIFEST.json").write_text("{}")
    importer = CoreCatalogImporter(tmp_path)
    path = "authority/bible/02_aspects_of_the_dao/" + chapter
    section = anchored_section(path, anchor, STORE_PATH)
    assert section is not None
    assert record_id in section["packet_record_ids"]
    projection = next(row for row in importer._cat3_talents_and_spheres() if row["record_id"] == record_id)
    record = normalize_core_catalog_record(projection, pack_hash="0" * 64)
    evidence, = _event_source_evidence(record)
    assert (evidence["source_path"], evidence["source_anchor"], evidence["source_hash"]) == (
        path, anchor, section["source_file_sha256"],
    )
    assert _display(record)[1] == section["text"]


def test_core_path_and_subpath_readers_use_committed_authorities(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Paths and Subpaths come from APP, not the extracted Factory zip."""
    from catalog.service import CoreCatalogImporter

    _forbid_zip(monkeypatch)
    (tmp_path / "FACTORY_MANIFEST.json").write_text("{}")
    importer = CoreCatalogImporter(tmp_path)

    paths = list(importer._paths())
    subpaths = [row["record_id"] for row in importer._subpaths()]

    # Same identities the Factory index yielded: 3 Paths + 56 detailed features
    # + 89 components, and 156 Subpath/Tradition entries.
    assert (len(paths), len({row["record_id"] for row in paths})) == (148, 148)
    assert (len(subpaths), len(set(subpaths))) == (156, 156)
    assert "tianxia.path.qi_cultivation" in {row["record_id"] for row in paths}
    assert "tianxia.subpath.qi.five_elements_cultivator" in subpaths
    assert all(row["source"]["path"].startswith("non_sphere_authority/authority/") for row in paths)


def test_foundation_reader_keeps_the_pinned_factory_source(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """PRIVZIP2A step 2 (Foundations) stays out: its data loses player-visible fields.

    Foundation_Runtime_Authority_v0_4C carries no compatibility block, no
    source_gaps and no overview, so switching the reader would change every
    Foundation summary text, its unresolved notes, and the authority of the two
    records that declare source gaps.  The brief stop rule keeps the step out,
    so the reader must stay on the source shape the catalog, the Foundation
    projection and the creation validator all agree on.
    """
    from catalog.service import CoreCatalogImporter

    _forbid_zip(monkeypatch)
    foundation_source = tmp_path / "09_RULES/Foundation_Runtime/Authoritative_Foundations_v0_4B.json"
    foundation_source.parent.mkdir(parents=True)
    foundation_source.write_text(
        json.dumps({
            "foundations": [{
                "foundation_id": "test_foundation_v0_2A",
                "name": "Test Foundation",
                "overview": {
                    "summary": "Your inner sea is refined into a golden pressure engine.",
                    "visible_sign": "Golden heat under the skin.",
                },
                "compatibility": {"legal_spheres": ["Athletics"]},
                "source_gaps": ["No standalone structured repair-practice rows."],
            }]
        }),
        encoding="utf-8",
    )
    (tmp_path / "FACTORY_MANIFEST.json").write_text("{}")

    rows = list(CoreCatalogImporter(tmp_path)._foundations())

    assert [row["record_id"] for row in rows] == ["test_foundation_v0_2A"]
    assert rows[0]["display_name"] == "Test Foundation"
    assert rows[0]["source"]["path"] == "09_RULES/Foundation_Runtime/Authoritative_Foundations_v0_4B.json"
    # The player-visible fields the v0_4C authority would change: the overview
    # text and the compatibility block the projection keeps verbatim.
    assert "golden pressure engine" in rows[0]["summary"]
    assert rows[0]["compatibility"] == {"legal_spheres": ["Athletics"]}
    assert rows[0]["authority"] == "unresolved"
    assert rows[0]["publication_state"] == "validated"
    assert rows[0]["unresolved_normalization_notes"] == ["No standalone structured repair-practice rows."]
