"""Areas an ability leaves on the map (owner 2026-09-27 playtest: Ashfall "had nothing under it"; "we need a visual
layer to show terrain effects"): Ashfall's Ash Terrain, and an Ashfall talent that fires on a foe entering it or
starting its turn inside (combat/zones.py, combat/rules/terrain.json)."""

from pathlib import Path
from types import SimpleNamespace

import pytest

from combat import zones
from combat.factory_compiler import compile_character
from combat.gate2_engine import Gate2Engine
from combat.gate2_runtime_models import ActionIntent, Position
from tests.auto_support import SHEET
from tests.generic_reactions_support import FOE, foe_bundle

ROOT = Path(__file__).resolve().parents[1]
OWNER = "actor:factory.ashen"


def _engine() -> Gate2Engine:
    bundle = compile_character(SHEET, actor_id=OWNER)
    engine = Gate2Engine(ROOT, match_seed="ZONES", typed_bundles=(bundle, foe_bundle()),
                       roster_setup={"primary_actor_ids": [OWNER, FOE], "team_by_actor": {OWNER: "team:a", FOE: "team:b"},
                                     "starting_positions": {OWNER: {"x": 3, "y": 6}, FOE: {"x": 14, "y": 6}}})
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
    _cast(engine, "Ashfall", Position(x=13, y=6))
    [zone] = zones.typed_zones(engine)
    profile = zone.trigger_profile
    assert profile["name"] == "Ashfall" and profile["terrain"] == ["ash terrain"] and profile["visual"]["material"] == "ash"
    assert Position(x=13, y=9) in zone.affected_cells and Position(x=13, y=10) not in zone.affected_cells  # a 15-foot radius
    foe = engine.state.actors[FOE]
    assert (13, 6) in zones.difficult_cells(engine, foe) and not zones.difficult_cells(engine, engine.state.actors[OWNER])
    engine._end_concentration(engine.state.actors[OWNER], "TEST")
    assert not zones.typed_zones(engine)


def test_group_healing_estimate_counts_only_allies_inside_the_area():
    from combat.support_estimates import recovery

    engine = _engine()
    _cast(engine, "Ashfall", Position(x=13, y=6))
    owner, ally = engine.state.actors[OWNER], engine.state.actors[FOE]
    ally.team_id = owner.team_id
    ally.current_hp = ally.maximum_hp - 8
    row = {"type": "extra_targets", "who": "ally", "count": "any", "range_ft": None, "requires_state": "inside Ashfall",
           "effects": [{"type": "healing", "applies_to": "target", "flat": 5}]}
    action = next(a for a in engine.action_catalog.values() if a.display_name == "Ashfall")
    aid = action.model_copy(update={"parameters": {"typed": {"effects": [row], "numbers": {}}}})
    candidate = next(c for c in engine.legal_candidates() if c.kind == "END_TURN")
    assert recovery(engine, owner, candidate, aid) == [{"target_id": FOE, "healing_hp": 5, "temporary_hp": 0}]


def test_a_foe_entering_or_starting_its_turn_inside_meets_soot_in_the_lungs_once_a_turn():
    engine = _engine()
    _cast(engine, "Ashfall + Soot in the Lungs", Position(x=13, y=6))
    foe = engine.state.actors[FOE]
    foe.maximum_hp = 100
    foe.current_hp = 100
    [zone] = zones.typed_zones(engine)
    start, foe.position = Position(x=20, y=6), Position(x=13, y=6)
    soot = lambda: [e for e in engine.events if e.event_type == "PASSIVE_TRIGGERED" and e.payload.get("trigger") == "Ashfall"]  # noqa: E731
    ash = lambda: [e for e in engine.events if e.event_type == "PASSIVE_TRIGGERED" and e.payload.get("trigger") == "Ash Terrain"]  # noqa: E731
    zones.on_moved(engine, foe, start, foe.position)  # entering: Soot's CON save against DC 30, and Ash Terrain's own
    assert len(soot()) == 1 and len(ash()) == 1
    zones.on_moved(engine, foe, Position(x=20, y=6), foe.position)  # again this turn: nothing more
    assert len(soot()) == 1 and len(ash()) == 1
    assert any(c.condition_id.endswith(".smothered") for c in foe.conditions.values())  # DC 30 fails
    assert zone.active


