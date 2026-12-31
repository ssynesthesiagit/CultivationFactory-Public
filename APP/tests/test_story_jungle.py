import pytest
from story import ages, atlas, country, crossing, gm, inns, jungle, lanes, libraries, mortal, purse, roads, sect, standing, tangles, trial, vast, veins, walkers, walking, wilds

from tests.story_play import QI, disciple, play, vow

pytestmark = pytest.mark.filterwarnings("error::pytest.PytestUnhandledThreadExceptionWarning")  # turns are played in a thread


def test_the_first_wheel_turns_at_work_after_the_flood(play, monkeypatch):
    monkeypatch.setattr(gm, "ENOUGH", 99)
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: high)
    who, world = play.born(land="jungle"), play.game.world
    data = lambda: world.thing(who["player"])["data"]
    assert data()["sect"] == "jungle" and data()["coin"] == 0 and len(sect.gates()[-1]["houses"]) == 9
    assert lanes.every("jungle").keys() == atlas.towns("jungle").keys()
    assert {key for key in mortal.LANDS if "jungle" in mortal.region(key)["crossings"]} == mortal.region("jungle")["crossings"].keys() == {"jambudvipa", "empire"}
    play.act(who, "Seli waves.", kind="climb")
    for _ in range(trial.EVENTS):
        seen = play.act(who, "Across. Supper.", text="I carry the pot above the current.")
    assert seen["you"]["trial"] == "weighing"
    seen, sheet = play.ways(who, "Way of Air | You did it.\nWay of Water | You did it."), world.bodies.of
    monkeypatch.setattr(world.bodies, "of", lambda one: (seen := sheet(one)) | ({"method": "River Stair Method", "paths": {"Chakra": seen["paths"][QI] | {"pool": "Chakra"}}} if one["data"].get("path") == "Chakra" else {}))  # the stand-in writes everybody down as a cultivator of qi
    play.act(who, "You wake.", "TIME | 1 hour", kind="vow", text=vow(seen, "Way of Air", "Chakra", "option_a"))
    assert data()["path"] == "Chakra" and data()["coin"] == 0
    assert play.game.view(who["party"], who["player"])["sits"]["progress"].startswith("Chakra")
    seen = play.act(who, "The current divides.", "TIME | 1 minute", kind="cultivate", text="2 | | | Root")
    assert data()["wheels"] == ["Root"] and data()["attained"]["Chakra"] == 2 and set(seen["sits"]["practices"]) == {"Root"}
    world.bodies.kept[seen["you"]["name"]]["level"] = 5
    assert set(play.game.view(who["party"], who["player"])["sits"]["practices"]) == {"Root"}
    play.act(who, "Luni calls you her own.", f"TIME | 1 minute\nKIN | {seen['you']['name']} | Reed Bend | adopted", text="I take the family spoon.")
    seen = play.act(who, "Heart", "Mudi stirs.", "TIME | 1 minute", text="For an hour I carry the sick calf about and nurse it.")
    assert data()["wheels"] == ["Root", "Heart"]
    scene = gm.Scene(world, who["party"])
    assert standing.breath(scene, scene.actor, chamber=True) == (5, 0, True)
    assert seen["sits"]["hour"] == 5 and not seen["sits"]["chamber"]
    with world.saving():
        veins.arrive(scene, [], veins.every("jungle")["The Mouth That Chews Poles"])
        scene.keep()
    sits = play.game.view(who["party"], who["player"])["sits"]
    assert (sits["hour"], sits["site"], sits["calm"]) == (15, 2, True)


