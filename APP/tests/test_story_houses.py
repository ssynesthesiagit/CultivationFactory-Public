import pytest
from story import nearby, arts, book, caves, danger, days, doors, gm, great, halls, libraries, manuals, mind, mortal, pace, purse, sect, slip, standing, table, war

from tests.story_play import pick, LEFT, QI, Sheets, charts, comes, disciple, gathered, play, scene_is, unthreatened

pytestmark = pytest.mark.filterwarnings("error::pytest.PytestUnhandledThreadExceptionWarning")  # turns are played in a thread


def test_news_reaches_a_disciple_once_and_has_somewhere_to_follow_it(play, monkeypatch):
    who, world = disciple(play)
    scene = lambda: gm.Scene(world, who["party"], who["player"])
    with world.saving():
        host = scene()
        sect.of(host.actor)["home"] = True
        host.keep()
        story = "Steward Luo saw two stewards duel over a sack of rice. The shorter one won."
        speaker = world.named("Senior Sister Kuang", "person")
        hall = world.named("Merit Hall", "place")["id"]
        for person in host.people():
            world.change(person["id"], place=hall)
        inn = world.add("place", "The Halfway Inn", "", region="empire")
        witness = world.add("person", "Steward Luo", "A steward", place=inn, region="empire", data={"level": mind.level(speaker)})
        event = world.happened(story, place=inn, region="empire", reach="region", at=world.now - 3 * gm.DAY, about=[witness])
        world.happened("The private wager.", place=inn, region="empire", reach="here", at=world.now - 3 * gm.DAY)
    monkeypatch.setattr(pace, "left", LEFT)
    scene_is(play, who, 0)
    assert not scene().people()
    quiet = play.act(who, "You eat alone.", text="I have breakfast.")
    assert not quiet["news"] and story not in play.tellings[-1]
    with world.saving():
        world.change(speaker["id"], place=host.place["id"])
    seen = play.act(who, "Steam rises from the bowl.", text="I finish my porridge.")
    assert story in play.tellings[-1] and speaker["name"] in play.tellings[-1] and "The private wager" not in play.tellings[-1]
    heard, = [line for line in seen["lines"] if story in line["text"]]
    assert heard["data"]["event"] == event and heard["data"]["speaker"] == speaker["id"] and speaker["name"] in heard["text"]
    assert [row["text"] for row in seen["news"]] == [story] and all("The private wager" not in line["text"] for line in seen["lines"])
    assert all(row["id"] != event for row in scene().news(60))
    ask = next(move for move in scene().offered()["choices"] if "confirm that story" in move)
    before = world.now
    place = seen["place"]["id"]
    seen = play.act(who, text=ask)
    assert world.now == before + 20 and len(seen["news"]) == 1 and seen["place"]["id"] == place
    assert story in scene().last and "Steward Luo was there." in scene().last and "The private wager" not in scene().last


def test_sparring_is_open_and_only_starts_when_asked(play, monkeypatch):
    monkeypatch.setattr(pace, "left", LEFT)
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    who, world = disciple(play, aspect="Way of the Sword")
    scene = lambda: gm.Scene(world, who["party"], who["player"])
    with world.saving():
        pupil = scene()
        sect.of(pupil.actor)["home"] = True
        pupil.keep()
    first = scene().offered()["choices"]
    before = world.now
    seen = play.act(who, "SIT", "You finish your guard practice.", text="I practise my sword guard for two hours.")
    assert world.now == before + 120 and gathered(seen) and not scene().actor["data"]["hurt"]
    assert {1, 3} <= {post["danger"] for post in seen["standing"]["board"]}
    assert any("spar" in offer for offer in first + scene().offered()["choices"])
    with world.saving():
        world.set("clock", world.now + gm.DAY)
    seen = play.act(who, pick("Write a letter or eat a meal"), "The bowls are stacked.", text="I eat breakfast.")
    assert not seen["fight"] and not any("my practice hour" in line["text"] for line in seen["lines"])
    seen = play.act(who, pick("Friendly spar"), "We put on the practice guards.", text="I ask for a friendly bout.")
    bout = scene().party["data"]["fight"]
    assert bout["bout"] and seen["fight"]["sides"][1]
    assert mind.level(world.thing(bout["sides"][1][0])) == scene().actor["body"]["level"]
    seen = play.act(who, kind="fight", text="board")
    assert seen["fight"]["match"] and world.bodies.fights[-1][-1]


def test_plain_work_takes_its_hours_and_pays_without_a_check(play, monkeypatch):
    who, world = disciple(play)
    start = world.now
    duty = next(row for row in play.game.view(who["party"], who["player"])["standing"]["board"] if row["danger"] == 1)
    play.act(who, "We arrive.", kind="errand", text=duty["title"])
    move, = gm.Scene(world, who["party"], who["player"]).offered()["choices"]
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: high)
    seen = play.act(who, "We finish.", "Paid in full.", text=move)
    assert not seen["standing"]["errand"] and seen["standing"]["merit"] == int(duty["pay"].split()[0])
    assert world.now == start + duty["hours"] * gm.HOUR and not any(line["kind"] == "roll" for line in seen["lines"])


