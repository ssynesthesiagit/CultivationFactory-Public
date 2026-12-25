from __future__ import annotations

import json
from pathlib import Path

from combat.gate5_service import CombatService, FACTORY_ACTOR_PREFIX

from tests.factory_character_support import SHEET

ROOT = Path(__file__).resolve().parents[1]

FINISHED_PROJECT_IDS = ('left', 'right')


def _install_finished_character(userdata: Path, project_id: str) -> None:
    sheet_file = userdata / "character_sheets" / f"{project_id}.json"
    sheet_file.parent.mkdir(parents=True, exist_ok=True)
    sheet_file.write_text(json.dumps(SHEET))


def _create_service_match(tmp_path: Path, *, seed: str = 'R667-PRESENTATION-ARCHITECTURE'):
    userdata = tmp_path / 'UserData'
    for project_id in FINISHED_PROJECT_IDS:
        _install_finished_character(userdata, project_id)
    service = CombatService(ROOT, userdata)
    left = FACTORY_ACTOR_PREFIX + 'left'
    right = FACTORY_ACTOR_PREFIX + 'right'
    view = service.create_factory_match(
        project_ids=['left'],
        opponent_actor_ids=[right],
        control_modes={left: 'LOCAL_AUTO', right: 'LOCAL_AUTO'},
        match_seed=seed,
        maximum_rounds=20,
    )
    return service, view['match_id']


def test_live_projection_uses_exact_ids_and_one_normalized_combat_sheet_shape(tmp_path: Path) -> None:
    service, match_id = _create_service_match(tmp_path)
    projection = service.presentation(match_id)

    assert projection['schema'] == 'TianxiaFactoryCombatPresentation.v1'
    # The roster is exactly the two finished characters; no sample fighters or companions.
    expected_ids = {FACTORY_ACTOR_PREFIX + pid for pid in FINISHED_PROJECT_IDS}
    assert {row['entity_id'] for row in projection['actors']} == expected_ids
    assert len(projection['actors']) == len(expected_ids)
    assert set(projection['initiative_order']).issubset({row['entity_id'] for row in projection['actors']})
    assert len({row['entity_id'] for row in projection['actors']}) == len(expected_ids)
    for row in projection['actors']:
        assert row['action_definitions']
        assert len(row['action_definitions']) == len(row['action_availability'])


def test_typed_geometry_drives_cover_independently_of_overlay_visibility(tmp_path: Path) -> None:
    service, match_id = _create_service_match(tmp_path)
    projection = service.presentation(match_id)
    arena = service.factory_arena(projection['battlefield']['battlefield_id'])
    projected_cover = {(row['x'], row['y']) for row in projection['battlefield']['cover_cells']}
    arena_cover = set()
    for region in arena.get('terrain_regions', []):
        if region.get('terrain_type') == 'SIMPLE_COVER':
            for cell in region.get('cells', []):
                arena_cover.add((cell['x'], cell['y']))
    assert projected_cover == arena_cover
    assert projected_cover, 'accepted battlefield must expose at least one mechanically covered cell'
