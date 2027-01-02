"""One moment is one question: what it holds, what a pick does, and what a pick that no longer fits costs."""
import pytest

from combat import typed_reactions
from combat.reaction_moment import QUESTION
from tests.test_reaction_moments import ALLY, FOE, REACTOR, TEMP, _engine, _row
from tests.test_reaction_effects_r6 import HIT

STAMINA = "resource:core.stamina"
SOAK = {"block": "damage_soak", "feature_id": "TEST_SOAK", "name": "Soak", "resource_id": STAMINA, "minimum_damage": 1, "max_spend": 3,
        "die": 6, "reaction": True}


def _cut(amount):
    return [{"type": "damage_modifier", "flat": amount, "applies_to": "self", "evidence": "reduce the damage"}]


def _table(rows, *picks):
    """A fight in which a player holds the reactor, picks ``picks`` by name and passes everything else."""
    engine = _engine([{"ask": True, **row} for row in rows])
    me = engine.state.actors[REACTOR]
    me.resource_maximums[STAMINA] = me.resources[STAMINA] = 5
    engine.typed_ask_reactors, engine._active_intent, engine.asked = frozenset({REACTOR}), HIT, []

    def decide(intent, checkpoint, reactor_id, source, context=None):
        from combat.gate2_runtime_models import ReactionDecision

        window = engine._reaction_trigger["window"]
        engine.asked.append({**window, "source": source, "picked_before": (context or {}).get("preferred")})
        options = [o["id"] for one in window["answers"] for o in one["options"] if o["label"].split(" (")[0] in picks]
        return ReactionDecision(checkpoint=checkpoint, reactor_id=reactor_id, reaction_source_id=source,
                                selection="USE" if options else "DECLINE", option_ids=tuple(options) if source.startswith(QUESTION) else ())

    engine._reaction_decision = decide
    return engine


def _blow(engine, damage):
    me = engine.state.actors[REACTOR]
    left = typed_reactions.on_damage(engine, me, damage, 0, "test", FOE, damage_type="FORCE")
    return left, me


def _names(asked):
    return [one["name"] for one in asked["answers"]]


def test_a_reaction_and_a_free_extra_are_one_question_and_both_are_used():
    rows = [_row("damaged", _cut(4), name="Brace"), _row("damaged", name="Steel", free=True, optional=True, feature_id="TEST_STEEL")]
    engine = _table(rows, "Brace", "Steel")
    left, me = _blow(engine, 10)
    assert [_names(asked) for asked in engine.asked] == [["Brace", "Steel"]]
    assert [one["takes_reaction"] for one in engine.asked[0]["answers"]] == [True, False]
    assert (left, me.temporary_hp, me.reaction_available) == (6, 3, False)
    engine = _table(rows, "Steel")
    left, me = _blow(engine, 10)
    assert (left, me.temporary_hp, me.reaction_available) == (10, 3, True) and len(engine.asked) == 1


def test_a_free_answer_on_auto_comes_picked_and_auto_keeps_out_when_the_reaction_is_asked():
    rows = [{**_row("damaged", _cut(4), name="Brace"), "ask": True}, {**_row("damaged", _cut(5), name="Duck", feature_id="TEST_DUCK"), "ask": False},
            {**_row("damaged", name="Steel", free=True, optional=True, feature_id="TEST_STEEL"), "ask": False}]
    engine = _table(rows)
    left, me = _blow(engine, 10)
    assert [one["name"] for one in engine.asked[0]["answers"] if one["ready"]] == ["Steel"]
    assert engine.asked[0]["picked_before"] == [one["id"] for one in engine.asked[0]["answers"] if one["ready"]]
    assert (left, me.reaction_available) == (10, True)
    engine = _table([{**row, "ask": False} for row in rows])  # everything on Auto: no question
    left, me = _blow(engine, 10)
    assert not engine.asked and me.temporary_hp == 3 and not me.reaction_available and left < 10


def test_a_pick_that_no_longer_fits_costs_nothing():
    """The first answer takes all of the damage away, so the free one against damage has nothing left to answer."""
    rows = [_row("damaged", _cut(20), name="Wall"),
            _row("damaged", _cut(2), name="Trim", free=True, optional=True, feature_id="TEST_TRIM", costs=[{"resource_id": STAMINA, "amount": 1}])]
    engine = _table(rows, "Wall", "Trim")
    left, me = _blow(engine, 10)
    assert _names(engine.asked[0]) == ["Wall", "Trim"]
    assert (left, me.resources[STAMINA]) == (0, 5)


