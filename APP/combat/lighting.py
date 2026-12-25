"""Light on the fight map: one level per cell, and one resolved level per viewer.

Owner FD-19 ("i would like to add lighting into the game though", "rules and visuals together, ai should be using
darkness if it is part of the dao of the user"). The contract is docs/specs/LIGHTING_SPEC.md; this module is its S1
slice: the model, and the queries every other seam asks.

Three levels, in the engine's own words (combat/status_text.py), so the table never explains two kinds of dim:

    BRIGHT 2   no obscurement; nothing changes
    DIM    1   Lightly Obscured; Disadvantage on sight Perception checks, and nothing else (attacks unchanged)
    DARK   0   Heavily Obscured; the square cannot be seen into, so the unseen-target / unseen-attacker modifiers
               apply (combat/zones.py attack_modes) and no sight target is legal (combat/senses.py perceives)

Resolution order (spec §4.1), exactly as written:

    1. sources()      every contributing source: map lights, ambient regions, carried lights, area lights, printed
                      abilities' lasting lights
    2. field()        for each source, Bright inside bright_ft and Dim inside dim_ft of its origin, marked only
                      through sight-clear rays (combat/sight_lines.py clear) -- light does not pass a wall
    3. field()        the maximum per cell; the ambient level is the floor, an ambient region paints over it
    4. seen_level()   an area that is heavily obscured or magically dark caps the square at Dark
    5. seen_level()   then Darkvision raises Dark to Dim and Dim to Bright within its own reach
    6.                non-visual senses never change a level; they let the viewer act anyway (combat/senses.py)
    7.                each caller turns the level into its consequence: Bright nothing, Dim Lightly Obscured, Dark
                      Heavily Obscured

Step 4 before step 5 is deliberate: darkness beats light, and darkvision beats ordinary darkness.

Nothing here is saved. The map's lights and ambient live in the arena document the match already copies
(tabletop.lights / tabletop.ambient), a carried light lives in the condition "condition:typed.light", an area's light
lives in that area's trigger_profile.visual.light (spec §3). A fight whose map declares no light and whose creatures
carry none answers BRIGHT everywhere, so every existing save and replay behaves exactly as it did.

Every read here is pure: no events, no state, no mutation. Answers are shared inside a read-only frame through
combat/read_queries.shared_query and die with the next recorded change (spec §6.1); nothing is cached on the engine,
so an unrecorded edit (an editor session, a GM toggle written straight to the document) is seen by the next pass.

Public surface (spec §4):

    LightSource                            one light: its squares, its radii, or its painted level
    sources(engine)                        every answer to "what glows", in one stable order
    ambient(engine)                        time_of_day, the level it gives, and the indoor level (declared or derived)
    declared(engine)                       False lets every caller keep today's code path end to end
    field(engine)                          the viewer-independent base field, (x, y) -> level
    base(engine, x, y)                     one square of it, ambient floor included
    seen_level(engine, viewer, position)   the resolved level for one viewer; everything else asks this
    seen_field(engine, viewer)             the whole field for one viewer (the table's payload)
    heavily_obscured / dim / obscured      level Dark / level Dim / anything but Bright, for one viewer
    attack_modes(engine, viewer, target)   the uncancelled light contributions to one attack
    perception_mode(engine, actor)         the mode of a sight Perception check from where the actor stands
    own_light(engine, viewer)              the lights the creature itself carries (its sheet; S4's knowledge frame)
    summary(engine, viewer)                the compact 2-bit per-viewer payload of spec §7.1
    level_name(level), radii(row)          small shared conversions for callers and the editor

Printed abilities' lasting lights come from combat/ext/printed_light.printed_light_sources, called directly: it returns
further LightSource rows, or None when no creature holds such a state.
"""

from __future__ import annotations

import base64
import math
from dataclasses import dataclass
from typing import Any, Iterable, NamedTuple

from .read_queries import pure

#: The three light levels (spec §2.2).
BRIGHT, DIM, DARK = 2, 1, 0
LEVELS = {"bright": BRIGHT, "dim": DIM, "dark": DARK}
NAMES = {BRIGHT: "bright", DIM: "dim", DARK: "dark"}
#: Time of day is a setting, not a clock (spec §2.9): a fight lasts a minute and the sky does not move.
TIME_OF_DAY = {"day": BRIGHT, "dawn": DIM, "dusk": DIM, "night": DARK, "underground": DARK}
#: Under a roof when the map and the fight declare no indoor level (owner ruling 2026-11-02, spec §3.2): the day's light
#: still reaches a roofed hall as Dim; at dawn, dusk, night and underground a roof leaves it Dark.
INDOOR_TIME_OF_DAY = {"day": DIM, "dawn": DARK, "dusk": DARK, "night": DARK, "underground": DARK}
#: Where a carried or worn light lives (spec §3.4): a condition already saves, expires, and shows on the sheet.
LIGHT = "condition:typed.light"
SCHEMA = "TianxiaTabletopLight.v1"


class _Point(NamedTuple):
    """A square for the occluder ray to read (x, y, z); Position validates far more than sight_lines.clear uses."""

    x: int
    y: int
    z: int


