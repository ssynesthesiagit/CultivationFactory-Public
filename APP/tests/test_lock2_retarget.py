import pytest

from combat.gate2_runtime_models import Position, DiceSpec, SaveDefinition
from combat.typed_executor import Context, block_attack
from combat.ext import d20_rewrite, redirection
from tests.tabik_harness_support import _engine, ME
from tests.lock_choices_support import intent
from combat.gate2_runtime_content import AN

BODY = "test:bodyguard"


def setup(monkeypatch, cover=0):
    e, _ = _engine([], foe_at=(4, 6))
    original = e.state.actors[AN]
    body = original.model_copy(deep=True, update={"entity_id": BODY, "position": Position(x=4, y=7),
        "team_id": e.state.actors[ME].team_id, "reaction_ids": (), "current_hp": 100, "maximum_hp": 100})
    e.state.actors[BODY] = body
    e.actor_footprints[BODY] = e.actor_footprints[AN]
    calls = []
    def redirect(engine, actor, target, request, context):
        calls.append(context)
        return {"source_id": "test:intercept", "target_id": BODY, "cover_bonus": cover}
    monkeypatch.setattr(redirection, "_PROVIDERS", [(0, "test:intercept", redirect)])
    monkeypatch.setattr(d20_rewrite, "rewrite", lambda *a: {"source_id": "test:roll", "operation": "replace", "natural_result": 10})
    return e, e.state.actors[ME], original, body, calls


def test_typed_damage_rider_and_pre_roll_checkpoint_follow_effective_target(monkeypatch):
    e, a, original, body, calls = setup(monkeypatch)
    targets = []
    real_checkpoint = type(e)._attack_checkpoint
    def checkpoint(self, actor, target, *args, **kwargs):
        targets.append(target.entity_id)
        return real_checkpoint(self, actor, target, *args, **kwargs)
    monkeypatch.setattr(type(e), "_attack_checkpoint", checkpoint)
    action = next(e.action_catalog[aid] for aid in a.action_ids if e.action_catalog[aid].target_kind == "HOSTILE_ENTITY")
    old_hp = original.current_hp
    ctx = Context(e, a, action, intent(e), {"numbers": {"attack_bonus": 100}, "range_ft": 5}, [original], original)
    block_attack(ctx, {"type": "attack", "count": 1,
        "on_hit": [{"type": "damage", "flat": 3}, {"type": "condition", "condition": "prone"}]})
    assert len(calls) == 1 and targets == [BODY]
    assert original.current_hp == old_hp and body.current_hp < 100
    assert any(c.condition_id.endswith("prone") for c in body.conditions.values())
    assert not any(c.condition_id.endswith("prone") for c in original.conditions.values())
    assert next(ev for ev in reversed(e.events) if ev.event_type == "ATTACK_ROLLED").target_ids == (BODY,)


def test_legacy_return_target_and_cover_apply_to_this_attack_only(monkeypatch):
    e, a, original, body, _ = setup(monkeypatch, 5)
    spec = {"attack_bonus": body.armor_class - 10, "range_ft": 5}
    assert not e._resolve_attack_spec(a, original, spec, intent(e), source_definition_id="test:attack")
    rolled = next(ev for ev in reversed(e.events) if ev.event_type == "ATTACK_ROLLED")
    assert rolled.payload["cover_bonus"] == 5 and spec["resolved_target_id"] == BODY
    monkeypatch.setattr(redirection, "_PROVIDERS", [])
    e._resolve_attack_spec(a, original, {"attack_bonus": 100, "range_ft": 5}, intent(e), source_definition_id="test:attack")
    assert next(ev for ev in reversed(e.events) if ev.event_type == "ATTACK_ROLLED").payload["cover_bonus"] == 0


def test_invalid_target_rolls_back_and_consumes_no_roll(monkeypatch):
    e, a, original, body, _ = setup(monkeypatch)
    body.position = Position(x=15, y=15)
    before, counter = e.state.model_dump(), e.roller.counter
    with pytest.raises(ValueError, match="illegal redirected"):
        with e._transaction("test:attack", "test:redirection", ME):
            e._resolve_attack_spec(a, original, {"range_ft": 5}, intent(e), source_definition_id="test:attack")
    assert e.state.model_dump() == before and e.roller.counter == counter


def test_legacy_attack_then_save_uses_bodyguard(monkeypatch):
    e, a, original, body, _ = setup(monkeypatch)
    # The attacker's own compiled melee action, carried as an attack-then-save
    # action (the fabricated-carrier pattern of test_lock13): the save routing
    # to the redirected target, not the carrier ability, is the rule here.
    carrier = next(e.action_catalog[aid] for aid in a.action_ids
                   if e.action_catalog[aid].target_kind == "HOSTILE_ENTITY")
    updates = {"attack_bonus": 100, "range_ft": 60, "save": SaveDefinition(ability="DEX", dc=14)}
    if carrier.damage is None:
        updates["damage"] = DiceSpec(count=1, sides=6)
    if not carrier.damage_type:
        updates["damage_type"] = "FORCE"
    action = carrier.model_copy(update=updates)
    e._resolve_attack_then_save(a, original, action, intent(e))
    saves = [r for r in e.rolls if r.reason.startswith("SAVE:")]
    assert saves and saves[-1].actor_id == BODY


def test_c3_attack_uses_redirected_target(monkeypatch):
    e, a, original, body, calls = setup(monkeypatch)
    from combat.character_runtime_adapter import CharacterCombatRuntimeEngine
    runtime = CharacterCombatRuntimeEngine.__new__(CharacterCombatRuntimeEngine)
    runtime.__dict__.update(e.__dict__)
    hp = original.current_hp
    assert runtime._resolve_character_attack(a, original, source_id="test:c3", attack_bonus=100,
        damage=None, fixed_damage=3, damage_type="FIRE", intent=intent(e), ranged=False)
    assert len(calls) == 1 and body.current_hp == 97 and original.current_hp == hp


def test_second_attack_context_returns_to_original_target(monkeypatch):
    e, a, original, body, _ = setup(monkeypatch)
    def once(engine, actor, target, request, context):
        if context["attack_index"] == 1:
            return {"source_id": "test:intercept", "target_id": BODY}
    monkeypatch.setattr(redirection, "_PROVIDERS", [(0, "test:intercept-once", once)])
    seen = []
    from combat import attack_notifications
    real_finish = attack_notifications.finish
    def finished(ctx, target, kind, spec, *, point="hit_final"):
        # The engine finishes each hit twice (hit_final, then hit_settled after
        # attached packets); record the strike once, at hit_final.
        if point == "hit_final":
            seen.append((target.entity_id, ctx.target.entity_id))
        return real_finish(ctx, target, kind, spec, point=point)
    monkeypatch.setattr(attack_notifications, "finish", finished)
    action = next(e.action_catalog[aid] for aid in a.action_ids if e.action_catalog[aid].target_kind == "HOSTILE_ENTITY")
    block_attack(Context(e, a, action, intent(e), {"numbers": {"attack_bonus": 100}, "range_ft": 5}, [original], original),
        {"type": "attack", "count": 2, "on_hit": [{"type": "damage", "flat": 1}]})
    assert seen == [(BODY, BODY), (AN, AN)]
