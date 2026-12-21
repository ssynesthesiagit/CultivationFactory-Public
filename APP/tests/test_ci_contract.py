from __future__ import annotations

import json
import re
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory


REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
CI_ROOT = REPOSITORY_ROOT / "ci"
sys.path.insert(0, str(CI_ROOT))

from common import APP_ROOT, CLASSIFICATIONS  # noqa: E402
from run_tier import (  # noqa: E402
    classify_failure,
    fast_stages,
    pytest_work_session,
    validate_work_root,
)
from validate_json_schemas import load_json  # noqa: E402
from verify_source import publication_source_files  # noqa: E402


class CIContractTests(unittest.TestCase):
    def test_source_verification_uses_publication_files_not_ignored_runtime_state(self) -> None:
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            app = root / "APP"
            app.mkdir()
            (root / ".gitignore").write_text("APP/private_runtime/\n", encoding="utf-8")
            tracked = app / "tracked.py"
            public_untracked = app / "new_public.py"
            ignored = app / "private_runtime" / "evidence.json"
            tracked.write_text("tracked = True\n", encoding="utf-8")
            public_untracked.write_text("new_public = True\n", encoding="utf-8")
            ignored.parent.mkdir()
            ignored.write_text('{"private":true}\n', encoding="utf-8")
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            subprocess.run(["git", "add", ".gitignore", "APP/tracked.py"], cwd=root, check=True)

            actual = publication_source_files(root, app)

            self.assertEqual(set(actual), {"tracked.py", "new_public.py"})
            self.assertNotIn("private_runtime/evidence.json", actual)

    def test_tier_failure_matrix_separates_product_harness_and_infrastructure(self) -> None:
        self.assertEqual(classify_failure("source_verification", 1), "PRODUCT_FAILURE")
        self.assertEqual(classify_failure("source_verification", 127), "HARNESS_FAILURE")
        self.assertEqual(classify_failure("source_verification", 124), "INFRASTRUCTURE_BLOCKER")
        self.assertEqual(classify_failure("source_verification", 126), "HARNESS_FAILURE")
        self.assertEqual(classify_failure("javascript_syntax", 137), "INFRASTRUCTURE_BLOCKER")

    def test_pytest_work_root_normalizes_paths_and_rejects_all_evidence_overlaps(self) -> None:
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            output = root / "evidence"
            output.mkdir()
            unsafe_roots = (
                output,
                output / "nested-work",
                root,
            )
            for unsafe in unsafe_roots:
                with self.assertRaises(ValueError):
                    validate_work_root(output, unsafe)
                with self.assertRaises(ValueError):
                    with pytest_work_session(output, unsafe, "fast"):
                        pass

            normalized = validate_work_root(output, root / "nested" / ".." / "work")
            self.assertEqual(normalized, (root / "work").resolve())

    def test_json_validator_preserves_accepted_windows_encodings(self) -> None:
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            for encoding in ("utf-8", "utf-8-sig", "utf-16", "utf-32"):
                path = root / f"record-{encoding}.json"
                path.write_text('{"status":"PASS"}', encoding=encoding)
                self.assertEqual(load_json(path), {"status": "PASS"}, encoding)

    def test_failure_classifications_are_exact(self) -> None:
        self.assertEqual(
            set(CLASSIFICATIONS),
            {"PASS", "PRODUCT_FAILURE", "HARNESS_FAILURE", "INFRASTRUCTURE_BLOCKER"},
        )

    def test_fast_workflow_has_required_triggers_and_no_schedule(self) -> None:
        text = (REPOSITORY_ROOT / ".github" / "workflows" / "ci-fast.yml").read_text(encoding="utf-8")
        self.assertIn("pull_request:", text)
        self.assertIn("push:", text)
        self.assertIn("workflow_dispatch:", text)
        self.assertNotIn("schedule:", text)

    def test_tier_workflows_bind_external_runner_temp_work_roots(self) -> None:
        for tier in ("fast",):
            text = (REPOSITORY_ROOT / ".github" / "workflows" / f"ci-{tier}.yml").read_text(encoding="utf-8")
            self.assertIn(f'--work-root "$RUNNER_TEMP/ci1-{tier}-work"', text, tier)

    def test_all_workflows_upload_bounded_artifacts(self) -> None:
        for name in ("ci-fast.yml",):
            text = (REPOSITORY_ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8")
            self.assertIn("actions/upload-artifact@ea165f8d65b6e75b540449e92b4886f43607fa02", text, name)
            self.assertIn("retention-days: 1", text, name)
            self.assertIn("ci/finalize_artifacts.py", text, name)
            self.assertIn("stage-timings.json", text, name)

    def test_tier_and_packaging_test_lists_name_existing_files(self) -> None:
        # A stage or packaging node naming a deleted test file makes pytest
        # exit 4 and stops the whole tier/build. Deleting or renaming a test
        # file must update these lists in the same change.
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            output = root / "evidence"
            listed = []
            for stages in (fast_stages(output, "node"),):
                for stage in stages:
                    listed.extend(arg for arg in stage.command if arg.startswith("tests/"))
            build_script = (
                APP_ROOT / "packaging" / "windows_portable" / "Build-WindowsPortable.ps1"
            ).read_text(encoding="utf-8")
            block = re.search(r"\$FocusedTestNodes = @\((.*?)\)\n", build_script, re.S)
            self.assertIsNotNone(block)
            listed.extend(re.findall(r'"(tests/[^"]+)"', block.group(1)))

            missing = sorted(
                {item.split("::")[0] for item in listed if not (APP_ROOT / item.split("::")[0]).is_file()}
            )
            self.assertEqual(missing, [])


if __name__ == "__main__":
    unittest.main()
