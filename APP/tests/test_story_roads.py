import json
import pytest
from story import atlas, bands, beasts, body, book, cargo, dao, days, families, fight, forbidden, fresh, gm, groves, heaven, hidden, lanes, meets, mind, mortal, powers, roads, signs, standing, table, treasures, trial, walking, walls, wilds

from tests.story_play import Sheets, begun, charts, disciple, play, seed_country, vow

pytestmark = pytest.mark.filterwarnings("error::pytest.PytestUnhandledThreadExceptionWarning")  # turns are played in a thread


def test_the_wilds_crews_and_waysides_belong_to_towns_of_their_own_land():
    assert len(heaven.parts()) == 10 and all(len(set(rows)) >= 30 for rows in heaven.parts().values())
    assert len(book.mysteries()[heaven.PAGE][0]) == 3 and all(len(book.signs("empire")[answer]) == 3 for answer in book.mysteries()[heaven.PAGE][0])
    titles = []
    for land in beasts.LANDS:
        woods, crews, towns = wilds.every(land), bands.every(land), atlas.towns(land)
        runs, prey = cargo.every(land, "runs"), cargo.every(land, "prey")
        assert all(run["town"] in towns and (run["there"] not in mortal.LANDS or run["end"] in atlas.towns(run["there"])) and len(run["wrong"]) == 3 for run in runs.values())
        assert all(one["town"] in towns and one["country"] in beasts.WAYS and 0 <= min(one["levels"]) <= max(one["levels"]) <= 30 and len(one["wrong"]) == 2 for one in prey.values())
        titles.extend([*runs, *prey])
        if lanes.every(land):
            assert lanes.every(land).keys() == towns.keys() and all(one["town"] in towns and one["town"] != title for title, one in lanes.every(land).items())
        assert crews and {one["town"] for one in (*woods.values(), *crews.values())} <= towns.keys()
        assert all(len(one["spots"]) == 8 and one["country"] in beasts.WAYS for one in woods.values())
        assert all(len(one["jobs"]) == 5 and one["path"] in dao.PATHS for one in crews.values())
        for title, one in forbidden.every(land).items():
            rooms = one["rooms"]
            assert one["town"] in towns and one["find"] and len(rooms) == 5 and all(a["level"] < b["level"] for a, b in zip(rooms, rooms[1:]))
            assert "opens" in one or crews[one["clan"]]["at"] == one["at"]
            assert 60 <= atlas.way(land, one["at"], towns[one["town"]]["at"]) <= 160
            titles.extend([title, *(room["title"] for room in rooms)])
        markets, small = meets.every(land), families.every(land)
        assert {one["town"] for one in (*markets.values(), *small.values())} <= towns.keys()
        assert all(len(one["goods"]) == 6 and one["nights"] in (5, 7, 10, 15, 30) for one in markets.values())
        assert all(one["path"] in dao.PATHS and one["levels"] == sorted(one["levels"]) for one in small.values())
        plants, deep, stopped = atlas.plants(land), atlas.read(land, "deep"), wilds._stopped(land)
        assert len(plants) == (60 if lanes.every(land) else 70) and {one["town"] for one in plants.values()} <= towns.keys()
        assert len(deep) == 40 and not deep.keys() & {one["title"] for one in fresh.kinds(land)["hidden"].books}
        assert all(5 <= len(one["rooms"]) <= 7 and one["whose"] and one["rule"] for one in deep.values())
        springs, places = atlas.read(land, "springs"), groves.every(land)
        assert all(one["town"] in towns and one["gift"] in ("sits", "mends", "shows", "leads", "odd") for one in places.values())
        assert all(one["breath"][0] in ("qi", "body", "spirit", "any") for one in springs.values())
        titles.extend([*places, *springs, *(room["title"] for one in springs.values() for room in one["rooms"])])
        titles.extend([*(one["plant"] for one in plants.values()), *deep, *atlas.read(land, "hidden"), *(room["title"] for one in deep.values() for room in one["rooms"])])
        assert len(stopped) == len(set(stopped)) >= 24 and {"The road", "The wild"} <= fresh.kinds(land).keys()
    assert len(titles) == len(set(titles))


