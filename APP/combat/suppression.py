"""Areas that suppress what is inside them: a zone effect's ``suppresses`` row.

    {"kinds": ["any"], "select": "hostile", "check": {"name": "Cultivation Check"}}

``kinds``, ``conditions`` and ``select`` are end_effect's own words (effect_endings.found): which effects on the creatures
inside go quiet. Areas of those kinds go quiet on the squares both share, and with kind "any" so do summoned creatures
and the properties of magic items. Everything comes back when it leaves the area or the area ends.
``check``: the owner rolls it when something new is inside, against that effect's own DC; a technique started inside, or
aimed at a creature inside, needs its user's Cultivation Check against the area's DC. Without a check everything ordinary
stops, and only a Secret technique or a higher Realm answers, with an opposed Cultivation Check. Its "lower_cl": true: what
has a lower Cultivation Level goes quiet without a roll. ``areas_only``: areas go quiet, creatures and new techniques do not.
The zone's ``inside`` row with id "suppressed" marks who is inside; each suppression is bound to that mark.
"""
from __future__ import annotations

from typing import Any

from . import area_safety, effect_endings, gate2_engine, zones
from .effect_endings import CONDITION_PREFIX
from .history_feed import note
from .observer_information import catalog_action, is_secret_inheritance
from .realm_bands import higher

KEY = "suppresses"
# Nothing magical is left of the first two; the rest is the table's own bookkeeping.
_UNTOUCHED = tuple(CONDITION_PREFIX + name for name in ("prone", "grappled", "concentration_", "benefit_suppressed", "summon_appearance"))


def _areas(engine: Any) -> list[Any]:
    return [zone for zone in zones.typed_zones(engine) if zone.trigger_profile.get(KEY)]


def _typed(action: Any) -> dict[str, Any]:
    return (getattr(action, "parameters", None) or {}).get("typed") or {}


def _covers(row: dict[str, Any], typed: dict[str, Any]) -> bool:
    """Whether a technique is one the area stops: any Aspect technique, or one of the named Aspects or conditions."""
    from .typed_executor import walk_effects

    aspect = str(typed.get("aspect") or "")
    if not aspect:
        return False
    return "any" in row["kinds"] or aspect.rsplit(".", 1)[-1] in row["kinds"] or \
        any(eff.get("condition") in (row.get("conditions") or ()) for eff in walk_effects(typed.get("effects")))


def _superior(zone: Any, action: Any, cl: int) -> bool:
    return is_secret_inheritance(action) or higher(cl, int(zone.trigger_profile["numbers"].get("cl") or 1))


def _roll(engine: Any, creature: Any, numbers: dict[str, Any], dc: int, name: str) -> int:
    from .on_hit_data import roll_aspect
    from .typed_executor import Context

    action = engine.action_catalog.get(name)
    ctx = Context(engine, creature, action, None, {**_typed(action), "numbers": numbers}, [])
    return roll_aspect(ctx, "Cultivation Check", dc).total


# ------------------------------------------------------------------------------------------------ what is already there
def _inside_mark(zone: Any, creature: Any) -> Any:
    return next((c for c in creature.conditions.values()
                 if c.condition_id == zones.ZONE_EFFECT and (c.data or {}).get("key") == f"{zone.zone_id}|suppressed"), None)


class _Judge:
    """One area's rolls: one Cultivation Check for everything new inside it, or one opposed check for each superior source."""

    def __init__(self, engine: Any, zone: Any) -> None:
        self.engine, self.zone, self.row = engine, zone, zone.trigger_profile[KEY]
        self.owner = engine.state.actors[zone.owner_id]
        self.withstood, self.total = list(self.row.get("withstood") or ()), None

    def stops(self, key: str, dc: int, superior: bool, maker: Any, cl: int | None = None) -> bool:
        if key in self.withstood:
            return False
        numbers, source = self.zone.trigger_profile["numbers"], self.zone.source_definition_id
        if (self.row.get("check") or {}).get("lower_cl") and cl is not None and cl < int(numbers.get("cl") or 1):
            stopped = True
        elif self.row.get("check"):
            if self.total is None:
                self.total = _roll(self.engine, self.owner, numbers, dc, source)
            stopped = self.total >= dc
        elif superior and maker is not None:
            theirs = _roll(self.engine, maker, _numbers(self.engine, maker), dc, source)
            stopped = _roll(self.engine, self.owner, numbers, theirs, source) >= theirs
        else:
            stopped = True
        if not stopped:
            self.withstood.append(key)
        return stopped


