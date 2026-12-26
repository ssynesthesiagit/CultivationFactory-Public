"""Powers that move someone: one test per shape, one row per ability, so a lost trigger, distance or upgrade is caught."""
import pytest

from combat import motion, needle, typed_reactions
from combat.gate2_runtime_models import ActionIntent, DiceSpec
from tests.foundation_fight import FOE, ME, Fight
from tests.h1_support import script

T = "tianxia.talent."
REEL = "TAL_DRUNKEN_STYLE_REELING_STEP"
WARD = T + "void.void_ward_reaction_when_you_ally_within_30_ft_takes_damage_1_cp_stamina"
STARPATH = T + "stars.starpath_step_bonus_action_20_ft_10_ft_aligned_1_cp"
FLOWING = "TAL_FLOWING_RIVER_FLOWING_RESPONSE"


@pytest.fixture
def steps(monkeypatch):
    """The player takes the first offered square of every granted step; yields the prompts."""
    asked = []

    def first(*args, **kwargs):
        if args[4] != "choice:needle.rider_step":
            return []
        asked.append(kwargs["prompt"])
        return [args[5][1]]

    monkeypatch.setattr(needle, "ask", first)
    return asked


def test_shield_skate_is_faster_over_difficult_ground():
    f = Fight([T + "shield.shield_skate_bonus_action_when_dashing_or_moving_downhill"])
    f.me_uses("Dash")
    f.me_uses("Shield Skate")
    assert motion.ignores_difficult(f.e, f.me) and f.e._effective_speed(f.me) == 50


def test_an_upgrade_lengthens_the_parent_move(steps):
    for ids, button, target, feet in (
            ([REEL, "TAL_DRUNKEN_STYLE_LOOSE_CUP_FOOTWORK"], "Reeling Step", FOE, 25),
            ([STARPATH, "insight.star-walking-immortal"], "Starpath Step", None, 40)):
        steps.clear()
        f = Fight(ids, qi=5)
        f.me_uses(button, target)
        granted = [e.payload["distance_ft"] for e in f.e.events if e.event_type == "MOVEMENT_GRANTED"]
        assert f"up to {feet} feet" in steps[0] if steps else granted[0] == feet, ids


def test_void_walking_guard_blinks_after_void_ward():
    f = Fight([WARD, T + "void.nullifying_strikes_barrier_erasure_spell_consumption#void_walking_guard"], qi=5)
    start = f.me.position
    f.foe_hits(20)
    assert f.me.position != start and f.me.current_hp > f.me.maximum_hp - 20


def test_wave_breaker_answers_a_ranged_weapon_attack():
    for extra, bonus in (([], 0), ([T + "flowing_river.wave_breaker_river_takes_the_spear_response"], 4)):
        f = Fight([FLOWING, *extra])
        f.e.state.current_actor_id = FOE
        spec = {"attack_bonus": 2, "damage": DiceSpec(count=1, sides=4, modifier=0), "range_ft": 60,
                "attack_is_ranged": True, "source_definition_id": "action:typed.test"}
        weapon = f.e.action_catalog[next(k for k in f.e.action_catalog if k.endswith(".opportunity_attack"))]
        spec["source_definition_id"] = weapon.source_definition_id
        typed_reactions.on_attacked(f.e, f.foe, f.me, spec)
        assert sum(amount for *_, amount in spec.get("attack_only_ac", ())) == bonus, extra


@pytest.mark.parametrize("control", ["MANUAL", "LOCAL_AUTO"])
def test_a_printed_move_happens_inside_the_reaction(steps, control):
    """Its feet cannot wait for a turn, which starts by resetting them: the player picks a square now, the computer backs off."""
    f = Fight(["insight.wine-gourd-immortal"])
    f.e.typed_control_modes = {ME: control}
    start = f.me.position
    f.foe_misses()
    assert len(steps) == (control == "MANUAL") and all("up to 5 feet" in prompt for prompt in steps)
    assert f.e.grid.distance_ft(start, f.me.position) == 5 and f.me.movement_remaining_ft == 30


def test_a_free_step_answers_the_event(steps):
    slip = T + "drunken_style.slapstick_escape_sway"
    for off_rhythm, count in ((False, 1), (True, 2)):
        steps.clear()
        f = Fight([slip])
        if off_rhythm:
            f._give(FOE, {"type": "mark", "mark": "Off-Rhythm", "applies_to": "target", "duration": {"kind": "until_end_of_your_next_turn"}})
        f.foe_misses()
        assert len(steps) == count and all("up to 5 feet" in prompt for prompt in steps), off_rhythm
    f = Fight([T + "sound.tremor_listening_silent_step_between_notes#silent_step_between_notes"])
    f.me_uses("Dodge")
    assert f.me.movement_remaining_ft == 35


def test_tumbling_recovery_rolls_fifteen_feet(steps):
    f = Fight([T + "athletics.tumbling_recovery_capoeira_spin_technique"])
    f.e._apply_condition(f.me, "condition:typed.prone", "test", FOE, expires_on=None)
    f.e.state.current_actor_id = FOE
    script(f.e, [10, 10])
    intent = ActionIntent(intent_id="x", decision_id="d", candidate_id="c", state_version=f.e.state.state_version,
                          actor_id=FOE, target_ids=(ME,))
    typed_reactions.on_attacked(f.e, f.foe, f.me, {"attack_bonus": 5, "range_ft": 5}, intent)
    assert steps and "up to 15 feet" in steps[0]


def test_inner_sea_awakening_resists_cold():
    f = Fight(["tianxia.subpath.qi.black_sea_leviathan_womb.feature.inner_sea_awakening"])
    f.foe_hits(20, "COLD")
    assert f.me.current_hp == f.me.maximum_hp - 10
