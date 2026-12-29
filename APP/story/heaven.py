"""One private history per world. Only the writer reads the rolls. The storyteller gets what a person can see.
The clock belongs to the world, even when several lands catch up on the same day.
"""
from __future__ import annotations

from functools import lru_cache
import re

from . import atlas, book, dao, days, houses, mind, mortal, mysteries, powers, roads, treasures
from .world import DAY, clock_label

YEAR = atlas.SEASON * atlas.YEAR
SEATS, YEARS = (5, 9), (1101, 4200)
FORWARD, BACK, REST = 1 / 90, 1 / 400, YEAR
ALLY, TURN, FALL, RETURN = .75, .012, .004, .03
ODD, LOOK = 1 / 30, 1 / 900
DOWN = (1 / 4000, 1 / 2200, 1 / 1200, 1 / 650, 1 / 350)
NOTICE, STAY, WRONG = (2, 4), 3, .25
WEIGHT, ANSWER, LOSS = 4, 1, 3
DEEDS = {"ruin": "leave a town empty and in ruins", "head": "replace the head of a ruling house", "raise": "raise a porter to immortal strength",
         "peace": "stop every war between houses", "war": "turn every feud into war", "gift": "drop a precious treasure into the street",
         "year": "impose their law on a land for a year", "law": "impose their law on a land for good"}
NOTICED = 1 / 16
PAGE = book.ref("everywhere", "Since Heaven stopped answering")
PAGES = [book.ref("empire", "The Emperor and the Dragon Throne"), *(book.ref("everywhere", title) for title in
         ("The ages of the world", "The night the door closed", "Those who went up")), PAGE]
RUIN = "Only the foundations stand. Nobody lives here. There is no gate, no market and nothing for sale."

WRITER = """Write private history for a game set in Tianxia. Easy British English. A tired listener has to catch it the first time.
Use short sentences. Let a vain, funny, homesick or frightened person do something a neighbour could see. Show what power costs a street.
No riddles, lofty speeches, modern things or the word ancient. Give only the requested lines, without headings, lists or blank fields."""
LIFE = """These are the people of the Court above the world, drawn before you write, with lives already written where there are any.
{people}
Write only {name}, in four lines.
Life | In 45 to 75 words tell how they came up, why they want this so badly, what they do in their seat, the tie and what they refuse. Use the exact words {town} and {other}. Keep every rolled fact. Use only the places and houses given here.
Look | A dream or encounter of at most 40 words, anywhere, asking one clear favour of a stranger. Give away neither who asks nor why.
Visit | In one sentence why they would come down to do this deed: {deed}. Make it serve their want. This is private.
Street | In at most 25 words what the given shape does before witnesses in the street just as the deed begins. Leave the result to the game. Give no name, motive or hint of the Court.
Each line begins with its word and a |, as here."""
MATTER = """The Court, each with a numbered seat:
{people}
These pages and the answers this world drew are binding, including the difference between the shutting of the door and the silence:
{pages}
Build one affair out of this: {seed}
Write exactly nine lines, whatever the number of seats: Truth, Stage 1, Stage 2, Stage 3, Stage 4, Stage 5, End 1, End 2, End 3. Separate fields with |. Refer to a seat by its number alone in numeric fields.
Truth | In at most 85 words why Heaven stopped answering on the night the Emperor was last seen, his part, and what threatens everyone now.
Then the five stages of the affair, from the first move to the last before the end, each in this form:
Stage 1 | private next step in the struggle, reversible and years long | number of the seat acting | odd news title of three to six words | what anybody sees in the street, 25 words | physical trace that explains one piece, 35 words | small act a mortal anywhere could do within two hours, imperative | number of the ending it helps
The news is the visible cost of that person's efforts. Each can happen even while the struggle stalls. Name no place in it. Give away no cause, names or Court in news or titles. Each trace can be found in any town. Together they prove the truth. Make the act and whom it helps clear.
Then the three endings, each in this form:
End 1 | numbers of supporters separated by commas | what happens and why they want it | one sentence of lasting physical law in every land, as it affects ordinary people
Every seat backs precisely one ending because of their wants and every ending has a backer. The third ends unseen by anybody below. Write a single dash for its law. The other two laws are public, concrete and permanent, with no hint of the cause.
Each line begins with its word, Truth, Stage or End, and a |, as here."""


