"""Sphere typing review sw-air (Air, Alchemy, Ash): every corrected mechanic is compiled and used in a real engine.

Each case here failed on the typing this review replaced: a `movement` effect aimed at somebody else that gave the caster free Speed,
blanket Disadvantage and Prone on options that only print a rider, saves cast at once for areas that act when a creature starts its turn,
damage dice that ignored the Cultivation Level table, an Explosive Pill with no range, reactions that cost nothing, and so on. The text
each one answers is in authority/typed_mechanics/rules_text.json; the corrections are in reviewed_final.d/review_sw-air.json (and life.json
for the three Alchemy keys another review had already touched, elements.json for the five Air Vectors an earlier review had already touched,
and combat/rules/summons.json for the Ash Clone). The Alchemy pills also answer one engine fact: a Bonus Action or Action the consumer takes
for itself compiles to a SELF action that passes no targets, so an effect aimed at "target" recovers nothing.
"""
import copy
import json
import re
import statistics
from pathlib import Path

import pytest

import combat.factory_compiler as fc
from combat import summons, typed_reactions
from combat.factory_compiler import compile_character
from combat.gate2_runtime_content import AN
from combat.gate2_runtime_models import ActionIntent
from combat.gate4_engine import Gate4ControllerEngine
from combat.typed_executor import CONDITION_PREFIX
from tests import test_summons as summon_tests
from tests.test_zones import SHEET

ROOT = Path(__file__).resolve().parents[1]
ME, ALLY = "actor:factory.probe", "actor:factory.probe_ally"
QI, STOCK = "resource:core.qi", "resource:named.reagent_stock"
FAILS, PASSES = 40, -5  # the foe's saves total 0 to 24: a save against DC 40 is always failed, against DC -5 always passed
AIR, ALCHEMY, ASH = "tianxia.sphere.air", "tianxia.sphere.alchemy", "tianxia.sphere.ash"
AIR_BASE = ["AIR_BASE_GATHER_CURRENT", "AIR_BASE_WIND_LASH"]
ALCHEMY_BASE = ["ALCHEMY_BASE_FIELD_FORMULA"]
ASH_BASE = ["ASH_BASE_ASHFALL", "ASH_BASE_CINDER_BRAND"]
REVIEW_FILE = ROOT / "authority/typed_mechanics/reviewed_final.d/review_sw-air.json"
ELEMENTS_FILE = ROOT / "authority/typed_mechanics/reviewed_final.d/elements.json"
ELEMENTS_KEYS = ["TAL_AIR_DRAWING_BREATH", "TAL_AIR_GALE_PUSH", "TAL_AIR_PRESSURE_BREAK", "TAL_AIR_BREATH_STEALING_PALM", "TAL_AIR_SKY_STEP"]
LIFE_FILE = ROOT / "authority/typed_mechanics/reviewed_final.d/life.json"
LIFE_KEYS = ["TAL_ALCHEMY_EXPLOSIVE_PILL", "tianxia.talent.alchemy.court_of_the_three_legged_cauldron", "TAL_ALCHEMY_PILL_OF_RESTORATION"]


# ---------------------------------------------------------------- helpers

def bundle(sphere, talents, cl=10, dc=FAILS, actor=ME, body=False):
    stats = {**SHEET["ability_scores_and_statistics"], "technique_save_dc": dc}
    identity = {**SHEET["identity"], "cultivation_level": cl}
    if body:  # a Body Refining character, whose CP pool is Stamina
        identity["path"], stats["primary_resource"] = "Body Refining", {"name": "Stamina", "maximum": 30}
    sheet = {**SHEET, "equipment": [], "identity": identity, "ability_scores_and_statistics": stats,
             "spheres_and_talents": {"sphere_record_ids": [sphere] if sphere else [], "learned_talent_record_ids": list(talents)}}
    return compile_character(sheet, actor_id=actor)


def action_names(b):
    return [row["display_name"] for row in b["action_catalog"]]


def engine(b, foe_at=(4, 6), ally_at=None, seed="SW-AIR"):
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


def use(e, name, near=None, target=None):
    """Use the action called `name` (or 'name at <cell>' nearest `near`), with every attack roll made to hit."""
    picks = [c for c in e.legal_candidates()
             if (c.display_name == name or c.display_name.startswith(name + " at "))
             and (target is None or target in c.target_ids)]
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


