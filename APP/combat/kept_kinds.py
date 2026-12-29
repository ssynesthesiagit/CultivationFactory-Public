"""A pool whose units remember a damage type: Essence taken from fire is spent as fire.

The pool itself is an ordinary resource. The types wait on its holder as a condition, oldest first.

  keep_kind  {"resource_id": ..., "count": 1, "from": "damage" (what is being dealt) | "technique" (what the act named by
             ``source_id``, else the one in flight, can deal), "among": the types that can be kept, "or": the type when it deals none of them,
             "not_from_higher": types kept only from a source that is not above the user}: gains that many units. More than one
             type to keep is the holder's choice, and "from": "choice" lets them name any of "among". "as": {damage type or
             Aspect: the word or words it is kept as} in place of "among"; "from" may then be one such name ("$triggering_type"). "into": only remembered under that name, no unit gained.
             "traits": keep one shape or secondary effect instead of a damage type; use_kept with stays applies it to the current activation.
             ``up_to`` declares up to that many already held types from the list; declining records none.
             ``among: aspects`` offers the user's playable Aspects, counting those of ``including`` techniques first.
             ``distinct_from`` marks a new member of that list; on reaching ``most`` it runs ``effects`` once.
  use_kept   {"resource_id": ..., "count": n | "all", "matching": true (the type being dealt), "into": name, "each": rows for every unit,
             "effects": rows for all of them}: takes the types of units a cost has paid for. In the rows "$kind" is the type of
             the unit, "$kinds" every type taken and "$different" how many different ones. ``into``: they wait under that name
             instead, for a later ``use_kept`` of it. "stays": one of the types is only named, not taken. "count": "paid":
             as many as the pool has just paid; "or": the type of a unit that has none.
             ``second_aim_at``: with this many different types, include the area in one more direction.
             ``except_aspect`` skips that Aspect for ``each``; ``from: origin`` or ``target`` reads that creature’s units; ``applies_to: target`` stores ``into`` on the target.

A damage row with ``damage_types_from``: the pool's id may have the types of the units just spent, and the type chosen is the one
they take with them. ``alike``: every unit spent was of that one type.
"""
from __future__ import annotations

import json
from collections import Counter
from typing import Any

from .typed_executor import CONDITION_PREFIX, _run_effects_in_chain, _walk_rows, active, damage_choices, levels_below


def kept(engine: Any, actor: Any, pool: str) -> list[str]:
    held = active(engine, actor, "kept_" + pool.rsplit(".", 1)[-1])
    return list(held.data["kinds"]) if held else []


def store(engine: Any, actor: Any, pool: str, kinds: list[str], source: str, *, trait=None, owners=None, patterns=None) -> None:
    name = pool.rsplit(".", 1)[-1]
    held = active(engine, actor, "kept_" + name)
    if not kinds:
        if held:
            engine._remove_condition_instance(actor, held.instance_id, source)
        return
    data = {"kinds": kinds}
    if owners:
        if held:
            data.update(held.data, kinds=kinds)
        data["owners"] = owners
    if patterns:
        data["patterns"] = {kind: patterns[kind] for kind in kinds if kind in patterns}
    if trait:
        data["trait"] = trait
        what = "shape" if "shape" in trait else "effect"
        data["label"] = f"Copied {what}: {kinds[0].title()}"
    else:
        units = ", ".join(f"{count} {kind.title()}" for kind, count in Counter(kinds).items())
        data["label"] = f"{name.replace('_', ' ').title()}: {units}"
    if held:
        engine._update_condition_data(actor, held, data, source)
    else:
        engine._apply_condition(actor, CONDITION_PREFIX + "state.kept_" + name, source, actor.entity_id, expires_on=None,
                                data=data, unavoidable=True)


def offered(engine: Any, actor: Any, effect: dict[str, Any]) -> dict[str, Any]:
    """The damage effect with the types the units just spent allow."""
    pool = effect["damage_types_from"]
    counts = Counter(kept(engine, actor, pool))
    least = sum(counts.values()) - actor.resources[pool] if effect.get("alike") else 1
    return {**effect, "damage_types": [kind for kind, count in counts.items() if count >= least] or effect["damage_types"]}


