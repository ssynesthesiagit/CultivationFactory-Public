"""Buffs cast before a fight (2 persistent buffs at the beginning of the fights, for each entry). Rulings the same day: a buff qualifies when it lasts
10 minutes or longer (Melds included because they last up to an hour); its CP is paid from the
fighter's starting pool; at most one of the two uses Concentration (as many as the fighter may hold at once, by its
Cultivation Level, since several Concentrations were allowed the same day: combat/concentration.py); the AI picks its best
two for every fighter, and the player may change them when setting up the fight.

- options(): the buffs a compiled character may start with, stored in its bundle ("prefight": {"options", "picks",
  "chosen"}) by combat/factory_compiler.py. A qualifying buff helps its user or an ally (no attack, save, damage, forced
  movement, summon or area to place) and lasts 10 minutes or longer.
- choose() / validate(): the AI's two picks, and a player's picks checked against the rules above (no more CP than the
  fighter starts with).
- cast_all(): as the match is made (Gate2Engine.__init__, after the first turn starts), every fighter's picks are paid
  and take effect through the engine's evented methods; they are part of the match's genesis, so a saved fight keeps them.
"""

from __future__ import annotations

import copy
import json
from typing import Any

MAX_PICKS = 2
SOURCE = "system:prefight"
_HARMFUL = {"attack", "save", "damage", "extra_damage", "forced_movement", "zone", "summon", "teleport", "movement"}
_LONG_KINDS = {"hours", "days", "until_long_rest", "until_short_rest", "until_dispelled", "permanent"}


def _long(duration: dict[str, Any] | None) -> bool:
    duration = duration or {}
    kind, amount = str(duration.get("kind") or ""), duration.get("amount")
    if kind in _LONG_KINDS:
        return True
    return kind == "minutes" and isinstance(amount, (int, float)) and amount >= 10


def is_rite(mechanic: dict[str, Any]) -> bool:
    """A rite that does something and lasts 10 minutes or longer: the only time to cast it is before the fight."""
    return mechanic.get("coverage") in ("FULL", "CORE_WITH_RIDERS") and bool(mechanic.get("effects") or mechanic.get("options")) and _long(mechanic.get("duration"))


def _walk(effects: Any):
    for effect in effects or []:
        if isinstance(effect, dict):
            yield effect
            if effect.get("type") == "on_event":  # what a gift adds to a later hit does no harm when it is given
                continue
            for key in ("on_hit", "on_miss", "on_fail", "on_success", "effects"):
                yield from _walk(effect.get(key))


def _duration_text(duration: dict[str, Any] | None, concentration: bool) -> str:
    duration = duration or {}
    amount, kind = duration.get("amount"), str(duration.get("kind") or "").replace("_", " ")
    text = f"{amount} {kind[:-1] if amount == 1 and kind.endswith('s') else kind}" if amount else kind
    return f"{'Concentration, ' if concentration else ''}{text}".strip(", ")


def options(actions: list[Any], actor_id: str) -> list[dict[str, Any]]:
    """The buffs this fighter may start a fight with, in the order its actions compiled."""
    from .typed_executor import rules

    out, cast = [], []  # cast: what each listed buff does and how long, beside its costs
    for action in actions:
        parameters = action.parameters or {}
        typed = parameters.get("typed")
        if action.owner_id != actor_id or action.resolution_kind != "TYPED" or not isinstance(typed, dict):
            continue
        if str(action.economy.value if hasattr(action.economy, "value") else action.economy) not in ("ACTION", "BONUS_ACTION", "NONE"):
            continue
        costs = [[resource, int(amount)] for resource, amount in action.costs]
        # Pre-fight preparation lists the same executable variants as combat.
        presentation = {"variant": action.variant.model_dump(mode="json")} if action.variant is not None else {}
        if parameters.get("player_only") or parameters.get("inert"):
            continue  # a free choice toggle, or an ability combat runs nothing for
        rite = parameters.get("before_fight")  # too long for a fight: it may ready the ground around its user, or bind a foe beforehand
        if action.target_kind not in ("SELF", "ALLY", "ALLY_OR_SELF") or not rite and (typed.get("area") or typed.get("zone_spec")):
            continue
        if not _long(typed.get("duration")) or not rite and any(effect.get("type") in _HARMFUL for effect in _walk(typed.get("effects"))):
            continue
        # Before a fight the time an action takes is nothing: a quicker way to the same buff (Rapid Meld) is not a second choice.
        does = (typed.get("effects"), typed.get("duration"))
        if any(does == other and all(cost in costs for cost in cheaper) for other, cheaper in cast):
            continue
        cast.append((does, costs))
        concentration = bool((typed.get("duration") or {}).get("concentration"))
        out.append({"action_id": action.source_definition_id, "name": action.display_name, "concentration": concentration,
                    "costs": costs, **presentation, "duration": _duration_text(typed.get("duration"), concentration),
                    "description": _description(action, typed, parameters, costs), "gives": _gives(typed.get("effects"))})
        # Keep legal player choices; equipment changes and combat-disabling
        # forms require a deliberate choice rather than an automatic buff.
        if any(e.get('type') in {'drop_item', 'take_weapon', 'pickup_item', 'recover_weapon', 'equipment_grip', 'handle_item'}
               or (e.get('type') == 'condition' and str(e.get('condition', '')).split('.')[-1]
                   in {'disarmed', 'unconscious', 'incapacitated'})
               or (e.get('state') and rules()['conditions'].get(f"state.{e['state']}", {}).get('no_attacks'))
               for e in _walk(typed.get('effects'))):
            out[-1]['ai_eligible'] = False
    return out


