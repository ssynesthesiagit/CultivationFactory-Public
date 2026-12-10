"""Review regressions: sealed service execution, explicit choices and cold replay."""
import json
from pathlib import Path
import pytest
from combat import zones
from combat.ext import surface_areas
from combat.ext.needle import cell_id
from combat.gate2_runtime_models import Position
from combat.gate4_context import build_decision_context
from tests.test_a2_magma import MAGMA, FLOW, RIVER, SLAG, GROUND, cold, clear_arena, move_line
from tests.auto_worker1_support import LEFT, RIGHT, fight, settle, act, cell_send, turn
from tests.h1_support import ROOT










@pytest.mark.parametrize('source,name',[(SLAG,'Slag Grasp'),(GROUND,'Molten Ground'),(FLOW,'Lava Flow'),(RIVER,'Blackglass River')])
def test_single_reviewed_definition_and_service_execution(tmp_path,source,name):
    c,t,m=fight(tmp_path,[source],spheres=[MAGMA],arena_edit=clear_arena)
    if source==SLAG:
        settle(lambda a:act(t,m,name,a,target_id=RIGHT))
    else:
        settle(cell_send(t,m,name,(4,6)))
    cold(c,m)
    files=list((ROOT/'authority/typed_mechanics/reviewed_final.d').glob('*.json'))
    definitions=[p.name for p in files if source in json.loads(p.read_text()).get('mechanics',{})]
    assert definitions==['review_sw-lightning.json'], definitions
