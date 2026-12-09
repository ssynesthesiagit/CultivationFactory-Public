"""Read the Vessel's native creature admission; whole-row delivery stays open.

The strict expected failure records the missing native check/choice path. It is
not automation credit: implementing that path must remove the marker and add
the rest of the whole-clause tests, including private GM-authored facts.
"""
import hashlib
import json

from combat.factory_compiler import compile_character
from tests.h1_support import ROOT, sheet
from tests.h48_table_support import OWNER, FOE

SOURCE = "IMBUEMENT_BASE_READ_THE_VESSEL"


def test_source_and_automatic_sphere_grant():
    text = json.loads((ROOT / "authority/typed_mechanics/rules_text.json").read_text())[SOURCE]
    assert hashlib.sha256(text.encode()).hexdigest() == "32b73ca0eaaff2f3ad27b1a1129ab2fc3cb351784ff1b70cdafc0808b433037e"
    document = sheet([SOURCE])
    document["spheres_and_talents"]["learned_talent_record_ids"] = []
    bundle = compile_character(document, actor_id=OWNER)
    reads = [a for a in bundle["action_catalog"]
             if a["parameters"].get("typed", {}).get("source") == SOURCE]
    assert len(reads) == 1
    assert reads[0]["target_kind"] == "ANY_CREATURE"
    assert reads[0]["economy"] == "ACTION"
    assert reads[0]["range_ft"] == 30
    assert reads[0]["costs"] == []
    assert not any(a["parameters"].get("typed", {}).get("source") == SOURCE
                   for a in compile_character(sheet([]), actor_id=FOE)["action_catalog"])


