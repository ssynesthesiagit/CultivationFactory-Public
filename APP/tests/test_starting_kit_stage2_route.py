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