def _numbers(engine: Any, creature: Any) -> dict[str, Any]:
    from .source_expressions import numbers_of

    return numbers_of(engine, creature)


def standing(engine: Any) -> None:
    """Quiet what has come inside each suppressing area, and give areas back the squares it no longer covers."""
    areas = _areas(engine)
    _release(engine, {zone.zone_id for zone in areas})
    for zone in areas:
        judge = _Judge(engine, zone)
        for creature in () if judge.row.get("areas_only") else engine.state.actors.values():
            mark = _inside_mark(zone, creature)
            if mark is not None:
                _creature(judge, creature, mark)
        _overlaps(judge)
        if judge.withstood != list(judge.row.get("withstood") or ()):
            zone.trigger_profile = {**zone.trigger_profile, KEY: {**judge.row, "withstood": judge.withstood}}
            area_safety._save(engine, zone)


def _creature(judge: _Judge, creature: Any, mark: Any) -> None:
    engine, zone, row = judge.engine, judge.zone, judge.row
    bound = [{"actor": creature.entity_id, "instance": mark.instance_id}]
    for kind, key, item in effect_endings.found(engine, creature, row):
        action = catalog_action(engine, item.source_definition_id)
        if item.source_definition_id == zone.source_definition_id or action is None or \
                getattr(item, "condition_id", "").startswith(_UNTOUCHED):
            continue
        numbers, maker = _typed(action).get("numbers") or {}, engine.state.actors.get(str(item.source_actor_id or ""))
        if judge.stops(f"{item.source_actor_id}|{item.source_definition_id}", int(numbers.get("save_dc") or 10),
                       _superior(zone, action, int(numbers.get("cl") or 1)), maker):
            label = effect_endings.describe(engine, kind, item)
            gate2_engine.suppress(engine, judge.owner, creature, f"{kind}:{key}", "binding", zone.source_definition_id, label=label, bindings=bound)
    if "any" not in row["kinds"]:
        return
    rule = dict(mark.data.get("rule") or {})
    summoner = engine.state.actors.get(str((creature.summon or {}).get("owner") or ""))
    if summoner is not None and not rule.get("no_actions") and (row["select"] == "any" or summoner.team_id != judge.owner.team_id) and \
            judge.stops(f"summon|{creature.entity_id}", area_safety._summoning_dc(engine, creature),
                        _superior(zone, None, int(_numbers(engine, summoner).get("cl") or 1)), summoner):
        rule.update(no_actions=True, no_reactions=True, speed_zero=True)
        note(engine, zone.source_definition_id, judge.owner, f"{creature.display_name} is suppressed.", (creature,))
    if row["select"] == "any" or creature.team_id != judge.owner.team_id:
        dc = effect_endings.cultivation_dc(engine, creature)
        quiet = [key for key in _magic_items(engine, creature) if judge.stops(f"item|{creature.entity_id}|{key}", dc, False, creature)]
        if quiet:
            rule["items_suppressed"] = quiet
    if rule != (mark.data.get("rule") or {}):
        engine._update_condition_data(creature, mark, {**mark.data, "rule": rule}, zone.source_definition_id)


def _magic_items(engine: Any, creature: Any) -> list[str]:
    from .carry import carrying_of

    return [item["key"] for item in (carrying_of(engine, creature.entity_id) or {}).get("items", []) if item.get("cultivated_properties")]


def _token(zone_id: str) -> str:
    return "zone:" + zone_id


def _release(engine: Any, standing_ids: set[str]) -> None:
    for zone in list(engine.state.zones.values()):
        for record in area_safety.records(zone) if zone.active else ():
            by = str(record.get("until") or "")
            if by.startswith("zone:") and (by[5:] not in standing_ids or _shared(engine.state.zones[by[5:]], zone, record) != record["cells"]):
                area_safety._restore(engine, zone, record)


