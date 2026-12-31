"""Tabletop support for human-played combat (a MapTool/Roll20-style local table).

Four pieces, all owner-editable data on disk:

* Maps (``<data>/combat_maps/<map_id>.json``): grid size, background image, display
  settings, starting spots per team, and walls drawn as vector shapes (rectangle,
  circle, freeform line).  Walls are rasterised into grid cells for the rules engine:
  ``sight_and_movement`` walls become BLOCKED cells, ``sight`` walls become
  SIGHT_BLOCKED cells (block line of sight, can be walked through).  The browser
  draws the vectors; the engine and the fog of war use the same cells, so what a
  token can see is exactly what it can target.
* A light event stream read from a match's journal (events, readable feed lines and
  the dice each roll used) so the table can animate rolls without re-reading history.
* Action buttons for a character, generated from its compiled combat bundle and its
  sheet, plus the owner's custom buttons and combos (``<data>/tabletop_buttons``).
  Schema: ``docs/tabletop/BUTTON_SCHEMA.md``.
* A compact sheet summary for the pop-out character sheet.
"""

from __future__ import annotations

import hashlib
import fcntl
import json
import math
import os
import re
import tempfile
import threading
from .limits import MAX_FIGHTERS_PER_SIDE
from .map_openings import placed_wall_cells
import path_keys
from creatures import beast, peoples
from rule_files import rule_json
from .roof_settings import normalize_roofs
from .map_heights import wall_height_ft, scenery_span
from .scenery_sight import bamboo_groups, bamboo_culms, tree_trunks, plant_segments, terrain_blocks_sight, terrain_occluder
from .roof_coverage import roof_cells
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable

# The history feed reads a match's journal incrementally (combat/journal_feed.py):
# the table asks for the events after the sequence it already holds, so a poll
# costs the records appended since, not the whole fight.
from .effect_rows import walk_effects
from .journal_feed import HIDDEN_LOG_EVENT_TYPES, journal_since
from .prepared_actions import READY_TEXT

MAP_SCHEMA = "TianxiaTabletopMap.v1"
BUTTONS_SCHEMA = "TianxiaSheetButtons.v1"
MAP_PREFIX = "battlefield:map."
MAP_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
WALL_SHAPES = ("rect", "circle", "line", "area")
WALL_BLOCKS = ("sight_and_movement", "sight")


def occluder_mode(row: dict, default: str = 'cell') -> str:
    """Map-authored sight geometry, independent of movement/obscurement."""
    mode = row.get('occluder', default)
    if mode not in {'cell', 'centerline'}:
        raise TabletopError('MAP_OCCLUDER_INVALID', 'Sight blocking must use a whole square or two crossing centre lines.')
    return mode


def wall_sight_class(wall: dict) -> str:
    """What a drawn wall is for sight: 'wall' or 'object'.

    A filled circle is a round object standing on the floor -- a boulder, pillar, brazier or well -- and is
    drawn as one (static/scene/map.js). It keeps every movement cell but
    blocks sight through the shared centre plus, so its rock stays readable. Every other wall,
    round or not, keeps its footprint; an authored ``occluder: 'cell'`` or ``sight_class: 'wall'`` says so
    explicitly (a round tower). This resolved field is what the table and the editor read; neither looks at shape,
    name or description text.
    """
    authored = wall.get('sight_class')
    if authored in {'wall', 'object'}:
        return authored
    if wall.get('occluder') == 'cell':
        return 'wall'
    return 'object' if wall.get('shape') == 'circle' and wall.get('filled', True) else 'wall'


GRID_LIMITS = {"width": (6, 80), "height": (6, 60)}
ASSET_TYPES = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp"}
MAX_ASSET_BYTES = 12 * 1024 * 1024
# What a map may be made of: the pictures the table can paint (static/scene/catalog.json, written by tools/scene).
SCENE = json.loads((Path(__file__).resolve().parents[1] / "static" / "scene" / "catalog.json").read_text(encoding="utf-8"))


def _scene_rows(kind: str) -> dict[str, dict[str, Any]]:
    """Every name a picture goes by, its own id last so that an id always means itself."""
    rows = SCENE[kind]
    return {**{name: row for row in rows for name in row.get("aka", ())}, **{row["id"]: row for row in rows}}


GROUNDS, PROPS, WALLS = _scene_rows("ground"), _scene_rows("props"), _scene_rows("walls")
BACKGROUND_STYLES, WALL_LOOKS = tuple(GROUNDS), tuple(WALLS)
MAX_WALLS = 400
MAX_POINTS = 2000
TREE_LOOKS = tuple(name for name, row in PROPS.items() if row["kind"] in ("tree", "bamboo"))
TERRAIN_LOOKS = (*PROPS, *GROUNDS)
MAX_PROPS = 1500
TERRAIN_TYPES = ("SIMPLE_COVER", "QI_HAZARD", "DIFFICULT", "WATER", "DROP")
DROP_FT = 30  # how far one falls where there is no ground (a gorge, the open air beside a floating isle)
MAX_FEATURES = 120
FEATURE_LINES = 16  # feature_coverage measures each square on this many horizontal lines
MAX_OBJECTS = 200
NUDGE_LIMIT = 40  # hundredths of a square an object may be nudged from its arranged spot


def arena_picker_name(arena: dict[str, Any]) -> str:
    """Display an arena's authored name without changing its saved document."""
    return str(arena.get("display_name") or arena["stable_id"])


def arena_picker_order(arena: dict[str, Any]) -> tuple[int, str]:
    """Map-authored picker order, then other arenas; saved geometry is untouched."""
    key = str(arena.get("stable_id") or arena.get("arena_id") or "")
    return (_whole(arena.get("picker_order"), 1000, 2, 999), key)

SKILLS = (
    ("Acrobatics", "DEX"), ("Animal Handling", "WIS"), ("Arcana", "INT"), ("Athletics", "STR"),
    ("Deception", "CHA"), ("History", "INT"), ("Insight", "WIS"), ("Intimidation", "CHA"),
    ("Investigation", "INT"), ("Medicine", "WIS"), ("Nature", "INT"), ("Perception", "WIS"),
    ("Performance", "CHA"), ("Persuasion", "CHA"), ("Religion", "INT"), ("Sleight of Hand", "DEX"),
    ("Stealth", "DEX"), ("Survival", "WIS"),
)
ABILITIES = ("STR", "DEX", "CON", "INT", "WIS", "CHA")
ABILITY_NAMES = {"STR": "Strength", "DEX": "Dexterity", "CON": "Constitution", "INT": "Intelligence", "WIS": "Wisdom", "CHA": "Charisma"}


class TabletopError(ValueError):
    """A request the tabletop cannot honour; ``code`` is stable for the UI."""

    def __init__(self, code: str, message: str, status_code: int = 400):
        super().__init__(message)
        self.code = code
        self.status_code = status_code


def _atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(data)
        os.replace(temp, path)
    except BaseException:
        Path(temp).unlink(missing_ok=True)
        raise


