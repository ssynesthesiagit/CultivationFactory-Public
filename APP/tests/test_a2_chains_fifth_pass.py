"""Chains fifth-pass mechanics through real table commits and cold replay.

Also carries the merged a2 athletics rows, brute, magma, scoundrel
perception, foundations shared-pool and void regression tests (SDMERGE6).
"""
import json
import re
import zipfile
from pathlib import Path

import pytest
from combat.canonical import canonical_sha256
from combat.factory_compiler import compile_character
from combat.gate5_service import CombatService
from combat.tabletop_service import TabletopService
from tests import auto11_service_support as S
from tests import character_fight_support as H
from tests.auto_worker1_support import (LEFT, RIGHT, ALLY, act, fight, turn,
    cell_send, resolve, action_sender)
from tests.cw2_service_support import seal
from tests.fixture_actions import declare_free
from tests.h1_support import ROOT
from tests.r1i_service_support import force_ai_candidate
from tests.test_a2_magma import MAGMA, FLOW, RIVER, SLAG, GROUND, clear_arena
from tests.test_a2_void import SOVEREIGN, attack, landing
from tests.worker2_support import OWNER, FOE, fixture, candidate, reload, settle


CLONE = 'tianxia.talent.chains.chain_clone'
LASH = 'TAL_CHAINS_CHAIN_LASH_BASE'
WEIGHT = 'tianxia.talent.chains.weighted_links'


def cold(tmp_path, mid):
    session = CombatService(ROOT, tmp_path)._load_session(mid)
    assert session.verify()['status'] == 'PASS'
    assert session.mechanical.replay()['status'] == 'PASS'
    return session.engine


def clone_fight(tmp_path, **kwargs):
    combat, table, mid = fight(tmp_path, [CLONE], positions={
        LEFT: {'x': 3, 'y': 6}, RIGHT: {'x': 5, 'y': 6}, ALLY: {'x': 4, 'y': 5}},
        ally=[], left_attack_bonus=100, **kwargs)
    resolve(cell_send(table, mid, 'Chain Clone', (4, 6)))
    engine = cold(tmp_path, mid)
    clone, = [a for a in engine.state.actors.values() if (a.summon or {}).get('source') == CLONE]
    assert clone.active and clone.position.x == 4 and clone.position.y == 6
    assert clone.armor_class == 18 and clone.maximum_hp == 90 and clone.speed_ft == 30
    assert clone.summon['owner'] == LEFT
    order = engine.state.initiative_order
    assert order[order.index(LEFT) + 1] == clone.entity_id
    return combat, table, mid, clone.entity_id


def command(table, mid):
    assert act(table, mid, 'Command Chain Clone')['status'] == 'COMMITTED'


def test_clone_attack_command_slow_and_owner_expiry_with_both_sides(tmp_path):
    combat, table, mid, cid = clone_fight(tmp_path)
    before = cold(tmp_path, mid)
    enemy_hp, ally_hp = before.state.actors[RIGHT].current_hp, before.state.actors[ALLY].current_hp
    command(table, mid)
    turn(table, mid, cid)
    # AI's real adapter chooses the legal strike while ally and enemy are adjacent.
    combat.set_controller_mode(mid, actor_id=LEFT, controller_mode='LOCAL_AUTO')
    resolve(lambda answers: table.auto_step(mid, table.state(mid)['last_sequence'], answers))
    engine = cold(tmp_path, mid)
    assert engine.state.actors[RIGHT].current_hp < enemy_hp
    assert engine.state.actors[ALLY].current_hp == ally_hp
    mods = [m for m in engine.state.actors[RIGHT].modifiers.values() if m.target_field == 'speed_ft']
    assert len(mods) == 1 and mods[0].value == -5
    assert engine._effective_speed(engine.state.actors[RIGHT]) == 25
    combat.set_controller_mode(mid, actor_id=LEFT, controller_mode='MANUAL')
    turn(table, mid, LEFT)
    assert not [m for m in cold(tmp_path, mid).state.actors[RIGHT].modifiers.values() if m.target_field == 'speed_ft']


@pytest.mark.parametrize('dc,held', [(100, True), (1, False)])
def test_clone_tether_inherits_owner_dc_and_expires_on_owner_turn(tmp_path, dc, held):
    combat, table, mid, cid = clone_fight(tmp_path, left_save_dc=dc)
    command(table, mid)
    turn(table, mid, cid)
    before_qi = cold(tmp_path, mid).state.actors[LEFT].resources['resource:core.qi']
    from tests.auto_worker1_support import settle
    def refuse(prompt):
        return [option['id'] for option in prompt['choice']['options'] if 'Refuse' in option['label']]
    result, _ = settle(lambda answers: act(table, mid, 'Set the Tether', answers, target_id=RIGHT), choose=refuse)
    assert result['status'] == 'COMMITTED'
    engine = cold(tmp_path, mid)
    assert engine.state.actors[LEFT].resources['resource:core.qi'] == before_qi - 1
    bonds = [c for c in engine.state.actors[RIGHT].conditions.values() if c.condition_id.endswith('.bound')]
    assert bool(bonds) == held
    if held:
        assert bonds[0].source_actor_id == cid and bonds[0].data['tether_ft'] == 30
    else:
        assert engine._effective_speed(engine.state.actors[RIGHT]) == 25
    turn(table, mid, LEFT)
    engine = cold(tmp_path, mid)
    assert not any(c.condition_id.endswith('.bound') for c in engine.state.actors[RIGHT].conditions.values())
    assert engine._effective_speed(engine.state.actors[RIGHT]) == 30


def test_clone_dodges_without_command_and_ends_on_concentration_loss(tmp_path):
    combat, table, mid, cid = clone_fight(tmp_path,
        cause=[{'type': 'damage', 'applies_to': 'target', 'flat': 1000, 'damage_type': 'FORCE'}])
    turn(table, mid, RIGHT)
    clone = cold(tmp_path, mid).state.actors[cid]
    assert any(c.condition_id == 'condition:core.dodge' for c in clone.conditions.values())
    assert act(table, mid, 'Cause', target_id=LEFT)['status'] == 'COMMITTED'
    engine = cold(tmp_path, mid)
    assert not engine.state.actors[cid].active


