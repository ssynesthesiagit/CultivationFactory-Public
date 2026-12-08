"""OBJSUMMON1 regressions: the retyped Spear-Light Infusion Intent and Weapon Hymn rows.

Printed text (pinned Bible, APP/authority/bible/):

- 02_aspects_of_the_dao/68_spear.md:65 -- "Spear-Light Infusion (Bonus Action, Conc 1 min,
  1 Resource): Infuse your Spear so 1/turn hits count as magical, apply Spear Intent, and add
  +1d6 Piercing/Force (2d6 CL 11, 3d6 CL 17)."  Spear Intent itself (same file, line 23):
  "Lasts until the start of your next turn (1 per creature)".
- 02_aspects_of_the_dao/48_music.md:53 -- "Weapon Hymn (Bonus Action, Touch or 30 ft, 1 min,
  1 CP): Tune up to PB weapons, unarmed strikes, or natural weapons (including your own or
  allies') so they hum with harmonic Qi--dealing +1d6 Thunder or Psychic (+1d8 CL 5, +2d6 CL 11)
  and counting as magical."

The counts-as-magical clause and Weapon Hymn's up-to-PB-weapons count have no live form and stay
riders (listed in the OBJSUMMON1 report); these tests cover only the clauses typed here.
"""

import copy
import json
from functools import lru_cache
from pathlib import Path
from types import SimpleNamespace

from combat import typed_executor as te
from combat.factory_compiler import compile_character
from combat.gate2_runtime_models import ActionIntent
from tests.h1_support import FOE as H1_FOE
from tests.test_auto_support import ME, _engine
from tests.test_zones import SHEET

ROOT = Path(__file__).resolve().parents[1]
AUTH = json.loads((ROOT / 'authority/Tianxia_Typed_Mechanics_Authority_R1.json').read_text())['mechanics']
ALLY = "actor:factory.obj_summon_ally"


@lru_cache(maxsize=None)
def _compiled(key, item_id, cl=10):
    sphere = AUTH[key]['sphere_id']
    bases = [k for k, v in AUTH.items() if v.get('sphere_id') == sphere and v.get('kind') == 'base_ability']
    return compile_character({**SHEET,
        'equipment': [{'starting_kit': {'items': [{'item_id': item_id, 'quantity': 1}]}}],
        'identity': {**SHEET['identity'], 'cultivation_level': cl},
        'ability_scores_and_statistics': {**SHEET['ability_scores_and_statistics'], 'technique_save_dc': 50,
            'technique_attack_bonus': 40, 'primary_resource': {'name': 'Qi', 'maximum': 100}},
        'spheres_and_talents': {'sphere_record_ids': [sphere],
            'learned_talent_record_ids': list(dict.fromkeys([*bases, key]))}}, actor_id=ME)


def _fight(key, item_id, cl=10):
    bundle = copy.deepcopy(_compiled(key, item_id, cl))
    engine = _engine(bundle, foe_at=(4, 6))
    me, foe = engine.state.actors[ME], engine.state.actors[H1_FOE]
    foe.maximum_hp = foe.current_hp = 2000
    foe.armor_class = -50
    return engine, me, foe


def _cast(engine, name, actor=ME, target=None, contains=''):
    candidates = [c for c in engine.legal_candidates() if name in c.display_name and contains in c.display_name
                  and (target is None or target in c.target_ids)]
    assert candidates, (name, contains, actor)
    pos = engine.state.actors[H1_FOE].position
    chosen = min(candidates, key=lambda c: (len(c.display_name),
        0 if c.destination is None else abs(c.destination.x - pos.x) + abs(c.destination.y - pos.y)))
    engine.execute_intent(ActionIntent(intent_id='obj-summon', decision_id=chosen.decision_id,
        candidate_id=chosen.candidate_id, state_version=chosen.state_version,
        actor_id=getattr(actor, 'entity_id', actor),
        target_ids=chosen.target_ids, destination=chosen.destination))


def _ready(engine, actor):
    engine.state.current_actor_id = actor.entity_id
    if actor.entity_id in engine.state.initiative_order:
        engine.state.current_slot_index = engine.state.initiative_order.index(actor.entity_id)
    actor.action_available = actor.bonus_action_available = actor.reaction_available = True


