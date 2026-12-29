"""Campaign gains use one durable record, never the sealed package.

Synthetic installed characters and shipped public authority only.
No model servers, private fixtures, repository history, or browser process.
"""
import hashlib
import json
from pathlib import Path

import pytest

from canonical_catalog.service import CanonicalCatalogAuthorityService
from combat import immortal, table_advance as ta, table_growth as growth
from combat.factory_compiler import compile_character
from combat.gate5_service import CombatService
from combat.tabletop import TabletopError
from combat.tabletop_service import TabletopService

ROOT = Path(__file__).resolve().parents[1]
PID = "0badc0de-0000-4000-8000-000000000021"
OTHER = "0badc0de-0000-4000-8000-000000000022"
INSIGHT = "insight.expanded-dantian"
ART = {"name": "Shelter of the Azure Mountain", "idea": "What strikes the mountain strikes stone.", "job": "answer", "picture": "Blue stone rises.",
       "source": "tianxia.path.qi_cultivation.feature.qi_armor", "dao": "FORTIFICATION", "factors": ["temporary_hp_fortification"], "burdens": []}


def sheet(cl=15, path="qi_cultivation"):
    key, resource = {"qi_cultivation": ("INT", "Qi"), "body_refining": ("CON", "Stamina"),
                     "spirit_awakening": ("WIS", "Resonance")}[path]
    pb = 2 + (cl - 1) // 4
    return {
        "identity": {"display_name": "Campaign Student", "cultivation_level": cl, "proficiency_bonus": pb,
                     "path_ids": ["tianxia.path." + path], "path_id": "tianxia.path." + path,
                     "key_ability": key},
        "ability_scores_and_statistics": {
            "abilities": [{"ability": a, "score": 18 if a == key else 12, "modifier": 4 if a == key else 1}
                          for a in ta.ABILITIES],
            "armor_class": {"base_value": 15}, "hit_points": {"maximum": 100},
            "speed": {"walking_ft": 30}, "technique_save_dc": 8 + pb + 4, "technique_attack_bonus": pb + 4,
            "primary_resource": {"name": resource, "resource_id": f"resource:core.{resource.lower()}", "maximum": 30, "build_state_current": 30}},
        "aspects_and_talents": {"aspect_record_ids": []}, "path_and_subpath": {"path_feature_record_ids": [ART["source"]]},
        "selected_record_sections": {}, "advancement_history": {"levels": []}, "equipment": [],
    }


def install(root, pid=PID, source=None):
    path = root / "character_sheets" / f"{pid}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(source or sheet()))
    return path


def service(root):
    result = TabletopService(CombatService(ROOT, root), root)
    result.canonical_catalog = CanonicalCatalogAuthorityService(ROOT)
    return result


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_insight_round_trip_cold_service_sheet_combat_and_seal(tmp_path):
    package, other = install(tmp_path), install(tmp_path, OTHER)
    hashes = digest(package), digest(other)
    before = sheet()
    original_scores = ta.current_scores(before)
    s = service(tmp_path)
    result = s.add_insight(PID, INSIGHT, note="Master Lin's winter lessons")
    assert result["added"]["insights"][0]["note"] == "Master Lin's winter lessons"
    saved = s.buttons.get(PID)["advancement"]
    assert saved["insights"] and not saved["abilities"]
    cold = service(tmp_path)
    overlaid = cold.combat._factory_owner_sheet(PID)
    assert INSIGHT in overlaid["aspects_and_talents"]["cultivation_insight_record_ids"]
    assert ta.current_scores(overlaid) == original_scores  # non-level source, never the printed level-selection +1
    assert not overlaid["aspects_and_talents"]["cultivation_insight_occurrences"][0]["ability_change_applied"]
    pool = overlaid["ability_scores_and_statistics"]["primary_resource"]
    assert (pool["maximum"], pool["build_state_current"]) == (30 + 2 * 5, 30)  # 2 x PB more maximum Qi, no refill
    assert cold.combat._factory_owner_sheet(OTHER) == before
    bundle = compile_character(overlaid, actor_id="actor:campaign")
    assert INSIGHT in [row["id"] for row in bundle["diagnostics"]["insights"]]
    library = cold.sheet(PID)["library"]
    assert any(row["id"] == INSIGHT for group in library["groups"] for row in group.get("entries", []))
    removed = cold.remove_advancement(PID, "insight", "0")
    assert not removed["added"]["insights"]
    assert service(tmp_path).combat._factory_owner_sheet(PID) == before
    assert (digest(package), digest(other)) == hashes


