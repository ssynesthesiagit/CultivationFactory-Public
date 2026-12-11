"""Counterstrike's complete preparation menu through the native table transport.

Weapons come from the ordinary starting inventory compiler; no synthetic ability
effects, action-catalog edits, or direct plugin calls supply the preparation.
"""
import hashlib
import json

from tests.h1_support import ROOT

BASE = "RETRIBUTION_BASE_COUNTERSTRIKE"


def test_counterstrike_controlling_text_provenance():
    text = json.loads((ROOT / "authority/typed_mechanics/rules_text.json").read_text())[BASE]
    assert hashlib.sha256(text.encode()).hexdigest() == (
        "cd6ecc81dac02e28271982d6f5d35370088b73358215f4ec70398d5938aefe0f")
