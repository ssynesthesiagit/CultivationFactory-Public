import itertools
import random
import pytest
from story import atlas, bands, beasts, book, cities, crossing, danger, dao, days, folds, gm, halls, herbs, hidden, houses, lanes, manuals, mind, mortal, own, pace, purse, roads, slips, standing, table, treasures, wilds

from tests.story_play import LEFT, charts, disciple, gathered, play, scene_is, unthreatened

pytestmark = pytest.mark.filterwarnings("error::pytest.PytestUnhandledThreadExceptionWarning")  # turns are played in a thread


def test_a_map_is_earned_and_every_town_on_it_can_be_travelled_to(play, monkeypatch):
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    monkeypatch.setattr(gm, "ENOUGH", 99)  # nothing is folded in this story
    monkeypatch.setattr(mind, "toward", lambda *_: 1)  # nobody in these towns starts a matter by force
    monkeypatch.setattr(days, "GRUDGE", -99)  # nor does anybody come to be killed in the weeks on the road
    for land in mortal.LANDS:
        roads_, cities, sheet = atlas.read(land, "roads"), atlas.read(land, "cities"), mortal.region(land)["map"]
        assert len(cities) >= 10 and not roads_.keys() & cities.keys() and set(sheet["painted"]) <= roads_.keys() | cities.keys() and sheet["lost"].keys() <= roads_.keys()
        assert all(0 < share < 100 for one in (*roads_.values(), *cities.values(), *halls.every(land).values()) for share in one["at"])
        if lanes.every(land):
            assert lanes.every(land).keys() == atlas.towns(land).keys()
    assert {key for key in mortal.LANDS if "desert" in mortal.region(key)["crossings"]} == mortal.region("desert")["crossings"].keys() == {"empire", "steppe", "jambudvipa"}
    who, world = disciple(play, merit=42, coin=1000)
    seen = play.game.view(who["party"], who["player"])
    assert not seen["map"]["charted"] and {"Baizha", "Xiazhou"} < {one["title"] for one in seen["cities"]} and all(one["days"] <= atlas.NEAR or one["house"]["size"] in ("great", "vast") for one in seen["cities"]) and "has no map of the land" in play.asked[-2]
    seen = play.act(who, "It smells of glue.", "TIME | 1 minute", kind="buy", text=seen["standing"]["shelf"][0]["name"])
    assert seen["standing"]["merit"] == 2 and seen["map"]["charted"] and not seen["map"]["world_charted"] and "Map" not in seen["standing"]["shelf"][0]["name"]
    assert (len(seen["cities"]), sum("plant" not in one for one in seen["roads"])) == (len(atlas.read("empire", "cities")) + 1 + len(houses.every("empire")), len(atlas.read("empire", "roads")))

    town, start = next(one for one in seen["cities"] if one["title"] == "Xiazhou"), world.now // 1440
    keeper = atlas.read("empire", "cities")["Xiazhou"]["keeper"].partition(" |")[0]
    scene_is(play, who, 2)
    seen = play.act(who, "A barge, and a town.", "TIME | 1 hour", text="I travel to Xiazhou.")
    assert (seen["place"]["name"], world.now // 1440, seen["you"]["coin"], seen["map"]["in"]) == ("Xiazhou", start + town["days"], 1000 - 20 * town["days"], "Xiazhou")
    assert "has never been here" in play.asked[-2] and world.named(keeper, "person")["place"] == seen["place"]["id"] and next(one for one in seen["cities"] if one["here"])["title"] == "Xiazhou"
    seen = play.act(who, "A lane.", "TIME | 1 minute\nGO | Rope Lane | tar and hemp")
    assert seen["place"]["in"] == "Xiazhou" and not gm.Scene(world, who["party"], who["player"]).out  # a town of its own, with corners of its own
    far = min((one for one in seen["roads"] if "plant" not in one), key=lambda one: one["days"])
    monkeypatch.setattr(roads, "harm", lambda *_: "")
    start = world.now // 1440
    seen = play.act(who, "The way there.", "TIME | 1 hour", kind="errand", text=far["title"])
    assert (seen["place"]["name"], world.now // 1440, seen["you"]["coin"]) == (far["title"], start + far["days"], 1000 - 20 * town["days"] - 40 * far["days"])  # there and back
    seen = play.act(who, "You turn back.", "TIME | 1 hour\nLEFT | went home")
    assert seen["place"]["name"] == "Xiazhou" and world.now // 1440 >= start + 2 * far["days"]  # a trip ends where it began
    start = world.now // 1440
    named = lambda words: [title for title, (kind, *_) in crossing.meant(gm.Scene(world, who["party"], who["player"]), words).items() if kind == "travel"]
    assert (named("I sit down by the gate."), named("I travel home.")) == ([], ["Baizha"])  # one word of a town's name does not mean the town
    abroad = lambda words: [title for title, (kind, *_) in crossing.meant(gm.Scene(world, who["party"], who["player"]), words).items() if kind == "cross"]
    assert (abroad("I take the silver."), abroad("I climb the ladder to the loft."), abroad("I set out for the Silver Ladder.")) == ([], [], [mortal.region("empire")["crossings"]["ladder"]["title"]]) and len(abroad("I look for a ship.")) == len(mortal.LANDS) - 1
    seen = play.act(who, "The barge again.", "TIME | 1 hour", kind="travel", text="Baizha")
    assert (seen["place"]["name"], world.now // 1440, seen["you"]["coin"], seen["map"]["in"]) == ("Merit Hall", start + town["days"], (left := 1000 - 40 * town["days"] - 40 * far["days"]), "")
    walk, start = next(one for one in seen["cities"] if one["title"] == "Changping"), world.now // 1440
    here = gm.Scene(world, who["party"], who["player"])
    living = sum(purse.bill(here.actor, treasures.among(here.items(who["player"])), False))
    seen = play.act(who, "Mud.", "TIME | 1 hour", text="I walk to Changping.")
    assert (seen["place"]["name"], world.now // 1440, seen["you"]["coin"]) == ("Changping", start + walk["walk"], left - living) and walk["walk"] > 3 * walk["days"] and "to Changping, on foot: " in play.asked[-2]
    seen = play.act(who, "You wade in.", f"TIME | 1 minute\nGO | {far['title']} | mud and a door")  # a passage may take them to a far place by its own word, and from there it is a way home as well
    assert seen["place"]["name"] == far["title"] and named("I travel home.") == ["Baizha"]
    with world.saving():
        world.change(who["player"], data=world.thing(who["player"])["data"] | {"coin": 0})
    seen = play.act(who, "The towpath.", "TIME | 1 hour", kind="travel", text="Baizha")
    assert "had no money for horses and boats. They walked" in play.asked[-2] and seen["you"]["coin"] == 0 and next(one for one in seen["cities"] if one["title"] == "Xiazhou")["poor"]
    assert seen["place"]["name"] == "Merit Hall" and f"travels from {far['title']} to Merit Hall" in play.asked[-2]
    seen = play.act(who, "Umbrellas again.", "TIME | 1 hour", kind="travel", text="Xiazhou")  # in any other town the one whom everybody there knows has work, for gold, and for a disciple too
    job, before = seen["standing"]["board"][0], seen["you"]["coin"]
    assert len(seen["standing"]["board"]) == 3 and job["place"].endswith("Xiazhou") and seen["standing"]["city"] == {"name": "Xiazhou", "clerk": keeper} and not seen["standing"]["home"]
    assert f"JOBS THAT {keeper} HAS at Xiazhou" in (told := standing.offers(gm.Scene(world, who["party"], who["player"]))) and job["about"] in told
    assert seen["standing"]["shelf"] and all(f"{one['name']} ({one['cost']['text']})" in told for one in seen["standing"]["shelf"])  # what the page asks for a thing is what the storyteller says
    seen = play.act(who, "The way there.", "TIME | 1 hour", text=f"I take this work: {job['title']}.")
    assert (seen["place"]["name"], seen["place"]["in"], seen["standing"]["errand"]["title"], seen["standing"]["city"]["name"]) == (job["place"], "Xiazhou", job["title"], "Xiazhou")
    play.act(who, "It comes out.", "TIME | 1 hour")
    play.act(who, "It comes to a head.", "TIME | 1 hour")
    seen = play.act(who, "It is over.", "Paid.", "TIME | 1 hour")
    assert f"stands before {keeper} at Xiazhou" in play.asked[-2] and (seen["place"]["name"], seen["standing"]["merit"], seen["standing"]["heat"]) == ("Xiazhou", 2, 0)
    assert seen["you"]["coin"] == before + int(job["pay"].split()[0]) * 100 and job["title"] not in str(seen["standing"]["board"])
    friend, _ = disciple(play, party=who["party"])
    who["party"] = world.thing(who["player"])["data"]["party"]  # the new pupil went to their own bed
    assert play.game.view(who["party"], who["player"])["place"]["name"] == "Xiazhou"
    busy = play.act(who, "The way there.", "TIME | 1 hour", kind="errand", text=play.game.view(who["party"], who["player"])["standing"]["board"][0]["title"])
    free = play.game.view(friend["party"], friend["player"])
    scene = gm.Scene(world, free["party"], friend["player"])
    assert busy["party"] != free["party"] and not free["stays"] and not scene.stays
    assert crossing.meant(scene, "I travel to Xiazhou and sail to Yamato.") and roads.page(scene)
    assert play.act(friend, "The barge.", "TIME | 1 hour", kind="travel", text="Xiazhou")["place"]["name"] == "Xiazhou"
    still = play.game.view(who["party"], who["player"])
    assert still["place"] == busy["place"] and still["standing"]["errand"]["title"] == busy["standing"]["errand"]["title"]
    assert not play.act(who, "You turn back.", "TIME | 1 hour\nLEFT | went home")["stays"]


def test_a_camp_moves_on_with_the_season_and_takes_along_whoever_is_in_it(play, monkeypatch):
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    who, world = disciple(play, land="steppe", coin=5000)
    looks = lambda: play.game.view(who["party"], who["player"])
    at = lambda title: next(one for one in looks()["cities"] if one["title"] == title)
    everywhere = {**atlas.seats("steppe"), **atlas.read("steppe", "cities")}
    assert all(len(one["at"]) == 4 and one["grounds"].count(" | ") == 3 for one in everywhere.values()) and {*everywhere} == {*atlas.towns("steppe")}
    assert all(atlas.beside("steppe", one["at"][:2], random.Random(1), beasts.OUTSIDE) != one["at"][:2] for one in everywhere.values())  # what comes to live near a camp finds a spot on the day when it stands on its winter grounds as well

    def goes_on(days):
        with world.saving():
            world.set("clock", world.now + days * 1440)
            world.change(who["party"], data={**world.thing(who["party"])["data"], "last": world.now})

    first, other = next(one for one in looks()["cities"] if one["here"]), next(one for one in looks()["cities"] if not one["here"])
    goes_on(first["camp"]["moves"])
    home, there = at(first["title"]), at(other["title"])
    assert home["here"] and looks()["map"]["spot"] == home["at"] != first["at"] and home["at"] in home["camp"]["stops"] and there["at"] != other["at"]
    seen = play.act(who, "A long ride.", "TIME | 1 minute", kind="travel", text=there["title"])
    assert seen["place"]["name"] == there["title"] and f"{there['title']} is a camp" in play.asked[-2] and at(there["title"])["here"]
    goes_on(15 * atlas.YEAR // 2)
    assert at(there["title"])["here"] and at(first["title"])["days"] != 0
    goes_on(15 * atlas.YEAR // 2)
    assert at(there["title"])["at"] == next(one for one in seen["cities"] if one["here"])["at"]  # and in a year it has come round


def test_a_far_place_is_as_hard_as_it_is_whoever_comes(play, monkeypatch):
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    monkeypatch.setattr(gm, "ENOUGH", 99)  # nothing is folded in this story
    who, world = disciple(play)
    assert {one["title"] for one in play.game.view(who["party"], who["player"])["roads"] if "plant" not in one} == {"The Reed Sea", "The Ninth Kiln"}  # of the others they have not heard yet
    charts(world, who, "empire")
    far = {one["title"]: one for one in play.game.view(who["party"], who["player"])["roads"]}
    near, beyond = far["The Reed Sea"], far["The Nine Fallen Halls"]
    play.act(who, "You wade in.", f"TIME | 1 minute\nGO | {beyond['title']} | mud and a door")  # a passage may take them there by its own word, and the place is the same one
    assert (near["hard"], near["harm"], near["grade"], beyond["hard"], beyond["harm"], beyond["grade"]) == (13, "", "Spiritual", 47, "12d4", "Sovereign")
    start, fell = world.now, iter([20, 1, 20, 1, 20])
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: next(fell, 10) if (low, high) == (1, 20) else low)
    move = lambda *told: play.act(who, "Stealth | fair | scratch | nobody | plain | to be seen", *told, "TIME | 1 hour")
    seen = play.act(who, "Weeks to the west.", "TIME | 1 hour", kind="errand", text=f"{beyond['title']}, on foot")
    keeper = world.thing(world.thing(seen["place"]["id"])["data"]["keeper"])
    assert (seen["place"]["name"], world.now, seen["standing"]["errand"]["far"]) == (beyond["title"], start + beyond["walk"] * 1440 + 180, True)
    assert keeper["name"] in play.asked[-2] and "far beneath that" in play.asked[-2] and mind.level(keeper) == 13
    with world.saving():  # somebody there wants something of them, and it is the errand that goes on
        world.change(who["party"], data=world.thing(who["party"])["data"] | {"scene": 1, "threat": {"who": keeper["id"], "with": [], "now": False, "wants": "the coat"}})
    seen = move("It does not see you.")  # a 20, against 47
    assert "against 47: success" in play.asked[-2] and seen["you"]["hp"] == seen["you"]["max_hp"]
    assert world.thing(seen["you"]["errand"]["find"])["holder"] == seen["place"]["id"]  # there is something, and nobody has told them where
    with world.saving():
        world.change(who["party"], data={key: value for key, value in world.thing(who["party"])["data"].items() if key != "threat"})
    assert "takes 12 damage" in (move("It does."), play.asked[-2])[1]
    wake = lambda *told: play.act(who, *told, "TIME | 1 hour", kind="cling")
    monkeypatch.setattr(roads, "harm", lambda *_: "1d4")  # enough for somebody who has just got up
    assert wake("You come to.")["place"]["name"] == beyond["title"]
    assert move("It does again.")["place"]["name"] == beyond["title"]  # nobody is home while they lie there
    find = seen["you"]["errand"]["find"]
    play.act(who, "You come to with it in your hand.", "Home.", "TIME | 1 hour", OSError("now"), kind="cling")
    seen = play.act(who, "now in your hand | YOU", "A mat.", "TIME | 1 minute")  # by whatever name: nobody has said its own, and it is asked again
    assert world.thing(find)["holder"] == who["player"] and "errand" not in seen["you"]
    assert (world.now, seen["place"]["name"]) == (start + 2 * beyond["walk"] * 1440 + 721, mortal.region("empire")["standing"]["disciple"]["at"]) and seen["you"]["hp"] == seen["you"]["max_hp"]
    assert play.act(who, "A door.", "TIME | 1 minute\nGO | The Halls | lamps")["place"]["name"] == "The Halls"  # a part of a far name is another place


def test_what_is_on_no_map_is_stumbled_on_and_closes_behind_whoever_comes_through(play, monkeypatch):
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    monkeypatch.setattr(gm, "ENOUGH", 99)  # nothing is folded in this story
    monkeypatch.setattr(manuals, "LEFT", {"way": 1})
    monkeypatch.setattr(slips, "draw", lambda *_, **__: None)
    who, world = disciple(play)
    charts(world, who, "empire")
    every, shown = atlas.read("empire", "hidden"), lambda seen: {one["title"]: one for one in seen["roads"] if one["title"] in atlas.read("empire", "hidden")}
    assert not shown(play.game.view(who["party"], who["player"])) and not any(title in text for title in every for text in map(str, atlas.pages("empire")))  # no map and no book has them
    monkeypatch.setattr(wilds, "perils", lambda *_: [])  # nothing else stops them on this road
    monkeypatch.setattr(hidden, "falls", lambda chance: chance not in (folds.OFTEN, hidden.DEEP))
    monkeypatch.setattr(pace, "left", LEFT)
    scene_is(play, who, 0)
    seen = play.act(who, "A hole in the wall.", "TIME | 1 minute", kind="skip", text="")
    corner = next(one for one in every.values() if one["about"] in play.asked[-2])
    assert seen["place"]["name"] == "Disciples' Terrace"  # nobody is taken there
    assert seen["place"]["in"] == mortal.region("empire")["sect"] and seen["standing"]["home"]  # around the corner from home is still at home
    assert (shown(seen)[corner["title"]]["level"], shown(seen)[corner["title"]]["days"]) == ("?", 0)
    monkeypatch.setattr(pace, "left", lambda *_: 99)
    start, town = world.now // 1440, next(one for one in seen["cities"] if one["title"] == "Xiazhou")
    seen = play.act(who, "The road, and a hole in it.", "TIME | 1 minute", kind="travel", text="Xiazhou, on foot")
    deep, gone = every[seen["place"]["name"]], world.now // 1440 - start
    assert deep["about"] in play.asked[-2] and 0 < gone < town["walk"] and deep is not corner  # they never got to where they wanted to go
    assert (shown(seen)[deep["title"]]["days"], shown(seen)[corner["title"]]["walk"]) == (0, gone) and "harm" not in shown(seen)[deep["title"]]
    monkeypatch.setattr(hidden, "falls", lambda chance: False)
    monkeypatch.setattr(roads, "harm", lambda *_: "")
    scene = gm.Scene(world, who["party"], who["player"])
    assert standing.meant(scene, "I go in.", lambda *_: deep["title"], {}) == ("errand", deep["title"]) and f"STANDS BEFORE {deep['title']}" in roads.page(scene)
    other = play.born()
    theirs = lambda: roads.alone(gm.Scene(world, other["party"], other["player"]))
    with world.saving():
        world.learns([other["player"]], scene.place["id"])
    assert deep["title"] in theirs()
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: 20 if (low, high) == (1, 20) else low)  # however deep it goes
    start = world.now
    seen = play.act(who, "Dark.", "TIME | 1 hour", kind="errand", text=deep["title"])
    assert deep["title"] not in theirs()  # two do not go into it at the same time and both come out with what is there
    assert "has sat before it since then" in world.named(seen["standing"]["errand"]["mate"], "person")["about"]  # whoever has not dared to go in alone
    play.act(who, "It comes out.", "TIME | 1 hour")
    play.act(who, "It comes to a head.", "TIME | 1 hour")
    left = world.thing(world.thing(who["player"])["data"]["errand"]["find"])
    assert left["name"] not in str(play.asked)  # it is at the end of the way
    seen = play.act(who, "It is over.", "Grass, and no door.", f"TIME | 1 hour\nITEM | {left['name']} | old and heavy | {seen['you']['name']}")
    assert left["name"] in play.asked[-2] and [item["id"] for item in seen["you"]["items"] if item["name"] == left["name"]] == [left["id"]]
    assert deep["teaches"] in play.asked[-2] and (seen["arts"]["lesson"], seen["place"]["name"], world.now) == (deep["teaches"], deep["title"], start + 720)
    assert deep["title"] not in shown(seen) and corner["title"] in shown(seen) and "STANDS BEFORE" not in roads.page(gm.Scene(world, who["party"], who["player"]))
    assert play.act(who, "On, by barge.", "TIME | 1 hour", kind="travel", text="Xiazhou")["map"]["in"] == "Xiazhou"
    dead = world.thing(left["data"]["by"])  # somebody has left it there to be learned from, and asks something for it
    assert left["name"] == f"Legacy of {dead['name']}: The {dao.every()[dead['data']['aspect']]['name']}" and dead["state"] == "dead"
    with world.saving():
        unthreatened(world, who)
    for luck in (min, max):  # and asks for it once
        monkeypatch.setattr(mortal.chance, "randint", lambda *two: luck(two))
        seen = play.act(who, "Slow days.", "TIME | 1 hour", kind="train", text=left["name"])
    assert left["data"]["treasure"]["id"] in world.bodies.of(world.thing(who["player"]))["learned"] and [promise["name"] for promise in seen["promises"]] == [dead["name"]]
    promise = world.one("SELECT id FROM thing WHERE kind='promise' AND name=?", dead["name"])["id"]
    with world.saving():
        world.change(promise, data={**world.thing(promise)["data"], "due": world.now - days.GRACE - 1})
    play.act(who, "Rain.", "TIME | 1 day")
    seen = play.act(who, "Morning.", "TIME | 1 minute", kind="sleep")
    assert [(mark["name"], mark["grade"]) for mark in seen["scars"]["marks"]] == [(f"Debt to {dead['name']}", "notable")] and world.thing(promise)["data"]["else"] in play.asked[-2]


def test_a_deep_place_is_known_one_room_at_a_time(play, monkeypatch):
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    monkeypatch.setattr(gm, "ENOUGH", 99)
    who, world = disciple(play)
    monkeypatch.setattr(hidden, "falls", lambda chance: chance in (hidden.CORNER, hidden.DEEP))
    monkeypatch.setattr(pace, "left", LEFT)
    unheard = world.fresh.unheard
    monkeypatch.setattr(world.fresh, "unheard", lambda pool: unheard([title for title in pool if title not in atlas.read("empire", "springs")]))
    scene_is(play, who, 0)
    seen = play.act(who, "A hole in the wall.", "TIME | 1 minute", kind="skip", text="")
    title, = world.setting("found")
    assert seen["place"]["name"] != title and seen["skip"] and title in play.asked[-2]
    place = atlas.read("empire", "deep")[title]
    rooms, start = place["rooms"], world.now
    assert place["about"] in play.asked[-2] and place["rule"] not in play.asked[-2]
    monkeypatch.setattr(roads, "harm", lambda *_: "")
    seen = play.act(who, "Inside.", "TIME | 1 hour", kind="errand", text=title)
    on = lambda: world.thing(who["player"])["data"]["errand"]
    gift = world.thing(on()["find"])
    assert world.now == start and rooms[0]["see"] in play.asked[-2] and rooms[0]["through"] not in play.asked[-2]
    for part, room in enumerate(rooms, 1):
        assert seen["standing"]["errand"]["room"] == {"number": part, "title": room["title"], "behind": [old["title"] for old in rooms[:part - 1]]}
        assert place["rule"] not in str(seen) and not any(ahead["title"] in str(seen) for ahead in rooms[part:])
        assert all(word in play.asked[-2] for word in (place["whose"], place["rule"], on()["wrong"], room["see"], room["stop"]))
        assert all(old["title"] in play.asked[-2] for old in rooms[:part - 1]) and not any(ahead["title"] in play.asked[-2] for ahead in rooms[part:])
        assert not any(room[key] in play.asked[-2] for key in ("through", "take"))
        before = world.now
        seen = play.act(who, "NO", "You have a look.", "TIME | 5 days", kind="look" if part == 1 else "you", text="I look closely at the pans and count them")
        assert (on()["part"], world.now) == (part, before + 60)
        assert all(word in play.asked[-2] for word in (place["rule"], room["see"], room["stop"])) and room["through"] not in play.asked[-2] and not any(ahead["see"] in play.asked[-2] for ahead in rooms[part:])
        monkeypatch.setattr(mortal.chance, "randint", lambda low, high: low)
        if part in (1, len(rooms)):  # whoever fails is still in this room, in the last one as well, and nothing of the next has slipped out
            seen = play.act(who, "YES", "Not yet.", f"TIME | 1 minute\nGO | {room['title']} | a room", text="I go on")
            assert (on()["part"], world.now) == (part, before + 120) and room["through"] in play.asked[-2] and not any(word in play.asked[-2] for word in (hidden.END, *(ahead["see"] for ahead in rooms[part:])))
        monkeypatch.setattr(mortal.chance, "randint", lambda low, high: 20 if (low, high) == (1, 20) else low)
        records = f"TIME | 1 minute\nGO | {room['title']} | a room" + f"\nITEM | {gift['name']} | old | here" * (part == len(rooms) - 1)
        seen = play.act(who, "YES", "On.", *["The way closes."] * (part == len(rooms)), records, text="I go on")
        assert world.now == start + 60 * (part + 1 + (part == len(rooms))) + 720 - 720 * (len(rooms) - part) // len(rooms)
        assert part == len(rooms) or seen["place"]["name"] == title
        assert len(world.things("kind='item' AND name=?", gift["name"])) == 1
        assert room["through"] in play.asked[-2] and room["take"] in play.asked[-2]
        assert (gift["name"] in play.asked[-2]) == (part >= len(rooms) - 1)
    assert seen["arts"]["lesson"] == place["teaches"]
    assert world.thing(gift["id"])["holder"] == who["player"] and world.setting("found")[title]["shut"] == seen["you"]["name"]


def test_a_fold_opens_for_whoever_finds_out_how_and_has_a_law_and_a_clock_of_its_own(play, monkeypatch):
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    monkeypatch.setattr(gm, "ENOUGH", 99)  # nothing is folded in this story
    who, world = disciple(play)
    monkeypatch.setattr(hidden, "falls", lambda chance: True)
    monkeypatch.setattr(pace, "left", LEFT)
    scene_is(play, who, 0)
    seen = play.act(who, "A seam in the air.", "TIME | 1 minute", kind="skip", text="")
    monkeypatch.setattr(hidden, "falls", lambda chance: False)
    monkeypatch.setattr(pace, "left", lambda *_: 99)
    monkeypatch.setattr(roads, "harm", lambda *_: "")
    title, fold = next((title, one) for title, one in folds.every().items() if one["about"] in play.asked[-2])
    shown = lambda seen: next(one for one in seen["roads"] if one["title"] == title)
    assert seen["place"]["name"] != title and fold["entry"] not in str(seen)  # it is told of in passing, and nobody is taken there
    assert (shown(seen)["level"], shown(seen)["riddle"]["dc"], shown(seen)["days"]) == ("?", 16, 0)
    scene, start = gm.Scene(world, who["party"], who["player"]), world.now
    assert not standing.take(scene, [], title) and standing.meant(scene, f"I go to {title}.", lambda *_: title, folds.meant(scene, f"I go to {title}.")) == ("fathom", title)
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: low)
    with world.saving():
        world.change(who["party"], place=world.named(scene.land["standing"]["disciple"]["at"], "place")["id"])
    seen = play.act(who, "Behind it is the same grass.", "TIME | 1 hour", kind="fathom", text=title)  # from around the corner, and then they sit before it
    assert (shown(seen)["riddle"]["dc"], world.now) == (13, start + 360) and fold["entry"] in play.asked[-2] and fold["entry"] not in str(seen)
    assert "find out what opens it" in roads.offers(gm.Scene(world, who["party"], who["player"]))
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: 20 if (low, high) == (1, 20) else low)  # however deep it goes
    seen = play.act(who, "YES", "Warm air, and then not.", "TIME | 9 hours", text="I do the one thing that opens it.")  # they have thought of it themselves
    assert fold["entry"] in play.asked[-2] and fold["law"] in play.asked[-2] and not seen["standing"]["errand"]["law"]
    assert world.now == start + 360 + fold["hours"] * 15  # what passes in there is not what passes outside
    for _ in range(2):  # what holds in there shows itself first, and then it can be used
        seen = play.act(who, "On.", "TIME | 1 hour")
    assert seen["standing"]["errand"]["law"] == fold["law"] and fold["law"] in roads.offers(gm.Scene(world, who["party"], who["player"]))
    find = world.thing(world.thing(who["player"])["data"]["errand"]["find"])
    play.act(who, "It is over.", "Grass, and no seam.", f"TIME | 1 hour\nITEM | {find['name']} | old | {seen['you']['name']}")
    left = find["data"]["treasure"]
    assert world.now == start + 360 + fold["hours"] * 60 and manuals.subject(left["teaches"], left["id"])["of"] == fold["way"]  # what a master has left there is of its own Way
    assert all(folds.new(scene)["title"] != title for _ in range(25))  # there is one of each in a world


def test_a_plant_is_taken_from_where_it_grows_and_then_eaten_or_sold(play, monkeypatch):
    who, world = disciple(play)
    scene = lambda: gm.Scene(world, who["party"], who["player"])
    grows = lambda gift: next(title for title, one in herbs.every(scene()).items() if one["gift"] == gift)
    seen, level = play.game.view(who["party"], who["player"]), scene().actor["body"]["level"]
    assert {one["level"] <= level + herbs.BEYOND for one in seen["roads"] if "plant" in one} == {True} and any("PLANTS that hold qi" in asked for asked in play.asked)
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: high)
    here = scene()
    near = sorted(herbs.every(here).values(), key=lambda one: atlas.away(here, one))
    assert [one["title"] for one in seen["roads"] if "plant" in one] == [one["title"] for one in near[:12]]
    assert herbs.meant(scene(), "").keys() == {one["title"] for one in near[:4]}
    assert near[-1]["title"] in herbs.meant(scene(), near[-1]["plant"])
    title, since = next(one["title"] for one in near[:12] if one["gift"] == "sits"), world.now
    [far] = [one for one in seen["roads"] if one["title"] == title]
    seen = play.act(who, "It comes out.", "TIME | 1 hour", kind="gather", text=title)
    [found] = [one for one in seen["you"]["items"] if one.get("eat")]
    assert (seen["place"]["name"], far["walk" if far["poor"] else "days"]) == (title, (world.now - since) // 1440) and found["name"] == far["plant"]["name"]
    assert title not in [one["title"] for one in seen["roads"]]  # until it has grown again
    had = gathered(seen)
    seen = play.act(who, "It is bitter.", "TIME | 1 hour", kind="eat", text=found["name"])
    assert gathered(seen) == had + herbs.SITS * far["level"] and not [one for one in seen["you"]["items"] if one.get("eat")]

    with world.saving():  # what closes wounds, and what a counter gives
        one = (here := scene()).actor
        one["data"]["hurt"] = 3
        for gift in ("closes", "mends"):
            here.hand([], world.thing(treasures.lay(world, herbs.lot(herbs.every(here)[grows(gift)]), here.place["id"], "empire")), one)
        bag = {item["data"]["treasure"]["gift"]: name for name, item in herbs.mine(here).items()}
        assert "Every wound" in herbs.eat(here, [], bag["closes"]) and not one["data"]["hurt"] and "nothing in this body" in herbs.eat(here, [], bag["mends"])
    here, kind = scene(), standing.of(scene())
    plain, sought = (next({"data": herbs.lot(one)["data"]} for title, one in atlas.plants("empire").items() if (title == herbs.wanted(here)["title"]) == sought) for sought in (False, True))
    assert [standing._asked(here, one) * (2 - full) for one, full in ((plain, False), (sought, True))] == [treasures.price(plain), treasures.price(sought)]
    monkeypatch.setitem(kind, "wants", ["plants"])
    monkeypatch.setattr(standing, "of", lambda *_: kind)
    assert standing._asked(here, plain) == treasures.price(plain)


def test_a_beast_is_heard_of_read_from_its_trail_and_hunted_for_what_the_town_pays(play, monkeypatch):
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    monkeypatch.setattr(gm, "ENOUGH", 99)  # nothing is folded in this story
    monkeypatch.setattr(roads, "harm", lambda *_: "")
    who, world = disciple(play)
    assert len(beasts.every(world, "empire")) >= 2 and not any("beast" in one for one in play.game.view(who["party"], who["player"])["roads"])  # nobody has told them of any
    with world.saving():
        world.set("great empire", 0)
        beasts.goes_on(world, mortal.region("empire"), world.now // 1440, list)
    [old] = [one for one in beasts.every(world, "empire").values() if beasts.great(one)]
    assert old["level"] >= 20
    monkeypatch.setattr(beasts, "_thrown", lambda *_: ({"animal": "wolf", "seed": 3}, 5))
    assert beasts._called(world, {"animal": "wolf", "core": "base"}, "Bare on One Side", "White-Eyed") == "The White-Eyed Wolf"
    number = itertools.count(1)
    monkeypatch.setattr(beasts, "_called", lambda *_: f"Two Faces {next(number)}")  # one beast, in the fight as well
    with world.saving():
        beasts._comes(world, mortal.region("empire"), world.now // 1440)
        title = [*world.setting("beasts")][-1]
        beasts._stirs(world, world.setting("beasts")[title], world.now // 1440 - 4)
    [told] = world.rows("SELECT id, text FROM event WHERE id IN (SELECT event FROM part WHERE thing=?)", world.setting("beasts")[title]["beast"])
    one = world.setting("beasts")[title]
    assert one["name"] in told["text"] and one["breaks"] not in told["text"]
    shown = lambda seen: next(one for one in seen["roads"] if one["title"] == title)
    seen = shown(play.act(who, "Somebody at the well talks.", f"TIME | 1 minute\nHEARD | {told['id']}"))
    assert (seen["level"], seen["beast"]["read"], seen["trail"]["dc"], seen["days"] > 0) == ("?", [], 13, True) and one["breaks"] not in str(seen)

    scene = gm.Scene(world, who["party"], who["player"])
    choice = next(line for line, (kind, *_) in beasts.meant(scene, "I follow its tracks.").items() if kind == "track" and title in line)
    for die, many in ((1, 0), (20, 1), (20, 2), (20, 3)):  # the first time it has noticed them before they noticed anything
        monkeypatch.setattr(mortal.chance, "randint", lambda low, high, die=die: die if (low, high) == (1, 20) else low)
        seen = play.act(who, "Prints.", "TIME | 1 hour", kind="track", text=choice)
        assert (seen["place"]["name"], len(shown(seen)["beast"]["read"])) == (title, many) and (one["breaks"] in str(seen)) == (many == 3)
        assert (world.thing(who["party"])["data"].get("threat", {}).get("who") == one["beast"]) == (many == 0)
        with world.saving():
            unthreatened(world, who)
    assert (shown(seen)["level"], shown(seen)["beast"]["read"][2], "trail" in shown(seen)) == (5, one["breaks"], False)
    with world.saving():  # it does not leave while somebody is there, also in a place inside its ground
        yard = world.thing(who["party"])["place"]
        for one_of in (who["party"], who["player"]):
            world.change(one_of, place=world.add("place", "The den", region="empire", place=yard))
        beasts.goes_on(world, mortal.region("empire"), one["until"], list)
        bend = world.add("place", "The bend", region="empire")
        for one_of in (who["party"], who["player"], one["beast"]):  # and one that has come upon them on the road does not go home while they stand there
            world.change(one_of, place=bend)
        beasts.goes_on(world, mortal.region("empire"), world.now // 1440, list)
        met = world.thing(one["beast"])["place"]
        for one_of in (who["party"], who["player"]):
            world.change(one_of, place=yard)
    assert title in world.setting("beasts") and met == bend

    purse = seen["you"]["coin"]
    play.act(who, "You go in.", "TIME | 1 hour", kind="errand", text=title)
    assert one["breaks"] in play.asked[-2] and not beasts.offers(gm.Scene(world, who["party"], who["player"]))
    my, sheets = world.thing(who["player"])["name"], world.bodies
    sheets.kept[my]["level"] = 5
    play.act(who, "It circles.", "TIME | 1 hour")
    assert one["breaks"] in beasts.offers(gm.Scene(world, who["party"], who["player"]))
    play.act(who, "You go at it.", f"FIGHT | {my} | {one['name']} | blood")  # whoever has read its trail to the end comes from where it does not look
    assert sheets.how["caught"] == [one["beast"]] and not beasts.beaten(world, one, world.now)
    play.act(who, "It is down.", "TIME | 1 minute", kind="fight", text="")
    assert sheets.fights[-1][:2] == ([my], [one["name"]]) and beasts.beaten(world, one, world.now) and world.thing(who["party"])["data"]["mercy"] == [one["beast"]]
    with world.saving():  # whoever lets it go has won all the same, after a bad trail and a long way home
        world.set("clock", world.now + 3 * 1440)
        assert standing._done(gm.Scene(world, who["party"], who["player"]), world.thing(who["player"])["data"]["errand"] | {"failed": 9})
        world.set("clock", world.now - 3 * 1440)
    seen = play.act(who, f"It falls, and round the Core of {one['name']} the cold burns away.", "TIME | 1 hour", "YES")  # the game master has not written down that it is dead
    assert f"{one['name']} is helpless" in play.asked[-3]
    [core] = [item for item in world.things("kind='item' AND holder=?", who["player"]) if item["data"].get("treasure", {}).get("core")]
    seen = play.act(who, "It is over.", "Somebody counts it out.", f"TIME | 1 hour\nGONE | {one['name']} | dead, and cut open")  # nothing dies twice
    assert [core] == [item for item in world.things("kind='item' AND holder=?", who["player"]) if item["data"].get("treasure", {}).get("core")]
    assert seen["you"]["coin"] == purse + 5 * (beasts.PAYS + beasts.MORE) * mortal.COINS["GT"] and world.thing(one["beast"])["state"] == "dead" and all(row["title"] != title for row in seen["roads"])
    with world.saving():  # and what they have cut out of it goes into a technique of their own
        world.bodies.kept[seen["you"]["name"]]["level"] = 5
        world.change(who["player"], data=world.thing(who["player"])["data"] | {"coin": 0, "merit": 0})
    [group] = own.offers(gm.Scene(world, who["party"], who["player"]))
    offer = group["rows"][0]
    assert offer["can"] and offer["cores"] == [core["name"]]
    with world.saving():  # a land without its dragon waits long for the next one
        beasts._goes(world, old, "dead")
        for later, many in ((0, 0), (1, 0), (beasts.AGES * beasts.NEXT[1], 1)):
            beasts.goes_on(world, mortal.region("empire"), world.now // 1440 + later, list)
            assert sum(map(beasts.great, beasts.every(world, "empire").values())) == many
    hunter = next(one for one in days.people(world, mortal.region("empire")) if mind.level(one))
    for won, news in ((None, "torn clothes"), (0, "brought home"), (1, "should have been back long ago")):  # others go after them too, and it is fought out
        sheets.goes = {"won": won}
        with world.saving(), monkeypatch.context() as luck:
            luck.setattr(mortal.chance, "random", lambda: 0)
            beasts._comes(world, mortal.region("empire"), world.now // 1440)
            beasts._ends(world, one := [*world.setting("beasts").values()][-1], world.now // 1440, [hunter])
        play.act(who, "Rain.", "TIME | 1 minute")
        assert news in world.rows("SELECT text FROM event WHERE text LIKE ? ORDER BY id", f"{hunter['name']} of %")[-1]["text"]
        assert (world.thing(one["beast"])["state"], world.thing(hunter["id"])["state"]) == ("dead" * (won == 0), "dead" * (won == 1))


def test_whoever_does_what_breaks_a_divine_beast_has_an_animal_before_them(play, monkeypatch):
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    monkeypatch.setattr(gm, "ENOUGH", 99)  # nothing is folded in this story
    monkeypatch.setattr(roads, "harm", lambda *_: "")
    who, world = disciple(play)
    monkeypatch.setattr(beasts, "_woken", lambda *_: ({"animal": "wolf", "core": "base", "divine": "fire"}, beasts.DIVINE))
    with world.saving():
        beasts._comes(world, mortal.region("empire"), world.now // 1440, True)
        title, one = [*world.setting("beasts").items()][-1]
        beasts._stirs(world, one, world.now // 1440 - 4)
    aspect = beasts.beast.ASPECTS["fire"]
    assert aspect["title"] in one["name"] and aspect["law"] in one["does"] and aspect["law"] not in str(one["shows"]) and one["breaks"] == aspect["opening"]
    [told] = world.rows("SELECT id FROM event WHERE id IN (SELECT event FROM part WHERE thing=?)", one["beast"])
    play.act(who, "Somebody at the well talks.", f"TIME | 1 minute\nHEARD | {told['id']}")
    friend, _ = disciple(play, party=who["party"])
    play.act(who, "You go in.", "TIME | 1 hour", kind="errand", text=title)
    play.join(friend, who)
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: 15 if (low, high) == (1, 20) else low)
    name, friends = (world.thing(each["player"])["name"] for each in (who, friend))
    stands = lambda: (world.thing(who["player"])["data"]["errand"]["part"], world.now, world.thing(who["party"])["data"]["scene"])
    for does, passed, *more in ((who, False), (friend, True, "BREAKS")):  # the same roll, against what is stronger than anybody and against the deed, whoever of them does it
        before = stands()
        seen = play.act(does, "Persuasion | fair | scratch | nobody | plain | to be let near", *more, "You kneel.", "TIME | 1 minute", text="I hold out my hands.")
        assert next(line["data"]["passed"] for line in reversed(seen["lines"]) if line["kind"] == "roll") == passed == ("divine" not in world.thing(one["beast"])["data"]["beast"])
    assert stands()[0] == before[0] + 1 and f"WHERE {name}, {friends} and " in play.asked[-2] and seen["standing"]["errand"]["lead"] == name and not seen["standing"]["board"]  # a friend is out on it as well, and takes it further like whoever has taken it on
    before = stands()
    play.act(who, "They look at each other.", "HOLD | I nod.", "TIME | 1 hour", text="I ask her who she is.")
    assert stands() == before and f"Stop before {friends} has answered" in play.asked[-4]  # what they say to each other uses up nothing of it
    scene = gm.Scene(world, who["party"], who["player"])
    for name in ("The Distance Between Blade and Child", "The Beast That Walks Behind You", one["name"]):  # whatever it is called, it is one, and nobody else
        with world.saving():
            world.change(one["beast"], name=name)
        assert [each["id"] for each in danger.fight.side(scene, danger.fight.PARTS.split(name))] == [one["beast"]]
    keeper = world.thing(one["beast"])
    assert keeper["data"]["level"] < 5 and beasts.keeps(scene, one, keeper).startswith(f"{one['name']} was {one['look']}")
    seen = play.act(who, "Persuasion | fair | scratch | nobody | plain | to lead it out", "It comes along.", "It is over.", "TIME | 1 minute", text="I hold out my hands.")
    assert world.thing(one["beast"])["state"] == "gone" and seen["you"]["coin"] > 400 * mortal.COINS["GT"]
    play.join(friend, who)  # the ground stays occupied until the second traveller goes home too
    play.act(who, "The next day.", "TIME | 1 day")
    assert one["beast"] not in [each["beast"] for each in world.setting("beasts").values()]
    assert all(gathered(play.game.view(each["party"], each["player"])) for each in (who, friend))  # both have learned from it


def test_over_the_sea_a_disciple_is_a_stranger_and_at_home_still_a_disciple(play, monkeypatch):
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    monkeypatch.setattr(gm, "ENOUGH", 99)  # nothing is folded in this story
    who, world = disciple(play)
    way, start, there = mortal.region("empire")["crossings"]["yamato"], world.now, mortal.region("yamato")
    sea = atlas.days(atlas.over("empire", "yamato"))
    with world.saving():
        world.change(who["player"], data=world.thing(who["player"])["data"] | {"coin": 20 * sea + 1, "heat": {"empire": 4}})
    seen = play.act(who, "Grey water.", "TIME | 1 hour", "At home, summed up.", kind="cross", text=way["title"])
    assert (seen["region"]["key"], seen["place"]["name"], seen["you"]["coin"], world.now // 1440) == ("yamato", there["start"], 0, start // 1440 + sea) and seen["you"]["poor"]  # the last copper went on living
    assert "counts for nothing here" in play.asked[-3] and there["paths"]["Qi Cultivation"] in play.asked[-3] and "never seen them before" in play.asked[-3]
    assert seen["you"]["trial"] == "sectless" and {one["title"] for one in seen["standing"]["board"]} <= book.errands("yamato", "jobs").keys() and not seen["standing"]["heat"]
    seen = play.act(who, "Grey water again.", "TIME | 1 hour", "Abroad, summed up.", kind="cross", text=there["crossings"]["empire"]["title"])
    assert there["crossings"]["empire"]["work"] in play.asked[-3] and "has been here before" in play.asked[-3]  # no money for the way back
    assert "At home, summed up." in play.asked[-3] and "The dormitory." not in play.asked[-3]  # what lies over the sea is told in short
    assert (seen["region"]["key"], seen["you"]["trial"]) == ("empire", "disciple") and {one["title"] for one in seen["standing"]["board"]} <= book.errands("empire", "duties").keys() and seen["standing"]["heat"] == 4


def test_the_road_is_safer_when_the_beast_and_the_robber_are_dead(play, monkeypatch):
    who, world = disciple(play)
    scene = gm.Scene(world, who["party"], who["player"])
    town = crossing._towns(scene)["Xiazhou"]
    with world.saving():
        one = beasts._comes(world, scene.land, 0, wild=next(iter(wilds.every("empire").values())))
    crew = next(one for one in bands.every("empire").values() if one["force"]) | {"at": town["at"]}
    monkeypatch.setattr(bands, "every", lambda _: {crew["title"]: crew})
    with world.saving():
        world.set("beasts", {one["title"]: one | {"at": atlas.spot(scene)}})
        risks = wilds.perils(scene, town, "")
        assert [chance for chance, _ in risks[1:]] == [1 / 8, 1 / 6]
        assert wilds._chance(wilds.perils(scene, town, atlas.CARAVAN)) < wilds._chance(risks) < wilds._chance(wilds.perils(scene, town, atlas.ACROSS))
        assert one["name"] not in str(crossing.cities(scene))
        world.change(one["beast"], state="dead")
        assert wilds.perils(scene, town, "") == [risks[0], risks[2]]
        monkeypatch.setattr(hidden, "falls", lambda chance: chance == 1 / 6)
        crossing.travels(scene, [], "Xiazhou" + atlas.WALKS)
        threat = scene.party["data"]["threat"]
        assert not threat.get("now") and 1 <= len(threat["with"]) <= 3 and world.thing(threat["who"])["data"]["band"] == crew["title"]
        assert atlas.spot(scene) == scene.place["data"]["at"] and town["title"] in crossing._towns(scene)
        world.change(world.named(crew["boss"].partition(" | ")[0], "person")["id"], state="dead")
        assert len(wilds.perils(scene, town, "")) == 2
        second = world.named(crew["second"].partition(" | ")[0], "person")
        assert bands.heads(world, crew["title"])["boss"] == second["id"]
        world.change(second["id"], state="dead")
        assert len(wilds.perils(scene, town, "")) == 1 and not standing.camp(scene, crew)


def test_somebody_with_nothing_can_live_in_the_wild_and_find_the_way_back(play, monkeypatch):
    who, world = disciple(play, trial="sectless", coin=0)
    scene = gm.Scene(world, who["party"], who["player"])
    woods = wilds.every("empire")
    near = lambda things: next(one for one in woods.values() if any(wilds._near("empire", one["at"], each) for each in things.values()))
    wild = near(bands.every("empire"))
    words = f"I go into {wild['title']} for three days to hunt"
    chosen = f"{wild['title']} for 3 days to hunt"
    assert standing.meant(scene, words, lambda *_: chosen, wilds.meant(scene, words)) == ("roam", chosen)
    assert wilds.meant(scene, "I go out exploring") and not wilds.meant(scene, "I explore the temple")
    seen = play.act(who, "Reeds.", "TIME | 1 minute", kind="roam", text=chosen)
    assert next(one for one in seen["wilds"] if one["here"])["title"] == wild["title"]
    scene = gm.Scene(world, who["party"], who["player"])
    with world.saving():
        world.add("rumour", "The Broken Weir", region="empire")
        for place in (("The Broken Weir", "a breach"), ("The Dry Ledge", "a ledge", "The Hollow Bank")):
            scene.on_go([], *place)  # heard of first, or in a place that nobody has named before: they are still where they were
            assert scene.place["name"] == place[0] and atlas.where(scene)["title"] == wild["title"]
    choose, die = mortal.chance.choices, mortal.chance.randint
    monkeypatch.setattr(hidden, "falls", lambda chance: chance in (1 / 3, 1 / 4))
    monkeypatch.setattr(mortal.chance, "choices", lambda pool, *a, **kw: [find] if "mouth" in pool else choose(pool, *a, **kw))
    monkeypatch.setattr(mortal.chance, "randint", lambda a, b: fell if (a, b) == (1, 20) else die(a, b))
    with world.saving():
        for find, fell in (("camp", 20), ("matter", 20), ("mouth", 20), ("danger", 20), ("danger", 1), ("beast", 20), ("beast", 1), ("plant", 20)):
            if find == "plant":
                chosen = f"{near(atlas.plants('empire'))['title']} for 3 days to gather"
            roll, story = wilds.roam(scene, [], chosen)
            assert roll["passed"] == (fell == 20) and story and atlas.where(scene) and crossing._towns(scene)
            threat = scene.party["data"].get("threat")
            assert bool(threat) == (fell == 1)
            if find == "beast":
                one = beasts.known(scene)[scene.place["name"]]
                assert (threat["now"] and threat["who"] == one["beast"]) if threat else one["read"][str(who["player"])] == 1
            if find == "camp":
                assert scene.place["data"]["band"] and len(world.things("place=? AND kind='person'", scene.place["id"])) == 2
            if find == "mouth":
                assert scene.place["name"] in atlas.found(scene)
        assert scene.place["name"] in atlas.plants("empire") and scene.actor["data"]["coin"] > 0  # what they took out there is sold


def test_a_ring_loss_in_the_embassy_leaves_the_loser_standing(play, monkeypatch):
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    who, world = disciple(play)
    scene = gm.Scene(world, who["party"])
    site = atlas.read("empire", "deep")["The Clay Pipe Embassy"] | {"who": scene.strangers()[0]}
    with world.saving():
        at = hidden.lies(scene, site, atlas.spot(scene))
        world.learns(scene.ids, at)
    world.bodies.goes = {"won": 1, scene.actor["name"]: {"hp": 4}}
    seen = play.act(who, "A disciple taps the chalk line.", "TIME | 1 minute\nPERSON | Kuang Ren | a tall disciple, twenty-two | | here\nFIGHT | you | Kuang Ren | bout", kind="errand", text=site["title"])
    assert "gasping" in seen["fight"]["sign"] and "outer line" in seen["fight"]["call"]
    assert world.bodies.how["fight_rules"] == ["thin_air", "ring_out"]
    play.act(who, kind="fight", text="board")
    assert world.bodies.how["fight_rules"] == ["thin_air", "ring_out"]
    seen = play.act(who, "One heel touches chalk.", "TIME | 1 minute", kind="fight", text="")
    assert seen["you"]["hp"] == 4 and not seen["you"]["beaten"]


def test_old_stopper_has_one_home_and_one_core_for_the_whole_world(play, monkeypatch):
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    who, world = disciple(play, land="jambudvipa")
    named = {one["build"]["great"]: one for one in beasts.every(world, "jambudvipa").values() if "great" in one["build"]}
    assert len(named) == 17
    one = named["old_stopper"]
    with world.saving():
        for each in (who["party"], who["player"]):
            world.change(each, place=one["at_town"])
    seen = play.act(who, "A ferryman points at the skulls.", "TIME | 1 minute", text="I ask the ferryman about Old Stopper.")
    assert one["breaks"] in play.asked[-2] and one["breaks"] not in str(seen["roads"])
    with world.saving():
        world.learns([who["player"]], one["beast"])
        world.change(one["beast"], place=one["at_town"])
    seen = play.act(who, "The white mouths open.", "FIGHT | you | Old Stopper | blood")
    assert seen["fight"]["names"][1] == "Old Stopper"
    play.act(who, "It lies still.", "TIME | 1 minute", kind="fight", text="")
    monkeypatch.setattr(mortal, "check", lambda *_: {"passed": True, "total": 32})
    play.act(who, "The knife goes in.", "TIME | 1 minute\nGONE | Old Stopper | killed")
    with world.saving():
        beasts.goes_on(world, mortal.region("jambudvipa"), world.now // 1440 + 1, list)
    assert world.thing(one["beast"])["state"] == "dead" and one["title"] not in beasts.ways(gm.Scene(world, who["party"]))
    assert len(world.things("kind='item' AND holder=? AND name LIKE '%Core of Old Stopper'", who["player"])) == 1
