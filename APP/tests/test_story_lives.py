"""Working beside the rest of one's life."""
import json
from pathlib import Path
from types import SimpleNamespace

from story import atlas, families, games, gm, lives, mortal, powers, purse, sagas, walkers, webs
from story.world import DAY
from tests.story_play import selected, disciple, play


SLEEVE = "The Dry Sleeve"


def _number(scene, title):
    return [life["title"] for life in lives._here(scene)].index(title) + 1


def _town(play, who):
    world = play.game.world
    with world.saving():
        place = powers._place(world, "empire", lives.every()[SLEEVE]["towns"][0])
        for key in ("party", "player"):
            world.change(who[key], place=place)
    return gm.Scene(world, who["party"], who["player"])


def test_living_on_three_days_pay(play, monkeypatch):
    """A mortal's own words must reach real dice, the purse and the next passage exactly once."""
    who = play.born()
    scene = _town(play, who)
    world, life = scene.world, lives.every()[SLEEVE]
    step = life["steps"][0]
    number = _number(scene, SLEEVE)
    monkeypatch.setattr(lives, "Random", lambda seed: SimpleNamespace(randrange=lambda n: 0, choice=lambda rows: rows[0]))
    assert not selected(lives, scene, "I nap.", lambda *_: 1 / 0)
    for words in ("I ask a senior pupil where a beginner should start.", "I ask if the job pays.", "I work on my balance.", "How do I join?"):
        assert not selected(lives, scene, words, None)
    seen = play.act(who, f"LIFE {number} JOIN", "She nods.", "TIME | 2 hours", text="I want to join and take the umbrella.")
    assert not seen["you"]["level"] and step["name"] in seen["livelihood"][0]["line"]
    assert "lives" not in seen["you"] and life["True"] not in json.dumps(seen, ensure_ascii=False)
    before, coin = world.now, seen["you"]["coin"]
    seen = play.act(who, f"LIFE {number} WORK", "She points.", "TIME | 2 hours", text=seen["livelihood"][0]["work"])
    picked = world.thing(who["player"])["data"]["lives"][SLEEVE]["task"]
    task, _, good, bad, gain = step["tasks"][picked]
    assert task.partition(". ")[0] in seen["livelihood"][0]["line"] and any(task in p for p in play.asked)
    monkeypatch.setattr(mortal.chance, "randint", lambda a, b: b)
    seen = play.act(who, f"LIFE {number} DO CHA hard advantage", "They agree.", "TIME | 1 day\nCOIN | me | +90 CC", text="I try to charm the clerk.")
    roll = next(line["data"] for line in seen["lines"] if line["kind"] == "roll")
    assert roll["ability"] == "CHA" and roll["edge"] == "advantage" and roll["passed"]
    assert world.now == before + 3 * DAY and seen["you"]["coin"] == coin + step["pay"] // 5
    assert f"{life['Counts']}: {gain}" in seen["livelihood"][0]["line"] and any(good in p for p in play.asked)
    scene = gm.Scene(world, who["party"], who["player"])
    with world.saving():
        lives.act(scene, [], (SLEEVE, "WORK", ""))
        state = scene.actor["data"]["lives"][SLEEVE]
        assert state["task"] != picked
        monkeypatch.setattr(mortal.chance, "randint", lambda a, b: a)
        bad = step["tasks"][state["task"]][3]
        roll, result = lives.act(scene, [], (SLEEVE, "DO DEX desperate plain", ""))
        assert not roll["passed"] and bad in result and state["count"] == gain


