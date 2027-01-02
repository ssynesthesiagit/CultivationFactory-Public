"""Brimming keepers at the table, through their ordinary buttons and replies."""
import pytest

from combat import flight, typed_reactions
from combat.factory_compiler import _every_row
from combat.living_sources import PATH, POOL
from combat.spiritual_bodies import BODIES, options
from creation import gun
from creation.menus import Menus
from creation.rows import being
from creation.walk import Walk
from tests import h1_support as h
from tests.test_gun import HEART, bout, insect, keeper, names


def fight(key, cl=10):
    sheet = keeper(cl)
    choices = {"spiritual_body": [key]}
    sheet["being"] = being(choices)
    sheet["gun"].append(insect("kiln_grub.open_the_flue", 2))
    sheet["path_and_subpath"].update(gun.birth({"choices": choices}))
    engine, me = bout(sheet)
    return engine, me, engine.state.actors[h.FOE]


def test_keeper_only():
    menu, walk = Menus.__new__(Menus), Walk.__new__(Walk)
    menu.spiritual_bodies = list(options())
    walk.quiet = True
    kin = [k for k, body in BODIES.items() if body.get("kin")]
    assert len(kin) == 12
    for path in ([], [PATH]):
        for key in kin:
            walk.choices, walk.wanted = {"path": path}, {"spiritual_body": [key]}
            menu.spiritual_body(walk)
            assert walk.choices["spiritual_body"] == ([key] if path else [])


@pytest.mark.parametrize("mark,loss", [("", 5), (":mastered", 2)])
def test_nectar_and_tide(mark, loss):
    e, me, _ = fight("red_spring" + mark)
    assert me.resource_maximums[POOL] == 30 + 3 * 4
    me.resources[POOL] = 17
    hp = me.current_hp
    typed_reactions.on_creature_event(e, me, "turn_start")
    assert me.resources[POOL] == 21
    typed_reactions.on_creature_event(e, me, "turn_end")
    assert me.current_hp == hp
    me.resources[POOL] += 1
    typed_reactions.on_creature_event(e, me, "turn_end")
    assert me.current_hp == hp - loss


def stamp(e):
    return h.use(e, HEART, h.FOE)


def test_every_drop_home():
    e, me, foe = fight("red_spring", 15)
    me.current_hp = 2
    h.use(e, "Every Drop Home")
    assert "Every Drop Home" not in names(e)
    h.script(e, [1] + [2] * 15)
    stamp(e)
    assert me.current_hp == 2 + (200 - foe.current_hp) // 2 > 2
    e.end_turn()
    e.end_turn()
    assert "Every Drop Home" in names(e)


def test_kin_and_every_door_open():
    e, me, foe = fight("chimney_child")
    for call, dice in (("Open the Flue", 9), ("Break the Brick", 3)):  # 6 and 2 at rank 2
        row = next(a for a in e.action_catalog.values() if a.display_name == "Kiln Grub · " + call)
        assert next(r for r in _every_row(row.parameters["typed"]["effects"]) if r.get("dice"))["dice"]["count"] == dice
    h.use(e, "Every Door Open")
    h.script(e, [1] + [2] * 8)
    stamp(e)
    assert h.held(foe, "condition:typed.state.smouldering")
    before = foe.current_hp
    h.script(e, [3] * 5)
    e.end_turn()
    assert before - foe.current_hp == 15


def test_extra_action():
    e, me, _ = fight("born_on_no_day")
    h.use(e, "The Hour Nobody Counted")
    stamp(e)
    assert me.action_available
    h.use(e, "Anvil Beetle · Heel Stamp", h.FOE)
    assert not me.action_available


@pytest.mark.parametrize("body,gift,condition", [
    ("mother_jar", "Lift the Lid", "poisoned"),
    ("seven_wicks", "All Seven", "blinded"),
    ("loom_ribs", "The Whole Web", "restrained"),
    ("the_unsaid_word", "Say It", "stunned"),
])
def test_saves(body, gift, condition):
    e, me, foe = fight(body)
    h.script(e, [1] + [4] * 10)
    events = h.use(e, gift, h.FOE if body in ("loom_ribs", "the_unsaid_word") else None)
    assert not me.bonus_action_available and h.held(foe, "condition:typed." + condition)
    assert next(x.payload["dc"] for x in events if x.event_type == "SAVE_ROLLED") == 15
    if body == "mother_jar":
        assert any(x.event_type == "DAMAGE_ROLLED" and x.payload["total"] == 40 for x in events)


@pytest.mark.parametrize("body", ["second_skeleton", "quarry_heart", "never_quite_woken"])
def test_incoming_hit(body, monkeypatch):
    h.no_saving_up(monkeypatch)
    e, me, _ = fight(body)
    me.current_hp = 1 if body == "second_skeleton" else 10
    if body == "never_quite_woken":
        h.use(e, "Somebody Else's Dream")
    h.script(e, [18, 18, 4] if body == "never_quite_woken" else [18, 4])
    h.attack(e, h.FOE, h.ME, bonus=30)
    if body == "second_skeleton":
        assert me.current_hp == 30 and me.reaction_available
    elif body == "quarry_heart":
        assert me.current_hp == 10 and not me.reaction_available and e._effective_speed(me) == 0
    else:
        assert me.current_hp == 8


def test_high_water():
    e, me, foe = fight("drowned_well")
    me.resources[POOL] = 20
    h.use(e, "High Water")
    assert me.resources[POOL] == 34
    h.script(e, [1] + [2] * 8 + [5] * 8)
    stamp(e)
    assert foe.current_hp == 160
    assert not h.held(me, "condition:typed.state.high_water")
    hp = me.current_hp
    typed_reactions.on_creature_event(e, me, "turn_end")
    assert me.current_hp == hp


def test_already_there():
    e, me, _ = fight("hollow_child")
    roll = next(x for x in e.events if x.event_type == "INITIATIVE_ROLLED" and x.actor_id == h.ME)
    assert roll.payload["expression"] == f"1d20+{me.initiative_bonus + 10}"
    assert flight.profile(e, me).speed_ft == e._effective_speed(me)
    assert any(x.event_type == "REACTION_RESOLVED" and x.source_definition_id == "spiritual.hollow_child.gift" for x in e.events)