@pytest.mark.parametrize('name,condition', [('Grapple', 'grappled'), ('Shove: Prone', 'prone')])
def test_clone_ordinary_commands_resolve(tmp_path, name, condition):
    combat, table, mid, cid = clone_fight(tmp_path, right_score=1)
    command(table, mid)
    turn(table, mid, cid)
    resolve(lambda answers: act(table, mid, name, answers, target_id=RIGHT))
    assert any(c.condition_id.endswith('.' + condition) for c in cold(tmp_path, mid).state.actors[RIGHT].conditions.values())


def lash_setup(bundle):
    for action in bundle['action_catalog']:
        if (action.get('parameters', {}).get('typed', {}).get('option_of')) == LASH:
            # Two committed hits within one actual turn expose once-per-turn gating.
            action['economy'] = 'NONE'
            action['parameters']['free_primary'] = True


@pytest.mark.parametrize('weighted,distance', [(False, 5), (True, 10)])
def test_lash_minor_link_once_per_turn_and_weight_does_not_double_key(tmp_path, weighted, distance):
    combat, table, mid = fight(tmp_path, [LASH] + ([WEIGHT] if weighted else []),
        left_attack_bonus=100, bundle_edit=lash_setup,
        positions={LEFT: {'x': 3, 'y': 6}, RIGHT: {'x': 4, 'y': 6}})
    start = cold(tmp_path, mid).state.actors[RIGHT].position
    resolve(lambda answers: act(table, mid, 'Chain Lash: Push 5 Feet', answers, target_id=RIGHT))
    engine = cold(tmp_path, mid)
    assert engine.grid.distance_ft(start, engine.state.actors[RIGHT].position) == distance
    packets = [e for e in engine.events if e.event_type == 'DAMAGE_COMMITTED' and e.actor_id == LEFT]
    # The damage roll carries the key modifier once; no optional modifier prompt/packet.
    rolls = [r for r in engine.rolls if str(r.reason).startswith('DAMAGE:')]
    assert rolls[-1].modifier == 2
    first = engine.state.actors[RIGHT].position
    resolve(lambda answers: act(table, mid, 'Chain Lash: Push 5 Feet', answers, target_id=RIGHT))
    assert cold(tmp_path, mid).state.actors[RIGHT].position == first


def clone_ai_sender(combat, table, mid, label, target_id):
    """Force the named legal ability through the real adapter; owner controls its summon."""
    from combat.gate4_adapters import ManualControllerAdapter
    menu = table.state(mid)['menu']
    cid = next(o['candidate_id'] for g in menu['actions'] if g['label'] == label
               for o in g['options'] if target_id in o.get('target_ids', []))
    real = combat.controller
    class Controller:
        def choose_primary_action(self, context):
            candidate = next((row for row in context.legal_candidates if row.candidate_id == cid), None)
            return ManualControllerAdapter(lambda _: (cid, tuple(candidate.option_ids) if candidate else ())).choose_primary_action(context)
        def __getattr__(self, name):
            return getattr(real, name)
    combat.controller = Controller()
    combat.set_controller_mode(mid, actor_id=LEFT, controller_mode='LOCAL_AUTO')
    return lambda answers: table.auto_step(mid, table.state(mid)['last_sequence'], answers)


def test_clone_help_ai_selects_only_allies_and_consumes_on_next_attack(tmp_path):
    combat, table, mid, cid = clone_fight(tmp_path)
    command(table, mid)
    turn(table, mid, cid)
    resolve(clone_ai_sender(combat, table, mid, 'Help: Distract', RIGHT))
    engine = cold(tmp_path, mid)
    beneficiaries = [a for a in engine.state.actors.values() if any(
        m.target_field == 'attack_mode_vs' and m.value == 'ADVANTAGE:' + RIGHT
        for m in a.modifiers.values())]
    assert len(beneficiaries) == 1 and beneficiaries[0].entity_id in (LEFT, ALLY)
    assert beneficiaries[0].team_id == engine.state.actors[cid].team_id
    assert not engine.state.actors[RIGHT].modifiers
    receiver = beneficiaries[0].entity_id
    combat.set_controller_mode(mid, actor_id=LEFT, controller_mode='MANUAL')
    turn(table, mid, receiver)
    engine = cold(tmp_path, mid)
    group = next(g for g in table.state(mid)['menu']['actions'] if any(
        RIGHT in o.get('target_ids', []) for o in g['options']) and
        g['label'] not in ('Grapple', 'Shove: Push 5 ft', 'Shove: Prone'))
    resolve(lambda answers: act(table, mid, group['label'], answers, target_id=RIGHT))
    engine = cold(tmp_path, mid)
    assert not any(m.target_field == 'attack_mode_vs' and m.value == 'ADVANTAGE:' + RIGHT
                   for m in engine.state.actors[receiver].modifiers.values())


def test_lash_grapple_benefit_is_specific_to_target_and_next_actual_grapple_check(tmp_path):
    contest = {'type': 'contest_against',
        'actor_check': {'kind': 'check', 'ability': 'STR', 'skill': 'Athletics'},
        'target_check': {'kind': 'dc'},
        'on_success': [{'type': 'condition', 'condition': 'grappled', 'applies_to': 'target', 'until_escape': True}]}
    combat, table, mid = fight(tmp_path, [LASH], left_attack_bonus=100,
        bundle_edit=lash_setup, extra_witness=True, prepare=[contest])
    resolve(lambda answers: act(table, mid, 'Chain Lash: Grapple Advantage', answers, target_id=RIGHT))
    engine = cold(tmp_path, mid)
    grant, = [c for c in engine.state.actors[LEFT].conditions.values()
               if c.condition_id == 'condition:typed.chains_lash_grapple']
    assert grant.data['target_id'] == RIGHT
    witness = 'actor:factory.auto111-witness'
    resolve(lambda answers: act(table, mid, 'Prepare', answers, target_id=witness))
    engine = cold(tmp_path, mid)
    assert any(c.condition_id == grant.condition_id for c in engine.state.actors[LEFT].conditions.values())
    prior = len(engine.rolls)
    resolve(lambda answers: act(table, mid, 'Prepare', answers, target_id=RIGHT))
    engine = cold(tmp_path, mid)
    checks = [r for r in engine.rolls[prior:] if r.actor_id == LEFT and r.reason.startswith('CHECK:')]
    assert checks and len(checks[0].dice) == 2
    assert not any(c.condition_id == grant.condition_id for c in engine.state.actors[LEFT].conditions.values())


