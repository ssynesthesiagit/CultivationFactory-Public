import json
import random
from types import SimpleNamespace
import pytest
from story import atlas, body, book, calling, cities, danger, dao, forming, gm, heights, insight, manuals, mind, mortal, own, pace, purse, scars, sect, signs, slip, standing, table, tales, trial

from tests.story_play import LEFT, QI, Sheets, disciple, gathered, play, scene_is, unthreatened, vow

pytestmark = pytest.mark.filterwarnings("error::pytest.PytestUnhandledThreadExceptionWarning")  # turns are played in a thread


def test_six_answers_end_the_trial_and_the_way_that_is_taken_makes_a_disciple(play, monkeypatch):
    monkeypatch.setattr(gm, "ENOUGH", 27)  # so much is told by the end of a trial
    who = play.born()
    play.act(who, "Cold floor.", "TIME | 1 minute", text="I look for a bunk.")
    seen = play.act(who, "The first step.", kind="climb")
    monkeypatch.setattr(table.treasures, "found", lambda *_: pytest.fail("Searching the town during a climb"))
    climb = seen["you"]["climb"]
    assert len(climb["events"]) == 6 and len(climb["others"]) == 3
    assert any("disciples with ropes" in row["text"] for row in seen["lines"]) and climb["events"][0] in play.asked[-1]
    assert play.act(who, "Yes.", kind="ask")["lines"][-1]["text"] == "Yes."
    for number in range(6):
        seen = play.act(who, "LEAD", f"THROUGH | strength | I leave peg {number}.", f"Outcome {number}.", *["TELL | I like whittling."] * (number == 5), text=f"Deed {number}.")
        now = seen["you"]["climb"]
        assert now["went"][-1] == f"I leave peg {number}" and now["hours"] + now["strength"] == 5 - number
        assert now["others"] == climb["others"] and seen["you"]["hp"] == seen["you"]["max_hp"]
        assert not any(row["kind"] == "roll" for row in seen["lines"])
        if number < 5:
            assert climb["events"][number + 1] in play.asked[-1] and "I leave peg 0" in play.asked[-1]
    assert seen["you"]["trial"] == "weighing" and seen["place"]["name"] == "The Bell Ridge"
    assert calling.QUESTIONS[0] in play.asked[-1] and seen["lines"][-1]["data"]["choices"] == ["I like whittling."]  # the last passage asks the first question
    names = ("Way of Air", "Way of Traps")
    seen = play.ways(who, "".join(f"{name} | You did it.\n" for name in names))  # what they did opens the Ways
    assert f"- Deed {trial.EVENTS - 1}." in play.asked[-3] and tuple(way["name"] for way in seen["offer"]["ways"]) == names
    skill = lambda: mortal.check(gm.Scene(play.game.world, who["party"], who["player"]).actor, seen["you"]["trained"][0], 10)["bonus"]
    before = skill()
    path, purse = seen["offer"]["ways"][1]["paths"][0], seen["you"]["coin"]
    *gear, coin = seen["offer"]["kits"][path]["option_a"].split("; ")
    seen = play.act(who, "You wake.", "TIME | 1 hour",
                    "Zou Youdai | IN | A ferry girl of nineteen with a gap in her teeth. | She wants to fly between the terraces. | 2 | held up the wet sheet for them\n"
                    "Jiang Xuantang | OUT | A man of eighteen from a temple. | He wants a bed of his own. | 1 | could not get up any more", "The climb, summed up.", kind="vow", text=vow(seen, names[1], path, "option_a", "I answer for it | always."))  # by now the old lines are folded
    you = seen["you"]
    assert all("another weapon" in thing or {item["name"] for item in you["items"]} & {thing, *thing.split(" or ")} for thing in gear) and you["coin"] == purse + 10 * int(coin.split()[0])  # of some there is a choice
    assert (you["trial"], you["level"], you["aspect"], seen["nature"]["words"]) == ("disciple", 1, names[1], "I answer for it | always.") and seen["place"]["name"] == "The Bell Ridge"
    assert not seen["arts"]["versions"] and [way["name"] for way in seen["journal"]["ways"]] == sorted(("Way of Ash", names[1]))
    assert you["hp"] == you["max_hp"] >= 7 and skill() == before + 2
    world, story = play.game.world, next(asked for asked in play.asked if "WHAT THE TELLER WAS GIVEN" in asked)
    zou = world.named("Zou Youdai", "person")  # whoever came through beside them lives there from now on, and remembers it
    assert "> Deed 0." in story and "Outcome 5." in story and climb["others"][0] in story
    assert (world.thing(zou["place"])["name"], zou["data"]["level"], zou["data"]["wants"], mind.aged(zou["about"])) == ("Disciples' Terrace", 1, "She wants to fly between the terraces.", 19)
    assert f"Toward {you['name']} +2: held up the wet sheet for them." in gm.Scene(world, who["party"], who["player"]).person(zou, True)
    assert "Taken in as well: Zou Youdai" in [row["text"] for row in seen["lines"]] and not world.named("Jiang Xuantang", "person") and seen["you"]["climb"]["with"] == ["Zou Youdai"]
    assert any("no candidate any more" in asked for asked in play.asked)  # or the game master goes on as if the trial were still to come


