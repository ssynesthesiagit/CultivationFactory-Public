"""Plain Bible fields reach the player card and each affected zone hover."""
import json
from pathlib import Path

from combat.condition_text import _together, plain_reading, zone_readings
from combat.player_text import one_paragraph
from factory_authoring.player_rules import RESOURCE_DEFINITION, plain_card_text
from factory_authoring.record_display import record_display


COURT = 'tianxia.talent.disease.court_of_the_crawling_fever'


def test_card_fields_and_rule_lines_survive_on_the_four_zone_hovers():
    cards = json.loads((Path(__file__).resolve().parents[1] / 'authority' /
                        'typed_mechanics' / 'player_text.json').read_text())['records']
    court = cards[COURT]
    fields = ['Requires: CL 10+ (Cultivation Level)', 'Action: Action', 'Area: 30-ft aura',
              'Duration: Concentration, up to 1 minute', 'Cost: 7 cultivation points']
    assert '\n'.join(fields) in court
    assert all('*' not in card and all(' | ' not in line or line.lstrip().startswith('|')
                                      for line in card.splitlines()) for card in cards.values())

    # The Court has no status key. Its old 'crawling_fever_choice' key was the setting pill the Bible
    # rewrite removed, never the area. The hover on its area is built in the fight from this record card
    # (status_text.describe, kind "zone"), so the Court's line reads that card through the two steps
    # every catalogued record card takes (all_conditions, zone_readings).
    court_area = _together(plain_reading(plain_card_text(record_display(COURT)['text'])), [])
    assert '. '.join(fields) + '. ' + RESOURCE_DEFINITION in court_area
    hovers = zone_readings()
    for key in ('radiance_heavenly_flight', 'shadow_sovereign_flight', 'void_sovereign_flight'):
        assert '. Action: Bonus Action. Duration: 1 minute' in hovers[key]
        assert '. Cost: ' in hovers[key]
        assert '. Use limit: Once per long rest. ' + RESOURCE_DEFINITION in hovers[key]


def test_one_paragraph_preserves_the_last_line_ending():
    for ending in ("", ".", "!", "?", ":", ",", ";", ".)", ".”"):
        last = "Half cover" + ending
        assert one_paragraph("  Half   cover" + ending + "\n ") == last
        assert one_paragraph("Cost: 1 Qi\n\n" + last) == "Cost: 1 Qi. " + last
    for sentence in ("Wait (until the turn ends.)", "The spirit says “Wait.”"):
        assert one_paragraph(sentence + "\nNext turn") == sentence + " Next turn"
        assert _together("Act now", [sentence]) == "Act now. " + sentence
