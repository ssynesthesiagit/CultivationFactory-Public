import random
import re
from types import SimpleNamespace
import pytest
from story import book, danger, days, fight, gm, great, ground, mind, mortal, pace, sales, slips, standing, table, treasures, war

from tests.story_play import LEFT, comes, disciple, gathered, play, scene_is, unthreatened

pytestmark = pytest.mark.filterwarnings("error::pytest.PytestUnhandledThreadExceptionWarning")  # turns are played in a thread


def test_blows_are_fought_by_the_game_and_what_they_leave_is_settled(play, monkeypatch):
    monkeypatch.setattr(gm, "ENOUGH", 99)  # nothing is folded in this story
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    who, world = disciple(play, coin=500)
    sheets = play.game.world.bodies
    from unittest.mock import Mock
    sheets.table = Mock(token_urls=Mock(return_value={}))
    del play.game._token
    judge = play.game._judge
    monkeypatch.setattr(play.game, "_judge", lambda q, *args: "Tall, in grey." if q == table.pictures.LOOKS else judge(q, *args))
    table.Image.new("RGB", (128, 192)).save(card := table.io.BytesIO(), "PNG")
    monkeypatch.setattr(table.pictures, "paint_scene", lambda words, people, done, **size: done(card.getvalue()))
    play.stage(who, ("PERSON", "Kuang Ren", "a tall disciple, twenty-two", "", "here"))
    blows = ("Kuang Ren | you | blood", "Kuang Ren swings at you.")
    my, yard = world.thing(who["player"])["name"], "Disciples' Terrace"
    play.stage(who, ("FIGHT", "Kuang Ren", "you", "blood"), ("LIGHT", "pitch dark"))
    seen = play.game.view(who["party"], who["player"])
    assert "FIGHT | who" not in play.asked[-1] and (seen["fight"]["sides"][0], seen["fight"]["mine"], seen["fight"]["match"]) == ("Kuang Ren, level 2", 1, None)
    seen = play.act(who, kind="fight", text="board")  # the player fights it themselves, and nothing is told before it is over
    assert sheets.fights == [(["Kuang Ren"], [my], yard, by_hand) for by_hand in (False, True)] and (seen["fight"]["match"], sheets.how["light"]) == ("MATCH-2", "pitch dark")
    sheets.deleted = ("MATCH-2",)  # taken out of the saved fights before its end, it can begin again
    assert play.game.view(who["party"], who["player"])["fight"]["match"] is None
    sheets.deleted = ()
    play.game.pen.submit(lambda: None).result()
    assert all({call.args[0] for call in save.call_args_list} == {my, "Kuang Ren"} for save in (sheets.table.save_token, sheets.table.save_picture))
    day, night = (ground.now(world.named(yard, "place"), mortal.region("empire"), hour * 60)["plan"] for hour in (12, 23))  # the place keeps its ground
    assert (day["place"], day["time"], day["lights"], night["place"], night["time"], night["lights"]) == ("meadow", "day", "few", "meadow", "night", "many")
    ren, pill = world.named("Kuang Ren", "person"), {"kind": "consumable", "item_name": "Nine-Breath Recovery Pill"}
    with world.saving():
        mine, more, his = (treasures.lay(world, treasures.made(pill, uses), holder, "empire") for uses, holder in ((1, who["player"]), (3, who["player"]), (2, ren["id"])))
        for one in (mine, more, his):
            world.learns([who["player"]], one)
    sheets.goes = {"won": 1, my: {"hp": 3, "left": {"Qi": 1}, "dice": 0, "pieces": {"nine_breath_recovery_pill": 2}}, "Kuang Ren": {"pieces": {"nine_breath_recovery_pill": 1}}, "story": "ROUND 1\nKuang Ren:\n  Iron Palm.\n  Nine-Breath Recovery Pill."}
    before = gathered(seen)
    seen = play.act(who, "He falls. The pill burns away before you can take another.", kind="fight", text="")
    me = world.thing(who["player"])["data"]
    assert [world.thing(one)["data"]["uses"] for one in (mine, more, his)] == [0, 2, 1] and "Nine-Breath Recovery Pill: " in play.tellings[-1]  # both used what they carried, and the game master is told what it does
    assert (world.thing(more)["holder"], world.thing(his)["holder"]) == (who["player"], ren["id"])  # what is left stays where it was
    assert "Iron Palm." in play.tellings[-1] and not seen["fight"] and len(sheets.fights) == 2
    assert (me["hurt"], me["spent"]["Qi"], me["dice"]) == (sheets.of(world.thing(who["player"]))["hp"] - 3, 1, 1) and world.bond(ren["id"], who["player"]) == -2
    seen = play.act(who, "He limps away.", text="I let him go.")
    assert world.bond(ren["id"], who["player"]) == 1 and gathered(seen) == before + (50 + 25) * 2
    assert [(one["what"], one["die"]) for one in seen["sits"]["mulls"]] == [(f"beat Kuang Ren at {yard}", "1d6")]  # he stood a level above
    assert not play.engage(who, *blows)["fight"]  # nobody who was beaten today comes back for more
    play.stage(who, ("PERSON", "Lu Shan", "an outer disciple, twenty", "", "here"))
    seen = play.engage(who, "Lu Shan | Kuang Ren | blood", "Lu Shan goes for him instead.", "I watch the two fight.")
    assert seen["fight"]["names"][1] == "Kuang Ren" and world.thing(who["party"])["data"]["fight"]["hurt"] == {str(ren["id"]): 1}  # somebody else can still have him today, as hurt as he is

    def later():
        with world.saving():
            world.set("clock", world.now + 2 * 1440)

    robs = 3
    monkeypatch.setattr(mind, "does", lambda *_: robs)
    later()
    sheets.goes = {"won": 1}
    seen = play.engage(who, "three outer disciples | Kuang Ren and Lu Shan | blood", "Three of them have Kuang Ren and Lu Shan against the wall.", "I watch the disciples fight.")
    assert seen["fight"]["mine"] is None and seen["fight"]["joins"] and seen["fight"]["names"][1] == "Kuang Ren and Lu Shan"
    three = seen["fight"]["sides"][0].split(", ")[::2]
    assert all(world.named(name, "person")["data"].get("crowd") for name in three) and "crowd" not in world.named("Kuang Ren", "person")["data"]
    seen = play.act(who, "YES", "The three go down.", text="I stand back and watch.")  # it has been fought while the story was read
    assert sheets.fights[-1] == (three, ["Kuang Ren", "Lu Shan"], yard, False) and not seen["fight"] and seen["you"]["hp"] == 3
    assert "takes no part in it" in play.tellings[-1] and all(world.named(name, "person")["data"]["fought"] for name in three)
    later()
    sheets.goes = {"won": 1, my: {"hp": 0}, "Kuang Ren": {"hp": 0}}  # a warhorse has finished it alone
    with monkeypatch.context() as luck:
        luck.setattr(mortal.chance, "randint", lambda low, high: high)
        seen = play.engage(who, "Lu Shan | Kuang Ren | ambush", "Lu Shan smiles at him.", "I watch the fight.")
        assert "Kuang Ren has noticed nothing" in seen["fight"]["sprung"]
        luck.setattr(mortal.chance, "randint", lambda low, high: low)
        assert "Kuang Ren noticed it in time" in danger.fight.sprung([world.named("Lu Shan", "person")], [ren], [])["sprung"]
    seen = play.act(who, kind="fight", text="1")  # the player steps in, beside Kuang Ren
    assert seen["fight"]["mine"] == 1
    seen = play.act(who, "She is down.", kind="fight", text="")
    assert sheets.fights[-1] == (["Lu Shan"], [my, "Kuang Ren"], yard, False) and sheets.how["caught"] == [ren["id"]] and "It is an ambush" in play.tellings[-1] and world.thing(who["party"])["data"]["mercy"] == [world.named("Lu Shan", "person")["id"]]
    assert f"{my} had gone down as well. What fought at their side" in play.tellings[-1] and seen["you"]["hp"] == 1
    play.act(who, "She lets go of it.", text="I take the sword out of her hand.")
    later()
    seen = play.act(who, "BLOWS", "Answer: The man with the torn sleeve | Lu Shan | blood", "YES", "The two circle each other.", text="A man with a torn sleeve goes at Lu Shan and I look on.")  # the player's own words have two others fight
    torn = seen["fight"]["names"][0]
    assert seen["fight"]["mine"] is None and seen["fight"]["names"][1] == "Lu Shan" and "sleeve" not in torn and f"{torn}: " in play.tellings[-1]  # who has no name gets one, and the game master hears it
    play.act(who, "Lu Shan falls.", kind="fight", text="")
    play.act(who, "The lane is quiet.", text="I wait.")
    assert "can hardly stand" in play.tellings[-1]  # whoever was beaten in earnest is not up and about at once
    later()
    with world.saving():
        world.change(ren["id"], place=world.named("Merit Hall", "place")["id"])
    with monkeypatch.context() as now:
        now.setattr(danger, "asked", lambda *_, **__: pytest.fail("A roll stood in for the fight"))
        play.act(who, "BLOWS", "Answer: me | Kuang Ren | blood", "He sees you coming.", text="I look for Kuang Ren in the hall and stab him.")
    with world.saving():
        world.change(ren["id"], place=None)
    play.act(who, "Tan Yuzhong looks on. Kuang Ren leans on the gate.", "PERSON | Tan Yuzhong | seventeen, thin | | here\nPERSON | Kuang Ren | | | here")
    assert world.thing(ren["id"])["place"] is None  # prose cannot move an existing fighter
    with world.saving():
        world.change(ren["id"], place=world.named(yard, "place")["id"])
    seen = play.act(who, "BLOWS", "Answer: me | Tan Yuzhong | bout", "Tan Yuzhong ducks in his new grey robe.", text="I hit Tan Yuzhong.")
    assert not seen["fight"] and not mind.level(world.named("Tan Yuzhong"))  # a new robe cannot promote a mortal
    seen = play.act(who, "BLOWS", "Answer: me | Kuang Ren | blood", "Kuang Ren turns.", "TIME | 1 minute\nGO | The dark stair", text="I go at Kuang Ren.")  # the player strikes first
    assert world.thing(ren["id"])["place"] == seen["place"]["id"] == world.named(yard, "place")["id"]
    assert "It comes to blows between" in play.tellings[-1] and "FIGHT | who" not in play.asked[-1] and "LIGHT | none" not in play.asked[-1] and seen["fight"]["sides"][1] == "Kuang Ren, level 2"
    sheets.goes, robs = {"won": 1, "Kuang Ren": {"hp": 0}}, 2
    seen = play.act(who, "Dark.", kind="fight", text="")
    assert sheets.fights[-1] == ([my], ["Kuang Ren"], yard, False) and "Kuang Ren had gone down as well" in play.tellings[-1] and "is gone with it" in play.tellings[-1]
    me = world.thing(who["player"])["data"]
    assert me["coin"] == 0 and me["dying"] == {"good": 0, "bad": 0}

    play.stage(who, ("GO", "The dark stair"))
    friend, _ = disciple(play, party=who["party"])  # two players: whoever steps in is in it like the one who began, whatever comes of it
    both, name = (who, friend), world.thing(friend["player"])["name"]
    with world.saving():
        world.change(who["player"], data={key: value for key, value in world.thing(who["player"])["data"].items() if key not in ("hurt", "dying")})
    play.join(who, friend)  # the friend went to the dormitory
    for won in (1, 0):
        later()
        play.engage(who, "Lu Shan | you | blood", "She is back.")
        assert not world.thing(who["party"])["data"].get("mercy")  # after two days the defeated have got up
        with pytest.raises(ValueError, match="comes first"):
            play.act(friend, text="I look at the sky.")
        seen = play.game.view(friend["party"], friend["player"])
        assert (seen["fight"]["mine"], seen["fight"]["friend"]) == (None, 1) and seen["fight"]["joins"]
        sheets.goes, before = {"won": won, my: {"hp": 4 * won}, name: {"hp": 3 * won}}, [gathered(play.game.view(one["party"], one["player"])) for one in both]
        seen = play.act(friend, kind="fight", text="1")
        assert (seen["fight"]["mine"], seen["fight"]["beside"]) == (1, my)
        play.act(friend, "It is over.", kind="fight", text="")
        assert sheets.fights[-1] == (["Lu Shan"], [name, my], world.thing(world.thing(who["party"])["place"])["name"], False)
        left = [play.game.view(one["party"], one["player"]) for one in both]
        assert [one["you"]["hp"] for one in left] == [4 * won, 3 * won] and ["dying" in one["you"] for one in left] == [not won] * 2
        assert [gathered(now) > had for now, had in zip(left, before)] == [bool(won)] * 2
        if won:
            assert world.thing(who["party"])["data"]["mercy"] == [world.named("Lu Shan", "person")["id"]]

