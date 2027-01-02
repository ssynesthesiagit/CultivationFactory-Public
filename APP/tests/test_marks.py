"""Marks placed, spent and checked by the combat engine."""

from pathlib import Path

from combat import typed_executor, typed_reactions
from combat.factory_compiler import compile_character
from combat.gate2_engine import Gate2Engine
from tests.factory_character_support import factory_engine
from combat.gate2_runtime_models import ActionDefinition, ActionIntent, EconomyKind
from combat.history_feed import format_history_feed
from combat.reaction_triggers import classify_trigger
from tests.generic_reactions_support import FOE, foe_bundle

ROOT = Path(__file__).resolve().parents[1]
FOE2 = "actor:factory.foe2"
FOE3 = "actor:factory.foe3"


# ------------------------------------------------------------------ placement parsed from text
def test_classifier_parses_requires_mark_from_a_bearing_your_subject():
    match = classify_trigger("A creature bearing your Beauty Mark makes an attack roll against you.")
    assert match.kind == "attacked" and match.requires_mark == "Beauty Mark"

    match = classify_trigger("A creature bearing one of your Pressure Points hits you with a melee attack.")
    assert match.kind == "hit" and match.requires_mark == "Pressure Point"

    match = classify_trigger("When a marked creature hits with an attack")
    assert match.requires_mark == "*"  # informational even though this kind never becomes runnable

    match = classify_trigger("A creature hits you with a melee attack")
    assert match.requires_mark is None


# ------------------------------------------------------------------ block_mark: applies + feed
def _intent(candidate):
    return ActionIntent(intent_id="test:mark", decision_id=candidate.decision_id, candidate_id=candidate.candidate_id,
                        state_version=candidate.state_version, actor_id=candidate.actor_id, target_ids=candidate.target_ids,
                        destination=candidate.destination)


def _engine_with(typed: dict, seed: str) -> tuple[Gate2Engine, str]:
    engine = factory_engine(seed)
    actor = engine.state.actors[engine.state.current_actor_id]
    action = ActionDefinition(source_definition_id="action:typed.test", display_name="Typed test", owner_id=actor.entity_id,
                              economy=EconomyKind.ACTION, resolution_kind="TYPED", target_kind="HOSTILE_ENTITY",
                              range_ft=500, parameters={"typed": typed})
    engine.action_catalog[action.source_definition_id] = action
    actor.action_ids = (*actor.action_ids, action.source_definition_id)
    return engine, actor.entity_id


def _one_target_run(typed: dict, seed: str):
    engine, actor_id = _engine_with(typed, seed)
    candidate = next(c for c in engine.legal_candidates() if c.source_definition_id == "action:typed.test")
    target = engine.state.actors[candidate.target_ids[0]]
    engine.execute_intent(_intent(candidate))
    return engine, actor_id, target


def test_block_mark_applies_a_condition_and_the_feed_names_it():
    typed = {"effects": [{"type": "mark", "mark": "Dream Seed", "applies_to": "target", "duration": {"kind": "until_removed"}}],
             "numbers": {"pb": 4}, "duration": {"kind": "instant"}}
    engine, actor_id, target = _one_target_run(typed, "TYPED-MARK-APPLY")
    condition_id = typed_executor.mark_condition_id("Dream Seed", actor_id)
    assert any(c.condition_id == condition_id for c in target.conditions.values())

    applied = [e.model_dump(mode="json") for e in engine.events if e.event_type == "CONDITION_APPLIED"
              and e.payload.get("condition_id") == condition_id]
    feed = format_history_feed(applied, [], post_state={"actors": {}},
                               actor_names={actor_id: "Lianhui", target.entity_id: "Tang Zhenfeng"}, definition_names={})
    # fix/log1 (merge cac068a1) deliberately calls the named condition a mark;
    # keep the exact owner, printed mark name and affected creature assertion.
    assert any(row["summary"] == "Lianhui placed the Dream Seed mark on Tang Zhenfeng." for row in feed)


