"""Chapter 11 flanking: actual d20s, occupied cells and both AI scorers."""
import copy
from itertools import combinations

import pytest

from combat import attack_modes, senses
from combat.ai_plays import Situation
from combat.ai_tactics import TurnPlan
from combat.canonical import canonical_sha256
from combat.flanking import flanks
from combat.footprints import ActorFootprintDefinition, standard_actor_footprint
from combat.gate2_runtime_models import ConditionInstance, Position
from combat.gate4_context import build_decision_context
from combat.gate4_engine import Gate4ControllerEngine
from combat.gate4_policy import PolicyLibrary
from combat.tabletop import normalize_map, to_battlefield
from combat.typed_reactions import physical_melee_reach
from tests.generic_reactions_support import foe_bundle
from tests.worker2_support import ROOT, OWNER, ALLY, FOE, candidate, fixture, reload, sealed_native_attack, settle, turn

FOE_ALLY = FOE + "1"


def seal(bundle, name, effects, *, target='SELF', economy='NONE', numbers=None, typed_extra=None):
    """Seal one typed row on a compiled bundle (test-only data, no ability name)."""
    source = 'action:test.flank.' + bundle['actor_id'].rsplit('.', 1)[-1] + '.' + name.lower().replace(' ', '_')
    row = {'source_definition_id': source, 'display_name': name, 'owner_id': bundle['actor_id'],
           'economy': economy, 'resolution_kind': 'TYPED', 'target_kind': target,
           'range_ft': 120 if target != 'SELF' else None, 'parameters': {
               'player_only': True, 'typed': {'source': source, 'effects': copy.deepcopy(effects),
               'numbers': numbers or {'cl': 18, 'pb': 6, 'save_dc': 50, 'attack_bonus': 100, 'key_mod': 4},
               'duration': {'kind': 'instant'}, 'riders': [], **copy.deepcopy(typed_extra or {})}}, 'costs': []}
    bundle['action_catalog'].append(row)
    bundle['actor_template']['action_ids'].append(source)
    bundle.pop('bundle_sha256', None)
    bundle['bundle_sha256'] = canonical_sha256(bundle)


def p(x, y, z=0):
    return Position(x=x, y=y, z=z)


def yard():
    return to_battlefield(normalize_map({
        "display_name": "Flanking yard", "width_squares": 28, "height_squares": 14,
        "walls": [], "ambient": {"time_of_day": "day"},
    }))


def places(attacker=(4, 5), partner=(6, 5), target=(5, 5)):
    return {aid: p(*xyz).model_dump()
            for aid, xyz in ((OWNER, attacker), (ALLY, partner), (FOE, target))}


def attack(combat, table, mid, target, name="Unarmed Strike"):
    choice = candidate(combat, mid, name, target=target)
    settle(table, mid, choice.candidate_id)
    return choice.source_definition_id


def attack_receipt(engine, actor, target, source):
    return next(e.payload for e in reversed(engine.events) if e.event_type == "ATTACK_ROLLED"
                and e.actor_id == actor and e.target_ids == (target,) and e.source_definition_id == source)


@pytest.mark.parametrize(("partner", "name", "expected"), [
    ((6, 5), "Unarmed Strike", "ADVANTAGE"),
    ((6, 6), "Unarmed Strike", "ADVANTAGE"),
    ((6, 5), "Practice Bow", "NORMAL"),
], ids=["opposite-side", "opposite-corner", "ranged"])
def test_flanking_melee_roll_commits_with_a_reason(tmp_path, partner, name, expected):
    diagonal = partner[1] == 6

    def bow(bundles):
        sealed_native_attack(bundles[0], "Practice Bow", range_ft=30, modifier=0)

    combat, table, mid = fixture(tmp_path, [], positions=places(
        (4, 4) if diagonal else (4, 5), partner),
        battlefield=yard(), bundle_transform=bow if name == "Practice Bow" else None)
    source = attack(combat, table, mid, FOE, name)
    roll = attack_receipt(reload(tmp_path, mid), OWNER, FOE, source)
    assert roll["mode"] == expected
    assert len(roll["dice"]) == (2 if expected == "ADVANTAGE" else 1)
    assert any(r["effect"] == "Flanking" for r in roll.get("mode_sources", ())) == (expected == "ADVANTAGE")


