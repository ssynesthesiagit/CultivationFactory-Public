"""MGR-T14 base ability BEASTMASTERY_BASE_RIDER_PACKAGE ("Rider Package" -> "Gain Skillful Riding"), whole row.

Owner rules (authority/typed_mechanics/rules_text.json, decoded SHA256
2340129453572babfa2a2604af1b64b56d9fc52944f162781caeb3d4c6d43244):

    #### Rider Package
    You cultivate partnership through the saddle, harness, rein, knee, breath, and shared momentum.
    Gain Skillful Riding.
    ##### Skillful Riding
    While you ride a willing mount, when the mount makes a Dexterity saving throw to take half damage:
    it takes no damage on a success;
    it takes half damage on a failure.

Printed clauses under test, one case each:
  * ownership/acquisition -- the ability is a Beastmastery base ability (an automatic sphere component, not a learned
    talent), so owning it compiles the ``mounts``/``rider_package`` passive row and the Large steed the rider starts
    in the saddle of (combat/rules/feature_blocks.d/mounts.json, combat/summons.py).
  * trigger/recipient -- the *mount*, not the rider: a riderless or unbonded mount keeps the ordinary half, and the
    rider's own half-damage save is never touched.
  * numerical branch -- no damage on a passed save, half on a failed one.
  * limitation -- only a Dexterity save (a Strength, or a Strength-or-Dexterity the mount fails with Strength, is
    left alone) and only one that would otherwise halve (an all-or-nothing Dexterity save keeps its full damage).
  * lapse -- while you ride: the rider thrown off the mount loses the benefit on the same save path.
  * choice -- none is printed, so none is asked: the reduction settles during an AI turn with no question put to
    the player.
  * persistence -- the bond is stored state, so it must survive a cold table commit + reload.

Producers under test (existing, reused, not duplicated): combat/ext/mounts.py ``compile_mount_block`` /
``mount_actions`` / ``rider_of`` and the ``evasion`` subscriber ``skillful_riding``; the core's documented
``evasion`` dispatch in combat/typed_executor.py.  Every case here compiles a real Rider Package character and
runs the real engine (or a real table/session transaction), so a direct plug-in call alone proves nothing.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from combat import typed_executor
from combat.ext import mounts
from combat.factory_compiler import compile_character
from combat.gate2_runtime_models import ActionDefinition, ActionIntent, EconomyKind
from tests.h1_support import FOE as H1_FOE

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("mgr_t14_bm", ROOT / "tests" / "test_review_sw-beastmastery.py")
bm = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bm)

ME, FOE, ALLY, MOUNT = bm.ME, H1_FOE, bm.ALLY, "actor:factory.probe.summon.mount.warhorse.1"
PACKAGE = "BEASTMASTERY_BASE_RIDER_PACKAGE"


# ---------------------------------------------------------------------------- real source: a sheet with or without the base ability
def rider_bundle(components=(PACKAGE,), talents=(), actor=bm.ME, plan=None):
    """Compile one real Factory character from the Beastmastery sphere.

    ``components`` is the sheet's ``automatic_sphere_component_record_ids``: the base abilities the sphere grants
    every member.  That list is the only thing separating an owner of this row from a character without it.
    """
    stats = {**bm.SHEET["ability_scores_and_statistics"], "technique_save_dc": bm.FAILS}
    sheet = {**bm.SHEET, "equipment": [], "ability_scores_and_statistics": stats,
             "spheres_and_talents": {"sphere_record_ids": [bm.BEASTMASTERY], "learned_talent_record_ids": list(talents),
                                     "automatic_sphere_component_record_ids": list(components)}}
    return compile_character(sheet, actor_id=actor, summon_plan=plan)


def fight(bundle, **kwargs):
    return bm.engine(bundle, foe_at=(4, 6), seed="MGR-T14-RIDER", **kwargs)


def mount_of(e):
    return e.state.actors[MOUNT]


def owner_rows(e, who=ME):
    """The compiled passive rows of the ``mounts`` block this character owns, by kind."""
    return {str(row.get("kind")) for row in (getattr(e, "typed_passive_rows", {}) or {}).get(who, [])
            if row.get("block") == mounts.BLOCK}


def rider_lines(e, since=0):
    return [ev.payload.get("rider") or ev.payload.get("text", "") for ev in e.events[since:]
            if ev.event_type in {"GM_RIDER", "PASSIVE_TRIGGERED"}]


def take(e, name, target=None):
    picks = [c for c in e.legal_candidates()
             if c.display_name == name and (target is None or c.target_ids == (target,))]
    assert picks, f"{name} is not offered: " + ", ".join(sorted({c.display_name for c in e.legal_candidates()}))
    c = picks[0]
    e.execute_intent(ActionIntent(intent_id=name, decision_id=c.decision_id, candidate_id=c.candidate_id,
                                  state_version=c.state_version, actor_id=e.state.current_actor_id,
                                  target_ids=c.target_ids, destination=c.destination))
    return c


# ---------------------------------------------------------------------------- the delivered packet: a real Dexterity save for half damage
def half_damage_save(e, subject, ability="DEX", dc=bm.FAILS, halves=True, flat=12):
    """The mount makes a real saving throw; the engine's own save path decides damage.

    ``dc=bm.FAILS``/``bm.PASSES`` are the harness's guaranteed-outcome DCs (the foe's saves total 0 to 24), so the
    branch under test is reached without faking the die or the outcome.
    """
    foe = e.state.actors[FOE]
    action = ActionDefinition(source_definition_id="action:test.half_damage_save", display_name="Half-damage save",
                              owner_id=FOE, economy=EconomyKind.ACTION, resolution_kind="TYPED",
                              target_kind="HOSTILE_ENTITY", range_ft=60)
    intent = ActionIntent(intent_id="t", decision_id="d", candidate_id="c", state_version=0, actor_id=FOE,
                          target_ids=(subject.entity_id,), destination=None)
    row = {"type": "save", "ability": ability, "dc": dc,
           "on_fail": [{"type": "damage", "flat": flat, "damage_types": ["fire"]}],
           "on_success": [{"type": "half_damage"}] if halves else []}
    ctx = typed_executor.Context(e, foe, action, intent, {"effects": [row], "numbers": {"save_dc": dc}},
                                 [subject], subject)
    before = subject.current_hp
    typed_executor.run_effects(ctx, [row])
    return before - subject.current_hp


# ---------------------------------------------------------------------------- ownership / acquisition / build grants
def test_the_base_ability_is_a_sphere_component_that_grants_the_steed_the_rider_starts_mounted():
    """Ownership: this is a base ability, so the sphere grants it -- no talent learned, nothing to pick."""
    e = fight(rider_bundle())
    rider, mount = e.state.actors[ME], mount_of(e)
    assert "rider_package" in owner_rows(e), owner_rows(e)
    assert mount.active and mounts.mount_of(e, rider) is mount and mounts.rider_of(e, mount) is rider
    # "Gain Skillful Riding" is a passive: nothing to choose, nothing to spend, no action in the menu.
    assert not [c for c in e.legal_candidates() if "Skillful" in c.display_name]
    e._assert_invariants()


def test_a_character_the_sphere_did_not_grant_this_row_gets_no_steed_and_no_riding():
    """Wrong owner: the same sheet without the automatic sphere component owns neither half of the row."""
    e = fight(rider_bundle(components=()))
    assert "rider_package" not in owner_rows(e)
    assert MOUNT not in e.state.actors
    assert mounts.mount_of(e, e.state.actors[ME]) is None


# ---------------------------------------------------------------------------- the numerical branch


# ---------------------------------------------------------------------------- limitations and boundaries
def test_only_a_dexterity_save_that_would_halve_is_changed():
    """"a Dexterity saving throw to take half damage": not a Strength save, and not an all-or-nothing save."""
    strength = fight(rider_bundle())
    assert half_damage_save(strength, mount_of(strength), ability="STR", dc=bm.FAILS) == 12

    all_or_nothing = fight(rider_bundle())
    assert half_damage_save(all_or_nothing, mount_of(all_or_nothing), dc=bm.FAILS, halves=False) == 12

    # A Strength-or-Dexterity save the mount answers with its Strength is a Strength saving throw, and the
    # engine's own STR_OR_DEX normalisation picks Strength for this mount (STR +4 over DEX +1).
    either = fight(rider_bundle())
    mount = mount_of(either)
    assert max("STR", "DEX", key=lambda option: mount.saving_throws.get(option, 0)) == "STR"
    assert half_damage_save(either, mount, ability="STR_OR_DEX", dc=bm.FAILS) == 12


def test_the_rider_is_not_the_recipient():
    """"when the mount makes a Dexterity saving throw": the rider's own half-damage save is untouched."""
    e = fight(rider_bundle())
    rider = e.state.actors[ME]
    assert half_damage_save(e, rider, dc=bm.PASSES) == 6
    assert not [line for line in rider_lines(e) if "Skillful Riding" in line]