def test_a_place_at_school_for_two_without_a_trial(play, monkeypatch):
    monkeypatch.setattr(gm, "ENOUGH", 99)
    monkeypatch.setattr(pace, "left", LEFT)
    world, land = play.game.world, mortal.region("jambudvipa/arch")
    life = {**slip.drawn(world, land["house"]), "start": "school", "born": {"people": "Walking Spirit", "sign": "a puppet of teak"}}
    who = play._run(("They call your name.", "TIME | 5 minutes"), lambda: play.game.begin(life))
    seen = play.game.view(who["party"], who["player"])
    assert seen["place"]["name"] == land["start"] and seen["clock"].endswith("evening") and seen["you"]["trial"] == "weighing"
    assert life["place"] == seen["you"]["reason"] and life["place"] in play.asked[0] and land["host"] in play.asked[0] and "There is no trial." in play.asked[0]

    def wake(pupil):
        seen = play.ways(pupil)
        seen = play.act(pupil, "You wake.", "TIME | 1 hour", kind="vow", text=vow(seen, seen["offer"]["ways"][0]["name"], QI, "option_a"))
        assert (seen["you"]["trial"], seen["you"]["sect"], seen["place"]["name"]) == ("disciple", land["house"], land["start"])
        assert seen["you"]["awakened"] and seen["skip"]
        assert all(art["name"] in play.asked[-2] and (not art.get("plain") or art["plain"] in play.asked[-2]) for art in seen["arts"]["known"])
        assert calling.told()[seen["you"]["aspect"]]["does"] in play.asked[-2] and "130 to 180 words" in play.asked[-2]
        assert "entered in the register" in play.asked[-2] and not any(said in play.asked[-2] for said in ("passed its trial", "passed the trial"))
        assert world.one("SELECT text FROM event WHERE text LIKE '%entered in the register%' ORDER BY id DESC LIMIT 1")["text"] == f"{seen['you']['name']} was entered in the register of the {land['sect']} and woken."

    wake(who)
    assert play.game.lives()[0]["school"]
    friend = play.born("Two pupils.", "TIME | 1 minute", land="jambudvipa", party=who["party"])
    assert world.thing(friend["player"])["data"]["trial"] == "weighing" and "came to the trial" not in play.asked[-2]
    wake(friend)
    mat = land["standing"]["disciple"]["mat"]
    for record in ("", f"\nGO | {mat}"):
        seen = play.act(who, "There is a lamp.", "PLACE | I go to my bed.", "TIME | 5 minutes" + record, text="I go to my bed." if record else "I examine the lamp.")
        assert (f"has never yet seen the place where they will sleep from now on: {mat}" in play.asked[-3]) == bool(record)  # only a trip to bed brings the sleeping quarters into the telling
        assert mat in play.asked[-2] and "awakened" not in seen["you"]  # the page about their powers goes with the first thing they do
    assert world.thing(who["player"])["data"]["house"]["home"]
    other = world.thing(friend["player"])["data"]
    assert not other["house"].get("home") and other["party"] != who["party"]
    play.join(friend, who)
    assert world.thing(friend["player"])["data"]["house"]["home"]
    play.act(friend, "I sit down.", "TIME | 1 minute")
    assert "has never yet seen the place" not in play.asked[-2]
    assert play.act(who, "Down again.", f"TIME | 1 minute\nGO | {land['start']}", text="I go down.")["place"]["name"] == land["start"]
    seen = play.act(who, "The first lesson.", "TIME | 1 minute", kind="sleep", text="")
    assert seen["place"]["name"] == mat and seen["clock"].endswith("morning") and not any(one["school"] for one in play.game.lives())
    assert seen["skip"]
    lesson = tales.morning(gm.Scene(world, who["party"], who["player"]))
    assert "first morning at school" in play.asked[-2] and f"if they go to it or pass by: {lesson}" in play.asked[-2]
    play.act(friend, "Ink.", "TIME | 1 hour", text="I go to the lesson.")
    assert f"nothing else comes into it: {lesson}" in play.asked[-2]
    monkeypatch.setattr(pace.hidden, "falls", lambda chance: chance == 1 / 3)
    with world.saving():
        world.set("clock", world.now // gm.DAY * gm.DAY + 20 * gm.HOUR)
    seen = play.act(who, "Another morning.", "TIME | 1 minute", kind="sleep")
    assert seen["skip"] and "the day is their own" in play.asked[-2]
    with world.saving():
        world.set("clock", world.now // gm.DAY * gm.DAY + 20 * gm.HOUR)
    before = seen["place"]["id"]
    seen = play.act(who, "A passerby.", "TIME | 1 minute", kind="sleep")
    assert seen["skip"]
    assert seen["place"]["id"] == before
    assert "nobody presses them" in play.asked[-2] and "how the one has led to the other" in play.asked[-2]


CHAKRA_WAYS = {"Way of Vitality": 2, "Way of Predator": 2, "Way of Phasing": 2, "Way of Chakra Imbuement": 2, "Way of Drain": 4}


def test_the_five_ways_of_chakra_have_to_be_found():
    for name, grade in CHAKRA_WAYS.items():
        way = dao.every()[name]
        assert name not in dao.aspects() and way["grade"] == grade
        for path in dao.PATHS:
            one = {"body": {"paths": [path], "learned": {}, "arts": []}}
            assert manuals.allows(one, way["record"], taught=True) == (path == "Chakra")


def test_who_is_to_be_woken_hears_what_the_ways_are_and_takes_one_that_is_theirs(play):
    assert calling.told().keys() == dao.aspects().keys() | CHAKRA_WAYS.keys() and {one["kind"] for one in calling.told().values()} == {"plain", "power"} and all(one.keys() == {"kind", "does", "suits", "wrong"} for one in calling.told().values())
    land = mortal.region("jambudvipa/arch")
    who = play._run(("What has never let you go?", "TIME | 5 minutes"), lambda: play.game.begin({**slip.drawn(play.game.world, land["house"]), "start": "school"}))
    seen = play.game.view(who["party"], who["player"])
    began, stands = seen["clock"], lambda seen: seen["you"]["question"] and seen["you"]["question"]["number"]
    assert all(any(play.asked[0].count(one["does"]) for one in calling.told().values() if one["kind"] == kind) for kind in ("plain", "power")) and seen["you"]["question"] == {"number": 1, "of": 4, "text": calling.QUESTIONS[0]}
    offers = "TELL | I once caught a hare.\nASK | I ask what it costs.\n"
    seen = play.act(who, "ASK", "She shows you a snare.", offers, "TIME | 2 hours\nGO | Reed Lane", text="What can the Way of Traps do?")  # asking uses up no question
    assert f"Way of Traps (a plain skill): {calling.told()['Way of Traps']['does']}" in play.asked[-3] and "still stands" in play.asked[-3] and land["host"] in play.asked[-3] and f"has been asked: {calling.QUESTIONS[0]}" in play.asked[-2]
    assert (stands(seen), seen["you"]["trial"], seen["clock"], seen["place"]["name"], seen["lines"][-1]["data"]["choices"]) == (1, "weighing", began, land["start"], ["I once caught a hare.", "I ask what it costs."])
    purse, seen = seen["you"]["coin"], play.act(who, "An hour a day. She pays you two copper for the snare.", "TIME | 1 minute", "got for the snare | +2 CC", text="I ask what it costs.")
    assert (stands(seen), seen["you"]["coin"]) == (1, purse + 2)  # what the game has offered as a question is one, and what they earn on the way is theirs
    for number in (2, 3, 4):
        seen = play.act(who, f"Question {number}.", "TIME | 1 minute", text=f"Answer {number - 1}.")
        assert stands(seen) == number and "That was an answer." in play.asked[-2] and calling.QUESTIONS[number - 1] in play.asked[-2]
    seen = play.act(who, "Way of Traps | You asked for it.\nWay of Nowhere | No.\nWay of Music | You hum.", "These two.", "TIME | 1 minute", text="I hum.")  # the last answer brings the Ways, and nobody has to ask for them
    assert "- What can the Way of Traps do?" in play.asked[-3] and f"- {calling.QUESTIONS[1]} Answer 2." in play.asked[-3] and "called them because: You hum." in play.asked[-2] and ([way["name"] for way in seen["offer"]["ways"]], stands(seen)) == (["Way of Traps", "Way of Music"], None)
    seen = play.act(who, "ASK", "She hums it.", "TIME | 1 minute", text="What does the Way of Music cost?")
    assert "none of them: Way of Traps, Way of Music." in play.asked[-2] and [way["name"] for way in seen["offer"]["ways"]] == ["Way of Traps", "Way of Music"]
    seen = play.act(who, "Way of Death | You speak for them.", "She nods.", "TIME | 1 minute", text="Neither. I speak for the dead.")
    assert "NOT THEIRS\nWay of Traps, Way of Music" in play.asked[-3] and "Neither. I speak for the dead." in play.asked[-3] and "none of them was it: Way of Traps, Way of Music" in play.asked[-2]
    seen = play.act(who, "You wake.", "TIME | 1 hour", kind="vow", text=vow(seen, "Way of Death", QI, "option_a"))
    assert (seen["you"]["aspect"], seen["you"]["trial"]) == ("Way of Death", "disciple") and not {"calls", "passed", "offer", "answered"} & seen["you"].keys()


def test_the_register_limits_teachers_and_shelves_but_not_a_lonely_waking(play):
    """A master can open a watched or sealed Way here without opening it across the Empire."""
    from story import houses, libraries
    world, land = play.game.world, mortal.region("empire")
    register = land["register"]
    rows = (mortal.REGIONS / "empire_register.md").read_text().splitlines()
    assert sum(line.startswith("Way of ") for line in rows) == len(register) == 89 and register.keys() == dao.every().keys()
    assert len({row["says"] for row in register.values() if 12 <= len(row["says"].split()) <= 35}) == 89
    assert {register[way]["standing"] for way in dao.common("empire")} == {"proper", "trade", "lower", "watched"}
    assert all(dao.common(key) == list(dao.aspects()) for key in mortal.LANDS if key != "empire")
    pupil = SimpleNamespace(world=world, actor={"data": {"background": "River Child"}}, land=land)
    offers = world.bodies.offer("River Child", list(dao.aspects()))["ways"]
    for key in ("empire", *houses.every("empire")):
        masters = {m["way"] for m in sect.texts(key)["masters"]}
        allowed = {way for way, row in register.items() if row["standing"] in ("proper", "trade", "lower")} | masters
        for path in dao.PATHS:
            pupil.land = mortal.region(key) | {"untaught": set(dao.PATHS) - {path}}
            expected = {way for way in offers if path in offers[way] and way in allowed}
            assert expected and set(calling.ways(pupil)) == expected
    pupil.land = land
    for start in ({"road": True}, {"way": "alone"}, {"book": next(iter(dao.methods()))}):
        pupil.actor["data"] = {"background": "River Child", **start}
        assert set(calling.ways(pupil)) == set(offers)
    for lib in libraries.every("empire", world.seed).values():
        house = mortal.region(lib["house"] or "empire")
        for floor in range(1, len(lib["floors"]) + 1):
            if floor == 1 or floor < len(lib["floors"]):
                books = libraries.shelf(world, lib, floor)
                assert not any(manuals.sealed(house, spec["teaches"], spec["id"], watched=floor == 1) for spec in books)
    who, _ = disciple(play, aspect="Way of Death")
    scene = gm.Scene(world, who["party"])
    assert not any(manuals.sealed(scene.land, spec["teaches"], spec["id"]) for week in range(20) for spec in manuals.fair(scene, random.Random(week)))


def test_a_traveller_meets_the_register_and_a_pupil_hears_a_whisper(play):
    """A traveller faces the local prejudice and a teacher leaves directions to another pupil."""
    who, world = disciple(play, aspect="Way of Death", land="jambudvipa")
    scene = gm.Scene(world, who["party"])
    register = mortal.region("empire")["register"]
    assert register["Way of Death"]["says"] not in scene.sheet(scene.actor)
    scene.party["region"] = "empire"
    assert register["Way of Death"]["says"] in scene.sheet(scene.actor)
    pupil = SimpleNamespace(world=world, actor={"name": "Mei", "data": {"background": "River Child"}}, land=scene.land)
    lesson = calling.answers(pupil, "Can I learn the Way of Shadow?", False, [])
    answer = next(line for line in lesson.splitlines() if line.startswith("Way of Shadow:"))
    assert "Way of Air (Wood," in lesson and register["Way of Shadow"]["says"] in answer
    assert answer.partition("Pupil whispers: ")[2] == "Office of Small Regrets, Lantern Screen, Wuma of the Left Hand."


def test_a_prepared_beginning_brings_friends_a_dream_and_things_that_lie_hidden(play, monkeypatch):
    monkeypatch.setattr(gm, "ENOUGH", 99)  # nothing is folded in this story
    scripture = next(key for key, one in dao.methods().items() if one["name"] == "Outer Gate Root Method")
    vow = f"Way of Air|Qi Cultivation|{scripture}|option_a|HOME|{Sheets.ARTS[0]}|{Sheets.ARTS[1]}|"
    hero = {"hanzi": "", "meaning": "", "age": 17, "home": "Reed Lane", "reason": "Sent here.", "kin": "Two aunts.", "kin_names": ["Shen"], "background": "River Child", "bought": {"STR": 8, "DEX": 13, "CON": 13, "INT": 11, "WIS": 15, "CHA": 13},
            "rise": "WIS", "rises": ["WIS", "CHA", "INT"], "insight": "Street-Hardened", "equipment": ["Rope"], "vow": vow, "wants": [], "looks": "Tall."}
    tale = {"title": "Two Bells", "line": "Two who heard the same bell.", "land": "empire", "dreamer": "Shen Yue", "page": "Everybody here has heard of the bell.",
            "heroes": [{**hero, "name": "Shen Yue", "lean": "f", "things": [{"name": "the Reed Deck", "about": "Cards of split reed."}]},
                       {**hero, "name": "Old Knock", "lean": "puppet", "born": {"people": "Walking Spirit", "sign": "a face of cork"}, "things": [{"of": "Rope", "name": "the Bell Rope", "about": "Frayed."}]}],
            "opening": {"text": "The bell keeper asks which of you rang.", "behind": "Nobody rang."}, "truth": [[0, "The bell is cracked."], [1, "It was cracked on purpose."]],
            "people": [{"name": "Bell Keeper Ruo", "about": "deaf in one ear", "wants": "a new rope", "at": "Registry Hall", "dao": "Way of Water", "path": "Body Refining", "level": 4}, {"name": (clerk := mortal.region("empire")["people"][0]["name"]), "wants": "the old rope"}], "lessons": [{"name": "Listening", "who": "Bell Keeper Ruo", "where": "under the bell", "lesson": "Hands on the bronze."}],
            "companion": {"name": "Damp Ember", "about": "a fox of smoke", "hidden": "a spirit of banked fires", "why": "she kept still", "dream": "A stove breathes.", "wakes": "The fox is there."},
            "finds": [{"town": "Baizha", "land": "empire", "name": "A clapper of cork", "spot": "in the hollow post of the ferry bell", "look": "Light as bread.", "clue": "A name is cut into it.", "feeling": "Wet hands.", "dream": "A bell with no tongue."}],
            "cards": {"name": "the Reed Deck", "cards": [{"name": name, "picture": "Reeds.", "says": "Wait."} for name in ("The Weir", "The Eel", "The Ford")]}}
    (folder := play.game.folder / "tales").mkdir()
    (folder / "two-bells.json").write_text(json.dumps(tale), encoding="utf-8")
    assert tales.every(play.game.folder) == [{"key": "two-bells", "title": "Two Bells", "line": tale["line"], "heroes": ["Shen Yue", "Old Knock"]}]
    who = play._run(("The first morning.", "The keeper asks.", "TIME | 5 minutes", "Knock on bronze.", "The keeper nods.", "TIME | 1 minute"), lambda: play.game.prepared("two-bells"))
    world, asked = play.game.world, "\n".join(play.asked)
    other = world.setting("tale")["heroes"]["Old Knock"]
    seen, theirs = (play.game.view(who["party"], one) for one in (who["player"], other))
    assert [[line["text"] for line in one["lines"] if line["kind"] == "gm"] for one in (seen, theirs)] == [["The first morning.\n\nThe keeper asks."], ["Knock on bronze.\n\nThe keeper nods."]] and "comes to" not in str(seen["lines"])
    assert tales.played(world) == "two-bells" and seen["clock"].endswith("morning") and seen["standing"] and theirs["standing"]
    assert "there was no trial" in asked and not any(said in asked for said in ("passed its trial", "passed the trial")) and not any(one["school"] for one in play.game.lives())
    assert "the Reed Deck" in str(seen["you"]["items"]) and "the Bell Rope" in str(theirs["you"]["items"]) and "Rope" not in [item["name"] for item in theirs["you"]["items"]]
    assert "The bell is cracked." in asked and "on purpose" not in asked and "Hands on the bronze." in asked and "who is called “it”" in asked and "Like every spirit Old Knock has no words" in asked
    friend = gm.Scene(world, who["party"], other)
    assert not tales.dreams(friend) and not tales.draws(friend, "I draw from the deck.")
    left = world.thing(who["party"])["data"]["scene"]
    play.act(who, "Bronze.", "TIME | 1 hour", text="I go to the lesson.")
    assert "nothing else comes into it: Listening, with Bell Keeper Ruo, under the bell. Hands on the bronze." in play.asked[-2] and world.thing(who["party"])["data"]["scene"] == left
    assert world.named("Bell Keeper Ruo", "person")["data"]["path"] == "Body Refining" and [one["data"]["wants"] for one in world.things("kind='person' AND name=?", clerk)] == ["the old rope"]
    seen = play.act(who, "Morning.", "TIME | 1 minute", kind="sleep")
    fox = world.named("Damp Ember", "person")
    assert "◇ Shen Yue dreams\n\nA stove breathes." in [line["text"] for line in seen["lines"]] and "The fox is there." in play.asked[-2] and "Shen Yue gets all of it" in play.asked[-1] + play.asked[-2] and fox["place"] == seen["place"]["id"]
    play.act(who, "The ferry.", "TIME | 1 hour\nGO | Baizha")
    assert world.thing(fox["id"])["place"] == world.thing(who["party"])["place"]  # whoever stays with her comes along
    seen = play.act(who, "Eels.", "TIME | 5 minutes", text="I buy an eel.")
    assert "known to you alone" in play.asked[-2] and not world.setting("tale")["found"]
    seen = play.act(who, "YES", "Cork.", "TIME | 5 minutes\nITEM | a bit of cork | | you", text=f"I feel inside the post of the ferry bell. {seen['standing']['board'][0]['title']}")  # which is no chore
    assert not seen["standing"]["errand"] and "A name is cut into it." in play.asked[-2] and "Wet hands." in play.asked[-2] and "A clapper of cork" in str(seen["you"]["items"]) and "Shen Yue now carries: A clapper of cork" in str(seen["lines"]) and "a bit of cork" not in str(seen["you"])
    assert "A name is cut into it." not in tales.page(friend)
    seen = play.act(who, "Three reeds.", "TIME | 5 minutes", text="I draw from the deck.")
    assert "It was cracked on purpose." in play.asked[-2] and play.asked[-2].count("Readers say: Wait.") == 3 and "Drawn: The" in str(seen["lines"])
    play.act({**who, "player": other}, "Knock.", "TIME | 1 minute", text="I am glad of the bell.")  # and a picture of it is thought of


def test_costs_rest_and_only_a_deadly_fall_can_end_a_life(play, monkeypatch):
    monkeypatch.setattr(gm, "ENOUGH", 99)  # three attempts without a summary
    who = play.born()
    step = lambda verdict: play.act(who, verdict, "A step.")
    start = lambda: play.act(who, "The first step.", kind="climb")
    bell = start()["you"]["climb"]["bell"]
    waiting = step("STILL")
    assert waiting["you"]["climb"]["event"] == 1
    item = waiting["you"]["items"][0]["name"]
    used = step(f"THROUGH | thing | My {item} stays wedged under the gate.")
    assert item not in {row["name"] for row in used["you"]["items"]}
    assert used["you"]["climb"]["strength"] == used["you"]["climb"]["hours"] == 3
    step("THROUGH | strength | I can stand here.")
    rested = step("REST")["you"]["climb"]
    assert (rested["event"], rested["strength"], rested["hours"]) == (3, 3, 2)
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: 1)
    for _ in range(3):
        seen = step("GAMBLE | Athletics | plain | safe | The lead.")
    assert seen["you"]["state"] == "" and seen["you"]["trial"] == "refused" and seen["gate"]
    assert start()["you"]["climb"]["bell"] > bell
    assert step("OUT")["you"]["trial"] == "refused"
    start()
    seen = step("GAMBLE | Athletics | plain | deadly | The lead.")
    assert seen["you"]["state"] == "dead" and [row["data"]["dc"] for row in seen["lines"] if row["kind"] == "roll"][-2:] == [13, 10]


def test_one_bell_draws_one_stair_but_each_climber_has_their_own_page(play, monkeypatch):
    monkeypatch.setattr(gm, "ENOUGH", 99)
    first = play.born()
    second = play.born(party=first["party"])
    world = play.game.world
    view = lambda who: play.game.view(who["party"], who["player"])
    start = lambda who: play._run(("Steps.",), lambda: play.game.play(who["party"], who["player"], "", "climb"))
    start(first)
    first["party"] = world.thing(first["player"])["data"]["party"]
    assert first["party"] != second["party"] and view(second)["gate"]
    assert any("bell is struck" in row["text"] for row in view(second)["lines"])
    start(second)
    a, b = (view(who)["you"]["climb"] for who in (first, second))
    assert all(a[key] == b[key] for key in ("bell", "events", "others"))
    play.act(first, "A secret about this step.", text="I wave.")
    there = view(second)
    assert there["lines"][-1]["text"].endswith(" waves.") and "secret about" not in str(there)
    assert there["you"]["climb"]["event"] == 1
    play.act(first, "Higher.", text="I wave.")
    afternoon = world.now
    assert there["lines"] == view(second)["lines"]
    for _ in range(2):
        play.act(second, "Over.")
    assert world.now == afternoon and view(second)["you"]["climb"]["event"] == 3


def test_each_land_tries_people_in_its_own_way(play):
    for key, places, sees in (
            ("steppe", ["The Horse Line", "The Drive", "The Ford", "The Tent of Grudges", "The Open Eye", "The Wheel Track"], lambda *_: ""),
            ("yamato", ["The Forty Paces"] * 2 + ["The Bellows", "The Skin Room", "The Shut Gate", "The Forty Paces"], lambda number, _: f"Of the forty who began, {['forty', 'thirty-one', 'twenty-two', 'sixteen', 'twelve', 'nine'][number]} are still in it."),
            ("jambudvipa", ["The Backs"] * 2 + ["The Pit of Questions"] * 3 + ["The Sleeping Hall"], lambda _, along: f"Your leaf asks: “{along}”"),
            ("steppe/nets", ["The Ends of the Ropes"] * 2 + ["The Belly of the Boat"] * 2 + ["The Shallow Run Home"] * 2, lambda *_: ""),
            ("ladder", ["The Crawl"] * 2 + ["The Drowned Hall", "The Let Rooms", "The Singing Gallery", "The Last Shaft"], lambda number, _: f"The oil in the lamp: {['full to the brim', 'down by a quarter', 'down to the half', 'one finger deep', 'a wet shine on the bottom', 'what is still in the wick'][number]}.")):
        who = play.born(land=key)
        seen = play.act(who, "It begins.", kind="climb")
        climb = play.game.world.thing(who["player"])["data"]["climb"]
        along, others = climb["along"], climb["others"]
        for number, place in enumerate(places):
            assert seen["place"]["name"] == place and sees(number, along) in seen["you"]["tells"] and along in play.asked[-1]
            assert len(others) == 3 and all(others[(number + step) % 3] in play.asked[-1] for step in (0, 1))  # one beside them, one ahead
            seen = play.act(who, "Outcome. Event.")
        assert seen["you"]["trial"] == "weighing"


def test_what_somebody_does_when_it_counts_makes_them_and_only_they_can_say_what_that_is(play, monkeypatch):
    monkeypatch.setattr(gm, "ENOUGH", 99)  # nothing is folded in this story
    monkeypatch.setattr(signs, "hour", lambda scene: (dao.WAYS["SHOW"][0], False))
    monkeypatch.setattr(dao, "tried", lambda scene: day[0])
    day = [""]  # what the day puts to the test
    who, world = disciple(play, attained={QI: 100})
    data, set_ = lambda: world.thing(who["player"])["data"], lambda **new: world.change(who["player"], data=data() | new)

    def deed(way, text, *judged):
        scene_is(play, who, 1)  # the answer that settles a matter
        unthreatened(world, who)
        return play.act(who, way, *judged, "It is done.", "TIME | 1 minute", text=text)

    play.act(who, "Rain.", "TIME | 1 minute", text="I look at the rain.")
    assert "deeds" not in data()  # it settled nothing
    deed("HOLD", "I bar the gate.")
    seen = deed("HOLD", "I stay on the step.")
    assert seen["nature"]["deeds"] == ["I stay on the step.", "I bar the gate."] and "calm" not in data()
    asked, _ = dao.four(gm.Scene(world, who["party"], who["player"]), 1, True, True)
    assert all(f"{way} | I ..." in asked for way in ("HOLD", "GIVE", "SHOW", "AWAY"))  # what they have been, the very opposite, and what goes with the hour
    seen = deed("HOLD", "I keep the key.")
    assert data()["calm"] == 1 and "what they have been all along" in play.asked[-2] and "Something in you comes to rest" in str(seen["lines"])
    seen = deed("GIVE", "I let them all in.")
    assert data()["unrest"] == ["I let them all in."] and "against everything they have been" in play.asked[-2] and "sleeps badly" in seen["nature"]["odds"]
    seen = deed("SHOW", "I hold up the lamp.", "Stealth | even | scratch | nobody | plain | to be seen in time")
    assert [line["data"]["edge"] for line in seen["lines"] if line["kind"] == "roll"] == ["advantage"]  # the hour is with them

    unthreatened(world, who)
    set_(unrest=["I let them all in."] * 4, calm=5)
    assert standing.breakthrough(gm.Scene(world, who["party"], who["player"]).actor, QI, False)["dc"] == 16
    with monkeypatch.context() as luck:
        luck.setattr(mortal.chance, "random", lambda: 0)
        seen = play.act(who, "Morning.", "TIME | 1 minute", kind="sleep")
    assert "could not stop: I let them all in." in play.asked[-2] and (data()["attained"][QI], len(data()["unrest"])) == (75, 2) and "went the wrong way" in str(seen["lines"]) and seen["you"]["hp"] < seen["you"]["max_hp"] and seen["scars"]["marks"][0]["grade"] == "slight"
    assert seen["nature"]["ripe"]
    unthreatened(world, who)
    seen = play.act(who, "Nothing.", "TIME | 1 minute", kind="know", text="I give everything away.")
    assert "This stands against it: I let them all in." in play.asked[-2] and not seen["nature"]["ripe"] and (data()["calm"], data()["unrest"][-1], len(data()["unrest"])) == (2, "I say of myself: I give everything away.", 3)
    set_(calm=4)
    seen = play.act(who, "CARRIED", "The step.", "TIME | 1 minute", kind="know", text="I am the one who stays.")
    assert "- I let them all in.\n" in play.asked[-3] and "bears it out, this above all: I bar the gate.; I stay on the step.; I keep the key." in play.asked[-2]
    assert seen["nature"]["words"] == "I am the one who stays." and seen["you"]["light"] == [{"name": "I am the one who stays", "from": "said it aloud, and it held", "die": "1d4"}] and seen["you"]["hp"] == seen["you"]["max_hp"] and gathered(seen) > 75 and not seen["nature"]["odds"] and not seen["scars"]["marks"]

    # The Way of which somebody has learned the most leads them, and between equals they choose
    leads = lambda seen: (seen["way"]["name"], seen["way"]["even"])
    assert leads(seen) == ("Way of Air", ["Way of Ash"])
    assert leads(play.act(who, kind="lead", text="Way of Ash")) == ("Way of Ash", ["Way of Air"])
    assert leads(play.act(who, kind="lead", text="Way of Air")) == ("Way of Air", ["Way of Ash"])
    with monkeypatch.context() as luck:
        luck.setattr(mortal.chance, "randint", lambda low, high: high)
        seen = play.act(who, "It comes.", "TIME | 1 minute", kind="practise", text=f"{seen['arts']['open'][1]['name']}=")
    assert leads(seen) == ("Way of Ash", []) and "The Way of Ash leads" in str(seen["lines"])
    assert dao.leads({"data": {"aspect": "Way of Ash"}, "body": {"learned": {"tianxia.aspect.ash": 2, "tianxia.aspect.sect_stewardship": 4}}}) == "Way of Ash"  # a craft never does
    unthreatened(world, who)

    day[0] = "GIVE"  # a day with the very opposite of them in it asks them for just that
    scene = gm.Scene(world, who["party"], who["player"])
    scene.party["data"].pop("behind", None)
    assert "nobody there knows of: I am the one who stays. What is easy here, and pays, is the very opposite: somebody who opens up to the others" in pace._turn(scene, "")
    deed("HOLD", "I do not open.")
    assert data()["calm"] == 2  # twice as much as on another day
    monkeypatch.setattr(mind, "LEAN", 99)
    assert mind.HOW[mind.toward(scene, None)].startswith("refuse")  # people lean with the hour


def test_a_wanderer_begins_on_the_road_with_qi_of_their_own(play):
    game, land = play.game, mortal.region("empire")
    who = play._run(("The tow road.", "TIME | 1 minute"), lambda: game.begin({**slip.drawn(game.world, "empire"), "start": "road"}))
    seen = game.view(who["party"], who["player"])
    assert all(dao.WAYS[way][1] in play.asked[0] for way in game.world.thing(who["player"])["data"]["lived"])  # what they did on the way decides what answers them
    assert (seen["you"]["trial"], seen["place"]["name"] in [*mortal.outside(land), *atlas.read("empire", "cities")]) == ("weighing", True) and seen["you"]["way"] in book.errands("empire", "ways")
    purse, seen = seen["you"]["coin"], play.ways(who)
    aspect = seen["offer"]["ways"][0]["name"]
    kit = seen["offer"]["kits"]["Qi Cultivation"]["option_b"].split("; ")[-1].split()
    place = seen["place"]
    seen = play.act(who, "You remember.", "TIME | 1 hour\nGO | Baizha\nCOIN | you | +50 SP | found", kind="vow", text=vow(seen, aspect, "Qi Cultivation", "option_b"))
    assert "\n\n◇ " not in next(line["text"] for line in reversed(seen["lines"]) if line["kind"] == "gm") and (seen["you"]["trial"], seen["you"]["level"], seen["you"]["coin"]) == ("sectless", 1, purse + mortal.COINS[kit[1]] * int(kit[0]))
    assert seen["place"] == place and "remembers that waking" in play.asked[-2]


def test_whoever_wants_no_sect_wakes_in_a_far_town_and_lives_off_work(play, monkeypatch):
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    monkeypatch.setattr(gm, "ENOUGH", 99)  # nothing is folded in this story
    world, life = play.game.world, {**slip.drawn(play.game.world, "empire"), "start": "town"}
    who = play._run(("An inn.", "TIME | 5 minutes"), lambda: play.game.begin(life))
    first, second, _ = play.game.view(who["party"], who["player"])["standing"]["board"]
    scene = gm.Scene(world, who["party"], who["player"])
    assert life["against"] in play.asked[0] and f"{first['title']}, at {first['place']}, with {first['who']}" in play.asked[0] and "No errand or interruption" in play.asked[0]  # the first evening is their own, with word of a way that they can take
    town = scene.city["title"]  # any but the sect's, which is too far away to take its trial after all
    assert first["title"] in book.errands("town", "ways") and world.town(world.named(first["who"], "person")["place"]) == scene.place["id"] and not pace.climbs(scene, "I climb after all.", lambda *_: "BEGINS")
    way = dict(title="Lie down among the graves", place="Burial ground", who="Old Li", about="The grass has lived on it for a long time.")
    choices = {way["title"]: standing._way("errand", way)}
    assert not standing._means("I tap my drum to keep time.", None, choices)
    assert not standing._means("I ask Old Li for directions to the burial ground.", None, choices)
    assert standing._means("I lie down among the graves.", lambda *_: way["title"], choices) == ("errand", way["title"])
    for way, last in ((first, "LEFT | was afraid"), (second, "")):
        seen = play.act(who, "It begins.", "TIME | 1 hour", kind="errand", text=way["title"])
        assert (seen["standing"]["errand"]["mate"], seen["place"]["name"]) == (way["who"], way["place"])
        if last:
            play.act(who, "It goes on.", "TIME | 1 hour\n" + last)
            seen = play.act(who, "Nothing moves.", "TIME | 1 hour", text=f"I {way['title']} once more.")
            assert any("shut to them for good" in asked for asked in play.asked[-3:])  # whoever does it again is told of that, and is not taken to another one
            assert (seen["you"]["trial"], seen["standing"]["errand"]) == ("refused", None) and way["title"] not in str(seen["standing"]["board"])
            continue
        play.act(who, "It goes on.", "TIME | 1 hour")
        play.act(who, "It goes on.", "TIME | 1 hour")
        one = world.thing(who["player"])
        with world.saving():
            world.change(one["id"], data={**one["data"], "hurt": world.bodies.of(one)["hp"] - 1})
        with monkeypatch.context() as luck:
            luck.setattr(mortal.chance, "randint", lambda low, high: low)
            seen = play.act(who, "Constitution | hard | scratch | nobody | plain | to stay awake", "You go down.", "TIME | 1 hour\nHEAL | you | a thumb on the wound")
        assert "dying" not in world.thing(one["id"])["data"] and seen["standing"]["errand"]  # saved at once, but how it ends is still to be told
        assert play.act(who, "It is over.", "Heat.", "TIME | 1 hour")["you"]["trial"] == "weighing"
    seen = play.ways(who)
    aspect = seen["offer"]["ways"][0]["name"]
    purse, kit = seen["you"]["coin"], seen["offer"]["kits"]["Qi Cultivation"]["option_b"].split("; ")[-1]
    assert play.act(who, OSError(), kind="vow", text=vow(seen, aspect, "Qi Cultivation", "option_b"))["offer"] is None  # it is done, and nobody has told it
    seen = play.act(who, "Heat, and nine merit.", "TIME | 1 hour", text="I look at my hands.")
    assert second["who"] in play.asked[-2] and "I look at my hands." in play.asked[-2] and "untold" not in world.thing(who["party"])["data"] and (seen["you"]["trial"], seen["you"]["level"]) == ("sectless", 1)
    coin = seen["you"]["coin"]
    assert coin == purse + mortal.COINS[kit.split()[1]] * int(kit.split()[0])
    job = play.act(who, "Rain.", "TIME | 1 hour")["standing"]["board"][0]
    play.act(who, "The way there.", "TIME | 1 hour", kind="errand", text=job["title"])
    play.act(who, "It comes out.", "TIME | 1 hour")
    play.act(who, "It comes to a head.", "TIME | 1 hour")
    seen = play.act(who, "It is over.", "Paid, and nine merit.", "TIME | 1 hour")
    assert seen["place"]["name"] == town and seen["you"]["coin"] == coin + int(job["pay"].split()[0]) * 100
    assert seen["standing"]["heat"] == job["danger"]
    monkeypatch.setattr(standing, "HUNTED", 0.001)
    play.act(who, "A green cap.", "TIME | 5 minutes")
    assert "cultivates without papers. This passage brings" in play.asked[-2]


def test_a_method_for_several_paths_shares_out_what_is_gathered_by_its_own_rule():
    qi, body = "Qi Cultivation", "Body Refining"

    def walks(method, **data):
        return {"id": 1, "data": {"path": qi, **data}, "body": {"level": 3, "method": dao.methods()[method]["name"], "paths": {qi: {"level": 3}, body: {"level": 1}}}}

    said = lambda one, points: standing.gain(one, points)[0]["text"]
    assert [standing.need(walks(method), body) for method in ("METHOD-001", "METHOD-103", "METHOD-127")] == [300, 900, 1500]  # for one path, for two, for three
    assert said(walks("METHOD-103"), 1000) == f"+1000 attainment: 999 in {qi}, 1 in {body}"  # theirs to choose, and none is left with nothing
    one = walks("METHOD-103", works=body)
    assert said(one, 1000) == f"+1000 attainment: 900 in {body}, 100 in {qi}" and standing.ripe(one) == body  # what is too much for one goes to the other
    one["data"].update(open=1, opened=qi)
    assert standing.ripe(one) == qi  # a realm that has opened is that path's, whichever they work on since
    one = walks("METHOD-108")
    assert said(one, 500) == f"+500 attainment: 1 in {qi}, 499 in {body}"  # they rise together, so the lowest comes first


def test_heaven_tries_whoever_reaches_a_new_realm_with_what_they_have_done(play, monkeypatch):
    monkeypatch.setattr(gm, "ENOUGH", 99)  # no summary in between
    who, world = disciple(play, coin=900)
    me, mine = world.thing(who["player"]), next(iter(world.bodies.kept.values()))
    mine["level"], art, falls = 4, mine["open"][0], lambda way: monkeypatch.setattr(mortal.chance, "randint", lambda low, high: high if way else low)
    data, told = lambda: world.thing(who["player"])["data"], ("Done.", "TIME | 1 minute")
    with world.saving():
        world.add("promise", "you to Ma Wen", "Bring the lamp back", state="broken", holder=me["id"])
        world.feels(world.add("person", "Ma Wen", "A porter.", region="empire"), me["id"], -3, "They let the cart roll.")

    def storm():
        with world.saving():
            world.change(who["player"], data={**data(), "attained": {QI: 3800}, "hurt": 0})
        falls(True)
        seen = play.act(who, "The wall gives.", "It comes.", "TIME | 1 minute", kind="rise", text="mat | ")
        assert (seen["you"]["storm"]["part"], seen["you"]["level"]) == (1, 4)
        return seen["you"]["storm"]

    def answers(way, *said, text="I stand."):
        falls(way)
        return play.act(who, *said, "TIME | 1 minute", text=text)

    storm()  # nothing was made ready, and no answer holds
    answers(False, "It burns.", "It says: the lamp.")
    assert "Bring the lamp back" in play.asked[-2] and "is held against" in play.asked[-2]
    answers(False, "It burns.", "It has your face.", text="I never swore anything.")
    assert dao.aspects()["Way of Air"]["shadow"] in play.asked[-2] and "whole force of the storm" in play.asked[-2]
    seen = answers(False, "It goes through you.", text="Who are you?")
    held = next(mark for mark in seen["scars"]["marks"] if mark["holds"])
    assert "storm" not in seen["you"] and "open" not in seen["you"] and (gathered(seen), [one["die"] for one in seen["you"]["light"]], seen["scars"]["gifts"]) == (3800, ["1d8"], []) and {mark["grade"] for mark in seen["scars"]["marks"]} == {"grave", "scar"}
    assert not seen["standing"]["ripe"] and seen["scars"]["shuts"] == held["name"] and held["feels"] in play.asked[-2]  # what the storm has opened does not settle
    began = world.now
    falls(True)
    for _ in range(3):
        seen = play.act(who, *told, kind="treat", text=held["name"])
    assert world.now >= began + (7 + 3 + 1) * 1440 and (seen["you"]["open"], len(seen["scars"]["gifts"]), [one["die"] for one in seen["you"]["light"]]) == (2, 1, ["1d8", "1d4"])
    seen = play.act(who, "It settles.", "TIME | 1 minute", kind="settle", text=f"{art}= |  |  |  | Sword Bones |  |  | ")
    assert seen["you"]["level"] == 5 and seen["arts"]["foundation"]["name"] == "Sword Bones" and "the Sword Bones. It is calm." in play.asked[-2] and "open" not in seen["you"]

    mine["level"] = 4
    with world.saving():
        world.change(who["player"], data={**data(), "marks": [], "boons": [], "attained": {QI: 3800}})
        world.feels(hu := world.add("person", "Old Hu", "A cook.", place=(there := world.thing(who["player"])["place"]), region="empire"), me["id"], 4, "They carried him home.")
    for how in ("guard", "ward", "read"):
        play.act(who, *told, kind="ready", text=how)
    assert "Bring the lamp back" in play.asked[-2] and {*data()["ready"]} == {"guard", "ward", "read"}
    with world.saving():
        world.change(hu, place=world.add("place", "The Kitchens", "", place=world.town(there), region="empire"))
        world.change(hu, state="dead")
    assert "has died since" in str(play.game.view(who["party"], who["player"])["standing"]["ripe"]["readies"])
    with world.saving():
        world.change(hu, state="")
    trying = storm()
    assert "ready" not in data() and trying["guard"]["name"] == "Old Hu" and trying["dc"] == 11 and world.thing(hu)["place"] == there  # it breaks, and he comes
    answers(False, "MET Cultivation", "He falls.", "It says: the lamp.")
    assert "Old Hu, who has stood guard until now, steps in" in play.asked[-3] and (data()["storm"]["won"], data()["storm"]["lost"], data()["hurt"]) == (0, 0, 0)
    answers(False, "It burns.", "It has your face.", text="I never swore anything.")
    answers(True, "OWNED", "It bows.", "Fire.", text="You are me.")
    dear = next(item["name"] for item in seen["you"]["items"] if "treasure" in item)
    seen = answers(True, "PAID", "It goes.", "It waits.", text=f"Take the {dear}, then.")
    assert dear not in [item["name"] for item in seen["you"]["items"]] and data()["storm"]["won"] == 2
    seen = answers(True, "MET Athletics", "It breaks.", "The sky clears.")
    edges = [line["data"]["edge"] for line in seen["lines"] if line["kind"] == "roll" and "storm" in str(line["data"].get("stake")) + "storm" * ("lets go" in line["text"])]
    assert edges[-5:] == ["advantage", "disadvantage", "advantage", "", ""] and seen["you"]["open"] == 1 and len(seen["scars"]["gifts"]) == 1 and not seen["scars"]["marks"]
    with world.saving():
        world.change(who["player"], data={**data(), "attained": {QI: 2850}})  # a night in which qi went wrong
    assert play.game.view(who["party"], who["player"])["standing"]["ripe"]


def test_a_foundation_shows_itself_and_is_proved_before_it_takes_its_form(play, monkeypatch):
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    monkeypatch.setattr(gm, "ENOUGH", 99)  # no summary in between
    assert all(forming._sign({"name": "Lin"}, body._foundation(key)) for key in body.foundation_mechanics.verified_foundation_records())  # every one in the book has its page
    monkeypatch.setattr(forming, "SHOWS", 1)  # whatever can show itself does
    monkeypatch.setattr(danger, "hunts", lambda *_: None)
    monkeypatch.setattr(danger, "presses", lambda *_: None)
    who, world = disciple(play, coin=900)
    mine, told, falls = next(iter(world.bodies.kept.values())), ("Done.", "TIME | 1 minute"), lambda die: monkeypatch.setattr(mortal.chance, "randint", lambda low, high: die if (low, high) == (1, 20) else low)
    does = lambda kind, text="": play.act(who, *told, kind=kind, text=text)
    assert not does("sleep")["forming"]["all"]  # nothing shows in whoever is new to it
    mine["level"] = 3
    first, alone = (seen := does("sleep"))["forming"]["all"][0], [line["who"] for line in seen["lines"] if "Something is forming" in line["text"]]
    assert alone == [who["player"]]  # a friend beside them reads nothing of it
    assert first["sign"] in play.asked[-2] and "Iron Oath Skin" not in str(first) + play.asked[-2] and len(does("sleep")["forming"]["all"]) == 1
    falls(1)
    seen = does("name")
    assert not seen["forming"]["all"][0]["ready"] and "Nobody knows it" in play.asked[-2] and not forming.meant(gm.Scene(world, who["party"], who["player"]), "")
    falls(20)
    [first] = does("name")["forming"]["all"]
    proof, other = first["proofs"]
    assert first["name"] == "Iron Oath Skin" and forming.texts()[1]["Iron Oath Skin"]["named"] in play.asked[-2] and "whoever comes along" in proof["about"].lower() + other["about"].lower()

    def tries(title, die):
        seen = does("errand", title)
        assert seen["standing"]["errand"]["own"]["head"] and "{" not in play.asked[-2] and seen["standing"]["errand"]["mate"] in seen["standing"]["errand"]["about"]
        falls(die)
        for more in ((), (), ("It is over.",)):
            seen = play.act(who, "Athletics | fair | scratch | nobody | plain | to hold on", told[0], *more, told[1])
        return seen

    seen = tries(proof["title"], 1)
    assert [left["title"] for left in seen["forming"]["all"][0]["proofs"]] == [other["title"]] and seen["standing"]["errand"] is None
    with monkeypatch.context() as there:
        there.setattr(atlas, "here", lambda scene: {"title": "Heiquan"})
        assert forming.proofs(gm.Scene(world, who["party"], who["player"]))[other["title"]]["place"] == f"{other['place']} of Heiquan"  # another town has another one
    seen = tries(other["title"], 20)
    assert seen["place"]["name"] == f"{other['place']} of Baizha"
    assert seen["forming"]["all"][0]["proved"] and gathered(seen) == 150 and "Iron Oath Skin" in play.asked[-3]
    assert [form["named"] for form in does("sleep")["forming"]["all"]] == [True, False]  # with one thing settled the next may come
    mine["level"] = 4
    with world.saving():
        world.change(who["player"], data=world.thing(who["player"])["data"] | {"open": 1, "opened": QI, "attained": {QI: 3800}})
    scene = gm.Scene(world, who["party"], who["player"])
    assert forming.storms(scene.actor) == forming.texts()[1]["Iron Oath Skin"]["storm"]
    seen, art = play.game.view(who["party"], who["player"]), mine["open"][0]
    assert [(form["name"], bool(form["crack"])) for form in seen["standing"]["ripe"]["foundations"]] == [("Iron Oath Skin", False), ("Weak Reed Tendons", True)]
    kept = world.thing(who["player"])["data"]
    seen = does("settle", f"{art}= |  |  |  | Weak Reed Tendons |  |  | ")
    crack = forming.texts()[1]["Weak Reed Tendons"]["crack"][0]
    assert [(mark["name"], mark["grade"]) for mark in seen["scars"]["marks"]] == [(crack, "notable")] and crack in play.asked[-2] and not seen["forming"]["all"]
    mine.update(level=4, open=[art])
    with world.saving():
        world.change(who["player"], data=kept | {"open": 0})
    assert [form["name"] for form in play.game.view(who["party"], who["player"])["standing"]["ripe"]["foundations"]] == ["Nine Red Gates Body", "Iron Oath Skin", "Weak Reed Tendons"]  # a great one, for whoever Heaven could not shake
    seen = does("settle", f"{art}= |  |  |  | Iron Oath Skin |  |  | ")
    assert seen["arts"]["foundation"]["name"] == "Iron Oath Skin" and not seen["scars"]["marks"]
    mine.update(level=20, open=[art])  # far above it the Way that leads them takes form in them, and the Foundation stays what it is
    with world.saving():
        world.change(who["player"], data=kept | {"open": 0, "attained": {QI: standing.thresholds()[20]}})
    [body_of_it] = [gift for gift in heights._given(dao.leads(gm.Scene(world, who["party"], who["player"]).actor)).values() if gift["name"] == "Dao Body"]
    seen = play.game.view(who["party"], who["player"])
    assert (seen["standing"]["ripe"]["form"]["realm"], seen["standing"]["ripe"]["form"]["gift"], seen["heights"]) == ("Void Realm", body_of_it, [])
    seen = does("settle", f"{art}= |  |  |  |  |  | core=stable | High Art")
    assert (seen["you"]["level"], seen["heights"], seen["arts"]["foundation"]["name"], mine["level"]) == (21, [body_of_it], "Iron Oath Skin", 21)
    assert (world.bodies.shapes, world.bodies.raised) == ("core=stable", "High Art") and body_of_it["about"] in play.asked[-2] and heights.seen(21) in play.asked[-2]
    scene, sheets = gm.Scene(world, who["party"], who["player"]), []
    assert "Rusted Oath" in str(scars.leave(scene.actor, "gate", 3)) and [mark["treats"] for mark in scene.actor["data"]["marks"][1:]] == ["Oil. Rub it in."]  # what is grave goes through to it
    for _ in range(2):
        scene.actor["data"]["lived"] = {"HOLD": 3}
        body.Bodies.bears(SimpleNamespace(table=SimpleNamespace(strain_foundation=lambda *told: sheets.append(told), live_by=lambda *told, **by: sheets.append(told + (by,)))), scene.actor, [])
    assert sheets == [(scene.actor["data"]["project"], True), (scene.actor["data"]["project"], {"nature": "gen", "lead": dao.every()[dao.leads(scene.actor)]["record"]})]  # and its powers are silent in a fight, too, where the computer plays them as they have lived
    with world.saving():
        scene.keep()
    assert play.game.view(who["party"], who["player"])["arts"]["foundation"]["silent"] == "Rusted Oath"
    does("treat", "Rusted Oath")
    assert "Iron Answer" not in play.asked[-2] and does("treat", "Rusted Oath")["arts"]["foundation"]["silent"] == "" and "Iron Answer" in play.asked[-2]


def test_a_soul_from_the_foundation_realm_wakes_in_another_body_and_finds_what_it_hid(play, monkeypatch):
    who, world = disciple(play, dao="You count what others drop.", light=[{"name": "A Cup Still Warm", "from": "lost Old Hu", "die": "1d6"}], coin=700)
    name, told = world.thing(who["player"])["name"], ("Done.", "TIME | 1 minute")
    lamp = next(item["id"] for item in play.game.view(who["party"], who["player"])["you"]["items"])
    with world.saving():
        world.feels(world.add("person", "Ma Wen", "A porter.", region="empire"), who["player"], 4, "They carried him home.")
        world.happened(f"{name} sold the wet grain as dry.", place=world.thing(who["player"])["place"], region="empire", about=[who["player"]])
    next(iter(world.bodies.kept.values()))["level"] = 5
    seen = play.act(who, *told, kind="inscribe", text="")
    tablet = next(item["id"] for item in seen["you"]["items"] if "jade tablet" in item["name"])
    seen = play.act(who, *told, kind="hide", text=f"{lamp},{tablet} | 3 | under the third stone")
    assert seen["you"]["coin"] == 400 and seen["soul"]["hidden"][0]["here"] and not {lamp, tablet} & {item["id"] for item in seen["you"]["items"]}
    with world.saving():
        scene = gm.Scene(world, who["party"], who["player"])
        scene.dies(scene.actor, "a fall from the terrace")
    assert play.game.lives()[0]["returns"] and play.game.view(who["party"], who["player"])["soul"]["returns"]

    new = play.born("The terrace. Cold hands.", "A cloth is lifted.", "TIME | 5 minutes", past=who["player"])
    asked, seen = "\n".join(play.asked[-3:]), play.game.view(new["party"], new["player"])
    assert all(each in asked for each in ("a fall from the terrace", "You count what others drop.", "They carried him home", "sold the wet grain", "under the third stone"))
    assert (seen["you"]["level"], seen["you"]["light"][0]["name"], seen["soul"]["past"]["name"]) == (0, "A Cup Still Warm", name) and not seen["soul"]["hidden"][0]["here"]
    assert "Ma Wen" not in str(seen["you"]) and not play.game.view(who["party"], who["player"])["soul"]["returns"]
    seen = play.act(new, "You wake.", "TIME | 1 minute", kind="sleep")
    assert "In the night they were " + name in play.asked[-2]

    with world.saving():
        life = world.thing(new["player"])["data"] | {"trial": "disciple", "path": "Qi Cultivation", "aspect": "Way of Air", "house": sect.enters(world)}
        world.change(new["player"], data=life | {"project": world.bodies.build({"name": "New", "data": life})})
    seen = play.act(new, "Stones.", "TIME | 5 minutes\nGO | Disciples' Terrace")
    assert not play.act(new, *told, text="I look at the sky.")["soul"]["tablets"]
    seen = play.act(new, "YES", *told, text="I lift the third stone.")
    assert "I lift the third stone." in play.asked[-2] and "hid something on" in play.asked[-2]
    assert {lamp, tablet} <= {item["id"] for item in seen["you"]["items"]} and seen["you"]["coin"] >= 300 and not seen["soul"]["hidden"]
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: low)
    seen = play.act(new, *told, kind="tablet", text=str(tablet))
    assert gathered(seen) == 5 and "their own voice" in play.asked[-2] and seen["soul"]["tablets"][0]["dice"] == "10d100"


