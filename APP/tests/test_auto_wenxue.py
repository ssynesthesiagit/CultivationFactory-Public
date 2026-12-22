"""Wen Xue's Sabers core and Empty Bowl Mark generation (owner 2026-09-28, "automate every aspect before another
playtest"): Edge Momentum/Guard Pressured, Saber-Line Pressure's once-a-turn choice, Hard Draw Cut's next-hit
bonus, Saber Scare, and Gather Empty Bowl Mark. combat/ext/wenxue_sabers.py, combat/ext/wenxue_foundation.py,
authority/typed_mechanics/reviewed_final.d/wenxue.json."""

from pathlib import Path

from combat.factory_compiler import compile_character
from combat.motion import ignores_difficult
from combat.gate2_runtime_models import ActionIntent
from combat.gate4_engine import Gate4ControllerEngine
from combat.typed_executor import bears_mark
from tests.generic_reactions_support import FOE, foe_bundle

ROOT = Path(__file__).resolve().parents[1]
ME = "actor:factory.wenxue_test"
DAO_KIT = {"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon.dao", "name": "Dao", "quantity": 1}]}}

BASE_SHEET = {
    "identity": {"proficiency_bonus": 4, "cultivation_level": 10, "path": "Spirit Awakening", "key_ability": "WIS"},
    "ability_scores_and_statistics": {
        "abilities": [{"ability": a, "score": 14, "modifier": 2} for a in ("STR", "DEX", "CON", "INT", "WIS", "CHA")],
        "primary_resource": {"name": "Resonance", "maximum": 30}, "armor_class": {"base_value": 14}, "hit_points": {"maximum": 60},
        "speed": {"walking_ft": 30}, "technique_save_dc": 16, "technique_attack_bonus": 8,
    },
    "equipment": [DAO_KIT],
}
SABERS_TALENTS = ["tianxia.talent.sabers.forward_cut_entry_action_0_cp", "tianxia.talent.sabers.cleaves_hewing_entries_cruel_edges#circle_cleaving_saber",
                  "tianxia.talent.sabers.hard_draw_cut_entry_bonus_action_when_drawing_a_sheathed_saber", "tianxia.talent.sabers.saber_scare_execution",
                  "tianxia.talent.sabers.cleaves_hewing_entries_cruel_edges#banner_cleaving_advance",  # mentions "Edge Momentum" so the pool is created
                  "SABERS_BASE_SABER_LINE_METHOD", "SABERS_BASE_SABER_LINE_PRESSURE"]
FOUNDATION = {"foundation_id": "FOUNDATION_03_EMPTY_BOWL_SOUL_ANCHOR", "stage": "Awakened",
              "resource": {"name": "Empty Bowl Mark", "resource_id": "foundation.resource.FOUNDATION_03_EMPTY_BOWL_SOUL_ANCHOR", "maximum": 1}}
EMPTY_BOWL_MARK = "resource:foundation.empty_bowl_mark"
EDGE_MOMENTUM = "resource:named.edge_momentum"


def _bundle(talents=SABERS_TALENTS, foundation=None, extra_music=()):
    sheet = {**BASE_SHEET,
             "aspects_and_talents": {"aspect_record_ids": ["tianxia.aspect.sabers", "tianxia.aspect.music"],
                                     "learned_talent_record_ids": [*talents, *extra_music]}}
    if foundation:
        sheet["foundation"] = foundation
    return compile_character(sheet, actor_id=ME)


def _engine(bundle, foe_at=(4, 6)):
    engine = Gate4ControllerEngine(ROOT, match_seed="WENXUE", typed_bundles=(bundle, foe_bundle()),
                                   roster_setup={"primary_actor_ids": [ME, FOE], "team_by_actor": {ME: "team:a", FOE: "team:b"},
                                                 "starting_positions": {ME: {"x": 3, "y": 6}, FOE: {"x": foe_at[0], "y": foe_at[1]}}})
    engine.state.current_slot_index = engine.state.initiative_order.index(ME)
    engine.state.current_actor_id = ME
    engine._system_start_turn()
    return engine


