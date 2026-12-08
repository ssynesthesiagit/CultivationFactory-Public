"""Global resource veto and legal final movement survive a terminal table action."""
import copy
import json
import zipfile

import pytest

from combat import victory
from combat.gate5_service import CombatService, FACTORY_ACTOR_PREFIX
from combat.control_flow import ControllerPause
from combat.gate2_runtime_models import ActionIntent, TerminalKind
from combat.tabletop_service import TabletopService
from tests.factory_character_support import SHEET
from combat.ext import d20_rewrite, ability_lockout
from combat import typed_executor as te_module
from tests.test_lock2_persistence import ROOT, table_match, act
from tests.dark_duel_support import _engine, ME
from tests.test_lock_choices import install


def test_no_cp_regain_condition_blocks_direct_gain(monkeypatch):
    engine, _ = _engine([])
    actor = engine.state.actors[ME]
    pool = next(k for k, n in actor.resource_maximums.items() if n > 0 and k in ('resource:core.cp', 'resource:core.qi', 'resource:core.stamina'))
    from combat import typed_executor
    monkeypatch.setattr(typed_executor, 'CP_POOLS', frozenset({pool}))
    engine._spend_resource(actor, pool, 1, 'test:open')
    before = actor.resources[pool]
    engine._apply_condition(actor, 'condition:typed.no_cp_regain', 'test:no-gain', ME, expires_on='UNTIL_REMOVED')
    engine._gain_resource(actor, pool, 1, 'test:direct')
    assert actor.resources[pool] == before
    assert not any(e.event_type == 'RESOURCE_GAINED' and e.source_definition_id == 'test:direct' for e in engine.events)
    assert any(e.event_type == 'GM_RIDER' and e.source_definition_id == 'test:direct' for e in engine.events)


def tiny_table(tmp_path, *, hp=1):
    sheet = copy.deepcopy(SHEET)
    sheet['ability_scores_and_statistics']['hit_points'] = json.dumps({'maximum': hp})
    for name in ('left', 'right'):
        archive = tmp_path / 'portable_characters' / name / 'current.zip'
        archive.parent.mkdir(parents=True)
        with zipfile.ZipFile(archive, 'w') as zipped:
            zipped.writestr('Tianxia_Owner_Character_Sheet_v1.json', json.dumps(sheet))
    combat = CombatService(ROOT, tmp_path)
    combat.tabletop_maps.save({'display_name': 'Final yard', 'width_squares': 12, 'height_squares': 8,
        'walls': [], 'starts': {'team1': [[3, 4]], 'team2': [[4, 4]]}})
    view = combat.create_factory_match(project_ids=['left'], opponent_actor_ids=[FACTORY_ACTOR_PREFIX + 'right'],
        control_modes={FACTORY_ACTOR_PREFIX + p: 'MANUAL' for p in ('left', 'right')},
        arena_id='battlefield:map.final-yard', match_seed='LOCK3-FINAL-TABLE')
    return combat, TabletopService(combat, tmp_path), view['match_id']


def test_no_cp_regain_blocks_direct_rider_gain_at_table_level(monkeypatch, tmp_path):
    from tests.test_tabletop_hunt6 import on_hold
    def spend_and_restore(engine):
        actor = engine.state.actors[engine.state.current_actor_id]
        engine._apply_condition(actor, 'condition:typed.no_cp_regain', 'test:no-gain', actor.entity_id,
                                expires_on='UNTIL_REMOVED')
        engine._spend_resource(actor, 'resource:core.stamina', 1, 'test:open')
        engine._gain_resource(actor, 'resource:core.stamina', 1, 'test:direct')
    on_hold(monkeypatch, spend_and_restore)
    from combat import typed_executor
    monkeypatch.setattr(typed_executor, 'CP_POOLS', frozenset({'resource:core.stamina'}))
    combat, table, mid = table_match(tmp_path)
    actor_id = table.state(mid)['menu']['actor_id']
    before = combat._load_session(mid).engine.state.actors[actor_id].resources['resource:core.stamina']
    assert act(table, mid, 'system:combat.hold_position')['status'] == 'COMMITTED'
    loaded = CombatService(ROOT, tmp_path)._load_session(mid)
    assert loaded.engine.state.actors[actor_id].resources['resource:core.stamina'] == before - 1
    assert loaded.mechanical.replay()['status'] == 'PASS'


