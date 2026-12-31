"""What a character reads and what people live by."""
from functools import cache
import json
from unittest.mock import Mock

from story import atlas, creeds, gm, mortal, papers, powers
from tests.story_play import selected, disciple, play, unthreatened


def _ford(play, monkeypatch, tmp_path):
    who, world = disciple(play)
    (tmp_path / "papers").mkdir()
    (tmp_path / "papers/ford.md").write_text("""# The ferry bill
Lands: empire
True: The clerk pocketed the fare.
Together: Both fares went to one clerk.
Ends: empire, Baizha | Ask the clerk for the second fare. | He empties his left shoe. | coin 40

## Ferry rates | notice
Lies: empire, Baizha | wall
Looks: A thumbprint in tar.
Text:
One copper.
Pay once.
Close: A second thumbprint hides under the first.

## Fare paid | bill
Lies: empire, Baizha | inn
Looks: A pink slip.
Text:
Two coppers received.
""")
    (tmp_path / "creeds.md").write_text("""## The Ferrymen | custom
Where: empire
Who: boatmen
Holds: A fare pays for both banks.
Daily: They turn a copper over.
Argues: "Which bank keeps the river?"
Argues: "You came back."
Argues: "Go swim."
Breaks: What of the drowned?
True: There is one ferry.
Quarrel: The Walkers | Tolls.
Law: No law.
Join: Return a passenger's fare. | A free crossing. | Never charge twice.
Leave: Pay for both banks.
## The Walkers | school
Where: empire
Who: walkers
Holds: A road costs nothing.
Daily: They go barefoot.
Argues: "Count my steps."
Argues: "Who laid the dust?"
Argues: "Keep walking."
Breaks: Who mends the road?
True: Roads cost money.
Quarrel: The Ferrymen | Dust.
Law: No law.
Join: Mend a road. | Dry shoes. | Never ride.
Leave: Return the shoes.
""")
    for module in (creeds, papers):
        monkeypatch.setattr(module, "HERE", tmp_path)
        monkeypatch.setattr(module, "every", cache(module.every.__wrapped__))
    monkeypatch.setattr(creeds, "local", cache(creeds.local.__wrapped__))
    monkeypatch.setattr(papers, "homes", cache(papers.homes.__wrapped__))
    with world.saving():
        unthreatened(world, who)
    return who, gm.Scene(world, who["party"], who["player"])


def test_paper_on_the_wall(play, monkeypatch, tmp_path):
    """A public sheet stays put, is readable by another party and is copied without its private history."""
    who, scene = _ford(play, monkeypatch, tmp_path)
    dice = Mock()
    dice.randrange.return_value = 0
    dice.choice.side_effect = lambda rows: rows[0]
    monkeypatch.setattr(papers, "Random", lambda seed: dice)
    seen = play.act(who, "You read the notice.", "TIME | 1 minute", text="I read the notice on the wall.")
    assert seen["papers"][0]["about"] == "One copper.\nPay once."
    assert any((line["data"] or {}).get("paper") == seen["papers"][0] for line in seen["lines"])
    assert not any(word in json.dumps(seen) for word in ("pocketed", "second thumbprint", "second fare", "read_papers"))
    assert not any(item["name"] == "Ferry rates" for item in seen["you"]["items"])
    world = scene.world
    scene = gm.Scene(world, who["party"])
    assert papers.posted(scene) == ["Ferry rates"]
    assert not papers.find(scene, "sleep", "inn")
    assert not selected(papers, scene, "I sell the notice.", lambda *_: "SELL 0")
    assert not papers.matters(scene, "I go fishing.")
    assert "pocketed" in papers.matters(scene, "I think about Ferry rates.")
    monkeypatch.setattr(mortal.chance, "randint", lambda a, b: b)
    play.act(who, "CLOSE 0", "The print is doubled.", "TIME | 1 minute", text="I inspect the notice closely.")
    assert any("second thumbprint" in q for q in play.asked)
    other, _ = disciple(play)
    seen = play.act(other, "COPY 0", "You take down the words.", "TIME | 1 hour", text="I copy the notice.")
    assert seen["papers"][0]["name"] == "Ferry rates"
    assert any(item["name"] == "Copy of Ferry rates" for item in seen["you"]["items"])


def test_paper_passes_and_ends_once(play, monkeypatch, tmp_path):
    """Passing the thing away leaves a journal entry. Only two different sheets and the deed can pay, once in the world."""
    who, scene = _ford(play, monkeypatch, tmp_path)
    world, one = scene.world, scene.actor
    words = "Ask the clerk for the second fare."
    with world.saving():
        papers.take(scene, "Fare paid")
        papers.read(scene, [], "Fare paid")
        assert not selected(papers, scene, words, lambda *_: "END 0")
        guest = world.add("person", "Lin Sewen", "a cook", region="empire", place=scene.place["id"])
        def do(words, reply):
            kind, choice = selected(papers, scene, words, lambda *_: reply)
            assert kind == "paper"
            return papers.act(scene, [], choice)
        do("I give the pink slip to Lin Sewen", "GIVE 1")
        assert scene.items(guest)[0]["name"] == "Fare paid"
        papers.take(scene, "Fare paid", copy=True)
        coin = one["data"]["coin"]
        do("I sell the copied pink slip.", "SELL 0")
        assert one["data"]["coin"] == coin + 3
        assert not any("paper" in i["data"] for i in scene.items(one["id"]))
        papers.read(scene, [], "Ferry rates")
        assert [row["name"] for row in papers.view(one)] == ["Fare paid", "Ferry rates"]
        assert not selected(papers, scene, words, lambda *_: "END 23")
        coin = one["data"]["coin"]
        assert "shoe" in do(words, "END 0")[1]
        assert one["data"]["coin"] == coin + 40
        assert not selected(papers, scene, words, lambda *_: "END 0")


