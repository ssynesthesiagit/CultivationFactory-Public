from __future__ import annotations

import json
from pathlib import Path

from app.core import sha256_file
from projector.v3_bridge import _dynamic_display_contract
from stage2.service import RulesCausalStage2Service, _state


_BODY_PATH = "tianxia.path.body_refining"
_QI_PATH = "tianxia.path.qi_cultivation"
_SPIRIT_PATH = "tianxia.path.spirit_awakening"
_BODY_SUBPATH = "tianxia.subpath.body.flesh_crucible"
def _fixture_marker_project(root: str, *, source_suffix: str | None = None) -> dict:
    fixture_path = __import__("pathlib").Path(root) / "authority" / "Tianxia_C2AR1_Fixture_Selections_R1.json"
    fixture = json.loads(fixture_path.read_text(encoding="utf-8"))
    marker = f"owner-ratified:{fixture['fixture_id']}:{sha256_file(fixture_path)}"
    if source_suffix is not None:
        marker = source_suffix
    prefix = fixture["required_prefix"]
    return {
        "revision": int(prefix["revision"]) + 1,
        "user_locks": [
            {
                "lock_id": f"lock.c2ar1.{index}",
                "field": field,
                "value": value,
                "created_revision": int(prefix["revision"]) + 1,
                "source": marker,
            }
            for index, (field, value) in enumerate({
                "character.identity.display_name": fixture["selections"]["display_name"],
                "character.choices.qi_cultivation_skills": fixture["selections"]["qi_cultivation_skills"],
                "character.choices.street_hardened": fixture["selections"]["street_hardened"],
                "character.choices.language": fixture["selections"]["language"],
            }.items(), start=1)
        ],
    }


def _legacy_subpath_probe_events(event_head: str) -> list[dict]:
    events = [
        {
            "event_id": f"probe.{index}",
            "event_hash": "0" * 64,
            "advancement": {
                "kind": "typed_none",
                "target_cl": 1,
                "details": {"target": "forged_techniques"},
            },
        }
        for index in range(24)
    ]
    events.append({
        "event_id": "probe.subpath",
        "event_hash": event_head,
        "advancement": {
            "kind": "subpath_acquisition",
            "target_cl": 3,
            "details": {},
            "calculation": {"outputs": {}},
        },
        "subject": {"record_id": _BODY_SUBPATH},
    })
    return events


def _completion_probe_state() -> dict:
    state = _state("historical-probe")
    state.update({
        "current_cl": 3,
        "completed_levels": [1, 2, 3],
        "ability_scores": {"STR": 8},
        "background": "background",
        "background_aspect": "background-aspect",
        "background_talent": "background-talent",
        "origin_insight": "origin",
        "paths": [_BODY_PATH],
        "method": {"state": "acquired", "record_id": "method"},
        "foundation": {"state": "acquired", "record_id": "foundation"},
        "recorded_arts": [{"record_id": "manual"}],
        "equipment": ["equipment"],
        "level_talents": {str(cl): [{"record_id": f"talent-{cl}"}] for cl in range(1, 4)},
        "event_occurrences": {"starting_state": [{"event_id": "starting"}]},
        "typed_none_states": {"forged_techniques": {"state": "none", "source_backed": True}},
        "forged_techniques": {"state": "none"},
        "required_milestones": [{
            "milestone_id": "legacy-subpath-milestone",
            "cl": 3,
            "allowed_kinds": ["subpath_acquisition"],
            "count": 1,
            "path_id": _BODY_PATH,
            "feature_kind": "subpath_selection",
        }],
    })
    return state


def test_generic_dual_path_subpath_milestones_require_each_path_owner(catalog_environment):
    service = RulesCausalStage2Service(catalog_environment["db"])
    events = _legacy_subpath_probe_events("generic-subpath-event-head")
    events[-1]["advancement"]["calculation"]["outputs"]["parent_path_id"] = _BODY_PATH
    state = _completion_probe_state()
    state["paths"] = [_BODY_PATH, _SPIRIT_PATH]
    state["authority_snapshots"][_BODY_SUBPATH] = {
        "record": {
            "record_id": _BODY_SUBPATH,
            "owning_path_id": _BODY_PATH,
        }
    }
    state["required_milestones"] = [
        {
            "milestone_id": "body-subpath-milestone",
            "cl": 3,
            "allowed_kinds": ["subpath_acquisition"],
            "count": 1,
            "path_id": _BODY_PATH,
            "feature_kind": "subpath_selection",
        },
        {
            "milestone_id": "spirit-subpath-milestone",
            "cl": 3,
            "allowed_kinds": ["subpath_acquisition"],
            "count": 1,
            "path_id": _SPIRIT_PATH,
            "feature_kind": "subpath_selection",
        },
    ]
    blocked = service._completion_blockers(
        state,
        3,
        events,
        _fixture_marker_project(
            str(catalog_environment["settings"].root_dir),
            source_suffix="generic-project",
        ),
    )
    missing = [row for row in blocked if row["code"] == "REQUIRED_PATH_MILESTONE_MISSING"]
    assert any(row["details"]["milestone"]["path_id"] == _SPIRIT_PATH for row in missing)
    assert not any(row["details"]["milestone"]["path_id"] == _BODY_PATH for row in missing)


