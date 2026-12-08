"""Bounded provider adapter for Command 4 action authoring.

This module deliberately sits beside the deterministic Command 4 producer.  A
provider may resolve only explicitly missing, source-backed presentation
fields, but it cannot choose the executable identity, resource transactions,
or source authority.  The sealed workspace and ``command4_actions`` projection
remain the only source of those values.
"""

from __future__ import annotations

import base64
import hashlib
import json
import math
import re
import shutil
from copy import deepcopy
from pathlib import Path
from typing import Any, Mapping

from ai_provider.service import (
    COMMAND4_ACTION_AUTHORING_PURPOSE,
    LOCAL_COMMAND4_MAX_OUTPUT_TOKENS,
    MAX_LOCAL_RESPONSE_SCHEMA_BYTES,
)
from app.core import Database, FoundryError, canonical_json, sha256_bytes, sha256_file, sha256_json
from combat.typed_numbers import authority_mechanics
from factory_authoring.command4_actions import (
    _action_bucket,
    _owns_packet_record,
    _typed_source_identity,
    ACTION_CANDIDATES_SCHEMA,
    _structured_fields_from_typed,
)
from factory_authoring.service import FactoryAuthoringWorkspaceService
from factory_authoring.native_path_mechanics import validate_native_path_candidate
from factory_authoring.native_path_operations import validate_native_operation_candidate, validate_operation_acquisition
from factory_authoring.immortal_art_mechanics import validate_immortal_action_candidate
from factory_authoring.forged_action_mechanics import validate_forged_action_candidate
from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError, ValidationError


COMMAND4_PROVIDER_RESPONSE_SCHEMA = "TianxiaFoundry.Command4ProviderAuthoringResponse.v4"
COMMAND4_PROVIDER_RESPONSE_SCHEMA_NAME = "TianxiaFoundry_Command4ProviderAuthoring_v4"
COMMAND4_SURFACE_SCHEMA = "TianxiaFoundry.Command4ProviderCompleteActionSurface.v1"
COMMAND4_EVIDENCE_SCHEMA = "TianxiaFoundry.Command4ProviderAuthoringEvidence.v1"
COMMAND4_OVERLAY_SCHEMA = "TianxiaFoundry.Command4ProviderOverlayManifest.v1"
COMMAND4_DETERMINISTIC_CHOICE_REQUIRED = "COMMAND4_DETERMINISTIC_CHOICE_REQUIRED"
COMMAND4_DETERMINISTIC_PROVIDER_ID = "server_deterministic"
COMMAND4_DETERMINISTIC_RESOLUTION_MODE = "deterministic_closed_world"
COMMAND4_MAX_REQUEST_BYTES = 65_536
COMMAND4_LOCAL_PROVIDER_IDS = frozenset({"local", "lemonade"})
# A harness-held agent may author Command 4 actions through the same provider
# contract as a local model; the local-only set still governs local-runtime
# identity and wire-format behavior.
COMMAND4_AUTHORING_PROVIDER_IDS = COMMAND4_LOCAL_PROVIDER_IDS | {"agent"}
_LEGACY_SIGNATURE_LOADOUT_CONTRACT = "10–14 distinct action records; procedures are not eligible; choose only supplied IDs."
# A provider can select this token only when the server proves that the
# sealed source has no substantive, field-specific span.  It is deliberately
# not a free-form value and never becomes provider evidence.
COMMAND4_NOT_APPLICABLE_QUOTE = "__COMMAND4_NOT_APPLICABLE__"
COMMAND4_SYSTEM_MESSAGE = (
    "You are a bounded Command 4 source-authoring adapter. Return exactly one JSON object "
    "matching the contract in the user prompt. Use only supplied records and exact source "
    "evidence; never invent mechanics, quantities, resources, state, IDs, or action types."
)

_DETERMINISTIC_PROVENANCE = {
    "provider_id": COMMAND4_DETERMINISTIC_PROVIDER_ID,
    "purpose": COMMAND4_ACTION_AUTHORING_PURPOSE,
    "finish_reason": "stop",
    "resolution_mode": COMMAND4_DETERMINISTIC_RESOLUTION_MODE,
    "provider_calls": 0,
    "model": None,
    "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
}

# This is the complete execution surface vocabulary.  The provider receives
# only the subset marked missing and non-derived below; the server supplies all
# known, classified, and derived values when it assembles the surface.
COMMAND4_EXECUTION_FIELDS = (
    "action_id",
    "name",
    "bucket",
    "action_type",
    "timing",
    "cost",
    "range",
    "target",
    "roll_save_check",
    "effect",
    "failure",
    "duration",
    "limit",
    "counterplay",
    "source_packet_ids",
    "resource_costs",
    "resource_gains",
    "resource_requirements",
)
_DERIVED_FIELDS = frozenset({
    "action_id",
    "source_packet_ids",
    "resource_costs",
    "resource_gains",
    "resource_requirements",
})
# Classification is sealed by the candidate/source projection.  It is not a
# provider-authorable field even when a legacy candidate's ``missing_fields``
# list contains it (the retained ritual record is one such example).
_SERVER_CLASSIFICATION_FIELDS = frozenset({"bucket", "action_type"})
_LOCKED_SOURCE_FIELD = "unambiguous_locked_mechanics_source"
_SERVER_RESOLVED_MISSING_FIELDS = frozenset({_LOCKED_SOURCE_FIELD})
_LOCKED_SOURCE_KEYS = frozenset({"path", "anchor", "sha256"})
_PROVIDER_AUTHORABLE_FIELDS = tuple(
    field
    for field in COMMAND4_EXECUTION_FIELDS
    if field not in _DERIVED_FIELDS and field not in _SERVER_CLASSIFICATION_FIELDS
)
_PACKET_AUTHORITIES = frozenset({"source_quote", "bounded_interpretation", "not_applicable", "typed_projection"})
_HASH_RE = re.compile(r"^[0-9a-f]{64}$")
_SAFE_RECEIPT_KEYS = (
    "provider_id",
    "purpose",
    "model",
    "finish_reason",
)
_SAFE_USAGE_KEYS = ("prompt_tokens", "completion_tokens", "total_tokens")
_SAFE_PERFORMANCE_KEYS = ("duration_ms", "duration_seconds", "completion_tokens_per_second")
_SAFE_PROVIDER_TIMING_KEYS = frozenset({
    "cache_hits",
    "cache_misses",
    "completion_tokens_per_second",
    "eval_count",
    "eval_duration",
    "load_duration",
    "predicted_ms",
    "predicted_n",
    "predicted_per_second",
    "predicted_per_token_ms",
    "prompt_eval_count",
    "prompt_eval_duration",
    "prompt_ms",
    "prompt_n",
    "prompt_per_second",
    "prompt_per_token_ms",
    "sample_count",
    "sample_duration",
    "total_duration",
})
_SAFE_PROVIDER_DIAGNOSTIC_KEYS = frozenset({
    "purpose",
    "reason",
    "finish_reason",
    "response_sha256",
    "completion_sha256",
    "completion_bytes",
    "expected_request_sha256",
    "actual_request_sha256",
})
_SAFE_CONTRACT_REASON_CODES = frozenset({
    "invalid_json",
    "missing_content",
    "finish_reason_not_stop",
    "tool_calls_present",
    "response_not_object",
    "response_shape_invalid",
    "response_schema_validation_failed",
    "other",
})
_SAFE_FINISH_REASONS = frozenset({
    "stop",
    "length",
    "max_tokens",
    "max_output_tokens",
    "content_filter",
    "tool_calls",
    "function_call",
    "error",
    "end_turn",
})


def _json_bytes(value: Any) -> bytes:
    return canonical_json(value).encode("utf-8")


def _is_hash(value: Any) -> bool:
    return isinstance(value, str) and bool(_HASH_RE.fullmatch(value))


def _safe_number(value: Any) -> int | float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if value < 0 or value > 1_000_000_000_000:
        return None
    if isinstance(value, float) and not value.is_integer():
        return round(value, 6)
    return int(value)


def _safe_reason_code(value: Any) -> str:
    return value if isinstance(value, str) and value in _SAFE_CONTRACT_REASON_CODES else "other"


def _safe_finish_reason(value: Any) -> str | None:
    if value is None:
        return None
    return value if isinstance(value, str) and value in _SAFE_FINISH_REASONS else "other"


def _safe_receipt(provider_result: Mapping[str, Any], *, request_sha256: str, response_sha256: str | None) -> dict[str, Any]:
    """Project a provider result into a receipt with no headers/credentials."""

    receipt: dict[str, Any] = {
        "schema": COMMAND4_EVIDENCE_SCHEMA,
        "request_sha256": request_sha256,
        "response_sha256": response_sha256,
        "completion_sha256": response_sha256,
    }
    for key in _SAFE_RECEIPT_KEYS:
        if key in provider_result and isinstance(provider_result[key], (str, int, float, type(None))):
            if key == "finish_reason":
                safe_finish_reason = _safe_finish_reason(provider_result[key])
                if safe_finish_reason is not None:
                    receipt[key] = safe_finish_reason
            else:
                receipt[key] = provider_result[key]
    for source_key, receipt_key in (
        ("request_sha256", "provider_request_sha256"),
        ("response_sha256", "provider_response_sha256"),
        ("completion_sha256", "provider_completion_sha256"),
    ):
        supplied = provider_result.get(source_key)
        if _is_hash(supplied):
            receipt[receipt_key] = supplied
    usage = provider_result.get("usage")
    if isinstance(usage, Mapping):
        receipt["usage"] = {key: _safe_number(usage.get(key)) for key in _SAFE_USAGE_KEYS}
    performance = provider_result.get("performance")
    if isinstance(performance, Mapping):
        receipt["performance"] = {key: _safe_number(performance.get(key)) for key in _SAFE_PERFORMANCE_KEYS}
    timings = provider_result.get("timings")
    if isinstance(timings, Mapping):
        phases = timings.get("phases_ms")
        receipt["timings"] = {
            "schema": timings.get("schema") if isinstance(timings.get("schema"), str) else None,
            "phases_ms": {
                str(key): _safe_number(value)
                for key, value in phases.items()
                if isinstance(key, str) and _safe_number(value) is not None
            } if isinstance(phases, Mapping) else {},
            "provider_reported": {
                str(key): _safe_number(value)
                for key, value in (timings.get("provider_reported") or {}).items()
                if key in _SAFE_PROVIDER_TIMING_KEYS and _safe_number(value) is not None
            } if isinstance(timings.get("provider_reported"), Mapping) else {},
        }
    return receipt


def _safe_provider_diagnostics(value: Any) -> dict[str, Any]:
    """Keep only bounded contract-failure diagnostics from the transport."""

    if not isinstance(value, Mapping):
        return {}
    result: dict[str, Any] = {}
    for key in _SAFE_PROVIDER_DIAGNOSTIC_KEYS:
        item = value.get(key)
        if key in {"response_sha256", "completion_sha256", "expected_request_sha256", "actual_request_sha256"}:
            if _is_hash(item):
                result[key] = item
        elif key == "completion_bytes":
            safe = _safe_number(item)
            if isinstance(safe, int):
                result[key] = safe
        elif key == "reason":
            result[key] = _safe_reason_code(item)
        elif key == "finish_reason":
            safe_finish_reason = _safe_finish_reason(item)
            if safe_finish_reason is not None:
                result[key] = safe_finish_reason
        elif key == "purpose" and isinstance(item, str):
            result[key] = item[:120]
    for key in ("validator", "schema_name"):
        item = value.get(key)
        if isinstance(item, str) and item:
            result[key] = item[:120]
    for key in ("instance_path", "schema_path"):
        item = value.get(key)
        if isinstance(item, list) and all(isinstance(part, str) for part in item):
            result[key] = [part[:80] for part in item[:12]]
    usage = value.get("usage")
    if isinstance(usage, Mapping):
        result["usage"] = {key: _safe_number(usage.get(key)) for key in _SAFE_USAGE_KEYS}
    performance = value.get("performance")
    if isinstance(performance, Mapping):
        result["performance"] = {key: _safe_number(performance.get(key)) for key in _SAFE_PERFORMANCE_KEYS}
    timings = value.get("timings")
    if isinstance(timings, Mapping):
        phases = timings.get("phases_ms")
        provider_reported = timings.get("provider_reported")
        result["timings"] = {
            "schema": timings.get("schema") if isinstance(timings.get("schema"), str) else None,
            "phases_ms": {
                str(key): _safe_number(item)
                for key, item in phases.items()
                if isinstance(key, str) and _safe_number(item) is not None
            } if isinstance(phases, Mapping) else {},
            "provider_reported": {
                str(key): _safe_number(item)
                for key, item in provider_reported.items()
                if key in _SAFE_PROVIDER_TIMING_KEYS and _safe_number(item) is not None
            } if isinstance(provider_reported, Mapping) else {},
        }
    return result


def _workspace_file_hashes(root: Path, *, include_checksums: bool = False) -> dict[str, str]:
    return {
        path.relative_to(root).as_posix(): sha256_file(path)
        for path in sorted(root.rglob("*"))
        if path.is_file()
        and (include_checksums or path.relative_to(root).as_posix() != "SHA256SUMS.txt")
    }


def _reject_recursive_nonregular(root: Path, *, code: str, message: str) -> None:
    if root.is_symlink() or not root.is_dir():
        raise FoundryError(code, message)
    try:
        entries = sorted(root.rglob("*"))
    except OSError as exc:
        raise FoundryError(code, message) from exc
    for path in entries:
        if path.is_symlink() or not (path.is_file() or path.is_dir()):
            raise FoundryError(code, message, details={"path": str(path.relative_to(root))})


def _workspace_sha256(root: Path) -> str:
    # FactoryAuthoringWorkspaceService seals the pointer hash after writing
    # SHA256SUMS.txt, so the pointer identity includes that ledger.  The
    # detached ledger itself still lists every other file only.
    return sha256_json(_workspace_file_hashes(root, include_checksums=True))


def _verify_workspace_checksums(root: Path) -> None:
    sums_path = root / "SHA256SUMS.txt"
    if sums_path.is_symlink() or not sums_path.is_file():
        raise FoundryError("COMMAND4_WORKSPACE_CHECKSUMS_MISSING", "The sealed Factory workspace checksum ledger is missing.")

    def read_ledger(path: Path, label: str) -> dict[str, str]:
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeError) as exc:
            raise FoundryError("COMMAND4_WORKSPACE_CHECKSUMS_INVALID", f"The {label} checksum ledger cannot be read.") from exc
        declared: dict[str, str] = {}
        for line in lines:
            line = line.strip()
            if not line:
                continue
            parts = line.split(None, 1)
            if len(parts) != 2:
                raise FoundryError("COMMAND4_WORKSPACE_CHECKSUMS_INVALID", f"The {label} checksum ledger is malformed.")
            digest, relative = parts
            relative = relative.lstrip("*").strip()
            relative_path = Path(relative)
            if (
                not _is_hash(digest)
                or not relative
                or relative in declared
                or relative_path.is_absolute()
                or ".." in relative_path.parts
            ):
                raise FoundryError("COMMAND4_WORKSPACE_CHECKSUMS_INVALID", f"The {label} checksum ledger contains an invalid entry.")
            declared[relative] = digest.lower()
        return declared

    declared = read_ledger(sums_path, "sealed workspace")
    build_root = root / "Build"
    build_ledger = build_root / "SHA256SUMS.txt"
    build_present = build_root.exists() or build_root.is_symlink()
    if build_present and (build_root.is_symlink() or not build_root.is_dir()):
        raise FoundryError("COMMAND4_WORKSPACE_CHECKSUMS_INVALID", "The Build directory is not regular.")
    if build_present and build_ledger.is_symlink():
        raise FoundryError("COMMAND4_WORKSPACE_CHECKSUMS_INVALID", "The Build checksum ledger is not a regular file.")
    if build_present and not build_ledger.is_file():
        raise FoundryError("COMMAND4_WORKSPACE_CHECKSUMS_MISSING", "The Build checksum ledger is missing.")
    has_build_ledger = build_present
    # A materialized candidate deliberately owns Build/ through its nested
    # ledger.  Legacy sealed roots have no nested ledger and retain the
    # historical whole-tree root-ledger contract.
    actual = {
        name: digest
        for name, digest in _workspace_file_hashes(root).items()
        if not has_build_ledger or not name.startswith("Build/")
    }
    if declared != actual:
        raise FoundryError(
            "COMMAND4_WORKSPACE_CHECKSUMS_STALE",
            "The sealed Factory workspace checksum ledger does not match its files.",
            details={"missing": sorted(set(actual) - set(declared)), "extra": sorted(set(declared) - set(actual))},
        )
    if has_build_ledger:
        build_declared = read_ledger(build_ledger, "Build")
        build_actual = _workspace_file_hashes(build_root)
        if build_declared != build_actual:
            raise FoundryError(
                "COMMAND4_WORKSPACE_CHECKSUMS_STALE",
                "The Build checksum ledger does not match its files.",
                details={"missing": sorted(set(build_actual) - set(build_declared)), "extra": sorted(set(build_declared) - set(build_actual))},
            )
        Command4ProviderAuthoring._validate_build_package_manifest(build_root)


def _canonical_wire_payload(
    prompt_text: str,
    system_message: str,
    settings: Mapping[str, Any] | None = None,
    *,
    temperature: float | int | None = None,
    response_schema: Mapping[str, Any] | None = None,
    response_schema_name: str = COMMAND4_PROVIDER_RESPONSE_SCHEMA_NAME,
    response_schema_max_output_tokens: int | None = None,
) -> dict[str, Any]:
    """Mirror the canonical ``AIProviderService.complete_json`` request body."""

    settings = settings if isinstance(settings, Mapping) else {}
    provider_id = str(settings.get("provider_id") or "command4")
    model = str(settings.get("model") or "command4-authoring")
    max_tokens = settings.get("max_output_tokens")
    if type(max_tokens) is not int or max_tokens <= 0:
        max_tokens = LOCAL_COMMAND4_MAX_OUTPUT_TOKENS
    # ``agent`` is bounded by the same Command 4 ceiling as the local profiles:
    # AIProviderService.complete_json gives the agent bridge this purpose's
    # budget, so the expected request hash must be computed from the same value.
    if provider_id in {"local", "lemonade", "command4", "agent"}:
        max_tokens = min(max_tokens, LOCAL_COMMAND4_MAX_OUTPUT_TOKENS)
    else:
        max_tokens = min(max_tokens, 8192)
    if response_schema is not None and response_schema_max_output_tokens is not None:
        max_tokens = min(max_tokens, response_schema_max_output_tokens)
    payload: dict[str, Any] = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_message},
            {"role": "user", "content": prompt_text},
        ],
        "response_format": {"type": "json_object"},
        "max_tokens": max_tokens,
        "stream": False,
    }
    if response_schema is not None:
        payload["response_format"] = {
            "type": "json_schema",
            "json_schema": {
                "name": response_schema_name,
                "strict": True,
                "schema": deepcopy(dict(response_schema)),
            },
        }
    if temperature is not None:
        payload["temperature"] = temperature
    if provider_id in {"local", "lemonade"}:
        payload["chat_template_kwargs"] = {"enable_thinking": False}
        payload["cache_prompt"] = True
    if provider_id == "deepseek":
        payload["thinking"] = {"type": settings.get("thinking_mode") or "disabled"}
    return payload