def test_a_forbidden_land_keeps_its_price_and_the_way_back(play, monkeypatch):
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))  # a child can be born on the long way
    who, world = disciple(play)
    monkeypatch.setattr(gm, "ENOUGH", 200)
    monkeypatch.setattr(wilds, "meets", lambda *_: "")
    monkeypatch.setattr(mind, "toward", lambda *_: 1)  # nobody in the camp picks a fight
    title = "The Walking Coppice"
    one = forbidden.every("empire")[title]
    told = "The branches stir.", "TIME | 1 minute"
    seen = play.act(who, *told, kind="travel", text=title + atlas.WALKS)
    camp = seen["place"]["name"]
    assert seen["standing"]["camp"] == one["clan"] and one["law"] not in str(seen)
    join, = seen["standing"]["board"]
    play.act(who, *told, kind="errand", text=join["title"])
    play.act(who, *told)
    play.act(who, *told)
    seen = play.act(who, "It is done.", *told)
    assert seen["crew"]["title"] == one["clan"] and seen["standing"]["board"]
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: 20 if (low, high) == (1, 20) else low)
    seen = play.act(who, *told, kind="errand", text=title)
    assert seen["standing"]["errand"]["room"]["number"] == 1 and one["heart"] not in str(seen)
    seen = play.act(who, *told, kind="depth", text="gather")
    assert any(item["name"] == one["find"] for item in seen["you"]["items"])
    assert not seen["standing"]["errand"]["gather"]
    seen = play.act(who, "YES", *told, text="I go on")
    assert seen["standing"]["errand"]["room"]["number"] == 2 and seen["sits"]["hour"] == 2
    assert seen["sits"]["watch"] == roads.hard(one["rooms"][1]["level"], gm.Scene(world, who["party"]).actor)
    with world.saving():
        world.change(who["player"], data=world.thing(who["player"])["data"] | {"dying": {"good": 0, "bad": 0}, "hurt": 9})
    seen = play.act(who, *told, kind="cling")
    assert "dying" not in world.thing(who["player"])["data"] and seen["standing"]["errand"]["room"]["number"] == 2  # whoever comes to is still where they fell
    points = lambda: sum(world.thing(who["player"])["data"].get("attained", {}).values())
    before = points()
    play.act(who, *told, kind="cultivate", text="2 | ")
    assert points() == before + 4
    start = world.now
    seen = play.act(who, *told, kind="depth", text="back")
    assert world.now == start + 2 * gm.DAY and seen["place"]["name"] == camp and not seen["standing"]["errand"]
    mark, = world.thing(who["player"])["data"]["marks"]
    assert mark["from"] == title and mark["weight"] == 2
    assert next(line["text"] for line in seen["lines"] if line["text"].startswith("This stays in") and title in line["text"]).count(mark["feels"].rstrip(".")) == 1
    seen = play.act(who, *told, kind="errand", text=title)
    assert seen["standing"]["errand"]["clear"]
    before = world.one("SELECT count(*) AS n FROM line WHERE kind='roll'")
    seen = play.act(who, "YES", *told, text="I go on")
    assert seen["standing"]["errand"]["room"]["number"] == 2 and world.one("SELECT count(*) AS n FROM line WHERE kind='roll'") == before
    seen = play.act(who, "YES", *told, text="I go on")
    assert seen["sits"]["hour"] == 3 and seen["standing"]["errand"]["gather"]
    for _ in range(3):
        seen = play.act(who, "YES", *told, text="I go on")
    assert seen["standing"]["errand"]["heart"] and world.one("SELECT 1 FROM event WHERE reach='world' AND place=?", seen["place"]["id"])
    seen = play.act(who, *told, kind="depth", text="back")
    assert world.one("SELECT 1 FROM event WHERE reach='region' AND place=?", seen["place"]["id"])
    seen = play.act(who, *told, kind="treat", text=mark["name"])
    assert seen["you"]["marks"][0]["weight"] == 1 and "days" not in seen["scars"]["marks"][0]


