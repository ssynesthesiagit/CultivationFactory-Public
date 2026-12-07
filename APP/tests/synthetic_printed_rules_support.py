"""Synthetic printed rules for display and compiler checks.

The sentences here are written for these tests. The helper writes them to a temporary rules file and points the
printed-rules reader at it for one test, so no owner rules text or character data is read.
"""
import json

from combat import status_text


def use_synthetic_printed_rules(tmp_path, monkeypatch, rules):
    path = tmp_path / "synthetic_rules_text.json"
    path.write_text(json.dumps(rules), encoding="utf-8")
    monkeypatch.setattr(status_text, "RULES_TEXT_PATH", path)
