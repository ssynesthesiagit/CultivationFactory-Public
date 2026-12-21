"""Compiled factory test character shared by kept tests.

One level-17 sheet (``SHEET``/``ACTOR``) compiled through the real factory
compiler, plus weapon-catalog and Gate2 duel builders over it. This is the
kept home for the helpers STRIPALL stranded when it moved the old add-on test
module to reference/addons/tests/; nothing here imports from reference/.
"""

import json
from pathlib import Path

from combat.factory_compiler import compile_character
from combat.gate2_engine import Gate2Engine
from tests.generic_reactions_support import FOE, foe_bundle

FOE2 = "actor:factory.foe2"
FOE3 = "actor:factory.foe3"

ROOT = Path(__file__).resolve().parents[1]
ACTOR = "actor:factory.test"
SHEET = {
    "identity": {"display_name": "Test Cultivator", "cultivation_level": 17, "proficiency_bonus": 6, "key_ability": "CON"},
    "ability_scores_and_statistics": {
        "abilities": json.dumps([{"ability": a, "modifier": m, "score": 10 + 2 * m} for a, m in
                                 (("STR", 4), ("DEX", 2), ("CON", 4), ("INT", 0), ("WIS", 0), ("CHA", 0))]),
        "armor_class": json.dumps({"base_value": 14}), "hit_points": json.dumps({"maximum": 120}),
        "initiative": json.dumps({"bonus": 2}), "speed": json.dumps({"walking_ft": 30}),
        "primary_resource": json.dumps({"name": "Stamina", "maximum": 40}),
        "technique_attack_bonus": 10, "technique_save_dc": 18,
    },
    "aspects_and_talents": {
        "aspect_record_ids": ["tianxia.aspect.brute", "tianxia.aspect.sabers"],
        "learned_talent_record_ids": ["TAL_BRUTE_MOUNTAIN_MOVING_PALM", "tianxia.talent.sabers.forward_cut_entry_action_0_cp"],
    },
    "equipment": [{"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon.dao"}]}}],
}


def _weapons_of(items, paths=("tianxia.path.qi_cultivation",), extra_ids=(), strength=None, features=(), aspects=()):
    abilities = [{"ability": a, "modifier": m, "score": 10 + 2 * m} for a, m in (("STR", 4), ("DEX", 2), ("CON", 4), ("INT", 0), ("WIS", 0), ("CHA", 0))]
    if strength is not None:
        abilities[0] = {"ability": "STR", "modifier": (strength - 10) // 2, "score": strength}
    sheet = {**SHEET, "equipment": [{"starting_kit": {"items": [{"item_id": item} for item in items]}}],
             "ability_scores_and_statistics": {**SHEET["ability_scores_and_statistics"], "abilities": json.dumps(abilities)},
             "path_and_subpath": {"path_record_ids": list(paths), "path_feature_record_ids": list(features)},
             "aspects_and_talents": {**SHEET["aspects_and_talents"], "automatic_aspect_component_record_ids": list(extra_ids)}}
    bundle = compile_character(sheet, actor_id=ACTOR, granted_aspects=list(aspects))
    return bundle, {row["source_definition_id"].split(".weapon.")[-1]: row for row in bundle["action_catalog"]
                    if ".weapon." in row["source_definition_id"] and not row["source_definition_id"].endswith(".pickup")}


def _duel(bundle, seed, *, gap=1):
    engine = Gate2Engine(ROOT, match_seed=seed, typed_bundles=(bundle, foe_bundle()),
                         roster_setup={"primary_actor_ids": [ACTOR, FOE], "team_by_actor": {ACTOR: "team:a", FOE: "team:b"}})
    me, foe = engine.state.actors[ACTOR], engine.state.actors[FOE]
    me.position, foe.position = me.position.model_copy(update={"x": 3, "y": 6}), foe.position.model_copy(update={"x": 3 + gap, "y": 6})
    engine.state.current_actor_id = ACTOR
    return engine, me, foe


def factory_engine(seed, *, foes=(FOE, FOE2, FOE3), foe_hp=200, **engine_options):
    """Gate2 engine seating the compiled SHEET character (ACTOR) against ``foes``: the sibling of ``_duel`` for
    tests that take the engine's own placement and initiative. Each foe is the generic foe bundle with its
    hit points raised to ``foe_hp`` so one probe's damage does not end the fight. ACTOR is the current actor."""
    bundles = (compile_character(SHEET, actor_id=ACTOR), *(foe_bundle(foe) for foe in foes))
    engine = Gate2Engine(ROOT, match_seed=seed, typed_bundles=bundles,
                         roster_setup={"primary_actor_ids": [ACTOR, *foes],
                                       "team_by_actor": {ACTOR: "team:a", **{foe: "team:b" for foe in foes}}},
                         **engine_options)
    for foe in foes:
        engine.state.actors[foe].maximum_hp = engine.state.actors[foe].current_hp = foe_hp
    engine.state.current_slot_index = engine.state.initiative_order.index(ACTOR)
    engine.state.current_actor_id = ACTOR
    return engine


def factory_match(persistence, seed, *, foes=(FOE,), **options):
    """Start a saved fight through ``persistence`` with the compiled SHEET character (ACTOR, manual control)
    against ``foes`` (LOCAL_AUTO, each on its own square). The saved-fight sibling of ``factory_engine``:
    no built-in practice fighter is seated. ``options`` pass through to ``create_match`` (maximum_rounds, battlefield)."""
    bundles = (compile_character(SHEET, actor_id=ACTOR), *(foe_bundle(foe) for foe in foes))
    return persistence.create_match(
        match_seed=seed,
        typed_bundles=bundles,
        roster_setup={
            "primary_actor_ids": [ACTOR, *foes],
            "team_by_actor": {ACTOR: "team:a", **{foe: "team:b" for foe in foes}},
            "starting_positions": {ACTOR: {"x": 1, "y": 1},
                                   **{foe: {"x": 5 + 2 * n, "y": 5} for n, foe in enumerate(foes)}},
            "rules": {"zero_hp": "dying_2024", "finalized_turns": "skip_finalized_v1"},
            "participant_control_modes": {ACTOR: "MANUAL", **{foe: "LOCAL_AUTO" for foe in foes}},
        },
        **options,
    )
