"""One post-resolution effect choice (choose_from) and its live-state menu (live_options).

effect_kinds maps the ``choose_effects`` row kind here. The chooser is asked through the same choice transport as any other
choice (needle.ask), and the options come from the static rows or from the affected creature's live state.
"""
from __future__ import annotations

import json
from itertools import permutations
from dataclasses import replace
from typing import Any
from . import traps
from .borrowed_abilities import techniques
from .chosen_system import _choices
from .effect_endings import remove_instance, _FILTER_KEYS, eligibility, found
from .paid_relocation import paid
from .read_queries import shared_query
from .space import point
from .summons import nearest
from .theft import reachable
from .typed_executor import active, run_effects, bears_mark, pool_of, resolve_disarm_weapon, state_holds
from .zones import owned


def choose_from(ctx: Any, spec: dict[str, Any], *, replacement=None) -> None:
    """Ask (picked_options), then run what was picked. ``both_ends`` offers effects on the target
    and its chosen option’s ``connection``: summoner, tied, source of a removed condition,
    recipients of ended concentration, or target alone when the other end is not a creature."""

    if ctx.target is None and ctx.targets and spec.get("applies_to") != "self":  # an effect on several creatures: one choice for each
        for subject in ctx.targets:
            choose_from(replace(ctx, targets=[subject], target=subject), spec)
        return
    if spec.get("choose_ally_ft"):
        from .save_context import pick_creature
        answered = ctx.damage_cache.setdefault("answered", []) if spec.get("different_ally") else []
        ally = pick_creature(ctx, "respond", spec["choose_ally_ft"], hearing=True, exclude=answered)
        if not ally:
            return
        answered.append(ally.entity_id)
        if spec.get("remember_ally"):
            ctx.damage_cache[spec["remember_ally"]] = ally.entity_id
        ctx = replace(ctx, target=ally, targets=[ally])
    once = ("chosen", ctx.source, spec.get("name")) if spec.get("limit") == "activation" else None  # one target of the whole use
    if once in ctx.damage_cache:
        return
    if spec.get("after_return") and ctx.damage_cache.get("retraced"):
        replacement = spec["options"]
    picked = replacement or picked_options(ctx, spec)
    if picked and spec.get("clear_first"):  # replace the old set once, not once per new choice
        run_effects(ctx, [{"type": "remove_condition", "applies_to": "self", "condition": name} for name in spec["clear_first"]])
    if picked and (display := spec.get("display_from")):
        from . import save_context, typed_executor
        entry = typed_executor.active(ctx.engine, ctx.actor, "kept_" + display["pool"])
        if entry:
            kinds = entry.data["kinds"]
            choices = {o["label"]: o for o in spec["options"] if o not in picked and o["unit"] in kinds}
            shown = save_context.pick(ctx.engine, ctx.actor, "display", spec["name"], list(choices), subject=ctx.actor,
                                      maximum=display["count"], preferred=list(choices)[:display["count"]]) if choices else []
            receipts = {}
            for label in shown:
                option = choices[label]
                picked.append(option)
                receipts[option["unit"]] = option["effects"][0]["name"]
            ctx.engine._update_condition_data(ctx.actor, entry, {**entry.data, "display": receipts, "on_spend": display["effects"]}, ctx.source)
    if picked and spec.get("inscribe"):
        from .object_interaction import _newest_zone
        from .state_events import record_zone_update
        zone = _newest_zone(ctx.engine, ctx.source, ctx.actor.entity_id)
        zone.trigger_profile = {**zone.trigger_profile, "installed": [option["label"] for option in picked]}
        record_zone_update(ctx.engine, zone)
    if picked and spec.get("minutes_by_label") and not replacement:
        from .concentration import limit_duration

        limits = spec["minutes_by_label"]
        minutes = min(limits.get(row["label"], limits["*"]) for row in picked)
        limit_duration(replace(ctx, typed={**ctx.typed, "duration": {"kind": "minutes", "amount": minutes}}), {})
    if saved := ctx.damage_cache.get("keep_choice"):
        saved["effects"] = [eff for option in picked for eff in option["effects"]]
    if not picked and spec.get("otherwise"):
        run_effects(ctx, spec["otherwise"])
    for row in picked:
        if once:
            ctx.damage_cache[once] = True
        if spec.get("keep_rider"):
            ctx.damage_cache["picked_rider"] = row["rider"]
        if row.get("_instance") is not None:
            from .effect_removal import remove_instance

            remove_instance(ctx, ctx.target, *row["_instance"])
        else:
            if spec.get("both_ends") and row.get("connection"):
                from .links import cut

                cut(ctx, spec, row)
            else:
                effects = json.loads(json.dumps(row.get("effects") or []).replace("$act", spec.get("act", "")))
                if group := spec.get("exchangeable"):
                    for kind, key in _grants(ctx, ctx.target, effects):
                        if kind == "condition":
                            held = ctx.target.conditions[key]
                            ctx.engine._update_condition_data(ctx.target, held, {**held.data, "exchange": group, "option": row["label"]},
                                                              ctx.source, expires_on=ctx.expires_on())
                else:
                    run_effects(ctx, effects)


