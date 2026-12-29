"""Pure spatial route ties shared by flight and movement_routes.safe_selector.

Only cost-optimal predecessor edges are considered. These queries change no
geometry, movement pricing, destination admission or ability safety priority.
"""


def horizontal_parents(start, predecessors, costs):
    """Keep the parents with the shortest horizontal projection once for all destinations."""
    steps, parents = {start: 0}, {}
    for cell in sorted(predecessors, key=costs.__getitem__):
        best, ties = None, []
        for p in predecessors[cell]:
            n = steps[p] + (p[:2] != cell[:2])
            if best is None or n < best:
                best, ties = n, [p]
            elif n == best:
                ties.append(p)
        steps[cell], parents[cell] = best, ties
    return parents


def projected_path(start, goal, horizontal):
    """Reverse cost-optimal path with the shortest horizontal projection.

    Among equally short projections, prefer parents nearest the start-goal
    line, continuing the horizontal heading, then stable coordinates. Integer
    cross products make ties deterministic. Vertical-only steps do not turn
    the projection. Explicit native route providers retain their priority.
    """
    dx, dy = goal[0] - start[0], goal[1] - start[1]
    chain, heading = [goal], None
    def rank(parent):
        direction = (cell[0] - parent[0], cell[1] - parent[1])
        cross = abs(dx * (parent[1] - start[1]) - dy * (parent[0] - start[0]))
        turn = bool(heading and direction != (0, 0) and direction != heading)
        return cross, turn, parent[1], parent[0], parent[2]
    while chain[-1] != start:
        cell = chain[-1]
        parents = horizontal[cell]
        parent = parents[0] if len(parents) == 1 else min(parents, key=rank)
        direction = (cell[0] - parent[0], cell[1] - parent[1])
        if direction != (0, 0):
            heading = direction
        chain.append(parent)
    return chain
