"""Each Foundation in a real fight: what fills its pool, and what each power that spends it does, with the Bible's numbers.
(On the sheet of tests/h1_support.py the Proficiency Bonus is 4 and the key ability modifier 2.)"""

import pytest

from combat import typed_executor, typed_reactions
from combat.gate2_runtime_models import ActionIntent
from tests import foundation_fight
from tests.foundation_fight import ALLY, FOE, ME, Fight
from tests.h1_support import duel, force_save, ready, script, use


@pytest.mark.parametrize("stage, refined, cut, guard", [
    ("Awakened", "", 0, 0), ("Refined", "refined_tempered_severance", 4, 0), ("Perfected", "refined_bone_sheath_guard", 4, 8)])
def test_sword_bones(stage, refined, cut, guard):
    f = Fight("sword_bones_v0_2B", stage, refined=refined)  # one Refined expression, the player's pick
    f.me_hits()
    assert (f.pool(), f.foe.current_hp) == (1, 1997)  # the hit that gave the Edge cannot spend it
    f.me_hits()
    assert (f.pool(), f.foe.current_hp) == (0, 1994 - 4 - cut)  # Sword-Bone Cut
    f.next_round()
    f.me_hits()
    f.foe_hits(24)
    assert (f.pool(), f.me.current_hp) == (0, 60 - 24 + 6 + guard)  # Sheath-Bone Guard


def with_abilities(monkeypatch, *mids):
    """The Fight's character also owns these abilities (a technique to pay for)."""
    monkeypatch.setattr(foundation_fight, "duel", lambda own, **kw: duel([*own, *mids], **kw))


def cast(f, name):
    at = f.foe.position
    f.me_uses(next(c.display_name for c in f.e.legal_candidates() if c.display_name.startswith((f"{name} at {at.x},{at.y}",))))


def rolls(f, die, who=ME, ability="CON", again=None, **kw):
    """``who`` rolls ``die`` on a save the foe's action forces (DC 15); returns the settled roll."""
    f.e.state.current_actor_id = FOE
    script(f.e, [die, again or die])
    f.e._active_intent = f._intent(FOE, who)
    try:
        return force_save(f.e, who, ability, dc=15, typed=True, **kw).payload
    finally:
        f.e._active_intent = None


def hurt(f, who, amount, kind):
    """A technique of the foe deals this much damage."""
    f.me.reaction_available, f.e.state.current_actor_id = True, FOE
    action, target = next(iter(f.e.action_catalog.values())), f.e.state.actors[who]
    intent = ActionIntent(intent_id="i-fa", decision_id="d-fa", candidate_id="c-fa", state_version=f.e.state.state_version,
                          actor_id=FOE, target_ids=(who,))
    ctx = typed_executor.Context(f.e, f.e.state.actors[FOE], action, intent, {"numbers": {"pb": 4}}, [target], target, {})
    f.e._active_intent = intent
    typed_executor.BLOCKS["damage"](ctx, {"type": "damage", "applies_to": "target", "flat": amount, "damage_types": [kind]})
    f.e._active_intent = None


@pytest.mark.parametrize("stage", ["Awakened", "Refined"])
def test_jade_furnace(monkeypatch, stage):
    with_abilities(monkeypatch, "FIRE_BASE_CONFLAGRATION")
    f = Fight("jade_furnace_meridian_v0_2B", stage)
    cast(f, "Conflagration")
    assert f.pool() == 1  # 2 Qi paid for a Fire technique
    f.foe_hits(24)
    assert (f.pool(), f.me.current_hp) == (0, 60 - 24 + 6)  # Furnace Vent Guard
    f = Fight("jade_furnace_meridian_v0_2B", stage, held=1)
    hurt(f, ME, 24, "poison")
    assert (f.pool(), f.me.current_hp) == (0, 60 - 24 + 10)  # PB more against poison
    f = Fight("jade_furnace_meridian_v0_2B", stage, held=1)
    assert rolls(f, 7)["success"] and f.pool() == 0  # 7 + PB + key on the save
    f = Fight("jade_furnace_meridian_v0_2B", "Perfected")
    f.me_uses("Perfected: Jade Furnace Meridian Cycle")
    assert f.me.temporary_hp == 15 + 2


@pytest.mark.parametrize("stage", ["Awakened", "Perfected"])
def test_ancient_desolate(stage):
    fid = "ancient_desolate_sacred_body_v0_2C"
    f = Fight(fid, stage)
    f.foe_hits(20)
    assert f.pool() == 1  # hostile damage
    f.foe_hits(24)
    assert (f.pool(), f.me.current_hp) == (0, 60 - 20 - 24 + 10)  # Golden Sea Guard: 2 x PB + key
    f = Fight(fid, stage)
    rolls(f, 20, condition="prone")
    assert f.pool() == 1  # a Saint-Body resistance roll
    f = Fight(fid, stage)
    # Saint-Body Frame: +PB on a failing roll, once a round; the next one is Refuse Heaven-Lock (PB + key).
    assert [rolls(f, 10, condition="prone")["total"] for _ in range(2)] == [10 + 2 + 4, 10 + 2 + 6]
    f = Fight(fid, stage, held=1)
    n = len(f.e.events)
    assert rolls(f, 6, condition="grappled")["success"]  # Refuse Heaven-Lock: PB + key on a failed resistance roll
    assert [e.event_type for e in f.e.events[n:] if e.event_type.startswith("RESOURCE")][0] == "RESOURCE_SPENT"
    f = Fight(fid, stage, held=1)
    f.me_hits()
    assert (f.pool(), f.foe.current_hp) == (0, 1997 - 6)  # Saint-Body Rebuke
    if stage == "Perfected":
        f = Fight(fid, stage, held=1)
        f.me_uses("Perfected: Sacred Body Wake")
        assert (f.me.temporary_hp, f.pool()) == (15 + 2, 0)
        f.me.turn_flags.clear()
        f.me_hits()
        assert f.foe.current_hp == 1997 - 4