def _slug(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")[:48]
    return slug or "map"


# ---------------------------------------------------------------- maps
def _point(value: Any, width: int, height: int) -> list[float]:
    try:
        x, y = float(value[0]), float(value[1])
    except (TypeError, ValueError, IndexError, KeyError):
        raise TabletopError("MAP_WALL_INVALID", "A wall point must be [x, y] in squares.")
    if not (math.isfinite(x) and math.isfinite(y)):
        raise TabletopError("MAP_WALL_INVALID", "A wall point must be a finite number.")
    return [round(min(max(x, 0.0), float(width)), 3), round(min(max(y, 0.0), float(height)), 3)]


def _seed(value: Any) -> int:
    try:
        return int(value) % 2_147_483_647 or 1
    except (TypeError, ValueError):
        return 1


def normalize_map(document: dict[str, Any]) -> dict[str, Any]:
    """Validate and clamp an owner map; raises TabletopError with a readable message."""
    if not isinstance(document, dict):
        raise TabletopError("MAP_INVALID", "A map must be a JSON object.")
    name = str(document.get("display_name") or "").strip()[:120] or "Untitled map"
    map_id = str(document.get("map_id") or _slug(name))
    if not MAP_ID_RE.match(map_id):
        raise TabletopError("MAP_ID_INVALID", "Map ids use lower-case letters, digits, '-' and '_' (up to 64).")
    try:
        width = int(document.get("width_squares") or 20)
        height = int(document.get("height_squares") or 14)
    except (TypeError, ValueError):
        raise TabletopError("MAP_SIZE_INVALID", "Grid width and height must be whole numbers of squares.")
    low, high = GRID_LIMITS["width"]
    if not low <= width <= high:
        raise TabletopError("MAP_SIZE_INVALID", f"Grid width must be {low}–{high} squares.")
    low, high = GRID_LIMITS["height"]
    if not low <= height <= high:
        raise TabletopError("MAP_SIZE_INVALID", f"Grid height must be {low}–{high} squares.")
    walls: list[dict[str, Any]] = []
    points_total = 0
    props, standing = _props(document.get("props"), width, height)
    own = lambda key: [row for row in document.get(key) or [] if not (isinstance(row, dict) and row.get("from_props"))]
    for index, wall in enumerate([*own("walls"), *standing["walls"]]):
        if not isinstance(wall, dict):
            raise TabletopError("MAP_WALL_INVALID", "Each wall must be an object.")
        shape = str(wall.get("shape") or "")
        if shape not in WALL_SHAPES:
            raise TabletopError("MAP_WALL_INVALID", f"Wall shape must be one of {', '.join(WALL_SHAPES)}.")
        blocks = str(wall.get("blocks") or "sight_and_movement")
        if blocks not in WALL_BLOCKS:
            raise TabletopError("MAP_WALL_INVALID", "A wall blocks 'sight_and_movement' or 'sight'.")
        points = [_point(value, width, height) for value in wall.get("points") or []]
        if len(points) < (3 if shape == "area" else 2) or (shape in ("rect", "circle") and len(points) != 2):
            raise TabletopError("MAP_WALL_INVALID", "Rectangles and circles take two points; lines take two or more, outlines three.")
        points_total += len(points)
        walls.append({"id": str(wall.get("id") or f"wall-{index + 1}")[:40], "shape": shape, "points": points,
                      "filled": bool(wall.get("filled", shape != "line")), "blocks": blocks})
        if wall.get("material"):
            from .terrain_materials import material_tag
            walls[-1]["material"] = material_tag(wall["material"])
        if wall.get("look") in WALL_LOOKS:
            walls[-1]["look"] = wall["look"]
        if wall.get("from_props"):
            walls[-1]["from_props"] = True
        # One place resolves what every wall is for sight. A round object standing on the floor (a filled circle)
        # keeps its movement cells but is seen through the shared centre plus; a wall, round or not, keeps its
        # footprint. The resolved kind and occluder are explicit in the payload: clients and the editor read them
        # and never infer either from the shape, the name or a look.
        resolved = {**walls[-1], **{key: wall[key] for key in ('occluder', 'sight_class') if key in wall}}
        walls[-1]['sight_class'] = wall_sight_class(resolved)
        walls[-1]['occluder'] = occluder_mode(wall, 'centerline' if walls[-1]['sight_class'] == 'object' else 'cell')
        if isinstance(wall.get("kind"), str):
            walls[-1]["kind"] = wall["kind"][:40]
        if 'handholds' in wall:
            if type(wall['handholds']) is not bool:
                raise TabletopError('MAP_WALL_INVALID', 'Wall handholds must be true or false.')
            walls[-1]['handholds'] = wall['handholds']
        if "storeys" in wall:
            if type(wall["storeys"]) is not int or wall["storeys"] < 1:
                raise TabletopError("MAP_WALL_INVALID", "Building storeys must be a whole number, one or more.")
            walls[-1]["storeys"] = wall["storeys"]
        height_ft = wall_height_ft(wall)
        if type(height_ft) is not int or height_ft < 0:
            raise TabletopError("MAP_WALL_INVALID", "Wall height must be a whole number of feet, zero or more.")
        walls[-1]["height_ft"] = height_ft
    if len(walls) > MAX_WALLS or points_total > MAX_POINTS:
        raise TabletopError("MAP_TOO_COMPLEX", f"A map holds at most {MAX_WALLS} walls and {MAX_POINTS} points.")
    background = document.get("background") or {}
    asset = background.get("asset")
    if asset is not None and not re.match(r"^[0-9a-f]{64}\.(png|jpg|webp)$", str(asset)):
        raise TabletopError("MAP_BACKGROUND_INVALID", "The background must be an uploaded image.")
    display = document.get("display") or {}

    def _unit(value: Any, default: float) -> float:
        try:
            return round(min(max(float(value), 0.0), 1.0), 3)
        except (TypeError, ValueError):
            return default

    # Ground drawn as shapes: each feature expands here into ordinary floor and terrain cell rows,
    # marked from_features, and everything after this reads cells only. Rows marked so are dropped from the input and
    # made again, so a saved map round-trips unchanged.
    features = _features(document.get("features"), width, height)
    covered = feature_coverage(features, width, height)
    feature_rows = sorted((layer, kind, [list(cell) for cell in sorted(cells)])
                          for (layer, kind), cells in covered.items() if layer != "feature")
    starts: dict[str, list[list[int]]] = {}
    for team in ("team1", "team2"):
        spots = []
        for value in (document.get("starts") or {}).get(team) or []:
            x, y = _point(value, width - 1, height - 1)
            spots.append([int(x), int(y)])
        starts[team] = spots[:12]
    terrain = []
    for region in [*(row for row in own("terrain") if not row.get("from_features")), *standing["terrain"],
                   *({"type": kind, "cells": cells, "from_features": True} for layer, kind, cells in feature_rows
                     if layer == "terrain")]:
        kind = str(region.get("type") or "")
        if kind not in TERRAIN_TYPES:
            continue
        cells = sorted({(int(c[0]), int(c[1])) for c in region.get("cells") or [] if 0 <= int(c[0]) < width and 0 <= int(c[1]) < height})
        if cells:
            normalized = {"type": kind, "cells": [list(cell) for cell in cells]}
            if region.get("from_features"):
                normalized["from_features"] = True
            if region.get("from_props"):
                normalized["from_props"] = True
            from .terrain_materials import material_tag
            if region.get('material'):
                normalized['material'] = material_tag(region['material'])
            if region.get('sealed'):
                normalized['sealed'] = True
            look = region.get("look")
            if isinstance(look, str) and look in TERRAIN_LOOKS:
                normalized["look"] = look
                if region.get("rotation") in (90, 180, 270):
                    normalized["rotation"] = region["rotation"]
            normalized.update(_scenery_span({**normalized, **{key: region[key]
                for key in ("height_ft", "base_altitude_ft") if key in region}}, "terrain"))
            terrain.append(normalized)
    materials = _materials([*(row for row in document.get("materials") or [] if not (isinstance(row, dict) and row.get("from_features"))),
                            *({"material": "floor:" + kind, "cells": cells, "from_features": True}
                              for layer, kind, cells in feature_rows if layer == "floor")], width, height)
    catch_dc = document.get('catch_dc')
    if catch_dc is not None and (type(catch_dc) is not int or catch_dc < 0):
        raise TabletopError('MAP_CATCH_DC_INVALID', 'Catch difficulty must be a nonnegative integer.')
    try:
        roofs = normalize_roofs(document.get("roofs"), width, height)
    except ValueError as error:
        raise TabletopError("MAP_ROOF_INVALID", str(error)) from error
    numbers = document.get("terrain_numbers") or {}
    # Trees: a trunk of one square, or two by two for a great tree, inside the map.
    trees = []
    for value in [*own("trees"), *standing["trees"]]:
        if not isinstance(value, dict):
            continue
        try:
            x, y = int(value.get("x")), int(value.get("y"))
        except (TypeError, ValueError):
            continue
        size = 2 if value.get("size") == 2 else 1
        if 0 <= x and 0 <= y and x + size <= width and y + size <= height:
            trees.append({"x": x, "y": y, "size": size, "seed": _seed(value.get("seed"))})
            if value.get("look") in TREE_LOOKS and value.get("look") != "broadleaf":
                trees[-1]["look"] = value["look"]
            if value.get("from_props"):
                trees[-1]["from_props"] = True
            trees[-1]['occluder'] = occluder_mode(value, 'centerline')
            trees[-1].update(_scenery_span({**trees[-1], **{key: value[key]
                for key in ("height_ft", "base_altitude_ft") if key in value}}, "tree"))
    objects = _objects(document.get("objects"), width, height)
    from .observer_information import normalize_world_sources
    try:
        world_sources = normalize_world_sources(document.get('world_sources'), width, height)
    except ValueError as exc:
        raise TabletopError('MAP_WORLD_SOURCE_INVALID', str(exc)) from exc
    from .resonance import normalize_media
    try:
        resonant_media = normalize_media(document.get('resonant_media', []), width, height)
    except ValueError as exc:
        raise TabletopError('MAP_RESONANCE_INVALID', str(exc)) from exc
    return {
        "schema": MAP_SCHEMA,
        **({'catch_dc': catch_dc} if catch_dc is not None else {}),
        "map_id": map_id,
        "display_name": name,
        **({"description": str(document["description"]).strip()[:1000]} if document.get("description") else {}),
        **({"picker_order": _whole(document["picker_order"], 1000, 2, 999)} if "picker_order" in document else {}),
        "natural_haze": document.get("natural_haze") is True,
        # What kind of place it is, for rules that ask: "indoors" (or underground), "settlement" (town, market or ruin).
        **({"places": list(document["places"])} if document.get("places") else {}),
        "width_squares": width,
        "height_squares": height,
        "square_size_ft": 5,
        "background": {"asset": asset, "opacity": _unit(background.get("opacity"), 1.0),
                       "fit": "stretch" if background.get("fit") == "stretch" else "cover",
                       "style": background.get("style") if background.get("style") in BACKGROUND_STYLES else "flagstone",
                       "seed": _seed(background.get("seed"))},
        "display": {"grid_opacity": _unit(display.get("grid_opacity"), 0.35),
                    # the editor's preview toggle is part of the saved map, so reopening it keeps the setting
                    "run_ambient": display.get("run_ambient") is True},
        "walls": walls,
        # A tree's trunk blocks movement and sight like a wall square; its canopy is only the look.
        "trees": trees,
        # Things that stand or lie on the map, anywhere in a square. What one does is said once, in the catalog, and is
        # expanded above into trees, walls and cover marked from_props.
        **({"props": props} if props else {}),
        "starts": starts,
        "terrain": terrain,
        **({'resonant_media': resonant_media} if resonant_media else {}),
        # Materials painted onto squares:
        # a floor texture (look only) and a named terrain (look and rules in a fight: combat/zones.py map_zones),
        # at most one of each per square; the map's own save DC and Proficiency Bonus for its terrain (it has no creator).
        "materials": materials,
        **({"features": features} if features else {}),
        **({"roofs": roofs} if roofs else {}),
        # Light on the map (docs/specs/LIGHTING_SPEC.md §3, §7.3): the ambient section, painted ambient regions
        # and placed sources. These keys appear only when the map declares them, so a map saved before lighting existed
        # carries no light data and every square it has stays Bright, exactly as it played.
        **normalize_lighting(document, width, height),
        "terrain_numbers": {"save_dc": _whole(numbers.get("save_dc"), 13, 5, 30), "pb": _whole(numbers.get("pb"), 2, 2, 9)},
        # Destructible objects and structures placed on squares: a preset kind (door, gate, crate, ...)
        # and any of the numbers the placement may override; combat/object_rules.py says what each becomes in a fight.
        "objects": objects,
        **({"world_sources": world_sources} if world_sources else {}),
    }


MAX_MAP_LIGHTS = 240
MAX_AMBIENT_REGIONS = 400


def normalize_lighting(document: dict[str, Any], width: int, height: int) -> dict[str, Any]:
    """The map's light section, validated (docs/specs/LIGHTING_SPEC.md §3, §7.3).

    Returns only the keys the map declares -- ambient, lights, ambient_regions -- so a map with no light data stays
    exactly as it was and every square on it answers Bright (combat/lighting.py).

    Strict on purpose: this is authored data, and the editor must refuse a light it cannot mean rather than quietly
    draw it wrong (§7.3 "a source with bright_ft > dim_ft is refused with a message"). Engine defaults stay elsewhere.
    """
    from .lighting import LEVELS, TIME_OF_DAY, radii

    def bad(message: str) -> TabletopError:
        return TabletopError("MAP_LIGHT_INVALID", message)

    def level_of(value: Any, where: str) -> int:
        if type(value) is int and value in (2, 1, 0):
            return value
        if isinstance(value, str) and value.strip().lower() in LEVELS:
            return LEVELS[value.strip().lower()]
        raise bad(f"{where} is a light level: bright, dim or dark.")

    def feet_of(value: Any, where: str) -> int | None:
        if value is None:
            return None
        if type(value) is not int or value < 0:
            raise bad(f"{where} is whole feet, 0 or more.")
        return value

    out: dict[str, Any] = {}
    ambient = document.get("ambient")
    if ambient is not None:
        if not isinstance(ambient, dict):
            raise bad("The map's ambient light must be an object.")
        time_of_day = str(ambient.get("time_of_day") or "day").strip().lower()
        if time_of_day not in TIME_OF_DAY:
            raise bad(f"Time of day is one of {', '.join(TIME_OF_DAY)}.")
        row = {"time_of_day": time_of_day,
               "level": level_of(ambient["level"], "The ambient level") if ambient.get("level") is not None
               else TIME_OF_DAY[time_of_day]}
        if ambient.get("indoor_level") is not None:
            row["indoor_level"] = level_of(ambient["indoor_level"], "The indoor level")
        if ambient.get("weather"):   # rain, snow or mist, drawn over the map
            row["weather"] = ambient["weather"]
        out["ambient"] = row
    regions: list[dict[str, Any]] = []
    for index, region in enumerate(document.get("ambient_regions") or []):
        if not isinstance(region, dict):
            raise bad("Each ambient region must be an object.")
        if len(regions) >= MAX_AMBIENT_REGIONS:
            raise bad(f"A map holds at most {MAX_AMBIENT_REGIONS} ambient regions.")
        cells = []
        for value in region.get("cells") or ():
            try:
                x, y = int(value[0]), int(value[1])
            except (TypeError, ValueError, IndexError, KeyError):
                raise bad("An ambient region's cells are pairs of squares.") from None
            if not (0 <= x < width and 0 <= y < height):
                raise bad("An ambient region covers squares of the map.")
            cells.append([x, y])
        if not cells:
            raise bad("An ambient region covers at least one square.")
        regions.append({"id": str(region.get("id") or f"ambient-{index + 1}")[:40],
                        "name": str(region.get("name") or "Ambient light").strip()[:60],
                        "level": level_of(region.get("level"), "An ambient region's level"),
                        "cells": cells})
    if regions:
        out["ambient_regions"] = regions
    lights: list[dict[str, Any]] = []
    for index, light in enumerate(document.get("lights") or []):
        if not isinstance(light, dict):
            raise bad("Each light must be an object.")
        if len(lights) >= MAX_MAP_LIGHTS:
            raise bad(f"A map holds at most {MAX_MAP_LIGHTS} lights.")
        try:
            x, y = int(light.get("x")), int(light.get("y"))
        except (TypeError, ValueError):
            raise bad("A light sits on one square of the map.") from None
        if not (0 <= x < width and 0 <= y < height):
            raise bad("A light sits on one square of the map.")
        bright = feet_of(light.get("bright_ft"), "A light's bright radius")
        dim = feet_of(light.get("dim_ft"), "A light's dim radius")
        if bright is not None and dim is not None and dim < bright:
            raise bad("A light's dim edge must reach at least as far as its bright edge.")
        stored_bright, stored_dim = radii(light)
        if stored_bright <= 0 and stored_dim <= 0:
            raise bad("A light needs a range: a bright range, a dim range, or both.")
        row = {"id": str(light.get("id") or f"light-{index + 1}")[:40],
               "name": str(light.get("name") or "Light").strip()[:60], "x": x, "y": y,
               "bright_ft": stored_bright, "dim_ft": stored_dim, "magical": light.get("magical") is True,
               "lit": light.get("lit") is not False}
        if isinstance(light.get("color"), str) and light["color"].strip():
            row["color"] = light["color"].strip()[:20]
        lights.append(row)
    if lights:
        out["lights"] = lights
    return out


def _whole(value: Any, default: int, low: int, high: int) -> int:
    try:
        return max(low, min(high, int(value)))
    except (TypeError, ValueError):
        return default


def _props(rows: Any, width: int, height: int) -> tuple[list[dict[str, Any]], dict[str, list[dict[str, Any]]]]:
    """The props of a map, and what they do there: a trunk stands like a planted tree, a tall solid thing like a round
    wall, a low one gives cover on the squares it lies on and never hides what is behind it (cover of 5 feet and more
    would: combat/scenery_sight.py). static/tabletop/props.js says the same in the editor."""
    props: list[dict[str, Any]] = []
    standing: dict[str, list[dict[str, Any]]] = {"trees": [], "walls": [], "terrain": []}
    for value in (rows or [])[:MAX_PROPS]:
        look = PROPS.get(value.get("id"))
        x, y = round(float(value["x"]), 2), round(float(value["y"]), 2)
        if not look or not (0 <= x < width and 0 <= y < height):
            continue
        scale, turn = round(float(value.get("scale") or 1), 2), int(value.get("rot") or 0) % 360
        props.append({"id": look["id"], "x": x, "y": y, "rot": turn, "scale": scale, "variant": int(value.get("variant") or 0)})
        solid = look["solid"] if isinstance(look["solid"], list) else [look["solid"] * 2] * 2
        wide, high = (side * scale for side in solid)
        base = {"height_ft": max(1, int(look["height_ft"] * scale + 0.5)), "from_props": True}
        if look["kind"] in ("tree", "bamboo") and wide:
            size = 2 if wide >= 1.4 else 1
            corner = [max(0, min(limit - size, int(at - (size - 1) / 2))) for at, limit in ((x, width), (y, height))]
            standing["trees"].append({"x": corner[0], "y": corner[1], "size": size, "look": look["id"], **base})
        elif look["sight"] == "blocks" and wide:
            reach = max(wide, high) / 2
            standing["walls"].append({"id": f"prop-{len(props)}", "shape": "circle", "points": [[x, y], [min(x + reach, width), y]] if x + reach <= width else [[x, y], [x - reach, y]],
                                      "filled": True, "blocks": "sight_and_movement", "material": look["material"], **base})
        elif look["sight"] == "low":
            cos, sin = math.cos(math.radians(turn)), math.sin(math.radians(turn))
            reach = math.ceil(math.hypot(wide, high) / 2) + 1
            cells = [[u, v] for v in range(max(0, int(y) - reach), min(height, int(y) + reach + 1)) for u in range(max(0, int(x) - reach), min(width, int(x) + reach + 1))
                     if abs((u + .5 - x) * cos + (v + .5 - y) * sin) <= max(.5, wide / 2)
                     and abs((v + .5 - y) * cos - (u + .5 - x) * sin) <= max(.5, high / 2)]
            standing["terrain"].append({"type": "SIMPLE_COVER", "cells": cells or [[int(x), int(y)]], **base, "height_ft": min(4, base["height_ft"])})
    return props, standing


def _scenery_span(row: dict[str, Any], family: str) -> dict[str, int]:
    try:
        return scenery_span(row, family)
    except ValueError as error:
        raise TabletopError("MAP_HEIGHT_INVALID", str(error)) from error


def map_terrain_names() -> list[str]:
    """The named terrains a map may be painted with (combat/rules/terrain.json)."""
    from .zones import terrain_rules

    return sorted((terrain_rules().get("terrains") or {}).keys())


def _objects(rows: Any, width: int, height: int) -> list[dict[str, Any]]:
    """[{"id", "kind", "x", "y", ...}]: a known kind, a square on the map, whole numbers only (a sealed arena allows no floats).
    width_cells and length_cells are the squares it lies on, for things larger than one square. What stands low gives
    half cover on its squares while it stands, as the same picture does among the props.
    The optional keys are the placement's own numbers (combat/object_rules.py stats): name, material, size, resilient, ac, hp,
    threshold, blocks, unattended, immune, vulnerable, resist, artifact, weight_lb.
    Weight (in whole pounds) is an optional nonnegative whole number and an invalid value stays absent; a present Source CL must be a nonnegative whole number or the map is refused.
    Material labels are independent of AC and HP overrides; object_rules.stats resolves durability,
    while water_second_pass (unattended_mundane_material) consumes the label.
    Simple-door interaction requires explicit integer open/locked/jammed flags;
    unknown interaction state stays absent (combat/object_rules.py)."""
    from .object_rules import presets, rules, simple_door_state, sight as object_sight

    kinds, materials, sizes = presets(), rules()["materials"], rules()["sizes"]
    out: list[dict[str, Any]] = []
    used: set[int] = set()
    for value in rows or []:
        if not isinstance(value, dict) or len(out) >= MAX_OBJECTS:
            continue
        kind = str(value.get("kind") or "custom")
        try:
            x, y = int(value.get("x")), int(value.get("y"))
        except (TypeError, ValueError):
            continue
        if kind not in kinds or not (0 <= x < width and 0 <= y < height):
            continue
        try:
            number = int(value.get("id"))
        except (TypeError, ValueError):
            number = 0
        if number < 1 or number in used:
            number = max([*used, 0]) + 1
        used.add(number)
        row: dict[str, Any] = {"id": number, "kind": kind, "x": x, "y": y}
        # Optional generic world properties use the one object-property schema at
        # both map-save and runtime seed. Ordinary scenery reads no properties.
        if "properties" in value:
            from .object_interaction import properties as object_properties
            extra = object_properties(None, value)
            if extra is not None and not isinstance(extra, dict):
                raise TabletopError("MAP_OBJECT_INVALID", "Object property providers must own distinct keys.")
            row["properties"] = dict(extra or {})
        if type(value.get('rotation')) is int and value['rotation'] % 90 == 0:
            row['rotation'] = value['rotation'] % 360
        axis, line = value.get('mount_axis'), value.get('mount_line')
        if (kind in {'door', 'gate', 'window'} and axis in {'h', 'v'}
                and type(line) is int and 0 <= line < (height if axis == 'h' else width) * 100
                and line // 100 == (y if axis == 'h' else x)):
            row.update(mount_axis=axis, mount_line=line)
        # A hand nudge inside a shared square (SOL201): whole hundredths of a square, look only (static/tabletop/object-arrange.js).
        nudge = value.get("nudge")
        if (isinstance(nudge, list) and len(nudge) == 2 and all(type(part) is int for part in nudge)
                and any(nudge) and 'mount_axis' not in row):
            row["nudge"] = [max(-NUDGE_LIMIT, min(NUDGE_LIMIT, part)) for part in nudge]
        if type(value.get("weight_lb")) is int and value["weight_lb"] >= 0:
            row["weight_lb"] = value["weight_lb"]
        if "source_cl" in value:
            # A present Source CL is authority: a non-integer, bool or negative value is refused, never dropped.
            if type(value["source_cl"]) is not int or value["source_cl"] < 0:
                raise TabletopError("MAP_OBJECT_INVALID", "Source CL must be a whole number, zero or more.")
            row["source_cl"] = value["source_cl"]
        if 'opening_width_milliinch' in value:
            aperture_width=value['opening_width_milliinch']
            if type(aperture_width) is not int or not 1 <= aperture_width <= 60000:
                raise TabletopError("MAP_OBJECT_INVALID", "Opening width must be 1 to 60000 whole thousandths of an inch.")
            row['opening_width_milliinch']=aperture_width
        for key in ("z",):
            if value.get(key) is not None:
                if type(value[key]) is not int or value[key] < 0:
                    raise TabletopError("MAP_OBJECT_INVALID", "Object height and altitude must be whole numbers, zero or more.")
                row[key] = value[key]
        row.update(_scenery_span(value, "object"))
        # Objects already have a position.z base, in five-foot cells.
        if "base_altitude_ft" in row:
            raise TabletopError("MAP_OBJECT_INVALID", "Use object altitude in squares; its height is in feet above that base.")
        if str(value.get("name") or "").strip():
            row["name"] = " ".join(str(value["name"]).split())[:60]
        material = " ".join(str(value.get("material") or "").lower().split())
        if material not in materials and value.get("authored_material") is True:
            # An authored material outside the default durability table must
            # carry explicit statistics. Never silently turn earth/brick/etc.
            # into the preset material, or invent a new durability default.
            if (not material or len(material) > 60 or not all(c.isalnum() or c in " -" for c in material)
                    or any(type(value.get(k)) is not int or not 1 <= value[k] <= high
                           for k, high in (("ac",40),("hp",999)))):
                raise TabletopError("MAP_OBJECT_INVALID", "An unlisted material needs a name, Armor Class and Hit Points.")
            row["authored_material"] = True
        if material and len(material) <= 60:
            # Preserve labels for Aspect rules independently of durability defaults.
            row["material"] = material
        if str(value.get("size") or "").lower() in sizes:
            row["size"] = str(value["size"]).lower()
        # Preserve the existing native object-profile declarations. These are
        # explicit GM map inputs, never inferred from a name or damage type;
        # absent fields keep historical maps unchanged. Breath/roar and other
        # object-aware effects consume the same persisted classifications.
        for key in ("resilient", "blocks", "unattended", "artifact", "fragile",
                    "temporary_barrier", "formation_anchor", "world_scale"):
            if isinstance(value.get(key), bool):
                row[key] = value[key]
        for key in ("width_cells", "length_cells"):
            if value.get(key):
                row[key] = int(value[key])
        door = simple_door_state(value)
        if door is not None:
            row.update(door)
            row["blocks"] = not bool(door["door_open"])
        if PROPS.get(kind, {}).get("sight") == "low" and not row.get("blocks", kinds[kind].get("blocks")):
            row["cover"] = "half"
        for key, high in (("ac", 40), ("hp", 999), ("threshold", 999)):
            if value.get(key) not in (None, "", 0, "0"):
                row[key] = _whole(value.get(key), 0, 1, high)
                if not row[key]:
                    del row[key]
        for key in ("immune", "vulnerable", "resist"):
            kinds_named = sorted({str(kind).upper()[:24] for kind in value.get(key) or [] if str(kind).strip()})
            if kinds_named:
                row[key] = kinds_named[:12]
        # The resolved sight shape travels with the placement, so the map editor and the table read one answer
        # instead of deriving their own (combat/object_rules.py sight).
        row.update(object_sight(kind))
        out.append(row)
    return out


def _check_shared_squares(objects: list[dict[str, Any]]) -> None:
    """Several objects may share a 5-foot square when their footprints fit (combat/object_rules.py square_problem).
    Checked when a map is saved, not when one is read, so a map saved before this rule still opens unchanged."""
    from .object_rules import square_problem

    squares: dict[tuple[int, int], list[dict[str, Any]]] = {}
    for row in objects:
        squares.setdefault((row["x"], row["y"]), []).append(row)
    for (x, y), rows in sorted(squares.items()):
        problem = square_problem(rows)
        if problem:
            raise TabletopError("MAP_SQUARE_FULL", f"Square ({x + 1}, {y + 1}): {problem}")


def from_feature_layer(row: dict[str, Any], family: str) -> bool:
    """Keep authored floor patches underneath feature floors for drawing and editing."""
    return family == "floor" and row.get("from_features") is True


def _materials(rows: Any, width: int, height: int) -> list[dict[str, Any]]:
    """[{"material": "floor:<style>" | "terrain:<name>", "cells": [[x, y], ...]}]: known materials only, squares on the
    map, and one floor and one terrain per square (the later painting wins,
    including that square's sight geometry). Group only equal materials AND modes."""
    terrains = set(map_terrain_names())
    owner = {}
    order = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        material = str(row.get("material") or "")
        family, _, name = material.partition(":")
        if not ((family == "floor" and name in BACKGROUND_STYLES) or (family == "terrain" and name in terrains)):
            continue
        mode = occluder_mode(row, 'centerline' if material == BAMBOO else 'cell')
        span = _scenery_span(row, "material") if material == BAMBOO else {}
        group = material, mode, tuple(span.items()), row.get("from_features") is True
        if group not in order:
            order.append(group)
        for cell in row.get("cells") or []:
            try:
                x, y = int(cell[0]), int(cell[1])
            except (TypeError, ValueError, IndexError):
                continue
            if 0 <= x < width and 0 <= y < height:
                owner[(family, from_feature_layer(row, family), (x, y))] = (group, 'occluder' in row)
    # One pass: each square's winning group (a group's material fixes its family).
    won = {}
    for (_, _, cell), (identity, explicit) in owner.items():
        won.setdefault(identity, []).append((cell, explicit))
    out = []
    for group in order:
        material, mode, span, from_features = group
        winners = won.get(group, [])
        cells = sorted(cell for cell, _ in winners)
        if cells:
            out.append({"material": material, "cells": [list(cell) for cell in cells]})
            out[-1].update(dict(span))
            if material == BAMBOO or any(explicit for _, explicit in winners):
                out[-1]['occluder'] = mode
            if from_features:
                out[-1]['from_features'] = True
    return out


def _features(rows: Any, width: int, height: int) -> list[dict[str, Any]]:
    """Ground drawn as shapes. Each row is one shape with its look and its rule together:
    {"floor": <floor style>, "terrain": <terrain type> (optional), "look": <terrain look> (optional, drawn only),
    "path": [[x, y], ...], "width": w} (a band with round ends and joins) or {"area": [[x, y], ...]} (a closed
    outline) in squares, fractions allowed. Later rows lie on top of earlier ones."""
    out = []
    for row in rows or []:
        if not isinstance(row, dict) or row.get("floor") not in BACKGROUND_STYLES:
            raise TabletopError("MAP_FEATURE_INVALID", "Each map feature needs a known floor.")
        if row.get("terrain") is not None and row["terrain"] not in TERRAIN_TYPES:
            raise TabletopError("MAP_FEATURE_INVALID", f"A map feature's terrain is one of {', '.join(TERRAIN_TYPES)}.")
        shape = "area" if "area" in row else "path"
        points = [_point(value, width, height) for value in row.get(shape) or []]
        if len(points) < (3 if shape == "area" else 2):
            raise TabletopError("MAP_FEATURE_INVALID", "An area needs three points or more, a path two or more.")
        feature = {"floor": row["floor"], **({"terrain": row["terrain"]} if row.get("terrain") else {}),
                   **({"look": row["look"]} if row.get("look") in TERRAIN_LOOKS else {}), shape: points}
        if shape == "path":
            try:
                feature["width"] = round(float(row.get("width")), 3)
            except (TypeError, ValueError):
                feature["width"] = 0.0
            if not 0 < feature["width"] <= 20:
                raise TabletopError("MAP_FEATURE_INVALID", "A path's width is more than 0 and at most 20 squares.")
        out.append(feature)
    if len(out) > MAX_FEATURES or sum(len(row.get("path") or row.get("area")) for row in out) > MAX_POINTS:
        raise TabletopError("MAP_TOO_COMPLEX", f"A map holds at most {MAX_FEATURES} features and {MAX_POINTS} points.")
    return out


def _crossings(points: list[list[float]], y: float) -> list[float]:
    """Where a closed outline's edges cross the horizontal line at y, sorted (even-odd pairs are inside)."""
    xs = []
    for (x0, y0), (x1, y1) in zip(points, points[1:] + points[:1]):
        if (y0 <= y) != (y1 <= y):
            xs.append(x0 + (y - y0) * (x1 - x0) / (y1 - y0))
    return sorted(xs)


def _feature_spans(feature: dict[str, Any], y: float, width: int) -> list[list[float]]:
    """Exactly where one feature crosses the horizontal line at y: merged [x0, x1] intervals inside the map."""
    if "area" in feature:
        xs = _crossings(feature["area"], y)
        spans = list(zip(xs[::2], xs[1::2]))
    else:
        radius, spans = feature["width"] / 2, []
        for (ax, ay), (bx, by) in zip(feature["path"], feature["path"][1:]):
            # One segment with round ends is convex: its crossing is one interval, from its end circles and its body.
            xs = [cx + side * math.sqrt(radius * radius - (y - cy) ** 2)
                  for cx, cy in ((ax, ay), (bx, by)) if abs(y - cy) <= radius for side in (-1, 1)]
            length = _distance(bx - ax, by - ay)
            if length:
                nx, ny = -(by - ay) / length * radius, (bx - ax) / length * radius
                xs += _crossings([[ax + nx, ay + ny], [bx + nx, by + ny], [bx - nx, by - ny], [ax - nx, ay - ny]], y)
            if xs:
                spans.append((min(xs), max(xs)))
    merged: list[list[float]] = []
    for x0, x1 in sorted(spans):
        x0, x1 = max(x0, 0.0), min(x1, float(width))
        if x1 <= x0:
            continue
        if merged and x0 <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], x1)
        else:
            merged.append([x0, x1])
    return merged


