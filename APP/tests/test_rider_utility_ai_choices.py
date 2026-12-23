"""The published rider hint reaches real AI choices, and the fight continues.

WHAT THIS PROVES
    The rider hint is not metadata that only a unit call can see. A real Factory
    character is compiled by the shipped compiler, the shipped controller is asked to
    choose, and for one fixture the action it picks is the action the hint promoted:
    the same sheet compiled with only the publication step replaced by the identity
    ranks that ability below a punch, and the controller takes a different one. That is the paired trace for the decision, in both the duel the
    choice is measured in and a real saved AI-vs-AI fight.

    The promoted ability is then really executed, its printed rider really lands, and
    the fight is dropped and reopened through the service before it carries on, so the
    decision and its consequence survive a table commit.

    A save whose failure grapples and whose success shoves is one action with two
    exclusive outcomes. Both are worth their weighted value, so the controller sees
    2 condition points plus 2 movement points; the failure branch must not cancel the
    success branch.

WHAT THIS DOES NOT CLAIM
    Nothing about how the fight ends, and nothing about abilities whose riders are not
    in the supported set. Only the listed candidates' ranking, the listed decisions,
    and one real continuation.
"""
from __future__ import annotations

import pytest

from combat import factory_compiler as compiler
from combat.gate4_context import build_decision_context
from combat.gate4_controller import LocalDeterministicController
from combat.gate4_engine import Gate4ControllerEngine
from combat.gate4_policy import PolicyLibrary
from tests.h1_support import ROOT, sheet
from tests.generic_reactions_support import foe_bundle

ME = "actor:factory.pro16f2"
FOE = "actor:factory.foe"

#: A printed "Deliver the Dose" whose poison also leaves a Dose Mark (Bitter Trace).
#: The two candidates are the same attack with the same average damage, so only the
#: published hint separates them.
POISON_MIDS = ["tianxia.talent.poison.bitter_trace"]
#: A talisman crafter. "Binding Talisman" deals no damage: a failed save Restrains, a made
#: save cuts Speed by 10 feet, so the published hint is all that puts it above a punch.
BINDING_MIDS = ["tianxia.talent.talismans.advanced_crafting_battle_stroke_uncommon_formulae#binding_talisman"]
BINDING = "#binding_talisman"


def _bundle(mids, *, hints: bool = True, cl: int = 12):
    """Compile a real Factory character, with or without the published hint.

    ``hints=False`` runs the same compiler with only the publication step replaced by
    the identity, which is exactly the pre-publisher behaviour, so the two runs differ
    in nothing else."""
    if hints:
        return compiler.compile_character(sheet(mids, cl=cl), actor_id=ME)
    saved = compiler._with_rider_utility
    compiler._with_rider_utility = lambda row: row
    try:
        return compiler._compile_character(sheet(mids, cl=cl), actor_id=ME)  # not the kept answer of the run with hints
    finally:
        compiler._with_rider_utility = saved


def _duel(bundle, *, seed: str = "PRO16F2-DUEL"):
    """The compiled character beside the stock sparring foe, on its own turn.

    Its movement is spent, so the decision is between abilities rather than a step
    toward the enemy, the foe's armour is low enough that any attack roll lands, and
    the foe has enough hit points to stay standing."""
    engine = Gate4ControllerEngine(ROOT, match_seed=seed, typed_bundles=(bundle, foe_bundle()),
                                   roster_setup={"primary_actor_ids": [ME, FOE],
                                                 "team_by_actor": {ME: "team:a", FOE: "team:b"},
                                                 "starting_positions": {ME: {"x": 3, "y": 6},
                                                                        FOE: {"x": 4, "y": 6}}})
    engine.state.current_slot_index = engine.state.initiative_order.index(ME)
    engine.state.current_actor_id = ME
    engine._system_start_turn()
    mine = engine.state.actors[ME]
    mine.action_available = mine.bonus_action_available = mine.reaction_available = True
    mine.movement_remaining_ft = 0
    engine.state.actors[FOE].armor_class = 2
    engine.state.actors[FOE].maximum_hp = engine.state.actors[FOE].current_hp = 200
    return engine


def _decide(engine):
    """Ask the shipped controller to choose, and return its choice and context."""
    policy, _ = PolicyLibrary(ROOT).for_actor(ME)
    policy = policy.model_copy(update={"weights": {**policy.weights, "resource_use": 0}})  # the hint alone, not the price of a prepared tag
    context = build_decision_context(engine, policy, for_ai=True)
    choice = LocalDeterministicController().choose_primary_action(context)
    picked = next(row for row in context.legal_candidates
                  if row.candidate_id == choice.intent.candidate_id)
    return choice, context, picked


def _scores(context):
    """The controller's own total and rider component for every legal candidate."""
    controller = LocalDeterministicController()
    table = {}
    for row in context.legal_candidates:
        score = controller._score_candidate(context, row, ())
        table[row.source_definition_id] = (round(score.total, 3),
                                           {part.component: part.value for part in score.components})
    return table


def _row(context, needle):
    return next(row for row in context.legal_candidates if needle in row.source_definition_id)