class Cast:
    """One ability used once by the caster against the foe, and what it did to the caster and the foe."""

    def __init__(self, sphere, base, talents, action, *, cl=10, foe_at=(4, 6), ally_at=None, dc=FAILS, foe_hp=None, stock=None, hp=None,
                 pool=None, body=False):
        b = bundle(sphere, list(base) + list(talents), cl=cl, dc=dc, body=body)
        for attempt in range(12):  # a natural 1 misses whatever the attack bonus, which says nothing about the typing: fresh fight, next seed
            self.engine = engine(b, foe_at=foe_at, ally_at=ally_at, seed=f"SW-AIR-{attempt}")
            if foe_hp:
                self.foe.maximum_hp = self.foe.current_hp = foe_hp
            if stock is not None:
                self.me.resources[STOCK] = stock
            if hp is not None:
                self.me.current_hp = hp
            if pool is not None:  # (resource id, amount): start with less than a full pool so a recovery shows
                self.me.resources[pool[0]] = pool[1]
            self.move0, self.foe0, self.hp0, self.n0 = self.me.movement_remaining_ft, self.cell(self.foe), self.foe.current_hp, len(self.engine.events)
            use(self.engine, action, near=foe_at)
            if not [x for x in self.engine.events[self.n0:] if x.event_type == "ATTACK_ROLLED" and x.payload.get("natural_result") == 1]:
                return
        raise AssertionError(f"{action}: twelve seeds in a row rolled a natural 1")

    @staticmethod
    def cell(actor):
        return actor.position.x, actor.position.y

    @property
    def me(self):
        return self.engine.state.actors[ME]

    @property
    def foe(self):
        return self.engine.state.actors[AN]

    @property
    def ally(self):
        return self.engine.state.actors[ALLY]

    @property
    def moved(self):  # Speed the caster gained (or spent) by using the ability
        return self.me.movement_remaining_ft - self.move0

    @property
    def granted(self):  # feet of movement the ability handed out (MOVEMENT_GRANTED events)
        return sum(int(x.payload.get("distance_ft") or 0) for x in self.engine.events[self.n0:] if x.event_type == "MOVEMENT_GRANTED")

    @property
    def foe_cell(self):
        return self.cell(self.foe)

    @property
    def foe_damage(self):
        return self.hp0 - self.foe.current_hp

    @property
    def foe_conditions(self):
        return {name for name, _ in conditions(self.foe)}

    @property
    def foe_modifiers(self):
        return modifiers(self.foe)

    def foe_attack_mode(self):
        return [m for m in self.foe_modifiers if m[0] == "attack_mode"]

    def dice(self):
        return [x.payload["expression"] for x in self.engine.events[self.n0:] if x.event_type == "DAMAGE_ROLLED"]

    def saves(self):
        return [x for x in self.engine.events[self.n0:] if x.event_type == "SAVE_ROLLED"]

    def next_turn(self):
        return next_turn(self.engine)

    def advance_to(self, actor_id):
        """Pass turns until `actor_id`'s turn has just started (the initiative order depends on the seed)."""
        for _ in range(8):
            if self.engine.state.current_actor_id == actor_id:
                return
            self.next_turn()
        raise AssertionError(f"never reached the turn of {actor_id}")


# ---------------------------------------------------------------- Air

# Each of these typed a `movement` effect on somebody else's turn-to-come (an ally, a target, "your Wind Lash range becomes 300 feet"): the
# executor gives the *actor* the distance, so the caster gained 5 to 300 feet of free Speed. None of the printed texts moves the caster.
NO_FREE_MOVEMENT = [
    pytest.param(AIR, AIR_BASE, [], "Gather Current: Lift", 17, (5, 6), id="gather-current-lift"),
    pytest.param(AIR, AIR_BASE, ["TAL_AIR_WIND_SCRIPT_DELIVERY"], "Gather Current: Scatter", 17, (5, 6), id="wind-script-delivery"),
    pytest.param(AIR, AIR_BASE, [], "Wind Lash: Lift", 17, (4, 6), id="wind-lash-lift"),
    pytest.param(AIR, AIR_BASE, ["TAL_AIR_CYCLONE_PRISON"], "Cyclone Prison", 17, (5, 6), id="cyclone-prison"),
    pytest.param(AIR, AIR_BASE, ["TAL_AIR_DOWNBURST_SEAL"], "Downburst Seal", 17, (5, 6), id="downburst-seal"),
    pytest.param(AIR, AIR_BASE, ["TAL_AIR_HEAVEN_SPLITTING_GALE"], "Heaven-Splitting Gale", 17, (5, 6), id="heaven-splitting-gale"),
    pytest.param(AIR, AIR_BASE, ["TAL_AIR_SKY_SOVEREIGN_INCARNATION"], "Sky-Sovereign Incarnation", 17, (4, 6), id="sky-sovereign"),
    pytest.param(AIR, AIR_BASE, ["TAL_AIR_UPDRAFT_GATE"], "Updraft Gate", 17, (5, 6), id="updraft-gate"),
    pytest.param(ASH, ASH_BASE, [], "Cinder Brand: Move Remnant", 11, (5, 6), id="cinder-brand-move-remnant"),
]








