"""One character's surroundings. A move has the same name in the story, records and game."""
from __future__ import annotations

from dataclasses import dataclass
import json
import re

from . import arts, atlas, beasts, cargo, caves, cities, courses, creeds, crossing, delves, doors, families, folds, forbidden, forming, great, halls, heaven, herbs, hidden, inns, journal, libraries, manuals, meets, mortal, mysteries, pace, powers, purse, roads, sect, souls, standing, stones, tales, tongues, treasures, vast, veins, wilds, writing
from . import bands, bets, cores, dao, feasts, fight, games, groves, heights, insight, jungle, lessons, lives, own, papers, peoples, scars, signs, spirits, springs, walkers, walking, walls, webs
from .world import DAY, HOUR, clock_label, named, plain


@dataclass
class Entry:
    """The name and terms a player can see, beside the command a button would send."""
    kind: str
    name: str
    words: str = ""
    terms: str = ""
    place: str = ""
    who: str = ""
    closed: str = ""
    value: object = None
    work: bool = False
    move: str = ""
    private: str = ""
    agree: bool = False
    code: str = ""
    args: str = ""
    direct: bool = False

    def line(self, teller=False):
        terms = [self.who, self.place if self.place != self.name else "", self.terms,
                 "closed: " + self.closed if self.closed else "", self.private if teller else ""]
        return " · ".join(filter(None, (self.name, *terms)))

    def posted(self):
        return f"{self.name} {self.terms}".replace(" GT", " gold").replace(" ST", " silver").replace(" CC", " copper") + (" (cannot afford)" if self.closed else "")

    def suggestion(self):
        """Words for a move already offered on a game page."""
        if self.move:
            return self.move
        name = self.name.rstrip(".")
        if self.kind == "homework":
            return f"I spend an hour on {self.who}'s assignment, “{name}.”"
        if self.kind == "library":
            if self.name == self.place:
                return f"I go to {name} to look at the shelves."
            if self.value.startswith(("read |", "return |", "search |", "borrow |", "train |")):
                return f"I {name[:1].lower()}{name[1:]}."
            return ""
        if self.kind == "quote":
            return f"I ask to see the prices at {self.place}."
        if self.kind == "visit":
            return f"I go to {name}."
        if self.kind == "buy":
            return f"I buy {name}."
        if self.kind == "morning":
            return "I go to the common morning lesson."
        if self.kind == "tablet":
            return f"I study the jade tablet {name}."
        if self.kind == "delve" and name in (delves.BACK, delves.OUT):
            return "I go back the way I came." if name == delves.BACK else "I go all the way out."
        if self.kind == "chore":
            return f"I take the shift at {self.place} to {name[:1].lower()}{name[1:]}."
        if self.kind == "errand" and (self.who or self.work or self.agree):
            return (f"I sign up for ‘{name}’" if self.agree else f"I take on ‘{name}’") + (f" for {self.who}." if self.who else ".")
        if self.kind == "treat":
            return f"I seek treatment for {name}."
        if self.kind in ("sell", "hand", "rest", "search", "petition", "ready", "climb", "delve", "war"):
            return f"I {name[:1].lower()}{name[1:]}." if not name.startswith("I ") else name + "."
        return ""

    def command(self, extra=""):
        if self.closed:
            return "closed", self
        return self.kind, self.value(extra) if callable(self.value) else self.name if self.value is None else self.value


def _entries(actions):
    for name, (kind, words, terms) in actions.items():
        yield Entry(kind, name, words, terms, value=name.removeprefix("Sell ") if kind == "sell" else name)


