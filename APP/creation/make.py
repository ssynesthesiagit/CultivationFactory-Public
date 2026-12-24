"""Turn a draft whose every slot is filled into a finished character."""
from __future__ import annotations

import tempfile
import uuid
from pathlib import Path
from typing import Any

from app.core import FoundryError, canonical_json, sha256_json
from character_creation import acquisition_choices
from character_creation.choice_snapshot import materialize_choice_snapshot
from character_creation.constructed_arts.records import build_starting_kit_record
from character_creation.starting_proficiency_authority import (
    build_starting_proficiency_choice_contract,
    validate_starting_proficiency_choices,
)
from combat.factory_compiler import equipment_list
from non_aspect_authority.foundation_mechanics import FOUNDATION_MECHANICS_PACK_VERSION
from non_aspect_authority.method_mechanics import METHOD_MECHANICS_PACK_VERSION
from non_aspect_authority.service import _TRUSTED_INITIAL_CREATION_BOUNDARY
from stage2.service import ZERO_HASH, RulesCausalStage2Service

from . import rows as creation_rows
from .rules import Rules
from .sheet import grown, starting_kit

# What two Subpaths ask for at the moment they are entered, and the slot that answers it.
STARTS = {"five_elements_start": "pick:tianxia.subpath.qi.five_elements_cultivator.feature.fivefold_attunement", "void_scar": "scar"}
PROFICIENCIES = "TianxiaFoundry.ServerDerivedStartingProficiencies.v1"


class Events(RulesCausalStage2Service):
    """The advancement event compiler, reading a new character's choices instead of a stored proposal."""

    def __init__(self, rules: Rules, choices: dict[str, list[str]]) -> None:
        super().__init__(rules.db)
        self.rules, self.choices = rules, choices
        self.own: dict[str, dict[str, Any]] = {}

    def _resolve_record_after_proof(self, conn, project_id, record_id, *, authority_service=None):
        if record_id in self.own:
            return self.own[record_id]
        known = self.rules.compiled
        if record_id not in known:
            known[record_id] = self.projects._resolve_locked_record_after_proof(
                conn, project_id, record_id, authority_service=self.rules.authority,
                method_version=METHOD_MECHANICS_PACK_VERSION, foundation_version=FOUNDATION_MECHANICS_PACK_VERSION,
            ) if record_id else None
        return known[record_id]

    def _equal_initial_path_records(self, conn, project_id, state):
        return [self._resolve_record_after_proof(conn, project_id, path_id) for path_id in sorted(state.get("paths") or [])]

    def _creation_training_contract_for_execution(self, conn, project_id):
        return self.rules.training

    def _trusted_initial_talent_selection(self, *args, **kwargs):
        return True

    def _creator_proof_policy_active(self, conn, project_id):
        return True

    def write(self, conn, project_id: str, choices: list[dict[str, Any]]) -> None:
        """Compile the ordered choices into the character's event stream."""
        project_row, project = self._project_row(conn, project_id)
        source = {"project_id": project_id, "proposal_id": str(uuid.uuid5(uuid.NAMESPACE_URL, f"creation:{project_id}")), "idempotency_key": f"creation:{project_id}", "expected_project_revision": project_row["revision"], "created_at": project_row["created_at"]}
        before = self._all_events(conn, project_id)
        stream = list(before)
        state = self._mechanical_state([], project_id)
        records: dict[str, dict[str, Any] | None] = {}
        for index, choice in enumerate(choices):
            event, state, issues = self._choice_event(
                conn=conn, row=source, project=project, state=state, choice=choice, index=index, sequence=len(stream) + 1,
                previous_hash=stream[-1]["event_hash"] if stream else ZERO_HASH, generic_prefix=stream, record_cache=records,
            )
            if issues:
                raise FoundryError("CREATION_CHOICE_ILLEGAL", issues[0]["message"], details={"choice": choice, "issues": issues}, status_code=422)
            stream.append(event)
        events = stream[len(before):]
        for event in events:
            conn.execute(
                "INSERT INTO events(project_id,sequence_no,event_id,event_hash,previous_event_hash,created_at,event_json,canonical_schema_version,contract_status) VALUES(?,?,?,?,?,?,?,?,'valid')",
                (project_id, event["sequence"], event["event_id"], event["event_hash"], event["previous_event_hash"], event["created_at"], canonical_json(event), event["schema_version"]),
            )
            conn.executemany(
                "INSERT OR REPLACE INTO stage2_calculation_authority_receipts(event_id,authority_role,record_id,record_hash,source_hash,binding_hash,binding_json) VALUES(?,?,?,?,?,?,?)",
                [(event["event_id"], bind["role"], bind["record_id"], bind["record_hash"], bind["source_hash"], sha256_json(bind), canonical_json(bind)) for bind in event["advancement"]["authority_bindings"]],
            )
        self._update_project_after_batch(
            conn, project_id, self.projects._replay_events(conn, project_id), [event["event_id"] for event in events],
            sha256_json(state), source["proposal_id"], int(project_row["revision"]) + len(events),
        )


