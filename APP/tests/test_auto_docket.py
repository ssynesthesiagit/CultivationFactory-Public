"""The overnight engine docket: senses, areas that
stop at walls, breakable walls and cover, terrain made by a hit or a kill, auras, and the rest (combat/senses.py,
combat/ext/docket_*.py)."""

import hashlib
import json
import zipfile
from pathlib import Path

import pytest

from combat import factory_compiler, senses, stealth, zones
from combat.diagnostics import CombatGate1Error
from combat.factory_compiler import compile_character
from combat.gate2_runtime_content import AN, LEE
from combat.gate2_runtime_models import ActionIntent, Position
from combat.gate4_engine import Gate4ControllerEngine
from tests.lighting_darkness_support import use_printed_rules_file
from tests.test_zones import SHEET

ROOT = Path(__file__).resolve().parents[1]
ME = "actor:factory.docket"
QI = "resource:core.qi"
FOCUS = "resource:core.martial_focus"
DARK = ["DARK_BASE_DARKNESS", "TAL_DARK_MELD", "TAL_DARK_RAPID_MELD", "TAL_DARK_PERSISTENT_MELD"]


def _sheet(talents: list[str], aspects: list[str] | None = None, **extra) -> dict:
    return {**SHEET, "aspects_and_talents": {"aspect_record_ids": aspects or ["tianxia.aspect.dark"], "learned_talent_record_ids": talents}, **extra}


def _fight(sheet: dict, me_at=(3, 6), foe_at=(10, 6), seed="DOCKET", second_foe=None) -> Gate4ControllerEngine:
    extra = {LEE: "team:b"} if second_foe else {}
    engine = Gate4ControllerEngine(ROOT, match_seed=seed, typed_bundles=(compile_character(sheet, actor_id=ME),),
                                   roster_setup={"primary_actor_ids": [ME, AN, *extra], "team_by_actor": {ME: "team:a", AN: "team:b", **extra},
                                                 "starting_positions": {ME: {"x": me_at[0], "y": me_at[1]}, AN: {"x": foe_at[0], "y": foe_at[1]},
                                                                        **({LEE: {"x": second_foe[0], "y": second_foe[1]}} if second_foe else {})}})
    _my_turn(engine)
    return engine


def _my_turn(engine) -> None:
    engine.state.current_slot_index = engine.state.initiative_order.index(ME)
    engine.state.current_actor_id = ME
    engine._system_start_turn()


def _do(engine, name, at=None):
    candidate = next(c for c in engine.legal_candidates() if c.display_name.split(" at ")[0] == name
                     and (at is None or (c.destination is not None and (c.destination.x, c.destination.y) == at)))
    engine.execute_intent(ActionIntent(intent_id=name, decision_id=candidate.decision_id, candidate_id=candidate.candidate_id,
                                       state_version=candidate.state_version, actor_id=candidate.actor_id, target_ids=candidate.target_ids,
                                       destination=candidate.destination))


def _names(engine) -> set[str]:
    return {c.display_name.split(" at ")[0] for c in engine.legal_candidates()}


def _move(engine, actor, to):
    start, actor.position = actor.position, Position(x=to[0], y=to[1])
    zones.on_moved(engine, actor, start, actor.position)


# ------------------------------------------------------------------------------------------------ 1. senses
def test_darkvision_sees_through_plain_darkness_but_only_five_feet_into_pure_darkness():
    engine = _fight(_sheet([*DARK, "TAL_DARK_DARKVISION", "tianxia.talent.dark.pure_darkness_pitch_black", "tianxia.talent.dark.pure_darkness_pitch_black"]))
    me, foe = engine.state.actors[ME], engine.state.actors[AN]
    assert senses.of(engine, me) == {"darkvision": {"range_ft": 60}}
    assert senses.of(engine, foe) == {}
    _do(engine, "Shape Darkness: plain Darkness")
    _do(engine, "Darkness", at=(10, 6))
    assert zones.hidden_from(engine, foe, me) is False  # it sees out
    assert zones.hidden_from(engine, me, foe) is False  # Darkvision sees in: "A creature with Darkvision can see through this Darkness"
    assert zones.attack_mode(engine, me, foe) is None
    _move(engine, me, (9, 6))  # both inside: it still sees the foe, the foe can't see it
    assert zones.attack_mode(engine, me, foe) == "ADVANTAGE"
    assert zones.attack_mode(engine, foe, me) == "DISADVANTAGE"
    # The same Darkness made Pure: Darkvision reaches 5 feet inside it.
    engine2 = _fight(_sheet([*DARK, "TAL_DARK_DARKVISION", "tianxia.talent.dark.pure_darkness_pitch_black", "tianxia.talent.dark.pure_darkness_pitch_black"]))
    me2, foe2 = engine2.state.actors[ME], engine2.state.actors[AN]
    _do(engine2, "Shape Darkness: Pure Darkness")
    _do(engine2, "Darkness", at=(10, 6))
    assert zones.hidden_from(engine2, me2, foe2) is True
    assert zones.attack_mode(engine2, me2, foe2) == "DISADVANTAGE"
    _move(engine2, me2, (9, 6))  # 5 feet away, both inside
    assert zones.hidden_from(engine2, me2, foe2) is False and zones.hidden_from(engine2, foe2, me2) is True


def test_without_darkvision_the_darkness_blinds_its_own_maker_too():
    engine = _fight(_sheet([*DARK, "TAL_DARK_DARK_SLAUGHTER", "TAL_DARK_DARKVISION"]))  # Dark Slaughter is the starting Meld
    me, foe = engine.state.actors[ME], engine.state.actors[AN]
    assert senses.meld_of(engine, me) == "TAL_DARK_DARK_SLAUGHTER"
    assert senses.of(engine, me) == {}
    _do(engine, "Darkness", at=(10, 6))
    assert zones.attack_mode(engine, me, foe) == "DISADVANTAGE"


