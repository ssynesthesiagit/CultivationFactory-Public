"""Areas that are laid down at the point the user aims at, rather than running out from the user (hunt 68).

Found 2026-10-02: a printed Range longer than a line's or cone's own length is a *placement* range, not a length.
Earthbind Line reads "Range: 60 feet, subject to Path restrictions" with "Area: 20-foot line on a solid or earthen
surface", but the table compiled the reach as the line's own 20 feet, and even with the longer reach the shape was
still measured from the caster: a creature at the chosen point was outside the area and one standing next to the
caster was inside it, so a distant attack hit the wrong creature or was not offered at all.

These tests run the shipped abilities on a real compiled character, at the level the bug showed -- the table's
candidates, the AI's scoring, the preview a player sees, and a persistent line across a commit and reload.
``tests/test_area_shapes.py`` covers the geometry itself and which typed rows the rule moves.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from combat import zones
from combat import factory_compiler as c
from combat.factory_compiler import _zone_spec, compile_character
from combat.gate2_runtime_models import Position
from combat.gate4_engine import Gate4ControllerEngine
from combat.tabletop_service import TabletopService
from combat.typed_executor import _area_targets, area_cells
from tests.generic_reactions_support import FOE, foe_bundle
from tests.h1_support import ME, bundle, ready
from tests.auto_worker1_support import LEFT, RIGHT, act, fight, reload, settle
from tests.test_zones import SHEET

ROOT = Path(__file__).resolve().parents[1]
RESONANT_SHATTER = "tianxia.talent.sound.resonant_shatter_true_silence_sonic_mobility"   # 30-foot line, Range 90 feet: a save on the creatures it covers
EARTHBIND_LINE = "tianxia.talent.earth.earthbind_line_sink_the_wheel_rut_foundation"       # 20-foot line, Range 60 feet: leaves a line of ground behind
ALLY = "actor:factory.placed.ally"
FOE2 = "actor:factory.foe2"


def _fight(mids, seed):
    """The compiled character owning ``mids``, on their turn, with two hostiles to place at either end of a line."""
    bundles = [bundle(mids), foe_bundle(), foe_bundle(FOE2)]
    engine = Gate4ControllerEngine(
        ROOT, match_seed=seed, typed_bundles=tuple(bundles),
        roster_setup={"primary_actor_ids": [ME, FOE, FOE2], "team_by_actor": {ME: "team:a", FOE: "team:b", FOE2: "team:b"},
                      "starting_positions": {ME: {"x": 3, "y": 6}, FOE: {"x": 4, "y": 6}, FOE2: {"x": 5, "y": 6}}})
    engine.state.current_slot_index = engine.state.initiative_order.index(ME)
    engine.state.current_actor_id = ME
    engine._system_start_turn()
    ready(engine)
    return engine


def _action(engine, display_name: str):
    return next(action for action in engine.action_catalog.values() if action.display_name.startswith(display_name))


def _foes(engine):
    actor = engine.state.actors[ME]
    return [other for other in engine.state.actors.values() if other.team_id != actor.team_id]


def _placed_area(action) -> dict:
    return (action.parameters.get("typed") or {}).get("area") or {}


# ------------------------------------------------------------------ the compiled action
def test_a_line_whose_printed_range_exceeds_its_length_is_aimed_at_that_range():
    """Resonant Shatter: "Range: 90 feet" for a 30-foot line. The point the user picks is up to 90 feet away."""
    engine = _fight(RESONANT_SHATTER, seed="PLACED-COMPILE")
    action = _action(engine, "Resonant Shatter")
    assert action.target_kind == "CELL" and action.range_ft == 90
    # Bible: Cultivator's Handbook Areas, Targeting & Friendly Fire
    area = _placed_area(action)
    assert area["recipients"] == "all"
    assert action.parameters["typed"]["effects"][0]["applies_to"] == "creatures_in_area"
    assert area["exclude_self"] is False and area["include_self"] is True
    assert area["shape"] == "line" and area["size_ft"] == 30
    assert area["placed"] is True and area["centered_on_self"] is False


def test_a_placed_cone_widens_from_the_chosen_point():
    """A cone is laid down at the aim point too: it is widest at its far end, measured from where it starts."""
    engine = _fight(RESONANT_SHATTER, seed="PLACED-CONE")
    actor = engine.state.actors[ME]
    actor.position = Position(x=3, y=6)
    foes = [other for other in engine.state.actors.values() if other.team_id != actor.team_id]
    wide, narrow = foes[0], foes[1]
    wide.position, narrow.position = Position(x=15, y=8), Position(x=15, y=10)  # 20 ft along: 10 ft half-width
    area = {**_placed_area(_action(engine, "Resonant Shatter")), "shape": "cone", "size_ft": 30}

    covered = {other.entity_id for other in _area_targets(engine, actor, Position(x=11, y=6), area)}
    assert wide.entity_id in covered and narrow.entity_id not in covered


def test_a_self_origin_cone_still_starts_at_its_caster():
    """The control the compiler keeps: a cone the authority marks as coming from its user is unaffected."""
    engine = _fight(RESONANT_SHATTER, seed="PLACED-SELF-ORIGIN")
    actor = engine.state.actors[ME]
    actor.position = Position(x=3, y=6)
    foes = [other for other in engine.state.actors.values() if other.team_id != actor.team_id]
    close, far = foes[0], foes[1]
    close.position, far.position = Position(x=5, y=7), Position(x=11, y=6)
    area = {"shape": "cone", "size_ft": 30}  # no "placed": a cone that runs out from its user

    covered = {other.entity_id for other in _area_targets(engine, actor, Position(x=11, y=6), area)}
    assert close.entity_id in covered, "a self-origin cone reaches the creature near its user"
    assert far.entity_id not in covered, "and does not reach 90 feet out"


# ------------------------------------------------------------------ the AI offers and scores the distant square
def test_the_ai_counts_the_enemy_in_the_placed_line_not_the_one_beside_its_caster():
    """The AI's damage estimate has to describe the line the table will actually draw, or it picks the wrong square."""
    engine = _fight(RESONANT_SHATTER, seed="PLACED-AI")
    actor = engine.state.actors[ME]
    actor.position = Position(x=3, y=6)
    far, near = _foes(engine)[:2]
    far.position, near.position = Position(x=17, y=6), Position(x=5, y=6)
    area = _placed_area(_action(engine, "Resonant Shatter"))
    ready(engine)

    candidates = {c.destination: c for c in engine.legal_candidates() if c.display_name.startswith("Resonant Shatter")}
    far_aim = Position(x=15, y=6)      # 60 ft out, where the far creature stands inside the line
    assert far_aim in candidates, "a 90-foot placement range must offer a square 60 feet away"
    caught = {other.entity_id for other in _area_targets(engine, actor, far_aim, area)}
    assert far.entity_id in caught and near.entity_id not in caught
    assert (candidates[far_aim].metadata or {})["hostiles_in_area"] == len(caught) == 1
    # Aiming beside the caster is still legal, and catches the creature next to them rather than the distant one.
    near_aim = Position(x=5, y=6)
    assert near_aim in candidates
    assert (candidates[near_aim].metadata or {})["hostiles_in_area"] == 1


