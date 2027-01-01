"""Spiritual Bodies grow with the owner and never consume a separate birth choice."""
import pytest

from combat import table_advance, typed_reactions
from combat.factory_compiler import compile_character
from combat.spiritual_bodies import BODIES, options
from creation.menus import Menus
from creation.rows import being
from creation.walk import Walk
from tests.ai_tiers_fixtures import sheet
from tests.athletics_sweep_support import FOE, ME, _engine


def fighter(choice, cl):
    doc = sheet([], mechanics={}, cl=cl, name="Traveller")
    doc["being"] = being({"spiritual_body": [choice]})
    return compile_character(doc, actor_id=ME)


def test_optional_birth_and_mastery_survive_growth():
    assert being({"people": ["Human"]}) == {"people": "Human"}
    menus = Menus.__new__(Menus)
    menus.spiritual_bodies = list(options())
    walk = Walk.__new__(Walk)
    walk.wanted, walk.choices, walk.chapters, walk.quiet = {}, {}, {"origin": []}, False
    menus.spiritual_body(walk)
    assert not walk.choices and walk.chapters["origin"][0]["optional"]
    for option in options():
        if BODIES[option["id"].split(":")[0]].get("kin"):
            continue
        walk.wanted = {"spiritual_body": [option["id"]]}
        menus.spiritual_body(walk)
        assert walk.choices == walk.wanted
        birth = being({"core": ["a.b"], "spiritual_body": [option["id"]]})
        assert table_advance.normalized({**table_advance.empty(), "being": birth})["being"] == {
            "core": "a.b", "spiritual_body": option["id"].split(":")[0], "mastered": option["id"].endswith(":mastered")}


@pytest.mark.parametrize("key", [k for k, body in BODIES.items() if not body.get("kin")])
def test_one_gift_counter_shared_by_all_modes(key):
    if key in ("orchard_flesh", "pilgrim_skin"):
        engine = _engine(fighter(key, 15))
        actor = engine.state.actors[ME]
        before = actor.current_hp
        typed_reactions.on_creature_event(engine, actor, "turn_end")
        assert actor.current_hp == before - (4 if key == "pilgrim_skin" else 0)
    for mark, count in (("", 1), (":mastered", 2)):
        bundle = fighter(key + mark, 25)
        counters = [r for r in bundle["actor_template"]["resources"] if f"spiritual.{key}.gift" in r["resource_id"]]
        assert [r["initial"] for r in counters] == [count]
        assert any(r["feature_id"].endswith(".price") for r in bundle["typed_passives"])


@pytest.mark.parametrize("cl,loss", [(1, 1), (5, 2), (15, 4), (25, 6), (40, 10)])
def test_ice_costs_hp_without_casting(cl, loss):
    for mark, cost in (("", loss), (":mastered", 1)):
        engine = _engine(fighter("winter_well" + mark, cl))
        actor = engine.state.actors[ME]
        before = actor.current_hp
        typed_reactions.on_creature_event(engine, actor, "turn_end")
        assert actor.current_hp == before - cost


def test_healing_price_keeps_last_point_and_only_charges_once():
    engine = _engine(fighter("borrowed_heart", 25))
    actor, other = (engine.state.actors[key] for key in (ME, FOE))
    actor.current_hp = 5

    def heal(amount):
        return typed_reactions.on_healing_pending(engine, actor, amount, other, "gift", "hp")

    assert heal(4) == 1
    assert heal(12) == 12
