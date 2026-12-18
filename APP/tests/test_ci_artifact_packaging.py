from __future__ import annotations

import argparse
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch


REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
CI_ROOT = REPOSITORY_ROOT / "ci"
sys.path.insert(0, str(CI_ROOT))

import finalize_artifacts
import record_timing
import run_tier
from common import read_json, sha256_file


class ArtifactPackagingTests(unittest.TestCase):
    def test_tier_bytecode_is_disposable_and_both_workflow_finalizers_pass(self):
        # Exercise the real runner, subprocess bytecode compilation, timing
        # recorder and finalizer. Only stage selection and runtime metadata are
        # replaced; no product tests, browsers or model endpoints are called.
        for tier in ("fast",):
            for fails in (False, True):
                with self.subTest(tier=tier, fails=fails), TemporaryDirectory() as temporary:
                    root = Path(temporary)
                    output = root / "evidence"
                    work = root / "work"
                    work.mkdir()
                    marker = work / "other-session.txt"
                    marker.write_text("preserve")
                    source = root / "source.py"
                    source.write_text("value = " + repr("x" * 128_000) + "\n")
                    commands = [run_tier.CommandStage(
                        "source_verification",
                        [sys.executable, "-m", "compileall", "-q", str(source)],
                        30,
                    )]
                    if fails:
                        commands.append(run_tier.CommandStage(
                            "catalog_compile_a", [sys.executable, "-c", "raise SystemExit(1)"], 30,
                        ))

                    # Snapshot cache location while the owned session exists.
                    observed = []
                    real_run = run_tier.run_logged_command

                    def run_and_observe(**kwargs):
                        result = real_run(**kwargs)
                        cache = Path(kwargs["env"]["PYTHONPYCACHEPREFIX"])
                        observed.append(cache)
                        self.assertTrue(cache.is_dir())
                        self.assertGreater(sum(p.stat().st_size for p in cache.rglob("*.pyc")), 128_000)
                        return result

                    argv = ["run_tier.py", tier, "--output", str(output), "--work-root", str(work)]
                    with patch.object(sys, "argv", argv), \
                            patch.object(run_tier, "APP_ROOT", root), \
                            patch.object(run_tier, "fast_stages", return_value=commands), \
                            patch.object(run_tier, "run_logged_command", side_effect=run_and_observe), \
                            patch.object(run_tier, "runtime_versions", return_value={}), \
                            patch.object(run_tier, "read_json", return_value={
                                "catalog": {"registry_commitment_sha256": "fixture"},
                                "source_tree_commitment_sha256": "fixture",
                            }):
                        self.assertEqual(run_tier.main(), int(fails))

                    self.assertFalse((output / "pycache").exists())
                    for cache in observed:
                        self.assertIn(work, cache.parents)
                        self.assertNotIn(output, cache.parents)
                        self.assertFalse(cache.parent.exists())
                    self.assertEqual(list(work.iterdir()), [marker])
                    log = output / "logs" / "source_verification.log"
                    log_hash = sha256_file(log)

                    # A small test budget detects accidental bytecode uploads
                    # without producing hundreds of MiB of disposable fixtures.
                    finalize_argv = ["finalize_artifacts.py", "--tier", tier, "--output", str(output)]
                    with patch.object(sys, "argv", finalize_argv), \
                            patch.object(finalize_artifacts, "MAX_TOTAL_BYTES", 32_000):
                        self.assertEqual(finalize_artifacts.main(), 0)
                        state = root / "upload.json"
                        self.assertEqual(record_timing.begin(argparse.Namespace(
                            state=state, stage="artifact_upload", command="fixture upload",
                        )), 0)
                        self.assertEqual(record_timing.finish(argparse.Namespace(
                            state=state, output=output / "stage-timings.json", status="PASS", exit_code=0,
                        )), 0)
                        self.assertEqual(finalize_artifacts.main(), 0)
                    index = read_json(output / "artifact-index.json")
                    self.assertTrue(index["bounded"])
                    self.assertEqual(index["classification"], "PRODUCT_FAILURE" if fails else "PASS")
                    self.assertEqual(sha256_file(log), log_hash)
                    self.assertIn("artifact_upload", [r["stage"] for r in read_json(output / "stage-timings.json")["stages"]])
                    for row in index["records"]:
                        self.assertEqual(row["sha256"], sha256_file(output / row["path"]))
                    self.assertEqual(index["total_uploaded_bytes"], sum(
                        p.stat().st_size for p in output.rglob("*") if p.is_file()
                    ))

    def test_oversized_durable_evidence_still_fails(self):
        with TemporaryDirectory() as temporary:
            output = Path(temporary)
            (output / "durable.log").write_bytes(b"x" * 4096)
            with patch.object(sys, "argv", ["finalize_artifacts.py", "--tier", "fast", "--output", str(output)]), \
                    patch.object(finalize_artifacts, "runtime_versions", return_value={}), \
                    patch.object(finalize_artifacts, "MAX_FILE_BYTES", 1024), \
                    patch.object(finalize_artifacts, "MAX_TOTAL_BYTES", 4096):
                self.assertEqual(finalize_artifacts.main(), 1)
            index = read_json(output / "artifact-index.json")
            self.assertFalse(index["bounded"])
            self.assertIn({"path": "durable.log", "bytes": 4096}, index["oversized"])
            self.assertTrue((output / "durable.log").is_file())


if __name__ == "__main__":
    unittest.main()
