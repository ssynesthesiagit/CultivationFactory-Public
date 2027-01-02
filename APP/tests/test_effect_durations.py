"""How long an effect lasts (hunt 2026-09-29, bug 1: "effect-level durations are ignored"). A typed effect carries its own
duration -- a "duration" string and the printed words -- and combat/typed_executor.py read only effect["expires_on"] and the whole
ability's duration: Thunder That Answers First's "cannot take Reactions until the end of its next turn" ended with the turn it was
cast in (its Disadvantage never ended), and World as Canvas's "Speed is reduced by 10 feet until the start of its next turn" never
ended at all. effect_expiry() / stated_expiry() name the turn; combat/effect_endings.py ends what the engine has no name for."""

from dataclasses import replace
from pathlib import Path

import pytest

from combat import typed_executor, typed_reactions
from combat import effect_endings
from combat.factory_compiler import compile_character
from combat.gate2_engine import Gate2Engine
from tests.generic_reactions_support import foe_bundle
from tests.h1_support import FOE as H1_FOE
from combat.gate4_engine import Gate4ControllerEngine
from tests.turn_support import end_turn as _end_turn

ROOT = Path(__file__).resolve().parents[1]

ME = "actor:factory.docket"
DARK = ["DARK_BASE_DARKNESS", "TAL_DARK_MELD", "tianxia.talent.dark.rapid_meld_cl_5", "TAL_DARK_PERSISTENT_MELD"]


def _sheet(talents):
    return {
        "identity": {"proficiency_bonus": 4, "cultivation_level": 10, "path": "Qi Cultivation", "key_ability": "CON"},
        "ability_scores_and_statistics": {
            "abilities": [{"ability": ability, "score": 14, "modifier": 2}
                          for ability in ("STR", "DEX", "CON", "INT", "WIS", "CHA")],
            "primary_resource": {"name": "Qi", "maximum": 30}, "armor_class": {"base_value": 14},
            "hit_points": {"maximum": 60}, "speed": {"walking_ft": 30},
            "technique_save_dc": 30, "technique_attack_bonus": 8,
        },
        "aspects_and_talents": {
            "aspect_record_ids": ["tianxia.aspect.dark"], "learned_talent_record_ids": talents,
        },
    }


def _my_turn(engine):
    engine.state.current_slot_index = engine.state.initiative_order.index(ME)
    engine.state.current_actor_id = ME
    engine._system_start_turn()

from combat.status_text import printed_rules as _printed_rules

RULES_TEXT = _printed_rules()
LASTING = {"kind": "minutes", "amount": 1, "concentration": True}


@pytest.mark.parametrize("duration, deadline", [
    ({"kind": "until_start_of_next_turn"}, 8),
    ({"kind": "until_end_of_next_turn", "amount": 9}, 8),
    ({"kind": "turn"}, 8),
    ({"kind": "rounds", "amount": 3}, 10),
    ({"kind": "rounds"}, 8),
    ({"kind": "rounds", "amount": 0}, 8),
    ({"kind": "rounds", "amount": -2}, 8),
    ({"kind": "minutes", "amount": 2}, 27),
    ({"kind": "minutes", "amount": 0}, 17),
    ({"kind": "minutes", "amount": -2}, 17),
    ({"kind": "hours", "amount": 1}, 607),
    ({"kind": "scene"}, None),
    ({}, None),
])
def test_shared_docket_duration_preserves_integer_deadlines(duration, deadline):
    from types import SimpleNamespace

    engine = SimpleNamespace(state=SimpleNamespace(round_number=7))
    original = dict(duration)
    result = effect_endings.until_round(engine, duration)
    assert result == deadline
    assert result is None or type(result) is int
    assert duration == original and engine.state.round_number == 7


def _fight(seed="DURATIONS", engine_class=Gate4ControllerEngine):
    engine = engine_class(ROOT, match_seed=seed, typed_bundles=(compile_character(_sheet([*DARK]), actor_id=ME), foe_bundle()),
                          roster_setup={"primary_actor_ids": [ME, H1_FOE], "team_by_actor": {ME: "team:a", H1_FOE: "team:b"},
                                        "starting_positions": {ME: {"x": 3, "y": 6}, H1_FOE: {"x": 10, "y": 6}}})
    _my_turn(engine)
    return engine, engine.state.actors[ME], engine.state.actors[H1_FOE]