def test_a_guest_has_one_hearth_and_a_song_home(play, monkeypatch):
    monkeypatch.setattr(gm, "ENOUGH", 99)
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: high)
    who, world = disciple(play, land="jambudvipa", coin=12000)
    data = lambda: world.thing(who["player"])["data"]
    enter = mortal.region("jambudvipa")["crossings"]["jungle"]["title"]
    seen = play.act(who, "They walk back.", "TIME | 1 minute", kind="cross", text=enter)
    assert seen["region"]["key"] == "jambudvipa" and "cord" not in data()
    play.act(who, "Luni sends Niru.", f"TIME | 1 minute\nKNOT | {seen['you']['name']} | Mother Luni | Reed Bend", text="I bring the third load of wood.")
    assert data()["cord"] == {"Reed Bend": "Mother Luni"}
    seen = play.act(who, "The rafts.", "TIME | 1 minute", "The walk.", kind="cross", text=enter)
    assert seen["place"]["name"] == "Thread Market" and len(seen["crossings"]) == 1
    friend = play.born("They make room.", "TIME | 1 minute", party=who["party"], land="jambudvipa")
    assert world.thing(friend["player"])["data"]["cord"] == data()["cord"]
    assert len(play.act(friend, "They look around.", "TIME | 1 minute")["crossings"]) == 1
    go = lambda title: play.act(who, "The bank.", "TIME | 1 minute", kind="travel", text=title + atlas.WALKS)
    assert go("High Pot")["place"]["name"] == "Thread Market"
    seen = play.act(who, "The guide shakes her head.", "TIME | 1 minute", kind="walk", text="north 1 0")
    assert seen["place"]["name"] == "Thread Market" and not seen["country"]["around"]
    monkeypatch.setattr(walkers, "road", lambda *_: "")  # somebody really walks this stretch
    for town in ("Reed Bend", "Thread Market"):
        assert go(town)["stays"]
        seen = play.act(who, "SAFE", "Dry feet.", "TIME | 1 minute", text="I follow the last line of the song.")
        assert lanes.here(gm.Scene(world, who["party"])) == town
        if town == "Reed Bend":
            assert not seen["crossings"]
            play.act(who, "Luni takes the bowl.", f"TIME | 1 minute\nKIN | {seen['you']['name']} | Reed Bend | adopted", text="I accept in front of the neighbours.")
            assert data()["kinship"] == {"Reed Bend": "adopted"}
    assert {"Reed Bend", "Thread Market"} <= data()["lanes"]["jungle"].keys()
    seen = play.act(who, "Home.", "TIME | 1 minute", "The city.", kind="cross", text=seen["crossings"][0]["title"])
    assert seen["region"]["key"] == "jambudvipa" and "cord" not in data()