def test_an_effect_the_rules_do_not_name_is_told_by_what_caused_it():
    """The story said "gained Save Against": only a name the Bible prints is one a player can look up."""
    row = {"event_type": "CONDITION_APPLIED", "event_sequence": 1, "actor_id": "a", "target_ids": ["b"], "source_definition_id": "action:src",
           "payload": {"condition_id": "condition:typed.save_against", "instance_id": "i",
                       "gate3_condition_after": {"source_definition_id": "action:src", "data": {}}}}
    end = {**row, "event_type": "CONDITION_REMOVED", "event_sequence": 2, "payload": {"condition_id": "condition:typed.save_against", "instance_id": "i"}}
    feed = format_history_feed([row, end], [], post_state={"actors": {}}, actor_names={"a": "Lianhui", "b": "Tang"},
                               definition_names={"action:src": "Dream Refinement"})
    assert [line["summary"].split(";")[0].rstrip(".") for line in feed] == ["Tang is affected by Dream Refinement", "Dream Refinement no longer affects Tang"]


def test_re_marking_the_same_creature_refreshes_rather_than_stacks():
    typed = {"effects": [{"type": "mark", "mark": "Dream Seed", "applies_to": "target"}],
             "numbers": {"pb": 4}, "duration": {"kind": "instant"}}
    engine, actor_id, target = _one_target_run(typed, "TYPED-MARK-REFRESH")
    condition_id = typed_executor.mark_condition_id("Dream Seed", actor_id)
    assert sum(1 for c in target.conditions.values() if c.condition_id == condition_id) == 1
    # A second application, called directly (the turn has already moved on from the intent system's
    # point of view): still one instance, not two.
    action = engine.action_catalog["action:typed.test"]
    ctx = typed_executor.Context(engine, engine.state.actors[actor_id], action, None, typed, [target], target)
    typed_executor.block_mark(ctx, typed["effects"][0])
    assert sum(1 for c in target.conditions.values() if c.condition_id == condition_id) == 1


# ------------------------------------------------------------------ spend_mark needs the mark and removes it
def test_spend_mark_is_aimed_only_at_the_marked_and_removes_it():
    typed = {"effects": [{"type": "spend_mark", "mark": "Faultline Mark", "applies_to": "target"}],
             "numbers": {"pb": 4}, "duration": {"kind": "instant"}}
    engine, actor_id = _engine_with(typed, "TYPED-MARK-SPEND")
    offered = lambda: [c for c in engine.legal_candidates() if c.source_definition_id == "action:typed.test"]
    assert not offered()
    me = engine.state.actors[actor_id]
    target = next(a for a in engine.state.actors.values() if a.team_id != me.team_id)
    condition_id = typed_executor.mark_condition_id("Faultline Mark", actor_id)
    engine._apply_condition(target, condition_id, "test:setup", actor_id, expires_on="UNTIL_REMOVED")
    [candidate] = offered()
    assert candidate.target_ids == (target.entity_id,)
    engine.execute_intent(_intent(candidate))
    assert not any(c.condition_id == condition_id for c in target.conditions.values())


# ------------------------------------------------------------------ if_marked gates an effect
def test_if_marked_effect_applies_only_to_a_marked_target():
    typed = {"effects": [{"type": "if_marked", "mark": "Stellar Mark",
                          "effects": [{"type": "damage", "dice": {"count": 4, "sides": 6}, "damage_types": ["radiant"]}]}],
             "numbers": {"pb": 4}, "duration": {"kind": "instant"}}
    engine2, actor_id2 = _engine_with(typed, "TYPED-IF-MARKED-MARKED")
    assert not any(c.source_definition_id == "action:typed.test" for c in engine2.legal_candidates())  # nobody is marked: nothing to do
    target2 = next(a for a in engine2.state.actors.values() if a.team_id != engine2.state.actors[actor_id2].team_id)
    condition_id = typed_executor.mark_condition_id("Stellar Mark", actor_id2)
    engine2._apply_condition(target2, condition_id, "test:setup", actor_id2, expires_on="UNTIL_REMOVED")
    # Re-fetch: applying the condition above bumped the state version, so the earlier candidate is stale. Aim at the
    # marked creature itself: the menu's order follows candidate ids, which change with the event sequence.
    candidate2 = next(c for c in engine2.legal_candidates()
                      if c.source_definition_id == "action:typed.test" and c.target_ids == (target2.entity_id,))
    engine2.execute_intent(_intent(candidate2))
    assert target2.current_hp < target2.maximum_hp  # marked: the gated damage runs


