"""Stable reference inputs for lighting tests that compile Darkness areas.

The public export replaces reference prose. Darkness still uses that prose for
legacy zone inference, and its talents use printed headings for shape categories.
Keep real mechanics and the real compiler/table; supply only these fixture inputs.
"""
import json
from contextlib import contextmanager

import pytest

from combat import factory_compiler, status_text


def use_printed_rules_file(tmp_path, monkeypatch, rules, name="printed-rules.json"):
    """Point the one live printed-rules reader at a file holding ``rules``.

    The compiler reads status_text.RULES_TEXT_PATH (the documented substitution
    seam); patching a private compiler cache would no longer reach it.
    """
    path = tmp_path / name
    path.write_text(json.dumps(rules))
    monkeypatch.setattr(status_text, "RULES_TEXT_PATH", path)
    status_text.printed_rules.cache_clear()
    return path


@contextmanager
def synthetic_darkness_rules(tmp_path, monkeypatch):
    """Scope synthetic compiler reference prose to one test, restoring both readers."""
    rules = {
        **factory_compiler._rules_text(),
        "tianxia.talent.dark.pure_darkness_pitch_black": (
            "### Pure Darkness - Darkness\n"
            "Darkvision is reduced to 5 feet inside your Darkness.\n"
            "All other senses have their range reduced by half."),
        "tianxia.talent.dark.pure_darkness_pitch_black": (
            "### Pitch Black - Augment\n"
            "Apply Pure Darkness in addition to one other Darkness talent modifying the same area."),
    }
    authority = json.loads(factory_compiler.TYPED_AUTHORITY.read_text())
    authority["mechanics"]["DARK_BASE_DARKNESS"]["description"] = [
        "Create a aspect of supernatural Darkness centered anywhere within range."]
    path = tmp_path / "lighting-darkness-authority.json"
    path.write_text(json.dumps(authority))
    with monkeypatch.context() as patch:
        patch.setattr(factory_compiler, "TYPED_AUTHORITY", path)
        use_printed_rules_file(tmp_path, patch, rules, "lighting-rules.json")
        yield


@pytest.fixture
def darkness_rules(tmp_path, monkeypatch):
    with synthetic_darkness_rules(tmp_path, monkeypatch):
        yield
