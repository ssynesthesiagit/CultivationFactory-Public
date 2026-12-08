"""Bible-derived feature text survives the table's actual level-up path."""
import json

import pytest

from tests.test_grow3_levelup import BODY, PID, QI, ROOT, choices, service


@pytest.mark.parametrize("path,parent,feature", [
    (BODY, "tianxia.subpath.body.flesh_crucible", "titan_s_frame"),
    (QI, "tianxia.subpath.qi.five_elements_cultivator", "fivefold_attunement"),
])
def test_subpath_rules_in_level_up_and_reopened_sheet(tmp_path, path, parent, feature):
    feature_id = f"{parent}.feature.{feature}"
    excerpts = json.loads(
        (ROOT / "non_sphere_authority/authority/subpath_index_excerpts.json").read_bytes()
    )
    expected = excerpts[feature_id]
    assert expected.startswith("#### CL3") and "\n" in expected

    table = service(tmp_path, path)
    table.level_up(PID, choices(table.advancement(PID)))
    view = table.advancement(PID)
    menu = view["level_up"]
    group = next(group for group in menu["subpaths"] if group["path_id"] == path)
    option = next(option for option in group["options"] if option["id"] == parent)
    assert next(row["text"] for row in option["feature_rows"] if row["id"] == feature_id) == expected
    plan = next(row for row in menu["subpath_progressions"][parent] if row["cl"] == 3)
    assert next(row["text"] for row in plan["features"] if row["id"] == feature_id) == expected
    selected = choices(view, 1)
    selected["subpaths"] = {path: parent}
    selected["feature_choices"] = {
        row["feature_id"]: row["options"][0]["id"] for row in option["build_choices"]
    }
    table.level_up(PID, selected)

    reopened = service(tmp_path, path).combat._factory_owner_sheet(PID)
    features = reopened["selected_record_sections"]["path_features"]
    assert next(row["full_description"] for row in features if row["record_id"] == feature_id) == expected
