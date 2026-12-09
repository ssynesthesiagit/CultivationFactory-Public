"""Area source metadata survives real table commits, reloads and replays.

This is the provenance prerequisite for Drown the Flame, not a suppression test.
"""

import copy
import json
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from combat import factory_compiler as c
from combat import placement_menu, zone_sources, zones
from combat.factory_compiler import _zone_spec, compile_character
from combat.gate2_runtime_models import ActionDefinition, Position
from combat.gate4_adapters import ManualControllerAdapter
from combat.gate5_service import CombatService, FACTORY_ACTOR_PREFIX
from combat.tabletop_service import TabletopService
from tests.auto_worker1_support import LEFT, RIGHT, act, fight, reload, settle
from tests.h1_support import ROOT, sheet as h1_sheet
from tests.worker2_support import ALLY, FOE, OWNER
from tests.worker2_support import fixture as worker2_fight
from tests.worker2_support import reload as worker2_reload
from tests.worker2_support import settle as worker2_settle

FIRE = "FIRE_BASE_CONFLAGRATION"


@pytest.mark.parametrize("auto_turn", [False, True])
@pytest.mark.parametrize("legacy", [False, True])
def test_area_source_snapshot_table_commit_reload(tmp_path, auto_turn, legacy):
    owners = [FACTORY_ACTOR_PREFIX + name for name in ("r11-fire-a", "r11-fire-b")]
    documents = [h1_sheet([], cl=cl, dc=dc) for cl, dc in ((5, 17), (20, 33))]
    for aid, document in zip(owners, documents):
        stats = document["ability_scores_and_statistics"]
        stats["hit_points"] = {"maximum": 10000}
        stats["abilities"] = [{**row, "modifier": 1000} if row["ability"] == "CON" else dict(row)
                              for row in stats["abilities"]]
        document["path_and_subpath"] = {"path_feature_record_ids": []}
        document["spheres_and_talents"] = {"sphere_record_ids": ["tianxia.sphere.fire"],
                                           "learned_talent_record_ids": [FIRE]}
        folder = tmp_path / "portable_characters" / aid.removeprefix(FACTORY_ACTOR_PREFIX)
        folder.mkdir(parents=True)
        with zipfile.ZipFile(folder / "current.zip", "w") as archive:
            archive.writestr("Tianxia_Owner_Character_Sheet_v1.json", json.dumps(document))
    bundles = [compile_character(doc, actor_id=aid) for aid, doc in zip(owners, documents)]
    if legacy:
        # Model a sealed pre-contract bundle; loading must not retrofit its areas.
        for bundle in bundles:
            for action in bundle["action_catalog"]:
                spec = action.get("parameters", {}).get("typed", {}).get("zone_spec")
                if spec is not None:
                    spec.pop("source_profile", None)
    combat = CombatService(ROOT, tmp_path)
    table = TabletopService(combat, tmp_path)
    mid = combat._finish_factory_match(bundles, owners,
        {owners[0]: "team:factory", owners[1]: "team:opponents"},
        {owners[0]: {"x": 3, "y": 6}, owners[1]: {"x": 13, "y": 8}},
        combat.factory_arenas(include_retired=True)["battlefield:factory_pillar_arena"], [owners[0]], [owners[1]],
        control_modes={aid: "MANUAL" for aid in owners},
        match_seed="R11-AREA-SOURCES", display_name="Independent fire source snapshots",
        maximum_rounds=20)["match_id"]
    original = combat.controller
    selected = None

    class SelectedController:
        def choose_primary_action(self, context):
            # Advance turns automatically; the stock strategy is not claimed to
            # choose duplicate Conflagrations (it prunes such cell targets).
            candidate = next(c for c in context.legal_candidates
                             if c.source_definition_id == selected.source_definition_id and c.kind == selected.kind)
            return ManualControllerAdapter(lambda _: (candidate.candidate_id, ())).choose_primary_action(context)

        def __getattr__(self, name):
            return getattr(original, name)

    if auto_turn:
        combat.controller = SelectedController()

    def take(candidate):
        nonlocal selected
        automate = auto_turn and candidate.kind.value == "END_TURN"
        combat.set_controller_mode(mid, actor_id=candidate.actor_id,
                                   controller_mode="LOCAL_AUTO" if automate else "MANUAL")
        candidate = next(c for c in combat._load_session(mid).engine.legal_candidates()
                         if c.source_definition_id == candidate.source_definition_id
                         and c.kind == candidate.kind and c.destination == candidate.destination)
        selected = candidate
        menu = table.state(mid)["menu"]
        result = (table.auto_step(mid, 0) if automate else
                  table.act(mid, selected.candidate_id, menu["decision_id"], menu["state_version"], 0))
        assert result["status"] == "COMMITTED", result
        session = CombatService(ROOT, tmp_path)._load_session(mid)
        assert session.verify()["status"] == "PASS"
        assert session.mechanical.replay()["status"] == "PASS"
        return session

    def end_turn():
        return take(next(c for c in combat._load_session(mid).engine.legal_candidates() if c.kind.value == "END_TURN"))

    snapshots = {}
    for owner, cl, dc in zip(owners, (5, 20), (17, 33)):
        while table.state(mid)["menu"]["actor_id"] != owner:
            end_turn()
        for cast in range(2):
            engine = combat._load_session(mid).engine
            candidates = [c for c in engine.legal_candidates()
                if c.source_definition_id in engine.action_catalog
                and engine.action_catalog[c.source_definition_id].parameters.get("typed", {}).get("source") == FIRE
                and c.destination is not None]
            assert candidates
            # Keep concentration-copy provenance independent of damage/save luck.
            candidate = max(candidates, key=lambda c: min(engine.grid.distance_ft(c.destination, a.position)
                                                         for a in engine.state.actors.values()))
            session = take(candidate)
            own = [z for z in zones.typed_zones(session.engine) if z.owner_id == owner]
            assert len(own) == cast + 1
            for zone in own:
                profile = zone.trigger_profile.get("source_profile")
                if legacy:
                    assert profile is None
                else:
                    assert profile is not None, "persistent areas need sealed authoritative source metadata"
                    assert profile["mechanic_id"] == FIRE
                    assert profile["sphere_id"] == "tianxia.sphere.fire"
                    assert profile["source_tags"] == ["Fire"]
                    assert profile["source_cl"] == cl and profile["save_dc"] == dc
                    assert profile["duration_kind"] == "minutes" and profile["concentration"] == 1
                    assert len(profile["text_sha256"]) == 64
                    assert profile == zone.trigger_profile["source_profile"]
                if zone.zone_id in snapshots:
                    assert profile == snapshots[zone.zone_id]
                snapshots[zone.zone_id] = copy.deepcopy(profile)
            end_turn()
            if cast == 0:
                end_turn()
    # All four exact source instances survive later commits and fresh services.
    session = CombatService(ROOT, tmp_path)._load_session(mid)
    assert len(zones.typed_zones(session.engine)) == 4
    for zone in zones.typed_zones(session.engine):
        assert zone.trigger_profile.get("source_profile") == snapshots[zone.zone_id]


