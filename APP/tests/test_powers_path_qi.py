"""The Qi Cultivation Path in a fight: the Domain Armament, the Golden Core forms, the Nascent Soul and the Immortal of Qi."""
import pytest

from combat import falling, needle, typed_reactions
from combat.gate2_runtime_models import ActionIntent
from combat.typed_executor import block_spend_resource, context
from tests.foundation_fight import ALLY, FOE, ME, Fight, ready, script

F = "tianxia.path.qi_cultivation.feature."
QI = "resource:core.qi"
ARMAMENT = [F + "domain_armament#" + part for part in ("manifest", "move", "assault", "guard")]
FORM = F + "golden_core_form"
LINK, IMMORTAL = F + "domain_armament_link", F + "immortal_of_qi"
TETHER, VEIL = "CHAINS_BASE_SET_THE_TETHER", "DISEASE_BASE_RAISE_THE_QUARANTINE_VEIL"  # 1 Qi and 2 Qi


def _buttons(fight, name, target=None):
    ready(fight.e)
    return [row for row in fight.e.legal_candidates() if row.display_name.startswith(name) and (target is None or row.target_ids == (target,))]


def _use(fight, name, target=None):
    row, before = _buttons(fight, name, target)[0], fight.me.resources[QI]
    fight.e.execute_intent(ActionIntent(intent_id=name, decision_id=row.decision_id, candidate_id=row.candidate_id, state_version=row.state_version,
                                        actor_id=ME, target_ids=row.target_ids, destination=row.destination))
    return before - fight.me.resources[QI]


def _areas(fight):
    return sorted((zone.center.x, zone.center.y) for zone in fight.e.state.zones.values() if zone.active)


def _place(actor, x, y, z=0):
    actor.position = actor.position.model_copy(update={"x": x, "y": y, "z": z})


def _turn(fight, qi):
    fight.me.resources[QI] = qi
    fight.e.state.round_number += 1
    fight.e.state.current_actor_id = ME
    fight.e._system_start_turn()
    return fight.me.resources[QI]


# The Armament strikes from its own space, not its owner's: nothing else in the game moves an area and attacks from it.
def test_the_armament_flies_to_a_foe_and_strikes_from_there():
    fight = Fight(ARMAMENT, cl=9)
    assert not _buttons(fight, "Domain Armament: Assault")
    assert _use(fight, "Domain Armament: Slashing at 8,3") == 1
    _place(fight.foe, 6, 5)
    script(fight.e, [15, 4, 4, 4])
    hp = fight.foe.current_hp
    assert _use(fight, "Domain Armament: Assault", FOE) == 0
    [(x, y)] = _areas(fight)
    assert max(abs(x - 6), abs(y - 5)) == 1 and fight.foe.current_hp < hp
    _use(fight, "Domain Armament: Slashing at 4,4")
    assert _areas(fight) == [(4, 4)]  # one at a time


# Only one mode holds, so a Guarding Armament does not also strike.
def test_guard_mode_shields_one_neighbour_from_ranged_attacks_and_stops_the_assault():
    fight = Fight(ARMAMENT, cl=9)
    _use(fight, "Domain Armament: Slashing at 4,8")
    _use(fight, "Switch to Guard Mode")
    assert not _buttons(fight, "Domain Armament: Assault")
    assert not _buttons(fight, "Domain Armament: Guard", ME)  # 10 feet from it
    _use(fight, "Domain Armament: Guard", ALLY)
    assert [(row.target_field, row.value) for row in fight.ally.modifiers.values()] == [("armor_class_vs_ranged", 2)]


# The control range is the one limit on an Armament that flies: 30 feet, 60 with the Link.
@pytest.mark.parametrize("extra, cl, answers", [([], 9, False), ([LINK], 13, True)])
def test_an_armament_out_of_range_does_not_answer(extra, cl, answers):
    fight = Fight([*ARMAMENT, *extra], cl=cl)
    _use(fight, "Domain Armament: Slashing at 8,6")
    _place(fight.me, 16, 6)
    _place(fight.foe, 9, 6)
    assert bool(_buttons(fight, "Domain Armament: Assault", FOE)) is answers