def test_what_a_fight_uses_up_is_gone_until_the_rest_that_brings_it_back(play, monkeypatch):
    monkeypatch.setattr(gm, "ENOUGH", 99)
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    who, world = disciple(play, coin=500)
    sheets, my = play.game.world.bodies, world.thing(who["player"])["name"]
    hour, night, week = "resource:uses.gate", "resource:uses.war_god", "resource:uses.last_word"
    has_used = {hour: [0, "short rest", "Gate"], night: [0, "long rest", "War-God"], week: [0, "week", "Last Word"]}
    left = lambda name: {pool: use[0] for pool, use in mortal.uses(world.named(name, "person") if name != my else world.thing(who["player"]), world.now).items()}

    def fights(name):
        play.stage(who, ("PERSON", name, "a tall disciple, twenty-two", "", "here"))
        play.engage(who, f"{name} | you | blood", f"{name} swings at you.")
        return play.act(who, "It is over.", kind="fight", text="")

    sheets.goes = {"won": 1, my: {"hp": 5, "uses": has_used}, "Kuang Ren": {"uses": has_used}}
    seen = fights("Kuang Ren")
    assert seen["arts"]["used"] == ["Gate (back after a short rest)", "War-God (back after a long rest)", "Last Word (back after a week)"] and "They have used these up" in play.asked[-1] + play.tellings[-1]
    sheets.goes = {"won": 1, my: {"hp": 5, "uses": has_used}}
    fights("Lu Shan")  # and the next fight begins without them
    assert sheets.how["uses"] == {who["player"]: {hour: 0, night: 0, week: 0}} and left("Kuang Ren") == {hour: 0, night: 0, week: 0} and left("Lu Shan") == {}
    with world.saving():
        world.set("clock", world.now + 90)
    assert left("Kuang Ren") == {night: 0, week: 0} and left(my) == {hour: 0, night: 0, week: 0}  # others rest while time goes by, a player when they say so
    me = world.thing(who["player"])
    mortal.rest(me | {"body": sheets.of(me)}, False)
    assert set(mortal.uses(me, world.now)) == {night, week}
    play.act(who, "Morning.", kind="sleep")
    assert left(my) == {week: 0}
    with world.saving():
        world.set("clock", world.now + 7 * 1440)
    assert left(my) == left("Kuang Ren") == {}