def test_what_somebody_has_lived_through_is_understood_by_cultivating_and_carries_them_up(play, monkeypatch):
    who, world = disciple(play, merit=60)
    scene = lambda: gm.Scene(world, who["party"], who["player"])
    dice = lambda high: monkeypatch.setattr(mortal.chance, "randint", lambda low, most: most if high else low)

    def lives(*through, **more):
        with world.saving():
            now = scene()
            for what in through:
                what(now.actor)
            now.actor["data"].update(sat=0, **more)
            now.keep()
            unthreatened(world, who)

    sits = lambda *answers, text: play.act(who, *answers, "It gathers.", "TIME | 1 minute", kind="cultivate", text=text)
    lives(lambda one: insight.beaten(one, 0, "a drunk"), lambda one: insight.beaten(one, 1, "Han Bo"), lambda one: insight.beaten(one, 4, "Old Ox"), lambda one: insight.beaten(one, 2, "Kuang Ren"), lambda one: insight.dying(one, "the Salt Stair"))
    seen = play.game.view(who["party"], who["player"])
    assert [(one["key"], one["what"], one["die"], one["takes"]) for one in seen["sits"]["mulls"]] == [("win 1", "beat Old Ox", "1d8", 16), ("dying 0", "lay dying at the Salt Stair", "1d6", 8)]  # what there was most in, and of each thing only one

    dice(True)
    seen = sits(text="6 | dying 0 | ")
    assert (seen["sits"]["left"], seen["sits"]["mulls"][0]["sat"], gathered(seen)) == (4, 6, 6) and "lay dying at the Salt Stair. It has not come together yet" in play.asked[-2]
    dice(False)
    assert play.act(who, "YES", "It gathers.", "TIME | 1 minute", text="I cultivate for four hours and think of the Salt Stair")["sits"]["mulls"][0]["sat"] == 4 and "It was nearly there" in play.asked[-2]  # half of it has to be gone over again
    lives()
    dice(True)
    seen = sits("Cold Water Over Stone", text="4 | dying 0 | chamber")
    assert (gathered(seen), seen["standing"]["merit"], seen["place"]["name"]) == (10 + 8, 35, "The Spirit Chambers")  # twice as much in a chamber that is paid for
    assert seen["you"]["light"] == [{"name": "Cold Water Over Stone", "from": "lay dying at the Salt Stair", "die": "1d6"}] and "they call it \"Cold Water Over Stone\"" in play.asked[-2]
    lives(lambda one: insight.dying(one, "the Reed Gate"))
    assert [one["key"] for one in play.game.view(who["party"], who["player"])["sits"]["mulls"]] == ["win 1"]  # nobody understands the same thing twice

    up = lambda calm: standing.breakthrough(scene().actor, QI, calm)
    assert (up(False)["dice"], up(True)["dice"], up(True)["edge"], up(False)["bonus"] - standing._bonus(scene().actor, QI)) == ([20], [20, 20], "advantage", 6)
    lives(marks=[{**next(mark for mark in scars.every()["gate"] if mark["kind"] == "deviation" and "Breakthrough" in mark["touches"]), "from": "gate", "weight": 2, "most": 2}])
    assert (up(False)["edge"], up(True)["edge"], up(False)["bonus"] - standing._bonus(scene().actor, QI), mortal.off(scene().actor, "Breakthrough")) == ("disadvantage", "", 6, 0)
    assert play.game.view(who["party"], who["player"])["scars"]["marks"][0]["takes"] == "the worse of two rolls for a breakthrough"
    for gate, stays in ((False, 0), (True, 1)):  # before a new realm there is no fall that leaves nothing
        lives(marks=[], attained={QI: 300})
        assert [mark["type"] for mark in standing._thrown(scene().actor, QI, 1, gate)[1]] == ["done"] + ["odds"] * stays

    with world.saving():  # where nobody keeps watch, somebody may come too near
        place = world.add("place", "The Burnt Mill", "", region="empire")
        world.change(who["party"], place=place)
        world.change(who["player"], place=place)
    lives(marks=[])
    monkeypatch.setattr(standing, "home", lambda _: False)
    dice(False)
    before = gathered(play.game.view(who["party"], who["player"]))
    seen = sits(text="3 | | ")
    assert (seen["sits"]["left"], gathered(seen), seen["sits"]["mulls"][0]["sat"]) == (9, before, 0) and "came too near" in play.asked[-2]


