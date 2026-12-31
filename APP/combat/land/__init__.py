"""Makes a battle map: a short plan of a place (combat/land/plan.py) and a seed become a finished map document.

    make_map({"place": "gorge"}, 7)     what the plan leaves open, the dice decide

The same plan and seed always give the same map. The program does all placing and mends the map until it is fit for a
fight (combat/land/check.py)."""
from __future__ import annotations

import random

from ..tabletop import _slug
from .check import mend
from . import built, nature, squares, works
from .plan import dice
from .site import DATA, Site
from .smash import smashable

LAYOUTS = {name: getattr(kind, name) for kind, names in ((nature, "wild rock cave isles"), (built, "town market compound rooms deck hall fortress camp"),
                                                               (works, "tiers stage canals aisles ledges floors basin"), (squares, "ranks khan")) for name in names.split()}


def make_map(plan: dict, seed: int) -> dict:
    return build(plan, seed)[0]


def build(plan: dict, seed: int) -> tuple[dict, dict, list[str]]:
    """The map for a plan, how it does as a battlefield, and what is still wrong with it (nothing, as a rule)."""
    rng = random.Random(seed)
    plan = dice(rng, **plan)
    place = DATA["places"][plan["place"]]
    if not place.get("indoors") and place["patches"]:   # snow and rain change the ground and what grows on it
        place = {**place, **DATA["weather"].get(plan["weather"], {})}
    site = Site(plan, rng, place)
    if "chamber" in plan:
        chamber(site)
    else:
        LAYOUTS[place["layout"]](site)
    dark, indoors = place.get("dark"), place.get("indoors")
    doc = {
        "map_id": f"{_slug(plan['name'])}-{seed}", "display_name": plan["name"], "description": plan["description"], "natural_haze": plan["weather"] == "mist",
        "places": [name for name, on in (("indoors", indoors), ("settlement", place.get("settlement"))) if on],
        "width_squares": site.w, "height_squares": site.h, "background": {"style": site.floor, "seed": seed % 100000}, "display": {"grid_opacity": .12},
        "walls": site.walls, "objects": [{"id": i + 1, **row} for i, row in enumerate(site.objects)], "props": site.props, "features": site.features, "materials": site.materials,
        "roofs": {"enabled": not indoors, "regions": [*site.roofs, *({"x": x, "y": y, "enabled": False} for x, y in site.unroofed)]},
        "ambient": {"time_of_day": "underground" if dark else plan["time"] if plan["time"] != "underground" else "night", **({"weather": plan["weather"]} if plan["weather"] != "clear" and not (indoors or dark) else {})},
        "lights": site.lights if indoors or plan["time"] in ("dusk", "night") else [],
    }
    doc, report, wrong = mend(doc, site.starts, rng, place)
    return smashable(doc, site.starts), report, wrong


def chamber(site):
    """Draw the four edges and the intervening cliffs from the floor plan's polygon."""
    from .shapes import rectangle

    room = site.plan["chamber"]
    site.floor = room["ground"]
    w, h = site.w, site.h
    points = room["outline"]
    corners = [(0, 0), (w, 0), (w, h), (0, h)]
    edges = [[j for j, p in enumerate(points) if p[axis] == corner[axis]]
             for axis, corner in zip((1, 0, 1, 0), corners)]
    for i, direction in enumerate(("North", "East", "South", "West")):
        a, b = edges[i]
        start, end = points[a], points[b]
        last = edges[i-1][1]
        cut = points[last:a+1] if last < a else points[last:] + points[:a+1]
        site.cliff([corners[i], *cut])
        if direction in room["doors"]:
            dx, dy = ((1, 0), (0, 1), (-1, 0), (0, -1))[i]
            x, y = (w + dy*w)//2, (h - dx*h)//2
            site.wall([start, (x-2*dx, y-2*dy)], "rock_cliff")
            site.wall([(x+2*dx, y+2*dy), end], "rock_cliff")
        else:
            site.wall([start, end], "rock_cliff")

    for floor, terrain, *box in room.get("features", []):
        site.ground(floor, area=rectangle(*box), terrain=terrain)
    for x, y, u, v, ft in room.get("walls", []):
        if min(u-x, v-y) == 1:
            site.wall([(x+.5, y+.5), (u-.5, v-.5)], room["look"], ft)
        else:
            site.cliff(rectangle(x, y, u, v), ft, room["look"])
    for x, y in room.get("steps", []):
        site.put("stone_steps", x+.5, y+.5, rot=0)
    for kind, cells in (room["props"] if "props" in room else {"pillar": room["cover"]}).items():
        for x, y in cells:
            site.put(kind, x+.5, y+.5, rot=0, scale=.9)
    if room["hazards"]:
        hazard = DATA["hazards"][site.plan["hazard"]]
        for layer in ("terrain", "floor"):
            site.materials.append({"material": f"{layer}:{hazard[layer]}", "cells": room["hazards"]})
