"""Native d20 context identifies the actual roll without instance method patches."""
import pytest

from combat.control_flow import ControllerPause
from combat.gate2_engine import Gate2Engine
from combat.gate2_runtime_models import ActionIntent
from combat.gate5_service import CombatService
from tests.dark_duel_support import _engine, ME
from tests.h1_support import FOE as H1_FOE
from tests.dark_duel_support import intent


def test_nested_roll_context_is_restored_and_preview_does_not_share_mutable_stack():
    engine, _ = _engine([])
    outer = {'kind': 'check', 'actor_id': ME, 'skill': 'Athletics', 'dc': 18, 'source_id': 'test:escape'}
    with engine.d20_scope(outer):
        clone = CombatService._clone_engine(engine.source_root, engine)
        with clone.d20_scope({'kind': 'save', 'actor_id': H1_FOE, 'ability': 'DEX', 'dc': 12, 'source_id': 'test:child'}):
            assert clone.d20_context()['actor_id'] == H1_FOE
            assert engine.d20_context()['actor_id'] == ME
        assert clone.d20_context() is None
        assert engine.d20_context()['dc'] == 18
        with pytest.raises(ControllerPause):
            with engine.d20_scope({'kind': 'save', 'actor_id': H1_FOE, 'ability': 'CON', 'dc': 20, 'source_id': 'test:pause'}):
                raise ControllerPause('choose')
        assert engine.d20_context()['skill'] == 'Athletics'
    assert engine.d20_context() is None


