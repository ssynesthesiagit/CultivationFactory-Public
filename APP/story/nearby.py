"""One character's surroundings. A move has the same name in the story, records and game."""
from __future__ import annotations

from dataclasses import dataclass
import json
import re

from . import arts, atlas, beasts, cargo, caves, courses, creeds, crossing, dao, delves, doors, families, folds, forbidden, forming, great, halls, heaven, herbs, hidden, inns, journal, jungle, libraries, manuals, meets, mortal, mysteries, pace, powers, purse, roads, sect, souls, standing, stones, tales, tongues, treasures, vast, veins, wilds, writing
from . import feasts, games, lessons, lives, papers, walkers, walking, webs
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

    def command(self, extra=""):
        if self.closed:
            return "closed", self
        return self.kind, self.value(extra) if callable(self.value) else self.name if self.value is None else self.value


def _entries(actions):
    for name, (kind, words, terms) in actions.items():
        yield Entry(kind, name, words, terms, value=name.removeprefix("Sell ") if kind == "sell" else name)


def _own(scene):
    one = scene.actor
    if next_ := one["data"].get("next"):
        yield Entry("plan", next_, work=True, move=next_)
    # Old exchanges have a single record. Recover the player's half until the story shows it done.
    trades = scene.world.rows("SELECT id,text FROM line WHERE who=? AND at>=? AND kind='note' AND json_extract(data,'$.type')='promise' AND instr(text,?)",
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
        yield Entry("promise", row["about"], terms=scene.left(row).lstrip(". "), who=f"for {whom}" if mine and whom else row["name"], work=mine, move=move)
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
        yield Entry("visit", row["name"], words, what + (f", {row['price']}" if row.get("price") else ""),
                    row["name"], row.get("person") or row.get("seller", ""), private=inns.page(scene) if row["here"] else "")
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
            yield Entry("library", f"Floor {up + 1} of {title}", "upstairs higher upper floor", place=title, who=keeper,
                        closed="needs a higher rank or leave from the keeper" if up else libraries._terms(lib))
    if here:
        for label, (command, words, terms) in libraries._offers(scene).items():
            yield Entry("library", label, words, terms, here["title"], value=command,
                        move="I " + label[0].lower() + label[1:] + "." if command.startswith(("read |", "return |", "train |")) else "")


def _trade(scene):
    if "unit" not in (shop := standing.shop(scene) or {}) or not purse.place(scene):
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


def _places(scene):
    """Doors and work available here, before the player has said a word."""
    one = scene.actor
    if answers := one["data"].get("reflection"):
        for answer in answers[1:]:
            yield Entry("reflect", answer, move=answer)
        yield Entry("rest", "I leave the question open and rest for an hour.", move="I leave the question open and rest for an hour.")
    if dao.ripe(one):
        insight = dao.WORDS[dao.nature(one)]
        yield Entry("know", insight, terms="if true, a permanent 1d4 on breakthroughs and a quarter level of attainment", move=f"I put my insight into words. {insight}", work=True)
    yield from _streets(scene)
    yield from _shelves(scene)
    yield from _school(scene)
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
                    private=lesson)
    if standing.of(scene) and not scene.stays:
        for road in roads.ways(scene).values():
            yield Entry("errand", road["title"], terms=atlas.long(atlas.away(scene, road), scene.land["key"]))


def _other(scene, words):
    """Local actions with their own conditions, including ones known only by name."""
    if words and "market" not in scene.party["data"] and "threat" not in scene.party["data"]:
        yield from pace.entries(scene, words)
    if scene.leads:
        if forbidden.inside(scene):
            yield from forbidden.entries(scene, words)
        return
    if vast.here(scene):
        yield from _entries(vast.meant(scene, words))
        return
    if "market" in scene.party["data"]:
        yield from _entries(meets.meant(scene) | cargo.meant(scene))
        return
    if title := delves.here(scene):
        crawl = delves.Crawl(scene, title)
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
    if words and not great.busy(scene):
        changing = "Leave this matter for something else" if scene.party["data"].get("scene") else "Pursue a new mystery or danger"
        yield Entry("turn", changing, code="TURN")


PERSONAL = {"known", "promise", "plan", "summons", "item", "rite", "board"}
INTENT = """Which listed action does the player take now? Return just its number or code from before the colon. Include arguments only when requested. Use the current situation for 'there', 'this one' or 'go in'. A destination may be named by its purpose. TALK only for directly addressing a companion. APPROACH only for going to meet a player. To see a shop’s goods, prices or resale values, even on arrival, pick its Prices entry. This includes asking what you can afford. For doing a promised shift pick the work entry. Just asking about work is NOTHING. Looking for a service means go there, choosing the cheapest if no preference. An unavailable service means its closed entry. TURN is only for deliberately starting or leaving an adventure. Visiting a shop is not buying. Looking for work is not accepting a duty. Use the character’s own house for an unnamed service. Pick a closed entry if requested. Never fill in an unrelated deed. Answer with the number or code only."""


