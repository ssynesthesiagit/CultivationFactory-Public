"""Capacity eviction shared by typed creature marks and Thread object marks.

Each condition instance occupies one slot, even when multiple object connections
live on one bearer. Placement callers remove their refreshed instances first.
"""
from __future__ import annotations

import re
from dataclasses import replace
from typing import Any


def reserve_mark_slot(ctx, condition_ids, capacity):
    """End the oldest excess instances before adding one mark; no cap is inert.

    ``condition_ids`` is the caller's source-owned mark family. Exact-instance
    removal preserves newer marks of that family on the same bearer and journals
    the ordinary removal event for lifecycle subscribers and replay. An area marked
    by the same source also takes one slot, in order of creation.
    """
    from .effect_endings import may_change
    if not capacity:
        return True
    engine, source = ctx.engine, ctx.source
    placed = [(c.applied_sequence, bearer, c)
              for bearer in engine.state.actors.values()
              for c in bearer.conditions.values() if c.condition_id in condition_ids and not c.data.get("outside_limit")]
    placed.extend((int(zone.zone_id.rsplit(":", 1)[1]), None, zone) for zone in engine.state.zones.values()
                  if zone.active and (name := zone.trigger_profile.get("mark")) and _mark_id(name, zone.owner_id) in condition_ids)
    placed.sort(key=lambda row: row[0])
    excess = placed[:max(0, len(placed) - int(capacity) + 1)]
    if any(bearer is not None and not may_change(ctx, bearer, oldest) for _, bearer, oldest in excess):
        return False
    for _, bearer, oldest in excess:
        if bearer is None:
            from .zones import remove
            remove(engine, oldest, "REPLACED")
        else:
            engine._remove_condition_instance(bearer, oldest.instance_id, source)
    return True

# Generic mark-count caps: "a number of Faultline Marks equal to your Proficiency
# Bonus". block_mark reads the cap from the mark_caps block; this compile hook
# resolves "pb"/"key_mod" against the character's own numbers.

def _resolve(value: Any, numbers: dict[str, Any]) -> int:
    if isinstance(value, str):  # "pb", or a sum: "pb+key_mod"
        return sum(int(numbers.get(part, 0) or 0) for part in value.split("+"))
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _compile_block(block: str, spec: dict[str, Any], row: dict[str, Any], numbers: dict[str, Any]) -> list[dict[str, Any]] | None:
    if block != "mark_caps":
        return None
    caps, more = ({str(name).lower(): _resolve(value, numbers) for name, value in (spec.get(key) or {}).items()} for key in ("caps", "more"))
    grows, deepens = ({name.lower(): value for name, value in (spec.get(key) or {}).items()} for key in ("grows", "deepens"))
    if not caps and not more and not grows and not deepens:
        return None
    return [{**row, "caps": caps, "more": more, "grows": grows, "deepens": deepens, "while": spec.get("while"), "within_ft": spec.get("within_ft"), **({"keeps_compiling": True} if spec.get("keeps_compiling") else {})}]


def raised(engine: Any, owner: Any, subject: Any, name: str) -> int:
    """How much the owner's other abilities add to the limit on this mark on this creature (with ``within_ft``, only that near)."""
    from .typed_executor import active
    from .typed_reactions import _rows

    return sum((row.get("more") or {}).get(name.lower(), 0) for row in _rows(engine, owner.entity_id, "mark_caps")
               if (not row.get("while") or active(engine, owner, row["while"]))
               and (not row.get("within_ft") or engine._distance_actor_to_actor(owner, subject) <= row["within_ft"]))


def deepens(engine: Any, owner: Any, subject: Any, name: str) -> int | None:
    """``deepens`` of a mark_caps block, {<mark>: 3}: whatever places this mark of the owner on an enemy, they add up to that many."""
    from .relation_models import opposed
    from .typed_reactions import _rows

    return next((most for row in _rows(engine, owner.entity_id, "mark_caps") if (most := (row.get("deepens") or {}).get(name.lower()))),
                None) if opposed(owner, subject) else None


