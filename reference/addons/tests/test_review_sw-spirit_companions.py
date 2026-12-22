"""Printed-text regressions for Spirit Companions, Stars, and Sword."""
import copy
import json
from functools import lru_cache
from pathlib import Path

import pytest

from combat import typed_executor as te, typed_reactions as tr, zones
from combat.factory_compiler import compile_character
from tests.h1_support import FOE as H1_FOE
from combat.gate2_runtime_models import ActionIntent
from tests.test_auto_support import ME, _engine
from tests.test_zones import SHEET

ROOT = Path(__file__).resolve().parents[1]
AUTH = json.loads((ROOT / 'authority/Tianxia_Typed_Mechanics_Authority_R1.json').read_text())['mechanics']
P, S, W = 'tianxia.talent.spirit_companions.', 'tianxia.talent.stars.', 'TAL_SWORD_'


@lru_cache(maxsize=None)
def _compiled(key, cl=20, dc=50, extra=()):
    sphere = AUTH[key]['sphere_id']
    bases = [k for k, v in AUTH.items() if v.get('sphere_id') == sphere and v.get('kind') == 'base_ability']
    return compile_character({**SHEET,
        'equipment': [{'starting_kit': {'items': [{'item_id': 'tianxia.mortal.weapon.jian', 'quantity': 1}]}}],
        'identity': {**SHEET['identity'], 'cultivation_level': cl},
        'ability_scores_and_statistics': {**SHEET['ability_scores_and_statistics'], 'technique_save_dc': dc,
            'technique_attack_bonus': 40, 'primary_resource': {'name': 'Qi', 'maximum': 100}},
        'spheres_and_talents': {'sphere_record_ids': [sphere],
            'learned_talent_record_ids': list(dict.fromkeys([*bases, key, *extra]))}}, actor_id=ME)


def _fight(key, cl=20, dc=50, foe_at=(4, 6), extra=()):
    b = copy.deepcopy(_compiled(key, cl, dc, tuple(extra))); e = _engine(b, foe_at=foe_at)
    me, foe = e.state.actors[ME], e.state.actors[H1_FOE]
    foe.maximum_hp = foe.current_hp = 2000; foe.armor_class = -50
    me.resources['resource:core.martial_focus'] = 1
    return b, e, me, foe


def _cast(e, name, at=None, target=None, contains=''):
    cs = [c for c in e.legal_candidates() if name in c.display_name and contains in c.display_name
        and (at is None or c.destination and (c.destination.x, c.destination.y) == at)
        and (target is None or target in c.target_ids)]
    assert cs, (name, contains, at, target)
    pos = e.state.actors[H1_FOE].position
    c = min(cs, key=lambda c: (len(c.display_name), 0 if c.destination is None else abs(c.destination.x-pos.x)+abs(c.destination.y-pos.y)))
    e.execute_intent(ActionIntent(intent_id='review', decision_id=c.decision_id, candidate_id=c.candidate_id,
        state_version=c.state_version, actor_id=ME, target_ids=c.target_ids, destination=c.destination))


def _cond(actor, slug):
    return [c for c in actor.conditions.values() if c.condition_id == 'condition:typed.' + slug]


def _rolls(e, prefix):
    return [r for r in e.rolls if r.reason.startswith(prefix)]


def _mark(e, foe, name):
    e._apply_condition(foe, te.mark_condition_id(name, ME), 'test:mark', ME, expires_on='UNTIL_REMOVED')


def _ally(e, me):
    ally = me.model_copy(deep=True); ally.entity_id = 'review:ally'
    ally.position = ally.position.model_copy(update={'y': 7}); e.state.actors[ally.entity_id] = ally
    return ally






# Guardian Spirit Posture and Spirit Recall command the Bonded Spirit (rider lane C9, 2026-09-30: "When your bonded spirit is within
# 10 feet of you or a protected ally", "call a bonded spirit within 60 feet"): the character now needs one on the map.
BONDED = (P+'covenant_spirit', P+'battle_manifestation')


def _spirit(e):
    return next(a for a in e.state.actors.values() if a.summon and a.summon['owner'] == ME)






@pytest.mark.parametrize('cl,count', [(1, 1), (5, 2), (11, 3), (17, 4)])
def test_starbolt_damage_scales_and_mark_expires(cl, count):
    _, e, me, foe = _fight('STARS_BASE_STARBOLT', cl=cl); _cast(e, 'Starbolt')
    # The owner's edited Starbolt adds the Path key modifier (CON 14 here).
    roll = _rolls(e, 'DAMAGE:')[0]
    assert roll.expression == f'{count}d8+2'
    assert roll.total == sum(roll.dice) + 2
    assert te.bears_mark(foe, ME, 'Stellar Mark')
    e.end_turn(); e.end_turn(); te.expire_marks(e)
    assert not te.bears_mark(foe, ME, 'Stellar Mark')














































def test_life_severing_blocks_temporary_hp_and_reduces_healing():
    _, e, me, foe = _fight(W+'LIFE_SEVERING_SWORD'); _cast(e, 'Sword Beyond Hand', contains='Life-Severing Sword')
    assert _cond(foe, 'no_temp_hp')
    # Sword Beyond Hand places this owner's Sword Intent on the same hit.
    # The additional printed choice defaults to halving for an automatic actor.
    assert te.bears_mark(foe, me.entity_id, 'Sword Intent')
    assert te._reduced_healing(e, foe, 20) == 10
    e._grant_temp_hp(foe, 20, 'test:temporary_hp', ME); assert foe.temporary_hp == 0
    e.end_turn(); e.end_turn()
    assert te._reduced_healing(e, foe, 20) == 20
    e._grant_temp_hp(foe, 20, 'test:temporary_hp', ME); assert foe.temporary_hp == 20


@pytest.mark.parametrize('dc', [-50, 50])
def test_fatal_strike_healing_and_reaction_save_branches(dc):
    _, e, _, foe = _fight(W+'FATAL_STRIKE', dc=dc); foe.current_hp = 900; _mark(e, foe, 'Sword Intent')
    # The printed trigger is a qualifying hit, not a pre-hit action modifier.
    # The bare engine chooses its on-hit payment automatically; table prompts
    # and persisted payment are covered by test_a2_sword_second_pass.py.
    assert not any('Fatal Strike' in c.display_name for c in e.legal_candidates())
    _cast(e, 'Sword Beyond Hand')
    assert _cond(e.state.actors[ME], 'sword_fatal_strike_used')
    assert _cond(foe, 'reaction_denied')
    assert te._reduced_healing(e, foe, 20) == (0 if dc > 0 else 10)
    e.end_turn(); e.end_turn()
    assert not _cond(foe, 'reaction_denied') and te._reduced_healing(e, foe, 20) == (0 if dc > 0 else 10)
    e.end_turn(); assert te._reduced_healing(e, foe, 20) == 20
