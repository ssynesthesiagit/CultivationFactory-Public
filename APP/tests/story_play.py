from concurrent.futures import Future
import random
import re
import threading
import pytest
from combat import aspect_versions
from creation.forging import PIECES
from creation.ways import Ways
from story import nearby, arts, atlas, beasts, body, calling, cores, creeds, danger, dao, days, delves, eyes, fight, gm, ground, heights, hidden, insight, lives, meets, models, mortal, mysteries, own, pace, pictures, powers, realm, sagas, sect, slip, table, treasures, trial, webs


QI = "Qi Cultivation"  # the path that everybody walks here who wakes


class Sheets:
    """Stands in for the game's own character sheets, which need the whole game around them."""
    ARTS = ["ASH_TAL_ASHEN_BURIAL", "ASH_TAL_CINDER_BURST", "ASH_TAL_CREMATION_PRISON", "ASH_TAL_RUINOUS_ASH"]
    HOME = {"id": "HOME", "name": "What home taught", "way": "Way of Air", "aspect": "tianxia.aspect.air", "art": "AIR_BASE_WIND_LASH", "arts": dict.fromkeys(dao.PATHS, ARTS), "trains": dict.fromkeys(dao.PATHS, []), "asks": dict.fromkeys(dao.PATHS, [])}

    VERSIONS = [{"id": "version.air.breath_bound_scripture", "group": "Way of Air", "name": "Breath-Bound Scripture", "line": "Hold your breath."},
                {"id": "version.water.salt_bitter_scripture", "group": "Way of Water", "name": "Salt-Bitter Scripture", "line": "Water burns wounds."},
                {"id": "version.water.mercy_rain_scripture", "group": "Way of Water", "name": "Mercy-Rain Scripture", "line": "Water heals."}]

    def __init__(self, folder):
        self.ways = Ways(folder / "ways")
        self.deleted, self.kept, self.rose, self.fights, self.borne, self.goes, self.brings, self.written, self.cores = (), {}, [], [], {}, {"won": 0}, {}, [], {}

    def offer(self, background, ways, trained=()):
        return {"homes": [self.HOME], "ways": {way: {path: {"arts": self.ARTS, "firsts": dict.fromkeys(self.ARTS, []), "trains": [], "homes": ["HOME"]} for path in dao.PATHS} for way in ways}, "asks": dict.fromkeys(dao.PATHS, {})}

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
        return {"tianxia.talent.air.cutting_wind_cutting": [], "tianxia.talent.air.clear_the_air_flowing_step": []}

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
        pass  # sheets go by name here, and somebody living may have the same name

    def drawn(self, one):
        return None  # the player has painted nobody

    def bears(self, one, items):
        self.borne[one["name"]], one["data"]["bears"], self.cores[one["name"]] = [item["name"] for item in items], {}, one["data"].get("core", {}).get("id")

    # Fights: how the next one goes is set by the test

    def prepare_dungeon(self, plan):
        pass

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

    def there(self, match):
        return match not in self.deleted

    def over(self, match):
        return False

    def by_hand(self, match):
        return self.hands

    def plays(self, match, hands):
        self.hands -= {*map(self.actor, hands)}
        return not self.hands

    def fought(self, sides, match):
        """``goes``: the side that wins and, by name, what somebody has left. Of the others, those who lost are down, and whoever stands by has changed nothing."""
        ends = {one["id"]: {"on": number if number < 2 else None, "hp": 5 * (self.goes["won"] in (number, None)), "full": 5, "left": {"Qi": 0}, "dice": None, "uses": {}, "pieces": {}, "page": {}, **self.goes.get(one["name"], {})} for number, side in enumerate(sides) for one in side}
        return {"won": self.goes["won"], "rounds": 3, "story": self.goes.get("story", "ROUND 1\nKuang Ren:\n  Iron Palm."), "each": ends}


LEFT, GOES_ON = pace.left, powers.goes_on


def begun(*names):
    """What a table does by itself, when it opens and after a passage, is over: it writes into the world, and draws from the same luck."""
    for thread in threading.enumerate():
        if any(name in thread.name for name in names or ("_wake",)):
            thread.join()


