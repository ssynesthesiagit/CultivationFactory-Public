import threading
import pytest
from story import afar, atlas, book, danger, dao, days, families, fight, fresh, gm, heaven, hidden, jungle, mind, models, mortal, mysteries, pace, powers, purse, roads, signs, standing, table, treasures, walking, war

from tests.story_play import GOES_ON, LEFT, begun, comes, disciple, gathered, play, scene_is, seed_country, unthreatened

pytestmark = pytest.mark.filterwarnings("error::pytest.PytestUnhandledThreadExceptionWarning")  # turns are played in a thread


def test_whoever_turns_up_has_a_life_and_acts_on_it(play, monkeypatch):
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    who = play.born("Old Shen stands by the gate.", "TIME | 5 minutes\nPERSON | Old Shen | a ferryman, sixty | wants his boat back | here")
    before = play.game.world.named("Old Shen", "person")["data"]
    assert len(before["older"]) == 6  # sixty: two years as a child, one young, two grown, and something lately
    lately = [one["data"]["older"][-1].partition(",")[0] for one in play.game.world.things("kind='person' AND json_extract(data,'$.older') IS NOT NULL")]
    assert len(set(lately)) == len(lately) > 20  # and to each of them something else
    assert [mind.aged(about) for about in ("a girl of twelve, quick", "a smith for ten years, twenty-eight", "a thief with nine fingers, around 9")] == [12, 28, 9]
    monkeypatch.setattr(mind, "like", lambda being, score=0: [[0.0] * 4, [0.0, 0.0, 0.0, 99.0], [0.0] * 4])  # stubborn, before the weak
    play.act(who, "Old Shen sits down in the boat.", "TIME | 1 minute", text="I wave to Shen.")
    assert "Old Shen has a will of their own. Without being asked they refuse" in play.asked[-2] and before["older"][-1] in play.asked[-2]
    assert dao.aspects()[before["dao"]]["shadow" if before["wrong"] else "principle"] in play.asked[-2]  # and what lies under it
    shen = play.game.world.named("Old Shen", "person")
    assert shen["data"]["being"] == before["being"]  # what happens to him he remembers, and stays who he is
    world, embed, of = play.game.world, play.game._embed, lambda: play.game.world.thing(shen["id"])["data"]
    for often, wrong, feels, moved in ((0, False, -3, False), (1, False, -2, False), (1, False, -3, True), (1, False, 3, False), (1, True, -3, False), (1, True, 3, True)):
        monkeypatch.setattr(mind, "TURNS", often)
        with world.saving():
            world.change(shen["id"], data=before | {"wrong": wrong})
            world.db.execute("INSERT OR REPLACE INTO bond VALUES(?,?,8,'raised his son')", (shen["id"], who["player"]))
            world.feels(shen["id"], who["player"], feels, "what was done about the boat")
        days.born(world, [world.thing(shen["id"])], embed)  # what somebody he loves does to him may break him, or bring him back, and mostly does not
        assert "shaken" not in of() and (of()["wrong"] is not wrong, len(of()["older"]) == 7, of()["being"] != before["being"] or wrong) == (moved, moved, moved or wrong)
    with world.saving():
        mei = world.add("person", "Mei", "a cook", region="empire", place=shen["place"])
        world.change(shen["id"], data=before | {"wrong": False})
        world.feels(shen["id"], mei, 6, "feeds him")
        world.change(mei, "Drowned", state="dead")
    days.born(world, [world.thing(shen["id"])], embed)
    assert of()["wrong"] and of()["older"][-1] == "What broke them was the death of Mei."
    with world.saving():
        world.change(shen["id"], data=before)
    world, sui = play.game.world, play.game.world.named("White-Glove Sui", "person")["id"]  # deals in odd things, and has more every morning
    counter = lambda: world.things("kind='item' AND holder=?", sui)
    first = counter()
    odd = next(one for one in first if one["data"]["treasure"]["kind"] != "map")  # a map that is sold is drawn again by the next morning
    told = " ".join(gm.Scene(world, who["party"], who["player"])._older("White-Glove Sui", None, set()))  # to somebody who has only heard the name
    assert len(first) >= 4 and all(f"{one['name']} (" in told.split("For sale at their counter")[1] for one in first)
    with world.saving():
        long_ago = [world.happened(text, place=shen["place"], region="empire", about=[shen["id"], *[who["player"]] * (day == -98)], at=day * gm.DAY) for day, text in enumerate(("His boat burned.", "He was lied to.", "The boat was mended.", "He sold the net.", "It rained."), -99)]
        world.keep_vectors([f"e{one}" for one in long_ago], [[1.0] + [0.0] * 767] * len(long_ago))
    said = lambda meaning: [row["text"] for row in mind.recalls(gm.Scene(world, who["party"], who["player"]), shen, meaning, -90 * gm.DAY)]
    assert said(None) == ["The boat was mended.", "He sold the net.", "It rained."]  # as long as nothing has been read
    assert len(called := said([1.0] + [0.0] * 767)) == 3 and "He was lied to." in called and called[-1] == "It rained."  # what they had with whoever stands there comes back first, and always the last thing
    with world.saving():
        world.add("person", "Shen Po", "A cook.", region="empire", place=world.named("White-Glove Sui", "person")["place"])
    away = lambda text: [one["name"] for one in gm.Scene(world, who["party"], who["player"]).elsewhere(text)]
    assert (away("Shen pulls the rope."), away("Shen Po pulls the rope."), away("Po pulls the rope.")) == ([], ["Shen Po"], [])  # the one who is here is meant, unless the other's full name is said, and half a name says nothing of a stranger
    with world.saving():
        world.learns([who["player"]], world.named("Shen Po", "person")["id"])
    assert away("Po pulls the rope.") == ["Shen Po"]
    you, short = play.game.view(who["party"], who["player"])["you"], treasures.noun(odd)
    assert told.split("For sale at their counter")[1].count(f", more than {you['name']} has:") == sum(treasures.price(one) > you["coin"] for one in first) > 0
    assert treasures.spoken(odd, f"I take the {short}.") and not treasures.spoken(odd, f"I have a {short} and a daughter.")
    with world.saving():
        world.change(odd["id"], holder=who["player"])
    play.act(who, "White gloves.", "NONE", text="I spend one day here.")
    assert len(counter()) == len(first) and len({one["name"] for one in [*first, *counter()]}) == len(first) + 1