def _hit(engine, actor, foe, name, target, contains=''):
    """Take one attack, re-readying and retrying until it lands. A natural 1 misses whatever the
    AC, so a single attempt would make the test depend on the fight seed; the mark/bonus gates
    this file proves are per turn, not per attempt."""
    for _attempt in range(10):
        _ready(engine, actor)
        before = foe.current_hp
        _cast(engine, name, actor=actor, target=target, contains=contains)
        if foe.current_hp < before:
            return
    raise AssertionError((name, 'never hit', actor.entity_id))


def test_spear_light_infusion_applies_spear_intent_on_first_hit_only():
    """68_spear.md:65/:23: the infused spear's first hit each turn applies Spear Intent; a second
    hit that turn does not re-apply it."""
    engine, me, foe = _fight('TAL_SPEAR_SPEAR_LIGHT_INFUSION', 'tianxia.mortal.weapon.qiang', cl=10)
    _cast(engine, 'Spear-Light Infusion')
    assert not te.bears_mark(foe, ME, 'Spear Intent')  # infusing alone marks nobody
    _hit(engine, me, foe, 'Qiang (Spear) attack', H1_FOE)
    assert te.bears_mark(foe, ME, 'Spear Intent')
    engine._remove_condition(foe, te.mark_condition_id('Spear Intent', ME), 'test:strip_intent')
    assert not te.bears_mark(foe, ME, 'Spear Intent')
    # the spear's own hit pushes 10 ft; put the foe back in reach for the second hit of the same turn
    foe.position = me.position.model_copy(update={'x': me.position.x + 1})
    _hit(engine, me, foe, 'Qiang (Spear) attack', H1_FOE)
    assert not te.bears_mark(foe, ME, 'Spear Intent')


def test_ally_applied_bonus_with_no_ally_named_is_carried_by_nobody():
    """48_music.md:53: the hymn tunes an ally's weapon. An ally-applied on-hit row used with no ally
    named must not hand its bonus to the caster (the mis-targeted use gets nothing)."""
    caster = object()
    assert te._on_hit_holder(SimpleNamespace(actor=caster, target=None), {'applies_to': 'ally'}) is None
    assert te._on_hit_holder(SimpleNamespace(actor=caster, target=None), {'applies_to': 'target'}) is caster


def test_weapon_hymn_thunder_rides_the_allys_weapon_hit_once_per_turn():
    """48_music.md:53: hymn tuned on an ally's weapon adds its Thunder dice to that ally's hit,
    once per turn; the caster's own hits never spend it."""
    engine, me, foe = _fight('tianxia.talent.music.weapon_hymn', 'tianxia.mortal.weapon.jian', cl=1)
    ally = me.model_copy(deep=True)
    ally.entity_id = ALLY
    ally.position = ally.position.model_copy(update={'y': 7})
    engine.state.actors[ALLY] = ally
    engine.typed_actor_ids.add(ALLY)
    engine.state.initiative_order.insert(engine.state.initiative_order.index(ME) + 1, ALLY)
    engine.typed_reaction_rows.setdefault(ALLY, [])
    engine.typed_passive_rows.setdefault(ALLY, [])

    _cast(engine, 'Weapon Hymn', target=ALLY, contains='Thunder')
    assert any(m.target_field == 'typed_on_hit' for m in ally.modifiers.values())  # the ally carries it
    assert not any(m.target_field == 'typed_on_hit' for m in me.modifiers.values())

    def hymn_rolls():
        # only the hymn's own packet (its source id names weapon_hymn), never the sword's damage roll
        return [r for r in engine.rolls if r.reason.startswith('DAMAGE:') and 'weapon_hymn' in r.reason]

    assert hymn_rolls() == []
    _hit(engine, ally, foe, 'Jian (Straight Sword) attack', H1_FOE)
    assert len(hymn_rolls()) == 1
    _hit(engine, ally, foe, 'Jian (Straight Sword) attack', H1_FOE)  # a second hit on the same turn
    assert len(hymn_rolls()) == 1
