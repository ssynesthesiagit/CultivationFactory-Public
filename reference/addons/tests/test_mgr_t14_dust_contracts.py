"""Hook-documentation checks cut from APP/tests/test_mgr_t14_dust_contracts.py (ENGINEIN1B)."""

import pytest

from tests.hook_docs import catalogue


@pytest.mark.parametrize('contract', [
    'movement_opening_width(engine, actor)',
    'transit_stop_allowed(engine, actor)',
])
def test_opening_passage_hooks_are_in_the_central_catalog(contract):
    # The Dust rules doc points readers to ext/__init__.py for these general hooks.
    from pathlib import Path
    import ast
    import re
    root = Path(__file__).resolve().parents[1]
    catalog = catalogue()
    assert contract in catalog
    entry = re.split(r'\n  [a-z]', catalog.split(contract, 1)[1], maxsplit=1)[0]
    assert 'pure opt-in' in entry and 'Default-inert' in entry
    rules = (root.parent / 'docs/rules/DUST_CULTIVATOR_NATIVE.md').read_text()
    assert 'combat/ext/__init__.py' in rules
