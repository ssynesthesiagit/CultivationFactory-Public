"""An attack-only AC option must not be offered or applied on a non-attack trigger.

Regression for the Bell of Warning shape (main red, 2026-12-07): a reaction whose
printed trigger can be Initiative or an attack presents its benefits as options, and
one option is "+2 AC against the triggering attack" (an ac_bonus typed
duration="triggering_attack"). At an Initiative trigger there is no attack, so that
option has nothing to apply to. The compiler used to pick one shared preset option
for every trigger row of the reaction and retain every mode on every row, so the
attack-only AC option was auto-picked and offered at Initiative too, where
combat/typed_executor.block_ac_bonus raised "Attack-only AC requires the triggering
attack spec" and ended the fight.

This file is synthetic and public-safe: the mechanic below is built in the test
(no owner character pool, no printed prose to classify -- trigger_events carries
the two moments), compiled by the real compiler, and run on a real Gate2Engine.
"""

import copy
from pathlib import Path

from combat import typed_reactions
from combat.factory_compiler import compile_character
from combat.gate2_engine import Gate2Engine
from combat.gate2_runtime_models import ActionIntent
from tests.generic_reactions_support import FOE, foe_bundle

ROOT = Path(__file__).resolve().parents[1]
REACTOR = "actor:factory.triggering_ac"
ALLY = "actor:factory.foe2"
TEST_ID = "TEST_WARNING_BELL"

SHEET = {
    # Qi Cultivation's key ability is INT or CHA (path_keys); this character's
    # recorded pick is INT, which the compiler reads via path_keys.sheet_key.
    "identity": {"proficiency_bonus": 4, "cultivation_level": 10, "path": "Qi Cultivation", "key_ability": "INT"},
    "ability_scores_and_statistics": {
        "abilities": [{"ability": a, "score": 14, "modifier": 2} for a in ("STR", "DEX", "CON", "INT", "WIS", "CHA")],
        "primary_resource": {"name": "Qi", "maximum": 20}, "armor_class": {"base_value": 14}, "hit_points": {"maximum": 60},
        "speed": {"walking_ft": 30}, "technique_save_dc": 15, "technique_attack_bonus": 7,
    },
    "aspects_and_talents": {"learned_talent_record_ids": [TEST_ID]},
}

MECHANIC = {
    "mechanic_id": TEST_ID,
    "name": "Warning Bell (test)",
    "aspect_id": "tianxia.aspect.test",
    "kind": "talent",
    "activation": {
        "economy": "reaction",
        "trigger": "A creature rolls Initiative or is attacked",
        "trigger_events": [
            {"kind": "initiative"},
            {"includes_self": True, "kind": "ally_attacked", "range_ft": 60},
        ],
    },
    "cost": [],
    "duration": {"kind": "instant"},
    "effects": [],
    "options": [
        {"label": "AC Bonus", "effects": [
            {"type": "ac_bonus", "applies_to": "ally", "amount": 2,
             "duration": "triggering_attack", "evidence": "against the triggering attack"}]},
        {"label": "Move", "effects": [
            {"type": "movement", "applies_to": "ally", "distance_ft": 5,
             "evidence": "move 5 feet"}]},
    ],
    "riders": [],
    "range": None,
    "area": None,
}


def _compiled_rows() -> list[dict]:
    bundle = compile_character(SHEET, actor_id=REACTOR,
                               typed_authority={"mechanics": {TEST_ID: MECHANIC}},
                               reaction_plan={"ask": True})
    rows = [row for row in bundle["typed_reactions"] if row.get("feature_id") == TEST_ID]
    for row in rows:  # the Ask-me plan metadata the compiler stamps on player-decision rows
        row["ask"] = True
    return rows


def _engine(rows: list[dict]) -> Gate2Engine:
    bundle = compile_character({**SHEET, "aspects_and_talents": {"learned_talent_record_ids": []}},
                               actor_id=REACTOR, typed_authority={"mechanics": {}})
    engine = Gate2Engine(ROOT, match_seed="TRIGGERING-AC", typed_bundles=(bundle, foe_bundle(), foe_bundle(ALLY)),
                         roster_setup={"primary_actor_ids": [REACTOR, ALLY, FOE],
                                       "team_by_actor": {REACTOR: "team:a", ALLY: "team:a", FOE: "team:b"}})
    engine.typed_reaction_rows[REACTOR] = copy.deepcopy(rows)
    engine.typed_actor_ids = {*engine.typed_actor_ids, ALLY}  # the ally hooks offer to Factory fighters
    return engine


