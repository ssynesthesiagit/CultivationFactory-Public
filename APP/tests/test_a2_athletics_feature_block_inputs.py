"""Canonical inputs for Athletics movement consumer regressions.

The runtime loader discovers feature_blocks.d with a glob. Public CI's static
dependency export cannot infer that directory, so name the actual rule files
here and verify the rows they declare. No passive is synthesized by this test.

The companion compile check (the canonical movement passives compiling only
for their owners, with the one_breath/speed_boost numbers) is gone with
STRIPALL: those passive rows were emitted by the retired Athletics add-on's
compile hook (reference/addons/combat/ext/athletics.py), not by typed data,
so nothing compiles them any more. The JSON-input check below stays live.
"""
import json
from pathlib import Path

import pytest


APP = Path(__file__).resolve().parents[1]
# Keep literal paths: these are real inputs, including for the related table
# and roof-movement consumers, rather than optional fixture output files.
INPUTS = (
    ("combat/rules/feature_blocks.d/auto8-athletics.json", "athletics", {
        "tianxia.talent.athletics.one_breath_ten_thousand_steps_sovereign_burst": "one_breath",
        "tianxia.talent.athletics.speed_boost_focus": "speed_boost",
        "tianxia.talent.athletics.dizzying_tumble_sudden_flank_motion": "sudden_flank",
        "tianxia.talent.athletics.mighty_conditioning_strong_lungs_technique": "mighty_conditioning",
        "tianxia.talent.athletics.flash_step_motion": "flash_step",
    }),
    ("combat/rules/feature_blocks.d/walkable-roofs.json", "athletics", {
        "tianxia.talent.athletics.spider_s_touch_shark_swim_realm_evolution#spider_s_touch": "spider_touch",
    }),
    ("combat/rules/feature_blocks.d/athletics-second-pass.json", "athletics", {
        "tianxia.talent.athletics.wall_stunt_sure_grip_technique": "sure_grip",
    }),
)


@pytest.mark.parametrize("path,block,features", INPUTS)
def test_movement_consumers_retain_their_canonical_rule_inputs(path, block, features):
    document = json.loads((APP / path).read_text())
    for feature_id, kind in features.items():
        feature = document["features"][feature_id]
        assert feature["block"] == block
        rules = feature.get("rules", [feature])
        assert any(rule.get("kind") == kind for rule in rules)
