"""Bounded source proofs for supported plug-in components.

Only a block whose implementing module is engine source inside APP can be
proved. STRIP0A moved the Lightning Grounding and Daemonic Demon Bone
Regeneration add-ons to reference/addons/, which no APP code may load
(tests/test_reference_not_imported.py), so those two blocks now fail closed.
"""

from __future__ import annotations

import ast
import copy
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from tools.automation_truth_plugin_proofs import (
    _COMMON,
    _COMMON_REFERENCES,
    _FAMILY_FILES,
    _FAMILY_REFERENCES,
    verified_components,
)


ROOT = Path(__file__).resolve().parents[2]


def source_reference(relative, name):
    """Independently require the evidence to point at its named handler."""
    node = next(node for node in ast.parse((ROOT / relative).read_text()).body
                if isinstance(node, ast.FunctionDef) and node.name == name)
    return f"{relative}:{node.lineno}"


def defined_functions(relative):
    with open(ROOT / relative, "rb") as handle:
        tree = ast.parse(handle.read())
    return {node.name: node.lineno for node in tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}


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

    def test_every_cited_source_and_symbol_exists(self):
        """The proof may only cite engine code that is here.

        On the pre-fix tree (main, 29c2f27dc4) this same walk fails at the hook
        lookup: _COMMON cited APP/combat/ext/__init__.py and the proof asked it for
        hook, run and run_strict, which HOOKCUT5A deleted. The failure names
        path:symbol there, so the stale citation is the assertion, not a KeyError
        raised later inside the audit.
        """
        for relative in (*_COMMON, *(path for paths in _FAMILY_FILES.values() for path in paths)):
            with self.subTest(source=relative):
                self.assertTrue((ROOT / relative).is_file(), f"{relative}: cited source is missing")
        groups = [*_COMMON_REFERENCES.items(),
                  *(item for family in _FAMILY_REFERENCES.values() for item in family.items())]
        self.assertTrue(groups)
        for relative, symbols in groups:
            with self.subTest(source=relative):
                defined = defined_functions(relative)
                for symbol in symbols:
                    self.assertIn(symbol, defined, f"{relative}: {symbol} is not defined at module level")
        # Nothing may cite the reference tree: APP does not load it, so a proof
        # pointing there would describe code the shipped engine never runs.
        cited = [*_COMMON, *(path for paths in _FAMILY_FILES.values() for path in paths),
                 *(path for path, _ in groups)]
        for relative in cited:
            self.assertFalse(relative.startswith("reference/"), f"{relative}: reference-only code is not automated")

    def test_reference_only_block_has_no_family_and_no_proof(self):
        # The feature spec for this record still says "grounding_breath", but the
        # module that ran it moved to reference/addons. A spec is not a proof.
        key = "TAL_LIGHTNING_GROUNDING_BREATH"
        self.assertEqual(self.features[key]["block"], "grounding_breath")
        self.assertNotIn("grounding_breath", _FAMILY_FILES)
        self.assertNotIn("ironroot_demon_bone_regen", _FAMILY_FILES)
        self.assertEqual(verified_components(key, self.mechanics[key], self.features[key], ROOT), [])
    def test_moved_addon_families_earn_no_component_proof(self):
        # Their feature rows still declare the blocks, but the consumers now live
        # in reference/addons (STRIP0A) and APP may not load them, so a proof
        # would name source the engine cannot run.
        for key in ("TAL_LIGHTNING_GROUNDING_BREATH", "TAL_DAEMONIC_CULTIVATION_DEMON_BONE_REGENERATION"):
            with self.subTest(mechanic=key):
                self.assertNotIn(self.features[key]["block"], _FAMILY_FILES)
                self.assertEqual(verified_components(key, self.mechanics[key], self.features[key], ROOT), [])
        self.assertEqual(self.mechanics["TAL_LIGHTNING_GROUNDING_BREATH"]["effects"], [])
        self.assertEqual(self.mechanics["TAL_LIGHTNING_GROUNDING_BREATH"]["coverage"], "CORE_WITH_RIDERS")
        self.assertTrue(self.mechanics["TAL_LIGHTNING_GROUNDING_BREATH"]["riders"])
        self.assertFalse((ROOT / "APP/combat/ext/lightning_grounding.py").exists())
        self.assertFalse((ROOT / "APP/combat/ext/ironroot_daemonic.py").exists())

    def test_real_object_damage_adds_component_to_nonfull_record(self):
        key = "STARS_TAL_FALLING_STAR"
        self.assertNotEqual(self.mechanics[key]["coverage"], "FULL")
        result = verified_components(key, self.mechanics[key], self.features[key], ROOT)
        self.assertEqual(result[0]["block"], "object_damage")
        self.assertEqual(result[0]["status"], "VERIFIED_COMPONENT")
        self.assertIn(source_reference("APP/combat/ext/objects.py", "technique_used"), result[0]["evidence"])

    def test_evidence_names_the_typed_dispatch_boundary(self):
        # The deleted hook framework's role is now played by one typed boundary:
        # typed_reactions.dispatch selects the handler and typed_executor.run_effects
        # runs the compiled rows. Both are cited by name, not by copied line numbers.
        key = "RADIANCE_TAL_HEAVEN_OPENING_JUDGMENT"
        result = verified_components(key, self.mechanics[key], self.features[key], ROOT)
        self.assertIn(source_reference("APP/combat/typed_reactions.py", "dispatch"), result[0]["evidence"])
        self.assertIn(source_reference("APP/combat/typed_executor.py", "run_effects"), result[0]["evidence"])
    def test_real_object_damage_evidence_names_live_handlers_only(self):
        key = "STARS_TAL_FALLING_STAR"
        result = verified_components(key, self.mechanics[key], self.features[key], ROOT)
        self.assertEqual(result[0]["status"], "VERIFIED_COMPONENT")
        evidence = set(result[0]["evidence"])
        self.assertIn(source_reference("APP/combat/typed_reactions.py", "compile_blocks"), evidence)
        self.assertIn(source_reference("APP/combat/typed_reactions.py", "dispatch"), evidence)
        self.assertTrue(result[0]["limitations"])
        # HOOKCUT5A deleted the hook framework; nothing may cite its loader again.
        self.assertFalse([reference for reference in evidence if reference.startswith("APP/combat/ext/__init__.py")])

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

    def test_missing_source_raises_like_a_missing_symbol(self):
        # One code path: a cited file that is gone raises, exactly as a cited
        # symbol that is gone raises. A silent empty proof hides the loss.
        key = "STARS_TAL_FALLING_STAR"
        root = self.fixture(key)
        self.assertTrue(verified_components(key, self.mechanics[key], self.features[key], root))
        (root / "APP/combat/effect_harm.py").unlink()
        with self.assertRaises(FileNotFoundError):
            verified_components(key, self.mechanics[key], self.features[key], root)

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
