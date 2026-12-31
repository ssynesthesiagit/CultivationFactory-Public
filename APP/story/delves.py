"""Great caves. The seed draws the passages and the rounds. Only deeds go into the world."""
from functools import lru_cache
from random import Random
import re

from . import atlas, bands, beasts, danger, hidden, insight, mortal, roads, standing, treasures, uncharted
from .uncharted import generate

BACK, OUT, LOOK, ON = "Back the way you came", "All the way out", "Search the chamber", "Try to get through"
OIL, SIDE = "Buy lamp oil", "Follow the thin draught"
WAYS = "They stay in this chamber as long as the passage lasts. The ways on from it, as one sees them, and there are no others: {ways}"
HOW = """Somebody tries to get past what bars the way in a cave. Which one skill does their way of doing it call for most? For directing qi itself say Cultivation.
After it write FITS if it is one of the ways that work or another good use of what is there, and PLAIN if they just push on."""
END = """Read the deed at the heart of a cave. Which of the letters says what they have done?
A question, a wish or a step that leaves it open is NONE. Give the letter alone, or NONE."""


@lru_cache(None)
def every(land):
    path = mortal.REGIONS / f"{land}_delves.md"
    caves = {}
    for text in re.split(r"^## ", path.read_text() if path.exists() else "", flags=re.M)[1:]:
        head, *floors, heart, work = re.split(r"^### ", text, flags=re.M)
        title, line, *_ = head.splitlines()
        town, house, start, step = line.split(" | ")
        fields = lambda part: dict(re.findall(r"^([\w ]+): (.+)$", part, re.M))
        rows = lambda part, key: [s.split(" | ") for s in re.findall("^" + key + " (.+)$", part, re.M)]
        cave = caves[title] = dict(fields(head), title=title, town=town, house=house, floors=[], folk=rows(head, "Folk:"),
                                    heart=fields(heart), ends=rows(heart, "End:"), jobs=rows(work, "-"))
        for i, floor in enumerate(floors):
            top, *rooms = re.split(r"^#### ", floor, flags=re.M)
            cave["floors"].append(dict(fields(top), name=top.splitlines()[0].partition(": ")[2], level=int(start) + i * int(step),
                                       rooms={r.splitlines()[0]: fields(r) for r in rooms}, ways=rows(top, "-"), lives=rows(top, "Lives:")))
    return caves


@lru_cache(128)
def net(seed, land, title):
    cave, dice = every(land)[title], Random(f"{seed} {title}")
    rooms, rounds, seen, down = {}, {}, set(), None
    for n, floor in enumerate(cave["floors"], 1):
        names, ways = list(floor["rooms"]), floor["ways"]
        dice.shuffle(names)
        jobs = [j[3] for j in cave["jobs"] if j[2] == f"floor {n}"]
        must = {j[6:] for j in jobs if j.startswith("reach ")}
        goods = {}
        for item in (j[6:] for j in jobs if j.startswith("bring ")):
            score = lambda name: len(set(item.lower().split()) & set(re.findall(r"\w+", " ".join(floor["rooms"][name].values()).lower())))
            target = max(names, key=score)
            goods.setdefault(target, []).append(item)
            must.add(target)
        for name in names:
            piece = floor["rooms"][name]["Look"].partition(":")[0]
            if piece.startswith("Past ") and piece not in seen:
                must.add(name)
                seen.add(piece)
        names.sort(key=lambda name: name not in must)
        names = names[:max(len(must), dice.randint(7, 9))]
        dice.shuffle(names)
        for name in names:
            rooms[name] = dict(floor["rooms"][name], floor=n, ways={}, goods=goods.get(name, []))
        def join(a, b, kind=""):
            used = {w[0] for x in (a, b) for w in rooms[x]["ways"].values()}
            hint, walk = dice.choice([w for w in ways if w[0] not in used] or ways)
            edge = hint, walk, 10 * dice.randint(1, 6), kind
            rooms[a]["ways"][b] = edge
            if kind != "drop":
                rooms[b]["ways"][a] = edge
        if down:
            join(down, names[0], "stairs")
        # A fork off a long gallery. The last room is a dead end, away from the stairs.
        for a, b in zip(names, names[1:-1]):
            join(a, b)
        fork = dice.randrange(1, len(names) - 2)
        join(names[fork], names[-1])
        down = names[-2]
        pairs = [(a, b) for i, a in enumerate(names[:-1]) for b in names[i+2:-1] if (a, b) != (names[0], down)]
        for (a, b), kind in zip(dice.sample(pairs, 3), ("secret", "drop", "")):
            join(a, b, kind)
        route = names[:-1] + names[-3:0:-1]
        route[fork:fork] = [names[fork], names[-1]]
        def patrol(key, about, trace, level, animal=""):
            start = dice.randrange(len(route))
            rounds[key] = dict(about=about, trace=trace, level=level, animal=animal, floor=n, route=route[start:] + route[:start])
        for animal, count, about, trace in floor["lives"]:
            for i in range(int(count)):
                patrol(f"{n}/{animal}/{i}", about, trace, floor["level"], animal)
        for who, looks, aim, at, level in cave["folk"]:
            if at == f"floor {n}":
                patrol(who, looks + " " + aim, "Footsteps and the rub of cloth.", int(level))
        for goal in jobs:
            if goal.startswith("find ") and goal[5:] not in rounds:
                patrol(goal[5:], "Lost here, looking for a way out.", "A voice calls for help.", floor["level"])
        for who, words, at, goal, *_ in cave["jobs"]:
            if at == f"floor {n}":
                patrol("Hands hired by " + who, "Another crew after the same work. " + words, "Fresh boot prints.", floor["level"])
    rooms[dice.choice(list(rooms))]["side"] = True
    heart = cave["heart"]["The Heart"]
    rooms[heart] = dict(cave["heart"], floor=n, ways={}, goods=[])
    join(down, heart, "heart")
    return rooms, rounds


