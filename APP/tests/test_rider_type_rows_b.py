"""Rider rows retyped to general blocks (RIDERTYPE1B).

Each test runs the ability at the table and reads the printed effect's own
engine result: one level of Exhaustion from Darklands Cry, two of Fourfold
Formation's Officer's Command orders (Brace, Rise), and Hammer Rebuke's
successful save leaving opportunity attacks alone.
"""
import json
from functools import cache

from combat.ext.forged_exhaustion import level
from combat.factory_compiler import TYPED_AUTHORITY
from tests.auto_worker1_support import ALLY, RIGHT, act, fight, reload, settle, turn

DARKLANDS_CRY = "tianxia.talent.warleader.darklands_cry"
HAMMER_REBUKE = "tianxia.talent.blacksmith.hammer_rebuke"
FOURFOLD = "tianxia.subpath.qi.banner_cultivator.feature.fourfold_formation"
# The reviewed option order: Best fit, Reposition, Seize the Opening, Brace, Rise, Remember Courage,
# Shift the Standard.
BRACE, RISE = 3, 4


@cache
def _authority() -> dict:
    return json.loads(TYPED_AUTHORITY.read_bytes())["mechanics"]


def _hammer_rebuke_save() -> dict:
    return next(effect for effect in _authority()[HAMMER_REBUKE]["effects"] if effect["type"] == "save")


def test_darklands_cry_gives_one_exhaustion_level_on_a_failed_save(tmp_path):
    # Four prepared levels give the target -8 on saves, so its Constitution save fails
    # whatever the d20 shows; the Cry then adds exactly one level. A lucky die cannot
    # turn this into a successful save and hide the row.
    four_levels = {"type": "exhaustion", "amount": 4, "applies_to": "target"}
    c, t, m = fight(tmp_path, [DARKLANDS_CRY], prepare=[four_levels], prepare_target="ANY_CREATURE",
                    right_score=1)
    settle(lambda answers: act(t, m, "Prepare", answers, target_id=RIGHT))
    assert level(reload(c, m).state.actors[RIGHT]) == 4
    settle(lambda answers: act(t, m, "Darklands Cry", answers))
    assert level(reload(c, m).state.actors[RIGHT]) == 5


def test_hammer_rebuke_successful_save_does_not_deny_opportunity_attacks(tmp_path):
    # A save DC of 1 and a +5 Constitution save make the save succeed every time.
    # The Bible prints the no-opportunity-attack result on a FAILED save only.
    c, t, m = fight(tmp_path, prepare=[_hammer_rebuke_save()], prepare_target="HOSTILE_ENTITY",
                    left_save_dc=1, right_score=20)
    settle(lambda answers: act(t, m, "Prepare", answers, target_id=RIGHT))
    target = reload(c, m).state.actors[RIGHT]
    assert not any(condition.condition_id.endswith(".no_opportunity_attacks")
                   for condition in target.conditions.values())


def test_hammer_rebuke_failed_save_carries_the_no_opportunity_attack_choice():
    # The failed-save pick has no live reader (the old add-on was stripped), so this
    # checks the reviewed row itself rather than reviving it.
    save = _hammer_rebuke_save()
    assert save["on_success"] == []
    choices = [effect for effect in save["on_fail"] if effect["type"] == "hammer_rebuke_choice"]
    assert len(choices) == 1
    evidence = choices[0]["evidence"]
    assert evidence.startswith("Failed Save:")
    # Structured, not prose: the public export scrambles book text of 8+ words, so
    # the option wording cannot be quoted here. It keeps the punctuation, numbers,
    # units and capitalised terms, so the option count and their markers survive.
    options = evidence.split(", ")
    assert len(options) == 4  # three options, then the duration clause
    assert options[1].endswith("-10 feet")
    assert options[2].startswith("or D")
    assert options[3].endswith("turn.")


def test_fourfold_brace_gives_the_ally_advantage_on_its_next_save(tmp_path):
    c, t, m = fight(tmp_path, [FOURFOLD], ally={}, reaction_ask=False,
                    reaction_options={FOURFOLD: BRACE})
    turn(t, m, ALLY)
    ally = reload(c, m).state.actors[ALLY]
    row = next(condition for condition in ally.conditions.values()
               if condition.condition_id.endswith(".save_against"))
    assert row.data["rule"]["save_against"]["mode"] == "ADVANTAGE"


def test_fourfold_rise_stands_the_prone_ally_up(tmp_path):
    prone = {"type": "condition", "condition": "prone", "applies_to": "target"}
    c, t, m = fight(tmp_path, [FOURFOLD], ally={}, prepare=[prone], prepare_target="ANY_CREATURE",
                    reaction_ask=False, reaction_options={FOURFOLD: RISE})
    settle(lambda answers: act(t, m, "Prepare", answers, target_id=ALLY))
    assert any(condition.condition_id.endswith(".prone")
               for condition in reload(c, m).state.actors[ALLY].conditions.values())
    turn(t, m, ALLY)
    assert not any(condition.condition_id.endswith(".prone")
                   for condition in reload(c, m).state.actors[ALLY].conditions.values())
