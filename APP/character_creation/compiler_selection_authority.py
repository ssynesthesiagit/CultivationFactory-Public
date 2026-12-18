"""Compiler-backed Method/Foundation selection authority.

The Stage 1 catalog is intentionally broader than the compiler's active rules
corpus.  This module creates the small, server-owned intersection used by the
delegated-choice boundary.  It never accepts a path from a request and never
uses the application catalog as compiler evidence: every selectable row must
be proved by an active source in the Bible-derived release corpus.  The
compiler identity is the repo compiler (compile_character_v2.py); there is no
Factory-tree, compiler-hash or corpus-hash gate against an extracted zip.
"""

from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import re
from typing import Any, Iterable

from . import foundation_corpus_release, method_corpus_release
from . import release_descriptor as releases
from .release_projection import (
    normalize_canonical_option_name,
    _foundation_excerpt as _project_foundation_excerpt,
    _method_excerpt as _project_method_excerpt,
)

from app.core import CORE_PACK_ID, FoundryError, sha256_json


COMPILER_SELECTION_AUTHORITY_SCHEMA = releases.DESCRIPTOR.release("base").data["schema"]
RELEASED_COMPILER_SELECTION_AUTHORITY_SCHEMA = releases.DESCRIPTOR.release("methods").data["schema"]
FOUNDATION_COMPILER_SELECTION_AUTHORITY_SCHEMA = releases.DESCRIPTOR.release("foundations").data["schema"]
_BASE_RELEASE = releases.select_release(key="base")
PINNED_COMPILER_SHA256 = releases.DESCRIPTOR.data["compiler"]["compiler_sha256"]
PINNED_CORPUS_SHA256 = releases.DESCRIPTOR.data["compiler"]["corpus_sha256"]
PINNED_ACTIVE_SOURCE_INDEX_SHA256 = _BASE_RELEASE.data["active_source_index_sha256"]
NOT_COMPILER_BACKED_CODE = "CG1_DELEGATED_CHOICE_NOT_COMPILER_BACKED"
_SERVER_SNAPSHOT_TOKEN = object()


class CompilerSelectionAuthoritySnapshot(dict[str, Any]):
    """Non-forgeable-in-process marker for the server-built snapshot.

    The persisted request contains a plain JSON object and is rechecked by
    :func:`verify_compiler_selection_authority`.  During request assembly the
    marker prevents an arbitrary caller from supplying a self-consistent dict
    as if it had been built by the server from the release descriptor.
    """

    def __init__(self, payload: dict[str, Any], *, _token: object | None = None) -> None:
        if _token is not _SERVER_SNAPSHOT_TOKEN:
            raise TypeError("CompilerSelectionAuthoritySnapshot is server-constructed only")
        super().__init__(payload)
        self._server_snapshot_token = _SERVER_SNAPSHOT_TOKEN

    def __deepcopy__(self, memo: dict[int, Any]) -> dict[str, Any]:
        # A copied snapshot intentionally loses the in-process admission marker;
        # persisted/request-provided dictionaries must never be mistaken for a
        # server-built authority during request assembly.
        return deepcopy(dict(self), memo)


def _error(code: str, message: str, *, details: Any = None, status_code: int = 503) -> FoundryError:
    return FoundryError(code, message, details=details, status_code=status_code)



def _method_excerpt(zf, canonical_name, active):
    """Bible-catalog Method excerpt seam used by the final-character materializer."""
    return _project_method_excerpt(zf, canonical_name, active,
                                   source_member=method_corpus_release.SOURCE_MEMBER,
                                   source_sha256=method_corpus_release.SOURCE_SHA256)


def _foundation_excerpt(zf, canonical_name, active):
    return _project_foundation_excerpt(zf, canonical_name, active,
                                       member_prefix=foundation_corpus_release.MEMBER_PREFIX)


