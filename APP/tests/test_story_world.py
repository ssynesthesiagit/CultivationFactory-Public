"""The Story: what the game master records stays in the world, and the dice decide who lives."""

import asyncio
from concurrent.futures import Future, ThreadPoolExecutor
import io
import itertools
import json
import random
import re
import sys
import threading
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from combat import aspect_versions, immortal
from creation.forging import PIECES
from creation.ways import Ways
from story import afar, arts, atlas, bands, beasts, bets, body, book, calling, cargo, caves, cities, cores, courses, crossing, danger, dao, days, doors, families, fight, folds, forbidden, forming, fresh, gm, great, ground, groves, halls, heaven, heights, herbs, hidden, houses, insight, journal, lanes, libraries, manuals, masterworks, meets, mind, models, mortal, mysteries, own, pace, peoples, pictures, powers, purse, realm, roads, roots, routes, sales, scars, sect, signs, slip, souls, standing, stones, table, tales, treasures, trial, voice, walking, walls, war, wilds

pytestmark = pytest.mark.filterwarnings("error::pytest.PytestUnhandledThreadExceptionWarning")  # turns are played in a thread
QI = "Qi Cultivation"  # the path that everybody walks here who wakes


class Sheets:
    """Stands in for the game's own character sheets, which need the whole game around them."""
    ARTS = ["ASH_TAL_ASHEN_BURIAL", "ASH_TAL_CINDER_BURST", "ASH_TAL_CREMATION_PRISON", "ASH_TAL_RUINOUS_ASH"]
    HOME = {"id": "HOME", "name": "What home taught", "way": "Way of Air", "aspect": "tianxia.aspect.air", "art": "AIR_BASE_WIND_LASH", "arts": dict.fromkeys(dao.PATHS, ARTS)}

    VERSIONS = [{"id": "version.air.breath_bound_scripture", "group": "Way of Air", "name": "Breath-Bound Scripture", "line": "Hold your breath."},
                {"id": "version.water.salt_bitter_scripture", "group": "Way of Water", "name": "Salt-Bitter Scripture", "line": "Water burns wounds."},
                {"id": "version.water.mercy_rain_scripture", "group": "Way of Water", "name": "Mercy-Rain Scripture", "line": "Water heals."}]

    def __init__(self, folder):
        self.ways = Ways(folder / "ways")
        self.kept, self.rose, self.fights, self.borne, self.goes, self.brings, self.written, self.cores = {}, [], [], {}, {"won": 0}, {}, [], {}

    def offer(self, background, ways):
        return {"homes": [self.HOME], "ways": {way: {path: {"arts": self.ARTS, "homes": ["HOME"]} for path in dao.PATHS} for way in ways}}

    def build(self, one, learned=(), **_):
        data = one["data"]
        self.kept[one["name"]] = {"level": 1, "pb": 2, "hp": 8 + mortal.mod(data["abilities"]["CON"]), "die": 8, "pools": {"Qi": 2}, "key": "WIS", "scores": data["abilities"], "method": "Outer Gate Root Method", "learned": {"tianxia.aspect.ash": 3, dao.aspects()[data["aspect"]]["record"]: 3}, "walks": (),
                                  "skills": {name: mortal.mod(data["abilities"][mortal.SKILLS[name]]) + 2 for name in data["trained"] if name in mortal.SKILLS}, "insights": [], "raised": [], "foundation": None, "own": [],
                                  "versions": [],
                                  "arts": ["tianxia.path.qi_cultivation.feature.qi_sensing", "ASH_BASE_CINDER_BRAND", *learned], "open": [key for key in self.ARTS if key not in learned], "asks": {self.ARTS[0]: [{"id": "gate", "name": "Locking Gate"}]}}
        return one["name"]

    def of(self, one):
        if "project" not in one["data"]:
            return mortal.body(one["data"])
        kept = self.kept[one["data"]["project"]]
        return {**kept, "paths": {QI: {"level": kept["level"], "key": "WIS", "pool": "Qi"}}, "met": self.ways.of(one["data"]["project"])}

    meets = body.Bodies.meets

    def notes(self, one):
        return [{"id": text, "text": text} for text in self.written]

    def note(self, one, text):
        self.written.remove(text) if text in self.written else self.written.append(text)

    def learn(self, one, art):
        mine, (art, _, self.which) = self.kept[one["data"]["project"]], art.partition("=")
        mine["arts"], mine["open"] = [*mine["arts"], art], [key for key in mine["open"] if key != art]
        mine["learned"] = mine["learned"] | {(way := arts.art(art)["aspect"]): mine["learned"].get(way, 0) + 1}
        one["body"] = self.of(one)

    def records(self, one, art, book):  # out of a book alone, so it does not count for its Way
        mine = self.kept[one["data"]["project"]]
        learned = mine["learned"]
        self.learn(one, art)
        mine["learned"] = learned
        one["body"] = self.of(one)

    def first(self, one, aspect):
        return ["tianxia.talent.air.cutting_wind_cutting", "tianxia.talent.air.clear_the_air_flowing_step"]

    def opens(self, one, aspect, art):
        self.kept[one["data"]["project"]]["learned"][aspect] = 1
        self.learn(one, art)

    def refuses(self, one, method):
        return ""

    def turns(self, one, method, book):
        self.kept[one["data"]["project"]]["method"] = dao.methods()[method]["name"]
        one["body"] = self.of(one)

    sources, compiled = {ARTS[1]: {"aspect_id": "ash"}}, lambda self, design: {"effects": [{"type": "damage"}]}  # the forge, too

    def cost(self, design):
        return {"cp": 2, "complexity": 2}

    def text(self, design):
        return ["One foe within 60 feet takes 2d6 fire damage."]

    def answer(self, design, job, have):
        return {"suggestions": [{**dict.fromkeys(PIECES, []), "primary": self.ARTS[1], "form": "projection", "name": "Cinder Burst, From Afar", "idea": "It ends one foe.", "job": job, "picture": "An open hand.", "lines": self.text(design)}] if job == "finish" else []}

    def smith(self, one):
        return self, self.kept[one["data"]["project"]]["own"]

    def makes(self, one, design):
        self.kept[one["data"]["project"]]["own"].append(own.read(self, design, ()))
        one["body"] = self.of(one)

    FORMS = [{"id": name, "name": name, "grade": grade, "stage": "Awakened", "about": "It is calm.", "saying": "", "does": [{"name": "Iron Answer", "text": "It holds.", "about": "It holds."}],
              "strain": {"name": "Rusted Oath", "feels": "It flakes."}, "mends": ["Oil. Rub it in."]} for name, grade in
             (("Nine Red Gates Body", "Legendary"), ("Iron Oath Skin", "Major"), ("Weak Reed Tendons", "Minor"), ("Sword Bones", "Major"))]

    def ahead(self, one, path):
        known = [*one["body"]["arts"], *(row["id"] for row in one["body"]["versions"])]
        versions = body._versions([row for row in self.VERSIONS if row["id"] in arts.met(one) and not aspect_versions.refused(row["id"], known)])
        return {"versions": versions, "arts": [arts.art(key) for key in one["body"]["open"]], "many": 1, "schools": [], "scores": [], "insights": [], "forms": [], "raised": [], "foundations": self.FORMS * (one["body"]["level"] == 4)}

    def forms(self, one):
        return self.FORMS

    def rise(self, one, path, art, *chosen):
        *growth, form, versions, self.shapes, self.raised = chosen
        self.rose.append(tuple(growth))
        mine = self.kept[one["data"]["project"]]
        mine["versions"] = [*mine["versions"], *(row for row in self.VERSIONS if row["id"] in versions.split())]
        mine.update(level=one["body"]["level"] + 1, hp=one["body"]["hp"] + 6, foundation=next((each for each in self.FORMS if each["id"] == form), one["body"]["foundation"]))
        self.learn(one, art)

    def end(self, one):
        self.kept.pop(one["data"].get("project"), None)

    def drawn(self, one):
        return None  # the player has painted nobody

    def bears(self, one, items):
        self.borne[one["name"]], one["data"]["bears"], self.cores[one["name"]] = [item["name"] for item in items], {}, one["data"].get("core", {}).get("id")

    # Fights: how the next one goes is set by the test

    def outfit(self, world, person):
        pass

    def foe(self, person, level):
        assert "beast" in person["data"] or person["data"]["dao"]  # the arts are chosen by it
        self.kept[person["name"]] = {"level": level, "hp": 8, "versions": [], "arts": [], "own": [], "raised": [], "walks": (), **self.brings}
        return {"project": person["name"], "path": "Body Cultivation", "version": ""}

    def actor(self, one):
        return one["data"]["project"]

    def fight(self, sides, ground, how):
        went = Future()
        went.set_result(self.fought(sides, self.match(sides, ground, how, False)))
        return went

    def match(self, sides, ground, how, by_hand=True):
        self.how, self.hands = how, {self.actor(one) for one in sum(sides, []) if one["kind"] == "player" and by_hand}
        assert all(self.of(one) for side in sides for one in side)
        self.fights.append((*([one["name"] for one in side] for side in sides[:2]), ground["plan"]["name"], by_hand))
        return f"MATCH-{len(self.fights)}"

    def over(self, match):
        return False

    def by_hand(self, match):
        return self.hands

    def plays(self, match, hands):
        self.hands -= {*map(self.actor, hands)}
        return not self.hands

    def fought(self, sides, match):
        """``goes``: the side that wins and, by name, what somebody has left. Of the others, those who lost are down, and whoever stands by has changed nothing."""
        ends = {one["id"]: {"on": number if number < 2 else None, "hp": 5 * (self.goes["won"] in (number, None)), "full": 5, "left": {"Qi": 0}, "dice": None, "pieces": {}, "page": {}, **self.goes.get(one["name"], {})} for number, side in enumerate(sides) for one in side}
        return {"won": self.goes["won"], "rounds": 3, "story": self.goes.get("story", "ROUND 1\nKuang Ren:\n  Iron Palm."), "each": ends}


LEFT, GOES_ON = pace.left, powers.goes_on


def begun():
    """What a table does by itself when it opens is over: it writes into the world, and draws from the same luck."""
    for thread in threading.enumerate():
        if "_wake" in thread.name:
            thread.join()


@pytest.fixture
def play(tmp_path, monkeypatch):
    """A table whose game master answers from a script: one passage, then its records, for each turn."""
    script, prompts = [], []

    def ask(model, system, talk, on_text=None, **_):
        coming = str((script or [""])[0]).split(" ")[0]  # choices are scripted only where a test looks at them
        if system == gm.PLAYER and coming not in gm.OFFERS:
            return ""
        if system == calling.PICK and coming != "Way":
            return "\n".join(f"{name} | It is yours." for name in re.findall(r"^(Way of .+?) \(", talk[-1], re.M)[:calling.MANY])
        for judge, said, otherwise in ((heights.MANNER, "MORTAL WEAKER SHOW", "NO"), (pictures.JUDGE, "PICTURE", "NO"), (fight.JUDGE, "BLOWS", "NO"), (fight.LOOKS, "YES", "NO"), (fight.ABLE, "YES", "NO"), (realm.JUDGE, "OWNED PAID MET", "TURNED"), (souls.JUDGE, "YES", "NO"), (folds.FITS, "YES", "NO"), (beasts.EASED, "BREAKS SUITS", "NO"), (calling.ANSWERED, "ASK", "ANSWER"), (trial.ANSWERS, "WORD OUT", "BODY"), (trial.GOES, "OUT", "IN"), (danger.JUDGE, "Athletics Stealth Constitution Persuasion Insight", "NO"), (danger.GETS, "NO YES", "YES"), (gm.PRESENT, "YES", "NO"), (fight.KILLED, "YES", "NO"), (dao.JUDGE, " ".join(dao.WAYS), "NONE"), (dao.HOLDS, "CARRIED", "HOLLOW"), (sect.FITS, "FITS AGAINST", "NEITHER"), (gm.RANKED, "new", "mortal"), (roots.JUDGE, "WRONG", "SO"), (roots.NAMESAKE, "ANOTHER", "KIN"),
                                       (treasures.SEARCHES, "THE Old", "NO"), (tales.REACHES, "YES", "NO"), (tales.ATTENDS, "NO", "YES"), (treasures.USED, "Nine-Breath Minor", "NOTHING"), (treasures.WHOSE, "now", "now used up | NOBODY" if "burns away" in talk[-1] else "still there | NO"), (great.BIDS, "BID", "NOTHING"),
                                       (pace.LEAVES, "YES", "NO"), (pace.STARTS, "BEGINS", "ELSE"), (pace.SLEEPS, "YES", "NO"), (pace.SEEKS, "YES", "NO"), (walking.SETS_OUT, "YES", "NO"), (pace.MEDITATES, "YES", "NO"), (insight.NAMES, "Cold", "Two Stones in the Sleeve"), (cores.GAVE, "YES", "NO"), (gm.PAID, "paid got nothing", "got for this | +9 CC +9 merit" if "nine merit" in talk[-1].split("Passage:")[-1] else "nothing | 0")):  # a passage with these words must count for nothing where the game has settled the pay, or what was used
            if system == judge and coming not in said.split():
                return otherwise
        if system == pace.TURNS_TO:
            other = talk[-1].removeprefix("Also there: ").partition(",")[0]
            return other if "I ask her" in talk[-1] or f"How it stands: {other} find them" in talk[-1] else "nobody"
        if system == standing.TAKES:  # whoever names it takes it
            things, does = talk[-1].split("\n")[:2]
            return next((one for thing in things.removeprefix("The things: ").split("; ") if (one := thing.partition(" (")[0]).removesuffix(atlas.WALKS) in does), "NOTHING")
        if "\nFACES |" in talk[-1] and coming not in ("BEGAN", "PAST", "FACES"):
            raise OSError
        prompts.append("\n".join(talk))
        answer = script.pop(0)
        if isinstance(answer, Exception):
            raise answer
        if on_text:
            on_text(answer)
        return answer

    def no_embedding(self, texts, patience=0):
        raise OSError

    monkeypatch.setattr(mortal, "chance", random.Random(1))  # the same luck in every run
    monkeypatch.setattr(models, "ask", ask)
    monkeypatch.setattr(table.Table, "write", lambda *_: None)  # background writing has a script of its own
    monkeypatch.setattr(models, "ahead", lambda *_: None)
    monkeypatch.setattr(table.Table, "_embed", no_embedding)
    monkeypatch.setattr(ground, "laid", lambda place, *_: {"ground": {"place": "meadow", "lights": "few", "name": place["name"]}})
    monkeypatch.setattr(days, "begin", lambda world, land: (world.set("clock", 16 * 60), world.set("lived empire", -1), [world.set(f"great {each}", 9999) for each in mortal.LANDS]))  # the first afternoon, nothing before it, and no land has a great beast
    monkeypatch.setattr(hidden, "falls", lambda chance: False)  # nor does anybody stumble on anything
    monkeypatch.setattr(mysteries, "BEGINS", 0)  # and nothing happens that nobody can explain
    monkeypatch.setattr(powers, "goes_on", lambda *_: None)  # and the powerful leave each other alone
    monkeypatch.setattr(pace, "left", lambda *_: 99)  # a matter comes to its end only where a test wants it to

    class Play:
        game = table.Table(tmp_path, Sheets(tmp_path))
        asked, left = prompts, script

        def born(self, *answers, party=None, past=None, land="empire"):
            return self._run(answers or ("A gate.", "A cart.", "TIME | 5 minutes"), lambda: self.game.begin(slip.drawn(self.game.world, land), party, past))

        def act(self, who, *answers, kind="you", text="I act."):
            self._run(answers, lambda: self.game.play(who["party"], who["player"], text, kind))
            return self.game.view(who["party"], who["player"])

        def ways(self, who, *picks):
            """The last answer in the lesson, after which the Ways come."""
            with self.game.world.saving():
                self.game.world.change(who["player"], data={**self.game.world.thing(who["player"])["data"], "answered": len(calling.QUESTIONS) - 1})
            return self.act(who, *picks, "They come to you.", "TIME | 1 minute", text="I want to mend things.")

        def _run(self, answers, start):
            script.extend(answers)
            out = start()
            with self.game.changed:
                self.game.changed.wait_for(lambda: not any(one["busy"] for one in self.game.live.values()))
            with self.game.world.turn:
                away = self.game.away.submit(lambda: None)
            away.result()  # what is fought where no player is has been fought as well
            with self.game.world.turn:
                assert not script, f"the turn asked fewer times than expected: {[one['error'] for one in self.game.live.values()]}"
            return out

    begun()
    return Play()


def test_every_background_draws_a_complete_mortal():
    cost = {8: 0, 9: 1, 10: 2, 11: 3, 12: 4, 13: 5, 14: 7, 15: 9}
    for land, past in itertools.product(mortal.LANDS, mortal.backgrounds()):
        life = mortal.draw(land, past["name"])
        assert sum(cost[score] for score in life["bought"].values()) == 27 and life["rise"] in life["rises"]
        assert life["abilities"] == {key: score + 2 * (key == life["rise"]) for key, score in life["bought"].items()} and mortal.raised_by(life) == {life["rise"]: 2}
        two = {key: score + (key in life["rises"][:2]) for key, score in life["bought"].items()}
        assert sorted(mortal.raised_by({**life, "abilities": two}).values()) in ([1, 1], [2])  # the same scores can sometimes be had both ways
        assert set(past["skills"]) <= set(life["trained"]) and life["equipment"] and (life["coin"] == 0 if land in ("ocean", "desert") else life["coin"] > 0)
        assert not [one for one in (*life["trained"], *life["equipment"]) if one.startswith(("1 ", "one ")) or " or " in one]
        fits = mortal.births(land, past["name"])
        assert life["kin"] and "{" not in life["kin"] and len({life["name"].split()[-1], *life["kin_names"]}) == 1 + len(life["kin_names"]) and life["home"] in [one[0] for one in fits["home"]] and life["reason"] in [one[0] for one in fits["reason"]]
        assert mortal.plain(fits["home"]) and mortal.plain(fits["reason"])  # for a player who brings a family of their own
    assert all("executioner" in mortal.draw("empire", "Executioner's Child")["kin"] for _ in range(20))


def test_a_father_who_never_was_is_out_of_the_passage_before_anything_is_built_on_it(play):
    who = play.born()
    seen = play.act(who, 'The agent waits. "Your father climbed," he says, "and never came down."', "WRONG | their father climbed the stair | their father drowned", '2 "Your father drowned," he says.', "TIME | 5 minutes")
    assert "that their father climbed the stair\nWhat is so: their father drowned" in play.asked[-2]
    assert '1 The agent waits.\n2 "Your father' in play.asked[-2] and 'The agent waits. "Your father drowned," he says.' in play.asked[-1] and "never came down" not in play.asked[-1] + str(seen)
    assert roots.pieces('He nods. "Your father drowned. He was drunk." The bell rings.') == ["He nods.", '"Your father drowned. He was drunk."', "The bell rings."]
    kin = play.game.world.thing(who["player"])["data"]["kin_names"][0]
    assert kin in str(play.act(who, f"A carter asks after {kin}.", "TIME | 5 minutes"))
    seen = play.act(who, f"A boy looks for a girl called {kin}.", "ANOTHER WOMAN", "TIME | 5 minutes")
    assert "a girl called" in play.asked[-1] and f"called {kin}" not in play.asked[-1] + str(seen)


def test_what_the_player_says_about_a_life_changes_the_slip_and_reaches_the_game_master(play):
    drawn = {**slip.drawn(play.game.world, "empire", "River Child"), "lean": "f"}
    play.left.extend(["NAME | Meilin\nSEX | none\nAGE | none\nTRADE | none\nFROM | none\nREASON | none\nFAMILY | none\nNAMES | none", "Thin."])
    assert slip.written({}, drawn, "Thin.", play.game.world) == {**drawn, "who": "Thin."}  # the rest of the slip stays, and nobody called her Meilin
    grandfather = {**drawn, "reason": "A grandfather passed this trial, came home once, and would not speak of it."}
    play.left.extend(["NAME | none\nSEX | none\nAGE | none\nTRADE | none\nFROM | none\nREASON | none\nFAMILY | A smith, Old Hu, who found them.\nNAMES | Hu", "Thin."])
    assert slip.written({}, grandfather, "Old Hu the smith found me.", play.game.world)["reason"] not in ("", grandfather["reason"])  # there is no grandfather now
    play.left.extend(["NAME | Bao Three-Fingers\nSEX | man\nAGE | 61\nTRADE | War Refugee\nFROM | Iron Ferry\nREASON | Deserted and kept walking.\nFAMILY | Two sons, both dead at the ford.\nNAMES | none", "One of his eyes is white."])
    bao = slip.written({}, drawn, "An old deserter called Bao Three-Fingers.", play.game.world)
    assert "stands: Bao Three-Fingers, a man of 61" in play.asked[-1] and "there is nobody else: Two sons, both dead at the ford." in play.asked[-1]
    assert (bao["name"], bao["lean"], bao["age"], bao["background"], bao["home"]) == ("Bao Three-Fingers", "m", 61, "War Refugee", "Iron Ferry")
    assert {"Survival", "Perception"} <= set(bao["trained"]) and bao["rise"] in bao["rises"]
    began, seen = play._run(("A gate.", "A cart.", "TIME | 5 minutes"), lambda: play.game.begin(bao)), len(play.asked)
    you = play.game.view(began["party"], began["player"])["you"]
    assert "One of his eyes is white." in play.asked[seen - 3] and you["who"] == "One of his eyes is white."
    assert [(one["name"], one["treasure"]) for one in you["items"] if "treasure" in one] == [tuple(drawn["keepsake"].values())] and drawn["keepsake"]["name"] in play.asked[seen - 3]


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
    seen = play.act(who, "You wake.", "TIME | 1 hour", kind="vow", text=vow(seen, seen["offer"]["ways"][0]["name"], QI, "option_a"))
    project = seen["you"]["project"]
    assert table.picture_path(project).read_bytes() == png.getvalue() and table.token_path(project).read_bytes() == token.getvalue()
    assert table.buttons.get(project)["token_circle"] == circle and table.buttons.get(project)["token_look"] == look
    assert not list(folder.glob("*.json"))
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
        who = play._run(("A gate.", "A cart.", "TIME | 5 minutes"), lambda: play.game.begin(life))
        return play.asked[-2], play.game.view(who["party"], who["player"])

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
    play.act(who, "Wen Tao sells you a bell for a silver and gives you nine copper back.", f"PERSON | {kin} | a cousin | | here\nPERSON | the flute player | plays flat | | here\nTIME | 2 hours\nPERSON | Wen Tao | bell seller, blind in one eye | sells stolen bells | here\n"
                                               f"ITEM | cracked bell | rings flat | Senior Brother {kin.split()[0]}\nFACT | Wen Tao | knows every barge by its sound\nFACT | Wen Tao | a bell seller who is blind in one eye\nPROMISE | you | bring Wen Tao his brother's letter | dawn", "paid for a bell | -1 ST +9 CC")
    again = table.Table(tmp_path, play.game.world.bodies)
    seen = again.view(who["party"], who["player"])
    wen = next(one for one in seen["known"] if one["name"] == "Wen Tao")
    assert {kin, "the flute player"} <= {one["name"] for one in seen["known"]} and wen["facts"] == ["knows every barge by its sound"] and wen["here"] and "stolen bells" not in str(seen["known"])
    assert "cracked bell" in [item["name"] for item in seen["you"]["items"]] and seen["you"]["coin"] == purse - 1
    scene = gm.Scene(again.world, who["party"], who["player"])
    prompt = scene.page(None) + scene.brought("I look for the bell seller.", None)
    assert "Wen Tao" in prompt and "sells stolen bells" in prompt and "brother's letter" in prompt


def test_a_failed_check_hurts_and_death_is_final(play, monkeypatch):
    who, world = play.born(), play.game.world
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: 1 if (low, high) == (1, 20) else high)
    play.act(who, "She binds the wound.", OSError())
    with world.saving():
        world.change(who["player"], data={**world.thing(who["player"])["data"], "dying": {"good": 0, "bad": 0}})
    seen = play.act(who, "TIME | 1 minute\nHEAL | you | a bandage", kind="cling")  # written down only now, and there is nothing left to hold on to
    assert "dying" not in world.thing(who["player"])["data"] and "error" not in seen["live"]
    play.act(who, "Kuang Ren leans on the gate.", "TIME | 1 minute\nPERSON | Kuang Ren | an outer disciple, twenty-two | | here")
    stood = world.now, world.thing(who["party"])["data"]
    seen = play.act(who, "The step is iced over.", text="I take a good look around.")  # the same as the button: the story stands still
    assert seen["lines"][-1]["kind"] == "look" and stood == (world.now, world.thing(who["party"])["data"])
    seen = play.act(who, "Athletics | fair | name | Kuang Ren | plain | to throw Kuang Ren off the step", "He yawns.", "TIME | 1 minute")
    assert "leans on the gate. The step is iced over." in play.asked[-3] and "iced over" in play.asked[-2]  # what a roll costs follows from all that has been told there
    ren = world.named("Kuang Ren", "person")["id"]
    assert " against 22: failure" in play.asked[-2] and "Kuang Ren thinks less of" in seen["lines"][-2]["text"] and world.bond(ren, who["player"]) == -1  # a mortal lays hands on a cultivator
    purse, now = seen["you"]["coin"], world.now
    seen = play.act(who, "Persuasion | fair | money | nobody | plain | a lower price", "It costs more now.", "TIME | 1 minute")
    seen = play.act(who, "Persuasion | hard | time | nobody | plain | to be let in", "You wait.", "TIME | 1 day")  # the game has counted both, and nothing is counted twice
    assert (seen["you"]["coin"], world.now) == (purse - -(-purse * 60 // 100), now + 1 + 6 * 60) and " against 16: failure" in seen["lines"][-2]["text"]
    seen = play.act(who, "Athletics | fair | death | nobody | plain | the jump", OSError())  # the game master falls silent after a killing roll
    assert seen["you"]["state"] != "dead" and seen["you"]["hp"] == seen["you"]["max_hp"]
    with world.saving():
        world.change(who["player"], data={**world.thing(who["player"])["data"], "hurt": 1})
    seen = play.act(who, "Athletics | fair | wound | nobody | plain | the jump", "You fall.", "TIME | 1 minute")
    assert seen["you"]["hp"] == 0 and "is down, dying" in play.asked[-2] and "You fall." in [line["text"] for line in seen["lines"]]
    play.act(who, kind="cling")  # two rolls of 1 are four failures
    seen = play.act(who, "The well rope stops.", "TIME | 1 minute", kind="cling")
    assert seen["you"]["state"] == "dead"
    play.act(who, "Rain.", "HEAL | you | a miracle", "They fell, and it rained.")  # by now the oldest lines are summed up
    assert play.game.world.thing(who["player"])["state"] == "dead" and play.game.lives()[0]["state"] == "dead"


def test_one_characters_deed_reaches_another_later(play):
    first = play.born()
    play.act(first, "The granary burns.", "TIME | 5 minutes\nGO | West Granary | silos | Baizha\nEVENT | A mortal burned the west granary of Baizha | town\nFACT | Cai Mo | counts coins by touch\nFACT | Cai Mo | owes for a coat")
    soon = play.born()
    assert "burned the west granary" not in play.asked[-2]
    with play.game.world.saving():
        play.game.world.set("clock", play.game.world.now + 120)
    assert play.act(soon, "People talk.", "TIME | 5 minutes\nGO | Cai Mo's lane | narrow | Baizha")["place"]["name"] == "Cai Mo's lane"  # not what is known of Cai Mo
    assert "burned the west granary" in play.asked[-2] and "elsewhere right now: " + play.game.world.thing(first["player"])["name"] in play.asked[-2]
    play.game.delete(first["player"])
    with play.game.world.saving():
        play.game.world.set("clock", play.game.world.now + 30 * 1440)
    play.act(soon, "People still talk.", "TIME | 5 minutes", text="I ask what Cai Mo owes, and whether he counts his coins.")
    assert "30 days have passed since this character was last seen" in play.asked[-2] and "The 30 days that went by before this passage are counted already" in play.asked[-1]
    more = play.asked[-2].partition("MORE RECORDS")[2].partition("\n\n")[0]
    assert all(more.count(text) == 1 for text in ("Cai Mo (rumour)", "counts coins by touch", "owes for a coat"))  # one record, with all that is known of him
    assert "elsewhere right now" not in play.asked[-2] and [one["id"] for one in play.game.lives()] == [soon["player"]]


def test_the_night_and_the_bell_are_kept_by_the_game(play):
    who = play.born()
    assert [gm.minutes(said, 8 * 60) for said in ("10 minutes", "half an hour", "a quarter of an hour", "half a day", "two nights and until morning", "until tomorrow noon", "until the second afternoon", "until the first morning bell", "until the lamps are lit")] == [10, 30, 15, 720, 2 * 1440, 28 * 60, 30 * 60, 10, 10]
    seen = play.act(who, "YES", "Cold floor.", "TIME | until dawn", text="I sleep until the bell.")
    assert seen["clock"] == "Day 2, early morning" and seen["gate"] and "Then the bell is struck" in play.asked[-2]
    play.act(who, "The bell.", "TIME | 1 hour", text="I climb onto the wall.")
    assert not play.game.view(who["party"], who["player"])["you"].get("climb")
    seen = play.act(who, "BEGINS", "The first step.", "TIME | 3 days", text="I climb.")
    assert seen["you"]["climb"]["event"] == 1 and seen["clock"] == "Day 2, early morning"
    who, world = play.born(), play.game.world  # who has gone to friends far away sleeps there, and no bell fetches them
    with world.saving():
        scene = gm.Scene(world, who["party"], who["player"])
        scene.on_go([], "Changping", "", "")
        scene.keep()
    seen = play.act(who, "Straw and a roof.", "TIME | 1 minute", kind="sleep")
    assert world.thing(world.town(seen["place"]["id"]))["name"] == "Changping" and not seen["gate"] and "The trial bell" not in play.asked[-2]


def test_a_world_settles_its_mysteries_once_and_only_the_game_master_is_told(play, tmp_path):
    who, page = play.born(), "p:empire:The Emperor and the Dragon Throne"
    assert len(book.pages()) == len(book._written())  # two pages with one title, and one of them is never read
    truth = play.game.world.setting("truths")[page]
    assert all(sum(answer in truth for answer in block) == 1 for block in book.mysteries()[page])
    again = table.Table(tmp_path, play.game.world.bodies)
    assert again.world.setting("truths")[page] == truth
    scene = gm.Scene(again.world, who["party"], who["player"])
    prompt = scene.page(None) + scene.brought("Is the Emperor on the Dragon Throne still alive?", None)
    assert f"Secret: {truth}" in prompt and not [one for block in book.mysteries()[page] for one in block if one in prompt.replace(truth, "")]
    assert truth not in str(again.view(who["party"], who["player"]))
    asked = scene.brought("I ask the innkeeper how far it is to changping, what it is like there and what people live from.", None)
    assert "\n- Changping. " in asked  # a place comes by its name, however little else the words share with its page


def test_choices_come_with_every_passage_and_a_mistake_can_be_put_right(play, monkeypatch):
    who = play.born("A gate.", "A bunk is nine merit.", "RUSH | I knock.\nBEND | I climb the wall.", "TIME | 5 minutes")
    play.game.world.change(who["player"], data=play.game.world.thing(who["player"])["data"] | {"coin": 5})
    seen = play.game.view(who["party"], who["player"])
    assert seen["lines"][0]["text"] == "A gate.\n\nA bunk is nine merit."  # the scene, and then what happens in it
    assert seen["lines"][0]["data"] == {"who": who["player"], "choices": ["I knock.", "I climb the wall."], "ways": {"I knock.": "RUSH", "I climb the wall.": "BEND"}}
    assert not [line for line in seen["lines"] if line["kind"] == "mark"]  # a price is not yet a payment
    purse = seen["you"]["coin"]
    assert gm.Scene(play.game.world, who["party"], who["player"]).paid('She gives you the peel. "You can sell it on Ladle Lane."', None) == []  # no coin is spoken of, and nobody is asked
    play.act(who, "Two copper, and the bunk is yours. She yawns.", "TIME | 1 minute", "paid for a bunk | -2 CC")
    seen = play.act(who, "She counts them.", "TIME | 3 hours", "nothing as it is written down already | 0", text="I pay.")  # still written down when the clock has moved far
    assert "Heard before: Two copper, and the bunk is yours.\nBefore: I pay.\nPassage: She counts them.\nAlready written down: −2 CC for a bunk\n" in play.asked[-1]
    assert seen["you"]["coin"] == purse - 2
    fixed = play.act(who, "I did charge you twice.\nCOIN | you | +2 CC | charged twice", kind="ask")
    assert fixed["you"]["coin"] == seen["you"]["coin"] + 2 and fixed["lines"][-2]["text"] == "I did charge you twice."

    monkeypatch.setattr(pace, "left", LEFT)  # two who go together: what one asks the other is for that one's own player to answer
    play.game._show(who["party"], busy=True)  # the second one comes while a passage is being told
    threading.Timer(0.1, play.game._show, (who["party"],), {"busy": False}).start()
    left, friend = lambda: play.game.world.thing(who["party"])["data"]["scene"], play.born("She looks up.", "TIME | 1 minute", party=who["party"])["player"]
    assert left() == 6 and (name := play.game.world.thing(friend)["name"])
    seen = play.act(who, "The others look round.", "HOLD | I nod.", "TIME | 1 minute", text="I ask her who she is.")
    assert seen["lines"][-1]["data"] == {"who": friend, "choices": ["I nod."], "ways": {"I nod.": "HOLD"}} and f"Stop before {name} has answered" in play.asked[-3] and left() == 6
    assert "I ask her who she is." in (four := play.asked[-2].rpartition("What could the character do next?")[2]) and "AWAY" not in four
    assert "Secret:" in play.asked[-3] and "Secret:" not in play.asked[-2]  # the choices know what the player knows
    play.act(who, "The clerk yawns.", "TIME | 1 minute")
    assert f"leave it to their player what {name} says" in play.asked[-2] and left() == 5
    assert gm.named("He Yun", "Yun looks up.") and not gm.named("He Yun", "He looks up.")  # a family name can be a word

    world = play.game.world  # each may go their own way and come back, and has read what they were there for
    now, told = lambda: {"party": world.thing(friend)["data"]["party"], "player": friend}, lambda one: " ".join(line["text"] for line in play.game.view(**{f"{key}_id": each for key, each in one.items()})["lines"])
    play.act(now(), "You come out at the river.", "TIME | 5 minutes", kind="part")
    assert now()["party"] != who["party"] and f"{name} goes on alone" in told(who) and "at the river" not in told(who) and "goes on alone" not in told(now())
    play.act(who, "The clerk sleeps.", "TIME | 1 minute")
    assert f"Since that passage {name} has gone" in play.asked[-2]
    seen = play.act(now(), "The ferry leaves.", "TIME | 1 minute", text="I wait.")
    assert "The clerk yawns." in play.asked[-2] and "The clerk yawns." in told(now()) and "The clerk sleeps." not in play.asked[-2] and not seen["others"]
    assert [(one["id"], one["near"]) for one in seen["elsewhere"]] == [(who["player"], True)]

    def goes():
        with world.turn:  # a passage is being told somewhere, and the press is seen all the same: a second one is told so
            play.game.play(alone := now()["party"], friend, str(who["player"]), "join")
            with pytest.raises(ValueError, match="still answering"):
                play.game.play(alone, friend, str(who["player"]), "join")
    play._run(("You find them asleep.", "TIME | 1 minute"), goes)
    assert now()["party"] == who["party"] and all(text in play.asked[-2] for text in ("The clerk sleeps.", "whom they know well")) and "The ferry leaves." not in play.asked[-2]
    assert "The ferry leaves. " in (mine := told(now())) and "You find them asleep." in mine and "The clerk sleeps." not in mine
    assert "The clerk sleeps. " in (theirs := told(who)) and "You find them asleep." in theirs and "The ferry leaves." not in theirs and f"{name} goes to " not in mine and f"{name} comes to " in mine and theirs.count(f"{name} comes to ") == 2
    with monkeypatch.context() as soon:
        soon.setattr(gm, "ENOUGH", 9), soon.setattr(gm, "KEEP", 1)
        play.act(who, "They sit up.", "TIME | 1 minute", "The clerk slept until a friend came.", text="I wake her.")  # the "you" of the last passage is whoever it was told to
    assert f"Stop before {name} has answered" in play.asked[-3]
    play.act(now(), "The river once more.", "TIME | 1 minute", kind="part")  # a summary of what they were not there for does not go with them, and what it covers is not lost to them
    assert "The clerk slept until" not in play.asked[-2] and all(text in play.asked[-2] for text in ("The ferry leaves.", "You find them asleep."))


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
    assert painted == [("Solo, full body, standing, whole figure visible from head to feet, plain pale background. Bent, in blue.", []), ("Solo, full body, standing, whole figure visible from head to feet, plain pale background. Thin, in grey.", []),
                       ("the person on the left bars a gate with a broom, and the person on the right looks up at the person on the left.", [str(mo["id"]), str(me["id"])])]
    line = seen["pictures"]["lines"][0]
    assert mo["face"] and seen["you"]["face"] and next(one for one in seen["lines"] if one["id"] == line)["data"]["picture"] and f"{me['name']} (you, a {peoples.called(me)}), Granny Mo" in play.asked[-3]
    play.act(who, "She sweeps.", "TIME | 5 minutes")  # so soon after a picture, nobody asks about another
    card[0] = None  # somebody plays on the card: the story goes on without a picture
    assert play.act(who, "She burns the broom.", "TIME | 5 minutes", "PICTURE | Granny Mo | Granny Mo holds a burning broom.")["pictures"]["lines"] == [line]
    assert painted[3:] == [("the person holds a burning broom.", [str(mo["id"])])]  # she has her portrait and her looks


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
    assert [file.name for file in other.parent.iterdir()] == [other.name] and other.read_bytes() == b"queen Chi.."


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
    assert models.silent(row, problem.value) == "Luna is not answering. The plan is used up. You can also choose another game master."


def test_a_turn_cut_off_by_a_restart_is_played_when_the_game_is_back(play, tmp_path):
    who = play.born()
    with play.game.world.saving():
        play.game.world.set("playing", {str(who["party"]): [who["player"], "I ring the bell.", "you"]})
    play.left.extend(("It rings.", "TIME | 1 minute"))
    again = table.Table(tmp_path, play.game.world.bodies)
    while play.left or again.live[who["party"]]["busy"]:
        again.wait(who["party"], again.live[who["party"]]["turn"], 0.05)
    with again.world.turn:
        assert [line["text"] for line in again.view(who["party"], who["player"])["lines"]][-2:] == ["I ring the bell.", "It rings."]
    assert not again.world.setting("playing")


def vow(seen, way, path, option, said=""):
    """What the page sends when somebody has chosen how they wake, and perhaps said what they know about themselves."""
    this = next(one for one in seen["offer"]["ways"] if one["name"] == way)
    return " | ".join((way, path, this["scriptures"][path][0]["id"], option, this["opens"][path]["homes"][0], *this["opens"][path]["arts"][:2], said))


def test_six_answers_end_the_trial_and_the_way_that_is_taken_makes_a_disciple(play, monkeypatch):
    monkeypatch.setattr(gm, "ENOUGH", 27)  # so much is told by the end of a trial
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: high)  # and nobody fails three times
    who = play.born()
    play.act(who, "Cold floor.", "TIME | 1 minute", text="I look for a bunk.")
    mills = [f"## {name}\nA wheel in the dark.\nIt turns for as long as somebody tells it something true.\n- It slows down before {{name}}.\n- A miller asks {{name}} for a lie.\n{own}It grinds a name." for name, own in (("Registry Hall", "- OWN PAST: "), ("The Truth Mill", "- OWN PAST: "), ("The Old Mill", "- OWN PAST: "), ("The Half Mill", ""))]  # the first is a place where people live, the last has no event of its own
    play.game.world.fresh.write("empire", "place at afternoon", lambda *_: "\n".join(mills))
    play.act(who, "The first step.", "TIME | 1 minute", kind="climb")
    life = play.game.world.thing(who["player"])["data"]
    events = life["climb"]["events"] = [[mark, text] for mark, (_, text) in zip("-+" * 3, life["climb"]["events"])]
    play.game.world.change(who["player"], data=life)
    assert play.act(who, "Yes.", kind="ask")["lines"][-1]["text"] == "Yes."  # a question outside the story brings no next event
    assert {"It turns for as long as somebody tells it something true."} == {spot["work"] for spot in life["climb"]["stages"] if spot["place"] == "The Truth Mill"} and "place at afternoon" in play.game.world.fresh.lacks("empire")
    parts = {1: "◇ Afternoon, The Truth Mill\n\n", 3: "◇ Nightfall, The Night Field\n\n", 5: "◇ At dawn\n\n"}  # a line stands where the next part of the trial begins
    for number in range(trial.EVENTS):
        seen = play.act(who, "LEAD", *["WORD"] * (number % 2), f"Outcome {number}.", f"Event {number}.", "TIME | 1 minute", text=f"Deed {number}.")
        assert (seen["lines"][-2]["kind"] == "roll") == (not number % 2)  # there is nothing to roll for in a word given
        assert next(line["text"] for line in reversed(seen["lines"]) if line["kind"] == "gm") == f"Outcome {number}.\n\n{parts.get(number, '')}Event {number}."
        if number < trial.EVENTS - 1:  # what happens is given, and their own life comes only into what is about them
            mark, event = events[number + 1]
            held = play.asked[-2].partition("before all:\n- ")[2].split("\n Dark")[0].split("\n- ")
            assert event.format(name=seen["you"]["name"]) in play.asked[-2] and (len(held) == 3) == (mark == "+")
            assert all(each.removeprefix("On the way here they did this: ") in f"{life['reason']} {life['kin']} I look for a bunk." for each in held)
    assert seen["you"]["trial"] == "weighing" and seen["place"]["name"] == "The Night Field"
    names = ("Way of Air", "Way of Traps")
    seen = play.ways(who, "".join(f"{name} | You did it.\n" for name in names))  # what they did opens the Ways
    assert f"- Deed {trial.EVENTS - 1}." in play.asked[-3] and tuple(way["name"] for way in seen["offer"]["ways"]) == names
    skill = lambda: mortal.check(gm.Scene(play.game.world, who["party"], who["player"]).actor, seen["you"]["trained"][0], 10)["bonus"]
    before = skill()
    path, purse = seen["offer"]["ways"][1]["paths"][0], seen["you"]["coin"]
    *gear, coin = seen["offer"]["kits"][path]["option_a"].split("; ")
    seen = play.act(who, "You wake.", "TIME | 1 hour", "The climb, summed up.", kind="vow", text=vow(seen, names[1], path, "option_a", "I answer for it | always."))  # by now the old lines are folded
    you = seen["you"]
    assert all("another weapon" in thing or {item["name"] for item in you["items"]} & {thing, *thing.split(" or ")} for thing in gear) and you["coin"] == purse + 10 * int(coin.split()[0])  # of some there is a choice
    assert (you["trial"], you["level"], you["aspect"], seen["nature"]["words"]) == ("disciple", 1, names[1], "I answer for it | always.") and seen["place"]["name"] == "Disciples' Terrace"
    assert not seen["arts"]["versions"] and [way["name"] for way in seen["journal"]["ways"]] == sorted(("Way of Ash", names[1]))
    assert you["hp"] == you["max_hp"] >= 7 and skill() == before + 2
    assert any("no candidate any more" in asked for asked in play.asked)  # or the game master goes on as if the trial were still to come


def test_a_new_world_waits_with_a_month_of_its_own_behind_it(tmp_path, monkeypatch):
    monkeypatch.setattr(routes, "Bodies", lambda *_: Sheets(tmp_path))
    read = []
    monkeypatch.setattr(models, "embed", lambda texts, patience: read.extend(texts) or [[1.0] + [0.0] * 767] * len(texts))
    monkeypatch.setattr(table.Table, "play", lambda *_, **__: None)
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
    other = born(1)
    lives = call.get("/api/story").json()["lives"]
    assert {life["id"]: life["world"] for life in lives} == {one: 0, other: 1}
    assert call.get(f"/api/story/lives/{other}").json()["you"]["id"] == other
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


def test_a_place_at_school_for_two_without_a_trial(play):
    world, land = play.game.world, mortal.region("jambudvipa/arch")
    life = {**slip.drawn(world, land["house"]), "start": "school", "born": {"people": "Walking Spirit", "sign": "a puppet of teak"}}
    who = play._run(("They call your name.", "TIME | 5 minutes"), lambda: play.game.begin(life))
    seen = play.game.view(who["party"], who["player"])
    assert seen["place"]["name"] == land["start"] and seen["clock"].endswith("evening") and seen["you"]["trial"] == "weighing"
    assert life["place"] == seen["you"]["reason"] and life["place"] in play.asked[0] and land["host"] in play.asked[0] and "There is no trial." in play.asked[0]

    def wake(pupil):
        seen = play.ways(pupil)
        seen = play.act(pupil, "You wake.", "TIME | 1 hour", kind="vow", text=vow(seen, seen["offer"]["ways"][0]["name"], QI, "option_a"))
        assert (seen["you"]["trial"], seen["you"]["sect"], seen["place"]["name"]) == ("disciple", land["house"], land["standing"]["disciple"]["mat"])
        assert "entered in the register" in play.asked[-2] and not any(said in play.asked[-2] for said in ("passed its trial", "passed the trial"))
        assert world.one("SELECT text FROM event WHERE text LIKE '%entered in the register%' ORDER BY id DESC LIMIT 1")["text"] == f"{seen['you']['name']} was entered in the register of the {land['sect']} and woken."

    wake(who)
    assert play.game.lives()[0]["school"]
    friend = play.born("Two pupils.", "TIME | 1 minute", land="jambudvipa", party=who["party"])
    assert world.thing(friend["player"])["data"]["trial"] == "weighing" and "came to the trial" not in play.asked[-2]
    wake(friend)
    seen = play.act(who, "The first lesson.", "TIME | 1 minute", kind="sleep")
    assert seen["clock"].endswith("morning") and not any(one["school"] for one in play.game.lives())
    lesson = tales._lesson(gm.Scene(world, who["party"], who["player"]))
    assert "first morning at school" in play.asked[-2] and f"if they go to it or pass by: {lesson}" in play.asked[-2]
    play.act(friend, "Ink.", "TIME | 1 hour", text="I go to the lesson.")
    assert f"nothing else comes into it: {lesson}" in play.asked[-2]


def test_who_is_to_be_woken_hears_what_the_ways_are_and_takes_one_that_is_theirs(play):
    assert calling.told().keys() == dao.aspects().keys() and {one["kind"] for one in calling.told().values()} == {"plain", "power"} and all(one.keys() == {"kind", "does", "suits", "wrong"} for one in calling.told().values())
    land = mortal.region("jambudvipa/arch")
    who = play._run(("What has never let you go?", "TIME | 5 minutes"), lambda: play.game.begin({**slip.drawn(play.game.world, land["house"]), "start": "school"}))
    seen = play.game.view(who["party"], who["player"])
    began, stands = seen["clock"], lambda seen: seen["you"]["question"] and seen["you"]["question"]["number"]
    assert all(any(play.asked[0].count(one["does"]) for one in calling.told().values() if one["kind"] == kind) for kind in ("plain", "power")) and seen["you"]["question"] == {"number": 1, "of": 4, "text": calling.QUESTIONS[0][0]}
    offers = "TELL | I once caught a hare.\nASK | I ask what it costs.\n"
    seen = play.act(who, "ASK", "She shows you a snare.", offers, "TIME | 2 hours\nGO | Reed Lane", text="What can the Way of Traps do?")  # asking uses up no question
    assert f"Way of Traps (a plain skill): {calling.told()['Way of Traps']['does']}" in play.asked[-3] and "it still stands" in play.asked[-3] and land["host"] in play.asked[-3] and f"has been asked: {calling.QUESTIONS[0][0]}" in play.asked[-2]
    assert (stands(seen), seen["you"]["trial"], seen["clock"], seen["place"]["name"], seen["lines"][-1]["data"]["choices"]) == (1, "weighing", began, land["start"], ["I once caught a hare.", "I ask what it costs."])
    purse, seen = seen["you"]["coin"], play.act(who, "An hour a day. She pays you two copper for the snare.", "TIME | 1 minute", "got for the snare | +2 CC", text="I ask what it costs.")
    assert (stands(seen), seen["you"]["coin"]) == (1, purse + 2)  # what the game has offered as a question is one, and what they earn on the way is theirs
    for number in (2, 3, 4):
        seen = play.act(who, f"Question {number}.", "TIME | 1 minute", text=f"Answer {number - 1}.")
        assert stands(seen) == number and "That was an answer." in play.asked[-2] and calling.QUESTIONS[number - 1][1].partition("{name}")[2][:30] in play.asked[-2]
    seen = play.act(who, "Way of Traps | You asked for it.\nWay of Nowhere | No.\nWay of Music | You hum.", "These two.", "TIME | 1 minute", text="I hum.")  # the last answer brings the Ways, and nobody has to ask for them
    assert "- What can the Way of Traps do?" in play.asked[-3] and f"- {calling.QUESTIONS[1][0]} Answer 2." in play.asked[-3] and "called them because: You hum." in play.asked[-2] and ([way["name"] for way in seen["offer"]["ways"]], stands(seen)) == (["Way of Traps", "Way of Music"], None)
    seen = play.act(who, "ASK", "She hums it.", "TIME | 1 minute", text="What does the Way of Music cost?")
    assert "none of them: Way of Traps, Way of Music." in play.asked[-2] and [way["name"] for way in seen["offer"]["ways"]] == ["Way of Traps", "Way of Music"]
    seen = play.act(who, "Way of Death | You speak for them.", "She nods.", "TIME | 1 minute", text="Neither. I speak for the dead.")
    assert "NOT THEIRS\nWay of Traps, Way of Music" in play.asked[-3] and "Neither. I speak for the dead." in play.asked[-3] and "none of them was it: Way of Traps, Way of Music" in play.asked[-2]
    seen = play.act(who, "You wake.", "TIME | 1 hour", kind="vow", text=vow(seen, "Way of Death", QI, "option_a"))
    assert (seen["you"]["aspect"], seen["you"]["trial"]) == ("Way of Death", "disciple") and not {"calls", "passed", "offer", "answered"} & seen["you"].keys()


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
    who = play._run(("The first morning.", "The keeper asks.", "TIME | 5 minutes"), lambda: play.game.prepared("two-bells"))
    world, asked = play.game.world, "\n".join(play.asked)
    other = world.setting("tale")["heroes"]["Old Knock"]
    seen, theirs = (play.game.view(who["party"], one) for one in (who["player"], other))
    assert tales.played(world) == "two-bells" and seen["clock"].endswith("morning") and seen["standing"] and theirs["standing"]
    assert "there was no trial" in asked and not any(said in asked for said in ("passed its trial", "passed the trial")) and not any(one["school"] for one in play.game.lives())
    assert "the Reed Deck" in str(seen["you"]["items"]) and "the Bell Rope" in str(theirs["you"]["items"]) and "Rope" not in [item["name"] for item in theirs["you"]["items"]]
    assert "The bell is cracked." in asked and "on purpose" not in asked and "Hands on the bronze." in asked and "who is called “it”" in asked and "Like every spirit Old Knock has no words" in asked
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
    seen = play.act(who, "Three reeds.", "TIME | 5 minutes", text="I draw from the deck.")
    assert "It was cracked on purpose." in play.asked[-2] and play.asked[-2].count("Readers say: Wait.") == 3 and "Drawn: The" in str(seen["lines"])
    play.act({**who, "player": other}, "Knock.", "TIME | 1 minute", text="I am glad of the bell.")  # and a picture of it is thought of


def test_a_third_failed_roll_or_turning_back_ends_the_trial_but_not_the_life(play, monkeypatch):
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: 1)
    slipped, fall = (["Athletics | hard | name | nobody | plain | the step", *told, "TIME | 1 minute"] for told in (["You slip.", "The next step."], ["You fall."]))
    for climb, hour in (([slipped, slipped, fall], 20), ([["OUT", "You leave her there.", "The next step.", "TIME | 1 minute"], ["OUT", "OUT", "You go down.", "TIME | 1 minute"]], 14)):
        who = play.born()
        play.act(who, "The first step.", "TIME | 1 minute\nPERSON | Old Bo | a porter, sixty | | here\nFACT | The Four Thousand Steps | the rope is torn", kind="climb")
        assert "Old Bo" not in play.asked[-2] and "the rope is torn" not in play.asked[-2]  # nobody waits there from the climb before
        for told in climb:
            seen = play.act(who, *told)
        assert "has failed it" in play.asked[-1] and (seen["you"]["trial"], seen["place"]["name"], seen["gate"]) == ("refused", "Foot of the Cloud Stair", False)
        assert play.game.world.now % 1440 == hour * 60  # as far as they came, so late it is
        assert play.act(who, "Rain.", "TIME | 1 hour")["you"]["state"] == ""