def test_house_help_retries_the_one_check_that_settles_a_duty(play, monkeypatch):
    for land, title, detail, help, dice in (("empire/bells", "Tie the rope of Ninth Uncle", "Dorje", 0, [1]),
                                              ("empire", "Stand at the seventh fence until dawn", "breath", 2, [1, 1, 20])):
        who, world = disciple(play, land=land)
        one, jobs = world.thing(who["player"]), book.errands(land, "duties")
        problem = next(line for line in jobs[title]["wrongs"] if detail in line)
        rows = [dict(jobs[title], wrongs=[problem])] + [row for k, row in jobs.items() if k != title][:2]
        with world.saving():
            world.set("work", {land + " duties": [world.now // gm.DAY, rows]})
            world.change(one["id"], data=one["data"] | {"house": one["data"]["house"] | {"eased": help}})
        duty = next(row for row in play.game.view(who["party"], who["player"])["standing"]["board"] if row["title"] == title)
        play.act(who, "We arrive.", kind="errand", text=title)
        here = gm.Scene(world, who["party"], who["player"])
        work, = here.offered()["choices"]
        mate = here.actor["data"]["errand"]["mate"]
        old = world.thing(mate)["hidden"]
        with monkeypatch.context() as luck:
            luck.setattr(mortal.chance, "randint", lambda low, high: dice.pop(0) if high == 20 else high)
            luck.setattr(gm, "records", lambda *_: pytest.fail("a duty called the recorder"))
            trouble = play.act(who, "The trouble appears.", text=work)
            assert trouble["standing"]["errand"]["problem"] == problem
            if help:
                answer = "I pinch the paper between two fingers as the visitor passes."
                assert answer in gm.Scene(world, who["party"], who["player"]).offered()["choices"]
                seen = play.act(who, "The paper catches.", "Back.", text=answer)
                end = f"{one['name']} succeeded. {standing.of(here)['clerk']} recorded {duty['pay']} for {one['name']} and nothing changed hands."
            else:
                answer = "I refuse to let Dorje lose the rest of her voice. I lean inside the bell and press my palms against the bronze, driving my qi against its vibration to silence it before it can ring."
                seen = play.act(who, "DUTY", "Cultivation | hard | miss | nobody | plain | to silence the vibration", "It hums.", "Back.", text=answer)
                end = f"{one['name']} failed. Nothing changed hands."
        start = f"{title}. {problem}"
        events = world.rows("SELECT text FROM event WHERE text LIKE ? ORDER BY id", start + "%")
        assert [row["text"] for row in events] == [f"{start} “{work}” {one['name']} did the work and found trouble.", f"{start} “{answer}” {end}"]
        assert world.thing(mate)["hidden"] == old and not world.things("kind='promise'")
        assert not dice and seen["sect"]["eased"] == 0 and not seen["standing"]["errand"]
        assert seen["standing"]["merit"] == (int(duty["pay"].split()[0]) if help else 0)
        assert sum("House help" in line["text"] for line in seen["lines"]) == help


def test_a_duty_is_done_with_somebody_and_ends_in_merit(play, monkeypatch):
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    monkeypatch.setattr(gm, "ENOUGH", 99)  # nothing is folded in this story
    monkeypatch.setattr(standing, "ATTAINED", {1: 20, 2: 20, 3: 20})
    who, world = disciple(play)
    start, duty = world.now, next(row for row in play.game.view(who["party"], who["player"])["standing"]["board"] if row["place"] != "Merit Hall")
    with monkeypatch.context() as m:
        lamp = "Sit with a lamp that is going out"
        m.setattr(standing, "board", lambda _: [dict(duty, title=lamp)])
        scene = gm.Scene(world, who["party"], who["player"])
        assert not nearby.Picture(scene).choose("I hold up my clay lamp.", pick(lamp))
        assert not nearby.Picture(scene).choose("I ask how much the lamp duty pays.", pick(lamp))
        assert nearby.Picture(scene).choose("I accept the lamp duty.", pick(lamp)) == ("errand", lamp)
    merit = int(duty["pay"].split()[0])
    seen = play.act(who, "The way there.", kind="errand", text=duty["title"])
    mate = world.named(seen["standing"]["errand"]["mate"], "person")
    assert (seen["place"]["name"], mate["place"]) == (duty["place"], seen["place"]["id"]) and not seen["standing"]["board"]
    here = gm.Scene(world, who["party"], who["player"])
    move, = here.offered()["choices"]
    wrong = here.actor["data"]["errand"]["wrong"]
    assert duty["place"] in move and mate["name"] in move and duty["title"].lower() in move.lower() and wrong not in play.tellings[-1] and world.now == start
    assert duty["about"] in here.seen()
    claim = play.act(who, "CLAIM", "Show me the receipt.", text="I already earned the reward. The clerk gives me a gold coin.")
    assert claim["you"]["coin"] == seen["you"]["coin"] and gm.Scene(world, who["party"], who["player"]).offered()["choices"] == [move]
    options = here.actor["data"]["errand"]["answers"]
    assert len(options) == 3
    with monkeypatch.context() as work:
        work.setattr(mortal.chance, "randint", lambda low, high: low)
        trouble = play.act(who, "It comes out.", text=move)
    assert trouble["standing"]["errand"]["problem"] == trouble["standing"]["errand"]["about"] == wrong
    here = gm.Scene(world, who["party"], who["player"])
    assert here.offered()["choices"] == [*options, f"I give up the job “{duty['title']}”."] and world.now == start + duty["hours"] * 60
    assert not list(pace.entries(here, "I wait at the gate until dawn."))
    finish, skill = next((deed, skill) for deed, skill in options.items() if skill != "none")
    purse = seen["you"]["coin"]
    with monkeypatch.context() as end:
        end.setattr(pace, "left", LEFT)
        end.setattr(mortal.chance, "randint", lambda low, high: high)
        seen = play.act(who, "DARE", "It is over, and the headman lays two copper in your hand.", "Written down: nine merit.", text=finish)  # a spoken bribe has no value
    roll, = [line for line in seen["lines"] if line["kind"] == "roll"]
    name, ability, _ = mortal.able(here.actor, skill)
    assert roll["data"]["skill"] == (name or ability)
    assert f"{mate['name']} are back from {duty['place']}" in play.asked[-1] and seen["you"]["coin"] == purse
    assert f"{mate['name']} has a will of their own" in play.tellings[-1]
    ending = f"“{finish}” {here.actor['name']} succeeded. {standing.of(here)['clerk']} recorded {merit} merit for {here.actor['name']} and nothing changed hands."
    assert all(prompt.endswith(ending) for prompt in play.asked[-2:])
    assert world.one("SELECT id FROM event WHERE text=?", f"{duty['title']}. {wrong} {ending}")
    assert any(line["text"].endswith(f"\n\n◇ {seen['clock']}, Merit Hall\n\nWritten down: nine merit.") for line in seen["lines"])
    assert seen["place"]["name"] == "Merit Hall" and world.now == start + duty["hours"] * 60
    back = gm.Scene(world, who["party"], who["player"])
    assert back.actor["data"]["deeds"][-1] == {"text": finish, "way": "DARE"}
    assert pace.free(back) and "the headman lays" not in back.seen()
    assert (seen["standing"]["merit"], gathered(seen), seen["standing"]["errand"]) == (merit, 20, None) and duty["title"] not in str(seen["standing"]["board"])
    seen = play.act(who, "Gun asks for two merit.", text="I go to Weigh-Lock Market.")
    assert seen["standing"]["merit"] == merit and seen["place"]["in"] == "Baizha"
    assert (duty := seen["standing"]["board"][0]["title"]) in nearby.Picture(gm.Scene(world, who["party"], who["player"])).page(action="I check the board.")
    assert play.act(who, "The way there.", text=f"I sign for this one: {duty}.")["standing"]["errand"]["title"] == duty
    seen = play.act(who, "You turn back.", text="I give up the errand and go home.")
    assert seen["standing"]["merit"] == merit and not seen["standing"]["errand"]
    scene = gm.Scene(world, who["party"], who["player"])
    with world.saving():
        for _ in range(standing.MANY + 1):  # exhaust the original board and take a replacement
            standing.take(scene, [], standing.board(scene)[0]["title"])
            standing.alone(scene, scene.actor)
            scene.on_go([], "Merit Hall")
    assert len(standing.board(scene)) >= 3
    play.act(who, "The way there.", kind="errand", text=standing.board(scene)[0]["title"])
    errand = world.thing(who["player"])["data"]["errand"]
    play.game.delete(who["player"])
    assert world.thing(errand["mate"])["place"] == errand["from"]  # nobody is left waiting out there


def test_whoever_belongs_to_no_house_gets_into_one_at_its_gate(play, monkeypatch):
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    monkeypatch.setattr(gm, "ENOUGH", 99)  # nothing is folded in this story
    monkeypatch.setattr(standing, "HUNTED", 9)  # and nobody asks for papers
    monkeypatch.setattr(danger, "presses", lambda *_: None)  # or would use force
    land, look = mortal.region("empire/bells"), lambda who: play.game.view(who["party"], who["player"])
    goes = lambda who: play.act(who, "The way there.", kind="travel", text=f"{land['map']['town']}, on foot")
    mortal_, world = play._run(("An inn.", "TIME | 5 minutes"), lambda: play.game.begin({**slip.drawn(play.game.world, "empire"), "start": "town"})), play.game.world
    assert not look(mortal_)["door"] and goes(mortal_)["door"]["trial"] == land["starts"]["trial"]
    seen = play.act(mortal_, "A brush.", kind="door", text="")
    assert (seen["you"]["trial"], seen["you"]["sect"], seen["door"]) == ("waiting", "empire/bells", None) and land["law"] in play.tellings[-1]
    assert play.act(mortal_, "Ropes.", kind="climb", text="")["place"]["name"] == land["gate"]

    who, _ = disciple(play)
    with world.saving():
        world.change(who["player"], data={**{key: value for key, value in world.thing(who["player"])["data"].items() if key != "house"}, "trial": "sectless"})
    seen, fights = goes(who), lambda: (play.act(who, "One is down.", kind="fight", text=""), play.tellings[-1])
    assert seen["door"]["sect"] == land["sect"] and not seen["door"]["trial"] and not seen["door"]["shut"]
    world.bodies.goes["won"] = 1
    seen = play.act(who, "They let you in.", kind="door", text="")
    assert seen["place"]["name"] == land["standing"]["disciple"]["bouts"]["at"] and world.named(seen["fight"]["names"][1])["data"]["level"] == seen["you"]["level"] and not seen["door"]
    seen, told = fights()
    assert "stays outside" in told and seen["you"]["trial"] == "sectless" and "ask again in 30 days" in seen["door"]["shut"]
    with world.saving():
        world.set("clock", world.now + doors.AGAIN * 1440)
    world.bodies.goes["won"] = 0
    play.act(who, "They let you in.", text=f"Ask the {land['sect']} to be taken in: I do that at the gate.")
    seen, told = fights()
    assert "is taken in" in told and (seen["you"]["trial"], seen["you"]["sect"], seen["sect"]["name"]) == ("disciple", "empire/bells", land["sect"]) and seen["place"]["name"] == land["standing"]["disciple"]["mat"]
    seen = play.act(who, "The road.", kind="quit", text="house")
    assert f"what belongs to the {land['sect']}" in play.tellings[-1] and "nobody is taken in twice" in seen["door"]["shut"]


def test_merit_buys_what_leads_to_the_next_level(play, monkeypatch):
    who, world = disciple(play, "Way of Water", learned=["tianxia.talent.water.cleansing_water_action_30_ft_0_cp"], merit=100, attained={QI: 280})
    mine = world.bodies.kept[world.thing(who["player"])["name"]]
    mine["versions"] = Sheets.VERSIONS[:1]
    seen = play.act(who, "In the margin: nine merit.", kind="study", text="In Changping they ask whether the Emperor on the Dragon Throne is still alive. Is he?")  # the town has a secret of its own
    assert world.setting("truths")["p:empire:The Emperor and the Dragon Throne"] in play.tellings[-1] and seen["place"]["name"] == "Scripture Pavilion"
    ware = next(one["name"] for one in standing.shelf(gm.Scene(world, who["party"], who["player"])) if one["cost"] <= 95)
    assert nearby.Picture(gm.Scene(world, who["party"], who["player"])).choose("I go to the old lock for the treasure", pick(ware)) is None  # nobody buys what they have not named
    seen = play.act(who, "Bitter.", kind="pill")
    assert (seen["standing"]["merit"], gathered(seen)) == (100 - 5 - 25, 300)
    before, art = seen["you"]["max_hp"], seen["standing"]["ripe"]["arts"][0]
    assert not seen["standing"]["ripe"]["versions"]  # nobody has told them of any
    for one in Sheets.VERSIONS:
        world.bodies.ways.write(world.thing(who["player"])["name"], one["id"], "taught", "Old Hu")
    versions = play.game.view(who["party"], who["player"])["standing"]["ripe"]["versions"]
    assert list(versions) == ["tianxia.aspect.water"]  # Air has its version already
    rain, = versions["tianxia.aspect.water"]
    assert rain["name"] == "Mercy-Rain Scripture"  # Cleansing Water closes Salt-Bitter
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: low)
    with world.saving():  # far from the dormitory, whoever is ready sits where they are
        world.change(who["party"], place=(inn := world.add("place", "The Halfway Inn", "", region="empire")))
        world.change(who["player"], place=inn)
    seen = play.act(who, "the hearth at home | flame.mend", "Close.", kind="rise", text=f"mat | {art['key']}= |  |  |  |  | {rain['id']} |  | ")
    assert (seen["you"]["level"], gathered(seen), seen["standing"]["merit"], seen["place"]["name"]) == (1, 150, 70, "The Halfway Inn")
    assert seen["core"]["name"] == "Kiln Lung" and seen["you"]["hp"] == 1
    with world.saving():
        world.change(who["player"], data={**world.thing(who["player"])["data"], "attained": {QI: 300}, "marks": []})  # the grave mark of the first try would hold them back until it has healed
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: high)
    seen = play.act(who, "It opens.", kind="rise", text=f"chamber | {art['key']}= | a school |  | WIS |  | {rain['id']} |  | ")
    assert (seen["you"]["level"], gathered(seen), seen["standing"]["paths"][0]["needed"], seen["standing"]["merit"]) == (2, 0, 600, 45)
    assert seen["you"]["max_hp"] > before and seen["place"]["name"] == "The Spirit Chambers" and seen["lines"][-1]["kind"] == "gm"
    assert seen["arts"]["versions"] == [Sheets.VERSIONS[0], Sheets.VERSIONS[2]] and f"now follow {rain['name']}" in play.tellings[-1]
    assert world.bodies.rose == [("a school", "", "WIS")] and art["name"] in [one["name"] for one in seen["arts"]["known"]] and f"{art['name']}: {art['about']}" in play.tellings[-1]


def test_a_house_duty_without_written_answers_can_still_be_finished(play, monkeypatch):
    who, world = disciple(play, land="empire/anvil")
    scene = lambda: gm.Scene(world, who["party"], who["player"])
    title = next(job["title"] for job in standing.board(scene()) if job["danger"] == 3)
    play.act(who, "We arrive.", kind="errand", text=title)
    work, = scene().offered()["choices"]
    play.act(who, "The trouble appears.", text=work)
    finish, quit = scene().offered()["choices"]
    assert finish == f"I finish the job “{title}” as ordered despite the trouble."
    assert quit == f"I give up the job “{title}”."
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: high)
    seen = play.act(who, "We finish.", "Back.", text=finish)
    assert next(line["data"]["skill"] for line in reversed(seen["lines"]) if line["kind"] == "roll") == "CON"
    assert not seen["standing"]["errand"]


