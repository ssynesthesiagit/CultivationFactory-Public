"""The world file: everything that exists, everything that happened, and who knows it.

Records are never deleted. A thing that is lost, broken or dead keeps its row and changes its ``state``; each change is
kept as a note. All characters in a world share its one clock.
"""
from __future__ import annotations

import array
from collections.abc import Iterable
from contextlib import closing, contextmanager
from functools import cached_property, lru_cache
import json
from math import sumprod
from pathlib import Path
import random
import re
import sqlite3
import threading
import time

HOUR, DAY = 60, 1440
DEEP = 4  # from here on, somebody trusts or hates
COUNT = {word: number for number, word in enumerate("one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split(), 1)} \
    | {word: number for number, word in zip(range(20, 101, 10), "twenty thirty forty fifty sixty seventy eighty ninety hundred".split())} | {"dozen": 12, "an": 1, "a": 1}


def counted(number: int) -> str:
    """Thirty-four for 34. A shut gate can keep somebody away for hundreds of months."""
    if number > 100:
        hundreds, rest = divmod(number, 100)
        return f"{counted(hundreds)} hundred" + (f" and {counted(rest)}" if rest else "")
    names = {number: word for word, number in reversed(COUNT.items())}
    return names.get(number) or f"{names[number - number % 10]}-{names[number % 10]}"


# How long news takes to reach people elsewhere, by how far it carries. "here" stays with those who saw it.
NEWS_DELAY = {"town": HOUR, "region": 3 * DAY, "rumour": 3 * DAY, "world": 14 * DAY}
SPAN = 1_000_000  # the things of each world are numbered from here on, so that a number alone says which world it is in
GONE = {"dead", "destroyed", "used up", "gone"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS setting(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS thing(
  id INTEGER PRIMARY KEY, kind TEXT, name TEXT, about TEXT DEFAULT '', hidden TEXT DEFAULT '', state TEXT DEFAULT '',
  place INTEGER, holder INTEGER, region TEXT, pinned INTEGER DEFAULT 0, at INTEGER, data TEXT DEFAULT '{}');
CREATE TABLE IF NOT EXISTS note(id INTEGER PRIMARY KEY, thing INTEGER, at INTEGER, kind TEXT, text TEXT);
CREATE TABLE IF NOT EXISTS event(id INTEGER PRIMARY KEY, at INTEGER, place INTEGER, region TEXT, reach TEXT, text TEXT);
CREATE TABLE IF NOT EXISTS part(event INTEGER, thing INTEGER, PRIMARY KEY(event, thing)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS heard(who INTEGER, event INTEGER, PRIMARY KEY(who, event)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS knows(who INTEGER, thing INTEGER, PRIMARY KEY(who, thing)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS bond(person INTEGER, toward INTEGER, score INTEGER, why TEXT, PRIMARY KEY(person, toward));
CREATE TABLE IF NOT EXISTS line(id INTEGER PRIMARY KEY, party INTEGER, at INTEGER, kind TEXT, who INTEGER, text TEXT, data TEXT);
CREATE TABLE IF NOT EXISTS summary(id INTEGER PRIMARY KEY, party INTEGER, upto INTEGER, at INTEGER, text TEXT);
CREATE VIEW IF NOT EXISTS recap AS SELECT *, lag(upto, 1, 0) OVER (PARTITION BY party ORDER BY id) AS since FROM summary;
CREATE TABLE IF NOT EXISTS vector(ref TEXT PRIMARY KEY, v BLOB);
CREATE VIRTUAL TABLE IF NOT EXISTS words USING fts5(text, ref UNINDEXED, tokenize='porter unicode61');
CREATE INDEX IF NOT EXISTS words_ref ON words_content(c1);
CREATE INDEX IF NOT EXISTS thing_name ON thing(name);
CREATE INDEX IF NOT EXISTS thing_place ON thing(place);
CREATE INDEX IF NOT EXISTS thing_holder ON thing(holder);
CREATE INDEX IF NOT EXISTS thing_reign ON thing(name) WHERE kind='world';
CREATE INDEX IF NOT EXISTS note_thing ON note(thing);
CREATE INDEX IF NOT EXISTS part_thing ON part(thing);
CREATE INDEX IF NOT EXISTS line_party ON line(party, id);
DELETE FROM line WHERE kind='sign';
"""

# Every name in its plain form. Only the running game has this: nothing of it goes into the file of the world.
CALLED = """
CREATE TEMP TABLE called(id INTEGER PRIMARY KEY, name TEXT);
INSERT INTO called SELECT id, plain(name) FROM thing;
CREATE INDEX temp.called_name ON called(name);
CREATE TEMP TRIGGER called_new AFTER INSERT ON thing BEGIN INSERT OR REPLACE INTO called VALUES(new.id, plain(new.name)); END;
CREATE TEMP TRIGGER called_anew AFTER UPDATE OF name ON thing BEGIN UPDATE called SET name=plain(new.name) WHERE id=new.id; END;
"""


def clock_label(at: int) -> str:
    hour = at % DAY // HOUR
    names = ((5, "before dawn"), (8, "early morning"), (11, "morning"), (13, "midday"), (16, "afternoon"),
             (18, "late afternoon"), (21, "evening"), (24, "night"))
    return f"Day {at // DAY + 1}, {next(name for end, name in names if hour < end)}"


def listed(people: list[dict]) -> str:
    """Their names in a sentence: "Hu", "Hu and Lan", "Hu, Lan and Qi"."""
    *most, last = [one["name"] for one in people]
    return f"{', '.join(most)} and {last}" if most else last


@lru_cache(maxsize=4096)
def plain(name: str) -> str:
    return re.sub(r"\W+", " ", name.lower().removeprefix("the ").removeprefix("a ").removeprefix("an ")).strip()


TITLES = set("The Elder Senior Junior Sister Brother Master Mistress Mister Auntie Uncle Granny Old Young Little Doctor Clerk Sergeant Captain Steward Deacon Lord Lady Grandmother Mother Reader Smith Bonesetter Diver Notcher Sweeper Keeper Scroll Bath Bellows Bell Ash Second Big".split())
WORDS = set("""He You An Long Sun Song A Across After All And Another Around As At Before Behind Below Between Beyond Both By Down Each Eight Every Five For Four From Half Here Her His
I In Into It Its Just Last My Nearly Nine No Nobody Not Now Of On Once One Only Or Out Over Seven She Six So Some Still Ten That Their Them Then There They This Three Through To Two Under Up What When Where Who With""".split())  # family names that are words too, and words that begin any sentence


@lru_cache(maxsize=4096)
def _parts(name: str) -> frozenset[str]:
    return frozenset(plain(name).split())


def named(name: str, text: str) -> bool:
    """Whether a text speaks of the one with this name: a part of the name with its capital, or all of it. A title alone could be anybody's."""
    return bool(({part for part in name.split() if part[0].isupper()} - TITLES - WORDS) & set(re.findall(r"\w+", text))) or plain(name) in plain(text)


def without(people: list[dict], text: str) -> str:
    """The words of a text that are in the name of none of these."""
    taken = {word for one in people for word in one["name"].split()}
    return " ".join(word for word in re.findall(r"\w+", text) if word not in taken)


def own(one: dict, promise: dict) -> bool:
    """Whether they have given this promise themselves. Many are given to them by somebody else. What the dead ask for (manuals.py) is always theirs to keep."""
    names, (giver, _, taker) = {"you", *plain(one["name"]).split()}, promise["name"].partition(" to ")
    gave, takes = (len(names & set(plain(part).split())) for part in (giver, taker))
    return "else" in promise["data"] or gave > 0 and gave >= takes


def tale(one: dict, first: str = "id", last: str = "id") -> str:
    """Which lines tell the story of this character or party, as a condition for SQL.
    Whoever has come over from another party brings along what was told there (``before``), and has read nothing here from before they came (``since``)."""
    data = one["data"]
    stretches = [*data.get("before", []), [data.get("party", one["id"]), data.get("since", -1), 2**62]]
    return "(" + " OR ".join(f"party={party} AND {first}>{since} AND {last}<={until}" for party, since, until in stretches) + ")"


def recaps(one: dict) -> str:
    """The summaries that tell nothing but their story: each one goes from the line after ``since`` to the line ``upto``."""
    return f"SELECT * FROM recap WHERE {tale(one, 'since+1', 'upto')}"


class Data(dict):
    """What a record holds, and ``was``: how it stood in the world when it was read."""
    was = "{}"


def _read(row: dict) -> dict:
    data = Data(json.loads(row["data"]))
    data.was = row["data"]
    return {**row, "data": data}


class World:
    def __init__(self, folder: Path):
        folder.mkdir(parents=True, exist_ok=True)
        self.folder = folder
        self.lock, self.deep = threading.RLock(), 0  # and how many savings lie in each other
        self.turn = threading.RLock()  # held by the one turn that is going on in the world, while the others wait for the game master
        self._open()
        if not self.one("SELECT id FROM thing WHERE kind='player' LIMIT 1"):  # nobody has been born here, so it begins once more, with what the game knows today
            self.db.close()
            for file in folder.glob("world.db*"):
                file.unlink()
            self._open()
        with self.saving():
            self.db.execute("INSERT OR IGNORE INTO setting VALUES('country seed', random())")
        self.seed, self.country = self.setting("country seed"), {}
        self._daily_copy()

    def _open(self) -> None:
        self.db = sqlite3.connect(self.folder / "world.db", check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.create_function("plain", 1, plain, deterministic=True)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript(SCHEMA + CALLED)

    def _daily_copy(self) -> None:
        """Keep one copy of the world per day played, the newest fourteen."""
        copies = self.folder / "copies"
        today = copies / time.strftime("world-%Y-%m-%d.db")
        if today.exists() or not self.db.execute("SELECT 1 FROM thing LIMIT 1").fetchone():
            return
        copies.mkdir(exist_ok=True)
        self.db.execute("VACUUM INTO ?", (str(today),))
        for old in sorted(copies.glob("world-*.db"))[:-14]:
            old.unlink()

    @contextmanager
    def saving(self):
        """Everything inside is saved together or not at all."""
        with self.lock:
            self.deep += 1
            try:
                yield
                if self.deep == 1:
                    self.db.commit()
            except BaseException:
                self.db.rollback()
                self.__dict__.pop("sagas", None)
                raise
            finally:
                self.deep -= 1

    @contextmanager
    def waiting(self):
        """Whoever waits for an answer lets the others who play here go on. What is saved together stays together: nobody comes in between."""
        gives = self.turn._is_owned() and not self.lock._is_owned()
        if gives:
            self.turn.release()
        try:
            yield
        finally:
            if gives:
                self.turn.acquire()

    def rows(self, sql: str, *args) -> list[dict]:
        with self.lock:
            return [dict(row) for row in self.db.execute(sql, args)]

    def one(self, sql: str, *args) -> dict | None:
        with self.lock:
            row = self.db.execute(sql, args).fetchone()
            return dict(row) if row is not None else None

    # Settings and the clock

    def setting(self, key: str, default=None):
        row = self.one("SELECT value FROM setting WHERE key=?", key)
        return json.loads(row["value"]) if row else default

    @cached_property
    def sagas(self):
        """One reading for all the days, town cards and counters until a story changes."""
        return self.setting("sagas", {})

    def set(self, key: str, value) -> None:
        if key == "clock":
            from . import walkers
            walkers.advance(self, value)
        self.db.execute("INSERT OR REPLACE INTO setting VALUES(?,?)", (key, json.dumps(value)))
        if key == "clock":
            from . import webs
            webs.deliver(self, value)
        if key == "sagas":
            self.sagas = value

    @property
    def now(self) -> int:
        return self.setting("clock")

    @property
    def reign(self) -> str:
        """Every world has the name of a reign."""
        return self.one("SELECT name FROM thing WHERE kind='world'")["name"]

    # Things

    def thing(self, thing_id: int | None) -> dict | None:
        row = self.one("SELECT * FROM thing WHERE id=?", thing_id)
        return row and _read(row)

    def upto(self, party: int) -> int:
        """The last line of a party. Whoever comes to it now reads what comes after."""
        return self.one("SELECT max(id) AS id FROM line WHERE party=?", party)["id"] or 0

    def things(self, where: str, *args) -> list[dict]:
        return [_read(row) for row in self.rows(f"SELECT * FROM thing WHERE {where}", *args)]

    def add(self, kind: str, name: str, about: str = "", *, hidden="", state="", place=None, holder=None, region=None,
            data=None, at=None) -> int:
        cursor = self.db.execute(
            "INSERT INTO thing(kind,name,about,hidden,state,place,holder,region,at,data) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (kind, name, about, hidden, state, place, holder, region, self.now if at is None else at, json.dumps(data or {})))
        self._index(f"t{cursor.lastrowid}", f"{name}. {about}")
        if "wants" in (data or {}):
            self._index(f"w{cursor.lastrowid}", f"{name}. {data['wants']}")
        return cursor.lastrowid

    def change(self, thing_id: int, why: str = "", **fields) -> None:
        """Change a record and keep what changed in its history."""
        if "data" in fields:
            if "wants" in fields["data"]:
                self._index(f"w{thing_id}", f"{self.thing(thing_id)['name']}. {fields['data']['wants']}")
            if isinstance(data := fields["data"], Data):
                self._catch_up(thing_id, data)
            fields["data"] = json.dumps(data)
            if isinstance(data, Data):
                data.was = fields["data"]
        self.db.execute(f"UPDATE thing SET {','.join(f'{key}=?' for key in fields)} WHERE id=?", (*fields.values(), thing_id))
        if why:
            self.note(thing_id, why, kind="change")
        if fields.get("state") in ("dead", "gone"):
            from . import bands
            bands.lost(self, thing_id)
        if fields.get("state") == "dead":
            from . import webs
            webs.lost(self, self.thing(thing_id))
            for row in self.rows("SELECT person FROM bond WHERE toward=? AND score>=?", thing_id, DEEP):
                self._shaken(row["person"], f"What broke them was the death of {self.thing(thing_id)['name']}.")
        if "name" in fields or "about" in fields:
            row = self.thing(thing_id)
            self._index(f"t{thing_id}", f"{row['name']}. {row['about']}")

    def _catch_up(self, thing_id: int, data: Data) -> None:
        """Take over what another turn has written into this record since it was read, wherever this one has changed nothing."""
        there = self.one("SELECT data FROM thing WHERE id=?", thing_id)["data"]
        if there == data.was:
            return
        was, there = json.loads(data.was), json.loads(there)
        for key in was.keys() | there.keys():
            if was.get(key) != there.get(key) and was.get(key) == data.get(key):
                if key in there:
                    data[key] = there[key]
                else:
                    data.pop(key, None)

    def note(self, thing_id: int, text: str, kind: str = "fact", *, at=None) -> None:
        cursor = self.db.execute("INSERT INTO note(thing,at,kind,text) VALUES(?,?,?,?)", (thing_id, self.now if at is None else at, kind, text))
        if kind == "fact":
            self._index(f"n{cursor.lastrowid}", f"{self.thing(thing_id)['name']}: {text}")

    def forget(self, thing_id: int) -> None:
        """Strike whatever was noted of a thing."""
        for row in self.rows("SELECT id FROM note WHERE thing=? AND kind='fact'", thing_id):
            self._drop(f"n{row['id']}")
        self.db.execute("DELETE FROM note WHERE thing=? AND kind='fact'", (thing_id,))

    def strike(self, thing_id: int) -> None:
        """Take somebody out of the world with everything they had, as if they had never been there."""
        for item in self.things("holder=?", thing_id):
            self.strike(item["id"])
        for ref in (f"t{thing_id}", f"w{thing_id}", *(f"n{row['id']}" for row in self.rows("SELECT id FROM note WHERE thing=?", thing_id))):
            self._drop(ref)
        for table, column in (("thing", "id"), ("note", "thing"), ("part", "thing"), ("knows", "thing"), ("bond", "person")):
            self.db.execute(f"DELETE FROM {table} WHERE {column}=?", (thing_id,))

    def notes(self, thing_id: int, kind: str, limit: int = 8) -> list[str]:
        return [row["text"] for row in self.rows(
            "SELECT text FROM (SELECT id,text FROM note WHERE thing=? AND kind=? ORDER BY id DESC LIMIT ?) ORDER BY id",
            thing_id, kind, limit)]

    def named(self, name: str, kind: str | None = None, *, near: int | None = None, land: str | None = None) -> dict | None:
        """The record a name means: the same name first, then a part of one, nearest to the scene first. The dike above the old lock is not the old lock.
        A place lies in the ``land`` they are in, and one that is days away goes by its whole name."""
        wanted = plain(name)
        if not wanted:
            return None
        query = "SELECT id,kind,name,state,place FROM thing WHERE (kind!='place' OR ?1 IS NULL OR region=?1) AND "
        query += "kind=?" if kind else "kind!='promise'"
        args = (land, kind) if kind else (land,)
        order = lambda row: (row["state"] in GONE, row["place"] != near, -row["id"])
        if exact := self.rows(query + " AND id IN (SELECT id FROM called WHERE name=?)", *args, wanted):
            return self.thing(min(exact, key=order)["id"])
        return self._part(wanted, self.rows(query, *args), near)

    def _part(self, wanted, rows, near):
        words = set(wanted.split())
        home = near and self.town(near)
        partly = [row for row in rows if (have := _parts(row["name"])) and (
            words <= have and (row["kind"] != "place" or not near or self.town(row["id"]) == home) or have <= words and (row["kind"] != "place" or wanted.startswith(plain(row["name"])))) and "keeper" not in self.thing(row["id"])["data"]]
        here = [row for row in partly if near is not None and row["place"] == near]
        found = min(here or (partly if len(partly) == 1 else []), key=lambda row: (row["state"] in GONE, -row["id"]), default=None)
        return found and self.thing(found["id"])

    def unused(self, names, kind):
        """Names that would not call up anybody or any place already here."""
        rows = self.rows("SELECT id,kind,name,state,place FROM thing WHERE kind=?", kind)
        taken = {plain(row["name"]) for row in rows}
        return [name for name in names if (wanted := plain(name)) not in taken and not self._part(wanted, rows, None)]

    def broke(self, one: dict) -> list[dict]:
        """The promises that they have broken themselves, the last one first."""
        return [each for each in self.things("kind='promise' AND state='broken' AND holder=? ORDER BY id DESC", one["id"]) if own(one, each)]

    def town(self, place_id: int | None) -> int | None:
        """The outermost place this one lies in."""
        with self.lock:
            while place_id and (row := self.db.execute("SELECT place FROM thing WHERE id=?", (place_id,)).fetchone()) and row[0]:
                place_id = row[0]
        return place_id

    # Events and who knows of them

    def happened(self, text: str, *, place: int, region: str, reach: str = "here", about=(), at: int | None = None) -> int:
        event = self.db.execute("INSERT INTO event(at,place,region,reach,text) VALUES(?,?,?,?,?)",
                                (self.now if at is None else at, place, region, reach, text)).lastrowid
        self.db.executemany("INSERT OR IGNORE INTO part VALUES(?,?)", [(event, thing) for thing in about])
        self._index(f"e{event}", text)
        return event

    def remembers(self, thing_id: int, limit: int = 4, known_to: int | None = None) -> list[dict]:
        """What this one has been part of, or only as much of it as someone else knows."""
        known = "AND (?1 IS NULL OR EXISTS(SELECT 1 FROM part WHERE event=e.id AND thing=?1) OR EXISTS(SELECT 1 FROM heard WHERE event=e.id AND who=?1))"
        return self.rows(f"SELECT * FROM (SELECT e.* FROM event e JOIN part p ON p.event=e.id WHERE p.thing=?2 {known} ORDER BY e.id DESC LIMIT ?3) ORDER BY id", known_to, thing_id, limit)

    def life(self, person: int, until: int, other: int) -> list[dict]:
        """All that somebody has been part of before ``until``, with its meaning if that has been read, and whether the ``other`` was part of it too."""
        return self.rows("SELECT e.*, v, EXISTS(SELECT 1 FROM part WHERE event=e.id AND thing=?) AS same FROM event e JOIN part p ON p.event=e.id LEFT JOIN vector ON ref='e' || e.id WHERE p.thing=? AND e.at<? ORDER BY e.id", other, person, until)

    def bond(self, person: int, toward: int) -> int:
        row = self.one("SELECT score FROM bond WHERE person=? AND toward=?", person, toward)
        return row["score"] if row else 0

    def feels(self, person: int, toward: int, change: int, why: str) -> None:
        before, by = self.bond(person, toward), self.thing(toward)["name"]
        if change <= -3 and before >= DEEP:
            self._shaken(person, f"What broke them was {by}: {why.rstrip('.')}.")
        elif change >= 3 and abs(before) >= DEEP:  # an enemy spares them, or somebody stands by them once more
            self._shaken(person, f"What brought them back was {by}: {why.rstrip('.')}.", good=True)
        self.db.execute("INSERT OR REPLACE INTO bond VALUES(?,?,?,?)", (person, toward, max(-10, min(10, before + change)), why.rstrip(".")))

    def _shaken(self, person: int, what: str, good: bool = False) -> None:
        """Something so big has happened to somebody that they may not be the same after it (``mind.turns``)."""
        one = self.thing(person)
        if one["state"] == "" and one["data"].get("wrong") is good:  # nobody breaks twice, and only who is broken can be brought back
            self.change(person, data={**one["data"], "shaken": what})

    def learns(self, who: list[int], thing_id: int) -> None:
        self.db.executemany("INSERT OR IGNORE INTO knows VALUES(?,?)", [(one, thing_id) for one in who])

    def news(self, who: dict, limit: int = 2, towns: tuple = ()) -> list[dict]:
        """Events that others caused and that have travelled this far, not yet heard by this character: what came down from heaven before all else, then the newest, and others as it falls out, but the same ones as long as the clock stands still."""
        towns, found = towns or (self.town(who["place"]),), []
        for row in self.rows(  # what stays in a town is known in that town alone
                f"WITH RECURSIVE inside(id) AS (SELECT id FROM thing WHERE id IN ({','.join('?' * len(towns))}) UNION SELECT thing.id FROM thing JOIN inside ON thing.place=inside.id WHERE kind='place') "
                "SELECT *, place IN inside AS near FROM event e WHERE (reach='world' OR region=? AND (reach IN ('region', 'rumour') OR reach='town' AND place IN inside)) AND at>? "
                "AND NOT EXISTS(SELECT 1 FROM part WHERE event=e.id AND thing=?) AND NOT EXISTS(SELECT 1 FROM heard WHERE event=e.id AND who=?) ORDER BY id=? DESC, id DESC LIMIT 60",
                *towns, who["region"], self.now - 60 * DAY, who["id"], who["id"], self.setting(f"since {who['region']}", [0])[-1]):
            if row["reach"] == "rumour" and (row["near"] or any(one["reach"] == "rumour" for one in found)):
                continue
            if row["at"] + (HOUR if row["near"] else NEWS_DELAY[row["reach"]]) <= self.now:
                found.append(row)
        return found[:1] + random.Random(f"{who['id']} {self.now}").sample(found[1:], max(0, min(limit, len(found)) - 1))

    # Finding old records again

    def _drop(self, ref: str) -> None:
        self.db.execute("DELETE FROM words WHERE rowid IN (SELECT id FROM words_content WHERE c1=?)", (ref,))  # the search itself has no way to a record by its name
        self.db.execute("DELETE FROM vector WHERE ref=?", (ref,))

    def _index(self, ref: str, text: str) -> None:
        """A thing (t), somebody's business (w), a note (n), an event (e), a recap (s) or a page of the book (p). What reads as it did keeps its meaning."""
        if old := self.one("SELECT c0 FROM words_content WHERE c1=?", ref):
            if old["c0"] == text:
                return
            self._drop(ref)
        self.db.execute("INSERT INTO words(text,ref) VALUES(?,?)", (text, ref))

    def shelve(self, pages: dict[str, str]) -> None:
        """Make the world book's pages findable beside the world's own records, as they read today."""
        kept = {row["ref"]: row["text"] for row in self.rows("SELECT ref,text FROM words WHERE ref GLOB 'p:*'")}
        with self.saving():
            for ref, text in kept.items():
                if pages.get(ref) != text:
                    self._drop(ref)
            self.db.executemany("INSERT INTO words(ref,text) VALUES(?,?)", ((ref, text) for ref, text in pages.items() if kept.get(ref) != text))

    def shares(self, other: Path) -> None:
        """The book and the lands read the same in every world: what ``other`` has the meaning of need not be read again."""
        with closing(sqlite3.connect(f"file:{other}?mode=ro", uri=True)) as there, self.saving():
            known = dict(there.execute("SELECT text,v FROM words JOIN vector USING(ref)"))
            self.db.executemany("INSERT INTO vector VALUES(?,?)", [(row["ref"], known[row["text"]]) for row in self.unread(-1) if row["text"] in known])

    def unread(self, limit: int = 8) -> list[dict]:
        """Records that have no meaning vector yet."""
        return self.rows("SELECT c1 AS ref,c0 AS text FROM words_content WHERE c1 NOT IN (SELECT ref FROM vector) ORDER BY id LIMIT ?", limit)

    def keep_vectors(self, refs: list[str], vectors: list[list[float]]) -> None:
        with self.saving():
            self.db.executemany("INSERT OR REPLACE INTO vector VALUES(?,?)",
                                [(ref, array.array("f", v).tobytes()) for ref, v in zip(refs, vectors)])

    def recall(self, text: str, meaning: list[float] | None, books: tuple[str, ...] = (), limit: int = 24, among: Iterable[str] | None = None) -> list[str]:
        """Refs of the records, or of the pages in these books, closest to ``text`` by shared words and by meaning, best first. ``among`` leaves only these refs."""
        score: dict[str, float] = {}
        shelf = " OR ".join(f"ref GLOB 'p:{book}:*'" for book in books) or "ref NOT GLOB '[pw]*'"
        if among is not None:
            shelf = f"ref IN ({','.join(f"'{ref}'" for ref in among)})"
        words = re.findall(r"[^\W\d_]{3,}", text.lower())
        if words:
            query = " OR ".join(f'"{word}"' for word in dict.fromkeys(words))
            for place, row in enumerate(self.rows(f"SELECT ref FROM words WHERE words MATCH ? AND ({shelf}) ORDER BY bm25(words) LIMIT 40", query)):
                score[row["ref"]] = 1 / (30 + 3 * place)  # shared words count a third as much as a shared meaning
        if meaning:
            near = []
            for row in self.rows(f"SELECT ref,v FROM vector WHERE {shelf}"):
                near.append((sumprod(meaning, array.array("f", row["v"])), row["ref"]))
            for place, (_, ref) in enumerate(sorted(near, reverse=True)[:40]):
                score[ref] = score.get(ref, 0) + 1 / (10 + place)
        return sorted(score, key=score.get, reverse=True)[:limit]