# ------------------------------------------------------------------ the preview the player sees
def test_the_table_preview_draws_the_placed_line_where_it_will_land():
    """The squares the table highlights are the ones the engine will use, so the player sees the real placement."""
    engine = _fight(RESONANT_SHATTER, seed="PLACED-PREVIEW")
    actor = engine.state.actors[ME]
    actor.position = Position(x=3, y=6)
    action = _action(engine, "Resonant Shatter")
    aim = Position(x=15, y=6)   # 60 ft from the caster
    menu = {"actor_id": ME, "actions": [{"source_definition_id": action.source_definition_id,
                                         "options": [{"area": _placed_area(action),
                                                      "destination": {"x": aim.x, "y": aim.y}}]}]}
    TabletopService._round_areas(menu, engine)
    preview = {(cell["x"], cell["y"]) for cell in menu["actions"][0]["options"][0]["area"]["affected_cells"]}
    resolved = {(cell.x, cell.y) for cell in area_cells(engine, actor.position, aim, _placed_area(action))}

    assert preview == resolved and preview, "the preview must not be empty"
    assert min(preview)[0] == aim.x, "the placed line starts at the chosen point, not at the caster"
    assert max(cell[0] for cell in preview) > aim.x, "and runs on away from the caster"
    assert not any(cell[0] < 15 for cell in preview), "and does not cover the squares beside the caster"