# Owner-selected replacement for marks explicitly opting into cap_replacement.
# Smoke Trace uses this native mark_apply adapter; other mark effects may opt in
# with cap_replacement='owner'. Expiry, cap numbers and ownership stay the typed
# executor's own inputs.

def choose_replacement(ctx, effect, subject, expires, data):
    if effect.get('cap_replacement') != 'owner':
        return None
    from .control_flow import CheckpointError
    from .typed_executor import mark_condition_id, mark_capacity, rules
    from .condition_requirements import remove_instance
    from .needle import ask, checkpoint_id

    name = str(effect['mark'])
    cid = mark_condition_id(name, ctx.actor.entity_id)
    family = next((members for key, members in (rules().get('mark_families') or {}).items()
                   if not key.startswith('_') and name.lower() in members), [name.lower()])
    family_ids = {mark_condition_id(member.title(), ctx.actor.entity_id) for member in family}
    cap = mark_capacity(ctx, name, subject)
    existing = [(holder, held) for holder in ctx.engine.state.actors.values()
                for held in holder.conditions.values() if held.condition_id in family_ids]
    same = [(holder, held) for holder, held in existing if holder.entity_id == subject.entity_id]
    # Refreshing an existing subject consumes no new capacity.
    if not same and cap is not None and len(existing) >= cap:
        needed = len(existing) - cap + 1
        options = [held.instance_id for holder, held in existing]
        selected = ask(ctx.engine, ctx.intent,
            checkpoint_id(ctx.engine, 'mark_cap_replacement', name, subject.entity_id),
            ctx.actor, 'choice:needle.mark_cap_replacement', options,
            labels={held.instance_id: f'End {name} on {holder.display_name}' for holder, held in existing},
            minimum=needed, maximum=needed, allow_decline=False, automatic=False, default='first',
            name=name, target_id=subject.entity_id,
            prompt=f'{name}: {ctx.action.display_name} places {name} on {subject.display_name}, '
                   f'but your limit is {cap}. Choose {needed} existing mark(s) to end. No extra action or resource cost.')
        if len(set(selected)) != needed or any(key not in options for key in selected):
            raise CheckpointError('Choose exactly the required number of existing marks to end')
        from .effect_endings import may_change
        if any(not may_change(ctx, holder, held) for holder, held in existing if held.instance_id in selected):
            return False
        for holder, held in existing:
            if held.instance_id in selected:
                remove_instance(ctx.engine, holder, held.instance_id, ctx.source)
    for holder, held in same:
        remove_instance(ctx.engine, holder, held.instance_id, ctx.source)
    ctx.engine._apply_condition(subject, cid, ctx.source, ctx.actor.entity_id, expires_on=expires, data=data)
    return True


# Shared counted marks: count and lifetime live together.
#
# A typed `mark` row that stacks says so in its own data: `"stacking"` is absent for an
# ordinary mark (placement refreshes it and spending removes it whole), or `"PB"` (or
# `{"cap": "PB", "shared": name}`), `"double_pb"`, `"pb+2"` or a number for a counted mark that keeps at most that many. The Bible
# print is the source: a mark that says "Maintain up to PB" or "gains one Token" stacks, an
# ordinary tag does not.
#
# Typed placement and consumption use default-inert mark_apply/mark_consume hooks.
# Real removal removes the count; refresh may add stacks and replace the deadline,
# while partial spending preserves the old deadline and save/concentration data.
# Legacy saves without count data read the old owner flag only while a mark exists.

def _stacking(effect: dict[str, Any]) -> Any:
    """The row's own stacking declaration: absent for an ordinary mark, else its cap."""
    return effect.get("stacking")