def _own(scene):
    one = scene.actor
    # Old exchanges have a single record. Recover the player's half until the story shows it done.
    trades = scene.world.rows("SELECT id,text FROM line WHERE who=? AND at>=? AND kind='note' AND json_extract(data,'$.type')='promise' AND json_extract(data,'$.promise') IS NULL AND instr(text,?)",
                              one["id"], scene.world.now // DAY * DAY, f" if {one['name']} ")
    for trade in trades:
        gift, _, work = trade["text"].partition(" if ")
        words = roads._said(work) - roads._said(one["name"])
        words |= {word.removesuffix("ing") for word in words}
        since = scene.world.rows("SELECT kind,text FROM line WHERE who=? AND id>? AND kind IN ('you','gm')", one["id"], trade["id"])
        if not any(len(words & roads._said(steps(row["text"])[0] if row["kind"] == "you" else row["text"])) >= 2 for row in since):
            yield Entry("promise", work, who="for " + gift.partition(" to ")[0], work=True)
    for row in sorted(scene.promises(), key=lambda row: (row["data"].get("due", float("inf")), -row["id"])):
        giver, _, whom = row["name"].partition(" to ")
        mine = scene._who(giver) == one
        words = row["about"].partition(" (by ")[0]
        statement = mine and whom and re.match(r"(?:bear witness|testify|give (?:evidence|testimony)|report|tell|explain|announce|confirm)\b", words, re.I)
        move = f"I keep my word to {whom} and {words[:1].lower() + words[1:]}." if statement else ""
        yield Entry("promise", row["about"], terms=scene.left(row).lstrip(". "), who=f"for {whom}" if mine and whom else row["name"], work=mine, move=move, value=str(row["id"]))
    if has := sect.of(one):
        for task in courses.due(one):
            if not task["done"]:
                yield Entry("homework", task["about"], "homework assignment", "one hour", sect._own(one, task["name"])["place"], task["name"])
        if has["called"]:
            days = max(1, has["called"] - scene.world.now // DAY)
            yield Entry("summons", "Answer the summons", terms=f"within {days} days", place=sect._here(scene), who=sect._judge(scene, one), work=True)
    for item in reversed(scene.items(one["id"])):
        purpose = item["about"] if not item["data"].get("treasure") and re.search(r"\b(for|lent|borrowed|return|deliver|signed|given|bring)\b", item["about"], re.I) else ""
        yield Entry("item", item["name"], terms=purpose)
    if one["body"]["level"]:
        for name in dict.fromkeys([scene._walks(one), one["data"]["aspect"], one["body"]["method"], *(a["name"] for a in arts.known(one))]):
            yield Entry("known", name)


def _person(scene, words):
    one, data = scene.actor, scene.actor["data"]
    wounds = [mark for mark in scars.view(scene)["marks"] if "days" in mark]
    for mark in wounds:
        yield Entry("treat", mark["name"], "treat treatment heal wound injury mark physician doctor", f"{mark['grade']}, {mark['days']} days. {mark['treats']}", closed="" if mark["ready"] else "after a day's rest",
                    direct=len(wounds) == 1 and plain(words) in ("i treat my wound", "treat my wound", "i treat my injury"))
    for how in insight.view(one):
        yield Entry("fact", how["what"], terms=f"meditation, {how['sat']} of {how['takes']} hours")
    if one["body"]["level"]:
        for way in dao.first(one):
            if way != dao.leads(one):
                yield Entry("lead", way, "lead follow way", "choose as leading Way")
        fed = dao.feeds(one)
        if len(fed) > 1 and dao.method(one)["shares"] == "OWNER_DISTRIBUTED":
            for path in fed[1:]:
                yield Entry("works", path, "focus work path attainment", "direct attainment here")
        if arts.spare(one) > 0 and (not words or re.search(r"\b(practise|practice|learn|study|train|master)\b", words, re.I)):
            for art in arts.open_to(one):
                for choice in art["asks"] or [{"id": "", "name": ""}]:
                    yield Entry("practise", art["name"], art["name"], "days, and a roll. " + choice["name"], value=art["name"] + "=" + choice["id"])
    if dao.ripe(one):
        yield Entry("know", "What I have understood about myself", "understand realised realized myself", "one hour", value=words)
    if rise := _rise(scene, words):
        yield rise
        if standing._gate(one, standing.ripe(one)):
            for row in standing._readies(scene):
                if row["act"]:
                    yield Entry("ready", row["act"], row["how"] + " prepare", row["text"], closed="" if row["can"] else "short of coin", value=row["how"])
    if space := own.view(scene):
        yield Entry("fact", f"Develop your own technique ({space['made']} of {space['places']})", terms=", ".join(space["begun"]))
        if re.search(r"\b(?:invent|design|devise|forge|create|develop|own technique)\b", words, re.I):
            for job in own.offers(scene):
                for row in job["rows"]:
                    design = row["design"]
                    yield Entry("forge", design["name"], terms=f"{job['name']}, {design['idea']}, {row['days']} days, {row['price']} {row['unit']}", closed="" if row["can"] else "short of coin", value=json.dumps(design))
    for tablet in souls.tablets(scene):
        yield Entry("tablet", tablet["name"], "learn read jade tablet", tablet["part"], value=str(tablet["id"]))
    if not one["state"] and one["body"]["level"] >= souls.RETURNS:
        if "tablet" not in data:
            yield Entry("inscribe", "Write a jade tablet", "jade inscribe knowledge", "10 hours, once in a life", value="")
        items = [str(i["id"]) for i in scene.items(one["id"]) if named(i["name"], words)]
        gold = re.search(r"\b(\d+) (?:gold|GT)\b", words, re.I)
        if items or gold:
            yield Entry("hide", "Hide a cache for a later life", "bury hide cache", "add hiding place", args=r' " " [^\n]+', value=lambda where: f"{','.join(items)} | {gold[1] if gold else 0} | {where}")
    for foe in treasures.fallen(scene):
        if not fight.helpless(scene) and (loot := treasures.spoils(scene, foe)):
            yield Entry("search", "Search " + foe["name"], "search loot body", value=str(foe["id"]))
            if re.search(r"\b(take|seize|strip|loot)\b", words, re.I):
                for item in loot:
                    yield Entry("hand", "Take " + item["name"], "take " + item["data"]["treasure"]["kind"], who=foe["name"], value=(item, scene.actor))


def _money(scene, words):
    if sect.home(scene) and re.search(r"\b(quit|resign|leave|renounce|abandon)\b", words, re.I):
        if master := sect._master(scene.world, scene.actor):
            yield Entry("quit", "Leave my master " + master["name"], "master quit pupil", "for good", value="master")
        yield Entry("quit", "Leave " + scene.land["sect"], "quit sect resign", "for good, losing rank and room", value="house")
    money = purse.view(scene)
    if sect.of(scene.actor) and not money.get("inside"):
        unit = "coin" if scene.actor["data"].get("pay_merit") else "merit"
        yield Entry("dues", "Pay my dues in " + unit, "dues", value=unit)
    for row in money["orders"]:
        if row["here"] and (row["due"] or not row["days"]):
            amount = re.search(r"\b(\d+(?:\.\d+)?)\b", words)
            paid = f" {round(float(amount[1])*row['scale'])}" if row["due"] and amount else ""
            yield Entry("instalment", ("Pay for " if row["due"] else "Collect ") + row["name"], "pay collect instalment payment order", row["owed"], value=str(row["id"]) + paid)
    for row in money["smith"]:
        yield Entry("smith", "Mend " + row["name"], "smith mend repair", row["price"], value=str(row["id"]))
    for row in money["dealers"]:
        yield Entry("aside", "Lay aside " + row["name"], "reserve deposit aside", row["price"] + ", a fifth down", value=str(row["id"]))
    if (kind := standing.of(scene)) and standing.home(scene) and "pill" in kind.get("costs", {}):
        for action, name, cue in (("reading", "Study a question at " + kind["books"], "research question study"), ("pill", "Swallow a cultivation pill", "pill swallow")):
            if action == "pill" and not any(standing.need(scene.actor, p) for p in dao.feeds(scene.actor)):
                continue
            cost = kind["costs"][action]
            closed = "" if kind["unit"] == "hours" or standing.has(scene) >= cost else "cannot afford"
            if action == "pill":
                yield Entry("pill", name, cue, f"{cost} {kind['unit']}", closed=closed, value="")
            else:
                yield Entry("study", name, cue, f"{cost} {kind['unit']}", closed=closed, value=words)
    if standing.counter(scene) and (kind or {}).get("unit") != "hours":
        yield Entry("wish", "Order from the dealer", "order commission dealer find", "a quarter above price, a fifth down", value=words)


def _books(scene, words):
    for item in manuals.books(scene):
        book = item["data"]["treasure"]
        if "book" not in book:
            continue
        key, name = str(item["id"]), item["name"]
        pages = len(book["book"]["techniques"])
        if book["original"]:
            title = re.search(r"(?:call it|to|as)\s+(.+)", words, re.I)
            if title:
                yield Entry("retitle", "Retitle " + name, "rename retitle title", value=key + " " + title[1].strip(' ."'))
        elif lib := libraries.here(scene):
            yield Entry("donate", "Donate " + name, "donate library leave", place=lib["title"], value=key)
        if pages:
            yield Entry("copy", "Copy " + name, "copy transcribe", f"{pages} days, {2 * pages} GT", closed="" if scene.actor["data"]["coin"] >= pages * 200 else "short of coin", value=key)
            for person in [*pace.others(scene), *scene.in_view(words)]:
                yield Entry("givebook", f"Give {name} to {person['name']}", "give hand", value=f"{key} {person['id']}")


def _local(scene):
    for person in scene.in_view():
        yield Entry("person", person["name"], place=scene.place["name"], private=spirits.speaks(scene.world, person))
    for p in scene.people():
        if p["data"].get("bound") == scene.actor["id"]:
            yield Entry("fact", "", private=spirits.speaks(scene.world, p))
    if crew := bands.view(scene):
        yield Entry("fact", crew["title"], terms=crew["rank"] + ". " + crew["next"])
    if table := bets.page(scene):
        yield Entry("fact", table)
    if gate := walls.gate(atlas.before(scene)):
        shut = walls.shut(gate, scene.world.now)
        yield Entry("fact", gate["title"], terms=f"{gate['hours']} Toll: {gate['toll']}.")
        if shut and scene.party["data"].get("past") != gate["title"]:
            yield Entry("sleep", "Wait for the gate", "wait gate", walls.view(scene)["text"], value="")
        else:
            yield Entry("visit", gate["title"], "enter through gate toll", gate["toll"], gate["title"])
    for source in (springs, groves):
        if row := source.here(scene):
            yield Entry("fact", row["title"], terms=row["peace"] if source is springs else groves._seen(row), place=row["title"], private=source.page(scene))
    if scene.land["key"] == "jungle":
        for work in jungle.practices(scene, scene.actor).values():
            yield Entry("fact", work)
    for text in (bands.page(scene), walls.page(scene), jungle.page(scene), signs.shape(scene), games.page(scene), atlas.camp(scene), caves.page(scene), walking.page(scene)):
        if text:
            yield Entry("fact", "", private=text)


def _traits(scene, one):
    for text in (*peoples.sheet(one), *heights.sheet(one), *scars.sheet(one), *insight.sheet(one), *forming.sheet(one)):
        yield Entry("fact", text)
    if gone := arts.used(one, scene.world.now):
        yield Entry("fact", "They have used these up until they rest: " + ", ".join(gone))
    for power in arts.form(one):
        yield Entry("known", power["name"])
    if one["id"] != scene.formed:
        for text in cores.sheet(one):
            yield Entry("fact", text)


def _school(scene):
    one = scene.actor
    if not sect.home(scene):
        return
    yard = standing.of(scene)["bouts"]["at"]
    yield Entry("spar", "Friendly spar", "spar sparring practice bout", "one hour against a disciple of my level", yard,
                value="spar", move=f"I spar with a disciple of my level at {yard}.")
    teacher, closed = courses.today(scene)
    if teacher:
        master, had = sect._own(one, teacher), courses._had(one, teacher)
        if had["had"] < len(master["course"]["lessons"]):
            gain = master["course"]["lessons"][had["had"]]["gives"]
            yield Entry("course", "Afternoon class", "lesson class teacher afternoon", f"learn {gain}, one merit and advantage at practice", master["place"], teacher,
                        closed, teacher, work=had.get("follow", False), move=f"I go to {teacher}'s class and learn {gain}.")
    for turn in sect.roster(scene):
        yield Entry("chore", turn["title"], "turn duty chore work", f"{turn['hours']} hours for {sect._pays(turn)} merit", turn["place"], agree=True,
                    move=f"I take the shift “{turn['title']}” for {sect._pays(turn)} merit.")
    if art := next((art for art in arts.open_to(one) if not art["asks"]), None):
        yield Entry("practise", art["name"], "practise learn art", value=art["name"] + "=", move=f"I train to learn {art['name']}.")
    if (hours := min(standing.left(one), 4)) and not jungle.practices(scene, one):
        yield Entry("cultivate", "Cultivation", "cultivate", value=f"{hours} | ",
                    move=f"I cultivate for {hours} hour{'s' if hours != 1 else ''} to advance my {one['data']['path']}.")
    else:
        yield Entry("sleep", "Rest", "sleep until dawn", value=" |  | until", move="I sleep until dawn to recover my strength.")
    for task in (sect.tests(scene) | sect.asks(scene)).values():
        yield Entry("errand", task["title"], "test rank" if task["own"] == "rank" else "asked", task["what"], task["place"], work=True)
    yield from _entries(sect.meant(scene))


def _streets(scene):
    doors = inns.view(scene)
    for row in doors:
        what, words = inns.CALLED[row.get("trade") or row["kind"]]
        purpose = " to ask about a bed" if row["kind"] == "inns" else f", the {what}" if row["kind"] == "shops" else ""
        yield Entry("visit", row["name"], words, what + (f", {row['price']}" if row.get("price") else ""),
                    row["name"], row.get("person") or row.get("seller", ""), private=inns.page(scene) if row["here"] else "", move=f"I go to {row['name']}{purpose}.")
        if row["kind"] == "inns" and row["here"]:
            for bed, price in purse.beds(scene).items():
                where = "on the common floor" if bed == "Common floor" else f"in a {bed.lower()}"
                yield Entry("sleep", bed, "sleep night room bed floor", mortal.coins(price), row["name"], value=f"{bed} |  | until",
                            closed="short of coin" if price > scene.actor["data"]["coin"] else "", move=f"I sleep {where} until dawn.")
        if row["kind"] == "shops":
            yield Entry("quote", "Prices at " + row["name"], "price prices cost costs much sale sells stock cheapest afford wares", what, row["name"], value=row["name"])
    missing = (set(inns.TRADE) | {"pawn"}) - {row.get("trade") for row in doors} if doors else ()
    for trade in sorted(missing):
        name, words = inns.CALLED[trade]
        yield Entry("visit", name, words, closed="no such shop in this town")
    for choice, cost in inns.deals(scene).items():
        yield Entry("doorway", choice, "keys lease month season rent own build improve", f"costs {mortal.coins(cost)}",
                    closed="short of coin" if cost > purse.funds(scene, "CC") else "")


def _shelves(scene):
    one, here = scene.actor, libraries.here(scene)
    for lib in sorted(libraries.nearby(scene), key=lambda lib: not libraries._own(one, lib)):
        title = lib["title"]
        keeper, up = libraries._keeper(lib), libraries._up(one, lib, scene.world.now)
        terms = ("House library" if libraries._own(one, lib) else "Public reading room" if lib["kind"] == "shelf" else "Library") + f", {len(lib['floors'])} floors. " + (f"Free to read through floor {up} now. No further permission needed there." if up else libraries._terms(lib))
        note = libraries.note(scene, lib)
        if note:
            terms += f" Present {note['name']} for the lower shelves."
        yield Entry("library", title, "library shelves scripture pavilion archive", terms, title, keeper,
                    value="visit | " + title, work=bool(note), private=libraries.page(scene) if lib == here else "",
                    move=f"I use my {note['name'].lower()} to enter {title} and see the shelves." if note else f"I go to {title} and choose a book." if up and lib != here and libraries._own(one, lib) else "")
        if up < len(lib["floors"]):
            yield Entry("library", f"Floor {up + 1} of {title}", "upstairs higher upper floor sealed restricted", place=title, who=keeper,
                        closed="you need a higher rank or leave from the keeper" if up else libraries._terms(lib))
    if here:
        for label, (command, words, terms) in libraries._offers(scene).items():
            yield Entry("library", label, words, terms, here["title"], value=command,
                        move="I " + label[0].lower() + label[1:] + "." if command.startswith(("read |", "return |", "train |")) else "")


def _trade(scene):
    if not (shop := standing.counter(scene)):
        return
    unit = "merit" if shop["unit"] == "merit" else "CC"
    money = purse.funds(scene, unit)
    for item in standing.shelf(scene):
        cost = item["cost"] if unit == "merit" else item["worth"]
        price = standing.says(scene, item['cost'])
        yield Entry("buy", item["name"], f"{item['name']} buy purchase", f"({price}) · {item.get('use') or item['data']['treasure']['kind']}", shop.get("at", scene.place["name"]), shop.get("clerk", ""), closed=f"need {price}" if cost > money else "")
    for item in treasures.among(scene.items(scene.actor["id"])):
        if treasures.tradable(item):
            yield Entry("sell", "Sell " + item["name"], "sell", f"brings {standing._brings(scene, item)}", value=item["name"])


def _board(scene):
    if not standing.of(scene):
        return
    giver = standing.gives(scene, standing.away(scene))
    if (rim := forbidden.edge(scene)) and forbidden.allowed(scene, rim):
        yield Entry("errand", rim["title"], terms="go into the first depth")
    for title, job in families.asks(scene).items():
        yield Entry("errand", title, "accept help agree", job["about"], who=job["who"])
    if jobs := standing.board(scene):
        title = giver["offers"].format(**giver)
        if "pay" in giver:
            yield Entry("visit", giver["at"], "board", title + ": " + "; ".join(job["title"] for job in jobs), giver["at"], giver["clerk"])
        else:
            yield Entry("board", title)
    for job in jobs:
        if job.get("own") in ("rank", "master"):
            continue
        asks = "pays " + standing._worth(giver, job) if "pay" in giver and "own" not in job else ""
        words = "duty job errand board work accept join crew take on" if "pay" in giver else job["title"].partition(" ")[2]
        risk = ("", "quiet", "risky", "dangerous")[job["danger"]]
        move = f"I take the {risk} duty “{job['title']}” for {standing._worth(giver, job)}." if giver.get("errands") == "duties" and asks else ""
        yield Entry("errand", job["title"], words, " ".join(filter(None, (risk, asks, job["about"]))),
                    job["place"], job.get("who", ""), agree="pay" in giver or job.get("own") == "crew", move=move)
    for job in standing.closed(scene):
        yield Entry("again", job["title"], terms=job["about"], place=job["place"], who=job["who"])
    if crew := scene.actor["data"].get("crew"):
        yield Entry("leave", "Leave " + crew["title"], "leave quit resign crew gang band", "for good")
        if giver.get("band") == crew["title"] and crew["rank"] == "second":
            yield Entry("challenge", "Challenge the boss", f"{giver['clerk']} challenge boss lead", "one bout for the crew")


def _current(scene):
    """What needs answering before there is time to look round."""
    state = scene.party["data"]
    last = next((line for line in reversed(scene.lines) if line["kind"] == "gm"), None)
    if state.keys() & {"fight", "threat"} or last and (last["data"] or {}).get("exchange"):
        yield Entry("exchange", "The exchange in front of me", terms="deal with it here or leave it")
        return
    if answers := scene.actor["data"].get("reflection"):
        for answer in answers[1:]:
            yield Entry("reflect", answer, terms=answers[0], move=answer)
        yield Entry("rest", "Leave the question open", value="", move="I leave the question open and rest for an hour.")
    if scene.leads and not standing.deep(scene) and "threat" not in scene.party["data"]:
        on = scene.leads["data"]["errand"]
        job, title, mate = on["is"], on["title"], scene.world.thing(on["mate"])["name"]
        if on["part"] >= standing.ANSWER:
            moves = on.get("answers") or {f"I finish the job “{title}” as ordered despite the trouble.": "Constitution"}
            yield Entry("duty", on["wrong"], terms="answer this problem", value=moves | {f"I give up the job “{title}”.": "leave"}, code="DUTY", work=True)
        else:
            act = f"hunt {job['name']}" if "beast" in job else f"explore {title}" if "at" in job else title[:1].lower() + title[1:]
            if job.get("own") == "family":
                act = f"do what {title} asked"
            site = "" if "at" in job else f" at {job['place']}"
            yield Entry("duty", title, terms=job["about"], who=mate, place=job["place"], value={}, code="DUTY", work=True, move=f"I {act} with {mate}{site}.")


def _places(scene):
    """Doors and work available here, before the player has said a word."""
    one = scene.actor
    if dao.ripe(one):
        insight = dao.WORDS[dao.nature(one)]
        yield Entry("know", insight, terms="if true, a permanent 1d4 on breakthroughs and a quarter level of attainment", move=f"I put my insight into words. {insight}", work=True)
    yield from _streets(scene)
    if mat := pace.mat(scene):
        yield Entry("visit", mat["name"], "bed bunk lodgings quarters dormitory", "your bed", mat["name"])
    yield from _shelves(scene)
    yield from _school(scene)
    yield from _local(scene)
    for line in reversed(scene.lines):
        if line["kind"] == "gm":
            break
        if (detail := line.get("data")) and detail.get("event") and detail["type"] == "talk":
            place = detail["where"]
            yield Entry("gossip", "Ask about the news", value=detail["event"], move=f"I ask around here who can confirm that story from {place}.")
            break
    for name in creeds.here(scene):
        yield Entry("rite", name, terms=creeds.every()[name]["Daily"])
    yield from _board(scene)
    yield from _trade(scene)
    caves_near = delves.nearby(scene)
    for cave in caves_near:
        for name, detail in delves.Crawl(scene, cave["title"]).choices().items():
            yield Entry("delve", name, "cave cavern", detail, cave["title"])
    if caves_near and not scene.out:
        yield Entry("delve", delves.OIL, "lamp oil torch", "5 CC", closed="needs 5 CC" if scene.actor["data"]["coin"] < 5 else "")
    if pace.eligible(scene):
        yield Entry("climb", pace.BEGIN, "trial " + scene.land["trial"]["words"], scene.land["trial"]["is"], value="", code="BEGIN")
    if lesson := tales.lesson(scene):
        yield Entry("morning", "Common morning lesson", "class morning lesson", closed="the morning is over" if scene.world.now % DAY >= 12 * HOUR else "",
                    private=lesson if scene.world.now % DAY < 12 * HOUR else "")
    if standing.of(scene) and not scene.stays:
        for road in roads.ways(scene).values():
            yield Entry("errand", road["title"], terms=atlas.long(atlas.away(scene, road), scene.land["key"]))


def _rise(scene, words, marked=None):
    one, kind = scene.actor, standing.of(scene)
    if kind and (path := standing.ripe(one)) and (not scene.leads or standing.deep(scene)):
        chamber = re.search(r"\bchamber\b", words, re.I)
        toll = kind.get("costs", {}).get("chamber", 0)
        where = "chamber" if chamber else "mat"
        closed = ""
        if chamber and (not standing.home(scene) or kind["unit"] != "hours" and standing.has(scene) < toll):
            closed = "no chamber here" if not standing.home(scene) else f"needs {toll} {kind['unit']}"
        if marked is None and not standing._gate(one, path):
            closed = "mark the choices for the next level on your sheet first"
        return Entry("rise", f"Break through on {path}", "rise breakthrough break through", "ten hours, one roll", closed=closed, value=f"{where} | {marked or ''}")


def _hands(scene, words):
    """Only what is visible on the ground, or in my own hands, can change hands freely."""
    at, me = scene.place, scene.actor
    for one in scene.living:
        data = one["data"]
        if data.get("dying") or data.get("hurt") and not data.get("tended"):
            target = "my" if one is me else one["name"] + "'s"
            yield Entry("care", f"Bandage {target} wound", "bandage bind dress tend first aid", value=one["name"], move=f"I bandage {target} wound.")
    lying = scene.items(at["id"])
    hidden = treasures.unknown(scene, treasures.among(lying))
    for item in lying:
        if item not in hidden:
            yield Entry("hand", "Pick up " + item["name"], "take pick retrieve " + item["name"], place=at["name"], value=(item, me))
    if re.search(r"\b(steal|snatch|lift|swipe|shoplift|without paying)\b", words, re.I):
        for item in _trade(scene):
            if item.kind == "buy" and roads.called(item.name, words):
                yield Entry("steal", "Steal " + item.name, terms="take from the shelf without paying", value=item.name)
    if not re.search(r"\b(hand|give|pass|offer|leave|put|drop|set|pay|return)\b", words, re.I):
        return
    near = [p for p in scene.in_view(words) + pace.others(scene) if named(p["name"], words)]
    for item in scene.items(me["id"]):
        if not roads.called(item["name"], words):
            continue
        if re.search(r"\b(leave|put|drop|set)\b", words, re.I):
            yield Entry("hand", "Put down " + item["name"], value=(item, at))
        for person in near:
            yield Entry("hand", f"Give {item['name']} to {person['name']}", value=(item, person))
    units = {"gold": "GT", "silver": "ST", "copper": "CC"}
    if cash := re.search(r"\b(\d+)\s*(gold|silver|copper|GT|ST|CC)\b", words, re.I):
        amount = cash[1] + " " + units.get(cash[2].lower(), cash[2].upper())
        for person in near:
            yield Entry("pay", f"Give {amount} to {person['name']}", "pay give hand", "a gift", value=(amount, person),
                        closed="short of coin" if int(cash[1]) * mortal.COINS[amount[-2:]] > me["data"]["coin"] else "")


def _other(scene, words):
    """Local actions with their own conditions, including ones known only by name."""
    claim = words and re.search(r"\b(already|promoted|passed|earned|inherited|owed|cleared|admitted|permission|granted|gave me|gives me|hands me|paid me|offers me|allows me|tells me|taught me)\b", words, re.I)
    if claim:
        yield Entry("assertion", "Claim about a result, rank, gift, payment or permission", terms="state a claim or say what another person does", code="CLAIM",
                    direct=bool(re.match(r"^(?:I (?:have )?already\b|(?:The |An? )?[\w' -]+ (?:gave|gives|hands|paid|awards|grants|taught) me\b)", words, re.I)))
    if words and "market" not in scene.party["data"] and "threat" not in scene.party["data"]:
        yield from pace.entries(scene, words)
    if not (scene.leads and not standing.deep(scene) or {"market", "threat"} & scene.party["data"].keys()):
        yield from _person(scene, words)
        if not scene.leads:
            yield from _books(scene, words)
            yield Entry("rest", "Rest an hour", "rest catch breath lie down", value="")
    if "market" not in scene.party["data"] and not (scene.leads or delves.here(scene) or vast.here(scene)):
        yield from _money(scene, words)
    if not {"market", "threat"} & scene.party["data"].keys():
        yield from _hands(scene, words)
    if scene.leads:
        if forbidden.inside(scene):
            yield from forbidden.entries(scene, words)
        return
    if vast.here(scene):
        yield Entry("fact", "", private=vast.page(scene, words))
        yield from _entries(vast.meant(scene, words))
        return
    if "market" in scene.party["data"]:
        yield from _entries(meets.meant(scene) | cargo.meant(scene))
        return
    if title := delves.here(scene):
        crawl = delves.Crawl(scene, title)
        yield Entry("fact", "", private=crawl.page())
        walked = crawl.walked()
        for direction, to in crawl.choices().items():
            if direction != delves.ON:
                yield Entry("delve", direction, terms="walked before" if to in walked else "untried", place=scene.place["name"])
        return
    if "threat" in scene.party["data"]:
        yield from _entries(wilds.guides(scene, words))
        return
    if great.bidding(scene) and great.NUMBER.search(words):
        yield Entry("bid", "Bid on this lot", terms="add maximum bid in figures", code="BID", args=' " " [1-9] [0-9]*', value=lambda n: n)
    if words:
        for source in (games, feasts, lives, papers, walkers, webs, lessons, walking, writing):
            yield from source.entries(scene, words)
    if (hand := scene.party["data"].get("hand")) and hand["owner"] == scene.actor["id"]:
        for how in ("Pay", "Refuse", "Bargain", "Trick", "Fight", "Run"):
            yield Entry("claim", how, terms=hand["who"])
    for source in (great, stones, doors, manuals, journal, meets, cargo):
        yield from _entries(source.meant(scene))
    for source in (crossing, wilds, veins, vast, halls, caves, mysteries, powers, heaven, forming, tongues, folds, herbs):
        yield from _entries(source.meant(scene, words))
    yield from _entries(wilds.guides(scene, words) | hidden.leads(scene, words))
    if standing.of(scene) and not scene.stays:
        yield from _entries(beasts.meant(scene, words))
    for i, cache in enumerate(souls.hidden(scene)):
        if cache["here"]:
            yield Entry("unearth", "Retrieve my cache " + cache["about"], value=cache["id"], code=f"CACHE {i}")
    if words and not claim and not great.busy(scene):
        changing = "Leave this matter for something else" if scene.party["data"].get("scene") else "Pursue a new mystery or danger"
        yield Entry("turn", changing, code="TURN")
        yield Entry("face", "Start or continue a challenge, bout, confrontation or argument here", code="FACE", value=True)


PERSONAL = {"fact", "person", "known", "promise", "exchange", "summons", "item", "rite", "board"}
INTENT = """Which listed move is the player doing? Return its code and requested arguments. DUTY performs the work or answers its problem. CLAIM asserts a result. NOTHING is for other deeds, talk or inquiries. Prices means browsing. Choose closed moves when requested. TALK addresses another player, APPROACH joins them. FACE starts or keeps a challenge, argument or confrontation open. Giving up, making peace or stepping away ends it. TURN starts or leaves an adventure."""


class Picture:
    """Built for one person at one moment. A move or a new passage gets a fresh view."""
    def __init__(self, scene, words=""):
        self.scene = scene
        self.own = [*_own(scene), *_traits(scene, scene.actor)]
        self.here = list(_other(scene, words))
        if not (scene.leads or delves.here(scene) or vast.here(scene) or "market" in scene.party["data"]):
            self.here[:0] = _places(scene)
            town = families.town(scene)
            spots = {spot["name"] for spot in scene.nearby() if self.place(spot["name"]) == spot["name"]}
            if words:
                spots.update(p["name"] for p in scene.world.things("kind='place' AND region=? AND state='' AND instr(lower(?), lower(name))", scene.land["key"], words)
                             if scene.world.town(p["id"]) in cities.roots(scene, cities.here(scene)))
            if town == scene.land["map"]["town"]:
                local = {town, scene.land["sect"]} if sect.home(scene) else {town}
                spots.update(row["name"] for row in scene.land["places"] if row.get("in") in local)
            taken = {row.name for row in self.here if row.name == row.place or row.kind in ("fathom", "travel", "walk")} | {scene.place["name"]}
            self.here.extend(Entry("visit", name, place=name) for name in sorted(spots - taken, key=lambda name: (-len(name), name)))
            if words:
                self.here[:0] = self._requests(words, town)
        self.current = list(_current(scene))
        self.todo = [row for row in (*self.current, *self.own, *self.here) if row.work and not row.closed]
        self.here[:0] = self.current
        for row in (*self.todo, *self.here):
            if not row.closed:
                row.move = row.suggestion()
        self.known = ", ".join(row.name for row in self.own if row.kind == "known")
        offers = ((r["data"] or {}).get("choices", []) for r in reversed(scene.lines) if r["kind"] == "gm")
        next(offers, None)  # the passage being offered, even when its first move is visible already
        self.introduction, self.last_move = scene.before(unrecorded=True)
        self.unused = [choice for choice in next(offers, ()) if choice != self.last_move]

    @staticmethod
    def submitted(scene, words, marked):
        """Decisions made at the table, including the choices marked on a character sheet."""
        from . import gm
        data, said = scene.actor["data"], words.strip(" .!?")
        if words.lower().startswith("/note "):
            return Entry("note", words[6:])
        if words.lower().startswith("/ask "):
            return Entry("ask", words[5:])
        if data.get("dying"):
            return Entry("cling", "")
        if "open" in data:
            if "settle" in marked and re.search(r"\b(settle|take (?:this|the chosen) form|form my foundation)\b", said, re.I):
                return Entry("settle", "Settle", value=marked["settle"])
            return Entry("ask", words)
        if data["trial"] == "offered" and "vow" in marked and re.fullmatch(r"(?:I )?(?:take|make|swear|accept|choose) (?:my |the |this )?(?:chosen |selected )?(?:way|vow)", said, re.I):
            return Entry("vow", "Take the vow", value=marked["vow"])
        if pace.SKIP.fullmatch(said) and pace.free(scene):
            return Entry("skip", "")
        if gm.LOOKS.fullmatch(said) and not standing.deep(scene):
            return Entry("look", "")
        if pace.others(scene) and pace.free(scene) and re.fullmatch(r"(?:I )?(?:go my own way|leave the party|part ways)", said, re.I):
            return Entry("part", "")
        if "fight" in scene.party["data"] and re.fullmatch(r"(?:I )?(?:fight on the board|quick battle|let the fight play out)", said, re.I):
            return Entry("fight", "board" if "board" in said.lower() else "")
        if "rise" in marked and re.search(r"^(?:I )?(?:try to |attempt (?:a )?)?break ?through\b", said, re.I):
            return _rise(scene, words, marked["rise"])

    def next_move(self):
        """Start with a real action in hand when the story is at its door."""
        here = self.place(self.scene.place["name"])
        return next((row for row in self.todo if row.move and row.move not in self.unused and (row.kind in ("promise", "know") or row.place == here)), None)

    def personal(self, brief=False, *, settled=False):
        carries = ", ".join(row.name if brief else row.line() for row in self.own if row.kind == "item")
        facts = "; ".join(r.line() for r in (*self.own, *self.here) if r.kind == "fact" and r.name)
        state = (f"Carries: {carries}." + (f"\nCurrent condition: {facts}" if facts else "")
                 + (f"\nAlready learned and in use (never search or ask for a copy): {self.known}." if self.known else ""))
        if settled:
            return state
        awaiting = "; ".join(row.line() for row in self.own if row.kind == "promise" and not row.work)
        work = "\n".join("- " + row.line() for row in self.todo)
        return state + (f"\nOthers owe me: {awaiting}" if awaiting else "") + f"\nSTILL TO DO:\n{work or 'Nothing owed.'}"

    def choices(self):
        """Open moves at this place first. A person's name is usable only while in sight."""
        rows = self.current or self.available()
        return "Here with me: " + (", ".join(self.company) or "nobody in sight") + ("\nAvailable now: " + "; ".join(row.line() for row in rows) if rows else "")

    @property
    def company(self):
        return [r.name for r in self.here if r.kind == "person"] + [one["name"] for one in pace.others(self.scene)]

    def available(self):
        at = self.place(self.scene.place["name"])
        used = roads._said(self.last_move)
        open_ = [r for r in self.here if r.name and not r.closed and not r.work and r.kind not in ("person", "face", "turn", "again", "quit")
                 and not (used and roads._said(r.name) and roads._said(r.name) <= used)
                 and (r.kind != "visit" or r.place != self.scene.place["name"])
                 and (r.kind != "sleep" or self.scene.world.now % DAY >= 17 * HOUR or used & {"room", "bed", "night", "inn"})
                 and (r.kind != "library" or r.name != r.place or r.name != self.scene.place["name"])]
        # Keep different things to do in view, even beside a shelf with a hundred books.
        said = roads._said(self.scene.last)
        board = any(row.words == "board" and row.place == at for row in self.here)
        passed = roads._said(" ".join(self.unused))
        def order(row):
            names = roads._said(row.name)
            here = row.place == at or row.kind in ("treat", "ready", "rise", "bouts", "war", "search")
            priority = row.kind == "gossip" or row.terms == "your bed" or board and row.kind == "errand" and row.agree or row.kind == "sleep" and bool(used & names)
            return (not priority, not here, len(names & passed) >= 2, row.kind not in ("spar", "treat", "ready", "rise", "bouts", "war", "library", "search", "sleep"),
                    -len(names & said), row.kind in ("rest", "practise", "sell", "dues"))
        kept = {}
        for row in sorted(open_, key=order):
            if row.kind == "library" and row.name.startswith("Read ") and row.value.split(" | ")[-1].lower() in self.last_move.lower():
                continue
            kept.setdefault(row.kind, []).append(row)
        return [rows[i] for i in range(2) for rows in kept.values() if len(rows) > i][:8]

    def _requests(self, words, town):
        """A request for directions or prices doesn't accept the job or buy the goods."""
        scene, said = self.scene, roads._said(words)
        going = re.match(r"(?:i )?(?:go|head|walk|return|make my way|look for|find|visit|enter)\b", plain(words))
        if (going or said & {"open", "climb", "reach", "access"}) and said & {"sealed", "restricted", "upper", "upstairs"}:
            for row in self.here:
                if row.kind == "library" and row.closed and row.place == scene.place["name"]:
                    row.direct = True
                    return
        if going and re.fullmatch(r"(?:i )?(?:go|head|walk|return)(?: back)? home", plain(words)):
            home = next((row for row in inns.view(scene) if row.get("mine")), None) or pace.mat(scene)
            if home:
                yield Entry("visit", home["name"], direct=True)
                return
        if going and ("postings" in said or "board" in said and said & {"duty", "job", "work", "errand"}):
            for row in self.here:
                if row.words == "board":
                    row.direct = True
                    return
        if going and not pace.NIGHT.search(words) and not any(r.kind in ("roam", "fathom", "camp") for r in self.here):
            if said & {"prices", "sale", "worth", "see", "browse", "sells", "stock"} and not said & {"buy", "sell", "purchase"}:
                stores = {row.place: row for row in self.here if row.kind == "quote"}
                for row in self.here:
                    if row.kind == "visit" and (row.closed or row.name in stores) and (plain(row.name) in plain(words) or (said - {"shop"}) & roads._said(row.words)):
                        target = row if row.closed else stores[row.name]
                        target.direct = True
                        return
            if said & {"inn", "tavern", "lodging"} and (inn := inns.lodging(scene)):
                if not any(row.kind == "visit" and plain(row.name) in plain(words) for row in self.here):
                    yield Entry("visit", inn["name"], place=inn["name"], direct=True)
                    return
            if town == scene.land["map"]["town"] and said & {"shelter", "lodgings", "shed"} and said & roads._said(scene.land["start"]):
                yield Entry("visit", scene.land["start"], place=scene.land["start"], direct=True)
                return
            if said & {"shrine", "temple"}:
                sites = [row.name for row in self.here if row.kind == "visit" and roads._said(row.name) & {"shrine", "temple"}]
                if town == scene.land["map"]["town"] and scene.land["order"] == "temple":
                    sites.append(scene.land["sect"])
                if sites:
                    door = next((name for name in sites if plain(name) in plain(words)), sites[0])
                    yield Entry("visit", door, place=door, direct=True)
                    return
        if not re.match(r"(?:i )?(?:ask|where|look for|looking for|find|show|how much|what (?:is|does|work))\b", plain(words)) or any(r.name == words and r.kind not in PERSONAL for r in self.here):
            return
        if said & {"job", "jobs", "work", "duties"} and not said & {"board", "accept", "take", "finish", "start"}:
            rows = [r for r in self.here if r.kind in ("chore", "errand") and not r.work and not r.closed]
            info = "You find these openings.\n\n" + "\n".join(r.line() for r in rows[:3]) if rows else "No one here has work to offer you today."
        elif said & {"teacher", "teachers", "lesson"} and not said & {"attend", "morning", "afternoon", "class"}:
            rows = [r for r in self.here if r.kind in ("course", "morning", "pupil", "attend") and not r.closed]
            info = "You can still catch a lesson today.\n\n" + "\n".join(r.line() for r in rows[:3]) if rows else "You ask around, but nobody here can take you for a lesson today."
        elif said & {"meal", "breakfast", "food", "supper", "dinner"} and said & {"costs", "cost", "much", "price"}:
            info = "Your board comes out of your living expenses each season. An ordinary meal costs you nothing extra."
        else:
            return
        yield Entry("answer", info, direct=True)

    def directions(self, count, done=""):
        """A settled move leads to actual work. After free play, leave room for a conversation."""
        at = self.place(self.scene.place["name"])
        if self.current and self.current[0].kind == "exchange":
            return [("NEXT", "", "Meet the challenge directly, here and now."),
                    ("SOMEBODY", "", "Answer the person in front of me in my own words."),
                    ("WONDER", "", "Find a different way to turn this exchange to my advantage."),
                    ("AWAY", "I step back and leave it at that.", "")]
        if self.current:
            return [("NEXT", move, r.name) for r in self.current for move in ((r.move,) if r.move else r.value)][:count]
        jobs = sorted(self.todo, key=lambda r: (r.move in self.unused, not r.move, r.place != at))[:2]
        loan = self.scene.actor["data"].get("loan")
        give = next((r.move for r in self.here if r.kind == "library" and r.move and r.value.startswith("return |")), "") if loan else ""
        moves = [("NEXT", give if give and r.kind == "promise" and r.value == str(loan["promise"]) else r.move, r.line()) for r in jobs]
        here = [r for r in self.available() if r.move and r.move != self.last_move and not (r.kind == "climb" and pace.called(self.scene))
                and not (done == r.kind == "quote" and r.place == at)]
        for r in sorted(here, key=lambda r: (r.move in self.unused, r.kind == done)):
            if len(moves) >= count - (not done):
                break
            if not any(r.move == move for _, move, _ in moves):
                moves.append(("PLACE" if r.kind == "visit" else "WONDER", r.move, ""))
        speaker = next((name for name in self.company if named(name, self.scene.last)), "")
        company = f"Ask {speaker} about something here." if speaker else "Ask about a real opportunity here."
        moves.append(("SOMEBODY", "", company))
        return (moves + [("WONDER", "", "Learn the reason for something here."), ("SELF", "", "Train or recover strength."), ("PLACE", "", "Go somewhere with a purpose.")])[:count]

    def page(self, teller=False, action="", settled=False):
        """Current facts, plus the service or person named by the player."""
        at, said = self.scene.place["name"], roads._said(action)
        lines = []
        for row in self.here:
            if row.kind in ("sell", "buy", "quote") or row.terms == "your bed" or row.kind == "sleep" and row.move:
                continue
            if (row.kind == "person" or settled and row.work) and not row.private or row.kind == "library" and row.name != row.place and row.value:
                continue
            if row.private and teller or row.work or row.place == at or row.words == "board" and said & {"board", "job", "work", "duties", "duty"} or (action and row.name and roads.called(row.name, action)):
                if text := row.line(teller):
                    lines.append(text)
        if not settled and (not action or said & {"where", "find", "directions", "nearby", "work", "shop", "job", "buy", "hire"}):
            lines.extend(r.line() for r in self.available() if r.terms != "your bed" and not (r.kind == "sleep" and r.move))
        stock = [row for row in self.here if row.kind in ("buy", "sell")]
        if stock and (stock[0].place == at or said & {"buy", "sell", "afford", "price", "sale", "shop"}):
            prices = "; ".join(r.posted() for r in stock if not action or not r.closed or roads.called(r.name, action))
            lines.append(f"Counter at {stock[0].place}. " + (prices or "Nothing here is within their means."))
        return self.personal(brief=True, settled=settled) + f"\n\nHERE AND NEARBY. You are now at {at}. Use these names and limits.\n" + "\n".join("- " + line for line in dict.fromkeys(lines))

    def place(self, name):
        """An entrance, a room or a nickname for a local service has the same address."""
        key = f" {plain(name)} "
        sites = [row for row in self.here if row.name == row.place]
        for row in sites:
            if f" {plain(row.name)} " in key:
                return row.name
        for row in sites:
            if row.kind in ("library", "visit") and roads._said(name) & set(row.words.split()) & {
                    "library", "inn", "tavern", "bathhouse", "smith", "blacksmith", "forge", "bookshop", "pawnshop"}:
                return row.name
        return name

    def item(self, name):
        """A named article already here keeps its identity when described more fully."""
        stock = (r.name for r in (*self.own, *self.here) if r.kind in ("item", "buy") and f" {plain(r.name)} " in f" {plain(name)} ")
        return max(stock, key=len, default=name)

    def records(self):
        scene = self.scene
        names = "; ".join(dict.fromkeys([*self.company, *(r.name for r in self.here if r.name == r.place and r.name and named(r.name, scene.last))]))
        matters = "; ".join(r.line() for r in self.todo if r.kind == "promise" or r.name == r.place)
        earlier = f"Just before, for names and looks only: {self.introduction}\n" if self.introduction else ""
        return (f"RECORDS for {scene.actor['name']} at {scene.place['name']}, {clock_label(scene.world.now)}.\n"
                f"HERE AND NEARBY: {names}\nAlready recorded: {matters}\n{earlier}The player: {self.last_move}")

    def follow(self, words):
        """Only a command we can settle here without asking the storyteller."""
        command = self.choose(words, None)
        if command and command[0] in ("visit", "buy", "sell", "hand", "pay", "care", "rest", "sleep", "cultivate", "chore", "eat", "work", "homework", "vein"):
            return command
        for row in self.here:
            if row.kind in ("sleep", "cultivate") and not row.move and not row.closed and not walls.barred(self.scene):
                return row.command()
            if row.kind == "visit" and not row.closed and plain(words).removeprefix("i ") == plain("go to " + row.name):
                return row.command()
            if row.kind == "vein" and plain(row.name) == plain(words).removeprefix("i "):
                return row.command()

    def choose(self, words, ask, away=()):
        if self.current and self.current[0].kind == "exchange" and self.scene.offered().get("ways", {}).get(words) == "AWAY":
            return "face", False
        if re.fullmatch(r"(?:i )?(?:buy|purchase) it", plain(words)):
            goods = [r for r in self.here if r.kind == "buy" and named(r.name, self.scene.last)]
            if len(goods) == 1:
                return goods[0].command()
        if action := treasures.trying(self.scene, words):
            return action
        if "reflection" in self.scene.actor["data"] and (answer := re.fullmatch(r"(?:my answer is|I answer|answer)[:, ]+(.+)", words, re.I)):
            return "reflect", answer[1]
        if (match := re.fullmatch(r"(?:I )?(follow|stop following) (.+?)['’]s (?:lessons|classes)\.?", words, re.I)) and sect.home(self.scene):
            for name in courses.read(self.scene.land["house"]):
                if name.lower() == match[2].lower():
                    return "course", f"{match[1].lower()} | {name}"
        if any(row.kind == "spar" for row in self.here):
            if re.fullmatch(r"(?:i )?(?:(?:want to |go (?:to )?|would like to )?spar(?: with a disciple(?: of my level)?)?|look for a sparring partner|ask for a (?:friendly |practice )?bout)", plain(words)):
                return "spar", "spar"
        beside = [Entry("talk", one["name"], terms="address this player here", value=one, code=f"TALK {i}") for i, one in enumerate(pace.others(self.scene))]
        visit = [Entry("join", one["name"], terms="go and join this player", value=one["id"], code=f"APPROACH {i}") for i, one in enumerate(away) if named(one["name"], words)]
        return choose(self.scene, words, ask, (*self.here, *self.own, *beside, *visit), self.personal(brief=True))


def steps(words):
    """A second command can follow a game action. Timing a single deed never splits it."""
    first, *rest = re.split(r"(?:(?:[,.]| and|, and) then |[.] (?:In the morning|After that),? |(?:,| and) (?=(?:I )?(?:buy|sell)\b)|[.] (?=(?:I |\w+!)))", words, 1, flags=re.I)
    next_ = rest[0].strip().removeprefix("I ").rstrip(".") if rest else ""
    if not next_ or len(re.findall('["“”]', first)) % 2 or re.search(r"\b(?:if|when|once|wait|watch|time my|as soon as)\b[^,.]*$", first, re.I):
        return words, ""  # spoken aloud, or what they do only if something happens
    return first, f"I {next_}" + ("" if next_.endswith(("!", "?")) else ".")


def choose(scene, words, ask, entries, personal=""):
    choices, entries = {}, tuple(entries)
    # Words inside a learned name describe the player, not a destination or a purchase.
    said = roads._said(words)
    said -= {term for row in entries if row.kind == "known" and row.name.lower() in words.lower() for term in roads._said(row.name)}
    stealing = {r.value for r in entries if r.kind == "steal"}
    for row in entries:
        if row.kind == "duty" and words in row.value:
            return row.command()
        if row.kind == "promise" and row.move and words == row.move:
            return "work", (row.name, row.value)
        if row.kind == "errand" and row.name != scene.place["name"] and not standing.AGREES.search(words) and plain(row.name) not in plain(words):
            continue
        if row.kind == "buy" and row.name in stealing:
            continue
        if row.terms == "your bed" and re.fullmatch(r"(i )?(go|return|head|walk)( back)? to (my |the )?(bed|room|bunk|dormitory|lodgings|quarters)", plain(words)):
            return row.command()
        if row.direct or row.kind in ("hand", "pay", "steal") and plain(words).removeprefix("i ") == plain(row.name) or row.kind == "climb" and words == row.name or row.move and (words == row.move or not ask and plain(words) == plain(row.move)):
            return row.command()
        if row.move and row.kind in ("cultivate", "practise", "sleep", "spar", "gossip", "know", "rest", "reflect"):
            continue  # these buttons have their own commands; typed practice can specify a duration
        if row.kind == "promise" and row.work and re.search(r"\b(?:spend\w*|for) (?:\w+ ){1,3}(?:hours?|minutes?)\b", row.name, re.I):
            row = Entry("work", row.name.partition(" (by ")[0], row.name, who=row.who, value=(row.name, row.value))
        # Inn prices belong to the offered moves. Free text has one sleep command from pace.entries.
        if row.kind in PERSONAL or row.kind == "sleep" and row.move or row.kind == "sell" and not standing.SELLS.search(words):
            continue
        if (row.agree or row.kind == "pupil") and not standing.AGREES.search(words) and plain(row.name) != plain(words):
            continue
        if row.place == scene.place["name"] and (row.kind == "visit" or row.value == "visit | " + row.place):
            continue
        if (not row.words and row.kind not in ("visit", "errand") or roads.called(row.name, words) or
                said & roads._said(row.words) or row.name == scene.place["name"]):
            choices[row.code or str(len(choices) + 1)] = row
    if not choices or not ask:
        return
    items = "\n".join(f"{key}: {row.line()} · {row.kind if row.name != row.place else 'go there'}" for key, row in choices.items())
    if delves.here(scene):
        items += "\nIn a cave, on means the first untried way. Back goes one room, out goes all the way if possible. Wait or work here means NOTHING."
    question = f"{personal}\nHere: {scene.place['name']}, {clock_label(scene.world.now)}. {' '.join(scene.last.split()[-75:])}\nNOTHING: Speech, questions or another action.\n{items}\nWhat they do: {words}\nAnswer:"
    shape = 'root ::= "NOTHING"' + "".join(" | " + json.dumps(k, ensure_ascii=False) + row.args for k, row in choices.items())
    answer = ask(INTENT, question, shape).strip()
    for code, row in choices.items():  # not every storyteller keeps to the shape
        args = re.sub(r'"([^"]*)"|\s+', lambda part: re.escape(part[1] or ""), row.args)
        if answer.startswith(code) and re.fullmatch(args, answer[len(code):]):
            return row.command(answer[len(code) + 1:])
