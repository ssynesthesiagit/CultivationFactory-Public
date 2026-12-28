"""What a fighter of the computer makes of people it cannot see."""
import numpy as np

from combat.daoheart.lens import Memory, bound, took, wasteful
from combat.daoheart.nature import C
from combat.daoheart.skill import minded

ME, PAL, FOE = "me", "pal", "foe"


def body(who, side, hp=50, top=60, ac=15, speed=30, at=(0, 0, 0), conditions=()):
    return who, side, False, True, True, hp, top, 0, ac, *at, speed, speed, True, True, True, conditions, False


def record(actors, foes, now, blows=(), life=()):
    return {"me": ME, "r": 1, "actors": actors, "rel": {a[0]: "S" if a[0] == ME else "A" if a[0] == PAL else "E" for a in actors}, "foes": foes, "now": now, "ev": list(blows), "life": list(life)}


def move(kind, total, at=(), attack=True):
    return {"k": kind, "tot": total, "true": total, "t": tuple(at), "caught": {}, "a": {"attack": attack}}


def test_a_blow_that_would_hit_a_friend_is_no_reason_to_stand_still():
    raw = {"cands": [move("ACTION", 90, [FOE]), move("MOVE", 10, attack=False), move("END_TURN", 0, attack=False)]}
    assert wasteful(raw, 0, [False] * 3).tolist() == [False, True, True]  # strike first
    assert wasteful(raw, 0, [True, False, False]).tolist() == [False, False, False]


def test_a_friend_out_of_sight_is_not_in_full_health():
    memory, near = Memory(), body(PAL, "us", hp=20, at=(3, 0, 0))
    memory.fill(record([body(ME, "us"), near], {}, 10))
    unseen = body(PAL, "us", hp=100, top=100, ac=0, speed=0, at=(9, 9, 0))  # what the game says of whoever is not seen
    raw = memory.fill(record([body(ME, "us"), unseen], {}, 14, blows=[(12, FOE, PAL, 7, "action:cut", 20, 7)]))
    friend = raw["actors"][1]
    assert friend[5:7] == (13, 60) and friend[9:12] == (3, 0, 0) and raw["unseen"] == {PAL}
    assert memory.fill(record([body(ME, "us"), unseen], {}, 16, life=[(15, PAL, None)]))["actors"][1][5] == 0  # word came that it fell


def test_an_enemy_out_of_sight_is_not_forgotten():
    memory = Memory()
    memory.fill(record([body(ME, "us"), body(FOE, "them", at=(5, 0, 0))], {FOE: (40, 60, 15)}, 10))
    raw = memory.fill(record([body(ME, "us")], {}, 12))
    assert raw["rel"][FOE] == "E" and raw["foes"][FOE] == (40, 60, 15) and raw["actors"][-1][9:12] == (5, 0, 0)


def test_whoever_changed_sides_is_still_known():
    """Catches: the fight that stopped for good when a former friend, now an enemy, was down or out of sight, and the same the other way round."""
    memory = Memory(); friend, enemy = body(PAL, "us", hp=20, ac=17), body(FOE, "them", hp=100, top=100, ac=0)
    memory.fill(record([body(ME, "us"), friend, enemy], {FOE: (40, 70, 15)}, 10))
    unseen = [body(who, side, hp=100, top=100, ac=0, speed=0) for who, side in ((PAL, "them"), (FOE, "us"))]
    raw = record([body(ME, "us"), *unseen], {}, 14, blows=[(12, FOE, PAL, 7, "action:cut", 20, 7)]); raw["rel"].update({PAL: "E", FOE: "A"})
    raw = memory.fill(raw)
    assert raw["foes"] == {PAL: (13, 60, 17)} and raw["actors"][2][5:9] == (40, 70, 0, 15)


def test_a_blow_costs_no_more_than_was_left_and_a_stance_holds_nobody():
    assert took((1, FOE, ME, 34, None, 10, 30)) == 14  # ten were left to lose, and a shield took four
    assert bound(body(ME, "us", conditions=("condition:typed.prone",))) and not bound(body(ME, "us", conditions=("condition:typed.state.rooted_spear_stance",)))


def test_a_common_fighter_always_thinks_of_the_best_scored_move():
    cand = np.zeros((12, len(C))); cand[11, C["end"]] = 1; no = np.zeros(12, bool); no[4] = True
    for question in map(str, range(50)):
        y = minded(np.arange(12.0), np.zeros(12), cand, no, 3, 2, question); left = set(np.flatnonzero(y > -99))
        assert {3, 11} <= left and len(left) == 4 and 4 not in left
