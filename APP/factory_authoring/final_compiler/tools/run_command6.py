#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

SIM = "SIMULATED_CONSUMER_PASS_REAL_GMSCREEN_ACCEPTANCE_REQUIRED"

_TOOLS_DIR = Path(__file__).resolve().parent
_APP_ROOT = _TOOLS_DIR.parents[2]
_HARNESS = _APP_ROOT / "gm_export" / "exact_consumer_harness.py"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def invoke(cmd: list[str]) -> dict:
    cp = subprocess.run(cmd, capture_output=True, text=True)
    try:
        payload = json.loads(cp.stdout)
    except Exception:
        payload = {
            "verdict": "TOOL_OUTPUT_PARSE_ERROR",
            "stdout": cp.stdout,
            "stderr": cp.stderr,
            "returncode": cp.returncode,
        }
    if cp.returncode:
        raise RuntimeError(json.dumps(payload, indent=2))
    return payload


def copy_exact(source: Path, output: Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    if source.resolve() != output.resolve():
        shutil.copy2(source, output)
    if sha256(source) != sha256(output):
        raise RuntimeError("Command 6 output is not byte-for-byte identical to the tested candidate")


def main() -> int:
    ap = argparse.ArgumentParser(
        description=(
            "Exercise the exact candidate ZIP through the local consumer simulation. "
            "Command 6 never reseals or mutates the tested ZIP; release evidence is a hash-bound sidecar."
        )
    )
    ap.add_argument("--workspace", type=Path, required=True)
    ap.add_argument("--candidate", type=Path, required=True)
    ap.add_argument("--output", type=Path, required=True)
    ap.add_argument("--gm-screen", type=Path, required=True)
    a = ap.parse_args()

    ws = a.workspace
    gm = a.gm_screen
    audit = ws / "Command_6"
    audit.mkdir(parents=True, exist_ok=True)
    evidence = ws / "GM_Render_Evidence"
    evidence.mkdir(parents=True, exist_ok=True)

    try:
        if not a.candidate.is_file():
            raise RuntimeError(f"Candidate ZIP missing: {a.candidate}")
        candidate_hash = sha256(a.candidate)
        proof = invoke([
            sys.executable,
            str(_HARNESS),
            "--package", str(a.candidate),
            "--consumer-root", str(gm),
            "--output", str(evidence / "Exact_Bundled_GM_Source_Consumer_Report.json"),
        ])

        # The tested candidate is the released character artifact. Never add evidence to it
        # after hashing, because that would create a different untested ZIP.
        copy_exact(a.candidate, a.output)
        output_hash = sha256(a.output)
        if output_hash != candidate_hash:
            raise RuntimeError("Released output hash differs from tested candidate hash")

        attestation = {
            "schema": "HF05ZVK-R1F.Command6Attestation.v1",
            "verdict": "PASS_COMMAND_6_CONTROLLER",
            "evidence_class": "local_consumer_simulation",
            "classification": SIM,
            "candidate_zip": str(a.candidate),
            "released_zip": str(a.output),
            "candidate_sha256": candidate_hash,
            "released_sha256": output_hash,
            "byte_identical_candidate_release": True,
            "proof": proof,
            "evidence_boundary": (
                "Local Chromium ZIP-input simulation passed; real user-opened GM Screen acceptance remains required."
            ),
        }
        (audit / "Command_6_Audit.json").write_text(
            json.dumps(attestation, indent=2) + "\n", encoding="utf-8"
        )
        (audit / "Command_6_Audit.md").write_text(
            "# Command 6 Consumer Verification\n\n"
            f"- Verdict: `{attestation['verdict']}`\n"
            f"- Exact candidate SHA-256: `{candidate_hash}`\n"
            f"- Released ZIP is byte-identical: `true`\n"
            f"- Local ZIP-input simulation: `{proof.get('status')}`\n"
            f"- Save/reload preserved: `{proof.get('save_reload_semantic_equivalence')}`\n"
            f"- Required tabs: `{len(proof.get('tabs', []))}`\n"
            f"- Classification: `{SIM}`\n"
            f"- Evidence boundary: {attestation['evidence_boundary']}\n",
            encoding="utf-8",
        )
        print(json.dumps(attestation, indent=2))
        return 0
    except Exception as exc:
        result = {"verdict": "FAIL_COMMAND_6_CONTROLLER", "error": str(exc)}
        (audit / "Command_6_Audit.json").write_text(
            json.dumps(result, indent=2) + "\n", encoding="utf-8"
        )
        print(json.dumps(result, indent=2))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