def test_blindsight_from_sight_beyond_sight_sees_the_hidden_and_through_darkness_and_ends_next_turn():
    sheet = _sheet(["tianxia.talent.the_hidden_eye.sight_beyond_sight_bonus_action_until_start_of_next_turn"], ["tianxia.aspect.the_hidden_eye"])
    engine = _fight(sheet, foe_at=(6, 6))
    me, foe = engine.state.actors[ME], engine.state.actors[AN]
    names = _names(engine)
    assert {"Sight Beyond Sight: Tremorsense", "Sight Beyond Sight: Blindsight (expend Martial Focus)"} <= names
    assert me.resources[FOCUS] == 1
    engine._apply_condition(foe, stealth.HIDDEN, "test", AN, expires_on="UNTIL_REMOVED", data={"stealth_total": 30})
    assert engine._attack_mode(me, foe) == "DISADVANTAGE"
    _do(engine, "Sight Beyond Sight: Blindsight (expend Martial Focus)")
    assert me.resources[FOCUS] == 0
    assert senses.of(engine, me) == {"blindsight": {"range_ft": 45}}  # CL 10-14 (Core): 45 feet
    assert engine._attack_mode(me, foe) == "NORMAL"  # it sees the hidden creature: no Disadvantage
    assert engine._attack_mode(foe, me) == "NORMAL"  # nor does the hidden one gain Advantage against it
    assert stealth.search(engine, me, 0, "test") == [AN]  # found with no roll
    assert stealth.hidden(foe) is None
    # At the start of its next turn the sense is gone.
    engine.state.round_number += 1
    _my_turn(engine)
    assert senses.of(engine, me) == {}


def test_tremorsense_pinpoints_a_hidden_creature_for_a_search_but_is_not_sight():
    sheet = _sheet(["tianxia.talent.the_hidden_eye.sight_beyond_sight_bonus_action_until_start_of_next_turn"], ["tianxia.aspect.the_hidden_eye"])
    engine = _fight(sheet, foe_at=(6, 6))
    me, foe = engine.state.actors[ME], engine.state.actors[AN]
    _do(engine, "Sight Beyond Sight: Tremorsense")
    engine._apply_condition(foe, stealth.HIDDEN, "test", AN, expires_on="UNTIL_REMOVED", data={"stealth_total": 30})
    assert engine._attack_mode(me, foe) == "DISADVANTAGE"  # "does not count as sight"
    assert stealth.search(engine, me, 0, "test") == [AN]
    far = _fight(sheet, foe_at=(15, 6))  # 60 feet away: outside even the CL 10-14 45-foot range
    _do(far, "Sight Beyond Sight: Tremorsense")
    far._apply_condition(far.state.actors[AN], stealth.HIDDEN, "test", AN, expires_on="UNTIL_REMOVED", data={"stealth_total": 99})
    assert far.state.actors[AN].entity_id not in stealth.search(far, far.state.actors[ME], 0, "test")  # out of range: a roll, and 99 is not met


def test_senses_come_from_aspects_path_features_and_martial_focus():
    sheet = _sheet(["BLOOD_BASE_BLOODSENSE", "tianxia.talent.the_hidden_eye.sovereign_awareness_stalker_evolutions#true_sight"], ["tianxia.aspect.blood", "tianxia.aspect.the_hidden_eye"],
                   path_and_subpath={"path_feature_record_ids": ["tianxia.path.qi_cultivation.feature.qi_sensing",
                                                                 "tianxia.path.spirit_awakening.feature.spiritual_sense"]})
    engine = _fight(sheet)
    me = engine.state.actors[ME]
    assert senses.of(engine, me) == {"bloodsense": {"range_ft": 60}, "qi_sensing": {"range_ft": 30}, "spiritual_sense": {"range_ft": 10},
                                     "truesight": {"range_ft": 120}}
    me.resources[FOCUS] = 0  # True Sight: "While you hold Martial Focus"
    assert "truesight" not in senses.of(engine, me)
    # A sense that depends on a state the table does not track stays a GM note. (Hundred Eyes Open was the example until rider lane
    # C7 tracked Open Eyes -- combat/ext/calamity_eyes.py grants its Blindsight -- so a still-untracked one is used.)
    assert senses.compile_grants(["tianxia.subpath.qi.abyssal_depths_cultivator.feature.tidal_resilience"], 14)["gm"]


# ENGPUSH71: Grave Sense's printed CL-scaled range rides the general sense grant
# (combat/rules/senses.json, read by senses._range at bundle compile) instead of
# staying a rider number nobody reads. The kind carries the printed limits (no
# sight, no pinpoint, no hidden detection); the direction/focus facts stay GM
# riders because the table tracks no death-sign source for this sense.
def test_engpush71_grave_sense_range_scales_by_cl_as_a_general_sense_grant():
    mechanic = json.loads((ROOT / "authority" / "Tianxia_Typed_Mechanics_Authority_R1.json").read_text(encoding="utf-8"))["mechanics"]["TAL_DEATH_GRAVE_SENSE"]
    assert mechanic["typing_status"] == "reviewed_final"
    assert mechanic["effects"] == []
    assert any("focus on one death-sign" in rider for rider in mechanic["riders"])

    kind = senses.rules()["kinds"]["grave_sense"]
    assert kind["sight"] is False
    assert not kind.get("pinpoints") and not kind.get("sees_hidden") and not kind.get("through")

    for cl, feet in ((1, 30), (9, 30), (10, 60), (14, 60), (15, 120), (20, 120)):
        bundle = senses.compile_grants(["TAL_DEATH_GRAVE_SENSE"], cl)
        rows = [row for row in bundle["rows"] if row["sense"] == "grave_sense"]
        assert len(rows) == 1 and rows[0]["range_ft"] == feet and rows[0]["when"] == "always"


def test_poison_sense_is_a_passive_information_sense_30_feet_and_60_at_core_formation():
    # ENGPUSH111: Bible 50_poison.md Poison Sense passively detects obvious poison within
    # 30 feet; the rules text raises the range to 60 feet at Core Formation Realm (CL 10+).
    # Like Bloodsense, the sense is the senses.json always grant: sight false, so it grants
    # no targeting sight and pinpoints nobody; the know-whether facts stay riders.
    talent = "tianxia.talent.poison.poison_sense"
    for cl, feet in ((1, 30), (9, 30), (10, 60), (20, 60)):
        assert senses.compile_grants([talent], cl)["rows"] == [
            {"feature_id": talent, "sense": "poison_sense", "range_ft": feet, "when": "always"}]
    assert senses.rules()["kinds"]["poison_sense"]["sight"] is False
    engine = _fight(_sheet([talent], ["tianxia.aspect.poison"]))
    me, foe = engine.state.actors[ME], engine.state.actors[AN]
    assert senses.of(engine, me) == {"poison_sense": {"range_ft": 60}}  # _sheet is CL 10
    assert senses.of(engine, foe) == {}
    assert not senses.pinpoints(engine, me, foe)


