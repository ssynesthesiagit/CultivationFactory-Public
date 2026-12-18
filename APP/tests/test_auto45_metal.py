"""Actual recipients, post-save seal choices and mixed filings saves."""
import json
from pathlib import Path

import pytest
from combat.typed_executor import condition_rules
from tests.auto_worker1_support import ALLY, LEFT, RIGHT, fight, act, reload, action_sender
from tests.auto_worker1_support import cell_send, turn
H = 'tianxia.talent.metal.heavenly_needle_sutra'
N = 'tianxia.talent.metal.control_magnetism_resonance_arts#meridian_nail'
C = 'tianxia.talent.metal.control_magnetism_resonance_arts#iron_filings_cloud'
POOL = 'resource:core.qi'
ROOT = Path(__file__).resolve().parents[1]
AUTH = json.loads((ROOT / 'authority/Tianxia_Typed_Mechanics_Authority_R1.json').read_text())['mechanics']

def settle(send, picker=None):
    answers, prompts = ([], [])
    for _ in range(20):
        result = send(answers)
        if result['status'] != 'REACTION_REQUIRED':
            assert result['status'] == 'COMMITTED', result
            return (result, prompts)
        p = result['reaction']
        prompts.append(p)
        choice = p.get('choice') or {}
        ids = [o['id'] for o in choice.get('options', [])]
        chosen = picker(p) if picker else ids[:max(1, choice.get('minimum', 1))]
        decline = not chosen and choice.get('allow_decline', True)
        answers.append({**p['context'], 'selection': 'DECLINE' if decline else 'USE', 'option_ids': chosen})
    raise AssertionError('too many choices')

def blocked(e, aid):
    return any((r.get('no_reactions') for r in condition_rules(e.state.actors[aid])))

@pytest.mark.parametrize('ai', [False, True])
def test_heavenly_selects_actual_recipient_and_seal(tmp_path, ai):
    c, t, m = fight(tmp_path, [H], cl=15)

    def pick(p):
        source = p['context']['reaction_source_id']
        if source == 'choice:needle.beauty_targets':
            return [RIGHT]
        if source.startswith('choice:needle.effect_choices'):
            return ['Speed reduced by 15 feet']
        return [p['choice']['options'][0]['id']]
    _, prompts = settle(action_sender(c, t, m, 'Heavenly Needle Sutra', ai=ai, target_id=RIGHT), pick)
    e = reload(c, m)
    assert [v.actor_id for v in e.events if v.event_type == 'SAVE_ROLLED'] == [RIGHT]
    if ai:
        # An automatic seat answers its own choices: the data names no preference,
        # so the controller takes the first offered seal, "Cannot take Reactions",
        # and this test's picker is never asked on that seat.
        assert blocked(e, RIGHT) and (not blocked(e, LEFT))
        assert e._effective_speed(e.state.actors[RIGHT]) == 30
    else:
        assert (not blocked(e, RIGHT)) and (not blocked(e, LEFT))
        assert e._effective_speed(e.state.actors[RIGHT]) == 15
    assert e.state.actors[LEFT].resources[POOL] == 98
    if not ai:
        assert any(('Visitor failed' in str(p) for p in prompts))
    if ai:
        c.set_controller_mode(m, actor_id=LEFT, controller_mode='MANUAL')
    turn(t, m, RIGHT)
    turn(t, m, LEFT)
    e = reload(c, m)
    assert not blocked(e, RIGHT) and e._effective_speed(e.state.actors[RIGHT]) == 30

def test_heavenly_seals_each_failed_recipient(tmp_path):
    witness = 'actor:factory.auto111-witness'
    c, t, m = fight(tmp_path, [H], cl=15, extra_witness=True, witness_team='team:opponents')

    def pick(p):
        source = p['context']['reaction_source_id']
        if source == 'choice:needle.beauty_targets':
            return [RIGHT, witness]
        if source.startswith('choice:needle.effect_choices'):
            return ['Speed reduced by 15 feet']
        return [p['choice']['options'][0]['id']]
    settle(lambda a: act(t, m, 'Heavenly Needle Sutra', a, target_id=RIGHT), pick)
    e = reload(c, m)
    assert {v.actor_id for v in e.events if v.event_type == 'SAVE_ROLLED'} == {RIGHT, witness}
    assert e._effective_speed(e.state.actors[RIGHT]) == 15
    assert e._effective_speed(e.state.actors[witness]) == 15
    assert (not blocked(e, RIGHT)) and (not blocked(e, witness)) and (not blocked(e, LEFT))

