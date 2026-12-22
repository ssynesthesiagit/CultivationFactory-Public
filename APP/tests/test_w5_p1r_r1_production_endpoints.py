from __future__ import annotations

import io
import json
import zipfile
import uuid
from copy import deepcopy
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from ai_provider.secrets import InMemorySecretStore
from app.api import create_app
from app.core import Database, Settings, canonical_json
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
from character_creation.current_fixture import W5_PROJECT_ID, create_fresh_project
from character_creation.delegated_choice_authority import build_delegated_choice_envelope
from character_creation.service import _provider_payload
from non_aspect_authority.service import NonAspectAuthorityService
from tests.cat3_p1r_browser_harness import (
    PRIORITY_FIXTURES,
    ASPECTS,
    complete_cat3_plan,
)
from tests.r4v_harness import provision_external_test_key
from vendor_adapter.service import FactoryAdapter

ROOT = Path(__file__).resolve().parents[1]
BINDING_CODE = "CG1_COMPLETE_RESPONSE_REQUEST_HASH_MISMATCH"
BINDING_MESSAGE = (
    "The complete response is not bound to this exact active request. "
    "Prepare a new response from this run's complete request and try again."
)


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
    if context["behavior"] == "wrong_hash":
        # Keep the legacy W5 response for the binding rejection, where no
        # acquisitions can be materialized.
        plan = complete_cat3_plan(
            app.state.db,
            request["project_id"],
            stage1_prompt=request["stage1_prompt"],
            delegated_envelope=request.get("delegated_choice_envelope"),
        )
        plan["request_sha256"] = "0" * 64
        return plan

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


def _assert_binding_409(response) -> None:
    assert response.status_code == 409, response.text
    assert response.json() == {
        "error": {"code": BINDING_CODE, "message": BINDING_MESSAGE, "details": response.json()["error"]["details"]}
    }