def test_explicit_tags_do_not_come_from_fire_damage_sphere_or_visuals():
    typed = {"source": "test:area", "sphere": "test:sphere", "numbers": {"cl": 7, "save_dc": 21},
             "duration": {"kind": "minutes"}, "effects": [
                 {"type": "damage", "damage_types": ["fire"]}, {"type": "zone"}]}
    mechanic = {"source": {"text_sha256": "sealed"}, "sphere_id": "test:sphere"}
    profile = zone_sources.compile_profile(typed, mechanic, typed["duration"])
    assert profile["source_tags"] == []
    typed["sphere"] = "tianxia.sphere.fire"
    assert zone_sources.compile_profile(typed, mechanic, typed["duration"])["source_tags"] == []
    zone = SimpleNamespace(trigger_profile={"source_profile": profile, "visual": {"material": "fire"}})
    assert zone_sources.of(zone)["source_tags"] == []
    returned = zone_sources.of(zone)
    returned["source_tags"].append("Fire")
    assert zone_sources.of(zone)["source_tags"] == []
    zone.trigger_profile.pop("source_profile")
    assert zone_sources.of(zone) is None


def test_selected_option_tags_and_numbers_are_sealed_independently():
    typed = {"source": "test:menu", "option_label": "selected", "numbers": {"cl": 8, "save_dc": 22},
             "duration": {"kind": "instant"}, "effects": [{"type": "zone", "source_tags": ["Water", "Water"]}]}
    mechanic = {"effects": [{"type": "zone", "source_tags": ["Fire"]}]}
    profile = zone_sources.compile_profile(typed, mechanic, {"kind": "rounds"})
    assert profile["source_tags"] == ["Water"]
    assert profile["activation_duration_kind"] == "instant" and profile["duration_kind"] == "rounds"
    typed["numbers"].update(cl=20, save_dc=99)
    typed["effects"][0]["source_tags"].append("Fire")
    assert profile["source_tags"] == ["Water"]
    assert profile["source_cl"] == 8 and profile["save_dc"] == 22
    actual = zone_sources.capture(profile, typed["numbers"])
    assert actual["source_cl"] == 20 and actual["save_dc"] == 99
    assert actual["source_tags"] == ["Water"]
    assert profile["source_cl"] == 8
    assert zone_sources.capture(None, typed["numbers"]) is None


