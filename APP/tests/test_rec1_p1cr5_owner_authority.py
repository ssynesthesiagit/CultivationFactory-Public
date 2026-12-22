from __future__ import annotations

import json
import os
import zipfile
from copy import deepcopy
from pathlib import Path

import pytest

from app.core import Database, FoundryError, Settings, canonical_json
from catalog.service import CatalogService
from character_builder import CharacterBuilderService
from character_creation.compiler_selection_authority import build_compiler_selection_authority
from character_creation.delegated_choice_authority import build_delegated_choice_envelope
from character_creation.owner_decision_authority import enrich_milestone_details
from character_creation.response_materialization import CanonicalSelectionIntent
from character_creation.service import CharacterCreationExecutionService
from non_aspect_authority import NonAspectAuthorityService
from project_store.service import ProjectStore
from security.integrity import IntegrityService, create_test_integrity_service
from stage1.service import Stage1ClipboardService
from stage2.service import (
    RulesCausalStage2Service,
    _TRUSTED_CHARACTER_CREATION_EXECUTION,
)
from tests.test_cat3_p1r_persistence import _clone_catalog_database
from vendor_adapter.service import FactoryAdapter


_BODY_PATH = "tianxia.path.body_refining"
_QI_PATH = "tianxia.path.qi_cultivation"


@pytest.fixture(scope="module")
def _rec1_p1cr5_test_integrity():
    service = create_test_integrity_service(b"REC1-P1CR5-owner-authority")
    descriptor = IntegrityService.__dict__["for_database"]
    IntegrityService.for_database = classmethod(lambda _cls, _db: service)
    try:
        yield service
    finally:
        IntegrityService.for_database = descriptor


@pytest.fixture(scope="module")
def catalog_environment(tmp_path_factory, _rec1_p1cr5_test_integrity):
    root = Path(__file__).resolve().parents[1]
    reusable_data = os.environ.get("REC1_P1CR5_TEST_DATA_DIR")
    data = Path(reusable_data).resolve() if reusable_data else tmp_path_factory.mktemp("rec1_p1cr5_catalog")
    settings = Settings.from_env(root, data)
    db = Database(settings)
    if not reusable_data:
        db.migrate()
    adapter = FactoryAdapter(db)
    if reusable_data:
        return {
            "settings": settings,
            "db": db,
            "adapter": adapter,
            "root": None,
            "report": None,
        }
    configured = adapter.configure()
    catalog = CatalogService(db)
    report = catalog.rebuild_core(Path(configured["factory_root"]))
    return {
        "settings": settings,
        "db": db,
        "adapter": adapter,
        "root": Path(configured["factory_root"]),
        "report": report,
    }


def _path_authority_fixture(catalog_environment, *, selections=None):
    db = catalog_environment["db"]
    created = CharacterBuilderService(db).create_project(
        working_name="REC1 P1CR5 delegated Path authority",
        concept="Frozen delegated Path authority regression.",
        target_cl=1,
        power_band="standard",
        source_reference=None,
        creation_mode="detailed",
        ability_scores={},
        selections={} if selections is None else selections,
        generation_route="ai_bootstrap",
    )
    project_id = created["project_id"]
    prompt = Stage1ClipboardService(db).generate_prompt(project_id)
    store = ProjectStore(db)
    project = store.get_project(project_id)["project"]
    # A real Stage 1 prompt must carry the server-built compiler-selection
    # authority; build it from server settings and the exact project lock the
    # same way CharacterCreationExecutionService does.
    compiler_authority_service = NonAspectAuthorityService(db)
    compiler_selection_authority = build_compiler_selection_authority(
        db.settings.vendor_dir,
        content_lock=project.get("content_lock") or {},
        method_records=compiler_authority_service.method_catalog(initial_creation=True)["records"],
        foundation_records=compiler_authority_service.foundation_catalog()["orthodox"],
    )
    envelope = build_delegated_choice_envelope(
        project,
        prompt,
        execution_mode="MANUAL_CHAT",
        idempotency_key="rec1-p1cr5-path-authority",
        compiler_selection_authority=compiler_selection_authority,
    )
    assert envelope is not None
    return db, store, project_id, project, envelope


def _stage2_authority(record):
    return (record.get("compatibility") or {}).get("factory", {}).get("stage2_authority") or {}


