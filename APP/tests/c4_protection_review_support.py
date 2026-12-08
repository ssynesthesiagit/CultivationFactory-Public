"""Shared prompt-loader fixture for the C4 review tests and the brute tests.

Copied verbatim from the donor test module moved to reference/addons/tests,
so its importers keep the same autouse fixture contract without importing a
moved test module. Used by the brute, dominoes, path-step and sovereign
review test modules.
"""
import json
import pytest


@pytest.fixture(autouse=True)
def inherited_prompt_loader():
    """Keep the imported fixture contract while exercising round20's real loader."""
    from combat import tabletop_service
    from tests.h1_support import ROOT
    rules = json.loads((ROOT / "authority/typed_mechanics/rules_text.json").read_text())
    assert tabletop_service._rules_texts() == rules