def test_whoever_stands_by_may_come_in_and_whoever_hates_their_own_side_turns(play, monkeypatch):
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    who, world = disciple(play)
    friend, _ = disciple(play, party=who["party"])
    sheets, my, names = play.game.world.bodies, world.thing(who["player"])["name"], ("Kuang Ren", "Lu Shan", "Tan Bo")
    play.stage(who, *(("PERSON", name, "a tall disciple, twenty-two", "", "here") for name in names))
    play.act(who, "Kuang Ren, Lu Shan and Tan Bo wait by the gate.", "NONE", text="I walk on.")
    ren, lu, tan = (world.named(name, "person")["id"] for name in names)
    with world.saving():
        world.add("person", "Kiln-Sister Hong", "a senior", place=world.thing(ren)["place"], region="empire", data={"level": 8})
    scene = gm.Scene(world, who["party"], who["player"])
    questions = []
    for words in ("I slip past.", "I slip past Kiln-Sister Hong."):
        danger.asked(scene, words, lambda _, question, shape: questions.append(question.split("Before:")[0]) or "NO")
    assert "Kiln-Sister Hong" not in questions[0] and "Tan Bo" in questions[0] and "Kiln-Sister Hong" in questions[1]
    with world.saving():
        world.feels(lu, ren, -4, "he sold her brother")
        world.feels(tan, who["player"], 4, "they carried him home")
        world.feels(tan, ren, -5, "he burned the boat")
    sheets.goes = {"won": 1, "Lu Shan": {"on": 1}, "Tan Bo": {"on": 1}}
    seen = play.engage(who, "Kuang Ren, Lu Shan | you | blood", "Two of them draw.")
    play.act(who, "He goes down.", kind="fight", text="")
    assert seen["fight"]["aside"].startswith("Tan Bo") and sheets.how["aside"][0] == tan and sheets.how["turns"] == {str(lu): [1, ren], str(tan): [1, who["player"]]}
    assert all(detail in play.tellings[-1] for detail in ("Lu Shan began on the side of Kuang Ren and then turned on them", "he sold her brother", f"Tan Bo only stood by at first, and then came into it to help {my}"))
    assert world.thing(who["party"])["data"]["mercy"] == [ren]  # it is settled as they stood at the end
    before = world.bond(ren, who["player"])
    other = world.bond(ren, friend["player"])
    play.act(friend, "He gets up.", text="I turn away.")
    assert world.bond(ren, who["player"]) == before + 3 and world.bond(ren, friend["player"]) == other


@pytest.mark.parametrize("strike", ["I tap Kuang Ren on the wrist for first touch.", "I use White Crane against Kuang Ren."])
def test_only_the_blow_begins_the_bout(play, monkeypatch, strike):
    who, world = disciple(play)
    scene = play.stage(who, ("PERSON", "Kuang Ren", "a tall disciple, twenty-two", "", "here"))
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: low)
    before = world.now, mortal.hp(scene.actor)
    words = "I challenge Kuang Ren to another bout. First touch?"
    assert not fight.strikes(scene, words, lambda *_: "NO")
    assert not danger.asked(scene, words, lambda *_: "NO")
    assert "bout" not in danger.COSTS and "time" not in danger.COSTS
    ren = world.named("Kuang Ren", "person")["id"]
    bond = world.bond(ren, who["player"])
    for skill, die, change in (("Insight", 1, 0), ("Persuasion", 1, -1), ("Persuasion", 20, 1)):
        with monkeypatch.context() as luck:
            luck.setattr(mortal.chance, "randint", lambda low, high: die)
            roll, blows = danger.rolled(scene, [skill, "hard", "miss", "Kuang Ren", "plain", "whether he agrees", 0, False], does=words)
        assert not blows and roll["passed"] == (die == 20) and world.bond(ren, who["player"]) == bond
        danger.booked(scene, roll)
        bond += change
        assert world.bond(ren, who["player"]) == bond
    assert before == (world.now, mortal.hp(scene.actor)) and "fight" not in scene.party["data"]
    answers = iter(["BLOWS", "Answer: me | Kuang Ren | bout"])
    assert fight.strikes(scene, strike, lambda *_: next(answers))
    assert scene.party["data"]["fight"]["bout"]