def _private_creation_run(catalog_environment, *, status: str = "WAITING_FOR_RESPONSE"):
    db, store, project_id, _project, envelope = _path_authority_fixture(catalog_environment)
    creator = CharacterCreationExecutionService(
        db,
        stage1=Stage1ClipboardService(db),
        provider=None,
        project_store=store,
    )
    request = creator._complete_request(
        project_id,
        execution_mode="MANUAL_CHAT",
        idempotency_key=f"rec1-p1cr5-private-scope:{project_id}",
    )
    assert request["delegated_choice_envelope"]["schema"] == envelope["schema"]
    assert request["delegated_choice_envelope"]["binding"]["project_id"] == project_id
    run_id = f"cg1.test.rec1-p1cr5-private-scope.{project_id}"
    with db.transaction() as conn:
        conn.execute(
            """INSERT INTO character_creation_runs(
                run_id,project_id,starting_revision,execution_mode,idempotency_key,
                request_json,status,created_at,updated_at
            ) VALUES(?,?,?,?,?,?,?,?,?)""",
            (
                run_id,
                project_id,
                request["project_revision"],
                "MANUAL_CHAT",
                f"rec1-p1cr5-private-scope:{project_id}",
                canonical_json(request),
                status,
                "2026-08-17T00:00:00+00:00",
                "2026-08-17T00:00:00+00:00",
            ),
        )
    return db, store, project_id, request, run_id


def _private_scope(stage2, request, run_id, path_ids):
    return stage2._trusted_character_creation_scope(
        run_id=run_id,
        project_id=request["project_id"],
        starting_revision=request["project_revision"],
        content_lock_hash=request["content_lock_hash"],
        typed_choice_snapshot_sha256=request["typed_choice_snapshot"]["snapshot_sha256"],
        request_sha256=request["request_sha256"],
        authorized_delegated_path_ids=path_ids,
        _server_authority=_TRUSTED_CHARACTER_CREATION_EXECUTION,
    )


def test_finalization_guard_blocks_only_live_owner_authority() -> None:
    service = object.__new__(CharacterCreationExecutionService)
    unresolved = {
        "blockers": [],
        "final_plan": {
            "unresolved": [
                {
                    "slot_id": "advancement_choice",
                    "milestone_id": "milestone.body.8",
                    "status": "unresolved",
                    "provenance": "needs_owner",
                }
            ],
            "resolution": {"provenance": []},
        },
        "validation": {},
    }
    with pytest.raises(FoundryError) as raised:
        service._require_owner_decisions_resolved(unresolved)
    assert raised.value.code == "CG1_OWNER_DECISIONS_REQUIRED"
    assert raised.value.details["unresolved_count"] == 1

    resolved_history = {
        "blockers": [{"code": "OLD_BLOCKER", "resolved": True}],
        "final_plan": {
            "unresolved": [],
            "resolution": {
                "provenance": [
                    {
                        "slot_id": "advancement_choice",
                        "milestone_id": "milestone.body.8",
                        "status": "accepted",
                        "provenance": "owner_selected",
                    }
                ]
            },
        },
        "validation": {"unresolved_owner_decisions": []},
    }
    service._require_owner_decisions_resolved(resolved_history)


def test_nonrequired_planning_owner_rows_preserve_immutable_final_plan() -> None:
    service = object.__new__(CharacterCreationExecutionService)
    service._provider_nonrequired_planning_slot_ids = lambda run: {"insight_priorities"}
    owner_row = {
        "slot_id": "insight_priorities",
        "choice_id": None,
        "status": "unresolved",
        "provenance": "needs_owner",
    }
    run = {
        "blockers": [],
        "final_plan": {
            "final_plan_sha256": "persisted-hash",
            "plan_sha256": "same-plan",
            "unresolved": [deepcopy(owner_row)],
            "resolution": {"provenance": [deepcopy(owner_row)], "mechanics": {"hp": 9}},
        },
        "validation": {},
    }
    service._require_owner_decisions_resolved(run)

    candidate = deepcopy(run["final_plan"])
    candidate["final_plan_sha256"] = "regenerated-hash"
    candidate["unresolved"] = []
    candidate["resolution"]["provenance"] = []
    assert service._final_plan_nonrequired_planning_compatible(
        run, run["final_plan"], candidate
    )

    mechanically_changed = deepcopy(candidate)
    mechanically_changed["resolution"]["mechanics"]["hp"] = 10
    assert not service._final_plan_nonrequired_planning_compatible(
        run, run["final_plan"], mechanically_changed
    )

    service._provider_nonrequired_planning_slot_ids = lambda run: set()
    with pytest.raises(FoundryError) as raised:
        service._require_owner_decisions_resolved(run)
    assert raised.value.code == "CG1_OWNER_DECISIONS_REQUIRED"


