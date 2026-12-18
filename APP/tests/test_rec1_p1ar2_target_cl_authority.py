from __future__ import annotations

from copy import deepcopy
import uuid

import pytest

from app.core import FoundryError, canonical_json
from character_creation.delegated_choice_authority import (
    build_delegated_choice_envelope,
    final_plan_sha256,
    validate_accepted_final_plan_target,
    validate_delegated_choice_plan,
    validate_delegated_target_cl,
)
from path_method_authority import CANONICAL_PATH_IDS
from tests.test_rec1_p1a_delegated_choice_authority import (
    _plan as _p1a_plan,
    _prompt as _p1a_prompt,
    _project as _p1a_project,
    _run as _p1a_run,
)
from stage1.service import Stage1ClipboardService
from app.api import create_app
from character_builder import CharacterBuilderService
from character_creation.current_fixture import STREET_HARDENED
from character_creation.current_fixture import HIDDEN_TOOL_CACHE
from character_creation.current_fixture import ABANDONED_ORPHAN
from character_creation.current_fixture import CINDER_HEART
from character_creation.current_fixture import exact_stage1_response
from character_creation.current_fixture import ADVANCEMENT_TALENTS
from character_creation.current_fixture import stage2_choices
from character_creation.delegated_choice_authority import catalog_stage2_selections
from project_store.service import ProjectStore


@pytest.fixture(scope="module")
def jiang_app(catalog_environment):
    """One app for the two real-execution tests; each creates its own project and patches only for its own test."""
    return create_app(catalog_environment["settings"])


def _authority(target_cl: int) -> tuple[dict, dict, dict]:
    project = deepcopy(_p1a_project())
    project["user_locks"][0]["value"] = target_cl
    envelope = build_delegated_choice_envelope(
        project,
        _p1a_prompt(),
        execution_mode="MANUAL_CHAT",
        idempotency_key="REC1-P1A-ONE-SHOT",
    )
    return project, envelope, _p1a_run(project, envelope)


def _plan_for_target(target_cl: int) -> dict:
    plan = _p1a_plan(paths=list(CANONICAL_PATH_IDS), method="METHOD-ALL")
    plan["target_cl"] = target_cl
    plan["stage2_proposal"]["target_cl"] = target_cl
    return plan


def test_matching_frozen_target_is_explicit_in_final_plan_and_hash():
    project, envelope, run = _authority(5)
    plan = _plan_for_target(5)

    assert validate_delegated_target_cl(run, project, plan) == 5
    final_plan = validate_delegated_choice_plan(
        run,
        project,
        plan,
        response_sha256="RESPONSE-5",
    )

    assert final_plan["target_cl"] == 5
    assert final_plan["target_cl_authority"]["value"] == 5
    assert final_plan["target_cl_authority"]["delegated"] is False
    assert final_plan["target_cl_authority"]["binding"] == envelope["binding"]
    assert final_plan_sha256(final_plan) == final_plan["final_plan_sha256"]

    synthetic_target_change = deepcopy(final_plan)
    synthetic_target_change["target_cl"] = 4
    assert final_plan_sha256(synthetic_target_change) != final_plan["final_plan_sha256"]


def test_response_target_mismatch_is_actionable_before_final_plan_derivation():
    project, _envelope, run = _authority(5)
    plan = _plan_for_target(1)

    with pytest.raises(FoundryError) as exc:
        validate_delegated_target_cl(run, project, plan)

    assert exc.value.code == "CG1_DELEGATED_TARGET_CL_MISMATCH"
    assert exc.value.details["expected_target_cl"] == 5
    assert exc.value.details["proposed_target_cl"] == 1
    assert exc.value.details["surface"] == "complete_response.target_cl"


