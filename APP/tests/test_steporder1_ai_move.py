"""STEPORDER1 regression: an automatic (computer) granted-movement choice stays put.

Stub-only: the rider picks, native paths and move are replaced, so only the
default answer that ordered_step offers the computer is observed.
"""
from types import SimpleNamespace

from combat.ext import granted_movement


def _cell(x, y):
    return SimpleNamespace(x=x, y=y, z=0)


def test_steporder_ai_move_default_stays_put(monkeypatch):
    from combat.ext import needle, rider_choices
    from combat import typed_executor
    from combat.ext import choice_prompt

    picks, moved = [], []
    paths = [SimpleNamespace(destination=_cell(5, 6), movement_cost_ft=5)]

    def fake_pick(engine, owner, key, name, options, *, subject, preferred=None, **kw):
        picks.append((key, list(options), preferred))
        if key.endswith("_order"):
            return ["after"]
        # ask() answers an automatic chooser with its preferred option, else the first option.
        return list(preferred[:1] if preferred else options[:1])

    monkeypatch.setattr(rider_choices, "pick", fake_pick)
    monkeypatch.setattr(needle, "cell_id", lambda c: f"cell:{c.x},{c.y}")
    monkeypatch.setattr(choice_prompt, "action_context", lambda *a, **k: {})
    monkeypatch.setattr(typed_executor, "_effect_refused", lambda ctx, eff: False)
    monkeypatch.setattr(typed_executor, "_subject_refused", lambda ctx, eff, actor: False)
    monkeypatch.setattr(granted_movement, "choices", lambda engine, actor, feet: paths)
    monkeypatch.setattr(granted_movement, "move", lambda *a, **k: moved.append(a) or True)

    actor = SimpleNamespace(entity_id="actor:ai", team_id="ally", active=True, position=_cell(3, 6),
                            display_name="AI")
    engine = SimpleNamespace(state=SimpleNamespace(actors={}), events=[])
    ctx = SimpleNamespace(engine=engine, actor=actor, source="source", intent=None,
                          action=SimpleNamespace(display_name="Read the Pulse"))
    row = {"order_choice": ["before", "after"], "distance_ft": 10, "name": "Read the Pulse",
           "choice_key": "battlefield_physician", "target": {"range_ft": 10}}

    granted_movement.ordered_step(ctx, row)

    move_pick = next(p for p in picks if p[0].endswith("_move"))
    assert move_pick[2] == ["cell:3,6"], "computer default must be stay put"
    assert "cell:3,6" in move_pick[1], "stay put must remain an offered option"
    assert not moved, "an automatic answer must not move the creature"
