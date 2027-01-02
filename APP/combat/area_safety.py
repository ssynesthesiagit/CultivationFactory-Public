"""Pure per-effect risk shared by placement labels, scoring and AI retaliation restraint.

Use executor geometry/scopes and compiler dice averages without rolling. New
fight previews run on the caster's knowledge projection; actual resolution
keeps its real recipients. Mutually
exclusive save/attack outcomes use their larger risk. Explicit self harm is an
activation cost, separate from collateral harm caused by the chosen placement.
"""
from dataclasses import replace
from .relation_models import opposed
from .effect_harm import rows, classify_effect
from .read_queries import pure, projected_pass, invariant_query, shared_query
from .action_geometry import point as origin
from .space import point
from . import zones
from .creature_types import matches
from .area_recipients import harmful_effect_scope
from .factory_compiler import _expected_damage
from .realm_bands import higher
from .relations import ALLY, ENEMY, NEUTRAL, relation
from .spatial_areas import zone_contains
from .speech import can_hear_from
from .source_expressions import can_dispel, numbers_of
from .typed_executor import Context, _area_targets, effect_subjects, save_subjects
from .area_knowledge import preview_engine


def harmful_effect(ctx, row, *, saving_throw=False):
    """Pure leaf classification shared by area placement and controller risk.

Unknown save outcomes conservatively retain the historical warning; known
beneficial rows are excluded. Classification never widens the executor's
recipient set.
"""
    return builtin_harmful_effect(row, saving_throw=saving_throw, source_id=getattr(ctx, 'source', None))


def builtin_harmful_effect(row, *, saving_throw=False, source_id=None):
    """Compatibility facade for the shared pure harm contract (leaf risk)."""
    return classify_effect(row, saving_throw=saving_throw, recursive=False, source_id=source_id) is True


def _risk(ctx, effects, *, self_only=False, saving_throw=False):
    # Preserve self-cost provenance even if another area effect hits its user.
    result = {}
    def add(values):
        for key, amount in values.items():
            result[key] = result.get(key, 0) + amount
    for row in effects or ():
        if not isinstance(row, dict) or row.get('deferred'):
            continue
        cl = int(ctx.numbers.get('cl') or 1)
        if cl < int(row.get('min_cl') or 0) or (row.get('max_cl') is not None and cl > int(row['max_cl'])):
            continue
        kind = row.get('type')
        if kind == 'on_event':  # answers a later event; the button itself does nothing with it
            continue
        if kind == 'extra_targets' and row.get('who') == 'hostile':  # it picks its own creatures, foes only
            continue
        if row.get('applies_to') == 'allies_in_area':  # printed for its own side
            continue
        own = self_only or row.get('applies_to') == 'self'
        # Match execution's transient parent permission without mutating the
        # caller or leaking an inclusive container's scope into its siblings.
        inherited = getattr(ctx, 'area_harmful_scope', None)
        scope = harmful_effect_scope(ctx.typed.get('area') or {}, row, inherited=inherited)
        row_ctx = replace(ctx, area_harmful_scope=scope) if scope != inherited else ctx
        if kind == 'if_creature_kind':
            from .creature_types import _subjects, fits
            groups = ([], [])
            for subject in _subjects(row_ctx, row):
                groups[bool(fits(ctx.engine, ctx.actor, subject, row))].append(subject)
            for subjects, branch in zip(groups, ('else', 'effects')):
                if subjects and row.get(branch):
                    inner = replace(row_ctx, targets=subjects, target=subjects[0] if len(subjects) == 1 else None)
                    add(_risk(inner, row[branch], self_only=own, saving_throw=saving_throw))
            continue
        if kind in {'save', 'attack'}:
            subjects = save_subjects(row_ctx, row) if kind == 'save' else effect_subjects(row_ctx, row, harmful=True)
            keys = ('on_fail', 'on_success') if kind == 'save' else ('on_hit', 'on_miss')
            for subject in subjects:
                inner = replace(row_ctx, targets=[subject], target=subject,
                                explicit_self_recipient=own or getattr(ctx, 'explicit_self_recipient', False))
                branches = [_risk(inner, row.get(key), self_only=own,
                                  saving_throw=saving_throw or kind == 'save') for key in keys]
                add({key: max(branch.get(key, 0) for branch in branches)
                     for branch in branches for key in branch})
            continue
        if harmful_effect(row_ctx, row, saving_throw=saving_throw):
            leaf = {key: value for key, value in row.items()
                    if key not in {'effects', 'on_fail', 'on_success', 'on_hit', 'on_miss'}}
            amount = max(0, _expected_damage([leaf], ctx.numbers))
            for subject in effect_subjects(row_ctx, row, harmful=True):
                add({(subject.entity_id, own and subject.entity_id == ctx.actor.entity_id): amount})
        add(_risk(row_ctx, row.get('effects'), self_only=own, saving_throw=saving_throw))
    return result


@pure
def preview(engine, actor, action, destination, *, actors=None, foes_only=False):
    """Placement estimate; an explicit roster projects knowledge without changing execution.

    hostile_damage_by_id carries per-recipient immediate damage estimates for
    AI focus/finishing comparisons. It excludes later zone exposure and explicit
    self costs, and grants no targeting or execution authority.
    ``foes_only``: the caller has no use for a square that catches no enemy, so its risk is not worked out.
    """
    typed = action.parameters.get('typed') or {}
    area = typed.get('area') or {}
    if action.resolution_kind != 'TYPED' or not area.get('size_ft'):
        return None
    projection = preview_engine(engine, actor)
    with projected_pass(engine, projection):
        return _preview(projection, actor, action, destination, actors=actors, foes_only=foes_only)


@pure
def _preview(engine, actor, action, destination, *, actors=None, foes_only=False):
    """Scope all membership/risk queries to the actual knowledge projection.

    A copied engine has a different identity from the caller's read frame.
    Its own pass shares geometry and direct effects between placements,
    never across projections. Zone exposure is assessed at each destination.
    """
    typed = action.parameters.get('typed') or {}
    area = typed.get('area') or {}
    by_id = engine.state.actors if actors is None else {other.entity_id: other for other in actors}
    roster = by_id.values()
    targets = _area_targets(engine, actor, destination, area, typed=typed, actors=roster)
    if typed.get('requires_hearing'):
        targets = [target for target in targets if can_hear_from(engine, actor, target, action.source_definition_id)]
    caught = sum(relation(engine, actor, target) == ENEMY for target in targets)
    if foes_only and not caught:
        return 0, {}, ''
    ctx = Context(engine, actor, action, None, typed, targets, targets[0] if len(targets) == 1 else None)
    # Once the shape has picked its recipients, direct effects depend on those
    # creatures, not the aim square. Zone exposure below still uses that square.
    source = (id(action), id(actor), point(actor.position), point(origin(engine, actor)))
    key = ('area_damage', source, tuple((id(target), point(target.position)) for target in targets))
    def direct():
        effects = typed.get('effects')
        choice = next((row for row in rows(effects) if row.get('type') == 'rider_choose_area_recipients'), None)
        spec = typed.get('zone_spec')
        if spec and spec.get("shapes"):
            # Runtime pays activation costs before it chooses affordable shaping.
            funded = actor.model_copy(update={'resources': dict(actor.resources)})
            for resource, cost in action.costs:
                funded.resources[resource] = funded.resources.get(resource, 0) - int(cost)
            spec, _ = zones.shaped_spec(engine, funded, spec)
        # A second field can carry its own centre, recipients and turn-start effects.
        fields = [row["zone_spec"] for row in typed.get("effects", ()) if row.get("type") == "zone" and row.get("zone_spec")]
        if spec:
            fields.append(spec)
        return _risk(ctx, effects), choice, fields

    direct_risk, choice, fields = invariant_query(engine, key, direct, refs=(action, actor, *targets))
    risk = dict(direct_risk)
    for spec in fields:
        if not (spec.get("triggers") or spec.get("move_through")):
            continue
        # Area recipients are not the explicit target of a self-targeted action.
        center_ctx = replace(ctx, targets=[actor]) if action.target_kind == 'SELF' else ctx
        zone = zones.prospective_zone(ctx, spec, zones.zone_center(center_ctx, spec, destination), preview=True)
        for subject in roster:
            if not subject.active or not zone_contains(engine, subject, zone):
                continue
            # The aim decides which triggers apply. The same effects on the same creature have the same risk.
            groups = []
            for effects in zones.prospective_effects(engine, zone, subject):
                key = ('zone_risk', source, id(subject), point(subject.position), repr(effects))
                def delayed():
                    return _risk(replace(ctx, typed={**typed, "area": None}, targets=[subject], target=subject), effects)
                groups.append(shared_query(engine, key, delayed, refs=(action, actor, subject)))
            # One possible exposure, not a sum of enter/start/future turns.
            for key in {key for group in groups for key in group}:
                risk[key] = risk.get(key, 0) + max(group.get(key, 0) for group in groups)
    # Warn about bystanders without counting them as allies in the score.
    allies, bystanders = [], []
    if not (choice and choice.get('hostile_only')):
        for who, own in sorted(risk):
            if not own and who in by_id:
                side = relation(engine, actor, by_id[who])
                if side == ALLY:
                    allies.append(by_id[who])
                elif side == NEUTRAL:
                    bystanders.append(by_id[who].display_name)
    automatic_spares = choice is not None and not choice.get('automatic_friendly')
    metadata = {'creatures_in_area': [target.entity_id for target in targets], 'hostile_damage_by_id': {
        who: amount for (who, own), amount in direct_risk.items()
        if not own and amount > 0 and who in by_id and relation(engine, actor, by_id[who]) == ENEMY}}
    if (actor.entity_id, True) in risk:
        metadata.update(self_harm=1, self_expected_damage=risk[(actor.entity_id, True)])
    if allies:
        metadata.update({'allies_in_area': len(allies),
                    'ally_expected_damage': 0 if automatic_spares else
                        sum(risk[(a.entity_id, False)] for a in allies),
                    'unavoidable_allies_in_area': 0 if automatic_spares else len(allies)})
    names = [a.display_name for a in allies] + bystanders
    label = ('You can include: ' if choice else 'Also hits: ') + ', '.join(names) if names else ''
    return caught, metadata, label


