"""The printed ability lights, read from combat/rules/light_sources.json.

One table, so a printed light is named once and never guessed from prose. Two consumers read it:

    combat/factory_compiler.py::_zone_visual   the zone an ability leaves carries the row's printed radii; the
                                               radius the compiler used to read out of the rules text is kept only
                                               for a mechanic this table does not name
    combat/ext/printed_light.py                a lasting condition or modifier the ability places makes its holder
                                               shed the row's light for exactly as long as that state lasts

A row is:

    {"mechanic": <typed-mechanics id>, "name": <printed name>, "bright_ft": N, "dim_ft": M,
     "follows": "self" | "zone" | "target" | "targets" | "summon", "magical": bool,
     "state": <optional>}

``state`` is present only when the light rides a lasting state on a creature: the condition id it is filed as (a
prefix match, e.g. "condition:typed.exposed") or "modifier" for a rider that lands as a modifier. The creature
holding that state sheds the light; nothing else does. A row with no ``state`` is carried by its own producer -- a
zone's visual.light (Living Wax Form's Wick Body candlelight), a summon's light (Ghost Lantern), or a condition the
ability's producer writes itself (Cinder Touch's Revealing Ember; the ``light`` typed effect and the mark-spent /
reaction producers in combat/ext/printed_light.py) -- so this table must not add a second emitter.

Nothing here is saved, and nothing here changes a fight by itself: it is data the model and the compiler read.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

#: The curated table (spec §8.2). Not generated: it is reviewed data, like combat/rules/senses.json.
PATH = Path(__file__).with_name("rules") / "light_sources.json"


@lru_cache(maxsize=None)
def _table(path: Path) -> dict[str, dict[str, Any]]:
    """mechanic id -> its row."""
    return {str(row["mechanic"]): row for row in json.loads(path.read_text(encoding="utf-8"))["sources"]}


def rows() -> tuple[dict[str, Any], ...]:
    """Every printed light row, in the file's order."""
    return tuple(_table(PATH).values())


def row(mechanic: Any) -> dict[str, Any] | None:
    """One mechanic's printed light, or None when this table does not name it. A row may print its own instead:
    {"bright_ft": 20, "dim_ft": 40, "magical": true} (``dim_ft`` counts from the creature, like the table's)."""
    if isinstance(mechanic, dict):
        return mechanic
    return _table(PATH).get(str(mechanic or ""))


def light(mechanic: str) -> dict[str, Any] | None:
    """The light a zone made by ``mechanic`` carries: {"bright_ft", "dim_ft", "magical"}, or None."""
    found = row(mechanic)
    if found is None:
        return None
    return {"bright_ft": int(found["bright_ft"]), "dim_ft": int(found["dim_ft"]),
            "magical": bool(found.get("magical"))}


def state_rows() -> tuple[dict[str, Any], ...]:
    """The rows whose light rides a lasting condition or modifier on a creature (the ones no zone or summon carries)."""
    return tuple(found for found in _table(PATH).values() if found.get("state"))

# --- Folded from combat.ext.printed_light (ENGINEIN2D).
# Printed ability lights that ride a lasting state on a creature. A row with a
# state names the condition id (a prefix) or "modifier" that the ability files on
# the creature it affects: while that state is on an active creature, it sheds
# the row's printed radii for exactly as long as the state lasts -- the state IS
# the clock. The light effect covers a trigger that is not a lasting condition.

#: The compiled passive row that records ownership of talents with no action or passive state of their own.
BLOCK = "printed_light"


def _held(actor: Any) -> list[tuple[str, str]]:
    """Every lasting typed state on the creature as (kind, source id): its conditions and its modifiers."""
    held: list[tuple[str, str]] = [(str(condition.condition_id), str(condition.source_definition_id))
                                   for condition in actor.conditions.values()]
    held.extend(("modifier", str(modifier.source_definition_id)) for modifier in actor.modifiers.values())
    return held


def _names(source: str, mechanic: str) -> bool:
    """Whether source names mechanic as a whole token (never as the prefix of a longer id)."""
    start = 0
    while True:
        found = source.find(mechanic, start)
        if found < 0:
            return False
        end = found + len(mechanic)
        before = source[found - 1] if found else ""
        after = source[end] if end < len(source) else ""
        if not (before.isalnum() or before == "_") and not (after.isalnum() or after == "_"):
            return True
        start = found + 1


def _carries(state: str, mechanic: str, held: Iterable[tuple[str, str]]) -> bool:
    """Whether one of the creature's states is the one this row names, filed by this mechanic."""
    if state == "modifier":
        return any(kind == "modifier" and _names(source, mechanic) for kind, source in held)
    return any(kind.startswith(state) and _names(source, mechanic) for kind, source in held)