def test_instantaneous_fireball_never_compiles_a_persistent_area():
    sheet = h1_sheet([])
    sheet["path_and_subpath"] = {"path_feature_record_ids": []}
    sheet["spheres_and_talents"] = {"sphere_record_ids": ["tianxia.sphere.fire"],
                                   "learned_talent_record_ids": ["FIRE_TAL_FIREBALL_ART"]}
    bundle = compile_character(sheet, actor_id=FACTORY_ACTOR_PREFIX + "r11-fireball")
    fireballs = [a["parameters"]["typed"] for a in bundle["action_catalog"]
                 if a.get("parameters", {}).get("typed", {}).get("source") == "FIRE_TAL_FIREBALL_ART"]
    assert fireballs
    assert all("zone_spec" not in typed for typed in fireballs)


# --- Typed terrain (moved here from test_terrain_data.py and test_terrain_data_live.py) ---
# On 2026-11-14 zone names came from prose: scrambled Lava Burst lost Molten
# Terrain and a field merely mentioning terrain acquired it.

AUTHORITY = json.loads((Path(__file__).resolve().parents[1] / "authority/Tianxia_Typed_Mechanics_Authority_R1.json").read_text())
CREATES = {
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
OPTIONS = {
    ("FIRE_BASE_IGNITE", "Fire Terrain Square"): ["fire terrain"],
    ("TAL_SAND_THE_MOUNTAIN_REMEMBERS_IT_IS_DUST", "Bury the Line"): ["deep sand terrain", "storming sand terrain"],
    ("TAL_SAND_THE_MOUNTAIN_REMEMBERS_IT_IS_DUST", "Claim the Desert"): ["sand terrain"],
}
MENTIONS = {
    "TAL_GLASS_GLASS_DOMAIN_COURT_OF_VISIBLE_FAULTS", "TAL_GLASS_THOUSAND_PANE_PALACE",
    "TAL_MAGMA_SHAPE_THE_CRUST", "TAL_MAGMA_COURT_OF_THE_LIVING_VOLCANO",
    "TAL_MAGMA_FURNACE_STEP", "TAL_MAGMA_MAGMA_PRISON", "TAL_MAGMA_MANTLE_DRAGON_EMERGES",
    "TAL_SAND_COURT_OF_TEN_THOUSAND_DUNES", "TAL_SAND_DUNE_SEA_ADVANCE", "TAL_SAND_DUNE_SLIDE",
    "TAL_SAND_SAND_CLONE_DECOY", "TAL_SAND_SAND_DRAG", "TAL_SAND_SAND_NEEDLE_VOLLEY",
    "TAL_SAND_SAND_SOVEREIGN_INCARNATION", "tianxia.talent.ash.ash_clone",
    "tianxia.talent.fire.first_spark_that_burned_the_sky", "tianxia.talent.fire.phoenix_step",
    "tianxia.talent.fire.sun_devouring_firestorm", "tianxia.talent.magma.sea_of_molten_heaven",
}


def compile_zones(monkeypatch, ids):
    result = []
    original = c._zone_spec

    def capture(row, mechanic, sphere_names):
        zone = original(row, mechanic, sphere_names)
        typed = row.parameters.get("typed") or {}
        result.append((mechanic["mechanic_id"], typed.get("option_label") or row.display_name, zone["terrain"] if zone else None))
        return zone

    monkeypatch.setattr(c, "_zone_spec", capture)
    for mid in sorted(ids):
        m = AUTHORITY["mechanics"][mid]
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
                "automatic_sphere_component_record_ids": [k for k, v in AUTHORITY["mechanics"].items()
                    if v.get("sphere_id") == sphere and v.get("kind") == "base_ability"],
            },
        }
        c.compile_character(sheet, actor_id="actor:terrain-test")
    return [row for row in result if row[0] in ids]