def test_w5_p1r_r1_real_application_endpoints_and_provider(tmp_path: Path, monkeypatch) -> None:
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

        # A response copied from another run, an all-zero hash, and a missing hash all fail with one exact 409.
        copied_id = _new_project(app, "w5-r1-manual-copied-target")
        copied = _start(client, headers, copied_id, "MANUAL_CHAT", "w5.r1.manual.copied")
        copied_plan = deepcopy(incomplete)
        copied_response = client.post(
            f"/api/character-creation/runs/{copied['run_id']}/manual-response",
            headers=headers,
            json={"response_text": canonical_json(copied_plan), "request_sha256": copied["request"]["request_sha256"]},
        )
        _assert_binding_409(copied_response)

        for label, value in (("zeros", "0" * 64), ("missing", None)):
            run = _start(client, headers, manual_id, "MANUAL_CHAT", f"w5.r1.manual.{label}")
            plan = {"schema": "TianxiaFoundry.CharacterCreationPlan.v2"}
            if value is not None:
                plan["request_sha256"] = value
            response = client.post(
                f"/api/character-creation/runs/{run['run_id']}/manual-response",
                headers=headers,
                json={"response_text": canonical_json(plan), "request_sha256": run["request"]["request_sha256"]},
            )
            _assert_binding_409(response)
            assert client.get(f"/api/character-creation/runs/{run['run_id']}").json()["status"] == "WAITING_FOR_RESPONSE"

        # Raw JSON and ZIP response-file surfaces share the same central binding gate.
        file_run = _start(client, headers, manual_id, "MANUAL_CHAT", "w5.r1.manual.file")
        file_plan = {"schema": "TianxiaFoundry.CharacterCreationPlan.v2", "request_sha256": file_run["request"]["request_sha256"]}
        file_response = client.post(
            f"/api/character-creation/runs/{file_run['run_id']}/manual-response-file?filename=response.json",
            headers=headers,
            content=canonical_json(file_plan).encode("utf-8"),
        )
        assert file_response.status_code == 200, file_response.text
        assert file_response.json()["blockers"][0]["code"] == "CG1_PLAN_BLOCKED"

        zip_run = _start(client, headers, manual_id, "MANUAL_CHAT", "w5.r1.manual.zip")
        bad_zip_plan = {"schema": "TianxiaFoundry.CharacterCreationPlan.v2", "request_sha256": "0" * 64}
        payload = io.BytesIO()
        with zipfile.ZipFile(payload, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("response.json", canonical_json(bad_zip_plan))
        zip_response = client.post(
            f"/api/character-creation/runs/{zip_run['run_id']}/manual-response-file?filename=response.zip",
            headers=headers,
            content=payload.getvalue(),
        )
        _assert_binding_409(zip_response)
        assert _project_identity(app, manual_id) == manual_before

        # The accepted current production fixture has an immutable proof prefix bound to W5_PROJECT_ID.
        created = create_fresh_project(app.state.db, project_id=W5_PROJECT_ID)
        production_id = created["project_id"]
        production_before = _project_identity(app, production_id)

        # A production provider response with the wrong active hash fails before scratch compilation.
        context["behavior"] = "wrong_hash"
        wrong = _start(client, headers, production_id, "STANDARD_API", "w5.r1.standard.wronghash")
        assert wrong["status"] == "NEEDS_REVIEW"
        assert wrong["blockers"][0]["code"] == BINDING_CODE
        assert wrong["dry_run"] == {}
        assert _project_identity(app, production_id) == production_before

        # Provider failure returns truthfully to Manual Chat without canonical mutation.
        context["behavior"] = "http_error"
        failure = _start(client, headers, production_id, "AUTO_FINALIZE_WHEN_CLEAN", "w5.r1.auto.failure")
        assert failure["execution_mode"] == "MANUAL_CHAT"
        assert failure["status"] == "WAITING_FOR_RESPONSE"
        assert failure["transport"]["provider_called"] is True
        assert failure["warnings"][0]["code"] == "CG1_PROVIDER_EXECUTION_FAILED_FALLBACK_MANUAL"
        assert not failure["commit"] and not failure["dry_run"]
        assert _project_identity(app, production_id) == production_before

        # Real AIProviderService: use one server-generated normal-wizard project
        # through Standard review and Auto finalization. The legacy sealed W5
        # fixture above remains unchanged and retains its historical event shape.
        # Standard band, as in test_win1_normal_first_cycle_catalog_lock:
        # creation-training counts are optional there, while rival/boss
        # requires three trained choices per CL that the legacy CAT3
        # provider plan does not carry. This proof covers the endpoints.
        context.update(
            normal_name="CAT3 external-provider production endpoint proof",
            normal_concept="Typed current-authority production endpoint proof",
        )
        normal = app.state.character_builder.create_project(
            working_name=context["normal_name"],
            concept=context["normal_concept"],
            target_cl=7,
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

        # Standard API performs two isolated builds and stops for owner review.
        context["behavior"] = "clean"
        standard = _start(client, headers, normal_id, "STANDARD_API", "w5.r1.standard.clean")
        assert standard["status"] == "READY_FOR_REVIEW", canonical_json(
            {"status": standard["status"], "blockers": standard["blockers"]}
        )
        assert standard["dry_run"]["independent_compilations"] == 2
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

        # Finalize the reviewed candidate from that exact run and snapshot.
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
    request, projection, state: CommittedState, route, *, aspect_grant_count, take_insights=False,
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
                MILESTONE_BRANCH_INSIGHT if take_insights and has_asi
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


def test_finalize_after_owner_edits_publishes_one_candidate_identity(tmp_path, monkeypatch):
    """Exercise the real Stage 2 authority with an edited review candidate.

    Use the standard CL7 fixture proven above, not the REC1 maximal CL20
    rival/boss dual-path fixture: the candidate-identity invariant does not
    depend on target CL, power band, or path count, and the maximal fixture
    pushed this file over its job memory cap.
    """
    monkeypatch.setenv("TIANXIA_CONCEPT_EMBEDDINGS", "0")
    monkeypatch.setenv("TIANXIA_AUTO_TOKEN", "0")
    settings = Settings.from_env(ROOT, tmp_path / "data")
    db = Database(settings)
    db.migrate()
    configured = FactoryAdapter(db).configure()
    CatalogService(db).rebuild_core(Path(configured["factory_root"]))
    app = create_app(settings)

    with TestClient(app) as client:
        headers = {"X-Foundry-Token": client.get("/api/session").json()["token"]}
        created = app.state.character_builder.create_project(
            working_name="",
            concept="",
            target_cl=7,
            power_band="standard",
            source_reference="Owner edit candidate identity",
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
        locks = {row["field"]: row["value"] for row in created["project"]["user_locks"]}
        assert locks.get("character.identity.display_name") is None
        assert not locks.get("concept")
        project_id = created["project"]["project_id"]
        route = _presented_route_before_commit(app, project_id)
        pair = route["free_talent_pair"]
        committed_choices = app.state.character_builder.commit_catalog_choices(
            project_id,
            acquired_aspect_ids=[pair["aspect_id"]],
            free_talent_grants={pair["aspect_id"]: pair["talent_id"]},
            ordinary_talent_ids=route["ordinary_talent_ids"],
        )
        assert committed_choices["evidence_issued"] is False
        assert committed_choices["grant_plan"]["ready"] is True
        started = _start(client, headers, project_id, "MANUAL_CHAT", "w5.r1.owner-edit.identity")
        run_id = started["run_id"]
        url = f"/api/character-creation/runs/{run_id}"
        run = app.state.character_creation.get(run_id)
        response = _bound_plan(app, run["request"], {
            "behavior": "clean",
            "normal_name": "CAT3 external-provider production endpoint proof",
            "normal_concept": "Typed current-authority production endpoint proof",
            "normal_route": route,
        })
        upload = client.post(
            f"{url}/manual-response-file",
            params={"filename": "owner-edit-candidate.json"},
            headers={**headers, "Content-Type": "application/json"},
            content=canonical_json(response).encode("utf-8"),
        )
        assert upload.status_code == 200, upload.text
        reviewed = upload.json()
        assert reviewed["status"] == "READY_FOR_REVIEW", reviewed["blockers"]
        reviewed_identity = app.state.character_creation.get(run_id)["dry_run"]["candidate_identity"]

        name, concept = "Owner's Revised Character", "A wanderer writing a new story."
        edit = client.post(f"{url}/descriptive-fields", headers=headers, json={"name": name, "concept": concept})
        assert edit.status_code == 200, edit.text
        accepted = edit.json()["owner_descriptive_fields"]["accepted"]
        assert accepted["identity"]["name"] == name
        assert accepted["concept"] == concept

        finalized = client.post(f"{url}/finalize", headers=headers, json={})
        assert finalized.status_code == 200, finalized.text
        assert finalized.json()["status"] == "CLEAN_AND_FINALIZED"
        # The finished character opens at the table.
        sheet = client.get(f"/api/tabletop/characters/{project_id}/sheet")
        assert sheet.status_code == 200, sheet.text
        with db.connection() as conn:
            row = conn.execute(
                "SELECT dry_run_json, quality_json, commit_json FROM character_creation_runs WHERE run_id=?",
                (run_id,),
            ).fetchone()
        candidate, quality, commit = (json.loads(column) for column in row)
        assert candidate["candidate_identity"] != reviewed_identity
        assert candidate["candidate_identity"] == quality["candidate_identity"] == commit["approved_candidate_identity"]
