"""Details that belong to the people who see them."""
import json
from functools import cache

from story import atlas, dao, gm, mortal, powers, webs
from story.world import DAY
from tests.story_play import selected, disciple, play, unthreatened


def _ford(play, monkeypatch, tmp_path):
    who, world = disciple(play)
    for key in ("ford", "conspiracy"):
        ordinary = key == "ford"
        rows = ["# Night Ford", "Lands: empire", "Flows: Boats at noon.", "Sign: An ivory ring.",
                "Betrayal: Your oars are broken.", "Broken: The ferry is free."]
        if ordinary:
            rows += ["Kind: company", "True: Old friends.", "Way in: Bring back the drift net from the island in the reeds.", "Does: lend | In coin.", "Does: hide | Three nights on a boat."]
        else:
            rows += ["Kind: conspiracy", "Rule: First boat.", *["True " + letter + ": Reading " + letter for letter in "ABC"]]
        for i, town in enumerate(("Baizha", "Slagmouth")):
            name = "Len" if ordinary else "Tao"
            rows += [f"## {name}{i} | oarsman, he, 31 | empire, {town} | 2 body", "Seen: A wet cap.", "Seen: A straw coat.",
                     "Seen: A dry pole.", "Cover: He rows.", f"Knot: He knows {name}{1-i}.", "Wants: A cloak.", "Says: Hello.", "Knows: The ford."]
        if not ordinary:
            rows += ["## Marks", *[f"- empire, any town | Tao0 | A stone {i}. | A turn {i}." for i in range(5)],
                     "## Stirs", "- 1 | A tea.", "## Ends", "- Lost | Drop it | Silence."]
        (tmp_path / (key + ".md")).write_text("\n".join(rows))
    monkeypatch.setattr(webs, "SHELF", tmp_path)
    monkeypatch.setattr(webs, "every", cache(webs.every.__wrapped__))
    monkeypatch.setattr(webs, "homes", cache(webs.homes.__wrapped__))
    with world.saving():
        unthreatened(world, who)
    return who, gm.Scene(world, who["party"], who["player"])


def test_web_in_passing(play, monkeypatch, tmp_path):
    """A private sight can be ignored. Only an approach brings that person over."""
    who, scene = _ford(play, monkeypatch, tmp_path)
    monkeypatch.setattr(mortal.chance, "randrange", lambda n: int(n == 12))
    monkeypatch.setattr(mortal.chance, "choice", lambda rows: next(row for row in rows if row[0] == "Len0"))
    with scene.world.saving():
        assert not webs.glimpse(scene, False, False)
        line = webs.glimpse(scene, False, True)
        assert "A wet cap." in line and "no hint" in line and "Len" not in line and "Ford" not in line
        assert not webs.glimpse(scene, False, True)
        assert not selected(webs, scene, "I sharpen my blade.", None)
        scene.keep()
        scene = gm.Scene(scene.world, who["party"])
        scene.world.set("clock", scene.world.now + 7 * DAY)
        assert "A straw coat." in webs.glimpse(scene, False, True)


def test_web_across_towns(play, monkeypatch, tmp_path):
    """A spoken approach and a deed bring trust, real money and shelter elsewhere for a single favour."""
    who, scene = _ford(play, monkeypatch, tmp_path)
    world = scene.world
    with world.saving():
        scene.actor["data"]["webs"] = dict(at=world.now, seen={"Len0": [0, 1]})
        scene.keep()
    play.act(who, "MEET 0", "Len0 rows.", "TIME | 1 minute", text="I ask about the wet cap.")
    assert any("He rows." in q and "He knows Len1." not in q for q in play.asked)
    assert world.named("Len0", "person")["data"]["path"] == "Body Refining"
    monkeypatch.setattr(mortal.chance, "randint", lambda a, b: b)
    coin = world.thing(who["player"])["data"]["coin"]
    assert not any(row.code.startswith("HELP") for row in webs.entries(gm.Scene(world, who["party"]), "I ask Len0 for a loan."))
    assert play.act(who, "MEET 0", "Len0 laughs.", "TIME | 1 minute", text="I ask Len0 for a loan.")["you"]["coin"] == coin  # a storyteller may say so, and a stranger gets nothing
    play.act(who, "MEET 0", "YES 0", "Len0 takes the net.", "NONE", text="I bring the drift net back from the island in the reeds and ask Len0 about the coat.")
    scene = gm.Scene(world, who["party"])
    assert "ford" in webs.kept(scene.actor)["trust"] and all(any(fact in q for q in play.asked) for fact in ("An ivory ring.", "He knows Len1."))
    with world.saving():
        scene.place = world.thing(powers._place(world, "empire", "Slagmouth"))
        scene.keep()
    assert "Len1" in webs.page(scene)
    favour = next(row for row in webs.entries(gm.Scene(world, who["party"]), "I ask Len1 for a loan.") if row.code == "HELP 0 lend")
    assert favour.command("| a basket | Slagmouth")[1][-1] == ["a basket", "Slagmouth"]
    seen = play.act(who, "HELP 0 lend", "He lends you the money.", "TIME | 1 minute", text="I ask Len1 for a loan.")
    assert seen["you"]["coin"] == coin + 100
    seen = play.act(who, "HELP 0 hide", "You lie low.", "TIME | 1 minute", text="I ask Len1 to hide me.")
    assert webs.kept(world.thing(who["player"]))["hidden"] == world.now + 3 * DAY
    assert sum("A cloak." in row["about"] for row in seen["promises"]) == 1


