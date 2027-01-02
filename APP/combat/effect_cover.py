"""Read-only origin-cell cover shared by native attacks and spatial saves.

Terrain/objects, zone cover and directional edges use the same ray helpers.
Attack queries retain historical visibility and ability restrictions. Effect
queries separate physical blockage from obscurement and may originate at a
single point instead of impersonating a creature with its whole footprint.
"""
from .relation_models import opposed
from .space import SurfacePoint, point, position, projection, ray as spatial_ray, surface_ray
from .hold_position import grappled_by

CONDITION = 'condition:typed.target_cover_ignored'


def apply(ctx, row):
    from .typed_executor import effect_expiry, effect_subjects
    for target in effect_subjects(ctx, row, harmful=True):
        expiry = effect_expiry(ctx, row, target, condition=True)
        deadline = f" Until the start of {ctx.actor.display_name}'s next turn." if expiry == "START_OF_SOURCE_NEXT_TURN" else ""
        ctx.engine._apply_condition(target, CONDITION, ctx.source, ctx.actor.entity_id,
            expires_on=expiry,
            data={'by_aspect': row.get('by_aspect') or '',
                  'label': f'{ctx.actor.display_name} ignores Half and Three-Quarters Cover when using '
                           f'{str(row.get("by_aspect") or "").rsplit(".", 1)[-1].title() or "their"} talents against {target.display_name}.{deadline}'})


FACE = 'condition:typed.shield_face'
TOTAL = 99
EDGES = {'north': (0, -1), 'south': (0, 1), 'west': (-1, 0), 'east': (1, 0)}


def face(ctx, row):
    """A Shield Face: a wall on one edge of the user's space that goes where they go. ``edge`` names it, or faces the attacker.
    One at a time: a row with a ``duration`` raises a new one, a row without turns the one that stands.
    ``cover`` is what it gives: 5 for Three-Quarters Cover, TOTAL for Total Cover. ``slows_ft``: forced movement across it is that much shorter."""
    from .typed_executor import effect_expiry
    actor = ctx.actor
    edge = row.get('edge')
    if edge is None:  # pivoted at whoever attacks
        dx, dy = ctx.target.position.x - actor.position.x, ctx.target.position.y - actor.position.y
        edge = ('east' if dx > 0 else 'west') if abs(dx) > abs(dy) else ('south' if dy > 0 else 'north')
    cover = row.get('cover', 5)
    label = 'Total Cover' if cover == TOTAL else 'Three-Quarters Cover'
    old = next((held for held in actor.conditions.values() if held.condition_id == FACE), None)
    if old and 'duration' not in row:  # turned, for as long as it stood anyway
        old.data = {**old.data, 'edge': edge, 'cover': cover, 'label': f"Shield Face to the {edge}: {label} ({old.data['width_ft']} feet wide)"}
        return
    ctx.engine._remove_condition(actor, FACE, ctx.source)
    ctx.engine._apply_condition(actor, FACE, ctx.source, actor.entity_id, expires_on=effect_expiry(ctx, row, actor, condition=True),
        data={'edge': edge, 'cover': cover, 'width_ft': row['width_ft'], 'slows_ft': row.get('slows_ft', 0), 'label': f"Shield Face to the {edge}: {label} ({row['width_ft']} feet wide)"})


def faces(engine, gives='cover'):
    """Every Shield Face raised now: (the bearer's square center, half its space, its direction, half its width, its cover or its ``slows_ft``), in squares."""
    out = []
    for actor in engine.state.actors.values():
        for held in actor.conditions.values():
            if held.condition_id == FACE and actor.active:
                cells = engine._actor_cells(actor)
                side = len({x for x, _y in cells}) / 2
                middle = (sum(x for x, _y in cells) / len(cells), sum(y for _x, y in cells) / len(cells))
                out.append((middle, side, EDGES[held.data['edge']], held.data['width_ft'] / 10, held.data.get(gives, 5)))
    return out


def behind_face(raised, start, end):
    """The cover of the raised Shield Face the line from start to end comes in through (0: none)."""
    for (x, y), side, (dx, dy), half, cover in raised:
        ahead, after = (start.x - x) * dx + (start.y - y) * dy, (end.x - x) * dx + (end.y - y) * dy
        if ahead > side >= after:
            part = (ahead - side) / (ahead - after)
            if abs((start.x + part * (end.x - start.x) - x) * dy + (start.y + part * (end.y - start.y) - y) * dx) <= half + 1e-9:
                return cover
    return 0


def slowed_ft(engine, start, end):
    """How many feet a Shield Face between these squares takes off forced movement."""
    raised = faces(engine, 'slows_ft')
    return max(behind_face(raised, start, end), behind_face(raised, end, start)) if raised else 0


def face_cover(engine, attacker, target):
    """What a melee attack meets: a Shield Face raised against it, and no other cover."""
    raised = faces(engine)
    return min(behind_face(raised, position(point(a)), position(point(b)))
               for a in engine._actor_volume(attacker) for b in engine._actor_volume(target)) if raised else 0


def granted(engine, attacker_id, target, ranged=False, origins=()):
    """Cover a condition gives against everything, wherever it comes from (rule "cover": 2 for Half, 5 for Three-Quarters, 99
    for Total: no attack hits and no harmful effect from outside takes hold), or against ranged attacks only
    ("cover_vs_ranged"). "body_shield": as much, from a creature it is grappling, against anyone else. ``cover_from_outside`` protects against sources outside the granting zone."""
    from .typed_executor import condition_rule_instances
    shielded = any(held.entity_id != attacker_id for held in grappled_by(engine, target))
    cover = 0
    if ranged:
        for source in engine.state.actors.values():
            if source is target or source.team_id != target.team_id or not source.active:
                continue
            for _, rule in condition_rule_instances(source):
                if screen := rule.get("ranged_shelter"):
                    feet = engine._distance_actor_to_actor(source, target)
                    if feet <= screen["range_ft"] and source.position.z > target.position.z:
                        cover = max(cover, 5)
                    elif feet <= screen.get("near_ft", -1):
                        cover = max(cover, 2)
    for held, row in condition_rule_instances(target):
        if attacker_id != held.source_actor_id:
            cover = max(cover, row.get("cover_except_source", 0))
        cover = max(cover, row.get('cover') or 0, ranged and row.get('cover_vs_ranged') or 0, shielded and row.get('body_shield') or 0)
        if row.get('cover_from_outside'):
            zone = engine.state.zones[held.data['zone_id']]
            if not origins and attacker_id in engine.state.actors:
                from .shot_geometry import source_cells
                origins = source_cells(engine, engine.state.actors[attacker_id], target)
            if origins and not any(position(cell) in zone.affected_cells for cell in origins):
                cover = max(cover, row['cover_from_outside'])
    return cover


def in_cloud(engine, target, viewer=None):
    return any(body.active and opposed(body, target) and (viewer is None or opposed(body, viewer))
               and (radius := c.data.get("rule", {}).get("cloud_radius"))
               and engine._distance_actor_to_actor(body, target) <= radius
               and (viewer is None or engine._distance_actor_to_actor(body, viewer) <= radius)
               for body in engine.state.actors.values() for c in body.conditions.values())


def reduction(engine, attacker, target, cover, mode=None):
    from .shot_geometry import action
    from .typed_reactions import attack_defenses
    current = action(engine, attacker)
    if current is None or not cover or cover > 5:
        return None
    if cover == 2 and in_cloud(engine, target):
        return 1
    typed = current.parameters.get('typed') or {}
    from .attack_modes import next_attack_marks
    if any(shot.get("ignore_cover") for _, shot in next_attack_marks(attacker, target)):
        return 2
    # "Your attacks ignore Half Cover": a "defense" row of kind ignore_cover, its amount the most cover it passes (2 or 5).
    if any(cover <= row['amount'] for row in attack_defenses(engine, attacker, target, 'ignore_cover', typed, current.source_definition_id, mode)):
        return 2
    return covered_levels(engine, attacker, target, current, cover)


def passes(typed):
    """The Cover an ability itself looks past, on an attack or a Dexterity save: Half ("Source Pulse ignores Half Cover"), or anything short of Total."""
    return 5 if typed.get('ignores_cover') else 2 if typed.get('ignores_half_cover') else 0


