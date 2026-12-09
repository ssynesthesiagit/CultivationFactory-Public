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
TYRANT_CHECK = 'foundation.heaven_tyrant_body_v0_2D.generate_tyrant_form_pulse'
TRUE_NAME_WITNESS = 'foundation.dream_mirror_soul_anchor_v0_2B.true_name_witness'
TRUTH_BEHIND_MASK = 'foundation.dream_mirror_soul_anchor_v0_2B.truth_behind_the_mask'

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


@pytest.mark.parametrize('natural,blocked', [(1, True), (20, False)])
def test_dragon_marrow_drive_adds_saved_damage(tmp_path, monkeypatch, natural, blocked):
    """Dragon-Marrow Drive: the hit's added damage becomes 1d4 + PB of the
    hit's type, then the target makes a Strength or Dexterity save against the
    Cultivation Save DC; failure blocks only OAs against the mover this turn."""
    original = DeterministicRollAuthority.raw_d20
    def save_roll(self, *, modifier, actor_id, reason, mode='NORMAL'):
        roll = original(self, modifier=modifier, actor_id=actor_id, reason=reason, mode=mode)
        if actor_id == FOE and reason.startswith('SAVE:'):
            return roll.model_copy(update={'dice': (natural,), 'natural_result': natural,
                                           'total': natural + modifier})
        return roll
    monkeypatch.setattr(DeterministicRollAuthority, 'raw_d20', save_roll)
    combat, table, mid = _fight(tmp_path, DRAGON, 'Dragon-Wind Momentum', stage='Refined',
                                 held=1, owner_actions=[_strike('Strike', OWNER,
                                                                  range_ft=30)])
    # The 20-foot precondition: Momentum Drive's rider only rides a
    # hit after moving at least 20 feet this turn.
    settle(table, mid, _move_20(combat, table, mid))
    settle(table, mid, candidate(combat, mid, 'Strike').candidate_id,
           picks={'reaction:typed.' + MOMENTUM_DRIVE: 'first'})
    engine = reload(tmp_path, mid)
    marrow = [e for e in _committed(engine, FOE, damage_type='FIRE')
              if 5 <= e.payload['hp_damage'] <= 8]
    assert marrow, [e.payload for e in _committed(engine, FOE)]
    no_oa = _condition(engine, engine.state.actors[FOE], 'condition:typed.no_opportunity_attacks')
    assert (no_oa is not None) == blocked
    if blocked:
        assert no_oa.source_actor_id == OWNER and no_oa.data['against'] == OWNER
    assert _condition(engine, engine.state.actors[FOE], 'condition:typed.reaction_denied') is None
    from combat.typed_reactions import opportunity_permitted_against
    assert opportunity_permitted_against(engine, engine.state.actors[FOE], engine.state.actors[OWNER]) == (not blocked)
    assert opportunity_permitted_against(engine, engine.state.actors[FOE], engine.state.actors[ALLY])


def _move_20(combat, table, mid):
    """The owner's ordinary 20-foot move, answered through the table.

    The owner starts at (3,6); four squares north (3,10) is a clear
    20-foot path (the ally at (2,6) and the pillar at (6,9)..(7,10)
    are off the path), so the move is exactly the printed 20 feet."""
    engine = combat._load_session(mid).engine
    move = next(c for c in engine.legal_candidates()
                if c.destination and (c.destination.x, c.destination.y) == (3, 10))
    return move.candidate_id


def test_storm_marrow_guard_moves_after_the_guard(tmp_path):
    """Storm-Marrow Guard: after Momentum Guard reduces the triggering damage,
    move 5 feet (10 for thunder damage) without provoking opportunity attacks."""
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
        # owner spends like any other, and it provokes no
        # opportunity attacks from the damaging creature.
        assert owner.turn_flags.get('oa_free_ft') == expected, \
            (damage_type, owner.turn_flags.get('oa_free_ft'))