def _ctx(engine, user, target, duration=None):
    action = engine.action_catalog[next(a for a in user.action_ids if a in engine.action_catalog)]
    typed = {"effects": [], "riders": [], "weapon": None, "duration": duration or {"kind": "instant"},
             "numbers": {"pb": 2, "cl": 5, "save_dc": 30, "attack_bonus": 5}}
    return typed_executor.Context(engine, user, action, None, typed, [target], target, {})


def _conditions(actor, name):
    return [c for c in actor.conditions.values() if c.condition_id == typed_executor.CONDITION_PREFIX + name]


def _modifiers(actor, field):
    return [m for m in actor.modifiers.values() if m.target_field == field]


def _expiry(ctx, effect, subject=None, **kwargs):
    return typed_executor.effect_expiry(ctx, effect, subject or ctx.target, **kwargs)


# ------------------------------------------------------------------ the hunt's cases
def test_a_reaction_with_no_duration_of_its_own_takes_its_effects_words(  # the generic-reaction context always says "instant"
        ):
    engine, me, foe = _fight()
    _end_turn(engine)
    row = {"feature_id": "REACTION.SURGE", "name": "Surge", "numbers": {"pb": 2}}
    effects = [{"type": "speed", "applies_to": "target", "flat": -10, "duration": "until_start_of_next_turn",
                "evidence": "its Speed is reduced by 10 feet until the start of its next turn"},
               {"type": "reaction_denied", "applies_to": "target", "duration": "one_round",
                "evidence": "The triggering creature cannot take Reactions until the end of its next turn"}]
    typed_reactions._run_generic_effects(engine, me, foe, row, effects)
    assert _modifiers(foe, "speed_ft") and _conditions(foe, "reaction_denied")
    _end_turn(engine)
    _end_turn(engine)  # its next turn has started
    assert not _modifiers(foe, "speed_ft") and _conditions(foe, "reaction_denied")
    _end_turn(engine)
    _end_turn(engine)
    assert not _conditions(foe, "reaction_denied")


# ------------------------------------------------------------------ what the ability lasts is not cut short
@pytest.mark.parametrize("effect_duration", ["instant", None, "concentration", {"kind": "instant"}])
def test_an_effect_that_says_instant_or_nothing_keeps_what_the_ability_lasts(effect_duration):
    engine, me, foe = _fight()
    ctx = _ctx(engine, me, foe, LASTING)
    effect = {"type": "condition", "condition": "frightened", "applies_to": "target", "evidence": "It is Frightened.",
              **({} if effect_duration is None else {"duration": effect_duration})}
    engine._start_concentration(me, ctx.source)
    typed_executor.run_effects(ctx, [effect])
    assert [c.expires_on for c in _conditions(foe, "frightened")] == ["CONCENTRATION_END"]
    engine._end_concentration(me, "FAILED_DAMAGE_CHECK")
    assert not _conditions(foe, "frightened")  # losing Concentration still ends it


def test_a_condition_without_any_duration_still_ends_with_the_creatures_next_turn():
    engine, me, foe = _fight()
    typed_executor.run_effects(_ctx(engine, me, foe), [{"type": "condition", "condition": "frightened", "applies_to": "target"}])
    assert [c.expires_on for c in _conditions(foe, "frightened")] == ["END_OF_HOLDER_NEXT_TURN"]  # owner 2026-09-26: never permanent