def _insight_envelope() -> dict:
    authorities = {
        "legal": {
            "allowed_cls": [8],
            "repeatability": {"mode": "nonrepeatable", "maximum": 1},
            "ability_change": {"allowed_abilities": ["DEX"], "amount": 1, "cap": 20},
        },
        "repeat": {
            "allowed_cls": [4, 8],
            "repeatability": {"mode": "nonrepeatable", "maximum": 1},
            "ability_change": {"allowed_abilities": ["DEX"], "amount": 1, "cap": 20},
        },
        "unmet": {
            "allowed_cls": [8],
            "repeatability": {"mode": "nonrepeatable", "maximum": 1},
            "ability_change": {"allowed_abilities": ["DEX"], "amount": 1, "cap": 20},
        },
        "capped": {
            "allowed_cls": [8],
            "repeatability": {"mode": "nonrepeatable", "maximum": 1},
            "ability_change": {"allowed_abilities": ["STR"], "amount": 2, "cap": 20},
        },
        "incompatible": {
            "allowed_cls": [8],
            "repeatability": {"mode": "nonrepeatable", "maximum": 1},
            "ability_change": {"allowed_abilities": ["DEX"], "amount": 1, "cap": 20},
        },
        "wrong-cl": {
            "allowed_cls": [12],
            "repeatability": {"mode": "nonrepeatable", "maximum": 1},
            "ability_change": {"allowed_abilities": ["DEX"], "amount": 1, "cap": 20},
        },
    }
    choices = {
        "legal": {
            "name": "Legal Insight",
            "description": "A legal owner-visible choice.",
            "prerequisites": [
                {"kind": "path", "operator": "requires", "target_id": "path.body"},
                {"kind": "aspect", "operator": "requires", "target_id": "aspect.poison"},
            ],
            "incompatibilities": [],
        },
        "repeat": {"prerequisites": [], "incompatibilities": []},
        "unmet": {
            "prerequisites": [
                {"kind": "aspect", "operator": "requires", "target_id": "aspect.metal"}
            ],
            "incompatibilities": [],
        },
        "capped": {"prerequisites": [], "incompatibilities": []},
        "incompatible": {
            "prerequisites": [],
            "incompatibilities": [
                {"kind": "insight", "operator": "excludes", "target_id": "repeat"}
            ],
        },
        "wrong-cl": {"prerequisites": [], "incompatibilities": []},
    }
    return {
        "advancement_choice_milestones": [
            {"milestone_id": "milestone.body.4", "cl": 4, "path_id": "path.body"},
            {
                "milestone_id": "milestone.body.8",
                "cl": 8,
                "path_id": "path.body",
                "allowed_kinds": ["ability_score_change", "cultivation_insight_acquisition"],
            },
        ],
        "owner_locks": {"by_slot": {"path_choice": ["path.body"]}},
        "allowed_choice_ids_by_slot": {"insight_priorities": list(authorities)},
        "unavailable_or_rejected_choice_ids_by_slot": {"insight_priorities": []},
        "choices_by_slot": {"insight_priorities": choices},
        "typed_choice_authority_by_slot": {
            "insight_priorities": {"stage2_authority_by_choice": authorities}
        },
        "prerequisites_and_availability": {
            "insight_priorities": {
                insight_id: {
                    "prerequisites": choice["prerequisites"],
                    "incompatibilities": choice["incompatibilities"],
                    "availability": {},
                }
                for insight_id, choice in choices.items()
            }
        },
    }