@pytest.mark.parametrize(("far_actor", "weapon_id", "reach", "expected"), [
    (ALLY, "ji", 10, "ADVANTAGE"),
    (ALLY, "bi_shou", 5, "NORMAL"),
    (OWNER, "ji", 10, "ADVANTAGE"),
], ids=["reach-ally", "short-reach-ally", "reach-attacker"])
def test_each_flanker_needs_its_own_melee_reach(tmp_path, far_actor, weapon_id, reach, expected):
    kit = {"starting_kit": {"items": [{"item_id": f"tianxia.mortal.weapon.{weapon_id}"}]}}
    far_ally = far_actor == ALLY
    # A turn-only Lunge variant does not let this ally threaten from 10 feet.
    ally_talents = ("tianxia.talent.the_piercing_needle.lunge_thrust_1_turn",) if weapon_id == "bi_shou" else ()
    combat, table, mid = fixture(
        tmp_path, [], ally_talents=ally_talents,
        ally_kit=kit if far_ally else None, owner_kit=None if far_ally else kit,
        positions=places((4, 5) if far_ally else (3, 5), (7, 5) if far_ally else (6, 5)),
        battlefield=yard(),
    )
    name = "Unarmed Strike" if far_ally else "Ji (Halberd) attack"
    source = attack(combat, table, mid, FOE, name)
    engine = reload(tmp_path, mid)
    assert physical_melee_reach(engine, engine.state.actors[far_actor]) == reach
    if ally_talents:
        assert any(a.owner_id == ALLY and a.parameters.get("lunge") and a.range_ft == 10
                   for a in engine.action_catalog.values())
    roll = attack_receipt(engine, OWNER, FOE, source)
    assert roll["mode"] == expected
    assert any(r["effect"] == "Flanking" for r in roll.get("mode_sources", ())) == (expected == "ADVANTAGE")


def reach_ally_and_disarming_foe(tmp_path):
    """The reach-ally fight above (the ally's Ji reaches the foe from 10 feet), with a typed Disarm sealed on the foe."""
    def knock_away(bundles):
        seal(bundles[2], "Knock away", [{"type": "condition", "condition": "disarmed", "applies_to": "target"}],
             target="ANY_CREATURE")

    kit = {"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon.ji"}]}}
    return fixture(tmp_path, [], ally_kit=kit, positions=places((4, 5), (7, 5)), battlefield=yard(),
                   bundle_transform=knock_away)


def knocked_away(engine):
    """The ally's weapon action that the Disarm disabled."""
    return next(c.data["disables_action"] for c in engine.state.actors[ALLY].conditions.values()
                if c.condition_id == "condition:typed.disarmed")


def test_a_knocked_away_reach_weapon_does_not_flank_until_it_is_picked_up(tmp_path):
    # Chapter 11, line 123, flanking condition 2: only a melee attack the flanker can make now counts.
    combat, table, mid = reach_ally_and_disarming_foe(tmp_path)

    def strike():
        source = attack(combat, table, mid, FOE)
        engine = reload(tmp_path, mid)
        roll = attack_receipt(engine, OWNER, FOE, source)
        assert any(r["effect"] == "Flanking" for r in roll.get("mode_sources", ())) == (roll["mode"] == "ADVANTAGE")
        return engine, roll["mode"]

    engine, mode = strike()
    assert physical_melee_reach(engine, engine.state.actors[ALLY]) == 10
    assert mode == "ADVANTAGE"

    turn(table, mid, FOE)
    attack(combat, table, mid, ALLY, "Knock away")
    turn(table, mid, OWNER)
    engine, mode = strike()
    weapon = knocked_away(engine)
    assert engine.action_catalog[weapon].range_ft == 10
    assert mode == "NORMAL"
    assert not flanks(engine, engine.state.actors[OWNER], engine.state.actors[FOE])

    turn(table, mid, ALLY)
    pick_up = next(c for c in combat._load_session(mid).engine.legal_candidates()
                   if c.source_definition_id == weapon + ".pickup")
    settle(table, mid, pick_up.candidate_id)
    turn(table, mid, OWNER)
    engine, mode = strike()
    assert all(c.data.get("disables_action") != weapon for c in engine.state.actors[ALLY].conditions.values())
    assert physical_melee_reach(engine, engine.state.actors[ALLY]) == 10
    assert mode == "ADVANTAGE"


