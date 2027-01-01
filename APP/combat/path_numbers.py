"""Owning-Path numbers for an explicitly multi-Path portable sheet.

"numbers_for_compile(info, path_id)" projects the compiled numbers a source's
own printed chassis uses when the sheet records that Path as its own row:
the row's effective CL (a suppressed Path borrows no other Path's chassis),
its key ability's modifier from the sheet's ability rows, and the Proficiency
Bonus, attack bonus and save DC those give.

A single-Path sheet without explicit rows keeps its ordinary compiled numbers,
so nothing changes for it. Both "compile_passives" and "compile_action" may
call this: their info mapping carries owner_sheet, numbers and the sheet's
ability rows. Two rows for one Path, or a non-integer effective CL, is a
malformed sheet rather than a silent fallback.
"""
from __future__ import annotations



"""Source-bound passive riders for Path, Subpath and Tradition features.

An owned mechanic's ``path_passive`` effect carries ``kind`` and its printed
parameters. compile_actions copies these into passive rows; absent typing is
inert. ``unarmed_types`` changes only unarmed attacks' weapon damage choices;
the executor already chooses a type separately for each strike.
``die_twice``: one die of an unarmed strike's damage is rolled twice each turn, the higher counts. ``guard_dice``: the dice
each point of Stamina Guard rolls (typed_reactions.soak_dice). ``less_healing``: healing from another creature is less by
``formula`` while the row's own limits hold.
``paid_hit`` offers a paid result after an unarmed hit, including save-result
menus. An option with ``strike_damage`` ("none" or "modifier") is chosen before the damage, and that is all the strike deals. Legacy ``gm_miss_charge`` and ``miss_charge`` rows retain the named pool;
Unbroken Bolt's native miss notification and shared round limit now live in
``unbroken_bolt.py``. Those old row kinds need no separate execution or GM notice.
Other defensive benefits remain automated. All resource and limit changes use
evented methods.
``path_results`` rows may carry ``name`` (the feature named in the prompt; the triggering action's name when absent) and
``prompt`` (a whole prompt, "{target}" replaced by the creature's name, for results chosen outside a hit).
``path_next_unarmed_damage`` records "your next unarmed strike
before the end of your next turn deals an additional <dice> <type>": the next
unarmed strike the owner resolves uses it up, and on a hit the target takes the
extra dice as its own packet right after the strike (the post-hit/pre-damage
packet seam is a lock-round item). Row: {"type": "path_next_unarmed_damage",
"dice": {"count": 4, "sides": 8}, "damage_type": "force"}; one record per
source, refreshed on reuse; it ends at the end of the owner's next turn.
"""


import copy
from typing import Any
from .read_queries import shared_query
from .effect_rows import walk_effects


BLOCK = "path_rider"
NEXT_SAVE = "condition:typed.path_next_save"
NEXT_UNARMED = "condition:typed.path_next_unarmed"
NEXT_UNARMED_DAMAGE = "condition:typed.path_next_unarmed_damage"


def _rows(engine, actor, kind):
    rows = getattr(engine, "typed_passive_rows", {}).get(actor.entity_id, ())
    return shared_query(engine, ("path_rider", actor.entity_id, kind),
                        lambda: [r for r in rows if r.get("block") == BLOCK and r.get("kind") == kind])


def _unarmed(typed):
    return any(row.get("type") == "attack" and row.get("attack_kind") == "unarmed"
               for row in walk_effects(typed.get("effects")))


def passive_marker(ctx: Any, row: dict[str, Any]) -> None:
    """Compile-time marker; it does not grant the passive again on activation."""


