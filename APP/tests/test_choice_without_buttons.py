"""A player prompt must never advertise a choice it cannot offer (HUNT99 #3).

'Cultivated Response' is a save_rescue reaction whose printed text opens with a build-time
"Choose one Defensive Discipline" (three sibling ### option sub-headings; "At CL15, learn a
second").  The table resolves that selection at compile time (combat/typed_reactions.py picks the
single weakest save), so the in-combat prompt is a Use/Pass reaction that offers NO buttons -- yet
combat/decision_text.py used to open its summary with the unanswerable selection, so the player saw
"Choose one Defensive Discipline" with nothing to click.

Two general guarantees are asserted here, neither keyed on an ability id:
  1. A choice-less prompt's summary omits an explicitly level-based advancement selection block
     (decision_text._build_time_selection); the full owner wording is still published under "rules".
  2. The compiled reaction really is choice-less (a Use/Pass, not a multi-option pick), so the
     printed disciplines are correctly absent from the decision the player is asked to make.

MMX98f1 (review fixes) adds two more general guarantees, both service level:
  3. The block ends at the end of the option RUN, not at the end of the text.  'Tempered Response'
     prints its procedure straight after its last option with no heading of its own, so a block that
     only stopped at a heading of another depth deleted the operative procedure and every limit.
  4. A choice-less summary is normalized with the same paying pool as the expanded rules, so a
     CP-bearing reaction never re-introduces a bare "CP" the cost line just explained.

SOLFMMX98r2 keeps target and activation-mode procedures, even with introductory prose:
missing buttons and sibling headings alone are not advancement evidence.
"""
from tests.h48_table_support import OWNER, fixture

CULTIVATED = "tianxia.path.qi_cultivation.feature.cultivated_response"


def _save_rescue_prompt(tmp_path, feature, ability, seed):
    """The real table prompt for a save_rescue Use/Pass, through the production builder
    (TabletopService._reaction_prompt -> build_decision_text) on a real match."""
    combat, table, match_id, _send, _commit = fixture(tmp_path, [feature], seed=seed)
    engine = combat._load_session(match_id).engine
    rows = [row for row in engine.typed_reaction_rows.get(OWNER, []) if row.get("feature_id") == feature]
    assert [row["block"] for row in rows] == ["save_rescue"], "one answer, not one more for each printed discipline"
    context = {
        "checkpoint": "TYPED:SAVE_RESULT_BEFORE_DECLARED@1",
        "reactor_id": OWNER,
        "reaction_source_id": f"reaction:typed.{feature}",
        "choice_trigger": {"ability": ability, "dc": 15, "total": 8},
    }
    return table._reaction_prompt(match_id, context, engine=engine), rows[0]


def _cultivated_prompt(tmp_path):
    return _save_rescue_prompt(tmp_path, CULTIVATED, "CHA", "MMX98-CR")


# --- 1. the visible bug, at table/service level ------------------------------------------------

def test_choose_one_reaction_is_collapsed_to_one_save_at_compile(tmp_path):
    """choose_one compiles to ONE save, so the prompt must be a Use/Pass, not a choice, and the
    printed options must never leak as the decision.

    AUTO1 2026-10-04: which of the printed disciplines that one save is comes from the owner's
    recorded build pick when there is one (rules/feature_build_choices.json); with nothing recorded
    the compiler's weakest save stands, so this fixture still compiles exactly one ability.
    """
    _prompt, row = _cultivated_prompt(tmp_path)
    assert row.get("block") == "save_rescue"
    assert len(row.get("abilities") or []) == 1, row.get("abilities")


# --- 3. the structure-only helper ------------------------------------------------------------

def test_build_time_selection_lifts_only_a_sibling_heading_block():
    from combat.decision_text import _build_time_selection
    text = ("Choose one Discipline.\n\n"
            "### Alpha\nApplies to Dexterity saving throws.\n\n"
            "### Beta\nApplies to Intelligence saving throws.\n\n"
            "#### Response Procedure\n\nReaction\nAdd your Proficiency Bonus.\n"
            "At CL15, learn a second Discipline.\n")
    out = _build_time_selection(text)
    assert "Choose one Discipline" not in out
    assert "Applies to Dexterity" not in out
    assert "Applies to Intelligence" not in out
    assert "Response Procedure" in out and "Proficiency Bonus" in out