def test_the_world_goes_on_by_itself_and_the_player_sees_only_what_is_talked_about(play, monkeypatch):
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    who = play.born("Old Shen and Mei wait at the gate.", "TIME | 5 minutes\nPERSON | Old Shen | a ferryman, sixty | | here\nPERSON | Mei | a cook, thirty | | here")
    world = play.game.world
    monkeypatch.setattr(mind, "like", lambda being, score=0: [[0.0] * 4] * 3)
    for way, told in ((3, True), (1, False)):  # what is refused is talked about, what is given way to is not
        monkeypatch.setattr(mind, "pick", lambda *_: way)
        before = world.one("SELECT coalesce(max(id), 0) AS id FROM event")["id"]
        with world.saving():
            world.set("clock", world.now + 9 * 1440)
        play.act(who, "Rain.", "TIME | 5 minutes")  # the game master is asked nothing more
        since = world.rows("SELECT e.* FROM event e JOIN part p ON p.event=e.id WHERE e.id>? GROUP BY e.id HAVING count(*)=2", before)
        assert len(since) == 9 * days.MEETINGS and {row["reach"] for row in since} == {"town" if told else "here"}
        news = {one["text"] for one in world.news(world.thing(who["player"]), 60)}
        assert news and any(row["text"] in news for row in since) is told
    assert not [one for one in play.game.view(who["party"], who["player"])["known"] if one["events"]]
    monkeypatch.setattr(mind, "pick", lambda *_: 0)  # everybody does the worst to everybody they hate
    monkeypatch.setattr(type(world), "bond", lambda *_: days.GRUDGE)
    with world.saving():
        world.set("clock", world.now + 9 * 1440)
    play.act(who, "Rain.", "TIME | 5 minutes")
    dead, land = {one["name"] for one in world.things("state='dead'")}, mortal.region("empire")
    assert dead and not dead & {land["host"].split(",")[0], *(kind.get("clerk") for kind in land["standing"].values())}  # nobody dies on the side whom the game needs
    shown = {sign for signs in book.signs("empire").values() for sign in signs} & {row["text"] for row in world.rows("SELECT text FROM event")}
    assert shown  # something that is secretly true has shown itself in 18 days
    monkeypatch.setattr(mind, "pick", lambda *_: 1)
    one, other = [one for one in days.people(world, land) if mind.level(one) and one["place"] and not days.needed(world, land, one)][:2]
    for won, falls in ((None, {}), (0, {other["name"]}), (1, {one["name"]}), (0, {one["name"]})):  # with qi one can defend oneself in the night, it is fought out, and nobody who is dead comes
        world.bodies.goes = {"won": won}
        with world.saving():
            world.change(other["id"], state="")
            afar.begins(world, "killing", land, one["place"], [[[one], [other]]], world.now, caught=[other["id"]])
        play.act(who, "Rain.", "TIME | 5 minutes")
        assert {each["name"] for each in (one, other) if world.thing(each["id"])["state"]} == set(falls)
    monkeypatch.setattr(days, "COMES", 1)
    left, road = {one["id"] for one in days.people(world, land)}, world.named("The Tow Road", "place")["id"]
    with world.saving():
        world.change(next(world.named(one["name"], "person") for one in land["people"] if one["at"] == "The Tow Road")["id"], state="dead")
        world.set("clock", world.now + 20 * 1440)
    play.act(who, "Rain.", "TIME | 5 minutes")
    new = [one for one in days.people(world, land) if one["id"] not in left and not {"spirit", "keeps"} & one["data"].keys()]
    assert len(new) >= 5 and all("being" in one["data"] for one in new) and {mind.level(one) > 0 for one in new} == {True, False}  # others have moved in
    assert road not in {world.town(one["place"]) for one in new}  # and nobody takes the place of a lone keeper on the road


def test_a_spirit_keeps_to_its_rules_and_the_player_sees_what_it_does(play, monkeypatch):
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    who = play.born("Old Shen stands by the gate.", "TIME | 5 minutes\nPERSON | Old Shen | a ferryman, sixty | | here")
    world = play.game.world
    world.change(who["player"], data=world.thing(who["player"])["data"] | {"trial": "refused"})
    there, spirit = world.thing(who["player"])["place"], next(one for one in world.things("kind='person'") if "spirit" in one["data"])
    assert spirit["data"]["older"] and all(f" {rule} " in spirit["hidden"] for rule in ("takes in payment", "cannot refuse", "cannot bear"))
    with world.saving():
        for one in world.things("kind='person'"):
            world.change(one["id"], place=there if one["name"] in ("Old Shen", spirit["name"]) else None)
    seen = lambda: [text for one in play.game.view(who["party"], who["player"])["known"] if one["name"] == spirit["name"] for text in one["events"]]
    play.act(who, f"Shen talks with {spirit['name']} at the well.", f"TIME | 5 minutes\nEVENT | {spirit['name']} has taken Old Shen's shadow in payment | town", text=f"I ask {spirit['name']} what it wants.")
    assert spirit["hidden"] in play.asked[-2] and len(seen()) == 1


def test_a_clerk_keeps_her_views_abroad_and_only_a_fluent_guest_reads_the_gesture(play):
    """A traveller keeps her prejudices while a local custom depends on the listener and the scene."""
    from story import tongues, views
    who, world = disciple(play)
    scene = gm.Scene(world, who["party"])
    world.seed = 143
    clerk = scene.people()[0] | {"about": "A clerk.", "data": {"level": 0}}
    view = views.voice(scene, clerk)
    assert view
    scene.party["region"] = "steppe"
    assert views.voice(scene, clerk) == view and not views.voice(scene, scene.actor)
    assert not any(views.voice(scene, clerk | {"data": {kind: True}}) for kind in ("spirit", "animal", "beast"))
    scene.party["region"] = "empire"
    assert view in scene.person(clerk, True) and view not in scene.person(clerk, False)
    scene.actor["data"].update(region="jambudvipa", tongues={tongues.COURT: 59})
    guest = clerk | {"about": "A workman with a sealclerk's brush."}
    customs = set()
    for turn in range(30):
        world.set("clock", world.now + 240)
        assert not views.manners(scene, [guest])
        custom = views.manners(scene, [clerk])
        customs.add(custom)
        if custom:
            scene.actor["data"]["tongues"][tongues.COURT] = 60
            read = views.manners(scene, [clerk])
            assert "own head" in read and "surface" in custom and "own head" not in custom
            scene.actor["data"]["tongues"][tongues.COURT] = 59
    assert "" in customs and len(customs) > 2