def _description(action: Any, typed: dict[str, Any], parameters: dict[str, Any], costs: list[list[Any]]) -> str:
    """The public shared action text for the compiled choice and selected talent."""
    from .action_text import describe_action

    row = {"source_definition_id": action.source_definition_id, "display_name": action.display_name, "costs": costs,
           "parameters": {**parameters, "typed": typed}}
    return describe_action(row)


def _gives(effects: Any) -> list[str]:
    """What the buff leaves on the fighter: the senses and conditions by name, anything else as its own row."""
    return [named if named not in (None, "none") else json.dumps(effect, sort_keys=True)
            for effect in effects or [] for named in (effect.get("sense") or effect.get("condition"),)]


def _affordable(picked: list[dict[str, Any]], pools: dict[str, int]) -> bool:
    spent: dict[str, int] = {}
    for option in picked:
        for resource, amount in option["costs"]:
            spent[resource] = spent.get(resource, 0) + int(amount)
    return all(spent[resource] <= int(pools.get(resource, 0)) for resource in spent)


def validate(picks: list[str], offered: list[dict[str, Any]], pools: dict[str, int], max_concentration: int = 1) -> list[str]:
    """A player's picks, checked; raises ValueError with the reason."""
    by_id = {option["action_id"]: option for option in offered}
    unknown = [pick for pick in picks if pick not in by_id]
    if unknown:
        raise ValueError("That choice is not available for this fighter before the fight.")
    picked = [by_id[pick] for pick in dict.fromkeys(picks)]
    if len(picked) > MAX_PICKS:
        raise ValueError(f"At most {MAX_PICKS} buffs before a fight.")
    if sum(1 for option in picked if option["concentration"]) > max_concentration:
        raise ValueError("At most one of them may use Concentration." if max_concentration == 1
                         else f"At most {max_concentration} of them may use Concentration.")
    if not _affordable(picked, pools):
        raise ValueError("Not enough CP to have cast them before the fight.")
    return [option["action_id"] for option in picked]


def choose(offered: list[dict[str, Any]], pools: dict[str, int], max_concentration: int = 1) -> list[str]:
    """The AI's two: buffs without Concentration first, then with it, costlier first; never a second one that gives only what
    it already has."""
    offered = sorted((option for option in offered if option.get('ai_eligible', True)),
                     key=lambda option: (option["concentration"], -sum(amount for resource, amount in option["costs"] if not resource.startswith("resource:uses.")),
                                         option["name"]))
    picked: list[dict[str, Any]] = []
    for option in offered:
        trial = [*picked, option]
        if len(trial) > MAX_PICKS or sum(1 for row in trial if row["concentration"]) > max_concentration \
                or {*option["gives"]} <= {name for row in picked for name in row["gives"]}:
            continue
        if _affordable(trial, pools):
            picked = trial
    return [option["action_id"] for option in picked]


def starting_pools(bundle: dict[str, Any]) -> dict[str, int]:
    return {row["resource_id"]: int(row.get("initial") or 0) for row in (bundle.get("actor_template") or {}).get("resources") or []}