def harmful_recipients(ctx, effects):
    """Pure harmful recipient IDs shared by placement and AI reaction restraint.

    Damage of zero can still carry harmful conditions. Explicit self-costs are
    excluded; branches and scopes use the same executor rules as area previews.
    """
    return {who for who, own in _risk(ctx, effects) if not own}

import copy
from typing import Any

from .history_feed import note

KEY = "suppressed"
SOURCE = "system:area_suppression"
# ------------------------------------------------------------------------------------------------ queries
def records(zone: Any) -> list[dict[str, Any]]:
    return list((getattr(zone, "trigger_profile", None) or {}).get(KEY) or [])


def suppressed(zone: Any) -> bool:
    """Whether the whole area is suppressed right now."""
    return any(int(row.get("all") or 0) for row in records(zone))


def _stored(engine: Any, zone: Any) -> bool:
    return engine.state.zones.get(zone.zone_id) is zone


def kinds(engine: Any, zone: Any) -> set[str]:
    """What an area is, for a suppressor's exclusions: "domain" (an ability named a Domain),
    "wall" (a wall or barrier), "terrain" (difficult or named ground), "obscuring" (it hides what is in or behind it)."""
    profile = zone.trigger_profile or {}
    out = set()
    action = engine.action_catalog.get(zone.source_definition_id)
    names = [str(getattr(action, "display_name", "") or ""), str(profile.get("name") or ""),
             str((profile.get("source_profile") or {}).get("mechanic_id") or "")]
    if any("domain" in name.lower() for name in names):
        out.add("domain")
    if profile.get("wall"):
        out.add("wall")
    if profile.get("difficult") or profile.get("terrain"):
        out.add("terrain")
    if profile.get("obscured"):
        out.add("obscuring")
    return out


def effect_mundane(engine: Any, source: str, actor_id: str) -> bool | None:
    """Explicit classification from a saved action or passive's effect rows.

    Shared by area suppression and end_effect. All selected top-level rows
    must agree; mixed or legacy sources stay unknown. Read sealed fight rows,
    never current authority. A passive source names exactly one owned option.
    """
    action = engine.action_catalog.get(source)
    typed = ((getattr(action, "parameters", None) or {}).get("typed") or {})
    rows = typed.get("effects") or []
    fallback = typed.get("mundane")
    if fallback is True:
        from .typed_reactions import _counts_as_mundane
        fallback = _counts_as_mundane(engine, typed, actor_id, source)
    if source.startswith("passive:"):
        feature = source[len("passive:"):]
        saved = [*(getattr(engine, "typed_passive_rows", {}) or {}).get(actor_id, []),
                 *(getattr(engine, "typed_reaction_rows", {}) or {}).get(actor_id, [])]
        matches = []
        for entry in saved:
            if entry.get("feature_id") == feature:
                matches.extend(entry.get("effects") or [])
            for option in entry.get("options") or []:
                if option.get("id") == feature:
                    matches.extend(option.get("effects") or [])
        rows = matches
        fallback = None
    from .zone_sources import mundane_rows

    return mundane_rows(rows, fallback)


def magical(zone: Any) -> bool | None:
    """Area classification sealed at creation: True magical, False mundane, None unknown."""
    from . import zone_sources

    value = (zone_sources.of(zone) or {}).get("mundane")
    return not bool(value) if type(value) is int and value in (0, 1) else None


def areas_at(engine: Any, cell: Any, excludes: Any = (), *, magical_only: bool = False) -> list[Any]:
    """The stored, active areas covering ``cell`` (a Position) that a suppressor may choose, oldest first."""

    found = []
    for zone in zones.typed_zones(engine):
        if not _stored(engine, zone) or not zone.active or zone.owner_id == zones.MAP_OWNER:
            continue
        if not any(c.x == cell.x and c.y == cell.y for c in zone.affected_cells):
            continue
        if kinds(engine, zone) & set(excludes or ()):
            continue
        if magical_only and magical(zone) is not True:
            continue
        found.append(zone)
    return found


def save_dc(engine: Any, zone: Any) -> int:
    """The area's own save DC: the technique's that made it (its recorded numbers or sealed source profile), else its
    creator's Cultivation Save DC (effect_endings.cultivation_dc, the fallback end_effect uses for an effect without one)."""
    from . import zone_sources
    from . import effect_endings

    numbers = (zone.trigger_profile or {}).get("numbers") or {}
    dc = int(numbers.get("save_dc") or (zone_sources.of(zone) or {}).get("save_dc") or 0)
    if dc:
        return dc
    owner = engine.state.actors.get(zone.owner_id)
    return effect_endings.cultivation_dc(engine, owner) if owner is not None else 10


# ------------------------------------------------------------------------------------------------ suppress / restore
def _until(engine: Any, by: Any, rule: Any) -> tuple[str, str]:
    """(expiry name, plain wording) for a printed duration."""
    from .effect_endings import round_token, token

    if isinstance(rule, dict) and rule.get("rounds"):
        rounds = int(rule["rounds"])
        return round_token(engine, rounds), f"for {rounds} rounds"
    if rule == "end_of_turn":
        now = engine.state.actors[engine.state.current_actor_id]
        return token("end", now.entity_id, int(now.turns_started)), "until the end of the turn"
    if rule == "end_of_your_next_turn":
        return token("end", by.entity_id, int(by.turns_started) + 1), f"until the end of {by.display_name}'s next turn"
    return token("start", by.entity_id, int(by.turns_started) + 1), f"until the start of {by.display_name}'s next turn"


def _save(engine: Any, zone: Any) -> None:

    engine._append_event("ZONE_CREATED", zone.source_definition_id, actor_id=zone.owner_id, payload={"zone": zone.model_dump(mode="json")})
    if zone.trigger_profile.get("wall"):
        zones.sync_walls(engine)
    zones.sync_inside(engine, zone.source_definition_id)


def restore_area(ctx: Any, row: dict[str, Any]) -> None:
    """The user's own suppressed areas that count as ``mark``, or that ``area_source`` makes, work again at once
    (``source_cl_below_mine``: only what a creature of a lower Cultivation Level suppresses)."""
    from .cultivation_access import cl
    from .gate2_engine import _areas_of

    engine, actor = ctx.engine, ctx.actor
    for zone in _areas_of(engine, actor, row["area_source"]) if row.get("area_source") else [
            zone for zone in zones.typed_zones(engine) if zone.owner_id == actor.entity_id and zone.trigger_profile.get("counts_as") == row["mark"]]:
        for record in records(zone):
            if not row.get("source_cl_below_mine") or cl(engine, record["by"]) < cl(engine, actor.entity_id):
                _restore(engine, zone, record)