def test_a_matter_ends_and_only_the_player_skips_ahead(play, monkeypatch):
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    monkeypatch.setattr(pace, "left", LEFT)
    who, last = play.born(), "TIME | 3 days\nGO | The Moon | far"
    assert not play.game.world.thing(who["party"])["data"].get("scene")  # nothing breaks in on the first evening
    scene = gm.Scene(play.game.world, who["party"], who["player"])
    evening = pace.drawn(scene.world, scene.land["house"], scene.actor["name"], "Lin", "The first evening")
    with play.game.world.saving():
        pace.begins(scene, evening)
        scene.party["data"]["scene"] = 3
        scene.keep()
    behind = evening["behind"]
    play.act(who, "She names a price.", "TIME | 5 minutes")
    assert "is done in this passage, all of it and with its result" in play.asked[-2] and f"does not know: {behind} Keep it back in this passage" in play.asked[-2]
    one = play.game.world.thing(who["player"])
    day = signs.of(play.game.world, one)
    play.act(who, "Somebody pays more.", "TIME | 5 minutes")
    assert "Here the matter turns" in play.asked[-2] and f"so plainly that nobody could miss it: {behind.rstrip('.')}" in play.asked[-2]
    assert day["cast"]["turns"][day["line"]].format(name=one["name"]) not in play.asked[-2]  # no unrelated turn of the hour
    before = play.game.world.now
    seen = play.act(who, "The bunk is hers.", "SELF | I sit down.", "NONE", text="I spend five minutes finding a bunk.")
    assert "This is the end of the matter" in play.asked[-3] and seen["skip"] and play.game.world.now == before + 5
    change = signs.BECOMES.format(shape=day["becomes"]["shape"], name=one["name"])
    assert (change in play.asked[-3]) == any(day["moves"])
    seen = play.act(who, "The bell.", last, text="I let time go by until something happens.")
    assert seen["gate"] and seen["clock"] == "Day 2, early morning" and "Then the bell is struck" in play.asked[-2]
    seen = play.act(who, "The road.", "NONE", text="I spend three hours walking home.")
    assert "Finish what" in play.asked[-2] and seen["skip"]
    seen = play.act(who, "The bell again.", last, kind="skip", text="")
    assert seen["gate"] and seen["clock"] == "Day 3, early morning"
    monkeypatch.setattr(mortal.chance, "random", lambda: .3)  # the next morning, and people who have something between them
    who, world = disciple(play, hurt=5)
    with world.saving():
        world.set("clock", dawn := world.now - world.now % gm.DAY + gm.DAY + 5 * gm.HOUR)
    scene_is(play, who, 0)
    place = world.thing(who["player"])["place"]
    seen = play.act(who, "Two of them come.", "TIME | 1 minute", kind="skip", text="")
    assert world.now > dawn + gm.DAY and seen["you"]["hp"] == seen["you"]["max_hp"] and seen["place"]["id"] == place and seen["skip"]
    promised = world.now + 600
    with world.saving():
        world.add("promise", "you to Senior Sister Kuang", "sweep the terrace", holder=who["player"], region="empire", data={"due": promised})
        world.change((kuang := world.named("Senior Sister Kuang", "person")["id"]), place=None)  # she had gone to a place that has no name
    scene_is(play, who, 0)
    play.act(who, "She has come.", "TIME | 1 minute", kind="skip", text="")
    assert world.thing(kuang)["place"] == world.thing(who["player"])["place"]
    assert "the time is up for a promise. you to Senior Sister Kuang: sweep the terrace" in play.asked[-2] and world.now >= promised
    monkeypatch.setattr(hidden, "falls", lambda chance: chance == pace.ECHOES)  # the next matter asks for nobody, and comes from something that they did days ago
    monkeypatch.setattr(danger, "hard", lambda *_: 1)
    one = world.thing(who["player"])
    with world.saving():
        world.happened(f"{one['name']} sold a bell that was not theirs.", place=one["place"], region="empire", about=[one["id"]], at=world.now - 9 * gm.DAY)
    scene_is(play, who, 0)
    seen = play.act(who, "Two people haggle.", "SELF | I go home.", "TIME | 1 minute", kind="skip", text="")
    assert f"9 days ago this happened: {one['name']} sold a bell" in play.asked[-3]
    assert seen["skip"] and seen["place"]["id"] == place and not world.thing(who["party"])["data"].get("threat")
    scene_is(play, who, 3)
    seen = play.act(who, "Insight | easy | time | nobody | plain | whose bell it is", "You know that bell.", "TIME | 1 minute", text="I look at the bell from close by.")
    assert "before anybody tells them: it goes back to something" in play.asked[-2] and ("You have found out what is behind it", who["player"]) in [(line["text"], line["who"]) for line in seen["lines"]]
    play.act(who, "They stop talking.", "TIME | 1 minute")
    assert "has found that out by themselves" in play.asked[-2] and not world.thing(who["party"])["data"].get("behind")


def test_the_player_can_take_their_time_and_follow_a_loose_end(play, monkeypatch):
    monkeypatch.setattr(pace, "left", LEFT)
    monkeypatch.setattr(gm, "ENOUGH", 99)
    who, world = play.born(), play.game.world
    party = lambda: world.thing(who["party"])["data"]
    before = world.now
    for left in (3, 2, 1):
        scene_is(play, who, left)
        play.act(who, "The clerk answers.", "TIME | 1 minute", text="Whose is it?")
        assert party()["scene"] == left
    seen = play.act(who, "TURN", "The kettle boils.", "TIME | 1 minute", text="I lie down.")
    assert not party().get("behind") and seen["skip"] and world.now == before + 40 and "deeds" not in seen["you"]
    for i in range(2):
        seen = play.act(who, "The steam rises.", "NONE", text="I stir the tea for three minutes.")
        assert seen["skip"] and not party()["scene"] and world.now == before + 40 + (i + 1) * 3
    wonder = "I open the locked tin."
    secret = "It was made for the ferryman."
    play.act(who, "A locked tin.", f"WONDER | {wonder}", f"TIME | 2 minutes\nITEM | Locked tin | Brass | you\nSECRET | Locked tin | {secret}")
    scene = gm.Scene(world, who["party"], who["player"])
    scene.page(None)
    assert secret in scene.brought(wonder, None) and secret not in scene.seen()
    seen = play.act(who, "Inside is a letter.", "AWAY | I put it down.", "TIME | 2 minutes", text=wonder)
    assert not seen["skip"] and party()["behind"] == secret and secret not in play.asked[-1] and "has chosen to take this on" in play.asked[-3]
    seen = play.act(who, "Tea again.", "TIME | 1 minute", text="I put it down.")
    assert seen["skip"] and not party().get("behind")
    play.act(who, "TURN", "You follow him.", "TIME | 3 minutes", text="I follow the ferryman.")
    assert party()["scene"] in (2, 3)
    for left in reversed(range(party()["scene"])):
        seen = play.act(who, "A footstep.", "TIME | 2 minutes", text="I press on.")
        assert party()["scene"] == left
    assert seen["skip"] and "This is the end of the matter" in play.asked[-2]