def paired_benefit(ctx, spec):
    """Choose a companion benefit, optionally interleaving this menu with its movement."""
    menu = {**spec, 'type': 'choose_effects'}
    for choice in picked_options(ctx, menu.pop('companion')):
        for effect in choice['effects']:
            if effect['type'] == 'split_step':
                return run_effects(ctx, [{**effect, 'between': [menu]}])
            run_effects(ctx, [effect])
    choose_from(ctx, menu)


def pair_event(ctx, spec):
    """Choose two distinct results of one recorded event in order, sharing its price."""
    from .former_states import _noted
    from .extra_targets import _pick

    if "shared_price" in ctx.damage_cache or not active(ctx.engine, ctx.actor, spec["state"]):
        return choose_from(ctx, spec)
    event = _noted(ctx, spec["of"])
    options = []
    for first, second in permutations(spec["options"], 2):
        both = [*first["effects"], *second["effects"]]
        fixed = [event[effect["on"]] for effect in both if effect.get("on")]
        if len(set(fixed)) < len(fixed) or (event.get("targets") and not any(effect.get("anew") for effect in both)):
            continue
        options.append({"label": f"{first['label']} → {second['label']}", "effects": both, "fixed": fixed})
    for option in picked_options(ctx, {**spec, "options": options}):
        paired = replace(ctx, damage_cache={**ctx.damage_cache, "shared_price": set()})
        for effect in option["effects"]:
            if effect["type"] == "extra_targets":
                _pick(paired, effect, [ctx.engine.state.actors[key] for key in option["fixed"]])
            else:
                run_effects(paired, [effect])


def _swaps(ctx, menu, live):
    options = [{"label": f"{old} → {new['label']}", "old": old, "new": new} for old in live
               for new in menu["options"] if new["label"] not in live]
    return picked_options(ctx, {**menu, "count": 1, "allow_decline": True, "options": options})


def lend_choice(ctx, spec):
    """An option for one round, with any arrival resolved as the new bearer."""
    for effect in spec["effects"]:
        if effect.get("applies_to") == "self":
            run_effects(ctx, [{**effect, "applies_to": "target", "expires_on": "START_OF_SOURCE_NEXT_TURN",
                               "duration": "until_start_of_your_next_turn", "source_owned": True}])
        else:
            run_effects(replace(ctx, actor=ctx.target), [effect])
    if spec.get('arrival'):
        run_effects(replace(ctx, actor=ctx.target), spec['arrival'])


def pass_choice(ctx, spec):
    """Give one held choice away and replace it with a different option."""
    owner = ctx.actor
    held = owner.turn_flags.get(spec["group"], {})
    menu = {row["label"]: row for row in spec["options"]}
    for swap in _swaps(ctx, spec, held):
        old = swap["old"]
        _withdraw(ctx, owner, old, held.pop(old))
        lend_choice(ctx, menu[old])
        new = swap["new"]
        held[new["label"]] = _grants(ctx.on_hit_context(owner), owner, new["effects"])


def _withdraw(ctx, owner, old, grants):
    from .temp_hp_terms import held_grant, lose

    for kind, key in grants:
        if kind == "temp_hp":
            if (grant := held_grant(ctx.engine.events, owner.entity_id)) and grant[2] == key:
                lose(ctx.engine, owner, ctx.source, owner.entity_id, old)
        elif kind == "flag":
            owner.turn_flags.pop(key, None)
        else:
            remove_instance(ctx.engine, owner, kind, key, ctx.source)


