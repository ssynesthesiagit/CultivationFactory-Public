"""General fields on a zone record (combat/zones.py): what a printed area can say beyond a
fixed shape and a round count -- it rides a creature, lasts until cleared, centres on an impact,
sees through its own obscurement for chosen viewers, obscures one way, or changes size.

Each field is read once by the zone code that needs it, is inert when absent (a plain area is
unchanged), and is plain JSON so a saved fight reloads with it. Synthetic specs only: no
authority text is read here.
"""

import copy
from pathlib import Path
from types import SimpleNamespace

import pytest

from combat import zones
from combat.factory_compiler import _fold_zone_record_fields, compile_character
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


@pytest.mark.parametrize("record,base_row", [
    ({"anchor_id": "target"}, {"type": "zone", "applies_to": "area"}),
    ({"visual": {"sees": "inward"}, "until_cleared": True}, {"type": "zone", "visual": {"hue": "dim"}}),
    ({"lightly_obscured_viewer_ids": ["viewer"]}, {"type": "zone", "visual": {"hue": "dim"}}),
])
def test_folding_a_modifier_record_never_writes_the_ability_it_modifies(record, base_row):
    base = [copy.deepcopy(base_row)]
    before = copy.deepcopy(base)
    added = [{"type": "zone", "evidence": "printed", "source_modifier": "TAL_X", **record}]
    tree, kept = _fold_zone_record_fields(base, added)
    assert base == before and kept == []
    folded = _zone_effects(tree)
    assert len(folded) == 1
    for key, value in record.items():  # visual merges key by key over the ability's own look
        assert (value.items() <= folded[0][key].items()) if isinstance(value, dict) else folded[0][key] == value
    assert "source_modifier" not in folded[0] and "evidence" not in folded[0]


def test_folding_keeps_non_record_keys_of_the_modifier_row_on_the_zone():
    base = [{"type": "zone", "applies_to": "area", "difficult": False}]
    added = [{"type": "zone", "anchor_id": "target", "inside": ["ally"], "terrain": "dark", "difficult": True}]
    tree, kept = _fold_zone_record_fields(base, added)
    zone = _zone_effects(tree)[0]
    assert zone["anchor_id"] == "target" and zone["inside"] == ["ally"] and zone["terrain"] == "dark"
    assert zone["difficult"] is False  # the ability's own value wins where it is stated
    assert kept == []


def test_a_modifier_zone_with_no_stated_zone_is_kept_as_the_only_zone():
    added = [{"type": "zone", "anchor_id": "target"}]
    tree, kept = _fold_zone_record_fields([{"type": "damage", "amount": 1}], added)
    assert tree == [{"type": "damage", "amount": 1}] and kept == added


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