@pytest.mark.parametrize(
    ("row_update", "surface", "proposed"),
    [
        ({"target_cl": 4, "effective_cl": 5}, "stage2_proposal.choices[0].target_cl", 4),
        ({"effective_cl": 4}, "stage2_proposal.level_advance_rows", 4),
        ({"effective_cl": 6}, "stage2_proposal.choices[0].effective_cl", 6),
    ],
)
def test_stage2_target_surfaces_cannot_imply_a_different_final_target(row_update, surface, proposed):
    project, _envelope, run = _authority(5)
    plan = _plan_for_target(5)
    plan["stage2_proposal"]["choices"] = [{"kind": "level_advance", "record_id": "LEVEL", **row_update}]

    with pytest.raises(FoundryError) as exc:
        validate_delegated_target_cl(run, project, plan)

    assert exc.value.code == "CG1_DELEGATED_TARGET_CL_MISMATCH"
    assert exc.value.details["expected_target_cl"] == 5
    assert exc.value.details["proposed_target_cl"] == proposed
    assert exc.value.details["surface"] == surface


def test_final_plan_without_target_authority_is_stale_and_requires_regeneration():
    project, _envelope, run = _authority(5)
    final_plan = validate_delegated_choice_plan(
        run,
        project,
        _plan_for_target(5),
        response_sha256="RESPONSE-5",
    )
    stale = deepcopy(final_plan)
    stale.pop("target_cl", None)
    stale.pop("target_cl_authority", None)

    with pytest.raises(FoundryError) as exc:
        validate_accepted_final_plan_target(run, project, stale)

    assert exc.value.code == "CG1_FINAL_PLAN_TARGET_CL_AUTHORITY_STALE"
    assert exc.value.details["expected_target_cl"] == 5
    assert exc.value.details["final_plan_target_cl"] is None


def test_real_execution_rejects_target_mismatch_before_derivation_or_scratch(jiang_app, monkeypatch):
    app = jiang_app
    builder = app.state.character_builder
    created = _new_jiang_normal_project(builder)
    project_id = created["project_id"]
    builder.commit_normal_first_cycle_catalog_choices(project_id)

    prompt = Stage1ClipboardService(app.state.db).generate_prompt(project_id)
    method_id = _method_for_paths(prompt)
    execution = app.state.character_creation
    run = execution.start(
        project_id,
        execution_mode="MANUAL_CHAT",
        idempotency_key=f"rec1.p1ar2.target-mismatch.{uuid.uuid4().hex}",
    )
    plan = _jiang_plan(app.state.db, project_id, run, method_id)
    plan["target_cl"] = 1
    plan["stage2_proposal"]["target_cl"] = 1
    before = _canonical_state(app.state.db, project_id)
    derivation_calls = []
    compile_calls = []

    def derivation_trap(*args, **kwargs):
        derivation_calls.append((args, kwargs))
        raise AssertionError("target mismatch reached final-plan derivation")

    def compile_trap(*args, **kwargs):
        compile_calls.append((args, kwargs))
        raise AssertionError("target mismatch reached scratch compilation")

    monkeypatch.setattr(execution, "_derive_delegated_final_grant_plan", derivation_trap)
    monkeypatch.setattr(execution, "_compile_twice", compile_trap)
    result = execution.submit_manual(
        run["run_id"],
        response_text=canonical_json(plan),
        request_sha256=run["request"]["request_sha256"],
    )

    assert result["status"] == "NEEDS_REVIEW"
    assert result["blockers"][0]["code"] == "CG1_DELEGATED_TARGET_CL_MISMATCH"
    assert result["blockers"][0]["details"]["expected_target_cl"] == 5
    assert result["blockers"][0]["details"]["proposed_target_cl"] == 1
    assert result["blockers"][0]["details"]["surface"] == "complete_response.target_cl"
    assert derivation_calls == []
    assert compile_calls == []
    assert result["final_plan"] == {}
    assert "final_plan_sha256" not in result["final_plan"]
    assert _canonical_state(app.state.db, project_id) == before


