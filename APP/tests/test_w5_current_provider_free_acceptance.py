from __future__ import annotations

from pathlib import Path

import rec1_p1cr4_real_acceptance as acceptance
from portable_character import PortableCharacterPackageService
from rec1_p1cr4_real_acceptance import METHOD_ID, PATH_IDS, SUBPATH_IDS, run_acceptance


def test_current_delegated_response_completes_provider_free_pipeline(tmp_path, monkeypatch, stage1_db):
    """Prove the current model-facing contract through a loadable sheet.

    ``run_acceptance`` starts the real Manual Chat workflow, validates a
    deterministic preferred response against the sealed schema, uploads it
    through the production response-file boundary, finalizes the build,
    and imports the package into another Factory without calling a provider.
    """

    monkeypatch.setenv("TIANXIA_CONCEPT_EMBEDDINGS", "0")
    # The script's extra diagnostic project starts are reported, never asserted.
    monkeypatch.setattr(acceptance, "_run_diagnostic_checks", lambda *_args: {})
    report = run_acceptance(
        data_dir=tmp_path / "OwnerTestData",
        report_path=tmp_path / "current-provider-free-acceptance.json",
    )

    assert report["status"] == "PASS"
    assert report["response_schema"] == "TianxiaFoundry.DelegatedSelectionIntentResponse.v1"
    assert report["response_evidence"]["kind"] == "publication_safe_deterministic_equivalent"
    assert report["response_evidence"]["owner_private_response_bytes_embedded"] is False

    preview = report["preview"]
    assert preview["status"] == "READY_FOR_REVIEW"
    assert preview["project_unchanged"] is True
    assert preview["owner_projection_checks"]["method_identity_and_owner_provenance_visible"] is True
    assert preview["owner_projection_checks"]["both_path_owned_subpaths_visible"] is True
    assert preview["owner_projection_checks"]["insights_visible"] is True

    finalized = report["finalization"]
    assert finalized["status"] == "CLEAN_AND_FINALIZED"
    assert finalized["method_id"] == METHOD_ID
    assert finalized["paths"] == PATH_IDS
    assert finalized["subpaths"] == SUBPATH_IDS
    assert finalized["package_members"]["checks"]["accepted_insights_survive_export"] is True
    imported = PortableCharacterPackageService(stage1_db).import_into_factory(Path(finalized["package"]["path"]))
    assert imported["status"] == "IMPORTED"
    assert imported["character_sheet"]["status"] == "CHARACTER_SHEET_READY"
