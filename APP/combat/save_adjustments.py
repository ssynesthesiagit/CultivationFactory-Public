"""Save bonuses, proficiencies and repeats that abilities grant."""
from __future__ import annotations

from dataclasses import replace

from typing import Any

from .typed_executor import is_active_typed_condition

SAVE_AGAINST_CONDITION = "condition:typed.save_against"


def save_against(ctx: Any, subject: Any, ability: str, named: Any) -> dict[str, Any] | None:
    return stored_modes(ctx.engine, subject, ability, named, ctx.source, ctx.actor.entity_id,
                        support_receipts=getattr(ctx, 'save_support_sources', None))


def stored_modes(engine: Any, subject: Any, ability: str, named: Any, source_id: str, forced_by: str | None,
                 *, support_receipts: list | None = None) -> dict[str, Any] | None:
    """Consume matching grants, preserving attribution.

    Actual typed saves may also collect their provider receipts before next-save grants disappear.
    ``of_source`` in the rule: only saves the condition's own source forces ("saves against your abilities"),
    and with ``aspect`` only those of that Aspect ("against your Yang"), with ``of`` only those of abilities with one of
    these words in their id, with ``while_source`` only while the source is in this state; ``kinds``: only saves these creature kinds force;
    ``and``: the save must also be one of these ("Frightened by darkness": against the Aspect, and frightened);
    ``first_each_round``/``first_each_turn``: true limits the mode to the first matching save each round, or each turn of anybody.
    ``source_area`` {"area", "within_ft"}: only while one of the forcer's areas of that name is this near.
    """
    code = str(ability or "").upper()[:3]
    wanted = {str(value).lower() for value in named or ()} | {f"from:{forced_by}"}
    from .creature_types import matches
    from .event_filters import _in_state
    from .source_expressions import is_path_or_subpath_feature
    from .zones import owned
    from .typed_reactions import _typed

    in_state = lambda engine, who, state: _in_state(engine, who, who, state)
    modes, used = [], []
    support_sources = []
    for instance_id, condition in subject.conditions.items():
        if not is_active_typed_condition(condition):
            continue
        rule = ((condition.data or {}).get("rule") or {}).get("save_against") or {}
        against, abilities = set(rule.get("against") or []), list(rule.get("abilities") or [])
        if rule.get("of_source") and (condition.source_actor_id != forced_by or rule.get("aspect") not in (
                None, _typed(engine, source_id).get("aspect")) or rule.get("path_feature") and not is_path_or_subpath_feature(source_id)
                or rule.get("of") and not any(word in source_id for word in rule["of"])
                or rule.get("while_source") and not _in_state(engine, engine.state.actors[condition.source_actor_id], engine.state.actors[condition.source_actor_id], rule["while_source"])):
            continue
        if rule.get("by_kinds") and not matches(engine.state.actors.get(forced_by), rule["by_kinds"]):
            continue  # only what a creature of these kinds does to it
        if rule.get("while_held") and not any(f"condition:typed.{name}" == c.condition_id for name in against for c in subject.conditions.values()):
            continue  # "saves to escape": not the save that would first hold the creature
        if rule.get("kinds") and not matches(engine.state.actors.get(forced_by), rule["kinds"]):
            continue
        if (near := rule.get("source_area")) and not any(
                engine.grid.distance_ft(subject.position, zone.center) <= near["within_ft"]
                for zone in (owned(engine, engine.state.actors[forced_by], near["area"]) if forced_by in engine.state.actors else ())):
            continue
        if not rule or (abilities and code not in abilities) or (against and not against & wanted) or rule.get("and") and not wanted & set(rule["and"]):
            continue
        if rule.get("first_each_round") or rule.get("first_each_turn"):
            key = f"once_per_round:save:{instance_id}"
            now = [engine.state.round_number, engine.state.current_actor_id] if rule.get("first_each_turn") else engine.state.round_number
            if subject.turn_flags.get(key) == now:
                continue
            subject.turn_flags[key] = now
        mode = str(rule.get("mode") or "ADVANTAGE")
        modes.append(mode)
        if mode == 'ADVANTAGE' and condition.source_actor_id and condition.source_definition_id:
            support_sources.append({'actor_id': condition.source_actor_id,
                                    'source_id': condition.source_definition_id,
                                    **{key: rule[key] for key in ("spare", "share_die") if key in rule}})
        if rule.get("next"):
            used.append(instance_id)
    for instance_id in used:
        condition = subject.conditions.pop(instance_id)
        engine._append_event("CONDITION_REMOVED", condition.source_definition_id, actor_id=subject.entity_id, target_ids=(subject.entity_id,),
                                 payload={"condition_id": SAVE_AGAINST_CONDITION, "instance_id": instance_id, "reason": "CONSUMED"})
    from .typed_executor import condition_rules
    if any(code in (row.get('no_save_advantage') or []) for row in condition_rules(subject)):
        support_sources = []
    if support_receipts is not None:
        support_receipts.extend(s for s in support_sources if s not in support_receipts)
    return {"bonus": 0, "modes": modes} if modes else None