def covered_levels(engine, attacker, target, current, cover):
    """Pure shared query for attack and spatial-save cover consumers."""
    if attacker is None or current is None or cover > 5:
        return None
    typed = current.parameters.get('typed') or {}
    from .targeting import grasped
    if cover <= passes(typed) or grasped(attacker, target, current):
        return 2
    aspect = typed.get('aspect')
    for condition in target.conditions.values():
        if (condition.condition_id == CONDITION and condition.source_actor_id == attacker.entity_id
                and (not condition.data.get('by_aspect') or condition.data['by_aspect'] == aspect)):
            return 2
    # inside its own area that says so ("every attack you make inside ... ignores Half/Three-Quarters Cover")
    if any((condition.data.get('rule') or {}).get('cover_ignored') and condition.source_actor_id == attacker.entity_id
           for condition in attacker.conditions.values()):
        return 2
    # or it looks past Half Cover, whoever gave it that ("allies ignore Half Cover"), or its target cannot use Half Cover
    if cover == 2 and any((condition.data.get('rule') or {}).get('half_cover_ignored')
                          for who in (attacker, target) for condition in who.conditions.values()):
        return 2
    # or against a creature laid open to everyone (Sovereign Fault: "ignoring all Resistance, Cover ..."), or whose cover is suppressed
    if any((condition.data.get('rule') or {}).get(word) for condition in target.conditions.values() for word in ('laid_open', 'loses_cover')):
        return 2
    # a weapon whose shots step Cover down (rule "cover_steps"; the condition names the weapon)
    from .weapon_delivery import weapon_identity
    return next((condition.data['rule']['cover_steps'] for condition in attacker.conditions.values()
                 if (condition.data.get('rule') or {}).get('cover_steps') and condition.data.get('weapon') == weapon_identity(engine, current.source_definition_id, typed, current.parameters)), None)


def rays(engine, origins, targets, *, purpose='attack'):
    grid, targets = engine.grid, sorted({point(cell) for cell in targets})
    for a in sorted({point(cell) for cell in origins}):
        for b in targets:
            start, end = position(a), position(b)
            if isinstance(start, SurfacePoint) or isinstance(end, SurfacePoint):
                from .terrain_occlusion import segment_clear
                clear = segment_clear(grid, start, end, physical=purpose!='attack')
                if clear:
                    yield start, end, surface_ray(start,end)
                continue
            ray = spatial_ray(start, end) if start.z or end.z else grid.ray_cells(start, end)
            if purpose == 'attack':
                clear = grid.line_of_sight(start, end)
            else:
                clear = (not grid.roof_ray_blocked(start, end)
                         and not any(grid.terrain_at(cell, 'BLOCKED') for cell in ray[1:]))
            if clear:
                yield start, end, ray


def ray_bonus(engine, ray, *, deep=False, ignore=()):
    """An attack with ``half_cover_materials`` passes only map Half Cover made entirely of the listed materials."""
    from .terrain_materials import at
    grid = engine.grid
    deep_cells = engine.__dict__.get('_cover_three_quarters', set()) if deep else set()
    terrain = max((5 if projection(cell) in deep_cells else 2
                   for cell in ray[1:-1] if grid.terrain_at(cell, 'SIMPLE_COVER')
                   if not ignore or projection(cell) in engine.__dict__.get('_cover_three_quarters', ())
                   or not (materials := [r['material'] for r in at(grid, cell) if r['terrain_type'] == 'SIMPLE_COVER'])
                   or not set(materials).issubset(ignore)), default=0)
    roof = grid.roof_cover_bonus(position(ray[0]), position(ray[-1])) if ray else 0
    return max(terrain, roof)


def terrain_bonus(engine, origins, targets, *, deep=False):
    """The least Cover any clear ray between the two bodies meets; one ray that meets none settles it."""
    frame = getattr(engine, '_shot_geometry', None)
    action = frame and frame['action']
    ignore = action and (action.parameters.get('typed') or {}).get('half_cover_materials')
    raised, least = faces(engine), None
    for a, b, ray in rays(engine, origins, targets):
        bonus = max(ray_bonus(engine, ray, deep=deep, ignore=ignore), behind_face(raised, a, b) if raised else 0)
        if not bonus:
            return 0
        least = bonus if least is None else min(least, bonus)
    return least or 0


def query(engine, origin_cells, source_actor_id, target, *, purpose='effect', target_cells=None):
    """Return {bonus: 0|2|5, blocked: bool}; empty origins are unknown, never inferred."""
    if purpose not in ('attack', 'effect'):
        raise ValueError('cover purpose must be attack or effect')
    origins = tuple(sorted({point(cell) for cell in origin_cells}))
    targets = tuple(engine._actor_volume(target) if target_cells is None else target_cells)
    if not origins or not targets:
        return {'bonus': 0, 'blocked': False}
    source = engine.state.actors.get(source_actor_id)
    physical = list(rays(engine, origins, targets, purpose='effect'))
    selected = physical if purpose == 'effect' else list(rays(engine, origins, targets))
    values, raised = [], faces(engine)
    bodies = {cell for actor in engine.state.actors.values()
              if actor.active and actor.entity_id not in (source_actor_id, target.entity_id)
              for cell in engine._actor_volume(actor)} if purpose == 'effect' else set()
    for a, b, ray in selected:
        body = 2 if any(point(cell) in bodies for cell in ray[1:-1]) else 0
        values.append(max(ray_bonus(engine, ray, deep=True), body, behind_face(raised, a, b) if raised else 0))
    bonus = max(min(values, default=0), granted(engine, source_actor_id, target, purpose == 'attack', origins))
    if source is not None and purpose == 'effect' and point(source.position) in origins:  # an effect that comes from its user over an area's edge
        from .attack_modes import crossing_cover
        bonus = max(bonus, crossing_cover(engine, source, target)[0])
    # Aura cover is attack-only protection; do not silently broaden it to saves.
    if purpose == 'attack' and source is not None:
        from .terrain_materials import aura_cover
        bonus = max(bonus, int(aura_cover(engine, source, target) or 0))
    return {'bonus': bonus, 'blocked': not physical}


# --- Destructible walls ---
"""Shared destructible walls (consumers: Force second pass and native wall attacks).

Walls you can break, walls you lay out, and walls the built-in AI raises. The walls themselves are combat/zones.py's; their numbers are combat/rules/terrain.json's "walls".

  Attack a wall section   an Action: its best weapon's attacks (Extra Attack included) against a solid wall's
                          5-foot section within its reach or range. The wall's AC and hit points come from its text,
                          worked out with its creator's numbers: per section ("Each section has AC 15, Hit Points equal
                          to 20 + twice your Cultivation Level": Raise the Load-Bearing Wall, Force Wall, Glacier Wall,
                          Humble Wall) or for the whole wall ("The wall has: AC 15; HP equal to 10 x your CL": Lava Wall,
                          Scripture Wall, Puzzle Wall), with its immunities, resistances and vulnerabilities. A destroyed
                          section opens; a destroyed wall ends (and leaves what it leaves, like Lava Wall's Obsidian).
                          A wall whose text prints no AC or hit points is not offered as a damageable wall.
  Data seam               wall height_ft/base_altitude_ft survive compilation. Optional
                          placement="surface_or_anchors" requires a material surface under every cell
                          or solid anchors at both ends. Missing placement leaves old walls unchanged.
                          This is generic wall geometry, not creature flight or magical standing support.
  Wall point              free, player only: its next wall runs from the square it is raised at through the points laid
                          out, in order (combat/zones.py wall_cells_for); "Clear wall points" forgets them.
  tactical()              for the built-in AI: a wall raised where it cuts the line between the caster and enemies at a
                          distance is worth raising when it screens two or more of them, or one while the caster is at
                          half its hit points or less (the three best squares; placing it on enemies was already offered).
"""


import re
from typing import Any


SECTION_KEY = "sections"      # trigger_profile: {"x,y": damage taken} for a wall whose hit points are per section
WALL_KEY = "wall_damage"      # trigger_profile: damage the whole wall has taken


def _formula(text: Any, numbers: dict[str, Any]) -> int | None:
    """"15", "12+pb", "20+2*cl", "save_dc" with the wall creator's numbers."""
    if text is None:
        return None
    total = 0
    for term in str(text).replace(" ", "").split("+"):
        value = 1
        for factor in term.split("*"):
            if re.fullmatch(r"\d+", factor):
                value *= int(factor)
            else:
                value *= int(numbers.get(factor) or {"pb": 2, "cl": 1, "save_dc": 10}.get(factor, 0))
        total += value
    return total


