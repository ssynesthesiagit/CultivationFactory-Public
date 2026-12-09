from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.core import FoundryError, sha256_json
from combat.typed_numbers import authority_mechanics
from factory_authoring.command4_actions import produce_action_documents
from factory_authoring.command5_profile import CharacterGMCommand5Profile


@pytest.fixture(autouse=True)
def synthetic_mechanics(monkeypatch):
    rows = {
        key: {"mechanic_id": key, "sphere_id": "sphere.test", "kind": "talent", "activation": {"economy": "action"}}
        for key in ("talent.test", "talent.rich")
    }
    mechanics = {**authority_mechanics(), **rows}
    monkeypatch.setattr("factory_authoring.command4_actions.authority_mechanics", lambda: mechanics)
    return rows


def _card(description: str, *, record_id: str = "talent.test", display_name: str = "Test Art") -> dict:
    return {
        "record_id": record_id,
        "record_hash": "a" * 64,
        "display_name": display_name,
        "full_description": description,
        "one_line_description": "A test art.",
        "source_packet_ids": ["packet.test"],
        "source": {"path": "rules.md", "anchor": "test", "sha256": "b" * 64},
        "acquisition_cl": 3,
        "acquisition_route": "level_talent_acquisition",
    }


def _complete_description(*, cost: str = "None") -> str:
    return "\n".join(
        (
            "Action Type: Action",
            "Factory Combat Bucket: action",
            "Factory Routing: combat_action_row",
            "Cost: " + cost,
            "Range: 30 feet",
            "Target: One creature",
            "Roll/Save/Check: Constitution save",
            "Effect: Apply the exact source-backed test effect.",
            "Failure: No effect on a successful save.",
            "Duration: Until the start of your next turn",
            "Limit: Once per turn",
            "Counterplay: Succeed on the save.",
        )
    )


def _locked_provenance(
    description: str,
    *,
    record_id: str = "talent.test",
    display_name: str = "Test Art",
) -> dict:
    return {
        "typed_choice_snapshot": {
            "typed_locks": [
                {
                    "field": "talent_dispositions",
                    "value": {
                        "talent_dispositions": [
                            {
                                "canonical_talent_id": record_id,
                                "owning_canonical_sphere_id": authority_mechanics().get(record_id, {}).get("sphere_id", "sphere.test"),
                                "display_name": display_name,
                                "full_description": description,
                            }
                        ]
                    },
                }
            ]
        }
    }


def test_owned_action_with_absent_typed_payment_is_ready():
    description = _complete_description(cost="99 Qi")
    documents = produce_action_documents([_card(description)], projection_provenance=_locked_provenance(description))
    surface = documents["Complete_Action_Surface.json"]
    [action] = surface["actions"]
    assert surface["unresolved"] == []
    assert action["cost"] == "None"
    assert action["resource_costs"] == action["resource_requirements"] == action["resource_gains"] == []


def test_typed_payment_preserves_alternatives_and_compound_parts(synthetic_mechanics):
    # The conflicting display cost is deliberately not an execution input.
    description = _complete_description(cost="99 Qi")
    synthetic_mechanics["talent.test"]["cost"] = [
        [{"resource": "cp", "amount": 2}, {"resource": "martial_focus", "amount": 1}],
        [{"resource": "stamina", "amount": 3}],
    ]
    documents = produce_action_documents([_card(description)], projection_provenance=_locked_provenance(description))
    [action] = documents["Complete_Action_Surface.json"]["actions"]
    assert action["cost"] == "2 CP + 1 Martial Focus or 3 Stamina"
    first, second = action["resource_cost_options"]
    assert first["default"] and not second["default"]
    assert action["resource_costs"] == first["resource_costs"]
    assert [(row["resource_id"], row["amount"]) for row in first["resource_costs"]] == [
        ("RES_CP", 2), ("RES_MARTIAL_FOCUS", 1),
    ]
    assert [(row["resource_id"], row["amount"]) for row in second["resource_costs"]] == [("RES_STAMINA", 3)]
    assert [(row["resource_id"], row["minimum"]) for row in first["resource_requirements"]] == [
        ("RES_CP", 2), ("RES_MARTIAL_FOCUS", 1),
    ]


def test_explosive_pill_displays_typed_payment_not_recipe_prose():
    record = "TAL_ALCHEMY_EXPLOSIVE_PILL"
    description = _complete_description(cost="1 Prepared Explosive Pill")
    documents = produce_action_documents(
        [_card(description, record_id=record, display_name="Explosive Pill")],
        projection_provenance=_locked_provenance(description, record_id=record),
    )
    [action] = documents["Complete_Action_Surface.json"]["actions"]
    assert action["cost"] == authority_mechanics()[record]["cost"][0][0]["text"] == "150 gp."
    assert action["resource_costs"] == action["resource_requirements"] == []
    assert action["resource_cost_options"] == []