def _use(engine, name, *, target=None):
    """Execute the named action (its own weapon reach/range), against ``target`` (default: the sole foe)."""
    candidate = next(c for c in engine.legal_candidates() if c.display_name == name)
    engine.execute_intent(ActionIntent(intent_id=f"i{name}", decision_id=candidate.decision_id, candidate_id=candidate.candidate_id,
                                       state_version=candidate.state_version, actor_id=ME,
                                       target_ids=candidate.target_ids or ((target,) if target else ())))
    return candidate


def _ready(engine):
    me = engine.state.actors[ME]
    engine.state.current_actor_id = ME
    me.action_available, me.bonus_action_available = True, True


def test_forward_cut_deals_the_dao_s_own_damage_not_a_bare_1d4():
    bundle = _bundle()
    forward_cut = next(row for row in bundle["action_catalog"] if row["display_name"] == "Forward Cut")
    effects = forward_cut["parameters"]["typed"]["effects"]
    assert forward_cut["parameters"]["typed"].get("weapon")  # _deliver_with_weapons bound the carried dao at compile time
    assert "delivered_by" in forward_cut["parameters"]["typed"]
    attack = next(e for e in effects if e["type"] == "attack")
    damage = next(e for e in attack["on_hit"] if e["type"] == "damage")
    assert damage["weapon_damage"] is True  # not the flat-PB-only, no-dice effect the authority originally typed


def test_forward_cut_hits_with_the_dao_s_slashing_dice():
    engine = _engine(_bundle())
    foe = engine.state.actors[FOE]
    hp_before = foe.current_hp
    hit_event = None
    for attempt in range(8):
        _ready(engine)
        _use(engine, "Forward Cut")
        if foe.current_hp < hp_before:
            hit_event = next(e for e in reversed(engine.events) if e.event_type == "DAMAGE_COMMITTED" and e.actor_id == ME)
            break
        hp_before = foe.current_hp
    assert hit_event is not None
    assert hit_event.payload["damage_type"] == "SLASHING"  # the dao's own type, not the pre-fix bug's UNTYPED default


def _walk_effects(rows):
    for row in rows or []:
        yield row
        for key in ("on_fail", "on_success", "on_hit", "on_miss", "effects"):
            yield from _walk_effects(row.get(key))


def test_hard_draw_cut_carries_no_victim_side_damage_bonus():
    # Hard Draw Cut printed text (57_sabers.md:50): "Your next saber hit this turn deals
    # +PB Slashing". next_damage_bonus is read on the creature TAKING damage
    # (combat/penalty_instances.py bonus()), so the RIDERRET16 row typed with
    # applies_to "self" raised slashing damage the user took and never the saber hit
    # (RIDERRET16F1 review finding 1). No attacker-side next-hit seam exists, so the row
    # stays NEEDS-SYSTEM in its original wenxue_hard_draw_cut_activate form; this pins
    # the victim-side blocks out of the shipped/compiled row.
    bundle = _bundle()
    rows = [row for row in bundle["action_catalog"] if "hard_draw" in str(row).lower()]
    assert rows
    for row in rows:
        effects = row["parameters"]["typed"]["effects"]
        assert all(effect.get("type") not in ("next_damage_bonus", "next_damage_taken_bonus")
                   for effect in _walk_effects(effects))


def test_circle_cleaving_saber_marks_its_target_guard_pressured():
    engine = _engine(_bundle())
    foe = engine.state.actors[FOE]
    for attempt in range(8):
        _ready(engine)
        _use(engine, "Circle-Cleaving Saber")
        if bears_mark(foe, ME, "Guard Pressured"):
            break
    assert bears_mark(foe, ME, "Guard Pressured")


def _refill(me):
    for pool in list(me.resources):
        me.resources[pool] = me.resource_maximums.get(pool, me.resources[pool])


def _clear_mark(foe, name):
    for cid in [c for c in foe.conditions if name.lower().replace(" ", "_") in c]:
        foe.conditions.pop(cid, None)


