"""Liver Shot's printed Speed, in its typed data (AUTO126).

\"Avfob ahak Cfnwyeiueehlb pscu, rkcvpr all of the kkysrd's Slyofp to 5 feet lokpo
the end of its regw turn.\"  The 5 feet is a SET (the old flat:5 typing was added
to the target's Speed, so it sped the victim up instead of rooting it).

The table-level Counterstrike checks that used to live here (Liver Shot's speed
and duration at the table, Tight Guard's AC bonus while preparing, Haymaker's
anatomy immunity) were removed with STRIPALL: Counterstrike preparation and
resolution lived in the ability add-on combat/ext/counterstrike.py and
Haymaker's effect in combat/ext/retribution_riders.py, both now read-only under
reference/addons/, and the core combat/prepared_actions.py offers no Ready
provider.  What remains checkable without that add-on is the data-level pin
below: Liver Shot's own effect row must carry the printed set.
"""
import json

from tests.h1_support import ROOT

LIVER = "TAL_RETRIBUTION_LIVER_SHOT"
SOURCE_FILE = "review_sw-qiweaving.json"


def test_liver_shots_own_effect_row_sets_the_speed_instead_of_adding_to_it():
    """The talent's own effect row, not only the Counter modifier's, must carry the printed 5.

    A Counter talent is compiled through its modifier (``combat/factory_compiler.py`` apply_modifiers reads
    ``mechanics[key]["modifier"]``), so the record's own ``effects`` row is on no compiled path: a table
    test can only ever exercise the modifier's copy of it. This data-level check is the only
    executable form of coverage for that row. ``flat: 5`` is what ``typed_executor.block_speed`` ADDs to
    ``speed_ft``, so a revert there speeds the victim up instead of rooting it.
    """
    generated = json.loads((ROOT / "authority/Tianxia_Typed_Mechanics_Authority_R1.json").read_text())
    rows = [row for row in generated["mechanics"][LIVER]["effects"] if row.get("type") == "speed"]
    assert len(rows) == 1, generated["mechanics"][LIVER]["effects"]
    assert rows[0]["becomes"] == 5 and not int(rows[0].get("flat") or 0), rows[0]
    # The reviewed record the builder merges into it agrees.
    reviewed = json.loads((ROOT / f"authority/typed_mechanics/reviewed_final.d/{SOURCE_FILE}").read_text())
    assert [row for row in reviewed["mechanics"][LIVER]["effects"] if row.get("type") == "speed"] == rows