def _cap(numbers: dict[str, Any], stacking: Any) -> int | None:
    """Resolve a declared cap: a number, "PB" (the row's proficiency number), or what a form makes of that."""
    pb = int(numbers.get("pb") or 0)
    if str(stacking).startswith("pb+"):
        return pb + int(stacking[3:])
    return {"PB": pb, "double_pb": 2 * pb}.get(stacking) or int(stacking)


def _key(name: str, subject: Any) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    return f"_round_marks:{slug}:{subject.entity_id}"


def _mark_id(name: str, owner_id: str) -> str:
    from .typed_executor import mark_condition_id
    return mark_condition_id(name, owner_id)


def _mark(owner: Any, subject: Any, name: str) -> Any | None:
    return next((c for c in subject.conditions.values() if c.condition_id == _mark_id(name, owner.entity_id)), None) if subject else None


def contributors(engine, owner, subject, state, mark):
    """Other mark bearers bound by the same grant as this beneficiary."""
    from .typed_executor import PREFIX, bears_mark

    grants = {c.source_definition_id for c in subject.conditions.values()
              if c.source_actor_id == owner.entity_id and c.condition_id == PREFIX + state}
    return [other for other in engine.state.actors.values() if other.active and other is not subject
            and bears_mark(other, owner.entity_id, mark) and any(c.condition_id == PREFIX + state
            and c.source_actor_id == owner.entity_id and c.source_definition_id in grants for c in other.conditions.values())]


def paired(engine, owner, first, rule):
    """Marked opponents farther along this thrust; enough marks separately or in total."""
    from .relation_models import opposed
    from .typed_executor import in_area

    mark, reach = rule["mark"], rule["range_ft"]
    held = count(engine, owner, first, mark)
    start, aim = owner.position, first.position
    line = {"shape": "line", "size_ft": reach, "width_ft": 5}
    return [other for other in engine.state.actors.values() if held and other.active and opposed(owner, other)
            and engine._distance_actor_to_actor(owner, first) < engine._distance_actor_to_actor(owner, other) <= reach
            and in_area(engine, start, aim, other.position, line)
            and (more := count(engine, owner, other, mark)) and (held + more >= rule["total"] or min(held, more) >= rule["single"])]


def count(engine: Any, owner: Any, subject: Any, name: str) -> int:
    """How many of the owner's marks of this name it bears; the name of a shared pool counts every mark in that pool."""
    mark = _mark(owner, subject, name)
    if mark is None:
        return _pool(owner, subject, name) if subject else 0
    held = max(1, int((mark.data or {}).get("count") or owner.turn_flags.get(_key(name, subject)) or 1))
    return held - owner.turn_flags.get(f"unavailable:{name}:{subject.entity_id}", 0)


def _grown(engine: Any, owner: Any, name: str, number: int) -> dict[str, Any] | None:
    """What this many of the mark do to their bearer: ``grows`` of a mark_caps block, {<mark>: [[2, {"speed_delta": -10}], [4,
    {"rule": {...}}]]}, each step on top of the ones before. None when nothing makes this mark grow."""
    from .typed_reactions import _rows

    return grown([step for row in _rows(engine, owner.entity_id, "mark_caps") for step in (row.get("grows") or {}).get(name.lower(), ())], number)


def grown(steps: Any, number: int) -> dict[str, Any] | None:
    """[[least number, data], ...]: the data of every step reached, each on top of the ones before. None without steps."""
    if not steps:
        return None
    held: dict[str, Any] = {"rule": {}, "speed_delta": 0}
    for least, data in steps:
        if number >= least:
            held = {**held, **data, "rule": {**held["rule"], **data.get("rule", {})}, "speed_delta": held["speed_delta"] + data.get("speed_delta", 0)}
    return held


