"""What is happening around a town. The book stays on the shelf. The world keeps the draw and the clock."""
from functools import lru_cache
from random import Random
import re

from . import ages, atlas, country, dao, mortal, powers
from .world import DAY

SOIL = dict(plain=".", river="=", hills="h", mountain="m", forest="f", sand="s", grass="g", snow="^", jungle="j")
PATH = {name.split()[0].lower(): name for name in dao.PATHS}
HERE = """{signs}
Show the sign. Give the meaning and both leads only for a search, reading the stones or questioning the right person.
{now}
For you alone: {truth}
{past}"""
RECORD = """TANGLE | number of the sign understood here (0 if none) | number of the outcome brought about (0 if none). Once only. Count a discovery only if the passage showed what it means. Count an outcome only if everything it costs has happened, never for an offer or an intention. The numbers are for you alone.
{ends}"""


@lru_cache(None)
def book(land):
    out = {}
    for title, line, seats, seen, *body in country.blocks(land, "tangles"):
        ground = line.partition(" | ")[0].removeprefix("Ground: ")
        truth = [row.split(": ", 1)[1] for row in body[:3]]
        people, signs, clock, ends = {}, {}, [], []
        successor = body.pop()[6:] if body[-1].startswith("Next: ") else ""
        it = iter(body[3:])
        for row in it:
            if row.startswith("### "):
                job, seat, rank, who = next(it).split(" | ")
                level, path = rank.split()
                wants, secret = next(it).removeprefix("Wants: ").split(" Knows: ")
                people[row[4:]] = (seat, job, who, int(level), path, wants, "Knows: " + secret)
            elif row.endswith(":"):
                part = row
            elif row.startswith("- "):
                fields = row[2:].split(" | ")
                if part == "Strands:":
                    seat, see, readings, ways = fields
                    signs.setdefault(seat, []).append((see, re.split(r" [BC]: ", readings[3:]), ways.split(", ")))
                elif part == "Clock:":
                    wait, news, change = fields
                    clock.append((int(wait), news, change))
                else:
                    ends.append(fields)
        kinds = {s: next(kind for kind in seats[7:].split(", ") if s in kind.split()) for s in signs}
        out[title] = dict(ground={SOIL.get(g, g) for g in ground.split()}, kinds=kinds, seen=seen[6:], truth=truth, people=people, signs=signs, clock=clock, ends=ends, successor=successor)
    return out


@lru_cache(None)
def _ground(land, i, j):
    return [country.terrain(land, i+x, j+y) for x in range(-2, 3) for y in range(-2, 3)]


