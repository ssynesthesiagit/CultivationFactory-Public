"""Finished strikes, prisons and domains: the general rules they share, each checked once through a real ability."""
import pytest

from combat import flight
from combat.typed_reactions import on_event
from tests.foundation_fight import ALLY, FOE, ME, Fight
from tests.h1_support import ready, script

T = "tianxia.talent."
SMITH, CHAINS, FLOWERS, INK = T + "blacksmith.", T + "chains.", T + "flowers.", T + "ink."
FORGE = "BLACKSMITH_BASE_FORGE_STRIKE"
CRANE = CHAINS + "drag_down_the_flying_crane_lock_the_weapon_hand#drag_down_the_flying_crane"
LOCKDOWN = CHAINS + "chains_that_bind_heaven_and_earth_absolute_spatial_lockdown"
LAST_BREATH = FLOWERS + "blossom_of_the_final_breath_life_and_death_garden_miracle"
WINTER = T + "ice.ice_domain_palace_of_written_winter_domain"


def fight(*ids, cl=17):
    f = Fight(list(ids), cl=cl, qi=30, focus=1)
    for who in (f.me, f.ally, f.foe):
        who.current_hp = 1
        who.maximum_hp = 400
        who.current_hp = 300
    return f


def mark(f, name, who=FOE):
    f._give(who, {"type": "mark", "mark": name, "applies_to": "target", "duration": {"kind": "until_removed"}})


def cast(f, name, *dice, target=FOE):
    """Use the button on the target, or aim it at the target's square, with these dice and then 1s."""
    ready(f.e)
    f.e.state.current_actor_id = ME
    who = f.e.state.actors[target]
    found = [c for c in f.e.legal_candidates() if c.actor_id == ME and (c.display_name == name or c.display_name.startswith(name + " at "))]
    chosen = min(found, key=lambda c: (target not in (c.target_ids or ()),
                                       abs(c.destination.x - who.position.x) + abs(c.destination.y - who.position.y) if c.destination else 0))
    script(f.e, [*dice, *[1] * 60])
    from combat.gate2_runtime_models import ActionIntent
    f.e.execute_intent(ActionIntent(intent_id=f"t{len(f.e.events)}", decision_id=chosen.decision_id, candidate_id=chosen.candidate_id,
                                    state_version=chosen.state_version, actor_id=ME, target_ids=chosen.target_ids or (), destination=chosen.destination))


def foe_turn(f, *dice):
    script(f.e, [*dice, *[1] * 60])
    f.e.state.current_actor_id = FOE
    f.e._system_start_turn()


def place(who, x, y, z=0):
    who.position = who.position.model_copy(update={"x": x, "y": y, "z": z})


def names(who):
    return {c.condition_id.split("typed.")[-1] for c in who.conditions.values()}


def ac_change(who):
    return sum(m.value for m in who.modifiers.values() if m.target_field == "armor_class")


# Why: a failed save takes the printed number of dice (all 1s here, so the count) and a pass takes half, by Cultivation Level.
@pytest.mark.parametrize("ability,button,bears,cl,failed,passed", [
    (T + "dark.umbral_rupture", "Umbral Rupture", None, 7, 8, 4),
    (T + "dark.umbral_rupture", "Umbral Rupture", None, 17, 12, 6),
    (INK + "combat_strokes_mobility#binding_script", "Binding Script", None, 7, 6, 3),
    (SMITH + "strike_the_hidden_flaw_in_heaven_s_tool", "Strike the Hidden Flaw in Heaven's Tool: It makes a Constitution save", None, 17, 12, 6),
    (T + "blood.bloodline_usurpation_forbidden", "Bloodline Usurpation", "Blood Thread", 17, 16, 8),
    ("TAL_KARMA_SETTLE_MINOR_ACCOUNT", "Settle Minor Account: Debt: spend an Imprint", "Debt Imprint", 17, 7, 3),
])
def test_a_failed_save_takes_the_printed_dice_and_a_pass_takes_half(ability, button, bears, cl, failed, passed):
    lost = []
    for die in (1, 20):
        f = fight(ability, cl=cl)
        if bears:
            mark(f, bears)
        cast(f, button, die)
        lost.append(300 - f.foe.current_hp)
    assert lost == [failed, passed]


