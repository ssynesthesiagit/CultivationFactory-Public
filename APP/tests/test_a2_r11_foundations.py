"""Lane A2R01: Dragon-Wind, Dream-Mirror and Heaven-Tyrant foundation automation.

Every test drives the real TabletopService through CombatService, answers the
printed prompts, and cold-reloads the committed fight, so what runs is the
shipped ability, not a stand-in. The three foundations share one harness:
the owner's sheet names its Foundation and its own resource pool, the foe
carries a printed-style grapple (a Strength save whose failure Grapples) and
the owner carries a typed escape and a typed strike, so the table-level
triggers (a hit, a miss, a failed save, a grapple escape) are the engine's
own, not a patched one.

Printed text (authority/typed_mechanics/rules_text.json):
- Dragon-Marrow Drive: "the added damage becomes 1d4 + PB, of the attack or
  technique's damage type ... the target chooses a Strength or Dexterity
  saving throw against your Cultivation Save DC. Failed Save: It cannot take
  Reactions until the end of its next turn."
- Storm-Marrow Guard: "after the triggering damage resolves, move 5 feet (10
  feet for thunder, lightning or falling damage) to a legal space without
  provoking opportunity attacks from the triggering creature."
- Wind-Body Step: "Momentum Step's distance becomes 15 feet ... gain
  advantage on the next Athletics or Acrobatics check before the end of turn."
- Sovereign Momentum: "choose two different legal Momentum Conversion options
  instead of one. This does not cost a second Momentum."
- Reflection Cut: "add PB Psychic or Force damage to that later hit or
  damaging effect; the type is chosen when the resource is spent."
- True-Name Witness: "add PB to the roll" before the outcome is known.
- Truth Behind the Mask: "add another PB" against illusion, dream, disguise,
  memory, charm, possession or identity manipulation; on success the witness
  learns one symbolic truth about the source.
- Dream-Mirror Domain: "hostile misses or failed saves against you or an ally
  in the domain also generate your Mirror Trace ... once per round when you
  spend Mirror Trace, increase the numeric benefit by PB."
- Generate Tyrant Form Pulse: "you succeed on a Strength or Constitution
  save/check/contest against hostile forced movement, Prone, Grappled,
  Restrained, or body-suppression pressure."
- Tyrant Blood Surge: "your next qualifying close-range body-bound attack,
  shove, grapple, escape, or Strength-based physical contest has Advantage."
- Imperial Shoulder-Gate: "When you fail a Strength or Constitution
  save/check/contest against ... pressure, ... add 2xPB + your key ability
  modifier to the roll and re-evaluate."
"""
from __future__ import annotations

import json
import zipfile

import pytest
from combat.canonical import canonical_sha256
from combat.factory_compiler import compile_character
from combat.gate2_rolls import DeterministicRollAuthority
from combat.gate5_service import CombatService
from combat.tabletop_service import TabletopService
from tests.h1_support import ROOT, sheet
from tests.table_act_support import act
from tests.worker2_support import (ALLY, FOE, OWNER, candidate, reload,
                                    settle, turn)

DRAGON = 'dragon_wind_vessel_v0_2E'
DREAM = 'dream_mirror_soul_anchor_v0_2B'
TYRANT = 'heaven_tyrant_body_v0_2D'
DRAGON_POOL = 'resource:foundation.dragon_wind_momentum'
TRACE = 'resource:foundation.mirror_trace'
PULSE = 'resource:foundation.tyrant_form_pulse'

MOMENTUM_DRIVE = 'foundation.dragon_wind_vessel_v0_2E.momentum_drive'
MOMENTUM_GUARD = 'foundation.dragon_wind_vessel_v0_2E.momentum_guard'
DRAGON_MARROW_DRIVE = 'foundation.dragon_wind_vessel_v0_2E.dragon_marrow_drive'
STORM_MARROW_GUARD = 'foundation.dragon_wind_vessel_v0_2E.storm_marrow_guard'
GENERATE_MIRROR_TRACE = 'foundation.dream_mirror_soul_anchor_v0_2B.generate_mirror_trace'
FALSE_IMAGE_GUARD = 'foundation.dream_mirror_soul_anchor_v0_2B.false_image_guard'
MIRROR_STEP_REFLEX = 'foundation.dream_mirror_soul_anchor_v0_2B.mirror_step_reflex'

#: The foe's printed-style grapple: a Strength save whose failure Grapples
#: until escape (the 2024 Unarmed Strike Grapple option's own save).
GRAPPLE_SAVE = {'type': 'save', 'ability': 'STR', 'dc': 12, 'applies_to': 'target',
                'on_fail': [{'type': 'condition', 'condition': 'grappled',
                             'applies_to': 'target', 'until_escape': True,
                             'condition_data': {'escape_dc': 14}}],
                'on_success': []}


