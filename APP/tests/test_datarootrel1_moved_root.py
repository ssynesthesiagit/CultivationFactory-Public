"""DATAROOTREL1: a data root written at path A and copied to path B must
still resolve every stored path to B.

Covers the factory adapter config (new relative writes and old absolute
saves), a factory candidate ``current.json`` pointer (both stored forms),
and seat-provider CLI argv. Everything is synthetic under ``tmp_path``.
"""

from __future__ import annotations

import json
import shutil
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.core import FACTORY_VERSION, Database, Settings, resolve_stored_data_path, sha256_file
from vendor_adapter import service as adapter_service
from vendor_adapter.service import REQUIRED_ENTRYPOINTS, FactoryAdapter

ROOT = Path(__file__).resolve().parents[1]
PROJECT_ID = "project.moved.fixture"


def _fake_factory_zip(path: Path) -> str:
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("FACTORY_MANIFEST.json", json.dumps({"factory": FACTORY_VERSION}))
        for rel in REQUIRED_ENTRYPOINTS:
            if rel != "FACTORY_MANIFEST.json":
                zf.writestr(rel, "# fake entrypoint\n")
        zf.writestr("08_FIXTURES/GOOD_Authoritative_CL13/Character_Master_Ledger.json", "{}")
    return sha256_file(path)


def test_adapter_writer_stores_relative_and_moved_copy_is_ready(tmp_path, monkeypatch):
    a_root = tmp_path / "a-data"
    b_root = tmp_path / "b-data"
    zip_path = tmp_path / "seed.zip"
    fake_hash = _fake_factory_zip(zip_path)
    monkeypatch.setattr(adapter_service, "EXPECTED_FACTORY_HASH", fake_hash)

    settings_a = Settings.from_env(ROOT, a_root)
    config = FactoryAdapter(Database(settings_a)).configure(zip_path)
    extracted = settings_a.data_dir / "vendor" / "extracted" / fake_hash
    assert config["factory_root"] == str(extracted)

    raw = json.loads((settings_a.vendor_dir / "factory_adapter.json").read_text(encoding="utf-8"))
    assert raw["factory_root"] == (Path("vendor") / "extracted" / fake_hash).as_posix()
    assert raw["copied_factory_zip"] == (Path("vendor") / "packages" / f"{fake_hash}.zip").as_posix()
    assert raw["fixture_path"].startswith("vendor/extracted/")
    # The seed zip lives outside the data root, so it stays absolute.
    assert raw["original_factory_zip"] == str(zip_path.resolve())

    shutil.copytree(a_root, b_root)
    b_root = b_root.resolve()
    settings_b = Settings.from_env(ROOT, b_root)
    status = FactoryAdapter(Database(settings_b)).status()
    assert status["health"] == "READY"
    assert status["factory_root"] == str(b_root / "vendor" / "extracted" / fake_hash)
    assert status["copied_factory_zip"] == str(b_root / "vendor" / "packages" / f"{fake_hash}.zip")

    from character_creation.constructed_arts.sources import installed_factory_root

    assert installed_factory_root(settings_b.vendor_dir) == b_root / "vendor" / "extracted" / fake_hash


def _write_old_adapter(root: Path) -> Path:
    copied = root / "vendor" / "packages" / "fake.zip"
    copied.parent.mkdir(parents=True, exist_ok=True)
    copied.write_bytes(b"fake zip bytes")
    digest = sha256_file(copied)
    extracted = root / "vendor" / "extracted" / digest
    for rel in REQUIRED_ENTRYPOINTS:
        entry = extracted / rel
        entry.parent.mkdir(parents=True, exist_ok=True)
        entry.write_text("{}\n", encoding="utf-8")
    fixture = extracted / "08_FIXTURES" / "GOOD_Authoritative_CL13"
    fixture.mkdir(parents=True, exist_ok=True)
    (fixture / "Character_Master_Ledger.json").write_text("{}", encoding="utf-8")
    config = {
        "schema_version": "TianxiaFoundry.FactoryAdapter.v1",
        "factory_version": FACTORY_VERSION,
        "factory_zip_hash": digest,
        "original_factory_zip": str(root.parent / "elsewhere.zip"),
        "copied_factory_zip": str(copied),
        "factory_root": str(extracted),
        "fixture_path": str(fixture),
        "configured_at": "2026-01-01T00:00:00Z",
        "required_entrypoints": REQUIRED_ENTRYPOINTS,
    }
    (root / "vendor" / "factory_adapter.json").write_text(json.dumps(config), encoding="utf-8")
    return extracted