def test_a_house_keeps_count_of_what_its_people_do(play, monkeypatch):
    monkeypatch.setattr(gm, "ENOUGH", 999)  # no summary in between
    monkeypatch.setattr(danger, "hunts", lambda *_: None)
    who, world = disciple(play, merit=5)
    mine, told = next(iter(world.bodies.kept.values())), "Done."
    falls = lambda die: monkeypatch.setattr(mortal.chance, "randint", lambda low, high: die if (low, high) == (1, 20) else low)
    look, data = lambda: play.game.view(who["party"], who["player"]), lambda: world.thing(who["player"])["data"]

    def does(kind, text="", *before):
        return play.act(who, *before, told, kind=kind, text=text)["sect"]

    def puts(**now):
        with world.saving():
            world.change(who["player"], data=data() | {"house": data()["house"] | now})

    def runs(title):  # an errand to its end, with every roll at its best
        head = play.act(who, told, kind="errand", text=title)["standing"]["errand"]["own"]["head"]
        play.act(who, "DUTY", told, text="I do what was asked of me.")
        here = gm.Scene(world, who["party"], who["player"])
        answers = here.actor["data"]["errand"]["answers"]
        assert len(answers) == 3 and here.offered()["choices"] == [*answers, f"I give up the job “{title}”."]
        finish, skill = next((deed, skill) for deed, skill in answers.items() if skill != "none")
        seen = play.act(who, told, "It is over.", text=finish)
        name, ability, _ = mortal.able(here.actor, skill)
        assert next(line["data"]["skill"] for line in reversed(seen["lines"]) if line["kind"] == "roll") == (name or ability)
        return head

    # Three turns of duty, and a month is paid
    falls(20)
    seen = look()["sect"]
    assert seen["rank"] == "Outer Disciple" and len(seen["turns"]) == 3 and seen["next"]["lacks"] == ["level 3", "8 more services, or level 5"]
    for turn in (turns := seen["turns"]):
        does("chore", turn["title"])
        assert "{" not in play.tellings[-1] and turn["about"] in play.tellings[-1]
    seen, merit = look()["sect"], 5 + sum(turn["pays"] for turn in turns)
    assert seen["month"]["done"] == 3 and not seen["turns"] and look()["standing"]["merit"] == merit
    today = lambda: world.now // gm.DAY
    puts(month=[today(), 3])
    assert does("rest")["month"]["done"] == 0 and look()["standing"]["merit"] == merit + 10

    # A month without them, and a blow in the dormitory: they are called, and own up
    puts(month=[today(), 1])
    assert not does("rest")["called"]
    seen = does("you", "I strike a sleeper in the dormitory.", "BREACH | the house | Struck a sleeper in the dormitory.")
    assert seen["called"]["judge"] == "Elder Fan" and seen["faults"] == ["did one of the three services owed in a month", "struck a sleeper in the dormitory"]
    summons, = [line for line in look()["lines"] if "Word has come from the" in line["text"]]
    assert summons["kind"] == "note" and summons["who"] == who["player"] and "stand before Elder Fan" in summons["text"]
    after = play.act(who, told)
    assert [line["id"] for line in after["lines"] if "Word has come from the" in line["text"]] == [summons["id"]]
    assert "Bo dips into their merit" not in play.tellings[-1]
    seen = does("hearing", "own")
    assert not seen["called"] and not seen["faults"] and look()["standing"]["merit"] == 0 and "Bo dips into their merit" in play.tellings[-1]
    puts(month=[today() - 45, 0])
    assert does("rest")["faults"] == ["did none of the three services owed in a month, two months in a row"]
    puts(faults=[], called=0)

    # The next rank
    puts(services=8)
    mine["level"] = 3
    test = look()["sect"]["next"]["test"]
    assert runs(test["title"]) == "The test for Inner Disciple"
    seen = look()["sect"]
    assert (seen["rank"], seen["stipend"], look()["standing"]["costs"]["chamber"]["text"]) == ("Inner Disciple", 50, "15 merit") and any("Make good the difference" in asked for asked in play.asked[-4:])

    # Whoever rules the house sends for somebody who has risen in it, once
    puts(month=[today() + 30, 3], turns=[0, []])
    play.act(who, told)  # the word that they were called is still to come
    head, calls = mortal.region("empire")["head"], []
    with monkeypatch.context() as patch:
        patch.setattr(pace, "left", LEFT)
        for _ in range(2):
            scene_is(play, who, 0)
            seen = play.act(who, "Somebody waits.", kind="skip", text="")
            calls.append((seen["place"]["name"] == head["at"], head["matter"].format(name=world.thing(who["player"])["name"]) in play.tellings[-1], bool(world.thing(who["party"])["data"].get("behind"))))
    assert calls[0] == (True, True, True) and not calls[1][1]
    with world.saving():  # and it can come with the morning
        world.change(who["player"], data=data() | {"house": {key: kept for key, kept in data()["house"].items() if key != "seen"}})
        world.change(who["party"], place=world.named("Disciples' Terrace", "place")["id"])
    seen = play.act(who, told, kind="sleep")
    assert (seen["place"]["name"], data()["house"]["seen"]) == (head["at"], True) and head["matter"].format(name=world.thing(who["player"])["name"]) in play.tellings[-1]

    # A master: whom they take, what they teach, ask and forbid, and how they leave
    kuang = world.named("Senior Sister Kuang", "person")["id"]
    with world.saving():
        world.learns([who["player"]], kuang)
        world.feels(kuang, who["player"], 2 - world.bond(kuang, who["player"]), "")
        world.change(kuang, place=world.named("Disciples' Terrace", "place")["id"])
    assert next(one for one in look()["sect"]["masters"] if one["id"] == kuang)["free"]
    seen = does("pupil", "Senior Sister Kuang", "FITS")
    assert seen["master"]["name"] == "Senior Sister Kuang" and not seen["masters"] and seen["master"]["forbids"] in play.tellings[-1]
    assert [teacher["twice"] for teacher in look()["manuals"]["teachers"] if "Kuang" in teacher["said"]][:1] == [True]
    assert runs(seen["master"]["ask"]["title"]) == "For Senior Sister Kuang" and not look()["sect"]["master"]["ask"] and world.bond(kuang, who["player"]) == 4
    days = look()["sect"]["master"]["days"]
    assert does("petition", "leave")["master"]["days"] >= days + 29  # on leave nothing is owed to a master either
    puts(asked=0)
    with world.saving():
        world.feels(kuang, who["player"], -3, "")
    assert not does("you", f"I disobey Kuang: {seen['master']['forbids']}", f"BREACH | Kuang | {seen['master']['forbids']}")["master"]
    loss, = [line for line in look()["lines"] if "is no longer" in line["text"] and "master" in line["text"]]
    assert loss["who"] == who["player"] and sect.texts("empire")["masters"][0]["leaves"] in loss["text"]

    # What they may ask for, and how it ends for whoever does not come when they are called. Nobody is called who is far away
    assert does("petition", "archive")["reads"] == 1 and look()["standing"]["costs"]["reading"]["text"] == "for nothing"
    with world.saving():
        near, inn = world.thing(who["player"])["place"], world.add("place", "The Halfway Inn", "", region="empire")
    puts(faults=[["gave up a duty", 2]])
    for place, called in ((inn, False), (near, True)):
        with world.saving():
            world.change(who["party"], place=place)
            world.change(who["player"], place=place)
        assert bool(does("rest")["called"]) is called
    puts(faults=[["took this from the shelf without paying: a lamp", 3]], called=today(), judged=1)
    assert does("rest") is None and data()["trial"] == "sectless" and look()["standing"]["kind"] == "sectless"
    order, = [line for line in look()["lines"] if "has settled it without them" in line["text"]]
    assert order["who"] == who["player"] and "one of theirs no longer" in order["text"]
    play.act(who, told)
    assert "once of the" in play.tellings[-1]