@pytest.mark.parametrize('owned', [False, True])
@pytest.mark.parametrize('talent,ac,hp', [
    ('tianxia.talent.chains.shackling_chain', 17, 75),
    ('tianxia.talent.chains.chain_prison', 17, 120)])
def test_warden_prison_statistics_are_owned_and_persist(tmp_path, owned, talent, ac, hp):
    combat, table, mid = fight(tmp_path, [talent] + (['insight.prison-warden'] if owned else []))
    name = 'Shackling Chain' if talent.endswith('shackling_chain') else 'Chain Prison'
    assert act(table, mid, name, target_id=RIGHT)['status'] == 'COMMITTED'
    objects = list(cold(tmp_path, mid).state.objects.values())
    prison, = [o for o in objects if o.object_kind == 'BOUND_CHAIN']
    assert prison.ac == ac + (2 if owned else 0)
    assert prison.maximum_hp == hp + (20 if owned else 0)
    assert prison.current_hp == prison.maximum_hp


def test_warden_escape_blocks_paid_teleport_until_escapees_next_turn(tmp_path):
    def teleport_action(bundle):
        if bundle['actor_id'] != RIGHT:
            return
        aid = 'action:test.chains.escaped_teleport'
        bundle['actor_template']['action_ids'].append(aid)
        bundle['action_catalog'].append(declare_free({'source_definition_id': aid, 'display_name': 'Escape teleport',
            'owner_id': RIGHT, 'economy': 'NONE', 'resolution_kind': 'TYPED', 'target_kind': 'SELF',
            'range_ft': 30, 'costs': [['resource:core.qi', 1]], 'parameters': {'typed': {
                'effects': [{'type': 'teleport', 'applies_to': 'self', 'distance_ft': 15}],
                'numbers': {'cl': 15, 'pb': 4, 'key_mod': 2, 'save_dc': 12},
                'duration': {'kind': 'instant'}, 'riders': []}}}))
    combat, table, mid = fight(tmp_path, ['tianxia.talent.chains.chain_prison', 'insight.prison-warden'],
        cause=[{'type': 'object_damage', 'flat': 1000, 'damage_types': ['force']}],
        cause_target='OBJECT', bundle_edit=teleport_action)
    assert act(table, mid, 'Chain Prison', target_id=RIGHT)['status'] == 'COMMITTED'
    prison, = [o for o in cold(tmp_path, mid).state.objects.values() if o.object_kind == 'BOUND_CHAIN']
    turn(table, mid, RIGHT)
    assert act(table, mid, 'Cause', target_id=prison.object_id)['status'] == 'COMMITTED'
    engine = cold(tmp_path, mid)
    assert any(c.condition_id == 'condition:typed.chains_warden_escape'
               for c in engine.state.actors[RIGHT].conditions.values())
    before = engine.state.actors[RIGHT].position
    qi = engine.state.actors[RIGHT].resources['resource:core.qi']
    resolve(lambda answers: act(table, mid, 'Escape teleport', answers))
    engine = cold(tmp_path, mid)
    assert engine.state.actors[RIGHT].position == before
    assert engine.state.actors[RIGHT].resources['resource:core.qi'] == qi - 1
    turn(table, mid, LEFT)
    turn(table, mid, RIGHT)
    assert not any(c.condition_id == 'condition:typed.chains_warden_escape'
                   for c in cold(tmp_path, mid).state.actors[RIGHT].conditions.values())
    from tests.auto_worker1_support import settle
    settle(lambda answers: act(table, mid, 'Escape teleport', answers),
           choose=lambda prompt: [prompt['choice']['options'][-1]['id']])
    assert cold(tmp_path, mid).state.actors[RIGHT].position != before


def test_clone_tether_not_offered_when_owner_cannot_pay(tmp_path):
    def six_points(doc, aid):
        if aid == LEFT:
            doc['ability_scores_and_statistics']['primary_resource']['maximum'] = 6
    combat, table, mid, cid = clone_fight(tmp_path, sheet_edit=six_points)
    command(table, mid)
    turn(table, mid, cid)
    result, _ = resolve(lambda answers: act(table, mid, 'Set the Tether', answers, target_id=RIGHT))
    assert result['status'] == 'COMMITTED'
    assert cold(tmp_path, mid).state.actors[LEFT].resources['resource:core.qi'] == 0
    turn(table, mid, LEFT)
    command(table, mid)
    turn(table, mid, cid)
    assert not any(g['label'] == 'Set the Tether' for g in table.state(mid)['menu']['actions'])


def test_clone_tether_willing_ally_needs_no_save(tmp_path):
    combat, table, mid, cid = clone_fight(tmp_path, left_save_dc=1)
    command(table, mid)
    turn(table, mid, cid)
    before = cold(tmp_path, mid)
    saves = len([e for e in before.events if e.event_type == 'SAVE_ROLLED'])
    result, prompts = resolve(lambda answers: act(table, mid, 'Set the Tether', answers, target_id=ALLY))
    assert result['status'] == 'COMMITTED'
    assert len(prompts) == 1
    import json
    shown = json.dumps(prompts[0])
    assert 'accept' in shown.lower() and 'Tether' in shown
    owner_name = cold(tmp_path, mid).state.actors[LEFT].display_name
    assert 'Speed is 10 feet lower' in shown and 'cannot Dash' in shown
    assert 'Disadvantage' in shown and 'more than 30 feet' in shown
    assert f"start of {owner_name}'s next turn" in shown
    assert '1 cultivation point' in shown and 'you spend nothing' in shown
    assert 'answering costs you no action' in shown
    engine = cold(tmp_path, mid)
    assert len([e for e in engine.events if e.event_type == 'SAVE_ROLLED']) == saves
    bound, = [c for c in engine.state.actors[ALLY].conditions.values()
              if c.condition_id.endswith('.bound')]
    assert bound.source_actor_id == cid and bound.data['tether_ft'] == 30
    turn(table, mid, LEFT)
    assert not any(c.condition_id.endswith('.bound')
                   for c in cold(tmp_path, mid).state.actors[ALLY].conditions.values())


