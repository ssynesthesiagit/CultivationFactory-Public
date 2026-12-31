from dungeons import STYLES
from story import atlas, dao, delves, fight, gm, ground, mortal, nearby, pace, roads
from tests.story_play import disciple, play

CAVE = next(iter(delves.every("desert").values()))
TITLE = CAVE["title"]


def visiting(play):
    who, world = disciple(play, land="desert", coin=500)
    with world.saving():
        world.seed = 3
        town = roads.there(world, "desert", atlas.called("desert", CAVE["town"]))
        for key in ("player", "party"):
            world.change(who[key], place=town["id"])
    return who, gm.Scene(world, who["party"], who["player"])


def test_every_cave_has_returning_paths_and_a_way_to_the_heart():
    caves = [(land, title) for land in mortal.LANDS for title in delves.every(land)]
    for land, title in caves:
        rooms, _ = delves.net(137, land, title)
        delves.net.cache_clear()
        assert rooms == delves.net(137, land, title)[0]
        seen, todo = set(), [next(iter(rooms))]
        while todo:
            seen.add(name := todo.pop())
            todo.extend(n for n, way in rooms[name]["ways"].items() if n not in seen and way[3] not in ("drop", "secret"))
        assert seen == rooms.keys()
        for n in range(1, 6):
            floor = [r for r in rooms.values() if r["floor"] == n and "Stop" in r]
            assert sum(w[3] == "drop" for r in floor for w in r["ways"].values()) == 1
            assert sum(w[3] == "secret" for r in floor for w in r["ways"].values()) == 2


def test_cave_round_leaves_signs_before_the_beast_arrives(play):
    who, scene = visiting(play)
    crawl = delves.Crawl(scene, TITLE)
    key = next(iter(crawl.rounds))
    hour = scene.world.now // 60
    here, there = crawl.position(key, hour + 1), crawl.position(key, hour)
    assert there in crawl.rooms[here]["ways"]
    with scene.world.saving():
        crawl.arrive([], here)
        scene.world.set(crawl.key, crawl.state)
        assert crawl.rounds[key]["trace"] in delves.Crawl(scene, TITLE).page()
        scene.on_rest([], "short")
        delves.elapsed(scene, hour * 60)
        found = next(one for one in scene.people() if one["data"].get("patrol") == key)
        scene.world.change(found["id"], data=found["data"] | {"lies": scene.world.now + 1440})
        assert "clear of whoever is at them" in dao.four(scene, 1, False, True)[0]
        scene.party["data"].pop("threat", None)
        for _ in crawl.rounds[key]["route"]:  # beaten, it does not go on with its round
            since = scene.world.now
            scene.on_time([], "1 hour")
            delves.elapsed(scene, since)
            assert found["id"] in [one["id"] for one in scene.people()]


def test_cave_search_and_spoils_stay_taken_for_the_next_hero(play, monkeypatch):
    who, scene = visiting(play)
    def step(choice):
        return play.act(who, "A cold wind.", kind="delve", text=choice)["delves"]
    assert step(delves.OIL)["oil"] == 360
    first = step("Enter " + TITLE)
    assert len(first["rooms"]) == 1 and first["rooms"][0]["unknown"]
    assert step(delves.LOOK)["oil"] == 300
    monkeypatch.setattr(mortal.chance, "randint", lambda a, b: 20 if (a, b) == (1, 20) else a)
    open_room = step(delves.ON)
    moved = play.act(who, "A passage.", text="I follow this opening. " + next(iter(open_room["ways"])))["delves"]
    assert moved["here"] != first["here"] and moved["oil"] < open_room["oil"]
    assert moved["ways"][delves.BACK] == first["here"]
    with monkeypatch.context() as beside:
        beside.setattr(pace, "others", lambda _: [scene.actor])
        seen = play.act(who, "She points at the wall.", text="I ask her what she sees.")
    assert seen["delves"]["here"] == moved["here"] and seen["lines"][-1]["text"] == "She points at the wall."
    assert step(next(k for k, to in moved["ways"].items() if to == first["here"]))["here"] == first["here"]
    assert "sites" in step(delves.BACK)  # by the chamber's own way back, and then out
    who, other = visiting(play)
    again = step("Enter " + TITLE)
    assert again["here"] == first["here"] and delves.LOOK not in again["ways"]
    assert not any(i["name"] == "Find from " + first["here"] for i in other.items(who["player"]))
    assert len(again["rooms"]) == 1 and moved["here"] not in again["ways"].values()  # their map is their own
    into = next(iter(open_room["ways"]))
    for beast in (True, False):
        monkeypatch.setattr(delves.Crawl, "hunted", lambda *_: beast)
        assert step(into)["here"] == moved["here"]
        now, out = other.world.now, step(delves.OUT)  # in one go, unless something hungry is on the way
        assert other.world.now > now and (out["here"] == first["here"] if beast else "sites" in out)