def canonical_command4_wire_bytes(
    prompt_text: str,
    *,
    system_message: str = COMMAND4_SYSTEM_MESSAGE,
    settings: Mapping[str, Any] | None = None,
    temperature: float | int | None = 0,
    response_schema: Mapping[str, Any] | None = None,
    response_schema_name: str = COMMAND4_PROVIDER_RESPONSE_SCHEMA_NAME,
    response_schema_max_output_tokens: int | None = None,
) -> bytes:
    """Return the exact UTF-8 body measured by the provider transport."""

    return _json_bytes(
        _canonical_wire_payload(
            prompt_text,
            system_message,
            settings,
            temperature=temperature,
            response_schema=response_schema,
            response_schema_name=response_schema_name,
            response_schema_max_output_tokens=response_schema_max_output_tokens,
        )
    )


def _provider_settings(provider: Any) -> Mapping[str, Any] | None:
    getter = getattr(provider, "_settings", None)
    if not callable(getter):
        return None
    try:
        value = getter()
    except Exception:  # pragma: no cover - a test double may not expose settings
        return None
    return value if isinstance(value, Mapping) else None


def _candidate_action_type(candidate: Mapping[str, Any]) -> str | None:
    return _action_bucket(candidate.get("action_type"))


def _candidate_runtime_kind(candidate: Mapping[str, Any]) -> str:
    return "procedure" if _candidate_action_type(candidate) == "procedure" else "action"


def _validate_sealed_ready_candidate(
    candidate: Mapping[str, Any],
    surface_row: Mapping[str, Any],
    *,
    runtime_kind: str,
) -> None:
    """Bind a ready candidate to its already-sealed executable projection."""

    record_id = candidate.get("record_id")
    if surface_row.get("record_id") != record_id:
        raise FoundryError(
            "COMMAND4_CANDIDATE_LEDGER_MISMATCH",
            "A sealed ready surface row has a different record identity than its candidate.",
            details={"record_id": record_id},
        )
    expected_runtime_kind = _candidate_runtime_kind(candidate)
    if runtime_kind != expected_runtime_kind:
        raise FoundryError(
            "COMMAND4_CANDIDATE_LEDGER_MISMATCH",
            "A sealed ready surface row has the wrong runtime kind for its candidate.",
            details={"record_id": record_id, "runtime_kind": runtime_kind},
        )
    if "runtime_kind" in surface_row and surface_row.get("runtime_kind") != expected_runtime_kind:
        raise FoundryError(
            "COMMAND4_CANDIDATE_LEDGER_MISMATCH",
            "A sealed ready surface row has a different runtime kind than its candidate.",
            details={"record_id": record_id},
        )
    for field in COMMAND4_EXECUTION_FIELDS:
        expected = _candidate_value(candidate, field)
        if field not in surface_row or surface_row.get(field) != expected:
            raise FoundryError(
                "COMMAND4_CANDIDATE_LEDGER_MISMATCH",
                "A sealed ready surface row does not exactly match its candidate execution projection.",
                details={"record_id": record_id, "field": field},
            )
    if (
        surface_row.get("area") != candidate.get("area")
        or (surface_row.get("resource_cost_options") or []) != _candidate_value(candidate, "resource_cost_options")
    ):
        raise FoundryError(
            "COMMAND4_CANDIDATE_LEDGER_MISMATCH",
            "A sealed ready surface row has a different area or payment choice than its mechanic.",
            details={"record_id": record_id},
        )
    expected_packet_ids = _candidate_value(candidate, "source_packet_ids")
    for alias in ("source_packet_ids", "source_rule_ids"):
        if alias in surface_row and surface_row.get(alias) != expected_packet_ids:
            raise FoundryError(
                "COMMAND4_CANDIDATE_LEDGER_MISMATCH",
                "A sealed ready surface row has a different source packet projection than its candidate.",
                details={"record_id": record_id, "field": alias},
            )
    if candidate.get("mechanics_source") != surface_row.get("mechanics_source", candidate.get("mechanics_source")):
        raise FoundryError(
            "COMMAND4_CANDIDATE_LEDGER_MISMATCH",
            "A sealed ready surface row has a different mechanic identity than its candidate.",
            details={"record_id": record_id},
        )
    for value in (
        candidate.get("executable"),
        candidate.get("execution_authority"),
        surface_row.get("executable"),
        surface_row.get("execution_authority"),
    ):
        if value is not None and value is not True:
            raise FoundryError(
                "COMMAND4_CANDIDATE_LEDGER_MISMATCH",
                "A sealed ready candidate or surface row is not executable.",
                details={"record_id": record_id},
            )


def _signature_loadout_projection(
    candidates: list[Mapping[str, Any]],
    *,
    error_code: str,
) -> tuple[list[str], int, int]:
    """Derive the closed-world signature-loadout domain and its bounds.

    The eligible IDs are intentionally derived from the sealed candidate rows
    at every boundary that consumes this projection.  A provider may choose a
    subset when there are enough eligible actions, but a small domain is not a
    reason to ask for impossible padding: every eligible action is required
    exactly once when fewer than ten exist.  A procedure-only workspace keeps
    the existing empty-loadout contract (zero-to-zero) while still rejecting
    every invented ID through the empty enum below.
    """

    if not isinstance(candidates, list):
        raise FoundryError(
            error_code,
            "The sealed signature-loadout candidate domain must be a list.",
        )
    eligible_ids: list[str] = []
    seen_ids: set[str] = set()
    for candidate in candidates:
        if not isinstance(candidate, Mapping):
            raise FoundryError(
                error_code,
                "The sealed signature-loadout candidate domain contains a non-object row.",
            )
        record_id = candidate.get("record_id")
        if not isinstance(record_id, str) or not record_id.strip():
            raise FoundryError(
                error_code,
                "Eligible signature-loadout action records need nonblank IDs.",
            )
        action_type = _candidate_action_type(candidate)
        if action_type == "procedure":
            continue
        if action_type in {"passive", "basic"}:
            continue
        if action_type is None:
            raise FoundryError(
                error_code,
                "Every signature-loadout candidate must have a validated action classification.",
                details={"record_id": record_id},
            )
        if record_id in seen_ids:
            raise FoundryError(
                error_code,
                "Eligible signature-loadout action IDs must be unique.",
                details={"record_id": record_id},
            )
        seen_ids.add(record_id)
        eligible_ids.append(record_id)

    eligible_count = len(eligible_ids)
    if eligible_count < 10:
        return eligible_ids, eligible_count, eligible_count
    return eligible_ids, 10, min(14, eligible_count)


def _provider_authorable_fields(candidate: Mapping[str, Any]) -> tuple[str, ...]:
    """Return only unresolved, non-derived fields."""
    missing = candidate.get("missing_fields") or []
    return tuple(
        field for field in _PROVIDER_AUTHORABLE_FIELDS
        if field in missing and not _projection_is_resolved(_candidate_value(candidate, field))
    )


def _projection_is_resolved(value: Any) -> bool:
    """Treat only meaningful candidate projections as server-resolved values."""

    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, tuple, dict, set, frozenset)):
        # A typed container is a present server projection even when empty;
        # it must never be delegated as though it were an absent scalar.
        return True
    return True


def _candidate_value(candidate: Mapping[str, Any], field: str) -> Any:
    if field == "name":
        return deepcopy(candidate.get("name"))
    if field in {"action_type", "bucket"}:
        return deepcopy(_candidate_action_type(candidate))
    if field == "action_id" and isinstance(candidate.get("record_id"), str):
        return f"action.{sha256_json({'record_id': candidate['record_id']})[:24]}"
    if field in {"resource_costs", "resource_gains", "resource_requirements", "resource_cost_options"}:
        resources, _ = _strict_resource_projection(candidate)
        return deepcopy(resources.get(field) if resources is not None else None)
    return deepcopy(candidate.get(field))


def _locked_source_mapping(candidate: Mapping[str, Any]) -> dict[str, str] | None:
    """Check the archive locator and packet ID shape before resolving ownership."""

    needs_locked_source = _LOCKED_SOURCE_FIELD in (candidate.get("missing_fields") or [])
    source = candidate.get("source")
    if source is None:
        if needs_locked_source:
            raise _response_error(
                "COMMAND4_LOCKED_SOURCE_INVALID",
                "A locked-source candidate must carry one sealed source mapping.",
                details={"record_id": candidate.get("record_id")},
            )
        return None
    if not isinstance(source, Mapping) or set(source) != _LOCKED_SOURCE_KEYS:
        raise _response_error(
            "COMMAND4_LOCKED_SOURCE_INVALID",
            "A locked source mapping must contain exactly path, anchor, and sha256.",
            details={"record_id": candidate.get("record_id")},
        )
    path = source.get("path")
    anchor = source.get("anchor")
    digest = source.get("sha256")
    source_path = Path(path) if isinstance(path, str) else None
    if (
        source_path is None
        or not path.strip()
        or source_path.is_absolute()
        or ".." in source_path.parts
        or not isinstance(anchor, str)
        or not anchor.strip()
        or not _is_hash(digest)
    ):
        raise _response_error(
            "COMMAND4_LOCKED_SOURCE_INVALID",
            "A sealed locked source mapping must use a relative path, nonblank anchor, and lower-case SHA-256.",
            details={"record_id": candidate.get("record_id")},
        )
    packet_ids = candidate.get("source_packet_ids")
    if needs_locked_source and (
        not isinstance(packet_ids, list)
        or not packet_ids
        or any(not isinstance(packet_id, str) or not packet_id.strip() for packet_id in packet_ids)
        or len(packet_ids) != len(set(packet_ids))
    ):
        raise _response_error(
            "COMMAND4_LOCKED_SOURCE_INVALID",
            "A locked source mapping must bind one or more unique nonblank source packet IDs.",
            details={"record_id": candidate.get("record_id")},
        )
    return {"path": path, "anchor": anchor, "sha256": digest} if _LOCKED_SOURCE_FIELD in (candidate.get("missing_fields") or []) else None


def _candidate_source(candidate: Mapping[str, Any]) -> str:
    source = candidate.get("full_description")
    return source if isinstance(source, str) else ""


def _domain_record(
    options: tuple[Any, ...],
    *,
    kind: str,
) -> dict[str, Any]:
    option_records: list[dict[str, Any]] = []
    for option in options:
        if isinstance(option, Mapping):
            record = deepcopy(dict(option))
        else:
            record = {
                "provider_value": str(option),
                "authority": "source_quote",
                "evidence": str(option),
            }
        if set(record) != {"provider_value", "authority", "evidence"}:
            raise _response_error(
                "COMMAND4_PROVIDER_FIELD_DOMAIN_INVALID",
                "A provider field option must contain only provider value, authority, and evidence.",
            )
        option_records.append(record)
    if not option_records and kind == "server_proven_not_applicable":
        option_records = [{
            "provider_value": COMMAND4_NOT_APPLICABLE_QUOTE,
            "authority": "not_applicable",
            "evidence": None,
        }]
    authorities = [record["authority"] for record in option_records]
    unique_authorities = list(dict.fromkeys(authorities))
    values = [record["provider_value"] for record in option_records]
    return {
        "options": values,
        "option_records": option_records,
        "kind": kind,
        "allowed_authorities": unique_authorities,
        "source_quote": "source_quote" in unique_authorities,
        "not_applicable": unique_authorities == ["not_applicable"],
        "bounded_interpretation": "bounded_interpretation" in unique_authorities,
    }


_OPTION_TOKEN_RE = re.compile(r"^c4opt_[A-Za-z0-9_-]{16}$")


def _provider_option_token(
    record_id: str,
    field: str,
    mechanics_sha256: str,
    option_record: Mapping[str, Any],
) -> str:
    """Derive one opaque, collision-resistant token for a sealed option."""

    if not isinstance(record_id, str) or not record_id.strip() or not isinstance(field, str) or not field.strip():
        raise _response_error(
            "COMMAND4_PROVIDER_FIELD_TOKEN_INVALID",
            "An option token requires a nonblank sealed record and field identity.",
        )
    if not _is_hash(mechanics_sha256):
        raise _response_error(
            "COMMAND4_PROVIDER_FIELD_TOKEN_INVALID",
            "An option token requires a lower-case mechanics hash.",
            details={"record_id": record_id, "field": field},
        )
    if not isinstance(option_record, Mapping) or set(option_record) != {"provider_value", "authority", "evidence"}:
        raise _response_error(
            "COMMAND4_PROVIDER_FIELD_TOKEN_INVALID",
            "An option token requires one exact option record.",
            details={"record_id": record_id, "field": field},
        )
    commitment = {
        "record_id": record_id,
        "field": field,
        "mechanics_sha256": mechanics_sha256,
        "option_record": deepcopy(dict(option_record)),
    }
    digest = hashlib.sha256(canonical_json(commitment).encode("utf-8")).digest()
    # Twelve digest bytes provide 96 bits of commitment while URL-safe base64
    # keeps the provider-facing token short and portable.  The full canonical
    # option record remains the server-side binding and is re-derived on use.
    encoded = base64.urlsafe_b64encode(digest[:12]).decode("ascii").rstrip("=")
    return "c4opt_" + encoded


def _domain_with_selection_tokens(
    candidate: Mapping[str, Any],
    field: str,
    domain: Mapping[str, Any],
) -> dict[str, Any]:
    record_id = candidate.get("record_id")
    identity = _field_domain_identity(candidate)
    option_records = domain.get("option_records")
    options = domain.get("options")
    if (
        not isinstance(record_id, str)
        or not isinstance(options, list)
        or not isinstance(option_records, list)
        or not options
        or [record.get("provider_value") for record in option_records if isinstance(record, Mapping)] != options
    ):
        raise _response_error(
            "COMMAND4_PROVIDER_FIELD_DOMAIN_INVALID",
            "A provider field domain cannot be tokenized without aligned option records.",
            details={"record_id": record_id, "field": field},
        )
    tokens = [
        _provider_option_token(record_id, field, identity["mechanics_sha256"], option_record)
        for option_record in option_records
    ]
    if len(tokens) != len(set(tokens)):
        raise _response_error(
            "COMMAND4_PROVIDER_FIELD_TOKEN_COLLISION",
            "Distinct options in one field produced the same opaque token.",
            details={"record_id": record_id, "field": field},
        )
    result = deepcopy(dict(domain))
    result["selection_tokens"] = tokens
    result["token_to_option"] = {
        token: deepcopy(option_record)
        for token, option_record in zip(tokens, option_records)
    }
    result["prompt_options"] = [
        {"token": token, "value": option_record["provider_value"]}
        for token, option_record in zip(tokens, option_records)
    ]
    return result


_ACTION_BINDING_KEYS = (
    "native_operation_source_binding",
    "native_source_binding",
    "constructed_forged_source_binding",
    "constructed_immortal_source_binding",
)


def _has_non_r1_binding(candidate: Mapping[str, Any]) -> bool:
    return any(isinstance(candidate.get(key), Mapping) for key in _ACTION_BINDING_KEYS)


def _has_structured_mechanics(candidate: Mapping[str, Any]) -> bool:
    return bool(authority_mechanics().get(candidate["record_id"])) or _has_non_r1_binding(candidate)


def _field_domain_identity(candidate: Mapping[str, Any]) -> dict[str, str]:
    """Re-derive the execution identity without reading the display card."""
    record_id = candidate["record_id"]
    mechanic = authority_mechanics().get(record_id)
    if mechanic is not None:
        source = _typed_source_identity(record_id, mechanic)
        if candidate.get("mechanics_source") != source:
            raise _response_error(
                "COMMAND4_PROVIDER_FIELD_DOMAIN_BINDING_INVALID",
                "The candidate is not bound to the current typed mechanic.",
                details={"record_id": record_id},
            )
        digest = source["typed_row_sha256"]
    else:
        binding = next((candidate[key] for key in _ACTION_BINDING_KEYS if isinstance(candidate.get(key), Mapping)), None)
        if binding is None:
            raise _response_error("LOCKED_MECHANICS_SOURCE_NOT_FOUND", "The ability has no typed mechanics.", details={"record_id": record_id})
        digest = sha256_json(binding)
    return {"record_id": record_id, "mechanics_sha256": digest}


def _provider_field_domain(candidate: Mapping[str, Any], field: str) -> dict[str, Any]:
    fields = _structured_fields_from_typed(candidate["record_id"], candidate)
    value = fields.get(field)
    if isinstance(value, str) and value.strip():
        option = {"provider_value": value, "authority": "typed_projection", "evidence": value}
        return _domain_with_selection_tokens(candidate, field, _domain_record((option,), kind="typed_projection"))
    raise _response_error(
        "COMMAND4_PROVIDER_FIELD_DOMAIN_MISSING",
        "The sealed mechanic supplies no value for this field.",
        details={"record_id": candidate.get("record_id"), "field": field},
    )


def _provider_field_domain_partition(candidates: list[Mapping[str, Any]]) -> dict[str, int]:
    counts = {
        "source_quote_provider_field_count": 0,
        "not_applicable_provider_field_count": 0,
        "bounded_interpretation_provider_field_count": 0,
    }
    for candidate in candidates:
        for field in _provider_authorable_fields(candidate):
            domain = _provider_field_domain(candidate, field)
            authorities = domain.get("allowed_authorities")
            if authorities == ["source_quote"]:
                counts["source_quote_provider_field_count"] += 1
            elif authorities == ["not_applicable"]:
                counts["not_applicable_provider_field_count"] += 1
            elif authorities in (["bounded_interpretation"], ["typed_projection"]):
                counts["bounded_interpretation_provider_field_count"] += 1
            else:
                raise _response_error(
                    "COMMAND4_PROVIDER_FIELD_DOMAIN_INVALID",
                    "A provider field domain has an unsupported authority partition.",
                    details={"record_id": candidate.get("record_id"), "field": field},
                )
    return counts


def _provider_field_partition(candidates: list[Mapping[str, Any]]) -> dict[str, int]:
    total = sum(len(_provider_authorable_fields(candidate)) for candidate in candidates)
    return {
        "total_provider_field_count": total,
        "deterministic_label_bound_field_count": 0,
        "unlabeled_provider_field_count": total,
    }