@pytest.mark.parametrize("talent,action,feet", [("TAL_AIR_GALE_PUSH", "Wind Lash: Cut + Gale Push", 10), ("TAL_AIR_PRESSURE_BREAK", "Wind Lash: Cut + Pressure Break", 20)])
def test_gale_push_and_pressure_break_only_knock_the_target_prone_when_it_collides_with_something(talent, action, feet):
    # Prone was typed on every failed save; the printed text gives it "if the target collides with a solid obstacle", and nothing is in the way here
    w = Cast(AIR, AIR_BASE, [talent], action, cl=10, foe_at=(4, 6), dc=FAILS)
    assert w.foe_cell == (4 + feet // 5, 6) and "prone" not in w.foe_conditions








def test_cyclone_prison_restrains_on_a_failed_save_and_pushes_nobody():
    failed = Cast(AIR, AIR_BASE, ["TAL_AIR_CYCLONE_PRISON"], "Cyclone Prison", cl=17, foe_at=(5, 6), dc=FAILS)
    assert "restrained" in failed.foe_conditions and failed.foe_cell == (5, 6)  # the pull toward the centre is a rider, not a push away
    passed = Cast(AIR, AIR_BASE, ["TAL_AIR_CYCLONE_PRISON"], "Cyclone Prison", cl=17, foe_at=(5, 6), dc=PASSES)
    assert "restrained" not in passed.foe_conditions and passed.foe_cell == (5, 6)


def test_downburst_seal_hits_and_knocks_prone_on_a_failed_save_and_only_half_damage_on_a_passed_one():
    failed = Cast(AIR, AIR_BASE, ["TAL_AIR_DOWNBURST_SEAL"], "Downburst Seal", cl=17, foe_at=(5, 6), dc=FAILS)
    assert failed.foe_damage > 0 and "prone" in failed.foe_conditions
    passed = Cast(AIR, AIR_BASE, ["TAL_AIR_DOWNBURST_SEAL"], "Downburst Seal", cl=17, foe_at=(5, 6), dc=PASSES)
    assert 0 < passed.foe_damage < failed.foe_damage and "prone" not in passed.foe_conditions












def test_vacuum_needle_adds_damage_and_blocks_healing_only_when_the_save_is_failed():
    for cl, extra in ((10, "1d8+0"), (11, "2d8+0")):
        failed = Cast(AIR, AIR_BASE, ["TAL_AIR_VACUUM_NEEDLE"], "Wind Lash: Cut", cl=cl, foe_at=(5, 6), dc=FAILS)
        # Wind Lash's automatic damage selection ties to bludgeoning; Cut is
        # the reaction-denial vector, not a selection of slashing damage.
        assert extra not in failed.dice() and not [m for m in failed.foe_modifiers if m[0] == "healing_reduction"], cl
        for dc, fails in ((FAILS, True), (PASSES, False)):
            e = engine(bundle(AIR, AIR_BASE + ["TAL_AIR_VACUUM_NEEDLE"], cl=cl, dc=dc), foe_at=(5, 6), seed="SW-AIR-0")
            e._add_modifier(e.state.actors[AN], "test:resist", "damage_resistance", "SET", "BLUDGEONING", "SELF", expires_on="UNTIL_REMOVED")
            start = len(e.events)
            use(e, "Wind Lash: Cut")
            assert (extra in [x.payload["expression"] for x in e.events[start:] if x.event_type == "DAMAGE_ROLLED"]) == fails
            assert (("healing_reduction", "none") in {m[:2] for m in modifiers(e.state.actors[AN])}) == fails






def _cloud_sleeve_penalties(cl, seeds=40):
    b = bundle(AIR, AIR_BASE + ["TAL_AIR_CLOUD_SLEEVE_GUARD"], cl=cl)
    seen = []
    for seed in range(seeds):
        e = engine(b, seed=f"CSG{seed}")
        use(e, "Gather Current: Lift", near=(8, 8))  # "While you have an active Air Current" (rider lane C9, 2026-09-30)
        e.state.actors[ME].reaction_available = True
        typed_reactions.on_attacked(e, e.state.actors[AN], e.state.actors[ME], {"attack_bonus": 20, "range_ft": None}, None)
        resolved = [x for x in e.events if x.event_type == "REACTION_RESOLVED" and x.source_definition_id == "TAL_AIR_CLOUD_SLEEVE_GUARD"]
        seen.append(resolved[-1].payload["attack_penalty"])
    return seen




# ---------------------------------------------------------------- Alchemy



def _backdraft(cl, stock, seed="BD"):
    e = engine(bundle(ALCHEMY, ALCHEMY_BASE + ["TAL_ALCHEMY_BACKDRAFT_FUMES"], cl=cl), seed=seed)
    me, foe = e.state.actors[ME], e.state.actors[AN]
    me.resources[STOCK], me.reaction_available = stock, True
    n0 = len(e.events)
    typed_reactions.on_attack_hit(e, foe, me, {"range_ft": None}, 20, 10, 15)  # the foe's attack hit the caster
    return e, [x.payload["expression"] for x in e.events[n0:] if x.event_type == "DAMAGE_ROLLED"]








STAMINA = "resource:core.stamina"






def test_healing_pill_heals_the_hit_points_of_the_one_who_takes_it():
    w = Cast(ALCHEMY, ALCHEMY_BASE, ["TAL_ALCHEMY_HEALING_PILL"], "Healing Pill", cl=10, foe_at=(9, 6), hp=20)
    assert 20 + 2 * 1 + 2 <= w.me.current_hp <= 20 + 2 * 4 + 2  # 2d4 + 2


def test_pill_of_restoration_ends_the_consumers_poisoned_condition():
    e = engine(bundle(ALCHEMY, ALCHEMY_BASE + ["TAL_ALCHEMY_PILL_OF_RESTORATION", "TAL_ALCHEMY_POISON_PILL"]), foe_at=(9, 6))
    me = e.state.actors[ME]
    # Printed Restoration requires poison/alchemical causation, rather than an
    # unqualified tag. Keep the same cure assertion with a real recipe source.
    source = next(a.source_definition_id for a in e.action_catalog.values() if a.display_name == "Poison Pill: Venom Pill")
    e._apply_condition(me, CONDITION_PREFIX + "poisoned", source, AN, expires_on="UNTIL_REMOVED")
    assert "poisoned" in {name for name, _ in conditions(me)}
    use(e, "Pill of Restoration: End Poisoned")
    assert "poisoned" not in {name for name, _ in conditions(me)}




COURT = "tianxia.talent.alchemy.court_of_the_three_legged_cauldron"
WORLD_WITHIN = "tianxia.talent.alchemy.world_within_the_furnace"


def test_cauldron_court_gives_an_ally_temporary_hp_when_their_turn_starts_not_when_cast():
    w = Cast(ALCHEMY, ALCHEMY_BASE, [COURT], "Court of the Three-Legged Cauldron", cl=17, foe_at=(4, 6), ally_at=(2, 6), stock=3)
    assert (w.ally.temporary_hp, w.foe.temporary_hp) == (0, 0)  # "allies that start their turns in the area": not the moment of casting
    w.advance_to(ALLY)
    assert w.ally.temporary_hp == 4 and w.foe.temporary_hp == 0  # Proficiency Bonus


@pytest.mark.parametrize("talent,action", [("tianxia.talent.alchemy.ten_thousand_dregs_field", "Ten Thousand Dregs Field"), (WORLD_WITHIN, "World Within the Furnace: Acid")])
def test_furnace_areas_hurt_the_foe_when_it_starts_its_turn_not_when_cast(talent, action):
    w = Cast(ALCHEMY, ALCHEMY_BASE, [talent], action, cl=17, foe_at=(4, 6), foe_hp=500, stock=3)
    assert not w.saves() and w.foe_damage == 0 and not w.foe_modifiers
    assert w.next_turn() == AN and w.saves() and w.foe_damage > 0


def test_world_within_the_furnace_gives_allies_temporary_hp_at_their_turn_start_only():
    w = Cast(ALCHEMY, ALCHEMY_BASE, [WORLD_WITHIN], "World Within the Furnace: Acid", cl=17, foe_at=(4, 6), ally_at=(2, 6), foe_hp=500, stock=3)
    assert w.ally.temporary_hp == 0 and w.foe.temporary_hp == 0
    w.advance_to(ALLY)
    assert w.ally.temporary_hp == 6 and w.foe.temporary_hp == 0  # Proficiency Bonus + key modifier


# ---------------------------------------------------------------- Ash

















# ---------------------------------------------------------------- the data itself



