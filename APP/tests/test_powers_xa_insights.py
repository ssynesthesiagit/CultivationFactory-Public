"""Insights answered from data: one table per shared rule, so a change that stops one firing, lets it fire for the wrong
event or changes its number is caught by a real fight."""
import pytest

from combat import needle, typed_reactions
from combat.factory_compiler import PATH_POOLS
from path_keys import PATHS
from tests.foundation_fight import *
from tests.test_powers_path_insights import fight, status, walked

RAY, RAYS = "FIRE_TAL_SCORCHING_RAY_ART", "Scorching Ray Art"
BOLT = "tianxia.talent.lightning.current_beyond_the_skin_chain_bolt#chain_bolt"
ASH = "resource:named.ash_charge"
GIFT = "ancestral-bloodline-awakening"


def owner(iid, *more, **kw):
    return Fight(["insight." + iid, *more], **{"cl": 12, "qi": 10, **kw})


def picked(iid, pick, *more, **kw):
    return owner(iid, *more, picks={"insight." + iid: pick}, **kw)


def push(f, feet, direction="away"):
    f._give(FOE, {"type": "forced_movement", "applies_to": "target", "distance_ft": feet, "direction": direction})


def unarmed(f, owner):
    return next(a.source_definition_id for a in f.e.action_catalog.values() if a.owner_id == owner and "Unarmed" in a.display_name)


def triggered(f, iid):
    return sum(e.event_type == "PASSIVE_TRIGGERED" and e.source_definition_id == "insight." + iid for e in f.e.events)


# A push line must tell a push from a pull and a stopped push from a free one, or it pays out on every shove.
@pytest.mark.parametrize("iid,direction,wall,moved,lost", [
    ("giant-marrow-refinement", "away", False, 3, 0),
    ("giant-marrow-refinement", "toward", False, 2, 0),
    ("earth-ring-discipline", "away", False, 2, 0),
    ("earth-ring-discipline", "away", True, 0, 4),
])
def test_push_lines(iid, direction, wall, moved, lost):
    f = fight(iid, stamina=5)
    if direction == "toward":
        f.foe.position = f.foe.position.model_copy(update={"x": 8})
    x, hp = f.foe.position.x, f.foe.current_hp
    if wall:
        f.ally.position = f.foe.position.model_copy(update={"x": x + 1})
    push(f, 10, direction)
    assert (abs(f.foe.position.x - x), hp - f.foe.current_hp) == (moved, lost)


# The option chosen at creation decides which lines, resistances and answers exist at all.
def test_only_the_chosen_gift_works():
    f = picked(GIFT, "dragon+fire")
    hp = f.me.current_hp
    f.foe_hits(20, "FIRE")
    f.me_uses("Dragon Gift: Flight")
    assert (hp - f.me.current_hp, f.pool("qi")) == (10, 8) and "general_flight" in status(f.me)
    f = picked(GIFT, "phoenix+radiant")
    f.foe_hits(f.me.current_hp + 3, "FIRE")
    assert (f.me.current_hp, f.pool("qi")) == (1, 6)
    assert [picked(GIFT, g).e._ac_modifier(picked(GIFT, g).me) for g in ("tortoise", "fox")] == [1, 0]


# "Reduce the cost by 1, minimum 1" pays back what this technique cost, and never its last point.
@pytest.mark.parametrize("technique,button,paid", [(RAY, RAYS, 3), (BOLT, "Chain Bolt", 1)])
def test_a_cost_reduction_stops_at_one(monkeypatch, technique, button, paid):
    less, ask = "Costs 1 less (minimum 1)", needle.ask
    monkeypatch.setattr(needle, "ask", lambda *a, **k: [less] if less in a[5] else ask(*a, **k))
    f = owner("cremation-furnace-core", technique)
    f.me.resources[ASH] = 2
    f.me_uses(button, FOE)
    assert (10 - f.pool("qi"), f.me.resources[ASH]) == (paid, 1)