# Why: a flyer is dragged down by the printed feet, and lands Prone only if that reaches the ground.
@pytest.mark.parametrize("squares_up,left_up,prone", [(8, 2, False), (4, 0, True)])
def test_a_flyer_is_dragged_toward_the_ground(squares_up, left_up, prone):
    f = fight(CRANE)
    f.foe.fly_speed_ft = 60
    place(f.foe, 4, 6, squares_up)
    cast(f, "Drag Down the Flying Crane", 1)
    assert (f.foe.position.z, "prone" in names(f.foe)) == (left_up, prone)


# Why: a condition that says "cannot fly" takes a flyer out of the air at once, even on the passed save.
def test_a_creature_that_cannot_fly_comes_down():
    f = fight(LOCKDOWN)
    f.foe.fly_speed_ft = 60
    place(f.foe, 4, 6, 8)
    cast(f, "Chains That Bind Heaven and Earth", 20)
    assert (f.foe.position.z, flight.profile(f.e, f.foe).speed_ft) == (0, 0)


# Why: a penalty printed "until leaving" starts with the turn inside and ends when the creature is out.
@pytest.mark.parametrize("ability,button,held", [
    (T + "destruction.destructive_domain_field_of_falling_forms_domain", "Destructive Domain: Field of Falling Forms", lambda foe: ac_change(foe) == -1),
    (T + "illusion.illusion_domain_court_of_false_premises_domain", "Illusion Domain: Court of False Premises", lambda foe: "false_court" in names(foe)),
    (T + "death.withering_field_corpse_explosion#withering_field", "Withering Field", lambda foe: "withering_field" in names(foe)),
])
def test_what_lasts_until_leaving_ends_on_leaving(ability, button, held):
    f = fight(ability)
    cast(f, button)
    foe_turn(f, 1)
    inside = held(f.foe)
    f._give(FOE, {"type": "forced_movement", "applies_to": "target", "distance_ft": 60, "duration": "instant", "direction": "away"})
    assert (inside, held(f.foe)) == (True, False)


# Why: a judged creature pays when it harms anyone on the judge's side, itself and not the ally it struck, once a turn.
@pytest.mark.parametrize("die,first,second", [(1, 13, 0), (20, 6, 0)])
def test_the_one_who_does_the_harm_pays_for_it(die, first, second):
    f = fight(T + "karma.chain_of_consequence_trial_of_the_ledger_judgment_writ#trial_of_the_ledger")
    for _ in range(2):  # only a foe with two Imprints can be judged
        f._give(FOE, {"type": "mark", "mark": "Debt Imprint", "applies_to": "target", "stacking": "PB"})
    cast(f, "Trial of the Ledger", die)
    lost = []
    for _ in range(2):
        before = f.foe.current_hp
        f.foe_hits(who=ALLY)
        lost.append(before - f.foe.current_hp)
    assert lost == [first, second]


# Why: a curse on spending is paid at the first spending and is then gone.
@pytest.mark.parametrize("die,price", [(1, 8), (20, 4)])
def test_a_cursed_spender_pays_once(die, price):
    f = fight(T + "daemonic_cultivation.black_sun_over_the_dantian_corrupt_the_righteous_law#black_sun_over_the_dantian")
    cast(f, "Demon Seed")
    cast(f, "Black Sun Over the Dantian", die)
    for _ in range(2):
        script(f.e, [2] * 10)
        on_event(f.e, {"kind": "paid", "actor": f.foe, "subject": f.foe, "source_id": "x", "spent": ("resource:core.stamina",), "amounts": {"resource:core.stamina": 1}})
    assert 300 - f.foe.current_hp == price


# Why: a burst round a destroyed creature takes everyone near it, friend or foe, with no one choosing.
def test_a_destroyed_firebird_burns_everyone_near_it():
    f = fight(T + "fire.firebird_avatar")
    cast(f, "Firebird Avatar")
    bird = next(a for a in f.e.state.actors.values() if a.summon)
    place(bird, 4, 7)
    script(f.e, [1] * 40)
    f._give(bird.entity_id, {"type": "damage", "applies_to": "target", "flat": 500, "damage_types": ["cold"]})
    assert [300 - who.current_hp for who in (f.me, f.ally, f.foe)] == [12, 12, 12]


