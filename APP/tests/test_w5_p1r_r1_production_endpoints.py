from __future__ import annotations

import json
import uuid
import zipfile
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from ai_provider.secrets import InMemorySecretStore
from app.api import create_app
from app.core import Settings, canonical_json
from canonical_catalog.service import structural_talent_gates, talent_prerequisite_gates
from catalog.service import CatalogService
from character_creation.choice_snapshot import materialize_choice_snapshot
from character_creation.compiler_selection_authority import build_compiler_selection_authority
from character_creation.creative_controller.linear_assembly import build_response
from character_creation.creative_controller.linear_menus import (
    MILESTONE_BRANCH_ABILITY_INCREASE,
    MILESTONE_BRANCH_INSIGHT,
    CommittedState,
    build_step_menu,
)
from character_creation.creative_controller.linear_walk import (
    ACTION_AUTOCOMMITTED,
    ACTION_COMPLETE,
    EVENT_STEP_COMMITTED,
    commit_option,
    next_step,
)
from character_creation.current_fixture import create_fresh_project
from character_creation.delegated_choice_authority import build_delegated_choice_envelope
from character_creation.service import _provider_payload
from non_aspect_authority.service import NonAspectAuthorityService
from portable_character import PortableCharacterPackageService
from tests.cat3_p1r_browser_harness import (
    PRIORITY_FIXTURES,
    ASPECTS,
)
from tests.r4v_harness import provision_external_test_key
from vendor_adapter.service import FactoryAdapter

ROOT = Path(__file__).resolve().parents[1]


def _headers(client: TestClient) -> dict[str, str]:
    return {"x-foundry-token": client.get("/api/session").json()["token"]}


def _project_identity(app, project_id: str) -> tuple[int, str]:
    project = app.state.projects.get_project(project_id)["project"]
    return int(project["revision"]), canonical_json(project)


def _presented_route_before_commit(app, project_id: str) -> dict:
    """Read the production route projection without opening a Stage 1 exchange."""
    db = app.state.db
    project = app.state.projects.get_project(project_id)["project"]
    authority = NonAspectAuthorityService(db)
    compiler = build_compiler_selection_authority(
        db.settings.vendor_dir,
        content_lock=project["content_lock"],
        method_records=authority.method_catalog(initial_creation=True)["records"],
        foundation_records=authority.foundation_catalog()["orthodox"],
    )
    stage1_envelope = app.state.stage1.build_envelope(project_id)
    prompt = {"envelope": stage1_envelope, "prompt_id": stage1_envelope["prompt_id"]}
    delegated = build_delegated_choice_envelope(
        project,
        prompt,
        execution_mode="STANDARD_API",
        idempotency_key="w5.r1.standard.clean",
        compiler_selection_authority=compiler,
    )
    route_input = {
        "stage1_prompt": prompt,
        "typed_choice_snapshot": materialize_choice_snapshot(project),
        "delegated_choice_envelope": delegated,
        "structural_talent_gates": structural_talent_gates(),
        "talent_prerequisite_gates": talent_prerequisite_gates(),
    }
    projection = _provider_payload({"request": route_input}, cue_limit=0, display_limit=0)
    return presented_route(projection, ASPECTS)


def _bound_plan(app, request: dict, context: dict) -> dict:
    state = CommittedState(by_slot={"aspect_priorities": ASPECTS}).with_identity(
        context["normal_name"],
        "Cinder Heart Cultivator",
        context["normal_concept"],
    )
    projection = _provider_payload({"request": request}, cue_limit=0, display_limit=0)
    response = response_for_route(
        request, projection, state, context["normal_route"], aspect_grant_count=len(ASPECTS),
    )
    assert len(aspect_grants(response)) >= len(ASPECTS), "CAT3 fixture must keep its trained Aspect breadth"
    return response