def test_deferred_entry_is_opt_in_and_does_not_move_the_creature_back():
    """A delayed entry can use its endpoint while ordinary callers still check the live square."""
    engine = _engine()
    _cast(engine, "Ashfall + Soot in the Lungs", Position(x=13, y=6))
    foe = engine.state.actors[FOE]
    start, endpoint = Position(x=20, y=6), Position(x=13, y=6)
    foe.position = Position(x=20, y=5)  # a later effect has already placed it outside
    live = foe.position
    sequence = engine.events[-1].sequence

    zones.on_moved(engine, foe, start, endpoint, forced=True)
    def entries():
        return [e for e in engine.events if e.sequence > sequence
                and e.event_type == "PASSIVE_TRIGGERED" and e.payload.get("moment") == "enter"
                and e.payload.get("trigger") == "Ashfall"]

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
    me, foe = engine.state.actors[OWNER], engine.state.actors[FOE]
    assert zones.attack_modes(engine, me, foe) == ("DISADVANTAGE",)  # the foe stands in the smoke
    assert zones.attack_modes(engine, foe, me) == ("ADVANTAGE",)  # it attacks out of it
    me.position = Position(x=12, y=6)
    assert set(zones.attack_modes(engine, me, foe)) == {"ADVANTAGE", "DISADVANTAGE"}  # both inside


def test_ash_terrain_costs_a_foe_double_movement():
    engine = _engine()
    _cast(engine, "Ashfall", Position(x=13, y=6))
    foe = engine.state.actors[FOE]
    engine.state.current_actor_id = FOE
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
    creature = engine.state.actors[FOE]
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
    creature = engine.state.actors[FOE]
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
    creature = engine.state.actors[FOE]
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


def _zone_specs(aspect: str, talents: list[str]) -> dict[str, dict]:
    sheet = {**SHEET, "aspects_and_talents": {"aspect_record_ids": [aspect], "learned_talent_record_ids": talents}}
    catalog = compile_character(sheet, actor_id=OWNER)["action_catalog"]
    rows = catalog.values() if isinstance(catalog, dict) else catalog
    rows = [row if isinstance(row, dict) else row.model_dump() for row in rows]
    return {row["display_name"]: row["parameters"]["typed"]["zone_spec"] for row in rows
            if (row.get("parameters") or {}).get("typed", {}).get("zone_spec")}


def test_a_strike_that_breaks_the_ground_leaves_a_crater_for_the_scene():
    # Falling Star is instant; its Aligned line (open sky) leaves the impact area difficult terrain until cleared.
    from tests.foundation_fight import Fight

    def craters(under_open_sky):
        f = Fight(["tianxia.talent.stars.core_stellar_arts#falling_star"], cl=11)
        if not under_open_sky:
            f.e.battlefield_document = {**(f.e.battlefield_document or {}), "places": ["indoors"]}
        f.me_uses("Falling Star at 5,2")
        return [z for z in f.e.state.zones.values() if z.trigger_profile["name"] == "Falling Star Crater"]

    assert not craters(False)
    [crater] = craters(True)
    assert crater.trigger_profile["visual"]["material"] == "crater" and crater.trigger_profile["difficult"] == "all"
    assert crater.duration_rounds is None  # the whole fight


def test_shatter_earth_options_leave_difficult_ground_that_can_be_cleared():
    # Shatter Earth's printed "The area becomes difficult terrain. Clear one 5-foot square as an Action"
    # is one zone per chosen area, lasting until cleared, with the table's Clear action on its profile.
    specs = _zone_specs("tianxia.aspect.berserker", ["tianxia.talent.berserker.shatter_earth_ruin"])
    for label in ("Shatter Earth: Spaces within 5 feet", "Shatter Earth: 15-foot cone", "Shatter Earth: 20-foot line"):
        spec = specs[label]
        assert spec["difficult"] == "all"
        assert spec["until_cleared"] == 1
        assert spec["profile"]["clear_square_action"] == 1


def test_a_talent_that_thickens_an_area_makes_it_difficult_terrain_but_one_creatures_penalty_does_not():
    dark = _zone_specs("tianxia.aspect.dark", ["DARK_BASE_DARKNESS", "TAL_DARK_THICK_DARKNESS"])["Darkness"]
    assert dark["difficult"] == "all" and dark["modified_by"] == ["Thick Darkness"]  # "Your Darkness becomes difficult terrain"
    smoke = _zone_specs("tianxia.aspect.smoke", ["SMOKE_BASE_SMOKE_VEIL", "tianxia.talent.smoke.core_incense_smothering_arts"])["Smoke Veil"]
    assert "modified_by" not in smoke  # "The creature treats the smoke as difficult terrain until the end of the current turn"


