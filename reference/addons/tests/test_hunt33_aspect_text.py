"""Beast Form explanations at the real turn-boundary table pause and reload."""
import pytest

from combat.ext.beast_aspects import PREFIX, ASPECTS, active, aspect_decision_text
from combat.gate5_service import CombatService
from tests.test_lock2_persistence import act
from tests.test_tabletop_hunt6 import table_fight, LEFT


def finish_setup(combat, table, mid):
    """Answer the real fight-setup queue (Chimera's three-Aspect choice) and prove it was consumed."""
    if combat._load_session(mid).engine.state.setup_tasks:
        from tests.worker2_support import settle
        candidate = combat._load_session(mid).engine.legal_candidates()[0]
        settle(table, mid, candidate.candidate_id,
               picks={'choice:needle.chimera_initial': ['Tiger', 'Crane', 'Serpent'],
                      'choice:needle.beast_aspects': ['Tiger', 'Crane', 'Serpent']})
        assert not combat._load_session(mid).engine.state.setup_tasks


@pytest.mark.parametrize("feature,count", [("beast_scripture_initiate", 1),
                                         ("paired_beast_body", 2),
                                         ("chimera_meridian_network", 3)])
def test_aspect_turn_prompt_explains_options_and_commits_reload(tmp_path, feature, count):
    ids = [PREFIX + "beast_scripture_initiate"]
    if feature != "beast_scripture_initiate":
        ids.append(PREFIX + feature)
    combat, table, mid = table_fight(tmp_path, ids, ask=True, ally_talents=[])
    finish_setup(combat, table, mid)
    # End a complete round: the real start-turn hook must ask the manual owner.
    saw_swap = False
    for _ in range(4):
        state = table.state(mid)
        menu = state["menu"]
        args = (mid, menu["end_turn"], menu["decision_id"], menu["state_version"], state["last_sequence"])
        answers = []
        result = table.act(*args, answers)
        while result["status"] == "REACTION_REQUIRED" and result["reaction"]["context"]["reaction_source_id"] != "choice:needle.beast_aspects":
            swap = result["reaction"]
            if swap["context"]["reaction_source_id"] == "choice:needle.chimera_opposition":
                answers.append({**swap["context"], "selection": "USE", "option_ids": ["GENUINE"]})
                result = table.act(*args, answers)
                continue
            # Chimera also offers a separate optional replacement after a foe's turn.
            assert swap["context"]["reaction_source_id"] == "choice:needle.chimera_swap"
            saw_swap = True
            assert "Replace one active Beast Form" in swap["summary"]
            assert all(o["description"] for o in swap["choice"]["options"])
            answers.append({**swap["context"], "selection": "DECLINE"})
            result = table.act(*args, answers)
        if result["status"] == "REACTION_REQUIRED":
            break
        assert result["status"] == "COMMITTED"
    assert result["status"] == "REACTION_REQUIRED"
    assert saw_swap == (count == 3)
    prompt = result["reaction"]
    assert prompt["context"]["reactor_id"] == LEFT
    assert "Beast Forms" in prompt["summary"] and "Left" in prompt["summary"]
    assert "start of your next turn" in prompt["summary"]
    # The pinned Bible states the Form rules once, above the features that point at them: the prompt shows both.
    assert "choose one known Form to be active until the start of your next turn" in prompt["rules"]
    assert "Once per turn on a hit, additional damage equal to Proficiency Bonus" in prompt["rules"]
    assert prompt["rules"].index("choose one known Form") < prompt["rules"].index("use the Form rules above")
    assert "Aspect" not in prompt["rules"]
    assert prompt["cost"] == "No action or Stamina cost"
    expected = {"Tiger": "Proficiency Bonus", "Crane": "10 feet", "Serpent": "unarmed reach",
                "Ox": "one size larger", "Turtle": "+1 Armor Class", "Wolf": "conscious ally",
                "Ape": "Grapples and Shoves", "Falcon": "thrown weapons"}
    options = prompt["choice"]["options"]
    assert {o["id"] for o in options} == set(ASPECTS if count == 3 else ASPECTS[:count + 2])
    for option in options:
        text = option["description"]
        assert expected[option["id"]] in text
        assert "start of your next turn" in text and "No action or Stamina cost" in text
        assert "actor:" not in text and "beast_aspect_" not in text
    before = combat._load_session(mid).engine.state.model_dump(mode="json")
    assert table.act(*args, answers)["reaction"] == prompt
    assert combat._load_session(mid).engine.state.model_dump(mode="json") == before
    picks = [o["id"] for o in options][-count:]
    answer = {**prompt["context"], "selection": "USE", "option_ids": picks}
    assert table.act(*args, [*answers, answer])["status"] == "COMMITTED"
    loaded = CombatService(combat.source_root, tmp_path)._load_session(mid)
    actor = loaded.engine.state.actors[LEFT]
    assert set(active(loaded.engine, actor)) == set(picks)
    pills = {condition.data["name"]: condition.data["label"] for condition in actor.conditions.values()
             if (condition.data or {}).get("name", "").startswith("beast_aspect_")}
    assert pills == {f"beast_aspect_{name.lower()}": f"{name} Form" for name in picks}
    assert loaded.verify()["status"] == loaded.mechanical.replay()["status"] == "PASS"


@pytest.mark.parametrize("choice,options,phrase", [
    ("chimera_swap", ["Tiger>Turtle"], "End your Tiger Form and activate Turtle"),
    ("sovereign_end", ["Falcon", "Ox", "Ape"], "Activate Falcon"),
])
def test_other_aspect_selectors_explain_replacement_and_free_cost(tmp_path, choice, options, phrase):
    combat, table, mid = table_fight(tmp_path, [PREFIX + "beast_scripture_initiate", PREFIX + "chimera_meridian_network"],
                                 ask=True, ally_talents=[])
    finish_setup(combat, table, mid)
    engine = combat._load_session(mid).engine
    context = {"reaction_source_id": "choice:needle." + choice, "reactor_id": LEFT,
               "extension_choice": {"option_ids": options}}
    text = aspect_decision_text(engine, context, {})
    assert phrase in text["option_descriptions"][options[0]]
    assert "No action or Stamina cost" in text["cost"]
    assert ("next legal beast form selection or replacement" if choice == "chimera_swap" else
            "start of your next turn") in text["summary"]
    assert aspect_decision_text(engine, {**context, "reactor_id": "missing"}, {}) is None
    assert aspect_decision_text(engine, {**context, "reaction_source_id": "choice:unrelated"}, {}) is None
    engine.typed_passive_rows[LEFT] = []
    assert aspect_decision_text(engine, context, {}) is None
