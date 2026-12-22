from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from app.core import CORE_PACK_ID, CORE_PACK_VERSION, Database, FoundryError, Settings
from character_creation.compiler_selection_authority import (
    build_compiler_selection_authority,
)
from character_creation.delegated_choice_authority import (
    build_delegated_choice_envelope,
    legal_slot_replacement_ids,
)
from character_creation.service import CharacterCreationExecutionService
from non_aspect_authority import NonAspectAuthorityService
from path_method_authority import CANONICAL_PATH_IDS


APP_ROOT = Path(__file__).resolve().parents[1]

def _content_lock() -> dict:
    return {
        "catalog_build_id": "CG1-AUTHORITY-TEST",
        "lock_hash": "a" * 64,
        "packs": [{
            "pack_id": CORE_PACK_ID,
            "version": CORE_PACK_VERSION,
            "content_hash": "a" * 64,
        }],
    }


def _test_settings(data: Path, vendor: Path) -> Settings:
    return Settings(
        root_dir=APP_ROOT,
        data_dir=data,
        db_path=data / "foundry.sqlite3",
        inbox_dir=data / "inbox",
        exports_dir=data / "exports",
        packs_dir=data / "packs",
        vendor_dir=vendor,
        logs_dir=data / "logs",
        backups_dir=data / "backups",
        security_dir=data / "security",
    )


@pytest.fixture(scope="module")
def pinned_authority(factory_environment) -> dict:
    with TemporaryDirectory(prefix="cg1-selection-authority-") as temporary:
        data = Path(temporary)
        vendor = factory_environment["settings"].vendor_dir
        settings = _test_settings(data, vendor)
        db = Database(settings)
        non_aspect = NonAspectAuthorityService(db)
        yield build_compiler_selection_authority(
            vendor,
            include_complete_foundations=False,
            content_lock=_content_lock(),
            method_records=non_aspect.method_catalog(initial_creation=True)["records"],
            foundation_records=non_aspect.foundation_catalog()["orthodox"],
        )


def _choice(choice_id: str, name: str, **fields: object) -> dict:
    return {
        "choice_id": choice_id,
        "name": name,
        "initial_creation_selectable": True,
        "availability": {"available": True},
        **fields,
    }


def _production_prompt(non_aspect: NonAspectAuthorityService) -> dict:
    methods = non_aspect.method_catalog(initial_creation=True)["records"]
    foundations = non_aspect.foundation_catalog()["orthodox"]
    return {
        "prompt_id": "CG1-AUTHORITY-PROMPT",
        "prompt_sha256": "c" * 64,
        "envelope": {
            "schema_version": "TianxiaFoundry.Stage1Prompt.v1",
            "response_schema_version": "TianxiaFoundry.Stage1Response.v1",
            "decision_slots": [
                {
                    "slot_id": "path_choice",
                    "min_selections": 1,
                    "max_selections": 3,
                    "allow_none": False,
                    "choices": [_choice(path_id, path_id) for path_id in CANONICAL_PATH_IDS],
                },
                {
                    "slot_id": "method_choice",
                    "min_selections": 0,
                    "max_selections": 1,
                    "allow_none": True,
                    "choices": [
                        _choice(row["method_id"], row["name"], initial_creation_selectable=row["initial_creation_selectable"])
                        for row in methods
                    ],
                },
                {
                    "slot_id": "foundation_choice",
                    "min_selections": 0,
                    "max_selections": 1,
                    "allow_none": True,
                    "choices": [_choice(row["foundation_id"], row["display_name"]) for row in foundations],
                },
            ],
            "path_method_authority": {
                "all_path_ids": list(CANONICAL_PATH_IDS),
                "method_granted_path_ids": {},
                "method_access_by_id": {},
            },
        },
    }


def _project() -> dict:
    return {
        "project_id": "CG1-SELECTION-PROJECT",
        "revision": 3,
        "working_name": "Compiler Gate Fixture",
        "user_locks": [{"field": "target_cl", "value": 1, "source": "test"}],
        "content_lock": _content_lock(),
        "event_stream": {"count": 0, "head_hash": None},
    }