# A technique cast from the Armament reaches a foe the caster cannot; the loan is used up by that one technique.
@pytest.mark.parametrize("extra, name, price", [([], "Remote Technique Origin", 1), ([F + "nascent_soul"], "Nascent Armament Conduction", 0)])
def test_a_technique_may_start_from_the_armament(extra, name, price):
    fight = Fight([*ARMAMENT, LINK, *extra, "AIR_BASE_WIND_LASH"], cl=15)
    _place(fight.foe, 18, 6)
    _use(fight, "Domain Armament: Slashing at 9,6")  # the foe is 75 feet from its owner
    assert not _buttons(fight, "Wind Lash", FOE)
    assert _use(fight, name) == price
    _use(fight, "Wind Lash", FOE)
    assert not _buttons(fight, "Wind Lash", FOE)


# Twin Armaments cost 1 Qi together and guard two allies.
def test_the_immortal_controls_two_armaments():
    fight = Fight([*ARMAMENT, LINK, IMMORTAL], cl=20)
    assert _use(fight, "Domain Armament: Slashing at 4,8") + _use(fight, "Domain Armament: Slashing (free) at 2,7") == 1
    _use(fight, "Switch to Guard Mode")
    _use(fight, "Domain Armament: Guard", ALLY)  # the second one guards on the same command
    assert all(row.value == 2 for who in (fight.me, fight.ally) for row in who.modifiers.values()) and fight.me.modifiers and fight.ally.modifiers


# Every start-of-turn Qi rule reads the pool first: it must not pay out above its threshold.
@pytest.mark.parametrize("ids, cl, form, turns", [
    ([FORM], 10, "stable", [(0, 1), (3, 4), (4, 4)]),
    ([FORM], 17, "stable", [(0, 2), (7, 9), (8, 8)]),
    ([FORM], 17, "reservoir", [(1, 1), (0, 10), (0, 0)]),
    ([F + "nascent_soul"], 15, None, [(1, 1), (0, 4), (0, 0)]),
    ([IMMORTAL], 20, None, [(1, 6), (0, 5)]),
])
def test_qi_returns_at_the_start_of_a_turn(ids, cl, form, turns):
    fight = Fight(ids, cl=cl, picks={FORM: form} if form else {})
    assert [(qi, _turn(fight, qi)) for qi, _after in turns] == turns


# Stable refills at initiative and blunts one hostile drain a round.
@pytest.mark.parametrize("cl, refill, lost", [(10, [4, 4, 20], [2, 6]), (17, [8, 8, 20], [0, 6])])
def test_a_stable_core_keeps_its_qi(cl, refill, lost):
    fight = Fight([FORM], cl=cl, picks={FORM: "stable"})
    seen = []
    for qi in (0, 3, 20):
        fight.me.resources[QI] = qi
        typed_reactions.on_event(fight.e, {"kind": "initiative", "actor": fight.me, "subject": fight.me})
        seen.append(fight.me.resources[QI])
    assert seen == refill
    foe = context(fight.e, fight.foe, "x", [fight.me], {"pb": 4, "cl": 9})
    drained = []
    for _ in lost:
        fight.me.resources[QI] = 20
        block_spend_resource(foe, {"type": "spend_resource", "applies_to": "target", "flat": 6, "resource_id": QI})
        drained.append(20 - fight.me.resources[QI])
    assert drained == lost


# Circulating and Efficiency answer a technique by what it cost.
def test_a_paid_technique_feeds_the_core(monkeypatch):
    fight = Fight([F + "golden_core_efficiency", TETHER, VEIL], cl=11)
    assert (_use(fight, "Raise"), _use(fight, "Set the Tether")) == (1, 1)
    asked = []
    monkeypatch.setattr(needle, "ask", lambda *args, **more: asked.append(more.get("maximum", 1)) or list(args[5])[:more.get("maximum", 1)])
    for cl, most, shield in ((10, 1, 4), (17, 2, 8)):
        fight = Fight([FORM, TETHER], cl=cl, picks={FORM: "circulating"})
        _use(fight, "Set the Tether")
        assert (asked[0], fight.me.temporary_hp) == (most, shield)
        asked.clear()


