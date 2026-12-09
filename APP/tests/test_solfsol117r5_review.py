"""Orphan Snipe routes and complete nested Daybreak text in persisted Tables."""
import pytest

from combat.factory_compiler import compile_character
from combat.tabletop import auto_buttons
from tests.h1_support import sheet
from tests.hunt36_support import LEFT, RIGHT, act, fight, reload, send, turn
from tests.equipment_readiness import ready_table_weapon
from tests.test_barrage_hits import helpers
from tests.test_solfsol117_review import hits, choose

TRAINING = 'TAL_SNIPER_SNIPER_TRAINING'
SEAL = 'tianxia.talent.radiance.daybreak_seal'




def assert_seal_text(text):
    assert 'typed_executor' not in text and 'GM-only' not in text and 'block_if_marked' not in text
    for expected in ('Dawnmark', '2 cultivation points (your Path resource)', 'Constitution saving throw', 'Failed save:',
                     'cannot regain hit points', 'or gain Temporary HP', 'Successful save:',
                     'until the start of your next turn', 'Unclean', 'Disadvantage', 'undead'):
        assert expected in text




@pytest.mark.parametrize('missing', ['parent', 'loadout', 'owner', 'modifier'])
def test_missing_replacement_retains_variant(missing):
    from combat.ext.attack_modifiers import settings
    from combat.gate2_runtime_models import ActionDefinition
    NULL = 'TAL_VOID_NULLIFYING_STRIKE'
    IRON = 'tianxia.path.body_refining.feature.iron_fist'
    bundle = compile_character(sheet([NULL, IRON], cl=5), actor_id=LEFT)
    actions = [ActionDefinition.model_validate(a) for a in bundle['action_catalog']
               if not a['parameters'].get('attack_modifier_setting')]
    variant = next(a for a in actions if a.parameters.get('typed', {}).get('attack_modifier_variant'))
    parent_id = variant.parameters['typed']['attack_modifier_variant']
    parent = next(a for a in actions if a.source_definition_id == parent_id)
    if missing == 'parent':
        actions.remove(parent)
    elif missing == 'loadout':
        parent.parameters['typed'].pop('attack_modifier_loadout')
    elif missing == 'modifier':
        for group in parent.parameters['typed']['attack_modifier_loadout']:
            group['id'] = 'future.unrelated'
    else:
        actions[actions.index(parent)] = parent.model_copy(update={'owner_id': RIGHT})
    settings(actions)
    assert not variant.parameters['typed'].get('attack_modifier_variant')


def test_plain_nested_effect_text_includes_save_outcomes():
    from combat.ext.paid_hit import effect_text
    text = effect_text([{'type': 'future_wrapper', 'evidence': 'Only when eligible.', 'effects': [
        {'type': 'save', 'evidence': 'Make a Dexterity saving throw.',
         'on_fail': [{'evidence': 'Lose 10 feet of Speed.'}],
         'on_success': [{'evidence': 'Keep your Speed.'}]}]}])
    assert text == ('Only when eligible. Make a Dexterity saving throw. '
                    'Failed save: Lose 10 feet of Speed. Successful save: Keep your Speed.')
