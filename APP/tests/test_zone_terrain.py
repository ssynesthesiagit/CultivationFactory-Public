"""Typed terrain zones: the reviewed area is the only carrier of an area's terrain."""

from pathlib import Path
from types import SimpleNamespace
import copy
import json

import pytest

from combat import factory_compiler as c
from combat.factory_compiler import _zone_spec, compile_character
from combat.gate2_runtime_models import ActionDefinition
from tests.auto_worker1_support import LEFT, RIGHT, act, fight, reload, settle


# --- Typed terrain (from the deleted test_r11_zone_sources.py) --------------------------------
# On 2026-11-14 zone names came from prose: scrambled Lava Burst lost Molten Terrain and a
# field merely mentioning terrain acquired it. The reviewed area is now the only carrier, and
# a row that only moves or repeats saves inside an existing area lays no second one.

TERRAIN_AUTHORITY = json.loads((Path(__file__).resolve().parents[1] / "authority/Tianxia_Typed_Mechanics_Authority_R1.json").read_text())
TERRAIN_CREATES = {
    "ASH_BASE_ASHFALL": ["ash terrain"],
    "tianxia.talent.ash.court_of_the_last_ember": ["ash terrain"],
    "tianxia.talent.ash.heaven_cremating_ashstorm": ["ash terrain"],
    "tianxia.talent.ash.world_after_the_fire": ["ash terrain"],
    "FIRE_BASE_CONFLAGRATION": ["fire terrain"],
    "tianxia.talent.beauty.world_adorning_gesture": ["adorned terrain"],
    "TAL_MAGMA_BLACKGLASS_RIVER": ["molten terrain"],
    "TAL_MAGMA_CINDERGLASS_SHARDS": ["obsidian terrain"],
    "TAL_MAGMA_LAVA_BURST": ["molten terrain"],
    "TAL_MAGMA_LAVA_FLOW": ["molten terrain"],
    "TAL_MAGMA_OBSIDIAN_RAIN": ["obsidian terrain"],
    "TAL_MAGMA_VOLCANIC_ERUPTION": ["molten terrain"],
    "TAL_MAGMA_WORLD_BREAKING_ERUPTION": ["molten terrain"],
    "SAND_BASE_GATHER_SAND": ["shallow sand terrain"],
    "TAL_SAND_DEVOURING_DUNE_MOUTH": ["deep sand terrain"],
    "TAL_SAND_GLASS_DESERT_JUDGMENT": ["glass terrain"],
    "TAL_SAND_QUICKSAND_GATE": ["deep sand terrain"],
    "TAL_SAND_THOUSAND_MILE_SANDSTORM_BODY": ["storming sand terrain"],
}
TERRAIN_OPTIONS = {
    ("FIRE_BASE_IGNITE", "Fire Terrain Square"): ["fire terrain"],
    ("TAL_SAND_THE_MOUNTAIN_REMEMBERS_IT_IS_DUST", "Bury the Line"): ["deep sand terrain", "storming sand terrain"],
    ("TAL_SAND_THE_MOUNTAIN_REMEMBERS_IT_IS_DUST", "Claim the Desert"): ["sand terrain"],
}
TERRAIN_MENTIONS = {
    "TAL_GLASS_GLASS_DOMAIN_COURT_OF_VISIBLE_FAULTS", "TAL_GLASS_THOUSAND_PANE_PALACE",
    "TAL_MAGMA_SHAPE_THE_CRUST", "TAL_MAGMA_COURT_OF_THE_LIVING_VOLCANO",
    "TAL_MAGMA_FURNACE_STEP", "TAL_MAGMA_MAGMA_PRISON", "TAL_MAGMA_MANTLE_DRAGON_EMERGES",
    "TAL_SAND_COURT_OF_TEN_THOUSAND_DUNES", "TAL_SAND_DUNE_SEA_ADVANCE", "TAL_SAND_DUNE_SLIDE",
    "TAL_SAND_SAND_CLONE_DECOY", "TAL_SAND_SAND_DRAG", "TAL_SAND_SAND_NEEDLE_VOLLEY",
    "TAL_SAND_SAND_SOVEREIGN_INCARNATION", "tianxia.talent.ash.ash_clone",
    "tianxia.talent.fire.first_spark_that_burned_the_sky", "tianxia.talent.fire.phoenix_step",
    "tianxia.talent.fire.sun_devouring_firestorm", "tianxia.talent.magma.sea_of_molten_heaven",
}


