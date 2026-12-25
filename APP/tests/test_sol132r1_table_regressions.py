"""Real table choices for concealment ordering and ordinary ally-miss responses."""
import pytest

from combat.gate5_service import CombatService
from tests.h1_support import ROOT
from tests.r1i_service_support import fixture, OWNER, FOE, SECOND, force_ai_candidate
from tests.r10_fixup_support import cast_sender, commit, fixed_dice
from tests.persistence_support import replays

INVISIBLE = 'tianxia.talent.illusion.high_tier_glamers_control#greater_invisibility'
TWIST = 'TAL_FATE_TWIST_OF_FATE'


def use_reaction(prompt):
    return {**prompt['context'], 'selection': 'USE'}


def concealed_table(tmp_path, talent):
    combat, table, mid, send, decline = fixture(tmp_path, [talent],
        second_talents=[INVISIBLE], allies=[FOE],
        positions={OWNER: {'x': 3, 'y': 6}, FOE: {'x': 4, 'y': 6}, SECOND: {'x': 5, 'y': 6}})
    # Give the ally an actual compiled melee attack rather than a synthetic miss hook.
    # The fixture's foe sheet has no weapon, so its base unarmed attack is used.
    decline(table.state(mid)['menu']['end_turn'])
    while table.state(mid)['menu']['actor_id'] != SECOND:
        decline(table.state(mid)['menu']['end_turn'])
    commit(cast_sender(combat, table, mid, 'Greater Invisibility', target=SECOND),
           lambda p: (None, True))
    decline(table.state(mid)['menu']['end_turn'])
    while table.state(mid)['menu']['actor_id'] != FOE:
        decline(table.state(mid)['menu']['end_turn'])
    engine = combat._load_session(mid).engine
    attacks = [c for c in engine.legal_candidates() if SECOND in c.target_ids
               and (engine.action_catalog[c.source_definition_id].parameters.get('typed') or {}).get('weapon')]
    if not attacks:
        attacks = [c for c in engine.legal_candidates() if SECOND in c.target_ids
                   and 'Unarmed' in c.display_name]
    assert attacks, [c.display_name for c in engine.legal_candidates()]
    return combat, table, mid, attacks[0].candidate_id, send


@pytest.mark.parametrize('die,reactor_auto,attacker_auto', [(1, False, True), (1, True, False),
                                                            (100, False, False), (100, True, True)])
def test_concealment_before_paid_fate_decision(tmp_path, monkeypatch, die, reactor_auto, attacker_auto):
    from combat import targeting
    monkeypatch.setattr(targeting, 'rules', lambda: {'concealment_miss_percent': 20, 'total_concealment_miss_percent': 50})
    combat, table, mid, cid, send = concealed_table(tmp_path, TWIST)
    if reactor_auto:
        combat.set_controller_mode(mid, actor_id=OWNER, controller_mode='LOCAL_AUTO')
    if attacker_auto:
        force_ai_candidate(combat, mid, FOE, cid)
    before = combat._load_session(mid).engine
    qi = before.state.actors[OWNER].resources['resource:core.qi']
    seq = before.state.event_sequence
    fixed_dice(monkeypatch, [die, 6, 20, 20] + [6] * 30)
    result = send(cid, auto=attacker_auto)
    if die == 100 and not reactor_auto:
        assert result['status'] == 'REACTION_REQUIRED', result
        prompt = result['reaction']
        assert prompt['context']['reaction_source_id'] == 'reaction:typed.' + TWIST
        assert prompt['reaction'] == 'Twist of Fate' and prompt['action'] == 'Unarmed Strike'
        assert prompt['trigger_actor'] == prompt['affected'] == 'Foe'
        assert 'D20_PENDING' in prompt['context']['checkpoint']
        result = send(cid, [use_reaction(prompt)], auto=attacker_auto)
    assert result['status'] == 'COMMITTED', result
    loaded = CombatService(ROOT, tmp_path)._load_session(mid)
    events = [e for e in loaded.engine.events if e.sequence > seq]
    receipts = [e for e in events if 'miss_chance_percent' in e.payload]
    assert len(receipts) == 1 and receipts[0].payload['missed'] is (die == 1)
    paid = [e for e in events if e.event_type == 'REACTION_RESOLVED' and TWIST in e.source_definition_id]
    assert len(paid) == int(die == 100)
    owner = loaded.engine.state.actors[OWNER]
    assert owner.resources['resource:core.qi'] == qi - int(die == 100)
    assert owner.reaction_available is (die == 1)
    assert bool([e for e in events if e.event_type == 'ATTACK_ROLLED']) is (die == 100)
    if paid:
        assert receipts[0].sequence < paid[0].sequence
    else:
        assert not [r for r in loaded.engine.rolls if r.reason == 'REACTION_DIE' and r.actor_id == OWNER
                    and r.roll_id not in {v.roll_id for v in before.rolls}]
    assert replays(loaded)