def spent(engine: Any, actor: Any, pool: str, kind: str, source: str, *, record=None) -> None:
    """The units spent are gone: first those of the type used, then the oldest."""
    kinds = kept(engine, actor, pool)
    for _ in range(len(kinds) - actor.resources[pool]):
        unit = kind if kind in kinds else kinds[0]
        kinds.remove(unit)
        if record is not None:
            record.append(unit)
    store(engine, actor, pool, kinds, source)


def _ask(ctx: Any, kinds: list[str], count: int, prompt: str) -> list[str]:
    from .needle import CHOICE, ask, checkpoint_id

    options = [f"{kind}.{at}" for at, kind in enumerate(kinds)]
    picked = ask(ctx.engine, ctx.intent, checkpoint_id(ctx.engine, "KEPT_KIND", ctx.source), ctx.actor, CHOICE + "kept_kind", options,
                 labels={option: option.split(".")[0].title() for option in options}, minimum=count, maximum=count, default_count=count,
                 required=True, prompt=prompt, name=ctx.action.display_name)
    return [option.split(".")[0] for option in picked]


def traits(typed):
    """Reproducible parts of a technique, without its costs, other effects or authority."""
    area, choices = typed.get("area") or {}, {}
    if area.get("shape") in ("sphere", "cylinder", "cube", "square", "line", "cone", "emanation"):
        choices[area["shape"]] = {"shape": area["shape"]}
    for row in _walk_rows(typed.get("effects")):
        kind, condition = row.get("type"), row.get("condition")
        if kind == "reaction_denied" or kind == "condition" and condition in ("prone", "grappled", "restrained"):
            choices[condition or "no reactions"] = {k: row[k] for k in ("type", "condition", "duration", "against") if k in row}
        if kind == "forced_movement" and row.get("direction") in (None, "away", "toward", "away_center", "toward_center") and row.get("distance_ft"):
            pull = row.get("direction") in ("toward", "toward_center")
            choices["pull" if pull else "push"] = {"type": kind, "distance_ft": row["distance_ft"], "direction": "toward" if pull else "away"}
    return choices


def keep(ctx: Any, row: dict[str, Any]) -> None:
    engine, pool = ctx.engine, row["resource_id"]
    if collection := row.get("distinct_from"):
        kind = row["from"].rsplit(".", 1)[-1].upper()
        marked = kept(engine, ctx.actor, pool)
        if kind in kept(engine, ctx.actor, collection) and kind not in marked and len(marked) < row["most"]:
            marked.append(kind)
            store(engine, ctx.actor, pool, marked, ctx.source)
            if len(marked) == row["most"]:
                _run_effects_in_chain(ctx, row["effects"])
        return
    words = row.get("as")
    among = [kind.upper() for kind in row.get("among") or ()] if row.get("among") != "aspects" else []
    flight = getattr(engine, "_typed_pending_technique", None)
    if row["from"] == "choice":
        if row.get("up_to"):
            from .needle import CHOICE, ask, checkpoint_id

            fixed = []
            if row.get("among") == "aspects":
                aspects = {typed.get("option_of") or typed["source"]: typed["aspect"].split(".")[-1].upper()
                           for key in ctx.actor.action_ids if (typed := engine.action_catalog[key].parameters.get("typed"))
                           and str(typed.get("aspect")).startswith("tianxia.aspect.")}
                fixed = list(dict.fromkeys(aspects[key] for key in row["including"] if key in aspects))
                among = sorted(set(aspects.values()) - set(fixed))
            patterns = {key.upper(): value for key, value in row.get("patterns", {}).items()}
            among.extend(patterns)
            chosen = ask(engine, ctx.intent, checkpoint_id(engine, "KEPT_KIND", ctx.source), ctx.actor, CHOICE + "kept_kind", among,
                         labels={kind: kind.replace("_", " ").title() for kind in among}, maximum=ctx.formula(row["up_to"]) - len(fixed),
                         allow_decline=True, default="decline", prompt=row["prompt"], name=ctx.action.display_name)
            store(engine, ctx.actor, row["into"], fixed + chosen, ctx.source, patterns=patterns)
            return
        kinds = among
    elif words and row["from"] not in ("damage", "technique"):
        kinds = [row["from"]]  # "$triggering_type"
    elif row["from"] == "damage":
        kinds = [str(engine._typed_pending_damage_type).upper()]
    else:
        typed = engine.action_catalog[row["source_id"]].parameters["typed"] if row.get("source_id") else flight["context"].typed if flight else {}
        kinds = list(dict.fromkeys(kind for effect in _walk_rows(typed.get("effects")) if effect.get("type") in ("damage", "extra_damage", "attack")
                                   for kind in damage_choices(effect)))
    if words:
        named = [str(flight["context"].typed.get("aspect") or "").rsplit(".", 1)[-1]] if flight else []
        kinds = list(dict.fromkeys(word.upper() for kind in [*kinds, *named] for word in words.get(kind.lower(), ())))
        among = kinds
    higher = ctx.target is not None and levels_below(ctx, ctx.target) < 0
    kinds = [kind for kind in kinds if kind in among and not (higher and kind.lower() in row.get("not_from_higher", ()))]
    if row.get("traits"):
        choices = traits(typed)
        kinds.extend(choices)
    if not kinds and row.get("or"):
        kinds = [row["or"].upper()]
    if not kinds:
        return
    kind = _ask(ctx, kinds, 1, f"{ctx.action.display_name}: choose what to keep.")[0] if len(kinds) > 1 else kinds[0]
    if row.get("traits"):
        return store(engine, ctx.actor, row["into"], [kind], ctx.source, trait=choices.get(kind))
    if row.get("into"):
        store(ctx.engine, ctx.actor, row["into"], kept(engine, ctx.actor, row["into"]) + [kind], ctx.source)
        return
    before = ctx.actor.resources[pool]
    engine._gain_resource(ctx.actor, pool, row.get("count", 1), ctx.source)
    gained = ctx.actor.resources[pool] - before
    owners = None
    if row.get("remember_owner"):
        entry = active(engine, ctx.actor, "kept_" + pool.rsplit(".", 1)[-1])
        owners = (entry.data["owners"] if entry else []) + [ctx.target.entity_id] * gained
    store(engine, ctx.actor, pool, kept(engine, ctx.actor, pool) + [kind] * gained, ctx.source, owners=owners)


