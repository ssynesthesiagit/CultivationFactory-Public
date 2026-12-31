"""Things worth stopping for."""
import json
from story import atlas, book, gm, inns, lessons, manuals, mortal, pace, papers, purse, tongues, webs, writing
from story.world import DAY, HOUR
from tests.story_play import selected, disciple, play


def _scene(world, who):
    return gm.Scene(world, who["party"], who["player"])


def test_in_passing_only_at_dawn(play, monkeypatch):
    """A glimpse must neither give the game away nor be repeated as an offer."""
    who, world = disciple(play)
    scene = _scene(world, who)
    name, row = next((n, r) for n, r in lessons.every().items() if r["land"] == "empire" and r["when"] == "dawn")
    monkeypatch.setattr(lessons, "homes", lambda *_: {name: lessons.town(scene)})
    monkeypatch.setattr(tongues, "overheard", lambda scene: "")
    monkeypatch.setattr(papers, "find", lambda *_: "")
    monkeypatch.setattr(webs, "glimpse", lambda *_: "")
    dice = mortal.chance.randrange
    monkeypatch.setattr(mortal.chance, "randrange", lambda *args: 0 if args == (2,) else dice(*args))
    scene.party["data"]["scene"] = 0
    scene.party["data"].pop("threat", None)
    with world.saving():
        world.set("clock", 4 * HOUR)
        assert not lessons.page(scene, False, True)
        world.set("clock", 5 * HOUR)
        assert not lessons.page(scene, False, False)
        scene.keep()
    play.act(who, "The bell is still.", text="I go out for some air.")
    line = next(p for p in play.asked if row["See"] in p)
    assert "no hint" in line and name not in line and row["Closer"] not in line
    scene = _scene(world, who)
    assert name in scene.actor["data"]["noticed"] and "noticed" not in scene.party["data"]
    assert not selected(lessons, scene, "I practise my stance.", None)
    with world.saving():
        world.set("clock", 7 * DAY + 5 * HOUR)
        assert not lessons.page(scene, False, True)


def test_a_strangers_bundle_goes_home_only_once(play, monkeypatch):
    """The player's own words must reach the judge and change the place for the next visitor."""
    who, world = disciple(play)
    other, _ = disciple(play)
    name = "The Man Who Takes Delivery"
    row = lessons.every()[name]
    monkeypatch.setattr(lessons, "nearby", lambda *_: [name])
    for player in (who, other):
        scene = _scene(world, player)
        with world.saving():
            scene.actor["data"]["noticed"] = [name]
            scene.actor["data"]["glimpsed"] = world.now
            scene.keep()
    play.act(who, "LOOK 0", "He looks at you.", text="I stay and ask him about the washing.")
    assert any(row["Closer"] in p and row["Way"] in p for p in play.asked)
    before = world.now
    coin = world.thing(who["player"])["data"]["coin"]
    monkeypatch.setattr(mortal.chance, "randint", lambda a, b: a)
    failed = play.act(who, "DO 0 STR 2 13", "You stumble.", text="I shoulder the bundle.")
    assert world.now == before + 2 * HOUR and failed["you"]["coin"] == coin - 1
    assert not world.setting("changed places")
    before = world.now
    monkeypatch.setattr(mortal.chance, "randint", lambda a, b: b)
    seen = play.act(who, "DO 0 STR 3 17", "You carry the washing home.", text="I'll carry the bundle home for him.")
    assert world.now == before + 3 * HOUR
    assert any(line["kind"] == "roll" and line["data"]["dc"] == 17 and line["data"]["passed"] for line in seen["lines"])
    assert any(row["Inside"] in p and row["After"] in p for p in play.asked)
    assert row["what"] in [m["what"] for m in seen["you"]["mulls"]]
    visitor = _scene(world, other)
    assert row["After"] in lessons.page(visitor, False, False)[0]
    assert not selected(lessons, visitor, "I help.", lambda *_: "LOOK 0")


