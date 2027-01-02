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
            h.ROOT, match_seed="H1", typed_bundles=(bundle, h.bundle([], actor_id=h.ALLY, cl=cl), h.foe_bundle(cl=cl)),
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


def test_free_move_questions_do_not_quote_the_paid_form():
    with picking("wait"):
        fight = bout(5, ["root", "eye"])
    with patch.object(fight.e, "_reaction_decision", wraps=fight.e._reaction_decision) as answers:
        h.use(fight.e, "Sink the Heel")
    direction = next(call.kwargs["context"] for call in answers.call_args_list
                     if "Rising" in call.kwargs.get("context", {}).get("needle_options", ()))
    assert direction["cost"] == "none"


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
    with patch.object(h, "foe_bundle", lambda cl: h.compile_character(doc, actor_id=h.FOE)), picking("wait"):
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


def test_burning_at_half_drops_only_own_shelter_and_ends_on_healing():
    from combat.gate2_engine import lose_hp
    with picking("wait"):
        f = bout(3, ["root"])
    source = INDEX["wheels"]["root"]["move"]
    e, me = f.e, f.me
    half = me.maximum_hp // 2
    e._grant_temp_hp(me, 8, source, h.ME)
    lose_hp(e, me, me.current_hp - half - 1, "cost")
    assert me.temporary_hp == 8 and not wheel_moves.burning(e, me)
    lose_hp(e, me, 1, "cost")
    state = wheel_moves.burning(e, me)["state"]
    assert e._has_condition(me, state) and me.temporary_hp == 0
    e._grant_temp_hp(me, 8, source, h.ME)
    assert me.temporary_hp == 0
    e._grant_temp_hp(f.ally, 8, source, h.ME)
    assert f.ally.temporary_hp == 8
    e._heal(me, 1, source, h.ME)
    assert not e._has_condition(me, state)
    e._grant_temp_hp(me, 5, "other", h.ME)
    lose_hp(e, me, 1, "cost")
    assert me.temporary_hp == 5


def test_blood_pays_the_last_affordable_move_and_never_the_last_hp():
    from combat.gate2_engine import lose_hp
    with picking("wait"):
        f = bout(5, ["eye", "water"])
    h.give(f.e, h.ME, chakra=0)
    lose_hp(f.e, f.me, f.me.current_hp - 4, "cost")
    f.e._grant_temp_hp(f.me, 5, "other", h.ALLY)
    button = "Slip the Net: Take an ally"
    with picking("Falling", h.ALLY):
        f.me_uses(button, h.ALLY)
    assert f.me.current_hp == 1 and f.me.temporary_hp == 5 and f.pool("chakra") == 0
    assert f.ally.temporary_hp == 5
    f.next_round()
    h.ready(f.e)
    assert button not in {c.display_name for c in f.e.legal_candidates()}