def test_locked_talent_display_and_typed_mechanics_identity(synthetic_mechanics) -> None:
    card = _card("Action Type: Action", record_id="talent.rich")
    provenance = {
        "typed_choice_snapshot_sha256": "c" * 64,
        "typed_choice_snapshot": {
            "typed_locks": [
                {
                    "value": {
                        "talent_dispositions": [
                            {
                                "canonical_talent_id": "talent.rich",
                                "owning_canonical_sphere_id": "sphere.test",
                                "display_name": "Test Art",
                                "full_description": _complete_description(),
                                "short_description": "The retained canonical mechanics.",
                                "source_reference": {"path": "catalog.md", "anchor": "rich"},
                            }
                        ]
                    }
                }
            ]
        },
    }

    documents = produce_action_documents([card], projection_provenance=provenance)
    [action] = documents["Complete_Action_Surface.json"]["actions"]

    assert action["full_description"] == _complete_description()
    assert action["one_line_description"] == "The retained canonical mechanics."
    assert action["mechanics_source"] == {"record_id": "talent.rich", "typed_row_sha256": sha256_json(synthetic_mechanics["talent.rich"])}


def test_fully_labelled_same_id_prose_outside_typed_lock_cannot_execute() -> None:
    provenance = {
        "typed_choice_snapshot": {
            "display_rows": [
                {
                    "canonical_talent_id": "talent.test",
                    "owning_canonical_sphere_id": "sphere.test",
                    "full_description": _complete_description(),
                }
            ],
            "typed_locks": [
                {"value": {"unrelated_display_copy": {"canonical_talent_id": "talent.test", "full_description": _complete_description()}}},
            ]
        }
    }
    documents = produce_action_documents([_card(_complete_description())], projection_provenance=provenance)

    assert documents["Complete_Action_Surface.json"]["actions"] == []
    [candidate] = documents["Action_Authoring_Candidates.json"]["candidates"]
    assert "unambiguous_locked_mechanics_source" in candidate["missing_fields"]
    assert candidate["mechanics_source"] is None


def test_ambiguous_rows_inside_typed_lock_fail_closed() -> None:
    provenance = {
        "typed_choice_snapshot": {
            "typed_locks": [
                {
                    "value": {
                        "talent_dispositions": [
                            {
                                "canonical_talent_id": "talent.test",
                                "owning_canonical_sphere_id": "sphere.test",
                                "full_description": _complete_description(),
                            },
                            {
                                "canonical_talent_id": "talent.test",
                                "owning_canonical_sphere_id": "sphere.other",
                                "full_description": _complete_description() + "\nDifferent.",
                            },
                        ]
                    }
                }
            ]
        }
    }
    documents = produce_action_documents([_card("Action Type: Action")], projection_provenance=provenance)

    assert documents["Complete_Action_Surface.json"]["execution_authority"] is False
    assert any(
        row["status"] == "NON_EXECUTABLE_AMBIGUOUS_SOURCE"
        for row in documents["Complete_Action_Surface.json"]["unresolved"]
    )


def test_talent_without_typed_row_is_unresolved_and_other_untyped_records_are_left_out() -> None:
    # Why: a Talent with no typed row must hold the surface at PARTIAL in both id styles, with a
    # recorded reason, while an untyped record of another kind is not made an action by its text.
    def card(record_id: str, name: str) -> dict:
        return {
            "record_id": record_id,
            "display_name": name,
            "full_description": "Action Type: Action",
            "source_packet_ids": ["packet.test"],
        }

    untyped = {"TAL_COMMAND4_NO_TYPED_ROW", "tianxia.talent.command4.no_typed_row"}
    documents = produce_action_documents(
        [
            *(card(record_id, "Unwritten Talent") for record_id in sorted(untyped)),
            card("tianxia.sphere.command4_no_typed_row", "Unwritten Aspect"),
        ]
    )
    surface = documents["Complete_Action_Surface.json"]

    assert surface["status"] == "ACTION_SURFACE_PARTIAL"
    assert surface["actions"] == []
    assert {row["record_id"] for row in documents["Action_Authoring_Candidates.json"]["candidates"]} == untyped
    assert {row["record_id"] for row in surface["unresolved"]} == untyped
    for row in surface["unresolved"]:
        assert row["diagnostics"] == [{"code": "LOCKED_MECHANICS_SOURCE_NOT_FOUND"}]
        assert {"action_type", "bucket", "timing"} <= set(row["missing_fields"])


def test_command5_prefers_post_workspace_surface_and_preserves_legacy_fallback(tmp_path: Path) -> None:
    display = [{"record_id": "display.only", "display_only_not_execution_authority": True}]
    legacy = CharacterGMCommand5Profile._action_surface(tmp_path, display)
    assert legacy["status"] == "LEGACY_DISPLAY_ONLY_FALLBACK"
    assert legacy["actions"] == display
    assert legacy["execution_authority"] is False

    command4 = tmp_path / "Command_4"
    command4.mkdir()
    typed = {
        "schema_version": "TianxiaFoundry.Command4CompleteActionSurface.v1",
        "status": "ACTION_SURFACE_READY",
        "actions": [{"action_id": "action.1"}],
        "execution_authority": True,
        "global_combat_readiness": False,
        "unresolved": [],
    }
    (command4 / "Complete_Action_Surface.json").write_text(json.dumps(typed), encoding="utf-8")
    assert CharacterGMCommand5Profile._action_surface(tmp_path, display) == typed


def test_command5_rejects_malformed_post_workspace_surface(tmp_path: Path) -> None:
    command4 = tmp_path / "Command_4"
    command4.mkdir()
    (command4 / "Complete_Action_Surface.json").write_text("{}", encoding="utf-8")
    with pytest.raises(FoundryError) as exc_info:
        CharacterGMCommand5Profile._action_surface(tmp_path, [])
    assert exc_info.value.code == "CHARACTER_GM_ACTION_SURFACE_INVALID"