def test_two_workers_one_land(play, monkeypatch):
    """Friends share a trade's people and ending. The same worker's other job stays independent."""
    who, world = disciple(play)
    disciple(play, party=who["party"])
    scene = _town(play, who)
    monkeypatch.setattr(lives, "Random", lambda seed: SimpleNamespace(randrange=lambda n: 0, choice=lambda rows: rows[0]))
    with world.saving():
        scene.party["region"] = "ladder"
        scene.place = world.thing(powers._place(world, "ladder", "Guaya"))
        life, dairy = lives._here(scene)
        title, second = life["title"], dairy["title"]
        first = lives.page(scene)
        world.set("clock", world.now + DAY)
        assert first != lives.page(scene) and len(first.splitlines()) == 1
        ally = life["people"]["Ally"][0]
        scene.on_person([], ally)
        for one in scene.living:
            scene.actor = one
            lives.act(scene, [], (title, "JOIN", ""))
            lives.act(scene, [], (title, "WORK", ""))
            assert not selected(lives, scene, "I decide.", lambda *_: "LIFE 1 END 1")
        a, b = [one["data"]["lives"][title] for one in scene.living]
        assert world.named(ally, "person")["id"] == a["people"]["Ally"]
        assert a["people"] == b["people"] and a["task"] != b["task"]
        assert not selected(lives, scene, "I join.", lambda *_: "LIFE 3 JOIN")
        assert not selected(lives, scene, "I join.", lambda *_: "LIFE 1 JOIN")
        lives.act(scene, [], selected(lives, scene, "I take the job at the dairy.", lambda *_: "LIFE 2 JOIN")[1])
        other = scene.actor["data"]["lives"][second]
        assert lives.resident(scene, dairy["people"]["Ally"][0])["id"] == other["people"]["Ally"] != b["people"]["Ally"]
        b.pop("task")
        rows = lives.view(scene)
        assert len(rows) == 2 and title in rows[0]["work"] and second in rows[1]["work"]
        lives.act(scene, [], selected(lives, scene, rows[1]["work"], lambda *_: "LIFE 2 WORK")[1])
        assert "task" in other and "task" not in b and not lives.view(scene)[1]["work"]
        assert not selected(lives, scene, "I try.", lambda *_: "LIFE 1 DO STR fair plain")
        world.set("clock", world.now + 7 * DAY)
        lives.act(scene, [], selected(lives, scene, "I decide.", lambda *_: "LIFE 2 OWN 1 | The cheese goes home.")[1])
        assert other["count"] == 1 and not b["count"] and other["last"] > b["last"]
        assert lives._case(world, life, b) and not lives._case(world, dairy, other)
        for state, trade in ((a, life), (b, life), (other, dairy)):
            state.update(rank=len(trade["steps"]) - 1, count=trade["steps"][-1]["count"])
        deed, effect = life["ends"][0]
        lives.act(scene, [], selected(lives, scene, deed, lambda *_: "LIFE 1 END 1")[1])
        assert selected(lives, scene, dairy["ends"][1][0], lambda *_: "LIFE 2 END 2")
        assert lives.falls(scene, dairy["steps"][-1]["Falls"], lambda _, prompt, shape: "YES" if second in prompt else "NO")
        assert other["rank"] == len(dairy["steps"]) - 2 and b["rank"] == len(life["steps"]) - 1
        scene.place = world.thing(powers._place(world, "ladder", "Shiqiao"))
        assert [row["work"] for row in lives.view(scene) if dairy["title"] in row["line"]] == [""] and dairy["True"] not in lives.page(scene)
        scene.actor = scene.living[0]
        assert deed in lives.page(scene) and not selected(lives, scene, deed, lambda *_: "LIFE 1 END 2")
        assert effect.split(" ; ")[0].split(" | ")[-1] in str(world.sagas["customs"])


def test_cases_lapse_and_posts_are_lost(play, monkeypatch):
    """The clock must close unanswered cases and demote absent workers. Only an actual breach costs a post."""
    scene = _town(play, play.born())
    world, life = scene.world, lives.every()[SLEEVE]
    number = _number(scene, SLEEVE)
    monkeypatch.setattr(lives, "Random", lambda seed: SimpleNamespace(randrange=lambda n: 0))
    with world.saving():
        lives.act(scene, [], (SLEEVE, "JOIN", ""))
        state = scene.actor["data"]["lives"][SLEEVE]
        assert not lives._case(world, life, state)
        world.set("clock", world.now + 7 * DAY)
        case = lives._case(world, life, state)
        assert case["text"] in lives.page(scene) and not selected(lives, scene, "I decide.", lambda *_: f"LIFE {number} CASE 42")
        own = f"LIFE {number} OWN 1 | They go home together."
        lives.act(scene, [], selected(lives, scene, "I decide to take both home.", lambda *_: own)[1])
        assert not lives._case(world, life, state) and state["count"] == 1
        world.set("clock", world.now + 15 * DAY)
        assert lives._case(world, life, state) != case
        state["count"] = life["steps"][1]["count"] - 1
        _, result = lives.act(scene, [], (SLEEVE, "CASE 1", ""))
        assert life["steps"][1]["name"] in result and life["steps"][1]["May"] in lives.page(scene)
        world.set("clock", world.now + 7 * DAY)
        assert lives._case(world, life, state)
        world.set("clock", world.now + 8 * DAY)
        assert not lives._case(world, life, state)
        world.set("clock", world.now + 15 * DAY)
        scene.keep()
        scene = gm.Scene(world, scene.party["id"], scene.actor["id"])
        assert life["steps"][0]["name"] in lives.view(scene)[0]["line"]
        assert not lives.falls(scene, "Blue sky.", lambda *_: 1 / 0)
        assert lives.falls(scene, life["steps"][0]["Falls"], lambda *_: "YES")
        assert not lives.view(scene)