# ------------------------------------------------------------------ reaction hook: requires_mark
def _mechanic(key: str, name: str, effects: list, *, trigger: str) -> dict:
    return {"mechanic_id": key, "name": name, "aspect_id": "tianxia.aspect.test", "kind": "talent",
            "activation": {"economy": "reaction", "trigger": trigger}, "effects": effects, "riders": [],
            "range": None, "area": None, "duration": {"kind": "instant"}, "cost": []}


AUTHORITY = {"mechanics": {
    "MARK_GUARD": _mechanic(
        "MARK_GUARD", "Mark Guard", [{"type": "ac_bonus", "amount": 4}],
        trigger="A creature bearing your Beauty Mark makes an attack roll against you."),
}}
REACTOR = "actor:factory.marks_reactor"
REACTOR_SHEET = {
    "identity": {"key_ability": "INT", "proficiency_bonus": 4, "cultivation_level": 10, "path": "Qi Cultivation"},
    "ability_scores_and_statistics": {
        "abilities": [{"ability": a, "score": 14, "modifier": 2} for a in ("STR", "DEX", "CON", "INT", "WIS", "CHA")],
        "primary_resource": {"name": "Qi", "maximum": 20}, "armor_class": {"base_value": 14}, "hit_points": {"maximum": 60},
        "speed": {"walking_ft": 30}, "technique_save_dc": 15, "technique_attack_bonus": 7,
    },
    "aspects_and_talents": {"learned_talent_record_ids": ["MARK_GUARD"]},
}


def _reaction_engine() -> Gate2Engine:
    bundle = compile_character(REACTOR_SHEET, actor_id=REACTOR, typed_authority=AUTHORITY)
    return Gate2Engine(ROOT, match_seed="MARKS-REACTION-ENGINE", typed_bundles=(bundle, foe_bundle()),
                       roster_setup={"primary_actor_ids": [REACTOR, FOE], "team_by_actor": {REACTOR: "team:factory", FOE: "team:opponents"}})


def test_mark_gated_reaction_fires_only_against_a_creature_bearing_the_reactors_mark():
    engine = _reaction_engine()
    reactor, attacker = engine.state.actors[REACTOR], engine.state.actors[FOE]
    reactor.reaction_available = True
    spec = {"attack_bonus": 5, "range_ft": None, "parameters": {}}
    typed_reactions.on_attacked(engine, attacker, reactor, spec, None)
    assert reactor.reaction_available  # the attacker does not bear the reactor's Beauty Mark: never offered
    assert engine._ac_modifier(reactor) == 0

    condition_id = typed_executor.mark_condition_id("Beauty Mark", REACTOR)
    engine._apply_condition(attacker, condition_id, "test:setup", REACTOR, expires_on="UNTIL_REMOVED")
    typed_reactions.on_attacked(engine, attacker, reactor, spec, None)
    assert not reactor.reaction_available  # now bearing the mark: Mark Guard fires
    assert engine._ac_modifier(reactor) == 4


# ------------------------------------------------------------------ duration expiry
def test_mark_duration_expires_at_the_owners_turn_end_checkpoint_but_until_removed_persists():
    typed = {"effects": [{"type": "mark", "mark": "Dream Seed", "applies_to": "target", "duration": {"kind": "target_next_turn"}}],
             "numbers": {"pb": 4}, "duration": {"kind": "instant"}}
    engine, actor_id, target = _one_target_run(typed, "TYPED-MARK-EXPIRE")
    condition_id = typed_executor.mark_condition_id("Dream Seed", actor_id)
    assert any(c.condition_id == condition_id for c in target.conditions.values())
    # "Until the end of the target's next turn" (owner 2026-09-26): the marker's own turn end no longer removes it.
    engine._expire_for_checkpoint("END_OF_TURN", actor_id)
    assert any(c.condition_id == condition_id for c in target.conditions.values())
    engine._expire_for_checkpoint("END_OF_TURN", target.entity_id)
    assert not any(c.condition_id == condition_id for c in target.conditions.values())

    persistent = {"effects": [{"type": "mark", "mark": "Dream Seed", "applies_to": "target"}],
                 "numbers": {"pb": 4}, "duration": {"kind": "instant"}}
    engine2, actor_id2, target2 = _one_target_run(persistent, "TYPED-MARK-PERSIST")
    condition_id2 = typed_executor.mark_condition_id("Dream Seed", actor_id2)
    engine2._expire_for_checkpoint("END_OF_TURN", actor_id2)
    engine2._expire_for_checkpoint("START_OF_TURN", actor_id2)
    assert any(c.condition_id == condition_id2 for c in target2.conditions.values())  # UNTIL_REMOVED: not turn-based


