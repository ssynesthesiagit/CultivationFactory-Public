"""What lies about in the rooms, and how one room tells of another. Dealt from the seed, for a floor that is delved."""
from random import Random

from creatures import beast
from story import treasures

from . import STYLES, bag, events, foes, plots

KINDS, SIGNS, FEARS = (events.THINGS[k] for k in ("kinds", "signs", "fears"))
GOOD = ("container", "cache", "spring", "perilous", "altar")  # what is worth a hidden room
KEEPS = ("container", "cache", "nest")  # where a key can lie and no way of taking it goes wrong


def furnish(floor, depth=1):
    rng = Random(f"{floor['style']}/{floor['seed']}/things")
    style, rooms = STYLES[floor["style"]], list(floor["rooms"].values())
    _place(rng, style, floor, rooms)
    _signs(rng, floor, rooms)
    there = [(room, thing) for room in rooms for thing in room["things"]]
    for _, thing in there:
        _state(rng, thing, floor["level"])
    _fill(rng, style, floor, rooms, there, treasures.LUCK * depth)
    floor["facts"] = _facts(rng, floor, rooms, there)
    return floor


def _place(rng, style, floor, rooms):
    room_for = {r["id"]: rng.randint(1, 2) if r["kind"] == "entrance" else 1 if r["id"] == floor["end"] else
                2 if r["kind"] == "secret" else rng.choice((2, 2, 3, 3, 4)) for r in rooms}
    guarded = {r["id"] for r in rooms if r["foes"]}
    for room in rooms:
        room["things"] = []
    deck = rng.sample(style["things"], len(style["things"]))
    deck.sort(key=lambda t: t["kind"] not in ("vault", "bell", "container"))  # these need the right room, so they choose first
    for number, thing in enumerate(deck):
        kind = thing["kind"]
        spots = [r for r in rooms if len(r["things"]) < room_for[r["id"]] and all(t["kind"] != kind for t in r["things"])
                 and (r["kind"] != "secret" or kind in GOOD)
                 and (kind != "bell" or r["id"] not in guarded and guarded.intersection(r["exits"].values()) - {floor["end"]})]
        if spots:
            least = min(len(r["things"]) for r in spots)
            room = rng.choice([r for r in spots if len(r["things"]) == least])
            thing = dict(thing, id=f"t{number}", level=floor["level"])
            if kind == "bell":
                thing["pack"] = rng.choice(sorted(guarded.intersection(room["exits"].values()) - {floor["end"]}))
            room["things"].append(thing)


def _state(rng, thing, level):
    states = KINDS[thing["kind"]]["states"]
    state = states[rng.choices(list(states), [s["odds"] for s in states.values()])[0]]
    thing.update({k: v for k, v in state.items() if k not in ("odds", "hint")}, hint=rng.choice(state["hint"]),
                 holds=[], under=[], notes=[], stake=3 * level)


