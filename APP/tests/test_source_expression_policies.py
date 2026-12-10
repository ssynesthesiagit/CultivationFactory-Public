"""Every reviewed expression policy still binds the built rules text.

A policy quotes its granting record and each fact's source with the full sha256
of that rules text. A rebuild that moves a text and leaves a policy behind makes
the native compiler reject the policy; this names the file before a fight does.
"""
import json

import pytest

from combat.source_expressions import POLICIES, RULES_TEXT, validate_policy

PATHS = sorted(POLICIES.glob("*.json"))


def test_the_policies_folder_is_found():
    assert PATHS


@pytest.mark.parametrize("path", PATHS, ids=lambda path: path.name)
def test_policy_binds_the_built_rules_text(path):
    texts = json.loads(RULES_TEXT.read_text(encoding="utf-8"))
    # Raises ValueError when the granting record or any fact no longer matches its text.
    assert isinstance(validate_policy(json.loads(path.read_text(encoding="utf-8")), texts), dict)