def _lay(world, land, day):
    """Choose a town with enough of the right ground close by, then the nearest seats, favouring a matching trade."""
    dice, towns = Random(f"{world.seed} districts {land}"), atlas.towns(land)
    lords, ties = powers._turned(world, land)["lords"], powers.ties(world, land)
    foes = {}
    for pair, tie in ties.items():
        if tie in ("war", "foe"):
            a, b = pair.split(" | ")
            if a not in towns or b not in towns:
                continue
            foes.setdefault(a, []).append(b)
            foes.setdefault(b, []).append(a)
    ruins = world.setting("ruins", [])
    available = [t for t in towns if lords.get(t, t) in foes and t not in ruins]
    free = available.copy()
    soils = {row["kind"]: set(row["ground"].split()) for row in country.kinds(land)}
    dice.shuffle(free)
    used, districts = set(), {}
    titles = list(book(land))
    dice.shuffle(titles)
    for n, title in enumerate(titles):
        tale = book(land)[title]
        if not free:
            free = available.copy()
            dice.shuffle(free)
        start = day + (dice.randint(1, atlas.SEASON * atlas.YEAR) if n % 3 == 1 else 0)
        ground = tale["ground"]
        if "~" in ground and land != "ocean":
            ground = ground - {"~"} | {"="}
        spots = {t: atlas.position(world, towns[t], start * DAY) for t in free}
        def score(t):
            near = _ground(land, *country.cell(land, spots[t]))
            return len(ground.intersection(near)), sum(g in ground for g in near)
        town = max(free, key=score)
        def nearby(t, radius):
            return sorted((d, key) for d, key, _ in country._around(world.seed, land, spots[t], radius)
                          if key not in used and country.terrain(land, *key[:2]) in ground)
        many = len(tale["kinds"])
        for radius in (2, 4, 8):
            pool = nearby(town, radius)
            if len(pool) >= many:
                break
        else:
            # A migrating camp can be well out on the grass when a hill district needs a town.
            radius = 8
            while len(pool) < many:
                pools = [(nearby(t, radius), t) for t in free]
                pool, town = min(pools, key=lambda p: (-min(many, len(p[0])), p[0][many-1][0] if len(p[0]) >= many else 0))
                radius *= 2
        free.remove(town)
        home = lords.get(town, town)
        native = {key: country._pattern(world.seed, land, key)[0]["kind"] for _, key in pool}
        seats = {}
        for seat, kind in tale["kinds"].items():
            wanted = soils.get(kind, {"="} if seat in ("lock", "ferry", "bank", "beds") else tale["ground"])
            def fit(pair):
                d, key = pair
                return d - 45 * (kind == native[key]) - 15 * (seat in native[key].split()) + 120 * (country._habitat(land, *key[:2]) not in wanted)
            best = min(pool, key=fit)
            pool.remove(best)
            used.add(best[1])
            seats[seat] = list(best[1])
        districts[title] = dict(town=town, home=home, foe=dice.choice(foes[home]), seats=seats, truth=dice.randrange(3),
                                since=start if n % 3 != 2 else None, step=0, people={})
    # Reserve the writers' chains first. A district cannot wake two others or wait on itself.
    links = {title: tale["successor"] for title, tale in book(land).items() if tale["successor"]}
    waiting = set(links.values())
    for first, last in zip(titles[::3], titles[2::3]):
        if first not in links and last not in links and last not in waiting:
            links[first] = last
            waiting.add(last)
        elif last not in waiting:
            districts[last]["since"] = day
    for first, last in links.items():
        districts[first]["next"] = last
        districts[last]["since"] = None
    # A long journey can take in the whole chain in one pass.
    ordered = {}
    for title in titles:
        if title not in waiting:
            while title:
                ordered[title] = districts[title]
                title = links.get(title)
    return ordered


def districts(world, land):
    return world.setting(f"districts {land}", {})


def _slots(world, land, d, tale):
    towns = atlas.towns(land)
    sites = {s: country.base(world, land, tuple(key)) for s, key in d["seats"].items()}
    text = tale["seen"] + " " + tale["truth"][d["truth"]]
    at = re.search(r"\{age\} at \{(\w+)\}", text)
    seat = at[1] if at else next(iter(sites))
    return dict(town=d["town"], house=towns[d["home"]]["house"], foe=towns[d["foe"]]["house"], age=ages.layers(world.seed, sites[seat])[0]["name"],
                **{s: site["title"] for s, site in sites.items()})


def _change(world, land, d, what, news, at, slots):
    key = land["key"]
    action, _, arg = what.partition(" ")
    def set_at(site, fields):
        country.changes(world, key, *site, fields)
    if action == "war":
        if powers.ties(world, key).get(powers._pair(d["home"], d["foe"])) != "war":
            powers._declares(world, land, d["home"], d["foe"], at)
    elif action == "dead":
        if person := d["people"].get(arg):
            if world.thing(person)["state"] != "dead":
                world.change(person, news.format(**slots), state="dead")
                world.bodies.end(world.thing(person))
        else:
            d["people"][arg] = None
    elif action == "burnt":
        set_at(d["seats"][arg], "burnt")
    elif action == "empty":
        at_town = country.base(world, key, tuple(next(iter(d["seats"].values()))))["at"]
        left = int(arg)
        for _, site, _ in sorted(country._around(world.seed, key, at_town, 4)):
            if country.base(world, key, site)["souls"]:
                set_at(site, "empty")
                left -= 1
                if not left:
                    break
    elif action != "none":
        if action == "price":
            ware, times = arg.rsplit(" ", 1)
            fields = {"price": {ware: int(times)}}
        elif action == "ruler":
            fields = {"ruler": slots["house" if "{house}" in news else "foe"]}
        else:
            fields = {action: int(arg) if arg else True}
        for site in d["seats"].values():
            set_at(site, fields)


