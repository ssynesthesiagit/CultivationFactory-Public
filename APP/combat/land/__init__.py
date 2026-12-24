"""Makes a battle map: a short plan of a place (combat/land/plan.py) and a seed become a finished map document.

    make_map("a foggy bamboo shrine by a river with a broken bridge", 7)
    make_map({"place": "gorge"}, 7)     what the plan leaves open, the dice decide

The same plan and seed always give the same map. The program does all placing and mends the map until it is fit for a
fight (combat/land/check.py)."""
from __future__ import annotations

import random

from ..tabletop import _slug
from .check import mend
from . import built, nature, works
from .plan import ask, dice
from .site import DATA, Site
from .smash import smashable

LAYOUTS = {name: getattr(kind, name) for kind, names in ((nature, "wild rock cave isles"), (built, "town compound rooms deck hall fortress camp"),
                                                               (works, "tiers stage canals aisles ledges floors")) for name in names.split()}


def make_map(wish: str | dict, seed: int) -> dict:
    return build(ask(wish) if isinstance(wish, str) else wish, seed)[0]


def build(plan: dict, seed: int) -> tuple[dict, dict, list[str]]:
    """The map for a plan, how it does as a battlefield, and what is still wrong with it (nothing, as a rule)."""
    rng = random.Random(seed)
    plan = dice(rng, **plan)
    place = DATA["places"][plan["place"]]
    if not place.get("indoors") and place["patches"]:   # snow and rain change the ground and what grows on it
        place = {**place, **DATA["weather"].get(plan["weather"], {})}
    site = Site(plan, rng, place)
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