def suppress(engine: Any, by: Any, zone: Any, until: str, source: str, cells: Any = None) -> dict[str, Any] | None:
    """Take ``cells`` (Positions; None = the whole area) out of the stored area ``zone`` until the expiry name ``until``.
    Returns the record, or None when nothing was taken out. Its original duration still passes."""
    from .gate2_runtime_models import Position

    if not _stored(engine, zone) or not zone.active:
        return None
    order = [[c.x, c.y] for c in zone.affected_cells]
    wanted = order if cells is None else [[c.x, c.y] for c in cells]
    taken = [cell for cell in order if cell in wanted]
    if not taken:
        return None
    record = {"key": f"{source}:{engine.state.event_sequence}", "by": by.entity_id, "source": source, "until": str(until),
              "all": int(cells is None), "cells": taken, "order": order}
    zone.affected_cells = tuple(Position(x=x, y=y) for x, y in order if [x, y] not in taken)
    zone.trigger_profile = {**zone.trigger_profile, KEY: [*records(zone), record]}
    _save(engine, zone)
    return record


def _restore(engine: Any, zone: Any, record: dict[str, Any]) -> None:
    from .gate2_runtime_models import Position

    kept = [row for row in records(zone) if row.get("key") != record.get("key")]
    profile = {k: v for k, v in zone.trigger_profile.items() if k != KEY}
    if kept:
        profile[KEY] = kept
    still = {tuple(cell) for row in kept for cell in row.get("cells") or []}
    if zones.moves_with_owner(zone):  # re-centered meanwhile: its squares are worked out again where it now is
        full = [[c.x, c.y] for c in zones.area_cells(engine, zone)]
    else:
        present = [[c.x, c.y] for c in zone.affected_cells]
        full = [cell for cell in record.get("order") or [] if cell in present or cell in record.get("cells")]
        full += [cell for cell in present if cell not in full]
    if any(int(row.get("all") or 0) for row in kept):
        full = []
    zone.affected_cells = tuple(Position(x=x, y=y) for x, y in full if (x, y) not in still)
    zone.trigger_profile = profile
    _save(engine, zone)
    owner = engine.state.actors.get(zone.owner_id)
    note(engine, record.get("source") or SOURCE, owner or zone.owner_id,
         f"{_label(engine, zone)} works again" + ("" if int(record.get("all") or 0) else " on the squares that were suppressed") + ".")


def sweep(engine: Any, ending_id: str | None = None) -> None:
    """Bring back every suppressed square whose time has come (an area that ended meanwhile stays ended)."""
    from .effect_endings import due

    for zone in sorted(engine.state.zones.values(), key=lambda row: row.zone_id):
        if not zone.trigger_profile.get(KEY):
            continue
        for record in records(zone):
            if not zone.active or due(engine, record.get("until"), ending_id):
                if zone.active:
                    _restore(engine, zone, record)
                else:  # ended while suppressed: just forget the record
                    zone.trigger_profile = {**zone.trigger_profile, KEY: [r for r in records(zone) if r.get("key") != record.get("key")]}
                    engine._append_event("ZONE_CREATED", zone.source_definition_id, actor_id=zone.owner_id,
                                         payload={"zone": zone.model_dump(mode="json")})


def _turn_started(engine: Any, actor: Any) -> None:
    sweep(engine)


def _turn_ended(engine: Any, actor: Any) -> None:
    sweep(engine, ending_id=actor.entity_id)


# ------------------------------------------------------------------------------------------------ the typed effect
def _label(engine: Any, zone: Any) -> str:
    action = engine.action_catalog.get(zone.source_definition_id)
    owner = engine.state.actors.get(zone.owner_id)
    name = str(getattr(action, "display_name", "") or zone.trigger_profile.get("name") or "the area")
    return f"{owner.display_name}'s {name}" if owner is not None else name


def _row(action: Any) -> dict[str, Any] | None:
    typed = ((getattr(action, "parameters", None) or {}).get("typed") or {})
    return next((row for row in typed.get("effects") or [] if isinstance(row, dict) and row.get("type") == "suppress_area"), None)


def _construct(engine: Any, cell: Any) -> Any | None:
    """A summoned construct standing on ``cell``."""
    for actor in sorted(engine.state.actors.values(), key=lambda row: row.entity_id):
        if actor.active and actor.summon is not None and matches(actor, ["construct"]) and \
                engine._footprint_intersects(actor, (cell,)):
            return actor
    return None


def _summoning(engine: Any, creature: Any):
    """The save DC of the technique that summoned ``creature``, else its summoner's Cultivation Save DC
    (effect_endings.cultivation_dc, the same fallback end_effect uses for an effect without a DC of its own)."""
    from . import effect_endings

    owner = engine.state.actors.get(str(creature.summon.get("owner") or ""))
    source = str(creature.summon.get("source") or "")
    for action in engine.action_catalog.values():
        if owner is not None and action.owner_id == owner.entity_id and action.source_definition_id.split("#", 1)[0].endswith("." + source):
            dc = int((((action.parameters or {}).get("typed") or {}).get("numbers") or {}).get("save_dc") or 0)
            if dc:
                return dc, action
    return (effect_endings.cultivation_dc(engine, owner), numbers_of(engine, owner)) if owner is not None else (10, None)


def _section(row: dict[str, Any], cell: Any) -> list[Any] | None:
    """The squares to take out: None (the whole area), the aimed square ("section": "square") or this many feet around it."""
    section = row.get("section") or "all"
    if type(section) is int:
        reach = section // 10
        return [cell.model_copy(update={"x": cell.x + dx, "y": cell.y + dy}) for dx in range(-reach, reach + 1) for dy in range(-reach, reach + 1)
                if cell.x + dx >= 0 and cell.y + dy >= 0]
    return [cell] if section == "square" else None


def _raised_near(ctx: Any, feet: int, what: str) -> Any | None:
    """The square to cut at: the nearest one of the foe's Barrier the user picks within that many feet (``of`` "trap": its trap, "any": any area)."""
    from .needle import CHOICE, ask, checkpoint_id

    found = raised_near(ctx.engine, ctx.actor, feet, what)
    if not found:
        return None
    picked = ask(ctx.engine, ctx.intent, checkpoint_id(ctx.engine, "area_suppression", ctx.source), ctx.actor, CHOICE + "area_suppression", list(found),
                 labels={key: label for key, (_, label) in found.items()}, name=ctx.action.display_name,
                 prompt=f"{ctx.action.display_name}: which one do you cut?") if len(found) > 1 else list(found)
    return found[picked[0]][0] if picked else None


def raised_near(engine: Any, actor: Any, feet: int, what: str) -> dict[str, Any]:
    """The foe's areas of that kind within that many feet, each with its nearest square and its name."""
    found = {}
    for zone in zones.typed_zones(engine):
        owner = engine.state.actors.get(zone.owner_id)
        if (what == "any" or zone.trigger_profile.get(what)) and _stored(engine, zone) and owner is not None and opposed(owner, actor) and zone.affected_cells:
            cell = min(zone.affected_cells, key=lambda cell: (engine._distance_actor_to_cell(actor, cell), cell.x, cell.y))
            if engine._distance_actor_to_cell(actor, cell) <= feet:
                found[zone.zone_id] = (cell, _label(engine, zone))
    return found


def _cut_lane(ctx: Any, row: dict[str, Any]) -> None:
    """``lane``: every raised wall and difficult area of others that crosses the user's own area of that name opens there, each
    cultivated one only for a check against its own DC; wooden and plant things in the lane are cut down."""
    from . import object_rules, objects
    from .on_hit_data import roll_aspect

    engine = ctx.engine
    lane = [cell for zone in zones.owned(engine, ctx.actor, row["lane"])[-1:] for cell in zone.affected_cells]
    spots = {(cell.x, cell.y) for cell in lane}
    for zone in list(zones.typed_zones(engine)):
        profile = zone.trigger_profile
        if zone.owner_id not in (ctx.actor.entity_id, zones.MAP_OWNER) and _stored(engine, zone) and (profile.get("wall") or profile.get("difficult")) \
                and spots & {(cell.x, cell.y) for cell in zone.affected_cells} \
                and can_dispel(engine, ctx.numbers, zone) and roll_aspect(ctx, row["check"]["name"], save_dc(engine, zone), foe=zone).total >= save_dc(engine, zone):
            _take_out(ctx, row, zone, lane)
    for obj in list(engine.state.objects.values()):
        if not obj.destroyed and obj.current_hp and (obj.position.x, obj.position.y) in spots and object_rules.has_tag(obj, "wooden") \
                and not object_rules.has_tag(obj, "artifact"):
            objects.deal(engine, ctx.actor, obj, [(obj.current_hp, "SLASHING")], ctx.source, ignore_threshold=True, ignore_resistance=True)