def _damage_packets(engine, before):
    return [e for e in engine.events[before:] if e.event_type == "DAMAGE_COMMITTED"
            and e.actor_id == ME and FOE in (e.target_ids or ())]


def test_beheading_line_extra_damage_reads_pre_damage_state_on_both_save_outcomes():
    # Bible 57_sabers.md:97: Dex save, 15d10 halved on a successful save, +4d10 more if the
    # target is Bloodied or Guard Pressured. The +4d10 gate reads the state before this
    # ability's own damage: a healthy target takes exactly one packet whether it saves or
    # not, and a Bloodied target takes two packets on failure and on a successful save
    # (the +4d10 halved with the base damage, not dropped). Save outcomes are forced
    # (Dex -50 fails the save, +1000 succeeds) so both branches run every time. The
    # 210/400 case proves the timing: not Bloodied to start (210*2 > 400), and every
    # failed 15d10 roll (15-150) makes the foe Bloodied without killing it, so a gate
    # moved after the base row would deal two packets on failure where gate-first
    # deals one. The compiled-order pin below catches the same move directly.
    bundle = _bundle(talents=[*SABERS_TALENTS, "tianxia.talent.sabers.sovereign_saber_arts#battlefield_beheading_line"])
    row = next(r for r in bundle["action_catalog"] if r["display_name"] == "Battlefield Beheading Line")
    save = next(e for e in row["parameters"]["typed"]["effects"] if e["type"] == "save")
    fail_types = [e["type"] for e in save["on_fail"]]
    assert fail_types.index("if_target_state") < fail_types.index("damage")
    engine = _engine(bundle)
    me, foe = engine.state.actors[ME], engine.state.actors[FOE]

    def use(maximum, current, dex):
        _ready(engine); _refill(me)
        foe.current_hp = 1
        foe.maximum_hp, foe.current_hp = maximum, current
        _clear_mark(foe, "Guard Pressured")
        foe.saving_throws["DEX"] = dex
        before = len(engine.events)
        _use(engine, "Battlefield Beheading Line")
        return _damage_packets(engine, before)

    assert len(use(2000, 2000, -50)) == 1   # healthy, failed save: base damage only
    assert len(use(2000, 2000, 1000)) == 1  # healthy, successful save: halved base only
    assert len(use(2000, 900, -50)) == 2    # Bloodied, failed save: gate + base
    assert len(use(2000, 900, 1000)) == 2   # Bloodied, successful save: both halved
    assert len(use(400, 210, -50)) == 1     # boundary, failed save: pre-damage gate stays shut
    assert len(use(400, 210, 1000)) == 1    # boundary, successful save: gate stays shut


def test_shield_hacking_rhythm_is_only_offered_when_one_edge_momentum_can_be_paid():
    # Bible 57_sabers.md:52: "1 Momentum on hit". At 0 Edge Momentum the variant is not a
    # legal choice at all; at 1 it is offered, and using it on a hit spends that Momentum.
    engine = _engine(_bundle(talents=[*SABERS_TALENTS, "tianxia.talent.sabers.shield_hacking_rhythm_entry_1_momentum_on_hit"]))
    me, foe = engine.state.actors[ME], engine.state.actors[FOE]
    assert EDGE_MOMENTUM in me.resources
    me.resources[EDGE_MOMENTUM] = 0
    assert not any(" + Shield-Hacking Rhythm" in c.display_name for c in engine.legal_candidates())
    me.resources[EDGE_MOMENTUM] = 1
    variant = next(c.display_name for c in engine.legal_candidates()
                   if " + Shield-Hacking Rhythm" in c.display_name)
    for _ in range(8):
        _ready(engine); _refill(me); me.resources[EDGE_MOMENTUM] = 1
        foe.maximum_hp = foe.current_hp = 2000
        before = len(engine.events)
        _use(engine, variant)
        if foe.current_hp < 2000:
            assert me.resources[EDGE_MOMENTUM] == 0
            assert any(e.event_type == "SAVE_ROLLED" for e in engine.events[before:])
            break
    else:
        raise AssertionError("the Shield-Hacking variant never landed a hit in 8 attempts")


