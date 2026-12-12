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
        "TAL_ATHLETICS_ONE_BREATH_TEN_THOUSAND_STEPS": "one_breath",
        "TAL_ATHLETICS_SPEED_BOOST": "speed_boost",
        "TAL_ATHLETICS_SUDDEN_FLANK": "sudden_flank",
        "TAL_ATHLETICS_MIGHTY_CONDITIONING": "mighty_conditioning",
        "TAL_ATHLETICS_FLASH_STEP": "flash_step",
    }),
    ("combat/rules/feature_blocks.d/walkable-roofs.json", "athletics", {
        "TAL_ATHLETICS_SPIDER_S_TOUCH": "spider_touch",
    }),
    ("combat/rules/feature_blocks.d/athletics-second-pass.json", "athletics", {
        "TAL_ATHLETICS_SURE_GRIP": "sure_grip",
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