def _set(engine: Any, owner: Any, subject: Any, name: str, number: int, source: str,
         *, expires: str | None = None, data: dict[str, Any] | None = None) -> None:
    from .roll_modifiers import remove_instance

    old = _mark(owner, subject, name)
    lifetime = old.expires_on if old and (expires is None or old.expires_on == "UNTIL_REMOVED") else expires or "UNTIL_REMOVED"  # never shorter than it stood
    kept = {**(data if data is not None else (old.data or {}) if old else {}), **(_grown(engine, owner, name, number) or {})}
    rider = kept.pop("rider", None)
    if rider or old and old.data.get("riders"):
        previous = old.data.get("riders", []) if old else []
        kept["riders"] = ([*previous, rider][-number:] if expires else previous[:number])
    owner.turn_flags.pop(_key(name, subject), None)
    if number > 0:
        origin = source if expires is not None or old is None else old.source_definition_id
        engine._apply_condition(subject, _mark_id(name, owner.entity_id), origin, owner.entity_id, expires_on=lifetime,
                                data={**kept, "label": f"{number} {name}{'s' if number > 1 else ''} ({owner.display_name})", "count": number})
    if old is not None:  # the new number first: what lasts while it bears the mark never sees it without
        remove_instance(engine, subject, old.instance_id, source)


def add(engine: Any, owner: Any, subject: Any, name: str, number: int, source: str) -> None:
    if subject is not None and subject.active and number > 0:
        _set(engine, owner, subject, name, count(engine, owner, subject, name) + number, source)


def spend(engine: Any, owner: Any, subject: Any, name: str, source: str, number: int = 1) -> bool:
    held = count(engine, owner, subject, name)
    if held < number or number <= 0:
        return False
    if _mark(owner, subject, name) is None:  # a shared pool: whichever of its marks there are most of
        for _ in range(number):
            most = max(_pooled(owner, subject, name), key=lambda mark: mark.data["count"])
            _set(engine, owner, subject, most.data["mark"], most.data["count"] - 1, source)
        return True
    _set(engine, owner, subject, name, held - number + owner.turn_flags.get(f"unavailable:{name}:{subject.entity_id}", 0), source)
    return True


def move_marks(ctx, row):
    """Set aside up to a chosen number of a party's marks, or return all unspent marks on their original bearers."""
    from .save_context import pick

    engine, owner = ctx.engine, ctx.actor
    for bearer in [ctx.target] if row.get("most") else list(engine.state.actors.values()):
        number = count(engine, owner, bearer, row["mark"])
        if number and row.get("most"):
            amounts = [str(n) for n in range(min(number, row["most"]), 0, -1)]
            choice = pick(engine, owner, "set_aside", row["mark"], amounts, subject=bearer, preferred=amounts[:1])
            if not choice:
                return
            number = int(choice[0])
        if number and spend(engine, owner, bearer, row["mark"], ctx.source, number):
            add(engine, owner, bearer, row["into"], number, ctx.source)


def lift(ctx: Any, row: dict[str, Any], subjects: list[Any]) -> None:
    """Take a named mark off whoever placed it: "count" of them (one when it names none), or "all"."""
    name = str(row["mark"])
    for subject in subjects:
        left = None if row.get("all") else int(row.get("count") or 1)
        for owner in list(ctx.engine.state.actors.values()) if subject is not None else ():
            held = count(ctx.engine, owner, subject, name)
            taken = held if left is None else min(left, held)
            if taken:
                spend(ctx.engine, owner, subject, name, ctx.source, taken)
                left = None if left is None else left - taken


def _declared(stacking: Any) -> tuple[Any, str | None]:
    """A declared cap and the shared pool it counts toward. ``{"cap": ..., "shared": name}`` puts every mark of this
    owner that declares the same name in one pool (42_karma.md:21, "Maintain up to PB combined Imprints"); a plain
    cap (true, an integer, "PB") counts only its own mark."""
    if isinstance(stacking, dict):
        return stacking.get("cap"), str(stacking.get("shared") or "") or None
    return stacking, None