def test_each_land_tries_people_in_its_own_way(play):
    for key, places, word, sees in (
            ("steppe", ["The Horse Line", "The Drive", "The Ford", "The Tent of Grudges", "The Open Eye", "The Wheel Track"], False, lambda *_: ""),
            ("yamato", ["The Forty Paces"] * 2 + ["The Bellows", "The Skin Room", "The Shut Gate", "The Forty Paces"], False, lambda number, _: f"Of the forty who began, {['forty', 'thirty-one', 'twenty-two', 'sixteen', 'twelve', 'nine'][number]} are still in it."),
            ("jambudvipa", ["The Backs"] * 2 + ["The Pit of Questions"] * 3 + ["The Sleeping Hall"], True, lambda _, along: f"Your leaf asks: “{along}”"),
            ("ladder", ["The Crawl"] * 2 + ["The Drowned Hall", "The Let Rooms", "The Singing Gallery", "The Last Shaft"], False, lambda number, _: f"The oil in the lamp: {['full to the brim', 'down by a quarter', 'down to the half', 'one finger deep', 'a wet shine on the bottom', 'what is still in the wick'][number]}.")):
        who = play.born(land=key)
        seen = play.act(who, "It begins.", "TIME | 1 minute", kind="climb")
        along = play.game.world.thing(who["player"])["data"]["climb"]["along"]
        for number, place in enumerate(places):
            assert (seen["place"]["name"], seen["you"]["tells"]) == (place, sees(number, along)) and along in play.asked[-2]  # whoever or whatever goes along does so to the end
            dice = number == len(places) - 1
            seen = play.act(who, *["WORD"] * (word == dice), "Outcome.", "Event.", "TIME | 1 minute")
            assert (seen["lines"][-2]["kind"] == "roll") == dice  # they are for the body in the one land and for the word in the other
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
        return play.act(who, way, *judged, "It is done.", "Somebody comes.", "TIME | 1 minute", text=text)

    play.act(who, "Rain.", "TIME | 1 minute", text="I look at the rain.")
    assert "deeds" not in data()  # it settled nothing
    deed("HOLD", "I bar the gate.")
    seen = deed("HOLD", "I stay on the step.")
    assert seen["nature"]["deeds"] == ["I stay on the step.", "I bar the gate."] and "calm" not in data()
    asked, _ = dao.four(gm.Scene(world, who["party"], who["player"]), 1, True, True)
    assert all(f"{way} | I ..." in asked for way in ("HOLD", "GIVE", "SHOW", "AWAY"))  # what they have been, the very opposite, and what goes with the hour
    seen = deed("HOLD", "I keep the key.")
    assert data()["calm"] == 1 and "what they have been all along" in play.asked[-3] and "Something in you comes to rest" in str(seen["lines"])
    seen = deed("GIVE", "I let them all in.")
    assert data()["unrest"] == ["I let them all in."] and "against everything they have been" in play.asked[-3] and "sleeps badly" in seen["nature"]["odds"]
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


def test_whoever_turns_up_has_a_life_and_acts_on_it(play, monkeypatch):
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    who = play.born("A gate.", "A cart.", "TIME | 5 minutes\nPERSON | Old Shen | a ferryman, sixty | wants his boat back | here")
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
    play.act(who, "White gloves.", "TIME | 1 day")
    assert len(counter()) == len(first) and len({one["name"] for one in [*first, *counter()]}) == len(first) + 1


def test_the_world_goes_on_by_itself_and_the_player_sees_only_what_is_talked_about(play, monkeypatch):
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    who = play.born("A gate.", "A cart.", "TIME | 5 minutes\nPERSON | Old Shen | a ferryman, sixty | | here\nPERSON | Mei | a cook, thirty | | here")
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
        assert bool(world.news(world.thing(who["player"]), 60)) and any(row["text"] in {one["text"] for one in world.news(world.thing(who["player"]), 60)} for row in since) is told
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
    who = play.born("A gate.", "A cart.", "TIME | 5 minutes\nPERSON | Old Shen | a ferryman, sixty | | here")
    world = play.game.world
    there, spirit = world.named("Weigh-Lock Market", "place")["id"], next(one for one in world.things("kind='person'") if "spirit" in one["data"])
    assert spirit["data"]["older"] and all(f" {rule} " in spirit["hidden"] for rule in ("takes in payment", "cannot refuse", "cannot bear"))
    with world.saving():
        for one in world.things("kind='person'"):
            world.change(one["id"], place=there if one["name"] in ("Old Shen", spirit["name"]) else None)
    monkeypatch.setattr(mortal.chance, "random", lambda: 0)  # the next matter lies between two people
    ends = lambda *answers: (scene_is(play, who, 1), play.act(who, "It is over.", *answers))
    seen = lambda: [text for one in play.game.view(who["party"], who["player"])["known"] if one["name"] == spirit["name"] for text in one["events"]]
    ends(OSError())
    assert "Now one of the two turns to" in play.asked[-1] and not seen()  # what was never told has not happened
    ends(f"Shen talks with {spirit['name']} at the well.", "TIME | 5 minutes")
    assert spirit["hidden"] in play.asked[-2] and len(seen()) == 1 and seen()[0] in play.asked[-2]


def scene_is(play, who, left):
    """How many moves the matter before the player still has."""
    party = play.game.world.thing(who["party"])
    with play.game.world.saving():
        play.game.world.change(party["id"], data={**party["data"], "scene": left})


def unthreatened(world, who):
    """Whoever would use force has lost interest."""
    world.change(who["party"], data={key: value for key, value in world.thing(who["party"])["data"].items() if key != "threat"})


def test_a_matter_is_settled_in_three_moves_and_the_next_comes_hours_or_days_later(play, monkeypatch):
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    monkeypatch.setattr(pace, "left", LEFT)
    who, last = play.born(), "TIME | 3 days\nGO | The Moon | far"
    behind = play.game.world.thing(who["party"])["data"]["behind"]  # the first evening is a written matter, and so is what is behind it
    play.act(who, "She names a price.", "TIME | 5 minutes")
    assert "is done in this passage, all of it and with its result" in play.asked[-2] and f"does not know: {behind} Keep it back in this passage" in play.asked[-2]
    one = play.game.world.thing(who["player"])
    day = signs.of(play.game.world, one)
    play.act(who, "Somebody pays more.", "TIME | 5 minutes")
    assert "Here the matter turns" in play.asked[-2] and f"so plainly that nobody could miss it: {behind.rstrip('.')}" in play.asked[-2]
    assert day["cast"]["turns"][day["line"]].format(name=one["name"]) in play.asked[-2]  # in the way that the hour of the day's sign has it
    seen = play.act(who, "The bunk is hers.", "Somebody sits down.", "AWAY | I stand up.", last)
    place, told = seen["place"]["name"], next(line["text"] for line in reversed(seen["lines"]) if line["kind"] == "gm")
    assert "This is the end of the matter" in play.asked[-4] and play.asked[-2].endswith("Somebody sits down.") and seen["clock"] == "Day 1, evening" and place not in ("Three Lanterns House", "The Moon")
    change = signs.BECOMES.format(shape=day["becomes"]["shape"], name=one["name"])
    assert any(day["cast"]["shape"] in asked for asked in play.asked[-3:]) and (change in play.asked[-4]) == any(day["moves"])
    assert told == f"The bunk is hers.\n\n◇ That evening, {place}\n\nSomebody sits down."  # the page makes a heading of the line in the middle
    scene_is(play, who, 1)
    with play.game.world.saving():
        unthreatened(play.game.world, who)
    seen = play.act(who, "He pays.", "The bell.", last)
    assert seen["gate"] and seen["clock"] == "Day 2, early morning" and "Then the bell is struck" in play.asked[-2]
    shape = signs.of(play.game.world, one)["cast"]["shape"]
    seen = play.act(who, "She lets go of your sleeve.", "Now, or tomorrow?", "AWAY | I go home.", last)
    assert shape in play.asked[-4] and shape not in str(seen)  # what the day is like is for the game master alone
    assert seen["gate"] and "now, or tomorrow with the next ones?" in play.asked[-3]
    play.act(who, "The road.", "TIME | 5 minutes", text="I go home.")
    assert "begins something of their own" in play.asked[-2]
    monkeypatch.setattr(mortal.chance, "random", lambda: .3)  # the next morning, and people who have something between them
    who, world = disciple(play, hurt=5)
    with world.saving():
        world.set("clock", dawn := world.now - world.now % gm.DAY + gm.DAY + 5 * gm.HOUR)
    scene_is(play, who, 1)
    seen = play.act(who, "It is written down.", "Two of them come.", "TIME | 1 minute")
    assert world.now > dawn + gm.DAY and seen["you"]["hp"] == seen["you"]["max_hp"] and seen["place"]["in"] in ("White Lotus Cloud Granary", "Baizha")
    promised = world.now + 600
    with world.saving():
        world.add("promise", "you to Senior Sister Kuang", "sweep the terrace", holder=who["player"], region="empire", data={"due": promised})
        world.change((kuang := world.named("Senior Sister Kuang", "person")["id"]), place=None)  # she had gone to a place that has no name
    scene_is(play, who, 1)
    play.act(who, "It is done.", "She has come.", "TIME | 1 minute")
    assert world.thing(kuang)["place"] == world.thing(who["player"])["place"]
    assert "the time is up for a promise. you to Senior Sister Kuang: sweep the terrace" in play.asked[-2] and world.now >= promised
    monkeypatch.setattr(hidden, "falls", lambda chance: chance in (pace.UNASKED, pace.ECHOES))  # the next matter asks for nobody, and comes from something that they did days ago
    monkeypatch.setattr(danger, "hard", lambda *_: 1)
    one = world.thing(who["player"])
    with world.saving():
        world.happened(f"{one['name']} sold a bell that was not theirs.", place=one["place"], region="empire", about=[one["id"]], at=world.now - 9 * gm.DAY)
    scene_is(play, who, 1)
    play.act(who, "It is over.", "Two people haggle.", "AWAY | I go home.", "TIME | 1 minute")
    assert f"comes upon something that goes on without them: 9 days ago this happened: {one['name']} sold a bell" in play.asked[-3] and pace.STEPS_IN.format(name=one["name"]) in play.asked[-2]
    scene_is(play, who, 3)
    seen = play.act(who, "Insight | easy | time | nobody | plain | whose bell it is", "You know that bell.", "TIME | 1 minute", text="I look at the bell from close by.")
    assert "before anybody tells them: it goes back to something" in play.asked[-2] and ("You have found out what is behind it", who["player"]) in [(line["text"], line["who"]) for line in seen["lines"]]
    play.act(who, "They stop talking.", "TIME | 1 minute")
    assert "has found that out by themselves" in play.asked[-2] and not world.thing(who["party"])["data"].get("behind")


def test_a_wanderer_begins_on_the_road_with_qi_of_their_own(play):
    game, land = play.game, mortal.region("empire")
    who = play._run(("The tow road.", "TIME | 1 minute"), lambda: game.begin({**slip.drawn(game.world, "empire"), "start": "road"}))
    seen = game.view(who["party"], who["player"])
    assert all(dao.WAYS[way][1] in play.asked[0] for way in game.world.thing(who["player"])["data"]["lived"])  # what they did on the way decides what answers them
    assert (seen["you"]["trial"], seen["place"]["name"] in [*mortal.outside(land), *atlas.read("empire", "cities")]) == ("weighing", True) and seen["you"]["way"] in book.errands("empire", "ways")
    purse, seen = seen["you"]["coin"], play.ways(who)
    aspect = seen["offer"]["ways"][0]["name"]
    kit = seen["offer"]["kits"]["Qi Cultivation"]["option_b"].split("; ")[-1].split()
    seen = play.act(who, "You remember.", "Somebody waits there.", "TIME | 1 hour\nGO | Baizha\nCOIN | you | +50 SP | found", kind="vow", text=vow(seen, aspect, "Qi Cultivation", "option_b"))
    assert "\n\n◇ " in next(line["text"] for line in reversed(seen["lines"]) if line["kind"] == "gm") and (seen["you"]["trial"], seen["you"]["level"], seen["you"]["coin"]) == ("sectless", 1, purse + mortal.COINS[kit[1]] * int(kit[0]))
    scene = gm.Scene(game.world, who["party"], who["player"])  # the first matter comes along the road or in some city, and not in the home town
    assert (seen["place"]["name"] in (scene.city["title"], *cities.get("empire", scene.city["title"]).get("places", ())) and seen["place"]["about"] if scene.city else seen["place"]["name"] in {spot.partition(":")[0] for spot in land["wayside"]} and scene.out)


def gathered(seen):
    """The attainment points of somebody on their only path, as the player sees them."""
    return seen["standing"]["paths"][0]["attained"]


def disciple(play, aspect="Way of Air", learned=(), land="empire", party=None, **data):
    """Somebody who has passed the trial, on the first morning, alone or beside others."""
    who, world = play.born(*("She looks up.", "TIME | 1 minute") * bool(party), land=land, party=party), play.game.world
    one = world.thing(who["player"])
    one["data"] |= {"trial": "disciple", "path": "Qi Cultivation", "aspect": aspect, "hurt": 0, "house": sect.enters(world), **data}
    one["data"]["saved"] = one["data"]["coin"]  # the purse they started with, before earning anything
    with world.saving():
        world.change(who["player"], data=one["data"] | {"project": world.bodies.build(one, learned)})
    play.act(who, "The dormitory.", f"TIME | 5 minutes\nGO | {mortal.region(land)['standing']['disciple']['mat']}")
    return who, world


def test_a_duty_is_done_with_somebody_and_ends_in_merit(play, monkeypatch):
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    monkeypatch.setattr(gm, "ENOUGH", 99)  # nothing is folded in this story
    monkeypatch.setattr(standing, "ATTAINED", {1: 20, 2: 20, 3: 20})
    who, world = disciple(play)
    start, duty = world.now, next(row for row in play.game.view(who["party"], who["player"])["standing"]["board"] if row["place"] != "Merit Hall")
    merit = int(duty["pay"].split()[0])
    seen = play.act(who, "The way there.", "TIME | 1 hour\nGO | Baizha", kind="errand", text=duty["title"])
    mate = world.named(seen["standing"]["errand"]["mate"], "person")
    came = seen["place"]["name"], mate["place"]
    assert came == (duty["place"], seen["place"]["id"]) and not seen["standing"]["board"]
    play.act(who, "It comes out.", "TIME | 1 hour")
    play.act(who, "It comes to a head.", "TIME | 1 hour")
    assert not pace.sleeps(gm.Scene(world, who["party"], who["player"]), "I wait at the gate until dawn.", lambda *_: "YES")  # on a duty that is part of the work
    assert f"{mate['name']} has a will of their own" in play.asked[-2]
    purse = seen["you"]["coin"]
    seen = play.act(who, "It is over, and the headman lays two copper in your hand.", "Written down: nine merit.", "TIME | 1 hour", "got for a word | +2 CC")  # the merit of a duty is the game's to count, and a bribe is not
    assert f"{mate['name']} are back from {duty['place']}" in play.asked[-3] and seen["you"]["coin"] == purse + 2
    assert f"Already written down: +{merit} merit for {duty['title']}\n" in play.asked[-1]  # if somebody says so in the passage, that is no second pay
    assert any(line["text"].endswith(f"\n\n◇ {seen['clock']}, Merit Hall\n\nWritten down: nine merit.") for line in seen["lines"])
    assert seen["place"]["name"] == "Merit Hall" and world.now == start + duty["hours"] * 60
    assert (seen["standing"]["merit"], gathered(seen), seen["standing"]["errand"]) == (merit, 20, None) and duty["title"] not in str(seen["standing"]["board"])
    seen = play.act(who, "Gu smiles and has your merit.", "TIME | 1 minute\nGO | Weigh-Lock Market", "paid for what Gu calls a lesson | -2 merit")
    assert seen["standing"]["merit"] == merit - 2 and seen["place"]["in"] == "Baizha"  # from the town below, the board is as near as from the terraces
    assert (duty := seen["standing"]["board"][0]["title"]) in play.asked[-3]  # the game master knows what is on the board
    assert play.act(who, "The way there.", "TIME | 1 hour", text=f"I sign for this one: {duty}.")["standing"]["errand"]["title"] == duty
    seen = play.act(who, "You turn back.", "TIME | 1 hour\nGO | Merit Hall\nLEFT | went home")
    assert seen["standing"]["merit"] == merit - 2 and not seen["standing"]["errand"]
    scene = gm.Scene(world, who["party"], who["player"])
    with world.saving():
        for _ in range(20):  # there is always more to do
            standing.take(scene, [], standing.board(scene)[0]["title"])
            standing.alone(scene, scene.actor)
            scene.on_go([], "Merit Hall")
    assert len(standing.board(scene)) >= 3
    play.act(who, "The way there.", "TIME | 1 hour", kind="errand", text=standing.board(scene)[0]["title"])
    errand = world.thing(who["player"])["data"]["errand"]
    play.game.delete(who["player"])
    assert world.thing(errand["mate"])["place"] == errand["from"]  # nobody is left waiting out there


def every_house():
    """By their keys, in every land its own and all the others."""
    return [house for land in mortal.LANDS for house in (land, *houses.every(land))]


def charts(world, who, land):
    with world.saving():
        world.learns([who["player"]], treasures.lay(world, treasures.made({"kind": "map", "land": land}), who["player"], land))