def use(ctx: Any, row: dict[str, Any]) -> None:
    """``among`` limits which units can pay, e.g. ["fire", "cold"]; ``distinct`` takes at most one of each kind."""
    if row.get("secondary"):
        flight = ctx.engine._typed_pending_technique["context"]
        flight.damage_cache.setdefault("_secondary", []).append(({**row["secondary"], "applies_to": "target"}, {}))
        return
    pool = row["resource_id"]
    owner = ctx.target if row.get("from") == "target" else ctx.actor
    if row.get("from") == "origin":
        from .action_geometry import record_for

        owner = ctx.engine.state.actors[record_for(ctx.engine, ctx.actor)["id"]]
    entry = active(ctx.engine, owner, "kept_" + pool.rsplit(".", 1)[-1])
    trait = entry and entry.data.get("trait")
    if row.get("stays") and trait and not row.get("into"):
        if trait.get("applies_to") == "self":
            return _run_effects_in_chain(ctx, [trait])
        from .typed_executor import _area_targets, area_cells, point, save_context
        from .movement_costs import DIRECTIONS

        flight = ctx.engine._typed_pending_technique["context"]
        if "shape" not in trait:
            flight.damage_cache.setdefault("_secondary", []).append(({**trait, "applies_to": "target"}, {}))
            return
        typed, shape = flight.typed, trait["shape"]
        area, origin = typed["area"], point(ctx.engine, flight.actor)
        aim = flight.damage_cache.get("_checkpoint_aim") or origin
        radial = ("sphere", "cylinder", "emanation")
        size = area["size_ft"] * (2 if area["shape"] in radial else 1) // (2 if shape in radial else 1)  # as wide as before, no wider
        typed["area"] = area = {**area, "shape": shape, "size_ft": size}
        if shape in ("line", "cone") and aim == origin:
            direction, = save_context.pick(ctx.engine, ctx.actor, "direction", shape.title(), list(DIRECTIONS), subject=ctx.actor, optional=False)
            dx, dy = DIRECTIONS[direction]
            aim = origin.model_copy(update={"x": origin.x + dx, "y": origin.y + dy})
        typed.pop("_area_centre", None)
        typed.pop("_area_aim", None)
        typed["_area_aim" if shape in ("line", "cone") else "_area_centre"] = (aim.x, aim.y)
        if typed.get("zone_spec"):
            typed["zone_spec"] = {**typed["zone_spec"], "shape": shape, "size_ft": size, "cells": area_cells(ctx.engine, origin, aim, area)}
        flight.targets[:] = _area_targets(ctx.engine, flight.actor, aim, area, typed=typed)
        if typed.get("requires_hearing"):
            from .speech import can_hear_from
            flight.targets[:] = [t for t in flight.targets if can_hear_from(ctx.engine, flight.actor, t, flight.source)]
        flight.target = flight.targets[0] if len(flight.targets) == 1 else None
        return
    held = row["paid_kinds"] if "paid_kinds" in row else kept(ctx.engine, owner, pool)
    options = [kind for kind in held if kind.lower() in row["among"]] if row.get("among") else held
    owners = list(entry.data.get("owners", [])) if entry else []
    if row.get("original"):
        options = [k for k, who in zip(held, owners) if who == ctx.target.entity_id]
    if row.get("distinct"):
        options = list(dict.fromkeys(options))
    count = len(held) if row["count"] == "all" else len(held) - owner.resources[pool] if row["count"] == "paid" else min(row["count"], len(held))
    if row.get("except_aspect"):
        options = [kind for kind in options if kind != row["except_aspect"].split(".")[-1].upper()]
    if row.get("stays") and row["count"] != "all":
        taken = _ask(ctx, list(dict.fromkeys(options)), 1, f"{ctx.action.display_name}: choose what to use.")
    elif row.get("matching"):
        taken = [str(ctx.engine._typed_pending_damage_type).upper()] * count
    elif len(set(options)) > 1 and count < len(options):
        taken = _ask(ctx, options, count, f"{ctx.action.display_name}: choose what to spend.")
    else:
        taken = options[:max(0, count)] or ([row["or"].upper()] if "or" in row else [])
    if not row.get("stays") and "paid_kinds" not in row:
        for kind in taken:
            if kind in held:
                index = next(i for i, k in enumerate(held) if k == kind and (not row.get("original") or owners[i] == ctx.target.entity_id))
                held.pop(index)
                if owners:
                    original = ctx.engine.state.actors[owners.pop(index)]
                    law = entry.data.get("display", {}).get(kind)
                    if law and (grant := active(ctx.engine, owner, law)):
                        ctx.engine._remove_condition_instance(owner, grant.instance_id, ctx.source)
                        _run_effects_in_chain(ctx.on_hit_context(original), entry.data["on_spend"])
        store(ctx.engine, owner, pool, held, ctx.source, owners=owners)
    if row.get("into"):
        holder = ctx.target if row.get("applies_to") == "target" else ctx.actor
        prior = kept(ctx.engine, holder, row["into"]) if row.get("append") else []
        if entry and len(taken) == 1:
            trait = entry.data.get("patterns", {}).get(taken[0], trait)
        store(ctx.engine, holder, row["into"], prior + taken, ctx.source, trait=trait)
    if row.get("second_aim_at") and len(set(taken)) >= row["second_aim_at"]:
        from .typed_executor import _area_targets, save_context

        engine, area = ctx.engine, ctx.typed["area"]
        aims = {other.entity_id: other for other in engine.state.actors.values()
                if other.active and other.team_id != ctx.actor.team_id and other not in ctx.targets}
        if aims and (chosen := save_context.pick(engine, ctx.actor, "choice:second_aim", ctx.action.display_name,
                                                list(aims), subject=ctx.actor, preferred=list(aims)[:1],
                                                labels={key: other.display_name for key, other in aims.items()},
                                                prompt="Aim in another direction?")):
            others = _area_targets(engine, ctx.actor, aims[chosen[0]].position, area, typed=ctx.typed)
            ctx.targets.extend(other for other in others if other not in ctx.targets)
            ctx.target = ctx.targets[0] if len(ctx.targets) == 1 else None
    kinds = json.dumps([kind.lower() for kind in dict.fromkeys(taken)])
    for kind in taken:
        _run_effects_in_chain(ctx, json.loads(json.dumps(row.get("each") or []).replace("$kind", kind.lower())))
    text = json.dumps(row.get("effects") or []).replace('"$kinds"', kinds).replace('"$different"', str(len(set(taken))))
    _run_effects_in_chain(ctx, json.loads(text))
