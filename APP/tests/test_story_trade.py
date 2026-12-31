import random
import pytest
from story import nearby, atlas, bands, bets, body, cargo, cities, crossing, danger, dao, days, doors, fight, fresh, gm, great, halls, hidden, meets, mind, mortal, mysteries, pace, peoples, powers, purse, roads, sales, scars, sect, slip, standing, table, treasures, walls, wilds

from tests.story_play import LEFT, begun, comes, disciple, gathered, pick, play, scene_is, seed_country, spoken_price, unthreatened

pytestmark = pytest.mark.filterwarnings("error::pytest.PytestUnhandledThreadExceptionWarning")  # turns are played in a thread


def test_a_walled_city_bars_its_gate_and_somebody_who_comes_too_late_is_outside(play, monkeypatch):
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    monkeypatch.setattr(gm, "ENOUGH", 99)  # nothing is folded in this story
    monkeypatch.setattr(danger, "presses", lambda *_: None)  # and nobody there would use force
    monkeypatch.setattr(walls, "COMES", (20,))
    walled = atlas.read("jambudvipa", "cities")
    assert all(walls.gate(town)["law"] for town in walled.values())
    who, world = disciple(play, land="jambudvipa", coin=1000)
    late = lambda title: play.act(who, "The dyke road.", "TIME | 1 hour", kind="travel", text=title)
    falls = lambda die: monkeypatch.setattr(mortal.chance, "randint", lambda low, high: die if (low, high) == (1, 20) else low)
    assert "THE WALL OF Navadvara" in walls.page(gm.Scene(world, who["party"], who["player"]))
    seen = late("Kosal")
    left = seen["you"]["coin"]
    assert (seen["place"]["name"], seen["map"]["in"]) == ("Before the Gate of Kosal", "") and next(one for one in seen["cities"] if one["here"])["title"] == "Kosal" and seen["wall"]["shut"] and "opens at first light" in seen["wall"]["text"]
    assert "The gate of Kosal is barred until first light" in play.asked[-2] and "what kind of town it is" not in play.asked[-2]
    seen = play.act(who, "You knock, and somebody laughs.", "TIME | 1 minute\nGO | Kosal")  # a passage that says so opens no gate
    assert seen["place"]["name"] == "Before the Gate of Kosal" and "THE GATE OF Kosal IS BARRED" in play.asked[-2]
    falls(20)
    seen = play.act(who, "Athletics | fair | scratch | nobody | plain | to get over the wall", "On top of the wall.", "TIME | 1 minute")
    seen = play.act(who, "Down on the other side.", "NONE", text="I climb down into Kosal.")
    assert (seen["place"]["name"], seen["you"]["coin"], seen["wall"]) == ("Kosal", left, {})  # nobody asks for a toll up there
    assert "THE WALL OF Kosal" in walls.page(gm.Scene(world, who["party"], who["player"]))
    assert next(one for one in late("Saptasetu")["cities"] if one["title"] == "Kosal")["been"]
    seen = play.game.view(who["party"], who["player"])
    falls(1)
    left, hp = seen["you"]["coin"], seen["you"]["hp"]
    seen = play.act(who, "Feet in the water, and then the gate.", "TIME | 1 hour", kind="rest", text="")  # an hour's rest is a night there
    assert (seen["place"]["name"], seen["you"]["coin"], seen["you"]["hp"], world.now % 1440) == ("Saptasetu", left - 2, hp - 2, 5 * 60) and "It found them before they saw it" in play.asked[-2] and walled["Saptasetu"]["lines"][0] in play.asked[-2]
    monkeypatch.setattr(walls, "COMES", (9, 20))
    assert walls.hours(gm.Scene(world, who["party"], who["player"]), walled["Saptasetu"]) == [9]  # whoever has been there knows better
    monkeypatch.setattr(walls, "COMES", (20,))
    left = late("Talapur")["you"]["coin"]
    scene_is(play, who, 1)
    seen = play.act(who, "That is settled.", "TIME | 1 minute")
    assert seen["place"]["name"] != "Talapur" and seen["you"]["coin"] == left
    seen = play.act(who, "The bar comes off.", "TIME | 1 minute", kind="sleep", text="")
    assert (seen["place"]["name"], seen["you"]["coin"]) == ("Talapur", left - walls.gate(walled["Talapur"])["cost"])


