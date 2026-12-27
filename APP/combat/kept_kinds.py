"""A pool whose units remember a damage type: Essence taken from fire is spent as fire.

The pool itself is an ordinary resource. The types wait on its holder as a condition, oldest first.

  keep_kind  {"resource_id": ..., "count": 1, "from": "damage" (what is being dealt) | "technique" (what the act named by
             ``source_id``, else the one in flight, can deal), "among": the types that can be kept, "or": the type when it deals none of them,
             "not_from_higher": types kept only from a source that is not above the user}: gains that many units. More than one
             type to keep is the holder's choice, and "from": "choice" lets them name any of "among". "as": {damage type or
             Aspect: the word or words it is kept as} in place of "among"; "from" may then be one such name ("$triggering_type"). "into": only remembered under that name, no unit gained.
             ``up_to`` declares up to that many already held types from the list; declining records none.
             ``among: aspects`` offers the user's playable Aspects, counting those of ``including`` techniques first.
             ``distinct_from`` marks a new member of that list; on reaching ``most`` it runs ``effects`` once.
  use_kept   {"resource_id": ..., "count": n | "all", "matching": true (the type being dealt), "into": name, "each": rows for every unit,
             "effects": rows for all of them}: takes the types of units a cost has paid for. In the rows "$kind" is the type of
             the unit, "$kinds" every type taken and "$different" how many different ones. ``into``: they wait under that name
             instead, for a later ``use_kept`` of it. "stays": one of the types is only named, not taken. "count": "paid":
             as many as the pool has just paid; "or": the type of a unit that has none.
             ``except_aspect`` skips that Aspect for ``each``; ``from: origin`` reads the acting origin's units; ``applies_to: target`` stores ``into`` on the target.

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


def store(engine: Any, actor: Any, pool: str, kinds: list[str], source: str) -> None:
    name = pool.rsplit(".", 1)[-1]
    held = active(engine, actor, "kept_" + name)
    if not kinds:
        if held:
            engine._remove_condition_instance(actor, held.instance_id, source)
        return
    data = {"kinds": kinds, "label": f"{name.replace('_', ' ').title()}: "
            + ", ".join(f"{count} {kind.title()}" for kind, count in Counter(kinds).items())}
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


def spent(engine: Any, actor: Any, pool: str, kind: str, source: str) -> None:
    """The units spent are gone: first those of the type used, then the oldest."""
    kinds = kept(engine, actor, pool)
    for _ in range(len(kinds) - actor.resources[pool]):
        kinds.remove(kind if kind in kinds else kinds[0])
    store(engine, actor, pool, kinds, source)


def _ask(ctx: Any, kinds: list[str], count: int, prompt: str) -> list[str]:
    from .needle import CHOICE, ask, checkpoint_id

    options = [f"{kind}.{at}" for at, kind in enumerate(kinds)]
    picked = ask(ctx.engine, ctx.intent, checkpoint_id(ctx.engine, "KEPT_KIND", ctx.source), ctx.actor, CHOICE + "kept_kind", options,
                 labels={option: option.split(".")[0].title() for option in options}, minimum=count, maximum=count, default_count=count,
                 required=True, prompt=prompt, name=ctx.action.display_name)
    return [option.split(".")[0] for option in picked]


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
            chosen = ask(engine, ctx.intent, checkpoint_id(engine, "KEPT_KIND", ctx.source), ctx.actor, CHOICE + "kept_kind", among,
                         labels={kind: kind.replace("_", " ").title() for kind in among}, maximum=ctx.formula(row["up_to"]) - len(fixed),
                         allow_decline=True, default="decline", prompt=row["prompt"], name=ctx.action.display_name)
            store(engine, ctx.actor, row["into"], fixed + chosen, ctx.source)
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
    if not kinds and row.get("or"):
        kinds = [row["or"].upper()]
    if not kinds:
        return
    kind = _ask(ctx, kinds, 1, f"{ctx.action.display_name}: choose what to keep.")[0] if len(kinds) > 1 else kinds[0]
    if row.get("into"):
        store(ctx.engine, ctx.actor, row["into"], kept(engine, ctx.actor, row["into"]) + [kind], ctx.source)
        return
    before = ctx.actor.resources[pool]
    engine._gain_resource(ctx.actor, pool, row.get("count", 1), ctx.source)
    store(ctx.engine, ctx.actor, pool, kept(engine, ctx.actor, pool) + [kind] * (ctx.actor.resources[pool] - before), ctx.source)


def use(ctx: Any, row: dict[str, Any]) -> None:
    """``among`` limits which units can pay, e.g. ["fire", "cold"]; ``distinct`` takes at most one of each kind."""
    pool = row["resource_id"]
    owner = ctx.actor
    if row.get("from") == "origin":
        from .action_geometry import record_for

        owner = ctx.engine.state.actors[record_for(ctx.engine, ctx.actor)["id"]]
    held = kept(ctx.engine, owner, pool)
    options = [kind for kind in held if kind.lower() in row["among"]] if row.get("among") else held
    if row.get("distinct"):
        options = list(dict.fromkeys(options))
    count = len(held) if row["count"] == "all" else len(held) - ctx.actor.resources[pool] if row["count"] == "paid" else min(row["count"], len(held))
    if row.get("except_aspect"):
        options = [kind for kind in options if kind != row["except_aspect"].split(".")[-1].upper()]
    if row.get("stays") and row["count"] != "all":
        taken = _ask(ctx, list(dict.fromkeys(options)), 1, f"{ctx.action.display_name}: choose a damage type.")
    elif row.get("matching"):
        taken = [str(ctx.engine._typed_pending_damage_type).upper()] * count
    elif len(set(options)) > 1 and count < len(options):
        taken = _ask(ctx, options, count, f"{ctx.action.display_name}: choose what to spend.")
    else:
        taken = options[:max(0, count)] or ([row["or"].upper()] if "or" in row else [])
    if not row.get("stays"):
        for kind in taken:
            if kind in held:
                held.remove(kind)
        store(ctx.engine, owner, pool, held, ctx.source)
    if row.get("into"):
        store(ctx.engine, ctx.target if row.get("applies_to") == "target" else ctx.actor, row["into"], taken, ctx.source)
    kinds = json.dumps([kind.lower() for kind in dict.fromkeys(taken)])
    for kind in taken:
        _run_effects_in_chain(ctx, json.loads(json.dumps(row.get("each") or []).replace("$kind", kind.lower())))
    text = json.dumps(row.get("effects") or []).replace('"$kinds"', kinds).replace('"$different"', str(len(set(taken))))
    _run_effects_in_chain(ctx, json.loads(text))