# ------------------------------------------------------------------ the service, on the real board
CASTER = "actor:factory.left"
FAR = "actor:factory.right"
NEAR = "actor:factory.foe2"
ORIGIN = Position(x=2, y=5)      # the west end of row 5
AIM = Position(x=11, y=5)        # 45 ft away: well past Resonant Shatter's own 30-foot length, room for the
NEAR_SQUARE = Position(x=2, y=4) # whole shape to run east to x=17, and clear line of sight to AIM


def _service(tmp_path, talent, aspect, *, foes, seed):
    """A real fight on open ground, 20x14: the caster and ``foes`` opponents, all under manual control."""
    sheet = {**SHEET, "aspects_and_talents": {"aspect_record_ids": [aspect], "learned_talent_record_ids": [talent]}}
    for project in ("left", "right", "foe2"):
        sheet_file = tmp_path / "character_sheets" / f"{project}.json"
        sheet_file.parent.mkdir(parents=True, exist_ok=True)
        sheet_file.write_text(json.dumps(sheet))
    from combat.gate5_service import CombatService

    service = CombatService(ROOT, tmp_path)
    actor_ids = [CASTER, FAR, NEAR][:1 + foes]
    service.tabletop_maps.save({"map_id": "open-ground", "display_name": "Open ground", "width_squares": 20, "height_squares": 14})
    match_id = service.create_factory_match(
        project_ids=["left"], opponent_actor_ids=actor_ids[1:], match_seed=seed, arena_id="battlefield:map.open-ground",
        control_modes={actor: "MANUAL" for actor in actor_ids},
    )["match_id"]
    return service, match_id, service._load_session(match_id)


def _placed_at(session, destinations):
    """Put the caster and its foes on named squares and hand the caster the turn, then return the live actors."""
    actors = session.engine.state.actors
    for actor_id, position in destinations.items():
        assert session.engine.grid.volume_legal(position, footprint=session.engine._footprint(actors[actor_id])), (
            f"{actor_id} cannot be placed at {position}"
        )
        actors[actor_id].position = position
    caster = actors[CASTER]
    session.engine.state.current_slot_index = session.engine.state.initiative_order.index(CASTER)
    session.engine.state.current_actor_id = CASTER  # every fighter here is built from the same sheet, so the
    caster.action_available, caster.bonus_action_available, caster.reaction_available = True, True, True
    return actors  # decision must be read as the caster's, never an identical rival's


def _offered_squares(service, session, display_name):
    """The table's first-stage squares and the cells behind its picker roots."""
    from combat.placement_menu import cells

    for row in service._legal_candidates(session):
        if row.actor_id != CASTER or not row.display_name.startswith(display_name):
            continue
        if row.metadata.get("placement_picker"):
            root = row.model_dump(mode="json")
            for cell in cells(session.engine, row):
                yield {**cell.model_dump(mode="json"), "_placement_root": root}
        elif row.destination is not None:
            yield row.model_dump(mode="json")


def _offered(service, session, display_name, destination):
    """The table's choice for ``display_name`` aimed at exactly ``destination``."""
    return next((c for c in _offered_squares(service, session, display_name)
                 if (c["destination"]["x"], c["destination"]["y"]) == (destination.x, destination.y)), None)


def _earthbind_match(tmp_path, seed):
    return _service(tmp_path, EARTHBIND_LINE, "tianxia.aspect.earth", foes=1, seed=seed)


def test_the_table_does_not_offer_a_line_aimed_at_the_caster_own_square(tmp_path):
    """The one case the printed rules leave open. A line is a path, so it needs a direction to run in, and the
    caster's own square gives none -- with no printed rule for which way a line under your own feet should run,
    that aim is not a choice, so the action is never spent on it."""
    service, match_id, session = _earthbind_match(tmp_path, "PLACED-DIRECTION")
    actors = _placed_at(session, {CASTER: ORIGIN})
    context = service.decision(match_id, session=session)["context"]
    caster = actors[CASTER]
    origin = (caster.position.x, caster.position.y)
    squares = list(_offered_squares(service, session, "Earthbind Line"))
    offered = {(c["destination"]["x"], c["destination"]["y"]) for c in squares}

    assert origin not in offered, "a line has no direction on the square its own user stands on"
    # Only that square is withheld: a line placed one square away is still offered, and a preview of it is drawn.
    beside = [c for c in squares
              if (c["destination"]["x"], c["destination"]["y"]) in {(origin[0] + 1, origin[1]), (origin[0], origin[1] + 1)}]
    assert len(beside) == 2, "both neighbouring squares are legal placements, so only the directionless aim is refused"