def feature_coverage(features: list[dict[str, Any]], width: int, height: int) -> dict[tuple[str, Any], set[tuple[int, int]]]:
    """The one rule for partial squares: a square counts as a kind when MORE than half of its area
    is that kind; exactly half does not count, and with no kind over half it has none.

    At any point the topmost (latest) feature covering it decides; a feature without terrain puts none there (a
    boardwalk over water). Kinds are per layer, not per shape, so two shapes of one kind add up: ("floor", style) and
    ("terrain", type). ("feature", index) is not a kind: it lists every square where that feature still shows on top.

    Area is measured one way for every shape: on FEATURE_LINES (16) horizontal lines through each square, at
    y = row + (k + 0.5) / 16, the covered length along each line is exact. Deterministic."""
    tally: dict[tuple[tuple[str, Any], tuple[int, int]], float] = {}
    for line in range(height * FEATURE_LINES if features else 0):
        y, row = (line + 0.5) / FEATURE_LINES, line // FEATURE_LINES
        spans = [(x0, x1, index) for index, feature in enumerate(features) for x0, x1 in _feature_spans(feature, y, width)]
        if not spans:
            continue
        left, right = int(min(span[0] for span in spans)), math.ceil(max(span[1] for span in spans))
        cuts = sorted({*range(left, right + 1), *(x for span in spans for x in span[:2])})
        for a, b in zip(cuts, cuts[1:]):
            middle = (a + b) / 2
            top = max((index for x0, x1, index in spans if x0 <= middle < x1), default=None)
            if top is None:
                continue
            feature = features[top]
            for key in (("floor", feature["floor"]), ("terrain", feature.get("terrain")), ("feature", top)):
                if key[1] is not None:
                    tally[key, (int(a), row)] = tally.get((key, (int(a), row)), 0.0) + b - a
    covered: dict[tuple[str, Any], set[tuple[int, int]]] = {}
    for (key, cell), length in tally.items():
        if key[0] == "feature" or length > FEATURE_LINES / 2 + 1e-9:
            covered.setdefault(key, set()).add(cell)
    return covered


def map_warnings(document: dict[str, Any]) -> list[str]:
    """What the map editor warns about on a normalized map (#6); never a load error,
    so an older map still opens. tests/test_map_materials.py holds every shipped map to none."""
    width, height = document["width_squares"], document["height_squares"]
    warnings = []
    covered = feature_coverage(document.get("features") or [], width, height)
    for index, feature in enumerate(document.get("features") or []):   # a patch of floor may be mere decoration
        if feature.get("terrain") and not covered.get(("feature", index), set()) & covered.get(("terrain", feature["terrain"]), set()):
            name = feature["terrain"].replace('_', ' ').title()
            warnings.append(f"Feature {index + 1} ({name}) counts for no square "
                            "(none is more than half covered), so it is drawn but rules nothing.")
    for wall in document["walls"]:
        if not wall_cells(wall, width, height):
            x, y = wall['points'][0]
            warnings.append(f"Wall starting at ({x + 1:g}, {y + 1:g}) covers no square, so it is drawn but blocks nothing.")
    blocked, _ = rasterize(document)
    for row in [*(document.get("terrain") or []),
                *(row for row in document.get("materials") or [] if row["material"].startswith("terrain:"))]:
        if row.get("from_props") or row.get("from_features"):   # a painted shore may run on under a rock
            continue
        cells = blocked & {tuple(cell) for cell in row["cells"]}
        if cells:
            name = (row.get("type") or row["material"].split(":", 1)[1]).replace('_', ' ').replace('-', ' ').title()
            warnings.append(f"{name} lies on {len(cells)} blocked square(s), where nobody can stand: "
                            f"{', '.join(f'({x + 1}, {y + 1})' for x, y in sorted(cells))}.")
    return warnings


def _distance(dx: float, dy: float) -> float:
    """sqrt(dx² + dy²) exactly as the browser computes it (static/tabletop/vision.js), so the map
    editor's preview of blocked squares matches the engine bit for bit."""
    return math.sqrt(dx * dx + dy * dy)


def _segment_cells(a: list[float], b: list[float], width: int, height: int) -> set[tuple[int, int]]:
    """Cells a segment passes through (sampled finely; exact enough for 5 ft squares)."""
    cells: set[tuple[int, int]] = set()
    length = _distance(b[0] - a[0], b[1] - a[1])
    steps = max(1, int(length * 8))
    for index in range(steps + 1):
        t = index / steps
        x = a[0] + (b[0] - a[0]) * t
        y = a[1] + (b[1] - a[1]) * t
        cell = (min(int(math.floor(x)), width - 1), min(int(math.floor(y)), height - 1))
        if 0 <= cell[0] < width and 0 <= cell[1] < height:
            cells.add(cell)
    return cells


def wall_cells(wall: dict[str, Any], width: int, height: int) -> set[tuple[int, int]]:
    points = wall["points"]
    if wall["shape"] == "line":
        cells: set[tuple[int, int]] = set()
        for a, b in zip(points, points[1:]):
            cells |= _segment_cells(a, b, width, height)
        return cells
    if wall["shape"] == "area":   # a closed outline (a cliff, a block of rock): the squares whose middle lies inside
        return {(x, y) for y in range(height) for left, right in zip(*[iter(_crossings(points, y + 0.5))] * 2)
                for x in range(width) if left <= x + 0.5 < right}
    (x0, y0), (x1, y1) = points
    if wall["shape"] == "rect":
        left, right, top, bottom = min(x0, x1), max(x0, x1), min(y0, y1), max(y0, y1)
        if wall["filled"]:
            return {(x, y) for x in range(width) for y in range(height)
                    if left <= x + 0.5 <= right and top <= y + 0.5 <= bottom}
        corners = [[left, top], [right, top], [right, bottom], [left, bottom], [left, top]]
        cells = set()
        for a, b in zip(corners, corners[1:]):
            cells |= _segment_cells(a, b, width, height)
        return cells
    radius = _distance(x1 - x0, y1 - y0)
    result = set()
    for x in range(width):
        for y in range(height):
            distance = _distance(x + 0.5 - x0, y + 0.5 - y0)
            if (wall["filled"] and distance <= radius) or (not wall["filled"] and abs(distance - radius) <= 0.5):
                result.add((x, y))
    return result


BAMBOO = "terrain:bamboo thicket"


def bamboo_stands(document: dict[str, Any]) -> list[tuple[int, int, int]]:
    """Squares painted with bamboo that grow together into one large stand, found exactly as static/tabletop/vision.js bambooStands finds them: every whole 3x3 block, then
    every whole 2x2 block, taking top-left corners in reading order. (x, y, size) each."""
    cells = sorted({(int(x), int(y)) for row in document.get("materials") or [] if row.get("material") == BAMBOO for x, y in row.get("cells") or []},
                   key=lambda cell: (cell[1], cell[0]))
    have, used, stands = set(cells), set(), []
    for size in (3, 2):
        for x, y in cells:
            block = {(x + dx, y + dy) for dy in range(size) for dx in range(size)}
            if block <= have and not block & used:
                used |= block
                stands.append((x, y, size))
    return stands


def rasterize(document: dict[str, Any]) -> tuple[set[tuple[int, int]], set[tuple[int, int]]]:
    """(blocked cells, sight-only cells) for a normalised map."""
    blocked: set[tuple[int, int]] = set()
    sight: set[tuple[int, int]] = set()
    width, height = document["width_squares"], document["height_squares"]
    for wall in document["walls"]:
        (blocked if wall["blocks"] == "sight_and_movement" else sight).update(placed_wall_cells(wall, document, wall_cells))
    for tree in document.get("trees") or []:
        span = _scenery_span(tree, "tree")
        if span["height_ft"] and not span.get("base_altitude_ft", 0):
            blocked.update((tree["x"] + dx, tree["y"] + dy) for dx in range(tree["size"]) for dy in range(tree["size"]))
    # A large bamboo stand is too dense to see through; it can still be pushed through (difficult terrain).
    bamboo_ground = {tuple(c) for row in document.get("materials") or [] if row["material"] == BAMBOO
                    and _scenery_span(row, "material")["height_ft"] >= 5 and not row.get("base_altitude_ft", 0)
                    for c in row["cells"]}
    for row in document.get('materials') or []:
        if row['material'] != BAMBOO:
            continue
        for group in bamboo_groups(row['cells']):
            x, y, size = group['x'], group['y'], group['size']
            sight.update((x + dx, y + dy) for dx in range(size) for dy in range(size)
                         if (x + dx, y + dy) in bamboo_ground)
    return blocked, sight - blocked


def to_battlefield(document: dict[str, Any]) -> dict[str, Any]:
    """The engine arena for a map (same format as combat/rules/arenas/*.json)."""
    from .roof_geometry import surfaces_for_map
    # Keep every finite source separate; flattening trees/bamboo with walls
    # would replace their authored spans with an unlimited column.
    roof_surfaces = surfaces_for_map(document, wall_cells)
    roof_heights = {}
    for roof in roof_surfaces:
        for cell in roof['cells']:
            key = cell['x'], cell['y']
            roof_heights[key] = max(roof_heights.get(key, 0), roof['height_ft'])
    finite_walls = [wall for wall in document["walls"] if wall.get("height_ft") is not None]
    unlimited = {**document, "walls": [wall for wall in document["walls"] if wall.get("height_ft") is None],
                 "trees": [], "materials": []}
    blocked, sight = rasterize(unlimited)
    # Roofs give formerly unlimited authored building walls a finite top. Split
    # only their roof-covered cells; a long wall's outdoor continuation, trees,
    # and other independent overlapping obstacles retain their own geometry.
    inferred_walls = []
    unlimited_footprints = {}
    if roof_surfaces:
        # Finite trees and bamboo have independent physical stem sources below;
        # never duplicate them as unbounded cells when a map also has roofs.
        blocked, sight = set(), set()
        for index, wall in enumerate(document['walls']):
            if wall.get('height_ft') is not None:
                continue
            cells = placed_wall_cells(wall, document, wall_cells)
            groups = {}
            for cell in cells:
                if cell in roof_heights:
                    groups.setdefault(roof_heights[cell], set()).add(cell)
            remaining = cells - roof_heights.keys()
            unlimited_footprints[index] = remaining
            (blocked if wall['blocks'] == 'sight_and_movement' else sight).update(remaining)
            inferred_walls.extend((wall, group, height) for height, group in sorted(groups.items()))
        sight -= blocked
    width, height = document["width_squares"], document["height_squares"]
    regions: list[dict[str, Any]] = []
    from .terrain_materials import EDITOR_MATERIALS

    def matter(wall: dict[str, Any]) -> str:
        """What a wall is made of: its own word for it, or its picture's (a wall without one is drawn in stone)."""
        return wall.get("material") or WALLS.get(wall.get("look"), WALLS["wall_stone"])["material"]

    def tag_region(region_id: str, sight_class: str) -> None:
        # The structured sight class the client reads; never inferred from the description text.
        for row in regions:
            if row['region_id'] == region_id:
                row['sight_class'] = sight_class

    def region(region_id: str, kind: str, cells: Iterable[tuple[int, int]], cost: int, description: str) -> None:
        cells = sorted(cells)
        if cells:
            regions.append({"region_id": region_id, "terrain_type": kind, "movement_cost": cost, "description": description,
                            "cells": [{"x": x, "y": y} for x, y in cells]})

    # Keep sources separate: a full wall overlapping a tree still blocks fully,
    # and a raised finite wall never changes the tree's independent height.
    thin, full = set(), set()
    for index, wall in enumerate(document['walls']):
        if wall.get('height_ft') is None:
            cells = (unlimited_footprints[index] if roof_surfaces
                     else placed_wall_cells(wall, document, wall_cells))
            (thin if occluder_mode(wall) == 'centerline' else full).update(cells)
    for tree in document.get('trees') or []:
        (thin if occluder_mode(tree, 'centerline') == 'centerline' else full).update(
            (tree['x'] + dx, tree['y'] + dy) for dx in range(tree['size']) for dy in range(tree['size']))
    bamboo_modes = {tuple(c): occluder_mode(row, 'centerline') for row in document.get('materials') or []
                    if row['material'] == BAMBOO for c in row['cells']}
    for x, y, size in bamboo_stands(document):
        for dx in range(size):
            for dy in range(size):
                cell = x + dx, y + dy
                (thin if bamboo_modes[cell] == 'centerline' else full).add(cell)
    thin -= full
    # Keep authored wall footprints separate so crossing/adjacent walls do not
    # acquire a different centre axis when combined with other terrain.
    unlimited_rows = [(wall, unlimited_footprints[index] if roof_surfaces else
                       placed_wall_cells(wall, document, wall_cells))
                      for index,wall in enumerate(document['walls']) if wall.get('height_ft') is None]
    wall_footprint = set().union(*(cells for wall,cells in unlimited_rows)) if unlimited_rows else set()
    region("walls.solid", "BLOCKED", blocked - thin - wall_footprint, 0, "Blocking terrain: cannot be entered and blocks line of sight.")
    region("walls.sight", "SIGHT_BLOCKED", sight - thin - wall_footprint, 1, "Screen: blocks line of sight but can be walked through.")
    for wall,cells in unlimited_rows:
        if not cells:
            continue
        solid=wall['blocks']=='sight_and_movement'
        region('wall.line.'+wall['id'], 'BLOCKED' if solid else 'SIGHT_BLOCKED', cells,
               0 if solid else 1, 'Wall: blocks sight along its centre line and ends.')
        regions[-1]['material'] = matter(wall)
        regions[-1]['sight_class'] = wall.get('sight_class', 'wall')
        if 'occluder' in wall:
            regions[-1]['occluder'] = occluder_mode(wall)
            if wall['occluder'] == 'centerline':
                regions[-1]['description'] = ('Scenery: blocks sight along two crossing centre lines.'
                                              if regions[-1]['sight_class'] == 'object' else
                                              'Wall: blocks sight along two crossing centre lines.')
    for kind, cells, cost in [('BLOCKED', (blocked & thin)-wall_footprint, 0), ('SIGHT_BLOCKED', (sight & thin)-wall_footprint, 1)]:
        if cells:
            region('terrain.cross.' + kind.lower(), kind, cells, cost,
                   'Terrain blocks sight along two crossing centre lines; its near side stays visible.')
            regions[-1]['occluder'] = 'centerline'
            tag_region('terrain.cross.' + kind.lower(), 'terrain')
    for wall in finite_walls:
        cells = placed_wall_cells(wall, document, wall_cells)
        if cells:
            solid = wall["blocks"] == "sight_and_movement"
            label = 'Scenery' if wall.get('sight_class') == 'object' else 'Wall'
            region("wall.height." + wall["id"], "BLOCKED" if solid else "SIGHT_BLOCKED", cells,
                   0 if solid else 1, f"{label}: {wall['height_ft']} ft. high.")
            regions[-1]["height_ft"] = wall["height_ft"]
            regions[-1]["material"] = matter(wall)
            if 'handholds' in wall:
                regions[-1]['handholds'] = int(wall['handholds'])
            regions[-1]['sight_class'] = wall.get('sight_class', 'wall')
            if 'occluder' in wall:
                regions[-1]['occluder'] = occluder_mode(wall)
    for wall, cells, roof_height in inferred_walls:
        solid = wall['blocks'] == 'sight_and_movement'
        region(f"roof.wall.{wall['id']}.{roof_height}", 'BLOCKED' if solid else 'SIGHT_BLOCKED',
               cells, 0 if solid else 1, f"Building wall: {roof_height} ft. high, up to its roof.")
        regions[-1]['height_ft'] = roof_height
        regions[-1]['material'] = matter(wall)
        if 'handholds' in wall:
            regions[-1]['handholds'] = int(wall['handholds'])
        regions[-1]['sight_class'] = wall.get('sight_class', 'wall')
        if 'occluder' in wall:
            regions[-1]['occluder'] = occluder_mode(wall)
    for index, tree in enumerate(document.get("trees") or []):
        cells = {(tree['x'] + dx, tree['y'] + dy) for dx in range(tree['size']) for dy in range(tree['size'])}
        region(f"tree.height.{index + 1}", "BLOCKED", cells, 0, "Tree trunk: blocks sight and movement below its top.")
        span = _scenery_span(tree, 'tree')
        physical = plant_segments(tree_trunks(tree), span['height_ft'])
        regions[-1].update(span, sight_segments=physical, sight_class='tree')
        if physical['segments']:
            regions[-1]['occluder'] = occluder_mode(tree, 'centerline')
    for index, row in enumerate(document.get("materials") or []):
        if row['material'] != BAMBOO:
            continue
        span = _scenery_span(row, 'material')
        plants = [p for g in bamboo_groups(row['cells']) for p in bamboo_culms(g['x'],g['y'],g['size'])]
        physical = plant_segments(plants,span['height_ft'])
        if not physical['segments']:
            continue
        cells = {tuple(c) for c in row['cells']}
        if cells:
            region(f"bamboo.height.{index + 1}", "SIGHT_BLOCKED", cells, 1, "Dense bamboo: blocks sight below its top.")
            # Same for bamboo: the culms are the drawn geometry and the authored
            # mode still selects the whole square or the two crossing centre lines.
            regions[-1].update(span, occluder=occluder_mode(row, 'centerline'),
                               sight_segments=physical, sight_class='tree')
    for index, row in enumerate(document.get("terrain") or []):
        cells = {tuple(cell) for cell in row["cells"]}
        span = _scenery_span(row, 'terrain')
        if terrain_blocks_sight({**row,**span}):
            for x,y in sorted(cells):
                region(f'terrain.sight.{index+1}.{x}.{y}', 'SIGHT_BLOCKED', [(x,y)],
                       2 if row['type']=='DIFFICULT' else 1,
                       'Tall scenery: blocks sight below its top.')
                regions[-1].update(span)
                if row.get('look') == 'bamboo_clump':
                    regions[-1]['description'] = 'Bamboo trunks: block sight below their tops; small shoots are decorative.'
                    regions[-1]['sight_segments'] = plant_segments(bamboo_culms(x,y,clump=True,rotation=row.get('rotation',0)),span['height_ft'])
                    regions[-1]['sight_class'] = 'tree'
                else:
                    # One answer for a painted scenery square: its art stays readable and sight uses the shared
                    # centre plus (or the whole square for a wall-like look, combat/scenery_sight.py).
                    regions[-1]['occluder'] = terrain_occluder(row)
                    regions[-1]['sight_class'] = 'terrain'
        kind = {"DIFFICULT": "OPEN"}.get(row["type"], row["type"])
        region(f"terrain.{index + 1}", kind, cells, 2 if row["type"] == "DIFFICULT" else 1, row["type"].replace("_", " ").title())
        if cells:
            regions[-1].update(_scenery_span(row, "terrain"))
            if row["type"] == "DIFFICULT":
                # Painted difficult ground is mundane map terrain (combat/zones.py);
                # Unimpeded Positioning's Focus waiver may ignore its price outside combat.
                regions[-1]["nonmagical_difficult"] = 1
            elif row["type"] == "DROP":
                regions[-1]["height_ft"] = DROP_FT
            for key in ('material', 'sealed'):
                if key in row:
                    regions[-1][key] = row[key]
            if row.get('travel_kind'):
                regions[-1]['travel_kind'] = row['travel_kind']
    # Named editor terrains already declare their matter in terrain.json.
    # Floors describe only the ground layer; never assign soil to a wall merely
    # because the floor below it is grass. No tag changes ordinary movement.
    from .zones import terrain_rules
    for index, row in enumerate(document.get('materials') or []):
        family, _, name = row['material'].partition(':')
        material = (EDITOR_MATERIALS.get(name) if family == 'floor' else
                    (terrain_rules().get('terrains', {}).get(name) or {}).get('material'))
        if material:
            region(f'material.{index}', 'OPEN', {tuple(c) for c in row['cells']}, 1, str(material))
            regions[-1].update(material=material, height_ft=5, material_only=True)
    starts = {f"team1_{index + 1}": {"x": x, "y": y} for index, (x, y) in enumerate(document["starts"].get("team1") or [])}
    starts.update({f"team2_{index + 1}": {"x": x, "y": y} for index, (x, y) in enumerate(document["starts"].get("team2") or [])})
    if not starts:  # default: west and east edges
        rows = [height // 2, max(1, height // 2 - 3), min(height - 2, height // 2 + 3)]
        starts = {f"team1_{i + 1}": {"x": 1, "y": y} for i, y in enumerate(rows)}
        starts.update({f"team2_{i + 1}": {"x": width - 2, "y": y} for i, y in enumerate(rows)})
    # Same validation as normalize_map: bad resonant geometry is a map-load error, never a bare arena ValueError.
    from .resonance import normalize_media
    try:
        resonant_media = normalize_media(document.get('resonant_media', []), width, height)
    except ValueError as exc:
        raise TabletopError('MAP_RESONANCE_INVALID', str(exc)) from exc
    return {
        "note": "Generated from a tabletop map (combat/tabletop.py); edit the map in the Tabletop map editor.",
        "battlefield_version": "1.0.0",
        "display_name": document["display_name"],
        **{key: document[key] for key in ("description", "picker_order") if key in document},
        "natural_haze": bool(document.get("natural_haze")),
        **({"places": document["places"]} if document.get("places") else {}),
        "base_ground": (document.get("background") or {}).get("style"),
        "grounds": [*({"name": row["material"].partition(":")[2], "cells": row["cells"]} for row in document.get("materials") or []),
                    *({"name": "tree", "cells": [[tree["x"], tree["y"]]]} for tree in document.get("trees") or [])],
        "stable_id": MAP_PREFIX + document["map_id"],
        "kind": "BATTLEFIELD",
        "source": "Tabletop map (owner-drawn)",
        "information_model": "FULLY_VISIBLE",
        "victory_boundary": "NONLETHAL_WARDED_COURT",
        "square_size_ft": 5,
        "width_squares": width,
        "height_squares": height,
        "starting_positions": starts,
        "team_starts": {"team1": [starts[key] for key in starts if key.startswith("team1_")],
                        "team2": [starts[key] for key in starts if key.startswith("team2_")]},
        "terrain_regions": regions,
        **({'resonant_media': resonant_media} if resonant_media else {}),
        **({'catch_dc': document['catch_dc']} if document.get('catch_dc') is not None else {}),
        # Horizontal roof surfaces: movement uses roof_surfaces; sight uses roof_cells (height-aware, no movement rule).
        **({'roof_surfaces': roof_surfaces} if roof_surfaces else {}),
        "roof_cells": roof_cells(roof_surfaces),
        "tabletop": table_section(document),
        # Named terrain painted on the map: each becomes an area with that terrain's rules when a fight starts on it.
        "map_terrain": [{"terrain": row["material"].split(":", 1)[1], "cells": [list(cell) for cell in row["cells"]],
                         "natural_haze": bool(document.get("natural_haze")),
                         **(document.get("terrain_numbers") or {"save_dc": 13, "pb": 2})}
                        for row in document.get("materials") or [] if row["material"].startswith("terrain:")],
        # Placed objects and structures (combat/objects.py makes them real when a fight starts).
        **({"world_sources": document["world_sources"]} if document.get("world_sources") else {}),
        "map_objects": [{**row, **_scenery_span(row, "object"),
                         **({'height_ft': roof_heights[(row['x'], row['y'])]}
                            if row.get('kind') in {'wall_section', 'door', 'gate', 'portcullis'} and row.get('height_ft') is None
                            and (row['x'], row['y']) in roof_heights else {})}
                        for row in document.get("objects") or []],
    }


def table_section(document: dict[str, Any]) -> dict[str, Any]:
    """The map's look for the table, in whole numbers (a sealed match's arena allows no floats):
    wall points in hundredths of a square, opacities and detail in percent."""
    background, display = document["background"], document["display"]
    return {
        "map_id": document.get("map_id"),
        **({'catch_dc': document['catch_dc']} if document.get('catch_dc') is not None else {}),
        **({"roofs": document["roofs"]} if document.get("roofs") else {}),
        "scale": 100,
        "walls": [{**wall, "points": [[int(round(x * 100)), int(round(y * 100))] for x, y in wall["points"]]} for wall in document["walls"]],
        "background": {"asset": background.get("asset"), "opacity_pct": int(round(float(background.get("opacity", 1.0)) * 100)),
                       "fit": background.get("fit") or "cover", "style": background.get("style") or "flagstone",
                       "seed": int(background.get("seed") or 1)},
        "display": {"grid_opacity_pct": int(round(float(display.get("grid_opacity", 0.35)) * 100))},
        **({'openings': [{key: obj[key] for key in ('kind', 'x', 'y', 'mount_axis', 'mount_line')}
                         for obj in document.get('objects', []) if 'mount_axis' in obj]}
           if any('mount_axis' in obj for obj in document.get('objects', [])) else {}),
        # Light the table draws and the rules read (docs/specs/LIGHTING_SPEC.md §3, §7.1): whole feet, whole
        # levels, no floats, and only the keys this map declares.
        **({"ambient": document["ambient"]} if document.get("ambient") else {}),
        **({"lights": [dict(row) for row in document["lights"]]} if document.get("lights") else {}),
        **({"ambient_regions": [dict(row) for row in document["ambient_regions"]]}
           if document.get("ambient_regions") else {}),
        "trees": [dict(tree) for tree in document.get("trees") or []],
        "materials": [dict(row) for row in document.get("materials") or [] if row["material"] == BAMBOO],
        # Whole numbers only: places in hundredths of a square, size in percent.
        **({"props": [{**row, "x": round(row["x"] * 100), "y": round(row["y"] * 100), "scale": round(row["scale"] * 100)}
                      for row in document["props"]]} if document.get("props") else {}),
        # Floor patches (a named terrain is drawn as the fight's own area).
        "floors": [{"style": row["material"].split(":", 1)[1], "cells": [list(cell) for cell in row["cells"]],
                    **{key: row[key] for key in ("from_features",) if key in row}}
                   for row in document.get("materials") or [] if row["material"].startswith("floor:")],
        # Feature precision matches normalization and coverage, independently of the wall scale.
        **({"feature_scale": 1000, "features": [{**row, **{key: [[int(round(x * 1000)), int(round(y * 1000))] for x, y in row[key]]
                                    for key in ("path", "area") if key in row},
                          **({"width": int(round(row["width"] * 1000))} if "width" in row else {})}
                         for row in document["features"]]} if document.get("features") else {}),
        "terrain": [{"type": row["type"], **({"look": row["look"]} if row.get("look") else {}),
                     **{key: row[key] for key in ('material', 'sealed', 'from_features', 'from_props') if key in row},
                     **_scenery_span(row, "terrain"),
                     **({"rotation": row["rotation"]} if row.get("rotation") else {}),
                     "cells": [list(cell) for cell in row["cells"]]} for row in document.get("terrain") or []],
    }


def battlefield_as_map(arena: dict[str, Any]) -> dict[str, Any]:
    """A built-in arena seen as an editable map (its blocked cells become filled square walls)."""
    walls = []
    for region in arena.get("terrain_regions") or []:
        if region.get("terrain_type") not in {"BLOCKED", "SIGHT_BLOCKED"}:
            continue
        for cell in region.get("cells") or []:
            walls.append({"shape": "rect", "points": [[cell["x"], cell["y"]], [cell["x"] + 1, cell["y"] + 1]], "filled": True,
                          "blocks": "sight_and_movement" if region["terrain_type"] == "BLOCKED" else "sight"})
    starts = sorted(arena.get("starting_positions", {}).values(), key=lambda spot: (spot["x"], spot["y"]))
    half = len(starts) // 2
    team_starts = arena.get("team_starts") or {}
    tabletop = arena.get("tabletop") or {}
    scale = int(tabletop.get("scale") or 1)
    feature_scale = int(tabletop.get("feature_scale") or scale)
    background, display = tabletop.get("background") or {}, tabletop.get("display") or {}
    terrain = []
    for region in arena.get("terrain_regions") or []:
        kind = region.get("terrain_type")
        kind = "DIFFICULT" if kind == "OPEN" and int(region.get("movement_cost") or 1) > 1 else kind
        if kind in {"SIMPLE_COVER", "QI_HAZARD", "DIFFICULT"}:
            terrain.append({"type": kind, "cells": [[cell["x"], cell["y"]] for cell in region.get("cells") or []]})
    return normalize_map({
        "map_id": str(arena.get("stable_id", "arena")).split(":")[-1].replace(".", "-").replace("_", "-")[:64],
        "display_name": arena.get("display_name") or "Arena",
        "width_squares": arena["width_squares"], "height_squares": arena["height_squares"],
        # A table section stores points in 1/scale squares and looks in percent (sealed arenas allow no floats).
        "walls": [{**wall, "points": [[x / scale, y / scale] for x, y in wall["points"]]} for wall in tabletop["walls"]] if tabletop.get("walls") else walls,
        "features": [{**feature,
                      **{key: [[x / feature_scale, y / feature_scale] for x, y in feature[key]]
                         for key in ("area", "path") if key in feature},
                      **({"width": feature["width"] / feature_scale} if "width" in feature else {})}
                     for feature in tabletop.get("features") or []],
        "background": {"asset": background.get("asset"), "fit": background.get("fit"), "style": background.get("style"), "seed": background.get("seed"),
                       "opacity": background["opacity_pct"] / 100 if "opacity_pct" in background else background.get("opacity", 1.0)},
        "display": {"grid_opacity": display["grid_opacity_pct"] / 100 if "grid_opacity_pct" in display else display.get("grid_opacity", 0.35)},
        "terrain": terrain,
        **({'catch_dc': arena['catch_dc']} if arena.get('catch_dc') is not None else {}),
        "objects": arena.get("map_objects") or [],
        **({"world_sources": arena["world_sources"]} if arena.get("world_sources") else {}),
        **({'resonant_media': arena['resonant_media']} if arena.get('resonant_media') else {}),
        "materials": [{"material": "floor:" + row["style"], "cells": row["cells"],
                       **{key: row[key] for key in ("from_features",) if key in row}}
                      for row in tabletop.get("floors", [])],
        **({"roofs": tabletop["roofs"]} if tabletop.get("roofs") else {}),
        "starts": ({team: [[spot["x"], spot["y"]] for spot in team_starts.get(team) or []] for team in ("team1", "team2")} if team_starts
                   else {"team1": [[s["x"], s["y"]] for s in starts[:half]], "team2": [[s["x"], s["y"]] for s in starts[half:]]}),
    })


_PROJECT_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,120}$")


