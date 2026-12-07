"""CHARSUMMARY1: /api/characters returns chooser summary rows only.

The character list used to build every row through a full compact sheet, the
whole creation-workflow recovery, and a portable package hash+audit.  The
list screen only reads name, lifecycle, updated_at, target/current CL,
path/path_summary, and source_revision from these rows, so the endpoint now
projects the durable library summary instead.  The full sheet, workflow, and
portable readiness still load per character from the sheet route on open.

On main these assertions fail: rows carried ``workflow`` (and the other
sheet fields), and ``recovery``/``verified_status`` were each called once
per character.
"""
from __future__ import annotations

import json
from pathlib import Path

from app.api import create_app
from app.core import Settings

ROOT = Path(__file__).resolve().parents[1]

SUMMARY_KEYS = {
    "project_id", "name", "lifecycle", "current_cl", "target_cl",
    "path", "path_summary", "updated_at", "source_revision",
}

CHARACTERS = [
    # project_id, descriptive name, target CL, path lock id
    ("summary-alpha", "Alpha", 3, "path.sword"),
    ("summary-bravo", "Bravo", 5, "path.river"),
    ("summary-charlie", "Charlie", 7, "path.stone"),
]


def _seed(app) -> None:
    with app.state.db.transaction() as conn:
        for index, (project_id, name, target_cl, path_id) in enumerate(CHARACTERS):
            locks = [
                {"field": "target_cl", "value": target_cl},
                {"field": "character_sheet.locked_choices", "value": {
                    "background_choice": ["background.sage"],
                    "path_choice": [path_id],
                }},
            ]
            conn.execute(
                """INSERT INTO projects (
                       project_id, working_name, status, revision, created_at, updated_at,
                       target_factory_version, target_candidate_schema_version,
                       target_gm_screen_version, quality_target, project_json,
                       compatibility_projection_status, compile_status,
                       consumer_verification_status
                   ) VALUES (?, 'AI-proposed character', 'draft', 0, '2026-09-01', '2026-09-01',
                             'fixture', 'fixture', 'fixture', 'rival/boss', ?, 'DRAFT',
                             'NOT_COMPILED', 'NOT_RUN')""",
                (project_id, json.dumps({"user_locks": locks}, separators=(",", ":"))),
            )
            conn.execute(
                """INSERT INTO character_creation_runs (
                       run_id, project_id, starting_revision, execution_mode,
                       idempotency_key, request_json, status, created_at, updated_at,
                       completed_at, accepted_descriptive_fields_json,
                       owner_descriptive_fields_json
                   ) VALUES (?, ?, 0, 'MANUAL_CHAT', ?, '{}', 'IN_PROGRESS',
                             '2026-09-01', '2026-09-02', NULL, '{}', ?)""",
                (f"run-{project_id}", project_id, f"key-{index}",
                 json.dumps({"identity": {"name": name}})),
            )
    # Populate the durable summaries the list projects, as startup/fill does.
    app.state.fill_missing_character_library_summaries()


def test_characters_list_returns_summary_rows_without_sheet_workflow_or_audit(
    tmp_path, monkeypatch
):
    app = create_app(settings=Settings.from_env(ROOT, tmp_path / "data"))
    _seed(app)

    calls = {"recovery": [], "verified_status": [], "audit": [], "sheet": []}

    def recovery(project_id, *, audit_provider=True):
        calls["recovery"].append((project_id, audit_provider))
        return {"project_id": project_id, "active_run": {"run_id": "full"}}

    def verified_status(project_id):
        calls["verified_status"].append(project_id)
        return {"status": "GM_SCREEN_SOURCE_CONSUMER_VERIFIED"}

    def audit(path):
        calls["audit"].append(str(path))
        return {}

    def sheet(project_id, **kwargs):
        calls["sheet"].append(project_id)
        raise AssertionError("the summary list must not build character sheets")

    monkeypatch.setattr(app.state.character_creation, "recovery", recovery)
    monkeypatch.setattr(app.state.portable_characters, "verified_status", verified_status)
    monkeypatch.setattr(app.state.portable_characters, "audit", audit)
    monkeypatch.setattr(app.state.character_sheets, "sheet", sheet)
    monkeypatch.setattr(
        app.state.character_sheets, "list_row",
        lambda project_id: (_ for _ in ()).throw(
            AssertionError("the summary list must not build character sheets")
        ),
    )

    characters_route = next(
        route for route in app.routes if route.path == "/api/characters"
    )
    rows = characters_route.endpoint()

    # The calls the old per-row construction made for every character.
    assert calls["recovery"] == []
    assert calls["verified_status"] == []
    assert calls["audit"] == []
    assert calls["sheet"] == []

    # Exactly the summary fields the chooser reads, with durable-summary facts.
    assert [row["project_id"] for row in rows] == [cid for cid, *_ in CHARACTERS]
    assert [row["name"] for row in rows] == [name for _, name, *_ in CHARACTERS]
    for row, (_cid, _name, target_cl, _path) in zip(rows, CHARACTERS):
        assert set(row) == SUMMARY_KEYS
        assert row["target_cl"] == target_cl
        assert row["current_cl"] is None
        assert row["path_summary"] is None
        assert row["path"]
        assert isinstance(row["lifecycle"], dict)
        assert isinstance(row["source_revision"], int)
    # No workflow payloads ride along: three rows stay a few hundred bytes each.
    assert len(json.dumps(rows)) < 4096


def test_character_sheet_route_still_returns_the_full_record(tmp_path, monkeypatch):
    app = create_app(settings=Settings.from_env(ROOT, tmp_path / "data"))
    _seed(app)

    full_workflow = {"project_id": "summary-alpha", "active_run": {"run_id": "full"}}
    recovery_calls = []

    def recovery(project_id, *, audit_provider=True):
        recovery_calls.append((project_id, audit_provider))
        return full_workflow

    monkeypatch.setattr(
        app.state.character_sheets, "sheet",
        lambda project_id: {"project_id": project_id, "sheet": "full"},
    )
    monkeypatch.setattr(app.state.character_creation, "recovery", recovery)

    sheet_route = next(
        route for route in app.routes
        if route.path == "/api/characters/{project_id}/sheet"
    )
    sheet = sheet_route.endpoint("summary-alpha")

    assert sheet["sheet"] == "full"
    assert sheet["workflow"] is full_workflow
    assert recovery_calls == [("summary-alpha", True)]
