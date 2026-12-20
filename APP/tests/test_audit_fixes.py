"""Fixes for Astra's audit of the 2026-09-26 combat work.

1. The compiler read reactions with the phrase classifier alone, while the reaction report
   (reaction_triggers.distribution) counts the normalized-trigger rewrites and "you or an ally": 10 reactions
   the rewrites make runnable were never compiled and 8 "you or an ally" ones covered only the reactor.
2. A choose-one option was aimed by the ability's shared effects: an attacking option of a menu whose shared part
   is empty compiled as an ally-only action.
3. "Remove Poisoned" (Purify the Pulse) and "end the Poisoned condition" were typed as applying the condition.
"""

import json
from pathlib import Path

from combat import typed_executor
from combat.factory_compiler import compile_character
from combat.gate2_engine import Gate2Engine
from combat.typed_executor import Context
from factory_authoring.typed_structure import removals_as_removals
from tests.generic_reactions_support import FOE, foe_bundle

ROOT = Path(__file__).resolve().parents[1]
ACTOR = "actor:factory.audit_fixes"
SHEET = {
    "identity": {"key_ability": "INT", "proficiency_bonus": 4, "cultivation_level": 10, "path": "Qi Cultivation"},
    "ability_scores_and_statistics": {
        "abilities": [{"ability": a, "score": 14, "modifier": 2} for a in ("STR", "DEX", "CON", "INT", "WIS", "CHA")],
        "primary_resource": {"name": "Qi", "maximum": 20}, "armor_class": {"base_value": 14}, "hit_points": {"maximum": 60},
        "speed": {"walking_ft": 30}, "technique_save_dc": 15, "technique_attack_bonus": 7,
    },
}


def _sheet(ids):
    return {**SHEET, "aspects_and_talents": {"learned_talent_record_ids": list(ids)}}


def test_the_compiler_reads_reactions_as_the_report_counts_them():
    authority = json.loads((ROOT / "authority" / "Tianxia_Typed_Mechanics_Authority_R1.json").read_bytes())
    qi_mirror = "tianxia.subpath.qi.mirror_cultivator.feature.qi_mirror"  # runnable only through the rewrites
    bell = "tianxia.talent.metal.control_magnetism_resonance_arts#bell_metal_counter"  # "you or an ally"
    bundle = compile_character(_sheet([qi_mirror, bell]), actor_id=ACTOR, typed_authority=authority)
    rows = {row["feature_id"]: row for row in bundle["typed_reactions"]}
    assert qi_mirror in rows and rows[qi_mirror]["kind"] == "attacked"
    assert rows[bell]["kind"] == "ally_hit" and rows[bell]["includes_self"]


def test_qi_mirror_carries_its_triggering_ac_into_every_response():
    """ENGPUSH339: Qi Mirror prints +2 AC against the triggering attack, then a chosen Reflection
    response. The reaction compiler presets and retains one option's effects, so the shared AC bonus
    must ride inside every option (the Haft Guard shape) typed duration="triggering_attack" (the
    attack-only form), or the feature pays 2 Qi and a Reaction for no defense. Slip's step prints no
    Opportunity Attacks, carried by the general no_opportunity_attacks movement flag."""
    authority = json.loads((ROOT / "authority" / "Tianxia_Typed_Mechanics_Authority_R1.json").read_bytes())
    qi_mirror = "tianxia.subpath.qi.mirror_cultivator.feature.qi_mirror"
    bundle = compile_character(_sheet([qi_mirror]), actor_id=ACTOR, typed_authority=authority)
    rows = [row for row in bundle["typed_reactions"] if row["feature_id"] == qi_mirror]
    assert rows and all(row["kind"] == "attacked" for row in rows)

    def attack_only_ac(effects):
        return [e for e in effects or []
                if e.get("type") == "ac_bonus" and e.get("duration") == "triggering_attack"
                and (e.get("amount") == 2 or e.get("flat") == 2)]

    for row in rows:
        assert attack_only_ac(row["effects"]), row["effects"]
        modes = {mode["label"]: mode["effects"] for mode in row.get("reaction_modes") or []}
        assert set(modes) == {"Rebound Ray", "Slip Between Reflections", "Silvered Guard", "Read the Angle"}
        for label, effects in modes.items():
            assert attack_only_ac(effects), (label, effects)
        slip = [e for e in modes["Slip Between Reflections"] if e.get("type") == "movement"]
        assert len(slip) == 1 and slip[0].get("no_opportunity_attacks") is True


def test_each_option_is_aimed_by_its_own_effects():
    menu = {"mechanic_id": "MENU", "name": "Menu", "aspect_id": "tianxia.aspect.test", "kind": "talent",
            "activation": {"economy": "action"}, "effects": [], "riders": [], "range": {"kind": "feet", "feet": 30},
            "area": None, "duration": {"kind": "instant"}, "cost": [],
            "options": [{"label": "Strike", "effects": [{"type": "damage", "applies_to": "target", "dice": {"count": 2, "sides": 6}}]},
                        {"label": "Mend", "effects": [{"type": "healing", "applies_to": "target", "flat": 5}]}]}
    bundle = compile_character(_sheet(["MENU"]), actor_id=ACTOR, typed_authority={"mechanics": {"MENU": menu}})
    kinds = {row["display_name"]: row["target_kind"] for row in bundle["action_catalog"] if row["display_name"].startswith("Menu:")}
    assert kinds == {"Menu: Strike": "HOSTILE_ENTITY", "Menu: Mend": "ALLY_OR_SELF"}


def test_a_removed_condition_is_removed_not_applied():
    effects = [{"type": "condition", "condition": "poisoned", "applies_to": "target", "evidence": "Poisoned"},
               {"type": "condition", "condition": "restrained", "applies_to": "target", "evidence": "The target is Restrained"}]
    by_label = removals_as_removals(effects, "Remove Poisoned")
    assert [row["type"] for row in by_label] == ["remove_condition", "condition"]  # the label names only Poisoned
    by_text = removals_as_removals([{"type": "condition", "condition": "frightened", "evidence": "End the Frightened condition on the target"},
                                    {"type": "condition", "condition": "blinded", "evidence": "Blinded until the end of your next turn"}])
    assert [row["type"] for row in by_text] == ["remove_condition", "condition"]  # "until the end of" is not a removal

    bundle = compile_character(_sheet([]), actor_id=ACTOR, typed_authority={"mechanics": {}})
    engine = Gate2Engine(ROOT, match_seed="AUDIT-REMOVE", typed_bundles=(bundle, foe_bundle()),
                         roster_setup={"primary_actor_ids": [ACTOR, FOE], "team_by_actor": {ACTOR: "team:a", FOE: "team:b"}})
    actor = engine.state.actors[ACTOR]
    action = next(iter(engine.action_catalog.values()))
    ctx = Context(engine, actor, action, None, {}, [actor], actor)
    typed_executor.block_condition(ctx, {"type": "condition", "condition": "poisoned", "applies_to": "self"})
    assert any(c.condition_id == "condition:typed.poisoned" for c in actor.conditions.values())
    typed_executor.block_remove_condition(ctx, {"type": "remove_condition", "condition": "poisoned", "applies_to": "self"})
    assert not any(c.condition_id == "condition:typed.poisoned" for c in actor.conditions.values())