def test_attack_only_ac_option_is_not_offered_or_applied_at_initiative():
    rows = _compiled_rows()
    by_kind = {row["kind"]: row for row in rows}
    assert set(by_kind) == {"initiative", "ally_attacked"}

    # Compiler level: the Initiative row's preset and retained modes exclude the
    # attack-only AC option; the attack row keeps both options and the AC preset.
    initiative = by_kind["initiative"]
    assert [mode["label"] for mode in initiative["reaction_modes"]] == ["Move"]
    assert [effect["type"] for effect in initiative["effects"]] == ["movement"]
    assert initiative["option"] == 1
    ally_attacked = by_kind["ally_attacked"]
    assert [mode["label"] for mode in ally_attacked["reaction_modes"]] == ["AC Bonus", "Move"]
    assert [(effect["type"], effect.get("duration")) for effect in ally_attacked["effects"]] == [
        ("ac_bonus", "triggering_attack")]
    assert ally_attacked["option"] == 0

    # Offering level: an Ask-me reactor at Initiative is presented only the Move mode.
    engine = _engine(rows)
    engine.typed_ask_reactors = {REACTOR}
    offered = [row for row in typed_reactions._rows(engine, REACTOR, "generic") if row["kind"] == "initiative"]
    assert [row["name"] for row in offered] == ["Warning Bell (test) — Move"]

    # Runtime level: the Initiative trigger runs the Move benefit and does not raise.
    engine = _engine(rows)
    reactor = engine.state.actors[REACTOR]
    start = engine.state.actors[ALLY].position
    engine._active_intent = ActionIntent(intent_id="initiative", actor_id=REACTOR, decision_id="initiative",
                                         candidate_id="initiative", state_version=engine.state.state_version)
    typed_reactions.on_own_event(engine, reactor, None, "initiative")
    assert engine.state.actors[ALLY].position != start and not reactor.reaction_available
    assert not any(modifier.source_definition_id == TEST_ID and modifier.target_field == "armor_class"
                   for modifier in reactor.modifiers.values())


def test_attack_only_ac_option_still_grants_ac_against_the_triggering_attack():
    rows = _compiled_rows()
    engine = _engine(rows)
    reactor, ally, foe = (engine.state.actors[x] for x in (REACTOR, ALLY, FOE))
    spec = {"attack_bonus": 0, "range_ft": 5,
            "source_definition_id": "test:foe_strike", "action_name": "Test strike"}
    typed_reactions._offer_ally_attacked(engine, ally, foe, spec, None)
    assert spec["attack_only_ac"] == [(ally.entity_id, TEST_ID, 2)]
    assert not reactor.reaction_available

    # Offering level on the attack trigger: both printed options are presented.
    engine = _engine(rows)
    engine.typed_ask_reactors = {REACTOR}
    offered = [row for row in typed_reactions._rows(engine, REACTOR, "generic") if row["kind"] == "ally_attacked"]
    assert {row["name"] for row in offered} == {"Warning Bell (test) — AC Bonus", "Warning Bell (test) — Move"}


def test_a_ward_forged_from_an_answer_to_attacks_guards_against_the_next_one():
    """A Ward is used as an Action, so it answers no attack: the AC of Flowing Response waits for the next one, once."""
    from tests.foundation_fight import ME, Fight

    talent = "TAL_FLOWING_RIVER_FLOWING_RESPONSE"
    f = Fight([talent], qi=9, forged=[{
        "technique_id": "forged:ward", "name": "Flowing Response Ward", "base_form": {"form_id": "ward"}, "action_type": "action",
        "primary_aspect_effect": {"talent_id": talent, "talent_name": "Flowing Response"}, "design_policy": "single_resolution_v1"}])
    faced = lambda: [e.payload["target_ac"] for e in f.e.events if e.event_type == "ATTACK_ROLLED"][-1]
    f.me_uses("Flowing Response Ward", ME)
    f.foe_hits()
    guarded = faced()
    f.foe_hits()
    assert guarded == faced() + 4  # its Proficiency Bonus, spent on the first attack


def test_sudden_aegis_turns_a_hit_into_a_miss_and_stays_up():
    """You or a friend, against the blow that set it off and every other until the guarded one's next turn."""
    from tests.foundation_fight import ALLY, FOE, ME, Fight
    from tests.h1_support import script, use

    for guarded in (ME, ALLY):
        f = Fight(["tianxia.talent.protection.sudden_aegis_reaction"], cl=5, qi=9, allies=["FIRE_BASE_IGNITE"])
        who = f.e.state.actors[guarded]
        f.foe.position, f.ally.position = (f.me.position.model_copy(update={"x": f.me.position.x + steps}) for steps in (1, 2))

        def blow(die, answered):
            f.me.reaction_available, f.foe.action_available = answered, True
            f.e.state.current_actor_id = FOE
            script(f.e, [die, 3, 3])
            return next(e.payload for e in use(f.e, "Unarmed Strike", guarded, actor_id=FOE) if e.event_type == "ATTACK_ROLLED")

        plain = blow(2, False)
        die = plain["target_ac"] - plain["total"] + 4  # hits by 2
        blow(die, True)
        assert who.current_hp == who.maximum_hp and f.pool("qi") == 7 and not f.me.reaction_available
        assert blow(die, False)["target_ac"] == plain["target_ac"] + 5 and who.current_hp == who.maximum_hp