def compile_passives(info: dict[str, Any]) -> None:
    for mid in info["owned_ids"]:
        mech = info["mechanics"].get(mid) or {}
        for spec in mech.get("effects") or []:
            if spec.get("type") != "path_passive":
                continue
            row = {**copy.deepcopy(spec), "block": BLOCK, "feature_id": mid, "name": mech.get("name"),
                   "pb": info["pb"], "cl": info["numbers"].get("cl"), "save_dc": info["numbers"].get("save_dc")}
            if row.get("trained") and row.get("kind") == "check_charge":
                from .table_growth import training, granted_tool_keys
                row["trained"] = sorted(granted_tool_keys(training(info["owner_sheet"])))
            info["passives"].append(row)
            if spec.get("kind") == "unarmed_types":
                for action in info.get("actions") or []:
                    typed = (action.parameters or {}).get("typed") or {}
                    if not _unarmed(typed) or not typed.get("weapon"):
                        continue
                    # ``add``: the strike may also deal these types (Venom Furnace: "may deal Poison damage"), else they replace.
                    kinds = [str(kind).upper() for kind in spec["damage_types"]]
                    if spec.get("add"):
                        weapon = typed["weapon"]
                        kinds = list(dict.fromkeys([*(weapon.get("damage_types") or [weapon.get("damage_type") or "BLUDGEONING"]), *kinds]))
                    # Do not mutate a weapon or number dictionary shared by other actions.
                    action.parameters["typed"] = {**typed, "weapon": {**typed["weapon"], "damage_types": kinds}}


def less_healing(engine, actor, *, consume):
    """How much less another creature's healing gives this one while its row's limits hold.
    On a real heal, run ``before`` effects before testing those limits (a full pool, a state)."""
    from .event_filters import ready
    from .typed_amounts import formula_value

    rows = _rows(engine, actor, "less_healing")
    for row in rows:
        if consume and row.get("before"):
            from .typed_reactions import _run_generic_effects
            _run_generic_effects(engine, actor, actor, {**row, "numbers": row}, row["before"])
    return sum(formula_value(row["formula"], row)[0] for row in rows if "formula" in row and ready(engine, actor, row))


def drain_reduction(engine, actor, resource_id, drained):
    """How much of a hostile drain of this resource the creature keeps: each ability once a round, all of them together."""
    from .effect_eligibility import once_gate

    kept = 0
    for row in _rows(engine, actor, "drain_reduction"):
        key = f"once_per_round:drain.{row['feature_id']}"
        if row["resource_id"] == resource_id and not once_gate(engine, actor, key, "round"):
            once_gate(engine, actor, key, "round", spend=True)
            kept += row["times_pb"] * row["pb"]
    if kept:
        from .typed_reactions import on_own_event

        on_own_event(engine, actor, None, "drain_reduced")
    return min(drained, kept)


def before_damage(ctx, target, dice):
    """What an unarmed hit rolls after its paid options with ``strike_damage`` were offered: "none" (nothing at all) or
    "modifier" (the ability modifier alone). Such an option is chosen before the damage; paid_hit does the rest of it."""
    from .typed_executor import FlatAmount

    if not _unarmed(ctx.typed) or dice is None:
        return dice
    for row in _rows(ctx.engine, ctx.actor, "paid_hit"):
        if any(option.get("strike_damage") for option in row["options"]):
            picked = _ask_paid(ctx, target, row)
            ctx.damage_cache[f"_paid_hit:{row['feature_id']}"] = picked
            traded = next((option.get("strike_damage") for option in row["options"] if option["label"] == picked), None)
            if traded:
                return FlatAmount(ctx.numbers["key_mod"]) if traded == "modifier" else None
    return dice