def native_advantage(engine: Any, subject: Any, ability: str, dc: int,
                     source_id: str, context: dict[str, Any]) -> dict[str, Any] | None:
    """Native repeated saves honor the same named-condition grants as typed saves.

    Typed next-save grants have already been consumed by their typed wrapper;
    persistent grants contribute the same mode again to the native mode set.
    Separate mode callbacks preserve Advantage/Disadvantage cancellation.
    """
    from .typed_executor import condition_rules
    grant = stored_modes(engine, subject, ability, context.get('named') or (), source_id, context.get('source_actor_id'))
    if grant is None:
        return None
    if any(ability.upper() in (row.get('no_save_advantage') or []) for row in condition_rules(subject)):
        grant['modes'] = [mode for mode in grant['modes'] if mode != 'ADVANTAGE']
    return grant

from typing import Any


SAVE_BONUS_CONDITION = "condition:typed.save_bonus"


def _label(amount: int, abilities: list[str], against: list[str]) -> str:
    return f"+{amount} to saving throws" + (f" ({'/'.join(abilities)})" if abilities else "") + \
        (f" against {', '.join(against)}" if against else "")


def save_bonus(ctx: Any, eff: dict[str, Any]) -> None:
    """A save bonus can use a formula such as "half_pb_up"; first: true spends it on the first matching save."""
    from . import typed_executor

    amount = int(eff.get("flat") or eff.get("amount") or (eff.get("formula") and ctx.formula(eff["formula"])) or (eff.get("allies_within_ft") and ctx.numbers["pb"]) or 0)
    if not amount:
        return
    abilities = [str(value).upper()[:3] for value in eff.get("abilities") or [] if str(value).strip()]
    against = [str(value).lower() for value in eff.get("against") or []]
    family = str(eff.get("family") or "")
    for subject in typed_executor.effect_subjects(ctx, eff, harmful=False):
        if subject is None or not subject.active:
            continue
        if family:  # "A creature can benefit from only one Warding Talisman at a time": the new one replaces the old
            for condition in list(subject.conditions.values()):
                if condition.condition_id == SAVE_BONUS_CONDITION and \
                        (((condition.data or {}).get("rule") or {}).get("save_bonus") or {}).get("family") == family:
                    ctx.engine._remove_condition(subject, condition.condition_id, ctx.source)
        ctx.engine._apply_condition(
            subject, SAVE_BONUS_CONDITION, ctx.source, ctx.actor.entity_id,
            expires_on=typed_executor.effect_expiry(ctx, eff, subject, condition=True) or "END_OF_HOLDER_NEXT_TURN",
            data={"rule": {"save_bonus": {"bonus": amount, "abilities": abilities, "against": against, "family": family,
                                          **({"first": True} if eff.get("first") else {}),
                                          **({"allies_within_ft": eff["allies_within_ft"]} if eff.get("allies_within_ft") else {})}},
                  "label": _label(amount, abilities, against)})


def grant_proficiency(ctx: Any, eff: dict[str, Any]) -> None:
    from .typed_executor import effect_subjects, effect_expiry

    abilities = [str(a).upper() for a in eff.get("abilities") or []]
    if not abilities or any(a not in ("STR", "DEX", "CON", "INT", "WIS", "CHA") for a in abilities):
        raise ValueError("save_proficiency requires canonical abilities")
    for subject in effect_subjects(ctx, eff, harmful=False):
        if subject is None or not subject.active:
            continue
        names = {"STR": "Strength", "DEX": "Dexterity", "CON": "Constitution",
                 "INT": "Intelligence", "WIS": "Wisdom", "CHA": "Charisma"}
        label = "Proficient in " + "/".join(names[a] for a in abilities) + " saving throws until this effect ends"
        if eff.get("already_proficient"):
            label += f" (+{int(eff['already_proficient'])} instead if already proficient)"
        ctx.engine._apply_condition(subject, SAVE_BONUS_CONDITION, ctx.source, ctx.actor.entity_id,
            expires_on=effect_expiry(ctx, eff, subject, condition=True),
            data={"rule": {"save_bonus": {"proficiency": abilities,
                                          "already_proficient": int(eff.get("already_proficient") or 0)}},
                  "label": label})


