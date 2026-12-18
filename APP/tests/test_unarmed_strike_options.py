"""The generic Unarmed Strike options: Grapple, Shove: Push 5 ft and Shove: Prone.

2024 rules, quoted by the compiler itself (combat/factory_compiler.py ``_unarmed_options``): on the Attack
action a Grapple or Shove *replaces one of your attacks* and resolves on the target's Strength or Dexterity
save of its choice against DC 8 + your Strength modifier + Proficiency Bonus, against a creature at most one
size larger. On a failure it is Grappled, pushed 5 feet, or knocked Prone; on a success nothing happens. The
maneuver makes no attack roll of its own.

The attacks that follow it in that same Attack action are your *remaining attacks*, and they are delivered the
way the rest of your attacks are: with the melee weapon in your hand when you hold one, otherwise as an
Unarmed Strike. The Attack action lets you mix a weapon attack, an Unarmed Strike, a Grapple and a Shove, one
per attack, so those follow-ups keep the template's complete delivery -- its to-hit, its dice, its damage
ability and its mastery -- rather than an unrelated number. Only the save is the option's own.

These tests drive the real table (candidate preview, commit, reload from disk) and pin that delivery, the
number of remaining attacks, the save, the size limit, the three outcomes, and the help text a player reads.
"""
import pytest
from combat.action_text import describe_action
from combat.factory_compiler import compile_character
from combat.gate5_service import CombatService
from combat.tabletop_service import TabletopService
from tests import h1_support
from tests.h1_support import ROOT
from tests.hunt12_support import FOE, ME, candidate, hit_dice, reload, send
from tests.lock2_support import act

# A dao in hand: this fighter is not trained with a martial blade, so the blade's own to-hit is Strength only
# (+4) and deliberately different from the unarmed bonus (+8). Every other number is the default synthetic
# sheet: all abilities +4, PB +4, so a Shove's save DC is 8 + 4 + 4 = 16.
DAO = {"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon.dao"}]}}
STR_MOD, PB, UNARMED, SAVE_DC = 4, 4, 8, 16
DAO_TO_HIT, DAO_DAMAGE = 4, {"count": 1, "sides": 10, "modifier": 4}
# Unarmed damage is fixed at 1 + Strength; its unused dice placeholder carries no bonus.
UNARMED_DAMAGE = {"count": 1, "sides": 2, "modifier": 0}
EXTRA_ATTACK = "tianxia.path.body_refining.feature.extra_attack"
# "Driving Heel" (Iron Fist talent): "when a creature fails the saving throw against your Unarmed Strike's
# Grapple or Shove option ... increase the push distance by 5 feet" -- a talent that changes the Grapple itself.
DRIVING_HEEL = "tianxia.talent.iron_fist.form_talents_apply_1_form_per_unarmed_strike#driving_heel"
# This fighter's ordinary Attack action: three attacks, plus one more from Extra Attack. A Grapple or Shove spends
# exactly one of them, so three are left to deliver.
ORDINARY_ATTACKS = 4
DAO_ATTACK = "Dao (Saber / Broadsword) attack"
OPTIONS = ["Grapple", "Shove: Push 5 ft", "Shove: Prone"]