def test_a_movement_waits_for_the_body(play, monkeypatch):
    """The same move comes back once, without a book, and can be passed on intact."""
    who, world = disciple(play)
    scene = _scene(world, who)
    name, row = next((n, r) for n, r in lessons.every().items() if r["kind"] == "technique" and r["what"] == "tianxia.aspect.air")
    one = scene.actor
    one["data"]["closer"] = [name]
    one["data"]["practised"] = {"1": 5}
    monkeypatch.setattr(mortal.chance, "randint", lambda a, b: b)
    learned = []
    monkeypatch.setattr(world.bodies, "studies", lambda one, book, move: learned.append(move), raising=False)
    with world.saving():
        lessons.attend(scene, [], (name, ["DEX", "2", "13"]))
        assert not learned and not lessons.remembered(scene)
        scene.keep()
        scene = _scene(world, who)
        one = scene.actor
        one["body"]["level"] = 31
        assert row["Inside"] in lessons.remembered(scene) and not lessons.remembered(scene)
        key, = learned
        move = manuals.library.techniques()[key]
        assert move["aspect"] == row["what"] and writing.offers(one, key)["name"] == move["name"]
        one["data"]["coin"] = 100000
        writing.record(scene, [], json.dumps(dict(base=key)))
        page = writing.originals(scene)[0]["data"]["treasure"]["book"]["techniques"][0]
        assert page["base"] == move["base"] and page.get("with") == move.get("with")


def test_encounters_have_a_place_time_and_gift(play, monkeypatch):
    """A name, Way or sky absent from a land would quietly lose a whole encounter."""
    who, world = disciple(play)
    scene = _scene(world, who)
    one = scene.actor
    one["body"]["level"] = 31
    one["body"]["learned"] = dict.fromkeys({m["aspect"] for m in manuals.library.techniques().values()}, 1)
    one["body"]["open"] = list(manuals.teachable())
    one["body"]["paths"] = dict.fromkeys(manuals.dao.PATHS)
    monkeypatch.setattr(world.bodies, "studies", lambda one, book, move: manuals.library.books()[book], raising=False)
    for method in ("meets", "learn", "records", "turns"):
        monkeypatch.setattr(world.bodies, method, lambda *_: None)
    for land in mortal.LANDS:
        homes = lessons.homes(world.seed, land)
        hours = set()
        needed = {lessons.every()[name]["when"] for name in homes}
        for day in range(360):
            for hour in (5, 22):
                hours.update(lessons.times(mortal.region(land), day * DAY + hour * HOUR))
            if needed <= hours:
                break
        for name, town in homes.items():
            row = lessons.every()[name]
            assert town in atlas.towns(land) and row["when"] in hours
            one["data"]["practised"] = {}
            assert lessons.receive(scene, name, []), name


def test_sleep_in_place_or_choose_lodging(play):
    who, world = disciple(play, land="jambudvipa", coin=100)
    scene = _scene(world, who)
    words = "I curl up in the free corner on the first floor and sleep until morning to recover"
    assert next(pace.entries(scene, words)).value == " |  | until"
    assert not next(pace.entries(scene, "I sleep quietly in my room.")).terms
    for bed in ("Common floor", "Private room", "Quiet chamber"):
        assert next(pace.entries(scene, f"I sleep on the {bed.lower()} until dawn.")).terms == bed
    with world.saving():
        scene.on_go([], inns.lodging(scene)["name"])
        cash = scene.actor["data"]["coin"]
        purse.sleep(scene, [], "")
        assert scene.actor["data"]["coin"] == cash
        price = purse.beds(scene)["Common floor"]
        purse.sleep(scene, [], "Common floor")
        assert scene.actor["data"]["coin"] == cash - price


def test_two_heels_is_a_short_demonstration():
    _, truth, lesson = next(row for row in book.lessons() if row[0] == "Two Heels")
    assert "Two days" in truth
    assert "ten minutes" in lesson and "days" not in lesson