def test_a_core_forms_in_somebody_who_should_have_died_and_in_hardly_anybody_else(play, monkeypatch):
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    monkeypatch.setattr(gm, "ENOUGH", 99)  # nothing is folded in this story
    who, world = disciple(play, attained={QI: 300}, hurt=0)
    faces = []  # what the next d20 show; every other die shows its lowest
    monkeypatch.setattr(mortal.chance, "randint", lambda low, most: faces.pop(0) if most == 20 and faces else low)
    data, name = lambda: world.thing(who["player"])["data"], world.thing(who["player"])["name"]

    def ready(**more):
        with world.saving():
            world.change(who["player"], data={**{key: value for key, value in data().items() if key not in ("dying", "marks")}, "attained": {QI: 300}, "hurt": 0, "light": [], **more})
            unthreatened(world, who)

    fails = lambda *answers: play.act(who, *answers, "The wall stands.", "TIME | 1 minute", kind="rise", text="mat | ")
    faces[:] = [1, 2]
    assert not fails()["core"]  # the worst of throws is still not enough by itself
    ready()
    faces[:] = [2]
    assert not fails()["core"] and not faces
    ready()
    faces[:] = [1, 1]
    seen = fails("the last ember of the stove at home | flame.mend")
    assert (seen["core"]["kind"], seen["core"]["name"], seen["you"]["hp"], play.game.world.bodies.cores[name]) == ("Demonic Core", "Kiln Lung", 1, "flame.mend") and "the last ember of the stove at home" in seen["core"]["from"]
    assert "went as wrong as it can" in play.asked[-2] and "the last ember of the stove at home" in play.asked[-2] and "Demonic Core" not in play.asked[-2]

    falls = lambda *said: play.act(who, "Constitution | fair | death | nobody | plain | to hold the beam", *said, "The roof comes down.", "TIME | 1 minute", text="I hold the beam until the boy is out.")
    ready(hurt=seen["you"]["max_hp"] - 1)
    faces[:] = [1]
    falls()
    assert data()["dying"] and "gave" not in data() and "carries a Demonic Core" in play.asked[-2]
    gave = f"{name} held the beam until the boy was out."
    ready(hurt=seen["you"]["max_hp"] - 1)
    faces[:] = [1, 19]
    seen = falls(f"YES {gave}")
    assert data()["dying"] and data()["gave"] == gave and seen["core"]["kind"] == "Demonic Core"
    ready()
    faces[:] = [2, 20]
    seen = fails("ward.wall")
    assert (seen["core"]["kind"], seen["core"]["from"], seen["you"]["hp"]) == ("Tennin Core", gave, 1) and "gave" not in data() and gave in play.asked[-2] and "turns inside out" in play.asked[-2]
    ready()
    faces[:] = [1, 1]
    assert fails()["core"]["kind"] == "Tennin Core"  # nobody has two

    ready(core={}, hurt=seen["you"]["max_hp"] - 1)
    faces[:] = [1, 20]
    seen = falls(f"YES {gave}", "ward.wall")
    assert (seen["core"]["kind"], seen["you"]["hp"]) == ("Tennin Core", 1) and "dying" not in data() and "It should have been the end" in play.asked[-2] and "goes down, bleeding" not in play.asked[-2]

    ready(core={})
    with world.saving():
        world.add("person", "Kuang Ren", "An outer disciple.", place=world.thing(who["player"])["place"], region="empire", data={"level": 2})
    world.bodies.goes = {"won": 1}
    monkeypatch.setattr(mind, "does", lambda *_: 3)  # who walks away from whoever lies there
    play.act(who, "BLOWS", "Answer: me | Kuang Ren | blood", "Kuang Ren turns.", "TIME | 1 minute", text="I run at Kuang Ren until the boy is away.")
    faces[:] = [20]
    seen = play.act(who, f"YES {gave}", "ward.wall", "The boy is away.", "TIME | 1 minute", kind="fight", text="")
    assert (seen["core"]["kind"], seen["you"]["hp"]) == ("Tennin Core", 1) and "dying" not in data()  # a fight that is lost in earnest is no different