def _abilities(score, *, dex=None, str_score=None):
    """The synthetic sheet's six abilities. ``dex``/``str_score`` override one of them, so a test can tell this
    character's own Strength modifier from the mount's."""
    overrides = {"DEX": dex, "STR": str_score}
    out = []
    for ability in ("STR", "DEX", "CON", "INT", "WIS", "CHA"):
        value = overrides.get(ability) or score
        out.append({"ability": ability, "score": value, "modifier": (value - 10) // 2})
    return out


def fight(tmp_path, *, mids=(), foe_mids=(), kit=None, dex=None, cl=18, seed="UNARMED-OPT",
          mount=None, str_score=None):
    """A real Factory fight: ME (manual owner) next to FOE, both committed through the table.

    ``mount`` puts ME in the saddle from the first turn, and ``str_score`` sets ME's own Strength, which is what
    lets a test tell the rider's Strength modifier from the mount's."""
    me = h1_support.sheet(list(mids), cl=cl, dc=100, primary="Stamina", score=18, kit=kit)
    me["ability_scores_and_statistics"]["abilities"] = _abilities(18, str_score=str_score)
    foe = h1_support.sheet(list(foe_mids), cl=cl, primary="Stamina", score=18)
    foe["ability_scores_and_statistics"]["abilities"] = _abilities(18, dex=dex)
    foe["ability_scores_and_statistics"]["hit_points"]["maximum"] = 1000
    bundles = [compile_character(me, actor_id=ME, reaction_plan={"ask": True},
                                 summon_plan={"mount": mount} if mount else None),
               compile_character(foe, actor_id=FOE)]
    combat = CombatService(ROOT, tmp_path)
    table = TabletopService(combat, tmp_path)
    mid = combat._finish_factory_match(
        bundles, [ME, FOE], {ME: "team:factory", FOE: "team:opponents"},
        {ME: {"x": 3, "y": 6}, FOE: {"x": 4, "y": 6}},
        combat.factory_arenas(include_retired=True)["battlefield:factory_pillar_arena"], [ME], [FOE],
        control_modes={ME: "MANUAL", FOE: "MANUAL"}, match_seed=seed,
        display_name="Unarmed Strike options regression", maximum_rounds=20)["match_id"]
    while table.state(mid)["menu"]["actor_id"] != ME:
        assert act(table, mid, "end")["status"] == "COMMITTED"
    return combat, table, mid


def action(combat, mid, name):
    engine = combat._load_session(mid).engine
    return engine.action_catalog[next(a for a in engine.state.actors[ME].action_ids
                                      if engine.action_catalog[a].display_name == name)]


def typed(combat, mid, name):
    return action(combat, mid, name).parameters["typed"]


def rolls(engine, source, event_type):
    return [e for e in engine.events if e.source_definition_id == source and e.event_type == event_type]


def remaining(typed_row):
    return next((e for e in typed_row["effects"] if e.get("type") == "attack"), None)


def attacks_in(typed_row):
    """How many attacks an action makes, counted from *its own* attack effects. This is the independent source for
    "the Attack action's count": a maneuver's remaining attacks are read against it, never against the maneuver's
    own compiled effect, which would happily agree with a compiler that emitted one attack too many."""
    return sum(int(e.get("count") or 1) for e in typed_row["effects"] if e.get("type") == "attack")


@pytest.mark.parametrize("name", OPTIONS)
def test_the_attacks_after_a_shove_keep_the_held_weapon_delivery(tmp_path, name):
    """The attacks that follow a Shove/Grapple in the same Attack action are the character's own remaining
    attacks, so they keep that weapon's complete delivery: its to-hit, its dice, its damage ability. They are
    never a weapon's damage rolled at some unrelated bonus (or a bonus taken from a weapon the damage does not
    come from)."""
    combat, _, mid = fight(tmp_path, mids=[EXTRA_ATTACK], kit=DAO)
    row = typed(combat, mid, name)
    attack = remaining(row)
    assert attack is not None, f"{name} has no remaining attacks to deliver"
    assert attack["attack_kind"] == "weapon"
    assert row["numbers"]["attack_bonus"] == DAO_TO_HIT, f"{name} to-hit {row['numbers']['attack_bonus']} is not the dao's {DAO_TO_HIT}"
    assert row["weapon"]["damage"] == DAO_DAMAGE
    assert row["weapon"]["damage_type"] == "SLASHING"
    assert row["weapon"]["ability"] == "STR"
    # The blade's own attack is untouched: this is the option's delivery, not a nerf to the weapon.
    assert typed(combat, mid, "Dao (Saber / Broadsword) attack")["numbers"]["attack_bonus"] == DAO_TO_HIT


@pytest.mark.parametrize("name", OPTIONS)
def test_an_unarmed_character_still_shoves_and_strikes_unarmed(tmp_path, name):
    """With no melee weapon in hand the template is the Unarmed Strike (1 + Strength, Strength + PB), so the
    follow-up attacks are genuinely unarmed -- the fix is not a blanket 'always Strength + PB'."""
    combat, _, mid = fight(tmp_path, mids=[EXTRA_ATTACK])
    row = typed(combat, mid, name)
    attack = remaining(row)
    assert attack["attack_kind"] == "unarmed"
    assert row["numbers"]["attack_bonus"] == UNARMED == PB + STR_MOD
    assert row["weapon"]["damage"] == UNARMED_DAMAGE
    assert row["weapon"]["fixed_damage"] == 1 + STR_MOD


def test_remaining_unarmed_attacks_commit_fixed_strength_damage_and_replay(tmp_path, monkeypatch):
    combat, table, mid = fight(tmp_path, mids=[EXTRA_ATTACK])
    chosen = candidate(combat, mid, lambda c: c.display_name == "Grapple" and tuple(c.target_ids) == (FOE,))
    before = combat._load_session(mid).engine.state.actors[FOE].current_hp
    hit_dice(monkeypatch, save_roll=3)
    assert send(combat, table, mid, chosen)["status"] == "COMMITTED"
    engine = reload(tmp_path, mid)
    committed = rolls(engine, chosen.source_definition_id, "DAMAGE_COMMITTED")
    assert [event.payload["hp_damage"] for event in committed] == [1 + STR_MOD] * (ORDINARY_ATTACKS - 1)
    assert engine.state.actors[FOE].current_hp == before - (1 + STR_MOD) * (ORDINARY_ATTACKS - 1)
    loaded = CombatService(ROOT, tmp_path)._load_session(mid)
    assert loaded.verify()["status"] == loaded.mechanical.replay()["status"] == "PASS"


def test_the_attacks_after_a_shove_are_rolled_exactly_as_many_as_the_attack_action_leaves(tmp_path, monkeypatch):
    """The option replaces one attack, so the shove is committed and the rolls that follow are exactly the
    Attack action's remaining attacks, rolled with the weapon's own to-hit.

    The count is settled *before* anything is committed and never read back out of the maneuver's own compiled
    effect: this fighter's ordinary Attack action makes four attacks, the Shove spends one of them, and the three
    that are left are the three that are rolled. A compiler that emitted a fourth follow-up attack would have
    satisfied an expectation read from its own output, and would fail here instead."""
    combat, table, mid = fight(tmp_path, mids=[EXTRA_ATTACK], kit=DAO)
    ordinary = attacks_in(typed(combat, mid, DAO_ATTACK))
    assert ordinary == ORDINARY_ATTACKS, f"the Attack action makes {ordinary} attacks, not {ORDINARY_ATTACKS}"
    expected = ORDINARY_ATTACKS - 1
    row = typed(combat, mid, "Shove: Prone")
    assert attacks_in(row) == expected, "a Shove spends exactly one of the Attack action's attacks, and delivers the rest"
    assert row["numbers"]["attack_bonus"] == DAO_TO_HIT
    shove = candidate(combat, mid, lambda c: c.display_name == "Shove: Prone" and tuple(c.target_ids) == (FOE,))
    hit_dice(monkeypatch, save_roll=3)
    assert send(combat, table, mid, shove)["status"] == "COMMITTED"
    engine = reload(tmp_path, mid)
    attacked = rolls(engine, shove.source_definition_id, "ATTACK_ROLLED")
    assert len(attacked) == expected, f"expected {expected} remaining attacks, rolled {len(attacked)}"
    assert {e.payload["modifier"] for e in attacked} == {DAO_TO_HIT}
    assert {e.payload["expression"] for e in attacked} == {f"1d20+{DAO_TO_HIT}"}
    # The damage that lands is the dao's own, read back from the same committed action: the to-hit and the
    # damage come from the same weapon (a Strength to-hit on a dao would be the mixed delivery this pins).
    assert {e.payload["expression"] for e in rolls(engine, shove.source_definition_id, "DAMAGE_ROLLED")} == {"1d10+4"}
    assert {e.payload["damage_type"] for e in rolls(engine, shove.source_definition_id, "DAMAGE_COMMITTED")} == {"SLASHING"}


def test_a_shove_makes_no_attack_roll_of_its_own(tmp_path, monkeypatch):
    """A Shove/Grapple resolves on the target's save, so it contributes no attack roll -- only the remaining
    attacks of the same Attack action do."""
    combat, table, mid = fight(tmp_path, kit=DAO)  # one attack: the shove uses all of it
    shove = candidate(combat, mid, lambda c: c.display_name == "Shove: Prone" and tuple(c.target_ids) == (FOE,))
    hit_dice(monkeypatch, save_roll=3)
    assert send(combat, table, mid, shove)["status"] == "COMMITTED"
    engine = reload(tmp_path, mid)
    assert rolls(engine, shove.source_definition_id, "SAVE_ROLLED")
    assert not rolls(engine, shove.source_definition_id, "ATTACK_ROLLED"), "a Shove replaces its attack; it makes none of its own"


@pytest.mark.parametrize("name", OPTIONS)
def test_the_target_saves_against_eight_plus_strength_plus_proficiency(tmp_path, monkeypatch, name):
    """DC 8 + Strength + PB, and the target picks Strength or Dexterity (a failed roll here)."""
    combat, table, mid = fight(tmp_path, kit=DAO)
    chosen = candidate(combat, mid, lambda c: c.display_name == name and tuple(c.target_ids) == (FOE,))
    hit_dice(monkeypatch, save_roll=3)
    assert send(combat, table, mid, chosen)["status"] == "COMMITTED"
    engine = reload(tmp_path, mid)
    saved = rolls(engine, chosen.source_definition_id, "SAVE_ROLLED")
    assert len(saved) == 1
    assert saved[0].payload["dc"] == SAVE_DC == 8 + STR_MOD + PB


def test_the_target_chooses_its_own_better_strength_or_dexterity_save(tmp_path, monkeypatch):
    """The target uses its better of the two ("its choice"); a Dexterity-foiled fighter is saved with Dexterity."""
    combat, table, mid = fight(tmp_path, kit=DAO, dex=20)  # FOE Dex +5 vs Str +4
    shove = candidate(combat, mid, lambda c: c.display_name == "Shove: Prone" and tuple(c.target_ids) == (FOE,))
    hit_dice(monkeypatch, save_roll=3)
    assert send(combat, table, mid, shove)["status"] == "COMMITTED"
    engine = reload(tmp_path, mid)
    saved = rolls(engine, shove.source_definition_id, "SAVE_ROLLED")
    assert saved[0].payload["reason"].endswith(":DEX")
    assert saved[0].actor_id == FOE


@pytest.mark.parametrize("name,condition", [("Shove: Prone", "prone"), ("Grapple", "grappled")])
def test_a_failed_save_prones_or_grapples_the_target(tmp_path, monkeypatch, name, condition):
    combat, table, mid = fight(tmp_path, kit=DAO)
    chosen = candidate(combat, mid, lambda c: c.display_name == name and tuple(c.target_ids) == (FOE,))
    hit_dice(monkeypatch, save_roll=3)
    assert send(combat, table, mid, chosen)["status"] == "COMMITTED"
    engine = reload(tmp_path, mid)
    assert any(c.condition_id == f"condition:typed.{condition}" for c in engine.state.actors[FOE].conditions.values())


def test_a_failed_save_pushes_the_target_five_feet_away(tmp_path, monkeypatch):
    combat, table, mid = fight(tmp_path, kit=DAO)
    shove = candidate(combat, mid, lambda c: c.display_name == "Shove: Push 5 ft" and tuple(c.target_ids) == (FOE,))
    hit_dice(monkeypatch, save_roll=3)
    assert send(combat, table, mid, shove)["status"] == "COMMITTED"
    engine = reload(tmp_path, mid)
    assert engine._distance_actor_to_actor(engine.state.actors[ME], engine.state.actors[FOE]) == 10


def test_a_talent_that_changes_the_grapple_still_applies(tmp_path, monkeypatch):
    """Iron Fist's "Driving Heel" fires when the target fails the Grapple's save and pushes it 5 feet further,
    so a grappled target ends up 10 feet away -- out of the grappler's reach, which drops the hold."""
    combat, table, mid = fight(tmp_path, mids=[DRIVING_HEEL])
    grapple = candidate(combat, mid, lambda c: c.display_name == "Grapple" and tuple(c.target_ids) == (FOE,))
    on_fail = next(e for e in typed(combat, mid, "Grapple")["effects"] if e.get("type") == "save")["on_fail"]
    assert [row["type"] for row in on_fail][:2] == ["condition", "forced_movement"], "the talent's extra push is missing"
    hit_dice(monkeypatch, save_roll=3)
    assert send(combat, table, mid, grapple)["status"] == "COMMITTED"
    engine = reload(tmp_path, mid)
    assert rolls(engine, grapple.source_definition_id, "SAVE_ROLLED")[0].payload["dc"] == SAVE_DC
    applied = [e for e in engine.events if e.event_type == "CONDITION_APPLIED"
               and e.payload.get("condition_id") == "condition:typed.grappled"]
    assert applied, "the failed save did not grapple the target"
    assert engine._distance_actor_to_actor(engine.state.actors[ME], engine.state.actors[FOE]) == 10  # 5 ft, plus the talent's 5
    assert any(e.event_type == "CONDITION_REMOVED" and e.payload.get("condition_id") == "condition:typed.grappled"
               and e.payload.get("reason") == "OUT_OF_REACH" for e in engine.events)


def test_driving_heel_opened_branch_pushes_further_steps_free_and_never_collides(tmp_path, monkeypatch):
    """RETYPE131: Driving Heel's already-Opened branch (+10 feet of push in total, then a free 5-foot step
    toward the creature) is typed data on the compiled Grapple, and no push row carries on_collision --
    the printed "not an Impact Collision" boundary. The non-Opened +5 feet is pinned by
    test_a_talent_that_changes_the_grapple_still_applies; this row pins the branch that test never reaches,
    both as compiled shape and by driving the save through the executor with the target already Opened
    (RETYPE131F1: the review asked for the branch to be exercised, not only walked)."""
    from combat import typed_executor
    from combat.gate2_runtime_models import ConditionInstance

    combat, _, mid = fight(tmp_path, mids=[DRIVING_HEEL])
    grapple = action(combat, mid, "Grapple")
    grapple_typed = grapple.parameters["typed"]
    attempt = next(e for e in grapple_typed["effects"] if e.get("type") == "save")
    on_fail = attempt["on_fail"]

    def walk(node):
        if isinstance(node, dict):
            yield node
            for value in node.values():
                yield from walk(value)
        elif isinstance(node, list):
            for value in node:
                yield from walk(value)

    rows = list(walk(on_fail))
    pushes = [row for row in rows if row.get("type") == "forced_movement"]
    assert sorted(int(row.get("distance_ft") or 0) for row in pushes) == [5, 5], \
        "base +5 feet plus the already-Opened +5 more (10 feet instead) must both compile onto the Grapple"
    assert all("on_collision" not in row for row in pushes), \
        "Driving Heel's push must never create an Impact Collision"
    steps = [row for row in rows if row.get("type") == "movement" and row.get("applies_to") == "self"]
    assert steps and all(int(row.get("distance_ft") or 0) == 5 for row in steps)
    assert all(row.get("no_opportunity_attacks") is True for row in steps), \
        "the follow-up step must not provoke Opportunity Attacks from the pushed creature"

    # Drive the compiled save with FOE already Opened by ME: the branch must push 5 feet further than the
    # non-Opened case (15 feet apart in total, not the 10 feet pinned above) and grant ME a free 5-foot step.
    engine = combat._load_session(mid).engine
    me, foe = engine.state.actors[ME], engine.state.actors[FOE]
    foe.conditions["opened-test"] = ConditionInstance(
        instance_id="opened-test",
        condition_id=typed_executor.mark_condition_id("Opened", ME),
        source_definition_id="test:opened", source_actor_id=ME, target_id=FOE, applied_sequence=1)
    assert typed_executor.bears_mark(foe, ME, "Opened")
    movement_before = me.movement_remaining_ft
    hit_dice(monkeypatch, save_roll=3)
    ctx = typed_executor.Context(engine, me, grapple, None, grapple_typed, [foe], foe, {})
    typed_executor.block_save(ctx, attempt)
    assert engine._distance_actor_to_actor(me, foe) == 15, \
        "an already-Opened target is pushed the talent's base 5 feet plus 5 more (10 feet instead)"
    assert me.movement_remaining_ft == movement_before + 5, \
        "the follow-up step toward the creature must be granted"
    assert me.turn_flags.get("oa_free_ft") == 5, \
        "the granted step must be free of Opportunity Attacks"


def test_a_creature_more_than_one_size_larger_is_never_even_attempted(tmp_path):
    """2024: "at most one size larger than you" -- a bigger target makes no save at all, so it is never moved."""
    from combat import typed_executor
    from combat.gate2_runtime_models import Position

    combat, _, mid = fight(tmp_path, kit=DAO)
    engine = combat._load_session(mid).engine
    me, foe = engine.state.actors[ME], engine.state.actors[FOE]
    shove = action(combat, mid, "Shove: Push 5 ft")
    attempt = next(effect for effect in shove.parameters["typed"]["effects"] if effect["type"] == "save")
    assert attempt["max_size_larger"] == 1
    plain = typed_executor.Context(engine, me, shove, None, shove.parameters["typed"], [foe], foe, {})
    typed_executor.block_save(plain, attempt)
    assert any(e.event_type == "SAVE_ROLLED" for e in engine.events)  # Medium vs Medium: the save happens
    before = foe.position
    engine.actor_footprints[FOE] = engine._footprint(foe).model_copy(update={
        "width_cells": 3, "height_cells": 3,
        "occupied_relative_cells": tuple(Position(x=x, y=y) for x in range(3) for y in range(3))})
    saves = len([e for e in engine.events if e.event_type == "SAVE_ROLLED"])
    huge = typed_executor.Context(engine, me, shove, None, shove.parameters["typed"], [foe], foe, {})
    typed_executor.block_save(huge, attempt)
    assert len([e for e in engine.events if e.event_type == "SAVE_ROLLED"]) == saves  # Huge vs Medium: no attempt
    assert foe.position == before


def test_the_help_text_names_the_delivery_the_character_actually_has(tmp_path):
    """A player who knows only basic D&D reads what the button promises. The follow-ups must not be called
    'unarmed' while the row deals weapon damage, and must not advertise the unarmed bonus on a weapon attack."""
    combat, _, mid = fight(tmp_path, mids=[EXTRA_ATTACK], kit=DAO)
    row = typed(combat, mid, "Shove: Prone")
    count = int(remaining(row)["count"])
    text = describe_action(action(combat, mid, "Shove: Prone").model_dump(mode="json"))
    assert f"Then make {count} remaining attack{'s' if count != 1 else ''} with the weapon in your hand" in text
    assert f"roll 1d20+{DAO_TO_HIT} against the target's Armor Class" in text
    assert "Each hit deals 1d10+4 slashing" in text
    assert "unarmed" not in text.split("Then make")[1], "a dao attack is not an unarmed attack"


def test_the_help_text_calls_the_follow_ups_unarmed_when_no_weapon_is_in_hand(tmp_path):
    """The same sentence, read the way an unarmed fighter actually receives it."""
    combat, _, mid = fight(tmp_path, mids=[EXTRA_ATTACK])
    row = typed(combat, mid, "Grapple")
    count = int(remaining(row)["count"])
    text = describe_action(action(combat, mid, "Grapple").model_dump(mode="json"))
    assert f"Then make {count} remaining unarmed attack{'s' if count != 1 else ''}" in text
    assert f"roll 1d20+{UNARMED} against the target's Armor Class" in text
    assert "Strength or Dexterity save, DC 16" in text