def test_burning_adds_one_same_type_component_across_two_hits():
    from combat.gate2_engine import lose_hp
    with picking("wait"):
        f = bout(10, ["eye", "furnace", "water"])  # Deepened Furnace follows the push back into reach.
    lose_hp(f.e, f.me, f.me.current_hp // 2, "cost")
    h.give(f.e, h.ME, chakra=0)
    h.ready(f.e)
    h.script(f.e, [16, 4, 4, 4, 4, 4, 4, 4, 4, 16, 4])
    with picking("Falling"):
        events = h.use(f.e, "Open Palm attack", h.FOE)
    first, second = [e.payload for e in events if e.event_type == "DAMAGE_COMMITTED" and h.FOE in e.target_ids]
    base, fire, extra = first["damage_components"]
    assert extra["damage_type"] == base["damage_type"] == "BLUDGEONING" and extra["amount"] == 12
    assert fire["damage_type"] == "FIRE" and f.me.current_hp == f.me.maximum_hp // 2 - 8
    assert first["rolled_or_pending_damage"] == base["amount"] + fire["amount"] + 12
    assert "damage_components" not in second


def test_rescued_total_only_covers_damage_from_that_save():
    from combat import typed_executor
    with picking("wait"):
        f = bout(5, ["root", "water"])
    e = f.e
    e._active_intent = f._intent(h.FOE, h.ME)
    e._start_concentration(f.me, "test:ice")
    h.script(e, [12, 1])
    ctx = typed_executor.context(e, f.foe, "test:blast", [f.me], {"save_dc": 16, "pb": 3})
    typed_executor.block_save(ctx, {"type": "save", "ability": "wis", "applies_to": "target",
        "on_fail": [{"type": "damage", "flat": 20, "damage_types": ["fire"], "applies_to": "target"}],
        "on_success": [{"type": "half_damage", "applies_to": "target"}]})
    assert f.me.concentration and f.pool("chakra") == 14 and f.me.current_hp == f.me.maximum_hp - 10
    e._concentration_check(f.me, 10, source_actor_id=h.FOE, damage_source_id="test:blast")
    assert not f.me.concentration


def test_through_strike_needs_a_line_and_only_hits_the_far_creature_once():
    with picking("wait"):
        f = bout(5, ["root", "water"])
    f.foe.position = f.foe.position.model_copy(update={"x": 5})
    button = "Open Palm attack through a creature"
    h.use(f.e, "Sink the Heel")
    assert button not in {c.display_name for c in f.e.legal_candidates()}
    f.ally.position = f.ally.position.model_copy(update={"x": 4, "y": 6})
    h.script(f.e, [17, 5, 17, 5])
    events = h.use(f.e, button, h.FOE)
    assert [e.target_ids for e in events if e.event_type == "DAMAGE_COMMITTED"] == [(h.FOE,)]
    h.ready(f.e)
    assert button not in {c.display_name for c in f.e.legal_candidates()}


def test_bonus_move_between_attacks_spends_the_bonus_and_can_stow_one_weapon():
    """After an Unarmed Strike it puts the axe away; between two blows of the axe it keeps it in hand."""
    for attack, put_away in (("Open Palm attack", True), ("Fu (Short Axe) attack", False)):
        _move_between(attack, put_away)


def _move_between(attack, put_away):
    original = combat._sheet
    def armed(aspect, talents, kit, **kw):
        return original(aspect, talents, combat.AXE_KIT, **kw)
    with patch.object(combat, "_sheet", armed), picking("wait"):
        f = bout(5, ["root", "water"])
    default = save_context.ask
    def answer(*args, **kw):
        if "between attacks" in kw.get("prompt", ""):
            return [key for key, label in kw["labels"].items() if label.startswith("Slip the Net: Slip through")][:1]
        return default(*args, **kw)
    start = f.me.position
    with patch.object(save_context, "ask", answer):
        f.me_hits(attack)
    assert not f.me.bonus_action_available and f.me.position != start
    assert (0 in f.me.equipment_readiness.values()) is put_away


def test_every_stolen_pulse_leaves_its_source_short_of_breath_and_the_same_theft_renews():
    f = Fight(["tianxia.talent.drain." + name for name in ("draw_breath", "hollow_the_step")])
    f.me.resource_maximums["resource:core.chakra"] = f.me.resources["resource:core.chakra"] = 40
    feet = [f.e._effective_speed(who) for who in (f.me, f.foe)]
    for _ in range(2):
        h.ready(f.e)
        h.script(f.e, [1] * 20)
        with picking("Hollow the Step"):
            h.use(f.e, "Draw Breath", h.FOE)
        assert [f.e._effective_speed(who) for who in (f.me, f.foe)] == [feet[0] + 20, feet[1] - 20]
        hp, f.me.reaction_available = f.foe.current_hp, False
        f.heal(h.FOE, 20)  # twenty lost, half of it healed
        assert f.foe.current_hp == hp - 10
        f.next_round()