def test_art_round_trip_cold_service_sheet_combat_and_seal(tmp_path):
    package, other = install(tmp_path), install(tmp_path, OTHER)
    hashes = digest(package), digest(other)
    s = service(tmp_path)
    shown = s.immortal_arts(PID, ART)["design"]
    assert not shown["why_not"] and not s.buttons.get(PID).get("advancement")  # looking is not a mutation
    added = s.keep_immortal_arts(PID, [ART])
    assert added["immortal"]["designs"][0]["name"] == ART["name"] and not added["added"]["abilities"]
    cold = service(tmp_path)
    applied = cold.combat._factory_owner_sheet(PID)
    assert applied["immortal_arts"] == [ART]
    assert any(row["feature_id"] == immortal.key_of(ART) for row in compile_character(applied, actor_id="actor:campaign")["typed_reactions"])
    entry = next(row for group in cold.sheet(PID)["library"]["groups"] if group["key"] == "arts" for row in group["entries"])
    assert entry["name"] == ART["name"] and ART["idea"] in entry["text"]
    assert cold.combat._factory_owner_sheet(OTHER) == sheet()
    cold.keep_immortal_arts(PID, [])
    assert service(tmp_path).combat._factory_owner_sheet(PID) == sheet()
    assert (digest(package), digest(other)) == hashes


def test_one_art_for_each_level_from_fifteen(tmp_path):
    """The Handbook's count: one Immortal Art at Cultivation Level 15, another with each level after it."""
    install(tmp_path, source=sheet(cl=14))
    with pytest.raises(TabletopError, match="15"):
        service(tmp_path).keep_immortal_arts(PID, [ART])
    install(tmp_path)
    s = service(tmp_path)
    s.keep_immortal_arts(PID, [ART])
    with pytest.raises(TabletopError, match="next level"):
        s.keep_immortal_arts(PID, [ART, {**ART, "name": "A second one"}])
    reworded = {**ART, "idea": "Said anew, with the same pieces."}
    s.keep_immortal_arts(PID, [reworded])
    assert service(tmp_path).combat._factory_owner_sheet(PID)["immortal_arts"] == [reworded]


def test_insight_minimum_prerequisites_uniqueness_and_repeat_limits(tmp_path):
    install(tmp_path, source=sheet(cl=1))
    s = service(tmp_path)
    with pytest.raises(TabletopError, match="level"):
        s.add_insight(PID, INSIGHT, note="From play")
    with pytest.raises(TabletopError, match="Needs"):
        s.add_insight(PID, "insight.alloy-sense-disciple", note="From play")
    with pytest.raises(TabletopError, match="catalog"):
        s.add_insight(PID, "insight.not-real", note="From play")
    install(tmp_path)
    s.add_insight(PID, INSIGHT, note="Mentor")
    s.add_insight(PID, INSIGHT, note="Tribulation")
    with pytest.raises(TabletopError, match="only 2"):
        s.add_insight(PID, INSIGHT, note="Third")


def test_insight_choice_records_owned_pool_and_refuses_unowned_pool(tmp_path):
    install(tmp_path)
    s = service(tmp_path)
    key = "insight.legacy-enhanced-meridians"
    s.add_insight(PID, key, note="Training the meridians")
    applied = service(tmp_path).combat._factory_owner_sheet(PID)
    occurrence = applied["aspects_and_talents"]["cultivation_insight_occurrences"][0]
    assert occurrence["parameters"] == {"resource_pool": "qi"}
    bundle = compile_character(applied, actor_id="actor:campaign")
    pool = next(row for row in bundle["actor_template"]["resources"] if row["resource_id"] == "resource:core.qi")
    assert pool["maximum"] == 40
    with pytest.raises(TabletopError, match="active Path resource"):
        s.add_insight(PID, key, note="Another lesson", choice="Stamina")
    multi = sheet()
    multi["ability_scores_and_statistics"]["primary_resource"]["definitions"] = [{"name": "Stamina", "max": 20}]
    record = next(row for row in s.canonical_catalog.list_insights()["records"] if row["canonical_insight_id"] == key)
    assert growth.insight_status(record, growth.standing(multi))["needs_choice"]
    assert growth.insight_status(record, growth.standing(multi), choice="Stamina")["parameters"] == {"resource_pool": "stamina"}


def test_builder_insight_uses_only_an_unambiguous_pool():
    built = sheet()
    key = "insight.legacy-enhanced-meridians"
    built["aspects_and_talents"]["cultivation_insight_occurrences"] = [{"record_id": key}]

    def maxima():
        rows = compile_character(built, actor_id="actor:campaign")["actor_template"]["resources"]
        return {row["resource_id"]: row["maximum"] for row in rows}

    assert maxima()["resource:core.qi"] == 40
    built["ability_scores_and_statistics"]["primary_resource"]["definitions"] = [{"name": "Stamina", "max": 20}]
    pools = maxima()
    assert (pools["resource:core.qi"], pools["resource:core.stamina"]) == (30, 20)