def save_bonus_rolls(ctx: Any, subject: Any, ability: str, named: Any) -> dict[str, Any] | None:
    total = _bonus(ctx.engine, subject, ability, named)
    return {"bonus": total, "modes": []} if total else None


def _bonus(engine: Any, subject: Any, ability: str, named: Any) -> int:
    """A save_bonus with ``holder`` tests that state on each save, including repeats."""
    code = str(ability or "").upper()[:3]
    wanted = {str(value).lower() for value in named or ()}
    from .save_proficiencies import base
    from .typed_executor import is_active_typed_condition
    total, proficiency_bonus = 0, 0
    spent = []
    strongest = max(subject.saving_throws, key=subject.saving_throws.get, default=None)
    for condition in subject.conditions.values():
        if not is_active_typed_condition(condition):
            continue
        rule = ((condition.data or {}).get("rule") or {}).get("save_bonus") or {}
        if rule.get("holder"):
            from .event_filters import _in_state
            if not _in_state(engine, subject, subject, rule["holder"]):
                continue
        if rule.get("proficiency"):
            if code in rule["proficiency"]:
                proficiency_bonus = max(proficiency_bonus, int(rule.get("already_proficient") or 0)
                                        if base(engine, subject, code) else int(subject.proficiency_bonus))
            continue
        abilities, against = list(rule.get("abilities") or []), {str(v).lower() for v in rule.get("against") or []}
        if (abilities and code not in abilities and not (abilities == ["STRONGEST"] and code == strongest)) or (against and not against & wanted):
            continue
        bonus = int(rule.get("bonus") or 0)
        if rule.get("allies_within_ft"):  # +1 for each conscious ally that near, up to the bonus
            bonus = min(bonus, sum(other.active and other.current_hp > 0 and other is not subject and other.team_id == subject.team_id
                                   and engine._distance_actor_to_actor(subject, other) <= rule["allies_within_ft"]
                                   for other in engine.state.actors.values()))
        if rule.get("per_mark"):  # so much for each of that mark its maker has on this creature
            from .mark_limits import count
            bonus *= count(engine, engine.state.actors[condition.source_actor_id], subject, rule["per_mark"])
        total += bonus
        if rule.get("first"):
            spent.append(condition)
    for condition in spent:
        engine._remove_condition_instance(subject, condition.instance_id, condition.source_definition_id)
    return total + proficiency_bonus


# Native repeated saving throws do not pass through typed_executor.block_save.
# Bound the existing status reader to that exact native repeat resolution so a
# direct typed save (which already adds these bonuses) cannot count them twice.
from contextvars import ContextVar
from contextlib import contextmanager
_REPEAT = ContextVar('save_bonus_status_native_repeat', default=None)


@contextmanager
def native_repeat_scope(engine: Any, resolution: dict[str, Any]):
    token = _REPEAT.set((engine, resolution['holder_id'], resolution['source_definition_id']))
    try:
        yield
    finally:
        _REPEAT.reset(token)


def native_save_bonus(engine: Any, subject: Any, ability: str, dc: int,
                      source_id: str, intent: Any) -> int | None:
    """Apply statuses to repeat/legacy saves; the typed route already applies them."""
    from .typed_executor import active_save_pending

    # Both save paths reach this point after the mode is fixed.
    for iid in subject.turn_flags.pop("_round_next_save", ()):
        if held := subject.conditions.get(iid):
            engine._remove_condition_instance(subject, iid, held.source_definition_id)
    if active_save_pending(engine, source_id, subject.entity_id):
        return None
    context = engine.d20_context() or {}
    named = set(context.get("named") or ())
    if source_id == "system:combat.concentration":
        named.add("concentration")
    total = _bonus(engine, subject, ability, named)
    return total or None

from typing import Any


DEFAULT_CONDITIONS = ("charmed", "frightened", "deafened")
PREFIX = "condition:typed."


def save_of(condition: Any) -> dict[str, Any] | None:
    """Return the stored originating/repeated save when it has an ability and DC."""
    data = condition.data or {}
    save = data.get("origin_save") or data.get("repeat_save")
    return save if isinstance(save, dict) and save.get("ability") and save.get("dc") else None


