"""Destructible objects and structures on the map (owner 2026-09-29, task O): placed on the map, attackable, worked out per
D&D 5.5e (AC by material, HP by size, Damage Threshold, Immunity), and used by the abilities whose text damages objects.

Engine-level: a real character is compiled and the real actions run on a Gate4 engine whose battlefield carries the map's
objects (combat/ext/objects.py). The attack die is forced (13-19: a hit that is not a critical; 2: a miss) so a test does not
wait on luck; damage dice are the roller's own, read back from engine.rolls."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from combat import object_rules
from combat import objects as objects_ext
from combat.factory_compiler import compile_character
from combat.gate2_runtime_models import ActionIntent
from combat.gate3_reducer import Gate3EventReducer
from combat.gate4_engine import Gate4ControllerEngine
from combat.history_feed import format_history_feed
from combat.tabletop import battlefield_as_map, normalize_map, to_battlefield
from tests.generic_reactions_support import FOE, foe_bundle
from tests.test_carry import KIT
from tests.test_zones import SHEET

ROOT = Path(__file__).resolve().parents[1]
ME = "actor:factory.tabik"
FU = {"item_id": "tianxia.mortal.weapon.fu", "name": "Fu (Short Axe)", "quantity": 1}
FOCUS = "resource:core.martial_focus"
DTD = "tianxia.subpath.qi.dust_cultivator.feature.dust_to_dust"
YARD = [{"id": 1, "kind": "door", "x": 4, "y": 6}, {"id": 2, "kind": "crate", "x": 3, "y": 7},
        {"id": 3, "kind": "wall_section", "x": 9, "y": 6, "threshold": 10}, {"id": 4, "kind": "barrel", "x": 4, "y": 5, "threshold": 8}]


def build(aspect, talents, axe=False, path=(), base=(), cl=None):
    kit = {"items": [*KIT["items"], *([FU] if axe else [])]}
    sheet = {**SHEET, "equipment": [{"starting_kit": kit}],
             "aspects_and_talents": {"aspect_record_ids": [aspect] if aspect else [], "automatic_aspect_component_record_ids": list(base),
                                     "learned_talent_record_ids": list(talents)}}
    if cl is not None:
        sheet["identity"] = {**sheet["identity"], "cultivation_level": cl}
    if path:
        sheet["path_and_subpath"] = {"path_feature_record_ids": list(path)}
    return compile_character(sheet, actor_id=ME)


def fight(bundle, objects=YARD, seed="OBJ1", foe=(14, 6)):
    document = normalize_map({"display_name": "Yard", "width_squares": 20, "height_squares": 14, "objects": objects,
                              "starts": {"team1": [[3, 6]], "team2": [list(foe)]}})
    engine = Gate4ControllerEngine(ROOT, match_seed=seed, typed_bundles=(bundle, foe_bundle()), battlefield=to_battlefield(document),
                                   roster_setup={"primary_actor_ids": [ME, FOE], "team_by_actor": {ME: "team:a", FOE: "team:b"},
                                                 "starting_positions": {ME: {"x": 3, "y": 6}, FOE: {"x": foe[0], "y": foe[1]}}})
    engine.state.current_slot_index = engine.state.initiative_order.index(ME)
    engine.state.current_actor_id = ME
    engine._system_start_turn()
    return engine


def force_d20(engine, low, high):
    """Every d20 lands in low..high (rerolled from the seeded stream until it does)."""
    original = getattr(engine.roller, "_real_d20", None) or engine.roller.d20  # forcing again replaces, never stacks
    engine.roller._real_d20 = original

    def d20(**kwargs):
        while True:
            roll = original(**kwargs)
            if low <= int(roll.natural_result) <= high:
                return roll

    engine.roller.d20 = d20


def candidates(engine, name=None, target=None):
    rows = []
    for candidate in engine.legal_candidates():
        label = getattr(engine.action_catalog.get(candidate.source_definition_id), "display_name", "")
        if (name is None or label == name) and (target is None or target in candidate.target_ids):
            rows.append((label, candidate))
    return rows


def use(engine, name, target=None, at=None):
    """Run the named action (exact display name) against an object, or at a square; returns the events it made."""
    engine.state.actors[ME].action_available = True
    for label, candidate in candidates(engine, name, target):
        if at is not None and not (candidate.destination and (candidate.destination.x, candidate.destination.y) == at):
            continue
        before = len(engine.events)
        engine.execute_intent(ActionIntent(intent_id="x", decision_id=candidate.decision_id, candidate_id=candidate.candidate_id,
                                           state_version=candidate.state_version, actor_id=ME, target_ids=candidate.target_ids,
                                           destination=candidate.destination, option_ids=candidate.option_ids))
        return engine.events[before:]
    raise AssertionError(f"{name!r} was not offered against {target or at}: {sorted({label for label, _ in candidates(engine)})}")


def updates(events):
    return [event for event in events if event.event_type == "OBJECT_UPDATED"]


def lost(engine, object_id, events):
    """Hit points the object lost to these events."""
    rows = updates(events)
    return sum(int((row.payload.get("damage") or {}).get("taken", 0)) for row in rows if row.payload["object"]["object_id"] == object_id)


def damage_dice(engine, events_from):
    return sum(int(roll.total) for roll in engine.rolls[events_from:] if str(roll.reason).startswith("DAMAGE"))


def proficiency_bonus(engine, feature_id):
    """The Proficiency Bonus the character's own row for this talent carries (the sheet's, not a guess)."""
    for on in ("attack", "direct", "technique"):
        rows = [row for row in objects_ext._rows(engine, ME, on) if row["feature_id"] == feature_id]
        if rows:
            return int(rows[0]["pb"])
    raise AssertionError(f"no object_damage row for {feature_id}")


def names(bundle):
    return {row["display_name"] for row in bundle["action_catalog"]}


# ------------------------------------------------------------------------------------------------ the rules of an object
def stand_in(hp=20, threshold=None, immune=("POISON", "PSYCHIC"), vulnerable=(), resist=()):
    return SimpleNamespace(current_hp=hp, damage_threshold=threshold, damage_immunities=tuple(immune),
                           component={"vulnerable": list(vulnerable), "resist": list(resist)})


def test_damage_threshold_immunity_resistance_and_double_apply_in_the_owners_order():
    """Body Refining R8 / Compendium glossary: threshold on the whole instance, then immunity, then resistance and
    vulnerability, then "double" once."""
    wall = stand_in(threshold=10)
    assert object_rules.work_out([(6, "SLASHING"), (3, "FIRE")], wall)["total"] == 0  # 9 is under 10: no effect at all
    assert object_rules.work_out([(6, "SLASHING"), (4, "FIRE")], wall)["total"] == 10  # the instance, not each packet, meets it
    assert object_rules.work_out([(9, "SLASHING")], wall, reduce_threshold=2)["total"] == 9  # threshold 8 for this attack
    assert object_rules.work_out([(1, "SLASHING")], wall, ignore_threshold=True)["total"] == 1
    assert object_rules.work_out([(8, "POISON"), (5, "PSYCHIC"), (4, "FORCE")], stand_in())["total"] == 4  # every object
    assert object_rules.work_out([(9, "FIRE")], stand_in(resist=["FIRE"]))["total"] == 4  # half, rounded down
    assert object_rules.work_out([(9, "FIRE")], stand_in(resist=["FIRE"]), ignore_resistance=True)["total"] == 9
    assert object_rules.work_out([(5, "FIRE")], stand_in(vulnerable=["FIRE"]))["total"] == 10
    doubled = object_rules.work_out([(7, "SLASHING")], wall, multiplier=2)
    assert doubled["total"] == 0  # 7 never meets the threshold, so there is nothing to double
    assert object_rules.work_out([(11, "SLASHING")], wall, multiplier=2, reduce_threshold=1)["total"] == 22
    resisted = object_rules.work_out([(9, "FIRE")], stand_in(resist=["FIRE"]), multiplier=2)
    assert resisted["total"] == 8  # halved (4) then doubled once, never doubled first (9 x 2 // 2 would be 9)


def test_materials_and_sizes_set_ac_and_hit_points_and_every_object_is_immune_to_poison_and_psychic():
    door, crate, wall = (object_rules.stats({"kind": kind}) for kind in ("door", "crate", "wall_section"))
    assert (door["ac"], door["hp"]) == (15, 18) and door["blocks"]  # wood, medium, resilient (2024 DMG)
    assert (crate["ac"], crate["hp"]) == (15, 3) and not crate["blocks"]  # wood, small, fragile
    assert (wall["ac"], wall["hp"]) == (17, 27)  # stone, large, resilient
    assert object_rules.stats({"kind": "custom", "material": "adamantine", "ac": 0})["ac"] == 23
    assert object_rules.stats({"kind": "door", "hp": 40, "ac": 12, "threshold": 5})["hp"] == 40  # the placement's own numbers win
    assert set(door["immune"]) == {"POISON", "PSYCHIC"} and object_rules.stats({"kind": "ice_block"})["vulnerable"] == ("FIRE",)


# ------------------------------------------------------------------------------------------------ the map
def test_a_map_keeps_valid_objects_only_and_the_arena_gives_them_back():
    document = normalize_map({"display_name": "Yard", "width_squares": 10, "height_squares": 8, "objects": [
        {"id": 1, "kind": "door", "x": 2, "y": 3, "hp": 40, "threshold": 5, "immune": ["fire"]},
        {"id": 1, "kind": "crate", "x": 3, "y": 3},  # a repeated id is renumbered
        {"id": 9, "kind": "dragon", "x": 1, "y": 1},  # not a known kind
        {"id": 10, "kind": "barrel", "x": 30, "y": 1},  # off the map
        {"id": 11, "kind": "chest", "x": "a", "y": 1}]})
    rows = document["objects"]
    assert [(row["kind"], row["x"], row["y"]) for row in rows] == [("door", 2, 3), ("crate", 3, 3)]
    assert rows[0]["hp"] == 40 and rows[0]["threshold"] == 5 and rows[0]["immune"] == ["FIRE"] and rows[1]["id"] != rows[0]["id"]
    assert to_battlefield(document)["map_objects"] == rows
    assert battlefield_as_map(to_battlefield(document))["objects"] == rows
    assert normalize_map({"display_name": "Bare", "width_squares": 6, "height_squares": 6})["objects"] == []


def test_objects_are_real_at_the_first_decision_and_a_standing_door_blocks_its_square():
    engine = fight(build(None, []))
    door = engine.state.objects["object:map.1"]
    assert (door.ac, door.current_hp, door.maximum_hp, door.object_kind) == (15, 18, 18, "door")
    assert set(door.damage_immunities) == {"POISON", "PSYCHIC"} and engine.state.objects["object:map.3"].damage_threshold == 10
    assert (4, 6) in engine.grid.blocked and (3, 7) not in engine.grid.blocked  # a door fills its square, a crate does not
    assert [obj.object_id for obj in engine.state.objects.values()].count("object:map.1") == 1


# ------------------------------------------------------------------------------------------------ Attack an object
AXE_ATTACK = "Attack an object: Fu (Short Axe)"


def history(engine):
    """The fight feed the table shows, in its own words."""
    rows = format_history_feed([event.model_dump(mode="json") for event in engine.events], [], pre_state=None,
                               post_state=engine.state.model_dump(mode="json"), actor_names={ME: "Tabik", FOE: "Foe"},
                               definition_names={aid: row.display_name for aid, row in engine.action_catalog.items()})
    return [row["summary"] for row in rows]


def test_attack_an_object_hits_misses_and_a_destroyed_door_opens_its_square():
    engine = fight(build(None, [], axe=True))
    force_d20(engine, 2, 2)
    events = use(engine, AXE_ATTACK, "object:map.1")
    assert not updates(events) and engine.state.objects["object:map.1"].current_hp == 18
    miss = next(event for event in events if event.event_type == "ATTACK_ROLLED")
    assert miss.payload["target_ac"] == 15 and miss.payload["provisional_hit"] is False
    force_d20(engine, 13, 19)
    for _ in range(30):
        rolls_before = len(engine.rolls)
        hp = engine.state.objects["object:map.1"].current_hp
        events = use(engine, AXE_ATTACK, "object:map.1")
        taken = lost(engine, "object:map.1", events)
        assert taken == damage_dice(engine, rolls_before)  # no talent: the axe's own die, nothing added
        assert hp - engine.state.objects["object:map.1"].current_hp == min(hp, taken)
        if engine.state.objects["object:map.1"].destroyed:
            break
    door = engine.state.objects["object:map.1"]
    assert door.destroyed and door.current_hp == 0 and (4, 6) not in engine.grid.blocked
    assert not any("object:map.1" in c.target_ids for _, c in candidates(engine, AXE_ATTACK))  # nothing left to swing at
    lines = history(engine)
    assert any("dealt" in line and "damage to Wooden door" in line and "hit points left" in line for line in lines)
    assert any("Wooden door is destroyed and its square is open" in line for line in lines)
    assert not any("Not automated" in line for line in lines)


def test_a_saved_fight_replays_object_damage_from_the_events():
    engine = fight(build(None, [], axe=True))
    before = engine.state.model_copy(deep=True)
    first = len(engine.events)
    force_d20(engine, 13, 19)
    for _ in range(4):
        use(engine, AXE_ATTACK, "object:map.2")
        if engine.state.objects["object:map.2"].destroyed:
            break
    crate = engine.state.objects["object:map.2"]
    assert crate.current_hp < crate.maximum_hp
    reducer = Gate3EventReducer()
    for event in engine.events[first:]:
        reducer.apply_event(before, event)
    assert before.objects["object:map.2"].model_dump(mode="json") == crate.model_dump(mode="json")


# ------------------------------------------------------------------------------------------------ axe and fist talents
def one_hit(engine, name, target, tries=40):
    """Run the action until it lands; returns (hit points lost, damage dice rolled)."""
    for _ in range(tries):
        rolls_before = len(engine.rolls)
        events = use(engine, name, target)
        if any(event.payload.get("provisional_hit") for event in events if event.event_type == "ATTACK_ROLLED"):
            return lost(engine, target, events), damage_dice(engine, rolls_before), events
    raise AssertionError("no hit")


def test_gate_splitting_blow_is_paid_three_ways_and_cuts_the_threshold_by_proficiency_bonus():
    bundle = build("tianxia.aspect.axes", ["TAL_AXES_CAST_AXE", "tianxia.talent.axes.shield_wall_splitter_gate_splitting_blow_split"], axe=True)
    variants = {name for name in names(bundle) if name.startswith(AXE_ATTACK + " + Gate-Splitting Blow")}
    assert variants == {AXE_ATTACK + f" + Gate-Splitting Blow (1 {way})" for way in ("qi", "stamina", "martial focus")}
    engine = fight(bundle, objects=[{"id": 1, "kind": "barrel", "x": 4, "y": 6, "threshold": 8, "hp": 999}])
    force_d20(engine, 13, 19)
    # a plain axe blow (1d6 + 2d8 never in it) under a threshold of 8 does nothing whenever it is under 8 ...
    plain = [one_hit(engine, AXE_ATTACK, "object:map.1")[:2] for _ in range(10)]
    assert all((taken == 0) == (rolled < 8) for taken, rolled in plain)
    assert any(taken == 0 for taken, _rolled in plain)
    # ... Gate-Splitting Blow adds 2d8 slashing to the same instance and cuts the threshold by the Proficiency Bonus
    pb = proficiency_bonus(engine, "tianxia.talent.axes.shield_wall_splitter_gate_splitting_blow_split#gate_splitting_blow")
    spent_before = dict(engine.state.actors[ME].resources)
    for _ in range(10):
        taken, rolled, events = one_hit(engine, AXE_ATTACK + " + Gate-Splitting Blow (1 qi)", "object:map.1")
        assert rolled >= 3 and (taken == 0) == (rolled < 8 - pb)
        if taken:
            assert taken == rolled
            break
    assert engine.state.actors[ME].resources != spent_before  # the Qi was paid


def test_great_destroyer_doubles_a_melee_weapon_only_while_martial_focus_is_held():
    engine = fight(build("tianxia.aspect.berserker", ["tianxia.talent.berserker.great_destroyer_ruin"], axe=True),
                   objects=[{"id": 1, "kind": "door", "x": 4, "y": 6, "hp": 999}])
    force_d20(engine, 13, 19)
    engine.state.actors[ME].resources[FOCUS] = 0
    taken, rolled, _events = one_hit(engine, AXE_ATTACK, "object:map.1")
    assert taken == rolled
    engine.state.actors[ME].resources[FOCUS] = 1
    taken, rolled, events = one_hit(engine, AXE_ATTACK, "object:map.1")
    assert taken == rolled * 2
    assert "double damage" in updates(events)[0].payload["damage"]["notes"]


def test_iron_fist_unarmed_strike_adds_proficiency_bonus_and_world_tempering_ignores_the_threshold():
    bundle = build("tianxia.aspect.iron_fist", ["tianxia.talent.iron_fist.iron_meridian_body_automatic_realm_evolution_at_cl_5", "tianxia.talent.iron_fist.sovereign_empty_hand_techniques#world_tempering_body"])
    assert "Attack an object: Unarmed Strike" in names(bundle)
    engine = fight(bundle, objects=[{"id": 1, "kind": "door", "x": 4, "y": 6, "hp": 999, "threshold": 30}])
    force_d20(engine, 13, 19)
    engine.state.actors[ME].resources[FOCUS] = 0
    taken, _rolled, _events = one_hit(engine, "Attack an object: Unarmed Strike", "object:map.1")
    assert taken == 0  # a threshold of 30 stops an unarmed strike
    engine.state.actors[ME].resources[FOCUS] = 1
    taken, rolled, events = one_hit(engine, "Attack an object: Unarmed Strike", "object:map.1")
    assert taken == rolled + proficiency_bonus(engine, "tianxia.talent.iron_fist.iron_meridian_body_automatic_realm_evolution_at_cl_5") and taken > 0  # threshold ignored; Iron Meridian Body's PB on top
    assert any("Damage Threshold of 30" in note for note in updates(events)[0].payload["damage"]["notes"])


def test_passive_object_talents_are_not_listed_as_not_automated():
    for aspect, talents in (("tianxia.aspect.axes", ["TAL_AXES_CAST_AXE", "tianxia.talent.axes.headsman_s_calm_work_axe_eye_execution_utility", "tianxia.talent.axes.shield_wall_splitter_gate_splitting_blow_split"]),
                            ("tianxia.aspect.iron_fist", ["tianxia.talent.iron_fist.iron_meridian_body_automatic_realm_evolution_at_cl_5", "tianxia.talent.iron_fist.sovereign_empty_hand_techniques#world_tempering_body"]),
                            ("tianxia.aspect.berserker", ["tianxia.talent.berserker.great_destroyer_ruin"])):
        skipped = build(aspect, talents, axe=True)["diagnostics"]["skipped"]
        assert not [name for kind in ("passive", "reaction", "not_typed") for name in skipped.get(kind) or []]


# ------------------------------------------------------------------------------------------------ direct attacks
def test_unmake_barrier_and_the_lance_attack_an_object_and_ignore_its_threshold_but_still_hit_creatures():
    bundle = build("tianxia.aspect.void", ["tianxia.talent.void.nullifying_strikes_barrier_erasure_spell_consumption#unmake_barrier", "tianxia.talent.void.sovereign_erasure_arts#heaven_emptying_lance"])
    assert {"Unmake Barrier", "Heaven-Emptying Lance"} <= names(bundle)  # the feature block must not swallow the action
    for action in ("Unmake Barrier", "Heaven-Emptying Lance"):
        engine = fight(bundle, objects=[{"id": 3, "kind": "wall_section", "x": 8, "y": 3, "threshold": 30, "hp": 999}], foe=(8, 8))
        force_d20(engine, 15, 19)
        assert candidates(engine, action, FOE)  # still aimed at a creature as before
        events = use(engine, action, "object:map.3")
        hit = next(event for event in events if event.event_type == "ATTACK_ROLLED")
        assert hit.payload["target_ac"] == 17 and hit.payload["provisional_hit"]
        assert lost(engine, "object:map.3", events) > 0  # a threshold of 30 did not stop it
        assert any("ignored its Damage Threshold of 30" in note for note in updates(events)[0].payload["damage"]["notes"])


def test_unmake_barrier_doubles_damage_to_a_temporary_barrier_only():
    # Bible (Unmake Barrier): "This damage ignores ordinary object Damage Thresholds and deals double
    # damage to temporary supernatural Barriers." The direct row doubles only a temporary_barrier-tagged
    # map object; a plain object takes the roll once (ENGPUSH93). It also does not ignore artifact
    # protections: an artifact-tagged map object is not offered as a target (ENGPUSH93F2).
    bundle = build("tianxia.aspect.void", ["tianxia.talent.void.nullifying_strikes_barrier_erasure_spell_consumption#unmake_barrier"])
    objects = [{"id": 1, "kind": "crate", "x": 8, "y": 3, "hp": 999, "threshold": 0},
               {"id": 2, "kind": "crate", "x": 9, "y": 3, "hp": 999, "threshold": 30, "temporary_barrier": True},
               {"id": 3, "kind": "chest", "x": 10, "y": 3, "hp": 999, "threshold": 0, "artifact": True}]
    engine = fight(bundle, objects=objects, foe=(8, 8))
    assert candidates(engine, "Unmake Barrier", "object:map.1")  # an ordinary object is still offered
    assert not candidates(engine, "Unmake Barrier", "object:map.3")  # artifact protections stand

    def shot(target):
        # One shot per fresh engine, as in the test above: each shot spends the Action.
        engine = fight(bundle, objects=objects, foe=(8, 8))
        force_d20(engine, 15, 19)
        rolls_before = len(engine.rolls)
        events = use(engine, "Unmake Barrier", target)
        return lost(engine, target, events), damage_dice(engine, rolls_before)

    taken, rolled = shot("object:map.1")
    assert taken == rolled > 0  # an ordinary object: the roll once
    taken, rolled = shot("object:map.2")
    assert taken == 2 * rolled > rolled  # a temporary Barrier: doubled once, threshold of 30 ignored
    rows = [row for row in bundle["action_catalog"] if "tianxia.talent.void.nullifying_strikes_barrier_erasure_spell_consumption#unmake_barrier" in row["source_definition_id"]]
    assert rows  # the rider pin must see the technique's own catalog rows, not an empty filter
    riders = [line for row in rows for line in row["parameters"]["typed"].get("riders") or []]
    assert not any("double damage" in line for line in riders)  # no rider left


# ------------------------------------------------------------------------------------------------ creature-or-object attacks (OBJRET1)
def test_one_inch_heavenquake_hits_an_unattended_object_with_its_force_damage():
    # Bible: "Make one Unarmed Strike against a creature or object within reach. On a hit, add 4d8 Force
    # damage" and "One-Inch Heavenquake can damage unattended objects and temporary Barriers."
    bundle = build("tianxia.aspect.iron_fist", ["tianxia.talent.iron_fist.one_inch_heavenquake_action_touch_15_ft_cone_behind_target_expend_focus_or_3_cp"])
    assert "One-Inch Heavenquake (at an object)" in names(bundle)
    engine = fight(bundle, objects=[{"id": 1, "kind": "door", "x": 4, "y": 6, "hp": 999, "threshold": 0},
                                    {"id": 2, "kind": "crate", "x": 4, "y": 7, "hp": 999, "unattended": False}],
                   foe=(3, 5))
    force_d20(engine, 13, 19)
    engine.state.actors[ME].resources[FOCUS] = 1
    assert candidates(engine, "One-Inch Heavenquake", FOE)  # still aimed at a creature as before
    assert not candidates(engine, "One-Inch Heavenquake (at an object)", "object:map.2")  # unattended objects only
    rolls_before = len(engine.rolls)
    events = use(engine, "One-Inch Heavenquake (at an object)", "object:map.1")
    assert lost(engine, "object:map.1", events) == damage_dice(engine, rolls_before) > 0  # the strike's dice plus the 4d8 Force


def test_chain_bolt_lightning_lash_and_needle_flick_hit_objects_and_still_hit_creatures():
    # Bible: Chain Bolt "Target: One creature or object you can see"; Lightning Lash "Target: One creature or
    # unattended object you can see"; Needle Flick "Target: One creature or object".
    def object_name(engine, prefix, target):
        found = [label for label, _c in candidates(engine, None, target) if label.startswith(prefix)]
        assert found, f"{prefix} is not offered against {target}"
        return found[0]

    engine = fight(build("tianxia.aspect.lightning", ["tianxia.talent.lightning.current_beyond_the_skin_chain_bolt"]),
                   objects=[{"id": 1, "kind": "crate", "x": 8, "y": 6, "hp": 999, "threshold": 0}])
    force_d20(engine, 15, 19)
    assert candidates(engine, "Chain Bolt", FOE)
    rolls_before = len(engine.rolls)
    events = use(engine, object_name(engine, "Chain Bolt", "object:map.1"), "object:map.1")
    assert lost(engine, "object:map.1", events) == damage_dice(engine, rolls_before) > 0

    engine = fight(build("tianxia.aspect.lightning", ["TAL_LIGHTNING_LIGHTNING_LASH"]),
                   objects=[{"id": 1, "kind": "crate", "x": 8, "y": 6, "hp": 999, "threshold": 0},
                            {"id": 2, "kind": "crate", "x": 9, "y": 6, "hp": 999, "threshold": 0, "unattended": False}])
    force_d20(engine, 15, 19)
    assert not [label for label, _c in candidates(engine, None, "object:map.2") if label.startswith("Lightning Lash")]
    rolls_before = len(engine.rolls)
    events = use(engine, object_name(engine, "Lightning Lash", "object:map.1"), "object:map.1")
    assert lost(engine, "object:map.1", events) == damage_dice(engine, rolls_before) > 0

    engine = fight(build("tianxia.aspect.metal", ["TAL_METAL_NEEDLE_FLICK"]),
                   objects=[{"id": 1, "kind": "crate", "x": 8, "y": 6, "hp": 999, "threshold": 0}], foe=(14, 6))
    force_d20(engine, 15, 19)
    assert [label for label, _c in candidates(engine, None, FOE) if label.startswith("Needle Flick")]
    rolls_before = len(engine.rolls)
    events = use(engine, object_name(engine, "Needle Flick", "object:map.1"), "object:map.1")
    assert lost(engine, "object:map.1", events) == damage_dice(engine, rolls_before) > 0


def test_void_needle_damages_a_map_object_and_adds_proficiency_bonus_against_a_temporary_barrier():
    # Bible: "Target: One creature, object, or temporary Barrier"; Fray Barrier: "If the target is a temporary
    # Barrier, reduce its HP by your Proficiency Bonus in addition to the damage dealt."
    bundle = build("tianxia.aspect.void", ["TAL_VOID_VOID_NEEDLE"])
    objects = [{"id": 1, "kind": "crate", "x": 8, "y": 6, "hp": 999, "threshold": 0},
               {"id": 2, "kind": "crate", "x": 9, "y": 6, "hp": 999, "threshold": 0, "temporary_barrier": True}]

    def needle_at(target):
        # One shot per fresh engine, as in the Unmake Barrier test above: each shot spends the Action, so a
        # second shot on the same engine is not a legal turn to reuse, and the arithmetic is per hit.
        engine = fight(bundle, objects=objects, foe=(14, 6))
        force_d20(engine, 15, 19)
        if target == "object:map.2":
            assert engine.state.objects[target].component.get("temporary_barrier") is True
        found = [label for label, _c in candidates(engine, None, target) if label.startswith("Void Needle")]
        assert found, f"Void Needle is not offered against {target}"
        rolls_before = len(engine.rolls)
        events = use(engine, found[0], target)
        return engine, lost(engine, target, events), damage_dice(engine, rolls_before)

    _engine, taken, rolled = needle_at("object:map.1")
    assert taken == rolled > 0  # an ordinary object: Void Needle's damage only
    engine, taken, rolled = needle_at("object:map.2")
    pb = proficiency_bonus(engine, "TAL_VOID_VOID_NEEDLE")
    assert taken == rolled + pb > rolled  # a temporary Barrier: the damage plus Proficiency Bonus (Fray Barrier)


# ------------------------------------------------------------------------------------------------ area techniques
def test_falling_star_hits_every_object_in_its_area_for_double_even_with_no_creature_inside():
    bundle = build("tianxia.aspect.stars", ["tianxia.talent.stars.core_stellar_arts"])
    objects = [{"id": 1, "kind": "door", "x": 8, "y": 6, "hp": 999}, {"id": 2, "kind": "crate", "x": 9, "y": 6, "hp": 999},
               {"id": 3, "kind": "wall_section", "x": 12, "y": 2, "hp": 999, "threshold": 200}]
    engine = fight(bundle, objects=objects)
    rolls_before = len(engine.rolls)
    events = use(engine, "Falling Star (at an object)", at=(8, 6))
    rolled = damage_dice(engine, rolls_before)
    assert rolled > 0
    assert lost(engine, "object:map.1", events) == 2 * rolled and lost(engine, "object:map.2", events) == 2 * rolled  # "double" once
    assert not lost(engine, "object:map.3", events)  # outside the area
    assert not any("Structures and unattended objects take double damage" in str(event.payload) for event in events)  # no rider left
    riders = [line for row in bundle["action_catalog"] if "FALLING_STAR" in row["source_definition_id"]
              for line in row["parameters"]["typed"].get("riders") or []]
    assert not any("take double damage" in line for line in riders)


def test_heaven_piercing_flame_lance_hits_every_object_in_its_line_for_double():
    bundle = build("tianxia.aspect.fire", ["tianxia.talent.fire.heaven_piercing_flame_lance"])
    # The caster stands at (3, 6), so the 300-foot line runs east from the caster: the crate in
    # front of the blocking door and the door itself are struck (doubled), the crate behind the
    # door is not (the door stops the line, objects.area_reaches), and the crate off the line is
    # not either. The off-line crate carries no Damage Threshold, so a wrong hit cannot hide.
    objects = [{"id": 1, "kind": "door", "x": 8, "y": 6, "hp": 999}, {"id": 2, "kind": "crate", "x": 5, "y": 6, "hp": 999},
               {"id": 3, "kind": "crate", "x": 8, "y": 13, "hp": 999}, {"id": 4, "kind": "crate", "x": 9, "y": 6, "hp": 999}]
    engine = fight(bundle, objects=objects, foe=(14, 13))
    rolls_before = len(engine.rolls)
    events = use(engine, "Heaven-Piercing Flame Lance (at an object)", at=(8, 6))
    rolled = damage_dice(engine, rolls_before)
    assert rolled > 0
    assert lost(engine, "object:map.1", events) == 2 * rolled and lost(engine, "object:map.2", events) == 2 * rolled  # "double" once
    assert not lost(engine, "object:map.4", events)  # behind the blocking door: the line stops there
    assert not lost(engine, "object:map.3", events)  # outside the line
    flame = "tianxia.talent.fire.heaven_piercing_flame_lance"
    rows = [row for row in bundle["action_catalog"]
            if str(row["parameters"]["typed"].get("source") or "") == flame
            or str(row["parameters"]["typed"].get("source") or "").startswith(flame + "#")]
    assert rows  # the rider pin must see the technique's own catalog rows, not an empty filter
    riders = [line for row in rows for line in row["parameters"]["typed"].get("riders") or []]
    assert not any("take double damage" in line for line in riders)


def test_objret3_retyped_object_rows_carry_their_data():
    import json

    features = json.loads((ROOT / "combat/rules/feature_blocks.d/sysv2_objects.json").read_text())["features"]
    falling = features["tianxia.talent.axes.falling_mountain_judgment_hew"]
    assert falling["on"] == "technique" and "unattended" in falling["needs_any"] and "artifact" in falling["forbids"]
    assert features["tianxia.talent.barrage.heaven_splitting_line_volley"]["double"] is True
    for mechanic_id in ("tianxia.talent.barrage.heaven_splitting_line_volley", "tianxia.talent.spear.sovereign_army_breaking_arts#world_transfixing_point",
                        "tianxia.talent.fire.heaven_piercing_flame_lance"):
        assert "artifact" in features[mechanic_id]["forbids"]  # printed: does not automatically destroy artifacts
    hammer = features["tianxia.subpath.qi.heaven_anvil_maul_cultivator.feature.hundred_hammer_meteor_foundry"]
    assert hammer["double"] is True and hammer["ignore_threshold"] is True
    authority = json.loads((ROOT / "authority/Tianxia_Typed_Mechanics_Authority_R1.json").read_text())["mechanics"]
    for mechanic_id in ("tianxia.talent.axes.falling_mountain_judgment_hew", "tianxia.talent.barrage.heaven_splitting_line_volley",
                        "tianxia.talent.spear.sovereign_army_breaking_arts#world_transfixing_point", "tianxia.talent.fire.heaven_piercing_flame_lance"):
        assert authority[mechanic_id]["coverage"] == "FULL" and authority[mechanic_id]["riders"] == []
    tsunami = authority["tianxia.talent.water.sovereign_oceanic_cataclysms#heaven_falling_tsunami"]
    assert not any(line.startswith("Objects and unattended structures take the damage") for line in tsunami["riders"])
    starbolt_attack = next(effect for effect in authority["STARS_BASE_STARBOLT"]["effects"] if effect["type"] == "attack")
    assert starbolt_attack["object_target"] == "any"
    cleansing = authority["tianxia.talent.water.cleansing_water_action_30_ft_0_cp"]
    assert any(effect["type"] == "remove_object_affliction" for effect in cleansing["modifier"]["effects"])
    assert not any("wash away" in line for line in cleansing["riders"])


def test_resonant_shatter_can_be_aimed_at_a_door_between_you_and_the_foe_and_adds_a_die_against_it():
    bundle = build("tianxia.aspect.sound", ["tianxia.talent.sound.resonant_shatter_true_silence_sonic_mobility"])
    assert {"Resonant Shatter", "Resonant Shatter (at an object)"} <= names(bundle)
    engine = fight(bundle, objects=[{"id": 1, "kind": "door", "x": 6, "y": 6, "hp": 999}, {"id": 2, "kind": "statue", "x": 8, "y": 6, "hp": 999}],
                   foe=(11, 6))
    # The door blocks creature delivery. Main permits empty-area aims, while
    # the object-target sibling can aim directly at the blocking door.
    assert all(not c.metadata.get("hostiles_in_area") for _,c in candidates(engine, "Resonant Shatter"))
    aims = {(c.destination.x, c.destination.y) for _, c in candidates(engine, "Resonant Shatter (at an object)")}
    assert (6, 6) in aims and not any(y > 12 for _x, y in aims)
    assert not any(pos == (3, 1) for pos in aims)  # a square whose line reaches nothing is not offered
    rolls_before = len(engine.rolls)
    events = use(engine, "Resonant Shatter (at an object)", at=(6, 6))
    taken = lost(engine, "object:map.1", events)
    assert taken > 0 and taken == damage_dice(engine, rolls_before)  # its dice plus one more die of the same size: the door is a structure
    assert not lost(engine, "object:map.2", events)  # the statue stands behind the door: the door stops the line
    assert engine.state.actors[FOE].current_hp == engine.state.actors[FOE].maximum_hp


def test_heaven_breaks_the_banner_doubles_map_objects_in_its_area():
    # Bible: "Objects, siege engines, ordinary buildings, and unattended metal structures take double damage."
    bundle = build("tianxia.aspect.weather", ["tianxia.talent.weather.core_stormlord_arts#stormlord_s_finger", "tianxia.talent.weather.nascent_weather_mandate_calamity_gates#heaven_breaks_the_banner"], cl=20)
    objects = [{"id": 1, "kind": "door", "x": 8, "y": 6, "hp": 999}, {"id": 2, "kind": "crate", "x": 9, "y": 6, "hp": 999},
               {"id": 3, "kind": "wall_section", "x": 13, "y": 6, "hp": 999, "threshold": 200}]
    engine = fight(bundle, objects=objects)
    rolls_before = len(engine.rolls)
    events = use(engine, "Heaven Breaks the Banner (at an object)", at=(8, 6))
    rolled = damage_dice(engine, rolls_before)
    assert rolled > 0
    assert lost(engine, "object:map.1", events) == 2 * rolled and lost(engine, "object:map.2", events) == 2 * rolled  # "double" once
    assert not lost(engine, "object:map.3", events)  # outside the sphere
    riders = [line for row in bundle["action_catalog"] if "HEAVEN_BREAKS_THE_BANNER" in row["source_definition_id"]
              for line in row["parameters"]["typed"].get("riders") or []]
    assert not any("take double damage" in line for line in riders)


# ------------------------------------------------------------------------------------------------ OBJRET2 object retypes
def test_heavens_roar_doubles_the_listed_objects_in_its_cone():
    # Bible (Kiai Master, Heaven’s Roar): "Unattended objects, temporary barriers, vehicles, structures,
    # and Formation Anchors take double damage." OBJRET2: the technique feature block doubles exactly the
    # objects carrying those tags; an attended non-structure object takes the roll once. The attended
    # statue sits off the aim row: standing on it, it would hide the (10, 6) aim square itself.
    bundle = build(None, [], path=["tianxia.subpath.qi.kiai_master.feature.heaven_s_roar"])
    objects = [{"id": 1, "kind": "door", "x": 6, "y": 5, "hp": 999},
               {"id": 2, "kind": "crate", "x": 7, "y": 7, "hp": 999},
               {"id": 3, "kind": "statue", "x": 8, "y": 7, "hp": 999, "unattended": False}]
    engine = fight(bundle, objects=objects, foe=(3, 1))
    rolls_before = len(engine.rolls)
    events = use(engine, "Heaven’s Roar (at an object)", at=(10, 6))
    rolled = damage_dice(engine, rolls_before)
    assert rolled > 0
    assert lost(engine, "object:map.1", events) == 2 * rolled  # a structure
    assert lost(engine, "object:map.2", events) == 2 * rolled  # an unattended object
    assert lost(engine, "object:map.3", events) == rolled  # attended, not a structure: once
    riders = [line for row in bundle["action_catalog"] if "heaven_s_roar" in row["source_definition_id"]
              for line in row["parameters"]["typed"].get("riders") or []]
    assert not any("take double damage" in line for line in riders)


def test_shattering_shout_doubles_only_barriers_and_formation_anchors():
    # Bible (Kiai Master, Shattering Shout): "Unattended fragile objects automatically fail. Temporary
    # barriers and Formation Anchors take double damage." OBJRET2: objects take the full roll with no
    # saving throw (the printed automatic failure), doubled only for a barrier or an anchor. The cone
    # is 15 feet: every object here stands inside it, and the aim square is the plain crate at (5, 6),
    # 10 feet out — an aim beyond it would sit outside the cone's own reach and is never offered.
    bundle = build(None, [], path=["tianxia.subpath.qi.kiai_master.feature.shattering_shout"])
    objects = [{"id": 1, "kind": "crate", "x": 4, "y": 6, "hp": 999, "temporary_barrier": True},
               {"id": 2, "kind": "crate", "x": 5, "y": 5, "hp": 999, "formation_anchor": True},
               {"id": 3, "kind": "crate", "x": 5, "y": 6, "hp": 999}]
    engine = fight(bundle, objects=objects, foe=(3, 1))
    rolls_before = len(engine.rolls)
    events = use(engine, "Shattering Shout (at an object)", at=(5, 6))
    rolled = damage_dice(engine, rolls_before)
    assert rolled > 0
    assert lost(engine, "object:map.1", events) == 2 * rolled  # a temporary barrier
    assert lost(engine, "object:map.2", events) == 2 * rolled  # a Formation Anchor
    assert lost(engine, "object:map.3", events) == rolled  # an ordinary object: once


def test_primordial_syllable_shattering_doubles_the_listed_objects():
    # Bible (Mantra Cultivator, Primordial Syllable, Shattering): "Unattended objects, temporary barriers,
    # vehicles, structures, and Formation Anchors take double damage." OBJRET2: the technique row fires on
    # the Shattering option's damage roll inside its aspect. The aspect is centred on the caster ("Origin:
    # You or your Domain Armament"), so Shattering is a self action with no aim square and no "(at an
    # object)" sibling; the objects stand inside the 60-foot sphere around the actor at (3, 6), and the
    # door at (6, 5) does not stand in the crate's line from the actor.
    bundle = build(None, [], path=["tianxia.subpath.qi.mantra_cultivator.feature.primordial_syllable"])
    objects = [{"id": 1, "kind": "door", "x": 6, "y": 5, "hp": 999},
               {"id": 2, "kind": "crate", "x": 7, "y": 7, "hp": 999}]
    engine = fight(bundle, objects=objects, foe=(19, 13))
    rolls_before = len(engine.rolls)
    events = use(engine, "Primordial Syllable: Shattering")
    rolled = damage_dice(engine, rolls_before)
    assert rolled > 0
    assert lost(engine, "object:map.1", events) == 2 * rolled  # a structure
    assert lost(engine, "object:map.2", events) == 2 * rolled  # an unattended object
    # The other options roll no damage packet, so the row is inert for them: Stillness (tried here in a
    # fresh fight, the Syllable being once per scene) damages no object, and Passage's effects carry no
    # damage row at all.
    passage = next(row for row in bundle["action_catalog"] if row["display_name"] == "Primordial Syllable: Passage")

    def effect_types(rows):
        found = []
        for row in rows or []:
            if isinstance(row, dict):
                found.append(row.get("type"))
                for key in ("on_fail", "on_success", "on_hit", "effects"):
                    found += effect_types(row.get(key) or [])
        return found

    assert "damage" not in effect_types(passage["parameters"]["typed"]["effects"])
    engine = fight(bundle, objects=objects, foe=(19, 13))
    events = use(engine, "Primordial Syllable: Stillness")
    assert not updates(events)
    assert all(engine.state.objects[f"object:map.{i}"].current_hp == 999 for i in (1, 2))


def test_lava_spit_may_be_aimed_at_an_object():
    # Bible (Lava Spit): "Choose one creature or object. Make a ranged Cultivation Attack." OBJRET2:
    # object_target "any" offers the "(at an object)" sibling; the object's own AC decides the hit.
    bundle = build("tianxia.aspect.magma", ["tianxia.talent.magma.lava_spit_action_15_ft_cone_1_cp"])
    assert "Lava Spit (at an object)" in names(bundle)
    engine = fight(bundle, objects=[{"id": 1, "kind": "door", "x": 6, "y": 6, "hp": 999}])
    force_d20(engine, 13, 19)
    events = use(engine, "Lava Spit (at an object)", "object:map.1")
    assert any(event.event_type == "ATTACK_ROLLED" and event.payload.get("object_id") == "object:map.1" for event in events)
    assert lost(engine, "object:map.1", events) > 0


def test_heaven_piercing_ray_may_be_aimed_at_an_object():
    # Bible (Heaven-Piercing Ray): "Make one ranged Cultivation Attack against one target within
    # range" and "No creature or object may be targeted by more than one ray from the same
    # release". ENGPUSH20: object_target "any", as on Destructive Blast's own row, offers the
    # "(at an object)" sibling; the object's own AC decides the hit. The 1 CP multi-ray release
    # stays a rider (no form spreads strikes one per distinct target).
    bundle = build("tianxia.aspect.destruction",
                   ["TAL_DESTRUCTION_DESTRUCTIVE_BLAST", "tianxia.talent.destruction.blast_shapes#heaven_piercing_ray"])
    assert "Heaven-Piercing Ray (at an object)" in names(bundle), sorted(names(bundle))
    engine = fight(bundle, objects=[{"id": 1, "kind": "door", "x": 6, "y": 6, "hp": 999}])
    force_d20(engine, 13, 19)
    events = use(engine, "Heaven-Piercing Ray (at an object)", "object:map.1")
    assert any(event.event_type == "ATTACK_ROLLED" and event.payload.get("object_id") == "object:map.1" for event in events)
    assert lost(engine, "object:map.1", events) > 0


def test_deliver_the_dose_may_be_aimed_at_an_object():
    # Rules text (Deliver the Dose): "Target: One creature or object" and "the target takes
    # Poison or Acid damage equal to the listed dice + your Path key ability modifier, chosen
    # when you attack." ENGPUSH78: object_target "any" offers the "(at an object)" sibling; the
    # object_damage row deals that dice roll as Acid at the object (objects are immune to
    # Poison), and the creature-only save and Dose Mark have nothing to act on.
    bundle = build("tianxia.aspect.poison", ["POISON_BASE_DELIVER_THE_DOSE"])
    assert "Deliver the Dose" in names(bundle)
    assert "Deliver the Dose (at an object)" in names(bundle)
    engine = fight(bundle, objects=[{"id": 1, "kind": "crate", "x": 6, "y": 6, "hp": 999, "ac": 1}])
    force_d20(engine, 13, 19)  # a hit that is not a critical, against the crate's AC 1
    events = use(engine, "Deliver the Dose (at an object)", "object:map.1")
    assert any(event.event_type == "ATTACK_ROLLED" and event.payload.get("object_id") == "object:map.1" for event in events)
    assert lost(engine, "object:map.1", events) > 0
    assert engine.state.actors[FOE].current_hp == engine.state.actors[FOE].maximum_hp
    # The object path runs only the object_damage row: no creature save is rolled and no
    # Dose Mark (or any condition) lands on the object — asserted, not just commented.
    assert not any(event.event_type == "SAVE_ROLLED" for event in events)
    assert not any(event.event_type == "CONDITION_APPLIED"
                   and "object:map.1" in (event.target_ids or ())
                   for event in events)


def test_ink_lash_object_sibling_takes_only_unattended_objects():
    # Bible (Ink Lash): "One creature or object you can see" and "Against unattended objects, Ink Lash may
    # cut, stain, write across, or weaken the target at the GM’s discretion." OBJRET2: object_target
    # "unattended" delivers the damage roll to unattended objects only; the discretionary rider stays.
    # Ink Lash is a aspect base action the sheet learns as INK_BASE_INK_LASH (as in
    # tests/test_mgr_t14_ink_base_actions.py); with no learned record there is no Ink Lash to aim.
    bundle = build("tianxia.aspect.ink", ["INK_BASE_INK_LASH"])
    assert "Ink Lash (at an object)" in names(bundle)
    engine = fight(bundle, objects=[{"id": 1, "kind": "crate", "x": 5, "y": 6, "hp": 999, "ac": 1},
                                    {"id": 2, "kind": "crate", "x": 6, "y": 6, "hp": 999, "ac": 1, "unattended": False}])
    assert candidates(engine, "Ink Lash (at an object)", "object:map.1")
    assert not candidates(engine, "Ink Lash (at an object)", "object:map.2")
    force_d20(engine, 13, 19)  # a hit that is not a critical, against the crate's AC 1
    events = use(engine, "Ink Lash (at an object)", "object:map.1")
    assert any(event.event_type == "ATTACK_ROLLED" and event.payload.get("object_id") == "object:map.1" for event in events)
    assert lost(engine, "object:map.1", events) > 0  # the sibling runs the attack at the unattended crate
    assert lost(engine, "object:map.2", events) == 0


# ------------------------------------------------------------------------------------------------ Dust to Dust
def test_dust_to_dust_crumbles_and_reduces_placed_objects_and_never_offers_itself_against_creatures_or_artifacts():
    bundle = build(None, [], path=[DTD])
    objects = [{"id": 1, "kind": "door", "x": 5, "y": 6, "hp": 200, "threshold": 30},
               {"id": 2, "kind": "statue", "x": 5, "y": 8, "hp": 500},
               {"id": 3, "kind": "barricade", "x": 5, "y": 3, "material": "adamantine", "hp": 200},
               {"id": 4, "kind": "chest", "x": 5, "y": 4, "artifact": True, "hp": 200},
               # Keep the eligibility probe in clear sight. Finite barricade
               # geometry now occludes the old (5, 2) location; it is tested below.
               {"id": 5, "kind": "crate", "x": 3, "y": 2, "unattended": False, "hp": 200},
               # Mundane placed objects have Source CL 0 (Bible core rules), so Reduce Structure's
               # printed bypass applies in full: a threshold no roll can reach and Resistance to
               # either chosen type must not cut the roll; Immunity still stops it outright.
               # Both walls sit off every sight line above (map.3's line runs through (4,5), (4,4)).
               {"id": 6, "kind": "wall_section", "x": 3, "y": 9, "threshold": 999, "resist": ["force", "necrotic"], "hp": 500},
               {"id": 7, "kind": "wall_section", "x": 4, "y": 9, "immune": ["force", "necrotic"], "hp": 500}]
    engine = fight(bundle, objects=objects, foe=(6, 6))
    crumble, reduce = "Dust to Dust: Crumble Matter", "Dust to Dust: Reduce Structure"
    offered = {c.target_ids for label, c in candidates(engine) if label in (crumble, reduce) and c.target_ids}
    assert ("object:map.1",) in offered and ("object:map.2",) in offered
    assert not any(ids == (FOE,) for ids in offered)  # never a creature
    assert not candidates(engine, crumble, "object:map.5")  # "not an object being worn or carried"
    assert candidates(engine, reduce, "object:map.5")  # Reduce Structure names objects and structures without that limit
    assert candidates(engine, reduce, "object:map.3")  # in sight, so Crumble's absence below is its adamantine bar, not occlusion
    assert not [c for label, c in candidates(engine, crumble, "object:map.3")] and not [c for label, c in candidates(engine, crumble, "object:map.4")]
    events = use(engine, crumble, "object:map.1")
    assert lost(engine, "object:map.1", events) == 40  # a flat 40, threshold 30 treated as 0
    rolls_before = len(engine.rolls)
    events = use(engine, reduce, "object:map.2")
    taken = lost(engine, "object:map.2", events)
    assert taken == damage_dice(engine, rolls_before) and 6 <= taken <= 48  # 6d8 at this Cultivation Level
    rolls_before = len(engine.rolls)
    events = use(engine, reduce, "object:map.6")
    assert lost(engine, "object:map.6", events) == damage_dice(engine, rolls_before)  # DT 999 treated as 0, Resistance ignored
    rolls_before = len(engine.rolls)
    events = use(engine, reduce, "object:map.7")
    assert lost(engine, "object:map.7", events) == 0  # the bypass never ignores Immunity


def test_finite_barricade_sight_is_separate_from_attended_object_eligibility():
    bundle = build(None, [], path=[DTD])
    engine = fight(bundle, objects=[
        {"id": 1, "kind": "door", "x": 5, "y": 6, "hp": 200, "threshold": 30},
        {"id": 2, "kind": "statue", "x": 5, "y": 8, "hp": 500},
        {"id": 3, "kind": "barricade", "x": 5, "y": 3, "material": "adamantine", "hp": 200},
        {"id": 4, "kind": "chest", "x": 5, "y": 4, "artifact": True, "hp": 200},
        {"id": 5, "kind": "crate", "x": 3, "y": 2, "unattended": False, "hp": 200},
        {"id": 6, "kind": "crate", "x": 5, "y": 2, "unattended": False, "hp": 200},
    ])
    actor = engine.state.actors[ME]
    reduce = "Dust to Dust: Reduce Structure"
    assert engine.state.objects["object:map.3"].height_ft == 5
    assert engine._line_of_sight_actor_to_cell(actor, engine.state.objects["object:map.5"].position)
    assert candidates(engine, reduce, "object:map.5"), "Reduce Structure still permits a visible attended object"
    assert not candidates(engine, "Dust to Dust: Crumble Matter", "object:map.5")
    assert not engine._line_of_sight_actor_to_cell(actor, engine.state.objects["object:map.6"].position)
    assert not candidates(engine, reduce, "object:map.6"), "an eligible object behind the finite barricade is not visible"


# ------------------------------------------------------------------------------------------------ the service and the table
def test_the_table_state_lists_placed_objects_with_their_facts(tmp_path):
    from combat.gate5_service import FACTORY_ACTOR_PREFIX, CombatService
    from combat.tabletop_service import TabletopService
    from tests.test_factory_live_match import _install
    from tests.tabletop_support import MAP

    _install(tmp_path, "left")
    _install(tmp_path, "right")
    combat = CombatService(ROOT, tmp_path)
    combat.tabletop_maps.save({**MAP, "objects": [{"id": 1, "kind": "door", "x": 3, "y": 4}, {"id": 2, "kind": "wall_section", "x": 4, "y": 2, "threshold": 10}]})
    table = TabletopService(combat, tmp_path)
    view = combat.create_factory_match(project_ids=["left"], opponent_actor_ids=[FACTORY_ACTOR_PREFIX + "right"],
                                       control_modes={FACTORY_ACTOR_PREFIX + "left": "MANUAL"}, arena_id="battlefield:map.courtyard", match_seed="OBJ-TABLE")
    state = table.state(view["match_id"])
    after = state["last_sequence"]
    for _ in range(12):  # the AI side acts until it is the human's turn
        if state["menu"] and state["menu"].get("manual"):
            break
        result = table.auto_step(view["match_id"], after)
        after, state = result["events"]["last_sequence"], result["state"]
    menu = state["menu"]
    # Objects are placed in the fight's own record by the first thing that happens in it (combat/ext/objects.py seed): the
    # human's first move does it, and the table then lists them.
    table.act(view["match_id"], menu["moves"][0]["candidate_id"], menu["decision_id"], menu["state_version"], after)
    state = table.state(view["match_id"])
    shown = {row["name"]: row for row in state["objects"]}
    assert {"Wooden door", "Stone wall section"} <= set(shown)
    assert shown["Wooden door"]["hp"] == 18 and shown["Wooden door"]["blocks"] and "AC 15" in shown["Wooden door"]["detail"]
    assert "Damage Threshold 10" in shown["Stone wall section"]["detail"] and "immune to poison, psychic" in shown["Stone wall section"]["detail"]
    table.delete_match(view["match_id"])


# ------------------------------------------------------------------------------------------------ Rotting Grasp (OLDDATAODRC21F1)

def _rotting_object_name(engine, target="object:map.1"):
    found = [label for label, _c in candidates(engine, None, target) if label.startswith("Rotting Grasp")]
    assert found, f"Rotting Grasp is not offered against {target}"
    return found[0]


def test_rotting_grasp_object_damage_rolls_against_ac_doubles_and_adds_key_modifier():
    # Bible 16_death.md Rotting Grasp: replace 1 melee attack dealing Withering Hand damage (CL 10:
    # 3d8 + key mod), or double damage to mundane nonmagical objects. Against a crate (AC 15) the
    # object row must roll against AC, include the key modifier, and double the rolled amount.
    bundle = build("tianxia.aspect.death", ["tianxia.talent.death.grave_chill_mark_for_the_grave_withering#rotting_grasp"], cl=10)
    row = next(r for r in bundle["action_catalog"] if r["display_name"] == "Rotting Grasp")
    effect = next(e for e in row["parameters"]["typed"]["effects"] if e.get("type") == "object_damage")
    assert effect["attack_roll"] is True and effect["formula"] == "key_ability_modifier"
    assert effect["multiplier"] == 2 and effect["needs"] == ["unattended"] and effect["forbids"] == ["magical"]

    engine = fight(bundle, objects=[{"id": 1, "kind": "crate", "x": 4, "y": 6, "hp": 999, "threshold": 0}])
    force_d20(engine, 15, 19)
    rolls_before = len(engine.rolls)
    events = use(engine, _rotting_object_name(engine), "object:map.1")
    hit = next(event for event in events if event.event_type == "ATTACK_ROLLED")
    assert hit.payload["target_ac"] == 15 and hit.payload["provisional_hit"]
    assert any(r.expression == "3d8+2" for r in engine.rolls[rolls_before:])
    assert lost(engine, "object:map.1", events) == 2 * damage_dice(engine, rolls_before) > 0

    engine = fight(bundle, objects=[{"id": 1, "kind": "crate", "x": 4, "y": 6, "hp": 999, "threshold": 0}])
    force_d20(engine, 2, 2)
    events = use(engine, _rotting_object_name(engine), "object:map.1")
    assert lost(engine, "object:map.1", events) == 0  # a missed attack roll deals nothing, not an auto-hit


def test_rotting_grasp_is_a_special_attack_replacing_one_attack():
    # Bible 16_death.md: "Replace 1 melee attack" - a character with Extra Attack gets the
    # replace-remaining-attacks routing, losing the other attacks to this one strike.
    bundle = build("tianxia.aspect.death", ["tianxia.talent.death.grave_chill_mark_for_the_grave_withering#rotting_grasp"], cl=11,
                   path=("tianxia.path.body_refining.feature.extra_attack",))
    assert "Rotting Grasp" in names(bundle)
    assert "Rotting Grasp (replace remaining attacks)" in names(bundle)
