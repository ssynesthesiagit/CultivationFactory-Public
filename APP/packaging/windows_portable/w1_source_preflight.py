from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

FOUNDATION_NAME = "Tianxia_Foundation_FactoryApp_Handoff_v1_0.zip"
FOUNDATION_SHA = "df80217c64c0808190c85531095e5e78aa96ff6808be369915f36fbb4189771c"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-root", required=True)
    parser.add_argument("--execution-root", required=True)
    parser.add_argument("--report", required=True)
    args = parser.parse_args()
    source = Path(args.source_root).resolve()
    execution = Path(args.execution_root).resolve()
    report = Path(args.report).resolve()
    if source == report or source in report.parents:
        raise RuntimeError("Verification report path resolves inside the sealed package root")

    inputs = execution / "Inputs"
    foundation = inputs / FOUNDATION_NAME
    wheelhouse = inputs / "PrivateRuntimeWheels"
    if not foundation.is_file() or sha256(foundation) != FOUNDATION_SHA:
        raise RuntimeError(f"missing or mismatched exact build input: {foundation.name}")
    if not wheelhouse.is_dir():
        raise RuntimeError("PrivateRuntimeWheels is missing")

    inventory_path = source / "packaging/windows_portable/R6_6_PRIVATE_RUNTIME_WHEEL_INVENTORY.json"
    inventory = json.loads(inventory_path.read_text(encoding="utf-8"))
    required = {row["filename"]: row["sha256"] for row in inventory["wheels"]}
    actual_wheels = {p.name: sha256(p) for p in wheelhouse.iterdir() if p.is_file()}
    if actual_wheels != required:
        raise RuntimeError("private wheelhouse inventory mismatch")

    payload = {
        "status": "PASS",
        "source_root": str(source),
        "foundation_sha256": FOUNDATION_SHA,
        "private_wheels_verified": len(required),
        "native_build_started": False,
    }
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(payload))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
