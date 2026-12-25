from __future__ import annotations

import json
import re
from copy import deepcopy
from typing import Any

from app.core import Database, FoundryError, canonical_json, sha256_bytes, sha256_json, utcnow
from contracts.canonical import canonical_project_document, canonical_project_hash
from contracts.registry import SchemaRegistry
from project_store.service import ProjectStore
from security.approval_challenges import ApprovalChallengeService
from security.integrity import IntegrityService
from security.local_identity import ProcessPrincipalProvider

PLACEHOLDER_RE = re.compile(r"^(?:not recorded|not itemized|unnamed talent|unknown|tbd|placeholder)$", re.I)
EVENT_VERSION = "TianxiaFoundry.AdvancementEvent.v2"
LEDGER_VERSION = "TianxiaFoundry.LevelingLedger.v1"
BLOCKER_VERSION = "TianxiaFoundry.Stage2BlockerReport.v1"
RECON_VERSION = "TianxiaFoundry.Stage2ReconciliationReport.v1"


def _ability_modifier(score: int) -> int:
    return (int(score) - 10) // 2


def _copy_state(state: dict[str, Any]) -> dict[str, Any]:
    return json.loads(canonical_json(state))


def _initial_mechanical_state(project_id: str) -> dict[str, Any]:
    return {
        "schema_version": "TianxiaFoundry.Stage2MechanicalState.v1",
        "project_id": project_id,
        "current_cl": 0,
        "pb": None,
        "ability_scores": {},
        "ability_modifiers": {},
        "hp_total": 0,
        "resources": {},
        "background": None,
        "background_aspect": None,
        "background_talent": None,
        "origin_insight": None,
        "paths": [],
        "subpaths": [],
        "method": {"state": "none", "reason_code": "not_acquired", "reason": "No Method acquisition event exists."},
        "foundation": {"state": "none", "reason_code": "not_acquired", "reason": "No Foundation acquisition event exists."},
        "known_aspects": [],
        "known_talents": [],
        "manuals": [],
        "forged_techniques": [],
        "equipment": [],
        "free_level_talents": {},
        "trained_choices": {},
        "new_aspect_bonus": {},
        "event_ids": [],
        "record_event_ids": {},
    }


def _block(code: str, pointer: str, message: str, **details: Any) -> dict[str, Any]:
    return {"code": code, "severity": "blocker", "pointer": pointer, "message": message, "details": details}


def _none(reason_code: str, reason: str) -> dict[str, Any]:
    return {"state": "none", "reason_code": reason_code, "reason": reason}