def build_command4_response_schema(prepared: Mapping[str, Any]) -> dict[str, Any]:
    """Build the exact per-workspace schema sent to the local provider.

    Only the conservative JSON-schema vocabulary accepted by the local runtime
    is used here.  The flat quote array is ordered by the sealed concatenation
    of candidate provider fields; the domain validator reconstructs all record
    and field identity server-side.
    """

    candidates = prepared.get("candidates")
    candidate_ids = prepared.get("candidate_ids")
    fields_by_id = prepared.get("provider_authorable_fields_by_record_id")
    domains_by_id = prepared.get("provider_field_domains_by_record_id")
    request_sha256 = prepared.get("request_sha256")
    source_workspace_sha256 = prepared.get("source_workspace_sha256")
    if (
        not isinstance(candidates, list)
        or not isinstance(candidate_ids, list)
        or len(candidates) != len(candidate_ids)
        or not isinstance(fields_by_id, Mapping)
        or not isinstance(domains_by_id, Mapping)
        or not _is_hash(request_sha256)
        or not _is_hash(source_workspace_sha256)
    ):
        raise FoundryError(
            "COMMAND4_RESPONSE_SCHEMA_BUILD_INVALID",
            "The prepared Command 4 authority is incomplete for dynamic response-schema construction.",
        )
    if any(not isinstance(record_id, str) or not record_id.strip() for record_id in candidate_ids):
        raise FoundryError(
            "COMMAND4_RESPONSE_SCHEMA_BUILD_INVALID",
            "The prepared candidate IDs must be unique nonblank strings.",
        )
    if len(candidate_ids) != len(set(candidate_ids)):
        raise FoundryError(
            "COMMAND4_RESPONSE_SCHEMA_BUILD_INVALID",
            "The prepared candidate IDs must be unique nonblank strings.",
        )
    if (
        set(fields_by_id) != set(candidate_ids)
        or set(domains_by_id) != set(candidate_ids)
    ):
        raise FoundryError(
            "COMMAND4_RESPONSE_SCHEMA_BUILD_INVALID",
            "The prepared response-schema projections must cover exactly the sealed candidate IDs.",
        )

    total_provider_field_count = 0
    selection_tokens: list[str] = []
    quote_prefix_items: list[dict[str, Any]] = []
    for candidate, record_id in zip(candidates, candidate_ids):
        if not isinstance(candidate, Mapping) or candidate.get("record_id") != record_id:
            raise FoundryError(
                "COMMAND4_RESPONSE_SCHEMA_BUILD_INVALID",
                "The prepared response-schema candidate order is not sealed.",
            )
        expected_fields = list(_provider_authorable_fields(candidate))
        if fields_by_id.get(record_id) != expected_fields:
            raise FoundryError(
                "COMMAND4_RESPONSE_SCHEMA_BUILD_INVALID",
                "The prepared response-schema field projection is stale.",
            )
        domains = domains_by_id.get(record_id)
        if not isinstance(domains, Mapping) or set(domains) != set(expected_fields):
            raise FoundryError(
                "COMMAND4_RESPONSE_SCHEMA_BUILD_INVALID",
                "The prepared response-schema token domains are stale.",
                details={"record_id": record_id},
            )
        for field in expected_fields:
            domain = domains.get(field)
            tokens = domain.get("selection_tokens") if isinstance(domain, Mapping) else None
            if (
                not isinstance(tokens, list)
                or not tokens
                or any(not isinstance(token, str) or not _OPTION_TOKEN_RE.fullmatch(token) for token in tokens)
            ):
                raise FoundryError(
                    "COMMAND4_RESPONSE_SCHEMA_BUILD_INVALID",
                    "The prepared response-schema token domain is invalid.",
                    details={"record_id": record_id, "field": field},
                )
            selection_tokens.extend(tokens)
            quote_prefix_items.append({
                "type": "string",
                "minLength": 1,
                "enum": list(tokens),
            })
        total_provider_field_count += len(expected_fields)
    eligible_loadout_ids, loadout_min_items, loadout_max_items = _signature_loadout_projection(
        candidates,
        error_code="COMMAND4_RESPONSE_SCHEMA_BUILD_INVALID",
    )
    if (
        "signature_loadout_eligible_record_ids" in prepared
        and prepared.get("signature_loadout_eligible_record_ids") != eligible_loadout_ids
    ) or (
        "signature_loadout_min_items" in prepared
        and prepared.get("signature_loadout_min_items") != loadout_min_items
    ) or (
        "signature_loadout_max_items" in prepared
        and prepared.get("signature_loadout_max_items") != loadout_max_items
    ):
        raise FoundryError(
            "COMMAND4_RESPONSE_SCHEMA_BUILD_INVALID",
            "The prepared signature-loadout domain is stale.",
            details={
                "eligible_action_count": len(eligible_loadout_ids),
                "min_items": loadout_min_items,
                "max_items": loadout_max_items,
            },
        )
    if len(selection_tokens) != len(set(selection_tokens)):
        raise FoundryError(
            "COMMAND4_PROVIDER_FIELD_TOKEN_COLLISION",
            "Opaque selection tokens must be globally unique across the sealed ledger.",
        )

    quotes_schema: dict[str, Any] = {
        "type": "array",
        "minItems": total_provider_field_count,
        "maxItems": total_provider_field_count,
    }
    if quote_prefix_items:
        # llama.cpp b10672's schema-to-grammar converter prefers ``items``
        # whenever both keywords are present.  The exact maxItems bound makes
        # prefixItems complete, so omit items for the nonempty tuple form.
        quotes_schema["prefixItems"] = quote_prefix_items
    # With no provider fields the exact minItems/maxItems of 0 already admit
    # only the empty array; ``items: false`` is equivalent but llama.cpp's
    # converter rejects it ("Unrecognized schema: false", build 25).
    if total_provider_field_count == 0:
        # Without ``items`` llama.cpp's converter emits a grammar for any
        # array and ignores maxItems 0: build 32's model wrote 16384 tokens of
        # quotes.  A constant empty array is the same domain and is enforced.
        quotes_schema = {"const": []}
    if prepared.get("fixed_quote_constants") is not None:
        fixed = prepared["fixed_quote_constants"]
        if any(len(item["enum"]) != 1 for item in quote_prefix_items) or fixed != [item["enum"][0] for item in quote_prefix_items]:
            raise FoundryError("COMMAND4_RESPONSE_SCHEMA_BUILD_INVALID", "Fixed quotes must equal every sealed singleton field in order.")
        # An enum containing one entire array has exactly the same domain as
        # the complete tuple of singleton enums, with no repeated tuple keys.
        quotes_schema = {"enum": [list(fixed)]}

    schema: dict[str, Any] = {
        "type": "object",
        "additionalProperties": False,
        "required": [
            "schema",
            "request_sha256",
            "source_workspace_sha256",
            "quotes",
            "signature_loadout_record_ids",
        ],
        "properties": {
            "schema": {"enum": [COMMAND4_PROVIDER_RESPONSE_SCHEMA]},
            "request_sha256": {"enum": [request_sha256]},
            "source_workspace_sha256": {"enum": [source_workspace_sha256]},
            "quotes": quotes_schema,
            "signature_loadout_record_ids": (
                # Fewer than 10 eligible actions: the validator requires every
                # one exactly once, so the answer is fixed.  A constant is
                # enforceable by llama.cpp; uniqueItems is not (a model repeated
                # an ID, build 26).
                {"const": list(eligible_loadout_ids)}
                if len(eligible_loadout_ids) < 10 and loadout_min_items == len(eligible_loadout_ids)
                else {
                    "type": "array",
                    "minItems": loadout_min_items,
                    "maxItems": loadout_max_items,
                    "uniqueItems": True,
                    "items": {"type": "string", "enum": eligible_loadout_ids},
                }
            ),
        },
    }
    try:
        schema_bytes = _json_bytes(schema)
        Draft202012Validator.check_schema(schema)
    except (TypeError, ValueError, SchemaError) as exc:
        raise FoundryError(
            "COMMAND4_RESPONSE_SCHEMA_BUILD_INVALID",
            "The dynamic Command 4 response schema is invalid.",
        ) from exc
    if len(schema_bytes) > MAX_LOCAL_RESPONSE_SCHEMA_BYTES:
        raise FoundryError(
            "COMMAND4_RESPONSE_SCHEMA_TOO_LARGE",
            "The dynamic Command 4 response schema exceeded its bounded schema limit.",
            details={"schema_bytes": len(schema_bytes), "max_schema_bytes": MAX_LOCAL_RESPONSE_SCHEMA_BYTES},
            status_code=413,
        )
    return schema