@lru_cache(maxsize=1)
def parts():
    return {key: re.findall(r"^- (.+)$", text, re.M) for key, text in houses.parts(book.REGIONS / "everywhere_heaven.md").items()}


def _roll():
    dice, seats, made = mortal.chance, [], parts()
    count = dice.randint(*SEATS)
    draws = {key.lower(): dice.sample(rows, count) for key, rows in made.items() if key != "Matter"}
    for i in range(count):
        person = {key: rows[i] for key, rows in draws.items()}
        key = dice.choice(mortal.LANDS)
        town = dice.choice(list(atlas.towns(key)))
        name = mortal.called(mortal.region(key), dice, dice.choice("fm"), [one["name"] for one in seats])["name"]
        other = dice.choice([n for n in range(count) if n != i])
        seats.append(person | {"name": name, "land": key, "town": town, "house": powers.towns(key)[town]["house"], "years": dice.randint(*YEARS),
                               "way": dice.choice(list(dao.aspects())), "level": min(dice.randint(25, 40), dice.randint(25, 40)),
                               "other": other, "deed": dice.choice(list(DEEDS)), "pull": 1})
    return {"seats": seats, "seed": dice.choice(made["Matter"])}


def _lines(seats):
    return "\n".join(f"{i}. {one['name']}, {one['trade']} in {one['town']}, {mortal.region(one['land'])['name']} (house: {one['house']}) {one['years']} years ago. "
                     f"{one['trouble']} {one['way']}, level {one['level']}. Seat: {one['seat']}. Wants to {one['want']}. "
                     f"Tie to {seats[one['other']]['name']}: {one['tie']}. Will never {one['refusal']}. {one['sign']} Comes as {one['shape']}. {one['law']} Would {DEEDS[one['deed']]}. "
                     + " ".join(one.get(part, "") for part in ("life", "look", "visit", "street")) for i, one in enumerate(seats, 1))


def _read(answer, form):
    """Line by line in the order of the form. Some writers leave out the word in front, or put a colon after it."""
    called = "|".join({word for word, _ in form})
    rows = [re.split(r"\s*\|\s*", re.sub(rf"^\W*(?:{called})[\s\d]*[|:.]\s*", "", line).strip()) for line in answer.splitlines() if line.strip()]
    if [len(row) for row in rows] == [fields for _, fields in form] and all(all(row) for row in rows):
        return rows


def _matter(answer, court):
    rows = _read(answer, [("Truth", 1)] + [("Stage", 7)] * 5 + [("End", 3)] * 3)
    if not rows:
        return False
    seats, stages, ends = court["seats"], rows[1:6], rows[6:]
    names = {str(i) for i in range(1, len(seats) + 1)}
    supporters = [[n.strip() for n in row[0].split(",")] for row in ends]
    if sorted(sum(supporters, [])) != sorted(names) or [law == "-" for _, _, law in ends] != [False, False, True]:
        return False
    if any(actor not in names or side not in ("1", "2", "3") for _, actor, _, _, _, _, side in stages) or len({row[2] for row in stages}) != 5:
        return False
    for side, group in enumerate(supporters):
        for n in group:
            seats[int(n) - 1]["side"] = side
    court.update(truth=rows[0][0], stages=stages, ends=ends, stage=0, weight=[0, 0, 0])
    return True