def cast_all(engine: Any) -> None:
    """Every fighter's picks, once, as the match is made. Plug-ins' event hooks do not see them (they are the fight's
    starting state, the same whether the engine is made by the combat service or directly); a pick that fails to cast is
    left to the GM rather than stopping the fight."""
    held = engine.__dict__.get("_ext_in_event", False)
    engine._ext_in_event = True
    try:
        for bundle in getattr(engine, "typed_bundle_documents", ()) or ():
            actor = engine.state.actors.get(bundle.get("actor_id"))
            if actor is None or not (bundle.get("prefight") or {}).get("picks"):
                continue
            try:
                cast(engine, actor, bundle)
            except Exception as exc:  # noqa: BLE001 -- a buff that fails is the GM's, not the end of the fight
                engine._append_event("GM_RIDER", SOURCE, actor_id=actor.entity_id, target_ids=(actor.entity_id,),
                                     payload={"rider": "A buff cast before the fight did not take effect; the GM applies it.",
                                              "error_type": type(exc).__name__})
    finally:
        engine._ext_in_event = held


def cast(engine: Any, actor: Any, bundle: dict[str, Any]) -> None:
    """Pay for and cast this fighter's picks. A
    Concentration buff starts its Concentration."""
    from . import typed_executor

    prefight = bundle.get("prefight") or {}
    by_id = {option["action_id"]: option for option in prefight.get("options") or []}
    picks = [pick for pick in prefight.get("picks") or [] if pick in by_id and pick in engine.action_catalog]
    if not picks or not actor.active:
        return
    engine._append_event("PASSIVE_TRIGGERED", SOURCE, actor_id=actor.entity_id, target_ids=(actor.entity_id,),
                         payload={"trigger": f"Cast before the fight: {', '.join(by_id[pick]['name'] for pick in picks)}"})
    from .alternative_payments import legacy_option_start
    from .turn_uses import spend_nick_extra_attack
    for pick in picks:
        option, action = by_id[pick], engine.action_catalog[pick]
        for resource, amount in option["costs"]:
            engine._spend_resource(actor, resource, int(amount), SOURCE)

        # A pre-fight cast is still a technique activation: the engine handles
        # general activation costs such as consumed formulae before its effects.
        if any((legacy_option_start(engine, actor, action), note_activation_start(engine, actor, action),
                spend_nick_extra_attack(engine, actor, action))):
            continue
        typed = dict(action.parameters.get("typed") or {})
        typed["numbers"] = dict(typed.get("numbers") or {})
        effects = copy.deepcopy(typed.get("effects") or [])
        # Cast on itself before the fight (an ally buff too: its allies' picks are their own). A rite with an area
        # reaches its user's side standing in it.
        size = (typed.get("area") or {}).get("size_ft")
        side = [other for other in engine.state.actors.values()
                if other.team_id == actor.team_id and other.active and engine._distance_actor_to_actor(actor, other) <= size] if size else []
        ctx = typed_executor.Context(engine, actor, action, None, typed, side or [actor], None if size else actor)
        if option["concentration"]:
            engine._start_concentration(actor, action.source_definition_id)
        typed_executor.run_effects(ctx, effects)


# Moved from combat/ext/spirit_traditions.py (engine-in fold): shared Spirit tradition helpers.
_STARTS = "_c8_activation_starts"


def feature_of(action: Any) -> str:
    typed = ((getattr(action, "parameters", None) or {}).get("typed") or {}) if action is not None else {}
    return str(typed.get("option_of") or typed.get("source") or "")


def proficient_weapon(typed: dict[str, Any]) -> bool:
    """True when a compiled attack row is a weapon attack the owner is proficient with.

    Several printed Spirit features qualify a rider with "a weapon you are proficient with" (Flow After the
    Strike; a Martial Strike on the Compass Strike). The compiler already records the character's own training on
    every compiled weapon row (``factory_compiler._weapon_proficiency`` writes ``proficient`` next to ``weapon``),
    so the table reads that field instead of counting every compiled weapon attack as qualified. Rows that carry
    no ``weapon`` are unarmed strikes, natural weapons or techniques, which need no proficiency and return False
    here only because they are never weapon rows; callers that accept those kinds test for them first.
    """
    return bool(typed.get("weapon")) and typed.get("proficient") is not False