def stats(zone: Any) -> dict[str, Any] | None:
    """The wall's AC and hit points (``half_hp`` halves its improved HP; None when the text prints neither, or the wall is not solid), or those
    of each square of a field that can be cut open (zone field "sections"). ``layers`` many times a fatal hit
    restores ``reset_hp``. A centre object with ``adapts`` gains immunity to those types it takes through next round."""
    rule = (zone.trigger_profile.get("wall") or {}).get("object") or zone.trigger_profile.get("centre_object") or zone.trigger_profile.get("sections") or {}
    numbers = zone.trigger_profile.get("numbers") or {}
    ac, hp = _formula(rule.get("ac"), numbers), _formula(rule.get("hp"), numbers)
    if ac is None or hp is None:
        return None
    for layer in zone.trigger_profile.get("layers_on_object", ()):
        hp += layer["hp"]
        ac = max(1, ac + layer.get("ac", 0))
        if "threshold" in layer:
            rule = {**rule, "threshold": max(_formula(rule.get("threshold"), numbers) or 0, layer["threshold"])}
    if zone.trigger_profile.get("cracked"):  # any hit breaks it
        rule, hp = {**rule, "threshold": 0, "resist": [], "resist_below_cl": False}, 1
    if rule.get("half_hp"):  # halve the wall's printed HP after all improvements
        hp //= 2
    hp = max(1, hp - int(zone.trigger_profile.get("weakened_by") or 0))
    ac += int(zone.trigger_profile.get("reinforced") or 0)
    return {"ac": ac, "hp": hp, "posts": int(rule.get("posts") or 0), "falls_at": int(rule.get("falls_at") or 1), "scope": rule.get("scope") or "section", "threshold": (_formula(rule.get("threshold"), numbers) or 0) + int(zone.trigger_profile.get("reinforced_threshold") or 0), "immune": [str(kind).upper() for kind in rule.get("immune") or []],
            "panel_ft": rule.get("panel_ft"),
            "resist_below_cl": bool(rule.get("resist_below_cl")),  # Resistance to everything a creature of a lower Cultivation Level deals to it
            "spared_while": rule.get("spared_while"),  # while its owner is in this state such a creature does not damage it at all
            "layers": rule.get("layers", int(bool(rule.get("holds_once")))), "reset_hp": rule.get("reset_hp", 1),
            "vulnerable": [str(kind).upper() for kind in rule.get("vulnerable") or []],
            "resist_mundane": [str(kind).upper() for kind in rule.get("resist_mundane") or []],
            **({"resist": [str(kind).upper() for kind in rule["resist"]]} if rule.get("resist") else {})}  # plain Resistance (Force Wall)


def panel(zone: Any, section: Any) -> tuple[Any, ...]:
    """The squares that share this section's hit points: its own, or its whole panel ("panel_ft": 10, laid in the wall's order)."""
    wide = int((stats(zone) or {}).get("panel_ft") or 5) // 5
    at = zone.affected_cells.index(section) // wide * wide if wide > 1 else 0
    return zone.affected_cells[at:at + wide] if wide > 1 else (section,)


WALL_TAGS = {"structure": True, "barrier": True, "temporary_barrier": True}  # what an ability's words call a raised wall


class WallSection:
    """One section of a wall raised by a power, with the fields the object rules read (objects.deal, object_rules.has_tag)."""
    unattended = flammable = False
    object_kind = "WALL"

    def __init__(self, zone: Any, section: Any) -> None:
        numbers = stats(zone)
        self.zone, self.position, self.object_id = zone, section, zone.zone_id
        self.ac, self.damage_threshold, self.damage_immunities = numbers["ac"], numbers["threshold"], numbers["immune"]
        self.component = {"name": zone.trigger_profile.get("name") or "Wall", **WALL_TAGS,
                          "resist": numbers.get("resist"), "vulnerable": numbers["vulnerable"], "resist_mundane": numbers["resist_mundane"],
                          "resist_below_cl": numbers["resist_below_cl"], "spared_while": numbers["spared_while"],
                          "damage_marks": zone.trigger_profile.get("damage_marks") or {}}

    @property
    def current_hp(self) -> int:
        return hit_points_left(self.zone, self.position)

    @property
    def destroyed(self) -> bool:
        return not self.zone.active or self.position not in sections_of(self.zone)

    def damaged(self, engine: Any, result: dict[str, Any], source: str) -> dict[str, Any]:
        """Take one worked-out instance of damage (object_rules.work_out) off this section."""
        kinds = sorted({kind for _amount, kind in result["packets"]}) or ["UNTYPED"]
        _damage(engine, self.zone, self.position, int(result["total"]), source, " and ".join(kinds))
        return {**result, "destroyed": self.destroyed}


