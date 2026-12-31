"""One floor for the storyteller and the practice table. Only fights need full sheets."""
import json
from pathlib import Path
from random import Random

from combat import creatures
from combat.land.site import DATA
from creatures import beast
from story import beasts

STYLES = json.loads(Path(__file__).with_name("styles.json").read_text())
for theme in STYLES.values():
    theme["ground"] = next(iter(DATA["places"][theme["place"]]["ground"]))

# Like Story bouts (bets.pays), reckon a side by the sum of its levels.
# One roll per pack. None keeps the ordinary leader. The rarest forms belong to keepers.
DIFFICULTIES = {
    "easy": ("Easy", "Single foes. An occasional Dire hunter.", 1, {None: 9, "dire": 1}),
    "standard": ("Standard", "Pairs with Dire, Elder or rare Ancient leaders.", 2,
                 {None: 6, "dire": 3, "elder": 2, "ancient": 1}),
    "hard": ("Hard", "Three foes. Ancient and Desolate beasts lead the hunt.", 3,
             {None: 3, "dire": 1, "elder": 2, "ancient": 4, "desolate": 4}),
    "dire": ("Dire", "Four foes. Even a Primordial beast can hold the last room.", 4,
             {None: 1, "elder": 1, "ancient": 2, "desolate": 2, "ancient-desolate": 4, "sacred": 4, "imperial": 4, "primordial": 1}),
}
STEPS = {"North": (0, -1), "East": (1, 0), "South": (0, 1), "West": (-1, 0)}


def _layout(rng, shape, size):
    # A fork that rejoins, a concealed bypass and a spur. Grow the rest outwards.
    cells = [(0, 0), (1, 0), (0, 1), (1, 1), (2, 1), (3, 1), (2, 0)]
    edges = [(0, 1), (0, 2), (1, 3), (2, 3), (3, 4), (4, 5), (1, 6), (6, 4)]
    # Around an inner court the two arms run farther apart. Cutting through it saves two rooms.
    if size >= 10 and (shape == "hall" or rng.randrange(2)):
        cells = [(0, 0), (0, 1), (1, 0), (2, 0), (2, 1), (3, 1), (1, 1), (0, 2), (1, 2), (2, 2)]
        edges = [(0, 1), (0, 2), (2, 3), (3, 4), (4, 5), (1, 6), (6, 4), (1, 7), (7, 8), (8, 9), (9, 4)]
    depths = {4: 0, 5: 1}
    for i in range(len(cells), size):
        options = [(j, (x + dx, y + dy)) for j, (x, y) in enumerate(cells) if j != 6
                   for dx, dy in STEPS.values() if (x + dx, y + dy) not in cells]
        weights = [4 ** abs(x) if shape == "gallery" else 1 / (1 + abs(x) + abs(y)) if shape == "hall" else 1
                   for _, (x, y) in options]
        parent, spot = rng.choices(options, weights)[0]
        edges.append((parent, i))
        cells.append(spot)
        if parent in depths:
            depths[i] = depths[parent] + 1
    if rng.randrange(2):
        cells = [(-x, y) for x, y in cells]
    for _ in range(rng.randrange(4)):
        cells = [(-y, x) for x, y in cells]
    ids = rng.sample(range(1000, 10000), size)
    rooms = [dict(id=str(k), x=x, y=y, exits={}, hidden=[]) for k, (x, y) in zip(ids, cells)]
    for i, j in edges:
        for a, b in ((i, j), (j, i)):
            room, other = rooms[a], rooms[b]
            direction = next(d for d, (x, y) in STEPS.items() if (room["x"] + x, room["y"] + y) == cells[b])
            room["exits"][direction] = other["id"]
            if 6 in (a, b):
                room["hidden"].append(direction)
    end = max(depths, key=depths.get)
    rooms[5], rooms[end] = rooms[end], rooms[5]
    return rooms