def _content_binding(content_lock: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(content_lock, dict):
        raise _error("CG1_COMPILER_AUTHORITY_CONTENT_LOCK_MISSING", "A frozen project content lock is required for compiler selection authority.")
    lock_hash = content_lock.get("lock_hash")
    packs = content_lock.get("packs")
    # A project keeps the core row it locked, whichever installed identity that
    # was: core rows are content-addressed and old rows stay installed.  Our own
    # lock data is trusted; there is no hand-kept pin table to match it against.
    core = next((row for row in packs or [] if isinstance(row, dict) and row.get("pack_id") == CORE_PACK_ID), None)
    core_version = core.get("version") if isinstance(core, dict) else None
    pack_hash = (
        (core.get("pack_hash") or core.get("content_hash"))
        if isinstance(core, dict)
        else None
    )
    if (
        not (isinstance(lock_hash, str) and re.fullmatch(r"[0-9a-f]{64}", lock_hash))
        or not (isinstance(core_version, str) and core_version)
        or not (isinstance(pack_hash, str) and re.fullmatch(r"[0-9a-f]{64}", pack_hash))
    ):
        raise _error(
            "CG1_COMPILER_AUTHORITY_CONTENT_LOCK_INVALID",
            "The frozen project content lock lacks an exact core-pack version and hash.",
            details={"content_lock_hash": lock_hash, "core_pack_version": core_version, "core_pack_hash": pack_hash},
        )
    return {"content_lock_hash": lock_hash, "core_pack_id": CORE_PACK_ID, "core_pack_version": core_version, "core_pack_hash": pack_hash}


def build_compiler_selection_authority(
    vendor_dir: Path,
    *,
    content_lock: dict[str, Any],
    method_records: Iterable[dict[str, Any]],
    foundation_records: Iterable[dict[str, Any]],
    include_complete_foundations: bool = True,
) -> dict[str, Any]:
    """Build a deterministic compiler-backed authority snapshot.

    ``vendor_dir`` is supplied by server settings, never by a request; it is
    only the cache directory for the derived release corpus.  The returned
    dictionary is safe to embed in a sealed request after this method has
    verified the Bible-derived release corpus and the content lock.
    """

    content = _content_binding(content_lock)
    release = releases.select_release(key="foundations" if include_complete_foundations else "methods", consumer="selection")
    corpus_path, verified = releases.ensure_release(release, Path(vendor_dir))
    compiler = releases.thaw(releases.DESCRIPTOR.data["compiler"])
    projected = verified.project_catalog(method_records, foundation_records)
    payload: dict[str, Any] = {
        "schema": release.data["schema"],
        "factory": compiler,
        **release.bindings(),
        **projected,
        "content": content,
        "provider_policy": {
            "selection_ids_are_closed_world": True,
            "response_prose_grants_no_authority": True,
            "classification_for_selectable_records": "tianxia_rules",
            "nonselectable_reason_code": NOT_COMPILER_BACKED_CODE,
        },
    }
    payload["authority_sha256"] = sha256_json(payload)
    snapshot = CompilerSelectionAuthoritySnapshot(payload, _token=_SERVER_SNAPSHOT_TOKEN)
    # Do not hand a caller-provided catalog projection to the request builder
    # merely because this function could hash it.  The complete projection and
    # its source bindings are pinned above and must pass the same gate used for
    # persisted/request-provided payloads before admission.
    verify_compiler_selection_authority(snapshot, expected_content_lock=content_lock)
    return snapshot


def verify_compiler_selection_authority(
    payload: dict[str, Any],
    *,
    expected_content_lock: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Verify the self-consistency of a sealed authority payload."""

    if not isinstance(payload, dict) or payload.get("schema") not in {COMPILER_SELECTION_AUTHORITY_SCHEMA, RELEASED_COMPILER_SELECTION_AUTHORITY_SCHEMA, FOUNDATION_COMPILER_SELECTION_AUTHORITY_SCHEMA}:
        raise _error("CG1_DELEGATED_COMPILER_AUTHORITY_INVALID", "The delegated compiler-selection authority has an unknown schema.", status_code=409)
    release = releases.select_release(schema=payload["schema"], consumer="selection")
    bindings = release.bindings()
    for field, message in (
        ("foundation_corpus_release", "The Foundation release identity does not match the exact snapshot version."),
        ("method_corpus_release", "The Method corpus release identity does not match the exact snapshot version."),
    ):
        if (field in bindings and payload.get(field) != bindings[field]) or (field not in bindings and field in payload):
            raise _error("CG1_DELEGATED_COMPILER_AUTHORITY_PIN_MISMATCH", message, status_code=409)
    corpus_hash = release.data["corpus_sha256"]
    manifest_hash = release.data["manifest_sha256"]
    source_index_hash = release.data["active_source_index_sha256"]
    actual = sha256_json({key: value for key, value in payload.items() if key != "authority_sha256"})
    if actual != payload.get("authority_sha256"):
        raise _error("CG1_DELEGATED_COMPILER_AUTHORITY_TAMPERED", "The delegated compiler-selection authority hash does not match its evidence.", status_code=409, details={"expected": payload.get("authority_sha256"), "actual": actual})
    factory = payload.get("factory") or {}
    expected_factory = releases.thaw(releases.DESCRIPTOR.data["compiler"])
    if any(factory.get(key) != value for key, value in expected_factory.items()):
        raise _error("CG1_DELEGATED_COMPILER_AUTHORITY_PIN_MISMATCH", "The delegated compiler-selection authority is not bound to the pinned Factory dependency set.", status_code=409, details={"expected": expected_factory, "actual": factory})
    content = payload.get("content") or {}
    if (
        content.get("core_pack_id") != CORE_PACK_ID
        or not (isinstance(content.get("core_pack_version"), str) and content.get("core_pack_version"))
        or not (isinstance(content.get("core_pack_hash"), str) and re.fullmatch(r"[0-9a-f]{64}", content.get("core_pack_hash")))
    ):
        raise _error(
            "CG1_DELEGATED_COMPILER_AUTHORITY_CONTENT_MISMATCH",
            "The delegated compiler-selection authority is not bound to a core pack identity.",
            status_code=409,
            details={"actual": content},
        )
    if expected_content_lock is not None:
        expected_content = _content_binding(expected_content_lock)
        if content != expected_content:
            raise _error(
                "CG1_DELEGATED_COMPILER_AUTHORITY_CONTENT_STALE",
                "The delegated compiler-selection authority is bound to a different project content lock.",
                status_code=409,
                details={"expected": expected_content, "actual": content},
            )
    source_authority = payload.get("source_authority") or {}
    active_source_index = source_authority.get("active_source_index")
    if (
        source_authority.get("manifest_sha256") != manifest_hash
        or source_authority.get("active_source_index_sha256") != source_index_hash
        or not isinstance(active_source_index, list)
        or sha256_json(active_source_index) != source_index_hash
        or any(
            not isinstance(row, dict)
            or not isinstance(row.get("source_path"), str)
            or not isinstance(row.get("source_file_sha256"), str)
            or set(row) != {"source_path", "source_file_sha256"}
            for row in active_source_index
        )
    ):
        raise _error(
            "CG1_DELEGATED_COMPILER_AUTHORITY_SOURCE_INDEX_MISMATCH",
            "The delegated compiler-selection authority is not bound to the pinned active corpus source index.",
            status_code=409,
            details={
                "expected_manifest_sha256": manifest_hash,
                "actual_manifest_sha256": source_authority.get("manifest_sha256"),
                "expected_source_index_sha256": source_index_hash,
                "actual_source_index_sha256": source_authority.get("active_source_index_sha256"),
            },
        )
    source_index = {row["source_path"]: row["source_file_sha256"] for row in active_source_index}
    if len(source_index) != len(active_source_index):
        raise _error(
            "CG1_DELEGATED_COMPILER_AUTHORITY_SOURCE_INDEX_MISMATCH",
            "The delegated compiler-selection authority repeats an active corpus source path.",
            status_code=409,
        )
    projection = payload.get("projection") or {}
    method_records = (payload.get("method_choice") or {}).get("records")
    foundation_records = (payload.get("foundation_choice") or {}).get("records")
    backed_method_ids = (payload.get("method_choice") or {}).get("compiler_backed_ids")
    backed_foundation_ids = (payload.get("foundation_choice") or {}).get("compiler_backed_ids")
    expected_projection = releases.thaw(release.data["projection"])
    actual_projection = {
        "method_records_sha256": sha256_json(method_records),
        "foundation_records_sha256": sha256_json(foundation_records),
        "compiler_backed_method_ids_sha256": sha256_json(backed_method_ids),
        "compiler_backed_foundation_ids_sha256": sha256_json(backed_foundation_ids),
    }
    if projection != expected_projection or actual_projection != expected_projection:
        raise _error(
            "CG1_DELEGATED_COMPILER_AUTHORITY_PROJECTION_MISMATCH",
            "The delegated compiler-selection authority does not match the pinned complete Method/Foundation projection.",
            status_code=409,
            details={"expected": expected_projection, "declared": projection, "actual": actual_projection},
        )
    for slot_id in ("method_choice", "foundation_choice"):
        section = payload.get(slot_id) or {}
        records = section.get("records") if isinstance(section, dict) else None
        backed = section.get("compiler_backed_ids") if isinstance(section, dict) else None
        if not isinstance(records, dict) or not isinstance(backed, list) or backed != sorted(backed) or set(backed) != {key for key, row in records.items() if isinstance(row, dict) and row.get("selectable") is True}:
            raise _error("CG1_DELEGATED_COMPILER_AUTHORITY_INVALID", "The delegated compiler-selection authority has inconsistent option indexes.", status_code=409, details={"slot_id": slot_id})
        for choice_id, row in records.items():
            if (
                not isinstance(row, dict)
                or row.get("choice_id") != choice_id
                or row.get("classification") not in {"tianxia_rules", "unbacked"}
                or not isinstance(row.get("canonical_name"), str)
                or row.get("normalized_canonical_name") != normalize_canonical_option_name(row.get("canonical_name"))
                or row.get("corpus_sha256") != corpus_hash
                or row.get("compiler_sha256") != PINNED_COMPILER_SHA256
            ):
                raise _error("CG1_DELEGATED_COMPILER_AUTHORITY_INVALID", "The delegated compiler-selection authority contains an invalid option record.", status_code=409, details={"slot_id": slot_id, "choice_id": choice_id})
            if row.get("selectable") is True:
                source_path = row.get("source_path")
                if (
                    row.get("classification") != "tianxia_rules"
                    or not isinstance(source_path, str)
                    or source_path not in source_index
                    or row.get("source_file_sha256") != source_index[source_path]
                    or row.get("corpus_sha256") != corpus_hash
                    or row.get("compiler_sha256") != PINNED_COMPILER_SHA256
                    or not isinstance(row.get("source_text"), str)
                    or row.get("source_excerpt_sha256") != sha256(row["source_text"].encode("utf-8")).hexdigest()
                    or normalize_canonical_option_name(row.get("canonical_name")) not in normalize_canonical_option_name(row.get("source_text"))
                ):
                    raise _error("CG1_DELEGATED_COMPILER_AUTHORITY_INVALID", "A compiler-backed option lacks an exact active source excerpt.", status_code=409, details={"slot_id": slot_id, "choice_id": choice_id})
            elif row.get("reason_code") != NOT_COMPILER_BACKED_CODE:
                raise _error("CG1_DELEGATED_COMPILER_AUTHORITY_INVALID", "A non-backed option lacks the stable nonselectable diagnostic.", status_code=409, details={"slot_id": slot_id, "choice_id": choice_id})
    return deepcopy(payload)