def test_melee_reach_of_a_disarmed_creature_is_its_unarmed_reach(tmp_path):
    combat, table, mid = reach_ally_and_disarming_foe(tmp_path)
    engine = reload(tmp_path, mid)
    assert physical_melee_reach(engine, engine.state.actors[ALLY]) == 10
    turn(table, mid, FOE)
    attack(combat, table, mid, ALLY, "Knock away")
    engine = reload(tmp_path, mid)
    assert engine.action_catalog[knocked_away(engine)].range_ft == 10
    unarmed = next(a for a in engine.action_catalog.values()
                   if a.owner_id == ALLY and a.source_definition_id.endswith(".natural.unarmed_strike"))
    assert physical_melee_reach(engine, engine.state.actors[ALLY]) == unarmed.range_ft == 5


@pytest.fixture
def trio():
    ids = (OWNER, ALLY, FOE)
    spots = {OWNER: p(4, 5).model_dump(), ALLY: p(6, 5).model_dump(), FOE: p(5, 5).model_dump()}
    engine = Gate4ControllerEngine(ROOT, match_seed="FLANK", battlefield=yard(),
        typed_bundles=(foe_bundle(OWNER), foe_bundle(ALLY), foe_bundle(FOE)),
        actor_footprints={aid: standard_actor_footprint() for aid in ids},
        roster_setup={"primary_actor_ids": list(ids), "starting_positions": spots,
                      "team_by_actor": {OWNER: "team:a", ALLY: "team:a", FOE: "team:b"}})
    return engine, *(engine.state.actors[aid] for aid in ids)


def shape(engine, actor, cells):
    engine.actor_footprints[actor.entity_id] = ActorFootprintDefinition(
        footprint_id="footprint:flank.test", source_definition_id="test:shape",
        width_cells=1 + max(x for x, _ in cells), height_cells=1 + max(y for _, y in cells),
        occupied_relative_cells=tuple(p(*cell) for cell in cells))


L = ((0, 0), (1, 0), (0, 1))
U = ((0, 0), (1, 0), (2, 0), (0, 1), (2, 1))


@pytest.mark.parametrize(("strike", "partner", "enemy", "footprint", "expected"), [
    ((4, 5), (5, 6), (5, 5), None, False),
    ((4, 5), (5, 5), (5, 5), None, False),
    ((4, 5), (5, 4), (5, 5), None, False),
    ((4, 6), (6, 6), (5, 5), L, True),
    ((4, 4), (6, 6), (5, 5), L, True),
    ((4, 6), (8, 6), (5, 5), U, True),
    ((4, 5, 2), (6, 5, 2), (5, 5, 1), None, True),
    ((5, 5, 2), (5, 5), (5, 5, 1), None, True),
    ((5, 5, 2), (4, 5, 1), (5, 5, 1), None, False),
], ids=["adjacent-side", "overlap", "touch-only", "L-sides", "L-corners", "U-two-stretches",
        "horizontal-projection", "above-below", "above-beside"])
def test_exact_occupied_space_geometry(trio, strike, partner, enemy, footprint, expected):
    engine, attacker, ally, target = trio
    attacker.position, ally.position, target.position = p(*strike), p(*partner), p(*enemy)
    if footprint:
        shape(engine, target, footprint)
    assert flanks(engine, attacker, target) is expected


def test_large_flanker_may_choose_an_adjacent_square_other_than_its_anchor(trio):
    engine, attacker, ally, target = trio
    attacker.position, ally.position = p(3, 5), p(7, 5)
    shape(engine, attacker, ((0, 0), (1, 0), (0, 1), (1, 1)))
    shape(engine, target, ((0, 0), (1, 0), (0, 1), (1, 1)))
    assert flanks(engine, attacker, target)


@pytest.mark.parametrize(("size", "count"), [(1, 4), (2, 10), (3, 20)])
def test_square_footprint_flanking_counts(trio, size, count):
    engine, attacker, ally, target = trio
    cells = {(x, y) for x in range(size) for y in range(size)}
    shape(engine, target, cells)
    ring = [p(5 + x, 5 + y) for x in range(-1, size + 1) for y in range(-1, size + 1)
            if (x, y) not in cells]
    pairs = 0
    for a, b in combinations(ring, 2):
        attacker.position, ally.position = a, b
        pairs += flanks(engine, attacker, target)
    assert pairs == count


