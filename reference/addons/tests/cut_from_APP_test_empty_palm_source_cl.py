# Cut from APP/tests/test_empty_palm_source_cl.py by ENGINEIN1AF1: these tests use combat.ext modules archived to reference/addons/combat/ext. Not collected by APP.
"""Empty Palm compares and records owning-Path authority through table commits and reloads."""
from types import SimpleNamespace

import pytest

from combat.canonical import canonical_sha256
from combat.ext import end_effect
from combat.gate2_rolls import DeterministicRollAuthority
import test_mgr_empty_palm as P
from tests import worker2_support as W

WARD = "action:test.split_level_ward"


@pytest.mark.parametrize("operation,condition_id", [
    ("Empty the Meridian", P.palm.NO_REGAIN),
    ("Hollow the Weapon", P.palm.HOLLOWED_ITEM),
])
def test_conditions_record_owning_path_source_cl_through_commit_and_reload(
    split_acquired, tmp_path, monkeypatch, operation, condition_id
):
    from combat.ext import condition_authority

    original = DeterministicRollAuthority._die

    def ordinary_d20(roller, sides):
        if sides == 20:
            counter = roller.counter
            roller.counter += 1
            return 15, counter
        return original(roller, sides)

    monkeypatch.setattr(DeterministicRollAuthority, "_die", ordinary_d20)
    service, project = split_acquired

    def setup(bundles):
        for row in bundles:
            if row["actor_id"] != W.FOE:
                continue
            row["actor_template"].update(
                armor_class=1, maximum_hp=400, saving_throws={"CON": -50, "CHA": -50}
            )
            row.pop("bundle_sha256", None)
            row["bundle_sha256"] = canonical_sha256(row)

    combat, table, mid = W.fixture(
        tmp_path, [], cl=10, owner_bundle=split_bundle(service, project),
        foe_kit={"starting_kit": P._cultivated_kit()}, bundle_transform=setup,
        positions={W.OWNER: {"x": 3, "y": 6}, W.FOE: {"x": 4, "y": 6},
                   W.ALLY: {"x": 12, "y": 12}},
        seed="PALM-CONDITION-SPLIT-LEVEL",
    )
    before = W.reload(tmp_path, mid)
    numbers = P.palm_action(before, operation).parameters["typed"]["numbers"]
    assert numbers["cl"] == 10 and numbers["source_cl"] == 6
    W.settle(
        table, mid, W.candidate(combat, mid, "Empty Palm: " + operation, target=W.FOE).candidate_id,
        picks={P.DAMAGE_TYPE_PROMPT: ["FORCE"], P.POOL_PROMPT: ["resource:core.qi"],
               P.ITEM_PROMPT: [P._item_key("treasure_weapon")]},
    )
    engine = W.reload(tmp_path, mid)
    conditions = [condition for condition in engine.state.actors[W.FOE].conditions.values()
                  if condition.condition_id == condition_id]
    assert conditions
    assert all(condition.data["source_cl"] == 6 for condition in conditions)
    assert all(condition_authority.source_cl(engine, condition) == 6 for condition in conditions)
