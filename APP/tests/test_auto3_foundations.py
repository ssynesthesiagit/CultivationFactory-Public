"""Foundation automation lane AUTO3: the printed Path/Foundation features that reached the most fielded fighters.

Scope: Foundation features (Path, Subpath, Tradition and Foundation features -- the typed mechanics with no Aspect,
the "?" row of docs/plans/TYPED_MECHANICS_COVERAGE_R1.md).

Choice tests execute compiled actions in the engine. Scaling, resistance, damage-soak
and potency tests inspect compiled fields only; service persistence is covered separately
in test_sph_foundations_r1.py.
"""

from __future__ import annotations

from tests.h1_support import FOE, ME, duel, give, script

TEMPERED = "tianxia.path.body_refining.feature.tempered_response"

#: the printed Discipline -> saving throw, in the owner's own words, for both printed Defensive Disciplines.
TEMPERED_FRAMES = [("Rooted Frame", "STR"), ("Flowing Frame", "DEX"), ("Enduring Frame", "CON")]
CULTIVATED_FRAMES = [("Reflexive Circulation", "DEX"), ("Calculated Circulation", "INT"),
                     ("Imperious Circulation", "CHA")]


def _table(feature: str, *, primary="Stamina"):
    """Build an AUTO3 duel with ME owning ``feature`` and its resource pool filled; the caller reads ME's compiled
    reaction rows from the returned engine."""
    engine = duel([feature], primary=primary, cl=10, seed="AUTO3")
    give(engine, ME, **{("stamina" if primary == "Stamina" else "qi"): 10})
    return engine


def _saves(events):
    return [event.payload for event in events if event.event_type == "SAVE_ROLLED"]


def test_a_body_refiner_keeps_every_printed_defensive_discipline_on_their_row():
    """feature_blocks.json narrowed a choose_one save_rescue row to the weakest listed save at compile time, which
    decided the fighter's own printed choice for them. Every printed option now stays on the row."""
    engine = _table(TEMPERED)
    row = next(row for row in engine.typed_reaction_rows[ME] if row.get("feature_id") == TEMPERED)
    assert row["block"] == "save_rescue" and row["choose_one"] is True
    assert sorted(row["choices"]) == sorted(code for _name, code in TEMPERED_FRAMES)


BODY_TEMPERING, EXTRA_ATTACK, STAMINA_GUARD = (
    "tianxia.path.body_refining.feature.body_tempering",
    "tianxia.path.body_refining.feature.extra_attack",
    "tianxia.path.body_refining.feature.stamina_guard",
)
POTENCY = "tianxia.path.qi_cultivation.feature.qi_technique_potency"


def _mechanic(feature: str) -> dict:
    from combat.typed_numbers import authority_mechanics

    return authority_mechanics()[feature]


def test_extra_attack_scales_by_cultivation_level_as_printed():
    """"This increases to three attacks at CL11 and four attacks at CL17" is the block's own numbers_by_cl."""
    from tests.h1_support import bundle

    counts = {}
    for cl in (5, 11, 17):
        compiled = bundle([EXTRA_ATTACK], actor_id=ME, cl=cl)
        counts[cl] = next(row["attacks"] for row in compiled["typed_passives"] if row.get("block") == "extra_attack")
    assert counts == {5: 2, 11: 3, 17: 4}


def test_stamina_guard_reduces_by_a_ten_sided_die_for_each_point_up_to_the_proficiency_bonus():
    """"spend up to your Proficiency Bonus in Stamina ... Reduce the triggering damage by 1d10 per Stamina spent"."""
    from tests.h1_support import bundle

    compiled = bundle([STAMINA_GUARD], actor_id=ME, cl=10)
    row = next(row for row in compiled["typed_reactions"] if row.get("feature_id") == STAMINA_GUARD)
    assert row["block"] == "damage_soak"
    assert row["max_spend"] == 4 and row["die"] == 10  # the printed Proficiency Bonus and 1d10
    assert row["resource_id"] == "resource:core.stamina"
    # ENGPUSH410: the sealed typed record carries the printed Reaction trigger and the
    # variable Stamina cost (minimum 1, up to Proficiency Bonus, 1d10 per point) itself.
    record = _mechanic(STAMINA_GUARD)
    assert record["activation"]["economy"] == "reaction"
    assert record["activation"]["trigger"] == "Damage is first applied to you."
    part = record["cost"][0][0]
    assert part["resource"] == "stamina" and part["amount"] == 1
    assert part["amount_max_formula"] == "pb" and part["per_unit"] == {"count": 1, "sides": 10}


