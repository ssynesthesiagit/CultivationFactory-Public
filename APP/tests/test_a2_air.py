"""Air second pass: production table commits, cold reload and mechanical replay."""
import pytest

from tests.cw2_service_support import add_action, seal
from tests.worker2_support import OWNER, ALLY, FOE, fixture, candidate, settle, reload, turn

DOWNBURST = 'tianxia.talent.air.downburst_seal_storm'
CYCLONE = 'tianxia.talent.air.cyclone_prison_storm'


def prepare(bundles, hover=False, flying=False):
    for bundle, initiative in zip(bundles, (100, -100, 0)):
        bundle['actor_template']['initiative_bonus'] = initiative
        bundle['actor_template']['maximum_hp'] = 500
        seal(bundle)
    if flying:
        bundles[2]['actor_template']['fly_speed_ft'] = 60
        bundles[2]['actor_template']['hover'] = hover
        seal(bundles[2])


def prone(actor):
    return any(c.condition_id.endswith('.prone') for c in actor.conditions.values())


def area_candidate(combat, mid, name):
    engine = combat._load_session(mid).engine
    return next(c for c in engine.legal_candidates()
                if engine.action_catalog.get(c.source_definition_id)
                and engine.action_catalog[c.source_definition_id].display_name == name
                and c.destination and (c.destination.x, c.destination.y, c.destination.z) == (6, 6, 0))


# Downburst's descent and knockdown on a failed save came from the retired Air
# add-on's air_downburst_descent (reference/addons/combat/ext/air_currents.py),
# so those entries are gone with it (STRIPALL). The save-success entry stays: it
# is a live result (the printed area attack is offered, resolves, leaves the
# airborne creature where it is and standing, and asks the GM nothing).
# Same cut for Cyclone below: the lift to 2 feet with a restrained hold came
# from the add-on's air_cyclone_lift effect, so the lift entry (100, True) is
# gone with it; the save-success entry (no lift, no hold) is a live result.
@pytest.mark.parametrize('height,hover,dc,expected,knocked', [
    (4, False, -100, 4, False),
])
def test_downburst_resolves_landing_without_grounding_hover_or_success(tmp_path, height, hover, dc, expected, knocked):
    combat, table, mid = fixture(tmp_path, [DOWNBURST], owner_dc=dc,
        bundle_transform=lambda b: prepare(b, hover, bool(height)), positions={
            OWNER: {'x': 3, 'y': 6}, ALLY: {'x': 4, 'y': 6},
            FOE: {'x': 6, 'y': 6, 'z': height}}, seed=f'A2-DOWN-{height}-{hover}-{dc}')
    # Native flight is sealed into the starting bundle, rather than mutating a live actor.
    engine = reload(tmp_path, mid)
    assert engine.state.actors[FOE].position.z == height
    cast = area_candidate(combat, mid, 'Downburst Seal')
    settle(table, mid, cast.candidate_id)
    engine = reload(tmp_path, mid)
    assert engine.state.actors[FOE].position.z == expected
    assert prone(engine.state.actors[FOE]) is knocked
    # The printed save explicitly targets creatures in the area, including allies.
    assert prone(engine.state.actors[ALLY]) is (dc == 100)


# The failed-save lift, Restrained hold and repeat Strength save came from the
# retired Air add-on's air_cyclone_lift (reference/addons/combat/ext/air_currents.py),
# so the lift entry is gone with it (STRIPALL). The save-success entry stays: it
# is a live result (the printed area attack is offered, pulls, resolves, leaves
# the target standing on the ground and unrestrained, and asks the GM nothing).
@pytest.mark.parametrize('dc,lift', [(-100, False)])
def test_cyclone_lifts_and_releases_through_native_expiry(tmp_path, dc, lift):
    combat, table, mid = fixture(tmp_path, [CYCLONE], owner_dc=dc,
        bundle_transform=prepare, seed=f'A2-CYCLONE-{dc}')
    cast = candidate(combat, mid, 'Cyclone Prison', at=(6, 6))
    settle(table, mid, cast.candidate_id)
    engine = reload(tmp_path, mid)
    foe = engine.state.actors[FOE]
    assert foe.position.z == (2 if lift else 0)
    holds = [c for c in foe.conditions.values() if c.condition_id.endswith('.restrained')]
    assert bool(holds) is lift
    if lift:
        assert holds[0].data['flight_suspended'] == 1
        assert holds[0].data['repeat_save']['ability'] == 'STR'
    turn(table, mid, FOE)
    turn(table, mid, OWNER)
    engine = reload(tmp_path, mid)
    assert engine.state.actors[FOE].position.z == 0
    assert not any(c.data.get('flight_suspended') for c in engine.state.actors[FOE].conditions.values())


