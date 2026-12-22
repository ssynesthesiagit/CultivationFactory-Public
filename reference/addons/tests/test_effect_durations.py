"""How long an effect lasts (hunt 2026-09-29, bug 1: "effect-level durations are ignored"). A typed effect carries its own
duration -- a "duration" string and the printed words -- and combat/typed_executor.py read only effect["expires_on"] and the whole
ability's duration: Thunder That Answers First's "cannot take Reactions until the end of its next turn" ended with the turn it was
cast in (its Disadvantage never ended), and World as Canvas's "Speed is reduced by 10 feet until the start of its next turn" never
ended at all. effect_expiry() / stated_expiry() name the turn; combat/ext/effect_durations.py ends what the engine has no name for."""

import json
from pathlib import Path

import pytest

from combat import typed_executor, typed_reactions
from combat.ext import effect_durations
from combat.factory_compiler import TYPED_AUTHORITY, compile_character
from combat.gate2_engine import Gate2Engine
from tests.h1_support import FOE as H1_FOE
from combat.gate4_engine import Gate4ControllerEngine
from tests.turn_support import end_turn as _end_turn

ROOT = Path(__file__).resolve().parents[1]

ME = "actor:factory.docket"
DARK = ["DARK_BASE_DARKNESS", "TAL_DARK_MELD", "TAL_DARK_RAPID_MELD", "TAL_DARK_PERSISTENT_MELD"]


def _sheet(talents):
    return {
        "identity": {"proficiency_bonus": 4, "cultivation_level": 10, "path": "Qi Cultivation", "key_ability": "CON"},
        "ability_scores_and_statistics": {
            "abilities": [{"ability": ability, "score": 14, "modifier": 2}
                          for ability in ("STR", "DEX", "CON", "INT", "WIS", "CHA")],
            "primary_resource": {"name": "Qi", "maximum": 30}, "armor_class": {"base_value": 14},
            "hit_points": {"maximum": 60}, "speed": {"walking_ft": 30},
            "technique_save_dc": 30, "technique_attack_bonus": 8,
        },
        "spheres_and_talents": {
            "sphere_record_ids": ["tianxia.sphere.dark"], "learned_talent_record_ids": talents,
        },
    }


def _my_turn(engine):
    engine.state.current_slot_index = engine.state.initiative_order.index(ME)
    engine.state.current_actor_id = ME
    engine._system_start_turn()

MECH = json.loads(TYPED_AUTHORITY.read_bytes())["mechanics"]
RULES_TEXT = json.loads((TYPED_AUTHORITY.parent / "typed_mechanics/rules_text.json").read_text())
THUNDER = MECH["TAL_LIGHTNING_THUNDER_THAT_ANSWERS_FIRST"]["effects"][0]
CANVAS = MECH["tianxia.talent.ink.world_as_canvas"]["effects"]
ASH = MECH["TAL_MAGMA_BOILING_ASH_SKY"]["effects"]
# The cloud is a zone whose "starts its turn inside" trigger holds the Constitution save (typed so since the sw-lightning review;
# "A hostile creature that starts its turn inside makes a Constitution saving throw."), so the save is no longer ASH[1].
ASH_SAVE = ASH[0]["triggers"][0]["effects"][0]
LASTING = {"kind": "minutes", "amount": 1, "concentration": True}




def _fight(seed="DURATIONS", engine_class=Gate4ControllerEngine):
    engine = engine_class(ROOT, match_seed=seed, typed_bundles=(compile_character(_sheet([*DARK]), actor_id=ME),),
                          roster_setup={"primary_actor_ids": [ME, H1_FOE], "team_by_actor": {ME: "team:a", H1_FOE: "team:b"},
                                        "starting_positions": {ME: {"x": 3, "y": 6}, H1_FOE: {"x": 10, "y": 6}}})
    _my_turn(engine)
    return engine, engine.state.actors[ME], engine.state.actors[H1_FOE]


def _ctx(engine, user, target, duration=None):
    action = engine.action_catalog[next(a for a in user.action_ids if a in engine.action_catalog)]
    typed = {"effects": [], "riders": [], "weapon": None, "duration": duration or {"kind": "instant"},
             "numbers": {"pb": 2, "cl": 5, "save_dc": 30, "attack_bonus": 5}}
    return typed_executor.Context(engine, user, action, None, typed, [target], target, {})


def _conditions(actor, name):
    return [c for c in actor.conditions.values() if c.condition_id == typed_executor.CONDITION_PREFIX + name]


def _modifiers(actor, field):
    return [m for m in actor.modifiers.values() if m.target_field == field]


def _expiry(ctx, effect, subject=None, **kwargs):
    return typed_executor.effect_expiry(ctx, effect, subject or ctx.target, **kwargs)


# ------------------------------------------------------------------ the hunt's cases






def test_boiling_ash_sky_results_last_until_the_start_of_the_enemys_next_turn():
    engine, me, foe = _fight()
    _end_turn(engine)  # the cloud's save comes as the enemy's turn starts
    speed, invisible = ASH_SAVE["on_fail"][1], ASH_SAVE["on_fail"][2]
    typed_executor.run_effects(_ctx(engine, me, foe, LASTING), [speed, invisible])  # Concentration does not stretch them
    assert [m.expires_on for m in _modifiers(foe, "speed_ft")] == [effect_durations.token("start", H1_FOE, foe.turns_started + 1)]  # filed under the applier; expires on the enemy's next turn
    assert [c.expires_on for c in _conditions(foe, "no_invisible")] == [effect_durations.token("start", H1_FOE, foe.turns_started + 1)]
    assert _end_turn(engine) == ME
    assert _modifiers(foe, "speed_ft") and _conditions(foe, "no_invisible")  # not at the cloud owner's turn
    assert _end_turn(engine) == H1_FOE
    assert not _modifiers(foe, "speed_ft") and not _conditions(foe, "no_invisible")




# ------------------------------------------------------------------ what the ability lasts is not cut short




# ------------------------------------------------------------------ which name, which turn




SOURCE, HOLDER = "the user's next turn", "the enemy's next turn"
ONE_ROUND, TEN_ROUNDS = "a round from now", "ten rounds from now"  # the round clock: the same place in the turn order, that far on








































# ------------------------------------------------------------------ the plug-in




