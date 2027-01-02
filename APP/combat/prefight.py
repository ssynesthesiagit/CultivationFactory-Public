"""Buffs cast before a fight (2 persistent buffs at the beginning of the fights, for each entry). Rulings the same day: a buff qualifies when it lasts
10 minutes or longer (Melds included because they last up to an hour); its CP is paid from the
fighter's starting pool; at most one of the two uses Concentration (as many as the fighter may hold at once, by its
Cultivation Level, since several Concentrations were allowed the same day: combat/concentration.py); the AI picks its best
two for every fighter, and the player may change them when setting up the fight.

- options(): the buffs a compiled character may start with, stored in its bundle ("prefight": {"options", "picks",
  "chosen"}) by combat/factory_compiler.py. A qualifying buff helps its user or an ally (no attack, save, damage, forced
  movement, summon, area to place or door to seal) and lasts 10 minutes or longer.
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
_HARMFUL = {"attack", "save", "damage", "extra_damage", "forced_movement", "zone", "summon", "teleport", "movement",
            "object_damage", "seal_object", "spatial_absence"}  # a door or another thing to choose; out of the fight
_LONG_KINDS = {"hours", "days", "until_long_rest", "until_short_rest", "until_dispelled", "permanent"}


def _long(duration: dict[str, Any] | None) -> bool:
    duration = duration or {}
    kind, amount = str(duration.get("kind") or ""), duration.get("amount")
    if kind in _LONG_KINDS:
        return True
    return kind == "minutes" and isinstance(amount, (int, float)) and amount >= 10


def is_rite(mechanic: dict[str, Any]) -> bool:
    """A rite that does something and lasts 10 minutes or longer: the only time to cast it is before the fight."""
    return bool(mechanic.get("effects") or mechanic.get("options")) and _long(mechanic.get("duration"))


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
        if any(e.get('type') in {'confirm_anchor', 'drop_item', 'take_weapon', 'pickup_item', 'recover_weapon', 'equipment_grip', 'handle_item'}
               or (e.get('type') == 'condition' and str(e.get('condition', '')).split('.')[-1]
                   in {'disarmed', 'unconscious', 'incapacitated'})
               or {**rules()['conditions'].get(f"state.{e.get('state')}", {}), **(e.get('condition_data') or {}).get('rule', {})}.get('no_attacks')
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
                                     payload={"rider": "A buff cast before the fight did not take effect.",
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
    if engine.fight_rules:
        from .speech import voiceless
        picks = [pick for pick in picks if voiceless(engine, actor, None, engine.action_catalog[pick]) is not False
                 and not any(amount and typed_executor.cp_locked(actor, pool) for pool, amount in by_id[pick]["costs"])]
    if not picks or not actor.active:
        return
    engine._append_event("PASSIVE_TRIGGERED", SOURCE, actor_id=actor.entity_id, target_ids=(actor.entity_id,),
                         payload={"trigger": f"Cast before the fight: {', '.join(by_id[pick]['name'] for pick in picks)}"})
    from .alternative_payments import legacy_option_start
    from .state_events import record_zone_update
    from .turn_uses import spend_nick_extra_attack
    there = set(engine.state.zones)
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
        effects = [copy.deepcopy(row) for row in typed.get("effects") or [] if row.get("type") != "confirm_anchor"]
        # Cast on itself before the fight (an ally buff too: its allies' picks are their own). A rite with an area
        # reaches its user's side standing in it.
        size = (typed.get("area") or {}).get("size_ft")
        side = [other for other in engine.state.actors.values()
                if other.team_id == actor.team_id and other.active and engine._distance_actor_to_actor(actor, other) <= size] if size else []
        ctx = typed_executor.Context(engine, actor, action, None, typed, side or [actor], None if size else actor)
        if option["concentration"]:
            engine._start_concentration(actor, action.source_definition_id)
        if delay := next((e for e in effects if e["type"] == "dormant_until"), None):
            from . import zones
            spec = typed["zone_spec"]
            trigger = {"on": [delay["on"]], "who": delay["who"], "first_entrant": True,
                       "effects": [{"type": "awaken_area", "then": [e for e in effects if e is not delay and e["type"] != "zone"]}]}
            zones.create(ctx, {**spec, "name": action.display_name, "duration": delay["duration"],
                               "profile": {}, "inside": [], "triggers": [trigger]})
        else:
            typed_executor.run_effects(ctx, effects)
    for zone in engine.state.zones.values():
        if zone.zone_id not in there:  # laid well before the first blow: it has stood for a minute
            zone.created_round -= 10
            record_zone_update(engine, zone)


# Shared Spirit tradition helpers
_STARTS = "_c8_activation_starts"


def note_activation_start(engine: Any, actor: Any, action: Any) -> None:
    from .paid_relocation import preserve_pending
    preserve_pending(engine, _STARTS)
    engine.__dict__.setdefault(_STARTS, {})[(actor.entity_id, action.source_definition_id)] = len(engine.events)
    return None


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
    if actor.summon:  # a creature that does nothing of its own is its summoner's work, and as good
        return numbers(engine, engine.state.actors[actor.summon["owner"]])
    return {"pb": 2, "save_dc": 10, "key_mod": 0, "cl": 1}


def remove(engine: Any, holder: Any, condition: Any, reason: str) -> None:
    for iid, held in list(holder.conditions.items()):
        if held is condition:
            holder.conditions.pop(iid)
            engine._append_event("CONDITION_REMOVED", held.source_definition_id, actor_id=held.source_actor_id,
                                 target_ids=(holder.entity_id,), payload={"condition_id": held.condition_id, "instance_id": iid, "reason": reason})


def pick_creature(engine: Any, intent: Any, chooser: Any, creatures: list[Any], *, checkpoint: str, choice_id: str, prompt: str,
                  name: str, feature_id: str, preferred: Any = None) -> Any:
    from . import needle

    creatures = [creature for creature in creatures if creature is not None]
    if not creatures:
        return None
    by_id = {creature.entity_id: creature for creature in creatures}
    first = preferred.entity_id if preferred is not None and preferred.entity_id in by_id else creatures[0].entity_id
    chosen = needle.ask(engine, intent, needle.checkpoint_id(engine, checkpoint, feature_id), chooser, choice_id, list(by_id),
                        labels={key: creature.display_name for key, creature in by_id.items()}, prompt=prompt, preferred=[first],
                        allow_decline=False, name=name, feature_id=feature_id,
                        default="first")
    return by_id.get(chosen[0]) if chosen else None


# ------------------------------------------------------------------------------------------ what a placed condition remembers
# ------------------------------------------------------------------------------------------ suppressed until the end of its next turn
SUPPRESSED = "condition:typed.spirit_suppressed"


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