def test_completion_rejects_multiple_initial_ai_aspect_free_talent_pairs(catalog_environment):
    service = RulesCausalStage2Service(catalog_environment["db"])
    state = _state("project.initial-route-cardinality")
    state.update({
        "current_cl": 1,
        "completed_levels": [1],
        "ability_scores": {"STR": 10},
        "background": "background",
        "background_aspect": "background-aspect",
        "background_talent": "background-talent",
        "origin_insight": "origin",
        "paths": [_QI_PATH],
        "method": {"state": "acquired", "record_id": "method"},
        "foundation": {"state": "acquired", "record_id": "foundation"},
        "recorded_arts": [{"record_id": "manual"}],
        "equipment": ["equipment"],
        "level_talents": {"1": [{"record_id": "talent-1"}]},
        "event_occurrences": {"starting_state": [{"event_id": "starting"}]},
        "typed_none_states": {"forged_techniques": {"state": "none", "source_backed": True}},
        "forged_techniques": {"state": "none"},
    })

    def event(event_id: str, kind: str) -> dict:
        return {
            "event_id": event_id,
            "event_hash": "0" * 64,
            "advancement": {
                "kind": kind,
                "target_cl": 1,
                "details": {},
                "calculation": {"outputs": {}},
            },
        }

    events = [
        event("ai-aspect-1", "ai_bootstrap_aspect_acquisition"),
        event("ai-aspect-2", "ai_bootstrap_aspect_acquisition"),
        event("ai-talent-1", "ai_bootstrap_talent_acquisition"),
        event("ai-talent-2", "ai_bootstrap_talent_acquisition"),
        event("forged-none", "typed_none"),
    ]
    events[-1]["advancement"]["details"] = {"target": "forged_techniques"}
    project = {
        "user_locks": [
            {"field": "character_sheet.generation_route", "value": "ai_bootstrap"},
        ],
    }

    blockers = service._completion_blockers(state, 1, events, project)
    route_blockers = [row for row in blockers if row["code"] == "CREATION_ROUTE_COUNT_INVALID"]
    assert len(route_blockers) == 1
    assert route_blockers[0]["details"]["ai_bootstrap_counts"] == {"aspect": 2, "talent": 2}


def test_dynamic_display_provenance_binds_each_subpath_feature_to_its_own_event():
    def feature(record_id: str) -> dict:
        return {
            "record_id": record_id,
            "record_hash": f"hash-{record_id}",
            "display_name": record_id,
            "content_type": "path_feature",
            "display_projection": {
                "short_description": f"Short {record_id}",
                "full_description": f"Full {record_id}",
            },
            "source": {
                "path": "authority/path.json",
                "anchor": f"feature:{record_id}",
                "source_hash": "a" * 64,
            },
            "compatibility": {
                "factory": {
                    "stage2_authority": {
                        "rule_id": f"rule:{record_id}",
                        "authority_complete": True,
                    }
                }
            },
        }

    contract = _dynamic_display_contract(
        {"project_id": "p", "revision": 4},
        {
            "canonical_project_id": "p",
            "project_revision": 4,
            "snapshot_sha256": "b" * 64,
        },
        {"feature.body": feature("feature.body"), "feature.spirit": feature("feature.spirit")},
        [],
        ["feature.body", "feature.spirit"],
        "packet.primary-subpath",
        {
            "feature.body": [{"event_id": "event.body-subpath", "packet_id": "packet.body-subpath", "target_cl": 3}],
            "feature.spirit": [{"event_id": "event.spirit-subpath", "packet_id": "packet.spirit-subpath", "target_cl": 3}],
        },
    )
    by_id = {row["record_id"]: row for row in contract["rules"]}
    assert by_id["feature.body"]["acquisition_source"] == {
        "target_cl": 3,
        "advancement_kind": "subpath_acquisition",
        "packet_ids": ["packet.body-subpath"],
        "event_ids": ["event.body-subpath"],
    }
    assert by_id["feature.spirit"]["acquisition_source"] == {
        "target_cl": 3,
        "advancement_kind": "subpath_acquisition",
        "packet_ids": ["packet.spirit-subpath"],
        "event_ids": ["event.spirit-subpath"],
    }
