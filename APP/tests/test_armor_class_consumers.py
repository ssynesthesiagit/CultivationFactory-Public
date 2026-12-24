"""AC sources, admission and real sheet/table consumers, without GUI programs."""
import json
import subprocess

import pytest

from tests.ac_sheet_support import install_sheet as _install_sheet, projected_sheet
from combat.gate5_service import CombatService, FACTORY_ACTOR_PREFIX
from combat.tabletop_service import TabletopService
from tests.ac_sheet_support import (
    ROOT,
    ME,
    _sheet,
    _kit,
    _fight,
    _bundle,
    _effective_ac,
    STONE_SKIN,
    DRAGON_SCALES,
    TEMPERED_FLESH,
    UNARMORED,
    AXE,
    HEAVY,
    LIGHT,
)
from tests.h1_support import FOE as H1_FOE
from tests.test_path_feature_statistics import BASELINE, _context
from projector.path_feature_statistics import load_path_feature_statistic_formulas, resolve_armor_class
from tests.persistence_support import replays


@pytest.mark.parametrize('feature', [STONE_SKIN, DRAGON_SCALES, TEMPERED_FLESH])
@pytest.mark.parametrize('armor,expected', [(None, 18), (LIGHT, 18), (HEAVY, 18)])
@pytest.mark.parametrize('provenance', [True, False], ids=['current-sheet', 'historical-sheet'])
def test_projected_bonus_is_awarded_once_only_with_its_calculation(feature, armor, expected, provenance):
    sheet = projected_sheet(feature, armor=armor)
    if not provenance:
        sheet['ability_scores_and_statistics']['armor_class'].pop('generation')
    engine = _fight(sheet)
    assert _effective_ac(engine) == expected
    assert engine.state.actors[ME].armor_class == expected


@pytest.mark.parametrize('feature', [STONE_SKIN, DRAGON_SCALES, TEMPERED_FLESH])
def test_unarmored_bonus_requires_its_actual_calculation(feature):
    engine = _fight(projected_sheet(feature, dex=28))
    assert _effective_ac(engine) == 19  # Dexterity baseline beats Unarmored Defense


@pytest.mark.parametrize('feature', [STONE_SKIN, DRAGON_SCALES, TEMPERED_FLESH])
def test_owner_sheet_service_publishes_real_bonus_provenance(tmp_path, feature):
    from app.core import sha256_json
    from tests.test_character_sheet_complete_character import _service
    contract = {
        'schema_version': 'TianxiaFoundry.CharacterSheetDisplayContract.v1',
        'canonical_project_id': 'synthetic-ac',
        'typed_choice_snapshot_sha256': 'synthetic-snapshot',
        'rules': [],
    }
    contract['seal_sha256'] = sha256_json(contract)
    artifacts = {
        'Character_Master_Ledger.json': {
            'readiness': {'advancement': 'ADVANCEMENT_READY'},
            'character': {'character_id': 'synthetic-ac', 'name': 'Test fighter', 'cl': 1, 'pb': 2},
            'core_stats': {},
            'typed_none': {name: {'state': 'none', 'source_backed': True}
                           for name in ('method', 'foundation', 'manuals', 'equipment', 'forged_techniques', 'immortal_arts')},
        },
        'Rules_Selection_Packets.json': {'packets': []},
        'Projection_Provenance_Map.json': {
            'typed_choice_snapshot': {'snapshot_sha256': 'synthetic-snapshot'},
            'project_display_contract': contract,
        },
        'Projection_Coverage_Report.json': {'valid': True},
        'Projection_Diagnostics.json': {'valid': True},
    }
    ac = projected_sheet(feature)['ability_scores_and_statistics']['armor_class']
    core = artifacts['Character_Master_Ledger.json']['core_stats']
    core.update(ac_base=ac['base_value'], ac_active=ac['value'], ac_generation=ac['generation'])
    snapshot, _ = _service(tmp_path)._build_snapshot(
        project={'project_id': 'abcdef12', 'revision': 1, 'user_locks': []},
        artifacts=artifacts, projection_status={'status': 'READY', 'projection_id': 'ac-regression'})
    published = snapshot['ability_scores_and_statistics']['armor_class']
    assert published['generation'] == ac['generation']
    assert published['base_value'] == 17 and published['value'] == 18
    # Test the published sheet numbers, not handwritten AC values. The public
    # synthetic fixture supplies sheet structure; each acquired feature is synthetic.
    sheet = projected_sheet(feature)
    sheet['ability_scores_and_statistics']['armor_class'] = published
    assert _effective_ac(_fight(sheet)) == 18


