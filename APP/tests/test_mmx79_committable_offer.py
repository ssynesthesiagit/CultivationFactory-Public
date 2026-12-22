"""Hunt 90 / MMX79, updated by PERFCLICK1: an offered button must always be committable.

The table plays the action once, on the live session.
An uncovered manual reaction checkpoint pauses the one live play; the session
layer discards that transaction's uncommitted PREPARE, so the 409 changes
nothing, a reload cannot complete the action with controller-chosen reactions,
and resubmitting the same action with the answer (which recomputes the same
transaction id) commits cleanly and reloads
(test_a_commit_that_pauses_for_a_manual_reaction_commits_nothing).

Table level, through TabletopService.act exactly as the tabletop client drives it,
plus direct service commits for the play-count and pause pins.
"""
import pytest

from combat.gate5_service import CombatService, CombatServiceError
from tests.h1_support import ROOT
from tests.hunt19_support import fight


def _payload(candidate):
    payload = {k: getattr(candidate, k, None) for k in
               ("candidate_id", "decision_id", "state_version", "actor_id",
                "target_ids", "destination", "option_ids")}
    payload["target_ids"] = list(payload["target_ids"] or [])
    payload["option_ids"] = list(payload["option_ids"] or [])
    return payload


def _answer_for(context):
    """One supplied reaction answer for a 409 reaction context, as the table builds it:
    decline a choice that may be passed; answer a required choice with its preferred
    (else first) legal options."""
    choice = context.get("extension_choice") or {}
    required = bool((context.get("choice_trigger") or {}).get("required")) or choice.get("allow_decline") is False
    options = list(choice.get("option_ids") or context.get("legal_option_ids") or [])
    answer = {"checkpoint": context["checkpoint"], "reactor_id": context["reactor_id"],
              "reaction_source_id": context["reaction_source_id"]}
    if required and options:
        preferred = [o for o in choice.get("preferred_option_ids") or () if o in options]
        picked = []
        for option in [*preferred, *options]:
            if option not in picked:
                picked.append(option)
            if len(picked) >= (choice.get("minimum_selections") or 1):
                break
        return {**answer, "selection": "USE", "option_ids": picked}
    return {**answer, "selection": "DECLINE"}


def test_a_commit_that_pauses_for_a_manual_reaction_commits_nothing(tmp_path):
    """An uncovered manual checkpoint on the one live play answers 409
    COMBAT_REACTION_DECISION_REQUIRED and commits nothing: a reload shows the
    pre-action state (the paused transaction left no PREPARE for recovery to
    complete with controller reactions) and the replay passes. Resubmitting
    the SAME action with the answer then commits: the retry recomputes the
    paused attempt's transaction id, so a journal trace of the pause would
    make the retry's PREPARE a duplicate and the fight unloadable.

    The yard carries Crushing Field so the pause is structural: choosing its
    square is a manual checkpoint on the first turn, with no dice or admitted
    grants in between. The talentless yard this search used to run in offers
    no uncovered manual checkpoint on the first turn: its only ask-me
    reaction is Left's opportunity attack, which cannot trigger while Left
    is the moving creature, and talentless actions ask no choice of their
    own, so no candidate paused there."""
    combat, table, mid = fight(tmp_path, ["tianxia.talent.gravity.crushing_field_gravity_well_weight_of_the_mountain_field_arts"])
    session = combat._load_session(mid)
    pausing = None
    fallback = None
    candidates = sorted(combat._legal_candidates(session),
                          key=lambda c: not (c.metadata or {}).get("placement_picker"))
    for candidate in candidates:
        payload = _payload(candidate)
        preview = combat.preview(mid, payload, [])
        if preview["status"] != "REACTION_REQUIRED":
            continue
        if fallback is None:
            fallback = payload
        if preview["reaction_context"]["reaction_source_id"] == "choice:placement_menu.square":
            pausing = payload
            break
    pausing = pausing or fallback
    assert pausing is not None, "no first-turn action pauses for a manual choice in this yard"
    before = combat._load_session(mid).engine.state.model_dump(mode="json")

    with pytest.raises(CombatServiceError) as refused:
        combat._commit_previewed(mid, pausing, [], None)

    assert refused.value.diagnostic.code == "COMBAT_REACTION_DECISION_REQUIRED"
    context = refused.value.diagnostic.details["reaction_context"]
    assert context
    reloaded = CombatService(ROOT, combat.userdata_root)._load_session(mid)
    assert reloaded.engine.state.model_dump(mode="json") == before
    assert reloaded.mechanical.replay()["status"] == "PASS"

    answers = [_answer_for(context)]
    committed = None
    for _ in range(10):
        try:
            committed = combat._commit_previewed(mid, pausing, answers, None)
            break
        except CombatServiceError as refused:
            assert refused.diagnostic.code == "COMBAT_REACTION_DECISION_REQUIRED"
            answers.append(_answer_for(refused.diagnostic.details["reaction_context"]))
    assert committed is not None and committed["match"]["match_id"] == mid

    reloaded = CombatService(ROOT, combat.userdata_root)._load_session(mid)
    assert reloaded.mechanical.replay()["status"] == "PASS"
    assert reloaded.engine.state.state_version != before["state_version"]