def _pooled(owner: Any, subject: Any, shared: str) -> list[Any]:
    return [c for c in subject.conditions.values() if str((c.data or {}).get("shared") or "").lower() == shared.lower() and c.data.get("owner") == owner.entity_id]


def _pool(owner: Any, subject: Any, shared: str, *, exclude: str = "") -> int:
    """How many of the owner's marks in the pool the subject holds, not counting the mark ``exclude``."""
    return sum(max(1, int(c.data.get("count") or 1)) for c in _pooled(owner, subject, shared) if c.condition_id != exclude)


def most(engine: Any, owner: Any, subject: Any, effect: dict[str, Any], numbers: dict[str, Any]) -> int:
    """How many marks of this row the creature can bear."""
    stacking, name = _stacking(effect), str(effect.get("mark") or "")
    if stacking is None:
        return deepens(engine, owner, subject, name) or 1
    cap = _cap(numbers, _declared(stacking)[0]) + raised(engine, owner, subject, name)
    # "most": one, and more with the talents that say so, up to this many
    return min(cap, int(stacking["most"])) if isinstance(stacking, dict) and stacking.get("most") else cap


def placed(ctx: Any, effect: dict[str, Any], subject: Any, expires: str, data: dict[str, Any] | None) -> bool | None:
    stacking = _stacking(effect)
    if stacking is None:
        return None
    name = str(effect.get("mark") or "")
    shared = _declared(stacking)[1]
    cap = most(ctx.engine, ctx.actor, subject, effect, ctx.numbers)
    # "count": 2 places two marks at once, "PB" that many, "pool_spent" a formula's, "max" every mark the maximum allows.
    placing = effect.get("count") or 1
    number = cap if placing == "max" else count(ctx.engine, ctx.actor, subject, name) + (_cap(ctx.numbers, placing) if placing == "PB" else ctx.formula(placing))
    if cap:
        number = min(number, cap)
    if effect.get("hidden"):
        data = {**(data or {}), "hidden": True}
    if effect.get("until_next_turn"):
        key = f"unavailable:{name}:{subject.entity_id}"
        available = count(ctx.engine, ctx.actor, subject, name)
        number = min(cap, number + ctx.actor.turn_flags.get(key, 0))
        ctx.actor.turn_flags[key] = number - available
    if shared is None:
        if rider := effect.get("rider"):
            data = {**(data or {}), "rider": ctx.damage_cache.get("picked_rider") if rider == "$picked" else rider}
        _set(ctx.engine, ctx.actor, subject, name, number, ctx.source, expires=expires, data=data)
        return True
    if cap:
        number = min(number, cap - _pool(ctx.actor, subject, shared, exclude=_mark_id(name, ctx.actor.entity_id)))
    # A full pool leaves the held mark as it is; True still answers the caller, so the mark is not placed as an ordinary one.
    if number > count(ctx.engine, ctx.actor, subject, name):
        _set(ctx.engine, ctx.actor, subject, name, number, ctx.source, expires=expires,
             data={**(data or {}), "shared": shared, "owner": ctx.actor.entity_id, "mark": name})
    return True


def _counted(owner: Any, subject: Any, name: str) -> bool:
    """Whether the mark on the subject is a counted one (placed with a stacking declaration)."""
    mark = _mark(owner, subject, name)
    return bool(_pooled(owner, subject, name)) if mark is None else ("count" in (mark.data or {}) or _key(name, subject) in owner.turn_flags)


def spent(ctx: Any, effect: dict[str, Any], subject: Any) -> bool | None:
    name = str(effect.get("mark") or "")
    if not _counted(ctx.actor, subject, name):
        return None
    if effect.get("remember"):
        held = _mark(ctx.actor, subject, name)
        if held and (riders := held.data.get("riders")):
            ctx.damage_cache["spent_rider"] = riders[-1]
    return spend(ctx.engine, ctx.actor, subject, name, ctx.source, max(1, int(effect.get("count") or 1)))


