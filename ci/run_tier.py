from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Iterator, Sequence

from common import (
    APP_ROOT,
    BASELINE_PATH,
    CLASSIFICATIONS,
    REPOSITORY_ROOT,
    StageRecorder,
    read_json,
    run_logged_command,
    runtime_versions,
    sha256_file,
    utc_now,
    write_json,
)


@dataclass(frozen=True)
class CommandStage:
    name: str
    command: Sequence[str]
    timeout_seconds: int


def normalized_path(path: Path) -> Path:
    return path.expanduser().resolve()


def paths_overlap(first: Path, second: Path) -> bool:
    return first == second or first in second.parents or second in first.parents


def validate_work_root(output: Path, work_root: Path) -> Path:
    evidence_root = normalized_path(output)
    candidate = normalized_path(work_root)
    if paths_overlap(evidence_root, candidate):
        raise ValueError(
            "CI pytest work root must be separate from evidence output: "
            f"output={evidence_root}, work_root={candidate}"
        )
    return candidate


@contextlib.contextmanager
def pytest_work_session(output: Path, work_root: Path | None, tier: str) -> Iterator[Path]:
    """Yield a dedicated pytest basetemp without taking ownership of work_root."""

    if work_root is None:
        with TemporaryDirectory(prefix=f"tianxia-ci1-{tier}-") as default_root:
            with pytest_work_session(output, Path(default_root), tier) as basetemp:
                yield basetemp
        return

    root = validate_work_root(output, work_root)
    root.mkdir(parents=True, exist_ok=True)
    if not root.is_dir():
        raise NotADirectoryError(f"CI pytest work root is not a directory: {root}")
    with TemporaryDirectory(prefix=f"tianxia-ci1-{tier}-", dir=str(root)) as owned_root:
        yield Path(owned_root) / "pytest-tmp"


def fast_stages(output: Path, node: str) -> list[CommandStage]:
    run_a = output / "catalog" / "run-a"
    run_b = output / "catalog" / "run-b"
    for target in (run_a, run_b):
        if target.exists():
            raise RuntimeError(f"CI output root must be clean: {target}")
    compiler = APP_ROOT / "catalog_authority" / "cat3" / "compiler.py"
    verifier = APP_ROOT / "catalog_authority" / "cat3" / "verify_determinism.py"
    return [
        CommandStage(
            "source_verification",
            [sys.executable, str(REPOSITORY_ROOT / "ci" / "verify_source.py"), "--output", str(output / "source-verification.json")],
            300,
        ),
        CommandStage(
            "javascript_syntax",
            [sys.executable, str(REPOSITORY_ROOT / "ci" / "check_javascript.py"), "--node", node, "--output", str(output / "javascript-syntax.json")],
            120,
        ),
        CommandStage(
            "json_schema_validation",
            [sys.executable, str(REPOSITORY_ROOT / "ci" / "validate_json_schemas.py"), "--output", str(output / "json-schema-validation.json")],
            300,
        ),
        CommandStage("catalog_compile_a", [sys.executable, str(compiler), "--source-root", str(APP_ROOT), "--output-root", str(run_a)], 600),
        CommandStage("catalog_compile_b", [sys.executable, str(compiler), "--source-root", str(APP_ROOT), "--output-root", str(run_b)], 600),
        CommandStage(
            "catalog_comparison",
            [
                sys.executable,
                str(verifier),
                "--source-root",
                str(APP_ROOT),
                "--run-a",
                str(run_a),
                "--run-b",
                str(run_b),
                "--report",
                str(output / "catalog-determinism.json"),
            ],
            300,
        ),
    ]


