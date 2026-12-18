"""Lane H1, family 6: Fortune Reversal (a natural 1 or 20 flipped), Bell-Shell Guard's reroll of a sound-caused failed save, Perfect
Counter-Evolution's Affliction Response, Chain-Breaker's Lesson and Famine Saint Intercession (a Foundation pool)."""

from combat.gate2_runtime_models import ConcentrationState
from combat.typed_executor import CONDITION_PREFIX
from tests.h1_support import ALLY, FOE, ME, amount, attack, duel, force_save, give, held, rewrites, script, use

FORTUNE = "tianxia.talent.fate.fortune_reversal_steal_the_auspicious_hour_reactions"
BELL = "tianxia.talent.sound.bell_shell_guard_reaction_when_you_ally_within_30_ft_takes_thunder_damage_deafened_or_sonic_concentration_loss_1_cp_focus"
COUNTER = "tianxia.subpath.body.heaven_answering_adaptive_body.feature.perfect_counter_evolution"
CHAIN_BREAKER = "tianxia.talent.chains.chain_utility_mastery#chain_breaker_s_lesson"
FAMINE = "foundation.FOUNDATION_03_EMPTY_BOWL_SOUL_ANCHOR.famine_saint_intercession"
GRAPPLED = CONDITION_PREFIX + "grappled"
DC = 16  # every saving throw modifier is +2


# ------------------------------------------------------------------------------------------------------------ Fortune Reversal




def test_fortune_reversal_needs_a_natural_one_or_twenty_that_the_flip_turns_our_way_within_sixty_feet():
    engine = duel(FORTUNE, ally_mids=[])
    script(engine, [2, 20, 1])
    force_save(engine, ALLY, "DEX", dc=DC)          # a 2: not a natural 1
    force_save(engine, ALLY, "DEX", dc=DC)          # an ally's natural 20: flipping it would hurt
    force_save(engine, FOE, "DEX", dc=DC)           # a foe's natural 1: already good for us
    assert not rewrites(engine) and amount(engine, ME, "qi") == 30
    engine.state.actors[ALLY].position = engine.state.actors[ALLY].position.model_copy(update={"x": 20})   # 85 feet away
    script(engine, [1])
    force_save(engine, ALLY, "DEX", dc=DC)
    assert not rewrites(engine)


# ------------------------------------------------------------------------------------------------------------ Bell-Shell Guard
def _concentrating(engine, actor_id):
    engine.state.actors[actor_id].concentration = ConcentrationState(source_definition_id="test:held", started_sequence=len(engine.events))




def test_bell_shell_guard_ignores_a_concentration_save_lost_to_other_damage():
    engine = duel(BELL, ally_mids=[])
    _concentrating(engine, ALLY)
    script(engine, [3])
    engine._commit_damage(engine.state.actors[ALLY], 8, "SLASHING", "test:blade", FOE, None, reaction_depth=0)
    assert not rewrites(engine) and engine.state.actors[ALLY].concentration is None




# ------------------------------------------------------------------------------------------------ Perfect Counter-Evolution


def test_perfect_counter_evolution_ignores_a_condition_it_cannot_adapt_to():
    engine = duel(COUNTER, primary="Stamina", cl=18)
    give(engine, ME, stamina=5)
    script(engine, [5])
    force_save(engine, ME, "DEX", dc=DC, typed=True, condition="prone")
    assert not rewrites(engine) and amount(engine, ME, "stamina") == 5


# ------------------------------------------------------------------------------------------------------ Chain-Breaker's Lesson
def _grappled(engine):
    engine._apply_condition(engine.state.actors[ME], GRAPPLED, "test:grip", FOE, expires_on="UNTIL_REMOVED", data={"escape_dc": 15})




def test_chain_breakers_lesson_ignores_a_save_that_is_not_an_escape():
    engine = duel(CHAIN_BREAKER)
    engine.state.actors[ME].current_hp = 40
    _grappled(engine)
    script(engine, [3])
    force_save(engine, ME, "DEX", dc=DC)
    assert not rewrites(engine)


# ------------------------------------------------------------------------------------------------ Famine Saint Intercession
def _famine():
    foundation = {"foundation_id": "FOUNDATION_03_EMPTY_BOWL_SOUL_ANCHOR", "stage": "Refined",
                  "resource": {"name": "Empty Bowl Mark", "resource_id": "tianxia.foundation.empty_bowl.mark", "maximum": 1, "current": 1}}
    engine = duel(FAMINE, ally_mids=[], foundation=foundation)
    assert engine.state.actors[ME].resources["resource:foundation.empty_bowl_mark"] == 1   # the Foundation's own pool pays
    return engine




def test_famine_saint_intercession_leaves_a_save_outside_its_scope_and_needs_the_mark():
    engine = _famine()
    script(engine, [3])
    force_save(engine, ALLY, "WIS", dc=DC, typed=True, condition="charmed")   # not fear, despair, exhaustion or hunger
    assert not rewrites(engine)
    engine.state.actors[ME].resources["resource:foundation.empty_bowl_mark"] = 0
    script(engine, [3])
    force_save(engine, ALLY, "WIS", dc=DC, typed=True, condition="frightened")
    assert not rewrites(engine)