def test_a_gate_opens_to_juniors_and_shuts_with_them_inside(play, monkeypatch):
    who, world = disciple(play)
    monkeypatch.setattr(gm, "ENOUGH", 200)
    monkeypatch.setattr(wilds, "meets", lambda *_: "")
    title = "The Sunshade Fisheries"
    one = forbidden.every("empire")[title]
    told = "Ice on the water.", "TIME | 1 minute"
    seen = play.act(who, *told, kind="travel", text=title)
    assert not next(card for card in seen["forbidden"] if card["here"])["enter"]
    seen = play.act(who, *told, kind="depth", text="wait")
    assert next(card for card in seen["forbidden"] if card["here"])["enter"]
    assert len(gm.Scene(world, who["party"]).people()) == 2
    monkeypatch.setattr(hidden, "falls", lambda chance: chance == .5)
    seen = play.act(who, *told, kind="errand", text=title)
    assert seen["standing"]["errand"]["left"] == one["length"] - 1
    assert len(gm.Scene(world, who["party"]).people()) == 2
    seen = play.act(who, *told, kind="depth", text="back")
    assert seen["place"]["name"] == title and not seen["standing"]["errand"]
    play.act(who, *told, kind="errand", text=title)
    with world.saving():
        world.set("clock", (one["first"] + one["length"]) * gm.DAY)
    seen = play.act(who, *told, kind="depth", text="back")
    assert seen["standing"]["errand"]["left"] == one["length"] - one["period"]
    seen = play.act(who, *told, kind="depth", text="wait")
    assert seen["standing"]["errand"]["left"] == one["length"]
    seen = play.act(who, *told, kind="depth", text="back")
    assert not seen["standing"]["errand"] and seen["you"]["marks"][0]["weight"] == 3
    assert not world.thing(who["party"])["data"].get("unrecorded")


def test_the_night_road_and_a_hidden_haven(play, monkeypatch):
    monkeypatch.setattr(gm, "ENOUGH", 99)
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: high)
    who, world = play.born(land="ocean"), play.game.world
    view = lambda: play.game.view(who["party"], who["player"])
    start = view()
    assert start["you"]["wears"] == mortal.region("ocean")["remains"][0]
    assert start["you"]["coin"] == 0 and len(start["you"]["items"]) == 2
    assert not any(town["title"] == "Fan Bay" for town in start["cities"])
    seen = play.act(who, "The boat goes out.", "TIME | 1 minute", kind="climb")
    assert seen["hour"] == 18
    for n in range(trial.EVENTS):
        seen = play.act(who, "The turn.", "The next mark.", "TIME | 1 minute", text="I pull on the oar.")
    assert seen["hour"] == 5 and seen["you"]["trial"] == "weighing"
    seen = play.ways(who, "Way of Air | You did it.\nWay of Water | You did it.")
    seen = play.act(who, "You wake.", "TIME | 1 hour", kind="vow", text=vow(seen, "Way of Air", seen["offer"]["ways"][0]["paths"][0], "option_a"))
    assert "Net Haven" in {row["name"] for row in seen["lanes"]}
    with world.saving():
        world.change(who["player"], data=world.thing(who["player"])["data"] | {"coin": 10000})
    sail = lambda title: play.act(who, "A sail.", "TIME | 1 minute", kind="travel", text=title)
    seen = sail("Kindly Bay")
    coin = seen["you"]["coin"]
    seen = play.act(who, "Lei Su shows you Fan Bay and hands over the boat.", "TIME | 5 minutes\nITEM | skiff | a prize | you", text="I collect the boat I won.")
    bay = lambda: next(town for town in view()["cities"] if town["title"] == "Fan Bay")
    assert all(way["blocked"] for way in bay()["ways"])
    seen = play.act(who, "She sings it twice.", "TIME | 5 minutes\nLANE | Fan Bay | you | pilot", text="I give Lei Su ninety gold taels and a place on the return boat.")
    assert seen["you"]["coin"] == coin - 9000 and [way["how"] for way in bay()["ways"] if not way["blocked"]] == [atlas.BOAT]
    assert {row["name"]: row["about"] for row in seen["lanes"]}["Fan Bay"] == lanes.every("ocean")["Fan Bay"]["Road"]
    for title, deed in (("Fan Bay", "I enter the fifth gap."), ("Net Haven", "I turn at the green sand.")):
        assert sail(title + atlas.BOAT)["stays"]
        seen = play.act(who, "SAFE", "A beach.", "TIME | 1 minute", text=deed)
        assert next(town["title"] for town in seen["cities"] if town["here"]) == title
    # A season turned at sea. Of the 100 GT gained, only what remained after fares and the pilot was income.
    net = coin - 9000
    care = round(.02 * sum(map(treasures.price, treasures.among(gm.Scene(world, who["party"]).items(who["player"])))))  # for what they have picked up
    assert seen["you"]["coin"] == net - 300 - round(net * .20) - care


