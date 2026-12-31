"""Replay a seed, finish without secrets, and keep discoveries across visits."""
import json
from types import SimpleNamespace

from combat.land import build
from dungeons import STYLES, generate, run


def test_replay_and_reach_the_keeper_without_any_secret():
    for style in STYLES:
        for size in (7, 10, 14):
            plan = generate(style, "river", 5, size)
            assert plan == generate(style, "river", 5, size)
            rooms = plan["rooms"]
            reached = set()
            todo = [plan["entrance"]]
            while todo:
                key = todo.pop()
                if key not in reached:
                    reached.add(key)
                    room = rooms[key]
                    todo.extend(to for d, to in room["exits"].items() if d not in room["hidden"])
            assert len(reached) == size - 1 and plan["end"] in reached
            assert all(rooms[key]["kind"] != "secret" for key in reached)


def test_fight_uses_the_room_the_party_walked_into():
    floor = generate("tomb", "ink", 4)
    room = next(r for r in floor["rooms"].values() if r["kind"] == "battle")
    plan = room["plan"]
    board, report, wrong = build(plan, int(room["id"]))
    assert report["way"] and not wrong
    assert [board["width_squares"], board["height_squares"]] == plan["size"]
    assert len(board["walls"]) >= 8 + len(plan["chamber"]["doors"])
    assert sorted(board["materials"][0]["cells"]) == sorted(plan["chamber"]["hazards"])
    assert all(d not in plan["chamber"]["doors"] for d in room["hidden"])


def test_only_found_doors_reach_the_page_and_the_search_survives_reload(tmp_path, monkeypatch):
    table = SimpleNamespace(token_urls=lambda ids: {"one": "scout.png"})
    state = SimpleNamespace(combat=SimpleNamespace(userdata_root=tmp_path), agent_seats=SimpleNamespace(table=table))
    hero = dict(id="one", name="Scout", body=dict(hp=12, level=3, skills={"Perception": 7}, scores=dict.fromkeys(run.mortal.ABILITIES, 16), pools={}), data={})
    monkeypatch.setattr(run, "_hero", lambda combat, pid: hero)
    opts = dict(style="kiln", seed="glow", level=3, size=7)
    floor = generate(**opts)
    room = next(r for r in floor["rooms"].values() if r["hidden"] and r["kind"] != "secret")
    first = run.start(state, opts | dict(party=["one"]))
    direction = next(d for d, k in floor["rooms"][first["here"]]["exits"].items() if k == room["id"])
    here = run.act(state, first["id"], "go:" + direction)
    door = room["hidden"][0]
    secret = floor["rooms"][room["exits"][door]]
    assert door not in here["rooms"][-1]["exits"]
    assert secret["name"] not in json.dumps(here) and secret["find"] not in json.dumps(here)
    monkeypatch.setattr(run.mortal.chance, "randint", lambda *_: 20)
    run.act(state, first["id"], "search")
    found = run.view(state, first["id"])
    assert found["party"][0]["portrait"] == "scout.png"
    assert found["rooms"][-1]["exits"][door] is None
    assert "search" not in {row["id"] for row in found["actions"]}


def test_next_fight_keeps_wounds_chakra_and_daily_uses_after_a_short_rest():
    from path_keys import CORE_IDS
    pool = CORE_IDS["chakra"]
    hero = dict(body=dict(hp=27, level=3, pools={"Chakra Points": 13}, paths={}), data={})
    actor = SimpleNamespace(current_hp=16, resources={pool: 12, run.arena.HIT_DICE: 0})
    run._after(hero, actor, {"daily": [0, "long rest", "Daily power"], "short": [0, "short rest", "Brief power"]})
    run.mortal.rest(hero, False)
    next_fight = run._starting(hero)
    assert next_fight["current_hp"] == 16
    assert next_fight["cp"] == {pool: 12, run.arena.HIT_DICE: 0, "daily": 0}


def test_pack_leaders_use_their_theme_and_pay_for_their_template():
    from combat import creatures
    from creatures import beast
    from dungeons import DIFFICULTIES

    found = set()
    for style, theme in STYLES.items():
        for difficulty, (_, _, count, weights) in DIFFICULTIES.items():
            for seed, level in (("0", 2), ("0", 12), ("1", 12), ("3", 10)):
                floor = generate(style, seed, level, difficulty=difficulty)
                for room in floor["rooms"].values():
                    if not room["foes"]:
                        continue
                    leader, *pack = room["foes"]
                    assert len(pack) == count - 1
                    assert all("template" not in other.get("build", {}) for other in pack)
                    build = leader.get("build", {})
                    if form := build.get("template"):
                        assert form in theme["templates"] and form in weights
                        assert form != "primordial" or room["kind"] == "lord"
                        assert build["cl"] + 1 + beast.TEMPLATES[form]["hd"] // 4 <= level
                        made = beast.build(**build)
                        assert creatures._strength(made["body"], made["template"])[0] <= level
                        if form not in found:
                            page = creatures.sheet(build)
                            assert made["template"]["trait"] in {row["name"] for row in page["own_abilities"].values()}
                            found.add(form)
    assert found == set(beast.TEMPLATES)


def test_a_drawn_fight_sends_the_party_back_a_room(tmp_path, monkeypatch):
    floor = generate("kiln", "glow", 3, 7)
    held = next(r for r in floor["rooms"].values() if r["foes"])
    before = next(k for d, k in held["exits"].items() if d not in held["hidden"])
    hero = dict(id="one", name="Scout", portrait="", body=dict(hp=12, level=3, skills={}, scores=dict.fromkeys(run.mortal.ABILITIES, 10), pools={}), data={"project": "one"})
    saved = dict(id="r", style="kiln", seed="glow", level=3, size=7, difficulty="standard", auto=True, party=[hero], status="fighting", match="m",
                 seen=[before, held["id"]], here=held["id"], cover={}, searched=[], opened=[], rested=[], solved=[], loot=[], roll=None, message="")
    result = SimpleNamespace(winning_team_id=None, reason="Maximum round limit reached.")
    engine = SimpleNamespace(state=SimpleNamespace(actors={}, terminal_result=result))
    state = SimpleNamespace(combat=SimpleNamespace(userdata_root=tmp_path, _load_session=lambda match: SimpleNamespace(engine=engine)))
    monkeypatch.setattr(run.arena, "over", lambda combat, match: True)
    run._save(state, saved)
    page = run.view(state, "r")
    assert (page["here"], page["status"], page["match"]) == (before, "exploring", None)
    assert any(a["id"].startswith("go:") and run._doors(saved, floor["rooms"][before])[a["id"][3:]] == held["id"] for a in page["actions"])
