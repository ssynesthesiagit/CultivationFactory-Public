"""Lane H1, family 1: a fighter rerolls its own failed roll (Broken Gourd Recovery, Indomitable Body, Ash-Shedding Reversal, Ancestral
Battle Dress and Scripture, Chain-Breaker's Lesson). Each is a real compiled character; the dice are scripted so the first save fails
and the reroll lands where the case needs it; the roll is forced through the engine's own save code."""

import pytest

from tests.h1_support import ME, amount, duel, events, force_save, give, rewrites, script

BROKEN_GOURD = "TAL_DRUNKEN_STYLE_BROKEN_GOURD_RECOVERY"
INDOMITABLE = "tianxia.path.body_refining.feature.indomitable_body"
ASH_SHEDDING = "tianxia.subpath.body.phoenix_rebirth_body.feature.ash_shedding_reversal"
BATTLE_DRESS = "tianxia.talent.equipment.ancestral_battle_dress"
SCRIPTURE = "tianxia.talent.equipment.ancestral_battle_dress_scripture"
DC = 16  # the character's save modifier is +2 in every ability




def test_broken_gourd_ignores_other_abilities_a_success_and_a_missing_focus():
    engine = duel(BROKEN_GOURD)
    give(engine, ME, focus=1)
    engine.state.actors[ME].current_hp = 40
    script(engine, [3, 19, 15, 19])
    force_save(engine, ME, "STR", dc=DC)            # not a Dexterity save
    force_save(engine, ME, "DEX", dc=DC)            # 15 + 2 = 17: a success, nothing to reroll
    assert not rewrites(engine) and amount(engine, ME, "focus") == 1
    give(engine, ME, focus=0)
    script(engine, [3, 19])
    force_save(engine, ME, "DEX", dc=DC)
    assert not rewrites(engine)






def test_indomitable_body_needs_the_stamina():
    engine = duel(INDOMITABLE, primary="Stamina")
    give(engine, ME, stamina=2)
    script(engine, [2, 18])
    force_save(engine, ME, "WIS", dc=DC)
    assert not rewrites(engine)




def test_ash_shedding_reversal_needs_the_reaction_and_two_embers():
    engine = duel(ASH_SHEDDING)
    give(engine, ME, rebirth_ember=1)
    script(engine, [2, 18])
    force_save(engine, ME, "CON", dc=DC)
    assert not rewrites(engine)
    give(engine, ME, rebirth_ember=2)
    engine.state.actors[ME].reaction_available = False
    script(engine, [2, 18])
    force_save(engine, ME, "CON", dc=DC)
    assert not rewrites(engine)