# ------------------------------------------------------------------------------------------------ 2. areas stop at walls
def _wall(engine, cells):
    """A wall drawn on the map (the grid's own blocked squares)."""
    engine.grid.blocked |= set(cells)
    engine.grid.opaque |= set(cells)
    engine._wall_base = None  # combat/zones.py sync_walls takes the map's walls from the grid again


def test_darkness_flows_around_a_corner_but_never_through_a_wall():
    def darkness(gap):
        engine = _fight(_sheet([*DARK]), foe_at=(14, 6))
        _wall(engine, [(12, y) for y in range(0, 20) if y != gap])  # a wall at x=12, with a gap at y=gap
        _do(engine, "Darkness", at=(10, 6))
        [zone] = zones.typed_zones(engine)
        return engine, zone, {(cell.x, cell.y) for cell in zone.affected_cells}

    engine, zone, cells = darkness(gap=None)
    assert zone.trigger_profile.get("spreads") is True
    assert (10, 6) in cells and (11, 6) in cells and (12, 6) not in cells and (13, 6) not in cells  # 15 feet, but through the wall
    engine, zone, cells = darkness(gap=7)
    assert (12, 7) in cells and (13, 6) in cells  # through the gap and round the corner, still within 15 feet of the center
    assert (12, 6) not in cells and not zones._inside(engine, engine.state.actors[AN], zone)


def test_a_aspect_does_not_reach_a_creature_behind_a_wall():
    from combat.typed_executor import _area_targets, area_cells

    engine = _fight(_sheet([*DARK]), foe_at=(12, 6))
    area = {"shape": "sphere", "size_ft": 20}
    foe = engine.state.actors[AN]
    assert [row.entity_id for row in _area_targets(engine, engine.state.actors[ME], Position(x=10, y=6), area)] == [AN]
    _wall(engine, [(11, y) for y in range(0, 20)])
    assert _area_targets(engine, engine.state.actors[ME], Position(x=10, y=6), area) == []
    cells = {(cell.x, cell.y) for cell in area_cells(engine, engine.state.actors[ME].position, Position(x=10, y=6), area)}
    assert (9, 6) in cells and (11, 6) not in cells and (12, 6) not in cells and foe.position.x == 12


# ------------------------------------------------------------------------------------------------ 3. walls
WEAPON = {"equipment": [{"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon.dao"}, {"item_id": "tianxia.mortal.weapon.shortbow"}]}}],
          "path_and_subpath": {"path_record_ids": ["tianxia.path.body_refining"]}}


def _earth_fight(**kw):
    return _fight(_sheet(["tianxia.talent.earth.raise_the_load_bearing_wall_the_grave_refuses_the_step"], ["tianxia.aspect.earth"], **WEAPON), **kw)


def _cast_wall(engine, name, at):
    _do(engine, name, at=at)
    return next(zone for zone in zones.typed_zones(engine) if zone.trigger_profile.get("wall"))


def test_a_wall_section_has_the_texts_ac_and_hit_points_and_breaks_open():
    from combat import effect_cover as docket_walls

    engine = _earth_fight(me_at=(3, 6), foe_at=(12, 6))
    me = engine.state.actors[ME]
    zone = _cast_wall(engine, "Raise the Load-Bearing Wall", (4, 6))  # its range is 5 feet
    row = docket_walls.stats(zone)
    assert row == {"ac": 15, "hp": 40, "scope": "section", "immune": ["POISON", "PSYCHIC"], "vulnerable": [], "resist_mundane": []}  # 20 + 2 x CL 10
    section = next(cell for cell in zone.affected_cells if (cell.x, cell.y) == (4, 6))
    engine.state.round_number += 1
    _my_turn(engine)
    names = [c.display_name for c in engine.legal_candidates() if c.display_name.startswith("Attack a wall section")]
    assert names and all(" at 4," in name for name in names)  # only the sections within its reach
    docket_walls._damage(engine, zone, section, 39, "test", "SLASHING")
    assert docket_walls.hit_points_left(zone, section) == 1 and (4, 6) in engine.grid.blocked
    docket_walls._damage(engine, zone, section, 1, "test", "SLASHING")
    assert (4, 6) not in {(cell.x, cell.y) for cell in zone.affected_cells} and (4, 6) not in engine.grid.blocked  # broken open
    assert zone.active and len(zone.affected_cells) == 5


def test_attacking_a_wall_rolls_against_its_ac_and_a_whole_wall_ends_at_zero():
    from combat import effect_cover as docket_walls

    engine = _fight(_sheet(["tianxia.talent.magma.volcanic_control_siege_arts#lava_wall"], ["tianxia.aspect.magma"], **WEAPON), me_at=(3, 6), foe_at=(14, 6))
    zone = _cast_wall(engine, "Lava Wall", (5, 6))
    row = docket_walls.stats(zone)
    assert (row["ac"], row["hp"], row["scope"]) == (15, 100, "wall") and "FIRE" in row["immune"]
    engine.state.round_number += 1
    _my_turn(engine)
    engine.state.actors[ME].position = Position(x=4, y=6)
    before = len(engine.events)
    _do(engine, "Attack a wall section", at=(5, 6))
    rolled = [event for event in engine.events[before:] if event.event_type == "CHECK_ROLLED"]
    assert rolled and rolled[0].payload["check"] == "Attack on a wall section" and rolled[0].payload["dc"] == 15
    taken = int(zone.trigger_profile.get("wall_damage") or 0)
    if rolled[0].payload["success"]:
        assert taken > 0  # halved: "Resistance to nonmagical damage" (a mundane dao)
    docket_walls._damage(engine, zone, zone.affected_cells[0], 100, "test", "BLUDGEONING")
    assert not zone.active  # the wall is destroyed: it ends (and leaves Obsidian Terrain)
    assert any(row_.trigger_profile.get("name") == "Obsidian Terrain" for row_ in zones.typed_zones(engine))