def test_a_map_is_earned_and_every_town_on_it_can_be_travelled_to(play, monkeypatch):
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    monkeypatch.setattr(gm, "ENOUGH", 99)  # nothing is folded in this story
    monkeypatch.setattr(mind, "toward", lambda *_: 1)  # nobody in these towns starts a matter by force
    monkeypatch.setattr(days, "GRUDGE", -99)  # nor does anybody come to be killed in the weeks on the road
    for land in mortal.LANDS:
        roads_, cities, sheet = atlas.read(land, "roads"), atlas.read(land, "cities"), mortal.region(land)["map"]
        assert len(cities) >= 10 and not roads_.keys() & cities.keys() and set(sheet["painted"]) <= roads_.keys() | cities.keys() and sheet["lost"].keys() <= roads_.keys()
        assert all(0 < share < 100 for one in (*roads_.values(), *cities.values(), *halls.every(land).values()) for share in one["at"])
        if lanes.every(land):
            assert lanes.every(land).keys() == atlas.towns(land).keys()
    assert {key for key in mortal.LANDS if "desert" in mortal.region(key)["crossings"]} == mortal.region("desert")["crossings"].keys() == {"empire", "steppe", "jambudvipa"}
    who, world = disciple(play, merit=42, coin=1000)
    seen = play.game.view(who["party"], who["player"])
    assert not seen["map"]["charted"] and {"Baizha", "Xiazhou"} < {one["title"] for one in seen["cities"]} and all(one["days"] <= atlas.NEAR or one["house"]["size"] in ("great", "vast") for one in seen["cities"]) and "has no map of the land" in play.asked[-2]
    seen = play.act(who, "It smells of glue.", "TIME | 1 minute", kind="buy", text=seen["standing"]["shelf"][0]["name"])
    assert seen["standing"]["merit"] == 2 and seen["map"]["charted"] and not seen["map"]["world_charted"] and "Map" not in seen["standing"]["shelf"][0]["name"]
    assert (len(seen["cities"]), sum("plant" not in one for one in seen["roads"])) == (len(atlas.read("empire", "cities")) + 1 + len(houses.every("empire")), len(atlas.read("empire", "roads")))

    town, start = next(one for one in seen["cities"] if one["title"] == "Xiazhou"), world.now // 1440
    keeper = atlas.read("empire", "cities")["Xiazhou"]["keeper"].partition(" |")[0]
    scene_is(play, who, 2)
    seen = play.act(who, "A barge, and a town.", "TIME | 1 hour", text="I travel to Xiazhou.")
    assert (seen["place"]["name"], world.now // 1440, seen["you"]["coin"], seen["map"]["in"]) == ("Xiazhou", start + town["days"], 1000 - 20 * town["days"], "Xiazhou")
    assert "has never been here" in play.asked[-2] and world.named(keeper, "person")["place"] == seen["place"]["id"] and next(one for one in seen["cities"] if one["here"])["title"] == "Xiazhou"
    seen = play.act(who, "A lane.", "TIME | 1 minute\nGO | Rope Lane | tar and hemp")
    assert seen["place"]["in"] == "Xiazhou" and not gm.Scene(world, who["party"], who["player"]).out  # a town of its own, with corners of its own
    far = min((one for one in seen["roads"] if "plant" not in one), key=lambda one: one["days"])
    monkeypatch.setattr(roads, "harm", lambda *_: "")
    start = world.now // 1440
    seen = play.act(who, "The way there.", "TIME | 1 hour", kind="errand", text=far["title"])
    assert (seen["place"]["name"], world.now // 1440, seen["you"]["coin"]) == (far["title"], start + far["days"], 1000 - 20 * town["days"] - 40 * far["days"])  # there and back
    seen = play.act(who, "You turn back.", "TIME | 1 hour\nLEFT | went home")
    assert seen["place"]["name"] == "Xiazhou" and world.now // 1440 >= start + 2 * far["days"]  # a trip ends where it began
    start = world.now // 1440
    named = lambda words: [title for title, (kind, *_) in crossing.meant(gm.Scene(world, who["party"], who["player"]), words).items() if kind == "travel"]
    assert (named("I sit down by the gate."), named("I travel home.")) == ([], ["Baizha"])  # one word of a town's name does not mean the town
    abroad = lambda words: [title for title, (kind, *_) in crossing.meant(gm.Scene(world, who["party"], who["player"]), words).items() if kind == "cross"]
    assert (abroad("I take the silver."), abroad("I climb the ladder to the loft."), abroad("I set out for the Silver Ladder.")) == ([], [], [mortal.region("empire")["crossings"]["ladder"]["title"]]) and len(abroad("I look for a ship.")) == len(mortal.LANDS) - 1
    seen = play.act(who, "The barge again.", "TIME | 1 hour", kind="travel", text="Baizha")
    assert (seen["place"]["name"], world.now // 1440, seen["you"]["coin"], seen["map"]["in"]) == ("Merit Hall", start + town["days"], (left := 1000 - 40 * town["days"] - 40 * far["days"]), "")
    walk, start = next(one for one in seen["cities"] if one["title"] == "Changping"), world.now // 1440
    here = gm.Scene(world, who["party"], who["player"])
    living = sum(purse.bill(here.actor, treasures.among(here.items(who["player"])), False))
    seen = play.act(who, "Mud.", "TIME | 1 hour", text="I walk to Changping.")
    assert (seen["place"]["name"], world.now // 1440, seen["you"]["coin"]) == ("Changping", start + walk["walk"], left - 2 * living) and walk["walk"] > 3 * walk["days"] and "to Changping, on foot: " in play.asked[-2]
    seen = play.act(who, "You wade in.", f"TIME | 1 minute\nGO | {far['title']} | mud and a door")  # a passage may take them to a far place by its own word, and from there it is a way home as well
    assert seen["place"]["name"] == far["title"] and named("I travel home.") == ["Baizha"]
    with world.saving():
        world.change(who["player"], data=world.thing(who["player"])["data"] | {"coin": 0})
    seen = play.act(who, "The towpath.", "TIME | 1 hour", kind="travel", text="Baizha")
    assert "had no money for horses and boats. They walked" in play.asked[-2] and seen["you"]["coin"] == 0 and next(one for one in seen["cities"] if one["title"] == "Xiazhou")["poor"]
    assert seen["place"]["name"] == "Merit Hall" and f"travels from {far['title']} to Merit Hall" in play.asked[-2]
    seen = play.act(who, "Umbrellas again.", "TIME | 1 hour", kind="travel", text="Xiazhou")  # in any other town the one whom everybody there knows has work, for gold, and for a disciple too
    job, before = seen["standing"]["board"][0], seen["you"]["coin"]
    assert len(seen["standing"]["board"]) == 3 and job["place"].endswith("Xiazhou") and seen["standing"]["city"] == {"name": "Xiazhou", "clerk": keeper} and not seen["standing"]["home"]
    assert f"JOBS THAT {keeper} HAS at Xiazhou" in (told := standing.offers(gm.Scene(world, who["party"], who["player"]))) and job["about"] in told and "For sale" not in told
    seen = play.act(who, "The way there.", "TIME | 1 hour", text=f"I take this work: {job['title']}.")
    assert (seen["place"]["name"], seen["place"]["in"], seen["standing"]["errand"]["title"], seen["standing"]["city"]["name"]) == (job["place"], "Xiazhou", job["title"], "Xiazhou")
    play.act(who, "It comes out.", "TIME | 1 hour")
    play.act(who, "It comes to a head.", "TIME | 1 hour")
    seen = play.act(who, "It is over.", "Paid.", "TIME | 1 hour")
    assert f"stands before {keeper} at Xiazhou" in play.asked[-2] and (seen["place"]["name"], seen["standing"]["merit"], seen["standing"]["heat"]) == ("Xiazhou", 2, 0)
    assert seen["you"]["coin"] == before + int(job["pay"].split()[0]) * 100 and job["title"] not in str(seen["standing"]["board"])
    friend, _ = disciple(play, party=who["party"])  # nobody takes a friend away from what they are in the middle of
    play.act(who, "The way there.", "TIME | 1 hour", kind="errand", text=play.game.view(who["party"], who["player"])["standing"]["board"][0]["title"])
    scene, name = gm.Scene(world, who["party"], friend["player"]), world.thing(who["player"])["name"]
    assert play.game.view(friend["party"], friend["player"])["stays"] == scene.stays and scene.stays.startswith(f"{name} is in the middle of") and scene.stays in crossing.page(scene)
    assert not crossing.meant(scene, "I travel to Xiazhou and sail to Yamato.") and not roads.page(scene)
    assert not play.act(who, "You turn back.", "TIME | 1 hour\nLEFT | went home")["stays"]
    assert play.act(friend, "The barge, for two.", "TIME | 1 hour", kind="travel", text="Xiazhou")["place"]["name"] == "Xiazhou"


def test_a_camp_moves_on_with_the_season_and_takes_along_whoever_is_in_it(play, monkeypatch):
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    who, world = disciple(play, land="steppe", coin=5000)
    looks = lambda: play.game.view(who["party"], who["player"])
    at = lambda title: next(one for one in looks()["cities"] if one["title"] == title)
    everywhere = {**atlas.seats("steppe"), **atlas.read("steppe", "cities")}
    assert all(len(one["at"]) == 4 and one["grounds"].count(" | ") == 3 for one in everywhere.values()) and {*everywhere} == {*atlas.towns("steppe")}
    assert all(atlas.beside("steppe", one["at"][:2], random.Random(1), beasts.OUTSIDE) != one["at"][:2] for one in everywhere.values())  # what comes to live near a camp finds a spot on the day when it stands on its winter grounds as well

    def goes_on(days):
        with world.saving():
            world.set("clock", world.now + days * 1440)
            world.change(who["party"], data={**world.thing(who["party"])["data"], "last": world.now})

    first, other = next(one for one in looks()["cities"] if one["here"]), next(one for one in looks()["cities"] if not one["here"])
    goes_on(first["camp"]["moves"])
    home, there = at(first["title"]), at(other["title"])
    assert home["here"] and looks()["map"]["spot"] == home["at"] != first["at"] and home["at"] in home["camp"]["stops"] and there["at"] != other["at"]
    seen = play.act(who, "A long ride.", "TIME | 1 minute", kind="travel", text=there["title"])
    assert seen["place"]["name"] == there["title"] and f"{there['title']} is a camp" in play.asked[-2] and at(there["title"])["here"]
    goes_on(15 * atlas.YEAR // 2)
    assert at(there["title"])["here"] and at(first["title"])["days"] != 0
    goes_on(15 * atlas.YEAR // 2)
    assert at(there["title"])["at"] == next(one for one in seen["cities"] if one["here"])["at"]  # and in a year it has come round


def test_a_walled_city_bars_its_gate_and_somebody_who_comes_too_late_is_outside(play, monkeypatch):
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    monkeypatch.setattr(gm, "ENOUGH", 99)  # nothing is folded in this story
    monkeypatch.setattr(danger, "presses", lambda *_: None)  # and nobody there would use force
    monkeypatch.setattr(walls, "COMES", (20,))
    walled = atlas.read("jambudvipa", "cities")
    assert all(walls.gate(town)["law"] for town in walled.values())
    who, world = disciple(play, land="jambudvipa", coin=1000)
    late = lambda title: play.act(who, "The dyke road.", "TIME | 1 hour", kind="travel", text=title)
    falls = lambda die: monkeypatch.setattr(mortal.chance, "randint", lambda low, high: die if (low, high) == (1, 20) else low)
    assert "THE WALL OF Navadvara" in walls.page(gm.Scene(world, who["party"], who["player"]))
    seen = late("Kosal")
    left = seen["you"]["coin"]
    assert (seen["place"]["name"], seen["map"]["in"]) == ("Before the Gate of Kosal", "") and next(one for one in seen["cities"] if one["here"])["title"] == "Kosal" and seen["wall"]["shut"] and "opens at first light" in seen["wall"]["text"]
    assert "The gate of Kosal is barred until first light" in play.asked[-2] and "what kind of town it is" not in play.asked[-2]
    seen = play.act(who, "You knock, and somebody laughs.", "TIME | 1 minute\nGO | Kosal")  # a passage that says so opens no gate
    assert seen["place"]["name"] == "Before the Gate of Kosal" and "THE GATE OF Kosal IS BARRED" in play.asked[-2]
    falls(20)
    seen = play.act(who, "Athletics | fair | scratch | nobody | plain | to get over the wall", "On top of the wall.", "TIME | 1 minute")
    seen = play.act(who, "Down on the other side.", "TIME | 1 minute\nGO | Kosal")  # the way down is told in a passage of its own
    assert (seen["place"]["name"], seen["you"]["coin"], seen["wall"]) == ("Kosal", left, {})  # nobody asks for a toll up there
    assert "THE WALL OF Kosal" in walls.page(gm.Scene(world, who["party"], who["player"]))
    assert next(one for one in late("Saptasetu")["cities"] if one["title"] == "Kosal")["been"]
    seen = play.game.view(who["party"], who["player"])
    falls(1)
    left, hp = seen["you"]["coin"], seen["you"]["hp"]
    seen = play.act(who, "Feet in the water, and then the gate.", "TIME | 1 hour", kind="rest", text="")  # an hour's rest is a night there
    assert (seen["place"]["name"], seen["you"]["coin"], seen["you"]["hp"], world.now % 1440) == ("Saptasetu", left - 2, hp - 2, 5 * 60) and "It found them before they saw it" in play.asked[-2] and walled["Saptasetu"]["lines"][0] in play.asked[-2]
    monkeypatch.setattr(walls, "COMES", (9, 20))
    assert walls.hours(gm.Scene(world, who["party"], who["player"]), walled["Saptasetu"]) == [9]  # whoever has been there knows better
    monkeypatch.setattr(walls, "COMES", (20,))
    left = late("Talapur")["you"]["coin"]
    scene_is(play, who, 1)
    seen = play.act(who, "That is settled.", "The bar comes off.", "TIME | 1 minute")
    assert (seen["place"]["name"], seen["you"]["coin"]) == ("Talapur", left - walls.gate(walled["Talapur"])["cost"]) and "The bar comes off the gate of Talapur" in play.asked[-2]


def test_a_far_place_is_as_hard_as_it_is_whoever_comes(play, monkeypatch):
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    monkeypatch.setattr(gm, "ENOUGH", 99)  # nothing is folded in this story
    who, world = disciple(play)
    assert {one["title"] for one in play.game.view(who["party"], who["player"])["roads"] if "plant" not in one} == {"The Reed Sea", "The Ninth Kiln"}  # of the others they have not heard yet
    charts(world, who, "empire")
    far = {one["title"]: one for one in play.game.view(who["party"], who["player"])["roads"]}
    near, beyond = far["The Reed Sea"], far["The Nine Fallen Halls"]
    play.act(who, "You wade in.", f"TIME | 1 minute\nGO | {beyond['title']} | mud and a door")  # a passage may take them there by its own word, and the place is the same one
    assert (near["hard"], near["harm"], near["grade"], beyond["hard"], beyond["harm"], beyond["grade"]) == (13, "", "Spiritual", 47, "12d4", "Sovereign")
    start, fell = world.now, iter([20, 1, 20, 1, 20])
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: next(fell, 10) if (low, high) == (1, 20) else low)
    move = lambda *told: play.act(who, "Stealth | fair | scratch | nobody | plain | to be seen", *told, "TIME | 1 hour")
    seen = play.act(who, "Weeks to the west.", "TIME | 1 hour", kind="errand", text=f"{beyond['title']}, on foot")
    keeper = world.thing(world.thing(seen["place"]["id"])["data"]["keeper"])
    assert (seen["place"]["name"], world.now, seen["standing"]["errand"]["far"]) == (beyond["title"], start + beyond["walk"] * 1440 + 180, True)
    assert keeper["name"] in play.asked[-2] and "far beneath that" in play.asked[-2] and mind.level(keeper) == 13
    with world.saving():  # somebody there wants something of them, and it is the errand that goes on
        world.change(who["party"], data=world.thing(who["party"])["data"] | {"scene": 1, "threat": {"who": keeper["id"], "with": [], "now": False, "wants": "the coat"}})
    seen = move("It does not see you.")  # a 20, against 47
    assert "against 47: success" in play.asked[-2] and seen["you"]["hp"] == seen["you"]["max_hp"]
    assert world.thing(seen["you"]["errand"]["find"])["holder"] == seen["place"]["id"]  # there is something, and nobody has told them where
    with world.saving():
        world.change(who["party"], data={key: value for key, value in world.thing(who["party"])["data"].items() if key != "threat"})
    assert "takes 12 damage" in (move("It does."), play.asked[-2])[1]
    wake = lambda *told: play.act(who, *told, "TIME | 1 hour", kind="cling")
    monkeypatch.setattr(roads, "harm", lambda *_: "1d4")  # enough for somebody who has just got up
    assert wake("You come to.")["place"]["name"] == beyond["title"]
    assert move("It does again.")["place"]["name"] == beyond["title"]  # nobody is home while they lie there
    find = seen["you"]["errand"]["find"]
    play.act(who, "You come to with it in your hand.", "Home.", "TIME | 1 hour", OSError("now"), kind="cling")
    seen = play.act(who, "now in your hand | YOU", "A mat.", "TIME | 1 minute")  # by whatever name: nobody has said its own, and it is asked again
    assert world.thing(find)["holder"] == who["player"] and "errand" not in seen["you"]
    assert (world.now, seen["place"]["name"]) == (start + 2 * beyond["walk"] * 1440 + 721, mortal.region("empire")["standing"]["disciple"]["at"]) and seen["you"]["hp"] == seen["you"]["max_hp"]
    assert play.act(who, "A door.", "TIME | 1 minute\nGO | The Halls | lamps")["place"]["name"] == "The Halls"  # a part of a far name is another place


def test_what_is_on_no_map_is_stumbled_on_and_closes_behind_whoever_comes_through(play, monkeypatch):
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    monkeypatch.setattr(gm, "ENOUGH", 99)  # nothing is folded in this story
    monkeypatch.setattr(manuals, "LEFT", {"way": 1})
    who, world = disciple(play)
    charts(world, who, "empire")
    every, shown = atlas.read("empire", "hidden"), lambda seen: {one["title"]: one for one in seen["roads"] if one["title"] in atlas.read("empire", "hidden")}
    assert not shown(play.game.view(who["party"], who["player"])) and not any(title in text for title in every for text in map(str, atlas.pages("empire")))  # no map and no book has them
    monkeypatch.setattr(wilds, "perils", lambda *_: [])  # nothing else stops them on this road
    monkeypatch.setattr(hidden, "falls", lambda chance: chance not in (folds.OFTEN, hidden.DEEP))
    monkeypatch.setattr(pace, "left", LEFT)
    scene_is(play, who, 1)
    seen = play.act(who, "It is done.", "A hole in the wall.", "TIME | 1 minute")
    corner = every[seen["place"]["name"]]
    assert corner["about"] in play.asked[-2] and seen["place"]["in"] == mortal.region("empire")["sect"] and seen["standing"]["home"]  # around the corner from home is still at home
    assert (shown(seen)[corner["title"]]["level"], shown(seen)[corner["title"]]["days"]) == ("?", 0)
    monkeypatch.setattr(pace, "left", lambda *_: 99)
    start, town = world.now // 1440, next(one for one in seen["cities"] if one["title"] == "Xiazhou")
    seen = play.act(who, "The road, and a hole in it.", "TIME | 1 minute", kind="travel", text="Xiazhou, on foot")
    deep, gone = every[seen["place"]["name"]], world.now // 1440 - start
    assert deep["about"] in play.asked[-2] and 0 < gone < town["walk"] and deep is not corner  # they never got to where they wanted to go
    assert (shown(seen)[deep["title"]]["days"], shown(seen)[corner["title"]]["walk"]) == (0, gone) and "harm" not in shown(seen)[deep["title"]]
    monkeypatch.setattr(hidden, "falls", lambda chance: False)
    monkeypatch.setattr(roads, "harm", lambda *_: "")
    scene = gm.Scene(world, who["party"], who["player"])
    assert standing.meant(scene, "I go in.", lambda *_: deep["title"], {}) == ("errand", deep["title"]) and f"STANDS BEFORE {deep['title']}" in roads.page(scene)
    other = play.born()
    theirs = lambda: roads.alone(gm.Scene(world, other["party"], other["player"]))
    with world.saving():
        world.learns([other["player"]], scene.place["id"])
    assert deep["title"] in theirs()
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: 20 if (low, high) == (1, 20) else low)  # however deep it goes
    start = world.now
    seen = play.act(who, "Dark.", "TIME | 1 hour", kind="errand", text=deep["title"])
    assert deep["title"] not in theirs()  # two do not go into it at the same time and both come out with what is there
    assert "has sat before it since then" in world.named(seen["standing"]["errand"]["mate"], "person")["about"]  # whoever has not dared to go in alone
    play.act(who, "It comes out.", "TIME | 1 hour")
    play.act(who, "It comes to a head.", "TIME | 1 hour")
    left = world.thing(world.thing(who["player"])["data"]["errand"]["find"])
    assert left["name"] not in str(play.asked)  # it is at the end of the way
    seen = play.act(who, "It is over.", "Grass, and no door.", f"TIME | 1 hour\nITEM | {left['name']} | old and heavy | {seen['you']['name']}")
    assert left["name"] in play.asked[-2] and [item["id"] for item in seen["you"]["items"] if item["name"] == left["name"]] == [left["id"]]
    assert deep["teaches"] in play.asked[-2] and (seen["arts"]["lesson"], seen["place"]["name"], world.now) == (deep["teaches"], deep["title"], start + 720)
    assert deep["title"] not in shown(seen) and corner["title"] in shown(seen) and "STANDS BEFORE" not in roads.page(gm.Scene(world, who["party"], who["player"]))
    assert play.act(who, "On, by barge.", "TIME | 1 hour", kind="travel", text="Xiazhou")["map"]["in"] == "Xiazhou"
    dead = world.thing(left["data"]["by"])  # somebody has left it there to be learned from, and asks something for it
    assert left["name"] == f"Legacy of {dead['name']}: The {dao.every()[dead['data']['aspect']]['name']}" and dead["state"] == "dead"
    with world.saving():
        unthreatened(world, who)
    for luck in (min, max):  # and asks for it once
        monkeypatch.setattr(mortal.chance, "randint", lambda *two: luck(two))
        seen = play.act(who, "Slow days.", "TIME | 1 hour", kind="train", text=left["name"])
    assert left["data"]["treasure"]["id"] in world.bodies.of(world.thing(who["player"]))["learned"] and [promise["name"] for promise in seen["promises"]] == [dead["name"]]
    promise = world.one("SELECT id FROM thing WHERE kind='promise' AND name=?", dead["name"])["id"]
    with world.saving():
        world.change(promise, data={**world.thing(promise)["data"], "due": world.now - days.GRACE - 1})
    play.act(who, "Rain.", "TIME | 1 day")
    seen = play.act(who, "Morning.", "TIME | 1 minute", kind="sleep")
    assert [(mark["name"], mark["grade"]) for mark in seen["scars"]["marks"]] == [(f"Debt to {dead['name']}", "notable")] and world.thing(promise)["data"]["else"] in play.asked[-2]


def test_a_deep_place_is_known_one_room_at_a_time(play, monkeypatch):
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    monkeypatch.setattr(gm, "ENOUGH", 99)
    who, world = disciple(play)
    monkeypatch.setattr(hidden, "falls", lambda chance: chance in (hidden.CORNER, hidden.DEEP))
    monkeypatch.setattr(pace, "left", LEFT)
    unheard = world.fresh.unheard
    monkeypatch.setattr(world.fresh, "unheard", lambda pool: unheard([title for title in pool if title not in atlas.read("empire", "springs")]))
    scene_is(play, who, 1)
    seen = play.act(who, "It is done.", "A hole in the wall.", "TIME | 1 minute")
    title = seen["place"]["name"]
    place = atlas.read("empire", "deep")[title]
    rooms, start = place["rooms"], world.now
    assert place["about"] in play.asked[-2] and place["rule"] not in play.asked[-2]
    monkeypatch.setattr(roads, "harm", lambda *_: "")
    seen = play.act(who, "Inside.", "TIME | 1 hour", kind="errand", text=title)
    on = lambda: world.thing(who["player"])["data"]["errand"]
    gift = world.thing(on()["find"])
    assert world.now == start and rooms[0]["see"] in play.asked[-2] and rooms[0]["through"] not in play.asked[-2]
    for part, room in enumerate(rooms, 1):
        assert seen["standing"]["errand"]["room"] == {"number": part, "title": room["title"], "behind": [old["title"] for old in rooms[:part - 1]]}
        assert place["rule"] not in str(seen) and not any(ahead["title"] in str(seen) for ahead in rooms[part:])
        assert all(word in play.asked[-2] for word in (place["whose"], place["rule"], on()["wrong"], room["see"], room["stop"]))
        assert all(old["title"] in play.asked[-2] for old in rooms[:part - 1]) and not any(ahead["title"] in play.asked[-2] for ahead in rooms[part:])
        assert not any(room[key] in play.asked[-2] for key in ("through", "take"))
        before = world.now
        seen = play.act(who, "NO", "You have a look.", "TIME | 5 days", kind="look" if part == 1 else "you", text="I look closely at the pans and count them")
        assert (on()["part"], world.now) == (part, before + 60)
        assert all(word in play.asked[-2] for word in (place["rule"], room["see"], room["stop"])) and room["through"] not in play.asked[-2] and not any(ahead["see"] in play.asked[-2] for ahead in rooms[part:])
        monkeypatch.setattr(mortal.chance, "randint", lambda low, high: low)
        if part in (1, len(rooms)):  # whoever fails is still in this room, in the last one as well, and nothing of the next has slipped out
            seen = play.act(who, "YES", "Not yet.", f"TIME | 1 minute\nGO | {room['title']} | a room", text="I go on")
            assert (on()["part"], world.now) == (part, before + 120) and room["through"] in play.asked[-2] and not any(word in play.asked[-2] for word in (hidden.END, *(ahead["see"] for ahead in rooms[part:])))
        monkeypatch.setattr(mortal.chance, "randint", lambda low, high: 20 if (low, high) == (1, 20) else low)
        records = f"TIME | 1 minute\nGO | {room['title']} | a room" + f"\nITEM | {gift['name']} | old | here" * (part == len(rooms) - 1)
        seen = play.act(who, "YES", "On.", *["The way closes."] * (part == len(rooms)), records, text="I go on")
        assert world.now == start + 60 * (part + 1 + (part == len(rooms))) + 720 - 720 * (len(rooms) - part) // len(rooms)
        assert part == len(rooms) or seen["place"]["name"] == title
        assert len(world.things("kind='item' AND name=?", gift["name"])) == 1
        assert room["through"] in play.asked[-2] and room["take"] in play.asked[-2]
        assert (gift["name"] in play.asked[-2]) == (part >= len(rooms) - 1)
    assert seen["arts"]["lesson"] == place["teaches"]
    assert world.thing(gift["id"])["holder"] == who["player"] and world.setting("found")[title]["shut"] == seen["you"]["name"]


def test_a_fold_opens_for_whoever_finds_out_how_and_has_a_law_and_a_clock_of_its_own(play, monkeypatch):
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    monkeypatch.setattr(gm, "ENOUGH", 99)  # nothing is folded in this story
    who, world = disciple(play)
    monkeypatch.setattr(hidden, "falls", lambda chance: True)
    monkeypatch.setattr(pace, "left", LEFT)
    scene_is(play, who, 1)
    seen = play.act(who, "It is done.", "A seam in the air.", "TIME | 1 minute")
    monkeypatch.setattr(hidden, "falls", lambda chance: False)
    monkeypatch.setattr(pace, "left", lambda *_: 99)
    monkeypatch.setattr(roads, "harm", lambda *_: "")
    title, shown = seen["place"]["name"], lambda seen: next(one for one in seen["roads"] if one["title"] == seen["place"]["name"])
    fold = folds.every()[title]
    assert all(fold[part] in play.asked[-2] for part in ("about", "entry", "clock")) and fold["entry"] not in str(seen)
    assert (shown(seen)["level"], shown(seen)["riddle"]["dc"], shown(seen)["days"]) == ("?", 16, 0)
    scene, start = gm.Scene(world, who["party"], who["player"]), world.now
    assert not standing.take(scene, [], title) and "find out what opens it" in roads.offers(scene) and standing.meant(scene, "I go in.", lambda *_: title, folds.meant(scene, "I go in.")) == ("fathom", title)
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: low)
    with world.saving():
        world.change(who["party"], place=world.named(scene.land["standing"]["disciple"]["at"], "place")["id"])
    seen = play.act(who, "Behind it is the same grass.", "TIME | 1 hour", kind="fathom", text=title)  # from around the corner, and then they sit before it
    assert (shown(seen)["riddle"]["dc"], world.now) == (13, start + 360) and fold["entry"] in play.asked[-2] and fold["entry"] not in str(seen)
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: 20 if (low, high) == (1, 20) else low)  # however deep it goes
    seen = play.act(who, "YES", "Warm air, and then not.", "TIME | 9 hours", text="I do the one thing that opens it.")  # they have thought of it themselves
    assert fold["entry"] in play.asked[-2] and fold["law"] in play.asked[-2] and not seen["standing"]["errand"]["law"]
    assert world.now == start + 360 + fold["hours"] * 15  # what passes in there is not what passes outside
    for _ in range(2):  # what holds in there shows itself first, and then it can be used
        seen = play.act(who, "On.", "TIME | 1 hour")
    assert seen["standing"]["errand"]["law"] == fold["law"] and fold["law"] in roads.offers(gm.Scene(world, who["party"], who["player"]))
    find = world.thing(world.thing(who["player"])["data"]["errand"]["find"])
    play.act(who, "It is over.", "Grass, and no seam.", f"TIME | 1 hour\nITEM | {find['name']} | old | {seen['you']['name']}")
    left = find["data"]["treasure"]
    assert world.now == start + 360 + fold["hours"] * 60 and manuals.subject(left["teaches"], left["id"])["of"] == fold["way"]  # what a master has left there is of its own Way
    assert all(folds.new(scene)["title"] != title for _ in range(25))  # there is one of each in a world


def test_a_plant_is_taken_from_where_it_grows_and_then_eaten_or_sold(play, monkeypatch):
    who, world = disciple(play)
    scene = lambda: gm.Scene(world, who["party"], who["player"])
    grows = lambda gift: next(title for title, one in herbs.every(scene()).items() if one["gift"] == gift)
    seen, level = play.game.view(who["party"], who["player"]), scene().actor["body"]["level"]
    assert {one["level"] <= level + herbs.BEYOND for one in seen["roads"] if "plant" in one} == {True} and any("PLANTS that hold qi" in asked for asked in play.asked)
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: high)
    here = scene()
    near = sorted(herbs.every(here).values(), key=lambda one: atlas.away(here, one))
    assert [one["title"] for one in seen["roads"] if "plant" in one] == [one["title"] for one in near[:12]]
    assert herbs.meant(scene(), "").keys() == {one["title"] for one in near[:4]}
    assert near[-1]["title"] in herbs.meant(scene(), near[-1]["plant"])
    title, since = next(one["title"] for one in near[:12] if one["gift"] == "sits"), world.now
    [far] = [one for one in seen["roads"] if one["title"] == title]
    seen = play.act(who, "It comes out.", "TIME | 1 hour", kind="gather", text=title)
    [found] = [one for one in seen["you"]["items"] if one.get("eat")]
    assert (seen["place"]["name"], far["walk" if far["poor"] else "days"]) == (title, (world.now - since) // 1440) and found["name"] == far["plant"]["name"]
    assert title not in [one["title"] for one in seen["roads"]]  # until it has grown again
    had = gathered(seen)
    seen = play.act(who, "It is bitter.", "TIME | 1 hour", kind="eat", text=found["name"])
    assert gathered(seen) == had + herbs.SITS * far["level"] and not [one for one in seen["you"]["items"] if one.get("eat")]

    with world.saving():  # what closes wounds, and what a counter gives
        one = (here := scene()).actor
        one["data"]["hurt"] = 3
        for gift in ("closes", "mends"):
            here.hand([], world.thing(treasures.lay(world, herbs.lot(herbs.every(here)[grows(gift)]), here.place["id"], "empire")), one)
        bag = {item["data"]["treasure"]["gift"]: name for name, item in herbs.mine(here).items()}
        assert "Every wound" in herbs.eat(here, [], bag["closes"]) and not one["data"]["hurt"] and "nothing in this body" in herbs.eat(here, [], bag["mends"])
    here, kind = scene(), standing.of(scene())
    plain, sought = (next({"data": herbs.lot(one)["data"]} for title, one in atlas.plants("empire").items() if (title == herbs.wanted(here)["title"]) == sought) for sought in (False, True))
    assert [standing._asked(here, one) * (2 - full) for one, full in ((plain, False), (sought, True))] == [treasures.price(plain), treasures.price(sought)]
    monkeypatch.setitem(kind, "wants", ["plants"])
    monkeypatch.setattr(standing, "of", lambda *_: kind)
    assert standing._asked(here, plain) == treasures.price(plain)


def test_a_beast_is_heard_of_read_from_its_trail_and_hunted_for_what_the_town_pays(play, monkeypatch):
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    monkeypatch.setattr(gm, "ENOUGH", 99)  # nothing is folded in this story
    monkeypatch.setattr(roads, "harm", lambda *_: "")
    who, world = disciple(play)
    assert len(beasts.every(world, "empire")) >= 2 and not any("beast" in one for one in play.game.view(who["party"], who["player"])["roads"])  # nobody has told them of any
    with world.saving():
        world.set("great empire", 0)
        beasts.goes_on(world, mortal.region("empire"), world.now // 1440, list)
    [old] = [one for one in beasts.every(world, "empire").values() if beasts.great(one)]
    assert old["level"] >= 20
    monkeypatch.setattr(beasts, "_thrown", lambda *_: ({"animal": "wolf", "seed": 3}, 5))
    number = itertools.count(1)
    monkeypatch.setattr(beasts, "_called", lambda *_: f"Two Faces {next(number)}")  # one beast, in the fight as well
    with world.saving():
        beasts._comes(world, mortal.region("empire"), world.now // 1440)
        title = [*world.setting("beasts")][-1]
        beasts._stirs(world, world.setting("beasts")[title], world.now // 1440 - 4)
    [told] = world.rows("SELECT id, text FROM event WHERE id IN (SELECT event FROM part WHERE thing=?)", world.setting("beasts")[title]["beast"])
    one = world.setting("beasts")[title]
    assert one["name"] in told["text"] and one["breaks"] not in told["text"]
    shown = lambda seen: next(one for one in seen["roads"] if one["title"] == title)
    seen = shown(play.act(who, "Somebody at the well talks.", f"TIME | 1 minute\nHEARD | {told['id']}"))
    assert (seen["level"], seen["beast"]["read"], seen["trail"]["dc"], seen["days"] > 0) == ("?", [], 13, True) and one["breaks"] not in str(seen)

    scene = gm.Scene(world, who["party"], who["player"])
    choice = next(line for line, (kind, *_) in beasts.meant(scene, "I follow its tracks.").items() if kind == "track" and title in line)
    for die, many in ((1, 0), (20, 1), (20, 2), (20, 3)):  # the first time it has noticed them before they noticed anything
        monkeypatch.setattr(mortal.chance, "randint", lambda low, high, die=die: die if (low, high) == (1, 20) else low)
        seen = play.act(who, "Prints.", "TIME | 1 hour", kind="track", text=choice)
        assert (seen["place"]["name"], len(shown(seen)["beast"]["read"])) == (title, many) and (one["breaks"] in str(seen)) == (many == 3)
        assert (world.thing(who["party"])["data"].get("threat", {}).get("who") == one["beast"]) == (many == 0)
        with world.saving():
            unthreatened(world, who)
    assert (shown(seen)["level"], shown(seen)["beast"]["read"][2], "trail" in shown(seen)) == (5, one["breaks"], False)
    with world.saving():  # it does not leave while somebody is there, also in a place inside its ground
        yard = world.thing(who["party"])["place"]
        for one_of in (who["party"], who["player"]):
            world.change(one_of, place=world.add("place", "The den", region="empire", place=yard))
        beasts.goes_on(world, mortal.region("empire"), one["until"], list)
        bend = world.add("place", "The bend", region="empire")
        for one_of in (who["party"], who["player"], one["beast"]):  # and one that has come upon them on the road does not go home while they stand there
            world.change(one_of, place=bend)
        beasts.goes_on(world, mortal.region("empire"), world.now // 1440, list)
        met = world.thing(one["beast"])["place"]
        for one_of in (who["party"], who["player"]):
            world.change(one_of, place=yard)
    assert title in world.setting("beasts") and met == bend

    purse = seen["you"]["coin"]
    play.act(who, "You go in.", "TIME | 1 hour", kind="errand", text=title)
    assert one["breaks"] in play.asked[-2] and not beasts.offers(gm.Scene(world, who["party"], who["player"]))
    my, sheets = world.thing(who["player"])["name"], world.bodies
    sheets.kept[my]["level"] = 5
    play.act(who, "It circles.", "TIME | 1 hour")
    assert one["breaks"] in beasts.offers(gm.Scene(world, who["party"], who["player"]))
    play.act(who, "You go at it.", f"FIGHT | {my} | {one['name']} | blood")  # whoever has read its trail to the end comes from where it does not look
    assert sheets.how["caught"] == [one["beast"]] and not beasts.beaten(world, one, world.now)
    play.act(who, "It is down.", "TIME | 1 minute", kind="fight", text="")
    assert sheets.fights[-1][:2] == ([my], [one["name"]]) and beasts.beaten(world, one, world.now) and world.thing(who["party"])["data"]["mercy"] == [one["beast"]]
    with world.saving():  # whoever lets it go has won all the same, after a bad trail and a long way home
        world.set("clock", world.now + 3 * 1440)
        assert standing._done(gm.Scene(world, who["party"], who["player"]), world.thing(who["player"])["data"]["errand"] | {"failed": 9})
        world.set("clock", world.now - 3 * 1440)
    seen = play.act(who, f"It falls, and round the Core of {one['name']} the cold burns away.", "TIME | 1 hour", "YES")  # the game master has not written down that it is dead
    assert f"{one['name']} is helpless" in play.asked[-3]
    [core] = [item for item in world.things("kind='item' AND holder=?", who["player"]) if item["data"].get("treasure", {}).get("core")]
    seen = play.act(who, "It is over.", "Somebody counts it out.", f"TIME | 1 hour\nGONE | {one['name']} | dead, and cut open")  # nothing dies twice
    assert [core] == [item for item in world.things("kind='item' AND holder=?", who["player"]) if item["data"].get("treasure", {}).get("core")]
    assert seen["you"]["coin"] == purse + 5 * (beasts.PAYS + beasts.MORE) * mortal.COINS["GT"] and world.thing(one["beast"])["state"] == "dead" and all(row["title"] != title for row in seen["roads"])
    with world.saving():  # and what they have cut out of it goes into a technique of their own
        world.bodies.kept[seen["you"]["name"]]["level"] = 5
        world.change(who["player"], data=world.thing(who["player"])["data"] | {"coin": 0, "merit": 0})
    [group] = own.offers(gm.Scene(world, who["party"], who["player"]))
    offer = group["rows"][0]
    assert offer["can"] and offer["cores"] == [core["name"]]
    with world.saving():  # a land without its dragon waits long for the next one
        beasts._goes(world, old, "dead")
        for later, many in ((0, 0), (1, 0), (beasts.AGES * beasts.NEXT[1], 1)):
            beasts.goes_on(world, mortal.region("empire"), world.now // 1440 + later, list)
            assert sum(map(beasts.great, beasts.every(world, "empire").values())) == many
    hunter = next(one for one in days.people(world, mortal.region("empire")) if mind.level(one))
    for won, news in ((None, "torn clothes"), (0, "brought home"), (1, "should have been back long ago")):  # others go after them too, and it is fought out
        sheets.goes = {"won": won}
        with world.saving(), monkeypatch.context() as luck:
            luck.setattr(mortal.chance, "random", lambda: 0)
            beasts._comes(world, mortal.region("empire"), world.now // 1440)
            beasts._ends(world, one := [*world.setting("beasts").values()][-1], world.now // 1440, [hunter])
        play.act(who, "Rain.", "TIME | 1 minute")
        assert news in world.rows("SELECT text FROM event WHERE text LIKE ? ORDER BY id", f"{hunter['name']} of %")[-1]["text"]
        assert (world.thing(one["beast"])["state"], world.thing(hunter["id"])["state"]) == ("dead" * (won == 0), "dead" * (won == 1))


def test_whoever_does_what_breaks_a_divine_beast_has_an_animal_before_them(play, monkeypatch):
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    monkeypatch.setattr(gm, "ENOUGH", 99)  # nothing is folded in this story
    monkeypatch.setattr(roads, "harm", lambda *_: "")
    who, world = disciple(play)
    monkeypatch.setattr(beasts, "_woken", lambda *_: ({"animal": "wolf", "core": "base", "divine": "fire"}, beasts.DIVINE))
    with world.saving():
        beasts._comes(world, mortal.region("empire"), world.now // 1440, True)
        title, one = [*world.setting("beasts").items()][-1]
        beasts._stirs(world, one, world.now // 1440 - 4)
    aspect = beasts.beast.ASPECTS["fire"]
    assert aspect["title"] in one["name"] and aspect["law"] in one["does"] and aspect["law"] not in str(one["shows"]) and one["breaks"] == aspect["opening"]
    [told] = world.rows("SELECT id FROM event WHERE id IN (SELECT event FROM part WHERE thing=?)", one["beast"])
    play.act(who, "Somebody at the well talks.", f"TIME | 1 minute\nHEARD | {told['id']}")
    friend, _ = disciple(play, party=who["party"])
    play.act(who, "You go in.", "TIME | 1 hour", kind="errand", text=title)
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: 15 if (low, high) == (1, 20) else low)
    name, friends = (world.thing(each["player"])["name"] for each in (who, friend))
    stands = lambda: (world.thing(who["player"])["data"]["errand"]["part"], world.now, world.thing(who["party"])["data"]["scene"])
    for does, passed, *more in ((who, False), (friend, True, "BREAKS")):  # the same roll, against what is stronger than anybody and against the deed, whoever of them does it
        before = stands()
        seen = play.act(does, "Persuasion | fair | scratch | nobody | plain | to be let near", *more, "You kneel.", "TIME | 1 minute", text="I hold out my hands.")
        assert next(line["data"]["passed"] for line in reversed(seen["lines"]) if line["kind"] == "roll") == passed == ("divine" not in world.thing(one["beast"])["data"]["beast"])
    assert stands()[0] == before[0] + 1 and f"WHERE {name}, {friends} and " in play.asked[-2] and seen["standing"]["errand"]["lead"] == name and not seen["standing"]["board"]  # a friend is out on it as well, and takes it further like whoever has taken it on
    before = stands()
    play.act(who, "They look at each other.", "HOLD | I nod.", "TIME | 1 hour", text="I ask her who she is.")
    assert stands() == before and f"Stop before {friends} has answered" in play.asked[-3]  # what they say to each other uses up nothing of it
    scene = gm.Scene(world, who["party"], who["player"])
    for name in ("The Distance Between Blade and Child", "The Beast That Walks Behind You", one["name"]):  # whatever it is called, it is one, and nobody else
        with world.saving():
            world.change(one["beast"], name=name)
        assert [each["id"] for each in danger.fight.side(scene, danger.fight.PARTS.split(name))] == [one["beast"]]
    keeper = world.thing(one["beast"])
    assert keeper["data"]["level"] < 5 and beasts.keeps(scene, one, keeper).startswith(f"{one['name']} was {one['look']}")
    seen = play.act(who, "Persuasion | fair | scratch | nobody | plain | to lead it out", "It comes along.", "It is over.", "TIME | 1 minute", text="I hold out my hands.")
    assert one["beast"] not in [each["beast"] for each in world.setting("beasts").values()] and seen["you"]["coin"] > 400 * mortal.COINS["GT"]  # the town is rid of it, and pays
    assert all(gathered(play.game.view(each["party"], each["player"])) for each in (who, friend))  # both have learned from it


def test_over_the_sea_a_disciple_is_a_stranger_and_at_home_still_a_disciple(play, monkeypatch):
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    monkeypatch.setattr(gm, "ENOUGH", 99)  # nothing is folded in this story
    who, world = disciple(play)
    way, start, there = mortal.region("empire")["crossings"]["yamato"], world.now, mortal.region("yamato")
    sea = atlas.days(atlas.over("empire", "yamato"))
    with world.saving():
        world.change(who["player"], data=world.thing(who["player"])["data"] | {"coin": 20 * sea + 1, "heat": {"empire": 4}})
    seen = play.act(who, "Grey water.", "TIME | 1 hour", "At home, summed up.", kind="cross", text=way["title"])
    assert (seen["region"]["key"], seen["place"]["name"], seen["you"]["coin"], world.now // 1440) == ("yamato", there["start"], 0, start // 1440 + sea) and seen["you"]["poor"]  # the last copper went on living
    assert "counts for nothing here" in play.asked[-3] and there["paths"]["Qi Cultivation"] in play.asked[-3] and "never seen them before" in play.asked[-3]
    assert seen["you"]["trial"] == "sectless" and {one["title"] for one in seen["standing"]["board"]} <= book.errands("yamato", "jobs").keys() and not seen["standing"]["heat"]
    seen = play.act(who, "Grey water again.", "TIME | 1 hour", "Abroad, summed up.", kind="cross", text=there["crossings"]["empire"]["title"])
    assert there["crossings"]["empire"]["work"] in play.asked[-3] and "has been here before" in play.asked[-3]  # no money for the way back
    assert "At home, summed up." in play.asked[-3] and "The dormitory." not in play.asked[-3]  # what lies over the sea is told in short
    assert (seen["region"]["key"], seen["you"]["trial"]) == ("empire", "disciple") and {one["title"] for one in seen["standing"]["board"]} <= book.errands("empire", "duties").keys() and seen["standing"]["heat"] == 4


def test_whoever_wants_no_sect_wakes_in_a_far_town_and_lives_off_work(play, monkeypatch):
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    monkeypatch.setattr(gm, "ENOUGH", 99)  # nothing is folded in this story
    world, life = play.game.world, {**slip.drawn(play.game.world, "empire"), "start": "town"}
    who = play._run(("An inn.", "Somebody knows.", "TIME | 5 minutes"), lambda: play.game.begin(life))
    first, second, _ = play.game.view(who["party"], who["player"])["standing"]["board"]
    scene = gm.Scene(world, who["party"], who["player"])
    assert life["against"] in play.asked[0] and f"{first['title']}, at {first['place']}, with {first['who']}" in play.asked[1] and "wants none over them" in play.asked[1]  # the first evening brings word of a way that they can take
    town = scene.city["title"]  # any but the sect's, which is too far away to take its trial after all
    assert first["title"] in book.errands("town", "ways") and world.town(world.named(first["who"], "person")["place"]) == scene.place["id"] and not pace.climbs(scene, "I climb after all.", lambda *_: "BEGINS")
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


def test_whoever_belongs_to_no_house_gets_into_one_at_its_gate(play, monkeypatch):
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    monkeypatch.setattr(gm, "ENOUGH", 99)  # nothing is folded in this story
    monkeypatch.setattr(standing, "HUNTED", 9)  # and nobody asks for papers
    monkeypatch.setattr(danger, "presses", lambda *_: None)  # or would use force
    land, look = mortal.region("empire/bells"), lambda who: play.game.view(who["party"], who["player"])
    goes = lambda who: play.act(who, "The way there.", "TIME | 1 hour", kind="travel", text=f"{land['map']['town']}, on foot")
    mortal_, world = play._run(("An inn.", "Somebody knows.", "TIME | 5 minutes"), lambda: play.game.begin({**slip.drawn(play.game.world, "empire"), "start": "town"})), play.game.world
    assert not look(mortal_)["door"] and goes(mortal_)["door"]["trial"] == land["starts"]["trial"]
    seen = play.act(mortal_, "A brush.", "TIME | 1 hour", kind="door", text="")
    assert (seen["you"]["trial"], seen["you"]["sect"], seen["door"]) == ("waiting", "empire/bells", None) and land["law"] in play.asked[-2]
    assert play.act(mortal_, "Ropes.", "TIME | 1 minute", kind="climb", text="")["place"]["name"] == land["gate"]

    who, _ = disciple(play)
    with world.saving():
        world.change(who["player"], data={**{key: value for key, value in world.thing(who["player"])["data"].items() if key != "house"}, "trial": "sectless"})
    seen, fights = goes(who), lambda: (play.act(who, "One is down.", "TIME | 1 minute", kind="fight", text=""), play.asked[-2])
    assert seen["door"]["sect"] == land["sect"] and not seen["door"]["trial"] and not seen["door"]["shut"]
    world.bodies.goes["won"] = 1
    seen = play.act(who, "They let you in.", "TIME | 1 minute", kind="door", text="")
    assert seen["place"]["name"] == land["standing"]["disciple"]["bouts"]["at"] and world.named(seen["fight"]["names"][1])["data"]["level"] == seen["you"]["level"] and not seen["door"]
    seen, told = fights()
    assert "stays outside" in told and seen["you"]["trial"] == "sectless" and "ask again in 30 days" in seen["door"]["shut"]
    with world.saving():
        world.set("clock", world.now + doors.AGAIN * 1440)
    world.bodies.goes["won"] = 0
    play.act(who, "They let you in.", "TIME | 1 minute", text=f"Ask the {land['sect']} to be taken in: I do that at the gate.")
    seen, told = fights()
    assert "is taken in" in told and (seen["you"]["trial"], seen["you"]["sect"], seen["sect"]["name"]) == ("disciple", "empire/bells", land["sect"]) and seen["place"]["name"] == land["standing"]["disciple"]["mat"]
    seen = play.act(who, "The road.", "TIME | 1 minute", kind="quit", text="house")
    assert f"what belongs to the {land['sect']}" in play.asked[-2] and "nobody is taken in twice" in seen["door"]["shut"]


def test_merit_buys_what_leads_to_the_next_level(play, monkeypatch):
    who, world = disciple(play, "Way of Water", learned=["tianxia.talent.water.cleansing_water_action_30_ft_0_cp"], merit=100, attained={QI: 280})
    mine = world.bodies.kept[world.thing(who["player"])["name"]]
    mine["versions"] = Sheets.VERSIONS[:1]
    seen = play.act(who, "In the margin: nine merit.", "TIME | 5 hours", kind="study", text="In Changping they ask whether the Emperor on the Dragon Throne is still alive. Is he?")  # the town has a secret of its own
    assert world.setting("truths")["p:empire:The Emperor and the Dragon Throne"] in play.asked[-2] and seen["place"]["name"] == "Scripture Pavilion"
    ware = next(one["name"] for one in standing.shelf(gm.Scene(world, who["party"], who["player"])) if one["cost"] <= 95)
    assert standing.meant(gm.Scene(world, who["party"], who["player"]), "I go to the old lock for the treasure", lambda *_: ware, {}) is None  # nobody buys what they have not named
    seen = play.act(who, "Bitter.", "TIME | 5 hours", kind="pill")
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
    seen = play.act(who, "Close.", "TIME | 1 minute", kind="rise", text=f"mat | {art['key']}= |  |  |  |  | {rain['id']} |  | ")
    assert (seen["you"]["level"], gathered(seen), seen["standing"]["merit"], seen["place"]["name"]) == (1, 150, 70, "The Halfway Inn")
    with world.saving():
        world.change(who["player"], data={**world.thing(who["player"])["data"], "attained": {QI: 300}, "marks": []})  # the grave mark of the first try would hold them back until it has healed
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: high)
    seen = play.act(who, "It opens.", "TIME | 1 minute\nREST | long", kind="rise", text=f"chamber | {art['key']}= | a school |  | WIS |  | {rain['id']} |  | ")
    assert (seen["you"]["level"], gathered(seen), seen["standing"]["paths"][0]["needed"], seen["standing"]["merit"]) == (2, 0, 600, 45)
    assert seen["you"]["max_hp"] > before and seen["place"]["name"] == "The Spirit Chambers" and seen["lines"][-1]["kind"] == "gm"
    assert seen["arts"]["versions"] == [Sheets.VERSIONS[0], Sheets.VERSIONS[2]] and f"now follow {rain['name']}" in play.asked[-2]
    assert world.bodies.rose == [("a school", "", "WIS")] and art["name"] in [one["name"] for one in seen["arts"]["known"]] and f"{art['name']}: {art['about']}" in play.asked[-2]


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
            world.change(who["player"], data={**{key: value for key, value in data().items() if key not in ("dying", "marks")}, "attained": {QI: 300}, "hurt": 0, **more})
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


def test_immortal_arts_in_a_scene(play):
    """A piece paid for in the Workshop must reach both readers, and its price must outlast the scene."""
    assert set(own.IMMORTAL) == set("""persistent_seal planar_gate_lock reveal_source reveal_path reveal_value permanent_revelation_mark false_signature trace_erasure
        deviation_hidden_injury_symptom_relief planar_world_crossing regional_domain persistent_domain domain_sovereignty material_creation vessel_creation resource_creation
        wealth_creation day_creation permanent_creation living_creation soul_bearing_creation ascension_material_creation omen_reading destined_arrival root_restoration soul_sight
        memory_mark death_soul_boundary soul_transfer ascension_gate world_law_appeal realm_mandate heavenly_law_alteration known_name_required trace_remains named_harm_only
        direct_line_of_command detectably_created debt_created fate_scar known_name memory_fracture memory_offering true_name_required higher_authority_notice""".split())
    assert all(25 <= len(text.split()) <= 60 for text in own.IMMORTAL.values())
    who, world = disciple(play)
    scene = gm.Scene(world, who["party"], who["player"])
    source, stats = {"name": "Qi Sensing", "effects": []}, {"cl": 15, "pb": 5, "mod": 4}
    shop = SimpleNamespace(who=stats, source=lambda d: source, art=lambda d: source, shown=lambda d: {"use": "Action", "lines": immortal.lines(d, source, stats)})
    design = dict(name="Road Sign", picture="A stone turns.", idea="Find danger.", source="tianxia.path.qi.feature.qi_sensing", dao="FATE", factors=["omen_reading"], burdens=["debt_created", "fate_scar"])
    art = own.raised(shop, design, ((), ()))
    scene.actor["body"].update(raised=[art], pools={"Qi": 30})
    told, paid = arts.called(scene.actor, design["name"])
    for text in (paid["text"], told):
        assert "for the Story" not in text and all(own.IMMORTAL[key] in text for key in design["factors"] + design["burdens"])
    with world.saving():
        for _ in range(4):
            arts.spend(scene, paid)
    assert any("Road Sign" in promise["about"] for promise in scene.promises())
    assert [mark["weight"] for mark in scene.actor["data"]["marks"] if mark["from"] == "fate_scar"] == [1]  # a grave one would silence the Foundation


def test_arts_cost_qi_and_are_learned_by_days_of_practice(play, monkeypatch):
    monkeypatch.setattr(gm, "ENOUGH", 99)  # nothing is folded in this story
    card = "Clear the Air\nRequires: CL 5+ (Cultivation Level)\n1/Long Rest\nWhen you breathe in\nYou push the air aside, and nothing that was thrown arrives. It lasts a breath."
    assert arts.gist(arts.short(card, "Clear the Air")) == "When you breathe in. You push the air aside, and nothing that was thrown arrives."
    who, world = disciple(play, aspect="Way of Ash", learned=["ASH_TAL_CINDER_BURST"], abilities=dict.fromkeys(mortal.ABILITIES, 12))
    seen = play.game.view(who["party"], who["player"])["arts"]
    costly, third = next(one for one in seen["known"] if one["cost"]), seen["open"][0]
    assert seen["pools"] == [{"name": "Qi", "left": 2, "most": 2}] and {"Qi Sensing", "Cinder Brand"} <= {one["name"] for one in seen["known"]}
    left = 2
    while left >= costly["cost"]:
        left -= costly["cost"]
        assert play.act(who, "Ash.", "TIME | 1 minute", text=f"I use {costly['name'].lower()} on the post")["arts"]["pools"][0]["left"] == left
        assert f"uses {costly['name']}, which takes {costly['cost']} Qi" in play.asked[-2] and f"{costly['name']} (costs {costly['cost']})" in play.asked[-2]
    assert play.act(who, "Nothing.", "TIME | 1 minute", text=f"I use {costly['name']} on the post")["arts"]["pools"][0]["left"] == left and "too little Qi" in play.asked[-2]
    play.act(who, "Nothing.", "TIME | 1 minute", text=f"I use {third['name']} on the post")
    assert f"has never learned {third['name']}" in play.asked[-2]
    assert (seen := play.act(who, "Morning.", "TIME | 1 minute", kind="sleep"))["arts"]["pools"][0]["left"] == 2 and not seen["you"]["filled"]  # out of the day that ends

    def sits(*answers, before=0, **turn):
        """What is left, the hours of cultivation since the last night, and the hours that this took."""
        with world.saving():
            unthreatened(world, who)
            world.change(who["player"], data=world.thing(who["player"])["data"] | {"spent": {"Qi": before}})
        start, seen = world.now, play.act(who, *answers, "It gathers.", "TIME | 1 minute", **turn)
        return seen["arts"]["pools"][0]["left"], seen["you"]["sat"], (world.now - start) // 60

    assert sits("YES", before=2, text="I meditate for two hours") == (2, 2, 2) and "All of their Qi is back." in play.asked[-2]
    assert sits("YES", before=2, text="I cultivate for three hours") == (0, 5, 3)  # it comes back once between two nights
    assert sits("YES", text="I spend the whole day cultivating")[1:] == (10, 5) and sits(text="I cultivate for an hour")[1:] == (10, 0)  # and a body bears ten hours
    assert sits(before=2, kind="sleep")[:2] == (2, 0)  # sleep brings half, and the meditation of the new day the rest
    assert sits(before=2, kind="cultivate", text="2") == (0, 2, 2)
    assert sits(before=1, kind="sleep")[:2] == (2, 0) and sits(before=2, kind="cultivate", text="2") == (2, 2, 2)
    start = world.now
    with world.saving():
        unthreatened(world, who)
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: low)
    seen = play.act(who, "Nothing comes.", "TIME | 3 weeks", kind="practise", text=third["name"])
    assert seen["arts"]["practice"] == 3 and third["name"] in {one["name"] for one in seen["arts"]["open"]} and (world.now - start) // 1440 == 2
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: high)
    seen = play.act(who, "It comes.", "TIME | 3 weeks", kind="practise", text=f"{third['name']}={third['asks'][0]['id']}")  # it leaves something to whoever learns it
    assert third["name"] in {one["name"] for one in seen["arts"]["known"]} and (world.now - start) // 1440 == 3 and world.bodies.which == "gate"

    # A technique of their own: the first try fails badly, and each one after it takes half as long
    assert seen["own"] is None
    world.bodies.kept[seen["you"]["name"]]["level"] = 5
    with world.saving():
        world.change(who["player"], data=world.thing(who["player"])["data"] | {"merit": 0, "coin": 9000, "marks": []})
    offers = lambda: own.offers(gm.Scene(world, who["party"], who["player"]))
    [group] = offers()  # five of the six jobs come to nothing
    [offer] = group["rows"]
    assert (offer["days"], offer["dc"], offer["price"], offer["unit"], offer["can"]) == (6, 13, 40, "GT", True)
    start, design = world.now, json.dumps(offer["design"] | {"name": "Red Rain", "picture": "Sparks come down like rain."})
    for die, days, coin, made in ((1, 6, 7000, 0), (8, 9, 5000, 0), (20, 12, 0, 1)):  # the last 10 GT go on living as the season turns
        monkeypatch.setattr(mortal.chance, "randint", lambda low, high, die=die: die if (low, high) == (1, 20) else low)
        seen = play.act(who, "Sparks.", "TIME | 3 weeks", kind="forge", text=design)
        assert ((world.now - start) // 1440, seen["you"]["coin"], seen["own"]["made"], len(seen["scars"]["marks"]), seen["own"]["begun"]) == (days, coin, made, 1, ["Red Rain"] * (not made)) and "Sparks come down like rain." in play.asked[-2]
        assert made or [(row["design"]["name"], row["days"]) for row in offers()[0]["rows"]] == [("Red Rain", 3)]  # the very move that would not hold is there to be tried again
    assert play.act(who, "Sparks.", "TIME | 1 minute", text="I use Red Rain on the post")["arts"]["pools"][0]["left"] == 0 and "Their own move" in play.asked[-2]
    with world.saving():  # and it is still theirs a level later
        world.change(who["player"], data=world.thing(who["player"])["data"] | {"attained": {QI: 99999}})
    seen = play.act(who, "It opens.", "TIME | 1 minute\nREST | long", kind="rise", text=f"mat | {Sheets.ARTS[3]}= |  |  |  |  |  |  | ")
    assert seen["you"]["level"] == 6 and "Red Rain" in {one["name"] for one in seen["arts"]["known"]}


def test_a_house_keeps_count_of_what_its_people_do(play, monkeypatch):
    monkeypatch.setattr(gm, "ENOUGH", 999)  # no summary in between
    monkeypatch.setattr(danger, "hunts", lambda *_: None)
    who, world = disciple(play, merit=5)
    mine, told = next(iter(world.bodies.kept.values())), ("Done.", "TIME | 1 minute")
    falls = lambda die: monkeypatch.setattr(mortal.chance, "randint", lambda low, high: die if (low, high) == (1, 20) else low)
    look, data = lambda: play.game.view(who["party"], who["player"]), lambda: world.thing(who["player"])["data"]

    def does(kind, text="", *before, records=told[1]):
        return play.act(who, *before, told[0], records, kind=kind, text=text)["sect"]

    def puts(**now):
        with world.saving():
            world.change(who["player"], data=data() | {"house": data()["house"] | now})

    def runs(title):  # an errand to its end, with every roll at its best
        head = play.act(who, *told, kind="errand", text=title)["standing"]["errand"]["own"]["head"]
        for more in ((), (), ("It is over.",)):
            play.act(who, "Athletics | fair | scratch | nobody | plain | to hold on", told[0], *more, told[1])
        return head

    # Three turns of duty, and a month is paid
    falls(20)
    seen = look()["sect"]
    assert seen["rank"] == "Outer Disciple" and len(seen["turns"]) == 3 and seen["next"]["lacks"] == ["level 3", "8 more services, or level 5"]
    for turn in (turns := seen["turns"]):
        does("chore", turn["title"])
        assert "{" not in play.asked[-2] and turn["about"] in play.asked[-2]
    seen, merit = look()["sect"], 5 + sum(turn["pays"] for turn in turns)
    assert seen["month"]["done"] == 3 and not seen["turns"] and look()["standing"]["merit"] == merit
    today = lambda: world.now // gm.DAY
    puts(month=[today(), 3])
    assert does("rest")["month"]["done"] == 0 and look()["standing"]["merit"] == merit + 10

    # A month without them, and a blow in the dormitory: they are called, and own up
    puts(month=[today(), 1])
    assert not does("rest", records="TIME | 1 minute\nBREACH | the house | none")["called"]
    seen = does("rest", records="TIME | 1 minute\nBREACH | the house | Struck a sleeper in the dormitory.")
    assert seen["called"]["judge"] == "Elder Fan" and seen["faults"] == ["did one of the three services owed in a month", "struck a sleeper in the dormitory"]
    play.act(who, *told)
    assert "Word has come from the" in play.asked[-2] and "Bo dips into their merit" not in play.asked[-2]
    seen = does("hearing", "own")
    assert not seen["called"] and not seen["faults"] and look()["standing"]["merit"] == 0 and "Bo dips into their merit" in play.asked[-2]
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
    play.act(who, *told)  # the word that they were called is still to come
    head, calls = mortal.region("empire")["head"], []
    with monkeypatch.context() as patch:
        patch.setattr(pace, "left", LEFT)
        for _ in range(2):
            scene_is(play, who, 1)
            seen = play.act(who, "That is settled.", "Somebody waits.", told[1])
            calls.append((seen["place"]["name"] == head["at"], head["matter"].format(name=world.thing(who["player"])["name"]) in play.asked[-2]))
    assert calls[0] == (True, True) and not calls[1][1] and world.thing(who["party"])["data"]["behind"]
    with world.saving():  # and it can come with the morning
        world.change(who["player"], data=data() | {"house": {key: kept for key, kept in data()["house"].items() if key != "seen"}})
        world.change(who["party"], place=world.named("Disciples' Terrace", "place")["id"])
    seen = play.act(who, *told, kind="sleep")
    assert (seen["place"]["name"], data()["house"]["seen"]) == (head["at"], True) and head["matter"].format(name=world.thing(who["player"])["name"]) in play.asked[-2]

    # A master: whom they take, what they teach, ask and forbid, and how they leave
    kuang = world.named("Senior Sister Kuang", "person")["id"]
    with world.saving():
        world.learns([who["player"]], kuang)
        world.feels(kuang, who["player"], 2 - world.bond(kuang, who["player"]), "")
        world.change(kuang, place=world.named("Disciples' Terrace", "place")["id"])
    assert next(one for one in look()["sect"]["masters"] if one["id"] == kuang)["free"]
    seen = does("pupil", "Senior Sister Kuang", "FITS")
    assert seen["master"]["name"] == "Senior Sister Kuang" and not seen["masters"] and seen["master"]["forbids"] in play.asked[-2]
    assert [teacher["twice"] for teacher in look()["manuals"]["teachers"] if "Kuang" in teacher["said"]][:1] == [True]
    assert runs(seen["master"]["ask"]["title"]) == "For Senior Sister Kuang" and not look()["sect"]["master"]["ask"] and world.bond(kuang, who["player"]) == 4
    days = look()["sect"]["master"]["days"]
    assert does("petition", "leave")["master"]["days"] >= days + 29  # on leave nothing is owed to a master either
    puts(asked=0)
    with world.saving():
        world.feels(kuang, who["player"], -3, "")
    assert not does("rest", records=f"TIME | 1 minute\nBREACH | Kuang | {seen['master']['forbids']}")["master"]
    play.act(who, *told)
    assert "no longer" in play.asked[-2] and sect.texts("empire")["masters"][0]["leaves"] in play.asked[-2]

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
    play.act(who, *told)
    assert "has settled it without them" in play.asked[-2] and "once of the" in play.asked[-2]


def test_books_and_people_teach_what_nobody_would_find_out_alone(play, monkeypatch):
    monkeypatch.setattr(gm, "ENOUGH", 99)  # nothing is folded in this story
    again = [copy for row in aspect_versions.every().values() for copies in row["version"].get("repeats", {}).values() for copy in copies]
    assert again and all(arts.art(copy)["text"] for copy in again)  # an art that a version lets one learn a second time is the same art
    who, world = disciple(play, "Way of Ash", coin=100000)
    air, (fire, *_) = ([key for key, art in manuals.teachable().items() if (art["of"], art["level"]) == (way, 1)] for way in ("Way of Air", "Way of Fire"))
    view = lambda: play.game.view(who["party"], who["player"])
    knows = lambda key: arts.art(key)["name"] in {one["name"] for one in view()["arts"]["known"]}

    def gets(*what, by=who, copy="Audit Copy", **more):
        with world.saving():
            world.learns([by["player"]], book := treasures.lay(world, treasures.made(manuals.written(*what, copy=copy), **more), by["player"], "empire"))
        return world.thing(book)["name"], lambda: play.game.view(by["party"], by["player"])["manuals"]["books"][book], lambda: world.thing(book)

    def does(kind, what, good, by=who):
        monkeypatch.setattr(mortal.chance, "randint", lambda low, high: high if good else low)
        return play.act(by, "Leaves.", "TIME | 1 minute", kind=kind, text=what)

    # A torn one: whoever looks through it closely finds out, and the rest of it is in some city
    torn, now, thing = gets("art", air[0], "torn")
    does("examine", torn, False)
    assert "cannot tell" in play.asked[-2] and not now()["look"]["ready"] and manuals.UNKNOWN in thing()["about"] and not now()["mend"]
    play.act(who, "Rain.", "TIME | 1 day")
    worth = treasures.price(thing())
    with monkeypatch.context() as there:  # the only city that they know is the one around them
        there.setattr(atlas, "here", lambda scene: atlas.read("empire", "cities")["Heiquan"])
        there.setattr(atlas, "known", lambda scene, every, ways=1: [every[title] | atlas.told(scene, every[title], ways) for title in ("Heiquan",) if title in every])
        does("examine", torn, True)
    city = now()["mend"]["city"]
    assert city in thing()["about"] and city in play.asked[-2] and not now()["mend"]["can"] and treasures.price(thing()) < worth
    with monkeypatch.context() as there:
        there.setattr(atlas, "here", lambda scene: atlas.called(scene.land["house"], city))
        coin, dc = view()["you"]["coin"], int(now()["dc"])
        assert does("mend", torn, True)["you"]["coin"] == coin - 25 * 60 and int(now()["dc"]) == dc - manuals.TORN
    assert does("train", torn, True)["arts"]["practice"] == 2 and knows(air[0]) and now()["shut"] == "You know it already." and arts.does(arts.art(air[0])) in play.asked[-2]

    # A false one leaves something in whoever believes it to the end
    false, now, _ = gets("art", air[1], "false")
    seen = does("train", false, False)
    assert [mark["name"] for mark in seen["scars"]["marks"]] == ["What the Audit Copy Taught"] and not knows(air[1]) and now()["shut"].startswith("Nothing in it")
    other, now, _ = gets("art", air[2], "false")
    assert len(does("train", other, True)["scars"]["marks"]) == 1 and "seen it in time" in play.asked[-2] and not knows(air[2])

    # An art of another Way opens that Way to them, and what describes a version of one is only read
    whole, now, _ = gets("art", air[3], "whole")
    does("train", whole, False)
    met = lambda: world.bodies.ways.of(world.thing(who["player"])["data"]["project"])
    assert met()[air[3]] == {"how": "read", "from": whole} and "tianxia.aspect.air" in met()
    how, now, _ = gets("version", "version.air.breath_bound_scripture", "whole")
    assert (now()["dc"], now()["days"], now()["shut"]) == ("", 2, "") and not [line for line in does("train", how, False)["lines"][-2:] if line["kind"] == "roll"]
    assert met()["version.air.breath_bound_scripture"]["from"] == how and now()["shut"] == "You know what stands in it."

    # A whole Way, and somebody who shares another one with them
    way, now, _ = gets("way", "tianxia.aspect.air", "whole", known=True)
    assert now()["twice"] and [first["key"] for first in now()["firsts"]] == world.bodies.first(None, "")
    does("train", f"{way}={now()['firsts'][1]['key']}", True)
    assert knows("tianxia.talent.air.clear_the_air_flowing_step") and "tianxia.aspect.air" in world.bodies.of(world.thing(who["player"]))["learned"]
    with world.saving():
        hu = world.add("person", "Old Hu", "A cook.", place=world.thing(who["player"])["place"], region="empire", data={"dao": "Way of Ash", "level": 3})
        world.feels(hu, who["player"], 4, "They carried him home.")
    lesson = view()["manuals"]["teachers"][0]["said"]
    assert lesson.endswith("from Old Hu") and "WHO HERE WOULD TEACH" in manuals.page(gm.Scene(world, who["party"], who["player"]))
    assert not does("taught", lesson, True)["manuals"]["teachers"] and knows(next(key for key, art in manuals.teachable().items() if lesson == f"Learn {art['name']} from Old Hu")) and "Old Hu has spent" in play.asked[-2]
    assert gets("art", fire, "whole")[1]()["shut"].startswith("Not before your next level")

    # A scripture takes the place of the last one, and a sect has copied some for its own
    going, now, _ = gets("method", "METHOD-003", "whole")
    old = view()["arts"]["method"]["name"]
    assert does("train", going, False)["arts"]["method"]["name"] == old and now()["shut"].startswith("Not before") and world.thing(who["player"])["data"]["worn"] == 1
    with world.saving():
        world.set("clock", world.thing(who["player"])["data"]["turns"])  # a week until another try, and a fresh shelf
    assert does("train", going, True)["arts"]["method"]["name"] == dao.methods()["METHOD-003"]["name"] != old and now()["shut"] == "It is the one that carries you now."
    assert len([ware for ware in view()["standing"]["shelf"] if ware["name"].startswith("Fair Copy of ")]) >= 3  # now and then a version of a Way as well

    # What describes a version of a Way is of no use without the leaves that say how it goes
    halved, now, thing = gets("version", "version.water.salt_bitter_scripture", "torn")
    does("train", halved, False)
    assert now()["shut"].startswith("The leaves that say how it goes") and now()["mend"]["city"] == thing()["data"]["leaves"] in play.asked[-2] and "version.water.salt_bitter_scripture" not in met()

    # Somebody whom the sect has sent away wakes by a book, alone
    alone = play.born()
    with world.saving():
        world.change(alone["player"], data={**world.thing(alone["player"])["data"], "trial": "refused"})
    false, now, _ = gets("method", "METHOD-003", "false", by=alone)
    [mark] = does("train", false, False, by=alone)["scars"]["marks"]
    assert [len(does("treat", mark["name"], True, by=alone)["scars"]["marks"]) for _ in range(2)] == [1, 0]  # and it leaves a mortal as it leaves anybody
    waking, now, _ = gets("method", "METHOD-003", "whole", by=alone, copy="Lock Keeper's Book")
    woke = manuals.WOKE[True].format(name=world.thing(alone["player"])["name"])
    assert now()["wakes"] and woke not in str(play.asked) and does("train", waking, True, by=alone)["you"]["trial"] == "weighing" and woke in play.asked[-2]
    seen = play.ways(alone)
    assert all((row["paths"], [one["id"] for one in row["scriptures"]["Qi Cultivation"]]) == (["Qi Cultivation"], ["METHOD-003"]) for row in seen["offer"]["ways"])
    seen = play.act(alone, "Heat.", "TIME | 1 hour", kind="vow", text=vow(seen, seen["offer"]["ways"][0]["name"], "Qi Cultivation", "option_a"))
    assert (seen["you"]["trial"], seen["you"]["level"]) == ("sectless", 1) and f"has done it alone, by a book, the {waking}" in play.asked[-2] and "book" not in world.thing(alone["player"])["data"]


def test_a_teacher_takes_up_the_work_at_the_next_class(play, monkeypatch):
    key = "jambudvipa/coats"
    who, world = disciple(play, land=key)
    name = play.game.view(who["party"], who["player"])["sect"]["afternoon"]
    teacher = world.named(name, "person")["id"]
    first, second, *_ = courses.read(key)[name]["lessons"]
    seen = play.act(who, "The benches fill.", "TIME | 1 hour", text="I go to the afternoon class.")
    assert not seen["sect"]["afternoon"] and seen["arts"]["lesson"] == first["gives"]
    work, = seen["journal"]["work"]
    assert work == {"name": name, "about": first["set"], "done": False}
    seen = play.act(who, "Sleight of Hand", "I finish it.", "TIME | 1 hour", kind="homework", text=work["about"])
    assert seen["journal"]["work"][0]["done"]
    with world.saving():
        world.set("clock", (world.now // gm.DAY + len(courses.read(key))) * gm.DAY + 10 * gm.HOUR)
    before = world.bond(teacher, who["player"])
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: high)
    seen = play.act(who, "The work is passed round.", "TIME | 1 hour", kind="course", text=name)
    card = next(row for row in seen["sect"]["courses"] if row["name"] == name)
    assert card["manner"] and not card["holds"] and card["lessons"] == [{"title": row["title"], "gives": row["gives"]} for row in (first, second)]
    assert seen["arts"]["lesson"] == second["gives"] and seen["journal"]["work"] == [{"name": name, "about": second["set"], "done": False}]
    assert world.bond(teacher, who["player"]) == before + 1 and seen["standing"]["merit"] == 1
    assert world.remembers(teacher, known_to=who["player"])


def test_a_lesson_in_the_morning_and_an_art_heard_of_over_tea(play, monkeypatch):
    who, world = disciple(play, "Way of Ash", merit=100)
    scene = gm.Scene(world, who["party"], who["player"])
    lessons, mornings = set(), []
    with world.saving():
        for day in range(40):
            world.set("clock", day * gm.DAY + 8 * gm.HOUR)
            lessons.add(tales.page(scene))
            if (key := journal._talk(scene)) and manuals.teachable()[key]["of"] != "Way of Ash":
                mornings.append((world.now, key))
        morning, key = mornings[0]
        world.set("clock", morning)
    name, lesson = arts.art(key)["name"], tales.page(scene)
    assert len(lessons) == 40 and lesson.startswith("Today's lesson for the beginners")
    seen = play.act(who, "Tea is served.", "TIME | 2 hours")
    assert lesson in play.asked[-2] and name in play.asked[-2] and not seen["journal"]["closed"]
    seen = play.act(who, f'"I saw him use {name} once," says the porter.', "TIME | 1 minute", text="I listen.")
    heard, = seen["journal"]["closed"]
    note = f"In {seen['you']['name']}'s journal: {name}"
    assert lesson in play.asked[-2] and note in [line["text"] for line in seen["lines"]]
    assert heard["from"].startswith("Only heard of:") and heard["said"] == f"Look for a manual on {name}"
    seen = play.act(who, f'"That was {name}," he says, and shows you the scar.', "TIME | 1 minute", text="I ask what it did to him.")
    assert heard["about"] in play.asked[-2] and [line["text"] for line in seen["lines"]].count(note) == 1
    seen = play.act(who, "The ink is wet.", "TIME | 1 minute", kind="seek", text=heard["said"])
    copy = next(book["name"] for book in seen["library"]["floors"][0]["books"] if book["name"].endswith(name))
    seen = play.act(who, "You pay.", "TIME | 1 minute", kind="library", text=f"copy | {copy}")
    assert seen["standing"]["merit"] == 40
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: high)
    seen = play.act(who, "At last it comes.", "TIME | 1 minute", kind="train", text=copy)
    assert world.now > morning + gm.DAY and name in [art["name"] for art in seen["arts"]["known"]]
    with world.saving():
        world.change(who["party"], place=world.add("place", "The Halfway Inn", region="empire"))
    assert "Today's lesson for the beginners" not in gm.Scene(world, who["party"], who["player"]).page(None)


def test_what_the_others_do_in_a_fight_goes_into_the_journal_and_seldom_opens(play, monkeypatch):
    monkeypatch.setattr(gm, "ENOUGH", 99)  # nothing is folded in this story
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    who, world = disciple(play, "Way of Ash", coin=100000, merit=100)
    fire, water = ([key for key, art in manuals.teachable().items() if (art["of"], art["level"]) == (way, 1)] for way in ("Way of Fire", "Way of Water"))
    way, version = "tianxia.aspect.water", "version.water.mercy_rain_scripture"
    book = lambda: play.game.view(who["party"], who["player"])["journal"]

    def fights(name, *keys):
        world.bodies.brings = {"arts": list(keys), "versions": Sheets.VERSIONS[2:]}
        world.bodies.goes = {"won": 1, "story": f"ROUND 1\n{name}:\n  " + "\n  ".join(arts.art(key)["name"] for key in keys)}
        play.act(who, "He swings.", f"TIME | 1 minute\nPERSON | {name} | a tall disciple, twenty-two | | here\nFIGHT | {name} | you | bout")
        return play.act(who, "He is down.", "TIME | 1 minute", kind="fight", text="")["journal"]

    def does(kind, what, good):
        monkeypatch.setattr(mortal.chance, "randint", lambda low, high: high if good else low)
        return play.act(who, "An hour.", "TIME | 1 minute", kind=kind, text=what)["journal"]

    seen = fights("Kuang Ren", fire[0], water[0])
    assert len(seen["fight"]) == 3 == len(seen["closed"]) and not seen["open"] and {one["dc"] for one in seen["fight"]} == {journal.SIGHT + 1}
    seen = does("ponder", seen["fight"][0]["said"], False)
    assert not seen["fight"] and not seen["open"] and "too fast" in play.asked[-2]  # one try for each fight, and it stays in the journal
    said = next(one["said"] for one in fights("Ma Dou", water[0])["fight"] if one["name"] == arts.art(water[0])["name"])
    world.bodies.ways.strike(world.thing(who["player"])["name"], water[0])  # struck out on the sheet, and still before their eyes
    seen = does("ponder", said, True)
    assert {key for key, row in world.bodies.ways.of(world.thing(who["player"])["name"]).items() if row["how"] == "seen"} == {water[0], way}  # and with the art its Way
    alone = next(one for one in seen["open"] if one["name"] == "The Way of Water")
    seen = does("learn", f"{alone['said']}={alone['firsts'][0]['key']}", True)
    assert "Way of Water" in [one["name"] for one in seen["ways"]] and next(one for one in seen["open"])["shut"].startswith("It belongs to a Way of yours")

    # A failed enquiry in town leaves the journal closed and costs no coin.
    asked = lambda key: next(one for one in book()["closed"] if one["name"].startswith(manuals.subject(manuals.kind_of(key), key)["name"]))
    with monkeypatch.context() as there:
        there.setattr(atlas, "here", lambda scene: atlas.read("empire", "cities")["Heiquan"])
        does("seek", asked(version)["said"], False)
        assert "said" not in asked(version)
    assert not manuals.books(gm.Scene(world, who["party"], who["player"])) and world.thing(who["player"])["data"]["coin"] == 100000
    play.act(who, "Somebody speaks of the Way of Thunder and of the Way of Lightning.", "TIME | 1 minute", text="I listen.")
    assert [one["from"] for one in book()["closed"] if one["name"] == "The Way of Lightning"] == [f"Only heard of: {world.thing(world.thing(who['player'])['place'])['name']}"]
    play.act(who, kind="note", text="The bald one leans left.")
    assert [note["text"] for note in book()["notes"]] == ["The bald one leans left."] and not play.act(who, kind="note", text="The bald one leans left.")["journal"]["notes"]


def test_a_disciple_follows_a_title_to_another_house(play, monkeypatch):
    monkeypatch.setattr(gm, "ENOUGH", 99)  # keep the whole library visit in the same passage history
    monkeypatch.setattr(gm, "ENOUGH", 99)
    who, world = disciple(play, "Way of Ash", coin=50000)
    scene = gm.Scene(world, who["party"], who["player"])
    assert set(manuals.teachable()) <= {spec["id"] for land in mortal.LANDS for lib in libraries.every(land).values() for floor in range(1, len(lib["floors"]) + 1) for spec in libraries.shelf(world, lib, floor)}
    lib, key = next((lib, spec["id"]) for lib in libraries.every("empire").values() if lib["house"] and lib["house"] != "empire"
                    for spec in libraries.shelf(world, lib, 1) if spec["teaches"] == "art" and manuals.teachable()[spec["id"]]["level"] == 1
                    and manuals.teachable()[spec["id"]]["of"] != "Way of Ash" and libraries.find(scene, spec["id"])["title"] == lib["title"])
    # Whoever asks around hears of texts that there are, and the journal keeps where they stand.
    does, told = manuals.teachable()[key], lambda art, there: play.act(who, f"\"{art},\" they say, \"in {there}.\"", "TIME | 1 minute", text=f"I ask in which book {arts.art(key)['about']} is taught.")["journal"]
    seen = told(does["name"], lib["title"])
    assert f"- {does['name']}, of the {does['of']}: " in play.asked[-2] and f"It stands in {lib['title']}, {lib['town']}." in play.asked[-2]
    assert next(one["note"] for one in seen["closed"] if one["name"] == does["name"]).startswith(f"{does['name']} — {lib['title']}, in {lib['town']}")
    assert len(told("The Stroke Nobody Wrote Down", lib["title"])["closed"]) == len(seen["closed"])
    world.change(who["player"], data={k: v for k, v in world.thing(who["player"])["data"].items() if k != "texts"})
    view = play.game.view(who["party"], who["player"])
    seen = play.act(who, "The keeper points.", "TIME | 1 minute", kind="seek", text=view["journal"]["closed"][0]["said"])
    assert any(seen["journal"]["closed"][0]["note"] in card["heard"] for card in seen["cities"] if card["title"] == lib["town"])
    seen = play.act(who, "You arrive.", "TIME | 1 minute", kind="travel", text=lib["town"])
    assert lib["title"] in seen["library"]["places"]
    act = lambda text: play.act(who, "The book.", "TIME | 1 minute", kind="library", text=text)
    assert "books" not in act("visit | " + lib["title"])["library"]["floors"][0]
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: high)
    keeper = lib["keeper"].partition(" | ")[0]
    first = play.act(who, "The book.", "TIME | 1 minute", text=f"Win {keeper}'s leave to read: I tell them where the teacher went wrong.")["library"]["floors"][0]
    name = next(item["name"] for item in first["books"] if item["name"].endswith(arts.art(key)["name"]))
    assert act("read | " + name)["journal"]["open"][0]["name"] == arts.art(key)["name"]
    order, = act("reserve | " + name)["money"]["orders"]
    assert order["name"] == name and order["due"] * 5 == order["price"] * 4
    seen = play.act(who, "A copy.", "TIME | 1 minute", kind="instalment", text=str(order["id"]))
    assert world.thing(order["id"])["holder"] == who["player"] and not seen["money"]["orders"]
    start = world.now
    seen = act("train | " + name)
    assert world.now >= start + 2 * gm.DAY and arts.art(key)["name"] in [row["name"] for row in seen["arts"]["known"]]


def test_four_pieces_of_a_jade_tablet_teach_an_inheritance(play, monkeypatch):
    monkeypatch.setattr(gm, "ENOUGH", 99)
    who, world = disciple(play, "Way of Ash")
    title = "The West Wind"
    work = dict(land="empire", way="Way of Air", grade=1, founder="A sailor.", broken="Lost at sea.", voice="Breathe.", whole="The tide turns.",
                parts=[(kind, "A corner of jade.") for kind in ("library", "person", "clan", "auction")])
    monkeypatch.setattr(masterworks, "every", lambda: {title: work})
    monkeypatch.setattr(masterworks, "drawn", masterworks.drawn.__wrapped__)
    pieces = masterworks.drawn(world.reign)
    assert len({row["land"] for row in pieces.values()}) == 4
    with world.saving():
        for row in pieces.values():
            item = treasures.made(row["spec"], known=True)
            world.learns([who["player"]], treasures.lay(world, item, who["player"], "empire"))
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: 2 if high == 100 else high)
    for index, part in enumerate((3, 1, 4, 2), 1):
        body = world.bodies.kept[world.thing(who["player"])["name"]]
        body["level"] = 5 if index < 4 else 6
        spec = pieces[title, part]["spec"]
        seen = play.act(who, "The founder speaks.", "TIME | 1 minute", kind="train", text=manuals.name(spec))
        assert len(seen["journal"]["tablets"][0]["learned"]) == index
        assert world.thing(who["player"])["data"].get("attained", {}).get(QI, 0) == (0, 10, 10, 30)[index - 1]
    assert any(key in dao.versions() for key in arts.met(gm.Scene(world, who["party"], who["player"]).actor))


def test_blows_are_fought_by_the_game_and_what_they_leave_is_settled(play, monkeypatch):
    monkeypatch.setattr(gm, "ENOUGH", 99)  # nothing is folded in this story
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    who, world = disciple(play, coin=500)
    sheets, blows = play.game.world.bodies, ("Kuang Ren swings at you.", "TIME | 1 minute\nPERSON | Kuang Ren | a tall disciple, twenty-two | | here\nFIGHT | Kuang Ren | you | blood\nLIGHT | pitch dark")
    my, yard = world.thing(who["player"])["name"], "Disciples' Terrace"
    seen = play.act(who, *blows)
    assert "FIGHT | who" in play.asked[-1] and (seen["fight"]["sides"][0], seen["fight"]["mine"], seen["fight"]["match"]) == ("Kuang Ren, level 2", 1, None)
    seen = play.act(who, kind="fight", text="board")  # the player fights it themselves, and nothing is told before it is over
    assert sheets.fights == [(["Kuang Ren"], [my], yard, by_hand) for by_hand in (False, True)] and (seen["fight"]["match"], sheets.how["light"]) == ("MATCH-2", "pitch dark")
    day, night = (ground.now(world.named(yard, "place"), mortal.region("empire"), hour * 60)["plan"] for hour in (12, 23))  # the place keeps its ground
    assert (day["place"], day["time"], day["lights"], night["place"], night["time"], night["lights"]) == ("meadow", "day", "few", "meadow", "night", "many")
    ren, pill = world.named("Kuang Ren", "person"), {"kind": "consumable", "item_name": "Nine-Breath Recovery Pill"}
    with world.saving():
        mine, more, his = (treasures.lay(world, treasures.made(pill, uses), holder, "empire") for uses, holder in ((1, who["player"]), (3, who["player"]), (2, ren["id"])))
        for one in (mine, more, his):
            world.learns([who["player"]], one)
    sheets.goes = {"won": 1, my: {"hp": 3, "left": {"Qi": 1}, "dice": 0, "pieces": {"nine_breath_recovery_pill": 2}}, "Kuang Ren": {"pieces": {"nine_breath_recovery_pill": 1}}, "story": "ROUND 1\nKuang Ren:\n  Iron Palm.\n  Nine-Breath Recovery Pill."}
    before = gathered(seen)
    seen = play.act(who, "He falls. The pill burns away before you can take another.", "TIME | 1 minute", kind="fight", text="")
    me = world.thing(who["player"])["data"]
    assert [world.thing(one)["data"]["uses"] for one in (mine, more, his)] == [0, 2, 1] and "Nine-Breath Recovery Pill: " in play.asked[-2]  # both used what they carried, and the game master is told what it does
    assert (world.thing(more)["holder"], world.thing(his)["holder"]) == (who["player"], ren["id"])  # what is left stays where it was
    assert "Iron Palm." in play.asked[-2] and "is for" in play.asked[-2] and not seen["fight"] and len(sheets.fights) == 2
    assert (me["hurt"], me["spent"]["Qi"], me["dice"]) == (sheets.of(world.thing(who["player"]))["hp"] - 3, 1, 1) and world.bond(ren["id"], who["player"]) == -2
    seen = play.act(who, "He limps away.", "TIME | 1 minute", text="I let him go.")
    assert world.bond(ren["id"], who["player"]) == 1 and gathered(seen) == before + (50 + 25) * 2
    assert [(one["what"], one["die"]) for one in seen["sits"]["mulls"]] == [(f"beat Kuang Ren at {yard}", "1d6")]  # he stood a level above
    assert not play.act(who, *blows)["fight"]  # nobody who was beaten today comes back for more
    seen = play.act(who, "Lu Shan goes for him instead.", "TIME | 1 minute\nPERSON | Lu Shan | an outer disciple, twenty | | here\nFIGHT | Lu Shan | Kuang Ren | blood")
    assert seen["fight"]["names"][1] == "Kuang Ren" and world.thing(who["party"])["data"]["fight"]["hurt"] == {str(ren["id"]): 1}  # somebody else can still have him today, as hurt as he is

    def later():
        with world.saving():
            world.set("clock", world.now + 2 * 1440)

    robs = 3
    monkeypatch.setattr(mind, "does", lambda *_: robs)
    later()
    sheets.goes = {"won": 1}
    seen = play.act(who, "Three of them have Kuang Ren and Lu Shan against the wall.", "TIME | 1 minute\nPERSON | Lu Shan | an outer disciple, twenty | | here\nFIGHT | three outer disciples | Kuang Ren and Lu Shan | blood")
    assert seen["fight"]["mine"] is None and seen["fight"]["joins"] and seen["fight"]["names"][1] == "Kuang Ren and Lu Shan"
    three = seen["fight"]["sides"][0].split(", ")[::2]
    assert all(world.named(name, "person")["data"].get("crowd") for name in three) and "crowd" not in world.named("Kuang Ren", "person")["data"]
    seen = play.act(who, "YES", "The three go down.", "TIME | 1 minute", text="I stand back and watch.")  # it has been fought while the story was read
    assert sheets.fights[-1] == (three, ["Kuang Ren", "Lu Shan"], yard, False) and not seen["fight"] and seen["you"]["hp"] == 3
    assert "while" in play.asked[-2] and "takes no part in it" in play.asked[-2] and all(world.named(name, "person")["data"]["fought"] for name in three)
    later()
    sheets.goes = {"won": 1, my: {"hp": 0}, "Kuang Ren": {"hp": 0}}  # a warhorse has finished it alone
    with monkeypatch.context() as luck:
        luck.setattr(mortal.chance, "randint", lambda low, high: high)
        seen = play.act(who, "Lu Shan smiles at him.", "TIME | 1 minute\nFIGHT | Lu Shan | Kuang Ren | ambush")
        assert "Kuang Ren has noticed nothing" in seen["fight"]["sprung"]
        luck.setattr(mortal.chance, "randint", lambda low, high: low)
        assert "Kuang Ren noticed it in time" in danger.fight.sprung([world.named("Lu Shan", "person")], [ren], [])["sprung"]
    seen = play.act(who, kind="fight", text="1")  # the player steps in, beside Kuang Ren
    assert seen["fight"]["mine"] == 1
    seen = play.act(who, "She is down.", "TIME | 1 minute", kind="fight", text="")
    assert sheets.fights[-1] == (["Lu Shan"], [my, "Kuang Ren"], yard, False) and sheets.how["caught"] == [ren["id"]] and "It is an ambush" in play.asked[-2] and world.thing(who["party"])["data"]["mercy"] == [world.named("Lu Shan", "person")["id"]]
    assert f"{my} had gone down as well. What fought at their side" in play.asked[-2] and seen["you"]["hp"] == 1
    play.act(who, "She lets go of it.", "TIME | 1 minute", text="I take the sword out of her hand.")
    later()
    seen = play.act(who, "BLOWS", "Answer: The man with the torn sleeve | Lu Shan | blood", "YES", "The two circle each other.", "TIME | 1 minute", text="A man with a torn sleeve goes at Lu Shan and I look on.")  # the player's own words have two others fight
    torn = seen["fight"]["names"][0]
    assert seen["fight"]["mine"] is None and seen["fight"]["names"][1] == "Lu Shan" and "sleeve" not in torn and f"{torn}: " in play.asked[-2]  # who has no name gets one, and the game master hears it
    play.act(who, "Lu Shan falls.", "TIME | 1 minute", kind="fight", text="")
    play.act(who, "The lane is quiet.", "TIME | 1 minute", text="I wait.")
    assert "can hardly stand" in play.asked[-2]  # whoever was beaten in earnest is not up and about at once
    later()
    with world.saving():
        world.change(ren["id"], place=world.named("Merit Hall", "place")["id"])
    with monkeypatch.context() as now:
        now.setattr(danger, "asked", lambda *_, **__: pytest.fail("A roll stood in for the fight"))
        play.act(who, "BLOWS", "Answer: me | Kuang Ren | blood", "He sees you coming.", "TIME | 1 minute", text="I look for Kuang Ren in the hall and stab him.")
    with world.saving():
        world.change(ren["id"], place=None)
    play.act(who, "A boy looks on. Kuang Ren leans on the gate.", "TIME | 1 minute\nPERSON | Tan Yuzhong | seventeen, thin | | here", "YES")  # nobody wrote down that he came
    seen = play.act(who, "BLOWS", "Answer: me | Tan Yuzhong | bout", "Tan Yuzhong ducks in his new grey robe.", "TIME | 1 minute", "new disciple", text="I hit Tan Yuzhong.")
    assert not seen["fight"] and mind.level(world.named("Tan Yuzhong")) == 1  # a mortal is left to the dice, until a sect takes him in
    seen = play.act(who, "BLOWS", "Answer: me | Kuang Ren | blood", "Kuang Ren turns.", "TIME | 1 minute\nGO | The dark stair", text="I go at Kuang Ren.")  # the player strikes first
    assert world.thing(ren["id"])["place"] == world.named("The dark stair", "place")["id"]
    assert "It comes to blows between" in play.asked[-2] and "FIGHT | who" not in play.asked[-1] and "LIGHT | none" in play.asked[-1] and seen["fight"]["sides"][1] == "Kuang Ren, level 2"
    sheets.goes, robs = {"won": 1, "Kuang Ren": {"hp": 0}}, 2
    seen = play.act(who, "Dark.", "TIME | 1 minute", kind="fight", text="")
    assert sheets.fights[-1] == ([my], ["Kuang Ren"], yard, False) and "Kuang Ren had gone down as well" in play.asked[-2] and "is gone with it" in play.asked[-2]
    me = world.thing(who["player"])["data"]
    assert me["coin"] == 0 and me["dying"] == {"good": 0, "bad": 0}

    friend, _ = disciple(play, party=who["party"])  # two players: whoever steps in is in it like the one who began, whatever comes of it
    both, name = (who, friend), world.thing(friend["player"])["name"]
    with world.saving():
        world.change(who["player"], data={key: value for key, value in world.thing(who["player"])["data"].items() if key not in ("hurt", "dying")})
    for won in (1, 0):
        later()
        play.act(who, "She is back.", "TIME | 1 minute\nFIGHT | Lu Shan | you | blood")
        assert any("Lu Shan is helpless" in each for each in play.asked[-4:]) == (not won)  # whom the friend has beaten lies there for both of them
        with pytest.raises(ValueError, match="comes first"):
            play.act(friend, text="I look at the sky.")
        seen = play.game.view(friend["party"], friend["player"])
        assert (seen["fight"]["mine"], seen["fight"]["friend"]) == (None, 1) and seen["fight"]["joins"]
        sheets.goes, before = {"won": won, my: {"hp": 4 * won}, name: {"hp": 3 * won}}, [gathered(play.game.view(one["party"], one["player"])) for one in both]
        seen = play.act(friend, kind="fight", text="1")
        assert (seen["fight"]["mine"], seen["fight"]["beside"]) == (1, my)
        play.act(friend, "It is over.", "TIME | 1 minute", kind="fight", text="")
        assert sheets.fights[-1] == (["Lu Shan"], [name, my], world.thing(world.thing(who["party"])["place"])["name"], False)
        left = [play.game.view(one["party"], one["player"]) for one in both]
        assert [one["you"]["hp"] for one in left] == [4 * won, 3 * won] and ["dying" in one["you"] for one in left] == [not won] * 2
        assert [gathered(now) > had for now, had in zip(left, before)] == [bool(won)] * 2


def test_whoever_stands_by_may_come_in_and_whoever_hates_their_own_side_turns(play, monkeypatch):
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    who, world = disciple(play)
    sheets, my, names = play.game.world.bodies, world.thing(who["player"])["name"], ("Kuang Ren", "Lu Shan", "Tan Bo")
    play.act(who, "Three of them wait by the gate.", "TIME | 1 minute" + "".join(f"\nPERSON | {name} | a tall disciple, twenty-two | | here" for name in names), text="I walk on.")
    ren, lu, tan = (world.named(name, "person")["id"] for name in names)
    with world.saving():
        world.feels(lu, ren, -4, "he sold her brother")
        world.feels(tan, who["player"], 4, "they carried him home")
        world.feels(tan, ren, -5, "he burned the boat")
    sheets.goes = {"won": 1, "Lu Shan": {"on": 1}, "Tan Bo": {"on": 1}}
    seen = play.act(who, "Two of them draw.", "TIME | 1 minute\nFIGHT | Kuang Ren, Lu Shan | you | blood", text="I walk on.")
    play.act(who, "He goes down.", "TIME | 1 minute", kind="fight", text="")
    assert seen["fight"]["aside"].startswith("Tan Bo") and sheets.how["aside"][0] == tan and sheets.how["turns"] == {str(lu): [1, ren], str(tan): [1, who["player"]]}
    assert play.asked[-2].count("Lu Shan began on the side of Kuang Ren and then turned on them (he sold her brother). Tan Bo only stood by at first, and then came into it to help " + my) == 2  # in the notes, and again in what the passage has to tell
    assert world.thing(who["party"])["data"]["mercy"] == [ren]  # it is settled as they stood at the end


def test_whoever_would_use_force_has_their_way_or_strikes_and_hate_comes_back(play, monkeypatch):
    for of, name, value in ((gm, "ENOUGH", 99), (pace, "left", LEFT), (danger, "HUNTS", 0), (danger, "AVENGES", 1), (pace, "days", SimpleNamespace(**vars(days) | {"people": lambda *_: []})), (mind, "does", lambda *_: 0), (mind, "toward", lambda *_: 0),  # strangers come, and all of them take what they want
                            (table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))):
        monkeypatch.setattr(of, name, value)
    strong, luck = lambda level: monkeypatch.setattr(danger, "FORCED", ((level,), (1,))), lambda good: monkeypatch.setattr(mortal.chance, "randint", lambda low, high: high if good else low)
    who, world = play.born(), play.game.world
    threat = lambda: world.thing(who["party"])["data"].get("threat")

    def settled(*told, **does):
        """The matter is over, and others come until one of them would use force."""
        seen, first = None, len(play.asked)
        while not (seen and threat()):
            scene_is(play, who, 1)
            seen, told = play.act(who, *told, "It is settled.", "Somebody comes.", "TIME | 1 minute", **does), ()
        assert "Nobody strikes yet" in play.asked[-2]
        return seen, next(one for one in play.asked[first:] if "Write the passage now" in one)

    with world.saving():
        world.change(who["player"], data=world.thing(who["player"])["data"] | {"trial": "refused"})
    strong(0)
    settled()
    first = threat()["who"]
    seen, told = settled("NO", text="I give them what they want.")
    assert "At stake" not in told and threat()["who"] != first
    luck(False)
    before, foe = seen["you"]["hp"], world.thing(threat()["who"])["name"]
    seen = play.act(who, "They are faster.", "TIME | 1 minute", kind="sleep", text="")  # whatever else they do with a button turns away from it
    assert f"I turn away from {foe}" in play.asked[-2] and f"{foe} goes for" in play.asked[-2] and seen["you"]["hp"] == before - 1 and not threat()  # a mortal's fists, and it is over with them
    seen = play.act(who, f"Athletics | fair | bout | {foe} | plain | to stay on their feet", "You are down.", "TIME | 1 minute", text="I ask them for one bout.")
    assert f"{foe} puts " in play.asked[-2] and "the bout is over" in play.asked[-2] and (seen["you"]["hp"], seen["you"]["state"]) == (1, "")  # nobody dies of losing a bout
    settled()
    luck(True)
    foe, before = world.thing(threat()["who"])["name"], world.now
    play.act(who, "You wake.", "TIME | 1 minute", kind="sleep", text="")
    assert f"{foe} does not get hold of" in (now := play.asked[-2].rpartition("NOW\n")[2]) and "slept" in now and world.now >= before + 6 * gm.HOUR  # and whoever gets away does what they wanted
    settled()
    foe, told = world.thing(threat()["who"])["name"], settled("Athletics | fair | wound | nobody | plain | the far end of the lane", text="I run.")[1]
    assert f"{foe} does not get hold of" in told.rpartition("(Athletics ")[2] and "damage" not in told.rpartition("(Athletics ")[2]

    who, _ = disciple(play, trial="sectless")
    me = who["player"]
    strong(1)
    settled()
    luck(False)
    foe = world.thing(threat()["who"])
    scene_is(play, who, 1)
    seen = play.act(who, "Their hand comes up.", "TIME | 1 minute", text="I refuse.")
    now = play.asked[-2].rpartition("NOW\n")[2]
    assert "Stop before the first blow lands" in now and seen["fight"]["sides"][0] == f"{foe['name']}, level 1" and seen["fight"]["mine"] == 1
    assert play.act(who, "They laugh.", "TIME | 1 minute", text="I look at the sky.")["fight"]["sides"] == seen["fight"]["sides"]  # nobody gets away by talking on
    luck(True)
    scene_is(play, who, 1)
    assert not play.act(who, "You are over the wall.", "Rain.", "TIME | 1 minute", text="I climb the wall.")["fight"]
    with world.saving():
        world.feels(foe["id"], me, danger.fight.HATE, "got away from them")
        world.change(foe["id"], data=world.thing(foe["id"])["data"] | {"fought": 0})
        unthreatened(world, who)
    monkeypatch.setattr(danger, "HUNTS", 1)
    luck(False)
    settled()
    assert f"{foe['name']}, a cultivator at " in play.asked[-2] and "got away from them" in play.asked[-2] and "they have brought somebody" in play.asked[-2] and threat()["who"] == foe["id"]
    more = world.thing(threat()["with"][0])["name"]
    seen = play.act(who, "BLOWS", f"Answer: me | {foe['name']} | blood", "You are faster.", "TIME | 1 minute", text=f"I hit {foe['name']}.")
    assert seen["fight"]["sides"][1] == f"{foe['name']}, level 1, {more}, level 2" and not threat()  # whoever came along is in it too
    play.act(who, "They are down.", "TIME | 1 minute", kind="fight", text="")
    scene_is(play, who, 2)
    play.act(who, "It is done.", f"TIME | 1 minute\nGONE | {foe['name']} | killed by you", text="I kill them.")
    kin = world.rows("SELECT person FROM bond JOIN thing ON id=person WHERE toward=? AND score<=? AND state=''", me, danger.fight.SWORN)
    assert len(kin) == 1 and foe["name"] in (kin := world.thing(kin[0]["person"]))["about"] and kin["data"]["level"] == 2  # nobody had heard of them
    with world.saving():
        world.change(kin["id"], data=kin["data"] | {"level": 6})
    settled()
    seen = play.act(who, "They need one movement.", "TIME | 1 minute", text="I beg.")
    assert "a whole realm above" in play.asked[-2] and f"{kin['name']} does not stop" in play.asked[-2] and seen["you"]["state"] == "dead"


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
    play.act(who, "Old Ru draws.", "TIME | 1 minute\nFIGHT | you | Old Ru | blood")
    assert all(piece["name"].rsplit(" +", 1)[0] in play.asked[-2] for piece in (blade, armour))
    seen = play.act(who, "He falls.", "TIME | 1 minute", kind="fight", text="")
    assert seen["search"] == [{"name": "Old Ru", "id": elder}]
    sword, coat = blade["name"], armour["name"]
    seen = play.act(who, "You take his weapon.", f"TIME | 1 minute\nITEM | {sword} | | you", "now in your hand | YOU", text="I take his weapon.")
    assert sword in world.bodies.borne[scene.actor["name"]] and world.bodies.borne["Old Ru"] == [coat]
    seen = play.act(who, "The coat comes off.", "TIME | 1 minute", kind="search", text=str(elder))
    assert not seen["search"] and not world.bodies.borne["Old Ru"]
    assert all(world.bond(key, who["player"]) <= fight.HATE for key in (elder, head["id"], friend))
    assert len(world.thing(who["player"])["data"]["house"]["faults"]) == 1
    before = seen["standing"]["merit"]
    seen = play.act(who, "The clerk pays.", "TIME | 1 minute", kind="sell", text=coat)
    assert seen["standing"]["merit"] > before and world.thing(who["player"])["data"]["recognised"]["owner"] == "Old Ru"
    assert sword in world.bodies.borne[scene.actor["name"]] and coat not in world.bodies.borne[scene.actor["name"]]


def test_a_treasure_is_found_used_up_bought_and_left_by_the_dead(play, monkeypatch):
    monkeypatch.setattr(gm, "ENOUGH", 99)  # nothing is folded in this story
    who, world = disciple(play, merit=210, hurt=5)
    pill = {"name": "Nine-Breath Recovery Pill", "about": "It closes wounds.", "data": {"treasure": {"kind": "consumable", "item_name": "Nine-Breath Recovery Pill"}, "uses": 2}}
    has = lambda seen: [one["label"] for one in seen["you"]["items"] if "treasure" in one][1:]  # the first came with them from home
    with world.saving():
        treasures.lay(world, pill, world.thing(who["player"])["place"], "empire")
    seen = play.act(who, "A mat.", "TIME | 1 minute")
    assert "Hidden here" in play.asked[-2] and pill["name"] not in str(seen | {"standing": seen["standing"] | {"shelf": []}})  # another of the same kind is for sale
    seen = play.act(who, "THE PLACE", "Under the third mat lies a Nine-Breath Recovery Pill.", "TIME | 1 minute", "now in your hand | YOU", text="I look under the mats.")
    assert "searches and finds it" in play.asked[-3] and has(seen) == ["Nine-Breath Recovery Pill (2 left)"]
    swallow = lambda: play.act(who, "Nine-Breath Recovery Pill", "It is bitter.", "TIME | 1 minute\nHEAL | you | the pill\nGONE | recovery pill | swallowed", text="I swallow one of the pills.")
    with world.saving():
        for name, left in (("Firebolt Talisman", 2), (pill["name"], 1)):  # the pill is one of another lot
            world.learns([who["player"]], treasures.lay(world, treasures.made({"kind": "consumable", "item_name": name}, left), who["player"], "empire"))
    seen = play.act(who, "Nine-Breath Recovery Pill", "The pill burns away. Old Hu tucks the talisman into his belt.", "TIME | 1 minute\nHEAL | you | the pill\nGONE | recovery pill | swallowed\nPERSON | Old Hu | a porter, sixty | | here\nITEM | Firebolt Talisman | | Old Hu",
                    "now in his belt | Hu", text="I swallow one of the pills and give Old Hu the talisman.")
    assert has(seen) == ["Nine-Breath Recovery Pill (2 left)"] and f"It gives {seen['you']['name']} back" in play.asked[-2] and seen["you"]["hurt"] <= 1  # the game counts both, and once
    assert len(has(swallow())) == 1
    friend = world.thing(play.born("She looks up.", "TIME | 1 minute", party=who["party"])["player"])
    with world.saving():
        world.change(friend["id"], data={**friend["data"], "hurt": 9, "dying": {"good": 0, "bad": 2}})
        world.learns([who["player"]], treasures.lay(world, treasures.made({"kind": "consumable", "item_name": "Minor Qi-Returning Pill"}, 1), who["player"], "empire"))
    assert len(has(play.act(who, f"{pill['name']} | {friend['name']}", "She swallows.", "TIME | 1 minute", text="I put the last pill on her tongue."))) == 1
    assert not has(play.act(who, "Minor Qi-Returning Pill | Old Hu", "He swallows.", "TIME | 1 minute", text="I give Old Hu the other pill."))  # he has no Qi that the game counts
    assert "dying" not in world.thing(friend["id"])["data"]  # it works on whoever gets it
    wonder, blade, curio, far = seen["standing"]["shelf"][2:6]
    seen = play.act(who, "It is cold, for nine merit.", "TIME | 1 minute", text=f"I pay for the {blade['name']}.")
    assert blade["cost"] == {"text": "200 merit", "can": True} and curio["cost"]["text"] == "2 merit" and far["cost"] == {"text": "2000 merit", "can": False} and seen["standing"]["merit"] == 10
    assert world.bodies.borne[seen["you"]["name"]][1:] == has(seen) == [blade["name"]] and blade["name"] not in str(seen["standing"]["shelf"])
    looks = "TIME | 1 minute\nPERSON | Old Hu | a porter, sixty | | here\nITEM | " + blade["name"] + " | | Old Hu"
    assert has(play.act(who, "He turns it over and gives it back.", looks, "now back in your hand | YOU", text="I show Old Hu the blade.")) == [blade["name"]]  # a record alone moves no treasure
    play.act(who, "He has it.", looks, OSError("now"), text="I give Old Hu the blade.")
    seen = play.act(who, "now in his belt | Hu", "He bows.", "TIME | 1 minute")  # who has it is asked again, and what is given away is off the sheet
    assert world.bodies.borne[seen["you"]["name"]][1:] == has(seen) == []
    assert has(play.act(who, "Nobody saw.", f"TIME | 1 minute\nITEM | {wonder['name']} | from the shelf | you", text="I slip it up my sleeve.")) == [wonder["name"]]
    seen = play.act(who, "He drops.", "TIME | 1 minute\nGONE | Old Hu | killed by a falling beam")
    assert next(one["at"] for one in seen["known"] if one["name"] == blade["name"]) == seen["place"]["name"]
    monkeypatch.setattr(treasures, "OWNED", {False: 1})
    lying = lambda: [item["name"] for item in world.things("kind='item' AND holder=? ORDER BY id", seen["place"]["id"])]
    for _ in range(2):  # it is asked only once what somebody had in their boots
        play.act(who, "Old Hu", "In the left one.", "TIME | 1 minute", text="I pull off his boots.")
        assert "searches Old Hu and finds it" in play.asked[-2] and len(lying()) == 3 and lying()[-1] in play.asked[-2]
    with world.saving():
        treasures.lay(world, pill, seen["place"]["id"], "empire")  # nobody has told them what it is called
    monkeypatch.setattr(pace, "left", LEFT)
    scene_is(play, who, 1)
    seen = play.act(who, f"The {blade['name']} comes free, and so does the pill.", "It rains.", f"TIME | 1 minute\nITEM | {blade['name']} | from under him | you\nITEM | {pill['name']} | from under him | you", "now in your hand | YOU", "now in your hand | YOU", text="I pull it from under him.")
    assert set(has(seen)) == {wonder["name"], blade["name"], f"{pill['name']} (2 left)"} and "◇" in next(line["text"] for line in reversed(seen["lines"]) if line["kind"] == "gm")  # the story has gone on from there before it was written down


def test_a_blind_stone_is_cut_or_sold_and_what_is_in_it_stays_in_the_world(play, monkeypatch):
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    monkeypatch.setattr(gm, "ENOUGH", 99)  # nothing is folded in this story
    monkeypatch.setattr(mind, "does", lambda *_: 0)  # everybody takes what they want
    who, world = play.born(), play.game.world
    has, scene = lambda: world.thing(who["player"])["data"], lambda: gm.Scene(world, who["party"], who["player"])

    def buys(inside):
        """The next day on which such a stone is on the blocks, and the first cut in it."""
        with world.saving():
            unthreatened(world, who)
            world.change(who["player"], data={**has(), "coin": 5000})
            world.set("clock", world.now // 1440 * 1440 + 1440 + 9 * 60)
            while not (there := [one for one in stones.bench(scene()) if one["inside"] == inside]):
                world.set("clock", world.now + 1440)
        seen = play.act(who, "A cut.", "TIME | 1 minute", text=f"I buy {there[0]['name']}.")
        assert seen["you"]["coin"] == 5000 - there[0]["price"] and there[0]["name"] == seen["stones"]["under"]["name"] and there[0]["name"] not in str(stones.bench(scene()))
        assert seen["stones"]["under"]["window"] in play.asked[-2] and "neither do you" in play.asked[-2]
        return there[0], seen["stones"]["under"]

    assert play.game.view(who["party"], who["player"])["stones"] == {"at": "The Stone Yard"}
    with world.saving():
        world.set("stones", [world.now // 1440, [one["name"] for one in stones.bench(scene())[1:]]])
        assert "nearly bare" in stones.comes(scene(), [])  # late in the day nobody else has bought a stone
        world.set("stones", [0, []])
    seen = play.act(who, "Awnings.", "TIME | 1 minute", text="Go to The Stone Yard.")
    assert "Somebody else's stone is just under the saw" in play.asked[-2] and seen["place"]["name"] == "The Stone Yard" and len(seen["stones"]["bench"]) == 5  # theirs is gone
    dearest = seen["stones"]["bench"][-1]["name"]
    assert dearest in str(play.act(who, "They laugh.", "TIME | 1 minute", text=f"I buy {dearest}.")["stones"]["bench"]) and "gives nobody anything on trust" in play.asked[-2]

    stone, under = buys("thing")
    assert under["name"] in str(play.act(who, "Dust.", "TIME | 1 minute", text="I look at the stone.")["stones"]["under"]) and "is still choosing" in play.asked[-2]  # it waits
    had = {item["name"] for item in scene().items(who["player"])}
    seen = play.act(who, "It opens.", "TIME | 1 minute\nCOIN | you | +9 GT | the crystal", text="Cut on.")
    what = next(item for item in seen["you"]["items"] if item["name"] not in had)
    assert treasures.told([world.named(what["name"], "item")]) in play.asked[-2] and seen["you"]["coin"] == 5000 - stone["price"] and "under" not in seen["stones"]
    play.act(who, "A shadow.", "TIME | 1 minute", text="I wait.")
    assert f"{under['by']}, who wanted the" in play.asked[-2]

    stone, under = buys("thing")
    seen = play.act(who, "It opens.", "TIME | 1 minute", kind="deal", text="")  # whoever has bought it has what was in it
    found = world.one("SELECT * FROM thing WHERE kind='item' ORDER BY id DESC")
    assert world.thing(found["holder"])["name"] == under["by"] and found["name"] in play.asked[-2] and mortal.coins(seen["you"]["coin"] - 5000 + stone["price"]) == under["offer"]

    buys("light")
    seen = play.act(who, "It opens.", "TIME | 1 minute", kind="cut", text="")
    assert "for the crystal in" in str(seen["lines"][-1:]) + str(seen["lines"]) and "weighs it" in play.asked[-2]
    monkeypatch.setattr(pace, "left", LEFT)
    buys("alive")
    seen = play.act(who, "It opens.", "TIME | 1 minute", kind="cut", text="")
    assert "What was in it is alive" in play.asked[-2] and world.thing(who["party"])["data"]["scene"] == 3 and world.thing(who["party"])["data"]["behind"]


def comes(play, who, what):
    """The morning of the next such day."""
    world = play.game.world
    day = next(day for day in range(world.now // 1440 + 1, 999) if days.great(day * 1440) == what)
    with world.saving():
        world.set("clock", day * 1440 + 9 * 60)
    return play.act(who, "Rain.", "TIME | 1 minute")["great"]


def test_great_days_are_fought_and_bid_for_and_go_on_without_the_player(play, monkeypatch):
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    monkeypatch.setattr(gm, "ENOUGH", 999)  # nothing is folded in this story
    monkeypatch.setattr(mind, "does", lambda *_: 0)  # everybody takes what they want
    who, world = disciple(play, merit=240)
    sheets, has = world.bodies, lambda seen: [one["name"] for one in seen["you"]["items"] if "treasure" in one][1:]
    carries = lambda seen: [one["name"] for one in seen["you"]["items"]]  # a sale has more than treasures

    held = comes(play, who, "bouts")
    assert held["open"] and held["name"] in play.asked[-2] and held["prize"]["name"] in play.asked[-2]
    my = world.thing(who["player"])["name"]
    sheets.goes = {"won": 0, my: {"hp": 1}}
    seen = play.act(who, "A rope.", "TIME | 1 hour", text=f"Fight in {held['name']}")
    assert seen["place"]["name"] == held["at"] and seen["fight"]["bout"] and world.now % 1440 // 60 == 12
    field = world.thing(who["party"])["data"]["ring"]["field"]
    assert [world.thing(one)["data"]["level"] for one in field[1:8]] == [1, 1, 2, 2, 3, 3, 4] and len(field) == mortal.region("empire")["standing"]["disciple"]["bouts"]["field"] == 64  # nobody has been chosen to suit a beginner
    assert "and twenty-eight more bouts" in play.asked[-2] and sum(world.thing(one)["place"] == seen["place"]["id"] for one in field) == 8
    assert play.act(who, "They nod.", "TIME | 1 minute", text="I greet them.")["fight"] == seen["fight"]  # whoever is next waits
    for left in range(5, -1, -1):
        seen = play.act(who, "Down, for nine merit.", "TIME | 1 minute", kind="fight", text="")
        assert not left or f"{seen['fight']['names'][1]} goes on against {my}, and this is how it went" in play.asked[-2]
        assert bool(seen["fight"]) == bool(left) and seen["you"]["hp"] == (seen["you"]["max_hp"] if left else 1)
    assert len([one for one in sheets.fights if one[0] == [my]]) == 6 and len(sheets.fights) == 63  # the others fought it out among themselves
    assert seen["standing"]["merit"] == 240 + sum(standing.PAY.values())
    assert has(seen) == [(prize := held["prize"]["name"])] and seen["great"]["what"] == "opening"

    comes(play, who, "opening")
    board = play.game.view(who["party"], who["player"])["standing"]["board"]
    assert len(board) == 4 and board[0]["place"] in book.errands("empire", "openings")[board[0]["title"]]["place"]
    seen = play.act(who, "The way there.", "TIME | 1 hour", kind="errand", text=board[0]["title"])
    play.act(who, "It comes out.", "TIME | 1 hour")
    play.act(who, "It comes to a head.", "TIME | 1 hour")
    assert "In the middle of it something comes to light" in play.asked[-2] and "has come for it as well" in play.asked[-2]
    rival, home = world.thing(who["player"])["data"]["errand"]["rival"]
    assert world.thing(rival)["place"] == seen["place"]["id"] != home
    play.act(who, "You turn back.", "The way home.", "TIME | 1 hour\nLEFT | went home")
    assert world.thing(rival)["place"] == home

    friend, _ = disciple(play, party=who["party"], merit=900)
    held = comes(play, who, "sale")
    monkeypatch.setattr(great, "WANTED", (.5, .5))
    seen = play.act(who, "A counter.", "TIME | 1 hour", kind="sale", text="")
    first, merit = seen["great"], seen["standing"]["merit"]
    beside = play.act(friend, "He nods.", "TIME | 1 minute", text="I lean over and look.")["great"]
    assert beside["lot"] == first["lot"] and first["lot"]["name"] in play.asked[-2] and "is done in this passage" not in play.asked[-2]  # a sale is there for everybody who came
    play.act(friend, "They look at each other.", "HOLD | I nod.", "TIME | 1 minute", text="I ask her who she is.")
    assert f"Stop before {my} has answered" in play.asked[-3]  # and what they say to each other is theirs there too
    seen = play.act(who, kind="bid", text=str(merit))
    assert (seen["great"]["waits"], seen["great"]["most"], play.game.view(friend["party"], friend["player"])["great"]["named"]) == ([world.thing(friend["player"])["name"]], merit, [my])  # two who want it name their most, and the hammer waits for both
    seen = play.act(who, "Sold for nine merit.", "TIME | 1 minute", kind="bid", text=str(merit))  # or they do not wait
    assert first["lot"]["name"].partition(" (")[0] in carries(seen) and first["asked"] < merit - seen["standing"]["merit"] < merit and seen["great"]["number"] == 2
    second = seen["great"]["lot"]["name"].partition(" (")[0]
    play.act(who, kind="bid", text="0")
    seen = play.act(friend, "Gone.", "TIME | 1 minute", kind="bid", text="0")  # whoever wanted it more has it
    seen = play.game.view(who["party"], who["player"])
    assert second not in carries(seen) and world.thing(world.named(second, "item")["holder"])["kind"] == "person"
    third = seen["great"]["lot"]["name"].partition(" (")[0]
    play.act(who, kind="bid", text=str(most := seen["standing"]["merit"]))
    had = play.game.view(friend["party"], friend["player"])["standing"]["merit"]
    beside = play.act(friend, "Sold to the friend.", "TIME | 1 minute", kind="bid", text=str(had))
    assert third in carries(beside) and had - beside["standing"]["merit"] >= min(most, had) and f"{my} went along up to {most} and had to let it go" in play.asked[-2]  # it costs them what the other one would have paid
    with world.saving():
        world.change(friend["player"], state="dead")
    assert play.act(who, "He clears his throat.", "TIME | 1 minute", text="I wait for the next.")["great"]["number"] == 4  # and for the living it goes on
    with world.saving():
        world.change(friend["player"], state="gone")
    seen = play.act(who, "Stairs.", "TIME | 1 minute\nGO | Disciples' Terrace")
    assert not seen["great"].get("lot") and "goes on without" not in str(seen["great"])
    play.act(who, "A shadow.", "TIME | 1 minute")
    assert "and went away without it, has followed" in play.asked[-2]
    won, merit = world.named(prize, "item"), seen["standing"]["merit"]
    play.act(who, "The hall.", "TIME | 1 minute\nGO | Merit Hall")
    seen = play.act(who, "Weighed: nine merit.", "TIME | 1 minute", text=f"Sell {won['name']}")  # said in words
    assert won["name"] not in has(seen) and seen["standing"]["merit"] == merit + treasures.price(won) // 2 // 100

    before = world.one("SELECT max(id) m FROM event")["m"]
    monkeypatch.setattr(days, "GROWS", 1)
    with world.saving():
        world.set("clock", world.now + 2 * days.SEASON * 1440)
    play.act(who, "Rain.", "TIME | 1 minute")
    news = " ".join(row["text"] for row in world.rows("SELECT text FROM event WHERE id>?", before))
    assert all(words in news for words in ("won The Threshing", "from where it had opened for a day", "has come through to the ")) and any(f" at {hall}" in news for hall in sales.read("empire")[0])
    assert any(end in news for one in war.wars("empire") for end in one["ends"])

    with world.saving():
        world.change(who["player"], data=world.thing(who["player"])["data"] | {"trial": "sectless", "coin": 10**6}, place=world.named("The Green Lamp", "place")["id"])
        world.change(who["party"], place=world.named("The Green Lamp", "place")["id"])
    held = comes(play, who, "bouts")
    sheets.goes = {"won": None, my: {"hp": 1}}  # nobody falls, and whoever has more left goes on
    play.act(who, "A ladder.", "TIME | 1 minute", kind="bouts", text="")
    with world.saving():
        world.change(friend["player"], state="")
    beside, merit = play.act(friend, f"{my} loses | 5", "He writes it down.", "TIME | 1 minute", text=f"I bet five that {my} loses."), world.thing(friend["player"])["data"]["merit"]
    assert beside["fight"]["waits"] and beside["fight"]["laid"] == [1, 5] and f"has 5 merit on {beside['fight']['names'][1]} now" in play.asked[-2]  # a friend looks on, and it waits for whoever is in the ring
    for left in (2, 1, 0):  # beaten in the first round, they see the others go on
        seen = play.act(who, "Down.", "TIME | 1 minute", kind="fight", text="")
        assert not left or seen["fight"]["mine"] is None and not seen["fight"]["joins"] and "has more left in them goes on" in "".join(play.asked) and "is out of" in "".join(play.asked)
    assert world.thing(friend["player"])["data"]["merit"] - merit == round(5 * (beside["fight"]["bet"]["pays"][1] - 1)) > 0
    with world.saving():
        world.change(friend["player"], state="gone")
    champion = world.thing(world.named(held["prize"]["name"], "item")["holder"])["name"]
    assert world.now % 1440 < 12 * 60 and champion != my and champion in play.asked[-2]  # it went on past midnight
    curio, coin = seen["standing"]["shelf"][-2], seen["you"]["coin"]  # the old curio, or the weapon if somebody in this world has that curio already
    seen = play.act(who, "It is odd.", "TIME | 1 minute", kind="buy", text=curio["name"])  # paid for in silver or copper, to the coin
    assert curio["name"] in has(seen) and curio["cost"]["text"] == mortal.coins(coin - seen["you"]["coin"]) != "0 CC"
    play.act(who, "Morning.", "TIME | 8 hours")
    assert [row["text"].split(" won")[0] for row in world.rows("SELECT text FROM event WHERE text LIKE '% won Low Water, %' AND at>?", world.now - 3 * 1440)] == [champion]
    held = comes(play, who, "bouts")
    sheets.goes = {"won": 0}
    play.act(who, "A ladder.", "TIME | 1 minute", kind="bouts", text="")
    for _ in range(2):
        seen = play.act(who, "Down.", "TIME | 1 minute", kind="fight", text="")
    play.act(who, "Stairs.", "TIME | 1 minute\nGO | The Green Lamp", text="I go before the last bout.")
    assert world.thing(world.named(held["prize"]["name"], "item")["holder"])["name"] == seen["fight"]["names"][1]  # who has won it that way
    comes(play, who, "bouts")
    sheets.goes = {"won": 1}
    seen = play.act(who, "A ladder.", "TIME | 1 minute", kind="bouts", text="Watch")
    assert seen["fight"]["mine"] is None and seen["you"]["name"] not in str(seen["fight"])
    with world.saving():
        world.change(friend["player"], state="")
    (names, pays), merit = (seen["fight"]["names"], seen["fight"]["bet"]["pays"]), world.thing(friend["player"])["data"]["merit"]
    beside = play.act(friend, f"{names[0]} loses | 5", "He writes it down.", "TIME | 1 minute", text=f"I bet five that {names[0]} loses.")["fight"]
    coin = play.act(who, "Down.", "TIME | 1 minute", kind="fight", text="bet 1 30")["you"]["coin"]
    assert beside["laid"] == [1, 5] and world.thing(friend["player"])["data"]["merit"] - merit == round(5 * (pays[1] - 1)) and f"{my}: +" in str(play.game.view(who["party"], who["player"])["lines"][-3:])  # both are paid, each their own
    with world.saving():
        world.change(friend["player"], state="gone")
    seen = play.game.view(who["party"], who["player"])
    names, pays = seen["fight"]["names"], seen["fight"]["bet"]["pays"]
    seen = play.act(who, f"{names[0]} loses | 5", "Down.", "TIME | 1 minute", text=f"I bet five that {names[0]} loses.")
    assert seen["you"]["coin"] - coin == round(500 * (pays[1] - 1)) > 0 and f"had 5 GT on {names[1]}, and is paid" in play.asked[-2]
    assert coin + round(500 * (pays[1] - 1)) - play.act(who, "Down.", "TIME | 1 minute", kind="fight", text="bet 0 30")["you"]["coin"] == 3000
    with world.saving():
        world.change(who["player"], data=world.thing(who["player"])["data"] | {"coin": 5})
    seen = play.act(who, "They laugh.", "TIME | 1 minute", text=f"I bet twenty on {names[0]}.")  # nothing to lay, so there is no bet to ask about
    assert seen["lines"][-1]["text"] == "They laugh." and seen["you"]["coin"] == 5
    comes(play, who, "bouts")
    play.act(who, "A ladder.", "TIME | 1 minute", kind="bouts", text="Watch")
    play.act(who, "Down.", "TIME | 1 minute", kind="fight", text="")
    assert not play.act(who, "The street.", "TIME | 1 minute\nGO | Kiln Street | wet | Baizha")["fight"]  # and it goes on without them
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
        return play.act(who, "BLOWS", f"Answer: me | {name} | {kind}", "A step.", "TIME | 1 minute", text=f"I hit {name}.")

    assert goes_at("bout")["fight"]["names"] == [my, name] and look(friend)["fight"]["mine"] == 1
    had = attained(who)
    play.act(who, kind="fight", text="board")
    play.act(who, kind="fight", text="")  # they let the game play for them, and their friend goes on by hand
    assert [(look(one)["fight"]["given"], look(one)["fight"]["hands"]) for one in (who, friend)] == [(True, name), (False, "")]
    play.act(who, "Down.", "TIME | 1 minute", kind="fight", text="")  # and for the friend as well, who has left
    assert look(friend)["you"]["hp"] == 1 and not look(friend)["you"]["beaten"] and attained(who) > had
    goes_at("blood")
    had = attained(who)
    play.act(who, "Down.", "TIME | 1 minute", kind="fight", text="")
    assert look(friend)["you"]["beaten"] and "dying" not in look(friend)["you"] and f"{name} is down, bleeding and helpless, and alive. What becomes of them is for {my} to decide" in play.asked[-2]
    assert attained(who) == had  # nobody learns more than once a day from beating the same friend
    with pytest.raises(ValueError, match="all that you can do is speak"):
        play.act(friend, kind="errand", text="")
    play.act(friend, "A word.", "TIME | 1 minute", text="I ask why.")
    assert look(friend)["you"]["beaten"] and "for whoever still stands to decide" in play.asked[-2]
    play.act(who, "The blade goes back.", "TIME | 1 minute", text="I let them live.")
    assert (look(friend)["you"]["hp"], look(friend)["you"]["beaten"], look(friend)["you"]["state"]) == (1, False, "")

    held = comes(play, who, "bouts")
    seen = play.act(who, "A rope.", "TIME | 1 hour", kind="bouts", text="")
    assert look(friend)["great"]["enters"] and not seen["great"]["enters"]
    play.act(friend, "A second name.", "TIME | 1 minute", kind="bouts", text="")
    field, great_day = world.thing(who["party"])["data"]["ring"]["field"], look(friend)["great"]
    assert (field.index(who["player"]), field.index(friend["player"]), len(set(field))) == (0, 32, 64) and great_day["meets"] == [{"name": my, "round": 6}] and not great_day["enters"]
    played = []
    while (seen := look(who))["great"].get("number"):
        turn = friend if seen["fight"]["waits"] else who
        played.append((seen["great"]["number"], *seen["fight"]["names"]))
        play.act(turn, "Down.", "TIME | 1 minute", kind="fight", text="")
    assert [(round_, each) for round_, each, _ in played] == [*((round_, each) for round_ in range(1, 6) for each in (my, name)), (6, my)] and played[-1] == (6, my, name)
    assert held["prize"]["name"] in [one["name"] for one in look(who)["you"]["items"]]

    comes(play, who, "war")
    play.act(who, "A dike.", "TIME | 1 minute", kind="war", text="")
    had, seen = [look(one)["standing"]["merit"] for one in (who, friend)], look(friend)["fight"]
    assert (seen["mine"], seen["waits"], seen["joins"], look(who)["fight"]["joins"]) == (None, my, [0], [])
    play.act(friend, kind="fight", text="0")
    assert name in look(who)["fight"]["beside"] and (look(friend)["fight"]["mine"], look(friend)["fight"]["joins"]) == (0, []) and look(friend)["great"]["number"] == 1
    for _ in range(3):
        assert name in look(who)["fight"]["names"][0]
        play.act(who, "Blood.", "TIME | 1 minute", kind="fight", text="")
    assert [look(one)["standing"]["merit"] - was for one, was in zip((who, friend), had)] == [45, 45] and f"45 merit written down for {name}" in play.asked[-2]  # whoever has stood there is paid for it

    comes(play, who, "war")
    play.act(who, "A dike.", "TIME | 1 minute", kind="war", text="")
    play.act(friend, kind="fight", text="0")
    play.act(friend, "The road home.", "TIME | 1 minute", kind="part", text="")
    assert name not in str(look(who)["fight"]["names"]) and not world.thing(friend["player"])["data"].get("war")  # and whoever walks off has left the line
    apart = world.thing(friend["player"])["data"]["party"]
    play._run(["The lane.", "TIME | 1 minute"], lambda: play.game.play(apart, friend["player"], f"I ask the porter where {my} is."))
    assert world.thing(friend["player"])["data"]["party"] == apart and f"{my} (" in play.asked[-2]
    with world.saving():
        world.set("clock", world.now + 1440)  # their day goes by, and the war waits for whoever is in the middle of it
    assert play.game.view(apart, friend["player"])["elsewhere"][0]["doing"] == look(who)["great"]["name"]
    play._run(["YES", "Back again.", "TIME | 1 minute"], lambda: play.game.play(apart, friend["player"], f"I run back to {my}."))
    assert world.thing(friend["player"])["data"]["party"] == who["party"] and all(text in play.asked[-2] for text in (f"({name} has come over from ", "are about to go at each other there", f"I run back to {my}."))
    assert look(who)["great"]["number"] == 1 and name in look(friend)["lines"][-3]["text"] + look(friend)["lines"][-4]["text"]

    play.act(who, "The barn.", "TIME | 13 hours")
    assert "has gone on without" in look(who)["lines"][-1]["text"] and not look(who)["fight"]  # their own time goes by for them in the middle of it, and it goes on without them
    comes(play, who, "opening")  # a new day, on which they fight again
    goes_at("blood")
    play.act(who, "Down.", "TIME | 1 minute", kind="fight", text="")
    play.act(who, "The blade comes down.", f"TIME | 1 minute\nGONE | {name} | killed by {my}", text="I kill them.")
    assert (look(friend)["you"]["state"], world.thing(friend["player"])["state"], look(who)["fight"]) == ("dead", "dead", None)


def test_a_signboard_is_fought_for_in_two_bouts_and_taken_or_handed_back(play, monkeypatch):
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    monkeypatch.setattr(gm, "ENOUGH", 99)  # nothing is folded in this story
    monkeypatch.setattr(mind, "does", lambda *_: 1)  # and nobody comes after a signboard
    assert all(len(halls.every(land)) == 10 * (land == "yamato") and all(one["dao"] in dao.aspects() for one in halls.every(land).values()) for land in mortal.LANDS)
    who, world = disciple(play)
    play.act(who, "Grey water.", "TIME | 1 hour", "What was before.", kind="cross", text=mortal.region("empire")["crossings"]["yamato"]["title"])
    charts(world, who, "yamato")
    my, home, day = world.thing(who["player"])["name"], mortal.region("yamato")["standing"]["sectless"]["at"], lambda: world.now // 1440
    hall = lambda seen, title: next(one for one in seen["halls"] if one["title"] == title)
    fights = lambda said: (play.act(who, said, "TIME | 2 days", kind="fight", text=""), play.asked[-2])

    for name in ("The Hall", "The Third Cup"):  # a passage has taken them there by its own word: neither is a school yet, and the map still opens
        assert not hall(play.act(who, "A door.", f"TIME | 1 minute\nGO | {name} | a low room"), "The Hall of Wet Feet")["shut"]
    world.bodies.goes["won"] = 1  # a bout is fought as soon as it is certain, long before the player looks at it
    far = hall(play.game.view(who["party"], who["player"]), "The Third Cup")["walk"]
    start, seen = day(), play.act(who, "Vats.", "TIME | 1 hour", text="I walk to The Third Cup and ask for the board")
    master = world.named("Brewer Denzo", "person")
    pupil = world.named(seen["fight"]["names"][1], "person")
    assert seen["place"]["name"] == "The Third Cup" and day() == start + far and pupil["place"] == master["place"] == seen["place"]["id"] and hall(seen, "The Third Cup")["now"] == 1
    assert (master["data"]["level"], pupil["data"]["level"], master["data"]["dao"]) == (2, 1, "Way of the Drunken Master") and "a whole realm above" in hall(seen, "The Widows' School")["shut"]
    assert play.act(who, "They bow.", "TIME | 1 minute", text="I bow and look around.")["fight"] == seen["fight"] and "Nobody strikes in this passage" in play.asked[-2]
    seen, told = fights("Down, and home.")
    assert not seen["fight"] and seen["place"]["name"] == home and day() == start + 2 * far and "cuts a short bar into it" in told and "short bar" in str(world.notes(who["player"], "fact", 9))
    assert "come a level further" in hall(seen, "The Third Cup")["shut"] and seen["you"]["hp"] == seen["you"]["max_hp"]

    world.bodies.goes["won"] = 0
    play.act(who, "Mud.", "TIME | 1 hour", kind="hall", text="The Hall of Wet Feet")
    seen, told = fights("The pupil is down.")
    assert seen["fight"]["names"][1] == "Shallow Jinpachi" and hall(seen, "The Hall of Wet Feet")["now"] == 2 and "The water has come up by a hand" in told
    seen, told = fights("The master is down.")
    assert not seen["fight"] and hall(seen, "The Hall of Wet Feet")["now"] == 3 and seen["place"]["name"] == "The Hall of Wet Feet" and "holds it out to" in told
    seen = play.act(who, "Barnacles.", "TIME | 1 hour", text="Take the signboard? I do.")
    assert seen["place"]["name"] == home and "The signboard of The Hall of Wet Feet" in {one["name"] for one in seen["you"]["items"]} and hall(seen, "The Hall of Wet Feet")["shut"] == "You have its signboard."
    assert world.bond(world.named("Shallow Jinpachi")["id"], who["player"]) < 0
    play.act(who, "Rain.", "TIME | 1 minute")
    assert "having carried off the signboard of The Hall of Wet Feet" in play.asked[-2]

    play.act(who, "Sawdust.", "TIME | 1 hour", kind="hall", text="The Carpenter's Floor")
    fights("Through a wall."), fights("Through another.")
    seen = play.act(who, "Two knuckles.", "TIME | 1 hour", text="Hand the signboard back? I do.")
    lesson = halls.every("yamato")["The Carpenter's Floor"]["lesson"]
    assert seen["place"]["name"] == home and lesson in play.asked[-2] and seen["arts"]["lesson"] == lesson and "owe you" in hall(seen, "The Carpenter's Floor")["shut"]
    assert world.thing(world.named("The signboard of The Carpenter's Floor", "item")["holder"])["name"] == halls.every("yamato")["The Carpenter's Floor"]["master"]
    start, _ = day(), monkeypatch.setattr(mortal.chance, "randint", lambda low, high: high)
    seen = play.act(who, "It comes.", "TIME | 3 weeks", kind="practise", text=seen["arts"]["open"][0]["name"])
    assert day() == start + 1 and lesson in play.asked[-2] and not seen["arts"]["lesson"]

    seen = play.act(who, "Embers.", "TIME | 1 hour", kind="hall", text="The Charcoal Yard")
    seen = play.act(who, "The day goes by.", "TIME | 1 day", text="I sit down by the kilns and do nothing.")
    assert not seen["fight"] and seen["place"]["name"] == home and "gone on without" in str(seen["lines"][-3:]) and not hall(seen, "The Charcoal Yard")["shut"]


def test_a_cave_is_taken_in_one_bout_and_others_come_for_it(play, monkeypatch):
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    monkeypatch.setattr(gm, "ENOUGH", 99)  # nothing is folded in this story
    monkeypatch.setattr(caves, "COMES", 1)
    assert all(len(caves.every(house)) == (4 if "/" in house else 12 if house == "ladder" else 6) and all(one["dao"] in dao.every() for one in caves.every(house).values()) for house in every_house())
    who, world = disciple(play, land="ladder", attained={QI: 100})
    cave = lambda seen, title: next(one for one in seen["caves"]["rooms"] if one["title"] == title)
    fights = lambda: (play.act(who, "It is over.", "TIME | 2 days", kind="fight", text=""), play.asked[-2])
    sleeps = lambda: (play.act(who, "Morning.", "TIME | 1 minute", kind="sleep", text=""), play.asked[-2])

    world.bodies.goes["won"] = 1  # a bout is fought as soon as it is certain, long before the player looks at it
    seen = play.act(who, "Soup.", "TIME | 1 hour", text="I stick my spade before The Low Cough.")
    assert "a whole realm above" in cave(seen, "Under the Anvil")["shut"] and "The Low Cough (Bao Two-Blankets, " in play.asked[-2]
    assert seen["place"]["name"] == "The Low Cough" and seen["fight"]["names"][1] == "Bao Two-Blankets" and seen["fight"]["bout"]
    seen, told = fights()
    assert not seen["fight"] and "stays with Bao Two-Blankets" in told and "Nobody may ask for it" in cave(seen, "The Low Cough")["shut"] and "before the door of" not in sleeps()[1]
    world.bodies.goes["won"] = 0
    play.act(who, "Mice.", "TIME | 1 hour", kind="cave", text="Kettle Hole")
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
    seen = play.act(who, "The day goes by.", "TIME | 1 day", text="I go down to the kitchen and stay there.")
    assert not seen["fight"] and cave(seen, "Kettle Hole")["holder"] == comer and f"Kettle Hole belongs to {comer} now" in str(seen["lines"][-3:]) and "good room of their own" not in str(play.game.view(who["party"], who["player"])["you"])

    friend, _ = disciple(play, land="ladder", party=who["party"])  # of those who are together only one at a time has a bout before them
    waits, theirs, said = lambda: play.game.view(who["party"], who["player"])["fight"], lambda: play.game.view(friend["party"], friend["player"]), lambda seen: str(seen["lines"][-9:])
    world.bodies.goes["won"] = 1
    keeper = cave(play.act(who, "A spade.", "TIME | 1 hour", kind="cave", text="The Low Cough"), "The Low Cough")["holder"]  # two seasons later it may be another one
    assert {cave(theirs(), title)["shut"] for title in ("The Cold Cupboard", "The Window")} == {great.FIRST}
    play.act(friend, "They look on.", "TIME | 1 minute", text="I stick my spade before The Cold Cupboard.")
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
    seen = play.act(friend, "Morning.", "TIME | 1 minute", kind="sleep", text="")
    assert seen["place"]["name"] == "The Window" and "before the door of" not in play.asked[-2] and not seen["fight"] and f"{keeper} keeps The Low Cough" in said(seen)
    seen = play.act(friend, "Morning again.", "TIME | 1 minute", kind="sleep", text="")
    assert seen["fight"]["bout"] and "before the door of" in play.asked[-2] and cave(play.act(who, "Mist.", "TIME | 1 minute"), "The Cold Cupboard")["shut"] == great.FIRST
    play.act(friend, "The kitchen.", "TIME | 1 minute", kind="part")  # whoever goes their own way walks off from it
    friend["party"] = world.thing(friend["player"])["data"]["party"]
    assert friend["party"] != who["party"] and not waits() and f"The Window belongs to {seen['fight']['names'][1]} now" in said(play.game.view(who["party"], who["player"]))
    assert not play.act(friend, "The stair.", "TIME | 1 day")["fight"] and not play.act(who, "Mist.", "TIME | 1 day")["fight"]


def test_a_house_of_its_own_has_duties_bouts_rooms_and_enemies_of_its_own(play, monkeypatch):
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    monkeypatch.setattr(gm, "ENOUGH", 99)  # nothing is folded in this story
    who, world = disciple(play, land="empire/bells", merit=60)
    land, seen = mortal.region("empire/bells"), play.game.view(who["party"], who["player"])
    kind, spots = land["standing"]["disciple"], {one["name"] for one in land["places"]}
    assert (seen["sect"]["name"], seen["standing"]["clerk"], seen["standing"]["at"]) == (land["sect"], kind["clerk"], kind["at"])
    assert {one["place"] for one in seen["standing"]["board"]} <= spots and {one["title"] for one in seen["caves"]["rooms"]} == {*caves.every("empire/bells")}
    assert all(land["head"]["at"] in {one["name"] for one in land["places"]} and len(land["head"]["behind"]) == 2 for land in map(mortal.region, every_house()))
    for key in every_house():
        if teachers := courses.read(key):
            assert teachers.keys() == {master["name"] for master in sect.texts(key)["masters"]}
            titles = [lesson["title"] for teacher in teachers.values() for lesson in teacher["lessons"]]
            assert len(titles) == len(set(titles)) and all(len(teacher["lessons"]) >= 4 for teacher in teachers.values())
    held = comes(play, who, "bouts")
    assert held["name"] == kind["bouts"]["name"] and f"{great.counted(kind['bouts']['field'])} go in" in held["about"].lower()

    held, feuds = comes(play, who, "war"), [one["event"] for one in war.wars("everywhere")]
    this = war.breaks(world, land, world.now)
    assert held["name"] == this["event"] and this["event"] in feuds and this["place"] in spots and "{" not in str([*this.values()])
    assert play.act(who, "They come.", "TIME | 1 minute", kind="war", text="")["place"]["name"] == this["place"]
    play.act(who, "Rain.", "TIME | 13 hours")
    with world.saving():  # and once more, with nobody there
        world.set("clock", world.now + 31 * 1440)
    play.act(who, "Rain.", "TIME | 1 minute")
    news = [row["text"] for row in world.rows("SELECT text FROM event")]
    assert sum(end in news for one in world.setting("war empire/bells").values() for end in one["ends"]) == 2
    away = {one["name"] for one in play.game.view(who["party"], who["player"])["known"]}
    assert mortal.region("empire")["standing"]["disciple"]["clerk"] not in away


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
    play.act(who, "The street.", "TIME | 1 minute\nGO | Merit Hall")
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
    play.act(friend, "Up the bank.", f"TIME | 1 minute\nGO | Bank above {where} | mud | Baizha")  # where one goes, both go
    seen = play.game.view(who["party"], who["player"])
    assert seen["place"]["name"].startswith("Bank above") and not seen["fight"] and not seen["great"].get("strong") and any(end in said() for one in war.wars("empire") for end in one["ends"])

    sheets.goes = {"won": 0}
    seen = play.act(who, "They come over the bank.", f"TIME | 1 minute\nFIGHT | forty rogue cultivators | {my} and twenty outer disciples | blood")  # a crowd that comes up in the story is a war as well
    assert seen["great"]["strong"] == [21, 40] and [len(side.replace(" and ", ", ").split(", ")) for side in seen["fight"]["names"]] == [4, 3]
    for _ in range(3):
        seen = push()
    assert not seen["fight"] and seen["standing"]["merit"] == 105 and f"At {seen['place']['name']}, forty rogue cultivators had to give way to {my} and twenty outer disciples." in said()
    play.act(who, "An old man steps out.", "TIME | 1 minute\nPERSON | Elder Gu | an elder of the sect, sixty | | here")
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
    play.act(who, "A day.", "TIME | 1 day")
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
    monkeypatch.setattr(mysteries, "BRINGS", 1)
    monkeypatch.setattr(danger, "hunts", lambda scene: None)  # whoever was accused may come back for that
    play.act(who, "Rain.", "TIME | 1 day")  # by now the three have a will of their own
    scene_is(play, who, 1)
    play.act(who, "It is done.", "Somebody waits.", "TIME | 1 minute")
    assert f"is one of the three whom people suspect of this: {new['name']}" in play.asked[-2] and new["data"]["clues"][0][0] in play.asked[-2]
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
        play.act(who, "A week.", "TIME | 7 days")
    strife, *_ = ended()
    winner, loser = strife["data"]["towns"]
    assert strife["state"] == "over" and strife["data"]["won"] == [3, 0] and powers._ties("empire")[powers._pair(winner, loser)] == "foe" and powers._turned(world, "empire")["lords"][loser] == winner
    assert len([one for one in play.game.world.bodies.fights if not one[3]]) >= 3 and f"{loser} answers to {winner} from now on." in " ".join(row["text"] for row in world.rows("SELECT text FROM event WHERE reach='region'"))


def test_what_has_happened_in_one_world_happens_in_no_other(tmp_path, monkeypatch):
    monkeypatch.setattr(mortal, "chance", random.Random(1))
    assert all(kind.books and kind.rolls() for house in every_house() for kind in fresh.kinds(house).values())
    riddle = fresh.kinds("empire")["mystery"]
    for part in (kind for house in every_house() for name, kind in fresh.kinds(house).items() if name.startswith("place at")):
        assert all(part.reads({}, *next(fresh._blocks(part.shows(one))))["work"] == one["work"] for one in part.form)
    shown = riddle.shows(riddle.books[1])
    assert riddle.reads({}, *next(fresh._blocks(shown))) == riddle.books[1] and "| walks with a stick |" in shown
    for land in mortal.LANDS:
        plots = fresh.kinds(land)["plot"]
        assert f"what one powerful {mortal.region(land)['tribe']} does" in plots.ask and "{tribe}" not in str(plots.books)  # each land has its own word for its powers
        assert all(plots.reads(one, *next(fresh._blocks(plots.shows(one)))) == one for one in plots.books) and not any(one["effect"].startswith("office") for one in plots.books if land != "empire")
        assert all(town["house"] and town["lives"] and {town["foe"][0], town["friend"][0]} <= powers.towns(land).keys() for town in powers.towns(land).values()) and powers.towns(land).keys() == atlas.seats(land).keys() | atlas.read(land, "cities").keys()
    for wrong in (shown.replace("| walks with a stick |", "| lisps |", 1), shown.replace("a mat where somebody", "a mat where the bonesetter"),
                  shown.replace("There is a mat", "The print is clear: a thumb, two fingers. There is a mat")):  # one that cannot be solved, one that gives somebody away, and one with a trace out of another one
        assert not riddle.reads({}, *next(fresh._blocks(wrong)))
    one, other = fresh.Shelf(tmp_path), fresh.Shelf(tmp_path)  # two worlds on the same computer
    this = fresh.kinds("empire")["duties"]
    told = [fresh.name([one, other][turn % 2].take("empire", "duties")) for turn in range(len(this.books))]
    assert len(set(told)) == len(told)
    new = [this.shows({**this.books[0], "title": title, "wrongs": this.books[0]["wrongs"][:many]}) for title, many in (("Wash the bell", 3), ("Half a thing", 2), (told[0], 3))]
    one.write("empire", "duties", lambda writer, asked: "\n\n".join(new))
    assert other.take("empire", "duties")["title"] == "Wash the bell" and "duties" in one.lacks("empire")
    assert fresh.name(one.take("empire", "duties")) in told  # only when there is nothing left at all


def test_a_promise_falls_due_and_is_broken_if_nobody_keeps_it(play, monkeypatch):
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    who = play.born("A gate.", "A cart.", "TIME | 5 minutes\nPERSON | Old Shen | a ferryman, sixty | | here\nPERSON | a man and a woman of the ferry | wait | | here\nPROMISE | you | bring Old Shen his oar | in three days\nPROMISE | Old Shen to you | feed you and a friend of yours for a day | in 4 days")
    world, shen = play.game.world, play.game.world.named("Old Shen", "person")
    play.act(who, "Rain.", "TIME | 3 days")
    assert "Time left: 3 days" in play.asked[-2] and "The time is up" not in play.asked[-2]
    play.act(who, "Shen is here.", "TIME | 5 minutes")
    assert "The time is up for a promise. you: bring Old Shen his oar" in play.asked[-2]
    play.act(who, "Rain.", "TIME | 4 days")
    assert "The time is up" not in play.asked[-2]  # he came today
    assert [one["state"] for one in play.game.view(who["party"], who["player"])["promises"]] == ["broken"] * 2 and world.bond(shen["id"], who["player"]) == -3
    assert [one["about"].partition(" (")[0] for one in world.broke(world.thing(who["player"]))] == ["bring Old Shen his oar"]  # the meal that he did not give them is nothing that Heaven holds against them
    assert any("Old Shen did not keep a promise to" in row["text"] for row in world.rows("SELECT text FROM event"))


def test_the_great_cities_fit_together(play, monkeypatch):
    names, games = set(), set()
    for land in mortal.LANDS:
        towns = {cities.key(town): town for town in atlas.towns(land)}
        assert len(cities.files(land)) == len(list((cities.FOLDER / land).glob("*.md")))
        for key in cities.files(land):
            town = towns[key]
            city = cities.get(land, town)
            assert city["name"] == town and city["size"] in ("great", "town")
            ruler, rich, places = atlas.towns(land)[town], city["powers"], city["places"]
            people = {one["name"] for one in city["people"]}
            great = city["size"] == "great"
            assert city["trades"] and len(people) == len(city["people"])
            if great:
                assert len(places) >= 9 and len(people) >= 12 and len(rich) >= 5
            else:
                village = land == "yamato" and town in ("Dog Ferry", "Hot Tiles")
                assert 4 <= len(places) <= (8 if village else 6) and 5 <= len(people) <= (10 if village else 8) and 2 <= len(rich) <= 3
            assert not names.intersection(people) and not names.intersection(rich) and not people.intersection(rich)
            names.update(people, rich)
            assert all(person["at"] in places for person in city["people"])
            assert all(one["is"] in peoples.beast.PEOPLES for one in city["people"] if "is" in one)
            dealers = [one for one in city["people"] if "wares" in one]
            assert len(dealers) >= 2 if great else len(dealers) <= 1
            assert all(one["wares"] in {0: (3, 4, 5, 6), 1: (2, 3), 2: (1,)}[one["grade"]] for one in dealers) and sum(one["grade"] == 2 for one in dealers) <= 1
            assert len({one["trade"] for one in rich.values()}) == len(rich)
            for name, one in rich.items():
                assert name.removeprefix("The ") != ruler["house"] and one["head"] in people and 1 <= one["level"] < ruler["level"] and one["level"] <= 14
                assert {one["against"][0], one["with"][0]} <= rich.keys() - {name}
            assert not city["tables"] or (len(city["tables"]) >= 2 if great else len(city["tables"]) == 1)
            for game in city["tables"]:
                assert game["title"] not in games and game["at"] in places and 0 < game["low"] <= game["high"] and len(game["bets"]) >= 2
                games.add(game["title"])
                assert all(0 < chance <= 100 and 80 <= round(pay * chance, 8) <= 97 for _, pay, chance in game["bets"])
            assert len(city["goings"]) >= 10 and len(city["schemes"]) >= 4 and len(city["matters"]) >= 5 if great else (len(city["goings"]), len(city["schemes"])) == (5, 1) and len(city["matters"]) in (2, 3)
            effects = {one["effect"].partition(" ")[0] for one in city["schemes"]}
            assert effects <= {"trade", "head", "none"} and (not great or len(effects) == 3)
            for one in city["schemes"]:
                what, _, whom = one["effect"].partition(" ")
                assert bool(whom) == (what == "head") and whom not in {power["head"] for power in rich.values()}
                assert one["one"] in rich and one["other"] in rich.keys() - {one["one"]} and one["size"] in powers.PAYS and all(place in places for place, _ in one["clues"])
            assert all(len(ways) == 2 and all(line.format(who="A", name="B") for line in (text, *ways)) for text, ways in city["matters"].items())
            assert all(": " in sight for sight in city["road"])

    who, world = disciple(play, land="jambudvipa/coats")
    scene = gm.Scene(world, who["party"], who["player"])
    town, city, circles = "Kshetrapala Watch", cities.here(scene), scene.land["circles"]
    pupils = {one["name"]: world.named(one["name"], "person") for circle in circles for one in circle["people"]}
    assert len(circles) == 6 and len(pupils) == 28 and all(one["data"]["wants"] and one["data"]["path"] in dao.PATHS and one["data"]["dao"] in dao.every() for one in pupils.values())
    assert all(world.thing(world.named(circle["name"], "faction")["place"])["name"] == circle["at"] and f"{circle['name']}, at {circle['at']}" in sect.page(scene) for circle in circles)
    play.act(who, "Kunjan Pathare picks a straw out of his ear.", "TIME | 1 minute\nGO | The Stubble Square")
    scene = gm.Scene(world, who["party"], who["player"])
    told = scene.page([])
    assert f"Both Feet: {circles[2]['about']} Among them: Kazama Suzu, Kunjan" in told and circles[0]["about"] not in told and "on the path of Body Refining. One of Both Feet." in told
    assert roads.sights(scene.land, "Saltstairs", town) == cities.get("jambudvipa", "Saltstairs")["road"] != roads.sights(scene.land, town, "Sutradhara") == scene.land["wayside"]
    assert not scene.city and city["name"] == town and world.thing(world.town(scene.place["id"]))["name"] == "Borrowed Coats"
    assert "THE RICH OF Kshetrapala Watch" in powers.page(scene) and len(cities.page(scene, town, []).split()) <= 300
    assert next(card for card in crossing.cities(scene) if card["title"] == town)["power"]["trades"] == city["trades"]
    assert world.named("Palash Nimgaon", "person")["data"]["grade"] == 1
    near = scene.nearby()
    assert len(near) == 14 and sum(row["name"] in city["places"] for row in near) == 7
    assert any(row["name"] in {spot["name"] for spot in scene.land["places"]} for row in near)
    assert any(going in corner for corner in scene.corners() for going in city["goings"])
    assert any(line in corner for corner in scene.corners() for line in scene.land["corners"])
    with world.saving():
        world.set("clock", world.now + 60)
        assert scene.nearby() == near
        hidden_place = next(name for name in city["places"] if name not in {row["name"] for row in near})
        for name in city["places"].keys() - {hidden_place}:
            world.learns(scene.ids, world.named(name, "place")["id"])
        assert hidden_place in {row["name"] for row in scene.nearby()}
        with monkeypatch.context() as now:
            now.setattr(hidden, "falls", lambda chance: chance == 1 / 2)
            matter = pace._matter(scene, "", world.now)[2]
            assert any(matter["behind"] in ways for ways in city["matters"].values())
        plot = world.thing(powers.inside(world, scene.land, town, world.now))
        assert plot["hidden"] in powers.page(scene)
        world.set("clock", world.now + 60)
        assert plot["about"] in [row["text"] for row in scene.news(60)]
    play.act(who, "The crows line up.", "TIME | 1 minute\nGO | The Mixed Perch")
    scene = gm.Scene(world, who["party"], who["player"])
    assert not scene.city and "The Blind Harrow" in bets.page(scene) and "Three Hops Late" in [one["name"] for one in scene.people()]
    assert plot["hidden"] in powers.page(scene) and len(scene.nearby()) == 14
    late = world.named("Three Hops Late", "person")
    wants = late["data"].pop("wants")
    assert late["hidden"] == "" and f"On their mind: {wants}" in scene.page([])
    assert "On their mind" not in scene.page([]).partition("NEARBY")[2].partition("RECORDS")[0]
    far = next(one for one in city["people"] if one["at"] != scene.place["name"])
    for asks in (far["wants"], f"I look for {far['name']}."):
        scene.page([])
        assert f"On their mind: {far['wants']}" in scene.brought(asks, [])
    world.change(late["id"], data=late["data"], hidden=f"{wants} Killed Ro.")  # as those came into a world who were there before
    roads.settle_city(world, "jambudvipa", "Kshetrapala Watch")
    late = world.thing(late["id"])
    assert (late["data"]["wants"], late["hidden"]) == (wants, "Killed Ro.")

    town = "Taihwa"
    with world.saving():
        roads.there(world, "jambudvipa", atlas.called("jambudvipa", town))
        old, new = (world.named(name, "person") for name in ("Molvan Aki", "Tinu Parel"))
        coup = {"home": town, "town": town, "one": "Iron Sole", "other": "Green Gall", "effect": "head Tinu Parel"}
        powers._changes(world, scene.land, coup, world.now)
        now = world.thing(new["id"])
        assert now["place"] == old["place"] != new["place"] and now["data"]["level"] == cities.get("jambudvipa", town)["powers"]["Green Gall"]["level"]
        assert cities.today(world, "jambudvipa", town)["Green Gall"]["head"] == "Tinu Parel" and "head of the Green Gall now" in world.notes(new["id"], "fact")[0]
        world.change(new["id"], state="dead")
        assert not powers._fits(world, "jambudvipa", coup["effect"], town, town) and powers._fits(world, "jambudvipa", "trade", town, town)

        roads.there(world, "jambudvipa", atlas.called("jambudvipa", "Nagapora"))
        naga, human, water = world.named("Thelavi Sol", "person"), world.named("Pullan Sevi", "person"), world.named("Down Market", "place")["id"]
        naga["data"]["path"] = "Qi Cultivation"  # as her life will have it
        assert body.frame(naga)["animal"] == naga["data"]["is"] == "tank_naga" and body.frame(naga)["dao"] in ("upstream", "undertow") and not body.frame(human | {"data": {"level": 3}})
        met = [days.stranger(world, scene.land, "boatman", 3, 30, water) for _ in range(12)]
        assert {body.frame(one)["animal"] for one in met if ", naga " in one["about"]} == {"naga"} and not any(body.frame(one) for one in met if ", naga " not in one["about"])


def test_a_life_in_hakata(play, monkeypatch):
    who, world = disciple(play, land="yamato/kagemori", coin=1500)
    land, city = mortal.region("yamato"), cities.get("yamato", "Hakata")
    scene = lambda: gm.Scene(world, who["party"], who["player"])
    card = lambda: next(town["power"] for town in crossing.cities(scene()) if town["title"] == "Hakata")
    seen = play.act(who, "A ship comes in.", "TIME | 1 minute", kind="travel", text="Hakata")
    assert seen["map"]["in"] == "Hakata" and card()["trades"] == city["trades"] and not bets.page(scene())
    assert "holds" not in powers.card(world, "yamato", "Hakata")
    for person in city["people"]:
        one = world.named(person["name"], "person")
        assert world.thing(one["place"])["name"] == person["at"] and world.town(one["place"]) == seen["place"]["id"] and one["data"]["wants"] == person["wants"]
        if "wares" in person:
            stock = [item for item in treasures.among(scene().items(one["id"])) if item["data"]["treasure"]["kind"] != "map"]
            assert len(stock) == person["wares"] and one["data"]["grade"] == person["grade"] and all(treasures.price(item) > 0 for item in stock)
    with world.saving():
        world.change(one["id"], state="gone", place=None)
        steps = world.named("The Porcelain Steps", "place")
        world.change(steps["id"], about="The dishes are gone.")
        roads.there(world, "yamato", atlas.called("yamato", "Hakata"))
        assert world.thing(steps["id"])["about"] == "The dishes are gone."
        assert world.thing(one["id"])["state"] == "gone" and not world.thing(one["id"])["place"]
    assert all(any(going in corner for going in city["goings"]) for corner in scene().corners())
    with monkeypatch.context() as now:
        now.setattr(hidden, "falls", lambda _: True)
        assert {pace.drawn(world, scene().land["house"], "A", "B", "A town", town="Hakata")["text"] for _ in city["matters"]} == {text.format(name="A", who="B") for text in city["matters"]}
    seen = play.act(who, "You climb into the wreck.", "TIME | 1 minute\nGO | The Keel Upstairs", text="I climb up to The Keel Upstairs.")
    assert "- The Keel Upstairs, nearby: A wreck" in play.asked[-2] and "There: Uroko Shichi: A demon" in play.asked[-2]
    assert "Uroko Shichi" in powers.page(scene()) and "the red boat pays 2.2" in bets.page(scene())
    assert len(cities.page(scene(), "Hakata", []).split()) <= 300
    before = seen["you"]["coin"]
    for roll, answer, words, gain, told in ((.2, "5 ST", "Five silver", 60, "wins and gets"), (.8, "5 ST", "Five silver", -50, "loses the stake"), (.2, "1 CC", "One copper", 0, "stakes run from"), (.2, "50 GT", "Fifty gold", 0, "has only")):
        with monkeypatch.context() as now:
            now.setattr(mortal.chance, "random", lambda: roll)
            seen = play.act(who, f"Through the Breach: the red boat | {answer}", "The boat comes out.", "TIME | 1 minute", text=f"{words} on the red boat.")
        assert told in play.asked[-2] and seen["you"]["coin"] == before + gain
        before += gain
    with monkeypatch.context() as now, world.saving():
        now.setattr(mortal.chance, "choice", lambda rows: next(one for one in rows if one["effect"] == "trade"))
        plot = world.thing(powers.inside(world, land, "Hakata", world.now))
    data = plot["data"]
    assert card()["holds"][data["other"]] == "the fence rents" and plot["hidden"] in powers.page(scene())
    with world.saving():
        for place, clue in data["clues"]:
            unthreatened(world, who)
            here = scene()
            assert clue in mysteries.looks(here, [], plot["name"])[1] and here.place["name"] == place
            here.keep()
        here = scene()
        assert powers.sides(here, [], powers._sides(plot)[1]) and world.thing(plot["id"])["state"] == "done"
    assert "the fence rents" in card()["holds"][data["one"]] and "White Chip Bank: the fence rents" in powers.page(scene()) and "lost the fence rents" in powers.page(scene())
    assert world.one("SELECT reach FROM event WHERE text=?", f"Hakata: {data['done']}")["reach"] == "region"
    with world.saving():
        for _ in city["schemes"][1:]:
            plot = world.thing(powers.inside(world, land, "Hakata", world.now))
            assert plot["data"]["effect"] != "trade"
            powers._ends(world, land, plot, world.now, True)
        head = cities.today(world, "yamato", "Hakata")["Rush Coat Brotherhood"]["head"]
        assert head == "Muneoka Genpachi" and world.thing(world.named(head, "person")["place"])["name"] == "The Rush Baths"
        later = world.thing(powers.inside(world, land, "Hakata", world.now))
        assert later["data"]["effect"] == "none" and later["data"]["one"] in city["powers"] and later["data"]["other"] in city["powers"]


def test_the_road_is_safer_when_the_beast_and_the_robber_are_dead(play, monkeypatch):
    who, world = disciple(play)
    scene = gm.Scene(world, who["party"], who["player"])
    town = crossing._towns(scene)["Xiazhou"]
    with world.saving():
        one = beasts._comes(world, scene.land, 0, wild=next(iter(wilds.every("empire").values())))
    crew = next(one for one in bands.every("empire").values() if one["force"]) | {"at": town["at"]}
    monkeypatch.setattr(bands, "every", lambda _: {crew["title"]: crew})
    with world.saving():
        world.set("beasts", {one["title"]: one | {"at": atlas.spot(scene)}})
        risks = wilds.perils(scene, town, "")
        assert [chance for chance, _ in risks[1:]] == [1 / 8, 1 / 6]
        assert wilds._chance(wilds.perils(scene, town, atlas.CARAVAN)) < wilds._chance(risks) < wilds._chance(wilds.perils(scene, town, atlas.ACROSS))
        assert one["name"] not in str(crossing.cities(scene))
        world.change(one["beast"], state="dead")
        assert wilds.perils(scene, town, "") == [risks[0], risks[2]]
        monkeypatch.setattr(hidden, "falls", lambda chance: chance == 1 / 6)
        crossing.travels(scene, [], "Xiazhou" + atlas.WALKS)
        threat = scene.party["data"]["threat"]
        assert not threat.get("now") and 1 <= len(threat["with"]) <= 3 and world.thing(threat["who"])["data"]["band"] == crew["title"]
        assert atlas.spot(scene) == scene.place["data"]["at"] and town["title"] in crossing._towns(scene)
        world.change(world.named(crew["boss"].partition(" | ")[0], "person")["id"], state="dead")
        assert len(wilds.perils(scene, town, "")) == 2
        second = world.named(crew["second"].partition(" | ")[0], "person")
        assert bands.heads(world, crew["title"])["boss"] == second["id"]
        world.change(second["id"], state="dead")
        assert len(wilds.perils(scene, town, "")) == 1 and not standing.camp(scene, crew)


def test_somebody_with_nothing_can_live_in_the_wild_and_find_the_way_back(play, monkeypatch):
    who, world = disciple(play, trial="sectless", coin=0)
    scene = gm.Scene(world, who["party"], who["player"])
    woods = wilds.every("empire")
    near = lambda things: next(one for one in woods.values() if any(wilds._near("empire", one["at"], each) for each in things.values()))
    wild = near(bands.every("empire"))
    words = f"I go into {wild['title']} for three days to hunt"
    chosen = f"{wild['title']} for 3 days to hunt"
    assert standing.meant(scene, words, lambda *_: chosen, wilds.meant(scene, words)) == ("roam", chosen)
    assert wilds.meant(scene, "I go out exploring") and not wilds.meant(scene, "I explore the temple")
    seen = play.act(who, "Reeds.", "TIME | 1 minute", kind="roam", text=chosen)
    assert next(one for one in seen["wilds"] if one["here"])["title"] == wild["title"]
    scene = gm.Scene(world, who["party"], who["player"])
    with world.saving():
        world.add("rumour", "The Broken Weir", region="empire")
        for place in (("The Broken Weir", "a breach"), ("The Dry Ledge", "a ledge", "The Hollow Bank")):
            scene.on_go([], *place)  # heard of first, or in a place that nobody has named before: they are still where they were
            assert scene.place["name"] == place[0] and atlas.where(scene)["title"] == wild["title"]
    choose, die = mortal.chance.choices, mortal.chance.randint
    monkeypatch.setattr(hidden, "falls", lambda chance: chance in (1 / 3, 1 / 4))
    monkeypatch.setattr(mortal.chance, "choices", lambda pool, *a, **kw: [find] if "mouth" in pool else choose(pool, *a, **kw))
    monkeypatch.setattr(mortal.chance, "randint", lambda a, b: fell if (a, b) == (1, 20) else die(a, b))
    with world.saving():
        for find, fell in (("camp", 20), ("matter", 20), ("mouth", 20), ("danger", 20), ("danger", 1), ("beast", 20), ("beast", 1), ("plant", 20)):
            if find == "plant":
                chosen = f"{near(atlas.plants('empire'))['title']} for 3 days to gather"
            roll, story = wilds.roam(scene, [], chosen)
            assert roll["passed"] == (fell == 20) and story and atlas.where(scene) and crossing._towns(scene)
            threat = scene.party["data"].get("threat")
            assert bool(threat) == (fell == 1)
            if find == "beast":
                one = beasts.known(scene)[scene.place["name"]]
                assert (threat["now"] and threat["who"] == one["beast"]) if threat else one["read"][str(who["player"])] == 1
            if find == "camp":
                assert scene.place["data"]["band"] and len(world.things("place=? AND kind='person'", scene.place["id"])) == 2
            if find == "mouth":
                assert scene.place["name"] in atlas.found(scene)
        assert scene.place["name"] in atlas.plants("empire") and scene.actor["data"]["coin"] > 0  # what they took out there is sold


def test_the_host_receives_those_who_keep_the_peace(play, monkeypatch):
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    monkeypatch.setattr(gm, "ENOUGH", 99)
    who, world = disciple(play)
    title = "The Washing Pear Tree"
    unheard = world.fresh.unheard
    monkeypatch.setattr(world.fresh, "unheard", lambda pool: title if title in pool else unheard(pool))
    monkeypatch.setattr(hidden, "falls", lambda chance: chance in (hidden.CORNER, hidden.DEEP))
    monkeypatch.setattr(pace, "left", LEFT)
    scene_is(play, who, 1)
    seen = play.act(who, "It is done.", "An opening.", "TIME | 1 minute")
    place = world.setting("found")[title]
    assert seen["place"]["name"] == title and not seen["springs"]
    monkeypatch.setattr(roads, "harm", lambda *_: "")
    play.act(who, "Inside.", "TIME | 1 hour", kind="errand", text=title)
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: 20 if (low, high) == (1, 20) else low)
    for part, room in enumerate(place["rooms"], 1):
        seen = play.act(who, "YES", "On.", *["Welcome."] * (part == len(place["rooms"])), "TIME | 1 minute", text="I go on")
    assert seen["springs"][0]["here"] and place["found"] not in str(seen) and place["rule"] not in str(seen)
    host = world.thing(world.setting("found")[title]["host"])
    assert host["place"] == seen["place"]["id"] and host["data"]["being"]
    assert not play.act(who, "Home.", "TIME | 1 minute", kind="travel", text="Baizha")["springs"][0]["here"]
    seen = play.act(who, "Welcome again.", "TIME | 1 minute", kind="travel", text=title)
    assert seen["springs"][0]["here"] and not seen["sits"]["watch"] and seen["sits"]["hour"] == 2
    points = lambda: sum(world.thing(who["player"])["data"]["attained"].values())
    before = points()
    play.act(who, "KEPT", "Still.", "TIME | 1 minute", kind="cultivate", text="3 | |")
    assert points() == before + 6
    seen = play.act(who, "BROKEN", "Outside.", "TIME | 1 minute", text="I claim the servant stole my coat. I know she did not.")
    assert not seen["springs"] and seen["place"]["name"] != title
    assert play.act(who, kind="travel", text=title)["place"]["name"] == seen["place"]["name"]


def test_small_places_give_what_they_give_and_take_their_price(play, monkeypatch):
    monkeypatch.setattr(gm, "ENOUGH", 99)
    monkeypatch.setattr(hidden, "falls", lambda *_: False)
    monkeypatch.setattr(danger, "presses", lambda *_: None)
    who, world = disciple(play, coin=2000)
    data = lambda: world.thing(who["player"])["data"]
    go = lambda title: play.act(who, "Here.", "TIME | 1 minute", kind="travel", text=title)
    seen = go("The Dripping Millet")
    assert seen["sits"]["grove"] and seen["place"]["name"] == "The Dripping Millet"
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: 20 if (low, high) == (1, 20) else low)
    play.act(who, "YES", "GIVEN", "Still.", "TIME | 1 minute", text="I cultivate for two hours under the water and put the stalks back.")
    assert sum(data()["attained"].values()) == 4
    ducks = "The Ducks' Winter Walk"
    assert go(ducks)["place"]["name"] == ducks
    seen = play.act(who, "GIVEN", "There.", "TIME | 1 minute", text="I scatter rice and plant a pole in a print.")
    place, = world.setting("found")
    assert next(one for one in seen["roads"] if one["title"] == place)["walk"] in (1, 2) and seen["place"]["name"] == ducks
    play.act(who, "Nothing.", "TIME | 1 minute", text="I scatter more rice.")
    assert len(world.setting("found")) == 1
    go("The Iron Gate")
    poplar, ford = "The Soft Bark Poplar", "The Wages Ford"
    assert go(poplar)["place"]["name"] == poplar
    with world.saving():
        one = gm.Scene(world, who["party"]).actor
        world.learns([one["id"]], world.named("Senior Sister Kuang", "person")["id"])
        scars.leave(one, "gate", 2, **scars.every()["gate"][0])
        world.change(one["id"], data=one["data"])
    play.act(who, "GIVEN", "Better.", "TIME | 1 minute", text="I press my ribs to the tree and pad it with wool.")
    assert data()["marks"][0]["weight"] == 1
    assert go(ford)["place"]["name"] == ford
    play.act(who, "TAKEN | Copper Toes | The toes stiffen.", "A name.", "TIME | 1 minute", text="I wet my pay slip and pocket it all.")
    assert data()["marks"][-1]["from"] == ford and {poplar, ford, ducks} == data()["groves"].keys()


def test_the_wilds_crews_and_waysides_belong_to_towns_of_their_own_land():
    assert len(heaven.parts()) == 10 and all(len(set(rows)) >= 30 for rows in heaven.parts().values())
    assert len(book.mysteries()[heaven.PAGE][0]) == 3 and all(len(book.signs("empire")[answer]) == 3 for answer in book.mysteries()[heaven.PAGE][0])
    titles = []
    for land in mortal.LANDS:
        woods, crews, towns = wilds.every(land), bands.every(land), atlas.towns(land)
        runs, prey = cargo.every(land, "runs"), cargo.every(land, "prey")
        assert all(run["town"] in towns and (run["there"] not in mortal.LANDS or run["end"] in atlas.towns(run["there"])) and len(run["wrong"]) == 3 for run in runs.values())
        assert all(one["town"] in towns and one["country"] in beasts.WAYS and 0 <= min(one["levels"]) <= max(one["levels"]) <= 30 and len(one["wrong"]) == 2 for one in prey.values())
        titles.extend([*runs, *prey])
        if lanes.every(land):
            assert lanes.every(land).keys() == towns.keys() and all(one["town"] in towns and one["town"] != title for title, one in lanes.every(land).items())
        assert crews and {one["town"] for one in (*woods.values(), *crews.values())} <= towns.keys()
        assert all(len(one["spots"]) == 8 and one["country"] in beasts.WAYS for one in woods.values())
        assert all(len(one["jobs"]) == 5 and one["path"] in dao.PATHS for one in crews.values())
        for title, one in forbidden.every(land).items():
            rooms = one["rooms"]
            assert one["town"] in towns and one["find"] and len(rooms) == 5 and all(a["level"] < b["level"] for a, b in zip(rooms, rooms[1:]))
            assert "opens" in one or crews[one["clan"]]["at"] == one["at"]
            assert 60 <= atlas.way(land, one["at"], towns[one["town"]]["at"]) <= 160
            titles.extend([title, *(room["title"] for room in rooms)])
        markets, small = meets.every(land), families.every(land)
        assert {one["town"] for one in (*markets.values(), *small.values())} <= towns.keys()
        assert all(len(one["goods"]) == 6 and one["nights"] in (5, 7, 10, 15, 30) for one in markets.values())
        assert all(one["path"] in dao.PATHS and one["levels"] == sorted(one["levels"]) for one in small.values())
        plants, deep, stopped = atlas.plants(land), atlas.read(land, "deep"), wilds._stopped(land)
        assert len(plants) == (60 if lanes.every(land) else 70) and {one["town"] for one in plants.values()} <= towns.keys()
        assert len(deep) == 40 and not deep.keys() & {one["title"] for one in fresh.kinds(land)["hidden"].books}
        assert all(5 <= len(one["rooms"]) <= 7 and one["whose"] and one["rule"] for one in deep.values())
        springs, places = atlas.read(land, "springs"), groves.every(land)
        assert all(one["town"] in towns and one["gift"] in ("sits", "mends", "shows", "leads", "odd") for one in places.values())
        assert all(one["breath"][0] in ("qi", "body", "spirit", "any") for one in springs.values())
        titles.extend([*places, *springs, *(room["title"] for one in springs.values() for room in one["rooms"])])
        titles.extend([*(one["plant"] for one in plants.values()), *deep, *atlas.read(land, "hidden"), *(room["title"] for one in deep.values() for room in one["rooms"])])
        assert len(stopped) == len(set(stopped)) >= 24 and {"The road", "The wild"} <= fresh.kinds(land).keys()
    assert len(titles) == len(set(titles))


def test_a_crew_takes_you_in_pays_your_share_and_stands_by_the_winner_of_a_bout(play, monkeypatch):
    who, world = disciple(play)
    monkeypatch.setattr(gm, "ENOUGH", 200)
    view = lambda: play.game.view(who["party"], who["player"])
    data = lambda: world.thing(who["player"])["data"]
    scene = gm.Scene(world, who["party"], who["player"])
    crew = bands.every("empire")["The Downhill Brides"]
    title, camp = crew["title"], crew["camp"].partition(" | ")[0]
    told = ("The chair is down.", "TIME | 1 minute")
    with world.saving():
        wilds._people(scene, crew, False)
        scene.keep()
    assert not view()["camps"] and title in wilds._heard_of(scene)
    start = world.now
    seen = play.act(who, *told, text=f"Go with {title}. Take me to your boss.")
    assert world.now == start + gm.DAY and "threat" not in world.thing(who["party"])["data"]
    assert seen["place"]["name"] == seen["camps"][0]["title"] == camp and crew["now"] in play.asked[-2]
    join, = seen["standing"]["board"]
    assert join["danger"] == 2 and not join["pay"] and join["about"] == crew["in"].format(name=scene.actor["name"])
    second = world.thing(bands.heads(world, title)["second"])
    seen = play.act(who, *told, text=join["title"])
    assert seen["standing"]["errand"]["mate"] == second["name"]
    play.act(who, "You walk away.", "LEFT | ran off")
    assert not view()["standing"]["board"] and not view()["crew"]
    with world.saving():
        world.set("clock", world.now + 10 * gm.DAY)
        world.bodies.kept[scene.actor["name"]]["level"] = crew["level"]

    def run(job):
        begun = play.act(who, *told, kind="errand", text=job["title"])
        play.act(who, *told)
        play.act(who, *told)
        return begun["standing"]["errand"]["mate"], play.act(who, "It is over.", *told)

    _, seen = run(join)
    assert data()["crew"] == {"title": title, "rank": "new hand", "jobs": 0}
    assert len(seen["standing"]["board"]) == 3
    job = seen["standing"]["board"][0]
    pay, coin = standing.PAY[job["danger"]] / 2, data()["coin"]
    assert job["pay"] == f"{pay:g} GT"
    mate, seen = run(job)
    assert data()["coin"] == coin + pay * mortal.COINS["GT"] and seen["standing"]["heat"] == job["danger"] * 2
    assert world.named(mate, "person")["place"] == seen["place"]["id"]
    for _ in range(2):
        _, seen = run(seen["standing"]["board"][0])
    assert seen["crew"]["rank"] == "hand"
    play.act(who, *told, kind="sleep")
    assert crew["now"] in play.asked[-2] and not bands.brews(gm.Scene(world, who["party"]))
    with world.saving():
        world.change(who["player"], data=data() | {"crew": {"title": title, "jobs": 14, "rank": "old hand"}})
    _, seen = run(view()["standing"]["board"][0])
    assert seen["crew"]["rank"] == "second" and world.bond(second["id"], who["player"]) < 0
    boss = world.thing(bands.heads(world, title)["boss"])
    days.born(world, [boss], lambda texts: [[1.0] + [0.0] * 767] * len(texts))
    assert play.act(who, *told, text="Challenge the boss before them all.")["fight"]["bout"]
    seen = play.act(who, *told, kind="fight", text="")
    assert seen["crew"]["rank"] == "boss" and seen["camps"][0]["boss"] == scene.actor["name"]
    coin = data()["coin"]
    with world.saving():
        world.set("clock", world.now + 7 * gm.DAY)
    play.act(who, *told)
    assert data()["coin"] == coin + sum(standing.PAY[job["danger"]] for job in crew["jobs"].values()) * mortal.COINS["GT"] / 10
    job = view()["standing"]["board"][0]
    play.act(who, *told, kind="errand", text=job["title"])
    play.act(who, "You walk away.", "LEFT | ran off")
    assert title in data()["house"]["faults"][-1][0]
    assert not play.act(who, *told, text=f"Leave {title} for good.")["crew"] and world.bond(second["id"], who["player"]) <= fight.HATE
    with world.saving():
        world.set("clock", world.now + 10 * gm.DAY)
    assert not view()["standing"]["board"]  # an enemy takes nobody in


def test_a_peaceful_crew_shows_the_way_but_hearsay_does_not(play, monkeypatch):
    who, world = disciple(play, trial="sectless", house=None)
    scene = gm.Scene(world, who["party"], who["player"])
    crew = next(one for one in bands.every("empire").values() if not one["force"])
    title, camp = crew["title"], crew["camp"].partition(" | ")[0]
    town = crossing._towns(scene)[crew["town"]]
    scene.actor["data"]["been"] = [crew["town"]]
    assert crew["known"] in str(crossing.cities(scene)) and not wilds.camps(scene)
    kind = fresh.kinds("empire")[title]
    assert crew["law"] in kind.ask and kind.books == list(crew["jobs"].values()) and title not in world.fresh.lacks("empire")
    start = atlas.spot(scene)
    crew = crew | {"at": [(a + b) / 2 for a, b in zip(start, town["at"])]}
    monkeypatch.setattr(bands, "every", lambda _: {title: crew})
    monkeypatch.setattr(mortal.chance, "uniform", lambda a, b: (a + b) / 2)
    with world.saving():
        with monkeypatch.context() as road:
            road.setattr(wilds, "perils", lambda *_: [])
            road.setattr(hidden, "falls", lambda odds: next(rolls))
            rolls = iter([False, True, True])
            text = wilds.meets(scene, [], town, scene.land["map"]["town"], "")
        assert title in text and "threat" not in scene.party["data"] and not wilds.camps(scene)
        wilds.brought(scene, [], f"Go with {title}")
        assert camp in wilds.camps(scene) and not scene.party["data"].get("threat")
        scene.on_go([], standing.of(scene)["at"])
        crossing.travels(scene, [], camp + atlas.WALKS)
        assert scene.place["name"] == camp
        bands.joined(scene, title, True)
        for job in crew["jobs"]:
            bands.served(scene, [], job)
        assert len(bands.heads(world, title)["done"]) == 5 and title in world.fresh.lacks("empire", [title])
        scene.actor["data"]["crew"].update(rank="old hand", jobs=14)
        bands.served(scene, [], job)
        scene.keep()
        world.change(bands.heads(world, title)["boss"], state="dead")
        assert world.thing(who["player"])["data"]["crew"]["rank"] == "boss"


def test_hearing_of_a_night_market_buying_selling_and_going_home(play, monkeypatch):
    who, world = disciple(play, coin=500)
    one = next(iter(meets.every("empire").values()))
    town, title = one["town"], one["title"]
    card = lambda seen: next(city["meets"] for city in seen["cities"] if city["title"] == town)
    with world.saving():
        roads.there(world, "empire", atlas.cities("empire")[town])
    seen = play.act(who, "You arrive.", f"TIME | 5 minutes\nGO | {town}")
    assert not card(seen)
    seen = play.act(who, f"An old man tells you of {title}.", "TIME | 5 minutes", text="Where can I sell without questions?")
    assert card(seen)[0]["left"] == 4 and "goods" not in card(seen)[0]
    day = world.now // 1440
    seen = play.act(who, "Four days go by, and the cloth is laid.", "TIME | 1 hour", text=f"I haul sacks until {title}.")
    goods = card(seen)[0]["goods"]
    assert world.now // 1440 == day + 4
    assert len(goods) == 4 and seen["hour"] == 21 and all(item["secret"] not in str(seen) for item in one["goods"])
    bought = next(item for item in goods if item["money"])
    name, worth = bought["name"], meets.price(bought["cost"])
    seen = play.act(who, "You pay.", "TIME | 5 minutes", kind="buy", text=name)
    thing = world.named(name, "item")
    assert thing["holder"] == who["player"] and thing["hidden"] and thing["hidden"] not in str(seen)
    assert seen["you"]["coin"] == 500 - worth and len(card(seen)[0]["goods"]) == 3
    seen = play.act(who, "A man takes it.", "TIME | 5 minutes\nMARKET | shown", kind="sell", text=name)
    assert world.thing(thing["id"])["holder"] != who["player"] and seen["you"]["coin"] == 500
    barter = next(item["name"] for item in goods if not item["money"])
    seen = play.act(who, "You strike a bargain.", f"TIME | 1 minute\nITEM | {barter} | in trade | you", text=f"I agree to their terms for {barter}.")
    assert world.named(barter, "item")["hidden"] and seen["you"]["coin"] == 500 and len(card(seen)[0]["goods"]) == 2
    monkeypatch.setattr(hidden, "falls", lambda chance: chance == .5)
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: high)
    seen = play.act(who, "YES", "Somebody waits.", "TIME | 1 hour", kind="homeward", text="I take the roofs instead of the lane.")
    threat = world.thing(who["party"])["data"]["threat"]
    assert threat["guarded"] and threat["wants"] == one["after"] and "goods" not in card(seen)[0]
    seen = play.act(who, "Stealth | fair | name | nobody | plain | to slip by", "You get away.", "TIME | 5 minutes", text="I slip by.")
    assert next(line for line in reversed(seen["lines"]) if line["kind"] == "roll")["data"]["edge"] == "advantage"


def test_a_small_house_asks_in_private_and_their_fortunes_change(play):
    who, world = disciple(play)
    one = next(iter(families.every("empire").values()))
    town, title = one["town"], one["title"]
    head, other = [one[key].partition(" | ")[0] for key in ("head", "other")]
    scene = lambda: gm.Scene(world, who["party"])
    with world.saving():
        roads.there(world, "empire", atlas.cities("empire")[town])
    play.act(who, "You arrive.", f"TIME | 5 minutes\nGO | {town}")
    seen = play.act(who, "MORTAL", f"{head} shows you the workshop.", f"TIME | 5 minutes\nPERSON | {head} | a gilder | a secret | here", text="I pass for a mortal and visit the gilders.")
    assert seen["you"]["seems"] == 0 and not families.asks(scene())
    for name, level in zip((head, other), reversed(one["levels"])):
        person = world.named(name, "person")
        assert person["hidden"] and person["data"]["path"] == one["path"] and mind.level(person) == level
    with world.saving():
        senior = scene().stranger("a passing teacher", 6, 39, scene().place["id"])
    seen = play.act(who, f"{head} accepts your help.", f"TIME | 1 hour\nPEER | {head}\nPEER | {senior['name']}\nFEELS | {head} | +2 | mended the roof", text="I mend the roof.")
    assert set(seen["you"]["peered"]) == {senior["name"]}
    assert title in families.asks(scene()) and title not in str(seen["standing"]["board"])
    seen = play.act(who, "You go together.", "TIME | 5 minutes", text=f"I accept the errand for {title}.")
    assert seen["standing"]["errand"]["mate"] == head and one["presses"] not in str(seen)
    play.act(who, "You follow the buyer.", "TIME | 1 hour")
    play.act(who, "The cupboard opens.", "TIME | 1 hour")
    seen = play.act(who, "You bring them back.", "You receive your gold.", "TIME | 1 hour\nITEM | Charged gold | a finger | you")
    assert not seen["standing"]["errand"] and title in world.setting("helped") and not families.asks(scene())
    assert world.named("Charged gold", "item")["holder"] == who["player"]
    with world.saving():
        families.goes_on(world, scene().land, 0, atlas.YEAR * days.SEASON)
    assert not world.one("SELECT 1 FROM event WHERE at>=? AND text LIKE ?", atlas.YEAR * days.SEASON * 1440, f"%{title}%")

def test_a_forbidden_land_keeps_its_price_and_the_way_back(play, monkeypatch):
    who, world = disciple(play)
    monkeypatch.setattr(gm, "ENOUGH", 200)
    monkeypatch.setattr(wilds, "meets", lambda *_: "")
    title = "The Walking Coppice"
    one = forbidden.every("empire")[title]
    told = "The branches stir.", "TIME | 1 minute"
    seen = play.act(who, *told, kind="travel", text=title + atlas.WALKS)
    camp = seen["place"]["name"]
    assert seen["standing"]["camp"] == one["clan"] and one["law"] not in str(seen)
    join, = seen["standing"]["board"]
    play.act(who, *told, kind="errand", text=join["title"])
    play.act(who, *told)
    play.act(who, *told)
    seen = play.act(who, "It is done.", *told)
    assert seen["crew"]["title"] == one["clan"] and seen["standing"]["board"]
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: 20 if (low, high) == (1, 20) else low)
    seen = play.act(who, *told, kind="errand", text=title)
    assert seen["standing"]["errand"]["room"]["number"] == 1 and one["heart"] not in str(seen)
    seen = play.act(who, *told, kind="depth", text="gather")
    assert any(item["name"] == one["find"] for item in seen["you"]["items"])
    assert not seen["standing"]["errand"]["gather"]
    seen = play.act(who, "YES", *told, text="I go on")
    assert seen["standing"]["errand"]["room"]["number"] == 2 and seen["sits"]["hour"] == 2
    assert seen["sits"]["watch"] == roads.hard(one["rooms"][1]["level"], gm.Scene(world, who["party"]).actor)
    with world.saving():
        world.change(who["player"], data=world.thing(who["player"])["data"] | {"dying": {"good": 0, "bad": 0}, "hurt": 9})
    seen = play.act(who, *told, kind="cling")
    assert "dying" not in world.thing(who["player"])["data"] and seen["standing"]["errand"]["room"]["number"] == 2  # whoever comes to is still where they fell
    points = lambda: sum(world.thing(who["player"])["data"].get("attained", {}).values())
    before = points()
    play.act(who, *told, kind="cultivate", text="2 | ")
    assert points() == before + 4
    start = world.now
    seen = play.act(who, *told, kind="depth", text="back")
    assert world.now == start + 2 * gm.DAY and seen["place"]["name"] == camp and not seen["standing"]["errand"]
    mark, = world.thing(who["player"])["data"]["marks"]
    assert mark["from"] == title and mark["weight"] == 2
    seen = play.act(who, *told, kind="errand", text=title)
    assert seen["standing"]["errand"]["clear"]
    before = world.one("SELECT count(*) AS n FROM line WHERE kind='roll'")
    seen = play.act(who, "YES", *told, text="I go on")
    assert seen["standing"]["errand"]["room"]["number"] == 2 and world.one("SELECT count(*) AS n FROM line WHERE kind='roll'") == before
    seen = play.act(who, "YES", *told, text="I go on")
    assert seen["sits"]["hour"] == 3 and seen["standing"]["errand"]["gather"]
    for _ in range(3):
        seen = play.act(who, "YES", *told, text="I go on")
    assert seen["standing"]["errand"]["heart"] and world.one("SELECT 1 FROM event WHERE reach='world' AND place=?", seen["place"]["id"])
    seen = play.act(who, *told, kind="depth", text="back")
    assert world.one("SELECT 1 FROM event WHERE reach='region' AND place=?", seen["place"]["id"])
    seen = play.act(who, *told, kind="treat", text=mark["name"])
    assert seen["you"]["marks"][0]["weight"] == 1 and "days" not in seen["scars"]["marks"][0]


def test_a_gate_opens_to_juniors_and_shuts_with_them_inside(play, monkeypatch):
    who, world = disciple(play)
    monkeypatch.setattr(gm, "ENOUGH", 200)
    monkeypatch.setattr(wilds, "meets", lambda *_: "")
    title = "The Sunshade Fisheries"
    one = forbidden.every("empire")[title]
    told = "Ice on the water.", "TIME | 1 minute"
    seen = play.act(who, *told, kind="travel", text=title)
    assert not next(card for card in seen["forbidden"] if card["here"])["enter"]
    seen = play.act(who, *told, kind="depth", text="wait")
    assert next(card for card in seen["forbidden"] if card["here"])["enter"]
    assert len(gm.Scene(world, who["party"]).people()) == 2
    monkeypatch.setattr(hidden, "falls", lambda chance: chance == .5)
    seen = play.act(who, *told, kind="errand", text=title)
    assert seen["standing"]["errand"]["left"] == one["length"] - 1
    assert len(gm.Scene(world, who["party"]).people()) == 2
    seen = play.act(who, *told, kind="depth", text="back")
    assert seen["place"]["name"] == title and not seen["standing"]["errand"]
    play.act(who, *told, kind="errand", text=title)
    with world.saving():
        world.set("clock", (one["first"] + one["length"]) * gm.DAY)
    seen = play.act(who, *told, kind="depth", text="back")
    assert seen["standing"]["errand"]["left"] == one["length"] - one["period"]
    seen = play.act(who, *told, kind="depth", text="wait")
    assert seen["standing"]["errand"]["left"] == one["length"]
    seen = play.act(who, *told, kind="depth", text="back")
    assert not seen["standing"]["errand"] and seen["you"]["marks"][0]["weight"] == 3
    assert not world.thing(who["party"])["data"].get("unrecorded")


def test_a_smuggler_gets_past_a_patrol_and_a_gate_or_loses_the_load(play, monkeypatch):
    monkeypatch.setattr(gm, "ENOUGH", 99)
    monkeypatch.setattr(mind, "toward", lambda *_: 1)  # the people on the quay let the smuggler get as far as the patrol
    who, world = disciple(play, land="jambudvipa", trial="sectless", coin=5000)
    scene = lambda: gm.Scene(world, who["party"], who["player"])
    monkeypatch.setattr(walls, "hours", lambda *_: [comes])
    die = mortal.chance.randint
    monkeypatch.setattr(mortal.chance, "randint", lambda a, b: fell if (a, b) == (1, 20) else die(a, b))
    for fell_at_gate, arrives, title in ((20, 11, "A Bed Above the Spray"), (1, 21, "Breakfast in Silence")):  # the second time the gate is shut, and they wait for the morning
        fell, comes = 20, 11
        run = cargo.every("jambudvipa", "runs")[title]
        play.act(who, "The landing.", "TIME | 1 minute", kind="travel", text=run["town"])
        play.act(who, "The offer.", "TIME | 1 minute", text=cargo.ASK)
        seen = play.act(who, "A bundle.", "TIME | 1 minute", text=f"I accept {title}.")
        item = cargo.watched(scene())
        assert item and seen["you"]["items"][-1]["cargo"] and item["data"]["run"] == scene().promises()[-1]["id"]
        town = atlas.cities("jambudvipa")[run["end"]]
        assert walls.gate(town) and wilds.perils(scene(), town, atlas.ACROSS)[0][0] < wilds.perils(scene(), town, "")[0][0]
        with monkeypatch.context() as stop:
            stop.setattr(hidden, "falls", lambda _: True)
            play.act(who, "The patrol.", "TIME | 1 minute", kind="travel", text=run["end"])
        assert scene().party["data"]["threat"]["search"] == item["id"] and not scene().city
        slip = "Stealth | fair | money | nobody | plain | to get the goods through"
        play.act(who, slip, "The patrol moves on.", "TIME | 1 minute", text="I slip behind the cart.")
        assert "threat" not in scene().party["data"] and cargo.watched(scene())
        comes = arrives
        play.act(who, "The gate.", "TIME | 1 minute", kind="travel", text=run["end"])
        if comes == 21:
            assert walls.barred(scene())
            play.act(who, "The morning.", "TIME | 1 minute", kind="gate")
        assert scene().party["data"]["threat"]["search"] == item["id"] and scene().city["title"] == run["end"]
        fell = fell_at_gate
        before = scene().actor["data"]["coin"]
        play.act(who, slip, "They search.", "TIME | 1 minute", text="I slip behind the cart.")
        if fell == 20:
            play.act(who, "The pay.", "TIME | 1 minute", text=f"Deliver {item['name']}")
            assert scene().actor["data"]["coin"] == before + item["data"]["worth"]
            assert {run["town"], run["end"]} <= set(scene().actor["data"]["friends_below"])
            assert world.thing(item["data"]["run"])["state"] == "kept"
        else:
            assert world.thing(item["id"])["state"] == "gone" and scene().actor["data"]["coin"] < before
            assert world.thing(item["data"]["run"])["state"] == "broken"
        assert not cargo.watched(scene()) and title in world.setting("runs")


def test_a_robber_wins_the_load_sells_it_and_is_hunted(play, monkeypatch):
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    monkeypatch.setattr(gm, "ENOUGH", 99)
    who, world = disciple(play, trial="sectless", coin=5000)
    scene = lambda: gm.Scene(world, who["party"], who["player"])
    prey = cargo.every("empire", "prey")["Beds for the Walk Home"]
    chosen = next(iter(wilds.meant(scene(), "I wait by the river road for a barge.")))
    die, choose = mortal.chance.randint, mortal.chance.choices
    with monkeypatch.context() as wait:
        wait.setattr(hidden, "falls", lambda _: True)
        wait.setattr(mortal.chance, "randint", lambda a, b: 20 if (a, b) == (1, 20) else die(a, b))
        wait.setattr(mortal.chance, "choices", lambda pool, *a, **kw: [prey] if prey in pool else choose(pool, *a, **kw))
        play.act(who, "A punt.", "TIME | 1 minute", kind="roam", text=chosen)
    guard = scene().party["data"]["prey"]["guard"]
    assert len(guard) == prey["many"] and "threat" not in scene().party["data"]
    play.act(who, "The blades come out.", f"FIGHT | {scene().actor['name']} | {prey['lead'][0]} | ambush")
    assert guard[0] in scene().party["data"]["fight"]["sides"][1]
    play.act(who, "They yield.", "TIME | 1 minute", kind="fight", text="")
    item, = cargo.loads(scene())
    assert item["data"]["worth"] == 100 * prey["worth"] and "prey" not in scene().party["data"]
    monkeypatch.setattr(danger, "HUNTS", 1)
    assert not danger.hunts(scene())
    monkeypatch.setattr(danger, "HUNTS", 0)
    town = next(town for town in ("Xiazhou", "Changping") if town != item["data"]["stolen"])
    with monkeypatch.context() as calm:
        calm.setattr(mind, "toward", lambda *_: 1)  # nobody they meet on the way there comes at them
        play.act(who, "The town.", "TIME | 1 minute", kind="travel", text=town)
    before = scene().actor["data"]["coin"]
    play.act(who, "Silver.", "TIME | 1 minute", text=f"Fence {item['name']}")
    assert not cargo.loads(scene()) and scene().actor["data"]["coin"] == before + 50 * prey["worth"]
    monkeypatch.setattr(danger, "HUNTS", 1)
    play.act(who, "Someone waits.", "TIME | 1 minute", kind="sleep")
    hunter = world.thing(scene().party["data"]["threat"]["who"])
    assert hunter["data"]["seeks"] <= world.now and fight.level(hunter) == prey["levels"][1]


def test_a_mortal_lets_one_cart_pass_and_takes_a_toll_on_the_next(play, monkeypatch):
    who, world = play.born(), play.game.world
    scene = lambda: gm.Scene(world, who["party"], who["player"])
    with world.saving():
        one = scene()
        one.actor["data"]["trial"] = "refused"
        one.keep()
    chosen = next(iter(wilds.meant(scene(), "I look for a merchant to rob.")))
    monkeypatch.setattr(hidden, "falls", lambda chance: chance in (1 / 3, 1 / 4))
    die = mortal.chance.randint
    monkeypatch.setattr(mortal.chance, "randint", lambda a, b: 20 if (a, b) == (1, 20) else die(a, b))
    play.act(who, "One cart.", "TIME | 1 minute", kind="roam", text=chosen)
    assert scene().actor["body"]["level"] == 0 and scene().party["data"]["prey"]
    play.act(who, "The cart goes by.", "TIME | 1 minute", "PASS", text="I let them pass.")
    assert "prey" not in scene().party["data"] and not cargo.loads(scene())
    play.act(who, "Another cart.", "TIME | 1 minute", kind="roam", text=chosen)
    prey = cargo.every("empire", "prey")[scene().party["data"]["prey"]["title"]]
    play.act(who, "Persuasion | fair | name | nobody | plain | to get a toll", "They leave half.", "TIME | 1 minute", "PART", text="I ask for a toll.")
    item, = cargo.loads(scene())
    assert item["data"]["worth"] == 50 * prey["worth"]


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
    play.act(who, "Somebody asks.", "TIME | 1 minute")
    assert "PrivateLook" in play.asked[-2]
    play.act(who, "It is settled.", "TIME | 1 minute", text="Yes, I promise.")
    assert world.setting(f"look {who['player']}")["answer"] == "Yes, I promise."


def test_an_odd_piece_of_news_can_be_followed_for_a_lifetime(play, monkeypatch):
    who, world = disciple(play)
    court = written_above(world)
    monkeypatch.setattr(gm, "ENOUGH", 99)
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
    play.act(who, "It falls.", "TIME | 1 minute")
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


def test_the_night_road_and_a_hidden_haven(play, monkeypatch):
    monkeypatch.setattr(gm, "ENOUGH", 99)
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: high)
    who, world = play.born(land="ocean"), play.game.world
    view = lambda: play.game.view(who["party"], who["player"])
    start = view()
    assert start["you"]["coin"] == 0 and len(start["you"]["items"]) == 2
    assert not any(town["title"] == "Fan Bay" for town in start["cities"])
    seen = play.act(who, "The boat goes out.", "TIME | 1 minute", kind="climb")
    assert seen["hour"] == 18
    for n in range(trial.EVENTS):
        seen = play.act(who, "The turn.", "The next mark.", "TIME | 1 minute", text="I pull on the oar.")
    assert seen["hour"] == 5 and seen["you"]["trial"] == "weighing"
    seen = play.ways(who, "Way of Air | You did it.\nWay of Water | You did it.")
    seen = play.act(who, "You wake.", "TIME | 1 hour", kind="vow", text=vow(seen, "Way of Air", seen["offer"]["ways"][0]["paths"][0], "option_a"))
    assert "Net Haven" in {row["name"] for row in seen["lanes"]}
    with world.saving():
        world.change(who["player"], data=world.thing(who["player"])["data"] | {"coin": 10000})
    sail = lambda title: play.act(who, "A sail.", "TIME | 1 minute", kind="travel", text=title)
    seen = sail("Kindly Bay")
    coin = seen["you"]["coin"]
    seen = play.act(who, "Lei Su shows you Fan Bay and hands over the boat.", "TIME | 5 minutes\nITEM | skiff | a prize | you", text="I collect the boat I won.")
    bay = lambda: next(town for town in view()["cities"] if town["title"] == "Fan Bay")
    assert all(way["blocked"] for way in bay()["ways"])
    seen = play.act(who, "She sings it twice.", "TIME | 5 minutes\nLANE | Fan Bay | you | pilot", text="I give Lei Su ninety gold taels and a place on the return boat.")
    assert seen["you"]["coin"] == coin - 9000 and [way["how"] for way in bay()["ways"] if not way["blocked"]] == [atlas.BOAT]
    assert {row["name"]: row["about"] for row in seen["lanes"]}["Fan Bay"] == lanes.every("ocean")["Fan Bay"]["Road"]
    for title, deed in (("Fan Bay", "I enter the fifth gap."), ("Net Haven", "I turn at the green sand.")):
        assert sail(title + atlas.BOAT)["stays"]
        seen = play.act(who, "SAFE", "A beach.", "TIME | 1 minute", text=deed)
        assert next(town["title"] for town in seen["cities"] if town["here"]) == title
    # A season turned at sea. Of the 100 GT gained, only what remained after fares and the pilot was income.
    net = coin - 9000
    care = round(.02 * sum(map(treasures.price, treasures.among(gm.Scene(world, who["party"]).items(who["player"])))))  # for what they have picked up
    assert seen["you"]["coin"] == net - 300 - round(net * .20) - care


def test_what_is_told_of_a_town_happens_there(play):
    who, world = play.born(land="ocean"), play.game.world
    scene, home = gm.Scene(world, who["party"], who["player"]), "Net Haven"
    found = [hidden.new(scene)["by"] for _ in range(30)]
    assert all(atlas.fits("ocean", by, {home}) for by in found) and any(home in by for by in found)
    met = [pace.drawn(world, "ocean", "Ro", "Lin", "The road", near={"Sternfield"})["text"] for _ in range(60)]
    assert all(atlas.fits("ocean", text, {"Sternfield"}) for text in met) and any("Sternfield" in text for text in met)
    assert not any("ditch" in text or "crossroads" in text for text in met)


def test_the_southern_ocean_opens_in_an_older_world(play, monkeypatch, tmp_path):
    folder = tmp_path / "before"
    folder.mkdir()
    with monkeypatch.context() as old:
        old.setattr(mortal, "LANDS", tuple(key for key in mortal.LANDS if key != "ocean"))
        play.game = table.Table(folder, Sheets(folder))
        begun()
        who, world = disciple(play)
        assert not world.named("Net Haven", "place") and world.setting("lived ocean") is None
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    play.game = table.Table(folder, world.bodies)
    begun()
    assert play.game.world.setting("lived ocean") == world.now // gm.DAY
    for land, to in (("empire", "ocean"), ("ocean", "empire")):
        seen = play.act(who, "Land ahead.", "TIME | 1 minute", "The voyage.", kind="cross", text=mortal.region(land)["crossings"][to]["title"])
        assert seen["region"]["key"] == to and seen["place"]["name"] == mortal.region(to)["start"]
    assert seen["you"]["trial"] == "disciple"


def test_a_bearer_buys_a_well_song_and_comes_home_by_another(play, monkeypatch):
    monkeypatch.setattr(gm, "ENOUGH", 99)
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: high)
    who, world = play.born(land="desert"), play.game.world
    view = lambda: play.game.view(who["party"], who["player"])
    assert view()["you"]["coin"] == 0 and len(view()["you"]["items"]) == 3
    assert "Rush Well" in world.thing(who["player"])["data"]["home"]
    charts(world, who, "desert")
    assert not any(town["title"] == "Ash Orchard" for town in view()["cities"])
    seen = play.act(who, "Two bearers.", "TIME | 1 minute", kind="climb")
    assert seen["hour"] == 18
    for _ in range(trial.EVENTS):
        seen = play.act(who, "We cross.", "The next bend.", "TIME | 1 minute", text="I squeeze her wrist and point away from the call.")
    assert seen["hour"] == 5 and seen["you"]["trial"] == "weighing"
    seen = play.ways(who, "Way of Air | You did it.\nWay of Water | You did it.")
    seen = play.act(who, "You wake.", "TIME | 1 hour", kind="vow", text=vow(seen, "Way of Air", seen["offer"]["ways"][0]["paths"][0], "option_a"))
    with world.saving():
        world.change(who["player"], data=world.thing(who["player"])["data"] | {"coin": 12000})
    go = lambda title: play.act(who, "The road.", "TIME | 1 minute", kind="travel", text=title)
    seen = go("Copper Shade" + atlas.CARAVAN)
    assert seen["place"]["name"] == "Copper Shade"
    coin = seen["you"]["coin"]
    seen = play.act(who, "Ramu sings the road to Ash Orchard.", "TIME | 5 minutes\nLANE | Ash Orchard | you | pilot", text="I pay Ramu nine gold and promise him a cutting.")
    assert seen["you"]["coin"] == coin - 900
    assert {row["name"]: row["about"] for row in seen["lanes"]}["Ash Orchard"] == lanes.every("desert")["Ash Orchard"]["Road"]
    orchard = next(town for town in seen["cities"] if town["title"] == "Ash Orchard")
    assert {way["how"] for way in orchard["ways"]} == {"", atlas.WALKS}
    for title, how, deed in (("Ash Orchard", atlas.WALKS, "I lie low and dig by the outer pear."), ("Tamar Well", "", "I lead the camel round the quiet side.")):
        assert go(title + how)["stays"]
        seen = play.act(who, "SAFE", "The well.", "TIME | 1 minute", text=deed)
        assert next(town["title"] for town in seen["cities"] if town["here"]) == title
        assert lanes.skins((scene := gm.Scene(world, who["party"])), scene.actor)["data"]["water"] == 1


def test_the_caravan_crosses_aras_in_an_older_world(play, monkeypatch, tmp_path):
    folder = tmp_path / "before"
    folder.mkdir()
    with monkeypatch.context() as old:
        old.setattr(mortal, "LANDS", mortal.LANDS[:-1])
        play.game = table.Table(folder, Sheets(folder))
        begun()
        who, world = disciple(play, land="steppe")
        assert not world.named("Tamar Well", "place") and world.setting("lived desert") is None
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    play.game = table.Table(folder, world.bodies)
    begun()
    world = play.game.world
    assert world.setting("lived desert") == world.now // gm.DAY
    for land, to in (("steppe", "desert"), ("desert", "jambudvipa")):
        title, start = mortal.region(land)["crossings"][to]["title"], world.now // gm.DAY
        shown = next(way["days"] for way in play.game.view(who["party"], who["player"])["crossings"] if way["title"] == title)
        seen = play.act(who, "A train.", "TIME | 1 minute", "A long road.", kind="cross", text=title)
        assert seen["region"]["key"] == to and seen["place"]["name"] == mortal.region(to)["start"]
        assert world.now // gm.DAY - start == shown >= atlas.days(atlas.over(land, to), atlas.TRAIN) >= 14
        assert seen["you"]["trial"] == "sectless" and world.thing(who["player"])["data"]["trial"] == "disciple"


def test_the_guard_at_seven_jars_is_one_of_the_dead(play, monkeypatch):
    monkeypatch.setattr(gm, "ENOUGH", 99)
    monkeypatch.setattr(days, "met", lambda rungs, many: [rungs[0]] * many)
    who, world = disciple(play, land="desert", coin=10000)
    town = atlas.towns("desert")
    assert {town[name]["house"] for name in powers.hosts("desert")} == {"Water Court", "Court of the Breach", "Court of Weights", "Court of the Vigil", "Court of Standards"}
    wall = walls.gate(atlas.seats("desert")["Seven Jars"])
    assert walls.shut(wall, 12 * gm.HOUR) and not walls.shut(wall, 18 * gm.HOUR)
    charts(world, who, "desert")
    seen = play.act(who, "The jars.", "TIME | 1 minute", kind="travel", text="Seven Jars" + atlas.CARAVAN)
    assert seen["place"]["name"] == "Seven Jars"
    seen = play.act(who, "A guard bars the stair.", "TIME | 1 minute\nFIGHT | you | the gate guard | bout", text="I ask the keeper to try me against his guard.")
    guard = world.thing(world.thing(who["party"])["data"]["fight"]["sides"][1][0])
    frame = body.frame(guard)
    assert frame["animal"] == "salted_dead" and frame["cl"] == fight.level(guard) > 0
    seen = play.act(who, "The guard drops the pole.", "TIME | 1 minute", kind="fight", text="")
    assert not seen["fight"] and guard["name"] in world.bodies.fights[-1][1]
    seen = play.act(who, "The skins are gone.", "TIME | 1 minute\nGONE | Water skins | stolen")
    scene = gm.Scene(world, who["party"])
    assert not lanes.skins(scene, scene.actor)
    far = atlas.days(atlas.away(scene, town["Eren"]), atlas.CAMEL)
    with world.saving():
        world.set("clock", (285 - far + 1) * gm.DAY + 18 * gm.HOUR)  # the wind through the bones at Long Dark
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: high)
    seen = play.act(who, "The wind calls.", "TIME | 1 minute", kind="travel", text="Eren")
    assert seen["stays"] and world.thing(who["party"])["data"]["passage"]["peril"]
    notes = [line["text"] for line in seen["lines"] if line["kind"] == "note"]
    assert world.now // gm.DAY == 285 and f"−{mortal.coins(atlas.FARE * far)} for the passage" in notes and f"−{far + 1} CC for water" in notes
    seen = play.act(who, "SAFE", "We turn away.", "TIME | 1 minute", text="I take his wrist, close the wax and point to the quiet side.")
    assert seen["place"]["name"] == "Eren" and not seen["stays"]


def seed_country(world, seed):
    """Draw the districts and their sites from the same seed when a test chooses its map."""
    from story import tangles
    world.seed, world.country = seed, {}
    world.set("country seed", seed)
    world.set("districts empire", tangles._lay(world, "empire", world.now // 1440))


def river_works(monkeypatch):
    from pathlib import Path
    from story import ages, vast
    place = vast.read(Path(__file__).with_name("vast") / "sluice.md")
    empire = ages.every("empire")
    monkeypatch.setitem(empire, "sluice", empire["sky"] | {"key": "sluice", "last": place["title"]})
    monkeypatch.setattr(vast, "every", lambda land: {place["title"]: place} if land == place["land"] else {})
    monkeypatch.setattr(gm, "ENOUGH", 200)
    return place


def test_the_vast_river_remembers_what_was_taken_and_who_worked_there(play, monkeypatch):
    from story import vast
    works = river_works(monkeypatch)
    who, world = disciple(play, coin=500)
    title = works["title"]
    assert not play.game.view(who["party"], who["player"])["vast"]["places"]
    heard = play.act(who, f"A ferryman tells of Ash Quay in {title}.", "TIME | 1 minute")
    assert len(heard["vast"]["places"][0]["entries"]) == 1

    def step(key):
        return play.act(who, "A barge passes.", "TIME | 1 minute", kind="vast", text=key)

    came = step(title)
    assert came["place"]["name"] == "Ash Quay" and len(came["vast"]["rooms"]) == 1
    assert works["rooms"]["Ash Quay"]["Under it"] not in str(came)
    assert came["vast"]["ways"][-1]["status"] == "held"
    step(vast.WORK)
    assert step(vast.WORK)["vast"]["ways"][-1]["status"] == "open"
    seen = step("Weigh House")
    assert seen["vast"]["ways"][1]["status"] == "shut"
    assert step("Copper Bath")["place"] == seen["place"]
    monkeypatch.setattr(mortal.chance, "randint", lambda a, b: 20 if (a, b) == (1, 20) else a)
    assert len(step(vast.TAKE)["you"]["items"]) == len(seen["you"]["items"]) + 1
    assert step("Ash Quay")["place"]["id"] == came["place"]["id"]
    assert "Ash Quay" in vast._state(world, works)["changes"]
    judge = play.game._judge
    monkeypatch.setattr(play.game, "_judge", lambda system, question, shape: "Rope Yard" if system == standing.TAKES and "climb down the rope" in question else judge(system, question, shape))
    yard = play.act(who, "The net sways.", "TIME | 1 minute", text="I climb down the rope.")
    assert yard["place"]["name"] == "Rope Yard" and yard["sits"]["hour"] == 2
    assert step(vast.WAIT)["vast"]["ways"][-1]["status"] == "open"
    assert step("Out by the ladder")["place"]["name"] == title
    before = vast._state(world, works)
    with world.saving():
        world.set("clock", world.now + atlas.SEASON * gm.DAY)
    again = step(title)
    after = vast._state(world, works)
    assert after["news"] and len(after["lost"]) > len(before["lost"])
    assert again["place"]["id"] == came["place"]["id"] and after["news"][-1] in play.asked[-2]


def test_vast_quarters_are_shared_but_not_the_map_or_a_guards_word(play, monkeypatch):
    from story import ages, vast
    works = river_works(monkeypatch)
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    title = works["title"]
    def enter(coin=500):
        who, world = disciple(play, coin=coin)
        with world.saving():
            hero = world.thing(who["player"])
            ages.lesson(hero, "empire", ages.every("empire")["sluice"])
            world.change(hero["id"], data=hero["data"])
        assert len(play.game.view(who["party"], who["player"])["vast"]["places"][0]["entries"]) == 3
        return who, world, act(who, title + " / 0")
    def act(who, key, kind="vast"):
        return play.act(who, "A boat rocks.", "TIME | 1 minute", kind=kind, text=key)
    a, world, quay = enter()
    b, _, other = enter()
    assert quay["place"] == other["place"]
    seen = act(a, "Pay for Weigh House")
    assert seen["place"]["name"] == "Weigh House" and len(seen["vast"]["rooms"]) == 2
    assert len(play.game.view(b["party"], b["player"])["vast"]["rooms"]) == 1
    friend = play.born("She looks up.", "TIME | 1 minute", party=a["party"])
    assert [room["name"] for room in play.game.view(a["party"], friend["player"])["vast"]["rooms"]] == ["Weigh House"]
    assert act(b, "Fight for Weigh House")["fight"]
    won = act(b, "", "fight")
    assert won["vast"]["ways"][-1]["status"] == "open"
    assert act(b, "Weigh House")["place"] == seen["place"]
    assert act(a, "Clay Mill")["place"]["name"] == "Clay Mill"
    assert play.game.view(b["party"], b["player"])["place"] == seen["place"]
    _, world, barred = enter(coin=1)
    assert barred["place"]["name"] == vast._district("empire", title)["town"] and not barred["vast"].get("rooms") and barred["clock"] != quay["clock"]


def test_the_flume_can_kill_a_weak_traveller(play, monkeypatch):
    from story import vast
    works = river_works(monkeypatch)
    who, world = disciple(play, stones={"empire": {"sluice": {"read": True}}}, coin=500)
    def step(key):
        return play.act(who, "Salt cuts to the bone.", "TIME | 1 minute", kind="vast", text=key)
    step(works["title"])
    step("Pay for Weigh House")
    step("Clay Mill")
    step(vast.WORK)
    ways = {way["to"]: way["how"] for way in step(vast.WORK)["vast"]["ways"]}
    assert works["rooms"]["Black Flume"]["See"] in ways["Black Flume"]
    monkeypatch.setattr(mortal.chance, "randint", lambda a, b: a if b == 20 else b)
    seen = step("Black Flume")
    assert seen["place"]["name"] == "Black Flume" and seen["you"]["state"] == "dead"





def test_a_town_buys_less_and_keeps_a_piece_for_a_year(play, monkeypatch):
    monkeypatch.setattr(gm, "ENOUGH", 99)  # nothing is folded in this story
    who, world = disciple(play, merit=100, coin=50000)
    scene = gm.Scene(world, who["party"], who["player"])
    with world.saving():
        foe = world.thing(world.add("person", "Old Gan", region="empire", place=scene.place["id"]))
        blades = [treasures.draw(random.Random(seed), 1, "weapon", luck=0) for seed in range(3)]
        keys = [treasures.lay(world, item, foe["id"], "empire") for item in blades]
        purse.beaten(scene, foe)
        for key in keys:
            scene.hand([], world.thing(key), scene.actor)
    last, sales = 100, []
    for item in blades:
        seen = play.act(who, "He counts.", "TIME | 1 minute", kind="sell", text=item["name"])
        sales.append(seen["standing"]["merit"] - last)
        last = seen["standing"]["merit"]
    assert sales[0] > sales[1] > sales[2] > 0
    name = next(row["name"] for row in seen["standing"]["shelf"] if row["cost"]["text"] == "200 merit")
    seen = play.act(who, "Under the counter.", "TIME | 1 minute", kind="aside", text=name)
    order, = seen["money"]["orders"]
    assert order["due"] == 160 and seen["standing"]["merit"] == last - 40
    with world.saving():
        world.set("clock", purse.SEASON - 1)
    seen = play.act(who, "Rain.", "TIME | 2 minutes")
    assert seen["you"]["coin"] == 50000  # nothing is taken out of a purse in the middle of a matter
    seen = play.act(who, "Morning.", "TIME | 1 minute", kind="sleep")
    assert 0 < seen["you"]["coin"] < 50000 and seen["money"]["orders"][0]["due"] == 160
    with world.saving():
        world.set("clock", 2 * purse.SEASON - 10)
    scene_is(play, who, 1)
    had, seen = seen["you"]["coin"], play.act(who, "The bunk is hers.", "Somebody sits down.", "AWAY | I stand up.", "TIME | 1 minute")
    assert seen["you"]["coin"] < had and f"more money than the {mortal.coins(seen['you']['coin'])} in the purse" in "".join(play.asked[-3:])  # what the next season costs is not offered to be spent
    seen = play.act(who, "One more tally.", "TIME | 1 minute", kind="instalment", text=f"{order['id']} 40")
    assert seen["money"]["orders"][0]["due"] == 120
    seen = play.act(who, "She hands it over.", "TIME | 1 minute", kind="instalment", text=str(order["id"]))
    assert not seen["money"]["orders"] and world.thing(order["id"])["holder"] == who["player"]
    scene = gm.Scene(world, who["party"], who["player"])
    one = scene.actor
    upkeep = sum(purse.bill(one, treasures.among(scene.items(one["id"])), False)[:2])
    saved = one["data"]["coin"]
    with world.saving():
        scene.on_coin([], one["name"], "+100 GT", "work")
        world.set("clock", world.now + 2 * purse.SEASON)
        scene.keep(True)
    assert world.thing(one["id"])["data"]["saved"] == saved + 8000 - 2 * upkeep


def test_idle_coin_brings_somebody_who_remembers(play, monkeypatch):
    who, world = disciple(play, coin=50000)
    scene = gm.Scene(world, who["party"], who["player"])
    monkeypatch.setattr(hidden, "falls", lambda chance: True)
    with world.saving():
        text, spot, more = pace._matter(scene, "", world.now)
        pace.begins(scene, more)
        scene.keep()
    cost = more["hand"]["cost"]
    assert 4900 <= cost <= 49000 // 3 and not purse.drawn(scene, world.now)
    seen = play.act(who, "She counts it.", "TIME | 1 minute", kind="claim", text="Pay")
    assert seen["you"]["coin"] == 50000 - cost and not seen["money"]["hand"]
    scene = gm.Scene(world, who["party"], who["player"])
    assert purse.drawn(scene, world.now + purse.SEASON)["returned"]


def test_a_hidden_vein_is_found_veiled_and_shared(play, monkeypatch):
    from story import veins
    monkeypatch.setattr(gm, "ENOUGH", 99)
    monkeypatch.setattr(wilds, "meets", lambda *_: "")
    monkeypatch.setattr(mind, "toward", lambda *_: 1)  # nobody they meet comes at them
    who, world = disciple(play, coin=5000, merit=60, attained={QI: 296})
    act = lambda kind, text: play.act(who, "Under the racks.", "TIME | 1 minute", kind=kind, text=text)
    title, flags = "The Dry Seam", "Spiritual Veiling Flags"
    assert act("buy", flags)["standing"]["merit"] == 10
    act("travel", "Xiazhou")
    assert title not in str(act("you", "Ask about signs of qi"))
    assert title not in str(act("you", "Follow the sign"))
    seen = act("you", "Follow the sign")
    assert seen["place"]["name"] == title
    card = lambda seen, title=title: next(one for one in seen["veins"] if one["title"] == title)
    seen = act("vein", "Plant " + flags)
    assert flags not in {item["name"] for item in seen["you"]["items"]} and card(seen)["veil"] == veins.FLAGS[1]
    seen = act("cultivate", "2 | ")
    assert gathered(seen) == 300 and card(seen)["hours"] == 38 and seen["sits"]["site"] == 1
    bonus = standing._bonus(gm.Scene(world, who["party"]).actor, QI)
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: 20 if high == 20 else low)
    seen = act("rise", f"mat | {Sheets.ARTS[3]}= |  |  |  |  |  |  | ")
    roll = next(line["data"] for line in reversed(seen["lines"]) if line["kind"] == "roll")
    assert roll["bonus"] == bonus + 1 and len(roll["dice"]) == 2 and seen["you"]["level"] == 2
    assert card(seen)["hours"] == 28
    for breach in (1, 2):
        act("travel", "Xiazhou")
        with world.saving():
            world.set("clock", world.now + days.SEASON * 1440)
        seen = act("travel", title)
        row = veins.state(world, title)
        assert row["trace"] and row["breaches"] == breach and bool(row.get("visitor")) == (breach == 2), row
        assert card(seen)["hours"] == 40
    visitor = row["visitor"]
    seen = act("vein", "Share it")
    assert visitor in veins.state(world, title)["friends"] and seen["sits"]["hour"] == 4
    bought = next(one for one in veins.every("empire").values() if one["kind"] == "hidden" and one["title"] != title)
    scene = gm.Scene(world, who["party"], who["player"])
    with world.saving():
        world.learns([who["player"]], wilds._place(scene, bought["title"], bought["about"], bought["at"], bought["by"], vein=True))
    seen = play.act(who, "Here it is.", f"GO | {bought['title']}\nTIME | 1 minute", text="I follow the route.")  # only its way was sold to them: nobody has laid hands on it yet
    assert seen["place"]["name"] == bought["title"] and card(seen, bought["title"])


def test_a_seat_at_a_held_vein_is_won_in_a_bout(play, monkeypatch):
    monkeypatch.setattr(gm, "ENOUGH", 99)  # nothing is folded in this story
    monkeypatch.setattr(table.Table, "_embed", lambda self, texts, patience=0: [[1.0] + [0.0] * 767] * len(texts))
    monkeypatch.setattr(wilds, "meets", lambda *_: "")
    monkeypatch.setattr(mind, "toward", lambda *_: 1)  # nobody they meet comes at them
    who, world = disciple(play, coin=5000)
    act = lambda kind, text: play.act(who, "On the cliff.", "TIME | 1 minute", kind=kind, text=text)
    seen = act("you", "I go to The Far Seat.")  # by way of Wanghai, days from here
    assert world.now > 1440 and "Wanghai" in play.asked[-2]
    assert seen["sits"]["hour"] == 1 and not seen["sits"]["site"] and "agreed or done yet" in play.asked[-2]
    act("travel", "Wanghai")
    seen = act("you", "I go to The Far Seat. Bout!")  # both halves of the sentence happen
    assert seen["fight"]["bout"] and seen["fight"]["names"][1] == "Lu Shan"
    seen = act("fight", "")
    assert not seen["fight"] and seen["sits"]["hour"] == 3 and seen["sits"]["site"] == 2
    monkeypatch.setattr(mortal.chance, "randint", lambda low, high: low)
    seen = act("cultivate", "2 | ")
    assert seen["you"]["marks"][0]["kind"] == "injury"


def test_a_night_at_an_inn_a_shop_and_a_roof_of_ones_own(play, monkeypatch):
    monkeypatch.setattr(gm, "ENOUGH", 99)
    monkeypatch.setattr(mind, "toward", lambda *_: 1)
    who, world = disciple(play, land="jambudvipa", coin=20000000)
    view = lambda: play.game.view(who["party"], who["player"])
    act = lambda text: play.act(who, "The door opens.", "TIME | 1 minute", kind="doorway", text=text)
    doors = view()["doors"]
    inn, shop, home = [next(row for row in doors if row["kind"] == kind) for kind in ("inns", "shops", "homes")]
    seen = act("visit | " + inn["name"])
    assert seen["place"]["name"] == inn["name"] and any(row["name"] == inn["person"] and row["here"] for row in seen["known"])
    cash = seen["you"]["coin"]
    seen = play.act(who, "Morning.", "TIME | 1 minute", kind="sleep", text="Common floor")
    assert 2 <= cash - seen["you"]["coin"] <= 5
    had = gathered(seen)
    assert gathered(play.act(who, "Morning.", "TIME | 1 minute", kind="sleep", text="Quiet chamber")) > had
    seen = act("visit | " + shop["name"])
    assert seen["place"]["name"] == shop["name"]
    posted = next(row for row in seen["standing"]["shelf"] if row["cost"]["can"])
    scene = gm.Scene(world, who["party"], who["player"])
    from story import inns
    assert inns.here(scene)["secret"] not in str(seen)
    cost = standing.shelved(scene, posted["name"])["worth"]
    before = seen["you"]["coin"]
    seen = play.act(who, "They wrap it.", "TIME | 1 minute", kind="buy", text=posted["name"])
    assert seen["you"]["coin"] == before - cost and posted["name"] in [item["name"] for item in seen["you"]["items"]]
    act("visit | " + home["name"])
    current = lambda seen: next(row for row in seen["doors"] if row["here"])
    lease = current(play.act(who, "They hand over the key.", "TIME | 1 minute", text=f"I rent {home['name']} from {home['seller']}."))
    assert "They have rented it for a season" in play.asked[-2]
    assert lease["mine"] and lease["days"] == 15
    owned = current(act("buy |"))
    assert not owned["days"] and len(owned["works"]) == 3
    work = owned["works"][0]
    seen = act("improve | " + work["name"])
    assert current(seen)["works"][0]["done"]
    assert play.act(who, "Morning.", "TIME | 1 minute", kind="sleep", text="")["you"]["coin"] == seen["you"]["coin"]
    cash = view()["you"]["coin"]
    seen = play.act(who, "YES", "Morning.", "TIME | 1 minute", text=f"I go to {inn['name']} and take a private room for the night. In the morning I go to {shop['name']}.")  # everything in it happens, one after the other
    told = play.asked[-2]
    assert seen["place"]["name"] == shop["name"] and seen["you"]["coin"] < cash and world.now % 1440 < 10 * 60 and told.index("a private room for") < told.index("steps into " + shop["name"])
    pill, sat = next(row["name"] for row in seen["standing"]["shelf"] if row["cost"]["can"]), seen["you"]["sat"]
    cash = act("visit | " + home["name"])["you"]["coin"]
    seen = play.act(who, "YES", "Evening.", "TIME | 1 minute", text=f"I go to {shop['name']}, buy {pill} and then I cultivate for two hours.")
    told = play.asked[-2][play.asked[-2].rindex("> "):]
    assert told.index("steps into " + shop["name"]) < told.index("bought") < told.index("cultivated for 2 hours") and seen["you"]["sat"] != sat
    act("visit | " + home["name"])
    with world.saving():
        world.change(who["player"], data=world.thing(who["player"])["data"] | {"coin": 5 * (cash - seen["you"]["coin"])})
    held = view()["you"]
    seen = play.act(who, "They name the price.", "TIME | 1 minute", text=f"I go to {shop['name']} and buy {pill}.")  # dear for them now, and they have not heard what it costs
    assert seen["you"]["coin"] == held["coin"] and "has not bought it yet" in play.asked[-2]
    new = play.born(land="jambudvipa")  # and somebody who still waits for the trial sells at the counter's price as well
    with world.saving():
        world.learns([new["player"]], coat := treasures.lay(world, treasures.draw(mortal.chance, 1, "wondrous"), new["player"], "jambudvipa"))
    coat, cash = world.thing(coat), world.thing(new["player"])["data"]["coin"]
    shop = next(row for row in play.game.view(new["party"], new["player"])["doors"] if row["kind"] == "shops")
    seen = play.act(new, "They weigh it.", "TIME | 1 minute", text=f"I go to {shop['name']} and Sell {coat['name']}.")
    assert treasures.price(coat) / 4 < seen["you"]["coin"] - cash < treasures.price(coat)


def test_a_written_sale_changes_hands_at_the_criers_price(play, monkeypatch):
    from story import sales
    who, world = disciple(play, land="jambudvipa", merit=50000)
    monkeypatch.setattr(mind, "toward", lambda *_: 1)
    day = comes(play, who, "sale")
    halls, bidders, lots = sales.read("jambudvipa")
    assert day["name"] in halls
    seen = play.act(who, "Lamps.", "TIME | 1 minute", kind="sale", text="")
    sale = world.thing(who["party"])["data"]["sale"]
    first = sale["lots"][0]
    assert first["opening"] == seen["great"]["asked"] and first["hidden"] not in str(seen)
    assert world.thing(first["rival"])["name"] in [row["name"] for row in bidders]
    seen = play.act(who, "Sold.", "TIME | 1 minute", kind="bid", text="50000")
    item = next(item for item in seen["you"]["items"] if item["name"] == first["name"])
    assert world.thing(item["id"])["hidden"] == first["hidden"] and seen["standing"]["merit"] <= 50000 - first["opening"]
    assert seen["great"]["number"] == 2






def test_four_days_north_then_a_job_and_a_bed(play, monkeypatch):
    from story import country
    who, world = disciple(play, coin=100)
    with world.saving():
        seed_country(world, 5)
    start = world.now
    near = play.act(who, "The gate is shut.", "TIME | 5 minutes", text="I go to the north gate and wait until it opens.")
    assert world.now == start + 5 and near["place"] == play.game.view(who["party"], who["player"])["place"]  # a gate is no march of a day
    with world.saving():
        world.set("clock", start)
    seen = play.act(who, "YES", "Smoke over the fields.", "TIME | 1 hour", text="I walk north for four days.")
    site = country.here(gm.Scene(world, who["party"], who["player"]))
    assert world.now == start + 4 * 1440 and site["souls"] and seen["country"]["signs"]
    assert site["title"] in play.asked[-2] and site["looks"] in play.asked[-2] and site["trouble"] in play.asked[-2]
    assert seen["country"]["sleep"] and "help" in seen["country"]["actions"]
    monkeypatch.setattr(mortal.chance, "randint", lambda a,b: b)
    paid = play.act(who, "They pay at dusk.", "COIN | you | +10 CC", kind="local", text="help")
    assert "help" not in paid["country"]["actions"] and paid["you"]["coin"] == 110
    bought = play.act(who, "A purchase.", "TIME | 1 minute", kind="local", text="buy")
    assert "buy" not in bought["country"]["actions"] and len(bought["you"]["items"]) == len(paid["you"]["items"]) + 1
    again = play.act(who, "Daybreak.", "TIME | 1 hour", kind="sleep")
    assert again["place"] == paid["place"] and world.now > start + 4 * 1440 + 240
    with world.saving():
        place = country.changes(world, "empire", *site["site"], {"burnt": True})
    assert place["id"] == seen["place"]["id"] and not country.here(gm.Scene(world, who["party"], who["player"]))["souls"]
    assert all(not world.thing(person)["place"] for person in place["data"]["residents"])


def test_country_is_made_again_from_the_same_world_and_both_sides_share_a_tie(play, tmp_path):
    from story import country
    from story.world import World
    who, world = disciple(play)
    at = atlas.spot(gm.Scene(world, who["party"], who["player"]))
    around = lambda world: country.near(world, "empire", at, 90)
    first = around(world)
    assert first and not world.one("SELECT 1 FROM thing WHERE json_type(data,'$.site')='array'")
    other = World(tmp_path / "another")
    other.set("clock", world.now)
    assert [s["at"] for s in first] != [s["at"] for s in around(other)]
    again = World(world.folder)
    assert around(again) == first
    by = {tuple(one["site"]): one for one in first}
    left, right = next((a, b) for a in first if (b := by.get(tuple(a["ties"][0]["site"]))) and b["ties"][0]["site"] == a["site"])
    assert left["ties"][0]["tie"] == right["ties"][0]["tie"]
    other.db.close()
    again.db.close()


def test_the_third_sign_and_the_way_down(play, monkeypatch):
    from story import ages, country, walking, vast
    who, world = disciple(play)
    scene = gm.Scene(world, who["party"], who["player"])
    signs = {}
    for one in country.near(world, "empire", atlas.spot(scene), 250):
        layer = one["ages"][0]
        if ages.every("empire")[layer["key"]]["last"] not in vast.every("empire"):
            continue
        same = signs.setdefault((layer["key"], layer["sign"]), [])
        same.append(one)
        if len(same) == 3:
            break
    monkeypatch.setattr(mortal.chance, "randint", lambda a,b: b)
    with world.saving():
        for visit, one in enumerate(same):
            walking.visit(scene, [], one)
            assert ages.known(scene.actor, "empire", layer["key"]) == (visit == 2)
        scene.keep()
    start = world.now
    seen = play.act(who, "A stair.", "TIME | 2 hours", kind="local", text="search 0")
    assert [place["title"] for place in seen["vast"]["places"]] == [ages.every("empire")[layer["key"]]["last"]]
    assert world.now == start + 60 and layer["name"] in {row["name"] for row in seen["country"]["stones"]}
    road = next(road for road in seen["roads"] if not road["days"] and road["level"] == "?")
    seen = play.act(who, "Down the steps.", "TIME | 1 hour", kind="errand", text=road["title"])
    assert seen["place"]["name"] == road["title"] and world.thing(who["player"])["data"]["errand"]["level"] == layer["level"]
    prize = world.thing(who["player"])["data"]["errand"]["find"]
    play.act(who, "The first passage.", "TIME | 1 hour")
    play.act(who, "The last turn.", "TIME | 1 hour")
    seen = play.act(who, "Out of the dark.", "The way closes.", "TIME | 1 hour")
    assert world.thing(prize)["holder"] == who["player"] and "shut" in world.setting("found")[road["title"]]
    assert "search 0" not in seen["country"]["actions"] and all(one["title"] != road["title"] for one in seen["roads"])
    scene, start = gm.Scene(world, who["party"], who["player"]), world.now
    far, last = max((country.km("empire", atlas.spot(scene), one["at"]), one["site"]) for one in same)
    title = next(name for name, key in walking.known(scene).items() if key == last)
    assert far > atlas.FOOT
    seen = play.act(who, "YES", "The same roofs.", "TIME | 1 minute", text=f"I walk back to {title}.")  # whoever has been there finds it again
    assert seen["place"]["name"] == title and round((world.now - start) / 1440) == -(-far // atlas.FOOT)


def test_the_lock_keepers_second_list_leads_to_the_store(play):
    from story import country, tangles, walking
    from story.world import DAY
    who, world = disciple(play)
    title = "Bread That Coughs"
    with world.saving():
        seed_country(world, 13)
        d = tangles.districts(world, "empire")[title]
        scene = gm.Scene(world, who["party"], who["player"])
        lock = country._one(world, "empire", tuple(d["seats"]["lock"]))
        walking.visit(scene, [], lock)
        scene.keep()
    tale = tangles.book("empire")[title]
    slots = tangles._slots(world, "empire", d, tale)
    page = scene.page(None)
    assert tale["signs"]["lock"][0][0] in page and tale["truth"][d["truth"]].format(**slots) in page
    assert all(text.format(**slots) not in page for i, text in enumerate(tale["truth"]) if i != d["truth"])
    ji = world.named("Ji Lan", "person", near=scene.place["id"])
    assert ji["place"] == scene.place["id"] and ji["data"]["age"] == 48
    assert not play.game.view(who["party"], who["player"])["country"]["findings"]
    view = play.act(who, "Ji dives for her slate and shows you the weight Wen sold.", "TIME | 20 minutes\nTANGLE | 1 | 1", text="I ask Ji about the second weight.")
    assert "end" not in tangles.districts(world, "empire")[title]
    line, = view["country"]["findings"]
    assert line["ways"] == [d["seats"]["granary"], d["seats"]["shrine"]]
    notes = world.thing(who["player"])["data"]["stones"]["empire"][lock["ages"][0]["key"]]
    assert line in notes["findings"] and lock["site"] in notes[str(lock["ages"][0]["sign"])]
    way = next(s for s in view["country"]["around"] if s["name"] == slots["granary"])
    view = play.act(who, "Daylight comes through the floor.", "TIME | 1 minute", kind="walk", text=way["key"])
    assert view["place"]["name"] == slots["granary"]
    view = play.act(who, "The sale tallies prop up a false bottom.", "TIME | 1 hour\nTANGLE | 1 | 0", text="I search beneath the boards.")
    assert len(view["country"]["findings"]) == 2 and ji["hidden"] not in json.dumps(view)
    play.act(who, "Both officers sign. You take the son's place. The last of the dust is out and the boats go through.", "TIME | 2 hours\nTANGLE | 0 | 1", text="I take the pledge.")
    all_ = tangles.districts(world, "empire")
    assert all_[title]["end"] == 0 and all_[d["next"]]["since"] == world.now // DAY
    assert powers.ties(world, "empire")[powers._pair(d["home"], d["foe"])] == "friend"
    with world.saving():
        world.set("clock", world.now + atlas.SEASON * atlas.YEAR * DAY)
        tangles.go_on(world, scene.land, world.now // DAY)
    assert all(country._one(world, "empire", tuple(site))["aftermath"] == tale["ends"][0][2] for site in d["seats"].values())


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
    assert not world.one("SELECT 1 FROM thing WHERE json_type(data,'$.site')='array'")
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
        a.save([["TANGLE", "1", "0"]], [])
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
        b.save([["TANGLE", "0", "2"]], [])
        assert "end" not in tangles.districts(world, "empire")[title]
        b.save([["TANGLE", "0", "3"]], [])
        a.save([["TANGLE", "0", "1"]], [])
        ended = tangles.districts(world, "empire")[title]
        assert ended["end"] == 2 and ended["by"] == right["player"]


def test_a_night_walk_from_the_well_and_two_sleeps_in_the_open(play, monkeypatch):
    from story import lanes, tangles
    who, world = disciple(play, land="desert", coin=30)
    monkeypatch.setattr(gm, "ENOUGH", 99)
    with world.saving():
        world.seed, world.country = 13, {}
        world.set("country seed", world.seed)
        world.set("districts desert", tangles._lay(world, "desert", world.now // gm.DAY))
        world.set("clock", world.now // gm.DAY * gm.DAY + 12 * gm.HOUR)
    start = world.now
    scene = lambda: gm.Scene(world, who["party"], who["player"])
    seen = play.act(who, "YES", "They reach a hollow.", "TIME | 1 minute", text="I walk southwest for one day.")
    assert world.now == start + 14 * gm.HOUR and seen["you"]["coin"] == 28
    assert scene().place["data"]["camp"] and lanes.skins(scene(), scene().actor)["data"]["water"] == 1
    play.act(who, "Morning.", "TIME | 1 minute", kind="sleep")
    assert not lanes.skins(scene(), scene().actor) and not scene().actor["data"].get("worn")
    play.act(who, "A dry mouth.", "TIME | 1 minute", kind="sleep")
    assert scene().actor["data"]["worn"] == 1 and scene().actor["data"]["coin"] == 28
