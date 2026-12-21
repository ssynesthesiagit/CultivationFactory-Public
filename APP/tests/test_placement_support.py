"""The strict setup helper must not conceal unrelated table prompts."""
import json
import zipfile
from pathlib import Path

import pytest

from combat.gate4_context import build_decision_context, build_reaction_context
from combat.gate4_controller import LocalDeterministicController
from combat.gate4_policy import PolicyLibrary
from combat.gate5_service import FACTORY_ACTOR_PREFIX, CombatService
from combat.tabletop_service import TabletopService
from tests.factory_character_support import SHEET
from tests.placement_support import PLACEMENT_SQUARE, act_with_square

ROOT = Path(__file__).resolve().parents[1]
SEED = "LOCK5-B"
EARTHBIND_LINE = "tianxia.talent.earth.earthbind_line_sink_the_wheel_rut_foundation"  # a placed line
PLACING_SHEET = {**SHEET, "aspects_and_talents": {"aspect_record_ids": ["tianxia.aspect.earth"],
                                                  "learned_talent_record_ids": [EARTHBIND_LINE]}}



STATE = {"menu": {"actor_id": "actor:owner", "decision_id": "decision:1", "state_version": 7},
         "last_sequence": 12}


def pending(source=PLACEMENT_SQUARE, reactor="actor:owner"):
    return {"status": "REACTION_REQUIRED", "reaction": {
        "context": {"reaction_source_id": source, "reactor_id": reactor,
                    "checkpoint": "placement:intent:gate5:1"},
        "choice": {"options": [{"id": "cell:1,2,0"}, {"id": "cell:3,4,2"}]},
    }}


class ScriptedTable:
    def __init__(self, *responses):
        self.responses = iter(responses)
        self.calls = []

    def act(self, *request):
        self.calls.append(request)
        return next(self.responses)


@pytest.mark.parametrize("square,selected,final", [
    (None, "cell:1,2,0", {"status": "COMMITTED"}),
    ((3, 4, 2), "cell:3,4,2", pending("choice:pay")),
    ((1, 2, 0), "cell:1,2,0", pending()),
])
def test_act_with_square_answers_once_and_returns_the_next_response(square, selected, final):
    prompt = pending()
    table = ScriptedTable(prompt, final)
    assert act_with_square(table, "match:1", STATE, "candidate:1", square=square) is final
    request = ("match:1", "candidate:1", "decision:1", 7, 12)
    assert table.calls == [request, (*request, [{
        **prompt["reaction"]["context"], "selection": "USE", "option_ids": [selected],
    }])]


@pytest.mark.parametrize("response", [
    {"status": "COMMITTED"},
    pending(reactor="actor:other"),
    pending("reaction:opportunity_attack"),
    pending("choice:consent"),
    pending("choice:pay"),
])
def test_act_with_square_leaves_nonplacement_and_other_actors_prompts_visible(response):
    table = ScriptedTable(response)
    assert act_with_square(table, "match:1", STATE, "candidate:1") is response
    assert len(table.calls) == 1


def test_act_with_square_rejects_an_unoffered_square():
    table = ScriptedTable(pending())
    with pytest.raises(AssertionError):
        act_with_square(table, "match:1", STATE, "candidate:1", square=(9, 9, 0))
    assert len(table.calls) == 1


def _start(root):
    """An ordinary Factory fight: two finished characters that can each lay down an Earthbind Line."""
    for project in ("left", "right"):
        folder = root / "portable_characters" / project
        folder.mkdir(parents=True)
        with zipfile.ZipFile(folder / "current.zip", "w") as archive:
            archive.writestr("Tianxia_Owner_Character_Sheet_v1.json", json.dumps(PLACING_SHEET))
    view = CombatService(ROOT, root).create_factory_match(
        project_ids=["left"], opponent_actor_ids=[FACTORY_ACTOR_PREFIX + "right"], match_seed=SEED, maximum_rounds=3)
    return view["match_id"]


def _first_commit_intent(root, match_id):
    rows, _ = CombatService(ROOT, root)._load_session(match_id).store.read_journal()
    return next(row["intent"] for row in rows if row["record_type"] == "COMMIT")


def _engine_play(root):
    """Play one action straight through the engine, the AI answering its own prompts."""
    match_id = _start(root)
    session = CombatService(ROOT, root)._load_session(match_id)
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
    match_id = _start(root)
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
    """CLICKSTATE1: the table and the engine aim a placed zone at the same square.
    The square is ranked when the menu is built and again at the placement checkpoint,
    on the same board; ties break by the square, not by a state-dependent candidate id."""
    engine_root, click_root = tmp_path / "engine", tmp_path / "click"
    engine_root.mkdir()
    click_root.mkdir()
    engine_intent, source = _engine_play(engine_root)
    engine_aim = engine_intent.get("placement_destination")
    assert engine_aim, "the first fighter's first action must be a placement"
    click_intent = _click_play(click_root, source)
    assert click_intent.get("placement_destination") == engine_aim
