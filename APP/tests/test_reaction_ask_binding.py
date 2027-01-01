"""Ask me answers bind to the exact reaction moment they were asked about (owner playtest 2026-09-30,
match:e9f24e69, Tabik Damu on manual control with Ask me reactions).

An AI turn plays the AI's action; at the first Ask me reaction the action is taken back and the table asks, then it is
played again with the answer. The pause used to be a RuntimeError, so the "a bad reaction row must never end a fight"
guard around Flowing Response (typed_reactions.on_attacked) swallowed it and logged a GM note: Flowing Response was never
asked, and the Stamina Guard prompt was keyed one event later than the damage it was about, so the player's Use never matched.
"""

from pathlib import Path

from combat import reaction_moment
from combat.factory_compiler import compile_character
from combat.gate2_runtime_models import ActionIntent, ReactionDecision
from combat.gate4_engine import Gate4ControllerEngine
from combat.gate5_service import CombatService, _ReactionRequired
from combat.tabletop_service import TabletopService
from tests.test_carry import KIT
from tests.test_pressure import FOUNDATION, PULSE
from tests.test_zones import SHEET

ROOT = Path(__file__).resolve().parents[1]
ME = "actor:factory.ask_binding"
FOE = "actor:factory.ask_binding_foe"
RESPONSE = "reaction:typed.TAL_FLOWING_RIVER_FLOWING_RESPONSE"
GUARD = f"{reaction_moment.QUESTION}:_damage_answers"  # how much Stamina: a choice, so the window and not a plain Use or Pass


def _fight(tmp_path: Path):
    me_sheet = {**SHEET, "equipment": [{"starting_kit": KIT}], "foundation": FOUNDATION,
                "identity": {**SHEET["identity"], "path": "Body Refining", "cultivation_level": 12},
                "ability_scores_and_statistics": {**SHEET["ability_scores_and_statistics"],
                                                  "primary_resource": {"name": "Stamina", "maximum": 30}},
                "path_and_subpath": {"path_feature_record_ids": ["tianxia.path.body_refining.feature.stamina_guard"]},
                "aspects_and_talents": {"aspect_record_ids": ["tianxia.aspect.flowing_river"],
                                        "learned_talent_record_ids": ["TAL_FLOWING_RIVER_FLOWING_RESPONSE"]}}
    foe_sheet = {**SHEET, "equipment": [{"starting_kit": KIT}], "aspects_and_talents": {"aspect_record_ids": [], "learned_talent_record_ids": []}}
    mine = compile_character(me_sheet, actor_id=ME, reaction_plan={"all": "ask"})
    theirs = compile_character(foe_sheet, actor_id=FOE)
    asks = {row["feature_id"]: row.get("ask") for row in mine["typed_reactions"]}
    assert asks["TAL_FLOWING_RIVER_FLOWING_RESPONSE"] and asks["tianxia.path.body_refining.feature.stamina_guard"]
    engine = Gate4ControllerEngine(ROOT, match_seed="ASK-BINDING", typed_bundles=(mine, theirs),
                                   roster_setup={"primary_actor_ids": [ME, FOE], "team_by_actor": {ME: "team:a", FOE: "team:b"},
                                                 "starting_positions": {ME: {"x": 3, "y": 6}, FOE: {"x": 4, "y": 6}}})
    engine.typed_ask_reactors = frozenset({ME})  # a player controls ME with Ask me reactions
    _foe_turn(engine)
    return CombatService(ROOT, tmp_path), engine


def _foe_turn(engine):
    engine.state.current_slot_index = engine.state.initiative_order.index(FOE)
    engine.state.current_actor_id = FOE
    engine._system_start_turn()


def _foe_attack(engine) -> ActionIntent:
    """The foe's melee weapon attack on ME, made to hit (so there is damage to soak)."""
    attack = next(c for c in engine.legal_candidates() if c.actor_id == FOE and ".weapon." in c.source_definition_id
                  and (engine.action_catalog[c.source_definition_id].range_ft or 5) <= 5 and ME in (c.target_ids or ()))
    typed = engine.action_catalog[attack.source_definition_id].parameters["typed"]
    typed["numbers"] = {**typed["numbers"], "attack_bonus": 60}
    next(e for e in typed["effects"] if e.get("type") == "attack")["count"] = 1
    return ActionIntent(intent_id=f"atk{engine.state.event_sequence}", decision_id=attack.decision_id, candidate_id=attack.candidate_id,
                        state_version=attack.state_version, actor_id=FOE, target_ids=attack.target_ids)


def _play(service, engine, intent, answers):
    """One AI step with these answers: the prompt it was taken back for, or None when it is done."""
    engine.set_reaction_provider(service._ai_step_provider(engine, answers))
    try:
        engine.execute_intent(intent)
    except _ReactionRequired as needed:
        return needed
    finally:
        engine.set_reaction_provider(None)