def test_web_sold_and_torn(play, monkeypatch, tmp_path):
    """Betrayal closes the door for one character and deaths change the towns for everyone."""
    who, scene = _ford(play, monkeypatch, tmp_path)
    scene.actor["data"]["webs"] = dict(trust=["ford"])
    with scene.world.saving():
        scene.keep()
    play.act(who, "YES 0", "You betray the ford.", "NONE", text="I sell the names to the watch.")
    scene = gm.Scene(scene.world, who["party"])
    assert "ford" in webs.kept(scene.actor)["sold"] and "oars are broken" in play.asked[-2] and not selected(webs, scene, "A loan?", None)
    with scene.world.saving():
        person = webs.meet(scene, "ford", webs.every()["ford"]["people"]["Len0"])
        scene.world.change(person, state="dead")
        assert scene.world.setting("torn") == ["ford"]
        assert len(scene.world.rows("SELECT id FROM event WHERE text='The ferry is free.'")) == 2


def test_web_memories_stand_alone(play, monkeypatch, tmp_path):
    """Only the storyteller can connect enough sights. The player keeps just the words in order."""
    who, scene = _ford(play, monkeypatch, tmp_path)
    monkeypatch.setattr(mortal.chance, "randrange", lambda n: 0)
    monkeypatch.setattr(mortal.chance, "choice", lambda rows: rows[0])
    with scene.world.saving():
        for i in range(3):
            scene.world.set("clock", scene.world.now + 7 * DAY)
            assert f"A stone {i}" in webs.glimpse(scene, False, True)
            webs.judge(scene, lambda prompt, *_: f"I saw stone {i}." if prompt == webs.NOTE else "NO")
            assert ("A turn 0." in webs.page(scene)) == (i == 2)
        scene.keep()
    view = play.game.view(who["party"], who["player"])
    assert [row["about"] for row in view["memories"]] == [f"I saw stone {i}." for i in range(3)]
    assert not any(word in json.dumps(view) for word in ("webs", "conspiracy", "A turn", "Reading ", "Tao0", "First boat."))


def test_web_towns_and_words():
    """Every text has a way to be met, and all its towns, paths and services exist."""
    assert webs.every()
    names = set()
    for key, web in webs.every().items():
        assert web["Kind"] in ("company", "secret", "trade", "conspiracy")
        assert set(web["Does"]) <= set("carry hide know buy sell pass lend mend find papers".split())
        if key != "conspiracy":
            assert web["Way in"] and web["Does"]
        for p in web["people"].values():
            assert p["name"] not in names
            names.add(p["name"])
            land, town = p["where"].split(", ", 1)
            assert town in atlas.towns(land) and (key, p) in webs.homes(p["where"])
            assert len(p["Seen"]) == 3 and int(p["role"].rsplit(", ", 1)[1]) > 0
            assert any(path.lower().startswith(p["path"]) for path in dao.PATHS) if p["level"] else p["path"] == "none"
        for where, who, seen, meaning in web.get("Marks", []):
            land, town = where.split(", ", 1)
            assert town in ("road", "any town") or town in atlas.towns(land)