def test_three_quarters_cover_behind_a_dune_wall_and_half_behind_a_humble_wall():
    engine = _fight(_sheet(["tianxia.talent.sand.glass_burial_mirage_arts#dune_wall", "TAL_EARTH_HUMBLE_WALL"], ["tianxia.aspect.sand", "tianxia.aspect.earth"], **WEAPON),
                    me_at=(3, 6), foe_at=(10, 6))
    me, foe = engine.state.actors[ME], engine.state.actors[AN]
    assert engine._cover_bonus_actor_to_actor(me, foe) == 0
    _cast_wall(engine, "Dune Wall", (6, 6))
    assert engine._cover_bonus_actor_to_actor(me, foe) == 5
    assert engine._cover_bonus_actor_to_actor(foe, me) == 5


def test_the_player_lays_out_a_walls_direction_and_bend():
    engine = _earth_fight(me_at=(3, 6), foe_at=(14, 6))
    me = engine.state.actors[ME]
    assert "Clear wall points" not in _names(engine)
    _do(engine, "Wall point", at=(4, 9))   # from the aim point down to (4,9) ...
    _do(engine, "Wall point", at=(9, 9))   # ... then along to (9,9)
    assert zones.wall_plan(me) == [(4, 9), (9, 9)]
    zone = _cast_wall(engine, "Raise the Load-Bearing Wall", (4, 6))
    cells = [(cell.x, cell.y) for cell in zone.affected_cells]
    assert cells == [(4, 6), (4, 7), (4, 8), (4, 9), (5, 9), (6, 9)]  # six sections, bending at (4,9)
    assert zones.wall_plan(me) == []  # used up


def test_the_ai_raises_a_wall_between_itself_and_enemies_when_hurt():
    engine = _fight(_sheet(["tianxia.talent.magma.volcanic_control_siege_arts#lava_wall"], ["tianxia.aspect.magma"], **WEAPON), me_at=(3, 6), foe_at=(12, 6))
    me = engine.state.actors[ME]
    walls = lambda: [c for c in engine.legal_candidates() if c.display_name.startswith("Lava Wall")]  # noqa: E731
    assert not any(c.metadata.get("tactical_wall") for c in walls())  # healthy, one enemy: it fights
    me.current_hp = me.maximum_hp // 2
    tactical = [c for c in walls() if c.metadata.get("tactical_wall")]
    assert 1 <= len(tactical) <= 3 and all(not c.metadata.get("empty_area") and c.metadata["expected_damage"] == 8 for c in tactical)
    from combat.gate4_context import build_decision_context
    from combat.gate4_policy import PolicyLibrary
    from combat import placement_menu

    context = build_decision_context(engine, PolicyLibrary(ROOT).fallback(), for_ai=True)
    # The lazy placement menus (0b7a87b0) give the AI one square-picking root per ability and
    # origin, exactly as the table does; every aim stays reachable through the picker.
    roots = [c for c in context.legal_candidates if (c.metadata or {}).get("placement_picker")]
    aims = [aim for root in roots for aim in placement_menu.cells(engine, root)]
    assert {c.candidate_id for c in tactical} <= {c.candidate_id for c in aims}


# ------------------------------------------------------------------------------------------------ 4. ground from a blow, auras
def _ctx(engine, action_name=None):
    from combat import typed_executor

    me, foe = engine.state.actors[ME], engine.state.actors[AN]
    action = next(row for row in engine.action_catalog.values() if row.owner_id == ME and (action_name is None or row.display_name == action_name))
    return typed_executor.Context(engine, me, action, None, dict(action.parameters.get("typed") or {}), [foe], foe, {})


def test_hungry_flame_is_an_augment_on_ignite_against_a_kindled_target_and_a_kill_leaves_fire_terrain():
    from combat import typed_executor

    engine = _fight(_sheet(["FIRE_BASE_IGNITE", "tianxia.talent.fire.hungry_flame_ignite_augment"], ["tianxia.aspect.fire"]), foe_at=(6, 6), second_foe=(15, 15))
    variant = next(row for row in engine.action_catalog.values() if row.display_name == "Ignite: Bonus vs Kindled + Hungry Flame")
    base = next(row for row in engine.action_catalog.values() if row.display_name == "Ignite: Bonus vs Kindled")
    assert dict(variant.costs).get(QI, 0) == dict(base.costs).get(QI, 0) + 1  # "Cost: +1 CP"
    on_hit = next(e for e in variant.parameters["typed"]["effects"] if e["type"] == "attack")["on_hit"]
    assert any(e["type"] == "if_target" and e["condition"] == "kindled" for e in on_hit)
    foe = engine.state.actors[AN]
    ctx = _ctx(engine, "Ignite: Bonus vs Kindled + Hungry Flame")
    hungry = next(e for e in on_hit if e["type"] == "if_target")
    hp = foe.current_hp
    typed_executor.run_effects(ctx, [hungry])
    assert foe.current_hp == hp  # not Kindled: nothing
    engine._apply_condition(foe, "condition:typed.kindled", "test", ME, expires_on="UNTIL_REMOVED")
    foe.current_hp = 1
    typed_executor.run_effects(ctx, [hungry])
    assert foe.current_hp == 0
    [fire] = [zone for zone in zones.typed_zones(engine) if zone.trigger_profile.get("name") == "Fire Terrain"]
    assert [(c.x, c.y) for c in fire.affected_cells] == [(6, 6)] and fire.duration_rounds == 1


def test_a_patch_of_difficult_terrain_made_by_a_blow_stops_at_walls():
    from combat import typed_executor

    engine = _fight(_sheet(["TAL_BERSERKER_BATTER", "tianxia.talent.berserker.heaven_shaking_batter_exertion_ruin"], ["tianxia.aspect.berserker"], **WEAPON), foe_at=(10, 6))
    _wall(engine, [(12, y) for y in range(0, 20)])
    typed_executor.run_effects(_ctx(engine), [{"type": "terrain_patch", "difficult": "all", "radius_ft": 10, "name": "Shaken ground"}])
    [patch] = [zone for zone in zones.typed_zones(engine) if zone.trigger_profile.get("name") == "Shaken ground"]
    cells = {(c.x, c.y) for c in patch.affected_cells}
    assert (10, 6) in cells and (8, 6) in cells and (11, 6) in cells and (12, 6) not in cells and patch.duration_rounds is None
    assert (8, 6) in zones.difficult_cells(engine, engine.state.actors[ME])