def sections_of(zone: Any) -> tuple[Any, ...]:
    """The squares its hit points stand in: a wall's own, or the middle of an area a small placed thing gives (a lantern, an
    anchor), or the squares halfway out where its ``posts`` stand: when ``falls_at`` of them are destroyed the area ends."""
    thing = zone.trigger_profile.get("centre_object")
    if thing and thing.get("posts"):
        middle, off = zone.center, max(1, zone.radius_cells // 2)
        squares = [middle.model_copy(update={"x": middle.x + dx * off, "y": middle.y + dy * off}) for dx, dy in ((0, -1), (1, 0), (0, 1), (-1, 0))]
        return tuple(cell for cell in squares[:thing["posts"]] if f"{cell.x},{cell.y}" not in (zone.trigger_profile.get("fallen") or ()))
    return (zone.center,) if thing else zone.affected_cells


def in_way(engine, actor, attacker, protected, name):
    """The owned wall crossed by this attack, and the part it crosses."""
    from . import zones
    from .space import ray

    for zone in zones.typed_zones(engine):
        if zone.owner_id == actor.entity_id and zone.trigger_profile.get("name") == name and zones._line_crosses_wall(zone, attacker, protected):
            cells = {(x, y) for x, y, z in ray(attacker.position, protected.position)[1:-1]}
            return zone, next(cell for cell in sections_of(zone) if (cell.x, cell.y) in cells)


def section_at(engine: Any, cell: Any) -> tuple[Any, Any] | None:
    """The attackable wall and section in that square."""
    from . import zones

    for zone in zones.typed_zones(engine):
        if stats(zone) is None:
            continue
        opened = {tuple(row["cell"]) for row in zone.trigger_profile.get("openings") or []}
        for section in sections_of(zone):
            if (section.x, section.y) == (cell.x, cell.y) and (section.x, section.y) not in opened:
                return zone, section
    return None


def weaken_barrier(ctx: Any, eff: dict[str, Any]) -> None:
    """The barrier the target has just raised stands with this many Hit Points fewer."""
    from .event_filters import raised_barrier
    from .state_events import record_zone_update
    from .typed_amounts import effect_flat
    from .typed_executor import _effect_dice, _roll

    zone = raised_barrier(ctx.engine, ctx.target)
    less = _roll(ctx, ctx.dice(_effect_dice(ctx, eff), flat=effect_flat(eff, ctx.numbers), formula=eff.get("formula")), "DAMAGE")
    zone.trigger_profile = {**zone.trigger_profile, "weakened_by": less}
    record_zone_update(ctx.engine, zone)


def crack(engine: Any, zone: Any, *, broken: bool = False) -> None:
    """A Cracked barrier: any hit breaks it. ``broken``: it falls at once."""
    from . import zones
    from .state_events import record_zone_update

    zone.trigger_profile = {**zone.trigger_profile, "cracked": True}
    record_zone_update(engine, zone)
    if broken:
        zones.remove(engine, zone, "SHATTERED")
        zones.sync_walls(engine)


def hit_points_left(zone: Any, section: Any) -> int:
    row = stats(zone) or {"hp": 0, "scope": "section"}
    if row["scope"] == "wall":
        return row["hp"] - int(zone.trigger_profile.get(WALL_KEY) or 0)
    first = panel(zone, section)[0]
    return row["hp"] - int((zone.trigger_profile.get(SECTION_KEY) or {}).get(f"{first.x},{first.y}") or 0)


# ------------------------------------------------------------------------------------------------ the actions
def _raises_a_wall(record: dict[str, Any]) -> bool:
    """Whether an ability raises a wall its user lays out (not one that rings its own area)."""
    from . import zones

    return str(record.get("name") or "").strip().lower() in (zones.terrain_rules().get("walls") or {}) or any(
        not wall.get("ring") for wall in walls_of(record))


def walls_of(rows: Any) -> list[dict[str, Any]]:
    """Every wall the zone effects in these rows raise."""
    if isinstance(rows, dict):
        return [*([rows["wall"]] if rows.get("type") == "zone" and rows.get("wall") else []), *walls_of(list(rows.values()))]
    return [wall for row in rows for wall in walls_of(row)] if isinstance(rows, list) else []


def wall_actions(info: dict[str, Any]) -> list[Any] | None:
    from .gate2_runtime_models import ActionDefinition, EconomyKind
    from .objects import attack_group, paid_attacks

    out = []
    # One "Attack a wall section" with its best weapon (the Attack action's attacks, Extra Attack included). The weapon
    # rides in "object_weapon", not "weapon", so nothing that reads weapon attacks (opportunity attacks, masteries) sees it.
    weapons = []
    for row in info.get("actions") or []:
        typed = (row.parameters or {}).get("typed") or {}
        economy = getattr(row.economy, "value", row.economy)
        attack = next((effect for effect in typed.get("effects") or [] if isinstance(effect, dict) and effect.get("type") == "attack"), None)
        if (economy == "ACTION" and row.target_kind == "HOSTILE_ENTITY" and typed.get("weapon") and attack is not None
                and not typed.get("variant_of") and not str(typed.get("source") or "").startswith("improvised") and "#" not in row.source_definition_id):
            weapons.append((int(row.parameters.get("expected_damage") or 0), row.source_definition_id, row, typed, attack))
    if weapons:
        value, source, row, typed, attack = max(weapons, key=lambda item: (item[0], item[1]))
        group = attack_group(typed, attack)
        name, reach = row.display_name.removesuffix(" attack"), int(row.range_ft or 5)
    else:
        from .factory_compiler import unarmed_strike_weapon

        strength = int(info["mods"].get("STR") or 0)
        value, source, name, reach, attack, group = max(1, 1 + strength), "unarmed", "an Unarmed Strike", 5, {"attack_kind": "unarmed"}, "unarmed"
        typed = {"weapon": unarmed_strike_weapon(strength), "numbers": {**info["numbers"], "attack_bonus": info["pb"] + strength}, "mundane": True}
    out.append(ActionDefinition(
        source_definition_id=f"action:typed.{info['short']}.wall_attack", display_name="Attack a wall section", owner_id=info["actor_id"],
        economy=EconomyKind.ACTION, resolution_kind="TYPED", target_kind="CELL", range_ft=reach,
        parameters={"typed": {"effects": [{"type": "wall_attack", "attack_kind": attack.get("attack_kind"), "count": int(attack.get("count") or 1),
                                           "evidence": f"Attack one 5-foot section of a solid wall with {name}. Use the AC and hit points listed for the wall."}],
                              # Typed range is projectile delivery; catalog range also stores melee reach.
                              "object_melee": typed.get("range_ft") is None, "object_weapon_group": group,
                              "object_weapon": dict(typed.get("weapon") or {}), "object_weapon_source": source, "mundane": typed.get("mundane"), "numbers": dict(typed.get("numbers") or {}),
                              "duration": {"kind": "instant"}, "source": "wall_attack"},
                    "expected_damage": value, "any_cell": True, "ai_empty_area_filter": False, "wall_attack": True, "basic": True}))
    out.extend(paid_attacks(info, out[-1], group))
    owned = info.get("owned_ids") or []
    if any(_raises_a_wall(info["mechanics"].get(record) or {}) for record in owned):
        for key, label, kind in (("wall_point", "Wall point", "CELL"), ("wall_clear", "Clear wall points", "SELF")):
            out.append(ActionDefinition(
                source_definition_id=f"action:typed.{info['short']}.{key}", display_name=label, owner_id=info["actor_id"],
                economy=EconomyKind.NONE, resolution_kind="TYPED", target_kind=kind, range_ft=120 if kind == "CELL" else None,
                parameters={"typed": {"effects": [{"type": key}], "numbers": info["numbers"], "duration": {"kind": "instant"}},
                            "expected_damage": 0, "player_only": True, **({"any_cell": True} if kind == "CELL" else {}), "wall_plan": key}))
    return out or None


def layout_description(row: dict[str, Any]) -> str | None:
    effects = ((row.get("parameters") or {}).get("typed") or {}).get("effects") or []
    kinds = {eff.get("type") for eff in effects}
    if "wall_point" in kinds:
        return "Free choice: select a square your next wall should pass through, in order (up to six points). The plan stays until you clear it; this does not raise the wall."
    if "wall_clear" in kinds:
        return "Free choice: clear the points you selected for your next wall. This does not remove a wall already on the map."
    return None


# Owned selector: it must answer before the generic status fallback (generated_status_text) whatever the import order.
def layout_status_description(engine: Any, holder: Any, row: dict[str, Any], data: dict[str, Any]) -> dict[str, str] | None:
    """The wall-point selector stores a plan, without raising or altering a wall."""
    from . import zones

    if row.get("condition_id") != zones.WALL_PLAN:
        return None
    return {"text": "These selected squares, in order, guide your next wall. Selecting points is free and does not raise a wall or change one already on the map. The plan stays until you clear it.",
            "source_ability": "Wall layout",
            "handling": "The table stores the selected points; activating the wall still uses its own action, range, cost and duration."}


def breach(engine: Any, actor: Any) -> tuple[int, int] | None:
    """The wall section the built-in AI may strike: when walls shut it off from every enemy it knows of, the one on its way to the nearest."""
    from .candidate_knowledge import roster
    from .targeting import line_of_effect

    observed = roster(engine)
    hostiles = [other for other in (engine.state.actors.values() if observed is None else observed) if other.active and opposed(other, actor)]
    if not hostiles or any(line_of_effect(engine, actor, target=other) for other in hostiles):
        return None
    nearest = min(hostiles, key=lambda other: (engine._distance_actor_to_actor(actor, other), other.entity_id))
    way = (position(point(cell)) for cell in engine.grid.ray_cells(actor.position, nearest.position)[1:])
    return next(((cell.x, cell.y) for cell in way if section_at(engine, cell) is not None), None)


def wall_candidates(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    parameters = getattr(action, "parameters", None) or {}
    if parameters.get("wall_attack"):
        aim = getattr(candidate, "destination", None)
        if aim is None or section_at(engine, aim) is None:
            return False
        computer = getattr(engine, "typed_control_modes", {}).get(actor.entity_id) == "LOCAL_AUTO"
        return None if not computer or breach(engine, actor) == (aim.x, aim.y) else False
    if parameters.get("wall_plan") == "wall_point":
        from . import zones

        aim = getattr(candidate, "destination", None)
        points = zones.wall_plan(actor)
        return None if aim is not None and len(points) < 6 and (aim.x, aim.y) not in points else False
    if parameters.get("wall_plan") == "wall_clear":
        from . import zones

        return None if zones.wall_plan(actor) else False
    spec = (parameters.get("typed") or {}).get("zone_spec") or {}
    wall = spec.get("wall") or {}
    if name := wall.get("release_prepared"):
        from .borrowed_abilities import prepared_actions
        return bool(prepared_actions(engine, actor, name))
    if wall.get("placement") == "doorway":
        return any(not obj.destroyed and obj.object_kind in ("door", "gate", "doorway") and obj.position == candidate.destination
                   for obj in engine.state.objects.values())
    if wall.get("placement") == "surface_or_anchors":
        from . import zones
        aim = candidate.destination
        if aim is None:
            return False
        cells = [cell.model_copy(update={"z": aim.z}) for cell in zones.wall_cells_for(
            engine, actor, aim, int(spec.get("size_ft") or 5), int(wall.get("thick_ft") or 5))]
        return True if _supported_layout(engine, cells) else False
    return None


def _supported_layout(engine: Any, cells: list[Any]) -> bool:
    def surface(cell):
        return (cell.z == 0 or engine.grid.roof_supported(cell)
                or engine.grid.terrain_at((cell.x, cell.y, cell.z - 1), "BLOCKED"))
    if all(surface(cell) for cell in cells):
        return True
    def anchor(cell):
        if surface(cell):
            return True
        return any(engine.grid.terrain_at((cell.x + dx, cell.y + dy, cell.z), "BLOCKED")
                   for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)))
    return bool(cells) and anchor(cells[0]) and anchor(cells[-1])


def anchored_wall(zone: Any, ctx: Any) -> Any | None:
    wall = (zone.trigger_profile or {}).get("wall") or {}
    if wall.get("placement") != "surface_or_anchors":
        return None
    cells = [cell.model_copy(update={"z": zone.center.z}) for cell in zone.affected_cells]
    if not _supported_layout(ctx.engine, cells):
        raise ValueError("This wall needs a surface or solid anchors at both ends")
    return zone.model_copy(update={"affected_cells": tuple(cells), "trigger_profile": {
        **zone.trigger_profile, "wall": {**wall, "base_altitude_ft": zone.center.z * 5}}})