def test_whoever_would_use_force_has_their_way_or_strikes_and_hate_comes_back(play, monkeypatch):
    for of, name, value in ((gm, "ENOUGH", 99), (pace, "left", LEFT), (danger, "HUNTS", 0), (danger, "AVENGES", 1), (pace, "days", SimpleNamespace(**vars(days) | {"people": lambda *_: []})), (mind, "does", lambda *_: 0), (mind, "toward", lambda *_: 0),  # strangers come, and all of them take what they want
                            (table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))):
        monkeypatch.setattr(of, name, value)
    luck = lambda good: monkeypatch.setattr(mortal.chance, "randint", lambda low, high: high if good else low)
    who, world = play.born(), play.game.world
    threat = lambda: world.thing(who["party"])["data"].get("threat")

    def settled(*told, **does):
        """Settle the matter, then ask for the next encounter on the road."""
        scene_is(play, who, 1)
        play.act(who, *told, "It is settled.", **does)
        answer = play.tellings[-1]
        assert not threat()
        seen = play.act(who, "Somebody comes.", kind="skip", text="")
        if danger.HUNTS:
            assert threat() and "Nobody strikes yet" in play.tellings[-1]
        else:
            assert not threat()  # passing strangers no longer force an encounter
            with world.saving():
                scene = gm.Scene(world, who["party"], who["player"])
                pace.begins(scene, {"threat": {"new": [[scene.strangers()[0].rpartition(", ")[0], level]], "wants": "the toll"}})
                scene.keep()
        return seen, answer

    with world.saving():
        world.change(who["player"], data=world.thing(who["player"])["data"] | {"trial": "refused"})
    monkeypatch.setattr(gm.Scene, "out", property(lambda self: True))
    level = 0
    settled()
    first = threat()["who"]
    seen, told = settled("NO", text="I give them what they want.")
    assert "At stake" not in told and threat()["who"] != first
    luck(False)
    before, foe = seen["you"]["hp"], world.thing(threat()["who"])["name"]
    seen = play.act(who, "They are faster.", kind="sleep", text="")  # whatever else they do with a button turns away from it
    assert f"I turn away from {foe}" in play.tellings[-1] and f"{foe} goes for" in play.tellings[-1] and seen["you"]["hp"] == before - 1 and not threat()  # a mortal's fists, and it is over with them
    seen = play.act(who, "They shake their head.", text="I ask them for one bout.")
    assert "At stake" not in play.tellings[-1].rpartition("NOW\n")[2] and seen["you"]["hp"] == before - 1
    settled()
    luck(True)
    foe, before = world.thing(threat()["who"])["name"], world.now
    play.act(who, "You wake.", kind="sleep", text="")
    assert f"{foe} does not get hold of" in (now := play.tellings[-1].rpartition("NOW\n")[2]) and "slept" in now and world.now >= before + 6 * gm.HOUR  # and whoever gets away does what they wanted
    settled()
    foe, told = world.thing(threat()["who"])["name"], settled("Athletics | fair | wound | nobody | plain | the far end of the lane", text="I run.")[1]
    assert f"{foe} does not get hold of" in told.rpartition("(Athletics ")[2] and "damage" not in told.rpartition("(Athletics ")[2]

    who, _ = disciple(play, trial="sectless")
    me = who["player"]
    level = 1
    settled()
    luck(False)
    foe = world.thing(threat()["who"])
    scene_is(play, who, 1)
    seen = play.act(who, "Their hand comes up.", text="I refuse.")
    now = play.tellings[-1].rpartition("NOW\n")[2]
    assert "Stop before the first blow lands" in now and seen["fight"]["sides"][0] == f"{foe['name']}, level 1" and seen["fight"]["mine"] == 1
    assert play.act(who, "They laugh.", text="I look at the sky.")["fight"]["sides"] == seen["fight"]["sides"]  # nobody gets away by talking on
    luck(True)
    scene_is(play, who, 1)
    assert not play.act(who, "You are over the wall.", text="I climb the wall.")["fight"]
    with world.saving():
        world.feels(foe["id"], me, danger.fight.HATE, "got away from them")
        world.change(foe["id"], data=world.thing(foe["id"])["data"] | {"fought": 0})
        unthreatened(world, who)
    monkeypatch.setattr(danger, "HUNTS", 1)
    luck(False)
    settled()
    assert f"{foe['name']}, a cultivator at " in play.tellings[-1] and "got away from them" in play.tellings[-1] and "they have brought somebody" in play.tellings[-1] and threat()["who"] == foe["id"]
    more = world.thing(threat()["with"][0])["name"]
    seen = play.act(who, "BLOWS", f"Answer: me | {foe['name']} | blood", "You are faster.", text=f"I hit {foe['name']}.")
    assert seen["fight"]["sides"][1] == f"{foe['name']}, level 1, {more}, level 2" and not threat()  # whoever came along is in it too
    play.act(who, "They are down.", kind="fight", text="")
    scene_is(play, who, 2)
    play.act(who, "YES", "It is done.", text="I kill them.")
    kin = world.rows("SELECT person FROM bond JOIN thing ON id=person WHERE toward=? AND score<=? AND state=''", me, danger.fight.SWORN)
    assert len(kin) == 1 and foe["name"] in (kin := world.thing(kin[0]["person"]))["about"] and kin["data"]["level"] == 2  # nobody had heard of them
    with world.saving():
        world.change(kin["id"], data=kin["data"] | {"level": 6})
    settled()
    seen = play.act(who, "They need one movement.", text="I beg.")
    assert "a whole realm above" in play.tellings[-1] and f"{kin['name']} does not stop" in play.tellings[-1] and seen["you"]["state"] == "dead"