def _ask_paid(ctx, target, row):
    """The option of a paid hit its owner picks and pays for, None when it is spent, unaffordable or passed."""
    from .alternative_payments import quote
    from .event_filters import _in_state
    from .needle import ask, checkpoint_id

    options = [option["label"] for option in row["options"] if not option.get("while") or _in_state(ctx.engine, ctx.actor, ctx.actor, option["while"])]
    if not options or _paid_already(ctx, row) or any(ctx.actor.resources.get(resource, 0) < amount for resource, amount in row.get("costs") or []):
        return None
    costs = row.get("costs") or []
    chosen = ask(ctx.engine, ctx.intent, checkpoint_id(ctx.engine, "path_hit", row["feature_id"], target.entity_id),
                 ctx.actor, f"choice:needle.path_hit.{row['feature_id']}", options,
                 allow_decline=True, target_id=target.entity_id,
                 prompt=f"{row['name']}: {ctx.action.display_name} hit {target.display_name}; use it{f' ({quote(costs)})' if costs else ''}?",
                 prompt_context={"cost": quote(costs)} if costs else None)
    if not chosen:
        return None
    for resource, amount in costs:
        ctx.engine._spend_resource(ctx.actor, resource, amount, row["feature_id"])
    flag = f"condition:typed.path_hit_limit.{row['feature_id']}"
    ctx.engine._remove_condition(ctx.actor, flag, row["feature_id"])
    ctx.engine._apply_condition(ctx.actor, flag, row["feature_id"], ctx.actor.entity_id, expires_on="UNTIL_REMOVED",
                                data={"stamp": _paid_stamp(ctx, row), "label": f"{row['name']}: used this turn"})
    return chosen[0]


def _paid_stamp(ctx, row):
    # "limit": "fight" (Soul Severance's "Once per scene"): one use a fight; otherwise once per turn.
    return "fight" if row.get("limit") == "fight" else f"{ctx.engine.state.round_number}:{ctx.engine.state.current_actor_id}"


def _paid_already(ctx, row):
    flag = f"condition:typed.path_hit_limit.{row['feature_id']}"
    return any(c.condition_id == flag and (c.data or {}).get("stamp") == _paid_stamp(ctx, row) for c in ctx.actor.conditions.values())


def paid_hit(ctx, target, kind):
    if kind != "unarmed":
        return
    from . import typed_executor

    for row in _rows(ctx.engine, ctx.actor, "paid_hit"):
        asked = f"_paid_hit:{row['feature_id']}"
        chosen = ctx.damage_cache.pop(asked) if asked in ctx.damage_cache else _ask_paid(ctx, target, row)
        if not chosen:
            continue
        sub = ctx.on_hit_context(target, action=ctx.action, typed={**ctx.typed, 'numbers': {**ctx.numbers, 'cl': row['cl'], 'pb': row['pb']}}, damage_cache={"strike_group": kind}, effect_source=f"passive:{row['feature_id']}")
        option = next(option for option in row["options"] if option["label"] == chosen)
        from .hold_position import grappled_by
        trade = option.get("strike_damage")
        newly = trade and target not in grappled_by(ctx.engine, ctx.actor)
        typed_executor.run_effects(sub, [*(row.get("effects") or []), *option["effects"]])
        if newly and target in grappled_by(ctx.engine, ctx.actor):
            ctx.damage_cache["_new_hold"] = trade


def die_twice(ctx, spec):
    """What a ``die_twice`` passive adds to an unarmed strike's damage: once per turn its first die is rolled again and the
    higher of the two counts."""
    from .effect_eligibility import once_gate

    if not _unarmed(ctx.typed) or not spec.count:
        return 0
    for row in _rows(ctx.engine, ctx.actor, "die_twice"):
        key = f"once_per_turn:die_twice.{row['feature_id']}"
        if once_gate(ctx.engine, ctx.actor, key, "turn"):
            continue
        once_gate(ctx.engine, ctx.actor, key, "turn", spend=True)
        first = ctx.engine.rolls[-1].dice[0]
        again = ctx.engine.roller.roll(type(spec)(count=1, sides=spec.sides, modifier=0), actor_id=ctx.actor.entity_id, reason=f"DAMAGE:{row['feature_id']}")
        ctx.engine._record_roll(again)
        if again.total == first:
            from .typed_reactions import on_own_event

            on_own_event(ctx.engine, ctx.actor, ctx.target, "rolled_doubles")
        return max(0, again.total - first)
    return 0