def _shared(area: Any, zone: Any, record: dict[str, Any]) -> list[list[int]]:
    here = {(c.x, c.y) for c in area.affected_cells}
    return [cell for cell in record["order"] if tuple(cell) in here]


def _overlaps(judge: _Judge) -> None:
    engine, area, row = judge.engine, judge.zone, judge.row
    here = {(c.x, c.y) for c in area.affected_cells}
    for zone in zones.typed_zones(engine):
        maker = engine.state.actors.get(zone.owner_id)
        action = engine.action_catalog.get(zone.source_definition_id)
        cells = [c for c in zone.affected_cells if (c.x, c.y) in here]
        if zone.zone_id == area.zone_id or maker is None or not cells or not area_safety._stored(engine, zone) \
                or not _covers(row, _typed(action)) or (row["select"] != "any" and maker.team_id == judge.owner.team_id):
            continue
        cl = int((zone.trigger_profile.get("numbers") or {}).get("cl") or 1)
        if judge.stops(f"zone|{zone.zone_id}", area_safety.save_dc(engine, zone), _superior(area, action, cl), maker, cl):
            area_safety.suppress(engine, judge.owner, zone, _token(area.zone_id), area.source_definition_id, cells)
            note(engine, area.source_definition_id, judge.owner, f"{area_safety._label(engine, zone)} does nothing inside {area_safety._label(engine, area)}.")


# ------------------------------------------------------------------------------------------------ starting something new
def barred(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    """Without a check an ordinary technique cannot be used inside, nor at a creature inside."""
    typed = _typed(action)
    if not typed.get("aspect"):
        return None
    reached = [actor, *(engine.state.actors.get(target_id) for target_id in candidate.target_ids)]
    for zone in _areas(engine):
        if not (zone.trigger_profile[KEY].get("check") or zone.trigger_profile[KEY].get("areas_only")) and _covers(zone.trigger_profile[KEY], typed) \
                and not _superior(zone, action, int((typed.get("numbers") or {}).get("cl") or 1)) \
                and any(who is not None and zones.actor_inside_zone(engine, who, zone) for who in reached):
            return False
    return None


def reaction_barred(engine: Any, reactor: Any, row: dict[str, Any]) -> bool:
    """The same for a Reaction that is an ordinary technique."""
    from .observer_information import protected_power, stored_power

    source = str(row.get("feature_id") or "")
    return source.startswith("tianxia.talent.") and any(
        "any" in zone.trigger_profile[KEY]["kinds"] and not zone.trigger_profile[KEY].get("check") and zones.actor_inside_zone(engine, reactor, zone)
        for zone in _areas(engine)) and not protected_power(*(stored_power(engine, source) or ({}, "")))


def technique_starts(engine: Any, caster: Any, targets: list[Any], typed: dict[str, Any]) -> None:
    """A technique started inside such an area, or reaching into it: it must win through, or it is lost in there."""
    action = engine.action_catalog.get(getattr(engine, "_active_action_source_id", None))
    for zone in _areas(engine):
        row, owner = zone.trigger_profile[KEY], engine.state.actors[zone.owner_id]
        if row.get("areas_only") or not _covers(row, typed) or (row.get("check") and caster is owner) or zone.source_definition_id == getattr(engine, "_active_action_source_id", None):
            continue
        reached = [t for t in targets if t is not None and zones.actor_inside_zone(engine, t, zone)]
        inside = zones.actor_inside_zone(engine, caster, zone)
        if not inside and not reached:
            continue
        numbers, theirs = zone.trigger_profile["numbers"], typed.get("numbers") or {}
        if row.get("check"):
            dc = int(numbers.get("save_dc") or 10)
            through = _roll(engine, caster, theirs, dc, zone.source_definition_id) >= dc
        elif _superior(zone, action, int(theirs.get("cl") or 1)):
            dc = _roll(engine, owner, numbers, 10, zone.source_definition_id)
            through = _roll(engine, caster, theirs, dc, zone.source_definition_id) > dc
        else:
            through = False
        if through:
            continue
        note(engine, zone.source_definition_id, owner, f"{caster.display_name}'s technique fails in {area_safety._label(engine, zone)}.", (caster,))
        if inside or len(reached) == len(targets):
            engine._typed_countered = True
        else:
            targets[:] = [t for t in targets if t not in reached]
