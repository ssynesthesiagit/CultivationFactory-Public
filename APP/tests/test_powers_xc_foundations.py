"""Foundations whose upgrades, Perfected states and vessels run from data. One test per shared rule; a row per ability."""
import pytest

from tests.foundation_fight import ALLY, FOE, ME, Fight, foundation_fight_with, ready, script, use
from tests.test_foundation_powers import RAY, SPRING, _cast, _dealt, _save, _walk_out_and_back, _zap, rolls

QI = "resource:core.qi"


def _press(f, name, target=None):
    ready(f.e)
    f.me.resources[QI] = 20
    f.me_uses(next(c.display_name for c in f.e.legal_candidates() if name in c.display_name), target)


def _healed(fid, stage, held):
    """What two uses of Restorative Waters give back to an ally at 20 HP."""
    f = foundation_fight_with(SPRING, fid, stage, held=held)
    gains = []
    for _ in range(2):
        f.ally.current_hp = 20
        _cast(f, "Restorative", ALLY)
        gains.append(f.ally.current_hp - 20)
    return gains


@pytest.mark.parametrize("fid, stage, held, more", [
    ("origin_spirit_body_v0_2B", "Awakened", 0, 4), ("divine_king_body_v0_2B", "Awakened", 0, 4),
    ("verdant_returning_spring_v0_2B", "Awakened", 1, 6), ("verdant_returning_spring_v0_2B", "Refined", 1, 10)])
def test_a_vessel_adds_to_healing_once(fid, stage, held, more):
    """on_event "support" + add_support: healing about to land grows once, by the vessel's limit or its price; an upgrade
    of an ability that answers an event reaches what the answer does (Dew Returns Outward)."""
    first, second = _healed(fid, stage, held)
    assert first - second == more


def test_a_field_gives_its_bonus_once_whatever_the_cause():
    """once_group: Lotus Recovery Field raises temporary HP or answers healing, one of them a round."""
    f = Fight("mud_lotus_dantian_v0_2A", "Perfected")
    _press(f, "Lotus Recovery Field")
    f.temp(ALLY, 5)
    f.heal(ALLY, 5)
    assert f.ally.temporary_hp == 5 + 4
    f.next_round()
    f.ally.temporary_hp = 0
    f.heal(ALLY, 5)
    assert f.ally.temporary_hp == 4


@pytest.mark.parametrize("fid, wound, kept", [
    ("red_lotus_ash_returning_v0_2B", 1995, 10), ("red_lotus_ash_returning_v0_2B", 0, 6),
    ("heaven_devouring_shedding_womb_v0_2B", 5, 10), ("heaven_devouring_shedding_womb_v0_2B", 0, 6)])
def test_a_guard_reads_the_state_of_the_attacker(fid, wound, kept):
    """protected_if "source": the guard is larger against a wounded, or a half-dead, attacker."""
    f = Fight(fid, held=1)
    f.foe.current_hp -= wound
    f.foe_hits(24)
    assert f.me.current_hp == 60 - 24 + kept


def _hurt_first(f):
    f.me.resources[f._pool()] = 0
    f.foe_hits(5)


def _missed_first(f):
    f.me.resources[f._pool()] = 0
    f.me_misses()
    f.next_round()


@pytest.mark.parametrize("fid, upgrade, before", [
    ("heavenly_body_v0_2F", "orthodox_answering_strike", _hurt_first),
    ("nine_bitter_heartfire_v0_2B", "bitter_return_strike", _missed_first)])
def test_a_strike_grows_by_pb_against_the_creature_it_names(fid, upgrade, before):
    """if_target_state hurt_us and the mark left by the event that filled the pool."""
    plain, named = (Fight(fid, "Refined", held=1, refined=upgrade) for _ in range(2))
    before(named)
    assert _dealt(named) - _dealt(plain) == 4


def test_the_next_save_of_any_kind():
    """A grant that names no ability covers every save; it used to be dropped, for about fifteen abilities."""
    f = Fight("ancient_desolate_sacred_body_v0_2C", "Refined", held=1, refined="refined_golden_blood_root")
    _zap(f, "POISON")
    assert [rolls(f, 10)["mode"] for _ in range(2)] == ["ADVANTAGE", "NORMAL"]


def test_speed_gained_on_your_turn_is_movement_at_once():
    """Momentum Step printed +10 ft (15 with Wind-Body Step) and gave no feet to walk."""
    f = Fight("dragon_wind_vessel_v0_2E", "Refined", held=1, refined="wind_body_step")
    f.e._system_start_turn()
    left = f.me.movement_remaining_ft
    _press(f, "Momentum Step")
    assert f.me.movement_remaining_ft == left + 15
    f = Fight("dragon_wind_vessel_v0_2E", "Perfected")
    _walk_out_and_back(f)
    f.me_hits()
    left = f.me.movement_remaining_ft
    f.me_hits()  # Momentum Drive, and Momentum Step with it after 20 ft
    assert f.me.movement_remaining_ft == left + 10


def _strike(f, who):
    f.e.state.current_actor_id, f.foe.action_available = FOE, True
    script(f.e, [15, 3])
    new = use(f.e, "Unarmed Strike", who, actor_id=FOE)
    return next(e.payload["total"] for e in new if e.event_type == "ATTACK_ROLLED")