def _ask_all(service, engine, intent, choose):
    """What the table does for an AI step: ask until every prompt is answered (``choose`` gives USE or DECLINE, or that with the options) and it is done."""
    answers, asked = {}, []
    while (needed := _play(service, engine, intent, answers)) is not None:
        context = needed.context
        assert context not in asked
        asked.append(context)
        picked = choose(context)
        selection, options = picked if isinstance(picked, tuple) else (
            picked, context.extension_choice.option_ids[:1] if context.extension_choice and picked == "USE" else ())
        answers[(context.checkpoint, context.reactor_id, context.reaction_source_id)] = ReactionDecision(
            checkpoint=context.checkpoint, reactor_id=context.reactor_id, reaction_source_id=context.reaction_source_id,
            selection=selection, option_ids=options)
    return answers, asked


def _records(engine):
    """Who decided each reaction of the step just played, and what."""
    return {(row["selected_reaction"]["checkpoint"], row["selected_reaction"]["reaction_source_id"]):
            (row["controller_id"], row["selected_reaction"]["selection"]) for row in engine.gate4_reaction_decision_records}


def test_each_prompt_names_its_own_reaction_and_a_use_applies_to_exactly_that_damage(tmp_path):
    service, engine = _fight(tmp_path)
    hp, start = engine.state.actors[ME].current_hp, engine.state.event_sequence
    intent = _foe_attack(engine)
    answers, asked = _ask_all(service, engine, intent, lambda ctx: "DECLINE" if ctx.reaction_source_id == RESPONSE else "USE")
    # Flowing Response is asked when the attack is declared (it used to be swallowed), then Stamina Guard at the damage.
    assert [(ctx.checkpoint.split("@")[0], ctx.reaction_source_id) for ctx in asked] == [
        ("TYPED:ATTACK_DECLARED", RESPONSE), ("TYPED:DAMAGE_APPLICATION", GUARD)]
    records = _records(engine)
    # Every answer bound at commit: the player's own choices, at exactly the moments asked -- none left to the AI.
    for ctx in asked:
        assert records[(ctx.checkpoint, ctx.reaction_source_id)] == ("controller:manual.adapter", answers[(ctx.checkpoint, ME, ctx.reaction_source_id)].selection)
    new = [e for e in engine.events if e.sequence > start]
    resolved = [e for e in new if e.event_type == "REACTION_RESOLVED" and e.source_definition_id.endswith("stamina_guard")]
    committed = [e for e in new if e.event_type == "DAMAGE_COMMITTED" and ME in e.target_ids]
    assert len(resolved) == 1 and len(committed) == 1
    guard_at = int(asked[1].checkpoint.split("@")[1])
    assert resolved[0].sequence > guard_at and resolved[0].sequence < committed[0].sequence  # on this damage, before it lands
    assert resolved[0].payload["pending_before"] == committed[0].payload["rolled_or_pending_damage"]
    assert engine.state.actors[ME].current_hp == hp - committed[0].payload["hp_damage"]
    assert not any(e.event_type == "GM_RIDER" and "could not run" in str(e.payload.get("rider")) for e in new)


def test_a_decline_uses_nothing_and_old_answers_do_not_carry_to_the_next_attack(tmp_path):
    service, engine = _fight(tmp_path)
    stamina = engine.state.actors[ME].resources["resource:core.stamina"]
    intent = _foe_attack(engine)
    answers, asked = _ask_all(service, engine, intent, lambda _ctx: "DECLINE")
    assert [ctx.reaction_source_id for ctx in asked] == [RESPONSE, GUARD]
    records, me = _records(engine), engine.state.actors[ME]
    assert set(records.values()) == {("controller:manual.adapter", "DECLINE")}
    assert not any(e.event_type == "REACTION_RESOLVED" and e.actor_id == ME for e in engine.events)
    assert me.resources["resource:core.stamina"] == stamina and me.reaction_available
    # A passive resource gain (Heavy-Gold Pulse from the hostile damage) is no reaction and raises no prompt.
    assert me.resources[PULSE] == 1
    # The next attack is its own question: the answers given for the last one are not reused.
    _foe_turn(engine)
    again = _foe_attack(engine)
    needed = _play(service, engine, again, answers)
    assert needed is not None and (needed.context.checkpoint, ME, needed.context.reaction_source_id) not in answers


def test_the_table_prompt_names_the_triggering_action_and_the_damage(tmp_path):
    service, engine = _fight(tmp_path)
    intent = _foe_attack(engine)
    attack_name = next(engine.action_catalog[c.source_definition_id].display_name for c in engine.legal_candidates()
                       if c.candidate_id == intent.candidate_id)
    _answers, asked = _ask_all(service, engine, intent, lambda _ctx: "DECLINE")
    table = TabletopService(service, tmp_path)
    table._names_for("match:ask-binding", engine)
    declared, damage = (table._reaction_prompt("match:ask-binding", ctx.model_dump(mode="json", by_alias=True), engine=engine) for ctx in asked)
    assert declared["reaction"] == "Flowing Response" and attack_name in declared["trigger"] and declared["action"] == attack_name
    assert damage["reaction"] == "Stamina Guard" and damage["action"] == attack_name
    assert "is about to take" in damage["trigger"] and attack_name in damage["trigger"]
    assert "is about to take damage" not in damage["trigger"]
    assert damage["context"] == {"checkpoint": asked[1].checkpoint, "reactor_id": ME, "reaction_source_id": GUARD}
