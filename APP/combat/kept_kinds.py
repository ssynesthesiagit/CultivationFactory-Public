"""A pool whose units remember a damage type: Essence taken from fire is spent as fire.

The pool itself is an ordinary resource. The types wait on its holder as a condition, oldest first.

  keep_kind  {"resource_id": ..., "count": 1, "from": "damage" (what is being dealt) | "technique" (what the act named by
             ``source_id``, else the one in flight, can deal), "among": the types that can be kept, "or": the type when it deals none of them,
             "not_from_higher": types kept only from a source that is not above the user}: gains that many units. More than one
             type to keep is the holder's choice, and "from": "choice" lets them name any of "among". "as": {damage type or
             Aspect: the word or words it is kept as} in place of "among"; "from" may then be one such name ("$triggering_type"). "into": only remembered under that name, no unit gained.
  use_kept   {"resource_id": ..., "count": n | "all", "matching": true (the type being dealt), "into": name, "each": rows for every unit,
             "effects": rows for all of them}: takes the types of units a cost has paid for. In the rows "$kind" is the type of
             the unit, "$kinds" every type taken and "$different" how many different ones. ``into``: they wait under that name
             instead, for a later ``use_kept`` of it. "stays": one of the types is only named, not taken. "count": "paid":
             as many as the pool has just paid; "or": the type of a unit that has none.
"""
from __future__ import annotations

import json
from collections import Counter
from typing import Any

from .typed_executor import CONDITION_PREFIX, _run_effects_in_chain, _walk_rows, active, damage_choices, levels_below


def kept(engine: Any, actor: Any, pool: str) -> list[str]:
    held = active(engine, actor, "kept_" + pool.rsplit(".", 1)[-1])
    return list(held.data["kinds"]) if held else []


def _store(ctx: Any, pool: str, kinds: list[str]) -> None:
    name = pool.rsplit(".", 1)[-1]
    held = active(ctx.engine, ctx.actor, "kept_" + name)
    if not kinds:
        if held:
            ctx.engine._remove_condition_instance(ctx.actor, held.instance_id, ctx.source)
        return
    data = {"kinds": kinds, "label": f"{name.replace('_', ' ').title()}: "
            + ", ".join(f"{count} {kind.title()}" for kind, count in Counter(kinds).items())}
    if held:
        ctx.engine._update_condition_data(ctx.actor, held, data, ctx.source)
    else:
        ctx.engine._apply_condition(ctx.actor, CONDITION_PREFIX + "state.kept_" + name, ctx.source, ctx.actor.entity_id, expires_on=None,
                                    data=data, unavoidable=True)


def _ask(ctx: Any, kinds: list[str], count: int, prompt: str) -> list[str]:
    from .needle import CHOICE, ask, checkpoint_id

    options = [f"{kind}.{at}" for at, kind in enumerate(kinds)]
    picked = ask(ctx.engine, ctx.intent, checkpoint_id(ctx.engine, "KEPT_KIND", ctx.source), ctx.actor, CHOICE + "kept_kind", options,
                 labels={option: option.split(".")[0].title() for option in options}, minimum=count, maximum=count, default_count=count,
                 required=True, prompt=prompt, name=ctx.action.display_name)
    return [option.split(".")[0] for option in picked]


def keep(ctx: Any, row: dict[str, Any]) -> None:
    engine, pool = ctx.engine, row["resource_id"]
    words = row.get("as")
    among = [kind.upper() for kind in row.get("among") or ()]
    flight = getattr(engine, "_typed_pending_technique", None)
    if row["from"] == "choice":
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
    kind = _ask(ctx, kinds, 1, f"{ctx.action.display_name}: choose the damage type to keep.")[0] if len(kinds) > 1 else kinds[0]
    if row.get("into"):
        _store(ctx, row["into"], kept(engine, ctx.actor, row["into"]) + [kind])
        return
    before = ctx.actor.resources[pool]
    engine._gain_resource(ctx.actor, pool, row.get("count", 1), ctx.source)
    _store(ctx, pool, kept(engine, ctx.actor, pool) + [kind] * (ctx.actor.resources[pool] - before))


def use(ctx: Any, row: dict[str, Any]) -> None:
    pool = row["resource_id"]
    held = kept(ctx.engine, ctx.actor, pool)
    count = len(held) if row["count"] == "all" else len(held) - ctx.actor.resources[pool] if row["count"] == "paid" else min(row["count"], len(held))
    if row.get("stays"):
        spent = _ask(ctx, list(dict.fromkeys(held)), 1, f"{ctx.action.display_name}: choose a damage type.")
    elif row.get("matching"):
        spent = [str(ctx.engine._typed_pending_damage_type).upper()] * count
    elif len(set(held)) > 1 and count < len(held):
        spent = _ask(ctx, held, count, f"{ctx.action.display_name}: choose what to spend.")
    else:
        spent = held[:max(0, count)] or ([row["or"].upper()] if "or" in row else [])
    if not row.get("stays"):
        for kind in spent:
            if kind in held:
                held.remove(kind)
        _store(ctx, pool, held)
    if row.get("into"):
        _store(ctx, row["into"], spent)
    kinds = json.dumps([kind.lower() for kind in dict.fromkeys(spent)])
    for kind in spent:
        _run_effects_in_chain(ctx, json.loads(json.dumps(row.get("each") or []).replace("$kind", kind.lower())))
    text = json.dumps(row.get("effects") or []).replace('"$kinds"', kinds).replace('"$different"', str(len(set(spent))))
    _run_effects_in_chain(ctx, json.loads(text))