def test_the_great_cities_fit_together(play, monkeypatch):
    names, games = set(), set()
    for land in mortal.LANDS:
        towns = {cities.key(town): town for town in atlas.towns(land)}
        assert len(cities.files(land)) == len(list((cities.FOLDER / land).glob("*.md")))
        for key in cities.files(land):
            town = towns[key]
            city = cities.get(land, town)
            assert city["name"] == town and city["size"] in ("great", "town")
            ruler, rich, places = atlas.towns(land)[town], city["powers"], city["places"]
            people = {one["name"] for one in city["people"]}
            great = city["size"] == "great"
            assert city["trades"] and len(people) == len(city["people"])
            if great:
                assert len(places) >= 9 and len(people) >= 12 and len(rich) >= 5
            else:
                village = land == "yamato" and town in ("Dog Ferry", "Hot Tiles")
                assert 4 <= len(places) <= (8 if village else 6) and 5 <= len(people) <= (10 if village else 8) and 2 <= len(rich) <= 3
            assert not names.intersection(people) and not names.intersection(rich) and not people.intersection(rich)
            names.update(people, rich)
            assert all(person["at"] in places for person in city["people"])
            assert all(one["is"] in peoples.beast.PEOPLES for one in city["people"] if "is" in one)
            dealers = [one for one in city["people"] if "wares" in one]
            assert len(dealers) >= 2 if great else len(dealers) <= 1
            assert all(one["wares"] in {0: (3, 4, 5, 6), 1: (2, 3), 2: (1,)}[one["grade"]] for one in dealers) and sum(one["grade"] == 2 for one in dealers) <= 1
            assert len({one["trade"] for one in rich.values()}) == len(rich)
            for name, one in rich.items():
                assert name.removeprefix("The ") != ruler["house"] and one["head"] in people and 1 <= one["level"] < ruler["level"] and one["level"] <= 14
                assert {one["against"][0], one["with"][0]} <= rich.keys() - {name}
            assert not city["tables"] or (len(city["tables"]) >= 2 if great else len(city["tables"]) == 1)
            for game in city["tables"]:
                assert game["title"] not in games and game["at"] in places and 0 < game["low"] <= game["high"] and len(game["bets"]) >= 2
                games.add(game["title"])
                assert all(0 < chance <= 100 and 80 <= round(pay * chance, 8) <= 97 for _, pay, chance in game["bets"])
            assert len(city["goings"]) >= 10 and len(city["schemes"]) >= 4 and len(city["matters"]) >= 5 if great else (len(city["goings"]), len(city["schemes"])) == (5, 1) and len(city["matters"]) in (2, 3)
            effects = {one["effect"].partition(" ")[0] for one in city["schemes"]}
            assert effects <= {"trade", "head", "none"} and (not great or len(effects) == 3)
            for one in city["schemes"]:
                what, _, whom = one["effect"].partition(" ")
                assert bool(whom) == (what == "head") and whom not in {power["head"] for power in rich.values()}
                assert one["one"] in rich and one["other"] in rich.keys() - {one["one"]} and one["size"] in powers.PAYS and all(place in places for place, _ in one["clues"])
            assert all(len(ways) == 2 and all(line.format(who="A", name="B") for line in (text, *ways)) for text, ways in city["matters"].items())
            assert all(": " in sight for sight in city["road"])

    who, world = disciple(play, land="jambudvipa/coats")
    scene = gm.Scene(world, who["party"], who["player"])
    town, city, circles = "Kshetrapala Watch", cities.here(scene), scene.land["circles"]
    pupils = {one["name"]: world.named(one["name"], "person") for circle in circles for one in circle["people"]}
    assert len(circles) == 6 and len(pupils) == 28 and all(one["data"]["wants"] and one["data"]["path"] in dao.PATHS and one["data"]["dao"] in dao.every() for one in pupils.values())
    assert all(world.thing(world.named(circle["name"], "faction")["place"])["name"] == circle["at"] and f"{circle['name']}, at {circle['at']}" in sect.page(scene) for circle in circles)
    play.stage(who, ("GO", "The Stubble Square"))
    play.act(who, "Kunjan Pathare picks a straw out of his ear.", "NONE")
    scene = gm.Scene(world, who["party"], who["player"])
    told = scene.page([])
    assert f"Both Feet: {circles[2]['about']} Among them: Kazama Suzu, Kunjan" in told and circles[0]["about"] not in told and "on the path of Body Refining. One of Both Feet." in told
    assert roads.sights(scene.land, "Saltstairs", town) == cities.get("jambudvipa", "Saltstairs")["road"] != roads.sights(scene.land, town, "Sutradhara") == scene.land["wayside"]
    assert not scene.city and city["name"] == town and world.thing(world.town(scene.place["id"]))["name"] == "Borrowed Coats"
    assert "THE RICH OF Kshetrapala Watch" in powers.page(scene) and len(cities.page(scene, town, []).split()) <= 300
    assert next(card for card in crossing.cities(scene) if card["title"] == town)["power"]["trades"] == city["trades"]
    assert world.named("Palash Nimgaon", "person")["data"]["grade"] == 1
    near = scene.nearby()
    assert len(near) == 14 and sum(row["name"] in city["places"] for row in near) == 7
    assert any(row["name"] in {spot["name"] for spot in scene.land["places"]} for row in near)
    assert any(going in corner for corner in scene.corners() for going in city["goings"])
    assert any(line in corner for corner in scene.corners() for line in scene.land["corners"])
    with world.saving():
        world.set("clock", world.now + 60)
        assert scene.nearby() == near
        hidden_place = next(name for name in city["places"] if name not in {row["name"] for row in near})
        for name in city["places"].keys() - {hidden_place}:
            world.learns(scene.ids, world.named(name, "place")["id"])
        assert hidden_place in {row["name"] for row in scene.nearby()}
        with monkeypatch.context() as now:
            now.setattr(hidden, "falls", lambda chance: chance == 1 / 2)
            matter = pace._matter(scene, world.now)[2]
            assert any(matter["behind"] in ways for ways in city["matters"].values())
        plot = world.thing(powers.inside(world, scene.land, town, world.now))
        assert plot["hidden"] in powers.page(scene)
        world.set("clock", world.now + 60)
        assert plot["about"] in [row["text"] for row in scene.news(60)]
    play.stage(who, ("GO", "The Mixed Perch"))
    play.act(who, "The crows line up.", "NONE")
    scene = gm.Scene(world, who["party"], who["player"])
    assert not scene.city and "The Blind Harrow" in bets.page(scene) and "Three Hops Late" in [one["name"] for one in scene.people()]
    assert plot["hidden"] in powers.page(scene) and len(scene.nearby()) == 14
    late = world.named("Three Hops Late", "person")
    wants = late["data"].pop("wants")
    assert late["hidden"] == "" and f"On their mind: {wants}" in scene.page([])
    assert "On their mind" not in scene.page([]).partition("NEARBY")[2].partition("RECORDS")[0]
    far = next(one for one in city["people"] if one["at"] != scene.place["name"])
    for asks in (far["wants"], f"I look for {far['name']}."):
        scene.page([])
        assert f"On their mind: {far['wants']}" in scene.brought(asks, [])
    world.change(late["id"], data=late["data"], hidden=f"{wants} Killed Ro.")  # as those came into a world who were there before
    roads.settle_city(world, "jambudvipa", "Kshetrapala Watch")
    late = world.thing(late["id"])
    assert (late["data"]["wants"], late["hidden"]) == (wants, "Killed Ro.")

    town = "Taihwa"
    with world.saving():
        roads.there(world, "jambudvipa", atlas.called("jambudvipa", town))
        old, new = (world.named(name, "person") for name in ("Molvan Aki", "Tinu Parel"))
        coup = {"home": town, "town": town, "one": "Iron Sole", "other": "Green Gall", "effect": "head Tinu Parel"}
        powers._changes(world, scene.land, coup, world.now)
        now = world.thing(new["id"])
        assert now["place"] == old["place"] != new["place"] and now["data"]["level"] == cities.get("jambudvipa", town)["powers"]["Green Gall"]["level"]
        assert cities.today(world, "jambudvipa", town)["Green Gall"]["head"] == "Tinu Parel" and "head of the Green Gall now" in world.notes(new["id"], "fact")[0]
        world.change(new["id"], state="dead")
        assert not powers._fits(world, "jambudvipa", coup["effect"], town, town) and powers._fits(world, "jambudvipa", "trade", town, town)

        roads.there(world, "jambudvipa", atlas.called("jambudvipa", "Nagapora"))
        naga, human, water = world.named("Thelavi Sol", "person"), world.named("Pullan Sevi", "person"), world.named("Down Market", "place")["id"]
        naga["data"]["path"] = "Qi Cultivation"  # as her life will have it
        assert body.frame(naga)["animal"] == naga["data"]["is"] == "tank_naga" and body.frame(naga)["dao"] in ("upstream", "undertow") and not body.frame(human | {"data": {"level": 3}})
        met = [days.stranger(world, scene.land, "boatman", 3, 30, water) for _ in range(12)]
        assert {body.frame(one)["animal"] for one in met if ", naga " in one["about"]} == {"naga"} and not any(body.frame(one) for one in met if ", naga " not in one["about"])