def wall_point(ctx: Any, eff: dict[str, Any]) -> None:
    from . import zones

    aim = getattr(ctx.intent, "destination", None)
    if aim is None:
        return
    points = [list(point) for point in zones.wall_plan(ctx.actor)] + [[aim.x, aim.y]]
    zones.clear_wall_plan(ctx.engine, ctx.actor, ctx.source)
    ctx.engine._apply_condition(ctx.actor, zones.WALL_PLAN, ctx.source, ctx.actor.entity_id, expires_on="UNTIL_REMOVED",
                                data={"points": points, "label": "Its next wall runs through " + ", ".join(f"({x},{y})" for x, y in points)})


def wall_clear(ctx: Any, eff: dict[str, Any]) -> None:
    from . import zones

    zones.clear_wall_plan(ctx.engine, ctx.actor, ctx.source)


def wall_attack(ctx: Any, eff: dict[str, Any]) -> None:
    """Swing at (or aim a technique at) the raised wall in the chosen square, by the rules for objects."""
    from . import objects

    found = section_at(ctx.engine, ctx.intent.destination)
    if found is None:
        ctx.rider("No wall section there to attack.")
        return
    objects.at_wall(ctx, eff, WallSection(*found))


def _damage(engine: Any, zone: Any, section: Any, amount: int, source: str, kind: str) -> None:
    from . import zones
    from .borrowed_abilities import keeps_up
    from .state_events import record_zone_update

    blow = {}
    amount = withstands(engine, zone, section, amount, source, kind, blow)
    if hp := zone.trigger_profile.get("temporary_hp"):
        zone.trigger_profile["temporary_hp"] = max(0, hp - amount)
        amount = max(0, amount - hp)
    row = stats(zone)
    squares = (section,) if row["scope"] == "wall" else panel(zone, section)
    key = f"{squares[0].x},{squares[0].y}"
    if row["scope"] == "wall":
        taken = int(zone.trigger_profile.get(WALL_KEY) or 0) + amount
        zone.trigger_profile = {**zone.trigger_profile, WALL_KEY: taken}
    else:
        sections = dict(zone.trigger_profile.get(SECTION_KEY) or {})
        taken = sections[key] = int(sections.get(key) or 0) + amount
        zone.trigger_profile = {**zone.trigger_profile, SECTION_KEY: sections}
    left = row["hp"] - taken
    pool = (zone.trigger_profile.get("centre_object") or {}).get("pool")
    if pool and amount:
        owner = engine.state.actors[zone.owner_id]
        engine._spend_resource(owner, pool, min(amount, owner.resources[pool]), source)
    kept = "wall" if row["scope"] == "wall" else key
    if left <= 0 and zone.trigger_profile.get("layers_on_object"):
        from .object_layers import defer
        if delayed := defer(engine, zone.trigger_profile):
            zone.trigger_profile = {**delayed, WALL_KEY: row["hp"]}
            record_zone_update(engine, zone)
            return
    if left <= 0 and (field := (zone.trigger_profile.get('wall') or {}).get('object', {}).get('holds_in')):
        if any(section in area.affected_cells for area in zones.owned(engine, engine.state.actors[zone.owner_id], field)):
            row['layers'] = 1
    if left <= 0 and (zone.trigger_profile.get("held") or []).count(kept) < row["layers"]:
        left = row["reset_hp"]
        zone.trigger_profile = {**zone.trigger_profile, "held": [*(zone.trigger_profile.get("held") or []), kept],
                                **({WALL_KEY: row["hp"] - left} if row["scope"] == "wall" else {SECTION_KEY: {**sections, key: row["hp"] - left}})}
    record_zone_update(engine, zone)
    engine._append_event("GM_RIDER", source, actor_id=engine.state.current_actor_id,
                         payload={"rider": f"{zone.trigger_profile.get('name') or 'Wall'}: {amount} {kind.lower()} damage to the "
                                           f"{'thing' if zone.trigger_profile.get('centre_object') else 'wall' if row['scope'] == 'wall' else 'section'} at ({section.x},{section.y}); "
                                           f"{max(0, left)} of {row['hp']} hit points left."})
    if amount:
        engine._struck = (zone, amount)
        _tell(engine, zone, section, "structure_damaged", source)
        zones.fire_trigger(engine, zone, engine.state.actors[engine.state.current_actor_id], "struck")
        if zone.trigger_profile.get("maintains") and left > 0:
            keeps_up(engine, zone, amount)
        if not zone.active:
            return
    if left > 0:
        if "cross" in blow:
            _cross_section(blow["cross"], section)
        return
    if row["scope"] == "wall":
        zones.remove(engine, zone, "DESTROYED")
    elif row["posts"]:
        zone.trigger_profile = {**zone.trigger_profile, "fallen": [*(zone.trigger_profile.get("fallen") or []), key]}
        record_zone_update(engine, zone)
        if len(zone.trigger_profile["fallen"]) >= row["falls_at"]:
            zones.remove(engine, zone, "DESTROYED")
    else:
        open_panel(engine, zone, squares)
    _tell(engine, zone, section, "structure_destroyed", source, amount=row["hp"])  # all the Hit Points it had when it was new


def open_panel(engine, zone, squares):
    """Open a section whether broken by damage or dismissed by its maker."""
    from . import zones

    zone.affected_cells = tuple(cell for cell in zone.affected_cells if cell not in squares)
    engine._append_event("ZONE_CREATED", zone.source_definition_id, actor_id=zone.owner_id, payload={"zone": zone.model_dump(mode="json")})
    if not zone.affected_cells:
        zones.remove(engine, zone, "DESTROYED")
    zones.sync_walls(engine)


def _tell(engine: Any, zone: Any, section: Any, kind: str, blow: str | None = None, damage_type: str | None = None, **more: Any) -> None:
    """The answers to this wall being struck, about to break, or broken (at ``section``); ``blow`` is the action that struck it."""
    from .typed_reactions import dispatch_creature_reactions, on_event

    owner, breaker = engine.state.actors.get(zone.owner_id), engine.state.actors.get(engine.state.current_actor_id)
    if owner is None or breaker is None:
        return
    told = {"actor": breaker, "subject": owner, "source_id": zone.source_definition_id, "struck_with": blow, "damage_type": damage_type, **more}
    engine._broken_at = section
    on_event(engine, {"kind": kind, **told})
    dispatch_creature_reactions(engine, breaker, kind, source_id=zone.source_definition_id, event=told)


def _cross_section(ctx, section):
    from .granted_movement import CrossingConstraint, routes, resolve_path
    from .save_context import pick
    engine, actor, paths = ctx.engine, ctx.actor, {}
    through = CrossingConstraint(lambda cell: cell[:2] == (section.x, section.y))
    for ally in engine.state.actors.values():
        if ally is actor or ally.team_id != actor.team_id or engine._distance_actor_to_cell(ally, section) > 5:
            continue
        at = ally.position
        for end, (path, cost, mode) in routes(engine, ally, 10, crossing=through).items():
            if (end.x + at.x, end.y + at.y) == (2 * section.x, 2 * section.y):
                paths[ally.entity_id] = (path, mode)
    labels = {key: engine.state.actors[key].display_name for key in paths}
    if paths and (choice := pick(engine, actor, "cross", ctx.action.display_name, list(paths), subject=actor, labels=labels,
                                prompt="Which ally may cross the slab without provoking Opportunity Attacks?")):
        ally = engine.state.actors[choice[0]]
        path, mode = paths[choice[0]]
        if pick(engine, ally, "across", ctx.action.display_name, ["Cross"], subject=ally,
                prompt=f"Cross to {path[-1].x},{path[-1].y} without provoking Opportunity Attacks?"):
            resolve_path(engine, ally, path, ctx.source, feet=10, mode=mode, provokes=False)


def withstands(engine: Any, zone: Any, section: Any, amount: int, source: str, kind: str | None = None, blow=None) -> int:
    """What this wall takes of a blow: nothing while its owner's Barriers are unbreakable; and a blow that would break it is
    first answered (structure_would_break), by mending it (``repair``) or by turning the blow."""
    from .typed_executor import condition_rules

    owner = engine.state.actors.get(zone.owner_id)
    if owner is not None and any(rule.get("unbreakable_barriers") for rule in condition_rules(owner)):
        _tell(engine, zone, section, "structure_damaged")
        return 0
    if any(rule.get("protect_zone") == zone.zone_id and ("ALL" in rule["resists"] or kind in rule["resists"])
           for caster in engine.state.actors.values() for rule in condition_rules(caster)):
        amount //= 2
    if amount <= 0:
        return amount
    engine._breaking = blow = {} if blow is None else blow
    blow.update(zone=zone, section=section, amount=amount)
    try:
        _tell(engine, zone, section, "structure_threatened", damage_type=kind)
        if blow["amount"] >= hit_points_left(zone, section):
            _tell(engine, zone, section, "structure_would_break", damage_type=kind)
    finally:
        engine._breaking = None
    return int(blow["amount"])