def test_a_disciple_follows_a_title_to_another_house(play, monkeypatch):
    monkeypatch.setattr(gm, "ENOUGH", 99)  # keep the whole library visit in the same passage history
    monkeypatch.setattr(mind, "toward", lambda *_: 1)  # nobody picks a fight on the way
    who, world = disciple(play, "Way of Ash", coin=50000)
    scene = gm.Scene(world, who["party"], who["player"])
    lib, key = next((lib, spec["id"]) for lib in libraries.every("empire").values() if lib["house"] and lib["house"] != "empire"
                    for spec in libraries.shelf(world, lib, 1) if spec["teaches"] == "art" and manuals.teachable()[spec["id"]]["level"] == 1
                    and manuals.teachable()[spec["id"]]["of"] != "Way of Ash" and libraries.find(scene, spec["id"])["title"] == lib["title"])
    # Whoever asks around hears of texts that there are, and the journal keeps where they stand.
    does, told = manuals.teachable()[key], lambda art, there: play.act(who, f"\"{art},\" they say, \"in {there}.\"", text=f"I ask in which book {arts.art(key)['about']} is taught.")["journal"]
    seen = told(does["name"], lib["title"])
    assert f"- {does['name']}, of the {does['of']}: " in play.tellings[-1] and f"It stands in {lib['title']}, {lib['town']}." in play.tellings[-1]
    assert next(one["note"] for one in seen["closed"] if one["name"] == does["name"]).startswith(f"{does['name']} — {lib['title']}, in {lib['town']}")
    assert len(told("The Stroke Nobody Wrote Down", lib["title"])["closed"]) == len(seen["closed"])
    world.change(who["player"], data={k: v for k, v in world.thing(who["player"])["data"].items() if k != "texts"})
    view = play.game.view(who["party"], who["player"])
    seen = play.act(who, "The keeper points.", kind="seek", text=view["journal"]["closed"][0]["said"])
    assert any(seen["journal"]["closed"][0]["note"] in card["heard"] for card in seen["cities"] if card["title"] == lib["town"])
    seen = play.act(who, "You arrive.", kind="travel", text=lib["town"])
    assert lib["title"] in seen["library"]["places"]
    act = lambda text: play.act(who, "The book.", kind="library", text=text)
    assert "books" not in act("visit | " + lib["title"])["library"]["floors"][0]
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: high)
    keeper = lib["keeper"].partition(" | ")[0]
    first = play.act(who, "The book.", text=f"Win {keeper}'s leave to read: I tell them where the teacher went wrong.")["library"]["floors"][0]
    name = next(item["name"] for item in first["books"] if item["name"].endswith(arts.art(key)["name"]))
    assert act("read | " + name)["journal"]["open"][0]["name"] == arts.art(key)["name"]
    order, = act("reserve | " + name)["money"]["orders"]
    assert order["name"] == name and order["due"] * 5 == order["price"] * 4
    seen = play.act(who, "A copy.", kind="instalment", text=str(order["id"]))
    assert world.thing(order["id"])["holder"] == who["player"] and not seen["money"]["orders"]
    start = world.now
    seen = play.act(who, "The book.", text=f"Learn from {name}: I sit down with it until I can do it.")
    assert world.now >= start + 2 * gm.DAY and arts.art(key)["name"] in [row["name"] for row in seen["arts"]["known"]]