def test_a_life_in_hakata(play, monkeypatch):
    monkeypatch.setattr(gm, "ENOUGH", 99)  # nothing is folded in this story
    who, world = disciple(play, land="yamato/kagemori", coin=1500)
    land, city = mortal.region("yamato"), cities.get("yamato", "Hakata")
    scene = lambda: gm.Scene(world, who["party"], who["player"])
    card = lambda: next(town["power"] for town in crossing.cities(scene()) if town["title"] == "Hakata")
    seen = play.act(who, "A ship comes in.", "TIME | 1 minute", kind="travel", text="Hakata")
    assert seen["map"]["in"] == "Hakata" and card()["trades"] == city["trades"] and not bets.page(scene())
    assert "holds" not in powers.card(world, "yamato", "Hakata")
    for person in city["people"]:
        one = world.named(person["name"], "person")
        assert world.thing(one["place"])["name"] == person["at"] and world.town(one["place"]) == seen["place"]["id"] and one["data"]["wants"] == person["wants"]
        if "wares" in person:
            stock = [item for item in treasures.among(scene().items(one["id"])) if item["data"]["treasure"]["kind"] != "map"]
            assert len(stock) == person["wares"] and one["data"]["grade"] == person["grade"] and all(treasures.price(item) > 0 for item in stock)
    with world.saving():
        world.change(one["id"], state="gone", place=None)
        steps = world.named("The Porcelain Steps", "place")
        world.change(steps["id"], about="The dishes are gone.")
        roads.there(world, "yamato", atlas.called("yamato", "Hakata"))
        assert world.thing(steps["id"])["about"] == "The dishes are gone."
        assert world.thing(one["id"])["state"] == "gone" and not world.thing(one["id"])["place"]
    assert all(any(going in corner for going in city["goings"]) for corner in scene().corners())
    with monkeypatch.context() as now:
        now.setattr(hidden, "falls", lambda _: True)
        assert {pace.drawn(world, scene().land["house"], "A", "B", "A town", town="Hakata")["text"] for _ in city["matters"]} == {text.format(name="A", who="B") for text in city["matters"]}
    seen = play.act(who, "You climb into the wreck.", "TIME | 1 minute\nGO | The Keel Upstairs", text="I climb up to The Keel Upstairs.")
    assert seen["place"]["name"] == "The Keel Upstairs"
    assert "The Keel Upstairs" in play.asked[-2] and "A wreck" in play.asked[-2] and "Uroko Shichi: A demon" in play.asked[-2]
    assert "Uroko Shichi" in powers.page(scene()) and "the red boat pays 2.2" in bets.page(scene())
    assert len(cities.page(scene(), "Hakata", []).split()) <= 300
    before = seen["you"]["coin"]
    for roll, answer, words, gain, told in ((.2, "5 ST", "Five silver", 60, "wins and gets"), (.8, "5 ST", "Five silver", -50, "loses the stake"), (.2, "1 CC", "One copper", 0, "stakes run from"), (.2, "50 GT", "Fifty gold", 0, "has only")):
        with monkeypatch.context() as now:
            now.setattr(mortal.chance, "random", lambda: roll)
            seen = play.act(who, f"Through the Breach: the red boat | {answer}", "The boat comes out.", "TIME | 1 minute", text=f"{words} on the red boat.")
        assert told in play.asked[-2] and seen["you"]["coin"] == before + gain
        before += gain
    with monkeypatch.context() as now, world.saving():
        now.setattr(mortal.chance, "choice", lambda rows: next(one for one in rows if one["effect"] == "trade"))
        plot = world.thing(powers.inside(world, land, "Hakata", world.now))
    data = plot["data"]
    assert card()["holds"][data["other"]] == "the fence rents" and plot["hidden"] in powers.page(scene())
    with world.saving():
        for place, clue in data["clues"]:
            unthreatened(world, who)
            here = scene()
            assert clue in mysteries.looks(here, [], plot["name"])[1] and here.place["name"] == place
            here.keep()
        here = scene()
        assert powers.sides(here, [], powers._sides(plot)[1]) and world.thing(plot["id"])["state"] == "done"
    assert "the fence rents" in card()["holds"][data["one"]] and "White Chip Bank: the fence rents" in powers.page(scene()) and "lost the fence rents" in powers.page(scene())
    assert world.one("SELECT reach FROM event WHERE text=?", f"Hakata: {data['done']}")["reach"] == "region"
    with world.saving():
        for _ in city["schemes"][1:]:
            plot = world.thing(powers.inside(world, land, "Hakata", world.now))
            assert plot["data"]["effect"] != "trade"
            powers._ends(world, land, plot, world.now, True)
        head = cities.today(world, "yamato", "Hakata")["Rush Coat Brotherhood"]["head"]
        assert head == "Muneoka Genpachi" and world.thing(world.named(head, "person")["place"])["name"] == "The Rush Baths"
        later = world.thing(powers.inside(world, land, "Hakata", world.now))
        assert later["data"]["effect"] == "none" and later["data"]["one"] in city["powers"] and later["data"]["other"] in city["powers"]


def test_the_host_receives_those_who_keep_the_peace(play, monkeypatch):
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    monkeypatch.setattr(gm, "ENOUGH", 99)
    who, world = disciple(play)
    title = "The Washing Pear Tree"
    unheard = world.fresh.unheard
    monkeypatch.setattr(world.fresh, "unheard", lambda pool: title if title in pool else unheard(pool))
    monkeypatch.setattr(hidden, "falls", lambda chance: chance in (hidden.CORNER, hidden.DEEP))
    monkeypatch.setattr(pace, "left", LEFT)
    scene_is(play, who, 0)
    seen = play.act(who, "An opening.", "TIME | 1 minute", kind="skip", text="")
    place = world.setting("found")[title]
    assert seen["place"]["name"] != title and seen["skip"] and title in play.asked[-2]
    assert not seen["springs"]
    monkeypatch.setattr(roads, "harm", lambda *_: "")
    play.act(who, "Inside.", "TIME | 1 hour", kind="errand", text=title)
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: 20 if (low, high) == (1, 20) else low)
    for part, room in enumerate(place["rooms"], 1):
        seen = play.act(who, "YES", "On.", *["Welcome."] * (part == len(place["rooms"])), "TIME | 1 minute", text="I go on")
    assert seen["springs"][0]["here"] and place["found"] not in str(seen) and place["rule"] not in str(seen)
    host = world.thing(world.setting("found")[title]["host"])
    assert host["place"] == seen["place"]["id"] and host["data"]["being"]
    assert not play.act(who, "Home.", "TIME | 1 minute", kind="travel", text="Baizha")["springs"][0]["here"]
    seen = play.act(who, "Welcome again.", "TIME | 1 minute", kind="travel", text=title)
    assert seen["springs"][0]["here"] and not seen["sits"]["watch"] and seen["sits"]["hour"] == 2
    points = lambda: sum(world.thing(who["player"])["data"]["attained"].values())
    before = points()
    play.act(who, "KEPT", "Still.", "TIME | 1 minute", kind="cultivate", text="3 | |")
    assert points() == before + 6
    seen = play.act(who, "BROKEN", "Outside.", "TIME | 1 minute", text="I claim the servant stole my coat. I know she did not.")
    assert not seen["springs"] and seen["place"]["name"] != title
    assert play.act(who, kind="travel", text=title)["place"]["name"] == seen["place"]["name"]


