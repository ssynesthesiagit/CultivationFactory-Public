"""One floor for the storyteller and the practice table. Only fights need full sheets."""
import json
from pathlib import Path
from random import Random

from combat.land.site import DATA
from . import chambers, events, foes, plots
from . import layout as layouts
from .foes import draft

STYLES = {p.stem: json.loads(p.read_text()) for p in sorted(Path(__file__).with_name("styles").glob("*.json"))}
WRITTEN = tuple(STYLES)
PINS = ("plot", "layout", "lord", "denizens", "place")


def ground(place):
    data = DATA["places"][place]
    return data["bank"] if data["layout"] in ("deck", "isles") else next(iter(data["ground"]))


for key, theme in STYLES.items():
    if key.startswith("god_"):
        theme["plots"].append("slay_the_keeper")
    theme.setdefault("ground", ground(theme["places"][0]))


def discover(row, wish, seed, data_dir, **context):
    from .invent import invent, keep
    style = invent(row, wish, seed=seed, **context)
    style["ground"] = ground(style["place"])
    key = keep(style, data_dir=data_dir)
    STYLES[key] = style
    return key


# Like Story bouts (bets.pays), reckon a side by the sum of its levels: this many times the level against four heroes.
# One roll per pack. None keeps the ordinary leader. The rarest forms belong to keepers.
DIFFICULTIES = {
    "easy": ("Easy", "A light watch. An occasional Dire hunter.", 1, {None: 9, "dire": 1}),
    "standard": ("Standard", "Bands with Dire, Elder or rare Ancient leaders.", 2,
                 {None: 6, "dire": 3, "elder": 2, "ancient": 1}),
    "hard": ("Hard", "A stronger watch. Ancient and Desolate beasts lead the hunt, and a leader may stand one step into the realm above yours.", 3,
             {None: 3, "dire": 1, "elder": 2, "ancient": 4, "desolate": 4}),
    "dire": ("Dire", "A full war band. Even a Primordial beast can hold the last room, and leaders may stand one step into the realm above yours.", 4,
             {None: 1, "elder": 1, "ancient": 2, "desolate": 2, "ancient-desolate": 4, "sacred": 4, "imperial": 4, "primordial": 1}),
}


def generate(style, seed, level, size=10, difficulty="standard", plot="", layout="", lord="", denizens="", place="", *, heroes=4, challenges=events.OBSTACLES):
    rng = Random(f"{style}/{seed}")
    t = STYLES[style].copy()
    if style.startswith("god_"):
        t["labyrinth"] = {"part": style.removeprefix("god_").title()}
    # Draw every part even when pinned, so pinning the result replays the same floor.
    leader = rng.choice(t["lords"])
    if lord:
        leader = next(l for l in t["lords"] if l["name"] == lord)
    t.update(lord=leader["name"], aim=leader["aim"])
    if "labyrinth" in t:
        from creatures.residents import COUNTRIES
        ruler = COUNTRIES[t["labyrinth"]["part"]][0]
        if abs(ruler["level"] - level) <= 2:
            t["lord"] = ruler["name"]
    family = rng.choice(t["layouts"])
    company = rng.choice(t["denizens"])
    site = rng.choice(t["places"])
    family, company, site = layout or family, denizens or company, place or site
    if site != t["places"][0]:
        t["ground"] = ground(site)
    t["places"] = [site] + [p for p in t["places"] if p != site]
    # A numbered series deals every local objective once before reshuffling.
    if not plot and str(seed).isdecimal() and "situation" not in t:
        goals = list(t["plots"])
        series, index = divmod(int(seed), len(goals))
        Random(f"{style}/goals/{series}").shuffle(goals)
        plot = goals[index]
    if "situation" in t and not plot:
        story = dict(t["situation"], lord=t["lord"])
    else:
        story = plots.choose(rng, t, plot)
    # The two who speak for the job keep their names. Nobody who fights here bears them.
    free = [n for n in dict.fromkeys(story.pop("names_pool")) if all(n not in room for room in t["rooms"])]
    story["people"] = Random(f"{seed}/people").sample(free, 2)
    band = foes.company(rng, t, company, story["people"])
    rooms, count, end, pack = layouts.make(rng, family, size)
    end, pack = plots.deal(rng, story, rooms, count, end, pack)
    deck = rng.sample(t["rooms"], len(t["rooms"]))
    details = rng.sample(t["details"], len(t["details"]))
    prizes = rng.sample(t["finds"], size-count+2)
    for i, room in enumerate(rooms):
        prefix = ("", "Lower ", "Outer ", "Upper ")[i // len(deck)]
        room.update(name=prefix + deck[i % len(deck)], text=details[i % len(details)], foes=[], challenge=None,
                    clue="", requires=[], key_text="", stash="", find=prizes.pop() if i == end or i >= count else "")
        if room["kind"] in ("battle", "lord"):
            role = story["role"] if i == end else story["pack"]
            room["foes"], line = foes.group(rng, t, band, level, difficulty, role, heroes)
            if "court" in room["foes"][0]:
                room["name"] = room["foes"][0]["place"]
            room["text"] += " " + line
    rooms[pack]["text"] += " " + leader["sign"]
    ordinary = [r for r in rooms[:count] if r is not rooms[end]]
    rng.choice([r for r in ordinary if r["kind"] in ("challenge", "quiet", "rest")])["stash"] = prizes.pop()
    if size >= 10 and rng.randrange(2):
        secret = rng.choice(rooms[count:])
        pair = rng.sample(ordinary, 2)
        secret["requires"] = [r["id"] for r in pair]
        for r in pair:
            r.update(reveals=secret["id"], clue="A torn half of a passage plan. The other half cannot be far.")
    events.place(rng, t, level, rooms, challenges)
    for room in rooms:
        if room["challenge"] and (role := events.fight_role(room["challenge"])):
            room["watch"], _ = foes.group(rng, t, band, level, difficulty, role, heroes)
    dungeon = dict(style=style, seed=str(seed), level=level, size=size, difficulty=difficulty, title=t["name"],
                   about=t["about"], color=t["color"], look=t["look"],
                   layout=family, lord=t["lord"], aim=t["aim"], denizens=company, place=site, ground=t["ground"],
                   entrance=rooms[0]["id"], end=rooms[end]["id"], rooms={r["id"]: r for r in rooms})
    plots.shape(rng, story, dungeon)
    chambers.deal(rng, t, rooms)
    return dungeon