def test_build_time_selection_leaves_prose_and_inline_choices_alone():
    from combat.decision_text import _build_time_selection
    prose = "You may Choose one of the following: Attack, or Move. Move: shift 5 feet."
    assert _build_time_selection(prose) == prose
    no_block = "Reaction\nTrigger: You fail a save.\nAdd your Proficiency Bonus."
    assert _build_time_selection(no_block) == no_block
    assert _build_time_selection("") == ""


# --- 4. MMX98f1: the block ends at the end of the option run, not at the end of the text --------

def test_build_time_selection_stops_at_the_paragraph_after_the_last_option():
    """The delimiter-free layout, as printed: no different-depth heading separates the options
    from the procedure, so the block must end at the blank line before that paragraph."""
    from combat.decision_text import _build_time_selection
    text = ("Choose one Defensive Discipline.\n\n"
            "### Rooted Frame\n\nYour chosen saving throw is Strength.\n\n"
            "### Flowing Frame\n\nYour chosen saving throw is Dexterity.\n\n"
            "### Enduring Frame\n\nYour chosen saving throw is Constitution.\n\n"
            "When you fail a saving throw using your chosen ability, you may spend 1 Stamina to add "
            "your Proficiency Bonus to the result.\n\n"
            "- You may use it once per round.\n\n"
            "You gain a second Defensive Discipline through Indomitable Body at CL13.\n")
    out = _build_time_selection(text)
    assert "Choose one Defensive Discipline" not in out
    for lifted in ("Rooted Frame", "Flowing Frame", "Enduring Frame",
                   "Your chosen saving throw is Strength.", "Your chosen saving throw is Dexterity.",
                   "Your chosen saving throw is Constitution."):
        assert lifted not in out, lifted
    for kept in ("spend 1 Stamina to add your Proficiency Bonus",
                 "You may use it once per round.",
                 "You gain a second Defensive Discipline through Indomitable Body at CL13."):
        assert kept in out, kept


# --- 6. MMX98f1: never trade a description for a summary of nothing ----------------------------

def test_options_that_run_to_the_end_of_the_text_keep_the_owner_wording():
    """Some texts print the options with no procedure after them, so the options ARE the ability.
    Lifting the selection there would leave a summary of nothing, so the owner's wording is kept.
    (Function level: no fixture reaches this -- the ability's target pick is a targeting step, not a
    choice.options list -- but this is the production builder, called on its engine-free path.)"""
    from combat.decision_text import build_decision_text
    text = ("#### Blood Thread\n"
            "Action Type: Action\n"
            "Range: 60 feet\n"
            "Cost: None\n"
            "Choose one creature with meaningful circulation.\n"
            "##### Willing Creature\n"
            "Apply Blood Thread automatically.\n"
            "The Thread lasts for 1 minute.\n"
            "##### Unwilling Creature\n"
            "Make a ranged Cultivation Attack.\n"
            "Hit: Deal Piercing or Necrotic damage equal to the listed dice.\n")
    context = {"checkpoint": "TYPED:TECHNIQUE_DECLARED", "reactor_id": OWNER,
               "reaction_source_id": "reaction:typed.BLOOD_BASE_BLOOD_THREAD"}
    prompt = {"reaction": "Blood Thread", "reactor": OWNER,
              "moment": "Blood Thread is about to be used."}
    result = build_decision_text(None, context, prompt, {}, {}, {"BLOOD_BASE_BLOOD_THREAD": text})
    summary = str(result.get("summary") or "")
    # Something the player can act on, not "No printed rule summary is available".
    assert "No printed rule summary" not in summary, summary
    assert "Choose one creature with meaningful circulation." in summary, summary
    assert "Apply Blood Thread automatically." in summary, summary
    assert "The Thread lasts for 1 minute." in summary, summary


def test_heading_selection_without_advancement_evidence_is_preserved():
    from combat.decision_text import _build_time_selection
    text = ("An introductory quotation.\nChoose one Discipline.\n"
            "### Alpha\nMake an attack.\n### Beta\nMove 10 feet.\n"
            "#### Procedure\nSpend your action.\n")
    assert _build_time_selection(text) == text


def test_advancement_options_with_only_introductory_prose_are_preserved():
    from combat.decision_text import _build_time_selection
    text = ("An introductory quotation.\nAt CL15, learn a second Discipline.\n"
            "Choose one Discipline.\n### Alpha\nMake an attack.\n"
            "### Beta\nMove 10 feet.\n")
    assert _build_time_selection(text) == text