@pytest.mark.parametrize("stage", ["Awakened", "Refined"])
def test_origin_spirit(stage):
    fid = "origin_spirit_body_v0_2B"
    f = Fight(fid, stage)
    f.heal(ALLY, 10)
    assert f.pool() == 1  # healing another creature
    f = Fight(fid, stage)
    f.temp(ALLY, 5)
    assert f.pool() == 1  # temporary HP for another creature
    f = Fight(fid, stage, held=1)
    hurt(f, ALLY, 24, "fire")
    assert f.e.state.actors[ALLY].current_hp == 60 - 24 + 6  # Returning Source Guard
    f = Fight(fid, stage, held=1)
    assert rolls(f, 8, who=ALLY, condition="frightened")["success"] and f.e.state.actors[ALLY].temporary_hp == 4  # Feed
    f = Fight(fid, stage, held=1)
    f.me_uses("Gentle Source Pulse", ALLY)
    assert (f.pool(), f.e.state.actors[ALLY].temporary_hp) == (1, 6)  # which fills the next Dew


@pytest.mark.parametrize("stage,extra", [("Awakened", 0), ("Refined", 4)])
def test_red_lotus(monkeypatch, stage, extra):
    fid = "red_lotus_ash_returning_v0_2B"
    with_abilities(monkeypatch, "FIRE_BASE_CONFLAGRATION")
    f = Fight(fid, stage)
    cast(f, "Conflagration")
    assert f.pool() == 1  # a Fire technique wounded the foe
    f = Fight(fid, stage)
    f.foe_hits(20, "FIRE")
    assert f.pool() == 1  # survived fire
    f = Fight(fid, stage, held=1)
    f.me_hits()
    assert (f.pool(), f.foe.current_hp) == (0, 1997 - 6 - extra)  # Ash-Returning Strike
    f = Fight(fid, stage, held=1)
    f.foe_hits(24)
    assert (f.pool(), f.me.current_hp) == (0, 60 - 24 + 6 + extra)  # Red Lotus Cautery
    f = Fight(fid, stage, held=1)
    f.me_uses("Ash-Veil Mercy")
    assert (f.pool(), f.me.temporary_hp) == (0, 6)
    f = Fight(fid, "Perfected")
    f.me_uses("Perfected: Ninefold Red Lotus Ash Garden")
    assert f.me.temporary_hp == 15 + 2


@pytest.mark.parametrize("stage", ["Awakened", "Perfected"])
def test_divine_king(stage):
    fid = "divine_king_body_v0_2B"
    f = Fight(fid, stage, held=1)
    hurt(f, ALLY, 24, "fire")
    assert (f.pool(), f.e.state.actors[ALLY].current_hp) == (1, 60 - 24 + 6)  # Sea-Moon Interposition refills the next
    f = Fight(fid, stage, held=1)
    f.me_hits()
    assert (f.pool(), f.foe.current_hp) == (0, 1997 - 6)  # Moon-Disc Descent
    f = Fight(fid, stage, held=1)
    f.me_uses("Sea-Risen Bearing")
    assert (f.pool(), f.me.temporary_hp) == (0, 6)
    if stage == "Perfected":
        f = Fight(fid, stage)
        f.me_uses("Perfected: Sea-Risen Moon Court")
        assert f.me.temporary_hp == 15 + 2


def test_empty_bowl(monkeypatch):
    fid = "FOUNDATION_03_EMPTY_BOWL_SOUL_ANCHOR"
    with_abilities(monkeypatch, "LIFE_BASE_MEND_THE_PULSE")
    f = Fight(fid)
    f.e.state.actors[ALLY].current_hp = 20
    f.me_uses("Mend the Pulse", ALLY)
    assert f.pool() == 1  # answered a need
    f = Fight(fid, held=1)
    f.me_uses("Share the Bowl", ALLY)
    assert (f.pool(), f.e.state.actors[ALLY].temporary_hp) == (0, 6)
    f = Fight(fid, "Perfected", held=1)
    assert rolls(f, 3, again=18, condition="frightened")["success"] and f.pool() == 0  # Famine Saint: reroll