def immune(engine, actor, name):
    from .event_filters import _in_state

    return True if any(str(name).lower() in row.get("conditions", []) and (not row.get("self") or _in_state(engine, actor, actor, row["self"]))
                       for row in _rows(engine, actor, "condition_immunity")) else None


def condition_immunity_description(engine, target):
    """The condition immunities this character compiled from its own Path/Subpath/Tradition riders, as the
    Defences card names them.

    The same compiled rows condition_immune reads, read once and pure: the card has no condition to test, and
    these rows live under this plug-in's own ``path_rider`` block, so the sheet's condition-rule projection
    never sees them. A creature that compiled no such rider lists nothing."""
    described = []
    for row in _rows(engine, target, "condition_immunity"):
        conditions = [str(named) for named in row.get("conditions") or ()]
        if conditions:
            described.append({"feature_id": row.get("feature_id"), "conditions": conditions})
    return described or None


def save_mode(ctx, actor, ability, named):
    from .event_filters import _in_state

    if ctx is not None and any(set(row.get("against") or []) & set(named or [])
                               and (not row.get("self") or _in_state(ctx.engine, actor, actor, row["self"]))
                               and (not row.get("actor") or _in_state(ctx.engine, actor, ctx.actor, row["actor"]))
                               for row in _rows(ctx.engine, actor, "save_advantage")):
        return {"bonus": 0, "modes": ["ADVANTAGE"]}
    return None


def next_save(ctx, row):
    ctx.engine._remove_condition(ctx.actor, NEXT_SAVE, ctx.source)
    ctx.engine._apply_condition(ctx.actor, NEXT_SAVE, ctx.source, ctx.actor.entity_id,
                               expires_on=row["expires_on"], data={"bonus": int(ctx.numbers["pb"]),
                               "abilities": row["abilities"], "label": "Next STR/CON save: +Proficiency Bonus"})


def consume_next_save(ctx, actor, ability, named):
    if ctx is None:
        return None
    held = next((c for c in actor.conditions.values() if c.condition_id == NEXT_SAVE
                 and str(ability).upper() in (c.data or {}).get("abilities", [])), None)
    if held is None:
        return None
    remove_held(ctx.engine, actor, held)
    return {"bonus": int(held.data["bonus"]), "modes": []}


def prompt_text(row, target_name):
    """A row's prompt with its one ``{target}`` placeholder filled in.

    The prompt is reviewed data, not a format string: ``str.format`` reads any other
    braced text as a field name and raises ``KeyError``. Only ``{target}`` is
    substituted; other braces stay exactly as printed/reviewed.
    """
    return str(row.get("prompt") or "").replace("{target}", target_name)


def choose_results(ctx, row):
    """A save-result menu is asked after the save, with the printed count.

    The row is typed data (``family``, ``prompt``, labelled ``options`` with
    their effects); nothing here is keyed on an ability. Used by every
    ``path_results`` row in the authority (Sword Saint's reach save,
    Heaven-Breaking Knuckle, Golden Aura). The prompt text is the row's own,
    with only ``{target}`` filled in (``prompt_text``); a promptless row
    falls back to the row name or the triggering action's name.
    """
    from .needle import ask, checkpoint_id
    from . import typed_executor

    if ctx.target is None:
        return
    options = copy.deepcopy(row["options"])
    selected = ask(ctx.engine, ctx.intent, checkpoint_id(ctx.engine, "path_results", row["family"], ctx.target.entity_id),
                   ctx.actor, f"choice:needle.path_results.{row['family']}", [o["label"] for o in options],
                   minimum=int(row["count"]), maximum=int(row["count"]), target_id=ctx.target.entity_id,
                   prompt=prompt_text(row, ctx.target.display_name) or
                          f"{row.get('name') or ctx.action.display_name}: choose {int(row['count'])} "
                          f"{'results' if int(row['count']) != 1 else 'result'} for {ctx.target.display_name}.")
    for option in options:
        if option["label"] in selected:
            typed_executor.run_effects(ctx, option["effects"])