def _compile_terrain_zones(monkeypatch, ids):
    result = []
    original = c._zone_spec

    def capture(row, mechanic, sphere_names):
        zone = original(row, mechanic, sphere_names)
        typed = row.parameters.get("typed") or {}
        result.append((mechanic["mechanic_id"], typed.get("option_label") or row.display_name, zone["terrain"] if zone else None))
        return zone

    monkeypatch.setattr(c, "_zone_spec", capture)
    for mid in sorted(ids):
        m = TERRAIN_AUTHORITY["mechanics"][mid]
        sphere = m["sphere_id"]
        sheet = {
            "identity": {"proficiency_bonus": 6, "cultivation_level": 20, "path": "Qi Cultivation", "key_ability": "CON"},
            "ability_scores_and_statistics": {
                "abilities": [{"ability": x, "score": 14, "modifier": 2} for x in ("STR", "DEX", "CON", "INT", "WIS", "CHA")],
                "primary_resource": {"name": "Qi", "maximum": 100}, "armor_class": {"base_value": 14},
                "hit_points": {"maximum": 100}, "speed": {"walking_ft": 30},
                "technique_save_dc": 16, "technique_attack_bonus": 8,
            },
            "spheres_and_talents": {
                "sphere_record_ids": [sphere], "learned_talent_record_ids": [mid],
                "automatic_sphere_component_record_ids": [k for k, v in TERRAIN_AUTHORITY["mechanics"].items()
                    if v.get("sphere_id") == sphere and v.get("kind") == "base_ability"],
            },
        }
        compile_character(sheet, actor_id="actor:terrain-test")
    return [row for row in result if row[0] in ids]


def _catalog_terrain(monkeypatch, prose):
    if prose == "scrambled":
        monkeypatch.setattr(c, "_texts", lambda *args, **kwargs: "scrambled")
    ids = set(TERRAIN_CREATES) | TERRAIN_MENTIONS | {key[0] for key in TERRAIN_OPTIONS}
    rows = _compile_terrain_zones(monkeypatch, ids)
    assert ids <= {mid for mid, _, _ in rows}
    assert set(TERRAIN_OPTIONS) <= {(mid, option) for mid, option, _ in rows}
    mismatches = [(mid, option, names, TERRAIN_OPTIONS.get((mid, option), TERRAIN_CREATES.get(mid, [])))
                  for mid, option, names in rows
                  if (names or []) != TERRAIN_OPTIONS.get((mid, option), TERRAIN_CREATES.get(mid, []))]
    assert not mismatches


def _lava_burst_survives_scrambled_text(monkeypatch):
    monkeypatch.setattr(c, "_texts", lambda *args, **kwargs: "scrambled")
    rows = _compile_terrain_zones(monkeypatch, {"TAL_MAGMA_LAVA_BURST"})
    assert rows and all(names == ["molten terrain"] for _, _, names in rows)
    ignite = _compile_terrain_zones(monkeypatch, {"FIRE_BASE_IGNITE"})
    assert any(option == "Fire Terrain Square" and names == ["fire terrain"] for _, option, names in ignite)


def _only_mentioned_terrain_is_not_created(monkeypatch):
    rows = _compile_terrain_zones(monkeypatch, {"TAL_MAGMA_COURT_OF_THE_LIVING_VOLCANO"})
    assert rows and all(not names for _, _, names in rows)


