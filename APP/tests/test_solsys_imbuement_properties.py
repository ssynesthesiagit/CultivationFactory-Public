"""Imbuement property systems: live-data check.

Only the generated-authority check remains in APP. The table-driven property
tests (Fortify, Clarify, Sharpen, Temper and Suppress Temper through
Place/Fray Mandate buttons) moved unchanged to
reference/addons/tests/test_solsys_imbuement_properties.py with the stripped
imbuement_mandates add-on (STRIPALL, 2026-12-07) that generated their
``.mandate.imbue.*`` / ``.mandate.fray.*`` actions. No live engine code
generates those actions now (the add-on lives read-only in reference/), so
those tests are not live-suite tests until the Mandate family is rebuilt as
data in the engine; they stay in reference/ for that rebuild.
"""
import json
from pathlib import Path

IMB = "tianxia.talent.imbuement."


def test_completed_records_have_no_top_level_riders():
    authority = json.loads((Path(__file__).parents[1] / "authority/Tianxia_Typed_Mechanics_Authority_R1.json").read_text())
    for name in ("clarify_and_cloud", "fortify_and_expose", "sharpen_and_dull", "tempered_equipment"):
        record = authority["mechanics"][IMB + name]
        assert record["riders"] == []
        assert record["coverage"] == "FULL"
