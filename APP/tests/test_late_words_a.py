"""What an event or an ending tells its follow-up."""
from combat import typed_reactions, typed_executor
from tests.foundation_fight import ALLY, FOE, ME, Fight


def test_technique_first_is_not_its_user_or_second_target():
    f = Fight(["TAL_FLOWERS_PETAL_DART"])
    f.e.typed_passive_rows[ME].append({"feature_id": "first", "block": "on_event", "event": "technique_used", "by": "self",
                                      "to": "first", "effects": [{"type": "mark", "applies_to": "target", "mark": "First"}]})
    typed_reactions.on_technique_start(f.e, f.me, [f.foe, f.ally], {"source": "test", "numbers": {}})
    assert [who.entity_id for who in (f.me, f.foe, f.ally) if typed_reactions.bears_mark(who, ME, "First")] == [FOE]


def test_an_ending_shares_only_the_selected_condition_with_the_next_save():
    f = Fight(["TAL_FLOWERS_PETAL_DART"])
    for who, name in [(f.ally, "charmed"), (f.me, "frightened"), (f.me, "charmed")]:
        f.e._apply_condition(who, "condition:typed." + name, "test", FOE, expires_on="UNTIL_REMOVED",
                             data={"origin_save": {"ability": "WIS", "dc": 1}})
    action = next(a for a in f.e.action_catalog.values() if a.owner_id == ME)
    ctx = typed_executor.Context(f.e, f.me, action, f._intent(ME, ALLY), {"numbers": {"pb": 4}}, [f.ally], f.ally, {})
    typed_executor.run_effects(ctx, [{"type": "end_effect", "applies_to": "target", "conditions": ["charmed"], "remember": True}])
    typed_executor.run_effects(ctx.on_hit_context(f.me), [{"type": "repeat_save", "conditions": "ended", "advantage": True, "count": 1}])
    assert [c.condition_id for c in f.me.conditions.values() if c.source_actor_id == FOE] == ["condition:typed.frightened"]


def test_return_uses_the_chosen_maker_and_the_freed_holder():
    f = Fight(["TAL_FLOWERS_PETAL_DART"])
    for giver in (ME, FOE):
        f.e._apply_condition(f.ally, "condition:typed.frightened", "test", giver, expires_on="UNTIL_REMOVED")
    action = next(a for a in f.e.action_catalog.values() if a.owner_id == ME)
    ctx = typed_executor.Context(f.e, f.me, action, f._intent(ME, ALLY), {"numbers": {"pb": 4}}, [f.ally], f.ally, {})
    typed_executor.run_effects(ctx, [{"type": "end_effect", "applies_to": "target", "select": "any", "maker": "enemy",
                                      "conditions": ["frightened"], "return_to": ["frightened"], "to_maker": [
        {"type": "condition", "applies_to": "target", "condition": "$event:condition", "from_holder": "frightened",
         "duration": "until_start_of_your_next_turn"}]}])
    assert [c.source_actor_id for c in f.ally.conditions.values() if c.condition_id.endswith(".frightened")] == [ME]
    fear, = [c for c in f.foe.conditions.values() if c.condition_id.endswith(".frightened")]
    assert fear.source_actor_id == ALLY and ME in fear.expires_on


def test_recorded_technique_ends_only_its_own_application_companions():
    f = Fight(["TAL_FLOWERS_PETAL_DART"])
    action = next(a for a in f.e.action_catalog.values() if a.owner_id == ME)
    ctx = typed_executor.Context(f.e, f.me, action, f._intent(ME, ALLY), {"numbers": {"pb": 4}}, [f.ally], f.ally, {})
    for use in ("first", "second"):
        f.e._transaction_id = use
        f.e._apply_condition(f.ally, "condition:typed.held_fast", "rider", FOE, expires_on="UNTIL_REMOVED")
    f.e._apply_condition(f.ally, "condition:typed.poisoned", "venom", FOE, expires_on="UNTIL_REMOVED")
    f.e._add_modifier(f.ally, "rider", "speed_ft", "ADD", -10, "ALL", expires_on=None, source_actor_id=FOE)
    f.e._transaction_id = None
    typed_executor.run_effects(ctx, [{"type": "state", "name": "memory", "applies_to": "self", "most": "pb",
                                     "records": {"conditions": ["poisoned"]}, "duration": "until_long_rest"},
                                    {"type": "end_effect", "applies_to": "target", "conditions": ["poisoned"],
                                     "companions": {"recorded_in": "memory", "of": ["rider"]}}])
    assert typed_executor.active(f.e, f.me, "memory").data["rule"]["records"] == ["venom"]
    assert len([c for c in f.ally.conditions.values() if c.source_actor_id == FOE]) == 1
    assert not f.ally.modifiers