# Updraft Gate (rules_text tianxia.talent.air.updraft_gate_current_sky_step): a hostile creature that starts its turn in the
# Updraft makes the printed Strength save; "Successful Save: It is not lifted, but the Updraft's
# space is Difficult Terrain for it." Typed (ENGPUSH138) as the general zone-trigger save plus the
# marked-difficult form, so the space costs that creature extra movement and no one else. The
# failed-save rise/suspension and the willing 20-foot rise stay riders: no typed vertical kind
# dispatches a lift on main (see the Cyclone note above).
def test_updraft_gate_success_makes_its_space_difficult_for_that_creature_only(tmp_path):
    combat, table, mid = fixture(tmp_path, ['tianxia.talent.air.updraft_gate_current_sky_step'], owner_dc=-100,
        bundle_transform=prepare, positions={
            OWNER: {'x': 3, 'y': 6}, ALLY: {'x': 4, 'y': 6}, FOE: {'x': 6, 'y': 6}},
        seed='A2-UPDRAFT-SUCCESS')
    cast = candidate(combat, mid, 'Updraft Gate', at=(6, 6))
    settle(table, mid, cast.candidate_id)
    turn(table, mid, FOE)
    engine = reload(tmp_path, mid)
    from combat import typed_executor, zones
    foe, ally = engine.state.actors[FOE], engine.state.actors[ALLY]
    assert typed_executor.bears_mark(foe, OWNER, 'Updraft Gate')
    assert (foe.position.x, foe.position.y) in zones.difficult_cells(engine, foe)
    assert not typed_executor.bears_mark(ally, OWNER, 'Updraft Gate')
    assert (ally.position.x, ally.position.y) not in zones.difficult_cells(engine, ally)
    # Player-facing text (rule 13): the zone card must say the difficult terrain is only
    # for creatures bearing this mark, and the foe's mark pill must say what the mark does
    # instead of falling back to "the mark does nothing on its own".
    presentation = table.state(mid)["presentation"]
    zone_text = " ".join(str(v) for z in presentation.get("zones") or []
                         for v in z.values() if isinstance(v, str))
    assert "marked by the Updraft Gate" in zone_text
    foe_rows = next(a for a in presentation["actors"] if a["entity_id"] == FOE)["conditions"]
    mark_text = " ".join(str(v) for r in foe_rows if "updraft_gate" in str(r.get("condition_id"))
                         for v in r.values() if isinstance(v, str))
    assert "the Updraft's space is Difficult Terrain for it" in mark_text


# Cutting Wind's printed precondition is "When Wind Lash deals slashing damage"
# (rules_text tianxia.talent.air.cutting_wind_cutting): the typed modifier carries it as its precondition,
# the factory compiler stamps requires_dealt_damage_type on its rows, and
# effect_eligibility gates them on this strike actually dealing slashing damage. The
# bludgeoning entry pins that gate (it lived in the retired Air add-on's
# slashing_rider_allowed gate under STRIPALL; the general seam above replaced it).
# Below CL 11 the Concentration rider's own min_cl keeps it absent on slashing hits.
@pytest.mark.parametrize('cl,damage_type,penalty', [(10, 'slashing', False), (11, 'slashing', True), (11, 'bludgeoning', False)])
def test_cutting_wind_penalizes_only_the_next_concentration_save(tmp_path, cl, damage_type, penalty):
    def setup(bundles):
        prepare(bundles)
        bundles[2]['actor_template']['armor_class'] = 0
        bundles[2]['actor_template']['saving_throws']['CON'] = 100
        seal(bundles[2])
        for action in bundles[0]['action_catalog']:
            if action['display_name'].startswith('Wind Lash:'):
                action['parameters']['typed']['numbers']['attack_bonus'] = 100
                action['parameters']['typed']['effects'][0]['on_hit'][0]['damage_types'] = [damage_type]
        seal(bundles[0])
        add_action(bundles[2], 'Hold concentration', [], target='SELF',
                   typed={'duration': {'kind': 'minutes', 'amount': 1, 'concentration': True}})
        add_action(bundles[0], 'Test damage', [{'type': 'damage', 'flat': 1, 'damage_types': ['force'], 'applies_to': 'target'}])
    combat, table, mid = fixture(tmp_path, ['tianxia.talent.air.cutting_wind_cutting'], cl=cl,
        bundle_transform=setup, seed=f'A2-CUT-{cl}-{damage_type}')
    turn(table, mid, FOE)
    settle(table, mid, candidate(combat, mid, 'Hold concentration').candidate_id)
    turn(table, mid, OWNER)
    assert reload(tmp_path, mid).state.actors[FOE].concentration is not None
    settle(table, mid, candidate(combat, mid, 'Wind Lash: Push 5 ft', target=FOE).candidate_id)
    engine = reload(tmp_path, mid)
    modes = [c for c in engine.state.actors[FOE].conditions.values() if c.condition_id.endswith('.concentration_mode')]
    assert bool(modes) is penalty
    if penalty:
        assert modes[0].data['rule']['next'] is True
    settle(table, mid, candidate(combat, mid, 'Test damage', target=FOE).candidate_id)
    engine = reload(tmp_path, mid)
    assert engine.state.actors[FOE].concentration is not None
    assert not any(c.condition_id.endswith('.concentration_mode') for c in engine.state.actors[FOE].conditions.values())
    settle(table, mid, candidate(combat, mid, 'Test damage', target=FOE).candidate_id)
    assert reload(tmp_path, mid).state.actors[FOE].concentration is not None


def test_explicit_cylinder_height_is_independent_of_radius_and_cache_key():
    from types import SimpleNamespace
    from combat.gate2_runtime_models import Position
    from combat.typed_executor import in_area
    from combat.area_projection import geometry_key
    engine = SimpleNamespace(grid=SimpleNamespace(square_size_ft=5, blocked=set()))
    aim = Position(x=3, y=3, z=2)
    short = {'shape': 'cylinder', 'size_ft': 10, 'height_ft': 30}
    tall = {**short, 'height_ft': 40}
    legacy = {'shape': 'cylinder', 'size_ft': 10}
    assert in_area(engine, aim, aim, Position(x=3, y=3, z=7), short)
    assert not in_area(engine, aim, aim, Position(x=3, y=3, z=8), short)
    assert in_area(engine, aim, aim, Position(x=3, y=3, z=8), tall)
    assert not in_area(engine, aim, aim, Position(x=3, y=3, z=1), tall)
    assert not in_area(engine, aim, aim, Position(x=6, y=3, z=2), tall)
    assert not in_area(engine, aim, aim, Position(x=3, y=3, z=7), legacy)
    assert geometry_key(short) != geometry_key(tall) != geometry_key(legacy)