def _walk(rows: Any):
    """What an ability does to its own target: not what it does to others, or later when something happens."""
    for row in rows or []:
        if isinstance(row, dict) and row.get("type") not in ("on_event", "extra_targets"):
            yield row
            for key in ("on_hit", "on_miss", "on_fail", "on_success", "effects"):
                yield from _walk(row.get(key))


def _bearers(engine: Any, owner: Any, row: dict[str, Any]) -> list[tuple[Any, int]]:
    """Who near enough bears the mark, and how many ("spend Growth Marks within 60 feet")."""
    held = [(who, count(engine, owner, who, str(row["mark"]))) for who in engine.state.actors.values()
            if who.active and engine._distance_actor_to_actor(owner, who) <= row["within_ft"]]
    return [(who, number) for who, number in held if number]


def _free(engine: Any, owner: Any, row: dict[str, Any]) -> bool:
    """"free_once": a state that pays for one use in place of marks, and ends with it."""
    from .event_filters import _holds_state
    return bool(row.get("free_once")) and _holds_state(engine, owner, row["free_once"])


def payable(engine: Any, owner: Any, row: dict[str, Any]) -> bool:
    if _free(engine, owner, row):
        return True
    if row.get("applies_to") == "self":  # the user's own marks ("on a workpiece")
        return count(engine, owner, owner, str(row["mark"])) >= int(row.get("count") or 1)
    return sum(number for _, number in _bearers(engine, owner, row)) + owner.resources.get(row.get("or_resource"), 0) >= int(row.get("count") or 1)


def pay_from_anywhere(ctx: Any, row: dict[str, Any]) -> list[Any]:
    """Take the marks wherever they are, the target's first, the pool that stands in for them last. Returns who lost one."""
    if _free(ctx.engine, ctx.actor, row):
        from .typed_executor import PREFIX, remove_conditions, slug
        remove_conditions(ctx.engine, ctx.actor, None, ctx.actor.entity_id, PREFIX + slug(row["free_once"]))
        return []
    left, payers = int(row.get("count") or 1), []
    for who, number in sorted(_bearers(ctx.engine, ctx.actor, row), key=lambda pair: pair[0] is not ctx.target):
        if left and spend(ctx.engine, ctx.actor, who, str(row["mark"]), ctx.source, taken := min(left, number)):
            left -= taken
            payers.append(who)
    if left:
        ctx.engine._spend_resource(ctx.actor, row["or_resource"], left, ctx.source)
    return payers


