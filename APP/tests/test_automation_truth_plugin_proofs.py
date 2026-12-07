"""Bounded source proofs for supported plug-in components."""

from __future__ import annotations

import ast
import copy
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from tools.automation_truth_plugin_proofs import _COMMON, _FAMILY_FILES, verified_components


ROOT = Path(__file__).resolve().parents[2]


def source_reference(relative, name):
    """Independently require the evidence to point at its named handler."""
    node = next(node for node in ast.parse((ROOT / relative).read_text()).body
                if isinstance(node, ast.FunctionDef) and node.name == name)
    return f"{relative}:{node.lineno}"


class ReviewedPluginComponentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mechanics = json.loads((ROOT / "APP/authority/Tianxia_Typed_Mechanics_Authority_R1.json").read_text())["mechanics"]
        directory = ROOT / "APP/combat/rules"
        cls.features = {}
        for path in [directory / "feature_blocks.json", *sorted((directory / "feature_blocks.d").glob("*.json"))]:
            cls.features.update(json.loads(path.read_text()).get("features") or {})

    def fixture(self, mechanic_id):
        temp = tempfile.TemporaryDirectory(prefix="automation-component-test-", dir=ROOT)
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        feature = self.features[mechanic_id]
        for relative in (*_COMMON, *_FAMILY_FILES[feature["block"]]):
            target = root / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / relative, target)
        rules = root / "APP/combat/rules"
        (rules / "feature_blocks.d").mkdir(parents=True)
        (rules / "feature_blocks.json").write_text(json.dumps({"features": {mechanic_id: feature}}))
        return root

    def test_grounding_source_left_app_so_component_fails_closed(self):
        # The grounding plugin moved to reference/addons (STRIP0A). APP must not
        # load it, so the family has no source here and yields no component.
        key = "TAL_LIGHTNING_GROUNDING_BREATH"
        mechanic = self.mechanics[key]
        self.assertEqual(mechanic["effects"], [])
        self.assertEqual(mechanic["coverage"], "CORE_WITH_RIDERS")
        self.assertTrue(mechanic["riders"])
        self.assertFalse((ROOT / "APP/combat/ext/lightning_grounding.py").exists())
        self.assertEqual(verified_components(key, mechanic, self.features[key], ROOT), [])

    def test_real_object_damage_adds_component_to_nonfull_record(self):
        key = "STARS_TAL_FALLING_STAR"
        self.assertNotEqual(self.mechanics[key]["coverage"], "FULL")
        result = verified_components(key, self.mechanics[key], self.features[key], ROOT)
        self.assertEqual(result[0]["block"], "object_damage")
        self.assertEqual(result[0]["status"], "VERIFIED_COMPONENT")
        self.assertIn(source_reference("APP/combat/ext/objects.py", "technique_used"), result[0]["evidence"])

    def test_demon_bone_source_left_app_so_component_fails_closed(self):
        # ext/ironroot_daemonic.py also moved to reference/addons (STRIP0A).
        key = "TAL_DAEMONIC_CULTIVATION_DEMON_BONE_REGENERATION"
        self.assertFalse((ROOT / "APP/combat/ext/ironroot_daemonic.py").exists())
        self.assertEqual(verified_components(key, self.mechanics[key], self.features[key], ROOT), [])

    def test_stored_coverage_does_not_change_proof_or_fingerprint(self):
        key = "RADIANCE_TAL_HEAVEN_OPENING_JUDGMENT"
        mechanic = self.mechanics[key]
        expected = verified_components(key, mechanic, self.features[key], ROOT)
        self.assertTrue(expected)
        self.assertIn("mechanic_without_coverage_sha256", expected[0]["implementation_fingerprint"])
        for coverage in ("FULL", "CORE_WITH_RIDERS", "MANUAL", None):
            with self.subTest(coverage=coverage):
                changed = {**mechanic, "coverage": coverage}
                self.assertEqual(verified_components(key, changed, self.features[key], ROOT), expected)

    def test_unrelated_and_losing_feature_rows_do_not_receive_a_proof(self):
        # Use a family whose source is still in APP, so the losing-row check is
        # not satisfied trivially by a missing source file.
        key = "STARS_TAL_FALLING_STAR"
        self.assertEqual(verified_components(key, self.mechanics[key], {"block": "unrelated"}, ROOT), [])
        self.assertEqual(verified_components("UNRELATED_ID", self.mechanics[key], self.features[key], ROOT), [])
        root = self.fixture(key)
        (root / "APP/combat/rules/feature_blocks.d/zz_override.json").write_text(
            json.dumps({"features": {key: {"block": "already_applied"}}}))
        self.assertEqual(verified_components(key, self.mechanics[key], self.features[key], root), [])

    def test_missing_source_fails_closed(self):
        key = "STARS_TAL_FALLING_STAR"
        root = self.fixture(key)
        self.assertTrue(verified_components(key, self.mechanics[key], self.features[key], root))
        (root / "APP/combat/ext/objects.py").unlink()
        self.assertEqual(verified_components(key, self.mechanics[key], self.features[key], root), [])

    def test_unreviewed_spec_and_record_shapes_fail_closed(self):
        key = "STARS_TAL_FALLING_STAR"
        feature = copy.deepcopy(self.features[key])
        feature["needs_condition"] = "unreviewed"
        self.assertEqual(verified_components(key, self.mechanics[key], feature, ROOT), [])
        mechanic = copy.deepcopy(self.mechanics[key])
        mechanic["area"]["shape"] = "wall"
        self.assertEqual(verified_components(key, mechanic, self.features[key], ROOT), [])


if __name__ == "__main__":
    unittest.main()