@dataclass(frozen=True)
class LightSource:
    """One light: the squares it starts from, and what it gives the squares around them.

    "level" paints the source's own squares with a level (an ambient region, an indoor floor) and needs no radius.
    Otherwise the source gives BRIGHT inside bright_ft and DIM inside dim_ft of each of its squares; dim_ft is the
    outer radius, and a printed bright-only radius is dim_ft == bright_ft (spec §2.3).

    "following" names the creature whose footprint the cells are, when the source rides a creature. "magical" is
    recorded because ordinary light must never lift an area of darkness (spec §2.7), not because it changes the
    arithmetic (spec §2.4).
    """

    entity_id: str
    name: str
    cells: frozenset[tuple[int, int]]
    bright_ft: int = 0
    dim_ft: int = 0
    color: str | None = None
    magical: bool = False
    level: int | None = None
    following: str | None = None

    def __post_init__(self) -> None:
        if type(self.bright_ft) is not int or type(self.dim_ft) is not int:
            raise ValueError("a light's radii are whole feet (spec §2.3)")
        if self.bright_ft < 0 or self.dim_ft < self.bright_ft:
            raise ValueError("a light's dim radius is its outer radius: dim_ft >= bright_ft >= 0 (spec §2.3)")
        if self.level is not None and self.level not in (BRIGHT, DIM, DARK):
            raise ValueError("a painted light level is 0, 1 or 2 (spec §2.2)")


def level_name(level: int) -> str:
    """The stored name of a level: 'bright', 'dim' or 'dark'."""
    return NAMES.get(level, "bright")


def radii(row: dict[str, Any]) -> tuple[int, int]:
    """A stored source's (bright, dim) radii; the new keys win and today's shape is read as legacy (spec §3.5).

    {"radius_ft": R, "level": "bright"} means bright R / dim R; "level": "dim" means bright 0 / dim R. A row with
    neither shape emits nothing rather than guessing a radius from prose (that guessing is what S3 replaces).
    """
    bright, dim = _feet(row.get("bright_ft")), _feet(row.get("dim_ft"))
    if bright is not None or dim is not None:
        bright = 0 if bright is None else bright
        dim = bright if dim is None else dim
        return bright, max(bright, dim)
    radius = _feet(row.get("radius_ft"))
    if radius is None:
        return 0, 0
    return (0, radius) if _level(row.get("level")) == DIM else (radius, radius)


# --------------------------------------------------------------------------------------------- what the map declares
def _document(engine: Any) -> dict[str, Any]:
    """The arena document this fight was started from (combat/gate3_storage.py ARENA_FILE)."""
    document = getattr(engine, "battlefield_document", None)
    return document if isinstance(document, dict) else {}


def _tabletop(engine: Any) -> dict[str, Any]:
    """The map's own rules/presentation section: ambient, ambient_regions, lights, walls, roofs."""
    tabletop = _document(engine).get("tabletop")
    return tabletop if isinstance(tabletop, dict) else {}


def _square(engine: Any) -> int:
    return int(getattr(getattr(engine, "grid", None), "square_size_ft", 5) or 5)


def _level(value: Any) -> int | None:
    """A stored level -- an integer 0-2 or its name; anything else is absent, never a guess."""
    if type(value) is int and value in LEVELS.values():
        return value
    return LEVELS.get(str(value or "").strip().lower())


def _feet(value: Any) -> int | None:
    return value if type(value) is int and value >= 0 else None


def _color(value: Any) -> str | None:
    return value[:20] if isinstance(value, str) and value else None


def _cells(values: Any) -> list[tuple[int, int]]:
    """Map squares from stored pairs, ignoring anything that is not a square (an editor may be mid-write)."""
    out: list[tuple[int, int]] = []
    for value in values or ():
        try:
            out.append((int(value[0]), int(value[1])))
        except (TypeError, ValueError, IndexError, KeyError):
            continue
    return out


@pure
def ambient(engine: Any) -> dict[str, Any]:
    """The map's ambient light: time_of_day, the level it gives, and the level under a roof (spec §3.2). An explicit
    indoor level (the map's or the fight's) wins; otherwise the indoor level is derived from time_of_day
    (INDOOR_TIME_OF_DAY). An absent ambient section is a day map, so its roofs are Dim."""
    row = _tabletop(engine).get("ambient")
    row = row if isinstance(row, dict) else {}
    # The table owner's recorded settings (AMBIENT_SET events) win field by field; an unset field keeps the arena's
    # authored value. A recorded time of day with no recorded level takes the level that time gives, even when the
    # arena stored its own level (every saved map does): a day map must not stay Bright once the GM says night.
    # The arena's level is used only when the fight recorded no time of day.
    override = _override(engine)
    recorded_time = override.get("time_of_day")
    time_of_day = str(recorded_time or row.get("time_of_day") or "day")
    level = _level(override.get("level"))
    if level is None and recorded_time is None:
        level = _level(row.get("level"))
    if level is None:
        level = TIME_OF_DAY.get(time_of_day, BRIGHT)
    indoor = _level(override.get("indoor_level"))
    if indoor is None:
        indoor = _level(row.get("indoor_level"))
    if indoor is None:
        indoor = INDOOR_TIME_OF_DAY.get(time_of_day)
    return {"time_of_day": time_of_day, "level": level, "indoor_level": indoor}


def _override(engine: Any) -> dict[str, Any]:
    """The fight's recorded ambient settings (state.ambient_override), empty for a fight with none."""
    state = getattr(engine, "state", None)
    override = getattr(state, "ambient_override", None)
    return override if isinstance(override, dict) else {}


