# Cut from APP/tests/test_a2_smoke.py by ENGINEIN1AF1: these tests use combat.ext modules archived to reference/addons/combat/ext. Not collected by APP.
"""A2SMOKE: accepted service intents, table choices and fresh-service reloads."""
import copy
import json
from pathlib import Path
import pytest

from combat.canonical import canonical_sha256
from combat.factory_compiler import compile_character
from combat.gate2_runtime_models import ActionIntent
from combat.gate5_service import CombatService
from combat.tabletop_service import TabletopService
from combat.ext import response_limits
from tests.h1_support import sheet
from tests import test_auto43r1f1_smoke_table as T

ROOT = Path(__file__).resolve().parents[1]
ME, FOE = T.OWNER, T.FOE
VEIL = T.VEIL
CHOKE = 'TAL_SMOKE_BLACK_LUNG_CLOUD'
LUNG = 'TAL_SMOKE_ASHEN_LUNG_SEALS_THE_DRAGON_CRY'


def test_response_group_shared_by_bonus_action_and_reaction(tmp_path):
    combat, table, mid = fight(tmp_path, [T.BLACKEN])
    use(combat, table, mid, 'Place Smoke Trace', target=FOE)
    use(combat, table, mid, 'Follow the Soot', target=FOE)
    engine = reload(combat, mid, tmp_path)
    assert not response_limits.available(engine, engine.state.actors[ME], 'smoke')
    from combat import typed_reactions
    from combat.ext.fight_ownership import block_rows
    row = block_rows(engine, engine.state.actors[ME], 'smoke_fire_soot')[0]
    assert not typed_reactions.can_use_reaction(engine, engine.state.actors[ME], engine.state.actors[FOE], row)
    assert engine.state.actors[ME].reaction_available  # allowance is separate from Reaction economy
    for _ in range(3):
        if combat._load_session(mid).engine.state.round_number > engine.state.round_number:
            break
        T._commit(table, mid, table.state(mid)['menu']['end_turn'])
    new = reload(combat, mid, tmp_path)
    assert response_limits.available(new, new.state.actors[ME], 'smoke')
    assert not any(c.condition_id == response_limits.CONDITION for c in new.state.actors[ME].conditions.values())