def test_the_southern_ocean_opens_in_an_older_world(play, monkeypatch, tmp_path):
    folder = tmp_path / "before"
    folder.mkdir()
    with monkeypatch.context() as old:
        old.setattr(mortal, "LANDS", tuple(key for key in mortal.LANDS if key != "ocean"))
        play.game = table.Table(folder, Sheets(folder))
        begun()
        who, world = disciple(play)
        assert not world.named("Net Haven", "place") and world.setting("lived ocean") is None
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    play.game = table.Table(folder, world.bodies)
    begun()
    assert play.game.world.setting("lived ocean") == world.now // gm.DAY
    for land, to in (("empire", "ocean"), ("ocean", "empire")):
        title = mortal.region(land)["crossings"][to]["title"]
        start = play.game.world.now // gm.DAY
        travel = next(row["days"] for row in play.game.view(who["party"], who["player"])["crossings"] if row["title"] == title)
        seen = play.act(who, "Land ahead.", "TIME | 26 days", "The voyage.", kind="cross", text=title)
        assert play.game.world.now // gm.DAY == start + travel
        assert seen["region"]["key"] == to and seen["place"]["name"] == mortal.region(to)["start"]
    assert seen["you"]["trial"] == "disciple"


def test_a_bearer_buys_a_well_song_and_comes_home_by_another(play, monkeypatch):
    monkeypatch.setattr(gm, "ENOUGH", 99)
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: high)
    who, world = play.born(land="desert"), play.game.world
    view = lambda: play.game.view(who["party"], who["player"])
    assert view()["you"]["coin"] == 0 and len(view()["you"]["items"]) == 3
    assert "Rush Well" in world.thing(who["player"])["data"]["home"]
    charts(world, who, "desert")
    assert not any(town["title"] == "Ash Orchard" for town in view()["cities"])
    seen = play.act(who, "Two bearers.", "TIME | 1 minute", kind="climb")
    assert seen["hour"] == 18
    for _ in range(trial.EVENTS):
        seen = play.act(who, "We cross.", "The next bend.", "TIME | 1 minute", text="I squeeze her wrist and point away from the call.")
    assert seen["hour"] == 5 and seen["you"]["trial"] == "weighing"
    seen = play.ways(who, "Way of Air | You did it.\nWay of Water | You did it.")
    seen = play.act(who, "You wake.", "TIME | 1 hour", kind="vow", text=vow(seen, "Way of Air", seen["offer"]["ways"][0]["paths"][0], "option_a"))
    with world.saving():
        world.change(who["player"], data=world.thing(who["player"])["data"] | {"coin": 12000})
    go = lambda title: play.act(who, "The road.", "TIME | 1 minute", kind="travel", text=title)
    seen = go("Copper Shade" + atlas.CARAVAN)
    assert seen["place"]["name"] == "Copper Shade"
    coin = seen["you"]["coin"]
    seen = play.act(who, "Ramu sings the road to Ash Orchard.", "TIME | 5 minutes\nLANE | Ash Orchard | you | pilot", text="I pay Ramu nine gold and promise him a cutting.")
    assert seen["you"]["coin"] == coin - 900
    assert {row["name"]: row["about"] for row in seen["lanes"]}["Ash Orchard"] == lanes.every("desert")["Ash Orchard"]["Road"]
    orchard = next(town for town in seen["cities"] if town["title"] == "Ash Orchard")
    assert {way["how"] for way in orchard["ways"]} == {"", atlas.WALKS}
    for title, how, deed in (("Ash Orchard", atlas.WALKS, "I lie low and dig by the outer pear."), ("Tamar Well", "", "I lead the camel round the quiet side.")):
        assert go(title + how)["stays"]
        seen = play.act(who, "SAFE", "The well.", "TIME | 1 minute", text=deed)
        assert next(town["title"] for town in seen["cities"] if town["here"]) == title
        assert lanes.skins((scene := gm.Scene(world, who["party"])), scene.actor)["data"]["water"] == 1