def test_an_elders_gear_passes_to_the_victor_and_the_house_hears_of_it(play, monkeypatch):
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    who, world = disciple(play)
    scene = gm.Scene(world, who["party"], who["player"])
    head = world.named(scene.land["head"]["name"], "person")
    with world.saving():
        elder = world.add("person", "Old Ru", "A sect elder", place=scene.place["id"], region="empire", data={"level": 3, "sect": "empire"})
        friend = world.add("person", "Li Dan", "A friend", region="empire")
        world.feels(friend, elder, 4, "lifelong friend")
        blade, armour = [treasures.draw(random.Random(9), 1, kind, luck=0) for kind in ("weapon", "armour")]
        for piece in (blade, armour):
            piece["data"]["outfit"] = True
            treasures.lay(world, piece, elder, "empire")
    play.engage(who, "you | Old Ru | blood", "Old Ru draws.", "I attack Old Ru.")
    assert all(piece["name"].rsplit(" +", 1)[0] in play.tellings[-1] for piece in (blade, armour))
    seen = play.act(who, "He falls.", kind="fight", text="")
    assert seen["search"] == [{"name": "Old Ru", "id": elder}]
    sword, coat = blade["name"], armour["name"]
    seen = play.act(who, "You take his weapon.", text=f"I take {sword} from Old Ru.")
    assert sword in world.bodies.borne[scene.actor["name"]] and world.bodies.borne["Old Ru"] == [coat]
    seen = play.act(who, "The coat comes off.", kind="search", text=str(elder))
    assert not seen["search"] and not world.bodies.borne["Old Ru"]
    assert all(world.bond(key, who["player"]) <= fight.HATE for key in (elder, head["id"], friend))
    assert len(world.thing(who["player"])["data"]["house"]["faults"]) == 1
    before = seen["standing"]["merit"]
    seen = play.act(who, "The clerk pays.", kind="sell", text=coat)
    assert seen["standing"]["merit"] > before and world.thing(who["player"])["data"]["recognised"]["owner"] == "Old Ru"
    assert sword in world.bodies.borne[scene.actor["name"]] and coat not in world.bodies.borne[scene.actor["name"]]