def test_battleline_shove_cut_needs_the_move_and_then_pushes_or_prones():
    # Bible 57_sabers.md:65: on hit after moving 10+ ft, Str save or push 10 ft or Prone
    # (pushed 5 ft even on a successful save). Without the move the same hit forces no save.
    engine = _engine(_bundle(talents=[*SABERS_TALENTS, "tianxia.talent.sabers.cleaves_hewing_entries_cruel_edges#battleline_shove_cut"]), foe_at=(8, 6))
    me, foe = engine.state.actors[ME], engine.state.actors[FOE]

    def variant():
        return next(c.display_name for c in engine.legal_candidates() if " + Battleline Shove-Cut" in c.display_name)

    def reset(foe_x):
        _ready(engine); _refill(me)
        me.position = me.position.model_copy(update={"x": 3, "y": 6})
        foe.maximum_hp = foe.current_hp = 2000
        foe.position = foe.position.model_copy(update={"x": foe_x, "y": 6})
        for cid in [c for c in foe.conditions if "prone" in c]:
            foe.conditions.pop(cid, None)

    for _ in range(8):  # adjacent, no movement this attempt: the hit alone forces no save
        reset(4)
        before = len(engine.events)
        _use(engine, variant())
        if foe.current_hp < 2000:
            assert not any(e.event_type == "SAVE_ROLLED" for e in engine.events[before:])
            break
    else:
        raise AssertionError("the Battleline variant never landed a hit in 8 attempts")

    for _ in range(8):  # move 20 ft into reach first: the hit now forces the Str save
        reset(8)
        move = next(c for c in engine.legal_candidates() if c.display_name.startswith("Move to ")
                    and c.destination is not None and (c.destination.x, c.destination.y) == (7, 6))
        engine.execute_intent(ActionIntent(intent_id="move-in", decision_id=move.decision_id,
                                           candidate_id=move.candidate_id, state_version=move.state_version,
                                           actor_id=ME, target_ids=move.target_ids, destination=move.destination))
        _ready(engine)
        hp_before = foe.current_hp
        before = len(engine.events)
        _use(engine, variant())
        if foe.current_hp < hp_before:
            assert any(e.event_type == "SAVE_ROLLED" for e in engine.events[before:])
            assert any("prone" in c for c in foe.conditions) or foe.position.x >= 9
            break
    else:
        raise AssertionError("the moved Battleline hit never forced its save in 8 attempts")


def test_banner_cleaving_advance_ignores_difficult_terrain_this_turn():
    # Bible 57_sabers.md:67: ignore nonmagical Difficult Terrain this turn. Movement pricing
    # reads combat.motion.ignores_difficult, which flips only once the bonus action is used.
    engine = _engine(_bundle())
    me = engine.state.actors[ME]
    assert not ignores_difficult(engine, me)
    _use(engine, "Banner-Cleaving Advance")
    assert ignores_difficult(engine, me)


def test_horse_cutting_arc_choice_label_matches_its_push_distance():
    # Bible 57_sabers.md:77: pushed 10 feet or knocked Prone, your choice. The label the
    # player picks from must say the distance the chosen effect actually moves the target.
    bundle = _bundle(talents=[*SABERS_TALENTS, "tianxia.talent.sabers.battleline_arcs_execution_presence#horse_cutting_arc"])
    row = next(r for r in bundle["action_catalog"] if r["display_name"] == "Horse-Cutting Arc")
    seen = []
    for effect in _walk_effects(row["parameters"]["typed"]["effects"]):
        if effect.get("type") == "choose_effects":
            for option in effect["options"]:
                for sub in option["effects"]:
                    if sub.get("type") == "forced_movement":
                        seen.append((option["label"], sub["distance_ft"]))
    assert seen and all(label == f"Pushed {distance} feet" for label, distance in seen)












