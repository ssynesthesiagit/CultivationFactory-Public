"""AIUP2F1 regressions: complete fights, honest draws, whole-decision budget.

No live transport: every proposal and plan embedding uses an offline client.
"""
import pytest

import json
import shutil
from contextlib import contextmanager

from combat import ai_lookahead, menu_rank
from combat.work_budget import WorkBudget
from combat.ai_mastermind import MastermindPlan
from combat.embedding_rank import EmbeddingError
from combat.gate4_models import CandidateScore
from combat.gate4_controller import LocalDeterministicController
from tests.ai_tiers_native_support import OWNER, context_for, fight


class Offline:
    def embed(self, texts):
        raise EmbeddingError("offline regression")

    def prefetch(self, *args, **kwargs):
        pass


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    client = Offline()
    monkeypatch.setattr(menu_rank, "default_client", lambda: client)
    monkeypatch.setattr(menu_rank, "_CLIENT", client)


def setup_plan(tmp_path, monkeypatch):
    combat, _, session = fight(tmp_path, ["FIRE_TAL_FLAME_LASH"], band="rival/boss")
    context = context_for(combat, session)
    plan = MastermindPlan(context)
    candidates = {c.candidate_id: c for c in context.legal_candidates}
    scores = [CandidateScore(candidate_id=c.candidate_id, option_ids=(), total=i, components=())
              for i, c in enumerate(candidates.values())]
    return context, plan, None, scores, candidates


def test_exhausted_budget_returns_all_best_so_far_scores(tmp_path, monkeypatch):
    _, plan, _, scores, candidates = setup_plan(tmp_path, monkeypatch)
    monkeypatch.setattr(ai_lookahead, "ROLLOUT_STEPS", 0)
    result = plan.with_self_followups(scores, candidates)
    assert [(s.candidate_id, s.total) for s in result] == [(s.candidate_id, s.total) for s in scores]
    assert max(result, key=lambda s: s.total) == scores[-1]


def test_context_roundtrip_preserves_the_plays(tmp_path, monkeypatch):
    from combat.gate4_models import DecisionContext
    combat, _, session = fight(tmp_path, band="rival/boss")
    base = context_for(combat, session)
    restored = DecisionContext.model_validate_json(base.model_dump_json())
    plays = [p["id"] for p in MastermindPlan(base).plays]
    assert restored == base
    assert plays and [p["id"] for p in MastermindPlan(restored).plays] == plays


def test_forced_standing_defers_only_mastermind_flight_forecasts(tmp_path, monkeypatch):
    from combat.gate4_controller import LocalDeterministicController
    from combat.candidate_knowledge import query as observed
    from combat.placement_menu import query as lazy
    combat, _, session = fight(tmp_path, ["AIR_BASE_WIND_LASH"], band="rival/boss",
                               flight=True, foe_at={"x": 3, "y": 7})
    engine = session.engine
    actor = engine.state.actors[OWNER]
    actor.ai_tier = "MASTERMIND"
    engine._apply_condition(actor, "condition:typed.prone", "test:posture", OWNER, expires_on=None)
    with observed(engine), lazy():
        native = {c.candidate_id for c in engine.legal_candidates()
                  if c.kind == "MOVE" or "standing_cost_ft" in c.metadata}
    context = context_for(combat, session)
    assert native <= {c.candidate_id for c in context.legal_candidates}
    choice = LocalDeterministicController().choose_primary_action(context)
    chosen = next(c for c in context.legal_candidates if c.candidate_id == choice.intent.candidate_id)
    assert "standing_cost_ft" in chosen.metadata
    engine.execute_intent(choice.intent)
    after = context_for(combat, session)
    assert any(c.metadata.get("flight_tactics") for c in after.legal_candidates if c.kind == "MOVE")


