from __future__ import annotations

import io
import json
import os
import shutil
import sqlite3
import stat
import uuid
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api import create_app
from app.core import Database, FoundryError, Settings, sha256_bytes, sha256_file
from catalog.service import CatalogService
from character_builder.service import CharacterBuilderService
from character_sheet.service import CharacterSheetService
from gm_export.service import GMCharacterExportService
from projector.golden_fixture import build_authority_pack, reconstruct_project
from projector.service import ProjectionService
from stage1.service import Stage1ClipboardService
from vendor_adapter.service import FactoryAdapter

ROOT = Path(__file__).resolve().parents[1]
QI_PATH = "tianxia.path.qi_cultivation"
TEA_SAGE = "tianxia.subpath.qi.tea_sage_cultivator"
BODY_PATH = "tianxia.path.body_refining"


def _clone_catalog_db(catalog_environment: dict, data_dir: Path) -> tuple[Settings, Database]:
    settings = Settings.from_env(ROOT, data_dir)
    settings.ensure_dirs()
    source = sqlite3.connect(catalog_environment["settings"].db_path)
    target = sqlite3.connect(settings.db_path)
    source.backup(target)
    target.close(); source.close()
    source_security = catalog_environment["settings"].data_dir / "security"
    target_security = settings.data_dir / "security"
    if source_security.is_dir():
        shutil.copytree(source_security, target_security, dirs_exist_ok=True, copy_function=shutil.copy2)
    db = Database(settings); db.migrate()
    return settings, db


def _create_project(db: Database, *, name: str = "Owner Feedback Test", selections=None) -> dict:
    return CharacterBuilderService(db).create_project(
        working_name=name,
        concept="A focused owner-feedback regression character.",
        target_cl=5,
        power_band="rival/boss",
        source_reference=None,
        creation_mode="detailed",
        ability_scores={},
        selections=selections or {},
    )


def _valid_response(prompt: dict) -> tuple[str, dict]:
    envelope = prompt["envelope"]
    decisions = []
    for slot in envelope["decision_slots"]:
        required = list(slot.get("required_choice_ids") or [])
        if required:
            row = {"slot_id": slot["slot_id"], "state": "selected", "choice_ids": required}
        elif slot["coverage_state"] == "blocked_missing_authority":
            row = {
                "slot_id": slot["slot_id"], "state": "blocked_missing_authority", "choice_ids": [],
                "reason_code": slot["blocked_reason_code"], "reason": slot["blocked_reason"],
            }
        else:
            row = {
                "slot_id": slot["slot_id"], "state": "deferred_with_reason", "choice_ids": [],
                "reason_code": "deferred_future_decision",
                "reason": "Leave this choice open for later deterministic Factory compilation.",
            }
        decisions.append(row)
    response = {
        "protocol_version": "TianxiaFoundry.AIClipboard.Stage1.v2",
        "response_id": "owner.feedback." + uuid.uuid4().hex,
        "prompt_id": prompt["prompt_id"],
        "prompt_sha256": prompt["prompt_sha256"],
        "project_id": envelope["project_id"],
        "expected_project_revision": envelope["project_revision"],
        "catalog_build_id": envelope["catalog_build_id"],
        "content_lock_hash": envelope["content_lock_hash"],
        "stage_id": envelope["stage_id"],
        "response_payload": {
            "decisions": decisions,
            "authored_notes": [],
            "planner_rationale": "A conservative blueprint that leaves unlocked choices to later Factory compilation.",
        },
    }
    return json.dumps(response, sort_keys=True, separators=(",", ":")), response