def test_great_days_are_fought_and_bid_for_and_go_on_without_the_player(play, monkeypatch):
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    monkeypatch.setattr(gm, "ENOUGH", 999)  # nothing is folded in this story
    monkeypatch.setattr(mind, "does", lambda *_: 0)  # everybody takes what they want
    who, world = disciple(play, merit=240)
    sheets, has = world.bodies, lambda seen: [one["name"] for one in seen["you"]["items"] if "treasure" in one][1:]
    carries = lambda seen: [one["name"] for one in seen["you"]["items"]]  # a sale has more than treasures
    called = lambda lot: re.sub(r" \(\d+ left\)$", "", lot["name"])  # pills are sold by the number

    held = comes(play, who, "bouts")
    assert held["open"] and held["name"] in play.tellings[-1] and held["prize"]["name"] in play.tellings[-1]
    my = world.thing(who["player"])["name"]
    sheets.goes = {"won": 0, my: {"hp": 1}}
    seen = play.act(who, "A rope.", text=f"Fight in {held['name']}")
    assert seen["place"]["name"] == held["at"] and seen["fight"]["bout"] and world.now % 1440 // 60 == 12
    field = world.thing(who["party"])["data"]["ring"]["field"]
    assert [world.thing(one)["data"]["level"] for one in field[1:8]] == [1, 1, 2, 2, 3, 3, 4] and len(field) == mortal.region("empire")["standing"]["disciple"]["bouts"]["field"] == 64  # nobody has been chosen to suit a beginner
    assert "and twenty-eight more bouts" in play.tellings[-1] and sum(world.thing(one)["place"] == seen["place"]["id"] for one in field) == 8
    assert play.act(who, "They nod.", text="I greet them.")["fight"] == seen["fight"]  # whoever is next waits
    for left in range(5, -1, -1):
        seen = play.act(who, "Down, for nine merit.", kind="fight", text="")
        assert not left or f"{seen['fight']['names'][1]} goes on against {my}, and this is how it went" in play.tellings[-1]
        assert bool(seen["fight"]) == bool(left) and seen["you"]["hp"] == (seen["you"]["max_hp"] if left else 1)
    assert len([one for one in sheets.fights if one[0] == [my]]) == 6 and len(sheets.fights) == 63  # the others fought it out among themselves
    assert seen["standing"]["merit"] == 240 + sum(standing.PAY.values())
    assert has(seen) == [(prize := held["prize"]["name"])] and seen["great"]["what"] == "opening"

    comes(play, who, "opening")
    board = play.game.view(who["party"], who["player"])["standing"]["board"]
    assert len(board) == 4 and board[0]["place"] in book.errands("empire", "openings")[board[0]["title"]]["place"]
    seen = play.act(who, "The way there.", kind="errand", text=board[0]["title"])
    scene = gm.Scene(world, who["party"], who["player"])
    on = scene.actor["data"]["errand"]
    find = world.thing(on["find"])
    assert find["holder"] == seen["place"]["id"] and "rival" not in on
    other = next(one for one in days.able(world, scene.land, find["holder"]) if one["id"] != on["mate"] and one["place"] != find["holder"]
                 and one["data"].get("lies", 0) <= world.now and not days.needed(world, scene.land, one))
    with world.saving():
        world.feels(other["id"], who["player"], -4, "took the last prize from under their nose")
    with monkeypatch.context() as m:
        m.setattr(mind, "toward", lambda *_: 2)  # this rival looks for a way round them
        m.setattr(mortal.chance, "randint", lambda low, high: low)
        play.act(who, "DUTY", "The rival comes.", text="I do the work at the opening.")
    assert find["name"] in play.asked[-1] and "has come for it as well" in play.asked[-1] and "took the last prize from under their nose" in play.asked[-1]
    rival, home = world.thing(who["player"])["data"]["errand"]["rival"]
    assert (rival, home) == (other["id"], other["place"]) and world.thing(rival)["place"] == seen["place"]["id"] != home
    finish, quit = gm.Scene(world, who["party"], who["player"]).offered()["choices"]
    assert board[0]["title"] in finish and board[0]["title"] in quit
    left = play.act(who, "You turn back.", text=quit)
    assert not left["standing"]["errand"] and world.thing(rival)["place"] == home

    friend, _ = disciple(play, party=who["party"], merit=900)
    who["party"] = world.thing(who["player"])["data"]["party"]  # the friend went to the dormitory
    held = comes(play, who, "sale")
    monkeypatch.setattr(great, "WANTED", (.5, .5))
    monkeypatch.setattr(sales, "LIMIT", (2,) * 5)  # even a single sheet of paper finds its buyer
    monkeypatch.setattr(slips, "draw", lambda *_, **__: None)
    seen = play.act(who, "A counter.", kind="sale", text="")
    first, merit = seen["great"], seen["standing"]["merit"]
    play.join(friend, who)
    beside = play.act(friend, "He nods.", text="I lean over and look.")["great"]
    assert beside["lot"] == first["lot"] and first["lot"]["name"] in play.tellings[-1] and "is done in this passage" not in play.tellings[-1]  # a sale is there for everybody who came
    play.act(friend, "They look at each other.", "HOLD | I nod.", text="I ask her who she is.")
    assert f"Stop before {my} has answered" in play.asked[-4]  # and what they say to each other is theirs there too
    seen = play.act(who, kind="bid", text=str(merit))
    assert (seen["great"]["waits"], seen["great"]["most"], play.game.view(friend["party"], friend["player"])["great"]["named"]) == ([world.thing(friend["player"])["name"]], merit, [my])  # two who want it name their most, and the hammer waits for both
    seen = play.act(who, "Sold for nine merit.", kind="bid", text=str(merit))  # or they do not wait
    assert called(first["lot"]) in carries(seen) and first["asked"] < merit - seen["standing"]["merit"] < merit and seen["great"]["number"] == 2
    second = called(seen["great"]["lot"])
    play.act(who, kind="bid", text="0")
    seen = play.act(friend, "Gone.", kind="bid", text="0")  # whoever wanted it more has it
    seen = play.game.view(who["party"], who["player"])
    assert second not in carries(seen) and world.thing(world.named(second, "item")["holder"])["kind"] == "person"
    third = called(seen["great"]["lot"])
    play.act(who, kind="bid", text=str(most := seen["standing"]["merit"]))
    had = play.game.view(friend["party"], friend["player"])["standing"]["merit"]
    beside = play.act(friend, "Sold to the friend.", kind="bid", text=str(had))
    assert third in carries(beside) and had - beside["standing"]["merit"] >= min(most, had) and f"{my} went along up to {most} and had to let it go" in play.tellings[-1]  # it costs them what the other one would have paid
    with world.saving():
        world.change(friend["player"], state="dead")
    assert play.act(who, "He clears his throat.", text="I wait for the next.")["great"]["number"] == 4  # and for the living it goes on
    with world.saving():
        world.change(friend["player"], state="gone")
    seen = play.act(who, "Stairs.", text="I walk to Disciples' Terrace.")
    assert not seen["great"].get("lot") and "goes on without" not in str(seen["great"])
    play.act(who, "A shadow.")
    assert "and went away without it, has followed" in play.tellings[-1]
    won, merit = world.named(prize, "item"), seen["standing"]["merit"]
    at = play.act(who, "NO", "The hall.", text="I go to Merit Hall.")
    assert at["place"]["name"] == "Merit Hall"
    seen = play.act(who, "Weighed: nine merit.", text=f"Sell {won['name']}")  # said in words
    assert won["name"] not in has(seen) and seen["standing"]["merit"] == merit + treasures.price(won) // 2 // 100

    before = world.one("SELECT max(id) m FROM event")["m"]
    monkeypatch.setattr(days, "GROWS", 1)
    with world.saving():
        world.set("clock", world.now + 2 * days.SEASON * 1440)
    play.act(who, "Rain.")
    news = " ".join(row["text"] for row in world.rows("SELECT text FROM event WHERE id>?", before))
    assert all(words in news for words in ("won The Threshing", "from where it had opened for a day", "has come through to the ")) and any(f" at {hall}" in news for hall in sales.read("empire")[0])
    assert any(end in news for one in war.wars("empire") for end in one["ends"])

    with world.saving():
        world.change(who["player"], data=world.thing(who["player"])["data"] | {"trial": "sectless", "coin": 10**6}, place=world.named("The Green Lamp", "place")["id"])
        world.change(who["party"], place=world.named("The Green Lamp", "place")["id"])
    held = comes(play, who, "bouts")
    sheets.goes = {"won": None, my: {"hp": 1}}  # nobody falls, and whoever has more left goes on
    play.act(who, "A ladder.", kind="bouts", text="")
    with world.saving():
        world.change(friend["player"], state="")
    beside, merit = play.act(friend, f"{my} loses | 5", "He writes it down.", text=f"I bet five that {my} loses."), world.thing(friend["player"])["data"]["merit"]
    assert beside["fight"]["waits"] and beside["fight"]["laid"] == [1, 5] and f"has 5 merit on {beside['fight']['names'][1]} now" in play.tellings[-1]  # a friend looks on, and it waits for whoever is in the ring
    start = len(play.asked)
    for left in (2, 1, 0):  # beaten in the first round, they see the others go on
        seen = play.act(who, "Down.", kind="fight", text="")
        if left:
            assert seen["fight"]["mine"] is None and not seen["fight"]["joins"]
        if left == 2:
            told = " ".join(play.asked[start:])
            assert "has more left in them goes on" in told and "is out of" in told
    assert world.thing(friend["player"])["data"]["merit"] - merit == round(5 * (beside["fight"]["bet"]["pays"][1] - 1)) > 0
    with world.saving():
        world.change(friend["player"], state="gone")
    champion = world.thing(world.named(held["prize"]["name"], "item")["holder"])["name"]
    assert world.now % 1440 < 12 * 60 and champion != my and champion in play.tellings[-1]  # it went on past midnight
    curio, coin = seen["standing"]["shelf"][-2], seen["you"]["coin"]  # the old curio, or the weapon if somebody in this world has that curio already
    seen = play.act(who, "It is odd.", kind="buy", text=curio["name"])  # paid for in silver or copper, to the coin
    assert curio["name"] in has(seen) and curio["cost"]["text"] == mortal.coins(coin - seen["you"]["coin"]) != "0 CC"
    play.act(who, "Morning.")
    assert [row["text"].split(" won")[0] for row in world.rows("SELECT text FROM event WHERE text LIKE '% won Low Water, %' AND at>?", world.now - 3 * 1440)] == [champion]
    held = comes(play, who, "bouts")
    sheets.goes = {"won": 0}
    play.act(who, "A ladder.", kind="bouts", text="")
    for _ in range(2):
        seen = play.act(who, "Down.", kind="fight", text="")
    play.act(who, "Stairs.", text="I go to The Green Lamp before the last bout.")
    assert world.thing(world.named(held["prize"]["name"], "item")["holder"])["name"] == seen["fight"]["names"][1]  # who has won it that way
    comes(play, who, "bouts")
    sheets.goes = {"won": 1}
    seen = play.act(who, "A ladder.", kind="bouts", text="Watch")
    assert seen["fight"]["mine"] is None and seen["you"]["name"] not in str(seen["fight"])
    with world.saving():
        world.change(friend["player"], state="")
    (names, pays), merit = (seen["fight"]["names"], seen["fight"]["bet"]["pays"]), world.thing(friend["player"])["data"]["merit"]
    beside = play.act(friend, f"{names[0]} loses | 5", "He writes it down.", text=f"I bet five that {names[0]} loses.")["fight"]
    coin = play.act(who, "Down.", kind="fight", text="bet 1 30")["you"]["coin"]
    assert beside["laid"] == [1, 5] and world.thing(friend["player"])["data"]["merit"] - merit == round(5 * (pays[1] - 1)) and f"{my}: +" in str(play.game.view(who["party"], who["player"])["lines"][-3:])  # both are paid, each their own
    with world.saving():
        world.change(friend["player"], state="gone")
    seen = play.game.view(who["party"], who["player"])
    names, pays = seen["fight"]["names"], seen["fight"]["bet"]["pays"]
    seen = play.act(who, f"{names[0]} loses | 5", "Down.", text=f"I bet five that {names[0]} loses.")
    assert seen["you"]["coin"] - coin == round(500 * (pays[1] - 1)) > 0 and f"had 5 GT on {names[1]}, and is paid" in play.tellings[-1]
    assert coin + round(500 * (pays[1] - 1)) - play.act(who, "Down.", kind="fight", text="bet 0 30")["you"]["coin"] == 3000
    with world.saving():
        world.change(who["player"], data=world.thing(who["player"])["data"] | {"coin": 5})
    seen = play.act(who, "They laugh.", text=f"I bet twenty on {names[0]}.")  # nothing to lay, so there is no bet to ask about
    assert seen["lines"][-1]["text"] == "They laugh." and seen["you"]["coin"] == 5
    comes(play, who, "bouts")
    play.act(who, "A ladder.", kind="bouts", text="Watch")
    play.act(who, "Down.", kind="fight", text="")
    monkeypatch.setattr(gm.Scene, "nearby", lambda self: [])  # the named door is not among today’s suggestions
    left = play.act(who, "The hall.", text="I go to Merit Hall.")
    assert left["place"]["name"] == "Merit Hall" and not left["fight"]  # the bouts go on without them
    ((loser,), (last,), at, _), news = sheets.fights[-1], [row["text"] for row in world.rows("SELECT text FROM event WHERE text LIKE '% won Low Water, %' ORDER BY id")]
    assert at == "The Old Lock" and news[-1].startswith(f"{last} won Low Water, the last bout of it against {loser}")
    assert not any((play.act(who, kind=kind, text=text)["live"] or {}).get("error") for kind, text in (("fight", ""), ("bid", "5")))  # pressed while that was being written down