def test_a_war_is_fought_all_around_the_player_and_goes_on_without_them(play, monkeypatch):
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    monkeypatch.setattr(gm, "ENOUGH", 99)  # nothing is folded in this story
    who, world = disciple(play, merit=60)
    sheets, my = world.bodies, world.thing(who["player"])["name"]
    push = lambda: play.act(who, "Blood.", "TIME | 1 minute", kind="fight", text="")
    said = lambda: [row["text"] for row in world.rows("SELECT text FROM event WHERE at>=? ORDER BY id", world.now - 1440)]

    held = comes(play, who, "war")
    this = next(one for one in war.wars("empire") if one["event"] == held["name"])
    assert held["open"] and held["about"] == this["about"] and f"{held['name']}, today" in play.asked[-2]
    before = len(sheets.fights)
    seen = play.act(who, "A dike.", "TIME | 1 minute", kind="war", text="")
    assert seen["place"]["name"] == this["place"] and world.now % 1440 // 60 == this["hour"] and seen["great"]["left"] == this["strong"]
    (_, *allies), foes = (side.replace(" and ", ", ").split(", ") for side in seen["fight"]["names"])
    assert len(allies) == len(foes) == 3 and not seen["fight"]["bout"]
    assert play.act(who, "They wait.", "TIME | 1 minute", text="I look at the water.")["fight"] == seen["fight"]  # whoever is next waits
    friend = {"party": who["party"], "player": play.born("She looks up.", "TIME | 1 minute", party=who["party"])["player"]}
    assert play.act(friend, "She spits.", "TIME | 1 minute", text="I spit in the water.")["fight"]["waits"] and play.game.view(who["party"], who["player"])["fight"] == seen["fight"]  # also while a friend does something
    for number in (2, 3):
        seen = push()
        assert seen["great"]["number"] == number and seen["great"]["left"][1] < this["strong"][1] and not any(foe in seen["fight"]["names"][1] for foe in foes)
        assert ("leads them all" in play.asked[-2]) == (number == 3) and "Further along, " in play.asked[-2]
        assert [world.named(foe, "person")["data"].get("crowd") for foe in seen["fight"]["names"][1].replace(" and ", ", ").split(", ")] == [None if number == 3 else True, True, True]  # whoever leads them fights like a person
    seen = push()
    fights = sheets.fights[before:]
    assert len(fights) == 9 and seen["standing"]["merit"] == 60 + 45 and not seen["fight"] and this["ends"][1] in said()
    others = [[one["id"] for one in map(world.named, side) if not one["state"]] for (ours, foes, *_) in fights if my not in ours for side in (ours, foes)]
    with world.saving():  # the game master has written down that some who fought further along are here
        for each in (sum(others[::2], [])[0], sum(others[1::2], [])[0]):
            world.change(each, place=seen["place"]["id"])
    assert any(why in play.asked[-2] for why in this["whys"]) and all(world.bond(world.named(ally, "person")["id"], who["player"]) > 0 for ally in allies)
    there = lambda: {one["name"] for one in world.rows("SELECT name FROM thing WHERE kind='person' AND place=?", seen["place"]["id"])}
    stood = there()
    play.act(who, "The street.", "NONE", text="I walk to Merit Hall.")
    assert stood >= set(allies) and len(stood - there()) == 8  # whoever stood or lay there is gone, once nobody looks

    comes(play, who, "war")
    sheets.goes = {"won": None, my: {"hp": 0}}
    seen = play.act(who, "A road.", "TIME | 1 minute", kind="war", text="")
    fights, again = len(sheets.fights), push()
    assert again["fight"]["names"] == seen["fight"]["names"] and again["you"]["hp"] == 1 and len(sheets.fights) == fights + 3  # nobody fell, and it goes on between the same people
    sheets.goes = {"won": 1}
    monkeypatch.setattr(fight, "wills", lambda *_: 3)  # nobody finishes off who has gone down
    with world.saving():  # so that what was fought ahead is fought again
        world.change(who["player"], data=world.thing(who["player"])["data"] | {"hurt": 1})
    seen = push()
    assert not seen["fight"] and not seen["great"].get("strong") and seen["standing"]["merit"] == 105 and "goes over them and on" in play.asked[-2]
    assert any(end in said() for one in war.wars("empire") for end in one["ends"])

    with world.saving():
        world.change(who["player"], data={key: value for key, value in world.thing(who["player"])["data"].items() if key not in ("dying", "hurt")}, place=world.named("Merit Hall", "place")["id"])
    comes(play, who, "war")
    where = play.act(who, "A wall.", "TIME | 1 minute", kind="war", text="")["place"]["name"]
    play.stage(who, ("PLACE", f"Bank above {where}", "mud"))
    seen = play.act(who, "Up the bank.", "NONE", text=f"I walk to Bank above {where}.")
    assert seen["place"]["name"].startswith("Bank above") and not seen["fight"] and not seen["great"].get("strong") and any(end in said() for one in war.wars("empire") for end in one["ends"])

    sheets.goes = {"won": 0}
    seen = play.engage(who, f"forty rogue cultivators | {my} and twenty outer disciples | blood", "They come over the bank.", "I take my twenty disciples into the fight.")
    assert seen["great"]["strong"] == [21, 40] and [len(side.replace(" and ", ", ").split(", ")) for side in seen["fight"]["names"]] == [4, 3]
    for _ in range(3):
        seen = push()
    assert not seen["fight"] and seen["standing"]["merit"] == 105 and f"At {seen['place']['name']}, forty rogue cultivators had to give way to {my} and twenty outer disciples." in said()
    play.act(who, "Elder Gu steps out.", "TIME | 1 minute\nPERSON | Elder Gu | an elder of the sect, sixty | | here")
    seen = play.act(who, "BLOWS", "Answer: me | Elder Gu, seven rogue cultivators | blood", "Seven of them turn.", "TIME | 1 minute", text="I charge at the seven on the road.")  # alone, and there are only so many of them
    assert "They are the first of Elder Gu and seven rogue cultivators" in play.asked[-2] and "is still on the way when it ends" in play.asked[-2] and seen["great"]["strong"] == [1, 8]
    assert push()["great"]["left"] == [1, 5] and "Elder Gu" not in str((last := push())["fight"]["names"]) and last["great"]["left"] == [1, 2] and not push()["fight"]  # an elder has his like to look for


