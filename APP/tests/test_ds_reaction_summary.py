"""D20 option summaries describe the registered option, not a nonexistent menu."""
from tests.test_tabletop_hunt6 import on_hold, HOLD
from tests.test_lock2_persistence import act
from tests.hunt15_support import fight, turn, LEFT as OWNER, ALLY as FRIEND, RIGHT as FOE


def test_waking_dream_prompt_explains_the_automated_option(tmp_path, monkeypatch):
    feature = "tianxia.tradition.spirit.dreamweaver.feature.waking_dream_revision"
    combat, table, mid = fight(tmp_path, [feature], primary="Resonance", ally=[])
    turn(table, mid, OWNER)
    on_hold(monkeypatch, lambda engine: engine._roll_save(engine.state.actors[FRIEND], "DEX", 100, HOLD))
    result = act(table, mid, HOLD)
    assert result["status"] == "REACTION_REQUIRED"
    prompt = result["reaction"]
    assert not prompt.get("choice")
    # The summary is the registered option's own printed line, read by feature id
    # through the same printed_rules/plain path decision_text uses: the first
    # bulleted option line of Waking Dream Revision is Rehearse Success.
    from combat.decision_text import plain as decision_plain
    from combat.status_text import printed_rules as _printed_rules

    printed = decision_plain(_printed_rules()[feature])
    expected = next(line.removeprefix("- ") for line in printed.splitlines()
                    if line.startswith("- ") and ":" in line)
    assert prompt["summary"] == expected
    assert prompt["table_note"].startswith("Use runs Rehearse Success.")
    assert "does not choose the other printed options" in prompt["table_note"]
    assert prompt["cost"] == "Reaction + 3 Resonance"
    assert "Limit:" in prompt["limits"] and "round" in prompt["limits"]
    from combat.ext.d20_rewrite import decision_text
    from combat.status_text import printed_rules
    engine = combat._load_session(mid).engine
    assert decision_text(engine, {**prompt["context"], "reactor_id": FOE}, printed_rules()) is None
    assert decision_text(engine, {**prompt["context"], "checkpoint": "TYPED:MOVED@1"}, printed_rules()) is None


def test_stamina_guard_summary_has_no_bare_economy_line(tmp_path, monkeypatch):
    from combat import typed_reactions
    combat, table, mid = fight(tmp_path, ["tianxia.path.body_refining.feature.stamina_guard"], primary="Stamina")
    turn(table, mid, OWNER)
    on_hold(monkeypatch, lambda engine: typed_reactions.on_damage(engine, engine.state.actors[OWNER], 24, 0, HOLD, FOE))
    result = act(table, mid, HOLD)
    assert result["status"] == "REACTION_REQUIRED"
    # No bare economy line: the summary must carry the printed soak procedure,
    # read by the dice line from the prompt's own printed rules (the same text
    # build_decision_text summarised), whatever wording the record now carries.
    summary = result["reaction"]["summary"]
    dice_line = next(line.strip() for line in result["reaction"]["rules"].splitlines() if "1d10" in line)
    assert dice_line in summary
    assert summary.splitlines()[0].strip().casefold() not in ("reaction", "reaction; no resource cost")
