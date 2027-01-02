import asyncio
from concurrent.futures import ThreadPoolExecutor
import io
import json
import itertools
import random
import sys
import threading
from types import SimpleNamespace
from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest
from story import book, courses, danger, dao, days, delves, eyes, fresh, friends, gm, libraries, models, mortal, nearby, pace, peoples, pictures, purse, roots, routes, slip, table, voice

from tests.story_play import LEFT, QI, Sheets, begun, disciple, pick, play, scene_is, vow

pytestmark = pytest.mark.filterwarnings("error::pytest.PytestUnhandledThreadExceptionWarning")  # turns are played in a thread


def test_every_background_draws_a_complete_mortal():
    cost = {8: 0, 9: 1, 10: 2, 11: 3, 12: 4, 13: 5, 14: 7, 15: 9}
    for land, past in itertools.product(mortal.LANDS, mortal.backgrounds()):
        life = mortal.draw(land, past["name"])
        assert sum(cost[score] for score in life["bought"].values()) == 27 and life["rise"] in life["rises"]
        assert life["abilities"] == {key: score + 2 * (key == life["rise"]) for key, score in life["bought"].items()} and mortal.raised_by(life) == {life["rise"]: 2}
        two = {key: score + (key in life["rises"][:2]) for key, score in life["bought"].items()}
        assert sorted(mortal.raised_by({**life, "abilities": two}).values()) in ([1, 1], [2])  # the same scores can sometimes be had both ways
        assert set(past["skills"]) <= set(life["trained"]) and life["equipment"] and (life["coin"] == 0 if land in ("ocean", "desert", "jungle") else life["coin"] > 0)
        assert not [one for one in (*life["trained"], *life["equipment"]) if one.startswith(("1 ", "one ")) or " or " in one]
        assert life["kin"] and "{" not in life["kin"] and len({life["name"].split()[-1], *life["kin_names"]}) == 1 + len(life["kin_names"])
        assert {key: life[key] for key in ("home", "reason", "against")} in [{key: one[key] for key in ("home", "reason", "against")} for one in mortal.births(land)[past["name"]]]  # one life, never parts of two


def test_the_teller_starts_from_the_real_family_without_a_second_storyteller(play):
    who = play.born()
    one = play.game.world.thing(who["player"])
    before = len(play.asked)
    play.act(who, "The agent asks after your family.", text="I ask if anyone from home has written.")
    passage, notes = play.asked[before:]
    assert all(line in passage for line in roots.settled(one))
    assert "The agent asks after your family." in notes


def test_what_the_player_says_about_a_life_changes_the_slip_and_reaches_the_game_master(play):
    drawn = {**slip.drawn(play.game.world, "empire", "River Child"), "lean": "f"}
    play.left.extend(["NAME | Meilin\nSEX | none\nAGE | none\nTRADE | none\nFROM | none\nREASON | none\nFAMILY | none\nNAMES | none", "Thin."])
    assert slip.written({}, drawn, "Thin.", play.game.world) == {**drawn, "who": "Thin."}  # the rest of the slip stays, and nobody called her Meilin
    play.left.extend(["NAME | Bao Three-Fingers\nSEX | man\nAGE | 61\nTRADE | War Refugee\nFROM | Iron Ferry\nREASON | Deserted and kept walking.\nFAMILY | Two sons, both dead at the ford.\nNAMES | none", "One of his eyes is white."])
    bao = slip.written({}, drawn, "An old deserter called Bao Three-Fingers.", play.game.world)
    assert "stands: Bao Three-Fingers, a man of 61" in play.asked[-1] and "there is nobody else: Two sons, both dead at the ford." in play.asked[-1]
    assert (bao["name"], bao["lean"], bao["age"], bao["background"], bao["home"]) == ("Bao Three-Fingers", "m", 61, "War Refugee", "Iron Ferry")
    assert {"Survival", "Perception"} <= set(bao["trained"]) and bao["rise"] in bao["rises"]
    began, seen = play._run(("A gate.", "TIME | 5 minutes"), lambda: play.game.begin(bao)), len(play.asked)
    you = play.game.view(began["party"], began["player"])["you"]
    assert "One of his eyes is white." in play.asked[seen - 2] and you["who"] == "One of his eyes is white."
    assert [(one["name"], one["treasure"]) for one in you["items"] if "treasure" in one] == [tuple(drawn["keepsake"].values())] and drawn["keepsake"]["name"] in play.asked[seen - 2]


def test_the_face_on_the_slip_goes_onto_the_sheet_when_they_wake(play, monkeypatch, tmp_path):
    import base64
    from combat.tabletop_service import TabletopService
    from PIL import Image

    world, app = play.game.world, FastAPI()
    world.bodies.table = table = TabletopService(SimpleNamespace(_factory_owner_sheet=lambda project: {}), tmp_path)
    routes.register_story_routes(app, settings=SimpleNamespace(data_dir=tmp_path), tabletop=table)
    png, token = io.BytesIO(), io.BytesIO()
    Image.new("RGB", (64, 96), "green").save(png, "PNG")
    Image.new("RGBA", (64, 64), "green").save(token, "PNG")
    monkeypatch.setattr(routes.portraits, "anima_generate", lambda *args, **kwargs: png.getvalue())
    look, circle = "A woman in green.", {"x": 0.5, "y": 0.3, "r": 0.2}
    made = TestClient(app).post("/api/story/face", json={"look": look, "land": "jambudvipa/arch", "framing": "upper"}).json()
    face = {"picture": made["image"], "token": "data:image/png;base64," + base64.b64encode(token.getvalue()).decode(), "look": look, "circle": circle}
    life = {**slip.drawn(world, "jambudvipa/arch"), "start": "school", "name": "greenleaf"}
    who = play._run(("They call your name.", "TIME | 5 minutes"), lambda: play.game.begin(life, face=face))
    seen = play.ways(who)
    folder = world.folder / "pictures"
    assert seen["you"]["face"] and seen["you"]["looks"] == look and Image.open(folder / f"{who['player']}.jpg").size == (64, 96)
    seen = play.act(who, "You wake.", kind="vow", text=vow(seen, seen["offer"]["ways"][0]["name"], QI, "option_a"))
    project = seen["you"]["project"]
    assert table.picture_path(project).read_bytes() == png.getvalue() and table.token_path(project).read_bytes() == token.getvalue()
    assert table.buttons.get(project)["token_circle"] == circle and table.buttons.get(project)["token_look"] == look
    with world.saving():
        play.game.face(who["player"], {**face, "look": "A green coat.", "circle": {**circle, "r": 0.4}})
    assert table.buttons.get(project)["token_circle"]["r"] == 0.4 and table.buttons.get(project)["token_look"] == "A green coat."


def test_a_hero_of_another_people_is_one_on_the_slip_for_the_game_master_and_on_their_own_page(play):
    world, drawn = play.game.world, {**slip.drawn(play.game.world, "empire", "River Child"), "lean": "f"}
    form, wants = "NAME | none\nSEX | none\nAGE | none\nTRADE | none\nFROM | none\nREASON | none\nFAMILY | none\nNAMES | none\n", "The Last Crane North"

    def says(life, text, filled):
        play.left.extend([form + filled, "Thin."])
        return slip.written({}, life, text, world)

    def lives(life):
        who = play._run(("A gate.", "TIME | 5 minutes"), lambda: play.game.begin(life))
        return play.tellings[-1], play.game.view(who["party"], who["player"])

    crane = says(drawn, "Her grandmother was a crane, and her breath is white in summer.", f"PEOPLE | Half-Spirit\nSHOWS | Her breath is white in summer.\nLIKENESS | {wants}")
    assert crane["born"] == {"people": "Half-Spirit", "likeness": wants, "sign": "her breath is white in summer"} and "half-spirit woman" in play.asked[-1] and "her breath is white in summer" in play.asked[-1]
    assert says(crane, "She is patient.", "PEOPLE | none\nSHOWS | none\nLIKENESS | none")["born"] == crane["born"]
    told, seen = lives(crane)
    assert "is no human" in told and "her breath is white in summer" in told and "The peoples here" in told and [one["name"] for one in seen["born"]] == ["Half-Spirit, her breath is white in summer", wants]
    told, seen = lives({**drawn, "born": {"people": "Half-Spirit", "likeness": wants}})  # chosen from the lists, where nobody has written what shows
    assert peoples.shows({"likeness": wants}) in told and [one["name"] for one in seen["born"]] == ["Half-Spirit", wants]
    told, seen = lives({**drawn, "born": {"people": "Yao", "sign": drawn["signs"]["house"], "hunger": "The last word"}, "core": {"id": "flame.mend"}})
    assert "is a devil" in told and drawn["signs"]["house"] in told and (seen["core"]["name"], seen["core"]["sleeps"]) == ("Kiln Lung", True) and "born with it" in seen["core"]["from"]  # it wakes with their qi
    assert not says({**drawn, "born": {"people": "Yao", "sign": "who was a crane"}, "core": {"id": "flame.mend"}}, "She is a human.", "PEOPLE | Human\nSHOWS | none\nLIKENESS | none").keys() & {"core"}
    told, seen = lives(drawn)
    assert seen["born"] == [] and "is no human" not in told and not seen["core"]