def _take_out(ctx: Any, row: dict[str, Any], zone: Any, cells: list[Any] | None) -> dict[str, Any] | None:
    """Hold the area (or these squares of it) quiet ``until`` then; with ``lower_cl`` a lower Cultivation Level's work ends for good."""
    engine, maker = ctx.engine, ctx.engine.state.actors.get(zone.owner_id)
    if row.get("lower_cl") and maker is not None and numbers_of(engine, maker).get("cl", 0) < ctx.numbers["cl"]:
        gone = None if cells is None else {(cell.x, cell.y) for cell in cells}
        left = () if gone is None else tuple(cell for cell in zone.affected_cells if (cell.x, cell.y) not in gone)
        if not left:
            end_area(engine, zone)
        else:
            zone.affected_cells = left
            _save(engine, zone)
        note(engine, ctx.source, ctx.actor, f"{ctx.actor.display_name} cuts {_label(engine, zone)} open for good.")
        return None
    until, wording = _until(engine, ctx.actor, row.get("until"))
    record = suppress(engine, ctx.actor, zone, until, ctx.source, cells)
    if record is not None:
        part = "" if record["all"] else (" (one 5-foot square)" if len(record["cells"]) == 1 else f" ({len(record['cells']) * 5}-foot section)")
        note(engine, ctx.source, ctx.actor, f"{ctx.actor.display_name} suppresses {_label(engine, zone)}{part} {wording}: "
             "it does nothing there until then, though its own duration keeps running.")
    return record


def weak_seam(ctx: Any, row: dict[str, Any]) -> None:
    """The next attack on this wall by the user's side in this many of the user's turns has Advantage."""
    zone = ctx.engine.state.zones[ctx.damage_cache[row["key"]]["zone"]]
    zone.trigger_profile = {**zone.trigger_profile, "seam": {"team": ctx.actor.team_id, "until": [ctx.actor.entity_id, int(ctx.actor.turns_started) + row["turns"]]}}
    _save(ctx.engine, zone)
    note(ctx.engine, ctx.source, ctx.actor, f"{_label(ctx.engine, zone)} shows its weak seam.")


def weaken(ctx: Any, zone: Any) -> None:
    """The damage this area deals is less by the user's Cultivation Level until the end of the user's next turn."""
    zone.trigger_profile = {**zone.trigger_profile, "weakened": {"by": int(ctx.numbers["cl"]), "until": [ctx.actor.entity_id, int(ctx.actor.turns_started) + 1]}}
    _save(ctx.engine, zone)
    note(ctx.engine, ctx.source, ctx.actor, f"{_label(ctx.engine, zone)} holds, but its damage falls by {ctx.numbers['cl']}.")


def weaken_area(ctx: Any, row: dict[str, Any]) -> None:
    """``weaken`` of a ``suppress_area`` whose check has failed."""
    weaken(ctx, ctx.engine.state.zones[ctx.damage_cache[row["key"]]["zone"]])


def weakened(engine: Any, zone: Any, effects: list[Any]) -> None:
    """Take ``weaken`` off the damage rows of what this area is about to do."""
    held = zone.trigger_profile.get("weakened")
    if held and engine.state.actors[held["until"][0]].turns_started <= held["until"][1]:
        for row in effects:
            if isinstance(row, dict):
                if row.get("type") == "damage":
                    row["flat"] = int(row.get("flat") or 0) - held["by"]
                weakened(engine, zone, [*(row.get("on_fail") or []), *(row.get("effects") or [])])


def seam_mode(engine: Any, actor: Any, zone: Any) -> tuple[str, ...]:
    """Advantage from a wall's weak seam, spent by the attack that uses it."""
    seam = zone.trigger_profile.get("seam")
    if not seam or seam["team"] != actor.team_id or engine.state.actors[seam["until"][0]].turns_started > seam["until"][1]:
        return ()
    from .state_events import record_zone_update

    zone.trigger_profile = {key: value for key, value in zone.trigger_profile.items() if key != "seam"}
    record_zone_update(engine, zone)
    return ("ADVANTAGE",)


def _open_to(engine: Any, actor: Any, row: dict[str, Any], cell: Any, numbers) -> list[Any]:
    """The areas on that square the row may choose: ``spares_secret`` no Secret one, ``others`` none of the user's own."""
    return [zone for zone in areas_at(engine, cell, row.get("excludes") or (), magical_only=bool(row.get("magical_only")))
            if not (row.get("spares_secret") and _secret(engine, zone)) and not (row.get("others") and zone.owner_id == actor.entity_id)
            and (not row.get("bond") or engine.state.actors[zone.owner_id].team_id != actor.team_id) and can_dispel(engine, numbers, zone)]