def _zip_bytes(entries: list[tuple[str, bytes, int | None]]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data, mode in entries:
            info = zipfile.ZipInfo(name)
            info.date_time = (1980, 1, 1, 0, 0, 0)
            info.external_attr = ((mode if mode is not None else 0o100644) & 0xFFFF) << 16
            zf.writestr(info, data)
    return out.getvalue()


def test_path_subpath_relationship_is_exact_filtered_and_fail_closed(catalog_environment):
    """Every Subpath is owned by exactly one Path, and the index may not drift from it.

    The owning Path used to be read from the generic ``related_choice_ids`` catalog
    list on each Subpath choice.  Commit c101973d ("REC1-P1CR4 owner flow recovery",
    2026-08-13) intentionally replaced that with the explicit typed
    ``owning_path_id`` field and removed ``related_choice_ids`` from Subpath
    choices, because Subpath ownership is a typed relation and must never be
    recovered from a generic related-choice list at validation time.  This
    expectation was therefore moved onto the field that is now the authority.

    The assertion is unchanged in strength: the published index must still agree
    exactly, Subpath by Subpath, with the owning Path each row declares.
    """
    service = CharacterBuilderService(catalog_environment["db"])
    options = service.options()
    categories = {row["slot_id"]: row for row in options["categories"]}
    all_subpaths = {row["choice_id"]: row for row in categories["subpath_choice"]["choices"]}
    index = options["path_subpath_index"]

    assert set(index) == {"tianxia.path.body_refining", QI_PATH, "tianxia.path.spirit_awakening"}
    # The sealed 156 remain; SOL118 adds one owner-authored Qi progression.
    assert sum(len(rows) for rows in index.values()) == 157
    assert TEA_SAGE in index[QI_PATH]
    assert TEA_SAGE not in index[BODY_PATH]
    for path_id, subpath_ids in index.items():
        for subpath_id in subpath_ids:
            assert all_subpaths[subpath_id]["owning_path_id"] == path_id
            assert all_subpaths[subpath_id]["owning_path_choice_ids"] == [path_id]
    normalized, _ = service._validated_selections({"path_choice": [QI_PATH], "subpath_choice": [TEA_SAGE]})
    assert normalized["subpath_choice"] == [TEA_SAGE]
    with pytest.raises(FoundryError) as exc:
        service._validated_selections({"path_choice": [BODY_PATH], "subpath_choice": [TEA_SAGE]})
    assert exc.value.code == "CHARACTER_SHEET_PATH_SUBPATH_MISMATCH"
    with pytest.raises(FoundryError) as exc:
        service._validated_selections({"subpath_choice": [TEA_SAGE]})
    assert exc.value.code == "CHARACTER_SHEET_SUBPATH_REQUIRES_PATH"


def test_path_subpath_index_is_derived_only_from_explicit_owning_path_id(catalog_environment):
    """Regression: the Path/Subpath index is built from the explicit owning Path alone.

    Commit c101973d made ``owning_path_id`` the sole Subpath ownership authority and
    dropped the generic ``related_choice_ids`` list from Subpath choices, so that
    ownership can never be recovered from a related-choice list.  This guards that
    contract at the level the builder actually serves options from: if a generic
    relationship list ever reappears on a Subpath row, or the index is ever built
    from anything but the explicit owning Path, this fails.

    Before commit c101973d this test fails, because Subpath rows carried
    ``related_choice_ids`` and no ``owning_path_id``.
    """
    service = CharacterBuilderService(catalog_environment["db"])
    options = service.options()
    categories = {row["slot_id"]: row for row in options["categories"]}
    all_subpaths = {row["choice_id"]: row for row in categories["subpath_choice"]["choices"]}
    index = options["path_subpath_index"]

    assert all_subpaths, "the Subpath category must offer choices"
    for subpath_id, row in all_subpaths.items():
        owning_path_id = row.get("owning_path_id")
        assert isinstance(owning_path_id, str) and owning_path_id, (
            f"{subpath_id} must publish one explicit canonical owning Path"
        )
        assert row.get("owning_path_choice_ids") == [owning_path_id]
        assert "related_choice_ids" not in row, (
            f"{subpath_id} must not carry a generic related-choice list; "
            "Subpath ownership is a typed relation"
        )

    grouped: dict[str, list[str]] = {}
    for subpath_id, row in all_subpaths.items():
        grouped.setdefault(row["owning_path_id"], []).append(subpath_id)
    for path_id in grouped:
        grouped[path_id].sort()

    assert index == grouped, (
        "the published Path/Subpath index must be exactly the Subpaths grouped by "
        "their explicit owning Path"
    )


def test_cl_labels_use_only_authoritative_minimum_cl(catalog_environment):
    with catalog_environment["db"].connection() as conn:
        rows = conn.execute(
            """SELECT display_name,data_json FROM catalog_records
               WHERE selected_authority=1 AND display_name IN
               ('Golden Core Form','Featherfall','Meridian Reinforcement','Astral Projection')"""
        ).fetchall()
    values = {row["display_name"]: json.loads(row["data_json"])["legality"]["minimum_cl"] for row in rows}
    assert values == {
        "Golden Core Form": 10,
        "Featherfall": 7,
        "Meridian Reinforcement": 7,
        "Astral Projection": 7,
    }
    options = CharacterBuilderService(catalog_environment["db"]).options()
    subpaths = next(row for row in options["categories"] if row["slot_id"] == "subpath_choice")["choices"]
    # NS1R integrates the exact P2B selection gate: every Subpath/Tradition begins at CL3.
    assert subpaths and all(row["minimum_cl"] == 3 for row in subpaths)
    javascript = (ROOT / "static/app.js").read_text(encoding="utf-8")
    assert "Available at CL ${choice.minimum_cl}" in javascript
    assert "CL 7+" not in javascript


def test_prompt_files_preserve_exact_bytes_and_reply_paths_share_validator(catalog_environment, tmp_path):
    settings, db = _clone_catalog_db(catalog_environment, tmp_path / "file transfer")
    project = _create_project(db, selections={"path_choice": [QI_PATH], "subpath_choice": [TEA_SAGE]})
    stage1 = Stage1ClipboardService(db)
    prompt = stage1.generate_prompt(project["project_id"])
    md = stage1.save_prompt_file(prompt["prompt_id"], zipped=False)
    assert Path(md["path"]).read_bytes() == prompt["prompt_text"].encode("utf-8")
    assert sha256_file(Path(md["path"])) == prompt["prompt_sha256"]
    zipped = stage1.save_prompt_file(prompt["prompt_id"], zipped=True)
    with zipfile.ZipFile(zipped["path"]) as zf:
        assert zf.testzip() is None
        names = set(zf.namelist())
        prompt_name = next(name for name in names if name.endswith(".md") and name != "README_SEND_TO_CHATGPT.md")
        assert zf.read(prompt_name) == prompt["prompt_text"].encode("utf-8")
        assert b"reply ZIP" in zf.read("README_SEND_TO_CHATGPT.md")
        sums = zf.read("SHA256SUMS.txt").decode("utf-8")
        assert f"{prompt['prompt_sha256']}  {prompt_name}" in sums

    response_text, _ = _valid_response(prompt)
    direct = stage1.validate_response(prompt["prompt_id"], response_text)
    loaded_json = stage1.load_reply_file("Factory_Character_Plan_Response.json", response_text.encode("utf-8"))
    loaded_md = stage1.load_reply_file("reply.md", response_text.encode("utf-8"))
    loaded_zip = stage1.load_reply_zip(
        "reply.zip",
        _zip_bytes([("Factory_Character_Plan_Response.json", response_text.encode("utf-8"), None)]),
    )
    assert loaded_json["response_text"] == loaded_md["response_text"] == loaded_zip["response_text"] == response_text
    repeat = stage1.validate_response(prompt["prompt_id"], loaded_zip["response_text"])
    assert direct["validation"]["valid"] is True
    assert repeat["validation"]["valid"] is True
    assert repeat["attempt_id"] == direct["attempt_id"]
    assert repeat["idempotent"] is True


def test_reply_zip_rejects_traversal_collisions_links_and_ambiguity(catalog_environment, tmp_path):
    _settings, db = _clone_catalog_db(catalog_environment, tmp_path / "zip attacks")
    stage1 = Stage1ClipboardService(db)
    cases = [
        _zip_bytes([("../reply.json", b"{}", None)]),
        _zip_bytes([("Reply.json", b"{}", None), ("reply.JSON", b"{}", None)]),
        _zip_bytes([("one.json", b"{}", None), ("two.md", b"{}", None)]),
        _zip_bytes([("reply.json", b"{}", stat.S_IFLNK | 0o777)]),
    ]
    for payload in cases:
        with pytest.raises(FoundryError):
            stage1.load_reply_zip("unsafe.zip", payload)


def test_stage1_commit_is_plainly_a_blueprint_and_survives_restart(catalog_environment, tmp_path):
    _settings, db = _clone_catalog_db(catalog_environment, tmp_path / "blueprint sheet")
    created = _create_project(db, name="Readable Blueprint", selections={"path_choice": [QI_PATH], "subpath_choice": [TEA_SAGE]})
    stage1 = Stage1ClipboardService(db)
    prompt = stage1.generate_prompt(created["project_id"])
    response_text, _ = _valid_response(prompt)
    checked = stage1.validate_response(prompt["prompt_id"], response_text)
    assert checked["validation"]["valid"] is True
    committed = stage1.approve_and_commit(checked["attempt_id"], "owner")
    assert committed.get("commit") and committed["commit"]["projection_status"] == "projected"

    first = CharacterSheetService(db).sheet(created["project_id"])
    second = CharacterSheetService(Database(db.settings)).sheet(created["project_id"])
    assert first == second
    assert first["build_status"] == "BLUEPRINT"
    assert first["identity"]["path"] == "Qi Cultivation"
    assert first["identity"]["subpath"] == "Tea-Sage Cultivator"
    assert first["provenance"]["ai_blueprint"]["label"] == "Accepted character plan"
    assert first["provenance"]["mechanical_projection"]["label"] == "Not compiled yet"
    assert all(section["label"] == "Not compiled yet" for section in first["sections"].values())
    assert first["gm_export"]["available"] is False
    status = GMCharacterExportService(db).status(created["project_id"])
    assert status["available"] is False
    assert any("mechanical projection" in item for item in status["blockers"])