def owns(engine: Any, actor: Any, feature: str) -> bool:
    """Whether this fighter compiled a passive row of the named printed-light talent."""
    return any(row.get("block") == BLOCK and row.get("feature_id") == feature
               for row in (getattr(engine, "typed_passive_rows", {}) or {}).get(actor.entity_id, ()))


def shed(engine: Any, subject: Any, mechanic: str, source: str, actor_id: str, expires_on: str | None) -> None:
    """File the curated printed light of mechanic on subject for expires_on.

    Public helper for the light effect and the producers below. The radii and the
    name always come from combat/rules/light_sources.json. A second light from the
    same source replaces the first instead of stacking; the stored condition is
    the engine's own condition:typed.light (saved, expiring, shown on the sheet).
    """
    from .lighting import LIGHT

    named = row(mechanic)
    lit = light(mechanic)
    if not named or not lit or subject is None or not subject.active:
        return
    for instance_id, held in list(subject.conditions.items()):
        if held.condition_id == LIGHT and held.source_actor_id == actor_id and held.source_definition_id == source:
            engine._remove_condition_instance(subject, instance_id, source, expected=held)
    engine._apply_condition(subject, LIGHT, source, actor_id, expires_on=expires_on,
                            data={"name": named.get("name") or "Light", "source_id": source if isinstance(mechanic, dict) else mechanic, "magical": lit["magical"],
                                  "bright_ft": lit["bright_ft"], "dim_ft": lit["dim_ft"]})


def light_effect(ctx: Any, row: dict[str, Any]) -> None:
    """A typed row that makes its subjects shed the printed light it names.

    light is the mechanic id of the curated row (or omitted, meaning this action's own source). The effect's own
    duration (or the ability's) is the clock, through the engine's ordinary expiry reader.
    """
    from .typed_executor import default_subjects, effect_expiry

    mechanic = row.get("light") or ctx.source
    for subject in default_subjects(ctx, row, harmful=False):
        shed(ctx.engine, subject, mechanic, ctx.source, ctx.actor.entity_id,
             effect_expiry(ctx, row, subject, condition=True))


def put_out_lights(ctx: Any, row: dict[str, Any]) -> None:
    """Put out the lights in the ability's area, or within ``within_ft`` of its user: lamps on the map, carried lights and glowing areas.

    Only nonmagical ones; ``magical`` puts out the magical ones too, and ``check`` names the check that ends one of them, against
    the Save DC of whoever made it. An area ends with its light."""
    from . import area_safety, match_ambient, zones
    from .action_geometry import point
    from .gate2_runtime_models import Position
    from .lighting import LIGHT, _override, _tabletop
    from .on_hit_data import roll_aspect
    from .source_expressions import numbers_of
    from .typed_executor import area_cells

    engine, start = ctx.engine, point(ctx.engine, ctx.actor)
    if row.get("within_ft"):
        lit_here = lambda x, y: engine.grid.distance_ft(start, Position(x=x, y=y)) <= int(row["within_ft"])  # noqa: E731
    else:
        aim = getattr(ctx.intent, "destination", None) or start
        here = {(cell.x, cell.y) for cell in area_cells(engine, start, aim, ctx.typed["area"])}
        lit_here = lambda x, y: (x, y) in here  # noqa: E731
    magical = []
    for actor in list(engine.state.actors.values()):
        for condition in [held for held in actor.conditions.values() if held.condition_id == LIGHT and lit_here(actor.position.x, actor.position.y)]:
            end = lambda actor=actor, condition=condition: engine._remove_condition_instance(actor, condition.instance_id, ctx.source)  # noqa: E731
            if (condition.data or {}).get("magical") is True:
                magical.append((condition.source_actor_id, end))
            else:
                end()
    for zone in list(zones.typed_zones(engine)):
        light = (zone.trigger_profile.get("visual") or {}).get("light")
        if zone.zone_id in engine.state.zones and isinstance(light, dict) and any(lit_here(cell.x, cell.y) for cell in zone.affected_cells):
            end = lambda zone=zone: area_safety.end_area(engine, zone)  # noqa: E731
            if light.get("magical") is True:
                magical.append((zone.owner_id, end))
            else:
                end()
    for maker, end in magical:
        if row.get("magical"):
            end()
        elif row.get("check"):
            dc = int(numbers_of(engine, engine.state.actors[maker]).get("save_dc") or 10)
            if roll_aspect(ctx, row["check"], dc).total >= dc:
                end()
            break
    out = [str(lamp.get("id") or f"light:{index}") for index, lamp in enumerate(_tabletop(engine).get("lights") or ())
           if lamp.get("lit") is not False and (row.get("magical") or lamp.get("magical") is not True)
           and any(lit_here(int(x), int(y)) for x, y in ([(lamp["x"], lamp["y"])] if lamp.get("x") is not None else lamp.get("cells") or ()))]
    out = [name for name in out if name not in (_override(engine).get("put_out") or ())]
    if out:
        engine.state.ambient_override = match_ambient.merge_ambient(dict(engine.state.ambient_override), {"put_out": out})
        engine._append_event(match_ambient.AMBIENT_EVENT, ctx.source, actor_id=ctx.actor.entity_id, payload={"ambient": {"put_out": out}})