class TeamPresetStore:
    """Saved fight setups: who is on each side, who plays them, the buffs
    cast before the fight, the map and the fight's name, under ``<data>/team_presets/presets.json`` keyed by name."""

    MAX_PRESETS = 200
    NOT_FOUND_MESSAGE = "Unknown team setup."

    def __init__(self, root: Path):
        self.path = Path(root) / "presets.json"

    def _read(self) -> dict[str, Any]:
        try:
            document = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return document if isinstance(document, dict) else {}

    def list(self) -> list[dict[str, Any]]:
        return sorted(self._read().values(),
                      key=lambda row: str(row.get("name", "")).lower())

    @contextmanager
    def _mutation(self):
        """Serialize read/check/replace across threads and processes on a stable sidecar.

        Locking the JSON inode would not work: atomic replacement changes that inode.
        Readers need no lock because they see either complete version of the document.
        """
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.with_suffix(".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(lock, fcntl.LOCK_UN)

    @staticmethod
    def _normalize(preset: dict[str, Any]) -> dict[str, Any]:
        name = " ".join(str(preset.get("name") or "").split())[:60]
        if not name:
            raise TabletopError("TEAM_PRESET_NAME", "Give the team setup a name.")
        teams = preset.get("teams")
        if not isinstance(teams, list) or len(teams) not in (2, 3):
            raise TabletopError("TEAM_PRESET_INVALID", "A team setup has two sides, and maybe neutral people.")
        sides = []
        for index, side in enumerate(teams):
            if not isinstance(side, list) or not (index < 2) <= len(side) <= MAX_FIGHTERS_PER_SIDE:
                raise TabletopError("TEAM_PRESET_INVALID", f"Each side needs one to {MAX_FIGHTERS_PER_SIDE} fighters.")
            members = []
            for member in side:
                pid = str((member or {}).get("pid") or "")
                if not _PROJECT_RE.match(pid):
                    raise TabletopError("TEAM_PRESET_INVALID", "Unknown fighter in the team setup.")
                prefight = [str(item)[:200] for item in (member.get("prefight") or [])][:4] if member.get("prefight") is not None else None
                members.append({"pid": pid, "mode": member.get("mode") or "LOCAL_AUTO", "prefight": prefight})
            sides.append(members)
        arena = preset.get("arena_id")
        return {"name": name, "teams": sides, "arena_id": str(arena)[:200] if arena else None,
                "fight_name": str(preset.get("fight_name") or "")[:120] or None, "computer_skill": preset.get("computer_skill"), "light": preset.get("light")}

    def save(self, preset: dict[str, Any]) -> dict[str, Any]:
        normalized = self._normalize(preset)
        with self._mutation():
            document = self._read()
            if normalized["name"] not in document and len(document) >= self.MAX_PRESETS:
                raise TabletopError("TEAM_PRESET_FULL", "Too many saved team setups; delete one first.")
            document[normalized["name"]] = normalized
            _atomic_write(self.path, (json.dumps(document, indent=1, ensure_ascii=False) + "\n").encode("utf-8"))
        return normalized

    def delete(self, name: str) -> None:
        with self._mutation():
            document = self._read()
            if name not in document:
                raise TabletopError("TEAM_PRESET_NOT_FOUND", self.NOT_FOUND_MESSAGE, 404)
            del document[name]
            _atomic_write(self.path, (json.dumps(document, indent=1, ensure_ascii=False) + "\n").encode("utf-8"))


class SingleTeamPresetStore(TeamPresetStore):
    """Side-independent teams in teams.json; never reads or rewrites legacy presets.json.

    Names have a separate namespace from whole setups. Replacement requires an
    explicit replace flag after the caller confirms the normalized name.
    """

    NOT_FOUND_MESSAGE = "Unknown saved team."

    def __init__(self, root: Path):
        self.path = Path(root) / "teams.json"

    @staticmethod
    def _normalize(preset: dict[str, Any]) -> dict[str, Any]:
        # Reuse the setup member validation, including control and pre-fight choices.
        members = preset.get("members")
        if not isinstance(members, list) or any(not isinstance(member, dict) for member in members):
            raise TabletopError("TEAM_PRESET_INVALID", f"A saved team needs one to {MAX_FIGHTERS_PER_SIDE} fighters.")
        if any(member.get("prefight") is not None and not isinstance(member["prefight"], list) for member in members):
            raise TabletopError("TEAM_PRESET_INVALID", "Casts before the fight must be a list.")
        normalized = TeamPresetStore._normalize({"name": preset.get("name"), "teams": [members, members]})
        return {"name": normalized["name"], "members": normalized["teams"][0]}

    def save(self, preset: dict[str, Any]) -> dict[str, Any]:
        normalized = self._normalize(preset)
        with self._mutation():
            document = self._read()
            if normalized["name"] in document and preset.get("replace") is not True:
                raise TabletopError("TEAM_NAME_EXISTS", "A team with that name already exists. Confirm replacement.", 409)
            if normalized["name"] not in document and len(document) >= self.MAX_PRESETS:
                raise TabletopError("TEAM_PRESET_FULL", "Too many saved teams; delete one first.")
            document[normalized["name"]] = normalized
            _atomic_write(self.path, (json.dumps(document, indent=1, ensure_ascii=False) + "\n").encode("utf-8"))
        return normalized

class TabletopMapStore:
    """Owner maps plus optional read-only shipped editor maps.

    Built-in ids are reserved; the editor must copy a built-in to a new owner id.
    Both sources use the same rasterizer and battlefield conversion.
    """

    def __init__(self, root: Path, builtin_root: Path | None = None):
        self.root = Path(root)
        self.assets = self.root / "assets"
        self.builtin_root = Path(builtin_root) if builtin_root is not None else None

    def _builtin_path(self, map_id: str) -> Path | None:
        self._path(map_id)  # validate before constructing either path
        path = self.builtin_root / f"{map_id}.json" if self.builtin_root else None
        return path if path is not None and path.is_file() else None

    def _assert_editable(self, map_id: str) -> None:
        if self._builtin_path(map_id):
            raise TabletopError("MAP_READ_ONLY", "Copy this built-in map with a new name before editing it.", 409)

    def _path(self, map_id: str) -> Path:
        if not MAP_ID_RE.match(map_id or ""):
            raise TabletopError("MAP_ID_INVALID", "Unknown map.", 404)
        return self.root / f"{map_id}.json"

    def list(self) -> list[dict[str, Any]]:
        rows = []
        paths = {path.stem: path for path in self.root.glob("*.json")}
        if self.builtin_root:
            paths.update({path.stem: path for path in self.builtin_root.glob("*.json")})
        for path in sorted(paths.values()):
            try:
                document = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            rows.append({"map_id": document.get("map_id"), "display_name": document.get("display_name"),
                         "width_squares": document.get("width_squares"), "height_squares": document.get("height_squares"),
                         "walls": len(document.get("walls") or []), "arena_id": MAP_PREFIX + str(document.get("map_id")),
                         "background": (document.get("background") or {}).get("asset"),
                         "builtin": bool(self.builtin_root and path.parent == self.builtin_root)})
            rows[-1].update({key: document[key] for key in ("description", "picker_order") if key in document})
        return sorted(rows, key=arena_picker_order)

    def get(self, map_id: str) -> dict[str, Any]:
        path = self._builtin_path(map_id) or self._path(map_id)
        if not path.is_file():
            raise TabletopError("MAP_NOT_FOUND", "Unknown map.", 404)
        document = normalize_map(json.loads(path.read_text(encoding="utf-8")))
        # The rules squares follow the current rules (bamboo stands block sight), not the ones it was
        # saved under.
        blocked, sight = rasterize(document)
        document["cells"] = {"blocked": sorted(list(cell) for cell in blocked), "sight": sorted(list(cell) for cell in sight)}
        return document

    def save(self, document: dict[str, Any]) -> dict[str, Any]:
        normalized = normalize_map(document)
        self._assert_editable(normalized["map_id"])
        asset = normalized["background"]["asset"]
        if asset and not (self.assets / asset).is_file():
            raise TabletopError("MAP_BACKGROUND_INVALID", "The background image was not uploaded.")
        _check_shared_squares(normalized["objects"])
        blocked, sight = rasterize(normalized)
        for team in ("team1", "team2"):
            normalized["starts"][team] = [spot for spot in normalized["starts"][team] if tuple(spot) not in blocked]
        normalized["cells"] = {"blocked": sorted(list(cell) for cell in blocked), "sight": sorted(list(cell) for cell in sight)}
        _atomic_write(self._path(normalized["map_id"]), (json.dumps(normalized, indent=1) + "\n").encode("utf-8"))
        return normalized

    def delete(self, map_id: str) -> None:
        self._assert_editable(map_id)
        path = self._path(map_id)
        if not path.is_file():
            raise TabletopError("MAP_NOT_FOUND", "Unknown map.", 404)
        path.unlink()

    def save_asset(self, data: bytes, content_type: str) -> str:
        extension = ASSET_TYPES.get(str(content_type).split(";")[0].strip().lower())
        if extension is None:
            raise TabletopError("MAP_BACKGROUND_INVALID", "Upload a PNG, JPEG or WebP image.")
        if not data or len(data) > MAX_ASSET_BYTES:
            raise TabletopError("MAP_BACKGROUND_INVALID", "Images must be under 12 MB.")
        magic = {".png": b"\x89PNG", ".jpg": b"\xff\xd8", ".webp": b"RIFF"}[extension]
        if not data.startswith(magic):
            raise TabletopError("MAP_BACKGROUND_INVALID", "That file is not the image type it claims to be.")
        name = hashlib.sha256(data).hexdigest() + extension
        target = self.assets / name
        if not target.is_file():
            _atomic_write(target, data)
        return name

    def asset_path(self, name: str) -> Path:
        if not re.match(r"^[0-9a-f]{64}\.(png|jpg|webp)$", name or ""):
            raise TabletopError("MAP_BACKGROUND_INVALID", "Unknown image.", 404)
        path = self.assets / name
        if not path.is_file():
            raise TabletopError("MAP_BACKGROUND_INVALID", "Unknown image.", 404)
        return path

    def arenas(self) -> dict[str, dict[str, Any]]:
        result = {}
        for row in self.list():
            arena = self._battlefield(str(row["map_id"]))
            if arena is not None:
                result[row["arena_id"]] = arena
        return result

    def arena(self, arena_id: str) -> dict[str, Any] | None:
        """``arenas().get(arena_id)``, converting only that listed map (a fight uses one)."""
        if not arena_id.startswith(MAP_PREFIX):
            return None
        return self._battlefield(arena_id[len(MAP_PREFIX):])

    def _battlefield(self, map_id: str) -> dict[str, Any] | None:
        """The engine arena for one map, or None when there is none or it no longer converts."""
        try:
            return to_battlefield(self.get(map_id))
        except (TabletopError, KeyError, ValueError):
            return None


# ---------------------------------------------------------------- events
def _dice_groups(roll: dict[str, Any]) -> list[dict[str, int]]:
    match = re.match(r"^\s*(\d+)d(\d+)", str(roll.get("expression") or ""))
    if not match:
        return []
    sides = int(match.group(2))
    kept = [int(value) for value in roll.get("dice") or []]
    for value in roll.get("discarded") or ():  # shown struck out beside the die that counts
        kept.remove(int(value))
    return [{"sides": sides, "value": value} for value in kept]


# Roll reason heads whose die decides something the table should say, instead of the bare "1d2".
# Generic: any interception provider names its die TARGET_INTERCEPT.
_ROLL_PURPOSES = {"TARGET_INTERCEPT": "Which target do you hit?"}


def _roll_kind(reason: str) -> str:
    head = reason.split(":", 1)[0].upper()
    if head.startswith("ATTACK") or "ATTACK" in head:
        return "attack"
    if head.startswith("SAVE") or head.endswith("_SAVE") or "SAVE" in head:
        return "save"
    if "DAMAGE" in head or head.startswith("DAMAGE"):
        return "damage"
    if head == "INITIATIVE":
        return "initiative"
    return "plain"


def dice_rows(rolls: Iterable[dict[str, Any]], names: dict[str, str], definition_names: dict[str, str]) -> list[dict[str, Any]]:
    """Roll records as dice for the table (values come from the engine's roller)."""
    rows = []
    for roll in rolls:
        groups = _dice_groups(roll)
        if not groups:
            continue
        reason = str(roll.get("reason") or "")
        source = next((part for part in reason.split(":") if part.startswith("action:") or part.startswith("system:")), None)
        if source is None:
            match = re.search(r"(action:[^:]+(?::[^:]+)*?)(?::\d+)?$", reason)
            source = match.group(1) if match else None
        label = definition_names.get(source or "", "") if source else ""
        kind = _roll_kind(reason)
        who = names.get(str(roll.get("actor_id")), "")
        # A roll is labelled by what its die decides, never by its dice notation alone.
        purpose = _ROLL_PURPOSES.get(reason.split(":", 1)[0].upper())
        rows.append({
            "roll_id": roll.get("roll_id"), "actor_id": roll.get("actor_id"), "kind": kind, "reason": reason,
            "label": " · ".join(part for part in (who, purpose or label or kind.title()) if part),
            "groups": groups,
            "discarded": [{"sides": 20, "value": int(value)} for value in roll.get("discarded") or []],
            "modifier": int(roll.get("modifier") or 0), "total": int(roll.get("total") or 0),
            "natural": roll.get("natural_result"), "mode": roll.get("mode") or "NORMAL",
            "mode_sources": roll.get('mode_sources') or [],
        })
    return rows


# journal_since is re-exported from combat/journal_feed.py, which reads the
# journal incrementally and returns exactly what this function used to return
# for the same request.


# ---------------------------------------------------------------- sheet and buttons
def _json(value: Any) -> Any:
    if isinstance(value, str) and value[:1] in "[{":
        try:
            return json.loads(value)
        except ValueError:
            return value
    return value


def _signed(value: int) -> str:
    return f"+{value}" if value >= 0 else str(value)


def sheet_summary(sheet: dict[str, Any], *, bundle: dict[str, Any] | None = None) -> dict[str, Any]:
    """The pop-out sheet's data: identity, abilities, saves, skills, defences, resources."""
    from character_sheet.path_display import path_display
    from stage2.ability_changes import published_path_records

    from . import table_advance
    from .ability_checks import passive_score
    from .ability_scores import ability_modifiers, base_scores
    from .sheet_fields import canonical_skill_name, initiative_ability, published_skill_totals, published_total, saving_throw_totals

    identity = sheet.get("identity") or {}
    stats = sheet.get("ability_scores_and_statistics") or {}
    scores = base_scores(sheet)
    ac = _json(stats.get("armor_class"))
    if bundle is not None:
        template = bundle["actor_template"]
        numbers = bundle["actor_numbers"]
        scores.update(bundle.get("effective_ability_scores") or {})
        mods, pb, saves = numbers["ability_mods"], template["proficiency_bonus"], template["saving_throws"]
        skill_totals = bundle.get("skills") or {}
        armor_class, initiative = template["armor_class"], template["initiative_bonus"]
        attack_bonus, save_dc = numbers["attack_bonus"], numbers["save_dc"]
        hp = {"maximum": template["maximum_hp"]}
        if template.get("initial_hp") is not None:
            hp["current"] = template["initial_hp"]
    else:
        mods, pb = ability_modifiers(sheet), published_total(identity.get("proficiency_bonus"), default=2)
        saves = saving_throw_totals(stats, mods, pb)
        skill_totals = published_skill_totals(stats, mods)
        if isinstance(ac, dict):
            raw_ac = ac.get("value") if ac.get("value") is not None else ac.get("base_value")
        else:
            raw_ac = ac
        armor_class = published_total(raw_ac, default=10)
        initiative_row = _json(stats.get("initiative")) or {}
        initiative = published_total(initiative_row.get("bonus"), default=mods.get(initiative_ability(initiative_row), 0))
        attack_bonus, save_dc = (published_total(raw) if raw not in (None, "") else None
                                 for raw in (stats.get("technique_attack_bonus"), stats.get("technique_save_dc")))
        hp = {"maximum": _maximum_hit_points(stats)}
    labels = {}
    for row in _json(stats.get("skills")) or []:
        if isinstance(row, dict) and row.get("skill"):
            labels.setdefault(canonical_skill_name(row["skill"]), row.get("proficiency") or "none")

    def check_bonus(name: str, ability: str) -> int:
        return skill_totals.get(canonical_skill_name(name), mods.get(ability, 0))

    skills = [{"skill": name, "ability": ability, "bonus": check_bonus(name, ability),
               "proficiency": labels.get(name, "none")} for name, ability in SKILLS]
    passive = {name.lower(): passive_score(check_bonus(name, ability))
               for name, ability in SKILLS if name in ("Perception", "Investigation", "Insight")}
    speed = _json(stats.get("speed")) or {}
    resource = _json(stats.get("primary_resource")) or {}
    paths = identity.get("paths") or []
    circuit = next((row for row in (bundle or {}).get("typed_passives", ()) if row["block"] == "circuit"), None)
    if circuit:
        from .wheel_moves import form_values
        n = form_values(circuit["numbers"]["cl"], pb)["$N"]
    owned = table_advance.known(sheet)
    path_key_abilities = []
    for path_id in owned["paths"]:
        record = published_path_records().get(path_id)
        if not record:
            continue
        key = path_keys.sheet_key(sheet, path_id)
        if key in ABILITIES:
            path_key_abilities.append({"path": record["display_name"], "key_ability": key,
                                       "modifier": mods.get(key, 0)})
    return {
        "name": identity.get("display_name") or identity.get("name") or "Character",
        "concept": identity.get("concept"),
        **path_display(sheet),
        "species": identity.get("species"), "size": identity.get("size"),
        "path": identity.get("path"), "paths": [row.get("display_name") for row in paths if isinstance(row, dict)],
        "cultivation_level": identity.get("cultivation_level"), "realm": identity.get("realm_display") or identity.get("realm"),
        "key_ability": identity.get("key_ability"),
        "path_key_abilities": path_key_abilities,
        "proficiency_bonus": pb,
        "abilities": [{"ability": key, "name": ABILITY_NAMES[key], "score": scores.get(key, 10),
                       "modifier": mods.get(key, 0)} for key in ABILITIES],
        "saves": [{"ability": key, "bonus": saves.get(key, 0)} for key in ABILITIES],
        "skills": skills,
        "passive": passive,
        "armor_class": armor_class,
        "armor_note": (ac.get("calculation") if isinstance(ac, dict) else None),
        "starting_loadout": ((bundle or {}).get("carrying") or {}).get("starting_loadout"),
        "hit_points": hp,
        "speed_ft": int(speed.get("walking_ft") or 30),
        "initiative": initiative,
        "technique_attack_bonus": attack_bonus,
        "technique_save_dc": save_dc,
        "resource": {"name": resource.get("name") or "Qi", "maximum": int(resource.get("maximum") or 0)},
        "resources": compiled_resource_pools(resource, bundle),
        **({"circuit": {"order": circuit["order"], "center": circuit["center"], "n": n}} if circuit else {}),
    }


def _maximum_hit_points(stats: dict[str, Any]) -> int:
    """Refuse a sheet without valid maximum HP, just as admission does."""
    from .sheet_fields import maximum_hp

    maximum = maximum_hp(stats)
    if maximum is not None:
        return maximum
    raise TabletopError("TABLETOP_HIT_POINTS_MISSING",
                        "This character has no maximum Hit Points on their sheet, so they cannot take part. "
                        "Ask the Game Master to fix their hit points.", 409)


def _pools(resource: dict[str, Any]) -> list[dict[str, Any]]:
    """Every cultivation pool, primary first: a Body + Spirit character has Stamina and Resonance."""
    pools = [{"name": resource.get("name") or "Qi", "maximum": int(resource.get("maximum") or 0)}]
    for definition in resource.get("definitions") or []:
        name = str((definition or {}).get("name") or "")
        limit = definition.get("max") if definition.get("max") is not None else definition.get("maximum")
        if name and limit is not None and name.lower() not in {pool["name"].lower() for pool in pools}:
            pools.append({"name": name, "maximum": int(limit or 0)})
    return pools


def compiled_resource_pools(resource: dict[str, Any], bundle: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Sheet cultivation pools plus compiled named Path/Subpath pools.

    TabletopService supplies its sealed compilation. Named pools use the shared
    player label and true compiled capacity, so spending abilities have a visible
    resource even when the authored sheet has no separate resource definition.
    Missing bundle preserves the ordinary primary/secondary cultivation display.
    Uses counters remain on their ability buttons rather than becoming pools.
    """
    from .resource_labels import resource_name
    pools = _pools(resource)
    seen = {row['name'].casefold() for row in pools}
    for row in ((bundle or {}).get('actor_template') or {}).get('resources') or []:
        ident = str(row.get('resource_id') or '')
        name = resource_name(ident)
        if ident.startswith('resource:named.') and name.casefold() not in seen:
            pools.append({'name': name, 'maximum': int(row['maximum']), 'resource_id': ident})
            seen.add(name.casefold())
    return pools


def _economy_group(economy: str) -> str:
    from .action_economy import group_for
    return group_for(economy)


def _cost_text(costs: Iterable[Any]) -> str:
    parts = []
    for row in costs or []:
        resource, amount = (row[0], row[1]) if isinstance(row, (list, tuple)) else (row.get("resource_id"), row.get("amount"))
        resource = str(resource)
        if resource.startswith("resource:uses."):
            parts.append("1 use")
        else:
            parts.append(f"{amount} {resource.split('.')[-1].replace('_', ' ').title()}")
    return ", ".join(parts)


def attack_to_hit(typed: dict[str, Any]) -> int:
    """The first attack roll's shown bonus: the ordinary bonus plus a composed pre-roll modifier.

    `numbers.attack_bonus` stays the fighter's own number (other consumers and saved fights read it), so a
    modifier's printed "-5 to the attack roll" is folded here only for display. The executor applies the same
    `first_roll_bonus` to its first roll (combat/typed_executor.py), so the button cannot promise a number the
    fight will not roll.
    """
    numbers = typed.get("numbers") or {}
    attack = next((row for row in typed.get("effects") or []
                   if isinstance(row, dict) and row.get("type") == "attack"), {})
    return int(attack.get("to_hit") or numbers.get("attack_bonus") or 0) + int(attack.get("first_roll_bonus") or 0)


def damage_text(typed: dict[str, Any], cl: int) -> str:
    """Compiled damage for tabletop buttons and combat.action_text; presentation only.

    A composer's first-hit damage bonus ("Hit: Deal +10 damage" from Brutal Strike)
    belongs in the same line as the weapon dice, not in a second packet: add it once, to the first damage this
    action deals on a hit. Its source is on the row's name and its pre-roll row; the number here must match what
    the executor rolls, which is why the fold is read from the same compiled attack.
    """
    from factory_authoring.typed_mechanics import dice_for_cl
    from .display_values import display_formula_value, log_display_formula_once, type_choice

    weapon = typed.get("weapon") or {}
    texts = []
    numbers = typed.get("numbers") or {}
    attack = next((row for row in typed.get("effects") or []
                   if isinstance(row, dict) and row.get("type") == "attack"), None)
    first_hit = [int((attack or {}).get("first_hit_damage") or 0) if attack else 0]

    def take_first_hit() -> int:
        amount, first_hit[0] = first_hit[0], 0
        return amount

    def walk(effects: list[dict[str, Any]], *, on_attack_hit: bool = False) -> None:
        # Plug-in effects may use on_hit/on_fail for a named outcome instead
        # of a nested typed packet. Only effect lists contain damage to total.
        if not isinstance(effects, (list, tuple)):
            return
        for effect in effects or []:
            if not isinstance(effect, dict):
                continue
            if effect.get("type") == "damage":
                if effect.get("weapon_damage") and (weapon.get("damage") or weapon.get("fixed_damage") is not None):
                    dice = weapon["damage"]
                    extra = take_first_hit() if on_attack_hit else 0
                    if weapon.get("fixed_damage") is not None:
                        amount = str(int(weapon["fixed_damage"]) + extra)
                    else:
                        modifier = int(dice.get("modifier") or 0) + extra
                        amount = f"{dice['count']}d{dice['sides']}{_signed(modifier) if modifier else ''}"
                    texts.append(f"{amount} "
                                 f"{str(weapon.get('damage_type') or '').lower()}".strip())
                else:
                    dice = dice_for_cl(effect.get("dice_by_cl"), cl) or effect.get("dice")
                    if isinstance(dice, dict) and dice.get("sides"):
                        bonus = int(dice.get("bonus") or 0) + int(effect.get("flat") or 0) + (take_first_hit() if on_attack_hit else 0)
                        unresolved = []
                        addition = stored = ""
                        for field, formula in (("bonus_formula", dice.get("bonus_formula")),
                                               ("count_formula", dice.get("count_formula")),
                                               ("formula", effect.get("formula"))):
                            if not formula:
                                continue
                            # Context.dice only consults count_formula for a missing count.
                            if field == "count_formula" and dice.get("count") is not None:
                                continue
                            if field == "count_formula" and str(formula).startswith("held_in_"):
                                stored = formula.removeprefix("held_in_").replace("_", " ").title()
                                continue
                            if field == "formula":
                                addition = {"mount_str": "your mount's Strength modifier", "trigger_damage": "the triggering damage",
                                            "excess": "the unused damage reduction"}.get(formula)
                                if str(formula).startswith("self_mod_") and not numbers.get("ability_mods"):
                                    addition = f"your {ABILITY_NAMES[formula.removeprefix('self_mod_').upper()]} modifier"
                                if addition:
                                    continue
                            try:
                                value = display_formula_value(str(formula), numbers,
                                                               attack_ability_modifier=weapon.get("ability_modifier"))
                                if field == "count_formula":
                                    dice = {**dice, "count": value}
                                else:
                                    bonus += value
                            except Exception as exc:
                                log_display_formula_once(str(formula), exc)
                                unresolved.append(field)
                        count = int(dice.get("count") or 0)
                        if stored:
                            label = f"1d{dice['sides']} per point stored in {stored}{_signed(bonus) if bonus else ''}"
                        elif "count_formula" in unresolved:
                            label = f"damage dice decided when it hits{_signed(bonus) if bonus else ''}"
                        elif count < 1 or int(dice["sides"]) < 2:
                            label = str(bonus)
                        else:
                            label = f"{count}d{dice['sides']}{_signed(bonus) if bonus else ''}"
                        if any(field != "count_formula" for field in unresolved):
                            label += " + a bonus decided when it hits"
                        kinds = type_choice(effect.get("damage_types"))
                        if addition:
                            label = f"{label} + {addition}" if label != "0" else addition
                            kinds = f"({kinds})" if kinds else ""
                        texts.append(f"{label} {kinds}".strip())
                    elif effect.get("flat") == "$drained":
                        texts.append(f"as much {type_choice(effect.get('damage_types'))} as it drained")
                    elif effect.get("flat"):
                        texts.append(f"{int(effect['flat']) + (take_first_hit() if on_attack_hit else 0)} "
                                     f"{type_choice(effect.get('damage_types'))}".strip())
            # "otherwise": what a hit deals to anybody the condition before it does not name.
            for key in ("on_hit", "on_fail", "otherwise"):
                walk(effect.get(key) or [], on_attack_hit=on_attack_hit or (effect is attack and key == "on_hit"))

    # A Grapple or Shove deals no damage of its own; the attacks left in the same action have their own buttons.
    walk((typed.get("effects") or [])[:1 if typed.get("unarmed_option") else None])
    return " + ".join(texts)


# Hover text for buttons with no rules entry of their own.
BASIC_DESCRIPTIONS = {
    "Dash": "Gain extra movement equal to your speed for the rest of this turn.",
    "Dodge": "Until the start of your next turn, attack rolls against you have disadvantage if you can see the attacker, "
             "and you make Dexterity saving throws with advantage.",
    "Disengage": "Your movement doesn't provoke opportunity attacks for the rest of this turn.",
    "Ready": READY_TEXT,
    "Hold Position": "Hold your ground once on your turn, without spending an Action or movement. You can still take other actions or end your turn.",
    "End Turn": "End your turn. Unused movement and actions are lost.",
    "Hide": "Only while no enemy can see you (darkness, a thick cloud, behind a wall or out of sight): a DC 15 Dexterity (Stealth) "
            "check. On a success you are Hidden -- your attacks have Advantage and attacks against you Disadvantage -- and your "
            "total is the DC to find you. It ends when you attack, an enemy finds you, or you end a move in an enemy's plain view.",
    "Search": "A Wisdom (Perception) check against each hidden enemy's Stealth total; the ones you beat are found. Where sound is "
              "dimmed (Pure Darkness) it has Disadvantage.",
    "Initiative": "Roll a d20 plus your Dexterity modifier to set the order of turns in this fight. The higher roll acts first, "
                  "and every creature rolls again at the start of a new fight.",
}

# The engine's own built-in actions are content rules rather than a character's ability, so they carry no authority
# entry and engine_button_description() is empty for them. This says which engine action is which line above, so the
# text stays written once (BASIC_DESCRIPTIONS) and both the sheet and the table menu can find it by source id: the
# sheet builds these buttons itself, while the menu reads them back out of the engine's catalog and candidates
# (gate2_engine.py offers "system:combat.hold_position" as a HOLD_POSITION candidate, not a catalog action, and
# labels it "Hold position").
SYSTEM_ACTION_DESCRIPTIONS = {
    "system:combat.dash": BASIC_DESCRIPTIONS["Dash"],
    "system:combat.dodge": BASIC_DESCRIPTIONS["Dodge"],
    "system:combat.disengage": BASIC_DESCRIPTIONS["Disengage"],
    "system:combat.ready": BASIC_DESCRIPTIONS["Ready"],
    "system:combat.hold_position": BASIC_DESCRIPTIONS["Hold Position"],
    "turn:end": BASIC_DESCRIPTIONS["End Turn"],
}


def _shape_button(row: dict[str, Any]) -> dict[str, Any]:
    """An area talent as a sheet row under its ability ("+ Numbing Darkness"): choosing it is free and lasts until changed (combat/zones.py _shaped)."""
    parameters = row.get("parameters") or {}
    talents = list(parameters.get("shape_talents") or [])
    name = str(parameters.get("zone_name") or "area")
    return {
        "id": f"act:{row['source_definition_id']}", "label": row["display_name"], "group": "actions", "kind": "combat", "economy": "NONE",
        "combat": {"source_definition_id": row["source_definition_id"], "target_kind": "SELF"}, "roll": None,
        "detail": {"cost": _cost_text(list((parameters.get("shape_costs") or {}).items())) or None, "damage": parameters.get("shape_summary") or None},
        "tags": ["shape"], "source": "auto",
        "description": engine_button_description(row),
        "variant_of": f"act:{parameters.get('shape_of')}",
        # The sheet shows this row inside the card of its ability (entries.js buildEntries).
        "parent": parameters.get("shape_of"),
        "modifier": {"id": "+".join(talents) or "plain", "name": parameters.get("shape_label"), "precondition": "", "description": engine_button_description(row)},
        "shape": {"zone": parameters.get("zone_shape"), "zone_name": name, "talents": talents, "default": bool(parameters.get("shape_default"))},
    }


def _augment_button(row: dict[str, Any], loadouts: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """An augment as a sheet row under its ability ("+ Greater Darkness"): turned on or off for the ability's next uses,
    any number together (combat/loadout.py)."""
    parameters = row.get("parameters") or {}
    base, key = parameters["augment_toggle"], parameters["augment_key"]
    from factory_authoring.record_display import record_display
    display = record_display(key)
    costs = next((augment.get("costs") or [] for augment in (loadouts.get(base) or {}).get("augments") or [] if augment["key"] == key), [])
    return {
        "id": f"act:{row['source_definition_id']}", "label": row["display_name"], "group": "actions", "kind": "combat", "economy": "NONE",
        "combat": {"source_definition_id": row["source_definition_id"], "target_kind": "SELF"}, "roll": None,
        "detail": {"cost": _cost_text(costs) or None}, "tags": ["augment"], "source": "auto",
        "description": engine_button_description(row),
        "variant_of": f"act:{base}", "augment": True,
        # Same ability id as `.parent` on a Blossom picker: the sheet nests this row under its ability.
        "parent": base,
        "modifier": {"id": key, "name": parameters.get("augment_name"), "precondition": "", "description": display["text"] if display else ""},
    }


def _variant_fields(typed: dict[str, Any]) -> dict[str, Any]:
    """A choice made by an optional modifier ("Water Lash + Water Whip") points at the ability it
    changes; one option of a "Choose one" ability carries ``option_of`` instead --
    there is no single base action for it to be a variant of, since the all-options action is never
    compiled (combat/factory_compiler.py)."""
    out: dict[str, Any] = {}
    modifier = typed.get("modifier") or {}
    if typed.get("variant_of") and modifier:
        from factory_authoring.record_display import record_display
        display = record_display(modifier.get("id"))
        text = display["text"] if display else ""
        out["variant_of"] = f"act:{typed['variant_of']}"
        out["modifier"] = {"id": modifier.get("id"), "name": modifier.get("name"), "precondition": modifier.get("precondition") or "",
                           "description": text}
    if typed.get("option_of"):
        out["option_of"] = str(typed["option_of"])
        out["option_label"] = str(typed.get("option_label") or "")
    return out


def _button_description(typed: dict[str, Any], detail: dict[str, Any], group: str) -> str:
    """The ability's rules text from the typed authority, or a plain summary of a weapon attack."""
    text = (_authority_index().get(str(typed.get("forged_from") or typed.get("source") or "")) or {}).get("description") or ""
    if text:
        return text
    if group == "attacks" and detail.get("to_hit"):
        attacks = f", {detail['attacks']} attacks per Action" if (detail.get("attacks") or 1) > 1 else ""
        reach = f" ({detail['range']})" if detail.get("range") else ""
        return (f"Weapon attack{reach}: roll 1d20{detail['to_hit']} against the target's Armor Class{attacks}. "
                f"On a hit, deal {detail.get('damage') or 'the weapon damage'}.")
    return ""


def saving_throw_text(save: dict[str, Any] | None, numbers: dict[str, Any]) -> str | None:
    """Display compiled save alternatives in words, without changing resolution."""
    if not save:
        return None
    ability = str(save.get("ability") or "").upper()
    words = " or ".join(ABILITY_NAMES.get(part, part.capitalize()) for part in ability.split("_OR_"))
    dc = numbers.get("save_dc")
    return f"{words} save" + (f", DC {dc}" if dc is not None else "")


def _measured_from(effects: list[dict[str, Any]], names: dict[Any, str]) -> str:
    """" from the Domain Armament": what the range is counted from when an ability always starts at an area or mark of the user's."""
    row = next((row for row in effects if row.get("type") == "origin_choice" and row.get("only") and not row.get("within")), {})
    area = row.get("area_source")  # its printed name; a second Armament ("...+twin_armament") has only its button's
    place = (_authority_index().get(area) or {}).get("name") or names.get(area) if area else row.get("mark")
    return f" from the {place}" if place else ""


def _area_text(typed: dict[str, Any], cl: int) -> str | None:
    """Use the compiled footprint or its printed evidence; never print nullable feet."""
    area = typed.get("area") or {}
    if not area:
        return None
    size = area.get("size_ft")
    for low, high, feet in area.get("size_ft_by_cl") or []:
        if int(low) <= cl <= int(high):
            size = feet
            break
    shape = str(area.get("shape") or "area").replace("_", " ")
    if size is not None:
        return f"{size}-foot {shape}" + (" originating from you" if shape == "cone" else "")
    evidence = next((effect.get("evidence") for effect in _all_effects(typed.get("effects") or [])
                     if effect.get("type") == "zone" and effect.get("evidence")), None)
    return str(evidence or area.get("text") or area.get("evidence") or "Choose the footprint described in the full rules.")


def _compiled_description(row: dict[str, Any]) -> str:
    """General fallback for generated actions: printed source, then compiled evidence.

    Plug-ins supply contextual rules through button_description before this fallback.
    No effect identifiers are exposed and rules are never invented when evidence is absent.
    """
    from .display_text import printed_headers
    typed = (row.get("parameters") or {}).get("typed") or {}
    attack = next((effect for effect in typed.get('effects') or [] if effect.get('type') == 'attack'), None)
    if attack:
        numbers = typed.get('numbers') or {}
        detail = {'to_hit': _signed(attack_to_hit(typed)),
                  'attacks': int(attack.get('count') or 1),
                  'range': f"{row['range_ft']} ft" if row.get('range_ft') else None,
                  'damage': damage_text(typed, int(numbers.get('cl') or 1)) or None}
        return _button_description(typed, detail, 'attacks')
    index = _authority_index()
    source = str(typed.get("forged_from") or typed.get("source") or "")
    suffix = str(row.get("source_definition_id") or "").split(".", 2)[-1]
    key = next((candidate for candidate in (source, suffix) if candidate in index), None)
    if key is None and not source:
        # A match must be a dot-delimited prefix. Check longest first without
        # sorting/scanning thousands of unrelated authority entries per button.
        candidate = suffix
        while "." in candidate:
            candidate = candidate.rsplit(".", 1)[0]
            if candidate in index:
                key = candidate
                break
    if key is None:
        wanted = " ".join(str(row.get("display_name") or "").lower().split())
        key = _mechanic_key(wanted)
    text = (index.get(key or "") or {}).get("description")
    if text:
        # The same printed header cleanup the status hovers get, so a fight button's
        # tooltip never prints "Cost: None" or a run-together header line either.
        return printed_headers(text)
    evidence = list(dict.fromkeys(str(effect["evidence"]) for effect in _all_effects(typed.get("effects") or [])
                                  if effect.get("evidence")))
    return "\n".join(evidence)


def engine_button_description(row: dict[str, Any]) -> str:
    """Shared action text interface with tabletop's compiled-evidence fallback.

    The printed rules are stated with the cost this button is really charged (decision_text.cost_as_charged),
    so a button never shows one figure while the fight log charges another.
    """
    from .action_text import action_display, action_card_text, describe_action
    from .decision_text import cost_as_charged
    from .turn_uses import usage_explanations

    from .settings_service import is_setting_action
    display = action_display(row)
    text = action_card_text(row, display)[0] if display else describe_action(row, fallback=_compiled_description)
    if not display and not is_setting_action(row):
        text = cost_as_charged(text, row.get("costs"))
    typed = (row.get('parameters') or {}).get('typed') or {}
    names = _AuthorityNames(_authority_index())
    usage = usage_explanations(typed, names, row.get('display_name') or 'This action')
    return ' '.join(part for part in (typed.get('inward_line'), _text_only_sentence(row), text, _variant_cost_sentence(row, typed), usage) if part)


def text_only(row: dict[str, Any]) -> bool:
    """The compiler's mark for an ability the fight has no effect for: using it pays its cost and shows its text."""
    from .settings_service import is_setting_action
    return 'gm_text' in ((row.get('parameters') or {}).get('typed') or {}) and not is_setting_action(row)


def _text_only_sentence(row: dict[str, Any]) -> str:
    return "The fight shows this ability's text only: using it pays the cost and nothing else happens." if text_only(row) else ''


def _variant_cost_sentence(row: dict[str, Any], typed: dict[str, Any]) -> str:
    """State the compiled base + modifier total, not just the base record's cost."""
    modifier = typed.get('modifier') or {}
    if not typed.get('variant_of') or not modifier.get('name'):
        return ''
    stated = _cost_text(row.get('costs') or [])
    return f"This version costs {stated} in total." if stated else ''


def engine_button_description_for_name(name: str, source_definition_id: str = "",
                                       parameters: dict[str, Any] | None = None) -> str:
    """Resolve generated menu rows to printed rules or plain item handling without exposing IDs."""
    label = " ".join(str(name or "").split())
    source = str(source_definition_id or "")
    basic_label = next((text for key, text in BASIC_DESCRIPTIONS.items() if key.lower() == label.lower()), None)
    if basic_label:
        return basic_label
    if ".item_drop." in source:
        return "Drop this item in your space. Dropping it costs no action; it can be picked up again."
    if ".item_pickup." in source:
        return "Pick up this item from a nearby space to carry it again."
    feature, separator, mode = label.partition(":")
    setting_only = bool((parameters or {}).get("setting_only"))
    mode_label = mode.strip().partition("(")[0].strip() if separator else ""
    mode_id = _mechanic_key(" ".join(mode_label.lower().split()))
    from factory_authoring.record_display import record_display
    display = record_display(mode_id)
    if display:
        return display["text"]
    basic_mode = next((text for key, text in BASIC_DESCRIPTIONS.items()
                       if key.lower() == mode_label.lower()), None)
    if basic_mode:
        if setting_only:
            return (f"Free choice, kept until you change it: choose {mode_label} for {feature.strip()}. "
                    f"This selects how the feature works when it next applies.\n\nFor {mode_label}: {basic_mode}")
        return f"For {mode_label}: {basic_mode}"
    if mode_label.lower() == "off":
        return f"Turn off this choice. No {feature.strip()} option is active until you choose one."
    wanted = " ".join(feature.lower().split()) if separator else " ".join(label.lower().split())
    mechanic_id = _mechanic_key(wanted)
    if mechanic_id is None:
        wanted_words = _name_words(feature)
        source_words = _name_words(source.partition("typed.")[2])
        candidates = [(len(source_words & authority_words), key) for key, authority_words in _mechanic_words().items()
                      if wanted_words <= authority_words] if wanted_words else []
        if candidates:
            best = max(score for score, _ in candidates)
            matches = [key for score, key in candidates if score == best]
            if len(matches) == 1:
                mechanic_id = matches[0]
    display = record_display(mechanic_id, mode.strip())
    return display["text"] if display else (f"{feature}: {mode_label} · Free setting." if setting_only and mode_label else "")


def engine_button_layout(row: dict[str, Any], *, fallback_text: str = "") -> dict[str, Any]:
    """Read-only layout with compiled fallback and usage clocks.

    ``fallback_text`` carries the shared menu's resolved built-in/setting/name rule
    when the row has no printed or compiled text, so a title-only hover never hides
    that rule. Empty by default; no saved row or existing caller is changed.
    """
    from .action_text import layout_action
    from .turn_uses import usage_explanations

    typed = (row.get('parameters') or {}).get('typed') or {}
    names = _AuthorityNames(_authority_index())
    usage = usage_explanations(typed, names, row.get('display_name') or 'This action')
    return layout_action(row, fallback=lambda item: _compiled_description(item) or fallback_text,
                         extra=[part for part in (typed.get("inward_line"), _text_only_sentence(row), _variant_cost_sentence(row, typed), usage) if part])


def _toggle_description(name: str, bundle: dict[str, Any], *, owned_ids: frozenset[str] | None = None) -> str:
    """A plug-in's choice button ("Hidden Strike: Sever Awareness", "Heavy-Gold Rebuke: Push 5 ft") has no rules text of its
    own: show its feature's, and which option this button picks."""
    key = _toggle_owner(name, bundle, owned_ids=owned_ids)
    from factory_authoring.record_display import record_display
    display = record_display(key, str(name).partition(":")[2].strip())
    if not display:
        return ""
    from .display_text import clean
    return clean(display["text"] + f"\n\nSource ability: {display['title']}.")


def _toggle_owner(name: str, bundle: dict[str, Any], *, owned_ids: frozenset[str] | None = None) -> str | None:
    """The mechanic id a "Feature: option" button belongs to, preferring the character's own abilities."""
    feature, _, option = str(name).partition(":")
    if not option:
        return None
    wanted = " ".join(feature.lower().split())
    # The character's own abilities: every compiled action id carries its record id (action:typed.<short>.<record>).
    if owned_ids is None:
        owned = {str(row.get("source_definition_id") or "").split(".", 2)[-1] for row in bundle.get("action_catalog") or []}
        owned |= {str(key) for key in (bundle.get("owned_ids") or bundle.get("mechanic_ids") or [])}
    else:
        owned = owned_ids
    names = _mechanic_names()
    index = _authority_index()
    # The table rebuilds every button on every refresh; answering this from scratch scanned the whole authority
    # against every owned id per button (~150 million checks per refresh in a 15-creature fight).
    # The answer depends only on the button name, the owned ids and the authority files, so remember it.
    owned_key = frozenset(owned)
    from .factory_compiler import TYPED_AUTHORITY
    cache_key = (name, owned_key, TYPED_AUTHORITY)
    if cache_key in _TOGGLE_OWNERS:
        return _TOGGLE_OWNERS[cache_key]
    mine_key = (owned_key, TYPED_AUTHORITY)
    if mine_key not in _OWNED_KEYS:
        if len(_OWNED_KEYS) > 256:
            _OWNED_KEYS.clear()
        # Exactly the keys that are an owned id or a string prefix of one, so
        # key in owned_prefixes <=> key in owned or any(own.startswith(key)).
        # Checking every index key against every owned id was quadratic in the
        # authority/catalogue sizes; a set of every prefix is linear in the ids.
        owned_prefixes: set[str] = set()
        for own in owned:
            original = str(own)
            owned_prefixes.update(original[:stop] for stop in range(len(original) + 1))
        _OWNED_KEYS[mine_key] = {key for key in index if key in owned_prefixes}
    owned_records = _OWNED_KEYS[mine_key]
    matches = [key for key, row in names.items() if row == wanted]
    if not matches:
        # A button named for part of an ability's name belongs to the ability whose name contains the button's.
        matches = sorted((key for key, row in names.items() if f" {wanted} " in f" {row} "), key=lambda key: len(names[key]))
    mine = lambda key: key in owned_records or key in owned or any(own.startswith(key) for own in owned)
    key = next((key for key in matches if mine(key)), matches[0] if matches else None)
    if key is None:
        # "Suppressing Vein: ...", "Trap form: ..." name a part of an ability: the character's ability whose text names it.
        key = next((key for key in sorted(owned_records)
                    if wanted in " ".join(str((index[key] or {}).get("description") or "").lower().split())), None)
    if len(_TOGGLE_OWNERS) > 20000:
        _TOGGLE_OWNERS.clear()
    _TOGGLE_OWNERS[cache_key] = key
    return key


_TOGGLE_OWNERS: dict[tuple, str | None] = {}
_OWNED_KEYS: dict[tuple, set[str]] = {}


def _mechanic_names() -> dict[str, str]:
    """mechanic id -> its name, lower case."""
    from .factory_compiler import TYPED_AUTHORITY
    return _names_of(TYPED_AUTHORITY)


@lru_cache(maxsize=None)
def _names_of(authority: Path) -> dict[str, str]:
    return {key: " ".join(str(row["name"] or "").lower().split()) for key, row in _authority_index_of(authority).items()}


def _name_words(value: str) -> set[str]:
    return {token[:6] for token in re.findall(r"[a-z]+", value.lower())}


@lru_cache(maxsize=None)
def _words_of(authority: Path) -> dict[str, set[str]]:
    """mechanic id -> the words of its id and name."""
    return {key: _name_words(key.replace("_", " ") + " " + name) for key, name in _names_of(authority).items()}


@lru_cache(maxsize=None)
def _keys_by_name(authority: Path) -> dict[str, str]:
    """lower-case name -> the first mechanic id printed with it."""
    first: dict[str, str] = {}
    for key, name in _names_of(authority).items():
        first.setdefault(name, key)
    return first


def _mechanic_words() -> dict[str, set[str]]:
    from .factory_compiler import TYPED_AUTHORITY
    return _words_of(TYPED_AUTHORITY)


def _mechanic_key(name: str) -> str | None:
    from .factory_compiler import TYPED_AUTHORITY
    return _keys_by_name(TYPED_AUTHORITY).get(name)


class _AuthorityNames:
    """Read-only name projection for usage text; avoid a full map per button.

    turn_uses.usage_explanations only asks for referenced modifier names. Reading
    those directly keeps current snapshot values, including missing/None names.
    """
    def __init__(self, rows: dict[str, dict[str, Any]]) -> None:
        self.rows = rows

    def get(self, key: Any) -> Any:
        return (self.rows.get(key) or {}).get("name")


def _all_effects(effects: list[Any]):
    for effect in effects or []:
        if isinstance(effect, dict):
            yield effect
            for branch in ("on_hit", "on_miss", "on_fail", "on_success", "effects"):
                yield from _all_effects(effect.get(branch))


def setting_button_description(row: dict[str, Any], bundle: dict[str, Any], description: str = "", *,
                               owned_ids: frozenset[str] | None = None) -> str:
    """Shared plain selector text for table buttons and persisted setting statuses.

    General presentation seam: callers supply an owned setting action and its
    compiled bundle. No ability ids are interpreted and no fight state changes.
    """
    from .option_text import setting_text
    return description or setting_text(row, _toggle_description(row["display_name"], bundle, owned_ids=owned_ids))


def untyped_button_text(row: dict[str, Any], bundle: dict[str, Any] | None = None, *,
                        owned_ids: frozenset[str] | None = None) -> str:
    """The printed rule text of a button that has no rules entry of its own.

    Three kinds reach a player with nothing at all (140 labels, including the four universal actions):
    the engine's built-in actions, a plug-in's "Feature: option" toggle, and a standing choice the player keeps
    until they change it. Each takes its text from the owner-facing source that already exists -- BASIC_DESCRIPTIONS /
    SYSTEM_ACTION_DESCRIPTIONS, the owning feature's authority entry, or the plug-in's own setting_description.

    Shared by the sheet's auto_buttons and the table menu (tabletop_service._menu_descriptions) so both surfaces
    show the same words. Inert for a row that has its own text: a character owning none of these gets "" and its
    buttons are unchanged. `bundle` is the compiled character bundle, needed to find which feature a toggle
    belongs to; without it only the built-in actions can be described.

    ``owned_ids`` optionally supplies the bundle's already-normalized complete
    ownership set for a read-only refresh. Rebuild it when the catalog changes;
    no ownership or rule answer is retained beyond the existing keyed resolver.
    """
    from .settings_service import is_setting_action

    name = str(row.get("display_name") or "")
    text = SYSTEM_ACTION_DESCRIPTIONS.get(str(row.get("source_definition_id") or "")) or BASIC_DESCRIPTIONS.get(name) or ""
    if text or bundle is None:
        return text
    if is_setting_action(row):
        return setting_button_description(row, bundle, owned_ids=owned_ids)
    return _toggle_description(name, bundle, owned_ids=owned_ids)


def _weapon_copy_meta(row: dict[str, Any]) -> dict[str, Any] | None:
    """Physical-copy identity for one compiled weapon attack row (None for everything else).

    A Thrown stack compiles one action per copy: ``.weapon.biao_qiang`` and
    ``.weapon.biao_qiang.copy2`` (thrown_equipment.copies).  The sheet draws one
    row per weapon kind, so keep the copy ids underneath for inventory, saves
    and the table while the display side groups them.
    """
    source = str(row.get("source_definition_id") or "")
    typed = (row.get("parameters") or {}).get("typed") or {}
    weapon = typed.get("weapon")
    implement = str((weapon.get("implement_id") if isinstance(weapon, dict) else "") or typed.get("source") or "")
    if (not implement or ".weapon." not in source or source.startswith("system:")
            or source.endswith((".pickup", ".drop"))):
        return None
    match = re.search(r"\.copy(\d+)(?=[.#]|$)", source)
    number = int(match.group(1)) if match else 0
    # Same physical weapon in the same mode (attack, thrown, Batter, ...): copies
    # differ only by the compiler's .copyN inventory suffix.
    group = re.sub(r"\.copy\d+(?=[.#]|$)", "", source)
    # The carried action behind an attack/thrown/Batter row: a maneuver names its
    # base action, a thrown action drops its mode tag.  Possession (and the
    # table's weapon_copies) lists these base actions, not their variants.
    possession = str(typed.get("maneuver_of") or source).split("#", 1)[0]
    return {"implement_id": implement, "group": group, "copy": number, "possession": possession}


def collapse_weapon_copies(buttons: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Draw one sheet row per weapon kind, with its physical copy ids underneath.

    ``.copyN`` actions stay in the bundle (inventory, AI, saved combos and the
    table's own menu); only the sheet presentation collapses them.  Rows that
    have no copies are returned unchanged.
    """
    groups: dict[str, list[dict[str, Any]]] = {}
    for button in buttons:
        meta = button.get("weapon_copy")
        if meta:
            groups.setdefault(meta["group"], []).append(button)
    for rows in groups.values():
        if len(rows) < 2:
            continue
        rows.sort(key=lambda button: button["weapon_copy"]["copy"])
        copies = [button["id"] for button in rows]
        carried = [button["weapon_copy"]["possession"] for button in rows]
        label = re.sub(r"\s*\(copy \d+\)", "", str(rows[0]["label"]), flags=re.I).strip()
        label = f"{label} ×{len(rows)}"
        for index, button in enumerate(rows):
            button["label"] = label
            button["copies"] = copies
            button["copy_keys"] = carried
            if index:
                button["copy_of"] = rows[0]["id"]
    return buttons


def _button_rank(button: dict[str, Any], ready: list[str]) -> int:
    """The order every window shows: the weapon in hand, the character's own abilities, then what every creature can
    do. ``ready`` holds the weapons it starts a fight with in hand; the others must be drawn first."""
    source = str((button.get("combat") or {}).get("source_definition_id") or "")
    copy = button.get("weapon_copy")
    if ".improvised." in source:
        return 4
    if source.endswith(".natural.unarmed_strike"):
        return 3
    if button["group"] == "basic" or (copy and copy["possession"] not in ready):
        return 2
    return 0 if copy else 1


def auto_buttons(bundle: dict[str, Any], summary: dict[str, Any]) -> list[dict[str, Any]]:
    """Buttons generated from the compiled combat bundle and the sheet (see docs/tabletop/BUTTON_SCHEMA.md)."""
    from .settings_service import is_setting_action
    from .critical_attacks import modifier_index, variant_replaced, stem, payment_choices, price, description as rider_description

    modifiers = modifier_index(bundle.get("action_catalog") or [])
    buttons: list[dict[str, Any]] = []
    shapes: list[dict[str, Any]] = []
    loadouts = {row["source_definition_id"]: (row.get("parameters") or {}).get("augment_loadout") or {}
                for row in bundle.get("action_catalog") or [] if (row.get("parameters") or {}).get("augment_loadout")}
    cl = int(summary.get("cultivation_level") or 1)
    names = {((row.get("parameters") or {}).get("typed") or {}).get("source"): row["display_name"] for row in reversed(bundle.get("action_catalog") or [])}
    for row in bundle.get("action_catalog") or []:
        parameters = row.get("parameters") or {}
        if variant_replaced(row, modifiers):
            continue  # legacy/AI variants are represented by one player toggle
        if parameters.get("attack_modifier_setting"):
            continue
        family = row["source_definition_id"]
        for group in modifiers.get((row["owner_id"], family), ()):
            from .factory_compiler import _rules_text
            source = stem(family, group["id"]) + ".on.toggle"
            shapes.append({"id": f"act:{source}", "label": group["name"], "group": "actions", "kind": "combat",
                "economy": "NONE", "combat": {"source_definition_id": source, "target_kind": "SELF"}, "roll": None,
                "detail": {"cost": " or ".join(price(p) for p in payment_choices(group).values())},
                "description": (f"Turn {group['name']} on or off for {row['display_name']}. Choosing is free and stays until changed. "
                                "It applies only on a qualifying hit; pay the chosen cost for each use. A miss costs nothing. "
                                "CP means Cultivation Points, paid from your Path resource. " + rider_description(group)),
                "source": "auto", "tags": ["modifier"], "attack_modifier": True,
                "variant_of": f"act:{family}", "parent": family,
                "modifier": {"id": group["id"], "name": group["name"],
                "description": str(_rules_text().get(group["id"]) or ""), "precondition": ""}})
        if (row.get("parameters") or {}).get("item_action"):
            continue  # Drop / Pick up an item: the table's Items panel
        if (row.get("parameters") or {}).get("zone_shape"):
            shapes.append(_shape_button(row))
            continue
        if (row.get("parameters") or {}).get("augment_toggle"):
            if (row.get("parameters") or {}).get("augment_key"):
                shapes.append(_augment_button(row, loadouts))
            continue  # an augment is turned on or off for the ability (combat/loadout.py); "none" is the panel's Clear
        if ((row.get("parameters") or {}).get("typed") or {}).get("augments"):
            continue  # a compiled combination of augments: the ability's own button casts the chosen one
        typed = (row.get("parameters") or {}).get("typed") or {}
        numbers = typed.get("numbers") or {}
        effects = typed.get("effects") or []
        kinds = {effect.get("type") for effect in effects}
        attack = next((effect for effect in effects if effect.get("type") == "attack"), None)
        # What it does to each creature it reaches stands one level down when it begins with choosing them.
        shown = [*effects[0].get("effects", []), *effects[1:]] if effects and effects[0].get("type") == "extra_targets" else effects
        # A maneuver on a Shove asks its save inside the contest that was won.
        save = next((effect for effect in (*shown, *walk_effects([row for row in shown if row.get("success_branch")]))
                     if effect.get("type") == "save"), None)
        detail = {
            "to_hit": _signed(attack_to_hit(typed)) if attack else None,
            "attacks": int(attack.get("count") or 1) if attack else None,
            "save": saving_throw_text(save, numbers),
            "damage": damage_text({**typed, "effects": shown, "numbers": {**bundle.get("actor_numbers", {}), **numbers}}, cl) or None,
            "range": f"{row['range_ft']} ft{_measured_from(effects, names)}" if row.get("range_ft") else ("Self" if row.get("target_kind") == "SELF" else "Touch"),
            "area": _area_text(typed, cl),
            "cost": _cost_text(row.get("costs")) or None,
        }
        group = "attacks" if attack else _economy_group(row.get("economy"))
        if (row.get("parameters") or {}).get("basic"):
            group = "basic"  # what every creature can do: Hide, Escape grapple, Attack an object
        description = BASIC_DESCRIPTIONS.get(row["display_name"]) if group == "basic" else None
        description = description or engine_button_description(row) or _button_description(typed, detail, group)
        if is_setting_action(row):
            # Storage-only choices are presented in the section for their own economy.
            # The owner feature's economy describes later uses, not this zero-cost setup choice.
            description = setting_button_description(row, bundle, description)
            kinds = kinds | {"choice"}
        elif not description:
            # Nothing of its own: the engine's built-in action, or a plug-in's "Feature: option" toggle.
            description = untyped_button_text(row, bundle)
        if typed.get("option_label"):
            # The shared rules text alone would not say which of the ability's printed choices this button is.
            head = f"Option: {typed['option_label']}"
            description = f"{head}\n\n{description}" if description else head
        buttons.append({
            "id": f"act:{row['source_definition_id']}", "label": row["display_name"], "group": group, "kind": "combat",
            "economy": row.get("economy"), "combat": {"source_definition_id": row["source_definition_id"], "target_kind": row.get("target_kind")},
            "roll": ({"expression": f"1d20{detail['to_hit']}", "kind": "attack"} if attack else None),
            "detail": detail, "tags": sorted(kind for kind in kinds if kind), "source": "auto",
            "description": description,
            **({"parent": row["parameters"]["menu_parent"]} if (row.get("parameters") or {}).get("menu_parent") else {}),
            **_variant_fields(typed),
            **({"record_id": typed["source"]} if typed.get("source") else {}),
            **({"variant": row["variant"]} if row.get("variant") else {}),
            **({"weapon_copy": copy} if (copy := _weapon_copy_meta(row)) else {}),
        })
    # Augments first (alphabetical), then the talent choices: plain, single talents, pairs.
    shapes.sort(key=lambda row: (0, str(row["modifier"]["name"])) if row.get("augment") or row.get("attack_modifier") else (1, len(row["shape"]["talents"]), str(row["modifier"]["name"])))
    for shape in shapes:  # each area talent sits under the ability it shapes, after its augmented versions
        base = shape["variant_of"]
        at = max((index for index, button in enumerate(buttons) if base in (button["id"], button.get("variant_of"))), default=len(buttons) - 1)
        shape["group"] = next((button["group"] for button in buttons if button["id"] == base), "actions")
        buttons.insert(at + 1, shape)
    for system_id, label, economy in (("system:combat.dash", "Dash", "ACTION"), ("system:combat.dodge", "Dodge", "ACTION"),
                                     ("system:combat.disengage", "Disengage", "ACTION"), ("system:combat.ready", "Ready", "ACTION"),
                                     ("system:combat.hold_position", "Hold Position", "NONE")):
        buttons.append({"id": f"act:{system_id}", "label": label,
                        "group": "basic" if economy == "ACTION" else _economy_group(economy), "kind": "combat", "economy": economy,
                        "combat": {"source_definition_id": system_id}, "roll": None, "detail": {}, "tags": [], "source": "auto",
                        "description": BASIC_DESCRIPTIONS[label]})
    buttons.append({"id": "turn:end", "label": "End Turn", "group": "basic", "kind": "combat", "economy": "FREE",
                    "combat": {"end_turn": True}, "roll": None, "detail": {}, "tags": [], "source": "auto",
                    "description": BASIC_DESCRIPTIONS["End Turn"]})
    ready = ((bundle.get("carrying") or {}).get("starting_loadout") or {}).get("weapons") or []
    buttons.sort(key=lambda button: _button_rank(button, ready))
    for row in summary.get("abilities") or []:
        buttons.append({"id": f"check:{row['ability']}", "label": f"{row['name']} check", "group": "checks", "kind": "roll", "economy": None,
                        "combat": None, "roll": {"expression": f"1d20{_signed(row['modifier'])}", "kind": "check"}, "detail": {}, "tags": [], "source": "auto"})
    for row in summary.get("saves") or []:
        buttons.append({"id": f"save:{row['ability']}", "label": f"{ABILITY_NAMES[row['ability']]} save", "group": "saves", "kind": "roll", "economy": None,
                        "combat": None, "roll": {"expression": f"1d20{_signed(row['bonus'])}", "kind": "save"}, "detail": {}, "tags": [], "source": "auto"})
    for row in summary.get("skills") or []:
        buttons.append({"id": f"skill:{_slug(row['skill'])}", "label": row["skill"], "group": "skills", "kind": "roll", "economy": None,
                        "combat": None, "roll": {"expression": f"1d20{_signed(row['bonus'])}", "kind": "check"}, "detail": {"proficiency": row["proficiency"]},
                        "tags": [], "source": "auto"})
    buttons.append({"id": "roll:initiative", "label": "Initiative", "group": "checks", "kind": "roll", "economy": None, "combat": None,
                    "roll": {"expression": f"1d20{_signed(int(summary.get('initiative') or 0))}", "kind": "initiative"}, "detail": {}, "tags": [], "source": "auto",
                    "description": BASIC_DESCRIPTIONS["Initiative"]})
    return buttons


def normalize_custom_buttons(document: dict[str, Any], known_ids: set[str]) -> dict[str, Any]:
    """Validate an owner's custom buttons and layout (steps may use auto button ids or dice rolls)."""
    if not isinstance(document, dict):
        raise TabletopError("BUTTONS_INVALID", "Buttons must be a JSON object.")
    buttons = []
    for index, row in enumerate(document.get("buttons") or []):
        if not isinstance(row, dict):
            raise TabletopError("BUTTONS_INVALID", "Each custom button must be an object.")
        label = str(row.get("label") or "").strip()[:40]
        if not label:
            raise TabletopError("BUTTONS_INVALID", "Every custom button needs a label.")
        steps = []
        for step in row.get("steps") or []:
            if isinstance(step, dict) and step.get("button"):
                if str(step["button"]) not in known_ids:
                    raise TabletopError("BUTTONS_INVALID", f"'{label}' uses an unknown button: {step['button']}.")
                steps.append({"button": str(step["button"]), "same_target": bool(step.get("same_target", True))})
            elif isinstance(step, dict) and step.get("roll"):
                from_expression = str(step["roll"]).strip()[:60]
                if not re.match(r"^[0-9d+\-\s]+(adv|dis)?$", from_expression, re.I):
                    raise TabletopError("BUTTONS_INVALID", f"'{label}' has a roll that is not dice notation: {from_expression}.")
                steps.append({"roll": from_expression, "label": str(step.get("label") or label)[:40]})
        if not steps or len(steps) > 8:
            raise TabletopError("BUTTONS_INVALID", f"'{label}' needs 1–8 steps.")
        buttons.append({"id": f"custom:{_slug(row.get('id') or label)}-{index + 1}" if not str(row.get("id") or "").startswith("custom:") else str(row["id"])[:60],
                        "label": label, "color": str(row.get("color") or "")[:20] or None, "group": "custom", "kind": "combo",
                        "steps": steps, "source": "custom"})
    layout = document.get("layout") or {}
    return {"schema": BUTTONS_SCHEMA, "buttons": buttons[:60],
            "layout": {"hidden": [str(value) for value in layout.get("hidden") or []][:400],
                       "pinned": [str(value) for value in layout.get("pinned") or []][:40]}}


def normalize_powering(document: dict[str, Any], choosable: dict[str, list[str]]) -> dict[str, str]:
    """Validate an owner's Powering Path choices: action id -> pool name,
    restricted to the character's actual choosable abilities and their available pools."""
    if not isinstance(document, dict) or not isinstance(document.get("choices"), dict):
        raise TabletopError("POWERING_INVALID", "Powering choices must be a JSON object: {\"choices\": {action id: pool}}.")
    result: dict[str, str] = {}
    for action_id, pool in document["choices"].items():
        action_id = str(action_id)
        pools = choosable.get(action_id)
        if pools is None:
            raise TabletopError("POWERING_UNKNOWN_ACTION", f"'{action_id}' is not a choosable ability.")
        pool = str(pool).strip().lower()
        if pool not in pools:
            raise TabletopError("POWERING_INVALID_POOL", f"'{action_id}' cannot be powered by '{pool}'.")
        result[action_id] = pool
    return result


# Thread serialization complements the per-character file lock in ButtonStore.transaction: one reentrant lock
# per table record, so threaded writers of the same character queue while writers of another character do not.
# _BUTTON_TRANSACTIONS remembers the records this thread already holds, so nested service/store writes reuse the
# transaction instead of opening a second file descriptor and blocking on our own flock. A writer only ever nests
# one record, so per-record locks cannot invert against each other.
_BUTTON_LOCKS: dict[Path, threading.RLock] = {}
_BUTTON_LOCKS_GUARD = threading.Lock()
_BUTTON_TRANSACTIONS: set[Path] = set()


def button_write_lock(path: Path) -> threading.RLock:
    """The in-process lock for one table record's write transaction, created on first use.

    Keyed by the record's lock path, so a slow write for one character never queues another character's writes
    in the same server process. Cross-process exclusion stays with the flock in ButtonStore.transaction.
    """
    with _BUTTON_LOCKS_GUARD:
        return _BUTTON_LOCKS.setdefault(Path(path), threading.RLock())


@contextmanager
def path_write_transaction(path: Path):
    """Serialize a path’s read-modify-write across threads and processes."""
    path = Path(path).resolve()
    with button_write_lock(path):
        if path in _BUTTON_TRANSACTIONS:
            yield
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a") as stream:
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
            _BUTTON_TRANSACTIONS.add(path)
            try:
                yield
            finally:
                _BUTTON_TRANSACTIONS.remove(path)
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)



def serialized_write(method):
    """Hold the same thread + process transaction across a service/store read-modify-write."""
    import functools

    @functools.wraps(method)
    def wrapper(self, project_id, *args, **kwargs):
        store = self if isinstance(self, ButtonStore) else self.buttons
        with store.transaction(project_id):
            return method(self, project_id, *args, **kwargs)
    return wrapper


FIGHTER_ID = re.compile(r"[0-9a-z_.-]{8,64}")


def fighter_file(root: Path, project_id: str, suffix: str) -> Path:
    """The file kept under ``root`` for a character or a creature; its id comes from the address of a page."""
    if not FIGHTER_ID.fullmatch(project_id or ""):
        raise TabletopError("CHARACTER_UNKNOWN", "Unknown character.", 404)
    return root / f"{project_id}{suffix}"


class ButtonStore:
    """Per-character custom buttons, Powering Path choices and the held reaction under
    ``<data>/tabletop_buttons/<project_id>.json``; each save preserves the parts it did not touch."""

    def __init__(self, root: Path):
        self.root = Path(root)

    def transaction(self, project_id: str):
        return path_write_transaction(self._path(project_id).with_suffix(".transaction.lock"))

    def _path(self, project_id: str) -> Path:
        return fighter_file(self.root, project_id, ".json")

    def get(self, project_id: str) -> dict[str, Any]:
        path = self._path(project_id)
        if not path.is_file():
            return {"schema": BUTTONS_SCHEMA, "buttons": [], "layout": {"hidden": [], "pinned": []}, "powering": {}, "reactions": {}}
        document = json.loads(path.read_text(encoding="utf-8"))
        document.setdefault("powering", {})
        document.setdefault("reactions", {})
        document.setdefault("summons", {})
        return document

    @serialized_write
    def save(self, project_id: str, document: dict[str, Any], known_ids: set[str]) -> dict[str, Any]:
        normalized = normalize_custom_buttons(document, known_ids)
        current = self.get(project_id)
        normalized["powering"] = current.get("powering") or {}
        normalized["reactions"] = current.get("reactions") or {}
        normalized["summons"] = current.get("summons") or {}
        if current.get("display_name"):
            normalized["display_name"] = current["display_name"]
        for key in ("advancement", "notes_undo", "token_look", "token_circle", "left_behind", "attuned", "who_plays"):
            if current.get(key):
                normalized[key] = current[key]
        _atomic_write(self._path(project_id), (json.dumps(normalized, indent=1) + "\n").encode("utf-8"))
        return normalized

    @serialized_write
    def save_player(self, project_id: str, choice: str) -> None:
        current = self.get(project_id)
        current["who_plays"] = choice
        _atomic_write(self._path(project_id), (json.dumps(current, indent=1) + "\n").encode("utf-8"))

    @serialized_write
    def save_attunement(self, project_id: str, keys: list[str] | None) -> None:
        """The treasures the character is attuned to; None returns to the creation plan."""
        current = self.get(project_id)
        if keys is None:
            current.pop("attuned", None)
        else:
            current["attuned"] = list(keys)
        _atomic_write(self._path(project_id), (json.dumps(current, indent=1) + "\n").encode("utf-8"))

    @serialized_write
    def save_left_behind(self, project_id: str, keys: list[str]) -> None:
        """Items the character leaves behind for its fights."""
        current = self.get(project_id)
        if keys:
            current["left_behind"] = list(keys)
        else:
            current.pop("left_behind", None)
        _atomic_write(self._path(project_id), (json.dumps(current, indent=1) + "\n").encode("utf-8"))

    @serialized_write
    def save_token_look(self, project_id: str, look: str, circle: dict[str, float] | None = None) -> None:
        """The owner's words for the character's Anima picture, and where the token's circle sits on it."""
        current = self.get(project_id)
        if look:
            current["token_look"] = look
        else:
            current.pop("token_look", None)
        if circle is not None:
            current["token_circle"] = circle
        _atomic_write(self._path(project_id), (json.dumps(current, indent=1) + "\n").encode("utf-8"))

    @serialized_write
    def save_advancement(self, project_id: str, advancement: dict[str, Any]) -> dict[str, Any]:
        """What the table has added to a finished character (combat/table_advance.py): Aspects, talents and Forged
        Techniques, each marked when the GM granted it past the rules."""
        from .table_advance import normalized as table_normalized

        current = self.get(project_id)
        current["advancement"] = table_normalized(advancement)
        _atomic_write(self._path(project_id), (json.dumps(current, indent=1) + "\n").encode("utf-8"))
        return current

    @serialized_write
    def save_notes(self, project_id: str, notes: list[dict[str, Any]], undo: dict[str, Any] | None) -> None:
        """Only replace the notebook fields; never normalize or rewrite rules rows."""
        current = self.get(project_id)
        current.setdefault("advancement", {})["notes"] = notes
        if undo is None:
            current.pop("notes_undo", None)
        else:
            current["notes_undo"] = undo
        _atomic_write(self._path(project_id), (json.dumps(current, indent=1) + "\n").encode("utf-8"))

    @serialized_write
    def save_display_name(self, project_id: str, name: str | None) -> dict[str, Any]:
        """The name a finished character goes by at the table and in combat (a rename saved while it
        was being finalized never reached the character); empty goes back to the sheet's own name."""
        cleaned = " ".join(str(name or "").split())
        if len(cleaned) > 80:
            raise TabletopError("TABLETOP_NAME_INVALID", "A name can be at most 80 characters.", 400)
        current = self.get(project_id)
        if cleaned:
            current["display_name"] = cleaned
        else:
            current.pop("display_name", None)
        _atomic_write(self._path(project_id), (json.dumps(current, indent=1) + "\n").encode("utf-8"))
        return current

    @serialized_write
    def save_summons(self, project_id: str, document: dict[str, Any], options: dict[str, Any]) -> dict[str, Any]:
        """How many of each creature the character brings and which beasts (combat/summons.py)."""
        most = {row["group"]: int(row["max"]) for row in options.get("groups") or []}
        counts = {str(key): int(value) for key, value in (document.get("counts") or {}).items()}
        if any(key not in most or not 0 <= value <= most[key] for key, value in counts.items()):
            raise TabletopError("TABLETOP_SUMMONS_INVALID", "That is more than the character can bring.", 400)
        known = {row["key"] for row in options.get("beasts") or []}
        beasts = [str(key) for key in document.get("beasts") or []]
        if beasts and not options.get("tamer") or any(key not in known for key in beasts) or len(beasts) > int(options.get("beast_limit") or 1):
            raise TabletopError("TABLETOP_SUMMONS_INVALID", "Those beasts can't be taken.", 400)
        current = self.get(project_id)
        kept = {"beasts": beasts} if options.get("tamer") and document.get("beasts") is not None else (
            {"beasts": (current.get("summons") or {})["beasts"]} if "beasts" in (current.get("summons") or {}) else {})
        if "mount" in options and document.get("mount") is not None:  # a Rider's steed ("" = none; combat/mounts.py)
            steed = str(document["mount"])
            if steed and steed not in {row["key"] for row in options.get("mounts") or []}:
                raise TabletopError("TABLETOP_SUMMONS_INVALID", "That mount can't be taken.", 400)
            kept["mount"] = steed
        elif "mount" in (current.get("summons") or {}):
            kept["mount"] = current["summons"]["mount"]
        current["summons"] = {"counts": counts, **kept}
        _atomic_write(self._path(project_id), (json.dumps(current, indent=1) + "\n").encode("utf-8"))
        return current

    @serialized_write
    def save_powering(self, project_id: str, document: dict[str, Any], choosable: dict[str, list[str]]) -> dict[str, Any]:
        current = self.get(project_id)
        current["powering"] = normalize_powering(document, choosable)
        _atomic_write(self._path(project_id), (json.dumps(current, indent=1) + "\n").encode("utf-8"))
        return current

    @serialized_write
    def save_reactions(self, project_id: str, document: dict[str, Any], holdable: set[str],
                       menus: dict[str, int] | None = None) -> dict[str, Any]:
        """Which reactions the character uses, most important first, and which never. {"mode": "auto"} clears the order; the first
        version's {"hold": id} is still read. ``options`` picks a "Choose one" reaction's option ({id: index};
        ``menus`` is each such reaction's option count) and is kept in either mode."""
        if document.get("hold") and not document.get("order"):
            document = {"mode": "custom", "order": [document["hold"]], "off": sorted(holdable - {document["hold"]})}
        plan: dict[str, Any] = {}
        if document.get("mode") == "ask":
            plan = {"ask": True}  # Ask me: the player answers each reaction while playing this character
        elif document.get("mode") == "custom":
            order = [str(key) for key in dict.fromkeys(document.get("order") or [])]
            off = [str(key) for key in dict.fromkeys(document.get("off") or []) if key not in order]
            unknown = [key for key in order + off if key not in holdable]
            if unknown:
                raise TabletopError("TABLETOP_REACTION_UNKNOWN", "That is not a reaction this character has.", 400)
            plan = {"order": order, "off": off}
        options: dict[str, int] = {}
        for key, index in (document.get("options") or {}).items():
            if key not in (menus or {}) or not isinstance(index, int) or isinstance(index, bool) or not 0 <= index < (menus or {})[key]:
                raise TabletopError("TABLETOP_REACTION_OPTION_UNKNOWN", "That is not an option this reaction has.", 400)
            options[str(key)] = index
        if options:
            plan["options"] = options
        current = self.get(project_id)
        current["reactions"] = plan
        _atomic_write(self._path(project_id), (json.dumps(current, indent=1) + "\n").encode("utf-8"))
        return current


# ---------------------------------------------------------------- ability library
# Every Aspect is on the sheet, so a player can search and read what their abilities do.
def _authority_index() -> dict[str, dict[str, Any]]:
    from .factory_compiler import TYPED_AUTHORITY
    return _authority_index_of(TYPED_AUTHORITY)


@lru_cache(maxsize=None)
def _authority_index_of(authority: Path) -> dict[str, dict[str, Any]]:
    """record id -> {aspect_id, economy, printed text, what it adds to} from the typed-mechanics authority."""
    # The full printed rules text (tools/build_typed_mechanics_authority.py), not the parser's untyped remainder.
    texts_path = authority.parent / "typed_mechanics" / "rules_text.json"
    texts = rule_json(texts_path) if texts_path.is_file() else {}
    return {key: {"name": row.get("name"), "kind": row.get("kind"), "aspect_id": row.get("aspect_id"),
                  "economy": (row.get("activation") or {}).get("economy"),
                  "acts": any(row.get(key) for key in ("effects", "options", "modifier", "upgrades")),
                  "adds_to": [of for upgrade in row.get("upgrades") or [] for of in upgrade.get("of") or []],
                  "description": texts.get(key) or ("\n".join(str(line) for line in row.get("description") or [])
                                                    if isinstance(row.get("description"), list) else str(row.get("description") or ""))}
            for key, row in rule_json(authority)["mechanics"].items()}


@lru_cache(maxsize=None)
def _aspect_text_index() -> dict[str, dict[str, Any]]:
    """Aspect id -> {name, text} from the compiled canonical catalog, for an Aspect the table added.

    The build's ``selected_record_sections`` carries an Aspect's printed text with the sealed sheet.
    An Aspect learned at the table has no such row yet, so the same printed text the catalog projects
    is read here (display only; no character state).
    """
    from .factory_compiler import APP
    from canonical_catalog.service import CanonicalCatalogAuthorityService
    document = CanonicalCatalogAuthorityService(APP)._load()["document"]
    return {str(row["canonical_aspect_id"]): {"name": row.get("display_name"), "text": row.get("full_exact_source_text") or ""}
            for row in document["aspects"] if row.get("canonical_aspect_id")}


ECONOMY_LABELS = {"action": "Action", "bonus_action": "Bonus action", "reaction": "Reaction", "passive": "Passive", "free": "Free"}


INSIGHT_BOUNDARY_STATUS = {"automated": "auto", "unavailable": "info", "build": "build"}


def sheet_library(sheet: dict[str, Any], buttons: list[dict[str, Any]], automated: set[str],
                   insight_boundaries: dict[str, dict[str, Any]] | None = None, numbers: dict[str, Any] | None = None,
                   texts: dict[str, str] = {}, realm_gifts: list[dict[str, str]] = [], core_powers: list[dict[str, str]] = [], skipped: dict[str, list[str]] = {}) -> dict[str, Any]:
    """Everything the character has, with its full rules text, grouped for reading and searching.

    Each entry is an action button, automatic effect, character build choice or reference rule.

    ``numbers`` are the character's own, for the text of the techniques it forged.
    ``insight_boundaries`` supplies the automation sentence per Insight. ``texts``: what the
    abilities the character made itself say of themselves, by id. ``realm_gifts``: what
    its Dao gives it from Cultivation Level 21 on (mythic.Dao.shown). ``core_powers``: what the Core it carries gives it.
    """
    # General display boundary for every library record; the sheet and authority
    # retain verbatim evidence, while the table reads the builder's projection.
    from .display_text import clean
    from factory_authoring.record_display import record_display
    from character_creation.constructed_arts.forged_technique import delivered_design
    from character_sheet.build_provenance import present_build_provenance
    from .action_text import forged_told, made_from
    from . import manuals
    sheet = present_build_provenance(sheet)
    boundaries = insight_boundaries or {}
    sections = sheet.get("selected_record_sections") or {}
    index = _authority_index()
    aside = {name.lower(): status for why, status in (("passive", "info"), ("reaction", "info"), *((one, one) for one in ("build", "outside", "definition", "table")))
             for name in skipped.get(why) or []}
    by_record: dict[str, dict[str, Any]] = {}
    options_by_record: dict[str, list[dict[str, Any]]] = {}
    for button in buttons:
        source = str((button.get("combat") or {}).get("source_definition_id") or "")
        parts = source.split(".", 2) if source.startswith("action:typed.") else []
        fallback = re.sub(r"#opt\d+$", "", parts[2]) if len(parts) == 3 else ""
        option = str(button.get("option_of") or "")
        record = option if option in index else str(button.get("record_id") or "")
        record = record if record in index else fallback
        if record:
            by_record.setdefault(record, button)
        # Explicit plug-in options supersede a generic row for the same record.
        if option in index and fallback != option and "#opt" not in source:
            options_by_record.setdefault(option, []).append(button)
        elif "#" in record:  # one part of a talent that is several abilities
            options_by_record.setdefault(record.split("#")[0], []).append(button)
    for record, options in options_by_record.items():
        by_record[record] = options[0]
    automated = automated | {part.split("#")[0] for part in automated}

    def entry(row: dict[str, Any], kind: str, combat: bool = True) -> dict[str, Any]:
        record_id = str(row.get("record_id") or "")
        info = index.get(record_id) or {}
        button = by_record.get(record_id)
        boundary = boundaries.get(record_id) or {}
        automation = str(boundary.get("explanation") or "")
        if automation and not boundary.get("name") and row.get("display_name"):
            # An id the rules source never named: the sheet's own display name
            # reads better than the placeholder the compiler could only guess.
            automation = automation.replace("This Insight", str(row["display_name"]), 1)
        if boundary.get("status") in INSIGHT_BOUNDARY_STATUS:
            status = INSIGHT_BOUNDARY_STATUS[boundary["status"]]
        elif not combat:
            status = "info"
        elif button:
            status = "action"
        elif record_id in automated or kind in ("Version", "Realm gift"):
            status = "auto"
        elif told := aside.get(record_id) or aside.get(str(row.get("display_name") or "").lower()):
            status = told
        else:
            status = "auto" if info.get("acts") else "build"
        one_line = str(row.get("one_line_description") or "").strip()
        name = clean(row.get("display_name") or record_id)
        return {
            "id": record_id, "name": name, "kind": kind,
            "economy": ECONOMY_LABELS.get(str(info.get("economy") or ""), None) if combat else None,
            "cl": row.get("acquisition_cl"),
            "summary": "" if one_line.lstrip("#").strip() == name or one_line.startswith("#") else clean(one_line),
            "text": texts.get(record_id) or (display["text"] if (display := record_display(record_id)) else clean(row.get("full_description"))),
            "status": status, "button_id": button["id"] if button else None,
            **({"button_ids": [item["id"] for item in options_by_record[record_id]]}
               if len(options_by_record.get(record_id, [])) > 1 else {}),
            "aspect_id": info.get("aspect_id"),
            # Present only where the table knows exactly how far it got (see docstring).
            **({"automation": clean(automation)} if automation else {}),
        }

    aspects = [{"id": row.get("record_id"), "name": clean(row.get("display_name")), "text": clean(row.get("full_description")), "entries": []}
               for row in sections.get("aspects") or []]
    # A finished character can learn an Aspect at the table (Grow's add-talents section), which the applied
    # sheet records in ``aspects_and_talents`` but the sealed build's ``selected_record_sections`` cannot
    # carry. List every Aspect the character now has, not only the build's, so the Abilities tab matches
    # the buttons and Features tab.
    from . import table_advance

    known = table_advance.known(sheet) if sections else {"aspects": set(), "talents": set()}
    present_aspects = {aspect["id"] for aspect in aspects}
    for aspect_id in sorted(known["aspects"]):
        if aspect_id in present_aspects:
            continue
        info = _aspect_text_index().get(aspect_id) or {}
        aspects.append({"id": aspect_id, "name": clean(info.get("name") or aspect_id),
                        "text": clean(info.get("text") or ""), "entries": []})
    by_aspect = {aspect["id"]: aspect for aspect in aspects}
    loose: list[dict[str, Any]] = []
    # Which CL the table added each talent at (table_advance.apply); build rows carry their own.
    added_cls = (sheet.get("table_advancement") or {}).get("talent_cls") or {}
    section_rows = [row for key in ("aspect_automatic_components", "talents", "background_talent")
                    for row in sections.get(key) or []]
    present_records = {str(row.get("record_id") or "") for row in section_rows}
    # present_build_provenance already moved build instructions and equipment references out of the
    # owned-components section; do not list them again just because the applied sheet still names them.
    present_records |= {str(row.get("record_id") or "") for row in (sheet.get("build_provenance") or {}).get("grant_instructions") or []}
    present_records |= {str(row.get("record_id") or "") for row in sections.get("equipment_reference") or []}
    background_id = (sheet.get("aspects_and_talents") or {}).get("background_talent_record_id")
    # Table-added and manual-memorized records have no build row: take the printed name and rules text
    # from the same typed authority the build rows resolve against, so the badge logic stays identical.
    extra_rows: list[tuple[dict[str, Any], str]] = []
    # What an Aspect gives somebody of this character's Path is listed with the Aspect.
    path_bonuses = {key for key in automated if (index.get(key) or {}).get("kind") == "path_synergy"}
    for record_id in sorted(known["talents"] | path_bonuses):
        if record_id in present_records:
            continue
        info = index.get(record_id)
        if not info:
            # A legacy manual binding id the typed authority never named (e.g. the old
            # "tianxia.background_talent.*" form of a talent the sheet already lists under
            # its canonical id). Listing it would repeat one printed talent or show a bare id.
            continue
        kind = "Background talent" if record_id == background_id else (
            {"base_ability": "Base ability", "path_synergy": "Path bonus", "aspect_version": "Version"}.get(info.get("kind"), "Talent"))
        extra_rows.append(({"record_id": record_id, "display_name": info.get("name") or record_id,
                            "full_description": info.get("description") or "", "one_line_description": "",
                            "acquisition_cl": added_cls.get(record_id), "parent_aspect_id": info.get("aspect_id")}, kind))
    for key, kind in (("aspect_automatic_components", "Base ability"), ("talents", "Talent"), ("background_talent", "Background talent")):
        for row in sections.get(key) or []:
            item = entry(row, kind)
            aspect_id = row.get("parent_aspect_id") or item["aspect_id"]
            (by_aspect[aspect_id]["entries"] if aspect_id in by_aspect else loose).append(item)
    for row, kind in extra_rows:
        item = entry(row, kind)
        aspect_id = row.get("parent_aspect_id") or item["aspect_id"]
        (by_aspect[aspect_id]["entries"] if aspect_id in by_aspect else loose).append(item)
    for aspect in aspects:
        aspect["entries"].sort(key=lambda item: (item["kind"] != "Base ability", item["name"]))
    if loose:
        aspects.append({"id": None, "name": "Other talents", "text": "", "entries": sorted(loose, key=lambda item: item["name"])})

    other = sections.get("other") or []

    def of(sub: str) -> list[dict[str, Any]]:
        return [row for row in other if str(row.get("subsection") or "") == sub]

    path = [entry(row, row.get("subsection") or "Path", combat=False) for row in sections.get("path_subpath") or []]
    for rank, names in (sheet.get("path_and_subpath") or {}).get("wheels", {}).items():
        if names:
            path.append(entry({"record_id": "wheels." + rank, "display_name": rank.title() + " Wheel" + ("s" if len(names) > 1 else ""),
                               "full_description": ", ".join(names).title()}, "Path", combat=False))
    path += sorted((entry(row, "Path feature") for row in (sections.get("path_features") or []) + (sections.get("advancement_features") or [])),
                   key=lambda item: (item["cl"] or 0, item["name"]))
    # The sheet's own "Foundation" row (above) only carries the short description; list its
    # printed features too, cumulative by stage (non_aspect_authority/foundation_features.py).
    from non_aspect_authority import method_mechanics
    from non_aspect_authority.foundation_features import owned_features
    from non_aspect_authority.foundation_mechanics import foundation_opening, foundation_resource_rules, verified_foundation_records

    foundation_features = [
        entry({"record_id": row["id"], "display_name": row["name"], "one_line_description": row["fields"].get("Effect") or "",
               "full_description": "\n".join(f"{key}: {value}" for key, value in row["fields"].items()), "acquisition_cl": None},
              "Foundation feature")
        for row in owned_features(sheet)
    ]
    # The Method and the Foundation it has now, which may not be the ones it was built with.
    method = method_mechanics.methods().get(method_mechanics.primary_id(sheet))
    cultivation = [entry({"record_id": method["method_id"], "display_name": method["name"], "full_description": method["text"]}, "Cultivation Method", combat=False)] if method else []
    cultivation += [entry({"record_id": row["id"], "display_name": row["name"], "one_line_description": row["text"], "full_description": row["text"], "acquisition_cl": row["cl"]}, row["kind"])
                    for row in method_mechanics.owned_features(sheet)]
    foundation = sheet.get("foundation") or {}
    if record := verified_foundation_records().get(foundation.get("foundation_id")):
        cultivation.append(entry({"record_id": record["foundation_id"], "display_name": record["display_name"], "full_description": foundation_opening(record)}, "Foundation", combat=False))
        # The card that says "after a trigger, gain 1" names the triggers, which the book prints with the resource.
        pool, rules, _ = foundation_resource_rules(record)
        for card in foundation_features:
            if card["name"] == f"Generate {pool}":
                card["summary"] = rules["Gain"]
                card["text"] = "\n".join([card["text"], *(f"{name}: {rules[name]}" for name in ("Gain", "Frequency", "Expiry"))])
    if foundation.get("status") == "strained":
        repairs = verified_foundation_records()[foundation["foundation_id"]]["repair_practice_names"]
        foundation_features.insert(0, entry({"record_id": "foundation.strained", "display_name": "Strained Foundation",
                                             "one_line_description": "Its powers are silent in a fight until it is repaired: " + ", or ".join(repairs) + "."},
                                            "Foundation", combat=False))
    techniques = sheet.get("forged_techniques")
    forged_rows = [] if isinstance(techniques, dict) else [
        {**entry({"record_id": technique["technique_id"], "display_name": technique["name"], "acquisition_cl": technique.get("cl_created")}, "Forged Technique"),
         "economy": ECONOMY_LABELS.get(technique["action_type"].replace(" ", "_")),
         "text": "\n".join(filter(None, (technique.get("picture"), technique.get("idea"), f"Cost: {'; '.join((str(mechanic['cost'][0][0]['amount']) + ' CP', *technique['limits']))}.",
                                        *forged_told(technique, mechanic, numbers), made_from(technique))))}
        for technique in techniques or [] for mechanic in (delivered_design(technique),)]
    books = [row for held in sheet.get("manuals") or []
             for row in (entry({"record_id": held["id"], "display_name": manuals.books(sheet)[held["id"]]["name"], "full_description": manuals.contents(held["id"], sheet)}, "Manual", combat=False),
                         *(entry({"record_id": key, "display_name": manuals.techniques(sheet)[key]["name"], "one_line_description": manuals.techniques(sheet)[key]["says"], "full_description": manuals.text(key, sheet)}, "Technique out of a manual") for key in held["learned"]))]
    being = sheet.get("being") or {}
    groups = [
        {"key": "aspects", "title": "Aspects", "aspects": aspects},
        {"key": "dao", "title": "Your Dao", "entries": [entry(row, "Realm gift") for row in realm_gifts]},
        {"key": "core", "title": f"{(beast.kind_of_core(being.get('core')) or '').title()} Core", "entries": [entry(row, "Core power", combat=row["record_id"] in automated or row["record_id"] in by_record) for row in core_powers]},
        {"key": "path", "title": "Path & Subpath", "entries": path},
        {"key": "techniques", "title": "Forged Techniques", "entries": forged_rows},
        {"key": "arts", "title": "Immortal Arts", "entries": [entry(row, "Immortal Art") for row in of("Immortal Art")]},
        {"key": "cultivation", "title": "Method & Foundation",
         "entries": cultivation + foundation_features},
        {"key": "insights", "title": "Insights", "entries": [entry(row, "Insight", combat=False) for row in sections.get("insights") or []]},
        {"key": "manuals", "title": "Manuals & Recorded Arts", "entries": books + [entry(row, "Manual", combat=False) for row in sections.get("manuals") or []]},
        {"key": "origin", "title": "Background & Origin",
         "entries": [entry({"record_id": f"being.{name}", "display_name": name, "full_description": text}, kind, combat=False) for kind, name, text in peoples.told(being)] +
                    [entry(row, row.get("subsection") or "Origin", combat=row.get("record_id") in automated)
                     for row in sections.get("background_origin") or []] + [entry(row, "Equipment", combat=False) for row in of("Item")]},
    ]
    references = [entry(row, "Equipment reference", combat=False)
                  for row in sections.get("equipment_reference") or []]
    if references:
        groups.append({"key": "equipment_reference", "title": "Equipment rules", "entries": references})
    # Forged Technique buttons use their own ids; match them to the library by name.
    forged = {button["label"]: button for button in buttons if ".forged." in str((button.get("combat") or {}).get("source_definition_id") or "")}
    for item in forged_rows:
        button = forged.get(item["name"])
        if button:
            item["button_id"] = button["id"]
            item["status"] = "action"
    listed = {item["id"]: item for group in groups for part in [group, *(group.get("aspects") or [])] for item in part.get("entries") or []}
    for item in listed.values():
        if added := [listed[of]["name"] for of in dict.fromkeys(one.split("#")[0] for one in (index.get(item["id"]) or {}).get("adds_to") or []) if of in listed]:
            item.setdefault("automation", f"Adds to {', '.join(added)}.")
    return {"groups": [group for group in groups if group.get("entries") or group.get("aspects")],
            "legend": {"action": "A button runs it through the rules engine",
                       "auto": "Always on / fires by itself; the engine applies it",
                       "info": "Not a combat rule"}}
