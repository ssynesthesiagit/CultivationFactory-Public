from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "ci"))
import verify_source


class SourceVerificationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.app = self.root / "APP"
        self.app.mkdir()
        self.file = self.app / "source.py"
        self.file.write_text("original = True\n", encoding="utf-8")
        (self.root / ".gitignore").write_text("APP/cache/\n", encoding="utf-8")
        self.git("init", "-q")
        self.git("config", "user.email", "test@example.invalid")
        self.git("config", "user.name", "CI test")
        self.git("config", "core.autocrlf", "false")
        self.git("add", ".")
        self.git("commit", "-qm", "fixture")
        baseline = self.root / "baseline.json"
        baseline.write_text(json.dumps({
            "catalog": {"registry_commitment_sha256": "independent-catalog-pin"},
        }))
        patches = patch.multiple(verify_source, REPOSITORY_ROOT=self.root, APP_ROOT=self.app,
                                 BASELINE_PATH=baseline)
        patches.start()
        self.addCleanup(patches.stop)
        # The helper defaults are bound at import time; use the fixture explicitly.
        original = verify_source.publication_source_files
        files_patch = patch.object(verify_source, "publication_source_files",
                                  side_effect=lambda: original(self.root, self.app))
        files_patch.start()
        self.addCleanup(files_patch.stop)

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.root, stderr=subprocess.STDOUT)

    def test_clean_commit_and_normal_development_need_no_inventory_update(self):
        first = verify_source.verify()
        self.assertEqual(first["status"], "PASS")
        self.file.write_text("changed = True\n")
        (self.app / "new.py").write_text("new = True\n")
        self.git("add", "APP")
        self.git("commit", "-qm", "normal development")
        second = verify_source.verify()
        self.assertEqual(second["status"], "PASS")
        self.assertNotEqual(first["reference_commit"], second["reference_commit"])
        self.assertNotEqual(first["source_tree_commitment_sha256"], second["source_tree_commitment_sha256"])

    def test_staged_tampering_cannot_change_expected_hashes(self):
        self.file.write_text("tampered = True\n")
        self.git("add", "APP")
        report = verify_source.verify()
        self.assertEqual(report["status"], "PRODUCT_FAILURE")
        self.assertFalse(report["checks"]["all_file_hashes"])
        self.assertEqual(report["hash_mismatches"][0]["path"], "source.py")

    def test_missing_and_extra_source_fail_but_ignored_cache_is_excluded(self):
        (self.app / "cache").mkdir()
        (self.app / "cache" / "runtime.json").write_text("{}")
        self.assertEqual(verify_source.verify()["status"], "PASS")
        (self.app / "extra.py").write_text("extra = True\n")
        self.file.unlink()
        report = verify_source.verify()
        self.assertEqual(report["status"], "PRODUCT_FAILURE")
        self.assertEqual(report["missing"], ["source.py"])
        self.assertEqual(report["extra"], ["extra.py"])


if __name__ == "__main__":
    unittest.main()
