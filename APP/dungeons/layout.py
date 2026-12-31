"""Build the walkable floor first. Drops, gates and hidden rooms are always optional."""
from collections import deque


FAMILIES = {
    "ring": "Two ways round a court.",
    "spine": "A long gallery with rooms off either side.",
    "spokes": "Four long roads meet at a crossroads.",
    "maze": "Twisting passages with blind turns and back doors.",
    "descent": "Switchback stairs and drops down the cliff.",
    "tower": "A stack of small courts around a stairwell.",
    "islands": "Separate groups of rooms joined by single bridges.",
    "twin": "Two long wings with a crossing at the far end.",
    "loop_of_loops": "Courts that share a corner with the next.",
    "great_hall": "A single great hall lined with suites.",
    "gauntlet": "A straight run with no way round.",
    "nest": "Close-packed cells around a heart.",
    "sunken": "Dry chambers joined only by tunnels below.",
    "spiral": "A coiling way with doors through the inner walls.",
}

DIRECTIONS = dict(E="East", S="South", W="West", N="North", U="Up", D="Down")
STEPS = dict(E=(1, 0, 0), S=(0, 1, 0), W=(-1, 0, 0), N=(0, -1, 0), U=(0, 0, 1), D=(0, 0, -1))


def make(rng, family, size):
    count = size - rng.randint(1, size // 4)
    cells = [(0, 0, 0)]
    index = {cells[0]: 0}
    links = [[]]

    def step(i, d):
        x, y, z = cells[i]
        dx, dy, dz = STEPS[d]
        return x + dx, y + dy, z + dz

    def join(i, j):
        links[i].append(j)
        links[j].append(i)

    def walk(i, path):
        for d in path:
            spot = step(i, d)
            if spot not in index:
                if len(cells) == count:
                    break
                index[spot] = len(cells)
                cells.append(spot)
                links.append([])
            j = index[spot]
            join(i, j)
            i = j
        return i

    if family == "gauntlet":
        walk(0, "E" * (count - 1))
    elif family == "ring":
        side = min(2, count // 4)
        w = rng.randint(side, count // 2 - side)
        h = count // 2 - w
        walk(0, "E"*w + "S"*h + "W"*w + "N"*h)
        if count % 2:
            walk(w + h, rng.choice("ES"))
    elif family == "spine":
        length = rng.randint(count // 2, count * 2 // 3)
        walk(0, "E" * length)
        for i, d in rng.sample([(i, d) for i in range(1, length) for d in "NS"], count - length - 1):
            walk(i, d)
    elif family in ("spokes", "great_hall"):
        arms = rng.sample(list("ESWN"), 4)
        for n, d in enumerate(arms):
            length = (count + 2 - n) // 4
            if family == "spokes":
                walk(0, d * length)
            else:
                # Suites widen into the space clockwise of their own doorway.
                side = "SWNE"["ESWN".index(d)]
                back = "NESW"["ESWN".index(d)]
                first = len(cells)
                walk(0, (d + side + d + back + d + side + d)[:length])
                if length >= 4:
                    join(first, first + 3)
    elif family in ("maze", "nest"):
        todo = deque([0])
        while len(cells) < count:
            i = todo[0] if family == "nest" else todo[-1]
            if family == "maze" and not rng.randrange(4):
                i = rng.choice(todo)
            free = [d for d in "ESWN" if step(i, d) not in index]
            if free:
                todo.append(walk(i, rng.choice(free)))
            else:
                todo.remove(i)
        if family == "nest":
            for i in range(count):
                for d in "ES":
                    j = index.get(step(i, d))
                    if j is not None and j not in links[i]:
                        join(i, j)
    elif family == "descent":
        limit = min(6, (count - 3) // 2)
        width = rng.randint(min(3, limit), limit)
        walk(0, ("E"*width + "D" + "W"*width + "D") * count)
    elif family == "tower":
        i = corner = 0
        while len(cells) < count:
            walk(i, ("ESWN" * 2)[corner:corner+4])
            if len(cells) < count:
                steps = 2 if count - len(cells) == 1 else rng.randint(1, 3)
                corner = (corner + steps) % 4
                i = walk(i + steps, "U")
    elif family == "sunken":
        while len(cells) < count:
            i = walk(len(cells)-1, "ED" + "E"*rng.randint(1, min(3, count - 4)) + "U")
            if len(cells) < count:
                walk(i, rng.choice("NS"))
                walk(i, "E")
    elif family == "twin":
        walk(0, "E"*((count-1)//2) + "S" + "W"*(count//2-1))
    elif family in ("islands", "loop_of_loops"):
        i = 0
        while len(cells) < count:
            w = rng.randint(1, 2) if count - len(cells) >= 7 else 1
            corner = len(cells) + w
            walk(i, "E"*w + "S" + "W"*w + "N")
            if len(cells) < count:
                i = corner if family == "loop_of_loops" else walk(corner - rng.randrange(2), "E")
    elif family == "spiral":
        i = 0
        n = 0
        while len(cells) < count:
            i = walk(i, "ESWN"[n % 4] * (1 + n // 2))
            n += 1

    # Measure along the permanent paths, before adding any shortcuts.
    depth, parent = {0: 0}, {}
    queue = [0]
    for i in queue:
        for j in links[i]:
            if j not in depth:
                depth[j], parent[j] = depth[i] + 1, i
                queue.append(j)
    end = queue[-1]
    pack = parent[end]
    ordinary = queue[:-1]

    for _ in range(size - count):
        spots = {}
        for i in ordinary:
            for d in "ESWN":
                spot = step(i, d)
                if spot not in index:
                    spots.setdefault(spot, []).append(i)
        cuts = [s for s, near in spots.items() if depth[near[-1]] - depth[near[0]] >= 2]
        cut = cuts and rng.randrange(2)
        spot = rng.choice(cuts if cut else list(spots))
        near = spots[spot]
        index[spot] = len(cells)
        cells.append(spot)
        links.append([])
        for i in (near[0], near[-1]) if cut else (rng.choice(near),):
            join(i, len(cells)-1)

    flip, turn = rng.choice([-1, 1]), rng.randrange(4)
    rooms = []
    for key, (x, y, z) in zip(rng.sample(range(1000, 10000), size), cells):
        x *= flip
        for _ in range(turn):
            x, y = -y, x
        rooms.append(dict(id=str(key), x=x, y=y, floor=z, exits={}, hidden=[]))
    if family == "great_hall":
        rooms[0]["great_hall"] = True

    def door(i, j):
        a, b = rooms[i], rooms[j]
        delta = tuple(b[k] - a[k] for k in ("x", "y", "floor"))
        direction = next(DIRECTIONS[d] for d, v in STEPS.items() if v == delta)
        a["exits"][direction] = b["id"]
        if max(i, j) >= count:
            a["hidden"].append(direction)
        return direction

    for i, neighbours in enumerate(links):
        for j in neighbours:
            door(i, j)

    # A drop has no return door. A latch opens from behind or from a third room.
    if family in ("descent", "tower", "maze", "twin", "spiral"):
        pairs = [(i, j) for i in ordinary for d in ("D" if family in ("descent", "tower") else "ESWN")
                 if (j := index.get(step(i, d))) in depth and j != end and j not in links[i]
                 and (d == "D" or depth[i] < depth[j])]
        limit = 1 if family == "twin" else 1 + count // 10
        for i, j in rng.sample(pairs, min(len(pairs), limit)):
            if cells[i][2] != cells[j][2]:
                rooms[i].setdefault("oneway", []).append(door(i, j))
            else:
                opener = j if rng.randrange(2) else rng.choice([k for k in ordinary if k not in (0, i, j)])
                for a, b in ((i, j), (j, i)):
                    d = door(a, b)
                    if a != opener:
                        rooms[a].setdefault("barred", {})[d] = rooms[opener]["id"]
    return rooms, count, end, pack