def test_creed_neighbours_and_price(play, monkeypatch, tmp_path):
    """A witnessed argument changes other people's minds. A deed earns help elsewhere and breaking the terms ends it."""
    who, scene = _ford(play, monkeypatch, tmp_path)
    world = scene.world
    monkeypatch.setattr(creeds, "belief", lambda s, p: "The Ferrymen" if p["name"] in ("Ren Lu", "Pei Min") else None)
    with world.saving():
        ids = [world.add("person", name, "boatman", place=scene.place["id"], region="empire") for name in ("Ren Lu", "Pei Min")]
    play.act(who, "ARGUE 0", "Ren Lu admits defeat before the crowd.", "TIME | 1 minute", "YES 0", text="I argue with Ren Lu about the fare.")
    assert [world.bond(i, who["player"]) for i in ids] == [-2, -1]
    assert any("What of the drowned?" in q and "Which bank" in q for q in play.asked)
    words = "I return a passenger's fare."
    seen = play.act(who, "The passenger takes it.", "TIME | 1 minute", "YES 0", text=words)
    assert seen["you"]["creeds"] == {"The Ferrymen": words}
    assert all(secret not in json.dumps(seen) for secret in ("What of the drowned?", "There is one ferry."))
    scene = gm.Scene(world, who["party"])
    with world.saving():
        scene.place = world.thing(powers._place(world, "empire", "Slagmouth"))
        assert "free crossing" in creeds.page(scene, "I ask for a boat.", None)
    seen = play.act(who, "They pay again.", "TIME | 1 minute", "YES 0", text="I charge twice.")
    assert not seen["you"]["creeds"]
    assert "Pay for both banks" in creeds.page(gm.Scene(world, who["party"]), "I walk.", None)


def test_every_paper_and_creed(play, monkeypatch):
    """Every written sheet has one reachable home and a working ending. Every creed has believers in its own places."""
    who, world = disciple(play)
    scene = gm.Scene(world, who["party"])
    dice = Mock()
    dice.randrange.return_value = 0
    world.seed = 71

    def arrive(land, town):
        scene.party["region"] = land
        where = scene.place = world.thing(powers._place(world, land, town))
        if town == scene.land["map"]["town"]:
            scene.homes[scene.land["start"], scene.land["sect"]] = {where["id"]}
    with world.saving():
        for name, p in papers.every().items():
            land = p["land"]
            town = scene.departed = papers.homes(world.seed, land)[name]
            assert town in atlas.towns(land) and p["spot"] in papers.SPOTS, name
            arrive(land, town)
            dice.choice.side_effect = lambda rows: rows[rows.index(name)]
            with monkeypatch.context() as patch:
                patch.setattr(papers, "Random", lambda seed: dice)
                world.set("clock", world.now + papers.WEEK)
                assert papers.find(scene, "walk" if p["town"] == "road" else "you", p["spot"]), name
                papers.found(scene)
            assert papers.view(scene.actor)[-1]["about"] == p["text"]
        for p in papers.every().values():
            if p["key"] in world.setting("paper ends", []):
                continue
            at, how, text, _ = p["story"]["Ends"]
            land, town = at.split(", ", 1)
            assert town in atlas.towns(land)
            arrive(land, town)
            _, choice = selected(papers, scene, how, lambda _, q, shape: next(line.partition(":")[0] for line in q.splitlines() if line.startswith("END ") and line.partition(": ")[2].partition(" · ")[0] == how))
            assert text in papers.act(scene, [], choice)[1]
        beliefs = creeds.every()
        assert len(beliefs) == 59
        assert creeds.keepers()["Sister Ruo"] == "The River Register"
        for name, row in beliefs.items():
            assert all(row[field] for field in ("kind", "Where", "Who", "Holds", "Daily", "Breaks", "True", "Law", "Leave")), name
            assert len(row["Argues"]) == len(row["Join"]) == 3 and all(row["Argues"] + row["Join"]), name
            rival, quarrel = row["Quarrel"].split(" | ")
            assert rival in beliefs and quarrel, name
            for at in row["Where"]:
                land, _, town = at.partition(", ")
                assert land in mortal.LANDS, at
                town = town or next(iter(atlas.towns(land)))
                assert town in atlas.towns(land) and name in creeds.local(land, town)
                arrive(land, town)
                assert name in creeds.here(scene)
                people = (dict(id=0, name=f"Guest {i}", about=row["Who"], data={}) for i in range(1000))
                person = next(p for p in people if creeds.belief(scene, p) == name)
                told = creeds.voice(scene, person)
                assert row["Daily"] in told and sum(line in told for line in row["Argues"]) == 1
                assert row["True"] not in told and row["Breaks"] not in told
        name = "Two Bowls Downhill"
        deed, help_, cost = beliefs[name]["Join"]
        arrive("yamato", "Hot Sand")
        scene.began = scene.place
        monkeypatch.setattr(scene, "before", lambda: ("", deed))
        creeds.settle(scene, ("join", name))
        arrive("yamato", "Kumaki")
        told = creeds.page(scene, "I ask for help.", None)
        assert help_ in told and cost in told
