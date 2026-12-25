from __future__ import annotations

import io
import json
import os
import uuid
import zipfile
from contextlib import contextmanager, nullcontext
from contextvars import ContextVar
from copy import deepcopy
from pathlib import Path
from typing import Any, BinaryIO

from app.power_band import DEFAULT_POWER_BAND
from app.core import Database, FoundryError, canonical_json, sha256_json, utcnow
from contracts.canonical import (
    ZERO_HASH,
    canonical_record_hash,
    canonical_event_hash,
    canonical_project_document,
    canonical_project_hash,
)
from contracts.registry import SchemaRegistry
from security.integrity import IntegrityService

# Canonical validation still runs everywhere it ran before; only the durable
# audit row is opt-in.  Set this to 1/true/yes/on to record successful write
# boundaries again.
CANONICAL_VALIDATION_AUDIT_ENV = "TIANXIA_CANONICAL_VALIDATION_AUDIT"
_CANONICAL_VALIDATION_AUDIT_ENABLED_VALUES = frozenset({"1", "true", "yes", "on"})


def _canonical_validation_audit_enabled() -> bool:
    """Read the opt-in flag per call so a test or run can scope it."""

    return (
        os.environ.get(CANONICAL_VALIDATION_AUDIT_ENV, "").strip().lower()
        in _CANONICAL_VALIDATION_AUDIT_ENABLED_VALUES
    )

# Operation-scoped memo for derived, identity-keyed facts about a project, for
# example ("user_locks", db, project, revision, project hash) -> the owner lock
# values parsed once instead of re-parsing the whole project document on every
# Path resolution.
_PROJECT_LOCK_SCOPE_MEMO: ContextVar[dict[tuple[Any, ...], Any] | None] = ContextVar(
    "tianxia_project_lock_scope_memo", default=None
)


def ensure_project_lock_proof_cache_scope():
    """Enter a memo scope unless the caller already runs inside one."""

    if _PROJECT_LOCK_SCOPE_MEMO.get() is not None:
        return nullcontext()
    return project_lock_proof_cache_scope()


@contextmanager
def project_lock_proof_cache_scope():
    memo_token = _PROJECT_LOCK_SCOPE_MEMO.set({})
    try:
        yield
    finally:
        _PROJECT_LOCK_SCOPE_MEMO.reset(memo_token)


def _initial_state(project_id: str) -> dict[str, Any]:
    return {
        "schema_version": "TianxiaFoundry.ProjectState.v1",
        "project_id": project_id,
        "selections": {},
        "metadata": {},
        "retired_record_ids": [],
        "migration_history": [],
        "reversed_event_ids": [],
        "superseded_event_ids": [],
    }


def _add_selection(state: dict[str, Any], content_type: str, record_id: str) -> None:
    values = state["selections"].setdefault(content_type, [])
    if record_id not in values:
        values.append(record_id)
        values.sort()
    if record_id in state["retired_record_ids"]:
        state["retired_record_ids"].remove(record_id)


def _retire_selection(state: dict[str, Any], record_id: str) -> None:
    for values in state["selections"].values():
        if record_id in values:
            values.remove(record_id)
    if record_id not in state["retired_record_ids"]:
        state["retired_record_ids"].append(record_id)
        state["retired_record_ids"].sort()