# ------------------------------------------------------------------ which name, which turn
def test_the_engines_own_names_are_used_where_they_are_exact():
    engine, me, foe = _fight("NATIVE", Gate2Engine)  # no plug-in hooks under the bare engine
    ctx = _ctx(engine, me, foe)
    assert engine.state.current_actor_id == ME
    turn = me.turns_started + 1
    # a condition is filed under its applier: "your next turn" is the engine's own name; "its next turn" (an enemy's) is not
    assert _expiry(ctx, {"evidence": "until the start of your next turn"}, foe, condition=True) == "START_OF_SOURCE_NEXT_TURN"
    assert _expiry(ctx, {"evidence": "until the end of your next turn"}, foe, condition=True) == f"END_OF_SOURCE_TURN_AT:{turn}"
    assert _expiry(ctx, {"evidence": "until the end of its next turn"}, foe, condition=True) == effect_endings.token("end", H1_FOE, foe.turns_started + 1)
    # a modifier is filed under whoever's turn it is: here the user's, so its own turn is the engine's name, the enemy's is not
    assert _expiry(ctx, {"evidence": "until the start of your next turn"}, foe) == "START_OF_SOURCE_NEXT_TURN"
    assert _expiry(ctx, {"evidence": "until the start of its next turn"}, foe) == effect_endings.token("start", H1_FOE, foe.turns_started + 1)
    # ... and on the enemy's turn (a Reaction), the enemy's own turn is the engine's name and the user's is not
    engine.state.current_actor_id = H1_FOE
    assert _expiry(ctx, {"evidence": "until the start of its next turn"}, foe) == "START_OF_SOURCE_NEXT_TURN"
    assert _expiry(ctx, {"evidence": "until the start of your next turn"}, foe) == effect_endings.token("start", ME, me.turns_started + 1)


SOURCE, HOLDER = "the user's next turn", "the enemy's next turn"
ONE_ROUND, TEN_ROUNDS = "a round from now", "ten rounds from now"  # the round clock: the same place in the turn order, that far on


@pytest.mark.parametrize("kind, expected", [
    ("until_start_of_next_turn", "START_OF_SOURCE_NEXT_TURN"), ("until_start_of_your_next_turn", "START_OF_SOURCE_NEXT_TURN"),
    ("until_end_of_your_next_turn", SOURCE), ("until_end_of_next_turn", HOLDER), ({"kind": "until_end_of_next_turn"}, HOLDER),
    ("until_end_of_turn", HOLDER),  # on an enemy: the typing's short form of "the end of its next turn"
    ("end_of_turn", "END_OF_CURRENT_TURN"), ("this_attack", "END_OF_CURRENT_TURN"), ("until_removed", "UNTIL_REMOVED"),
    ("target_next_turn", "END_OF_HOLDER_NEXT_TURN"),  # the engine's own table (only marks carry it, and they read their own)
    ("rounds", ONE_ROUND), ("minutes", TEN_ROUNDS), ("one_minute", TEN_ROUNDS), ({"kind": "minutes", "amount": 2}, "twenty rounds from now"),
    ("hours", "six hundred rounds from now"), ("one_hour", "six hundred rounds from now"), ("until_end_of_scene", "UNTIL_REMOVED"),
    ("instant", None), ("special", None), ("one_round", None), (None, None),  # (one_round is also typed for "once per round")
])
def test_an_effects_duration_kind_on_an_enemy(kind, expected):
    engine, me, foe = _fight("KINDS")
    effect = {"type": "condition"} if kind is None else {"type": "condition", "duration": kind}
    later = lambda rounds: f"START_OF_SLOT_AT:{engine.state.round_number + rounds}:{engine.state.current_slot_index}"  # noqa: E731
    expected = {SOURCE: f"END_OF_SOURCE_TURN_AT:{me.turns_started + 1}", HOLDER: effect_endings.token("end", H1_FOE, foe.turns_started + 1),
                ONE_ROUND: later(1), TEN_ROUNDS: later(10), "twenty rounds from now": later(20),
                "six hundred rounds from now": later(600)}.get(expected, expected)
    assert _expiry(_ctx(engine, me, foe), effect, foe, condition=True) == expected  # (an ability that says "instant": nothing to keep)


def test_until_the_end_of_the_turn_is_this_turn_on_the_user_and_allies_and_the_next_turn_on_an_enemy():
    engine, me, foe = _fight("THIS-TURN")
    ctx = _ctx(engine, me, foe)
    effect = {"type": "ac_bonus", "duration": "until_end_of_turn"}
    assert _expiry(ctx, effect, me) == "END_OF_CURRENT_TURN"  # a self-buff: "until the end of the turn"
    assert _expiry(ctx, effect, foe) == effect_endings.token("end", H1_FOE, foe.turns_started + 1)  # owner 2026-09-26: never permanent
    # an ability that already says "until the end of the turn" is not stretched
    assert _expiry(_ctx(engine, me, foe, {"kind": "until_end_of_turn"}), effect, foe) == "END_OF_CURRENT_TURN"