def _strict_resource_projection(candidate: Mapping[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    """Use the same typed price as the producer, not the sealed display text."""
    projection = _structured_fields_from_typed(candidate["record_id"], candidate)
    if not projection or projection.get("cost") is None:
        return None, "missing_structured_payment"
    return {
        field: projection[field]
        for field in ("resource_costs", "resource_gains", "resource_requirements", "resource_cost_options")
    }, None


def _command4_unauthorable_record_ids(candidates: list[Mapping[str, Any]]) -> frozenset[str]:
    """A non-R1 display-only operation without a complete source cannot be promoted."""
    return frozenset(
        candidate["record_id"] for candidate in candidates
        if candidate.get("native_operation_source_binding") and _provider_authorable_fields(candidate)
    )


def _prompt_candidate(
    candidate: Mapping[str, Any],
    *,
    locked_source: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    source = _candidate_source(candidate)
    action_type = _candidate_action_type(candidate)
    runtime_kind = _candidate_runtime_kind(candidate)
    if _LOCKED_SOURCE_FIELD in (candidate.get("missing_fields") or []) and locked_source is None:
        raise _response_error(
            "COMMAND4_LOCKED_SOURCE_INVALID",
            "A locked source candidate must use an independently resolved sealed source proof.",
            details={"record_id": candidate.get("record_id")},
        )
    locked_classification = {
        "runtime_kind": runtime_kind,
        "action_type": action_type,
        "bucket": _candidate_value(candidate, "bucket"),
    }
    if locked_source is not None:
        locked_classification["locked_source"] = locked_source
    return {
        "record_id": candidate.get("record_id"),
        "source_text": source,
        "mechanics_sha256": _field_domain_identity(candidate)["mechanics_sha256"],
        "locked_classification": locked_classification,
        "provider_authorable_fields": list(_provider_authorable_fields(candidate)),
    }


def _safe_prompt_candidate(
    candidate: Mapping[str, Any],
    *,
    locked_source: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    row = _prompt_candidate(candidate, locked_source=locked_source)
    if not isinstance(row.get("record_id"), str) or not row["record_id"].strip():
        raise FoundryError("COMMAND4_CANDIDATE_INVALID", "Every Command 4 candidate needs a nonblank record ID.")
    missing = candidate.get("missing_fields")
    if missing is not None and (
        not isinstance(missing, list)
        or any(not isinstance(value, str) or not value.strip() for value in missing)
    ):
        raise FoundryError("COMMAND4_CANDIDATE_INVALID", "Candidate missing fields must be a list of nonblank field names.")
    if _candidate_action_type(candidate) is None:
        raise FoundryError("COMMAND4_CANDIDATE_ACTION_TYPE_INVALID", "Every Command 4 candidate needs a deterministic action type or procedure label.")
    return row


def _compact_fixed_quote_prompt(payload: dict[str, Any]) -> dict[str, Any]:
    """Keep complete sources while avoiding redundant fixed-field values."""
    if len(_json_bytes(payload)) <= COMMAND4_MAX_REQUEST_BYTES // 2:
        return payload
    quotes: list[str] = []
    for row in payload["candidates"]:
        for field in row["provider_authorable_fields"]:
            options = row["provider_field_options"][field]
            if len(options) != 1:
                return payload
            quotes.append(options[0]["token"])
    return {
        "schema": "TianxiaFoundry.Command4ProviderAuthoringPrompt.v2",
        "project_id": payload["project_id"],
        "source_workspace_sha256": payload["source_workspace_sha256"],
        "candidate_mechanics_sha256": payload["candidate_mechanics_sha256"],
        "contract": {
            "response_top_level_keys": payload["contract"]["response_top_level_keys"],
            "quote_count": len(quotes),
            "signature_loadout": payload["contract"]["signature_loadout"],
            "signature_loadout_bounds": payload["contract"]["signature_loadout_bounds"],
            "rules": [
                "Copy response_constants.schema, request_sha256, and source_workspace_sha256 exactly.",
                "Copy quote_constants exactly into quotes. Every field has one sealed source-bound value; there is no field choice to make.",
                "Choose signature_loadout_record_ids using the full source_records table and the signature_loadout bounds. Preserve action/procedure classification.",
                "All source proofs, classifications, field mappings, and resource packets remain server-owned and are revalidated. Do not return or alter them.",
            ],
        },
        "quote_constants": quotes,
        "source_records": {
            "columns": ["record_id", "runtime_kind", "action_type", "source_text"],
            "rows": [[row["record_id"], row["locked_classification"]["runtime_kind"],
                      row["locked_classification"]["action_type"], row["source_text"]]
                     for row in payload["candidates"]],
        },
    }


def _validate_candidate_server_prerequisites(
    candidate: Mapping[str, Any],
    *,
    locked_source: Mapping[str, Any] | None = None,
) -> None:
    """Fail closed before authoring when sealed execution prerequisites are incomplete."""

    record_id = candidate.get("record_id")
    action_id = _candidate_value(candidate, "action_id")
    if not isinstance(action_id, str) or not action_id.strip():
        raise FoundryError(
            "COMMAND4_CANDIDATE_DERIVED_INVALID",
            "Every Command 4 candidate needs a deterministic action ID.",
            details={"record_id": record_id, "field": "action_id"},
        )
    if candidate.get("action_id") != action_id:
        raise FoundryError(
            "COMMAND4_CANDIDATE_DERIVED_INVALID",
            "The candidate action ID does not match its deterministic record identity.",
            details={"record_id": record_id, "field": "action_id"},
        )
    packet_ids = candidate.get("source_packet_ids")
    if (
        not isinstance(packet_ids, list)
        or not packet_ids
        or any(not isinstance(value, str) or not value.strip() for value in packet_ids)
        or len(packet_ids) != len(set(packet_ids))
    ):
        raise FoundryError(
            "COMMAND4_CANDIDATE_DERIVED_INVALID",
            "Every Command 4 candidate needs nonblank unique source packet IDs.",
            details={"record_id": record_id, "field": "source_packet_ids"},
        )
    action_type = _candidate_action_type(candidate)
    if not isinstance(action_type, str) or not action_type.strip():
        raise FoundryError(
            "COMMAND4_CANDIDATE_CLASSIFICATION_INVALID",
            "Every Command 4 candidate needs a locked runtime classification.",
            details={"record_id": record_id},
        )
    resources, resource_error = _strict_resource_projection(candidate)
    if resources is None or resource_error is not None:
        raise FoundryError(
            "COMMAND4_RESOURCE_PROJECTION_INVALID",
            "Resource transactions require a structured payment.",
            details={"record_id": record_id, "reason": resource_error},
        )
    if not authority_mechanics().get(record_id):
        _locked_source_mapping(candidate)
    if _LOCKED_SOURCE_FIELD in (candidate.get("missing_fields") or []) and locked_source is None:
        raise FoundryError(
            "COMMAND4_LOCKED_SOURCE_INVALID",
            "A locked source candidate must have an independently resolved sealed source proof.",
            details={"record_id": record_id},
        )

    missing = candidate.get("missing_fields")
    missing_fields = set(missing or [])
    known_execution = set(COMMAND4_EXECUTION_FIELDS)
    unsupported = missing_fields - known_execution - _SERVER_RESOLVED_MISSING_FIELDS
    if unsupported:
        raise FoundryError(
            "COMMAND4_CANDIDATE_SOURCE_AUTHORITY_MISSING",
            "A candidate with missing sealed source authority cannot be promoted by provider text.",
            details={"record_id": record_id, "missing_fields": sorted(unsupported)},
        )
    provider_authorable = set(_provider_authorable_fields(candidate))
    invalid_scalar_fields = {
        field
        for field in _PROVIDER_AUTHORABLE_FIELDS
        if candidate.get(field) is not None and not isinstance(candidate[field], str)
    }
    if invalid_scalar_fields:
        raise FoundryError(
            "COMMAND4_CANDIDATE_FIELDS_INVALID",
            "Provider-authorable candidate projections must be scalar text or absent.",
            details={"record_id": record_id, "fields": sorted(invalid_scalar_fields)},
        )
    unresolved = {
        field
        for field in _PROVIDER_AUTHORABLE_FIELDS
        if not _projection_is_resolved(_candidate_value(candidate, field))
    }
    if unresolved - provider_authorable and not _has_structured_mechanics(candidate):
        raise FoundryError(
            "COMMAND4_CANDIDATE_FIELDS_UNMARKED",
            "A null provider-authorable candidate field must be explicitly marked for source authoring.",
            details={"record_id": record_id, "fields": sorted(unresolved - provider_authorable)},
        )
    for field in _SERVER_CLASSIFICATION_FIELDS:
        value = _candidate_value(candidate, field)
        if not isinstance(value, str) or not value.strip():
            raise FoundryError(
                "COMMAND4_CANDIDATE_CLASSIFICATION_INVALID",
                "Locked classification fields must be server-resolved before provider authoring.",
                details={"record_id": record_id, "field": field},
            )


def _response_error(code: str, message: str, *, details: Any = None) -> FoundryError:
    return FoundryError(code, message, details=details)


def _raw_json_object(raw_response: str) -> bool:
    try:
        return isinstance(json.loads(raw_response), Mapping)
    except (TypeError, ValueError):
        return False


def _resolve_constructed_immortal_source_proof(
    db: Database,
    project_id: str,
    candidate: Mapping[str, Any],
    packets: Mapping[str, Mapping[str, Any]] | list[Mapping[str, Any]],
) -> dict[str, Any]:
    """Re-derive one Immortal Art binding and its exact creation packet proof.

    The same proof is needed when the Factory workspace is first assembled and
    when a detached Command 4 workspace is later consumed.  Keep the
    validation here so neither caller can promote a copied binding dictionary
    without rechecking the project-locked record and acquisition evidence.
    """

    record_id = candidate.get("record_id")
    packet_ids = candidate.get("source_packet_ids")
    if (
        not isinstance(packet_ids, list)
        or not packet_ids
        or any(not isinstance(packet_id, str) or not packet_id.strip() for packet_id in packet_ids)
        or len(packet_ids) != len(set(packet_ids))
    ):
        raise FoundryError(
            "COMMAND4_IMMORTAL_ACQUISITION_MISMATCH",
            "The Immortal Art must retain one or more unique creation packets.",
            details={"record_id": record_id},
        )

    packet_by_id: dict[str, Mapping[str, Any]] = {}
    if isinstance(packets, Mapping):
        packet_by_id = {
            str(packet_id): packet
            for packet_id, packet in packets.items()
            if isinstance(packet_id, str) and isinstance(packet, Mapping)
        }
    elif isinstance(packets, list):
        for packet in packets:
            if not isinstance(packet, Mapping):
                continue
            packet_id = packet.get("packet_id")
            if not isinstance(packet_id, str) or not packet_id.strip():
                continue
            if packet_id in packet_by_id:
                raise FoundryError(
                    "COMMAND4_IMMORTAL_ACQUISITION_MISMATCH",
                    "The Immortal Art creation packet registry contains a duplicate packet ID.",
                    details={"record_id": record_id, "packet_id": packet_id},
                )
            packet_by_id[packet_id] = packet
    else:
        raise FoundryError(
            "COMMAND4_IMMORTAL_ACQUISITION_MISMATCH",
            "The Immortal Art creation packet registry is unavailable.",
            details={"record_id": record_id},
        )

    # Keep the structural check adjacent to the authoritative validator.  A
    # plausible path/hash on a card is never enough to enter this proof path.
    _locked_source_mapping(candidate)
    constructed = validate_immortal_action_candidate(db, project_id, candidate)
    if not isinstance(constructed, Mapping):
        raise FoundryError(
            "COMMAND4_IMMORTAL_SOURCE_INVALID",
            "The Immortal Art lacks a rederived project-locked source binding.",
            details={"record_id": record_id},
        )
    source = constructed.get("source")
    if not isinstance(source, Mapping):
        raise FoundryError(
            "COMMAND4_IMMORTAL_SOURCE_INVALID",
            "The rederived Immortal Art source binding is malformed.",
            details={"record_id": record_id},
        )
    for packet_id in packet_ids:
        packet = packet_by_id.get(packet_id)
        if (
            not isinstance(packet, Mapping)
            or packet.get("record_id") != record_id
            or packet.get("record_hash") != candidate.get("record_hash")
            or packet.get("advancement_kind") != "immortal_art_creation"
        ):
            raise FoundryError(
                "COMMAND4_IMMORTAL_ACQUISITION_MISMATCH",
                "The Immortal Art must retain its exact creation packet and record commitment.",
                details={"record_id": record_id, "packet_id": packet_id},
            )
        evidence = packet.get("source_evidence")
        if (
            not isinstance(evidence, list)
            or len(evidence) != 1
            or not isinstance(evidence[0], Mapping)
            or any(
                evidence[0].get(key) != source[field]
                for key, field in (
                    ("source_path", "path"),
                    ("source_hash", "sha256"),
                    ("source_anchor", "anchor"),
                )
            )
        ):
            raise FoundryError(
                "COMMAND4_IMMORTAL_ACQUISITION_MISMATCH",
                "The creation packet must retain the Art's exact published-source identity.",
                details={"record_id": record_id, "packet_id": packet_id},
            )
    return {
        **deepcopy(dict(source)),
        "project_id": project_id,
        "source_packet_ids": list(packet_ids),
        "constructed_immortal_source_binding": deepcopy(dict(constructed)),
        "acquisition_packet_sha256": {
            packet_id: sha256_json(packet_by_id[packet_id])
            for packet_id in packet_ids
        },
    }


class Command4ProviderAuthoring:
    """Prepare and explicitly validate one bounded Command 4 authoring call."""

    max_request_bytes = COMMAND4_MAX_REQUEST_BYTES
    response_schema = COMMAND4_PROVIDER_RESPONSE_SCHEMA
    system_message = COMMAND4_SYSTEM_MESSAGE

    def __init__(
        self,
        db: Database | None = None,
        *,
        workspace_service: FactoryAuthoringWorkspaceService | Any | None = None,
        workspace_root: Path | None = None,
        authority_db: Database | None = None,
    ) -> None:
        self.workspace_service = workspace_service
        if self.workspace_service is None and db is not None:
            self.workspace_service = FactoryAuthoringWorkspaceService(db)
        self._fixed_workspace_root = Path(workspace_root).resolve() if workspace_root is not None else None
        # A detached (fixed-root) preparation still needs the authoritative
        # project store to re-verify Forge designs and Immortal Arts.
        self._authority_db = authority_db

    def _project_store_db(self) -> Any:
        return getattr(self.workspace_service, "db", None) or self._authority_db

    def _resolve_workspace(self, project_id: str) -> tuple[Path, dict[str, Any]]:
        if self.workspace_service is not None:
            status_method = getattr(self.workspace_service, "status", None)
            if not callable(status_method):
                raise FoundryError("COMMAND4_WORKSPACE_SERVICE_INVALID", "The Factory workspace service has no status reader.")
            status = status_method(project_id)
            if not isinstance(status, Mapping) or status.get("available") is not True:
                raise FoundryError("COMMAND4_WORKSPACE_NOT_READY", "The exact current sealed Factory workspace is not available.")
            root_value = status.get("workspace_path")
            if not isinstance(root_value, str) or not root_value:
                raise FoundryError("COMMAND4_WORKSPACE_PATH_INVALID", "The current Factory workspace pointer has no path.")
            root = Path(root_value).resolve()
            metadata = dict(status)
        elif self._fixed_workspace_root is not None:
            root = self._fixed_workspace_root
            metadata = {"available": True, "workspace_path": str(root)}
        else:
            raise FoundryError("COMMAND4_WORKSPACE_SERVICE_REQUIRED", "A sealed Factory workspace reader is required.")
        if not root.is_dir():
            raise FoundryError("COMMAND4_WORKSPACE_MISSING", "The current sealed Factory workspace directory is missing.")
        manifest_path = root / "Workspace_Manifest.json"
        if manifest_path.is_file():
            try:
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                raise FoundryError("COMMAND4_WORKSPACE_MANIFEST_INVALID", "The current Factory workspace manifest is invalid.") from exc
            if manifest.get("workspace_status") != "FACTORY_COMMAND_1_TO_4_WORKSPACE_COMPLETE":
                raise FoundryError("COMMAND4_WORKSPACE_STATUS_INVALID", "The Factory workspace is not sealed at the Command 1–4 boundary.")
        else:
            raise FoundryError("COMMAND4_WORKSPACE_MANIFEST_MISSING", "The sealed Factory workspace manifest is missing.")
        sums_path = root / "SHA256SUMS.txt"
        if sums_path.is_file():
            _verify_workspace_checksums(root)
        else:
            raise FoundryError("COMMAND4_WORKSPACE_CHECKSUMS_MISSING", "The sealed Factory workspace checksum ledger is missing.")
        calculated = _workspace_sha256(root)
        declared = metadata.get("workspace_sha256")
        if declared is not None and declared != calculated:
            raise FoundryError(
                "COMMAND4_WORKSPACE_STALE",
                "The current Factory workspace changed after it was sealed.",
                details={"declared": declared, "actual": calculated},
            )
        metadata["workspace_sha256"] = calculated
        metadata["workspace_path"] = str(root)
        return root, metadata

    @staticmethod
    def _load_candidate_surface_document(root: Path) -> dict[str, Any]:
        path = root / "Command_4" / "Complete_Action_Surface.json"
        if not path.is_file():
            raise FoundryError(
                "COMMAND4_CANDIDATE_LEDGER_MISSING",
                "The sealed Command 4 complete action surface is missing.",
            )
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise FoundryError(
                "COMMAND4_CANDIDATE_LEDGER_INVALID",
                "The sealed Command 4 complete action surface is invalid.",
            ) from exc
        if not isinstance(document, Mapping) or document.get("schema_version") != "TianxiaFoundry.Command4CompleteActionSurface.v1":
            raise FoundryError(
                "COMMAND4_CANDIDATE_LEDGER_SCHEMA_INVALID",
                "The sealed Command 4 complete action surface schema is unsupported.",
            )
        return deepcopy(dict(document))

    @staticmethod
    def _load_candidate_ledger(document: Mapping[str, Any]) -> list[dict[str, Any]]:
        rows = document.get("unresolved")
        if not isinstance(rows, list):
            raise FoundryError(
                "COMMAND4_CANDIDATE_LEDGER_INVALID",
                "The sealed Command 4 unresolved candidate ledger must be an array.",
            )
        ids: set[str] = set()
        for row in rows:
            if not isinstance(row, Mapping):
                raise FoundryError(
                    "COMMAND4_CANDIDATE_LEDGER_INVALID",
                    "The sealed Command 4 unresolved candidate ledger contains a non-object row.",
                )
            record_id = row.get("record_id")
            if not isinstance(record_id, str) or not record_id.strip() or record_id in ids:
                raise FoundryError(
                    "COMMAND4_CANDIDATE_LEDGER_INVALID",
                    "The sealed Command 4 unresolved candidate IDs must be unique and nonblank.",
                )
            ids.add(record_id)
        return [deepcopy(dict(row)) for row in rows]

    @staticmethod
    def _load_rules_packets(root: Path) -> dict[str, Mapping[str, Any]]:
        path = root / "Command_2" / "Rules_Selection_Packets.json"
        if not path.is_file():
            raise FoundryError(
                "COMMAND4_LOCKED_SOURCE_PACKETS_MISSING",
                "The sealed Command 2 rules-selection packet authority is missing.",
            )
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise FoundryError(
                "COMMAND4_LOCKED_SOURCE_PACKETS_INVALID",
                "The sealed Command 2 rules-selection packet authority is invalid.",
            ) from exc
        if not isinstance(document, Mapping) or not isinstance(document.get("packets"), list) or not document["packets"]:
            raise FoundryError(
                "COMMAND4_LOCKED_SOURCE_PACKETS_INVALID",
                "The sealed Command 2 rules-selection packet authority has no packet list.",
            )
        packets: dict[str, Mapping[str, Any]] = {}
        for packet in document["packets"]:
            if not isinstance(packet, Mapping):
                raise FoundryError(
                    "COMMAND4_LOCKED_SOURCE_PACKETS_INVALID",
                    "The sealed Command 2 packet list contains a non-object row.",
                )
            packet_id = packet.get("packet_id")
            if not isinstance(packet_id, str) or not packet_id.strip() or packet_id in packets:
                raise FoundryError(
                    "COMMAND4_LOCKED_SOURCE_PACKETS_INVALID",
                    "The sealed Command 2 packet IDs must be unique and nonblank.",
                )
            packets[packet_id] = packet
        return packets

    def _resolve_locked_source_proof(
        self,
        root: Path,
        candidate: Mapping[str, Any],
        packets: Mapping[str, Mapping[str, Any]],
        native_operation_context: Mapping[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        """Verify acquisition and resolve the server-owned mechanics identity."""

        if _LOCKED_SOURCE_FIELD not in (candidate.get("missing_fields") or []):
            return None
        if _has_non_r1_binding(candidate):
            _locked_source_mapping(candidate)
        record_id = candidate.get("record_id")
        packet_ids = candidate.get("source_packet_ids")
        if (
            not isinstance(packet_ids, list) or not packet_ids
            or any(not isinstance(packet_id, str) or not packet_id.strip() for packet_id in packet_ids)
            or len(packet_ids) != len(set(packet_ids))
        ):
            raise FoundryError(
                "COMMAND4_LOCKED_SOURCE_INVALID",
                "A locked source candidate must bind one or more source packets.",
                details={"record_id": record_id},
            )
        if candidate.get("native_operation_source_binding") is not None:
            operation = validate_native_operation_candidate(Path(__file__).resolve().parents[1], candidate)
            if native_operation_context is None:
                raise FoundryError("COMMAND4_NATIVE_OPERATION_CONTEXT_MISSING", "An operation requires independently verified project acquisition history.")
            parent = native_operation_context["parent_records"].get(operation["parent_record_id"])
            for packet_id in packet_ids:
                packet = packets.get(packet_id)
                event = native_operation_context["events"].get((packet or {}).get("event_id"))
                if not isinstance(packet, Mapping) or not isinstance(event, Mapping) or not isinstance(parent, Mapping):
                    raise FoundryError("COMMAND4_NATIVE_OPERATION_ACQUISITION_MISSING", "An operation must retain its actual parent acquisition event and locked record.")
                validate_operation_acquisition(candidate, packet, event, parent)
            return {
                **operation["parent_binding"]["source"],
                "source_packet_ids": list(packet_ids),
                "native_operation_source_binding": operation,
                "parent_record_id": operation["parent_record_id"],
                "verified_project_event_head": native_operation_context["event_head"],
                "acquisition_packet_sha256": {pid: sha256_json(packets[pid]) for pid in packet_ids},
            }
        if candidate.get("constructed_forged_source_binding") is not None:
            db = self._project_store_db()
            if db is None:
                raise FoundryError("COMMAND4_FORGED_SOURCE_CONTEXT_MISSING", "Forge verification requires the authoritative project store.")
            build_request = json.loads((root / "Command_1" / "Build_Request.json").read_text(encoding="utf-8"))
            project_id = build_request.get("project_id")
            if not isinstance(project_id, str) or not project_id:
                raise FoundryError("COMMAND4_FORGED_SOURCE_CONTEXT_MISSING", "The sealed workspace has no project identity.")
            constructed = validate_forged_action_candidate(db, project_id, candidate)
            for packet_id in packet_ids:
                packet = packets.get(packet_id)
                if not isinstance(packet, Mapping) or packet.get("record_id") != record_id or packet.get("record_hash") != candidate.get("record_hash") or packet.get("advancement_kind") != "forged_technique_creation":
                    raise FoundryError("COMMAND4_FORGED_ACQUISITION_MISMATCH", "The Forge design must retain its exact creation packet and record commitment.", details={"record_id": record_id, "packet_id": packet_id})
                evidence = packet.get("source_evidence")
                source = constructed["source"]
                if not isinstance(evidence, list) or len(evidence) != 1 or not isinstance(evidence[0], Mapping) or any(evidence[0].get(key) != source[field] for key, field in (("source_path", "path"), ("source_hash", "sha256"), ("source_anchor", "anchor"))):
                    raise FoundryError("COMMAND4_FORGED_ACQUISITION_MISMATCH", "The creation packet must retain the Forge design's exact source identity.", details={"record_id": record_id, "packet_id": packet_id})
            return {**constructed["source"], "source_packet_ids": list(packet_ids), "constructed_forged_source_binding": constructed, "acquisition_packet_sha256": {pid: sha256_json(packets[pid]) for pid in packet_ids}}
        if candidate.get("constructed_immortal_source_binding") is not None:
            db = self._project_store_db()
            if db is None:
                raise FoundryError("COMMAND4_IMMORTAL_SOURCE_CONTEXT_MISSING", "Immortal Art verification requires the authoritative project store.")
            build_request = json.loads((root / "Command_1" / "Build_Request.json").read_text(encoding="utf-8"))
            project_id = build_request.get("project_id")
            if not isinstance(project_id, str) or not project_id:
                raise FoundryError("COMMAND4_IMMORTAL_SOURCE_CONTEXT_MISSING", "The sealed workspace has no project identity.")
            return _resolve_constructed_immortal_source_proof(
                db,
                project_id,
                candidate,
                packets,
            )
        native = validate_native_path_candidate(Path(__file__).resolve().parents[1], candidate)
        if native is not None:
            # A level-event packet proves acquisition provenance, not an Aspect
            # heading. Preserve it while independently authenticating native
            # mechanics against the server-owned Path index.
            for packet_id in packet_ids:
                if not isinstance(packets.get(packet_id), Mapping):
                    raise FoundryError(
                        "COMMAND4_LOCKED_SOURCE_PACKET_MISSING",
                        "A native source candidate references an unknown acquisition packet.",
                        details={"record_id": record_id, "packet_id": packet_id},
                    )
            return {
                **native["source"],
                "source_packet_ids": list(packet_ids),
                "native_source_binding": native,
                "acquisition_packet_sha256": {pid: sha256_json(packets[pid]) for pid in packet_ids},
            }
        mechanic = authority_mechanics().get(record_id)
        if mechanic is None:
            raise FoundryError("LOCKED_MECHANICS_SOURCE_NOT_FOUND", "The ability has no typed mechanics.", details={"record_id": record_id})
        if any(issue.get("code") in {"LOCKED_MECHANICS_OWNER_MISMATCH", "LOCKED_MECHANICS_SOURCE_AMBIGUOUS_OR_OWNER_INVALID"}
               for issue in candidate.get("diagnostics", [])) or not _owns_packet_record(
            record_id, candidate.get("parent_sphere_id"), mechanic, packet_ids, packets
        ):
            raise FoundryError("LOCKED_MECHANICS_OWNER_MISMATCH", "The character has no matching ability acquisition.", details={"record_id": record_id})
        return _typed_source_identity(record_id, mechanic)

    def _locked_source_proofs(self, root: Path, candidates: list[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
        locked = []
        proofs = {}
        for candidate in candidates:
            record_id = candidate["record_id"]
            if _LOCKED_SOURCE_FIELD in (candidate.get("missing_fields") or []):
                locked.append(candidate)
                continue
            if _has_non_r1_binding(candidate) and record_id not in authority_mechanics():
                continue
            _field_domain_identity(candidate)
            proofs[record_id] = deepcopy(candidate["mechanics_source"])
            fields = _structured_fields_from_typed(record_id, candidate)
            if not fields or any(
                candidate.get(field) != value
                for field, value in fields.items()
                if field not in candidate.get("missing_fields", [])
            ):
                raise FoundryError(
                    "COMMAND4_PROVIDER_FIELD_DOMAIN_BINDING_INVALID",
                    "The sealed candidate does not match its typed projection.",
                    details={"record_id": record_id},
                )
        if not locked:
            return proofs
        packets = self._load_rules_packets(root)
        operation_context = None
        operation_candidates = [row for row in candidates if row.get("native_operation_source_binding") is not None]
        if operation_candidates:
            from project_store.service import ProjectStore
            db = getattr(self.workspace_service, "db", None)
            if db is None:
                raise FoundryError("COMMAND4_NATIVE_OPERATION_CONTEXT_MISSING", "Native operations require the authoritative project store.")
            request = json.loads((root / "Command_1" / "Build_Request.json").read_text(encoding="utf-8"))
            projects = ProjectStore(db)
            project_id = request.get("project_id")
            project = projects.get_project(project_id)
            if project.get("revision") != request.get("project_revision"):
                raise FoundryError("COMMAND4_NATIVE_OPERATION_PROJECT_CHANGED", "The operation workspace must match the current project revision.")
            chain = projects.verify_chain(project_id)
            if chain.get("valid") is not True:
                raise FoundryError("COMMAND4_NATIVE_OPERATION_CHAIN_INVALID", "Native operation acquisition requires a valid project event chain.")
            parents = {validate_native_operation_candidate(Path(__file__).resolve().parents[1], row)["parent_record_id"] for row in operation_candidates}
            with db.connection() as conn:
                parent_records = {parent: projects._resolve_locked_record(conn, project_id, parent) for parent in parents}
            operation_context = {"events": {event["event_id"]: event for event in projects.timeline(project_id)}, "parent_records": parent_records, "event_head": chain["latest_event_hash"]}
        for candidate in locked:
            record_id = candidate.get("record_id")
            if not isinstance(record_id, str):
                raise FoundryError("COMMAND4_LOCKED_SOURCE_INVALID", "A locked source candidate must have a record ID.")
            proof = self._resolve_locked_source_proof(root, candidate, packets, native_operation_context=operation_context)
            if proof is not None:
                proofs[record_id] = proof
        return proofs

    def _load_candidates(self, root: Path) -> list[dict[str, Any]]:
        path = root / "Command_4" / "Action_Authoring_Candidates.json"
        if not path.is_file():
            raise FoundryError("COMMAND4_CANDIDATES_MISSING", "The sealed Command 4 candidate document is missing.")
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise FoundryError("COMMAND4_CANDIDATES_INVALID", "The sealed Command 4 candidate document is invalid.") from exc
        if not isinstance(document, Mapping) or document.get("schema_version") != ACTION_CANDIDATES_SCHEMA:
            raise FoundryError("COMMAND4_CANDIDATES_SCHEMA_INVALID", "The sealed Command 4 candidate schema is unsupported.")
        rows = document.get("candidates")
        if not isinstance(rows, list) or not rows:
            raise FoundryError("COMMAND4_CANDIDATES_EMPTY", "The sealed Command 4 candidate set is empty.")
        materialized = [deepcopy(dict(row)) for row in rows if isinstance(row, Mapping)]
        if len(materialized) != len(rows):
            raise FoundryError("COMMAND4_CANDIDATES_INVALID", "The sealed Command 4 candidate set contains a non-object row.")
        ids = [row.get("record_id") for row in materialized]
        if any(not isinstance(record_id, str) or not record_id.strip() for record_id in ids) or len(set(ids)) != len(ids):
            raise FoundryError("COMMAND4_CANDIDATES_INVALID", "The sealed Command 4 candidate IDs must be unique and nonblank.")
        for candidate in materialized:
            missing = candidate.get("missing_fields")
            if missing is not None and (
                not isinstance(missing, list)
                or any(not isinstance(value, str) or not value.strip() for value in missing)
            ):
                raise FoundryError(
                    "COMMAND4_CANDIDATE_INVALID",
                    "Candidate missing fields must be a list of nonblank field names.",
                    details={"record_id": candidate.get("record_id")},
                )
        surface_document = self._load_candidate_surface_document(root)
        ledger = self._load_candidate_ledger(surface_document)
        ledger_ids = [str(row["record_id"]) for row in ledger]
        legacy_untyped_surface = "procedures" not in surface_document and "actions" in surface_document
        surface_has_ready_rows = any(
            isinstance(surface_document.get(key), list) and bool(surface_document.get(key))
            for key in ("actions", "procedures")
        )
        expected_unresolved_ids = (
            [
                str(row["record_id"])
                for row in materialized
                if row.get("missing_fields")
            ]
            if surface_has_ready_rows
            else ids
        )
        if ledger_ids != expected_unresolved_ids:
            raise FoundryError(
                "COMMAND4_CANDIDATE_LEDGER_MISMATCH",
                "The sealed unresolved ledger must be the exact ordered subset of candidates with missing fields.",
                details={"expected_unresolved_ids": expected_unresolved_ids, "ledger_ids": ledger_ids},
            )
        candidate_by_id = {str(row["record_id"]): row for row in materialized}
        for ledger_row in ledger:
            candidate = candidate_by_id.get(str(ledger_row["record_id"]))
            if candidate is None:
                raise FoundryError(
                    "COMMAND4_CANDIDATE_LEDGER_MISMATCH",
                    "The unresolved ledger contains a record absent from the candidate document.",
                    details={"record_id": ledger_row.get("record_id")},
                )
            expected_action_id = _candidate_value(candidate, "action_id")
            if ledger_row.get("action_id") != expected_action_id:
                raise FoundryError(
                    "COMMAND4_CANDIDATE_LEDGER_MISMATCH",
                    "The unresolved ledger action identity does not match its candidate.",
                    details={"record_id": candidate.get("record_id")},
                )
            candidate_missing = candidate.get("missing_fields") or []
            ledger_missing = ledger_row.get("missing_fields")
            if not isinstance(ledger_missing, list) or ledger_missing != candidate_missing:
                raise FoundryError(
                    "COMMAND4_CANDIDATE_LEDGER_MISMATCH",
                    "The unresolved ledger missing-field projection does not match its candidate.",
                    details={"record_id": candidate.get("record_id")},
                )

        excluded_ids = _command4_unauthorable_record_ids(materialized)
        unresolved_id_set = set(expected_unresolved_ids)
        ready_ids = [
            record_id
            for record_id in ids
            if record_id not in unresolved_id_set and record_id not in excluded_ids
        ]
        surface_rows: list[tuple[str, Mapping[str, Any]]] = []
        for key in ("actions", "procedures"):
            rows = surface_document.get(key, [])
            if not isinstance(rows, list):
                raise FoundryError(
                    "COMMAND4_CANDIDATE_LEDGER_MISMATCH",
                    "The sealed complete action surface must contain an array for every ready runtime kind.",
                    details={"field": key},
                )
            for row in rows:
                if not isinstance(row, Mapping):
                    raise FoundryError(
                        "COMMAND4_CANDIDATE_LEDGER_MISMATCH",
                        "The sealed complete action surface contains a non-object ready row.",
                        details={"field": key},
                    )
                surface_rows.append((key, row))
        surface_ready_ids: list[str] = []
        surface_rows_by_id: dict[str, tuple[str, Mapping[str, Any], str]] = {}
        for container_key, row in surface_rows:
            record_id = row.get("record_id")
            if not isinstance(record_id, str) or not record_id.strip() or record_id in surface_rows_by_id:
                raise FoundryError(
                    "COMMAND4_CANDIDATE_LEDGER_MISMATCH",
                    "The sealed complete action surface ready IDs must be unique and nonblank.",
                    details={"record_id": record_id},
                )
            if record_id not in ready_ids:
                raise FoundryError(
                    "COMMAND4_CANDIDATE_LEDGER_MISMATCH",
                    "The sealed complete action surface contains an unresolved or unknown ready row.",
                    details={"record_id": record_id},
                )
            candidate = candidate_by_id[record_id]
            expected_runtime_kind = _candidate_runtime_kind(candidate)
            container_runtime_kind = "procedure" if container_key == "procedures" else "action"
            declared_runtime_kind = row.get("runtime_kind")
            runtime_kind = (
                declared_runtime_kind
                if isinstance(declared_runtime_kind, str)
                else expected_runtime_kind
            )
            if not legacy_untyped_surface and (
                expected_runtime_kind != container_runtime_kind
                or runtime_kind != container_runtime_kind
            ):
                raise FoundryError(
                    "COMMAND4_CANDIDATE_LEDGER_MISMATCH",
                    "A typed ready surface row must be stored in its matching runtime-kind container.",
                    details={"record_id": record_id, "field": container_key},
                )
            surface_ready_ids.append(record_id)
            surface_rows_by_id[record_id] = (container_key, row, runtime_kind)
        if set(surface_ready_ids) != set(ready_ids):
            raise FoundryError(
                "COMMAND4_CANDIDATE_LEDGER_MISMATCH",
                "The sealed complete action surface must retain every ready candidate exactly once.",
                details={"expected_ready_ids": ready_ids, "surface_ready_ids": surface_ready_ids},
            )
        for key in ("actions", "procedures"):
            actual_ids = [
                record_id
                for record_id in surface_ready_ids
                if surface_rows_by_id[record_id][0] == key
            ]
            if legacy_untyped_surface:
                # The pre-typed producer emitted every executable row under
                # ``actions`` and omitted ``procedures``.  That absence is
                # the only compatibility marker; retain its full canonical
                # order while typed surfaces remain container-bound below.
                expected_ids = ready_ids if key == "actions" else []
            else:
                expected_runtime_kind = "procedure" if key == "procedures" else "action"
                expected_ids = [
                    record_id
                    for record_id in ready_ids
                    if _candidate_runtime_kind(candidate_by_id[record_id]) == expected_runtime_kind
                ]
            if actual_ids != expected_ids:
                raise FoundryError(
                    "COMMAND4_CANDIDATE_LEDGER_MISMATCH",
                    "Each typed ready surface array must retain its canonical filtered order.",
                    details={"field": key, "expected_ids": expected_ids, "actual_ids": actual_ids},
                )
        # Authenticate the typed row before comparing ready fields to its live projection.
        locked_source_proofs = self._locked_source_proofs(
            root,
            [row for row in materialized if row["record_id"] not in excluded_ids],
        )
        for record_id in ready_ids:
            _, surface_row, runtime_kind = surface_rows_by_id[record_id]
            _validate_sealed_ready_candidate(candidate_by_id[record_id], surface_row, runtime_kind=runtime_kind)

        # Keep the full candidate order; display-only native operations do not enter the authoring domain.
        for row in materialized:
            proof = locked_source_proofs.get(str(row["record_id"]))
            if row["record_id"] in excluded_ids:
                continue
            _safe_prompt_candidate(row, locked_source=proof)
            _validate_candidate_server_prerequisites(row, locked_source=proof)
        return [row for row in materialized if row["record_id"] not in excluded_ids]

    def prepare(self, project_id: str) -> dict[str, Any]:
        """Build a deterministic provider prompt without making a provider call."""

        if not isinstance(project_id, str) or not project_id.strip():
            raise FoundryError("COMMAND4_PROJECT_ID_INVALID", "A nonblank project ID is required.")
        root, metadata = self._resolve_workspace(project_id)
        candidates = self._load_candidates(root)
        signature_loadout_ids, signature_loadout_min_items, signature_loadout_max_items = _signature_loadout_projection(
            candidates,
            error_code="COMMAND4_SIGNATURE_LOADOUT_DOMAIN_INVALID",
        )
        locked_source_proofs = self._locked_source_proofs(root, candidates)
        provider_field_partition = _provider_field_partition(candidates)
        identities = {row["record_id"]: _field_domain_identity(row) for row in candidates}
        mechanics_hashes = {key: value["mechanics_sha256"] for key, value in identities.items()}
        provider_field_domains = {
            str(row["record_id"]): {
                field: _provider_field_domain(row, field)
                for field in _provider_authorable_fields(row)
            }
            for row in candidates
        }
        token_owners: dict[str, tuple[str, str]] = {}
        for record_id, domains in provider_field_domains.items():
            for field, domain in domains.items():
                tokens = domain.get("selection_tokens") if isinstance(domain, Mapping) else None
                if not isinstance(tokens, list) or any(
                    not isinstance(token, str) or not _OPTION_TOKEN_RE.fullmatch(token)
                    for token in tokens
                ):
                    raise FoundryError(
                        "COMMAND4_PROVIDER_FIELD_TOKEN_INVALID",
                        "Every provider field option must have a valid opaque selection token.",
                        details={"record_id": record_id, "field": field},
                    )
                for token in tokens:
                    if token in token_owners:
                        raise FoundryError(
                            "COMMAND4_PROVIDER_FIELD_TOKEN_COLLISION",
                            "Opaque selection tokens must be globally unique across the sealed ledger.",
                            details={"record_id": record_id, "field": field},
                        )
                    token_owners[token] = (record_id, field)
        provider_field_domain_bindings = {
            record_id: {
                **identities[record_id],
                "fields": {
                    field: list(domain["options"])
                    for field, domain in domains.items()
                },
                "option_records": {
                    field: deepcopy(domain["option_records"])
                    for field, domain in domains.items()
                },
                "selection_tokens": {
                    field: list(domain["selection_tokens"])
                    for field, domain in domains.items()
                },
                "token_to_option": {
                    field: deepcopy(domain["token_to_option"])
                    for field, domain in domains.items()
                },
            }
            for record_id, domains in provider_field_domains.items()
        }
        provider_field_domain_partition = _provider_field_domain_partition(candidates)
        prompt_candidates: list[dict[str, Any]] = []
        for row in candidates:
            record_id = str(row["record_id"])
            prompt_row = _safe_prompt_candidate(
                row,
                locked_source=locked_source_proofs.get(record_id),
            )
            prompt_row["provider_field_options"] = {
                field: deepcopy(provider_field_domains[record_id][field]["prompt_options"])
                for field in _provider_authorable_fields(row)
            }
            prompt_candidates.append(prompt_row)
        prompt_payload = {
            "schema": "TianxiaFoundry.Command4ProviderAuthoringPrompt.v1",
            "project_id": project_id,
            "source_workspace_sha256": metadata["workspace_sha256"],
            "candidate_mechanics_sha256": sha256_json(mechanics_hashes),
            "contract": {
                "response_top_level_keys": [
                    "schema",
                    "request_sha256",
                    "source_workspace_sha256",
                    "quotes",
                    "signature_loadout_record_ids",
                ],
                "quote_count": provider_field_partition["total_provider_field_count"],
                "quote_order": "Concatenate each candidate's provider_authorable_fields in the exact candidate list order; emit one quote per field, with no record or field names; empty rows contribute zero quotes.",
                "field_value": "Each quotes item must exactly equal one supplied opaque token for its sealed position; provider_field_options pairs each token with its exact allowed value, and the server maps tokens to sealed option packets.",
                "provider_authorable_fields": "For each candidate, the listed provider_authorable_fields are the exact positions contributed to the flat quotes array; provider_field_options gives ordered token/value pairs for each position; an empty list contributes no quote.",
                "typed_domain_binding": "Select only an option supplied by the server for this record and field.",
                "not_applicable_token": COMMAND4_NOT_APPLICABLE_QUOTE,
                "server_locked_fields": sorted(_SERVER_CLASSIFICATION_FIELDS),
                "server_derived_fields": sorted(_DERIVED_FIELDS),
                "signature_loadout": (
                    "Choose only distinct eligible action record IDs: 10–14 when available; all eligible actions "
                    "when fewer than 10, exactly once. Procedures, passive, and basic records are not eligible."
                ),
                "signature_loadout_bounds": {
                    "eligible_action_count": len(signature_loadout_ids),
                    "min_items": signature_loadout_min_items,
                    "max_items": signature_loadout_max_items,
                },
                "rules": [
                    "Copy response_constants.schema, request_sha256, and source_workspace_sha256 exactly into the matching response fields; use quote_count only to size quotes.",
                    "Return exactly response_constants.quote_count strings in quotes, in the concatenated candidate/field order; do not return records, record IDs, source hashes, or field names.",
                    "Every quote must be one exact supplied opaque token for its position; return the token, not its paired value or source mechanics.",
                    "The token is the only response identity; do not return source values, the not_applicable_token, record IDs, source hashes, field names, authority, or evidence.",
                    "Use a token only at the position where it is supplied; the server assigns field names and authority/evidence.",
                    "Known candidate fields, classification, IDs, source packets, and resources are server-assembled; never echo them.",
                    "Do not add state names, resources, numeric/dice/DC/CL quantities, or cross-record evidence.",
                    "Preserve the locked procedure classification; never return a procedure as an action.",
                ],
            },
            "candidates": prompt_candidates,
        }
        prompt_payload = _compact_fixed_quote_prompt(prompt_payload)
        # ``request_sha256`` is the hash of the immutable contract payload
        # before adding this small constants echo.  Including the hash inside
        # the bytes being hashed would be a cryptographic self-reference; the
        # provider receives the resulting value explicitly and the transport
        # still binds the final wire bytes separately via provider_request_sha256.
        request_sha256 = sha256_bytes(canonical_json(prompt_payload).encode("utf-8"))
        legacy_prompt_payload = deepcopy(prompt_payload)
        legacy_contract = legacy_prompt_payload.get("contract")
        if not isinstance(legacy_contract, Mapping):
            raise FoundryError(
                "COMMAND4_REQUEST_CONTRACT_INVALID",
                "The sealed Command 4 prompt contract cannot produce a legacy compatibility identity.",
            )
        legacy_contract["signature_loadout"] = _LEGACY_SIGNATURE_LOADOUT_CONTRACT
        legacy_contract.pop("signature_loadout_bounds", None)
        legacy_provider_request_sha256 = sha256_bytes(
            canonical_json(legacy_prompt_payload).encode("utf-8")
        )
        prompt_payload["response_constants"] = {
            "schema": self.response_schema,
            "request_sha256": request_sha256,
            "source_workspace_sha256": metadata["workspace_sha256"],
            "quote_count": provider_field_partition["total_provider_field_count"],
            "selection_token_prefix": "c4opt_",
            "not_applicable_token": COMMAND4_NOT_APPLICABLE_QUOTE,
        }
        prompt_text = canonical_json(prompt_payload)
        prepared_authority = {
            "candidates": candidates,
            "candidate_ids": [str(row["record_id"]) for row in candidates],
            "provider_authorable_fields_by_record_id": {
                str(row["record_id"]): list(_provider_authorable_fields(row)) for row in candidates
            },
            "provider_field_domains_by_record_id": provider_field_domains,
            "provider_field_domain_bindings_by_record_id": provider_field_domain_bindings,
            "request_sha256": request_sha256,
            "source_workspace_sha256": metadata["workspace_sha256"],
            "signature_loadout_eligible_record_ids": list(signature_loadout_ids),
            "signature_loadout_min_items": signature_loadout_min_items,
            "signature_loadout_max_items": signature_loadout_max_items,
        }
        if "quote_constants" in prompt_payload:
            prepared_authority["fixed_quote_constants"] = prompt_payload["quote_constants"]
        response_schema = build_command4_response_schema(prepared_authority)
        request_bytes = canonical_command4_wire_bytes(
            prompt_text,
            system_message=self.system_message,
            temperature=0,
            response_schema=response_schema,
            response_schema_name=COMMAND4_PROVIDER_RESPONSE_SCHEMA_NAME,
            response_schema_max_output_tokens=LOCAL_COMMAND4_MAX_OUTPUT_TOKENS,
        )
        if len(request_bytes) > self.max_request_bytes:
            raise FoundryError(
                "COMMAND4_PROVIDER_REQUEST_TOO_LARGE",
                "The compact Command 4 authoring request exceeds its exact canonical wire cap.",
                details={"request_bytes": len(request_bytes), "max_request_bytes": self.max_request_bytes},
                status_code=413,
            )
        return {
            "project_id": project_id,
            "workspace_path": str(root),
            "source_workspace_sha256": metadata["workspace_sha256"],
            "mechanics_sha256_by_record_id": mechanics_hashes,
            "candidate_ids": [str(row["record_id"]) for row in candidates],
            "candidates": candidates,
            "provider_authorable_fields_by_record_id": {
                str(row["record_id"]): list(_provider_authorable_fields(row)) for row in candidates
            },
            "provider_field_domains_by_record_id": provider_field_domains,
            "provider_field_domain_bindings_by_record_id": provider_field_domain_bindings,
            "locked_source_proof_by_record_id": deepcopy(locked_source_proofs),
            "prompt_text": prompt_text,
            "system_message": self.system_message,
            "request_sha256": request_sha256,
            "legacy_provider_request_sha256": legacy_provider_request_sha256,
            "request_bytes": len(request_bytes),
            "max_request_bytes": self.max_request_bytes,
            "response_schema": response_schema,
            "response_schema_name": COMMAND4_PROVIDER_RESPONSE_SCHEMA_NAME,
            "response_schema_bytes": len(_json_bytes(response_schema)),
            "signature_loadout_eligible_record_ids": list(signature_loadout_ids),
            "signature_loadout_min_items": signature_loadout_min_items,
            "signature_loadout_max_items": signature_loadout_max_items,
            **provider_field_partition,
            **provider_field_domain_partition,
        }

    @staticmethod
    def _deterministic_response(prepared: Mapping[str, Any]) -> dict[str, Any]:
        """Build a response only when the sealed domains imply one choice.

        This gate is deliberately stricter than normal provider authoring.  It
        never selects among alternatives: every provider field must expose one
        opaque token and the signature loadout must require the complete
        eligible action set.  Diagnostics contain counts only so a failed
        deterministic attempt cannot turn source text into a new authority
        channel.
        """

        candidates = prepared.get("candidates")
        try:
            eligible_ids, loadout_min_items, loadout_max_items = _signature_loadout_projection(
                candidates,
                error_code=COMMAND4_DETERMINISTIC_CHOICE_REQUIRED,
            )
        except FoundryError:
            raise FoundryError(
                COMMAND4_DETERMINISTIC_CHOICE_REQUIRED,
                "The sealed signature-loadout domain cannot be resolved deterministically.",
                details={
                    "provider_field_count": 0,
                    "singleton_provider_field_count": 0,
                    "non_singleton_provider_field_count": 0,
                    "eligible_action_count": 0,
                    "signature_loadout_min_items": 0,
                    "signature_loadout_max_items": 0,
                },
            ) from None

        fields_by_id = prepared.get("provider_authorable_fields_by_record_id")
        domains_by_id = prepared.get("provider_field_domains_by_record_id")
        field_count = 0
        singleton_count = 0
        non_singleton_count = 0
        malformed_count = 0
        quotes: list[str] = []
        if not isinstance(fields_by_id, Mapping) or not isinstance(domains_by_id, Mapping) or not isinstance(candidates, list):
            malformed_count = 1
        else:
            for candidate in candidates:
                record_id = candidate.get("record_id") if isinstance(candidate, Mapping) else None
                fields = fields_by_id.get(record_id) if isinstance(record_id, str) else None
                domains = domains_by_id.get(record_id) if isinstance(record_id, str) else None
                if not isinstance(fields, list) or not isinstance(domains, Mapping):
                    malformed_count += 1
                    continue
                for field in fields:
                    field_count += 1
                    domain = domains.get(field)
                    tokens = domain.get("selection_tokens") if isinstance(domain, Mapping) else None
                    options = domain.get("options") if isinstance(domain, Mapping) else None
                    option_records = domain.get("option_records") if isinstance(domain, Mapping) else None
                    token_to_option = domain.get("token_to_option") if isinstance(domain, Mapping) else None
                    singleton = (
                        isinstance(tokens, list)
                        and len(tokens) == 1
                        and isinstance(tokens[0], str)
                        and _OPTION_TOKEN_RE.fullmatch(tokens[0]) is not None
                        and isinstance(options, list)
                        and len(options) == 1
                        and isinstance(option_records, list)
                        and len(option_records) == 1
                        and isinstance(token_to_option, Mapping)
                        and set(token_to_option) == {tokens[0]}
                    )
                    if not singleton:
                        non_singleton_count += 1
                        malformed_count += 1
                        continue
                    singleton_count += 1
                    quotes.append(tokens[0])

        schema = prepared.get("response_schema")
        loadout_schema = (
            schema.get("properties", {}).get("signature_loadout_record_ids")
            if isinstance(schema, Mapping) and isinstance(schema.get("properties"), Mapping)
            else None
        )
        loadout_items = loadout_schema.get("items") if isinstance(loadout_schema, Mapping) else None
        loadout_enum = loadout_items.get("enum") if isinstance(loadout_items, Mapping) else None
        metadata_matches = (
            prepared.get("signature_loadout_eligible_record_ids") == eligible_ids
            and prepared.get("signature_loadout_min_items") == loadout_min_items
            and prepared.get("signature_loadout_max_items") == loadout_max_items
        )
        schema_matches = (
            isinstance(loadout_schema, Mapping)
            and loadout_schema.get("minItems") == loadout_min_items
            and loadout_schema.get("maxItems") == loadout_max_items
            and loadout_enum == eligible_ids
        ) or (
            # The fixed complete loadout is published as a constant (build 26).
            isinstance(loadout_schema, Mapping)
            and loadout_schema.get("const") == list(eligible_ids)
        )
        loadout_is_singleton = (
            loadout_min_items == loadout_max_items == len(eligible_ids)
            and metadata_matches
            and schema_matches
        )
        diagnostics = {
            "provider_field_count": field_count,
            "singleton_provider_field_count": singleton_count,
            "non_singleton_provider_field_count": non_singleton_count,
            "malformed_provider_field_count": malformed_count,
            "eligible_action_count": len(eligible_ids),
            "signature_loadout_min_items": loadout_min_items,
            "signature_loadout_max_items": loadout_max_items,
        }
        if malformed_count or not loadout_is_singleton:
            raise FoundryError(
                COMMAND4_DETERMINISTIC_CHOICE_REQUIRED,
                "Every provider field and the complete signature loadout must be uniquely implied by the sealed authority.",
                details=diagnostics,
            )

        return {
            "schema": COMMAND4_PROVIDER_RESPONSE_SCHEMA,
            "request_sha256": prepared.get("request_sha256"),
            "source_workspace_sha256": prepared.get("source_workspace_sha256"),
            "quotes": quotes,
            "signature_loadout_record_ids": list(eligible_ids),
        }

    @staticmethod
    def _parse_provider_response(provider_result: Any) -> tuple[dict[str, Any], str | None]:
        if not isinstance(provider_result, Mapping):
            raise _response_error("COMMAND4_PROVIDER_RESPONSE_INVALID", "The provider result must be an object.")
        raw = provider_result.get("response_text")
        if not isinstance(raw, str) or not raw.strip():
            value = provider_result.get("value")
            if isinstance(value, Mapping):
                return deepcopy(dict(value)), canonical_json(value)
            raise _response_error("COMMAND4_PROVIDER_RESPONSE_INVALID", "The provider result has no JSON response text.")
        try:
            value = json.loads(raw)
        except (TypeError, ValueError) as exc:
            raise _response_error("COMMAND4_PROVIDER_RESPONSE_INVALID", "The provider response is not valid JSON.") from exc
        if not isinstance(value, Mapping):
            raise _response_error("COMMAND4_PROVIDER_RESPONSE_INVALID", "The provider response must be one JSON object.")
        return deepcopy(dict(value)), raw

    @staticmethod
    def _validate_field_quote(
        quote: Any,
        *,
        field: str,
        record_id: str,
        domain: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Expand one exact option token from a freshly verified domain."""

        if isinstance(quote, Mapping):
            raise _response_error(
                "COMMAND4_FIELD_PACKET_INVALID",
                "Provider fields must be direct opaque selection-token strings; authority and evidence are server-owned.",
                details={"record_id": record_id, "field": field, "classification": "field_packet"},
            )
        if not isinstance(quote, str) or not quote.strip():
            raise _response_error(
                "COMMAND4_FIELD_UNRESOLVED",
                "A provider-authorable field must be one nonblank opaque selection token.",
                details={"record_id": record_id, "field": field, "classification": "blank_quote"},
            )
        selected_option: Mapping[str, Any] | None = None
        if isinstance(domain, Mapping):
            options = domain.get("options")
            option_records = domain.get("option_records")
            selection_tokens = domain.get("selection_tokens")
            token_to_option = domain.get("token_to_option")
            if (
                not isinstance(options, list)
                or not options
                or not isinstance(option_records, list)
                or [record.get("provider_value") for record in option_records if isinstance(record, Mapping)] != options
                or not isinstance(selection_tokens, list)
                or len(selection_tokens) != len(option_records)
                or len(selection_tokens) != len(set(selection_tokens))
                or any(not isinstance(token, str) or not _OPTION_TOKEN_RE.fullmatch(token) for token in selection_tokens)
                or not isinstance(token_to_option, Mapping)
                or set(token_to_option) != set(selection_tokens)
                or any(
                    token_to_option.get(token) != option_record
                    for token, option_record in zip(selection_tokens, option_records)
                )
            ):
                raise _response_error(
                    "COMMAND4_PROVIDER_FIELD_DOMAIN_INVALID",
                    "A sealed provider field domain must contain aligned option records and selection tokens.",
                    details={"record_id": record_id, "field": field},
                )
            selected_option = token_to_option.get(quote)
        if (
            isinstance(domain, Mapping)
            and selected_option is None
            and quote == COMMAND4_NOT_APPLICABLE_QUOTE
        ):
            raise _response_error(
                "COMMAND4_FIELD_VALUE_MISMATCH",
                "The not-applicable token is not allowed without an explicit sealed disposition.",
                details={
                    "record_id": record_id,
                    "field": field,
                    "classification": "not_applicable_not_proven",
                },
            )
        if selected_option is None:
            raise _response_error(
                "COMMAND4_EVIDENCE_INVALID",
                "A provider quote must select one exact option from its sealed field domain.",
                details={"record_id": record_id, "field": field, "classification": "domain_option_mismatch"},
            )
        authority = selected_option.get("authority")
        if authority == "not_applicable":
            return {"value": None, "authority": authority, "evidence": None}
        return {
            "value": selected_option["provider_value"],
            "authority": authority,
            "evidence": selected_option["evidence"],
        }

    @staticmethod
    def _validate_dynamic_response_schema(prepared: Mapping[str, Any], response: Mapping[str, Any]) -> None:
        schema = prepared.get("response_schema")
        if not isinstance(schema, dict):
            raise _response_error(
                "COMMAND4_RESPONSE_SCHEMA_BUILD_INVALID",
                "The prepared Command 4 response schema is missing.",
            )
        try:
            Draft202012Validator(schema).validate(response)
        except ValidationError as exc:
            validator = exc.validator if isinstance(exc.validator, str) else None
            raise _response_error(
                "COMMAND4_RESPONSE_SCHEMA_CONTRACT_INVALID",
                "The provider response failed the sealed Command 4 response schema.",
                details={
                    "classification": "dynamic_schema_validation_failed",
                    "validator": validator,
                },
            ) from None

    def _validate_response_bindings(self, prepared: Mapping[str, Any], response: Mapping[str, Any]) -> None:
        expected_top = {"schema", "request_sha256", "source_workspace_sha256", "quotes", "signature_loadout_record_ids"}
        if set(response) != expected_top:
            raise _response_error("COMMAND4_RESPONSE_KEYS_INVALID", "The Command 4 authoring response has unexpected top-level keys.")
        if response.get("schema") != self.response_schema:
            raise _response_error(
                "COMMAND4_RESPONSE_SCHEMA_INVALID",
                "The Command 4 authoring response schema is unsupported.",
                details={
                    "classification": "response_schema_mismatch",
                    "expected_schema": self.response_schema,
                    "request_sha256": prepared.get("request_sha256"),
                },
            )
        if response.get("request_sha256") != prepared.get("request_sha256"):
            raise _response_error("COMMAND4_REQUEST_HASH_MISMATCH", "The response is bound to a different authoring request.")
        if response.get("source_workspace_sha256") != prepared.get("source_workspace_sha256"):
            raise _response_error("COMMAND4_WORKSPACE_HASH_MISMATCH", "The response is bound to a different sealed workspace.")

    def _validate_response(self, prepared: Mapping[str, Any], response: Mapping[str, Any]) -> dict[str, Any]:
        self._validate_response_bindings(prepared, response)
        expected_ids = [str(row["record_id"]) for row in prepared["candidates"]]
        if prepared.get("candidate_ids") != expected_ids:
            raise _response_error(
                "COMMAND4_CANDIDATE_LEDGER_MISMATCH",
                "The prepared candidate order is not bound to its sealed unresolved ledger.",
            )
        expected_mechanics = prepared.get("mechanics_sha256_by_record_id")
        expected_provider_fields = prepared.get("provider_authorable_fields_by_record_id")
        expected_domains = prepared.get("provider_field_domains_by_record_id")
        expected_domain_bindings = prepared.get("provider_field_domain_bindings_by_record_id")
        if (
            not isinstance(expected_mechanics, Mapping)
            or set(expected_mechanics) != set(expected_ids)
            or not isinstance(expected_provider_fields, Mapping)
            or not isinstance(expected_domains, Mapping)
            or not isinstance(expected_domain_bindings, Mapping)
            or set(expected_provider_fields) != set(expected_ids)
            or set(expected_domains) != set(expected_ids)
            or set(expected_domain_bindings) != set(expected_ids)
        ):
            raise _response_error(
                "COMMAND4_PROVIDER_FIELD_DOMAIN_BINDING_INVALID",
                "The prepared field-domain bindings do not cover the sealed candidate ledger.",
            )
        for candidate in prepared["candidates"]:
            record_id = str(candidate["record_id"])
            identity = _field_domain_identity(candidate)
            provider_fields = tuple(_provider_authorable_fields(candidate))
            bound_provider_fields = expected_provider_fields.get(record_id)
            if not isinstance(bound_provider_fields, list) or bound_provider_fields != list(provider_fields):
                raise _response_error(
                    "COMMAND4_PROVIDER_FIELD_DOMAIN_BINDING_INVALID",
                    "The prepared provider-field projection is stale or incomplete.",
                    details={"record_id": record_id},
                )
            domains = expected_domains.get(record_id)
            binding = expected_domain_bindings.get(record_id)
            if (
                not isinstance(domains, Mapping)
                or set(domains) != set(provider_fields)
                or not isinstance(binding, Mapping)
                or expected_mechanics.get(record_id) != identity["mechanics_sha256"]
                or any(binding.get(key) != value for key, value in identity.items())
                or set(binding.get("fields", {})) != set(provider_fields)
                or not isinstance(binding.get("option_records"), Mapping)
                or set(binding.get("option_records", {})) != set(provider_fields)
                or not isinstance(binding.get("selection_tokens"), Mapping)
                or set(binding.get("selection_tokens", {})) != set(provider_fields)
                or not isinstance(binding.get("token_to_option"), Mapping)
                or set(binding.get("token_to_option", {})) != set(provider_fields)
            ):
                raise _response_error(
                    "COMMAND4_PROVIDER_FIELD_DOMAIN_BINDING_INVALID",
                    "The prepared field-domain binding is stale or incomplete.",
                    details={"record_id": record_id},
                )
            for field in provider_fields:
                domain = domains.get(field)
                bound_options = binding.get("fields", {}).get(field)
                bound_option_records = binding["option_records"].get(field)
                bound_tokens = binding["selection_tokens"].get(field)
                bound_token_options = binding["token_to_option"].get(field)
                fresh_domain = _provider_field_domain(candidate, field)
                if not isinstance(domain, Mapping) or dict(domain) != fresh_domain:
                    raise _response_error(
                        "COMMAND4_PROVIDER_FIELD_DOMAIN_BINDING_INVALID",
                        "The prepared field domain does not equal the freshly sealed domain.",
                        details={"record_id": record_id, "field": field},
                    )
                if (
                    not isinstance(domain.get("options"), list)
                    or not domain["options"]
                    or not isinstance(domain.get("option_records"), list)
                    or [record.get("provider_value") for record in domain["option_records"] if isinstance(record, Mapping)]
                    != domain["options"]
                    or bound_options != domain["options"]
                    or bound_option_records != domain["option_records"]
                    or bound_options != fresh_domain["options"]
                    or bound_option_records != fresh_domain["option_records"]
                    or bound_tokens != fresh_domain["selection_tokens"]
                    or bound_token_options != fresh_domain["token_to_option"]
                ):
                    raise _response_error(
                        "COMMAND4_PROVIDER_FIELD_DOMAIN_BINDING_INVALID",
                        "The prepared field-domain option binding is stale or incomplete.",
                        details={"record_id": record_id, "field": field},
                    )
                option_records = domain["option_records"]
                if any(
                    not isinstance(record, Mapping)
                    or set(record) != {"provider_value", "authority", "evidence"}
                    or record.get("authority") not in _PACKET_AUTHORITIES
                    or (
                        record.get("authority") == "not_applicable"
                        and (
                            record.get("provider_value") != COMMAND4_NOT_APPLICABLE_QUOTE
                            or record.get("evidence") is not None
                        )
                    )
                    or (
                        record.get("authority") == "source_quote"
                        and (
                            record.get("provider_value") != record.get("evidence")
                            or not isinstance(record.get("evidence"), str)
                        )
                    )
                    or (
                        record.get("authority") == "bounded_interpretation"
                        and (
                            not isinstance(record.get("provider_value"), str)
                            or not record.get("provider_value").strip()
                            or not isinstance(record.get("evidence"), str)
                            or not record.get("evidence").strip()
                        )
                    )
                    for record in option_records
                ):
                    raise _response_error(
                        "COMMAND4_PROVIDER_FIELD_DOMAIN_BINDING_INVALID",
                        "A prepared field-domain option record does not match its sealed identity.",
                        details={"record_id": record_id, "field": field},
                    )
            missing = candidate.get("missing_fields")
            missing = {str(value) for value in missing} if isinstance(missing, (list, tuple, set, frozenset)) else set()
            non_provider_missing = missing - set(COMMAND4_EXECUTION_FIELDS) - _SERVER_RESOLVED_MISSING_FIELDS
            if non_provider_missing:
                raise _response_error(
                    "COMMAND4_CANDIDATE_SOURCE_AUTHORITY_MISSING",
                    "A candidate with missing sealed source authority cannot be promoted by provider text.",
                    details={"record_id": candidate.get("record_id"), "missing_fields": sorted(non_provider_missing)},
                )
            provider_authorable = set(_provider_authorable_fields(candidate))
            unmarked_nulls = {
                field
                for field in _PROVIDER_AUTHORABLE_FIELDS
                if not _projection_is_resolved(_candidate_value(candidate, field)) and field not in provider_authorable
            }
            if unmarked_nulls and not _has_structured_mechanics(candidate):
                raise _response_error(
                    "COMMAND4_CANDIDATE_FIELDS_UNMARKED",
                    "A null provider-authorable candidate field must be explicitly marked for source authoring.",
                    details={"record_id": candidate.get("record_id"), "fields": sorted(unmarked_nulls)},
                )
            resources, resource_error = _strict_resource_projection(candidate)
            if resource_error is not None or resources is None:
                raise _response_error(
                    "COMMAND4_RESOURCE_PROJECTION_INVALID",
                    "Resource transactions require a structured payment.",
                    details={"record_id": candidate.get("record_id"), "reason": resource_error},
                )
        quotes = response.get("quotes")
        expected_quote_count = sum(
            len(_provider_authorable_fields(candidate))
            for candidate in prepared["candidates"]
        )
        if not isinstance(quotes, list) or len(quotes) != expected_quote_count:
            raise _response_error(
                "COMMAND4_QUOTE_SET_INVALID",
                "The response must contain exactly one flat quote for each sealed provider field position.",
                details={
                    "classification": "quote_count_mismatch",
                    "expected_count": expected_quote_count,
                    "actual_count": len(quotes) if isinstance(quotes, list) else 0,
                },
            )
        validated: list[dict[str, Any]] = []
        quote_position = 0
        for candidate in prepared["candidates"]:
            record_id = str(candidate["record_id"])
            mechanics_sha256 = _field_domain_identity(candidate)["mechanics_sha256"]
            provider_authorable = tuple(_provider_authorable_fields(candidate))
            normalized_fields: dict[str, Any] = {}
            for field in provider_authorable:
                quote = quotes[quote_position]
                quote_position += 1
                normalized_fields[field] = self._validate_field_quote(
                    quote,
                    field=field,
                    record_id=record_id,
                    domain=prepared["provider_field_domains_by_record_id"][record_id][field],
                )
            runtime_kind = _candidate_runtime_kind(candidate)
            expected_action_type = _candidate_action_type(candidate)
            validated.append({
                "record_id": record_id,
                "mechanics_sha256": mechanics_sha256,
                "runtime_kind": runtime_kind,
                "action_type": expected_action_type,
                "fields": normalized_fields,
                "candidate": candidate,
            })
        if quote_position != len(quotes):
            raise _response_error(
                "COMMAND4_QUOTE_SET_INVALID",
                "The response contained quotes outside the sealed candidate/field ledger.",
                details={
                    "classification": "quote_count_mismatch",
                    "expected_count": quote_position,
                    "actual_count": len(quotes),
                },
            )
        loadout = response.get("signature_loadout_record_ids")
        try:
            action_ids, loadout_min_items, loadout_max_items = _signature_loadout_projection(
                [row["candidate"] for row in validated],
                error_code="COMMAND4_SIGNATURE_LOADOUT_INVALID",
            )
        except FoundryError as exc:
            raise _response_error(
                "COMMAND4_SIGNATURE_LOADOUT_INVALID",
                "The sealed signature-loadout action domain is invalid.",
                details={"cause": exc.code, "cause_details": exc.details},
            ) from None
        if (
            prepared.get("signature_loadout_eligible_record_ids", action_ids) != action_ids
            or prepared.get("signature_loadout_min_items", loadout_min_items) != loadout_min_items
            or prepared.get("signature_loadout_max_items", loadout_max_items) != loadout_max_items
        ):
            raise _response_error(
                "COMMAND4_SIGNATURE_LOADOUT_INVALID",
                "The prepared signature-loadout domain is stale.",
                details={
                    "eligible_action_count": len(action_ids),
                    "min_items": loadout_min_items,
                    "max_items": loadout_max_items,
                },
            )
        if (
            not isinstance(loadout, list)
            or any(not isinstance(value, str) or not value.strip() for value in loadout)
            or not loadout_min_items <= len(loadout) <= loadout_max_items
            or len(loadout) != len(set(loadout))
        ):
            raise _response_error(
                "COMMAND4_SIGNATURE_LOADOUT_INVALID",
                "The signature loadout does not satisfy the sealed eligible-action bounds.",
                details={
                    "eligible_action_count": len(action_ids),
                    "min_items": loadout_min_items,
                    "max_items": loadout_max_items,
                },
            )
        action_id_set = set(action_ids)
        loadout_set = set(loadout)
        if loadout_set - action_id_set:
            raise _response_error(
                "COMMAND4_SIGNATURE_LOADOUT_INVALID",
                "Signature loadout IDs must be validated non-procedure action records.",
                details={"unknown_record_ids": sorted(loadout_set - action_id_set)},
            )
        if len(action_ids) < 10 and loadout_set != action_id_set:
            raise _response_error(
                "COMMAND4_SIGNATURE_LOADOUT_INVALID",
                "When fewer than 10 actions are eligible, every eligible action must be selected exactly once.",
                details={
                    "eligible_action_count": len(action_ids),
                    "missing_record_ids": sorted(action_id_set - loadout_set),
                },
            )
        return {
            "records": validated,
            "signature_loadout_record_ids": list(loadout),
            "execution_authority": True,
        }

    @staticmethod
    def _surface(
        prepared: Mapping[str, Any],
        validated: Mapping[str, Any],
        response_sha256: str,
        *,
        provenance: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        expected_ids = prepared.get("candidate_ids")
        records = validated.get("records")
        if (
            not isinstance(expected_ids, list)
            or any(not isinstance(record_id, str) or not record_id.strip() for record_id in expected_ids)
            or not isinstance(records, list)
            or len(records) != len(expected_ids)
            or any(not isinstance(row, Mapping) for row in records)
            or [row.get("record_id") for row in records if isinstance(row, Mapping)] != expected_ids
        ):
            raise _response_error(
                "COMMAND4_SURFACE_LEDGER_ORDER_INVALID",
                "The assembled surface must retain the exact sealed unresolved ledger order.",
            )
        actions: list[dict[str, Any]] = []
        procedures: list[dict[str, Any]] = []
        ledger_order: list[dict[str, Any]] = []
        for ledger_ordinal, row in enumerate(records, start=1):
            candidate = row["candidate"]
            if (
                not isinstance(candidate, Mapping)
                or candidate.get("record_id") != expected_ids[ledger_ordinal - 1]
                or row.get("runtime_kind") != _candidate_runtime_kind(candidate)
            ):
                raise _response_error(
                    "COMMAND4_SURFACE_LEDGER_ORDER_INVALID",
                    "A surface record is not bound to its sealed ledger ordinal.",
                    details={"ledger_ordinal": ledger_ordinal},
                )
            action = {
                key: (
                    _candidate_value(candidate, key)
                    if key in _DERIVED_FIELDS or key in _SERVER_CLASSIFICATION_FIELDS or key not in row["fields"]
                    else deepcopy(row["fields"][key]["value"])
                )
                for key in COMMAND4_EXECUTION_FIELDS
            }
            action.update({
                "record_id": candidate.get("record_id"),
                "runtime_kind": row["runtime_kind"],
                "mechanics_sha256": row["mechanics_sha256"],
                "source_rule_ids": deepcopy(candidate.get("source_packet_ids") or []),
                "state_arrays": [],
                "area": deepcopy(candidate.get("area")),
                "resource_cost_options": _candidate_value(candidate, "resource_cost_options"),
                "authoring_field_packets": deepcopy(row["fields"]),
                "ledger_ordinal": ledger_ordinal,
                "mechanics_source": deepcopy(
                    prepared.get("locked_source_proof_by_record_id", {}).get(str(candidate.get("record_id")))
                    or candidate.get("source")
                    or candidate.get("mechanics_source")
                ),
            })
            ledger_order.append({
                "ledger_ordinal": ledger_ordinal,
                "record_id": candidate.get("record_id"),
                "action_id": action.get("action_id"),
                "runtime_kind": row["runtime_kind"],
            })
            if row["runtime_kind"] == "procedure":
                procedures.append(action)
            else:
                actions.append(action)
        surface_provenance = {
            "workspace_sha256": prepared["source_workspace_sha256"],
            "request_sha256": prepared["request_sha256"],
            "response_sha256": response_sha256,
            "mechanics_sha256_by_record_id": deepcopy(prepared["mechanics_sha256_by_record_id"]),
        }
        if provenance is not None:
            surface_provenance.update(deepcopy(dict(provenance)))
        return {
            "schema_version": COMMAND4_SURFACE_SCHEMA,
            "status": "COMMAND4_ACTION_AUTHORITY_READY",
            "candidate_status": "CANDIDATE_NON_AUTHORITATIVE",
            "mechanical_authority": True,
            "execution_authority": bool(validated.get("execution_authority")),
            "global_combat_readiness": False,
            "workspace_authority": "C2B2_INPUT_ONLY",
            "project_id": prepared["project_id"],
            "source_workspace_sha256": prepared["source_workspace_sha256"],
            "request_sha256": prepared["request_sha256"],
            "response_sha256": response_sha256,
            "mechanics_sha256_by_record_id": deepcopy(prepared["mechanics_sha256_by_record_id"]),
            "actions": actions,
            "procedures": procedures,
            "ledger_order": ledger_order,
            "signature_loadout_record_ids": deepcopy(validated["signature_loadout_record_ids"]),
            "unresolved": [],
            "provenance": surface_provenance,
        }

    @staticmethod
    def _write_json(path: Path, value: Any) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(canonical_json(value), encoding="utf-8", newline="\n")

    @staticmethod
    def _validate_build_package_manifest(build_root: Path) -> dict[str, Any]:
        package_path = build_root / "PACKAGE_MANIFEST.json"
        if package_path.is_symlink() or not package_path.is_file():
            raise FoundryError("COMMAND4_WORKSPACE_MANIFEST_INVALID", "The Build package manifest is missing or not regular.")
        try:
            package = json.loads(package_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, ValueError) as exc:
            raise FoundryError("COMMAND4_WORKSPACE_MANIFEST_INVALID", "The Build package manifest is invalid.") from exc
        if not isinstance(package, Mapping) or not isinstance(package.get("files"), list):
            raise FoundryError("COMMAND4_WORKSPACE_MANIFEST_INVALID", "The Build package manifest has no valid file inventory.")
        declared: dict[str, tuple[str, int]] = {}
        for row in package["files"]:
            if not isinstance(row, Mapping) or set(row) != {"path", "sha256", "bytes"}:
                raise FoundryError("COMMAND4_WORKSPACE_MANIFEST_INVALID", "The Build package manifest contains a malformed file row.")
            relative = row.get("path")
            relative_path = Path(relative) if isinstance(relative, str) else None
            byte_count = row.get("bytes")
            if (
                relative_path is None
                or not relative
                or relative != relative_path.as_posix()
                or "\\" in relative
                or relative_path.is_absolute()
                or ".." in relative_path.parts
                or relative in {"PACKAGE_MANIFEST.json", "SHA256SUMS.txt"}
                or not _is_hash(row.get("sha256"))
                or type(byte_count) is not int
                or byte_count < 0
            ):
                raise FoundryError("COMMAND4_WORKSPACE_MANIFEST_INVALID", "The Build package manifest contains an unsafe file row.")
            if relative in declared:
                raise FoundryError("COMMAND4_WORKSPACE_MANIFEST_INVALID", "The Build package manifest contains duplicate file rows.")
            declared[relative] = (str(row["sha256"]), byte_count)
        actual: dict[str, tuple[str, int]] = {}
        for path in sorted(build_root.rglob("*")):
            if path.is_symlink():
                raise FoundryError("COMMAND4_WORKSPACE_MANIFEST_INVALID", "The Build tree contains a symlink.")
            if not path.is_file():
                continue
            relative = path.relative_to(build_root).as_posix()
            if relative in {"PACKAGE_MANIFEST.json", "SHA256SUMS.txt"}:
                continue
            actual[relative] = (sha256_file(path), path.stat().st_size)
        if declared != actual:
            raise FoundryError(
                "COMMAND4_WORKSPACE_MANIFEST_INVALID",
                "The Build package manifest does not exactly cover its files.",
                details={"missing": sorted(set(actual) - set(declared)), "extra": sorted(set(declared) - set(actual))},
            )
        return deepcopy(dict(package))

    @staticmethod
    def _refresh_workspace_receipts(root: Path, *, package_before_surface: Mapping[str, Any] | None = None) -> None:
        """Refresh independent Build and root checksum receipts in a copy."""

        build_root = root / "Build"
        build_ledger = build_root / "SHA256SUMS.txt"
        has_build_ledger = build_ledger.exists() or build_ledger.is_symlink()
        if has_build_ledger:
            if (
                build_root.is_symlink()
                or not build_root.is_dir()
                or build_ledger.is_symlink()
                or not build_ledger.is_file()
            ):
                raise FoundryError("COMMAND4_WORKSPACE_CHECKSUMS_INVALID", "The Build receipt tree is not regular.")
            package = (
                deepcopy(dict(package_before_surface))
                if isinstance(package_before_surface, Mapping)
                else Command4ProviderAuthoring._validate_build_package_manifest(build_root)
            )
            package_path = build_root / "PACKAGE_MANIFEST.json"
            package_value = deepcopy(dict(package))
            build_files: list[dict[str, Any]] = []
            for path in sorted(build_root.rglob("*")):
                if path.relative_to(build_root).as_posix() in {"PACKAGE_MANIFEST.json", "SHA256SUMS.txt"}:
                    continue
                if path.is_symlink():
                    raise FoundryError("COMMAND4_WORKSPACE_CHECKSUMS_INVALID", "The Build receipt tree contains a non-regular entry.")
                if not path.is_file():
                    continue
                build_files.append({
                    "path": path.relative_to(build_root).as_posix(),
                    "sha256": sha256_file(path),
                    "bytes": path.stat().st_size,
                })
            package_value["files"] = build_files
            Command4ProviderAuthoring._write_json(package_path, package_value)
            build_hashes = {
                path.relative_to(build_root).as_posix(): sha256_file(path)
                for path in sorted(build_root.rglob("*"))
                if (
                    path.is_file()
                    and not path.is_symlink()
                    and path.relative_to(build_root).as_posix() != "SHA256SUMS.txt"
                )
            }
            build_ledger.write_text(
                "\n".join(f"{digest}  {name}" for name, digest in sorted(build_hashes.items())) + "\n",
                encoding="utf-8",
                newline="\n",
            )
            root_hashes = {
                path.relative_to(root).as_posix(): sha256_file(path)
                for path in sorted(root.rglob("*"))
                if path.is_file()
                and not path.is_symlink()
                and path.relative_to(root).as_posix() != "SHA256SUMS.txt"
                and not path.relative_to(root).as_posix().startswith("Build/")
            }
        else:
            root_hashes = {
                path.relative_to(root).as_posix(): sha256_file(path)
                for path in sorted(root.rglob("*"))
                if (
                    path.is_file()
                    and not path.is_symlink()
                    and path.relative_to(root).as_posix() != "SHA256SUMS.txt"
                )
            }
        (root / "SHA256SUMS.txt").write_text(
            "\n".join(f"{digest}  {name}" for name, digest in sorted(root_hashes.items())) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        _verify_workspace_checksums(root)

    @staticmethod
    def _overlay_documents(
        prepared: Mapping[str, Any],
        provider_result: Mapping[str, Any],
        response_sha256: str,
        overlay_id: str,
        provenance: Mapping[str, Any] | None,
    ) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
        audit = {
            "schema": "TianxiaFoundry.Command4ProviderAudit.v1",
            "purpose": COMMAND4_ACTION_AUTHORING_PURPOSE,
            "request_sha256": prepared["request_sha256"],
            "response_sha256": response_sha256,
            "source_workspace_sha256": prepared["source_workspace_sha256"],
            "provider_id": provider_result.get("provider_id"),
            "execution_authority": True,
            "global_combat_readiness": False,
        }
        validation = {
            "schema": COMMAND4_EVIDENCE_SCHEMA,
            "valid": True,
            "execution_authority": True,
            "request_sha256": prepared["request_sha256"],
            "response_sha256": response_sha256,
        }
        manifest = {
            "schema": COMMAND4_OVERLAY_SCHEMA,
            "overlay_id": overlay_id,
            "source_workspace_sha256": prepared["source_workspace_sha256"],
            "request_sha256": prepared["request_sha256"],
            "response_sha256": response_sha256,
            "scope": "Command 4 action-authoring execution surface only; no global combat readiness claim.",
        }
        if provenance is not None:
            values = deepcopy(dict(provenance))
            audit.update(values)
            validation.update(deepcopy(values))
            manifest.update(deepcopy(values))
        return audit, validation, manifest

    @staticmethod
    def _validate_existing_deterministic_overlay(
        target: Path,
        source: Path,
        prepared: Mapping[str, Any],
        surface: Mapping[str, Any],
        response_sha256: str,
        overlay_id: str,
        *,
        source_package: Mapping[str, Any] | None,
    ) -> None:
        code = "COMMAND4_DETERMINISTIC_PROVENANCE_INVALID"
        _reject_recursive_nonregular(
            target,
            code=code,
            message="The existing deterministic overlay must contain regular files only.",
        )
        try:
            _verify_workspace_checksums(target)
        except FoundryError as exc:
            raise FoundryError(code, "The existing deterministic overlay receipts do not verify.", details={"cause": exc.code}) from exc

        source_files = _workspace_file_hashes(source, include_checksums=True)
        target_files = _workspace_file_hashes(target, include_checksums=True)
        has_build = (source / "Build/SHA256SUMS.txt").is_file()
        changed = {
            "Command_4/Complete_Action_Surface.json",
            "Command_4/Provider_Action_Authoring_Audit.json",
            "Validation/Command4_Provider.validation.json",
            "Command4_Provider_Overlay_Manifest.json",
            "SHA256SUMS.txt",
        }
        if has_build:
            changed.update({
                "Build/Complete_Action_Surface.json",
                "Build/PACKAGE_MANIFEST.json",
                "Build/SHA256SUMS.txt",
            })
        expected_files = set(source_files) | changed
        if set(target_files) != expected_files:
            raise FoundryError(code, "The existing deterministic overlay file inventory is not source-bound.")
        for name, digest in source_files.items():
            if name not in changed and target_files.get(name) != digest:
                raise FoundryError(code, "The existing deterministic overlay changed a source-bound file.", details={"path": name})

        if has_build:
            source_package = source_package or Command4ProviderAuthoring._validate_build_package_manifest(source / "Build")
            target_package = Command4ProviderAuthoring._validate_build_package_manifest(target / "Build")
            source_metadata = {key: value for key, value in source_package.items() if key != "files"}
            target_metadata = {key: value for key, value in target_package.items() if key != "files"}
            if target_metadata != source_metadata:
                raise FoundryError(code, "The existing deterministic Build package metadata is not source-bound.")

        expected_audit, expected_validation, expected_manifest = Command4ProviderAuthoring._overlay_documents(
            prepared,
            {"provider_id": COMMAND4_DETERMINISTIC_PROVIDER_ID},
            response_sha256,
            overlay_id,
            _DETERMINISTIC_PROVENANCE,
        )
        for relative, expected in {
            "Command_4/Provider_Action_Authoring_Audit.json": expected_audit,
            "Validation/Command4_Provider.validation.json": expected_validation,
            "Command4_Provider_Overlay_Manifest.json": expected_manifest,
        }.items():
            path = target / relative
            if path.is_symlink() or not path.is_file():
                raise FoundryError(code, "The existing deterministic overlay receipt is missing or not regular.")
            try:
                actual = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, UnicodeError, ValueError) as exc:
                raise FoundryError(code, "The existing deterministic overlay receipt is unreadable.") from exc
            if actual != expected or path.read_bytes() != _json_bytes(expected):
                raise FoundryError(code, "The existing deterministic overlay receipt is not bound to this result.", details={"path": relative})

        expected_surface_bytes = _json_bytes(surface)
        surface_paths = ["Command_4/Complete_Action_Surface.json"]
        if has_build:
            surface_paths.append("Build/Complete_Action_Surface.json")
        for relative in surface_paths:
            path = target / relative
            if path.is_symlink() or not path.is_file() or path.read_bytes() != expected_surface_bytes:
                raise FoundryError(code, "The existing deterministic action surface is not bound to this result.", details={"path": relative})

    @staticmethod
    def _append_evidence(
        output_root: Path,
        prepared: Mapping[str, Any],
        provider_result: Mapping[str, Any] | None,
        *,
        raw_response: str | None,
        validation: Mapping[str, Any],
        persist_raw: bool = False,
        provider_diagnostics: Mapping[str, Any] | None = None,
        provenance: Mapping[str, Any] | None = None,
    ) -> Path:
        root = Path(output_root).resolve()
        base = root / "command4_authoring_evidence" / str(prepared["request_sha256"])
        base.mkdir(parents=True, exist_ok=True)
        attempt = 1
        while (base / f"attempt-{attempt:03d}").exists():
            attempt += 1
        evidence = base / f"attempt-{attempt:03d}"
        evidence.mkdir()
        response_sha = sha256_bytes(raw_response.encode("utf-8")) if isinstance(raw_response, str) else None
        receipt = _safe_receipt(provider_result or {}, request_sha256=str(prepared["request_sha256"]), response_sha256=response_sha)
        safe_diagnostics = _safe_provider_diagnostics(provider_diagnostics)
        if safe_diagnostics:
            receipt["provider_diagnostics"] = safe_diagnostics
        if provenance is not None:
            if dict(provenance) != _DETERMINISTIC_PROVENANCE:
                raise FoundryError(
                    "COMMAND4_DETERMINISTIC_PROVENANCE_INVALID",
                    "Deterministic evidence must use the server-owned provenance marker.",
                )
            receipt.update(deepcopy(dict(provenance)))
        Command4ProviderAuthoring._write_json(evidence / "receipt.json", receipt)
        validation_payload = dict(validation)
        if provenance is not None:
            validation_payload.update(deepcopy(dict(provenance)))
        Command4ProviderAuthoring._write_json(evidence / "validation.json", validation_payload)
        prompt_receipt = {
            "schema": "TianxiaFoundry.Command4ProviderPromptReceipt.v1",
            "project_id": prepared["project_id"],
            "request_sha256": prepared["request_sha256"],
            "source_workspace_sha256": prepared["source_workspace_sha256"],
            "candidate_count": len(prepared.get("candidate_ids") or prepared.get("candidates") or []),
            "total_provider_field_count": prepared["total_provider_field_count"],
            "deterministic_label_bound_field_count": prepared["deterministic_label_bound_field_count"],
            "unlabeled_provider_field_count": prepared["unlabeled_provider_field_count"],
            "request_bytes": prepared["request_bytes"],
            **({"provider_request_sha256": prepared["provider_request_sha256"]} if prepared.get("provider_request_sha256") else {}),
        }
        if provenance is not None:
            prompt_receipt.update(deepcopy(dict(provenance)))
        Command4ProviderAuthoring._write_json(evidence / "prompt.json", prompt_receipt)
        response_summary = {
            "schema": "TianxiaFoundry.Command4ProviderResponseSummary.v1",
            "present": isinstance(raw_response, str),
            "response_sha256": response_sha,
            "response_bytes": len(raw_response.encode("utf-8")) if isinstance(raw_response, str) else 0,
            "raw_json_object": bool(isinstance(raw_response, str) and _raw_json_object(raw_response)),
        }
        if provenance is not None:
            response_summary.update(deepcopy(dict(provenance)))
        Command4ProviderAuthoring._write_json(evidence / "response_summary.json", response_summary)
        if persist_raw and isinstance(raw_response, str):
            (evidence / "raw_response.json").write_text(raw_response, encoding="utf-8", newline="\n")
        return evidence

    @staticmethod
    def _write_overlay(
        base_workspace: Path,
        output_root: Path,
        prepared: Mapping[str, Any],
        surface: Mapping[str, Any],
        provider_result: Mapping[str, Any],
        response_sha256: str,
        *,
        provenance: Mapping[str, Any] | None = None,
    ) -> Path:
        # Re-check the sealed base after the provider round-trip and before
        # creating any output.  A refreshed internal checksum ledger is not
        # enough: the workspace identity bound into the prompt must still be
        # exactly the one that was prepared.
        _reject_recursive_nonregular(
            base_workspace,
            code="COMMAND4_WORKSPACE_CHECKSUMS_INVALID",
            message="The sealed workspace must contain regular files only.",
        )
        _verify_workspace_checksums(base_workspace)
        source_package: Mapping[str, Any] | None = None
        if (base_workspace / "Build/SHA256SUMS.txt").is_file():
            source_package = Command4ProviderAuthoring._validate_build_package_manifest(base_workspace / "Build")
        expected_workspace_sha256 = prepared.get("source_workspace_sha256")
        actual_workspace_sha256 = _workspace_sha256(base_workspace)
        if actual_workspace_sha256 != expected_workspace_sha256:
            raise FoundryError(
                "COMMAND4_WORKSPACE_STALE",
                "The sealed Factory workspace changed before the authoring overlay could be written.",
                details={"expected": expected_workspace_sha256, "actual": actual_workspace_sha256},
            )
        if provenance is not None and dict(provenance) != _DETERMINISTIC_PROVENANCE:
            raise FoundryError(
                "COMMAND4_DETERMINISTIC_PROVENANCE_INVALID",
                "Deterministic overlays must use the server-owned provenance marker.",
            )
        overlay_identity = {
            "source_workspace_sha256": prepared["source_workspace_sha256"],
            "request_sha256": prepared["request_sha256"],
            "response_sha256": response_sha256,
        }
        if provenance is not None:
            # Keep legacy provider overlay IDs stable while separating a
            # deterministic overlay with the same canonical response hashes.
            overlay_identity["resolution_mode"] = COMMAND4_DETERMINISTIC_RESOLUTION_MODE
        overlay_id = sha256_json(overlay_identity)
        overlays = Path(output_root).resolve() / "command4_authoring_overlays"
        overlays.mkdir(parents=True, exist_ok=True)
        target = overlays / overlay_id
        if target.exists() or target.is_symlink():
            if provenance is not None:
                Command4ProviderAuthoring._validate_existing_deterministic_overlay(
                    target,
                    base_workspace,
                    prepared,
                    surface,
                    response_sha256,
                    overlay_id,
                    source_package=source_package,
                )
            return target
        staging = overlays / f".{overlay_id}.staging"
        if staging.exists():
            shutil.rmtree(staging)
        try:
            shutil.copytree(base_workspace, staging)
            copied_workspace_sha256 = _workspace_sha256(staging)
            current_workspace_sha256 = _workspace_sha256(base_workspace)
            if copied_workspace_sha256 != actual_workspace_sha256 or current_workspace_sha256 != expected_workspace_sha256:
                raise FoundryError(
                    "COMMAND4_WORKSPACE_COPY_INVALID",
                    "The copied Command 4 base workspace no longer matches its prepared sealed identity.",
                    details={
                        "expected": expected_workspace_sha256,
                        "actual": current_workspace_sha256,
                        "copied": copied_workspace_sha256,
                    },
                )
        except Exception:
            if staging.exists():
                shutil.rmtree(staging)
            raise
        command4 = staging / "Command_4"
        Command4ProviderAuthoring._write_json(command4 / "Complete_Action_Surface.json", surface)
        build_ledger = staging / "Build/SHA256SUMS.txt"
        if build_ledger.exists() or build_ledger.is_symlink():
            staged_package = Command4ProviderAuthoring._validate_build_package_manifest(staging / "Build")
            if source_package is None or staged_package != source_package:
                raise FoundryError("COMMAND4_WORKSPACE_MANIFEST_INVALID", "The copied Build package manifest is not source-bound.")
            build_surface = staging / "Build/Complete_Action_Surface.json"
            if build_surface.is_symlink() or (build_surface.exists() and not build_surface.is_file()):
                raise FoundryError("COMMAND4_WORKSPACE_CHECKSUMS_INVALID", "The Build action surface is not a regular file.")
            Command4ProviderAuthoring._write_json(build_surface, surface)
        audit, validation, manifest = Command4ProviderAuthoring._overlay_documents(
            prepared,
            provider_result,
            response_sha256,
            overlay_id,
            provenance,
        )
        Command4ProviderAuthoring._write_json(command4 / "Provider_Action_Authoring_Audit.json", audit)
        Command4ProviderAuthoring._write_json(staging / "Validation/Command4_Provider.validation.json", validation)
        Command4ProviderAuthoring._write_json(staging / "Command4_Provider_Overlay_Manifest.json", manifest)
        Command4ProviderAuthoring._refresh_workspace_receipts(staging, package_before_surface=source_package)
        staging.replace(target)
        return target

    def author(self, project_id: str, provider: Any, output_root: Path) -> dict[str, Any]:
        """Make one explicit provider call, validate it, and optionally overlay it."""

        prepared = self.prepare(project_id)
        settings = _provider_settings(provider)
        provider_id = settings.get("provider_id") if isinstance(settings, Mapping) else None
        if provider_id not in COMMAND4_AUTHORING_PROVIDER_IDS:
            raise FoundryError(
                "COMMAND4_PROVIDER_LOCAL_ONLY",
                "Command 4 action authoring is restricted to the configured local provider or the Agent bridge.",
                details={"provider_id": provider_id, "allowed_provider_ids": sorted(COMMAND4_AUTHORING_PROVIDER_IDS)},
            )
        exact_request = canonical_command4_wire_bytes(
            prepared["prompt_text"],
            system_message=prepared["system_message"],
            settings=settings,
            temperature=0,
            response_schema=prepared["response_schema"],
            response_schema_name=prepared["response_schema_name"],
            response_schema_max_output_tokens=LOCAL_COMMAND4_MAX_OUTPUT_TOKENS,
        )
        evidence_prepared = dict(prepared)
        evidence_prepared["request_bytes"] = len(exact_request)
        evidence_prepared["provider_request_sha256"] = sha256_bytes(exact_request)
        if len(exact_request) > self.max_request_bytes:
            validation = {"valid": False, "code": "COMMAND4_PROVIDER_REQUEST_TOO_LARGE", "request_bytes": len(exact_request), "max_request_bytes": self.max_request_bytes}
            evidence = self._append_evidence(Path(output_root), evidence_prepared, None, raw_response=None, validation=validation)
            raise FoundryError(validation["code"], "The exact Command 4 provider request exceeds its canonical wire cap.", details={**validation, "evidence": str(evidence)}, status_code=413)
        try:
            provider_result = provider.complete_json(
                prompt_text=prepared["prompt_text"],
                system_message=prepared["system_message"],
                purpose=COMMAND4_ACTION_AUTHORING_PURPOSE,
                max_request_bytes=self.max_request_bytes,
                temperature=0,
                expected_request_sha256=evidence_prepared["provider_request_sha256"],
                response_schema=prepared["response_schema"],
                response_schema_name=prepared["response_schema_name"],
                response_schema_max_output_tokens=LOCAL_COMMAND4_MAX_OUTPUT_TOKENS,
            )
        except Exception as exc:
            safe_diagnostics = _safe_provider_diagnostics(getattr(exc, "details", None))
            validation = {
                "valid": False,
                "code": getattr(exc, "code", "COMMAND4_PROVIDER_CALL_FAILED"),
                "message": "The Command 4 provider call failed before a valid response was received.",
            }
            if safe_diagnostics:
                validation["provider_diagnostics"] = safe_diagnostics
            evidence = self._append_evidence(
                Path(output_root),
                evidence_prepared,
                None,
                raw_response=None,
                validation=validation,
                provider_diagnostics=safe_diagnostics,
            )
            if isinstance(exc, FoundryError):
                raise FoundryError(
                    exc.code,
                    exc.message,
                    details={"evidence": str(evidence), "cause": safe_diagnostics},
                    status_code=exc.status_code,
                ) from exc
            raise FoundryError(validation["code"], "The Command 4 provider call failed.", details={"evidence": str(evidence)}) from exc
        try:
            value, raw_response = self._parse_provider_response(provider_result)
        except FoundryError as exc:
            raw_response = provider_result.get("response_text") if isinstance(provider_result, Mapping) and isinstance(provider_result.get("response_text"), str) else None
            evidence = self._append_evidence(Path(output_root), evidence_prepared, provider_result, raw_response=raw_response, validation={"valid": False, "code": exc.code, "message": exc.message, "details": exc.details})
            raise FoundryError(exc.code, exc.message, details={"evidence": str(evidence), "cause": exc.details}, status_code=exc.status_code) from exc
        response_sha256 = sha256_bytes(raw_response.encode("utf-8")) if isinstance(raw_response, str) else sha256_json(value)
        supplied_completion_hash = provider_result.get("completion_sha256") if isinstance(provider_result, Mapping) else None
        if supplied_completion_hash is not None and supplied_completion_hash != response_sha256:
            validation = {
                "valid": False,
                "code": "COMMAND4_COMPLETION_HASH_MISMATCH",
                "message": "The provider completion hash does not match the returned raw JSON content.",
                "response_sha256": response_sha256,
            }
            evidence = self._append_evidence(Path(output_root), evidence_prepared, provider_result, raw_response=raw_response, validation=validation)
            raise FoundryError(validation["code"], validation["message"], details={"evidence": str(evidence), "actual": response_sha256, "supplied": supplied_completion_hash})
        try:
            self._validate_response_bindings(prepared, value)
            self._validate_dynamic_response_schema(prepared, value)
            validated = self._validate_response(prepared, value)
        except FoundryError as exc:
            validation = {"valid": False, "code": exc.code, "message": exc.message, "details": exc.details}
            evidence = self._append_evidence(Path(output_root), evidence_prepared, provider_result, raw_response=raw_response, validation=validation)
            raise FoundryError(exc.code, exc.message, details={"evidence": str(evidence), "cause": exc.details}, status_code=exc.status_code) from exc
        validation = {"valid": True, "execution_authority": True, "records": len(validated["records"]), "response_sha256": response_sha256}
        evidence = self._append_evidence(Path(output_root), evidence_prepared, provider_result, raw_response=raw_response, validation=validation, persist_raw=True)
        surface = self._surface(prepared, validated, response_sha256)
        overlay = self._write_overlay(Path(prepared["workspace_path"]), Path(output_root), prepared, surface, provider_result, response_sha256)
        return {
            "valid": True,
            "execution_authority": True,
            "evidence_path": str(evidence),
            "overlay_path": str(overlay),
            "request_sha256": prepared["request_sha256"],
            "response_sha256": response_sha256,
            "surface": surface,
        }

    def materialize_deterministic(self, project_id: str, output_root: Path) -> dict[str, Any]:
        """Materialize a response whose sealed choices are all singletons.

        This is a provider-free server operation, not an alternate authoring
        authority.  It constructs the same response shape as ``author`` and
        runs the same binding, schema, validation, surface, evidence, and
        overlay paths.  It is admitted only when no provider choice is needed.
        """

        prepared = self.prepare(project_id)
        response = self._deterministic_response(prepared)
        parsed_response, raw_response = self._parse_provider_response({"value": response})
        response_sha256 = sha256_bytes(raw_response.encode("utf-8"))
        self._validate_response_bindings(prepared, parsed_response)
        self._validate_dynamic_response_schema(prepared, parsed_response)
        validated = self._validate_response(prepared, parsed_response)
        provenance = deepcopy(_DETERMINISTIC_PROVENANCE)
        deterministic_result = deepcopy(provenance)
        validation = {
            "valid": True,
            "execution_authority": True,
            "records": len(validated["records"]),
            "response_sha256": response_sha256,
        }
        evidence = self._append_evidence(
            Path(output_root),
            prepared,
            deterministic_result,
            raw_response=raw_response,
            validation=validation,
            persist_raw=True,
            provenance=provenance,
        )
        surface = self._surface(prepared, validated, response_sha256, provenance=provenance)
        overlay = self._write_overlay(
            Path(prepared["workspace_path"]),
            Path(output_root),
            prepared,
            surface,
            deterministic_result,
            response_sha256,
            provenance=provenance,
        )
        return {
            "valid": True,
            "execution_authority": True,
            "provider_id": COMMAND4_DETERMINISTIC_PROVIDER_ID,
            "resolution_mode": COMMAND4_DETERMINISTIC_RESOLUTION_MODE,
            "provider_calls": 0,
            "model": None,
            "usage": deepcopy(provenance["usage"]),
            "evidence_path": str(evidence),
            "overlay_path": str(overlay),
            "request_sha256": prepared["request_sha256"],
            "response_sha256": response_sha256,
            "surface": surface,
        }


Command4ProviderAuthoringService = Command4ProviderAuthoring


__all__ = [
    "COMMAND4_AUTHORING_PROVIDER_IDS",
    "COMMAND4_EXECUTION_FIELDS",
    "COMMAND4_LOCAL_PROVIDER_IDS",
    "COMMAND4_MAX_REQUEST_BYTES",
    "COMMAND4_NOT_APPLICABLE_QUOTE",
    "COMMAND4_DETERMINISTIC_CHOICE_REQUIRED",
    "COMMAND4_DETERMINISTIC_PROVIDER_ID",
    "COMMAND4_DETERMINISTIC_RESOLUTION_MODE",
    "COMMAND4_PROVIDER_RESPONSE_SCHEMA",
    "COMMAND4_PROVIDER_RESPONSE_SCHEMA_NAME",
    "COMMAND4_SURFACE_SCHEMA",
    "COMMAND4_SYSTEM_MESSAGE",
    "Command4ProviderAuthoring",
    "Command4ProviderAuthoringService",
    "_provider_field_domain",
    "_provider_field_domain_partition",
    "build_command4_response_schema",
    "canonical_command4_wire_bytes",
]
