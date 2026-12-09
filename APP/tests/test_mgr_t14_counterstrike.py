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
        "6f8a852e92164db5436a034280c5a545c77b9ab260c351b7da381f2adf2c307d")
