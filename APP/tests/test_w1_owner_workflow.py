from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_windows_default_data_root_and_non_destructive_legacy_migration(tmp_path):
    import importlib.util, sys
    launcher_path = ROOT / "packaging/windows_portable/portable_launcher.py"
    spec = importlib.util.spec_from_file_location("w1_launcher", launcher_path); module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module; spec.loader.exec_module(module)
    package = tmp_path / "Program Files" / "Tianxia Factory"
    local = tmp_path / "用户 Name" / "AppData" / "Local"
    assert module.PortablePaths.default_user_data(package, platform_name="nt", environ={"LOCALAPPDATA": str(local)}) == (local / "Tianxia Factory").resolve()
    legacy = package / "UserData"; legacy.mkdir(parents=True); (legacy / "owner.txt").write_text("legacy")
    target = local / "Tianxia Factory"; target.mkdir(parents=True); (target / "keep.txt").write_text("keep")
    paths = module.PortablePaths(package, package / "Runtime", package / "BundledContent", target, package / "Runtime/PrivatePython/python.exe", legacy)
    settings = module.ensure_owner_layout(paths)
    assert (settings.data_dir / "owner.txt").read_text() == "legacy"
    assert (settings.data_dir / "keep.txt").read_text() == "keep"
    assert (legacy / "owner.txt").exists()
