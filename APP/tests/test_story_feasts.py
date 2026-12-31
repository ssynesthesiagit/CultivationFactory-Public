"""What a town waits for and what people play."""
import json
from time import thread_time

from story import atlas, feasts, games, gm, mortal, sagas
from story.world import DAY, plain
from tests.story_play import selected, charts, disciple, play, unthreatened


def test_the_year_of_the_coats(play, monkeypatch):
    """An annual deed needs a scene, a choice and a roll. Neither the secret nor the tally belongs in the journal."""
    who, world = disciple(play)
    f = feasts.every()["The Hundred Elbows"]
    day = f["start"]
    with world.saving():
        unthreatened(world, who)
        world.set("clock", (day - 1) * DAY)
        scene = gm.Scene(world, who["party"])
        assert f["Eve"] in feasts.page(scene) and sagas.prices(scene)("old clothes", 5) == 5
        world.set("clock", day * DAY)
        assert sagas.prices(scene)("old clothes", 5) == 10
        assert f["True"] in feasts.page(scene)
        assert "A day before" in feasts.road(scene, "Baizha")
        assert f["name"] in scene.actor["data"]["year"]
    seen = play.act(who, "The tailor gives the date.", "TIME | 1 minute", text="When is the Hundred Elbows?")
    assert seen["you"]["year"][f["name"]] == f["date"] and f["True"] not in json.dumps(seen)
    play.act(who, "JOIN 0", "She hands you a coat.", "TIME | 1 minute", text="I try to match the faded blue.")
    monkeypatch.setattr(mortal.chance, "randint", lambda a, b: b)
    seen = play.act(who, "HOW 0", "The widow smiles.", "TIME | 1 minute", text="I hold it up to the sun.")
    assert any(f["Do"][0][2] in p for p in play.asked)
    assert "kept_feast" not in seen["you"]
    scene = gm.Scene(world, who["party"])
    ask = lambda *args: "JOIN 0"
    assert selected(feasts, scene, "I join.", ask)[1][2] == f["Do"][1]
    with world.saving():
        world.set("clock", (day + f["days"]) * DAY)
        assert f["After"] in feasts.page(scene) and sagas.prices(scene)("old clothes", 5) == 5
        world.set("clock", (day + feasts.YEAR) * DAY)
        assert selected(feasts, scene, "I join.", ask)[1][2] == f["Do"][0]


def test_a_master_shows_a_hand(play, monkeypatch):
    """The opponent has already chosen when the sign appears. Winning twice pays twice but earns only one prize."""
    monkeypatch.setattr(gm, "ENOUGH", 50)
    who, world = disciple(play, coin=300)
    g = next(g for g in games.every().values() if g["stakes"][0] > 0)
    master = next(iter(g["masters"]))
    stake = g["stakes"][0]
    monkeypatch.setattr(games, "here", lambda scene: iter([(g, master, True)]))
    monkeypatch.setattr(games, "plan", lambda m, g: m.update(sign=g["Tell"][0][2], move=g["Tell"][0][1]))
    monkeypatch.setattr(mortal.chance, "randint", lambda a, b: b)
    for i in range(2):
        with world.saving():
            unthreatened(world, who)
        seen = play.act(who, f"PLAY 0 {stake}", "She sits down.", "COIN | you | -5 CC | stake", text="I sit down to play.")
        assert seen["game"]["moves"] == list(g["moves"]) and seen["you"]["coin"] == 300 + (i - 1) * stake
        assert any(g["Tell"][0][2] in p for p in play.asked)
        seen = play.act(who, "MOVE 0", "She nods.", "TIME | 1 minute", text="I trace it with a finger.")
        while seen["game"]:
            seen = play.act(who, "She folds.", "TIME | 1 minute", text=seen["game"]["moves"][0])
        assert seen["you"]["coin"] == 300 + (i + 1) * stake and seen["you"]["prizes"] == [g["Prize"]]
    assert world.notes(world.named(master, "person")["id"], "fact", 1)
    assert [item["name"] for item in seen["you"]["items"]].count("A hinge") == 1


