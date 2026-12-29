"""What passes between people who know each other in different towns."""
from collections import Counter
from functools import cache
from pathlib import Path
from random import Random
import re

from . import atlas, cargo, dao, families, great, lessons, mortal, powers, purse, sagas, scars, treasures
from .world import DAY, GONE, plain

SHELF = Path(__file__).with_name("webs")
JUDGE = """Does the player follow up a sight or seek out this person? Answer MEET and the number.
Only for help expressly requested and within what they do, answer HELP, number, service word and optionally | subject | destination.
Use exact names. For carry give the item name or Letter: followed by its text, then | recipient or town.
For buy name the good they actually supply, for sell the item, for find the name, for mend the hurt, for papers the alias.
For anything else answer NO. Never read a request into a passing mention."""
DEED = """Which numbered condition did this character actually fulfil in this passage? Judge deeds, never intentions,
plans, a mere mention, hearsay or the actions of another. Answer YES and its number, or NO."""
TELLS = r"betray|sell|sold|tell|told|report|denounce|inform|reveal|give .*(up|away)|names?\b"  # without one of these words nobody is sold out
NOTE = """Write just this one sight in my own words, in the first person, in one short sentence. No title, interpretation or speculation."""


def _fields(rows):
    return dict(line.split(": ", 1) for line in rows if line)


@cache
def every():
    out = {}
    for file in sorted(SHELF.glob("*.md")):
        head, *parts = re.split("^## ", file.read_text(), flags=re.M)
        title, *lines = head.strip().splitlines()
        web = out[file.stem] = _fields(lines)
        web.update(title=title[2:], people={}, Does=dict(re.findall(r"^Does: (\w+) \| (.+)$", head, re.M)),
                   Rule=re.findall(r"^Rule: (.+)$", head, re.M))
        for part in parts:
            heading, *lines = part.strip().splitlines()
            if heading in ("Marks", "Stirs", "Ends"):
                web[heading] = [line[2:].split(" | ") for line in lines if line]
                continue
            name, role, where, power = heading.split(" | ")
            level, path = power.split()
            web["people"][name] = _fields(lines) | dict(name=name, role=role, where=where, level=int(level), path=path,
                                                       Seen=re.findall(r"^Seen: (.+)$", part, re.M))
    return out


@cache
def homes(where):
    return [(key, p) for key, web in every().items() for p in web["people"].values() if p["where"] == where]


def resident(scene, name):
    for key, web in every().items():
        if name in web["people"]:
            return scene.world.thing(meet(scene, key, web["people"][name]))


def here(scene):
    world, land = scene.world, scene.land["key"]
    torn = world.setting("torn", [])
    for key, p in homes(f"{land}, {families.town(scene)}"):
        if key not in torn and not world.one("SELECT 1 FROM thing WHERE kind='person' AND name=? AND state IN ('dead','gone')", p["name"]):
            yield key, p


def meet(scene, key, p):
    world, name = scene.world, p["name"]
    found = world.one("SELECT id FROM thing WHERE kind='person' AND name=?", name)
    if found:
        return found["id"]
    data = dict(web=key, level=p["level"], age=int(p["role"].rsplit(", ", 1)[1]))
    if p["level"]:
        data.update(path=next(path for path in dao.PATHS if path.lower().startswith(p["path"])),
                    dao=Random(f"{world.seed} {name}").choice(list(dao.aspects())))
    return world.add("person", name, p["role"] + ". " + p["Cover"], data=data,
                     place=sagas._place(world, p["where"]), region=p["where"].split(", ")[0])


def lost(world, person):
    if not (key := person["data"].get("web")) or key in world.setting("torn", []):
        return
    web = every()[key]
    if 2 * world.one("SELECT count(*) AS n FROM thing WHERE state='dead' AND json_extract(data,'$.web')=?", key)["n"] >= len(web["people"]):
        world.set("torn", [*world.setting("torn", []), key])
        for where in {p["where"] for p in web["people"].values()}:
            town = sagas._place(world, where)
            world.happened(web["Broken"], place=town, region=where.split(", ")[0], reach="town")
            world.note(town, web["Broken"])


def kept(one):
    return one["data"].get("webs", {})


