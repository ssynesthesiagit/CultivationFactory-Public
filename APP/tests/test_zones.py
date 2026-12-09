"""Areas an ability leaves on the map (owner 2026-09-27 playtest: Ashfall "had nothing under it"; "we need a visual
layer to show terrain effects"): Ashfall's Ash Terrain, and an Ashfall talent that fires on a foe entering it or
starting its turn inside (combat/zones.py, combat/rules/terrain.json)."""

from pathlib import Path
from types import SimpleNamespace
import copy
import json

import pytest

from combat import factory_compiler as c
from combat import zones
from combat.factory_compiler import _zone_spec, compile_character
from combat.gate2_engine import Gate2Engine
from combat.gate2_runtime_content import AN
from combat.gate2_runtime_models import ActionDefinition, ActionIntent, Position
from tests.auto_worker1_support import LEFT, RIGHT, act, fight, reload, settle
from tests.test_auto_support import SHEET

ROOT = Path(__file__).resolve().parents[1]
OWNER = "actor:factory.ashen"


def _engine() -> Gate2Engine:
    bundle = compile_character(SHEET, actor_id=OWNER)
    engine = Gate2Engine(ROOT, match_seed="ZONES", typed_bundles=(bundle,),
                       roster_setup={"primary_actor_ids": [OWNER, AN], "team_by_actor": {OWNER: "team:a", AN: "team:b"},
                                     "starting_positions": {OWNER: {"x": 3, "y": 6}, AN: {"x": 14, "y": 6}}})
    engine.typed_control_modes = {OWNER: "LOCAL_AUTO"}  # these tests exercise the AI's unchosen shape
    return engine


def _cast(engine: Gate2Engine, suffix: str, at: Position) -> None:
    engine.state.current_slot_index = engine.state.initiative_order.index(OWNER)
    engine.state.current_actor_id = OWNER
    engine._system_start_turn()
    candidate = next(c for c in engine.legal_candidates()
                     if c.display_name.startswith(suffix) and c.destination is not None and (c.destination.x, c.destination.y) == (at.x, at.y))
    engine.execute_intent(ActionIntent(intent_id="cast", decision_id=candidate.decision_id, candidate_id=candidate.candidate_id,
                                       state_version=candidate.state_version, actor_id=OWNER, target_ids=candidate.target_ids,
                                       destination=candidate.destination))


def test_ashfall_leaves_ash_terrain_that_ends_with_its_concentration():
    engine = _engine()
    _cast(engine, "Ashfall", Position(x=13, y=6))  # carries Soot in the Lungs by default (its only talent)
    [zone] = zones.typed_zones(engine)
    profile = zone.trigger_profile
    assert profile["name"] == "Ashfall" and profile["terrain"] == ["ash terrain"] and profile["visual"]["material"] == "ash"
    assert Position(x=13, y=9) in zone.affected_cells and Position(x=13, y=10) not in zone.affected_cells  # a 15-foot radius
    foe = engine.state.actors[AN]
    assert (13, 6) in zones.difficult_cells(engine, foe) and not zones.difficult_cells(engine, engine.state.actors[OWNER])
    engine._end_concentration(engine.state.actors[OWNER], "TEST")
    assert not zones.typed_zones(engine)


def test_a_foe_entering_or_starting_its_turn_inside_meets_soot_in_the_lungs_once_a_turn():
    engine = _engine()
    _cast(engine, "Ashfall", Position(x=13, y=6))  # carries Soot in the Lungs by default (its only talent)
    foe = engine.state.actors[AN]
    [zone] = zones.typed_zones(engine)
    start, foe.position = Position(x=20, y=6), Position(x=13, y=6)
    soot = lambda: [e for e in engine.events if e.event_type == "PASSIVE_TRIGGERED" and e.payload.get("trigger") == "Soot in the Lungs"]  # noqa: E731
    through = lambda: [e for e in engine.events if e.event_type == "PASSIVE_TRIGGERED" and e.payload.get("moment") == "move_through"]  # noqa: E731
    zones.on_moved(engine, foe, start, foe.position)  # entering (a CON save against DC 30), and 35 feet through Ash Terrain
    assert len(soot()) == 1 and len(through()) == 1
    zones.on_moved(engine, foe, Position(x=20, y=6), foe.position)  # again this turn: nothing more
    assert len(soot()) == 1 and len(through()) == 1
    assert any(c.condition_id.endswith(".smothered") for c in foe.conditions.values())  # DC 30 fails
    assert zone.active