def test_the_caravan_crosses_aras_in_an_older_world(play, monkeypatch, tmp_path):
    folder = tmp_path / "before"
    folder.mkdir()
    with monkeypatch.context() as old:
        old.setattr(mortal, "LANDS", tuple(key for key in mortal.LANDS if key != "desert"))
        play.game = table.Table(folder, Sheets(folder))
        begun()
        who, world = disciple(play, land="steppe")
        assert not world.named("Tamar Well", "place") and world.setting("lived desert") is None
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    play.game = table.Table(folder, world.bodies)
    begun()
    world = play.game.world
    assert world.setting("lived desert") == world.now // gm.DAY
    for land, to in (("steppe", "desert"), ("desert", "jambudvipa")):
        title, start = mortal.region(land)["crossings"][to]["title"], world.now // gm.DAY
        shown = next(way["days"] for way in play.game.view(who["party"], who["player"])["crossings"] if way["title"] == title)
        seen = play.act(who, "A train.", "TIME | 1 minute", "A long road.", kind="cross", text=title)
        assert seen["region"]["key"] == to and seen["place"]["name"] == mortal.region(to)["start"]
        assert world.now // gm.DAY - start == shown >= atlas.days(atlas.over(land, to), atlas.TRAIN) >= 14
        assert seen["you"]["trial"] == "sectless" and world.thing(who["player"])["data"]["trial"] == "disciple"


def test_the_guard_at_seven_jars_is_one_of_the_dead(play, monkeypatch):
    monkeypatch.setattr(gm, "ENOUGH", 99)
    monkeypatch.setattr(days, "met", lambda rungs, many: [rungs[0]] * many)
    who, world = disciple(play, land="desert", coin=10000)
    town = atlas.towns("desert")
    assert {town[name]["house"] for name in powers.hosts("desert")} == {"Water Court", "Court of the Breach", "Court of Weights", "Court of the Vigil", "Court of Standards"}
    wall = walls.gate(atlas.seats("desert")["Seven Jars"])
    assert walls.shut(wall, 12 * gm.HOUR) and not walls.shut(wall, 18 * gm.HOUR)
    charts(world, who, "desert")
    seen = play.act(who, "The jars.", "TIME | 1 minute", kind="travel", text="Seven Jars" + atlas.CARAVAN)
    assert seen["place"]["name"] == "Seven Jars"
    seen = play.act(who, "A guard bars the stair.", "TIME | 1 minute\nFIGHT | you | the gate guard | bout", text="I ask the keeper to try me against his guard.")
    guard = world.thing(world.thing(who["party"])["data"]["fight"]["sides"][1][0])
    frame = body.frame(guard)
    assert frame["animal"] == "salted_dead" and frame["cl"] == fight.level(guard) > 0
    seen = play.act(who, "The guard drops the pole.", "TIME | 1 minute", kind="fight", text="")
    assert not seen["fight"] and guard["name"] in world.bodies.fights[-1][1]
    seen = play.act(who, "The skins are gone.", "TIME | 1 minute\nGONE | Water skins | stolen")
    scene = gm.Scene(world, who["party"])
    assert not lanes.skins(scene, scene.actor)
    far = atlas.days(atlas.away(scene, town["Eren"]), atlas.CAMEL)
    with world.saving():
        world.set("clock", (285 - far + 1) * gm.DAY + 18 * gm.HOUR)  # the wind through the bones at Long Dark
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: high)
    seen = play.act(who, "The wind calls.", "TIME | 1 minute", kind="travel", text="Eren")
    assert seen["stays"] and world.thing(who["party"])["data"]["passage"]["peril"]
    notes = [line["text"] for line in seen["lines"] if line["kind"] == "note"]
    assert world.now // gm.DAY == 285 and f"−{mortal.coins(atlas.FARE * far)} for the passage" in notes and f"−{far + 1} CC for water" in notes
    seen = play.act(who, "SAFE", "We turn away.", "TIME | 1 minute", text="I take his wrist, close the wax and point to the quiet side.")
    assert seen["place"]["name"] == "Eren" and not seen["stays"]


def river_works(monkeypatch):
    from pathlib import Path
    from story import ages, vast
    place = vast.read(Path(__file__).with_name("vast") / "sluice.md")
    empire = ages.every("empire")
    monkeypatch.setitem(empire, "sluice", empire["sky"] | {"key": "sluice", "last": place["title"]})
    monkeypatch.setattr(vast, "every", lambda land: {place["title"]: place} if land == place["land"] else {})
    monkeypatch.setattr(gm, "ENOUGH", 200)
    return place


