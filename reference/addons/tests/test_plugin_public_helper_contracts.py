"""Reference copy of the tabik_scoundrel plumbing checks cut from
APP/tests/test_plugin_public_helper_contracts.py when the module was folded into
combat/ability_checks.py (ENGINEIN2D 2026-12-08).

It loads the archived add-on by path, so it does not depend on combat.ext.
"""
import importlib.util
from pathlib import Path

MODULE = Path(__file__).resolve().parents[1] / "combat" / "ext" / "tabik_scoundrel__1208.py"


def _archived():
    spec = importlib.util.spec_from_file_location("tabik_scoundrel_archived", MODULE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_promoted_helper_is_public_and_private_spelling_is_gone():
    live = _archived()
    assert hasattr(live, "modifier"), "tabik_scoundrel.modifier must be the public entry point"
    assert not hasattr(live, "_mod"), "tabik_scoundrel._mod came back"


def test_promoted_helpers_still_compute_their_printed_result():
    assert _archived().modifier(14) == 2
    assert _archived().modifier(8) == -1
