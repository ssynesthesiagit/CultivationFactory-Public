"""One company per floor. Draw a different watch for each of its rooms."""
import json
from pathlib import Path
from random import Random

from combat import creatures
from creation import gun
from creatures import beast
from factory_authoring import path_access
from story import beasts, body, dao, mortal

DENIZENS = json.loads(Path(__file__).with_name("denizens.json").read_text())
BODIES = beast.ANIMALS | beast.SPIRITS | beast.GUN_WILDS
COST = {a: beasts._size(a) for a in beast.ANIMALS} | {a: beasts.BORN[b["pb"]][0] for a, b in beast.SPIRITS.items()}
COST.update({a: b["level"] for a, b in beast.GUN_WILDS.items()})
SPECIALISTS = {
    "healer": ["Life"],
    "guard": ["the Shield", "the Guardian", "Protection", "the Spear"],
    "archer": ["the Sniper", "the Barrage"],
}
# What the Gun have made of an ordinary animal on their mountains, and the sign of it.
NESTS = {"easy": [None, None, "bitten"], "standard": [None, "bitten", "nested", "riddled"],
         "hard": ["bitten", "nested", "riddled", "riddled"], "dire": ["bitten", "nested", "riddled", "hive"]}
WRONG = {"bitten": "One thing about {} is wrong.", "nested": "{} stands still, and the skin goes on moving.",
         "riddled": "{} has a wound that should have been the last one and does not mind.", "hive": "You hear {} long before you see anything."}


def company(rng, style, key, people=()):
    """This state belongs to one call of generate, never to the style."""
    folk = DENIZENS[key]
    sides = [folk]
    if "feud" in folk["formations"]:
        sides = rng.sample([DENIZENS[k] for k in style["denizens"] if k != key], 2)
    return dict(folk=folk, sides=sides, people=people, names=set(people), seen={}, formations=set(), signs=[])