def _fill(rng, style, floor, rooms, there, luck):
    """Coin and small things nearly everywhere, and three real treasures besides the vault's and the keeper's."""
    level = floor["level"]
    grade = treasures.carried(level)
    taken = {r.get(k) for r in rooms for k in ("find", "stash")} | {floor["plot"]["token"]}
    curios = [f for f in style["finds"] if f not in taken]
    rng.shuffle(curios)

    def small():
        if curios and rng.randrange(5) < 2:
            return dict(curio=curios.pop(), worth=rng.randint(2 * level, 8 * level))
        if not rng.randrange(7):
            return dict(provisions=1)
        return dict(coin=rng.randint(2 * level, 6 * level))

    def real():
        return dict(treasure=treasures.draw(rng, grade - 1, "consumable", luck=luck))

    def three():
        return [treasures.draw(rng, grade, kind, luck=luck) for kind in rng.sample(("consumable", "wondrous", "weapon", "armour"), 3)]

    def rich(name):
        return dict(curio=name, worth=rng.randint(8 * level, 16 * level))

    by = {}
    for room, thing in rng.sample(there, len(there)):
        by.setdefault(thing["kind"], []).append((room, thing))
        kind, name = thing["kind"], thing["name"]
        if kind == "perilous":
            thing["holds"] = [rich(f"the {name}")]
        elif kind == "statue":
            thing["holds"] = [rich(f"an old offering from the {name}")]
        elif kind == "plant":
            thing["holds"] = [dict(curio=f"a bundle of {name}", worth=rng.randint(3 * level, 8 * level))]
        elif kind == "bell":
            thing["holds"] = [dict(curio=f"the tongue of the {name}", worth=rng.randint(2 * level, 5 * level))]
        elif kind == "person":
            thing["holds"] = [real()]
        elif kind == "machine":
            thing["does"] = _gear(rooms)
            thing["holds"] = [small(), small()]
        elif not thing.get("empty"):
            thing["holds"] = [small() for _ in range(rng.choice((1, 2)) if kind in ("container", "remains") else 1)]
        if thing.get("double"):
            thing["under"] = [small(), small()]
    for _, thing in by.get("perilous", [])[:1]:
        thing["holds"].append(real())
    for _, thing in by.get("cache", []):
        thing["holds"].append(dict(treasure=bag.pill(rng, grade)))
    if "vault" in by:
        home, vault = by["vault"][0]
        vault["three"] = three()
        spots = [(r, t) for kind in KEEPS for r, t in by.get(kind, []) if r is not home]
        room, holder = rng.choice([(r, t) for r, t in spots if r["kind"] != "secret"] or spots)
        holder["holds"].append(dict(key=vault["key"]))
        vault["lies"] = [room["id"], holder["id"]]
    for home, person in by.get("person", []):
        room, holder = rng.choice([(r, t) for kind in (*KEEPS, "remains") for r, t in by.get(kind, []) if r is not home])
        holder["holds"].append(dict(curio=person["wants"], worth=level, wanted=True))
        person["lies"] = [room["id"], holder["id"]]
    floor["hoard"] = three()


def _gear(rooms):
    """A barred door if there is one, or else a hidden one. Without either it brings something up."""
    by_id = {r["id"]: r for r in rooms}
    for room in rooms:
        for way in room.get("barred", {}):
            return [f"Far off a bar drops. The {way.lower()} door of {room['name']} is open now.", f"unbar:{room['id']}"]
    for room in rooms:
        for way in room["hidden"]:
            if room["kind"] != "secret" and by_id[room["exits"][way]]["kind"] == "secret":
                return [f"A wall slides aside. There is a way {way.lower()} from {room['name']}.", f"uncover:{room['exits'][way]}"]
    return ["A little lift comes up out of the floor, and it is not empty.", "take"]


def _signs(rng, floor, rooms):
    folk = foes.DENIZENS[floor["denizens"]]
    doors = rng.sample(folk["doors"], len(folk["doors"]))
    for i, room in enumerate(rooms):
        heard = [KINDS[t["kind"]]["door"] for t in room["things"] if "door" in KINDS[t["kind"]]]
        if room["foes"]:
            room["sign"] = doors[i % len(doors)]
        else:
            room["sign"] = rng.choice(SIGNS["secret"] if room["kind"] == "secret" else SIGNS["watched"] if room.get("watch") else
                                      SIGNS["challenge"] if room["challenge"] else heard[0] if heard else SIGNS["still"])


