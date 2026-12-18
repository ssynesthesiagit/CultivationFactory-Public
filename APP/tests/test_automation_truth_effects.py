"""Static truth-classifier regressions; no character build, fight, or model call.

Rows cover both dispatch registries in executor order (BLOCKS, then EFFECTS,
then the dice seam): a registered kind must never be reported absent, and
registration alone must never earn SUPPORTED.
"""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

from tools import automation_truth_effects as fx
from tools.automation_truth_effects import analyze_effects


ROOT = Path(__file__).resolve().parents[2]
EXECUTOR_OK = "def block_damage(ctx, e):\n    pass\n\nBLOCKS = {\n    \"damage\": block_damage,\n}\n"
KINDS_OK = "def other(ctx, e):\n    pass\n\nEFFECTS = {\n    \"damage\": other,\n    \"held_at_distance\": other,\n}\n"


class EffectTruthTests(unittest.TestCase):
    def inspect(self, effects, **kwargs):
        return analyze_effects(effects, repo_root=ROOT, **kwargs)

    def synthetic_root(self, executor_src, kinds_src):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        for rel in fx._SOURCE_PATHS:
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("{}\n" if rel.endswith(".json") else "", encoding="utf-8")
        (root / fx._EXECUTOR).write_text(executor_src, encoding="utf-8")
        (root / fx._EFFECT_KINDS).write_text(kinds_src, encoding="utf-8")
        return root

    def record(self, result, kind):
        return next(row for row in result["records"] if row["kind"] == kind)

    def test_unknown_kind_is_not_execution_proof(self):
        result = self.inspect([{"type": "custom_heal", "flat": 3}])
        self.assertFalse(result["all_supported"])
        self.assertEqual(result["records"][0]["status"], "UNKNOWN")
        self.assertEqual(result["issues"][0]["code"], "unknown_kind")
        self.assertTrue(result["records"][0]["evidence"])
        self.assertEqual(result["records"][0]["registration"], "NOT FOUND")
        self.assertIsNone(result["records"][0]["registry"])

    def test_first_table_kind_is_audited_not_merely_registered(self):
        result = self.inspect([{"type": "damage", "flat": 3, "damage_types": ["fire"]}])
        record = result["records"][0]
        self.assertEqual(record["status"], "SUPPORTED")
        self.assertEqual(record["registration"], "REGISTERED")
        self.assertEqual(record["registry"], "typed_executor.BLOCKS")

    def test_domain_pressure_second_table_kinds_are_registered_unproved(self):
        # Domain Pressure (labelled FULL) resolves held_at_distance and
        # rider_choose_area_recipients only through effect_kinds.EFFECTS.
        authority = json.loads((ROOT / "APP/authority/Tianxia_Typed_Mechanics_Authority_R1.json").read_text(encoding="utf-8"))
        mechanic = authority["mechanics"]["tianxia.path.spirit_awakening.feature.domain_pressure"]
        result = self.inspect(mechanic["effects"], mechanic=mechanic)
        top = self.record(result, "rider_choose_area_recipients")
        self.assertEqual(top["status"], "UNKNOWN")
        self.assertEqual(top["registration"], "REGISTERED-UNPROVED")
        self.assertEqual(top["registry"], "effect_kinds.EFFECTS")
        self.assertIn("effect_kinds.py", top["evidence"][0])
        held = self.record(result, "held_at_distance")
        self.assertEqual(held["status"], "UNKNOWN")
        self.assertEqual(held["registration"], "REGISTERED-UNPROVED")
        codes = {issue["code"] for issue in result["issues"]}
        self.assertIn("registered_unproved", codes)
        self.assertNotEqual(result["records"][0]["status"], "SUPPORTED")

    def test_dash_or_disengage_is_not_found_in_either_table(self):
        # Negative control: Stomping Step's kind is in neither registry, so it
        # stays NOT FOUND even though the second table is now read.
        result = self.inspect([{"type": "dash_or_disengage", "evidence": "Take either the Dash action or Disengage action."}])
        record = result["records"][0]
        self.assertEqual(record["status"], "UNKNOWN")
        self.assertEqual(record["registration"], "NOT FOUND")
        self.assertEqual(result["issues"][0]["code"], "unknown_kind")

    def test_deferred_dice_delivery_and_explicit_rider_rows(self):
        cases = [
            ("deferred", [{"type": "damage", "flat": 3, "damage_types": ["fire"], "deferred": True}],
             "UNKNOWN", "deferred_route_unproven", "REGISTERED"),
            ("dice delivery", [{"type": "custom_kind", "dice_delivery": "damage"}],
             "UNKNOWN", "dice_delivery_unproved", "REGISTERED-UNPROVED"),
            ("dice delivery value the seam does not resolve", [{"type": "custom_kind", "dice_delivery": "nope"}],
             "UNKNOWN", "unknown_kind", "NOT FOUND"),
            ("explicit rider", [{"type": "rider"}],
             "MANUAL", "explicit_rider", "NOT FOUND"),
        ]
        for label, effects, status, code, registration in cases:
            with self.subTest(row=label):
                result = self.inspect(effects)
                record = result["records"][0]
                self.assertEqual(record["status"], status)
                self.assertEqual(record["registration"], registration)
                self.assertEqual(result["issues"][0]["code"], code)
                self.assertFalse(result["all_supported"])

    def test_duplicate_key_resolves_to_the_first_table(self):
        root = self.synthetic_root(EXECUTOR_OK, KINDS_OK)
        result = analyze_effects([{"type": "damage", "flat": 3, "damage_types": ["fire"]}], repo_root=root)
        record = result["records"][0]
        self.assertEqual(record["status"], "SUPPORTED")
        self.assertEqual(record["registry"], "typed_executor.BLOCKS")
        self.assertTrue(record["evidence"][0].startswith(fx._EXECUTOR))

    def test_unreadable_registry_is_unreadable_not_not_found(self):
        root = self.synthetic_root(EXECUTOR_OK, "EFFECTS = {\n")
        held = analyze_effects([{"type": "held_at_distance"}], repo_root=root)
        self.assertEqual(held["records"][0]["status"], "UNKNOWN")
        self.assertEqual(held["records"][0]["registration"], "UNREADABLE")
        self.assertEqual(held["issues"][0]["code"], "registry_unreadable")
        # First-match independence: a BLOCKS kind still resolves without EFFECTS.
        damage = analyze_effects([{"type": "damage", "flat": 3, "damage_types": ["fire"]}], repo_root=root)
        self.assertEqual(damage["records"][0]["status"], "SUPPORTED")
        root = self.synthetic_root("BLOCKS = {\n", KINDS_OK)
        broken = analyze_effects([{"type": "damage", "flat": 3, "damage_types": ["fire"]}], repo_root=root)
        self.assertEqual(broken["records"][0]["status"], "UNKNOWN")
        self.assertEqual(broken["records"][0]["registration"], "UNREADABLE")
        self.assertEqual(broken["issues"][0]["code"], "registry_unreadable")

    def test_same_size_same_mtime_handler_edit_invalidates_cached_proof(self):
        # The reviewed-hash pins are gone (f16cf07055): a handler-body edit no
        # longer invalidates proof. What the structural audit reads is the
        # BLOCKS binding, and the cache is keyed by exact bytes
        # (automation_truth_effects._source_index), so a same-size,
        # same-mtime binding edit must still be re-read, not served stale.
        root = self.synthetic_root(EXECUTOR_OK, KINDS_OK)
        effect = [{"type": "damage", "flat": 3, "damage_types": ["fire"]}]
        self.assertTrue(analyze_effects(effect, repo_root=root)["all_supported"])
        path = root / fx._EXECUTOR
        before = path.stat()
        original = path.read_text(encoding="utf-8")
        changed = original.replace("block_damage,", "block_damagx,", 1)
        self.assertEqual(len(original), len(changed))
        self.assertNotEqual(original, changed)
        path.write_text(changed, encoding="utf-8")
        os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
        self.assertEqual(path.stat().st_size, before.st_size)
        self.assertEqual(path.stat().st_mtime_ns, before.st_mtime_ns)
        result = analyze_effects(effect, repo_root=root)
        self.assertFalse(result["all_supported"])
        self.assertEqual(result["supported_count"], 0)
        self.assertEqual(result["records"][0]["status"], "UNKNOWN")
        self.assertEqual(result["issues"][0]["code"], "handler_binding_changed")
