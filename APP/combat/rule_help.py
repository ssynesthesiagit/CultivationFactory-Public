"""Printed text shared by tabletop descriptions; no mechanical evaluation."""
from pathlib import Path

from rule_files import rule_json

RULES_PATH = Path(__file__).resolve().parents[1] / "authority/typed_mechanics/rules_text.json"


def printed_rule_text(key: str) -> str:
    return str(rule_json(RULES_PATH).get(key) or "")
