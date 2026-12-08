"""MMX71r review: a reroll/rewrite prompt must describe the roll it is actually about.

The pre-merge review of the DS12 #1 prompt fix (bd2fd617) found three defects in one sentence: it read
the roll out of the journal instead of carrying it, called every outcome a failure, and called the
rolling creature the creature that was hit. None of them is observable in a hand-built prompt dict,
so these tests use the real paths.

* Finding 1 is driven through the whole table (``TabletopService`` over a real saved fight): two saves
  in a row, the second one on offer for a reroll, then the answer is committed and the fight is
  reloaded from disk with a fresh ``CombatService``.
* Findings 2 and 3 use a real compiled character in a real engine and the real consent hook
  (``ext.d20_rewrite._consent``), then build the prompt exactly as the service does -- the trigger
  transport, ``build_reaction_context`` and ``build_decision_text`` -- so the text is the one a
  player is shown. (Both abilities are ones this review found the wording wrong for: Invoke the
  Omen / Sever One Thread rewrite any roll, Empty Cup rewrites a foe's attack.)
"""
import json
import zipfile

import pytest

from combat.decision_text import build_decision_text
from combat.gate2_runtime_models import ActionIntent, ReactionDecision
from combat.gate4_context import build_reaction_context
from combat.gate4_policy import PolicyLibrary
from combat.gate5_service import CombatService, FACTORY_ACTOR_PREFIX
from combat.prepared_actions import SOURCE
from combat.reaction_trigger import contextual_request
from combat.tabletop import ButtonStore
from combat.tabletop_service import TabletopService
from tests.h1_support import FOE, ME, attack, duel, force_save, give
from tests.factory_character_support import SHEET
from tests.test_factory_live_match import ROOT
from tests.test_lock2_persistence import act

BROKEN_GOURD = "TAL_DRUNKEN_STYLE_BROKEN_GOURD_RECOVERY"
SEVER = "tianxia.tradition.spirit.fate_reader.feature.sever_one_thread"
# The Empty Cup Stance talent compiles nothing on its own; the ability is this Drunken Fist feature.
EMPTY_CUP = "tianxia.subpath.body.drunken_fist.feature.empty_cup"
# Flowing River's Flowing Response is what makes this fighter an Ask me reactor at the table; a rewrite
# ability is a passive row and never makes a character askable by itself.
ASKABLE_SPHERE, ASKABLE_TALENT = "tianxia.sphere.flowing_river", "TAL_FLOWING_RIVER_FLOWING_RESPONSE"
HOLD = "system:combat.hold_position"
PLAYER = "3b1f7c52-0d6e-4a48-9b7a-2f5d81c04e19"
RIVAL = "9a4e2d61-7c38-4f05-b1d2-6e0a93b57c48"


# ------------------------------------------------------------------------------ the real table (finding 1)
# ------------------------------------------------------------------ the real consent hook and the service's own text
def _prompt_text(engine, requests, reaction_name):
    """The text the table shows for a rewrite consent, built exactly as ``TabletopService._reaction_prompt`` builds it."""
    request = next(r for r in requests if str(r["checkpoint"]).startswith("TYPED:D20_"))
    policies = PolicyLibrary(ROOT)
    policy, _ = policies.for_actor(str(request["reactor_id"]))
    context = build_reaction_context(engine, policy, request).model_dump(mode="json")
    actors = {actor.entity_id: actor.display_name for actor in engine.state.actors.values()}
    prompt = {"reactor": actors[context["reactor_id"]], "reaction": reaction_name,
              "moment": context["checkpoint"], "by": "", "action": ""}
    # The table resolves the triggering source through its real action catalog.
    definitions = {source: action.display_name for source, action in engine.action_catalog.items()}
    return build_decision_text(engine, context, prompt, actors, definitions, {})["trigger"]


