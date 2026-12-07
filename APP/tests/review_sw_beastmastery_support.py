"""Re-homed sweep-beastmastery harness for APP tests (REFHELPB3).

Verbatim from the donor test module moved to reference/addons/tests/
(SHEET itself comes from tests/test_zones.py, which stays in APP);
used by test_mounts.py, test_mgr_t14_rider_package.py and
test_mmx89_defeated_summoner_summons.py. Imports nothing under reference/.
"""
import copy
from pathlib import Path

from combat.factory_compiler import compile_character
from combat.gate2_runtime_content import AN
from combat.gate2_runtime_models import ActionIntent
from combat.gate4_engine import Gate4ControllerEngine
from combat.typed_executor import CONDITION_PREFIX
from tests.test_zones import SHEET

ROOT = Path(__file__).resolve().parents[1]
ME, ALLY = "actor:factory.probe", "actor:factory.probe_ally"
FAILS, PASSES = 40, -5  # the foe's saves total 0 to 24: a save against DC 40 is always failed, against DC -5 always passed
BERSERKER, BEAUTY, BEASTMASTERY = "tianxia.sphere.berserker", "tianxia.sphere.beauty", "tianxia.sphere.beastmastery"
REVIEW_FILE = ROOT / "authority/typed_mechanics/reviewed_final.d/review_sw-beastmastery.json"
WAR_GOD, WARPATH, RAMPAGE = "TAL_BERSERKER_WAR_GOD_INCARNATION", "TAL_BERSERKER_COURT_OF_THE_UNBROKEN_WARPATH", "TAL_BERSERKER_WORLD_BREAKING_RAMPAGE"
BLOW = "tianxia.talent.berserker.the_blow_heaven_refused_to_receive"
LEG_SMASHER, HEAVY_SWING, REAPER = "TAL_BERSERKER_LEG_SMASHER", "TAL_BERSERKER_HEAVY_SWING", "TAL_BERSERKER_REAPER_S_MOMENTUM"
BLOODY_COUNTER = "TAL_BERSERKER_BLOODY_COUNTER"
SPLENDOR, JUDGES = "tianxia.talent.beauty.unbearable_splendor", "tianxia.talent.beauty.beauty_that_judges"
PROCESSION, FANG_AND_REIN = "TAL_BEASTMASTERY_TEN_THOUSAND_BEAST_PROCESSION", "TAL_BEASTMASTERY_COURT_OF_FANG_AND_REIN"
ONE_RIDER, GREAT_CHARGE, PACK_ATTACK = "TAL_BEASTMASTERY_ONE_RIDER_ONE_BEAST", "TAL_BEASTMASTERY_GREAT_BEAST_CHARGE", "tianxia.talent.beastmastery.pack_attack"
ALL_BUT_PSYCHIC = {"ACID", "BLUDGEONING", "COLD", "FIRE", "FORCE", "LIGHTNING", "NECROTIC", "PIERCING", "POISON", "RADIANT", "SLASHING", "THUNDER"}


def bundle(sphere, talents, dc=FAILS, actor=ME):
    stats = {**SHEET["ability_scores_and_statistics"], "technique_save_dc": dc}
    sheet = {**SHEET, "equipment": [], "ability_scores_and_statistics": stats,
             "spheres_and_talents": {"sphere_record_ids": [sphere] if sphere else [], "learned_talent_record_ids": list(talents)}}
    return compile_character(sheet, actor_id=actor)


def engine(b, foe_at=(4, 6), ally_at=None, seed="SW-BM"):
    """The caster at (3, 6) on team a and the early Book 1 foe (55 HP) on team b, optionally with an ally; it is the caster's turn."""
    ids = [ME, AN] + ([ALLY] if ally_at else [])
    teams = {ME: "team:a", AN: "team:b", **({ALLY: "team:a"} if ally_at else {})}
    cells = {ME: {"x": 3, "y": 6}, AN: {"x": foe_at[0], "y": foe_at[1]}, **({ALLY: {"x": ally_at[0], "y": ally_at[1]}} if ally_at else {})}
    bundles = (copy.deepcopy(b),) + ((bundle(None, [], actor=ALLY),) if ally_at else ())
    e = Gate4ControllerEngine(ROOT, match_seed=seed, typed_bundles=bundles,
                              roster_setup={"primary_actor_ids": ids, "team_by_actor": teams, "starting_positions": cells})
    e.state.current_slot_index = e.state.initiative_order.index(ME)
    e.state.current_actor_id = ME
    e._system_start_turn()
    return e


def use(e, name, near=None):
    """Use the action called `name` (or 'name at <cell>' nearest `near`), with every attack roll made to hit."""
    picks = [c for c in e.legal_candidates() if c.display_name == name or c.display_name.startswith(name + " at ")]
    assert picks, f"{name} is not offered: " + ", ".join(sorted({c.display_name for c in e.legal_candidates()})[:40])
    if near is not None:
        picks.sort(key=lambda c: 0 if c.destination is None else abs(c.destination.x - near[0]) + abs(c.destination.y - near[1]))
    c = picks[0]
    typed = e.action_catalog[c.source_definition_id].parameters.get("typed")
    if isinstance(typed, dict) and isinstance(typed.get("numbers"), dict):
        typed["numbers"] = {**typed["numbers"], "attack_bonus": 30}
    e.execute_intent(ActionIntent(intent_id=name, decision_id=c.decision_id, candidate_id=c.candidate_id, state_version=c.state_version,
                                  actor_id=ME, target_ids=c.target_ids, destination=c.destination))
    return c


def next_turn(e):
    """End the current turn and let the next creature start theirs; returns whose turn it now is."""
    end = next(c for c in e.legal_candidates() if c.display_name == "End turn")
    e.execute_intent(ActionIntent(intent_id="end", decision_id=end.decision_id, candidate_id=end.candidate_id, state_version=end.state_version,
                                  actor_id=e.state.current_actor_id, target_ids=end.target_ids, destination=end.destination))
    return e.state.current_actor_id


def conditions(actor):
    return sorted((c.condition_id.removeprefix(CONDITION_PREFIX), c.expires_on) for c in actor.conditions.values())


def modifiers(actor):
    return sorted((m.target_field, m.value, m.expires_on) for m in actor.modifiers.values())