def test_wind_body_step_extends_the_step_and_advantages_athletics(tmp_path):
    """Wind-Body Step: Momentum Step's walking distance becomes 15 feet, and
    the next Athletics or Acrobatics check before end of turn has Advantage
    (the condition's check_mode table, read by typed checks and escapes)."""
    combat, table, mid = _fight(tmp_path, DRAGON, 'Dragon-Wind Momentum', stage='Refined',
                                 held=1, owner_actions=[_escape('Escape the Grapple', OWNER, ability='STR')],
                                 foe_actions=[_typed_action('Grapple Save', FOE, [GRAPPLE_SAVE],
                                                                      economy='ACTION')])
    # The owner must be grappled before Momentum Step, so the next qualifying
    # escape check occurs during the same turn as the step.
    turn(table, mid, FOE)
    settle(table, mid, candidate(combat, mid, 'Grapple Save', target=OWNER).candidate_id)
    turn(table, mid, OWNER)
    before = reload(tmp_path, mid)
    _pre_step_speed = before._effective_speed(before.state.actors[OWNER])
    settle(table, mid, candidate(combat, mid, 'Momentum Step').candidate_id)
    engine = reload(tmp_path, mid)
    owner = engine.state.actors[OWNER]
    # The step's own length is credited on top of the turn's
    # starting movement, and the walking speed reads 15 higher
    # (the Foundation's own speed expression rides along).
    assert owner.movement_remaining_ft == 15
    assert _pre_step_speed == engine._effective_speed(owner) == 0, 'Grappled still sets speed to zero'
    rule = next(row for condition, row in
                __import__('combat.typed_executor', fromlist=['condition_rule_instances'])
                .condition_rule_instances(owner)
                if condition.condition_id == 'condition:typed.foundations1_wind_body_step')
    assert rule['check_mode'] == {'Athletics': 'ADVANTAGE', 'Acrobatics': 'ADVANTAGE'}
    # The next physical escape check on this turn rolls with Advantage.
    settle(table, mid, candidate(combat, mid, 'Escape the Grapple').candidate_id)
    engine = reload(tmp_path, mid)
    escapes = [e for e in engine.events if e.event_type == 'CHECK_ROLLED'
               and 'escape' in str(e.source_definition_id)]
    assert escapes and escapes[-1].payload['actor']['mode'] == 'ADVANTAGE'
    assert _condition(engine, engine.state.actors[OWNER], 'condition:typed.foundations1_wind_body_step') is None


def test_wind_body_step_increases_ungrappled_speed_through_reload(tmp_path):
    combat, table, mid = _fight(tmp_path, DRAGON, 'Dragon-Wind Momentum', stage='Refined', held=1)
    before = reload(tmp_path, mid)
    speed = before._effective_speed(before.state.actors[OWNER])
    remaining = before.state.actors[OWNER].movement_remaining_ft
    settle(table, mid, candidate(combat, mid, 'Momentum Step').candidate_id)
    after = reload(tmp_path, mid)
    assert after._effective_speed(after.state.actors[OWNER]) == speed + 15
    assert after.state.actors[OWNER].movement_remaining_ft == remaining + 15


def test_sovereign_momentum_does_not_bank_or_repeat_step(tmp_path):
    """A standalone Step has no second legal hit/damage conversion."""
    combat, table, mid = _fight(tmp_path, DRAGON, 'Dragon-Wind Momentum', stage='Perfected',
                                 held=1)
    settle(table, mid, _move_20(combat, table, mid))
    settle(table, mid, candidate(combat, mid, 'Momentum Step').candidate_id)
    engine = reload(tmp_path, mid)
    owner = engine.state.actors[OWNER]
    assert owner.resources[DRAGON_POOL] == 0, 'Sovereign cannot bank an unrestricted refund'
    refunds = [e for e in engine.events if e.event_type == 'RESOURCE_GAINED'
               and e.actor_id == OWNER and e.source_definition_id ==
               'foundation.dragon_wind_vessel_v0_2E.sovereign_momentum']
    assert not refunds
    assert not [c for c in engine.legal_candidates()
                if getattr(engine.action_catalog.get(c.source_definition_id), 'display_name', None) == 'Momentum Step']


# ==================================================================== Dream-Mirror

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