def test_a_domains_printed_start_of_turn_save_becomes_its_trigger():
    """Fight audit 2026-09-29: "When an enemy starts its turn inside the Domain, it makes a Constitution saving throw" was
    in the printed text but not the typing's evidence, so 24 domains and fields had an area but no start-of-turn save."""
    import json

    from combat.factory_compiler import TYPED_AUTHORITY

    mechanics = json.loads(TYPED_AUTHORITY.read_bytes())["mechanics"]
    key = next(k for k, m in mechanics.items() if m["name"] == "Court of the Ninth Grave")
    bundle = compile_character({**SHEET, "aspects_and_talents": {"aspect_record_ids": [mechanics[key]["aspect_id"]],
                                                                 "learned_talent_record_ids": [key]}}, actor_id="actor:factory.domain")
    spec = next((a["parameters"]["typed"].get("zone_spec") for a in bundle["action_catalog"] if key in a["source_definition_id"]), None)
    starts = [row for row in (spec or {}).get("triggers") or [] if "start" in row["on"]]
    assert starts and any(e["type"] == "save" and e["applies_to"] == "enemies_in_area" for e in starts[0]["effects"])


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
    assert not zones._blocks(engine, zone, owner, foe)  # chosen viewer sees through it
    assert zones._blocks(engine, zone, foe, owner)      # everyone else is obscured


def _exempt_zone_grants_no_inside_rule(engine, owner, foe, spec):
    owner.position = foe.position = Position(x=8, y=6)
    zone = _place(engine, owner, Position(x=8, y=6), **spec)
    assert zone.trigger_profile["exempt_ids"] == [FOE]
    rule = zone.trigger_profile["inside"][0]
    assert not zones.continuous_rule_applies(engine, zone, foe, rule)   # preselected exempt: no inside grant
    assert zones.continuous_rule_applies(engine, zone, owner, rule)     # everyone else keeps it


def _object_anchored_zone_moves_with_its_object(engine, owner, foe, spec):
    from combat.gate2_runtime_models import RuntimeObjectState

    obj = RuntimeObjectState(object_id="lantern-1", object_kind="lantern", position=Position(x=8, y=6),
                             unattended=True, flammable=False)
    engine.state.objects[obj.object_id] = obj
    assert zones.zone_center(_ctx(engine, owner), spec, Position(x=2, y=3)) == obj.position
    zone = _place(engine, owner, obj.position, zone_id="zone:test:object-anchored", **spec)
    plain = _place(engine, owner, obj.position, zone_id="zone:test:object-plain")
    assert zone.trigger_profile["anchor_id"] == "object:lantern-1"
    moved = obj.model_copy(update={"position": Position(x=10, y=6)})
    engine.state.objects[obj.object_id] = moved
    zones.follow_object(engine, moved)  # the object's next move re-centres its areas (combat/object_placement.py)
    assert zone.center == moved.position and plain.center == obj.position
    assert moved.position in zone.affected_cells


def _one_way_zone_obscures_from_one_side_only(engine, owner, foe, spec):
    owner.position, foe.position = Position(x=2, y=2), Position(x=8, y=6)
    one_way = _place(engine, owner, Position(x=8, y=6), zone_id="zone:test:one-way", **spec)
    plain = _place(engine, owner, Position(x=8, y=6), zone_id="zone:test:plain-sight")
    assert not zones._blocks(engine, one_way, owner, foe)  # outside sees in
    assert zones._blocks(engine, one_way, foe, owner)      # inside cannot see out
    assert zones._blocks(engine, plain, owner, foe)        # ordinary area: outside cannot see in
    assert not zones._blocks(engine, plain, foe, owner)    # ... and inside sees out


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
    ("exempt_ids", {"exempt_ids": [FOE], "inside": [{"id": "test-silence", "name": "Silence", "who": "any", "rule": {}}]},
     _exempt_zone_grants_no_inside_rule),
    ("anchor_id object", {"anchor_id": "object:lantern-1"}, _object_anchored_zone_moves_with_its_object),
    ("visual.sees", {"visual": {"sees": "inward"}}, _one_way_zone_obscures_from_one_side_only),
    ("size_delta_ft", {"size_delta_ft": 10}, _size_change_grows_the_area_on_recentring),
    ("no field", {}, _plain_zone_behaves_as_today),
])
def test_a_zone_record_field_changes_only_what_it_names(field, spec, check):
    engine = _engine()
    check(engine, engine.state.actors[OWNER], engine.state.actors[FOE], spec)