# Why: a creature that dies under the curse heals the user's side, and only the user's side.
def test_a_cursed_death_heals_the_users_side():
    f = fight(LAST_BREATH)
    cast(f, "Blossom of the Final Breath: Wither the Crown", 1)
    script(f.e, [1] * 40)
    f._give(FOE, {"type": "damage", "applies_to": "target", "flat": 900, "damage_types": ["cold"]})
    assert [who.current_hp - 300 for who in (f.me, f.ally)] == [8, 8]


# Why: one Fracture Response a round, two inside the ice domain.
@pytest.mark.parametrize("domain,answered", [(False, 1), (True, 2)])
def test_the_ice_domain_allows_a_second_fracture_response(domain, answered):
    f = fight(WINTER)
    if domain:
        cast(f, "Ice Domain: Palace of Written Winter")
    for _ in range(3):
        mark(f, "Fracture Mark")
        cast(f, "Unarmed Strike", 15)
    assert sum(e.event_type == "DAMAGE_COMMITTED" and "FRACTURE_RESPONSES" in str(e.source_definition_id) for e in f.e.events) == answered


# Why: an option printed "0 CP" is free although the ability itself costs 1 CP.
@pytest.mark.parametrize("option,cost", [("Debt: karmic probe", 0), ("Debt: spend an Imprint", 1)])
def test_an_option_has_its_own_price(option, cost):
    f = fight("TAL_KARMA_SETTLE_MINOR_ACCOUNT")
    mark(f, "Debt Imprint")
    before = f.me.resources["resource:core.qi"]
    cast(f, "Settle Minor Account: " + option, 1)
    assert before - f.me.resources["resource:core.qi"] == cost


# Why: "30 ft if Projected" is a longer reach only for one who holds the Projected talent.
@pytest.mark.parametrize("projected,reaches", [(False, False), (True, True)])
def test_the_projected_talent_lengthens_the_strike(projected, reaches):
    f = fight(FORGE, *([SMITH + "borrowed_furnace_method_projected"] if projected else []))
    place(f.foe, 9, 6)
    ready(f.e)
    f.e.state.current_actor_id = ME
    assert any(c.display_name == "Forge-Strike: Cultivation" and FOE in (c.target_ids or ()) for c in f.e.legal_candidates()) is reaches


@pytest.mark.parametrize("height,remaining", [(10, 2), (6, 0)])
def test_burden_blocks_ascent_not_flight(height, remaining):
    f = fight(T + "earth.landslide_argument_burden_the_flying_thing_burden#burden_the_flying_thing")
    f.foe.fly_speed_ft = 60
    place(f.foe, 4, 6, height)
    mark(f, "Burden Mark")
    cast(f, "Burden the Flying Thing", 1)
    profile = flight.profile(f.e, f.foe)
    assert f.foe.position.z == remaining and ("prone" in names(f.foe)) == (remaining == 0)
    assert profile.speed_ft == 60 and not profile.can_ascend


def test_invisible_mountain_blocks_ascent_not_flight():
    f = fight(T + "force.invisible_mountain_rampart_of_still_air_meridian_of_impact#invisible_mountain")
    f.foe.fly_speed_ft = 60
    place(f.foe, 4, 6)
    cast(f, "Invisible Mountain", 1)
    foe_turn(f, 1)
    profile = flight.profile(f.e, f.foe)
    assert "prone" in names(f.foe) and profile.speed_ft == 60 and not profile.can_ascend


@pytest.mark.parametrize('power, title', [
    ('monkey_style.court_of_the_laughing_sage_domain', 'Court of the Laughing Sage'),
    ('the_piercing_needle.court_of_measured_openings_martial_domain', 'Court of Measured Openings'),
    ('spirit_companions.avatar_hosting_court_between_breaths#avatar_hosting', 'Avatar Hosting'),
])
def test_open_with_an_action_and_keep_the_bonus_action(power, title):
    f = fight(T + power)
    cast(f, title + ': Action')
    assert not f.me.action_available and f.me.bonus_action_available
    assert 'state.' + title.lower().replace(' ', '_') in names(f.me)
