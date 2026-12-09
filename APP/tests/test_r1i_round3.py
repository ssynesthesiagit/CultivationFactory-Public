"""Shared reaction-prompt loop for rider table tests.

The Arc geometry / pre-hit Charge / allied-menu rider regressions that
used to live in this module were archived to reference/addons/tests/ with
their STRIPALL-removed Lightning and fencing add-ons: the choice ids they
await (choice:needle.arc, choice:needle.footwork, Lightning Chains) have no
live producer in APP/combat or APP/authority. ``resolve`` and the
re-exported ``reload`` stay because other rider table modules import them
from here (test_auto138_ink, test_c12_kind_recipients, test_c16_shelter_grove,
test_mgr_t14_barrier_ward, test_mgr_t14_ink_base_actions, test_solauto_ink2,
test_sph_monkey_style_r2).
"""
from tests.r1i_service_support import reload as reload


def resolve(combat, mid, send, cid, picks, *, auto=False):
    before = combat._load_session(mid).engine.state.model_dump(mode="json")
    answers, prompts = [], []
    for _ in range(16):
        result = send(cid, answers, auto=auto)
        if result["status"] == "COMMITTED":
            return before, prompts
        assert result["status"] == "REACTION_REQUIRED", result
        p = result["reaction"]
        prompts.append(p)
        assert combat._load_session(mid).engine.state.model_dump(mode="json") == before
        assert send(cid, answers, auto=auto)["reaction"] == p
        picked = picks.get(p["context"]["reaction_source_id"])
        if picked == "$first":
            picked = p["choice"]["options"][0]["id"]
        answer = {**p["context"], "selection": "USE" if picked else "DECLINE"}
        if picked:
            assert picked in [o["id"] for o in p["choice"]["options"]], p
            answer["option_ids"] = [picked]
        answers.append(answer)
    raise AssertionError("too many prompts")