def declared(engine: Any, *, include_projected_zones: bool = True) -> bool:
    """Whether anything anywhere names a light, or the map has a roof (its indoor level is derived from the time of day,
    so a roof is light data too), so a map with neither keeps today's code path end to end.

    A projection deriving its own light must carry this exclusion through the
    declaration query too; otherwise checking for sources re-enters that
    projection before the query can be memoized.
    """
    from .read_queries import shared_query

    tabletop = _tabletop(engine)
    if tabletop.get("ambient") or tabletop.get("lights") or tabletop.get("ambient_regions") or _override(engine) or _dimming(engine):
        return True
    return bool(shared_query(engine, ("lighting.declared", include_projected_zones),
                             lambda: bool(_sources(engine, include_projected_zones=include_projected_zones))
                             or bool(_roofed_cells(engine))))


def sources(engine: Any) -> tuple[LightSource, ...]:
    """Every contributing source (spec §4.1 step 1), in one stable order: ambient regions, map lights, carried
    lights, area lights, then the lights of printed abilities' lasting states."""
    from .read_queries import shared_query

    return shared_query(engine, ("lighting.sources",), lambda: tuple(_sources(engine)))


def _sources(engine: Any, *, include_projected_zones: bool = True) -> list[LightSource]:
    from . import zones
    from .light_sources import printed_light_sources

    out: list[LightSource] = []
    tabletop = _tabletop(engine)
    for index, row in enumerate(tabletop.get("ambient_regions") or ()):
        if not isinstance(row, dict):
            continue
        cells, level = _cells(row.get("cells")), _level(row.get("level"))
        if cells and level is not None:
            out.append(LightSource(str(row.get("id") or f"ambient:{index}"), str(row.get("name") or "Ambient light"),
                                   frozenset(cells), level=level))
    put_out = _override(engine).get("put_out") or ()
    for index, row in enumerate(tabletop.get("lights") or ()):
        if not isinstance(row, dict) or row.get("lit") is False or str(row.get("id") or f"light:{index}") in put_out:
            continue
        bright, dim = radii(row)
        cells = _cells([(row.get("x"), row.get("y"))]) or _cells(row.get("cells"))
        # OQ-3: a source lives on layer 0, so a stored z belongs to the editor and never changes this answer.
        if cells and (bright > 0 or dim > 0):
            out.append(LightSource(str(row.get("id") or f"light:{index}"), str(row.get("name") or "Light"),
                                   frozenset(cells), bright, dim, _color(row.get("color")),
                                   row.get("magical") is True))
    for actor_id in sorted(engine.state.actors):
        actor = engine.state.actors[actor_id]
        if not actor.active:
            continue
        for condition in actor.conditions.values():
            if condition.condition_id != LIGHT:
                continue
            data = condition.data or {}
            bright, dim = radii(data)
            if data.get("lit") is False or (bright <= 0 and dim <= 0):
                continue
            out.append(LightSource(str(data.get("source_id") or f"light:{actor_id}"),
                                   str(data.get("name") or "Carried light"),
                                   frozenset(engine._actor_cells(actor)), bright, dim, _color(data.get("color")),
                                   data.get("magical") is True, following=actor_id))
    if include_projected_zones:
        area_zones = zones.typed_zones(engine)
    else:
        area_zones = [zone for zone in sorted(engine.state.zones.values(), key=lambda row: row.zone_id)
                      if zone.active and zone.trigger_profile.get("kind") == zones.KIND] + zones.map_zones(engine)
    for zone in area_zones:
        profile = zone.trigger_profile or {}
        light = (profile.get("visual") or {}).get("light")
        if not isinstance(light, dict):
            continue
        bright, dim = radii(light)
        # The area is the effect footprint, not a collection of light emitters.
        cells = frozenset({(int(zone.center.x), int(zone.center.y))})
        if zone.affected_cells and (bright > 0 or dim > 0):
            out.append(LightSource(f"zone:{zone.zone_id}", str(profile.get("name") or "Area light"), cells, bright,
                                   dim, _color(light.get("color")), light.get("magical") is True))
    reply = printed_light_sources(engine)
    if reply is not None:
        for source in (reply if isinstance(reply, (tuple, list, set)) else (reply,)):
            if isinstance(source, LightSource):
                out.append(source)
    return out


# ---------------------------------------------------------------------------------------------------- the base field
# ---------------------------------------------------------------------------------------------------- the base field
@pure
def field(engine: Any) -> dict[tuple[int, int], int]:
    """The whole base field, (x, y) -> level, viewer-independent (spec §4).

    A square absent from the answer carries the ambient level, which is the floor (§2.4.4); that is also what lets a
    map with no light data answer without walking its squares.
    """
    from .read_queries import shared_query

    return shared_query(engine, ("lighting.field",), lambda: _field(engine))


@pure
def base(engine: Any, x: int, y: int) -> int:
    """This square's level before senses: the field's answer, or the map's ambient level."""
    x, y = int(x), int(y)
    width, height = int(engine.grid.width), int(engine.grid.height)
    if not (0 <= x < width and 0 <= y < height):
        return ambient(engine)["level"]
    return _base_bytes(engine)[y * width + x]


def base_without_projected_zones(engine: Any, x: int, y: int) -> int:
    """Base light excluding plug-in projected zones, for a zone hook deriving its own projection.

    A projected-zone hook may need the underlying light to derive its result. Reading the ordinary base here would
    re-enter that hook through typed_zones; this retains map, carried and stored-zone lights without recursion.
    """
    x, y = int(x), int(y)
    width, height = int(engine.grid.width), int(engine.grid.height)
    if not (0 <= x < width and 0 <= y < height):
        return ambient(engine)["level"]
    from .read_queries import shared_query

    cells = shared_query(engine, ("lighting.bytes_without_projected_zones",),
                         lambda: _paint(engine, include_projected_zones=False))
    return cells[y * width + x]