# ------------------------------------------------------------------------------------------------ 5. Reaction Forged Techniques
def _forged(name, form, talent, augments=(), trigger=None):
    return {"name": name, "technique_id": f"forged.{name}", "action_type": "reaction", "base_form": {"form_id": form, "display_name": form.title()},
            "primary_aspect_effect": {"talent_id": talent}, "augments": [{"augment_id": row} for row in augments], "drawbacks": [],
            "cp_cost": {"final": 3}, **({"trigger": trigger} if trigger else {})}


def test_a_counter_expressing_a_reaction_runs_on_that_reactions_trigger_and_others_wait_for_a_trigger():
    sheet = _sheet(["tianxia.talent.air.arrow_turning_breath_guard", "tianxia.talent.death.withering_field_corpse_explosion"], ["tianxia.aspect.air", "tianxia.aspect.death"],
                   forged_techniques=[_forged("Arrow-Turning Counter", "counter", "tianxia.talent.air.arrow_turning_breath_guard", ["minor_hindrance"]),
                                      _forged("Death Counter", "counter", "tianxia.talent.death.withering_field_corpse_explosion"),
                                      _forged("Written Counter", "counter", "tianxia.talent.death.withering_field_corpse_explosion", trigger="When a creature within 60 feet of you hits you with an attack")])
    bundle = compile_character(sheet, actor_id=ME)
    rows = {row["name"]: row for row in bundle["typed_reactions"]}
    counter = rows["Arrow-Turning Counter"]
    assert counter["kind"] == "ally_hit" and counter.get("forged") and counter["costs"] == [{"resource_id": QI, "amount": 3}]
    assert [e["type"] for e in counter["effects"]][:1] == ["damage_modifier"]  # what Arrow-Turning Breath prints
    assert any(e["type"] == "save" for e in counter["effects"])  # the Minor Hindrance augment, behind its save
    assert "Death Counter" in bundle["diagnostics"]["skipped"]["reaction"]  # no trigger on the record: the GM's
    assert rows["Written Counter"]["kind"] == "hit"  # a trigger written on the record


# ------------------------------------------------------------------------------------------------ 6. gear dropped mid-turn
def test_dropping_or_picking_up_gear_mid_turn_changes_the_movement_left_at_once():
    from tests import test_carry

    bundle = compile_character(test_carry._sheet(), actor_id=test_carry.ME)
    engine = test_carry._fight(bundle)
    me = engine.state.actors[test_carry.ME]
    assert me.movement_remaining_ft == 5  # over capacity: 5 feet
    test_carry._do(engine, "Drop Explorer's Pack")
    assert me.movement_remaining_ft == 30  # 25 more at once, not from next turn
    assert engine.events[-1].event_type == "MOVEMENT_GRANTED" and engine.events[-1].payload["distance_ft"] == 25
    me.movement_remaining_ft = 10  # it walks 20 feet ...
    test_carry._do(engine, "Pick up Explorer's Pack")
    assert me.movement_remaining_ft == 0  # ... and picking the pack up again leaves none (never below zero)


# ------------------------------------------------------------------------------------------------ 7. Dreamscape and Fragrance
def test_dreamscape_is_an_area_its_talents_shape():
    engine = _fight(_sheet(["DREAMS_BASE_DREAMSCAPE", "tianxia.talent.dreams.half_waking_haze_1_cp", "tianxia.talent.dreams.lucid_veil_shared_dream_memory_garden"], ["tianxia.aspect.dreams"]))
    me, foe = engine.state.actors[ME], engine.state.actors[AN]
    assert {"Shape Dreamscape: Half-Waking Haze", "Shape Dreamscape: Lucid Veil", "Shape Dreamscape: plain Dreamscape"} <= _names(engine)
    _do(engine, "Shape Dreamscape: Half-Waking Haze")
    qi = me.resources[QI]
    before = len(engine.events)
    _do(engine, "Dreamscape", at=(10, 6))
    [zone] = zones.typed_zones(engine)
    assert zone.trigger_profile["name"] == "Dreamscape" and zone.trigger_profile["talents"] == ["Half-Waking Haze"] and zone.concentration_link
    assert me.resources[QI] == qi - 1  # "Cost: 1 CP"
    assert zones._inside(engine, foe, zone)
    engine.state.round_number += 1
    zones.on_turn_start(engine, foe)  # "starting its turn inside makes a Wisdom saving throw"
    assert any(e.event_type == "SAVE_ROLLED" for e in engine.events[before:])


def test_court_of_the_half_waking_moon_zone_save_branches():
    # Bible 19_dreams.md:97-100: enemies starting their turn inside the Court save (Wisdom) or take
    # 3d8 Psychic damage and become Drowsy; a success takes half damage and does not become Drowsy.
    sheet = _sheet(["tianxia.talent.dreams.court_of_the_half_waking_moon_dreams_domain"], ["tianxia.aspect.dreams"])
    for bonus, expect_drowsy in ((-100, True), (100, False)):
        engine = _fight(sheet, foe_at=(6, 6), seed="ODRC34-COURT")
        foe = engine.state.actors[AN]
        candidate = next(c for c in engine.legal_candidates() if "Half-Waking Moon" in c.display_name)
        engine.execute_intent(ActionIntent(intent_id="court", decision_id=candidate.decision_id,
                                           candidate_id=candidate.candidate_id, state_version=candidate.state_version,
                                           actor_id=candidate.actor_id, target_ids=candidate.target_ids,
                                           destination=candidate.destination))
        [zone] = zones.typed_zones(engine)
        assert zones._inside(engine, foe, zone)
        foe.saving_throws["WIS"] = bonus
        engine.state.round_number += 1
        before = len(engine.events)
        zones.on_turn_start(engine, foe)
        committed = [e for e in engine.events[before:]
                     if e.event_type == "DAMAGE_COMMITTED" and AN in (e.target_ids or ())]
        assert committed and sum(int(e.payload.get("hp_damage") or 0) for e in committed) > 0
        assert any(c.condition_id == "condition:typed.drowsy" for c in foe.conditions.values()) == expect_drowsy


