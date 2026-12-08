"""Printed Demon Mark: 'once per turn when you damage it, add Proficiency Bonus to the damage'. Hidden Strike supplies separate dice."""
def test_child_context_attribution_follows_action_boundary_but_keeps_critical():
    from combat.typed_executor import Context
    from tests.h1_support import duel, ME, FOE

    engine = duel([])
    actor, target = engine.state.actors[ME], engine.state.actors[FOE]
    action = next(a for a in engine.action_catalog.values() if a.owner_id == ME)
    ctx = Context(engine, actor, action, None, {}, [target], target, critical_hit=True).with_source("passive:test.parent")
    assert ctx.on_hit_context(target).effect_source == ctx.effect_source
    other = action.model_copy(update={"source_definition_id": "action:test.child"})
    child = ctx.on_hit_context(target, action=other)
    assert child.effect_source is None and child.damage_metadata() == {}
    assert child.critical_hit and child.damage_source == other.source_definition_id
    explicit = ctx.on_hit_context(target, action=other, effect_source="passive:test.child")
    assert explicit.source == "passive:test.child"
    assert ctx.source == "passive:test.parent"
