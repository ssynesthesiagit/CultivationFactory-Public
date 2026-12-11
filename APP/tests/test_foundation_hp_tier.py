"""A Refined feature that raises its Foundation's Hit Point increase (Golden Blood Root: Saint-Body Frame becomes 3 x PB)."""
import pytest
from tests.rw172_foundation_fixture import synthetic_foundations

pytestmark = pytest.mark.usefixtures('synthetic_foundations')

from tests.foundation_catalog_edit_support import edit_catalog, assert_saved_hp_services
from combat.factory_compiler import compile_character
from non_sphere_authority import foundation_mechanics
from tests.h1_support import sheet
from tests.worker2_support import OWNER, ALLY, fixture, reload

FOUNDATION = 'ancient_desolate_sacred_body_v0_2C'
GOLDEN = 'foundation.' + FOUNDATION + '.refined_golden_blood_root'
FRAME = 'foundation.' + FOUNDATION + '.saint_body_frame'


def _mechanics():
    return foundation_mechanics.resolve_initial_foundation_mechanics(
        foundation_mechanics.verified_foundation_records()[FOUNDATION], ['tianxia.path.qi_cultivation'])






def test_golden_blood_root_leaves_a_legacy_sheet_alone(tmp_path):
    doc = sheet([FRAME, GOLDEN], foundation={'foundation_id': FOUNDATION, 'stage': 'Refined'})
    _, _, mid = fixture(tmp_path, [], owner_bundle=compile_character(doc, actor_id=OWNER), seed='HP-TIER-LEGACY')
    assert reload(tmp_path, mid).state.actors[OWNER].maximum_hp == 60