TERRAIN_MECHANIC = {"name": "Example zone", "mechanic_id": "test:terrain-live"}


def _synthetic_zone_row(effects, *, area=None):
    return ActionDefinition.model_validate({
        "source_definition_id": "action:test.terrain-live",
        "display_name": "Test technique",
        "owner_id": "actor:test.terrain-live",
        "economy": "ACTION",
        "resolution_kind": "TYPED",
        "target_kind": "ANY_CREATURE",
        "parameters": {"typed": {
            "effects": effects,
            "area": area,
            "duration": {"kind": "minutes", "amount": 1},
            "numbers": {"cl": 5, "pb": 2},
        }},
    })


def _nested_zone_keeps_its_own_area():
    zone_effect = {"type": "zone", "duration": "one_minute",
                   "area": {"shape": "sphere", "size_ft": 20, "terrain": ["fire terrain"]}}
    row = _synthetic_zone_row([{"type": "attack", "on_hit": [zone_effect]}],
                              area={"shape": "sphere", "size_ft": 60})
    before = copy.deepcopy(row.model_dump())
    spec = _zone_spec(row, TERRAIN_MECHANIC, {})
    assert spec["size_ft"] == 20
    assert spec["terrain"] == ["fire terrain"]
    assert row.model_dump() == before


def _operates_on_an_existing_zone(effect):
    row = _synthetic_zone_row([effect], area={"shape": "sphere", "size_ft": 10, "terrain": ["fire terrain"]})
    assert _zone_spec(row, TERRAIN_MECHANIC, {}) is None


def _burning(actor):
    return [c for c in actor.conditions.values() if c.condition_id == "condition:typed.burning"]


def _ignite_square_on_the_table(tmp_path):
    combat, table, mid = fight(tmp_path, ["FIRE_BASE_IGNITE"], spheres=["tianxia.sphere.fire"], left_attack_bonus=100)
    settle(lambda answers: act(table, mid, "FIRE_BASE_IGNITE#opt1", answers, target_id=RIGHT))
    engine = reload(combat, mid)
    assert _burning(engine.state.actors[RIGHT])
    (zone,) = engine.state.zones.values()
    assert zone.trigger_profile["terrain"] == ["fire terrain"]
    assert any(t["name"] == "Fire Terrain" and t["who"] == "hostile" for t in zone.trigger_profile["triggers"])
    (attack,) = [e for e in engine.events if e.event_type == "ATTACK_ROLLED"]
    (placed,) = [e for e in engine.events if e.event_type == "ZONE_CREATED"]
    assert placed.sequence > attack.sequence


def _eruption_strike_patch(tmp_path):
    mechanic = TERRAIN_AUTHORITY["mechanics"]["TAL_MAGMA_ERUPTION_STRIKE"]
    options = mechanic["modifier"]["options"]
    patch = next(option for option in options if option["label"] == "Molten Terrain Patch")
    typed = {"effects": patch["effects"], "area": None, "duration": {"kind": "minutes", "amount": 1},
             "numbers": {"cl": 20, "pb": 6}, "option_label": patch["label"]}
    row = SimpleNamespace(parameters={"typed": typed}, display_name=mechanic["name"],
                          source_definition_id=mechanic["mechanic_id"], target_kind="ANY_CREATURE", radius_ft=None)
    zone = c._zone_spec(row, mechanic, TERRAIN_AUTHORITY["sphere_names"])
    assert zone["terrain"] == ["molten terrain"]
    assert zone["size_ft"] == 10

    # Use the parent attack's hit-time loadout, not the legacy explicit variant:
    # the former has no action zone_spec to hide a lost modifier profile.
    glob = "TAL_MAGMA_MAGMA_GLOB#opt2"
    combat, table, mid = fight(tmp_path, [mechanic["mechanic_id"], "TAL_MAGMA_MAGMA_GLOB"],
                               spheres=[mechanic["sphere_id"]], left_attack_bonus=100)
    engine = combat._load_session(mid).engine
    (toggle,) = [a.source_definition_id for a in engine.action_catalog.values()
                 if (setting := a.parameters.get("attack_modifier_setting"))
                 and setting["family"].endswith("." + glob) and setting["field"] == "on"]
    state = table.state(mid)
    menu = state["menu"]
    (candidate,) = [c for c in engine.legal_candidates() if c.source_definition_id == toggle]
    assert table.act(mid, candidate.candidate_id, menu["decision_id"], menu["state_version"],
                     state["last_sequence"], [])["status"] == "COMMITTED"

    def pick(prompt):
        options = prompt["choice"]["options"]
        if prompt["context"]["reaction_source_id"] == "choice:needle.magma_glob_expression":
            return ["Push 5 Feet"]
        return [next((o["id"] for o in options if o["label"].startswith("Molten Terrain Patch")), options[0]["id"])]

    settle(lambda answers: act(table, mid, glob, answers, target_id=RIGHT), pick)
    engine = reload(combat, mid)
    (patch_zone,) = [z for z in engine.state.zones.values() if z.owner_id == LEFT]
    assert patch_zone.trigger_profile["terrain"] == ["molten terrain"]
    assert patch_zone.trigger_profile["size_ft"] == 10


