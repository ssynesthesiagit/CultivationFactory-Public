"""Pools, marks and bonuses that hold at an event or in a state: one table per shape, so a record that stops compiling or firing is caught."""
import pytest

from combat import typed_reactions
from combat.gate2_runtime_models import ActionIntent, DiceSpec
from tests.foundation_fight import Fight
from tests.h1_support import ALLY, FOE, ME, ready, script, use

T = "tianxia.talent."
EYE = T + "the_hidden_eye."


def mark(f, name, who=FOE):
    f._give(who, {"type": "mark", "mark": name, "applies_to": "target"})


def marked(f, name):
    return any(name.lower().replace(" ", "_") in str(c).lower().replace(" ", "_") for c in f.foe.conditions.values())


def turn_start(f, who=ME):
    f.e.state.current_actor_id = who
    typed_reactions.on_turn_start(f.e, f.e.state.actors[who])


def press(f, name, target=None, dice=(15, 15, 1, 1, 1, 1, 1, 1, 1, 1)):
    f.me.reaction_available = True
    f.e.state.current_actor_id = ME
    ready(f.e)
    script(f.e, list(dice))
    use(f.e, name, target)


def kill(f):
    f.foe.current_hp = 1
    f.me_hits()


def fill_uses(f):
    for key in f.me.resources:
        if "uses" in key:
            f.me.resources[key] = 1


# A pool that comes back when something happens.
@pytest.mark.parametrize("ids, pool, mark_name, expected", [
    (["TAL_DAEMONIC_CULTIVATION_DEVOUR_ESSENCE"], "devoured_essence", None, 1),
    ([EYE + "research_talents_combat_payoffs_vs_analyzed_foes#adroit_focus"], "focus", "Analyzed", 1),
    ([EYE + "research_talents_combat_payoffs_vs_analyzed_foes#adroit_focus"], "focus", None, 0),
    (["insight.red-execution-discipline"], "focus", "Execution Mark", 1),
], ids=["devour-essence", "adroit-focus", "adroit-unmarked", "red-execution"])
def test_pool_on_a_kill(ids, pool, mark_name, expected):
    f = Fight(ids, **{pool: 0})
    if mark_name:
        mark(f, mark_name)
    kill(f)
    assert f.pool(pool) == expected


def test_radiance_once_a_scene():
    f = Fight(["insight.radiance-s-blessing"], qi=0)
    fill_uses(f)
    turn_start(f)
    assert f.pool("qi") == 4
    f.me.resources["resource:core.qi"] = 0
    f.next_round()
    turn_start(f)
    assert f.pool("qi") == 0


def test_savage_temp_hp():
    f = Fight(["tianxia.talent.berserker.savage_focus_sanguine_invigoration#savage"])
    kill(f)
    assert f.me.temporary_hp == 10


# A state I enter, then a miss pays it off.
FALSE = T + "jester.false_opening_pratfall_focus"
REED = T + "flowing_river.reed_in_storm_patient_water_focus#reed_in_storm"


def test_false_opening():
    f = Fight([FALSE], focus=0)
    ac = f.e._ac_modifier(f.me)
    f.foe_misses()
    assert f.pool("focus") == 0
    press(f, "False Opening")
    assert f.e._ac_modifier(f.me) == ac - 2
    f.foe_misses()
    assert f.pool("focus") == 1


def test_reed_in_storm():
    f = Fight([REED], focus=0)
    f.foe_misses()
    assert f.pool("focus") == 0
    press(f, "Dodge")
    f.foe_misses()
    assert f.pool("focus") == 1


# Something on my hit against the right target.
def test_arc_primer():
    f = Fight([T + "lightning.ozone_reading_arc_primer"])
    press(f, "Ozone Reading & Arc Primer", FOE)
    assert marked(f, "Arc Primer")
    hp = f.foe.current_hp
    f._give(FOE, {"type": "damage", "flat": 5, "damage_types": ["lightning"], "applies_to": "target"})
    assert hp - f.foe.current_hp == 9 and not marked(f, "Arc Primer")


def test_comet_adept():
    f = Fight(["insight.comet-adept", "STARS_BASE_STARBOLT"], qi=5)
    mark(f, "Stellar Mark")
    press(f, "Starbolt", FOE)
    total = sum(x.payload["hp_damage"] for x in f.e.events if x.event_type == "DAMAGE_COMMITTED")
    assert 2000 - f.foe.current_hp == total and total > 0
    assert any(x.event_type == "MOVEMENT_COMMITTED" for x in f.e.events) and any(x.event_type == "PASSIVE_TRIGGERED" for x in f.e.events)


def test_absolute_exposure():
    name = EYE + "heaven_keeps_no_secret_from_the_patient_eye_absolute_exposure_assassination_mark"
    f = Fight([name])
    fill_uses(f)
    press(f, "Heaven Keeps No Secret from the Patient Eye", FOE)
    assert marked(f, "Analyzed")
    f.me_hits()
    assert any(x.event_type == "DAMAGE_ROLLED" and name in x.payload["reason"] for x in f.e.events)