def test_deferred_entry_is_opt_in_and_does_not_move_the_creature_back():
    """A delayed entry can use its endpoint while ordinary callers still check the live square."""
    engine = _engine()
    _cast(engine, "Ashfall", Position(x=13, y=6))
    foe = engine.state.actors[AN]
    start, endpoint = Position(x=20, y=6), Position(x=13, y=6)
    foe.position = Position(x=20, y=5)  # a later effect has already placed it outside
    live = foe.position
    sequence = engine.events[-1].sequence

    zones.on_moved(engine, foe, start, endpoint, forced=True)
    def entries():
        return [e for e in engine.events if e.sequence > sequence
                and e.event_type == "PASSIVE_TRIGGERED" and e.payload.get("moment") == "enter"]

    assert not entries(), "omitted entry_at must retain the existing live-position check"
    zones.on_moved(engine, foe, start, endpoint, forced=True, entry_at=endpoint)
    assert len(entries()) == 1, "the delayed segment still entered the area"
    assert foe.position == live, "processing entry must not undo the later placement"
    zones.on_moved(engine, foe, start, endpoint, forced=True, entry_at=endpoint)
    assert len(entries()) == 1, "the normal once-per-turn entry guard still applies"


def test_the_zone_event_carries_the_whole_zone_for_the_replay():
    from combat.gate2_runtime_models import ZoneState

    engine = _engine()
    _cast(engine, "Ashfall", Position(x=13, y=6))
    created = [e for e in engine.events if e.event_type == "ZONE_CREATED"]
    assert ZoneState.model_validate(created[-1].payload["zone"]).trigger_profile["kind"] == "TYPED"


def test_heavy_obscurement_hides_what_is_inside():
    engine = _engine()
    _cast(engine, "Ashfall", Position(x=13, y=6))
    [zone] = zones.typed_zones(engine)
    zone.trigger_profile["obscured"] = "heavy"
    me, foe = engine.state.actors[OWNER], engine.state.actors[AN]
    assert zones.attack_mode(engine, me, foe) == "DISADVANTAGE"  # the foe stands in the smoke
    assert zones.attack_mode(engine, foe, me) == "ADVANTAGE"  # it attacks out of it
    me.position = Position(x=12, y=6)
    assert zones.attack_mode(engine, me, foe) is None  # both inside


def test_ash_terrain_costs_a_foe_double_movement():
    engine = _engine()
    _cast(engine, "Ashfall", Position(x=13, y=6))
    foe = engine.state.actors[AN]
    engine.state.current_actor_id = AN
    foe.movement_remaining_ft = 30
    reach = {(c.destination.x, c.destination.y): c.movement_cost_ft for c in engine._movement_candidates(foe)}
    assert reach[(14, 7)] == 10 and (14, 9) not in reach or reach.get((14, 9), 0) > 15  # inside the ash every square costs 10 ft


def test_terrain_can_be_laid_where_no_foe_stands_but_the_ai_is_not_offered_it():
    from combat.gate4_context import build_decision_context
    from combat.gate4_policy import PolicyLibrary

    engine = _engine()
    engine.state.current_slot_index = engine.state.initiative_order.index(OWNER)
    engine.state.current_actor_id = OWNER
    engine._system_start_turn()
    empty = [c for c in engine.legal_candidates() if c.display_name.startswith("Ashfall at 4,") and c.metadata.get("empty_area")]
    assert empty  # beside the caster, no foe near
    policy, _ = PolicyLibrary(ROOT).for_actor(OWNER)
    ai = build_decision_context(engine, policy, for_ai=True)
    assert not [c for c in ai.legal_candidates if c.metadata.get("empty_area")]


