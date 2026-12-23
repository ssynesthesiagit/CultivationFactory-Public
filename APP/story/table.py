"""The running game: whose turn it is, what is being written right now, and the housekeeping between turns."""
from __future__ import annotations

import json
from pathlib import Path
import threading

from . import book, gm, models, mortal
from .world import DAY, GONE, HOUR, World, clock_label


class Table:
    def __init__(self, folder: Path):
        self.world = World(folder)
        self.folder = folder
        self.live: dict[int, dict] = {}  # party -> what the browser should show of the turn being played
        self.changed = threading.Condition()
        self.world.shelve(book.pages())
        self._decide()
        self.settle("empire")
        threading.Thread(target=self._read, daemon=True).start()
        for party, turn in (self.world.setting("playing") or {}).items():  # the game was stopped in the middle of these turns
            self.play(int(party), *turn)

    def _decide(self) -> None:
        """Settle what is true in this world alone: one answer to each mystery in the world book, drawn once and kept."""
        truths = self.world.setting("truths") or {}
        with self.world.saving():
            self.world.set("truths", {page: " ".join(map(mortal.chance.choice, blocks)) for page, blocks in book.mysteries().items()} | truths)

    # Which model runs the game

    def model(self) -> dict:
        """The chosen game master. Until someone chooses, the first local one that is running."""
        rows = models.listed(self.folder)
        return next((row for row in rows if row["id"] == self.world.setting("gm")), None) \
            or next((row for row in rows if "url" in row and models.ready(row)), rows[0])

    # Beginning

    def settle(self, region: str) -> None:
        """The region's standing places, people and factions, as its file has them today. Whatever happened to them stays."""
        world, land = self.world, mortal.region(region)
        rows = [("place", row, row.get("in")) for row in land["places"]] + [("person", row, row["at"]) for row in land["people"]] + [("faction", row, None) for row in land["factions"]]
        with world.saving():
            for kind, row, where in rows:
                if not (found := world.named(row["name"], kind)):
                    world.add(kind, row["name"], row["about"], hidden=row.get("hidden", ""), place=where and world.named(where, "place")["id"], region=region)
                elif found["about"] != row["about"]:
                    world.change(found["id"], about=row["about"])

    def begin(self, life: dict, party_id: int | None = None) -> dict:
        """Bring a drawn mortal into the world, alone or beside another character."""
        world = self.world
        with world.saving():
            start = world.named(mortal.region(life["region"])["start"], "place")
            party = world.thing(party_id) if party_id else None
            if not party:
                party_id = world.add("party", life["name"], place=start["id"], region=life["region"], data={"last": world.now})
                party = world.thing(party_id)
            data = {key: value for key, value in life.items() if key not in ("name", "equipment")}
            who = world.add("player", life["name"], f"{life['background']} of {life['age']}, from {life['home']}.", place=party["place"],
                            region=life["region"], data={**data, "party": party_id, "trial": "waiting"})
            for item in life["equipment"]:
                world.learns([who], world.add("item", item, holder=who, region=life["region"]))
            world.learns([who], party["place"])
        opened = world.one("SELECT 1 FROM line WHERE party=? LIMIT 1", party_id)
        if opened:
            there = " and ".join(one["name"] for one in gm.Scene(world, party_id, who).living if one["id"] != who)
            self.play(party_id, who, f"(A new character joins the party: {life['name']}, a stranger until now, arrives where {there} is. Write only this "
                      f"arrival, as {life['name']} sees it: something nobody has described yet, and then {there}.)", kind="open")
        else:
            told = world.setting("stirrings") or []
            all_of_them = mortal.region(life["region"])["stirrings"]
            stir = mortal.chance.choice([one for one in all_of_them if one not in told] or all_of_them)
            with world.saving():
                world.set("stirrings", [*told, stir])
            self.play(party_id, who, f"(Open the story: {life['name']} has just arrived and looks for a bed before the trial. Set the place and what "
                      f"brings them, then let this be going on around them: {stir})", kind="open")
        return {"party": party_id, "player": who}

    # A turn

    def play(self, party_id: int, player_id: int, text: str, kind: str = "you") -> None:
        """Start a turn. It finishes on its own even if the browser is closed."""
        with self.changed:
            if (self.live.get(party_id) or {}).get("busy"):
                raise ValueError("The game master is still answering.")
            self.live[party_id] = {"busy": True, "who": player_id, "you": "" if kind == "open" else text, "kind": kind, "text": "", "rolls": [], "turn": self._tick(party_id)}
            self.changed.notify_all()
        if kind in ("open", "you", "ask"):
            with self.world.saving():
                self._playing(party_id, [player_id, text, kind])
        threading.Thread(target=self._turn, args=(party_id, player_id, text, kind), daemon=True).start()

    def _playing(self, party_id: int, turn: list | None = None) -> None:
        """Keep the turn being played, so that a restart of the game goes on with it."""
        others = {party: one for party, one in (self.world.setting("playing") or {}).items() if party != str(party_id)}
        self.world.set("playing", others | ({str(party_id): turn} if turn else {}))

    def _tick(self, party_id: int) -> int:
        return (self.live.get(party_id) or {}).get("turn", 0) + 1

    def _show(self, party_id: int, **now) -> None:
        with self.changed:
            self.live[party_id].update(now, turn=self._tick(party_id))
            self.changed.notify_all()

    def wait(self, party_id: int, seen: int, seconds: float = 3) -> dict:
        """The turn being played, as soon as it differs from what the browser has seen. The wait is short because a stopping game waits for it too."""
        with self.changed:
            self.changed.wait_for(lambda: (self.live.get(party_id) or {}).get("turn", 0) != seen, seconds)
            return dict(self.live.get(party_id) or {"busy": False, "turn": 0})

    def _turn(self, party_id: int, player_id: int, text: str, kind: str) -> None:
        world = self.world
        with world.turn:
            model = self.model()
            try:
                self._record(party_id, model)  # only if the last passage could not be recorded
                scene = gm.Scene(world, party_id, player_id)
                if kind in ("cling", "rest", "sleep", "climb"):
                    with world.saving():
                        text = getattr(self, "_" + kind)(party_id, scene)
                        scene.keep()
                    if not text:
                        return self._show(party_id, busy=False)
                asked, passage, called, rolls = self._ask(party_id, scene, model, text, kind)
                with world.saving():
                    if kind in ("you", "ask"):
                        self._line(party_id, kind, player_id, text)
                    for roll in rolls:
                        self._line(party_id, "roll", player_id, roll["text"], roll)
                        if roll["left"] == "dead":
                            scene.dies(scene.actor, roll["stake"])
                    line = self._line(party_id, "aside" if kind == "ask" else "gm", None, passage)
                    self._meet(scene, passage)
                    if kind == "ask":  # a mistake is put right at once
                        self._marks(party_id, scene.write([row for row in called if row[0] in ("COIN", "ITEM", "GONE", "HEAL", "FACT")]))
                    else:  # the game has already settled the time, and nobody has paid for anything before their first turn
                        settled = {"rest": ["TIME", "REST"], "sleep": ["TIME", "REST"], "climb": ["TIME", "REST"], "open": ["COIN"]}.get(kind, [])
                        scene.party["data"]["unrecorded"] = {"line": line, "who": player_id, "asked": asked, "settled": settled}
                    scene.keep()
                    self._playing(party_id)
            except Exception as problem:  # the browser gets its text back and the reason
                with world.saving():
                    self._playing(party_id)
                return self._show(party_id, busy=False, error=self._reason(problem), lost=text if kind in ("you", "ask") else "")
            self._show(party_id, busy=False, text="", saved=line)
            try:
                self._record(party_id, model)
                self._show(party_id, recorded=line)
                self._tidy(gm.Scene(world, party_id, player_id), model)
            except OSError:
                pass  # the passage is safe; the next turn records it first

    def _record(self, party_id: int, model: dict) -> None:
        """Have the last passage's changes written into the world."""
        world = self.world
        if not (owed := world.thing(party_id)["data"].get("unrecorded")):
            return
        scene = gm.Scene(world, party_id, owed["who"])
        passage = world.one("SELECT text FROM line WHERE id=?", owed["line"])["text"]
        offered = []

        def offer(so_far: str) -> None:
            """The choices come first, and the player has each one as soon as it is written."""
            choices = [row[1] for row in gm.split(so_far.rpartition("\n")[0])[1] if row[0] == "CHOICE"]
            if len(choices) > len(offered) and scene.actor["state"] != "dead" and not scene.actor["data"].get("dying"):
                offered[:] = choices
                with world.saving():
                    world.db.execute("UPDATE line SET data=? WHERE id=?", (json.dumps({"who": owed["who"], "choices": offered}), owed["line"]))
                self._show(party_id, offered=len(offered))

        answer = models.ask(model, scene.system(), [owed["asked"], passage, gm.RECORDS], offer, heat=0.2)
        with world.saving():
            self._marks(party_id, scene.save([row for row in gm.split(answer)[1] if row[0] not in owed.get("settled", ())]))
            del scene.party["data"]["unrecorded"]
            scene.keep()

    def _marks(self, party_id: int, marks: list[dict]) -> None:
        for mark in marks:
            self._line(party_id, "mark" if mark.get("told") else "note", None, mark["text"], mark)

    def _reason(self, problem: Exception) -> str:
        if isinstance(problem, OSError):
            return f"{self.model()['name']} is not answering. Start it, or choose another game master."
        return f"The turn did not go through: {problem}"

    def _line(self, party_id: int, kind: str, who: int | None, text: str, data: dict | None = None) -> int:
        return self.world.db.execute("INSERT INTO line(party,at,kind,who,text,data) VALUES(?,?,?,?,?,?)",
                                     (party_id, self.world.now, kind, who, text, json.dumps(data) if data else None)).lastrowid

    def _ask(self, party_id: int, scene: gm.Scene, model: dict, text: str, kind: str) -> tuple[str, str, list[list[str]], list[dict]]:
        """What was asked, the game master's passage, the lines that came with it, and the dice rolled on the way."""
        one, rolls = scene.actor, []
        base = f"{scene.story()}\n\nRECORDS\n\n{scene.records(text, self._meaning(text, scene))}\n\nNOW\n"
        action = f"> {one['name']}: {text}" if kind in ("you", "ask") else text

        rule = f"80 words at most. {one['name']} is \"you\". Go on from where the story stands; every sentence must be new."
        fate = {"dead": f" {one['name']} is killed here. Write how it happens and who is left standing.",
                "dying": f" {one['name']} goes down, bleeding, and can do nothing more."}

        def show(so_far: str) -> bool:
            passage, called = gm.split(so_far, partly=True)
            self._show(party_id, text=passage)
            return any(row[0] == "CHECK" for row in called) and not passage and not rolls and "\n" in so_far.strip(" \n") + so_far[-1:]

        while True:
            asked = base + action + "".join(f"\n({roll['text']})" for roll in rolls) + "\n\n" + (
                gm.ASIDE if kind == "ask" else f"Write the passage now, {rule}{fate.get(rolls[0]['left'], '') if rolls else ''}" if kind != "you" or rolls else
                f"Answer with a CHECK line alone, or write the passage, {rule}")
            passage, called = gm.split(models.ask(model, scene.system(), [asked], show))
            if passage:
                return asked, passage, called, rolls
            call = next((row for row in called if row[0] == "CHECK"), None)
            if rolls or not call:
                raise ValueError("the game master lost the thread. Send it again.")
            _, skill, difficulty, stake, edge, harm = (call + [""] * 6)[:6]
            roll = mortal.check(one["data"], skill, difficulty, edge)
            roll["left"], roll["stake"] = "", stake
            roll["text"] = f"{roll['skill']} {roll['total']} against {roll['dc']}: {'success' if roll['passed'] else 'failure'}. At stake: {stake}"
            if not roll["passed"] and (dice := mortal.dice(harm)):
                roll["left"], told = scene.wound(one, dice)
                roll["text"] += ". " + told
            rolls.append(roll)
            self._show(party_id, rolls=list(rolls), text="")

    # What the game settles by itself, and then has told

    def _cling(self, party_id: int, scene: gm.Scene) -> str:
        """One death saving throw. Nothing is told until it is decided."""
        one, world = scene.actor, self.world
        cast = mortal.cling(one["data"])
        words = {"awake": "opens their eyes", "stable": "stops bleeding and lives", "dead": "dies", "": "holds on" if cast["die"] >= 10 else "slips further"}
        self._line(party_id, "mark", one["id"], f"{one['name']} {words[cast['end']]}", {"type": "death", **cast})
        if cast["end"] == "dead":
            scene.dies(one, "wounds")
        if cast["end"] == "stable":
            one["data"]["hp"] = 1
            world.set("clock", world.now + mortal.roll("1d4")[0] * HOUR)
        return {"dead": f"({one['name']} has died of their wounds. Write their death and what is left behind.)",
                "stable": f"({one['name']} lived, and wakes hours later with 1 HP. Say where they are and who is there, if anyone.)",
                "awake": f"({one['name']} comes to with 1 HP, minutes later.)"}.get(cast["end"], "")

    def _rested(self, party_id: int, scene: gm.Scene, length: str) -> None:
        marks: list[dict] = []
        scene.on_rest(marks, length)
        self._marks(party_id, marks)

    def _rest(self, party_id: int, scene: gm.Scene) -> str:
        self._rested(party_id, scene, "short")
        return f"({scene.actor['name']} rested an hour. It is now {clock_label(self.world.now)}. Write what has changed around them while they sat.)"

    def _sleep(self, party_id: int, scene: gm.Scene) -> str:
        self._rested(party_id, scene, "long")
        return (f"({scene.actor['name']} slept, and wakes now. It is {clock_label(self.world.now)}. Write the waking: what the night "
                "left behind here, and who is up.)")

    def _climb(self, party_id: int, scene: gm.Scene) -> str:
        """At the trial's gate, wait for the bell and take the first step."""
        one, world = scene.actor, self.world
        if world.now % DAY // HOUR != 5:
            world.set("clock", world.now + gm.minutes("dawn", world.now))
        one["data"]["trial"] = "at the gate"
        world.happened(f"{one['name']} climbed for the trial of the {scene.land['sect']}.", place=scene.place["id"], region=scene.party["region"], reach="town", about=scene.ids)
        self._line(party_id, "note", None, "The bell is struck", {"type": "trial"})
        return (f"(The dawn bell is struck and {one['name']} takes the first step of the trial. Write the bell and that one step, "
                "and whoever climbs beside them. Stop there.)")

    # Between turns

    def _meet(self, scene: gm.Scene, prose: str) -> None:
        """Whoever is named in a passage has been heard of."""
        low = prose.lower()
        for row in self.world.rows("SELECT id,name FROM thing WHERE kind IN ('person','place','faction','item') AND region=? AND length(name)>3", scene.party["region"]):
            if row["name"].lower() in low:
                self.world.learns(scene.ids, row["id"])

    def _embed(self, texts: list[str]) -> list[list[float]]:
        from character_creation.concept_index import EmbeddingClient
        return EmbeddingClient("http://127.0.0.1:11448", timeout=10).embed(texts)

    def _read(self) -> None:
        """Give new records and pages their meaning."""
        try:
            while rows := self.world.unread():
                self.world.keep_vectors([row["ref"] for row in rows], self._embed([f"title: none | text: {row['text']}" for row in rows]))
        except OSError:
            pass  # the next turn tries again

    def _meaning(self, text: str, scene: gm.Scene) -> list[float] | None:
        """What the player's words are about, leaning a little on the last passage."""
        last = next((line["text"] for line in reversed(scene.lines) if line["kind"] == "gm"), text)
        try:
            words, passage = self._embed([f"task: search result | query: {one}" for one in (text, last)])
        except OSError:
            return None  # shared words alone still find most of it
        return [0.8 * a + 0.2 * b for a, b in zip(words, passage)]

    def _tidy(self, scene: gm.Scene, model: dict) -> None:
        """Give new records their meaning, and fold old lines into a summary."""
        self._read()
        try:
            if len(scene.lines) > gm.ENOUGH:
                old = scene.lines[:-gm.KEEP]
                text = models.ask(model, gm.RECAP, ["\n\n".join(scene.said(line) for line in old if line["kind"] not in ("ask", "aside", "note"))], limit=220, heat=0.3)
                with self.world.saving():
                    row = self.world.db.execute("INSERT INTO summary(party,upto,at,text) VALUES(?,?,?,?)",
                                                (scene.party["id"], old[-1]["id"], old[0]["at"], text.strip())).lastrowid
                    self.world._index(f"s{row}", text)
        except OSError:
            pass  # the next turn tries again

    # What the player may see

    def view(self, party_id: int, player_id: int, before: int | None = None) -> dict:
        world = self.world
        scene = gm.Scene(world, party_id, player_id)
        one, place = scene.actor, scene.place
        rows = world.rows("SELECT * FROM (SELECT * FROM line WHERE party=? AND id<? ORDER BY id DESC LIMIT 60) ORDER BY id", party_id, before or 2**62)
        lines = [{**row, "data": json.loads(row["data"] or "null")} for row in rows]
        if before:
            return {"lines": lines}
        known = world.things("id IN (SELECT thing FROM knows WHERE who=?) ORDER BY pinned DESC, id DESC", one["id"])
        inside = world.thing(place["place"]) if place["place"] else None

        def card(row: dict) -> dict:
            at = world.thing(row["place"] or row["holder"] or 0)
            bond = world.one("SELECT score,why FROM bond WHERE person=? AND toward=?", row["id"], one["id"])
            return {"id": row["id"], "kind": row["kind"], "name": row["name"], "about": row["about"], "state": row["state"], "pinned": row["pinned"],
                    "at": at and at["name"], "held": bool(at) and at["kind"] in ("person", "player"), "facts": world.notes(row["id"], "fact", 20), "history": world.notes(row["id"], "change", 20), "bond": bond,
                    "events": [event["text"] for event in world.remembers(row["id"], 8)] if row["kind"] in ("person", "item") else [],
                    "here": row["place"] == place["id"] and row["state"] not in GONE}

        heard = world.rows("SELECT e.text,e.at FROM event e JOIN heard h ON h.event=e.id WHERE h.who=? ORDER BY e.id DESC LIMIT 20", one["id"])
        return {
            "party": party_id, "clock": clock_label(world.now), "hour": world.now % 1440 // 60, "region": {key: scene.land[key] for key in ("name", "native", "hanzi")},
            "place": {"id": place["id"], "name": place["name"], "about": place["about"], "in": inside and inside["name"]},
            "gate": place["name"] == scene.land["gate"] and one["data"]["trial"] == "waiting",
            "you": {"id": one["id"], "name": one["name"], "state": one["state"], **one["data"], "purse": mortal.coins(one["data"]["coin"]),
                    "mods": {key: mortal.signed(mortal.mod(score)) for key, score in one["data"]["abilities"].items()},
                    "items": [{"id": item["id"], "name": item["name"], "about": item["about"]} for item in scene.items(one["id"])]},
            "others": [{"id": other["id"], "name": other["name"], "state": other["state"], "hp": other["data"]["hp"], "max_hp": other["data"]["max_hp"]}
                       for other in scene.players if other["id"] != one["id"]],
            "known": [card(row) for row in known], "promises": [{"name": row["name"], "about": row["about"], "state": row["state"]} for row in
                      world.things("kind='promise' AND holder=? ORDER BY state!='', id DESC LIMIT 30", one["id"])],
            "news": heard, "lines": lines, "more": len(lines) == 60, "live": self.live.get(party_id) or {"busy": False, "turn": 0}}

    def lives(self) -> list[dict]:
        """Every character in this world, the latest played first."""
        world, out = self.world, []
        for row in world.things("kind='player' ORDER BY id DESC"):
            place = world.thing(row["place"])
            last = world.one("SELECT text FROM line WHERE party=? AND kind='gm' ORDER BY id DESC LIMIT 1", row["data"]["party"])
            out.append({"id": row["id"], "party": row["data"]["party"], "name": row["name"], "hanzi": row["data"]["hanzi"], "about": row["about"],
                        "background": row["data"]["background"], "state": row["state"], "place": place and place["name"], "region": row["region"],
                        "trial": row["data"]["trial"], "last": last and last["text"], "played": world.thing(row["data"]["party"])["data"]["last"]})
        return sorted(out, key=lambda one: (one["state"] == "dead", -one["played"], -one["id"]))