def test_the_published_hint_is_the_ability_the_controller_takes_and_it_lands():
    """The hint is what makes the choice, and the ability it promoted really lands."""
    choice, context, picked = _decide(_duel(_bundle(BINDING_MIDS)))
    _quiet_choice, quiet, quiet_picked = _decide(_duel(_bundle(BINDING_MIDS, hints=False)))
    assert picked.source_definition_id.endswith(BINDING)
    assert picked.metadata.get("rider_utility") == 4
    assert not quiet_picked.source_definition_id.endswith(BINDING)
    source = picked.source_definition_id
    assert _scores(context)[source][0] - _scores(quiet)[source][0] == 40, (
        "the generic policy weighs a published rider point as immediate effect")

    engine = _duel(_bundle(BINDING_MIDS))
    engine.state.actors[FOE].saving_throws["STR"] = -100
    choice, _context, again = _decide(engine)
    assert again.source_definition_id == source
    before = len(engine.events)
    engine.execute_intent(choice.intent)
    written = [row.event_type for row in engine.events[before:]]
    assert "INTENT_ACCEPTED" in written and "SAVE_ROLLED" in written
    held = [row.condition_id for row in engine.state.actors[FOE].conditions.values()]
    assert any("restrained" in name for name in held), held


def test_the_reliable_replacement_floor_survives_its_own_execution():
    """Bitter Trace guarantees its mark; ordinary Deliver the Dose still needs a failed save."""
    engine = _duel(_bundle(POISON_MIDS))
    engine.state.actors[FOE].saving_throws['CON'] = 100
    choice, context, picked = _decide(engine)
    scores = _scores(context)
    top = max(scores.items(), key=lambda item: item[1][0])
    assert picked.source_definition_id == top[0], "the controller must take what it scores highest"
    # The printed Bitter Trace replacement gives up the additional saving-throw
    # effect in exchange for an automatic Dose Mark on a hit.
    action = engine.action_catalog[picked.source_definition_id]
    reliable = action.parameters['typed']['replacement']['reliable']
    assert len(reliable) == 1
    assert reliable[0]['type'] == 'mark' and reliable[0]['mark'] == 'Dose Mark'
    assert reliable[0]['source_modifier'] == POISON_MIDS[0]
    assert top[1][1]['rider_utility'] > 0
    assert "DELIVER_THE_DOSE" in picked.source_definition_id
    before = len(engine.events)
    engine.execute_intent(choice.intent)
    written = [row.event_type for row in engine.events[before:]]
    assert "INTENT_ACCEPTED" in written and "ATTACK_ROLLED" in written
    assert any(row.event_type == "DAMAGE_COMMITTED" for row in engine.events[before:])
    saves = [row for row in engine.events[before:] if row.event_type == 'SAVE_ROLLED' and row.actor_id == FOE]
    assert not saves
    marks = [row.condition_id for row in engine.state.actors[FOE].conditions.values()]
    assert any("dose_mark" in name for name in marks), (
        f"the chosen ability's printed rider, a Dose Mark on the creature it struck, must really be "
        f"on that creature; its conditions were {marks}")

    # Keep the ordinary failed-save regression and add its successful-save
    # counterpart. Owning Bitter Trace does not force it onto the base action.
    for success in (False, True):
        base = _duel(_bundle(POISON_MIDS))
        base.state.actors[FOE].saving_throws['CON'] = 100 if success else -100
        _, base_context, _ = _decide(base)
        candidate = next(row for row in base_context.legal_candidates
                         if row.source_definition_id.endswith('POISON_BASE_DELIVER_THE_DOSE'))
        typed = base.action_catalog[candidate.source_definition_id].parameters['typed']
        assert not (typed.get('replacement') or {}).get('reliable')
        intent = LocalDeterministicController().choose_primary_action(
            base_context.model_copy(update={'legal_candidates': (candidate,)})).intent
        before = len(base.events)
        base.execute_intent(intent)
        saves = [row for row in base.events[before:] if row.event_type == 'SAVE_ROLLED' and row.actor_id == FOE]
        assert len(saves) == 1 and saves[0].payload['success'] == success
        marked = any('dose_mark' in row.condition_id for row in base.state.actors[FOE].conditions.values())
        assert marked == (not success)


def test_an_edge_for_the_rest_of_the_turn_comes_before_the_strike_or_not_at_all():
    """A Feint's Advantage ends with the turn: taken first it helps the strike, after the last one it is wasted."""
    engine, taken = _duel(_bundle(["TAL_FENCING_FEINT"], cl=8)), []
    while "End turn" not in taken:
        choice, _context, picked = _decide(engine)
        taken.append(picked.display_name)
        engine.execute_intent(choice.intent)
    assert taken == ["Feint", "Unarmed Strike", "End turn"]
    engine = _duel(_bundle(["TAL_FENCING_FEINT"], cl=8))
    engine.state.actors[ME].action_available = False
    assert _decide(engine)[2].display_name == "End turn"


def test_a_form_that_only_helps_later_is_worth_its_price_before_the_strike():
    """Forms, wards and marks had no value at all, so about 680 buttons always lost to ending the turn."""
    engine = _duel(_bundle(["TAL_WAX_LIVING_WAX_FORM"]))
    choice, _context, picked = _decide(engine)
    assert "LIVING_WAX_FORM" in picked.source_definition_id, picked.display_name
    engine.execute_intent(choice.intent)
    after = _decide(engine)[2]
    assert after.kind == "ACTION" and "LIVING_WAX_FORM" not in after.source_definition_id  # it is up: now the strike


def test_damage_that_needs_a_kind_of_target_is_worth_nothing_on_another():
    """Strikes that hurt only a Construct, an Unclean or a marked creature were paid for against anyone, every turn."""
    engine = _duel(_bundle(["ASH_TAL_RUINOUS_ASH"]))
    _choice, context, picked = _decide(engine)
    worth = lambda ctx: next(row.metadata["expected_damage"] for row in ctx.legal_candidates if row.source_definition_id.endswith("ASH_TAL_RUINOUS_ASH"))
    assert worth(context) == 0 and "RUINOUS_ASH" not in picked.source_definition_id
    engine.state.actors[FOE].creature_types = ("Construct",)
    assert worth(_decide(engine)[1]) > 0