def test_ai_zone_prediction_indexes_a_long_event_history_once_for_three_zones():
    engine = _engine()
    _cast(engine, "Ashfall", Position(x=13, y=6))
    zone = zones.typed_zones(engine)[0]
    zone.trigger_profile["move_through"] = {"who": "hostile", "min_ft": 10,
                                              "on_fail": [{"type": "damage", "amount": 1}]}
    for suffix in ("second", "third"):
        clone = zone.model_copy(deep=True)
        clone.zone_id = f"{zone.zone_id}:{suffix}"
        engine.state.zones[clone.zone_id] = clone
        engine._append_event("ZONE_CREATED", clone.source_definition_id, actor_id=clone.owner_id,
                             payload={"zone": clone.model_dump(mode="json")})

    class CountedEvents(list):
        iterations = 0

        def __iter__(self):
            for event in super().__iter__():
                self.iterations += 1
                yield event

        def __reversed__(self):
            for event in super().__reversed__():
                self.iterations += 1
                yield event

    noise = engine.events[-1].model_copy(update={"event_type": "UNRELATED_TEST_EVENT"})
    events = CountedEvents([*engine.events, *(noise for _ in range(2000))])
    engine.events = events
    creature = engine.state.actors[AN]
    predict = zones.hazard_test(engine, creature)
    assert predict is not None
    for x in range(8, 38):
        predict(Position(x=x, y=6))

    # One forward index and one backward turn scan, regardless of candidates or zones.
    assert events.iterations <= len(events) * 2


def test_immediate_landing_hazards_exclude_start_only_damage():
    """A safe teleport landing forbids immediate damage, not damage on a later turn."""
    from combat.gate2_runtime_models import ZoneState

    engine = _engine()
    creature = engine.state.actors[AN]
    landing = Position(x=18, y=6)
    source = next(a.source_definition_id for a in engine.action_catalog.values()
                  if a.owner_id == OWNER and a.display_name == 'Ashfall')
    zone = ZoneState(zone_id='test:start-only', source_definition_id=source, owner_id=OWNER,
                     center=landing, radius_cells=0, affected_cells=(landing,),
                     concentration_link=False, created_round=engine.state.round_number,
                     trigger_profile={'kind': 'TYPED', 'shape': 'circle', 'name': 'Later damage',
                                      'triggers': [{'id': 'start', 'name': 'Starting a turn',
                                                    'on': ['start'], 'who': 'any',
                                                    'effects': [{'type': 'damage', 'flat': 1,
                                                                 'damage_types': ['force']}]}]})
    engine.state.zones[zone.zone_id] = zone
    before = engine.state.model_dump(mode='json')
    assert zones.hazard_test(engine, creature, movement_mode='teleport')(landing)
    immediate = zones.hazard_test(engine, creature, movement_mode='teleport', immediate_only=True)
    assert immediate is None or not immediate(landing)
    assert engine.state.model_dump(mode='json') == before
    zone.trigger_profile['triggers'][0]['on'] = ['enter']
    assert zones.hazard_test(engine, creature, movement_mode='teleport', immediate_only=True)(landing)


def test_nonwalking_hazard_queries_keep_line_crossing_and_execution_damage():
    from combat.gate2_runtime_models import ZoneState

    engine = _engine()
    creature = engine.state.actors[AN]
    start, landing = creature.position, Position(x=18, y=6)
    # Execution needs the creating action, as a real persisted zone does.
    source = next(a.source_definition_id for a in engine.action_catalog.values()
                  if a.owner_id == OWNER and a.display_name == 'Ashfall')
    zone = ZoneState(zone_id='test:damage-line', source_definition_id=source, owner_id=OWNER,
                     center=Position(x=16, y=0), radius_cells=0,
                     affected_cells=tuple(Position(x=16, y=y) for y in range(13)),
                     concentration_link=False, created_round=engine.state.round_number,
                     trigger_profile={'kind': 'TYPED', 'shape': 'line', 'name': 'Damaging line',
                                      'triggers': [{'id': 'cross', 'name': 'Crossing the line',
                                                    'on': ['cross'], 'who': 'any',
                                                    'effects': [{'type': 'damage', 'flat': 1,
                                                                 'damage_types': ['force']}]}]})
    engine.state.zones[zone.zone_id] = zone
    before = engine.state.model_dump(mode='json')
    for mode in ('walking', 'teleport', 'forced'):
        hazard = zones.hazard_test(engine, creature, movement_mode=mode)
        assert hazard(landing)
        assert not hazard(Position(x=15, y=6))
    assert engine.state.model_dump(mode='json') == before, 'prediction must stay pure'
    hp = creature.current_hp
    creature.position = landing
    zones.on_moved(engine, creature, start, landing, forced=True)
    assert creature.current_hp == hp - 1, 'forced/teleport execution still resolves applicable crossing effects'