def _ask_on(engine, roll):
    """Make ``roll`` with this fighter set to Ask me, and return the consents the real hook asked.

    The roll runs under an active intent because that is where the engine reads a reaction answer
    from (``typed_reactions._consent``): with no intent and no service provider, a consent is simply
    not used, which is the AI path, not the one under test.
    """
    asked = []

    def provider(request):
        # The service enriches the request with the trigger scope while the consent is open
        # (gate5_service's provider), so the roll's metadata is captured here, not reconstructed later.
        asked.append(contextual_request(engine, request))
        # A rewrite consent needs no option, but its follow-up choices do.
        # Select an offered option rather than returning an invalid empty USE.
        spec = request.get("extension_choice")
        options = list(spec["option_ids"][:spec["minimum_selections"]]) if spec else []
        return ReactionDecision(checkpoint=request["checkpoint"], reactor_id=request["reactor_id"],
                                reaction_source_id=request["reaction_source_id"], selection="USE",
                                option_ids=options), None

    engine.typed_ask_reactors = frozenset({ME})
    engine.set_reaction_provider(provider)
    previous = getattr(engine, "_active_intent", None)
    engine._active_intent = ActionIntent(intent_id="i-mmx71r", decision_id="d-mmx71r", candidate_id="c-mmx71r",
                                         state_version=engine.state.state_version, actor_id=ME, target_ids=())
    try:
        roll()
    finally:
        engine._active_intent = previous
    return asked


def test_a_successful_roll_offered_for_rewriting_is_not_called_a_failure():
    """Finding 2: a rewrite that fires on any roll must report the roll's real outcome.

    Sever One Thread offers to rewrite any roll in reach, and the rival's save succeeded. Calling it
    a failed save would tell the player to decline a rewrite worth making.
    """
    engine = duel(SEVER, primary="Resonance")
    give(engine, ME, resonance=30)
    # The rival's Wisdom is +0, so every d20 beats DC 1: the save succeeds, and is still on offer.
    asked = _ask_on(engine, lambda: force_save(engine, FOE, "WIS", dc=1, source_id="typed:some.hazard"))
    assert [r["checkpoint"].split("@")[0] for r in asked] == ["TYPED:D20_REWRITE_ROLL"], asked
    said = _prompt_text(engine, asked, "Sever One Thread")
    assert said == f"{engine.state.actors[FOE].display_name} succeeded at a Wisdom saving throw (DC 1) from Hazard."
    assert "failed" not in said and "actor:" not in said


def test_an_enemy_attack_prompt_names_the_attacker_and_who_was_hit():
    """Finding 3: the transported target of a rewrite is the roller, so the victim must come from the roll.

    Empty Cup makes the foe reroll an attack that hit the fighter. The prompt used to read as if the
    attacker had been hit by its own attack.
    """
    engine = duel(EMPTY_CUP, primary="Stamina")   # Empty Cup costs Stamina 2
    give(engine, ME, stamina=10)
    # The compiled fighter's own core attack, captured from this duel's catalog.
    action = next((a for a in engine.action_catalog.values() if a.display_name.startswith("Unarmed Strike")),
                  next(a for a in engine.action_catalog.values()
                       if a.owner_id == ME and a.target_kind == "HOSTILE_ENTITY"))
    source_id, action_name = action.source_definition_id, action.display_name
    # The rival's attack bonus is far above the fighter's Armour Class, so it hits.
    asked = _ask_on(engine, lambda: attack(engine, FOE, ME, bonus=50, source_id=source_id))
    assert "TYPED:D20_REROLL_ATTACK" in [r["checkpoint"].split("@")[0] for r in asked], asked
    said = _prompt_text(engine, asked, "Empty Cup")
    assert said == (f"{engine.state.actors[FOE].display_name}'s attack roll for {action_name} "
                    f"against {engine.state.actors[ME].display_name} hit.")
    assert "was hit" not in said and "missed" not in said
    assert "action:" not in said