def test_adapter_old_absolute_save_resolves_after_move(tmp_path):
    a_root = tmp_path / "old-data"
    b_root = tmp_path / "new-data"
    extracted_a = _write_old_adapter(a_root)
    shutil.copytree(a_root, b_root)
    b_root = b_root.resolve()

    settings_b = Settings.from_env(ROOT, b_root)
    status = FactoryAdapter(Database(settings_b)).status()
    assert status["health"] == "READY"
    assert status["factory_root"] == str(b_root / "vendor" / "extracted" / extracted_a.name)
    assert not status["factory_root"].startswith(str(a_root))

    from character_creation.constructed_arts.sources import installed_factory_root

    assert installed_factory_root(settings_b.vendor_dir) == Path(status["factory_root"])


def _write_candidate(root: Path, *, style: str) -> dict[str, Path]:
    candidate_bytes = b"candidate-bytes"
    candidate_sha = sha256_file_from_bytes(candidate_bytes)
    durable = root / "factory_candidates" / PROJECT_ID / candidate_sha
    build = durable / "workspace" / "Build"
    build.mkdir(parents=True, exist_ok=True)
    candidate_zip = durable / "candidate.zip"
    candidate_zip.write_bytes(candidate_bytes)
    model_path = build / "Tianxia_GM_Character_Model_v1.json"
    model_path.write_bytes(b"{}\n")

    def stored(path: Path) -> str:
        return str(path) if style == "absolute" else path.relative_to(root).as_posix()

    pointer = {
        "project_id": PROJECT_ID,
        "status": "GM_MODEL_CANDIDATE_READY",
        "projection_id": "projection.moved",
        "candidate_sha256": candidate_sha,
        "gm_model_sha256": sha256_file_from_bytes(b"{}\n"),
        "workspace": stored(durable / "workspace"),
        "build": stored(build),
        "candidate_zip": stored(candidate_zip),
        "gm_model_path": stored(model_path),
        "gm_view_model_path": stored(build / "Tianxia_GM_Character_View_Model_v2.json"),
        "deep_audit_path": stored(build / "C2B3_Character_GM_Deep_Audit.json"),
        "build_manifest_path": stored(build / "PACKAGE_MANIFEST.json"),
    }
    pointer_path = root / "factory_candidates" / PROJECT_ID / "current.json"
    pointer_path.write_text(json.dumps(pointer), encoding="utf-8")
    return {"candidate_zip": candidate_zip, "gm_model_path": model_path, "workspace": durable / "workspace"}


def sha256_file_from_bytes(data: bytes) -> str:
    import hashlib

    return hashlib.sha256(data).hexdigest()


def _candidate_readers(b_root: Path):
    from factory_authoring.composite_controller import _read_candidate_pointer

    workspace_service = SimpleNamespace(
        db=SimpleNamespace(settings=SimpleNamespace(data_dir=b_root))
    )
    _, _, pointer = _read_candidate_pointer(workspace_service, PROJECT_ID)

    from factory_authoring.command5_profile import CharacterGMCommand5Profile

    service = object.__new__(CharacterGMCommand5Profile)
    service.db = Database(Settings.from_env(ROOT, b_root))
    command5_status = service.status(PROJECT_ID)
    return pointer, command5_status


@pytest.mark.parametrize("style", ["absolute", "relative"])
def test_candidate_pointer_resolves_after_move(tmp_path, style):
    a_root = tmp_path / "candidate-a"
    b_root = tmp_path / "candidate-b"
    _write_candidate(a_root, style=style)
    shutil.copytree(a_root, b_root)
    b_root = b_root.resolve()

    pointer, command5_status = _candidate_readers(b_root)
    assert pointer["candidate_zip"] == str(
        b_root / "factory_candidates" / PROJECT_ID / pointer["candidate_sha256"] / "candidate.zip"
    )
    assert Path(pointer["candidate_zip"]).is_file()
    assert pointer["gm_model_path"].startswith(str(b_root))
    assert Path(pointer["gm_model_path"]).is_file()
    assert command5_status["status"] == "GM_MODEL_CANDIDATE_READY"
    assert command5_status["candidate_zip"] == pointer["candidate_zip"]