def test_a_signboard_is_fought_for_in_two_bouts_and_taken_or_handed_back(play, monkeypatch):
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    monkeypatch.setattr(gm, "ENOUGH", 99)  # nothing is folded in this story
    monkeypatch.setattr(mind, "does", lambda *_: 1)  # and nobody comes after a signboard
    who, world = disciple(play)
    play.act(who, "Grey water.", kind="cross", text=mortal.region("empire")["crossings"]["yamato"]["title"])
    charts(world, who, "yamato")
    my, home, day = world.thing(who["player"])["name"], mortal.region("yamato")["standing"]["sectless"]["at"], lambda: world.now // 1440
    hall = lambda seen, title: next(one for one in seen["halls"] if one["title"] == title)
    fights = lambda said: (play.act(who, said, kind="fight", text=""), play.tellings[-1])

    for name in ("The Hall", "The Third Cup"):  # a passage has taken them there by its own word: neither is a school yet, and the map still opens
        assert not hall(play.act(who, "A door.", f"TIME | 1 minute\nGO | {name} | a low room"), "The Hall of Wet Feet")["shut"]
    world.bodies.goes["won"] = 1  # a bout is fought as soon as it is certain, long before the player looks at it
    far = hall(play.game.view(who["party"], who["player"]), "The Third Cup")["walk"]
    start, seen = day(), play.act(who, "Vats.", text="I walk to The Third Cup and ask for the board")
    master = world.named("Brewer Denzo", "person")
    pupil = world.named(seen["fight"]["names"][1], "person")
    assert seen["place"]["name"] == "The Third Cup" and day() == start + far and pupil["place"] == master["place"] == seen["place"]["id"] and hall(seen, "The Third Cup")["now"] == 1
    assert (master["data"]["level"], pupil["data"]["level"], master["data"]["dao"]) == (2, 1, "Way of the Drunken Master") and "a whole realm above" in hall(seen, "The Widows' School")["shut"]
    assert play.act(who, "They bow.", text="I bow and look around.")["fight"] == seen["fight"] and "Nobody strikes in this passage" in play.tellings[-1]
    seen, told = fights("Down, and home.")
    assert not seen["fight"] and seen["place"]["name"] == home and day() == start + 2 * far and "cuts a short bar into it" in told and "short bar" in str(world.notes(who["player"], "fact", 9))
    assert "come a level further" in hall(seen, "The Third Cup")["shut"] and seen["you"]["hp"] == seen["you"]["max_hp"]

    world.bodies.goes["won"] = 0
    play.act(who, "Mud.", kind="hall", text="The Hall of Wet Feet")
    seen, told = fights("The pupil is down.")
    assert seen["fight"]["names"][1] == "Shallow Jinpachi" and hall(seen, "The Hall of Wet Feet")["now"] == 2 and halls.every("yamato")["The Hall of Wet Feet"]["between"] in told
    seen, told = fights("The master is down.")
    assert not seen["fight"] and hall(seen, "The Hall of Wet Feet")["now"] == 3 and seen["place"]["name"] == "The Hall of Wet Feet" and "holds it out to" in told
    seen = play.act(who, "Barnacles.", text="Take the signboard? I do.")
    assert seen["place"]["name"] == home and "The signboard of The Hall of Wet Feet" in {one["name"] for one in seen["you"]["items"]} and hall(seen, "The Hall of Wet Feet")["shut"] == "You have its signboard."
    assert world.bond(world.named("Shallow Jinpachi")["id"], who["player"]) < 0
    play.act(who, "Rain.")
    assert "having carried off the signboard of The Hall of Wet Feet" in play.tellings[-1]

    play.act(who, "Sawdust.", kind="hall", text="The Carpenter's Floor")
    fights("Through a wall."), fights("Through another.")
    seen = play.act(who, "Two knuckles.", text="Hand the signboard back? I do.")
    lesson = halls.every("yamato")["The Carpenter's Floor"]["lesson"]
    assert seen["place"]["name"] == home and lesson in play.tellings[-1] and seen["arts"]["lesson"] == lesson and "owe you" in hall(seen, "The Carpenter's Floor")["shut"]
    assert world.thing(world.named("The signboard of The Carpenter's Floor", "item")["holder"])["name"] == halls.every("yamato")["The Carpenter's Floor"]["master"]
    start, _ = day(), monkeypatch.setattr(mortal.chance, "randint", lambda low, high: high)
    seen = play.act(who, "It comes.", kind="practise", text=seen["arts"]["open"][0]["name"])
    assert day() == start + 1 and lesson in play.tellings[-1] and not seen["arts"]["lesson"]

    seen = play.act(who, "Embers.", kind="hall", text="The Charcoal Yard")
    seen = play.act(who, "The day goes by.", text="I spend one day sitting by the kilns.")
    assert not seen["fight"] and seen["place"]["name"] == home and "gone on without" in str(seen["lines"][-3:]) and not hall(seen, "The Charcoal Yard")["shut"]