STARS_SHEET = {
    **SHEET,
    "aspects_and_talents": {"aspect_record_ids": ["tianxia.aspect.stars"],
                            "learned_talent_record_ids": ["tianxia.talent.stars.sovereign_celestial_arts#heaven_falling_star"]},
}


def test_a_reviewed_row_with_zone_fields_reaches_its_compiled_zone_spec():
    """The zone fields are data on the printed row (typed_mechanics/abilities), copied into the compiled
    zone_spec by factory_compiler._zone_spec: Heaven-Falling Star's crater is centred on the
    impact and lasts until cleared, not a one-off effect type nothing reads."""
    bundle = compile_character(STARS_SHEET, actor_id=OWNER)
    spec = next(row["parameters"]["typed"]["zone_spec"] for row in bundle["action_catalog"]
                if "tianxia.talent.stars.sovereign_celestial_arts#heaven_falling_star" in str(row["source_definition_id"])
                and row["parameters"]["typed"].get("zone_spec"))
    assert spec["center"] == "impact"
    assert spec["until_cleared"]
    # The printed 30-foot area still comes from the row, not from the fields.
    assert spec["size_ft"] == 30


DARK_OWNER = "actor:factory.zone_fields.darkness"
DARK_SHEET = {
    **SHEET,
    "aspects_and_talents": {"aspect_record_ids": ["tianxia.aspect.dark"],
                            "learned_talent_record_ids": ["DARK_BASE_DARKNESS"]},
}


def _dark_bundle(*augments):
    sheet = {**DARK_SHEET, "aspects_and_talents": {**DARK_SHEET["aspects_and_talents"],
                                                  "learned_talent_record_ids": ["DARK_BASE_DARKNESS", *augments]}}
    return compile_character(sheet, actor_id=DARK_OWNER)


def _rows(bundle):
    return [row["parameters"]["typed"] | {"_source": str(row["source_definition_id"])} for row in bundle["action_catalog"]
            if "DARK_BASE_DARKNESS" in str(row["source_definition_id"]) and row["parameters"].get("typed")]


def _zone_effects(typed_or_effects):
    effects = typed_or_effects.get("effects") if isinstance(typed_or_effects, dict) else typed_or_effects
    return [effect for effect in effects or [] if isinstance(effect, dict) and effect.get("type") == "zone"]