def test_what_is_recorded_is_still_there_after_a_restart(play, tmp_path):
    who = play.born()
    purse, kin = play.game.world.thing(who["player"])["data"]["coin"], play.game.world.thing(who["player"])["name"].split()[0] + " Dahu"
    play.stage(who, ("PERSON", "Wen Tao", "a bell seller", "sells stolen bells", "here"))
    play.act(who, f'{kin} and the flute player watch Wen Tao hand you a cracked bell. Lin Bo wears a rice measure. A red cord hangs in the window. Wen Tao says, “I know every barge by its sound.”',
             f"ITEM | red cord | red | Missing Jian\nITEM | rice measure | worn | Lin Bo\nPERSON | {kin} | a cousin\nPERSON | the flute player | a musician\nPERSON | Lin Bo | hands weathered by hard labour | a private aim | away\n"
             "ITEM | cracked bell | cracked | you\nSAID | Wen Tao to you | I know every barge by its sound.\nFACT | Wen Tao | sells stolen grain\nFEELS | Wen Tao | +3 | generous",
             text="I promise to bring Wen Tao his brother's letter.")
    again = table.Table(tmp_path, play.game.world.bodies)
    begun()
    seen = again.view(who["party"], who["player"])
    wen = next(one for one in seen["known"] if one["name"] == "Wen Tao")
    assert {kin, "the flute player"} <= {one["name"] for one in seen["known"]} and wen["here"] and "stolen bells" not in str(seen["known"])
    assert wen["facts"] == ["Said “I know every barge by its sound.”"] and again.world.bond(wen["id"], who["player"]) == 0
    lin = again.world.named("Lin Bo", "person")
    assert not lin["hidden"] and "hard labour" not in lin["about"] and again.world.named("rice measure", "item")["holder"] == lin["id"]
    assert not again.world.named("red cord", "item")
    assert "cracked bell" in [item["name"] for item in seen["you"]["items"]] and seen["you"]["coin"] == purse
    scene = gm.Scene(again.world, who["party"], who["player"])
    prompt = scene.page(None) + scene.brought("I look for the bell seller.", None)
    assert "Wen Tao" in prompt and "sells stolen bells" in prompt and "brother's letter" in prompt
    assert len(scene.promises()) == 1 and "due" not in scene.promises()[0]["data"]