def test_clone_tether_player_can_refuse_during_table_action(tmp_path):
    combat, table, mid, cid = clone_fight(tmp_path, left_save_dc=1)
    command(table, mid)
    turn(table, mid, cid)
    engine_before = cold(tmp_path, mid)
    before_speed = engine_before._effective_speed(engine_before.state.actors[ALLY])
    def refuse(prompt):
        choice = prompt.get('choice') or {}
        return [option['id'] for option in choice.get('options', [])
                if 'Refuse' in str(option.get('label', ''))]
    from tests.auto_worker1_support import settle
    result, prompts = settle(lambda answers: act(table, mid, 'Set the Tether', answers, target_id=ALLY), choose=refuse)
    assert result['status'] == 'COMMITTED' and len(prompts) == 1
    import json
    assert 'Visitor' in json.dumps(prompts[0])
    engine = cold(tmp_path, mid)
    assert not any(c.condition_id.endswith('.bound') for c in engine.state.actors[ALLY].conditions.values())
    assert engine._effective_speed(engine.state.actors[ALLY]) == before_speed - 5


@pytest.mark.parametrize('accept', [True, False])
def test_clone_tether_ai_turn_pauses_for_player_and_cold_reloads(tmp_path, accept):
    combat, table, mid, cid = clone_fight(tmp_path, left_save_dc=1)
    command(table, mid)
    turn(table, mid, cid)
    sender = clone_ai_sender(combat, table, mid, 'Set the Tether', ALLY)
    from tests.auto_worker1_support import settle
    def choose(prompt):
        word = 'Accept' if accept else 'Refuse'
        return [o['id'] for o in prompt['choice']['options'] if word in o['label']]
    result, prompts = settle(sender, choose=choose)
    assert result['status'] == 'COMMITTED' and len(prompts) == 1
    import json
    shown = json.dumps(prompts[0])
    assert 'Speed is 10 feet lower' in shown
    assert 'cannot Dash' in shown and 'Disadvantage' in shown
    owner_name = cold(tmp_path, mid).state.actors[LEFT].display_name
    assert f"start of {owner_name}'s next turn" in shown
    assert '1 cultivation point' in shown and 'you spend nothing' in shown
    engine = cold(tmp_path, mid)
    bonds = [c for c in engine.state.actors[ALLY].conditions.values()
             if c.condition_id.endswith('.bound')]
    if accept:
        assert len(bonds) == 1 and bonds[0].source_actor_id == cid
    else:
        assert not bonds and engine._effective_speed(engine.state.actors[ALLY]) == 25


def test_clone_tether_ai_recipient_answers_automatically_and_cold_reloads(tmp_path):
    combat, table, mid, cid = clone_fight(tmp_path, left_save_dc=100)
    command(table, mid)
    turn(table, mid, cid)
    combat.set_controller_mode(mid, actor_id=RIGHT, controller_mode='LOCAL_AUTO')
    sender = clone_ai_sender(combat, table, mid, 'Set the Tether', RIGHT)
    result = sender([])
    assert result['status'] == 'COMMITTED'
    engine = cold(tmp_path, mid)
    assert any(c.condition_id.endswith('.bound')
               for c in engine.state.actors[RIGHT].conditions.values())
    assert any(e.event_type == 'SAVE_ROLLED' and e.actor_id == RIGHT for e in engine.events)


def test_clone_help_manual_prompt_names_benefit_and_deadline(tmp_path):
    combat, table, mid, cid = clone_fight(tmp_path)
    command(table, mid)
    turn(table, mid, cid)
    result = act(table, mid, 'Help: Distract', target_id=RIGHT)
    assert result['status'] == 'REACTION_REQUIRED'
    import json
    shown = json.dumps(result['reaction'])
    clone = cold(tmp_path, mid).state.actors[cid]
    assert 'Advantage' in shown and f"start of {clone.display_name}'s next turn" in shown
    assert clone.display_name in shown
    assert any('Visitor' in str(option.get('label', ''))
               for option in result['reaction']['choice']['options'])


def test_clone_cannot_create_second_body_while_one_is_present(tmp_path):
    combat, table, mid, cid = clone_fight(tmp_path)
    turn(table, mid, RIGHT)
    turn(table, mid, LEFT)
    before = cold(tmp_path, mid).state.actors[LEFT].resources['resource:core.qi']
    # The shared summon admission rule enforces the printed one-clone limit.
    assert not any(c.display_name.startswith('Chain Clone')
                   for c in cold(tmp_path, mid).legal_candidates())
    engine = cold(tmp_path, mid)
    bodies = [a for a in engine.state.actors.values() if a.active and (a.summon or {}).get('source') == CLONE]
    assert len(bodies) == 1 and bodies[0].entity_id == cid
    assert bodies[0].position.x == 4 and bodies[0].position.y == 6
    assert engine.state.actors[LEFT].resources['resource:core.qi'] == before


def test_clone_dismisses_at_one_minute_deadline(tmp_path):
    combat, table, mid, cid = clone_fight(tmp_path, maximum_rounds=30)
    for _ in range(9):
        turn(table, mid, RIGHT)
        turn(table, mid, LEFT)
    assert cold(tmp_path, mid).state.actors[cid].active
    turn(table, mid, RIGHT)
    turn(table, mid, LEFT)
    assert not cold(tmp_path, mid).state.actors[cid].active