@pytest.mark.parametrize("condition", ["incapacitated", "blinded", "non-creature"])
def test_only_creatures_who_can_see_and_are_not_incapacitated_flank(trio, condition):
    engine, attacker, ally, target = trio
    assert flanks(engine, attacker, target)
    if condition == "non-creature":
        assert not flanks(engine, attacker, target, allies=(senses.cell_probe(ally.position),))
    else:
        for subject in (ally, attacker):
            subject.conditions["test"] = ConditionInstance(instance_id="test",
                condition_id="condition:typed." + condition, source_definition_id="test:condition",
                source_actor_id=subject.entity_id, target_id=subject.entity_id, applied_sequence=0)
            assert not flanks(engine, attacker, target)
            del subject.conditions["test"]


def test_a_cannot_be_flanked_condition_stops_flanking(trio):
    # The rule's own escape hatch: the target's standing condition rows can refuse flanking.
    engine, attacker, ally, target = trio
    assert flanks(engine, attacker, target)
    target.conditions["test"] = ConditionInstance(instance_id="test",
        condition_id="condition:typed.test_no_flank", source_definition_id="test:condition",
        source_actor_id=target.entity_id, target_id=target.entity_id, applied_sequence=0,
        data={"cannot_be_flanked": True})
    assert not flanks(engine, attacker, target)


def defender_positions():
    return {**places(attacker=(6, 5), partner=(6, 8), target=(5, 5)),
            FOE_ALLY: p(7, 5).model_dump()}


def test_an_area_rule_removes_only_flanking_from_hostile_attacks_against_its_side(tmp_path):
    # A test-only zone row carrying the printed attack-mode-removal rule: who="hostile",
    # against="ally", remove=["ADVANTAGE:flanking"] (combat/ext/attack_mode_removal.py area_rows).
    def field(bundles):
        seal(bundles[0], "Test footing field", [{"type": "zone", "attack_mode_removal": {
            "remove": ["ADVANTAGE:flanking"], "who": "hostile", "against": "ally"}}],
            target="SELF", numbers={"cl": 15, "pb": 5, "save_dc": 16, "attack_bonus": 10, "key_mod": 4},
            typed_extra={"area": {"shape": "sphere", "size_ft": 60, "centered_on_self": True},
                         "duration": {"kind": "minutes", "amount": 1, "concentration": False},
                         "zone_spec": {"name": "Test footing field", "shape": "sphere", "size_ft": 60,
                                       "centered_on_self": True}})

    combat, table, mid = fixture(tmp_path, [], extra_foes=1, positions=defender_positions(),
                                 battlefield=yard(), bundle_transform=field)
    engine = reload(tmp_path, mid)
    assert flanks(engine, engine.state.actors[FOE], engine.state.actors[OWNER])
    settle(table, mid, candidate(combat, mid, "Test footing field").candidate_id)
    turn(table, mid, FOE)
    source = attack(combat, table, mid, OWNER)
    engine = reload(tmp_path, mid)
    attacker, owner, ally, other = (engine.state.actors[aid] for aid in (FOE, OWNER, ALLY, FOE_ALLY))
    roll = attack_receipt(engine, FOE, OWNER, source)
    assert roll["mode"] == "NORMAL"
    assert "ADVANTAGE:flanking" in roll["attack_mode_removed"]
    assert all(r["effect"] != "Flanking" for r in roll.get("mode_sources", ()))
    assert "ADVANTAGE:flanking" in attack_modes.removed(engine, attacker, ally, False)
    assert "ADVANTAGE:flanking" not in attack_modes.removed(engine, owner, attacker, False)
    assert "ADVANTAGE:flanking" not in attack_modes.removed(engine, attacker, other, False)
    outside = attacker.model_copy(update={"position": p(24, 5)})
    assert "ADVANTAGE:flanking" not in attack_modes.removed(engine, outside, owner, False)

    # The same target-specific Advantage field Sudden Flank writes. The Court
    # removes the geometry contribution (and its receipt), not this modifier.
    engine._add_modifier(attacker, "tianxia.talent.athletics.dizzying_tumble_sudden_flank_motion", "attack_mode_vs", "SET",
                         f"ADVANTAGE:{OWNER}", "NEXT_ATTACK", expires_on="CONSUMED")
    both = engine._attack_mode(attacker, owner, removed=(), ranged=False)
    assert both == "ADVANTAGE" and sum(r["kind"] == "advantage" for r in both.mode_sources) == 2
    tokens = attack_modes.removed(engine, attacker, owner, False)
    mode = engine._attack_mode(attacker, owner, removed=tokens, ranged=False)
    assert mode == "ADVANTAGE"
    assert all(r["effect"] != "Flanking" for r in mode.mode_sources)


