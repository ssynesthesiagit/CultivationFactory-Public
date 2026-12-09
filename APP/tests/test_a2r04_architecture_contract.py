"""Keep the F5 inherited documentation repairs in the discoverable contract."""

from tests.hook_docs import catalogue
import ast
from pathlib import Path
import re

import pytest


COMBAT = Path(__file__).resolve().parents[1] / 'combat'
EXT = COMBAT / 'ext'


@pytest.mark.parametrize('module,consumer,helper', [
    ('fate_riders', 'fate_insights', 'fate_die'),
    ('water_map', 'water_return', 'extinguish'),
    ('activation_payments', 'foundations3', 'prior_generated_units'),
    ('athletics_grip_lungs', 'athletics', 'owns'),
    ('iron_oath_generation', 'foundation_combat', 'conscious_for_guarding_iron'),
])
def test_shared_contract_names_the_consumer_and_public_helper(module, consumer, helper):
    path = EXT / f'{module}.py'
    # A shared helper may have been folded into the engine module that owns its concept.
    source = path.read_text() if path.exists() else (COMBAT / f'{module}.py').read_text()
    doc = ast.get_docstring(ast.parse(source)) or ''
    assert 'shared' in doc.lower()
    assert consumer in doc
    assert helper in doc


def test_interception_contract_is_in_the_discoverable_hook_documentation():
    doc = catalogue()
    contract = doc.split('  attack_target_interception(', 1)[1].split('  stealth_search_mode(', 1)[0]
    for term in ('engine, attacker, target, source_id, intent, index', 'dict | None',
                 'source_id', 'recipient_object_id', 'condition_instance_id',
                 'default-inert', 'leaves the original attack intact', 'perception'):
        assert term in contract


@pytest.mark.parametrize('hook', ['shared_space', 'pass_through_stop', 'cover_miss_recipient'])
def test_athletics_hooks_document_their_default_inert_contract(hook):
    doc = catalogue()
    entry = re.search(rf'(?ms)^  {hook}\(.*?(?=^  [a-z][a-z0-9_]*\(|\Z)', doc)
    assert entry is not None
    assert 'None' in entry.group()
    assert 'default-inert' in entry.group()


def test_reaction_completed_documents_one_checkpoint_for_receipts_and_rerolls():
    """The Echoes step subscribes to ``reaction_completed``; its contract must be discoverable.

    Without the entry a plug-in can attach at payment or dispatch completion twice, and nothing tells a
    reader that a choice pause rolls the transaction back or that no subscriber leaves the fight unchanged.
    """
    doc = catalogue()
    entry = re.search(r'(?ms)^  reaction_completed\(.*?(?=^  [a-z][a-z0-9_]*\(|\Z)', doc)
    assert entry is not None, 'document the reaction_completed hook in the discoverable contract'
    contract = ' '.join(entry.group().split())
    for term in ('reaction_completed(engine, actor, source_definition_id)',
                 'REACTION_RESOLVED', 'd20_rewrite.py', "after a Reaction's numeric result",
                 'never at its payment', 'roll back', 'no subscribers', 'Default-inert'):
        assert term in contract, f'the reaction_completed contract must describe {term!r}'
