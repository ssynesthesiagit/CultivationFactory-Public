"""Move-candidate and portable-table helpers copied verbatim from the moved
test_lock8_movement_steps donor.

Used by test_lock10_movement_budget, test_lock10_zone_paths and
test_lock13_grapple_review. The donor's per-step pause reviews stay retired.
"""
import json
import zipfile

from combat.gate2_runtime_models import ActionIntent, Position


def candidate(e, x, y=6):
    return next(c for c in e.legal_candidates() if c.kind.value == 'MOVE' and c.destination == Position(x=x, y=y))


def use(e, c):
    return e.execute_intent(ActionIntent(intent_id='steps-' + str(e.state.event_sequence), decision_id=c.decision_id,
        candidate_id=c.candidate_id, state_version=c.state_version, actor_id=c.actor_id,
        target_ids=c.target_ids, destination=c.destination,
        movement_path=c.canonical_path if c.metadata.get('explicit_movement_path') else None,
        movement_mode=c.metadata.get('movement_mode') if c.metadata.get('explicit_movement_path') else None))


def portable(tmp_path, left_feature, right_feature, *, left_at=(3, 6), right_at=(10, 6), dc=1, provider=None, blocker=False, map_fields=None):
    from combat.gate5_service import CombatService
    from combat.tabletop_service import TabletopService
    from combat.tabletop import ButtonStore
    from tests.h1_support import ROOT, sheet
    from tests.test_hidden_targeting import turn
    left, right = 'actor:factory.aaaaaaaa', 'actor:factory.ffffffff'
    fighters = [('aaaaaaaa', left_feature), ('ffffffff', right_feature)]
    if blocker: fighters.append(('bbbbbbbb', 'SAND_BASE_SCOURING_HAND'))
    for pid, feature in fighters:
        document = sheet([feature], cl=20, dc=dc if pid == 'aaaaaaaa' else 16)
        document['ability_scores_and_statistics']['hit_points']['maximum'] = 600
        folder = tmp_path / 'portable_characters' / pid; folder.mkdir(parents=True)
        with zipfile.ZipFile(folder / 'current.zip', 'w') as z:
            z.writestr('Tianxia_Owner_Character_Sheet_v1.json', json.dumps(document))
        ButtonStore(tmp_path / 'tabletop_buttons').save_reactions(pid, {'mode': 'ask'}, {feature})
    service = CombatService(ROOT, tmp_path, ai_provider=provider)
    service.tabletop_maps.save({'display_name': 'Step yard', 'width_squares': 20, 'height_squares': 14,
        'walls': [], 'starts': {'team1': [list(left_at), [11, 10]], 'team2': [list(right_at)]}, **(map_fields or {})})
    projects = ['aaaaaaaa'] + (['bbbbbbbb'] if blocker else [])
    actors = [left, right] + (['actor:factory.bbbbbbbb'] if blocker else [])
    mid = service.create_factory_match(project_ids=projects, opponent_actor_ids=[right],
        control_modes={a: 'MANUAL' for a in actors}, arena_id='battlefield:map.step-yard', match_seed='L8-STEPS')['match_id']
    table = TabletopService(service, tmp_path); turn(table, mid, left)
    return service, table, mid, left, right
