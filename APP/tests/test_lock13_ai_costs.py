"""Factory prices reach deterministic scoring without changing native contexts."""
from tests.table_act_support import row_aim
import pytest
from combat.gate4_context import build_decision_context
from combat.gate4_controller import LocalDeterministicController
from combat.gate4_models import DecisionContext
from combat.gate4_policy import PolicyLibrary
from combat.gate5_service import CombatService
from combat.candidate_knowledge import query as knowledge_query
from combat.placement_menu import cells
from combat.placement_menu import query as placement_query
from tests import tabletop_support as H
from tests.h1_support import ROOT
from tests.r10_fixup_support import commit
from tests.persistence_support import replays

WORLD = 'tianxia.talent.disease.thousand_symptom_plague_world_of_pestilence#world_of_pestilence'


def resource_score(context,candidate):
    score = LocalDeterministicController()._score_candidate(context,candidate,())
    return next(row.value for row in score.components if row.component == 'resource_use')


@pytest.mark.parametrize('reserve_penalty', [False, True])
def test_world_of_pestilence_counts_qi_use_and_reserve_and_commits(monkeypatch,tmp_path,reserve_penalty):
    combat, table, mid = H.table_fight(tmp_path,[WORLD],cl=20,ally_talents=[])
    engine = combat._load_session(mid).engine
    actor = engine.state.actors[H.LEFT]
    # The AI context it must match generates under BOTH scopes its builder
    # opens (gate4_context: candidate_knowledge.query + placement_query):
    # observed-knowledge generation, not the canonical player menu -- the
    # service keeps those menus separate on purpose. Replicating only the
    # lazy placement query still lets aim/veto outcomes differ by view, so
    # the context candidate's id need not appear in a canonical snapshot.
    with knowledge_query(engine), placement_query():
        raw = engine.legal_candidates()
    # The context's lazy root expands (through cells() below) to a canonical
    # exact square from the exhaustive enumeration, so keep that snapshot too:
    # the exact row's identity is checked against it below.
    raw_exhaustive = engine.legal_candidates()
    action = next(a for a in engine.action_catalog.values() if a.owner_id == H.LEFT and a.display_name == 'World of Pestilence')
    assert ('resource:core.qi',12) in action.costs and len(action.costs) == 2
    reserves = {rid:actor.resources[rid] for rid,_ in action.costs} if reserve_penalty else {}
    policy = PolicyLibrary(ROOT).fallback().model_copy(update={'resource_reserves':reserves,'weights':{'resource_use':2}})
    before = engine.state.model_dump(mode='json')
    context = build_decision_context(engine,policy,for_ai=True)
    root = next(c for c in context.legal_candidates if c.source_definition_id == action.source_definition_id)
    assert root.metadata['compiled_costs'] == [[rid,cost] for rid,cost in action.costs]
    # An AI context carries one lazy placement root for a placed ability; its
    # exact squares are the canonical exhaustive candidates, and adding
    # compiled-cost metadata must not change their identity.
    if root.metadata.get('placement_picker'):
        row = next(cells(engine,root))
        candidate = row.model_copy(update={'metadata':{**row.metadata,'compiled_costs':root.metadata['compiled_costs']}})
    else:
        candidate = root
    assert root.candidate_id in {c.candidate_id for c in raw}
    assert candidate.candidate_id in {c.candidate_id for c in raw_exhaustive}
    assert all('compiled_costs' not in c.metadata for c in raw)
    assert all('compiled_costs' not in c.metadata for c in raw_exhaustive)
    assert engine.state.model_dump(mode='json') == before
    expected = 2 * (-4 * sum(cost for _,cost in action.costs) - (18 * len(action.costs) if reserve_penalty else 0))
    assert resource_score(context,root) == expected < 0
    decoded = DecisionContext.model_validate_json(context.model_dump_json(by_alias=True))
    choice_context = decoded.model_copy(update={'legal_candidates':(candidate,)})
    controller = LocalDeterministicController()
    choice = controller.choose_primary_action(choice_context)
    assert choice == controller.choose_primary_action(choice_context)
    if reserve_penalty:
        return  # the reserve only changes scoring; the other case commits
    sequence = table.state(mid)['last_sequence']
    commit(lambda answers=(): table.act(mid,candidate.candidate_id,candidate.decision_id,candidate.state_version,sequence,list(answers), **row_aim(candidate)))
    loaded = CombatService(ROOT,tmp_path)._load_session(mid)
    payments = [ev.payload['amount'] for ev in loaded.engine.events if ev.event_type == 'RESOURCE_SPENT' and ev.source_definition_id == action.source_definition_id]
    assert sorted(payments) == [1,12]
    assert replays(loaded)