@pytest.mark.parametrize("stage,extra", [("Awakened", 0), ("Refined", 4)])
def test_moon_mirror(stage, extra):
    fid = "moon_mirror_still_water_v0_2B"
    f = Fight(fid, stage)
    rolls(f, 20, condition="frightened")
    assert f.pool() == 1  # a save succeeded
    f = Fight(fid, stage, held=1)
    f.foe_hits(24)
    assert (f.pool(), f.me.current_hp) == (0, 60 - 24 + 4 + extra)  # Still-Water Reflection: still hits, PB less
    f = Fight(fid, stage, held=1)
    assert rolls(f, 7, condition="frightened")["success"]  # ... or PB + key on the failed save
    f = Fight(fid, stage, held=1)
    f.me_hits()
    assert (f.pool(), f.foe.current_hp) == (0, 1997 - 6 - extra)  # Reflected Opening
    f = Fight(fid, "Perfected")
    f.me_uses("Perfected: Moon-Mirror Lake")
    assert f.me.temporary_hp == 15 + 2


def _walk_out_and_back(f):
    """20 ft away and 20 ft back, without the foe swinging."""
    ready(f.e)
    f.e._system_start_turn()
    for square in ("3,2", "3,6"):
        f.foe.reaction_available = False
        use(f.e, "Move to " + square)


def _save(f, die, ability="STR", condition="prone"):
    f.me.reaction_available = True
    f.e.state.current_actor_id = FOE
    script(f.e, die)
    return force_save(f.e, ME, ability, dc=15, typed=True, condition=condition, forcer=FOE)


def _felled(f):
    return any(c.condition_id.endswith(".prone") for c in f.me.conditions.values())


@pytest.mark.parametrize("stage, moved_more", [("Awakened", (0, 0)), ("Integrated", (1, 1)), ("Refined", (1, 4))])
def test_dragon_wind_vessel(stage, moved_more):
    f = Fight("dragon_wind_vessel_v0_2E", stage)
    f.me_hits()
    assert f.pool() == 0  # a standing hit
    _walk_out_and_back(f)
    f.me_hits()
    assert (f.pool(), f.foe.current_hp) == (1, 1994)  # the hit that gave the Momentum cannot spend it
    f.me_hits()
    added = 1994 - 3 - f.foe.current_hp
    assert f.pool() == 0 and 4 + moved_more[0] <= added <= 4 + moved_more[1]  # Drive: PB, PB+1, 1d4+PB
    f.next_round()
    _walk_out_and_back(f)
    f.me_hits()
    before = f.me.current_hp
    f.foe_hits(24)
    assert (f.pool(), f.me.current_hp) == (0, before - 24 + 6 + (stage != "Awakened"))  # Momentum Guard: PB + key, +1 Integrated


@pytest.mark.parametrize("stage, more", [("Awakened", 0), ("Refined", 4)])
def test_heaven_tyrant_body(stage, more):
    f = Fight("heaven_tyrant_body_v0_2D", stage)
    f.me_hits()
    assert (f.pool(), f.foe.current_hp) == (1, 1997)
    f.me_hits()
    assert (f.pool(), f.foe.current_hp) == (0, 1994 - 6 - more)  # Tyrant Form Crush
    f.next_round()
    f.foe_hits(24)
    assert f.pool() == 1  # hurt by a foe within 10 feet
    hp = f.me.current_hp
    f.foe_hits(24)
    assert (f.pool(), f.me.current_hp) == (0, hp - 24 + 10 + more)  # Shoulder-Gate against damage
    f.next_round()
    _save(f, [1, 20])
    assert f.pool() == 1 and not _felled(f)  # the Frame's Advantage, and the success fills the pool
    _save(f, [5, 5])
    assert f.pool() == 0 and not _felled(f)  # Shoulder-Gate adds 2 x PB + key to the failed save
    f.next_round()
    f.me_hits()
    f.me_uses("Tyrant Blood Surge")
    assert f.me.temporary_hp == 10 + more


def test_heaven_tyrant_declaration():
    f = Fight("heaven_tyrant_body_v0_2D", "Perfected")
    f.me_uses("Perfected: Heaven Tyrant Blood Declaration")
    assert f.me.temporary_hp == 15 + 2
    f.me_hits()
    assert f.foe.current_hp == 2000 - 3 - 4


def _with_technique(monkeypatch, mid):
    """Give my Fight one Aspect technique beside the Foundation."""
    from tests import foundation_fight, h1_support
    monkeypatch.setattr(foundation_fight, "duel", lambda mids, **kw: h1_support.duel([*mids, mid], **kw))


def _needle(f):
    ready(f.e)
    f.e._system_start_turn()
    script(f.e, [15, 4, 4, 4])
    use(f.e, "Void Needle: Empty Vitality", FOE)


def _hp(who):
    return who.current_hp


@pytest.mark.parametrize("stage, blow, cut", [("Awakened", 6, 6), ("Refined", 10, 10)])
def test_shedding_womb(monkeypatch, stage, blow, cut):
    _with_technique(monkeypatch, "tianxia.talent.void.sovereign_erasure_arts#heaven_emptying_lance")
    name = "heaven_devouring_shedding_womb_v0_2B"
    f = Fight(name, stage)
    _needle(f)
    assert f.pool() == 1  # a technique took HP
    f.foe.current_hp, f.mark = 900, len(f.e.events)
    _needle(f)  # Origin-Seizing Blow on a bloodied foe
    hits = [x.payload["hp_damage"] for x in f.e.events[f.mark:] if x.event_type == "DAMAGE_COMMITTED"]
    assert hits[1] == blow and f.me.temporary_hp == 4
    f = Fight(name, stage, held=1)
    f.foe_hits(24)
    assert _hp(f.me) == 60 - (24 - cut)  # Devouring Return
    f = Fight(name, stage, held=1)
    f.me_uses("Shedding-Husk Surge: Advantage on your next saving throw")
    assert f.me.temporary_hp == 10
    f.foe_hits(40, "NECROTIC")
    assert f.me.current_hp == (50 if stage == "Refined" else 30)  # Imperishable Husk
    f = Fight(name, stage)
    f.save(ME, "WIS", success=True, condition="possession")
    assert f.pool() == 1