def _provider_handler(context: dict):
    def handler(request: httpx.Request) -> httpx.Response:
        provider_request = json.loads(request.content)
        if provider_request["messages"][1]["content"] == 'Return exactly {"connection":"ok"}.':
            return httpx.Response(200, json={
                "choices": [{"message": {"content": '{"connection":"ok"}'}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
            })
        behavior = context.get("behavior", "clean")
        if behavior == "http_error":
            return httpx.Response(503, json={"error": "deterministic provider outage"})
        prompt = json.loads(provider_request["messages"][1]["content"])
        app = context["app"]
        # The compact provider prompt (4f5ffd41) carries only its binding, not
        # the complete request; this deterministic external provider reads the
        # sealed request the run persisted for that binding.
        binding = prompt["binding"]
        with app.state.db.connection() as conn:
            requests = [
                json.loads(row[0])
                for row in conn.execute(
                    "SELECT request_json FROM character_creation_runs WHERE project_id=?",
                    (binding["project_id"],),
                )
            ]
        complete_request = next(
            request for request in requests if request.get("request_sha256") == binding["request_sha256"]
        )
        plan = _bound_plan(app, complete_request, context)
        content = canonical_json(plan)
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": content}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 101, "completion_tokens": 53, "total_tokens": 154},
            },
        )

    return handler


def _new_project(app, label: str) -> str:
    project_id = str(uuid.uuid5(uuid.NAMESPACE_URL, "tianxia:w5-p1r-r1:" + label))
    created = create_fresh_project(app.state.db, project_id=project_id)
    return created["project_id"]