# ------------------------------------------------------------------------------------------------ 8. one of a kind, and two for Focus
def test_counter_talents_are_one_per_counterstrike_not_all_at_once():
    bundle = compile_character(_sheet(["RETRIBUTION_BASE_COUNTERSTRIKE", "tianxia.talent.retribution.counter_talents_apply_1_to_a_prepared_counterstrike#haymaker", "tianxia.talent.retribution.counter_talents_apply_1_to_a_prepared_counterstrike#terrifying_hook"],
                                      ["tianxia.aspect.retribution"], **WEAPON), actor_id=ME)
    names = {row["display_name"] for row in bundle["action_catalog"] if row["display_name"].startswith("Counterstrike")}
    assert {"Counterstrike", "Counterstrike + Haymaker", "Counterstrike + Terrifying Hook"} <= names
    rows = {row["name"]: row for row in bundle["modifiers"]}
    assert rows["Haymaker"]["applied"] == [] and rows["Terrifying Hook"]["applied"] == []  # a choice each, never both at once


def test_layered_bouquet_offers_two_fragrance_talents_at_both_costs_plus_its_own():
    engine = _fight(_sheet(["TAL_FLOWERS_FRAGRANT_VEIL", "tianxia.talent.flowers.soporific_pollen_2_cp", "tianxia.talent.flowers.poison_blossom_beguiling_perfume_fragrances", "tianxia.talent.flowers.fragrant_mirage_layered_bouquet_traveling_garden"],
                           ["tianxia.aspect.flowers"]))
    shapes = {row.display_name: row.parameters.get("shape_costs") for row in engine.action_catalog.values() if row.display_name.startswith("Shape Fragrance")}
    pair = next(name for name in shapes if "Beguiling Perfume" in name and "Soporific Pollen" in name)
    assert shapes[pair] == {QI: 8}  # 4 + 2 + Layered Bouquet's 2
    assert not any("+ Layered Bouquet" in row.display_name for row in engine.action_catalog.values())
    me = engine.state.actors[ME]
    _do(engine, pair)
    qi = me.resources[QI]
    _do(engine, "Fragrance", at=(10, 6))
    [zone] = zones.typed_zones(engine)
    assert sorted(zone.trigger_profile["talents"]) == ["Beguiling Perfume", "Soporific Pollen"] and me.resources[QI] == qi - 8


# ZONEPAIR1: the pairing is typed data on the augment's own reviewed row (``zone_pair``), never read from its printed
# text. The other wording used below is a synthetic sentence that matches none of the old printed-text patterns, so the
# choices prove they come from the typed row alone. Helpers and the Pitch Black cases sit with these Layered Bouquet
# ones: the file they used to live in (tests/test_darkness_and_stealth.py) was retired to reference/ on main.
FRAGRANCE, LAYERED_BOUQUET = "FLOWERS_BASE_FRAGRANCE", "tianxia.talent.flowers.fragrant_mirage_layered_bouquet_traveling_garden"
POLLEN, PERFUME = "tianxia.talent.flowers.soporific_pollen_2_cp", "tianxia.talent.flowers.poison_blossom_beguiling_perfume_fragrances#beguiling_perfume"
DARKNESS, PITCH_BLACK = "DARK_BASE_DARKNESS", "tianxia.talent.dark.pure_darkness_pitch_black#pitch_black"
PURE, NUMBING, HUNGRY = "tianxia.talent.dark.pure_darkness_pitch_black#pure_darkness", "TAL_DARK_NUMBING_DARKNESS", "TAL_DARK_HUNGRY_DARKNESS"
# Synthetic wordings matching none of the patterns the old printed-text pairing used ("Apply X in addition to one
# other Y talent", "Apply two X talents to one Y instead of one", "Cost: +N CP"): the pairs must survive these.
BOUQUET_WORDING = "### Layered Bouquet - Fragrance Augment\nStack two different Fragrance talents into one cloud for 2 extra CP."
PITCH_WORDING = "### Pitch Black - Augment\nPair Pure Darkness with one other Darkness talent in the same area for 1 CP."


def reworded(tmp_path, monkeypatch, mechanic_id: str, sentence: str) -> None:
    """Replace the talent's printed rules text via status_text.RULES_TEXT_PATH. The compiler
    is not patched; the printed text is the only display source."""
    folder = tmp_path / "reworded"
    folder.mkdir(exist_ok=True)
    use_printed_rules_file(folder, monkeypatch, {**factory_compiler._rules_text(), mechanic_id: sentence})
    assert factory_compiler._rules_text().get(mechanic_id) == sentence


def shape_rows(engine, family: str) -> list[tuple]:
    """Every way this fight lets one kind of area be shaped: (name, id, talents, price), in a fixed order."""
    return sorted((row.display_name, row.source_definition_id, tuple(row.parameters["shape_talents"]),
                   tuple(sorted(row.parameters["shape_costs"].items())))
                  for row in engine.action_catalog.values() if row.parameters.get("zone_shape") == family)


def shape_offers(engine, family: str) -> dict[str, str]:
    """Raw engine shape candidates, before controller filtering: candidate id by row id."""
    return {candidate.source_definition_id: candidate.candidate_id for candidate in engine.legal_candidates()
            if getattr(engine.action_catalog.get(candidate.source_definition_id), "parameters", {}).get("zone_shape") == family}


def shape_pairs(rows: list[tuple]) -> dict[tuple, tuple]:
    """The two-talent choices among ``shape_rows``: (id, price) by the two talents."""
    return {talents: (source, costs) for _name, source, talents, costs in rows if len(talents) == 2}


def compiled_pair(sheet: dict, actor_id: str, family: str):
    """The pairing compiled into this character's area of one kind (the "pair" of its zone_spec)."""
    specs = [(row["parameters"].get("typed") or {}).get("zone_spec") or {}
             for row in compile_character(sheet, actor_id=actor_id)["action_catalog"]]
    return next(spec for spec in specs if spec.get("family") == family)["pair"]


