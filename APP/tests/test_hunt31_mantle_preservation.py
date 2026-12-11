"""The chosen Digestive Mantle benefit must survive a table commit and a reload (AUTO14f1, AUTO14r1f1).

The benefit is now the typed ``digestive_mantle`` state the Mantle option puts on (combat/ext/states.py); the
``condition:typed.digestive_mantle`` data the stripped hunger plug-in kept (meal kind, benefits list, elemental type,
fly speed) has no live writer since STRIP0A moved combat/ext/hunger_riders.py to reference/addons/, so the tests that
read that data are deleted rather than repointed (MAINREDMANTLE1)."""
from tests.hunt31_support import OWNER, act, fixture, finish_choices, pick, reload, send

MANTLE = 'HUNGER_BASE_DIGESTIVE_MANTLE'
MARROW = 'tianxia.talent.hunger.marrow_furnace_pulse'
CONDITION = 'condition:typed.digestive_mantle'
STATE = 'condition:typed.state.digestive_mantle'


def _mantle(combat, table, mid, text, option=None):
    """Play a Mantle option and answer every choice the table asks, the printed meal question included."""
    candidate = pick(table, mid, text)
    result = send(combat, table, mid, candidate, False)
    return finish_choices(lambda answers: send(combat, table, mid, candidate, False, answers), result, option=option)


def _mantle_data(engine):
    # Retained for tests/test_a2_hunger_fix_round.py and tests/test_a2_hunger_second_pass.py, which import it from here.
    actor = engine.state.actors[OWNER]
    held = next(row for row in actor.conditions.values() if row.condition_id == CONDITION)
    return held.data


def _turn_to(table, mid, actor_id):
    """End turns the way a table with one manual character in it waits for the others.

    Retained for tests/test_a2_hunger_fix_round.py and tests/test_a2_hunger_second_pass.py."""
    for _ in range(10):
        if table.state(mid)['menu']['actor_id'] == actor_id:
            return
        assert act(table, mid, table.state(mid)['menu']['end_turn'])['status'] == 'COMMITTED'
    raise AssertionError('turn not reached')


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
    assert isinstance(data['numbers']['pb'], int) and isinstance(data['numbers']['cl'], int), data