def test_what_nobody_can_explain_adds_up_is_answered_once_and_ends_by_itself(play, monkeypatch):
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    monkeypatch.setattr(gm, "ENOUGH", 99)  # nothing is folded in this story
    who, world = disciple(play)
    name, seen = world.thing(who["player"])["name"], lambda: play.game.view(who["party"], who["player"])
    monkeypatch.setattr(mysteries, "BEGINS", 1)
    monkeypatch.setattr(mysteries, "AWAY", 0)
    play.act(who, "A day.", "NONE", text="I spend one day here.")
    monkeypatch.setattr(mysteries, "BEGINS", 0)
    [one], [this] = seen()["riddles"], mysteries.open_(world, "empire")
    culprit, others = world.thing(this["data"]["did"]), [world.thing(each) for each in this["data"]["who"] if each != this["data"]["did"]]
    assert (one["title"], one["here"], one["more"], one["found"], len(one["who"])) == (this["name"], True, True, [], 3) and "{" not in "".join(each["about"] + each["hidden"] for each in (this, culprit, *others)) and not any(each["say"] for each in one["who"])
    assert not any(this["hidden"] in str(each) for each in (one, culprit, *others)) and this["hidden"] not in mysteries.page(gm.Scene(world, who["party"], who["player"])) and all(days.needed(world, mortal.region("empire"), each) for each in (culprit, *others))
    luck = lambda rolled: monkeypatch.setattr(mortal.chance, "randint", lambda low, high: rolled if (low, high) == (1, 20) else low)
    luck(20)
    start, clues = world.now, this["data"]["clues"]
    now = play.act(who, "A room.", "TIME | 5 hours\nGO | Nowhere", kind="trace", text=this["name"])
    assert clues[0][1] in play.asked[-2] and clues[1][1] not in play.asked[-2] and (now["place"]["name"], world.now) == (clues[0][0], start + 120) and now["riddles"][0]["found"] == [{"place": clues[0][0], "text": clues[0][1]}]
    luck(1)  # somebody has noticed it
    now = play.act(who, "A step outside.", "TIME | 1 hour", text=f"I do it: Look into {this['name']}")
    assert clues[1][1] in play.asked[-2] and "Outside waits" in play.asked[-2] and "against 12: failure" in str(now["lines"]) and this["name"] in world.thing(who["party"])["data"]["threat"]["wants"]
    with world.saving():
        unthreatened(world, who)
    now = play.act(who, "Nobody breathes.", "TIME | 1 hour", kind="accuse", text=others[0]["name"])
    assert f"{name} is wrong" in play.asked[-2] and world.bond(others[0]["id"], who["player"]) == -5 and now["riddles"] == [] and this["name"] not in mysteries.page(gm.Scene(world, who["party"], who["player"]))
    with world.saving():
        unthreatened(world, who)
        world.set("clock", world.now + 6 * 1440)
    play.act(who, "A week.", "TIME | 1 minute")
    assert world.thing(this["id"])["state"] == "over" and world.one("SELECT 1 FROM event WHERE text=? AND reach='region'", this["data"]["end"]) and "riddle" not in world.thing(culprit["id"])["data"]
    with world.saving():
        new = world.thing(mysteries.begins(world, mortal.region("empire"), this["place"], world.now))
    assert new["name"] != this["name"]
    monkeypatch.setattr(danger, "hunts", lambda scene: None)  # whoever was accused may come back for that
    play.act(who, "Rain.", "NONE", text="I spend one day here.")  # by now the three have a will of their own
    luck(20)
    for _ in range(2):
        with world.saving():
            unthreatened(world, who)
        play.act(who, "A thing.", "TIME | 1 minute", kind="trace", text=new["name"])
    culprit, purse, had = world.thing(new["data"]["did"]), seen()["you"]["coin"], gathered(seen())
    shows = lambda: (world.thing(culprit["id"])["data"].get("level"), len(world.things("kind='item' AND holder=?", culprit["id"])))
    level, items = shows()  # they may have won something on a great day in town, as anybody may
    assert level is None  # nothing sets them apart, for the game master either
    now = play.act(who, "It goes quiet.", "TIME | 1 minute\nCOIN | you | +9 GT | for it", text=f"I do it: Accuse {culprit['name']}")
    assert f"{name} is right" in play.asked[-2] and new["hidden"] in play.asked[-2] and now["you"]["coin"] == purse + 100 * new["data"]["pays"] and gathered(now) > had
    assert shows() == (new["data"]["pays"] // mysteries.PAYS - 1, items + 1) and world.thing(new["id"])["state"] == "solved" and world.thing(culprit["id"])["hidden"] == new["hidden"] and now["riddles"] == [] and world.thing(culprit["id"])["place"] == world.named(now["place"]["name"], "place")["id"]


def test_what_the_powerful_do_is_seen_by_nobody_who_does_not_look_and_changes_who_has_the_say(play, monkeypatch):
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    monkeypatch.setattr(gm, "ENOUGH", 99)  # nothing is folded in this story
    monkeypatch.setattr(danger, "hunts", lambda scene: None)  # whoever has been crossed may come back for that
    who, world = disciple(play)
    empire, seen, scene = mortal.region("empire"), lambda: play.game.view(who["party"], who["player"]), lambda: gm.Scene(world, who["party"], who["player"])
    home, tie, said = empire["map"]["town"], lambda one: powers.ties(world, "empire").get(powers._pair(one["data"]["home"], one["data"]["town"])), lambda text: world.one("SELECT reach FROM event WHERE text=?", text)

    def begins(effect):
        """A scheme that ends like this, where the character is."""
        with monkeypatch.context() as now, world.saving():
            now.setattr(powers, "FITS", {what: ("", "friend", "foe") for what in powers.FITS})
            now.setattr(world.fresh, "take", lambda key, kind, fits: next(one for one in fresh.kinds(key)[kind].books if one["effect"] == effect))
            now.setattr(mortal.chance, "choices", lambda among, weights: [among[0]])
            return world.thing(powers.begins(world, empire, home, world.now))

    one = begins("friends")
    data, clues = one["data"], one["data"]["clues"]
    assert data["town"] == home and "{" not in str(data)[1:] + one["name"] + one["hidden"] and seen()["schemes"] == [] and said(data["signs"][0])["reach"] == "town" and data["signs"][1] not in one["about"]
    assert one["hidden"] in powers.page(scene()) and "knows nothing of it." in powers.page(scene()) and one["hidden"] not in str(seen())
    # A single shared word must not turn an ordinary question into hours of investigation.
    assert not powers.follows("I ask what work earns money.", "The lost cart", "A cart full of money has vanished.")
    assert not powers.meant(scene(), "I sit down and drink my tea") and f"Look into {one['name']}" in powers.meant(scene(), f"I ask somebody about this: {data['signs'][0]}")
    for number, (place, clue) in enumerate(clues):
        with world.saving():
            unthreatened(world, who)
        now = play.act(who, "A thing.", "TIME | 1 minute", kind="trace", text=one["name"])
        assert clue in play.asked[-2] and (one["hidden"] in play.asked[-2].split("(")[-1]) == (number == 2) and now["schemes"][0]["found"][-1] == {"place": place, "text": clue} and ("truth" in now["schemes"][0]) == (number == 2)
    warn, aid = now["schemes"][0]["sides"]
    with world.saving():
        unthreatened(world, who)
    now = play.act(who, "They listen.", "TIME | 1 minute", kind="side", text=warn)
    assert one["hidden"] in play.asked[-2] and world.thing(one["id"])["state"] == "failed" and said(data["failed"]) and not said(data["done"]) and now["schemes"] == [] and tie(one) == "foe" and now["you"]["coin"] >= 100 * powers.PAYS[data["size"]]
    assert world.one("SELECT 1 FROM bond WHERE toward=? AND score <= -5", who["player"])

    one = begins("serves")  # nobody has looked into this one
    with world.saving():
        world.change(one["id"], data=one["data"] | {"shown": 3})
        powers._ends(world, empire, world.thing(one["id"]), world.now, True)
    by = one["data"]["home"]
    assert f"answer to the {one['data']['one']} of {by}" in powers.page(scene()) and next(each for each in seen()["cities"] if each["title"] == home)["power"]["terms"].startswith(f"It answers to {by}.")
    with world.saving():
        powers._serves(world, "empire", by, home)
    assert powers._turned(world, "empire")["lords"] == {by: home}  # nobody serves whoever serves them

    one, town = begins("friends"), next(town for town, each in powers.towns("empire").items() if not each["page"])
    old, places = powers.ruler(world, "empire", town), lambda: len(world.things("kind='place'"))
    monkeypatch.setattr(powers, "goes_on", GOES_ON)
    for starts in ("begins", "inside"):
        monkeypatch.setattr(powers, starts, lambda *_: None)
    with world.saving():
        powers._turn(world, "empire", "ties", powers._pair(one["data"]["home"], home), "war")  # nobody makes friends in the middle of a war
        powers.sits(world, "empire", town)
        many, [seated] = places(), world.things("kind='person' AND name=?", old["head"])
        world.change(seated["id"], "Killed", state="dead")
        powers.goes_on(world, empire, world.now)
    new = powers.ruler(world, "empire", town)
    assert world.thing(one["id"])["state"] == "failed" and new["head"] != old["head"] and new["wants"] == old["wants"] and world.things("kind='person' AND name=?", new["head"])[0]["place"] == seated["place"] and places() == many
    with world.saving():
        world.db.execute("DELETE FROM setting WHERE key='powers empire'")  # as it is for the first who come into this land
    play.game.world.bodies.goes = {"won": 0}  # the war that there is in every land
    ended = lambda: [each for each in world.things("kind='strife'") if each["state"]]
    while not ended():  # a battle every four to eight days
        with world.saving():
            unthreatened(world, who)
        before = world.now
        play.act(who, "A week.", "NONE", text="I spend seven days watching the war.")
        assert world.now == before + 7 * gm.DAY
    strife, *_ = ended()
    winner, loser = strife["data"]["towns"]
    assert strife["state"] == "over" and strife["data"]["won"] == [3, 0] and powers._ties("empire")[powers._pair(winner, loser)] == "foe" and powers._turned(world, "empire")["lords"][loser] == winner
    assert len([one for one in play.game.world.bodies.fights if not one[3]]) >= 3 and f"{loser} answers to {winner} from now on." in " ".join(row["text"] for row in world.rows("SELECT text FROM event WHERE reach='region'"))


def test_a_promise_falls_due_and_is_broken_if_nobody_keeps_it(play, monkeypatch):
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    who = play.born("Old Shen and a man and a woman of the ferry exchange promises at the gate.", "TIME | 5 minutes\nPERSON | Old Shen | a ferryman, sixty | | here\nPERSON | a man and a woman of the ferry | wait | | here\nPROMISE | you | bring Old Shen his oar | in 3 days\nPROMISE | Old Shen to you | feed you and a friend of yours for a day | in 4 days")
    world, shen = play.game.world, play.game.world.named("Old Shen", "person")
    assert "Time left: 3 days" in gm.Scene(world, who["party"]).page(None)
    play.act(who, "Rain.", "NONE", text="I spend 3 days here.")
    assert "The time is up" not in play.asked[-2]
    play.act(who, "Shen is here.", "TIME | 5 minutes")
    assert "The time is up for a promise. you: bring Old Shen his oar" in play.asked[-2]
    play.act(who, "Rain.", "NONE", text="I spend 4 days here.")
    assert "The time is up" not in play.asked[-2]  # he came today
    assert [one["state"] for one in play.game.view(who["party"], who["player"])["promises"]] == ["broken"] * 2 and world.bond(shen["id"], who["player"]) == -3
    assert [one["about"].partition(" (")[0] for one in world.broke(world.thing(who["player"]))] == ["bring Old Shen his oar"]  # the meal that he did not give them is nothing that Heaven holds against them
    assert any("Old Shen did not keep a promise to" in row["text"] for row in world.rows("SELECT text FROM event"))


def test_a_small_house_asks_in_private_and_their_fortunes_change(play, monkeypatch):
    who, world = disciple(play)
    one = next(iter(families.every("empire").values()))
    town, title = one["town"], one["title"]
    head, other = [one[key].partition(" | ")[0] for key in ("head", "other")]
    scene = lambda: gm.Scene(world, who["party"])
    with world.saving():
        roads.there(world, "empire", atlas.cities("empire")[town])
    play.stage(who, ("GO", town))
    seen = play.act(who, "MORTAL", f"{head} shows you the workshop.", f"TIME | 5 minutes\nPERSON | {head} | a gilder | a secret | here", text="I pass for a mortal and visit the gilders.")
    assert seen["you"]["seems"] == 0 and not families.asks(scene())
    for name, level in zip((head, other), reversed(one["levels"])):
        person = world.named(name, "person")
        assert person["hidden"] and person["data"]["path"] == one["path"] and mind.level(person) == level
    with world.saving():
        senior = scene().stranger("a passing teacher", 6, 39, scene().place["id"])
    seen = play.act(who, f"PEER | {senior['name']}", f"{head} accepts your help.", f"FEELS | {head} | +2 | mended the roof", text="I mend the roof.")
    assert set(seen["you"]["peered"]) == {senior["name"]}
    assert title in families.asks(scene()) and title not in str(seen["standing"]["board"])
    seen = play.act(who, "You go together.", "TIME | 5 minutes", text=f"I accept the errand for {title}.")
    assert seen["standing"]["errand"]["mate"] == head and one["presses"] not in str(seen)
    with monkeypatch.context() as work:
        work.setattr(mortal.chance, "randint", lambda low, high: low)
        play.act(who, "DUTY", "You follow the buyer.", text="I follow the buyer to the shop.")
    seen = play.act(who, "DUTY", "You bring them back.", "You receive a finger of charged gold.", text="I open the cupboard and bring them back.")
    assert not seen["standing"]["errand"] and title in world.setting("helped") and not families.asks(scene())
    gift, = world.things("kind='item' AND name='Charged gold'")
    assert (gift["holder"], gift["about"]) == (who["player"], "a finger")
    name = world.thing(who["player"])["name"]
    assert world.one("SELECT id FROM event WHERE text=?", f"{title}. {one['presses']} “I open the cupboard and bring them back.” {name} succeeded. {title} gave {name} Charged gold (a finger).")
    with world.saving():
        families.goes_on(world, scene().land, 0, atlas.YEAR * days.SEASON)
    assert not world.one("SELECT 1 FROM event WHERE at>=? AND text LIKE ?", atlas.YEAR * days.SEASON * 1440, f"%{title}%")


def written_above(world, requests=None):
    def answer(system, words):
        if requests is not None:
            requests.append(words)
        seats = world.setting("court")["seats"]
        if one := next((one for one in seats if "life" not in one), None):
            return f"Life | PrivateLife {one['town']} {seats[one['other']]['name']}\nLook | PrivateLook\nVisit | PrivateVisit\nStreet | OnTheStreet"
        return "\n".join(["Truth | PrivateTruth", *(f"Stage | PrivateStep{i} | 1 | Odd news number {i} | Sign{i} | Trace{i} | Act{i} | 2" for i in range(5)),
                          "End | 1 | PrivateFirst | First law", "End | 2 | PrivateSecond | Second law", f"End | {','.join(map(str, range(3, len(seats) + 1)))} | PrivateLast | -"])
    heaven.write(world, answer)
    return world.setting("court")


def test_the_writer_and_the_seasons_leave_nothing_on_the_page(play, monkeypatch):
    who, world = disciple(play)
    requests = []
    assert not world.setting("court")
    heaven.write(world, lambda *_: "unfinished")
    rolled = world.setting("court")
    court = play.game.pen.submit(written_above, world, requests).result()
    assert 5 <= len(court["seats"]) == len(requests) - 1 <= 9 and court["seed"] == rolled["seed"]
    assert all(25 <= seat["level"] <= 40 and seat["way"] in dao.every() and seat["life"] in requests[-1] for seat in court["seats"])
    assert all(world.setting("truths").get(ref, "") in requests[-1] for ref in heaven.PAGES)
    monkeypatch.setattr(heaven, "ODD", 0)
    monkeypatch.setattr(heaven, "DOWN", [0] * 5)
    monkeypatch.setattr(heaven, "LOOK", 0)
    with world.saving():
        world.set("clock", world.now + 3 * days.SEASON * table.DAY)
        heaven.go_on(world, world.now // table.DAY)
        heaven.go_on(world, world.now // table.DAY)
    assert world.setting("court")["season"] == court["season"] + 3 * days.SEASON
    scene = gm.Scene(world, who["party"])
    text = str(play.game.view(who["party"], who["player"])) + scene.page(None) + scene.brought("Since Heaven stopped answering", None)
    assert "Private" not in text and world.setting("truths")[heaven.PAGE] not in text and "Trace0" not in text
    assert not world.one("SELECT 1 FROM words WHERE text LIKE '%PrivateTruth%'")
    heaven.write(world, lambda *_: pytest.fail())
    with world.saving():
        world.set(f"look {who['player']}", {"ask": "PrivateLook", "side": 1})
    play.act(who, "The wind.", "TIME | 1 minute")
    assert "PrivateLook" not in play.asked[-2]
    scene_is(play, who, 0)
    play.act(who, "Somebody asks.", "TIME | 1 minute", kind="skip", text="")
    assert "PrivateLook" in play.asked[-2]
    play.act(who, "It is settled.", "TIME | 1 minute", text="Yes, I promise.")
    assert world.setting(f"look {who['player']}")["answer"] == "Yes, I promise."


def test_an_odd_piece_of_news_can_be_followed_for_a_lifetime(play, monkeypatch):
    who, world = disciple(play)
    court = written_above(world)
    monkeypatch.setattr(gm, "ENOUGH", 99)
    monkeypatch.setattr(jungle, "guest", lambda one: False)  # whoever is set down in a land here has not come over its border
    for i in range(5):
        with world.saving():
            heaven._odd(world, court, world.now // table.DAY)
            row = world.setting("odd")[-1]
            place = powers._place(world, row["land"], row["town"])
            for key in ("player", "party"):
                world.change(who[key], place=place, region=row["land"])
        scene = gm.Scene(world, who["party"])
        assert heaven.meant(scene, "I look into this.")
        assert f"Trace{i}" not in str(play.game.view(who["party"], who["player"])) + scene.page(None)
        now = play.act(who, "One more piece.", "TIME | 1 minute", kind="trace", text=row["title"])
        card = now["schemes"][0]
        assert not card["more"] and len(card["found"]) == i + 1 and card["found"][-1]["text"] == f"Trace{i}"
        assert ("PrivateTruth" in str(now) and "PrivateTruth" in play.asked[-2]) == (i == 4)
        assert not heaven.looks(gm.Scene(world, who["party"]), [], row["title"])[1]
    now = play.act(who, "It is done.", "TIME | 1 minute", kind="side", text=card["sides"][0])
    assert world.setting("court")["weight"] == [0, heaven.WEIGHT, 0] and "sides" not in now["schemes"][0]


def test_a_visit_leaves_a_ruin_and_news_over_the_border(play, monkeypatch, tmp_path):
    who, world = disciple(play)
    court = written_above(world)
    one = court["seats"][0]
    one.update(land="empire", deed="ruin")
    day = world.now // table.DAY
    with world.saving():
        heaven._warn(world, court, one, day)
        visit = court["down"]
        town = visit["town"]
        road = atlas.cities("empire")[town]
        place = roads.there(world, "empire", road)
        for key in ("player", "party"):
            world.change(who[key], place=place["id"])
        world.set("court", court)
        world.set("next above", visit["day"])
    assert visit["day"] > day and one["sign"] in gm.Scene(world, who["party"]).page(None)
    with world.saving():
        world.set("clock", visit["day"] * table.DAY)
        heaven.go_on(world, visit["day"])
    scene = gm.Scene(world, who["party"])
    assert [fight.level(guest) for guest in scene.people()] == [one["level"]]
    monkeypatch.setattr(pace, "_when", lambda scene: (scene.world.now + 60, "An hour later"))  # the visitor is still there
    scene_is(play, who, 0)
    play.act(who, "It falls.", "TIME | 1 minute", kind="skip", text="")
    assert "OnTheStreet" in play.asked[-2] and "PrivateVisit" not in play.asked[-2]
    world.bodies.kept[scene.actor["name"]]["level"] = one["level"]
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    scene = gm.Scene(world, who["party"])
    with world.saving():
        fight.comes(scene, "you", one["name"], "blood")
        sides = scene.party["data"]["fight"]["sides"]
    play.game._books(scene, sides).result()
    assert world.bodies.kept[one["name"]]["level"] == one["level"]
    with world.saving():
        scene.on_gone([], one["name"], "killed")
        assert world.setting("court")["seats"][0]["dead"]
        assert world.setting("court")["weight"][one["side"]] == -heaven.LOSS
        world.set("clock", world.now + (heaven.STAY + 1) * table.DAY)
        heaven.go_on(world, world.now // table.DAY)
    again = table.Table(tmp_path, world.bodies)
    begun()
    scene = gm.Scene(again.world, who["party"])
    assert not scene.actor["state"] and not scene.people() and not standing.board(scene)
    assert roads.there(again.world, "empire", road)["state"] == "ruin" and not scene.people()
    other = scene.actor | {"region": "yamato", "place": again.world.named(mortal.region("yamato")["start"], "place")["id"]}
    assert town in again.world.news(other)[0]["text"]


def test_what_is_told_of_a_town_happens_there(play, monkeypatch):
    who, world = play.born(land="ocean"), play.game.world
    scene = gm.Scene(world, who["party"], who["player"])
    choose = mortal.chance.choice

    def local(rows):
        # Inspect every eligible story before the draw, then take one naming the town.
        if isinstance(rows[0], dict) and "by" in rows[0]:
            assert all(atlas.fits("ocean", row["by"], {"Net Haven"}) for row in rows)
            return next(row for row in rows if "Net Haven" in row["by"])
        if isinstance(rows[0], tuple) and rows[0][0] in ("The road", "The wild"):
            for _, text, _ in rows:
                assert atlas.fits("ocean", text, {"Sternfield"})
                assert "ditch" not in text and "crossroads" not in text
            return next((row for row in rows if "Sternfield" in row[1]), rows[0])
        if rows[0] in ("The road", "The wild"):
            assert part in rows
            return part
        return choose(rows)

    monkeypatch.setattr(mortal.chance, "choice", local)
    assert "Net Haven" in hidden.new(scene)["by"]
    for part in ("The road", "The wild"):
        text = pace.drawn(world, "ocean", "Ro", "Lin", "The road", near={"Sternfield"})["text"]
        assert atlas.fits("ocean", text, {"Sternfield"})
        if part == "The road":
            assert "Sternfield" in text


def test_the_other_world_loses_its_grain_without_a_witness(tmp_path):
    from story import country, tangles
    from story.world import DAY, World
    title, land = "Bread That Coughs", mortal.region("empire")
    draws = []
    for seed in (13, 14):
        world = World(tmp_path / str(seed))
        world.seed = seed
        with world.saving():
            world.set("clock", 0)
            tangles.go_on(world, land, 0)
            draws.append(tangles.districts(world, "empire")[title])
        if seed == 13:
            world.db.close()
    first, second = draws
    assert first["truth"] != second["truth"] and first["seats"] != second["seats"]
    with world.saving():
        world.set("clock", 15 * DAY)
        tangles.go_on(world, land, 15)
        assert country._one(world, "empire", tuple(second["seats"]["market"]))["price"]["bread"] == 3
        world.set("clock", 800 * DAY)
        tangles.go_on(world, land, 800)
    stories = tangles.districts(world, "empire")
    first, next_, last = (stories[name] for name in ("A Copper for Each Black Ring", "A Cup for the Night Watch", "Full Marks for Opening the Gaol"))
    assert first["ended"] == next_["since"] and next_["ended"] == last["since"] and last["end"] == 3
    d = stories[title]
    assert d["end"] == 3 and d["ended"] == 75 and d["people"]["Gao Rong"] is None
    site = country._one(world, "empire", tuple(d["seats"]["market"]))
    assert site["burnt"] and not site["souls"] and site["ruler"] == atlas.towns("empire")[d["foe"]]["house"]
    assert site["aftermath"] == tangles.book("empire")[title]["ends"][3][2]
    with world.saving():
        place = country.changes(world, "empire", *site["site"], {})
    assert place["data"]["country"]["burnt"] and place["data"]["site"] == site["site"]
    world.db.close()


def test_two_parties_hear_different_accounts_but_share_one_fate_for_the_district(play):
    from story import country, tangles, walking
    from story.world import DAY
    left, right, world = play.born(), play.born(), play.game.world
    title = "Bread That Coughs"
    with world.saving():
        seed_country(world, 13)
        d = tangles.districts(world, "empire")[title]
        a, b = (gm.Scene(world, who["party"], who["player"]) for who in (left, right))
        for seat in ("lock", "farm"):
            walking.visit(a, [], country._one(world, "empire", tuple(d["seats"][seat])))
        a.save([["TANGLE", "1", "0"]])
        a.keep()
        assert tangles.journal(a.actor) and not tangles.journal(b.actor)
        gao = world.named("Gao Rong", "person", near=a.place["id"])
        assert fight.level(gao) == 15 and gao["data"]["path"] == "Body Refining"
        world.set("clock", 15 * DAY + 120)
        tangles.go_on(world, a.land, 15)
        town = world.named(d["town"], "place")["id"]
        assert any(row["place"] == town and row["reach"] == "town" for row in a.news(60))
        assert not any(row["place"] == town for row in b.news(60))
        world.set("clock", 18 * DAY + 120)
        assert any(row["reach"] == "rumour" for row in b.news(60))
        for seat in ("granary", "lock"):
            walking.visit(b, [], country._one(world, "empire", tuple(d["seats"][seat])))
        world.set("clock", 40 * DAY)
        tangles.go_on(world, b.land, 40)
        assert world.thing(gao["id"])["state"] == "dead"
        b.save([["TANGLE", "0", "2"]])
        assert "end" not in tangles.districts(world, "empire")[title]
        b.save([["TANGLE", "0", "3"]])
        a.save([["TANGLE", "0", "1"]])
        ended = tangles.districts(world, "empire")[title]
        assert ended["end"] == 2 and ended["by"] == right["player"]


def test_four_who_play_at_the_same_time_in_one_place_wait_for_nobody(play, monkeypatch):
    four, stub, at_once = [disciple(play)[0] for _ in range(4)], models.ask, threading.Barrier(4, timeout=20)
    world, told = play.game.world, lambda party: [line["text"] for line in world.rows("SELECT text FROM line WHERE party=? AND kind='gm' ORDER BY id", party)]

    def ask(model, system, talk, on_text=None, tells=False, **how):
        if tells:
            at_once.wait()  # the game master is asked for all four passages before the first one is there
            return f"The bell rings for {talk[-1].rpartition('> ')[2].partition(':')[0]}."
        return "NONE" if system.startswith(gm.RECORDS.splitlines()[0]) else "They came." if system == gm.RECAP else stub(model, system, talk, on_text, **how)

    monkeypatch.setattr(models, "ask", ask)
    hall = world.thing(four[0]["party"])["place"]
    assert all(world.thing(one["party"])["place"] == hall for one in four)
    for one in four:
        play.game.play(one["party"], one["player"], "I look at the bell.")
    begun("_turn")
    assert [told(one["party"])[-1] for one in four] == [f"The bell rings for {world.thing(one['player'])['name']}." for one in four]
    assert not any("unrecorded" in world.thing(one["party"])["data"] for one in four)  # and what happened is written down for each of them

    monkeypatch.setattr(models, "ask", stub)
    party, friends = four[0]["party"], [four[0]] + [disciple(play, party=four[0]["party"])[0] for _ in range(3)]
    before, first = len(told(party)), threading.Event()
    monkeypatch.setattr(models, "ask", lambda *asked, tells=False, **how: first.wait(20) and f"Rain, {len(told(party))}." if tells else ask(*asked, **how))
    play.game.play(party, friends[0]["player"], "I look at the rain.")
    with pytest.raises(ValueError):
        play.game.play(party, friends[0]["player"], "I look at the rain.")  # nobody does two things at once
    say = [threading.Thread(target=play.game.play, args=(party, one["player"], "I look at the rain.")) for one in friends[1:]]
    for one in say:
        one.start()
    first.set()
    for one in say:
        one.join()
    begun("_turn")
    assert told(party)[before:] == [f"Rain, {before + number}." for number in range(4)]  # those who are together are told of one after the other, and nobody's words are turned away


def test_two_turns_that_write_into_one_record_keep_what_both_have_written(play):
    world, who = play.game.world, play.born()["player"]
    one, other = world.thing(who), world.thing(who)
    del one["data"]["wants" if "wants" in one["data"] else "age"]
    one["data"]["seen"], other["data"]["heard"] = ["a"], {"b": 1}
    with world.saving():
        world.change(who, data=one["data"])
        world.change(who, data=other["data"])
    kept = world.thing(who)["data"]
    assert kept == other["data"] and kept["seen"] == ["a"] and kept["heard"] == {"b": 1} and kept.keys() == one["data"].keys() | {"heard"}
