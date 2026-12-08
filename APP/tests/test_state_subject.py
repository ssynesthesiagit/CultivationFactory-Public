"""A state row lands on the creature its applies_to names, not always on its user.

Magma's Furnace Mantle prints (authority/bible/02_aspects_of_the_dao/45_magma.md:71): "the first hostile
creature that starts its turn within 5 feet of you each round takes PB Fire damage and suffers Heat Pressure
until the start of its next turn." The state belongs to that hostile creature; the user keeps none of it.
"""

from pathlib import Path

from combat.ext import states
from tests.hunt14_support import ME, FOE, act, fight, reload

ROOT = Path(__file__).resolve().parents[1]
MAGMA_BIBLE = ROOT / "authority" / "bible" / "02_aspects_of_the_dao" / "45_magma.md"
HEAT = "condition:typed.state.heat_pressure"
SEEN = "condition:typed.state.auspice_seen"


def _bible_line(number):
    return MAGMA_BIBLE.read_text(encoding="utf-8").splitlines()[number - 1]


def _context(engine, actor, target):
    source = next(iter(engine.action_catalog)).source_definition_id
    return states.context(engine, actor, source, [target] if target is not None else [])


def _carries(engine, actor_id, condition_id):
    return any(condition.condition_id == condition_id
               for condition in engine.state.actors[actor_id].conditions.values())


def test_heat_pressure_lands_on_the_target_until_its_next_turn(tmp_path):
    printed = _bible_line(71)
    assert "suffers Heat Pressure until the start of its next turn" in printed
    _, table, mid = fight(tmp_path, mantle=True, seed=7)
    act(table, mid, "TAL_MAGMA_FURNACE_MANTLE")
    for _ in range(20):
        if _carries(reload(tmp_path, mid), FOE, HEAT):
            break
        act(table, mid, "end")
    else:
        raise AssertionError("Furnace Mantle never applied Heat Pressure to the hostile creature")

    loaded = reload(tmp_path, mid)
    assert _carries(loaded, FOE, HEAT)
    assert not _carries(loaded, ME, HEAT), "the user must not carry the target's Heat Pressure"

    # if_state reads the same subject: the nested rows run against the target that holds the state.
    me, foe = loaded.state.actors[ME], loaded.state.actors[FOE]
    states.if_state(_context(loaded, me, foe), {"type": "if_state", "names": ["heat_pressure"],
                                                "applies_to": "target",
                                                "effects": [{"type": "state", "name": "auspice_seen",
                                                             "applies_to": "target"}]})
    assert _carries(loaded, FOE, SEEN)
    assert not _carries(loaded, ME, SEEN)

    # The printed turn edge: gone at the start of the target's next turn, after table commits and reloads.
    for _ in range(20):
        if not _carries(reload(tmp_path, mid), FOE, HEAT):
            break
        act(table, mid, "end")
    else:
        raise AssertionError("Heat Pressure outlived the start of the target's next turn")


def test_a_state_row_without_applies_to_still_lands_on_the_user(tmp_path):
    _, _, mid = fight(tmp_path, mantle=True, seed=7)
    loaded = reload(tmp_path, mid)
    me = loaded.state.actors[ME]
    states.state(_context(loaded, me, None), {"type": "state", "name": "self_check", "duration": "one_minute"})
    assert _carries(loaded, ME, "condition:typed.state.self_check")
