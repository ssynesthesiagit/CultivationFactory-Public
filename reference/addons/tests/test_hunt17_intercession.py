"""Spirit Intercession's typed Disadvantage protects the bonded spirit, before the attack roll.

The owning-bond eligibility restriction and the printed post-hit price
("If the attack still hits, increase Bond Strain by 1 unless you spend 1 CP")
were automated only by the spirit_intercession add-on (with
spirit_bond_state's shared counter), which STRIPALL moved to
reference/addons/combat/ext/. No typed-data or generic engine replacement
exists: no APP code asks that choice, spends the CP, or records
condition:typed.spirit_bond_strain, and the typed record
(reviewed_final.d/riders_c9.json) carries only the Disadvantage effect with
riders []. So the ally-eligibility, pay/strain and no-CP accumulation cases
were removed as STRIPALL accepted debt until a typed-data lane reimplements
the price. What stays is the live typed contract: the Disadvantage before
the roll on the bonded spirit, and decline/miss committing with no strain.
The shared Bond Strain counter pool was created only by the stripped
spirit_bonds compile_resources hook; the live factory compiler does not
create it for this actor (its records name Bond Strain only in riders,
which the pool scan does not read), so decline/miss assert that pool as
absent-or-zero, never by direct indexing.
"""
import pytest
from combat.gate5_service import CombatService
from tests.tabletop_support import table_fight, LEFT, ALLY, RIGHT
from tests.lock2_support import act
from tests.r10_fixup_support import cast_sender, commit
from tests.r1i_service_support import force_ai_candidate
from tests.h1_support import ROOT
from tests.r10_fixup_support import fixed_dice

INTERCESSION = 'tianxia.talent.spirit_companions.spirit_intercession'


@pytest.mark.parametrize('auto', [False, True])
@pytest.mark.parametrize('kind', ['spirit'])
def test_intercession_eligibility_and_roll_survive_reload(tmp_path, kind, auto):
    talents = [INTERCESSION]
    if kind == 'spirit':
        talents += ['tianxia.talent.spirit_companions.battle_manifestation',
                    'tianxia.talent.spirit_companions.covenant_spirit']
    bow = {'starting_kit': {'items': [{'item_id': 'tianxia.mortal.weapon.gong_jian', 'quantity': 1}]}}
    combat, table, mid = table_fight(tmp_path, talents, kits={'right': bow}, ask=True, ally_talents=[])
    if kind == 'spirit':
        commit(cast_sender(combat, table, mid, 'Command Bonded Spirit'))
    while table.state(mid)['menu']['actor_id'] != RIGHT:
        assert act(table, mid, 'end')['status'] == 'COMMITTED'
    commit(cast_sender(combat, table, mid, 'Move', at=(7, 4)))
    loaded = combat._load_session(mid)
    sequence = loaded.engine.state.event_sequence
    target = ALLY if kind == 'ally' else next(a.entity_id for a in loaded.engine.state.actors.values()
        if a.summon and a.summon.get('group') == 'bonded_spirit' and a.owner_id == LEFT)
    send = cast_sender(combat, table, mid, 'Gong Jian', target=target)
    if auto:
        action = next(c for c in loaded.engine.legal_candidates() if 'Gong Jian' in c.display_name and target in c.target_ids)
        force_ai_candidate(combat, mid, RIGHT, action.candidate_id)
        send = lambda answers=(): table.auto_step(mid, 0, list(answers))
    result = send()
    if kind == 'ally':
        assert result['status'] == 'COMMITTED', result
    else:
        assert result['status'] == 'REACTION_REQUIRED', result
        prompt = result['reaction']
        assert prompt['reaction'] == 'Spirit Intercession'
        assert send([{**prompt['context'], 'selection': 'USE'}])['status'] == 'COMMITTED'
    fresh = CombatService(ROOT, tmp_path)._load_session(mid)
    rolls = [e for e in fresh.engine.events if e.sequence > sequence and e.event_type == 'ATTACK_ROLLED']
    assert rolls and rolls[0].payload['mode'] == ('DISADVANTAGE' if kind == 'spirit' else 'NORMAL')
    assert fresh.engine.state.actors[LEFT].reaction_available == (kind == 'ally')
    assert fresh.mechanical.replay()['status'] == 'PASS'


@pytest.mark.parametrize('auto', [False, True])
@pytest.mark.parametrize('outcome', ['miss', 'decline'])
def test_intercession_decline_and_miss_commit_without_strain(tmp_path, monkeypatch, auto, outcome):
    talents = [INTERCESSION, 'tianxia.talent.spirit_companions.battle_manifestation',
               'tianxia.talent.spirit_companions.covenant_spirit']
    bow = {'starting_kit': {'items': [{'item_id': 'tianxia.mortal.weapon.gong_jian', 'quantity': 1}]}}
    combat, table, mid = table_fight(tmp_path, talents, kits={'right': bow}, ask=True, ally_talents=[])
    commit(cast_sender(combat, table, mid, 'Command Bonded Spirit'))
    while table.state(mid)['menu']['actor_id'] != RIGHT:
        assert act(table, mid, 'end')['status'] == 'COMMITTED'
    commit(cast_sender(combat, table, mid, 'Move', at=(7, 4)))
    loaded = combat._load_session(mid)
    spirit = next(a for a in loaded.engine.state.actors.values()
                  if a.summon and a.summon.get('group') == 'bonded_spirit' and a.owner_id == LEFT)
    before = dict(loaded.engine.state.actors[LEFT].resources)
    pool = next(p for p in before if p in ('resource:core.qi', 'resource:core.stamina', 'resource:core.resonance'))
    fixed_dice(monkeypatch, [1 if outcome == 'miss' else 19] * 100)
    send = cast_sender(combat, table, mid, 'Gong Jian', target=spirit.entity_id)
    if auto:
        action = next(c for c in loaded.engine.legal_candidates()
                      if 'Gong Jian' in c.display_name and spirit.entity_id in c.target_ids)
        force_ai_candidate(combat, mid, RIGHT, action.candidate_id)
        send = lambda answers=(): table.auto_step(mid, 0, list(answers))
    result = send()
    assert result['status'] == 'REACTION_REQUIRED', result
    answers = [{**result['reaction']['context'], 'selection': 'DECLINE' if outcome == 'decline' else 'USE'}]
    result = send(answers)
    assert result['status'] == 'COMMITTED', result
    fresh = CombatService(ROOT, tmp_path)._load_session(mid)
    owner = fresh.engine.state.actors[LEFT]
    assert owner.resources[pool] == before[pool]
    strains = [c for c in owner.conditions.values() if c.condition_id == 'condition:typed.spirit_bond_strain']
    assert len(strains) == 0
    # No strain was gained, so the named pool may be absent; absent means 0.
    assert owner.resources.get('resource:named.bond_strain', 0) == 0
    assert owner.reaction_available == (outcome == 'decline')
    assert fresh.mechanical.replay()['status'] == 'PASS'