def test_a_marker_keeps_at_most_its_cap_and_the_oldest_mark_ends():
    """Step 8: you can maintain a number of Rising Marks equal to your Proficiency Bonus."""
    from tests.factory_character_support import ACTOR, ROOT, SHEET
    from combat.factory_compiler import compile_character
    from combat.gate2_engine import Gate2Engine

    bundle = compile_character(SHEET, actor_id=ACTOR)
    caps = next(row["caps"] for row in bundle["typed_passives"] if row["block"] == "mark_caps")
    assert caps["rising mark"] == 6 and caps["rivalry mark"] == 1  # PB 6 at CL17; "only one Rivalry Mark at a time"
    engine = Gate2Engine(ROOT, match_seed="MARK-CAP",
                         typed_bundles=(bundle, foe_bundle(), foe_bundle(FOE2)),
                         roster_setup={"primary_actor_ids": [ACTOR, FOE, FOE2], "team_by_actor": {ACTOR: "team:factory", FOE: "team:opponents", FOE2: "team:opponents"}})
    me = engine.state.actors[ACTOR]
    action = next(engine.action_catalog[a] for a in me.action_ids if ".weapon." in a)
    for target_id in (FOE, FOE2):
        target = engine.state.actors[target_id]
        ctx = typed_executor.Context(engine, me, action, None, action.parameters["typed"], [target], target, {})
        typed_executor.block_mark(ctx, {"type": "mark", "mark": "Rivalry Mark", "applies_to": "target"})
    bearers = [a.entity_id for a in engine.state.actors.values() if typed_executor.bears_mark(a, ACTOR, "Rivalry Mark")]
    assert bearers == [FOE2]  # the first one ended when the second was placed


def test_yin_character_keeps_at_most_proficiency_bonus_waning_marks():
    """Mark Limit (ENGPUSH129, rewritten ENGPUSH129F2): a character maintains at most
    Proficiency Bonus Waning Marks, and placing one past the cap ends the oldest.

    The cap's one registration is the Waning Mark resource row (max pb), which
    factory_compiler compiles into the resource-derived mark_caps passive for every
    character; the duplicate feature block formerly anchored on TAL_YIN_MARK_LIMIT
    registered the same value and was retired, so toggling that anchor can no longer
    prove anything (the earlier version of this test wrongly claimed the anchor was
    the only source). What must hold for the player is the compiled cap value and
    its enforcement through block_mark, neither of which the Rivalry/Rising checks
    above cover for the Waning Mark name. A Proficiency Bonus of 2 keeps the
    over-cap placement inside the three-foe roster."""
    from tests.factory_character_support import ACTOR, ROOT, SHEET

    sheet = {**SHEET, "identity": {**SHEET["identity"], "proficiency_bonus": 2},
             "aspects_and_talents": {**SHEET["aspects_and_talents"], "learned_talent_record_ids": [],
                                     "automatic_aspect_component_record_ids": ["TAL_YIN_MARK_LIMIT"]}}
    bundle = compile_character(sheet, actor_id=ACTOR)
    caps = {}
    for row in bundle["typed_passives"]:
        if row["block"] == "mark_caps":
            caps.update(row["caps"])
    assert caps["waning mark"] == 2  # the compiled cap follows this character's Proficiency Bonus
    engine = Gate2Engine(ROOT, match_seed="YIN-MARK-LIMIT",
                         typed_bundles=(bundle, foe_bundle(), foe_bundle(FOE2), foe_bundle(FOE3)),
                         roster_setup={"primary_actor_ids": [ACTOR, FOE, FOE2, FOE3],
                                       "team_by_actor": {ACTOR: "team:factory", FOE: "team:opponents", FOE2: "team:opponents", FOE3: "team:opponents"}})
    me = engine.state.actors[ACTOR]
    action = next(engine.action_catalog[a] for a in me.action_ids if ".weapon." in a)
    for target_id in (FOE, FOE2, FOE3):
        target = engine.state.actors[target_id]
        ctx = typed_executor.Context(engine, me, action, None, action.parameters["typed"], [target], target, {})
        typed_executor.block_mark(ctx, {"type": "mark", "mark": "Waning Mark", "applies_to": "target"})
    bearers = [a.entity_id for a in engine.state.actors.values() if typed_executor.bears_mark(a, ACTOR, "Waning Mark")]
    assert bearers == [FOE2, FOE3]  # the third placement ended the oldest mark (FOE's) past the cap of 2