def unarmed_advantage(ctx, row):
    ctx.engine._remove_condition(ctx.actor, NEXT_UNARMED, ctx.source)
    ctx.engine._apply_condition(ctx.actor, NEXT_UNARMED, ctx.source, ctx.actor.entity_id,
                               expires_on=f"END_OF_SOURCE_TURN_AT:{int(ctx.actor.turns_started) + 1}",
                               data={"label": "Next unarmed strike: Advantage"})


def consume_unarmed_advantage(ctx, target):
    held = next((c for c in ctx.actor.conditions.values() if c.condition_id == NEXT_UNARMED), None)
    if _unarmed(ctx.typed) and held is not None:
        remove_held(ctx.engine, ctx.actor, held)
        return "ADVANTAGE"
    return None


def remove_held(engine, actor, condition):
    """Consume exactly the selected stored bonus, regardless of the triggering source."""
    del actor.conditions[condition.instance_id]
    engine._append_event("CONDITION_REMOVED", condition.source_definition_id, actor_id=actor.entity_id,
        target_ids=(actor.entity_id,), payload={"condition_id": condition.condition_id, "instance_id": condition.instance_id})
def next_unarmed_damage(ctx, row):
    for held in [c for c in ctx.actor.conditions.values() if c.condition_id == NEXT_UNARMED_DAMAGE and c.source_definition_id == ctx.source]:
        remove_held(ctx.engine, ctx.actor, held)
    dice = {"count": int(row["dice"]["count"]), "sides": int(row["dice"]["sides"])}
    kind = str(row["damage_type"]).lower()
    ctx.engine._apply_condition(ctx.actor, NEXT_UNARMED_DAMAGE, ctx.source, ctx.actor.entity_id,
                               expires_on=f"END_OF_SOURCE_TURN_AT:{int(ctx.actor.turns_started) + 1}",
                               data={"dice": dice, "damage_type": kind,
                                     "label": f"Next unarmed strike: +{dice['count']}d{dice['sides']} {kind.title()} on a hit"})


def consume_unarmed_damage(ctx, target, hit, attack_effect):
    held = next((c for c in ctx.actor.conditions.values() if c.condition_id == NEXT_UNARMED_DAMAGE), None)
    if held is None or not ((attack_effect or {}).get("attack_kind") == "unarmed" or ".natural." in ctx.source):
        return
    from . import typed_executor

    remove_held(ctx.engine, ctx.actor, held)
    if not hit or target is None or not target.active:
        return
    data = held.data or {}
    sub = ctx.on_hit_context(target, action=ctx.action, typed=ctx.typed, damage_cache={})
    typed_executor.run_effects(sub, [{"type": "extra_damage", "on_hit_bonus": None, "applies_to": "target", "dice": dict(data["dice"]),
                                      "damage_types": [data["damage_type"]], "evidence": data.get("label", "")}])


def long_way(engine, caster, target):
    from .formation_laws import crossed

    return "ADVANTAGE" if caster is not None and crossed(engine, caster, target) else None


def native_passive_save_mode(engine, actor, ability, dc, source_id, roll_context):
    """Retained hazard scopes also apply to native/repeat saves.

    Explicit consequence tags count; source names and existing conditions do not.
    """
    named = set((roll_context or {}).get("named") or ())
    from .event_filters import _in_state
    return "ADVANTAGE" if any(named.intersection(row.get("against") or ())
                               and (not row.get("actor") or _in_state(engine, actor, engine.state.actors.get(source_id), row["actor"]))
                               for row in _rows(engine, actor, "save_advantage")) else long_way(
        engine, engine.state.actors.get((roll_context or {}).get("source_actor_id")), actor) if engine.state.zones else None