def _plan(rng, t, room):
    w = rng.choice([24, 28, 32])
    h = rng.choice([16, 20, 24]) if t["shape"] != "gallery" else 16
    a, b, c, d = [rng.randint(2, 5) for _ in range(4)] if t["shape"] == "warren" else [rng.choice([2, 3, 4])] * 4
    outline = [[a, 0], [w-b, 0], [w, b], [w, h-c], [w-c, h], [d, h], [0, h-d], [0, a]]
    sides = [[x, y] for x in range(7, w-6, 2) for y in [h//2-4, h//2+3]]
    pieces = rng.sample(sides, rng.randint(4, 7))
    pieces.insert(0, [w//2, h//2 + rng.choice([-2, 1])])
    chamber = dict(outline=outline, doors=[d for d in room["exits"] if d not in room["hidden"]],
                   cover=pieces[:4], hazards=pieces[4:], ground=t["ground"])
    return dict(place=t["place"], size=[w, h], name=room["name"], hazard=rng.choice(t["hazards"]), chamber=chamber)


def _needs_water(animal):
    speed = creatures._speed(beast.ANIMALS[animal]["speed"])
    return speed["walking_ft"] <= 10 < speed.get("swimming_ft", 0)


def _leader(theme, weights, animal, seed, level, lord):
    # Keep the roll separate so a different leader never changes the map or the rest of the pack.
    choices = {k: w for k, w in weights.items() if k is None or k in theme["templates"] and (lord or k != "primordial")}
    form = Random(seed).choices(list(choices), choices.values())[0]
    if not form:
        return None, level
    # Story prices extra Hit Dice in levels. Keep the natural body and Core in budget,
    # then rate the finished beast because its practice can also change Constitution.
    cl = level - (1 + beast.TEMPLATES[form]["hd"] // 4)
    if cl <= beasts._size(animal):
        return None, level
    made = beast.build(animal, seed=seed, cl=min(20, cl), template=form)
    rating, _ = creatures._strength(made["body"], made["template"])
    return (form, cl) if rating <= level else (None, level)


def _group(rng, t, level, difficulty, lord, people):
    _, _, count, weights = DIFFICULTIES[difficulty]
    animals = [a for a in beasts._living(t["land"], t["habitat"], beast.ANIMALS)
               if beasts.kind(a)["eats"] == "m" and beasts._size(a) <= level]
    # The customs house is dry at low tide.
    if t["habitat"] == "sea":
        animals = [a for a in animals if not _needs_water(a)]
    animal = rng.choice(animals)
    aspect = "Way of " + rng.choice(t["aspects"])
    foes = []
    for i in range(count):
        seed = rng.randrange(1 << 30)
        form, cl = None, level
        if not people and not i and not beast.ANIMALS[animal]["kind"].startswith("Swarm"):
            form, cl = _leader(t, weights, animal, seed, level, lord)
        if people or (lord and not i and not form):
            name = t["lord"] if lord and not i else f"{aspect[7:]} disciple {i+1}"
            foes.append(dict(name=name, seed=seed, level=level, aspect=aspect, role="lord" if lord and not i else "disciple"))
        else:
            name = beast.ANIMALS[animal]["name"]
            if form:
                name = f"{name} · {beast.TEMPLATES[form]['name']}"
                if lord:
                    name = f"{t['lord']} · {name}"
            elif count > 1:
                name += f" {i+1}"
            build = dict(animal=animal, name=name, seed=seed, cl=min(20, cl) if beasts._size(animal) < cl else 0)
            if form:
                build["template"] = form
            role = "lord" if lord and not i else "guard" if lord else "hunter"
            foes.append(dict(name=name, seed=seed, level=level, animal=animal, build=build, role=role))
    return foes


def draft(rules, foe):
    from creation import core
    from story import body, dao
    rng = Random(foe["seed"])
    path = rng.choice(list(dao.PATHS))
    aspect = foe["aspect"]
    choices = {"path": [body._id(path)], "aspect": [dao.aspects()[aspect]["record"]],
               "method": [rng.choice(dao.suited(aspect, path))["id"]]}
    return core.fill(rules, dict(id=str(foe["seed"]), name=foe["name"], level=foe["level"],
                                 power="rival/boss" if foe["role"] == "lord" else "supporting", choices=choices), seed=foe["seed"])


def generate(style, seed, level, size=10, difficulty="standard"):
    t, rng = STYLES[style], Random(f"{style}/{seed}")
    rooms = _layout(rng, t["shape"], size)
    kinds = ["entrance", *rng.sample(["challenge", "quiet", "rest"], 3), "battle", "lord", "secret"]
    extras = ["battle", "challenge", "battle", "quiet", "rest", "battle", "challenge"]
    kinds += rng.sample(extras, size-7)
    names = rng.sample([f"{adj} {noun}" for adj in ("Old", "Lower", "Silent", "Broken", "Outer", "Upper")
                        for noun in t["rooms"]], size)
    prizes = rng.sample(t["finds"], 3)
    stash = rng.choice([1, 2, 3])
    trials = [t["trial"], ["lock", f"A relief of the {t['lord']} covers a medicine chest. Its hands can move.",
                           "Turn both palms outwards to release the catch.", "Investigation", "Sleight of Hand"],
              ["trial", f"A shade of the {t['lord']} demands proof of your purpose.",
               "Repeat the keeper's oath without flinching.", "Persuasion", "Performance"]]
    for i, (room, kind, name) in enumerate(zip(rooms, kinds, names)):
        room.update(name=name, kind=kind, text=rng.choice(t["details"]), foes=[], challenge=None, clue="",
                    find=prizes[0] if kind == "secret" else prizes[1] if kind == "lord" else "", stash=prizes[2] if i == stash else "")
        if kind in ("battle", "lord"):
            lord = kind == "lord"
            people = i != 4 and rng.choice([True, False])
            room["foes"] = _group(rng, t, level, difficulty, lord, people)
            room["text"] += " " + ("The watch has sworn to " + t["aim"] + "." if lord or people else "A hungry pack is defending its feeding ground.")
            if form := room["foes"][0].get("build", {}).get("template"):
                room["text"] += " " + beast.TEMPLATES[form]["sign"]
        elif kind == "challenge":
            what, text, answer, *skills = trials.pop(0)
            room["challenge"] = dict(kind=what, text=text, answer=answer, skills=skills)
        room["plan"] = _plan(rng, t, room)
    rooms[2]["reveals"] = rooms[1]["id"]
    rooms[2]["clue"] = f"A scratched plan shows a passage leading {rooms[1]['hidden'][0].lower()} from {rooms[1]['name']}."
    return dict(style=style, seed=str(seed), level=level, size=size, difficulty=difficulty, title=t["name"],
                entrance=rooms[0]["id"], end=rooms[5]["id"], rooms={r["id"]: r for r in rooms})