def test_above_the_flood_line_a_bed_and_an_old_mark(play, monkeypatch):
    monkeypatch.setattr(gm, "ENOUGH", 99)
    monkeypatch.setattr(mortal.chance, "randint", lambda a, b: b)
    who, world = disciple(play, land="jungle", coin=40000)
    assert len(country.kinds("jungle")) == 24 and len(ages.every("jungle")) == 7
    assert all(age["last"] in vast.every("jungle") for age in ages.every("jungle").values())
    with world.saving():
        world.seed, world.country = 13, {}
        world.set("country seed", world.seed)
        world.set("districts jungle", tangles._lay(world, "jungle", world.now // gm.DAY))
        scene = gm.Scene(world, who["party"])
        site = next(one for one in country.near(world, "jungle", atlas.spot(scene), 120) if one["souls"] and ages.every("jungle")[one["ages"][0]["key"]]["last"] in vast.every("jungle"))
        x, y = site["at"]
        wilds._place(scene, "The pole crossing", "Two poles above the mud.", [x, y + .9 * atlas.FOOT / country.size("jungle")[1]], "on foot", camp=True)
        scene.on_go([], "The pole crossing")
        scene.keep()
    play.act(who, "The soil took the bed.", "TIME | 1 minute", kind="sleep")
    assert world.thing(who["player"])["data"]["worn"] == 1
    seen = play.act(who, "The roofs.", "TIME | 1 minute", kind="walk", text=walking.choice(site))
    assert seen["place"]["name"] == site["title"] and seen["country"]["sleep"]
    play.act(who, "A share at dusk.", "TIME | 1 minute", kind="local", text="help")
    assert world.thing(who["player"])["data"]["coin"] == 40000
    play.act(who, "A bed above the flood.", "TIME | 1 minute", kind="sleep")
    assert not world.thing(who["player"])["data"]["worn"]
    seen = play.act(who, "The mark.", "TIME | 1 minute", kind="local", text="search 0")
    title = ages.every("jungle")[site["ages"][0]["key"]]["last"]
    way = next(place for place in seen["vast"]["places"] if place["title"] == title)
    seen = play.act(who, "Inside.", "TIME | 1 minute", kind="vast", text=f"{title} / {way['entries'][0][0]}")
    assert seen["vast"]["title"] == title and len(seen["vast"]["rooms"]) == 1


def test_a_cold_hearth_keeps_the_last_sighting(play, monkeypatch):
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: high)
    who, world = disciple(play, land="jungle")
    scene = gm.Scene(world, who["party"])
    title = "Reed Bend"
    with world.saving():
        stop = jungle.stay(title, world.now // gm.DAY)
        assert atlas.spot(scene) == stop.ground.at
        assert not (inns.near(scene) or libraries.nearby(scene) or purse.place(scene) or standing.view(scene)["shelf"])
        jungle.seen(scene)
        scene.passes(stop.until * gm.DAY + 9 * gm.HOUR)
        assert atlas.spot(scene) != stop.ground.at
        assert stop.ground.name in atlas.camp(scene) and "Show the move" in atlas.camp(scene)
        jungle.seen(scene)
        old = jungle.stay(title, stop.until)
        scene.on_go([], roads.there(world, "jungle", atlas.cities("jungle")["Thread Market"])["name"])
        assert inns.near(scene) and libraries.nearby(scene) and purse.place(scene)
        town = crossing._towns(scene)[title]
        far = atlas.passage(atlas.away(scene, town), atlas.WALKS, region="jungle", scene=scene)[0]
        day = old.until
        while jungle.stay(title, day + far).ground == old.ground:
            day += 1
        scene.passes(day * gm.DAY + 9 * gm.HOUR)
        card = next(card for card in crossing.cities(scene) if card["title"] == title)
        assert card["at"] == old.ground.at and not card["camp"]
        assert old.ground.name in card["about"] and "ago" in card["about"]
        crossing.turn(scene, [], crossing._towns(scene)[title], "Thread Market", atlas.WALKS, "turn", "verse")
        _, told = crossing.steer(scene, [], "SAFE")
        assert "Cold hearth" in told and atlas.spot(scene) == old.ground.at and scene.party["data"]["passage"]["tracks"]
        crossing.steer(scene, [], "SAFE")
        assert lanes.here(scene) == title and "passage" not in scene.party["data"]
        assert atlas.spot(scene) == jungle.stay(title, world.now // gm.DAY).ground.at


def test_each_walking_fire_has_its_own_year_and_work(play, monkeypatch):
    for title, places in jungle.grounds().items():
        assert 4 <= len(places) <= 7 and {g.rain for g in places} == {False, True}
        first, second = jungle.year(title, 0), jungle.year(title, 1)
        assert first[-1].until == second[0].since
        assert all(1 <= stop.until - stop.since <= 60 for stop in first)
        assert all(a.ground != b.ground for a, b in zip(first, first[1:] + second[:1]))
    who, world = disciple(play, land="jungle", trial="sectless", coin=0)
    scene = gm.Scene(world, who["party"])
    with world.saving():
        start = world.now
        assert standing.view(scene)["costs"]["pill"] == {"text": "6 hours", "can": True}
        standing.swallow(scene, [])
        assert world.now - start == 6 * gm.HOUR + 10
        assert scene.actor["data"]["coin"] == 0
        marks = []
        scene.on_coin(marks, scene.actor["name"], "+1 GT", "for carrying a net")
        assert scene.actor["data"]["coin"] == 0 and any(i["name"] == "A twist of salt" for i in scene.items(who["player"]))