def test_body_tempering_in_play_halves_mundane_slashing_but_not_cultivation_slashing():
    """ENGPUSH16: Body Tempering does not resist cultivation-powered damage.

    The compiled-flag check above cannot show the flag reaching a fight, and the
    synthetic passive row in test_typed_executor's parry test cannot show the real
    feature_blocks row surviving compilation into an engine. Here ME owns the real
    feature, so typed_passive_rows comes from the shipped bundle: the same 10
    slashing damage is halved from a mundane weapon packet and taken in full from
    a cultivation technique packet (no mundane flag), as printed.
    """
    from types import SimpleNamespace

    from combat import typed_reactions

    engine = duel([BODY_TEMPERING], primary="Stamina", cl=10, seed="ENGPUSH16")
    me = engine.state.actors[ME]
    foe = engine.state.actors[FOE]
    engine.action_catalog["src.blade"] = SimpleNamespace(parameters={"typed": {
        "effects": [{"type": "attack", "attack_kind": "weapon"}], "range_ft": None, "mundane": True}})
    engine.action_catalog["src.palm"] = SimpleNamespace(parameters={"typed": {
        "effects": [{"type": "save"}]}})
    assert typed_reactions._defenses(engine, me, "SLASHING", "src.blade", None)["resist"]
    assert not typed_reactions._defenses(engine, me, "SLASHING", "src.palm", None)["resist"]
    assert not typed_reactions._defenses(engine, me, "FIRE", "src.blade", None)["resist"]

    hp = me.current_hp
    engine._commit_damage(me, 10, "SLASHING", "src.blade", foe.entity_id, None, reaction_depth=0)
    assert hp - me.current_hp == 5
    hp = me.current_hp
    engine._commit_damage(me, 10, "SLASHING", "src.palm", foe.entity_id, None, reaction_depth=0)
    assert hp - me.current_hp == 10


def test_body_tempering_resists_a_real_fall_the_printed_feature_names():
    """ENGPUSH16F1: a fall is mundane physical harm, so Body Tempering answers it.

    The printed feature names mundane falling damage, but the fall commits from the system's own
    id with no action packet behind it, so the defence reader saw no mundane flag and let the
    whole packet through. Here ME really falls 10 ft while owning the feature: the scripted 1d6
    rolls 5, and Body Tempering halves the landing to 2 HP lost.
    """
    from combat import falling
    from combat.gate2_runtime_models import Position

    engine = duel([BODY_TEMPERING], primary="Stamina", cl=10, seed="ENGPUSH16F1")
    me = engine.state.actors[ME]
    script(engine, [5])
    hp = me.current_hp
    me.position = Position(x=me.position.x, y=me.position.y, z=2)  # 10 ft up
    falling.settle(engine)
    assert me.position.z == 0
    assert hp - me.current_hp == 2


def test_iron_shirt_practice_does_not_reduce_a_fall():
    """ENGPUSH16F2: Iron Shirt Practice answers attacks only, never a fall.

    The printed talent reduces the chosen type "when it is dealt by a nonmagical weapon,
    natural weapon, or Unarmed Strike", but its defence row carried no attacks_only gate,
    so once falls counted as mundane the row also shaved PB off falling Bludgeoning. Here
    ME holds Martial Focus and really falls 10 ft: the scripted 1d6 rolls 5 and all 5 land.
    """
    from combat import falling
    from combat.gate2_runtime_models import Position

    engine = duel(["tianxia.talent.iron_fist.iron_shirt_practice_unique"], primary="Stamina", cl=10, seed="ENGPUSH16F2")
    me = engine.state.actors[ME]
    give(engine, ME, focus=1)
    assert me.resources.get("resource:core.martial_focus", 0) >= 1
    script(engine, [5])
    hp = me.current_hp
    me.position = Position(x=me.position.x, y=me.position.y, z=2)  # 10 ft up
    falling.settle(engine)
    assert me.position.z == 0
    assert hp - me.current_hp == 5


def test_qi_technique_potency_adds_the_key_ability_modifier_to_a_qi_paid_damage_roll():
    from tests.h1_support import bundle

    row = next(row for row in bundle([POTENCY], actor_id=ME, cl=10)["typed_passives"]
               if row.get("block") == "technique_potency")
    assert row["bonus"] == "key_mod" and row["resource_id"] == "resource:core.qi"
