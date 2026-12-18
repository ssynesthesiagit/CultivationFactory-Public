"""Hunt 90 / MMX79, updated by PERFCLICK1: an offered button must always be committable.

The combat service used to predict the action on a clone of the live engine
(_run_preview), then play the same intent again on the live engine, and compare
the two post-state hashes. A disagreement used to be a fatal, non-retryable
error answered AFTER the action had already been applied and committed to the
journal, so a player who picked a button the table had just offered lost the
turn's feedback and was told to abandon a save that was in fact consistent and
playable (hunt 90). The disagreement then became a sidecar note
(combat/commit_diagnostics.py) beside the authoritative result.

PERFCLICK1 plays the action ONCE, on the live session: there is no clone
prediction at commit time and nothing left to disagree with, so no new
divergence note is written. A note already in an old saved fight is still read
and shown by the table (test_valid_notice_survives_invalid_utf8_rows_...).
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

from combat.commit_diagnostics import diagnostic_path, latest_commit_divergence, record_commit_divergence
from combat.gate5_service import CombatService, CombatServiceError
from tests.h1_support import ROOT
from tests.hunt19_support import fight


@pytest.fixture
def yard(tmp_path):
    """A real fight, driven to Left's first turn."""
    return fight(tmp_path, [])


def _first_action(table, mid):
    """The candidate for a real (non End Turn) button in the current menu."""
    state = table.state(mid)
    menu = state["menu"]
    group = next(g for g in menu["actions"] if g["options"])
    return state, menu, group["options"][0]["candidate_id"]


def _commit_first_action(table, mid):
    state, menu, candidate_id = _first_action(table, mid)
    return table.act(mid, candidate_id, menu["decision_id"], menu["state_version"], state["last_sequence"])


def _payload(candidate):
    payload = {k: getattr(candidate, k, None) for k in
               ("candidate_id", "decision_id", "state_version", "actor_id",
                "target_ids", "destination", "option_ids")}
    payload["target_ids"] = list(payload["target_ids"] or [])
    payload["option_ids"] = list(payload["option_ids"] or [])
    return payload


def _assert_no_divergence(combat, mid, response):
    """No prediction is made at commit time any more, so nothing can disagree:
    no divergence field in the answer and no trace file beside the save."""
    assert "divergence_diagnostic" not in response
    assert "preview_divergence" not in response
    assert latest_commit_divergence(combat._match_dir(mid)) is None
    assert not diagnostic_path(combat._match_dir(mid)).exists(), "a commit must leave no divergence trace file"


def test_a_commit_plays_once_without_a_clone_preview(yard, monkeypatch):
    """PERFCLICK1: the happy-path commit plays on the live session only. The clone
    preview (_run_preview) is never called, so a commit that secretly predicted
    first would fail here instead of silently costing a second play."""
    combat, table, mid = yard
    session = combat._load_session(mid)
    end_turn_id = table.state(mid)["menu"]["end_turn"]
    candidate = next(c for c in combat._legal_candidates(session) if c.candidate_id == end_turn_id)

    def forbidden(self, *args, **kwargs):
        raise AssertionError("_run_preview must not run on the happy-path commit")

    monkeypatch.setattr(CombatService, "_run_preview", forbidden)
    committed = combat._commit_previewed(mid, _payload(candidate), [], None)

    assert committed["match"]["match_id"] == mid
    assert committed["preview_id"].startswith("preview:")
    _assert_no_divergence(combat, mid, committed)
    assert CombatService(ROOT, combat.userdata_root)._load_session(mid).mechanical.replay()["status"] == "PASS"


def test_an_offered_button_is_committed(yard):
    """The chosen action stands: the table accepts it and the fight carries on."""
    combat, table, mid = yard

    assert _commit_first_action(table, mid)["status"] == "COMMITTED"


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


def test_a_commit_leaves_the_fight_playable(yard):
    """The saved fight is still a table: a new turn is offered and the fight carries on."""
    combat, table, mid = yard
    _commit_first_action(table, mid)

    after = table.state(mid)
    assert not (after["presentation"] or {}).get("terminal")
    assert after["menu"]["decision_id"], "the table must offer the next turn"
    # and the fight keeps taking actions
    following = table.state(mid)
    options = [o for g in following["menu"]["actions"] for o in g["options"]]
    if options:
        assert table.act(mid, options[0]["candidate_id"], following["menu"]["decision_id"],
                         following["menu"]["state_version"], following["last_sequence"])["status"] == "COMMITTED"
    else:
        assert table.act(mid, following["menu"]["end_turn"], following["menu"]["decision_id"],
                         following["menu"]["state_version"], following["last_sequence"])["status"] == "COMMITTED"