# ------------------------------------------------------------------ step 15: the Reaction is kept for the marked creature
HOLD_AUTHORITY = {"mechanics": {
    **AUTHORITY["mechanics"],
    "PLAIN_GUARD": _mechanic("PLAIN_GUARD", "Plain Guard", [{"type": "ac_bonus", "amount": 2}],
                             trigger="A creature you can see makes an attack roll against you."),
}}
HOLD_SHEET = {**REACTOR_SHEET, "aspects_and_talents": {"learned_talent_record_ids": ["MARK_GUARD", "PLAIN_GUARD"]}}


def _hold_engine() -> Gate2Engine:
    bundle = compile_character(HOLD_SHEET, actor_id=REACTOR, typed_authority=HOLD_AUTHORITY)
    return Gate2Engine(ROOT, match_seed="MARKS-HOLD",
                       typed_bundles=(bundle, foe_bundle(), foe_bundle(FOE2)),
                       roster_setup={"primary_actor_ids": [REACTOR, FOE, FOE2], "team_by_actor": {REACTOR: "team:factory", FOE: "team:opponents", FOE2: "team:opponents"}})


def _attacked_by(engine: Gate2Engine, attacker_id: str) -> None:
    reactor = engine.state.actors[REACTOR]
    typed_reactions.on_attacked(engine, engine.state.actors[attacker_id], reactor, {"attack_bonus": 5, "range_ft": None, "parameters": {}}, None)


def _mark(engine: Gate2Engine, actor_id: str) -> None:
    condition_id = typed_executor.mark_condition_id("Beauty Mark", REACTOR)
    engine._apply_condition(engine.state.actors[actor_id], condition_id, "test:setup", REACTOR, expires_on="UNTIL_REMOVED")


def test_a_reaction_is_kept_for_the_creature_bearing_the_mark_its_reaction_answers():
    """Reactions that come from a specific person or creature ignore attacks from others, so the reaction is spent on that creature."""
    engine = _hold_engine()
    _attacked_by(engine, FOE2)  # nobody bears the mark: the plain guard answers anyone
    assert not engine.state.actors[REACTOR].reaction_available and engine._ac_modifier(engine.state.actors[REACTOR]) == 2

    engine = _hold_engine()
    reactor = engine.state.actors[REACTOR]
    _mark(engine, FOE)
    _attacked_by(engine, FOE2)  # FOE bears the mark: FOE2's attack is let through
    assert reactor.reaction_available and engine._ac_modifier(reactor) == 0
    assert not typed_reactions.wants_opportunity_attack(engine, reactor, engine.state.actors[FOE2])
    assert typed_reactions.wants_opportunity_attack(engine, reactor, engine.state.actors[FOE])
    _attacked_by(engine, FOE)  # the marked creature gets the Reaction
    assert not reactor.reaction_available and engine._ac_modifier(reactor) == 4


def test_marked_subject_phrasings_read_as_mark_requirements():
    from combat.reaction_triggers import _requires_mark

    assert _requires_mark("A creature bearing your Dream Seed succeeds on a saving throw against one of your Dreams talents") == "Dream Seed"
    assert _requires_mark("Your Marked Star hits you with an attack, or your Marked Star forces you to make a saving throw.") == "Star Mark"
    # A mark on some other creature nearby is not a requirement on the attacker.
    assert _requires_mark("An attack hits you while a creature bearing one of your Choreography Strings is within 30 feet") is None