def locks(draft: dict[str, Any], method_access: dict[str, Any]) -> list[dict[str, Any]]:
    story = draft.get("story") or {}
    concept = story.get("concept") or draft.get("idea") or ""
    values = {
        "character.identity.display_name": draft.get("name"),
        "character.identity.final_concept": concept,
        "concept": concept,
        "source_reference": "Original character",
        "target_cl": draft["level"],
        "power_band": draft["power"],
        "character_sheet.generation_route": "ai_bootstrap",
        "character_sheet.method_access_plan": method_access,
        "character_sheet.locked_choices": {"path_choice": draft["choices"]["path"]},
        "character_creation.draft": draft,
    }
    started = {key: draft["choices"][slot][0] for key, slot in STARTS.items() if slot in draft["choices"]}
    if started:
        values[acquisition_choices.FIELD] = started
    if draft.get("title"):
        values["character.identity.title"] = draft["title"]
    return [
        {"lock_id": f"lock.{index}", "field": field, "value": value, "created_revision": 0, "source": "character_creation"}
        for index, (field, value) in enumerate(values.items(), 1)
    ]


def proficiencies(rules: Rules, project: dict[str, Any], choices: dict[str, list[str]]) -> dict[str, Any]:
    """The skills, tools and languages the character starts with, as the lock the projection reads."""
    selected = {"path_choice": choices["path"], "background_choice": choices["background"], "origin_insight_choice": choices["origin"]}
    contract = build_starting_proficiency_choice_contract(
        path_profiles=rules.authority.path_profiles, backgrounds=rules.authority.backgrounds,
        choices_by_slot={slot: {record_id: rules.proficiency_row(record_id) for record_id in ids} for slot, ids in selected.items()},
        allowed_choice_ids_by_slot=selected, campaign_language_source_text="", campaign_language_source={},
    )
    maps = {
        "path_skill_choices_by_path_id": {path_id: choices[f"skills:{path_id}"] for path_id in choices["path"]},
        "origin_skill_choices_by_origin_id": {choices["origin"][0]: choices["origin_skill"]} if choices.get("origin_skill") else {},
        "background_language_choices_by_background_id": {},
    }
    validated = validate_starting_proficiency_choices(contract=contract, selected_by_slot=selected, bounded_choices=maps)
    if not validated["valid"]:
        raise FoundryError("CREATION_SKILLS_ILLEGAL", "The chosen skills do not fit the Path, Background and Origin Insight.", details=validated, status_code=422)
    choices_sha256 = sha256_json(choices)
    value = {
        "schema": PROFICIENCIES, "contract": contract, "response_maps": maps, "selected_by_slot": selected, "validated": validated,
        "binding": {
            "schema": PROFICIENCIES, "run_id": f"creation:{project['project_id']}", "project_id": project["project_id"], "starting_revision": 0,
            "content_lock_hash": project["content_lock"]["lock_hash"], "request_sha256": choices_sha256, "response_sha256": choices_sha256,
        },
    }
    return {
        "field": "character.choices.starting_proficiencies", "value": value,
        "source": f"cg1-starting-proficiencies:{sha256_json(value)}:server-derived", "lock_id": "lock.cg1.character-choices-starting-proficiencies",
    }