def _mountain_option(tmp_path, option, target, terrain):
    mechanic = TERRAIN_AUTHORITY["mechanics"]["TAL_SAND_THE_MOUNTAIN_REMEMBERS_IT_IS_DUST"]
    combat, table, mid = fight(tmp_path, [mechanic["mechanic_id"]], cl=20, spheres=[mechanic["sphere_id"]])
    source = f"{mechanic['mechanic_id']}#opt{option}"
    settle(lambda answers: act(table, mid, source, answers, target_id=target))
    engine = reload(combat, mid)
    (zone,) = [z for z in engine.state.zones.values() if z.owner_id == LEFT]
    assert zone.trigger_profile["terrain"] == terrain


@pytest.mark.parametrize("case", [
    pytest.param(lambda monkeypatch, tmp_path: _catalog_terrain(monkeypatch, "printed"), id="catalog printed"),
    pytest.param(lambda monkeypatch, tmp_path: _catalog_terrain(monkeypatch, "scrambled"), id="catalog scrambled"),
    pytest.param(lambda monkeypatch, tmp_path: _lava_burst_survives_scrambled_text(monkeypatch), id="lava burst scrambled"),
    pytest.param(lambda monkeypatch, tmp_path: _only_mentioned_terrain_is_not_created(monkeypatch), id="only mentioned"),
    pytest.param(lambda monkeypatch, tmp_path: _nested_zone_keeps_its_own_area(), id="nested zone keeps its area"),
    pytest.param(lambda monkeypatch, tmp_path: _operates_on_an_existing_zone(
        {"type": "move_zone", "zone_name": "Example zone", "max_ft": 10}), id="move zone compiles none"),
    pytest.param(lambda monkeypatch, tmp_path: _operates_on_an_existing_zone(
        {"type": "save", "zone_of": "test:terrain-live.source", "ability": "dex"}), id="zone_of compiles none"),
    pytest.param(lambda monkeypatch, tmp_path: _ignite_square_on_the_table(tmp_path), id="ignite square on the table"),
    pytest.param(lambda monkeypatch, tmp_path: _eruption_strike_patch(tmp_path), id="eruption strike patch"),
    pytest.param(lambda monkeypatch, tmp_path: _mountain_option(tmp_path, 1, RIGHT, ["deep sand terrain", "storming sand terrain"]),
                 id="mountain Bury the Line"),
    pytest.param(lambda monkeypatch, tmp_path: _mountain_option(tmp_path, 3, None, ["sand terrain"]),
                 id="mountain Claim the Desert"),
])
def test_terrain_cases(case, monkeypatch, tmp_path):
    case(monkeypatch, tmp_path)