def test_milestone_choices_are_legal_and_show_score_cap_context() -> None:
    details = enrich_milestone_details(
        {
            "milestone_id": "milestone.body.8",
            "allowed_kinds": ["ability_score_change", "cultivation_insight_acquisition"],
        },
        envelope=_insight_envelope(),
        proposal_bounded={
            "ability_scores": {"STR": 18, "DEX": 18, "CON": 14, "INT": 10, "WIS": 10, "CHA": 8},
            "ability_score_changes_by_milestone_id": {"milestone.body.4": {"STR": 1}},
            "path_progression_by_cl": {"8": "path.body"},
        },
        proposal_acquisition={
            "acquired_aspect_ids": ["aspect.poison"],
            "insight_occurrences": [
                {"milestone_id": "milestone.body.4", "insight_id": "repeat", "parameters": {"ability": "DEX"}},
                {"milestone_id": "milestone.body.8", "insight_id": "legal", "parameters": {"ability": "DEX"}},
            ],
        },
        proposal_selected_by_slot={"path_choice": ["path.body"]},
        authority_by_milestone={
            "milestone.body.8": {
                "ability_change": {
                    "allowed_abilities": ["STR", "DEX"],
                    "allowed_deltas": [1, 2],
                    "budget": 2,
                    "cap": 20,
                }
            }
        },
    )

    insights = [
        choice for choice in details["legal_choices"]
        if choice["value"]["kind"] == "cultivation_insight_acquisition"
    ]
    assert [choice["value"]["insight_id"] for choice in insights] == ["legal"]
    assert {
        key: insights[0][key]
        for key in ("current_score", "resulting_score", "cap", "ability", "amount")
    } == {
        "current_score": 19,
        "resulting_score": 20,
        "cap": 20,
        "ability": "DEX",
        "amount": 1,
    }

    asi_choices = [
        choice for choice in details["legal_choices"]
        if choice["value"]["kind"] == "ability_score_change"
    ]
    assert asi_choices
    current = {"STR": 19, "DEX": 19}
    assert all(
        current[ability] + delta <= 20
        for choice in asi_choices
        for ability, delta in choice["value"]["deltas"].items()
    )

    wrong_path = enrich_milestone_details(
        {"milestone_id": "milestone.body.8", "allowed_kinds": ["cultivation_insight_acquisition"]},
        envelope=_insight_envelope(),
        proposal_bounded={"ability_scores": {"STR": 18, "DEX": 18}},
        proposal_acquisition={},
        proposal_selected_by_slot={"path_choice": ["path.spirit"]},
    )
    assert wrong_path["legal_choices"] == []


def test_frozen_materializer_rejects_path_outside_delegated_envelope() -> None:
    service = object.__new__(CharacterCreationExecutionService)
    service._locked_records_for_project = lambda _project_id: {}
    run = {
        "project_id": "project-under-test",
        "request": {
            "delegated_choice_envelope": {
                "allowed_choice_ids_by_slot": {"path_choice": [_BODY_PATH]},
                "choices_by_slot": {"path_choice": {_BODY_PATH: {"choice_id": _BODY_PATH}}},
            }
        },
    }
    intent = CanonicalSelectionIntent.from_document(
        {"selected_by_slot": {"path_choice": [_QI_PATH]}}
    )

    with pytest.raises(FoundryError) as raised:
        service._derive_stage2_rows_from_frozen_authority(run, {}, intent)

    assert raised.value.code == "CG1_DELEGATED_CHOICE_OUT_OF_ENVELOPE"
    assert raised.value.details["choice_ids"] == [_QI_PATH]


def test_delegated_path_projection_is_complete_without_owner_lock_and_is_read_only(catalog_environment) -> None:
    db, store, project_id, project, envelope = _path_authority_fixture(catalog_environment)
    locks = {
        row["field"]: row["value"]
        for row in project.get("user_locks") or []
        if isinstance(row, dict)
    }
    assert not (locks["character_sheet.locked_choices"] or {}).get("path_choice")
    assert _BODY_PATH in envelope["allowed_choice_ids_by_slot"]["path_choice"]
    assert _BODY_PATH in envelope["choices_by_slot"]["path_choice"]
    before = store.get_project(project_id)["project"]
    authority = NonAspectAuthorityService(db)

    with db.connection() as conn:
        resolved = store._resolve_locked_record_after_proof(
            conn,
            project_id,
            _BODY_PATH,
            authority_service=authority,
        )

    assert resolved is not None
    stage2 = _stage2_authority(resolved)
    assert stage2["authority_complete"] is True
    assert stage2["allowed_kinds"] == ["path_acquisition"]
    assert stage2["allowed_channels"] == ["path-selection"]
    kind, channel, _ = CharacterCreationExecutionService._resolve_event_authority(
        resolved,
        before,
        requested_kind="path_acquisition",
        requested_channel="path-selection",
        field="path_choice",
    )
    assert (kind, channel) == ("path_acquisition", "path-selection")

    after = store.get_project(project_id)["project"]
    assert after["revision"] == before["revision"]
    assert after["content_lock"] == before["content_lock"]


