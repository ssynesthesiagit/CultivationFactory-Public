"""SOL186: planning access, automatic choice, and retained Insight ownership."""

from copy import deepcopy
import json

import pytest

from catalog.coverage import Stage1CatalogCoverageService
from stage1.service import Stage1ClipboardService
from character_creation.creative_controller import seeded_picker
from character_creation.creative_controller.linear_menus import (
    _committed_present_ids, _relation_satisfied, build_insight_occurrence_menu,
)
from character_creation.creative_controller.linear_prompt import build_step_prompt
from character_creation.insight_build_policy import AUTOMATIC_INSIGHT_ADVICE
from tests import test_insights_are_chosen as fixtures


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


@pytest.mark.parametrize("cl, expected", [(17, 4)])
def test_automatic_milestones_use_real_catalogue_prerequisites(catalog_environment, cl, expected):
    db = catalog_environment["db"]
    coverage = Stage1CatalogCoverageService(db).build()
    category = next(row for row in coverage["categories"] if row["slot_id"] == "insight_priorities")
    allowed = set(category["intent_selectable_record_ids"])
    with db.connection() as conn:
        records = [json.loads(row[0]) for row in conn.execute(
            "SELECT data_json FROM catalog_records WHERE selected_authority=1"
        )]
    choices = {
        record["record_id"]: {
            **Stage1ClipboardService._choice(record),
            "stage2_authority": deepcopy(record["compatibility"]["factory"]["stage2_authority"]),
        }
        for record in records
        if record["record_id"] in allowed and record["content_type"] == "cultivation_insight"
        and record.get("compatibility", {}).get("factory", {}).get("stage2_authority")
    }
    request, envelope = fixtures._request(cl), fixtures._envelope(cl)
    envelope["choices_by_slot"]["insight_priorities"] = choices
    state = fixtures._starting_state(cl).with_identity("Test", "Test", "A saber healer who cultivates poison")

    def chooser(menu):
        # At the point of acquisition, use the real printed typed
        # prerequisites and causal state, not a stripped test row.
        if menu.step_kind == "insight_occurrence":
            present = _committed_present_ids(request, envelope, current[0], planning=False)
            for option in menu.options:
                if option.choice_ids and option.choice_ids[0] in choices:
                    assert all(_relation_satisfied(relation, present) is True
                               for relation in choices[option.choice_ids[0]]["prerequisites"])
        return seeded_picker.step_receipt("QB-AAA111", menu)["value"]["option_id"]

    current = [state]
    from character_creation.creative_controller.linear_walk import next_step, commit_option, ACTION_AUTOCOMMITTED, ACTION_COMPLETE
    for _ in range(80):
        if fixtures._levels_answered(current[0], cl):
            break
        step = next_step(request, envelope, current[0])
        assert step.action != ACTION_COMPLETE
        if step.action == ACTION_AUTOCOMMITTED:
            current[0] = step.committed
        else:
            current[0] = commit_option(step.menu, chooser(step.menu), current[0])
    # SOL200 policy: every level resolves once; an Insight is taken when its
    # +1 gives the next ability the same modifier as +2 and its printed
    # benefit is used. The real catalogue offers such Insights from CL4.
    state = current[0]
    occurrences = state.insight_occurrences
    assert len(fixtures._resolution_by_milestone(state)) == expected
    assert (len(occurrences) >= 1) == (cl >= 4), [row["insight_id"] for row in occurrences]
    assert all(row["insight_id"] in choices for row in occurrences)
    present = _committed_present_ids(request, envelope, state, planning=False)
    from character_creation.insight_build_policy import insight_use
    assert all(insight_use(choices[row["insight_id"]], present) for row in occurrences)


def test_guided_prompt_prefers_insights_but_both_printed_choices_remain():
    request, envelope = fixtures._request(5), fixtures._envelope(5)
    step, state = fixtures._step_for(request, envelope, fixtures._starting_state(5),
                                    f"asi_or_insight:{fixtures._milestone_id(4)}")
    prompt = build_step_prompt(request, envelope, state, step.menu)
    assert AUTOMATIC_INSIGHT_ADVICE in prompt
    assert {option.choice_ids for option in step.menu.options} == {
        ("ability_score_increase",), ("cultivation_insight",),
    }


def test_insight_menu_ranks_concept_fit_without_opening_an_ineligible_row():
    request, envelope = fixtures._request(5), deepcopy(fixtures._envelope(5))
    request.pop("request_sha256", None)  # independent concept, not a cached frozen request
    rows = envelope["choices_by_slot"]["insight_priorities"]
    state = fixtures._starting_state(5).with_identity("Test", "Test", "A poison healer")
    eligible = next(iter(rows))
    rows[eligible]["name"] = "Poison Healer"
    rows[eligible]["prerequisites"] = []
    menu = build_insight_occurrence_menu(request, envelope, state,
                                        milestone_id=fixtures._milestone_id(4))
    assert menu.options[0].choice_ids == (eligible,)
    rows[eligible]["prerequisites"] = [{"kind": "subpath", "operator": "requires", "target_id": "missing.subpath"}]
    menu = build_insight_occurrence_menu(request, envelope, state,
                                        milestone_id=fixtures._milestone_id(4))
    assert all(eligible not in option.choice_ids for option in menu.options)