def test_the_vast_river_remembers_what_was_taken_and_who_worked_there(play, monkeypatch):
    from story import vast
    works = river_works(monkeypatch)
    who, world = disciple(play, coin=500)
    title = works["title"]
    assert not play.game.view(who["party"], who["player"])["vast"]["places"]
    heard = play.act(who, f"A ferryman tells of Ash Quay in {title}.", "TIME | 1 minute")
    assert len(heard["vast"]["places"][0]["entries"]) == 1

    def step(key):
        return play.act(who, "A barge passes.", "TIME | 1 minute", kind="vast", text=key)

    came = step(title)
    assert came["place"]["name"] == "Ash Quay" and len(came["vast"]["rooms"]) == 1
    assert works["rooms"]["Ash Quay"]["Under it"] not in str(came)
    assert came["vast"]["ways"][-1]["status"] == "held"
    judge = play.game._judge
    with monkeypatch.context() as work:
        work.setattr(play.game, "_judge", lambda system, question, shape: vast.WORK if system == standing.TAKES and vast.WORK in question and works["Living here"] in question and "bucket job" in question else judge(system, question, shape))
        start = world.now
        paid = play.act(who, "They pay.", "TIME | 1 minute", text="I take the bucket job.")
        assert paid["you"]["coin"] == came["you"]["coin"] + works["wage"] and world.now == start + 8 * gm.HOUR
    assert step(vast.WORK)["vast"]["ways"][-1]["status"] == "open"
    seen = step("Weigh House")
    assert seen["vast"]["ways"][1]["status"] == "shut"
    assert step("Copper Bath")["place"] == seen["place"]
    monkeypatch.setattr(mortal.chance, "randint", lambda a, b: 20 if (a, b) == (1, 20) else a)
    assert len(step(vast.TAKE)["you"]["items"]) == len(seen["you"]["items"]) + 1
    assert step("Ash Quay")["place"]["id"] == came["place"]["id"]
    assert "Ash Quay" in vast._state(world, works)["changes"]
    judge = play.game._judge
    monkeypatch.setattr(play.game, "_judge", lambda system, question, shape: "Rope Yard" if system == standing.TAKES and "climb down the rope" in question else judge(system, question, shape))
    yard = play.act(who, "The net sways.", "TIME | 1 minute", text="I climb down the rope.")
    assert yard["place"]["name"] == "Rope Yard" and yard["sits"]["hour"] == 2
    assert step(vast.WAIT)["vast"]["ways"][-1]["status"] == "open"
    assert step("Out by the ladder")["place"]["name"] == title
    before = vast._state(world, works)
    with world.saving():
        world.set("clock", world.now + atlas.SEASON * gm.DAY)
    again = step(title)
    after = vast._state(world, works)
    assert after["news"] and len(after["lost"]) > len(before["lost"])
    assert again["place"]["id"] == came["place"]["id"] and after["news"][-1] in play.asked[-2]


def test_vast_quarters_are_shared_but_not_the_map_or_a_guards_word(play, monkeypatch):
    from story import ages, vast
    works = river_works(monkeypatch)
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    title = works["title"]
    def enter(coin=500):
        who, world = disciple(play, coin=coin)
        with world.saving():
            hero = world.thing(who["player"])
            ages.lesson(hero, "empire", ages.every("empire")["sluice"])
            world.change(hero["id"], data=hero["data"])
        assert len(play.game.view(who["party"], who["player"])["vast"]["places"][0]["entries"]) == 3
        return who, world, act(who, title + " / 0")
    def act(who, key, kind="vast"):
        return play.act(who, "A boat rocks.", "TIME | 1 minute", kind=kind, text=key)
    a, world, quay = enter()
    b, _, other = enter()
    assert quay["place"] == other["place"]
    seen = act(a, "Pay for Weigh House")
    assert seen["place"]["name"] == "Weigh House" and len(seen["vast"]["rooms"]) == 2
    assert len(play.game.view(b["party"], b["player"])["vast"]["rooms"]) == 1
    friend = play.born("She looks up.", "TIME | 1 minute", party=a["party"])
    assert [room["name"] for room in play.game.view(a["party"], friend["player"])["vast"]["rooms"]] == ["Weigh House"]
    assert act(b, "Fight for Weigh House")["fight"]
    won = act(b, "", "fight")
    assert won["vast"]["ways"][-1]["status"] == "open"
    assert act(b, "Weigh House")["place"] == seen["place"]
    assert act(a, "Clay Mill")["place"]["name"] == "Clay Mill"
    assert play.game.view(b["party"], b["player"])["place"] == seen["place"]
    _, world, barred = enter(coin=1)
    assert barred["place"]["name"] == vast._district("empire", title)["town"] and not barred["vast"].get("rooms") and barred["clock"] != quay["clock"]