@pytest.fixture
def play(tmp_path, monkeypatch):
    return make_play(tmp_path, monkeypatch)


def make_play(tmp_path, monkeypatch):
    """A table whose game master answers from a script: passages, with optional new details in free play."""
    script, prompts, chosen, passages = [], [], [], []

    def ask(model, system, talk, on_text=None, **_):
        if chosen and system not in (gm.PLAYER, eyes.TELLS):  # everybody there has the same choices
            chosen.clear()
            script.pop(0)
        coming = str((script or [""])[0]).split(" ")[0]  # choices are scripted only where a test looks at them
        offer = coming in gm.OFFERS and script[0].split("\n", 1)[0].count("|") == 1  # PLACE also names a new landmark
        if _.get("tells"):
            passages.append("\n".join(talk))
        if system.startswith(gm.RECORDS.splitlines()[0]) and (not script or offer):
            prompts.append("\n".join(talk))
            return script.pop(1) if len(script) > 1 else "NONE"
        if system == gm.PLAYER:
            if offer:
                chosen.append(script[0])
                prompts.append("\n".join(talk))
                on_text(script[0])
                return script[0]
            return ""
        if system == eyes.TELLS:
            name, _, words = talk[-1].split("\n")[1].partition(" writes: ")
            return f"{name} asks who you are." if "ask her who" in words else f"{name} waves."
        if system == calling.PICK and coming != "Way":
            return "\n".join(f"{name} | It is yours." for name in re.findall(r"^(Way of .+?) \(", talk[-1], re.M)[:calling.MANY])
        for judge, said, otherwise in ((delves.END, "A B C D E", "NONE"), (delves.HOW, "Athletics", "Survival PLAIN"), (trial.BESIDE, "Zou", "NOBODY"), (lives.FALL, "YES", "NO"), (creeds.ARGUE, "ARGUE", "NO"), (creeds.DEED, "YES", "NO"),
                                       (webs.DEED, "YES", "NO"), (webs.NOTE, "I", "I remember the sight."), (heights.MANNER, "MORTAL WEAKER SHOW", "NO"), (pictures.JUDGE, "PICTURE", "NO"), (fight.JUDGE, "BLOWS", "NO"), (fight.LOOKS, "YES", "NO"), (fight.ABLE, "YES", "NO"), (realm.JUDGE, "OWNED PAID MET", "TURNED"), (beasts.EASED, "BREAKS SUITS", "NO"), (calling.ANSWERED, "ASK", "ANSWER"), (trial.JUDGE, "THROUGH GAMBLE REST STILL OUT", "THROUGH | strength | I gain another stretch."), (danger.JUDGE, "Athletics Stealth Constitution Persuasion Insight Cultivation", "NO"), (danger.GETS, "NO YES", "YES"), (fight.KILLED, "YES", "NO"), (dao.JUDGE, " ".join(dao.WAYS), "NONE"), (dao.HOLDS, "CARRIED", "HOLLOW"), (sect.FITS, "FITS AGAINST", "NEITHER"),
                                       (gm.DISCOVERY, "FIND OPEN", "NONE"), (treasures.USED, "Nine-Breath Minor", "NOTHING"),
                                       (insight.NAMES, "Cold", "Two Stones in the Sleeve"), (cores.GAVE, "YES", "NO"), (gm.DEED, "DONE KNOT KIN FED LANE MARKET HELPED PEER BREACH LEFT TANGLE SAGA", "NONE")):
            if system == judge and coming not in said.split():
                return otherwise
        if system == treasures.SEARCHES and not (script and f'"{script[0]}"' in _["shape"]):
            return "NO"
        if system == nearby.INTENT:
            if script and callable(script[0]):
                return script.pop(0)(system, talk[-1], _["shape"])
            if "\nTALK 0:" in talk[-1] and ("I ask her" in talk[-1] or "I wake her." in talk[-1]):
                return "TALK 0"
            if script and script[0] == "YES" and (friend := re.search(r"\n(APPROACH \d+):", talk[-1])):
                script.pop(0)
                return friend[1]
            if coming and coming.isupper() and coming.isalpha() and re.search(rf"^{coming} \d+", str(script[0])) and f"\n{coming} " in talk[-1]:
                prompts.append(talk[-1])
                return script.pop(0)
            if coming and f'"{coming}"' in _["shape"]:
                return script.pop(0)
            if "\nDATE:" in talk[-1]:
                return "DATE"
            if coming == "BEGINS" and "\nBEGIN:" in talk[-1]:
                script.pop(0)
                return "BEGIN"
            for command in ("SLEEP", "SIT", "MARCH"):
                if f"\n{command}:" in talk[-1] and script and script[0] == "YES":
                    script.pop(0)
                    return command
            does = talk[-1].rpartition("What they do: ")[2].splitlines()[0]
            for number, label in named_entries(talk[-1]):
                if label == "Afternoon class" and ("class" in does or "afternoon" in does) and "morning" not in does:
                    return number
                if label == "Common morning lesson" and ("morning" in does or "lesson" in does):
                    return number
                if label.removesuffix(atlas.WALKS).lower() in does.lower():
                    return number
            return "STORY"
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
    monkeypatch.setattr(table.Table, "_embed", no_embedding)
    monkeypatch.setattr(ground, "laid", lambda place, *_: {"ground": {"place": "meadow", "lights": "few", "name": place["name"]}})
    monkeypatch.setattr(days, "begin", lambda world, land: (world.set("clock", 16 * 60), world.set("lived empire", -1), [world.set(f"great {each}", 9999) for each in mortal.LANDS]))  # the first afternoon, nothing before it, and no land has a great beast
    monkeypatch.setattr(hidden, "falls", lambda chance: False)  # nor does anybody stumble on anything
    monkeypatch.setattr(mysteries, "BEGINS", 0)  # and nothing happens that nobody can explain
    monkeypatch.setattr(powers, "goes_on", lambda *_: None)  # and the powerful leave each other alone
    monkeypatch.setattr(sagas, "go_on", lambda *_: None)  # no long story shuts a gate
    monkeypatch.setattr(pace, "left", lambda *_: 99)  # a matter comes to its end only where a test wants it to

    class Play:
        game = table.Table(tmp_path, Sheets(tmp_path))
        game._token = lambda *_: None  # no card at this table
        asked, left, tellings = prompts, script, passages

        def born(self, *answers, party=None, past=None, land="empire"):
            return self._run(answers or ("A gate.", *["A cart."] * bool(past)), lambda: self.game.begin(slip.drawn(self.game.world, land), party, past))

        def act(self, who, *answers, kind="you", text="I act."):
            self._run(answers, lambda: self.game.play(who["party"], who["player"], text, kind))
            return self.game.view(who["party"], who["player"])

        def engage(self, who, sides, passage, text="I join the fight."):
            return self.act(who, "BLOWS", sides, passage, text=text)

        def stage(self, who, *records):
            """Set up a known game state, independently of the storyteller."""
            scene = gm.Scene(self.game.world, who["party"], who["player"])
            with self.game.world.saving():
                marks = scene.write([list(row) for row in records])
                self.game._marks(who["party"], marks, who["player"])
                self.game._keep(scene, True)
            if "fight" in scene.party["data"]:
                self.game._prepare(scene)
            return scene

        def join(self, who, other):
            """Follow a traveller from the party where the last move left us."""
            here = self.game.world.thing(who["player"])["data"]["party"]
            assert here != other["party"]
            self._run(("I follow.",), lambda: self.game.play(here, who["player"], str(other["player"]), "join"))
            who["party"] = self.game.world.thing(who["player"])["data"]["party"]
            assert who["party"] == other["party"]

        def ways(self, who, *picks):
            """The last answer in the lesson, after which the Ways come."""
            with self.game.world.saving():
                self.game.world.change(who["player"], data={**self.game.world.thing(who["player"])["data"], "answered": len(calling.QUESTIONS) - 1})
            return self.act(who, *picks, "They come to you.", text="I want to mend things.")

        def _run(self, answers, start):
            script.extend(answers)
            out = start()
            begun("(play)")  # whoever begins a tale together with others comes after them
            with self.game.changed:
                self.game.changed.wait_for(lambda: not any(one["busy"] for one in self.game.live.values()))
            begun("_turn", "_goes")
            self.game.away.submit(lambda: None).result()  # what is fought where no player is has been fought as well
            with self.game.world.turn:
                if chosen:
                    chosen.clear()
                    script.pop(0)
                assert not script, f"the turn asked fewer times than expected: {[one.get('error') for one in self.game.live.values()]}, left {script[:3]}"
            return out

    begun()
    return Play()