def note_activation_start(engine: Any, actor: Any, action: Any) -> None:
    from .paid_relocation import preserve_pending
    preserve_pending(engine, _STARTS)
    engine.__dict__.setdefault(_STARTS, {})[(actor.entity_id, action.source_definition_id)] = len(engine.events)
    return None


def activation_events(engine: Any, ctx: Any) -> list[Any]:
    start = (engine.__dict__.get(_STARTS) or {}).get((ctx.actor.entity_id, ctx.source))
    return list(engine.events[start:]) if start is not None else []


def damaged_by(engine: Any, ctx: Any) -> list[Any]:
    out: list[Any] = []
    for event in activation_events(engine, ctx):
        if event.event_type != "DAMAGE_COMMITTED" or event.source_definition_id != ctx.source:
            continue
        payload = event.payload or {}
        if int(payload.get("hp_damage") or 0) + int(payload.get("temporary_hp_absorbed") or 0) <= 0:
            continue
        for target_id in event.target_ids:
            creature = engine.state.actors.get(target_id)
            if creature is not None and creature is not ctx.actor and creature not in out:
                out.append(creature)
    return out


_CHANGED = {"DAMAGE_COMMITTED", "CONDITION_APPLIED", "MODIFIER_APPLIED", "HEALING_APPLIED", "TEMP_HP_GRANTED"}


def affected_by(engine: Any, ctx: Any) -> list[Any]:
    out: list[Any] = [creature for creature in ctx.targets if creature is not None and creature is not ctx.actor]
    for event in activation_events(engine, ctx):
        if event.event_type not in _CHANGED or event.source_definition_id != ctx.source:
            continue
        for target_id in event.target_ids:
            creature = engine.state.actors.get(target_id)
            if creature is not None and creature is not ctx.actor and creature not in out:
                out.append(creature)
    return out


def context(engine: Any, actor: Any, action: Any, targets: list[Any], numbers: dict[str, Any] | None = None, intent: Any = None) -> Any:
    from . import typed_executor

    typed = dict((action.parameters or {}).get("typed") or {})
    if numbers is not None:
        typed["numbers"] = dict(numbers)
    return typed_executor.Context(engine, actor, action, intent if intent is not None else engine._active_intent, typed,
                                  list(targets), targets[0] if len(targets) == 1 else None, {})


def numbers(engine: Any, actor: Any) -> dict[str, Any]:
    """The actor's compiled cultivation numbers (Proficiency Bonus, Cultivation Save DC, key modifier, CL), read from any of its typed
    actions -- for reactions and triggered riders that have no action of their own."""
    for action_id in actor.action_ids:
        action = engine.action_catalog.get(action_id)
        found = (((action.parameters or {}).get("typed") or {}).get("numbers") if action is not None else None) or {}
        if found.get("save_dc"):
            return dict(found)
    return {"pb": 2, "save_dc": 10, "key_mod": 0, "cl": 1}


def feature_action(engine: Any, actor: Any, feature: str) -> Any:
    """Return the primary compiled feature action, then a derived action or stand-in.

    Spirit tradition repeat saves and triggered riders use this helper. Derived
    actions can carry the same typed source (for example a feature's upkeep
    options); prefer the compiled id ending in the full feature id so repeat
    saves retain the originating feature's numbers and event identity.
    """
    for action_id in actor.action_ids:
        action = engine.action_catalog.get(action_id)
        if action is not None and feature_of(action) == feature and action_id.endswith(feature):
            return action
    for action_id in actor.action_ids:
        action = engine.action_catalog.get(action_id)
        if action is not None and feature_of(action) == feature:
            return action
    base = next(iter(engine.action_catalog.values()))
    return base.model_copy(update={"source_definition_id": feature, "display_name": feature.rsplit(".", 1)[-1].replace("_", " ").title(),
                                   "parameters": {"typed": {"numbers": numbers(engine, actor), "effects": [], "riders": []}}})


def action_named(engine: Any, actor: Any, name: str) -> Any:
    return next((engine.action_catalog[a] for a in actor.action_ids if a in engine.action_catalog and engine.action_catalog[a].display_name == name), None)


def run_action(engine: Any, actor: Any, action: Any, target: Any, intent: Any, effects: list[Any] | None = None) -> None:
    from . import typed_executor

    typed = dict((action.parameters or {}).get("typed") or {})
    typed["numbers"] = dict(typed.get("numbers") or {})
    ctx = typed_executor.Context(engine, actor, action, intent if intent is not None else engine._active_intent, typed, [target], target, {})
    typed_executor.run_effects(ctx, effects if effects is not None else typed.get("effects") or [])