def test_a_commit_reloads_and_replays(yard):
    """The commit is a sidecar-free journal transaction: reload and replay agree."""
    combat, table, mid = yard
    _commit_first_action(table, mid)

    reloaded = CombatService(ROOT, combat.userdata_root)._load_session(mid)
    assert reloaded.mechanical.replay()["status"] == "PASS"


def test_the_ordinary_path_reports_no_divergence(yard):
    """A plain commit is unchanged by design: no note, no extra key, no trace file."""
    combat, table, mid = yard

    response = _commit_first_action(table, mid)

    assert response["status"] == "COMMITTED"
    _assert_no_divergence(combat, mid, response)


def test_a_plain_commit_builds_the_menu_once(yard, monkeypatch):
    """PERFG5/PERFCLICK1: a plain (no route, no destination) commit builds the legal
    menu for the decision context and once for the play, instead of rebuilding
    the same menu again for the authoritative step. The result is unchanged."""
    combat, table, mid = yard
    session = combat._load_session(mid)
    end_turn_id = table.state(mid)["menu"]["end_turn"]
    candidate = next(c for c in combat._legal_candidates(session) if c.candidate_id == end_turn_id)
    assert (candidate.destination is None and not candidate.canonical_path
            and not candidate.metadata.get("explicit_movement_path"))
    real = CombatService._legal_candidates
    calls = []

    def counting(self, counted_session, **kwargs):
        calls.append(1)
        return real(self, counted_session, **kwargs)

    monkeypatch.setattr(CombatService, "_legal_candidates", counting)

    committed = combat._commit_previewed(mid, _payload(candidate), [], None)

    assert committed["match"]["match_id"] == mid
    _assert_no_divergence(combat, mid, committed)
    # Decision context plus the commit menu. A third call was rebuilding the same menu.
    assert len(calls) == 2


def test_invalid_utf8_sidecar_cannot_break_a_committed_table_response(yard, tmp_path):
    from combat.tabletop_service import TabletopService

    combat, table, mid = yard
    path = diagnostic_path(combat._match_dir(mid))
    path.write_bytes(b"\xff\xfe\n")
    response = _commit_first_action(table, mid)
    assert response["status"] == "COMMITTED"
    assert "divergence_diagnostic" not in response
    reopened = TabletopService(CombatService(ROOT, tmp_path), tmp_path)
    assert "divergence_diagnostic" not in reopened.state(mid)
    assert "divergence_diagnostic" not in reopened.events(mid, 0)
    assert reopened.combat._load_session(mid).mechanical.replay()["status"] == "PASS"


def test_valid_notice_survives_invalid_utf8_rows_and_automatic_turn(yard, tmp_path):
    """A divergence note written into an old save (before PERFCLICK1 stopped writing
    them) is still shown by the table, hash for hash, after a reload, beside
    unreadable rows in the same sidecar, and through an automatic turn."""
    from combat.tabletop_service import TabletopService

    combat, table, mid = yard
    _commit_first_action(table, mid)
    notice = record_commit_divergence(
        combat._match_dir(mid),
        match_id=mid,
        actor_id="actor:factory.left",
        decision_id="decision:test",
        state_version=1,
        preview_id="preview:" + "0" * 32,
        preview_post_state_sha256="0" * 64,
        authoritative_post_state_sha256="1" * 64,
    )
    with diagnostic_path(combat._match_dir(mid)).open("ab") as stream:
        stream.write(b"\xff\xfe\n")
    reopened_combat = CombatService(ROOT, tmp_path)
    reopened = TabletopService(reopened_combat, tmp_path)
    state = reopened.state(mid)
    assert state["divergence_diagnostic"] == notice
    assert reopened.events(mid, 0)["divergence_diagnostic"] == notice
    reopened_combat.set_controller_mode(mid, actor_id=state["menu"]["actor_id"], controller_mode="LOCAL_AUTO")
    response = reopened.auto_step(mid, state["last_sequence"])
    assert response["status"] == "COMMITTED"
    assert response["divergence_diagnostic"] == notice
    assert response["state"]["divergence_diagnostic"] == notice
    assert response["events"]["divergence_diagnostic"] == notice
    assert CombatService(ROOT, tmp_path)._load_session(mid).mechanical.replay()["status"] == "PASS"
