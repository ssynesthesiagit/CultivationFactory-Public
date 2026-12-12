"""Static truth-classifier regressions; no character build, fight, or model call.

Only the unknown-kind test survives here: it is the one main rewrote when
plugin scanning left the automation-truth tools (SDCUT2RB3 merge).
"""
from __future__ import annotations

import unittest
from pathlib import Path

from tools.automation_truth_effects import analyze_effects


ROOT = Path(__file__).resolve().parents[2]


class EffectTruthTests(unittest.TestCase):
    def inspect(self, effects, **kwargs):
        return analyze_effects(effects, repo_root=ROOT, **kwargs)

    def test_unknown_kind_is_not_execution_proof(self):
        result = self.inspect([{"type": "custom_heal", "flat": 3}])
        self.assertFalse(result["all_supported"])
        self.assertEqual(result["records"][0]["status"], "UNKNOWN")
        self.assertEqual(result["issues"][0]["code"], "unknown_kind")
        self.assertTrue(result["records"][0]["evidence"])
