"""Synthetic printed rules for display and compiler checks.

The sentences here are written for these tests. The helper installs them for one test in both places the printed
text is read from: the printed-rules reader (combat/status_text.py) and the shared record-card source
(factory_authoring/record_display.py, which the status rows fall back to). No owner rules text or character data is
read, so the public copy has nothing to scramble.
"""
from tests.record_display_support import install_display_rules


def use_synthetic_printed_rules(tmp_path, monkeypatch, rules):
    install_display_rules(tmp_path, monkeypatch, rules)
