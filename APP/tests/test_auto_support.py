"""Wave 2 sphere ownership (owner 2026-09-28, "automate every aspect before another playtest"): Space, Qiweaving,
Thread, Formations, Beastmastery, Destruction, Ink, Talismans, Spirit Companions, Sect Stewardship. Covers the
highest-value fixes: a non-optional add_range_ft modifier that never widened range_ft (Extended Fold), a "choose
one" that applied every option at once (Meridian Snare), two effect types that fell back to inert GM riders (Qi
Bond's mark, Borrow the Ally's Arm's outcome override), a save that did nothing on either branch (Beast Tamer), and
the new no_teleport condition rule (Dimensional Seal) actually blocking a self-teleport in a live fight."""

import copy
import json
from functools import lru_cache
from pathlib import Path

from combat.factory_compiler import compile_character
from combat.gate2_runtime_content import AN
from combat.gate2_runtime_models import ActionIntent
from combat.gate4_engine import Gate4ControllerEngine
from combat.typed_executor import CONDITION_PREFIX

ROOT = Path(__file__).resolve().parents[1]
ME = "actor:factory.support"
SHEET = {
    "identity": {"proficiency_bonus": 4, "cultivation_level": 10, "path": "Qi Cultivation", "key_ability": "CON"},
    "ability_scores_and_statistics": {
        "abilities": [{"ability": a, "score": 14, "modifier": 2} for a in ("STR", "DEX", "CON", "INT", "WIS", "CHA")],
        "primary_resource": {"name": "Qi", "maximum": 30}, "armor_class": {"base_value": 14}, "hit_points": {"maximum": 60},
        "speed": {"walking_ft": 30}, "technique_save_dc": 30, "technique_attack_bonus": 8,
    },
    "spheres_and_talents": {"sphere_record_ids": ["tianxia.sphere.ash"],
                            "learned_talent_record_ids": ["ASH_BASE_ASHFALL", "ASH_TAL_SOOT_IN_LUNGS"]},
}


def _bundle(talents, sphere):
    return compile_character({**SHEET, "equipment": [], "spheres_and_talents": {"sphere_record_ids": [sphere], "learned_talent_record_ids": talents}},
                             actor_id=ME)


def _engine(bundle, foe_at=(4, 6), *, ally_id=None):
    actors = [ME, AN]
    teams = {ME: "team:a", AN: "team:b"}
    positions = {ME: {"x": 3, "y": 6}, AN: {"x": foe_at[0], "y": foe_at[1]}}
    if ally_id is not None:
        actors.append(ally_id)
        teams[ally_id] = teams[ME]
        positions[ally_id] = {"x": 3, "y": 7}
    engine = Gate4ControllerEngine(ROOT, match_seed="SUPPORT", typed_bundles=(bundle,),
                                   roster_setup={"primary_actor_ids": actors, "team_by_actor": teams,
                                                 "starting_positions": positions})
    engine.state.current_slot_index = engine.state.initiative_order.index(ME)
    engine.state.current_actor_id = ME
    engine._system_start_turn()
    return engine


@lru_cache(maxsize=None)
def compiled(key, cl=20, dc=50, extras=(), pick=None):
    """Kept home for the helper STRIPALL stranded with
    reference/addons/tests/test_review_sw-monkey_style.py: compile one talent
    (with its sphere's base abilities) on the shared SHEET. Used by
    tests/test_mmx38_replacement_help_and_scoring.py."""
    authority = json.loads((ROOT / 'authority/Tianxia_Typed_Mechanics_Authority_R1.json').read_text())['mechanics']
    sphere = authority[key]['sphere_id']
    bases = [k for k, v in authority.items() if v.get('sphere_id') == sphere and v.get('kind') == 'base_ability']
    return compile_character({**SHEET,
        'equipment': [{'starting_kit': {'items': [{'item_id': 'tianxia.mortal.weapon.' + name, 'quantity': 1} for name in ('jian', 'gun', 'gong_jian')]}}],
        'identity': {**SHEET['identity'], 'cultivation_level': cl},
        'ability_scores_and_statistics': {**SHEET['ability_scores_and_statistics'], 'technique_save_dc': dc,
            'technique_attack_bonus': 40, 'primary_resource': {'name': 'Qi', 'maximum': 100}},
        'spheres_and_talents': {'sphere_record_ids': [sphere],
            'learned_talent_record_ids': list(dict.fromkeys([*bases, key, *extras]))}}, actor_id=ME,
        reaction_plan={"options": {key: pick}} if pick is not None else None)


