"""Starting kit through Stage 2: constructed record and weapon coverage."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from character_creation.constructed_arts.records import (
    STARTING_KIT_PACK_ID,
    build_starting_kit_record,
    construct_starting_kit,
    validate_constructed_art_record,
)

ORPHAN = "tianxia.background.abandoned_orphan"
QI = "tianxia.path.qi_cultivation"


def _kit() -> dict:
    from weapon_requirements import owned_weapon_requirements
    return construct_starting_kit(
        background_id=ORPHAN, path_id=QI, path_option="option_a", picks={"path:1": 1}, seed="intent-hash",
        weapon_requirements=owned_weapon_requirements(aspects=["tianxia.aspect.barrage"]),
    )


@pytest.fixture
def sealed_kit() -> dict:
    kit = _kit()
    assert kit["resolution_version"] == 2
    assert kit["resolved"]["schema_version"] == "TianxiaFoundry.ResolvedStartingKit.v2"
    return kit


def test_kit_record_rederives_and_rejects_tampering(sealed_kit) -> None:
    record = build_starting_kit_record(sealed_kit)
    assert record["content_type"] == "item" and record["content_binding"]["pack_id"] == STARTING_KIT_PACK_ID
    assert record["compatibility"]["factory"]["stage2_authority"]["allowed_kinds"] == ["equipment_acquisition"]
    persisted = json.dumps(record, sort_keys=True)
    restored = json.loads(persisted)
    assert validate_constructed_art_record(restored, root_dir=Path(".")) == sealed_kit
    assert json.dumps(restored, sort_keys=True) == persisted


def test_existing_generated_character_weapon_gap_metric() -> None:
    # Catalog-only projection of the persisted Q59-CL5-P0-V1 generated build:
    # the same owned ability IDs, kit choices and baseline carried item IDs,
    # without the unrelated recipes and rule prose in the original archive.
    from character_creation.service import CharacterCreationExecutionService
    from factory_authoring.starting_kits import item_definition
    from weapon_requirements import item_fits_requirement

    fixture_path = Path(__file__).parents[1] / "tests/fixtures/starting_kit_catalog_case.json"
    fixture = json.loads(fixture_path.read_text(encoding="utf-8"))
    intent = fixture["canonical_selection_intent"]
    kit, _ = CharacterCreationExecutionService._starting_kit_construction(
        intent, fixture["intent_hash"], intent["target_cl"], run={"request": fixture["request"]},
    )
    needs = [need for need in kit.get("weapon_requirements", []) if "unarmed" not in need.get("kinds", ())]

    def missing(resolved):
        item_ids = [row["item_id"] for row in resolved["items"]]
        if resolved.get("treasure_weapon"):
            item_ids.append(resolved["treasure_weapon"]["chassis"]["item_id"])
        return int(any(not any(item_fits_requirement(item_definition(item_id), need)
                               for item_id in item_ids) for need in needs))

    assert needs, "The generated fixture must exercise at least one weapon requirement."
    assert missing(fixture["baseline_resolved"]) == 0  # main fixture: one character, zero gaps
    assert missing(kit["resolved"]) == 0       # candidate reconstruction: zero gaps

