"""Air, weather, lightning, water, ice, sound, flowers and verdant growth: the general rules they share, each checked once
through a real ability."""
import pytest

from combat import falling, zones
from combat.attack_modes import crossing_modes, owned_removals
from combat.gate2_runtime_models import Position
from combat.typed_executor import Context, teleport_subject
from combat.typed_reactions import _counts_as_mundane, on_d20_pending
from tests.foundation_fight import FOE, ME, Fight
from tests.h1_support import ready, script

T = "tianxia.talent."
AIR, ICE, VERDANT, WEATHER = T + "air.", T + "ice.", T + "verdant_growth.", T + "weather."
FEED = "TAL_VERDANT_GROWTH_FEED_THE_ROOT"
CLAIM = "TAL_VERDANT_GROWTH_SOW_LIVING_CLAIM"
PRISON = VERDANT + "sovereign_grove_arts#thousand_root_prison"
GROWTH = [CLAIM, FEED, *(f"{FEED}#{part}" for part in ("root", "bind", "climb"))]


def fight(*ids, cl=20):
    f = Fight(list(ids), cl=cl, qi=30, focus=1)
    for who in (f.me, f.ally, f.foe):
        who.current_hp = 1
        who.maximum_hp = 400
        who.current_hp = 400
    script(f.e, [1] * 80)
    return f


def buttons(f):
    ready(f.e)
    f.e.state.current_actor_id = ME
    return [c for c in f.e.legal_candidates() if c.actor_id == ME]


def aim(f, name, x, y):
    from combat.gate2_runtime_models import ActionIntent
    c = next(c for c in buttons(f) if c.display_name.startswith(name + " at ") and (c.destination.x, c.destination.y) == (x, y))
    f.e.execute_intent(ActionIntent(intent_id=f"t{len(f.e.events)}", decision_id=c.decision_id, candidate_id=c.candidate_id,
                                    state_version=c.state_version, actor_id=ME, target_ids=c.target_ids or (), destination=c.destination))


def marks(f, count, name="Growth Mark"):
    for _ in range(count):
        f._give(FOE, {"type": "mark", "mark": name, "applies_to": "target", "duration": {"kind": "one_minute"}, "stacking": "PB"})


def test_a_shot_through_the_turning_wind_has_disadvantage():
    """Shot paths: an area changes an attack that only passes through it."""
    f = fight("AIR_BASE_GATHER_CURRENT")
    f.foe.position = Position(x=9, y=6, z=0)
    assert not crossing_modes(f.e, f.foe, f.me)
    aim(f, "Gather Current: Turn", 6, 6)
    assert "DISADVANTAGE" in str(crossing_modes(f.e, f.foe, f.me))


@pytest.mark.parametrize("cl, helped", [(4, False), (5, True)])
def test_long_range_help_starts_at_its_level(cl, helped):
    """A lifted attack penalty has a starting level and holds only for a target in the area."""
    f = fight("AIR_BASE_GATHER_CURRENT", AIR + "wind_riding_weapon_cutting", cl=cl)
    aim(f, "Gather Current: Press", 4, 6)
    assert bool(owned_removals(f.e, f.me, f.foe, True)) is helped


@pytest.mark.parametrize("delivery, magical", [("ranged", True), ("melee", False)])
def test_only_shots_into_the_current_become_magical(delivery, magical):
    """An attack is ranged by its delivery, not by its reach, and the question may come from something without a target."""
    f = fight("AIR_BASE_GATHER_CURRENT", AIR + "wind_riding_weapon_cutting")
    aim(f, "Gather Current: Press", 4, 6)
    typed = {"mundane": True, "range_ft": 10, "weapon": {"attack_delivery": delivery},
             "effects": [{"type": "attack", "attack_kind": "weapon"}]}
    assert _counts_as_mundane(f.e, typed, ME, target=f.foe) is not magical
    assert _counts_as_mundane(f.e, typed, ME)


def test_a_fall_is_shortened_by_the_reaction():
    """Falling: the distance the answer takes off lowers the damage dice."""
    hurt = []
    for ids in ([], [AIR + "feather_fall_breath_sky_step"]):
        f = fight("AIR_BASE_GATHER_CURRENT", *ids, cl=11)
        f.ally.position = f.ally.position.model_copy(update={"z": 11})
        falling.settle(f.e)
        hurt.append(400 - f.ally.current_hp)
    assert hurt[0] > hurt[1]


def test_an_answer_works_beside_an_engine_rule():
    """An ability with an engine rule keeps its answers; the state that pays for one ends with it."""
    f = fight("TAL_LIGHTNING_GATHER_CHARGE", "TAL_LIGHTNING_FIRST_CIRCUIT_METHOD")
    f.me_uses("Gather Charge: Charge Yourself: Nerve Circuit")
    ask = lambda: on_d20_pending(f.e, f.me, "save", ability="STR", conditions={"prone"})["modes"]
    assert (ask(), ask()) == (["ADVANTAGE"], [])


def test_a_second_different_response_is_free_once():
    """Mark cost: one free use, not of the response already used."""
    f = fight(*GROWTH, VERDANT + "core_botanical_mastery#branching_answer_scripture")
    aim(f, "Sow Living Claim", 4, 5)
    marks(f, 3)
    f.me_uses("Verdant Response: Root", FOE)
    left = {c.display_name for c in buttons(f)}
    assert "Verdant Response: Bind" in left and "Verdant Response: Root" not in left


def test_a_teleport_out_of_the_roots_tears():
    """The teleported event reaches rows that wait for it."""
    f = fight(*GROWTH, PRISON)
    marks(f, 4)
    f.me_uses("Thousand-Root Prison", FOE)
    before = f.foe.current_hp
    action = next(a for a in f.e.action_catalog.values() if a.owner_id == ME)
    teleport_subject(Context(f.e, f.foe, action, None, {"numbers": {"pb": 6, "save_dc": 20}}, [f.foe], f.foe, {}), f.foe, Position(x=9, y=6, z=0))
    assert f.foe.current_hp < before


def test_a_gift_to_the_owner_stays_with_the_owner():
    """An area row for "self" does not reach a foe standing in the same area."""
    f = fight(*GROWTH, VERDANT + "soft_step_under_leaves_farmer_s_patient_hand")
    aim(f, "Sow Living Claim", 4, 6)
    f.me.position = f.foe.position
    rows = lambda who: len(zones.current_inside_grants(f.e, who))
    assert (rows(f.me), rows(f.foe)) == (1, 0)


def test_frozen_spaces_stand_side_by_side():
    """One use makes separate spaces, each its own area, and never more of them than printed."""
    f = fight("ICE_BASE_CRYSTALLIZE_PATH")
    for x in (4, 8):
        aim(f, "Crystallize Path", x, 8)
        assert [len(zone.affected_cells) for zone in zones.typed_zones(f.e)] == [1] * 6


def test_the_decree_ends_the_weather():
    """An effect that ends areas reaches the areas of the Aspect it names."""
    f = fight("WEATHER_BASE_GATHER_WEATHER", WEATHER + "nascent_weather_mandate_calamity_gates#decree_of_clear_heaven")
    aim(f, "Gather Weather: Wind", 4, 6)
    aim(f, "Decree of Clear Heaven", 4, 6)
    assert not zones.typed_zones(f.e)
