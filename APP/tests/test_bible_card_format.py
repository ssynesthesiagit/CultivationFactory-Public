"""Plain Bible fields reach the player card and each affected zone hover."""
import json
import re
from pathlib import Path

from combat.condition_text import _together, plain_reading
from combat.player_text import one_paragraph
from factory_authoring.player_rules import plain_card_text
from factory_authoring.record_display import record_display


COURT = 'tianxia.talent.disease.court_of_the_crawling_fever'

# The public export scrambles prose values but keeps field labels, numbers, units, short words and
# each word's length and capitalisation (tools/public_test_prose.py), so a quoted private line cannot
# be matched there. Each pattern below is the exact shipped line with every word the scramble
# replaces written as its length/case shape; the lines themselves, and the gloss sentence, are loaded
# from the shipped card/record text instead of quoted, so the pipeline checks stay exact word for
# word in both copies.
COURT_FIELDS = [
    r'Requires: CL 10\+ \([A-Z][a-z]{10} [A-Z][a-z]{4}\)',
    r'Action: A[a-z]{5}',
    r'Area: 30-ft [a-z]{4}',
    r'Duration: C[a-z]{12}, up to 1 minute',
    r'Cost: 7 [a-z]{11} [a-z]{6}',
]
GLOSS = r"[A-Z][a-z]{10} [a-z]{6} are [a-z]{4} Path's [a-z]{8}: [A-Z][a-z]{6}, Qi or [A-Z][a-z]{8}\."


def _gloss_line(plain_text):
    """The resource-definition line plain_card_text writes out from a card's CP gloss line."""
    return next(line for line in plain_text.splitlines() if re.fullmatch(GLOSS, line))


def test_card_fields_and_rule_lines_survive_on_the_four_zone_hovers():
    cards = json.loads((Path(__file__).resolve().parents[1] / 'authority' /
                        'typed_mechanics' / 'player_text.json').read_text())['records']
    court = cards[COURT]
    lines = court.splitlines()
    fields = lines[next(i for i, line in enumerate(lines) if line.startswith('Requires:')):][:5]
    for pattern, line in zip(COURT_FIELDS, fields):
        assert re.fullmatch(pattern, line), line
    assert all('*' not in card and all(' | ' not in line or line.lstrip().startswith('|')
                                      for line in card.splitlines()) for card in cards.values())

    # The Court has no status key. Its old 'crawling_fever_choice' key was the setting pill the Bible
    # rewrite removed, never the area. The hover on its area is built in the fight from this record card
    # (status_text.describe, kind "zone"), so the Court's line reads that card through the two steps
    # every catalogued record card takes (all_conditions, zone_readings).
    court_plain = plain_card_text(record_display(COURT)['text'])
    court_area = _together(plain_reading(court_plain), [])
    assert '. '.join(fields) + '. ' + _gloss_line(court_plain) in court_area

    # The three flight statuses are the same case. Their catalogue keys came only from the
    # generated_status_text extension readings STRIPALL removed (HOOKCUT5A: _extension_readings
    # now returns {}), so zone_readings() no longer carries them at all. A flight hover in a
    # fight is built the same way as the Court's: status_text.describe reads the talent's
    # record card from the condition's source record. Read each flight talent's card through
    # the same two steps.
    for record in ('tianxia.talent.radiance.heavenly_radiance',
                   'TAL_SHADOW_SHADOW_SOVEREIGN_INCARNATION',
                   'TAL_VOID_VOID_SOVEREIGN_INCARNATION'):
        plain = plain_card_text(record_display(record)['text'])
        hover = _together(plain_reading(plain), [])
        assert re.search(r'\. Action: [A-Z][a-z]{4} [A-Z][a-z]{5}\. Duration: 1 minute', hover)
        assert re.search(r'\. Cost: \d+ [a-z]{11} [a-z]{6}', hover)
        use_limit = next(line for line in plain.splitlines() if line.startswith('Use limit:'))
        assert re.fullmatch(r'Use limit: Once per [a-z]{4} [a-z]{4}', use_limit)
        assert '. ' + use_limit + '. ' + _gloss_line(plain) in hover


def test_one_paragraph_preserves_the_last_line_ending():
    for ending in ("", ".", "!", "?", ":", ",", ";", ".)", ".”"):
        last = "Half cover" + ending
        assert one_paragraph("  Half   cover" + ending + "\n ") == last
        assert one_paragraph("Cost: 1 Qi\n\n" + last) == "Cost: 1 Qi. " + last
    for sentence in ("Wait (until the turn ends.)", "The spirit says “Wait.”"):
        assert one_paragraph(sentence + "\nNext turn") == sentence + " Next turn"
        assert _together("Act now", [sentence]) == "Act now. " + sentence
