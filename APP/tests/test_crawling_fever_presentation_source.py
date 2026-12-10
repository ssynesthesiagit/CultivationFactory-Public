"""Keep the Court's presentation source after removing its obsolete selector."""

import json
from pathlib import Path


def test_court_presentation_keeps_its_bible_locator():
    root = Path(__file__).resolve().parents[1]
    mappings = json.loads((root / "combat/rules/option_text_sources.json").read_text())
    record = "tianxia.talent.disease.court_of_the_crawling_fever"
    assert set(mappings[record]) == {"rel_path", "heading"}
    assert mappings[record]["heading"] == "Court of the Crawling Fever *(Disease Domain)*"
    assert mappings[record]["rel_path"].split("/") == ["02_aspects_of_the_dao", "18_disease.md"]
    assert "crawling_fever_choice" not in mappings
