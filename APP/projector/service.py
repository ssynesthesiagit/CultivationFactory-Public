"""Turns a character's events into the ledger, packets and record cards its sheet is made of."""
from __future__ import annotations

import json
from copy import deepcopy
from typing import Any, Callable

from app.core import Database, FoundryError
from contracts.registry import SchemaRegistry
from project_store.service import ProjectStore
from projector.v3_bridge import ReducedProjectionState, reduce_v3


class ProjectionService:
    def __init__(self, db: Database):
        self.db = db
        self.projects = ProjectStore(db)
        self.registry = SchemaRegistry(db.settings.root_dir)

    def reduce(self, project_id: str, *, path_record: Callable[[Any, str, str], dict[str, Any] | None] | None = None) -> ReducedProjectionState:
        """The character's events under the installed rules. ``path_record`` lends a builder's already compiled Path records."""
        project, events, records = self._inputs(project_id, path_record=path_record)
        if not events:
            raise FoundryError("PROJECTION_EVENT_STREAM_EMPTY", "A project with no committed canonical events cannot be projected.")
        return reduce_v3(root_dir=self.registry.root_dir, registry=self.registry, project=project, events=events, locked_records=records)

    @staticmethod
    def _referenced_records(events: list[dict[str, Any]]) -> set[str]:
        referenced = {
            event["subject"]["record_id"] for event in events
            if isinstance(event.get("subject"), dict) and isinstance(event["subject"].get("record_id"), str)
        }
        for event in events:
            advancement = event.get("advancement") or {}
            calculation = advancement.get("calculation") or {}
            outputs = calculation.get("outputs") or {}
            if advancement.get("kind") == "training_source_access":
                referenced.update((calculation.get("inputs") or {}).get("target_record_ids") or [])
            if advancement.get("kind") == "subpath_acquisition":
                referenced.update(outputs.get("granted_feature_record_ids") or [])
            # A level event names one feature; its calculation lists every feature the Path grants there.
            referenced.update(outputs.get("automatic_feature_record_ids") or [])
        return referenced

    def _inputs(
        self, project_id: str, *, path_record: Callable[[Any, str, str], dict[str, Any] | None] | None = None,
    ) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, dict[str, Any]]]:
        """The project, its events, and the records the events name from the current rules."""
        envelope = self.projects.get_project(project_id)
        project = deepcopy(envelope["project"])
        for key in ("project_id", "revision", "working_name"):
            if key in envelope:
                project[key] = deepcopy(envelope[key])
        events = self.projects.timeline(project_id)
        referenced = self._referenced_records(events)
        bindings: dict[str, list[Any]] = {}
        background_ids: set[str] = set()
        for event in events:
            record_id = (event.get("subject") or {}).get("record_id")
            if not isinstance(record_id, str):
                continue
            bindings.setdefault(record_id, []).append(event.get("content_binding"))
            if (event.get("advancement") or {}).get("kind") in {"background_aspect_acquisition", "background_talent_acquisition"}:
                background_ids.add(record_id)
        records: dict[str, dict[str, Any]] = {}
        with self.db.connection() as conn:
            stored: dict[str, dict[str, Any]] = {}
            ordered = sorted(referenced)
            for start in range(0, len(ordered), 400):
                chunk = ordered[start:start + 400]
                for row in conn.execute(
                    f"SELECT record_id,record_json FROM project_locked_records WHERE project_id=? AND record_id IN ({','.join('?' * len(chunk))})",
                    (project_id, *chunk),
                ):
                    stored[row["record_id"]] = json.loads(row["record_json"])

            def typed(record_id: str) -> bool:
                """Records whose rules are compiled from their authority instead of read from the row."""
                return (
                    record_id in background_ids
                    or stored[record_id].get("content_type") == "foundation"
                    or record_id.startswith(("METHOD-", "tianxia.path.", "tianxia.background.", "tianxia.background_", "tianxia.origin_insight."))
                    or (record_id.startswith(("tianxia.subpath.", "tianxia.tradition.", "ancient_", "FOUNDATION_")) and ".feature." not in record_id)
                )

            def resolve(record_id: str) -> dict[str, Any] | None:
                if record_id in background_ids:
                    background = self.projects._resolve_project_locked_background_content_after_proof(conn, project_id, record_id)
                    if background:
                        return background
                if record_id.startswith("METHOD-"):
                    return self.projects._resolve_event_bound_method_after_proof(conn, project_id, record_id, bindings.get(record_id, []))
                if path_record is not None and record_id.startswith("tianxia.path."):
                    lent = path_record(conn, project_id, record_id)
                    if lent is not None:
                        return lent
                record = self.projects._resolve_locked_record_after_proof(conn, project_id, record_id)
                if isinstance(record, dict) and record.get("content_type") == "foundation":
                    return self.projects._resolve_event_bound_foundation_after_proof(conn, project_id, record_id, bindings.get(record_id, []))
                return record

            for record_id in ordered:
                # Offered records no pack holds, such as an initial Method, resolve without a row.
                record = stored[record_id] if record_id in stored and not typed(record_id) else resolve(record_id)
                if record is not None:
                    records[record_id] = record
        return project, events, records