@pytest.mark.parametrize('name', ['Dash', 'Dodge', 'Shove: Push 5 ft'])
def test_clone_remaining_printed_combat_commands(tmp_path, name):
    combat, table, mid, cid = clone_fight(tmp_path, right_score=1)
    command(table, mid)
    turn(table, mid, cid)
    before = cold(tmp_path, mid)
    position = before.state.actors[RIGHT].position
    movement = before.state.actors[cid].movement_remaining_ft
    resolve(lambda answers: act(table, mid, name, answers,
        target_id=RIGHT if name.startswith('Shove') else None))
    engine = cold(tmp_path, mid)
    if name == 'Dash':
        assert engine.state.actors[cid].movement_remaining_ft == movement + 30
    elif name == 'Dodge':
        assert any(c.condition_id == 'condition:core.dodge'
                   for c in engine.state.actors[cid].conditions.values())
    else:
        assert engine.grid.distance_ft(position, engine.state.actors[RIGHT].position) == 5


@pytest.mark.parametrize('name,kind', [('Reduce Speed', 'speed'), ('Visible Link', 'mark')])
def test_lash_other_minor_links_resolve_and_expire(tmp_path, name, kind):
    combat, table, mid = fight(tmp_path, [LASH], left_attack_bonus=100)
    # Read the exact printed option label; no synthetic effect is supplied.
    if kind == 'mark':
        name = next(g['label'].split(': ', 1)[1] for g in table.state(mid)['menu']['actions']
                    if g['label'].startswith('Chain Lash:') and 'Link' in g['label'])
    resolve(lambda answers: act(table, mid, 'Chain Lash: ' + name, answers, target_id=RIGHT))
    engine = cold(tmp_path, mid)
    if kind == 'speed':
        assert engine._effective_speed(engine.state.actors[RIGHT]) == 25
    else:
        from combat.typed_executor import mark_condition_id
        assert any(c.condition_id == mark_condition_id('Link', LEFT)
                   for c in engine.state.actors[RIGHT].conditions.values())
    turn(table, mid, RIGHT)
    turn(table, mid, LEFT)
    engine = cold(tmp_path, mid)
    assert engine._effective_speed(engine.state.actors[RIGHT]) == 30
    from combat.typed_executor import mark_condition_id
    assert not any(c.condition_id == mark_condition_id('Link', LEFT)
                   for c in engine.state.actors[RIGHT].conditions.values())


# Merged from tests/test_a2_athletics_authority_rows.py (SDMERGE6).

APP = Path(__file__).resolve().parents[1]

# Sealed by the authority build from the printed trigger (factory_authoring/trigger_mechanics.py), not reviewed prose.
SEALED_TRIGGER_FIELDS = {"trigger_events", "trigger_qualifiers", "trigger_events_source"}

def mechanical_fields(value):
    """Compare structured rules, retaining quantities in transformed prose.

    These five rows also carry English sentences in on/trigger/duration/
    condition. Public CI transforms those sentences independently per path;
    identifiers, enum tokens, expression tokens and numeric fields stay exact.
    Full canonical prose parity is the separate byte-identical builder check.
    """
    if isinstance(value, dict):
        result = {}
        for key, child in value.items():
            if key == "evidence":
                continue
            if key in {"on", "trigger", "duration", "condition"} and isinstance(child, str) and " " in child:
                result[key] = {"prose_quantities": re.findall(r"\d+", child)}
            else:
                result[key] = mechanical_fields(child)
        return result
    if isinstance(value, list):
        return [mechanical_fields(child) for child in value]
    return value

@pytest.mark.parametrize("feature_id", [
    "TAL_ATHLETICS_FLASH_STEP",
    "TAL_ATHLETICS_ONE_BREATH_TEN_THOUSAND_STEPS",
    "TAL_ATHLETICS_ROPE_SWING_ADEPT",
    "TAL_ATHLETICS_AFTERIMAGE",
    "TAL_ATHLETICS_SPEED_BOOST",
])
def test_generated_athletics_row_preserves_reviewed_fields(feature_id):
    reviewed = json.loads((APP / "authority/typed_mechanics/reviewed_final.d/auto8-athletics.json").read_text())["mechanics"][feature_id]
    generated = json.loads((APP / "authority/Tianxia_Typed_Mechanics_Authority_R1.json").read_text())["mechanics"][feature_id]
    assert generated["source"]["text_sha256"] == reviewed["text_sha256"]
    assert generated["typing_status"] == "reviewed_final"
    for field in ("effects", "cost", "activation", "modifier"):
        if field in reviewed:
            actual = generated[field]
            if field == "activation":
                actual = {key: value for key, value in actual.items() if key not in SEALED_TRIGGER_FIELDS}
            actual, expected = mechanical_fields(actual), mechanical_fields(reviewed[field])
            assert actual == expected, (feature_id, field, actual, expected)
    # Exact rider prose, like evidence, is covered by the private byte-identical
    # builder check; the public test still pins the presence of each disclosure.
    assert len(generated["riders"]) == len(reviewed["riders"])
    assert all(isinstance(rider, str) and rider for rider in generated["riders"])


# Merged from tests/test_a2_brute_fix.py (SDMERGE6).

