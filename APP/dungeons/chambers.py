"""Grow the floor, the approaches to the fight and the traces of its occupants."""
import re
from math import cos, pi, sin

from combat.land.plan import dice
from combat.land.site import DATA, KINDS, battlefield
from combat.tabletop import PROPS, wall_cells


def _outline(rng, a, b, wild):
    """Cut from each side towards the next, leaving a landing at every door."""
    x, y = rng.randint(a//2, a-5), rng.randint(max(1, b//2-2), b-5)
    cuts = rng.choice([1, 2, 4])
    start = rng.randrange(4)
    curve = rng.randrange(4)
    points = []
    for i in range(4):
        if wild or curve == 0 or curve == 3 and (i-start) % 4 < 2:
            # Grow four lobes. Erode the cave wall independently at each bearing.
            n = 6 if wild else 4
            cut = [(x, 0)]
            for j in range(1, n):
                t = pi*j/(2*n)
                r = rng.uniform(.48, 1.08) if wild else 1
                u, v = max(.6, round(x*(1-r*sin(t)), 1)), max(.6, round(y*(1-r*cos(t)), 1))
                cut.append((min(u, cut[-1][0]), max(v, cut[-1][1])))
            cut.append((0, y))
        elif (i-start) % 4 < cuts:
            cut = [(x, 0), (x, y), (0, y)] if curve == 1 else [(x, 0), (0, y)]
        else:
            cut = [(2, 0), (0, 2)]
        points.extend([2*a-u if i in (1, 2) else u, 2*b-v if i >= 2 else v]
                      for u, v in cut[::1 if i % 2 else -1])
    return points[1:] + points[:1]


def _box(x, y, u, v):
    return {(i, j) for i in range(x, u) for j in range(y, v)}


# Furnish the work named on the door. A plot sign takes precedence over ordinary use.
FURNITURE = {word: prop for terms, prop in {
    "cell bars irons prison cage shackle": "iron_cage", "chant ritual shrine altar prayer": "stone_altar",
    "coffin tomb burial grave": "coffin", "forge kiln furnace": "anvil", "bed sleep": "bed",
    "desk book ledger ink": "writing_desk", "store cargo": "barrel_stack", "sword guard armour": "weapon_rack",
    "loom cloth silk thread yarn": "bench", "goods stock grain": "barrel_stack", "pit blade": "weapon_rack",
    "archives catalogue library shelf record": "writing_desk", "dock port boat": "anchor",
    "bell": "bell", "box chest lid": "chest", "wheel": "lever", "chain": "chains",
    "kitchen cook": "cook_pot", "bench": "bench", "hatch": "trapdoor",
}.items() for word in terms.split()}
WEAR = {"fallen": "fallen_beams", "flooded": "puddle", "burnt": "charred_beams",
        "overgrown": "moss_patch", "in use": "footprints"}


def deal(rng, style, rooms):
    # Resolve families first. A named site and a draw from its family can be the same place.
    sites = list(dict.fromkeys(rng.choice(KINDS.get(p, [p])) for p in style["places"]))
    rng.shuffle(sites)
    for room in rooms:
        plan = dict(name=room["name"], hazard=rng.choice(style["hazards"]))
        hall = room.get("great_hall")
        if sites and (hall or (room["kind"] != "lord" and not room.get("mark") and rng.randrange(3) == 0)):
            size = DATA["sizes"]["medium"] if hall else rng.choice([[32, 24], [36, 24], [32, 28]])
            site = sites.pop()
            room["plan"] = dice(rng, site, **battlefield(DATA["places"][site], size), **plan)
        else:
            room["plan"] = dict(plan, **_grow(rng, style, room))


def _grow(rng, style, room):
    lord = room["kind"] == "lord"
    site = style["places"][0]
    place = DATA["places"][site]
    ground = style["ground"]
    wild = place["layout"] in ("cave", "rock") or place["layout"] == "wild" and rng.randrange(2)
    a = rng.randint(17, 20) if lord else rng.randint(13, 16)
    b = rng.randint(11, 14) if lord else rng.randint(6 if a >= 16 else 9, 11)
    w, h = 2*a, 2*b
    outline = _outline(rng, a, b, wild)
    inside = wall_cells(dict(shape="area", points=outline), w, h) & _box(1, 1, w-1, h-1)
    floor, solid = inside.copy(), set()
    look = rng.choice(place["walls"])
    features, walls, steps, props, hazards = [], [], [], {}, set()
    ideas = []
    wear = rng.choice(list(WEAR))
    furniture = list(place.get("along") or place["rocks"] or place["litter"])
    words = re.findall(r"[a-z]+", (room.get("mark", "") + " " + room["name"]).lower())
    focus = next((FURNITURE[k] for k in words if k in FURNITURE), rng.choice(furniture))
    natural = place["layout"] in ("wild", "cave", "rock", "isles", "tiers")
    if place["layout"] == "deck":
        furniture = ["mast", "cargo_bales", "anchor", "barrel_stack", "capstan"]
    if natural:
        tall = rng.choice(list(place["trees"] or place["rocks"] or furniture))
    elif place.get("pillars"):
        tall = rng.choice(["dragon_pillar", "jade_dragon_pillar", "golden_statue"])
    else:
        tall = rng.choice(["crate_stack", "mast"] if place["layout"] == "deck" else ["crate_stack", "horse_statue"])
    stone = rng.choice(place.get("court") or place["floors"])
    light = rng.choice(["glowing_mushrooms", "crystals", "blue_spirit_lamp"] if place.get("dark")
                       else ["lantern_post", "stone_lantern", "brazier"] if not natural else ["fire_pit", "standing_torch"])

    def pave(material, terrain, *box):
        features.append([material, terrain, *box])
        cells = _box(*box)
        if terrain in ("WATER", "DROP"):
            floor.difference_update(cells)
        else:
            floor.update(inside & cells)

    def wall(x, y, u, v, ft):
        cells = inside & _box(x, y, u, v)
        if len(cells) >= 2:
            xs, ys = zip(*cells)
            walls.append([min(xs), min(ys), max(xs)+1, max(ys)+1, ft])
            solid.update(cells)

    # A working floor bordered by the original paving. Water and raised ground go on top.
    if place.get("court"):
        pave(stone if stone != ground else place["floors"][0], None, 2, 2, w-2, h-2)
    else:
        path = next(m for m in (place["road"], stone, "dark_wood", "wood_floor") if m != ground)
        pave(path, None, 0, b-1, w, b+1)
    # Divide the width between two deployment areas and the contested ground.
    reach = rng.randint(4, min(a-8, 7))
    l, r = a-reach, a+reach
    main = rng.choice(["crossing", "wall", "court", "court", "open", "open"]) if b >= 9 else "open"
    # The widest cut still needs room to turn onto both banks, even in a narrow cross.
    span = next(d for d in range(b-1, 0, -1) if all((x, y) in inside
                for x in (l-3, r+2) for y in (b-d, b+d-1)))
    approaches = []
    if main in ("crossing", "wall"):
        # The gaps in a rampart and the bridges over a cut use the same landings.
        n = rng.randint(1, min(3, (span-1)//3))
        width = rng.randint(6, 7) if n == 1 else rng.randint(3, 4)
        pitch = rng.randint(6, min(9, span-4)) if n == 3 else rng.randint(6, max(6, span-1))
        first = b - (pitch*(n-1)+width)//2 + rng.randint(-1, 1)
        gaps = [(y, y+width) for y in range(first, first+n*pitch, pitch)]
        if main == "wall":
            l = a + rng.choice([-1, 1])*rng.randint(3, min(4, reach))
            r = l + 1
            for y, v in zip([1] + [v for _, v in gaps], [y for y, _ in gaps] + [h-1]):
                wall(l, y, r, v, 12)
            ideas.append("split")
        else:
            water = style["habitat"] in ("sea", "water") or rng.randrange(2)
            material, terrain = ("deep_water", "WATER") if water else ("chasm", "DROP")
            islands = water and reach >= 5 and rng.randrange(2)
            ideas.append("islands" if islands else "bridge")
            pave(material, terrain, l, 0, r, h)
            pave(place["bridge"], None, a-2, 0, a+2, h)
            for y, v in gaps:
                pave(place["bridge"], None, l, y, r, v)
                if islands:
                    pave(stone, None, l+2, y-1, r-2, v+1)
        approaches = [(x, y, v) for y, v in gaps for x in (l-1, r)]
    elif main == "court":
        # A hollow, solid or raised centre. Its flanks leave two ways around.
        depth = max(2, min(5, span-4))
        top, bottom = b-rng.randint(2, depth), b+rng.randint(2, depth)
        kind = rng.choice(["ring", "dais", "flood", "balcony"])
        ideas.append(kind)
        if kind == "ring":
            # Enclose a furnished gallery with entrances at both ends.
            pave(place["floors"][0], None, l, top, r, bottom)
            for y in (top, bottom-1):
                wall(l, y, r, y+1, 10)
        elif kind == "dais":
            pave(stone, None, l, top, r, bottom)
            for x in (l, r-1):
                wall(x, top, x+1, bottom, 5)
            steps.extend([[a, top], [a, bottom-1]])
        elif kind == "flood":
            wear = "flooded"
            pave("stream", "DIFFICULT", l-1, top-2, r+1, bottom+2)
            pave("deep_water", "WATER", l, top, r, bottom)
        else:
            pave("chasm", "DROP", l, top, r, bottom)
            for y in (top-1, bottom):
                wall(l+1, y, r-1, y+1, 3)
        approaches = [(x, y, y+3) for x in (l-1, r) for y in (top-3, bottom)]
        margin = min(top, h-bottom)

    # Grow a gallery into the available headroom on one or both sides.
    if main == "open" or (main == "court" and margin >= 8 and rng.randrange(2)):
        side = rng.choice(["cells", "terraces", "rifts"])
        ideas.append(side)
        if side == "cells" and not wild:
            look = "iron_bars"
        for sign in rng.sample([-1, 1], rng.randint(1, 2)):
            edge = b + sign*(min(4, b-3) if main == "open" else b-margin+5)
            row = [x for x in range(2, w-8 if lord else w-2) if (x, edge) in floor]
            left, right = row[0], row[-1]
            if side == "terraces":
                for level, y in enumerate(range(edge, h-2 if sign > 0 else 1, sign*3)[:3], 1):
                    u, v = sorted((y, y+3*sign))
                    pave(stone if level % 2 else ground, None, left, max(1, u), right+1, min(h-1, v))
                    gap = a+rng.randint(-1, 1)
                    wall(left, y, gap-2, y+1, 4*level)
                    wall(gap+2, y, right+1, y+1, 4*level)
                    steps.append([gap, y])
            else:
                for x in range(left+1, right, rng.randint(4, 6)):
                    if abs(x-a) < 3:
                        continue
                    y, v = sorted((edge, 1 if sign < 0 else h-2))
                    if side == "cells":
                        wall(x, y, x+1, v+1, 10)
                    else:
                        end = edge-sign*rng.randint(1, 4)
                        hazards.update(_box(x, min(end, y), x+rng.randint(1, 2), max(end, v)+1))

    # A seat and its guards stand behind and either side of the keeper's start.
    if lord:
        pave(stone, None, w-8, b-4, w-1, b+4)
        steps.append([w-8, b])
        for y in (b-4, b+3):
            wall(w-7, y, w-2, y+1, 5)

    floor -= solid
    spare = floor - {(x+dx, y) for x, y in steps for dx in (-1, 0, 1)}

    def put(kind, x, y):
        prop = PROPS[kind]
        wide = max(prop["w"], prop["h"]) * .9 * .8 > 1
        if (x, y) in spare and (not wide or _box(x-1, y-1, x+2, y+2) <= floor):
            props.setdefault(kind, []).append([x, y])
            if wide:
                spare.difference_update(_box(x-1, y-1, x+2, y+2))
            else:
                spare.remove((x, y))

    centre = kind if main == "court" else main
    target = (a, b) if centre in ("dais", "ring") else (w-4, b-2)
    put(focus, *target)
    if lord:
        beast = any("animal" in f and f["role"] == "lord" for f in room.get("foes", []))
        put("nest" if beast else "throne", w-3, b+1)
    spacing = rng.randint(3, 6)
    if rng.randrange(3):
        posts = [(x, j) for x, y, v in approaches for j in (y-1, v)]
        if not posts:
            ideas.append("colonnade")
            posts = [(x, y) for x in range(rng.randint(4, 7), w-4, spacing) if abs(x-a) >= 3
                     for y in (rng.randint(2, b-3), rng.randint(b+2, h-3))]
        for x, y in rng.sample(posts, rng.randint(1, len(posts))):
            put(tall, x, y)
    # A work bay has a purpose, its own floor, and tools close to hand.
    litter = list(place["litter"])
    mats = list(place["patches"]) if natural and place["patches"] else place["floors"]
    damage = rng.choice([-1, 1])
    for sign in (-1, 1):
        for x in range(rng.randint(3, 5), w-2, rng.randint(5, 7)):
            edge = range(2, b-1) if sign < 0 else range(h-3, b, -1)
            y = next((j for j in edge if (x, j) in spare and (x, j-sign) in spare), None)
            if y is None:
                continue
            kit = DATA["clutter"][rng.choice(place["usual"]["clutter"])]
            tools = list(kit["table"])
            stand = rng.choice(kit["big"] if rng.randrange(2) else furniture)
            u, v = sorted((y+sign, y-2*sign))
            if _box(x-2, u, x+3, v+1) <= floor:
                pave(rng.choice(mats), None, x-2, u, x+3, v+1)
            put(stand, x, y)
            put(rng.choice(furniture), x+2, y)
            put(rng.choice(tools), x-2, y)
            put(rng.choice(tools), x-1, y-sign)
            put(rng.choice(litter), x+1, y-sign)
            put(light if rng.randrange(2) else rng.choice(furniture), x-2, y-2*sign)
            put(WEAR[wear] if (x-a)*damage > 0 else rng.choice(litter), x+1, y-2*sign)
    # Break the long central sight line, keeping the approaches offset.
    if centre in ("open", "ring", "balcony"):
        screen = next((k for k in furniture if PROPS[k]["sight"] == "blocks"), None)
        if not screen:
            screen = {"snow": "ice_pillar", "sand": "sandstone_pillar", "wood": "bamboo"}.get(
                style["habitat"], "karst_pillar" if natural else "crate_stack")
        for side in (-1, 1):
            x = a+side*(reach+1 if centre == "balcony" else 3)
            y = b+side*damage*2
            put(screen, x, y)
            put(furniture[0], x+side, y)
            put(light, x-side, y)
    # Mark only the visible thresholds. Leave the centre of each doorway clear.
    for direction, x, y, dx, dy in (("North", a, 1, 2, 0), ("South", a, h-2, 2, 0),
                                    ("West", 1, b, 0, 2), ("East", w-2, b, 0, 2)):
        if direction in room["exits"] and direction not in room["hidden"]:
            for side in (-1, 1):
                put(light, x+side*dx, y+side*dy)
    x, y, v = rng.choice(approaches or [(a, b-2, b+2)])
    put(WEAR[wear], x, y)
    if not hazards:
        hazards = _box(x-1, y, x+2, min(y+3, v))
    hazards.intersection_update(floor)
    hazards.difference_update(tuple(p) for cells in props.values() for p in cells)
    hazards.difference_update(map(tuple, steps))
    chamber = dict(form=" + ".join(ideas), wear=wear, outline=outline,
                   doors=[d for d in room["exits"] if d not in room["hidden"]],
                   ground=ground, props=props, walls=walls, look=look,
                   steps=steps, features=features, hazards=[list(c) for c in sorted(hazards)])
    return dict(place=site, size=[w, h], chamber=chamber)