def test_accepted_final_target_rebinds_downstream_plan_surfaces(jiang_app):
    app = jiang_app
    builder = app.state.character_builder
    created = _new_jiang_normal_project(builder)
    project_id = created["project_id"]
    builder.commit_normal_first_cycle_catalog_choices(project_id)
    prompt = Stage1ClipboardService(app.state.db).generate_prompt(project_id)
    method_id = _method_for_paths(prompt)
    execution = app.state.character_creation
    run = execution.start(
        project_id,
        execution_mode="MANUAL_CHAT",
        idempotency_key=f"rec1.p1ar2.accepted-target.{uuid.uuid4().hex}",
    )
    plan = _jiang_plan(app.state.db, project_id, run, method_id)
    accepted_final_plan = {
        "target_cl": 5,
        "target_cl_authority": run["request"]["delegated_choice_envelope"]["frozen_owner_target_cl"],
    }
    accepted_final_plan["target_cl_authority"] = {
        **deepcopy(accepted_final_plan["target_cl_authority"]),
        "envelope_sha256": run["request"]["delegated_choice_envelope"]["envelope_sha256"],
    }
    downstream = deepcopy(plan)
    downstream["target_cl"] = 1
    downstream["stage2_proposal"]["target_cl"] = 1

    rebound = execution._plan_with_accepted_final_target(run, downstream, accepted_final_plan)

    assert rebound["target_cl"] == 5
    assert rebound["stage2_proposal"]["target_cl"] == 5
    assert downstream["target_cl"] == 1
    assert downstream["stage2_proposal"]["target_cl"] == 1


BACKGROUND_ASPECT = "tianxia.background_aspect.scoundrel"


LEGACY_NON_FIRE_TALENTS = set(ADVANCEMENT_TALENTS[2:5])


CANONICAL_FIRE_REPLACEMENTS = (
    "tianxia.talent.fire.fire_ward",
    "tianxia.talent.fire.combustive_step",
    "tianxia.talent.fire.heat_haze",
)


JIANG_SUBPATH_PREFERENCES = {
    CANONICAL_PATH_IDS[0]: "tianxia.subpath.body.flesh_crucible",
    CANONICAL_PATH_IDS[1]: CINDER_HEART,
    CANONICAL_PATH_IDS[2]: "tianxia.tradition.spirit.dreamweaver",
}


def _jiang_subpath_ids(builder: CharacterBuilderService) -> list[str]:
    """Resolve stable canonical choices against the current authority surface.

    The IDs are canonical identities, not catalog positions.  Resolve them
    through the Character Builder's current NonAspectAuthority-decorated
    options so this fixture fails clearly if a source choice is no longer
    published, rather than silently selecting a different catalog row.
    """
    category = next(
        row for row in builder.options()["categories"]
        if row["slot_id"] == "subpath_choice"
    )
    choices = {row["choice_id"]: row for row in category.get("choices") or []}
    missing = sorted(set(JIANG_SUBPATH_PREFERENCES.values()) - set(choices))
    assert not missing, {
        "missing_canonical_subpath_ids": missing,
        "available_count": len(choices),
    }
    selected: list[str] = []
    for path_id in CANONICAL_PATH_IDS:
        choice_id = JIANG_SUBPATH_PREFERENCES[path_id]
        choice = choices[choice_id]
        assert choice.get("owning_path_id") == path_id, {
            "path_id": path_id,
            "choice_id": choice_id,
            "owning_path_id": choice.get("owning_path_id"),
        }
        assert choice.get("owning_path_choice_ids") == [path_id], choice
        selected.append(choice_id)
    return selected


def _jiang_run_subpath_ids(run: dict) -> list[str]:
    envelope = run["request"]["delegated_choice_envelope"]
    selected = list(envelope["owner_locks"]["by_slot"]["subpath_choice"])
    assert len(selected) == len(CANONICAL_PATH_IDS), selected
    choices = envelope["choices_by_slot"]["subpath_choice"]
    assert {
        choices[subpath_id]["owning_path_id"] for subpath_id in selected
    } == set(CANONICAL_PATH_IDS)
    return selected


