"""The running game: whose turn it is, what is being written right now, and the housekeeping between turns."""
from __future__ import annotations

import base64
from collections import Counter
from concurrent.futures import Future, ThreadPoolExecutor, wait
from contextlib import contextmanager
from functools import lru_cache
import io
import json
from pathlib import Path
import threading
import traceback

from combat.busy import busy
from PIL import Image

from . import afar, arena, arts, atlas, bands, beasts, bets, book, calling, cargo, caves, cores, courses, creeds, crossing, danger, dao, days, delves, doors, eyes, families, feasts, fight, folds, forbidden, forming, fresh, friends, games, gm, great, ground, groves, halls, heaven, heights, herbs, hidden, houses, inns, journal, jungle, lanes, lessons, libraries, lives, manuals, meets, mind, models, mortal, mysteries, own, pace, papers, peoples, pictures, powers, purse, realm, roads, roots, sagas, scars, sect, slip, slips, souls, springs, standing, stones, tales, tongues, treasures, trial, vast, veins, voice, walkers, walking, walls, war, webs, wilds, writing
from .world import DAY, GONE, HOUR, SPAN, World, clock_label, counted, listed, named, tale

# Turns with something of their own to do in a town, without a spring or a sight on the side
SMALL = ("attend", "contact", "feast", "game", "livelihood", "paper", "walker")

# What the game itself has settled before a passage of this kind is told, so that no record may count it again. USES: what pills and charms are left
SETTLED = {
    "livelihood": ["TIME", "REST", "COIN", "GO"],
    "paper": ["ITEM", "GONE", "COIN", "TIME"],
    "game": ["GO", "COIN", "ITEM", "GONE", "REST", "FIGHT"],
    "contact": ["ITEM", "GONE", "COIN", "PROMISE"],
    "attend": ["TIME", "COIN"],
    "cargo": ["GO", "TIME", "REST", "ITEM", "GONE", "COIN", "PROMISE", "DONE"],
    "course": ["GO", "TIME", "REST", "COIN", "FEELS", "PROMISE", "DONE"],
    "homework": ["TIME", "REST", "COIN", "PROMISE", "DONE"],
    "rest": ["TIME", "REST", "HEAL"],
    "cultivate": ["TIME", "REST", "HEAL", "GO", "COIN"],
    **dict.fromkeys(("visit", "doorway"), ["TIME", "GO", "COIN", "ITEM", "GONE"]),
    "sleep": ["TIME", "REST", "HEAL", "GO", "COIN"],
    "gate": ["TIME", "REST", "HEAL", "GO"],
    "open": ["TIME", "REST", "COIN", "GO"],
    "local": ["TIME", "REST", "ITEM", "GO", "COIN"],
    "delve": ["GO", "TIME", "REST", "ITEM", "COIN"],
    "depth": ["GO", "TIME", "REST", "ITEM", "COIN"],
    "errand": ["GO"],
    "peace": ["GO"],
    "grove": ["GO", "HEAL"],
    "vein": ["GO", "TIME", "REST", "COIN", "GONE", "FIGHT"],
    "trail": ["GO", "TIME", "COIN"],
    "challenge": ["FIGHT", "GO", "TIME", "REST"],
    "leave": ["GO", "FEELS"],
    "linger": ["FIGHT", "HEAL", "ITEM", "GONE", "COIN"],
    "again": ["GO", "HEAL"],
    "join": ["COIN", "GO"],
    "part": ["COIN"],
    "search": ["ITEM", "COIN", "FEELS", "GONE"],
    "fight": ["TIME", "FIGHT", "COIN", "HEAL", "REST", "GONE", "FEELS", "EVENT", "USES"],
    "vow": ["TIME", "REST", "COIN", "GO", "ITEM"],
    "lesson": ["TIME", "REST", "GO", "HEAL", "FIGHT"],
    **dict.fromkeys(("practise", "train", "taught", "learn"), ["TIME", "REST", "HEAL"]),
    "ponder": ["TIME", "REST"],
    "tongue": ["TIME", "REST", "GO", "COIN", "ITEM", "GONE"],
    "library": ["GO", "TIME", "REST", "HEAL", "COIN", "ITEM", "GONE", "PROMISE", "DONE", "FEELS"],
    "seek": ["TIME", "REST", "GO", "ITEM", "COIN"],
    **dict.fromkeys(("examine", "mend"), ["TIME", "REST", "COIN"]),
    **dict.fromkeys(("scribe", "copy", "donate", "givebook"), ["TIME", "REST", "COIN", "ITEM", "GONE"]),
    **dict.fromkeys(("pill", "forge"), ["TIME", "REST", "COIN"]),
    **dict.fromkeys(("ready", "name"), ["TIME", "REST", "COIN"]),
    "treat": ["TIME", "REST", "HEAL"],
    **dict.fromkeys(("chore", "hearing", "pupil", "petition", "quit"), ["TIME", "REST", "GO", "COIN", "HEAL"]),
    "market": ["TIME", "REST", "GO", "COIN", "ITEM", "GONE"],
    "homeward": ["TIME", "REST", "GO", "FIGHT"],
    **dict.fromkeys(("buy", "aside", "wish", "instalment", "smith", "dues", "claim"), ["TIME", "REST", "COIN", "ITEM", "GONE"]),
    **dict.fromkeys(("bouts", "sale", "bid", "sell", "war", "yard", "stone", "cut", "deal", "hall", "sign", "cave", "door"), ["TIME", "REST", "GO", "ITEM", "GONE", "COIN"]),
    **dict.fromkeys(("trace", "accuse", "side"), ["TIME", "REST", "GO", "COIN"]),
    "study": ["TIME", "REST", "GO", "COIN"],
    "rise": ["TIME", "REST", "GO", "COIN", "HEAL"],
    "settle": ["TIME", "REST", "HEAL"],
    **dict.fromkeys(("walk", "cross", "travel", "steer", "camp", "fathom", "track", "roam", "gather", "vast"), ["TIME", "REST", "GO", "COIN"]),
    "eat": ["TIME", "REST", "HEAL"],
    **dict.fromkeys(("hide", "unearth", "inscribe", "tablet"), ["TIME", "REST", "GO", "ITEM", "GONE", "COIN"])}
ROOM = {"lesson": "40 to 70 words", **dict.fromkeys(("cross", "travel", "roam", "cave", "accuse"), "110 to 160 words")}

COMES = """({name} has come over from {left} to {place}, to {there}, {known}. Describe where {name} arrives and how {there} looks. Only their appearance and words spoken here are public. {name} knows nothing of the others' business.{fights})"""

ENDS = {"bouts": days.won, "killing": days.struck, "war": war.decided, "clash": powers.fought, "hunt": beasts.hunted}  # what becomes of a fight where no player was
GOES = ("climb", "part", "join")  # with these somebody leaves the others or comes to them
APART = ("ask", "look")  # with these the story stands still
RESTS = ("sleep", "cultivate")
LEADS_ON = ("travel", "visit", "doorway", "vein", "buy", "sell", *RESTS)  # after these, the rest of what the player has said can happen
WAKING = threading.Lock()  # a new page is read once: the first world reads it, and the others take it over
READS, REMEMBERS = 8, 600  # as many texts at a time get their meaning, and as many meanings are kept at hand


def ordeal(one: dict):
    """Whose rules hold while the character is being tried: the sect's trial, or Heaven's."""
    return None if one["state"] == "dead" else trial if one["data"]["trial"] == "climbing" else realm if "storm" in one["data"] else None