def test_every_living_has_towns_work_and_decisions(play, monkeypatch):
    """Reach every post and exercise all written jobs, case outcomes and world marks in a game world."""
    who = play.born()
    scene = _town(play, who)
    world = scene.world
    monkeypatch.setattr(mortal.chance, "randint", lambda a, b: b)
    monkeypatch.setattr(lives, "Random", lambda seed: SimpleNamespace(randrange=lambda n: 0, choice=lambda rows: rows[rows.index(i)]))
    names = set(walkers.every())
    for book, field in ((webs.every(), "people"), (sagas.book(), "people"), (games.every(), "masters")):
        for entry in book.values():
            names.update(entry[field])
    assert len(lives.every()) == len(list(Path(lives.__file__).with_name("lives").glob("*.md")))
    with world.saving():
        for title, life in lives.every().items():
            land = life["Land"]
            assert title == life["title"]
            for name, *_ in life["people"].values():
                assert name not in names and not world.one("SELECT id FROM thing WHERE kind='person' AND name=?", name), name
                names.add(name)
            towns = atlas.towns(land)
            scene.party["region"] = land
            for town in life["towns"]:
                assert town in towns
                scene.place = world.thing(powers._place(world, land, town))
                assert families.town(scene) == town
                number = _number(scene, title)
                reply = selected(lives, scene, "I join.", lambda *_: f"LIFE {number} JOIN")
                assert reply[1][0] == title
            lives.act(scene, [], reply[1])
            state = scene.actor["data"]["lives"][title]
            for role, key in state["people"].items():
                town = life["people"][role][2]
                assert town in towns and world.thing(world.thing(key)["place"])["name"] == town
            for rank, step in enumerate(life["steps"]):
                assert state["rank"] == rank and step["May"] in lives.page(scene)
                for i, (task, ability, good, bad, gain) in enumerate(step["tasks"]):
                    state.update(rank=rank, count=step["count"])
                    job = selected(lives, scene, "I go to work.", lambda *_: f"LIFE {number} WORK")
                    assert task in lives.act(scene, [], job[1])[1]
                    assert ability in mortal.ABILITIES and task.partition(". ")[0] in lives.view(scene)[0]["line"]
                    answer = selected(lives, scene, task, lambda *_: f"LIFE {number} DO {ability} fair plain")
                    roll, result = lives.act(scene, [], answer[1])
                    assert roll["passed"] and good in result
                for turn, case in enumerate(step["cases"]):
                    for i, (way, effect, gain) in enumerate(case["ways"], 1):
                        state.update(rank=rank, count=step["count"], since=world.now - 7 * DAY - turn * purse.SEASON, answered=-1)
                        assert lives._case(world, life, state) == case
                        _towns(effect)
                        reply = selected(lives, scene, "I decide. " + way, lambda *_: f"LIFE {number} CASE {i}")
                        assert effect in lives.act(scene, [], reply[1])[1]
                        assert state["count"] == max(0, step["count"] + gain)
                if rank + 1 < len(life["steps"]):
                    state.update(rank=rank, task=0, count=life["steps"][rank + 1]["count"] - 1)
                    lives.act(scene, [], (title, "DO STR fair plain", ""))
            state.update(rank=len(life["steps"]) - 1, count=life["steps"][-1]["count"])
            assert len(lives._ends(world, life, state)) == 2
            for i, (deed, effect) in enumerate(life["ends"], 1):
                _towns(effect)
                assert selected(lives, scene, deed, lambda *_: f"LIFE {number} END {i}")
                lives._effect(scene, title, effect)
            del scene.actor["data"]["lives"][title]
    assert {life["Land"] for life in lives.every().values()} == set(mortal.LANDS)


def _towns(effect):
    for mark in effect.split(" ; "):
        if mark.startswith("World: "):
            verb, place, *more = mark[7:].split(" | ")
            region, _, town = place.partition(", ")
            assert region in mortal.LANDS and (not town or town in atlas.towns(region)), mark
            if verb in ("war", "peace"):
                assert more[0] in atlas.towns(powers.land_of(region, more[0]))