def drop_held(engine: Any, chooser: Any, holder: Any, feature: str, intent: Any = None, *, triggering_command: str = "") -> bool:
    """Choose a real, removable held object and journal its ordinary dropped state."""
    from . import needle, carry

    items = [item for item in carry.held_possessions(engine, holder)
             if not any(item.get(flag) for flag in ("artifact", "soul_bound", "fused", "protected", "sealed"))]
    if not items:
        from .history_feed import note
        note(engine, feature, chooser, f"{holder.display_name} has no removable held object.", (holder.entity_id,))
        return False
    options = {str(item["object"]): item for item in items}
    ability = getattr(engine.action_catalog.get(feature), "display_name", None) or feature.rsplit(".", 1)[-1].replace("_", " ").title()
    trigger = f" after {triggering_command}" if triggering_command else ""
    picked = needle.ask(engine, intent or engine._active_intent,
        needle.checkpoint_id(engine, "SPIRIT_DROP", holder.entity_id), chooser,
        "choice:needle.spirit.drop", list(options),
        labels={key: str(item.get("name") or "Object") for key, item in options.items()},
        preferred=list(options)[:1], name=f"{ability}: drop a held object", feature_id=feature,
        target_id=holder.entity_id,
        prompt=f"{ability}{trigger}: choose one held object for {holder.display_name} to drop at its feet; no extra cost.")
    return bool(picked and carry.drop_held_object(engine, holder, options[picked[0]], source=feature, by=chooser))


def save(ctx: Any, subject: Any, ability: str, on_fail: list[Any] | None = None, on_success: list[Any] | None = None) -> bool:
    from . import typed_executor

    before = len(ctx.engine.events)
    sub = context(ctx.engine, ctx.actor, ctx.action, [subject], ctx.numbers, ctx.intent)
    typed_executor.block_save(sub, {"type": "save", "ability": ability, "applies_to": "target", "on_fail": on_fail or [], "on_success": on_success or []})
    # Consequences can themselves cause a save by this subject (for example,
    # damage prompts a Concentration save). Read the requested save, not that
    # later, unrelated roll.
    reasons = {f"SAVE:{sub.source}:{choice}" for choice in ability.upper().split("_OR_")}
    rolled = [e for e in ctx.engine.events[before:] if e.event_type == "SAVE_ROLLED"
              and e.actor_id == subject.entity_id and (e.payload or {}).get("reason") in reasons]
    if not rolled:
        return False
    payload = rolled[0].payload or {}
    if "success" in payload:
        return not payload["success"]
    return int((payload.get("roll") or payload).get("total") or 0) < int(payload.get("dc") or 0)


def remove(engine: Any, holder: Any, condition: Any, reason: str) -> None:
    for iid, held in list(holder.conditions.items()):
        if held is condition:
            holder.conditions.pop(iid)
            engine._append_event("CONDITION_REMOVED", held.source_definition_id, actor_id=held.source_actor_id,
                                 target_ids=(holder.entity_id,), payload={"condition_id": held.condition_id, "instance_id": iid, "reason": reason})


def pick_creature(engine: Any, intent: Any, chooser: Any, creatures: list[Any], *, checkpoint: str, choice_id: str, prompt: str,
                  name: str, feature_id: str, preferred: Any = None, allow_decline: bool = False) -> Any:
    from . import needle

    creatures = [creature for creature in creatures if creature is not None]
    if not creatures:
        return None
    by_id = {creature.entity_id: creature for creature in creatures}
    first = preferred.entity_id if preferred is not None and preferred.entity_id in by_id else creatures[0].entity_id
    chosen = needle.ask(engine, intent, needle.checkpoint_id(engine, checkpoint, feature_id), chooser, choice_id, list(by_id),
                        labels={key: creature.display_name for key, creature in by_id.items()}, prompt=prompt, preferred=[first],
                        allow_decline=allow_decline, name=name, feature_id=feature_id,
                        default="decline" if allow_decline and preferred is None else "first")
    return by_id.get(chosen[0]) if chosen else None


def can_react(actor: Any) -> bool:
    """Shared predicate (typed_reactions.can_react) without a row: honors reaction denial, SUPPRESS and disabling rules."""
    from .typed_reactions import can_react as shared

    return shared(None, actor)