def test_lava_burst_terrain_survives_scrambled_printed_text(monkeypatch):
    monkeypatch.setattr(c, "_texts", lambda *args, **kwargs: "scrambled")
    rows = compile_zones(monkeypatch, {"TAL_MAGMA_LAVA_BURST"})
    assert rows and all(names == ["molten terrain"] for _, _, names in rows)
    ignite = compile_zones(monkeypatch, {"FIRE_BASE_IGNITE"})
    assert any(option == "Fire Terrain Square" and names == ["fire terrain"]
               for _, option, names in ignite)


def test_only_mentioned_terrain_is_not_created(monkeypatch):
    rows = compile_zones(monkeypatch, {"TAL_MAGMA_COURT_OF_THE_LIVING_VOLCANO"})
    assert rows and all(not names for _, _, names in rows)


@pytest.mark.parametrize("prose", ["printed", "scrambled"])
def test_catalog_terrain_matches_reviewed_table(monkeypatch, prose):
    if prose == "scrambled":
        monkeypatch.setattr(c, "_texts", lambda *args, **kwargs: "scrambled")
    ids = set(CREATES) | MENTIONS | {key[0] for key in OPTIONS}
    rows = compile_zones(monkeypatch, ids)
    assert ids <= {mid for mid, _, _ in rows}
    assert set(OPTIONS) <= {(mid, option) for mid, option, _ in rows}
    mismatches = []
    for mid, option, names in rows:
        expected = OPTIONS.get((mid, option), CREATES.get(mid, []))
        # A missing zone creates no terrain; creators must still have a zone.
        if (names or []) != expected:
            mismatches.append((mid, option, names, expected))
    assert not mismatches


def test_eruption_strike_patch_is_carried_by_its_failed_save(tmp_path):
    mechanic = AUTHORITY["mechanics"]["TAL_MAGMA_ERUPTION_STRIKE"]
    options = mechanic["modifier"]["options"]
    patch = next(option for option in options if option["label"] == "Molten Terrain Patch")
    typed = {"effects": patch["effects"], "area": None, "duration": {"kind": "minutes", "amount": 1},
             "numbers": {"cl": 20, "pb": 6}, "option_label": patch["label"]}
    row = SimpleNamespace(parameters={"typed": typed}, display_name=mechanic["name"],
                          source_definition_id=mechanic["mechanic_id"], target_kind="ANY_CREATURE", radius_ft=None)
    zone = c._zone_spec(row, mechanic, AUTHORITY["sphere_names"])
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
    (patch,) = [z for z in engine.state.zones.values() if z.owner_id == LEFT]
    assert patch.trigger_profile["terrain"] == ["molten terrain"]
    assert patch.trigger_profile["size_ft"] == 10


@pytest.mark.parametrize("option,target,terrain", [
    pytest.param(1, RIGHT, ["deep sand terrain", "storming sand terrain"], id="Bury the Line"),
    pytest.param(3, None, ["sand terrain"], id="Claim the Desert"),
])
def test_mountain_option_creates_its_reviewed_terrain(tmp_path, option, target, terrain):
    mechanic = AUTHORITY["mechanics"]["TAL_SAND_THE_MOUNTAIN_REMEMBERS_IT_IS_DUST"]
    combat, table, mid = fight(tmp_path, [mechanic["mechanic_id"]], cl=20, spheres=[mechanic["sphere_id"]])
    source = f"{mechanic['mechanic_id']}#opt{option}"
    settle(lambda answers: act(table, mid, source, answers, target_id=target))
    engine = reload(combat, mid)
    (zone,) = [z for z in engine.state.zones.values() if z.owner_id == LEFT]
    assert zone.trigger_profile["terrain"] == terrain


# --- Live-table guards for typed terrain ---
# On 2026-12-08 the Ignite Fire Terrain square reached the table bare: its
# created zone carried no terrain and no hostile Fire Terrain trigger, because
# the terrain now lives on the nested zone effect's own area and that read was
# lost. A row that only moves an existing area (a Bonus Action move) must never
# lay a second area of its own. Both behaviours are exercised here on real
# tables and after a save/reload, with synthetic fixtures only.