def _document(foundation, resource_name, stage='Awakened', held=0):
    document = sheet([], cl=15)
    document['foundation'] = {
        'foundation_id': foundation, 'stage': stage,
        'resource': {'name': resource_name,
                     'resource_id': 'tianxia.resource.foundation.' + foundation,
                     'maximum': 1, 'current': held}}
    return document


def _typed_action(name, owner, effects, *, economy='NONE', target_kind='HOSTILE_ENTITY',
                  range_ft=10, source=None, numbers=None):
    source = source or 'action:test.a2r11.' + name.lower().replace(' ', '_')
    base = {'pb': 4, 'key_mod': 3, 'save_dc': 14, 'cl': 15}
    base.update(numbers or {})
    return {'source_definition_id': source, 'display_name': name, 'owner_id': owner,
            'economy': economy, 'resolution_kind': 'TYPED', 'target_kind': target_kind,
            'range_ft': range_ft, 'costs': [],
            'parameters': {'typed': {'effects': effects,
                                     'numbers': base,
                                     'duration': {'kind': 'instant'}, 'riders': []}}}


def _strike(name, owner, *, damage=6, damage_type='FIRE', attack_bonus=100,
               source=None, range_ft=10):
    return _typed_action(name, owner, [
        {'type': 'attack', 'attack_kind': 'unarmed', 'count': 1,
         'on_hit': [{'type': 'damage', 'flat': damage, 'damage_types': [damage_type]}]}],
        economy='ACTION', source=source, range_ft=range_ft,
        numbers={'pb': 4, 'key_mod': 3, 'save_dc': 14, 'cl': 15,
                  'attack_bonus': attack_bonus})


def _condition(engine, actor, condition_id):
    """The actor's held condition row (conditions key by instance)."""
    return next((condition for condition in (actor.conditions or {}).values()
                 if condition.condition_id == condition_id), None)


def _escape(name, owner, *, bonus=100, ability=None, source=None):
    effect = {'type': 'escape_grapple', 'bonus': bonus}
    if ability:
        effect['check_ability'] = ability
        effect['check_skill'] = 'Athletics' if ability == 'STR' else 'Acrobatics'
    return _typed_action(name, owner, [effect], economy='ACTION',
                         target_kind='SELF', source=source)


def _save(name, owner, *, ability='CON', dc=13, on_fail=(), on_success=(), source=None):
    return _typed_action(name, owner, [
        {'type': 'save', 'ability': ability, 'dc': dc, 'applies_to': 'target',
         'on_fail': list(on_fail), 'on_success': list(on_success)}],
        economy='ACTION', source=source)


def _fight(tmp_path, foundation, resource_name, *, stage='Awakened', held=0,
           owner_actions=(), ally_actions=(), foe_actions=(),
           owner_attack_bonus=8, foe_attack_bonus=8, owner_ac=14, foe_ac=14,
           owner_hp=60, foe_hp=60, places=None, owner_flying=False):
    """Three creatures: the Foundation's owner, an ally, and a hostile foe.

    The owner's sheet names its Foundation and its own resource pool; the foe
    carries the printed grapple save and the owner a typed escape and strike,
    both compiled into the real catalog so the table's own code resolves them.
    """
    documents = [_document(foundation, resource_name, stage, held),
                 sheet([], cl=15), sheet([], cl=15)]
    documents[0]['ability_scores_and_statistics']['technique_attack_bonus'] = owner_attack_bonus
    documents[0]['ability_scores_and_statistics']['armor_class']['base_value'] = owner_ac
    documents[0]['ability_scores_and_statistics']['hit_points']['maximum'] = owner_hp
    documents[2]['ability_scores_and_statistics']['technique_attack_bonus'] = foe_attack_bonus
    documents[2]['ability_scores_and_statistics']['armor_class']['base_value'] = foe_ac
    documents[2]['ability_scores_and_statistics']['hit_points']['maximum'] = foe_hp
    ids = [OWNER, ALLY, FOE]
    bundles = [compile_character(doc, actor_id=aid, reaction_plan={'ask': True})
               for aid, doc in zip(ids, documents)]
    if owner_flying:
        bundles[0]['actor_template']['fly_speed_ft'] = 30
    for aid, actions, bundle in ((OWNER, owner_actions, bundles[0]),
                                 (ALLY, ally_actions, bundles[1]),
                                 (FOE, foe_actions, bundles[2])):
        for action in actions:
            if action['display_name'] == 'Grapple Save':
                # Force the initial hostile hold, independently of the seeded
                # save and Tyrant-Blood Frame's Advantage. Its escape DC is 14.
                action['parameters']['typed']['numbers']['save_dc'] = 100
            bundle['action_catalog'].append(action)
            bundle['actor_template']['action_ids'].append(action['source_definition_id'])
        bundle.pop('bundle_sha256', None)
        bundle['bundle_sha256'] = canonical_sha256(bundle)
    for aid, document in zip(ids, documents):
        folder = tmp_path / 'portable_characters' / aid.removeprefix('actor:factory.')
        folder.mkdir(parents=True)
        with zipfile.ZipFile(folder / 'current.zip', 'w') as archive:
            archive.writestr('Tianxia_Owner_Character_Sheet_v1.json', json.dumps(document))
    combat = CombatService(ROOT, tmp_path)
    table = TabletopService(combat, tmp_path)
    places = places or {OWNER: {'x': 3, 'y': 6}, ALLY: {'x': 2, 'y': 6}, FOE: {'x': 4, 'y': 6}}
    arena = combat.factory_arenas(include_retired=True)['battlefield:factory_pillar_arena']
    teams = {aid: ('team:opponents' if aid == FOE else 'team:factory') for aid in ids}
    mid = combat._finish_factory_match(
        bundles, ids, teams, places, arena, [OWNER, ALLY], [FOE],
        control_modes={aid: 'MANUAL' for aid in ids}, match_seed='A2R11',
        display_name='A2R11', maximum_rounds=15)['match_id']
    turn(table, mid, OWNER)
    return combat, table, mid