def plain_difficult(engine: Any) -> set[tuple[int, int]]:
    from . import zones

    return {(cell.x, cell.y) for zone in zones.map_zones(engine) if zone.trigger_profile.get("difficult") for cell in zone.affected_cells}


def routes(engine: Any, actor: Any, feet: int, *, through: tuple[Any, ...] = (), ignore_plain_difficult: bool = False,
           all_creatures: bool = False) -> dict[Any, tuple[tuple[Any, ...], int]]:
    """Legal unoccupied ends within ``feet`` of ``actor`` and the route to each (the start itself, with an empty route, included)."""
    occupied = engine._occupied_cells_except(actor.entity_id)
    passable = set() if all_creatures else set(occupied)
    for creature in through:
        passable -= set(engine._actor_cells(creature))
    difficult = engine._hostile_difficult_cells(actor)
    if ignore_plain_difficult:
        difficult = difficult - plain_difficult(engine)
    footprint = engine._footprint(actor)
    found = engine.grid.reachable(actor.position, movement_ft=feet, occupied_cells=passable, difficult_cells=difficult, footprint=footprint)
    out = {actor.position: ((actor.position,), 0)}
    for cell, (path, cost) in found.items():
        if cost <= feet and cell != actor.position and engine.grid.placement_legal(cell, footprint=footprint, occupied_cells=occupied):
            out[cell] = (tuple(path), int(cost))
    return out


def choose_route(engine: Any, actor: Any, options: dict[Any, tuple[tuple[Any, ...], int]], intent: Any, *, checkpoint: str, prompt: str,
                  name: str, feature: str, preferred: Any = None, stay: bool = True,
                  target_id: str | None = None) -> tuple[Any, ...] | None:
    from . import needle

    ordered = sorted(options, key=lambda cell: (cell != preferred, options[cell][1], cell.y, cell.x))  # the preferred square first
    ids = [needle.cell_id(cell) for cell in ordered if stay or cell != actor.position][:48]
    labels = {needle.cell_id(cell): (f"Move to {cell.x},{cell.y} ({options[cell][1]} ft)" if cell != actor.position else "Stay where you are")
              for cell in ordered}
    first = needle.cell_id(preferred) if preferred is not None else needle.cell_id(actor.position)
    chosen = needle.ask(engine, intent, needle.checkpoint_id(engine, checkpoint, actor.entity_id), actor, f"choice:needle.{checkpoint.lower()}",
                        ids, labels=labels, prompt=prompt, preferred=[first] if first in ids else [], allow_decline=True,
                        default="first", name=name, feature_id=feature, target_id=target_id)
    if not chosen:
        return None
    cell = needle.position_of(chosen[0])
    found = next((path for spot, (path, _cost) in options.items() if spot == cell), None)
    return found if found and len(found) > 1 else None


# ------------------------------------------------------------------------------------------ what a placed condition remembers
_DATA = "c8_round_data:"


def _instance_id(holder: Any, condition: Any) -> str | None:
    return next((key for key, held in holder.conditions.items() if held is condition), None)


def data_of(holder: Any, condition: Any) -> dict[str, Any]:
    """A placed condition's data together with what ``set_data`` changed since it was placed."""
    iid = _instance_id(holder, condition)
    extra = holder.turn_flags.get(_DATA + iid) if iid is not None else None
    return {**(condition.data or {}), **(extra or {})}


def set_data(holder: Any, condition: Any, **changes: Any) -> None:
    """Change what a placed condition remembers (successful saves so far, "used once", the round it was last used). A saved fight is
    replayed from its events, and a condition's data is recorded only by the commit that placed it, so changing ``condition.data`` later
    is lost on reload (the replay then fails its state check). The changes are kept on the holder's turn flags instead: every commit
    records them, and a key holding "_round_" survives the start of the holder's turns (gate2_engine._system_start_turn)."""
    iid = _instance_id(holder, condition)
    if iid is not None:
        key = _DATA + iid
        holder.turn_flags[key] = {**(holder.turn_flags.get(key) or {}), **changes}


# ------------------------------------------------------------------------------------------ suppressed until the end of its next turn
SUPPRESSED = "condition:typed.spirit_suppressed"