class Table:
    """One world and whoever plays in it. The first one lies in the story's own folder, the others under ``worlds``."""
    def __init__(self, folder: Path, bodies, number: int = 0):
        self.number, self.world = number, World(folder / "worlds" / str(number) if number else folder)
        self.world.bodies = bodies  # the character sheets of whoever has awakened
        self.world.fresh = fresh.Shelf(folder)  # what has never happened in any of them
        self.folder = folder
        self.live: dict[int, dict] = {}  # party -> what the browser should show of the turn being played
        self.changed, self.reading = threading.Condition(), threading.RLock()
        self.seated, self.next = set(), Counter()  # the parties whose passages are being told or written down, and how many of a party wait to say what they do next
        self.tailor, self.made = ThreadPoolExecutor(1), {}  # sheets for whoever is about to fight, one after the other, and the ground they fight on: person or place -> what it adds to them
        self.meant: dict[str, list[float]] = {}
        self.friends = ThreadPoolExecutor(1)  # model players take turns after the humans
        self.pen = ThreadPoolExecutor(1)  # events that are written while the story is read
        self.arena, self.booked = ThreadPoolExecutor(8), {}  # fights that go on while the story is read: party -> who against whom -> how it goes
        self.away = ThreadPoolExecutor(1)  # and those where no player is
        self.world.shelve(book.pages())
        self._begun()
        for land in mortal.LANDS:
            for house in (land, *(house for house in houses.every(land) if self.world.named(mortal.region(house)["sect"], "place"))):
                roads.settle(self.world, house)
            visited = {self.world.town(one["place"]) for one in self.world.things("kind='player' AND region=? AND state=''", land)}
            for place in self.world.things("kind='place' AND region=? AND place IS NULL", land):
                if place["id"] in visited or "keeper" in place["data"]:
                    roads.settle_city(self.world, land, place["name"])
        threading.Thread(target=self._wake, daemon=True).start()
        for turn in (self.world.setting("playing") or {}).values():  # the game was stopped in the middle of these turns
            self.play(self._party(turn[0]), *turn)

    def _begun(self) -> None:
        """What is true in this world alone: its reign, the day it begins, and one answer to each mystery in the world book, drawn once and kept."""
        world, land, truths = self.world, mortal.region(mortal.LANDS[0]), self.world.setting("truths") or {}
        with world.saving():
            if not world.setting("clock"):
                days.begin(world, land)
                world.set("began", world.now // DAY)
            elif world.setting("began") is None:  # from when no world kept the day it began
                world.set("began", 0)
            for told in world.setting("matters") or []:  # from when every world had its own list
                world.fresh.unheard([told[:fresh.NAME]])
            world.db.execute("DELETE FROM setting WHERE key='matters'")
            world.db.execute("UPDATE setting SET key=key||' empire' WHERE key IN ('lived','spirits')")  # from when there was one land
            world.db.execute("UPDATE thing SET name='The Last Hitching Post' WHERE kind='place' AND name='Foot of the Grass Stair'")
            world.db.execute("UPDATE thing SET data=json_set(data,'$.sect',region) WHERE kind='player' AND json_extract(data,'$.sect') IS NULL")
            world.db.execute("UPDATE thing SET data=json_set(data,'$.heat',json_object((SELECT region FROM thing AS party WHERE party.id=json_extract(thing.data,'$.party')),json_extract(data,'$.heat'))) WHERE kind='player' AND json_type(data,'$.heat')='integer'")
            world.db.execute("UPDATE thing SET data=json_set(json_remove(data,'$.spent'),'$.attained',json_object(coalesce(json_extract(data,'$.path'),'Qi Cultivation'),coalesce(json_extract(data,'$.attained'),0))) WHERE kind='player' AND 'integer' IN (json_type(data,'$.attained'),json_type(data,'$.spent'))")  # from when nobody walked two paths
            world.db.execute("INSERT INTO words(text,ref) SELECT name||'. '||json_extract(data,'$.wants'),'w'||id FROM thing WHERE json_type(data,'$.wants')='text' AND 'w'||id NOT IN (SELECT ref FROM words)")  # from when nobody's business could be found by itself
            if world.things("kind='player'"):  # from when one was chosen for all worlds
                self._keeps_master()
            if world.setting("crews") is None:
                for camp in world.things("kind='place' AND json_extract(data,'$.band') IS NOT NULL"):
                    wilds.settles(world, camp["region"], camp["id"], bands.every(camp["region"])[camp["data"]["band"]])
            if not world.thing(self.number * SPAN):
                world.db.execute("INSERT INTO thing(id,kind,name) VALUES(?,'world',?)", (self.number * SPAN, land["reigns"][self.number % len(land["reigns"])]))
            world.db.execute("UPDATE line SET data=json_set(json_remove(data,'$.who','$.choices','$.ways'),'$.offers',json_object(json_extract(data,'$.who')||'',json_object('choices',json_extract(data,'$.choices'),'ways',json_extract(data,'$.ways')))) WHERE kind='gm' AND json_type(data,'$.choices')='array'")  # from when only one of them had anything to choose
            world.db.execute("UPDATE line SET data=json_set(coalesce(data,'{}'),'$.eyes',json('{}')) WHERE kind='gm' AND json_type(data,'$.eyes') IS NULL AND id-1 IN (SELECT id FROM line WHERE kind='note' AND text LIKE '% comes to %')")  # and when everybody read who a newcomer was
            came = "FROM line WHERE party=json_extract(thing.data,'$.party') AND kind='note' AND text LIKE thing.name||' comes to %'"
            world.db.execute(f"UPDATE thing SET data=json_set(data,'$.since',(SELECT min(id)-1 {came})) WHERE kind='player' AND json_type(data,'$.since') IS NULL AND EXISTS (SELECT 1 {came})")
            world.set("truths", {page: " ".join(map(mortal.chance.choice, blocks)) for page, blocks in book.mysteries().items()} | truths)

    # Which model runs the game

    def model(self) -> dict:
        return models.chosen(self.folder, self.world.setting("master"))

    def _keeps_master(self) -> None:
        """A world that has no game master of its own keeps the one that new worlds begin with, whoever is chosen for those later."""
        if not self.world.setting("master") and (name := models.starting(self.folder)):
            self.world.set("master", name)

    # Beginning

    def begin(self, life: dict, party_id: int | None = None, past_id: int | None = None, face: dict | None = None) -> dict:
        """Bring a drawn mortal into the world, alone or beside another character. ``past_id`` is the dead one whose soul wakes in them."""
        world, old = self.world, past_id and self.world.thing(past_id)
        with world.saving():
            others = gm.Scene(world, party_id).living if party_id else []
            if not old and (friend := next((one for one in others if one["data"].get("school", 0) > world.now // DAY), None)):
                life = {**life, "start": "school", "sect": friend["data"]["sect"]}
            land, way = mortal.region(life["sect"]), None
            stands = {"trial": "waiting"}
            if life["start"] == "school":
                stands = self._school(party_id) | {"reason": life["place"]}
            elif life["start"] == "road":  # they have woken long ago, without a sect
                way = mortal.chance.choice(list(book.errands(land["key"], "ways").values()))
                stands = {"trial": "weighing", "road": True, "way": way["title"], "climb": {"from": 0}, "lived": dict(zip(mortal.chance.sample(list(dao.WAYS), 2), (2, 1)))}
            elif life["start"] == "town":  # they have no power, want no sect, and look for such a way
                stands = {"trial": "refused", "against": life["against"], "climb": {"from": 0}}
            if guest := next((one["data"] for one in others if "bank" in one["data"]), None):  # whoever joins a guest inside the red thread came in the same way, for the same hosts
                stands |= {key: guest[key] for key in ("bank", "cord") if key in guest}
            if land["house"] != land["key"]:  # the house comes into the world with the first who go there
                roads.settle(world, land["house"])
            routes, ruins = lanes.every(land["key"]), world.setting("ruins", [])
            cities = {name: city for name, city in atlas.read(land["key"], "cities").items() if name not in ruins and "Hidden" not in routes.get(name, {})}
            spot = mortal.chance.choice([*mortal.outside(land) * bool(way), *cities]) if life["start"] in ("road", "town") else land["start"]  # whoever is free to go anywhere may be anywhere
            start = roads.there(world, land["key"], atlas.called(land["key"], spot)) if spot in cities else world.named(spot, "place")
            if party_id:  # they were not there, and have read nothing of it
                stands["since"] = world.upto(party_id)
            party_id, who = self._born(life, land["house"], {**stands, **(souls.carried(world, old) if old else {})}, start, party_id)
            if face:
                self.face(who, face)
            if old:
                souls.cross(world, old, who)
        opened = world.one("SELECT 1 FROM line WHERE party=? LIMIT 1", party_id)
        there = " and ".join(one["name"] for one in others)
        if old:
            opening = self._unheard("wakings", life["region"]).format(name=life["name"]) + (f" {there} is in the room, a stranger until now." if there else "")
        elif way:
            opening = f"{way['title']}, at {way['place']}, with {way['who']}. {way['about']} What they had not been told: {mortal.chance.choice(way['wrongs'])}"
        elif opened:
            opening = f"{life['name']} notices {there}, a stranger until now: how {there} looks and what {there} is busy with, never what {there} says or thinks."
        elif life["start"] == "town":
            lead = standing.board(gm.Scene(world, party_id, who))[0]
            opening = f"{lead['title']}, at {lead['place']}{', with ' * bool(lead['who'])}{lead['who']}. {lead['about']}"
        else:
            opening = life["place"] if life["start"] == "school" else ""
        self.play(party_id, who, opening, kind="open")
        return {"party": party_id, "player": who}

    def face(self, player: int, face: dict | None) -> None:
        """The picture and token that the player has given their character, or none again. Until they wake they have no sheet, and it waits beside the pictures."""
        folder = self.world.folder / "pictures"
        folder.mkdir(exist_ok=True)
        picture, waiting = folder / f"{player}.jpg", folder / f"{player}.json"
        data = self.world.thing(player)["data"]
        if face:
            raw = base64.b64decode(face["picture"].split(",")[-1])
            Image.open(io.BytesIO(raw)).convert("RGB").save(picture, quality=90)
            data.update(looks=face["look"], token_circle=face["circle"])
            if "project" in data:
                self._on_sheet(data["project"], face)
            else:
                waiting.write_text(json.dumps(face))
        else:
            picture.unlink(missing_ok=True)
            waiting.unlink(missing_ok=True)
            data.pop("looks", None)
            data.pop("token_circle", None)
            if project := data.get("project"):
                table = self.world.bodies.table
                table.delete_picture(project)
                table.delete_token(project)
                table.buttons.save_token_look(project, "")
        self.world.change(player, data=data)

    def _on_sheet(self, project: str, face: dict) -> None:
        """The same picture and token for the sheet, and with it for every fight."""
        table = self.world.bodies.table
        table.save_picture(project, face["picture"])
        table.save_token(project, face["token"], face["circle"])
        table.buttons.save_token_look(project, face["look"])

    def _born(self, life: dict, house: str, stands: dict, start: dict, party_id: int | None) -> tuple[int, int]:
        """Put somebody into the world with what they bring from home, into this party or into one of their own."""
        world = self.world
        self._keeps_master()  # the empty world is made before anyone picks a game master on the front page
        party_id = party_id or world.add("party", life["name"], place=start["id"], region=life["region"], data={"last": world.now})
        place = world.thing(party_id)["place"]
        data = {key: value for key, value in life.items() if key not in ("name", "equipment", "keepsake", "start", "against", "place", "signs")}
        who = world.add("player", life["name"], f"{life['background']} of {life['age']}, from {life['home']}.", place=place, region=life["region"], data={**data, "party": party_id, "sect": house, **stands})
        for item in life["equipment"]:
            world.learns([who], world.add("item", item, holder=who, region=life["region"]))
        world.learns([who], treasures.lay(world, treasures.made({"kind": "wondrous", "item_name": life["keepsake"]["name"]}), who, life["region"]))
        if life.get("born", {}).get("people") == peoples.SKINS:
            world.learns([who], world.add("item", *peoples.SKIN, holder=who, region=life["region"]))
        world.learns([who], place)
        return party_id, who

    def _school(self, party_id: int | None) -> dict:
        """The evening of admission, with the day of the first lesson marked on the slip."""
        world = self.world
        if not party_id and not 18 <= world.now % DAY // HOUR < 21:
            world.set("clock", world.now + gm.minutes("until the next evening", world.now))
        return {"trial": "weighing", "school": world.now // DAY + 1}

    def prepared(self, key: str) -> dict:
        """Begin a prepared beginning (tales.py): friends in one party, who woke and were taken in the day before, on their first morning."""
        world, party_id, heroes = self.world, None, {}
        with world.saving():
            tale = tales.take(world, self.folder, key)
            land = mortal.region(tale["land"])
            roads.settle(world, land["house"])
            for hero in tale["heroes"]:
                life = tales.life(hero, slip.drawn(world, land["house"], hero["background"]))
                party_id, heroes[hero["name"]] = self._born(life, land["house"], self._school(party_id), world.named(land["start"], "place"), party_id)
                scene = gm.Scene(world, party_id, heroes[hero["name"]])
                self._vow(party_id, scene, hero["vow"], hero["wants"])
                scene.keep()
            world.set("clock", world.now + gm.minutes("until the next morning", world.now))
            tales.settles(world, tale, heroes, land["key"])
            first, *others = heroes.values()
            scene = gm.Scene(world, party_id, first)
            pace.begins(scene, tale["opening"])
            world.change(party_id, data=scene.party["data"])
        self.play(party_id, first, tale["opening"]["text"], kind="open")
        for one in others:  # each of them has a life of their own behind them, and it is told when the one before has begun
            threading.Thread(target=self.play, args=(party_id, one, tale["opening"]["text"], "open"), daemon=True).start()
        return {"party": party_id, "player": first}

    def _unheard(self, kind: str, region: str) -> str:
        """One of the land's ways for a story to open that nobody has seen yet, as long as there is one."""
        every = mortal.region(region)[kind]
        return self.world.fresh.unheard(every) or mortal.chance.choice(every)

    def delete(self, player_id: int) -> None:
        """The player is done with this character, who is gone from the world. What they did in it stays."""
        with self._seat(self.world.thing(player_id)["data"]["party"]), self.world.turn, self.world.saving():
            if "errand" in (data := self.world.thing(player_id)["data"]):
                scene = gm.Scene(self.world, data["party"], player_id)
                standing.alone(scene, scene.actor)
                scene.keep()
            self.world.change(player_id, state="gone")
            self.world.bodies.end(self.world.thing(player_id))

    # A turn

    def play(self, party_id: int, player_id: int, text: str, kind: str = "you") -> None:
        """Start a turn. It finishes on its own even if the browser is closed."""
        with self.changed:
            if kind != "open" and (live := self.live.get(party_id) or {}).get("busy") and live["who"] == player_id:
                raise ValueError("The game master is still answering.")
            self.next[party_id] += 1  # whoever comes to others walks in when the passage being told has ended, and what a friend does comes next too
            self.changed.wait_for(lambda: not self._telling(self._party(player_id)))
            self.next[party_id] -= 1
            party_id = self._party(player_id)
            if kind not in ("open", *APART, "fight", *GOES):
                if name := fight.others(scene := gm.Scene(self.world, party_id, player_id)):
                    raise ValueError(f"{name} has a fight before them, and that comes first.")
                if fight.helpless(scene) and kind not in ("you", "rest", "sleep"):
                    raise ValueError("You lie there beaten, and all that you can do is speak.")
            self._takes(party_id, player_id, games.public(self.world.thing(party_id)["data"], player_id, text) if kind == "you" else text, kind)
        with self.world.saving():
            self._playing(player_id, [player_id, text, kind])
        goes = kind in GOES or kind == "you" and any(named(friend["name"], text) for friend in self._near(gm.Scene(self.world, party_id, player_id)))
        threading.Thread(target=self._goes if goes else self._turn, args=(party_id, player_id, text, kind), daemon=True).start()

    def _party(self, player_id: int) -> int:
        """Whom a player is with right now. When a friend's passage is written down, the friend may have gone somewhere else with it."""
        return self.world.thing(player_id)["data"]["party"]

    @contextmanager
    def _seat(self, *parties: int):
        """The passages of a party come one after the other. Those of others who play in the same world come at the same time, wherever they are."""
        with self.changed:
            self.changed.wait_for(lambda: self.seated.isdisjoint(parties))
            self.seated |= {*parties}
        try:
            yield
        finally:
            with self.changed:
                self.seated -= {*parties}
                self.changed.notify_all()

    def _telling(self, party_id: int) -> bool:
        """Until everybody there has read the passage."""
        live = self.live.get(party_id) or {}
        return live.get("busy", False) or bool(live.get("eyes"))

    def _takes(self, party_id: int, player_id: int, text: str, kind: str) -> None:
        """Everybody there sees from here on that this turn is being played. ``eyes`` are those who have not read the last passage yet."""
        self.live[party_id] = {"busy": True, "eyes": [], "who": player_id, "you": text if kind in ("you", "ask") else "", "kind": kind, "text": "", "rolls": [], "turn": self._tick(party_id)}
        self.changed.notify_all()

    @busy()
    def _goes(self, party_id: int, player_id: int, text: str, kind: str) -> None:
        """Whoever leaves the others or comes to them, by a button or in their own words, goes as soon as what was done last is written down, and their turn is played where they are then."""
        world = self.world
        try:
            with self._seat(party_id), world.turn:
                self._record(party_id, self.model())
                party_id = self._party(player_id)
                friend = int(text) if kind == "join" else self._sought(party_id, player_id, text) if kind == "you" else None
            with self._seat(party_id, *([world.thing(friend)["data"]["party"]] if friend else [])), world.turn, world.saving():
                there = self._beside(party_id, player_id, friend) if friend else party_id if kind == "you" else self._apart(party_id, player_id, kind == "climb")
                if kind == "you" and friend:
                    self._comes(there, player_id, friend)
        except Exception as problem:
            return self._failed(player_id, problem)
        if there != party_id:
            with self.changed:
                self._show(party_id, busy=False)
                self.changed.wait_for(lambda: not self._telling(there))
                self._takes(there, player_id, text, kind)
        self._turn(there, player_id, text, kind)

    def _apart(self, party_id: int, player_id: int, climb: bool = False) -> int:
        """The trial is taken alone. Whoever leaves companions behind goes on as a party of one, with the story so far."""
        world, scene = self.world, gm.Scene(self.world, party_id, player_id)
        if len(scene.living) == 1:
            return party_id
        with world.saving():
            if climb:
                bell = scene.actor["data"].get("bell", pace.at_bell(scene))
                for friend in scene.living:
                    if friend["data"]["trial"] in ("waiting", "refused"):
                        friend["data"]["bell"] = bell
                        world.change(friend["id"], data=friend["data"])
                self._line(party_id, "note", None, "The bell is struck. You can still take the trial.", {"type": "trial"})
            told = self._leaves(scene, "goes on alone")
            alone = world.add("party", scene.actor["name"], place=scene.place["id"], region=scene.party["region"], data={"last": world.now, "before": told, **({"returning": scene.party["data"]["returning"]} if delves.here(scene) else {})})
            world.change(player_id, data={**scene.actor["data"], "before": told, "since": 0, "party": alone})
        return alone

    def _beside(self, party_id: int, player_id: int, friend_id: int) -> int:
        """Whoever goes over to another player's character goes on in that one's party, and in the story that is told there."""
        world, friend = self.world, self.world.thing(friend_id)
        there = friend["data"]["party"]
        if there != party_id:
            scene = gm.Scene(world, party_id, player_id)
            with world.saving():
                told = self._leaves(scene, "leaves")
                world.change(player_id, data={**scene.actor["data"], "before": told, "since": world.upto(there), "party": there})
        return there

    def _sought(self, party_id: int, player_id: int, words: str) -> int | None:
        """The other player's character whom somebody goes to in their own words."""
        return next((one["id"] for one in self._near(gm.Scene(self.world, party_id, player_id)) if pace.seeks(one, words, self._judge)), None)

    def _comes(self, party_id: int, player_id: int, friend: int) -> None:
        """They are there before their words are played."""
        scene = gm.Scene(self.world, party_id, player_id)
        self._line(party_id, "note", None, f"{scene.actor['name']} comes to {listed(pace.others(scene))}", {"type": "go"})
        scene.party["data"]["untold"] = [*scene.party["data"].get("untold", []), ["join", self._join(party_id, scene, str(friend))]]
        scene.keep()

    def _leaves(self, scene: gm.Scene, how: str) -> list[list[int]]:
        """Somebody goes on without the others, who read of it, and turns their back on what they were in the middle of. Returns what has been told of them until now, stretch by stretch."""
        one, data = scene.actor, scene.actor["data"]
        self._marks(data["party"], great.leaves(scene, len(scene.living) > 1))
        scene.keep()
        return [*data.get("before", []), [data["party"], data.get("since", -1), self._line(data["party"], "note", None, f"{one['name']} {how}", {"type": "go"}) - 1]]

    def _keep(self, scene, due=False) -> None:
        """Wherever a move actually leads, the people who did not make it stay at their old place."""
        world, party = self.world, scene.party
        if scene.place["id"] != party["place"] and len(scene.living) > 1:
            stay = pace.others(scene)
            old = world.thing(party["place"])
            left = {"last": scene.listening}
            if (waiting := great.waits(scene)) and waiting["id"] != scene.actor["id"]:
                left["fight"] = party["data"].pop("fight")
            here = world.add("party", stay[0]["name"], place=old["id"], region=old["region"], data=left)
            for one in stay:
                data = one["data"]
                before = [*data.get("before", []), [party["id"], data.get("since", -1), world.upto(party["id"])]]
                world.change(one["id"], data={**data, "before": before, "party": here, "since": 0})
            scene.living = scene.players = [scene.actor]
            self._line(here, "note", None, f"{scene.actor['name']} leaves.", {"type": "go"})
        scene.keep(due)

    def _playing(self, player_id: int, turn: list | None = None) -> None:
        """Keep the turn being played, so that a restart of the game goes on with it."""
        others = {key: one for key, one in (self.world.setting("playing") or {}).items() if one[0] != player_id}
        self.world.set("playing", others | ({str(player_id): turn} if turn and turn[2] in ("open", "you", "ask", "join", "part") else {}))

    def _failed(self, player_id: int, problem: Exception, lost: str = "") -> None:
        """The browser gets its text back and the reason, and the log says where it happened."""
        traceback.print_exception(problem)
        with self.world.saving():
            self._playing(player_id)
        self._show(self._party(player_id), busy=False, error=self._reason(problem), lost=lost)

    def _tick(self, party_id: int) -> int:
        return (self.live.get(party_id) or {}).get("turn", 0) + 1

    def _show(self, party_id: int, **now) -> None:
        with self.changed:
            self.live.setdefault(party_id, {"busy": False}).update(now, turn=self._tick(party_id))
            self.changed.notify_all()

    def wait(self, party_id: int, player_id: int, seen: int, seconds: float = 3) -> dict:
        """The turn being played, as soon as it differs from what the browser has seen. The wait is short because a stopping game waits for it too."""
        with self.changed:
            self.changed.wait_for(lambda: (self.live.get(party_id) or {}).get("turn", 0) != seen, seconds)
            return self._now(party_id, player_id)

    def _now(self, party_id: int, player_id: int) -> dict:
        """The turn being played, as one of those who are there sees it. What a friend does is told to them when it has happened."""
        live = {"busy": False, "turn": 0, "eyes": [], **(self.live.get(party_id) or {})}
        waits = player_id in live.pop("eyes")
        return live if live.get("who", player_id) == player_id else {**live, "busy": live["busy"] or waits, "you": "", "text": "", "rolls": [], "error": "", "lost": ""}

    @busy()  # an update of the game waits for it
    def _turn(self, party_id: int, player_id: int, text: str, kind: str) -> None:
        world = self.world
        with self._seat(party_id), world.turn:
            model = self.model()
            try:
                self._keep_sheets()
                self._record(party_id, model)  # only if the last passage could not be recorded
                if (there := self._party(player_id)) != party_id:
                    return threading.Thread(target=self._turn, args=(there, player_id, text, kind), daemon=True).start()
                scene = gm.Scene(world, party_id, player_id)
                if kind not in (*APART, "vow"):
                    scene.actor["data"].pop("awakened", None)  # the first thing they do
                if kind == "you" and pace.SKIP.fullmatch(text.strip(" .!")) and pace.free(scene):
                    kind = "skip"
                if kind == "skip" and not pace.free(scene):
                    return self._show(party_id, busy=False)
                if (held := {"fight": "fight", "bid": "sale", "homeward": "market"}.get(kind)) and held not in scene.party["data"]:
                    return self._show(party_id, busy=False)  # it was over by the time that the last passage, a friend's perhaps, had been written down
                if "passage" in scene.party["data"] and kind not in ("look", "ask"):
                    if kind != "you":
                        return self._show(party_id, busy=False)
                    kind = "steer"
                market = "market" in scene.party["data"]
                if market and kind not in (*danger.STAYS, "buy", "sell", "aside", "instalment", "homeward"):
                    kind, text = "homeward", ""
                learns = scene.actor["data"]["trial"] in ("weighing", "offered") and (lambda system, question, shape: self._says(model, system, [question], heat=0.3, shape=shape))
                said, typed, meant = text, kind == "you", kind == "you" and (("lesson", calling.hears(scene, text, self._judge, learns)) if learns else fight.looks(scene, text, self._judge))
                if meant:
                    kind, text = meant
                deep, within = standing.deep(scene), vast.here(scene) or delves.here(scene)
                if deep and kind in ("look", "rest") and not fight.helpless(scene):
                    kind, text = "you", "I look around." if kind == "look" else "I sit down and rest."
                if not deep and kind == "you" and gm.LOOKS.fullmatch(text.strip(" .!?")):
                    kind = "look"
                if delves.here(scene) and kind == "look":
                    kind, text = "delve", delves.LOOK
                if kind == "you" and delves.here(scene) and not ordeal(scene.actor) and not scene.actor["data"].get("dying"):
                    meant = pace.sleeps(scene, text, self._judge) or pace.meditates(scene, text, self._judge) or delves.meant(scene, text, self._judge)
                    if meant:
                        kind, text = meant
                if kind == "fight" and not (text := self._board(scene, text)):
                    return self._show(party_id, busy=False)
                plan = [said]  # what the player's words are still to do
                dropped = None if kind in (*APART, "fight") or fight.others(scene) or great.waits(scene) else scene.party["data"].pop("fight", None)
                great.waited(scene)
                threat = danger.presses(scene, dropped)
                if kind == "delve" and text == delves.BACK and not dropped:
                    scene.party["data"].pop("threat", None)
                    threat = None
                missed = None
                if threat and kind not in danger.STAYS:  # they get away first, and then do what they wanted
                    if kind == "travel" and lanes.every(scene.land["key"]) and lanes.follows(scene.land["key"], atlas.how(text)[1]):
                        threat = threat | {"road": atlas.how(text)[0]}
                    turns = danger.AWAY.format(foe=world.thing(threat["who"])["name"])
                    roll, blows = danger.leaves(scene, threat, turns, self._judge)
                    if roll and not roll["passed"]:
                        kind, text, missed, meant = "you", turns, (roll, blows), None
                    else:
                        with world.saving():
                            if roll:
                                self._line(party_id, "roll", player_id, roll["text"], roll)
                                danger.booked(scene, roll)
                            scene.party["data"].setdefault("untold", []).append(["away", f"> {scene.actor['name']}: {turns}" + f"\n({roll['text']})" * bool(roll)])
                            scene.keep()
                        threat = None
                free = kind == "you" and not ordeal(scene.actor) and not scene.actor["data"].get("dying")
                if free and not threat and vast.here(scene):
                    meant = self._next(scene, plan, [], lambda scene, said: standing._means(said, self._judge, vast.meant(scene, said)))
                if free and not threat and forbidden.inside(scene):
                    meant = pace.meditates(scene, text, self._judge) or forbidden.meant(scene, text, self._judge)
                if free and not threat and market:
                    meant = standing.meant(scene, text, self._judge, {})
                if threat and free and not deep and (guides := wilds.guides(scene, text)):
                    meant = standing.meant(scene, text, self._judge, guides)
                found = tales.reached(scene, text, self._judge) if free and not (market or deep or within or threat) else ""
                if free and not (market or deep or within or threat or found or great.busy(scene)) and (teacher := tales.afternoon(scene, text, self._judge)):
                    meant = "course", teacher
                if free and not (meant or market or deep or within or threat or found):
                    meant = next(filter(None, (kind.meant(scene, text, self._judge) for kind in (games, feasts, lives, papers, walkers, webs, lessons, walking))), None)
                meant = meant or not (market or deep or within or threat or found) and (kind == "you" and souls.reached(scene, text, self._judge) or free and pace.climbs(scene, text, self._judge) or free and self._next(scene, plan, [], self._named))
                if meant and kind == "you":
                    kind, text = meant
                    if kind == "climb" and len(scene.living) > 1:
                        return threading.Thread(target=self._goes, args=(party_id, player_id, text, kind), daemon=True).start()
                if kind == "homeward":
                    text = said
                if kind in ("rest", "sleep", "cultivate") and walls.barred(scene):
                    kind = "gate"
                words = said
                if kind == "cultivate" and not meant:  # what the form on the page says, as a sentence
                    hours, _, _, words = (text + "|||").split("|", 3)
                    if work := jungle.practices(scene, scene.actor):
                        wheel, _, gift = words.partition("|")
                        words = f"I practise for {hours.strip()} hours. {work.get(wheel.strip(), '')}. {gift.strip('| ')}"
                    else:
                        words = f"I cultivate for {hours.strip()} hours. {words.strip('| ')}"
                if kind not in SMALL and not delves.here(scene) and (free or kind == "cultivate") and (spring := springs.deed(scene, words, self._judge)):
                    kind, text, meant = "peace", spring, True
                elif free and kind == "you" and not deep and not threat and not delves.here(scene) and (answer := groves.judge(scene, said, self._judge)):
                    kind, text, meant = "grove", answer, True
                if kind == "steer":
                    text, meant = lanes.answer(scene, said, self._judge), True
                if kind == "know":
                    text = f"{self._judge(dao.HOLDS, dao.claim(scene.actor, text), dao.VERDICT)} {text}"
                if kind == "cultivate":
                    text = self._sitting(scene, text, words)
                if kind == "homework":
                    text = f"{self._judge(courses.SKILL, f'Work: {text}\nAnswer:', 'root ::= ' + danger.SKILL)} | {text}"
                if kind == "pupil":
                    text = f"{self._judge(sect.FITS, sect.claim(scene, text), sect.VERDICT)} {text}"
                if kind == "game":
                    said = games.public(scene.party["data"], player_id, said)
                untold = scene.party["data"].get("untold", [])
                if kind not in ("open", "you", "skip", *APART):
                    with world.saving():
                        if meant:
                            self._line(party_id, "you", player_id, said)
                        if kind in pace.FINISHED:
                            pace.clear(scene)
                        if kind in ("travel", "walk", "roam"):
                            scene.departed = lessons.town(scene)
                        if kind in ("walk", "vast", "roam", "gather", "track", "fathom") and jungle.barred(scene, ""):
                            text = jungle.BACK
                        elif kind in ("peace", "grove") and meant:
                            text = self._told_and_marked(party_id, scene, springs.peace if kind == "peace" else groves.use, text)
                        else:
                            text = getattr(self, "_" + kind)(party_id, scene, text)
                        done = [kind]
                        while meant and text and kind in LEADS_ON and not delves.here(scene) and (deed := self._then(scene, plan, done)):
                            kind, value = deed
                            if kind in ("buy", "doorway") and (price := standing.unheard(scene, value)):
                                text += "\n" + price
                                break
                            if kind == "cultivate":
                                value = self._sitting(scene, value, said)
                            if kind in RESTS and walls.barred(scene):
                                kind = "gate"
                            if kind in pace.FINISHED:
                                pace.clear(scene)
                            done.append(kind)
                            text += "\n" + getattr(self, "_" + kind)(party_id, scene, value)
                        if text and (remembered := lessons.remembered(scene)):
                            text += "\n" + remembered
                        if meant and text and kind in ("travel", "visit"):
                            text += "\nNothing more that they want to do there is paid, agreed or done yet."
                        if meant:
                            text = f"> {scene.actor['name']}: {said}\n{text}"
                        if text:  # it has happened, and if nobody answers now, the next passage tells it
                            untold = scene.party["data"]["untold"] = [*untold, [kind, text]]
                            text = "\n".join(told for _, told in untold)
                        if delves.here(scene):
                            delves.elapsed(scene, scene.listening)
                        self._keep(scene, True)
                    if not text:
                        return self._show(party_id, busy=False)
                if scene.place["name"] in forbidden.every(scene.land["key"]):
                    with world.saving():
                        forbidden.juniors(scene)
                self._go_on(mortal.region(scene.land["key"]))
                self._prepare(scene)
                free = free and not meant
                masking = free and heights.manner(scene.actor, text, self._judge)
                sight = heaven.passage(scene) if free and not (missed or deep or within or threat or market or scene.leads or great.busy(scene)) else ""
                if missed or market and free and not threat:
                    talk, comes, beat = {}, "", {"order": pace.ANSWERED.format(name=scene.actor["name"])}
                elif deep and free:
                    if forbidden.finished(scene) or hidden.looking(scene.leads["data"]["errand"], text, self._judge):
                        kind = "linger"  # no roll, no matter how deep it goes, and no end even in the last room
                    talk, comes = {}, standing.now(scene, kind == "linger")
                    beat = pace.talk(scene, text, self._judge) if kind == "linger" else {}
                else:
                    lesson = tales.attends(scene, text, self._judge) if free else {}  # before the talk: going there with a friend is no talk with the friend
                    talk = pace.talk(scene, text, self._judge) if free and not lesson else {}  # it uses up nothing, on an errand or a great day either
                    comes = great.now(scene) or (not threat or scene.leads) and (standing.now(scene) or days.due(scene)) if free and not talk else ""  # an errand goes on under a threat too
                    beat = talk or lesson or stones.looks(scene, text) or pace.beat(scene, text, self._judge) if free and not comes else pace.sets_out(scene) if kind == "vow" and scene.actor["data"].pop("road", None) else {}
                if masking and beat:
                    beat["masking"] = True
                acts, lay = comes or beat.get("acts", ""), scene.party["data"].get("mercy", [])
                decided = lay and kind not in (*APART, "fight") and not (kind == "you" and fight.helpless(scene))  # what becomes of whoever lies there: with the next thing that somebody else does, or an hour later with nothing
                if decided and fight.helpless(scene):
                    acts = fight.FORGOT.format(name=scene.actor["name"])
                struck = threat if threat and free and not missed and kind != "linger" and danger.comes_to_it(scene, threat, text, beat.get("ends", False), self._judge) else None
                if dropped:
                    acts = (acts + f"\n(No blow has landed yet between {' and '.join(listed(fight.fighters(scene, side)) for side in dropped['sides'])}.)").strip()
                art, paid = arts.called(scene.actor, text) if kind == "you" else ("", None)
                thing, used = treasures.called(scene, text, self._judge) if kind == "you" else ("", None)
                found = found or (treasures.found(scene, text, self._judge) if free else "")
                page = (journal.asks(scene, text), tales.draws(scene, text)) if kind == "you" else ()
                laid = fight.lays(scene, text, self._judge) or bets.lays(scene, text, self._judge) if kind == "you" else ""
                deed = dao.answers(scene, text, self._judge) if kind == "you" and not talk and (beat.get("ends") or self._counts(scene)) else {}
                asked, passage, called, rolls, leap = self._ask(party_id, scene, model, text, kind, "\n".join(told for told in (*(told for _, told in untold if kind == "you"), acts, art, thing, found, *page, laid, sight, pace.absent(scene, text)) if told), beat, struck, deed, missed)
                with world.saving():
                    if kind == "you":
                        heaven.remember(scene, sight, said)
                    if kind in ("you", "ask", "linger"):
                        self._line(party_id, "you" if kind == "linger" else kind, player_id, text)
                    for roll in rolls:
                        self._line(party_id, "roll", player_id, roll["text"], roll)
                        danger.booked(scene, roll)
                    if scene.fell == "dead" and scene.actor["state"] != "dead":
                        scene.dies(scene.actor, scene.cause or rolls[0]["stake"])
                    if joined := pace.others(scene) if kind == "join" or kind == "open" and not tales.opens(scene) else []:  # friends in a tale begin it together
                        self._line(party_id, "note", None, f"{scene.actor['name']} comes to {listed(joined)}", {"type": "go"})
                    line = self._line(party_id, {"ask": "aside", "look": "look"}.get(kind, "gm"), player_id, passage, {"eyes": {}, **({"to": beat["next"]} if "next" in beat else {})})  # they are the "you" in it, and the others have not read it yet
                    webs.kept(scene.actor).pop("next", None)
                    papers.found(scene)
                    feasts.hear(scene, passage)
                    self._meet(scene, passage)
                    self._marks(party_id, scene.marks + journal.hears(scene, passage) + tales.keeps(scene))
                    self._marks(party_id, deed.get("marks", []), player_id)
                    if paid and "fight" not in scene.party["data"]:  # in a fight it is paid for on the board
                        self._marks(party_id, arts.spend(scene, paid))
                    if used:
                        self._marks(party_id, treasures.spend(scene, used))
                    began = scene.place["id"]
                    if leap:
                        self._marks(party_id, pace.go(scene, leap))
                    if kind in APART:  # a mistake is put right at once
                        self._marks(party_id, scene.write([row for row in called if row[0] in ("COIN", "ITEM", "GONE", "HEAL", "FACT", "DONE")]))
                    else:  # the game has already settled the time, and nobody has paid for anything or gone anywhere before their first turn
                        done, tried = {kind, *(was for was, _ in scene.party["data"].pop("untold", []))}, ordeal(scene.actor)
                        if kind == "walker" and scene.place["id"] != scene.began["id"]:
                            done.add("travel")
                        errand = kind in ("you", "errand", "cling", "linger") and not talk and scene.leads and scene.leads["data"]["errand"]
                        settled = tried.SETTLED if tried else ["TIME", "REST", "GO", "FIGHT"] * bool(leap) + [word for each in done for word in SETTLED.get(each, [])]
                        if kind == "walker" and meant[1][3] == "carry":
                            settled += ["ITEM", "GONE", "PROMISE", "COIN"]
                        stays = kind == "linger" or deep and (kind == "cling" or trial.failed(rolls) > 0)  # in the same room, also for whoever fell there and comes to
                        if "market" in scene.party["data"]:
                            settled += ["GO", "TIME", "REST", "COIN"]
                        if forbidden.inside(scene):
                            settled += ["GO"]
                            if kind == "errand":
                                errand = False
                            self._marks(party_id, forbidden.charge(scene))
                        elif deep and errand:
                            settled += ["GO"]  # the rooms are all in the same place
                        jungle.seen(scene)
                        scene.party["data"]["scene"] = pace.left(scene, kind, beat, comes)
                        scene.party["data"]["unrecorded"] = {"line": line, "loose": bool(beat.get("loose") or kind in pace.ARRIVALS or kind == "open" and pace.free(scene) or scene.place["id"] != scene.began["id"] and not leap), "at": began, "who": player_id, "next": beat.get("next") or fight.helpless(scene) and next((one["id"] for one in scene.living if one["id"] not in scene.party["data"]["mercy"]), None) or player_id, "asked": asked, "stumbles": trial.failed(rolls), "fell": bool(rolls and scene.fell), "errand": bool(errand), "look": stays, "mercy": scene.party["data"].pop("mercy") if decided else None,
                                                              "settled": settled + ["TIME", "REST"] * bool(scene.leads) + ["FIGHT"] * bool(errand and not stays and standing.last(scene)) + (["COIN"] if scene.marks or great.busy(scene) or errand and standing.pays(errand) else []) + ["TIME"] * any("hours" in roll for roll in rolls) + ["ITEM"] * bool(scene.find) + (["HEAL"] if used else []), "used": used and used["name"]}
                    self._keep(scene)
                    self._playing(player_id)
            except Exception as problem:
                return self._failed(player_id, problem, text if kind in ("you", "ask") else "")
            self._show(party_id, busy=False, text="", eyes=[] if kind in APART or kind == "open" and not joined else [one["id"] for one in scene.living if one["id"] != player_id])
            for key in dict.fromkeys((scene.land["house"], scene.land["key"])):
                self.write(key)
            try:
                if kind not in APART:
                    self._each(party_id, model, line, said if typed else "" if kind in ("open", "join") else None, scene.began["id"])
                    self._record(party_id, model)
                    self._go_on(mortal.region(scene.land["key"]))
                    if world.now // HOUR > scene.listening // HOUR:
                        for waiting in self.live.keys() - {party_id}:
                            self._show(waiting)
                self._show(party_id)
                self._tidy(gm.Scene(world, party_id, player_id), model)
                days.born(world, gm.Scene(world, party_id, player_id).people(), self._embed)
                self._prepare(gm.Scene(world, party_id, player_id))
                self._ahead(party_id, player_id, model)
            except OSError:
                pass  # the passage is safe; the next turn records it first
            if kind not in (*APART, "open") and not scene.actor["data"].get("played_by"):
                friends.follow(self)
        if kind not in APART:
            with world.turn:
                try:
                    self._picture(party_id, player_id, line, kind, passage)
                except OSError:
                    pass  # it goes without one

    def _told(self, owed: dict) -> list[str]:
        """What was asked last, and the passage that answered it."""
        return [owed["asked"], self.world.one("SELECT text FROM line WHERE id=?", owed["line"])["text"]]

    def _each(self, party_id: int, model: dict, line: int, words: str | None, where: int) -> None:
        """Everybody ``where`` it began reads the passage through their own eyes, and has things of their own to do next. All of it is asked for at the same time."""
        world = self.world
        actor = {**world.thing(self.live[party_id]["who"]), "place": where}

        def one(reader: dict) -> None:
            with world.turn:
                player, there = reader["id"], reader["data"]["party"]
                if there != party_id or player in self.live[party_id]["eyes"]:
                    try:
                        told = "" if words is None else eyes.notice(actor, reader, words, lambda system, question, shape: self._says(model, system, [question], heat=0.2, shape=shape))
                    except OSError:
                        told = ""
                    if there != party_id:  # a glimpse from another party leaves their choices alone
                        if told:
                            with world.saving():
                                self._line(there, "note", player, told, {"type": "sight"})
                            self._show(there)
                        return
                    with world.saving():
                        world.db.execute("UPDATE line SET data=json_set(data,?,?) WHERE id=?", (f'$.eyes."{player}"', told, line))
                        scene = gm.Scene(world, party_id, player)
                        self._meet(scene, told)
                        scene.keep()
                    self._show(party_id, eyes=[who for who in self.live[party_id]["eyes"] if who != player])
                    if not told or player != world.thing(party_id)["data"]["unrecorded"]["next"]:
                        return
                if not self.next[party_id]:
                    self._offer(party_id, model, player)

        players = [p for p in world.things("kind='player' AND state='' AND (place=? OR json_extract(data,'$.party')=?)", where, party_id)
                   if p["data"]["party"] == party_id or words and eyes.together(actor, p)]
        with ThreadPoolExecutor(len(players) or 1) as all_:
            jobs = [all_.submit(one, reader) for reader in players]
            with world.waiting():
                wait(jobs)
        for job in jobs:
            job.result()

    def _offer(self, party_id: int, model: dict, player: int) -> None:
        """Four things that one of those who are there could do next. The player has each one as soon as it is written."""
        world = self.world
        owed = world.thing(party_id)["data"]["unrecorded"]
        scene = gm.Scene(world, party_id, player)
        one, offered, acted, read = scene.actor, [], player == owed["who"], eyes.told(world, scene.actor, 9)
        tried, stumbles = ordeal(one), owed["stumbles"] * acted
        over = tried and not tried.lost(one, stumbles) and tried.last(one)
        if not read or "game" in scene.party["data"] or one["state"] == "dead" or one["data"].get("dying") or one["data"]["trial"] == "offered" or over and tried is realm:
            return  # there is nothing to choose

        waiting = pace.called(scene) and not scene.party["data"].get("threat")

        def show(so_far: str) -> None:
            choices = gm.split(so_far.rpartition("\n")[0])[1]
            if waiting and len(choices) >= 3:
                choices = [*choices[:3], ["CLIMB", pace.BEGIN]]
            if len(choices) > len(offered):
                offered[:] = choices
                with world.saving():
                    world.db.execute("UPDATE line SET data=json_set(data,?,json(?)) WHERE id=?", (f'$.offers."{player}"', json.dumps({"choices": [row[1] for row in choices], "ways": {row[1]: row[0] for row in choices}}), read[0]["id"]))
                self._show(party_id)

        beaten = not acted and not fight.helpless(scene) and fight.fighters(scene, scene.party["data"].get("mercy", ()))  # their friend lies before them
        asker = world.thing(owed["who"]) if not acted and not beaten and player == owed["next"] else None  # or has just turned to them
        purse_now = mortal.coins(one["data"]["coin"] - (scene.has_time and purse.owes(scene, one)))
        if one["data"]["trial"] == "weighing" or over:  # the last passage of the climb asks the first question
            question, shape = calling.OFFER.format(name=one["name"], question=calling.asked(one["data"])["text"]), calling.FOUR
        elif tried is trial and not trial.lost(one, stumbles):
            question, shape = f"In my way now: {scene.last}\n{trial.OFFER}", dao.shape(("BEAR", "BEND", "GIVE", "DARE"))
        elif not (asker or beaten) and (waiting or pace.free(scene)):
            place = pace.mat(scene)
            home = f", or ask where to sleep (use the name {place['name']} only if the player has read it)" if place else ""
            wonder = "" if waiting else "WONDER | I follow a detail I noticed.\n"
            question, shape = gm.OFFER_FREE.format(home=home, purse=purse_now, wonder=wonder), dao.shape(gm.OWN_TIME[:3] if waiting else gm.OWN_TIME)
        else:
            four, shape = dao.four(scene, owed["line"], scene.party["data"]["scene"] == 1 or self._counts(scene, 0 if owed.get("look") else 1), not (asker or beaten or tried or scene.leads or great.busy(scene)))
            question = gm.OFFER.format(four=four, purse=purse_now) + (
                "\n" + tried.OFFER if tried and not tried.lost(one, stumbles)
                else "\n" + pace.ANSWERS.format(name=one["name"], asker=asker["name"], words=read[0]["text"]) if asker else "\n" + fight.DECIDES.format(name=one["name"], beaten=listed(beaten), are="is" if len(beaten) == 1 else "are") if beaten else roads.offers(scene) + beasts.offers(scene))
            if "◇" in read[0]["text"]:
                question += "\n" + gm.SINCE.format(text=read[0]["text"].rpartition("◇ ")[2])
        show(self._says(model, gm.PLAYER, [scene.seen() + question], show, heat=0.5, shape=shape) + "\n")  # without the game master's page, or its secrets end up in the choices

    def _counts(self, scene: gm.Scene, more: int = 0) -> bool:
        """Whether what somebody does now is one of the answers that say who they are: any in a trial or in Heaven's storm, and the last on a duty, of which ``more`` passages are still to be recorded."""
        return bool(ordeal(scene.actor)) or standing.last(scene, more)

    def _record(self, party_id: int, model: dict) -> None:
        """Have the last passage's changes written into the world."""
        world = self.world
        if not (owed := world.thing(party_id)["data"].get("unrecorded")):
            return
        scene = gm.Scene(world, party_id, owed["who"])
        scene.began = world.thing(owed.get("at", scene.place["id"]))
        told, settled = self._told(owed), owed.get("settled", ())
        if scene.actor["data"]["trial"] == "climbing":
            climb = scene.actor["data"]["climb"]
            spent = climb["went"][-1] if climb["went"] and len(climb["went"]) == climb["event"] else ""
            marks = scene.paid(told[1], self._judge)
            with world.saving():
                if spent.startswith(("Lost: ", "Spent: ")):
                    for item in scene.items(scene.actor["id"]):
                        if item["name"].partition(" (")[0].lower() in spent.lower():
                            scene.on_gone(marks, item["name"], "left behind in the trial")
                            break
                if not scene.actor["state"]:
                    marks += trial.after(scene, owed["stumbles"])
                self._marks(party_id, marks, owed["who"])
                del scene.party["data"]["unrecorded"]
                scene.party["data"]["last"] = world.now
                scene.keep()
            return
        if "moved" not in owed:  # else the records are in, and only the questions about them got no answer
            self._written(party_id, scene, model, told, owed, settled)
        asked = scene.party["data"]["unrecorded"]
        scene.moved, scene.sought = {int(item): world.thing(holder) for item, holder in asked["moved"].items()}, asked.get("sought")
        scene.lines = scene._lines()  # what an errand has paid stands there now
        scene.present(told[1], self._judge)
        scene.ranks(told[1], self._judge)
        others = trial.beside(scene, self._judge)
        changed = ([] if "COIN" in asked.get("settled", ()) else scene.paid(told[1], self._judge)) + treasures.passed(scene, told[1], self._judge, lambda item: "USES" in settled and "uses" in item["data"] or item["name"] == owed.get("used"))
        with world.saving():
            for player in scene.living:
                purse.season(scene, player, scene.has_time)
                player["data"].pop("last_bill", None)
                if note := player["data"].pop("reckoning", ""):
                    changed.append({"type": "coin", "text": note, "who": player["id"]})
                    player["data"]["last_bill"] = note
            changed += trial.stay(scene, others) + libraries.due(scene) + great.after(scene) + sect.goes_on(scene) + bands.rises(scene) + bands.shares(scene)
            lanes.belongs(scene, changed)
            self._marks(party_id, changed, owed["who"])
            del scene.party["data"]["unrecorded"]
            scene.party["data"]["last"] = world.now
            scene.keep()

    def _written(self, party_id: int, scene: gm.Scene, model: dict, told: list[str], owed: dict, settled: list[str]) -> None:
        """The game master's own records of a passage, and what the game makes of them."""
        one = scene.actor
        tried = ordeal(one)
        question, shape = gm.records(scene, told[0].rpartition("\nNOW\n")[2] + told[1])
        if owed.get("loose"):
            question += "\n" + gm.LOOSE
        errand = owed.get("errand") and not forbidden.inside(scene)
        if errand:
            question += "\n" + standing.RECORDS.format(name=scene.leads["name"], **scene.leads["data"]["errand"])
        called = gm.split(self._says(model, scene.system(), [*told, question], heat=0.2, shape=shape))[1]
        if errand and "rooms" in (on := scene.leads["data"]["errand"])["is"]:
            gift = scene.world.thing(on["find"])["name"]  # what they saw out of reach is not a second thing
            called = [row for row in called if row[:2] != ["ITEM", gift]]
        called += fight.slain(scene, owed.get("mercy") or (), called, told[1], self._judge)
        losses = lives.falls(scene, told[1], self._judge)
        belief = creeds.judge(scene, self._judge)
        verdict = webs.judge(scene, self._judge)
        result = springs.outcome(scene, told[1], self._judge)
        taken = cargo.took(scene, told[1], self._judge) if "prey" in scene.party["data"] and "GO" not in settled and not owed["stumbles"] and not any(row[0] == "FIGHT" and len(row) >= 4 for row in called) else "NO"
        with self.world.saving():
            if taken != "NO":
                cargo.robbed(scene, marks := [], taken)
                self._marks(party_id, marks, owed["who"])
                if taken != "PASS":
                    settled = [*settled, "ITEM", "COIN"]
            self._marks(party_id, scene.save(called, settled), owed["who"])
            if sect.of(one) and scene.place["name"] == mortal.region(one["data"]["sect"])["standing"]["disciple"]["mat"]:
                sect.of(one)["home"] = True
            self._marks(party_id, losses, owed["who"])
            creeds.settle(scene, belief)
            webs.settle(scene, verdict)
            vast.record(scene, called)
            for roll in heights.read(scene, called):
                self._line(party_id, "roll", one["id"], roll["text"], roll)
            self._marks(party_id, springs.settle(scene, result), owed["who"])
            if tried:
                self._marks(party_id, tried.after(scene, owed["stumbles"]), owed["who"])
            if owed.get("errand") and scene.leads:
                with scene.led():
                    self._marks(party_id, standing.after(scene, called, owed["stumbles"], owed.get("fell"), owed.get("look")), owed["who"])
            if owed.get("mercy"):
                self._marks(party_id, fight.spared(scene, owed["mercy"]), owed["who"])
            scene.party["data"]["unrecorded"] |= {"moved": {item: holder["id"] for item, holder in scene.moved.items()}, "sought": scene.sought}
            self._keep(scene)
        with self.changed:  # and whoever stayed behind may already have said what they do next
            live = self.live.get(party_id) or {}
            if live.get("busy") and (there := self._party(live["who"])) != party_id:
                self.live[there], self.live[party_id] = live, {"busy": False, "turn": self._tick(party_id)}
                self.changed.notify_all()

    def _says(self, model: dict, *asked, **how) -> str:
        with self.world.waiting():
            return models.ask(model, *asked, **how)

    def _judge(self, judge: str, question: str, shape: str) -> str:
        """A verdict on one thing, by a short text with examples of its own: with the whole page before it, the game master says yes to too much."""
        model = self.model()
        said = self._says({**model, "options": {**model.get("options", {}), "dry_multiplier": 0}}, judge, [question], heat=0, shape=shape)  # here it may say a name or a sentence again
        return said.removeprefix("Answer:").strip()  # a game master who is not held to the shape now and then writes the question's last word again

    def _wake(self) -> None:
        """Before anyone plays: new pages get their meaning, and new people their lives."""
        with self.reading, WAKING:  # a turn played meanwhile does not begin to read by itself
            if self.number:
                self.world.shares(self.folder / "world.db")
            self._read()
        for land in mortal.LANDS:
            with self.world.turn:
                self._go_on(mortal.region(land))
        self._read()

    def _go_on(self, land: dict) -> None:
        try:
            days.go_on(self.world, land, self._embed)
        except OSError:
            pass  # nobody lives without the reader of meanings; the next turn tries again
        self.away.submit(self._afar)

    def _afar(self) -> None:
        """Have the game fight out what has come to blows where no player is, two bouts at a time, so that whoever plays need not wait for it."""
        world = self.world
        while waiting := afar.waiting(world):
            now, fights = waiting[0], []
            land = mortal.region(now["land"])
            try:
                for ring in now["rings"]:
                    with world.turn:
                        sides = [here for side in ring if (here := [one for one in map(world.thing, side) if one["state"] not in GONE])]  # a fight before this one may have killed somebody
                        booked = len(sides) > 1 and self._book(land, world.thing(now["place"]), sides, {"caught": now.get("caught", []), "fight_rules": now.get("fight_rules", [])}, now["at"], 2)
                    fights += booked.result() if booked else []
            except Exception:
                traceback.print_exc()  # nobody hears of a fight that could not be fought
            with world.turn, world.saving():
                self._keep_sheets()
                world.set("afar", afar.waiting(world)[1:])
                if fights:
                    ENDS[now["kind"]](world, land, now, fights)

    def _picture(self, party_id: int, player_id: int, line: int, kind: str, passage: str) -> None:
        """A picture of this passage, if it is worth one. It comes when it is ready, whatever is being told by then."""
        scene = gm.Scene(self.world, party_id, player_id)
        moment = pictures.moment(scene, kind, passage, self._judge)
        with self.world.saving():
            scene.party["data"]["unpainted"] = 0 if moment else scene.party["data"].get("unpainted", 0) + 1
            self.world.change(party_id, data=scene.party["data"])
        if moment:
            pictures.paint(moment, f"line-{line}", lambda: self._painted(party_id, line))

    def _painted(self, party_id: int, line: int) -> None:
        with self.world.saving():
            self.world.db.execute("UPDATE line SET data=json_set(coalesce(data,'{}'),'$.picture',1) WHERE id=?", (line,))
        self._show(party_id, picture=line)

    def _marks(self, party_id: int, marks: list[dict], who: int | None = None) -> None:
        """What has changed, for everybody in the party or for one of them alone: ``who``, or whoever stands in the mark itself."""
        for mark in marks:
            self._line(party_id, "mark" if mark.get("told") else "note", mark.get("who", who or self.live.get(party_id, {}).get("who")), mark["text"], mark)

    def _reason(self, problem: Exception) -> str:
        if isinstance(problem, OSError):
            return models.silent(self.model(), problem)
        return f"The turn did not go through: {problem}"

    def _line(self, party_id: int, kind: str, who: int | None, text: str, data: dict | None = None) -> int:
        return self.world.db.execute("INSERT INTO line(party,at,kind,who,text,data) VALUES(?,?,?,?,?,?)",
                                     (party_id, self.world.now, kind, who, text, json.dumps(data) if data else None)).lastrowid

    def _ask(self, party_id: int, scene: gm.Scene, model: dict, text: str, kind: str, acts: str, beat: dict, threat: dict | None, deed: dict, missed: tuple[dict, str] | None = None) -> tuple[str, str, list[list[str]], list[dict], dict | None]:
        """What was asked, the game master's passage, the lines that came with it, the dice rolled before it, and where the story has gone on by the end of it.
        ``threat`` is somebody who strikes now if the dice do not get the character away from them, ``deed`` what comes of it that this answer counted,
        ``missed`` the roll and the blows if they have just failed to get away."""
        one, rolls, blows, fights = scene.actor, [], "", kind == "you" and fight.near(scene)
        tried, reborn, there = ordeal(one), "past" in one["data"], pace.others(scene)
        opening, opens, moment = (told, gm.ARRIVED, gm.MOMENT) if (told := tales.opens(scene)) else (souls.WAKE, gm.ARRIVED, souls.RISES) if reborn else (gm.SCHOOL if "school" in one["data"] else gm.WANDERS, gm.ARRIVED, "") if not there and one["data"]["trial"] == "weighing" else (gm.SEEKS, gm.ARRIVED, "") if one["data"]["trial"] == "refused" else (gm.JOINS, gm.JOINED.replace("{there}", " and ".join(other["name"] for other in there)), "") if there else (gm.ARRIVE, gm.ARRIVED, "")  # the town and the trial are told once
        me = gm.ME.format(name=one["name"], age=counted(one["data"]["age"]), home=one["data"]["home"])
        starts = kind == "open" and not (told or reborn or there)
        opens = gm.OPENING if starts else opens.replace("{me}", "one" if reborn else json.dumps(me, ensure_ascii=False))
        leap = pace.onward(scene) if kind == "skip" else None
        climbing = tried is trial and kind not in APART
        page = scene.seen() if climbing else scene.arrival() if starts else scene.page(self._about(scene.last))
        if kind == "you" and not tried and (heard := tongues.overheard(scene)):
            acts = f"{acts}\n{heard}".strip()
        if kind == "you" and not climbing:
            page += creeds.page(scene, text, self._judge) + papers.matters(scene, text)
        base = page + ("" if starts or climbing else scene.brought(text, self._about(text))) + "NOW\n"
        action = f"> {one['name']}: {text}" if kind in ("you", "ask", "linger") else f"({one['name']} has just {'begun to breathe again' if reborn else 'arrived'}.)" if kind == "open" else text
        if acts:  # the player's own words come last, so that they weigh most
            action = acts + "\n" + action
        first = {"name": one["name"], "me": me, "bell": pace.hour(scene), "first": gm.FIRST[one["id"] % len(gm.FIRST)], "question": calling.QUESTIONS[0], "place": scene.place["name"], "host": scene.land["host"], "sect": scene.land["sect"], "order": scene.land["order"], "power": scene.land["power"], "gate": scene.land["gate"].removeprefix("The "), "trial": scene.land["trial"]["is"], "is_": scene.land["standing"]["sectless"]["is"], "text": text, "two": calling.two(scene) if opening is gm.SCHOOL else "", "against": one["data"].get("against"), **dict(zip(("one", "other"), (dao.WAYS[way][1] for way in one["data"].get("lived", ())))), **(souls.words(scene) if reborn else {})}

        fate = {"dead": f" {one['name']} is killed here. Write how it happens and who is left standing.",
                "dying": f" {one['name']} goes down, bleeding, and can do nothing more. Then whoever is there and has reason to help does so at once, each as they can: goes for whoever did it, shouts for others, kneels and stops the bleeding. If there is nobody who would, say in half a sentence why."}

        def order() -> str:
            if leap:
                return leap["ask"]
            if kind in ("sleep", "gate") and not acts:
                return f'Write the passage as told above. {one["name"]} is "you".'
            if kind == "vow" and not beat:
                return f"Write the waking as told above. {one['name']} is \"you\"."
            if kind == "ask":
                return gm.ASIDE.format(purse=mortal.coins(one["data"]["coin"]))
            if kind == "look":
                return gm.LOOK.format(name=one["name"])
            if kind == "open":
                return (opening + ("" if reborn and scene.land["key"] in ("desert", "jungle") else lanes.LOSS.get(scene.land["key"], ""))).format(**first)
            if kind == "fight":
                return scene.tells
            if "fight" in scene.party["data"] and kind != "join" and (blows or not great.waits(scene)):
                ours, foes = map(listed, sorted(self._people(scene)[:2], key=lambda side: one not in side))
                return (fight.FACES if fight.watched(scene) else fight.STRUCK if rolls else fight.UNSEEN if scene.party["data"]["fight"].get("caught") else fight.BREATH).format(name=one["name"], ours=ours, foe=foes)
            return (("Write the passage now, with what the roll leads to. " if rolls else "Write the passage now. ")
                    + (tried.rule(scene, rolls) if tried else f"{beat['order']}{found} {one['name']} is \"you\", and every sentence must be new." if beat else
                       f"{ROOM.get('gate' if kind in ('cross', 'travel') and walls.barred(scene) else kind, '70 to 120 words')}, in short paragraphs of full sentences. {one['name']} is \"you\". Go on from where the story stands; every sentence must be new.")
                    + (fight.RULE.format(name=one["name"]) if fights and not blows else "") + (fight.lie(scene) if kind == "you" and not blows else "")
                    + ("" if blows else heights.met(one) + (fate.get(scene.fell, "") or dao.WITH.format(name=one["name"]) * bool(deed.get("with") and not rolls)) + deed.get("order", "")))

        def show(so_far: str) -> None:
            self._show(party_id, text=gm.split(so_far, partly=True)[0])

        # A set phrase of its own ("the paper-thin skin at its throat") is some six words long. What it records has to copy names and may repeat more.
        model = {**model, "options": {**model.get("options", {}), "dry_allowed_length": 6}}
        if kind == "you":
            blows = missed[1] if missed else "" if tried is trial else fight.strikes(scene, text, self._judge)
            if tried is trial:
                rolls = trial.answered(scene, text, self._judge)
            elif missed:
                rolls.append(missed[0])
            elif tried is realm and not blows:
                rolls.append(realm.meets(scene, text, realm.judged(scene, text, self._judge), bool(deed.get("with"))))
            elif not blows and not forbidden.clear(scene) and not (beat.get("masking") and not threat and not scene.leads) and not (scene.find or scene.hunts) and "mercy" not in scene.party["data"] and (what := danger.asked(scene, text, self._judge, sure=bool(scene.far and "next" not in beat or threat))):
                if deed.get("with"):
                    what[4] = "plain" if what[4].startswith("dis") else "advantage"
                roll, blows = danger.rolled(scene, what, threat, text)
                rolls.append(roll)
            if rolls:
                self._show(party_id, rolls=list(rolls))
            if blows:
                self._prepare(scene)
            if scene.fell and (came := cores.saved(scene, scene.marks, "\n".join([f"> {one['name']}: {text}", *(f"({roll['text']})" for roll in rolls), blows]), self._judge)):
                blows += f"\n({came}{cores.TELLS.format(name=one['name'])})"

        found = pace.secret(scene, beat, rolls) if beat and not blows else ""
        if found and scene.party["data"].get("known"):
            deed.setdefault("marks", []).append({"type": "done", "text": "You have found out what is behind it"})

        def sound(passage: str) -> str:
            return roots.right(scene.land, one, self.world.notes(one["id"], "fact", 8), passage, self._judge)

        others = "" if kind == "ask" else "".join(pace.OTHERS.format(other=other["name"]) for other in pace.others(scene))
        beyond = "" if kind != "you" or blows or tried or one["data"].get("dying") else standing.beyond(scene, rolls)
        if kind not in (*APART, *SMALL, "open", "fight", "skip", "vow") and not tried and not vast.here(scene) and not delves.here(scene):
            road = kind in ("travel", "walk", "roam")
            room = (road or beat.get("loose")) and not (acts or blows or rolls or threat or scene.fell)  # in town whoever goes about something of their own
            sight = papers.find(scene, kind, text) if not (blows or threat or scene.fell) else ""
            sight = sight or webs.glimpse(scene, road, room)
            action = "\n".join(filter(None, [action, sight, *lessons.page(scene, road, room and not sight)]))
        prompt = trial.rule(scene, rolls) if climbing else order()
        asked = base + action + "".join(f"\n({roll['text']})" for roll in rolls) + blows + beyond + "\n\n" + prompt + others + gm.PLAINLY * (kind != "ask")
        shape = gm.answer(scene) if kind == "ask" else opens if kind == "open" else gm.TOLD
        if kind in ("look", "lesson") or "next" in beat or beat.get("brief"):
            shape = gm.BRIEF
        elif beat.get("loose") or beat.get("unfolds"):
            shape = gm.HAPPENS
        passage, called = gm.split(self._says(model, f"{gm.SPEECH}\n{trial.TELL}" if climbing else scene.system(), [asked], show, heat=0.3 if kind == "ask" else 0.6, shape=shape, tells=True))
        if not passage:
            raise ValueError("the game master lost the thread. Send it again.")
        passage = sound(passage)
        if leap:
            if leap["head"]:
                passage = f"{leap['head']}\n\n{passage}"
            return asked, passage, called, rolls, leap
        then, head = (moment.format(**first), "") if kind == "open" else ("", "") if kind in APART or scene.fell or tried is trial else \
            (tried or standing).then(scene, rolls) if tried or (kind == "you" or kind == "cling" and not standing.deep(scene)) and "next" not in beat else ("", "")
        if then:
            told = passage + "\n\n" + (f"{head}\n\n" if head else "")
            passage = told + sound(gm.split(self._says(model, scene.system(), [asked, passage, then + others], lambda more: self._show(party_id, text=told + gm.split(more, partly=True)[0]), shape=gm.HAPPENS if kind == "open" else gm.TOLD, tells=True))[0])
        return asked, passage, called, rolls, leap

    # A fight

    def _board(self, scene: gm.Scene, how: str) -> dict | None:
        """The fight goes on the board, for the player to fight there, or for the game, which then says how it went. "0" and "1" step in on that side of two others, "bet 0 20" lays so much on it."""
        world, now = self.world, scene.party["data"]["fight"]
        self._prepare(scene)
        if how == "board":
            for one in [scene.place["id"], *sum(now["sides"], []), *now.get("aside", ())]:
                if one in self.made:
                    with world.waiting():
                        self.made[one].result()
            self._keep_sheets()
            now["match"] = world.bodies.match(self._people(scene), ground.now(world.thing(scene.place["id"]), scene.land, world.now), self._how(scene, now["sides"]))
        elif how.startswith("bet"):
            now.setdefault("bets", {})[str(scene.actor["id"])], how = [int(number) for number in how.split()[1:]], ""
        elif how:
            fight.joins(scene, int(how))
        if how:
            with world.saving():
                scene.keep()
            return self._prepare(scene)
        if "match" in now and not world.bodies.plays(now["match"], fight.lets(scene)):
            return None  # a friend goes on by hand
        fought = world.bodies.fought(self._people(scene), now["match"]) if "match" in now else self._fought(scene, now["sides"])[0]
        great.falls(scene, self._people(scene)[:2], fought)
        beside = [each for sides in great.meanwhile(scene)[0] for each in self._fought(scene, sides)]
        self._keep_sheets()
        return fought | {"beside": beside}

    def _people(self, scene: gm.Scene) -> list[list[dict]]:
        """Both sides, and whoever stands by."""
        now = scene.party["data"]["fight"]
        return [fight.fighters(scene, side) for side in (*now["sides"], now.get("aside", ()))]

    def _prepare(self, scene: gm.Scene) -> None:
        """If it has come to a fight here, it begins while the player still waits for how it starts, and reads it. What nobody waits for any more is dropped."""
        world, now, (needed, later) = self.world, scene.party["data"].get("fight"), great.meanwhile(scene)
        for one in scene.people():
            world.bodies.outfit(world, one)
        had = {key: one for key, one in self.booked.get(scene.party["id"], {}).items() if not (one.done() and one.exception())}  # what went wrong is tried again
        wanted = ([now["sides"]] if now and "match" not in now else []) + needed + later
        self.booked[scene.party["id"]] = {key: had.get(key) or self._books(scene, sides) for sides in wanted for key in [self._as_they_are(scene, sides)]}

    def _books(self, scene: gm.Scene, sides: list[list[int]]) -> Future:
        return self._book(scene.land, self.world.thing(scene.place["id"]), [fight.fighters(scene, side) for side in sides], self._how(scene, sides), self.world.now)

    def _fought(self, scene: gm.Scene, sides: list[list[int]]) -> list[dict]:
        fought = self.booked[scene.party["id"]].pop(self._as_they_are(scene, sides), None) or self._books(scene, sides)
        with self.world.waiting():
            return fought.result()

    def _as_they_are(self, scene: gm.Scene, sides: list[list[int]]) -> str:
        """A fight goes as it goes for these people, as hurt as a player's character among them is now, and with what they carry."""
        return str([sides, self._how(scene, sides), *([one["data"].get(key) for key in ("hurt", "spent", "bears")] for one in scene.players if one["id"] in sum(sides, []))])

    def _how(self, scene: gm.Scene, sides: list[list[int]]) -> dict:
        """What else there is to a fight between these sides, if it is the one before the player: who knows nothing of it yet, who is hurt already, who stands by, who changes sides on the way, and the light if the story says more of it than the hour does."""
        now = scene.party["data"].get("fight")
        how = {"fight_rules": [rule] if (rule := fight.law(scene)) else [], "uses": {each: {pool: use[0] for pool, use in used.items()} for each in sum(sides, []) if (used := mortal.uses(self.world.thing(each), self.world.now))}}
        if "ring" in scene.party["data"] or now and now["bout"]:
            how["fight_rules"].extend(days.bout_rules(great.custom(scene)))
        if now and sides == now["sides"]:
            how.update(caught=now.get("caught", []), hurt=now.get("hurt", {}), aside=now.get("aside", []), turns=fight.torn(scene, now), light=now.get("light"))
        return how

    def _book(self, land: dict, place: dict, sides: list[list[dict]], how: dict, at: int, many: int = arena.AT_ONCE) -> Future:
        """The place gets its ground and everybody in a fight their sheet, and then it is fought, ``many`` bouts at a time."""
        sides, aside = [[{**one, "data": {**one["data"]}} for one in side] for side in sides], [*map(self.world.thing, how.get("aside", ()))]
        others = [one for one in (*sum(sides, []), *aside) if one["kind"] == "person"]
        if "ground" not in place["data"] and place["id"] not in self.made:
            self.made[place["id"]] = self.arena.submit(ground.laid, place, sum(sides, []), self.model())
        days.born(self.world, [one for one in others if "beast" not in one["data"]], self._embed)  # a sheet is made from a life
        for one in others:
            if one["id"] not in self.made:
                self.world.bodies.outfit(self.world, one)
                self.made[one["id"]] = self.tailor.submit(self._sheet, one, treasures.among(self.world.things("kind='item' AND holder=? AND state='' ORDER BY id", one["id"])))
        return self.arena.submit(self._fight_out, sides, {one["id"]: self.made[one["id"]] for one in [place, *others] if one["id"] in self.made}, place, land, at, how, aside, many)

    def _sheet(self, one: dict, carries: list[dict]) -> dict:
        """Whoever has never fought gets a character of their own, and everybody has on them what they carry."""
        one["data"] |= (made := self.world.bodies.foe(one, one["data"]["level"]))
        self.world.bodies.bears(one, carries)
        return made | {"bears": one["data"]["bears"]}

    def _keep_sheets(self) -> None:
        """Whoever has been given a sheet in the meantime has it from now on."""
        with self.world.saving():
            for one in [one for one, sheet in self.made.items() if sheet.done()]:
                if not (made := self.made.pop(one)).exception():  # whatever could not be made is tried again when it is needed
                    data = self.world.thing(one)["data"] | made.result()
                    data.pop("draft", None)
                    self.world.change(one, data=data)

    def _fight_out(self, sides: list[list[dict]], sheets: dict[int, Future], place: dict, land: dict, at: int, how: dict, aside: list[dict], many: int) -> list[dict]:
        """More than two sides go against each other two by two until one is left, and every fight on the way is there, the last one last. The odd one out goes on."""
        fights = []
        for one in (one for one in [place, *sum(sides, []), *aside] if one["id"] in sheets):
            one["data"] |= sheets[one["id"]].result()
        here = ground.now(place, land, at)

        def fought(pair: list[list[dict]]) -> dict:
            went = self.world.bodies.fight([*pair, aside], here, how).result()
            return {"sides": pair, "on": great.ahead(pair, went), **went}

        with ThreadPoolExecutor(many) as ring:
            while len(sides) > 1:
                went = list(ring.map(fought, map(list, zip(sides[::2], sides[1::2]))))
                sides = [each["sides"][each["on"]] for each in went] + sides[len(went) * 2:]
                fights += went
        return fights

    # What the game settles by itself, and then has told

    def _fight(self, party_id: int, scene: gm.Scene, fought: dict) -> str:
        scene.on_time([], "10 minutes")
        return self._told_and_marked(party_id, scene, fight.after, scene.party["data"].pop("fight"), fought, self._judge)

    def _cling(self, party_id: int, scene: gm.Scene, _) -> str:
        """One death saving throw. Nothing is told until it is decided."""
        one, world = scene.actor, self.world
        if "dying" not in one["data"]:
            return ""  # the passage before has helped them already
        cast = mortal.cling(one)
        words = {"awake": "opens their eyes", "stable": "stops bleeding and lives", "dead": "dies", "": "holds on" if cast["die"] >= 10 else "slips further"}
        self._line(party_id, "mark", one["id"], f"{one['name']} {words[cast['end']]}", {"type": "death", **cast})
        if cast["end"] == "dead":
            scene.dies(one, "wounds")
        if cast["end"] == "stable":
            world.set("clock", world.now + mortal.roll("1d4")[0] * HOUR)
        return {"dead": f"({one['name']} has died of their wounds, and nothing brings them back. Begin with the last thing they notice. Then one short sentence says plainly that they are dead. Then what the others do without them, and what is left behind.)",
                "stable": f"({one['name']} lived, and wakes hours later with 1 HP. Say where they are and who is there, if anyone.)",
                "awake": f"({one['name']} comes to with 1 HP, minutes later.)"}.get(cast["end"], "")

    def _rested(self, party_id: int, scene: gm.Scene, length: str) -> str:
        marks: list[dict] = []
        scene.on_rest(marks, length)
        self._marks(party_id, marks)
        return " ".join(f" {mark['text']}." for mark in marks if mark["type"] == "odds")

    def _rest(self, party_id: int, scene: gm.Scene, _) -> str:
        self._rested(party_id, scene, "short")
        return f"({scene.actor['name']} rested an hour. It is now {clock_label(self.world.now)}. Write what has changed around them while they sat.)"

    def _cultivate(self, party_id: int, scene: gm.Scene, chosen: tuple) -> str:
        return self._rolled(party_id, scene, standing.cultivate, *chosen)

    def _sleep(self, party_id: int, scene: gm.Scene, bed) -> str:
        bed, inn, dawn = (bed.split(" | ") + ["", ""])[:3]
        lodging = self._told_and_marked(party_id, scene, purse.sleep, bed.strip(), inn)
        hurt, sits = scene.actor["data"].get("hurt"), mortal.drained(scene.actor)
        dream = tales.dreams(scene)
        dreamt = dream["ask"] if dream else souls.dream(scene) if "past" in scene.actor["data"] else dao.dream(scene.actor)
        if dream:
            self._line(party_id, "gm", dream["who"], dream["told"], {"eyes": {}})
            tales.dreamt(scene, dream)
        if delves.here(scene):
            self._rested(party_id, scene, "long")
            return "They sleep in the chamber. Tell who comes by and what wakes them."
        if pace.called(scene):
            bell = pace.bell(scene)
            self._marks(party_id, [*pace.go(scene, bell), {"type": "go", "text": bell["place"]["name"]}])
            return f"({lodging} {bell['ask']}{dreamt})"
        odds = self._rested(party_id, scene, "long, until morning" if dawn else "long")
        own = self._told_and_marked(party_id, scene, caves.slept)
        return (f"({lodging} {scene.actor['name']} slept{', and their wounds have closed. They wake' if hurt else ', and wakes'} now{', and have meditated for two hours besides' * sits}. It is {clock_label(self.world.now)}. Tell how they wake.{odds}{own}{dreamt} "
                f"{self._rolled(party_id, scene, caves.called) or self._told_and_marked(party_id, scene, pace.wakes, dawn)})")

    def _gate(self, party_id: int, scene: gm.Scene, _) -> str:
        """Whoever sleeps before a barred gate waits for it."""
        told = self._rolled(party_id, scene, walls.night)
        return f"({told}{'' if scene.fell else ' ' + (scene.stopped or self._told_and_marked(party_id, scene, pace.wakes))})"

    def _join(self, party_id: int, scene: gm.Scene, friend: str) -> str:
        """Somebody comes in who is known to the others from an earlier road together, or a stranger to them."""
        one, world = scene.actor, self.world
        been = lambda who: {party for party, *_ in who["data"].get("before", [])}
        old = been(one) & {party_id, *been(world.thing(int(friend)))}
        fights = fight.view(scene)
        return COMES.format(name=one["name"], fights=f" {fights['names'][0]} and {fights['names'][1]} are about to go at each other there, and no blow falls in this passage." if fights else "", left=world.thing(one["place"])["name"], place=scene.place["name"],
                            there=" and ".join(other["name"] for other in pace.others(scene)), known="whom they know well from before" if old else "whom they have never met before")

    def _part(self, party_id: int, scene: gm.Scene, _) -> str:
        """Whoever goes their own way walks off, and what comes next is theirs."""
        return f"({scene.actor['name']} takes leave of the others and goes on alone. Tell how they walk off, where they come out, and what is going on there.)"

    def _climb(self, party_id: int, scene: gm.Scene, _) -> str:
        """At the trial's gate, wait for the bell and take the first step."""
        one, world, marks = scene.actor, self.world, []
        bell = one["data"].pop("bell", pace.at_bell(scene))
        world.set("clock", max(world.now, bell))
        trial.begin(world, one, self._line(party_id, "note", None, "The bell is struck. Behind the last candidate, disciples with ropes bring down anyone who falls or stays sitting.", {"type": "trial"}), scene.land, bell)
        first = scene.land["trial"]["stages"][0]
        scene.on_go(marks, first["place"], first["about"], scene.land["sect"])
        self._marks(party_id, marks)
        return scene.land["trial"]["begins"].format(name=one["name"], along=one["data"]["climb"]["along"])

    def _vow(self, party_id: int, scene: gm.Scene, chosen: str, wants: list[str] = ()) -> str:
        """The way, the path, its scripture, the starting kit and the first arts the character chose, and the waking that opens them: by the sect's pill, or without a sect."""
        one, land, marks = scene.actor, scene.land, []
        data, name = one["data"], one["name"]
        aspect, path, scripture, option, taught, *learned, said = (part.strip() for part in chosen.split("|", 7))
        way, home = dao.aspects()[aspect], next(each for each in self.world.bodies.offer(data["background"], [])["homes"] if each["id"] == taught)
        gear, coin, picks = mortal.kit(data["background"], path, option, [*wants, *(item["name"] for item in scene.items(one["id"]))], [home["art"], *learned], [way["record"], home["aspect"]])
        method = dao.methods()[scripture]
        given = ", ".join([*([] if "book" in data else [f"the first pages of a scripture, the {method['name']}, to be learned by heart and given back"]), *gear, coin])
        if land["key"] == "jungle":
            given = ", ".join([f"the {method['name']} sung once to each ear", *gear, "a twist of salt"])
        if "way" not in data:
            entered = f"{name} is entered in the register of the {land['sect']}" if "school" in data else f"{name} has passed the trial and belongs to the {land['sect']} now"
            self._line(party_id, "note", None, entered, {"type": "trial"})
        self._line(party_id, "note", None, f"{name} {'woke' if data.get('road') else 'wakes'} to the {aspect}", {"type": "trial"})
        data.update(trial="sectless" if "way" in data else "disciple", sect=land["key" if "way" in data else "house"], path=path, aspect=aspect, hurt=0, **({"dao": said} if said else {}))
        if data["trial"] == "disciple":
            data["house"] = sect.enters(self.world)
        for over in ("offer", "dying", "calls", "passed", "answered"):
            data.pop(over, None)
        alone = data.pop("book", None)
        data["project"] = self.world.bodies.build(one, home=taught, method=scripture, learned=learned, kit=option, picks=picks)
        waiting = self.world.folder / "pictures" / f"{one['id']}.json"
        if waiting.exists():
            self._on_sheet(data["project"], json.loads(waiting.read_text()))
            waiting.unlink()
        one["body"] = self.world.bodies.of(one)
        belongs = standing.of(scene)
        if data.get("road"):
            came = f"{name} has been awake for some months, without any sect, and it came by this way: {data['way']}"
            then = (f"Since then {name} has carried {given.replace(', to be learned by heart and given back', ', long since learned by heart')}. "
                    f"On the road they have heard who gives work to people like them, if they ever want it: {standing.hires(scene)}.")
        elif alone:
            came = f"{name} has done it alone, by {data['way']}, and there was nobody to ask"
            then = (f"In the weeks before, {name} had got together what somebody with qi starts with, a piece here and a piece there: {given}. In the same places they have heard who gives work to people like them: {standing.hires(scene)}. "
                    f"Nobody else may hear of this. From tonight {name} is {belongs['is']}.")
        elif "way" in data:
            came = f"{name} has done it without any sect, by this way: {data['way']}"
            then = (f"Then {data['teacher']} hands over what was kept for whoever came through: {given}, and tells them who gives work to people like them: {standing.hires(scene)}. "
                    f"Nobody else may hear of this. From tonight {name} is {belongs['is']}.")
        else:
            host = land["host"].split(",")[0]
            came = f"{entered}. {'It is evening, and tomorrow morning the days at school begin. ' if 'school' in data else ''}{land['host']}, gave them {belongs['gives']}"
            then = f"Then {host} {belongs['enters']}. They hand over what everybody gets who is new there: {given}. They show {name} how to find their bed in {belongs['mat']} and give them {belongs['wears']}."
            news = f"{name} was entered in the register of the {land['sect']} and woken." if "school" in data else f"{name} passed the trial of the {land['sect']} and was taken in."
            self.world.happened(news, place=scene.place["id"], region=scene.party["region"], reach="town", about=scene.ids)
            self.world.learns([one["id"]], self.world.named(belongs["mat"], "place")["id"])
        for item in gear:
            self.world.learns([one["id"]], self.world.add("item", item, holder=one["id"], region=scene.party["region"]))
        if gear:
            marks.append({"type": "got", "text": f"{name} now carries: {', '.join(gear)}"})
        scene.on_coin(marks, name, coin, "for what a new cultivator starts with")
        self._marks(party_id, marks)
        teller = gm.TOLD_ALONE if alone or data.get("road") else gm.TOLD_BY.format(host=data["teacher"] if "way" in data else host, name=name)
        powers = [f"{aspect}, on the path of {' and '.join(one['body']['paths'])}. {calling.told()[aspect]['does']}",
                  *(f"{each['name']}{'' if each['aspect'] in (None, dao.every()[aspect]['record']) else ' (out of what they did at home, and woken along with it)'}: {each.get('plain') or arts.does(each)}" for each in arts.known(one)),
                  arts.pools(one), arts.recovery(one)]
        data["awakened"] = True
        if data.get("road"):
            return f"({came}. The scripture: {method['text']} {teller} {' '.join(powers)} {then})"
        then += " Say in a word what each strange thing is for. The rest of the evening is theirs."
        return f"({came}. The scripture: {method['text']} {gm.AWAKES.format(name=name, powers=chr(10).join(powers), then=then, teller=teller)})"

    def _lesson(self, party_id: int, scene: gm.Scene, heard: tuple) -> str:
        return calling.answers(scene, *heard)

    def _depth(self, party_id: int, scene: gm.Scene, choice: str) -> str:
        return self._rolled(party_id, scene, forbidden.act, choice)

    def _errand(self, party_id: int, scene: gm.Scene, title: str) -> str:
        if title == hidden.SHORT:
            title = hidden.commission(scene)
        return self._told_and_marked(party_id, scene, standing.take, title)

    def _again(self, party_id: int, scene: gm.Scene, title: str) -> str:
        return self._told_and_marked(party_id, scene, standing.again, title)

    def _cross(self, party_id: int, scene: gm.Scene, title: str) -> str:
        return self._told_and_marked(party_id, scene, crossing.go, title)

    def _camp(self, party_id: int, scene: gm.Scene, title: str) -> str:
        return self._told_and_marked(party_id, scene, wilds.brought, title)

    def _leave(self, party_id: int, scene: gm.Scene, title: str) -> str:
        return self._told_and_marked(party_id, scene, bands.leaves, title)

    def _challenge(self, party_id: int, scene: gm.Scene, title: str) -> str:
        return self._told_and_marked(party_id, scene, bands.challenge, title)

    def _steer(self, party_id: int, scene: gm.Scene, answer: str) -> str:
        return self._rolled(party_id, scene, crossing.steer, answer)

    def _paper(self, party_id, scene, choice):
        return self._rolled(party_id, scene, papers.act, choice)

    def _contact(self, party_id, scene, choice):
        return self._rolled(party_id, scene, webs.contact, choice)

    def _livelihood(self, party_id, scene, choice):
        return self._rolled(party_id, scene, lives.act, choice)

    def _game(self, party_id, scene, choice):
        return self._rolled(party_id, scene, games.act, choice)

    def _feast(self, party_id, scene, choice):
        return self._rolled(party_id, scene, feasts.act, choice)

    def _walker(self, party_id, scene, choice):
        return self._told_and_marked(party_id, scene, walkers.act, *choice)

    def _attend(self, party_id, scene, choice):
        return self._rolled(party_id, scene, lessons.attend, choice)

    def _walk(self, party_id: int, scene: gm.Scene, text: str) -> str:
        return self._told_and_marked(party_id, scene, walking.walk, text)

    def _local(self, party_id: int, scene: gm.Scene, text: str) -> str:
        return self._rolled(party_id, scene, walking.local, text)

    def _travel(self, party_id: int, scene: gm.Scene, title: str) -> str:
        return self._told_and_marked(party_id, scene, crossing.travels, title)

    def _pill(self, party_id: int, scene: gm.Scene, _) -> str:
        return self._rolled(party_id, scene, standing.swallow)

    def _market(self, party_id: int, scene: gm.Scene, title: str) -> str:
        return self._told_and_marked(party_id, scene, meets.go, title)

    def _homeward(self, party_id: int, scene: gm.Scene, words: str) -> str:
        return self._told_and_marked(party_id, scene, meets.home, words, self._judge)

    def _visit(self, party_id, scene, name):
        return self._doorway(party_id, scene, "visit | " + name)

    def _doorway(self, party_id, scene, choice):
        return self._told_and_marked(party_id, scene, inns.act, choice, self._judge)

    def _aside(self, party_id, scene, name):
        return self._told_and_marked(party_id, scene, purse.aside, name)

    def _wish(self, party_id, scene, words):
        return self._told_and_marked(party_id, scene, purse.commission, words, self._judge)

    def _instalment(self, party_id, scene, choice):
        return self._told_and_marked(party_id, scene, purse.instalment, choice)

    def _smith(self, party_id, scene, key):
        return self._told_and_marked(party_id, scene, purse.smith, key)

    def _dues(self, party_id, scene, unit):
        scene.actor["data"]["pay_merit"] = unit == "merit"
        return f"(The clerk will take the next dues in {unit}.)"

    def _claim(self, party_id, scene, how):
        told = self._rolled(party_id, scene, purse.answer, how)
        pace.clear(scene)
        return told

    def _buy(self, party_id: int, scene: gm.Scene, name: str) -> str:
        return self._told_and_marked(party_id, scene, standing.buy, name)

    def _search(self, party_id, scene, who):
        return self._told_and_marked(party_id, scene, treasures.search, who)

    def _sell(self, party_id: int, scene: gm.Scene, name: str) -> str:
        return self._told_and_marked(party_id, scene, standing.sell, name)

    def _bouts(self, party_id: int, scene: gm.Scene, how: str) -> str:
        return self._told_and_marked(party_id, scene, great.enter, how)

    def _sale(self, party_id: int, scene: gm.Scene, _) -> str:
        return self._told_and_marked(party_id, scene, great.visit)

    def _bid(self, party_id: int, scene: gm.Scene, most: str) -> str:
        return self._told_and_marked(party_id, scene, great.bid, most)

    def _war(self, party_id: int, scene: gm.Scene, _) -> str:
        return self._told_and_marked(party_id, scene, war.goes)

    def _yard(self, party_id: int, scene: gm.Scene, _) -> str:
        return self._told_and_marked(party_id, scene, stones.comes)

    def _stone(self, party_id: int, scene: gm.Scene, name: str) -> str:
        return self._told_and_marked(party_id, scene, stones.buy, name)

    def _cut(self, party_id: int, scene: gm.Scene, _) -> str:
        return self._told_and_marked(party_id, scene, stones.cut)

    def _deal(self, party_id: int, scene: gm.Scene, _) -> str:
        return self._told_and_marked(party_id, scene, stones.cut, True)

    def _hall(self, party_id: int, scene: gm.Scene, title: str) -> str:
        return self._told_and_marked(party_id, scene, halls.goes, title)

    def _named(self, scene: gm.Scene, said: str) -> tuple | None:
        """The one thing that the player's words do, out of all that can be done where they are."""
        return delves.meant(scene, said, self._judge) or writing.meant(scene, said, self._judge) or folds.fits(scene, said, self._judge) or (("bid", most) if (most := great.bids(scene, said, self._judge)) else standing.meant(scene, said, self._judge, great.meant(scene) | stones.meant(scene) | crossing.meant(scene, said) | wilds.meant(scene, said) | wilds.guides(scene, said) | hidden.leads(scene, said) | veins.meant(scene, said) | vast.meant(scene, said) | halls.meant(scene, said) | caves.meant(scene, said) | doors.meant(scene) | mysteries.meant(scene, said) | powers.meant(scene, said) | heaven.meant(scene, said) | forming.meant(scene, said) | manuals.meant(scene) | libraries.meant(scene, said) | tongues.meant(scene, said) | journal.meant(scene) | sect.meant(scene, said) | folds.meant(scene, said) | herbs.meant(scene, said)))

    def _next(self, scene: gm.Scene, plan: list, done: list[str], named) -> tuple | None:
        """The next thing that the player's words do. ``plan`` is what they have said and is still to come, in its order: words, and the night or the hours of meditation that were found among them."""
        while plan:
            if isinstance(plan[0], tuple):
                return plan.pop(0)
            if len(plan) == 1:  # what stands before a night has been read already
                plan[:] = pace.rests(scene, plan[0], self._judge, done)
            if isinstance(plan[0], str):
                if deed := named(scene, plan[0]):
                    return deed
                plan.pop(0)

    def _then(self, scene: gm.Scene, plan: list, done: list[str]) -> tuple | None:
        """Whoever says where they go and what they do there has said two or three things, and all of them happen, one after the other."""
        if not {"threat", "market"} & scene.party["data"].keys() and not great.busy(scene):
            return self._next(scene, plan, done, self._named if done[-1] in RESTS else lambda scene, said: standing._means(said, self._judge, {
                name: row for name, row in (veins.meant(scene, said) | libraries.meant(scene, said) | inns.meant(scene, said) | vast.meant(scene, said) | standing.trades(scene, said)).items() if row[0] not in done}))

    def _sitting(self, scene: gm.Scene, hours: str, words: str) -> tuple:
        return f"{standing.called(scene, hours, self._judge)} | {hours}", groves.judge(scene, words, self._judge, sits=True)

    def _vein(self, party_id: int, scene: gm.Scene, choice: str) -> str:
        return self._rolled(party_id, scene, veins.act, choice, self._judge)

    def _trail(self, party_id: int, scene: gm.Scene, choice: str) -> str:
        return self._told_and_marked(party_id, scene, hidden.sign, choice)

    def _cave(self, party_id: int, scene: gm.Scene, title: str) -> str:
        return self._rolled(party_id, scene, caves.goes, title)

    def _door(self, party_id: int, scene: gm.Scene, _) -> str:
        return self._told_and_marked(party_id, scene, doors.asks, "")

    def _fathom(self, party_id: int, scene: gm.Scene, title: str) -> str:
        return self._rolled(party_id, scene, folds.fathom, title)

    def _track(self, party_id: int, scene: gm.Scene, title: str) -> str:
        return self._rolled(party_id, scene, beasts.track, title)

    def _cargo(self, party_id: int, scene: gm.Scene, choice: str) -> str:
        return self._rolled(party_id, scene, cargo.act, choice)

    def _delve(self, party_id, scene, choice):
        return self._told_and_marked(party_id, scene, delves.act, choice)

    def _vast(self, party_id: int, scene: gm.Scene, choice: str) -> str:
        roll, told = self._told_and_marked(party_id, scene, vast.act, choice)
        if roll:
            self._line(party_id, "roll", scene.actor["id"], roll["text"], roll)
            told += f"\n({roll['text']})"
        return told

    def _roam(self, party_id: int, scene: gm.Scene, title: str) -> str:
        return self._rolled(party_id, scene, wilds.roam, title)

    def _gather(self, party_id: int, scene: gm.Scene, title: str) -> str:
        return self._rolled(party_id, scene, herbs.gather, title)

    def _eat(self, party_id: int, scene: gm.Scene, name: str) -> str:
        return self._told_and_marked(party_id, scene, herbs.eat, name)

    def _trace(self, party_id: int, scene: gm.Scene, title: str) -> str:
        return self._rolled(party_id, scene, mysteries.looks, title)

    def _accuse(self, party_id: int, scene: gm.Scene, name: str) -> str:
        return self._told_and_marked(party_id, scene, mysteries.accuses, name)

    def _side(self, party_id: int, scene: gm.Scene, title: str) -> str:
        return self._told_and_marked(party_id, scene, heaven.sides, title) or self._told_and_marked(party_id, scene, powers.sides, title)

    def _sign(self, party_id: int, scene: gm.Scene, how: str) -> str:
        return self._told_and_marked(party_id, scene, halls.decides, how)

    def _study(self, party_id: int, scene: gm.Scene, question: str) -> str:
        return self._told_and_marked(party_id, scene, standing.study, question, self._about(question))

    def _practise(self, party_id: int, scene: gm.Scene, name: str) -> str:
        return self._rolled(party_id, scene, arts.practise, name)

    def _examine(self, party_id: int, scene: gm.Scene, book: str) -> str:
        return self._rolled(party_id, scene, manuals.examine, book)

    def _mend(self, party_id: int, scene: gm.Scene, book: str) -> str:
        return self._rolled(party_id, scene, manuals.mend, book)

    def _train(self, party_id: int, scene: gm.Scene, book: str) -> str:
        return self._rolled(party_id, scene, manuals.train, book)

    def _ponder(self, party_id: int, scene: gm.Scene, what: str) -> str:
        return self._rolled(party_id, scene, journal.ponder, what)

    def _learn(self, party_id: int, scene: gm.Scene, what: str) -> str:
        return self._rolled(party_id, scene, journal.learn, what)

    def _tongue(self, party_id, scene, what):
        return self._told_and_marked(party_id, scene, tongues.act, what)

    def _library(self, party_id: int, scene: gm.Scene, what: str) -> str:
        return self._rolled(party_id, scene, libraries.act, what)

    def _seek(self, party_id: int, scene: gm.Scene, what: str) -> str:
        return self._rolled(party_id, scene, journal.seek, what)

    def _note(self, party_id: int, scene: gm.Scene, text: str) -> str:
        """What the player writes in the journal themselves, or strikes out of it. Nobody sees it, so nothing is told."""
        self.world.bodies.note(scene.actor, text)
        return ""

    def _lead(self, party_id: int, scene: gm.Scene, way: str) -> str:
        """Of two Ways that they have learned as much of, somebody follows this one. Nobody sees it, so nothing is told."""
        scene.actor["data"]["leads"] = way
        return ""

    def _works(self, party_id: int, scene: gm.Scene, path: str) -> str:
        """Of their paths they work on this one. Nobody sees it, so nothing is told."""
        scene.actor["data"]["works"] = path
        return ""

    def _retitle(self, party_id, scene, chosen):
        writing.retitle(scene, chosen)
        return ""

    def _scribe(self, party_id, scene, draft):
        return self._rolled(party_id, scene, writing.record, draft)

    def _copy(self, party_id, scene, item):
        return self._rolled(party_id, scene, writing.copy, item)

    def _givebook(self, party_id, scene, chosen):
        return self._rolled(party_id, scene, writing.give, chosen)

    def _donate(self, party_id, scene, item):
        return self._rolled(party_id, scene, writing.leave, item)

    def _forge(self, party_id: int, scene: gm.Scene, design: str) -> str:
        return self._rolled(party_id, scene, own.forge, design)

    def _taught(self, party_id: int, scene: gm.Scene, what: str) -> str:
        return self._rolled(party_id, scene, manuals.taught, what)

    def _rise(self, party_id: int, scene: gm.Scene, chosen: str) -> str:
        """The attempt at the next level, where they sleep or where it is quiet."""
        return self._rolled(party_id, scene, standing.climb, chosen, self._judge)

    def _ready(self, party_id: int, scene: gm.Scene, how: str) -> str:
        """Something made ready before the attempt at a new realm."""
        return self._rolled(party_id, scene, standing.prepare, how)

    def _name(self, party_id: int, scene: gm.Scene, _) -> str:
        """Ask in a town what is forming in the character."""
        return self._rolled(party_id, scene, forming.asked, _)

    def _treat(self, party_id: int, scene: gm.Scene, name: str) -> str:
        return self._rolled(party_id, scene, scars.treat, name)

    def _course(self, party_id: int, scene: gm.Scene, name: str) -> str:
        rolls, told = self._told_and_marked(party_id, scene, courses.attend, name)
        for who, roll in rolls:
            self._line(party_id, "roll", who, roll["text"], roll)
        return told

    def _homework(self, party_id: int, scene: gm.Scene, chosen: str) -> str:
        skill, what = chosen.split(" | ", 1)
        return self._told_and_marked(party_id, scene, courses.work, what, skill)

    def _chore(self, party_id: int, scene: gm.Scene, title: str) -> str:
        return self._rolled(party_id, scene, sect.chore, title)

    def _hearing(self, party_id: int, scene: gm.Scene, how: str) -> str:
        return self._rolled(party_id, scene, sect.hearing, how)

    def _pupil(self, party_id: int, scene: gm.Scene, chosen: str) -> str:
        return self._rolled(party_id, scene, sect.pupil, chosen)

    def _petition(self, party_id: int, scene: gm.Scene, what: str) -> str:
        return self._told_and_marked(party_id, scene, sect.petition, what)

    def _quit(self, party_id: int, scene: gm.Scene, what: str) -> str:
        return self._told_and_marked(party_id, scene, sect.quits, what)

    def _know(self, party_id: int, scene: gm.Scene, said: str) -> str:
        return self._told_and_marked(party_id, scene, standing.know, said)

    def _settle(self, party_id: int, scene: gm.Scene, chosen: str) -> str:
        """After Heaven's storm, the form that the new realm takes."""
        return self._told_and_marked(party_id, scene, standing.settle, chosen)

    def _hide(self, party_id: int, scene: gm.Scene, chosen: str) -> str:
        return self._told_and_marked(party_id, scene, souls.hide, chosen)

    def _unearth(self, party_id: int, scene: gm.Scene, which: str) -> str:
        return self._told_and_marked(party_id, scene, souls.unearth, which)

    def _inscribe(self, party_id: int, scene: gm.Scene, _) -> str:
        return self._told_and_marked(party_id, scene, souls.inscribe)

    def _tablet(self, party_id: int, scene: gm.Scene, which: str) -> str:
        return self._told_and_marked(party_id, scene, souls.learn, which)

    def _rolled(self, party_id: int, scene: gm.Scene, does, *asked) -> str:
        roll, text = self._told_and_marked(party_id, scene, does, *asked)
        if roll:
            self._line(party_id, "roll", scene.actor["id"], roll["text"], roll)
        return text

    def _told_and_marked(self, party_id: int, scene: gm.Scene, does, *asked):
        """Let the rules settle something, note what the player should be told, and return what the game master is told."""
        marks, one, led = [], scene.actor, "aspect" in scene.actor["data"] and dao.leads(scene.actor)
        told = does(scene, marks, *asked)
        if led and led != (now := dao.leads(one)):
            marks.append({"type": "done", "text": f"The {now} leads {one['name']} now: they have learned more of it than of any other"})
        self._marks(party_id, marks)
        return told

    # Between turns

    def _meet(self, scene: gm.Scene, prose: str) -> None:
        """Whoever is named in a passage has been heard of by whoever acts in this scene."""
        families.met(scene, prose)
        meets.hears(scene, prose)
        vast.hears(scene, prose)
        low = prose.lower()
        for row in self.world.rows("SELECT id,name FROM thing WHERE kind IN ('person','place','faction','item') AND region=? AND length(name)>3 AND NOT (kind='place' AND json_extract(data,'$.band') IS NOT NULL)", scene.party["region"]):
            if row["name"].lower() in low:
                scene.learns(row["id"])

    def _embed(self, texts: list[str], patience: float = 10) -> list[list[float]]:
        """What each text means. Whatever is asked again takes the time only once."""
        old = self.meant
        known, new = {text: old[text] for text in texts if text in old}, [text for text in dict.fromkeys(texts) if text not in old]
        for at in range(0, len(new), READS):
            known |= zip(new[at:at + READS], models.embed(new[at:at + READS], patience))
        self.meant = dict([*(old | known).items()][-REMEMBERS:])
        return [known[text] for text in texts]

    @lru_cache(maxsize=32)
    def _about(self, text: str) -> list[float] | None:
        """What something said in the story is about. The player is waiting for this, and shared words alone still find most of it."""
        try:
            return self._embed([f"task: search result | query: {text}"], 1)[0]
        except OSError:
            return None

    def _read(self) -> None:
        """Give new records and pages their meaning. A new book takes minutes, and nobody's turn waits for it: whoever is reading already finds the new records too."""
        if self.reading.acquire(blocking=False):
            try:
                while rows := self.world.unread():
                    self.world.keep_vectors([row["ref"] for row in rows], self._embed([f"title: none | text: {row['text']}" for row in rows], 60))
            except OSError:
                pass  # the next turn tries again
            finally:
                self.reading.release()

    def write(self, region: str) -> None:
        """Have new events written for this land, if there are too few that nobody has met yet."""
        self.pen.submit(self._write, region)

    def _write(self, region: str) -> None:
        try:
            if model := models.writer(self.folder, self.model()):
                heaven.write(self.world, lambda system, words: models.ask(model, system, [words], limit=3200, heat=0.9))
                crews = [title for title, row in self.world.setting("crews", {}).items() if row["land"] == region and row["boss"] and len(row["done"]) == 5]
                for kind in self.world.fresh.lacks(region, crews):
                    self.world.fresh.write(region, kind, lambda system, words: models.ask(model, system, [words], limit=3200, heat=0.9))
        except OSError:
            pass  # after the next turn it tries again

    def _ahead(self, party_id: int, player_id: int, model: dict) -> None:
        """While the player reads, have the model read the page the next turn begins with."""
        if not self.live[party_id]["busy"] and not ordeal(self.world.thing(player_id)):
            scene = gm.Scene(self.world, party_id, player_id)
            models.ahead(model, scene.system(), scene.page(self._about(scene.last)))

    def _tidy(self, scene: gm.Scene, model: dict) -> None:
        """Give new records their meaning, and fold old lines into a summary."""
        self._read()
        try:
            told = scene.lines
            old = [line for line in told if line["id"] <= scene.party["data"].get("ashore", 0)]  # whoever has gone to another land has left all that behind
            if old or len(told) > gm.ENOUGH:
                old = old or told[:-gm.KEEP]
                text = self._says(model, gm.RECAP, ["\n\n".join(scene.said(line) for line in old if line["kind"] not in ("ask", "aside", "note"))], limit=220, heat=0.3)
                with self.world.saving():
                    row = self.world.db.execute("INSERT INTO summary(party,upto,at,text) VALUES(?,?,?,?)",
                                                (scene.actor["id"], old[-1]["id"], old[0]["at"], text.strip())).lastrowid
                    self.world._index(f"s{row}", text)
        except OSError:
            pass  # the next turn tries again

    # What the player may see

    def today(self, player_id: int) -> dict:
        """Where they are and what they did today, for whoever has looked away. It is no move, and nothing of it goes into the story."""
        scene = gm.Scene(self.world, self.world.thing(player_id)["data"]["party"], player_id)
        return gm.day(self._says(self.model(), gm.TODAY, [scene.today()], heat=0.3, shape=gm.TODAY_SHAPE))

    def view(self, party_id: int, player_id: int, before: int | None = None) -> dict:
        world = self.world
        scene = gm.Scene(world, party_id, player_id)
        one, place, free, near = scene.actor, scene.place, not self._held(scene.actor), [other["id"] for other in self._near(scene)]
        rows = world.rows(f"SELECT * FROM (SELECT *, (SELECT name FROM thing WHERE id=who) AS by FROM line WHERE {tale(one)} AND id<? ORDER BY id DESC LIMIT 60) ORDER BY id", before or 2**62)
        lines, more = [read for row in rows if (read := eyes.reads(row, player_id, one["name"]))], len(rows) == 60
        if before:
            return {"lines": lines, "more": more}
        scene.local_prices = sagas.prices(scene)
        known = world.things("id IN (SELECT thing FROM knows WHERE who=?) ORDER BY pinned DESC, id DESC", one["id"])
        inside = world.thing(place["place"]) if place["place"] else None
        data = one["data"].copy()
        for private in ("lives", "read_papers", "parting", "stay", "joining", "kept_feast", "webs", "movements", "closer", "lived_here", "waiting_for", "later", "recognised", "orders", "signs_of_qi", "stones", "trail"):
            data.pop(private, None)
        if "errand" in data and ({"rooms", "mouth"} & data["errand"]["is"].keys() or data["errand"]["is"].get("own") == "family"):
            del data["errand"]  # standing.view tells only what is known of it

        painted = {path.stem for path in (world.folder / "pictures").glob("*.jpg")}

        if str(player_id) in painted:
            data["face_version"] = str((world.folder / "pictures" / f"{player_id}.jpg").stat().st_mtime_ns)

        def card(row: dict) -> dict:
            at = world.thing(row["place"] or row["holder"] or 0)
            bond = world.one("SELECT score,why FROM bond WHERE person=? AND toward=?", row["id"], one["id"])
            return {"id": row["id"], "kind": row["kind"], "name": row["name"], "about": row["about"], "state": row["state"], "pinned": row["pinned"],
                    "at": at and at["name"], "held": bool(at) and at["kind"] in ("person", "player"), "facts": world.notes(row["id"], "fact", 20), "history": world.notes(row["id"], "change", 20), "bond": bond,
                    **({"cargo": row["about"]} if "cargo" in row["data"] else {}),
                    **({"treasure": slips.card(one, row) if row["data"]["treasure"]["kind"] == "slip" else treasures.text(row), "jade": row["data"]["treasure"]["kind"] == "slip", "label": treasures.label(row), "eat": "gift" in row["data"]["treasure"]} if "treasure" in row["data"] else {}),
                    "events": [event["text"] for event in world.remembers(row["id"], 8, one["id"])] if row["kind"] in ("person", "item") else [],
                    "here": row["place"] == place["id"] and row["state"] not in GONE, "face": str(row["id"]) in painted}

        heard = world.rows("SELECT e.text,e.at FROM event e JOIN heard h ON h.event=e.id WHERE h.who=? ORDER BY e.id DESC LIMIT 20", one["id"])
        return {
            "world": self.number, "game": games.view(scene), "skip": pace.free(scene),
            "party": party_id, "clock": clock_label(world.now), "elapsed": scene.elapsed, "season": days.season(scene.land, world.now, world), "hour": world.now % 1440 // 60, "region": {key: scene.land[key] for key in ("key", "name", "native", "hanzi", "tribe")}, "map": atlas.view(scene), "country": walking.view(scene, known),
            "place": {"id": place["id"], "name": place["name"], "about": place["about"], "in": inside and inside["name"]},
            "gate": pace.eligible(scene) and (place["name"] == scene.land["gate"] or "bell" in one["data"]),
            "offer": self._offered(one["data"], scene.land["paths"]) if one["data"]["trial"] == "offered" else None,
            "delves": delves.view(scene), "vast": vast.view(scene), "forbidden": forbidden.view(scene), "springs": springs.view(scene), "groves": groves.view(scene), "veins": list(veins.view(scene)), "seats": list(veins.choices(scene)),
            "way": {**dao.every()[leads := dao.leads(one)], "does": calling.told()[one["data"]["aspect"]]["does"], "even": [name for name in dao.first(one) if name != leads]} if "aspect" in one["data"] else None, "nature": dao.view(one), "sits": standing.sits(scene),
            "search": [{"id": foe["id"], "name": foe["name"]} for foe in treasures.fallen(scene) if treasures.spoils(scene, foe)] if not fight.helpless(scene) else [],
            "livelihood": lives.view(scene), "papers": papers.view(one), "daily": creeds.daily(scene),
            "money": purse.view(scene), "doors": inns.view(scene), "tongues": tongues.view(scene),
            "standing": standing.view(scene), "crew": bands.view(scene), "camps": wilds.cards_of_camps(scene), "sect": sect.view(scene), "scars": scars.view(scene), "born": peoples.view(scene.actor), "core": cores.view(scene.actor), "forming": forming.view(scene), "own": own.view(scene), "writing": writing.view(scene), "great": great.view(scene), "stones": stones.view(scene), "roads": [*roads.view(scene), *beasts.view(scene), *herbs.view(scene)], "halls": halls.view(scene), "caves": caves.view(scene), "door": doors.view(scene), "riddles": mysteries.view(scene), "schemes": powers.view(scene) + heaven.view(scene), "cities": crossing.cities(scene), "wilds": wilds.view(scene), "wall": walls.view(scene), "stays": scene.stays or "First comes what you have begun." * bool(great.busy(scene)), "crossings": crossing.view(scene), "arts": arts.view(one, scene.world.now), "heights": heights.gifts(one), "library": libraries.view(scene), "manuals": manuals.view(scene), "journal": journal.view(scene), "memories": journal.memories(scene), "lanes": lanes.view(one), "fight": fight.view(scene), "soul": souls.view(scene),
            "you": {"id": one["id"], "name": one["name"], "state": one["state"], "face": str(one["id"]) in painted, **data, "trial": scene.rank, "purse": mortal.coins(one["data"]["coin"]),
                    "tells": trial.tells(scene.land, one["data"]["climb"]) if scene.rank == "climbing" else "", "question": calling.asked(one["data"]) if one["data"]["trial"] == "weighing" else None, "beaten": fight.helpless(scene),
                    "level": one["body"]["level"], "hp": mortal.hp(one), "max_hp": one["body"]["hp"], "trained": mortal.trained(one),
                    "mods": {key: mortal.signed(mortal.mod(score)) for key, score in one["body"]["scores"].items()},
                    "items": [card(item) for item in scene.items(one["id"])]},
            "others": [{"id": other["id"], "name": other["name"], "state": other["state"], **friends.card(other), "wears": other["data"]["wears"]}
                       for other in scene.players if other["id"] != one["id"]],
            "elsewhere": [{"id": other["id"], "name": other["name"], **friends.card(other), "near": other["id"] in near}
                          for other in world.things("kind='player' AND state='' AND region=? ORDER BY id", scene.party["region"]) if other["data"]["party"] != party_id],
            "free": free, "voices": voice.VOICES, "pictures": {"on": world.setting(f"pictures {one['id']}") is not False, "lines": [row["id"] for row in world.rows(f"SELECT id FROM line WHERE {tale(one)} AND who={player_id} AND json_extract(data,'$.picture') ORDER BY id DESC")]},
            "known": [card(row) for row in known], "promises": [{"name": row["name"], "about": row["about"], "state": row["state"]} for row in
                      world.things("kind='promise' AND holder=? ORDER BY state!='', id DESC LIMIT 30", one["id"])],
            "news": heard, "lines": lines, "more": more, "live": self._now(party_id, player_id)}

    def _held(self, one: dict, goes: bool = True) -> bool:
        """Whether a character is in the middle of something that nobody walks into: a trial, a waking, a storm. Whoever ``goes`` is held by more: their own war, school or gate, the ring, a fight, or lying there beaten.
        A friend's war lets them go between two pushes."""
        data, party = one["data"], self.world.thing(one["data"]["party"])["data"]
        if data["trial"] in ("climbing", "weighing", "offered") or {"storm", "open"} & data.keys():
            return True
        if goes and one["id"] in party.get("game", {}).get("players", ()):
            return True
        now = party.get("fight")
        fights = now and one["id"] in sum(now["sides"], []) and ("match" in now or "war" not in self.world.thing(now["who"])["data"])
        return goes and bool({"dying", *great.STEPS} & {key for key in data if data[key]} or fights or one["id"] in party.get("mercy", ()) or "ring" in party and one["id"] in great.still(party["ring"]))

    def _near(self, scene: gm.Scene) -> list[dict]:
        """The other players' characters to whom somebody can go right now: in the same town, with others or alone."""
        if self._held(scene.actor):
            return []
        return [one for one in self.world.things("kind='player' AND state='' AND region=? ORDER BY id", scene.party["region"])
                if one["data"]["party"] != scene.party["id"] and self.world.town(one["place"]) == self.world.town(scene.place["id"]) and not self._held(one, False)]

    def _offered(self, data: dict, odd: dict) -> dict:
        """Everything that somebody chooses when they wake, and what people in this land make of the ``odd`` paths. Whoever has woken by a book has chosen their path and scripture with it."""
        book = dao.methods().get(data.get("book"))
        ways = [{**dao.aspects()[way["name"]], **calling.told()[way["name"]], **way} for way in data["offer"]["ways"]]
        first = self.world.bodies.offer(data["background"], [way["name"] for way in ways])
        opens = [[home["art"] for home in first["homes"]], *(row["arts"] for paths in first["ways"].values() for row in paths.values()), *(keys for home in first["homes"] for keys in home["arts"].values())]
        rests = {path: mortal.key({**data, "path": path}) for path in dao.PATHS}
        return {"odd": odd, "rests": {path: f"{key}, {mortal.signed(mortal.mod(data['abilities'][key]))}" for path, key in rests.items()},
                "ways": [{**way, "paths": sorted((path for path in first["ways"][way["name"]] if not book or path in book["paths"]), key=lambda path: (path in odd, -data["abilities"][rests[path]])), "opens": first["ways"][way["name"]], "scriptures": {path: [book] if book else dao.suited(way["name"], path, "way" in data) for path in first["ways"][way["name"]]}} for way in ways],
                "homes": first["homes"],
                "arts": {path: {key: arts.art(key, ("tianxia.path." + mortal.slug(path),)) for key in {key for keys in opens for key in keys}} for path in dao.PATHS},
                "kits": {path: mortal.kits(path) for path in dao.PATHS}}

    def about(self) -> dict:
        """This world as the front page shows it, with what people there talk about."""
        world = self.world
        talk = lambda land: world.one("SELECT text FROM event WHERE reach!='here' AND region=? ORDER BY at DESC, id DESC LIMIT 1", land)
        return {"number": self.number, "reign": world.reign, "clock": clock_label(world.now), "season": {land: days.season(mortal.region(land), world.now)["name"] for land in mortal.LANDS},
                "talk": {land: said["text"] for land in mortal.LANDS if (said := talk(land))}}

    def lives(self) -> list[dict]:
        """Every character in this world, the latest played first."""
        world, out = self.world, []
        for row in world.things("kind='player' AND state!='gone' ORDER BY id DESC"):
            place = world.thing(row["place"])
            out.append({"id": row["id"], **friends.card(row), "world": self.number, "party": row["data"]["party"], "name": row["name"], "hanzi": row["data"]["hanzi"], "about": row["about"],
                        "background": row["data"]["background"], "state": row["state"], "place": place and place["name"], "region": row["region"], "sect": row["data"]["sect"],
                        "once": row["data"].get("past", {}).get("name"), "returns": row["state"] == "dead" and souls.free({**row, "body": world.bodies.of(row)}),
                        "trial": row["data"]["trial"], "school": row["data"].get("school", 0) > world.now // DAY, "played": world.thing(row["data"]["party"])["data"]["last"]})
        return sorted(out, key=lambda one: (one["state"] == "dead", -one["played"], -one["id"]))