def test_nonrepeatable_insight_cannot_be_taken_twice():
    record = {"canonical_insight_id": "insight.synthetic-lesson", "selectable": True,
              "raw_source_record": {"minimum_cl": 1, "repeatable": "No"}, "prerequisites": []}
    original = sheet()
    assert growth.insight_status(record, growth.standing(original))["legal"]
    original["aspects_and_talents"]["cultivation_insight_record_ids"] = [record["canonical_insight_id"]]
    assert not growth.insight_status(record, growth.standing(original))["legal"]


def test_insight_accepts_either_path_or_score_and_names_the_missing_aspect(tmp_path):
    catalog = service(tmp_path).canonical_catalog.list_insights()["records"]
    record = next(row for row in catalog if row["canonical_insight_id"] == "insight.winter-tempered-body")
    hero = sheet()
    assert growth.insight_status(record, growth.standing(hero))["reasons"] == ["Needs Way of Ice.", "Needs Body Refining or Constitution 13."]
    hero["aspects_and_talents"]["aspect_record_ids"] = ["tianxia.aspect.ice"]
    constitution = next(row for row in hero["ability_scores_and_statistics"]["abilities"] if row["ability"] == "CON")
    constitution["score"] = 13
    assert growth.insight_status(record, growth.standing(hero))["legal"]
    constitution["score"] = 12
    hero["identity"]["path_ids"] = ["tianxia.path.body_refining"]
    assert growth.insight_status(record, growth.standing(hero))["legal"]

    by_name = {row["display_name"]: row for row in catalog}
    hero = sheet(path="body_refining")
    hero["aspects_and_talents"]["aspect_record_ids"] = ["tianxia.aspect.warleader", "tianxia.aspect.lightning"]
    scribe = by_name["Battlefield Scribe"]
    assert not growth.insight_status(scribe, growth.standing(hero))["legal"]
    hero["background_and_origin"] = {"origin_insight": {"selected_tool": "calligrapher's supplies"}}
    assert growth.insight_status(scribe, growth.standing(hero))["legal"]
    officer = by_name["Imperial Officer's Circulation"]
    assert growth.insight_status(officer, growth.standing(hero))["story"]
    hero["background_and_origin"]["origin_record_id"] = "tianxia.origin_insight.drill_instinct"
    assert not growth.insight_status(officer, growth.standing(hero))["story"]
    hero["background_and_origin"]["background_record_id"] = "tianxia.background.imperial_scholar"
    assert not growth.insight_status(by_name["Imperial Academy Graduate"], growth.standing(hero))["story"]
    install(tmp_path, source=hero)
    table = service(tmp_path)
    partner = next(row for row in table.advancement(PID)["insights"] if row["name"] == "Storm Partner")
    assert partner["legal"] and "Needs in the story: an allied Weather cultivator." in partner["text"]
    table.add_insight(PID, partner["id"], note="Allied with the rain caller")
    hero["aspects_and_talents"]["aspect_record_ids"].append("tianxia.aspect.weather")
    assert not growth.insight_status(by_name["Storm Partner"], growth.standing(hero))["story"]


def test_real_http_growth_and_factory_sheet(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from app.api import create_app
    from app.core import Settings

    package = install(tmp_path)
    original_hash = digest(package)
    app = create_app(Settings.from_env(ROOT, tmp_path))
    prefix = f"/api/tabletop/characters/{PID}/advancement"
    with TestClient(app) as client:
        headers = {"X-Foundry-Token": client.get("/api/session").json()["token"]}
        result = client.post(prefix + "/insight", headers=headers, json={"record_id": INSIGHT, "note": "Quest"})
        assert result.status_code == 200, result.text
        assert client.post(prefix + "/immortal-art", headers=headers, json={"design": ART}).json()["design"]["why_not"] == []
        result = client.post(prefix + "/immortal-art", headers=headers, json={"designs": [ART]})
        assert result.status_code == 200, result.text
        owner = app.state.combat._factory_owner_sheet(PID)
        assert INSIGHT in owner["aspects_and_talents"]["cultivation_insight_record_ids"]
        assert owner["immortal_arts"][0]["name"] == ART["name"]
        assert client.post(prefix + "/insight", headers=headers, json={"record_id": INSIGHT, "note": ""}).status_code == 422
    assert digest(package) == original_hash