def test_a_placed_line_hits_the_distant_creature_and_not_the_nearby_one_through_the_service(tmp_path):
    """The bug at table level, as a real cast: the creature standing in the line 45 feet away is hit, the one
    beside the caster is not, and the fight keeps both outcomes across a commit and a reload."""
    from combat.gate5_service import CombatService

    service, match_id, session = _service(tmp_path, RESONANT_SHATTER, "tianxia.aspect.sound", foes=2, seed="PLACED-DAMAGE")
    actors = _placed_at(session, {CASTER: ORIGIN, FAR: Position(x=14, y=5), NEAR: NEAR_SQUARE})
    context = service.decision(match_id, session=session)["context"]
    candidate = _offered(service, session, "Resonant Shatter", AIM)
    assert candidate is not None, "a point 45 feet out must be a legal placement for a 90-foot range"
    # The whole shape, spelled out: it starts at the chosen point and runs 30 feet on away from the caster.
    expected = {(x, 5) for x in range(AIM.x, AIM.x + 7)}
    assert (actors[FAR].position.x, actors[FAR].position.y) in expected
    assert (actors[NEAR].position.x, actors[NEAR].position.y) not in expected

    root = candidate.get("_placement_root", candidate)
    payload = {k: root[k] for k in ("candidate_id", "decision_id", "state_version",
                                    "actor_id", "target_ids", "destination", "option_ids")}
    payload["intent_id"] = "placed-shatter"
    if "_placement_root" in candidate:
        payload["placement_destination"] = candidate["destination"]
    service.submit_intent(match_id, payload, [], None, session=session)

    after = CombatService(ROOT, tmp_path)._load_session(match_id).engine.state.actors
    assert after[FAR].current_hp < 60, "the creature standing in the line 45 feet away is hit by it"
    assert after[NEAR].current_hp == 60, "the creature beside the caster is not, even though it is nearer"
    marked = lambda actor: any("resonance" in c.condition_id for c in actor.conditions.values())
    assert marked(after[FAR]), "the failed save's mark lands on the creature in the line"
    assert not marked(after[NEAR]), "and on nothing else"


def test_a_persistent_line_is_laid_where_aimed_and_survives_a_commit_and_reload(tmp_path):
    """Earthbind Line leaves its line of ground behind. The squares must be exactly the placed ones -- the whole
    20-foot shape at a fixed interior point, not a truncated one -- and the same squares after the fight is
    written to disk and read back (checklist 7)."""
    from combat.gate5_service import CombatService

    service, match_id, session = _earthbind_match(tmp_path, "PLACED-ZONE")
    actors = _placed_at(session, {CASTER: ORIGIN})
    context = service.decision(match_id, session=session)["context"]
    origin = actors[CASTER].position
    candidate = _offered(service, session, "Earthbind Line", AIM)
    assert candidate is not None, "Earthbind Line must be offered 45 feet out"

    root = candidate.get("_placement_root", candidate)
    payload = {k: root[k] for k in ("candidate_id", "decision_id", "state_version",
                                    "actor_id", "target_ids", "destination", "option_ids")}
    payload["intent_id"] = "placed-earthbind"
    if "_placement_root" in candidate:
        payload["placement_destination"] = candidate["destination"]
    service.submit_intent(match_id, payload, [], None, session=session)

    expected = {(x, 5) for x in range(AIM.x, AIM.x + 5)}
    live_zone = next(row for row in session.engine.state.zones.values()
                     if row.source_definition_id == candidate["source_definition_id"])
    assert {(cell.x, cell.y) for cell in live_zone.affected_cells} == expected
    reloaded = CombatService(ROOT, tmp_path)._load_session(match_id)
    zone = next((row for row in reloaded.engine.state.zones.values()
                 if row.source_definition_id == candidate["source_definition_id"]), None)
    assert zone is not None, "Earthbind Line must leave its ground behind"
    # The whole 20-foot line, spelled out: it starts at the chosen point and runs four cells on away from the
    # caster, so it is five squares, none of them anywhere near the caster's own side of the board.
    cells = {(cell.x, cell.y) for cell in zone.affected_cells}
    assert cells == expected, f"the placed line must be {sorted(expected)}, not {sorted(cells)}"
    assert zone.center == AIM, "the ground is centred on the point that was chosen"
    assert all(cell[0] > origin.x for cell in cells), "and never reaches back across the caster's own squares"
    # The reloaded fight re-derives exactly the same squares from the stored shape (checklist 7: persistence).
    assert {(cell.x, cell.y) for cell in zones.area_cells(reloaded.engine, zone)} == expected

    # Missing/coincident owners cannot reconstruct a direction. Preserve stored cells,
    # including after a suppression; this fallback does not restore removed squares.
    owner = reloaded.engine.state.actors[zone.owner_id]
    owner.position = zone.center
    assert zones.area_cells(reloaded.engine, zone) == zone.affected_cells
    zone.affected_cells = zone.affected_cells[1:]
    assert zones.area_cells(reloaded.engine, zone) == zone.affected_cells
    del reloaded.engine.state.actors[zone.owner_id]
    assert zones.area_cells(reloaded.engine, zone) == zone.affected_cells