def test_shedding_womb_perfected(monkeypatch):
    _with_technique(monkeypatch, "tianxia.talent.void.sovereign_erasure_arts#heaven_emptying_lance")
    f = Fight("heaven_devouring_shedding_womb_v0_2B", "Perfected")
    f.me_uses("Perfected: Imperishable Heaven Womb")
    assert f.me.temporary_hp == 15 + 2
    hp = f.foe.current_hp
    _needle(f)
    assert hp - f.foe.current_hp == 17 + 4


@pytest.mark.parametrize("stage, strike, fail_die", [("Awakened", 6, 8), ("Refined", 10, 4)])
def test_nine_bitter_heartfire(stage, strike, fail_die):
    name = "nine_bitter_heartfire_v0_2B"
    f = Fight(name, stage)
    f.me_misses()
    assert f.pool() == 1
    f = Fight(name, stage)
    _save(f, [2, 2], "WIS", "frightened")  # the Vessel rolls two
    assert f.pool() == 1  # a failed save against the foe
    f = Fight(name, stage, held=1)
    hp = f.foe.current_hp
    f.me_hits()  # Bitter Return Strike
    assert (hp - f.foe.current_hp, f.pool()) == (3 + strike, 0)
    f = Fight(name, stage, held=1)
    assert _save(f, [fail_die, fail_die]) and not _felled(f)  # Refuse the Bitter Lesson
    assert f.pool() == 0
    f = Fight(name, stage, held=1)
    f.me_uses("Heartfire Surge: Advantage on your next saving throw")
    assert f.me.temporary_hp == 10
    f.foe_hits(40, "FIRE")  # 10 temporary HP, and Refined halves it
    assert f.me.current_hp == (50 if stage == "Refined" else 30)


@pytest.mark.parametrize("stage, cut, strike, save", [("Awakened", 6, 4, 4), ("Refined", 10, 4, 4), ("Perfected", 14, 8, 8)])
def test_heavenly_body(stage, cut, strike, save):
    name = "heavenly_body_v0_2F"
    f = Fight(name, stage, refined="jade_gold_guard")
    f.foe_hits(5)
    assert f.pool() == 1  # hurt by the foe
    f = Fight(name, stage, refined="jade_gold_guard", held=1)
    f.foe_hits(24)  # Integrity Guard
    assert f.me.current_hp == 60 - (24 - cut)
    f = Fight(name, stage, refined="jade_gold_guard", held=1)
    hp = f.foe.current_hp
    f.me_hits()  # Integrity Strike
    assert (hp - f.foe.current_hp, f.pool()) == (3 + strike, 0)
    f = Fight(name, stage, refined="jade_gold_guard", held=1)
    die = 14 - save  # fails unaided, passes with the bonus
    _save(f, [die])  # Integrity Rejection
    assert f.pool() == 0 and not _felled(f)


@pytest.mark.parametrize("stage, cut, strike, temp", [("Awakened", 10, 6, 10), ("Refined", 14, 10, 14)])
def test_sacred_body_dao_embryo(stage, cut, strike, temp):
    name = "innate_sacred_body_dao_embryo_v0_2B"
    f = Fight(name, stage)
    f.me_hits()
    assert f.pool() == 1  # a melee hit
    f = Fight(name, stage)
    _save(f, [15, 15])
    assert f.pool() == 1  # withstood a shove to the ground
    f = Fight(name, stage, held=1)
    f.foe_hits(24)  # No-Beginning Guard
    assert f.me.current_hp == 60 - (24 - cut)
    f = Fight(name, stage, held=1)
    hp = f.foe.current_hp
    f.me_hits()  # Sacred-Dao Strike
    assert hp - f.foe.current_hp == 3 + strike
    f = Fight(name, stage, held=1)
    assert _save(f, [4, 4]) and not _felled(f)  # Guard on the roll
    f = Fight(name, stage, held=1)
    f.me_uses("Origin Bell Surge: Advantage on your next attack")
    assert f.me.temporary_hp == temp


def test_sacred_body_origin_court():
    f = Fight("innate_sacred_body_dao_embryo_v0_2B", "Perfected")
    f.me_uses("Perfected — No-Beginning Origin Court")
    assert f.me.temporary_hp == 15 + 2
    hp = f.foe.current_hp
    f.me_hits()
    assert hp - f.foe.current_hp == 3 + 4