@pytest.mark.parametrize('ability', ['STR', 'DEX', 'CON', 'INT', 'WIS', 'CHA'])
@pytest.mark.parametrize('source', ['positive', 'negative', 'missing', 'unmarked'])
def test_damage_ability_uses_ordinary_modifier_without_save_proficiency(tmp_path, ability, source):
    ordinary = -2 if source == 'negative' else 2

    def prepare(bundles):
        owner = bundles[0]
        owner['actor_template'].update(strength_score=14, dexterity_score=14)
        owner['actor_template']['saving_throws'][ability] = 6
        for action in owner['action_catalog']:
            typed = (action.get('parameters') or {}).get('typed') or {}
            if typed.get('source') != 'TAL_BRUTE_THUNDEROUS_CLAP':
                continue
            typed['numbers']['ability_mods'] = {} if source == 'missing' else {ability: ordinary}
            typed['numbers']['key_mod'] = 9
            def rows(value):
                if isinstance(value, dict):
                    yield value
                    for child in value.values():
                        yield from rows(child)
                elif isinstance(value, list):
                    for child in value:
                        yield from rows(child)

            damage_rows = [row for row in rows(typed['effects']) if row.get('type') == 'damage']
            assert damage_rows
            for row in damage_rows:
                if row.get('type') == 'damage':
                    row['dice']['modifier'] = 0
                    if source == 'unmarked':
                        row.pop('damage_ability', None)
                    else:
                        row['damage_ability'] = ability
        for bundle in bundles:
            bundle['actor_template']['saving_throws']['CON'] = -100 if bundle is not owner else 6
            seal(bundle)

    combat, table, mid = fixture(tmp_path, ['TAL_BRUTE_THUNDEROUS_CLAP'], cl=5,
        foe_position={'x':4, 'y':5}, bundle_transform=prepare)
    before = reload(tmp_path, mid)
    hp = before.state.actors[FOE].current_hp
    settle(table, mid, candidate(combat, mid, 'Thunderous Clap').candidate_id)
    cold = reload(tmp_path, mid)
    rolls = [r for r in cold.rolls if 'DAMAGE' in r.reason and 'd8' in r.expression]
    assert rolls and len(rolls[-1].dice) == 2
    expected = (0 if source == 'unmarked' else 2 if ability in ('STR', 'DEX')
                else 0 if source == 'missing' else ordinary)
    assert rolls[-1].modifier == expected
    damage = next(e for e in reversed(cold.events)
                  if e.event_type == 'DAMAGE_COMMITTED' and FOE in e.target_ids)
    assert damage.payload['hp_damage'] == rolls[-1].total
    assert cold.state.actors[FOE].current_hp == hp - rolls[-1].total


# Merged from tests/test_a2_magma_r1.py (SDMERGE6).

@pytest.mark.parametrize('source,name',[(SLAG,'Slag Grasp'),(GROUND,'Molten Ground'),(FLOW,'Lava Flow'),(RIVER,'Blackglass River')])
def test_single_reviewed_definition_and_service_execution(tmp_path,source,name):
    from tests.auto_worker1_support import settle
    from tests.test_a2_magma import cold
    c,t,m=fight(tmp_path,[source],spheres=[MAGMA],arena_edit=clear_arena)
    if source==SLAG:
        settle(lambda a:act(t,m,name,a,target_id=RIGHT))
    else:
        settle(cell_send(t,m,name,(4,6)))
    cold(c,m)
    files=list((ROOT/'authority/typed_mechanics/reviewed_final.d').glob('*.json'))
    definitions=[p.name for p in files if source in json.loads(p.read_text()).get('mechanics',{})]
    assert definitions==['review_sw-lightning.json'], definitions


# Merged from tests/test_a2_scoundrel_perception_service.py (SDMERGE6).

def test_ai_area_excludes_unperceived_enemy_inside_radius(tmp_path):
    ids=[S.THIEF,S.ALLY,S.VICTIM,S.RIVAL]
    where={S.THIEF:{'x':3,'y':6},S.ALLY:{'x':3,'y':7},S.VICTIM:{'x':4,'y':6},S.RIVAL:{'x':8,'y':3}}
    talents=['TAL_SCOUNDREL_EVERYTHING_IN_THE_WRONG_PLACE','TAL_SCOUNDREL_STEAL','TAL_SCOUNDREL_DIRTY_TRICK']
    docs={who:S._doc(talents if who==S.THIEF else [],kit=S.PACK,name=who.rsplit('.',1)[-1]) for who in ids}
    for who,doc in docs.items():
        folder=tmp_path/'portable_characters'/who.removeprefix('actor:factory.');folder.mkdir(parents=True)
        with zipfile.ZipFile(folder/'current.zip','w') as z:z.writestr('Tianxia_Owner_Character_Sheet_v1.json',json.dumps(doc))
    bundles=[compile_character(docs[who],actor_id=who,reaction_plan={'ask':True} if who==S.THIEF else None) for who in ids]
    combat=CombatService(S.ROOT,tmp_path);table=TabletopService(combat,tmp_path)
    arena=combat.factory_arenas(include_retired=True)['battlefield:factory_pillar_arena']
    mid=combat._finish_factory_match(bundles,ids,{who:'team:a' if who in (S.THIEF,S.ALLY) else 'team:b' for who in ids},where,arena,[S.THIEF],[who for who in ids if who!=S.THIEF],control_modes={who:'MANUAL' for who in ids},match_seed='A2SCOUNDRE-perception',display_name='Scoundrel perception',maximum_rounds=10)['match_id']
    S.to_thief(table,mid)
    engine=S.engine(combat,mid)
    from combat.target_knowledge import can_see
    assert engine._distance_actor_to_actor(engine.state.actors[S.THIEF],engine.state.actors[S.RIVAL])<=30
    assert not can_see(engine,engine.state.actors[S.THIEF],engine.state.actors[S.RIVAL])
    cid=S.candidate(table,mid,'EVERYTHING IN THE WRONG PLACE');force_ai_candidate(combat,mid,S.THIEF,cid)
    result=table.auto_step(mid,table.state(mid)['last_sequence']);assert result['status']=='COMMITTED',result
    cold=CombatService(S.ROOT,tmp_path);assert cold.replay(mid)['status']=='PASS'
    engine=S.engine(cold,mid)
    saves=[e for e in engine.events if e.event_type=='SAVE_ROLLED' and 'EVERYTHING_IN_THE_WRONG_PLACE' in e.source_definition_id]
    assert {e.actor_id for e in saves}=={S.VICTIM}
    assert not engine.state.actors[S.RIVAL].conditions and not engine.state.actors[S.ALLY].conditions


# Merged from tests/test_a2_foundations1_shared_pool.py (SDMERGE6, extra census source).