def state_light_actions(info: dict[str, Any]) -> list[Any] | None:
    """Offer each owned, resource-gated light's free switch to all seats."""
    from .gate2_runtime_models import ActionDefinition, EconomyKind

    out = []
    for entry in rows():
        if not entry.get("toggle_resource") or entry["mechanic"] not in info["owned_ids"]:
            continue
        for enabled, verb in ((True, "Emit"), (False, "Suppress")):
            out.append(ActionDefinition(
                source_definition_id=f"action:typed.{info['short']}.light.{entry['mechanic']}.{int(enabled)}",
                display_name=f"{entry['name']}: {verb} light", owner_id=info["actor_id"],
                economy=EconomyKind.NONE, resolution_kind="TYPED", target_kind="SELF",
                parameters={"light_toggle": entry["mechanic"], "light_enabled": enabled,
                            "description": f"{verb} {entry['name']}'s light (no action; once on your turn while you have its required resource).",
                            "typed": {"effects": [{"type": "printed_light_toggle", "mechanic": entry["mechanic"], "enabled": enabled}],
                                      "numbers": info["numbers"], "duration": {"kind": "instant"}, "riders": []},
                            "expected_damage": 0}))
    return out or None


def _light_enabled(actor: Any, mechanic: str) -> bool:
    return any(c.condition_id == "condition:typed.printed_light_toggle"
               and (c.data or {}).get("mechanic") == mechanic for c in actor.conditions.values())


def state_light_allowed(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    params = getattr(action, "parameters", None) or {}
    mechanic = params.get("light_toggle")
    if not mechanic:
        return None
    entry = row(mechanic) or {}
    stamp = f"{engine.state.round_number}:{actor.entity_id}"
    if (engine.state.current_actor_id != actor.entity_id
            or int(actor.resources.get(entry.get("toggle_resource"), 0) or 0) < 1
            or actor.turn_flags.get("_round_light_toggle:" + mechanic) == stamp
            or _light_enabled(actor, mechanic) == bool(params.get("light_enabled"))):
        return False
    return None


def state_light_toggle(ctx: Any, row: dict[str, Any]) -> None:
    mechanic = str(row["mechanic"])
    for iid, held in list(ctx.actor.conditions.items()):
        if held.condition_id == "condition:typed.printed_light_toggle" and (held.data or {}).get("mechanic") == mechanic:
            ctx.engine._remove_condition_instance(ctx.actor, iid, ctx.source, expected=held)
    if row.get("enabled"):
        ctx.engine._apply_condition(ctx.actor, "condition:typed.printed_light_toggle", mechanic, ctx.actor.entity_id,
                                    expires_on="UNTIL_REMOVED", data={"mechanic": mechanic, "label": "Light emitting"})
    ctx.actor.turn_flags["_round_light_toggle:" + mechanic] = f"{ctx.engine.state.round_number}:{ctx.actor.entity_id}"


def printed_light_sources(engine: Any) -> Any:
    """The light of every printed ability whose lasting state the creature currently holds."""
    from .lighting import LightSource

    state_entries = state_rows()
    toggles = [entry for entry in rows() if entry.get('toggle_resource')]
    if not state_entries and not toggles:
        return None
    out: list[LightSource] = []
    for actor in list(engine.state.actors.values()):
        if not actor.active:
            continue
        held = _held(actor)
        if not held:
            continue
        cells = frozenset(engine._actor_cells(actor))
        if not cells:
            continue
        for entry in state_entries:
            if not _carries(str(entry["state"]), str(entry["mechanic"]), held):
                continue
            out.append(LightSource(f"printed:{entry['mechanic']}:{actor.entity_id}", str(entry["name"]), cells,
                                   int(entry["bright_ft"]), int(entry["dim_ft"]), None, bool(entry.get("magical")),
                                   following=actor.entity_id))
        for entry in toggles:
            if (int(actor.resources.get(entry["toggle_resource"], 0) or 0) < 1
                    or not _light_enabled(actor, entry["mechanic"])):
                continue
            out.append(LightSource(f"printed:{entry['mechanic']}:{actor.entity_id}", str(entry["name"]), cells,
                                   int(entry["bright_ft"]), int(entry["dim_ft"]), None, bool(entry.get("magical")),
                                   following=actor.entity_id))
    return out or None
