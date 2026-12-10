"""General integration contracts behind B3F2's sphere fixes."""
import copy

import pytest

from combat.factory_compiler import _attach, _replacement_summary
from combat.forged import payload














@pytest.mark.parametrize('wrapper', ['delivery_once', 'conditional_delivery'])
def test_replacing_a_nested_save_preserves_damage_and_reports_the_trade(wrapper):
    damage = {'type':'damage', 'flat':7, 'damage_types':['force']}
    mark = {'type':'mark', 'mark':'Test mark'}
    save = {'type':'save', 'ability':'con', 'on_fail':[mark], 'on_success':[]}
    base = [{'type':'attack', 'on_hit':[damage, {'type':wrapper, 'effects':[save]}]}]
    before = copy.deepcopy(base)
    changed = _attach(base, [copy.deepcopy(mark)], 'replace_save')
    assert base == before
    assert changed[0]['on_hit'] == [damage, {'type':wrapper, 'effects':[mark]}]
    summary = _replacement_summary(base, changed, 'replace_save')
    assert summary['reliable'] == [mark] and save in summary['removed']


def test_forge_carries_one_repeated_zone_payload_without_mutating_the_source():
    save = {'type':'save', 'ability':'con', 'on_fail':[{'type':'damage', 'flat':7}],
            'on_success':[{'type':'half_damage'}]}
    source = {'effects':[{'type':'zone', 'triggers':[
        {'event':'entry', 'effects':[save]}, {'event':'turn_start', 'effects':[save]}]}]}
    before = copy.deepcopy(source)
    assert payload(source) == {'effects':save['on_fail'], 'ability':'CON', 'half':True, 'own':[]}
    assert source == before
    source['effects'][0]['triggers'][1]['effects'] = [{'type':'condition','condition':'prone'}]
    assert payload(source)['effects'] == []  # Distinct effects need an explicit choice.