def test_terminal_action_runs_final_cost_and_movement_before_persisting(monkeypatch, tmp_path):
    monkeypatch.setattr(d20_rewrite, 'rewrite', lambda *a: {'source_id': 'test:hit', 'operation': 'replace', 'natural_result': 20})
    calls = []
    def finish(engine, actor, action, candidate, intent):
        # F51 K2: the final hook sees a decided but not yet sealed fight.
        assert victory.decided(engine)
        calls.append(action.source_definition_id)
        engine._spend_resource(actor, 'resource:core.stamina', 1, 'test:final-cost')
        move = next(c for c in engine._movement_candidates(actor)
                    if c.destination.x == actor.position.x and c.destination.y == actor.position.y + 1)
        engine._resolve_movement(actor, move, intent)
    real_reused = ability_lockout.reused_after
    def reused(engine, actor, action, candidate, intent):
        finish(engine, actor, action, candidate, intent)
        return real_reused(engine, actor, action, candidate, intent)
    monkeypatch.setattr(ability_lockout, 'reused_after', reused)
    combat, table, mid = tiny_table(tmp_path)
    state = table.state(mid)
    menu = state['menu']
    before = combat._load_session(mid).engine.state.actors[menu['actor_id']]
    group = next(g for g in menu['actions'] if g['source_definition_id'].endswith('.weapon.dao'))
    result = table.act(mid, group['options'][0]['candidate_id'], menu['decision_id'], menu['state_version'], state['last_sequence'])
    assert result['status'] == 'COMMITTED'
    loaded = CombatService(ROOT, tmp_path)._load_session(mid)
    actor = loaded.engine.state.actors[menu['actor_id']]
    assert loaded.engine.state.terminal_result is not None
    # F51 K2: the seal follows the cost and movement.
    assert loaded.engine.events[-1].event_type == 'MATCH_ENDED'
    assert actor.position.x == before.position.x and actor.position.y == before.position.y + 1
    assert actor.resources['resource:core.stamina'] == before.resources['resource:core.stamina'] - 1
    assert actor.movement_remaining_ft == before.movement_remaining_ft - 5
    assert not getattr(loaded.engine, '_final_rider_active', False)
    assert calls and len(set(calls)) == 1
    assert loaded.mechanical.replay()['status'] == 'PASS'


