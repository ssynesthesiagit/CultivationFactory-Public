"""CLICKSTATE1: click play and engine play decide one placement question on different states.

The square for a placed area is recommended by combat/placement_menu.search. It is
scored once when the table builds the action menu (annotate) and, for a table
action, again inside the placement checkpoint (resolve) after INTENT_ACCEPTED.
Both moments are the same board - INTENT_ACCEPTED changes no creature, resource
or zone - but a candidate id is a hash of the decision identity (decision_id and
state_version), so ranking tied squares by candidate id ordered the same tied
squares differently at the two moments: the AI aimed a zone at y=7 in one path
and y=6 in the other. The tie-break is now the square itself, so both paths
recommend the same square for the same board.
"""
from pathlib import Path

from combat.gate4_context import build_decision_context, build_reaction_context
from combat.gate4_controller import LocalDeterministicController
from combat.gate4_persistence import Gate4Persistence
from combat.gate4_policy import PolicyLibrary
from combat.gate5_service import CombatService
from combat.tabletop_service import TabletopService

ROOT = Path(__file__).resolve().parents[1]
SEED = "LOCK5-B"


def _start(root):
    session = Gate4Persistence(ROOT, root).create_match(match_seed=SEED, maximum_rounds=3)
    return session, session.match_id


def _first_commit_intent(root, match_id):
    rows, _ = CombatService(ROOT, root)._load_session(match_id).store.read_journal()
    return next(row["intent"] for row in rows if row["record_type"] == "COMMIT")


def _engine_play(root):
    """Play one action straight through the engine, the AI answering its own prompts."""
    session, match_id = _start(root)
    controller, policies = LocalDeterministicController(), PolicyLibrary(ROOT)

    def react(request):
        policy, _ = policies.for_actor(request["reactor_id"])
        choice = controller.choose_reaction(build_reaction_context(session.engine, policy, request))
        return choice.decision, choice.record.model_dump(mode="json")

    policy, _ = policies.for_actor(session.engine.state.current_actor_id)
    context = build_decision_context(session.engine, policy, for_ai=True)
    choice = controller.choose_primary_action(context)
    source = next(c.source_definition_id for c in context.legal_candidates
                  if c.candidate_id == choice.intent.candidate_id)
    session.submit_intent(choice.intent, primary_decision_record=choice.record, reaction_provider=react)
    return _first_commit_intent(root, match_id), source


def _click_play(root, source_definition_id):
    """Play the same action through the table, answering each prompt as the AI would."""
    _, match_id = _start(root)
    service = CombatService(ROOT, root)
    table = TabletopService(service, root)
    state = table.state(match_id)
    menu = state["menu"]
    # The table's menu is a projection: a placement row is one placeholder
    # "choose a square" option whose candidate id is not one of the engine's
    # native per-square ids, so the option is taken from the menu itself.
    group = next(group for group in menu["actions"] if group["source_definition_id"] == source_definition_id)
    candidate_id = group["options"][0]["candidate_id"]
    answers = []
    for _ in range(20):
        result = table.act(match_id, candidate_id, menu["decision_id"],
                           menu["state_version"], state["last_sequence"], answers)
        if result["status"] == "COMMITTED":
            break
        assert result["status"] == "REACTION_REQUIRED", result
        prompt = result["reaction"]
        choice = prompt.get("choice") or {}
        options = choice.get("preferred") or [option["id"] for option in choice.get("options") or []]
        answers.append({**prompt["context"],
                        "selection": "USE" if options else "DECLINE",
                        "option_ids": options[:choice.get("maximum", 1)] if options else []})
    else:
        raise AssertionError("the table action never committed")
    return _first_commit_intent(root, match_id)


def test_click_and_engine_place_the_zone_on_the_same_square(tmp_path):
    engine_root, click_root = tmp_path / "engine", tmp_path / "click"
    engine_root.mkdir()
    click_root.mkdir()
    engine_intent, source = _engine_play(engine_root)
    engine_aim = engine_intent.get("placement_destination")
    assert engine_aim, "the stock fight's first action must be a placement"
    click_intent = _click_play(click_root, source)
    assert click_intent.get("placement_destination") == engine_aim