def test_a_triggering_effect_with_a_special_duration_ends_with_the_turn_it_happens_in():
    engine, me, foe = _fight("TRIGGERING")
    ctx = _ctx(engine, me, foe, LASTING)
    assert _expiry(ctx, {"duration": "special", "evidence": "Disadvantage on the triggering attack roll"}, foe) == "END_OF_CURRENT_TURN"
    assert _expiry(ctx, {"duration": "special", "evidence": "Disadvantage on its attack rolls"}, foe) == "CONCENTRATION_END"  # nothing to go by


def test_the_effects_words_beat_the_coarse_kind_and_the_abilitys_duration():
    engine, me, foe = _fight("WORDS")
    ctx = _ctx(engine, me, foe, LASTING)
    words = {"duration": "until_end_of_turn", "evidence": "Disadvantage on attack rolls until the end of your next turn"}
    assert _expiry(ctx, words, foe) == f"END_OF_SOURCE_TURN_AT:{me.turns_started + 1}"  # not the enemy's, as the bare kind would say
    assert _expiry(ctx, {"evidence": "It is Deafened until the end of its next turn."}, foe, condition=True) == \
        effect_endings.token("end", H1_FOE, foe.turns_started + 1)
    assert _expiry(ctx, {"evidence": "It has Advantage. until the end of the current turn"}, foe) == "END_OF_CURRENT_TURN"
    assert _expiry(ctx, {"evidence": "for the rest of the turn", "duration": "one_minute"}, foe) == "END_OF_CURRENT_TURN"
    assert _expiry(ctx, {"evidence": "until the start of your next turn", "expires_on": "UNTIL_REMOVED"}, foe) == "UNTIL_REMOVED"  # an explicit one wins
    for text in ("It is Frightened for one minute", "until the end of the scene", "the start of the round", ""):
        assert _expiry(ctx, {"evidence": text}, foe) == "CONCENTRATION_END", text