def test_the_answer_to_falling_waits_in_the_same_question_and_is_used_only_if_needed():
    rows = [_row("damaged", _cut(4), name="Brace", free=True, optional=True), _row("drop_to_zero", [{"type": "hold_at_1hp", "keep": 1}], name="Stand")]
    for damage, hp, spent in ((12, 1, True), (9, 3, False)):  # with 8 HP: 12 - 4 still fells, 9 - 4 does not
        engine = _table(rows, "Brace", "Stand")
        me = engine.state.actors[REACTOR]
        me.current_hp = 8
        engine._commit_damage(me, damage, "FORCE", "test", FOE, HIT, reaction_depth=0)
        assert [_names(asked) for asked in engine.asked] == [["Brace", "Stand"]]
        assert [one["if_needed"] for one in engine.asked[0]["answers"]] == [False, True]
        assert (me.current_hp, not me.reaction_available) == (hp, spent)


@pytest.mark.parametrize("amount", [1, 3])
def test_an_answer_with_amounts_offers_each_of_them(amount):
    engine = _table([dict(SOAK)], f"Soak: {amount} Stamina")
    _left, me = _blow(engine, 10)
    assert [option["label"] for option in engine.asked[0]["answers"][0]["options"]] == [f"Soak: {n} Stamina" for n in (1, 2, 3)]
    assert me.resources[STAMINA] == 5 - amount and not me.reaction_available


def test_one_name_is_one_answer_and_two_names_are_two():
    halves = [_row("damaged", list(TEMP), name="Shell", free=True, optional=True), _row("damaged", _cut(4), name="Shell", free=True, optional=True)]
    engine = _table(halves, "Shell")
    left, me = _blow(engine, 10)
    assert _names(engine.asked[0]) == ["Shell"] and (left, me.temporary_hp) == (6, 3)
    halves[1]["name"] = "Shell: Harden"
    engine = _table(halves, "Shell: Harden")
    left, me = _blow(engine, 10)
    assert _names(engine.asked[0]) == ["Shell", "Shell: Harden"] and (left, me.temporary_hp) == (6, 0)


def test_taking_an_attack_for_an_ally_is_a_question_of_its_moment():
    from combat.attack_declaration import take_the_attack

    for picks in (("Interpose",), ()):
        engine = _table([_row("ally_attacked", [{"type": "redirect_attack"}], name="Interpose", range_ft=30)], *picks)
        foe, ally, me = (engine.state.actors[who] for who in (FOE, ALLY, REACTOR))
        taken = take_the_attack(engine, foe, ally, HIT, {"attack_spec": {"attack_bonus": 0}, "range_ft": 60, "source_id": "test:strike"})
        assert _names(engine.asked[0]) == ["Interpose"]
        assert (taken and taken["target_id"], me.reaction_available) == ((REACTOR, False) if picks else (None, True))


def test_the_declared_attack_and_its_roll_are_one_question():
    hinder = [{"roll_target": None, "type": "attack_modifier", "flat": 2, "applies_to": "target", "evidence": "the roll takes a -2 penalty"}]
    rows = [_row("attacked", name="Guard", free=True, optional=True), _row("creature_d20", hinder, name="Jinx", range_ft=60, rolls=["attack"])]
    engine = _table(rows, "Jinx")
    foe, me = engine.state.actors[FOE], engine.state.actors[REACTOR]
    spec = {"attack_bonus": 0}
    typed_reactions.on_attacked(engine, foe, me, spec, HIT)
    shaped = typed_reactions.on_d20_pending(engine, foe, "attack", opponent=me, picks=spec["picks"])
    assert [_names(asked) for asked in engine.asked] == [["Guard", "Jinx"]]
    assert (shaped["bonus"], me.temporary_hp, me.reaction_available) == (-2, 0, False)


def test_what_a_creature_does_and_what_follows_from_it_are_one_question():
    engine = _table([_row("moved", name="Shadow", range_ft=60)], "Poise")
    poise = {**_row("on_event", name="Poise", free=True, optional=True, event="moved", by="enemy"), "block": "on_event", "ask": True}
    engine.typed_passive_rows[REACTOR] = [poise]
    typed_reactions.on_creature_event(engine, engine.state.actors[FOE], "moved", moved_ft=10)
    me = engine.state.actors[REACTOR]
    assert [_names(asked) for asked in engine.asked] == [["Shadow", "Poise"]]
    assert (me.temporary_hp, me.reaction_available) == (3, True)


