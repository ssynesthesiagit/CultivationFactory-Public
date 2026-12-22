"""Powers that add something to a hit: one table per shape, so a record that stops compiling or firing is caught.

Every script die after the attack roll is a 1 (extra dice then add their count, and a save fails) unless a row says otherwise."""
import pytest

from combat.gate2_runtime_models import ActionIntent
from tests.foundation_fight import Fight
from tests.h1_support import FOE, ME, ready, script, use

T = "tianxia.talent."
FAIL = [15] + [1] * 8


def buttons(f):
    return [c.display_name for c in f.e.legal_candidates()]


def press(f, name, dice=FAIL, target=FOE):
    f.e.state.current_actor_id = ME
    ready(f.e)
    script(f.e, dice)
    use(f.e, name, target)


def dealt(f, kind):
    return sum(x.payload["hp_damage"] for x in f.e.events if x.event_type == "DAMAGE_COMMITTED" and x.payload.get("damage_type") == kind)


def has(f, word):
    return any(word in str(c) for c in f.foe.conditions)


def speed(f):
    return f.e._effective_speed(f.foe)


# A choice on the Unarmed Strike button, paid on the hit.
PRESSURE = "tianxia.subpath.body.shinobi.feature.pressure_point_strike"
KENSEI = "tianxia.subpath.body.kensei.feature.blade_fist"
BONE = "insight.sword-bone-insight"
THORN = "tianxia.subpath.body.black_thorn_demon_body.feature.thorn_flesh_armory"


@pytest.mark.parametrize("ids, pools, label, dice, read, expected", [
    ([PRESSURE], {"primary": "Stamina", "stamina": 5}, "Speed -10", [15, 2, 1], lambda f: (speed(f), f.pool("stamina")), (20, 4)),
    ([PRESSURE], {"primary": "Stamina", "stamina": 5}, "Speed -10", [15, 20], lambda f: (speed(f), f.foe.reaction_available), (30, False)),
    ([KENSEI], {}, "Slashing", FAIL, lambda f: dealt(f, "SLASHING"), 4),
    ([BONE], {}, "Speed", FAIL, speed, 25),
    ([THORN], {"demon_spine": 3}, "Armory", FAIL, lambda f: (dealt(f, "PIERCING"), has(f, "bleeding"), f.pool("demon_spine")), (2, True, 2)),
], ids=["pressure-fail", "pressure-success", "blade-fist", "sword-bone", "thorn-armory"])
def test_hit_choice(ids, pools, label, dice, read, expected):
    f = Fight(ids, **pools)
    press(f, next(b for b in buttons(f) if b.startswith("Unarmed Strike + ") and label in b), dice)
    assert read(f) == expected


def test_choice_on_another_button():
    f = Fight(["PRESSURE_POINTS_BASE_NUMBING_POINT", "PRESSURE_POINTS_BASE_TOUCH_THE_POINT"], qi=5)
    press(f, "Touch the Point + Numbing Point: Numb Arm")
    assert has(f, "mark.point") and f.foe.modifiers


# A free reaction to my own hit.
BLOOD = T + "blood.bloodletting_strike_thread_augment"
FEAST = T + "blood.crimson_feast_thread"
FEVER = T + "disease.contaminated_wound_trigger_hit_with_weapon_or_fever_seed_1_turn_1_cp"


def feast_setup(f):
    f.foe.current_hp = 900
    press(f, "Blood Thread", [15, 15, 1, 1])  # rolls at Disadvantage


@pytest.mark.parametrize("ability, setup, read, expected", [
    (BLOOD, None, lambda f: (dealt(f, "NECROTIC"), has(f, "bloodletting")), (2, True)),
    (FEAST, feast_setup, lambda f: dealt(f, "NECROTIC") >= 3, True),
    (FEVER, None, lambda f: (dealt(f, "NECROTIC") + dealt(f, "POISON"), has(f, "contagion"), f.pool("qi")), (3, True, 4)),
    ("TAL_EARTH_WEIGHT_SEAL_STRIKE", None, lambda f: has(f, "check_mode"), True),
], ids=["bloodletting", "crimson-feast", "contaminated-wound", "weight-seal"])
def test_hit_reaction(ability, setup, read, expected):
    f = Fight([ability], qi=5)
    if setup:
        setup(f)
    press(f, "Unarmed Strike")
    assert read(f) == expected


# A timed stance that adds to later hits.
def walk_twenty(f):
    for x, y in ((1, 6), (3, 5)):
        c = next(c for c in f.e.legal_candidates() if c.display_name.startswith("Move") and c.destination and (c.destination.x, c.destination.y) == (x, y))
        f.e.execute_intent(ActionIntent(intent_id=f"m{x}{y}", decision_id=c.decision_id, candidate_id=c.candidate_id,
                                        state_version=c.state_version, actor_id=ME, target_ids=(), destination=c.destination))


@pytest.mark.parametrize("ability, button, between, read, expected", [
    ("FIRE_TAL_BURNING_WEAPON", "Burning Weapon", None, lambda f: (dealt(f, "FIRE"), has(f, "burning")), (3, True)),
    # base strike 1 + its own 3d8 after the walk
    (T + "athletics.speed_boost_focus", "Speed Boost", walk_twenty, lambda f: dealt(f, "BLUDGEONING") >= 6, True),
], ids=["burning-weapon", "speed-boost"])
def test_stance_rider(ability, button, between, read, expected):
    f = Fight([ability], qi=5, focus=1)
    press(f, button, target=None)
    ready(f.e)
    if between:
        between(f)
    script(f.e, FAIL)
    use(f.e, "Unarmed Strike", FOE)
    assert read(f) == expected


# One ability that only changes another.
def test_upgrade():
    f = Fight(["TAL_YIN_SPENDING_A_WANING_MARK", "TAL_YIN_STILL_THE_BRIGHT_STRIKE"], qi=5)
    f._give(FOE, {"type": "mark", "mark": "Waning Mark", "applies_to": "target"})
    f.foe_hits(20)
    assert speed(f) == 20


# Something that answers another event of mine.
def test_on_cultivation_point_spend():
    note = T + "music.dissonant_note_action_60_ft_1_cp"
    f = Fight(["insight.legacy-musical-resonance", note], qi=5)
    press(f, "Dissonant Note")
    assert f.ally.temporary_hp == 4
    f.ally.temporary_hp = 0
    press(f, "Dissonant Note")
    assert f.ally.temporary_hp == 0  # once per round


def test_on_off_rhythm():
    f = Fight([T + "drunken_style.laughing_feint"], qi=5)
    f._give(FOE, {"type": "mark", "mark": "Off-Rhythm", "applies_to": "target"})
    assert f.me.turn_flags.get("spark_step_ignore_oa_from") == FOE