def test_players_characters_meet_in_blood_in_a_bout_and_in_a_tournament(play, monkeypatch):
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    monkeypatch.setattr(gm, "ENOUGH", 999)  # nothing is folded in this story
    who, world = disciple(play)
    friend, _ = disciple(play, party=who["party"])
    sheets, (my, name) = world.bodies, [world.thing(one["player"])["name"] for one in (who, friend)]
    look, attained = lambda one: play.game.view(one["party"], one["player"]), lambda one: gathered(look(one))

    def goes_at(kind):
        return play.act(who, "BLOWS", f"Answer: me | {name} | {kind}", "A step.", text=f"I hit {name}.")

    assert goes_at("bout")["fight"]["names"] == [my, name] and look(friend)["fight"]["mine"] == 1
    had = attained(who)
    play.act(who, kind="fight", text="board")
    play.act(who, kind="fight", text="")  # they let the game play for them, and their friend goes on by hand
    assert [(fight["given"], fight["hands"]) for fight in (look(who)["fight"], look(friend)["fight"])] == [(True, name), (False, "")]
    play.act(who, "Down.", kind="fight", text="")  # and for the friend as well, who has left
    fallen = look(friend)["you"]
    assert fallen["hp"] == 1 and not fallen["beaten"] and attained(who) > had
    goes_at("blood")
    had = attained(who)
    play.act(who, "Down.", kind="fight", text="")
    fallen = look(friend)["you"]
    assert fallen["beaten"] and "dying" not in fallen and f"{name} is down, bleeding and helpless, and alive. What becomes of them is for {my} to decide" in play.tellings[-1]
    assert attained(who) == had  # nobody learns more than once a day from beating the same friend
    with pytest.raises(ValueError, match="all that you can do is speak"):
        play.act(friend, kind="errand", text="")
    play.act(friend, "A word.", text="I ask why.")
    assert look(friend)["you"]["beaten"] and "for whoever still stands to decide" in play.tellings[-1]
    play.act(who, "The blade goes back.", text="I let them live.")
    fallen = look(friend)["you"]
    assert (fallen["hp"], fallen["beaten"], fallen["state"]) == (1, False, "")

    held = comes(play, who, "bouts")
    seen = play.act(who, "A rope.", kind="bouts", text="")
    play.join(friend, who)
    assert look(friend)["great"]["enters"] and not seen["great"]["enters"]
    entered = play.act(friend, "A second name.", kind="bouts", text="")
    field, great_day = world.thing(who["party"])["data"]["ring"]["field"], entered["great"]
    assert (field.index(who["player"]), field.index(friend["player"]), len(set(field))) == (0, 32, 64) and great_day["meets"] == [{"name": my, "round": 6}] and not great_day["enters"]
    played = []
    for _ in range(11):  # two entrants for five rounds, then their final
        seen = look(who)
        turn = friend if seen["fight"]["waits"] else who
        played.append((seen["great"]["number"], *seen["fight"]["names"]))
        play.act(turn, "Down.", kind="fight", text="")
    assert [(round_, each) for round_, each, _ in played] == [*((round_, each) for round_ in range(1, 6) for each in (my, name)), (6, my)] and played[-1] == (6, my, name)
    seen = look(who)
    assert not seen["great"].get("number")
    assert held["prize"]["name"] in [one["name"] for one in seen["you"]["items"]]

    comes(play, who, "war")
    play.act(who, "A dike.", kind="war", text="")
    if world.thing(friend["player"])["data"]["party"] != who["party"]:
        play.join(friend, who)
    mine, theirs = look(who), look(friend)
    had, seen = [one["standing"]["merit"] for one in (mine, theirs)], theirs["fight"]
    assert (seen["mine"], seen["waits"], seen["joins"], mine["fight"]["joins"]) == (None, my, [0], [])
    joined = play.act(friend, kind="fight", text="0")
    assert name in look(who)["fight"]["beside"] and (joined["fight"]["mine"], joined["fight"]["joins"]) == (0, []) and joined["great"]["number"] == 1
    for _ in range(3):
        assert name in look(who)["fight"]["names"][0]
        play.act(who, "Blood.", kind="fight", text="")
    assert [look(one)["standing"]["merit"] - was for one, was in zip((who, friend), had)] == [45, 45] and f"45 merit written down for {name}" in play.tellings[-1]  # whoever has stood there is paid for it

    comes(play, who, "war")
    play.act(who, "A dike.", kind="war", text="")
    if world.thing(friend["player"])["data"]["party"] != who["party"]:
        play.join(friend, who)
    play.act(friend, kind="fight", text="0")
    play.act(friend, "The road home.", kind="part", text="")
    assert name not in str(look(who)["fight"]["names"]) and not world.thing(friend["player"])["data"].get("war")  # and whoever walks off has left the line
    apart = world.thing(friend["player"])["data"]["party"]
    play._run(["The lane.", "TIME | 1 minute"], lambda: play.game.play(apart, friend["player"], f"I ask the porter where {my} is."))
    assert world.thing(friend["player"])["data"]["party"] == apart and f"{my} (" not in play.tellings[-1]
    with world.saving():
        world.set("clock", world.now + 1440)  # their day goes by, and the war waits for whoever is in the middle of it
    assert "doing" not in play.game.view(apart, friend["player"])["elsewhere"][0]
    play._run(["YES", "Back again.", "TIME | 1 minute"], lambda: play.game.play(apart, friend["player"], f"I run back to {my}."))
    assert world.thing(friend["player"])["data"]["party"] == who["party"] and all(text in play.tellings[-1] for text in (f"({name} has come over from ", "are about to go at each other there", f"I run back to {my}."))
    assert look(who)["great"]["number"] == 1 and look(friend)["lines"][-3]["text"] == f"You come to {my}"

    seen = play.act(who, "The barn.", text="I wait for 13 hours.")
    assert "has gone on without" in seen["lines"][-1]["text"] and not seen["fight"]  # their own time goes by for them in the middle of it, and it goes on without them
    comes(play, who, "opening")  # a new day, on which they fight again
    goes_at("blood")
    play.act(who, "Down.", kind="fight", text="")
    play.act(who, "YES", "The blade comes down.", text="I kill them.")
    assert (look(friend)["you"]["state"], world.thing(friend["player"])["state"], look(who)["fight"]) == ("dead", "dead", None)


