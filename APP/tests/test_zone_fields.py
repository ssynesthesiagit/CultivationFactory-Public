"""General fields on a zone record (combat/zones.py): what a printed area can say beyond a
fixed shape and a round count -- it rides a creature, lasts until cleared, centres on an impact,
sees through its own obscurement for chosen viewers, obscures one way, or changes size.

Each field is read once by the zone code that needs it, is inert when absent (a plain area is
unchanged), and is plain JSON so a saved fight reloads with it. Synthetic specs only: no
authority text is read here.
"""

from pathlib import Path
from types import SimpleNamespace

from combat import zones
from combat.factory_compiler import compile_character
from combat.gate2_engine import Gate2Engine
from combat.gate2_runtime_content import AN
from combat.gate2_runtime_models import Position

OWNER = "actor:factory.zone_fields"
SHEET = {
    "identity": {"proficiency_bonus": 4, "cultivation_level": 10, "path": "Qi Cultivation", "key_ability": "CON"},
    "ability_scores_and_statistics": {
        "abilities": [{"ability": a, "score": 14, "modifier": 2} for a in ("STR", "DEX", "CON", "INT", "WIS", "CHA")],
        "primary_resource": {"name": "Qi", "maximum": 30}, "armor_class": {"base_value": 14},
        "hit_points": {"maximum": 60}, "speed": {"walking_ft": 30},
        "technique_save_dc": 30, "technique_attack_bonus": 8,
    },
    "spheres_and_talents": {"sphere_record_ids": ["tianxia.sphere.ash"],
                            "learned_talent_record_ids": ["ASH_BASE_ASHFALL"]},
}


STARS_SHEET = {
    **SHEET,
    "spheres_and_talents": {"sphere_record_ids": ["tianxia.sphere.stars"],
                            "learned_talent_record_ids": ["STARS_TAL_HEAVEN_FALLING_STAR"]},
}


def _engine() -> Gate2Engine:
    bundle = compile_character(SHEET, actor_id=OWNER)
    engine = Gate2Engine(Path(__file__).resolve().parents[1], match_seed="ZONE-FIELDS", typed_bundles=(bundle,),
                         roster_setup={"primary_actor_ids": [OWNER, AN],
                                       "team_by_actor": {OWNER: "team:a", AN: "team:b"},
                                       "starting_positions": {OWNER: {"x": 3, "y": 6}, AN: {"x": 14, "y": 6}}})
    return engine


def _ctx(engine, actor, targets=()):
    return SimpleNamespace(engine=engine, actor=actor, numbers={"pb": 2, "cl": 10}, typed={},
                           source="test:zone-fields", targets=list(targets),
                           intent=SimpleNamespace(destination=None), damage_cache={})


def _place(engine, actor, center, *, targets=(), zone_id=None, **spec):
    zone = zones.prospective_zone(_ctx(engine, actor, targets),
                                  {"name": "Test Area", "size_ft": 10, **spec}, center, zone_id=zone_id)
    engine.state.zones[zone.zone_id] = zone
    return zone


def test_a_zone_anchored_to_a_creature_moves_when_it_moves():
    engine = _engine()
    owner, mover = engine.state.actors[OWNER], engine.state.actors[AN]
    anchored = _place(engine, owner, Position(x=4, y=6), targets=[mover], zone_id="zone:test:anchored",
                      anchor_id="target")
    plain = _place(engine, owner, Position(x=4, y=6), zone_id="zone:test:plain")
    mover.position = Position(x=8, y=6)
    zones.follow(engine, mover)
    assert anchored.center == mover.position
    assert plain.center == Position(x=4, y=6)


def test_an_until_cleared_zone_outlasts_its_round_count():
    engine = _engine()
    owner = engine.state.actors[OWNER]
    kept = _place(engine, owner, Position(x=8, y=6), zone_id="zone:test:kept", until_cleared=1,
                  duration={"kind": "minutes", "amount": 1})
    counted = _place(engine, owner, Position(x=8, y=6), zone_id="zone:test:counted",
                     duration={"kind": "minutes", "amount": 1})
    engine.state.round_number = 12  # past the 10 rounds one minute counts
    zones.expire_owned_zones(engine, owner)
    assert kept.active and not counted.active


def test_an_impact_centred_zone_is_centred_on_the_impact_point():
    engine = _engine()
    owner, target = engine.state.actors[OWNER], engine.state.actors[AN]
    aim = Position(x=2, y=3)
    assert zones.zone_center(_ctx(engine, owner, [target]), {"center": "impact"}, aim) == target.position
    assert zones.zone_center(_ctx(engine, owner, [target]), {}, aim) == aim


def test_a_viewer_preselected_zone_obscures_only_creatures_not_chosen():
    engine = _engine()
    owner, foe = engine.state.actors[OWNER], engine.state.actors[AN]
    owner.position, foe.position = Position(x=8, y=6), Position(x=9, y=6)
    zone = _place(engine, owner, Position(x=8, y=6),
                  lightly_obscured_viewer_ids=[owner.entity_id])
    assert not zones.blocks_view(engine, zone, owner, foe)  # chosen viewer sees through it
    assert zones.blocks_view(engine, zone, foe, owner)      # everyone else is obscured


def test_a_one_way_zone_obscures_from_one_side_only():
    engine = _engine()
    owner, foe = engine.state.actors[OWNER], engine.state.actors[AN]
    owner.position, foe.position = Position(x=2, y=2), Position(x=8, y=6)
    one_way = _place(engine, owner, Position(x=8, y=6), zone_id="zone:test:one-way",
                     visual={"sees": "inward"})
    plain = _place(engine, owner, Position(x=8, y=6), zone_id="zone:test:plain-sight")
    assert not zones.blocks_view(engine, one_way, owner, foe)  # outside sees in
    assert zones.blocks_view(engine, one_way, foe, owner)      # inside cannot see out
    assert zones.blocks_view(engine, plain, owner, foe)        # ordinary area: outside cannot see in
    assert not zones.blocks_view(engine, plain, foe, owner)    # ... and inside sees out


def test_a_recorded_size_change_grows_the_area_on_recentring():
    engine = _engine()
    owner = engine.state.actors[OWNER]
    plain = _place(engine, owner, Position(x=8, y=6), zone_id="zone:test:size", size_ft=10)
    grown = _place(engine, owner, Position(x=8, y=6), zone_id="zone:test:size-delta", size_ft=10,
                   size_delta_ft=10)
    edge = Position(x=11, y=6)  # 15 feet out: outside a 10-foot radius, inside a 20-foot one
    assert edge not in zones.area_cells(engine, plain)
    assert edge in zones.area_cells(engine, grown)


def test_a_zone_with_no_new_fields_behaves_exactly_as_today():
    engine = _engine()
    owner = engine.state.actors[OWNER]
    zone = _place(engine, owner, Position(x=8, y=6), duration={"kind": "minutes", "amount": 1})
    assert zone.center == Position(x=8, y=6) and zone.duration_rounds == 10
    assert zone.trigger_profile["kind"] == "TYPED"
    assert not any(key in zone.trigger_profile for key in
                   ("anchor_id", "until_cleared", "size_delta_ft", "owner_sees", "team_sees",
                    "lightly_obscured_viewer_ids"))
    assert zones.area_cells(engine, zone) == zone.affected_cells
    engine.state.round_number = 12
    zones.expire_owned_zones(engine, owner)
    assert not zone.active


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