def test_calculation_bonuses_keep_worse_armor_carried():
    features = [UNARMORED, STONE_SKIN, DRAGON_SCALES, TEMPERED_FLESH]
    sheet = _sheet(_kit(HEAVY), mids=features)
    result = resolve_armor_class(load_path_feature_statistic_formulas(ROOT), features,
        baseline_rule=BASELINE, baseline_value=13, baseline_trace={}, context=_context(con=3, dex=3, pb=4, body_key="CON"))
    sheet['ability_scores_and_statistics']['armor_class'] = {
        'base_value': result['ac_base'], 'value': result['ac_active'], 'generation': result['ac_generation']}
    bundle = _bundle(sheet)
    assert bundle['actor_template']['armor_class'] == 20
    assert bundle['carrying']['items'][0]['worn'] is False
    assert 'unarmored defense (AC 20)' in bundle['carrying']['armor_note']


def test_actual_sheet_payload_and_items_renderer_show_carried_armor(tmp_path):
    pid = 'abcdef12'
    _install_sheet(tmp_path, projected_sheet(STONE_SKIN, armor=LIGHT), pid)
    combat = CombatService(ROOT, tmp_path)
    table = TabletopService(combat, tmp_path)
    payload = table.sheet(pid)
    assert payload['summary']['armor_class'] == 18
    assert 'Carrying Lacquered Leather' in payload['equipment']['armor_note']
    subprocess.run(['node', str(ROOT / 'tests/items_armor_note.mjs')], input=json.dumps(payload),
                   text=True, check=True, capture_output=True)
    table.save_left_behind(pid, [LIGHT])
    payload = TabletopService(CombatService(ROOT, tmp_path), tmp_path).sheet(pid)
    assert next(i for i in payload['equipment']['items'] if i['key'] == LIGHT)['left_behind']
    assert payload['summary']['armor_class'] == 18


def test_owner_store_shield_reaches_fight_admission_and_drop_reload(tmp_path):
    from factory_authoring.owner_items import OwnerItemStore, armour_choices
    from tests.lock2_support import act
    from tests.ac_sheet_support import SHIELD, _table_do
    pid = 'abcdef12'
    aid = FACTORY_ACTOR_PREFIX + pid
    _install_sheet(tmp_path, _sheet(_kit(AXE)), pid)
    _install_sheet(tmp_path, _sheet(), 'foe')  # the foe id H1_FOE is the installed character 'foe'
    store = OwnerItemStore(tmp_path / 'owner_items')
    choices = armour_choices(SHIELD, 'Spiritual', None, [])
    shield = store.give(pid, {'kind': 'armour', 'chassis_id': SHIELD, 'grade': 'Spiritual',
                              'material_id': choices['material_id']})
    combat = CombatService(ROOT, tmp_path)
    mid = combat.create_factory_match(project_ids=[pid], opponent_actor_ids=[H1_FOE],
        control_modes={aid: 'MANUAL', H1_FOE: 'MANUAL'}, match_seed='OWNER-SHIELD')['match_id']
    table = TabletopService(combat, tmp_path)
    if table.state(mid)['menu']['actor_id'] != aid:
        assert act(table, mid, 'end')['status'] == 'COMMITTED'
    engine = combat._load_session(mid).engine
    actor = engine.state.actors[aid]
    before = actor.armor_class + engine._ac_modifier(actor)
    assert any(r.get('block') == 'shield_ac' and r['amount'] == 2 for r in engine.typed_passive_rows[aid])
    assert _table_do(table, mid, 'Drop ' + shield['name'])['status'] == 'COMMITTED'
    loaded = CombatService(ROOT, tmp_path)._load_session(mid)
    actor = loaded.engine.state.actors[aid]
    assert actor.armor_class + loaded.engine._ac_modifier(actor) == before - 2
    assert replays(loaded)
