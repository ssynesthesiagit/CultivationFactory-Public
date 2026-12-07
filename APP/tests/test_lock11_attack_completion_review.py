"""Native sequences, compound riders and portable completion boundaries."""
import pytest

from combat import typed_executor as te
from combat.character_runtime_adapter import CharacterCombatRuntimeEngine
from combat.gate2_runtime_models import ActionIntent, DiceSpec, Position, ReactionDecision
from tests.h1_support import ME, FOE, ALLY, duel, script, use
from combat.ext import weapon_hit_chain


def deliver_observers(monkeypatch, *providers):
    """The donor registered attack_completed observers on the deleted hook registry;
    the engine now delivers that boundary to weapon_hit_chain.continue_chain."""
    def chain(engine, notice, intent):
        for provider in providers:
            provider(engine, notice, intent)
    monkeypatch.setattr(weapon_hit_chain, "continue_chain", chain)


@pytest.mark.parametrize('defeats', [False, True])
def test_multiattack_stops_when_response_disables_attacker(monkeypatch, defeats):
    engine = duel([], ally_mids=[])
    actor = engine.state.actors[ME]
    def response(e, notice, intent):
        assert notice.attacker_id == ME
        if defeats:
            e._commit_damage(actor, 10000, 'FORCE', 'test:response', FOE, intent, reaction_depth=1)
        else:
            e._apply_condition(actor, 'condition:typed.incapacitated', 'test:response', FOE, expires_on='UNTIL_REMOVED')
    deliver_observers(monkeypatch, response)
    # The compiled fighter's own melee action, carried as a two-strike native
    # sequence (the transform test_lock7_punishment uses for its jian attack):
    # the completion boundary, not the ability, is what this test proves.
    action = next((engine.action_catalog[aid] for aid in actor.action_ids
                   if engine.action_catalog[aid].display_name == 'Unarmed Strike'),
                  next(engine.action_catalog[aid] for aid in actor.action_ids
                       if engine.action_catalog[aid].target_kind == 'HOSTILE_ENTITY'))
    engine.action_catalog[action.source_definition_id] = action.model_copy(update={
        'resolution_kind': 'MULTI_ATTACK', 'attack_count': 2, 'attack_bonus': 50,
        'damage': DiceSpec(count=1, sides=4), 'damage_type': 'PIERCING', 'reach_ft': 5})
    script(engine, [19, 1] * 10)
    events = use(engine, action.display_name, FOE, actor_id=ME)
    assert len([ev for ev in events if ev.event_type == 'ATTACK_ROLLED' and ev.actor_id == ME]) == 1
    assert engine.state.actors[ALLY].active and engine.state.terminal_result is None


@pytest.mark.parametrize('defeats', [False, True])
def test_separate_typed_attack_blocks_stop_but_nonattack_riders_finish(monkeypatch, defeats):
    engine = duel([], ally_mids=[])
    actor, target = engine.state.actors[ME], engine.state.actors[FOE]
    def response(e, notice, intent):
        if defeats:
            e._commit_damage(actor, 10000, 'FORCE', 'test:response', FOE, intent, reaction_depth=1)
        else:
            e._apply_condition(actor, 'condition:typed.incapacitated', 'test:response', FOE, expires_on='UNTIL_REMOVED')
    deliver_observers(monkeypatch, response)
    action = next(a for a in engine.action_catalog.values() if a.owner_id == ME)
    ctx = te.Context(engine, actor, action, None, {'numbers': {'attack_bonus': 100}}, [target], target)
    strike = {'type': 'attack', 'attack_kind': 'cultivation', 'no_damage': True}
    script(engine, [10] * 10)
    start = len(engine.events)
    te.run_effects(ctx, [strike, {'type': 'temp_hp', 'flat': 7, 'applies_to': 'self'}, strike])
    assert len([ev for ev in engine.events[start:] if ev.event_type == 'ATTACK_ROLLED']) == 1
    if not defeats:
        assert actor.temporary_hp == 7
    assert engine.state.actors[ALLY].active and engine.state.terminal_result is None