class Picture:
    """Built for one person at one moment. A move or a new passage gets a fresh view."""
    def __init__(self, scene, words=""):
        self.scene = scene
        self.own = list(_own(scene))
        self.here = list(_other(scene, words))
        if not (scene.leads or delves.here(scene) or vast.here(scene) or {"market", "threat"} & scene.party["data"].keys()):
            self.here[:0] = _places(scene)
            town = families.town(scene)
            spots = {spot["name"] for spot in scene.nearby() if self.place(spot["name"]) == spot["name"]}
            if town == scene.land["map"]["town"]:
                local = {town, scene.land["sect"]} if sect.home(scene) else {town}
                spots.update(row["name"] for row in scene.land["places"] if row.get("in") in local)
            taken = {row.name for row in self.here if row.name == row.place} | {scene.place["name"]}
            self.here.extend(Entry("visit", name, place=name) for name in sorted(spots - taken))
        self.todo = [row for row in (*self.own, *self.here) if row.work and not row.closed]
        self.known = ", ".join(row.name for row in self.own if row.kind == "known")
        last = next((r["data"]["choices"] for r in reversed(scene.lines) if r["kind"] == "gm" and (r["data"] or {}).get("choices")), [])
        self.unused = [choice for choice in last if choice != scene.before()[1]]

    def plans(self):
        """Use the same playable actions for today's choices and for typed moves."""
        options = [row for row in self.here if row.move and not row.closed]
        if options and options[0].kind == "reflect":
            return options[:4]
        # Rotate the invitations, keeping any promise and taking only one job or book at a time.
        work = [row for row in self.todo if row.move and row.move not in self.unused]
        options.sort(key=lambda row: (row.move in self.unused, row.kind == "spar" and self.scene.before()[1] == row.move,
                                      row.kind != "gossip", row.kind != "library", "dangerous duty" not in row.move, row.kind == "chore"))
        picks = {}
        for row in work[:1] + options:
            picks.setdefault(row.kind, row)
        return list(picks.values())[:4]

    def next_move(self):
        """Start with a real action in hand when the story is at its door."""
        here = self.place(self.scene.place["name"])
        return next((row for row in self.todo if row.move and row.move not in self.unused and (row.kind in ("plan", "promise", "know") or row.place == here)), None)

    def personal(self, deferred=""):
        carries = ", ".join(row.line() for row in self.own if row.kind == "item")
        awaiting = "; ".join(row.line() for row in self.own if row.kind == "promise" and not row.work)
        work = "\n".join("- " + row.line() for row in self.todo if row.name != deferred)
        return (f"Carries: {carries}."
                + (f"\nOthers owe me: {awaiting}" if awaiting else "")
                + (f"\nAlready learned and in use (never search or ask for a copy): {self.known}." if self.known else "")
                + f"\nSTILL TO DO (unless settled in the last passage):\n{work or 'Nothing owed.'}")

    def page(self, teller=False):
        lines = [row.line(teller) for row in sorted(self.here, key=lambda row: row.place == self.scene.place["name"])
                 if row.kind not in ("buy", "sell", "quote")
                 and not (teller and row.kind == "library" and row.name != row.place and row.value)]
        stock = [row for row in self.here if row.kind in ("buy", "sell")]
        if stock:
            prices = "; ".join(row.posted() for row in stock)
            cash = "Nothing here is within their means. " if all(row.closed for row in stock if row.kind == "buy") else ""
            lines.append(f"Counter at {stock[0].place}. {cash}Show a shopper an actual item from the list. Leave the numbers to the written price. Nothing else for sale.\n" + prices)
        return (self.personal() + f"\n\nHERE AND NEARBY. You are now at {self.scene.place['name']}. Use these names, keepers, prices and limits. A gate, porch or back room belongs to its place. "
                "Use a place's description for atmosphere. Only these services exist. If missing or closed, say why. Never invent a way in, wages, prices, lessons or goods.\n"
                + "\n".join("- " + line for line in dict.fromkeys(lines)))

    def choices(self):
        """Only what the player's own page discloses. Never send the teller's notes."""
        at = self.place(self.scene.place["name"])
        local = [row.line() for row in self.here if not row.closed and not row.work and (
            row.kind == "library" and (row.place == at or row.name.startswith("Read ")) or
            not self.todo and row.kind in ("chore", "morning", "visit", "library") and row.terms)]
        return ("Available now: " + "; ".join(local)
                + ("\nPassed up last time. Don't repeat these: " + "; ".join(move.removeprefix("I ").rstrip(".") for move in self.unused) if self.unused else ""))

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
        first, later = steps(scene.before()[1])
        names = "; ".join(dict.fromkeys(row.line() if row.name == row.place else row.name for row in self.here if row.name == row.place or row.kind in ("buy", "errand", "course", "chore")))
        news = "\n".join(f"{row['id']}: {courses.news(scene, row)}" for row in scene.news())
        return (f"RECORDS for {scene.actor['name']} at {scene.place['name']}, {clock_label(scene.world.now)}.\n"
                f"HERE AND NEARBY: {names}\n{self.personal(later)}\n{news}\nThe player: {first}")

    def choose(self, words, ask, away=()):
        if "reflection" in self.scene.actor["data"] and (answer := re.fullmatch(r"(?:my answer is|I answer|answer)[:, ]+(.+)", words, re.I)):
            return "reflect", answer[1]
        if (match := re.fullmatch(r"(?:I )?(follow|stop following) (.+?)['’]s (?:lessons|classes)\.?", words, re.I)) and sect.home(self.scene):
            for name in courses.read(self.scene.land["house"]):
                if name.lower() == match[2].lower():
                    return "course", f"{match[1].lower()} | {name}"
        if any(row.kind == "spar" for row in self.here):
            if re.match(r"^(?:I )?(?:(?:want to |go (?:to )?|would like to )?spar\b|look for a sparring partner\b|ask for a (?:friendly |practice )?bout\b)", words, re.I):
                return "spar", "spar"
        beside = [Entry("talk", one["name"], terms="address this player here", value=one, code=f"TALK {i}") for i, one in enumerate(pace.others(self.scene))]
        visit = [Entry("join", one["name"], terms="go and join this player", value=one["id"], code=f"APPROACH {i}") for i, one in enumerate(away) if named(one["name"], words)]
        return choose(self.scene, words, ask, (*self.here, *self.own, *beside, *visit), self.personal())