def test_typed_final_backlash_keeps_activation_context_after_terminal_damage(monkeypatch, tmp_path):
    from combat.typed_executor import run_effects
    monkeypatch.setattr(d20_rewrite, 'rewrite', lambda *a: {'source_id': 'test:hit', 'operation': 'replace', 'natural_result': 20})
    seen = []
    def finish(ctx):
        # F51 K2: the decision is visible in the final hook, before sealing.
        assert victory.decided(ctx.engine)
        assert ctx.intent is ctx.engine._active_intent
        assert ctx.damage_cache  # same activation, including its damage rolls
        run_effects(ctx, [{'type': 'damage', 'flat': 4, 'damage_types': ['poison'], 'applies_to': 'self'}])
        # F51 K2: nonlethal backlash keeps the fight decided.
        assert victory.decided(ctx.engine)
        seen.append(ctx.source)
    from combat import attack_notifications
    real_finish = attack_notifications.finish
    _ran = []
    def finish_once(ctx, target, kind, spec, point='hit_final'):
        result = real_finish(ctx, target, kind, spec, point=point)
        if point == 'hit_settled' and not _ran:
            _ran.append(True)
            finish(ctx)
        return result
    monkeypatch.setattr(attack_notifications, 'finish', finish_once)
    # F51 K2: the Dao drops its target, but 4 poison damage leaves the striker up.
    combat, table, mid = tiny_table(tmp_path, hp=5)
    state = table.state(mid)
    menu = state['menu']
    group = next(g for g in menu['actions'] if g['source_definition_id'].endswith('.weapon.dao'))
    result = table.act(mid, group['options'][0]['candidate_id'], menu['decision_id'], menu['state_version'], state['last_sequence'])
    assert result['status'] == 'COMMITTED'
    loaded = CombatService(ROOT, tmp_path)._load_session(mid)
    own_damage = [e for e in loaded.engine.events if e.event_type == 'DAMAGE_COMMITTED'
                  and e.target_ids == (menu['actor_id'],)]
    assert len(own_damage) == 1 and own_damage[0].payload['damage_type'] == 'POISON'
    actor = loaded.engine.state.actors[menu['actor_id']]
    terminal = loaded.engine.state.terminal_result
    # F51 K2: nonlethal backlash resolves before the striker's victory is sealed.
    assert terminal is not None
    assert terminal.kind == TerminalKind.VICTORY and terminal.winning_team_id == actor.team_id
    assert own_damage[0].sequence < terminal.event_sequence
    assert loaded.engine.events[-1].event_type == 'MATCH_ENDED'
    assert actor.active and actor.current_hp == actor.maximum_hp - 4 > 0
    assert seen and len(set(seen)) == 1
    assert loaded.mechanical.replay()['status'] == 'PASS'