def setup(tmp_path):
    owner = compile_character(H._sheet(H.DRUNKEN, items=H.AXE_ITEMS), actor_id=OWNER)
    for name, effects in [
        ('Reduce Speed', [{'type': 'speed', 'flat': -10, 'applies_to': 'self', 'duration': 'until_end_of_turn'}]),
        ('Hold self', [{'type': 'condition', 'condition': 'grappled', 'applies_to': 'self', 'duration': 'until_removed'}]),
        ('Free self', [{'type': 'remove_condition', 'condition': 'grappled', 'applies_to': 'self'}]),
    ]:
        source = 'action:test.shared_pool.' + name.lower().replace(' ', '_')
        owner['action_catalog'].append({'source_definition_id': source, 'display_name': name,
            'owner_id': OWNER, 'economy': 'NONE', 'resolution_kind': 'TYPED', 'target_kind': 'SELF',
            'parameters': {'free_primary': True, 'typed': {'source': source, 'numbers': {}, 'effects': effects,
                                     'riders': [], 'duration': {'kind': 'instant'}}}})
        owner['actor_template']['action_ids'].append(source)
    owner.pop('bundle_sha256', None)
    owner['bundle_sha256'] = canonical_sha256(owner)
    return fixture(tmp_path, [], owner_bundle=owner, seed='A2GFOU1-SHARED',
                   ally_position={'x': 4, 'y': 7}, foe_position={'x': 8, 'y': 6})

def check(tmp_path, combat, mid, expected, *, final=False):
    live = combat._load_session(mid).engine
    cold = reload(tmp_path, mid)
    for engine in [live, cold]:
        actor = engine.state.actors[OWNER]
        assert actor.movement_remaining_ft == expected
        if final:
            assert 'ordinary_movement_remaining_ft' not in actor.turn_flags
            assert 'ordinary_movement_shortfall_ft' not in actor.turn_flags
            assert not any(e.event_type in {'MOVEMENT_ALLOWANCE_ADJUSTED', 'MOVEMENT_ALLOWANCE_BASIS_ADJUSTED'}
                           for e in engine.events)
    assert live.state.model_dump(mode='json') == cold.state.model_dump(mode='json')
    receipt = tmp_path / 'movement-snapshots.json'
    snapshots = json.loads(receipt.read_text()) if receipt.exists() else []
    snapshots.append({'state': cold.state.model_dump(mode='json'),
                      'events': [e.model_dump(mode='json') for e in cold.events]})
    receipt.write_text(json.dumps(snapshots, sort_keys=True))

def test_restored_initial_movement_then_speed_change_matches_main(tmp_path):
    from tests.worker2_support import turn
    combat, table, mid = setup(tmp_path)
    settle(table, mid, candidate(combat, mid, 'Hold self').candidate_id)
    settle(table, mid, table.state(mid)['menu']['end_turn'])
    turn(table, mid, OWNER)
    check(tmp_path, combat, mid, 0)
    assert reload(tmp_path, mid).state.actors[OWNER].turn_flags['movement_withheld_ft'] == 30
    settle(table, mid, candidate(combat, mid, 'Free self').candidate_id)
    check(tmp_path, combat, mid, 30)
    assert 'movement_withheld_ft' not in reload(tmp_path, mid).state.actors[OWNER].turn_flags
    settle(table, mid, candidate(combat, mid, 'Reduce Speed').candidate_id)
    engine = reload(tmp_path, mid)
    assert engine._effective_speed(engine.state.actors[OWNER]) == 20
    check(tmp_path, combat, mid, 30, final=True)


# Merged from tests/test_a2_void_fix.py (SDMERGE6, extra census source).

def sovereign_fight(tmp_path, **kwargs):
    from tests.auto_worker1_support import reload
    from tests.void_support import settle, turn
    supplied_edit = kwargs.pop('bundle_edit', None)
    def edit(bundle):
        for action in bundle['action_catalog']:
            if action['display_name'] == 'Cause':
                action['parameters']['typed']['numbers']['attack_bonus'] = -100
        if supplied_edit:
            supplied_edit(bundle)
    c, t, m = fight(tmp_path, [SOVEREIGN], prepare=[
        {'type': 'condition', 'condition': 'hollowed', 'applies_to': 'target', 'duration': 'one_minute'}],
        cause=attack('weapon'), right_score=1, bundle_edit=edit, **kwargs)
    settle(action_sender(c, t, m, 'Prepare', target_id=RIGHT))
    settle(action_sender(c, t, m, 'Void-Sovereign Incarnation'))
    turn(t, m, RIGHT)
    return c, t, m

def test_paid_miss_cannot_use_only_resonance(tmp_path):
    from tests.auto_worker1_support import reload
    from tests.void_support import settle, turn
    def resources(bundle):
        if bundle['actor_id'] == LEFT:
            bundle['actor_template']['resources'].append(
                {'resource_id': 'resource:core.resonance', 'initial': 7, 'maximum': 7})
    c, t, m = sovereign_fight(tmp_path, bundle_edit=resources,
        extra_actions=[('Drain CP', {'effects': [
            {'type': 'spend_resource', 'resource_id': 'resource:core.qi', 'flat': 100}]})])
    turn(t, m, LEFT)
    settle(action_sender(c, t, m, 'Drain CP'))
    turn(t, m, RIGHT)
    settle(action_sender(c, t, m, 'Cause', target_id=LEFT), lambda p: landing(p, 2, 6))
    before = reload(c, m).state.actors[LEFT].model_dump(mode='json')
    _, prompts = settle(action_sender(c, t, m, 'Cause', target_id=LEFT))
    after = reload(c, m).state.actors[LEFT]
    assert not any(p['context']['reaction_source_id'].endswith('void_sovereign_step') for p in prompts)
    assert after.resources['resource:core.qi'] == 0
    assert after.resources['resource:core.resonance'] == 7
    assert after.position.model_dump(mode='json') == before['position']


# Merged from tests/test_riders_c10.py (RIDERRET2F5): main deleted that file by owner order
# (99 red-on-main test files, 2026-12-08), so the branch's Drunken Style regressions move
# here, the surviving merged-regressions file. Helpers keep the c10 names with a _drunken_
# prefix to avoid this file's own fight/use helpers.

from combat.gate2_runtime_content import AN

_DRUNKEN_ME = "actor:factory.riders_c10"
_DRUNKEN_SPHERE = "tianxia.sphere.drunken_style"