def test_cave_commission_pays_only_on_the_first_delivery(play, monkeypatch):
    who, scene = visiting(play)
    asker, _, _, goal, pay, _ = CAVE["jobs"][0]
    monkeypatch.setattr(mortal.chance, "randint", lambda a, b: 20 if (a, b) == (1, 20) else a)
    with scene.world.saving():
        act = lambda key: delves.act(scene, [], key)
        cash = scene.actor["data"]["coin"]
        assert act("Help " + asker)
        crawl = delves.Crawl(scene, TITLE)
        scene.party["data"]["returning"] = [scene.place["id"]]
        crawl.arrive([], next(name for name, r in crawl.rooms.items() if goal[6:] in r["goods"]))
        scene.world.set(crawl.key, crawl.state)
        answers = {delves.HOW: "Athletics FITS"}
        _, deed = delves.obstacle(scene, "I use what lies here.", lambda prompt, *_: answers.get(prompt, "YES"))
        rolls = []
        monkeypatch.setattr(delves.danger, "rolled", lambda scene, kind: rolls.append(kind) or ({"passed": True, "text": ""}, ""))
        act(deed)
        assert (rolls[0][0], rolls[0][4]) == ("Athletics", "advantage")
        scene.place = scene.began
        assert act("Report to " + asker)
        assert not act("Report to " + asker)
        assert scene.actor["data"]["coin"] == cash + int(pay.split()[0])


def test_cave_heart_changes_the_round_and_the_story_for_good(play):
    who, scene = visiting(play)
    with scene.world.saving():
        crawl = delves.Crawl(scene, TITLE)
        scene.party["data"]["returning"] = [scene.place["id"]]
        crawl.arrive([], CAVE["heart"]["The Heart"])
        scene.world.set(crawl.key, crawl.state)
        assert delves.obstacle(scene, "I wait.", lambda *_: "NONE") is None
        _, deed = delves.obstacle(scene, CAVE["ends"][0][0], lambda prompt, *_: "A" if prompt == delves.END else "NOTHING")
        delves.act(scene, [], deed)
        after = delves.Crawl(scene, TITLE)
        key = next(iter(crawl.rounds))
        assert after.position(key, 0) != crawl.position(key, 0)
        assert CAVE["ends"][0][1] in after.page()
        gift, *thing = CAVE["ends"][0][2:]  # a favour is owed, only a thing is carried
        assert thing in [[], *([item["name"]] for item in scene.items(who["player"]))] and (thing or gift in [row["about"] for row in scene.promises()])
        assert delves.obstacle(scene, CAVE["ends"][1][0], lambda *_: "NOTHING") is None


def test_going_to_bed_beside_a_cave_is_a_night_in_the_dormitory(play, monkeypatch):
    who, world = disciple(play)
    heard, mat = [], mortal.region("empire")["standing"]["disciple"]["mat"]
    monkeypatch.setattr(delves, "nearby", lambda _: list(delves.every("empire").values()))
    play.act(who, "Steam.", "TIME | 1 minute\nGO | The Weight Room")
    judge = play.game._judge

    def listen(system, question, shape):
        if system == nearby.INTENT:
            heard.append(question)
        return judge(system, question, shape)

    monkeypatch.setattr(play.game, "_judge", listen)
    seen = play.act(who, "YES", "Light.", text="I go back to my bed and lie down. In the morning I go down to the well.")
    assert seen["place"]["name"] == mat and 4 * 60 <= world.now % 1440 < 10 * 60
    assert len(heard) == 1 and "I go back to my bed and lie down" in heard[0] and "down to the well" not in heard[0]
    assert "next" not in world.thing(who["player"])["data"]
    assert next(line for line in reversed(seen["lines"]) if line["kind"] == "gm")["data"]["choices"][0] == "I go down to the well."


