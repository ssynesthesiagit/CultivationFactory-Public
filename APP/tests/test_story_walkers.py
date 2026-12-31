"""The road belongs to the world, even where nobody is playing."""
from functools import cache
import json

from story import atlas, families, gm, mortal, walkers
from story.world import DAY
from tests.story_play import selected, disciple, play, unthreatened


def pair(play, monkeypatch, tmp_path):
    who, world = disciple(play, coin=300)
    scene = gm.Scene(world, who["party"])
    today = world.now // DAY
    rows = []
    for name, other, power, fate, offer in (("Na Lan", "Li Jun", "2 body", "Retired.", "carry | Letters for two copper."),
                                            ("Li Jun", "Na Lan", "0 none", "dead | Lost at sea.", "sell | A brass buckle for four copper.")):
        rows.append(f"""## {name} | Red Cap | courier, she, 31 | {power}
Way: empire, Baizha 4 > empire, Slagmouth 3 > empire, Brushwater 5 > empire, Well of Three Prices 2
Looks: A red cap.
Does: She waits by the post.
Trace: A scrap of red cloth.
Trace: A wet boot print.
Word: There is a new post.
Wants: Dry shoes.
Hides: A stolen map.
Says: "Read it."
Gives: {offer}
Gives: tell | Couriers talk freely.
Road: {{name}} meets a courier with a torn bag.
Again: She remembers your hand.
Cross: {other} | {name} wins a wager.
Year 1: The cap is blue now.
Year 3: {fate}
""")
    (tmp_path / "post.md").write_text("\n".join(rows))
    monkeypatch.setattr(walkers, "SHELF", tmp_path)
    monkeypatch.setattr(walkers, "every", cache(walkers.every.__wrapped__))
    monkeypatch.setattr(walkers, "visits", cache(lambda world, name, began, anchor: [anchor or (today, 0)]))
    with world.saving():
        unthreatened(world, who)
    return who, scene, today


def test_walker_letters(play, monkeypatch, tmp_path):
    """Words at the table cost real coin, and neither a letter nor news can outrun its carrier."""
    who, scene, day = pair(play, monkeypatch, tmp_path)
    world = scene.world
    assert not walkers.people(world) and "red cap" in walkers.page(scene)
    assert not selected(walkers, scene, "I eat rice.", None)
    assert not selected(walkers, scene, "I ask Na Lan.", lambda *_: "WALK 0 hire")
    seen = play.act(who, "WALK 0 carry | Letter: Come home | Slagmouth", "She pockets the letter.", "TIME | 1 minute",
                    text="I give Na Lan two copper to take a letter to Slagmouth.")
    assert seen["you"]["coin"] == 298 and "stolen map" not in json.dumps(seen)
    scene = gm.Scene(world, who["party"])
    assert "remembers your hand" in walkers.page(scene)
    na = walkers.people(world)["Na Lan"]
    assert na["data"]["path"] == "Body Refining" and na["data"]["level"] == 2
    letter = world.one("SELECT id FROM thing WHERE about='Come home'")["id"]
    trip = walkers.leg(world, "Na Lan", world.setting("began"), day, {})
    with world.saving():
        walkers.act(scene, [], walkers.every()["Na Lan"], trip, "Please hold the letter for two days.", "wait", "2")
        world.set("clock", trip.arrive * DAY)
        assert world.thing(letter)["holder"] == na["id"] and world.thing(na["id"])["place"] is None
        assert not world.one("SELECT 1 FROM event WHERE text LIKE '%hold the letter%'")
        world.set("clock", (trip.arrive + 2) * DAY)
        town = world.thing(na["id"])["place"]
        assert world.thing(town)["name"] == "Slagmouth" and world.thing(letter)["holder"] == town
        assert world.one("SELECT 1 FROM event WHERE place=? AND text LIKE '%hold the letter%'", town)