def suppress_area(ctx: Any, row: dict[str, Any]) -> None:
    from . import effect_endings, on_hit_data, typed_executor
    from .typed_reactions import _of_event
    from .zones import ground_names
    from .observer_information import is_secret_inheritance

    engine, actor = ctx.engine, ctx.actor
    if row.get("lane"):
        _cut_lane(ctx, row)
        return
    if row.get("by_damage"):  # the wall just struck (structure_damaged), by how hard: held down, or ended
        zone, amount = engine._struck
        if not can_dispel(engine, ctx.numbers, zone):
            return
        cl = int((zone.trigger_profile.get("numbers") or {}).get("cl") or 1)
        over = effect_endings.by_damage_margin(ctx, row["by_damage"], amount, cl)
        if over >= row["by_damage"]["end_over"]:
            end_area(engine, zone)
            note(engine, ctx.source, actor, f"{actor.display_name} ends {_label(engine, zone)}.")
        elif over >= 0:
            until, wording = _until(engine, actor, "end_of_your_next_turn")
            suppress(engine, actor, zone, until, ctx.source, None)
            note(engine, ctx.source, actor, f"{actor.display_name} suppresses {_label(engine, zone)} {wording}.")
        return
    cell = _raised_near(ctx, row["pick_within_ft"], row.get("of", "wall")) if row.get("pick_within_ft") else getattr(ctx.intent, "destination", None) if ctx.intent is not None else None
    if cell is None:
        ctx.rider(f"{ctx.action.display_name}: no square was aimed at.")
        return
    if row.get("sphere"):
        _sweep(ctx, row, cell)
        return
    construct = _construct(engine, cell) if row.get("construct") and not row.get("magical_only") else None
    if construct is not None:
        sub = typed_executor.Context(engine, actor, ctx.action, ctx.intent, ctx.typed, [construct], construct, ctx.damage_cache)
        dc, summoning = _summoning(engine, construct)
        on_hit_data.aspect_check(sub, {"name": (row.get("check") or {}).get("name") or "Check", "dc": dc,
                                         "on_success": copy.deepcopy(row["construct"].get("on_success") or []),
                                         "on_failure": copy.deepcopy(row["construct"].get("on_failure") or [])}, foe=summoning)
        return
    found = [zone for zone in _open_to(engine, actor, row, cell, ctx.numbers) if not row.get("take") or zone.owner_id != actor.entity_id and row["take"] in _aspect(engine, zone)]
    gate = next((obj for obj in engine.state.objects.values() if not obj.destroyed and obj.current_hp and obj.position.x == cell.x and obj.position.y == cell.y),
                None) if row.get("wall_dice") and not found else None
    if gate is not None:  # a door or gate there takes the blow instead
        from . import objects
        from .gate2_runtime_models import DiceSpec

        dice = DiceSpec(**row["wall_dice"], modifier=0)
        objects.deal(engine, actor, gate, [(typed_executor._roll(ctx, dice, "DAMAGE"), "FORCE")], ctx.source)
        return
    if not found:
        ctx.rider(f"{ctx.action.display_name}: There’s no area effect here that this technique can stop.")
        return
    zone = found[0]
    if len(found) > 1:
        from .needle import CHOICE, ask, checkpoint_id

        hostile = [z.zone_id for z in found if (engine.state.actors.get(z.owner_id) is not None
                                                 and opposed(engine.state.actors[z.owner_id], actor))]
        labels = {z.zone_id: _label(engine, z) for z in found}
        picked = ask(engine, ctx.intent, checkpoint_id(engine, "area_suppression", cell.x, cell.y), actor, CHOICE + "area_suppression",
                     list(labels), labels=labels, preferred=hostile, name=ctx.action.display_name,
                     prompt=f"{ctx.action.display_name}: which area on that square do you suppress?")
        zone = next((z for z in found if picked and z.zone_id == picked[0]), zone)
    cells = _section(row, cell)
    key = f"suppress_area:{zone.zone_id}"
    for then in ("on_success", "on_success_by_5"):  # "$event:area": the name of the area that was cut
        row = {**row, then: _of_event(row.get(then) or [], {"area": str(zone.trigger_profile.get("name") or "").lower()})}
    ctx.damage_cache[key] = {"zone": zone.zone_id, "cells": None if cells is None else [[c.x, c.y] for c in cells]}
    check, maker = row.get("check"), engine.state.actors.get(zone.owner_id)
    if bond := row.get("bond"):
        return typed_executor.block_mark(ctx.on_hit_context(maker), {**bond, "pattern": zone.zone_id})
    gap = ctx.numbers["cl"] - numbers_of(engine, maker).get("cl", 0) if maker is not None else 0
    if check and check.get("ordinary_below_cl") and gap > 0 and not is_secret_inheritance(engine.action_catalog.get(zone.source_definition_id)):
        check = None  # an ordinary area of a lower Cultivation Level needs no roll
    if row.get("by_cl_gap"):  # as in end_effect: [[lowest gap, "end" | rounds held down | a word of "until"], ...]
        outcome = next(result for floor, result in row["by_cl_gap"] if gap >= floor)
        row = {**row, "end": outcome == "end", "until": {"rounds": outcome} if type(outcome) is int else outcome}
    apply = {"type": "suppress_area_apply", "key": key, **{name: True for name in ("end", "take") if row.get(name)}, **({"lower_cl": True} if row.get("lower_cl") else {})}
    hurt = [{"type": "suppress_area_damage", "key": key, "cell": [cell.x, cell.y], "dice": row["wall_dice"]}] if row.get("wall_dice") else []
    if (check or {}).get("pattern"):
        dc = effect_endings.pattern_dc(engine, engine.action_catalog.get(zone.source_definition_id),
                                       int((zone.trigger_profile.get("numbers") or {}).get("cl") or 1), save_dc(engine, zone))
        for held in maker.conditions.values():
            if held.source_actor_id == actor.entity_id and held.data.get("pattern") == zone.zone_id:
                check = {**check, "bonus": held.data["bonus"]}
        if effect_endings._margin(ctx, {**check, "area": sorted(ground_names(zone))}, dc, foe=zone) >= 0:
            typed_executor.run_effects(ctx, [apply])
            effect_endings.unwoven(ctx, None, engine.state.actors.get(zone.owner_id), dc - 10)
        else:
            ctx.rider(f"{ctx.action.display_name}: {_label(engine, zone)} holds.")
    elif row.get("maker_check"):  # whoever holds it up rolls against the user's DC
        typed_executor.run_effects(ctx, hurt)
        dc = int(ctx.numbers["save_dc"])
        if maker is None or on_hit_data.roll_aspect(replace(ctx, actor=maker, typed={**ctx.typed, "numbers": numbers_of(engine, maker)}), row["maker_check"], dc, foe=ctx).total < dc:
            typed_executor.run_effects(ctx, [{**apply, "until": row.get("until")}])
        else:
            ctx.rider(f"{ctx.action.display_name}: {_label(engine, zone)} holds.")
    elif check:
        dc = save_dc(engine, zone)
        if bonus := (zone.trigger_profile.get("profile") or {}).pop("resist_first", 0):
            from .state_events import record_zone_update
            record_zone_update(engine, zone)
            dc += bonus
        on_hit_data.aspect_check(ctx, {"name": check.get("name") or "Check", "dc": dc, "check": {**check, "area": sorted(ground_names(zone))},
                                         "on_success": [*hurt, {**apply, "until": row.get("until")}, *copy.deepcopy(row.get("on_success") or [])],
                                         "on_success_by_5": [*([{**apply, "until": row["until_by_5"], "extend": True}] if row.get("until_by_5") else []),
                                                             *copy.deepcopy(row.get("on_success_by_5") or [])],
                                         "on_failure": [*([{"type": "suppress_area_damage", "key": key, "dice": row["failed_damage"]}] if row.get("failed_damage") else []),
                                                        *([{"type": "weak_seam", "key": key, "turns": row["seam"]}] if row.get("seam") else []),
                                                        *([{"type": "suppress_area_apply", "key": key, "until": row["until_on_failure"]}] if row.get("until_on_failure") else []),
                                                        *([{"type": "weaken_area", "key": key}] if row.get("weaken") else []),
                                                        *copy.deepcopy(row.get("on_failure") or [])]}, foe=zone)
    else:
        typed_executor.run_effects(ctx, [*hurt, {**apply, "until": row.get("until")}, *copy.deepcopy(row.get("on_success") or [])])


def unweave_patterns(ctx: Any, row: dict[str, Any]) -> None:
    """The ability's own area (or ``radius_ft`` around its user), swept: every pattern there."""
    cell = getattr(ctx.intent, "destination", None) or ctx.actor.position
    _sweep(ctx, row, cell)


PIECES = {"select": "any", "kinds": ["any"], "spares_secret": True}


def patterns_on(engine: Any, holder: Any) -> list[tuple[str, Any]]:
    """(kind, item) for each pattern on that creature, one for everything the same use of a technique put there."""
    from .effect_endings import found

    every: dict[Any, tuple[str, Any]] = {}
    for kind, _, item in found(engine, holder, PIECES):
        every.setdefault((item.source_definition_id, item.source_actor_id), (kind, item))
    return list(every.values())


def given_up(actor: Any, maker: Any, item: Any) -> bool:
    """What the computer lets go of: all that a foe made, and its own side's marks, but not its side's other holds."""
    return maker is None or maker.team_id != actor.team_id or ".mark." in str(getattr(item, "condition_id", ""))