def test_what_hangs_on_a_mark_still_counts_while_the_mark_is_spent():
    """The Load Settles: 1d8 for each turn the Burden Mark was carried when it is spent, and the load goes with it."""
    from tests.foundation_fight import FOE as FIGHT_FOE, Fight, turns
    from tests.h1_support import script, use
    f = Fight(["EARTH_BASE_WEIGHT_SEEKING_CLOD", "EARTH_BASE_CORE_EARTH_RESPONSES#anchor_step"], cl=10)
    f.foe.position = f.foe.position.model_copy(update={"x": 8})
    script(f.e, [18] + [1] * 6); f.me_uses("Weight-Seeking Clod", FIGHT_FOE)
    for _ in range(3):
        turns(f)
    while f.e.deciding_actor().entity_id != FIGHT_FOE:
        use(f.e, "End turn", None, actor_id=f.e.deciding_actor().entity_id)
    step = next(c for c in f.e.legal_candidates() if c.display_name.startswith("Move"))
    script(f.e, [5, 6, 7])
    use(f.e, step.display_name, None, actor_id=FIGHT_FOE, candidates=[step])  # its step opens the response that spends the mark
    lost = [x.payload["hp_damage"] for x in f.e.events if x.event_type == "DAMAGE_COMMITTED" and "LOAD_SETTLES" in x.source_definition_id]
    assert lost == [18]
    assert not [key for key in f.foe.conditions if "load" in key or "burden" in key]


def test_what_has_a_clock_of_its_own_outlasts_the_concentration():
    """Conflagration: the Burn stays for its minute when the fire itself is let go."""
    from tests.foundation_fight import Fight
    from tests.h1_support import script, use
    f = Fight(["FIRE_BASE_CONFLAGRATION"], cl=10, qi=20)
    spot = f"Conflagration at {f.foe.position.x},{f.foe.position.y}"
    at = next(c for c in f.e.legal_candidates() if c.display_name.startswith(spot))
    script(f.e, [1] * 30)
    use(f.e, at.display_name, None, candidates=[at])
    f.e._end_concentration(f.me, "TEST")
    assert "condition:typed.burning" in {c.condition_id for c in f.foe.conditions.values()}


def test_a_mark_an_art_starts_from_and_uses_up_counts_as_spent():
    """What Blooms, Seeds: Delayed Bloom spends the Blossom on the foe, and a fresh one takes root beside it."""
    from tests.foundation_fight import FOE as FIGHT_FOE, Fight, turns
    from tests.h1_support import ready, script, use
    f = Fight(["TAL_FLOWERS_CULTIVATE_BLOSSOM", "TAL_FLOWERS_DELAYED_BLOOM", "tianxia.talent.flowers.exploding_seed_blossom"], cl=10, qi=20)
    script(f.e, [18, 18] + [1] * 9); f.me_uses("Cultivate Blossom: On an unwilling foe", FIGHT_FOE)
    turns(f); ready(f.e)
    bloom = next(c for c in f.e.legal_candidates() if c.display_name.startswith("Delayed Bloom"))
    script(f.e, [1] * 30); use(f.e, bloom.display_name, None, candidates=[bloom])
    bearers = [who.entity_id for who in f.e.state.actors.values() if any("mark.blossom" in c.condition_id for c in who.conditions.values())]
    assert len(bearers) == 1 and FIGHT_FOE not in bearers


def test_what_hangs_on_a_mark_stays_when_the_mark_only_starts_again_and_a_finished_cast_is_reached_through_walls():
    """The Cast Is Whole: three turns Impressed, then hit again; Press Seal reaches 30 feet, the figure any distance."""
    from tests.foundation_fight import FOE as FIGHT_FOE, Fight, turns
    from tests.h1_support import ready, script
    f = Fight(["WAX_BASE_SCALDING_WAX", "TAL_WAX_PRESS_SEAL"], cl=10, qi=30)
    f.foe.position = f.foe.position.model_copy(update={"x": 11, "y": 11})
    wall = {(x, 9) for x in range(9, 12)} | {(9, y) for y in range(9, 12)}

    def sealable():
        ready(f.e)
        return any(c.display_name.startswith("Press Seal") and FIGHT_FOE in c.target_ids for c in f.e.legal_candidates())

    script(f.e, [18] + [5] * 12); f.me_uses("Scalding Wax", FIGHT_FOE)
    assert not sealable()
    for _ in range(3):
        turns(f)
    ready(f.e); script(f.e, [18] + [5] * 12); f.me_uses("Scalding Wax", FIGHT_FOE)
    f.e.grid.blocked, f.e.grid.opaque = set(f.e.grid.blocked) | wall, set(f.e.grid.opaque) | wall
    assert sealable()
