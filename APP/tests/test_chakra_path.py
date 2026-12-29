"""Ordinary initiative, buttons and attack windows share the same Wheel order."""
import json
from contextlib import contextmanager
from unittest.mock import patch
from tests import athletics_sweep_support as combat, h1_support as h
from tests.foundation_fight import Fight
from tests.generic_reactions_support import FOE_SHEET
from combat import save_context
from combat.canonical import canonical_bytes
import path_keys
from combat import wheel_moves

PATH = "tianxia.path.chakra"
INDEX = path_keys.PATHS[PATH]["index"]
WHEELS = list(INDEX["wheels"])


def bout(cl, opened, *, apex=(), center=(), mixed=False):
    deep = opened[:0 if cl < 3 else 1 if cl < 6 else 2 if cl < 14 else len(opened)]
    features = [f["canonical_id"] for level in INDEX["progression"] if level["cl"] <= cl for f in level["features"]]
    for kind, selected in [("move", opened), ("deepened", deep), ("apex", apex)]:
        features.extend(INDEX["wheels"][w][kind] for w in selected)
    sheet = combat._sheet(None, [], {}, cl=cl)
    sheet["identity"].update(display_name="River", path="Chakra", key_ability="WIS", proficiency_bonus=2 + (cl - 1) // 4)
    sheet["ability_scores_and_statistics"]["primary_resource"] = {"name": "Chakra Points", "maximum": cl * 3}
    sheet["path_and_subpath"] = {"path_record_ids": [PATH], "path_feature_record_ids": features,
                                 "wheels": {"open": opened, "primary": opened[:1], "foundation": [], "deepened": deep, "center": list(center), "apex": list(apex)}}
    if mixed:
        sheet["path_and_subpath"]["path_record_ids"].append("tianxia.path.qi_cultivation")
        sheet["ability_scores_and_statistics"]["primary_resource"]["definitions"] = [{"name": "Qi", "maximum": 3}]
        sheet["identity"]["path_levels"] = {PATH: cl, "tianxia.path.qi_cultivation": 1}
    if cl > 20:
        sheet["nature"] = {"tianxia.aspect.fire": 1}
    bundle = json.loads(canonical_bytes(combat.compile_character(sheet, actor_id=h.ME)))  # as a stored fight has it: the keys are sorted
    with patch.dict(FOE_SHEET["ability_scores_and_statistics"], hit_points={"maximum": 2000}):
        engine = h.Gate4ControllerEngine(
            h.ROOT, match_seed="H1", typed_bundles=(bundle, h.bundle([], actor_id=h.ALLY, cl=cl), h.foe_bundle()),
            roster_setup={"primary_actor_ids": [h.ME, h.ALLY, h.FOE],
                          "team_by_actor": {h.ME: "a", h.ALLY: "a", h.FOE: "b"},
                          "starting_positions": {h.ME: {"x": 3, "y": 6}, h.ALLY: {"x": 3, "y": 7}, h.FOE: {"x": 4, "y": 6}}})
    h.finish_direct_setup(engine)
    if engine.state.current_actor_id != h.ME:
        engine.state.current_slot_index = engine.state.initiative_order.index(h.ME)
        engine.state.current_actor_id = h.ME
        engine._system_start_turn()
    fight = Fight.__new__(Fight)
    fight.e, fight.loud, fight.name, fight.mark = engine, False, None, len(engine.events)
    fight.me, fight.ally, fight.foe = (engine.state.actors[key] for key in (h.ME, h.ALLY, h.FOE))
    return fight



@contextmanager
def picking(*words):
    def ask(*args, **kw):
        options = args[5]
        for word in words:
            if word in options:
                return [word]
            if word == "wait" and "paid form" in kw.get("prompt", ""):
                return []
        return default(*args, **kw)
    default = save_context.ask
    with patch.object(save_context, "ask", ask):
        yield


def test_both_ends_use_the_remaining_move_before_the_rising_strike():
    for first, direction, last, shield in [("root", "Falling", "eye", 7), ("eye", "Rising", "root", 12)]:
        with picking(direction):
            fight = bout(10, [first, "heart", last])
        assert fight.me.turn_flags[wheel_moves.LAST] == first
        h.use(fight.e, "Share the Beat", h.ALLY)
        assert fight.me.turn_flags[wheel_moves.LAST] == last
        assert fight.me.temporary_hp == shield
        assert fight.ally.temporary_hp == 10
        for wheel in [first, "heart", last]:
            source = INDEX["wheels"][wheel]["move"]
            assert fight.me.turn_flags["once_per_round:typed." + source] == fight.e.state.round_number


def test_defer_opening_waives_only_the_first_paid_form():
    with picking("wait"):
        fight = bout(5, ["water", "eye"], mixed=True)
    for cost in [0, 1]:
        fight.me_uses("Slip the Net: Take an ally", h.ALLY)
        assert fight.me.resources["resource:core.chakra"] == 15 - cost
        assert fight.me.resources["resource:core.qi"] == 3
        fight.next_round()


def test_apex_does_not_use_the_move_and_cannot_repeat():
    with picking("wait"):
        fight = bout(18, ["root", "heart", "water", "eye", "crown"], apex=["root"])
    h.script(fight.e, [1, 1])
    h.use(fight.e, "The Temple Stays")
    assert fight.foe.current_hp < 2000
    assert any(c.condition_id.endswith(".restrained") for c in fight.foe.conditions.values())
    fight.next_round()
    h.ready(fight.e)
    options = {c.display_name for c in fight.e.legal_candidates()}
    assert "The Temple Stays" not in options and "Sink the Heel" in options


def test_no_action_rescue_can_finish_while_stunned():
    with picking("wait"):
        fight = bout(17, ["root", "water", "furnace", "heart", "eye"])
    fight._give(h.ME, {"type": "condition", "condition": "stunned", "duration": "round", "applies_to": "target"})
    before = fight.pool("chakra")
    fight.save(h.ME, "WIS", False, "frightened")
    assert fight.pool("chakra") == before - 4
    assert h.last(fight.e, "SAVE_ROLLED").payload["success"]


def test_shared_save_uses_the_high_die_before_half_damage():
    from combat import typed_executor

    with picking("wait"):
        fight = bout(18, ["crown", "eye", "root", "heart", "water"], apex=["crown"])
    engine = fight.e
    health = [a.current_hp for a in [fight.me, fight.ally]]
    engine._active_intent = fight._intent(h.FOE, h.ME)
    h.script(engine, [1, 2, 19, 18])
    ctx = typed_executor.context(engine, fight.foe, "test:blast", [fight.me, fight.ally], {"save_dc": 15, "pb": 3})
    ctx.target = None
    typed_executor.block_save(ctx, {"type": "save", "ability": "dex", "applies_to": "creatures_in_area",
        "on_fail": [{"type": "damage", "flat": 20, "damage_types": ["fire"], "applies_to": "target"}],
        "on_success": [{"type": "half_damage", "applies_to": "target"}]})
    assert [a.current_hp for a in [fight.me, fight.ally]] == health


def test_rescue_uses_the_healing_roll_and_pays_only_later_hits():
    with picking("wait"):
        fight = bout(18, ["heart", "eye", "water", "throat", "crown"], apex=["heart"])
    fight.me.turn_flags["once_per_round:typed." + INDEX["wheels"]["heart"]["move"]] = fight.e.state.round_number
    fight.ally.current_hp = 4
    fight.foe_hits(who=h.ALLY)
    hp, shield = fight.ally.current_hp, fight.me.temporary_hp
    assert hp == min(1 + shield, fight.ally.maximum_hp)
    fight.foe_hits(who=h.ALLY, damage=12)
    assert fight.ally.current_hp == hp and fight.me.temporary_hp == shield - 12


def test_full_fall_halves_the_next_blow_before_temporary_hp():
    with picking("Rising"):
        fight = bout(11, ["eye", "heart", "root"])
    fight.me_uses("Share the Beat", h.ALLY)
    assert fight.ally.temporary_hp == 11
    hp = fight.ally.current_hp
    fight.foe_hits(24, who=h.ALLY)
    assert fight.ally.current_hp == hp - 1


def test_move_between_strikes_leaves_the_bonus_action_but_uses_the_waiver():
    with picking("wait"):
        fight = bout(13, ["root", "heart", "eye"])
    default = save_context.ask

    def answer(*args, **kw):
        if "between attacks" in kw.get("prompt", ""):
            return [key for key, label in kw["labels"].items() if label.startswith("Share the Beat")][-1:]
        return default(*args, **kw)

    with patch.object(save_context, "ask", answer):
        fight.me_hits("Open Palm attack")
    assert fight.me.bonus_action_available and fight.ally.temporary_hp == 13
    fight.foe_hits()
    assert not fight.me.reaction_available


def test_caught_attacker_can_open_the_movement_menu_but_cannot_walk():
    with picking("wait"):
        fight = bout(5, ["root", "heart"])
    fight.foe.movement_remaining_ft = 30
    fight.foe_hits()
    assert fight.e._effective_speed(fight.foe) == 0
    assert not fight.e._native_movement_candidates(fight.foe)


def test_forging_scaled_dice_and_a_paid_trigger_before_the_fight():
    from character_creation.constructed_arts.forged_technique import design_mechanics
    from combat import forged

    arts = design_mechanics()
    assert forged.own_cp(arts["tianxia.talent.drain.leeching_palm"]) == 1
    design = {"primary_aspect_effect": {"talent_id": "tianxia.talent.drain.draw_breath"},
              "base_form": {"form_id": "burst"}, "augments": [{"augment_id": "increased_damage"}],
              "technique_id": "draft", "name": "Cold Breath"}
    made = forged.mechanic_for(design, arts)
    assert forged._damage(made["effects"])["dice_by_cl"][-1] == [20, 40, 6, 8]


def test_paid_heat_is_part_of_the_punch_before_guard_and_temporary_hp():
    guard = "tianxia.path.body_refining.feature.stamina_guard"
    doc = h.sheet([guard], primary="Stamina", cl=5)
    doc["identity"].update(path="Body Refining", key_ability="CON", proficiency_bonus=3)
    with patch.object(h, "foe_bundle", lambda: h.compile_character(doc, actor_id=h.FOE)), picking("wait"):
        f = bout(5, ["furnace", "root"])
    h.ready(f.e)
    f.foe.temporary_hp = 4
    f.e.typed_passive_rows[h.FOE] = [{"feature_id": "ward", "block": "defense", "kind": "resistance", "damage_types": ["FIRE"]}]
    h.script(f.e, [17, 6, 6, 6, 6, 5, 5, 5])
    with picking("Falling"):
        events = h.use(f.e, "Open Palm attack", h.FOE)
    blow, = [e.payload for e in events if e.event_type == "DAMAGE_COMMITTED" and h.FOE in e.target_ids]
    answer, = [e.payload for e in events if e.event_type == "REACTION_RESOLVED" and e.source_definition_id == guard]
    assert answer["pending_before"] == 18 and answer["spend"] == 3
    assert blow["rolled_or_pending_damage"] == 27 and blow["temporary_hp_absorbed"] == 3
    assert f.foe.temporary_hp == 1 and f.foe.current_hp == f.foe.maximum_hp