def vow(seen, way, path, option, said=""):
    """What the page sends when somebody has chosen how they wake, and perhaps said what they know about themselves."""
    this = next(one for one in seen["offer"]["ways"] if one["name"] == way)
    first = next(iter(this["opens"][path]["firsts"]))
    second = next(art for art in this["opens"][path]["arts"] if art != first)
    return " | ".join((way, path, this["scriptures"][path][0]["id"], option, this["opens"][path]["homes"][0], first, second, said))


def scene_is(play, who, left):
    """How many moves the matter before the player still has."""
    party = play.game.world.thing(who["party"])
    with play.game.world.saving():
        play.game.world.change(party["id"], data={**party["data"], "scene": left})


def unthreatened(world, who):
    """Whoever would use force has lost interest."""
    world.change(who["party"], data={key: value for key, value in world.thing(who["party"])["data"].items() if key != "threat"})


def gathered(seen):
    """The attainment points of somebody on their only path, as the player sees them."""
    return seen["standing"]["paths"][0]["attained"]


def disciple(play, aspect="Way of Air", learned=(), land="empire", party=None, **data):
    """Somebody who has passed the trial, on the first morning, alone or beside others."""
    who, world = play.born(*("She looks up.",) * bool(party), land=land, party=party), play.game.world
    one = world.thing(who["player"])
    one["data"] |= {"trial": "disciple", "path": "Qi Cultivation", "aspect": aspect, "hurt": 0, "house": sect.enters(world), **data}
    one["data"]["saved"] = one["data"]["coin"]  # the purse they started with, before earning anything
    with world.saving():
        world.change(who["player"], data=one["data"] | {"project": world.bodies.build(one, learned)})
    play.stage(who, ("GO", mortal.region(land)["standing"]["disciple"]["mat"]))
    play.act(who, "The dormitory.", text="I sit for five minutes.")
    return who, world