def test_a_failed_check_hurts_and_death_is_final(play, monkeypatch):
    who, world = play.born(), play.game.world
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: 1 if (low, high) == (1, 20) else high)
    play.act(who, "She binds the wound.", OSError())
    with world.saving():
        world.change(who["player"], data={**world.thing(who["player"])["data"], "dying": {"good": 0, "bad": 0}})
    seen = play.act(who, kind="cling")  # a late passage cannot heal someone
    assert world.thing(who["player"])["data"]["dying"]["bad"] == 2 and "error" not in seen["live"]
    play.stage(who, ("HEAL", "you", "a bandage"))
    assert "dying" not in world.thing(who["player"])["data"]
    play.stage(who, ("PERSON", "Kuang Ren", "an outer disciple, twenty-two", "", "here"))
    play.act(who, "Kuang Ren leans on the gate.", "NONE")
    stood = world.now, world.thing(who["party"])["data"]
    seen = play.act(who, "The step is iced over.", text="I take a good look around.")  # the same as the button: the story stands still
    assert seen["lines"][-1]["kind"] == "look" and stood == (world.now, world.thing(who["party"])["data"])
    seen = play.act(who, "Athletics | fair | name | Kuang Ren | plain | to throw Kuang Ren off the step", "He yawns.")
    assert "leans on the gate. The step is iced over." in play.asked[-3] and "iced over" in play.tellings[-1]  # what a roll costs follows from all that has been told there
    ren = world.named("Kuang Ren", "person")["id"]
    assert " against 22: failure" in play.tellings[-1] and "Kuang Ren thinks less of" in seen["lines"][-2]["text"] and world.bond(ren, who["player"]) == -1  # a mortal lays hands on a cultivator
    purse, now = seen["you"]["coin"], world.now
    seen = play.act(who, "Persuasion | fair | money | nobody | plain | a lower price", "It costs more now.")
    seen = play.act(who, "Persuasion | hard | miss | nobody | plain | to be let in", "You wait.", text="I ask to be let in.")
    assert (seen["you"]["coin"], world.now) == (purse - -(-purse * 60 // 100), now + 20) and " against 16: failure" in seen["lines"][-2]["text"]
    scene = gm.Scene(world, who["party"], who["player"])
    slip, blows = danger.rolled(scene, ["Athletics", "fair", "wound", "nobody", "plain", "the jump", 0, False])
    assert "hours" not in slip and not blows and not scene.fell and mortal.hp(scene.actor) == seen["you"]["max_hp"]
    seen = play.act(who, "Athletics | desperate | death | nobody | plain | the jump", OSError())
    assert seen["you"]["state"] != "dead" and seen["you"]["hp"] == seen["you"]["max_hp"]
    with world.saving():
        world.change(who["player"], data={**world.thing(who["player"])["data"], "hurt": 1})
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: 3 if high == 6 else low)  # 9 damage, enough to put them down alive
    seen = play.act(who, "Athletics | desperate | death | nobody | plain | the jump", "You fall.", text="I jump the gorge anyway.")
    assert seen["you"]["hp"] == 0 and "is down, dying" in play.tellings[-1] and "You fall." in [line["text"] for line in seen["lines"]]
    play.act(who, kind="cling")  # two rolls of 1 are four failures
    seen = play.act(who, "The well rope stops.", kind="cling")
    assert seen["you"]["state"] == "dead"
    play.act(who, "Rain.", "HEAL | you | a miracle")
    assert play.game.world.thing(who["player"])["state"] == "dead" and play.game.lives()[0]["state"] == "dead"


def test_one_characters_deed_reaches_another_later(play):
    first = play.born()
    play.stage(first, ("GO", "West Granary", "silos", "Baizha"))
    world, one = play.game.world, play.game.world.thing(first["player"])
    with world.saving():
        world.happened("A mortal burned the west granary of Baizha", place=one["place"], region="empire", reach="town", about=[one["id"]])
        cai = world.add("rumour", "Cai Mo", region="empire")
        world.note(cai, "counts coins by touch")
        world.note(cai, "owes for a coat")
    soon = play.born()
    assert "burned the west granary" not in play.tellings[-1]
    with play.game.world.saving():
        play.game.world.set("clock", play.game.world.now + 120)
    play.stage(soon, ("GO", "West Granary", "silos", "Baizha"))  # what stays in a town is known in that town
    play.stage(soon, ("PLACE", "Cai Mo's lane", "narrow"))
    assert play.act(soon, "People talk.", text="I walk to Cai Mo's lane.")["place"]["name"] == "Cai Mo's lane"
    play.stage(soon, ("PERSON", "Ferrywoman Qin", "a carter with a wet coat", "", "here"))
    scene_is(play, soon, 0)
    heard = play.act(soon, "People talk.", text="I listen for news of the granary that burned.")
    assert any("Ferrywoman Qin" in row["text"] and "burned the west granary" in row["text"] for row in heard["lines"])
    assert "burned the west granary" in play.tellings[-1] and play.game.world.thing(first["player"])["name"] not in play.tellings[-1]
    play.game.delete(first["player"])
    with play.game.world.saving():
        play.game.world.set("clock", play.game.world.now + 30 * 1440)
    play.act(soon, "People still talk.", text="I ask what Cai Mo owes, and whether he counts his coins.")
    assert "30 days have passed" in play.tellings[-1]
    more = play.tellings[-1].partition("MORE RECORDS")[2].partition("\n\n")[0]
    assert all(more.count(text) == 1 for text in ("Cai Mo (rumour)", "counts coins by touch", "owes for a coat"))  # one record, with all that is known of him
    assert [one["id"] for one in play.game.lives()] == [soon["player"]]


def test_the_night_and_the_bell_are_kept_by_the_game(play):
    who = play.born()
    assert gm.minutes("3 days, until evening", 8 * 60) == 3 * gm.DAY + 10 * 60
    assert [gm.minutes(said, 8 * 60) for said in ("10 minutes", "half an hour", "a quarter of an hour", "half a day", "two nights and until morning", "until tomorrow noon", "until the second afternoon", "until the first morning bell", "until the lamps are lit")] == [10, 30, 15, 720, 2 * 1440, 28 * 60, 30 * 60, 10, 10]
    seen = play.act(who, "YES", "Cold floor.", text="I sleep until the bell.")
    assert seen["clock"] == "Day 2, early morning" and seen["gate"] and "Then the bell is struck" in play.tellings[-1]
    play.act(who, "The bell.", text="I climb onto the wall.")
    assert not play.game.view(who["party"], who["player"])["you"].get("climb")
    seen = play.act(who, "BEGINS", "The first step.", text="I climb.")
    assert seen["you"]["climb"]["event"] == 1 and seen["clock"] == "Day 2, early morning"
    who, world = play.born(), play.game.world  # who has gone to friends far away sleeps there, and no bell fetches them
    with world.saving():
        scene = gm.Scene(world, who["party"], who["player"])
        scene.on_go([], "Changping", "", "")
        scene.keep()
    seen = play.act(who, "Straw and a roof.", kind="sleep")
    assert world.thing(world.town(seen["place"]["id"]))["name"] == "Changping" and not seen["gate"] and "The trial bell" not in play.tellings[-1]


def test_a_world_settles_its_mysteries_once_and_only_the_game_master_is_told(play, tmp_path):
    who, page = play.born(), "p:empire:The Emperor and the Dragon Throne"
    truth = play.game.world.setting("truths")[page]
    assert all(sum(answer in truth for answer in block) == 1 for block in book.mysteries()[page])
    again = table.Table(tmp_path, play.game.world.bodies)
    begun()
    assert again.world.setting("truths")[page] == truth
    scene = gm.Scene(again.world, who["party"], who["player"])
    prompt = scene.page(None) + scene.brought("Is the Emperor on the Dragon Throne still alive?", None)
    assert f"Secret: {truth}" in prompt and not [one for block in book.mysteries()[page] for one in block if one in prompt.replace(truth, "")]
    assert truth not in str(again.view(who["party"], who["player"]))
    asked = scene.brought("I ask the innkeeper how far it is to changping, what it is like there and what people live from.", None)
    assert "\n- Changping. " in asked  # a place comes by its name, however little else the words share with its page


def test_only_an_exact_move_skips_the_judge(play):
    who, world = disciple(play)
    scene = gm.Scene(world, who["party"], who["player"])
    asked = []
    def judge(system, prompt, shape):
        asked.append(prompt)
        assert '"STORY"' in shape
        return "STORY"
    spar = next(r for r in nearby.Picture(scene).here if r.kind == "spar")
    assert nearby.Picture(scene, spar.move).choose(spar.move, judge) == spar.command()
    assert not asked
    for words, entry in (("Ask Qiao Lan to walk me over to the repair sheds and introduce me to whoever teaches lock work. I'll carry her baskets.", "List open jobs and their pay"),
                         ("I tell the father Lin Bo taught me, and offer to split the tael with Lin Bo if we teach together.", "CLAIM:"),
                         ("I ask about a friendly spar.", "Friendly spar")):
        assert nearby.Picture(scene, words).choose(words, judge) is None
        prompt, = asked
        assert entry in prompt and f"What they do: {words}" in prompt
        asked.clear()
    words = "I ask whether I can sleep here."
    assert nearby.Picture(scene, words).follow(words, judge) is None
    assert len(asked) == 1 and "SLEEP:" in asked[0]


def test_the_game_settles_the_action_before_the_story(play):
    from story import scars
    who, world = disciple(play)
    scene = gm.Scene(world, who["party"], who["player"])
    with world.saving():
        scars.leave(scene.actor, "gate")
        scene.keep()
    mark, = scars.view(scene)["marks"]
    assert nearby.Picture(scene, "I treat my wound.").choose("I treat my wound.", pick(mark["name"])) == ("treat", mark["name"])
    before, coins = world.now, scene.actor["data"]["coin"]
    seen = play.act(who, pick(mark["name"]), "The treatment is over.", text="I treat my wound.")
    assert play.asked[-1] == play.tellings[-1]
    assert world.now == before + mark["days"] * gm.DAY
    assert seen["you"]["coin"] == coins and seen["place"]["name"] == scene.place["name"]
    assert not seen["fight"] and "passes" not in seen["you"]
    assert mark["name"] in play.tellings[-1] and any(row["kind"] == "roll" for row in seen["lines"])
    assert not {"TIME", "FIGHT", "HEAL", "GO", "ADMIT", "COIN", "MERIT", "REST", "GONE", "NAME", "LEAVES", "HEARD"} & gm.COLUMNS.keys()
    teacher = world.named("Ledger Uncle Bo", "person")
    play.act(who, "Ledger Uncle Bo reads his ledger.", "NAME | Ledger Uncle Bo | Uncle Bo\nPERSON | Ledger Uncle Bo | clerk | lunch | here")
    assert world.thing(teacher["id"]) == teacher
    with world.saving():
        world.change(who["player"], data=world.thing(who["player"])["data"] | {"hurt": 2, "tended": False})
    play.act(who, "The bandage holds.", text="I bandage my wound.")
    assert world.thing(who["player"])["data"]["hurt"] < 2 and "recovers" in play.tellings[-1]
    assert nearby.Picture.submitted(scene, "I ask about my teacher.", {}) is None
    assert nearby.Picture.submitted(scene, "/note Try the clinic", {}).command() == ("note", "Try the clinic")
    assert nearby.Picture.submitted(scene, "/ask Which gate?", {}).command() == ("ask", "Which gate?")


def test_an_entry_reaches_every_reader_without_its_private_notes(play, monkeypatch):
    """A new service must work for speech, directions, records and choices without teaching each one about it."""
    who, world = disciple(play)
    scene = gm.Scene(world, who["party"], who["player"])
    place, original = "The Reed Landing", nearby._places

    def places(here):
        yield from original(here)
        yield nearby.Entry("visit", place, "ferry", "cross only at dawn", place, "Boatwoman Ji", work=True, private="Secret: her brother is across the river.")

    monkeypatch.setattr(nearby, "_places", places)
    picture, seen = nearby.Picture(scene), []
    def judge(system, question, shape):
        seen.append(question)
        return pick(place)(system, question, shape)
    assert picture.choose("I take the ferry.", judge) == ("visit", place) and len(seen) == 1
    assert picture.place("Waiting room of the Reed Landing") == place
    assert "her brother" in scene.page(None)
    for page in (scene.seen(picture), picture.records(), seen[0]):
        assert place in page and "cross only at dawn" in page and "her brother" not in page


def test_a_trade_keeps_each_side_and_the_next_act_belongs_to_the_player(play, monkeypatch):
    """A favour can be paid on one side, and entering to do the other must never put the player in a cave."""
    who, world = disciple(play)
    scene = gm.Scene(world, who["party"], who["player"])
    name, work = scene.actor["name"], "Spend an hour sorting the dock clerk's bills by hand"
    with world.saving():
        scene.write([["PROMISE", f"Clerk Lian to {name}", "Sign an entry slip", "today dusk"],
                     ["PROMISE", f"{name} to Clerk Lian", work, "today dusk"],
                     ["PROMISE", "Clerk Lian to Shui", "Pay the carter", "today dusk"],
                     ["DONE", "Sign an entry slip", "kept"]])
    assert [p["about"].partition(" (by ")[0] for p in scene.promises()] == [work]
    assert work in scene.seen() and "for Clerk Lian" in scene.seen()
    old = f"{name} spends an hour sorting the bills"
    with world.saving():
        play.game._line(who["party"], "note", who["player"], f"The clerk to {name}: Sign the slip if {old}", {"type": "promise"})
    assert old in nearby.Picture(scene).personal()
    monkeypatch.setattr(delves, "nearby", lambda _: list(delves.every("empire").values()))
    for whole in ('I tell her: "First we eat, then we go."', "If he draws his knife, then I run.", "I wait for his heels to rise, then strike at his sleeve."):
        assert nearby.steps(whole) == (whole, "")
    stake = nearby.Entry("play", "Dice", code="PLAY 0", args=' " " [0-9]+', value=int)
    assert nearby.choose(scene, "I roll.", lambda *_: "PLAY 0 10", [stake]) == ("play", 10)
    assert nearby.choose(scene, "I roll.", lambda *_: "PLAY 0 10 copper", [stake]) is None
    first, later = nearby.steps("I enter the office and sort the bills, then use the library slip.")
    calls = []
    assert nearby.Picture(scene, first).choose(first, lambda _, q, shape: calls.append(q) or "STORY") is None
    assert len(calls) == 1 and "STORY:" in calls[0] and not any("Enter " + cave["title"] in calls[0] for cave in delves.nearby(scene))
    scene_is(play, who, 0)
    # The promise fixes the duration.
    before, judge = world.now, play.game._judge
    monkeypatch.setattr(play.game, "_judge", lambda system, q, shape: pick(work)(system, q, shape) if system == nearby.INTENT else judge(system, q, shape))
    play.act(who, "The clerk files the last bill.", "SOMEBODY | I ask for a box.\nWONDER | I check the stamp.", text=f"{first}, then use the library slip.")
    assert world.now == before + gm.HOUR
    scene = gm.Scene(world, who["party"], who["player"])
    assert not scene.promises() and "next" not in scene.actor["data"]
    assert later not in nearby.Picture(scene).personal() and later not in gm.records(scene.last)[1]
    assert old not in nearby.Picture(scene).personal() and work not in play.asked[-1].partition("STILL TO DO")[-1].partition("\n\n")[0]
    assert scene.offered()["choices"][0] == later == "I use the library slip."
    assert scene.actor["body"]["method"] in scene.seen() and not delves.here(scene)
    monkeypatch.setattr(pace, "left", LEFT)
    play.act(who, "The bell strikes.", kind="rest", text="")
    assert later not in gm.Scene(world, who["party"], who["player"]).offered()["choices"]


def test_a_challenge_holds_the_menu_until_i_leave(play, monkeypatch):
    who, world = disciple(play)
    monkeypatch.setattr(pace, "left", LEFT)
    scene_is(play, who, 0)
    play.stage(who, ("PERSON", "Geng Shoupu", "a disciple, nineteen", "", "here"))
    reply = "NEXT | I take the centre.\nSOMEBODY | I ask Geng to name the stakes.\nWONDER | I watch his feet."
    play.act(who, "FACE", "Geng bows and steps into the ring.", reply, text="I ask Geng Shoupu for a rematch.")
    scene = gm.Scene(world, who["party"], who["player"])
    picture, moves = nearby.Picture(scene), scene.offered()["choices"]
    assert picture.current[0].kind == "exchange" and "Scripture Pavilion" not in picture.choices()
    assert len(moves) == 4 and moves[0] == "I take the centre." and moves[-1] == "I step back and leave it at that."
    assert not any(line["kind"] == "roll" for line in scene.lines[-3:])
    play.act(who, "Geng steps aside.", text=moves[-1])
    scene = gm.Scene(world, who["party"], who["player"])
    picture, ordinary = nearby.Picture(scene), scene.offered()["choices"]
    assert not picture.current and any(row.kind == "spar" for row in picture.here)
    assert set(moves).isdisjoint(ordinary) and any(row.move in ordinary for row in picture.available())
    assert not world.rows("SELECT event FROM heard WHERE who=?", who["player"])


def test_giving_ones_word_closes_exactly_that_promise_in_one_move(play, monkeypatch):
    monkeypatch.setattr(pace, "left", LEFT)
    who, world = disciple(play)
    scene = gm.Scene(world, who["party"], who["player"])
    title = "Bear witness that the baker returned the key"
    with world.saving():
        scene.on_promise([], f"{scene.actor['name']} to Keeper Ren", title)
    action = nearby.Picture(scene).next_move().move
    before = world.now
    seen = play.act(who, "The keeper writes down your account.", text=action)
    assert 0 < world.now - before < gm.HOUR and not scene.promises()
    assert any(title in row["text"] and row["text"].startswith("Promise kept") for row in seen["lines"])
    assert action not in gm.Scene(world, who["party"], who["player"]).offered()["choices"]


def test_a_door_a_pass_and_a_book_share_one_address(play):
    """A gate recorded under an informal name must lead to usable shelves with the same access as the button."""
    who, world = disciple(play)
    scene = gm.Scene(world, who["party"], who["player"])
    lib = next(lib for lib in libraries.nearby(scene) if libraries._own(scene.actor, lib))
    title = lib["title"]
    visit = "I walk to the library."
    assert nearby.Picture(scene, visit).choose(visit, pick(title)) == ("library", "visit | " + title)
    with world.saving():
        scene.remember([["ITEM", "A library note", "The keeper offers a pass", "you"]], nearby.Picture(scene))
        assert not libraries.note(scene, lib)
        scene.write([["ITEM", "Signed library pass", "Permission to read at the house library", "you"]])
        scene.on_go([], "Porch of the house library")
        assert nearby.Picture(scene).place(scene.place["name"]) == title
        scene.write([["GO", "Reading room of the house library"]])
        assert scene.place["name"] == title and libraries._up(scene.actor, lib, world.now) == 2
        shelf = libraries.view(scene)["floors"]
        assert "books" not in shelf[2]
        words = "I open the sealed floor."
        kind, refused = nearby.Picture(scene, words).choose(words, pick("Floor 3 of " + title))
        assert kind == "closed" and refused.name == "Floor 3 of " + title and refused.who == libraries._keeper(lib)
        book = next(b["name"] for b in shelf[1]["books"] if "read" in b["actions"])
        read = f"Read {book} for two hours"
        command = nearby.Picture(scene, read).choose(read, pick(read))
        assert command == ("library", "read | " + book)
        now = world.now
        _, effect = libraries.act(scene, [], command[1])
        assert "floor 2" in effect and book in effect
        assert world.now == now + 2 * gm.HOUR
        world.set("clock", (now // gm.DAY + 1) * gm.DAY)
        scene.write([["GO", title]])
        assert libraries._up(scene.actor, lib, world.now) == 1


def test_borrowing_a_book_leaves_its_return_for_the_player(play, monkeypatch):
    monkeypatch.setattr(pace, "left", LEFT)
    who, world = disciple(play)
    scene = gm.Scene(world, who["party"], who["player"])
    title = next(lib["title"] for lib in libraries.nearby(scene) if libraries._own(scene.actor, lib))
    here = play.stage(who, ("GO", title))
    book = next(b["name"] for b in libraries.view(here)["floors"][0]["books"] if "borrow" in b["actions"])
    before = len(play.asked)
    seen = play.act(who, "The keeper hands you the book.", kind="library", text="borrow | " + book)
    [told] = play.asked[before:]
    scene = gm.Scene(world, who["party"], who["player"])
    choices = scene.offered()["choices"]
    loan = seen["you"]["loan"]
    due = world.thing(loan["promise"])["about"]
    assert world.thing(loan["item"])["holder"] == who["player"] and seen["library"]["give"] == book
    assert book in told and title in told and "for a season" in told and "STILL TO DO" not in told and due not in told
    assert due in scene.seen() and any(row["text"] == due for row in seen["lines"])
    assert len(set(choices)) == 4 and nearby.Picture(scene).choose(choices[0], None) == ("library", "return | " + book)
    play.act(who, "The book is back.", text=choices[0])
    assert not world.thing(who["player"])["data"].get("loan") and not gm.Scene(world, who["party"], who["player"]).promises()


def test_school_hours_and_finished_work_change_the_same_choices(play):
    """Only a teacher the player follows reserves a place in their list. Their exercises finish in class."""
    who, world = disciple(play)
    scene = gm.Scene(world, who["party"], who["player"])
    teacher = courses.afternoon(scene)
    assert teacher and not any(entry.kind == "course" for entry in nearby.Picture(scene).todo)
    with world.saving():
        picture = nearby.Picture(scene)
        kind, choice = picture.choose(f"I follow {teacher}'s classes.", pick(f"Follow {teacher}'s classes"))
        assert (kind, choice) == ("course", "follow | " + teacher)
        courses.attend(scene, [], choice)
        entry = next(r for r in nearby.Picture(scene).todo if r.kind == "course")
        assert entry.who == teacher and nearby.Picture(scene).choose(entry.move, None) == ("course", teacher)
        courses.attend(scene, [], teacher)
        after = nearby.Picture(scene)
        assert "already attended" in after.page() and not any(r.kind in ("course", "homework") for r in after.todo)
        assert after.choose("I go to class.", pick("Afternoon class"))[0] == "closed"
        courses.attend(scene, [], "stop following | " + teacher)
        assert not courses._had(scene.actor, teacher)["follow"]


def test_a_stranger_from_a_rest_becomes_known_when_spoken_to(play, monkeypatch):
    who, world = disciple(play)
    ask, recorded = models.ask, []

    def calls(model, system, talk, *args, **options):
        if system.startswith(gm.RECORDS.splitlines()[0]):
            recorded.append("\n".join(talk))
        return ask(model, system, talk, *args, **options)

    monkeypatch.setattr(models, "ask", calls)
    stranger = "At the window, ferryman Cui Su oils a rowlock."
    play.act(who, stranger, kind="rest", text="")
    assert not recorded and not world.named("Cui Su", "person")
    play.act(who, "She says the ferry leaves at dawn.", "PERSON | Cui Su | ferryman | | here", text="I turn to her and ask when she sails.")
    [prompt] = recorded
    assert stranger in prompt and "I turn to her" in prompt and "She says the ferry" in prompt
    person = world.named("Cui Su", "person")
    assert person["about"] == "ferryman" and person["place"] == world.thing(who["party"])["place"]
    assert world.one("SELECT 1 FROM knows WHERE who=? AND thing=?", who["player"], person["id"])


def test_an_empty_day_has_four_choices_without_random_ways(play, monkeypatch):
    """A free morning still offers four different moves, and only a counted answer draws Ways."""
    monkeypatch.setattr(pace, "left", LEFT)
    who = play.born()
    world = play.game.world
    with world.saving():
        one = world.thing(who["player"])
        world.change(one["id"], data=one["data"] | {"trial": "refused"})
    scene_is(play, who, 0)
    replies = "SOMEBODY | I speak to the gateman."
    play.act(who, "The gateman yawns.", replies)
    scene = gm.Scene(world, who["party"], who["player"])
    picture = nearby.Picture(scene)
    choices = scene.offered()["choices"]
    assert not picture.todo and len(set(choices)) == 4 and choices[-1] == "I speak to the gateman."
    for words in choices[:-1]:
        assert picture.choose(words, None) == next(row.command() for row in picture.here if row.move == words)
    assert "NEXT |" not in play.asked[-1] and "SOMEBODY |" in play.asked[-1]
    assert "NEXT" in dao.four(scene, 10, False, True)[1] and "NEXT" not in dao.four(scene, 10, True, True)[1]
    play.act(who, "He nods.", replies, text=choices[-1])
    # The game sets aside the unused moves. A model writing a question need only see the new passage.
    assert set(nearby.Picture(gm.Scene(world, who["party"], who["player"])).unused) == set(choices[:-1])
    assert not any(move in play.asked[-1] for move in choices)
    # The previous passage cannot supply an old move to the recorder either.
    assert "The gateman yawns." not in play.asked[-2] and "He nods." in play.asked[-2]
    assert "The gateman yawns." not in play.asked[-1] and "He nods." in play.asked[-1]


def test_the_opening_and_choices_leave_unseen_details_for_the_player_to_find(play):
    who = play.born("Wen Su is mending a boot.", "SELF | I stretch.\nPLACE | I look around.\nSOMEBODY | I ask Wen Su about the boot.",
                    "TIME | 1 minute\nPERSON | Wen Su | delivers the night mail | | here")
    opening, choices = play.asked[0], play.asked[-1]
    world = play.game.world
    wen = world.named("Wen Su", "person")
    assert "night mail" not in wen["about"]
    with world.saving():
        world.change(wen["id"], hidden="delivers the night mail")
    scene = gm.Scene(world, who["party"], who["player"])
    assert list(scene.offered()["ways"])[-1] == pace.BEGIN and nearby.Picture(scene).choose(pace.BEGIN, None) == ("climb", "")
    assert scene.place["name"] in opening and "NEARBY\n" not in opening and "MORE RECORDS AND PAGES" not in opening
    assert "Wen Su is mending a boot." in choices and "night mail" in scene.page(None) and "night mail" not in scene.seen()


def test_choices_come_with_every_passage_and_a_mistake_can_be_put_right(play, monkeypatch):
    who = play.born("A gate.\n\nA bunk is nine merit.", "SOMEBODY | I knock.", "TIME | 5 minutes")
    play.game.world.change(who["player"], data=play.game.world.thing(who["player"])["data"] | {"coin": 5})
    seen = play.game.view(who["party"], who["player"])
    assert seen["lines"][0]["text"] == "A gate.\n\nA bunk is nine merit."
    offers = seen["lines"][0]["data"]
    assert len(offers["choices"]) == 4 and offers["ways"]["I knock."] == "SOMEBODY" and offers["choices"][-1] == pace.BEGIN
    assert not [line for line in seen["lines"] if line["kind"] == "mark"]  # a price is not yet a payment
    purse = seen["you"]["coin"]
    seen = play.act(who, "Two copper, and the bunk is yours. She yawns.", "COIN | you | -2 CC | bunk")
    assert seen["you"]["coin"] == purse
    fixed = play.act(who, "I did charge you twice.\nCOIN | you | +2 CC | charged twice", kind="ask")
    assert fixed["you"]["coin"] == purse and fixed["lines"][-1]["kind"] == "aside"

    monkeypatch.setattr(pace, "left", LEFT)  # two who go together: what one asks the other is for that one's own player to answer
    # Release the current passage only once the newcomer is actually waiting for it.
    waiting, telling = threading.Event(), play.game._telling
    with monkeypatch.context() as joining, ThreadPoolExecutor(1) as worker:
        def occupied(party):
            busy = telling(party)
            if busy:
                waiting.set()
            return busy

        joining.setattr(play.game, "_telling", occupied)
        play.game._show(who["party"], busy=True)
        arrival = worker.submit(play.born, "She looks up.", party=who["party"])
        try:
            assert waiting.wait(20)
        finally:
            play.game._show(who["party"], busy=False)
        friend = arrival.result()["player"]
    left = lambda: play.game.world.thing(who["party"])["data"]["scene"]
    assert left() == 6 and (name := play.game.world.thing(friend)["name"])
    seen = play.act(who, "The others look round.", "HOLD | I nod.", text="I ask her who she is.")
    passage, _, *four = play.asked[-4:]  # everybody there has choices of their own, and only hers answer what she was asked
    assert seen["lines"][-1]["data"] == {"to": friend, "choices": ["I nod."], "ways": {"I nod.": "HOLD"}} and f"Stop before {name} has answered" in passage and left() == 6
    back = [one for one in four if "asks who you are." in one.rpartition("What could the character do next?")[2]]
    assert len(back) == 1 and "AWAY" not in back[0].rpartition("What could the character do next?")[2]
    assert "Secret:" in passage and "Secret:" not in "".join(four)  # the choices know what the player knows
    play.act(who, "The clerk yawns.")
    assert f"leave it to their player what {name} says" in play.tellings[-1] and left() == 5
    assert gm.named("He Yun", "Yun looks up.") and not gm.named("He Yun", "He looks up.")  # a family name can be a word

    world = play.game.world  # each may go their own way and come back, and has read what they were there for
    now, told = lambda: {"party": world.thing(friend)["data"]["party"], "player": friend}, lambda one: " ".join(line["text"] for line in play.game.view(**{f"{key}_id": each for key, each in one.items()})["lines"])
    play.act(now(), "You come out at the river.", kind="part")
    assert now()["party"] != who["party"] and f"{name} goes on alone" in told(who) and "at the river" not in told(who) and "goes on alone" not in told(now())
    play.act(who, "The clerk sleeps.")
    assert f"Since that passage {name} has gone" in play.tellings[-1]
    seen = play.act(now(), "The ferry leaves.", text="I wait.")
    assert "The clerk yawns." not in play.tellings[-1] and "The clerk yawns." not in told(now()) and "The clerk sleeps." not in play.tellings[-1] and not seen["others"]
    assert [(one["id"], one["near"]) for one in seen["elsewhere"]] == [(who["player"], True)]

    def goes():
        with world.turn:  # a passage is being told somewhere, and the press is seen all the same: a second one is told so
            play.game.play(alone := now()["party"], friend, str(who["player"]), "join")
            with pytest.raises(ValueError, match="still answering"):
                play.game.play(alone, friend, str(who["player"]), "join")
    play._run(("You find them asleep.",), goes)
    assert now()["party"] == who["party"] and "The clerk sleeps." not in play.tellings[-1] and all(text in play.tellings[-1] for text in ("The ferry leaves.", "whom they know well"))
    assert "The ferry leaves. " in (mine := told(now())) and "You find them asleep." in mine and "The clerk sleeps." not in mine
    assert "The clerk sleeps. " in (theirs := told(who)) and f"{name} comes in" in theirs and "find them asleep" not in theirs and "The ferry leaves." not in theirs and f"{name} goes to " not in mine and "You come to " in mine and "comes to " not in theirs
    with monkeypatch.context() as soon:
        soon.setattr(gm, "ENOUGH", 9), soon.setattr(gm, "KEEP", 1)
        play.act(who, "They sit up.", "TIME | 1 minute", text="I wake her.")  # the "you" of the last passage is whoever it was told to
    assert f"Stop before {name} has answered" in play.tellings[-1]
    play.act(now(), "The river once more.", kind="part")  # a summary of what they were not there for does not go with them, and what it covers is not lost to them
    assert "I wake her." not in play.tellings[-1] and all(text in play.tellings[-1] for text in ("The ferry leaves.", "You find them asleep."))


def test_a_walk_and_a_spoken_start_leave_the_others_where_they_were(play, monkeypatch):
    monkeypatch.setattr(gm, "ENOUGH", 99)
    one = play.born()
    friend = play.born(party=one["party"])["player"]
    now = lambda player: play.game.view(play.game.world.thing(player)["data"]["party"], player)
    before = now(friend)
    play.stage(one, ("PLACE", "Mill", "a turning wheel"))
    play.act(one, "You walk to the mill.", text="I walk for two hours to the Mill.")
    walker, waiting = now(one["player"]), now(friend)
    assert walker["place"]["name"] == "Mill" and waiting["place"] == before["place"]
    assert waiting["elapsed"] == "2 hours have passed." and not walker["elapsed"]
    two = play.born()
    stays = play.born(party=two["party"])["player"]
    play._run(("BEGINS", "The stair."), lambda: play.game.play(two["party"], two["player"], "I begin the trial."))
    waiting = now(stays)
    assert now(two["player"])["you"]["trial"] == "climbing" and waiting["you"]["trial"] == "waiting"
    assert waiting["gate"] and not waiting["others"]
    three = play.born()
    left = play.born(party=three["party"])["player"]
    play.act(three, "YES", "They reach a hollow.", text='I say, "Wait for me here." I walk southwest for one day.')
    waiting = now(left)
    assert waiting["place"]["id"] != now(three["player"])["place"]["id"] and "“Wait for me here.”" in waiting["lines"][-1]["text"]  # they still hear what is said on the way out
    four = play.born()
    other = play.born(party=four["party"])["player"]
    play.stage(four, ("PLACE", "Weir", "white water"))
    here, written = now(other)["place"], table.Table._each

    def meanwhile(*args):  # whoever stays has said what they do next before it is written down that the first one has gone
        monkeypatch.setattr(table.Table, "_each", written)
        play.game.play(four["party"], other, "I count the carts.")
        return written(*args)
    monkeypatch.setattr(table.Table, "_each", meanwhile)
    # The second passage can start before the first recorder. Neither recorder has anything to add.
    ask = models.ask
    monkeypatch.setattr(models, "ask", lambda model, system, *a, **kw: "NONE" if system.startswith(gm.RECORDS.splitlines()[0]) else ask(model, system, *a, **kw))
    play._run(("You walk to the weir.", "Nine carts."), lambda: play.game.play(four["party"], four["player"], "I walk to the weir."))
    waiting, walker = now(other), now(four["player"])
    texts = lambda view: [line["text"] for line in view["lines"]]
    assert waiting["place"] == here and {"I count the carts.", "Nine carts."} <= set(texts(waiting)) and "Weir" not in texts(waiting)
    assert walker["place"]["name"] == "Weir" and "Weir" in texts(walker) and "Nine carts." not in texts(walker)


def test_a_model_moves_only_after_a_person_and_reads_only_its_own_page(play, monkeypatch):
    game, queue = play.game, []
    monkeypatch.setattr(game.friends, "submit", lambda fn, *args: queue.append(lambda: fn(*args)))
    monkeypatch.setattr(models, "ready", lambda row: True)
    me = play.born("You hide your money.", "TIME | 5 minutes")
    friend = play._run(("A quiet carter.", "You arrive.", "HOLD | I nod."), lambda: friends.add(game, me["player"], "glimmer"))
    who = friend["player"]
    assert not queue and game.world.thing(who)["data"]["played_by"] == "glimmer"
    play.act(me, "You wave.", "HOLD | I sit.", text="I wave.")
    assert len(queue) == 1
    at = len(play.asked)
    moves = friends.page(game.view(friend["party"], who))[1]
    at_move = moves.index("I nod.") + 1
    play._run((f"{at_move}.", "You nod.", "TIME | 1 minute"), queue.pop())
    assert "You hide your money." not in play.asked[at] and f"{at_move}. I nod." in play.asked[at] and "I sit." not in play.asked[at]
    assert not queue and game.world.one("SELECT text FROM line WHERE who=? AND kind='you'", who)["text"] == "I nod."
    friends.control(game, who, "rest")
    play.act(me, "The rain stops.")
    assert not queue
    friends.control(game, who, "play")
    play.act(me, "You stand up.")
    assert len(queue) == 1
    friends.control(game, who, "take")
    queue.pop()()
    assert not game.world.thing(who)["data"].get("played_by")
    play.act(friend, "You walk on.")
    assert not queue


def test_recalling_another_player_cannot_read_their_notes(play, monkeypatch):
    """Recall of a similar subject must not bring back another player's personal facts."""
    who, world = play.born(), play.game.world
    other = play.born()["player"]
    with world.saving():
        world.note(other, "The hidden key is mine.")
    note = world.one("SELECT id FROM note WHERE thing=? ORDER BY id DESC LIMIT 1", other)
    scene = gm.Scene(world, who["party"], who["player"])
    monkeypatch.setattr(world, "recall", lambda *args, **kwargs: [] if kwargs else ["n" + str(note["id"])])
    assert not scene._older("I hunt for a hidden key.", None, set())


def test_private_reading_only_updates_its_readers_journal_and_calendar(play):
    from story import arts, feasts, journal
    reader, world = disciple(play)
    other, _ = disciple(play, party=reader["party"])
    scene = gm.Scene(world, reader["party"], reader["player"])
    title = next(iter(feasts.every()))
    key, move = next((key, row) for key, row in journal.library.techniques().items() if key not in arts.held(scene.actor))
    play.act(reader, f"The note gives the date of {title} and describes {move['name']}.", text="I read the note to myself.")
    for who in (reader, other):
        data = world.thing(who["player"])["data"]
        assert (title in data.get("year", {})) == (who is reader)
        assert (key in data.get("heard", {})) == (who is reader)


def test_everybody_reads_the_story_through_their_own_eyes_and_has_choices_of_their_own(play):
    def hear(system, question, shape):
        assert "house" not in question and "Hold on" not in question
        return "Lin waves."

    assert eyes.notice({"name": "Lin"}, {"name": "Wei"}, 'I think "my house" and wave, calling “Hold on!”', hear) == 'Lin waves. “Hold on!”'
    assert eyes.notice({"name": "Lin"}, {"name": "Wei"}, 'I think, "He lies."', lambda _, asked, shape: "NONE." if "He lies" not in asked else asked) == ""
    for move in ('I nod. "Will you come?"', 'I nod, "Will you come?"'):
        assert eyes.notice({"name": "Lin"}, {"name": "Wei"}, move, hear) == 'Lin waves. “Will you come?”'
    who = play.born()
    party, me = who["party"], who["player"]
    lines = lambda player: play.game.view(party, player)["lines"]
    texts = lambda player: [line["text"] for line in lines(player)]
    named = lambda player: play.game.world.thing(player)["name"]
    mine = named(me)
    play.act(who, "You knock.", text="I knock, and think of my debts.")
    other = play.born("You have left the goose farm.", party=party)["player"]
    assert texts(other) == [f"You come to {mine}", "You have left the goose farm."]  # what was told before they came is not theirs
    comes = texts(me)[-1]
    assert comes.startswith(f"{named(other)} comes in") and "goose farm" not in comes
    assert texts(me)[-2:] == ["You knock.", comes]
    play.act({"party": party, "player": other}, "You wave at Honeypot.", "HOLD | I nod.", "PERSON | Honeypot | in red", text="I wave, and think of geese.")
    knows = lambda player: [row["name"] for row in play.game.view(party, player)["known"]]
    assert "Honeypot" in knows(other) and "Honeypot" not in knows(me)
    assert texts(other)[-2:] == ["I wave, and think of geese.", "You wave at Honeypot."] and texts(me)[-2:] == [comes, f"{named(other)} waves."]
    assert lines(me)[-1]["data"] == {"type": "sight"} and "I nod." in lines(other)[-1]["data"]["choices"]
    assert "I nod." not in str(lines(me)) and "think of geese" not in str(lines(me))
    before = texts(me)
    play.act({"party": party, "player": other}, "No.", kind="ask", text="Can I fly?")
    assert texts(me) == before and texts(other)[-2:] == ["Can I fly?", "No."]
    with play.game.world.saving():  # as it was kept when they shared one page
        play.game.world.db.execute("UPDATE line SET data=? WHERE kind='gm' AND who=?", (json.dumps({"who": other, "choices": ["I bow."], "ways": {"I bow.": "BEND"}}), other))
    play.game._begun()
    assert "You have left the goose farm." not in texts(me) and "I bow." not in str(lines(me))
    assert next(row for row in reversed(lines(other)) if row["kind"] == "gm")["data"] == {"choices": ["I bow."], "ways": {"I bow.": "BEND"}}
    now = lambda player: play.game._now(party, player)
    with play.game.changed:
        play.game._takes(party, other, "I sing.", "you")
    assert (now(other)["you"], now(me)["you"], now(me)["busy"]) == ("I sing.", "", True)
    play.game._show(party, busy=False, eyes=[me])
    assert now(me)["busy"] and not now(other)["busy"]  # it is still being told anew


def test_a_moment_worth_it_is_painted_and_whoever_comes_back_looks_the_same(play, monkeypatch):
    out, card, painted = io.BytesIO(), [None], []
    pictures.Image.new("RGB", (3, 2)).save(out, "PNG")
    card[0] = out.getvalue()
    monkeypatch.setattr(pictures, "paint_scene", lambda words, people, done, land, **size: (painted.append((words, [path.stem for path, _ in people])), done(card[0] if "China" in land else None)))
    monkeypatch.setattr(pictures, "APART", 1)
    who = play.born()
    me = play.game.world.thing(who["player"])
    seen = play.act(who, "Granny Mo stands in the gate.", "PERSON | Granny Mo | keeps the gate | | here\nTIME | 5 minutes",
                    f"PICTURE | Granny Mo, {me['name']} | Granny Mo bars a gate with a broom, and {me['name']} looks up at Mo.", "Bent, in blue.", "Thin, in grey.")
    mo = next(one for one in seen["known"] if one["name"] == "Granny Mo")
    assert [faces for _, faces in painted] == [[], [], [str(mo["id"]), str(me["id"])]]
    assert "Bent, in blue." in painted[0][0] and "Thin, in grey." in painted[1][0]
    assert "Granny Mo" not in painted[2][0] and me["name"] not in painted[2][0]
    line = seen["pictures"]["lines"][0]
    assert mo["face"] and seen["you"]["face"] and next(one for one in seen["lines"] if one["id"] == line)["data"]["picture"] and f"{me['name']} (you, a {peoples.called(me)}), Granny Mo" in play.asked[-3]
    play.act(who, "She sweeps.")  # so soon after a picture, nobody asks about another
    card[0] = None  # somebody plays on the card: the story goes on without a picture
    assert play.act(who, "She burns the broom.", "TIME | 5 minutes", "PICTURE | Granny Mo | Granny Mo holds a burning broom.")["pictures"]["lines"] == [line]
    assert [faces for _, faces in painted[3:]] == [[str(mo["id"])]]
    assert "burning broom" in painted[3][0] and "Granny Mo" not in painted[3][0]


def test_whoever_turns_to_another_passage_hears_it_at_once_and_what_was_read_is_kept(tmp_path, monkeypatch):
    speaks = """import sys, time
with open(sys.argv[2], "w") as file:
    for word in sys.stdin.read().split():
        print(sys.argv[1], word, end=".", file=file, flush=True)
        time.sleep(60 * (word == "slow"))"""  # says a text back, and goes on for a minute after this one word

    async def hear():
        slow = voice.listen(1, tmp_path / "voice" / "line-1-queen.mp3", "slow or not", "queen")
        assert await anext(slow) == b"queen slow."
        assert b"".join([piece async for piece in voice.listen(1, other, "*Qi.*\n\n◇", "queen")]) == b"queen Chi.."
        assert [piece async for piece in slow] == []

    other = tmp_path / "voice" / "line-2-queen.mp3"
    monkeypatch.setattr(voice, "SPEAKS", (sys.executable, "-c", speaks))
    asyncio.run(hear())
    assert other.read_bytes() == b"queen Chi.."


CODEX = """#!/usr/bin/env python3
import json, sys
say, asked = lambda **what: print(json.dumps(what), flush=True), {}
for line in sys.stdin:
    call = json.loads(line)
    given, thread = call.get("params", {}), call.get("params", {}).get("threadId")
    if call["method"] == "thread/start":
        asked[thread := f"thread {len(asked)}"] = [given["model"]]
    elif call["method"] == "thread/inject_items":
        asked[thread] += [item["role"] + ": " + item["content"][0]["text"] for item in given["items"]]
    if "id" in call:
        say(id=call["id"], result={"thread": {"id": thread}, "turn": {"id": "turn"}})
    if call["method"] == "turn/start":
        asked[thread][0] += " " + given["effort"]
        asked[thread].append(given["input"][0]["text"])
        waiting = [one for one in asked if asked[one][-1] in ("first", "second")]
        for one in waiting * (len(waiting) > 1) + [thread] * (given["input"][0]["text"] == "more"):
            say(method="item/agentMessage/delta", params={"threadId": one, "delta": " / ".join(asked[one])})
        for one in reversed(waiting * (len(waiting) > 1)):
            say(method="item/agentMessage/delta", params={"threadId": one, "delta": "."})
            say(method="turn/completed", params={"threadId": one, "turn": {"error": None}})
        if given["input"][0]["text"] == "last":
            say(method="turn/completed", params={"threadId": thread, "turn": {"error": {"message": "The plan is used up."}}})
"""


def test_luna_answers_several_questions_at_once(tmp_path, monkeypatch):
    (tmp_path / "codex").write_text(CODEX)
    (tmp_path / "codex").chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path), prepend=":")
    row = next(row for row in models.listed(tmp_path) if row["id"] == "luna") | {"key": tmp_path / "auth.json"}
    with ThreadPoolExecutor(2) as both:
        first, second = both.submit(models.ask, row, "Tell.", ["first"]), both.submit(models.ask, row, "Tell.", ["a", "b", "second"])
    assert (first.result(), second.result()) == ("gpt-6-luna low / first.", "gpt-6-luna low / user: a / assistant: b / second.")
    assert models.ask(row, "Tell.", ["more"], lambda text: True) == "gpt-6-luna low / more"  # it has said enough
    sol = next(row for row in models.listed(tmp_path) if row["id"] == "sol") | {"key": tmp_path / "auth.json"}
    assert models.ask(sol, "Tell.", ["more"], lambda text: True) == "gpt-6.2-sol medium / more"
    with pytest.raises(OSError) as problem:
        models.ask(row, "Tell.", ["last"])
    notice = models.silent(row, problem.value)
    assert "Luna" in notice and "The plan is used up." in notice


def test_a_turn_cut_off_by_a_restart_is_played_when_the_game_is_back(play, tmp_path):
    who = play.born()
    with play.game.world.saving():
        play.game.world.set("playing", {str(who["party"]): [who["player"], "I ring the bell.", "you"]})
    play.left.extend(("It rings.", "TIME | 1 minute"))
    again = table.Table(tmp_path, play.game.world.bodies)
    begun()
    begun("_turn", "_goes")
    assert not play.left and not again.live[who["party"]]["busy"]
    with again.world.turn:
        assert [line["text"] for line in again.view(who["party"], who["player"])["lines"]][-2:] == ["I ring the bell.", "It rings."]
    assert not again.world.setting("playing")


def test_a_new_world_waits_with_a_month_of_its_own_behind_it(tmp_path, monkeypatch):
    monkeypatch.setattr(routes, "Bodies", lambda *_: Sheets(tmp_path))
    read = []
    monkeypatch.setattr(models, "embed", lambda texts, patience: read.extend(texts) or [[1.0] + [0.0] * 767] * len(texts))
    monkeypatch.setattr(table.Table, "play", lambda *_, **__: None)
    monkeypatch.setattr(table.Table, "write", lambda *_: None)
    monkeypatch.setattr(table.ground, "laid", lambda place, *_: {"ground": {"place": "meadow", "lights": "few", "name": place["name"]}})
    monkeypatch.setattr(models, "ready", lambda row: False)
    app = FastAPI()
    routes.register_story_routes(app, settings=SimpleNamespace(data_dir=tmp_path), tabletop=None)
    call = TestClient(app)
    app.state.static_build = SimpleNamespace(build="today")
    assert '/story/static/story.js?v=today"' in call.get("/story").text  # a page with older code than the game loads again
    first, = call.get("/api/story").json()["worlds"]
    begun()
    book_read = [text for text in read if text.startswith("title: none | text: ") and text.removeprefix("title: none | text: ") in book.pages().values()]
    born = lambda number: call.post("/api/story/lives", json={"once": str(number), "world": number, "life": call.get(f"/api/story/draw?region=empire&world={number}").json()}).json()["player"]
    one = born(0)
    assert born(0) == one  # the page had not heard the answer and asked again
    call.put("/api/story/masters", json={"id": "luna"})
    new, old = call.get("/api/story").json()["worlds"]
    assert old["reign"] == first["reign"] != new["reign"] and new["number"] == 1 and call.get("/api/story/masters").json()["chosen"] == "luna"
    master = lambda number: call.get(f"/api/story/masters?world={number}").json()["chosen"]
    assert master(0) == master(1) == "luna"  # neither has a choice of its own yet
    call.put("/api/story/masters", json={"world": 0, "id": "deepseek-friends"})
    other = born(1)
    call.put("/api/story/masters", json={"id": "sundance"})
    lives = call.get("/api/story").json()["lives"]
    assert (master(0), master(1), master(2)) == ("deepseek-friends", "luna", "sundance")
    assert {life["id"]: life["world"] for life in lives} == {one: 0, other: 1}
    seen = call.get(f"/api/story/lives/{other}").json()
    assert seen["you"]["id"] == other and seen["world"] == 1
    begun()  # two tables at one world, as only here, would write over each other's heads
    assert book_read and [text for text in read if text in book_read] == book_read  # the second world has the book from the first
    theirs = table.Table(tmp_path / "story", Sheets(tmp_path), 1).world  # a character sheet belongs to the life that woke with it, until that life is deleted
    begun()
    keeper = theirs.things("kind='person'")[0]
    with theirs.saving():
        theirs.change(other, data=theirs.thing(other)["data"] | {"project": "theirs"})
        theirs.change(keeper["id"], data=keeper["data"] | {"project": "a person's"})
    assert app.state.living_in_story("theirs") == theirs.thing(other)["name"] and not app.state.living_in_story("nobody's")
    assert call.delete(f"/api/story/lives/{other}").json()["ok"]
    assert [life["id"] for life in call.get("/api/story").json()["lives"]] == [one] and not app.state.living_in_story("theirs")
    assert app.state.living_in_story("a person's") == keeper["name"]
    game, land = table.Table(tmp_path / "story", Sheets(tmp_path), 2), mortal.region("empire")
    begun()
    with game.world.turn:
        game.world.set("lived empire", game.world.now // 1440 - 1)
        game._go_on(land)
    dealt = [row["at"] // 1440 for row in game.world.rows("SELECT at FROM event ORDER BY at")]
    assert game.world.now // 1440 - dealt[0] == days.PAST - 1 and len(dealt) > 2 * days.PAST and not game.world.setting("signs")
    with game.world.saving():
        game.world.set("signs", 1)
    assert not table.Table(tmp_path / "story", Sheets(tmp_path), 2).world.setting("signs")  # nobody was born there, so it begins anew when the game does
    begun()


def test_what_has_happened_in_one_world_happens_in_no_other(tmp_path, monkeypatch):
    monkeypatch.setattr(mortal, "chance", random.Random(1))
    riddle = fresh.kinds("empire")["mystery"]
    case = riddle.books[1]
    read = lambda story: riddle.reads({}, *next(fresh._blocks(riddle.shows(story))))
    assert read(case) == case
    # Reject mismatched evidence, a named suspect's trade and a trace copied from a different clue.
    tag, place, trace = case["clues"][1]
    copied = next(text for other in riddle.books for kind, _, text in other["clues"] if kind != tag and fresh._runs(text))
    for clue in (["unrelated", place, trace], [tag, place, case["who"]["did"][0]], [tag, place, copied]):
        assert not read(case | {"clues": [case["clues"][0], clue, *case["clues"][2:]]})
    one, other = fresh.Shelf(tmp_path), fresh.Shelf(tmp_path)  # two worlds on the same computer
    this = fresh.kinds("empire")["duties"]
    told = [fresh.name([one, other][turn % 2].take("empire", "duties")) for turn in range(len(this.books))]
    assert len(set(told)) == len(told)
    new = [this.shows({**this.books[0], "title": title, "wrongs": this.books[0]["wrongs"][:many]}) for title, many in (("Wash the bell", 3), ("Half a thing", 2), (told[0], 3))]
    one.write("empire", "duties", lambda writer, asked: "\n\n".join(new))
    assert other.take("empire", "duties")["title"] == "Wash the bell" and "duties" in one.lacks("empire")
    assert fresh.name(one.take("empire", "duties")) in told  # only when there is nothing left at all


def test_what_happened_today_is_told_without_a_move(play, monkeypatch):
    who, world = disciple(play)
    play.act(who, "Yes, both of them.", kind="ask", text="Is the ladder still there?")
    with world.saving():
        world.set("clock", world.now + 3 * 1440)
    play.act(who, 'Old Fu says, “The ferry leaves at noon.”', "PERSON | Old Fu\nSAID | Old Fu to you | The ferry leaves at noon.", text="I ask Old Fu when to cross.")
    assert world.named("Old Fu", "person")["about"] == ""
    play.stage(who, ("PROMISE", "you to Old Fu", "Return his oar"))
    with world.saving():
        for _ in range(81):
            play.game._line(who["party"], "gm", who["player"], "Rain.")
        play.game._line(who["party"], "you", who["player"], "I try to buy the inn.")
        play.game._line(who["party"], "gm", who["player"], "You own the inn now, for ten coppers.")
        play.game._line(who["party"], "note", who["player"], "Two copper for a meal.", {"type": "coin"})
    now, lines, calls = world.now, len(world.rows("SELECT id FROM line")), len(play.asked)
    play.left[:] = ["NOW | You're back at the inn.\nDID | Afternoon | Old Fu said the ferry leaves at noon.\nDID | Afternoon | You paid two copper for a meal.\nOPEN | Buy an inn.", OSError()]
    recap = play.game.today(who["player"])
    assert recap == {"now": gm.Scene(world, who["party"]).today()["now"], "did": [["Afternoon", "Old Fu said the ferry leaves at noon."], ["Afternoon", "You paid two copper for a meal."]], "open": ["you to Old Fu: Return his oar"]}
    source = play.asked[-1]
    assert 'Old Fu said “The ferry leaves at noon.”' in source and "Two copper for a meal." in source and "You chose" in source
    assert all(word not in source for word in ("own the inn", "ladder", "Rain.", "I sit for five minutes."))
    plain = play.game.today(who["player"])
    assert plain["did"][-1][1] == "Two copper for a meal." and gm.Scene(world, who["party"]).place["name"] in plain["now"]
    assert len(play.asked) == calls + 2 and not play.left
    assert (world.now, len(world.rows("SELECT id FROM line"))) == (now, lines)
    monkeypatch.setattr(gm, "ENOUGH", 2), monkeypatch.setattr(gm, "KEEP", 1)
    with world.saving():
        play.game._line(who["party"], "gm", who["player"], "The inn is yours.")
    play.game._tidy(gm.Scene(world, who["party"]))
    saved = world.one("SELECT text FROM summary WHERE party=? ORDER BY id DESC", who["player"])["text"]
    assert "I try to buy the inn." in saved and "Two copper for a meal." in saved and "own the inn" not in saved
    assert 'Old Fu said “The ferry leaves at noon.”' in saved and len(play.asked) == calls + 2
    with world.saving():
        world.set("clock", world.now + 7 * gm.DAY)
    assert 'Old Fu said “The ferry leaves at noon.”' in gm.Scene(world, who["party"]).story()
    assert not play.game.today(who["player"])["did"] and len(play.asked) == calls + 2