def _drunken_fight(ids, *, foe_at=(4, 6)):
    from combat.factory_compiler import compile_character
    from combat.gate4_engine import Gate4ControllerEngine
    from tests import rider_sheet_support as sheets

    def bundle(talent_ids, *, actor_id, sphere=None):
        return compile_character(
            sheets.sheet(list(talent_ids), sphere=sphere, items=("tianxia.mortal.weapon.jian",)),
            actor_id=actor_id)
    bundles = [bundle(ids, actor_id=_DRUNKEN_ME, sphere=_DRUNKEN_SPHERE), bundle([], actor_id=AN)]
    engine = Gate4ControllerEngine(
        ROOT, match_seed="C10", typed_bundles=tuple(bundles),
        roster_setup={"primary_actor_ids": [_DRUNKEN_ME, AN],
                      "team_by_actor": {_DRUNKEN_ME: "team:a", AN: "team:b"},
                      "starting_positions": {_DRUNKEN_ME: {"x": 3, "y": 6}, AN: {"x": foe_at[0], "y": foe_at[1]}}})
    engine.state.current_slot_index = engine.state.initiative_order.index(_DRUNKEN_ME)
    engine.state.current_actor_id = _DRUNKEN_ME
    engine._system_start_turn()
    foe = engine.state.actors[AN]
    foe.maximum_hp = foe.current_hp = 1000
    return engine


def _drunken_use(engine, name, *, target=None):
    from combat.gate2_runtime_models import ActionIntent
    from tests.equipment_readiness import ready_weapon

    engine.state.actors[_DRUNKEN_ME].action_available = True
    engine.state.actors[_DRUNKEN_ME].bonus_action_available = True
    ready_weapon(engine, name, _DRUNKEN_ME)
    candidates = [c for c in engine.legal_candidates()
                  if c.display_name == name and (target is None or target in c.target_ids)]
    assert candidates, (name, target, sorted({c.display_name for c in engine.legal_candidates()}))
    candidate = candidates[0]
    start = len(engine.events)
    engine.execute_intent(ActionIntent(intent_id=f"drunken-{start}", decision_id=candidate.decision_id,
                                       candidate_id=candidate.candidate_id, state_version=candidate.state_version,
                                       actor_id=_DRUNKEN_ME, target_ids=candidate.target_ids,
                                       destination=candidate.destination))
    return engine.events[start:]


def _rig_d20(engine, prefix, natural):
    original = engine.roller.d20

    def d20(**kwargs):
        record = original(**kwargs)
        if str(kwargs.get("reason") or "").startswith(prefix):
            return record.model_copy(update={"natural_result": natural, "total": natural + int(kwargs.get("modifier") or 0), "dice": (natural,)})
        return record

    engine.roller.d20 = d20


def _off_rhythm_foe(engine):
    from combat.typed_executor import mark_condition_id

    foe = engine.state.actors[AN]
    engine._apply_condition(foe, mark_condition_id("Off-Rhythm", _DRUNKEN_ME), "test:drunken", _DRUNKEN_ME, expires_on="UNTIL_REMOVED")
    foe.armor_class = 1
    return foe


def _broken_rhythm(engine):
    # Ready the delivering weapon by its catalog name first: a sheathed weapon's
    # attack is not offered yet, and use() (which readies by candidate name) runs
    # only after this pick. Then select the foe-aimed candidate. Palm and Slipping
    # Palm are mandatory hit modifiers, so both attach in place to this one
    # candidate (no "+ Slipping Palm" variant exists to pick).
    from tests.equipment_readiness import ready_weapon

    catalog = [a for a in engine.action_catalog.values()
               if a.owner_id == _DRUNKEN_ME and "Broken-Rhythm" in a.display_name]
    assert catalog, sorted({a.display_name for a in engine.action_catalog.values() if a.owner_id == _DRUNKEN_ME})
    for action in catalog:
        ready_weapon(engine, action.display_name, _DRUNKEN_ME)
    found = [c for c in engine.legal_candidates()
             if "Broken-Rhythm" in c.display_name and AN in c.target_ids]
    assert found, sorted({c.display_name for c in engine.legal_candidates()})
    return found[0].display_name


def test_palm_of_the_missing_beat_adds_damage_and_strips_reactions_on_a_failed_wisdom_save():
    # Bible 20_drunken_style.md:84 (RIDERRET2): hitting an Off-Rhythm foe adds +2d8 damage
    # (3d8 at CL 10, this sheet) and forces a Wisdom save; Fail strips its Reaction until
    # the start of your next turn. Before the retype the gate rows resolved as GM lines only.
    engine = _drunken_fight(["TAL_DRUNKEN_STYLE_PALM_OF_THE_MISSING_BEAT"])
    foe = _off_rhythm_foe(engine)
    _rig_d20(engine, "ATTACK:", 10)
    _rig_d20(engine, "SAVE:", 1)
    events = _drunken_use(engine, _broken_rhythm(engine), target=AN)
    assert any(e.event_type == "SAVE_ROLLED" and e.actor_id == AN for e in events)
    assert any("3d8" in str(e.payload.get("expression") or "") for e in events if e.event_type == "DAMAGE_ROLLED")
    assert any(c.condition_id == "condition:typed.reaction_denied" for c in foe.conditions.values())


def test_slipping_palm_pushes_the_target_five_feet_on_a_failed_dexterity_save():
    # Bible 20_drunken_style.md:54 (RIDERRET2): Fail = push 5 ft, knock Prone, or shift
    # yourself 5 ft freely; the typed menu's default pick is the push.
    engine = _drunken_fight(["TAL_DRUNKEN_STYLE_SLIPPING_PALM"])
    foe = _off_rhythm_foe(engine)
    _rig_d20(engine, "ATTACK:", 10)
    _rig_d20(engine, "SAVE:", 1)
    before = foe.position.x
    events = _drunken_use(engine, _broken_rhythm(engine), target=AN)
    assert any(e.event_type == "SAVE_ROLLED" and e.actor_id == AN for e in events)
    assert foe.position.x == before + 1
