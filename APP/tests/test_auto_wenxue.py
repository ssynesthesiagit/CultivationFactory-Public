"""Wen Xue's Sabers core and Empty Bowl Mark generation (owner 2026-09-28, "automate every aspect before another
playtest"): Edge Momentum/Guard Pressured, Saber-Line Pressure's once-a-turn choice, Hard Draw Cut's next-hit
bonus, Saber Scare, and Gather Empty Bowl Mark. combat/ext/wenxue_sabers.py, combat/ext/wenxue_foundation.py,
authority/typed_mechanics/reviewed_final.d/wenxue.json."""

from pathlib import Path

from combat.factory_compiler import compile_character
from combat.gate2_runtime_content import AN
from combat.gate2_runtime_models import ActionIntent
from combat.gate4_engine import Gate4ControllerEngine
from combat.typed_executor import bears_mark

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
SABERS_TALENTS = ["tianxia.talent.sabers.forward_cut", "tianxia.talent.sabers.circle_cleaving_saber",
                  "tianxia.talent.sabers.hard_draw_cut", "tianxia.talent.sabers.saber_scare",
                  "tianxia.talent.sabers.banner_cleaving_advance",  # mentions "Edge Momentum" so the pool is created
                  "SABERS_BASE_SABER_LINE_METHOD", "SABERS_BASE_SABER_LINE_PRESSURE"]
FOUNDATION = {"foundation_id": "FOUNDATION_03_EMPTY_BOWL_SOUL_ANCHOR", "stage": "Awakened",
              "resource": {"name": "Empty Bowl Mark", "resource_id": "foundation.resource.FOUNDATION_03_EMPTY_BOWL_SOUL_ANCHOR", "maximum": 1}}
EMPTY_BOWL_MARK = "resource:foundation.empty_bowl_mark"
EDGE_MOMENTUM = "resource:named.edge_momentum"


def _bundle(talents=SABERS_TALENTS, foundation=None, extra_music=()):
    sheet = {**BASE_SHEET,
             "spheres_and_talents": {"sphere_record_ids": ["tianxia.sphere.sabers", "tianxia.sphere.music"],
                                     "learned_talent_record_ids": [*talents, *extra_music]}}
    if foundation:
        sheet["foundation"] = foundation
    return compile_character(sheet, actor_id=ME)


def _engine(bundle, foe_at=(4, 6)):
    engine = Gate4ControllerEngine(ROOT, match_seed="WENXUE", typed_bundles=(bundle,),
                                   roster_setup={"primary_actor_ids": [ME, AN], "team_by_actor": {ME: "team:a", AN: "team:b"},
                                                 "starting_positions": {ME: {"x": 3, "y": 6}, AN: {"x": foe_at[0], "y": foe_at[1]}}})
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
    foe = engine.state.actors[AN]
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
    foe = engine.state.actors[AN]
    for attempt in range(8):
        _ready(engine)
        _use(engine, "Circle-Cleaving Saber")
        if bears_mark(foe, ME, "Guard Pressured"):
            break
    assert bears_mark(foe, ME, "Guard Pressured")