def test_a_penalty_on_the_next_attack_against_you():
    """roll_modifier "vs": the mirror's -PB waits for an attack on its owner, and one only."""
    f = Fight("dream_mirror_soul_anchor_v0_2B", "Refined", held=1, refined="dream_reflection_counter")
    f.me_hits()
    ally, first, second = _strike(f, ALLY), _strike(f, ME), _strike(f, ME)
    assert (first - second, ally) == (-4, second)


def test_cp_comes_back():
    """technique_paid / temp_hp_gained limited to one ability: CP returned to the payer, or to the one who was fed."""
    for upgrade, back in (("refined_jade_furnace_core", 2), (None, 1)):
        f = foundation_fight_with(RAY, "jade_furnace_meridian_v0_2B", "Refined" if upgrade else "Awakened", held=1, refined=upgrade)
        f.e.typed_passive_rows[ME] = [r for r in f.e.typed_passive_rows[ME] if "jade_furnace_release" not in r["feature_id"]]  # keep the Heat
        _cast(f, "Scorching")
        assert f.me.resources[QI] == 30 - 4 + back
    f = Fight("FOUNDATION_03_EMPTY_BOWL_SOUL_ANCHOR", "Integrated", held=1)
    f.ally.resource_maximums[QI], f.ally.resources[QI] = 9, 0
    _press(f, "Share the Bowl", ALLY)
    assert f.ally.resources[QI] == 1


def test_last_cinder_refusal():
    """answered_with on a drop to 0: only after Last Cinder Guard, and it costs 1 CP."""
    for held, hp, qi in ((1, 1, 19), (0, 0, 20)):
        f = Fight("ash_born_remnant_core_v0_2B", "Refined", held=held, refined="refined_last_cinder_refusal")
        f.me.resources[QI], f.me.current_hp = 20, 12
        f.foe_hits(24)
        assert (f.me.current_hp, f.me.resources[QI]) == (hp, qi)


@pytest.mark.parametrize("fid, state, foe", [
    ("seven_star_sword_heart_v0_2B", "Seven-Star Sword Court", lambda f: f.me_uses("Generate Star Intent", FOE)),
    ("beast_echo_marrow_v0_2A", "Beast-Echo", lambda f: setattr(f.foe, "creature_types", ("Beast",)))])
def test_a_state_guards_against_the_creature_it_names(fid, state, foe):
    """Vessel rows with "while", "subject" and "kinds": Advantage only in the state, and only against that creature."""
    modes = []
    for named, active in ((True, True), (True, False), (False, True)):
        f = Fight(fid, "Perfected", held=1)
        if named:
            foe(f)
        if active:
            _press(f, state)
        modes.append(rolls(f, 5, ability="WIS", again=5, condition="frightened")["mode"])
    assert modes == ["ADVANTAGE", "NORMAL", "NORMAL"]


def test_the_mark_moves_on_when_its_bearer_falls():
    """any_drop_to_zero still sees the mark on the fallen creature."""
    f = Fight("seven_star_sword_heart_v0_2B", "Refined", refined="refined_no_blind_tunnel")
    f.ally.team_id = f.foe.team_id
    f.me_uses("Generate Star Intent", FOE)
    f.foe.current_hp = 1
    f.me_hits()
    assert any("marked_star" in c.condition_id for c in f.ally.conditions.values())


def test_glass_refraction_and_starlight():
    """Rows that live only in a state: the spent Reflection strikes once a round; starlight waits for the turn's end."""
    f = Fight("glass_heart_meridian_v0_2A", "Perfected", held=1)
    _press(f, "Refraction")
    first = _dealt(f)
    f.me.resources[f._pool()] = 1
    assert first - _dealt(f) == 4
    f = Fight("star_sovereign_core_imprint_v0_2B", "Refined", held=1, refined="delayed_starlight")
    f.foe_hits(24)
    f.my_turn_ends()
    assert (f.me.current_hp, f.me.temporary_hp) == (60 - 24 + 10, 4)


def test_cloud_crane_crossing_asks_for_ten_feet():
    """walked_ft: +PB on one hit a turn and Disadvantage on Opportunity Attacks, in the state and after the walk."""
    for walk, more in ((True, [4, 0]), (False, [0, 0])):
        f = Fight("white_crane_cloud_step_v0_2B", "Perfected")
        _press(f, "Cloud-Crane")
        if walk:
            _walk_out_and_back(f)
        f.me.resources[f._pool()] = 0
        assert any("Opportunity" in str(c.data.get("label")) for c in f.me.conditions.values()) == walk
        assert [_dealt(f), _dealt(f)] == more


def test_the_body_foundations():
    """Heaven-Lock ends Prone when it turns the save; the filter drinks one poison a fight."""
    f = Fight("ancient_desolate_sacred_body_v0_2C", held=1)
    f._give(ME, {"type": "condition", "condition": "prone", "applies_to": "target"})
    assert _save(f, [6], "CON", "grappled").payload["success"] and not f.me.conditions
    f = Fight("mud_lotus_dantian_v0_2A", "Refined")
    held = []
    for _ in range(2):
        f._give(ME, {"type": "condition", "condition": "poisoned", "applies_to": "target"})
        held.append(any("poisoned" in c.condition_id for c in f.me.conditions.values()))
    assert held == [False, True]