def test_passing_until_the_next_turn_asks_about_everything_else():
    rows = [_row("damaged", _cut(4), name="Brace"), _row("damaged", name="Steel", free=True, optional=True, feature_id="TEST_STEEL")]
    engine = _table(rows)
    me = engine.state.actors[REACTOR]
    engine.reaction_quiet = {REACTOR: {"turn": me.turns_started, "since": {"TEST_DAMAGED": -1}}}
    _blow(engine, 10)
    me.turns_started += 1
    _blow(engine, 10)
    assert [_names(asked) for asked in engine.asked] == [["Steel"], ["Brace", "Steel"]]


def test_whom_an_answer_strikes_is_chosen_with_it():
    strike = [{"type": "attack", "attack_kind": "unarmed", "count": 1}]
    row = _row("condition_gained", strike, name="Tumble", conditions=["prone"], reaction_target="creature_in_reach")
    engine = _table([row], "Tumble: strike Factory Ally")
    foe, ally, me = (engine.state.actors[who] for who in (FOE, ALLY, REACTOR))
    foe.position = type(foe.position)(x=5, y=7)
    ally.team_id = foe.team_id
    typed_reactions.offer_condition_gained(engine, me, foe, "prone")
    assert sorted(option["label"] for option in engine.asked[0]["answers"][0]["options"]) == [
        "Tumble: strike Factory Ally", "Tumble: strike Factory Foe"]
    assert [e.target_ids for e in engine.events if e.event_type == "ATTACK_ROLLED"] == [(ALLY,)] and not me.reaction_available


def test_what_an_answer_opens_is_asked_with_it_and_used_only_with_it():
    """The mark an answer spends, and what more can be bought with it, belong to the same question."""
    from combat.typed_executor import mark_condition_id

    extra = {"type": "paid_option", "talent": "TEST_MORE", "name": "More", "ways": [[{"resource_id": STAMINA, "amount": 2}]], "effects": list(TEMP)}
    strike = _row("damaged", [{"type": "spend_mark", "mark": "Ember", "applies_to": "target"}, extra], name="Flare", costs=[{"resource_id": STAMINA, "amount": 1}])
    glow = {**_row("on_event", name="Glow", free=True, optional=True, feature_id="TEST_GLOW", costs=[{"resource_id": STAMINA, "amount": 1}]),
            "block": "on_event", "event": "spend_mark", "watcher": "target", "mark": "Ember", "ask": True}
    for picks, stamina, temporary in ((("Flare", "More", "Glow"), 1, 3), (("Flare", "Glow"), 3, 3), (("Flare",), 4, 0), (("More", "Glow"), 5, 0)):
        engine = _table([strike], *picks)
        engine.typed_passive_rows[REACTOR] = [glow]
        engine._apply_condition(engine.state.actors[FOE], mark_condition_id("Ember", REACTOR), "test", REACTOR, expires_on="SCENE_END")
        _left, me = _blow(engine, 10)
        assert [_names(asked) for asked in engine.asked] == [["Flare", "More", "Glow"]]
        assert engine.asked[0]["answers"][0]["opens"] == [one["id"] for one in engine.asked[0]["answers"][1:]]
        assert (me.resources[STAMINA], me.temporary_hp) == (stamina, temporary)


def test_the_question_says_what_happens_and_what_each_answer_does_and_costs():
    rows = [_row("damaged", _cut(4), name="Brace"), dict(SOAK), _row("damaged", name="Steel", free=True, optional=True, feature_id="TEST_STEEL",
                                                                     costs=[{"resource_id": STAMINA, "amount": 6}])]
    engine = _table(rows)
    me, foe = engine.state.actors[REACTOR], engine.state.actors[FOE]
    me.current_hp = 30
    _blow(engine, 10)
    asked, = engine.asked
    assert (asked["title"], asked["stakes"]) == ("10 damage is coming", f"{foe.display_name}, Force.")
    assert asked["hp"] == {"now": 30, "max": me.maximum_hp, "after": 20} and "spent" not in asked
    assert [(one["does"], one["price"]) for one in asked["answers"]] == [
        ("1d6 less for each Stamina: 3 or 4 on average.", "1 to 3 Stamina"), ("4 less.", "")]
    assert asked["blocked"] == [("Steel", "You have 5 Stamina, it costs 6.")]
    me.reaction_available, me.temporary_hp = False, 6
    engine.typed_reaction_rows[REACTOR][2]["costs"] = []
    _blow(engine, 10)
    assert _names(engine.asked[1]) == ["Steel"] and engine.asked[1]["spent"] == "Back at the start of your turn."
    assert engine.asked[1]["stakes"].endswith("Your 6 Temporary HP go first.")
    me.reaction_available, me.temporary_hp, me.current_hp = True, 0, 30
    engine.typed_passive_rows = {REACTOR: [{"block": "living_sources", "feature_id": "TEST_GUN", "pb": 3, "shells": True}]}
    _blow(engine, 10)
    assert engine.asked[2]["hp"]["after"] == 23  # the shells of a Gun keeper still keep their part off