@pytest.mark.parametrize(("ally_at", "foe_at", "expected"), [
    ((5, 5), (14, 5), "DISADVANTAGE"),   # the shot crosses far more than 10 ft of the field
    ((9, 5), (14, 5), "NORMAL"),          # only the last few feet of the shot are inside
    ((9, 5), (3, 5), "NORMAL"),           # both inside: the printed exception
], ids=["crossing-deep", "crossing-short", "both-inside"])
def test_a_typed_ranged_crossing_zone_penalizes_only_long_shots_through_it(tmp_path, ally_at, foe_at, expected):
    """A test-only zone typed as a ranged-crossing penalty (disadvantage on ranged
    attacks passing through at least 10 ft of it): the seam reads any zone's typed
    rows, names the zone in the roll receipt, and the ranged preview agrees."""
    def thicket(bundles):
        seal(bundles[0], "Test thicket field", [
            {"type": "disadvantage", "on": "ranged attacks", "distance_ft": 10,
             "applies_to": "attacker", "roll_target": None},
            {"type": "zone"}], target="SELF",
            numbers={"cl": 15, "pb": 5, "save_dc": 16, "attack_bonus": 10, "key_mod": 4},
            typed_extra={"area": {"shape": "sphere", "size_ft": 20, "centered_on_self": True},
                         "duration": {"kind": "minutes", "amount": 1, "concentration": False},
                         "zone_spec": {"name": "Test thicket field", "shape": "sphere", "size_ft": 20,
                                       "centered_on_self": True}})
        sealed_native_attack(bundles[2], "Practice Bow", range_ft=120)

    combat, table, mid = fixture(tmp_path, [], positions=places((6, 5), ally_at, foe_at),
                                 battlefield=yard(), bundle_transform=thicket)
    settle(table, mid, candidate(combat, mid, "Test thicket field").candidate_id)
    turn(table, mid, FOE)
    source = attack(combat, table, mid, ALLY, "Practice Bow")
    engine = reload(tmp_path, mid)
    roll = attack_receipt(engine, FOE, ALLY, source)
    assert roll["mode"] == expected
    assert len(roll["dice"]) == (2 if expected == "DISADVANTAGE" else 1)
    if expected == "DISADVANTAGE":
        assert any(r["effect"] == "Test thicket field" and "10" in r["why"]
                   for r in roll.get("mode_sources", ()) if r["kind"] == "disadvantage"), roll
    foe_actor, ally_actor = engine.state.actors[FOE], engine.state.actors[ALLY]
    preview = attack_modes.presentation_modes(engine, foe_actor, ally_actor, ranged=True)
    assert ("DISADVANTAGE" in preview) == (expected == "DISADVANTAGE")


@pytest.mark.parametrize("personal", [False, True])
def test_both_ai_scorers_use_the_native_flanking_squares(trio, monkeypatch, personal):
    if personal:
        monkeypatch.setenv("CF_COMBAT_AI_SLICES_1_2", "1")
    else:
        monkeypatch.delenv("CF_COMBAT_AI_SLICES_1_2", raising=False)
    engine, actor, ally, target = trio
    actor.position, ally.position = p(3, 5), p(6, 6)
    engine.state.current_actor_id = actor.entity_id
    engine.state.current_slot_index = engine.state.initiative_order.index(actor.entity_id)
    engine._system_start_turn()
    policy, _ = PolicyLibrary(ROOT).for_actor(actor.entity_id)
    context = build_decision_context(engine, policy, for_ai=True)
    plan = TurnPlan(context)
    situation = Situation(context, plan)
    baseline = TurnPlan(context.model_copy(update={"tactics": {**context.tactics, "flank_positions": {}}}))
    for destination, expected in ((p(4, 4), True), (p(4, 5), False)):
        move = next(c for c in context.legal_candidates if c.kind == "MOVE" and c.destination == destination)
        projected = actor.model_copy(update={"position": destination})
        assert flanks(engine, projected, target) is expected
        assert situation.features(move)["flank"] == 8 * expected
        assert plan.movement_value(move) - baseline.movement_value(move) == expected * plan.weights.get("ally_support", 1)
