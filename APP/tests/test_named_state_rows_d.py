"""NAMEDSTATE1D (slice D): retyped per-ability named states now run as the general
``state`` / ``if_state`` pair.

Living Wax Form's ``wax_form_lifecycle`` row and Scarlet Mist Form's ``mist_form``
row were one-off types only a stripped add-on read, so the timed form was never
recorded. They are now ``state`` rows (plus, for Mist Form, the general
``creature_passage`` marker). Printed form, from the pinned Bible:

* Living Wax Form -- "Bonus Action | Duration: 1 minute (no Concentration)";
  pick a stance on activation (80_wax.md, "Living Wax Form").
* Scarlet Mist Form -- "Bonus Action, Conc 1 min, 6 CP" (11_blood.md).

Each test activates the real talent through the table, checks the named state is
set and a synthetic ``if_state`` reader action only fires while it runs, checks a
printed sibling benefit applies, then ends turns until the printed duration
passes and the state is gone. The reader is a synthetic setup action (live table
helpers only); the abilities under test come from the authority.
"""

from pathlib import Path

from tests.auto_worker1_support import LEFT, RIGHT, act, fight, reload, settle, turn


BIBLE = Path(__file__).parents[1] / "authority" / "bible"

WAX_FORM = "TAL_WAX_LIVING_WAX_FORM"
WAX_STATE = "condition:typed.state.living_wax_form"
WAX_SET_STATE = "condition:typed.state.living_wax_form_set_body"
MIST_FORM = "tianxia.talent.blood.scarlet_mist_form"
MIST_STATE = "condition:typed.state.scarlet_mist_form"
PASSAGE = "condition:typed.creature_passage"


def _reader(state_name):
    """A synthetic setup action whose damage lands only while ``state_name`` runs."""
    return [("State Reader", {
        "effects": [{
            "type": "if_state",
            "names": [state_name],
            "effects": [{
                "type": "damage",
                "applies_to": "target",
                "flat": 5,
                "formula": "none",
                "damage_types": ["force"],
                "duration": "instant",
                "evidence": "synthetic state reader",
            }],
        }],
        "target_kind": "HOSTILE_ENTITY",
        "economy": "NONE",
    })]


def _has(engine, actor_id, condition_id):
    return any(c.condition_id == condition_id for c in engine.state.actors[actor_id].conditions.values())


def _foe_hp(engine):
    return engine.state.actors[RIGHT].current_hp


def _end_through_expiry(combat, table, mid, actor_id, condition_id, bound=60):
    """End committed table turns until the state expires; return (last round seen, first round gone).

    The printed minute is ten rounds from activation, counted on the engine's round clock, so a
    check that only says "gone within N turn ends" would pass for an early end too."""
    last_present = None
    for _ in range(bound):
        engine = combat._load_session(mid).engine
        if _has(engine, actor_id, condition_id):
            last_present = engine.state.round_number
        elif last_present is not None:
            return last_present, engine.state.round_number
        table.state(mid)
        result = act(table, mid, "end")
        assert result["status"] == "COMMITTED", result
    raise AssertionError(f"{condition_id} did not end within {bound} turn ends")


def test_living_wax_form_state_reader_and_one_minute_expiry(tmp_path):
    bible = (BIBLE / "02_aspects_of_the_dao" / "80_wax.md").read_text(encoding="utf-8")
    assert "Living Wax Form" in bible
    assert "Duration:** 1 minute (no Concentration)" in bible

    combat, table, mid = fight(
        tmp_path, [WAX_FORM], spheres=["tianxia.sphere.wax"], cl=10,
        maximum_rounds=30, extra_actions=_reader("living_wax_form"))
    engine = reload(combat, mid)
    assert not _has(engine, LEFT, WAX_STATE)

    settle(lambda a: act(table, mid, "State Reader", a, target_id=RIGHT))
    engine = reload(combat, mid)
    foe_hp = _foe_hp(engine)

    settle(lambda a: act(table, mid, "Living Wax Form: Set Body", a))
    engine = reload(combat, mid)
    activated_round = engine.state.round_number
    assert _has(engine, LEFT, WAX_STATE)
    assert _has(engine, LEFT, WAX_SET_STATE)
    # Set Body's printed benefit runs with the form (twice CL Temporary HP at CL10).
    assert engine.state.actors[LEFT].temporary_hp == 20

    settle(lambda a: act(table, mid, "State Reader", a, target_id=RIGHT))
    engine = reload(combat, mid)
    assert _foe_hp(engine) == foe_hp - 5

    last_present, first_gone = _end_through_expiry(combat, table, mid, LEFT, WAX_STATE)
    assert last_present == activated_round + 9, "a one-minute form lasts ten rounds"
    assert first_gone == activated_round + 10
    turn(table, mid, LEFT)
    engine = reload(combat, mid)
    assert not _has(engine, LEFT, WAX_STATE)

    settle(lambda a: act(table, mid, "State Reader", a, target_id=RIGHT))
    assert _foe_hp(reload(combat, mid)) == foe_hp - 5
    assert combat._load_session(mid).verify()["status"] == "PASS"


def test_scarlet_mist_form_state_reader_and_concentration_expiry(tmp_path):
    bible = (BIBLE / "02_aspects_of_the_dao" / "11_blood.md").read_text(encoding="utf-8")
    assert "Scarlet Mist Form (Bonus Action, Conc 1 min, 6 CP)" in bible

    combat, table, mid = fight(
        tmp_path, [MIST_FORM], spheres=["tianxia.sphere.blood"], cl=15,
        maximum_rounds=30, extra_actions=_reader("scarlet_mist_form"))
    engine = reload(combat, mid)
    assert not _has(engine, LEFT, MIST_STATE)

    settle(lambda a: act(table, mid, "State Reader", a, target_id=RIGHT))
    engine = reload(combat, mid)
    foe_hp = _foe_hp(engine)

    settle(lambda a: act(table, mid, "Scarlet Mist Form", a))
    engine = reload(combat, mid)
    activated_round = engine.state.round_number
    assert _has(engine, LEFT, MIST_STATE)
    assert _has(engine, LEFT, PASSAGE)
    resistances = {(m.target_field, m.value) for m in engine.state.actors[LEFT].modifiers.values()}
    assert {("damage_resistance", kind) for kind in ("BLUDGEONING", "PIERCING", "SLASHING")} <= resistances

    settle(lambda a: act(table, mid, "State Reader", a, target_id=RIGHT))
    engine = reload(combat, mid)
    assert _foe_hp(engine) == foe_hp - 5

    last_present, first_gone = _end_through_expiry(combat, table, mid, LEFT, MIST_STATE)
    assert last_present == activated_round + 9, "a one-minute form lasts ten rounds"
    assert first_gone == activated_round + 10
    turn(table, mid, LEFT)
    engine = reload(combat, mid)
    assert not _has(engine, LEFT, MIST_STATE)

    settle(lambda a: act(table, mid, "State Reader", a, target_id=RIGHT))
    assert _foe_hp(reload(combat, mid)) == foe_hp - 5
    assert combat._load_session(mid).verify()["status"] == "PASS"