def test_a_cave_is_taken_in_one_bout_and_others_come_for_it(play, monkeypatch):
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    monkeypatch.setattr(gm, "ENOUGH", 99)  # nothing is folded in this story
    monkeypatch.setattr(caves, "COMES", 1)
    who, world = disciple(play, land="ladder", attained={QI: 100})
    cave = lambda seen, title: next(one for one in seen["caves"]["rooms"] if one["title"] == title)
    fights = lambda: (play.act(who, "It is over.", kind="fight", text=""), play.tellings[-1])
    sleeps = lambda: (play.act(who, "Morning.", kind="sleep", text=""), play.tellings[-1])

    world.bodies.goes["won"] = 1  # a bout is fought as soon as it is certain, long before the player looks at it
    seen = play.act(who, "Soup.", text="I stick my spade before The Low Cough.")
    assert "a whole realm above" in cave(seen, "Under the Anvil")["shut"] and "The Low Cough (Bao Two-Blankets, " in play.tellings[-1]
    assert seen["place"]["name"] == "The Low Cough" and seen["fight"]["names"][1] == "Bao Two-Blankets" and seen["fight"]["bout"]
    seen, told = fights()
    assert not seen["fight"] and "stays with Bao Two-Blankets" in told and "Nobody may ask for it" in cave(seen, "The Low Cough")["shut"] and "before the door of" not in sleeps()[1]
    world.bodies.goes["won"] = 0
    play.act(who, "Mice.", kind="cave", text="Kettle Hole")
    seen, told = fights()
    assert cave(seen, "Kettle Hole")["mine"] and "the procession has the right of way" in told and cave(seen, "Under the Anvil")["shut"] == "Nobody holds two of them."
    assert world.bond(world.named("Sister Peng Half-Full", "person")["id"], who["player"]) < 0

    before, (seen, told) = gathered(seen), sleeps()
    assert seen["place"]["name"] == "Kettle Hole" and gathered(seen) == before + 2 * caves.WARMTH and "slept in their own room" in told and not seen["fight"]  # for a season nobody may ask for it
    with world.saving():
        unthreatened(world, who)
        world.set("clock", world.now + days.SEASON * 1440)
    seen, told = sleeps()
    assert "before the door of Kettle Hole" in told and seen["fight"]["bout"] and cave(seen, "Kettle Hole")["mine"]
    seen, told = fights()
    assert cave(seen, "Kettle Hole")["mine"] and "keeps Kettle Hole" in told
    with world.saving():
        world.set("clock", world.now + days.SEASON * 1440)
    comer = sleeps()[0]["fight"]["names"][1]
    assert sleeps()[0]["fight"]["names"][1] == comer  # one at a time, and this one waits
    seen = play.act(who, "The day goes by.", text="I go down to the kitchen and stay there for one day.")
    assert not seen["fight"] and cave(seen, "Kettle Hole")["holder"] == comer and f"Kettle Hole belongs to {comer} now" in str(seen["lines"][-3:]) and "good room of their own" not in str(play.game.view(who["party"], who["player"])["you"])

    friend, _ = disciple(play, land="ladder", party=who["party"])  # of those who are together only one at a time has a bout before them
    who["party"] = world.thing(who["player"])["data"]["party"]
    waits, theirs, said = lambda: play.game.view(who["party"], who["player"])["fight"], lambda: play.game.view(friend["party"], friend["player"]), lambda seen: str(seen["lines"][-9:])
    world.bodies.goes["won"] = 1
    keeper = cave(play.act(who, "A spade.", kind="cave", text="The Low Cough"), "The Low Cough")["holder"]  # two seasons later it may be another one
    play.join(friend, who)
    assert {cave(theirs(), title)["shut"] for title in ("The Cold Cupboard", "The Window")} == {great.FIRST}
    play.act(friend, "They look on.", text="I stick my spade before The Cold Cupboard.")
    assert waits()["names"][1] == keeper and theirs()["place"]["name"] == "The Low Cough"
    play.act(who, kind="fight", text="board")
    with pytest.raises(ValueError, match="comes first"):  # their page alone is told, and keeps their words
        play.act(friend, text="I call out.")
    assert waits()["match"] and not play.game.live[who["party"]].get("error")
    data = world.thing(who["party"])["data"]
    del data["fight"]["match"]
    with world.saving():
        world.change(who["party"], data=data)
        world.set("caves", world.setting("caves") | {"The Window": {"who": friend["player"], "since": 0}})
    seen = play.act(friend, "Morning.", kind="sleep", text="")
    assert seen["place"]["name"] == "The Window" and "before the door of" not in play.tellings[-1]
    who["party"] = world.thing(who["player"])["data"]["party"]
    assert not seen["fight"] and waits()["names"][1] == keeper  # a bystander leaving cannot forfeit the other player's bout
    play.join(who, friend)
    assert not waits() and f"{keeper} keeps The Low Cough" in said(play.game.view(who["party"], who["player"]))
    seen = play.act(friend, "Morning again.", kind="sleep", text="")
    assert seen["fight"]["bout"] and "before the door of" in play.tellings[-1] and cave(play.act(who, "Mist."), "The Cold Cupboard")["shut"] == great.FIRST
    play.act(friend, "The kitchen.", kind="part")  # whoever goes their own way walks off from it
    friend["party"] = world.thing(friend["player"])["data"]["party"]
    loss = f"The Window belongs to {seen['fight']['names'][1]} now"
    assert friend["party"] != who["party"] and not waits()
    assert loss in said(theirs()) and loss not in said(play.game.view(who["party"], who["player"]))
    assert not play.act(friend, "The stair.")["fight"] and not play.act(who, "Mist.")["fight"]


