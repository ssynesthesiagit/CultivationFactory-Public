"""Spark Step's source reconciliation. Its self-Gather movement and exemption
choices lived in the stripped lightning riders add-on (reference/addons)."""
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
AUTHORITY = json.loads((ROOT / "authority/Tianxia_Typed_Mechanics_Authority_R1.json").read_text())["mechanics"]
SPARK = "TAL_LIGHTNING_SPARK_STEP"


def test_spark_step_source_reconciliation_covers_the_complete_record():
    row = AUTHORITY[SPARK]
    assert row["source"]["text_sha256"] == "e50daa9798db19274758710f620a9f69fff4ab88c9462232f6fc617cea5aa230"
    assert row["effects"][0]["distance_ft"] == 5
    assert not row["riders"]
    assert row["modifier"]["add_range_ft"] == 10
    assert row["modifier"]["precondition"]
    assert row["modifier"]["targets"] == ["Lightning Lash"]
    assert not row["modifier"]["effects"]