def test_small_places_give_what_they_give_and_take_their_price(play, monkeypatch):
    monkeypatch.setattr(gm, "ENOUGH", 99)
    monkeypatch.setattr(hidden, "falls", lambda *_: False)
    monkeypatch.setattr(danger, "presses", lambda *_: None)
    who, world = disciple(play, coin=2000)
    data = lambda: world.thing(who["player"])["data"]
    go = lambda title: play.act(who, "Here.", "TIME | 1 minute", kind="travel", text=title)
    seen = go("The Dripping Millet")
    assert seen["sits"]["grove"] and seen["place"]["name"] == "The Dripping Millet"
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: 20 if (low, high) == (1, 20) else low)
    play.act(who, "YES", "GIVEN", "Still.", "TIME | 1 minute", text="I cultivate for two hours under the water and put the stalks back.")
    assert sum(data()["attained"].values()) == 4
    ducks = "The Ducks' Winter Walk"
    assert go(ducks)["place"]["name"] == ducks
    seen = play.act(who, "GIVEN", "There.", "TIME | 1 minute", text="I scatter rice and plant a pole in a print.")
    place, = world.setting("found")
    assert next(one for one in seen["roads"] if one["title"] == place)["walk"] in (1, 2) and seen["place"]["name"] == ducks
    play.act(who, "Nothing.", "TIME | 1 minute", text="I scatter more rice.")
    assert len(world.setting("found")) == 1
    go("The Iron Gate")
    poplar, ford = "The Soft Bark Poplar", "The Wages Ford"
    assert go(poplar)["place"]["name"] == poplar
    with world.saving():
        one = gm.Scene(world, who["party"]).actor
        world.learns([one["id"]], world.named("Senior Sister Kuang", "person")["id"])
        scars.leave(one, "gate", 2, **scars.every()["gate"][0])
        world.change(one["id"], data=one["data"])
    play.act(who, "GIVEN", "Better.", "TIME | 1 minute", text="I press my ribs to the tree and pad it with wool.")
    assert data()["marks"][0]["weight"] == 1
    assert go(ford)["place"]["name"] == ford
    play.act(who, "TAKEN | Copper Toes | The toes stiffen.", "A name.", "TIME | 1 minute", text="I wet my pay slip and pocket it all.")
    assert data()["marks"][-1]["from"] == ford and {poplar, ford, ducks} == data()["groves"].keys()


def test_a_crew_takes_you_in_pays_your_share_and_stands_by_the_winner_of_a_bout(play, monkeypatch):
    who, world = disciple(play)
    monkeypatch.setattr(gm, "ENOUGH", 200)
    view = lambda: play.game.view(who["party"], who["player"])
    data = lambda: world.thing(who["player"])["data"]
    scene = gm.Scene(world, who["party"], who["player"])
    crew = bands.every("empire")["The Downhill Brides"]
    title, camp = crew["title"], crew["camp"].partition(" | ")[0]
    told = ("The chair is down.", "TIME | 1 minute")
    with world.saving():
        wilds._people(scene, crew, False)
        scene.keep()
    assert not view()["camps"] and title in wilds._heard_of(scene)
    start = world.now
    seen = play.act(who, *told, text=f"Go with {title}. Take me to your boss.")
    assert world.now == start + gm.DAY and "threat" not in world.thing(who["party"])["data"]
    assert seen["place"]["name"] == seen["camps"][0]["title"] == camp and crew["now"] in play.asked[-2]
    join, = seen["standing"]["board"]
    assert join["danger"] == 2 and not join["pay"] and join["about"] == crew["in"].format(name=scene.actor["name"])
    second = world.thing(bands.heads(world, title)["second"])
    seen = play.act(who, *told, text=join["title"])
    assert seen["standing"]["errand"]["mate"] == second["name"]
    play.act(who, "LEFT | ran off", "You walk away.", "NONE", text="I give up and run away.")
    assert not view()["standing"]["board"] and not view()["crew"]
    with world.saving():
        world.set("clock", world.now + 10 * gm.DAY)
        world.bodies.kept[scene.actor["name"]]["level"] = crew["level"]

    def run(job):
        begun = play.act(who, *told, kind="errand", text=job["title"])
        play.act(who, *told)
        play.act(who, *told)
        return begun["standing"]["errand"]["mate"], play.act(who, "It is over.", *told)

    _, seen = run(join)
    assert data()["crew"] == {"title": title, "rank": "new hand", "jobs": 0}
    assert len(seen["standing"]["board"]) == 3
    job = seen["standing"]["board"][0]
    pay, coin = standing.PAY[job["danger"]] / 2, data()["coin"]
    assert job["pay"] == f"{pay:g} GT"
    mate, seen = run(job)
    assert data()["coin"] == coin + pay * mortal.COINS["GT"] and seen["standing"]["heat"] == job["danger"] * 2
    assert world.named(mate, "person")["place"] == seen["place"]["id"]
    for _ in range(2):
        _, seen = run(seen["standing"]["board"][0])
    assert seen["crew"]["rank"] == "hand"
    play.act(who, *told, kind="sleep")
    assert crew["now"] in play.asked[-2] and not bands.brews(gm.Scene(world, who["party"]))
    with world.saving():
        world.change(who["player"], data=data() | {"crew": {"title": title, "jobs": 14, "rank": "old hand"}})
    _, seen = run(view()["standing"]["board"][0])
    assert seen["crew"]["rank"] == "second" and world.bond(second["id"], who["player"]) < 0
    boss = world.thing(bands.heads(world, title)["boss"])
    days.born(world, [boss], lambda texts: [[1.0] + [0.0] * 767] * len(texts))
    assert play.act(who, *told, text="Challenge the boss before them all.")["fight"]["bout"]
    seen = play.act(who, *told, kind="fight", text="")
    assert seen["crew"]["rank"] == "boss" and seen["camps"][0]["boss"] == scene.actor["name"]
    coin = data()["coin"]
    with world.saving():
        world.set("clock", world.now + 7 * gm.DAY)
    play.act(who, *told)
    assert data()["coin"] == coin + sum(standing.PAY[job["danger"]] for job in crew["jobs"].values()) * mortal.COINS["GT"] / 10
    job = view()["standing"]["board"][0]
    play.act(who, *told, kind="errand", text=job["title"])
    play.act(who, "LEFT | ran off", "You walk away.", "NONE", text="I give up and run away.")
    assert title in data()["house"]["faults"][-1][0]
    assert not play.act(who, *told, text=f"Leave {title} for good.")["crew"] and world.bond(second["id"], who["player"]) <= fight.HATE
    with world.saving():
        world.set("clock", world.now + 10 * gm.DAY)
    assert not view()["standing"]["board"]  # an enemy takes nobody in


def test_a_peaceful_crew_shows_the_way_but_hearsay_does_not(play, monkeypatch):
    who, world = disciple(play, trial="sectless", house=None)
    scene = gm.Scene(world, who["party"], who["player"])
    crew = next(one for one in bands.every("empire").values() if not one["force"])
    title, camp = crew["title"], crew["camp"].partition(" | ")[0]
    town = crossing._towns(scene)[crew["town"]]
    scene.actor["data"]["been"] = [crew["town"]]
    assert crew["known"] in str(crossing.cities(scene)) and not wilds.camps(scene)
    kind = fresh.kinds("empire")[title]
    assert crew["law"] in kind.ask and kind.books == list(crew["jobs"].values()) and title not in world.fresh.lacks("empire")
    start = atlas.spot(scene)
    crew = crew | {"at": [(a + b) / 2 for a, b in zip(start, town["at"])]}
    monkeypatch.setattr(bands, "every", lambda _: {title: crew})
    monkeypatch.setattr(mortal.chance, "uniform", lambda a, b: (a + b) / 2)
    with world.saving():
        with monkeypatch.context() as road:
            road.setattr(wilds, "perils", lambda *_: [])
            road.setattr(hidden, "falls", lambda odds: next(rolls))
            rolls = iter([False, True, True])
            text = wilds.meets(scene, [], town, scene.land["map"]["town"], "")
        assert title in text and "threat" not in scene.party["data"] and not wilds.camps(scene)
        assert not wilds.guides(scene, "I ask about work.")
        wilds.brought(scene, [], f"Go with {title}")
        assert camp in wilds.camps(scene) and not scene.party["data"].get("threat")
        scene.on_go([], standing.of(scene)["at"])
        crossing.travels(scene, [], camp + atlas.WALKS)
        assert scene.place["name"] == camp
        bands.joined(scene, title, True)
        for job in crew["jobs"]:
            bands.served(scene, [], job)
        assert len(bands.heads(world, title)["done"]) == 5 and title in world.fresh.lacks("empire", [title])
        scene.actor["data"]["crew"].update(rank="old hand", jobs=14)
        bands.served(scene, [], job)
        scene.keep()
        world.change(bands.heads(world, title)["boss"], state="dead")
        assert world.thing(who["player"])["data"]["crew"]["rank"] == "boss"