def test_uncharted_entrance_uses_the_town_and_keeps_the_same_floor(play):
    who, scene = visiting(play)
    entry = "Enter an uncharted dungeon"
    assert any(entry in options for options in delves.view(scene)["sites"].values())
    assert not scene.world.setting("dungeons")
    entered = play.act(who, "Steps descend.", kind="delve", text=entry)["delves"]
    plan = delves.generate(scene)
    assert plan["level"] == scene.city["level"] and STYLES[plan["style"]]["land"] == "desert"
    assert scene.world.setting("dungeons")[plan["title"]]["floor"]["rooms"] == plan["rooms"]
    assert TITLE in delves.view(scene)["sites"]
    assert entered["here"] == plan["rooms"][plan["entrance"]]["name"]
    play.act(who, "Daylight.", kind="delve", text=delves.BACK)
    again = play.act(who, "Steps descend.", kind="delve", text="Enter " + plan["title"])["delves"]
    assert entered["rooms"] == again["rooms"]


def test_uncharted_search_reveals_a_way_on_both_maps_and_a_find_only_once(play):
    who, scene = visiting(play)
    plan = delves.generate(scene, "a red kiln", seed="cinder")
    title = plan["title"]
    with scene.world.saving():
        delves.act(scene, [], delves.OIL)
        delves.act(scene, [], "Enter " + title)
        crawl = delves.Crawl(scene, title)
        room = next(r for r in plan["rooms"].values() if r["hidden"] and r["kind"] != "secret")
        crawl.arrive([], room["name"])
        scene.world.set(crawl.key, crawl.state)
        crawl = delves.Crawl(scene, title)
        crawl.ground()
        door = room["hidden"][0]
        other = plan["rooms"][room["exits"][door]]["name"]
        assert other in crawl.page() and other not in str(delves.view(scene))
        assert door not in delves.view(scene)["ways"] and door not in scene.place["data"]["ground"]["chamber"]["doors"]
        delves.act(scene, [], delves.LOOK)
        assert door in delves.view(scene)["ways"] and door in scene.place["data"]["ground"]["chamber"]["doors"]
        assert other not in str(delves.view(scene))
        stash = next(r for r in plan["rooms"].values() if r["stash"])
        crawl = delves.Crawl(scene, title)
        crawl.arrive([], stash["name"])
        scene.world.set(crawl.key, crawl.state)
        for _ in range(2):
            delves.act(scene, [], delves.LOOK)
        assert [item["name"] for item in scene.items(who["player"])].count(stash["stash"]) == 1


def test_uncharted_watch_enters_the_fight_together_on_the_chamber_ground(play):
    who, world = disciple(play)
    scene = gm.Scene(world, who["party"], who["player"])
    plan = delves.generate(scene, "kiln", seed="2")
    room = next(r for r in plan["rooms"].values() if r["kind"] == "battle" and "animal" in r["foes"][0])
    with world.saving():
        delves.act(scene, [], "Enter " + plan["title"])
        crawl = delves.Crawl(scene, plan["title"])
        crawl.arrive([], room["name"])
        world.set(crawl.key, crawl.state)
        delves.elapsed(scene, world.now)
        lead = world.thing(scene.party["data"]["threat"]["who"])
        fight.begins(scene, [[lead], scene.living], "blood")
        company = [world.thing(key) for key in scene.party["data"]["fight"]["sides"][0]]
        assert [one["data"]["beast"] for one in company] == [foe["build"] for foe in room["foes"]]
        field = ground.now(world.thing(scene.place["id"]), scene.land, world.now)["plan"]
        assert all(field[k] == v for k, v in room["plan"].items())