def test_owner_locked_path_projection_remains_typed(catalog_environment) -> None:
    db, store, project_id, project, _envelope = _path_authority_fixture(
        catalog_environment,
        selections={"path_choice": [_BODY_PATH]},
    )
    locks = {
        row["field"]: row["value"]
        for row in project.get("user_locks") or []
        if isinstance(row, dict)
    }
    assert (locks["character_sheet.locked_choices"] or {}).get("path_choice") == [_BODY_PATH]
    authority = NonAspectAuthorityService(db)

    with db.connection() as conn:
        resolved = store._resolve_locked_record_after_proof(
            conn,
            project_id,
            _BODY_PATH,
            authority_service=authority,
        )

    assert resolved is not None
    assert _stage2_authority(resolved)["authority_complete"] is True


def test_private_stage2_scope_resolves_delegated_path_and_features_without_mutation(catalog_environment) -> None:
    db, store, project_id, request, run_id = _private_creation_run(catalog_environment)
    stage2 = RulesCausalStage2Service(db)
    authority = NonAspectAuthorityService(db)
    feature_id = next(
        feature["canonical_id"]
        for feature in authority.path_profiles[_BODY_PATH]["features"]
        if isinstance(feature, dict) and isinstance(feature.get("canonical_id"), str)
    )
    before = store.get_project(project_id)["project"]

    with _private_scope(stage2, request, run_id, {_BODY_PATH}):
        with db.connection() as conn:
            cache: dict[str, dict | None] = {}
            path, path_issues = stage2._record(
                conn,
                project_id,
                _BODY_PATH,
                "/choices/0/record_id",
                record_cache=cache,
            )
            feature, feature_issues = stage2._record(
                conn,
                project_id,
                feature_id,
                "/choices/1/record_id",
                record_cache=cache,
            )

    assert path is not None
    assert feature is not None
    assert path_issues == []
    assert feature_issues == []
    assert feature["dependencies"] == [_BODY_PATH]

    after = store.get_project(project_id)["project"]
    assert after["revision"] == before["revision"]
    assert after["content_lock"] == before["content_lock"]
    assert after["user_locks"] == before["user_locks"]


def _method_lock_import_fixture(catalog_environment, tmp_path: Path):
    db = catalog_environment["db"]
    target_settings = Settings.from_env(
        Path(__file__).resolve().parents[1],
        tmp_path / "method-lock-clean-target",
    )
    target_db = _clone_catalog_database(db, target_settings)
    created = CharacterBuilderService(db).create_project(
        working_name="REC1 P1CR5 Method lock import",
        concept="An authenticated offered Method remains in the immutable project snapshot.",
        target_cl=1,
        power_band="standard",
        source_reference=None,
        creation_mode="detailed",
        ability_scores={},
        selections={},
        generation_route="ai_bootstrap",
    )
    project_id = created["project_id"]
    store = ProjectStore(db)
    authority = NonAspectAuthorityService(db)
    method_record = authority.project_locked_method_catalog_record("METHOD-081", mechanical=True)
    store.add_server_locked_records(project_id, [method_record])
    export = store.export_project(project_id, "method-lock-clean-import.tianxia-project.zip")
    package = Path(export["path"])
    with zipfile.ZipFile(package) as archive:
        records = json.loads(archive.read("locked-records.json"))
    return {
        "db": db,
        "target_db": target_db,
        "target_settings": target_settings,
        "project_id": project_id,
        "method_record": method_record,
        "records": records,
        "package": package,
    }


def test_authenticated_method_extra_survives_clean_import(
    catalog_environment,
    tmp_path: Path,
) -> None:
    fixture = _method_lock_import_fixture(catalog_environment, tmp_path)
    imported_store = ProjectStore(fixture["target_db"])

    imported = imported_store.import_project(fixture["package"])

    assert imported["project_id"] == fixture["project_id"]
    with fixture["target_db"].connection() as conn:
        row = conn.execute(
            "SELECT pack_id,pack_version,record_hash,record_json FROM project_locked_records WHERE project_id=? AND record_id=?",
            (fixture["project_id"], "METHOD-081"),
        ).fetchone()
        resolved = imported_store._resolve_project_locked_method_after_proof(
            conn, fixture["project_id"], "METHOD-081",
        )
    assert row is not None
    assert row["pack_id"] == fixture["method_record"]["content_binding"]["pack_id"]
    assert row["pack_version"] == fixture["method_record"]["content_binding"]["pack_version"]
    assert row["record_hash"] == fixture["method_record"]["record_hash"]
    assert row["record_json"] == canonical_json(fixture["method_record"])
    assert resolved == fixture["method_record"]