def learn_method(rules: Rules, project_id: str, plan: dict[str, Any]) -> str:
    """Record how the character came to its Method, and return the evidence's id."""
    targets = {key: plan[key] for key in (
        "method_id", "access_tier", "route_type", "route_label", "owner_annotation", "source_reference",
        "source_route_sha256", "route_commitment_sha256", "method_registry_commitment_sha256",
    )}
    return rules.authority.commit_authority_event(
        project_id, "method_access", targets, creation_authority="PROJECT_AUTHORITY_SERVICE", idempotency_key=f"creation:{project_id}:method",
    )["evidence_id"]


def _pack(table: Any, project_id: str) -> None:
    """What stays at home when the character goes to a fight: body armour it does not wear, and, while the load is still more than
    it can carry, its ordinary gear, the heaviest first."""
    carrying = equipment_list(table.combat._factory_owner_sheet(project_id))
    spare = [row for row in carrying["items"] if row["kind"] == "armor" and not row["worn"] and not row.get("shield")]
    gear = [row for row in carrying["items"] if row["kind"] == "item" and not row.get("treasure") and ".weapon." not in row["item_id"]]
    load, home = float(carrying["weight_lb"]) - sum(float(row["weight_lb"]) for row in spare), spare
    for row in sorted(gear, key=lambda row: -float(row["weight_lb"])):
        if load <= carrying["capacity_lb"]:
            break
        load -= float(row["weight_lb"])
        home.append(row)
    table.buttons.save_left_behind(project_id, sorted(row["key"] for row in home))


def make(app_state: Any, rules: Rules, draft: dict[str, Any]) -> str:
    projects = app_state.projects
    access = rules.authority.resolve_initial_method_access(draft["choices"]["method"][0], route_choice="route-personal-teacher", owner_annotation=None)
    project = projects.create_project(working_name=draft.get("name") or "Unnamed", quality_target=draft["power"], user_locks=locks(draft, access), builder_persistence_state="temporary")
    try:
        _build(app_state, rules, draft, project, access)
    except Exception:  # a character is there whole or not at all; its draft stays
        projects.delete_project_permanently(project["project_id"])
        raise
    return project["project_id"]


def _build(app_state: Any, rules: Rules, draft: dict[str, Any], project: dict[str, Any], access: dict[str, Any]) -> None:
    choices, projects, project_id = draft["choices"], app_state.projects, project["project_id"]
    projects.materialize_server_derived_user_lock(project_id, **proficiencies(rules, project["project"], choices))
    snapshot = materialize_choice_snapshot(projects.get_project(project_id)["project"])
    kit = build_starting_kit_record(starting_kit(draft, project_id))
    events = Events(rules, choices)
    events.own = {kit["record_id"]: kit}
    rules.authority.initialize_for_project(
        project_id, target_cl=1, path_ids=choices["path"], method_id=choices["method"][0],
        access_source_records=[learn_method(rules, project_id, access)],
        foundation_id=None, background_id=choices["background"][0],
        background_route_ids=rules.background_route(choices),
        path_attainment_by_id={path_id: 1 for path_id in choices["path"]}, subpath_ids=[],
        trusted_initial_creation=True, _initial_creation_authority=_TRUSTED_INITIAL_CREATION_BOUNDARY,
    )
    with rules.db.transaction() as conn:
        projects.insert_constructed_art_records(conn, project_id, [kit])
        events.write(conn, project_id, creation_rows.build(rules, choices, kit))
    app_state.projections._build_for_character_creation(project_id, stage2_service=events, choice_snapshot=snapshot, force=True)
    with tempfile.TemporaryDirectory(prefix="creation-") as output:
        app_state.production_release.compile(project_id, output_root=Path(output), register=True)
    table = app_state.agent_seats.table
    table.buttons.save_advancement(project_id, grown(rules, draft, project_id)[1])
    _pack(table, project_id)
    projects.mark_builder_completed(project_id)