def test_play_across_the_table(play, monkeypatch):
    """Both must agree before a friend's stake is taken. The first choice remains private until the reply."""
    who, world = disciple(play, coin=200)
    friend, _ = disciple(play, party=who["party"], coin=200)
    g = next(g for g in games.every().values() if g["stakes"][0] > 0)
    stake = g["stakes"][0]
    monkeypatch.setattr(games, "here", lambda scene: iter([(g, "", False)]))
    with world.saving():
        unthreatened(world, who)
    play.act(who, f"PLAY 0 {stake}", "He waits.", "TIME | 1 minute", text="I challenge " + world.thing(friend["player"])["name"])
    assert world.thing(friend["player"])["data"]["coin"] == 200
    seen = play.act(friend, "Two stakes.", "TIME | 1 minute", text="I accept.")
    assert seen["you"]["coin"] == 200 - stake
    move = next(iter(g["moves"]))
    seen = play.act(who, "A closed hand.", "TIME | 1 minute", text=move)
    assert not seen["game"]["moves"] and move not in [line["text"] for line in seen["lines"]]
    monkeypatch.setattr(mortal.chance, "randint", lambda a, b: a)
    seen = play.act(friend, "CHEAT", "They see it.", "TIME | 1 minute", text="I cheat.")
    assert any(g["Cheat"].split(" | ")[2] in p for p in play.asked)
    play.act(friend, "He gives in.", "TIME | 1 minute", text="I concede.")
    assert world.thing(who["player"])["data"]["coin"] == 200 + stake


def test_every_feast_and_game_has_a_home(play, monkeypatch):
    """Each custom and game must work in a real town, with a real date, person and outcome."""
    who, world = disciple(play, coin=100000)
    scene = gm.Scene(world, who["party"])
    assert len(feasts.every()) == 112 and len(games.every()) == 32
    monkeypatch.setattr(mortal.chance, "randint", lambda a, b: b)
    with world.saving():
        feasts.hear(scene, "")
        world.set("clock", world.now + 3 * DAY)
        feasts.hear(scene, "")
        assert "The Hundred Elbows" in scene.actor["data"]["year"]
        for f in feasts.every().values():
            land, day = f["land"], f["start"]
            towns = atlas.towns(land) if "whole land" in f["towns"] else f["towns"]
            for town in towns:
                assert town in atlas.towns(land)
                assert (f, 0, "Day") in feasts.near(land, town, day)
                state = feasts.effects(world, land, town, day * DAY)
                assert state["prices"] or state["customs"]
                assert set(sagas._rates(state, land).values()) <= {"1/2", "2", "3"}
            assert len(f["Wrong"]) == 3 and all(len(wrong) == 2 for wrong in f["Wrong"])
            for deed in f["Do"]:
                feasts.act(scene, [], (f["name"], 0, deed, "JOIN"))
                assert deed[2] in feasts.act(scene, [], (f["name"], 0, deed, "HOW"))[1]
        for g in games.every().values():
            for name, (_, home, _, _) in g["masters"].items():
                land, town = home.split(", ")
                assert town in atlas.towns(land) and {land, "everywhere"}.intersection(g["lands"])
                assert (g["name"], name) in [(one["name"], who) for one, who, _ in games.tables(world, land, town, plain(g["where"]))]
                person = games.resident(scene, name)
                assert world.thing(person["place"])["name"] == town
            for move, (_, beats, _) in g["moves"].items():
                assert set(beats) <= g["moves"].keys() and any(move in vs for _, vs, _ in g["moves"].values())
            assert all(move in g["moves"] for _, move, _ in g["Tell"])
            games.sit(scene, [], g, name, None, g["stakes"][0])
            while "game" in scene.party["data"]:
                scene.party["data"]["game"].update(move=g["Tell"][0][1], cheats=False)
                _, result = games.act(scene, [], g["Move"][0][0])
            assert g["Prize"] in result
    charts(world, who, "empire")
    times = []

    def timed(fn):
        def measure(scene):
            start = thread_time()
            result = fn(scene)
            times.append(thread_time() - start)
            return result
        return measure

    monkeypatch.setattr(sagas, "prices", timed(sagas.prices))
    monkeypatch.setattr(games, "view", timed(games.view))
    play.game.view(who["party"], who["player"])
    print(f"{len(times)} calls for the town view took {sum(times)*1000:.2f} ms")
    assert sum(times) < .003