def _new_jiang_normal_project(builder: CharacterBuilderService) -> dict:
    categories = {row["slot_id"]: row for row in builder.options()["categories"]}
    method = next(
        row for row in categories["method_choice"]["choices"]
        if row["choice_id"] == "METHOD-085"
    )
    route = method["method_planning"]["owner_route_options"][0]
    subpath_ids = _jiang_subpath_ids(builder)
    return builder.create_project(
        working_name="Jiang Yun",
        concept="A corrected three-Path Jiang Yun normal-wizard package.",
        target_cl=5,
        power_band="standard",
        source_reference=None,
        creation_mode="detailed",
        ability_scores={},
        selections={
            "path_choice": list(CANONICAL_PATH_IDS),
            "subpath_choice": subpath_ids,
            "background_choice": [ABANDONED_ORPHAN],
            "background_aspect_choice": [BACKGROUND_ASPECT],
            "background_talent_choice": [HIDDEN_TOOL_CACHE],
            "origin_insight_choice": [STREET_HARDENED],
            # METHOD-085 is the corrected all-three Method.  Its exact route
            # is owner-supplied access evidence; the Method choice itself
            # remains delegated to the complete-character response.
            "method_choice": ["METHOD-085"],
        },
        aspect_priority_ids=[],
        talent_priority_ids=[],
        generation_route="ai_bootstrap",
        method_planning_mode="EXACT",
        method_route_choice=route["choice_id"],
        method_learning_note="Corrected Jiang Yun all-three Method access route.",
    )


def _canonical_state(db, project_id: str) -> dict:
    project = ProjectStore(db).get_project(project_id)
    with db.connection() as conn:
        events = [
            row[0]
            for row in conn.execute(
                "SELECT event_json FROM events WHERE project_id=? ORDER BY sequence_no",
                (project_id,),
            )
        ]
    return {
        "revision": project["revision"],
        "project": project["project"],
        "events": events,
    }


def _method_for_paths(prompt: dict) -> str:
    method_slot = next(
        row for row in prompt["envelope"]["decision_slots"]
        if row["slot_id"] == "method_choice"
    )
    offered = {row["choice_id"] for row in method_slot["choices"]}
    compatible = prompt["envelope"]["path_method_authority"]["compatible_method_ids"]
    return next(method_id for method_id in compatible if method_id in offered)


def _prompt_choice_id(run: dict, slot_id: str, raw_id: str) -> str:
    rows = run["request"]["delegated_choice_envelope"]["choices_by_slot"][slot_id]
    if raw_id in rows:
        return raw_id
    raw_tail = raw_id.casefold().replace("-", "_").split(".")[-1]
    if raw_id.startswith("TAL_"):
        raw_tail = raw_id[4:].casefold().replace("-", "_").split("_")[-1]
    candidates = [
        choice_id for choice_id in rows
        if choice_id.casefold().replace("-", "_").split(".")[-1] == raw_tail
        or choice_id.casefold().replace("-", "_").endswith(raw_tail)
    ]
    assert len(candidates) == 1, (slot_id, raw_id, candidates)
    return candidates[0]