def test_production_service_freezes_compiler_gate_and_never_calls_provider(factory_environment) -> None:
    with TemporaryDirectory(prefix="cg1-service-authority-") as temporary:
        data = Path(temporary)
        settings = _test_settings(data, factory_environment["settings"].vendor_dir)
        db = Database(settings)
        # The request reads project_locked_records under the lock proof.
        db.migrate()
        non_aspect = NonAspectAuthorityService(db)
        project = _project()
        prompt = _production_prompt(non_aspect)

        class Stage1:
            def generate_prompt(self, project_id: str) -> dict:
                assert project_id == project["project_id"]
                return deepcopy(prompt)

        class Store:
            def get_project(self, project_id: str) -> dict:
                assert project_id == project["project_id"]
                return {"project": deepcopy(project)}

            def add_server_locked_records(self, project_id: str, records: list[dict]) -> None:
                assert project_id == project["project_id"]
                assert records

        service = CharacterCreationExecutionService(
            db,
            stage1=Stage1(),
            provider=None,
            project_store=Store(),
        )
        class ForbiddenProvider:
            # The controller route binding reads this static identity seam
            # without invoking provider transport; ``None`` records the
            # identity as unavailable. Every other attribute is forbidden.
            selected_ai_identity = None

            def __getattr__(self, name: str) -> object:
                raise AssertionError(f"provider surface accessed: {name}")

        service.provider = ForbiddenProvider()
        request = service._complete_request(project["project_id"], idempotency_key="one-shot")
        envelope = request["delegated_choice_envelope"]
        assert envelope["binding"]["target_cl"] == 1
        assert envelope["binding"]["compiler_selection_authority_sha256"] == envelope["compiler_selection_authority"]["authority_sha256"]
        assert "METHOD-081" in envelope["allowed_choice_ids_by_slot"]["method_choice"]
        assert "FOUNDATION_03_EMPTY_BOWL_SOUL_ANCHOR" in envelope["allowed_choice_ids_by_slot"]["foundation_choice"]
        assert envelope["compiler_selection_authority"]["schema"] == "TianxiaFoundry.CompilerSelectionAuthority.v3"
        assert "heavenly_body_v0_2F" in envelope["allowed_choice_ids_by_slot"]["foundation_choice"]
        assert envelope["compiler_selection_authority"]["provider_policy"]["response_prose_grants_no_authority"] is True


def test_legal_replacements_are_limited_to_compiler_backed_ids(pinned_authority: dict, factory_environment) -> None:
    with TemporaryDirectory(prefix="cg1-prompt-authority-") as temporary:
        data = Path(temporary)
        settings = _test_settings(data, factory_environment["settings"].vendor_dir)
        non_aspect = NonAspectAuthorityService(Database(settings))
        envelope = build_delegated_choice_envelope(
            _project(),
            _production_prompt(non_aspect),
            execution_mode="MANUAL_CHAT",
            idempotency_key="one-shot",
            compiler_selection_authority=pinned_authority,
        )
        plan = {"target_cl": 1}
        selected = {"path_choice": [CANONICAL_PATH_IDS[0]], "method_choice": ["METHOD-001"]}
        replacements = legal_slot_replacement_ids(envelope, plan, selected, "method_choice")
        assert replacements
        assert set(replacements) <= set(pinned_authority["method_choice"]["compiler_backed_ids"])
        assert "METHOD-081" in replacements
        assert "FOUNDATION_03_EMPTY_BOWL_SOUL_ANCHOR" not in envelope["allowed_choice_ids_by_slot"]["foundation_choice"]


def test_exact_method_plan_that_cannot_be_selected_fails_closed_before_any_provider_call(pinned_authority: dict, factory_environment) -> None:
    # Corpus release makes METHOD-081 compiler-backed. An explicitly unavailable
    # route must still fail closed before a provider call, even with that backing.
    with TemporaryDirectory(prefix="cg1-exact-method-") as temporary:
        non_aspect = NonAspectAuthorityService(Database(_test_settings(Path(temporary), factory_environment["settings"].vendor_dir)))
        prompt = _production_prompt(non_aspect)
        method_slot = next(row for row in prompt["envelope"]["decision_slots"] if row["slot_id"] == "method_choice")
        next(row for row in method_slot["choices"] if row["choice_id"] == "METHOD-081")["availability"] = {"available": False}
        project = _project()
        project["user_locks"] = [
            *project["user_locks"],
            {"field": "character_sheet.method_planning_mode", "value": "EXACT", "source": "test"},
            {"field": "character_sheet.planning_preferences", "value": {"method_exact_choice_id": "METHOD-081"}, "source": "test"},
        ]
        with pytest.raises(FoundryError) as caught:
            build_delegated_choice_envelope(
                project,
                prompt,
                execution_mode="MANUAL_CHAT",
                idempotency_key="one-shot",
                compiler_selection_authority=pinned_authority,
            )
        assert caught.value.code == "CG1_METHOD_EXACT_PLAN_UNAVAILABLE"
        assert caught.value.details["method_id"] == "METHOD-081"
        assert caught.value.details["reasons"]
        assert "METHOD-081" not in caught.value.details["allowed_method_ids"]