@pytest.mark.parametrize('cl', [5, 15])
def test_heavenly_chosen_seal_applies_at_any_cl(tmp_path, cl):
    c, t, m = fight(tmp_path, [H], cl=cl)

    def pick(p):
        source = p['context']['reaction_source_id']
        if source == 'choice:needle.beauty_targets':
            return [RIGHT]
        if source.startswith('choice:needle.effect_choices'):
            return ['Speed reduced by 15 feet']
        return [p['choice']['options'][0]['id']]
    settle(lambda a: act(t, m, 'Heavenly Needle Sutra', a, target_id=RIGHT), pick)
    e = reload(c, m)
    assert e._effective_speed(e.state.actors[RIGHT]) == 15 and (not blocked(e, RIGHT))

def test_heavenly_success_only_takes_half_damage(tmp_path):
    c, t, m = fight(tmp_path, [H], cl=15, left_save_dc=-100)
    _, prompts = settle(lambda a: act(t, m, 'Heavenly Needle Sutra', a, target_id=RIGHT), lambda p: [RIGHT])
    e = reload(c, m)
    assert not any(p['context']['reaction_source_id'].startswith('choice:needle.effect_choices') for p in prompts)
    assert 0 < 1000 - e.state.actors[RIGHT].current_hp < 40 and (not blocked(e, RIGHT))

@pytest.mark.parametrize('ai', [False, True])
def test_meridian_choice_occurs_on_actual_hit_and_expires(tmp_path, ai):
    c, t, m = fight(tmp_path, [N], left_attack_bonus=100)
    _, prompts = settle(action_sender(c, t, m, 'Meridian Nail', ai=ai, target_id=RIGHT), lambda p: ['Reduce Speed'] if any((o['id'] == 'Reduce Speed' for o in p['choice']['options'])) else [p['choice']['options'][0]['id']])
    e = reload(c, m)
    assert e._effective_speed(e.state.actors[RIGHT]) == 20
    if not ai:
        assert any(('Visitor' in str(p) for p in prompts))
    if ai:
        c.set_controller_mode(m, actor_id=LEFT, controller_mode='MANUAL')
    turn(t, m, RIGHT)
    turn(t, m, LEFT)
    assert reload(c, m)._effective_speed(reload(c, m).state.actors[RIGHT]) == 30

def test_filings_mixed_saves_each_rolls_its_own_save(tmp_path):
    # Recipients are hostiles only (Bible 46_metal.md:65), so the mixed pair is
    # two opponents: RIGHT (Dex +102, always beats DC 100) succeeds while the
    # witness (Dex +2) fails; each save resolves on its own roll.
    witness = 'actor:factory.auto111-witness'
    c, t, m = fight(tmp_path, [C], cl=10, right_score=214, extra_witness=True,
                    witness_team='team:opponents', witness_position={'x': 5, 'y': 6},
                    positions={LEFT: {'x': 3, 'y': 6}, RIGHT: {'x': 6, 'y': 6}})

    def pick(p):
        choice = p.get('choice', {})
        ids = [o['id'] for o in choice.get('options', [])]
        if p['context']['reaction_source_id'] == 'choice:needle.area_recipients':
            return ids[:choice.get('maximum', len(ids))]
        return ids[:choice.get('minimum', 1)]

    settle(cell_send(t, m, 'Iron Filings Cloud', (4, 6)), pick)
    e = reload(c, m)
    save = [v for v in e.events if v.event_type == 'SAVE_ROLLED']
    # Exactly one roll per recipient: RIGHT's floor (1 + 102) clears DC 100 and
    # the witness's ceiling (20 + 2) cannot, so both outcomes are roll-proof.
    assert len(save) == 2
    assert {v.actor_id: v.payload['success'] for v in save} == {RIGHT: True, witness: False}

def test_filings_all_success_still_pays_cast_cost(tmp_path):
    # No filings ground exists to assert on any more (the bare save replaced the
    # stripped filings_ground reader); what this check can still prove is that
    # an all-success cast still pays its cost.
    c, t, m = fight(tmp_path, [C], left_save_dc=-100, positions={LEFT: {'x': 3, 'y': 6}, RIGHT: {'x': 6, 'y': 6}})

    def pick(p):
        choice = p.get('choice', {})
        ids = [o['id'] for o in choice.get('options', [])]
        if p['context']['reaction_source_id'] == 'choice:needle.area_recipients':
            return ids[:choice.get('maximum', len(ids))]
        return ids[:choice.get('minimum', 1)]

    settle(cell_send(t, m, 'Iron Filings Cloud', (4, 6)), pick)
    e = reload(c, m)
    # DC -100 makes the save succeed on any roll; pin that precondition so the
    # cost assert below is really about an all-success cast.
    saves = {v.actor_id: v.payload['success'] for v in e.events if v.event_type == 'SAVE_ROLLED'}
    assert saves[RIGHT] is True
    assert e.state.actors[LEFT].resources[POOL] == 98