# A fall is caught before it hurts: the only Reaction to a fall, for the user and for allies at 1 Qi each, never for a foe.
@pytest.mark.parametrize("who, price, hurt", [((ME,), 1, False), ((ALLY,), 1, False), ((ME, ALLY), 2, False), ((FOE,), 0, True)])
def test_featherfall_catches_falling_friends(who, price, hurt):
    fight = Fight([F + "featherfall"], cl=7)
    actors = [fight.e.state.actors[key] for key in who]
    before, hp = fight.me.resources[QI], [actor.current_hp for actor in actors]
    for actor in actors:
        _place(actor, actor.position.x, actor.position.y, 4)
    falling.settle(fight.e)
    assert before - fight.me.resources[QI] == price
    for actor, full in zip(actors, hp):
        assert actor.position.z == 0 and (actor.current_hp < full) is hurt
        assert fight.e._has_condition(actor, "condition:typed.prone") is hurt


# Meridian Regulation ends what a repeated save could end, only quiets a lasting Poisoned, and is not offered for the rest.
@pytest.mark.parametrize("condition, save, die, left", [
    ("poisoned", "repeat_save", 20, []), ("poisoned", "origin_save", 20, ["suppressed.poisoned"]), ("poisoned", "origin_save", 1, ["poisoned"]),
    ("charmed", "repeat_save", 20, None), ("restrained", "origin_save", 20, None)])
def test_meridian_regulation(condition, save, die, left):
    fight = Fight([F + "meridian_regulation"], cl=2)
    fight.e._apply_condition(fight.ally, "condition:typed." + condition, "test:x", FOE, expires_on=None, data={save: {"ability": "con", "dc": 15}})
    if left is None:
        assert not _buttons(fight, "Meridian Regulation")
        return
    script(fight.e, [die] * 4)
    assert _use(fight, "Meridian Regulation", ALLY) == 1
    assert [row.condition_id.removeprefix("condition:typed.") for row in fight.ally.conditions.values()] == left


# The Nascent Soul rescues a failed Concentration save for 1 Qi, and nothing else.
def test_the_nascent_soul_keeps_concentration(monkeypatch):
    fight = Fight([F + "nascent_soul", VEIL], cl=15)
    _use(fight, "Raise")
    before = fight.me.resources[QI]
    roll_save = fight.e._roll_save

    def nine(*args, **more):
        script(fight.e, [7, 7])
        return roll_save(*args, **more)

    monkeypatch.setattr(fight.e, "_roll_save", nine)
    fight.foe_hits(20)
    assert fight.me.concentration is not None and before - fight.me.resources[QI] == 1
    before = fight.me.resources[QI]
    fight.save(ME, "con", condition="poisoned")
    assert fight.me.resources[QI] == before


# A technique held without its Aspect: the chosen one is paid in Qi, and the Master Expression is there only in its State.
def test_a_held_technique_is_paid_in_qi_and_the_master_only_in_its_state():
    from tests.h1_support import duel, ready as turn, use

    held, master = ("tianxia.subpath.qi.nine_arts_transcendent_cultivator.feature." + name for name in ("nine_arts_curriculum", "transcendent_synthesis"))
    e = duel([held, master], cl=18, picks={held: "FIRE_BASE_CONFLAGRATION", master: "tianxia.talent.fire.firebird_avatar"})
    names = lambda: {row.display_name.partition(" at ")[0] for row in e.legal_candidates()}
    before = e.state.actors[ME].resources[QI]
    use(e, f"Conflagration at 4,6 — Also hits: {e.state.actors[ME].display_name}")
    assert before - e.state.actors[ME].resources[QI] == 2
    turn(e)
    assert "Firebird Avatar" not in names()
    use(e, "Transcendent Synthesis")
    turn(e)
    assert "Firebird Avatar" in names()


def test_a_saber_hit_before_the_move_keeps_its_target_for_the_cut():
    from tests.test_powers_zi import DAO
    from tests.foundation_fight import picking
    f = Fight(["tianxia.subpath.qi.saber_wind_cultivator.feature.saber_conduction"], cl=33, kit=DAO, qi=20)
    momentum = "resource:named.gale_momentum"
    original = f.foe.position
    f.me_hits("Dao (Saber / Broadsword) attack")
    assert not f.me.resources[momentum]
    with picking("Push it"):
        f.me_uses("Move to 3,4")
    assert f.me.resources[momentum] == 1 and f.foe.position != original
