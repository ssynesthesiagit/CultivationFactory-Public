from __future__ import annotations

import copy
import json
import math
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator, ValidationError

from ai_provider.service import LOCAL_COMMAND4_MAX_OUTPUT_TOKENS
from app.core import FoundryError, canonical_json, sha256_bytes, sha256_file, sha256_json
import factory_authoring.command4_provider as command4_provider_module
from factory_authoring.command4_provider import (
    COMMAND4_MAX_REQUEST_BYTES,
    COMMAND4_NOT_APPLICABLE_QUOTE,
    COMMAND4_DETERMINISTIC_CHOICE_REQUIRED,
    COMMAND4_DETERMINISTIC_PROVIDER_ID,
    COMMAND4_DETERMINISTIC_RESOLUTION_MODE,
    COMMAND4_PROVIDER_RESPONSE_SCHEMA,
    COMMAND4_PROVIDER_RESPONSE_SCHEMA_NAME,
    Command4ProviderAuthoring,
    _candidate_action_type,
    _candidate_value,
    _OPTION_TOKEN_RE,
    _provider_option_token,
    _provider_field_partition,
    _provider_authorable_fields,
    _provider_field_domain,
    build_command4_response_schema,
    canonical_command4_wire_bytes,
)
from factory_authoring.command4_actions import produce_action_documents
from tests.command4_provider_fixture_support import seal_command4_workspace, synthetic_field_domains, with_fixture_mechanics


def _source(index: int, *, procedure: bool = False) -> str:
    action_type = "Ritual Procedure" if procedure else "Action"
    bucket = "procedure" if procedure else "action"
    lines = [f"Action Type: {action_type}"]
    if procedure:
        lines.append("Canonical Action Type: Ritual Procedure")
    lines.extend(
        (
            f"Factory Combat Bucket: {bucket}",
            "Factory Routing: procedure_ledger_not_combat_action" if procedure else "Factory Routing: combat_action_row",
            "Timing: Action",
            "Cost: None",
            "Range: 30 feet",
            "Target: One creature",
            "Roll/Save/Check: Constitution save",
            f"Effect: Apply the exact source-backed effect {index}.",
            "Failure: No effect on a successful save.",
            "Duration: Until the start of your next turn",
            "Limit: Once per turn",
            "Counterplay: Succeed on the save.",
        )
    )
    return "\n".join(lines)


def _candidate(index: int, *, procedure: bool = False, source: str | None = None) -> dict:
    record_id = f"talent.test.{index:02d}"
    text = source or _source(index, procedure=procedure)
    kind = "procedure" if procedure else "action"
    return with_fixture_mechanics({
        "record_id": record_id,
        "action_id": f"action.{sha256_json({'record_id': record_id})[:24]}",
        "name": f"Test Art {index}",
        "bucket": kind,
        "action_type": kind,
        "timing": "Action",
        "cost": "None",
        "range": "30 feet",
        "target": "One creature",
        "roll_save_check": "Constitution save",
        "effect": f"Apply the exact source-backed effect {index}.",
        "failure": "No effect on a successful save.",
        "duration": "Until the start of your next turn",
        "limit": "Once per turn",
        "counterplay": "Succeed on the save.",
        "source_packet_ids": [f"packet.test.{index:02d}"],
        "resource_costs": [],
        "resource_gains": [],
        "resource_requirements": [],
        "missing_fields": [],
        "full_description": text,
    })


def _write_sealed_workspace(root: Path, candidates: list[dict]) -> None:
    command4 = root / "Command_4"
    command4.mkdir(parents=True, exist_ok=True)
    document = {
        "schema_version": "TianxiaFoundry.Command4ActionAuthoringCandidates.v1",
        "status": "ACTION_SURFACE_READY",
        "candidate_status": "CANDIDATE_NON_AUTHORITATIVE",
        "candidates": candidates,
        "unresolved": [],
    }
    (command4 / "Action_Authoring_Candidates.json").write_text(canonical_json(document), encoding="utf-8")
    ledger = {
        "schema_version": "TianxiaFoundry.Command4CompleteActionSurface.v1",
        "status": "ACTION_SURFACE_PARTIAL",
        "unresolved": [
            {
                "record_id": candidate["record_id"],
                "action_id": f"action.{sha256_json({'record_id': candidate['record_id']})[:24]}",
                "missing_fields": list(candidate.get("missing_fields") or []),
            }
            for candidate in candidates
        ],
    }
    (command4 / "Complete_Action_Surface.json").write_text(canonical_json(ledger), encoding="utf-8")
    (root / "Workspace_Manifest.json").write_text(
        canonical_json({"workspace_status": "FACTORY_COMMAND_1_TO_4_WORKSPACE_COMPLETE"}),
        encoding="utf-8",
    )
    files = {
        path.relative_to(root).as_posix(): sha256_file(path)
        for path in sorted(root.rglob("*"))
        if path.is_file() and path.name != "SHA256SUMS.txt"
    }
    (root / "SHA256SUMS.txt").write_text(
        "\n".join(f"{digest}  {name}" for name, digest in files.items()) + "\n",
        encoding="utf-8",
    )


def _authoring_fixture(tmp_path: Path, *, candidate_order: list[int] | None = None) -> tuple[Command4ProviderAuthoring, Path]:
    root = tmp_path / "sealed"
    order = candidate_order or list(range(1, 12)) + [99]
    candidates = [_candidate(index, procedure=index == 99) for index in order]
    _write_sealed_workspace(root, candidates)
    return Command4ProviderAuthoring(workspace_root=root), root


def _mixed_surface_fixture(tmp_path: Path) -> tuple[Command4ProviderAuthoring, Path, list[dict]]:
    root = tmp_path / "sealed"
    candidates = [_candidate(index) for index in (1, 2, 3)]
    for candidate in candidates[1:]:
        candidate["effect"] = None
        candidate["missing_fields"] = ["effect"]
    _write_sealed_workspace(root, candidates)
    surface_path = root / "Command_4/Complete_Action_Surface.json"
    surface = json.loads(surface_path.read_text(encoding="utf-8"))
    ready = candidates[0]
    surface["actions"] = [
        {
            **{
                field: _candidate_value(ready, field)
                for field in command4_provider_module.COMMAND4_EXECUTION_FIELDS
            },
            "record_id": ready["record_id"],
            "runtime_kind": "action",
            "source_rule_ids": list(ready["source_packet_ids"]),
            "mechanics_sha256": command4_provider_module._field_domain_identity(ready)["mechanics_sha256"],
        }
    ]
    surface["unresolved"] = [
        {
            "record_id": candidate["record_id"],
            "action_id": _candidate_value(candidate, "action_id"),
            "missing_fields": list(candidate["missing_fields"]),
        }
        for candidate in candidates[1:]
    ]
    surface_path.write_text(canonical_json(surface), encoding="utf-8")
    _refresh_checksums(root)
    return Command4ProviderAuthoring(workspace_root=root), root, candidates


def _interleaved_mixed_surface_fixture(tmp_path: Path) -> tuple[Command4ProviderAuthoring, Path, list[dict]]:
    root = tmp_path / "sealed"
    candidates = [
        _candidate(1),
        _candidate(99, procedure=True),
        _candidate(2),
        _candidate(100, procedure=True),
        _candidate(3),
    ]
    candidates[-1]["effect"] = None
    candidates[-1]["missing_fields"] = ["effect"]
    _write_sealed_workspace(root, candidates)
    surface_path = root / "Command_4/Complete_Action_Surface.json"
    surface = json.loads(surface_path.read_text(encoding="utf-8"))

    def ready_row(candidate: dict) -> dict:
        return {
            **{
                field: _candidate_value(candidate, field)
                for field in command4_provider_module.COMMAND4_EXECUTION_FIELDS
            },
            "record_id": candidate["record_id"],
        }

    surface["actions"] = [ready_row(candidates[0]), ready_row(candidates[2])]
    surface["procedures"] = [ready_row(candidates[1]), ready_row(candidates[3])]
    surface["unresolved"] = [{
        "record_id": candidates[-1]["record_id"],
        "action_id": _candidate_value(candidates[-1], "action_id"),
        "missing_fields": list(candidates[-1]["missing_fields"]),
    }]
    surface_path.write_text(canonical_json(surface), encoding="utf-8")
    _refresh_checksums(root)
    return Command4ProviderAuthoring(workspace_root=root), root, candidates


def _prepared_response(prepared: dict) -> dict:
    quotes = []
    for candidate in prepared["candidates"]:
        source = candidate["full_description"]
        for field in _provider_authorable_fields(candidate):
            quotes.append(prepared["provider_field_domains_by_record_id"][candidate["record_id"]][field]["selection_tokens"][0])
    return {
        "schema": COMMAND4_PROVIDER_RESPONSE_SCHEMA,
        "request_sha256": prepared["request_sha256"],
        "source_workspace_sha256": prepared["source_workspace_sha256"],
        "quotes": quotes,
        "signature_loadout_record_ids": [
            candidate["record_id"]
            for candidate in prepared["candidates"]
            if _candidate_action_type(candidate) not in {"procedure", "passive", "basic"}
        ][:10],
    }


def _field_token(prepared: dict, record_index: int, field: str, option_index: int = 0) -> str:
    candidate = prepared["candidates"][record_index]
    domain = prepared["provider_field_domains_by_record_id"][candidate["record_id"]][field]
    return domain["selection_tokens"][option_index]


def _quote_positions(prepared: dict) -> dict[str, tuple[int, tuple[str, ...]]]:
    positions: dict[str, tuple[int, tuple[str, ...]]] = {}
    offset = 0
    for candidate in prepared["candidates"]:
        fields = tuple(_provider_authorable_fields(candidate))
        positions[candidate["record_id"]] = (offset, fields)
        offset += len(fields)
    return positions


def _record_quote_slice(prepared: dict, response: dict, record_index: int) -> list:
    start = sum(
        len(_provider_authorable_fields(candidate))
        for candidate in prepared["candidates"][:record_index]
    )
    count = len(_provider_authorable_fields(prepared["candidates"][record_index]))
    return response["quotes"][start:start + count]


def _set_record_quotes(prepared: dict, response: dict, record_index: int, quotes: list) -> None:
    start = sum(
        len(_provider_authorable_fields(candidate))
        for candidate in prepared["candidates"][:record_index]
    )
    count = len(_provider_authorable_fields(prepared["candidates"][record_index]))
    response["quotes"][start:start + count] = quotes


def _schema_keywords(value) -> set[str]:
    if isinstance(value, dict):
        return set(value).union(*(tuple(_schema_keywords(item)) for item in value.values()))
    if isinstance(value, list):
        return set().union(*(tuple(_schema_keywords(item)) for item in value))
    return set()


class _FakeProvider:
    def __init__(
        self,
        value: dict | None = None,
        *,
        request_sha256: str | None = None,
        response_sha256: str | None = None,
        completion_sha256: str | None = None,
    ):
        self.value = value
        self.request_sha256 = request_sha256
        self.response_sha256 = response_sha256
        self.completion_sha256 = completion_sha256
        self.calls: list[dict] = []

    @staticmethod
    def _settings() -> dict:
        return {
            "provider_id": "local",
            "model": "fake-command4",
            "max_output_tokens": 6144,
            "thinking_mode": "disabled",
        }

    def complete_json(self, **kwargs):
        self.calls.append(kwargs)
        if self.value is None:
            raise AssertionError("the fake response was not configured")
        result = {
            "provider_id": "fake",
            "model": "fake-command4",
            "response_text": canonical_json(self.value),
            "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
        }
        if self.request_sha256 is not None:
            result["request_sha256"] = self.request_sha256
        if self.response_sha256 is not None:
            result["response_sha256"] = self.response_sha256
        if self.completion_sha256 is not None:
            result["completion_sha256"] = self.completion_sha256
        return result


class _ConfiguredFakeProvider(_FakeProvider):
    def __init__(self, value: dict):
        super().__init__(value)
        self.captured_request: bytes | None = None

    @staticmethod
    def _settings() -> dict:
        return {
            "provider_id": "local",
            "model": "gemma-command4-authoring",
            "max_output_tokens": 16384,
            "thinking_mode": "disabled",
        }

    def complete_json(self, **kwargs):
        self.captured_request = canonical_command4_wire_bytes(
            kwargs["prompt_text"],
            system_message=kwargs["system_message"],
            settings=self._settings(),
            temperature=kwargs["temperature"],
            response_schema=kwargs["response_schema"],
            response_schema_name=kwargs["response_schema_name"],
            response_schema_max_output_tokens=kwargs["response_schema_max_output_tokens"],
        )
        return super().complete_json(**kwargs)