@pytest.mark.parametrize("stage, temp, speed", [("Awakened", 6, 35), ("Refined", 10, 40)])
def test_white_crane_cloud_step(stage, temp, speed):
    name = "white_crane_cloud_step_v0_2B"
    f = Fight(name, stage)
    ready(f.e)
    f.e._system_start_turn()
    assert f.me.movement_remaining_ft == speed
    f.foe.reaction_available = False
    use(f.e, "Move to 3,2")
    assert f.pool() == 1  # walked 15 ft on my turn
    f = Fight(name, stage)
    _save(f, [15], "DEX")
    assert f.pool() == 1  # kept my feet
    f = Fight(name, stage, held=1)
    f.me_uses("Light-Body Recovery")
    assert f.me.temporary_hp == temp


def test_white_crane_crossing():
    f = Fight("white_crane_cloud_step_v0_2B", "Perfected")
    f.me_uses("Perfected: Cloud-Crane Crossing")
    assert f.me.temporary_hp == 15 + 2


def aligned(monkeypatch, aspect):
    """Every action counts as a technique of this Aspect."""
    monkeypatch.setattr(typed_reactions, "_typed", lambda engine, source: {"aspect": "tianxia.aspect." + aspect})


@pytest.mark.parametrize("stage, guard, extra", [("Awakened", 6, 4), ("Perfected", 14, 8)])
def test_true_blackblood(stage, guard, extra):
    f = Fight("true_blackblood_physique_v0_2C", stage, refined="refined_clotted_iron_blood")
    f.foe_hits(20)
    assert f.pool() == 0  # not Bloodied yet
    f.foe_hits(20)
    assert (f.pool(), f.me.current_hp) == (1, 20)  # Bloodied; the gaining hit is not guarded
    f.foe_hits(16)
    assert (f.pool(), f.me.current_hp) == (0, 20 - 16 + guard)
    f = Fight("true_blackblood_physique_v0_2C", stage, refined="refined_clotted_iron_blood", held=1)
    f.me_hits()
    assert (f.pool(), f.foe.current_hp) == (0, 1997 - extra)  # Blackblood Return
    if stage == "Perfected":
        f = Fight("true_blackblood_physique_v0_2C", stage, refined="refined_clotted_iron_blood", held=1)
        assert rolls(f, 6, condition="prone")["success"] and f.pool() == 0  # Refusal


@pytest.mark.parametrize("stage, plus", [("Awakened", 0), ("Refined", 4)])
def test_verdant_returning_spring(stage, plus):
    f = Fight("verdant_returning_spring_v0_2B", stage)
    f.heal(ALLY, 5)
    assert f.pool() == 1
    f = Fight("verdant_returning_spring_v0_2B", stage)
    f.temp(ALLY, 5)
    assert f.pool() == 1
    f = Fight("verdant_returning_spring_v0_2B", stage, held=1)
    f.e._typed_pending_damage_type = "POISON"  # the harness's foe attack records no type; real attacks do
    f.foe_hits(24, "POISON", who=ALLY)
    assert f.ally.current_hp == 60 - 24 + 10 + plus  # Returning-Spring Guard against poison
    f = Fight("verdant_returning_spring_v0_2B", stage, held=1)
    f.me_uses("Spring Renewal Pulse", ALLY)
    assert (f.pool(), f.ally.temporary_hp) == (0, 6 + plus)
    f = Fight("verdant_returning_spring_v0_2B", "Perfected")
    f.me_uses("Perfected: Returning-Spring Grove")
    assert f.me.temporary_hp == 15 + 2


@pytest.mark.parametrize("stage, plus", [("Awakened", 0), ("Refined", 4)])
def test_golden_mandate_seal(monkeypatch, stage, plus):
    f = Fight("golden_mandate_seal_v0_2B", stage)
    f.save(ME, "WIS", condition="frightened")
    assert f.pool() == 1  # held my command against fear
    aligned(monkeypatch, "karma")  # a Mandate technique, which Final Authority asks for
    f = Fight("golden_mandate_seal_v0_2B", stage, held=1)
    f.i_force_save(FOE, "WIS", success=True, condition="frightened")
    assert any("frightened" in c.condition_id for c in f.foe.conditions.values())  # Final Authority turned it into a failure
    assert f.pool() == 1  # and the failure it caused fills the next Seal
    f = Fight("golden_mandate_seal_v0_2B", stage, held=1)
    f.me_uses([c.display_name for c in f.e.legal_candidates() if c.display_name.endswith("Golden Seal Bearing")][0])
    assert f.me.temporary_hp == 6 + plus
    f = Fight("golden_mandate_seal_v0_2B", stage, held=1)
    f.me_hits()
    assert (f.pool(), f.foe.current_hp) == (0, 1997 - 6 - plus)  # Golden Writ Rebuke


@pytest.mark.parametrize("stage, plus", [("Awakened", 0), ("Refined", 4)])
def test_taiyin_lunar_body(monkeypatch, stage, plus):
    aligned(monkeypatch, "ice")
    f = Fight("taiyin_lunar_body_v0_2B", stage)
    f.me_hits()
    assert (f.pool(), f.foe.current_hp) == (1, 1997)
    f.me_hits()
    assert (f.pool(), f.foe.current_hp) == (0, 1994 - 6 - plus)  # Stilling Touch
    f = Fight("taiyin_lunar_body_v0_2B", stage, held=1)
    f.e._typed_pending_damage_type = "COLD"
    f.foe_hits(24, "COLD", who=ALLY)
    assert f.ally.current_hp == 60 - 24 + 10 + plus  # Moon-Cold Guard against cold
    f = Fight("taiyin_lunar_body_v0_2B", stage, held=1)
    f.me_uses("Preserving Moon Breath", ALLY)
    assert (f.pool(), f.ally.temporary_hp) == (0, 6 + plus)