# --- Typed terrain (from the deleted test_r11_zone_sources.py) --------------------------------
# On 2026-11-14 zone names came from prose: scrambled Lava Burst lost Molten Terrain and a
# field merely mentioning terrain acquired it. The reviewed area is now the only carrier, and
# a row that only moves or repeats saves inside an existing area lays no second one.

TERRAIN_AUTHORITY = json.loads((Path(__file__).resolve().parents[1] / "authority/Tianxia_Typed_Mechanics_Authority_R1.json").read_text())
TERRAIN_CREATES = {
    "ASH_BASE_ASHFALL": ["ash terrain"],
    "tianxia.talent.ash.court_of_the_last_ember_ash_domain": ["ash terrain"],
    "tianxia.talent.ash.heaven_cremating_ashstorm": ["ash terrain"],
    "tianxia.talent.ash.world_after_the_fire": ["ash terrain"],
    "FIRE_BASE_CONFLAGRATION": ["fire terrain"],
    "tianxia.talent.fire.sun_devouring_firestorm": ["fire terrain"],
    "tianxia.talent.beauty.world_adorning_gesture_radiant_rivalry_name_written_in_silk#world_adorning_gesture": ["adorned terrain"],
    "tianxia.talent.magma.core_volcanic_cataclysms#blackglass_river": ["molten terrain"],
    "tianxia.talent.magma.lava_burst_magma_armor#lava_burst": ["molten terrain"],
    "tianxia.talent.magma.volcanic_control_siege_arts#lava_flow": ["molten terrain"],
    "tianxia.talent.magma.core_volcanic_cataclysms#obsidian_rain": ["obsidian terrain"],
    "tianxia.talent.magma.core_volcanic_cataclysms#volcanic_eruption": ["molten terrain"],
    "tianxia.talent.magma.lava_spit_action_15_ft_cone_1_cp": ["molten terrain"],
    "tianxia.talent.magma.molten_ground_action_60_ft_15_ft_radius_conc_1_min_1_cp": ["molten terrain"],
    "SAND_BASE_GATHER_SAND": ["shallow sand terrain"],
    "tianxia.talent.sand.core_dune_glass_arts#devouring_dune_mouth": ["deep sand terrain"],
    "tianxia.talent.sand.sovereign_desert_cataclysms#glass_desert_judgment": ["glass terrain"],
    "tianxia.talent.sand.dune_heart_sand_quicksand_gate#quicksand_gate": ["deep sand terrain"],
    "tianxia.talent.sand.sovereign_desert_cataclysms#thousand_mile_sandstorm_body": ["storming sand terrain"],
    "tianxia.talent.sand.sand_sovereign_incarnation_desert_architect_apex": ["storming sand terrain"],
    "tianxia.talent.sand.court_of_ten_thousand_dunes_domain": ["shallow sand terrain"],
    "tianxia.talent.magma.court_of_the_living_volcano_domain": ["molten terrain"],
}
TERRAIN_OPTIONS = {
    **{("tianxia.talent.fire.first_spark_that_burned_the_sky", option): [] for option in ("Creature", "Object, Barrier or structure", "First Spark erupts")},
    ("tianxia.talent.fire.first_spark_that_burned_the_sky", "Area"): ["fire terrain"],
    **{("tianxia.talent.fire.sun_devouring_firestorm", f"{turn} Fire Pillar"): [] for turn in ("First", "Second", "Third")},
    **{("tianxia.talent.magma.court_of_the_living_volcano_domain", f"Erupt a Pillar{at}"): [] for at in ("", " (at an object)")},
    **{("tianxia.talent.sand.court_of_ten_thousand_dunes_domain", f"To {kind} Sand Terrain"): [] for kind in ("Deep", "Storming")},
    ("tianxia.talent.sand.core_dune_glass_arts#devouring_dune_mouth", "Compress the Dune"): [],  # strikes the area it already has
}
TERRAIN_MENTIONS = {
    "tianxia.talent.glass.glass_domain_court_of_visible_faults_glass_domain", "tianxia.talent.glass.thousand_pane_palace_flaw_within_the_golden_technique_glass_coffin#thousand_pane_palace",
    "tianxia.talent.magma.furnace_step_bonus_action_1_cp", "tianxia.talent.magma.core_volcanic_cataclysms#magma_prison", "tianxia.talent.magma.sovereign_mantle_techniques#mantle_dragon_emerges",
    "tianxia.talent.sand.core_dune_glass_arts#dune_sea_advance", "tianxia.talent.sand.sand_step_dune_slide#dune_slide",
    "tianxia.talent.sand.core_dune_glass_arts#sand_clone_decoy", "tianxia.talent.sand.sand_drag_action_60_ft_0_cp", "tianxia.talent.sand.glass_burial_mirage_arts#sand_needle_volley",
    "tianxia.talent.ash.ash_clone",
    "tianxia.talent.fire.phoenix_step",
    "tianxia.talent.magma.sea_of_molten_heaven",
    "tianxia.talent.magma.sovereign_mantle_techniques#world_breaking_eruption",
}