def _sweep(ctx: Any, row: dict[str, Any], cell: Any) -> None:
    """Every area within the ability's radius of the aimed square at once, and with ``creatures`` every effect a technique
    left on those standing there. A printed check is rolled once and measured against each one's own DC (``each``: rolled
    for each). ``aspect``: only areas made by that Aspect; ``hostile``: only what a foe made; ``count``: the user picks
    this many; ``on_failure`` "suppress": what holds is quiet for 1 round; ``feedback``: {"dice", "most", "ability",
    "on_fail", "on_success"}: what a maker suffers for each of its patterns undone; ``steps`` lowers the Severity of weather by
    that many and ends what has none left; ``severity``: only weather of that Severity or worse.
    ``area_name`` restricts the sweep to the user's own areas of that name, e.g. "fog". ``creatures`` "target": only what
    hangs on the ability's target, no areas. ``own_side`` "free": what the user's side made comes loose without a check.
    ``per_unit`` and ``effects``: what follows, with more dice for each pattern undone."""
    from . import effect_endings, resource_costs, typed_executor
    from .on_hit_data import roll_aspect

    engine, actor, check = ctx.engine, ctx.actor, row.get("check") or {}
    radius = int(row.get("radius_ft") or (ctx.typed.get("area") or {}).get("size_ft") or 0) // engine.grid.square_size_ft
    near = lambda c: max(abs(c.x - cell.x), abs(c.y - cell.y)) <= radius
    patterns: dict[str, dict[str, Any]] = {}
    on_target = row.get("creatures") == "target"
    for zone in () if on_target else zones.owned(engine, actor, row["area_name"]) if row.get("area_name") else zones.typed_zones(engine):
        if _stored(engine, zone) and zone.active and zone.owner_id != zones.MAP_OWNER and any(near(c) for c in zone.affected_cells) \
                and (not row.get("aspect") or row["aspect"] in _aspect(engine, zone)) \
                and ((zone.trigger_profile.get("profile") or {}).get("severity") or 0) >= (row.get("severity") or 0):
            dc = save_dc(engine, zone)
            if check.get("pattern"):
                dc = effect_endings.pattern_dc(engine, engine.action_catalog.get(zone.source_definition_id),
                                               int((zone.trigger_profile.get("numbers") or {}).get("cl") or 1), dc)
            patterns[zone.zone_id] = {"zone": zone, "maker": zone.owner_id, "dc": dc, "label": _label(engine, zone)}
    for holder in [ctx.target] if on_target else engine.state.actors.values() if row.get("creatures") else ():
        if on_target or holder.active and near(holder.position):
            for kind, item in patterns_on(engine, holder):
                patterns[f"{holder.entity_id}:{item.source_definition_id}:{item.source_actor_id}"] = {
                    "holder": holder, "item": item, "maker": item.source_actor_id, "dc": effect_endings._dc(ctx, item, check),
                    "label": f"{effect_endings.name(item, kind)} on {holder.display_name}"}
    makers = {key: engine.state.actors.get(str(found["maker"])) for key, found in patterns.items()}
    if row.get("hostile"):
        patterns = {key: found for key, found in patterns.items() if makers[key] is not None and opposed(makers[key], actor)}
    if not patterns:
        ctx.rider(f"{ctx.action.display_name}: nothing there that it can end.")
    if row.get("count") and patterns:
        from .needle import CHOICE, ask, checkpoint_id
        from .target_selection import target_count

        most = min(target_count(ctx, row), len(patterns))
        chosen = ask(engine, ctx.intent, checkpoint_id(engine, "unweave", ctx.source), actor, CHOICE + "unweave", list(patterns),
                     labels={key: found["label"] for key, found in patterns.items()}, maximum=most, default_count=most, allow_decline=True,
                     automatic_options=[key for key, found in patterns.items() if given_up(actor, makers[key], found.get("item"))],
                     name=ctx.action.display_name, prompt=f"{ctx.action.display_name}: choose up to {most} patterns to unravel.")
        patterns = {key: patterns[key] for key in chosen}
    shared = None if row.get("each") else {}
    undone: dict[str, int] = {}
    for key, found in patterns.items():
        foe = found.get("zone") or found["item"]
        if not can_dispel(engine, ctx.numbers, foe):
            continue
        zone, maker = found.get("zone"), makers[key]
        beaten = not check or row.get("own_side") == "free" and maker is not None and maker.team_id == actor.team_id \
            or roll_aspect(ctx, check["name"], found["dc"], check, foe=foe, shared=shared).total >= found["dc"]
        if not beaten and row.get("on_failure") != "suppress":
            continue
        if zone is None:
            effect_endings.end_pattern(ctx, found["holder"], PIECES, found["item"], beaten)
        elif beaten:
            profile = zone.trigger_profile.get("profile") or {}
            left = (profile.get("severity") or 0) - row["steps"] if row.get("steps") else 0
            if left > 0:
                zone.trigger_profile = {**zone.trigger_profile, "profile": {**profile, "severity": left}}
                _save(engine, zone)
                zones.sync_inside(engine, zone.source_definition_id)
            else:
                end_area(engine, zone)
            note(engine, ctx.source, actor, f"{actor.display_name} unravels {found['label']}.")
        else:
            until, wording = _until(engine, actor, "end_of_your_next_turn")
            suppress(engine, actor, zone, until, ctx.source, None)
            note(engine, ctx.source, actor, f"{actor.display_name} suppresses {found['label']} {wording}.")
        if beaten:
            undone[found["maker"]] = undone.get(found["maker"], 0) + 1
            effect_endings.unwoven(ctx, found.get("holder"), maker, found["dc"] - 10)
    back = row.get("feedback")
    for maker_id, count in undone.items() if back else ():
        maker = engine.state.actors.get(str(maker_id))
        if maker is not None and maker.active and opposed(maker, actor):
            dice = {**back["dice"], "count": int(back["dice"]["count"]) * min(count, int(back["most"]))}
            typed_executor.run_effects(replace(ctx, targets=[maker], target=maker), [{
                "type": "save", "ability": back["ability"], "dc": "technique_save_dc", "on_success": [{"type": "half_damage"}, *copy.deepcopy(back.get("on_success") or [])],
                "on_fail": [{"type": "damage", "dice": dice, "damage_types": back["damage_types"]}, *copy.deepcopy(back.get("on_fail") or [])]}])
    if row.get("per_unit"):
        resource_costs.scaled(ctx, row, sum(undone.values()))


def suppress_area_apply(ctx: Any, row: dict[str, Any]) -> None:
    """The success half of ``suppress_area``. ``extend``: the success by 5 or more, which holds the same squares longer.
    ``end``: the area is ended outright instead of being held quiet. ``take`` (an Aspect): an area of that Aspect becomes the user's."""
    from .gate2_runtime_models import Position

    chosen = ctx.damage_cache.get(row.get("key")) or {}
    zone = ctx.engine.state.zones.get(str(chosen.get("zone") or ""))
    if zone is None or not zone.active:
        return
    if row.get("end"):
        end_area(ctx.engine, zone)
        note(ctx.engine, ctx.source, ctx.actor, f"{ctx.actor.display_name} ends {_label(ctx.engine, zone)}.")
        return
    if row.get("take"):
        zone.owner_id = ctx.actor.entity_id
        _save(ctx.engine, zone)
        note(ctx.engine, ctx.source, ctx.actor, f"{ctx.actor.display_name} takes over {_label(ctx.engine, zone)}.")
        return
    until, wording = _until(ctx.engine, ctx.actor, row.get("until"))
    if row.get("extend"):
        rows = records(zone)
        if not any(r.get("key") == chosen.get("record") for r in rows):
            return
        zone.trigger_profile = {**zone.trigger_profile, KEY: [{**r, "until": until} if r.get("key") == chosen.get("record") else r
                                                              for r in rows]}
        _save(ctx.engine, zone)
        note(ctx.engine, ctx.source, ctx.actor, f"Success by 5 or more: the suppression lasts {wording}.")
        return
    cells = None if chosen.get("cells") is None else [Position(x=x, y=y) for x, y in chosen["cells"]]
    record = _take_out(ctx, row, zone, cells)
    if record is not None:
        chosen["record"] = record["key"]


def suppress_area_damage(ctx: Any, row: dict[str, Any]) -> None:
    """A failed check still hurts an area that has hit points: a wall raised by a power, in the section that was aimed at."""
    from . import effect_cover
    from .typed_executor import _roll
    from .gate2_runtime_models import DiceSpec, Position

    zone = ctx.engine.state.zones[ctx.damage_cache[row["key"]]["zone"]]
    aim = Position(x=row["cell"][0], y=row["cell"][1]) if row.get("cell") else ctx.intent.destination
    numbers = effect_cover.stats(zone) if zone.trigger_profile.get("wall") else None
    if numbers is None:
        return
    amount = _roll(ctx, DiceSpec(count=row["dice"]["count"], sides=row["dice"]["sides"], modifier=0), "DAMAGE")
    section = next(cell for cell in zone.affected_cells if (cell.x, cell.y) == (aim.x, aim.y))
    effect_cover.damage_section(ctx.engine, zone, section, amount, ctx.source, "FORCE")