def test_a_counted_duration_stands_unless_the_words_state_one_lifetime_of_their_own():
    """P20261005-15 (reconciled twice). One precedence contract, both sides.

    A counted ``duration`` kind is the row's own reviewed lifetime, so it wins over a turn phrase quoted in its evidence --
    that is what keeps Heaven's Roar's Deafened at one minute while the sentence also quotes a shorter sibling penalty on
    the caster. The exception is words that state one lifetime of this effect and nothing else: no second clause, no second
    lifetime, no length named beside the turn. Such a quote describes this effect alone, so its words decide, and a printed
    "for the rest of the turn" must not last ten rounds because the typed kind said ``one_minute``. A sentence that only
    continues this effect ("This cannot reduce Speed below 0.") is part of that one description and not a second effect;
    ``test_an_explanatory_sentence_keeps_the_current_turn_of_the_same_effect`` covers that side.

    The shape, not whose turn is named, is the test, because a sibling's quote can lack a subject too: "Deafened for 1 minute,
    and Disadvantage on Concentration saving throws for the rest of the turn" names no creature, yet the turn still belongs
    to the sibling and the minute must stand (regression for review finding 1). An *owned* phrase as the whole statement is
    this effect speaking, and is read as such: ``tests/test_expiry_clock.py::test_the_words_of_an_effect_still_beat_the_clock``
    pins that same row from the other file's context. The other ways one quote can hide a sibling -- a spelled-out length,
    two turn lifetimes, an unpunctuated " and " -- are pinned by
    ``test_a_sibling_sharing_the_same_words_keeps_the_counted_duration``.

    One thing stays with the ability: a counted effect of a *Concentrating* ability shares that ability's
    ``CONCENTRATION_END`` whatever turn its words quote, which is why the quoted shapes here are checked under both abilities
    and the ownerless ones are the only exception. Every counted row whose words name a turn is a sibling quote, so the
    exception changes no shipped ability.
    """
    engine, me, foe = _fight("COUNTED-KIND")
    plain = _ctx(engine, me, foe, {"kind": "minutes", "amount": 1})  # not Concentration, so a counted effect keeps its clock
    minute = effect_endings.round_token(engine, 10)
    ctx = _ctx(engine, me, foe, LASTING)
    # the exception: one statement, one lifetime, nothing else named beside it
    for text in ("for the rest of the turn", "until the end of the current turn", "Advantage until the end of this turn",
                 "reduce its Speed by 10 feet for the rest of the turn"):
        assert _expiry(ctx, {"evidence": text, "duration": "one_minute"}, foe) == "END_OF_CURRENT_TURN", text
    assert _expiry(plain, {"evidence": "Speed is reduced by 10 feet until the start of its next turn.",
                           "duration": "one_minute"}, foe) == effect_endings.token("start", H1_FOE, foe.turns_started + 1)
    # a sibling's rider quoted in the same sentence: the row's own minute stands, whatever turn it names
    roar = RULES_TEXT["tianxia.subpath.qi.kiai_master.feature.heaven_s_roar"]
    roar_line = next(line for line in roar.splitlines() if "Deafened for 1 minute" in line)
    roar_evidence = roar_line[roar_line.index("Deafened for 1 minute"):].split('. ', 1)[0].rstrip('.')
    deafened = {"type": "condition", "condition": "deafened", "duration": "one_minute",
                "evidence": roar_evidence}
    assert _expiry(plain, deafened, foe, condition=True) == minute
    deafened["evidence"] = "Deafened for 1 minute, and its Speed is reduced until the end of your next turn"
    assert _expiry(plain, deafened, foe, condition=True) == minute
    assert _expiry(plain, {"type": "condition", "condition": "deafened", "duration": "one_minute",
                           "evidence": "Deafened for 1 minute, and Disadvantage on Concentration saving throws "
                                       "for the rest of the turn"},
                    foe, condition=True) == minute  # the same shape with the ownerless phrase: still the sibling's
    assert _expiry(plain, {"type": "condition", "condition": "poisoned", "duration": "one_minute",
                           "evidence": "Poisoned for the stated duration; the separate penalty lasts until the end of your next turn."},
                    foe, condition=True) == minute
    # Court of Charged Paths as compiled: the minute belongs to the state, the quoted rider's turn to the other creature.
    # Synthetic court-shaped evidence: the Bible passage prints other clauses now, so the shape is fed directly.
    court_evidence = ("Your Charge limit increases. The first time each round, "
                      "the mark lasts until the end of your next turn.")
    assert _expiry(plain, {"duration": "one_minute", "evidence": court_evidence},
                    foe) == minute
    # the boundary: two described statements and the counted kind is kept, so a short owned row is corrected in the typed data
    assert _expiry(plain, {"duration": "one_minute",
                           "evidence": "A damaged hostile creature cannot take Reactions until the start of its next turn. "
                                       "The court ends."},
                    foe) == minute
    # a genuine short owned effect, however it is typed: the words alone, and the short structured kind, both read as the turn
    for effect in ({"evidence": "Speed is reduced by 10 feet until the start of its next turn."},
                   {"evidence": "Speed is reduced by 10 feet until the start of its next turn.", "duration": "until_start_of_next_turn"}):
        assert _expiry(plain, effect, foe) == effect_endings.token("start", H1_FOE, foe.turns_started + 1)
    # the one thing a Concentration still decides: a counted effect of a Concentrating ability shares that ability's end,
    # whatever turn its words quote. Only a plain "this turn" of this effect alone, above, is shorter than any Concentration.
    for text in ("Deafened for 1 minute, and Disadvantage on Concentration saving throws for the rest of the turn",
                 "The separate penalty lasts until the end of your next turn."):
        assert _expiry(ctx, {"duration": "one_minute", "evidence": text}, foe, condition=True) == "CONCENTRATION_END", text
    assert _expiry(ctx, {**deafened, "expires_on": "UNTIL_REMOVED"}, foe, condition=True) == "UNTIL_REMOVED"  # explicit still wins