def repeatable(subject: Any, names: tuple[str, ...]) -> list[tuple[str, Any]]:
    """The conditions of subject's that a repeated save could end, easiest DC first (one save is rolled against one of them)."""
    found = [(iid, c) for iid, c in subject.conditions.items()
             if c.condition_id.startswith(PREFIX) and c.condition_id[len(PREFIX):] in names and save_of(c) is not None]
    return sorted(found, key=lambda pair: (int(save_of(pair[1])["dc"]), pair[0]))


# Internal callers keep their spelling; other plug-ins use the public helpers.
_save_of = save_of
_repeatable = repeatable


def _names(effect_row: dict[str, Any]) -> tuple[str, ...]:
    return tuple(str(name).lower() for name in (effect_row.get("conditions") or DEFAULT_CONDITIONS))


def _in_reach(engine: Any, actor: Any, subject: Any, reach: int, *, any_creature: bool = False) -> bool:
    return subject.active and (any_creature or subject.team_id == actor.team_id) and (subject is actor or engine._distance_actor_to_actor(actor, subject) <= reach)


def _row(action: Any) -> dict[str, Any] | None:
    typed = (getattr(action, "parameters", None) or {}).get("typed") or {}
    return next((row for row in typed.get("effects") or [] if isinstance(row, dict) and row.get("type") == "repeat_save"), None)


def _answerable(subject: Any, row: dict[str, Any]) -> list[tuple[str, Any]]:
    """What this row can do something about: with ``suppress``, an effect that allows no repeated save only if it is one of those."""
    if row.get("recipient_only"):
        return [(key, c) for key, c in subject.conditions.items() if c.data.get("repeat_save") and save_of(c)]
    quiet = row.get("suppress")
    if row.get("ongoing"):  # an effect that goes on dealing one of these damage types
        return sorted(((iid, c) for iid, c in subject.conditions.items() if save_of(c) is not None and any(
            kind in row["ongoing"] for tick in (c.data or {}).get("ongoing_effects") or [] for kind in tick.get("damage_types") or [])),
            key=lambda pair: (int(save_of(pair[1])["dc"]), pair[0]))
    if row.get("or_save"):
        return [(iid, c) for iid, c in subject.conditions.items() if c.condition_id.removeprefix(PREFIX) in _names(row)]
    return [(iid, c) for iid, c in _repeatable(subject, _names(row))
            if not quiet or (c.data or {}).get("repeat_save") or c.condition_id[len(PREFIX):] in quiet]


def _own_or(engine: Any, subject: Any, condition: Any, abilities: str) -> dict[str, Any]:
    """The condition's own save, or, when it has none, one of these abilities ("STR_OR_DEX", its better one) against the DC of its source."""
    if save_of(condition):
        return save_of(condition)
    source = engine.action_catalog.get(condition.source_definition_id)
    numbers = ((source.parameters.get("typed") or {}).get("numbers") or {}) if source else {}
    return {"ability": max(abilities.split("_OR_"), key=lambda one: subject.saving_throws.get(one, 0)),
            "dc": (condition.data or {}).get("escape_dc") or numbers.get("save_dc") or 10}


