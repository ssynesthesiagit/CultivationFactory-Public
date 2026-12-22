"""Moved from APP/tests/test_fd16_empty_cards.py with combat/ext/action_card_text.py (STRIPALL 2026-12-07).

The card-text table and its seam are the old add-on, kept read-only in reference/addons/combat/ext/
action_card_text.py; these tests exercise it and are never collected (reference/ is not imported).
"""
from __future__ import annotations

from combat.ext.action_card_text import CARDS, card_text


def test_every_card_text_record_names_printed_text():
    """A mistyped or renamed printed record would leave the card with its lead sentence and nothing else."""
    from combat.rule_help import printed_rule_text

    missing = sorted(f"{key} -> {record}" for key, (_lead, record) in CARDS.items()
                     if record and not printed_rule_text(record))
    assert missing == [], ("combat/ext/action_card_text.py names printed records that no longer exist, so "
                           "those cards would silently lose the rulebook text: " + ", ".join(missing))



def test_every_card_text_entry_produces_a_body():
    """The seam itself: a mistyped key would compile and silently render nothing."""
    for key in CARDS:
        row = {"source_definition_id": f"action:typed.deadbeef.{key}", "display_name": key,
               "parameters": {}, "economy": "ACTION"}
        text = card_text(row)
        assert isinstance(text, str) and text.strip(), key



def test_card_text_is_inert_for_another_plugins_button():
    row = {"source_definition_id": "action:typed.deadbeef.weapon.strike", "display_name": "Strike",
           "parameters": {}, "economy": "ACTION"}
    assert card_text(row) is None



def test_card_text_yields_to_another_plugins_more_specific_text():
    """Review 071551 blocking 2: the seam must not overwrite a plug-in's own words for the same button.

    combat/ext/action_help.py already describes a shared "escape a grapple" control, and the card body is
    the first non-empty button_description (combat/action_text.py), read in module-name order -- this
    module sorts first. So the seam answers only for buttons no other hook describes.
    """
    from combat.action_text import describe_action

    row = {"source_definition_id": "action:typed.deadbeef.qi5_break_chains",
           "display_name": "Break Chains of Qi", "economy": "ACTION", "range_ft": 5,
           "parameters": {"typed": {"effects": [{"type": "escape_grapple"}], "numbers": {"escape_bonus": 2}}}}
    assert card_text(row) is None, "the seam shadowed action_help's own escape-a-grapple text"
    assert describe_action(row).startswith("Action: escape a grapple"), (
        "the card body must be the plug-in's escape text, not the seam's Break Chains of Qi lead")



def test_card_text_keeps_its_words_where_the_generic_helper_would_be_wrong():
    """The Tackle button is deliberately in SUPERSEDES: the generic Unarmed Strike helper says "Action: use
    Grapple in place of one unarmed attack", but Tackle is a Bonus Action after a Dash with the replaced
    attack taken out (combat/ext/wrestling_tackle.py)."""
    from combat.ext.action_card_text import SUPERSEDES

    assert SUPERSEDES <= set(CARDS), "a SUPERSEDES key that is not a CARDS entry would silently do nothing"
    row = {"source_definition_id": "action:typed.deadbeef.unarmed.grapple.tackle",
           "display_name": "Tackle: Grapple", "economy": "BONUS_ACTION", "range_ft": 5,
           "parameters": {"typed": {"unarmed_option": "grapple", "effects": [
               {"type": "save", "ability": "STR_OR_DEX",
                "on_fail": [{"type": "condition", "condition": "grappled", "applies_to": "target"}]}]}}}
    text = card_text(row)
    assert isinstance(text, str) and text.startswith("Bonus Action in a turn you took the Dash action"), text