@pytest.mark.parametrize("text", [
    "Poisoned for two minutes and its Speed is reduced until the start of its next turn.",  # a length spelled out, not digits
    "Poisoned for ten minutes. It also loses its Speed for the rest of the turn.",  # two sentences, two effects
    "Disadvantage until the start of its next turn and Speed reduced for the rest of the turn.",  # two turn lifetimes, no comma
    "Speed is reduced for the rest of the turn while it is also Poisoned.",  # two clauses joined with no comma
    "Poisoned for the next minute, and its Speed is reduced for the rest of the turn",  # "for the next minute"
])
def test_a_sibling_sharing_the_same_words_keeps_the_counted_duration(text):
    """PRO15r2 review finding 1: sibling prose must not take the single-lifetime exception and shorten a counted clock.

    One printed quote routinely carries a second effect, and the exception used to be granted whenever the quote's
    delimiters were absent: "two minutes" spelled in words beside a turn, two turn lifetimes, or an " and " with no comma all
    read as one statement, so a two-minute condition ended at the target's next turn instead of twenty rounds from now.
    Any wording that can carry more than one effect or one lifetime is now refused, however it is punctuated; the row's own
    reviewed count stands and the row is corrected in the typed data instead.
    """
    engine, me, foe = _fight("SIBLING-WORDS")
    plain = _ctx(engine, me, foe, {"kind": "minutes", "amount": 1})  # not Concentration, so a counted effect keeps its clock
    counted = {"type": "condition", "condition": "poisoned", "duration": {"kind": "minutes", "amount": 2}, "evidence": text}
    assert _expiry(plain, counted, foe, condition=True) == effect_endings.round_token(engine, 20)  # not the turn it quotes
    # the classifier itself, so the shape is pinned and not just its result
    assert typed_executor._own_words_state_one_lifetime(counted) is False, text
    # ... and a Concentrating ability still ends it, exactly as a counted effect of any other kind does
    assert _expiry(_ctx(engine, me, foe, LASTING), counted, foe, condition=True) == "CONCENTRATION_END"


def test_an_explanatory_sentence_keeps_the_current_turn_of_the_same_effect():
    """PRO15r2 review finding 2: a sentence that only clarifies this effect is not a second effect.

    "Speed is reduced by 10 feet for the rest of the turn. This cannot reduce Speed below 0." describes one effect with a
    floor on it, so the turn stays the turn the words say. Read as a second statement it became ten rounds from now -- or a
    whole Concentration -- which is how a harmless clarification of the printed rule lengthened a movement penalty.
    """
    engine, me, foe = _fight("EXPLAINED-TURN")
    said = {"type": "speed", "applies_to": "target", "flat": -10, "duration": "one_minute",
            "evidence": "Speed is reduced by 10 feet for the rest of the turn. This cannot reduce Speed below 0."}
    for duration in ({"kind": "minutes", "amount": 1}, LASTING):  # a plain ability, and a Concentrating one
        assert _expiry(_ctx(engine, me, foe, duration), said, foe) == "END_OF_CURRENT_TURN", duration
    typed_executor.run_effects(_ctx(engine, me, foe, {"kind": "minutes", "amount": 1}), [said])
    assert [m.expires_on for m in _modifiers(foe, "speed_ft")] == ["END_OF_CURRENT_TURN"]  # ... and the table ends it there
    assert _end_turn(engine) == H1_FOE
    assert not _modifiers(foe, "speed_ft")  # not ten rounds from now


@pytest.mark.parametrize("text, edge, whose", [
    ("cannot take Reactions until the end of its next turn", "end", "its"),
    ("Speed is reduced by 10 feet until the start of its next turn.", "start", "its"),
    ("Gain +2 AC until your next turn", "start", "your"),
    ("Restrained until the end of the target’s next turn", "end", "the target’s"),
    ("it has Disadvantage before the end of their next turn", "end", "their"),
    ("Advantage until the end of this turn", "over", ""), ("reduce its Speed by 10 feet for the rest of the turn", "over", ""),
    ("Reactions until the end of  its\n next turn", "end", "its"),
])
def test_the_turn_words_that_are_read(text, edge, whose):
    assert typed_executor._turn_phrase({"evidence": text}) == (edge, whose)
    assert typed_executor._turn_phrase({"on": text}) == (edge, whose)


