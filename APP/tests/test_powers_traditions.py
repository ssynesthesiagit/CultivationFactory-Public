"""Spirit Tradition features: one table per shape, one row per ability, so a data change that stops a
feature firing or changes its price is caught by a real fight."""
import pytest

from tests.foundation_fight import *

P = "tianxia.tradition.spirit."
MS = "tianxia.path.spirit_awakening.feature.mind_spike"


def fight(*ids, **kw):
    return Fight([i if i.startswith("tianxia") else P + i for i in ids], resonance=20, primary="Resonance", **kw)


def mark(f, name="Resonance"):
    f._give(FOE, {"type": "mark", "mark": name, "applies_to": "target", "duration": {"kind": "until_removed"}})


def attacked(f):
    f.me.reaction_available, f.e.state.current_actor_id = True, FOE
    script(f.e, [10, 4])
    spec = {"attack_bonus": 0, "damage": DiceSpec(count=1, sides=4, modifier=6), "damage_type": "SLASHING", "reach_ft": 5}
    i = ActionIntent(intent_id="x", decision_id="d", candidate_id="c", state_version=f.e.state.state_version, actor_id=FOE, target_ids=(ME,))
    f.e._active_intent = i
    typed_reactions.on_attacked(f.e, f.foe, f.me, spec, i)
    if not f.e._resolve_attack_spec(f.foe, f.me, spec, i, source_definition_id="test:attack", attack_index=1):
        typed_reactions.on_attack_missed(f.e, f.foe, f.me, spec, i)


def spot(who):
    return (who.position.x, who.position.y)


@pytest.mark.parametrize("ability,cost,moves", [
    ("echo_step_disciple.feature.echo_counter", 2, True),
    ("black_current_walker.feature.turn_the_pursuer", 3, True),  # with Carry the Reed
    ("unwritten_footprint.feature.no_trace_returns", 5, True),
    ("law_of_near_and_far.feature.make_the_blow_far", 3, False),  # a 10 that would hit AC 10 rolls low with Disadvantage
])
def test_attacked_reactions(ability, cost, moves):
    f = fight(ability)
    before = spot(f.me)
    attacked(f)
    assert (f.pool("resonance"), spot(f.me) != before) == (20 - cost, moves)


@pytest.mark.parametrize("ability,pools,pool,after", [
    ("grief_eater.feature.taste_of_sorrow", {}, "sorrow_burden", 1),
    ("soul_warden_necromancer.feature.soul_harvest", {}, "soul_fragment", 1),
    ("soul_warden_necromancer.feature.soul_harvest", {}, "resonance", 19),
    ("sovereign_will.feature.break_their_will", {"mandate": 2}, "mandate", 1),
])
def test_on_a_kill(ability, pools, pool, after):
    f = fight(ability, **pools)
    f.foe.current_hp = 1
    f.me_hits()
    assert f.pool(pool) == after


@pytest.mark.parametrize("ability,pools,pool,after", [
    ("halo_eater.feature.taste_the_radiance", {}, "stolen_radiance", 1),
    ("halo_eater.feature.stolen_benediction", {"stolen_radiance": 2}, "stolen_radiance", 1),
    ("halo_eater.feature.stolen_benediction", {"stolen_radiance": 2}, "resonance", 17),
])
def test_on_an_enemy_heal(ability, pools, pool, after):
    f = fight(ability, **pools)
    f.foe.current_hp -= 10
    f._give(FOE, {"type": "healing", "flat": 5, "applies_to": "target"})
    assert f.pool(pool) == after


def test_an_echo_counter_that_makes_it_miss_hurts_the_attacker():
    f = fight("echo_step_disciple.feature.echo_counter")
    attacked(f)  # a 10 against AC 10, now 12
    assert f.foe.current_hp < f.foe.maximum_hp


def test_an_ally_healing_is_not_tasted():
    f = fight("halo_eater.feature.taste_the_radiance")
    f.e.state.actors[ALLY].current_hp -= 10
    f._give(ALLY, {"type": "healing", "flat": 5, "applies_to": "target"})
    assert (f.pool("resonance"), f.pool("stolen_radiance"), f.me.temporary_hp) == (20, 0, 0)
    f.foe.current_hp -= 10
    f._give(FOE, {"type": "healing", "flat": 5, "applies_to": "target"})
    assert f.me.temporary_hp == f.me.proficiency_bonus and any("savored" in c for c in f.foe.conditions)


def test_solar_opening_burns_whoever_tried_to_frighten_you():
    f = fight("inner_soul_gate_ascetic.feature.solar_soul_gate")
    f.me_uses("Solar Soul Gate")
    f.e.state.current_actor_id = FOE
    before = f.foe.current_hp
    script(f.e, [18, 18, 5, 6])
    force_save(f.e, ME, "WIS", dc=10, typed=True, condition="charmed", forcer=FOE)
    assert before - f.foe.current_hp >= 11  # 5 + 6, and the Wisdom modifier


def test_heart_restoration_ends_an_ally_s_fear():
    f = fight("inner_soul_gate_ascetic.feature.heart_soul_gate")
    f._give(ALLY, {"type": "condition", "condition": "frightened", "applies_to": "target", "duration": {"kind": "scene"}})
    f.me_uses("Heart Soul Gate: End Frightened", ALLY)
    assert f.pool("resonance") == 15 and not any("frightened" in c for c in f.e.state.actors[ALLY].conditions)


