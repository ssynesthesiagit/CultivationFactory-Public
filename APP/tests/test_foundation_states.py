"""The one-minute Perfected states of the Foundations (02_foundations_rules_and_catalog.md): what each adds while it lasts, and
only then. PB is 4 and the key modifier 2; every amount below is the printed one."""
import pytest

from tests.foundation_fight import ALLY, FOE, ME, Fight, force_save, foundation_fight_with, ready, script, use

RAY, STRIKE, LASH = "FIRE_TAL_SCORCHING_RAY_ART", "RADIANCE_BASE_STRIKE", "WATER_BASE_WATER_LASH"


def enter(fid, state, technique=None, held=1):
    """My fight, with the state active if one is named and a point in the pool again."""
    f = foundation_fight_with(technique, fid, "Perfected", held=1)
    f.me.resources["resource:core.qi"] = f.me.resource_maximums["resource:core.qi"]
    if state:
        f.me_uses(next(c.display_name for c in f.e.legal_candidates() if state in c.display_name))
    f.me.resources[f._pool()] = held
    f.me.temporary_hp = f.ally.temporary_hp = 0
    return f


def technique_hits(f, word):
    f.e.state.current_actor_id = ME
    ready(f.e)
    script(f.e, [15] + [3] * 8)
    before = f.foe.current_hp
    use(f.e, min((c.display_name for c in f.e.legal_candidates() if word in c.display_name), key=len), FOE)  # the plain button
    return before - f.foe.current_hp


@pytest.mark.parametrize("fid, state, technique, word, foe_hp, more", [
    ("golden_mandate_seal_v0_2B", "Golden Mandate Court", STRIKE, "Radian", 2000, [4, 0]),
    ("divine_king_body_v0_2B", "Sea-Risen Moon Court", STRIKE, "Radian", 2000, [4, 0]),
    ("taiyin_lunar_body_v0_2B", "True Moon Yin Palace", LASH, "Water Lash", 2000, [4, 0]),
    ("ash_born_remnant_core_v0_2B", "True Ash Remnant Sovereignty", RAY, "Scorching", 2000, [4, 0]),
    ("red_lotus_ash_returning_v0_2B", "Red Lotus Ash Garden", RAY, "Scorching", 1500, [20, 20]),  # each of five rays at a wounded foe
])
def test_more_damage_with_my_techniques(fid, state, technique, word, foe_hp, more):
    dealt = []
    for name in (None, state):
        f = enter(fid, name, technique, held=0)
        f.foe.current_hp = foe_hp
        hits = [technique_hits(f, word)]
        f.me.resources[f._pool()] = 0
        dealt.append([*hits, technique_hits(f, word)])
    assert [active - usual for usual, active in zip(*dealt)] == more


def test_marked_star_takes_more_once_a_turn():
    f = enter("seven_star_sword_heart_v0_2B", "Seven-Star Sword Court", held=0)
    f.me_uses("Generate Star Intent", FOE)
    f.me_hits()
    assert f.foe.current_hp == 2000 - 3 - 4


@pytest.mark.parametrize("fid, state, hurt, hp", [
    ("dream_mirror_soul_anchor_v0_2B", "Dream-Mirror Domain", ME, 46),
    ("star_sovereign_core_imprint_v0_2B", "Star-Sovereign Core State", ME, 50),
    ("iron_oath_skin_v0_2B", "Iron Oath Boundary", ME, 50),
    ("beast_echo_marrow_v0_2A", "Beast-Echo Marrow State", ALLY, 50),
])
def test_guards_reduce_by_another_pb(fid, state, hurt, hp):
    for name, left in ((None, hp - 4), (state, hp)):
        f = enter(fid, name)
        f.foe_hits(24, who=hurt)
        assert f.e.state.actors[hurt].current_hp == left


@pytest.mark.parametrize("fid, state", [
    ("verdant_returning_spring_v0_2B", "Returning-Spring Grove"),  # spending Spring Dew on it
    ("origin_spirit_body_v0_2B", "Origin-Spirit Returning Field"),  # gaining Spirit-Source Dew
    ("mud_lotus_dantian_v0_2A", "Lotus Recovery Field"),  # regaining HP in the field
])
def test_healing_an_ally_shields_it(fid, state):
    f = enter(fid, state, held=int("spring" in fid))
    f.heal(ALLY, 5)
    assert f.ally.temporary_hp == 4


@pytest.mark.parametrize("fid, state, usual", [
    ("dream_mirror_soul_anchor_v0_2B", "Dream-Mirror Domain", 12),
    ("star_sovereign_core_imprint_v0_2B", "Star-Sovereign Core State", 8),
    ("iron_oath_skin_v0_2B", "Iron Oath Boundary", 8),
    ("beast_echo_marrow_v0_2A", "Beast-Echo Marrow State", 8),
])
def test_a_witness_adds_another_pb_to_the_roll(fid, state, usual):
    for name in (None, state):
        f = enter(fid, name)
        f.e.state.current_actor_id = FOE
        script(f.e, [4, 4])
        roll = force_save(f.e, ME, "CON", dc=4 + 2 + usual + 4, typed=True).payload  # the die, CON, the Witness and one PB more
        assert (roll["success"], f.pool()) == ((True, 0) if name else (False, 1))


def test_pools_fill_from_allies_in_the_field():
    f = enter("dream_mirror_soul_anchor_v0_2B", "Dream-Mirror Domain", held=0)
    f.foe_misses(ALLY)
    assert f.pool() == 1
    f = enter("dream_mirror_soul_anchor_v0_2B", None, held=0)
    f.foe_misses(ALLY)
    assert f.pool() == 0


@pytest.mark.parametrize("fid, state, against", [
    ("golden_mandate_seal_v0_2B", "Golden Mandate Court", "frightened"),
    ("verdant_returning_spring_v0_2B", "Returning-Spring Grove", "poisoned"),
    ("mud_lotus_dantian_v0_2A", "Lotus Recovery Field", "poisoned"),
    ("ash_born_remnant_core_v0_2B", "True Ash Remnant Sovereignty", "frightened"),
])
def test_allies_save_with_advantage(fid, state, against):
    f = enter(fid, state)
    f.save(ALLY, "CON", success=True, condition=against)
    assert f.e.rolls[-1].mode == "ADVANTAGE"