# An Insight's own pool exists for whoever has that Insight, fills on a fire kill, and pays only for what can still land.
def test_ash_charges():
    f = owner("cremation-furnace-core", RAY)
    assert f.me.resource_maximums[ASH] == 4
    f.me.resources[ASH] = 2
    f.me_uses(RAYS, FOE)
    assert f.me.resources[ASH] == 1
    f = owner("cremation-furnace-core", RAY)
    f.foe.current_hp = 1
    f.me_uses(RAYS, FOE)
    assert f.me.resources[ASH] == 1


# A benefit that needs Martial Focus held is gone without it, and one for unarmed attackers ignores other blows.
@pytest.mark.parametrize("focus,bare,lost", [(1, True, 4), (0, True, 0), (1, False, 0)])
def test_iron_shirt_needs_focus_and_a_bare_hand(focus, bare, lost):
    f = fight("iron-shirt-adept", focus=focus)
    hp = f.foe.current_hp
    f.foe_hits(10, source=unarmed(f, FOE) if bare else "test:attack")
    assert hp - f.foe.current_hp == lost


# Karmic Marks go on whoever hurt the owner and are spent by the owner's own hit.
def test_karmic_ledger_marks_and_collects():
    f = owner("karmic-ledger-within-the-core")
    f.foe_hits(5)
    marked = any("karmic_mark" in c.condition_id for c in f.foe.conditions.values())
    f.me_hits()
    assert marked and not any("karmic_mark" in c.condition_id for c in f.foe.conditions.values())


# The creature I hold in a clinch slows by five feet when its melee attack misses me; one I do not hold does not.
@pytest.mark.parametrize("held,speed", [(True, 25), (False, 30)])
def test_clinch_gate_answers_a_miss(held, speed):
    f = fight("clinch-gate-adept")
    if held:
        f._give(FOE, {"type": "condition", "condition": "grappled", "applies_to": "target"})
    f.foe_hits(die=2, source=unarmed(f, FOE))
    f.foe.conditions.clear()
    assert f.e._effective_speed(f.foe) == speed


# A paid line takes its price, and only after the printed run.
def test_avalanche_shoulder_after_a_run():
    f = fight("legacy-avalanche-shoulder", stamina=3, primary="stamina")
    walked(f, 2)
    f.me_hits()
    assert f.pool("stamina") == 2 and "prone" in status(f.foe)


# A Path's line that makes a technique cheaper does so for the turn's first one only (cost_reductions.quote).
def test_a_path_synergy_makes_one_technique_a_turn_cheaper():
    f = Fight(["TAL_SPACE_FOLD_STEP", "synergy.qi.space"], cl=10, qi=9)
    step = next(a for a in f.e.action_catalog.values() if a.owner_id == ME and "TAL_SPACE_FOLD_STEP" in a.source_definition_id and a.costs)
    before = f.me.resources["resource:core.qi"]
    for _ in range(2):
        f.e._spend_costs(f.me, step.costs, step.source_definition_id)
    price = dict(step.costs)["resource:core.qi"]
    assert before - f.me.resources["resource:core.qi"] == 2 * price - 1
    rows = {row["path_id"] for row in mechanics().values() if row.get("kind") == "path_synergy"}
    assert rows == {path for path in PATH_POOLS if PATHS[path]["primary"]}  # the names characters carry; a Gun keeper learns no Aspect


# "+30 ft range" on a Reaction: its trigger is heard as far away as it reaches.
def test_a_longer_range_reaches_what_a_reaction_answers():
    f = Fight(["TAL_FATE_TWIST_OF_FATE", "synergy.spirit.fate"], cl=10)
    assert {row["range_ft"] for row in f.e.typed_passive_rows[ME] if row["feature_id"] == "TAL_FATE_TWIST_OF_FATE"} == {60}


# "An enemy that attacks ... is marked": the mark is the attacker's, whoever it attacks.
def test_an_attack_on_an_ally_marks_the_attacker():
    f = Fight(["synergy.spirit.barrage"], cl=10, allies=["TAL_SPACE_FOLD_STEP"])
    typed_reactions.on_attacked(f.e, f.foe, f.ally, {"source_definition_id": unarmed(f, FOE)})
    assert "intent_read" in str(f.foe.conditions) and "intent_read" not in str(f.ally.conditions)