class Stage2AdvancementService:
    """Deterministic Stage 2 advancement engine.

    Proposal payloads contain bounded IDs and declared starting inputs. They are not
    authority. Every committed mechanical change is emitted as a canonical v2
    Advancement Event bound to a published, project-locked catalog record.
    """

    def __init__(self, db: Database):
        self.db = db
        self.registry = SchemaRegistry(db.settings.root_dir)
        self.integrity = IntegrityService.for_database(db)
        self.projects = ProjectStore(db, integrity=self.integrity)
        self.principal_provider = ProcessPrincipalProvider()
        self.challenges = ApprovalChallengeService(
            db,
            principal_provider=self.principal_provider,
            integrity=self.integrity,
        )

    # ---------- persistence and authority ----------
    def _project_row(self, conn, project_id: str):
        row = conn.execute("SELECT * FROM projects WHERE project_id=?", (project_id,)).fetchone()
        if not row:
            raise FoundryError("PROJECT_NOT_FOUND", "No character project has that ID.", status_code=404)
        project = json.loads(row["project_json"])
        self.registry.validate(project)
        return row, project

    def _record(self, conn, project_id: str, record_id: str, pointer: str) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
        record = self.projects._resolve_locked_record(conn, project_id, record_id)
        if not record:
            return None, [_block("MISSING_OR_UNLOCKED_CATALOG_AUTHORITY", pointer, "The requested ID is not present in the immutable project content lock.", record_id=record_id)]
        publication = record.get("publication", {}).get("status")
        if publication != "published":
            return None, [_block("CATALOG_RECORD_NOT_PUBLISHED", pointer, "Only published locked content may create mechanical events.", record_id=record_id, publication_status=publication)]
        authority = record.get("compatibility", {}).get("factory", {}).get("stage2_authority")
        if not isinstance(authority, dict):
            return None, [_block("MISSING_STAGE2_MECHANICAL_AUTHORITY", pointer, "The published record has no structured Stage 2 mechanical authority.", record_id=record_id)]
        return record, []

    def _proposal_row(self, conn, proposal_id: str):
        row = conn.execute("SELECT * FROM stage2_proposals WHERE proposal_id=?", (proposal_id,)).fetchone()
        if not row:
            raise FoundryError("STAGE2_PROPOSAL_NOT_FOUND", "No Stage 2 proposal has that ID.", status_code=404)
        return row

    # ---------- deterministic reducer ----------
    def _existing_v2_events(self, conn, project_id: str) -> list[dict[str, Any]]:
        out=[]
        for row in conn.execute("SELECT event_json FROM events WHERE project_id=? ORDER BY sequence_no", (project_id,)):
            event=json.loads(row[0])
            if event.get("schema_version") == EVENT_VERSION:
                self.registry.validate(event)
                out.append(event)
        return out

    def _state_from_events(self, events: list[dict[str, Any]], project_id: str) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, Any]]:
        state=_initial_mechanical_state(project_id)
        rows=[]
        provenance={}
        by_cl: dict[int,list[dict[str,Any]]]={}
        for event in events:
            by_cl.setdefault(event["advancement"]["target_cl"], []).append(event)
        cumulative_events: list[dict[str, Any]] = []
        for cl in sorted(k for k in by_cl if k >= 0):
            current_events = sorted(by_cl[cl], key=lambda e: (e["effective_point"]["order"], e["sequence"]))
            for event in current_events:
                state=self._apply_event(state,event)
                cumulative_events.append(event)
            if cl >= 1 and state["current_cl"] >= cl:
                row=self._level_row(state, cl, current_events, cumulative_events)
                rows.append(row)
                self._row_provenance(provenance,row,event_list=current_events,cumulative_events=cumulative_events,row_index=len(rows)-1)
        return state, rows, provenance

    def _apply_event(self, prior: dict[str, Any], event: dict[str, Any]) -> dict[str, Any]:
        state=_copy_state(prior)
        adv=event["advancement"]
        kind=adv["kind"]
        details=adv["details"]
        outputs=adv["calculation"]["outputs"]
        rid=event["subject"]["record_id"]
        eid=event["event_id"]
        state["event_ids"].append(eid)
        state["record_event_ids"][rid]=eid
        if kind == "starting_state":
            state["ability_scores"] = deepcopy(outputs["ability_scores"])
            state["ability_modifiers"] = deepcopy(outputs["ability_modifiers"])
        elif kind == "ability_score_change":
            state["ability_scores"] = deepcopy(outputs["ability_scores"])
            state["ability_modifiers"] = deepcopy(outputs["ability_modifiers"])
        elif kind == "path_acquisition":
            if rid not in state["paths"]: state["paths"].append(rid)
        elif kind == "level_advance":
            state["current_cl"] = adv["target_cl"]
            state["pb"] = outputs["pb"]
            state["hp_total"] = outputs["hp_total"]
            state["resources"] = deepcopy(outputs["resources_after"])
        elif kind == "background_acquisition": state["background"] = rid
        elif kind == "background_aspect_acquisition":
            state["background_aspect"] = rid
            if rid not in state["known_aspects"]: state["known_aspects"].append(rid)
        elif kind == "background_talent_acquisition":
            state["background_talent"] = rid
            if rid not in state["known_talents"]: state["known_talents"].append(rid)
        elif kind == "origin_insight_acquisition": state["origin_insight"] = rid
        elif kind == "subpath_acquisition":
            if not isinstance(state["subpaths"], list):
                state["subpaths"] = []
            if rid not in state["subpaths"]:
                state["subpaths"].append(rid)
        elif kind == "method_acquisition": state["method"] = {"record_id":rid,"status":"acquired","event_id":eid}
        elif kind == "method_activation": state["method"] = {"record_id":rid,"status":"active","event_id":eid}
        elif kind == "foundation_acquisition": state["foundation"] = {"record_id":rid,"status":"acquired","event_id":eid,"path_expression":None,"stage":None}
        elif kind == "foundation_expression":
            base=state["foundation"] if isinstance(state["foundation"],dict) else {}
            state["foundation"]={**base,"record_id":details["foundation_record_id"],"path_expression":rid,"path_id":details["path_id"],"status":"expressed","event_id":eid}
        elif kind == "aspect_acquisition":
            if rid not in state["known_aspects"]: state["known_aspects"].append(rid)
            if event["legal_channel"] == "new-aspect-acquisition": state["new_aspect_bonus"].setdefault(str(adv["target_cl"]),{"aspect_event_id":eid,"talent_event_id":None})
        elif kind == "talent_acquisition":
            if rid not in state["known_talents"]: state["known_talents"].append(rid)
            clkey=str(adv["target_cl"])
            if event["legal_channel"] == "free-level-talent": state["free_level_talents"].setdefault(clkey,[]).append(rid)
            if event["legal_channel"] == "trained-choice": state["trained_choices"].setdefault(clkey,[]).append(rid)
            if event["legal_channel"] == "new-aspect-bonus-talent": state["new_aspect_bonus"].setdefault(clkey,{"aspect_event_id":None,"talent_event_id":None})["talent_event_id"]=eid
        elif kind == "manual_acquisition":
            if rid not in state["manuals"]: state["manuals"].append(rid)
        elif kind == "forged_technique_acquisition":
            if rid not in state["forged_techniques"]: state["forged_techniques"].append(rid)
        elif kind == "equipment_acquisition":
            if rid not in state["equipment"]: state["equipment"].append(rid)
        elif kind == "typed_none":
            target=details["target"]
            state[target]=deepcopy(adv["none_state"])
        state["known_aspects"].sort(); state["known_talents"].sort(); state["manuals"].sort(); state["forged_techniques"].sort(); state["equipment"].sort()
        return state

    def _level_row(self, state: dict[str, Any], cl: int, event_list: list[dict[str, Any]], cumulative_events: list[dict[str, Any]]) -> dict[str, Any]:
        level_event = next((e for e in event_list if e["advancement"]["kind"] == "level_advance"), None)
        hp_outputs = level_event["advancement"]["calculation"]["outputs"] if level_event else {}
        by_kind: dict[str, list[dict[str, Any]]] = {}
        for event in event_list:
            by_kind.setdefault(event["advancement"]["kind"], []).append(event)
        all_by_kind: dict[str, list[dict[str, Any]]] = {}
        for event in cumulative_events:
            all_by_kind.setdefault(event["advancement"]["kind"], []).append(event)

        def record_ids(kind: str) -> list[str]:
            return [e["subject"]["record_id"] for e in by_kind.get(kind, [])]

        ability_events = by_kind.get("ability_score_change", [])
        if cl == 1 and not ability_events:
            ability_events = all_by_kind.get("starting_state", [])[-1:]
        ability_effects = [
            {
                "event_id": e["event_id"],
                "kind": e["advancement"]["kind"],
                "calculation_rule_id": e["advancement"]["calculation"]["rule_id"],
                "outputs": deepcopy(e["advancement"]["calculation"]["outputs"]),
            }
            for e in ability_events
        ]

        resource_changes: dict[str, Any] = {}
        for resource_id, total in sorted(state["resources"].items()):
            resource_changes[resource_id] = {
                "gain": int(hp_outputs.get("resource_gains", {}).get(resource_id, 0)),
                "formula": deepcopy(hp_outputs.get("resource_formulas", {}).get(resource_id)),
                "total": int(total),
            }

        new_aspect_events = [e for e in by_kind.get("aspect_acquisition", []) if e["legal_channel"] == "new-aspect-acquisition"]
        bonus_events = [e for e in by_kind.get("talent_acquisition", []) if e["legal_channel"] == "new-aspect-bonus-talent"]
        if new_aspect_events or bonus_events:
            new_aspect = {
                "state": "acquired",
                "aspect_record_ids": [e["subject"]["record_id"] for e in new_aspect_events],
                "bonus_talent_record_ids": [e["subject"]["record_id"] for e in bonus_events],
                "aspect_event_ids": [e["event_id"] for e in new_aspect_events],
                "bonus_talent_event_ids": [e["event_id"] for e in bonus_events],
            }
        else:
            new_aspect = {
                "state": "none",
                "reason_code": "no_new_aspect_acquisition_at_cl",
                "reason": f"No new-Aspect acquisition event exists at CL {cl}.",
                "source_backed": True,
            }

        path_acquisitions = record_ids("path_acquisition")
        subpath_acquisitions = record_ids("subpath_acquisition")
        manual_acquisitions = record_ids("manual_acquisition")
        forged_acquisitions = record_ids("forged_technique_acquisition")
        equipment_acquisitions = record_ids("equipment_acquisition")
        free_ids = list(state["free_level_talents"].get(str(cl), []))
        trained_ids = list(state["trained_choices"].get(str(cl), []))
        free_capacity = hp_outputs.get("free_level_talent_capacity")
        trained_capacity = hp_outputs.get("trained_choice_capacity")
        row = {
            "cl": cl,
            "pb": state["pb"],
            "hp": {"gain": hp_outputs.get("hp_gain", 0), "formula": hp_outputs.get("hp_formula"), "total": state["hp_total"]},
            "resource_changes": resource_changes,
            "resources_after_level": deepcopy(state["resources"]),
            "ability_score_effects": ability_effects,
            "ability_scores_after_level": deepcopy(state["ability_scores"]),
            "background": deepcopy(state["background"] if state["background"] is not None else _none("not_acquired_by_cl", "No Background acquisition event exists at or before this CL.")),
            "background_aspect": deepcopy(state["background_aspect"] if state["background_aspect"] is not None else _none("not_acquired_by_cl", "No Background Aspect acquisition event exists at or before this CL.")),
            "background_talent": deepcopy(state["background_talent"] if state["background_talent"] is not None else _none("not_acquired_by_cl", "No Background Talent acquisition event exists at or before this CL.")),
            "origin_insight": deepcopy(state["origin_insight"] if state["origin_insight"] is not None else _none("not_acquired_by_cl", "No Origin Insight acquisition event exists at or before this CL.")),
            "path_acquisitions": path_acquisitions,
            "paths_after_level": list(state["paths"]),
            "subpath_acquisitions": subpath_acquisitions,
            "subpaths_after_level": deepcopy(state["subpaths"]),
            "method": deepcopy(state["method"]),
            "foundation": deepcopy(state["foundation"]),
            "free_level_talents": {"capacity": free_capacity, "used": len(free_ids), "record_ids": free_ids},
            "trained_choices": {"capacity": trained_capacity, "used": len(trained_ids), "record_ids": trained_ids},
            "new_aspect_acquisition": new_aspect,
            "known_aspects_after_level": list(state["known_aspects"]),
            "known_talents_after_level": list(state["known_talents"]),
            "manual_acquisitions": manual_acquisitions,
            "manuals_after_level": list(state["manuals"]),
            "forged_technique_acquisitions": forged_acquisitions,
            "forged_techniques_after_level": list(state["forged_techniques"]),
            "equipment_acquisitions": equipment_acquisitions,
            "equipment_after_level": list(state["equipment"]),
            "legality": {"status": "valid", "blocker_count": 0, "event_count": len(event_list)},
            "event_ids": [e["event_id"] for e in event_list],
        }
        row["row_hash"] = sha256_json(row)
        return row

    def _row_provenance(self, target: dict[str, Any], row: dict[str, Any], event_list: list[dict[str, Any]], cumulative_events: list[dict[str, Any]], row_index: int) -> None:
        by_id = {e["subject"]["record_id"]: e for e in cumulative_events}
        by_event_id = {e["event_id"]: e for e in cumulative_events}
        by_kind: dict[str, list[dict[str, Any]]] = {}
        for event in cumulative_events:
            by_kind.setdefault(event["advancement"]["kind"], []).append(event)
        current_by_kind: dict[str, list[dict[str, Any]]] = {}
        for event in event_list:
            current_by_kind.setdefault(event["advancement"]["kind"], []).append(event)
        level = next((e for e in event_list if e["advancement"]["kind"] == "level_advance"), None)
        fallback = level or (event_list[-1] if event_list else cumulative_events[-1])

        def composite(events: list[dict[str, Any]], rule_id: str, inputs: dict[str, Any]) -> dict[str, Any]:
            chosen = events or [fallback]
            chosen = [e for e in chosen if e is not None]
            return {
                "event_ids": [e["event_id"] for e in chosen],
                "event_hashes": [e["event_hash"] for e in chosen],
                "catalog_record_ids": [e["subject"]["record_id"] for e in chosen],
                "catalog_record_hashes": [e["content_binding"]["record_hash"] for e in chosen],
                "acquisition_channels": [e["legal_channel"] for e in chosen],
                "source_evidence": [source for e in chosen for source in e["source_evidence"]],
                "calculation": {"rule_id": rule_id, "inputs": inputs, "outputs": {}},
            }

        def provider_for(pointer: str, value: Any) -> dict[str, Any]:
            top = pointer.split("/")[3] if pointer.startswith(f"/rows/{row_index}/") else "row"
            if top in {"cl", "pb", "hp", "resource_changes", "resources_after_level", "free_level_talents", "trained_choices", "legality"}:
                return composite([fallback], f"stage2.ledger.{top}.v1", {"cl": row["cl"]})
            if top in {"ability_score_effects", "ability_scores_after_level"}:
                events = current_by_kind.get("ability_score_change", []) or (by_kind.get("starting_state", [])[-1:] if row["cl"] == 1 else [])
                return composite(events, "stage2.ability-score-replay.v1", {"cl": row["cl"]})
            scalar_kinds = {
                "background": ["background_acquisition"],
                "background_aspect": ["background_aspect_acquisition"],
                "background_talent": ["background_talent_acquisition"],
                "origin_insight": ["origin_insight_acquisition"],
                "method": ["method_activation", "method_acquisition"],
                "foundation": ["foundation_expression", "foundation_acquisition"],
                "subpaths_after_level": ["subpath_acquisition", "typed_none"],
            }
            if top in scalar_kinds:
                events: list[dict[str, Any]] = []
                for kind in scalar_kinds[top]:
                    events.extend(by_kind.get(kind, []))
                return composite(events[-1:], f"stage2.ledger.{top}.v1", {"cl": row["cl"]})
            event_kind_fields = {
                "path_acquisitions": "path_acquisition",
                "subpath_acquisitions": "subpath_acquisition",
                "manual_acquisitions": "manual_acquisition",
                "forged_technique_acquisitions": "forged_technique_acquisition",
                "equipment_acquisitions": "equipment_acquisition",
                "new_aspect_acquisition": "aspect_acquisition",
            }
            if top in event_kind_fields:
                events = current_by_kind.get(event_kind_fields[top], [])
                if top == "new_aspect_acquisition":
                    events = events + [e for e in current_by_kind.get("talent_acquisition", []) if e["legal_channel"] == "new-aspect-bonus-talent"]
                return composite(events, f"stage2.ledger.{top}.v1", {"cl": row["cl"]})
            cumulative_fields = {
                "paths_after_level": "paths",
                "known_aspects_after_level": "known_aspects",
                "known_talents_after_level": "known_talents",
                "manuals_after_level": "manuals",
                "forged_techniques_after_level": "forged_techniques",
                "equipment_after_level": "equipment",
            }
            if top in cumulative_fields:
                ids: list[str] = []
                if isinstance(value, str) and value in by_id:
                    ids = [value]
                events = [by_id[x] for x in ids if x in by_id]
                return composite(events, f"stage2.cumulative-{cumulative_fields[top]}.v1", {"cl": row["cl"]})
            if top == "event_ids" and isinstance(value, str):
                return composite([by_event_id.get(value)], "stage2.event-membership.v1", {"cl": row["cl"]})
            return composite([fallback], "stage2.level-row-field.v1", {"cl": row["cl"], "pointer": pointer})

        def walk(pointer: str, value: Any) -> None:
            if isinstance(value, dict):
                if not value:
                    target[pointer] = provider_for(pointer, value)
                for key, child in value.items():
                    escaped = str(key).replace("~", "~0").replace("/", "~1")
                    walk(f"{pointer}/{escaped}", child)
            elif isinstance(value, list):
                if not value:
                    target[pointer] = provider_for(pointer, value)
                for index, child in enumerate(value):
                    walk(f"{pointer}/{index}", child)
            else:
                target[pointer] = provider_for(pointer, value)

        prefix = f"/rows/{row_index}"
        for key, value in row.items():
            if key == "row_hash":
                continue
            walk(f"{prefix}/{key}", value)
        target[f"{prefix}/row_hash"] = composite(event_list, "stage2.level-row-hash.v1", {"row_without_hash_sha256": sha256_json({k: v for k, v in row.items() if k != "row_hash"})})

    @staticmethod
    def _composite_provenance(events: list[dict[str, Any]], rule_id: str, inputs: dict[str, Any]) -> dict[str, Any]:
        return {
            "event_ids": [e["event_id"] for e in events],
            "event_hashes": [e["event_hash"] for e in events],
            "catalog_record_ids": [e["subject"]["record_id"] for e in events],
            "catalog_record_hashes": [e["content_binding"]["record_hash"] for e in events],
            "acquisition_channels": [e["legal_channel"] for e in events],
            "source_evidence": [source for e in events for source in e["source_evidence"]],
            "calculation": {"rule_id": rule_id, "inputs": inputs, "outputs": {}},
        }

    @staticmethod
    def _leaf_pointers(value: Any, pointer: str = "") -> set[str]:
        pointers: set[str] = set()
        if isinstance(value, dict):
            if not value:
                pointers.add(pointer or "/")
            for key, child in value.items():
                escaped = str(key).replace("~", "~0").replace("/", "~1")
                pointers |= Stage2AdvancementService._leaf_pointers(child, f"{pointer}/{escaped}")
        elif isinstance(value, list):
            if not value:
                pointers.add(pointer or "/")
            for index, child in enumerate(value):
                pointers |= Stage2AdvancementService._leaf_pointers(child, f"{pointer}/{index}")
        else:
            pointers.add(pointer or "/")
        return pointers

    @staticmethod
    def _orphaned_final_elements(state: dict[str, Any]) -> list[dict[str, Any]]:
        record_events = state.get("record_event_ids", {})
        candidates: list[tuple[str, str]] = []
        scalar = {
            "/background": state.get("background"),
            "/background_aspect": state.get("background_aspect"),
            "/background_talent": state.get("background_talent"),
            "/origin_insight": state.get("origin_insight"),
        }
        for pointer, record_id in scalar.items():
            if isinstance(record_id, str):
                candidates.append((pointer, record_id))
        for field in ("paths", "known_aspects", "known_talents", "manuals", "forged_techniques", "equipment"):
            for index, record_id in enumerate(state.get(field, []) if isinstance(state.get(field), list) else []):
                candidates.append((f"/{field}/{index}", record_id))
        if isinstance(state.get("subpaths"), list):
            for index, record_id in enumerate(state["subpaths"]):
                candidates.append((f"/subpaths/{index}", record_id))
        for field in ("method", "foundation"):
            value = state.get(field)
            if isinstance(value, dict):
                for key in ("record_id", "path_expression"):
                    record_id = value.get(key)
                    if isinstance(record_id, str):
                        candidates.append((f"/{field}/{key}", record_id))
        return [
            {"pointer": pointer, "record_id": record_id, "reason": "No causal Advancement Event exists for this final-state record."}
            for pointer, record_id in candidates
            if record_id not in record_events
        ]

    def _update_project_after_batch(self,conn,project_id:str,replay:dict[str,Any],event_ids:list[str],state_hash:str,proposal_id:str,final_revision:int)->dict[str,Any]:
        row,old=self._project_row(conn,project_id)
        commits=list(old.get("stage_commits") or [])
        commits.append({"stage":2,"revision":final_revision,"status":"sealed","state_hash":state_hash,"prompt_packet_ids":[],"response_ids":[proposal_id],"event_ids":event_ids})
        updated=canonical_project_document(project_id=project_id,name=old["name"],revision=final_revision,status="stage_2",created_at=old["created_at"],updated_at=utcnow(),catalog_build_id=old["content_lock"]["catalog_build_id"],pack_locks=old["content_lock"]["packs"],user_locks=old["user_locks"],source_inputs=old["source_inputs"],event_count=replay["event_count"],head_hash=replay["latest_event_hash"],active_stage=2,stage_commits=commits,generated_artifacts=old["generated_artifacts"],candidates=old["candidates"],acceptance=old["acceptance"])
        self.registry.validate(updated)
        conn.execute("UPDATE projects SET status=?,revision=?,updated_at=?,project_json=?,canonical_project_hash=?,canonical_schema_version=?,contract_status='valid' WHERE project_id=?",(updated["status"],final_revision,updated["updated_at"],canonical_json(updated),canonical_project_hash(updated),updated["schema_version"],project_id))
        return updated

    # ---------- projections and reconciliation ----------
    def _ledger_document(self, project: dict[str, Any], events: list[dict[str, Any]], state: dict[str, Any], rows: list[dict[str, Any]]) -> dict[str, Any]:
        ledger = {
            "schema_version": LEDGER_VERSION,
            "project_id": project["project_id"],
            "project_revision": project["revision"],
            "content_lock_hash": project["content_lock"]["lock_hash"],
            "event_head_hash": project["event_stream"].get("head_hash"),
            "target_cl": state["current_cl"],
            "rows": rows,
            "final_state_hash": sha256_json(state),
            "generated_at_rule": "deterministic-no-wall-clock",
        }
        self.registry.validate(ledger)
        return ledger

    def _markdown(self, ledger: dict[str, Any]) -> str:
        lines = [
            "# Tianxia Leveling Ledger",
            f"Project: `{ledger['project_id']}`",
            f"Revision: **{ledger['project_revision']}**",
            f"Target CL: **{ledger['target_cl']}**",
            "",
        ]
        for row in ledger["rows"]:
            resources = "; ".join(
                f"{resource_id}: +{data['gain']} → {data['total']}"
                for resource_id, data in sorted(row["resource_changes"].items())
            ) or "None (typed empty collection)"
            new_aspect = row["new_aspect_acquisition"]
            if new_aspect.get("state") == "acquired":
                new_aspect_text = f"{', '.join(new_aspect['aspect_record_ids'])} + bonus {', '.join(new_aspect['bonus_talent_record_ids'])}"
            else:
                new_aspect_text = f"None — {new_aspect['reason_code']}"
            lines += [
                f"## CL {row['cl']}",
                f"- PB: **+{row['pb']}**",
                f"- HP: +{row['hp']['gain']} → **{row['hp']['total']}**",
                f"- Resources: {resources}",
                f"- Ability scores after level: `{canonical_json(row['ability_scores_after_level'])}`",
                f"- Background: `{canonical_json(row['background'])}`",
                f"- Background Aspect: `{canonical_json(row['background_aspect'])}`",
                f"- Background Talent: `{canonical_json(row['background_talent'])}`",
                f"- Origin Insight: `{canonical_json(row['origin_insight'])}`",
                f"- Paths after level: {', '.join(row['paths_after_level'])}",
                f"- Subpaths after level: `{canonical_json(row['subpaths_after_level'])}`",
                f"- Method: `{canonical_json(row['method'])}`",
                f"- Foundation: `{canonical_json(row['foundation'])}`",
                f"- Free level talents: {row['free_level_talents']['used']}/{row['free_level_talents']['capacity']} — {', '.join(row['free_level_talents']['record_ids']) or 'None (typed empty collection)'}",
                f"- Trained choices: {row['trained_choices']['used']}/{row['trained_choices']['capacity']} — {', '.join(row['trained_choices']['record_ids']) or 'None (typed empty collection)'}",
                f"- New Aspect acquisition: {new_aspect_text}",
                f"- Known Aspects after level: {', '.join(row['known_aspects_after_level'])}",
                f"- Known talents after level: {', '.join(row['known_talents_after_level'])}",
                f"- Manual acquisitions: {', '.join(row['manual_acquisitions']) or 'None (typed empty collection)'}",
                f"- Forged Technique acquisitions: {', '.join(row['forged_technique_acquisitions']) or 'None (typed empty collection)'}",
                f"- Equipment acquisitions: {', '.join(row['equipment_acquisitions']) or 'None (typed empty collection)'}",
                f"- Legality: **{row['legality']['status']}** ({row['legality']['event_count']} causal events)",
                f"- Event IDs: {', '.join(row['event_ids'])}",
                "",
            ]
        text = "\n".join(lines).rstrip() + "\n"
        if any(PLACEHOLDER_RE.search(line.strip()) for line in text.splitlines()):
            raise FoundryError("STAGE2_PLACEHOLDER_FORBIDDEN", "A forbidden placeholder entered the human-readable ledger.")
        return text

    def rebuild(self, project_id: str) -> dict[str, Any]:
        with self.db.transaction() as conn:
            _row, project = self._project_row(conn, project_id)
            events = self._existing_v2_events(conn, project_id)
            state, rows, provenance_entries = self._state_from_events(events, project_id)
            blockers: list[dict[str, Any]] = []
            if not events:
                blockers.append(_block("NO_STAGE2_ADVANCEMENT_EVENTS", "/events", "No canonical Stage 2 Advancement Events have been committed."))
            if state["current_cl"] < 1:
                blockers.append(_block("LEVEL_SEQUENCE_EMPTY", "/rows", "No complete CL1-current-level sequence exists."))

            ledger_candidate = self._ledger_document(project, events, state, rows) if not blockers else None
            if ledger_candidate and events:
                head = events[-1]
                for pointer in ("/schema_version", "/project_id", "/project_revision", "/content_lock_hash", "/event_head_hash", "/target_cl", "/generated_at_rule"):
                    provenance_entries[pointer] = self._composite_provenance([head], "stage2.ledger-metadata.v1", {"pointer": pointer, "project_revision": project["revision"]})
                provenance_entries["/final_state_hash"] = self._composite_provenance(events, "stage2.final-state-replay-hash.v1", {"event_count": len(events)})
                required_pointers = self._leaf_pointers(ledger_candidate)
                proven_pointers = set(provenance_entries)
                unproven = sorted(required_pointers - proven_pointers)
                if unproven:
                    blockers.append(_block("FINAL_STATE_WITHOUT_CAUSAL_PROVENANCE", "/provenance", "One or more Leveling Ledger fields lack event/catalog/calculation provenance.", unproven_pointers=unproven))
            else:
                required_pointers = set()
                unproven = []

            orphaned = self._orphaned_final_elements(state)
            if orphaned:
                blockers.append(_block("FINAL_STATE_ELEMENT_WITHOUT_CAUSAL_EVENT", "/final_state", "One or more final-state records have no causal Advancement Event.", orphaned=orphaned))

            blocker_report = {
                "schema_version": BLOCKER_VERSION,
                "project_id": project_id,
                "project_revision": project["revision"],
                "blocked": bool(blockers),
                "blockers": blockers,
            }
            self.registry.validate(blocker_report)
            ledger = ledger_candidate if not blockers else None
            provenance = {
                "schema_version": "TianxiaFoundry.Stage2FieldProvenanceMap.v1",
                "project_id": project_id,
                "project_revision": project["revision"],
                "entries": provenance_entries,
                "event_count": len(events),
                "coverage": {
                    "required": len(required_pointers) if required_pointers else max(1, len(provenance_entries)),
                    "proven": len(required_pointers & set(provenance_entries)) if required_pointers else max(1, len(provenance_entries)),
                    "unproven": len(unproven),
                },
            }
            if events and provenance_entries:
                self.registry.validate(provenance)
            event_state_hash = sha256_json(state)
            ledger_state_hash = ledger_candidate["final_state_hash"] if ledger_candidate else event_state_hash
            mismatches = []
            if event_state_hash != ledger_state_hash:
                mismatches.append({"code": "FINAL_STATE_HASH_MISMATCH"})
            reconciliation = {
                "schema_version": RECON_VERSION,
                "project_id": project_id,
                "project_revision": project["revision"],
                "valid": not blockers and not mismatches and not orphaned,
                "event_state_hash": event_state_hash,
                "ledger_state_hash": ledger_state_hash,
                "orphaned_final_elements": orphaned,
                "mismatches": mismatches,
            }
            self.registry.validate(reconciliation)
            artifacts = {
                "Stage2_Blocker_Report.json": canonical_json(blocker_report).encode(),
                "Stage2_Field_Provenance_Map.json": canonical_json(provenance).encode(),
                "Stage2_Final_State_Reconciliation.json": canonical_json(reconciliation).encode(),
            }
            if ledger:
                artifacts["Leveling_Ledger.json"] = canonical_json(ledger).encode()
                artifacts["Leveling_Ledger.md"] = self._markdown(ledger).encode()
            conn.execute("DELETE FROM stage2_artifacts WHERE project_id=? AND project_revision=?", (project_id, project["revision"]))
            for name, data in artifacts.items():
                media = "application/json" if name.endswith(".json") else "text/markdown; charset=utf-8"
                conn.execute(
                    "INSERT INTO stage2_artifacts(project_id,project_revision,artifact_name,media_type,artifact_hash,artifact_bytes,created_at) VALUES(?,?,?,?,?,?,?)",
                    (project_id, project["revision"], name, media, sha256_bytes(data), data, utcnow()),
                )
            conn.execute("DELETE FROM stage2_level_snapshots WHERE project_id=? AND project_revision=?", (project_id, project["revision"]))
            if ledger:
                for rowdata in ledger["rows"]:
                    conn.execute(
                        "INSERT INTO stage2_level_snapshots(project_id,project_revision,character_cl,event_sequence,snapshot_hash,snapshot_json,created_at) VALUES(?,?,?,?,?,?,?)",
                        (project_id, project["revision"], rowdata["cl"], max([e["sequence"] for e in events if e["advancement"]["target_cl"] <= rowdata["cl"]] or [0]), rowdata["row_hash"], canonical_json(rowdata), utcnow()),
                    )
            return {
                "project_id": project_id,
                "project_revision": project["revision"],
                "status": "BLOCKED" if blockers else "READY",
                "event_count": len(events),
                "target_cl": state["current_cl"],
                "final_state_hash": event_state_hash,
                "blocker_report": blocker_report,
                "reconciliation": reconciliation,
                "provenance_coverage": provenance["coverage"],
                "artifacts": [
                    {
                        "artifact_name": name,
                        "sha256": sha256_bytes(data),
                        "media_type": "application/json" if name.endswith(".json") else "text/markdown; charset=utf-8",
                        "size_bytes": len(data),
                    }
                    for name, data in sorted(artifacts.items())
                ],
            }

    def status(self,project_id:str)->dict[str,Any]:
        with self.db.connection() as conn:
            row,project=self._project_row(conn,project_id)
            arts=[dict(r) for r in conn.execute("SELECT artifact_name,media_type,artifact_hash AS sha256,length(artifact_bytes) AS size_bytes,created_at FROM stage2_artifacts WHERE project_id=? AND project_revision=? ORDER BY artifact_name",(project_id,project["revision"]))]
            proposals=[dict(r) for r in conn.execute("SELECT proposal_id,target_cl,status,proposal_hash,approved_by,created_at,updated_at FROM stage2_proposals WHERE project_id=? ORDER BY created_at DESC",(project_id,))]
            blockers=[{"code":r["blocker_code"],"severity":r["severity"],"pointer":r["pointer"],"message":r["message"],"details":json.loads(r["details_json"])} for r in conn.execute("SELECT * FROM stage2_blockers WHERE project_id=? AND resolved_at IS NULL ORDER BY created_at",(project_id,))]
            return {"project_id":project_id,"project_revision":project["revision"],"content_lock_hash":project["content_lock"]["lock_hash"],"proposals":proposals,"artifacts":arts,"blockers":blockers,"stage2_ai_provider_bridge_implemented":False,"command5_candidate_claimed":False,"gm_screen_acceptance_claimed":False}

    def ledger(self,project_id:str)->dict[str,Any]:
        status=self.rebuild(project_id)
        if status["status"]!="READY": raise FoundryError("STAGE2_LEDGER_BLOCKED","The Leveling Ledger is blocked.",details=status["blocker_report"])
        return json.loads(self.artifact(project_id,"Leveling_Ledger.json")[1])

    def validate_ledger_document(self, project_id: str, ledger: dict[str, Any]) -> dict[str, Any]:
        blockers: list[dict[str, Any]] = []
        try:
            self.registry.validate(ledger, LEDGER_VERSION)
        except Exception as exc:
            blockers.append(_block("LEVELING_LEDGER_SCHEMA_INVALID", "", "The supplied Leveling Ledger does not match the canonical schema.", diagnostics=getattr(exc, "to_dict", lambda: {"message": str(exc)})()))
        try:
            expected = self.ledger(project_id)
        except FoundryError as exc:
            blockers.append(_block("DETERMINISTIC_LEDGER_UNAVAILABLE", "", "The authoritative event stream cannot currently produce a complete ledger.", error=exc.to_dict()))
            expected = None
        if expected is not None and canonical_json(ledger) != canonical_json(expected):
            blockers.append(_block("LEVELING_LEDGER_DOES_NOT_MATCH_EVENTS", "", "The supplied ledger differs from deterministic replay of the complete event stream.", expected_hash=sha256_json(expected), actual_hash=sha256_json(ledger)))
        for i,row in enumerate(ledger.get("rows",[]) if isinstance(ledger,dict) else []):
            if i and row.get("cl") == ledger["rows"][i-1].get("cl"):
                blockers.append(_block("COPIED_OR_REPEATED_LEVEL_ROW",f"/rows/{i}","A level row repeats a prior CL."))
            computed=sha256_json({k:v for k,v in row.items() if k!="row_hash"})
            if row.get("row_hash") != computed:
                blockers.append(_block("CUMULATIVE_SNAPSHOT_TAMPERED",f"/rows/{i}/row_hash","The level snapshot hash does not match its fields.",expected=computed,actual=row.get("row_hash")))
        def walk(value:Any,pointer:str=""):
            if isinstance(value,str) and PLACEHOLDER_RE.match(value.strip()): blockers.append(_block("PLACEHOLDER_FORBIDDEN",pointer,"Forbidden placeholder text appears in the ledger projection.",value=value))
            elif isinstance(value,dict):
                for k,v in value.items(): walk(v,pointer+"/"+str(k).replace("~","~0").replace("/","~1"))
            elif isinstance(value,list):
                for i,v in enumerate(value): walk(v,pointer+f"/{i}")
        walk(ledger)
        return {"valid":not blockers,"blockers":blockers,"expected_hash":sha256_json(expected) if expected else None,"actual_hash":sha256_json(ledger) if isinstance(ledger,dict) else None}

    def audit(self, project_id: str) -> dict[str, Any]:
        chain=self.projects.verify_chain(project_id)
        status=self.rebuild(project_id)
        blockers=list(status["blocker_report"]["blockers"])
        if not chain.get("valid"): blockers.append(_block("EVENT_CHAIN_TAMPERED","/events","The append-only event hash chain failed verification.",errors=chain.get("errors")))
        if status["status"]=="READY":
            ledger=self.ledger(project_id); validation=self.validate_ledger_document(project_id,ledger); blockers.extend(validation["blockers"])
            _,prov_bytes,_=self.artifact(project_id,"Stage2_Field_Provenance_Map.json"); prov=json.loads(prov_bytes)
            if prov.get("coverage",{}).get("unproven"):
                blockers.append(_block("FINAL_STATE_WITHOUT_CAUSAL_PROVENANCE","/provenance","One or more projected fields lack causal event provenance.",coverage=prov.get("coverage")))
        return {"project_id":project_id,"valid":not blockers,"chain":chain,"stage2":status,"blockers":blockers}

    def artifact(self,project_id:str,name:str)->tuple[str,bytes,str]:
        with self.db.connection() as conn:
            row,project=self._project_row(conn,project_id)
            art=conn.execute("SELECT media_type,artifact_hash,artifact_bytes FROM stage2_artifacts WHERE project_id=? AND project_revision=? AND artifact_name=?",(project_id,project["revision"],name)).fetchone()
            if not art: raise FoundryError("STAGE2_ARTIFACT_NOT_FOUND","No Stage 2 artifact with that name exists for the current project revision.",status_code=404)
            data=bytes(art["artifact_bytes"])
            if sha256_bytes(data)!=art["artifact_hash"]: raise FoundryError("STAGE2_ARTIFACT_TAMPERED","The stored Stage 2 artifact hash does not match its bytes.")
            return art["media_type"],data,art["artifact_hash"]