def write(world, ask):
    """One pen per table. Save between answers, never hold the world lock while the writer thinks."""
    if world.setting("next above") is not None:
        return
    if not (court := world.setting("court")):
        court = _roll()
        with world.saving():
            world.set("court", court)
    seats = court["seats"]
    for one in seats:
        if "life" in one:
            continue
        request = LIFE.format(people=_lines(seats), **(one | {"other": seats[one["other"]]["name"], "deed": DEEDS[one["deed"]]}))
        rows = _read(ask(WRITER, request), [(key, 1) for key in ("Life", "Look", "Visit", "Street")])
        if not rows or any(name not in rows[0][0] for name in (one["town"], seats[one["other"]]["name"])):
            return
        one.update(zip(("life", "look", "visit", "street"), (row[0] for row in rows)))
        with world.saving():
            world.set("court", court)
    truths = world.setting("truths")
    pages = "\n".join(book.pages()[ref] + " " + truths.get(ref, "") for ref in PAGES)
    if _matter(ask(WRITER, MATTER.format(people=_lines(seats), pages=pages, seed=court["seed"])), court):
        with world.saving():
            day = world.now // DAY
            court.update(since=day, season=day + days.SEASON)
            world.set("court", court)
            world.set("next above", court["season"])


def go_on(world, today):
    """Catch up once across all lands. Most days cost one small setting lookup."""
    due = world.setting("next above")
    if due is None or due > today:
        return
    court = world.setting("court")
    while due <= today:
        if "down" in court and court["down"]["day"] == due:
            visit = court["down"]
            if "who" in visit:
                guest = world.thing(visit["who"])
                if not guest["state"]:
                    world.change(guest["id"], state="gone", place=None)
                world.set("visit", None)
                del court["down"]
            else:
                _arrives(world, court, visit, due)
        if court["season"] == due:
            _season(world, court, due)
            court["season"] += days.SEASON
        due = min(court["season"], court["down"]["day"]) if "down" in court else court["season"]
    world.set("court", court)
    world.set("next above", due)


def _season(world, court, day):
    dice, seats = mortal.chance, court["seats"]
    live = [one for one in seats if not one.get("dead")]
    for one in live:
        if not one["pull"]:
            if dice.random() < RETURN:
                one["pull"] = 1
            continue
        other = seats[one["other"]]
        if len(live) < 2:
            break
        if other.get("dead") or dice.random() < TURN:
            other = dice.choice([each for each in live if each is not one])
            one.update(other=seats.index(other), tie=dice.choice(parts()["Tie"]))
        helps = one["side"] == other["side"] if dice.random() < ALLY else not one["tie"].startswith("hates")
        other["pull"] = min(4, other["pull"] + 1) if helps else max(int(dice.random() >= FALL), other["pull"] - 1)
    if "end" in court or not live:
        return
    stage = court["stage"]
    if dice.random() < ODD and (n := len(world.setting("odd", []))) < 5:
        actor = seats[int(court["stages"][n][1]) - 1]
        if actor["pull"]:
            _odd(world, court, day)
    if dice.random() < LOOK:
        _look(world, live)
    if "down" not in court and dice.random() < DOWN[stage]:
        _warn(world, court, dice.choice(live), day)
    if day - court["since"] < REST:
        return
    votes = [1 + max(0, weight + sum(one["pull"] for one in live if one["side"] == side)) for side, weight in enumerate(court["weight"])]
    move = dice.random()
    if stage and move < BACK * 3 * votes[2] / sum(votes):
        court.update(stage=stage - 1, since=day)
    elif move > 1 - FORWARD * (1 + seats[int(court["stages"][stage][1]) - 1]["pull"] / 5):
        if stage < 4:
            court.update(stage=stage + 1, since=day)
        elif "down" not in court:
            end = court["end"] = dice.choices(range(3), votes)[0]
            if end != 2:
                law = court["ends"][end][2]
                world.set("everywhere", law)
                for key in mortal.LANDS:
                    place = powers._place(world, key, mortal.region(key)["map"]["town"])
                    world.happened(law, place=place, region=key, reach="region", at=day * DAY)


def _odd(world, court, day):
    seen = world.setting("odd", [])
    _, _, title, sign, _, _, _ = court["stages"][len(seen)]
    key = mortal.chance.choice(mortal.LANDS)
    used = {row["town"] for row in seen} | set(world.setting("ruins", []))
    town = mortal.chance.choice([name for name in powers.towns(key) if name not in used])
    text = f"{town}: {sign}"
    event = world.happened(text, place=powers._place(world, key, town), region=key, reach="world", at=day * DAY)
    world.set("odd", [*seen, {"title": title, "about": text, "town": town, "land": key, "event": event}])