def test_hearing_of_a_night_market_buying_selling_and_going_home(play, monkeypatch):
    who, world = disciple(play, coin=500)
    one = next(iter(meets.every("empire").values()))
    town, title = one["town"], one["title"]
    card = lambda seen: next(city["meets"] for city in seen["cities"] if city["title"] == town)
    with world.saving():
        roads.there(world, "empire", atlas.cities("empire")[town])
    play.stage(who, ("GO", town))
    seen = play.game.view(who["party"], who["player"])
    assert not card(seen)
    seen = play.act(who, f"An old man tells you of {title}.", "TIME | 5 minutes", text="Where can I sell without questions?")
    assert card(seen)[0]["left"] == 4 and "goods" not in card(seen)[0]
    day = world.now // 1440
    seen = play.act(who, "Four days go by, and the cloth is laid.", "TIME | 1 hour", text=f"I haul sacks until {title}.")
    goods = card(seen)[0]["goods"]
    assert world.now // 1440 == day + 4
    assert len(goods) == 4 and seen["hour"] == 21 and all(item["secret"] not in str(seen) for item in one["goods"])
    bought = next(item for item in goods if item["money"])
    name, worth = bought["name"], meets.price(bought["cost"])
    seen = play.act(who, "You pay.", "TIME | 5 minutes", kind="buy", text=name)
    thing = world.named(name, "item")
    assert thing["holder"] == who["player"] and thing["hidden"] and thing["hidden"] not in str(seen)
    assert seen["you"]["coin"] == 500 - worth and len(card(seen)[0]["goods"]) == 3
    seen = play.act(who, "A man takes it.", "NONE", kind="sell", text=name)
    assert world.thing(thing["id"])["holder"] != who["player"] and seen["you"]["coin"] == 500
    barter = next(item["name"] for item in goods if not item["money"])
    seen = play.act(who, "You strike a bargain.", "NONE", text=f"I agree to their terms for {barter}.")
    assert world.named(barter, "item")["hidden"] and seen["you"]["coin"] == 500 and len(card(seen)[0]["goods"]) == 2
    play.act(who, "MARKET | shown", "The purses catch the light.", "NONE", text="I openly show everyone my gold.")
    monkeypatch.setattr(hidden, "falls", lambda chance: chance == .5)
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: high)
    seen = play.act(who, "YES", "Somebody waits.", "TIME | 1 hour", kind="homeward", text="I take the roofs instead of the lane.")
    threat = world.thing(who["party"])["data"]["threat"]
    assert threat["guarded"] and threat["wants"] == one["after"] and "goods" not in card(seen)[0]
    seen = play.act(who, "Stealth | fair | name | nobody | plain | to slip by", "You get away.", "TIME | 5 minutes", text="I slip by.")
    assert next(line for line in reversed(seen["lines"]) if line["kind"] == "roll")["data"]["edge"] == "advantage"


def test_a_smuggler_gets_past_a_patrol_and_a_gate_or_loses_the_load(play, monkeypatch):
    monkeypatch.setattr(gm, "ENOUGH", 99)
    monkeypatch.setattr(mind, "toward", lambda *_: 1)  # the people on the quay let the smuggler get as far as the patrol
    who, world = disciple(play, land="jambudvipa", trial="sectless", coin=5000)
    scene = lambda: gm.Scene(world, who["party"], who["player"])
    monkeypatch.setattr(walls, "hours", lambda *_: [comes])
    die = mortal.chance.randint
    monkeypatch.setattr(mortal.chance, "randint", lambda a, b: fell if (a, b) == (1, 20) else die(a, b))
    for fell_at_gate, arrives, title in ((20, 11, "A Bed Above the Spray"), (1, 21, "Breakfast in Silence")):  # the second time the gate is shut, and they wait for the morning
        fell, comes = 20, 11
        run = cargo.every("jambudvipa", "runs")[title]
        play.act(who, "The landing.", "TIME | 1 minute", kind="travel", text=run["town"])
        play.act(who, "The offer.", "TIME | 1 minute", text=cargo.ASK)
        seen = play.act(who, "A bundle.", "TIME | 1 minute", text=f"I accept {title}.")
        item = cargo.watched(scene())
        assert item and seen["you"]["items"][-1]["cargo"] and item["data"]["run"] == scene().promises()[-1]["id"]
        town = atlas.cities("jambudvipa")[run["end"]]
        assert walls.gate(town) and wilds.perils(scene(), town, atlas.ACROSS)[0][0] < wilds.perils(scene(), town, "")[0][0]
        with monkeypatch.context() as stop:
            stop.setattr(hidden, "falls", lambda _: True)
            play.act(who, "The patrol.", "TIME | 1 minute", kind="travel", text=run["end"])
        assert scene().party["data"]["threat"]["search"] == item["id"] and not scene().city
        slip = "Stealth | fair | money | nobody | plain | to get the goods through"
        play.act(who, slip, "The patrol moves on.", "TIME | 1 minute", text="I slip behind the cart.")
        assert "threat" not in scene().party["data"] and cargo.watched(scene())
        comes = arrives
        play.act(who, "The gate.", "TIME | 1 minute", kind="travel", text=run["end"])
        if comes == 21:
            assert walls.barred(scene())
            play.act(who, "The morning.", "TIME | 1 minute", kind="gate")
        assert scene().party["data"]["threat"]["search"] == item["id"] and scene().city["title"] == run["end"]
        fell = fell_at_gate
        before = scene().actor["data"]["coin"]
        play.act(who, slip, "They search.", "TIME | 1 minute", text="I slip behind the cart.")
        if fell == 20:
            play.act(who, "The pay.", "TIME | 1 minute", text=f"Deliver {item['name']}")
            assert scene().actor["data"]["coin"] == before + item["data"]["worth"]
            assert {run["town"], run["end"]} <= set(scene().actor["data"]["friends_below"])
            assert world.thing(item["data"]["run"])["state"] == "kept"
        else:
            assert world.thing(item["id"])["state"] == "gone" and scene().actor["data"]["coin"] < before
            assert world.thing(item["data"]["run"])["state"] == "broken"
        assert not cargo.watched(scene()) and title in world.setting("runs")


