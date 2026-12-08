"""RIDERTYPE1A: the general blocks that replaced stripped one-off Spirit riders do what the Bible prints.

Gentle Knife's Take the Edge (temporary Hit Points + save Advantage + self Psychic damage) and The Earth
Beats Once (a Constitution save whose failure damages, knocks Prone and locks healing, and whose success
halves the damage and the next healing) were rider text until this lane retyped them. Every number here is
read from the printed line in
authority/bible/03_paths_and_subpaths/03_spirit_awakening_traditions.md.

Uses the Thrum of the Grave fight fixture from tests/thrum_grave_support.py (no browser, no live server).

## Stays private
Every assertion reads mechanics the compiler builds from the owner's printed rider text in the typed authority
(reviewed_final.d/riders_c8.json): the Advantage lifetime comes from the row's printed window, and The Earth Beats
Once's damage, healing lock and halving are the retyped rows themselves. The public mirror replaces printed prose
with pseudo-words and does not ship reviewed_final.d/, so the compiled rows there are not the rows these assertions
describe (RIDERTYPE1AF1R measured exactly that: the old expiry and unhalved, unlocked healing). It runs only on the
private side.
"""
from tests.thrum_grave_support import (ALLY, FOE, ME, MIND_SPIKE, TG_ALL, fight, fixed_d20, heal, held,
                                      mark_resonance, use)

GENTLE_KNIFE = "tianxia.tradition.spirit.mercy_flayer.feature.gentle_knife"


def test_take_the_edge_gives_temporary_hit_points_a_save_advantage_and_costs_psychic_damage():
    # Bible (03_spirit_awakening_traditions.md:2586): "The target gains Temporary Hit Points equal to Proficiency Bonus +
    # Wisdom modifier and Advantage on its next saving throw against Frightened or Spiritual Pressure before the end of your
    # next turn." Then (:2592) "After resolving the chosen result, take Psychic damage equal to your Proficiency Bonus."
    # Spiritual Pressure is deferred (NEEDS-SYSTEM): factory_authoring/roll_targets.py has no save-against key for it yet,
    # so only Frightened is modelled.
    engine = fight([GENTLE_KNIFE], ally_ids=[MIND_SPIKE], foe_at=(5, 6))
    me, ally = engine.state.actors[ME], engine.state.actors[ALLY]
    hp_before = me.current_hp
    use(engine, "Gentle Knife: Take the Edge", target=ALLY)
    assert ally.temporary_hp == 6 + 4  # Proficiency Bonus 6 + Wisdom modifier 4
    edge = held(ally, "condition:typed.save_against")
    assert len(edge) == 1 and edge[0].data["rule"]["save_against"]["against"] == ["frightened"]
    assert edge[0].data["rule"]["save_against"]["next"] is True
    # The printed window is the user's next turn ("your"), not the target's: END_OF_SOURCE_TURN_AT, not END_OF_HOLDER_NEXT_TURN.
    assert edge[0].expires_on == f"END_OF_SOURCE_TURN_AT:{me.turns_started + 1}"
    assert me.current_hp == hp_before - 6  # Psychic damage equal to Proficiency Bonus


def test_the_earth_beats_once_failed_save_damages_knocks_prone_and_locks_healing():
    # Bible: "Failed Save: It takes 12d10 + Wisdom modifier Necrotic or Psychic damage, cannot regain Hit Points
    # until the end of its next turn, and is knocked Prone."
    engine = fight(TG_ALL, dc=40, foe_at=(5, 6))  # a save DC no d20 can meet
    foe = engine.state.actors[FOE]
    # The printed requirement (Bloodied or Resonance Marked) is met two ways, and 200 HP survives 12d10 so the
    # save's follow-up rules stay observable.
    foe.maximum_hp = 500
    foe.current_hp = 200
    mark_resonance(engine, FOE)
    fixed_d20(engine, 2)
    use(engine, "The Earth Beats Once: Necrotic", target=FOE)
    assert foe.current_hp < 200
    assert held(foe, "condition:typed.prone")
    hurt = foe.current_hp
    heal(engine, FOE, 20)
    assert foe.current_hp == hurt  # cannot regain Hit Points until the end of its next turn


def test_the_earth_beats_once_successful_save_halves_damage_and_halves_next_healing():
    # Bible: "Successful Save: It takes half damage, its next healing before the end of its next turn is halved,
    # and it is not knocked Prone."
    engine = fight(TG_ALL, dc=-40, foe_at=(5, 6))  # a save DC every d20 beats
    foe = engine.state.actors[FOE]
    foe.maximum_hp = 500
    foe.current_hp = 200
    mark_resonance(engine, FOE)
    fixed_d20(engine, 20)
    use(engine, "The Earth Beats Once: Psychic", target=FOE)
    assert foe.current_hp < 200
    assert not held(foe, "condition:typed.prone")
    hurt = foe.current_hp
    heal(engine, FOE, 20)
    assert foe.current_hp - hurt == 10  # 20 halved
