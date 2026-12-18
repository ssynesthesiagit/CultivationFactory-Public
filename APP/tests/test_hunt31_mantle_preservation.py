"""The chosen Digestive Mantle benefit must survive a table commit and a reload (AUTO14f1, AUTO14r1f1).

The benefit is now the typed ``digestive_mantle`` state the Mantle option puts on (``combat/typed_executor.py``'s
``state``, reached from ``combat/effect_kinds.py``); the
``condition:typed.digestive_mantle`` data the stripped hunger plug-in kept (meal kind, benefits list, elemental type,
fly speed) has no live writer since STRIP0A moved combat/ext/hunger_riders.py to reference/addons/, so the tests that
read that data are deleted rather than repointed (MAINREDMANTLE1).  This keeper also holds the Merit test merged
in from test_hunt31_merit.py, whose hunt28 fixture and send differ from hunt31's and are aliased below."""
import pytest
from combat.typed_executor import bears_mark
from tests.hunt28_support import fixture as hunt28_fixture, send as hunt28_send
from tests.hunt31_support import ALLY, OWNER, act, fixture, finish_choices, options, pick, reload, send

MANTLE = 'HUNGER_BASE_DIGESTIVE_MANTLE'
MARROW = 'tianxia.talent.hunger.marrow_furnace_pulse_mantle'
STATE = 'condition:typed.state.digestive_mantle'
MERIT = 'tianxia.talent.karma.grace_exchange_oathcraft#merit_becomes_armor'


def _mantle(combat, table, mid, text, option=None):
    """Play a Mantle option and answer every choice the table asks, the printed meal question included."""
    candidate = pick(table, mid, text)
    result = send(combat, table, mid, candidate, False)
    return finish_choices(lambda answers: send(combat, table, mid, candidate, False, answers), result, option=option)


def test_the_chosen_benefits_survive_a_commit_and_a_reload(monkeypatch, tmp_path):
    """The chosen benefit is carried as the state payload's pick (with the Proficiency Bonus and Cultivation Level it
    was made with as integers), on the typed ``digestive_mantle`` state condition, so a reloaded table reads the
    benefit the Mantle was cast with."""
    combat, table, mid = fixture(monkeypatch, tmp_path, [MANTLE, MARROW], resources={'resource:named.satiety': 6})
    assert _mantle(combat, table, mid, 'Digestive Mantle: Predator Step')['status'] == 'COMMITTED'
    fresh = reload(combat, mid)
    actor = fresh.state.actors[OWNER]
    held = [row for row in actor.conditions.values() if row.condition_id == STATE]
    assert len(held) == 1, [row.condition_id for row in actor.conditions.values()]
    data = held[0].data
    assert data['payload']['pick'] == 'Predator Step', data
    assert data['numbers'] == {'pb': 4, 'cl': 10}, data


# ------------------------------------------------------------------------------------- Merit Becomes Armor (merged from test_hunt31_merit.py)
# Merit pays a caster-owned Grace Imprint at the persisted table boundary.  It uses hunt28's fixture and send, aliased
# above, because hunt31's fixture has no setup_mark and hunt31's send re-selects its candidate.
@pytest.mark.parametrize('auto', [False, True])
@pytest.mark.parametrize('mark_owner', [None, OWNER, ALLY])
def test_merit_requires_and_consumes_own_grace(tmp_path, auto, mark_owner):
    combat, table, mid = hunt28_fixture(tmp_path, [MERIT],
        setup_mark=(mark_owner, 'Grace Imprint') if mark_owner else None)
    if mark_owner:
        while table.state(mid)['menu']['actor_id'] != mark_owner:
            act(table, mid, table.state(mid)['menu']['end_turn'])
        mark = next(o['candidate_id'] for o in options(table, mid, 'Prepare prerequisite mark') if o['target_ids'] == [ALLY])
        assert act(table, mid, mark)['status'] == 'COMMITTED'
        while table.state(mid)['menu']['actor_id'] != OWNER:
            act(table, mid, table.state(mid)['menu']['end_turn'])
    candidates = [o for o in options(table, mid, 'Merit Becomes Armor') if o['target_ids'] == [ALLY]]
    assert bool(candidates) == (mark_owner == OWNER)
    if candidates:
        before = reload(combat, mid).state.actors[OWNER].resources['resource:core.qi']
        assert hunt28_send(combat, table, mid, candidates[0]['candidate_id'], auto)['status'] == 'COMMITTED'
        engine = reload(combat, mid)
        assert not bears_mark(engine.state.actors[ALLY], OWNER, 'Grace Imprint')
        assert engine.state.actors[OWNER].resources['resource:core.qi'] == before - 3
        assert any(m.target_field == 'armor_class' and m.value == 2 for m in engine.state.actors[ALLY].modifiers.values())