def _facts(rng, floor, rooms, there):
    """Everything that can be learnt here about another room, in the order in which it will be."""
    where = {t["id"]: (r, t) for r, t in there}
    facts = [dict(kind="weak", room=floor["end"], text=rng.choice(FEARS).format(lord=floor["lord"]))] if floor["rooms"][floor["end"]]["foes"] else []
    for room in rooms:
        for way in room["hidden"]:
            if room["kind"] != "secret":
                facts.append(dict(kind="uncover", room=room["exits"][way], text=f"There is a hidden door {way.lower()} from {room['name']}."))
        if room["foes"]:
            facts.append(dict(kind="pack", room=room["id"], text=pack(room)))
    for room, thing in there:
        name = f"the {thing['name']} in {room['name']}"
        if "lies" in thing:
            spot, holder = where[thing["lies"][1]]
            what = f"The {thing['key']}, which opens {name}," if thing["kind"] == "vault" else f"{thing['wants'][0].upper()}{thing['wants'][1:]}, which {name} longs for,"
            facts.append(dict(kind="lies", room=spot["id"], thing=holder["id"], text=f"{what} lies in {spot['name']}, in the {holder['name']}."))
        if thing["kind"] in ("container", "nest", "cache", "statue", "remains") and "fact" in thing:
            facts.append(dict(kind="trap", room=room["id"], thing=thing["id"], text=f"T{name[1:]} {thing['fact']}."))
        for hold in thing["holds"]:
            if "treasure" in hold and thing["kind"] != "perilous":
                facts.append(dict(kind="holds", room=room["id"], thing=thing["id"], text=f"T{name[1:]} has {treasures.the(hold['treasure']['name'])}."))
    rng.shuffle(facts)
    return facts


def pack(room):
    return f"{room['name']} is held by {bag.listed([f['name'] for f in room['foes']])}."


def held(run, room):
    """Not every pack waits for the party: in some plots others have been there before."""
    return bool(room["foes"]) and room["id"] not in (run.get("lured"), *run.get("plot", {}).get("cleared", ()))


def sign(run, room):
    return SIGNS["emptied"] if room["foes"] and not held(run, room) else room["sign"]


def find(floor, key):
    return next(t for room in floor["rooms"].values() for t in room["things"] if t["id"] == key)


def tell(run, floor):
    """The next thing that is still worth knowing, and not about what lies before your feet."""
    for fact in floor["facts"][:]:
        room, kind = fact["room"], fact["kind"]
        thing = find(floor, fact["thing"]) if "thing" in fact else None
        if room == run["here"]:
            continue
        floor["facts"].remove(fact)
        if (thing and thing.get("done") or kind == "trap" and thing.get("known") or kind == "uncover" and room in run["opened"]
                or kind in ("pack", "weak") and not held(run, floor["rooms"][room]) or kind == "pack" and room in run["glimpsed"]):
            continue
        if kind == "trap":
            thing["known"] = True
        elif kind == "uncover":
            run["opened"].append(room)
        elif kind == "weak":
            run["weak"] = True
        elif kind == "pack":
            run["glimpsed"].append(room)
        run["known"].append(fact["text"])
        if thing:
            thing["notes"].append(fact["text"])
        return fact["text"]
    return show(run, floor)


def show(run, floor):
    """A look into the nearest room that nobody has seen, a guarded one before the others."""
    ways = {key: {d: to for d, to in room["exits"].items()} for key, room in floor["rooms"].items()}
    unseen = [r for k, r in floor["rooms"].items() if k not in run["seen"] and k not in run["glimpsed"] and r["kind"] != "secret"]
    if not unseen:
        return None
    room = min(unseen, key=lambda r: (not held(run, r), len(plots._path(ways, run["here"], r["id"]) or ways)))
    run["glimpsed"].append(room["id"])
    what = bag.listed(["the " + t["name"] for t in room["things"]])
    text = pack(room) if held(run, room) else f"{room['name']} stands empty. You can make out {what}."
    run["known"].append(text)
    return text


def unbar(floor, key):
    """Both sides of every bar in this room."""
    room = floor["rooms"][key]
    for way in list(room.pop("barred")):
        other = floor["rooms"][room["exits"][way]]
        if "barred" in other:
            other["barred"] = {d: k for d, k in other["barred"].items() if other["exits"][d] != key}


def wakes(thing):
    """A figure that gets up is a beast of stone, a little above the floor's own level."""
    level = thing["level"] + 2
    animal = "stone_monkey" if level >= foes.COST["stone_monkey"] else "ape"
    return dict(name=thing["name"], seed=sum(map(ord, thing["name"])), level=level, animal=animal, role="guard",
                build=dict(animal=animal, seed=7, cl=level, name=thing["name"]))
