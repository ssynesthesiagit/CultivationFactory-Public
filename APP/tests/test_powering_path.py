"""Which pool pays (combat/paying.py): a Path feature is paid from its own Path's pool. For anything else a character of
several Paths picks the pool on the ability, and what was added to the ability is paid from it too."""

import json
from copy import deepcopy

import pytest

from combat import paying
from combat.factory_compiler import compile_character
from combat.gate5_service import FACTORY_ACTOR_PREFIX, CombatService
from combat.tabletop import ButtonStore, TabletopError
from combat.tabletop_service import TabletopService
from tests.h1_support import ROOT

ACTOR = "actor:factory.powering"


def _mechanic(mechanic_id: str, name: str, cost: int, path_id: str | None = None) -> dict:
    return {
        "mechanic_id": mechanic_id, "name": name, "activation": {"economy": "action"},
        "effects": [{"type": "damage", "dice": {"count": 1, "sides": 6}, "damage_types": ["force"]}],
        "riders": [], "range": {"kind": "feet", "feet": 30}, "area": None,
        "duration": {"kind": "instant"}, "cost": [[{"resource": "cp", "amount": cost}]],
        **({"path_id": path_id} if path_id else {}),
    }


AUTHORITY = {"mechanics": {
    "TAL_GENERIC": _mechanic("TAL_GENERIC", "Aspect Trick", 3),
    "PATH_FEAT": _mechanic("PATH_FEAT", "Path Trick", 2, path_id="tianxia.path.spirit_awakening"),
}}

# Qi (primary, 24) and Resonance (44): a Spirit + Qi character, the owner's test case
# (Lianhui of the Flowing Grave).
SHEET = {
    "identity": {"key_ability": "INT", "proficiency_bonus": 4, "cultivation_level": 10},
    "ability_scores_and_statistics": {
        "abilities": [{"ability": a, "score": 14, "modifier": 2} for a in ("STR", "DEX", "CON", "INT", "WIS", "CHA")],
        "primary_resource": {"name": "Qi", "maximum": 24, "definitions": [{"name": "Resonance", "max": 44}]},
        "armor_class": {"base_value": 14}, "hit_points": {"maximum": 60}, "speed": {"walking_ft": 30},
        "technique_save_dc": 15, "technique_attack_bonus": 7,
    },
    "aspects_and_talents": {"learned_talent_record_ids": ["TAL_GENERIC"]},
    "path_and_subpath": {"path_feature_record_ids": ["PATH_FEAT"]},
}


def _cost_resource(bundle: dict, display_name: str) -> str:
    row = next(r for r in bundle["action_catalog"] if r["display_name"] == display_name)
    return row["costs"][0][0]


def _id(bundle: dict, display_name: str) -> str:
    return next(row["source_definition_id"] for row in bundle["action_catalog"] if row["display_name"] == display_name)


def test_the_first_pool_pays_until_another_is_picked():
    plain = compile_character(SHEET, actor_id=ACTOR, typed_authority=AUTHORITY)
    assert _cost_resource(plain, "Aspect Trick") == "resource:core.qi"
    picked = compile_character(SHEET, actor_id=ACTOR, typed_authority=AUTHORITY, powering={_id(plain, "Aspect Trick"): "resonance"})
    assert _cost_resource(picked, "Aspect Trick") == "resource:core.resonance"


def test_a_path_feature_always_uses_its_own_path():
    plain = compile_character(SHEET, actor_id=ACTOR, typed_authority=AUTHORITY)
    assert _cost_resource(plain, "Path Trick") == "resource:core.resonance"
    bundle = compile_character(SHEET, actor_id=ACTOR, typed_authority=AUTHORITY, powering={_id(plain, "Path Trick"): "qi"})
    assert _cost_resource(bundle, "Path Trick") == "resource:core.resonance"


def test_a_forged_technique_follows_the_saved_choice():
    technique = {"technique_id": "tianxia.constructed.forged_technique.test_powering", "name": "Channeled Strike",
                "action_type": "action", "primary_aspect_effect": {"talent_id": "TAL_GENERIC", "talent_name": "Generic"}}
    sheet = {**SHEET, "forged_techniques": [technique]}
    plain = compile_character(sheet, actor_id=ACTOR, typed_authority=AUTHORITY)
    assert _cost_resource(plain, "Channeled Strike") == "resource:core.qi"  # no choice made: primary pool
    bundle = compile_character(sheet, actor_id=ACTOR, typed_authority=AUTHORITY, powering={_id(plain, "Channeled Strike"): "resonance"})
    assert _cost_resource(bundle, "Channeled Strike") == "resource:core.resonance"


DARKNESS = ["DARK_BASE_DARKNESS", "tianxia.talent.dark.eclipse_of_the_black_sun_midnight#midnight",
            "tianxia.talent.dark.creeping_lethargy_disorienting_darkness_darkness"]
NIGHT = {**SHEET, "aspects_and_talents": {"learned_talent_record_ids": DARKNESS}, "path_and_subpath": {}, "equipment": []}


def _darkness(rows) -> dict[str, list]:
    """{name: its price} of Darkness, which costs nothing, and of everything added to it that costs something."""
    return {row["display_name"]: [list(cost) for cost in row["costs"]] for row in rows if "DARK_BASE_DARKNESS" in row["source_definition_id"] and row["costs"]}