def repeat_candidate(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    row = _row(action)
    typed = (getattr(action, "parameters", None) or {}).get("typed") or {}
    if row is None or any(other is not row for other in typed.get("effects") or []):
        return None  # vetoed only as the sole effect: Antidote Pill's Advantage keeps the action offered
    reach = int(getattr(action, "range_ft", None) or 30)
    if (typed.get("area") or {}).get("centered_on_self"):
        return any(_in_reach(engine, actor, subject, int(typed["area"]["size_ft"])) and _answerable(subject, row)
                   for subject in engine.state.actors.values())
    if row.get("choose_targets"):
        return any(_in_reach(engine, actor, subject, reach, any_creature=True) and _answerable(subject, row)
                   for subject in engine.state.actors.values())
    return any(_in_reach(engine, actor, subject, reach) and _answerable(subject, row)
               for subject in (engine.state.actors.get(target_id) for target_id in candidate.target_ids) if subject is not None)


def repeat_choices(engine: Any, intent: Any, checkpoint: str, reactor_id: str, choice_id: str,
                 context: dict[str, Any]) -> dict[str, Any] | None:
    """Only this plug-in's scoped target/save choices; every other checkpoint is inert."""
    if choice_id not in ("choice:repeat_save.targets", "choice:repeat_save.effect") or not context.get("repeat_save_options"):
        return None
    return {"option_ids": context["repeat_save_options"], "minimum_selections": context["minimum"],
            "maximum_selections": context["maximum"], "allow_decline": True, "automatic_use": True,
            "preferred_option_ids": context["preferred"]}


def _choose(ctx: Any, chooser: Any, kind: str, options: list[str], labels: dict[str, str], *, maximum: int,
            preferred: list[str], prompt: str, minimum: int = 0) -> list[str]:
    """Use the documented choice transport, with deterministic defaults for engines without a provider."""
    if not options:
        return []
    fallback = preferred[:maximum]
    if ctx.intent is None or not hasattr(ctx.engine, "_gate4_reaction_cache"):
        return fallback
    # The AI preview pauses TYPED checkpoints; reserve that prefix for the players who are asked.
    prefix = "TYPED:" if chooser.entity_id in getattr(ctx.engine, "typed_ask_reactors", ()) else "CHOICE:"
    checkpoint = f"{prefix}{ctx.action.display_name} {kind}@{ctx.engine.state.event_sequence}:{chooser.entity_id}"
    context = {"actor_id": ctx.actor.entity_id, "target_id": chooser.entity_id, "ability": ctx.action.display_name,
               "repeat_save_options": options, "labels": labels, "prompt": prompt, "minimum": minimum,
               "maximum": min(maximum, len(options)), "preferred": preferred}
    decision = ctx.engine._reaction_decision(ctx.intent, checkpoint, chooser.entity_id, f"choice:repeat_save.{kind}", context=context)
    if decision is None:
        return fallback
    return [] if decision.selection == "DECLINE" else list(decision.option_ids)


def repeat_save(ctx: Any, eff: dict[str, Any]) -> None:
    """With conditions=ended only the recipient already reached repeats the removed condition’s save."""
    engine, actor = ctx.engine, ctx.actor
    fixed = eff.get("recipient_only") or ctx.damage_cache.get("_delayed_zone") is not None or eff.get("conditions") == "ended"
    reach = float("inf") if fixed else int(getattr(ctx.action, "range_ft", None) or eff.get("range_ft") or 30)
    count = eff.get("count") or "pb"
    count = max(1, count if isinstance(count, int) else ctx.formula(count))
    aimed = ctx.target if ctx.target is not None else actor
    if eff.get("conditions") == "ended":
        ended = ctx.damage_cache.get("ended_condition")
        if not ended:
            return
        eff = {**eff, "conditions": [ended]}
    others = [] if fixed else sorted((other for other in engine.state.actors.values() if other is not aimed and _in_reach(engine, actor, other, reach)),
                    key=lambda other: (engine._distance_actor_to_actor(actor, other), other.entity_id))
    chosen = [subject for subject in [aimed, *others] if _in_reach(engine, actor, subject, reach) and _answerable(subject, eff)][:count]
    if not fixed and (ctx.typed.get("area") or {}).get("centered_on_self"):  # everyone the area holds, not only the nearest
        from .typed_executor import default_subjects

        chosen = [subject for subject in default_subjects(ctx, eff) if _answerable(subject, eff)]
    if eff.get("choose_targets") and not eff.get("recipient_only"):
        available = sorted((subject for subject in ([aimed] if fixed else engine.state.actors.values())
                            if _in_reach(engine, actor, subject, reach, any_creature=True) and _answerable(subject, eff)),
                           key=lambda subject: (subject is not aimed, subject.team_id != actor.team_id,
                                                engine._distance_actor_to_actor(actor, subject), subject.entity_id))
        selected = _choose(ctx, actor, "targets", [s.entity_id for s in available],
                           {s.entity_id: s.display_name for s in available}, maximum=count,
                           preferred=[s.entity_id for s in available if s.team_id == actor.team_id],
                           prompt=f"{actor.display_name} uses {ctx.action.display_name}: choose up to {count} creatures to offer a repeated save.")
        chosen = [engine.state.actors[entity_id] for entity_id in selected]
    if not chosen:
        ctx.found_nothing(eff, f"{ctx.action.display_name}: no creatures selected." if eff.get("choose_targets")
                          else f"{ctx.action.display_name}: no creature in range bears a saving-throw effect to repeat.")
        return
    for subject in chosen:
        repeatable = _answerable(subject, eff)
        if not repeatable:
            continue  # An earlier recipient's save/reaction may have ended this effect already.
        if eff.get("choose_targets"):
            selected = _choose(ctx, subject, "effect", [iid for iid, c in repeatable],
                               {iid: f"{c.condition_id.removeprefix(PREFIX)} ({_save_of(c)['ability']}, DC {_save_of(c)['dc']})"
                                for iid, c in repeatable}, maximum=1, minimum=1,
                               preferred=[repeatable[0][0]],
                               prompt=f"{ctx.action.display_name} used by {actor.display_name}: {subject.display_name} may repeat one saving throw or decline.")
            if not selected:
                continue
            iid, condition = next(pair for pair in repeatable if pair[0] == selected[0])
        else:
            iid, condition = repeatable[0]
        save = _own_or(engine, subject, condition, eff["or_save"]) if eff.get("or_save") else _save_of(condition)
        dc = int(save["dc"])
        aided = eff.get("advantage")  # "no_higher": only against a source whose level is no higher than the user's; "lower_realm": whose realm is lower
        if aided in ("no_higher", "lower_realm"):
            from .effect_endings import source_cl
            from .unmaking import realm_index
            theirs, own = source_cl(ctx, condition), int(ctx.numbers.get("cl") or 0)
            aided = theirs <= own if aided == "no_higher" else realm_index(theirs) < realm_index(own)
        if eff.get("suppress") and (eff.get("rounds") or not (condition.data or {}).get("repeat_save")):
            # An effect that allows no repeated save: a Constitution save only quiets it until the end of its next turn, or for "rounds".
            if engine._roll_save(subject, "CON", dc, ctx.source,
                                 extra_mode="ADVANTAGE" if aided else None).total >= dc:
                from .effect_endings import suppress
                suppress(subject, "condition", iid, condition, engine=engine, rounds=eff.get("rounds") or 1)
            continue
        roll = engine._roll_save(subject, str(save["ability"]).upper(), dc, ctx.source, extra_mode="ADVANTAGE" if aided else None,
            roll_context={'source_actor_id': condition.source_actor_id,
                          'named': [condition.condition_id[len(PREFIX):]]})
        roll = roll.model_copy(update={"total": roll.total + ctx.formula(eff["bonus"])}) if eff.get("bonus") else roll
        if roll.total >= dc and iid in subject.conditions:
            subject.conditions.pop(iid)
            engine._append_event("CONDITION_REMOVED", ctx.source, actor_id=actor.entity_id, target_ids=(subject.entity_id,),
                                 payload={"condition_id": condition.condition_id, "instance_id": iid, "repeat_save": True})
            if subject is not actor and subject.team_id == actor.team_id and eff.get("on_removed"):
                from .typed_executor import run_effects

                run_effects(replace(ctx, targets=[subject], target=subject), eff["on_removed"])
            controller = engine.state.actors.get(condition.source_actor_id or "")
            if eff.get("source_damage") and controller is not None and controller is not subject and controller.active:
                # "an ejected possessor": the one who put the effect there takes the damage.
                from .typed_executor import block_damage

                block_damage(replace(ctx, targets=[controller], target=controller), {"type": "damage", "applies_to": "target", **eff["source_damage"]})
        elif roll.total < dc and eff.get("failed") == "suppress":  # quiet until the start of the user's next turn
            from .effect_endings import suppress
            suppress(subject, "condition", iid, condition, engine=engine, by=actor, at="start")
        elif roll.total < dc and eff.get("less_next"):  # what it deals next is less by this
            from .typed_executor import _effect_dice, _roll
            condition.data["less_next"] = _roll(ctx, ctx.dice(_effect_dice(ctx, eff["less_next"]), formula=eff["less_next"].get("formula")), "DAMAGE_REDUCTION")



def on_repeat_success(engine: Any, record: dict[str, Any]) -> None:
    if record.get("way") != "repeat_save":
        return
    from . import typed_executor as te

    holder = engine.state.actors.get(record.get("holder") or "")
    for hold in record.get("holds") or []:
        action = engine.action_catalog.get(str(hold.get("source") or "").split("#")[0])
        owner = engine.state.actors.get(hold.get("owner") or "")
        if action is None or owner is None or holder is None or not holder.active:
            continue
        typed = (action.parameters or {}).get("typed") or {}
        name = str(hold.get("condition_id") or "").removeprefix(PREFIX)
        rows = next((row["on_repeat_success"] for row in te._walk_rows(typed.get("effects") or [])
                     if row.get("type") == "condition" and str(row.get("condition") or "").lower() == name
                     and row.get("repeat_save") and row.get("on_repeat_success")), None)
        if rows:
            ctx = te.Context(engine, owner, action, getattr(engine, "_active_intent", None), typed, [holder], holder, {})
            te.run_effects(ctx, list(rows))

from typing import Any


# The modifier scopes this module implements. A row the compiler attaches itself is never seen here.
SAVE_SCOPES = {"own_path_features"}
WHEN = "failed_save"
# Economies factory_compiler.apply_modifiers deliberately skips; a rider on one of these is ours.
ACTIVATED = ("action", "bonus_action", "reaction")
RIDER = "save_trigger_rider"          # payload marker on a PASSIVE_TRIGGERED line, and the
                                     # parameters key on the feature's own compiled action
TURN_FLAG = "save_trigger_rider_turn"  # turn_flags key: "<prefix>:<feature_id>"
CHOICE_ID = "choice:needle.save_trigger_rider"


def _own_path_features(owned: Any) -> list[str]:
    """The Path/Subpath feature ids this character owns -- the "one of your Path or Subpath features"
    the print names, resolved once at compile time.

    The three record namespaces count (Path, Subpath, and the Spirit Awakening subpaths filed
    under ``tianxia.tradition``); an Aspect talent or a Foundation base ability is neither.
    """
    from .source_expressions import is_path_or_subpath_feature

    return sorted({str(fid) for fid in owned or [] if is_path_or_subpath_feature(fid)})


def _rider(action: Any, info: dict[str, Any]) -> dict[str, Any] | None:
    """The dropped modifier this feature's own action should carry, or None (the common case)."""
    typed = (action.parameters or {}).get("typed") or {}
    feature_id = str(typed.get("source") or "").split("#")[0]
    if not feature_id:
        return None
    mechanic = (info.get("mechanics") or {}).get(feature_id) or {}
    modifier = mechanic.get("modifier")
    if not modifier or str(modifier.get("when") or "") != WHEN:
        return None
    if str(modifier.get("scope") or "named") not in SAVE_SCOPES:
        return None
    if str((mechanic.get("activation") or {}).get("economy") or "") not in ACTIVATED:
        return None  # the compiler attaches this one itself; never a second implementation
    features = _own_path_features(info.get("owned_ids") or [])
    return {"feature": feature_id, "name": str(mechanic.get("name") or feature_id),
            "effects": list(modifier.get("effects") or []), "limit": str(modifier.get("limit") or "none"),
            "features": features}


def carry_save_trigger_rider(action: Any, info: dict[str, Any]) -> Any:
    """Hang the dropped modifier on the feature's own compiled action, so it is inert (no new
    button, no AI candidate) and lives exactly where the printed rider belongs."""
    rider = _rider(action, info)
    if not rider:
        return None
    return action.model_copy(update={"parameters": {**(action.parameters or {}), RIDER: rider}})


def _triggered_by(rider: dict[str, Any], source: str) -> bool:
    """The save must have been made against one of the owner's own Path/Subpath features."""
    text = str(source or "")
    return any(text == fid or text.endswith("." + fid) for fid in rider.get("features") or [])


def _in_live_area(engine: Any, action: Any, actor: Any, subject: Any) -> bool:
    """True while ``subject`` stands inside a live area the feature itself created."""
    from . import zones

    return any(zones._inside(engine, subject, zone) for zone in zones.typed_zones(engine)
               if zone.source_definition_id == action.source_definition_id and zone.owner_id == actor.entity_id)


def _spent(engine: Any, actor: Any, rider: dict[str, Any]) -> bool:
    limit = str(rider.get("limit") or "none")
    if limit not in ("once_per_turn", "once_per_round"):
        return False
    stamp = f"{engine.state.round_number}:{actor.turns_started}"
    return actor.turn_flags.get(f"{TURN_FLAG}:{rider['feature']}") == stamp


def _options(effect_type: str, actor: Any) -> list[str]:
    """The options the owner of ``effect_type`` offers a player for it, asked through the
    ``effect_choice`` hook, in the order to offer them: the character's own standing preference
    first, then the rest. An empty answer means nothing is chosen between, and nothing is asked."""
    return []


def _words(effect_type: str, option: str | None, target_name: str) -> str:
    """How one effect reads to a player, asked of the plug-in that owns that effect type through the
    ``effect_text`` hook. A type nobody describes has no words of its own here."""
    return ""


def _choice(ctx: Any, subject: Any, rider: dict[str, Any], trigger: str) -> str | None:
    """The player's choice of which effect the free clause imposes on ``subject``, or None when the
    rider's own effect names its effect.

    Free cost does not make the choice automatic: the player's standing preference is the option
    offered first rather than applied without asking, and an AI actor answers for itself
    (``needle.ask`` falls back to that first option when nobody is listening). The answer rides the
    choice checkpoint, so it is transported, retried and replayed like any other table choice.
    """
    from . import needle

    types = [str(row.get("type") or "") for row in rider["effects"]]
    options: list[str] = []
    for effect_type in types:
        for option in _options(effect_type, ctx.actor):
            if option not in options:
                options.append(option)
    if len(options) < 2:
        return None
    labels: dict[str, str] = {}
    for effect_type in types:
        for option in options:
            labels.setdefault(option, _words(effect_type, option, subject.display_name) or option)
    chosen = needle.ask(ctx.engine, ctx.intent,
                        needle.checkpoint_id(ctx.engine, "SAVE_TRIGGER_RIDER", rider["feature"], subject.entity_id),
                        ctx.actor, CHOICE_ID, options, labels=labels, preferred=options[:1],
                        prompt=f"{rider['name']}: {subject.display_name} failed the saving throw against "
                               f"{trigger} while standing in the area {rider['name']} created. Choose the effect "
                               f"it suffers. This costs you nothing.",
                        name=rider["name"], feature_id=rider["feature"], target_id=subject.entity_id)
    return chosen[0] if chosen else None


def _fire(ctx: Any, subject: Any, action: Any, rider: dict[str, Any]) -> None:
    """Impose the rider's own effects, attributed to the feature, keeping the save that triggered it
    as the context (so an effect that reads the failed save still sees the right one)."""
    from .typed_executor import Context, run_effects

    engine, actor = ctx.engine, ctx.actor
    trigger = str(getattr(ctx.action, "display_name", "") or rider["name"])
    option = _choice(ctx, subject, rider, trigger)
    rows = [{**row, **({"option": option} if option else {})} for row in rider["effects"]]
    said = "; ".join(text for text in (_words(str(row.get("type") or ""), option, subject.display_name)
                                       for row in rows) if text) or "one effect of your choosing"
    # PASSIVE_TRIGGERED is the engine's own "something resolved on its own" line (combat/zones.note), so a
    # saved fight reloads through the ordinary reducer instead of meeting a new event type it cannot rebuild.
    engine._append_event("PASSIVE_TRIGGERED", action.source_definition_id, actor_id=actor.entity_id,
                         target_ids=(subject.entity_id,),
                         payload={"text": f"{rider['name']}: {subject.display_name} failed the saving throw against "
                                          f"{trigger} while standing in the area {rider['name']} created, so at no "
                                          f"cost it suffers {said}.",
                                  RIDER: rider["feature"], "feature": rider["feature"]})
    run_effects(Context(engine, actor, action, ctx.intent, {**ctx.typed, "effects": rows},
                        [subject], subject, ctx.damage_cache, True, origin_save=ctx.origin_save,
                        save_geometry=ctx.save_geometry, effect_source=action.source_definition_id),
                rows)
    limit = str(rider.get("limit") or "none")
    if limit in ("once_per_turn", "once_per_round"):
        actor.turn_flags[f"{TURN_FLAG}:{rider['feature']}"] = f"{engine.state.round_number}:{actor.turns_started}"


def free_pressure_on_a_failed_save(ctx: Any, subject: Any, ability: str, named: Any, failed: bool) -> None:
    """The once-per-turn free ordinary Spiritual Pressure: on your own turn, a creature inside your
    live area finally fails a saving throw against one of your own Path or Subpath features."""
    engine = getattr(ctx, "engine", None)
    actor = getattr(ctx, "actor", None)
    if not failed or subject is None or actor is None or engine is None:
        return
    if not getattr(subject, "active", False):
        return
    if engine.state.current_actor_id != actor.entity_id:
        return  # "Once on each of your turns": a reaction you take on someone else's turn is not a trigger
    catalog = getattr(engine, "action_catalog", None) or {}
    for action in catalog.values():
        rider = (action.parameters or {}).get(RIDER)
        if not rider or action.owner_id != actor.entity_id:
            continue
        if not _triggered_by(rider, ctx.source):
            continue
        if not _in_live_area(engine, action, actor, subject) or _spent(engine, actor, rider):
            continue
        _fire(ctx, subject, action, rider)
        return  # "only once during the turn" is the row's limit, not per target