def noticed(scene):
    """Surviving a storm or a deep place may catch somebody's eye that very day."""
    if scene.world.setting("next above") is not None and mortal.chance.random() < NOTICED:
        court = scene.world.setting("court")
        if "end" not in court:
            _look(scene.world, [one for one in court["seats"] if one["pull"]], scene.actor)


def _look(world, live, survivor=None):
    for hero in [survivor] if survivor else world.things("kind='player' AND state=''"):
        data, key = hero["data"], f"look {hero['id']}"
        if world.setting(key):
            continue
        near = live if survivor else [one for one in live if one["land"] == data["region"] or one["way"] == data.get("leads", data.get("aspect"))]
        if near:
            one = mortal.chance.choice(near)
            world.set(key, {"name": one["name"], "ask": one["look"], "side": one["side"]})
            break


def _warn(world, court, one, day):
    dice, deed = mortal.chance, one["deed"]
    ruins = world.setting("ruins", [])
    towns = {key: [name for name, row in powers.towns(key).items() if name not in ruins and (deed not in ("ruin", "head") or not row["page"])] for key in mortal.LANDS}
    key = one["land"] if towns[one["land"]] else dice.choice([key for key in towns if towns[key]])
    town = dice.choice(towns[key])
    # A long rest can cross a whole season. Those still there must have time to leave.
    place = powers._place(world, key, town)
    if any(world.town(hero["place"]) == place for hero in world.things("kind='player' AND state='' AND region=?", key)):
        day = max(day, world.now // DAY)
    when = day + dice.randint(*NOTICE)
    text = f"{one['sign']} People are clearing out of {town}. Leave before day {when + 1} or take your chances there."
    court["down"] = {"seat": court["seats"].index(one), "land": key, "town": town, "day": when, "place": place}
    world.set("visit", {"land": key, "town": town, "warning": text, "day": day})
    world.happened(text, place=place, region=key, reach="region", at=day * DAY)


def _arrives(world, court, visit, day):
    one, key, town, place = court["seats"][visit["seat"]], visit["land"], visit["town"], visit["place"]
    result = _does(world, one, key, town, place, day)
    witnesses = [hero for hero in world.things("kind='player' AND state='' AND region=?", key) if world.town(hero["place"]) == place]
    here = witnesses[0]["place"] if witnesses else place
    who = world.add("person", one["name"], one["shape"], region=key, place=here, data={"level": one["level"], "dao": one["way"], "visitor": True})
    visit.update(who=who, day=day + STAY)
    news = f"On day {day + 1} at {town}, {one['shape']} came down. {result}"
    world.note(place, news)
    world.set("visit", {"land": key, "town": town, "day": day, "who": who, "seen": f"{one['street']} {news}", "law": one["law"]})
    world.set("reckoning", [*world.setting("reckoning", []), news])
    for land in mortal.LANDS:
        heard = news
        if land != key and mortal.chance.random() < WRONG:
            heard = "Travellers swear there were two of them. " + news
        world.set(f"since {land}", [day, heard])
        world.happened(heard, place=place, region=land, reach="region", at=day * DAY)


def _does(world, one, key, town, place, day):
    deed, land, at = one["deed"], mortal.region(key), day * DAY
    if deed == "ruin":
        world.set("ruins", [*world.setting("ruins", []), town])
        world.change(place, state="ruin", about=RUIN)
        for person in world.things("kind='person' AND state='' AND region=? AND place IS NOT NULL", key):
            if world.town(person["place"]) == place and "bound" not in person["data"]:
                world.change(person["id"], state="gone", place=None)
        for kind in ("mystery", "plot", "strife"):
            for case in powers.open_(world, key, kind):
                data = case["data"]
                if case["place"] == place or data.get("home") == town or town in data.get("towns", []):
                    world.change(case["id"], state="over")
        for pair in powers.ties(world, key):
            if town in pair.split(" | "):
                powers._turn(world, key, "ties", pair, "")
        return RUIN
    if deed == "head":
        return powers._follows(world, land, town, at, "when the old head disappeared").strip()
    if deed == "raise":
        person = days.stranger(world, land, "A porter who got in the way", 25, 32, place, dao=one["way"])
        return f"{person['name']} went to work a porter and came home at {mortal.rung(25)}."
    if deed == "gift":
        gift = treasures.draw(mortal.chance, 4, "wondrous", treasures.there(world))
        treasures.lay(world, gift, place, key)
        return f"{gift['name']} fell into the street. The race to get it has begun."
    if deed in ("year", "law"):
        laws = world.setting("laws", {})
        laws.setdefault(key, []).append([day + YEAR if deed == "year" else None, one["law"]])
        world.set("laws", laws)
        return ("For a year. " if deed == "year" else "From now on. ") + one["law"]
    for region in mortal.LANDS:
        if deed == "peace":
            for war in powers.open_(world, region, "strife"):
                world.change(war["id"], state="over")
                powers._turn(world, region, "ties", powers._pair(*war["data"]["towns"]), "")
        else:
            for pair, tie in powers.ties(world, region).items():
                if tie == "foe" and not set(pair.split(" | ")) & set(world.setting("ruins", [])):
                    powers._declares(world, mortal.region(region), *pair.split(" | "), at)
    return "All the wars between houses ended that day." if deed == "peace" else "Every pair of houses with a grudge went to war that day."


def killed(world):
    court = world.setting("court")
    visitor = court["seats"][court["down"]["seat"]]
    visitor.update(dead=True, pull=0)
    court["weight"][visitor["side"]] -= LOSS
    court.update(stage=max(0, court["stage"] - 1), since=world.now // DAY)
    world.set("court", court)
    world.set("visit", None)


def _near(scene, visit):
    if scene.land["key"] != visit["land"]:
        return False
    here = atlas.where(scene).get("title") or scene.land["map"]["town"]
    return here == visit["town"]


def page(scene):
    world, key = scene.world, scene.land["key"]
    facts = [law for until, law in world.setting("laws", {}).get(key, []) if not until or world.now // DAY < until]
    if law := world.setting("everywhere"):
        facts.append(law)
    if atlas.here(scene).get("title") in world.setting("ruins", []):
        facts.append(RUIN)
    if (date := world.setting(f"since {key}")) and world.now // DAY >= date[0] + YEAR:
        facts.append(f"People count {((world.now // DAY - date[0]) // YEAR)} years from this. {date[1]}")
    seen, n = world.setting("odd", []), len(scene.actor["data"].get("traces", []))
    if n < len(seen) and _near(scene, seen[n]):
        facts.append(seen[n]["about"])
    if (visit := world.setting("visit")) and visit["land"] == key:
        if "warning" in visit:
            facts.append(visit["warning"])
        elif _near(scene, visit):
            guest = world.thing(visit["who"])
            facts.append(f"{guest['name']}, {guest['about']}, is here at {mortal.rung(mind.level(guest))}. While here: {visit['law']} Anybody may speak, trade, plead, hide, offer service or fight.")
    return " ".join([*facts, "These things are facts. Nobody knows any more."]) if facts else ""


def passage(scene):
    """One passage only. The table keeps the mark with the passage, so a failed request loses nothing."""
    world, data = scene.world, scene.party["data"]
    if (visit := world.setting("visit")) and visit["land"] == scene.land["key"] and data.get("saw") != visit["day"]:
        if "warning" in visit or _near(scene, visit):
            data["saw"] = visit["day"]
            text = visit.get("warning") or visit["seen"]
            return f"(Give the whole passage to what they see now. {text} Nobody knows why. Leave time to act.)"
    if (look := world.setting(f"look {scene.actor['id']}")) and "heard" not in look:
        return f"(This passage is about this alone: {look['ask']} Nobody knows who is asking. Stop before the answer.)"
    return ""


def remember(scene, passage, words):
    world, key = scene.world, f"look {scene.actor['id']}"
    if (look := world.setting(key)) and "answer" not in look:
        if "heard" in look and words:
            court = world.setting("court")
            look["answer"] = words
            if re.search(r"\b(no|never|refuse|won't|will not)\b", words, re.I):
                court["weight"][look["side"]] -= ANSWER
            elif re.search(r"\b(yes|agree|promise|accept|will|help)\b", words, re.I):
                court["weight"][look["side"]] += ANSWER
            world.set("court", court)
            world.set(key, look)
        elif look["ask"] in passage:
            world.set(key, look | {"heard": True})


def view(scene):
    """The notebook holds only pieces this character has actually found."""
    data, world = scene.actor["data"], scene.world
    found = data.get("traces", [])
    if not found:
        return []
    seen = world.setting("odd")
    more = len(found) < len(seen) and (_near(scene, seen[len(found)]) or bool(world.one(
        "SELECT 1 FROM heard WHERE who=? AND event=?", scene.actor["id"], seen[len(found)]["event"])))
    row = seen[len(found) if more else len(found) - 1]
    out = {"title": row["title"], "about": row["about"], "town": f"{row['town']}, {mortal.region(row['land'])['name']}",
           "found": found, "more": more, "here": more and _near(scene, row)}
    if len(found) == 5:
        court = world.setting("court")
        out.update(truth=court["truth"], here=True)
        if "end" not in court:
            stage = court["stage"]
            step, _, _, _, _, act, side = court["stages"][stage]
            out["truth"] += f" {step} To help this outcome: {court['ends'][int(side) - 1][1]}"
            if stage not in data.get("helped above", []):
                out["sides"] = [act]
    return [out]


def meant(scene, words):
    seen = scene.world.setting("odd", [])
    n = len(scene.actor["data"].get("traces", []))
    if n < len(seen):
        row = seen[n]
        if _near(scene, row) and (mysteries.LOOKS.search(words) or roads.called(row["title"], words) or powers.KNOWS.search(words) and powers._words(words) & powers._words(row["about"])):
            return {f"Look into {row['title']}": ("trace", words, row["about"])}
    if n == 5:
        return {act: ("side", act, "") for act in view(scene)[0].get("sides", [])}
    return {}


def looks(scene, marks, title):
    world, hero = scene.world, scene.actor
    n = len(hero["data"].get("traces", []))
    seen = world.setting("odd", [])
    if n >= len(seen) or title.removeprefix("Look into ") != seen[n]["title"] or not _near(scene, seen[n]):
        return None, ""
    court, row = world.setting("court"), seen[n]
    clue = court["stages"][n][4]
    roll = mortal.staked(mortal.check(hero, "Investigation", mysteries.FIRST + mysteries.NEXT * n), "to follow the trace quickly")
    hours = 2 if roll["passed"] else 5
    scene.on_time(marks, f"{hours} hours")
    for each in scene.living:
        if len(each["data"].get("traces", [])) == n:
            each["data"].setdefault("traces", []).append({"place": row["town"], "text": clue})
    marks.append({"type": "got", "text": f"Found out: {row['title']}"})
    whole = powers.WHOLE.format(name=hero["name"], truth=view(scene)[0]["truth"]) if n == 4 else ""
    return roll, powers.FINDS.format(name=hero["name"], town=row["town"], title=row["title"], about=row["about"], hours=f"{hours} hours",
                                     when=clock_label(world.now), place=row["town"], clue=clue, more="", whole=whole)


def sides(scene, marks, title):
    if not any(title in row.get("sides", []) for row in view(scene)):
        return ""
    court = scene.world.setting("court")
    stage = court["stage"]
    side = int(court["stages"][stage][-1]) - 1
    court["weight"][side] += WEIGHT
    scene.world.set("court", court)
    scene.actor["data"].setdefault("helped above", []).append(stage)
    scene.on_time(marks, "2 hours")
    return f"({scene.actor['name']} took two hours to do this: {title} Show how it was done. Nobody here can see the result.)"