def suppress(engine: Any, holder: Any, condition: Any, source: str, by: str, why: str, *, clock: Any = None, this_turn: bool = False) -> None:
    """Suppress one condition instance "until the end of the creature's next turn" (Echo Scribe's Rewrite the Margin, Grief Eater's Eat
    the Bitter Memory): taken off now, put back at the end of its next turn with its own remaining time (combat/ext/suppressed_effects.py).
    ``this_turn``: back at the end of the current turn of the clock creature instead (Well of Hours' Friendly Current, "until the end of
    the turn")."""
    from .effect_endings import lifetime

    iid = next((key for key, held in holder.conditions.items() if held is condition), None)
    if iid is None:
        return
    lifetime_clock = lifetime(engine, holder, condition)
    holder.conditions.pop(iid)
    engine._append_event("CONDITION_REMOVED", condition.source_definition_id, actor_id=by, target_ids=(holder.entity_id,),
                         payload={"condition_id": condition.condition_id, "instance_id": iid, "reason": "SUPPRESSED"})
    keeper = clock if clock is not None else holder  # whose next turn it lasts through ("until the end of your next turn": the user's)
    engine._apply_condition(holder, SUPPRESSED, source, by, expires_on="UNTIL_REMOVED",
                            data={"condition": condition.model_dump(mode="json"), "lifetime": lifetime_clock, "clock_actor": keeper.entity_id,
                                  "restore_after_turn": int(keeper.turns_started) + (0 if this_turn else 1),
                                  "label": f"{condition.condition_id.rsplit('.', 1)[-1].replace('_', ' ').title()} suppressed until the end of "
                                           f"{'this' if this_turn else 'its next'} turn ({why})"})


def restore_suppressed(engine: Any, ending: Any, *, nominal: bool = False) -> None:
    from .effect_endings import restore, saved_lifetime
    from .effect_endings import custom_turn_due

    for holder in list(engine.state.actors.values()):
        for iid, held in list(holder.conditions.items()):
            data = held.data or {}
            if held.condition_id != SUPPRESSED or str(data.get("clock_actor") or holder.entity_id) != ending.entity_id \
                    or not custom_turn_due(ending, int(data.get("restore_after_turn") or 0),
                                           holder.turn_flags, iid, nominal=nominal):
                continue  # until the end of the clock creature's next turn
            holder.conditions.pop(iid)
            engine._append_event("CONDITION_REMOVED", held.source_definition_id, actor_id=held.source_actor_id, target_ids=(holder.entity_id,),
                                 payload={"condition_id": SUPPRESSED, "instance_id": iid, "reason": "ENDED"})
            restore(engine, holder, data.get("condition") or {}, saved_lifetime(holder, held))


def nominal_suppression(engine: Any, actor: Any, checkpoint: str) -> None:
    if checkpoint == "END_OF_TURN":
        restore_suppressed(engine, actor, nominal=True)


# ------------------------------------------------------------------------------------------ a condition that waits, then lands
LANDING = "_c8_delayed_landing"


def delay_condition(ctx: Any, effect_row: dict[str, Any], name: str) -> dict[str, Any]:
    """What to keep of a typed condition held back now and applied later (Fate Reader's Borrowed Ending, Grief Eater's Hold the Door)."""
    import copy
    return {"condition": name, "row": copy.deepcopy(effect_row), "source": ctx.source, "source_actor": ctx.actor.entity_id}


def landing(engine: Any, holder: Any) -> bool:
    """True while a delayed condition is being applied to ``holder`` (so no delaying reaction answers it again)."""
    return engine.__dict__.get(LANDING) == holder.entity_id


def land_delayed_condition(engine: Any, holder: Any, data: dict[str, Any]) -> bool:
    """Apply a delayed condition from its original source; False (nothing applied) when that creature is gone."""
    from . import typed_executor

    source = engine.state.actors.get(str(data.get("source_actor") or ""))
    if source is None or not source.active or not holder.active:
        return False
    action = engine.action_catalog.get(str(data.get("source") or "")) or feature_action(engine, source, str(data.get("source") or ""))
    typed = dict((action.parameters or {}).get("typed") or {})
    typed["numbers"] = dict(typed.get("numbers") or numbers(engine, source))
    ctx = typed_executor.Context(engine, source, action, engine._active_intent, typed, [holder], holder, {})
    engine.__dict__[LANDING] = holder.entity_id
    try:
        typed_executor.block_condition(ctx, dict(data.get("row") or {"type": "condition", "applies_to": "target", "condition": data.get("condition")}))
    finally:
        engine.__dict__.pop(LANDING, None)
    return True