@pytest.mark.parametrize("stage, judge, guard", [("Awakened", 4, 6), ("Perfected", 12, 10)])
def test_karma_knot_root(stage, judge, guard):
    f = Fight("karma_knot_root_v0_2B", stage, refined="refined_debt_answer_judgment")
    f.me_hits()
    assert f.pool() == 0  # no debt yet
    f.foe_hits(20)
    f.next_round()
    f.me_hits()
    assert f.pool() == 1
    f.me_hits()
    assert (f.pool(), f.foe.current_hp) == (0, 1991 - judge)  # Knot Judgment
    f = Fight("karma_knot_root_v0_2B", stage, refined="refined_debt_answer_judgment", held=1)
    f.foe_hits(24)
    assert f.me.current_hp == 60 - 24 + guard  # Red Cord Guard


@pytest.mark.parametrize("stage, plus", [("Awakened", 0), ("Refined", 4)])
def test_seven_star_sword_heart(stage, plus):
    def marked(held=0):
        f = Fight("seven_star_sword_heart_v0_2B", stage, held=held)
        f.me_uses("Generate Star Intent", FOE)  # chooses the Marked Star
        assert not any(c.display_name == "Generate Star Intent" for c in f.e.legal_candidates())  # once a turn
        return f
    f = marked()
    f.i_force_save(FOE, "WIS", success=True, condition="frightened")
    assert f.pool() == 1
    f = marked()
    f.me_misses()
    assert f.pool() == 1
    f = marked()
    f.me_hits()
    assert (f.pool(), f.foe.current_hp) == (1, 1997)  # not spent on the hit that made it
    f.me_hits()
    assert (f.pool(), f.foe.current_hp) == (0, 1994 - 6 - plus)  # Sword-Heart Line
    f = marked(held=1)
    f.foe_hits(24)
    assert f.me.current_hp == 60 - 24 + 6 + plus  # Star-Refusal Guard


@pytest.mark.parametrize("stage, guard, wire", [("Awakened", 4, None), ("Perfected", 12, 8)])
def test_weak_reed_tendons(stage, guard, wire):
    f = Fight("weak_reed_tendons_v0_2B", stage, held=1)
    f.foe_hits(24)
    assert (f.pool(), f.me.current_hp) == (0, 60 - 24 + guard)  # Bend-Without-Breaking Guard
    if wire:
        f = Fight("weak_reed_tendons_v0_2B", stage, held=1)
        f.me_hits()
        assert (f.pool(), f.foe.current_hp) == (0, 1997 - wire)  # Wire Tendons
        f = Fight("weak_reed_tendons_v0_2B", stage, held=1)
        f.save(ME, "STR", success=False, condition="prone")
        assert f.pool() == 0 and not any("prone" in c.condition_id for c in f.me.conditions.values())  # Reed Recovery


RAY = "FIRE_TAL_SCORCHING_RAY_ART"  # a CP attack technique of the Way of Fire
SPRING = "tianxia.talent.water.living_current_water_pressure#restorative_waters"  # a CP healing technique of the Way of Water


def _with(monkeypatch, technique, *args, **kw):
    """A Fight whose user also knows one technique."""
    duel = foundation_fight.duel
    monkeypatch.setattr(foundation_fight, "duel", lambda mids, **more: duel([*mids, technique], **more))
    return Fight(*args, **kw)


def _cast(f, name, target=FOE):
    f.e.state.current_actor_id = ME
    ready(f.e)
    script(f.e, [15] * 8)
    f.me.resources["resource:core.qi"] = 30
    use(f.e, min((c.display_name for c in f.e.legal_candidates() if name in c.display_name), key=len), target)  # the plain button, no paid extra


def _zap(f, kind, who=ME, amount=24):
    """A foe's attack whose damage type is on record, as a compiled attack leaves it, so limits on the type can read it."""
    victim = f.e.state.actors[who]
    hp = victim.current_hp
    f.e._typed_pending_damage_type = kind
    f.foe_hits(amount, kind, who=who)
    f.e._typed_pending_damage_type = None
    return hp - victim.current_hp


def test_furnace_heart(monkeypatch):
    f = _with(monkeypatch, RAY, "furnace_heart_record_v0_2B", "Perfected", refined="alchemy_heart")
    _cast(f, "Scorching")
    assert f.pool() == 1  # a technique that cost CP
    assert (_zap(f, "POISON"), f.pool()) == (24 - 6 - 4 - 4, 0)  # Furnace Guard, Heart-Cauldron, Alchemy Heart
    f = Fight("furnace_heart_record_v0_2B", "Perfected", refined="battle_furnace")
    f.me.resources[f._pool()] = 1
    f.me.current_hp = 20
    before = sum(x.payload["hp_damage"] for x in f.e.events if x.event_type == "DAMAGE_COMMITTED" and x.actor_id == ME)
    rolled = sum(x.payload["total"] for x in f.e.events if x.event_type == "DAMAGE_ROLLED" and x.actor_id == ME)
    _cast(f, "Scorching")
    dealt = sum(x.payload["hp_damage"] for x in f.e.events if x.event_type == "DAMAGE_COMMITTED" and x.actor_id == ME) - before
    rays = sum(x.payload["total"] for x in f.e.events if x.event_type == "DAMAGE_ROLLED" and x.actor_id == ME) - rolled
    assert dealt - rays == 2 + 4 + 4 + 4  # the key modifier on one ray, Venting Strike, Heart-Cauldron, Battle Furnace while Bloodied


