"""Where a Reaction went: one record each time, which the feed and the sign on the fighter both read."""

from combat import typed_reactions
from combat.history_feed import format_history_feed
from combat.reaction_spent import signs, take
from tests.h1_support import duel
from tests.test_reaction_moments import FOE, REACTOR, _engine, _row

PENALTY = [{"roll_target": None, "type": "attack_modifier", "flat": 2, "applies_to": "target"}]


def _said(engine):
    names = {key: actor.display_name for key, actor in engine.state.actors.items()}
    abilities = {"TEST_CREATURE_D20": "Test Hindrance"}
    spent = [event.model_dump(mode="json") for event in engine.events if event.event_type == "REACTION_SPENT"]
    feed = format_history_feed(spent, [], post_state={}, actor_names=names, definition_names=abilities)
    return [row["summary"] for row in feed], signs(engine)


def _hinder(engine):
    typed_reactions.on_d20_pending(engine, engine.state.actors[FOE], "attack")
    return engine.state.actors[REACTOR].display_name, engine.state.actors[FOE].display_name


def test_a_spent_reaction_is_recorded_once_with_what_it_was_used_for_and_on_whom():
    engine = _engine([_row("creature_d20", PENALTY, range_ft=60, rolls=["attack"])])
    assert _said(engine) == ([], {})  # a fighter of the computer has no sign
    me, foe = _hinder(engine)
    engine.typed_ask_reactors = frozenset({REACTOR})
    lines, sign = _said(engine)
    assert lines == [f"{me} took the Reaction: Test Hindrance on {foe}."]
    assert sign == {REACTOR: {"ready": False, "text": f"Test creature_d20 on {foe}. Back at the start of your turn.",
                              "source_id": "TEST_CREATURE_D20"}}


def test_the_record_says_when_a_players_fighter_used_it_without_asking():
    engine = _engine([_row("creature_d20", PENALTY, range_ft=60, rolls=["attack"])])
    engine.typed_ask_reactors = frozenset({REACTOR})
    assert _said(engine) == ([], {REACTOR: {"ready": True}})
    me, foe = _hinder(engine)
    lines, sign = _said(engine)
    assert lines == [f"{me} took the Reaction: Test Hindrance on {foe} (Auto)."] and sign[REACTOR]["auto"]


def test_a_reaction_taken_away_is_said_to_be_lost_and_is_lost_only_once():
    engine = _engine([])
    engine.typed_ask_reactors = frozenset({REACTOR})
    reactor = engine.state.actors[REACTOR]
    take(engine, reactor, "TEST_CREATURE_D20", lost=True)
    take(engine, reactor, "TEST_CREATURE_D20", lost=True)
    lines, sign = _said(engine)
    assert lines == [f"{reactor.display_name} lost its Reaction to Test Hindrance."]
    assert sign[REACTOR]["text"] == "Lost to another ability. Back at the start of your turn."


def test_the_sign_names_what_the_player_passes_on_until_the_turn():
    engine = _engine([])
    engine.typed_ask_reactors = frozenset({REACTOR})
    engine.reaction_quiet = {REACTOR: {"turn": engine.state.actors[REACTOR].turns_started, "since": {"TEST_CREATURE_D20": -1}}}
    assert signs(engine) == {REACTOR: {"ready": True, "quiet": ["TEST_CREATURE_D20"]}}
    engine.state.actors[REACTOR].turns_started += 1
    assert signs(engine) == {REACTOR: {"ready": True}}


def test_a_reaction_spent_as_initiative_is_rolled_is_recorded_like_any_other():
    """Catches: a fight that cannot begin because somebody in it rings Bell of Warning before there is a fight to record it in."""
    bell = "tianxia.talent.music.bell_of_warning"
    engine = duel([bell], ally_mids=[])
    assert [event.source_definition_id for event in engine.events if event.event_type == "REACTION_SPENT"] == [bell]