def test_a_house_of_its_own_has_duties_bouts_rooms_and_enemies_of_its_own(play, monkeypatch):
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    monkeypatch.setattr(gm, "ENOUGH", 99)  # nothing is folded in this story
    who, world = disciple(play, land="empire/bells", merit=60)
    land, seen = mortal.region("empire/bells"), play.game.view(who["party"], who["player"])
    kind, spots = land["standing"]["disciple"], {one["name"] for one in land["places"]}
    assert (seen["sect"]["name"], seen["standing"]["clerk"], seen["standing"]["at"]) == (land["sect"], kind["clerk"], kind["at"])
    assert {one["place"] for one in seen["standing"]["board"]} <= spots and {one["title"] for one in seen["caves"]["rooms"]} == {*caves.every("empire/bells")}
    held = comes(play, who, "bouts")
    assert held["name"] == kind["bouts"]["name"] and f"{great.counted(kind['bouts']['field'])} go in" in held["about"].lower()

    held, feuds = comes(play, who, "war"), [one["event"] for one in war.wars("everywhere")]
    this = war.breaks(world, land, world.now)
    assert held["name"] == this["event"] and this["event"] in feuds and this["place"] in spots and "{" not in str([*this.values()])
    assert play.act(who, "They come.", kind="war", text="")["place"]["name"] == this["place"]
    play.act(who, "Rain.", text="I wait for 13 hours.")
    with world.saving():  # and once more, with nobody there
        world.set("clock", world.now + 31 * 1440)
    play.act(who, "Rain.")
    news = [row["text"] for row in world.rows("SELECT text FROM event")]
    assert sum(end in news for one in world.setting("war empire/bells").values() for end in one["ends"]) == 2
    away = {one["name"] for one in play.game.view(who["party"], who["player"])["known"]}
    assert mortal.region("empire")["standing"]["disciple"]["clerk"] not in away