def test_mud_lotus(monkeypatch):
    f = _with(monkeypatch, SPRING, "mud_lotus_dantian_v0_2A", "Perfected")
    _cast(f, "Restorative", ME)
    assert f.pool() == 1  # CP on a Mud Lotus technique
    assert (_zap(f, "POISON", ALLY), f.pool()) == (24 - 10 - 4, 0)  # Mud-Lotus Guard: PB+key, +PB poison, +PB Refined
    f.next_round()
    f.save(ALLY, "CON", success=True, condition="poisoned")
    assert f.pool() == 1
    f.me_uses("Lotus-Root Recovery", ME)
    assert (f.pool(), f.me.temporary_hp) == (0, 4 + 2 + 4)
    f.next_round()
    f.me.resources[f._pool()] = 1
    f.save(ME, "WIS", success=True, condition="frightened")
    assert f.pool() == 1  # Humble Medicine Witness answers only its own kinds of harm


def _dealt(f):
    """What my next Unarmed Strike takes off the foe beyond its own damage roll."""
    seen = len(f.e.events)
    f.me_hits()
    new = f.e.events[seen:]
    return (sum(x.payload["hp_damage"] for x in new if x.event_type == "DAMAGE_COMMITTED")
            - sum(x.payload["total"] for x in new if x.event_type == "DAMAGE_ROLLED"))


def _bonus(f, name):
    return next(r["bonus"] for r in f.e.typed_passive_rows[ME] if r.get("name") == name)


def test_dream_mirror(monkeypatch):
    f = _with(monkeypatch, "tianxia.talent.dreams.sleep_slumber", "dream_mirror_soul_anchor_v0_2B", "Perfected")
    _cast(f, "Sleep")
    assert f.pool() == 1  # the foe failed a save against a Dream technique
    f.next_round()
    assert _dealt(f) == 4  # Reflection Cut
    f.next_round()
    f.me.resources[f._pool()] = 0
    typed_reactions.on_attack_missed(f.e, f.foe, f.me, {"source_definition_id": "test:attack"})
    assert f.pool() == 1  # an enemy missed me
    assert (_zap(f, "SLASHING"), f.pool()) == (24 - 6, 0)  # False-Image Guard
    assert _bonus(f, "True-Name Witness") == 12  # PB, Truth Behind the Mask, Stable True Name


def test_star_sovereign(monkeypatch):
    f = _with(monkeypatch, SPRING, "star_sovereign_core_imprint_v0_2B", "Perfected")
    _cast(f, "Restorative", ME)
    assert f.pool() == 1  # Path resource on a Star-Sovereign technique
    f.next_round()
    assert (_dealt(f), f.pool()) == (4, 0)  # Sovereign Ray
    f.next_round()
    f.me.resources[f._pool()] = 1
    assert _zap(f, "FIRE") == 24 - 10  # Distant Core Guard with Delayed Starlight
    assert _bonus(f, "Omen Witness") == 8  # with Omen Core


def test_iron_oath():
    f = Fight("iron_oath_skin_v0_2B", "Perfected")
    f.foe_hits(20)
    assert (f.pool(), f.me.temporary_hp) == (1, 4)  # hit while guarding an ally; Oath-Skin Mantle
    f.next_round()
    assert (_zap(f, "SLASHING", ALLY), f.pool()) == (24 - 10, 0)  # Iron Oath Guard with Iron Interposition
    f.next_round()
    f.me.resources[f._pool()] = 1
    assert _dealt(f) == 4  # Oath-Mark Strike: the foe has hurt my side
    assert _bonus(f, "Stand-Fast Witness") == 8  # with Scar-Ledger Defense
    f.next_round()
    f.me.resources[f._pool()] = 1
    f.me.resources["resource:core.qi"] = 10
    f.me_uses("Iron Oath Boundary")
    assert (f.pool(), f.me.resources["resource:core.qi"], f.ally.temporary_hp) == (0, 8, 4)


def test_beast_echo():
    f = Fight("beast_echo_marrow_v0_2A", "Perfected")
    f.me_hits()
    assert (f.pool(), f.me.temporary_hp) == (1, 4)  # a hit with an ally close; Predator Answer
    f.next_round()
    assert _dealt(f) == 8  # Pack-Marrow Strike, and Pack Marrow: hit last round too
    f.next_round()
    f.me.resources[f._pool()] = 1
    assert (_zap(f, "SLASHING", ALLY), f.pool()) == (24 - 10, 0)  # Marrow Pack Guard with Companion Echo
    assert _bonus(f, "Beast-Sense Witness") == 8
    f.next_round()
    f.me.resources[f._pool()] = 1
    f.me.resources["resource:core.qi"] = 10
    f.me_uses("Beast-Echo Marrow State")
    assert (f.pool(), f.me.resources["resource:core.qi"]) == (0, 8)