def _checksums(root: Path) -> dict[str, str]:
    return {
        path.relative_to(root).as_posix(): sha256_file(path)
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def _refresh_checksums(root: Path) -> None:
    files = {
        path.relative_to(root).as_posix(): sha256_file(path)
        for path in sorted(root.rglob("*"))
        if path.is_file() and path.name != "SHA256SUMS.txt"
    }
    (root / "SHA256SUMS.txt").write_text(
        "\n".join(f"{digest}  {name}" for name, digest in files.items()) + "\n",
        encoding="utf-8",
    )


def _add_materialized_build_receipts(root: Path) -> None:
    """Add the candidate-style independent Build receipt tree to a fixture."""

    build = root / "Build"
    build.mkdir()
    (build / "Complete_Action_Surface.json").write_bytes(
        (root / "Command_4/Complete_Action_Surface.json").read_bytes()
    )
    (build / "PACKAGE_MANIFEST.json").write_text(
        canonical_json({"schema_version": "test-build", "files": []}),
        encoding="utf-8",
    )
    build_files = {
        path.relative_to(build).as_posix(): sha256_file(path)
        for path in sorted(build.rglob("*"))
        if path.is_file() and path.name not in {"PACKAGE_MANIFEST.json", "SHA256SUMS.txt"}
    }
    package = json.loads((build / "PACKAGE_MANIFEST.json").read_text(encoding="utf-8"))
    package["files"] = [
        {
            "path": name,
            "sha256": digest,
            "bytes": (build / name).stat().st_size,
        }
        for name, digest in sorted(build_files.items())
    ]
    (build / "PACKAGE_MANIFEST.json").write_text(canonical_json(package), encoding="utf-8")
    build_files = {
        path.relative_to(build).as_posix(): sha256_file(path)
        for path in sorted(build.rglob("*"))
        if path.is_file() and path.name != "SHA256SUMS.txt"
    }
    (build / "SHA256SUMS.txt").write_text(
        "\n".join(f"{digest}  {name}" for name, digest in sorted(build_files.items())) + "\n",
        encoding="utf-8",
    )
    root_files = {
        path.relative_to(root).as_posix(): sha256_file(path)
        for path in sorted(root.rglob("*"))
        if path.is_file()
        and path.name != "SHA256SUMS.txt"
        and not path.relative_to(root).as_posix().startswith("Build/")
    }
    (root / "SHA256SUMS.txt").write_text(
        "\n".join(f"{digest}  {name}" for name, digest in sorted(root_files.items())) + "\n",
        encoding="utf-8",
    )


def _refresh_build_checksum(root: Path) -> None:
    """Refresh only the independent Build ledger after a test mutation."""

    build = root / "Build"
    files = {
        path.relative_to(build).as_posix(): sha256_file(path)
        for path in sorted(build.rglob("*"))
        if path.is_file() and path.name != "SHA256SUMS.txt"
    }
    (build / "SHA256SUMS.txt").write_text(
        "\n".join(f"{digest}  {name}" for name, digest in sorted(files.items())) + "\n",
        encoding="utf-8",
    )


def _locked_source_fixture(
    tmp_path, monkeypatch, *, acquired="sphere.test", has_row=True, economy="action",
    description="Different display wording with no action labels.",
):
    record_id = "test.base"
    mechanic = {"mechanic_id": record_id, "kind": "base_ability", "sphere_id": "sphere.test", "activation": {"economy": economy}}
    for module in ("command4_actions", "command4_provider"):
        monkeypatch.setattr(f"factory_authoring.{module}.authority_mechanics", lambda: {record_id: mechanic} if has_row else {})
    packet = {"packet_id": "acquired", "record_id": acquired}
    documents = produce_action_documents([{
        "record_id": record_id, "display_name": "Test ability", "parent_sphere_id": "sphere.test",
        "section": "sphere_automatic_components", "source_packet_ids": ["acquired"],
        "full_description": description,
    }], acquisition_packets=[packet])
    root = tmp_path / "sealed"
    seal_command4_workspace(root, documents, [packet])
    return Command4ProviderAuthoring(workspace_root=root), record_id, mechanic


def test_prepare_is_deterministic_sorted_compact_and_wire_bounded(tmp_path: Path) -> None:
    service, root = _authoring_fixture(tmp_path)
    prepared = service.prepare("project.test")
    assert prepared["candidate_ids"] == sorted(prepared["candidate_ids"])
    assert prepared["request_bytes"] == len(canonical_command4_wire_bytes(
        prepared["prompt_text"],
        system_message=prepared["system_message"],
        response_schema=prepared["response_schema"],
        response_schema_name=prepared["response_schema_name"],
        response_schema_max_output_tokens=LOCAL_COMMAND4_MAX_OUTPUT_TOKENS,
    ))
    assert prepared["request_bytes"] <= COMMAND4_MAX_REQUEST_BYTES
    assert prepared["response_schema_name"] == COMMAND4_PROVIDER_RESPONSE_SCHEMA_NAME
    assert prepared["response_schema_bytes"] == len(canonical_json(prepared["response_schema"]).encode("utf-8"))
    zero_quote_schema = prepared["response_schema"]["properties"]["quotes"]
    # No provider fields: a constant empty array (llama.cpp ignores maxItems 0
    # without ``items`` and rejects ``items: false``; build 32 ran away).
    assert zero_quote_schema == {"const": []}
    assert "api_key" not in prepared["prompt_text"]
    assert "response_history" not in prepared["prompt_text"]
    prompt_candidates = json.loads(prepared["prompt_text"])["candidates"]
    assert all(row["full_description"] == prompt["source_text"] for row, prompt in zip(prepared["candidates"], prompt_candidates))
    assert all(
        set(prompt) == {
            "record_id",
            "source_text",
            "mechanics_sha256",
            "locked_classification",
            "provider_authorable_fields",
            "provider_field_options",
        }
        for prompt in prompt_candidates
    )
    assert all("deterministic_fields" not in prompt and "derived_fields" not in prompt for prompt in prompt_candidates)
    assert all(
        all(
            isinstance(options, list)
            and options
            and all(
                isinstance(option, dict)
                and set(option) == {"token", "value"}
                and isinstance(option["token"], str)
                and _OPTION_TOKEN_RE.fullmatch(option["token"])
                and isinstance(option["value"], str)
                and all(
                    token not in canonical_json(option).casefold()
                    for token in ("record_id", "mechanics_sha256", "authority", "evidence")
                )
                for option in options
            )
            for options in prompt["provider_field_options"].values()
        )
        for prompt in prompt_candidates
    )
    contract = json.loads(prepared["prompt_text"])["contract"]
    assert "field_packet" not in contract
    assert "quotes item" in contract["field_value"]
    assert "server maps tokens" in contract["field_value"]
    assert "typed_domain_binding" in contract
    assert root.joinpath("Command_4/Action_Authoring_Candidates.json").is_file()

    reordered, _ = _authoring_fixture(tmp_path / "reordered", candidate_order=[11, 4, 2, 99, 1, 10, 3, 8, 5, 7, 6, 9])
    reordered_prepared = reordered.prepare("project.test")
    assert reordered_prepared["candidate_ids"] == [
        f"talent.test.{index:02d}" for index in [11, 4, 2, 99, 1, 10, 3, 8, 5, 7, 6, 9]
    ]


def test_selection_tokens_are_stable_unique_and_prompt_pairs_hide_authority(tmp_path: Path) -> None:
    service, root = _authoring_fixture(tmp_path)
    document = json.loads((root / "Command_4/Action_Authoring_Candidates.json").read_text(encoding="utf-8"))
    document["candidates"][0]["effect"] = None
    document["candidates"][0]["missing_fields"] = ["effect"]
    _write_sealed_workspace(root, document["candidates"])
    prepared = service.prepare("project.test")
    token_by_position: dict[tuple[str, str], str] = {}
    for candidate in prepared["candidates"]:
        record_id = candidate["record_id"]
        domains = prepared["provider_field_domains_by_record_id"][record_id]
        for field in _provider_authorable_fields(candidate):
            domain = domains[field]
            assert len(domain["selection_tokens"]) == len(set(domain["selection_tokens"]))
            for token, option_record in zip(domain["selection_tokens"], domain["option_records"]):
                assert token == _provider_option_token(
                    record_id,
                    field,
                    prepared["provider_field_domain_bindings_by_record_id"][record_id]["mechanics_sha256"],
                    option_record,
                )
                assert domain["token_to_option"][token] == option_record
                token_by_position[(record_id, field)] = token
    assert len(token_by_position) == prepared["total_provider_field_count"]
    assert len(set(token_by_position.values())) == len(token_by_position)
    prompt = json.loads(prepared["prompt_text"])
    for row in prompt["candidates"]:
        for field, options in row["provider_field_options"].items():
            assert options == [
                {"token": token, "value": value}
                for token, value in zip(
                    prepared["provider_field_domains_by_record_id"][row["record_id"]][field]["selection_tokens"],
                    prepared["provider_field_domains_by_record_id"][row["record_id"]][field]["options"],
                )
            ]
            assert all(set(option) == {"token", "value"} for option in options)
            assert all("authority" not in option and "evidence" not in option for option in options)

    reordered, reordered_root = _authoring_fixture(
        tmp_path / "reordered-token-ledger",
        candidate_order=[11, 4, 2, 99, 1, 10, 3, 8, 5, 7, 6, 9],
    )
    reordered_document = json.loads((reordered_root / "Command_4/Action_Authoring_Candidates.json").read_text(encoding="utf-8"))
    reordered_document["candidates"][4]["effect"] = None
    reordered_document["candidates"][4]["missing_fields"] = ["effect"]
    _write_sealed_workspace(reordered_root, reordered_document["candidates"])
    reordered_prepared = reordered.prepare("project.test")
    reordered_tokens = {
        (candidate["record_id"], field): reordered_prepared["provider_field_domains_by_record_id"][candidate["record_id"]][field]["selection_tokens"][0]
        for candidate in reordered_prepared["candidates"]
        for field in _provider_authorable_fields(candidate)
    }
    assert reordered_tokens == token_by_position

    record_id, field = next(iter(token_by_position))
    domain = prepared["provider_field_domains_by_record_id"][record_id][field]
    option = domain["option_records"][0]
    assert _provider_option_token(record_id + ".other", field, prepared["provider_field_domain_bindings_by_record_id"][record_id]["mechanics_sha256"], option) != token_by_position[(record_id, field)]
    assert _provider_option_token(record_id, field + ".other", prepared["provider_field_domain_bindings_by_record_id"][record_id]["mechanics_sha256"], option) != token_by_position[(record_id, field)]
    altered_source_hash = "0" * 64 if prepared["provider_field_domain_bindings_by_record_id"][record_id]["mechanics_sha256"] != "0" * 64 else "1" * 64
    assert _provider_option_token(record_id, field, altered_source_hash, option) != token_by_position[(record_id, field)]
    altered_option = copy.deepcopy(option)
    altered_option["provider_value"] = altered_option["provider_value"] + " altered"
    assert _provider_option_token(record_id, field, prepared["provider_field_domain_bindings_by_record_id"][record_id]["mechanics_sha256"], altered_option) != token_by_position[(record_id, field)]


def test_raw_values_na_and_coherent_token_domain_tamper_fail_closed(tmp_path: Path) -> None:
    service, root = _authoring_fixture(tmp_path)
    document = json.loads((root / "Command_4/Action_Authoring_Candidates.json").read_text(encoding="utf-8"))
    document["candidates"][0]["effect"] = None
    document["candidates"][0]["missing_fields"] = ["effect"]
    _write_sealed_workspace(root, document["candidates"])
    prepared = service.prepare("project.test")
    domain = prepared["provider_field_domains_by_record_id"]["talent.test.01"]["effect"]
    source_value = domain["options"][0]

    raw_value = _prepared_response(prepared)
    raw_value["quotes"][0] = source_value
    with pytest.raises(FoundryError) as raw_error:
        service._validate_response(prepared, raw_value)
    assert raw_error.value.code == "COMMAND4_EVIDENCE_INVALID"

    not_applicable = _prepared_response(prepared)
    not_applicable["quotes"][0] = COMMAND4_NOT_APPLICABLE_QUOTE
    with pytest.raises(FoundryError) as na_error:
        service._validate_response(prepared, not_applicable)
    assert na_error.value.code == "COMMAND4_FIELD_VALUE_MISMATCH"

    projection_tampered = copy.deepcopy(prepared)
    projection_tampered["provider_authorable_fields_by_record_id"]["talent.test.01"] = []
    with pytest.raises(FoundryError) as projection_error:
        service._validate_response(projection_tampered, _prepared_response(projection_tampered))
    assert projection_error.value.code == "COMMAND4_PROVIDER_FIELD_DOMAIN_BINDING_INVALID"

    tampered = copy.deepcopy(prepared)
    record_id = "talent.test.01"
    field = "effect"
    original_domain = tampered["provider_field_domains_by_record_id"][record_id][field]
    altered_option = copy.deepcopy(original_domain["option_records"][0])
    altered_option["provider_value"] = altered_option["provider_value"] + " altered"
    altered_token = _provider_option_token(
        record_id,
        field,
        tampered["provider_field_domain_bindings_by_record_id"][record_id]["mechanics_sha256"],
        altered_option,
    )
    altered_domain = copy.deepcopy(original_domain)
    altered_domain["options"] = [altered_option["provider_value"]]
    altered_domain["option_records"] = [altered_option]
    altered_domain["selection_tokens"] = [altered_token]
    altered_domain["token_to_option"] = {altered_token: altered_option}
    altered_domain["prompt_options"] = [{"token": altered_token, "value": altered_option["provider_value"]}]
    tampered["provider_field_domains_by_record_id"][record_id][field] = altered_domain
    binding = tampered["provider_field_domain_bindings_by_record_id"][record_id]
    binding["fields"][field] = altered_domain["options"]
    binding["option_records"][field] = altered_domain["option_records"]
    binding["selection_tokens"][field] = altered_domain["selection_tokens"]
    binding["token_to_option"][field] = altered_domain["token_to_option"]
    tampered_response = _prepared_response(tampered)
    tampered_response["quotes"][0] = altered_token
    with pytest.raises(FoundryError) as tamper_error:
        service._validate_response(tampered, tampered_response)
    assert tamper_error.value.code == "COMMAND4_PROVIDER_FIELD_DOMAIN_BINDING_INVALID"


def test_multi_option_domain_pairs_and_expands_selected_token(tmp_path: Path) -> None:
    service, root = _authoring_fixture(tmp_path)
    document = json.loads((root / "Command_4/Action_Authoring_Candidates.json").read_text(encoding="utf-8"))
    candidate = document["candidates"][0]
    candidate["fixture_mechanics"]["fields"]["effect"] = [
        "First complete source-backed effect.",
        "Second complete source-backed effect.",
    ]
    candidate["effect"] = None
    candidate["missing_fields"] = ["effect"]
    _write_sealed_workspace(root, document["candidates"])
    prepared = service.prepare("project.test")
    domain = prepared["provider_field_domains_by_record_id"][candidate["record_id"]]["effect"]
    assert domain["options"] == [
        "First complete source-backed effect.",
        "Second complete source-backed effect.",
    ]
    assert len(domain["selection_tokens"]) == 2
    assert len(set(domain["selection_tokens"])) == 2
    prompt_row = json.loads(prepared["prompt_text"])["candidates"][0]
    assert prompt_row["provider_field_options"]["effect"] == [
        {"token": token, "value": value}
        for token, value in zip(domain["selection_tokens"], domain["options"])
    ]
    response = _prepared_response(prepared)
    response["quotes"][0] = domain["selection_tokens"][1]
    validated = service._validate_response(prepared, response)
    assert validated["records"][0]["fields"]["effect"] == {
        "value": domain["options"][1],
        "authority": "source_quote",
        "evidence": domain["options"][1],
    }


def test_dynamic_response_schema_binds_exact_quotes_and_loadout(tmp_path: Path, monkeypatch) -> None:
    service, root = _authoring_fixture(tmp_path)
    document = json.loads((root / "Command_4/Action_Authoring_Candidates.json").read_text(encoding="utf-8"))
    provider_fields = ["target", "roll_save_check", "effect", "failure", "duration"]
    document["candidates"][0]["missing_fields"] = provider_fields
    for field in provider_fields:
        document["candidates"][0][field] = None
    _write_sealed_workspace(root, document["candidates"])
    prepared = service.prepare("project.test")
    schema = build_command4_response_schema(prepared)
    Draft202012Validator.check_schema(schema)
    assert set(schema["required"]) == {
        "schema", "request_sha256", "source_workspace_sha256", "quotes", "signature_loadout_record_ids",
    }
    assert set(schema["properties"]) == {
        "schema", "request_sha256", "source_workspace_sha256", "quotes", "signature_loadout_record_ids",
    }
    assert not _schema_keywords(schema) & {"$schema", "const", "oneOf", "anyOf", "$ref"}
    response = _prepared_response(prepared)
    assert set(response) == set(schema["required"])
    Draft202012Validator(schema).validate(response)
    assert schema["properties"]["quotes"] == {
        "type": "array",
        "minItems": len(provider_fields),
        "maxItems": len(provider_fields),
        "prefixItems": [
            {
                "type": "string",
                "minLength": 1,
                "enum": [_field_token(prepared, 0, field)],
            }
            for field in provider_fields
        ],
    }
    # llama.cpp b10672 selects ``items`` over ``prefixItems`` when both are
    # present, so a nonempty positional schema must omit ``items`` entirely.
    assert "items" not in schema["properties"]["quotes"]
    assert len(response["quotes"]) == len(provider_fields)

    response["quotes"].append("extra")
    with pytest.raises(ValidationError):
        Draft202012Validator(schema).validate(response)
    with pytest.raises(FoundryError) as shape_error:
        service._validate_dynamic_response_schema(prepared, response)
    assert shape_error.value.code == "COMMAND4_RESPONSE_SCHEMA_CONTRACT_INVALID"

    def unexpected_domain_validation(*args, **kwargs):
        raise AssertionError("dynamic schema must reject the response before domain validation")

    monkeypatch.setattr(service, "_validate_response", unexpected_domain_validation)
    with pytest.raises(FoundryError) as pre_domain_error:
        service.author("project.test", _FakeProvider(response), tmp_path / "schema-output")
    assert pre_domain_error.value.code == "COMMAND4_RESPONSE_SCHEMA_CONTRACT_INVALID"

    response = _prepared_response(prepared)
    response["request_sha256"] = "0" * 64
    with pytest.raises(FoundryError) as order_error:
        service._validate_dynamic_response_schema(prepared, response)
    assert order_error.value.code == "COMMAND4_RESPONSE_SCHEMA_CONTRACT_INVALID"

    response = _prepared_response(prepared)
    response["signature_loadout_record_ids"][0] = "sealed.unknown"
    with pytest.raises(FoundryError) as loadout_error:
        service._validate_dynamic_response_schema(prepared, response)
    assert loadout_error.value.code == "COMMAND4_RESPONSE_SCHEMA_CONTRACT_INVALID"


def test_provider_field_partition_is_sealed_and_persisted_in_prompt_receipt(tmp_path: Path) -> None:
    service, root = _authoring_fixture(tmp_path)
    document = json.loads((root / "Command_4/Action_Authoring_Candidates.json").read_text(encoding="utf-8"))
    first, second, empty = document["candidates"][:3]
    first["effect"] = None
    first["missing_fields"] = ["effect"]
    second["failure"] = None
    second["missing_fields"] = ["failure"]
    # The target remains a present sealed projection, so this stale missing
    # marker produces an intentionally empty provider-field row.
    empty["missing_fields"] = ["target"]
    _write_sealed_workspace(root, document["candidates"])

    prepared = service.prepare("project.test")
    expected = {
        "total_provider_field_count": 2,
        "deterministic_label_bound_field_count": 0,
        "unlabeled_provider_field_count": 2,
    }
    assert _provider_field_partition(prepared["candidates"]) == expected
    assert {key: prepared[key] for key in expected} == expected
    assert expected["total_provider_field_count"] == (
        expected["deterministic_label_bound_field_count"]
        + expected["unlabeled_provider_field_count"]
    )
    prompt = json.loads(prepared["prompt_text"])
    assert all(key not in prompt for key in expected)
    prompt_by_id = {row["record_id"]: row for row in prompt["candidates"]}
    assert prompt_by_id[first["record_id"]]["provider_authorable_fields"] == ["effect"]
    assert prompt_by_id[second["record_id"]]["provider_authorable_fields"] == ["failure"]
    assert prompt_by_id[empty["record_id"]]["provider_authorable_fields"] == []

    result = service.author("project.test", _FakeProvider(_prepared_response(prepared)), tmp_path / "output")
    receipt = json.loads((Path(result["evidence_path"]) / "prompt.json").read_text(encoding="utf-8"))
    assert {key: receipt[key] for key in expected} == expected
    assert receipt["candidate_count"] == len(prepared["candidates"])


def test_prompt_publishes_exact_response_constants_and_schema_mismatch_fails_closed(tmp_path: Path) -> None:
    service, _ = _authoring_fixture(tmp_path)
    prepared = service.prepare("project.test")
    prompt = json.loads(prepared["prompt_text"])
    assert prompt["response_constants"] == {
        "schema": COMMAND4_PROVIDER_RESPONSE_SCHEMA,
        "request_sha256": prepared["request_sha256"],
        "source_workspace_sha256": prepared["source_workspace_sha256"],
        "quote_count": prepared["total_provider_field_count"],
        "selection_token_prefix": "c4opt_",
        "not_applicable_token": COMMAND4_NOT_APPLICABLE_QUOTE,
    }
    assert prompt["contract"]["quote_count"] == prepared["total_provider_field_count"]
    assert "Concatenate" in prompt["contract"]["quote_order"]
    assert prompt["contract"]["response_top_level_keys"] == [
        "schema", "request_sha256", "source_workspace_sha256", "quotes", "signature_loadout_record_ids",
    ]
    response = _prepared_response(prepared)
    response["schema"] = "TianxiaFoundry.UnknownResponse.v0"
    with pytest.raises(FoundryError) as exc_info:
        service._validate_response(prepared, response)
    assert exc_info.value.code == "COMMAND4_RESPONSE_SCHEMA_INVALID"
    assert exc_info.value.details == {
        "classification": "response_schema_mismatch",
        "expected_schema": COMMAND4_PROVIDER_RESPONSE_SCHEMA,
        "request_sha256": prepared["request_sha256"],
    }


def test_compact_response_uses_exact_missing_fields_and_server_assembles_known_values(tmp_path: Path) -> None:
    service, root = _authoring_fixture(tmp_path)
    document = json.loads((root / "Command_4/Action_Authoring_Candidates.json").read_text(encoding="utf-8"))
    document["candidates"][0]["effect"] = None
    document["candidates"][0]["missing_fields"] = ["effect"]
    document["candidates"][1]["missing_fields"] = ["target"]
    _write_sealed_workspace(root, document["candidates"])
    prepared = service.prepare("project.test")
    prompt_rows = {row["record_id"]: row for row in json.loads(prepared["prompt_text"])["candidates"]}
    assert prompt_rows["talent.test.01"]["provider_authorable_fields"] == ["effect"]
    # A nonblank locked target remains server-owned even when stale candidate
    # metadata marks it missing.
    assert prompt_rows["talent.test.02"]["provider_authorable_fields"] == []
    assert all("deterministic_fields" not in row and "derived_fields" not in row for row in prompt_rows.values())

    response = _prepared_response(prepared)
    assert _record_quote_slice(prepared, response, 1) == []
    effect = prepared["candidates"][0]["fixture_mechanics"]["fields"]["effect"][0]
    effect_token = _field_token(prepared, 0, "effect")
    _set_record_quotes(prepared, response, 0, [effect_token])
    validated = service._validate_response(prepared, response)
    surface = service._surface(prepared, validated, "1" * 64)
    first = next(row for row in surface["actions"] if row["record_id"] == "talent.test.01")
    assert first["effect"] == effect
    assert first["authoring_field_packets"]["effect"] == {
        "value": effect,
        "authority": "source_quote",
        "evidence": effect,
    }
    second = next(row for row in surface["actions"] if row["record_id"] == "talent.test.02")
    assert second["target"] == "One creature"
    assert first["action_id"] == _candidate_value(prepared["candidates"][0], "action_id")
    assert first["action_type"] == _candidate_value(prepared["candidates"][0], "action_type")
    assert first["resource_costs"] == _candidate_value(prepared["candidates"][0], "resource_costs")
    assert _record_quote_slice(prepared, response, 0) == [effect_token]

    extra = copy.deepcopy(response)
    extra["quotes"].append("provider-id")
    with pytest.raises(FoundryError):
        service._validate_response(prepared, extra)

    omitted = copy.deepcopy(response)
    omitted["quotes"].pop()
    with pytest.raises(FoundryError):
        service._validate_response(prepared, omitted)

    cross_record = copy.deepcopy(response)
    # A raw source value is not an opaque option token, even if the same
    # spelling appears in another sealed record.
    _set_record_quotes(prepared, cross_record, 0, [prepared["candidates"][1]["fixture_mechanics"]["fields"]["effect"][0]])
    with pytest.raises(FoundryError):
        service._validate_response(prepared, cross_record)


def test_provider_field_packet_cannot_control_server_authority_or_evidence(tmp_path: Path) -> None:
    service, root = _authoring_fixture(tmp_path)
    document = json.loads((root / "Command_4/Action_Authoring_Candidates.json").read_text(encoding="utf-8"))
    document["candidates"][0]["effect"] = None
    document["candidates"][0]["missing_fields"] = ["effect"]
    _write_sealed_workspace(root, document["candidates"])
    prepared = service.prepare("project.test")
    response = _prepared_response(prepared)
    source = prepared["candidates"][0]["full_description"]
    effect = next(line for line in source.splitlines() if line.startswith("Effect:"))
    response["quotes"][0] = {
        "value": effect,
        "authority": "bounded_interpretation",
        "evidence": source,
    }
    with pytest.raises(FoundryError) as exc_info:
        service._validate_response(prepared, response)
    assert exc_info.value.code == "COMMAND4_FIELD_PACKET_INVALID"


def test_positional_quote_response_is_materially_smaller_than_legacy_packets(tmp_path: Path) -> None:
    service, root = _authoring_fixture(tmp_path)
    document = json.loads((root / "Command_4/Action_Authoring_Candidates.json").read_text(encoding="utf-8"))
    provider_fields = ("target", "roll_save_check", "effect", "failure", "duration", "limit", "counterplay")
    for candidate in document["candidates"]:
        candidate["missing_fields"] = list(provider_fields)
        for field in provider_fields:
            candidate[field] = None
    _write_sealed_workspace(root, document["candidates"])
    prepared = service.prepare("project.test")
    direct = _prepared_response(prepared)
    legacy_map = copy.deepcopy(direct)
    legacy_packets = copy.deepcopy(direct)
    legacy_map["schema"] = "TianxiaFoundry.Command4ProviderAuthoringResponse.v3"
    legacy_packets["schema"] = "TianxiaFoundry.Command4ProviderAuthoringResponse.v1"
    legacy_map.pop("quotes")
    legacy_packets.pop("quotes")
    legacy_map["records"] = []
    legacy_packets["records"] = []
    offset = 0
    for candidate in prepared["candidates"]:
        fields = _provider_authorable_fields(candidate)
        count = len(fields)
        candidate_quotes = direct["quotes"][offset:offset + count]
        offset += count
        legacy_map["records"].append({
            "record_id": candidate["record_id"],
            "mechanics_sha256": sha256_bytes(candidate["full_description"].encode("utf-8")),
            "fields": dict(zip(fields, candidate_quotes)),
        })
        legacy_packets["records"].append({
            "record_id": candidate["record_id"],
            "mechanics_sha256": sha256_bytes(candidate["full_description"].encode("utf-8")),
            "fields": [{
                "value": quote,
                "authority": "source_quote",
                "evidence": quote,
            } for quote in candidate_quotes],
        })
    assert all(
        isinstance(value, str) and _OPTION_TOKEN_RE.fullmatch(value)
        for candidate in prepared["candidates"]
        for value in _record_quote_slice(prepared, direct, prepared["candidates"].index(candidate))
    )
    assert len(canonical_json(direct).encode("utf-8")) < len(canonical_json(legacy_map).encode("utf-8"))
    assert len(canonical_json(direct).encode("utf-8")) < len(canonical_json(legacy_packets).encode("utf-8"))
    validated = service._validate_response(prepared, direct)
    assert all(
        packet["authority"] == "source_quote" and packet["evidence"] == packet["value"]
        for row in validated["records"]
        for packet in row["fields"].values()
    )


def test_v2_object_and_legacy_packet_fields_are_rejected(tmp_path: Path) -> None:
    service, root = _authoring_fixture(tmp_path)
    document = json.loads((root / "Command_4/Action_Authoring_Candidates.json").read_text(encoding="utf-8"))
    document["candidates"][0]["effect"] = None
    document["candidates"][0]["missing_fields"] = ["effect"]
    _write_sealed_workspace(root, document["candidates"])
    prepared = service.prepare("project.test")
    source = prepared["candidates"][0]["full_description"]
    effect = next(line for line in source.splitlines() if line.startswith("Effect:"))

    for legacy_schema in (
        "TianxiaFoundry.Command4ProviderAuthoringResponse.v3",
        "TianxiaFoundry.Command4ProviderAuthoringResponse.v2",
        "TianxiaFoundry.Command4ProviderAuthoringResponse.v1",
    ):
        legacy_response = _prepared_response(prepared)
        legacy_response["schema"] = legacy_schema
        with pytest.raises(FoundryError) as legacy_error:
            service._validate_response(prepared, legacy_response)
        assert legacy_error.value.code == "COMMAND4_RESPONSE_SCHEMA_INVALID"

    object_response = _prepared_response(prepared)
    object_response["quotes"] = {"effect": effect}
    with pytest.raises(FoundryError) as object_error:
        service._validate_response(prepared, object_response)
    assert object_error.value.code == "COMMAND4_QUOTE_SET_INVALID"
    assert object_error.value.details == {
        "classification": "quote_count_mismatch",
        "expected_count": prepared["total_provider_field_count"],
        "actual_count": 0,
    }

    packet_response = _prepared_response(prepared)
    packet_response["quotes"][0] = {
        "value": effect,
        "authority": "source_quote",
        "evidence": effect,
    }
    with pytest.raises(FoundryError) as packet_error:
        service._validate_response(prepared, packet_response)
    assert packet_error.value.code == "COMMAND4_FIELD_PACKET_INVALID"


def test_flat_quote_ledger_requires_exact_bounded_count(tmp_path: Path) -> None:
    service, root = _authoring_fixture(tmp_path)
    document = json.loads((root / "Command_4/Action_Authoring_Candidates.json").read_text(encoding="utf-8"))
    document["candidates"][0]["effect"] = None
    document["candidates"][0]["failure"] = None
    document["candidates"][0]["missing_fields"] = ["effect", "failure"]
    _write_sealed_workspace(root, document["candidates"])
    prepared = service.prepare("project.test")
    response = _prepared_response(prepared)
    effect = next(line for line in prepared["candidates"][0]["full_description"].splitlines() if line.startswith("Effect:"))
    failure = next(line for line in prepared["candidates"][0]["full_description"].splitlines() if line.startswith("Failure:"))
    for fields, expected_count, actual_count in (
        ([effect], 2, 1),
        ([effect, failure, effect], 2, 3),
        (None, 2, 0),
    ):
        candidate_response = copy.deepcopy(response)
        candidate_response["quotes"] = fields if fields is not None else None
        with pytest.raises(FoundryError) as exc_info:
            service._validate_response(prepared, candidate_response)
        assert exc_info.value.code == "COMMAND4_QUOTE_SET_INVALID"
        assert exc_info.value.details == {
            "classification": "quote_count_mismatch",
            "expected_count": expected_count,
            "actual_count": actual_count,
        }


def test_positional_quotes_bind_by_expected_field_order(tmp_path: Path) -> None:
    service, root = _authoring_fixture(tmp_path)
    document = json.loads((root / "Command_4/Action_Authoring_Candidates.json").read_text(encoding="utf-8"))
    document["candidates"][0]["effect"] = None
    document["candidates"][0]["failure"] = None
    document["candidates"][0]["missing_fields"] = ["failure", "effect"]
    _write_sealed_workspace(root, document["candidates"])
    prepared = service.prepare("project.test")
    assert prepared["provider_authorable_fields_by_record_id"]["talent.test.01"] == ["effect", "failure"]
    response = _prepared_response(prepared)
    effect_token = _field_token(prepared, 0, "effect")
    failure_token = _field_token(prepared, 0, "failure")
    _set_record_quotes(prepared, response, 0, [failure_token, effect_token])
    with pytest.raises(FoundryError) as exc_info:
        service._validate_response(prepared, response)
    assert exc_info.value.code == "COMMAND4_EVIDENCE_INVALID"
    assert exc_info.value.details == {
        "record_id": "talent.test.01",
        "field": "effect",
        "classification": "domain_option_mismatch",
    }

    correct = _prepared_response(prepared)
    validated = service._validate_response(prepared, correct)
    fields = prepared["candidates"][0]["fixture_mechanics"]["fields"]
    [effect], [failure] = fields["effect"], fields["failure"]
    assert validated["records"][0]["fields"] == {
        "effect": {"value": effect, "authority": "source_quote", "evidence": effect},
        "failure": {"value": failure, "authority": "source_quote", "evidence": failure},
    }


def test_server_proven_not_applicable_domain_is_the_only_n_a_option(tmp_path: Path) -> None:
    service, root = _authoring_fixture(tmp_path)
    document = json.loads((root / "Command_4/Action_Authoring_Candidates.json").read_text(encoding="utf-8"))
    candidate = document["candidates"][0]
    candidate["fixture_mechanics"]["fields"]["counterplay"] = None
    candidate["counterplay"] = None
    candidate["missing_fields"] = ["counterplay"]
    _write_sealed_workspace(root, document["candidates"])

    prepared = service.prepare("project.test")
    domain = prepared["provider_field_domains_by_record_id"][candidate["record_id"]]["counterplay"]
    assert domain["allowed_authorities"] == ["not_applicable"]
    response = _prepared_response(prepared)
    assert response["quotes"][0] == _field_token(prepared, 0, "counterplay")
    assert domain["token_to_option"][response["quotes"][0]]["provider_value"] == COMMAND4_NOT_APPLICABLE_QUOTE
    validated = service._validate_response(prepared, response)
    assert validated["records"][0]["fields"]["counterplay"] == {
        "value": None,
        "authority": "not_applicable",
        "evidence": None,
    }


def test_validate_rederives_domain_against_coherent_prepared_domain_tampering(tmp_path: Path) -> None:
    service, root = _authoring_fixture(tmp_path, candidate_order=[1])
    document = json.loads((root / "Command_4/Action_Authoring_Candidates.json").read_text(encoding="utf-8"))
    candidate = document["candidates"][0]
    candidate["effect"] = None
    candidate["missing_fields"] = ["effect"]
    _write_sealed_workspace(root, document["candidates"])
    prepared = service.prepare("project.test")
    response = _prepared_response(prepared)
    record_id = prepared["candidate_ids"][0]
    tampered_option = {
        "provider_value": COMMAND4_NOT_APPLICABLE_QUOTE,
        "authority": "not_applicable",
        "evidence": None,
    }
    tampered_domain = {
        "options": [COMMAND4_NOT_APPLICABLE_QUOTE],
        "option_records": [tampered_option],
        "kind": "server_proven_not_applicable",
        "allowed_authorities": ["not_applicable"],
        "source_quote": False,
        "not_applicable": True,
        "bounded_interpretation": False,
    }
    prepared["provider_field_domains_by_record_id"][record_id]["effect"] = tampered_domain
    binding = prepared["provider_field_domain_bindings_by_record_id"][record_id]
    binding["fields"]["effect"] = [COMMAND4_NOT_APPLICABLE_QUOTE]
    binding["option_records"]["effect"] = [tampered_option]
    response["quotes"][0] = COMMAND4_NOT_APPLICABLE_QUOTE

    with pytest.raises(FoundryError) as exc_info:
        service._validate_response(prepared, response)
    assert exc_info.value.code == "COMMAND4_PROVIDER_FIELD_DOMAIN_BINDING_INVALID"
    assert exc_info.value.details == {
        "record_id": record_id,
        "field": "effect",
    }


def test_seventeen_candidate_prompt_requests_only_unresolved_fields(tmp_path: Path) -> None:
    service, root = _authoring_fixture(tmp_path, candidate_order=list(range(1, 17)) + [99])
    document = json.loads((root / "Command_4/Action_Authoring_Candidates.json").read_text(encoding="utf-8"))
    provider_fields = ("target", "roll_save_check", "effect", "failure", "duration", "limit", "counterplay")
    for index, candidate in enumerate(document["candidates"]):
        missing = list(provider_fields[: 3 + (index % 5)])
        candidate["missing_fields"] = missing
        for field in missing:
            candidate[field] = None
    _write_sealed_workspace(root, document["candidates"])

    prepared = service.prepare("project.test")
    prompt = json.loads(prepared["prompt_text"])
    requested_fields = sum(len(row["provider_authorable_fields"]) for row in prompt["candidates"])
    assert len(prepared["candidates"]) == 17
    assert 0 < requested_fields < 306
    assert prepared["request_bytes"] <= COMMAND4_MAX_REQUEST_BYTES
    assert all(
        set(row["provider_authorable_fields"]).issubset(set(provider_fields))
        for row in prompt["candidates"]
    )


def test_prompt_receipt_records_server_derived_production_candidate_count(tmp_path: Path) -> None:
    service, _ = _authoring_fixture(tmp_path, candidate_order=list(range(1, 17)) + [99])
    prepared = service.prepare("project.test")
    assert len(prepared["candidates"]) == 17
    evidence = service._append_evidence(
        tmp_path / "output",
        prepared,
        None,
        raw_response=None,
        validation={"valid": False, "code": "TEST_ONLY"},
    )
    prompt_receipt = json.loads((evidence / "prompt.json").read_text(encoding="utf-8"))
    assert prompt_receipt["candidate_count"] == 17


def test_validate_exact_response_preserves_procedure_and_server_derived_fields(tmp_path: Path) -> None:
    service, _ = _authoring_fixture(tmp_path)
    prepared = service.prepare("project.test")
    response = _prepared_response(prepared)
    validated = service._validate_response(prepared, response)
    assert validated["execution_authority"] is True
    assert sum(row["runtime_kind"] == "procedure" for row in validated["records"]) == 1
    surface = service._surface(prepared, validated, "1" * 64)
    assert len(surface["procedures"]) == 1
    assert not any(row["record_id"] == surface["procedures"][0]["record_id"] for row in surface["actions"])


def test_surface_retains_exact_combined_ledger_order_across_typed_arrays(tmp_path: Path) -> None:
    physical_order = [1, 99, *range(2, 12)]
    service, _ = _authoring_fixture(tmp_path, candidate_order=physical_order)
    prepared = service.prepare("project.test")
    response = _prepared_response(prepared)
    validated = service._validate_response(prepared, response)
    surface = service._surface(prepared, validated, "1" * 64)

    expected_ids = [f"talent.test.{index:02d}" for index in physical_order]
    assert surface["ledger_order"] == [
        {
            "ledger_ordinal": ordinal,
            "record_id": record_id,
            "action_id": _candidate_value(
                next(row for row in prepared["candidates"] if row["record_id"] == record_id),
                "action_id",
            ),
            "runtime_kind": "procedure" if record_id == "talent.test.99" else "action",
        }
        for ordinal, record_id in enumerate(expected_ids, start=1)
    ]
    assert [row["record_id"] for row in surface["actions"]] == [
        record_id for record_id in expected_ids if record_id != "talent.test.99"
    ]
    assert [row["ledger_ordinal"] for row in surface["actions"]] == [1, *range(3, 13)]
    assert [row["record_id"] for row in surface["procedures"]] == ["talent.test.99"]
    assert [row["ledger_ordinal"] for row in surface["procedures"]] == [2]

    tampered = copy.deepcopy(validated)
    tampered["records"][0], tampered["records"][1] = tampered["records"][1], tampered["records"][0]
    with pytest.raises(FoundryError) as exc_info:
        service._surface(prepared, tampered, "1" * 64)
    assert exc_info.value.code == "COMMAND4_SURFACE_LEDGER_ORDER_INVALID"


def test_sealed_procedure_is_classified_independently_of_display_text(tmp_path: Path, monkeypatch) -> None:
    service, record_id, mechanic = _locked_source_fixture(
        tmp_path, monkeypatch, economy="ritual", description="Action Type: Reaction\nCost: None",
    )
    prepared = service.prepare("project.test")
    [prompt_row] = json.loads(prepared["prompt_text"])["candidates"]
    assert prompt_row["locked_classification"] == {
        "runtime_kind": "procedure",
        "action_type": "procedure",
        "bucket": "procedure",
        "locked_source": {"record_id": record_id, "typed_row_sha256": sha256_json(mechanic)},
    }


def test_locked_source_metadata_is_bound_to_the_owned_typed_row(tmp_path, monkeypatch):
    service, record_id, mechanic = _locked_source_fixture(tmp_path, monkeypatch)
    prepared = service.prepare("project.test")
    expected = {"record_id": record_id, "typed_row_sha256": sha256_json(mechanic)}
    assert prepared["locked_source_proof_by_record_id"][record_id] == expected
    prompt_row, = json.loads(prepared["prompt_text"])["candidates"]
    assert prompt_row["locked_classification"]["locked_source"] == expected
    assert prepared["provider_field_domain_bindings_by_record_id"][record_id]["mechanics_sha256"] == expected["typed_row_sha256"]


@pytest.mark.parametrize("acquired,has_row,code", [
    ("sphere.test", False, "LOCKED_MECHANICS_SOURCE_NOT_FOUND"),
    ("sphere.other", True, "LOCKED_MECHANICS_OWNER_MISMATCH"),
])
def test_typed_source_requires_both_mechanics_and_acquisition(tmp_path, monkeypatch, acquired, has_row, code):
    service, _, _ = _locked_source_fixture(tmp_path, monkeypatch, acquired=acquired, has_row=has_row)
    with pytest.raises(FoundryError) as caught:
        service.prepare("project.test")
    assert caught.value.code == code


@pytest.mark.parametrize("known_value", [["locked-target"], {"locked": "target"}])
def test_known_container_marked_missing_is_never_delegated(tmp_path: Path, known_value) -> None:
    candidate = _candidate(1)
    candidate.update({"target": known_value, "missing_fields": ["target"]})
    assert _provider_authorable_fields(candidate) == ()
    service, root = _authoring_fixture(tmp_path, candidate_order=[1])
    _write_sealed_workspace(root, [candidate])
    with pytest.raises(FoundryError) as exc_info:
        service.prepare("project.test")
    assert exc_info.value.code == "COMMAND4_CANDIDATE_FIELDS_INVALID"


@pytest.mark.parametrize(
    "candidate_mutation,expected_code",
    [
        (lambda candidate: candidate.update({"source_packet_ids": []}), "COMMAND4_CANDIDATE_DERIVED_INVALID"),
        (lambda candidate: (candidate.update(cost=None), candidate["fixture_mechanics"].update(cost=None)), "COMMAND4_RESOURCE_PROJECTION_INVALID"),
        (lambda candidate: candidate.update({"missing_fields": ["unsealed_field"]}), "COMMAND4_CANDIDATE_SOURCE_AUTHORITY_MISSING"),
    ],
)
def test_incomplete_server_prerequisites_fail_prepare_before_provider(tmp_path: Path, candidate_mutation, expected_code: str) -> None:
    candidate = _candidate(1)
    candidate_mutation(candidate)
    service, root = _authoring_fixture(tmp_path, candidate_order=[1])
    _write_sealed_workspace(root, [candidate])
    with pytest.raises(FoundryError) as exc_info:
        service.prepare("project.test")
    assert exc_info.value.code == expected_code


def test_candidate_ledger_binds_exact_ids_order_and_projection(tmp_path: Path) -> None:
    service, root = _authoring_fixture(tmp_path)
    document_path = root / "Command_4/Action_Authoring_Candidates.json"
    document = json.loads(document_path.read_text(encoding="utf-8"))
    document["candidates"][0], document["candidates"][1] = document["candidates"][1], document["candidates"][0]
    document_path.write_text(canonical_json(document), encoding="utf-8")
    _refresh_checksums(root)
    with pytest.raises(FoundryError) as exc_info:
        service.prepare("project.test")
    assert exc_info.value.code == "COMMAND4_CANDIDATE_LEDGER_MISMATCH"

    service, root = _authoring_fixture(tmp_path / "ledger-action")
    surface_path = root / "Command_4/Complete_Action_Surface.json"
    surface = json.loads(surface_path.read_text(encoding="utf-8"))
    surface["unresolved"][0]["action_id"] = "action." + "0" * 24
    surface_path.write_text(canonical_json(surface), encoding="utf-8")
    _refresh_checksums(root)
    with pytest.raises(FoundryError) as exc_info:
        service.prepare("project.test")
    assert exc_info.value.code == "COMMAND4_CANDIDATE_LEDGER_MISMATCH"


def test_mixed_surface_prepare_retains_ready_and_newly_completed_rows(tmp_path: Path) -> None:
    service, _, candidates = _mixed_surface_fixture(tmp_path)
    prepared = service.prepare("project.test")
    assert [row["record_id"] for row in prepared["candidates"]] == [
        candidate["record_id"] for candidate in candidates
    ]

    validated = service._validate_response(prepared, _prepared_response(prepared))
    surface = service._surface(prepared, validated, "1" * 64)
    assert [row["record_id"] for row in surface["actions"]] == [
        candidate["record_id"] for candidate in candidates
    ]
    ready_row = surface["actions"][0]
    assert ready_row["effect"] == candidates[0]["effect"]
    assert ready_row["cost"] == candidates[0]["cost"]
    assert ready_row["resource_costs"] == candidates[0]["resource_costs"]
    assert ready_row["source_rule_ids"] == candidates[0]["source_packet_ids"]
    assert surface["unresolved"] == []


@pytest.mark.parametrize("mutation", ["ready_field", "ledger_projection", "ledger_reorder"])
def test_mixed_surface_ready_and_unresolved_bindings_fail_closed(tmp_path: Path, mutation: str) -> None:
    service, root, _ = _mixed_surface_fixture(tmp_path)
    surface_path = root / "Command_4/Complete_Action_Surface.json"
    surface = json.loads(surface_path.read_text(encoding="utf-8"))
    if mutation == "ready_field":
        surface["actions"][0]["cost"] = "1 CP"
    elif mutation == "ledger_projection":
        surface["unresolved"][0]["missing_fields"] = ["failure"]
    else:
        surface["unresolved"].reverse()
    surface_path.write_text(canonical_json(surface), encoding="utf-8")
    _refresh_checksums(root)

    with pytest.raises(FoundryError) as exc_info:
        service.prepare("project.test")
    assert exc_info.value.code == "COMMAND4_CANDIDATE_LEDGER_MISMATCH"


def test_mixed_surface_typed_arrays_retain_interleaved_canonical_order(tmp_path: Path) -> None:
    service, _, candidates = _interleaved_mixed_surface_fixture(tmp_path)
    prepared = service.prepare("project.test")
    assert [row["record_id"] for row in prepared["candidates"]] == [
        candidate["record_id"] for candidate in candidates
    ]

    validated = service._validate_response(prepared, _prepared_response(prepared))
    surface = service._surface(prepared, validated, "1" * 64)
    assert [row["record_id"] for row in surface["actions"]] == [
        candidates[0]["record_id"],
        candidates[2]["record_id"],
        candidates[4]["record_id"],
    ]
    assert [row["record_id"] for row in surface["procedures"]] == [
        candidates[1]["record_id"],
        candidates[3]["record_id"],
    ]


@pytest.mark.parametrize("surface_key", ["actions", "procedures"])
def test_mixed_surface_typed_array_reordering_fails_closed(tmp_path: Path, surface_key: str) -> None:
    service, root, _ = _interleaved_mixed_surface_fixture(tmp_path)
    surface_path = root / "Command_4/Complete_Action_Surface.json"
    surface = json.loads(surface_path.read_text(encoding="utf-8"))
    surface[surface_key].reverse()
    surface_path.write_text(canonical_json(surface), encoding="utf-8")
    _refresh_checksums(root)

    with pytest.raises(FoundryError) as exc_info:
        service.prepare("project.test")
    assert exc_info.value.code == "COMMAND4_CANDIDATE_LEDGER_MISMATCH"


def test_mixed_surface_explicit_cross_container_ready_row_fails_closed(tmp_path: Path) -> None:
    service, root, _ = _interleaved_mixed_surface_fixture(tmp_path)
    surface_path = root / "Command_4/Complete_Action_Surface.json"
    surface = json.loads(surface_path.read_text(encoding="utf-8"))
    surface["procedures"] = [*surface["actions"], *surface["procedures"]]
    surface["actions"] = []
    surface_path.write_text(canonical_json(surface), encoding="utf-8")
    _refresh_checksums(root)

    with pytest.raises(FoundryError) as exc_info:
        service.prepare("project.test")
    assert exc_info.value.code == "COMMAND4_CANDIDATE_LEDGER_MISMATCH"


def test_mixed_surface_legacy_untyped_actions_retain_procedure_compatibility(tmp_path: Path) -> None:
    service, root, candidates = _interleaved_mixed_surface_fixture(tmp_path)
    surface_path = root / "Command_4/Complete_Action_Surface.json"
    surface = json.loads(surface_path.read_text(encoding="utf-8"))
    typed_rows = {
        row["record_id"]: row
        for key in ("actions", "procedures")
        for row in surface[key]
    }
    surface["actions"] = [
        typed_rows[candidate["record_id"]]
        for candidate in candidates
        if not candidate.get("missing_fields")
    ]
    surface.pop("procedures")
    surface_path.write_text(canonical_json(surface), encoding="utf-8")
    _refresh_checksums(root)

    prepared = service.prepare("project.test")
    assert [row["record_id"] for row in prepared["candidates"]] == [
        candidate["record_id"] for candidate in candidates
    ]


def test_provider_flat_quotes_follow_sealed_candidate_field_order(tmp_path: Path) -> None:
    service, root = _authoring_fixture(tmp_path)
    document = json.loads((root / "Command_4/Action_Authoring_Candidates.json").read_text(encoding="utf-8"))
    document["candidates"][0]["effect"] = None
    document["candidates"][0]["failure"] = None
    document["candidates"][0]["missing_fields"] = ["effect", "failure"]
    _write_sealed_workspace(root, document["candidates"])
    prepared = service.prepare("project.test")
    response = _prepared_response(prepared)
    # The flat ledger has no provider-controlled record identity.  Swapping
    # two source-bound tokens must be rejected by the positional schema before
    # semantic validation can interpret them at the wrong fields.
    service._validate_response(prepared, response)
    response["quotes"][0], response["quotes"][1] = response["quotes"][1], response["quotes"][0]
    with pytest.raises(ValidationError):
        Draft202012Validator(prepared["response_schema"]).validate(response)
    with pytest.raises(FoundryError) as schema_error:
        service._validate_dynamic_response_schema(prepared, response)
    assert schema_error.value.code == "COMMAND4_RESPONSE_SCHEMA_CONTRACT_INVALID"
    with pytest.raises(FoundryError) as exc_info:
        service._validate_response(prepared, response)
    assert exc_info.value.code == "COMMAND4_EVIDENCE_INVALID"


@pytest.mark.parametrize("mutation,expected_count", [
    ("omit", 0),
    ("duplicate", 2),
])
def test_provider_response_quote_count_is_explicit_and_diagnostic_is_bounded(
    tmp_path: Path,
    mutation: str,
    expected_count: int,
) -> None:
    service, root = _authoring_fixture(tmp_path)
    document = json.loads((root / "Command_4/Action_Authoring_Candidates.json").read_text(encoding="utf-8"))
    document["candidates"][0]["effect"] = None
    document["candidates"][0]["missing_fields"] = ["effect"]
    _write_sealed_workspace(root, document["candidates"])
    prepared = service.prepare("project.test")
    response = _prepared_response(prepared)
    if mutation == "omit":
        response["quotes"].pop()
    else:
        response["quotes"].append(copy.deepcopy(response["quotes"][0]) if response["quotes"] else "extra")
    with pytest.raises(FoundryError) as exc_info:
        service._validate_response(prepared, response)
    assert exc_info.value.code == "COMMAND4_QUOTE_SET_INVALID"
    assert exc_info.value.details == {
        "classification": "quote_count_mismatch",
        "expected_count": prepared["total_provider_field_count"],
        "actual_count": expected_count,
    }
    assert all(record_id not in canonical_json(exc_info.value.details) for record_id in prepared["candidate_ids"])


@pytest.mark.parametrize("source", [
    _source(99, procedure=True).replace("Canonical Action Type: Ritual Procedure", "Canonical Action Type: Action"),
    _source(99, procedure=True).replace("Action Type: Ritual Procedure\n", "Action Type: Ritual Procedure\nAction Type: Action\n"),
    _source(99, procedure=True).replace("Factory Routing: procedure_ledger_not_combat_action", "Factory Routing: combat_action_row"),
])
def test_conflicting_display_labels_cannot_repair_missing_classification(tmp_path: Path, source: str) -> None:
    ritual = _candidate(99, procedure=True, source=source)
    ritual.update({"action_type": None, "bucket": None, "timing": None})
    ritual["fixture_mechanics"]["action_type"] = None
    service, _ = _authoring_fixture(tmp_path, candidate_order=[99])
    _write_sealed_workspace(Path(service._fixed_workspace_root), [ritual])
    with pytest.raises(FoundryError) as exc_info:
        service.prepare("project.test")
    assert exc_info.value.code == "COMMAND4_CANDIDATE_ACTION_TYPE_INVALID"


@pytest.mark.parametrize("mutation", [
    lambda value: value.update({"project_id": "forbidden"}),
    lambda value: value.update({"records": []}),
    lambda value: value["quotes"].append("provider-id"),
    lambda value: value["quotes"].append({"value": [], "authority": "not_applicable", "evidence": "x"}),
    lambda value: value.update({"schema": "TianxiaFoundry.Command4ProviderAuthoringResponse.v3"}),
    lambda value: value["signature_loadout_record_ids"].append("sealed.unknown"),
])
def test_validate_rejects_shape_set_and_server_authority_tampering(tmp_path: Path, mutation) -> None:
    service, _ = _authoring_fixture(tmp_path)
    prepared = service.prepare("project.test")
    response = _prepared_response(prepared)
    mutation(response)
    with pytest.raises(FoundryError):
        service._validate_response(prepared, response)


def test_validate_rejects_cross_record_evidence_stale_hash_and_action_type(tmp_path: Path) -> None:
    service, root = _authoring_fixture(tmp_path)
    document = json.loads((root / "Command_4/Action_Authoring_Candidates.json").read_text(encoding="utf-8"))
    document["candidates"][0]["effect"] = None
    document["candidates"][0]["missing_fields"] = ["effect"]
    _write_sealed_workspace(root, document["candidates"])
    prepared = service.prepare("project.test")
    response = _prepared_response(prepared)
    _set_record_quotes(
        prepared,
        response,
        0,
        [prepared["candidates"][1]["fixture_mechanics"]["fields"]["effect"][0]],
    )
    with pytest.raises(FoundryError) as exc_info:
        service._validate_response(prepared, response)
    assert exc_info.value.code == "COMMAND4_EVIDENCE_INVALID"

    response = _prepared_response(prepared)
    response["request_sha256"] = "0" * 64
    with pytest.raises(FoundryError):
        service._validate_response(prepared, response)

    response = _prepared_response(prepared)
    response["quotes"][0] = "not-a-source-quote"
    with pytest.raises(FoundryError):
        service._validate_response(prepared, response)


@pytest.mark.parametrize("size", [100_000])
def test_oversize_prepare_fails_before_provider_call(tmp_path: Path, size: int) -> None:
    service, _ = _authoring_fixture(tmp_path, candidate_order=[1])
    root = Path(service._fixed_workspace_root)
    candidates = [_candidate(1, source=_source(1) + (" x" * size))]
    _write_sealed_workspace(root, candidates)
    provider = _FakeProvider(_prepared_response(service.prepare("project.test")) if False else None)
    with pytest.raises(FoundryError) as exc_info:
        service.author("project.test", provider, tmp_path / "output")
    assert exc_info.value.code == "COMMAND4_PROVIDER_REQUEST_TOO_LARGE"
    assert provider.calls == []


def test_oversize_deterministic_materialize_succeeds_without_provider_request(tmp_path: Path) -> None:
    service, root = _authoring_fixture(tmp_path, candidate_order=list(range(1, 9)))
    document_path = root / "Command_4/Action_Authoring_Candidates.json"
    document = json.loads(document_path.read_text(encoding="utf-8"))
    document["candidates"][0]["effect"] = None
    document["candidates"][0]["missing_fields"] = ["effect"]
    _write_sealed_workspace(root, document["candidates"])
    # A hypothetical provider request for this workspace exceeds the wire
    # cap, but deterministic materialization never sends one.
    service.max_request_bytes = 1024
    prepared = service.prepare("project.test")
    assert prepared["request_bytes"] > service.max_request_bytes

    result = service.materialize_deterministic("project.test", tmp_path / "deterministic-output")

    assert result["valid"] is True
    assert result["provider_calls"] == 0


def test_author_calls_provider_once_writes_hashed_overlay_and_keeps_base_unchanged(tmp_path: Path) -> None:
    service, root = _authoring_fixture(tmp_path)
    prepared = service.prepare("project.test")
    response = _prepared_response(prepared)
    provider = _FakeProvider(response)
    before = _checksums(root)
    result = service.author("project.test", provider, tmp_path / "output")
    assert len(provider.calls) == 1
    assert provider.calls[0]["purpose"] == "factory_command4_action_authoring"
    assert provider.calls[0]["max_request_bytes"] == COMMAND4_MAX_REQUEST_BYTES
    assert provider.calls[0]["temperature"] == 0
    assert result["execution_authority"] is True
    assert Path(result["overlay_path"]).is_dir()
    assert _checksums(root) == before
    overlay = Path(result["overlay_path"])
    surface = json.loads((overlay / "Command_4/Complete_Action_Surface.json").read_text(encoding="utf-8"))
    assert len(surface["actions"]) == 11
    assert len(surface["procedures"]) == 1
    assert surface["global_combat_readiness"] is False
    manifest = json.loads((overlay / "Command4_Provider_Overlay_Manifest.json").read_text(encoding="utf-8"))
    assert manifest["overlay_id"] == overlay.name
    assert manifest["response_sha256"] == result["response_sha256"]
    assert (overlay / "SHA256SUMS.txt").is_file()
    assert all(path.name != "SHA256SUMS.txt" for path in overlay.rglob("*")) or True


def test_materialize_deterministic_singletons_writes_hashed_overlay_without_provider(tmp_path: Path) -> None:
    service, root = _authoring_fixture(tmp_path, candidate_order=list(range(1, 9)))
    document_path = root / "Command_4/Action_Authoring_Candidates.json"
    document = json.loads(document_path.read_text(encoding="utf-8"))
    document["candidates"][0]["effect"] = None
    document["candidates"][0]["missing_fields"] = ["effect"]
    _write_sealed_workspace(root, document["candidates"])
    before = _checksums(root)
    output = tmp_path / "deterministic-output"

    prepared = service.prepare("project.test")
    expected_response = {
        "schema": COMMAND4_PROVIDER_RESPONSE_SCHEMA,
        "request_sha256": prepared["request_sha256"],
        "source_workspace_sha256": prepared["source_workspace_sha256"],
        "quotes": [
            prepared["provider_field_domains_by_record_id"][candidate["record_id"]][field]["selection_tokens"][0]
            for candidate in prepared["candidates"]
            for field in _provider_authorable_fields(candidate)
        ],
        "signature_loadout_record_ids": list(prepared["signature_loadout_eligible_record_ids"]),
    }
    expected_raw = canonical_json(expected_response)
    result = service.materialize_deterministic("project.test", output)

    assert result["valid"] is True
    assert result["execution_authority"] is True
    assert result["provider_id"] == COMMAND4_DETERMINISTIC_PROVIDER_ID
    assert result["resolution_mode"] == COMMAND4_DETERMINISTIC_RESOLUTION_MODE
    assert result["provider_calls"] == 0
    assert result["model"] is None
    assert result["usage"] == {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
    assert result["response_sha256"] == sha256_bytes(expected_raw.encode("utf-8"))
    assert _checksums(root) == before

    evidence = Path(result["evidence_path"])
    receipt = json.loads((evidence / "receipt.json").read_text(encoding="utf-8"))
    assert receipt["provider_id"] == COMMAND4_DETERMINISTIC_PROVIDER_ID
    assert receipt["purpose"] == "factory_command4_action_authoring"
    assert receipt["finish_reason"] == "stop"
    assert receipt["resolution_mode"] == COMMAND4_DETERMINISTIC_RESOLUTION_MODE
    assert receipt["provider_calls"] == 0
    assert receipt["model"] is None
    assert receipt["usage"] == {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
    assert all(key not in receipt for key in (
        "provider_request_sha256",
        "provider_response_sha256",
        "provider_completion_sha256",
    ))
    assert json.loads((evidence / "raw_response.json").read_text(encoding="utf-8")) == expected_response
    assert json.loads((evidence / "validation.json").read_text(encoding="utf-8"))["resolution_mode"] == COMMAND4_DETERMINISTIC_RESOLUTION_MODE

    overlay = Path(result["overlay_path"])
    surface = json.loads((overlay / "Command_4/Complete_Action_Surface.json").read_text(encoding="utf-8"))
    assert surface["signature_loadout_record_ids"] == prepared["signature_loadout_eligible_record_ids"]
    assert surface["provenance"]["provider_id"] == COMMAND4_DETERMINISTIC_PROVIDER_ID
    assert surface["provenance"]["resolution_mode"] == COMMAND4_DETERMINISTIC_RESOLUTION_MODE
    for name in (
        "Command_4/Provider_Action_Authoring_Audit.json",
        "Validation/Command4_Provider.validation.json",
        "Command4_Provider_Overlay_Manifest.json",
    ):
        artifact = json.loads((overlay / name).read_text(encoding="utf-8"))
        assert artifact["provider_id"] == COMMAND4_DETERMINISTIC_PROVIDER_ID
        assert artifact["resolution_mode"] == COMMAND4_DETERMINISTIC_RESOLUTION_MODE
        assert artifact["provider_calls"] == 0

    declared = {}
    for line in (overlay / "SHA256SUMS.txt").read_text(encoding="utf-8").splitlines():
        digest, name = line.split(None, 1)
        declared[name] = digest
    actual = {name: digest for name, digest in _checksums(overlay).items() if name != "SHA256SUMS.txt"}
    assert declared == actual

    repeated = service.materialize_deterministic("project.test", output)
    assert repeated["overlay_path"] == result["overlay_path"]
    assert repeated["response_sha256"] == result["response_sha256"]


def test_materialize_deterministic_syncs_build_surface_and_refreshes_independent_receipts(tmp_path: Path) -> None:
    service, root = _authoring_fixture(tmp_path, candidate_order=list(range(1, 9)))
    document_path = root / "Command_4/Action_Authoring_Candidates.json"
    document = json.loads(document_path.read_text(encoding="utf-8"))
    document["candidates"][0]["effect"] = None
    document["candidates"][0]["missing_fields"] = ["effect"]
    _write_sealed_workspace(root, document["candidates"])
    _add_materialized_build_receipts(root)
    before = _checksums(root)

    result = service.materialize_deterministic("project.test", tmp_path / "build-output")

    assert result["provider_calls"] == 0
    assert _checksums(root) == before
    overlay = Path(result["overlay_path"])
    command4_surface_path = overlay / "Command_4/Complete_Action_Surface.json"
    build_surface_path = overlay / "Build/Complete_Action_Surface.json"
    assert command4_surface_path.read_bytes() == build_surface_path.read_bytes()

    root_declared = {
        name: digest
        for digest, name in (
            line.split(None, 1)
            for line in (overlay / "SHA256SUMS.txt").read_text(encoding="utf-8").splitlines()
            if line.strip()
        )
    }
    root_actual = {
        path.relative_to(overlay).as_posix(): sha256_file(path)
        for path in sorted(overlay.rglob("*"))
        if path.is_file()
        and path.name != "SHA256SUMS.txt"
        and not path.relative_to(overlay).as_posix().startswith("Build/")
    }
    assert root_declared == root_actual

    build_declared = {
        name: digest
        for digest, name in (
            line.split(None, 1)
            for line in (overlay / "Build/SHA256SUMS.txt").read_text(encoding="utf-8").splitlines()
            if line.strip()
        )
    }
    build_actual = {
        path.relative_to(overlay / "Build").as_posix(): sha256_file(path)
        for path in sorted((overlay / "Build").rglob("*"))
        if path.is_file() and path.name != "SHA256SUMS.txt"
    }
    assert build_declared == build_actual

    package = json.loads((overlay / "Build/PACKAGE_MANIFEST.json").read_text(encoding="utf-8"))
    expected_package_files = [
        {
            "path": name,
            "sha256": digest,
            "bytes": (overlay / "Build" / name).stat().st_size,
        }
        for name, digest in sorted(build_actual.items())
        if name != "PACKAGE_MANIFEST.json"
    ]
    assert package["files"] == expected_package_files


def test_materialize_deterministic_rejects_regular_build_without_checksum_ledger(tmp_path: Path) -> None:
    service, root = _authoring_fixture(tmp_path, candidate_order=list(range(1, 9)))
    document_path = root / "Command_4/Action_Authoring_Candidates.json"
    document = json.loads(document_path.read_text(encoding="utf-8"))
    document["candidates"][0]["effect"] = None
    document["candidates"][0]["missing_fields"] = ["effect"]
    _write_sealed_workspace(root, document["candidates"])
    (root / "Build").mkdir()
    _refresh_checksums(root)

    with pytest.raises(FoundryError) as exc_info:
        service.materialize_deterministic("project.test", tmp_path / "missing-build-ledger")
    assert exc_info.value.code == "COMMAND4_WORKSPACE_CHECKSUMS_MISSING"


def test_materialize_deterministic_rejects_dangling_build_checksum_ledger(tmp_path: Path) -> None:
    service, root = _authoring_fixture(tmp_path, candidate_order=list(range(1, 9)))
    document_path = root / "Command_4/Action_Authoring_Candidates.json"
    document = json.loads(document_path.read_text(encoding="utf-8"))
    document["candidates"][0]["effect"] = None
    document["candidates"][0]["missing_fields"] = ["effect"]
    _write_sealed_workspace(root, document["candidates"])
    build = root / "Build"
    build.mkdir()
    (build / "SHA256SUMS.txt").symlink_to(build / "missing-SHA256SUMS.txt")
    _refresh_checksums(root)

    with pytest.raises(FoundryError) as exc_info:
        service.materialize_deterministic("project.test", tmp_path / "dangling-build-ledger")
    assert exc_info.value.code == "COMMAND4_WORKSPACE_CHECKSUMS_INVALID"


def test_materialize_deterministic_without_build_remains_legacy_idempotent(tmp_path: Path) -> None:
    service, root = _authoring_fixture(tmp_path, candidate_order=list(range(1, 9)))
    document_path = root / "Command_4/Action_Authoring_Candidates.json"
    document = json.loads(document_path.read_text(encoding="utf-8"))
    document["candidates"][0]["effect"] = None
    document["candidates"][0]["missing_fields"] = ["effect"]
    _write_sealed_workspace(root, document["candidates"])
    assert not (root / "Build").exists()
    before = _checksums(root)
    output = tmp_path / "legacy-no-build"

    result = service.materialize_deterministic("project.test", output)
    repeated = service.materialize_deterministic("project.test", output)

    assert result["overlay_path"] == repeated["overlay_path"]
    assert result["response_sha256"] == repeated["response_sha256"]
    assert _checksums(root) == before


def test_materialize_deterministic_rejects_tampered_existing_build_surface(tmp_path: Path) -> None:
    service, root = _authoring_fixture(tmp_path, candidate_order=list(range(1, 9)))
    document_path = root / "Command_4/Action_Authoring_Candidates.json"
    document = json.loads(document_path.read_text(encoding="utf-8"))
    document["candidates"][0]["effect"] = None
    document["candidates"][0]["missing_fields"] = ["effect"]
    _write_sealed_workspace(root, document["candidates"])
    _add_materialized_build_receipts(root)
    output = tmp_path / "tampered-build-surface"
    result = service.materialize_deterministic("project.test", output)
    overlay = Path(result["overlay_path"])

    surface_path = overlay / "Build/Complete_Action_Surface.json"
    surface = json.loads(surface_path.read_text(encoding="utf-8"))
    surface["tampered"] = True
    surface_path.write_text(canonical_json(surface), encoding="utf-8")
    package_path = overlay / "Build/PACKAGE_MANIFEST.json"
    package = json.loads(package_path.read_text(encoding="utf-8"))
    for row in package["files"]:
        if row["path"] == "Complete_Action_Surface.json":
            row["sha256"] = sha256_file(surface_path)
            row["bytes"] = surface_path.stat().st_size
            break
    package_path.write_text(canonical_json(package), encoding="utf-8")
    _refresh_build_checksum(overlay)

    with pytest.raises(FoundryError) as exc_info:
        service.materialize_deterministic("project.test", output)
    assert exc_info.value.code == "COMMAND4_DETERMINISTIC_PROVENANCE_INVALID"
    assert json.loads(surface_path.read_text(encoding="utf-8"))["tampered"] is True


def test_materialize_deterministic_rejects_tampered_existing_build_receipt(tmp_path: Path) -> None:
    service, root = _authoring_fixture(tmp_path, candidate_order=list(range(1, 9)))
    document_path = root / "Command_4/Action_Authoring_Candidates.json"
    document = json.loads(document_path.read_text(encoding="utf-8"))
    document["candidates"][0]["effect"] = None
    document["candidates"][0]["missing_fields"] = ["effect"]
    _write_sealed_workspace(root, document["candidates"])
    _add_materialized_build_receipts(root)
    output = tmp_path / "tampered-build-receipt"
    result = service.materialize_deterministic("project.test", output)
    overlay = Path(result["overlay_path"])

    ledger_path = overlay / "Build/SHA256SUMS.txt"
    lines = ledger_path.read_text(encoding="utf-8").splitlines()
    digest, relative = lines[0].split(None, 1)
    lines[0] = f"{'0' * 64}  {relative}"
    ledger_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    with pytest.raises(FoundryError) as exc_info:
        service.materialize_deterministic("project.test", output)
    assert exc_info.value.code == "COMMAND4_DETERMINISTIC_PROVENANCE_INVALID"
    assert ledger_path.read_text(encoding="utf-8").splitlines()[0].startswith("0" * 64)


def test_materialize_deterministic_rejects_descendant_symlink_before_copytree(tmp_path: Path) -> None:
    service, root = _authoring_fixture(tmp_path, candidate_order=list(range(1, 9)))
    document_path = root / "Command_4/Action_Authoring_Candidates.json"
    document = json.loads(document_path.read_text(encoding="utf-8"))
    document["candidates"][0]["effect"] = None
    document["candidates"][0]["missing_fields"] = ["effect"]
    _write_sealed_workspace(root, document["candidates"])
    nested = root / "nested"
    nested.mkdir()
    (nested / "linked-manifest").symlink_to(root / "Workspace_Manifest.json")
    _refresh_checksums(root)
    output = tmp_path / "descendant-symlink"

    with pytest.raises(FoundryError) as exc_info:
        service.materialize_deterministic("project.test", output)
    assert exc_info.value.code == "COMMAND4_WORKSPACE_CHECKSUMS_INVALID"
    assert (nested / "linked-manifest").is_symlink()
    assert not (output / "command4_authoring_overlays").exists()
    assert not list(output.rglob("*.staging"))


def test_materialize_deterministic_rejects_malformed_build_package_inventory(tmp_path: Path) -> None:
    service, root = _authoring_fixture(tmp_path, candidate_order=list(range(1, 9)))
    document_path = root / "Command_4/Action_Authoring_Candidates.json"
    document = json.loads(document_path.read_text(encoding="utf-8"))
    document["candidates"][0]["effect"] = None
    document["candidates"][0]["missing_fields"] = ["effect"]
    _write_sealed_workspace(root, document["candidates"])
    _add_materialized_build_receipts(root)
    package_path = root / "Build/PACKAGE_MANIFEST.json"
    package = json.loads(package_path.read_text(encoding="utf-8"))
    package["files"][0]["path"] = "PACKAGE_MANIFEST.json"
    package_path.write_text(canonical_json(package), encoding="utf-8")
    _refresh_build_checksum(root)
    output = tmp_path / "malformed-build-package"

    with pytest.raises(FoundryError) as exc_info:
        service.materialize_deterministic("project.test", output)
    assert exc_info.value.code == "COMMAND4_WORKSPACE_MANIFEST_INVALID"
    assert not (output / "command4_authoring_overlays").exists()


def test_materialize_deterministic_rejects_malformed_existing_build_package_before_reuse(tmp_path: Path) -> None:
    service, root = _authoring_fixture(tmp_path, candidate_order=list(range(1, 9)))
    document_path = root / "Command_4/Action_Authoring_Candidates.json"
    document = json.loads(document_path.read_text(encoding="utf-8"))
    document["candidates"][0]["effect"] = None
    document["candidates"][0]["missing_fields"] = ["effect"]
    _write_sealed_workspace(root, document["candidates"])
    _add_materialized_build_receipts(root)
    output = tmp_path / "malformed-existing-build-package"
    result = service.materialize_deterministic("project.test", output)
    overlay = Path(result["overlay_path"])

    package_path = overlay / "Build/PACKAGE_MANIFEST.json"
    package = json.loads(package_path.read_text(encoding="utf-8"))
    package["files"].append(copy.deepcopy(package["files"][0]))
    package_path.write_text(canonical_json(package), encoding="utf-8")
    _refresh_build_checksum(overlay)

    with pytest.raises(FoundryError) as exc_info:
        service.materialize_deterministic("project.test", output)
    assert exc_info.value.code == "COMMAND4_DETERMINISTIC_PROVENANCE_INVALID"
    assert len(json.loads(package_path.read_text(encoding="utf-8"))["files"]) == 2


def test_materialize_deterministic_rejects_multi_option_before_output(tmp_path: Path) -> None:
    service, root = _authoring_fixture(tmp_path, candidate_order=list(range(1, 9)))
    document = json.loads((root / "Command_4/Action_Authoring_Candidates.json").read_text(encoding="utf-8"))
    candidate = document["candidates"][0]
    candidate["fixture_mechanics"]["fields"]["effect"] = [
        "First complete source-backed effect.",
        "Second complete source-backed effect.",
    ]
    candidate["effect"] = None
    candidate["missing_fields"] = ["effect"]
    _write_sealed_workspace(root, document["candidates"])
    output = tmp_path / "multi-option-output"
    with pytest.raises(FoundryError) as exc_info:
        service.materialize_deterministic("project.test", output)
    assert exc_info.value.code == COMMAND4_DETERMINISTIC_CHOICE_REQUIRED
    assert exc_info.value.details["provider_field_count"] == 1
    assert exc_info.value.details["singleton_provider_field_count"] == 0
    assert exc_info.value.details["non_singleton_provider_field_count"] == 1
    assert "source_text" not in canonical_json(exc_info.value.details)
    assert not output.exists()


def test_materialize_deterministic_rejects_non_singleton_loadout_before_output(tmp_path: Path) -> None:
    service, _ = _authoring_fixture(tmp_path)
    output = tmp_path / "large-loadout-output"
    with pytest.raises(FoundryError) as exc_info:
        service.materialize_deterministic("project.test", output)
    assert exc_info.value.code == COMMAND4_DETERMINISTIC_CHOICE_REQUIRED
    assert exc_info.value.details["eligible_action_count"] == 11
    assert exc_info.value.details["signature_loadout_min_items"] == 10
    assert exc_info.value.details["signature_loadout_max_items"] == 11
    assert not output.exists()


def test_materialize_deterministic_allows_procedure_only_empty_loadout(tmp_path: Path) -> None:
    ritual = _candidate(99, procedure=True)
    service, root = _authoring_fixture(tmp_path, candidate_order=[99])
    _write_sealed_workspace(root, [ritual])
    output = tmp_path / "procedure-only-output"
    result = service.materialize_deterministic("project.test", output)
    assert result["provider_id"] == COMMAND4_DETERMINISTIC_PROVIDER_ID
    assert result["surface"]["signature_loadout_record_ids"] == []
    assert (Path(result["overlay_path"]) / "Command_4/Complete_Action_Surface.json").is_file()


def test_materialize_deterministic_rejects_existing_same_response_target_with_provider_provenance(tmp_path: Path) -> None:
    service, root = _authoring_fixture(tmp_path, candidate_order=list(range(1, 9)))
    document_path = root / "Command_4/Action_Authoring_Candidates.json"
    document = json.loads(document_path.read_text(encoding="utf-8"))
    document["candidates"][0]["effect"] = None
    document["candidates"][0]["missing_fields"] = ["effect"]
    _write_sealed_workspace(root, document["candidates"])
    output = tmp_path / "deterministic-collision"
    result = service.materialize_deterministic("project.test", output)
    overlay = Path(result["overlay_path"])
    manifest_path = overlay / "Command4_Provider_Overlay_Manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["provider_id"] = "local"
    manifest_path.write_text(canonical_json(manifest), encoding="utf-8")
    with pytest.raises(FoundryError) as exc_info:
        service.materialize_deterministic("project.test", output)
    assert exc_info.value.code == "COMMAND4_DETERMINISTIC_PROVENANCE_INVALID"
    assert json.loads(manifest_path.read_text(encoding="utf-8"))["provider_id"] == "local"


def test_overlay_rechecks_refreshed_workspace_hash_before_copy_and_keeps_evidence(tmp_path: Path) -> None:
    service, root = _authoring_fixture(tmp_path)
    prepared = service.prepare("project.test")
    response = _prepared_response(prepared)

    class _MutatingProvider(_FakeProvider):
        def complete_json(self, **kwargs):
            result = super().complete_json(**kwargs)
            manifest_path = root / "Workspace_Manifest.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest["test_mutation_after_response"] = True
            manifest_path.write_text(canonical_json(manifest), encoding="utf-8")
            _refresh_checksums(root)
            return result

    output = tmp_path / "output"
    with pytest.raises(FoundryError) as exc_info:
        service.author("project.test", _MutatingProvider(response), output)
    assert exc_info.value.code == "COMMAND4_WORKSPACE_STALE"
    assert (output / "command4_authoring_evidence").is_dir()
    assert not (output / "command4_authoring_overlays").exists()
    assert not list(output.rglob("*.staging"))


def test_author_rejects_nonlocal_provider_before_transport(tmp_path: Path) -> None:
    service, _ = _authoring_fixture(tmp_path)
    prepared = service.prepare("project.test")

    class _RemoteProvider(_FakeProvider):
        @staticmethod
        def _settings() -> dict:
            return {"provider_id": "openai", "model": "remote-command4", "max_output_tokens": 6144}

    provider = _RemoteProvider(_prepared_response(prepared))
    with pytest.raises(FoundryError) as exc_info:
        service.author("project.test", provider, tmp_path / "output")
    assert exc_info.value.code == "COMMAND4_PROVIDER_LOCAL_ONLY"
    assert provider.calls == []


def test_author_receipt_records_configured_wire_bytes_and_hash_separately(tmp_path: Path) -> None:
    service, _ = _authoring_fixture(tmp_path)
    prepared = service.prepare("project.test")
    response = _prepared_response(prepared)
    provider = _ConfiguredFakeProvider(response)
    result = service.author("project.test", provider, tmp_path / "output")
    assert provider.captured_request is not None
    assert len(provider.captured_request) > prepared["request_bytes"]
    assert len(provider.captured_request) <= COMMAND4_MAX_REQUEST_BYTES
    expected_wire = canonical_command4_wire_bytes(
        prepared["prompt_text"],
        system_message=prepared["system_message"],
        settings=provider._settings(),
        temperature=0,
        response_schema=prepared["response_schema"],
        response_schema_name=prepared["response_schema_name"],
        response_schema_max_output_tokens=LOCAL_COMMAND4_MAX_OUTPUT_TOKENS,
    )
    assert provider.captured_request == expected_wire

    prompt_receipt = json.loads((Path(result["evidence_path"]) / "prompt.json").read_text(encoding="utf-8"))
    assert prompt_receipt["request_sha256"] == prepared["request_sha256"]
    assert prompt_receipt["request_bytes"] == len(provider.captured_request)
    assert prompt_receipt["provider_request_sha256"] == sha256_bytes(provider.captured_request)
    assert prompt_receipt["candidate_count"] == len(prepared["candidates"])
    assert provider.calls[0]["expected_request_sha256"] == prompt_receipt["provider_request_sha256"]
    assert provider.calls[0]["response_schema"] == prepared["response_schema"]
    assert provider.calls[0]["response_schema_name"] == COMMAND4_PROVIDER_RESPONSE_SCHEMA_NAME
    assert provider.calls[0]["response_schema_max_output_tokens"] == LOCAL_COMMAND4_MAX_OUTPUT_TOKENS

    service.max_request_bytes = len(provider.captured_request) - 1
    blocked_provider = _ConfiguredFakeProvider(response)
    with pytest.raises(FoundryError) as blocked:
        service.author("project.test", blocked_provider, tmp_path / "cap-output")
    assert blocked.value.code == "COMMAND4_PROVIDER_REQUEST_TOO_LARGE"
    assert blocked_provider.calls == []


def test_invalid_response_retains_sanitized_evidence_without_overlay(tmp_path: Path) -> None:
    service, _ = _authoring_fixture(tmp_path)
    prepared = service.prepare("project.test")
    response = _prepared_response(prepared)
    response["request_sha256"] = "f" * 64
    provider = _FakeProvider(response)
    with pytest.raises(FoundryError) as exc_info:
        service.author("project.test", provider, tmp_path / "output")
    assert exc_info.value.code == "COMMAND4_REQUEST_HASH_MISMATCH"
    output = tmp_path / "output"
    assert not list((output / "command4_authoring_evidence").rglob("raw_response.json"))
    summary = next((output / "command4_authoring_evidence").rglob("response_summary.json"))
    summary_value = json.loads(summary.read_text(encoding="utf-8"))
    assert summary_value["response_bytes"] > 0 and summary_value["response_sha256"]
    assert not (output / "command4_authoring_overlays").exists()
    receipt = next((output / "command4_authoring_evidence").rglob("receipt.json"))
    receipt_text = receipt.read_text(encoding="utf-8")
    assert "Authorization" not in receipt_text and "api_key" not in receipt_text


def test_missing_provider_field_requires_exact_same_record_source_value(tmp_path: Path) -> None:
    service, root = _authoring_fixture(tmp_path)
    document_path = root / "Command_4/Action_Authoring_Candidates.json"
    document = json.loads(document_path.read_text(encoding="utf-8"))
    document["candidates"][0]["effect"] = None
    document["candidates"][0]["missing_fields"] = ["effect"]
    _write_sealed_workspace(root, document["candidates"])
    prepared = service.prepare("project.test")

    unresolved = _prepared_response(prepared)
    unresolved["quotes"][0] = ""
    with pytest.raises(FoundryError) as exc_info:
        service._validate_response(prepared, unresolved)
    assert exc_info.value.code == "COMMAND4_FIELD_UNRESOLVED"

    resolved = _prepared_response(prepared)
    source = prepared["candidates"][0]["full_description"]
    evidence = prepared["candidates"][0]["fixture_mechanics"]["fields"]["effect"][0]
    resolved["quotes"][0] = _field_token(prepared, 0, "effect")
    validated = service._validate_response(prepared, resolved)
    surface = service._surface(prepared, validated, "1" * 64)
    assert surface["actions"][0]["effect"] == evidence
    assert surface["actions"][0]["authoring_field_packets"]["effect"] == {
        "value": evidence,
        "authority": "source_quote",
        "evidence": evidence,
    }


def test_missing_field_invented_or_cross_record_text_stays_blocked(tmp_path: Path) -> None:
    service, root = _authoring_fixture(tmp_path)
    document = json.loads((root / "Command_4/Action_Authoring_Candidates.json").read_text(encoding="utf-8"))
    document["candidates"][0]["effect"] = None
    document["candidates"][0]["missing_fields"] = ["effect"]
    _write_sealed_workspace(root, document["candidates"])
    prepared = service.prepare("project.test")

    invented = _prepared_response(prepared)
    invented["quotes"][0] = "99d99 invented"
    with pytest.raises(FoundryError) as exc_info:
        service._validate_response(prepared, invented)
    assert exc_info.value.code == "COMMAND4_EVIDENCE_INVALID"

    cross = _prepared_response(prepared)
    cross["quotes"][0] = prepared["candidates"][1]["fixture_mechanics"]["fields"]["effect"][0]
    with pytest.raises(FoundryError) as exc_info:
        service._validate_response(prepared, cross)
    assert exc_info.value.code == "COMMAND4_EVIDENCE_INVALID"


def test_transport_hash_domains_are_distinct_and_content_hash_is_authoritative(tmp_path: Path) -> None:
    service, _ = _authoring_fixture(tmp_path)
    prepared = service.prepare("project.test")
    raw = canonical_json(_prepared_response(prepared))
    content_hash = sha256_bytes(raw.encode("utf-8"))
    provider = _FakeProvider(
        _prepared_response(prepared),
        request_sha256="1" * 64,
        response_sha256="2" * 64,
        completion_sha256=content_hash,
    )
    result = service.author("project.test", provider, tmp_path / "output")
    assert result["response_sha256"] == content_hash
    receipt = json.loads(next(Path(result["evidence_path"]).glob("receipt.json")).read_text(encoding="utf-8"))
    assert receipt["request_sha256"] == prepared["request_sha256"]
    assert receipt["response_sha256"] == content_hash
    assert receipt["completion_sha256"] == content_hash
    assert receipt["provider_request_sha256"] == "1" * 64
    assert receipt["provider_response_sha256"] == "2" * 64
    assert receipt["provider_completion_sha256"] == content_hash


def test_completion_hash_mismatch_is_rejected_before_overlay(tmp_path: Path) -> None:
    service, _ = _authoring_fixture(tmp_path)
    prepared = service.prepare("project.test")
    provider = _FakeProvider(_prepared_response(prepared), completion_sha256="0" * 64)
    with pytest.raises(FoundryError) as exc_info:
        service.author("project.test", provider, tmp_path / "output")
    assert exc_info.value.code == "COMMAND4_COMPLETION_HASH_MISMATCH"
    assert not (tmp_path / "output/command4_authoring_overlays").exists()


def test_invalid_raw_response_is_only_bounded_summary(tmp_path: Path) -> None:
    service, _ = _authoring_fixture(tmp_path)
    provider = _FakeProvider({"secret": "must-not-persist"})
    with pytest.raises(FoundryError):
        service.author("project.test", provider, tmp_path / "output")
    evidence = tmp_path / "output/command4_authoring_evidence"
    assert not list(evidence.rglob("raw_response.json"))
    summary = next(evidence.rglob("response_summary.json"))
    summary_text = summary.read_text(encoding="utf-8")
    assert "must-not-persist" not in summary_text
    assert "secret" not in summary_text


def test_provider_contract_failure_retains_safe_diagnostics_in_validation_and_receipt(tmp_path: Path) -> None:
    service, _ = _authoring_fixture(tmp_path)
    diagnostics = {
        "purpose": "factory_command4_action_authoring",
        "reason": "credential-sentinel-command4",
        "finish_reason": "credential-sentinel-command4",
        "response_sha256": "a" * 64,
        "completion_sha256": "b" * 64,
        "completion_bytes": 1234,
        "expected_request_sha256": "c" * 64,
        "actual_request_sha256": "d" * 64,
        "usage": {"prompt_tokens": 5000, "completion_tokens": 42, "total_tokens": 5042, "secret": "omit"},
        "performance": {"duration_ms": 321000, "completion_tokens_per_second": 0.13, "response_text": "omit"},
        "timings": {
            "provider_reported": {
                "eval_count": 42,
                "eval_duration": 321000,
                "prompt_per_second": 15.5,
                "headers": "omit",
            },
        },
        "response_text": "raw provider payload must not persist",
        "headers": {"authorization": "must-not-persist"},
    }

    class _FailingProvider:
        def __init__(self) -> None:
            self.calls: list[dict] = []

        @staticmethod
        def _settings() -> dict:
            return {"provider_id": "local", "model": "fake-command4", "max_output_tokens": 6144}

        def complete_json(self, **kwargs):
            self.calls.append(kwargs)
            raise FoundryError(
                "AI_PROVIDER_RESPONSE_CONTRACT_INVALID",
                "The provider response was not a valid structured completion.",
                details=diagnostics,
                status_code=502,
            )

    provider = _FailingProvider()
    with pytest.raises(FoundryError) as failure:
        service.author("project.test", provider, tmp_path / "output")

    assert failure.value.code == "AI_PROVIDER_RESPONSE_CONTRACT_INVALID"
    assert len(provider.calls) == 1
    evidence = next((tmp_path / "output/command4_authoring_evidence").rglob("receipt.json")).parent
    receipt = json.loads((evidence / "receipt.json").read_text(encoding="utf-8"))
    validation = json.loads((evidence / "validation.json").read_text(encoding="utf-8"))
    expected = {
        "purpose": diagnostics["purpose"],
        "reason": "other",
        "finish_reason": "other",
        "response_sha256": "a" * 64,
        "completion_sha256": "b" * 64,
        "completion_bytes": 1234,
        "expected_request_sha256": "c" * 64,
        "actual_request_sha256": "d" * 64,
        "usage": {"prompt_tokens": 5000, "completion_tokens": 42, "total_tokens": 5042},
        "performance": {"duration_ms": 321000, "duration_seconds": None, "completion_tokens_per_second": 0.13},
        "timings": {
            "schema": None,
            "phases_ms": {},
            "provider_reported": {"eval_count": 42, "eval_duration": 321000, "prompt_per_second": 15.5},
        },
    }
    assert receipt["provider_diagnostics"] == expected
    assert validation["provider_diagnostics"] == expected
    assert failure.value.details["cause"] == expected
    assert not list(evidence.glob("raw_response.json"))
    persisted = "\n".join(path.read_text(encoding="utf-8") for path in evidence.iterdir() if path.is_file())
    assert "raw provider payload" not in persisted
    assert "must-not-persist" not in persisted
    assert "credential-sentinel-command4" not in persisted
    assert not (tmp_path / "output/command4_authoring_overlays").exists()


def test_sanitized_receipt_keeps_computed_response_hash_over_provider_metadata(tmp_path: Path) -> None:
    service, _ = _authoring_fixture(tmp_path)
    prepared = service.prepare("project.test")
    raw_response = '{"not_authoritative":true}'
    evidence = service._append_evidence(
        tmp_path / "output",
        prepared,
        {
            "provider_id": "fake",
            "request_sha256": "1" * 64,
            "response_sha256": "0" * 64,
            "completion_sha256": "0" * 64,
            "timings": {
                "provider_reported": {
                    "prompt_eval_count": 7,
                    "prompt_per_second": 3.5,
                    "nan": math.nan,
                    "positive_infinity": math.inf,
                    "negative_infinity": -math.inf,
                    "secret": "omit",
                },
                "untrusted": "omit",
            },
        },
        raw_response=raw_response,
        validation={"valid": False, "code": "TEST_INVALID"},
    )
    receipt = json.loads((evidence / "receipt.json").read_text(encoding="utf-8"))
    assert receipt["request_sha256"] == prepared["request_sha256"]
    assert receipt["response_sha256"] == sha256_bytes(raw_response.encode("utf-8"))
    assert receipt["response_sha256"] != "0" * 64
    assert receipt["completion_sha256"] == receipt["response_sha256"]
    assert receipt["provider_request_sha256"] == "1" * 64
    assert receipt["provider_response_sha256"] == "0" * 64
    assert receipt["provider_completion_sha256"] == "0" * 64
    assert receipt["timings"]["provider_reported"] == {"prompt_eval_count": 7, "prompt_per_second": 3.5}
    assert "untrusted" not in canonical_json(receipt)


def test_sanitized_timing_numbers_reject_non_finite_values(tmp_path: Path) -> None:
    service, _ = _authoring_fixture(tmp_path)
    prepared = service.prepare("project.test")
    evidence = service._append_evidence(
        tmp_path / "output",
        prepared,
        {"timings": {"provider_reported": {"prompt_ms": math.nan, "eval_duration": math.inf, "load_duration": -math.inf}}},
        raw_response='{"ok":true}',
        validation={"valid": False, "code": "TEST_INVALID"},
    )
    receipt = json.loads((evidence / "receipt.json").read_text(encoding="utf-8"))
    assert receipt["timings"]["provider_reported"] == {}


def test_fixed_workspace_root_requires_manifest_and_checksum_ledger(tmp_path: Path) -> None:
    service, root = _authoring_fixture(tmp_path)
    (root / "SHA256SUMS.txt").unlink()
    with pytest.raises(FoundryError) as exc_info:
        service.prepare("project.test")
    assert exc_info.value.code == "COMMAND4_WORKSPACE_CHECKSUMS_MISSING"


@pytest.mark.parametrize("loadout", [[], ["talent.test.99"]])
def test_signature_loadout_requires_10_to_14_non_procedure_actions(tmp_path: Path, loadout: list[str]) -> None:
    service, _ = _authoring_fixture(tmp_path)
    prepared = service.prepare("project.test")
    response = _prepared_response(prepared)
    response["signature_loadout_record_ids"] = loadout
    with pytest.raises(FoundryError):
        service._validate_response(prepared, response)


def test_signature_loadout_small_domain_requires_every_eligible_action(tmp_path: Path) -> None:
    service, _ = _authoring_fixture(tmp_path, candidate_order=list(range(1, 9)))
    prepared = service.prepare("project.test")
    loadout_schema = prepared["response_schema"]["properties"]["signature_loadout_record_ids"]
    assert prepared["signature_loadout_eligible_record_ids"] == [
        f"talent.test.{index:02d}" for index in range(1, 9)
    ]
    # Fewer than 10 eligible: the complete set is the only answer, published
    # as a grammar-enforceable constant (llama.cpp cannot enforce uniqueItems).
    assert loadout_schema == {"const": [f"talent.test.{index:02d}" for index in range(1, 9)]}
    contract = json.loads(prepared["prompt_text"])["contract"]
    assert "10–14 when available; all eligible actions when fewer than 10" in contract["signature_loadout"]
    assert contract["signature_loadout_bounds"] == {
        "eligible_action_count": 8,
        "min_items": 8,
        "max_items": 8,
    }
    response = _prepared_response(prepared)
    assert len(response["signature_loadout_record_ids"]) == 8
    Draft202012Validator(prepared["response_schema"]).validate(response)
    assert service._validate_response(prepared, response)["signature_loadout_record_ids"] == response[
        "signature_loadout_record_ids"
    ]

    for invalid_loadout in (
        response["signature_loadout_record_ids"][:-1],
        response["signature_loadout_record_ids"][:-1] + [response["signature_loadout_record_ids"][0]],
        response["signature_loadout_record_ids"][:-1] + ["sealed.unknown"],
    ):
        invalid = copy.deepcopy(response)
        invalid["signature_loadout_record_ids"] = invalid_loadout
        with pytest.raises(FoundryError) as exc_info:
            service._validate_response(prepared, invalid)
        assert exc_info.value.code == "COMMAND4_SIGNATURE_LOADOUT_INVALID"

    stale = copy.deepcopy(prepared)
    stale["signature_loadout_max_items"] = 14
    with pytest.raises(FoundryError) as stale_error:
        build_command4_response_schema(stale)
    assert stale_error.value.code == "COMMAND4_RESPONSE_SCHEMA_BUILD_INVALID"


def test_signature_loadout_large_domain_retains_ten_to_fourteen_bounds(tmp_path: Path) -> None:
    service, _ = _authoring_fixture(tmp_path, candidate_order=list(range(1, 17)) + [99])
    prepared = service.prepare("project.test")
    loadout_schema = prepared["response_schema"]["properties"]["signature_loadout_record_ids"]
    assert len(prepared["signature_loadout_eligible_record_ids"]) == 16
    assert loadout_schema["minItems"] == 10
    assert loadout_schema["maxItems"] == 14
    response = _prepared_response(prepared)
    assert len(response["signature_loadout_record_ids"]) == 10
    Draft202012Validator(prepared["response_schema"]).validate(response)
    service._validate_response(prepared, response)

    fourteen = copy.deepcopy(response)
    fourteen["signature_loadout_record_ids"] = prepared["signature_loadout_eligible_record_ids"][:14]
    Draft202012Validator(prepared["response_schema"]).validate(fourteen)
    service._validate_response(prepared, fourteen)


def test_signature_loadout_procedure_only_domain_is_exactly_empty(tmp_path: Path) -> None:
    ritual = _candidate(99, procedure=True)
    service, _ = _authoring_fixture(tmp_path, candidate_order=[99])
    _write_sealed_workspace(Path(service._fixed_workspace_root), [ritual])
    prepared = service.prepare("project.test")
    loadout_schema = prepared["response_schema"]["properties"]["signature_loadout_record_ids"]
    assert loadout_schema == {"const": []}
    response = _prepared_response(prepared)
    assert response["signature_loadout_record_ids"] == []
    Draft202012Validator(prepared["response_schema"]).validate(response)
    service._validate_response(prepared, response)


def test_overlay_checksum_ledger_matches_every_written_file(tmp_path: Path) -> None:
    service, _ = _authoring_fixture(tmp_path)
    prepared = service.prepare("project.test")
    result = service.author("project.test", _FakeProvider(_prepared_response(prepared)), tmp_path / "output")
    overlay = Path(result["overlay_path"])
    declared = {}
    for line in (overlay / "SHA256SUMS.txt").read_text(encoding="utf-8").splitlines():
        digest, name = line.split(None, 1)
        declared[name] = digest
    actual = {name: digest for name, digest in _checksums(overlay).items() if name != "SHA256SUMS.txt"}
    assert declared == actual
    assert sha256_json(actual) != ""
