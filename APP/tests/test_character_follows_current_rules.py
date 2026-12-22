"""A finished character shows the rules installed now, not those of the day it was made."""
import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.api import create_app
from app.core import Settings, canonical_json
from contracts.canonical import canonical_record_hash
from product_bootstrap.service import ProductBootstrapService

PACK_ID = "tianxia.core.backgrounds.origins"
NEW_RULE = "This Insight was rewritten after the character was finished."


def test_finished_character_shows_a_rule_changed_later(tmp_path):
    settings = Settings.from_env(Path(__file__).resolve().parents[1], tmp_path / "userdata")
    ProductBootstrapService(settings).run()
    app = create_app(settings)
    project_id = app.state.character_builder.create_project(
        working_name="Current Rules", concept="A saber healer who cultivates poison",
        target_cl=1, power_band="standard", source_reference=None, creation_mode="detailed",
        generation_route="ai_bootstrap", ability_scores={}, selections={}, autogen_seed="QB-AAA111",
    )["project_id"]
    app.state.character_builder.commit_normal_first_cycle_catalog_choices(project_id)
    run = app.state.character_creation.start(
        project_id, execution_mode="STANDARD_API", idempotency_key="current-rules",
        controller_route="DETERMINISTIC_CREATIVE_CONTROLLER",
    )
    assert app.state.character_creation.finalize(run["run_id"])["status"] == "CLEAN_AND_FINALIZED"

    with TestClient(app) as client:
        def origin_rows():
            assert client.get(f"/api/tabletop/characters/{project_id}/sheet").status_code == 200
            sheet = app.state.combat._factory_installed_sheet(project_id)
            return sheet["selected_record_sections"]["background_origin"]

        insight = next(row for row in origin_rows() if row["record_id"].startswith("tianxia.origin_insight."))
        assert insight["full_description"] != NEW_RULE
        with app.state.db.transaction() as conn:
            row_id, text = conn.execute(
                "SELECT row_id,data_json FROM catalog_records WHERE pack_id=? AND record_id=?",
                (PACK_ID, insight["record_id"]),
            ).fetchone()
            record = json.loads(text)
            record["display_projection"]["full_description"] = NEW_RULE
            record["record_hash"] = canonical_record_hash(record)
            conn.execute("UPDATE catalog_records SET data_json=?,record_hash=? WHERE row_id=?",
                         (canonical_json(record), record["record_hash"], row_id))
            conn.execute("UPDATE content_packs SET pack_hash=? WHERE pack_id=?", ("a" * 64, PACK_ID))

        assert NEW_RULE in [row["full_description"] for row in origin_rows()]