def test_the_flume_can_kill_a_weak_traveller(play, monkeypatch):
    from story import vast
    works = river_works(monkeypatch)
    who, world = disciple(play, stones={"empire": {"sluice": {"read": True}}}, coin=500)
    def step(key):
        return play.act(who, "Salt cuts to the bone.", "TIME | 1 minute", kind="vast", text=key)
    step(works["title"])
    step("Pay for Weigh House")
    step("Clay Mill")
    step(vast.WORK)
    ways = {way["to"]: way["how"] for way in step(vast.WORK)["vast"]["ways"]}
    assert works["rooms"]["Black Flume"]["See"] in ways["Black Flume"]
    monkeypatch.setattr(mortal.chance, "randint", lambda a, b: a if b == 20 else b)
    seen = step("Black Flume")
    assert seen["place"]["name"] == "Black Flume" and seen["you"]["state"] == "dead"


def test_country_is_made_again_from_the_same_world_and_both_sides_share_a_tie(play, tmp_path):
    from story import country
    from story.world import World
    who, world = disciple(play)
    at = atlas.spot(gm.Scene(world, who["party"], who["player"]))
    around = lambda world: country.near(world, "empire", at, 90)
    first = around(world)
    assert first and not world.one("SELECT 1 FROM thing WHERE json_type(data,'$.site')='array'")
    other = World(tmp_path / "another")
    other.set("clock", world.now)
    assert [s["at"] for s in first] != [s["at"] for s in around(other)]
    again = World(world.folder)
    assert around(again) == first
    by = {tuple(one["site"]): one for one in first}
    left, right = next((a, b) for a in first if (b := by.get(tuple(a["ties"][0]["site"]))) and b["ties"][0]["site"] == a["site"])
    assert left["ties"][0]["tie"] == right["ties"][0]["tie"]
    other.db.close()
    again.db.close()


