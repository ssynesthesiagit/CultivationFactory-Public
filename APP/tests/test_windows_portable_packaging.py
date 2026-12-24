from __future__ import annotations

import importlib.util
import os
import sys
import threading
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
_LAUNCHER_PATH = ROOT / "packaging/windows_portable/portable_launcher.py"
_SPEC = importlib.util.spec_from_file_location("tianxia_windows_portable_launcher", _LAUNCHER_PATH)
assert _SPEC is not None and _SPEC.loader is not None
launcher = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = launcher
_SPEC.loader.exec_module(launcher)

PortablePaths = launcher.PortablePaths
ensure_owner_layout = launcher.ensure_owner_layout
stage_bundled_content = launcher.stage_bundled_content


FOUNDATION_NAME = launcher.FOUNDATION_NAME


def test_portable_settings_keep_persistent_state_outside_runtime(tmp_path):
    package = tmp_path / "Folder With Spaces" / "Tianxia Factory"
    paths = PortablePaths(
        package,
        package / "Runtime",
        package / "BundledContent",
        package / "UserData",
        package / "Runtime/PrivatePython/python.exe",
    )
    settings = ensure_owner_layout(paths)
    assert settings.db_path == package / "UserData/Database/foundry.sqlite3"
    assert settings.packs_dir == package / "UserData/InstalledContent"
    assert settings.logs_dir == package / "UserData/Logs"
    assert settings.backups_dir == package / "UserData/Backups"
    assert settings.root_dir == package / "Runtime"
    assert paths.webview_data == package / "UserData/WebView2"
    assert paths.webview_data.is_dir()


def test_webview2_runtime_detection_checks_supported_registry_locations():
    class Key:
        def __init__(self, value):
            self.value = value

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

    class FakeWinreg:
        HKEY_LOCAL_MACHINE = "HKLM"
        HKEY_CURRENT_USER = "HKCU"
        KEY_READ = 1

        def __init__(self):
            self.seen = []

        def OpenKey(self, hive, path, *_):
            self.seen.append((hive, path))
            if hive == self.HKEY_CURRENT_USER:
                return Key("126.0.2592.113")
            raise OSError("not found")

        @staticmethod
        def QueryValueEx(key, name):
            assert name == "pv"
            return key.value, 1

    fake = FakeWinreg()
    assert launcher.detect_webview2_runtime(platform_name="nt", winreg_module=fake) == "126.0.2592.113"
    assert fake.seen[0][0] == "HKLM"
    assert fake.seen[1][0] == "HKCU"
    assert launcher.detect_webview2_runtime(platform_name="posix", winreg_module=fake) is None
    assert launcher._valid_runtime_version("0.0.0.0") is False
    assert launcher._valid_runtime_version("126.0.2592.113") is True


def test_close_during_startup_is_deferred_safely():
    instance = launcher.DedicatedWindowLauncher.__new__(launcher.DedicatedWindowLauncher)
    instance._startup_finished = threading.Event()
    instance._close_requested = threading.Event()
    instance._stop_event = threading.Event()
    calls = []
    instance.state_file = lambda state, **extra: calls.append(state)
    instance._show_closing_in_window = lambda: calls.append("SHOW_CLOSING")
    instance.stop = lambda: calls.append("STOP")

    assert instance._on_closing() is False
    assert instance._close_requested.is_set()
    assert instance._stop_event.is_set()
    assert calls == ["CLOSE_REQUESTED_DURING_STARTUP", "SHOW_CLOSING"]

    instance._startup_finished.set()
    assert instance._on_closing() is True
    assert calls[-1] == "STOP"


@pytest.mark.skipif(os.name != "nt", reason="Windows process-token identity gate")
def test_windows_process_principal_uses_the_current_process_token():
    from security.local_identity import ProcessPrincipalProvider

    principal = ProcessPrincipalProvider().current_principal()
    assert principal.provider == "windows_process_token"
    assert principal.security_identifier.startswith("S-1-")
    assert principal.display_name.strip()


def test_bundled_content_is_exact_and_never_overwrites_changed_inbox(tmp_path, monkeypatch):
    package = tmp_path / "Tianxia Factory"
    bundled = package / "BundledContent"
    bundled.mkdir(parents=True)
    foundation = bundled / FOUNDATION_NAME
    foundation.write_bytes(b"foundation")
    monkeypatch.setattr(launcher, "FOUNDATION_SHA256", launcher.sha256_file(foundation))
    paths = PortablePaths(
        package,
        package / "Runtime",
        bundled,
        package / "UserData",
        package / "Runtime/PrivatePython/python.exe",
    )
    settings = ensure_owner_layout(paths)
    stage_bundled_content(paths, settings)
    target = settings.inbox_dir / FOUNDATION_NAME
    assert target.read_bytes() == b"foundation"
    target.write_bytes(b"owner changed")
    with pytest.raises(RuntimeError, match="was not overwritten"):
        stage_bundled_content(paths, settings)