def _base_bytes(engine: Any) -> bytes:
    """The base field as one byte per square, row-major: computed once per pass and shared by every viewer (§6.1)."""
    from .read_queries import shared_query

    return shared_query(engine, ("lighting.bytes",), lambda: _paint(engine))


def _paint(engine: Any, *, include_projected_zones: bool = True) -> bytes:
    """The whole base field, one byte per square (spec §4.1 steps 2-3); the same lamps between the same walls give the
    same field, so it is painted once (combat/sight_lines.py answers)."""
    from .sight_lines import answers

    light = ambient(engine)
    floor, indoor = light["level"], light["indoor_level"]
    width, height = int(engine.grid.width), int(engine.grid.height)
    # Ambient declarations (notably indoor_level under sealed roofs) remain
    # meaningful even when the scene has no emitters or projected zones.
    if not declared(engine, include_projected_zones=include_projected_zones):
        return bytes([floor]) * (width * height)  # no light data anywhere: every square keeps the ambient level
    found = sources(engine) if include_projected_zones else _sources(engine, include_projected_zones=False)
    painted = tuple((source.cells, source.level) for source in found if source.level is not None)
    # Two lights of the same size on the same squares add up to one: composition is a maximum, never a sum (spec §2.4.3).
    lamps = frozenset((source.cells, source.bright_ft, source.dim_ft) for source in found if source.level is None)
    dimmed = frozenset((cell.x, cell.y) for zone in _dimming(engine) for cell in zone.affected_cells)
    known, key = answers(engine.grid), ("light", floor, indoor, painted, lamps, dimmed)
    if key not in known:
        cells = bytearray([floor]) * (width * height)
        if indoor is not None and indoor != floor:
            for x, y in _roofed_cells(engine):
                if 0 <= x < width and 0 <= y < height:
                    cells[y * width + x] = indoor
        for squares, level in painted:  # ambient regions paint over the floor and over each other: the later wins (§3.2)
            for x, y in squares:
                if 0 <= x < width and 0 <= y < height:
                    cells[y * width + x] = int(level)
        for squares, bright_ft, dim_ft in lamps:
            _emit(engine, squares, bright_ft, dim_ft, cells)
        for x, y in dimmed:
            if 0 <= x < width and 0 <= y < height and cells[y * width + x] > DARK:
                cells[y * width + x] -= 1
        known[key] = bytes(cells)
    return known[key]


def _dimming(engine: Any) -> list[Any]:
    """The areas that take one step off the light inside them (their ``visual`` says ``"light": {"dims": true}``)."""
    return [zone for zone in engine.state.zones.values() if zone.active and
            isinstance(light := (zone.trigger_profile.get("visual") or {}).get("light"), dict) and light.get("dims")]


def illuminated(engine: Any, source: LightSource) -> frozenset[tuple[int, int]]:
    """Squares receiving this source's bright light, through the same wall-aware rays as the full field."""
    if source.level is not None:
        return frozenset()
    if source.bright_ft <= 0:
        return frozenset()
    width, height = int(engine.grid.width), int(engine.grid.height)
    cells = bytearray(width * height)
    _emit(engine, source.cells, source.bright_ft, source.dim_ft, cells)
    return frozenset((x, y) for y in range(height) for x in range(width)
                     if cells[y * width + x] == BRIGHT)


def _field(engine: Any) -> dict[tuple[int, int], int]:
    floor = ambient(engine)["level"]
    width, height = int(engine.grid.width), int(engine.grid.height)
    cells = _base_bytes(engine)
    return {(x, y): cells[y * width + x] for y in range(height) for x in range(width)
            if cells[y * width + x] != floor}


def _roofed_cells(engine: Any) -> set[tuple[int, int]]:
    """Squares under a sealed roof: indoor light does not reach a storeroom on a day map (spec §3.2)."""
    surfaces = getattr(getattr(engine, "grid", None), "roof_surfaces", ()) or ()
    cells: set[tuple[int, int]] = set()
    for surface in surfaces:
        open_cells = getattr(surface, "open_cells", frozenset())
        skylight_cells = getattr(surface, "skylight_cells", frozenset())
        for x, y in getattr(surface, "cells", frozenset()) or ():
            if (x, y) not in open_cells and (x, y) not in skylight_cells:
                cells.add((int(x), int(y)))
    return cells


#: Disc geometry by (dim cells, bright cells); a hundred torches share one shape, and the shape is engine-free.
_ROWS: dict[tuple[int, int], tuple[tuple[int, int, int, int, int], ...]] = {}


