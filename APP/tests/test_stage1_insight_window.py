"""SOL77/MMX43: bounded Insight windows preserve variety, reachability and replay."""
from pathlib import Path

from canonical_catalog import CanonicalCatalogAuthorityService
from stage1.insight_window import insight_windows

def test_preferred_linked_and_required_insights_keep_priority_and_repeat_required():
    records = [{"record_id": f"insight.{i:03}", "display_name": "Plain"} for i in range(100)]
    kwargs = dict(project={"project_id": "fixed", "user_locks": []}, effective_by_id={},
                  preferred={"insight.090": 0}, linked={"insight.080"}, required=["insight.090"],
                  limit=50, choice=lambda row: row)
    first = insight_windows(records, **kwargs).windows[0]
    assert [row["record_id"] for row in first[:2]] == ["insight.090", "insight.080"]
    assert insight_windows(records, **kwargs).windows[1][0]["record_id"] == "insight.090"


def test_lexical_concept_relevance_precedes_seeded_remainder():
    records = [{"record_id": str(i), "display_name": "Plain"} for i in range(60)]
    records[-1]["tags"] = ["thunder"]
    result = insight_windows(records, project={"project_id": "fixed", "user_locks": [{"field": "concept", "value": "thunder"}]},
                             effective_by_id={}, preferred={}, linked=set(), required=[],
                             limit=50, choice=lambda row: row).windows[0]
    assert result[0]["record_id"] == "59"


def test_stat_block_records_are_not_selectable_talents() -> None:
    service = CanonicalCatalogAuthorityService(Path(__file__).resolve().parents[1])
    data = service._load()
    assert not [row for row in data["talents"] if str(row["display_name"]).endswith(" Stat Block")]
    assert service.get_talent("tianxia.talent.death.corpse_servant_corpse_command")["display_name"] == "Corpse Servant"
    assert data["counts"]["canonical_talents"] == len(data["talents"])