def _levels(rng, style, band, level, count, role, over):
    # A side spends the sum of its levels, a pack on more bodies. But nobody stands
    # more than two levels above or below the dungeon, or in another realm: a realm
    # doubles every hit, and a room full of such foes falls to one blow. Where the
    # watch is at its hardest, its leader may stand over that edge by one level.
    realm = mortal.within(level)
    total, least, cap = level * count, max(realm[0], level - 2), min(realm[-1], level + 2)
    sizes = {"giant": 1, "duel": 1, "pair": 2, "pack": min(total // least, count + rng.randint(1, 2)),
             "chief": count, "watch": count, "healer": max(2, count), "archers": max(2, count),
             "tamer": max(2, count), "herd": max(2, count), "feud": min(total, max(2, count))}
    choices = [f for f in band["folk"]["formations"] if sizes[f] <= total <= sizes[f] * cap
               and (f != "archers" or total >= 2 * sizes[f])]
    if "giant" in choices:
        giants = _animals(style, band["folk"], "giant", True, total)
        if not set(giants).difference(band["seen"].get((), ())):
            choices.remove("giant")
    fresh = [f for f in choices if f not in band["formations"]] or choices
    preferred = {"lord": ("chief", "giant", "duel"), "hunters": ("pack", "tamer", "herd"),
                 "guard": ("archers", "healer"), "rivals": ("pair", "duel")}
    form = rng.choice([f for f in fresh if f in preferred.get(role, ())] or fresh)
    band["formations"].add(form)
    n = sizes[form]
    levels = []
    if form in ("chief", "tamer", "herd") and n > 1:
        levels.append(min(20, level + 2, realm[-1] + over, total - n + 1, total // n + 2))
        total -= levels[0]
        n -= 1
    share, extra = divmod(total, n)
    return form, [max(least, one) for one in levels + [share + (i < extra) for i in range(n)]]


def _animals(style, folk, form, first, level):
    pool = folk["animals"]
    if "mountain" in pool:
        pool = pool + [a for a, b in beast.GUN_WILDS.items() if b["mountain"] == style["mountain"]]
    if form == "herd" and first:
        pool = ["meat", "wolf", "lynx", "panther", "dire_wolf", "shadow_panther"]
    choices = [a for a in pool if a in BODIES]
    for a in beasts._living(style["land"], style["habitat"], BODIES):
        if (a in pool or "local" in pool or "spirits" in pool and a in beast.SPIRITS
                or "meat" in pool and beasts.kind(a)["eats"] == "m"):
            speed = creatures._speed(BODIES[a]["speed"])
            if not (speed["walking_ft"] <= 10 < speed.get("swimming_ft", 0)):
                choices.append(a)
    if form == "giant":
        choices = [a for a in choices if BODIES[a]["size"] in ("Large", "Huge", "Gargantuan")
                   and not a.startswith("swarm_")]
    return [a for a in choices if COST[a] <= level]


def _leader(templates, weights, animal, seed, level, lord):
    choices = {k: w for k, w in weights.items() if k is None or k in templates and (lord or k != "primordial")}
    form = Random(seed).choices(list(choices), choices.values())[0]
    if not form:
        return None, level
    # Price the extra Hit Dice as Story does, then rate the finished body.
    cl = level - beast.worth(beast.TEMPLATES[form])
    if cl <= COST[animal]:
        return None, level
    made = beast.build(animal, seed=seed, cl=cl, template=form)
    rating, _ = creatures._strength(made["body"], made["template"])
    return (form, cl) if rating <= level else (None, level)


def _job(form, i, n):
    if form == "healer":
        return "healer" if not i else "guard"
    if form == "archers":
        return "guard" if i < (n + 1) // 2 else "archer"
    if form == "tamer":
        return "tamer" if not i else "hunter"
    if form == "duel":
        return "duelist"
    return "leader" if not i else "follower"


def group(rng, style, denizens, level, difficulty, role, heroes=4):
    from . import DIFFICULTIES
    band = company(rng, style, denizens) if isinstance(denizens, str) else denizens
    _, _, pair, weights = DIFFICULTIES[difficulty]
    # Beasts come half as many again: they bite, and have no arts that do the work of three.
    pack = 2 if any(folk["ways"] for folk in band["sides"]) else 3
    count = max(1, (pair * heroes * pack + 4) // 8)
    form, levels = _levels(rng, style, band, level, count, role, difficulty in ("hard", "dire"))
    foes, row, names = [], (), set(band["people"])
    for i, cost in enumerate(levels):
        folk = band["sides"][i % len(band["sides"])]
        seed = rng.randrange(1 << 30)
        job = _job(form, i, len(levels))
        lord = role == "lord" and not i
        animal_slot = form in ("giant", "pack") or (i and form in ("tamer", "chief", "pair"))
        wild = not folk["ways"] or (folk["animals"] and animal_slot)
        if wild:
            options = _animals(style, folk, form, not i, cost)
        else:
            ways = SPECIALISTS.get(job, folk["ways"])
            options = ways + [a for a in ways if a in style["aspects"]]
        # A new leader first. If the leader has stood here before, change
        # who follows them at the first open place in the row.
        seen = band["seen"].setdefault(row, set())
        fresh = [k for k in options if k not in seen] or options
        pool = [k for k in fresh if k not in row] or fresh
        if wild and form == "giant":
            rng.shuffle(pool)
            pick = max(pool, key=COST.get)
        elif wild and "spirits" in folk["animals"] and not i:
            pick = rng.choice([a for a in pool if a in beast.SPIRITS] or pool)
        elif wild and "mountain" in folk["animals"]:
            pick = rng.choice([a for a in pool if a in beast.GUN_WILDS] or pool)
        else:
            pick = rng.choice(pool)
        seen.add(pick)
        row += (pick,)
        everyone = [n for group in style["denizens"] for n in DENIZENS[group]["names"]]
        # A name of this folk, else of any folk here, and only when all are borne a second bearer in another room.
        fresh = next(filter(None, ([n for n in own if n not in borne] for own, borne in
                                   ((folk["names"], band["names"]), (everyone, band["names"]), (everyone, names)))))
        name = style["lord"] if lord else rng.choice(fresh)
        band["names"].add(name)
        names.add(name)
        if wild:
            template, cl = None, cost
            if not i and pick in beast.ANIMALS and not beast.ANIMALS[pick]["kind"].startswith("Swarm"):
                templates = set(folk["templates"]).intersection(style["templates"])
                template, cl = _leader(templates, weights, pick, seed, cost, lord)
            name = f"{name} · {BODIES[pick]['name']}"
            nest = None
            if "mountain" in style and not template and pick not in beast.GUN_WILDS and not pick.startswith("swarm_"):
                nest = rng.choice([s for s in NESTS[difficulty] if not s or cl - gun.INDEX["stages"][s]["levels"] >= COST[pick]])
                cl -= gun.INDEX["stages"][nest]["levels"] if nest else 0
            build = dict(animal=pick, seed=seed, cl=cl if pick in beast.SPIRITS or COST[pick] < cl else 0)
            if nest:
                name += " · " + nest.title()
                build.update(gun=nest, mountain=style["mountain"])
            if template:
                name += " · " + beast.TEMPLATES[template]["name"]
                build["template"] = template
            build["name"] = name
            foes.append(dict(name=name, seed=seed, level=cost, animal=pick, build=build,
                             role="lord" if lord else "guard" if role == "lord" else "hunter"))
        else:
            rank = job.title() if job in SPECIALISTS else rng.choice(folk["ranks"])
            if not lord:
                name = f"{rank} {name}"
            if folk["paths"] == ["Gun"]:
                foes.append(dict(name=name, seed=seed, level=cost, aspect=None, subpath=pick, mountain=style["mountain"],
                                 path="Gun", role="lord" if lord else job))
                continue
            aspect = "Way of " + pick
            paths = [p for p in folk["paths"] if path_access.can_learn(dao.aspects()[aspect]["record"], [body._id(p)], taught=True)]
            foes.append(dict(name=name, seed=seed, level=cost, aspect=aspect,
                             path=rng.choice(paths), role="lord" if lord else job))
    if not band["signs"]:
        band["signs"] = rng.sample(band["folk"]["signs"], 4)
    line = band["signs"].pop()
    if form == "feud":
        left, right = band["sides"]
        for foe in foes[1::2]:
            foe["rival"] = True
        line += f" {left['name']} hold one side and {right['name']} hold the other."
    if layer := style.get("labyrinth"):
        from creatures.residents import place
        place(layer["part"], level, foes, band)
        if "court" in foes[0]:
            line = f"The {foes[0]['court']} wait at the doors."
    if template := foes[0].get("build", {}).get("template"):
        line += " " + beast.TEMPLATES[template]["sign"]
    if nests := [foe for foe in foes if "gun" in foe.get("build", ())]:
        worst = max(nests, key=lambda foe: list(WRONG).index(foe["build"]["gun"]))
        line += " " + WRONG[worst["build"]["gun"]].format(worst["name"].split(" · ")[0])
    if layer:
        from combat.divinity import inhabitant, signs
        for foe in foes:
            if foe["role"] == "companion":
                continue
            if "picture" in foe:
                clue = f"{foe['plan']} {foe['weakness']}" if "court" in foe else foe["description"]
                line += f" {foe['name']} — {foe['sign']}. {clue}"
                continue
            state = "Great" if foe["role"] == "lord" else "Grown" if foe["seed"] % 3 else "Turning"
            record = inhabitant(seed=foe["seed"], **({"state": state} | layer))
            foe.get("build", foe)["divinity"] = record
            foe["sign"] = signs(record)
            line += f" {foe['name']} — {foe['sign']}."
    return foes, line


def draft(rules, foe):
    from creation import core
    rng = Random(foe["seed"])
    path, aspect = foe["path"], foe["aspect"]
    choices = {"path": [body._id(path)]}
    if aspect:
        choices.update(aspect=[dao.aspects()[aspect]["record"]], method=[rng.choice(dao.suited(aspect, path))["id"]])
    if "mountain" in foe:
        choices.update({"clan_families": rng.sample([family for family in gun.INDEX["mountains"][foe["mountain"].lower()] if family in {row["group"] for row in gun.kinds(1)}], 2),
                        f"subpath:{body._id(path)}": ["tianxia.subpath.gun." + foe["subpath"]]})
    if foe["role"] == "archer":
        from factory_authoring import treasure_weapons
        choices["treasure_weapon"] = [rng.choice([row["item_id"] for row in treasure_weapons.chassis_options()
                                                 if "Ammunition" in row["properties"]])]
        choices["wielded"] = ["treasure_weapon"]
    made = core.fill(rules, dict(id=str(foe["seed"]), name=foe["name"], level=foe["level"],
                                 power="rival/boss" if foe["role"] == "lord" else "supporting", choices=choices), seed=foe["seed"])
    if "divinity" in foe:
        made["divinity"] = foe["divinity"]
    return made


def feud(rivals):
    if rivals:
        ids = sorted(rivals)
        return dict(teams={"team:factory": {"team:neutral": "ENEMY"}, "team:neutral": {"team:opponents": "ENEMY"}},
                    actors={a: dict.fromkeys(ids[i+1:], "ALLY") for i, a in enumerate(ids[:-1])})
