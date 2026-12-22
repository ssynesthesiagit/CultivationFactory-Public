"""Keep the F5 inherited documentation repairs in the discoverable contract."""

from tests.hook_docs import catalogue
import ast
from pathlib import Path
import re

import pytest


EXT = Path(__file__).resolve().parents[1] / 'combat' / 'ext'


@pytest.mark.parametrize('module,consumer,helper', [
    ('fate_riders', 'fate_insights', 'fate_die'),
    ('water_map', 'water_return', 'extinguish'),
    ('prior_event_resources', 'foundations3', 'prior_generated_units'),
    ('athletics_grip_lungs', 'athletics', 'owns'),
    ('iron_oath_generation', 'foundation_combat', 'conscious_for_guarding_iron'),
])
def test_shared_contract_names_the_consumer_and_public_helper(module, consumer, helper):
    doc = ast.get_docstring(ast.parse((EXT / f'{module}.py').read_text())) or ''
    assert 'shared' in doc.lower()
    assert consumer in doc
    assert helper in doc