@pytest.mark.parametrize("text", ["for 1 minute", "at the start of each of its turns", "while it is in the zone", "start of the round", "", None])
def test_words_that_name_no_turn_are_left_to_the_duration_kind(text):
    assert typed_executor._turn_phrase({"evidence": text}) is None


def test_healing_reduction_takes_the_words_then_the_users_next_turn():
    engine, me, foe = _fight("HEALING")
    ctx = _ctx(engine, me, foe)
    typed_executor.block_healing_reduction(ctx, {"type": "healing_reduction", "amount": "half", "evidence": "healing received is halved"})
    typed_executor.block_healing_reduction(ctx, {"type": "healing_reduction", "amount": "none", "duration": "until_end_of_next_turn",
                                                 "evidence": "cannot regain Hit Points until the end of its next turn"})
    assert sorted(str(m.expires_on) for m in _modifiers(foe, "healing_reduction")) == sorted(
        ["START_OF_SOURCE_NEXT_TURN", effect_endings.token("end", H1_FOE, foe.turns_started + 1)])


def test_a_check_penalty_lasts_until_the_end_of_your_next_turn_when_it_says_so():
    engine, me, foe = _fight("CHECKS")
    ctx = _ctx(engine, me, foe)
    typed_executor.block_advantage(ctx, {"roll_target": {'kind': 'check', 'checks': ['Perception'], 'preview': {'kind': 'check', 'group': 'wisdom (perception) checks'}}, "type": "disadvantage", "applies_to": "target", "on": "Wisdom (Perception) checks",
                                         "evidence": "Disadvantage on Wisdom (Perception) checks until the end of your next turn"})
    assert [c.expires_on for c in _conditions(foe, "check_mode")] == [f"END_OF_SOURCE_TURN_AT:{me.turns_started + 1}"]


def test_the_plug_in_ends_what_has_come_due_and_nothing_else():
    engine, me, foe = _fight("DUE")
    started = foe.turns_started
    start, end = (effect_endings.token(edge, H1_FOE, started + 1) for edge in ("start", "end"))
    assert not effect_endings.due(engine, start) and not effect_endings.due(engine, end)
    foe.turns_started = started + 1  # its next turn has begun ...
    engine.state.current_actor_id = H1_FOE  # ... and it is the one acting
    assert effect_endings.due(engine, start) and not effect_endings.due(engine, end)
    assert effect_endings.due(engine, end, ending_id=H1_FOE)  # over as it ends (the "turn_end" hook runs before the next creature is up)
    engine.state.current_actor_id = ME
    assert effect_endings.due(engine, end)  # over once it is no longer the one acting
    foe.turns_started = started + 2
    assert effect_endings.due(engine, end)  # and stays over when the count moves on
    assert not effect_endings.due(engine, "END_OF_TURN_AT:actor:nobody:1") and not effect_endings.due(engine, "UNTIL_REMOVED")


CONCENTRATED = {"kind": "minutes", "amount": 1, "concentration": True}


def _marked(actor, name):
    return [c for c in actor.conditions.values() if f"mark.{name}." in c.condition_id]


@pytest.mark.parametrize("own", [False, True])
def test_what_has_a_minute_of_its_own_outlasts_the_concentration_that_laid_it(own):
    engine, me, foe = _fight()
    minute = {"kind": "minutes", "amount": 1, **({"concentration": False} if own else {})}
    typed_executor.run_effects(_ctx(engine, me, foe, CONCENTRATED), [
        {"type": "condition", "condition": "blinded", "applies_to": "target", "duration": minute},
        {"type": "mark", "mark": "Toll", "applies_to": "target", "duration": minute}])
    laid = [*_conditions(foe, "blinded"), *_marked(foe, "toll")]
    assert len(laid) == 2 and all((c.expires_on == "CONCENTRATION_END") is not own for c in laid)