def _news(world, land, d, text, at, about=()):
    town = powers._place(world, land, d["town"])
    world.happened(text, place=town, region=land, reach="town", at=at, about=about)
    world.happened(f"They tell it of {d['foe']}: {text.split('. ')[0].rstrip('.')}.", place=town, region=land, reach="rumour", at=at)


def _end(world, land, all_, d, tale, slots, end, day, hero=None):
    name, _, later, start = tale["ends"][end]
    d.update(end=end, ended=day)
    if "next" in d:
        all_[d["next"]]["since"] = day
    for person in filter(None, d["people"].values()):
        one = world.thing(person)
        world.change(person, data={k: v for k, v in one["data"].items() if k != "wants"})
        world.note(person, name.format(**slots).rstrip("."))
    if hero:
        d["by"] = hero["id"]
        pair = powers._pair(d["home"], d["foe"])
        if powers.ties(world, land).get(pair) != "war":
            powers._turn(world, land, "ties", pair, ("friend", "", "foe", "foe")[end])
        world.note(hero["id"], f"People in {d['town']} remember {hero['name']} for this: {name.format(**slots)}")
    who = f"{hero['name']}: " if hero else ""
    _news(world, land, d, (who + name + " " + start).format(**slots), world.now if hero else day * DAY, [hero["id"]] if hero else [])
    for site in d["seats"].values():
        country.changes(world, land, *site, {"outcome": name.format(**slots), "aftermath": later.format(**slots), "ended": day})


def go_on(world, land, day):
    """Keep the dates even over a long absence. A successor can finish in that same absence."""
    key = land["key"]
    if not book(key):
        return
    all_ = districts(world, key)
    changed = False
    if not all_:
        world.set(f"districts {key}", _lay(world, key, day))
        return
    for title, d in all_.items():
        if d["since"] is None or "end" in d:
            continue
        tale = book(key)[title]
        while "end" not in d:
            wait, news, what = tale["clock"][d["step"]]
            due = d.get("last", d["since"]) + wait
            if due > day:
                break
            changed = True
            slots = _slots(world, key, d, tale)
            _change(world, land, d, what, news, due * DAY, slots)
            _news(world, key, d, news.format(**slots), due * DAY)
            d.update(last=due, step=d["step"]+1)
            if d["step"] == len(tale["clock"]):
                _end(world, key, all_, d, tale, slots, 3, due)
    if changed:
        world.set(f"districts {key}", all_)


def _here(world, land, site):
    today = world.now // DAY
    for title, d in districts(world, land).items():
        if d["since"] is not None and d["since"] <= today and "end" not in d:
            for seat, key in d["seats"].items():
                if key == site:
                    return title, d, book(land)[title], seat


def visit(scene, place):
    world, land, key = scene.world, place["region"], place["data"]["site"]
    if not (here := _here(world, land, key)):
        return
    title, d, tale, seat = here
    slots = _slots(world, land, d, tale)
    for name, (where, job, who, level, path, wants, secret) in tale["people"].items():
        if where != seat or name in d["people"]:
            continue
        data = dict(level=level, age=int(who.split(", ")[1]), wants=wants.format(**slots))
        if level:
            data.update(path=PATH[path], dao=Random(f"{world.seed} {title} {name}").choice(list(dao.aspects())))
        d["people"][name] = world.add("person", name, f"{job.format(**slots)}, {who}.", hidden=secret.format(**slots), region=land, place=place["id"], data=data)
    world.set(f"districts {land}", districts(world, land) | {title: d})