def _zone_specs(sphere: str, talents: list[str]) -> dict[str, dict]:
    sheet = {**SHEET, "spheres_and_talents": {"sphere_record_ids": [sphere], "learned_talent_record_ids": talents}}
    catalog = compile_character(sheet, actor_id=OWNER)["action_catalog"]
    rows = catalog.values() if isinstance(catalog, dict) else catalog
    rows = [row if isinstance(row, dict) else row.model_dump() for row in rows]
    return {row["display_name"]: row["parameters"]["typed"]["zone_spec"] for row in rows
            if (row.get("parameters") or {}).get("typed", {}).get("zone_spec")}


def test_a_strike_that_breaks_the_ground_leaves_a_crater_for_the_scene():
    # Owner 2026-09-27: "cracked earth or other difficult terrain". Falling Star is instant; "The impact area becomes
    # difficult terrain until cleared".
    spec = _zone_specs("tianxia.sphere.stars", ["STARS_TAL_FALLING_STAR"])["Falling Star"]
    assert spec["visual"]["material"] == "crater" and spec["difficult"] == "all" and spec["duration"]["kind"] == "scene"
    assert zones._duration_rounds(spec["duration"]) is None  # the whole fight


def test_a_talent_that_thickens_an_area_makes_it_difficult_terrain_but_one_creatures_penalty_does_not():
    dark = _zone_specs("tianxia.sphere.dark", ["DARK_BASE_DARKNESS", "TAL_DARK_THICK_DARKNESS"])["Darkness"]
    assert dark["difficult"] == "all" and dark["modified_by"] == ["Thick Darkness"]  # "Your Darkness becomes difficult terrain"
    smoke = _zone_specs("tianxia.sphere.smoke", ["SMOKE_BASE_SMOKE_VEIL", "TAL_SMOKE_SOOT_EATS_THE_PATH"])["Smoke Veil"]
    assert "modified_by" not in smoke  # "The creature treats the smoke as difficult terrain until the end of the current turn"


def test_a_domains_printed_start_of_turn_save_becomes_its_trigger():
    """Fight audit 2026-09-29: "When an enemy starts its turn inside the Domain, it makes a Constitution saving throw" was
    in the printed text but not the typing's evidence, so 24 domains and fields had an area but no start-of-turn save."""
    import json

    from combat.factory_compiler import TYPED_AUTHORITY

    mechanics = json.loads(TYPED_AUTHORITY.read_bytes())["mechanics"]
    key = next(k for k, m in mechanics.items() if m["name"] == "Court of the Ninth Grave")
    bundle = compile_character({**SHEET, "spheres_and_talents": {"sphere_record_ids": [mechanics[key]["sphere_id"]],
                                                                 "learned_talent_record_ids": [key]}}, actor_id="actor:factory.domain")
    spec = next((a["parameters"]["typed"].get("zone_spec") for a in bundle["action_catalog"] if key in a["source_definition_id"]), None)
    starts = [row for row in (spec or {}).get("triggers") or [] if "start" in row["on"]]
    assert starts and starts[0]["who"] == "hostile" and any(e["type"] == "save" for e in starts[0]["effects"])


# --- General fields on a zone record (combat/zones.py) -------------------------------------
# What a printed area can say beyond a fixed shape and a round count: it rides a creature,
# lasts until cleared, centres on an impact, sees through its own obscurement for chosen
# viewers, obscures one way, or changes size. Each field is read once by the zone code that
# needs it, is inert when absent (a plain area is unchanged), and is plain JSON so a saved
# fight reloads with it.


def _ctx(engine, actor, targets=()):
    return SimpleNamespace(engine=engine, actor=actor, numbers={"pb": 2, "cl": 10}, typed={},
                           source="test:zone-fields", targets=list(targets),
                           intent=SimpleNamespace(destination=None), damage_cache={})


def _place(engine, actor, center, *, targets=(), zone_id=None, **spec):
    zone = zones.prospective_zone(_ctx(engine, actor, targets),
                                  {"name": "Test Area", "size_ft": 10, **spec}, center, zone_id=zone_id)
    engine.state.zones[zone.zone_id] = zone
    return zone


