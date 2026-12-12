"""Ac scopes suspend parent grants and unwind on error (attack_provenance)."""
import pytest


def test_attack_ac_scopes_suspend_parents_and_unwind_on_error():
    from combat.attack_provenance import grant, resolving_defenses
    from tests.test_forced_movement_reactions import _engine, REACTOR
    engine = _engine([])
    actor = engine.state.actors[REACTOR]
    parent, child, grandchild = {}, {}, {}
    grant(parent, actor, "test:parent", 2)
    grant(child, actor, "test:child", 3)
    with resolving_defenses(engine, parent):
        assert engine._ac_modifier(actor) == 2
        with resolving_defenses(engine, child):
            assert engine._ac_modifier(actor) == 3
            with resolving_defenses(engine, grandchild):
                assert engine._ac_modifier(actor) == 0
            assert engine._ac_modifier(actor) == 3
        assert engine._ac_modifier(actor) == 2
        with pytest.raises(RuntimeError):
            with resolving_defenses(engine, {}):
                assert engine._ac_modifier(actor) == 0
                raise RuntimeError("resolver aborted")
        assert engine._ac_modifier(actor) == 2
    assert not actor.modifiers