def test_expired_preview_refinement_keeps_all_roots_and_exact_aims(tmp_path, monkeypatch):
    from combat import placement_menu
    from combat.gate4_context import build_decision_context
    from combat.gate2_runtime_models import Position
    combat, _, session = fight(tmp_path, ["FIRE_TAL_FIREBALL_ART"], band="rival/boss",
                               foe_at={"x": 10, "y": 5})
    engine = session.engine
    policy, _ = combat.policies.for_actor(OWNER)
    context = build_decision_context(engine, policy, for_ai=True, placement_previews=False)
    roots = [c for c in context.legal_candidates if c.metadata.get("placement_picker")]
    assert roots
    exact = placement_menu.exact
    calls = []
    def counted(engine, root, point, **kwargs):
        calls.append(point)
        return exact(engine, root, point, **kwargs)
    monkeypatch.setattr(placement_menu, "exact", counted)
    bounded = placement_menu.annotate(engine, context, budget=WorkBudget(0))
    assert [c.candidate_id for c in bounded.legal_candidates] == [c.candidate_id for c in context.legal_candidates]
    assert all(c.metadata.get("placement_evaluation") for c in bounded.legal_candidates
               if c.metadata.get("placement_picker"))
    assert len(calls) <= len(roots) * (len(context.actors) + 1), "do not refine after the work budget is spent"
    # A different, unranked square is still a legal native choice.
    foe = next(a for a in context.actors if a.entity_id != OWNER)
    aim = Position(x=foe.position.x - 1, y=foe.position.y, z=foe.position.z)
    assert exact(engine, roots[0], aim) is not None


def test_same_position_under_forced_load_gives_identical_record(tmp_path, monkeypatch):
    from combat.gate3_storage import Gate3InjectedCrash
    from combat.gate5_service import CombatService
    from tests.ai_tiers_native_support import ROOT

    data = tmp_path / "interrupted"
    combat, mid, session = fight(data, ["FIRE_TAL_FLAME_LASH"], band="rival/boss",
                                foe_at={"x": 3, "y": 7})
    verifications = []

    @contextmanager
    def mode(value):
        def verify(context, shortlist, candidates, **kwargs):
            verifications.append(value)
            return {(s.candidate_id, s.option_ids): value for s in shortlist}
        with monkeypatch.context() as patch:
            patch.setattr(ai_lookahead, "verify", verify)
            yield

    def crash(stage, context):
        if stage == "after_prepare_flush":
            raise Gate3InjectedCrash(stage)

    with mode(-10000):
        choice = combat._local_choice(session)[0]
        assert [row.name for row in choice.record.decision_inputs] == [
            "mastermind.proposals", "mastermind.verification"]
        verified = any(p.component == "mastermind_lookahead"
                       for s in choice.record.scored_alternatives for p in s.components)
        assert verified
        assert bool(choice.record.decision_inputs[-1].value) == verified
        assert len(choice.record.scored_alternatives) >= len(choice.record.legal_alternatives)
        # Same native save and exact prepared choice, without the interruption.
        shutil.copytree(data, tmp_path / "normal")
        normal_service = CombatService(ROOT, tmp_path / "normal")
        normal = normal_service._load_session(mid)
        normal.execute_controller_choice(choice, controller=normal_service.controller,
                                         policy_library=normal_service.policies)
        with pytest.raises(Gate3InjectedCrash):
            session.execute_controller_choice(choice, controller=combat.controller,
                policy_library=combat.policies, failure_injector=crash)

    journal = session.controller_journal_path
    rows = [json.loads(line) for line in journal.read_text().splitlines()]
    prepared = rows[-1]
    assert prepared["record_type"] == "CONTROLLER_PREPARE"
    assert prepared["primary_decision_record"] == choice.record.model_dump(mode="json", by_alias=True)
    with mode(10000):
        # Prove these conditions would produce a different live record, so a
        # candidate-only comparison or an ineffective clock patch cannot pass.
        probe = combat._local_choice(session)[0]
        assert probe.record != choice.record
        verify_count = len(verifications)
        fresh = CombatService(ROOT, data)
        recovered = fresh._load_session(mid)
        assert recovered.verify()["controller_open_transactions"] == []
        assert recovered.mechanical.replay() == normal.mechanical.replay()
        recovered_rows = [json.loads(line) for line in journal.read_text().splitlines()]
        assert recovered_rows[-2] == prepared
        assert recovered_rows[-1]["record_type"] == "CONTROLLER_COMMIT"
        assert recovered_rows[-1]["recovered_from_incomplete_prepare"] is True
        assert fresh._load_session(mid).mechanical.replay() == normal.mechanical.replay()
        # Current verification must not be consulted when replaying prepared inputs.
        assert len(verifications) == verify_count
