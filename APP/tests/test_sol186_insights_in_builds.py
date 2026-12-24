"""SOL186: planning access, automatic choice, and retained Insight ownership."""


from catalog.coverage import Stage1CatalogCoverageService


def test_subpath_insights_are_plannable_without_granting_subpath_mechanics(catalog_environment):
    coverage = Stage1CatalogCoverageService(catalog_environment["db"]).build()
    subpaths = next(row for row in coverage["categories"] if row["slot_id"] == "subpath_choice")
    insights = next(row for row in coverage["categories"] if row["slot_id"] == "insight_priorities")
    targets = set(subpaths["intent_selectable_record_ids"])
    dependent = [row for row in insights["records"]
                 if row["prerequisite_coverage"]["missing_target_ids"]
                 and set(row["prerequisite_coverage"]["missing_target_ids"]) <= targets]
    assert dependent
    assert all(row["intent_selectable"] and not row["selectable"] for row in dependent)
    assert all(row["blocked_reasons"] and row["intent_limitations"] for row in dependent)
    # Narrative conditions and other unresolved authority remain closed.
    assert all(not row["intent_selectable"] for row in insights["records"]
               if set(row["prerequisite_coverage"]["missing_target_ids"]) - targets)