def return_choices(ctx, spec):
    """A bearer returns its held choices to the giver, ending just their grants."""
    holder = ctx.target
    held = active(ctx.engine, holder, spec['group'])
    if held and held.source_actor_id == ctx.actor.entity_id:
        for label, grants in held.data['choices'].items():
            _withdraw(ctx, holder, label, grants)
        remove_instance(ctx.engine, holder, 'condition', held.instance_id, ctx.source)
        run_effects(ctx, spec['effects'])


def hold_for_turn(ctx, spec):
    """Keep the grants of each choice separately for later handoff."""
    held = {}
    for row in picked_options(ctx, spec):
        held[row["label"]] = _grants(ctx, ctx.actor, row["effects"])
    if spec['type'] == 'hold_for_turn':
        ctx.actor.turn_flags[spec['group']] = held
    elif len(held) == spec['count']:
        ctx.engine._apply_condition(ctx.actor, 'condition:typed.state.' + spec['group'], ctx.source,
                                    ctx.typed['giver'], expires_on='UNTIL_REMOVED', data={'choices': held, 'label': spec['name']})


def _grants(ctx, actor, effects):
    from .temp_hp_terms import held_grant

    sources = {"condition": actor.conditions, "modifier": actor.modifiers, "flag": actor.turn_flags}
    before, hp = {kind: set(items) for kind, items in sources.items()}, actor.temporary_hp
    run_effects(ctx, effects)
    grants = [[kind, key] for kind, items in sources.items() for key in items.keys() - before[kind]]
    if actor.temporary_hp > hp:
        grants.append(["temp_hp", held_grant(ctx.engine.events, actor.entity_id)[2]])
    return grants


def exchange(engine, owner, holder, group):
    """The recipient may replace one condition option of a live menu with another, under the original cast."""
    from .typed_executor import Context

    live = {item.data["option"]: (key, item) for key, item in holder.conditions.items()
            if item.source_actor_id == owner.entity_id and item.data.get("exchange") == group}
    if not live:
        return
    action = engine.action_catalog[next(iter(live.values()))[1].source_definition_id]
    typed = action.parameters["typed"]
    ctx = Context(engine, owner, action, getattr(engine, "_active_intent", None), typed, [holder], holder, {})
    menu = next(row for row in typed["effects"] if row.get("exchangeable") == group)
    for swap in _swaps(ctx, {**menu, "chooser": "target"}, live):
        key, item = live[swap["old"]]
        remove_instance(engine, holder, "condition", key, ctx.source)
        choose_from(ctx, menu, replacement=[swap["new"]])