def _rows_for(radius: int, bright_cells: int) -> tuple[tuple[int, int, int, int, int], ...]:
    """The disc's direction rows, as (ux, uy, stride, steps, bright steps), cached by the two radii.

    Every square inside a Chebyshev disc lies on exactly one reduced direction (ux, uy), and the k-th square along it is
    k*stride cells away. That is what lets one occluder ray stand for a whole row: the segments are nested.
    """
    key = (int(radius), int(bright_cells))
    rows = _ROWS.get(key)
    if rows is not None:
        return rows
    farthest: dict[tuple[int, int], int] = {}
    for dx in range(-radius, radius + 1):
        for dy in range(-radius, radius + 1):
            distance = max(abs(dx), abs(dy))
            if distance == 0 or distance > radius:
                continue
            step = math.gcd(abs(dx), abs(dy)) or 1
            direction = (dx // step, dy // step)
            if distance > farthest.get(direction, 0):
                farthest[direction] = distance
    built = []
    for (ux, uy), distance in sorted(farthest.items()):
        stride = max(abs(ux), abs(uy))
        steps = distance // stride
        built.append((ux, uy, stride, steps, min(steps, bright_cells // stride)))
    rows = tuple(built)
    if len(_ROWS) > 256:  # a bound on geometry kept for maps that never repeat a radius
        _ROWS.clear()
    _ROWS[key] = rows
    return rows


class _Disc:
    """A source origin's exact terrain sight queries, shared by every light that ever stands there."""

    def __init__(self, grid: Any, sx: int, sy: int) -> None:
        from .sight_lines import answers

        self.grid, self.sx, self.sy = grid, sx, sy
        self.answers: dict[tuple[int, int], bool] = answers(grid).setdefault(("light rays", sx, sy), {})

    def clear(self, x: int, y: int) -> bool:
        from .terrain_occlusion import crossed_cells, terrain_visible

        key = (x, y)
        if key not in self.answers:
            start, end = _Point(self.sx, self.sy, 0), _Point(x, y, 0)
            # Creature sight can target a wall's near face; light cannot pass
            # into that occupied endpoint. Keep all ray geometry in the shared
            # terrain predicate, with its exact (non-near-side) endpoint policy.
            self.answers[key] = terrain_visible(
                self.grid, start, end, list(crossed_cells(start, end)), near_endpoint=False
            )
        return self.answers[key]

    def reach(self, ux: int, uy: int, limit: int) -> int:
        """Stop at the first blocked cell; every candidate uses the shared terrain sight predicate."""
        for distance in range(1, limit + 1):
            if not self.clear(self.sx + distance * ux, self.sy + distance * uy):
                return distance - 1
        return limit


def _emit(engine: Any, squares: frozenset[tuple[int, int]], bright_ft: int, dim_ft: int, cells: bytearray) -> None:
    """Mark one source's disc through sight-clear rays (spec §4.1 step 2), keeping the maximum per square (step 3)."""
    # The source's own square is lit by its printed radii, whatever the grid size: a positive bright radius lights it
    # Bright, else a positive dim radius lights it Dim. Only the reach around it is quantized to whole squares.
    own_level = BRIGHT if bright_ft > 0 else DIM
    radius = dim_ft // _square(engine)
    bright_cells = bright_ft // _square(engine)
    top = BRIGHT if bright_cells > 0 else DIM  # the brightest level this source can put on any other square
    width, height = int(engine.grid.width), int(engine.grid.height)
    rows = _rows_for(radius, bright_cells) if radius > 0 else ()
    for sx, sy in sorted(squares):
        if not (0 <= sx < width and 0 <= sy < height):
            continue  # a source stored off the map lights nothing
        own = sy * width + sx
        was = cells[own]
        if own_level > was:
            cells[own] = own_level  # a source's own square is its own light, not its dim ring
        if radius <= 0:
            continue  # the printed reach is under one square: only the source's own square is lit
        if was >= top and _covered(cells, sx, sy, radius, width, height, top):
            continue  # every square in reach already shines at least as bright, so this disc cannot change anything
        disc = _Disc(engine.grid, sx, sy)
        for ux, uy, stride, steps, bright_steps in rows:
            limit = steps
            if ux > 0:
                edge = (width - 1 - sx) // ux
                if edge < limit:
                    limit = edge
            elif ux < 0:
                edge = sx // -ux
                if edge < limit:
                    limit = edge
            if uy > 0:
                edge = (height - 1 - sy) // uy
                if edge < limit:
                    limit = edge
            elif uy < 0:
                edge = sy // -uy
                if edge < limit:
                    limit = edge
            if limit <= 0:
                continue
            reach = disc.reach(ux, uy, limit)
            if reach <= 0:
                continue
            along = uy * width + ux
            bright = bright_steps if bright_steps < reach else reach
            first = own + along
            if bright > 0 and along > 0:
                # Bright is the top level, so a slice write over a reached run never lowers a square and runs in C.
                cells[first:first + along * bright:along] = bytes((BRIGHT,)) * bright
            elif bright > 0:
                index = own
                for _ in range(bright):
                    index += along
                    if cells[index] < BRIGHT:
                        cells[index] = BRIGHT
            index = own + along * bright
            for _ in range(reach - bright):
                index += along
                if cells[index] < DIM:
                    cells[index] = DIM


def _covered(cells: bytearray, sx: int, sy: int, radius: int, width: int, height: int, top: int) -> bool:
    """Whether every square this source could reach already shines at least as bright (spec §6.3 fallback).

    A lit street piles its sources on top of each other; a disc that changes nothing is dropped whole, which is what
    keeps a crowded map cheaper than one ray per source per direction. The caller only asks when the source's own
    square is already this bright, so one scan is cheap insurance against a wasted disc.
    """
    x0, x1 = max(0, sx - radius), min(width - 1, sx + radius)
    y0, y1 = max(0, sy - radius), min(height - 1, sy + radius)
    for y in range(y0, y1 + 1):
        row = y * width
        for x in range(x0, x1 + 1):
            if cells[row + x] < top:
                return False
    return True


# --------------------------------------------------------------------------------------------- one viewer's answer
def _position_of(value: Any) -> Any:
    """A Position or a 2-D map square, which is explicitly the authored ground layer."""
    if hasattr(value, "x") and hasattr(value, "y"):
        return value
    from .gate2_runtime_models import Position

    if len(value) == 3:
        x, y, z = value
    else:
        x, y = value
        z = 0
    return Position(x=int(x), y=int(y), z=int(z))


@pure
def seen_level(engine: Any, viewer: Any, position: Any) -> int:
    """The per-viewer level of one square (spec §4): the base field, after areas and after this viewer's own senses.

    viewer is the creature whose eyes are being asked; None asks about the square alone (no Darkvision, and no
    viewer-specific suppression), which is what a caller with no creature in hand means.
    """
    from .read_queries import shared_query

    point = _position_of(position)
    # The altitude is part of the answer: Darkvision measures 3D distance to the square (_feet_to), so a flier's square
    # and the ground square under it are different questions. The viewer's own position is a projected input too.
    key = ("lighting.seen", _viewer_key(viewer), (int(point.x), int(point.y), int(point.z)))
    return shared_query(engine, key, lambda: _seen_level(engine, viewer, point),
                        refs=(viewer,) if viewer is not None else ())


def _viewer_key(viewer: Any) -> Any:
    """What identifies a viewer inside a cached answer: the creature object and the square it is projected on."""
    if viewer is None:
        return None
    where = getattr(viewer, "position", None)
    return (id(viewer), (int(where.x), int(where.y), int(where.z)) if where is not None else None)


def _seen_level(engine: Any, viewer: Any, point: Any, subject: Any = None) -> int:
    if not declared(engine):
        return BRIGHT
    level = base(engine, point.x, point.y)
    if level > DARK and _area_dark(engine, viewer, point, subject=subject):
        level = DARK  # step 4: darkness beats light, whatever the torch says (§2.7)
    if level < BRIGHT and viewer is not None:
        feet = _darkvision(engine, viewer, point)
        if feet > 0 and _feet_to(engine, viewer, point) <= feet:
            level += 1  # step 5: Darkvision raises Dark to Dim and Dim to Bright within its reach (§2.8)
    return level


def _area_dark(engine: Any, viewer: Any, point: Any, *, subject: Any = None) -> bool:
    """Step 4: whether an area of darkness or heavy obscurement takes this square from this viewer (§4.1).

    Creature concealment keeps the subject in the query so target-qualified exemptions are not lost by replacing the
    creature with an anonymous terrain probe. Scalar square queries remain subject-free.
    """
    from . import senses, zones

    if not zones.heavy_zones(engine):
        return False
    probe = subject if subject is not None else senses.cell_probe(_position_of(point))
    if viewer is None:
        return any(zones.actor_inside_zone(engine, probe, zone) for zone in zones.heavy_zones(engine))
    return zones.dark_cell(engine, viewer, probe)


def _darkvision(engine: Any, viewer: Any, point: Any) -> int:
    """How far this viewer's Darkvision reaches toward one square, Pure Darkness and Clearsight included (§2.8)."""
    from .read_queries import shared_query

    if not _pure_zones(engine):
        # With no Pure Darkness on the table the range is the creature's own, so one answer serves every square.
        return shared_query(engine, ("lighting.darkvision", id(viewer)),
                            lambda: _darkvision_range(engine, viewer), refs=(viewer,))
    from . import senses

    return int(senses.reach(engine, viewer, "darkvision", senses.cell_probe(_position_of(point))) or 0)


def _darkvision_range(engine: Any, viewer: Any) -> int:
    from . import senses

    return int(senses.reach(engine, viewer, "darkvision", viewer) or 0)


def _pure_zones(engine: Any) -> list[Any]:
    """Areas of Pure Darkness, which a plain Darkvision row does not see through at all (spec §2.8)."""
    from . import senses, zones
    from .read_queries import shared_query

    return list(shared_query(engine, ("lighting.pure",),
                             lambda: [zone for zone in zones.typed_zones(engine) if senses.pure_zone(zone)]))


def _feet_to(engine: Any, viewer: Any, point: Any) -> int:
    return int(engine._distance_actor_to_cell(viewer, _position_of(point)))


def _view_bytes(engine: Any, viewer: Any) -> bytes:
    """One viewer's resolved field, one byte per square, row-major: shared inside one pass (§6.1)."""
    from .read_queries import shared_query

    return shared_query(engine, ("lighting.view", _viewer_key(viewer)),
                        lambda: _view(engine, viewer), refs=(viewer,) if viewer is not None else ())


def _view(engine: Any, viewer: Any) -> bytes:
    """Project the scalar answer onto each map cell so field and scalar levels agree.

    Each square is queried at its own terrain altitude, or ground level when no
    elevated surface is authored. Darkvision never substitutes the viewer's altitude.
    """
    from . import zones

    width, height = int(engine.grid.width), int(engine.grid.height)
    dark, levels = zones.dark_squares(engine, viewer), bytearray(_base_bytes(engine))
    reach = _darkvision(engine, viewer, viewer.position) if viewer is not None else 0
    if dark is not None and not dark and not reach:
        return bytes(levels)  # every eye sees the light as it falls
    pure = _pure_zones(engine)
    for y in range(height):
        for x in range(width):
            open_square = dark is not None and (x, y) not in dark
            if levels[y * width + x] == BRIGHT and open_square:
                continue  # nothing takes full light away, and no sense adds to it
            roof_ft = engine.grid.roof_height_at(x, y) if hasattr(engine.grid, "roof_height_at") else None
            z = int(roof_ft // 5) if roof_ft is not None else 0
            if pure or not open_square:
                levels[y * width + x] = _seen_level(engine, viewer, _position_of((x, y, z)))
            elif reach and engine._distance_actor_to_cell(viewer, _Point(x, y, z)) <= reach:
                levels[y * width + x] += 1  # Darkvision is all there is to add, one step as far as it reaches
    return bytes(levels)


@pure
def seen_field(engine: Any, viewer: Any) -> dict[tuple[int, int], int]:
    """The whole per-viewer field for a payload (spec §7.1): one answer per square, this viewer's own eyes."""
    width, height = int(engine.grid.width), int(engine.grid.height)
    cells = _view_bytes(engine, viewer)
    return {(x, y): cells[y * width + x] for y in range(height) for x in range(width)}


def heavily_obscured(engine: Any, viewer: Any, position: Any, *, subject: Any = None) -> bool:
    """Whether this viewer cannot see into the square at all: Heavily Obscured, level Dark (spec §2.5).

    ``subject`` is used only by creature-level sight checks that need its qualified concealment rules.
    """
    return _seen_level(engine, viewer, _position_of(position), subject=subject) == DARK


def perceivable(engine: Any, viewer: Any, position: Any, *, subject: Any = None) -> bool:
    """Whether one exact 3-D cell is both physically reachable by sight and not Dark to this viewer."""
    from . import senses

    point = _position_of(position)
    probe = senses.cell_probe(point)
    # This endpoint is a cell of a creature, not an empty terrain surface.
    # Preserve the ordinary creature-origin volume ray even for an airborne viewer.
    probe.near_side = True
    return senses.physical_sight(engine, viewer, probe) and not heavily_obscured(
        engine, viewer, point, subject=subject
    )


def creature_heavily_obscured(engine: Any, viewer: Any, creature: Any) -> bool:
    """Whether no occupied body cell is both physically visible and lit to this viewer.

    Light and sight use the same occupied volume and a cell counts only when both rules agree on that exact cell.
    Keep the creature as the subject of its darkness query so typed exemptions remain effective.
    """
    from . import senses

    cells = getattr(creature, "face", None) or (engine._actor_volume(creature) if (
        creature.position.z or engine.grid.finite_heights
    ) else engine._actor_cells(creature))
    if not cells:
        cells = [(creature.position.x, creature.position.y, creature.position.z)]
    for cell in cells:
        x, y = int(cell[0]), int(cell[1])
        z = int(cell[2]) if len(cell) > 2 else int(creature.position.z)
        point = _position_of((x, y, z))
        if perceivable(engine, viewer, point, subject=creature):
            return False
    return True


def dim(engine: Any, viewer: Any, position: Any) -> bool:
    """Whether this viewer's eyes are in Dim Light at the square: Lightly Obscured (spec §2.6)."""
    return seen_level(engine, viewer, position) == DIM


def obscured(engine: Any, viewer: Any, position: Any) -> bool:
    """Whether this viewer sees the square as anything but Bright: Lightly or Heavily Obscured (spec §2.4)."""
    return seen_level(engine, viewer, position) < BRIGHT


def attack_modes(engine: Any, viewer: Any, target: Any) -> tuple[str, ...]:
    """The light contributions to one attack, uncancelled and in the engine's order (spec §2.5).

    A square the attacker cannot see into makes the target unseen (Disadvantage); an attacker standing in one is
    unseen itself (Advantage); both cancel, exactly as the areas already do (combat/zones.py attack_modes).
    """
    return tuple(mode for mode, applies in
                 (("DISADVANTAGE", creature_heavily_obscured(engine, viewer, target)),
                  ("ADVANTAGE", creature_heavily_obscured(engine, target, viewer))) if applies)


def perception_mode(engine: Any, actor: Any) -> str:
    """DISADVANTAGE for a sight check made from Dim Light, else NORMAL (spec §2.6).

    A creature whose own sense sees through the named Darkness it stands in (DARK_BASE_DARKNESS: "a creature with
    Darkvision can see through this Darkness") is not made to look through Dim Light for that check: the Darkness is
    the printed answer, and the Dim level it leaves behind is Darkvision's raise (spec §2.8, E10), not a penalty.
    """
    from . import zones

    if not dim(engine, actor, actor.position):
        return "NORMAL"
    if zones.pierced_cell(engine, actor, _probe_of(actor.position)):
        return "NORMAL"
    return "DISADVANTAGE"


def _probe_of(position: Any) -> Any:
    from . import senses
    return senses.cell_probe(_position_of(position))


def views(engine: Any, viewers: Iterable[Any]) -> list[dict[tuple[int, int], int]]:
    """The resolved field for a whole table of viewers in one pass (spec §6.3), painting the base field once.

    One viewer's answer is a pure query; the table's answer is twelve of them, and the expensive part - the base field
    and its occlusion - is shared. The answers are copies, one per viewer, and nothing survives the call.
    """
    from .read_queries import read_frame

    with read_frame(engine):
        return [seen_field(engine, viewer) for viewer in viewers]


def summaries(engine: Any, viewers: Iterable[Any]) -> list[dict[str, Any]]:
    """The per-viewer light payloads of a table read in one pass (spec §6.3, §7.1): one base field, many eyes."""
    from .read_queries import read_frame

    with read_frame(engine):
        return [summary(engine, viewer) for viewer in viewers]


@pure
def own_light(engine: Any, viewer: Any) -> list[dict[str, Any]]:
    """The lights this creature itself carries or wears (its sheet, and in S4 what the AI knows it can see by)."""
    return [{"name": source.name, "bright_ft": source.bright_ft, "dim_ft": source.dim_ft,
             "color": source.color, "magical": source.magical}
            for source in sources(engine) if source.following == viewer.entity_id]


#: Two bits per square, packed four squares to a byte in row-major order (spec §7.1): index = a<<6 | b<<4 | c<<2 | d.
_PACKED = [((index >> 6) & 3) | (((index >> 4) & 3) << 2) | (((index >> 2) & 3) << 4) | ((index & 3) << 6)
           for index in range(256)]


def _pack(levels: bytes) -> bytes:
    """Two bits per square, row-major, the last byte zero-padded: 2,400 squares become 600 bytes (spec §7.1)."""
    body = len(levels) - len(levels) % 4
    packed = bytes(_PACKED[(a << 6) | (b << 4) | (c << 2) | d] for a, b, c, d in
                   zip(levels[0:body:4], levels[1:body:4], levels[2:body:4], levels[3:body:4]))
    tail = levels[body:]
    if not tail:
        return packed
    value = 0
    for shift, level in enumerate(tail):
        value |= level << (2 * shift)
    return packed + bytes((value,))


@pure
def summary(engine: Any, viewer: Any) -> dict[str, Any]:
    """The compact per-viewer light payload of the table (spec §7.1), built from this viewer's own answers.

    cells is the resolved field, row-major, two bits per square; the table composites it under the fog mask, so a
    square the viewer has never seen keeps whatever it already drew instead of turning lit.
    """
    row = ambient(engine)
    return {"schema": SCHEMA, "by": getattr(viewer, "entity_id", None),
            "ambient": {"time_of_day": row["time_of_day"], "level": row["level"]},
            "own": own_light(engine, viewer),
            "cells": base64.b64encode(_pack(_view_bytes(engine, viewer))).decode("ascii"), "level_at": {}}


# ---- folded from combat/ext/lighting.py (ENGINEIN3B) ----
def darkness_maker(engine: Any, actor: Any, action: Any) -> dict[str, bool] | None:
    """Whether an owned ability makes Darkness (spec §9, §11 S4): its own typed data says the area it makes is darkness.

    The field is the area's typed ``visual.darkness`` -- the same field combat/zones.py ``_heavy`` reads on a zone's
    trigger_profile to treat an area as darkness (zones.py:1297), set at compile time by
    combat/factory_compiler.py ``_zone_visual`` (factory_compiler.py:3940). The answer is a pure read of the action's
    parameters (the compiled ``typed.zone_spec.visual``); the scan covers the whole tree, so a nested area spec is
    still classified by its own field. No typed field, no answer: None.
    """
    stack = [getattr(action, "parameters", None)]
    while stack:
        item = stack.pop()
        if isinstance(item, dict):
            visual = item.get("visual")
            if isinstance(visual, dict) and visual.get("darkness"):
                return {"creates_darkness": True}
            stack.extend(item.values())
        elif isinstance(item, (list, tuple)):
            stack.extend(item)
    return None


def _check_uses_sight(engine: Any, actor: Any) -> bool:
    """Explicitly nonvisual check provenance is not changed by dim light; unmarked checks use ordinary sight."""
    from .check_context import current

    senses = current(engine, actor).get("senses")
    return not isinstance(senses, (list, tuple, set)) or not senses or "sight" in senses


def _dim_perception_answer(engine: Any, actor: Any, skill: Any) -> str | None:
    """The one Dim Light rule for a sight Perception check (spec §2.6, §5.3 row 8), shared by both check hooks."""
    if str(skill or "") != "Perception" or not _check_uses_sight(engine, actor):
        return None

    return "DISADVANTAGE" if perception_mode(engine, actor) == "DISADVANTAGE" else None


def dim_sight_check(engine: Any, actor: Any, ability: str, skill: Any, against: Any, hazards: Any) -> str | None:
    """A Wisdom (Perception) check made from Dim Light is at Disadvantage (spec §2.6, §5.3 row 8).

    The caller has already named this check's hazards, and this answer joins them as one more printed contribution, so
    the ordinary combination and cancellation apply unchanged. Any other skill, Bright Light, and every map with no
    light data answer None.
    """
    return _dim_perception_answer(engine, actor, skill)


def dim_perception_check(engine: Any, actor: Any, ability: str, skill: Any, against: Any) -> str | None:
    """The same Dim Light rule for an ordinary sight Perception check that names no hazard (spec §2.6, §5.3 row 8).

    ability_check_hazard_mode runs only for a check that names hazards, so Analyze's Wisdom (Perception) roll, which
    supplies the target and no hazards, is answered here. check_modes unions the answers, so a check that gets both
    still resolves to one Disadvantage.
    """
    return _dim_perception_answer(engine, actor, skill)


def dim_search(engine: Any, actor: Any) -> str | None:
    """The same rule for the Search and Sweep actions (spec §5.3 row 9: stealth.search_modes).

    check_modes runs the hazard hook only for a check that names hazards, and an ordinary Search names none, so this
    is the documented seam that can answer for one without editing check_mode or check_modes.
    """

    return "DISADVANTAGE" if perception_mode(engine, actor) == "DISADVANTAGE" else None
