"""Shared rules of the Qi subpaths from Kiln to Raincaller, each checked once through a real ability."""
import pytest

from tests.foundation_fight import ALLY, FOE, ME, Fight
from tests.h1_support import ready

SUB = "tianxia.subpath.qi.{}.feature.{}"
WHIP = "tianxia.talent.water.living_current_water_pressure#water_whip"
PUSH = "tianxia.talent.gravity.field_arts#gravitic_push"


def fight(sub, *slugs, extra=(), cl=18):
    f = Fight([*(SUB.format(sub, slug) for slug in slugs), *extra], cl=cl, qi=30)
    f.foe.armor_class = 1
    return f


def buttons(f, part, who=ME):
    f.e.state.current_actor_id = who
    ready(f.e)
    return [c.display_name for c in f.e.legal_candidates() if part in c.display_name]


def seal(f, who, cl):
    """a hostile seal of this CL: the creature regains no CP"""
    f.e._apply_condition(who, "condition:typed.sealed_cp", "test:seal", FOE, expires_on="UNTIL_REMOVED",
                         data={"source_cl": cl, "label": "Sealed", "rule": {"no_cp_regain": True}})


def test_a_rotation_benefit_needs_a_new_aspect():
    """The "a different Aspect than your last one" event filter: the first technique and a repeat both give nothing."""
    f = fight("nine_arts_transcendent_cultivator", "art_rotation", extra=[WHIP, PUSH])
    held = []
    for button in ("Water Whip", "Water Whip", "Gravitic Push"):
        f.me_uses(button, FOE)
        held.append(f.me.temporary_hp)  # the benefit picked: temporary HP equal to PB
    assert held == [0, 0, 4]


def test_convergence_gives_two_free_techniques_of_different_aspects():
    """Free uses of any technique up to a cost, and the second only of another Aspect."""
    f = fight("nine_arts_transcendent_cultivator", "nine_arts_convergence", extra=[WHIP, PUSH])
    f.me_uses("Nine Arts Convergence", ME)
    assert len(buttons(f, "(free)")) >= 2
    f.me_uses("Water Whip (free)", FOE)
    assert buttons(f, "Gravitic Push (free)") and not buttons(f, "Water Whip (free)")
    f.me_uses("Gravitic Push (free)", FOE)
    assert not buttons(f, "(free)")


@pytest.mark.parametrize("cl, regained", [(12, 3), (19, 0), (None, 0)])
def test_a_rebuilt_creature_ignores_only_weaker_cp_seals(cl, regained):
    """An immunity below a CL also covers "regains no CP"; a seal that names no CL is not known to be weaker, and holds."""
    f = fight("meridian_physician", "heaven_returning_nine_needles")
    f.me_uses("Heaven-Returning Nine Needles: Return the Living", ALLY)
    seal(f, f.ally, cl)
    f.ally.resources["resource:core.qi"] = 1
    f.e._gain_resource(f.ally, "resource:core.qi", 3, "test:rest")
    assert f.ally.resources["resource:core.qi"] == 1 + regained


def test_a_once_per_round_reduction_is_used_up():
    """A damage reduction written as a rule subtracts its number, and only from the first hit of the round."""
    f = fight("meridian_physician", "open_the_twelve_gates")
    f.me_uses("Open the Twelve Gates: Gate of Endurance", ALLY)
    lost = []
    for _ in range(2):
        hp = f.ally.current_hp + f.ally.temporary_hp
        f.foe_hits(20, who=ALLY)
        lost.append(hp - f.ally.current_hp - f.ally.temporary_hp)
    assert lost == [16, 20]


@pytest.mark.parametrize("ends_on, turns", [("END_OF_SOURCE_NEXT_TURN", 4), ("END_OF_TARGET_NEXT_TURN", 3)])
def test_until_the_end_of_the_next_turn_really_ends(ends_on, turns):
    """Many abilities write this end; the engine once kept such effects for the whole fight."""
    f = fight("kite_cultivator", "signal_formation")
    f._give(FOE, {"type": "speed", "flat": 0, "halved": True, "applies_to": "target", "expires_on": ends_on})
    speeds = []
    for _ in range(turns):  # me, ally, foe, me
        speeds.append(f.e._effective_speed(f.foe))
        f.e.end_turn()
    assert speeds == [15] * turns and f.e._effective_speed(f.foe) == 30


def test_a_broken_promise_is_answered_once():
    """A state watched for its breach: the harm marks the promise broken."""
    f = fight("oath_ledger_cultivator", "record_the_promise", "invoke_the_clause")
    f.me_uses("Witness Acceptance", FOE)
    marks = lambda: sorted(c.condition_id for c in f.foe.conditions.values() if "breach" in c.condition_id)
    assert not marks()
    f.foe_hits(8, who=ALLY)
    assert len(marks()) == 1


def test_a_paper_clone_takes_the_hit():
    """A summon that changes places with its owner and is destroyed instead."""
    f = fight("paper_cultivator", "paper_clone")
    f.me_uses("Paper Clone", ME)
    clone = next(a for a in f.e.state.actors.values() if "Clone" in a.display_name)
    hp, stood = f.me.current_hp, clone.position
    f.foe_hits(15)
    assert f.me.current_hp == hp and not clone.active and f.me.position == stood


def test_a_reflected_attack_deals_its_damage_once():
    """Damage that takes over the type of the attack it answers is still the hit's one damage roll."""
    f = fight("mirror_cultivator", "qi_mirror")
    before = len(f.e.events)
    f.foe_hits(20, "PIERCING", die=9, reach=0, range_ft=60, attack_kind="weapon_ranged", attack_bonus=f.me.armor_class - 8)
    dealt = [e for e in f.e.events[before:] if e.event_type == "DAMAGE_COMMITTED"]
    assert [e.target_ids for e in dealt] == [(FOE,)]