def _anchored_zone_moves_with_its_creature(engine, owner, foe, spec):
    anchored = _place(engine, owner, Position(x=4, y=6), targets=[foe], zone_id="zone:test:anchored", **spec)
    plain = _place(engine, owner, Position(x=4, y=6), zone_id="zone:test:plain")
    foe.position = Position(x=8, y=6)
    zones.follow(engine, foe)
    assert anchored.center == foe.position
    assert plain.center == Position(x=4, y=6)


def _until_cleared_zone_outlasts_its_round_count(engine, owner, foe, spec):
    kept = _place(engine, owner, Position(x=8, y=6), zone_id="zone:test:kept", **spec)
    counted = _place(engine, owner, Position(x=8, y=6), zone_id="zone:test:counted",
                     duration={"kind": "minutes", "amount": 1})
    engine.state.round_number = 12  # past the 10 rounds one minute counts
    zones.expire_owned_zones(engine, owner)
    assert kept.active and not counted.active


def _impact_centred_zone_is_centred_on_the_impact_point(engine, owner, foe, spec):
    aim = Position(x=2, y=3)
    assert zones.zone_center(_ctx(engine, owner, [foe]), spec, aim) == foe.position
    assert zones.zone_center(_ctx(engine, owner, [foe]), {}, aim) == aim


def _viewer_preselected_zone_obscures_only_creatures_not_chosen(engine, owner, foe, spec):
    owner.position, foe.position = Position(x=8, y=6), Position(x=9, y=6)
    zone = _place(engine, owner, Position(x=8, y=6), **spec)
    assert not zones.blocks_view(engine, zone, owner, foe)  # chosen viewer sees through it
    assert zones.blocks_view(engine, zone, foe, owner)      # everyone else is obscured


def _one_way_zone_obscures_from_one_side_only(engine, owner, foe, spec):
    owner.position, foe.position = Position(x=2, y=2), Position(x=8, y=6)
    one_way = _place(engine, owner, Position(x=8, y=6), zone_id="zone:test:one-way", **spec)
    plain = _place(engine, owner, Position(x=8, y=6), zone_id="zone:test:plain-sight")
    assert not zones.blocks_view(engine, one_way, owner, foe)  # outside sees in
    assert zones.blocks_view(engine, one_way, foe, owner)      # inside cannot see out
    assert zones.blocks_view(engine, plain, owner, foe)        # ordinary area: outside cannot see in
    assert not zones.blocks_view(engine, plain, foe, owner)    # ... and inside sees out


def _size_change_grows_the_area_on_recentring(engine, owner, foe, spec):
    plain = _place(engine, owner, Position(x=8, y=6), zone_id="zone:test:size", size_ft=10)
    grown = _place(engine, owner, Position(x=8, y=6), zone_id="zone:test:size-delta", size_ft=10, **spec)
    edge = Position(x=11, y=6)  # 15 feet out: outside a 10-foot radius, inside a 20-foot one
    assert edge not in zones.area_cells(engine, plain)
    assert edge in zones.area_cells(engine, grown)


def _plain_zone_behaves_as_today(engine, owner, foe, spec):
    zone = _place(engine, owner, Position(x=8, y=6), duration={"kind": "minutes", "amount": 1}, **spec)
    assert zone.center == Position(x=8, y=6) and zone.duration_rounds == 10
    assert zone.trigger_profile["kind"] == "TYPED"
    assert not any(key in zone.trigger_profile for key in
                   ("anchor_id", "until_cleared", "size_delta_ft", "owner_sees", "team_sees",
                    "lightly_obscured_viewer_ids"))
    assert zones.area_cells(engine, zone) == zone.affected_cells
    engine.state.round_number = 12
    zones.expire_owned_zones(engine, owner)
    assert not zone.active