def test_seat_provider_argv_resolves_after_move(tmp_path):
    from agent_seats.providers import ProviderRegistry

    a_root = tmp_path / "seats-a"
    b_root = tmp_path / "seats-b"
    (a_root / "tools").mkdir(parents=True)
    (a_root / "tools" / "adapter").write_text("#!/bin/sh\n", encoding="utf-8")
    (a_root / "tools" / "config.json").write_text("{}", encoding="utf-8")
    (a_root / "vendor").mkdir(parents=True)
    (a_root / "vendor" / "cli.py").write_text("# fake\n", encoding="utf-8")
    rows = [
        {
            "id": "old-absolute",
            "kind": "cli",
            "command": [
                str(a_root / "tools" / "adapter"),
                f"--config={a_root / 'tools' / 'config.json'}",
                str(a_root / "vendor" / "cli.py"),
            ],
        },
        {"id": "new-relative", "kind": "cli", "command": ["tools/adapter", "vendor/cli.py"]},
        {
            "id": "model-id",
            "kind": "cli",
            "command": [
                "mycli",
                "--model",
                "openai/gpt-5",
                "--model=openai/gpt-5",
                "--config=tools/config.json",
                "openai/gpt-5",
            ],
        },
        {"id": "system", "kind": "cli", "command": ["/usr/bin/python3", str(a_root / "tools" / "adapter")]},
        {"id": "bare", "kind": "cli", "command": ["codex", "exec", "-"]},
    ]
    (a_root / "seat_providers.json").write_text(
        json.dumps({"providers": rows}), encoding="utf-8"
    )
    shutil.copytree(a_root, b_root)
    b_root = b_root.resolve()

    loaded = ProviderRegistry(b_root / "seat_providers.json", data_dir=b_root).load()
    assert loaded["old-absolute"]["command"] == [
        str(b_root / "tools" / "adapter"),
        f"--config={b_root / 'tools' / 'config.json'}",
        str(b_root / "vendor" / "cli.py"),
    ]
    assert loaded["new-relative"]["command"] == [
        str(b_root / "tools" / "adapter"),
        str(b_root / "vendor" / "cli.py"),
    ]
    # Non-path slash-bearing values (model ids) stay byte-identical, while
    # a relative path that exists under the data root still resolves.
    assert loaded["model-id"]["command"] == [
        "mycli",
        "--model",
        "openai/gpt-5",
        "--model=openai/gpt-5",
        f"--config={b_root / 'tools' / 'config.json'}",
        "openai/gpt-5",
    ]
    # A system binary outside the data root keeps its own path.
    assert loaded["system"]["command"][0] == "/usr/bin/python3"
    assert loaded["system"]["command"][1] == str(b_root / "tools" / "adapter")
    # Bare command names still mean PATH lookup.
    assert loaded["bare"]["command"] == ["codex", "exec", "-"]
    assert Path(loaded["old-absolute"]["command"][0]).is_file()


def test_resolve_stored_data_path_rules(tmp_path):
    a_root = tmp_path / "rule-a"
    b_root = tmp_path / "rule-b"
    (b_root / "sub" / "dir").mkdir(parents=True)
    (b_root / "sub" / "dir" / "file.txt").write_text("x", encoding="utf-8")
    b_root = b_root.resolve()
    a_root = a_root.resolve()

    # Stored relative to the data root.
    assert resolve_stored_data_path("sub/dir/file.txt", b_root) == b_root / "sub" / "dir" / "file.txt"
    # Absolute under the current root is used as is.
    assert resolve_stored_data_path(str(b_root / "sub" / "dir" / "file.txt"), b_root) == (
        b_root / "sub" / "dir" / "file.txt"
    )
    # Absolute from the same folder at its old location rebases by the
    # longest existing tail.
    assert resolve_stored_data_path(str(a_root / "sub" / "dir" / "file.txt"), b_root) == (
        b_root / "sub" / "dir" / "file.txt"
    )
    # Outside the data root with no matching tail stays unchanged.
    assert resolve_stored_data_path("/usr/bin/python3", b_root) == Path("/usr/bin/python3")