def test_walker_clock(play, monkeypatch, tmp_path):
    """Even a jump of years honours a single crossing, the new year and both kinds of death."""
    _, scene, day = pair(play, monkeypatch, tmp_path)
    world = scene.world
    with world.saving():
        world.set("clock", (day + 4) * DAY)
        assert walkers.page(scene) in walkers.every()["Na Lan"]["tracks"]
        assert not walkers.people(world)
        world.set("clock", (world.setting("began") + walkers.YEAR) * DAY)
        p = walkers.every()["Na Lan"]
        trip = walkers.leg(world, p["name"], world.setting("began"), world.now // DAY, {})
        assert "cap is blue" in walkers.portrait(scene, p, trip)
        world.change(walkers.meet(scene, p)["id"], state="dead")
        world.set("clock", (world.setting("began") + 3 * walkers.YEAR) * DAY)
        assert {one["state"] for one in walkers.people(world).values()} == {"dead"}
        assert len(walkers.people(world)) == 2 and not list(walkers.nearby(scene))
        assert len(world.rows("SELECT 1 FROM event WHERE text='Na Lan wins a wager.'")) == 1


def test_walker_road(play, monkeypatch, tmp_path):
    """A real stretch, a real encounter and the same arrival day as the travelling companion."""
    _, scene, day = pair(play, monkeypatch, tmp_path)
    world = scene.world
    monkeypatch.setattr(mortal.chance, "choice", lambda rows: rows[0])
    with world.saving():
        seller, stop = walkers.every()["Li Jun"], walkers.leg(world, "Li Jun", day, day, {})
        walkers.act(scene, [], seller, stop, "I buy it", "sell", "brass buckle")
        buckle = world.named("brass buckle", "item")
        assert buckle["holder"] == scene.actor["id"]
        teacher = seller | {"offers": {"teach": "a quick knot for a brass buckle"}}
        walkers.act(scene, [], teacher, stop, "Show me", "teach")
        assert not scene.actor["data"].get("knacks")
        walkers.act(scene, [], teacher, stop, "I give her my buckle", "teach", payment=buckle["name"])
        assert world.thing(buckle["id"])["holder"] == walkers.people(world)["Li Jun"]["id"]
        assert "quick knot" in scene.actor["data"]["knacks"][0]
        world.set("clock", (day + 4) * DAY)
        scene.place = world.thing(walkers.sagas._place(world, "empire, Slagmouth"))
        assert not walkers.road(scene, [], atlas.towns("empire")["Brushwater"], "")
        home = atlas.seats("empire")["Baizha"]
        assert "torn bag" in walkers.road(scene, [], home, "")
        p, trip, _ = next(walkers.nearby(scene))
        assert p["name"] == "Na Lan"
        walkers.act(scene, [], p, trip, "I go along", "along")
        assert world.now // DAY == trip.arrive and families.town(scene) == "Slagmouth"
        assert world.thing(walkers.people(world)["Na Lan"]["place"])["name"] == "Slagmouth"


def test_walker_routes(play):
    """Every written traveller can be met at every named stop and made a person at the written strength."""
    who, world = disciple(play)
    scene = gm.Scene(world, who["party"])
    began = world.setting("began")
    assert len(walkers.every()) == 68
    with world.saving():
        for name, p in walkers.every().items():
            assert p["Cross"].split(" | ")[0] in walkers.every()
            assert p["offers"].keys() <= {"carry", "guide", "sell", "mend", "fight", "tell", "hire", "teach"}
            if "teach" in p["offers"]:
                assert walkers.lesson(p)["id"]
            day = began
            for _ in range(len(p["way"]) + 1):
                trip = walkers.leg(world, name, began, day, {})
                land, title = trip.here.split(", ", 1)
                assert title in atlas.towns(land) and trip.arrive > trip.leave
                day = trip.arrive
            scene.party["region"] = land
            scene.place = world.thing(walkers.sagas._place(world, trip.here))
            person = walkers.person(world, p, scene.place["id"], land, began)
            world.change(person["id"], data=person["data"] | {"start": [began, trip.index]})
            assert any(entry["name"] == name and kind == "Here" for entry, _, kind in walkers.nearby(scene)), name
            assert walkers.meet(scene, p)["id"] == person["id"]
            assert person["data"]["level"] == p["level"]
            assert not p["level"] or person["data"]["path"].lower().startswith(p["path"])
