from __future__ import annotations

import shutil
import socket
import sys
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tests.queue_guard import require_test_queue


def pytest_configure(config):
    # Also covers batch runners that call pytest.main() in-process.
    require_test_queue()
    config.addinivalue_line("markers", "slow: over 30 s a file; the pipe's nightly runs it, batches skip it (R3c)")


# Safety (owner 2026-10-13, EMBEDMENU incident): a test run that called the
# live EmbeddingGemma service unmocked flooded it at ~40 requests/s and hung
# the host GPU, needing a root reset. No test may open a real socket to the
# service's port, from any caller (combat/embedding_rank.py,
# character_creation/concept_index.py, or anything else): every test must
# inject a fake client/transport instead. This blocks the connection
# immediately -- callers that already handle a refused connection (both of
# the above do) degrade gracefully; nothing should rely on reaching it.
_BLOCKED_LIVE_MODEL_PORTS = {11448, 11434, 8187, 8188}  # the last two are the Story's
_real_socket_connect = socket.socket.connect
_real_socket_connect_ex = socket.socket.connect_ex


def _blocked_connect(self, address, *args, **kwargs):
    if isinstance(address, tuple) and len(address) >= 2 and address[1] in _BLOCKED_LIVE_MODEL_PORTS:
        raise OSError(f"tests must never reach a live model server (blocked connect to {address!r})")
    return _real_socket_connect(self, address, *args, **kwargs)


def _blocked_connect_ex(self, address, *args, **kwargs):
    if isinstance(address, tuple) and len(address) >= 2 and address[1] in _BLOCKED_LIVE_MODEL_PORTS:
        raise OSError(f"tests must never reach a live model server (blocked connect to {address!r})")
    return _real_socket_connect_ex(self, address, *args, **kwargs)


# Install before collection as well as fixtures: importing a test cannot
# contact the service before the session fixture starts.
socket.socket.connect = _blocked_connect
socket.socket.connect_ex = _blocked_connect_ex


@pytest.fixture(autouse=True, scope="session")
def _block_live_model_server_sockets():
    socket.socket.connect = _blocked_connect
    socket.socket.connect_ex = _blocked_connect_ex
    try:
        yield
    finally:
        socket.socket.connect = _real_socket_connect
        socket.socket.connect_ex = _real_socket_connect_ex

# TestClient hangs in sandboxes that refuse socket send(); see tests/asyncio_wakeup.py.
from tests.asyncio_wakeup import install_if_needed as _install_asyncio_wakeup_if_needed

_install_asyncio_wakeup_if_needed()

from app.core import Database, Settings
from vendor_adapter.service import FactoryAdapter
from tests.r4v_harness import provision_external_test_key

_ORIGINAL_SETTINGS_FROM_ENV = Settings.from_env

def _r4v_settings_from_env(root: Path, data_dir: Path):
    settings = _ORIGINAL_SETTINGS_FROM_ENV(root, data_dir)
    provision_external_test_key(settings.data_dir)
    return settings

# This hook lives only in pytest support code. It materializes external,
# production-shaped key files in disposable TEST data directories.
Settings.from_env = staticmethod(_r4v_settings_from_env)


@pytest.fixture(scope="session")
def factory_environment(tmp_path_factory):
    data = tmp_path_factory.mktemp("vendor_session")
    settings = Settings.from_env(ROOT, data)
    db = Database(settings); db.migrate()
    adapter = FactoryAdapter(db)
    config = adapter.configure()
    return {"settings": settings, "db": db, "adapter": adapter, "root": Path(config["factory_root"])}


@pytest.fixture
def fresh_db(tmp_path):
    settings = Settings.from_env(ROOT, tmp_path / "data")
    db = Database(settings); db.migrate()
    return db


@pytest.fixture
def pack_v1() -> Path:
    return ROOT / "fixtures/packs/GOOD_TEST_PACK_v1_0_0.zip"


@pytest.fixture
def pack_v2() -> Path:
    return ROOT / "fixtures/packs/GOOD_TEST_PACK_v2_0_0.zip"

@pytest.fixture(scope="session")
def catalog_environment(factory_environment):
    from catalog.service import CatalogService
    service = CatalogService(factory_environment["db"])
    report = service.rebuild_core(factory_environment["root"])
    return {"service": service, "report": report, **factory_environment}

@pytest.fixture(scope="module")
def stage1_db(tmp_path_factory, catalog_environment):
    """Clone the session-built core catalog once for the Stage 1 regression module."""
    import sqlite3
    settings = Settings.from_env(ROOT, tmp_path_factory.mktemp("stage1 data with spaces"))
    settings.ensure_dirs()
    source = sqlite3.connect(catalog_environment["settings"].db_path)
    target = sqlite3.connect(settings.db_path)
    source.backup(target)
    target.close(); source.close()
    # The catalog seal is keyed by evidence outside SQLite. A database backup
    # without the matching external test key context is intentionally
    # unverifiable. Preserve that exact session key/key ID in this TEST-only
    # cloned workflow; production construction still has no fallback.
    source_security = catalog_environment["settings"].data_dir / "security"
    target_security = settings.data_dir / "security"
    if source_security.is_dir():
        shutil.copytree(source_security, target_security, dirs_exist_ok=True, copy_function=shutil.copy2)
    db = Database(settings); db.migrate()
    return db