def mend(engine: Any, zone: Any, amount: int, section: Any = None) -> int:
    """Give a wall back up to ``amount`` hit points (negative: spend shared HP), the worst section first (``section``: that one before the others)."""
    row, before = stats(zone), amount
    if row["scope"] == "wall":
        taken = int(zone.trigger_profile.get(WALL_KEY) or 0)
        zone.trigger_profile = {**zone.trigger_profile, WALL_KEY: max(0, taken - amount)}
        amount -= min(taken, amount)
    else:
        sections = dict(zone.trigger_profile.get(SECTION_KEY) or {})
        first = f"{section.x},{section.y}" if section is not None else ""
        for key in sorted(standing(zone), key=lambda key: (key != first, -sections[key], key)):
            back = min(amount, sections[key])
            sections[key] -= back
            amount -= back
        zone.trigger_profile = {**zone.trigger_profile, SECTION_KEY: sections}
    engine._append_event("ZONE_CREATED", zone.source_definition_id, actor_id=zone.owner_id, payload={"zone": zone.model_dump(mode="json")})
    return before - amount


def standing(zone: Any) -> dict[str, int]:
    """The damage each section that has not fallen carries."""
    cells = {f"{cell.x},{cell.y}" for cell in zone.affected_cells}
    return {key: taken for key, taken in (zone.trigger_profile.get(SECTION_KEY) or {}).items() if key in cells}


def _hurt(zone: Any) -> int:
    row = stats(zone)
    if row is None:
        return 0
    return int(zone.trigger_profile.get(WALL_KEY) or 0) if row["scope"] == "wall" else sum(standing(zone).values())


def reinforce(ctx: Any, eff: dict[str, Any]) -> None:
    """{"ac": n}: one of the user's areas that can be attacked, which they pick (``within_ft``: or one of an ally, that near), has
    that much more AC and ``threshold`` more Damage Threshold, and does what the rows ``inside`` say; 0 takes it from all of them."""
    from . import zones
    from .effect_kinds import republish
    from .gate2_engine import _area_label
    from .save_context import pick

    engine, me, reach = ctx.engine, ctx.actor, eff.get("within_ft")
    mine = {zone.zone_id: zone for zone in zones.typed_zones(engine) if stats(zone) and (
        zone.owner_id == me.entity_id if not reach else engine.state.actors[zone.owner_id].team_id == me.team_id
        and min(engine._distance_actor_to_cell(me, cell) for cell in zone.affected_cells) <= reach)}
    if eff["ac"] and len(mine) > 1:
        chosen = pick(engine, me, "choice:reinforce", ctx.action.display_name, list(mine), subject=me, preferred=list(mine)[:1],
                      labels={key: _area_label(zone, where=True) for key, zone in mine.items()}, trigger=f"{ctx.action.display_name}: which gains +{eff['ac']} AC?")
        mine = {key: mine[key] for key in chosen}
    for zone in mine.values():
        profile = zone.trigger_profile
        if int(profile.get("reinforced") or 0) != eff["ac"]:
            zone.trigger_profile = {**profile, "reinforced": eff["ac"], "reinforced_threshold": _formula(eff.get("threshold"), ctx.numbers) or 0,
                                    "inside": [*(row for row in profile.get("inside") or [] if not row.get("reinforced")),
                                               *({**row, "reinforced": True} for row in eff.get("inside") or [])]}
            republish(engine, zone, ctx.source)


def repairable(engine: Any, actor: Any, reach: int, of: str | None = None) -> dict:
    """The damaged structures offered by a repair, both before and after choosing the action."""
    from . import object_rules, zones

    found = {}
    for zone in zones.typed_zones(engine):
        owner = engine.state.actors.get(zone.owner_id)
        if _hurt(zone) and (owner is actor if of == "own" else owner is None or owner.team_id == actor.team_id) \
                and min(engine._distance_actor_to_cell(actor, cell) for cell in zone.affected_cells) <= reach:
            found[zone.zone_id] = (zone, _hurt(zone), zone.trigger_profile.get("name") or "Wall")
    if not of:
        for obj in engine.state.objects.values():
            if not obj.destroyed and obj.current_hp is not None and obj.maximum_hp and obj.current_hp < obj.maximum_hp \
                    and engine._distance_actor_to_cell(actor, obj.position) <= reach and not object_rules.has_tag(obj, "artifact"):
                found[obj.object_id] = (obj, obj.maximum_hp - obj.current_hp, (obj.component or {}).get("name") or obj.object_kind)
    return found