@pytest.mark.parametrize('failed', [True, False])
def test_terminal_final_self_save_uses_scoped_pipeline_and_persists(monkeypatch, tmp_path, failed):
    from dataclasses import replace
    from combat.typed_executor import active_save_pending, block_save, run_effects

    contexts, saves = [], []
    def roll_result(engine, roll, intent):
        context = engine.d20_context()
        if context['kind'] == 'save':
            assert engine._final_rider_active
            assert active_save_pending(engine, context['source_id'], context['target_id'])
            saves.append(dict(context))
        return {'source_id': 'test:result', 'operation': 'replace',
                'natural_result': 1 if failed and context['kind'] == 'save' else 20}
    monkeypatch.setattr(d20_rewrite, 'rewrite', roll_result)
    shaped, resolved = [], []
    def shape(ctx, subject, ability, named):
        shaped.append((subject.entity_id, ability, named))
        return {'bonus': 2, 'modes': ['ADVANTAGE']}
    from combat.ext import save_bonus_status
    real_rolls = save_bonus_status.save_bonus_rolls
    def shaped_rolls(ctx, subject, ability, named):
        shaped.append((subject.entity_id, ability, named))
        return {'bonus': 2, 'modes': ['ADVANTAGE']}
    monkeypatch.setattr(save_bonus_status, 'save_bonus_rolls', shaped_rolls)
    # after_save_resolved outcome delivered via settle_typed_save wrapper in typed_executor namespace
    real_settle = te_module.settle_typed_save
    def settle(ctx, subject, choice, roll, failed_, named, plug_in_named, pressed):
        result = real_settle(ctx, subject, choice, roll, failed_, named, plug_in_named, pressed)
        resolved.append((subject.entity_id, bool(result[0])))
        return result
    monkeypatch.setattr(te_module, 'settle_typed_save', settle)
    checkpoints = []
    def before_save(engine, subject, intent, context):
        assert engine._final_rider_active
        assert intent is engine._active_intent
        checkpoints.append(context)
        return {'mode': 'ADVANTAGE'}
    real_block_save = te_module.block_save
    def checked_save(ctx, effect):
        if str(effect.get('ability') or '').lower() == 'dex':
            context = {'source_id': ctx.source, 'target_id': ctx.target.entity_id if ctx.target else ctx.actor.entity_id}
            before_save(ctx.engine, ctx.target or ctx.actor, ctx.intent, context)
        return real_block_save(ctx, effect)
    monkeypatch.setitem(te_module.BLOCKS, 'save', checked_save)
    effect = {'type': 'save', 'ability': 'dex',
              'on_fail': [{'type': 'damage', 'flat': 4, 'damage_types': ['poison']}]}
    def finish(ctx):
        # F51 K2: the self-save is part of a decided action, not a sealed fight.
        assert victory.decided(ctx.engine)
        backlash = replace(ctx, targets=[ctx.actor], target=ctx.actor,
                           typed={**ctx.typed, 'numbers': {**ctx.numbers, 'save_dc': 10}})
        contexts.append(backlash)
        # Final riders may resolve saves, but may not start post-terminal attacks.
        rolls = len(ctx.engine.rolls)
        run_effects(backlash, [{'type': 'attack', 'no_damage': True}])
        assert len(ctx.engine.rolls) == rolls
        run_effects(backlash, [effect])
        # F51 K2: no result is recorded until this hook finishes.
        assert victory.decided(ctx.engine) and ctx.engine.state.terminal_result is None
    from combat import attack_notifications
    real_finish = attack_notifications.finish
    _ran = []
    def finish_once(ctx, target, kind, spec, point='hit_final'):
        result = real_finish(ctx, target, kind, spec, point=point)
        if point == 'hit_settled' and not _ran:
            _ran.append(True)
            finish(ctx)
        return result
    monkeypatch.setattr(attack_notifications, 'finish', finish_once)
    combat, table, mid = tiny_table(tmp_path)
    state = table.state(mid)
    menu = state['menu']
    group = next(g for g in menu['actions'] if g['source_definition_id'].endswith('.weapon.dao'))
    result = table.act(mid, group['options'][0]['candidate_id'], menu['decision_id'],
                       menu['state_version'], state['last_sequence'])
    assert result['status'] == 'COMMITTED'
    loaded = CombatService(ROOT, tmp_path)._load_session(mid)
    actor = loaded.engine.state.actors[menu['actor_id']]
    events = loaded.engine.events
    save = [e for e in events if e.event_type == 'SAVE_ROLLED' and e.actor_id == actor.entity_id]
    damage = [e for e in events if e.event_type == 'DAMAGE_COMMITTED' and e.target_ids == (actor.entity_id,)]
    assert len(save) == 1
    terminal = loaded.engine.state.terminal_result
    # F51 K2: the final save is recorded before the seal.
    assert terminal is not None
    assert save[0].sequence < terminal.event_sequence
    assert events[-1].event_type == 'MATCH_ENDED'
    assert save[0].payload['success'] is not failed
    assert save[0].payload['mode'] == 'ADVANTAGE'
    assert save[0].payload['dc'] == 8
    assert len(damage) == int(failed)
    if failed:
        assert damage[0].sequence > save[0].sequence
        assert damage[0].payload['damage_type'] == 'POISON'
    assert actor.current_hp == (0 if failed else 1)
    # F51 K2: a lethal failed save can still change the result before the seal.
    assert terminal.kind == (TerminalKind.DRAW_SIMULTANEOUS if failed else TerminalKind.VICTORY)
    assert terminal.winning_team_id == (None if failed else actor.team_id)
    assert shaped and resolved and saves and checkpoints
    assert all(row == (actor.entity_id, failed) for row in resolved)
    assert not getattr(loaded.engine, '_final_rider_active', False)
    assert loaded.engine.d20_context() is None
    assert loaded.mechanical.replay()['status'] == 'PASS'
    # Ordinary effects, including direct save entry, remain suppressed after scope exit.
    ctx = contexts[-1]
    before = len(ctx.engine.events), len(ctx.engine.rolls)
    run_effects(ctx, [effect, {'type': 'damage', 'flat': 4}])
    block_save(ctx, effect)
    assert (len(ctx.engine.events), len(ctx.engine.rolls)) == before
    assert not active_save_pending(ctx.engine, ctx.source, ctx.actor.entity_id)


