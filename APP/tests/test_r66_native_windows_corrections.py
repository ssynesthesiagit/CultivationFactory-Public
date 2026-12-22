from __future__ import annotations

import re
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
import importlib.util

_VERIFIER_PATH = ROOT / "packaging/windows_portable/verify_native_build_inputs.py"
_SPEC = importlib.util.spec_from_file_location("r66_native_input_verifier", _VERIFIER_PATH)
assert _SPEC is not None and _SPEC.loader is not None
verifier = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(verifier)