class ProjectStore:
    """Persistent character projects with canonical external documents.

    SQLite columns are internal persistence/read-model fields. ``projects.project_json``
    is always the canonical ``CharacterProject.v1`` document after Phase 2R migration.
    ``events.event_json`` is always a canonical ``AdvancementEvent.v1`` document.
    """

    BUILDER_PERSISTENCE_STATES = {"temporary", "saved_draft", "completed"}

    def delete_project_permanently(self, project_id: str) -> dict[str, Any]:
        """Back up and remove only an eligible project's own rows and files."""
        from project_store.permanent_deletion import PermanentProjectDeletion

        return PermanentProjectDeletion(self.db).delete(project_id)

    def __init__(self, db: Database, *, integrity: IntegrityService | None = None):
        self.db = db
        self.integrity = integrity or IntegrityService.for_database(db)
        self.registry = SchemaRegistry(db.settings.root_dir)

    def _cached_non_aspect_authority(self):
        """Load the authenticated non-Aspect authority once per store.

        Proof-bound record reconstruction can visit the same authority surface
        hundreds of times while replaying a project.  The authority service
        verifies its sealed source files during construction, so recreating it
        for every record is both needlessly expensive and obscures the
        snapshot-vs-live boundary.  Callers may still inject a service for
        tests or an already-authenticated transaction.
        """
        authority = getattr(self, "_non_aspect_authority_cache", None)
        if authority is None:
            from non_aspect_authority import NonAspectAuthorityService

            authority = NonAspectAuthorityService(self.db)
            self._non_aspect_authority_cache = authority
        return authority

    @classmethod
    def _validate_builder_persistence_state(cls, state: str) -> str:
        normalized = str(state or "").strip()
        if normalized not in cls.BUILDER_PERSISTENCE_STATES:
            raise FoundryError(
                "CHARACTER_BUILDER_LIFECYCLE_INVALID",
                "The character-builder persistence state is invalid.",
                details={"state": state},
            )
        return normalized

    @staticmethod
    def _builder_lifecycle_row(conn, project_id: str):
        return conn.execute(
            "SELECT project_id,persistence_state,lifecycle_source,created_at,updated_at FROM character_builder_project_lifecycle WHERE project_id=?",
            (project_id,),
        ).fetchone()

    @classmethod
    def _set_builder_lifecycle(cls, conn, project_id: str, state: str, *, source: str) -> None:
        normalized = cls._validate_builder_persistence_state(state)
        now = utcnow()
        conn.execute(
            """INSERT INTO character_builder_project_lifecycle(project_id,persistence_state,lifecycle_source,created_at,updated_at)
               VALUES(?,?,?,?,?)
               ON CONFLICT(project_id) DO UPDATE SET
                 persistence_state=excluded.persistence_state,
                 lifecycle_source=excluded.lifecycle_source,
                 updated_at=excluded.updated_at""",
            (project_id, normalized, source, now, now),
        )

    @staticmethod
    def _lifecycle_projection(row) -> dict[str, Any]:
        if row is None:
            return {
                "persistence_state": "legacy_persistent",
                "is_temporary": False,
                "display_label": "Saved / existing",
                "plain_explanation": "This existing character is retained.",
            }
        state = str(row["persistence_state"])
        labels = {
            "temporary": ("Temporary", "Disappears if abandoned or the Factory closes before you save it."),
            "saved_draft": ("Saved Draft", "Retained for later."),
            "completed": ("Completed/Built", "Retained as a completed or built character."),
        }
        label, explanation = labels[state]
        return {
            "persistence_state": state,
            "is_temporary": state == "temporary",
            "display_label": label,
            "plain_explanation": explanation,
            "lifecycle_source": row["lifecycle_source"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def builder_lifecycle(self, project_id: str) -> dict[str, Any]:
        with self.db.connection() as conn:
            exists = conn.execute("SELECT 1 FROM projects WHERE project_id=?", (project_id,)).fetchone()
            if not exists:
                raise FoundryError("PROJECT_NOT_FOUND", "No character project has that ID.", status_code=404)
            return self._lifecycle_projection(self._builder_lifecycle_row(conn, project_id))

    def mark_builder_completed(self, project_id: str, *, source: str = "character_build_completed") -> dict[str, Any]:
        with self.db.transaction() as conn:
            exists = conn.execute("SELECT 1 FROM projects WHERE project_id=?", (project_id,)).fetchone()
            if not exists:
                raise FoundryError("PROJECT_NOT_FOUND", "No character project has that ID.", status_code=404)
            row = self._builder_lifecycle_row(conn, project_id)
            if row is not None:
                self._set_builder_lifecycle(conn, project_id, "completed", source=source)
            return self._lifecycle_projection(self._builder_lifecycle_row(conn, project_id))

    # Tables whose rows exist only because the owner acted in the builder.
    OWNER_INPUT_TABLES = ("character_creation_runs", "character_creation_brief_edits")

    def cleanup_temporary_projects(self, *, reason: str) -> dict[str, Any]:
        with self.db.transaction() as conn:
            project_ids = [
                row[0] for row in conn.execute(
                    """SELECT project_id FROM character_builder_project_lifecycle l
                       WHERE persistence_state='temporary' AND NOT EXISTS
                       (SELECT 1 FROM project_deletion_requests q WHERE q.project_id=l.project_id AND q.status IN ('queued','failed'))
                       ORDER BY project_id"""
                )
            ]
            skipped_project_ids = []
            retained_history_project_ids = []
            for project_id in project_ids:
                active_run = conn.execute(
                    "SELECT run_id FROM character_creation_runs WHERE project_id=? AND status IN ('PREPARING_REQUEST','WAITING_FOR_RESPONSE','READY_FOR_REVIEW','NEEDS_REVIEW') LIMIT 1",
                    (project_id,),
                ).fetchone()
                if active_run:
                    skipped_project_ids.append(project_id)
                    continue
                has_attempt_history = conn.execute(
                    "SELECT 1 FROM character_creation_attempt_history WHERE project_id=? LIMIT 1",
                    (project_id,),
                ).fetchone() is not None
                if has_attempt_history:
                    self._set_builder_lifecycle(
                        conn,
                        project_id,
                        "saved_draft",
                        source="startup_cleanup_retained_attempt_history",
                    )
                    retained_history_project_ids.append(project_id)
                    continue
                conn.execute(
                    "INSERT INTO character_builder_temporary_delete_authorizations(project_id,reason,authorized_at) VALUES(?,?,?)",
                    (project_id, reason, utcnow()),
                )
                conn.execute("DELETE FROM ai_provider_runs WHERE project_id=?", (project_id,))
                deleted = conn.execute("DELETE FROM projects WHERE project_id=?", (project_id,)).rowcount
                if deleted != 1:
                    raise FoundryError(
                        "CHARACTER_BUILDER_TEMPORARY_CLEANUP_FAILED",
                        "Abandoned temporary characters could not be cleaned safely.",
                        details={"project_id": project_id, "reason": reason},
                        status_code=500,
                    )
                conn.execute("DELETE FROM character_builder_temporary_delete_authorizations WHERE project_id=?", (project_id,))
        removed_project_ids = [
            project_id
            for project_id in project_ids
            if project_id not in skipped_project_ids and project_id not in retained_history_project_ids
        ]
        return {
            "reason": reason,
            "removed_project_ids": removed_project_ids,
            "removed_count": len(removed_project_ids),
            "skipped_active_project_ids": skipped_project_ids,
            "retained_history_project_ids": retained_history_project_ids,
        }

    def _record_validation(
        self,
        conn,
        *,
        family: str,
        key: str,
        version: str,
        boundary: str,
        valid: bool,
        diagnostics: list[dict[str, Any]],
        object_hash: str | None,
    ) -> None:
        conn.execute(
            """INSERT INTO canonical_object_validations(
                object_family,object_key,schema_version,boundary,valid,diagnostics_json,object_hash,validated_at
            ) VALUES(?,?,?,?,?,?,?,?)""",
            (family, key, version, boundary, 1 if valid else 0, canonical_json(diagnostics), object_hash, utcnow()),
        )

    @staticmethod
    def _should_record_validation(*, valid: bool) -> bool:
        """Decide whether this validation earns a durable audit row.

        A failure is always recorded: it is rare and it is the only durable
        trace of what was rejected.  Successful writes are recorded only when
        the owner opts in.
        """

        if not valid:
            return True
        return _canonical_validation_audit_enabled()

    def _validate_or_raise(self, obj: dict[str, Any], *, boundary: str, family: str, key: str, conn=None) -> None:
        report = self.registry.report(obj)
        if conn is not None and self._should_record_validation(valid=report["valid"]):
            self._record_validation(
                conn,
                family=family,
                key=key,
                version=report["schema_version"],
                boundary=boundary,
                valid=report["valid"],
                diagnostics=report["diagnostics"],
                # Computed here rather than as an argument so a skipped audit
                # row also skips hashing the object.
                object_hash=sha256_json(obj),
            )
        if not report["valid"]:
            raise FoundryError(
                "CANONICAL_SCHEMA_VALIDATION_FAILED",
                f"{family} failed canonical validation at {boundary}.",
                details={"schema_version": report["schema_version"], "diagnostics": report["diagnostics"]},
            )

    def _latest_build_id(self, conn) -> str:
        row = conn.execute("SELECT build_id FROM catalog_builds ORDER BY created_at DESC LIMIT 1").fetchone()
        return row[0] if row else "catalog.unbuilt"

    def installed_rules_sha256(self) -> str:
        """Which rules are installed now: the published packs and their content hashes."""
        with self.db.connection() as conn:
            return sha256_json([list(row) for row in conn.execute(
                "SELECT pack_id,pack_hash FROM content_packs WHERE lifecycle_state='published' ORDER BY pack_id"
            )])

    @staticmethod
    def _project_locks(conn, project_id: str) -> list[dict[str, Any]]:
        """The rules packs the project reads: the published ones."""
        return [dict(row) for row in conn.execute(
            "SELECT pack_id,version,pack_hash FROM project_content_locks WHERE project_id=? ORDER BY pack_id",
            (project_id,),
        )]

    def _validate_constructed_art_record(self, record: dict[str, Any]) -> dict[str, Any]:
        """Authenticate one constructed record with the correct authority root."""
        from character_creation.constructed_arts.records import (
            constructed_art_contract,
            validate_constructed_art_record,
        )

        contract = constructed_art_contract(record)
        kwargs: dict[str, Any] = {"root_dir": self.db.settings.root_dir}
        if isinstance(contract, dict) and contract.get("kind") in {"manual", "recorded_art"}:
            kwargs["factory_root"] = self.db.settings.root_dir
        return validate_constructed_art_record(record, **kwargs)

    def insert_constructed_art_records(self, conn, project_id: str, records: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Lock Factory-constructed art records into the project snapshot.

        Each record is re-derived before insertion.  An existing row must be
        byte-identical (idempotent replay); different bytes under the same
        deterministic identity are a conflict.  Returns one receipt per record.
        """
        from character_creation.constructed_arts.records import CONSTRUCTED_ART_PACK_IDS

        receipts: list[dict[str, Any]] = []
        for record in records:
            binding = record.get("content_binding") if isinstance(record, dict) else None
            if not isinstance(binding, dict) or binding.get("pack_id") not in CONSTRUCTED_ART_PACK_IDS:
                raise FoundryError(
                    "CONSTRUCTED_ART_RECORD_INVALID",
                    "Only a Factory-constructed art under a constructed pack may be locked this way.",
                    details={"project_id": project_id, "record_id": (record or {}).get("record_id") if isinstance(record, dict) else None},
                )
            self._validate_constructed_art_record(record)
            self._validate_or_raise(
                record,
                boundary="constructed_art_lock",
                family="rules_catalog_record",
                key=record["record_id"],
                conn=conn,
            )
            exact = canonical_json(record)
            existing = conn.execute(
                "SELECT pack_id,pack_version,record_hash,record_json FROM project_locked_records WHERE project_id=? AND record_id=?",
                (project_id, record["record_id"]),
            ).fetchone()
            if existing:
                same = (
                    existing["pack_id"] == binding["pack_id"]
                    and existing["pack_version"] == binding["pack_version"]
                    and existing["record_hash"] == record["record_hash"]
                    and existing["record_json"] == exact
                )
                if not same:
                    raise FoundryError(
                        "PROJECT_CONSTRUCTED_ART_CONFLICT",
                        "The deterministic constructed-art identity is already bound to different bytes.",
                        details={"project_id": project_id, "record_id": record["record_id"]},
                        status_code=409,
                    )
                receipts.append({"record_id": record["record_id"], "record_hash": record["record_hash"], "status": "idempotent"})
                continue
            conn.execute(
                "INSERT INTO project_own_records(project_id,record_id,pack_id,pack_version,record_hash,record_json) VALUES(?,?,?,?,?,?)",
                (project_id, record["record_id"], binding["pack_id"], binding["pack_version"], record["record_hash"], exact),
            )
            receipts.append({"record_id": record["record_id"], "record_hash": record["record_hash"], "status": "locked"})
        return receipts

    def _reconstruct_project(self, conn, project_id: str) -> dict[str, Any]:
        row = conn.execute("SELECT * FROM projects WHERE project_id=?", (project_id,)).fetchone()
        if not row:
            raise FoundryError("PROJECT_NOT_FOUND", "No character project has that ID.", status_code=404)
        project = json.loads(row["project_json"])
        # Reconstruction validates persisted bytes, not merely the schema document.
        return project

    def create_project(
        self,
        *,
        working_name: str,
        quality_target: str = DEFAULT_POWER_BAND,
        user_locks: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        project_id = str(uuid.uuid4())
        now = utcnow()
        with self.db.transaction() as conn:
            resolved = [
                dict(row) for row in conn.execute(
                    "SELECT pack_id,version,pack_hash FROM content_packs WHERE lifecycle_state='published' ORDER BY pack_id"
                )
            ]
            build_id = self._latest_build_id(conn)
            project = canonical_project_document(
                project_id=project_id,
                name=working_name,
                revision=0,
                status="draft",
                created_at=now,
                updated_at=now,
                catalog_build_id=build_id,
                pack_locks=resolved,
                user_locks=user_locks,
                event_count=0,
                head_hash=None,
            )
            self._validate_or_raise(project, boundary="project_create", family="character_project", key=project_id, conn=conn)
            project_hash = canonical_project_hash(project)
            conn.execute(
                """INSERT INTO projects(project_id,working_name,status,revision,created_at,updated_at,target_factory_version,
                target_candidate_schema_version,catalog_build_hash,quality_target,project_json,
                compatibility_projection_status,compile_status,consumer_verification_status,canonical_project_hash,
                canonical_schema_version,contract_status)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    project_id, working_name, project["status"], 0, now, now,
                    project["factory_target"]["producer"], project["factory_target"]["candidate_schema"],
                    build_id, quality_target, canonical_json(project),
                    "DRAFT_COMPATIBILITY_PROJECTION_NOT_FACTORY_COMPILABLE", "NOT_IMPLEMENTED_PHASE2R",
                    "NOT_RUN_NO_COMPILED_CHARACTER", project_hash, project["schema_version"], "valid",
                ),
            )
            self._set_builder_lifecycle(
                conn, project_id, 'temporary', source="guided_builder_create"
            )
        return self.get_project(project_id)

    def list_projects(self) -> list[dict[str, Any]]:
        with self.db.connection() as conn:
            # project_json is stored last in the projects table; columns
            # stored after it force a full overflow-page walk per row, so
            # this read selects only the columns stored before it.
            rows = [dict(r) for r in conn.execute(
                """SELECT p.project_id,p.working_name,p.status,p.revision,p.created_at,p.updated_at,
                          l.persistence_state AS builder_persistence_state,l.lifecycle_source,l.created_at AS lifecycle_created_at,l.updated_at AS lifecycle_updated_at,
                          (SELECT COUNT(*) FROM character_creation_runs r WHERE r.project_id=p.project_id) AS character_creation_run_count
                   FROM projects p LEFT JOIN character_builder_project_lifecycle l ON l.project_id=p.project_id
                   WHERE NOT EXISTS (SELECT 1 FROM project_deletion_requests q
                       WHERE q.project_id=p.project_id AND q.status IN ('queued','failed'))
                   ORDER BY p.updated_at DESC"""
            )]
            for row in rows:
                lifecycle_row = None
                if row.get("builder_persistence_state"):
                    lifecycle_row = {
                        "persistence_state": row["builder_persistence_state"],
                        "lifecycle_source": row.pop("lifecycle_source"),
                        "created_at": row.pop("lifecycle_created_at"),
                        "updated_at": row.pop("lifecycle_updated_at"),
                    }
                else:
                    row.pop("lifecycle_source", None); row.pop("lifecycle_created_at", None); row.pop("lifecycle_updated_at", None)
                lifecycle = self._lifecycle_projection(lifecycle_row)
                row["builder_lifecycle"] = lifecycle
                row["builder_persistence_state"] = lifecycle["persistence_state"]
            return rows

    def get_project(self, project_id: str) -> dict[str, Any]:
        with self.db.connection() as conn:
            row = conn.execute("SELECT * FROM projects WHERE project_id=?", (project_id,)).fetchone()
            if not row:
                raise FoundryError("PROJECT_NOT_FOUND", "No character project has that ID.", status_code=404)
            result = dict(row)
            project = json.loads(result.pop("project_json"))
            result["project"] = project
            result["content_locks"] = self._project_locks(conn, project_id)
            result["builder_lifecycle"] = self._lifecycle_projection(self._builder_lifecycle_row(conn, project_id))
            result["builder_persistence_state"] = result["builder_lifecycle"]["persistence_state"]
            result["event_count"] = conn.execute("SELECT COUNT(*) FROM events WHERE project_id=?", (project_id,)).fetchone()[0]
            result["draft_event_count"] = conn.execute("SELECT COUNT(*) FROM draft_events WHERE project_id=?", (project_id,)).fetchone()[0]
            return result

    def materialize_server_derived_user_lock(
        self,
        project_id: str,
        *,
        field: str,
        value: Any,
        source: str,
        lock_id: str,
    ) -> dict[str, Any]:
        """Materialize a server-derived acceptance artifact without changing owner revision.

        This is intentionally separate from ``append_user_locks``.  The
        delegated final grant plan is derived only after response validation,
        may be installed in an isolated scratch database, and is installed in
        the live project only inside Finalize's atomic precommit boundary.  It
        is not a new owner choice and therefore does not invalidate the
        revision-bound Stage 1 prompt or typed owner-choice snapshot.
        """
        if not isinstance(field, str) or not field.strip():
            raise FoundryError("SERVER_DERIVED_LOCK_INVALID", "A server-derived lock requires a non-empty field.")
        if not isinstance(lock_id, str) or not lock_id.strip():
            raise FoundryError("SERVER_DERIVED_LOCK_INVALID", "A server-derived lock requires a stable lock ID.")
        already_materialized = False
        with self.db.transaction() as conn:
            row = conn.execute("SELECT * FROM projects WHERE project_id=?", (project_id,)).fetchone()
            if not row:
                raise FoundryError("PROJECT_NOT_FOUND", "No character project has that ID.", status_code=404)
            old = json.loads(row["project_json"])
            existing = [item for item in old.get("user_locks") or [] if isinstance(item, dict)]
            prior = next((item for item in existing if item.get("field") == field), None)
            if prior is not None:
                if prior.get("value") != value:
                    raise FoundryError(
                        "CG1_DELEGATED_FINAL_GRANT_PLAN_IMMUTABLE",
                        "A different server-derived delegated grant plan is already materialized for this project.",
                        details={"field": field, "lock_id": prior.get("lock_id")},
                        status_code=409,
                    )
                already_materialized = True
            if already_materialized:
                pass
            elif any(item.get("lock_id") == lock_id for item in existing):
                raise FoundryError(
                    "SERVER_DERIVED_LOCK_ID_DUPLICATE",
                    "The stable server-derived lock ID is already used by another project lock.",
                    details={"lock_id": lock_id},
                    status_code=409,
                )
            else:
                revision = int(row["revision"])
                additions = [
                    *existing,
                    {
                        "lock_id": lock_id,
                        "field": field,
                        "value": deepcopy(value),
                        "created_revision": revision,
                        "source": str(source or "server-derived"),
                    },
                ]
                now = utcnow()
                # The project document keeps the lock it was made with.
                frozen_content_lock = deepcopy(old["content_lock"])
                updated = canonical_project_document(
                    project_id=project_id,
                    name=old["name"],
                    revision=revision,
                    status=old["status"],
                    created_at=old["created_at"],
                    updated_at=now,
                    catalog_build_id=frozen_content_lock["catalog_build_id"],
                    pack_locks=frozen_content_lock["packs"],
                    user_locks=additions,
                    source_inputs=old["source_inputs"],
                    event_count=old["event_stream"]["count"],
                    head_hash=old["event_stream"].get("head_hash"),
                    active_stage=old.get("active_stage"),
                    stage_commits=old["stage_commits"],
                    generated_artifacts=old["generated_artifacts"],
                    candidates=old["candidates"],
                    acceptance=old["acceptance"],
                )
                updated["content_lock"] = frozen_content_lock
                self._validate_or_raise(updated, boundary="server_derived_lock_materialization", family="character_project", key=project_id, conn=conn)
                conn.execute(
                    "UPDATE projects SET working_name=?,status=?,revision=?,updated_at=?,project_json=?,canonical_project_hash=?,canonical_schema_version=?,contract_status='valid' WHERE project_id=?",
                    (
                        updated["name"], updated["status"], revision, updated["updated_at"],
                        canonical_json(updated), canonical_project_hash(updated), updated["schema_version"], project_id,
                    ),
                )
        return self.get_project(project_id)

    def _resolve_locked_record(
        self,
        conn,
        project_id: str,
        record_id: str,
    ) -> dict[str, Any] | None:
        # Live catalog rows are discovery/read-model projections only.
        # Authority resolution is strictly from the project's locked snapshot.
        return self._resolve_locked_record_after_proof(
            conn,
            project_id,
            record_id,
        )

    def _resolve_locked_record_after_proof(
        self,
        conn,
        project_id: str,
        record_id: str,
        *,
        authority_service: Any | None = None,
        method_version: str | None = None,
        foundation_version: str | None = None,
    ) -> dict[str, Any] | None:
        """Resolve one locked record of a project."""
        if method_version is not None and record_id.startswith("METHOD-"):
            return self._resolve_project_locked_method_version_after_proof(
                conn, project_id, record_id, method_version, authority_service=authority_service,
            )
        row = conn.execute(
            "SELECT record_hash,record_json FROM project_locked_records WHERE project_id=? AND record_id=?",
            (project_id, record_id),
        ).fetchone()
        # Legacy projects remain readable from already-persisted snapshots, but
        # no live-catalog fallback is permitted.
        if not row:
            return self._resolve_project_locked_authority_projection_after_proof(
                conn,
                project_id,
                record_id,
                authority_service=authority_service,
            )
        record = json.loads(row["record_json"])
        if foundation_version is not None and record.get("content_type") == "foundation":
            return self._resolve_project_locked_foundation_after_proof(
                conn, project_id, record_id, authority_service=authority_service, version=foundation_version,
            )
        if record.get("content_type") == "cultivation_method" or record_id.startswith("METHOD-"):
            fallback = self._resolve_project_locked_method_after_proof(
                conn, project_id, record_id, authority_service=authority_service,
            )
            if fallback is not None:
                return fallback
        if record_id.startswith("tianxia.path."):
            return self._resolve_project_locked_path_after_proof(
                conn, project_id, record_id, authority_service=authority_service,
            )
        if record_id.startswith(("tianxia.subpath.", "tianxia.tradition.")):
            fallback = self._resolve_project_locked_subpath_after_proof(
                conn, project_id, record_id, authority_service=authority_service,
            )
            if fallback is not None:
                return fallback
        # Foundation IDs are source-owned stable IDs, not a namespace we can
        # safely infer from a prefix.  The immutable row's content type is the
        # authority boundary; use the typed projection for every Foundation,
        # including rows such as ``true_blackblood_physique_v0_2C``.
        if record.get("content_type") == "foundation" or record_id.startswith(("ancient_", "FOUNDATION_")):
            fallback = self._resolve_project_locked_foundation_after_proof(
                conn, project_id, record_id, authority_service=authority_service,
            )
            if fallback is not None:
                return fallback
        if record_id.startswith(("tianxia.background.", "tianxia.background_")) and not record.get("compatibility", {}).get("factory", {}).get("stage2_authority", {}).get("authority_complete"):
            fallback = self._resolve_project_locked_background_after_proof(conn, project_id, record_id)
            if fallback is not None:
                return fallback
        if record_id.startswith("tianxia.origin_insight.") and not record.get("compatibility", {}).get("factory", {}).get("stage2_authority", {}).get("authority_complete"):
            fallback = self._resolve_project_locked_origin_insight_after_proof(conn, project_id, record_id)
            if fallback is not None:
                return fallback
        return record

    def _resolve_project_locked_origin_insight_after_proof(self, conn, project_id: str, record_id: str) -> dict[str, Any] | None:
        if not isinstance(record_id, str) or not record_id.startswith("tianxia.origin_insight."):
            return None
        row = conn.execute(
            "SELECT record_hash,record_json FROM project_locked_records WHERE project_id=? AND record_id=?",
            (project_id, record_id),
        ).fetchone()
        if not row:
            return None
        record = json.loads(row["record_json"])
        if record.get("compatibility", {}).get("factory", {}).get("stage2_authority", {}).get("authority_complete"):
            return record
        projected = deepcopy(record)
        compatibility = deepcopy(projected.get("compatibility") or {})
        legality_channels = projected.get("legality", {}).get("acquisition_channels") or []
        channels = [value for value in legality_channels if isinstance(value, str)] or ["origin-selection"]
        stage2_authority = {
            "authority_complete": True,
            "allowed_kinds": ["origin_insight_acquisition"],
            "allowed_channels": channels,
            "rule_id": f"catalog.{record_id}.origin-insight-acquisition.v1",
        }
        compatibility.setdefault("factory", {})["stage2_authority"] = stage2_authority
        projected["compatibility"] = compatibility
        projected["record_hash"] = canonical_record_hash(projected)
        return projected

    def _resolve_project_locked_background_content_after_proof(self, conn, project_id: str, record_id: str) -> dict[str, Any] | None:
        """Add the Background route kind to canonical records.

        Background package events use the executable canonical
        records after owner-facing route IDs are resolved.  The base catalog
        authority must therefore expose the additional Background event kind
        without changing the immutable snapshot bytes.
        """
        if not isinstance(record_id, str):
            return None
        row = conn.execute(
            "SELECT record_hash,record_json FROM project_locked_records WHERE project_id=? AND record_id=?",
            (project_id, record_id),
        ).fetchone()
        if not row:
            return None
        record = json.loads(row["record_json"])
        if record.get("content_type") not in {"aspect", "talent"}:
            return None
        projected = deepcopy(record)
        compatibility = deepcopy(projected.get("compatibility") or {})
        stage2_authority = deepcopy(compatibility.setdefault("factory", {}).get("stage2_authority") or {})
        if not stage2_authority.get("authority_complete"):
            return None
        allowed_kinds = list(stage2_authority.get("allowed_kinds") or [])
        allowed_channels = list(stage2_authority.get("allowed_channels") or [])
        background_kind = (
            "background_aspect_acquisition"
            if record.get("content_type") == "aspect"
            else "background_talent_acquisition"
        )
        if background_kind not in allowed_kinds:
            allowed_kinds.append(background_kind)
        if "background-grant" not in allowed_channels:
            allowed_channels.append("background-grant")
        stage2_authority.update({
            "authority_complete": True,
            "allowed_kinds": allowed_kinds,
            "allowed_channels": allowed_channels,
        })
        compatibility.setdefault("factory", {})["stage2_authority"] = stage2_authority
        projected["compatibility"] = compatibility
        projected["record_hash"] = canonical_record_hash(projected)
        return projected

    def _resolve_project_locked_authority_projection_after_proof(
        self,
        conn,
        project_id: str,
        record_id: str,
        *,
        authority_service: Any | None = None,
    ) -> dict[str, Any] | None:
        return (
            self._resolve_project_locked_non_aspect_after_proof(
                conn,
                project_id,
                record_id,
                authority_service=authority_service,
            )
            or self._resolve_project_locked_background_after_proof(conn, project_id, record_id)
            or self._resolve_project_locked_origin_insight_after_proof(conn, project_id, record_id)
            or self._resolve_project_locked_background_content_after_proof(conn, project_id, record_id)
        )

    def _resolve_project_locked_non_aspect_after_proof(
        self,
        conn,
        project_id: str,
        record_id: str,
        *,
        authority_service: Any | None = None,
    ) -> dict[str, Any] | None:
        return (
            self._resolve_project_locked_method_after_proof(
                conn, project_id, record_id, authority_service=authority_service,
            )
            or self._resolve_project_locked_path_after_proof(
                conn,
                project_id,
                record_id,
                authority_service=authority_service,
            )
            or self._resolve_project_locked_subpath_after_proof(
                conn, project_id, record_id, authority_service=authority_service,
            )
            or self._resolve_project_locked_foundation_after_proof(
                conn, project_id, record_id, authority_service=authority_service,
            )
        )

    def _resolve_project_locked_subpath_after_proof(
        self,
        conn,
        project_id: str,
        record_id: str,
        *,
        authority_service: Any | None = None,
    ) -> dict[str, Any] | None:
        if not isinstance(record_id, str) or ".feature." in record_id or not record_id.startswith(("tianxia.subpath.", "tianxia.tradition.")):
            return None
        row = conn.execute(
            "SELECT record_hash,record_json FROM project_locked_records WHERE project_id=? AND record_id=?",
            (project_id, record_id),
        ).fetchone()
        if not row:
            # The live NS1R registry is discovery authority only.  A selected
            # Subpath/Tradition is executable for this project only when the
            # exact canonical catalog bytes are present in its immutable
            # project-scoped snapshot.
            return None
        snapshot = json.loads(row["record_json"])
        authority = authority_service or self._cached_non_aspect_authority()
        # Rebuild the typed event contract from the exact immutable snapshot
        # row.  The live registry may authenticate the projection schema, but
        # it must not supply project-specific ownership/features after the
        # project lock has been proved.
        projected = authority.project_locked_subpath_catalog_record(
            record_id,
            snapshot_record=snapshot,
        )
        return projected

    def _resolve_project_locked_foundation_after_proof(
        self,
        conn,
        project_id: str,
        record_id: str,
        *,
        authority_service: Any | None = None,
        version: str | None = None,
    ) -> dict[str, Any] | None:
        if not isinstance(record_id, str):
            return None
        row = conn.execute(
            "SELECT record_hash,record_json FROM project_locked_records WHERE project_id=? AND record_id=?",
            (project_id, record_id),
        ).fetchone()
        if not row:
            # Do not turn a live Foundation catalog match into project
            # authority.  The exact canonical Foundation row must be present
            # in this project's immutable snapshot first.
            return None
        snapshot = json.loads(row["record_json"])
        if snapshot.get("content_type") != "foundation":
            return None
        authority = authority_service or self._cached_non_aspect_authority()
        projected = authority.project_locked_foundation_catalog_record(
            record_id,
            snapshot_record=snapshot,
            mechanical=version not in {None, "P2A"},
        )
        return projected

    def _resolve_event_bound_foundation_after_proof(
        self, conn, project_id: str, record_id: str, bindings: list[Any], *,
        authority_service: Any | None = None,
    ) -> dict[str, Any] | None:
        derived = [binding for binding in bindings if isinstance(binding, dict)
                   and binding.get("pack_id") == "tianxia.non_aspect.authority"]
        record = self._resolve_project_locked_foundation_after_proof(
            conn, project_id, record_id, authority_service=authority_service,
            version=derived[0].get("pack_version") if derived else None,
        )
        if record is None:
            return None
        return record

    def _resolve_project_locked_background_after_proof(self, conn, project_id: str, record_id: str) -> dict[str, Any] | None:
        """Attach typed C1A authority to the owner-facing Background projections.

        The Background supplement intentionally owns the stable creator-facing
        IDs, while the typed C1A aspect/talent rows own the executable Stage 2
        rules.  Rebuild the alias only from the complete immutable project
        snapshot; never consult the live catalog for this authority boundary.
        """
        if not isinstance(record_id, str) or not record_id.startswith(("tianxia.background.", "tianxia.background_")):
            return None
        row = conn.execute(
            "SELECT record_hash,record_json FROM project_locked_records WHERE project_id=? AND record_id=?",
            (project_id, record_id),
        ).fetchone()
        if not row:
            return None
        record = json.loads(row["record_json"])
        existing = record.get("compatibility", {}).get("factory", {}).get("stage2_authority", {})
        if existing.get("authority_complete"):
            return record

        def snapshot_record_for(snapshot_record_id: str) -> dict[str, Any] | None:
            candidate = conn.execute(
                "SELECT record_hash,record_json FROM project_locked_records WHERE project_id=? AND record_id=?",
                (project_id, snapshot_record_id),
            ).fetchone()
            if not candidate:
                return None
            value = json.loads(candidate["record_json"])
            authority = value.get("compatibility", {}).get("factory", {}).get("stage2_authority")
            return value if isinstance(authority, dict) and authority.get("authority_complete") else None

        authority_record: dict[str, Any] | None = None
        # Background projections retain owner-facing IDs, while the executable
        # route/ability contract is published by the authenticated non-Aspect
        # authority.  Keep the route-to-canonical relation together for every
        # Background-shaped record so alias rows never fall back to a guessed
        # ``tianxia.aspect.<suffix>`` ID.
        from non_aspect_authority import NonAspectAuthorityService

        authority = getattr(self, "_background_authority_cache", None)
        if authority is None:
            authority = NonAspectAuthorityService(self.db)
            self._background_authority_cache = authority
        route_authority = authority.background_route_authority.get(record_id) or {}
        route_authority_sources = (
            [route_authority]
            if record_id.startswith("tianxia.background.")
            else list(authority.background_route_authority.values())
        )
        route_targets_by_choice: dict[str, set[str | None]] = {}
        for authority_source in route_authority_sources:
            for route in authority_source.get("route_options") or []:
                if not isinstance(route, dict):
                    continue
                target = route.get("canonical_aspect_id")
                target = target if isinstance(target, str) and target else None
                for choice_key in ("background_aspect_choice_id", "background_talent_choice_id"):
                    choice_id = route.get(choice_key)
                    if isinstance(choice_id, str) and choice_id:
                        route_targets_by_choice.setdefault(choice_id, set()).add(target)

        def authenticated_canonical_aspect_id(choice_id: str) -> str | None:
            targets = route_targets_by_choice.get(choice_id)
            if not targets or len(targets) != 1:
                return None
            target = next(iter(targets))
            return target if isinstance(target, str) and target else None

        if record_id.startswith("tianxia.background."):
            background = authority.backgrounds.get(record_id)
            if background is None:
                return None

            packages: list[dict[str, Any]] = []
            for route in route_authority.get("route_options") or []:
                if not isinstance(route, dict):
                    continue
                aspect_choice_id = route.get("background_aspect_choice_id")
                talent_choice_id = route.get("background_talent_choice_id")
                if not isinstance(aspect_choice_id, str) or not isinstance(talent_choice_id, str):
                    continue
                canonical_aspect_id = authenticated_canonical_aspect_id(aspect_choice_id)
                if canonical_aspect_id is None:
                    raise FoundryError(
                        "PROJECT_LOCK_BACKGROUND_CANONICAL_ASPECT_UNRESOLVED",
                        "An authenticated Background package has no unique canonical Aspect target.",
                        details={
                            "project_id": project_id,
                            "background_id": record_id,
                            "background_aspect_choice_id": aspect_choice_id,
                        },
                        status_code=409,
                    )
                packages.append({
                    "route_record_id": route.get("background_route_record_id"),
                    "aspect_record_id": canonical_aspect_id,
                    "talent_record_id": route["canonical_talent_id"],
                })
            from non_aspect_authority.service import derive_background_ability_adjustment
            ability_adjustment = derive_background_ability_adjustment(background)
            stage2_authority: dict[str, Any] = {
                "authority_complete": True,
                "allowed_kinds": ["background_acquisition"],
                "allowed_channels": ["background-selection"],
                "background_packages": packages,
                "rule_id": f"ns1r.{record_id}.background-acquisition.v1",
                "source_authority_snapshot_hash": authority.authority_snapshot_hash,
            }
            # Single-score +2 bounded form shared with Stage 1 presentation; see
            # derive_background_ability_adjustment for the RAW-041 divergence.
            if ability_adjustment is not None:
                stage2_authority["ability_adjustment"] = ability_adjustment
            authority_record = deepcopy(record)
            compatibility = deepcopy(authority_record.get("compatibility") or {})
            compatibility.setdefault("factory", {})["stage2_authority"] = stage2_authority
            authority_record["compatibility"] = compatibility
            authority_record["record_hash"] = canonical_record_hash(authority_record)
            return authority_record
        if record_id.startswith("tianxia.background_aspect."):
            canonical_aspect_id = authenticated_canonical_aspect_id(record_id)
            if canonical_aspect_id is None:
                raise FoundryError(
                    "PROJECT_LOCK_BACKGROUND_CANONICAL_ASPECT_UNRESOLVED",
                    "An owner-facing Background Aspect has no unique authenticated canonical Aspect target.",
                    details={"project_id": project_id, "record_id": record_id},
                    status_code=409,
                )
            authority_record = snapshot_record_for(canonical_aspect_id)
        elif record_id.startswith("tianxia.background_talent."):
            canonical_talent_id = next(
                route["canonical_talent_id"]
                for source in route_authority_sources
                for route in source["route_options"]
                if route["background_talent_choice_id"] == record_id
            )
            authority_record = snapshot_record_for(canonical_talent_id)
        if authority_record is not None and record_id.startswith(("tianxia.background_aspect.", "tianxia.background_talent.")):
            authority_record = deepcopy(authority_record)
            compatibility = deepcopy(authority_record.get("compatibility") or {})
            stage2_authority = deepcopy(compatibility.setdefault("factory", {}).get("stage2_authority") or {})
            allowed_kinds = list(stage2_authority.get("allowed_kinds") or [])
            if record_id.startswith("tianxia.background_aspect."):
                if "background_aspect_acquisition" not in allowed_kinds:
                    allowed_kinds.append("background_aspect_acquisition")
            elif "background_talent_acquisition" not in allowed_kinds:
                allowed_kinds.append("background_talent_acquisition")
            allowed_channels = list(stage2_authority.get("allowed_channels") or [])
            if "background-grant" not in allowed_channels:
                allowed_channels.append("background-grant")
            stage2_authority.update({
                "authority_complete": True,
                "allowed_kinds": allowed_kinds,
                "allowed_channels": allowed_channels,
            })
            compatibility.setdefault("factory", {})["stage2_authority"] = stage2_authority
            authority_record["compatibility"] = compatibility
            authority_record["record_hash"] = canonical_record_hash(authority_record)
        if not authority_record:
            return None
        return authority_record

    def _resolve_project_locked_method_version_after_proof(
        self, conn, project_id: str, record_id: str, version: str, *,
        authority_service: Any | None = None,
    ) -> dict[str, Any] | None:
        """Derive an explicit installed version without replacing its source.

        Callers authorize version selection from a frozen private creation
        request or exact historical event binding. The original packed or
        extra record must independently pass the unchanged source proof first.
        No supplied mechanics, record hash, or live catalog row is consumed.
        """
        authority = authority_service or self._cached_non_aspect_authority()
        source = self._resolve_project_locked_method_after_proof(
            conn, project_id, record_id, authority_service=authority,
        )
        if source is None:
            return None
        expected = authority.reconstruct_locked_method_catalog_record({
            "record_id": record_id,
            "content_binding": {"pack_id": "tianxia.non_aspect.authority", "pack_version": version},
        })
        return expected

    def _resolve_event_bound_method_after_proof(
        self, conn, project_id: str, record_id: str, bindings: list[Any], *,
        authority_service: Any | None = None,
    ) -> dict[str, Any] | None:
        """Reconstruct one historical Method version and compare every binding.

        Access evidence can also bind the raw packed target set. That evidence
        keeps its separate existing target-set validation; it does not choose
        the Method mechanics version.
        """
        derived_bindings = [binding for binding in bindings if isinstance(binding, dict)
                            and binding.get("pack_id") == "tianxia.non_aspect.authority"]
        if not derived_bindings:
            return self._resolve_project_locked_method_after_proof(
                conn, project_id, record_id, authority_service=authority_service,
            )
        record = self._resolve_project_locked_method_version_after_proof(
            conn, project_id, record_id, derived_bindings[0].get("pack_version"),
            authority_service=authority_service,
        )
        return record

    def _resolve_project_locked_method_after_proof(
        self,
        conn,
        project_id: str,
        record_id: str,
        *,
        authority_service: Any | None = None,
    ) -> dict[str, Any] | None:
        """Resolve an exact Method projection from the immutable access plan.

        This is not a live-catalog lookup.  The project must carry a complete
        server-created MethodAccessPlan whose registry commitment and exact
        method-record hash still match the authenticated non-Aspect authority.
        """
        if not isinstance(record_id, str) or not record_id.startswith("METHOD-"):
            return None
        # Delegated initial creation freezes the offered source-backed Method
        # projection at request creation.  A direct-access Method does not
        # need an owner learning-route lock, but its immutable project snapshot
        # is still mandatory and must match the authenticated registry exactly.
        snapshot_row = conn.execute(
            "SELECT pack_id,pack_version,record_hash,record_json FROM project_locked_records WHERE project_id=? AND record_id=?",
            (project_id, record_id),
        ).fetchone()
        if snapshot_row and snapshot_row["pack_id"] == "tianxia.non_aspect.authority":
            stored = json.loads(snapshot_row["record_json"])
            authority = authority_service or self._cached_non_aspect_authority()
            return authority.reconstruct_locked_method_catalog_record(stored) if record_id in authority.methods else stored
        if snapshot_row:
            authority = authority_service or self._cached_non_aspect_authority()
            return authority.project_locked_method_catalog_record(
                record_id,
                snapshot_record=json.loads(snapshot_row["record_json"]),
            )
        row = conn.execute("SELECT project_json FROM projects WHERE project_id=?", (project_id,)).fetchone()
        if not row:
            return None
        project = json.loads(row["project_json"])
        locks = {
            item.get("field"): item.get("value")
            for item in project.get("user_locks", [])
            if isinstance(item, dict)
        }
        access_plan = locks.get("character_sheet.method_access_plan")
        if not isinstance(access_plan, dict) or access_plan.get("method_id") != record_id:
            return None
        authority = authority_service or self._cached_non_aspect_authority()
        method = authority.methods.get(record_id)
        if method is None:
            return None
        if access_plan.get("schema") != "TianxiaFoundry.MethodAccessPlan.v2":
            return None
        evidence_targets = {
            key: deepcopy(access_plan.get(key))
            for key in (
                "method_id", "access_tier", "route_type", "route_label", "owner_annotation",
                "source_reference", "source_route_sha256", "route_commitment_sha256",
                "method_registry_commitment_sha256",
            )
        }
        authority._validate_authority_targets("method_access", evidence_targets)
        record = authority.project_locked_method_catalog_record(record_id)
        return record

    def _project_user_lock_values(self, conn, project_id: str) -> dict[Any, Any] | None:
        """Return ``{lock field: value}`` from the project's owner locks.

        Only the ``user_locks`` member is needed here; SQLite extracts it
        without handing the multi-megabyte project document to Python, and
        an operation scope memoizes the result per project revision/hash so
        repeated Path resolutions during one Stage 2 operation do not re-read
        it at all.
        """
        row = conn.execute(
            "SELECT revision, canonical_project_hash FROM projects WHERE project_id=?",
            (project_id,),
        ).fetchone()
        if not row:
            return None
        memo = _PROJECT_LOCK_SCOPE_MEMO.get()
        memo_key = ("user_locks", id(self.db), str(project_id), row["revision"], row["canonical_project_hash"])
        if memo is not None and memo_key in memo:
            return dict(memo[memo_key])
        extracted = conn.execute(
            "SELECT json_extract(project_json, '$.user_locks') FROM projects WHERE project_id=?",
            (project_id,),
        ).fetchone()
        user_locks = json.loads(extracted[0]) if extracted and extracted[0] else []
        locks = {
            item.get("field"): item.get("value")
            for item in (user_locks if isinstance(user_locks, list) else [])
            if isinstance(item, dict)
        }
        if memo is not None:
            memo[memo_key] = dict(locks)
        return locks

    def _resolve_project_locked_path_after_proof(
        self,
        conn,
        project_id: str,
        record_id: str,
        *,
        authority_service: Any | None = None,
    ) -> dict[str, Any] | None:
        """Resolve a Path or one of its features from the non-Aspect index."""
        if not isinstance(record_id, str) or not record_id.startswith("tianxia.path."):
            return None
        if self._project_user_lock_values(conn, project_id) is None:
            return None
        authority = authority_service or self._cached_non_aspect_authority()
        memo = _PROJECT_LOCK_SCOPE_MEMO.get()
        memo_key = ("path_catalog_record", authority.authority_snapshot_hash, record_id)
        if memo is not None and memo_key in memo:
            return deepcopy(memo[memo_key])
        if ".feature." in record_id:
            record = authority.project_locked_path_feature_catalog_record(record_id.split(".feature.", 1)[0], record_id)
        else:
            record = authority.project_locked_path_catalog_record(record_id)
        if memo is not None:
            memo[memo_key] = deepcopy(record)
        return record

    def _event_rows(self, conn, project_id: str) -> list[dict[str, Any]]:
        return [json.loads(r["event_json"]) for r in conn.execute("SELECT event_json FROM events WHERE project_id=? ORDER BY sequence_no", (project_id,))]

    @staticmethod
    def _record_types(events: list[dict[str, Any]]) -> dict[str, str]:
        """Each record's content type, as its own first acquisition or update names it."""
        result: dict[str, str] = {}
        for event in events:
            subject = event["subject"]
            if subject["record_id"] in event["created_records"] + event["updated_records"]:
                result.setdefault(subject["record_id"], subject["content_type"])
        return result

    def _reduce_events(
        self,
        events: list[dict[str, Any]],
        project_id: str,
    ) -> dict[str, Any]:
        reversed_ids: set[str] = set()
        superseded_ids: set[str] = set()
        for event in events:
            operation = (event.get("migration") or {}).get("operation")
            targets = set(event.get("supersedes_event_ids") or [])
            if operation == "reversal":
                reversed_ids |= targets
            elif operation == "supersession":
                superseded_ids |= targets
        suppressed = reversed_ids | superseded_ids
        state = _initial_state(project_id)
        state["reversed_event_ids"] = sorted(reversed_ids)
        state["superseded_event_ids"] = sorted(superseded_ids)
        record_types = self._record_types(events)
        for event in events:
            if event["event_id"] in suppressed:
                continue
            operation = (event.get("migration") or {}).get("operation")
            if operation in {"reversal", "supersession"}:
                state["migration_history"].append({"event_id": event["event_id"], "operation": operation, "targets": event.get("supersedes_event_ids", [])})
                continue
            for rid in event.get("retired_records", []):
                _retire_selection(state, rid)
            for rid in event.get("created_records", []) + event.get("updated_records", []):
                _add_selection(state, record_types.get(rid, event.get("subject", {}).get("content_type", "unclassified")), rid)
            if event["event_type"] == "migration":
                state["migration_history"].append({"event_id": event["event_id"], "migration": event.get("migration")})
            # Phase 4A keeps v1-only replay hashes byte-identical. A Stage 2 summary
            # appears only after the first v2 event and therefore becomes part of
            # state_before/state_after hashing for subsequent mechanical events.
            if event.get("schema_version") in {"TianxiaFoundry.AdvancementEvent.v2", "TianxiaFoundry.AdvancementEvent.v3"}:
                stage2 = state.setdefault("stage2", {"event_ids": [], "kinds": {}, "target_cl": 0})
                stage2["event_ids"].append(event["event_id"])
                kind = event.get("advancement", {}).get("kind", "unclassified")
                stage2["kinds"].setdefault(kind, []).append(event["event_id"])
                stage2["target_cl"] = max(stage2["target_cl"], int(event.get("advancement", {}).get("target_cl", 0)))
        return state

    def _replay_events(
        self,
        conn,
        project_id: str,
        *,
        verify_chain: bool = True,
    ) -> dict[str, Any]:
        rows = conn.execute("SELECT sequence_no,event_hash,previous_event_hash,event_json,canonical_schema_version FROM events WHERE project_id=? ORDER BY sequence_no", (project_id,)).fetchall()
        previous_hash = ZERO_HASH
        expected_seq = 1
        events: list[dict[str, Any]] = []
        errors: list[dict[str, Any]] = []
        prefix: list[dict[str, Any]] = []
        for row in rows:
            pointer = f"/events/{row['sequence_no']}"
            try:
                event = json.loads(row["event_json"])
            except Exception as exc:
                errors.append({"code": "PERSISTED_EVENT_JSON_MALFORMED", "sequence": row["sequence_no"], "pointer": pointer, "exception_type": type(exc).__name__})
                previous_hash = row["event_hash"]
                expected_seq += 1
                continue
            try:
                report = self.registry.report(event)
            except Exception as exc:
                report = {"valid": False, "diagnostics": [{"code": "SCHEMA_REGISTRY_FAILURE", "exception_type": type(exc).__name__}]}
            if not report["valid"]:
                errors.append({"code": "PERSISTED_EVENT_SCHEMA_INVALID", "sequence": row["sequence_no"], "pointer": pointer, "diagnostics": report["diagnostics"]})
            if row["canonical_schema_version"] and event.get("schema_version") != row["canonical_schema_version"]:
                errors.append({"code": "PERSISTED_EVENT_SCHEMA_BINDING_MISMATCH", "sequence": row["sequence_no"], "pointer": pointer, "stored": row["canonical_schema_version"], "embedded": event.get("schema_version")})
            if row["sequence_no"] != expected_seq or event.get("sequence") != expected_seq:
                errors.append({"code": "SEQUENCE_GAP", "expected": expected_seq, "actual": row["sequence_no"], "embedded": event.get("sequence"), "pointer": pointer})
            if row["previous_event_hash"] != previous_hash or event.get("previous_event_hash") != previous_hash:
                errors.append({"code": "BROKEN_HASH_CHAIN", "sequence": row["sequence_no"], "pointer": pointer, "expected": previous_hash, "stored": row["previous_event_hash"], "embedded": event.get("previous_event_hash")})
            try:
                computed = canonical_event_hash(event)
            except Exception as exc:
                computed = None
                errors.append({"code": "PERSISTED_EVENT_HASH_UNCOMPUTABLE", "sequence": row["sequence_no"], "pointer": pointer, "exception_type": type(exc).__name__})
            if computed is not None and (computed != row["event_hash"] or computed != event.get("event_hash")):
                errors.append({"code": "EVENT_HASH_MISMATCH", "sequence": row["sequence_no"], "pointer": pointer, "computed": computed, "stored": row["event_hash"], "embedded": event.get("event_hash")})
            try:
                before_state = self._reduce_events(prefix, project_id)
                if event.get("state_before_hash") != sha256_json(before_state):
                    errors.append({"code": "STATE_BEFORE_HASH_MISMATCH", "sequence": row["sequence_no"], "pointer": pointer})
                prefix.append(event)
                after_state = self._reduce_events(prefix, project_id)
                if event.get("state_after_hash") != sha256_json(after_state):
                    errors.append({"code": "STATE_AFTER_HASH_MISMATCH", "sequence": row["sequence_no"], "pointer": pointer})
            except Exception as exc:
                errors.append({"code": "EVENT_REPLAY_FAILURE", "sequence": row["sequence_no"], "pointer": pointer, "exception_type": type(exc).__name__})
                if event not in prefix:
                    prefix.append(event)
            previous_hash = row["event_hash"]
            expected_seq += 1
            events.append(event)
        if verify_chain and errors:
            raise FoundryError("EVENT_CHAIN_INVALID", "The committed event chain is invalid.", details=errors)
        try:
            state = self._reduce_events(events, project_id)
        except Exception as exc:
            if verify_chain:
                raise FoundryError("EVENT_REPLAY_INVALID", "The committed event stream cannot be mechanically reduced.", details={"exception_type": type(exc).__name__}) from exc
            state = _initial_state(project_id)
            errors.append({"code": "EVENT_REPLAY_FAILURE", "pointer": "/events", "exception_type": type(exc).__name__})
        return {
            "project_id": project_id,
            "event_count": len(events),
            "latest_event_hash": previous_hash if rows else None,
            "chain_valid": not errors,
            "chain_errors": errors,
            "state": state,
            "state_hash": sha256_json(state),
        }

    def _update_project_after_commit(self, conn, project_id: str, replay: dict[str, Any]) -> dict[str, Any]:
        row = conn.execute("SELECT * FROM projects WHERE project_id=?", (project_id,)).fetchone()
        old = json.loads(row["project_json"])
        updated = canonical_project_document(
            project_id=project_id, name=old["name"], revision=row["revision"] + 1, status=old["status"],
            created_at=old["created_at"], updated_at=utcnow(), catalog_build_id=old["content_lock"]["catalog_build_id"],
            pack_locks=old["content_lock"]["packs"], user_locks=old["user_locks"], source_inputs=old["source_inputs"],
            event_count=replay["event_count"], head_hash=replay["latest_event_hash"], active_stage=old["active_stage"],
            stage_commits=old["stage_commits"], generated_artifacts=old["generated_artifacts"], candidates=old["candidates"], acceptance=old["acceptance"],
        )
        self._validate_or_raise(updated, boundary="project_commit_update", family="character_project", key=project_id, conn=conn)
        p_hash = canonical_project_hash(updated)
        conn.execute(
            "UPDATE projects SET status=?,revision=?,updated_at=?,project_json=?,canonical_project_hash=?,canonical_schema_version=?,contract_status='valid' WHERE project_id=?",
            (updated["status"], updated["revision"], updated["updated_at"], canonical_json(updated), p_hash, updated["schema_version"], project_id),
        )
        return updated

    def replay(self, project_id: str) -> dict[str, Any]:
        # One replay resolves the same locked rows and owner locks for every
        # event; the operation scope memoizes them (release ran without one:
        # 89% of its time was re-parsing the owner locks per reduction).
        with self.db.connection() as conn, ensure_project_lock_proof_cache_scope():
            self._reconstruct_project(conn, project_id)
            return self._replay_events(conn, project_id)

    def verify_chain(self, project_id: str) -> dict[str, Any]:
        try:
            replay = self.replay(project_id)
            return {"project_id": project_id, "valid": True, "event_count": replay["event_count"], "latest_event_hash": replay["latest_event_hash"]}
        except FoundryError as exc:
            if exc.code != "EVENT_CHAIN_INVALID":
                raise
            return {"project_id": project_id, "valid": False, "errors": exc.details}

    def timeline(self, project_id: str) -> list[dict[str, Any]]:
        with self.db.connection() as conn:
            events = self._event_rows(conn, project_id)
            for event in events:
                self._validate_or_raise(event, boundary="event_timeline", family="advancement_event", key=event["event_id"], conn=conn)
            return events

    _TABLE_FILES = ("tabletop_buttons", "owner_items")  # <folder>/<project_id>.json: levels gained, settings and items

    def export_project(self, project_id: str) -> bytes:
        """One zip with everything ``import_project`` needs to rebuild the character."""
        from non_aspect_authority import NonAspectAuthorityService

        project = self.get_project(project_id)["project"]
        with self.db.connection() as conn:
            events = self._event_rows(conn, project_id)
            records = [json.loads(row[0]) for row in conn.execute(
                "SELECT record_json FROM project_own_records WHERE project_id=? ORDER BY record_id", (project_id,),
            )]
        files = {"project.json": project, "events.json": events, "locked-records.json": records}
        non_aspect = NonAspectAuthorityService(self.db).export_state(project_id)
        if non_aspect is not None:
            files["non-aspect-authority.json"] = non_aspect
        for folder in self._TABLE_FILES:
            path = self.db.settings.data_dir / folder / f"{project_id}.json"
            if path.is_file():
                files[f"table/{folder}.json"] = json.loads(path.read_text(encoding="utf-8"))
        target = io.BytesIO()
        with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as package:
            for name, document in files.items():
                package.writestr(name, canonical_json(document))
        return target.getvalue()

    def import_project(self, package: BinaryIO) -> dict[str, Any]:
        """Bring in a character saved by ``export_project``."""
        with zipfile.ZipFile(package) as archive:
            names = set(archive.namelist())
            if not {"project.json", "events.json", "locked-records.json"} <= names:
                raise FoundryError("PROJECT_PACKAGE_INCOMPLETE", "This file is not a saved character.")
            contents = {name: json.loads(archive.read(name)) for name in names if name.endswith(".json")}
        project, events, records = contents["project.json"], contents["events.json"], contents["locked-records.json"]
        project_id = project["project_id"]
        imported_non_aspect_state = None
        imported_non_aspect_hash = None
        imported_non_aspect_ledger = None
        if "non-aspect-authority.json" in contents:
            from non_aspect_authority import NonAspectAuthorityService
            from non_aspect_authority.service import _TRUSTED_PROJECT_IMPORT_BOUNDARY
            imported_non_aspect_state, imported_non_aspect_hash, imported_non_aspect_ledger = NonAspectAuthorityService(self.db).validate_import_payload(
                project_id,
                contents["non-aspect-authority.json"],
                project_document=project,
                _project_document_authority=_TRUSTED_PROJECT_IMPORT_BOUNDARY,
            )
        with self.db.transaction() as conn:
            if conn.execute("SELECT 1 FROM projects WHERE project_id=?", (project_id,)).fetchone():
                raise FoundryError("PROJECT_ALREADY_EXISTS", "This character is already here. If you deleted it, it is under “Show deleted characters”.")
            conn.execute(
                """INSERT INTO projects(project_id,working_name,status,revision,created_at,updated_at,target_factory_version,
                target_candidate_schema_version,catalog_build_hash,quality_target,project_json,
                compatibility_projection_status,compile_status,consumer_verification_status,canonical_project_hash,
                canonical_schema_version,contract_status) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (project_id, project["name"], project["status"], project["revision"], project["created_at"], project["updated_at"],
                 project["factory_target"]["producer"], project["factory_target"]["candidate_schema"],
                 project["content_lock"]["catalog_build_id"], "imported", canonical_json(project),
                 "NOT_IMPLEMENTED_PHASE2R", "NOT_IMPLEMENTED_PHASE2R", "NOT_RUN_NO_COMPILED_CHARACTER",
                 canonical_project_hash(project), project["schema_version"], "valid"),
            )
            for record in records:
                binding = record["content_binding"]
                conn.execute(
                    "INSERT INTO project_own_records(project_id,record_id,pack_id,pack_version,record_hash,record_json) VALUES(?,?,?,?,?,?)",
                    (project_id, record["record_id"], binding["pack_id"], binding["pack_version"], record["record_hash"], canonical_json(record)),
                )
            for event in events:
                conn.execute(
                    "INSERT INTO events(project_id,sequence_no,event_id,event_hash,previous_event_hash,created_at,event_json,legacy_event_hash,canonical_schema_version,contract_status) VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (project_id, event["sequence"], event["event_id"], event["event_hash"], event["previous_event_hash"] or ZERO_HASH, event["created_at"], canonical_json(event), None, event["schema_version"], "valid"),
                )
            replay = self._replay_events(conn, project_id)
            conn.execute("INSERT INTO snapshots(project_id,sequence_no,state_hash,state_json,created_at) VALUES(?,?,?,?,?)", (project_id, len(events), replay["state_hash"], canonical_json(replay["state"]), utcnow()))
            if imported_non_aspect_state is not None:
                from non_aspect_authority import NonAspectAuthorityService
                ns = NonAspectAuthorityService(self.db)
                for evidence in (imported_non_aspect_ledger or {}).get("evidence", []):
                    if evidence.get("project_id") != project_id:
                        raise FoundryError("NS1R_IMPORTED_EVIDENCE_PROJECT_MISMATCH", "Imported evidence belongs to another project.")
                    source = ns._source_authority_semantics(
                        conn, project_id, evidence["source_kind"], evidence["source_identity"], evidence,
                    )
                    semantics = source["authority"]
                    if (source["source_hash"] != evidence["source_hash"] or semantics.get("authority_type") != evidence["authority_type"]
                        or canonical_json(semantics.get("targets")) != evidence["targets_json"]
                        or semantics.get("amount_awarded") != evidence.get("amount_awarded")):
                        raise FoundryError("NS1R_IMPORTED_EVIDENCE_MISMATCH", "Imported evidence does not match its exact imported source semantics.")
                    conn.execute("""INSERT INTO non_aspect_authority_evidence(evidence_id,project_id,authority_type,targets_json,source_kind,source_identity,source_hash,project_revision,event_sequence,amount_awarded,amount_consumed,creation_authority,valid,revoked_at,evidence_hash,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        tuple(evidence[k] for k in ("evidence_id","project_id","authority_type","targets_json","source_kind","source_identity","source_hash","project_revision","event_sequence","amount_awarded","amount_consumed","creation_authority","valid","revoked_at","evidence_hash","created_at")))
                for consumption in (imported_non_aspect_ledger or {}).get("ap_consumptions", []):
                    conn.execute("INSERT INTO non_aspect_ap_consumptions(project_id,evidence_id,idempotency_key,operation_hash,amount,transaction_json,created_at) VALUES(?,?,?,?,?,?,?)", tuple(consumption[k] for k in ("project_id","evidence_id","idempotency_key","operation_hash","amount","transaction_json","created_at")))
                access_ids=[row.get("evidence_id") for row in imported_non_aspect_state.get("access_source_records",[]) if isinstance(row,dict)]
                imported_ids={row.get("evidence_id") for row in (imported_non_aspect_ledger or {}).get("evidence",[])}
                if any(evidence_id not in imported_ids for evidence_id in access_ids):
                    raise FoundryError("NS1R_IMPORTED_EVIDENCE_MISMATCH", "Imported state references evidence absent from its immutable ledger.")
                imported_non_aspect_hash=sha256_json(imported_non_aspect_state)
                conn.execute(
                    "INSERT INTO non_aspect_character_states(project_id,schema_version,authority_snapshot_hash,state_json,state_hash,updated_at) VALUES(?,?,?,?,?,?)",
                    (project_id, imported_non_aspect_state["schema_version"], imported_non_aspect_state["authority_snapshot_hash"], canonical_json(imported_non_aspect_state), imported_non_aspect_hash, imported_non_aspect_state["updated_at"]),
                )
        for folder in self._TABLE_FILES:
            if f"table/{folder}.json" in contents:
                path = self.db.settings.data_dir / folder / f"{project_id}.json"
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(canonical_json(contents[f"table/{folder}.json"]), encoding="utf-8")
        return {"project_id": project_id, "name": project["name"]}