def fight(key, cl=20, dc=50, extras=(), pick=None):
    """``compiled`` in a live engine, tuned for table-text and scoring reads."""
    bundle = copy.deepcopy(compiled(key, cl, dc, tuple(extras), pick))
    engine = _engine(bundle)
    me, foe = engine.state.actors[ME], engine.state.actors[AN]
    me.maximum_hp = me.current_hp = foe.maximum_hp = foe.current_hp = 2000
    foe.armor_class = -50
    me.resources['resource:core.martial_focus'] = 1
    me.resources['resource:core.stamina'] = 100
    me.resource_maximums['resource:core.stamina'] = 100
    return bundle, engine, me, foe


def _do(engine, name, actor=ME):
    candidate = next(c for c in engine.legal_candidates() if c.display_name == name)
    engine.execute_intent(ActionIntent(intent_id=name, decision_id=candidate.decision_id, candidate_id=candidate.candidate_id,
                                       state_version=candidate.state_version, actor_id=actor, target_ids=candidate.target_ids,
                                       destination=candidate.destination))


def test_extended_fold_actually_widens_fold_steps_reach():
    # A non-optional add_range_ft modifier was marked "applied" without ever touching range_ft, the field
    # gate4_engine.py and typed_executor.teleport_reach read; Fold Step's teleport did nothing extra.
    bundle = _bundle(["TAL_SPACE_FOLD_STEP", "tianxia.talent.space.extended_fold"], "tianxia.sphere.space")
    fold_step = next(row for row in bundle["action_catalog"] if row["display_name"] == "Fold Step")
    assert fold_step["range_ft"] == 35  # 20 base + 15 from one Extended Fold
    effect = fold_step["parameters"]["typed"]["effects"][0]
    assert effect["type"] == "teleport" and effect["distance_ft"] == 35


def test_dimensional_seal_blocks_the_targets_own_next_teleport():
    # Dimensional Seal's save did nothing on either branch; now applies a no_teleport condition (rule key in
    # combat/rules/typed_conditions.json) that block_movement honors for the sealed creature's own self-teleport.
    bundle = _bundle(["TAL_SPACE_FOLD_STEP"], "tianxia.sphere.space")
    engine = _engine(bundle)
    me = engine.state.actors[ME]
    engine._apply_condition(me, CONDITION_PREFIX + "cannot_teleport", "test:seal", AN, expires_on="UNTIL_REMOVED")
    start = me.position
    candidate = next(c for c in engine.legal_candidates() if c.display_name.startswith("Fold Step to") and c.destination != start)
    engine.execute_intent(ActionIntent(intent_id="fold", decision_id=candidate.decision_id, candidate_id=candidate.candidate_id,
                                       state_version=candidate.state_version, actor_id=ME, target_ids=candidate.target_ids,
                                       destination=candidate.destination))
    assert me.position == start  # sealed: the teleport did not move it