def test_every_town_can_read_and_only_one_reader_finds_the_odd_thing(play, monkeypatch):
    from types import SimpleNamespace
    from story import atlas, jungle
    who, world = disciple(play)
    scene = gm.Scene(world, who["party"], who["player"])

    class Find(libraries.random.Random):
        def randrange(self, *args):
            return 0 if args == (8,) else super().randrange(*args)

    for land in mortal.LANDS:
        places = list(libraries.every(land, world.seed).values())
        cities = {lib["town"] for lib in places if lib["kind"] == "city"}
        shelves = [lib for lib in places if lib["kind"] == "shelf"]
        assert {lib["town"] for lib in shelves} == (jungle.EDGE if land == "jungle" else atlas.towns(land).keys()) - cities
        for lib in shelves:
            assert libraries._up(scene.actor, lib, world.now) == len(lib["floors"]) == 1
            books = libraries.shelf(world, lib, 1)
            assert 4 <= len(books) <= 7
            for book in books:
                lesson = manuals.teaching(book)
                assert lesson["grade"] == 1 and lesson["level"] <= 3 and lesson.get("form") not in ("legacy", "slip")
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: high)
    with world.saving():
        lib = next(lib for lib in libraries.every("empire", world.seed).values() if lib["kind"] == "shelf")
        monkeypatch.setattr(libraries, "random", SimpleNamespace(Random=Find))
        world.set("clock", 8 * gm.HOUR)
        monkeypatch.setattr(gm.powers, "shut", lambda *_: False)
        scene.on_go([], lib["title"], lib["floors"][0], lib["town"])
        line, found = libraries.odd(scene, lib)
        assert line in libraries.page(scene) and line in str(libraries.view(scene))
        choice = next(k for k in libraries._offers(scene) if line in k)
        libraries.act(scene, [], choice)
        assert line not in libraries.page(scene) and choice not in libraries._offers(scene)
        if isinstance(found, str):
            assert found in scene.actor["data"]["passes"]
        else:
            assert found["name"] in {item["name"] for item in scene.items(who["player"])}