MECHANIC = {"name": "Example zone", "mechanic_id": "test:terrain-live"}


def _synthetic_row(effects, *, area=None):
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


def test_nested_zone_effect_keeps_its_own_area_and_terrain():
    """A zone nested under an attack keeps its own footprint, not the outer one."""
    zone_effect = {"type": "zone", "duration": "one_minute",
                   "area": {"shape": "sphere", "size_ft": 20, "terrain": ["fire terrain"]}}
    row = _synthetic_row([{"type": "attack", "on_hit": [zone_effect]}],
                         area={"shape": "sphere", "size_ft": 60})
    before = copy.deepcopy(row.model_dump())
    spec = _zone_spec(row, MECHANIC, {})
    assert spec["size_ft"] == 20
    assert spec["terrain"] == ["fire terrain"]
    assert row.model_dump() == before


@pytest.mark.parametrize("effect", [
    {"type": "move_zone", "zone_name": "Example zone", "max_ft": 10},
    {"type": "save", "zone_of": "test:terrain-live.source", "ability": "dex"},
])
def test_row_that_only_operates_on_an_existing_zone_compiles_no_zone(effect):
    """Moving or repeating saves inside a made area does not create another one."""
    row = _synthetic_row([effect],
                         area={"shape": "sphere", "size_ft": 10, "terrain": ["fire terrain"]})
    assert _zone_spec(row, MECHANIC, {}) is None


def _burning(actor):
    return [c for c in actor.conditions.values() if c.condition_id == "condition:typed.burning"]


def test_ignite_fire_terrain_square_on_the_table_and_after_reload(tmp_path):
    """Ignite's Fire Terrain Square option: the created square is Fire Terrain."""
    combat, table, mid = fight(tmp_path, ["FIRE_BASE_IGNITE"], spheres=["tianxia.sphere.fire"],
                               left_attack_bonus=100)
    settle(lambda answers: act(table, mid, "FIRE_BASE_IGNITE#opt1", answers, target_id=RIGHT))
    engine = reload(combat, mid)
    assert _burning(engine.state.actors[RIGHT])
    (zone,) = engine.state.zones.values()
    assert zone.trigger_profile["terrain"] == ["fire terrain"]
    assert any(t["name"] == "Fire Terrain" and t["who"] == "hostile"
               for t in zone.trigger_profile["triggers"])
    (attack,) = [e for e in engine.events if e.event_type == "ATTACK_ROLLED"]
    (placed,) = [e for e in engine.events if e.event_type == "ZONE_CREATED"]
    assert placed.sequence > attack.sequence


def test_smoke_veil_move_leaves_exactly_the_one_zone_it_moves(tmp_path):
    """Smoke Veil's Bonus Action move moves the veil; it lays no second area."""
    combat, table, mid = worker2_fight(
        tmp_path, ["SMOKE_BASE_SMOKE_VEIL"], cl=15, primary="Stamina",
        seed="TERRAINDATA1LIVE-SMOKE",
        positions={OWNER: {"x": 3, "y": 6}, ALLY: {"x": 2, "y": 6}, FOE: {"x": 10, "y": 6}})
    engine = combat._load_session(mid).engine
    move_rows = [a for a in engine.action_catalog.values()
                 if a.display_name.startswith("Smoke Veil: move it")]
    assert move_rows and all(not a.parameters.get("typed", {}).get("zone_spec") for a in move_rows)

    with placement_menu.query():
        cast = next(c for c in engine.legal_candidates()
                    if c.display_name.startswith("Smoke Veil") and c.destination is not None
                    and (c.destination.x, c.destination.y) == (5, 6))
    worker2_settle(table, mid, cast.candidate_id)
    engine = worker2_reload(tmp_path, mid)
    (before,) = [z for z in engine.state.zones.values() if z.owner_id == OWNER]

    moves = [c for c in engine.legal_candidates()
             if c.display_name.startswith("Smoke Veil: move it") and c.destination is not None]
    move = min(moves, key=lambda c: abs(c.destination.x - 6) + abs(c.destination.y - 6))
    worker2_settle(table, mid, move.candidate_id)
    engine = worker2_reload(tmp_path, mid)
    after = [z for z in engine.state.zones.values() if z.owner_id == OWNER]
    assert [z.zone_id for z in after] == [before.zone_id]
    assert Position(x=move.destination.x, y=move.destination.y) in after[0].affected_cells