@pytest.mark.parametrize("augment,check", [
    ("tianxia.talent.dark.darkness_augments_utility#clinging_darkness", lambda zone: zone.get("anchor_id") == "target"),
    ("tianxia.talent.dark.darkness_augments_utility#directional_darkness", lambda zone: (zone.get("visual") or {}).get("sees") == "inward"),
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


def test_a_first_entrant_trigger_fires_once_ever_not_once_a_round():
    """first_entrant: the first creature to meet the trigger, once for the area's whole life --
    a new round does not renew it (first_each_round does)."""
    from combat.gate2_runtime_models import ZoneState

    engine = _engine()
    foe = engine.state.actors[FOE]
    source = next(a.source_definition_id for a in engine.action_catalog.values()
                  if a.owner_id == OWNER and a.display_name == 'Ashfall')
    landing = Position(x=13, y=6)
    zone = ZoneState(zone_id='test:first-entrant', source_definition_id=source, owner_id=OWNER,
                     center=landing, radius_cells=0, affected_cells=(landing,),
                     concentration_link=False, created_round=engine.state.round_number,
                     trigger_profile={'kind': 'TYPED', 'shape': 'circle', 'name': 'Once Ever Field',
                                      'triggers': [{'id': 'once-ever', 'name': 'Once Ever', 'on': ['enter'],
                                                    'who': 'any', 'first_entrant': True,
                                                    'effects': [{'type': 'damage', 'flat': 1,
                                                                 'damage_types': ['force']}]}]})
    engine.state.zones[zone.zone_id] = zone
    hp, away = foe.current_hp, Position(x=20, y=6)
    foe.position = landing
    zones.on_moved(engine, foe, away, landing, forced=True)
    assert foe.current_hp == hp - 1
    engine.state.round_number += 1  # a fresh round (and turn) must not renew a first-entrant trigger
    foe.position = away
    zones.on_moved(engine, foe, landing, away, forced=True)
    foe.position = landing
    zones.on_moved(engine, foe, away, landing, forced=True)
    assert foe.current_hp == hp - 1
    assert len([e for e in engine.events if e.event_type == "PASSIVE_TRIGGERED"
                and e.payload.get("trigger") == "Once Ever"]) == 1


def test_a_preselect_asks_the_named_pool_up_to_pb_and_writes_its_field(monkeypatch):
    """A choose_zone_viewers row's preselect (field/pool/max) drives the pre-creation choice and
    the field choose_viewers writes -- Mantra Silence's "choose PB exemptions" on exempt_ids."""
    engine = _engine()
    owner, foe = engine.state.actors[OWNER], engine.state.actors[FOE]
    owner.position, foe.position = Position(x=8, y=6), Position(x=9, y=6)
    seen = {}

    def fake_ask(_engine, _intent, _checkpoint, _actor, _kind, options, **kw):
        seen.update(options=list(options), maximum=kw.get("maximum"), prompt=kw.get("prompt"))
        return [FOE]

    monkeypatch.setattr("combat.needle.ask", fake_ask)
    ctx = _ctx(engine, owner)
    ctx.action = SimpleNamespace(display_name="Mantra of Silence")
    ctx.source = "test:mantra-silence"
    row = {"type": "choose_zone_viewers",
           "preselect": {"field": "exempt_ids", "pool": "any", "max": "pb"}}
    assert zones.viewer_choices(ctx, row) == [FOE]  # an exemption list names only the chosen, never the caster
    assert seen["options"] == [FOE] and seen["maximum"] == 1  # pool "any" includes the foe; "pb" caps the picks
    assert "Mantra of Silence" in seen["prompt"] and "exempt" in seen["prompt"]
    seen.clear()
    allies_row = {"type": "choose_zone_viewers",
                  "preselect": {"field": "exempt_ids", "pool": "allies", "max": "pb"}}
    assert zones.viewer_choices(ctx, allies_row) == [] and not seen  # the foe is no ally: nobody to ask
    ctx.damage_cache["chosen_cloud_viewers"] = [FOE]
    ctx.source = "test:zone-fields"  # the source _place builds its zones under
    zone = _place(engine, owner, Position(x=8, y=6), zone_id="zone:test:preselect")
    zones.choose_viewers(ctx, row)
    assert zone.trigger_profile["exempt_ids"] == [FOE]
    assert "lightly_obscured_viewer_ids" not in zone.trigger_profile


def test_a_reviewed_first_entrant_trigger_reaches_the_compiled_zone_spec():
    """The compiler copies first_entrant off a reviewed row's trigger onto the compiled zone_spec,
    beside first_each_round, so the zone that reaches the table carries it."""
    from combat.factory_compiler import _zone_spec
    from combat.gate2_runtime_models import ActionDefinition, EconomyKind

    typed = {"effects": [{"type": "zone", "area": {"shape": "sphere", "size_ft": 10},
                          "duration": {"kind": "minutes", "amount": 1},
                          "triggers": [{"on": ["enter"], "who": "hostile", "first_entrant": True,
                                        "effects": [{"type": "damage", "flat": 1, "damage_types": ["force"]}]}]}],
             "numbers": {"pb": 2, "cl": 10}, "duration": {"kind": "minutes", "amount": 1}}
    row = ActionDefinition(source_definition_id="action:typed.test", display_name="Test Field", owner_id=OWNER,
                           economy=EconomyKind.ACTION, resolution_kind="TYPED", target_kind="CELL",
                           parameters={"typed": typed})
    mechanic = {"name": "Test Field",
                "description": "A 10-foot field. A hostile creature that enters the field takes damage.",
                "effects": typed["effects"]}
    spec = _zone_spec(row, mechanic, {})
    assert spec is not None
    made = [trigger for trigger in spec["triggers"] if trigger.get("first_entrant")]
    assert len(made) == 1 and made[0]["effects"][0]["type"] == "damage"


def _fate_engine(mechanic_id: str) -> Gate2Engine:
    """One compiled Fate talent on OWNER against the default foe, cast through the engine."""
    from tests.h1_support import sheet

    bundle = compile_character(sheet([mechanic_id], cl=18, dc=30), actor_id=OWNER)
    engine = Gate2Engine(ROOT, match_seed="FATE", typed_bundles=(bundle, foe_bundle()),
                         roster_setup={"primary_actor_ids": [OWNER, FOE], "team_by_actor": {OWNER: "team:a", FOE: "team:b"},
                                       "starting_positions": {OWNER: {"x": 3, "y": 6}, FOE: {"x": 14, "y": 6}}})
    engine.typed_control_modes = {OWNER: "LOCAL_AUTO"}
    return engine


def _cast_named(engine: Gate2Engine, prefix: str) -> None:
    engine.state.current_slot_index = engine.state.initiative_order.index(OWNER)
    engine.state.current_actor_id = OWNER
    engine._system_start_turn()
    candidate = next(c for c in engine.legal_candidates() if c.display_name.startswith(prefix))
    engine.execute_intent(ActionIntent(intent_id="cast", decision_id=candidate.decision_id, candidate_id=candidate.candidate_id,
                                       state_version=candidate.state_version, actor_id=OWNER, target_ids=candidate.target_ids,
                                       destination=candidate.destination))


def test_purity_edict_aura_grants_wisdom_and_death_save_advantage_inside():
    """OLDDATAODRC2F1: the real Purity Edict record casts a 25-foot aura at CL 18 and
    grants Wisdom-save and death-save Advantage to allies inside (the caster included),
    not to the foe outside it."""
    from combat import typed_executor

    engine = _fate_engine("tianxia.talent.fate.edicts_action_conc_1_min_10_ft_aura_15_ft_cl_5_20_ft_cl_11_25_ft_cl_17_2_cp#purity_edict")
    _cast_named(engine, "Purity Edict")
    [zone] = zones.typed_zones(engine)
    assert Position(x=8, y=6) in zone.affected_cells and Position(x=9, y=6) not in zone.affected_cells  # the CL 17 band: 25 feet
    owner_rules = typed_executor.condition_rules(engine.state.actors[OWNER])
    assert any((rule.get("save_against") or {}).get("abilities") == ["WIS"]
               and rule["save_against"]["mode"] == "ADVANTAGE" for rule in owner_rules)
    assert any((rule.get("death_save_mode") or {}).get("mode") == "ADVANTAGE" for rule in owner_rules)
    foe_rules = typed_executor.condition_rules(engine.state.actors[FOE])
    assert not any(rule.get("save_against") or rule.get("death_save_mode") for rule in foe_rules)


def test_quiet_mandate_inside_creatures_are_silenced_and_cant_hear():
    """OLDDATAODRC2F1: the real Quiet Mandate Edict record deafens and silences every
    creature inside its aura for as long as it stays inside, and releases them outside."""
    from combat import typed_executor
    from combat.speech import silenced

    engine = _fate_engine("tianxia.talent.fate.edicts_action_conc_1_min_10_ft_aura_15_ft_cl_5_20_ft_cl_11_25_ft_cl_17_2_cp#quiet_mandate_edict")
    foe = engine.state.actors[FOE]
    foe.position = Position(x=4, y=6)
    _cast_named(engine, "Quiet Mandate")
    [zone] = zones.typed_zones(engine)
    assert zone.trigger_profile["inside"], "Quiet Mandate left no inside rule on its zone"
    assert silenced(foe) and typed_executor.cant_hear(foe)
    owner = engine.state.actors[OWNER]
    assert silenced(owner) and typed_executor.cant_hear(owner)
    foe.position = Position(x=14, y=6)
    zones.sync_inside(engine, "test:quiet-leave")
    assert not silenced(foe) and not typed_executor.cant_hear(foe), "leaving the aura must end the deafening"



def test_only_designated_entrants_can_spend_the_field():
    from tests.foundation_fight import Fight, ME, FOE, ALLY, ready

    f = Fight(['SOURCE_BASE_SOURCE_SEAL'], qi=15, cl=11)
    ready(f.e)
    f.e.typed_control_modes = {ME: 'LOCAL_AUTO'}
    f.me_uses('Source Seal at 4,6')
    zone = next(iter(f.e.state.zones.values()))
    assert zone.trigger_profile['chosen_ids'] == [FOE]
    assert not zones.prospective_effects(f.e, zone, f.e.state.actors[ALLY])
    assert zones.prospective_effects(f.e, zone, f.foe)