def connected_walls(ctx, row):
    """Offer one command to a touching group. Move every square or none; repair each with one roll."""
    from . import zones
    from .needle import cell_id
    from .save_context import pick
    from .typed_amounts import effect_flat
    from .typed_executor import _effect_dice, _roll

    engine, owner = ctx.engine, ctx.actor
    walls = zones.owned(engine, owner, '|'.join(row['areas']))
    if row.get('within_ft'):
        walls = [w for w in walls if any(engine._distance_actor_to_cell(owner, c) <= row['within_ft'] for c in w.affected_cells)]
    labels = {w.zone_id: f"{w.trigger_profile['name']} at {w.center.x},{w.center.y}" for w in walls}
    seed = pick(engine, owner, 'connected', ctx.action.display_name, list(labels), subject=owner, labels=labels,
                preferred=list(labels)[:1], optional=True) if labels else []
    if not seed:
        if row.get('dice'):
            repair(ctx, row)
        return
    group = [engine.state.zones[seed[0]]]
    for wall in group:
        group.extend(other for other in walls if other not in group and any(
            engine.grid.distance_ft(a, b) <= engine.grid.square_size_ft for a in wall.affected_cells for b in other.affected_cells))
    if row.get('dice'):
        amount = _roll(ctx, ctx.dice(_effect_dice(ctx, row), flat=effect_flat(row, ctx.numbers), formula=row.get('formula')), 'HEALING')
        for wall in group:
            if stats(wall)['scope'] == 'wall':
                mend(engine, wall, amount)
            else:
                zones.reshape(engine, wall, profile={SECTION_KEY: {k: max(0, n - amount) for k, n in standing(wall).items()}})
        return
    origin = group[0].center
    old = {c for wall in group for c in wall.affected_cells}
    ways = {}
    for dest in engine.grid.cells_in_radius(origin, row['distance_ft'] // engine.grid.square_size_ft):
        moved = {c: c.model_copy(update={'x': c.x + dest.x - origin.x, 'y': c.y + dest.y - origin.y}) for c in old}
        if dest != origin and all(zones.free_square(engine, c) or c in old and not zones.occupied(engine, c) for c in moved.values()):
            ways[cell_id(dest)] = moved
    if ways and (chosen := pick(engine, owner, 'shift_group', ctx.action.display_name, list(ways), subject=owner,
                                labels={k: f'Move together to {k}' for k in ways}, preferred=list(ways)[:1], optional=True)):
        moved = ways[chosen[0]]
        for wall in group:
            hurt = standing(wall)
            damage = {f'{moved[c].x},{moved[c].y}': hurt[key] for c in wall.affected_cells if (key := f'{c.x},{c.y}') in hurt}
            keys = {f'{c.x},{c.y}': f'{moved[c].x},{moved[c].y}' for c in wall.affected_cells}
            held = [keys.get(k, k) for k in wall.trigger_profile.get('held', ())]
            zones.reshape(engine, wall, cells=[moved[c] for c in wall.affected_cells], profile={SECTION_KEY: damage, 'held': held})
        zones.sync_walls(engine)


def rebuild_wall(ctx, row):
    """Raise the surviving panels in order, joined and within reach, keeping each panel's damage."""
    from . import zones
    from .needle import cell_id
    from .save_context import pick
    from .typed_executor import run_effects

    engine, owner = ctx.engine, ctx.actor
    zone = zones.owned(engine, owner, row['area'])[0]
    cells = engine.grid.cells_in_radius(owner.position, row['within_ft'] // engine.grid.square_size_ft)
    free = {c for c in cells if zones.free_square(engine, c) or c in zone.affected_cells}
    layout, damage = [], {}
    for start in zone.affected_cells:
        old = panel(zone, start)
        if old[0] != start:
            continue
        ways = {}
        for cell in sorted(free, key=lambda c: (c.y, c.x)):
            if layout and engine.grid.distance_ft(layout[-1], cell) != engine.grid.square_size_ft:
                continue
            for dx, dy in ((1, 0), (0, 1), (-1, 0), (0, -1)):
                run = [cell.model_copy(update={'x': cell.x + dx * i, 'y': cell.y + dy * i}) for i in range(len(old))]
                if free.issuperset(run):
                    ways[cell_id(cell) + ':' + cell_id(run[-1])] = run
        if not ways:
            return
        labels = {key: f'From {run[0].x},{run[0].y} to {run[-1].x},{run[-1].y}' for key, run in ways.items()}
        choice = pick(engine, owner, 'panel:' + str(len(layout)), row['area'], list(ways), subject=owner, labels=labels, preferred=list(ways)[:1])
        if not choice:
            return
        run = ways[choice[0]]
        if taken := zone.trigger_profile.get(SECTION_KEY, {}).get(f'{start.x},{start.y}'):
            damage[f'{run[0].x},{run[0].y}'] = taken
        layout.extend(run)
        free.difference_update(run)
    zones.reshape(engine, zone, cells=layout, profile={SECTION_KEY: damage})
    zones.sync_walls(engine)
    for foe in list(engine.state.actors.values()):
        if foe.active and opposed(foe, owner) and any(engine._distance_actor_to_cell(foe, c) <= row['beside_ft'] for c in layout):
            run_effects(ctx.on_hit_context(foe), row['effects'])


def _protect_barrier(ctx, zone, kinds):
    from .typed_executor import state
    state(ctx, {"type": "state", "applies_to": "self", "name": ctx.action.display_name,
                "duration": "until_start_of_your_next_turn",
                "rule": {"protect_zone": zone.zone_id, "resists": kinds}})


def touch_section(ctx, row):
    """Choose a nearby Barrier section for an inspection or a blow."""
    from . import zones
    from .save_context import pick
    from .typed_executor import _roll, run_effects
    engine, actor = ctx.engine, ctx.actor
    nearby = {f"{c.x},{c.y}": (z, c) for z in zones.typed_zones(engine) if stats(z)
              for c in sections_of(z) if engine._distance_actor_to_cell(actor, c) <= row["within_ft"] and hit_points_left(z, c) > 0}
    labels = {key: f"{z.trigger_profile['name']} at {key}" for key, (z, c) in nearby.items()}
    chosen = pick(engine, actor, "barrier", ctx.action.display_name, list(nearby), subject=actor, labels=labels, optional=False)
    if not chosen:
        return
    zone, cell = nearby[chosen[0]]
    if row.get("resists"):
        _protect_barrier(ctx, zone, row["resists"])
    elif row.get("dice"):
        amount = _roll(ctx, ctx.dice(row["dice"]), "DAMAGE")
        damage_section(engine, zone, cell, amount, ctx.source, row["damage_type"])
        if not section_at(engine, cell):
            run_effects(ctx, row["on_break"])
    else:
        ctx.rider(f"{labels[chosen[0]]} has {hit_points_left(zone, cell)}/{stats(zone)['hp']} HP.")
        run_effects(ctx, row["effects"])


def repair(ctx: Any, eff: dict[str, Any]) -> None:
    """Hit points for a structure: the one about to break when this answers that moment, else a damaged one in reach that the
    user picks (``of``: "barrier" only walls raised by powers, "own" only the user's, "struck" the one just damaged, by no more
    than that damage). ``whole``: effects if nothing is left of the blow. ``blow``: "none" turns the breaking
    blow, "half" halves it, and with ``higher_realm`` a higher Realm's blow is only halved unless a Cultivation Check beats it. ``hold_at``: the structure keeps that many hit points of it."""
    from . import zones
    from .gate2_runtime_models import RuntimeObjectState
    from .needle import ask, checkpoint_id
    from .typed_amounts import effect_flat
    from .typed_executor import _effect_dice, _roll, run_effects
    from .typed_reactions import outmatches

    engine = ctx.engine
    amount = 0 if eff.get("hold_at") or eff.get("blow") else _roll(
        ctx, ctx.dice(_effect_dice(ctx, eff), flat=effect_flat(eff, ctx.numbers), formula=eff.get("formula")), "HEALING")
    blow = getattr(engine, "_breaking", None)
    if blow is not None:
        if eff.get("reduce_blow"):
            if eff.get("cross_if_kept") and blow["zone"].owner_id == ctx.actor.entity_id and blow["zone"].trigger_profile["name"] == eff["cross_if_kept"]:
                blow["cross"] = ctx
            if eff.get("resists"):
                _protect_barrier(ctx, blow["zone"], eff["resists"])
            blow["amount"] = max(0, blow["amount"] - amount)
        elif blow.get("object"):
            blow["amount"] = blow["object"].current_hp - int(eff["hold_at"]) if eff.get("hold_at") else max(0, blow["amount"] - amount)
        elif eff.get("blow"):
            held = eff["blow"] == "none" and (not eff.get("higher_realm") or outmatches(ctx, engine.state.actors.get(engine.state.current_actor_id)))
            blow["amount"] = 0 if held else blow["amount"] // 2
            if held and eff.get("restore"):
                mend(engine, blow["zone"], stats(blow["zone"])["hp"], blow["section"])
        elif eff.get("hold_at"):
            blow["amount"] = max(0, hit_points_left(blow["zone"], blow["section"]) - int(eff["hold_at"]))
        else:
            back = mend(engine, blow["zone"], amount, blow["section"])
            blow["amount"] = max(0, blow["amount"] - (amount - back))  # what a nearly whole wall cannot hold meets the blow
            zones.note(engine, ctx.source, ctx.actor, f"{blow['zone'].trigger_profile.get('name') or 'The wall'} regains {back} hit points.")
        if eff.get("whole") and not blow["amount"]:
            run_effects(ctx, eff["whole"])
        return
    if not amount:
        return
    if name := eff.get("transfer"):
        gates = zones.owned(engine, ctx.actor, name)
        def choose(prompt, choices):
            labels = {z.zone_id: z.trigger_profile["name"] for z in choices}
            return ask(engine, ctx.intent, checkpoint_id(engine, "repair", ctx.source, prompt), ctx.actor,
                       "choice:needle.repair", list(labels), labels=labels, prompt=prompt)[0]
        damaged = [z for z in gates if z.trigger_profile.get(WALL_KEY)]
        if damaged and len(gates) > 1:
            target = engine.state.zones[choose("Mend which structure?", damaged)]
            donor = engine.state.zones[choose("Take HP from which structure?", [z for z in gates if z != target])]
            cap = min(amount, target.trigger_profile[WALL_KEY], hit_points_left(donor, donor.center))
            hp = int(ask(engine, ctx.intent, checkpoint_id(engine, "repair", ctx.source, "hp"), ctx.actor,
                "choice:needle.repair", [str(i) for i in range(cap, 0, -1)], prompt="How many HP?")[0])
            mend(engine, target, hp)
            _damage(engine, donor, donor.center, hp, ctx.source, "transfer")
        return
    if eff.get("of") == "struck":
        zone, dealt = engine._struck
        zones.note(engine, ctx.source, ctx.actor, f"{zone.trigger_profile.get('name') or 'The wall'} takes {mend(engine, zone, min(amount, dealt), engine._broken_at)} less damage.")
        if amount >= dealt:
            run_effects(ctx, eff.get("whole") or [])
        return
    found = repairable(engine, ctx.actor, int(eff.get("within_ft") or ctx.typed.get("range_ft") or 5), eff.get("of"))
    if not found:
        ctx.rider("Nothing damaged is within reach to mend.")
        return
    worst = sorted(found, key=lambda key: (-found[key][1], key))
    for key in ask(engine, ctx.intent, checkpoint_id(engine, "repair", ctx.source), ctx.actor, "choice:needle.repair", worst,
                   labels={key: f"{name} ({hurt} damage)" for key, (_, hurt, name) in found.items()}, prompt="What do you mend?",
                   name=ctx.action.display_name) if len(found) > 1 else worst:
        thing, hurt, name = found[key]
        if hasattr(thing, "zone_id"):
            mend(engine, thing, amount)
        else:
            engine._update_object(RuntimeObjectState.model_validate(thing.model_copy(update={
                "current_hp": min(thing.maximum_hp, thing.current_hp + amount)}).model_dump(mode="json")), ctx.source, ctx.actor.entity_id)
        zones.note(engine, ctx.source, ctx.actor, f"{name} regains {min(hurt, amount)} hit points.")


# ------------------------------------------------------------------------------------------------ the AI raises a wall
def tactical(engine: Any, actor: Any, action: Any, out: list[Any]) -> list[Any]:
    """The built-in AI is offered a wall on empty ground only where it screens: the wall crosses the straight line from
    an enemy more than 5 feet away to the caster, and it blocks movement, sight or gives cover. Worth 4 per enemy screened
    (plus 4 while the caster is at half its hit points or less); two enemies, or one while it is hurt, or it is not
    offered. The three best squares (then by square) keep their place; the rest stay a player's choice."""
    from . import zones

    typed = (action.parameters or {}).get("typed") or {}
    spec = typed.get("zone_spec") or {}
    rule = spec.get("wall") or {}
    if not (rule.get("blocks_movement") or rule.get("obscures") or rule.get("cover")):
        return out
    if any(zone.owner_id == actor.entity_id and zone.trigger_profile.get("wall") for zone in zones.typed_zones(engine)):
        return out  # one wall of its own at a time is enough for the AI
    from .candidate_knowledge import roster
    observed = roster(engine)
    hostiles = [other for other in (engine.state.actors.values() if observed is None else observed)
                if other.active and opposed(other, actor)]
    if not hostiles or any(engine._distance_actor_to_actor(actor, other) <= 5 for other in hostiles):
        return out
    hurt = actor.current_hp * 2 <= actor.maximum_hp
    size, thick = int(spec.get("size_ft") or 30), int(rule.get("thick_ft") or 5)
    scored = []
    for index, candidate in enumerate(out):
        if not (candidate.metadata or {}).get("empty_area") or candidate.destination is None:
            continue
        cells = {(cell.x, cell.y) for cell in zones.wall_cells(engine, actor.position, candidate.destination, size, thick)}
        if (actor.position.x, actor.position.y) in cells:
            continue
        screened = sum(1 for other in hostiles if cells & set(engine.grid.ray_cells(other.position, actor.position)[1:-1]))
        if screened >= 2 or (screened and hurt):
            scored.append((-(4 * screened + (4 if hurt else 0)), candidate.destination.x, candidate.destination.y, index))
    best = {index: -value for value, _x, _y, index in sorted(scored)[:3]}
    if not best:
        return out
    return [candidate.model_copy(update={"metadata": {"expected_damage": best[index], "hostiles_in_area": 0, "tactical_wall": True}})
            if index in best else candidate for index, candidate in enumerate(out)]


def _shelter(ctx, row, flight, source):
    from dataclasses import replace

    from .typed_executor import bears_mark, run_effects
    from .typed_reactions import outmatches

    sheltered = [one for one in flight.targets if one is not None and one.team_id == ctx.actor.team_id and bears_mark(one, ctx.actor.entity_id, row["bearing"])]
    if not outmatches(ctx, source):
        for one in sheltered:
            run_effects(replace(ctx, target=one, targets=[one]), row.get("on_fail") or [])
        return
    flight.targets = [one for one in flight.targets if one not in sheltered]
    ctx.engine._typed_countered = not flight.targets


def interpose(ctx, row):
    """A Barrier raised in the way of the attack or area technique that set off this Reaction.

    The act strikes the Barrier first: it is stopped while the Barrier stands and goes on once the Barrier breaks. The
    Barrier (``wall``, a zone's wall data) then stays on the map for the ability's duration, where there is a free square
    in the way. A wall without hit points of its own lets nothing through and leaves nothing behind. ``rebound``: what
    the stopped act's source then suffers. ``bearing``: no wall in the way, but shelter from the technique for everyone of
    its side with this mark, wherever they stand; ``on_fail``: what they get instead against a higher Realm that wins through."""
    from . import object_rules, typed_executor, zones
    from .gate2_runtime_models import DiceSpec, Position
    from .paid_relocation import preserve_pending

    engine = ctx.engine
    attack, flight = getattr(engine, "_typed_pending_attack", None), getattr(engine, "_typed_pending_technique", None)
    if row.get("bearing"):
        if flight is not None:  # else it answers the damage itself, which its other rows deal with
            _shelter(ctx, row, flight["context"], engine.state.actors[flight["actor"]])
        return
    source = engine.state.actors[(attack or {}).get("attacker") or flight["actor"]]
    behind = [engine.state.actors[attack["target"]]] if attack else [t for t in flight["context"].targets if t.team_id == ctx.actor.team_id]
    protected = min(behind, key=lambda one: engine._distance_actor_to_actor(ctx.actor, one))
    standing = {(one.position.x, one.position.y) for one in engine.state.actors.values() if one.active}
    way = [cell for cell in engine.grid.ray_cells(source.position, protected.position)[1:-1] if cell not in standing and cell not in engine.grid.blocked]
    if row.get("redirect") and not way:
        return
    wall = row["wall"]
    last = way[-1] if way else (protected.position.x, protected.position.y)
    cells = zones.wall_cells(engine, source.position, Position(x=last[0], y=last[1]), wall["length_ft"])
    stands, zone = True, None
    if wall.get("object"):
        spec = {"name": row.get("name", ctx.action.display_name), "wall": wall, "cells": cells, "size_ft": wall["length_ft"], "duration": ctx.typed.get("duration")}
        zone = zones.prospective_zone(ctx, spec, cells[0])
        numbers = stats(zone)
        if attack:
            roll = engine.roller.d20(modifier=attack["bonus"], actor_id=source.entity_id, reason=f"ATTACK:{attack['source_id']}:wall:1",
                                     mode=engine.direct_attack_mode(source))
            engine._record_roll(roll)
            natural = int(roll.natural_result or 0)
            hit = natural != 1 and (natural == 20 or roll.total >= numbers["ac"])
            engine._append_event("CHECK_ROLLED", attack["source_id"], actor_id=source.entity_id, target_ids=(),
                                 payload={"actor": roll.model_dump(mode="json"), "dc": numbers["ac"], "success": hit, "check": f"Attack on {ctx.action.display_name}"})
            amount, kind = 0, str(attack["damage_type"] or "UNTYPED").upper()
            if hit and isinstance(attack["damage"], DiceSpec):
                damage = engine.roller.roll(attack["damage"], actor_id=source.entity_id, reason=f"DAMAGE:{attack['source_id']}:wall:1", critical=natural == 20)
                engine._record_roll(damage)
                amount = damage.total
            elif hit and attack["damage"] is not None:
                amount = attack["damage"].modifier
        else:
            from .objects import technique_damage_row

            first = technique_damage_row(flight["context"].typed.get("effects"))
            amount, kind = typed_executor.damage_roll(flight["context"], first) if first else (0, "UNTYPED")
        section = WallSection(zone, cells[0])
        taken = object_rules.work_out([(int(amount), str(kind).upper())], section)
        if taken["total"] and (cut := row.get("reduction")):
            reduction = typed_executor._roll(ctx, ctx.dice(cut, formula=cut["formula"]), "REDUCTION")
            taken["total"] = max(0, taken["total"] - reduction)
        stands = row.get("redirect") or taken["total"] < numbers["hp"]
        if way:
            engine.state.zones[zone.zone_id] = zone
            engine._append_event("ZONE_CREATED", ctx.source, actor_id=ctx.actor.entity_id, payload={"zone": zone.model_dump(mode="json")})
            if taken["total"]:
                section.damaged(engine, taken, ctx.source)
            zones.sync_walls(engine)
    engine._append_event("PASSIVE_TRIGGERED", ctx.source, actor_id=ctx.actor.entity_id, target_ids=(source.entity_id,), payload={
        "log": f"{ctx.action.display_name}: the {'attack' if attack else 'technique'} is {'stopped' if stands else 'not stopped: the Barrier breaks'}."})
    if not stands:
        return
    if attack:
        preserve_pending(engine, "_typed_negated")
        engine._typed_negated = {*getattr(engine, "_typed_negated", set()), (source.entity_id, protected.entity_id)}
    else:
        held = {(cell.x, cell.y) for cell in cells}
        flight["context"].targets = [one for one in flight["context"].targets
                                     if one is not protected and held.isdisjoint(engine.grid.ray_cells(source.position, one.position))]
        if not flight["context"].targets:
            preserve_pending(engine, "_typed_countered")
            engine._typed_countered = True
    typed_executor.run_effects(ctx, row.get("rebound") or [])


def damage_section(engine, zone, section, amount, source, kind):
    """One instance of damage to a wall section by its own defenses; only a destroyed section opens."""
    from . import objects

    objects.deal(engine, None, WallSection(zone, section), [(amount, kind)], source)