def test_filings_recipients_are_hostiles_only_so_the_caster_takes_no_damage(tmp_path):
    # Bible 46_metal.md:65 prints enemies taking the damage; the choice block
    # (Burial of the Nameless Army pattern) must never offer the caster or an
    # ally, even when the player accepts the default selection whole.
    positions = {LEFT: {'x': 3, 'y': 6}, ALLY: {'x': 4, 'y': 6}, RIGHT: {'x': 6, 'y': 6}}
    c, t, m = fight(tmp_path, [C], ally=[], positions=positions)
    before = {aid: reload(c, m).state.actors[aid].current_hp for aid in (LEFT, ALLY, RIGHT)}
    offered = []

    def pick(p):
        ids = [o['id'] for o in p.get('choice', {}).get('options', [])]
        if p['context']['reaction_source_id'] == 'choice:needle.area_recipients':
            offered.append(ids)
            return ids
        return ids[:max(1, p.get('choice', {}).get('minimum', 1))]

    settle(cell_send(t, m, 'Iron Filings Cloud', (4, 6)), pick)
    e = reload(c, m)
    assert offered and all(LEFT not in ids and ALLY not in ids for ids in offered), offered
    assert [v.actor_id for v in e.events if v.event_type == 'SAVE_ROLLED'] == [RIGHT]
    assert e.state.actors[LEFT].current_hp == before[LEFT]
    assert e.state.actors[ALLY].current_hp == before[ALLY]
    assert e.state.actors[RIGHT].current_hp < before[RIGHT]

def test_needle_flick_no_activity_does_not_penalize_unrelated_checks(tmp_path):
    c, t, m = fight(tmp_path, ['TAL_METAL_NEEDLE_FLICK'], left_attack_bonus=100)
    settle(lambda a: act(t, m, 'Needle Flick', a, target_id=RIGHT))
    e = reload(c, m)
    assert not any((r.get('check_mode') or r.get('concentration_mode') for r in condition_rules(e.state.actors[RIGHT])))

def test_needle_flick_penalty_consumes_only_on_next_actual_concentration_save(tmp_path):
    c, t, m = fight(tmp_path, ['TAL_METAL_NEEDLE_FLICK'], right_talents=['tianxia.talent.poison.core_venom_formulas_cultivation_severing_toxin#miasma_form'], right_score=50, left_attack_bonus=100, prepare=[{'type': 'damage', 'flat': 1, 'damage_types': ['fire'], 'applies_to': 'target'}])
    turn(t, m, RIGHT)
    settle(lambda a: act(t, m, 'Miasma Form', a))
    turn(t, m, LEFT)
    settle(lambda a: act(t, m, 'Needle Flick', a, target_id=RIGHT))
    e = reload(c, m)
    assert e.state.actors[RIGHT].concentration is not None
    assert any((r.get('concentration_mode') == 'DISADVANTAGE' for r in condition_rules(e.state.actors[RIGHT])))
    for _ in range(2):
        settle(lambda a: act(t, m, 'Prepare', a, target_id=RIGHT))
    e = reload(c, m)
    saves = [v for v in e.events if v.event_type == 'SAVE_ROLLED' and v.source_definition_id == 'system:combat.concentration']
    assert [v.payload['mode'] for v in saves] == ['NORMAL', 'DISADVANTAGE', 'NORMAL']
    assert not any((r.get('concentration_mode') for r in condition_rules(e.state.actors[RIGHT])))


def _damage_rows(node):
    if isinstance(node, dict):
        if node.get('type') == 'damage':
            yield node
        for value in node.values():
            yield from _damage_rows(value)
    elif isinstance(node, list):
        for value in node:
            yield from _damage_rows(value)


def test_meridian_nail_prints_three_d8_plus_key_modifier():
    """The printed hit the Metal talent promises: `3d8 + key mod` Piercing (bible 46_metal.md line 66).

    The engine test above only watches the seal choices, so a silent edit to the damage
    (or to the key-ability bonus) would have changed the attack without any test saying so.
    """
    hits = list(_damage_rows({'e': AUTH[N]['effects']}))
    assert len(hits) == 1, hits
    hit = hits[0]
    assert hit['dice']['count'] == 3 and hit['dice']['sides'] == 8
    assert hit['dice']['bonus'] is None and hit['dice']['bonus_formula'] == 'key_ability_modifier'
    assert hit['damage_types'] == ['piercing']


def test_iron_filings_cloud_prints_three_d8_slashing_in_a_fifteen_foot_aspect():
    """`3d8` Slashing, 15-ft radius, 60 ft (bible 46_metal.md line 65)."""
    cloud = AUTH[C]
    assert cloud['area']['shape'] == 'sphere' and cloud['area']['size_ft'] == 15
    assert cloud['area']['centered_on_self'] is False and cloud['range'] == {'kind': 'feet', 'feet': 60}
    (damage,) = list(_damage_rows(cloud['effects']))
    assert damage['damage_types'] == ['slashing']
    assert damage['dice']['count'] == 3 and damage['dice']['sides'] == 8