def charts(world, who, land):
    with world.saving():
        world.learns([who["player"]], treasures.lay(world, treasures.made({"kind": "map", "land": land}), who["player"], land))


def comes(play, who, what):
    """The morning of the next such day."""
    world = play.game.world
    day = next(day for day in range(world.now // 1440 + 1, 999) if days.great(day * 1440) == what)
    with world.saving():
        world.set("clock", day * 1440 + 9 * 60)
    return play.act(who, "Rain.")["great"]


def seed_country(world, seed):
    """Draw the districts and their sites from the same seed when a test chooses its map."""
    from story import tangles
    world.seed, world.country = seed, {}
    world.set("country seed", seed)
    world.set("districts empire", tangles._lay(world, "empire", world.now // 1440))

def selected(source, scene, words, ask):
    """Exercise one set of entries with the same choices a real turn uses."""
    return nearby.choose(scene, words, ask, source.entries(scene, words))

def spoken_price(item):
    """Read the price off the player's shelf in the words the teller should have."""
    coins = {"GT": "gold", "ST": "silver", "CC": "copper"}
    words = " ".join(coins.get(part, part) for part in item["cost"]["text"].split())
    return f"{item['name']} ({words})"


def named_entries(question):
    return re.findall(r"^(\d+): ([^·\n]+?)(?= ·|$)", question, re.M)


def pick(name):
    return lambda _, question, shape: next((code for code, label in named_entries(question) if label == name), "STORY")
