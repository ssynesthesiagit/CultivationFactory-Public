"""Synthetic catalogue installation for option, status and sheet display checks.

Feeds both the shared record-card source and the printed-evidence reader; the
real compiler, table services and persistence remain unchanged.
"""
from functools import lru_cache
import json


def install_display_rules(tmp_path, monkeypatch, rules):
    from combat import factory_compiler, option_text, status_text
    from factory_authoring import record_display

    data = tmp_path / "display"
    data.mkdir()
    # record_display projects cards from rules_text.json at read time.
    for name, value in {
        "rules_text.json": rules,

        "record_sections.json": {},
    }.items():
        (data / name).write_text(json.dumps(value))
    monkeypatch.setattr(record_display, "DATA", data)
    monkeypatch.setattr(status_text, "RULES_TEXT_PATH", data / "rules_text.json")
    monkeypatch.setattr(factory_compiler, "_COMPILED", type(factory_compiler._COMPILED)())  # kept answers hold the real text
    for name in ("printed_choice", "_augment_line"):  # these too
        monkeypatch.setattr(option_text, name, lru_cache(getattr(option_text, name).__wrapped__))