def _local(scene, place=None):
    world, land = scene.world, scene.land["key"]
    site = world.thing(world.town((place or scene.place)["id"]))["data"].get("site")
    return site and _here(world, land, site)


def page(scene):
    world, land = scene.world, scene.land["key"]
    if here := _local(scene):
        title, d, tale, seat = here
        slots = _slots(world, land, d, tale)
        signs = [f"{n}. {see} Meaning: {mean[d['truth']]} Leads to {slots[a]} and {slots[b]}." for n, (see, mean, (a,b)) in enumerate(tale["signs"][seat], 1)]
        past = [one["about"] for one in journal(scene.actor) if one["land"] == land and d["seats"][seat] in one["ways"]]
        now = tale["clock"][d["step"]-1][1] if d["step"] else tale["seen"]
        return f"At the {tale['kinds'][seat]} in {slots[seat]}:\n" + HERE.format(truth=tale["truth"][d["truth"]], now=now, signs="\n".join(signs), past=" ".join(past)).format(**slots).strip()
    if not (where := atlas.where(scene)) or where.get("title") in atlas.towns(land):
        return ""
    at = atlas.stands(where.get("at") or scene.land["map"]["home"], world.now)
    today = world.now // DAY
    for title, d in districts(world, land).items():
        if d["since"] is not None and d["since"] <= today and "end" not in d:
            if any(country.km(land, at, country._spots(world.seed, land, i, j)[k][1]) <= atlas.FOOT for i, j, k in d["seats"].values()):
                tale = book(land)[title]
                line = tale["clock"][d["step"]-1][1] if d["step"] else tale["seen"]
                return line.split(". ")[0].rstrip(".").format(**_slots(world, land, d, tale)) + "."
    return ""


def _alive(world, d, need):
    return all(person and world.thing(person)["state"] not in ("dead", "gone") for name, person in d["people"].items()
               if re.search(rf"\b{re.escape(name.split()[0])}\b", need))


def record(scene):
    if here := _local(scene):
        title, d, tale, seat = here
        slots = _slots(scene.world, scene.land["key"], d, tale)
        ends = [f"{n}. {name} Requires: {need}" for n, (name, need, *_) in enumerate(tale["ends"][:3], 1) if _alive(scene.world, d, need)]
        return RECORD.format(ends="\n".join(ends)).format(**slots)


def journal(hero):
    return [line for entries in hero["data"].get("stones", {}).values() for seen in entries.values() for line in seen.get("findings", [])]


def settle(scene, place, sign, end):
    world, land, hero = scene.world, scene.land["key"], scene.actor
    if not (sign or end):
        return
    go_on(world, scene.land, world.now // DAY)
    if not (here := _local(scene, place)):
        return
    title, d, tale, seat = here
    slots = _slots(world, land, d, tale)
    if 0 < sign <= len(tale["signs"][seat]):
        _, meanings, ways = tale["signs"][seat][sign-1]
        a, b = ways
        line = f"{meanings[d['truth']]} {slots[a]} and {slots[b]}.".format(**slots)
        entry = dict(name=slots[seat], land=land, site=d["seats"][seat], about=line, ways=[d["seats"][s] for s in ways])
        age = country._one(world, land, tuple(entry["site"]))["ages"][0]["key"]
        for one in scene.living:
            notes = ages.discovery(one, land, age).setdefault("findings", [])
            if entry not in notes:
                notes.append(entry)
    if not 1 <= end <= 3 or not _alive(world, d, tale["ends"][end-1][1]):
        return
    seen = [site for traces in hero["data"].get("stones", {}).get(land, {}).values() for sign, sites in traces.items() if sign.isdigit() for site in sites]
    if sum(site in seen for site in d["seats"].values()) >= 2:
        all_ = districts(world, land)
        _end(world, land, all_, all_[title], tale, slots, end-1, world.now // DAY, hero)
        world.set(f"districts {land}", all_)
