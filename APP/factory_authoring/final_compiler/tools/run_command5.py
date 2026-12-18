#!/usr/bin/env python3
from __future__ import annotations
import argparse, json, subprocess, sys
from pathlib import Path

_TOOLS_DIR = Path(__file__).resolve().parent
_APP_ROOT = _TOOLS_DIR.parents[2]
_COMPILER = _TOOLS_DIR.parent / "compile_character_v2.py"
_SEALER = _TOOLS_DIR / "seal_character_zip.py"
_BIBLE_SECTIONS = _APP_ROOT / "combat" / "rules" / "bible_sections.json"


def invoke(cmd: list[str]) -> dict:
    cp = subprocess.run(cmd, capture_output=True, text=True)
    try:
        payload = json.loads(cp.stdout)
    except Exception:
        payload = {"verdict": "TOOL_OUTPUT_PARSE_ERROR", "stdout": cp.stdout, "stderr": cp.stderr, "returncode": cp.returncode}
    if cp.returncode:
        raise RuntimeError(json.dumps(payload, indent=2))
    return payload


def main() -> int:
    ap = argparse.ArgumentParser(description="Run deterministic Command 5 compilation and candidate sealing.")
    ap.add_argument("--workspace", type=Path, required=True)
    ap.add_argument("--candidate", type=Path, required=True)
    a = ap.parse_args()
    ws = a.workspace
    audit_dir = ws / "Command_5"
    audit_dir.mkdir(parents=True, exist_ok=True)
    try:
        compile_result = invoke([
            sys.executable,
            str(_COMPILER),
            "--ledger", str(ws / "Character_Master_Ledger.json"),
            "--rules-packets", str(ws / "Command_2" / "Rules_Selection_Packets.json"),
            "--bible-sections", str(_BIBLE_SECTIONS),
            "--output", str(ws / "Build"),
        ])
        seal_result = invoke([
            sys.executable,
            str(_SEALER),
            "--build", str(ws / "Build"),
            "--output", str(a.candidate),
            "--classification", "COMMAND_5_GM_SCREEN_CANDIDATE_READY",
        ])
        result = {"verdict": "PASS_COMMAND_5_CONTROLLER", "compile": compile_result, "seal": seal_result}
        (audit_dir / "Static_Contract_Audit.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        (audit_dir / "Command_5_Audit.md").write_text(
            f"# Command 5 Audit\n\n"
            f"- Verdict: `{result['verdict']}`\n"
            f"- Candidate: `{a.candidate}`\n"
            f"- Candidate SHA-256: `{seal_result.get('sha256')}`\n"
            f"- Compiled files: `{compile_result.get('files')}`\n"
            f"- Consumer: `HF05ZUI-R2K.3`\n\n"
            f"No derived Build file was manually edited.\n",
            encoding="utf-8",
        )
        print(json.dumps(result, indent=2))
        return 0
    except Exception as exc:
        result = {"verdict": "FAIL_COMMAND_5_CONTROLLER", "error": str(exc)}
        (audit_dir / "Static_Contract_Audit.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(result, indent=2))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