def _committed(engine, target, *, damage_type=None):
    """The damage events committed against one creature."""
    return [e for e in engine.events if e.event_type == 'DAMAGE_COMMITTED'
            and e.target_ids == (target,)
            and (damage_type is None or e.payload.get('damage_type') == damage_type)]


def _notes(engine, actor, needle):
    """The log lines the table wrote for one actor (notes ride events)."""
    return [e.payload.get('log', '') for e in engine.events
            if e.event_type == 'PASSIVE_TRIGGERED'
            and e.actor_id == actor and needle in str(e.payload.get('log', ''))]


# ===================================================================== Dragon-Wind

def test_momentum_drive_adds_inherited_type_damage(tmp_path):
    """Momentum Drive: after a hit, spend 1 Dragon-Wind Momentum to add PB
    damage of that hit's type (the typed inherit_damage_type seam)."""
    combat, table, mid = _fight(tmp_path, DRAGON, 'Dragon-Wind Momentum', held=1,
                                 owner_actions=[_strike('Strike', OWNER)])
    settle(table, mid, candidate(combat, mid, 'Strike').candidate_id,
           picks={'reaction:typed.' + MOMENTUM_DRIVE: 'first'})
    engine = reload(tmp_path, mid)
    assert engine.state.actors[OWNER].resources[DRAGON_POOL] == 0
    rides = _committed(engine, FOE, damage_type='FIRE')
    assert any(e.payload['hp_damage'] == 4 for e in rides), \
        [e.payload for e in rides]


def test_momentum_guard_reduces_triggering_damage(tmp_path):
    """Momentum Guard: when you take damage, spend 1 Dragon-Wind Momentum to
    reduce that damage by PB + your key ability modifier."""
    combat, table, mid = _fight(tmp_path, DRAGON, 'Dragon-Wind Momentum', held=1,
                                 foe_actions=[_strike('Foe Strike', FOE, damage=20)])
    turn(table, mid, FOE)
    settle(table, mid, candidate(combat, mid, 'Foe Strike', target=OWNER).candidate_id,
           picks={'reaction:typed.' + MOMENTUM_GUARD: 'first'})
    engine = reload(tmp_path, mid)
    assert engine.state.actors[OWNER].resources[DRAGON_POOL] == 0
    hits = _committed(engine, OWNER)
    # The strike's own damage (weapon die + flat) is reduced by the
    # guard's PB 4 + key ability modifier 2 (the owner's compiled numbers).
    assert hits and hits[-1].payload['hp_damage'] \
        == hits[-1].payload['rolled_or_pending_damage'] - 4 - 2, \
        [e.payload for e in hits]