def test_a_robber_wins_the_load_sells_it_and_is_hunted(play, monkeypatch):
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    monkeypatch.setattr(gm, "ENOUGH", 99)
    who, world = disciple(play, trial="sectless", coin=5000)
    scene = lambda: gm.Scene(world, who["party"], who["player"])
    prey = cargo.every("empire", "prey")["Beds for the Walk Home"]
    chosen = next(iter(wilds.meant(scene(), "I wait by the river road for a barge.")))
    die, choose = mortal.chance.randint, mortal.chance.choices
    with monkeypatch.context() as wait:
        wait.setattr(hidden, "falls", lambda _: True)
        wait.setattr(mortal.chance, "randint", lambda a, b: 20 if (a, b) == (1, 20) else die(a, b))
        wait.setattr(mortal.chance, "choices", lambda pool, *a, **kw: [prey] if prey in pool else choose(pool, *a, **kw))
        play.act(who, "A punt.", "TIME | 1 minute", kind="roam", text=chosen)
    guard = scene().party["data"]["prey"]["guard"]
    assert len(guard) == prey["many"] and "threat" not in scene().party["data"]
    play.engage(who, f"{scene().actor['name']} | {prey['lead'][0]} | ambush", "The blades come out.", "I attack from cover.")
    assert guard[0] in scene().party["data"]["fight"]["sides"][1]
    play.act(who, "They yield.", "TIME | 1 minute", kind="fight", text="")
    item, = cargo.loads(scene())
    assert item["data"]["worth"] == 100 * prey["worth"] and "prey" not in scene().party["data"]
    monkeypatch.setattr(danger, "HUNTS", 1)
    assert not danger.hunts(scene())
    monkeypatch.setattr(danger, "HUNTS", 0)
    town = next(town for town in ("Xiazhou", "Changping") if town != item["data"]["stolen"])
    with monkeypatch.context() as calm:
        calm.setattr(mind, "toward", lambda *_: 1)  # nobody they meet on the way there comes at them
        calm.setattr(days, "needed", lambda *_: True)  # and the hunter lives through the days until then
        play.act(who, "The town.", "TIME | 1 minute", kind="travel", text=town)
    before = scene().actor["data"]["coin"]
    play.act(who, "Silver.", "TIME | 1 minute", text=f"Fence {item['name']}")
    assert not cargo.loads(scene()) and scene().actor["data"]["coin"] == before + 50 * prey["worth"]
    hunter, = world.things("kind='person' AND json_extract(data,'$.seeks') IS NOT NULL")
    with world.saving():
        world.set("clock", max(world.now, hunter["data"]["seeks"]))
        world.db.execute("DELETE FROM bond WHERE person!=?", (hunter["id"],))  # whoever was robbed would come as well
    monkeypatch.setattr(danger, "HUNTS", 1)
    assert danger.hunts(scene())["who"]["id"] == hunter["id"] and fight.level(hunter) >= prey["levels"][1]


def test_a_mortal_lets_one_cart_pass_and_takes_a_toll_on_the_next(play, monkeypatch):
    who, world = play.born(), play.game.world
    scene = lambda: gm.Scene(world, who["party"], who["player"])
    with world.saving():
        one = scene()
        one.actor["data"]["trial"] = "refused"
        one.keep()
    chosen = next(iter(wilds.meant(scene(), "I look for a merchant to rob.")))
    monkeypatch.setattr(hidden, "falls", lambda chance: chance in (1 / 3, 1 / 4))
    die = mortal.chance.randint
    monkeypatch.setattr(mortal.chance, "randint", lambda a, b: 20 if (a, b) == (1, 20) else die(a, b))
    play.act(who, "One cart.", "TIME | 1 minute", kind="roam", text=chosen)
    assert scene().actor["body"]["level"] == 0 and scene().party["data"]["prey"]
    play.act(who, "PASS", "The cart goes by.", "NONE", text="I let them pass.")
    assert "prey" not in scene().party["data"] and not cargo.loads(scene())
    play.act(who, "Another cart.", "TIME | 1 minute", kind="roam", text=chosen)
    prey = cargo.every("empire", "prey")[scene().party["data"]["prey"]["title"]]
    play.act(who, "Persuasion | fair | name | nobody | plain | to get a toll", "PART", "They leave half.", "NONE", text="I ask for a toll.")
    item, = cargo.loads(scene())
    assert item["data"]["worth"] == 50 * prey["worth"]


def test_a_town_buys_less_and_keeps_a_piece_for_a_year(play, monkeypatch):
    monkeypatch.setattr(mind, "toward", lambda *_: 1)  # nobody they meet comes at them
    monkeypatch.setattr(gm, "ENOUGH", 99)  # nothing is folded in this story
    who, world = disciple(play, merit=100, coin=50000)
    scene = gm.Scene(world, who["party"], who["player"])
    with world.saving():
        foe = world.thing(world.add("person", "Old Gan", region="empire", place=scene.place["id"]))
        blades = [treasures.draw(random.Random(seed), 1, "weapon", luck=0) for seed in range(3)]
        keys = [treasures.lay(world, item, foe["id"], "empire") for item in blades]
        purse.beaten(scene, foe)
        for key in keys:
            scene.hand([], world.thing(key), scene.actor)
    last, sales = 100, []
    for item in blades:
        seen = play.act(who, "He counts.", "TIME | 1 minute", kind="sell", text=item["name"])
        sales.append(seen["standing"]["merit"] - last)
        last = seen["standing"]["merit"]
    assert sales[0] > sales[1] > sales[2] > 0
    name = next(row["name"] for row in seen["standing"]["shelf"] if row["cost"]["text"] == "200 merit")
    seen = play.act(who, "Under the counter.", "TIME | 1 minute", kind="aside", text=name)
    order, = seen["money"]["orders"]
    assert order["due"] == 160 and seen["standing"]["merit"] == last - 40
    with world.saving():
        world.set("clock", purse.SEASON - 1)
    seen = play.act(who, "Rain.", "TIME | 2 minutes")
    assert seen["you"]["coin"] == 50000  # nothing is taken out of a purse in the middle of a matter
    seen = play.act(who, "Morning.", "TIME | 1 minute", kind="sleep")
    assert seen["you"]["coin"] == 50000 and seen["money"]["orders"][0]["due"] == 160
    with world.saving():
        world.set("clock", 2 * purse.SEASON - 10)
    scene_is(play, who, 1)
    had, seen = seen["you"]["coin"], play.act(who, "The bunk is hers.", "NONE", text="I wait for one minute.")
    assert seen["you"]["coin"] == had
    scene_is(play, who, 0)
    seen = play.act(who, "Somebody sits down.", "AWAY | I stand up.", "TIME | 1 minute", kind="skip", text="")
    assert seen["you"]["coin"] < had and f"Stay within {mortal.coins(seen['you']['coin'])}." in play.asked[-1]
    seen = play.act(who, "One more tally.", "TIME | 1 minute", kind="instalment", text=f"{order['id']} 40")
    assert seen["money"]["orders"][0]["due"] == 120
    seen = play.act(who, "She hands it over.", "TIME | 1 minute", kind="instalment", text=str(order["id"]))
    assert not seen["money"]["orders"] and world.thing(order["id"])["holder"] == who["player"]
    scene = gm.Scene(world, who["party"], who["player"])
    one = scene.actor
    upkeep = sum(purse.bill(one, treasures.among(scene.items(one["id"])), False)[:2])
    saved = one["data"]["coin"]
    with world.saving():
        scene.on_coin([], one["name"], "+100 GT", "work")
        world.set("clock", world.now + 2 * purse.SEASON)
        scene.keep(True)
    assert world.thing(one["id"])["data"]["saved"] == saved + 8000 - 2 * upkeep


