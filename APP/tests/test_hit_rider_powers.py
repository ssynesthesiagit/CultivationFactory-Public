"""Powers that add something to a hit: one table per shape, so a record that stops compiling or firing is caught.

Every script die after the attack roll is a 1 (extra dice then add their count, and a save fails) unless a row says otherwise."""
import pytest

from combat.gate2_runtime_models import ActionIntent
from combat.typed_reactions import opportunity_permitted_against
from combat.zones import sync_inside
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
    total = 0
    for event in f.e.events:
        if event.event_type != "DAMAGE_COMMITTED":
            continue
        p = event.payload
        if p["damage_type"] == kind:
            total += p["hp_damage"]
        elif p["damage_type"] == "MIXED":
            total += sum(part["dealt"] for part in p["damage_components"][1:] if part["damage_type"] == kind)
    return total


def has(f, word):
    return any(word in str(c) for c in f.foe.conditions)


def speed(f):
    return f.e._effective_speed(f.foe)


# A choice on the Unarmed Strike button, paid on the hit.
PRESSURE = "tianxia.subpath.body.shinobi.feature.pressure_point_strike"


@pytest.mark.parametrize("ids, pools, label, dice, read, expected", [
    ([PRESSURE], {"primary": "Stamina", "stamina": 5}, "Speed -10", [15, 2, 1], lambda f: (speed(f), f.pool("stamina")), (20, 4)),
    ([PRESSURE], {"primary": "Stamina", "stamina": 5}, "Speed -10", [15, 20], lambda f: (speed(f), f.foe.reaction_available), (30, False)),
], ids=["pressure-fail", "pressure-success"])
def test_hit_choice(ids, pools, label, dice, read, expected):
    f = Fight(ids, **pools)
    press(f, next(b for b in buttons(f) if b.startswith("Unarmed Strike + ") and label in b), dice)
    assert read(f) == expected


# A free reaction to my own hit.
BLOOD = T + "blood.bloodletting_strike_thread_augment"
FEAST = T + "blood.crimson_feast_thread"
FEVER = T + "disease.contaminated_wound_trigger_hit_with_weapon_or_fever_seed_1_turn_1_cp"


def feast_setup(f):
    f.foe.current_hp = 900
    press(f, "Blood Thread", [15, 15, 1, 1])  # rolls at Disadvantage


@pytest.mark.parametrize("ability, setup, read, expected", [
    (BLOOD, None, lambda f: (dealt(f, "NECROTIC"), has(f, "bleeding")), (2, True)),
    (FEAST, feast_setup, lambda f: dealt(f, "NECROTIC") >= 3, True),
    (FEVER, None, lambda f: (dealt(f, "NECROTIC") + dealt(f, "POISON"), has(f, "contagion"), f.pool("qi")), (4, True, 4)),
], ids=["bloodletting", "crimson-feast", "contaminated-wound"])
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
    ("FIRE_TAL_BURNING_WEAPON", "Burning Weapon", None, lambda f: (dealt(f, "FIRE") > 0, has(f, "burning")), (True, True)),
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
    assert speed(f) == 15  # the strike's 10 and the waning's 5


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
    assert not opportunity_permitted_against(f.e, f.foe, f.me)
    f.foe.conditions = {key: held for key, held in f.foe.conditions.items() if "off_rhythm" not in held.condition_id}
    sync_inside(f.e, "test:beat-regained")
    assert opportunity_permitted_against(f.e, f.foe, f.me)


def test_a_burn_on_molten_burning_keeps_the_stronger_one():
    f = Fight([T + "magma.lava_spit_action_15_ft_cone_1_cp"], cl=17)
    press(f, "Lava Spit at 4,6", target=None)  # burning for 3d6 a turn
    f._give(FOE, {"type": "condition", "condition": "burning", "applies_to": "target"})
    held = [c.data for c in f.foe.conditions.values() if c.condition_id == "condition:typed.burning"]
    assert len(held) == 1 and held[0].get("ongoing_effects")


def test_crimson_feast_on_save_damage_heals_only_from_its_own_damage():
    f = Fight([FEAST], qi=5)
    f.me.current_hp = 10
    f.foe.current_hp = 900
    f._give(FOE, {"type": "mark", "mark": "Blood Thread", "applies_to": "target"})
    f.i_force_save(FOE, "DEX", on_fail=[{"type": "damage", "applies_to": "target", "flat": 8, "damage_types": ["fire"]}])
    assert dealt(f, "NECROTIC") > 0
    assert f.me.current_hp == 10 + dealt(f, "NECROTIC") // 2