def _jiang_stage2_choices(run: dict, method_id: str) -> list[dict]:
    output: list[dict] = []
    original_rows = stage2_choices()
    existing_fire_talents = {
        row["record_id"] for row in original_rows
        if row["kind"] == "level_talent_acquisition"
        and row["record_id"].startswith("FIRE_TAL_")
    }
    envelope_rows = run["request"]["delegated_choice_envelope"]["choices_by_slot"]["advancement_skeleton"]
    legal_fire_replacements = [
        choice_id
        for choice_id in run["request"]["delegated_choice_envelope"]["allowed_choice_ids_by_slot"]["advancement_skeleton"]
        if choice_id in CANONICAL_FIRE_REPLACEMENTS
        and choice_id not in existing_fire_talents
        and (
            envelope_rows[choice_id].get("availability", {}).get("minimum_cl") is None
            or int(envelope_rows[choice_id]["availability"]["minimum_cl"]) <= 5
        )
    ]
    assert legal_fire_replacements, legal_fire_replacements
    replacement_by_legacy_id = dict(zip(sorted(LEGACY_NON_FIRE_TALENTS), legal_fire_replacements))
    subpath_ids = _jiang_run_subpath_ids(run)
    for row in original_rows:
        if row["kind"] == "path_acquisition":
            output.extend(
                {
                    **deepcopy(row),
                    "record_id": path_id,
                }
                for path_id in CANONICAL_PATH_IDS
            )
            output.append(
                {
                    "kind": "method_acquisition",
                    "effective_cl": 1,
                    "record_id": method_id,
                    "acquisition_channel": "method-acquisition",
                    "parameters": {},
                }
            )
        elif row["kind"] == "background_aspect_acquisition":
            output.append({
                **deepcopy(row),
                "record_id": _prompt_choice_id(run, "background_aspect_choice", row["record_id"]),
            })
        elif row["kind"] == "background_talent_acquisition":
            output.append({
                **deepcopy(row),
                "record_id": _prompt_choice_id(run, "background_talent_choice", row["record_id"]),
            })
        elif row["kind"] == "level_talent_acquisition" and row["record_id"] in LEGACY_NON_FIRE_TALENTS:
            replacement = replacement_by_legacy_id.get(row["record_id"])
            if replacement is None:
                continue
            output.append({**deepcopy(row), "record_id": replacement})
        elif row["kind"] == "typed_none" and row.get("parameters", {}).get("target") == "method":
            continue
        elif row["kind"] == "subpath_acquisition":
            # The fixture is intentionally a three-Path project.  Replace the
            # old one-global-Subpath row with one exact owner-bound acquisition
            # event for each selected Path; Stage 2 remains authoritative about
            # validating those per-Path milestones.
            output.extend(
                {
                    **deepcopy(row),
                    "record_id": subpath_id,
                }
                for subpath_id in subpath_ids
            )
        else:
            output.append(deepcopy(row))
    return output


def _jiang_plan(db, project_id: str, run: dict, method_id: str) -> dict:
    project_result = ProjectStore(db).get_project(project_id)
    project = project_result["project"]
    choices = _jiang_stage2_choices(run, method_id)
    subpath_ids = _jiang_run_subpath_ids(run)
    plan = {
        "schema": "TianxiaFoundry.CharacterCreationPlan.v2",
        "request_sha256": run["request"]["request_sha256"],
        "stage1_response": exact_stage1_response(run["request"]["stage1_prompt"]),
        "target_cl": 5,
        "stage2_proposal": {
            "schema_version": "TianxiaFoundry.Stage2AdvancementProposal.v2",
            "project_id": project_id,
            # The real exact-Method production path commits the Stage 1
            # blueprint and then its authenticated Method-access event before
            # Stage 2.  Bind the closed Stage2 proposal to that post-access
            # revision, not the pre-response owner-lock revision.
            "expected_project_revision": int(project_result["revision"]) + 2,
            "expected_content_lock_hash": project["content_lock"]["lock_hash"],
            "target_cl": 5,
            "idempotency_key": "rec1.p1ar1.jiang-yun.stage2",
            "choices": choices,
        },
        "owner_descriptive_fields": {
            "identity": {"name": project["name"]},
            "concept": next(
                row["value"] for row in project["user_locks"]
                if row["field"] == "concept"
            ),
        },
        "uncertainties": [],
        "fallbacks": [],
        "output_profile": {"combat_ready": False, "profile": "CHARACTER_GM_MODEL"},
    }
    stage2 = catalog_stage2_selections(plan)
    final_talent_order = [*stage2["free_aspect_talent_ids"], *stage2["ordinary_talent_ids"]]
    # These are deliberately redundant response representations.  The final
    # plan must prove that Stage 1, delegated fields, priority order, and typed
    # Stage 2 rows all resolve to the same accepted values.
    plan["delegated_choice_selections"] = {
        "by_slot": {
            "path_choice": list(CANONICAL_PATH_IDS),
            "method_choice": [method_id],
            "subpath_choice": subpath_ids,
            "aspect_priorities": list(stage2["aspect_ids"]),
            "advancement_skeleton": final_talent_order,
        }
    }
    # Stage2AdvancementProposal.v2 is a closed schema.  Keep this redundant
    # response representation at the enclosing complete-plan level.
    plan["catalog_priority_order"] = {
        "path_ids": list(CANONICAL_PATH_IDS),
        "method_id": method_id,
        "aspect_ids": list(stage2["aspect_ids"]),
        "talent_ids": final_talent_order,
    }
    return plan