def here(scene):
    return scene.place["data"].get("delve")


def lamps(scene):
    return [item for hero in scene.living for item in scene.items(hero["id"]) if item["data"].get("oil")]


def nearby(scene):
    caves = every(scene.land["key"])
    if here(scene) or scene.stays or scene.leads or not standing.of(scene):
        return []
    near = atlas.near(scene, atlas.spot(scene)) | atlas.near(scene)
    sites = [c for c in caves.values() if c["town"] in near or c["house"] == scene.land["sect"] and standing.home(scene)]
    generated = uncharted.sites(scene)
    return sites + (generated or ([uncharted.NEW] if scene.city else []))


class Crawl:
    def __init__(self, scene, title):
        self.scene, self.world, self.land = scene, scene.world, scene.land["key"]
        self.key, self.name = "delve " + title, scene.place["name"]
        if title in every(self.land):
            self.cave = every(self.land)[title]
            self.rooms, self.rounds = net(self.world.seed, self.land, title)
        elif title == uncharted.NEW["title"]:
            self.cave, self.rooms, self.rounds = uncharted.NEW, {}, {}
        else:
            self.cave = uncharted.entrance(title, self.world.setting("dungeons")[title])
            self.rooms, self.rounds = uncharted.net(self.cave["plan"])
        self.state = self.world.setting(self.key, dict(places={}, opened=[], searched=[], people={}, dead={}, moved={}, jobs={}, trails=[]))
        self.room = self.rooms.get(self.name, {})
        self.floor = self.cave["floors"][self.room.get("floor", 1) - 1]

    def position(self, key, hour):
        if key in self.state["moved"]:
            return self.state["moved"][key]
        if key.startswith("Hands hired by "):
            job = self.state["jobs"].get(key.removeprefix("Hands hired by "))
            if not job or job.get("done") or not job["start"] <= hour < job["due"] // 60:
                return None
        route = self.rounds[key]["route"]
        if "end" in self.state:
            hour = -hour - 1 - self.state["end"]
        return route[hour % len(route)]

    def hunted(self, name):
        """Whether a beast that eats people comes by there within this hour."""
        return any(one["animal"] and beasts.kind(one["animal"])["eats"] == "m" and key not in self.state["dead"] and self.position(key, self.world.now // 60) == name
                   for key, one in self.rounds.items())

    def walked(self, *who):
        """The chambers that these people, or those who are here, have seen themselves."""
        met = {row["thing"] for row in self.world.rows("SELECT thing FROM knows WHERE who IN (SELECT value FROM json_each(?))", str(list(who) or self.scene.ids))}
        return [name for name, place in self.state["places"].items() if place in met]

    def paths(self, name):
        if "plan" in self.cave:
            from dungeons import events
            room = self.rooms[name]
            seen = [self.rooms[k]["source"]["id"] for k in self.state["places"]]
            doors = events.doors(room["source"], self.state.get("revealed", ()), {"seen": seen})
            return {to: way for to, way in room["ways"].items() if way[0] in doors}
        known = self.state["searched"] + self.state.get("revealed", [])
        return {to: way for to, way in self.rooms[name]["ways"].items()
                if way[3] != "secret" or name in known or to in known}

    def meet(self, since):
        scene, world, state = self.scene, self.world, self.state
        now, place = world.now // 60, scene.place["id"]
        company = []
        for key, one in self.rounds.items():
            if key in state["dead"] or one["floor"] != self.room["floor"]:
                continue
            who = state["people"].get(key)
            if who and world.thing(who)["data"].get("lies", 0) > world.now:  # beaten, it stays where it fell
                continue
            present = who and world.thing(who)["place"] == place
            if not any(self.position(key, h) == self.name for h in range(max(since, now - len(one["route"])), now + 1)):
                if present and who != scene.party["data"].get("threat", {}).get("who"):
                    world.change(who, place=None)
                continue
            if present and "foe" not in one:
                continue
            animal = one["animal"]
            if not who:
                data, name, about, gear = dict(level=one["level"], patrol=key), key, one["about"], []
                if "foe" in one:
                    name = one["foe"]["name"]
                    gear = uncharted.outfit(world, one["foe"], data)
                elif animal:
                    dice = Random(f"{world.seed} {key}")
                    data.update(beast=dict(animal=animal, cl=min(20, one["level"]), seed=dice.randrange(10**6)), eats=beasts.kind(animal)["eats"])
                    trait, detail = dice.choice(beasts._lines("Odd")).split(" | ")  # to tell it from the others of its kind
                    name, about = beasts._called(world, data["beast"], self.name, trait), f"{about} What marks this one: {detail}."
                who = state["people"][key] = world.add("person", name, about, region=self.land, data=data)
                for item in gear:
                    treasures.lay(world, item, who, self.land)
            if not present:
                world.change(who, place=place)
            if "foe" in one:
                if not present or scene.began["id"] != place:
                    company.append(who)
            elif animal and beasts.kind(animal)["eats"] == "m" and not {"fight", "threat"} & scene.party["data"].keys():
                scene.party["data"]["threat"] = danger.comes(scene, dict(who=who, now=True, wants=one["about"]))

        if company and not {"fight", "threat"} & scene.party["data"].keys():
            scene.party["data"]["threat"] = {"who": company[0], "with": company[1:], "now": True, "wants": world.thing(company[0])["about"]}

    def ground(self):
        place = self.scene.place
        if "ground" in self.room:
            plan = self.room["ground"]
            doors = [way[0] for way in self.paths(self.name).values()]
            ground = plan | {"chamber": plan["chamber"] | {"doors": doors}} if "chamber" in plan else plan
            if place["data"].get("ground") != ground:
                place["data"]["ground"] = ground
                self.world.change(place["id"], data=place["data"])

    def arrive(self, marks, name):
        scene, places = self.scene, self.state["places"]
        if name not in places:
            places[name] = self.world.add("place", name, self.rooms[name]["See"], region=self.land,
                data=dict(delve=self.cave["title"], at=atlas.spot(scene), by=self.cave["town"]))
        scene.place = self.world.thing(places[name])
        scene.learns(places[name])
        marks.append(dict(type="go", text=name))

    def page(self):
        s, r = self.state, self.room
        lines = ["Known to you alone, show it only at work. " + self.cave["Law"], self.floor["Feel"], self.floor["Breath"].split(" | ")[1]]
        if not lamps(self.scene):
            lines.insert(0, "Pitch dark. Tell only sound, touch and smell.")
        if "end" in s:
            lines.insert(0, self.cave["ends"][s["end"]][1])
        lines.extend(f"Secret: {why}" for who, _, at, _, _, why in self.cave["jobs"] if at == f"floor {r['floor']}" and who in s["jobs"] and not s["jobs"][who].get("closed"))
        if "Wants" in r and "end" not in s:
            lines += [self.cave["Heart"], r["Wants"]]
        elif "Stop" in r:
            lines += ["The way is clear." if self.name in s["opened"] else r["Stop"]]
            piece = r["Look"].partition(":")[0]
            if self.name in s["searched"] and piece in self.cave:
                lines.append("Known to you alone. " + self.cave[piece])
        paths = self.paths(self.name)
        if "ground" in r:
            lines.extend(uncharted.facts(self, paths))
        lines.append(WAYS.format(ways=" ".join(way[0] for way in paths.values())))
        lines += list(dict.fromkeys(one["trace"] for key, one in self.rounds.items() if key not in s["dead"] and self.position(key, self.world.now // 60) in paths))
        return " ".join(" ".join(lines).split()[:240])

    def offers(self):
        jobs, count = self.state["jobs"], 0
        for who, words, at, goal, pay, why in self.cave["jobs"]:
            job = jobs.get(who, {})
            if job.get("closed") or job and not job.get("done") and self.world.now >= job["due"]:
                continue
            if job and job["hero"] in self.scene.ids:
                yield ("Report to " if job.get("done") else "Ask about ") + who, words
            elif not job and count < 2:
                yield "Help " + who, words
                count += 1

    def progress(self):
        s, now = self.state, self.world.now
        for who, _, at, goal, _, _ in self.cave["jobs"]:
            job = s["jobs"].get(who)
            if not job or job.get("done") or job["hero"] not in self.scene.ids or now >= job["due"]:
                continue
            n, (verb, _, what) = int(at[-1]), goal.partition(" ")
            if self.room.get("floor") != n:
                job.pop("guard", None)
                continue
            if verb == "guard":
                job.setdefault("guard", now)
            if (verb == "reach" and self.name == what
                or verb == "chart" and all(x in self.walked(job["hero"]) for x, r in self.rooms.items() if r["floor"] == n and "Stop" in r)
                or verb == "guard" and now - job["guard"] >= int(what) * 60
                or verb == "find" and any(p["name"] == what for p in self.scene.people())
                or verb == "clear" and all(k in s["dead"] or k in s["moved"] for k, p in self.rounds.items() if p["floor"] == n and p["animal"] == what)
                or verb == "bring" and any(item["name"] == what for item in self.scene.items(job["hero"]))):
                job["done"] = True

    def mission(self, marks, choice):
        s, scene = self.state, self.scene
        who, words, at, goal, pay, why = next(row for row in self.cave["jobs"] if choice.endswith(row[0]))
        if choice.startswith("Help "):
            crew, route = bands.here(scene), self.rounds["Hands hired by " + who]["route"]
            start = self.world.now // 60 + 8 * int(at[-1])
            target = goal[6:] if goal.startswith("reach ") else next((x for x in route if goal[6:] in self.rooms[x]["goods"]), "")
            due = next((h for h in range(start, start + len(route)) if route[h % len(route)] == target), start + len(route))
            s["jobs"][who] = dict(hero=scene.actor["id"], crew=crew and crew["title"], start=start, due=60 * (due+1))
            return f"They take on the work for {who}. {words} Another party is setting out for the same thing. Secret: {why}"
        job = s["jobs"][who]
        if not job.get("done"):
            return words
        if goal.startswith("bring "):
            item = next((i for i in scene.items(job["hero"]) if i["name"] == goal[6:]), None)
            if not item:
                return "They still need to bring it here."
            self.world.change(item["id"], state="gone", holder=None)
        job["closed"] = True
        recipient = scene.beside(job["hero"])
        if job["crew"] and job["crew"] == bands.of(recipient.actor):
            bands.served(recipient, marks, who)
        if re.search(r"\d+\s*(CC|ST|GT)", pay):
            recipient.on_coin(marks, recipient.actor["name"], pay, who)
        elif pay.startswith("owed "):
            recipient.on_promise(marks, f"{who} to {recipient.actor['name']}", pay[5:])
        else:
            recipient.on_item(marks, pay, who, recipient.actor["name"])
        return f"{who} pays them: {pay}. Secret: {why}"

    def choices(self):
        if not self.room:
            return {"Enter " + self.cave["title"]: self.cave["Told"], **dict(self.offers())}
        out = {way[0]: to for to, way in self.paths(self.name).items()}
        if self.room.get("side") and "side" not in self.state:
            out[SIDE] = ""
        if "Stop" in self.room and self.name not in self.state["opened"]:
            out[ON] = ""
        if lamps(self.scene) and "Look" in self.room and self.name not in self.state["searched"]:
            out[LOOK] = ""
        way = [self.world.thing(each)["name"] for each in self.scene.party["data"]["returning"]]
        return out | {BACK: way[-1]} | ({OUT: way[0]} if len(way) > 1 else {})

    def act(self, marks, choice):
        scene, s, r, name = self.scene, self.state, self.room, self.name
        data, hero = scene.party["data"], scene.actor
        if not r:
            if choice in dict(self.offers()):
                return self.mission(marks, choice)
            if "plan" in self.cave:
                self.world.bodies.prepare_dungeon(self.cave["plan"])
            data["returning"] = [scene.place["id"]]
            self.arrive(marks, next(iter(self.rooms)))
            return self.cave["Mouth"] + " They enter together."
        if choice in (BACK, OUT):
            passed = []
            while True:
                there = self.world.thing(data["returning"].pop())
                way, inside = self.rooms[name]["ways"].get(there["name"]), there["name"] in self.rooms
                scene.on_time(marks, f"{way[2] if way else 30 if inside else 5} minutes")
                scene.place, name = there, there["name"]
                passed.append(name if way or not inside else f"by the long slope round the shaft {name}")
                if choice == BACK or not inside or self.hunted(name):
                    break
            marks.append(dict(type="go", text=name))
            return f"They go back the way they know: {', '.join(passed)}. " + ("They are out in the open." if not inside else "")
        if choice == LOOK:
            if not lamps(scene) or "Look" not in r:
                return "They listen and feel their way here."
            scene.on_time(marks, "1 hour")
            clue = re.sub(r"^Past \d: ", "", r["Look"])
            if re.search(r"mark|stroke|cut|carv|sword|script|blade|writing|lightning", r["See"] + clue, re.I):
                marks.extend(insight.keeps(hero, self.key + name, "studied the marks in " + name, min(3, roads.grade(self.floor))))
            if name in s["searched"]:
                return "They have already searched here."
            s["searched"].append(name)
            if "ground" in r:
                from dungeons import events
                clue = events.discover(r["source"], self.cave["plan"]["rooms"], s.setdefault("found", []), s.setdefault("revealed", []))
                self.ground()
                for item in (r["stash"], r["find"] if "Stop" not in r else ""):
                    if item:
                        gift = treasures.made(dict(kind="lot", name=item, text=r["See"], value_gt=roads.grade(self.floor)))
                        scene.hand(marks, self.world.thing(treasures.lay(self.world, gift, scene.place["id"], self.land)), hero)
                        clue += " They find " + item + "."
            return hidden.LOOK + " " + clue
        if choice.startswith("End ") and "end" not in s:
            s["end"] = int(choice[4:])
            _, after, gift, *thing = self.cave["ends"][s["end"]]
            self.world.happened(after, region=self.land, place=data["returning"][0], reach="region", about=scene.ids)
            if thing:
                scene.on_item(marks, thing[0], gift, hero["name"])
            else:
                scene.on_promise(marks, f"{self.cave['title']} to {hero['name']}", gift)
            return after + " " + gift
        told = ""
        if "Stop" in r and name not in s["opened"] and self.choices().get(choice) not in self.walked():
            skill, _, fits = (choice.partition(ON + ": ")[2] or "Survival PLAIN").rpartition(" ")
            roll, _ = danger.rolled(scene, [skill, "hard", "scratch", "nobody", "advantage" if fits == "FITS" else "plain", "to get through", self.floor["level"], False])
            marks.append(dict(type="odds", text=roll["text"]))
            scene.on_time(marks, "10 minutes")
            if not roll["passed"]:
                return hidden.HELD.format(through=r["Through"]) + " " + roll["text"]
            s["opened"].append(name)
            told = f"They got through {name}. " + hidden.THROUGH.format(through=r["Through"], take=r["Take"])
            for item in r["goods"]:
                scene.on_item(marks, item, name, hero["name"])
            gift = treasures.made(dict(kind="lot", name="Find from " + name, text=r["Take"], value_gt=roads.grade(self.floor)))
            scene.hand(marks, self.world.thing(treasures.lay(self.world, gift, scene.place["id"], self.land)), hero)
        if choice.startswith(ON):
            return told or "The way is clear."
        if choice == SIDE:
            if one := hidden.deeper(scene, name):
                s["side"] = hidden.lies(scene, one, atlas.spot(scene))
                scene.place = self.world.thing(s["side"])
                scene.learns(s["side"])
                return told + hidden.mouth(scene, one)
            return told + "The draught dies away."
        to = self.choices()[choice]
        _, walk, minutes, kind = self.paths(name)[to]
        scene.on_time(marks, f"{minutes} minutes")
        data["returning"].append(scene.place["id"])
        if sorted([name, to]) not in s["trails"]:
            s["trails"].append(sorted([name, to]))
        self.arrive(marks, to)
        if scene.place["id"] in data["returning"]:  # they have come round to a chamber of the way in: from here the old way out holds
            del data["returning"][data["returning"].index(scene.place["id"]):]
        return told + " " + walk + " They come down a shaft." * (kind == "drop")


def view(scene):
    oil = sum(item["data"]["oil"] for item in lamps(scene))
    if title := here(scene):
        crawl = Crawl(scene, title)
        s, rooms, walked = crawl.state, [], crawl.walked()
        for name in walked:
            paths, depth = crawl.paths(name), crawl.rooms[name]["floor"]
            ways = {to: "open" if sorted([name, to]) in s["trails"] else "untried" for to in paths if to in walked}
            rooms.append(dict(name=name, depth=depth, side=crawl.cave["floors"][depth-1]["name"], ways=ways, unknown=len(paths)-len(ways)))
        if "plan" in crawl.cave:
            for room in rooms:
                room["depth"] = crawl.rooms[room["name"]]["y"]
            rooms.sort(key=lambda r: crawl.rooms[r["name"]]["x"])
        return dict(title=title, here=crawl.name, rooms=rooms, oil=oil, ways={k: to if k in (BACK, OUT) or to in walked else "" for k, to in crawl.choices().items() if k != ON})  # whoever goes on tries what bars the way
    sites = {c["title"]: Crawl(scene, c["title"]).choices() for c in nearby(scene)}
    guide = hidden.SHORT if sites and not scene.out and atlas.read(scene.land["key"], "deep").keys() - scene.world.setting("found", {}).keys() else ""
    return dict(sites=sites, oil=oil, guide=guide, buy=bool(sites and not scene.out and scene.actor["data"]["coin"] >= 5))


def obstacle(scene, words, ask):
    """Resolve an attempt at a barrier or the deed at the heart after movement is settled."""
    if title := here(scene):
        crawl = Crawl(scene, title)
        choices = crawl.choices()
        r = crawl.room
        if "threat" in scene.party["data"]:
            return
        if ON in choices and not hidden.looking_at(r["Stop"], words, ask):
            return "delve", f"{ON}: {ask(HOW, f"""What bars the way: {r["Stop"]}\nWays that work: {r["Through"]}\nWhat they do: {words}\nAnswer:""", f'root ::= {danger.SKILL} " " ("FITS" | "PLAIN")')}"
        if "Wants" in r and "end" not in crawl.state:
            ends = {letter: end[0] for letter, end in zip("ABCDE", crawl.cave["ends"])}
            said = ask(END, f"{r['Wants']}\n{ends}\nDeed: {words}", 'root ::= "NONE"' + ''.join(f' | "{k}"' for k in ends))
            if said in ends:
                return "delve", "End " + str(list(ends).index(said))


def act(scene, marks, choice):
    if choice == OIL:
        if view(scene)["buy"]:
            standing.pay(scene, marks, -5, "lamp oil", "CC")
            scene.world.add("item", "Lamp oil", "A flask for the caves.", holder=scene.actor["id"], data={"oil": 360})
            return "They bought a flask of lamp oil."
        return ""
    title = here(scene) or next((c["title"] for c in nearby(scene) if choice in Crawl(scene, c["title"]).choices()), None)
    if not title:
        return ""
    if title == uncharted.NEW["title"]:
        title = generate(scene)["title"]
    crawl = Crawl(scene, title)
    told = crawl.act(marks, choice)
    crawl.progress()
    scene.world.set(crawl.key, crawl.state)
    return told


def elapsed(scene, since):
    if title := here(scene):
        crawl = Crawl(scene, title)
        left = scene.world.now - since
        for item in lamps(scene):
            if not left:
                break
            use = min(left, item["data"]["oil"])
            left -= use
            item["data"]["oil"] -= use
            scene.world.change(item["id"], data=item["data"], state="" if item["data"]["oil"] else "gone")
        crawl.ground()
        crawl.meet(since // 60 if scene.place == scene.began else scene.world.now // 60)
        crawl.progress()
        scene.world.set(crawl.key, crawl.state)