def _install(root, project, sheet):
    """The portable character sheet a factory match is built from."""
    folder = root / "portable_characters" / project
    folder.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(folder / "current.zip", "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("Tianxia_Owner_Character_Sheet_v1.json", json.dumps(sheet))


def table_fight(root, sheet: dict, mode: str):
    """A real table fight for ``sheet`` with both fighters under one control mode, at its fighter's turn."""
    from combat.gate5_service import CombatService, FACTORY_ACTOR_PREFIX

    actor, foe = FACTORY_ACTOR_PREFIX + "shaper", FACTORY_ACTOR_PREFIX + "foe"
    # Start with the shaper in the saved initiative order, without mutating the loaded fight.
    stats = {**sheet["ability_scores_and_statistics"], "initiative": {"bonus": 100}}
    _install(root, "shaper", {**sheet, "ability_scores_and_statistics": stats})
    _install(root, "foe", SHEET)
    combat = CombatService(ROOT, root)
    mid = combat.create_factory_match(project_ids=["shaper"], opponent_actor_ids=[foe], match_seed="ZONEPAIR1",
                                      control_modes={actor: mode, foe: mode})["match_id"]
    session = combat._load_session(mid)  # the live table session; a commit must go through it
    engine = session.engine
    assert engine.typed_control_modes.get(actor) == mode
    assert engine.state.current_actor_id == actor
    return mid, actor, session


def shape_intent(engine, actor: str, source: str) -> ActionIntent:
    candidate = next(c for c in engine.legal_candidates() if c.source_definition_id == source)
    return ActionIntent(intent_id="shape", decision_id=candidate.decision_id, candidate_id=candidate.candidate_id,
                        state_version=candidate.state_version, actor_id=actor, target_ids=candidate.target_ids,
                        destination=candidate.destination)


def _bouquet_sheet() -> dict:
    return _sheet(["TAL_FLOWERS_FRAGRANT_VEIL", POLLEN, PERFUME, LAYERED_BOUQUET], ["tianxia.aspect.flowers"])


def _dark_sheet() -> dict:
    return _sheet(["DARK_BASE_DARKNESS", NUMBING, PURE, PITCH_BLACK, HUNGRY], ["tianxia.aspect.dark"])


def _bouquet_pairs(rows: list[tuple]) -> dict[tuple, tuple]:
    """The two-talent Fragrance choices, checked to be every two different talents the Fragrance can carry, once each."""
    singles = [talents[0] for _name, _source, talents, _costs in rows if len(talents) == 1]
    pairs = shape_pairs(rows)
    assert {POLLEN, PERFUME} <= set(singles) and len(set(singles)) == len(singles)
    assert {frozenset(talents) for talents in pairs} == {frozenset((first, second)) for first in singles for second in singles if first != second}
    assert len({frozenset(talents) for talents in pairs}) == len(pairs) and all(len(set(talents)) == 2 for talents in pairs)
    return pairs


def test_layered_bouquet_pairs_do_not_depend_on_how_its_text_is_worded(tmp_path, monkeypatch):
    """The same choices at the same candidate ids and prices once Layered Bouquet's rules text and player text are a
    synthetic wording matching none of the old patterns. Before ZONEPAIR1 the pairs and their 2 CP were found by
    matching the older wording, so this lost every pair."""
    printed = _fight(_bouquet_sheet())
    rows, offers = shape_rows(printed, FRAGRANCE), shape_offers(printed, FRAGRANCE)
    pairs = _bouquet_pairs(rows)
    both = next(talents for talents in pairs if set(talents) == {POLLEN, PERFUME})
    assert pairs[both][1] == ((QI, 8),)  # 4 + 2 + Layered Bouquet's 2
    assert {source for source, _costs in pairs.values()} <= set(offers)
    reworded(tmp_path, monkeypatch, LAYERED_BOUQUET, BOUQUET_WORDING)
    other = _fight(_bouquet_sheet())
    assert shape_rows(other, FRAGRANCE) == rows and shape_offers(other, FRAGRANCE) == offers
    assert compiled_pair(_bouquet_sheet(), ME, FRAGRANCE) == {"via": LAYERED_BOUQUET, "any": True, "costs": [[QI, 2]]}


def test_layered_bouquet_never_applies_the_same_fragrance_talent_twice():
    """The control: one talent twice is not among the choices, and asking for it anyway is refused and changes nothing."""
    engine = _fight(_bouquet_sheet())
    me = engine.state.actors[ME]
    rows = shape_rows(engine, FRAGRANCE)
    _bouquet_pairs(rows)
    single = next(source for _name, source, talents, _costs in rows if talents == (POLLEN,))
    twice = single.rsplit(".", 1)[0] + "." + hashlib.sha256(f"{POLLEN}|{POLLEN}".encode()).hexdigest()[:8]  # the id that choice would have
    assert twice not in engine.action_catalog
    real = next(c for c in engine.legal_candidates() if c.source_definition_id == single)
    forged = engine._candidate(real.kind, me, twice, "Shape Fragrance: one talent twice", target_ids=real.target_ids)
    qi, events = me.resources[QI], len(engine.events)
    with pytest.raises(CombatGate1Error) as refused:
        engine.execute_intent(ActionIntent(intent_id="twice", decision_id=forged.decision_id, candidate_id=forged.candidate_id,
                                           state_version=forged.state_version, actor_id=ME, target_ids=forged.target_ids,
                                           destination=forged.destination))
    assert refused.value.diagnostic.code == "GATE2_STALE_OR_ILLEGAL_CANDIDATE"
    assert zones.shaping_of(me, FRAGRANCE) is None and me.resources[QI] == qi and len(engine.events) == events


def test_layered_bouquet_shape_rows_and_raw_offers_match_across_controls_and_player_pick_survives_reload(tmp_path, monkeypatch):
    """Player- and AI-controlled fights with the synthetic wording build the same shape rows and raw offer row IDs as
    the printed-text fight. Reloading the player fight keeps the shape rows, raw offer row IDs, and the journaled pick."""
    from combat.gate5_service import CombatService

    _mid, _actor, printed = table_fight(tmp_path / "printed", _bouquet_sheet(), "MANUAL")
    rows, offers = shape_rows(printed.engine, FRAGRANCE), sorted(shape_offers(printed.engine, FRAGRANCE))
    pairs = _bouquet_pairs(rows)
    assert {source for source, _costs in pairs.values()} <= set(offers)
    reworded(tmp_path, monkeypatch, LAYERED_BOUQUET, BOUQUET_WORDING)
    mid, actor, session = table_fight(tmp_path / "player", _bouquet_sheet(), "MANUAL")
    _mid, _actor, ai = table_fight(tmp_path / "ai", _bouquet_sheet(), "LOCAL_AUTO")
    for engine in (session.engine, ai.engine):
        assert shape_rows(engine, FRAGRANCE) == rows and sorted(shape_offers(engine, FRAGRANCE)) == offers
    engine = session.engine
    both = next(talents for talents in pairs if set(talents) == {POLLEN, PERFUME})
    session.mechanical.execute_intent(shape_intent(engine, actor, pairs[both][0]))
    assert zones.shaping_of(engine.state.actors[actor], FRAGRANCE) == list(both)
    offered = sorted(shape_offers(engine, FRAGRANCE))
    fresh = CombatService(ROOT, tmp_path / "player")._load_session(mid).engine
    assert shape_rows(fresh, FRAGRANCE) == rows and sorted(shape_offers(fresh, FRAGRANCE)) == offered
    assert zones.shaping_of(fresh.state.actors[actor], FRAGRANCE) == list(both)


def test_pitch_black_pairs_do_not_depend_on_how_its_text_is_worded(tmp_path, monkeypatch):
    """Shape choices keep their candidate ids and prices when a synthetic wording replaces the rules and reviewed
    wording. Before ZONEPAIR1 the older wording was used to find the pairing, so this lost both pairs."""
    printed = _fight(_dark_sheet())
    rows, offers = shape_rows(printed, DARKNESS), shape_offers(printed, DARKNESS)
    pairs = shape_pairs(rows)
    assert {(PURE, NUMBING), (PURE, HUNGRY)} <= set(pairs) and all(talents[0] == PURE for talents in pairs)
    assert pairs[(PURE, NUMBING)][1] == ((QI, 1),)  # Pitch Black's 1 CP
    assert {source for source, _costs in pairs.values()} <= set(offers)
    reworded(tmp_path, monkeypatch, PITCH_BLACK, PITCH_WORDING)
    other = _fight(_dark_sheet())
    assert shape_rows(other, DARKNESS) == rows and shape_offers(other, DARKNESS) == offers
    assert compiled_pair(_dark_sheet(), ME, DARKNESS) == {"with": PURE, "via": PITCH_BLACK, "costs": [[QI, 1]]}


def test_pitch_black_makes_no_pair_without_pure_darkness():
    """The control: the talent Pitch Black's row names is not owned, so there is nothing to pair."""
    sheet = _dark_sheet()
    sheet["aspects_and_talents"]["learned_talent_record_ids"].remove(PURE)
    catalog = compile_character(sheet, actor_id=ME)["action_catalog"]
    shapes = {tuple(row["parameters"]["shape_talents"]) for row in catalog if row["parameters"].get("zone_shape") == DARKNESS}
    assert {(), (NUMBING,), (HUNGRY,)} <= shapes and not any(len(talents) > 1 or PURE in talents for talents in shapes)
    assert compiled_pair(sheet, ME, DARKNESS) is None


def test_pitch_black_shape_rows_and_raw_offers_match_across_controls_and_player_pick_survives_reload(tmp_path, monkeypatch):
    """Player- and AI-controlled fights with the synthetic wording build the same shape rows and raw offers as the
    printed-text fight. Reloading the player fight keeps those rows, raw offers, and the journaled pick."""
    from combat.gate5_service import CombatService

    _mid, _actor, printed = table_fight(tmp_path / "printed", _dark_sheet(), "MANUAL")
    rows, offers = shape_rows(printed.engine, DARKNESS), sorted(shape_offers(printed.engine, DARKNESS))
    pairs = shape_pairs(rows)
    assert {(PURE, NUMBING), (PURE, HUNGRY)} <= set(pairs) and {source for source, _costs in pairs.values()} <= set(offers)
    reworded(tmp_path, monkeypatch, PITCH_BLACK, PITCH_WORDING)
    mid, actor, session = table_fight(tmp_path / "player", _dark_sheet(), "MANUAL")
    _mid, _actor, ai = table_fight(tmp_path / "ai", _dark_sheet(), "LOCAL_AUTO")
    for engine in (session.engine, ai.engine):
        assert shape_rows(engine, DARKNESS) == rows and sorted(shape_offers(engine, DARKNESS)) == offers
    engine = session.engine
    session.mechanical.execute_intent(shape_intent(engine, actor, pairs[(PURE, NUMBING)][0]))
    assert zones.shaping_of(engine.state.actors[actor], DARKNESS) == [PURE, NUMBING]
    offered = sorted(shape_offers(engine, DARKNESS))
    fresh = CombatService(ROOT, tmp_path / "player")._load_session(mid).engine
    assert shape_rows(fresh, DARKNESS) == rows and sorted(shape_offers(fresh, DARKNESS)) == offered
    assert zones.shaping_of(fresh.state.actors[actor], DARKNESS) == [PURE, NUMBING]


# ------------------------------------------------------------------------------------------------ 9. reviewed category rows
def test_distracting_blades_stops_opportunity_attacks_instead_of_making_another_attack():
    from combat import typed_reactions

    bundle = compile_character(_sheet(["tianxia.talent.the_piercing_needle.exploit_talents_apply_1_exploit_per_fatal_thrust#distracting_blades", "tianxia.talent.the_piercing_needle.exploit_talents_apply_1_exploit_per_fatal_thrust#ankle_strike"], ["tianxia.aspect.the_piercing_needle"], **WEAPON), actor_id=ME)
    exploits = next(row for row in bundle["typed_passives"] if row["block"] == "exploits")["options"]
    blades = next(row for row in exploits if row["name"] == "Distracting Blades")
    assert [e["type"] for e in blades["effects"]] == ["condition"] and blades["effects"][0]["condition"] == "no_opportunity_attacks"
