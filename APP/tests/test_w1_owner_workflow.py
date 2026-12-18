from __future__ import annotations

import io
import zipfile
from pathlib import Path

from bs4 import BeautifulSoup
from fastapi.testclient import TestClient

from app.api import create_app
from app.core import Settings

ROOT = Path(__file__).resolve().parents[1]


def test_upload_rejects_unsafe_zip_and_cleans_staging(tmp_path):
    settings = Settings.from_env(ROOT, tmp_path / "data")
    app = create_app(settings)
    unsafe = io.BytesIO()
    with zipfile.ZipFile(unsafe, "w") as zf:
        zf.writestr("../escape.txt", "no")
    with TestClient(app) as client:
        token = client.get("/api/session").json()["token"]
        response = client.post("/api/characters/portable-preview", content=unsafe.getvalue(), headers={"X-Foundry-Token": token, "X-Tianxia-Filename": "unsafe.zip", "Content-Type": "application/zip"})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "PORTABLE_CHARACTER_UNSAFE_PATH"
    staging = settings.data_dir / "upload_staging"
    assert not staging.exists() or list(staging.iterdir()) == []


def test_owner_navigation_sections_are_siblings_and_have_visible_states():
    html = (ROOT / "static/index.html").read_text(encoding="utf-8")
    soup = BeautifulSoup(html, "html.parser")
    screens = {node.get("id") for node in soup.select("main > section.screen")}
    assert {"screen-builder","screen-projects","screen-combat","screen-catalog","screen-packs","screen-status"}.issubset(screens)
    combat = soup.find(id="screen-combat")
    assert combat.find(id="screen-status") is None
    assert soup.find(id="characterZipDropZone").get("tabindex") == "0"
    assert soup.find(id="characterZipFile").get("accept")
    assert soup.find(id="catalogScreenState") and soup.find(id="packsScreenState") and soup.find(id="statusScreenState")
    javascript = (ROOT / "static/app.js").read_text(encoding="utf-8")
    assert "Promise.allSettled([loadStatus(), loadCatalog(), loadPacks(), loadAIProviderStatus()])" in javascript
    assert "/api/characters/portable-preview" in javascript and "/api/characters/portable-import-upload" in javascript
    assert "Already installed — identical package" in javascript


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