def steps(words):
    """An explicit second intention stays on the player's own list until acted on."""
    first, *rest = re.split(r"(?:(?:[,.]| and|, and) then | so I can |[.] (?:In the morning|After that),? )", words, 1, flags=re.I)
    next_ = rest[0].strip().removeprefix("I ").rstrip(".") if rest else ""
    if not next_ or len(re.findall('["“”]', first)) % 2 or re.search(r"\b(?:if|when|once)\b[^,.]*$", first, re.I):
        return words, ""  # spoken aloud, or what they do only if something happens
    return first, f"I {next_}."


def choose(scene, words, ask, entries, personal=""):
    choices, entries = {}, tuple(entries)
    # Words inside a learned name describe the player, not a destination or a purchase.
    said = roads._said(words)
    said -= {term for row in entries if row.kind == "known" and row.name.lower() in words.lower() for term in roads._said(row.name)}
    for row in entries:
        if row.kind == "promise" and row.move and words == row.move:
            return "work", row.name
        if row.direct or row.kind == "climb" and words == row.name or row.move and row.kind != "plan" and words == row.move:
            return row.command()
        if row.move and row.kind in ("cultivate", "practise", "sleep", "spar", "gossip", "know", "rest", "reflect"):
            continue  # these buttons have their own commands; typed practice can specify a duration
        if row.kind == "promise" and row.work and re.search(r"\b(?:spend\w*|for) (?:\w+ ){1,3}(?:hours?|minutes?)\b", row.name, re.I):
            row = Entry("work", row.name, row.name, who=row.who)
        if row.kind in PERSONAL or row.kind == "sell" and not standing.SELLS.search(words):
            continue
        if (row.agree or row.kind == "pupil") and not standing.AGREES.search(words) and plain(row.name) != plain(words):
            continue
        if row.place == scene.place["name"] and (row.kind == "visit" or row.value == "visit | " + row.place):
            continue
        if (not row.words and row.kind not in ("visit", "errand") or roads.called(row.name, words) or
                said & roads._said(row.words) or row.name == scene.place["name"]):
            choices[row.code or str(len(choices) + 1)] = row
    if not choices:
        return
    items = "\n".join(f"{key}: {row.line()} · {row.kind if row.name != row.place else 'go there'}" for key, row in choices.items())
    if delves.here(scene):
        items += "\nIn a cave, on means the first untried way. Back goes one room, out goes all the way if possible. Wait or work here means NOTHING."
    question = f"{personal}\nHere: {scene.place['name']}, {clock_label(scene.world.now)}. {' '.join(scene.last.split()[-75:])}\nNOTHING: Simple speech, a question or an ordinary task. Continue the current business.\n{items}\nWhat they do: {words}\nAnswer:"
    shape = 'root ::= "NOTHING"' + "".join(" | " + json.dumps(k, ensure_ascii=False) + row.args for k, row in choices.items())
    answer = ask(INTENT, question, shape).strip()
    for code, row in choices.items():  # not every storyteller keeps to the shape
        args = re.sub(r'"([^"]*)"|\s+', lambda part: re.escape(part[1] or ""), row.args)
        if answer.startswith(code) and re.fullmatch(args, answer[len(code):]):
            return row.command(answer[len(code) + 1:])
