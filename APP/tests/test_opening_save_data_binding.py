"""The opening campaign binds portable authority data, not installation source."""

import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Any

import pytest

from portable_character.level0 import BACKGROUND_ID, SOURCE_PACK_RELATIVE, build_mortal_level0_package


APP_ROOT = Path(__file__).resolve().parents[1]

# Run the server-owned selection, admission and replay in a new interpreter each
# time; an in-process profile cache could hide source drift.
_RUN_OPENING = """\
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path.cwd()))
from app.core import Settings
from opening_ui.integration import OpeningRuntime
from opening_ui.server import UiError
from services.factory_dm_v0.gameplay.character_adapter import AdmissionError, admission_from_trusted_portable_package

operation, data_dir, package = sys.argv[1], Path(sys.argv[2]), sys.argv[3]
try:
    if operation == "admission":
        admission_from_trusted_portable_package(package)
        value = {"admitted": True}
    else:
        value = {"state": OpeningRuntime(Settings.from_env(Path.cwd(), data_dir)).call(operation)["state"]}
except (UiError, AdmissionError) as exc:
    print(json.dumps({"ok": False, "code": exc.code, "message": str(exc)}))
    sys.exit(3)
print(json.dumps({"ok": True, "value": value}))
"""


def _run(install: Path, data_dir: Path, operation: str, package: Path) -> dict[str, Any]:
    completed = subprocess.run(
        [sys.executable, "-I", "-B", "-c", _RUN_OPENING, operation, str(data_dir), str(package)],
        cwd=install, text=True, capture_output=True, timeout=180,
    )
    try:
        payload = json.loads(completed.stdout)
    except json.JSONDecodeError:
        raise AssertionError(f"{operation} produced no result: {completed.stderr[-2000:]}")
    return {**payload, "exit_code": completed.returncode}


def _scratch_install(destination: Path) -> Path:
    install = destination / "APP"
    install.mkdir()
    for entry in APP_ROOT.iterdir():
        target = install / entry.name
        if entry.name in {"catalog", "portable_character", "services"}:
            shutil.copytree(entry, target, ignore=shutil.ignore_patterns("__pycache__"))
        elif entry.is_dir():
            # Unchanged, read-only resources need not be copied into scratch.
            target.symlink_to(entry, target_is_directory=True)
        else:
            shutil.copy2(entry, target)
    return install


def _campaign(data_dir: Path, *, source: Path | None = None) -> Path:
    """Lay out the one server-discovered package under a campaign data dir."""

    package_dir = data_dir / "portable_characters" / "test-mortal"
    if source is None:
        package_dir.mkdir(parents=True)
        package = package_dir / "current.zip"
        build_mortal_level0_package(package, character_id="test-mortal", display_name="Test Mortal")
        (package_dir / "current.json").write_text(
            json.dumps({"package_sha256": hashlib.sha256(package.read_bytes()).hexdigest()}), encoding="utf-8",
        )
        return package
    data_dir.mkdir(parents=True)
    shutil.copytree(source / "portable_characters", package_dir.parent)
    return package_dir / "current.zip"


def test_opening_admission_and_save_bind_data_not_source(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TIANXIA_OPENING_PACKAGE", raising=False)
    monkeypatch.delenv("FACTORY_OPENING_UI_PACKAGE", raising=False)
    install = _scratch_install(tmp_path)
    saved = tmp_path / "saved"
    package = _campaign(saved)

    launched = _run(install, saved, "launch", package)
    assert launched["ok"] is True, launched
    state = launched["value"]["state"]

    # Source bytes with no effect on the authority data must not invalidate the
    # save or admission: an edit to any pinned producer file used to make main
    # refuse a package it had just accepted.
    for relative in ("portable_character/service.py", "services/factory_dm_v0/gameplay/rules.py"):
        with (install / relative).open("ab") as source_file:
            source_file.write(b"\n# Source bytes changed; no data changed.\n")

    reopened = _run(install, saved, "reopen", package)
    assert reopened["ok"] is True, reopened
    assert reopened["value"]["state"] == state

    # A new campaign can still be admitted after the same source-only edits.
    fresh = tmp_path / "fresh"
    fresh_package = _campaign(fresh, source=saved)
    assert _run(install, fresh, "launch", fresh_package)["ok"] is True

    # Different authority data is refused by the check that re-derives the whole
    # level-0 authority with the installed producer.
    pack = install / SOURCE_PACK_RELATIVE
    authority = json.loads(pack.read_bytes())
    authority["records"][BACKGROUND_ID]["stage2_authority"]["ability_adjustment"]["cap"] += 1
    pack.write_text(json.dumps(authority), encoding="utf-8")

    refused = _run(install, saved, "admission", package)
    assert refused["exit_code"] != 0
    assert refused["code"] == "PORTABLE_EXPORT_TRUST_FAILED"
    assert "LEVEL0_DERIVED_AUTHORITY_MISMATCH" in refused["message"]

    # A save made from the previous data is refused, not silently replayed.
    assert _run(install, saved, "reopen", package)["code"] == "OPENING_CAMPAIGN_UNAVAILABLE"
