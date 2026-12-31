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
    """Draw the same cut corners, doorways and squares the party saw on the floor plan."""
    room = site.plan["chamber"]
    site.floor = room["ground"]
    w, h = site.w, site.h
    points = room["outline"]
    for i, (direction, corner) in enumerate(zip(("North", "East", "South", "West"), ((0, 0), (w, 0), (w, h), (0, h)))):
        start, end = points[2*i:2*i+2]
        site.cliff([points[2*i-1], corner, start])
        if direction in room["doors"]:
            dx, dy = ((1, 0), (0, 1), (-1, 0), (0, -1))[i]
            x, y = (w + dy*w)//2, (h - dx*h)//2
            site.wall([start, (x-2*dx, y-2*dy)], "rock_cliff")
            site.wall([(x+2*dx, y+2*dy), end], "rock_cliff")
        else:
            site.wall([start, end], "rock_cliff")
    hazard = DATA["hazards"][site.plan["hazard"]]
    for x, y in room["cover"]:
        site.put("pillar", x+.5, y+.5, rot=0, scale=.8)
    for x, y in room["hazards"]:
        site.ground(hazard["floor"], area=[[x, y], [x+1, y], [x+1, y+1], [x, y+1]])
    site.materials.append({"material": f"terrain:{hazard['terrain']}", "cells": room["hazards"]})