def _start(client: TestClient, headers: dict[str, str], project_id: str, mode: str, key: str) -> dict:
    response = client.post(
        f"/api/projects/{project_id}/character-creation/runs",
        headers=headers,
        json={"execution_mode": mode, "idempotency_key": key},
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_w5_p1r_r1_real_application_endpoints_and_provider(tmp_path: Path, monkeypatch, stage1_db) -> None:
    monkeypatch.setenv("TIANXIA_CONCEPT_EMBEDDINGS", "0")  # Concept advice is outside this transport proof.
    data = tmp_path / "OwnerData"
    provision_external_test_key(data)
    settings = Settings.from_env(ROOT, data)
    context: dict = {"behavior": "clean"}
    app = create_app(
        settings,
        ai_transport=httpx.MockTransport(_provider_handler(context)),
        ai_secret_store=InMemorySecretStore("test-deepseek-key-123"),
    )
    context["app"] = app

    with TestClient(app) as client:
        configured = FactoryAdapter(app.state.db).configure()
        CatalogService(app.state.db).rebuild_core(Path(configured["factory_root"]))
        assert app.state.canonical_catalog.status()["canonical_aspect_count"] == 85
        headers = _headers(client)
        provider = client.post(
            "/api/ai-provider/configure",
            headers=headers,
            json={
                "enabled": True,
                "model": "deepseek-v4-flash",
                "thinking_mode": "disabled",
                "max_output_tokens": 8192,
                "timeout_seconds": 30,
                "data_sharing_acknowledged": True,
                "acknowledged_by": "W5-P1R-R1 deterministic acceptance",
            },
        )
        assert provider.status_code == 200, provider.text
        assert provider.json()["readiness_state"] == "CONNECTION_NOT_TESTED"
        tested = client.post("/api/ai-provider/test", headers=headers, json={})
        assert tested.status_code == 200, tested.text
        assert client.get("/api/ai-provider", headers=headers).json()["ready"] is True

        # Real Manual Chat paste endpoint: prior_attempt_id is accepted and reaches typed validation.
        manual_id = _new_project(app, "w5-r1-manual")
        manual_before = _project_identity(app, manual_id)
        manual = _start(client, headers, manual_id, "MANUAL_CHAT", "w5.r1.manual.paste")
        incomplete = {"schema": "TianxiaFoundry.CharacterCreationPlan.v2", "request_sha256": manual["request"]["request_sha256"]}
        pasted = client.post(
            f"/api/character-creation/runs/{manual['run_id']}/manual-response",
            headers=headers,
            json={
                "response_text": canonical_json(incomplete),
                "request_sha256": manual["request"]["request_sha256"],
                "prior_attempt_id": "stage1.attempt.owner-revision-chain",
            },
        )
        assert pasted.status_code == 200, pasted.text
        assert pasted.json()["status"] == "NEEDS_REVIEW"
        assert pasted.json()["blockers"][0]["code"] == "CG1_PLAN_BLOCKED"
        assert pasted.json()["transport"]["prior_attempt_id"] == "stage1.attempt.owner-revision-chain"
        assert _project_identity(app, manual_id) == manual_before

        # Real AIProviderService: use one server-generated normal-wizard project
        # through provider failure, Manual Chat review and Standard finalization.
        # Standard band, as in test_win1_normal_first_cycle_catalog_lock:
        # creation-training counts are optional there, while rival/boss
        # requires three trained choices per CL that the legacy CAT3
        # provider plan does not carry. This proof covers the endpoints.
        context.update(
            normal_name="CAT3 external-provider production endpoint proof",
            normal_concept="Typed current-authority production endpoint proof",
        )
        normal = app.state.character_builder.create_project(
            working_name="",
            concept="",
            target_cl=8,
            power_band="standard",
            source_reference=None,
            creation_mode="detailed",
            ability_scores={},
            selections={
                "path_choice": ["tianxia.path.qi_cultivation"],
                "subpath_choice": ["tianxia.subpath.qi.cinder_heart_cultivator"],
            },
            aspect_priority_ids=list(ASPECTS),
            talent_priority_ids=[talent_id for _, talent_id in PRIORITY_FIXTURES],
            generation_route="ai_bootstrap",
        )
        normal_id = normal["project_id"]
        # Creation grants exactly one CL1 Aspect/free-Talent pair, so the
        # legal committed plan is one pair plus one legal ordinary Talent
        # per CL, not a multi-Aspects catalog fixture. Pick that pair and
        # its matching level sequence together, before the first run
        # freezes the catalog lock, so the committed lock is the presented
        # route the provider response below is built from. The other
        # Aspects are priorities until learned through the
        # constructed-training lane in the response.
        route = context["normal_route"] = _presented_route_before_commit(app, normal_id)
        pair = route["free_talent_pair"]
        committed_choices = app.state.character_builder.commit_catalog_choices(
            normal_id,
            acquired_aspect_ids=[pair["aspect_id"]],
            free_talent_grants={pair["aspect_id"]: pair["talent_id"]},
            ordinary_talent_ids=route["ordinary_talent_ids"],
        )
        assert committed_choices["evidence_issued"] is False
        assert committed_choices["grant_plan"]["ready"] is True
        normal_before = _project_identity(app, normal_id)
        locks = {row["field"]: row["value"] for row in normal["project"]["user_locks"]}
        assert locks.get("character.identity.display_name") is None
        assert not locks.get("concept")

        # Provider failure returns truthfully to Manual Chat without canonical mutation.
        context["behavior"] = "http_error"
        failure = _start(client, headers, normal_id, "AUTO_FINALIZE_WHEN_CLEAN", "w5.r1.auto.failure")
        assert failure["execution_mode"] == "MANUAL_CHAT"
        assert failure["status"] == "WAITING_FOR_RESPONSE"
        assert failure["transport"]["provider_called"] is True
        assert failure["warnings"][0]["code"] == "CG1_PROVIDER_EXECUTION_FAILED_FALLBACK_MANUAL"
        assert not failure["commit"] and not failure["dry_run"]
        assert _project_identity(app, normal_id) == normal_before

        # A Manual Chat response file reaches review.
        context["behavior"] = "clean"
        manual_file = _start(client, headers, normal_id, "MANUAL_CHAT", "w5.r1.manual.file")
        response = _bound_plan(app, app.state.character_creation.get(manual_file["run_id"])["request"], context)
        upload = client.post(
            f"/api/character-creation/runs/{manual_file['run_id']}/manual-response-file?filename=response.json",
            headers=headers,
            content=canonical_json(response).encode("utf-8"),
        )
        assert upload.status_code == 200, upload.text
        assert upload.json()["status"] == "READY_FOR_REVIEW", upload.json()["blockers"]
        assert _project_identity(app, normal_id) == normal_before

        # Standard API builds the candidate and stops for owner review.
        standard = _start(client, headers, normal_id, "STANDARD_API", "w5.r1.standard.clean")
        assert standard["status"] == "READY_FOR_REVIEW", canonical_json(
            {"status": standard["status"], "blockers": standard["blockers"]}
        )
        assert standard["transport"]["provider_called"] is True
        assert standard["transport"]["provider_request_sha256"]
        assert standard["transport"]["provider_response_sha256"]
        assert standard["transport"]["provider_completion_sha256"]
        assert standard["transport"]["usage"]["total_tokens"] == 154
        assert not standard["commit"]
        standard_snapshot = standard["request"]["typed_choice_snapshot"]
        assert standard_snapshot["canonical_project_id"] == normal_id
        assert standard_snapshot["display_name_content"] == normal["working_name"]
        assert _project_identity(app, normal_id) == normal_before
        wrong_mode_opt_in = client.post(
            f"/api/character-creation/runs/{standard['run_id']}/auto-finalize-opt-in",
            headers=headers,
        )
        assert wrong_mode_opt_in.status_code == 409, wrong_mode_opt_in.text
        assert wrong_mode_opt_in.json()["error"]["code"] == "CG1_AUTO_FINALIZE_MODE_REQUIRED"
        assert _project_identity(app, normal_id) == normal_before

        # The owner names the reviewed candidate, then finalizes that exact run and snapshot.
        url = f"/api/character-creation/runs/{standard['run_id']}"
        reviewed_identity = app.state.character_creation.get(standard["run_id"])["dry_run"]["candidate_identity"]
        name, concept = "Owner's Revised Character", "A wanderer writing a new story."
        edit = client.post(f"{url}/descriptive-fields", headers=headers, json={"name": name, "concept": concept})
        assert edit.status_code == 200, edit.text
        accepted = edit.json()["owner_descriptive_fields"]["accepted"]
        assert accepted["identity"]["name"] == name
        assert accepted["concept"] == concept
        finalized_response = client.post(
            f"/api/character-creation/runs/{standard['run_id']}/finalize",
            headers=headers,
        )
        assert finalized_response.status_code == 200, finalized_response.text
        finalized = finalized_response.json()
        assert finalized["status"] == "CLEAN_AND_FINALIZED"
        assert finalized["request"]["typed_choice_snapshot"] == standard_snapshot
        assert finalized["commit"]["typed_choice_snapshot_sha256"] == standard_snapshot["snapshot_sha256"]
        assert finalized["commit"]["auto_finalize_opt_in_receipt_sha256"] is None
        assert _project_identity(app, normal_id) != normal_before
        # The finished character opens at the table.
        sheet = client.get(f"/api/tabletop/characters/{normal_id}/sheet")
        assert sheet.status_code == 200, sheet.text
        with app.state.db.connection() as conn:
            row = conn.execute(
                "SELECT dry_run_json, quality_json, commit_json, output_json FROM character_creation_runs WHERE run_id=?",
                (standard["run_id"],),
            ).fetchone()
        candidate, quality, commit, outputs = (json.loads(column) for column in row)
        assert candidate["candidate_identity"] != reviewed_identity
        assert candidate["candidate_identity"] == quality["candidate_identity"] == commit["approved_candidate_identity"]
        # The finished package opens in another Factory, with its Insights.
        package = Path(outputs["portable_character"]["audit"]["path"])
        imported = PortableCharacterPackageService(stage1_db).import_into_factory(package)
        assert imported["status"] == "IMPORTED"
        assert imported["character_sheet"]["status"] == "CHARACTER_SHEET_READY"
        with zipfile.ZipFile(package) as archive:
            learned = json.loads(archive.read("Tianxia_Owner_Character_Sheet_v1.json"))["aspects_and_talents"]
        assert learned["cultivation_insight_record_ids"]

def presented_route(projection, aspect_priorities):
    """Use a whole advertised route, not example IDs from the shape template."""
    routes = projection["aspect_route_modules"]
    assert routes, "W5 fixture needs a complete presented route"
    priority = {aspect_id: index for index, aspect_id in enumerate(aspect_priorities)}
    return min(routes, key=lambda route: (
        priority.get(route["aspect_id"], len(priority)),
        route["route_id"],
    ))


def _route_context(request, projection, state, route):
    # Match the production walk's in-memory context: the sealed envelope has
    # milestone IDs but the provider projection has their decision menus.
    envelope = {**request["delegated_choice_envelope"], "linear_provider_payload": projection}
    pair = route["free_talent_pair"]
    state = state.with_pair(pair["aspect_id"], pair["talent_id"]).with_route(route["route_id"])
    # Reserve the entire ordinary sequence. The training menus distinguish
    # reserved IDs from Talents already learned at the current CL.
    for cl, talent_id in route["ordinary_talent_ids_by_cl"].items():
        state = state.with_ordinary(cl, talent_id)
    return envelope, state


def _training_pages(request, envelope, state, menu):
    page = 1
    while menu is not None:
        yield menu
        if not menu.next_page_id:
            break
        page += 1
        menu = build_step_menu(
            request, envelope, state, step_id=menu.step_id,
            step_kind=menu.step_kind, ordinal=menu.ordinal, page=page,
        )


def response_for_route(
    request, projection, state: CommittedState, route, *, aspect_grant_count,
):
    """Keep the first-cycle pair, ordinary sequence, and constructed training distinct."""
    envelope, state = _route_context(request, projection, state, route)

    events = []
    while True:
        step = next_step(request, envelope, state, events)
        completed = {"event_type": EVENT_STEP_COMMITTED, "step_id": step.step_id}
        if step.step_kind.startswith("treasure_") or (
            step.step_kind in {"insight_priorities", "item_priorities"}
            and state.by_slot.get(step.step_kind)
        ):
            # No optional treasure build or further recommendations after the first.
            events.append(completed)
            continue
        state = step.committed
        if step.action == ACTION_COMPLETE:
            break
        if step.action == ACTION_AUTOCOMMITTED:
            events.append(step.event)
            continue

        menu = step.menu
        options = [option for option in menu.options if not option.is_continuation]
        if step.step_kind == "creation_training":
            # Broaden through actual training slots, not extra CL1 pairs or
            # planning priorities. After that, prefer deepening known Aspects.
            aspect_count = 1 + sum(
                row["choice_type"] == "new_aspect" for row in state.trained_choices
            )
            wanted = 2 if aspect_count < aspect_grant_count else 1
            # Prefer the desired grant type across pages; keep the menu that
            # issued the fallback option so its opaque choice ID stays valid.
            fallback = None
            for page in _training_pages(request, envelope, state, menu):
                eligible = [row for row in page.options if not row.is_continuation]
                options = [row for row in eligible if len(row.choice_ids) == wanted]
                if options:
                    menu = page
                    break
                if fallback is None and eligible:
                    fallback = (page, eligible)
            else:
                if fallback is not None:
                    menu, options = fallback
        assert options, f"No selectable option in the W5 fixture at {step.step_id}"
        option = options[0]
        if step.step_kind == "asi_or_insight":
            # Branches are chosen before the walk commits normal ASI deltas.
            # Count the selected ASI itself so the next dual-kind milestone
            # takes the Insight branch even while that ASI is unresolved.
            branches = state.bounded.get("advancement_milestone_branch_by_milestone_id") or {}
            has_asi = (
                MILESTONE_BRANCH_ABILITY_INCREASE in branches.values()
                or state.bounded.get("ability_score_changes_by_milestone_id")
            )
            branch = (
                MILESTONE_BRANCH_INSIGHT if has_asi
                else MILESTONE_BRANCH_ABILITY_INCREASE
            )
            option = next(row for row in options if row.choice_ids == (branch,))
        elif step.step_kind == "forged_design":
            option = next((row for row in options if row.kind == "none"), option)
        state = commit_option(menu, option.option_id, state)
        events.append(completed)

    response = json.loads(build_response(request, state))
    # The file schema asks for the advertised proficiency maps even when
    # the selected character has no choices in one of those maps.
    advertised = request["bounded_choice_contract"]["fields"]
    for field in (
        "path_skill_choices_by_path_id",
        "origin_skill_choices_by_origin_id",
        "background_language_choices_by_background_id",
    ):
        if field in advertised:
            response["bounded_choices"].setdefault(field, {})
    return response


def aspect_grants(response):
    """Exact non-Background Aspect/bonus pairs the response asks to acquire."""
    acquisition = response["acquisition_intent"]
    return {
        **{pair["aspect_id"]: pair["talent_id"] for pair in acquisition["aspect_free_talent_pairs"]},
        **{
            row["record_id"]: row["bonus_talent_id"]
            for row in acquisition.get("trained_choices", ())
            if row["choice_type"] == "new_aspect"
        },
    }