def picked_options(ctx: Any, spec: dict[str, Any]) -> list[dict[str, Any]]:
    """One post-resolution choice: **who** decides, and where the options come from.

    ``chooser``: ``"actor"`` (the creature taking the action; the default) or ``"target"`` (the creature the
    effect landed on). A chooser that is not the actor is asked through the same choice transport as its own
    choices: its controller answers for a player, or its AI decides, exactly as for any other choice.
    ``options``: static labeled effect bundles, unchanged from choose_effects. One with ``costs`` is offered only while the
    chooser can pay ("pb": its Proficiency Bonus), and pays when picked; ``while``: only in that state of the user's, ``while_target``: of the
    creature the choice is about; ``riders`` options are filled in by factory_compiler.offer_riders.
    ``options_from``: ``{"conditions": [...], "select": "any"}`` builds the menu from the affected creature's
    live state: end_effect.found selects the stored effects it names, and each selected instance is ended. ``count`` (a number, or "marks:<name>": as many as the
    subject bears of the user's marks of that name), ``name``, and ``result`` mean what they did before.
    ``rolled``: nobody chooses; a die of that many sides falls evenly over the options ("roll 1d6: 1-2 ..., 3-4 ...").
    ``added_to``: the options are what the user's talents add to that ability (factory_compiler.with_added); ``of_menu`` keeps
    those of the talent picked in that menu, and ``same_for_all`` asks once for every target of the use.
    A ``held_in_`` count allows one different pick per stored point.
    ``same_for_all`` naming an area shares the pick for the turn among creatures beside the same center.
    An option with ``once`` ("round") and ``once_group`` shares that limit with the named reaction.
    ``learn: 3`` asks once for the three options known, then offers only those for the rest of the fight.
    ``applies_to: "self"``: the choice is about the user, whoever else the ability touches (an area has no single target).
    ``allow_decline``: the printed "may" -- the chooser can pass and take nothing.
    A static option with nothing to act on is not offered. A chooser that is down (inactive or at 0 HP) is not asked at all.
    """
    from .needle import CHOICE, ask, checkpoint_id
    from .ai_worth import preferred_effects
    from .effect_eligibility import picks
    from .event_filters import _holds_state, _in_state
    from .typed_reactions import _once_used, _spend_once

    # A generic reaction's context (typed_reactions.generic_reaction_context) has no typed source: its own feature id stands in
    # (Smothering Mandate on Smother the Breath, Flaw Within the Golden Technique).
    if not (ctx.typed.get("source") or (ctx.typed.get("reaction_attack") and ctx.source)):
        return []
    subject = ctx.actor if spec.get("applies_to") == "self" else ctx.target or (None if ctx.typed.get("area") else ctx.actor)
    if spec.get("applies_to") == "protected":
        subject = ctx.engine.state.actors[ctx.typed["protects"]]
    if subject is None:
        return []  # an area that caught nobody; a button aimed at nobody has its user as the subject
    chooser = subject if spec.get("chooser", "actor") == "target" else ctx.actor
    if not chooser.active or chooser.current_hp <= 0:
        return []  # a down creature cannot be asked to choose
    entries: dict[str, dict[str, Any]] = {}
    offered = spec.get("options") or []
    if spec.get("secondary"):
        from .borrowed_abilities import secondaries
        offered = secondaries(ctx, spec["secondary"])
    if spec.get("learn"):
        from .effect_eligibility import MENU, _stored

        menu = f"{ctx.source}:{spec['name']}"
        known = _stored(chooser, menu)
        if known is None:
            lesson = {**spec, "name": f"Learn: {spec['name']}", "learn": None, "count": spec["learn"]}
            known = [row["label"] for row in picked_options(ctx, lesson)]
            ctx.engine._apply_condition(chooser, MENU, ctx.source, chooser.entity_id, expires_on="UNTIL_REMOVED",
                                        data={"menu": menu, "picks": known, "label": "; ".join(known)})
        offered = [row for row in offered if row["label"] in known]
    if spec.get("of_menu"):  # only what the user's standing pick names ("from that family")
        named = picks(ctx.engine, ctx.actor, str(spec["of_menu"]))
        offered = [row for row in offered if row.get("family") in named]
    if shared := spec.get("same_for_all"):
        cache, key = ctx.damage_cache, f"_picked:{spec.get('name')}"
        if isinstance(shared, str):  # one arrival event per creature
            area = min(owned(ctx.engine, ctx.actor, shared), key=lambda zone: ctx.engine._distance_actor_to_cell(subject, zone.center))
            cache, key = chooser.turn_flags, f"{key}:{area.zone_id}"
        made = cache.get(key)
        if made is not None:
            return [row for row in offered if row["label"] in made]
    # ``unlike``: a choice of this name made earlier this turn is not offered again ("with different effects")
    # (``unlike: "round"``: earlier this round; the flag's name keeps it from being cleared with the turn)
    flag = f"picked_round_{ctx.engine.state.round_number}:{spec.get('name')}" if spec.get("unlike") == "round" else f"picked:{spec.get('name')}"
    made = chooser.turn_flags.get(flag) or []
    for row in offered:
        if row.get("once_group") and _once_used(ctx.engine, chooser, row):
            continue
        if spec.get("unlike") and row["label"] in made:
            continue
        if row.get("while") and not _in_state(ctx.engine, ctx.actor, ctx.actor, row["while"]):
            continue
        required = row.get("while_target", "")
        if required and ctx.damage_cache.get("_pooled_marks") and required.startswith("marked "):
            n, _, mark = required[7:].partition(" ")
            if ctx.damage_cache["_pooled_marks"].get(mark, 0) < int(n):
                continue
        elif required and not _in_state(ctx.engine, ctx.actor, subject, required):
            continue
        if nothing_to_act_on(ctx, subject, row.get("effects") or []):
            continue
        entries[str(row["label"])] = dict(row)
    entries = {label: row for label, row in entries.items() if _affords(chooser, row)}
    if spec.get("options_from"):
        for label, display, instance, effects in live_options(ctx, subject, spec["options_from"]):
            entries[label] = {"label": label, "display_label": display, "effects": effects, "_instance": instance}
    if not entries:
        return []
    if spec.get("rolled"):
        die = ctx.engine.roller.roll(ctx.dice({"count": 1, "sides": spec["rolled"]}), actor_id=ctx.actor.entity_id, reason="ROLLED_OPTION")
        ctx.engine._record_roll(die)
        return [list(entries.values())[(die.total - 1) * len(entries) // spec["rolled"]]]
    # ``more_while``: one more while the user is in this state ("applies two Exploits on the same hit")
    count = spec.get("count") or 1
    if str(count).startswith("held_in_"):
        count = ctx.formula(count)
        if not count:
            return []
    if str(count).startswith("marks:"):  # one for each mark of the user's it bears
        from .mark_limits import count as held_marks
        count = held_marks(ctx.engine, ctx.actor, subject, count[6:])
    count = int(count) + bool(spec.get("more_while") and _holds_state(ctx.engine, ctx.actor, spec["more_while"]))
    count = min(len(entries), max(1, count))
    name = str(spec.get("name") or ctx.action.display_name)
    # The question names the ability, the creature it landed on and, where the record says it, what happened. A
    # Reaction's own name is not repeated as its own trigger, and "one" reads as one choice rather
    # than a count of options.
    against = subject.display_name
    moment = f" {spec['result']}" if spec.get("result") else ""
    heading = f"{name}: " if ctx.action.display_name == name else f"{name} ({ctx.action.display_name}): "
    pick = "Choose one:" if count == 1 else f"Choose {count} of them:"
    decline = bool(spec.get("allow_decline"))
    picked = ask(ctx.engine, ctx.intent,
        checkpoint_id(ctx.engine, "effect_choices", chooser.entity_id, ctx.source, subject.entity_id, name),  # a choice inside a choice is a question of its own
        chooser, CHOICE + "effect_choices", list(entries), required=not decline, minimum=0 if decline else count, maximum=count, default_count=count,
        allow_decline=decline, preferred=preferred_effects(ctx, chooser, subject, entries, count),
        name=name, target_id=subject.entity_id,
        labels={label: str(row["display_label"]) for label, row in entries.items() if row.get("display_label")},
        space_cells={label: row["cell"] for label, row in entries.items() if row.get("cell")},
        prompt=f"{heading}{against}{moment}. {pick}")
    used, rows = set(), []
    for label in picked:
        row = entries[label]
        if row.get("rider", label) in used or not _affords(chooser, row):
            continue  # the same talent paid another way, or the first pick spent what this one costs
        used.add(row.get("rider", label))
        if row.get("once_group"):
            _spend_once(ctx.engine, chooser, row)
        for resource, amount in row.get("costs") or ():
            ctx.engine._spend_resource(chooser, pool_of(chooser, resource), _price(chooser, amount), row.get("rider") or name)
        rows.append(row)
    if spec.get("unlike"):
        chooser.turn_flags[flag] = [*made, *(row["label"] for row in rows)]
    if shared:
        cache[key] = [row["label"] for row in rows]
    return rows


def nothing_to_act_on(ctx: Any, subject: Any, effects: list[dict[str, Any]]) -> bool:
    """Whether every effect of a menu option does nothing (:func:`idle`), comes before a strike that is already made, changes an attack roll when no attack is being answered, or lands on a fallen enemy."""
    from .attack_declaration import turn_targets

    fallen, attack = not subject.active and subject.team_id != ctx.actor.team_id, ctx.typed.get("triggering_attack_spec")
    return bool(effects) and all(fallen and row.get("applies_to") == "target" or ctx.target is not ctx.actor and row.get("when") == "before"
                                 or row.get("by") == "protected" and ctx.typed.get("protects") in (None, ctx.actor.entity_id)
                                 or row.get("type") == "redirect_miss" and not (attack and turn_targets(ctx.engine, ctx.actor, subject, attack, row))
                                 or row.get("duration") == "triggering_attack" and not attack
                                 or row.get("type") == "save" and nothing_to_act_on(ctx, subject, [*(row.get("on_fail") or []), *(row.get("on_success") or [])])
                                 or idle(ctx.engine, ctx.actor, subject, row) for row in effects)


def idle(engine: Any, actor: Any, subject: Any, effect: dict[str, Any]) -> bool:
    """Whether this effect of ``actor`` on ``subject`` can change nothing now: it ends something the subject does not bear, takes
    a weapon from an empty hand, moves a summoned creature that is not there, changes places with oneself, gives one's own Hit
    Dice to oneself, fills a pool that is full, asks for a state its user is not in or a mark the subject does not bear, takes an object from one that carries none, is for another kind of creature, opens an empty choice, refunds what cost less than 2, strips Temporary Hit Points it has none of, uses ground its user has none of, needs a Reaction that is spent, or casts what its user cannot pay for. A save counts with what it leads to."""
    kind = effect.get("type")
    if kind == "save":
        then = [*(effect.get("on_fail") or []), *(effect.get("on_success") or [])]
        return bool(then) and all(idle(engine, actor, subject, row) for row in then)
    if kind == "end_effect":
        holder = actor if effect.get("applies_to") == "self" else subject
        # An unclassifiable instance remains reachable as a GM decision; known ineligible ones cannot justify the cost.
        return all(eligibility(engine, item, effect) is False
                   for _, _, item in found(engine, holder, {k: v for k, v in effect.items() if k not in _FILTER_KEYS}))
    if kind == "cast_technique" and effect.get("of") and not {"paid", "waive_charges", "again"} & set(effect):
        user = subject if effect.get("by") == "target" else actor
        return not any(engine._can_pay(user, one.costs, source_id=one.source_definition_id) for one in techniques(engine, user, effect))
    if kind == "release" and not effect["effects"]:
        return False  # Ending the held condition is itself the effect.
    if kind in {"with_reaction", "release"}:
        return not getattr(actor, effect.get("economy", "reaction") + "_available") or all(idle(engine, actor, subject, row) for row in effect["effects"])
    if effect.get("duration") == "until_removed" and effect.get("condition") and effect.get("applies_to") == "target":  # laid already, and it stays
        return any(row.condition_id == f"condition:typed.{effect['condition']}" and row.source_actor_id == actor.entity_id for row in subject.conditions.values())
    if kind == "gain_resource" and effect.get("applies_to") == "self":
        pool = pool_of(actor, effect["resource_id"], gain=not effect.get("refund"))
        if effect.get("refund") and paid(engine, actor).get(pool, 0) < 2:
            return True
        return actor.resources.get(pool, 0) >= actor.resource_maximums.get(pool, 0)
    if kind == "if_target_state" and subject is actor and not effect.get("of"):  # what it does to another creature
        return all(idle(engine, actor, subject, row) for row in effect.get("effects") or [])
    if kind == "if_marked" and effect.get("applies_to", "target") == "target":
        return not bears_mark(subject, actor.entity_id, effect["mark"]) or all(idle(engine, actor, subject, row) for row in effect["effects"])
    if kind == "rig_trap":
        return not traps.owned(engine, actor)
    if kind == "if_lower_cl":
        return all(idle(engine, actor, subject, row) for row in [*effect["effects"], *(effect.get("otherwise") or [])])
    if kind == "if_creature_kind":
        from .creature_types import fits
        rows = effect.get("effects" if fits(engine, actor, subject, effect) else "else") or []
        return all(idle(engine, actor, subject, row) for row in rows)
    if kind == "remove_condition" and effect.get("applies_to") == "target":
        return not any(engine._has_condition(subject, f"condition:typed.{name}") for name in effect.get("conditions") or [effect["condition"]])
    if kind == "stabilize":
        return subject.life_state != "DYING"
    if kind == "choose_willing" and effect.get("target_only"):
        return all(idle(engine, actor, subject, row) for row in effect["effects"])
    if kind == "exhaustion" and effect.get("applies_to") == "target":
        from .typed_executor import level
        return effect["amount"] < 0 and not level(subject)
    if kind == "choose_effects":
        return effect.get("options") == [] and not effect.get("options_from")
    if kind == "deliver":
        from .effect_kinds import deliverable
        return not deliverable(engine, actor, effect)
    if kind == "spring_trap":
        from .traps import reaching
        return not effect.get("otherwise") and not reaching(engine, actor, subject, effect)
    if kind == "choose_system":
        return not _choices(engine, subject, effect)
    if kind == "forced_movement" and effect.get("direction") == "toward" and not effect.get("on_collision"):
        return engine._distance_actor_to_actor(actor, subject) <= 5
    if kind == "strip_temp_hp":
        return not subject.temporary_hp
    if kind == "lift_ground":
        from .terrain_patches import dangers
        return not dangers(engine, actor)
    if kind in ("move_ground", "change_ground"):
        return not owned(engine, actor, effect["from"])
    if kind == "suppress_area" and effect.get("pick_within_ft"):
        from .area_safety import raised_near
        feet, what = effect["pick_within_ft"], effect.get("of", "wall")
        return not shared_query(engine, ("raised_near", id(actor), point(actor.position), feet, what), lambda: raised_near(engine, actor, feet, what), refs=(actor,))
    if kind == "handle_item":
        from .carry import handling
        return not handling(engine, actor if effect.get("applies_to") == "self" else subject, effect)
    if kind == "suppress_item":
        from .item_uses import carried_properties
        return not any("members" not in prop for item in carried_properties(engine, subject) for prop in item["properties"])
    if kind == "steal_trait":
        from .borrowed_traits import held
        return not held(engine, subject, effect["trait"])
    if kind == "take_object":
        return not reachable(engine, subject, effect)
    if kind == "if_state" and not effect.get("kept"):
        rows = effect["effects"] if state_holds(engine, actor, effect, [actor], subject) else effect.get("otherwise") or []
        return all(idle(engine, actor, subject, row) for row in rows)
    if effect.get("summon") and kind in {"on_summon", "swap_places"}:
        return nearest(engine, actor, effect["summon"], actor, effect.get("within_ft")) is None
    if kind == "swap_places" and (effect.get("area") or effect.get("area_source")):
        from .effect_kinds import own_areas
        return not own_areas(engine, actor, effect)
    if kind == "swap_places" or kind == "temp_hp" and effect.get("hit_dice"):
        return subject is actor
    return kind == "condition" and effect.get("condition") == "disarmed" and resolve_disarm_weapon(engine, actor, subject)[1] is None


def offered_when_it_does_something(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    return False if all_effects_idle(engine, actor, action, candidate.target_ids, candidate.area is not None) else None


def all_effects_idle(engine, actor, action, target_ids, area):
    """An area need only affect someone in the fight, regardless of the square aimed at."""
    typed = ((getattr(action, "parameters", None) or {}).get("typed") or {}) if action is not None else {}
    rows = [row for group in (typed, *(typed.get("options") or [])) for row in group.get("effects") or []
            if isinstance(row, dict) and row.get("type") != "origin_choice"]  # that row only says where the action starts
    if not rows:
        return False
    paid = {resource for resource, _ in action.costs}
    if area or (typed.get("area") or {}).get("centered_on_self"):
        subjects = [other for other in engine.state.actors.values() if other.active]
    else:
        subjects = [engine.state.actors[t] for t in target_ids or () if t in engine.state.actors] or [actor]
    return all(row.get("resource_id") not in paid and all(idle(engine, actor, subject, row) for subject in subjects)
               for row in rows)


def _affords(chooser: Any, option: dict[str, Any]) -> bool:
    return all(chooser.resources.get(pool_of(chooser, resource), 0) >= _price(chooser, amount) for resource, amount in option.get("costs") or ())


def _price(chooser: Any, amount: Any) -> int:
    return chooser.proficiency_bonus if amount == "pb" else amount


def live_options(ctx: Any, subject: Any, spec: dict[str, Any]) -> list[tuple[str, str, Any, list[dict[str, Any]]]]:
    """(id, display label, stored instance, effects) for each stored effect on the subject that spec selects.

    spec is end_effect's eligibility filter (conditions, categories, select, ...); found() does the selecting.
    ``{"used": [<names of event_filters: "path_feature", "technique">], "effects": [...]}``: each such ability the subject has
    used this fight instead; "$used" in the effects is the one picked.
    ``{"own": [<the same names>], "effects": [...]}``: each such ability of the user's own that costs something it can pay and is aimed at
    one creature (``cost_at_most``: in all).
    ``{"recorded": <choice id>, "aspect": <slug>, "max_cp": 4}``: declare an eligible entry from the sheet's list;
    ``damage`` rows use one of its damage types ("$type") if targets were damaged, ``self`` rows require self range.
    ``{"buttons_of": [<ability ids>], "effects": [...]}``: each button of these abilities that is for a foe, or for a friend, as the subject is.
    ``{"traits": true, "effects": [...]}``: each Damage Resistance, Condition Immunity, special Speed or sense, regeneration and CP recovery the
    subject has; "$name" in the effects is its name, "$trait" the rule that takes it away.
    """
    from .effect_endings import found, name as effect_name

    if spec.get("used"):
        from .event_filters import _names

        pressed = [ctx.engine.action_catalog.get(event.source_definition_id) for event in ctx.engine.events
                   if event.event_type == "INTENT_ACCEPTED" and event.actor_id == subject.entity_id]
        known = {typed["source"]: action.display_name for action in pressed if action is not None
                 for typed in [action.parameters.get("typed") or {}] if typed.get("source") and _names(typed) & set(spec["used"])}
        return [(name, name, None, json.loads(json.dumps(spec["effects"]).replace("$used", source))) for source, name in known.items()]

    if spec.get("own"):
        from .event_filters import _names

        known = {key: action for key in ctx.actor.action_ids for action in [ctx.engine.action_catalog[key]]
                 if action.costs and key.split("+")[0] != ctx.source.split("+")[0] and action.target_kind in ("HOSTILE_ENTITY", "ANY_CREATURE") and not action.radius_ft
                 and sum(amount for _, amount in action.costs) <= spec.get("cost_at_most", 99)
                 and ctx.engine._can_pay(ctx.actor, action.costs, source_id=key) and _names(action.parameters.get("typed") or {}) & set(spec["own"])}
        return [(key, action.display_name, None, json.loads(json.dumps(spec["effects"]).replace("$used", key))) for key, action in known.items()]

    if spec.get("recorded"):
        from character_creation.feature_choices import contracts
        from .typed_numbers import authority_mechanics, cost
        from .typed_reactions import _technique_types

        options, records = [], authority_mechanics()
        for option in contracts()[spec["recorded"]]["options"]:
            key = option["id"]
            art = records[key]
            if art["aspect_id"].split(".")[-1] != spec["aspect"] or art.get("cost") and cost(art, "cp") not in range(spec["max_cp"] + 1):
                continue
            for kind in _technique_types(art) if ctx.targets and spec.get("damage") else ():
                options.append((f"{key}:{kind}", f"{option['name']} — {kind.title()}", None, json.loads(json.dumps(spec["damage"]).replace("$type", kind))))
            if (art.get("range") or {}).get("kind") == "self":
                options.extend((f"{key}:{row['label']}", f"{option['name']} — {row['label']}", None, row["effects"]) for row in spec.get("self") or ())
        return options

    if spec.get("buttons_of"):
        foe = subject.team_id != ctx.actor.team_id
        known = {key: action for key in ctx.actor.action_ids for action in [ctx.engine.action_catalog[key]]
                 if (action.parameters.get("typed") or {}).get("source") in spec["buttons_of"] and (action.target_kind == "HOSTILE_ENTITY") == foe}
        return [(key, action.display_name, None, json.loads(json.dumps(spec["effects"]).replace("$used", key))) for key, action in known.items()]

    if spec.get("traits"):
        from .information_results import _CONDITIONS
        from .factory_compiler import _DAMAGE_TYPES
        from .movement_speeds import speed
        from .roll_modifiers import cp_pool
        from .senses import of
        from .typed_executor import condition_immune
        from .typed_reactions import _defenses

        engine = ctx.engine
        known = {**{f"Resistance to {kind.title()}": {"resistance_lost": [kind]} for kind in _DAMAGE_TYPES if _defenses(engine, subject, kind, None, None)["resist"]},
                 **{f"Immunity to {name.title()}": {"condition_immunity_lost": [name]} for name in _CONDITIONS if condition_immune(engine, subject, name)},
                 **({"Fly Speed": {"flight_disabled": True}} if speed(engine, subject, "fly") else {}),
                 **({"Burrow Speed": {"special_speeds_lost": ["burrow"]}} if speed(engine, subject, "burrow") else {}),
                 **{sense.title(): {"loses_senses": [sense]} for sense in of(engine, subject)},
                 "Regeneration": {"no_regeneration": True},
                 **({"Recovery of Cultivation Points": {"no_cp_regain": True}} if cp_pool(subject) else {})}
        return [(name, name, None, json.loads(json.dumps(spec["effects"]).replace('"$trait"', json.dumps(rule)).replace("$name", name))) for name, rule in known.items()]

    rows = found(ctx.engine, subject, spec)
    # First letter only: str.capitalize() would lowercase the rest of a multi-word label ("Speed ft" -> "Speed ft").
    def label(item, kind):
        text = effect_name(item, kind)
        return text[:1].upper() + text[1:]

    return [(str(key), label(item, kind), (kind, key, item), []) for kind, key, item in rows]
