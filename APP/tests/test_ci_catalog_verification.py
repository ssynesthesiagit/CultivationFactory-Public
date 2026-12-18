from __future__ import annotations

import contextlib
import hashlib
import io
import json
import runpy
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "ci"))
import run_tier


class CatalogVerificationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.app = self.root / "APP"
        self.generated = self.app / "catalog_authority" / "cat3" / "generated"
        self.generated.mkdir(parents=True)
        self.output = self.root / "output"
        self.output.mkdir()
        self.baseline = self.root / "baseline.json"
        self.baseline.write_text(json.dumps({"catalog": {"registry_commitment_sha256": "old-release-pin"}}))
        patches = patch.multiple(run_tier, APP_ROOT=self.app, BASELINE_PATH=self.baseline)
        patches.start()
        self.addCleanup(patches.stop)
        (self.output / "source-verification.json").write_text(json.dumps({
            "source_tree_commitment_sha256": "current-commit-inventory",
        }))
        self.write_catalog("original")

    def write_catalog(self, name):
        registry = {"schema": "fixture", "talents": [{"display_name": name}]}
        payload = (json.dumps(registry, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode()
        self.digest = hashlib.sha256(payload).hexdigest()
        registry["registry_commitment_sha256"] = self.digest
        (self.generated / "catalog_authority.v1.json").write_text(json.dumps(registry))
        (self.generated / "compiler_run.json").write_text(json.dumps({"registry_commitment_sha256": self.digest}))
        self.report = {
            "result": "PASS", "registry_commitment_sha256": self.digest,
            "byte_identical_run_a_to_run_b": True,
            "byte_identical_to_checked_in_generated_authority": True,
            "files": {"catalog_authority.v1.json": hashlib.sha256(
                (self.generated / "catalog_authority.v1.json").read_bytes()).hexdigest()},
        }
        self.write_report()

    def write_report(self):
        (self.output / "catalog-determinism.json").write_text(json.dumps(self.report))

    def test_current_receipt_and_normal_catalog_updates_need_no_release_pin_edit(self):
        first = self.digest
        run_tier.verify_catalog(self.output)
        self.write_catalog("new authority")
        run_tier.verify_catalog(self.output)
        receipt = json.loads((self.output / "commitments.json").read_text())
        self.assertNotEqual(self.digest, first)
        self.assertEqual(receipt["catalog_registry_sha256"], self.digest)
        self.assertEqual(receipt["catalog_reference"], "commit")
        self.assertEqual(receipt["source_tree_sha256"], "current-commit-inventory")

    def test_repository_registry_and_compiler_receipt_have_valid_content_commitment(self):
        app = Path(__file__).resolve().parents[2] / "APP"
        with patch.object(run_tier, "APP_ROOT", app):
            actual = run_tier.catalog_commitment()
        registry = json.loads((app / "catalog_authority/cat3/generated/catalog_authority.v1.json").read_text())
        self.assertEqual(actual, registry["registry_commitment_sha256"])

    def test_release_pin_is_explicit_and_still_enforced(self):
        with self.assertRaises(AssertionError):
            run_tier.verify_catalog(self.output, "release")
        self.baseline.write_text(json.dumps({"catalog": {"registry_commitment_sha256": self.digest}}))
        run_tier.verify_catalog(self.output, "release")

    def test_report_claiming_pass_with_wrong_digest_is_rejected(self):
        self.report["registry_commitment_sha256"] = "wrong"
        self.write_report()
        with self.assertRaises(AssertionError):
            run_tier.verify_catalog(self.output)

    def test_registry_body_tampering_is_rejected(self):
        path = self.generated / "catalog_authority.v1.json"
        registry = json.loads(path.read_text())
        registry["talents"][0]["display_name"] = "tampered"
        path.write_text(json.dumps(registry))
        with self.assertRaises(AssertionError):
            run_tier.verify_catalog(self.output)

    def test_compiler_receipt_must_match_content_digest(self):
        (self.generated / "compiler_run.json").write_text(json.dumps({"registry_commitment_sha256": "wrong"}))
        with self.assertRaises(AssertionError):
            run_tier.verify_catalog(self.output)

    def test_determinism_and_checked_in_match_evidence_are_required(self):
        for field in ("result", "byte_identical_run_a_to_run_b",
                      "byte_identical_to_checked_in_generated_authority", "files"):
            with self.subTest(field=field):
                value = self.report.pop(field)
                self.write_report()
                with self.assertRaises(AssertionError):
                    run_tier.verify_catalog(self.output)
                self.report[field] = value

    def test_stale_comparison_artifact_hash_is_rejected(self):
        self.report["files"]["catalog_authority.v1.json"] = "wrong"
        self.write_report()
        with self.assertRaises(AssertionError):
            run_tier.verify_catalog(self.output)

    def test_comparison_still_rejects_nondeterminism_and_stale_generated_files(self):
        # Exercise the actual unchanged verifier, rather than mocking its report.
        verifier = Path(__file__).resolve().parents[2] / "APP/catalog_authority/cat3/verify_determinism.py"
        run_a, run_b = self.root / "run-a", self.root / "run-b"
        for target in (run_a, run_b):
            target.mkdir()
            for path in self.generated.iterdir():
                (target / path.name).write_bytes(path.read_bytes())
        command = [str(verifier), "--source-root", str(self.app), "--run-a", str(run_a),
                   "--run-b", str(run_b), "--report", str(self.output / "catalog-determinism.json")]
        with patch.object(sys, "argv", command), contextlib.redirect_stdout(io.StringIO()):
            runpy.run_path(str(verifier), run_name="__main__")
            run_tier.verify_catalog(self.output)
            (run_b / "extra.json").write_text("{}")
            with self.assertRaises(AssertionError):
                runpy.run_path(str(verifier), run_name="__main__")
            (run_a / "extra.json").write_text("{}")
            with self.assertRaises(AssertionError):
                runpy.run_path(str(verifier), run_name="__main__")


if __name__ == "__main__":
    unittest.main()
