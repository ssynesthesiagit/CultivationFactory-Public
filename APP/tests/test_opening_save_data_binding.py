"""The opening campaign binds portable authority data, not installation source."""

import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from portable_character.level0 import BACKGROUND_ID, SOURCE_PACK_RELATIVE, build_mortal_level0_package


APP_ROOT = Path(__file__).resolve().parents[1]

# Run the actual server-owned selection, admission and replay in a new
# interpreter each time; an in-process profile cache could hide source drift.
_RUN_OPENING = """\
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path.cwd()))
from app.core import Settings
from opening_ui.integration import OpeningRuntime

runtime = OpeningRuntime(Settings.from_env(Path.cwd(), Path(sys.argv[1])))
print(json.dumps(runtime.call(sys.argv[2])))
"""


def test_opening_admission_and_save_bind_data_not_source(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TIANXIA_OPENING_PACKAGE", raising=False)
    monkeypatch.delenv("FACTORY_OPENING_UI_PACKAGE", raising=False)
    install = tmp_path / "APP"
    install.mkdir()
    for entry in APP_ROOT.iterdir():
        dest = install / entry.name
        if entry.name in {"catalog", "portable_character", "services"}:
            shutil.copytree(entry, dest, ignore=shutil.ignore_patterns("__pycache__"))
        elif entry.is_dir():
            # Unchanged, read-only resources need not be copied into scratch.
            dest.symlink_to(entry, target_is_directory=True)
        else:
            shutil.copy2(entry, dest)

    data = tmp_path / "saved"
    package_dir = data / "portable_characters" / "test-mortal"
    package_dir.mkdir(parents=True)
    package = package_dir / "current.zip"
    build_mortal_level0_package(package, character_id="test-mortal", display_name="Test Mortal")
    (package_dir / "current.json").write_text(
        json.dumps({"package_sha256": hashlib.sha256(package.read_bytes()).hexdigest()}), encoding="utf-8",
    )

    def opening(operation: str, data_dir: Path = data) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-I", "-B", "-c", _RUN_OPENING, str(data_dir), operation],
            cwd=install, text=True, capture_output=True, timeout=60,
        )

    launched = opening("launch")
    assert launched.returncode == 0, launched.stderr
    state = json.loads(launched.stdout)["state"]

    for relative in ("portable_character/service.py", "services/factory_dm_v0/gameplay/rules.py"):
        with (install / relative).open("ab") as source:
            source.write(b"\n# Source bytes changed; no data changed.\n")

    fresh_data = tmp_path / "fresh"
    shutil.copytree(data / "portable_characters", fresh_data / "portable_characters")
    fresh = opening("launch", fresh_data)
    assert fresh.returncode == 0, fresh.stderr
    reopened = opening("reopen")
    assert reopened.returncode == 0, reopened.stderr
    assert json.loads(reopened.stdout)["state"] == state

    pack = install / SOURCE_PACK_RELATIVE
    authority = json.loads(pack.read_bytes())
    adjustment = authority["records"][BACKGROUND_ID]["stage2_authority"]["ability_adjustment"]
    adjustment["cap"] += 1
    pack.write_text(json.dumps(authority), encoding="utf-8")

    rejected = opening("reopen")
    assert rejected.returncode != 0
    assert "PORTABLE_EXPORT_TRUST_FAILED" in rejected.stderr
    assert "LEVEL0_DERIVED_AUTHORITY_MISMATCH" in rejected.stderr