def test_idle_coin_brings_somebody_who_remembers(play, monkeypatch):
    monkeypatch.setattr(pace, "left", LEFT)
    who, world = disciple(play, coin=50000)
    scene = gm.Scene(world, who["party"], who["player"])
    monkeypatch.setattr(hidden, "falls", lambda chance: True)
    with world.saving():
        assert not purse.drawn(scene, world.now, strangers=False)
        text, spot, more = pace._matter(scene, world.now)
        pace.begins(scene, more)
        scene.keep()
    cost = more["hand"]["cost"]
    assert 4900 <= cost <= 49000 // 3 and not purse.drawn(scene, world.now)
    seen = play.act(who, "She counts it.", "TIME | 1 minute", kind="claim", text="Pay")
    assert seen["you"]["coin"] == 50000 - cost and not seen["money"]["hand"] and seen["skip"]
    scene = gm.Scene(world, who["party"], who["player"])
    assert purse.drawn(scene, world.now + purse.SEASON)["returned"]


def test_an_inquiry_does_not_accept_work_or_pay_for_a_bed(play):
    from story import inns
    who, world = disciple(play, coin=1000)
    scene = gm.Scene(world, who["party"], who["player"])
    shift = sect.roster(scene)[0]["title"]
    seen = play.act(who, text="I ask what work is available.")
    assert shift in next(line["text"] for line in reversed(seen["lines"]) if line["kind"] == "gm")
    assert not seen["standing"]["errand"]
    board = next(r for r in nearby.Picture(scene).here if r.words == "board")
    seen = play.act(who, "Bo points to the list.", "NONE", text="I go to the duty board to see what work is posted.")
    duty = seen["standing"]["board"][0]["title"]
    assert any(duty in line["text"] for line in seen["lines"] if line["kind"] == "note")
    assert not seen["standing"]["errand"] and seen["place"]["name"] == board.place
    door = inns.lodging(scene)["name"]
    seen = play.act(who, "A light over the inn door.", "NONE", text="I walk to an inn at dusk.")
    assert seen["place"]["name"] == door and world.now % gm.DAY == 18 * gm.HOUR
    assert seen["you"]["coin"] == scene.actor["data"]["coin"]
    guest = gm.Scene(world, who["party"], who["player"])
    room = next(r for r in nearby.Picture(guest).here if r.kind == "sleep" and r.name == "Private room")
    assert nearby.Picture(guest, room.move).choose(room.move, None) == ("sleep", "Private room |  | until")


def test_a_night_at_an_inn_a_shop_and_a_roof_of_ones_own(play, monkeypatch):
    monkeypatch.setattr(gm, "ENOUGH", 99)
    monkeypatch.setattr(mind, "toward", lambda *_: 1)
    who, world = disciple(play, land="jambudvipa", coin=20000000)
    view = lambda: play.game.view(who["party"], who["player"])
    act = lambda text: play.act(who, "The door opens.", "TIME | 1 minute", kind="doorway", text=text)
    doors = view()["doors"]
    inn, shop, home = [next(row for row in doors if row["kind"] == kind) for kind in ("inns", "shops", "homes")]
    seen = act("visit | " + inn["name"])
    assert seen["place"]["name"] == inn["name"] and any(row["name"] == inn["person"] and row["here"] for row in seen["known"])
    cash = seen["you"]["coin"]
    # Lodgings include the loan of bedding. The quilt is not a purchase.
    seen = play.act(who, "Morning.", "TIME | 1 minute\nITEM | Wool quilt | the inn bedding | you", kind="sleep", text="Common floor")
    assert "Wool quilt" not in {item["name"] for item in seen["you"]["items"]}
    assert 2 <= cash - seen["you"]["coin"] <= 5
    had = gathered(seen)
    assert gathered(play.act(who, "Morning.", "TIME | 1 minute", kind="sleep", text="Quiet chamber")) > had
    seen = act("visit | " + shop["name"])
    assert seen["place"]["name"] == shop["name"]
    posted = next(row for row in seen["standing"]["shelf"] if row["cost"]["can"])
    scene = gm.Scene(world, who["party"], who["player"])
    from story import inns
    assert inns.here(scene)["secret"] not in str(seen)
    with monkeypatch.context() as empty:
        empty.setattr(standing, "board", lambda scene: [])
        # The teller read a gold and silver price as silver and copper when given initials.
        picture = nearby.Picture(scene)
        price = posted["cost"]["text"]
        assert next(row for row in picture.here if row.kind == "buy" and row.name == posted["name"]).terms.startswith(f"({price})")
        assert spoken_price(posted) in picture.page(teller=True)
        # Browsing stock and asking what one can afford use the same list as an exact price.
        for words in ("What do you have for sale?", "What is the cheapest thing I can afford?"):
            assert picture.choose(words, pick("Prices at " + shop["name"])) == ("quote", shop["name"])
    # A quotation reads the shelf directly and leaves the purse alone.
    quote = play.act(who, text=f"Prices at {shop['name']}: what is the price of {posted['name']}?")
    assert spoken_price(posted) in next(line["text"] for line in reversed(quote["lines"]) if line["kind"] == "gm")
    assert quote["you"]["coin"] == seen["you"]["coin"]
    cost = standing.shelved(scene, posted["name"])["worth"]
    before = seen["you"]["coin"]
    seen = play.act(who, "They wrap it.", "TIME | 1 minute", kind="buy", text=posted["name"])
    assert seen["you"]["coin"] == before - cost and posted["name"] in [item["name"] for item in seen["you"]["items"]]
    # The keeper can examine a treasure without taking ownership during a visit.
    shown = play.act(who, f"The keeper weighs the {posted['name']}.", f"ITEM | {posted['name']} | on the desk | here", kind="doorway", text="visit | " + shop["name"])
    assert posted["name"] in {item["name"] for item in shown["you"]["items"]}
    scene = gm.Scene(world, who["party"], who["player"])
    with world.saving():
        item = next(item for item in standing.shelf(scene) if item["worth"] >= 500)
        purse.reserve(scene, [], item, item["worth"], wait=1)
        order, = purse.view(scene)["orders"]
        assert order["unit"] == "GT" and order["scale"] == mortal.COINS["GT"]
        assert order["owed"].split() == [f'{order["due"] / order["scale"]:g}', "GT"]
        purse.instalment(scene, [], f"{order['id']} {order['scale']}")
        assert scene.actor["data"]["orders"][0]["due"] == order["due"] - order["scale"]
        assert "It comes in 15 days" in purse.instalment(scene, [], str(order["id"])) and world.thing(order["id"])["state"] == "reserved"
        scene.actor["data"]["orders"][0]["ready"] = world.now
        assert "hands it over" in purse.instalment(scene, [], str(order["id"]))
        assert world.thing(order["id"])["holder"] == who["player"]
        scene.keep()
    act("visit | " + home["name"])
    current = lambda seen: next(row for row in seen["doors"] if row["here"])
    lease = current(play.act(who, "They hand over the key.", "TIME | 1 minute", text=f"I rent {home['name']} from {home['seller']}."))
    assert "They have rented it for a season" in play.asked[-2]
    assert lease["mine"] and lease["days"] == 15
    owned = current(act("buy |"))
    assert not owned["days"] and len(owned["works"]) == 3
    work = owned["works"][0]
    seen = act("improve | " + work["name"])
    assert current(seen)["works"][0]["done"]
    assert play.act(who, "Morning.", "TIME | 1 minute", kind="sleep", text="")["you"]["coin"] == seen["you"]["coin"]
    cash = view()["you"]["coin"]
    seen = play.act(who, "YES", "Morning.", "TIME | 1 minute", text=f"I go to {inn['name']} and take a private room for the night. In the morning I go to {shop['name']}.")
    # A second destination stays in the player's hands until they choose it.
    next_move = world.thing(who["player"])["data"]["next"]
    assert next_move == f"I go to {shop['name']}." and seen["place"]["name"] == inn["name"]
    assert seen["you"]["coin"] < cash and world.now % 1440 < 10 * 60 and "a private room for" in play.asked[-2]
    seen = play.act(who, "The shop opens.", "TIME | 1 minute", text=next_move)
    assert seen["place"]["name"] == shop["name"] and "steps into " + shop["name"] in play.asked[-2]
    assert "next" not in world.thing(who["player"])["data"]
    pill, sat = next(row["name"] for row in seen["standing"]["shelf"] if row["cost"]["can"]), seen["you"]["sat"]
    cash = act("visit | " + home["name"])["you"]["coin"]
    seen = play.act(who, "The sale is done.", "TIME | 1 minute", text=f"I go to {shop['name']}, buy {pill} and then I cultivate for two hours.")
    told = play.asked[-2][play.asked[-2].rindex("> "):]
    assert told.index("steps into " + shop["name"]) < told.index("bought") and seen["you"]["sat"] == sat
    next_move = world.thing(who["player"])["data"]["next"]
    assert next_move == "I cultivate for two hours."
    seen = play.act(who, "YES", "Evening.", "TIME | 1 minute", text=next_move)
    assert "cultivated for 2 hours" in play.asked[-2] and seen["you"]["sat"] != sat
    act("visit | " + home["name"])
    with world.saving():
        world.change(who["player"], data=world.thing(who["player"])["data"] | {"coin": 5 * (cash - seen["you"]["coin"])})
    held = view()["you"]
    seen = play.act(who, "They name the price.", "TIME | 1 minute", text=f"I go to {shop['name']} and buy {pill}.")  # dear for them now, and they have not heard what it costs
    assert seen["you"]["coin"] == held["coin"] and "has not bought it yet" in play.asked[-2]
    new = play.born(land="jambudvipa")  # and somebody who still waits for the trial sells at the counter's price as well
    with world.saving():
        world.learns([new["player"]], coat := treasures.lay(world, treasures.draw(mortal.chance, 1, "wondrous"), new["player"], "jambudvipa"))
    coat, cash = world.thing(coat), world.thing(new["player"])["data"]["coin"]
    shop = next(row for row in play.game.view(new["party"], new["player"])["doors"] if row["kind"] == "shops")
    seen = play.act(new, "They weigh it.", "TIME | 1 minute", text=f"I go to {shop['name']} and Sell {coat['name']}.")
    assert treasures.price(coat) / 4 < seen["you"]["coin"] - cash < treasures.price(coat)


