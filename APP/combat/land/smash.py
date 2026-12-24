"""Things on a finished map that can be smashed: a few of the props nearest the fighting become objects with hit points.

What has a wreck picture in the scene catalogue ("broken") and a kind in combat/rules/objects.json can break."""
from __future__ import annotations

import math

from ..object_rules import presets
from ..tabletop import PROPS, normalize_map
from .check import Study

EACH, ALL = 5, 14   # of one kind, and on one map


def kind_of(look):
    return next((name for name in (look["id"], *look.get("aka", ())) if name in presets()), None) if look.get("broken") else None


def squares(prop, look):
    """The squares nearest under a prop, turned to the grid: (x, y, width, length, rotation); None for a large thing that stands askew."""
    turn = prop["rot"] % 180
    askew = min(turn, 180 - turn, abs(90 - turn))
    w, l = max(1, round(look["w"])), max(1, round(look["h"]))
    if askew > 25 and w * l > 1:
        return None
    rotation = 90 if 45 < turn < 135 else 0
    wide, high = (l, w) if rotation else (w, l)
    return round(prop["x"] - wide / 2), round(prop["y"] - high / 2), w, l, rotation


def smashable(doc, starts):
    """Turn the breakable props nearest the line between the two sides into objects."""
    study, (a, b) = Study(doc), starts
    taken = study.fixed | study.deep | {tuple(c) for side in doc["starts"].values() for c in side} | {(o["x"], o["y"]) for o in doc["objects"]}
    far = lambda p: abs((b[0] - a[0]) * (a[1] - p["y"]) - (a[0] - p["x"]) * (b[1] - a[1])) / math.dist(a, b)
    count, gone = {}, set()
    for i, prop in sorted(enumerate(doc["props"]), key=lambda row: far(row[1])):
        look = PROPS[prop["id"]]
        kind = kind_of(look)
        spot = kind and squares(prop, look)
        if not spot or count.get(kind, 0) >= EACH:
            continue
        x, y, w, l, rotation = spot
        wide, high = (l, w) if rotation else (w, l)
        cells = {(x + u, y + v) for u in range(wide) for v in range(high)}
        if cells & taken or not all(0 <= u < study.w and 0 <= v < study.h for u, v in cells) or any(c in cells for k in study.stands if k != i for c in study.stands[k]):
            continue
        if look["sight"] == "blocks" and len(cells - study.stands[i]) > 1:   # it may close no way the map has
            continue
        count[kind], taken = count.get(kind, 0) + 1, taken | cells
        gone.add(i)
        doc["objects"].append({"id": len(doc["objects"]) + 1, "kind": kind, "x": x, "y": y, "rotation": rotation, "blocks": look["sight"] == "blocks",
                               **({"width_cells": w, "length_cells": l} if w * l > 1 else {})})
        if len(gone) == ALL:
            break
    return normalize_map({**doc, "props": [p for i, p in enumerate(doc["props"]) if i not in gone]})