def glimpse(scene, road, room):
    world, party, dice = scene.world, scene.party["data"], mortal.chance
    if not room or scene.leads or great.busy(scene) or {"fight", "threat", "market", "prey"} & party.keys():
        return ""
    if any(world.now - kept(one).get("at", -purse.WEEK) < purse.WEEK for one in scene.living):
        return ""
    land, town = scene.land["key"], families.town(scene)
    rare = every().get("conspiracy")
    choices = []
    if rare and not world.setting("ending") and "conspiracy" not in world.setting("torn", []) and not dice.randrange(12):
        fits = {f"{land}, road"} if road or not town else {f"{land}, {town}", f"{land}, any town"}
        seen = {m["index"] for one in scene.living for m in kept(one).get("memories", [])}
        choices = [("", i, row[2]) for i, row in enumerate(rare["Marks"]) if row[0] in fits and i not in seen]
    if not choices and town and not road and not dice.randrange(5):
        choices = [(p["name"], i, text) for key, p in here(scene)
                   for i, text in enumerate(p["Seen"]) if all(i not in kept(one).get("seen", {}).get(p["name"], []) for one in scene.living)]
    if not choices:
        return ""
    name, index, text = dice.choice(choices)
    for one in scene.living:
        state = one["data"].setdefault("webs", {})
        state["at"] = world.now
        if name:
            state.setdefault("seen", {}).setdefault(name, []).append(index)
        else:
            state.setdefault("memories", []).append(dict(index=index, day=world.now // DAY + 1, place=scene.place["name"], text=text))
    if not name:
        party["remember"] = text
    return "Put this in passing as one detail among others. Give no hint that it means anything. Never offer it as a choice. " + text


def understood(state):
    rows = [every()["conspiracy"]["Marks"][m["index"]] for m in state.get("memories", [])]
    if len(rows) < 3:
        return []
    if len(rows) >= 5:
        return rows
    people = every()["conspiracy"]["people"]
    by = [{name for name in people if name in row[1] or name.split()[0] in re.split(r", | and | / | & ", row[1])} for row in rows]
    counts = Counter(name for names in by for name in names)
    return [row for row, names in zip(rows, by) if any(counts[name] >= 3 for name in names)]


def page(scene):
    state, world = kept(scene.actor), scene.world
    lines = [state.get("next", "")]
    for key in world.setting("torn", []):
        if any(k == key for k, _ in homes(f"{scene.land['key']}, {families.town(scene)}")):
            lines.append(every()[key]["Broken"])
    if alias := state.get("papers"):
        lines.append(f"At gates and offices the name {alias} holds until a close inspection.")
    for key, p in here(scene):
        if key in state.get("trust", []):
            web = every()[key]
            lines.append(f"{p['name']} knows the sign. {p['Cover']} {p['Says']} Secret: {web['Flows']} {' '.join(web['Does'].values())} Never offer help unasked.")
    if end := world.setting("ending"):
        lines.append("Secret: Show only the consequences visible here. " + end)
    elif "conspiracy" not in world.setting("torn", []) and (rows := understood(state)):
        web = every()["conspiracy"]
        truth = web["True " + Random(f"{world.seed} webs").choice("ABC")]
        lines.extend(["Secret: Never identify anyone or volunteer a connection. Let the player reason it out.", truth, *web["Rule"],
                      *(f"{seen} — {means}" for _, _, seen, means in rows)])
    return "\n".join(filter(None, lines))


def _near(words, about, much):
    """Whether what was said or told comes near something at all. The storyteller is asked only then."""
    return len(lessons._nouns(words) & lessons._nouns(" ".join(about))) >= much


def meant(scene, words, ask):
    state = kept(scene.actor)
    if not state.get("seen") and not state.get("trust"):
        return
    choices, lines = [], []
    for key, p in here(scene):
        name, web = p["name"], every()[key]
        seen = [p["Seen"][i] for i in state.get("seen", {}).get(name, [])]
        trusted = key in state.get("trust", [])
        if key in state.get("sold", []) or not trusted and not seen:
            continue
        fresh = not trusted and (name in state.get("met", []) or scene.world.now - state["at"] < DAY)
        if not fresh and not _near(words, [*seen, *(web["Does"].values() if trusted else ())], 1) and not re.search("|".join([*name.split(), *(web["Does"] if trusted else ())]), words, re.I):
            continue
        lines.append(f"{len(choices)}. {name}: {' '.join(seen)} " + (str(web["Does"]) if trusted else ""))
        choices.append((key, p))
    if not choices:
        return
    items = ", ".join(i["name"] for i in scene.items(scene.actor["id"]))
    numbers = " | ".join(f'"{i}"' for i in range(len(choices)))
    helps = [f'"HELP {i} {word}"' for i, (key, _) in enumerate(choices) if key in state.get("trust", []) for word in every()[key]["Does"]]
    shape = f'root ::= "NO" | "MEET " ({numbers})'
    if helps:
        shape += ' | (' + ' | '.join(helps) + r') (" | " [^\n]+)?'
    reply = ask(JUDGE, "\n".join([*lines, f"Carrying: {items}", f"Last: {scene.last}", f"Player: {words}", "Answer:"]), shape)
    if (said := re.match(r"(?:MEET|HELP) (\d+) ?(\w*)", reply)) and int(said[1]) < len(choices):  # not every storyteller keeps to the shape, and only a friend gets help
        key, p = choices[int(said[1])]
        service = said[2] if key in state.get("trust", []) and said[2] in every()[key]["Does"] else ""
        return "contact", (key, p, words, service, reply.split(" | ")[1:])


def contact(scene, marks, choice):
    (key, p, words, service, args), state, world = choice, scene.actor["data"].setdefault("webs", {}), scene.world
    name, web = p["name"], every()[key]
    person = meet(scene, key, p)
    world.learns(scene.ids, person)
    met = state.setdefault("met", [])
    if name not in met:
        met.append(name)
        if not service:
            return None, f"Introduce {name}. {p['Cover']} {p['Says']}"
    if service:
        result = favour(scene, marks, key, service, *args[:2])
        if not result:
            return None, f"{name} cannot do that for them."
        if name not in state.setdefault("owed", []):
            state["owed"].append(name)
            scene.on_promise(marks, scene.actor["name"], f"For {name}: {p['Wants']}")
            result += " In return: " + p["Wants"]
        return None, f"{name}: {web['Does'][service]} {result}"
    link = any(other != name and other in p["Knot"] and plain(other) in plain(words) for other in web["people"])
    if state.get("careful", {}).get(name, 0) > world.now:
        return None, f"{name} keeps their distance."
    if key != "conspiracy" and name not in state.setdefault("close", []) and (link or len(state.get("seen", {}).get(name, [])) >= 2):
        roll = mortal.staked(scene.check("Insight", 13), "to win their confidence")
        if not roll["passed"]:
            state.setdefault("careful", {})[name] = world.now + purse.SEASON
            return roll, f"{name} grows careful."
        state["close"].append(name)
        return roll, f"{name} lets them in on this: {p['Knot']} Secret: {web['True']} {web['Way in']}"
    return None, f"{name}: {p['Cover']} {p['Says']}"


def judge(scene, ask):
    state, world = kept(scene.actor), scene.world
    if sight := scene.party["data"].pop("remember", ""):
        note = ask(NOTE, sight, r'root ::= [^\n]+')
        for one in scene.living:
            if mine := kept(one).get("memories"):  # not whoever has joined them since
                mine[-1]["text"] = note
    if not state:
        return
    cases, said = [], scene.before()[1]
    told = f"{said} {scene.last}"
    for key in state.get("trust", []) if re.search(TELLS, said, re.I) else ():
        cases.append(("sold", key, f"Betrayed or sold out {every()[key]['title']}: {every()[key]['True']}"))
    closed = {"conspiracy", *state.get("sold", []), *state.get("trust", []), *world.setting("torn", [])}
    for key, web in every().items():
        if key in closed:
            continue
        for name in state.get("met", []):
            if name in web["people"] and _near(told, [web["Way in"]], 3) and state.get("careful", {}).get(name, 0) <= world.now and not world.one("SELECT 1 FROM thing WHERE name=? AND state IN ('dead','gone')", name):
                cases.append(("trust", (key, name), web["Way in"]))
                break
    if "papers" in state and re.search("paper|seal|regist|inspect|permit", told, re.I):
        cases.append(("papers", "", "Somebody closely investigated the papers of " + state["papers"]))
    if state.get("memories") and not world.setting("ending") and "conspiracy" not in world.setting("torn", []):
        web = every()["conspiracy"]
        step = state.get("step", 0)
        if step < len(web["Stirs"]) and state.get("season") != world.now // purse.SEASON and _near(said, [m["text"] for m in state["memories"]], 1):
            cases.append(("stir", step, "Asked aloud before dangerous listeners about what lies behind " +
                          " / ".join(m["text"] for m in state["memories"])))
        if understood(state):
            cases.extend(("end", consequence, condition) for _, condition, consequence in web["Ends"] if _near(told, [condition], 4))
    if not cases:
        return
    numbers = " | ".join(f'"YES {i}"' for i in range(len(cases)))
    question = "\n".join(f"{i}. {case}" for i, (_, _, case) in enumerate(cases))
    reply = ask(DEED, f"{question}\nPlayer: {said}\nPassage: {scene.last}\nAnswer:", f'root ::= {numbers} | "NO"')
    if (said := re.match(r"YES (\d+)", reply)) and int(said[1]) < len(cases):
        return cases[int(said[1])][:2]


def settle(scene, verdict):
    if not verdict:
        return
    (kind, value), state, world = verdict, kept(scene.actor), scene.world
    if kind == "trust":
        key, name = value
        state.setdefault("trust", []).append(key)
        state["next"] = f"{name} gives them the sign, by word sent if away: {every()[key]['Sign']}"
    elif kind == "sold":
        state["trust"].remove(value)
        state.setdefault("sold", []).append(value)
        state["next"] = every()[value]["Betrayal"]
    elif kind == "papers":
        del state["papers"]
    elif kind == "stir":
        state.update(step=value + 1, season=world.now // purse.SEASON, next=every()["conspiracy"]["Stirs"][value][1])
    else:
        world.set("ending", value)


def favour(scene, marks, key, word, subject="", destination=""):
    world, one, land = scene.world, scene.actor, scene.land["key"]
    state, web = kept(one), every()[key]
    if word == "hide":
        from . import gm
        span = gm.minutes(web["Does"]["hide"], world.now)
        days = span // DAY or 7
        state["hidden"] = world.now + days * DAY
        return f"Out of reach for {days} days."
    if word == "papers" and subject:
        state["papers"] = subject
        return f"The papers bear the name {subject}."
    if word == "pass":
        state["pass"] = True
        return "One passage through a closed gate or border."
    if word == "lend":
        scene.on_coin(marks, one["name"], "+100 CC", "borrowed")
        scene.on_promise(marks, one["name"], f"Repay {web['title']} 100 CC.")
        return "100 copper lent without a pledge."
    if word == "mend" and one["data"].get("marks"):
        hurt = max(one["data"]["marks"], key=lambda m: (m["name"] == subject, m["weight"]))
        hurt.update(weight=1, permanent=False)
        marks.extend(scars.eases(one, hurt))
        return marks[-1]["text"]
    if word == "know":
        heard = state.setdefault("heard", [])
        for p in web["people"].values():
            if p["name"] not in heard:
                heard.append(p["name"])
                world.note(one["id"], p["Knows"])
                return p["Knows"]
    if word == "buy" and subject:
        if world.one("SELECT 1 FROM thing i JOIN thing d ON d.id=i.holder WHERE i.name=? AND i.state='' AND d.region=? AND json_extract(d.data,'$.wares')", subject, land):
            return
        item = treasures.made(dict(kind="lot", name=subject, text=web["Does"]["buy"], value_gt=1, core=False))
        price = purse.asking(scene, item)
        if purse.charge(scene, marks, price, "CC", subject):
            world.learns(scene.ids, treasures.lay(world, item, one["id"], land))
            return f"{subject} for {mortal.coins(price)}."
    if word == "sell" and subject:
        from . import slips
        item = scene._item(subject)
        if item and item["holder"] == one["id"]:
            data = item["data"]
            if "stolen" in data or "run" in data:
                return cargo.sell(scene, marks, item, False, web["title"])[1]
            if "taken" in data or slips.banned(item, land):
                price = max(1, purse.asking(scene, item) * 4 // 5)
                scene.on_coin(marks, one["name"], f"+{price} CC", item["name"])
                world.change(item["id"], state="gone")
                return f"Sold for {mortal.coins(price)}."
    if word == "find" and subject:
        found = resident(scene, subject) or world.named(subject, "person") or world.named(subject, "item")
        if found and found["state"] not in GONE and (at := found["holder"] or found["place"]):
            holder = world.thing(at)
            where = holder["name"] + (f", {world.thing(holder['place'])['name']}" if holder["place"] else "")
            world.learns([one["id"]], found["id"])
            return f"{found['name']}: {where}."
    if word == "carry" and destination:
        return send(scene, subject, destination)


def send(scene, subject, destination):
    world, land = scene.world, scene.land["key"]
    there = next((l for l in mortal.LANDS if destination in atlas.towns(l)), None)
    who = None
    if not there:
        who = resident(scene, destination) or world.named(destination, "person")
        if not who or not who["place"] or who["state"] in GONE:
            return
        there = who["region"]
        destination = world.thing(world.town(who["place"]))["name"]
        if destination not in atlas.towns(there):
            return
    if there == land and destination == families.town(scene):
        return
    town = atlas.towns(there)[destination]
    if there == land:
        days = atlas.passage(atlas.away(scene, town), "", region=land)[0]
    else:
        days = atlas.days(atlas.way(land, atlas.spot(scene)) + atlas.over(land, there) + atlas.way(there, atlas.position(world, town)),
                          atlas.TRAIN if "desert" in (land, there) else atlas.RIDE)
    to = who["id"] if who else powers._place(world, there, destination)
    if subject.startswith("Letter:"):
        parcel = world.add("item", "Letter", subject[7:].strip(), region=land)
    elif (item := scene._item(subject)) and item["holder"] == scene.actor["id"]:
        parcel = item["id"]
    else:
        return
    world.change(parcel, state="on the road", holder=None)
    world.set("post", [*world.setting("post", []), [world.now + days * DAY, parcel, to, there]])
    return f"Sent to {destination}. {days} days on the road."


def deliver(world, now):
    if (post := world.setting("post")) and any(row[0] <= now for row in post):
        for due, item, to, there in post:
            if due <= now:
                world.change(item, "Delivered", state="", holder=to, region=there)
        world.set("post", [row for row in post if row[0] > now])