def test_a_saddle_keeper_answers_to_a_court_and_brings_their_own_body(play, monkeypatch):
    from story import body, powers
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    who, world = disciple(play, land="desert")
    world.bodies.kept[world.thing(who["player"])["name"]]["level"] = 9
    play.act(who, "Gong Kun, a knot keeper with two dead men, in a torn coat, sits down.", "PERSON | Gong Kun | a knot keeper with two dead men, in a torn coat")
    keeper = world.named("Gong Kun", "person")
    assert body.frame(keeper)["animal"] == "knot_keeper" and "torn coat" in keeper["about"]
    seen = play.engage(who, "you | the saddle keeper | bout", "A rider challenges you.", "I spar with the saddle keeper.")
    rider = world.named(seen["fight"]["names"][1], "person")
    assert rider["data"]["sect"] in {court["house"] for court in powers.hosts("desert").values()}
    assert rider["data"]["wants"] and rider["data"]["being"] and fight.level(rider) == 9
    assert body.frame(rider) == {"animal": "saddle_keeper", "core": "base"}
    play.act(who, "The rider yields.", kind="fight", text="")
    assert world.bodies.fights[-1][1] == [rider["name"]]


def test_two_carriers_keep_their_partner_when_they_win(play, monkeypatch):
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    who, world = disciple(play, land="jungle", trial="sectless")
    comes(play, who, "bouts")
    seen = play.act(who, "They shoulder the pole.", kind="bouts", text="")
    assert "Two a side" in play.tellings[-1] and seen["fight"]["beside"]
    partner = seen["fight"]["beside"]
    seen = play.act(who, "They lift it together.", kind="fight", text="")
    assert seen["fight"]["beside"] == partner and world.bodies.how["fight_rules"] == ["two_on_two"]
    bouts = [(left, right) for left, right, place, _ in world.bodies.fights if place == "The Pole Roof"]
    assert len(bouts) >= 2 and all(len(left) == len(right) == 2 for left, right in bouts), world.bodies.fights


def test_the_story_arena_stops_a_keeper_at_first_blood(tmp_path):
    from combat.gate5_service import CombatService
    from combat.tabletop_service import TabletopService
    from tests.h1_support import ROOT
    from story import arena
    combat = CombatService(ROOT, tmp_path)

    def side(key, level):
        project = combat.add_creature({"animal": key, "core": "base"})
        return [{"id": level, "name": key, "kind": "person", "data": {"project": project, "level": level}}]

    sides = [side("knot_keeper", 6), side("redcoat_guard", 5)]
    match = arena.begin(combat, sides, {"plan": {"name": "Chalk Yard", "place": "meadow"}, "seed": 31}, {"fight_rules": ["first_blood"]})
    while not arena.over(combat, match):
        combat.local_step(match, include_match=False)
    result = arena.went(combat, TabletopService(combat, tmp_path), sides, match)
    assert result["won"] in (0, 1) and "first hit point" in result["reason"]