# ------------------------------------------------------------------------------------------------ dispelling darkness and illusion
#     {"type": "end_areas", "kinds": ["darkness", "illusion"], "check": {"name": "Cultivation Check"}}
# ends every magical area of those kinds that touches the ability's own area. The same row under a zone effect's
# ``dispels`` keeps doing it for as long as that zone stands. ``spares_secret`` leaves a
# Secret one alone, ``below_cl`` one whose owner's Cultivation Level is not lower. A kind is "darkness", "cloud" (what hides
# sight without being darkness), an Aspect ("illusion", "smoke", "poison", "weather") or "any". ``everywhere`` reaches the whole
# map (``theirs``: only what the target made); with ``until`` the areas are only held quiet, and only where the ability's own area covers them. ``hostile`` leaves the
# areas of the user's own side, and ``one`` stops after the first. ``own`` takes down the user's own areas of that name;
# with ``touching`` one of them, that the creature stands in; with ``one`` any one; with ``until`` they are only held quiet.
# ``inside`` (a name): what touches the user's own areas of that name; ``weaken``: one that withstands the check deals less damage.
# ``failed`` is how long an area is held quiet when the check fails, and ``by_cl_gap`` [[least the user's Cultivation Level is
# above the owner's, {"check", "until", "failed"}], ...] says it by level.
# A ``check`` with ``maker`` (a DC, or "save_dc") is the maker's own, asked once for each area, and only its failure ends or quiets the area
# (``until`` "its_next_turn" is then the maker's).
# A ``check`` with ``ordinary_below_cl`` is rolled only against an area whose owner's Cultivation Level is not lower.
def _is_kind(engine: Any, zone: Any, wanted: Any) -> bool:
    dark = (zone.trigger_profile.get("visual") or {}).get("darkness")
    return bool("any" in wanted or "darkness" in wanted and dark and zones.scope(engine, zone) != "ordinary"
                or "cloud" in wanted and zone.trigger_profile.get("obscured") and not dark
                or _aspect(engine, zone).rsplit(".", 1)[-1] in wanted
                or str((((getattr(engine.action_catalog.get(zone.source_definition_id), "parameters", None) or {}).get("typed") or {}).get("source"))
                       or "").split("#")[0].rsplit(".", 1)[-1] in wanted)  # what one feature makes ("domain_armament")


def _secret(engine: Any, zone: Any) -> bool:
    from .observer_information import catalog_action, is_secret_inheritance

    return zones.scope(engine, zone) == "superior" or is_secret_inheritance(catalog_action(engine, zone.source_definition_id))


def _aspect(engine: Any, zone: Any) -> str:
    action = engine.action_catalog.get(zone.source_definition_id)
    return str((((getattr(action, "parameters", None) or {}).get("typed") or {}).get("aspect")) or "").lower()


def end_area(engine: Any, zone: Any, reason: str = "DISPELLED") -> None:
    """The area ends, and so does the Concentration that held it up."""
    from . import concentration

    owner = engine.state.actors.get(zone.owner_id)
    for state in [owner.concentration, *(state for _, state in concentration.held(owner))] if owner else []:
        if state is not None and state.zone_id == zone.zone_id:
            concentration.end_copy(engine, owner, state.started_sequence, reason)
    zones.remove(engine, zone, reason)


def resists_cleansing(ctx, row, item, maker):
    from factory_authoring.treasure_catalog import authority
    from .on_hit_data import roll_aspect

    if not (dc := row.get("resist_grade")):
        return False
    action = ctx.engine.action_catalog.get(item.source_definition_id)
    source = (action.parameters.get("typed") or {}).get("source") if action else None
    grade = next((r["grade"] for group, field in (("wondrous", "treasure_id"), ("immortals", "treasure_id"), ("consumables", "consumable_id"))
                  for r in authority()[group] if r[field] == source), None)
    return grade == "Immortal" or grade == "Imperial" and roll_aspect(
        replace(ctx, actor=maker), "Ability Check", dc, {"fixed": numbers_of(ctx.engine, maker)["key_mod"]}).total >= dc


def _end_kinds(ctx: Any, row: dict[str, Any], cells: Any, withstood: Any = (), owner_id: str | None = None) -> list[str]:
    """End what ``row`` names on ``cells`` (only ``owner_id``'s, when given); the ids that withstood its check."""
    from .on_hit_data import roll_aspect

    engine, here, tiers, held = ctx.engine, {(c.x, c.y) for c in cells or ()}, row.get("by_cl_gap"), []
    for zone in zones.typed_zones(engine):
        covered = [c for c in zone.affected_cells if cells is None or (c.x, c.y) in here]
        if not covered or not _stored(engine, zone) or zone.zone_id in withstood or owner_id not in (None, zone.owner_id) or not _is_kind(engine, zone, row["kinds"]):
            continue
        if row.get("below_cl") and zone.owner_id in engine.state.actors \
                and numbers_of(engine, engine.state.actors[zone.owner_id]).get("cl", 0) >= ctx.numbers["cl"]:
            continue
        owner = engine.state.actors.get(zone.owner_id)
        if row.get("hostile") and (owner is None or owner.team_id == ctx.actor.team_id):
            continue
        if row.get("spares_own") and owner is ctx.actor or row.get("spares_higher_realm") and owner and higher(
                numbers_of(engine, owner).get("cl", 0), ctx.numbers["cl"]):
            continue
        if not can_dispel(engine, ctx.numbers, zone) or resists_cleansing(ctx, row, zone, owner) or row.get("spares_secret") and _secret(engine, zone):
            continue
        dc = save_dc(engine, zone)
        if tiers:
            gap = ctx.numbers["cl"] - (numbers_of(engine, owner).get("cl", 0) if owner else 0)
            row = {**row, "check": None, "failed": None, **next(tier for least, tier in tiers if gap >= least)}
        check = row.get("check")
        if check and check.get("maker"):
            held.append(zone.zone_id)
            least = ctx.numbers["save_dc"] if check["maker"] == "save_dc" else check["maker"]
            if roll_aspect(replace(ctx, actor=owner, typed={**ctx.typed, "numbers": numbers_of(engine, owner)}), check["name"], least, foe=ctx).total >= least:
                continue
            check = None
        lower = check and check.get("ordinary_below_cl") and numbers_of(engine, owner).get("cl", 0) < ctx.numbers["cl"]
        if check and not lower and roll_aspect(ctx, check["name"], dc, check, foe=None if tiers else zone).total < dc:
            held.append(zone.zone_id)
            if row.get("failed"):
                suppress(engine, ctx.actor, zone, _until(engine, ctx.actor, row["failed"])[0], ctx.source, covered)
            if row.get("weaken"):
                weaken(ctx, zone)
            continue
        if row.get("until"):
            suppress(engine, ctx.actor, zone, _until(engine, owner if row["until"] == "its_next_turn" else ctx.actor, row["until"])[0], ctx.source, covered)
        else:
            end_area(engine, zone)
            note(engine, ctx.source, ctx.actor, f"{ctx.action.display_name} dispels {_label(engine, zone)}.")
        if row.get("one"):
            break
    return held


def end_areas(ctx: Any, row: dict[str, Any]) -> None:
    from .action_geometry import point
    from .typed_executor import _declared_subjects, area_cells

    if row.get("everywhere"):
        for owner_id in [who.entity_id for who in _declared_subjects(ctx, row, harmful=False)] if row.get("theirs") else [None]:
            _end_kinds(ctx, row, None, owner_id=owner_id)
        return
    if row.get("into"):  # every area within ``within_ft`` but a Domain or what moves with somebody runs into the user's area of this name:
        engine, hole = ctx.engine, zones.owned(ctx.engine, ctx.actor, row["into"])[-1]  # whoever stands there suffers each as if stepping into it
        under = [who for who in engine.state.actors.values() if who.active and zones._inside(engine, who, hole)]
        for zone in zones.typed_zones(engine):
            if zone is hole or not zone.active or kinds(engine, zone) & {"domain", "wall"} or any(map(zone.trigger_profile.get, ("anchor_id", "follows_owner", "trap"))) or min(
                    engine.grid.distance_ft(hole.center, cell) for cell in zone.affected_cells) > row["within_ft"]:
                continue
            for who in under:
                zones.fire_trigger(engine, zone, who, "enter")
            end_area(engine, zone)
        end_area(engine, hole)
        return
    if row.get("own"):  # the user takes down its own areas of that name
        owner = ctx.engine.state.actors[ctx.typed["giver"]] if row.get("giver") else ctx.actor
        mine = zones.owned(ctx.engine, owner, row["own"])[-1 if row.get("newest") else 0:]
        who = ctx.engine.state.actors.get(ctx.typed.get("protects")) or ctx.target or ctx.actor
        if row.get("section"):
            from .effect_cover import open_panel, panel
            from .save_context import pick

            parts = {f"{z.zone_id}:{cell.x},{cell.y}": (z, cell) for z in mine for cell in z.affected_cells}
            labels = {key: f"{cell.x},{cell.y}" for key, (_, cell) in parts.items()}
            chosen = pick(ctx.engine, ctx.actor, "open_section", ctx.action.display_name, list(parts), labels=labels,
                          subject=ctx.actor, maximum=1, minimum=1, optional=False, choose="Choose a panel to open.")
            for key in chosen:
                zone, cell = parts[key]
                open_panel(ctx.engine, zone, panel(zone, cell))
            return
        if row.get("anchored_to_target"):  # only the areas riding with this creature
            mine = [zone for zone in mine if zone.trigger_profile.get("anchor_id") == ctx.target.entity_id]
        if row.get("under_target"):  # only what the target stands in
            mine = [zone for zone in mine if zones._inside(ctx.engine, ctx.target, zone)]
        if row.get("touching"):  # one of those the triggering creature stands in ("destroy that Stone")
            mine = [zone for zone in mine if zones._inside(ctx.engine, who, zone)]
        if row.get("touching") or row.get("one") or row.get("count"):
            spent = []
            if row.get("at_aim"):
                aim = ctx.damage_cache["_checkpoint_aim"]
                spent.append(next(z for z in mine if z.center == aim))
                mine.remove(spent[0])
            count = row.get("count", 1) - len(spent)
            mine = spent + (zones._given_up(ctx, mine, count) if 0 < count < len(mine) else mine[:count])
        for zone in mine:
            if row.get("until"):
                suppress(ctx.engine, ctx.actor, zone, _until(ctx.engine, who if row["until"] == "its_next_turn" else ctx.actor, row["until"])[0], ctx.source)
            else:
                end_area(ctx.engine, zone)
        return
    if row.get("inside"):  # what touches the user's areas of that name
        _end_kinds(ctx, row, [cell for zone in zones.owned(ctx.engine, ctx.actor, row["inside"]) for cell in zone.affected_cells])
        return
    if row.get("roller") == "target":
        # The creature that has just made an area here must win the check, or this one's own areas stand.
        engine, maker = ctx.engine, ctx.target
        made = next((zone for zone in reversed(engine.state.zones.values()) if zone.active and zone.owner_id == maker.entity_id), None)
        if made is not None:
            _end_kinds(replace(ctx, actor=maker, typed={**ctx.typed, "numbers": numbers_of(engine, maker)}), row, made.affected_cells,
                       owner_id=ctx.actor.entity_id)
        return
    start = point(ctx.engine, ctx.actor)
    aim = getattr(ctx.intent, "destination", None) or ctx.damage_cache.get("_checkpoint_aim") or start
    _end_kinds(ctx, row, area_cells(ctx.engine, start, aim, row.get("area") or ctx.typed["area"]))