@pytest.mark.parametrize("who", [ME, ALLY])
def test_last_flame_holds_at_one(who):
    f = fight("candlemaker.feature.last_flame")
    f.e.state.actors[who].current_hp = 5
    f.foe_hits(30, who=who)
    assert (f.e.state.actors[who].current_hp, f.pool("resonance")) == (1, 14)


@pytest.mark.parametrize("ability,button,cost", [
    ("well_of_hours.feature.borrowed_second", "Borrowed Second: Step (half Speed, no opportunity attacks)", 3),
    ("well_of_hours.feature.borrowed_second", "Borrowed Second: Rise and move 10 feet", 3),
    ("inner_soul_gate_ascetic.feature.solar_soul_gate", "Solar Soul Gate", 4),
    ("inner_soul_gate_ascetic.feature.crown_soul_gate", "Crown Soul Gate", 9),
])
def test_buttons(ability, button, cost):
    f = fight(ability)
    f.me_uses(button)
    assert f.pool("resonance") == 20 - cost


@pytest.mark.parametrize("ability,first,who,condition,cost", [
    ("inner_soul_gate_ascetic.feature.sacral_soul_gate", None, ME, None, 2),
    ("inner_soul_gate_ascetic.feature.crown_soul_gate", "Crown Soul Gate", ME, "charmed", 11),
    ("inner_soul_gate_ascetic.feature.heart_soul_gate", None, ALLY, "charmed", 2),
])
def test_failed_wis_save_is_rewritten(ability, first, who, condition, cost):
    f = fight(ability)
    if first:
        f.me_uses(first)
    f.me.reaction_available, f.e.state.current_actor_id = True, FOE
    script(f.e, [11, 11])
    force_save(f.e, who, "WIS", dc=15, typed=True, condition=condition, forcer=FOE)
    assert f.pool("resonance") == 20 - cost


@pytest.mark.parametrize("ability,roller,roll,cost,bonus,modes", [
    ("dreamweaver.feature.dream_stitch", FOE, "attack", 1, 0, ["DISADVANTAGE"]),
])
def test_before_a_roll(ability, roller, roll, cost, bonus, modes):
    f = fight(ability)
    script(f.e, [3])
    got = typed_reactions.on_d20_pending(f.e, f.e.state.actors[roller], roll)
    assert (got["bonus"], got["modes"], f.pool("resonance")) == (bonus, modes, 20 - cost)


@pytest.mark.parametrize("ability,done,feet,cost", [
    ("black_current_walker.feature.enter_the_black_current", "own_hit", 10, 0),
    ("black_current_walker.feature.no_bank_holds_the_river", "foe_moves", 0, 4),
    ("soulstring_dancer.feature.threaded_step", "foe_fails", 5, 0),
])
def test_movement_riders(ability, done, feet, cost):
    f = fight(ability)
    mine, theirs, seen = spot(f.me), spot(f.foe), len(f.e.events)
    if done == "own_hit":
        f.me_hits()
    elif done == "foe_fails":
        f.e._active_intent = ActionIntent(intent_id="x", decision_id="d", candidate_id="c", state_version=f.e.state.state_version, actor_id=ME, target_ids=(FOE,))
        f.i_force_save(FOE, "WIS", success=False, condition="frightened")
    else:
        mark(f)
        f.foe.position, f.me.reaction_available = f.foe.position.model_copy(update={"x": 10}), True
        typed_reactions.on_creature_event(f.e, f.foe, "moved", moved_ft=30)
        assert spot(f.me) != mine
    moved = [e.payload.get("distance_ft") for e in f.e.events[seen:] if e.event_type in ("MOVEMENT_GRANTED", "MOVEMENT_COMMITTED")]
    assert moved and (not feet or feet in moved) and f.pool("resonance") == 20 - cost


def test_written_rebuke_answers_a_marked_technique():
    f = fight("echo_scribe.feature.written_rebuke")
    mark(f)
    f.me.reaction_available, f.e.state.current_actor_id = True, FOE
    script(f.e, [1, 8, 8, 8, 8])
    typed_reactions.on_technique_start(f.e, f.foe, [f.me], {"source": "x", "numbers": {}})
    assert f.pool("resonance") == 17 and f.foe.current_hp <= 1968


def test_root_gate_stands_you_up():
    f = fight("inner_soul_gate_ascetic.feature.root_soul_gate")
    f.me.reaction_available = True
    force_save(f.e, ME, "STR", dc=30, typed=True, condition="prone", forcer=FOE)
    assert f.pool("resonance") == 19 and not any("prone" in c for c in f.me.conditions)


@pytest.mark.parametrize("ability,hurt", [
    ("inner_soul_gate_ascetic.feature.solar_soul_gate", 10),
    ("compass_breaking_hand.feature.no_fixed_compass", 20),
])
def test_passives(ability, hurt):
    f = fight(ability)
    f.foe_hits(20, "PSYCHIC")
    assert f.me.maximum_hp - f.me.current_hp == hurt
    if "compass" in ability:
        assert any(r.get("kind") == "speed_bonus" and r.get("ft") == 10 for r in f.e.typed_passive_rows[ME])