def test_the_third_sign_and_the_way_down(play, monkeypatch):
    from story import ages, country, walking, vast
    who, world = disciple(play)
    scene = gm.Scene(world, who["party"], who["player"])
    signs = {}
    for one in country.near(world, "empire", atlas.spot(scene), 250):
        layer = one["ages"][0]
        if ages.every("empire")[layer["key"]]["last"] not in vast.every("empire"):
            continue
        same = signs.setdefault((layer["key"], layer["sign"]), [])
        same.append(one)
        if len(same) == 3:
            break
    monkeypatch.setattr(mortal.chance, "randint", lambda a,b: b)
    with world.saving():
        for visit, one in enumerate(same):
            walking.visit(scene, [], one)
            assert ages.known(scene.actor, "empire", layer["key"]) == (visit == 2)
        scene.keep()
    start = world.now
    seen = play.act(who, "A stair.", "TIME | 2 hours", kind="local", text="search 0")
    assert [place["title"] for place in seen["vast"]["places"]] == [ages.every("empire")[layer["key"]]["last"]]
    assert world.now == start + 60 and layer["name"] in {row["name"] for row in seen["country"]["stones"]}
    road = next(road for road in seen["roads"] if not road["days"] and road["level"] == "?")
    seen = play.act(who, "Down the steps.", "TIME | 1 hour", kind="errand", text=road["title"])
    assert seen["place"]["name"] == road["title"] and world.thing(who["player"])["data"]["errand"]["level"] == layer["level"]
    prize = world.thing(who["player"])["data"]["errand"]["find"]
    play.act(who, "The first passage.", "TIME | 1 hour")
    play.act(who, "The last turn.", "TIME | 1 hour")
    seen = play.act(who, "Out of the dark.", "The way closes.", "TIME | 1 hour")
    assert world.thing(prize)["holder"] == who["player"] and "shut" in world.setting("found")[road["title"]]
    assert "search 0" not in seen["country"]["actions"] and all(one["title"] != road["title"] for one in seen["roads"])
    scene, start = gm.Scene(world, who["party"], who["player"]), world.now
    far, last = max((country.km("empire", atlas.spot(scene), one["at"]), one["site"]) for one in same)
    title = next(name for name, key in walking.known(scene).items() if key == last)
    assert far > atlas.FOOT
    seen = play.act(who, "YES", "The same roofs.", "TIME | 1 minute", text=f"I walk back to {title}.")  # whoever has been there finds it again
    assert seen["place"]["name"] == title and round((world.now - start) / 1440) == -(-far // atlas.FOOT)


def test_the_lock_keepers_second_list_leads_to_the_store(play):
    from story import country, tangles, walking
    from story.world import DAY
    who, world = disciple(play)
    title = "Bread That Coughs"
    with world.saving():
        seed_country(world, 13)
        d = tangles.districts(world, "empire")[title]
        scene = gm.Scene(world, who["party"], who["player"])
        lock = country._one(world, "empire", tuple(d["seats"]["lock"]))
        walking.visit(scene, [], lock)
        scene.keep()
    tale = tangles.book("empire")[title]
    slots = tangles._slots(world, "empire", d, tale)
    page = scene.page(None)
    assert tale["signs"]["lock"][0][0] in page and tale["truth"][d["truth"]].format(**slots) in page
    assert all(text.format(**slots) not in page for i, text in enumerate(tale["truth"]) if i != d["truth"])
    ji = world.named("Ji Lan", "person", near=scene.place["id"])
    assert ji["place"] == scene.place["id"] and ji["data"]["age"] == 48
    assert not play.game.view(who["party"], who["player"])["country"]["findings"]
    view = play.act(who, "Ji dives for her slate and shows you the weight Wen sold.", "TIME | 20 minutes\nTANGLE | 1 | 1", text="I ask Ji about the second weight.")
    assert "end" not in tangles.districts(world, "empire")[title]
    line, = view["country"]["findings"]
    assert line["ways"] == [d["seats"]["granary"], d["seats"]["shrine"]]
    notes = world.thing(who["player"])["data"]["stones"]["empire"][lock["ages"][0]["key"]]
    assert line in notes["findings"] and lock["site"] in notes[str(lock["ages"][0]["sign"])]
    way = next(s for s in view["country"]["around"] if s["name"] == slots["granary"])
    view = play.act(who, "Daylight comes through the floor.", "TIME | 1 minute", kind="walk", text=way["key"])
    assert view["place"]["name"] == slots["granary"]
    view = play.act(who, "The sale tallies prop up a false bottom.", "TIME | 1 hour\nTANGLE | 1 | 0", text="I search beneath the boards.")
    assert len(view["country"]["findings"]) == 2 and ji["hidden"] not in json.dumps(view)
    play.act(who, "Both officers sign. You take the son's place. The last of the dust is out and the boats go through.", "TIME | 2 hours\nTANGLE | 0 | 1", text="I take the pledge.")
    all_ = tangles.districts(world, "empire")
    assert all_[title]["end"] == 0 and all_[d["next"]]["since"] == world.now // DAY
    assert powers.ties(world, "empire")[powers._pair(d["home"], d["foe"])] == "friend"
    with world.saving():
        world.set("clock", world.now + atlas.SEASON * atlas.YEAR * DAY)
        tangles.go_on(world, scene.land, world.now // DAY)
    assert all(country._one(world, "empire", tuple(site))["aftermath"] == tale["ends"][0][2] for site in d["seats"].values())


def test_a_night_walk_from_the_well_and_two_sleeps_in_the_open(play, monkeypatch):
    from story import lanes, tangles
    who, world = disciple(play, land="desert", coin=30)
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    monkeypatch.setattr(gm, "ENOUGH", 99)
    with world.saving():
        world.seed, world.country = 13, {}
        world.set("country seed", world.seed)
        world.set("districts desert", tangles._lay(world, "desert", world.now // gm.DAY))
        world.set("clock", world.now // gm.DAY * gm.DAY + 12 * gm.HOUR)
    start = world.now
    scene = lambda: gm.Scene(world, who["party"], who["player"])
    seen = play.act(who, "YES", "They reach a hollow.", "TIME | 1 minute", text="I walk southwest for one day.")
    assert world.now == start + 14 * gm.HOUR and seen["you"]["coin"] == 28
    assert scene().place["data"]["camp"] and lanes.skins(scene(), scene().actor)["data"]["water"] == 1
    play.act(who, "Morning.", "TIME | 1 minute", kind="sleep")
    assert not lanes.skins(scene(), scene().actor) and not scene().actor["data"].get("worn")
    play.act(who, "A dry mouth.", "TIME | 1 minute", kind="sleep")
    assert scene().actor["data"]["worn"] == 1 and scene().actor["data"]["coin"] == 28