@pytest.mark.parametrize('lethal', [False, True])
def test_poison_delivery_save_dose_and_denial_finish_before_response(monkeypatch, lethal):
    # Deliver the Dose's hit -> CON save -> Dose Mark, plus Numbing Dose's
    # paid follow-up (speed loss and no Reactions on a failed save): the
    # catalog abilities carrying the same riders the response must find settled.
    engine = duel(['POISON_BASE_DELIVER_THE_DOSE', 'tianxia.talent.poison.numbing_dose'], ally_mids=[])
    target = engine.state.actors[FOE]
    # Both catalog attacks are ranged; avoid adjacent-hostile disadvantage.
    target.position = Position(x=5, y=6)
    delivery = next(a for a in engine.action_catalog.values()
                    if a.owner_id == ME and (a.parameters.get('typed') or {}).get('source') == 'POISON_BASE_DELIVER_THE_DOSE')
    seen = []
    def response(e, notice, intent):
        assert notice.source_id == delivery.source_definition_id
        assert notice.attacker_id == ME and notice.target_id == FOE
        assert any(c.condition_id == 'condition:core.reaction_denied'
                   or c.condition_id.endswith('reaction_denied') for c in target.conditions.values())
        assert any(ev.event_type == 'SAVE_ROLLED' and ev.source_definition_id == notice.source_id for ev in e.events)
        assert any('dose' in c.condition_id for c in target.conditions.values())
        seen.append(notice)
        if lethal:
            # End the fight at the response boundary. Already-triggered riders
            # must have settled even though this prevents any later delivery.
            e._commit_damage(target, 10000, 'FORCE', 'test:response', ME, intent, reaction_depth=1)
    deliver_observers(monkeypatch, response)
    script(engine, [19, 1, 1] + [1] * 20)
    events = use(engine, 'Deliver the Dose', FOE, actor_id=ME)
    assert len(seen) == 1
    assert not getattr(engine, '_attack_completion_queue', None)
    if lethal:
        assert engine.state.terminal_result is not None
        save = next(i for i, ev in enumerate(events) if ev.event_type == 'SAVE_ROLLED')
        response_damage = next(i for i, ev in enumerate(events) if ev.event_type == 'DAMAGE_COMMITTED' and ev.source_definition_id == 'test:response')
        assert save < response_damage


@pytest.mark.parametrize('hit', [False, True])
@pytest.mark.parametrize('ranged', [False, True])
def test_portable_hit_and_miss_notify_once_after_local_riders(monkeypatch, hit, ranged):
    engine = duel([])
    actor, target = engine.state.actors[FOE], engine.state.actors[ME]
    seen = []
    def response(e, notice, intent):
        assert notice.hit is hit and notice.melee is (not ranged)
        assert notice.attacker_id == FOE and notice.target_id == ME
        assert target.current_hp == target.maximum_hp - (2 if hit else 0)
        seen.append(notice)
    deliver_observers(monkeypatch, response)
    script(engine, [19 if hit else 1])
    intent = ActionIntent(intent_id='portable', decision_id='test', candidate_id='test', state_version=engine.state.state_version, actor_id=FOE, target_ids=(ME,))
    assert CharacterCombatRuntimeEngine._resolve_character_attack(engine, actor, target,
        source_id='test:portable', attack_bonus=100, damage=None, fixed_damage=2,
        damage_type='FIRE' if ranged else 'BLUDGEONING', intent=intent, ranged=ranged) is hit
    assert len(seen) == 1


def test_water_lash_compound_rider_settles_before_response(monkeypatch):
    engine = duel(['WATER_BASE_WATER_LASH'], ally_mids=[])
    engine.state.actors[FOE].position = Position(x=5, y=6)
    seen = []
    def response(e, notice, intent):
        assert any(c.condition_id.startswith('condition:typed.mark.soaked.')
                   for c in e.state.actors[FOE].conditions.values())
        seen.append(notice)
    deliver_observers(monkeypatch, response)
    script(engine, [19, 1] * 10)
    use(engine, 'Water Lash', FOE, actor_id=ME)
    assert len(seen) == 1


@pytest.mark.parametrize('hit', [False, True])
def test_runtime_opportunity_attack_delivers_completion_from_its_adapter(monkeypatch, hit):
    engine = duel([])
    engine.runtime_actor_ids = {*engine.runtime_actor_ids, FOE}
    seen = []
    deliver_observers(monkeypatch, lambda e, notice, intent: seen.append(notice))
    def consent(request):
        return ReactionDecision(checkpoint=request['checkpoint'], reactor_id=request['reactor_id'],
            reaction_source_id=request['reaction_source_id'], selection='USE'), None
    engine.set_reaction_provider(consent)
    actor = engine.state.actors[ME]
    actor.armor_class = 0
    script(engine, [19 if hit else 1])
    intent = ActionIntent(intent_id='move', decision_id='test', candidate_id='test', state_version=engine.state.state_version, actor_id=ME)
    engine._resolve_leave_reach(actor, actor.position, Position(x=2, y=6), intent)
    assert len(seen) == 1 and seen[0].hit is hit
    assert (seen[0].attacker_id, seen[0].target_id) == (FOE, ME)
    assert seen[0].source_id == 'system:combat.opportunity_attack'