def catalog_commitment() -> str:
    """Validate CAT3's checked-in content digest and compiler receipt.

    Source verification binds these artifacts to HEAD; compile-twice comparison
    separately proves they are reproducible from the committed authority inputs.
    CAT3 hashes canonical UTF-8 JSON with the top-level commitment omitted.
    """
    generated = APP_ROOT / "catalog_authority" / "cat3" / "generated"
    registry = read_json(generated / "catalog_authority.v1.json")
    claimed = registry.pop("registry_commitment_sha256")
    payload = (json.dumps(registry, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")
    actual = hashlib.sha256(payload).hexdigest()
    compiler_run = read_json(generated / "compiler_run.json")
    if claimed != actual or compiler_run.get("registry_commitment_sha256") != actual:
        raise AssertionError("Checked-in CAT3 registry content/receipt commitment mismatch")
    return actual


def verify_catalog(output: Path, reference: str = "commit") -> None:
    if reference not in {"commit", "release"}:
        raise ValueError(f"Unknown catalog reference: {reference}")
    current = catalog_commitment()
    expected = current if reference == "commit" else read_json(BASELINE_PATH)["catalog"]["registry_commitment_sha256"]
    report = read_json(output / "catalog-determinism.json")
    actual = report.get("registry_commitment_sha256")
    registry_path = APP_ROOT / "catalog_authority" / "cat3" / "generated" / "catalog_authority.v1.json"
    if (
        report.get("result") != "PASS"
        or report.get("byte_identical_run_a_to_run_b") is not True
        or report.get("byte_identical_to_checked_in_generated_authority") is not True
        or report.get("files", {}).get("catalog_authority.v1.json") != sha256_file(registry_path)
        or actual != current
        or actual != expected
    ):
        raise AssertionError(
            f"Catalog commitment mismatch ({reference}): expected {expected}, actual {actual}"
        )
    write_json(
        output / "commitments.json",
        {
            "schema": "Tianxia.CI1P1.Commitments.v1",
            "source_tree_sha256": read_json(output / "source-verification.json")["source_tree_commitment_sha256"],
            "catalog_registry_sha256": actual,
            "catalog_reference": reference,
            "determinism_report": "catalog-determinism.json",
        },
    )


def classify_failure(stage: str, exit_code: int) -> str:
    if exit_code in (126, 127):
        return "HARNESS_FAILURE"
    if exit_code in (-9, -15, 124, 137):
        return "INFRASTRUCTURE_BLOCKER"
    return "PRODUCT_FAILURE"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("tier", choices=("fast",))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--work-root",
        type=Path,
        help="External root for ephemeral pytest working data; a unique tier child is created and removed safely.",
    )
    parser.add_argument("--node", default=shutil.which("node") or "node")
    parser.add_argument("--seed-timings", type=Path)
    parser.add_argument("--catalog-reference", choices=("commit", "release"), default="commit",
                        help="Fast catalog gate: current committed artifacts, or the frozen publication pin.")
    args = parser.parse_args()
    output = normalized_path(args.output)
    if args.work_root is not None:
        validate_work_root(output, args.work_root)
    output.mkdir(parents=True, exist_ok=True)
    (output / "logs").mkdir(exist_ok=True)
    (output / "junit").mkdir(exist_ok=True)
    os.environ.setdefault("PYTHONUTF8", "1")
    environment = os.environ.copy()
    environment["PYTHONPATH"] = str(APP_ROOT)
    environment["TIANXIA_VERIFIED_NODE"] = args.node
    recorder = StageRecorder(output / "stage-timings.json", seed_ndjson=args.seed_timings)
    classification = "PASS"
    failed_stage = None
    failed_command = None
    failed_exit_code = None
    with pytest_work_session(output, args.work_root, args.tier) as basetemp:
        # Bytecode is disposable work, not evidence. Keep it in this session's
        # owned root so success and failure both clean it without touching any
        # sibling work or weakening the artifact upload size limit.
        environment["PYTHONPYCACHEPREFIX"] = str(basetemp.parent / "pycache")
        stages = fast_stages(output, args.node)
        for spec in stages:
            exit_code = run_logged_command(
                recorder=recorder,
                stage=spec.name,
                command=spec.command,
                cwd=APP_ROOT if spec.name not in {"source_verification", "javascript_syntax", "json_schema_validation"} else REPOSITORY_ROOT,
                log_path=output / "logs" / f"{spec.name}.log",
                env=environment,
                timeout_seconds=spec.timeout_seconds,
            )
            if exit_code:
                classification = classify_failure(spec.name, exit_code)
                failed_stage = spec.name
                failed_command = list(spec.command)
                failed_exit_code = exit_code
                break
            if spec.name == "catalog_comparison":
                try:
                    with recorder.measure("registry_commitment", f"verify {args.catalog_reference} CAT3 registry content commitment"):
                        verify_catalog(output, args.catalog_reference)
                except Exception as exc:
                    classification = "PRODUCT_FAILURE"
                    failed_stage = "registry_commitment"
                    failed_command = ["verify_catalog"]
                    failed_exit_code = 1
                    (output / "logs" / "registry_commitment.log").write_text(str(exc) + "\n", encoding="utf-8")
                    break
    classification_report = {
        "schema": "Tianxia.CI1P1.FailureClassification.v1",
        "tier": args.tier,
        "classified_at_utc": utc_now(),
        "classification": classification,
        "failing_stage": failed_stage,
        "command": failed_command,
        "exit_code": failed_exit_code,
        "runner_os": os.environ.get("RUNNER_OS") or sys.platform,
        "product_assertion_reached": classification == "PRODUCT_FAILURE",
    }
    write_json(output / "classification.json", classification_report)
    write_json(output / "runtime-versions.json", runtime_versions(args.node))
    write_json(
        output / "summary.json",
        {
            "schema": "Tianxia.CI1P1.WorkflowSummary.v1",
            "tier": args.tier,
            "status": classification,
            "completed_at_utc": utc_now(),
            "classification": classification_report,
            "stage_timings": "stage-timings.json",
            "runtime_versions": "runtime-versions.json",
            "commitments": "commitments.json",
        },
    )
    print(json.dumps(classification_report, sort_keys=True))
    if classification not in CLASSIFICATIONS:
        raise AssertionError(classification)
    return 0 if classification == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