def test_nightmare_feaster():
    f = Fight(["insight.nightmare-feaster", "tianxia.talent.dreams.nightmare_glimpse_nightmare"])
    press(f, "Nightmare Glimpse", FOE)
    assert f.me.temporary_hp == 4


# Answers to what the foe or an ally does.
def test_burden_the_blade():
    f = Fight([T + "earth.burden_the_blade_the_ground_keeps_score_burden"])
    weapon = next(a.source_definition_id for key, a in f.e.action_catalog.items() if key.endswith(".opportunity_attack"))
    hp = f.me.current_hp
    f.foe_hits(20, source=weapon)
    assert hp - f.me.current_hp == 20
    mark(f, "Burden Mark")
    hp = f.me.current_hp
    f.foe_hits(20, source=weapon)
    assert hp - f.me.current_hp == 10 and not marked(f, "Burden Mark")


def test_masters_presence():
    f = Fight([T + "warleader.core_shouts_morale_miracles#master_s_presence"])
    turn_start(f, ALLY)
    assert f.ally.temporary_hp == 4


def test_identify_rhythms():
    f = Fight([EYE + "research_talents_combat_payoffs_vs_analyzed_foes#identify_rhythms"])
    mark(f, "Analyzed")
    spec = {"attack_bonus": 5, "damage": DiceSpec(count=1, sides=4, modifier=0), "damage_type": "SLASHING", "reach_ft": 5}
    intent = ActionIntent(intent_id="x", decision_id="d", candidate_id="c", state_version=f.e.state.state_version, actor_id=FOE, target_ids=(ME,))
    f.me.reaction_available = True
    f.e.state.current_actor_id = FOE
    typed_reactions.on_attacked(f.e, f.foe, f.me, spec, intent)
    assert any(x.event_type == "REACTION_RESOLVED" for x in f.e.events)


def test_poise_marks_the_source():
    f = Fight(["insight.poise-tempered-presence"])
    fill_uses(f)
    f.save(ME, "WIS", success=True, condition="frightened")
    assert marked(f, "Beauty Mark")


def test_blood_reversal():
    f = Fight(["insight.legacy-blood-reversal", "BLOOD_BASE_BLOOD_THREAD"], qi=5)
    f.me.current_hp -= 20
    hp = f.me.current_hp
    press(f, "Blood Thread", FOE)
    assert f.me.current_hp - hp == 6 and f.pool("qi") <= 3


# Bonuses on my own moves.
def test_moving_target():
    f = Fight([T + "athletics.moving_target_motion"])
    ac = f.e._ac_modifier(f.me)
    f.e.state.current_actor_id = ME
    f.e._append_event("TURN_STARTED", "test", actor_id=ME, payload={})
    start = f.me.position
    moves = [c.display_name for c in f.e.legal_candidates() if c.display_name.startswith("Move to ")]
    away = lambda n: max(abs(int(v) - w) for v, w in zip(n[8:].split(","), (start.x, start.y)))
    press(f, max(moves, key=away))
    assert f.e._ac_modifier(f.me) == ac + 2


def test_seven_star_rhythm():
    f = Fight(["insight.seven-star-battle-rhythm", T + "stars.comets_anchors_seven_star_steps#seven_star_step"], qi=5)
    press(f, "Seven-Star Step")
    assert any("roll" in str(c).lower() for c in f.me.conditions.values())


def test_winter_tempered_body():
    f = Fight(["insight.winter-tempered-body", T + "ice.frost_sheathed_guard_bonus_action_30_ft_1_min_1_cp"], qi=5)
    press(f, "Frost-Sheathed Guard", ME)
    assert f.me.temporary_hp == 4 + 2 + 4


def test_burden_mark_adept_answers_a_spent_mark():
    f = Fight(["insight.burden-mark-adept"])
    mark(f, "Burden Mark")
    f._give(FOE, {"type": "spend_mark", "mark": "Burden Mark", "applies_to": "target"})
    assert any(x.event_type == "PASSIVE_TRIGGERED" for x in f.e.events)


@pytest.mark.parametrize("cl, extra", [(3, 1), (17, 2)], ids=["low", "high"])
def test_harmonic_weakness(cl, extra):
    f = Fight(["TAL_SOUND_HARMONIC_WEAKNESS"], cl=cl)
    f.foe.creature_types = ("Construct",)
    f.me_hits()
    assert marked(f, "Harmonic Weakness")
    hp = f.foe.current_hp
    press(f, "Unarmed Strike", FOE, dice=(15,) + (1,) * 8)
    thunder = sum(x.payload["hp_damage"] for x in f.e.events if x.event_type == "DAMAGE_COMMITTED" and "HARMONIC" in str(x.source_definition_id))
    assert thunder == extra, [(x.source_definition_id, x.payload) for x in f.e.events if x.event_type == "DAMAGE_COMMITTED"]
