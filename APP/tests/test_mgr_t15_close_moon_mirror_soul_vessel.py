"""Moon-Mirror Soul Vessel: HP definition, alignment provenance, built rider.

The cause-qualified Wisdom roll pressure tests were cut with the stripped
foundations3 add-on (STRIPALL): their ids are accepted debt, listed in the
MAINREDMUSE294 lane report.

No private captures, historical fixtures, live models or installed owned IDs.
"""
import json
from pathlib import Path

import pytest

from combat.canonical import canonical_sha256
from non_aspect_authority.foundation_mechanics import (
    resolve_initial_foundation_mechanics, verified_foundation_records,
)
from stage2.service import _formula_value

ROOT = Path(__file__).resolve().parents[1]
FOUNDATION = 'moon_mirror_still_water_v0_2B'
SOURCE = 'foundation.moon_mirror_still_water_v0_2B.moon_mirror_soul_vessel'
CAUSES = ('illusion', 'dream', 'false_images', 'charmed', 'frightened', 'curse_bait', 'decoy_source')


def document(*, foundation=True, stage='Awakened'):
    doc = {
        'identity': {'name': 'Soul Vessel bearer', 'cultivation_level': 10,
                     'proficiency_bonus': 4, 'path': 'Qi Cultivation', 'key_ability': 'WIS'},
        'ability_scores_and_statistics': {
            'abilities': [{'ability': a, 'score': 14, 'modifier': 2}
                          for a in ('STR', 'DEX', 'CON', 'INT', 'WIS', 'CHA')],
            'hit_points': {'maximum': 60}, 'armor_class': {'base_value': 14},
            'speed': {'walking_ft': 30}, 'initiative': {'bonus': 2},
            'primary_resource': {'name': 'Qi', 'maximum': 30},
            'technique_save_dc': 15, 'technique_attack_bonus': 6,
        },
    }
    if foundation:
        doc['foundation'] = {
            'foundation_id': FOUNDATION, 'stage': stage,
            'mechanics': resolve_initial_foundation_mechanics(
                verified_foundation_records()[FOUNDATION], ['tianxia.path.qi_cultivation']),
        }
    return doc


@pytest.fixture(autouse=True)
def dynamic_dependencies():
    # Literal paths make the dynamically discovered feature shard visible to
    # the public exporter. Never fabricate a replacement for missing exports.
    shard = json.loads((ROOT / 'combat/rules/feature_blocks.d/foundations3.json').read_text())
    assert shard['features'][SOURCE]['against'] == list(CAUSES)
    from combat.status_text import printed_rules

    assert SOURCE in printed_rules()
    assert (ROOT / 'non_aspect_authority/authority/Foundation_Runtime_Authority_v0_4C.json').is_file()
    assert (ROOT / 'non_aspect_authority/authority/Foundation_Trait_Reference_v0_6.json').is_file()
    assert (ROOT / 'non_aspect_authority/authority/Tianxia_Methods_Typed_Registry_v0_6.json').is_file()
    assert (ROOT / 'non_aspect_authority/authority/open_ended_compatibility_resolver.py').is_file()


def test_native_initial_hp_definition_is_one_pb_not_per_level():
    mechanics = document()['foundation']['mechanics']
    assert len(mechanics['hp_maximum_modifiers']) == 1
    modifier = mechanics['hp_maximum_modifiers'][0]
    for pb in (2, 4, 6):
        assert _formula_value(modifier['formula'], {'pb': pb})[0] == pb
    assert mechanics['initial_state']['resource']['initial_current'] == 0
    assert mechanics['initial_state']['awards_stage_advancement'] is False


def test_alignment_uses_public_source_provenance_and_does_not_grant_access(tmp_path):
    from app.core import Database, Settings
    from non_aspect_authority.service import NonAspectAuthorityService

    settings = Settings.from_env(ROOT, tmp_path / 'authority')
    db = Database(settings)
    db.migrate()
    service = NonAspectAuthorityService(db)
    traits = service.foundation_traits[FOUNDATION]
    expected = {'tianxia.aspect.' + name for name in (
        'water', 'yin', 'illusion', 'dreams', 'fate', 'protection',
        'the_hidden_eye', 'qiweaving', 'karma', 'spirit_companions')}
    assert set(traits['affinity_aspect_ids']) == expected
    for aspect in expected:
        provenance = traits['trait_provenance']['affinity_aspect_ids'][aspect]
        assert provenance
        assert all(row['record_id'] == FOUNDATION and row['polarity'] == 'POSITIVE'
                   and row['scoring_eligibility'] == 'ORDINARY_COMPATIBILITY'
                   and row['exact_excerpt'] for row in provenance)
    # These are actual accepted Method IDs, not names guessed from affinity.
    # The compatibility consumer must resolve their pinned source provenance.
    before = canonical_sha256(service.methods)
    for method in ('METHOD-084', 'METHOD-074', 'METHOD-090'):
        active = [r['path_id'] for r in service.methods[method]['explicit_ap_grants']
                  if r['grants_attainment_points']]
        result = service.resolve_compatibility(method, FOUNDATION, active)
        assert result['method_id'] == method
        assert result['foundation_id'] == FOUNDATION
        assert result['method_authority_sha256']
        assert result['foundation_authority_sha256']
        assert result['runtime_pairwise_authority_rows'] == 0
        if method == 'METHOD-084':
            assert result['state'] == 'NATURAL_AFFINITY' and result['exact_override_id']
        else:
            assert any(e.startswith('shared_affinities=') for e in result['evidence'])
        assert all(result[key] is False for key in (
            'grants_path_ap', 'grants_resource_conversion', 'grants_aspect_or_talent',
            'grants_method', 'grants_combat_action', 'activates_dormant_path_expression',
            'satisfies_method_acquisition'))
    assert canonical_sha256(service.methods) == before
    assert traits['global_boundaries']


def test_built_authority_carries_the_reviewed_soul_vessel_rider():
    """The build product must carry the rider typed in reviewed_final.d (F6: stale build after rider edit)."""
    reviewed = json.loads((ROOT / 'authority/typed_mechanics/reviewed_final.d/foundations3.json').read_text(encoding='utf-8'))
    key = 'foundation.moon_mirror_still_water_v0_2B.moon_mirror_soul_vessel'
    typed = reviewed['mechanics'][key]['riders']
    built = json.loads((ROOT / 'authority/Tianxia_Typed_Mechanics_Authority_R1.json').read_text(encoding='utf-8'))
    assert built['mechanics'][key]['riders'] == typed
    assert not any('not yet automated' in rider for rider in built['mechanics'][key]['riders'])