def needs_enough(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    """An action whose own effect spends a mark is aimed only at a creature that holds it; of several marks one will do."""
    effects = ((getattr(action, "parameters", None) or {}).get("typed") or {}).get("effects") or []
    now = [r for r in effects if r.get("type") != "on_event"]  # what an event brings later is no part of this use
    laid = {r["mark"] for r in now if r.get("type") == "mark"}  # this use lays them itself
    rows = [r for r in _walk(now) if r.get("type") == "spend_mark" and not r.get("anyone") and r["mark"] not in laid]
    paid_here = [r for r in rows if r.get("within_ft") or r.get("applies_to") == "self"]
    if any(not payable(engine, actor, r) for r in paid_here):
        return False
    rows = [r for r in rows if r not in paid_here]
    target = engine.state.actors.get(next(iter(getattr(candidate, "target_ids", None) or ()), "")) if rows else None
    if target is None:
        return None
    def held(r):
        amount = count(engine, actor, target, r["mark"])
        for transfer in now:
            if transfer.get("type") == "move_marks" and transfer["into"] == r["mark"] and not transfer.get("most"):
                amount += count(engine, actor, target, transfer["mark"])
        if r.get("party") and amount:
            amount = 1 + len(contributors(engine, actor, target, r["party"], r["mark"]))
        return amount >= int(r.get("count") or 1)

    own = [r for r in rows if r in effects and r.get("applies_to") == "target"]
    several = [r for r in rows if r.get("all") or int(r.get("count") or 1) > 1]
    return None if (not own or any(map(held, own))) and all(map(held, several)) else False


def advance_mark(ctx, row):
    """A named mark remembers independent stages until it ends, even when their causes pass."""
    from .event_filters import _in_state
    from .typed_executor import run_effects
    engine, owner = ctx.engine, ctx.actor
    event = getattr(engine, "_event_told", {}) if row.get("type") == "advance_mark" else {}
    if row.get("borrow") == "target":
        row = {**row, "borrow": ctx.target.entity_id}
    for bearer in engine.state.actors.values():
        held = _mark(owner, bearer, row["mark"])
        if not held:
            continue
        here, kind = event.get("subject") is bearer, event.get("kind")
        data = {**held.data["placement"], **held.data}
        if row.get("release") or not bearer.current_hp or not owner.current_hp or _in_state(engine, owner, owner, "incapacitated"):
            engine._remove_condition_instance(bearer, held.instance_id, ctx.source)
            if not bearer.current_hp and owner.current_hp:
                if data.get("fall_from") and data["fall_from"] in str(event.get("source_id")):
                    run_effects(ctx, data["on_fall"])
                take_over(ctx, bearer, row, data)
            return
        gap = engine._distance_actor_to_actor(owner, bearer)
        fled = here and kind in ("moved", "teleported") and gap > data["gap"]
        opened = list(data["opened"])
        first = newly_opened(engine, owner, bearer, row, data, fled)
        opened.extend(s["label"] for s in first)
        if first or gap != data["gap"]:
            engine._update_condition_data(bearer, held, {**held.data, "gap": gap, "opened": opened,
                                          "label": row["mark"] + " · " + ", ".join(opened)}, ctx.source)
        act = replace(ctx, target=bearer, targets=[bearer])
        charged = here and event.get("actor") is owner and data.get("strike") and data["strike"] in str(event.get("source_id"))
        hit = here and kind == "creature_hit" and event["actor"] is owner
        if hit or fled or first and not charged or row.get("borrow") or row.get("offer"):
            trade = data.get("trade_stage") if charged and hit else None
            if trade and (owner.turn_flags.get("typed_once_turn:trade_stage") or not _in_state(engine, owner, bearer, trade["when"])):
                trade = None
            if trade:
                owner.turn_flags["typed_once_turn:trade_stage"] = True
            traded = offered_moves(act, data, opened, row, data.get("hit_options", ()) if charged and hit else (), trade)
            if trade and not traded:
                run_effects(act, trade["effects"])
        if (not event or any(s["label"] == data.get("share_stage") for s in first)) and data.get("share") and not data.get("solitary"):
            if not owner.turn_flags.get("typed_once_turn:share_mark"):
                owner.turn_flags["typed_once_turn:share_mark"] = True
                run_effects(act, [data["share"]])
        if fled:
            run_effects(act, data.get("on_flee", []))
        if first and len(opened) == len(data["stages"]):
            run_effects(act, data.get("on_full", []))
        return


def newly_opened(engine, owner, bearer, row, data, fled):
    from .event_filters import _in_state
    from .save_context import pick

    remaining = [s for s in data["stages"] if s["label"] not in data["opened"]]
    chosen = row.get("open")
    if chosen == "chosen" and remaining:
        selected = pick(engine, owner, "stage", data["menu"], [s["label"] for s in remaining], subject=bearer)
        if not selected:
            return []
        chosen = selected[0]
    return [s for s in remaining if s["label"] == chosen or
            (fled if s["opens"] == "fled" else _in_state(engine, owner, bearer, s["opens"]))]


def offered_moves(ctx, data, opened, row, additions=(), trade=None):
    from .effect_choose_from import picked_options
    from .typed_executor import run_effects
    from .stealth import sees
    actor = ctx.actor
    if row.get("borrow"):
        actor = ctx.engine._event_told["actor"] if row["borrow"] == "actor" else ctx.engine.state.actors[row["borrow"]]
    key = "typed_once_turn:stage"
    from .granted_movement import step_choices
    from .event_filters import _in_state

    act = replace(ctx, actor=actor)
    options = list(additions)
    paired = data.get("paired") and _in_state(ctx.engine, actor, actor, data["paired"])
    if (row.get("borrow") or not actor.turn_flags.get(key)) and ctx.engine._distance_actor_to_actor(actor, ctx.target) <= 60 and (
            sees(ctx.engine, actor, ctx.target) or data.get("sense") in opened):
        for stage in data["stages"]:
            option = {**stage, "rider": stage["label"] if paired else key}
            if stage["label"] not in opened:
                if not trade or stage["label"] != trade["stage"]:
                    continue
                option.update(label=trade["label"], traded=True)
            options.extend(step_choices(act, actor, option) if stage["effects"][0]["type"] == "rider_step" else [option])
    if not options:
        return
    count = len({o["rider"] for o in additions}) + (2 if paired else 1)
    selected = picked_options(act, {"name": data["menu"], "options": options, "allow_decline": True, "count": count})
    used = 0
    for choice in selected:
        if choice.get("opens"):
            if used >= (2 if paired else 1):
                continue
            used += 1
            if not row.get("borrow"):
                actor.turn_flags[key] = True
        run_effects(act, choice["effects"])
    return any(choice.get("traded") for choice in selected)


def take_over(ctx, bearer, row, data):
    from .extra_targets import _pick
    from .typed_executor import block_mark
    key = "typed_once_turn:replace_mark"
    if ctx.actor.turn_flags.get(key):
        return
    next_ones = _pick(ctx, {"who": "hostile", "count": 1, "range_ft": 60, "needs_target": ["kind living", "not down"],
                            "choice_name": data["replace_name"]}, [bearer])
    for other in next_ones:
        ctx.actor.turn_flags[key] = True
        act = replace(ctx, target=other, targets=[other])
        block_mark(act, data["placement"])
        if data.get("carry_stage"):
            pursue(act, {"label": data["carry_stage"], "effects": data["on_replace"], "stages": data["opened"], "mark": row["mark"]})


def pursue(ctx, row):
    from .reaction_moment import offer
    from .typed_reactions import spend_reaction
    from .typed_executor import run_effects
    actor, engine = ctx.actor, ctx.engine
    if row.get("cost") and actor.resources.get(row["pool"], 0) < row["cost"]:
        return
    costs = [{"resource_id": row["pool"], "amount": row["cost"]}] if row.get("cost") else []
    if chosen := offer(ctx, actor, "MARK_CARRIED_ON", choose={stage: stage for stage in row.get("stages") or [row["label"]]}, costs=costs):
        spend_reaction(engine, actor, {"feature_id": ctx.source})
        if row.get("cost"):
            engine._spend_resource(actor, row["pool"], row["cost"], ctx.source)
        if row.get("stages"):
            advance_mark(ctx, {"type": "advance_mark", "mark": row["mark"], "open": chosen})
        run_effects(ctx, row["effects"])


def extend_mark(ctx, row):
    """Give an owner's mark on this bearer a longer clock ("hours" or "minutes"), or none at all ("no_clock"), without placing it again."""
    from .typed_executor import clock_expiry

    held = _mark(ctx.actor, ctx.target, row['mark'])
    if held and held.expires_on != "UNTIL_REMOVED":
        unit = "hours" if row.get("hours") else "minutes"
        ctx.engine._update_condition_data(ctx.target, held, held.data, ctx.source, expires_on="UNTIL_REMOVED" if row.get("no_clock") else clock_expiry(
            ctx.engine, unit, row[unit], ctx.numbers))