def test_a_written_sale_changes_hands_at_the_criers_price(play, monkeypatch):
    from story import sales
    who, world = disciple(play, land="jambudvipa", merit=50000)
    monkeypatch.setattr(mind, "toward", lambda *_: 1)
    day = comes(play, who, "sale")
    halls, bidders, lots = sales.read("jambudvipa")
    assert day["name"] in halls
    seen = play.act(who, "Lamps.", "TIME | 1 minute", kind="sale", text="")
    sale = world.thing(who["party"])["data"]["sale"]
    first = sale["lots"][0]
    assert first["opening"] == seen["great"]["asked"] and first["hidden"] not in str(seen)
    assert world.thing(first["rival"])["name"] in [row["name"] for row in bidders]
    seen = play.act(who, "Sold.", "TIME | 1 minute", kind="bid", text="50000")
    item = next(item for item in seen["you"]["items"] if item["name"] == first["name"])
    assert world.thing(item["id"])["hidden"] == first["hidden"] and seen["standing"]["merit"] <= 50000 - first["opening"]
    assert seen["great"]["number"] == 2
    sites = [key for key, row in sales.veins.every("empire").items() if row["kind"] == "hidden"]
    deal = lambda known: sales.lots(world, "empire", day["at"], 1, random.Random(1), known)
    assert not any(row["type"] == "vein" for row in deal(sites))
    route, = [row for row in deal(sites[:-1]) if row["type"] == "vein"]
    scene = gm.Scene(world, who["party"], who["player"])
    monkeypatch.setattr(wilds, "_heard", lambda scene: set(sites[:-1]))
    with world.saving():
        scene.party["region"] = "empire"
        assert sites[-1] in sales.won(scene, route)


def test_four_days_north_then_a_job_and_a_bed(play, monkeypatch):
    from story import country
    who, world = play.born(), play.game.world
    with world.saving():
        world.change(who["player"], data=world.thing(who["player"])["data"] | {"coin": 100})
        seed_country(world, 5)
    start = world.now
    near = play.act(who, "The gate is shut.", "TIME | 5 minutes", text="I go to the north gate and wait until it opens.")
    assert world.now == start + 10 and near["place"] == play.game.view(who["party"], who["player"])["place"]  # a gate is no march of a day
    with world.saving():
        world.set("clock", start)
    seen = play.act(who, "YES", "Smoke over the fields.", "TIME | 1 hour", text="I walk north for four days.")
    site = country.here(gm.Scene(world, who["party"], who["player"]))
    assert world.now == start + 4 * 1440 and site["souls"] and seen["country"]["signs"]
    assert site["title"] in play.asked[-2] and site["looks"] in play.asked[-2] and site["trouble"] in play.asked[-2]
    assert seen["country"]["sleep"] and "help" in seen["country"]["actions"]
    monkeypatch.setattr(mortal.chance, "randint", lambda a,b: b)
    paid = play.act(who, "They pay at dusk.", "COIN | you | +10 CC", kind="local", text="help")
    assert "help" not in paid["country"]["actions"] and paid["you"]["coin"] == 110
    bought = play.act(who, "A purchase.", "TIME | 1 minute", kind="local", text="buy")
    assert "buy" not in bought["country"]["actions"] and len(bought["you"]["items"]) == len(paid["you"]["items"]) + 1
    again = play.act(who, "Daybreak.", "TIME | 1 hour", kind="sleep")
    assert again["place"] == paid["place"] and world.now > start + 4 * 1440 + 240
    with world.saving():
        place = country.changes(world, "empire", *site["site"], {"burnt": True})
    assert place["id"] == seen["place"]["id"] and not country.here(gm.Scene(world, who["party"], who["player"]))["souls"]
    assert all(not world.thing(person)["place"] for person in place["data"]["residents"])


def test_the_watch_takes_a_banned_slip_but_never_puts_a_price_on_the_reader(play):
    from story import slips
    who, world = disciple(play)
    scene = gm.Scene(world, who["party"], who["player"])
    row = next(r for r in slips.every().values() if r["kind"] == "word" and r["gives"].endswith(" | empire"))
    with world.saving():
        for coin in (500, 0):
            scene.actor["data"]["coin"] = coin
            item = treasures.made(dict(kind="slip", title=row["title"], n=1))
            key = treasures.lay(world, item, who["player"], "empire")
            assert row["title"] in cargo.entry(scene)
            threat = scene.party["data"]["threat"]
            roll, now = {"text": "Caught"}, world.now
            cargo.caught(scene, roll, threat, world.thing(threat["who"]))
            cargo.seized(scene, roll)
            assert world.thing(key)["state"] == "gone" and "bounty" not in roll
            assert scene.actor["data"]["coin"] == max(0, coin - 100)
            assert world.now == now + (0 if coin else gm.DAY)
