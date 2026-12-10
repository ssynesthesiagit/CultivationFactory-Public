"""Typing pass 2026-09-28, the Beastmastery sphere's rider-only abilities.

Distant Tamer ("Increase Beast Tamer range to 120 feet") had been typed by the structured pass, unreviewed, as an
addition of 120 ft, so the compiled Beast Tamer reached 30 + 120 = 150 ft. The printed value is the absolute 120 ft: a
reviewed +90 over Beast Tamer's own 30 ft."""

from combat.factory_compiler import compile_character
from tests.test_zones import SHEET

ME = "actor:factory.tamer"


def _bundle(talents):
    return compile_character({**SHEET, "equipment": [], "spheres_and_talents": {"sphere_record_ids": ["tianxia.sphere.beastmastery"],
                                                                              "learned_talent_record_ids": talents}}, actor_id=ME)


def _tamer(bundle):
    return next(row for row in bundle["action_catalog"] if row["display_name"] == "Beast Tamer")


def test_distant_tamer_raises_beast_tamer_to_120_feet():
    assert _tamer(_bundle(["TAL_BEASTMASTERY_BEAST_TAMER"]))["range_ft"] == 30
    assert _tamer(_bundle(["TAL_BEASTMASTERY_BEAST_TAMER", "TAL_BEASTMASTERY_DISTANT_TAMER"]))["range_ft"] == 120