@pytest.mark.parametrize('failure', [ControllerPause, ValueError])
def test_terminal_final_save_checkpoint_failure_rolls_back(monkeypatch, tmp_path, failure):
    from dataclasses import replace
    from combat.typed_executor import active_save_pending, run_effects

    monkeypatch.setattr(d20_rewrite, 'rewrite', lambda *a: {'source_id': 'test:hit', 'operation': 'replace', 'natural_result': 20})
    seen = []
    def checkpoint(engine, subject, intent, context):
        # F51 K2: the checkpoint pauses a decided action before it can seal.
        assert victory.decided(engine)
        assert engine._final_rider_active
        assert active_save_pending(engine, context['source_id'], subject.entity_id)
        seen.append((context['source_id'], subject.entity_id))
        raise failure('final save choice')
    real_block_save = te_module.block_save
    def checked_save(ctx, effect):
        if str(effect.get('ability') or '').lower() == 'dex':
            checkpoint(ctx.engine, ctx.target or ctx.actor, ctx.intent, {'source_id': ctx.source})
        return real_block_save(ctx, effect)
    monkeypatch.setitem(te_module.BLOCKS, 'save', checked_save)
    def finish(ctx):
        run_effects(replace(ctx, targets=[ctx.actor], target=ctx.actor),
                    [{'type': 'save', 'ability': 'dex', 'on_fail': [{'type': 'damage', 'flat': 4}]}])
    from combat import attack_notifications
    real_finish = attack_notifications.finish
    _ran = []
    def finish_once(ctx, target, kind, spec, point='hit_final'):
        result = real_finish(ctx, target, kind, spec, point=point)
        if point == 'hit_settled' and not _ran:
            _ran.append(True)
            finish(ctx)
        return result
    monkeypatch.setattr(attack_notifications, 'finish', finish_once)
    combat, table, mid = tiny_table(tmp_path)
    engine = combat._load_session(mid).engine
    candidate = next(c for c in engine.legal_candidates()
                     if c.source_definition_id.endswith('.weapon.dao'))
    request = ActionIntent(intent_id='test:final-save', decision_id=candidate.decision_id,
        candidate_id=candidate.candidate_id, state_version=candidate.state_version,
        actor_id=candidate.actor_id, target_ids=candidate.target_ids, option_ids=candidate.option_ids)
    before = engine.state.model_dump(mode='json'), list(engine.events), list(engine.rolls), engine.roller.counter
    with pytest.raises(failure, match='final save choice'):
        engine.execute_intent(request)
    assert (engine.state.model_dump(mode='json'), engine.events, engine.rolls, engine.roller.counter) == before
    assert seen and not engine._final_rider_active and engine.d20_context() is None
    assert all(not active_save_pending(engine, source, subject) for source, subject in seen)


@pytest.mark.parametrize('failure', ['pause', 'error'])
def test_final_callback_failure_rolls_back_action_and_clears_scope(monkeypatch, failure):
    caught = ControllerPause if failure == 'pause' else ValueError
    def finish(engine, actor, *args):
        pool = next(key for key, amount in actor.resources.items() if amount > 0)
        engine._spend_resource(actor, pool, 1, 'test:final')
        raise caught('final choice')
    real_reused = ability_lockout.reused_after
    def reused(engine, actor, action, candidate, intent):
        finish(engine, actor, action, candidate, intent)
        return real_reused(engine, actor, action, candidate, intent)
    monkeypatch.setattr(ability_lockout, 'reused_after', reused)
    engine, _ = _engine([])
    candidate = next(c for c in engine.legal_candidates() if c.kind == 'ACTION')
    request = ActionIntent(intent_id='test:final', decision_id=candidate.decision_id,
        candidate_id=candidate.candidate_id, state_version=candidate.state_version,
        actor_id=candidate.actor_id, target_ids=candidate.target_ids,
        destination=candidate.destination, option_ids=candidate.option_ids)
    before = engine.state.model_dump(mode='json'), list(engine.events), list(engine.rolls), engine.roller.counter
    with pytest.raises(caught, match='final choice'):
        engine.execute_intent(request)
    assert (engine.state.model_dump(mode='json'), engine.events, engine.rolls, engine.roller.counter) == before
    assert not engine._final_rider_active
