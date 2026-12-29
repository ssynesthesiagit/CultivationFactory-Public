"""A traveller has to learn what the people around them are saying."""
from story import danger, gm, tongues
from story.world import DAY
from tests.story_play import play


def stranger(play):
    who, world = play.born(land="steppe"), play.game.world
    scene = gm.Scene(world, who["party"])
    with world.saving():
        scene.actor["data"].update(region="yamato", trained=[], coin=20000)
        scene.actor["data"]["abilities"]["INT"] = 10
        scene.keep()
    return who, world


def test_a_stranger_learns_to_speak_in_fifteen_days(play):
    who, world = stranger(play)
    scene = gm.Scene(world, who["party"])
    assert "only sounds" in scene.page(None) and "a stranger here, from Yamato" in scene.page(None)
    assert tongues.view(scene)["school"][0]["name"] == "Steppe speech"
    roll, _ = danger.rolled(scene, ["Persuasion", "fair", "", "", "", "to ask for help", 0, False])
    assert roll["dc"] == danger.EASE["fair"] + 8
    start = world.now
    take = lambda days: play.act(who, "The lesson ends.", "TIME | 1 minute", kind="tongue", text=f"lesson|Steppe speech|{days}")
    seen = take(1)
    row = next(row for row in seen["tongues"]["rows"] if row["name"] == "Steppe speech")
    assert row["step"] == "scraps · 11 days to broken" and len(row["words"]) == 12
    assert "knows scraps of it" in play.asked[-2]
    seen = take(14)
    assert world.now == start + 15 * DAY and seen["you"]["tongues"]["Steppe speech"] == 60
    assert not tongues.page(gm.Scene(world, who["party"])) and not seen["tongues"]["hire"]


def test_an_interpreter_goes_along_then_a_friend_speaks_for_you(play):
    who, world = stranger(play)
    seen = play.act(who, "The interpreter nods.", "TIME | 1 minute", kind="tongue", text="hire|Interpreter|2")
    scene = gm.Scene(world, who["party"])
    job = scene.party["data"]["interpreter"]
    hired = world.thing(job["id"])
    assert hired["hidden"] in tongues.page(scene) and hired["name"] in seen["tongues"]["hired"]
    assert seen["you"]["coin"] == 19920 and tongues.follows(scene)
    with world.saving():
        scene.on_go([], "A tea tent")
        scene.keep()
        assert world.thing(job["id"])["place"] == scene.place["id"]
        scene.passes(world.now + 2 * DAY)
        scene.keep()
        assert not tongues.follows(scene) and world.thing(job["id"])["place"] == job["home"]
    other = play.born("She arrives.", "TIME | 1 minute", land="steppe", party=who["party"])
    scene = gm.Scene(world, who["party"], who["player"])
    friend = next(one for one in scene.living if one["id"] == other["player"])
    friend["data"]["trained"].append("Yamato speech")
    assert friend["name"] + " translates for " in tongues.page(scene)
    assert tongues.harder(scene, "Persuasion", None, "") == 0


def test_only_somebody_who_follows_the_words_hears_the_secret(play):
    who, world = stranger(play)
    scene = gm.Scene(world, who["party"])
    for line in range(100):
        scene.lines[-1]["id"] = line
        if heard := tongues.overheard(scene):
            break
    rows = [row.split(" | ")[1] for row in tongues.pages()["Steppe speech"]["Overheard"]]
    assert "does not follow it" in heard and not any(what in heard for what in rows)
    scene.actor["data"]["tongues"] = {"Steppe speech": 15}
    first, second = tongues.overheard(scene), tongues.overheard(scene)
    told = [next(what for what in rows if what in heard) for heard in (first, second)]
    assert told[0] != told[1]


def test_at_home_the_storyteller_gets_the_same_page(play, monkeypatch):
    who = play.born()
    scene = gm.Scene(play.game.world, who["party"])
    assert not tongues.page(scene)
    page = scene.page(None)
    monkeypatch.setattr(tongues, "page", lambda scene: "")
    monkeypatch.setattr(tongues, "follows", lambda scene: True)
    assert scene.page(None) == page