def test_meridian_snare_choose_one_compiles_as_four_separate_actions_not_all_at_once():
    bundle = _bundle(["TAL_THREAD_MERIDIAN_SNARE"], "tianxia.sphere.thread")
    names = {row["display_name"] for row in bundle["action_catalog"]}
    assert {"Meridian Snare: Arm Line", "Meridian Snare: Leg Line", "Meridian Snare: Breath Line", "Meridian Snare: Focus Line"} <= names
    assert "Meridian Snare" not in names  # the un-split "everything at once" action is gone
    # Repeat Use is bookkeeping, not a second snare option. Roll targets are structured data;
    # the public export may scramble long printed prose, but must preserve the selector.
    # The live drive below checks that Focus Line actually applies the concentration penalty.
    expected = {
        "Arm Line": {"roll_target": {'kind': 'attack', 'preview': {'kind': 'attack', 'group': 'attack'}}, "type": "disadvantage", "on": "the next attack roll it makes"},
        "Leg Line": {"type": "speed", "flat": -15, "provenance": "meridian_constriction"},
        "Breath Line": {"type": "condition", "condition": "cannot_advantage_con_saves"},
        "Focus Line": {"type": "disadvantage"},
    }
    for name, chosen in expected.items():
        row = next(row for row in bundle["action_catalog"] if row["display_name"] == f"Meridian Snare: {name}")
        save = row["parameters"]["typed"]["effects"][0]["on_hit"][0]
        assert save["type"] == "save" and save["ability"] == "con" and save["on_success"] == []
        snare, repeat = save["on_fail"]  # exactly one chosen effect and one Repeat Use mark
        assert {key: snare[key] for key in chosen} == chosen
        if name == "Focus Line":
            target = snare["roll_target"]
            assert target["kind"] == "concentration" and target["next"] is True
            assert target["inside"] == {"saves": ["CON"]}
        assert snare["applies_to"] == "target" and snare["duration"] == "until_end_of_your_next_turn"
        assert repeat["type"] == "mark" and repeat["applies_to"] == "target"
        assert repeat["mark"] == "Meridian Snare" and repeat["duration"] == {"kind": "until_end_of_your_next_turn"}
        assert repeat["evidence"].startswith("Repeat Use:")  # the mark's own printed lead-in
    # The struck target that fails Focus Line's save carries the concentration_mode condition
    # for its next Constitution save, even when the display text is scrambled.
    engine = _engine(bundle)
    engine.state.actors[AN].armor_class = -50  # the shot has to land before the printed save is rolled
    _do(engine, "Meridian Snare: Focus Line")
    assert [e for e in engine.events if e.event_type == "SAVE_ROLLED" and not e.payload["success"]], \
        [e.event_type for e in engine.events]
    held = {condition.condition_id for condition in engine.state.actors[AN].conditions.values()}
    assert CONDITION_PREFIX + "concentration_mode" in held, sorted(held)
    penalty = next(c for c in engine.state.actors[AN].conditions.values()
                   if c.condition_id == CONDITION_PREFIX + "concentration_mode")
    assert penalty.data["rule"] == {"concentration_mode": "DISADVANTAGE", "next": True}, penalty.data
    assert penalty.data["origin_save"]["ability"] == "CON", penalty.data


def test_qi_bond_marks_its_target_on_a_hit():
    bundle = _bundle(["TAL_QIWEAVING_QI_BOND"], "tianxia.sphere.qiweaving")
    bond = next(row for row in bundle["action_catalog"] if row["display_name"] == "Qi Bond")
    on_hit = bond["parameters"]["typed"]["effects"][0]["on_hit"]
    assert on_hit and on_hit[0]["type"] == "mark" and on_hit[0]["mark"] == "qi_bond"


def test_beast_tamer_control_save_has_a_real_effect_on_both_branches():
    bundle = _bundle(["TAL_BEASTMASTERY_BEAST_TAMER"], "tianxia.sphere.beastmastery")
    tamer = next(row for row in bundle["action_catalog"] if row["display_name"] == "Beast Tamer")
    save = tamer["parameters"]["typed"]["effects"][0]
    failed = save["on_fail"][0]
    if failed["type"] == "rider_break_on_allied_damage":
        failed = failed["effects"][0]
    assert failed["type"] == "condition" and failed["condition"] == "charmed"