@pytest.mark.parametrize("field,spec,check", [
    ("anchor_id", {"anchor_id": "target"}, _anchored_zone_moves_with_its_creature),
    ("until_cleared", {"until_cleared": 1, "duration": {"kind": "minutes", "amount": 1}},
     _until_cleared_zone_outlasts_its_round_count),
    ("center impact", {"center": "impact"}, _impact_centred_zone_is_centred_on_the_impact_point),
    ("lightly_obscured_viewer_ids", {"lightly_obscured_viewer_ids": [OWNER]},
     _viewer_preselected_zone_obscures_only_creatures_not_chosen),
    ("visual.sees", {"visual": {"sees": "inward"}}, _one_way_zone_obscures_from_one_side_only),
    ("size_delta_ft", {"size_delta_ft": 10}, _size_change_grows_the_area_on_recentring),
    ("no field", {}, _plain_zone_behaves_as_today),
])
def test_a_zone_record_field_changes_only_what_it_names(field, spec, check):
    engine = _engine()
    check(engine, engine.state.actors[OWNER], engine.state.actors[AN], spec)


STARS_SHEET = {
    **SHEET,
    "spheres_and_talents": {"sphere_record_ids": ["tianxia.sphere.stars"],
                            "learned_talent_record_ids": ["STARS_TAL_HEAVEN_FALLING_STAR"]},
}


def test_a_reviewed_row_with_zone_fields_reaches_its_compiled_zone_spec():
    """The zone fields are data on the printed row (reviewed_final.d), copied into the compiled
    zone_spec by factory_compiler._zone_spec: Heaven-Falling Star's crater is centred on the
    impact and lasts until cleared, not a one-off effect type nothing reads."""
    bundle = compile_character(STARS_SHEET, actor_id=OWNER)
    spec = next(row["parameters"]["typed"]["zone_spec"] for row in bundle["action_catalog"]
                if "STARS_TAL_HEAVEN_FALLING_STAR" in str(row["source_definition_id"])
                and row["parameters"]["typed"].get("zone_spec"))
    assert spec["center"] == "impact"
    assert spec["until_cleared"]
    # The printed 30-foot area still comes from the row, not from the fields.
    assert spec["size_ft"] == 30


DARK_OWNER = "actor:factory.zone_fields.darkness"
DARK_SHEET = {
    **SHEET,
    "spheres_and_talents": {"sphere_record_ids": ["tianxia.sphere.dark"],
                            "learned_talent_record_ids": ["DARK_BASE_DARKNESS"]},
}


def _dark_bundle(*augments):
    sheet = {**DARK_SHEET, "spheres_and_talents": {**DARK_SHEET["spheres_and_talents"],
                                                  "learned_talent_record_ids": ["DARK_BASE_DARKNESS", *augments]}}
    return compile_character(sheet, actor_id=DARK_OWNER)


def _rows(bundle):
    return [row["parameters"]["typed"] | {"_source": str(row["source_definition_id"])} for row in bundle["action_catalog"]
            if "DARK_BASE_DARKNESS" in str(row["source_definition_id"]) and row["parameters"].get("typed")]


def _zone_effects(typed_or_effects):
    effects = typed_or_effects.get("effects") if isinstance(typed_or_effects, dict) else typed_or_effects
    return [effect for effect in effects or [] if isinstance(effect, dict) and effect.get("type") == "zone"]


@pytest.mark.parametrize("augment,check", [
    ("TAL_DARK_CLINGING_DARKNESS", lambda zone: zone.get("anchor_id") == "target"),
    ("TAL_DARK_DIRECTIONAL_DARKNESS", lambda zone: (zone.get("visual") or {}).get("sees") == "inward"),
])
def test_owning_an_augment_leaves_plain_darkness_unchanged(augment, check):
    plain = next(row for row in _rows(_dark_bundle()) if "variant_of" not in row and _zone_effects(row))
    owned = next(row for row in _rows(_dark_bundle(augment)) if "variant_of" not in row and _zone_effects(row))
    assert _zone_effects(owned) == _zone_effects(plain)
    # The compiled zone_spec the plain Darkness action fights with is unchanged too (review ZONEFIELD1F1R fix 2).
    # _zone_spec always writes "visual", so check what it says, not whether the key is there.
    plain_spec = plain.get("zone_spec") or {}
    assert (owned.get("zone_spec") or {}) == plain_spec
    assert "anchor_id" not in plain_spec
    assert (plain_spec.get("visual") or {}).get("sees") != "inward"
    variants = [row for row in _rows(_dark_bundle(augment))
                if augment in str(row.get("modifier")) and _zone_effects(row)]
    assert variants and all(check(_zone_effects(row)[0]) for row in variants)
    assert all(check(row["zone_spec"]) for row in variants if row.get("zone_spec"))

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