def test_what_is_added_to_a_free_ability_is_paid_from_the_pool_picked_for_it():
    plain = compile_character(NIGHT, actor_id=ACTOR)
    assert _darkness(plain["action_catalog"]) == {"Darkness + Midnight": [["resource:core.qi", 2]]}
    bundle = compile_character(NIGHT, actor_id=ACTOR, powering={_id(plain, "Darkness"): "resonance"})
    assert _darkness(bundle["action_catalog"]) == {"Darkness + Midnight": [["resource:core.resonance", 2]]}
    area = next(row for row in bundle["action_catalog"] if row["display_name"] == "Darkness")["parameters"]["typed"]["zone_spec"]["shapes"]
    assert {cost[0] for shape in area.values() for cost in shape.get("costs") or ()} == {"resource:core.resonance"}  # Creeping Lethargy


def test_a_pool_picked_during_a_fight_counts_at_once_and_after_a_reload(tmp_path):
    hero, foe = "0f6a2d9e-1b3c-4d5e-8f70-112233445566", "7c1e4b2a-9d8f-4e6a-b5c4-665544332211"
    for project_id, name in ((hero, "Hero"), (foe, "Foe")):
        sheet = deepcopy(NIGHT)
        sheet["identity"]["display_name"] = name
        sheet["aspects_and_talents"]["learned_talent_record_ids"].append("BEAUTY_BASE_TURN_THE_BLADE_ASIDE")
        (tmp_path / "character_sheets").mkdir(exist_ok=True)
        (tmp_path / "character_sheets" / f"{project_id}.json").write_text(json.dumps(sheet))
    service = CombatService(ROOT, tmp_path)
    actor_id = FACTORY_ACTOR_PREFIX + hero
    match_id = service.create_factory_match(project_ids=[hero], opponent_actor_ids=[FACTORY_ACTOR_PREFIX + foe],
                                            control_modes={actor_id: "MANUAL", FACTORY_ACTOR_PREFIX + foe: "MANUAL"}, match_seed="POOL")["match_id"]

    def price(owner, engine=None):
        engine = engine or service._load_session(match_id).engine
        return _darkness(row.model_dump() for row in engine.action_catalog.values() if row.owner_id == owner)

    table = TabletopService(service, tmp_path)
    table.state(match_id)
    button = next(row for row in table.sheet(hero)["buttons"] if row["label"] == "Darkness")
    assert button["paid_by"]["pool"] == "qi" and button["paid_by"]["pools"] == ["qi", "resonance"]
    guard = "reaction:typed.BEAUTY_BASE_TURN_THE_BLADE_ASIDE"
    table.save_powering(hero, {button["paid_by"]["key"]: "resonance", guard: "resonance"})
    assert price(actor_id) == {"Darkness + Midnight": [["resource:core.resonance", 2]]}
    service = CombatService(ROOT, tmp_path)
    assert price(actor_id) == {"Darkness + Midnight": [["resource:core.resonance", 2]]}
    assert next(row["costs"] for row in service._load_session(match_id).engine.typed_reaction_rows[actor_id] if (row.get("paid_by") or {}).get("key") == guard) == [
        {"resource_id": "resource:core.resonance", "amount": 1}]
    assert price(FACTORY_ACTOR_PREFIX + foe) == {"Darkness + Midnight": [["resource:core.qi", 2]]}

    # A fighter the computer plays pays from the next pool once the first cannot pay all of the ability.
    engine = service._load_session(match_id).engine
    for left, pool in ((3, "qi"), (1, "resonance")):
        engine.state.actors[FACTORY_ACTOR_PREFIX + foe].resources["resource:core.qi"] = left
        paying.refresh(engine, {}, {actor_id})
        assert price(FACTORY_ACTOR_PREFIX + foe, engine) == {"Darkness + Midnight": [[f"resource:core.{pool}", 2]]}


def test_button_store_round_trips_buttons_and_powering(tmp_path):
    store = ButtonStore(tmp_path)
    project_id = "aaaaaaaa"
    assert store.get(project_id) == {"schema": "TianxiaSheetButtons.v1", "buttons": [], "layout": {"hidden": [], "pinned": []},
                                     "powering": {}, "reactions": {"all": "ask"}}
    store.save(project_id, {"buttons": [], "layout": {"hidden": ["x"], "pinned": []}}, known_ids=set())
    saved = store.save_powering(project_id, {"action:a": "resonance"})
    assert store.save_powering(project_id, {"action:b": "qi"})["powering"] == {"action:a": "resonance", "action:b": "qi"}  # added to what was picked
    assert saved["powering"] == {"action:a": "resonance"} and saved["layout"]["hidden"] == ["x"]  # buttons/layout preserved
    kept = store.save(project_id, {"buttons": [], "layout": {"hidden": [], "pinned": []}}, known_ids=set())
    assert kept["powering"] == {"action:a": "resonance", "action:b": "qi"}  # saving buttons again keeps the powering choice
    # The reaction settings round-trip and survive the other saves too; nothing saved is Ask.
    mine = [{"id": "stamina_guard"}, {"id": "spines"}]
    plan = {"all": "auto", "each": {"spines": "off"}}
    assert store.save_reactions(project_id, plan, mine)["reactions"] == plan
    assert store.save(project_id, {"buttons": [], "layout": {"hidden": [], "pinned": []}}, known_ids=set())["reactions"] == plan
    with pytest.raises(TabletopError) as unknown:
        store.save_reactions(project_id, {**plan, "each": {"not_mine": "ask"}}, mine)
    assert unknown.value.code == "TABLETOP_REACTION_UNKNOWN"