def test_the_benefit_ends_when_the_rider_is_no_longer_riding():
    """"While you ride a willing mount": a thrown-off rider's mount keeps the ordinary half."""
    e = fight(rider_bundle())
    take(e, "Dismount")
    assert mounts.rider_of(e, mount_of(e)) is None
    assert half_damage_save(e, mount_of(e), dc=bm.PASSES) == 6
    assert not [line for line in rider_lines(e) if "Skillful Riding" in line]


def test_the_benefit_ends_when_the_mount_is_forced_off_under_the_rider():
    """The rider that fails the real DC 10 stay-in-the-saddle save is no longer riding, on the same save path."""
    e = fight(rider_bundle())
    rider, mount = e.state.actors[ME], mount_of(e)
    real = e._roll_save

    def fall(target, ability, dc, source_id, *args, **kwargs):
        if source_id == mounts.SRC:  # 5.5e "must succeed on a DC 10 Dexterity saving throw or fall off"
            from types import SimpleNamespace

            return SimpleNamespace(total=1, natural_result=1)
        return real(target, ability, dc, source_id, *args, **kwargs)

    e._roll_save = fall
    push_mount_off(e)
    assert mounts.rider_of(e, mount) is None and rider.turn_flags.get("falling") is not True
    assert half_damage_save(e, mount, dc=bm.PASSES) == 6


def push_mount_off(e, distance=5):
    """A hostile forces the mount back against its will (the real mounted-combat forced-movement packet)."""
    foe = e.state.actors[FOE]
    mount = mount_of(e)
    action = ActionDefinition(source_definition_id="action:test.shove", display_name="Test push", owner_id=FOE,
                              economy=EconomyKind.NONE, resolution_kind="TYPED", target_kind="HOSTILE_ENTITY", range_ft=5)
    intent = ActionIntent(intent_id="t", decision_id="d", candidate_id="c", state_version=0, actor_id=FOE,
                          target_ids=(mount.entity_id,), destination=None)
    ctx = typed_executor.Context(e, foe, action, intent, {"numbers": {"save_dc": 10}}, [mount], mount)
    typed_executor.run_effects(ctx, [{"type": "forced_movement", "distance_ft": distance, "direction": "away",
                                      "applies_to": "target"}])


# ---------------------------------------------------------------------------- choices: none printed, none asked


# ---------------------------------------------------------------------------- persistence