def test_storm_marrow_guard_moves_after_the_guard(tmp_path):
    """Storm-Marrow Guard: after Momentum Guard reduces the triggering damage,
    move 5 feet (10 for thunder damage) without provoking the damaging creature."""
    for damage_type, expected in (('FIRE', 5), ('THUNDER', 10)):
        combat, table, mid = _fight(tmp_path / damage_type.lower(), DRAGON, 'Dragon-Wind Momentum', stage='Refined',
                                     held=1, foe_actions=[_strike('Foe Strike', FOE, damage=20,
                                                                   damage_type=damage_type)])
        turn(table, mid, FOE)
        base = reload(tmp_path / damage_type.lower(), mid).state.actors[OWNER].movement_remaining_ft
        settle(table, mid, candidate(combat, mid, 'Foe Strike', target=OWNER).candidate_id,
               picks={'reaction:typed.' + MOMENTUM_GUARD: 'first'})
        engine = reload(tmp_path / damage_type.lower(), mid)
        owner = engine.state.actors[OWNER]
        assert owner.movement_remaining_ft == base + expected, (damage_type, owner.movement_remaining_ft)
        # The storm-marrow move is an ordinary movement grant the
        # owner spends like any other; only the damaging creature
        # gets no opportunity attack from it.
        assert not owner.turn_flags.get('oa_free_ft'), damage_type
        assert owner.turn_flags.get('spark_step_ignore_oa_from') == FOE, damage_type


# ==================================================================== Dream-Mirror

def test_generate_mirror_trace_gains_on_miss_and_fades(tmp_path):
    """Generate Mirror Trace: a hostile attack that misses you generates 1
    Mirror Trace (at most 1), and it fades at the end of your next turn."""
    combat, table, mid = _fight(tmp_path, DREAM, 'Mirror Trace', held=0,
                                 foe_actions=[_strike('Foe Strike', FOE, damage=6,
                                                        attack_bonus=-100)])
    turn(table, mid, FOE)
    settle(table, mid, candidate(combat, mid, 'Foe Strike', target=OWNER).candidate_id,
           picks={'reaction:typed.' + GENERATE_MIRROR_TRACE: 'first'})
    engine = reload(tmp_path, mid)
    assert engine.state.actors[OWNER].resources[TRACE] == 1
    turn(table, mid, OWNER)
    settle(table, mid, table.state(mid)['menu']['end_turn'])
    engine = reload(tmp_path, mid)
    assert engine.state.actors[OWNER].resources[TRACE] == 0, \
        'the Trace fades at the end of the owner\'s next turn'


def test_mirror_step_reflex_moves_after_the_guard(tmp_path):
    """Mirror-Step Reflex: when Mirror Trace is spent on False-Image Guard,
    after the damage reduction resolves the anchor moves up to 10 feet
    without provoking opportunity attacks (an ordinary movement grant the
    owner spends like any other)."""
    combat, table, mid = _fight(tmp_path, DREAM, 'Mirror Trace', stage='Refined',
                                 held=1, foe_actions=[_strike('Foe Strike', FOE, damage=20)])
    turn(table, mid, FOE)
    base = reload(tmp_path, mid).state.actors[OWNER].movement_remaining_ft
    settle(table, mid, candidate(combat, mid, 'Foe Strike', target=OWNER).candidate_id,
           picks={'reaction:typed.' + FALSE_IMAGE_GUARD: 'first'})
    engine = reload(tmp_path, mid)
    owner = engine.state.actors[OWNER]
    assert owner.resources[TRACE] == 0, 'the guard spent the Mirror Trace'
    assert owner.movement_remaining_ft == base + 10, 'the Reflex grants the 10-foot step'
    assert int(owner.turn_flags.get('oa_free_ft') or 0) == 10, \
        'the step does not provoke opportunity attacks'
    assert _committed(engine, OWNER)[-1].payload['hp_damage'] \
        == _committed(engine, OWNER)[-1].payload['rolled_or_pending_damage'] - 4 - 2, \
        'the guard reduced the damage by PB + key ability modifier'


# ================================================================== Heaven-Tyrant

def test_tyrant_dexterity_escape_does_not_generate_strength_pulse(tmp_path):
    combat, table, mid = _fight(tmp_path, TYRANT, 'Tyrant Form Pulse', held=0,
                               owner_actions=[_escape('Escape the Grapple', OWNER, ability='DEX')],
                               foe_actions=[_typed_action('Grapple Save', FOE, [GRAPPLE_SAVE], economy='ACTION')])
    turn(table, mid, FOE)
    settle(table, mid, candidate(combat, mid, 'Grapple Save', target=OWNER).candidate_id)
    turn(table, mid, OWNER)
    settle(table, mid, candidate(combat, mid, 'Escape the Grapple').candidate_id)
    engine = reload(tmp_path, mid)
    assert _condition(engine, engine.state.actors[OWNER], 'condition:typed.grappled') is None
    assert engine.state.actors[OWNER].resources[PULSE] == 0



