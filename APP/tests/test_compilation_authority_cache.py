from __future__ import annotations

import copy
import json
import os


def _assert_plain_containers(value):
    if isinstance(value, dict):
        assert type(value) is dict
        for child in value.values():
            _assert_plain_containers(child)
    elif isinstance(value, list):
        assert type(value) is list
        for child in value:
            _assert_plain_containers(child)


def test_cached_compiler_matches_uncached_authority_and_returns_independent_bundles():
    from combat import factory_compiler
    from tests.factory_character_support import ACTOR, SHEET

    authority = json.loads(factory_compiler.TYPED_AUTHORITY.read_bytes())
    source_before = copy.deepcopy(authority)
    expected = factory_compiler.compile_character(copy.deepcopy(SHEET), actor_id=ACTOR, typed_authority=authority)
    assert authority == source_before
    first = factory_compiler.compile_character(copy.deepcopy(SHEET), actor_id=ACTOR)
    second = factory_compiler.compile_character(copy.deepcopy(SHEET), actor_id=ACTOR)
    assert first == second == expected
    _assert_plain_containers(first)
    first["actor_template"]["action_ids"].clear()
    first["action_catalog"][0]["display_name"] = "changed by one test"
    first["action_catalog"].append({"test": "only one bundle"})
    assert second == expected
    assert factory_compiler.compile_character(copy.deepcopy(SHEET), actor_id=ACTOR) == expected