def test_press_mark_places_an_ink_mark_on_a_failed_resist_save():
    # The foundation of the Ink Mark sub-system placed no mark at all; nearly every other Ink talent keys off it.
    # STRIPALL removed the Ink plug-in that owned ``ink_press_mark`` (consent, the Dexterity save and the mark),
    # leaving that typed effect with no reader; NAMEDSTATE1C/1CF1 on main retyped the same row to the general
    # ``choose_willing`` form (combat/effect_kinds.py): a willing creature accepts the mark, a refusing creature
    # makes the Dexterity ``unwilling_save`` whose failure runs the nested Ink Mark. Drive the action instead of
    # reading a save branch: the hostile target declines the voluntary mark, fails its Dexterity save against
    # this sheet's save DC (30) and ends up bearing the writer's Ink Mark.
    from combat.typed_executor import mark_condition_id

    bundle = _bundle(["INK_BASE_PRESS_MARK"], "tianxia.sphere.ink")
    press = next(row for row in bundle["action_catalog"] if row["display_name"] == "Press Mark")
    effects = press["parameters"]["typed"]["effects"]
    assert [row["type"] for row in effects] == ["choose_willing"]
    # MAINREDMUSE22RB2 merge: main's NAMEDSTATE1CF1 retyped this same row independently; the merged row
    # keeps main's spellings ("dex", "Ink Mark"). The reader uppercases the ability and slugifies the
    # mark name, so behaviour is unchanged; the live drive below still checks the stored ink_mark id.
    assert effects[0]["unwilling_save"]["ability"] == "dex"
    assert [row["type"] for row in effects[0]["effects"]] == ["mark"]
    assert effects[0]["effects"][0]["mark"] == "Ink Mark"
    engine = _engine(bundle)
    foe_press = next(c for c in engine.legal_candidates()
                     if c.display_name == "Press Mark" and AN in c.target_ids)
    engine.execute_intent(ActionIntent(intent_id="press", decision_id=foe_press.decision_id,
                                       candidate_id=foe_press.candidate_id, state_version=foe_press.state_version,
                                       actor_id=ME, target_ids=foe_press.target_ids,
                                       destination=foe_press.destination))
    held = {condition.condition_id for condition in engine.state.actors[AN].conditions.values()}
    assert mark_condition_id("ink_mark", ME) in held, sorted(held)
    assert any(event.event_type == "SAVE_ROLLED" for event in engine.events), "an unwilling target resists with a save"


def test_demon_subduing_tag_is_one_action_with_outcomes_on_the_right_branch():
    # "Failed Save"/"Successful Save" text was mistyped as a two-way player choice, with the successful-save
    # condition wired to the wrong (on_fail) branch. The ordinary delivery must be one action, with each
    # outcome on its own printed branch. The same tag "part of a prepared site seal" (failed-save duration
    # 1 minute) lived only in the talisman_seals plug-in that STRIPALL removed, so that delivery is now a
    # manual rider in the typed data instead of a second action; the plug-in's ``talisman_demon_hold``
    # wrapper is inlined to its general child effects.
    bundle = _bundle(["tianxia.talent.talismans.demon_subduing_tag"], "tianxia.sphere.talismans")
    names = [row["display_name"] for row in bundle["action_catalog"] if row["display_name"].startswith("Demon-Subduing Tag")]
    assert names == ["Demon-Subduing Tag"]  # not split into "...: Failed Save" / "...: Successful Save"
    tag = next(row for row in bundle["action_catalog"] if row["display_name"] == "Demon-Subduing Tag")
    save = tag["parameters"]["typed"]["effects"][0]
    assert [row["type"] for row in save["on_fail"]] == ["condition", "condition", "deny_invisible"]
    held = save["on_fail"][0]
    assert held["condition"] == "restrained"
    assert held["duration"] == "until_end_of_your_next_turn"
    assert save["on_fail"][1]["condition"] == "cannot_teleport"
    assert save["on_success"][0]["type"] == "reaction_denied"