def _compile_terrain_zones(monkeypatch, ids):
    result = []
    original = c._zone_spec

    def capture(row, mechanic, aspect_names):
        zone = original(row, mechanic, aspect_names)
        typed = row.parameters.get("typed") or {}
        result.append((mechanic["mechanic_id"], typed.get("option_label") or row.display_name, zone["terrain"] if zone else None))
        return zone

    monkeypatch.setattr(c, "_zone_spec", capture)
    for mid in sorted(ids):
        m = TERRAIN_AUTHORITY["mechanics"][mid]
        aspect = m["aspect_id"]
        sheet = {
            "identity": {"proficiency_bonus": 6, "cultivation_level": 20, "path": "Qi Cultivation", "key_ability": "CON"},
            "ability_scores_and_statistics": {
                "abilities": [{"ability": x, "score": 14, "modifier": 2} for x in ("STR", "DEX", "CON", "INT", "WIS", "CHA")],
                "primary_resource": {"name": "Qi", "maximum": 100}, "armor_class": {"base_value": 14},
                "hit_points": {"maximum": 100}, "speed": {"walking_ft": 30},
                "technique_save_dc": 16, "technique_attack_bonus": 8,
            },
            "aspects_and_talents": {
                "aspect_record_ids": [aspect], "learned_talent_record_ids": [mid],
                "automatic_aspect_component_record_ids": [k for k, v in TERRAIN_AUTHORITY["mechanics"].items()
                    if v.get("aspect_id") == aspect and v.get("kind") == "base_ability"],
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


def _burning(actor):
    return [c for c in actor.conditions.values() if c.condition_id == "condition:typed.burning"]


def _ignite_square_on_the_table(tmp_path):
    combat, table, mid = fight(tmp_path, ["FIRE_BASE_IGNITE"], aspects=["tianxia.aspect.fire"], left_attack_bonus=100)
    settle(lambda answers: act(table, mid, "FIRE_BASE_IGNITE#opt1", answers, target_id=RIGHT))
    engine = reload(combat, mid)
    assert _burning(engine.state.actors[RIGHT])
    (zone,) = engine.state.zones.values()
    assert zone.trigger_profile["terrain"] == ["fire terrain"]
    assert len(zone.affected_cells) == 1 and [t["who"] for t in zone.trigger_profile["triggers"]] == ["hostile"]
    (attack,) = [e for e in engine.events if e.event_type == "ATTACK_ROLLED"]
    (placed,) = [e for e in engine.events if e.event_type == "ZONE_CREATED"]
    assert placed.sequence > attack.sequence


@pytest.mark.parametrize("case", [
    pytest.param(lambda monkeypatch, tmp_path: _catalog_terrain(monkeypatch, "printed"), id="catalog printed"),
    pytest.param(lambda monkeypatch, tmp_path: _ignite_square_on_the_table(tmp_path), id="ignite square on the table"),
])
def test_terrain_cases(case, monkeypatch, tmp_path):
    case(monkeypatch, tmp_path)


def test_gather_sand_creates_more_squares_at_higher_cultivation_levels():
    # Printed: two contiguous squares, four at CL 5, six at CL 11, eight at CL 17.
    def blocks(cl):
        sheet = {
            "identity": {"proficiency_bonus": 6, "cultivation_level": cl, "path": "Qi Cultivation", "key_ability": "CON"},
            "ability_scores_and_statistics": {
                "abilities": [{"ability": x, "score": 14, "modifier": 2} for x in ("STR", "DEX", "CON", "INT", "WIS", "CHA")],
                "primary_resource": {"name": "Qi", "maximum": 100}, "armor_class": {"base_value": 14},
                "hit_points": {"maximum": 100}, "speed": {"walking_ft": 30},
                "technique_save_dc": 16, "technique_attack_bonus": 8,
            },
            "aspects_and_talents": {
                "aspect_record_ids": ["tianxia.aspect.sand"],
                "learned_talent_record_ids": ["SAND_BASE_GATHER_SAND"],
                "automatic_aspect_component_record_ids": [k for k, v in TERRAIN_AUTHORITY["mechanics"].items()
                    if v.get("aspect_id") == "tianxia.aspect.sand" and v.get("kind") == "base_ability"],
            },
        }
        catalog = compile_character(sheet, actor_id="actor:terrain-test")["action_catalog"]
        rows = [row if isinstance(row, dict) else row.model_dump() for row in (catalog.values() if isinstance(catalog, dict) else catalog)]
        spec = next(row["parameters"]["typed"]["zone_spec"] for row in rows
                    if (row["parameters"].get("typed") or {}).get("zone_spec", {}).get("terrain") == ["shallow sand terrain"])
        return spec.get("blocks", 1)

    assert blocks(1) == 2
    assert blocks(5) == 4
    assert blocks(11) == 6
    assert blocks(17) == 8


@pytest.mark.parametrize("power,heights", [("unmaking.fifth_sixth_ruin_forms#sixth_ruin_form_star_sundering_cut", [3]), ("poison.toxic_cloud_paralytic_dose_corrosive_dose#toxic_cloud", [0, 3])])
def test_an_aim_at_a_flyers_square_is_at_its_height(power, heights):
    """The slash is offered where it strikes the flyer, not on the ground below it, and once on every other square; an area that stays may lie at either height."""
    from tests.foundation_fight import Fight

    f = Fight(["tianxia.talent." + power], qi=20, cl=15)
    f.foe.position = Position(x=f.me.position.x + 3, y=f.me.position.y - 3, z=3)
    offered = [c for c in f.e.legal_candidates() if power in c.source_definition_id and c.destination]
    assert len(offered) == len(heights) * len({(c.destination.x, c.destination.y) for c in offered})
    aims = [c for c in offered if (c.destination.x, c.destination.y) == (f.foe.position.x, f.foe.position.y)]
    assert sorted(c.destination.z for c in aims) == heights
    assert [c.metadata["creatures_in_area"] for c in aims if c.destination.z] == [[f.foe.entity_id]]


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(pytest.main([__file__, "-q"]))
