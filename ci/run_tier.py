from __future__ import annotations

import argparse
import contextlib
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
    CLASSIFICATIONS,
    REPOSITORY_ROOT,
    StageRecorder,
    run_logged_command,
    runtime_versions,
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
    ]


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