def test_ash_born(monkeypatch):
    f = _with(monkeypatch, RAY, "ash_born_remnant_core_v0_2B", "Perfected")
    _cast(f, "Scorching")
    assert f.pool() == 1  # CP on an aftermath technique
    f.next_round()
    seen = len(f.e.events)
    _cast(f, "Scorching")
    new = f.e.events[seen:]
    assert (sum(x.payload["hp_damage"] for x in new if x.event_type == "DAMAGE_COMMITTED")
            - sum(x.payload["total"] for x in new if x.event_type == "DAMAGE_ROLLED")) == 6 + 2  # Ash-Remnant Strike, and the art's own key modifier once a turn
    assert "condition:typed.no_healing" in [c.condition_id for c in f.foe.conditions.values()]  # Smothering Remnant
    f.next_round()
    f.me.resources[f._pool()] = 1
    assert (_zap(f, "NECROTIC", ALLY), f.pool()) == (24 - 6 - 4, 0)  # Last Cinder Guard against necrotic
    f.next_round()
    f.me.resources[f._pool()] = 1
    f.me_uses("Survivor Cinder Breath", ALLY)
    assert (f.pool(), f.ally.temporary_hp) == (0, 6)


def test_glass_heart(monkeypatch):
    f = _with(monkeypatch, SPRING, "glass_heart_meridian_v0_2A", "Perfected")
    _cast(f, "Restorative", ME)
    assert f.pool() == 1  # CP on a Glass Heart technique
    f.next_round()
    f.me.resources[f._pool()] = 0
    f.save(ME, "WIS", success=True, condition="charmed")
    assert f.pool() == 1


@pytest.mark.parametrize("kind, die, taken", [("PSYCHIC", 19, 18), ("FIRE", 19, 24), ("FIRE", 20, 19)])
def test_a_guard_answers_only_the_damage_its_trigger_names(kind, die, taken):
    """Shatter-Guard: Psychic damage or a critical hit, never an ordinary Fire hit."""
    f = Fight("glass_heart_meridian_v0_2A", held=1)
    f.foe_hits(24, kind, die=die)
    assert (f.me.maximum_hp - f.me.current_hp, f.pool()) == (taken, int(taken == 24))


@pytest.mark.parametrize("fid, name", [
    ("moon_mirror_still_water_v0_2B", "Still-Water Reflection"),
    ("white_crane_cloud_step_v0_2B", "Cloud-Step Deflection"),
])
def test_ac_against_one_attack(fid, name):
    """PB + key more AC against the triggering attack turns that one hit (43 against AC 40) into a miss, and no later one."""
    f = Fight(fid, held=1)
    f.me.armor_class = 40
    f.foe_hits(24, die=3)
    assert f.me.current_hp == 60, name
    f.me.resources[f._pool()] = 0  # the miss itself may have filled the pool again
    f.foe_hits(24, die=3)
    assert f.me.current_hp == 36, name


FAILED_SAVES = [("karma_knot_root_v0_2B", 4), ("divine_king_body_v0_2B", 6), ("dream_mirror_soul_anchor_v0_2B", 4),
                ("star_sovereign_core_imprint_v0_2B", 4)]


@pytest.mark.parametrize("fid, damage", FAILED_SAVES)
def test_power_after_a_failed_save(fid, damage):
    f = Fight(fid, held=1)
    f.save(ALLY, "WIS", success=False, condition="frightened")
    assert f.pool() == 1  # an enemy's effect made that save fail, not mine
    f.i_force_save(FOE, "WIS", success=False, condition="frightened")
    assert (f.pool(), f.foe.current_hp) == (0, 2000 - damage)


def test_crane_wing_and_mercy_bloom():
    f = Fight("white_crane_cloud_step_v0_2B", held=1)
    f.me_hits()
    assert f.pool() == 1  # not after standing still
    ready(f.e)
    f.foe.reaction_available = False
    start = f.me.position
    use(f.e, "Move to 3,2")  # 15 feet
    f.me.position = start
    f.me_hits()
    assert (f.pool(), f.foe.current_hp) == (0, 1994 - 6)
    f = Fight("verdant_returning_spring_v0_2B", held=1)
    f.ally.current_hp = 20
    f.heal(ALLY, 5)
    assert f.ally.current_hp == 20 + 6


@pytest.mark.parametrize("fid, name, check", [
    ("weak_reed_tendons_v0_2B", "Reed Slip", lambda f: any(e.event_type in ("MOVEMENT_GRANTED", "FREE_MOVEMENT_GRANTED") for e in f.e.events)),
    ("dragon_wind_vessel_v0_2E", "Momentum Step", lambda f: any(e.event_type == "MODIFIER_APPLIED" for e in f.e.events)),
    ("furnace_heart_record_v0_2B", "Banked Coals", lambda f: f.me.temporary_hp > 0),
])
def test_buttons_that_cost_no_action(fid, name, check):
    f = Fight(fid, held=1)
    f.me_uses(name)
    assert check(f) and f.pool() == 0 and f.me.action_available and f.me.bonus_action_available, name
