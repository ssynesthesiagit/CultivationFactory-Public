"""Lane H1, family 2: rerolls that add a bonus, that help an ally, or that make a foe reroll an attack that hit the fighter (Heart-Devil
Counterflow, Memory Before Thought, Possession by the Past, Wheel Turns Once, Candle Against the Dark, Marginal Correction, Waking Dream
Revision, Painless Martyr, Shared Burden, Star-Soul Guidance, Stitch the Broken Technique, Laughing at Certain Death, Empty Cup)."""

import pytest

from tests.h1_support import ALLY, FOE, ME, amount, attack, duel, events, force_save, give, rewrites, script

COUNTERFLOW = "tianxia.subpath.qi.devil_heart_second_furnace.feature.heart_devil_counterflow"
MEMORY = "tianxia.subpath.qi.bloodline_cultivator.feature.ancestral_memory_unsealed"
POSSESSION = "tianxia.tradition.spirit.ancestral_channeler.feature.possession_by_the_past"
WHEEL = "tianxia.subpath.qi.samsara_wheel_cultivator.feature.wheel_turns_once"
CANDLE = "tianxia.tradition.spirit.candlemaker.feature.candle_against_the_dark"
MARGINAL = "tianxia.tradition.spirit.echo_scribe.feature.marginal_correction"
WAKING = "tianxia.tradition.spirit.dreamweaver.feature.waking_dream_revision"
MARTYR = "tianxia.tradition.spirit.mercy_flayer.feature.painless_martyr"
BURDEN = "tianxia.tradition.spirit.grief_eater.feature.shared_burden"
STAR_SOUL = "tianxia.talent.stars.comets_anchors_seven_star_steps#star_soul_guidance"
STITCH = "tianxia.talent.thread.stitch_the_broken_technique"
LAUGHING = "tianxia.talent.drunken_style.laughing_at_certain_death_no_pattern_the_world_swings_wide_falling_upward#laughing_at_certain_death"
EMPTY_CUP = "tianxia.subpath.body.drunken_fist.feature.empty_cup"
DC = 16  # every saving throw modifier is +2


def _has(actor, condition):
    return any(c.condition_id.startswith(condition) for c in actor.conditions.values())


# --------------------------------------------------------------------------------------------------- a bonus rides the reroll










# ----------------------------------------------------------------------------------------------- the fighter helps an ally reroll










def test_painless_martyr_helps_an_ally_but_not_the_martyr():
    engine = duel(MARTYR, primary="Resonance")
    script(engine, [2, 19])
    force_save(engine, ME, "CHA", dc=DC)
    assert not rewrites(engine)








# ----------------------------------------------------------------------------------------------- a foe rerolls an attack that hit




def test_laughing_at_certain_death_leaves_a_miss_alone():
    engine = duel(LAUGHING)
    engine.state.actors[ME].current_hp = 40
    give(engine, ME, focus=1)
    script(engine, [2])
    assert attack(engine, FOE, ME, bonus=1) is False
    assert not rewrites(engine) and amount(engine, ME, "focus") == 1