def standing_dispels(engine: Any) -> None:
    """Each standing area with ``dispels`` ends what has come inside it. One that withstood the check is not asked again."""
    for zone in zones.typed_zones(engine):
        row = zone.trigger_profile.get("dispels")
        if not row or not zone.active:
            continue
        owner = engine.state.actors[zone.owner_id]
        action = engine.action_catalog.get(zone.source_definition_id) or zones._area_action(zone, owner)
        ctx = Context(engine, owner, action, None, action.parameters.get("typed") or {"numbers": zone.trigger_profile["numbers"]}, [])
        held = _end_kinds(ctx, row, zone.affected_cells, row.get("withstood") or ())
        if held:
            zone.trigger_profile = {**zone.trigger_profile, "dispels": {**row, "withstood": [*(row.get("withstood") or ()), *held]}}
            _save(engine, zone)


# ------------------------------------------------------------------------------------------------ offering it
def aim_at_any_square(action: Any, info: dict[str, Any]) -> Any:
    """An ability with a ``suppress_area`` row is aimed at a square in range and sight (gate4_engine any_cell candidates)."""
    if _row(action) is None or (action.parameters or {}).get("any_cell"):
        return None
    params = copy.deepcopy(action.parameters)
    params["any_cell"] = True
    return action.model_copy(update={"parameters": params, "target_kind": "CELL", "radius_ft": 0})


def only_where_something_is(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    """Limit placement to a required occupant, area or construct."""
    if action is not None and (((action.parameters.get("typed") or {}).get("zone_spec") or {}).get("profile") or {}).get("imprison"):
        return any(a.active and a.position == candidate.destination for a in engine.state.actors.values())
    row = _row(action)
    if row is None:
        return None
    cell = getattr(candidate, "destination", None)
    if cell is None:
        return False
    if row.get("construct") and not row.get("magical_only") and _construct(engine, cell) is not None:
        return True
    return bool(_open_to(engine, actor, row, cell, action.parameters["typed"]["numbers"]))


def ai_only_against_foes(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    """The built-in AI suppresses only an area of the other side (or a foe's construct)."""
    row = _row(action)
    cell = getattr(candidate, "destination", None)
    if row is None or cell is None:
        return None
    construct = _construct(engine, cell) if row.get("construct") and not row.get("magical_only") else None
    if construct is not None:
        return opposed(construct, actor)
    return any(engine.state.actors.get(z.owner_id) is not None and opposed(engine.state.actors[z.owner_id], actor)
               for z in areas_at(engine, cell, row.get("excludes") or (), magical_only=bool(row.get("magical_only"))))


def is_corpse(other):
    return other.current_hp <= 0 and other.life_state not in ("DYING", "STABLE") and not other.turn_flags.get("_round_body_spent")


def held_down(engine, body):
    """Whether this corpse lies in an area whose profile says ``no_rising``: corpses there cannot be animated."""
    return any((zone.trigger_profile.get("profile") or {}).get("no_rising") and zones._inside(engine, body, zone) for zone in zones.typed_zones(engine))


def remains(engine, actor):
    """Corpses, creatures at 0 HP, undead and the actor's own creatures."""
    return [other for other in engine.state.actors.values() if other is not actor and (
        other.current_hp <= 0 and not other.turn_flags.get("_round_body_spent") or other.active and (matches(other, ["undead"]) or (other.summon or {}).get("owner") == actor.entity_id))]


def beside_remains(engine, actor):
    """The squares of and next to any of them."""
    from .spatial_areas import actor_positions

    return frozenset((at.x + dx, at.y + dy, at.z) for other in remains(engine, actor) for at in actor_positions(engine, other)
                     for dx in (-1, 0, 1) for dy in (-1, 0, 1))


def on_own_ground(engine, actor, candidate, action):
    """An area printed as one of your own squares (``area.on_own``: the terrain or the area's name) is aimed only at such a square."""
    spec = ((getattr(action, "parameters", None) or {}).get("typed") or {}).get("area") or {}
    area = getattr(candidate, "area", None)
    if spec.get("needs_foe") and area is not None and area.center is not None:
        if not preview(engine, actor, action, area.center, foes_only=True)[0]:
            return False
    if spec.get("across") and area is not None and area.center is not None:
        from .event_filters import natural_ground

        # Ordinary touch range is retained; longer placements require a continuous surface.
        path = engine.grid.ray_cells(actor.position, area.center)
        if isinstance(spec["across"], dict):
            covered = {(c.x, c.y) for zone in zones.owned(engine, actor, "|".join(spec["across"]["owned"])) for c in zone.affected_cells}
            if actor.position.z or not set(path[1:]).issubset(covered):
                return False
        elif len(path) > 2 and (actor.position.z or not all(natural_ground(engine, actor.position.model_copy(update={"x": x, "y": y}),
                                                                        spec["across"]) for x, y in path)):
            return False
    if not spec.get("on_own") or area is None or area.center is None:
        return None

    return None if any((cell.x, cell.y) == (area.center.x, area.center.y) for zone in zones.owned(engine, actor, spec["on_own"])
                       for cell in zone.affected_cells) else False


def centred_on_remains(engine, actor, candidate, action):
    """An area printed as centred on a corpse or your servant (``area.on_remains``) is aimed only at such a square;
    "beside": at a free one next to it."""
    spec = ((getattr(action, "parameters", None) or {}).get("typed") or {}).get("area") or {}
    area = getattr(candidate, "area", None)
    if not spec.get("on_remains") or area is None or area.center is None:
        return None
    if spec["on_remains"] == "beside":
        at = (area.center.x, area.center.y, area.center.z)
        return None if at in beside_remains(engine, actor) and at not in engine._occupied_volumes_except(actor.entity_id) else False
    from .spatial_areas import actor_positions

    for other in engine.state.actors.values():
        servant = other.active and (other.summon or {}).get("owner") == actor.entity_id and other.summon.get("command_group") == "death"
        if (is_corpse(other) and not held_down(engine, other) or servant) and any((p.x, p.y) == (area.center.x, area.center.y) for p in actor_positions(engine, other)):
            return None
    return False
