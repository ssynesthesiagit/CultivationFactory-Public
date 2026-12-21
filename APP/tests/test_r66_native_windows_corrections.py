from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path


from combat.gate3_models import Gate3MatchLock
from combat.gate3_storage import (
    Gate3Persistence,
    decode_match_directory_name,
    encode_match_directory_name,
)
from tests.factory_character_support import factory_match

ROOT = Path(__file__).resolve().parents[1]
FORBIDDEN_WINDOWS = re.compile(r'[<>:"/\\|?*]|[\x00-\x1f]')


def test_match_directory_codec_is_reversible_and_windows_safe() -> None:
    logical = "match:0123456789abcdef01234567"
    component = encode_match_directory_name(logical)
    assert component.startswith("m1_")
    assert decode_match_directory_name(component) == logical
    assert not FORBIDDEN_WINDOWS.search(component)
    assert not component.endswith((".", " "))
    assert component.split(".", 1)[0].upper() not in {"CON", "PRN", "AUX", "NUL", "COM1", "LPT1"}


def test_new_match_uses_encoded_directory_but_preserves_logical_identity(tmp_path: Path) -> None:
    persistence = Gate3Persistence(ROOT, tmp_path / "UserData")
    session = factory_match(persistence, "R66-WINDOWS-PATH-NEW")
    assert session.match_id.startswith("match:")
    assert session.store.match_dir.name == encode_match_directory_name(session.match_id)
    assert ":" not in session.store.match_dir.name
    lock = Gate3MatchLock.model_validate_json(session.store.match_lock_path.read_text(encoding="utf-8"))
    assert lock.match_id == session.match_id
    listed = persistence.list_matches()
    assert len(listed) == 1
    assert listed[0]["match_id"] == session.match_id
    assert listed[0]["storage_layout"] == "ENCODED"
    assert listed[0]["manifest_available"] is True
    assert listed[0]["status"] == "ACTIVE"
    assert listed[0]["state_version"] == session.engine.state.state_version
    assert listed[0]["last_event_sequence"] == session.engine.state.event_sequence


# Native build wrapper input-policy tests are platform-neutral by design; the
# actual build remains a native-Windows-only operation.
import hashlib
import importlib.util
import zipfile

_VERIFIER_PATH = ROOT / "packaging/windows_portable/verify_native_build_inputs.py"
_SPEC = importlib.util.spec_from_file_location("r66_native_input_verifier", _VERIFIER_PATH)
assert _SPEC is not None and _SPEC.loader is not None
verifier = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(verifier)


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_manifest(root: Path, excluded: set[str] | None = None) -> None:
    excluded = excluded or set()
    rows = []
    for path in sorted(row for row in root.rglob("*") if row.is_file()):
        relative = path.relative_to(root).as_posix()
        if relative == "SHA256SUMS.txt" or relative in excluded:
            continue
        rows.append(f"{_sha(path)}  {relative}")
    (root / "SHA256SUMS.txt").write_text("\n".join(rows) + "\n", encoding="utf-8")


def _native_input_fixture(tmp_path: Path) -> tuple[Path, dict]:
    package = tmp_path / "NativeBuild"
    source = package / "Source"
    source.mkdir(parents=True)
    (source / "source.txt").write_text("sealed source\n", encoding="utf-8")
    _write_manifest(source)
    (package / "README.md").write_text("sealed wrapper\n", encoding="utf-8")
    inputs = package / "Inputs"
    wheels = inputs / "PrivateRuntimeWheels"
    wheels.mkdir(parents=True)
    factory = inputs / "Factory.zip"
    foundation = inputs / "Foundation.zip"
    for path, member in ((factory, "factory.txt"), (foundation, "foundation.txt")):
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr(member, member.encode())
    wheel = wheels / "example-1.0-py3-none-any.whl"
    wheel.write_bytes(b"wheel payload")
    policy = {
        "schema": verifier.POLICY_SCHEMA,
        "source": {"root": "Source", "manifest_sha256": _sha(source / "SHA256SUMS.txt")},
        "external_inputs": [
            {"path": "Inputs/Factory.zip", "kind": "zip", "sha256": _sha(factory)},
            {"path": "Inputs/Foundation.zip", "kind": "zip", "sha256": _sha(foundation)},
            {"path": "Inputs/PrivateRuntimeWheels/example-1.0-py3-none-any.whl", "kind": "wheel", "sha256": _sha(wheel)},
        ],
    }
    (package / "EXTERNAL_INPUT_POLICY.json").write_text(json.dumps(policy, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    external = {row["path"] for row in policy["external_inputs"]}
    _write_manifest(package, external)
    return package, policy


def test_native_wrapper_valid_documented_inputs_reach_build_ready_state(tmp_path: Path) -> None:
    package, _ = _native_input_fixture(tmp_path)
    report = verifier.verify_package(package)
    assert report["status"] == "PASS"
    assert report["ready_for_build"] is True
    assert report["zip_count"] == 2
    assert report["wheel_count"] == 1


def test_native_wrapper_report_outside_package_allows_verify_only_then_repeat_verification(tmp_path: Path) -> None:
    package, _ = _native_input_fixture(tmp_path)
    report = tmp_path / "verification-output" / "NativeBuildInputVerification.json"
    result = subprocess.run(
        [
            sys.executable,
            str(_VERIFIER_PATH),
            "--package-root",
            str(package),
            "--report",
            str(report),
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert report.is_file()
    assert verifier.verify_package(package)["ready_for_build"] is True