def test_the_moment_and_the_first_words_of_an_ability_come_from_its_own_text():
    from combat.reaction_words import printed, when

    rows = [_row("damaged"), _row("ally_damaged")]
    assert when(rows, "A foe deals damage.") == "A foe deals damage"
    assert when(rows, "") == "When you take damage or an ally takes damage"
    text = "# Two Ways\nReaction\nCost: 1 CP\nFor the duration:\n- Hold (1 CP): Stand firm. Take half.\n- Give (0 CP): Step back 5 feet."
    assert printed(text, "Two Ways — Give") == "Step back 5 feet."


def test_what_answers_a_counter_is_one_question():
    """A technique that is countered is a pattern unwoven as well: one moment, for the talents of both names."""
    from tests.foundation_fight import ME, Fight
    from tests.test_reaction_effects_r6 import _typed_action, _use

    talents = ("dazing_unweave_1_cp_on_successful_counter", "vicious_unweave_1_cp_on_successful_unweave_counter_1_turn")
    passive = Fight([f"tianxia.talent.qiweaving.{name}" for name in talents], cl=10, qi=20).e.typed_passive_rows[ME]
    engine = _table([_row("technique_used", [{"type": "counter_technique", "contest": "check"}], name="Counter", range_ft=60, numbers={"attack_bonus": 40})], "Counter")
    engine.typed_passive_rows[REACTOR] = [{**row, "ask": True} for row in passive if row["block"] == "on_event"]
    _use(engine, FOE, _typed_action(engine, FOE, [{"type": "damage", "flat": 9, "applies_to": "target"}], save_dc=14), ALLY)
    assert [_names(asked) for asked in engine.asked] == [["Counter"], ["Dazing Unweave", "Vicious Unweave"]]


def test_the_question_names_who_uses_what_on_whom_and_a_free_step_is_none():
    from tests.test_reaction_effects_r6 import _typed_action, _use

    engine = _table([_row("technique_used", [{"type": "damage", "flat": 1, "applies_to": "target"}], name="Needle", range_ft=60)], "Needle")
    foe, ally = (engine.state.actors[key].display_name for key in (FOE, ALLY))
    actions = []
    for effects, kind, whom in (([{"type": "damage", "flat": 9, "applies_to": "target"}], "HOSTILE_ENTITY", ALLY),
                                ([{"type": "movement", "applies_to": "self", "distance_ft": 0, "no_opportunity_attacks": True}], "SELF", FOE)):
        actions.append(_typed_action(engine, FOE, effects, kind))
        engine.state.actors[FOE].action_available = True
        _use(engine, FOE, actions[-1], whom)
    assert [(asked["title"], asked["cause"]) for asked in engine.asked] == [
        (f"{foe} uses {actions[0].display_name} on {ally}", actions[0].source_definition_id)]


def test_damage_that_is_put_off_says_when_it_lands():
    engine = _table([_row("damaged", [{"type": "defer_damage", "applies_to": "self"}], name="Later")])
    _blow(engine, 10)
    assert engine.asked[0]["answers"][0]["does"] == "None of it lands now. It comes at the end of your next turn instead."


def test_a_save_that_stops_the_technique_says_so():
    """What the save decides has no words of its own there: the answer's printed rule is told with it."""
    from tests.test_reaction_effects_r6 import _typed_action, _use

    engine = _table([_row("technique_used", [{"type": "save", "ability": "charisma", "on_fail": [{"type": "pending_technique_result", "cancel": True}]}],
                          name="Return to Zero", feature_id="tianxia.talent.void.core_void_nullification#return_to_zero", range_ft=60, numbers={"save_dc": 19})])
    _use(engine, FOE, _typed_action(engine, FOE, [{"type": "damage", "flat": 9, "applies_to": "target"}]), ALLY)
    does = engine.asked[0]["answers"][0]["does"]
    assert "Charisma saving throw against DC 19." in does and "fails to take effect" in does