def test_a_mark_counted_in_turns_counts_those_of_its_bearer():
    engine, me, foe = _fight()
    foe.turns_started += 3
    typed_executor.run_effects(_ctx(engine, me, foe), [
        {"type": "mark", "mark": "Toll", "applies_to": "target", "duration": {"kind": "until_end_of_next_turn"}, "turns": 1}])
    assert _marked(foe, "toll")[0].expires_on == effect_endings.token("END", foe.entity_id, foe.turns_started + 1)


def test_a_pile_of_marks_goes_over_whole():
    engine, me, foe = _fight()
    row = {"type": "mark", "mark": "Toll", "stacking": 3, "applies_to": "target", "duration": {"kind": "minutes", "amount": 1}}
    for _ in range(3):
        typed_executor.run_effects(_ctx(engine, me, foe), [row])
    ctx = _ctx(engine, me, me)
    ctx.damage_cache["_first_target"] = foe.entity_id
    typed_executor.run_effects(ctx, [{**row, "move_from": "first"}])
    assert not _marked(foe, "toll") and _marked(me, "toll")[0].data["count"] == 3


@pytest.mark.parametrize("source,deepens", [("DREAMS_BASE_DROWSY_THOUGHT", True), ("SOUND_BASE_ECHO_WARD", False)])
def test_only_its_own_aspect_deepens_a_shared_condition(source, deepens):
    engine, me, foe = _fight()
    ctx = _ctx(engine, me, foe)
    ctx.action.parameters["typed"] = {**ctx.action.parameters.get("typed", {}), "source": source}
    typed_executor.run_effects(ctx, [{"type": "condition", "condition": "drowsy", "applies_to": "target", "duration": "one_minute"}])
    assert ("count" in _conditions(foe, "drowsy")[0].data) is deepens


@pytest.mark.parametrize("cost", [0, 3])
def test_a_line_can_be_for_the_paid_or_for_the_free_use(cost):
    engine, me, foe = _fight()
    ctx = _ctx(engine, me, foe)
    ctx.typed["numbers"]["_cp_cost"] = cost
    typed_executor.run_effects(ctx, [{"type": "condition", "condition": name, "applies_to": "target", "duration": "one_minute", "paid_cp": paid}
                                     for name, paid in (("blinded", True), ("deafened", False))])
    assert (bool(_conditions(foe, "blinded")), bool(_conditions(foe, "deafened"))) == (bool(cost), not cost)


def test_a_mark_can_be_taken_off_whichever_art_laid_it():
    """"guards": ["mark:Toll"]: the user's mark, also one from another of its abilities."""
    from combat import action_text
    engine, me, foe = _fight()
    typed_executor.run_effects(_ctx(engine, me, foe), [{"type": "mark", "mark": "Toll", "applies_to": "target", "duration": "one_minute"}])
    other = _ctx(engine, me, foe)
    other = replace(other, effect_source="action:typed.another_art")
    typed_executor.run_effects(other, [{"type": "escape_option", "applies_to": "target", "guards": ["mark:Toll"], "kind": "certain", "name": "Scrape it off"}])
    held = _conditions(foe, "escape_option")[0]
    assert held.data["guards"] == [_marked(foe, "toll")[0].instance_id]


def test_what_lasts_until_the_end_of_the_turn_still_stands_as_the_end_is_told():
    """Thunder in the Sheath: one saber attack this turn, and the saber is back in its sheath as the turn ends."""
    from tests.h1_support import FOE, ME, duel, held
    engine = duel(["tianxia.subpath.qi.hidden_thunder_draw_saber_cultivator.feature.thunder_in_the_sheath"], primary="Qi", cl=5)
    me, foe = engine.state.actors[ME], engine.state.actors[FOE]
    typed_executor.run_effects(_ctx(engine, me, foe), [
        {"type": "state", "name": "saber_drawn", "applies_to": "self", "duration": "until_removed"},
        {"type": "state", "name": "saber_struck", "applies_to": "self", "duration": "until_end_of_turn"}])
    assert held(me, "condition:typed.state.saber_drawn")
    engine.end_turn()
    assert not held(me, "condition:typed.state.saber_")
