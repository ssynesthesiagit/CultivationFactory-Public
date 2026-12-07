"""Shared engine seams that grew up in the Piercing Needle add-on: Martial Focus spending and regaining, the
``choice:needle.*`` choice transport (ask / ask_movement / answered / checkpoint_id and the choice_options /
choice_reactors hooks), actor numbers and Save DC readers, timed conditions, grid cell options and free evented
steps, the fencer's melee weapon action, and the row-driven ``needle_reposition`` effect.

The old add-on (Exploits, Martial Domains, Parry and Riposte, Bleed Air and the other Piercing Needle talents) is kept
read-only in reference/addons/combat/ext/needle.py (STRIPALL 2026-12-07).
"""

from __future__ import annotations

from typing import Any

from . import effect, hook

FOCUS = "resource:core.martial_focus"
CHOICE = "choice:needle."


# ------------------------------------------------------------------------------------------------ ownership and Focus
def focus(actor: Any) -> int:
    return int(actor.resources.get(FOCUS, 0))


def say(engine: Any, source: str, actor: Any, text: str, target_ids: tuple[str, ...] = (), *,
        details: dict[str, Any] | None = None) -> None:
    """Shared Needle-family log helper; optional primitive details correlate a trigger with its packet."""
    engine._append_event("PASSIVE_TRIGGERED", source, actor_id=actor.entity_id, target_ids=target_ids,
                         payload={**(details or {}), "trigger": text, "text": text})


# Internal spelling retained; sibling plug-ins import the public API.
_say = say


def spend_focus(engine: Any, actor: Any, source: str, why: str, amount: int = 1) -> bool:
    """Expend Martial Focus (not an Action); False (nothing spent) when the actor does not hold enough."""
    if amount <= 0:
        return True
    if focus(actor) < amount:
        return False
    engine._spend_resource(actor, FOCUS, amount, source)
    _say(engine, source, actor, f"{actor.display_name} expends Martial Focus ({why}).")
    return True


def regain_focus(engine: Any, actor: Any, source: str, why: str) -> bool:
    """"Regain it only if it is currently absent" -- a one-point resource."""
    if FOCUS not in actor.resources or actor.resources.get(FOCUS, 0) >= actor.resource_maximums.get(FOCUS, 1):
        return False
    engine._gain_resource(actor, FOCUS, 1, source)
    _say(engine, source, actor, f"{actor.display_name} regains Martial Focus ({why}).")
    return True


def condition(actor: Any, condition_id: str) -> Any | None:
    return next((c for c in actor.conditions.values() if c.condition_id == condition_id), None)


def incapacitated(actor: Any) -> bool:
    """The Incapacitated condition, or any state that includes it (a condition rule that takes away Actions)."""
    from ..typed_executor import condition_rules

    return any(c.condition_id.endswith("incapacitated") for c in actor.conditions.values()) or any(row.get("no_actions") for row in condition_rules(actor))


def save_dc(engine: Any, actor: Any) -> int:
    """The actor's Cultivation Save DC, read from its own compiled abilities."""
    from ..compiled_numbers import sealed_actor_numbers

    sealed = sealed_actor_numbers(engine, actor)
    if sealed and sealed.get("save_dc") is not None:
        return int(sealed["save_dc"])
    for action_id in actor.action_ids:
        action = engine.action_catalog.get(action_id)
        numbers = ((getattr(action, "parameters", None) or {}).get("typed") or {}).get("numbers") or {}
        if numbers.get("save_dc"):
            return int(numbers["save_dc"])
    return 8 + int(actor.proficiency_bonus) + 2


def numbers_of(engine: Any, actor: Any) -> dict[str, Any]:
    """Actor-wide numbers, with legacy action inference for older compilers."""
    from ..compiled_numbers import sealed_actor_numbers

    sealed = sealed_actor_numbers(engine, actor)
    if sealed is not None:
        return sealed
    for action_id in actor.action_ids:
        action = engine.action_catalog.get(action_id)
        numbers = ((getattr(action, "parameters", None) or {}).get("typed") or {}).get("numbers")
        if numbers:
            return dict(numbers)
    return {"pb": int(actor.proficiency_bonus), "save_dc": save_dc(engine, actor)}


def pb_rounds(engine: Any, actor: Any, rounds: int) -> str:
    from .effect_durations import round_token

    return round_token(engine, max(1, int(rounds)))


def timed_condition(engine: Any, actor: Any, condition_id: str, source: str, source_actor_id: str, expires: str,
                    data: dict[str, Any]) -> None:
    """Put (or refresh: the same one again replaces the old) a condition, evented -- never edit a condition in place."""
    for iid, existing in list(actor.conditions.items()):
        if existing.condition_id == condition_id and existing.source_actor_id == source_actor_id:
            engine._remove_condition(actor, condition_id, source)
            break
    engine._apply_condition(actor, condition_id, source, source_actor_id, expires_on=expires, data=data)


# ------------------------------------------------------------------------------------------------ the choice transport
def option_spec(choice_id: str, context: dict[str, Any] | None, prefix: str = CHOICE) -> dict[str, Any] | None:
    """The ExtensionChoice spec for one ``ask()`` question, for a plug-in that owns its own choice namespace.

    ``ask()`` already publishes the whole question in the trigger context (``needle_options``, ``minimum``,
    ``maximum``, ``allow_decline``, ``automatic``, ``preferred``), so a plugin whose choice ids start with
    ``prefix`` only has to say which prefix is its own. Returns None for any other choice id, or for a
    question nobody put (``ask()`` with no options), which is the default-inert path: the table then falls
    back to its ordinary Use/Pass window. Used by needle's own ``choice_options`` and by
    scoundrel_riders, whose ``choice:scoundrel.*`` menus ask for the same options by name.
    """
    if not str(choice_id).startswith(prefix) or not (context or {}).get("needle_options"):
        return None
    spec = {"option_ids": list(context["needle_options"]), "minimum_selections": int(context.get("minimum", 1)),
            "maximum_selections": int(context.get("maximum", 1)), "allow_decline": bool(context.get("allow_decline", False)),
            "automatic_use": bool(context.get("automatic", True))}
    if context.get("preferred"):
        spec["preferred_option_ids"] = list(context["preferred"])
    return spec


@hook("choice_options")
def _options(engine: Any, intent: Any, checkpoint: str, reactor_id: str, choice_id: str, context: dict[str, Any]) -> dict[str, Any] | None:
    """Every Needle choice (id "choice:needle.*"): the options and their bounds ride in the trigger context."""
    spec = option_spec(choice_id, context, CHOICE)
    if spec is not None and "automatic_options" in context:
        actor = engine.state.actors.get(reactor_id)
        mode = (getattr(engine, "typed_control_modes", {}) or {}).get(
            getattr(actor, "owner_id", None) or reactor_id, "MANUAL")
        # These are all player-submitted control modes. Restrict the recipient
        # set only when the service will make the choice automatically.
        if mode not in {"MANUAL", "SUGGESTED", "MANUAL_AI_BRIDGE"}:
            allowed = set(context["automatic_options"])
            spec["option_ids"] = [key for key in spec["option_ids"] if key in allowed]
            spec["preferred_option_ids"] = [key for key in spec.get("preferred_option_ids", []) if key in allowed]
            spec["minimum_selections"] = min(spec["minimum_selections"], len(spec["option_ids"]))
            spec["maximum_selections"] = min(spec["maximum_selections"], len(spec["option_ids"]))
            if not spec["option_ids"]:
                spec["automatic_use"] = False
                spec["allow_decline"] = True
    return spec


@hook("choice_reactors")
def manual_inline_choice_owners(engine: Any) -> tuple[str, ...]:
    """Enroll manual participants only when a compiled action opts into inline choices.

    The action row advertises ``typed.manual_inline_choice`` when execution can
    ask another participant for a transactional choice. The service probes
    these possible owners and prompts only at a reached checkpoint. A compiled
    scene check stays hidden for every seat until a provider opts it in
    (``scene_check_relevant``), so it must not enroll anyone while dormant.
    """
    from ..tabletop_service import MANUAL_MODES
    from . import run
    modes = getattr(engine, "typed_control_modes", None) or {}
    manual = sorted(actor_id for actor_id, mode in modes.items()
                    if mode in MANUAL_MODES and actor_id in engine.state.actors)
    if not manual:
        return ()
    actions = [action for action in (getattr(engine, "action_catalog", {}) or {}).values()
               if bool((((action.parameters or {}).get("typed")) or {}).get("manual_inline_choice"))]
    owners = []
    for actor_id in manual:
        actor = engine.state.actors[actor_id]
        for action in actions:
            purpose = (action.parameters or {}).get("scene_check_purpose")
            if purpose and not any(run("scene_check_relevant", engine, actor, purpose)):
                continue
            owners.append(actor_id)
            break
    return tuple(owners)


def riding_cost(engine: Any, chooser: Any) -> str:
    """The price of the action being resolved right now, as the table reads it.

    This is the *enclosing action's* cost, not the choice's own. A choice asked inside an
    action commits that action's payment (Spinning Shot's "Expend Martial Focus" is paid by
    the Barrage primary that asks for the second target), so a choice that pays nothing of
    its own quotes this rather than reading "none". Read from the same compiled action row
    the spending code charges, at the moment the choice is raised, while that action is
    still the one executing.

    Returns "" when the choice is not riding the chooser's own action -- a choice raised by
    someone else's action, or outside any action -- so those keep the table's default wording
    and a free action stays free.

    A choice that *does* pay for itself (see choice_costs.Payment) quotes its own price and
    this one apart; it must never adopt this figure as its own.

    Used by ask() to fill a choice prompt's cost; safe to call from any plugin."""
    source = getattr(engine, "_active_action_source_id", None)
    if not source:
        return ""
    action = (getattr(engine, "action_catalog", {}) or {}).get(str(source))
    if action is None or getattr(action, "owner_id", None) != getattr(chooser, "entity_id", None):
        return ""
    from .choice_costs import quote
    return quote(getattr(action, "costs", ()) or ())


def _position_dict(value: Any) -> dict[str, int] | None:
    """A square as plain integers for the choice transport; None when it is not one."""
    if isinstance(value, dict):
        x, y, z = value.get("x"), value.get("y"), value.get("z")
    else:
        x, y, z = getattr(value, "x", None), getattr(value, "y", None), getattr(value, "z", None)
    if x is None or y is None:
        return None
    return {"x": int(x), "y": int(y), **({"z": int(z)} if z else {})}


def ask(engine: Any, intent: Any, checkpoint: str, chooser: Any, choice_id: str, options: list[str], *, labels: dict[str, str] | None = None,
        prompt: str = "", preferred: list[str] | None = None, minimum: int = 1, maximum: int = 1, allow_decline: bool = False,
        required: bool = False,
        automatic: bool = True, target_id: str | None = None, default: str = "first", default_count: int | None = None,
        name: str = "", feature_id: str = "", prompt_context: dict[str, str] | None = None,
        payment: Any = None, automatic_options: list[str] | None = None,
        space_areas: dict[str, list[dict[str, int]]] | None = None,
        space_cells: dict[str, dict[str, int]] | None = None,
        space_stay: dict[str, int] | None = None, gm_adjudication: bool = False,
        positions: dict[str, Any] | None = None) -> list[str]:
    """Ask ``chooser`` to pick among ``options`` (transported by choice_checkpoints); the selection, in the order given.
    Shared with vessel/thread_object for creature and loose-object destination choices.
    With no answer (a fight nobody is answering: no provider, an old engine) the default is the preferred first option (or the
    first ``default_count`` options), or nothing when ``default`` is "decline". A declined choice is an empty list.
    ``required`` says the table cannot Pass this question and cannot answer outside its options -- Spool and Strand's paid
    strand origin, which the caller's own cost has already bought. It publishes ``required`` in the trigger context (so the
    service refuses a Pass or an unoffered option at submission instead of committing the action without the effect), and
    it forces ``allow_decline`` off: a question with no Pass cannot also be passed. It does not change the no-answer
    default above, so an AI owner or an unanswered question still resolves exactly as ``default`` describes.
    ``name`` labels the menu; ``feature_id`` supplies a feature-name fallback for the table.
    ``prompt_context`` adds display-only action metadata from choice_prompt.action_context,
    or the owning plugin's own cost and paying_pool (resource id); never changes payment.
    ``space_areas`` optionally captures native affected-square previews by option id
    at the pause. It is transported as a JSON string, like space_positions, and
    never changes choice authority or mechanical state.
    ``space_cells`` and ``space_stay`` carry a movement option's structured map
    square and its stay-put square through the same display-only transport.
    ``gm_adjudication`` asks the table's GM for this external scene fact even
    on an automatic seat. The owning action must opt into the GM preview with
    typed.gm_adjudication; ordinary AI choices still resolve automatically.
    ``payment`` is a choice_costs.Payment the caller spends itself once answered (Bloodletting
    Strike's 1 point, Crimson Feast's 2). Passing it states the choice's *own* price, so the
    enclosing action's price is quoted beside it rather than in place of it, and the caller
    pays with ``payment.pay(...)`` -- one object, quoted and spent, so they cannot disagree.
    With no payment of its own, a choice quotes the action it rides (see :func:`riding_cost`),
    so it never reads "no cost" for a payment the table is about to make.
    ``automatic_options`` optionally limits a computer-controlled chooser to a subset of
    the offered options. An empty subset selects nobody; human-controlled choosers retain
    the full menu. Preferences only order selections and never restrict the pool.
    ``positions`` optionally gives the destination square of options whose ids are
    opaque (``pursuit:<hash>`` and future opaque identities): the table shows those
    squares on the map picker without changing the ids, labels or answer contract.
    Read-only presentation metadata, transported like ``space_areas``.
    ``affected_id`` records an explicit target (or empty for an unresolved choice);
    ``target_id`` also serves as transport routing and defaults to the chooser."""
    options = list(dict.fromkeys(options))
    if required:
        # A required answer has no Pass to offer, whatever the caller said about declining.
        allow_decline = False
    if automatic_options is not None:
        from . import ai_controlled
        if ai_controlled(engine, chooser):
            options = [option for option in options if option in automatic_options]
            preferred = [option for option in (preferred or []) if option in options]
    if not options:
        return []
    order = [*(preferred or []), *[o for o in options if o not in (preferred or [])]]
    automatic_ids = None if automatic_options is None else [key for key in options if key in automatic_options]
    fallback_order = order if automatic_ids is None else [key for key in order if key in automatic_ids]
    fallback = [] if default == "decline" else fallback_order[:max(1, maximum if default == "all" else minimum, default_count or 0)]
    if intent is None:
        intent = getattr(engine, "_active_intent", None)
    if not hasattr(engine, "_gate4_reaction_cache") or intent is None:
        return fallback
    context = {"actor_id": intent.actor_id, "target_id": target_id or chooser.entity_id,
               "affected_id": target_id or "", "needle_options": options, "labels": labels or {},
               "prompt": prompt, "preferred": list(preferred or []), "minimum": min(minimum, len(options)),
               "maximum": min(maximum, len(options)), "allow_decline": allow_decline, "automatic": automatic}
    if required:
        context["required"] = True
    if gm_adjudication:
        context['gm_adjudication'] = True
    if automatic_ids is not None:
        context["automatic_options"] = automatic_ids
    if name:
        context["name"] = name
    if feature_id:
        context["feature_id"] = feature_id
    if prompt_context:
        for key in ("source_definition_id", "action_name", "action_actor_id", "affected_id", "cost", "paying_pool"):
            if key in prompt_context:
                context[key] = str(prompt_context[key])
    if payment is not None:
        # The choice pays for itself. Its own price leads; the action it rides, already
        # committed and already paid, is named beside it so the two are never confused.
        from .choice_costs import separating

        context.update(payment.context())
        context["cost"] = separating(riding_cost(engine, chooser), payment.quote())
    elif "cost" not in context:
        # The plugin declared no cost of its own, so describe the action this choice is part of.
        cost = riding_cost(engine, chooser)
        if cost:
            context["cost"] = cost
    # Presentation must describe positions at this pause, before transaction rollback.
    squares = {str(key): square for key, value in (positions or {}).items()
               if (square := _position_dict(value)) is not None}
    from ..choice_presentation import capture_space_positions
    space_positions = capture_space_positions(engine, options, {**(space_cells or {}), **squares})
    if space_positions:
        context["space_positions"] = space_positions
    if space_areas:
        import json
        context['space_areas'] = json.dumps(space_areas, sort_keys=True)
    if squares:
        context['option_positions'] = squares
    if space_cells:
        import json
        context['space_cells'] = json.dumps(space_cells, sort_keys=True)
    if space_stay:
        import json
        context['space_stay'] = json.dumps(space_stay, sort_keys=True)
    decision = engine._reaction_decision(intent, checkpoint, chooser.entity_id, choice_id, context=context)
    if decision is None:
        return fallback
    if decision.selection == "DECLINE":
        return []
    return list(decision.option_ids)


def ask_movement(engine: Any, intent: Any, checkpoint: str, chooser: Any, choice_id: str,
                 routes: dict[Any, tuple[list[Any], int]], *, prompt: str, name: str = "",
                 route_labels: dict[Any, str] | None = None, allow_decline: bool = True,
                 target_id: str | None = None, preferred: list[str] | None = None,
                 automatic: bool = True, default: str = "first", feature_id: str = "",
                 prompt_context: dict[str, str] | None = None, maximum: int = 1,
                 minimum: int = 1, option_ids: dict[Any, str] | None = None,
                 stay_position: Any = None) -> list[str]:
    """Ask for a reachable movement route through the map picker.

    ``routes`` maps each legal endpoint to its (path, movement cost). The stable
    cell IDs are the transport answer authority; ``space_cells`` supplies their
    structured map locations and the caller retains the path for resolution.
    Staying put is always offered. An injected stay is returned as a decline;
    an explicitly supplied stay route remains a selectable route.
    """
    available = dict(routes)
    stay_position = stay_position or chooser.position
    injected_stay = stay_position not in available
    if stay_position not in available:
        available[stay_position] = ([stay_position], 0)
    ids: list[str] = []
    labels: dict[str, str] = {}
    cells: dict[str, dict[str, int]] = {}
    for destination, (path, feet) in available.items():
        option_id = (option_ids or {}).get(destination) or cell_id(destination)
        ids.append(option_id)
        cells[option_id] = {"x": int(destination.x), "y": int(destination.y), "z": int(getattr(destination, "z", 0))}
        if destination == stay_position:
            labels[option_id] = (route_labels or {}).get(destination) or "Stay put"
        else:
            labels[option_id] = (route_labels or {}).get(destination) or f"Move up to {int(feet)} feet"
    selected = ask(engine, intent, checkpoint, chooser, choice_id, ids, labels=labels, prompt=prompt,
               name=name, feature_id=feature_id, prompt_context=prompt_context,
               allow_decline=allow_decline, target_id=target_id, preferred=preferred,
               minimum=minimum, maximum=maximum,
               automatic=automatic, default=default, space_cells=cells,
               space_stay={"x": int(stay_position.x), "y": int(stay_position.y),
                           "z": int(getattr(stay_position, "z", 0))})
    if injected_stay and selected == [(option_ids or {}).get(stay_position) or cell_id(stay_position)]:
        return []
    return selected


def answered(engine: Any, checkpoint: str, chooser: Any, choice_id: str) -> bool:
    """Whether a player answered this exact question, as opposed to nobody being there to answer it.

    ``ask`` returns an empty list both for a decline and for a fight nobody is answering (no transport, no
    provider, or a provider that had nothing to say). A caller that has to word its "nothing happened" line needs
    to tell those apart, because they are different events for the player. Reads the transport's own decision
    cache and the answers already carried on the active intent; a question that was never put is False.
    """
    key = (checkpoint, chooser.entity_id, choice_id)
    cache = getattr(engine, "_gate4_reaction_cache", None)
    if cache is None:
        return False
    if cache.get(key) is not None:
        return True
    intent = getattr(engine, "_active_intent", None)
    return any((answer.checkpoint, answer.reactor_id, answer.reaction_source_id) == key
               for answer in getattr(intent, "reaction_decisions", None) or [])


def ai_controlled(engine: Any, actor: Any) -> bool:
    """Current actor's controller, including companions, is either automatic mode.

    Perception gates use the chooser's mode, never the active turn's mode.
    Missing legacy metadata does not opt an old saved fight into a new gate.
    """
    modes = getattr(engine, "typed_control_modes", None) or {}
    controller = getattr(actor, "owner_id", None) if not getattr(actor, "primary_combatant", True) else None
    return modes.get(controller or actor.entity_id) in {"LOCAL_AUTO", "API_AUTO"}


def answerable(engine: Any, actor: Any) -> bool:
    """Whether ``actor``'s own choice is a player's to make, so a plug-in must not decide it.

    The table's recorded control mode is the authority, not whether a reaction provider happens to be
    installed: ``combat/gate5_service.py`` writes one mode per participant
    (``FactoryIntegration.json``'s ``participant_control_modes`` onto ``engine.typed_control_modes``)
    and reads it back for every question it routes -- ``_mode_for_actor`` resolves each reactor's mode
    before a preview or a commit, so the same dict decides who is asked and who decides alone.

      * Local AI and API AI decide for themselves (checklist item 9), so a free trigger may resolve
        one of their choices without asking -- including while a provider is installed for somebody
        else at the table.
      * Manual, Suggested and Manual AI Bridge (``combat/tabletop_service.py`` ``MANUAL_MODES``) are
        the player's own decisions; a plug-in that wants one has to put the question to them.
      * A fight with no recorded mode -- a bare engine, or a fight saved before modes were journalled
        -- carries no player authority at all, and keeps deciding for itself, which is exactly what
        those fights have always done.  A companion answers for its owner, as the service does.

    A plug-in that triggers outside an action (a turn boundary, a zone recovery) has no in-flight
    intent to attach its question to, so it reads this first and defers instead of choosing for a
    player.  Used by axes_execution; any free trigger that fires outside an action may use it the
    same way.
    """
    from ..tabletop_service import MANUAL_MODES

    modes = getattr(engine, "typed_control_modes", None) or {}
    controller = getattr(actor, "owner_id", None) if not getattr(actor, "primary_combatant", True) else None
    return str(modes.get(controller or getattr(actor, "entity_id", ""), "")) in MANUAL_MODES


def checkpoint_id(engine: Any, name: str, *parts: Any) -> str:
    """Unique per triggering event: the event count separates two uses in one intent."""
    return ":".join(["NEEDLE", name, str(engine.state.event_sequence), *[str(p) for p in parts]])


def melee_weapon_action(engine: Any, actor: Any) -> Any | None:
    """The fencer's own best melee weapon attack (the one its Opportunity Attack is made with), as the action a riposte or a
    charge attacks with: the real weapon action, not the synthesized "Opportunity Attack" (whose typed data marks the attack as an
    opportunity one and whose hooks would treat it so)."""
    from .. import typed_reactions

    row = typed_reactions._opportunity_row(engine, actor)
    action = engine.action_catalog.get(row["action_id"]) if row else None
    if action is None:
        return None
    return engine.action_catalog.get(str(((action.parameters or {}).get("typed") or {}).get("opportunity_of") or "")) or action


# ------------------------------------------------------------------------------------------------ movement helpers
def cell_id(position: Any, *, include_altitude: bool = False) -> str:
    """Shared movement option ID; preserve altitude and optionally spell out ground height."""
    altitude = int(getattr(position, "z", 0))
    return f"cell:{position.x},{position.y}" + (f",{altitude}" if include_altitude or altitude else "")


class InvalidCellOption(ValueError):
    """A controller's movement destination that is not a legal cell option (the only rejection to re-ask for)."""


def parse_cell(value: str) -> tuple[int, int, int]:
    """Read full coordinates, while accepting legacy two-coordinate IDs as ground cells."""
    parts = str(value).split(":", 1)[1].split(",")
    if len(parts) == 2:
        parts.append("0")
    if len(parts) != 3:
        raise InvalidCellOption(f"Invalid cell option: {value}")
    return tuple(map(int, parts))


def free_cells(engine: Any, actor: Any, feet: int) -> dict[Any, int]:
    """Squares ``actor`` can step to within ``feet`` (a legal, unoccupied end), with the feet it takes."""
    found = engine.grid.reachable(actor.position, movement_ft=feet, occupied_cells=engine._occupied_cells_except(actor.entity_id),
                                  difficult_cells=engine._hostile_difficult_cells(actor), footprint=engine._footprint(actor))
    cells = {cell: int(cost) for cell, (_path, cost) in found.items() if cost <= feet}
    cells[actor.position] = 0  # staying put is always allowed
    return cells


def step_to(engine: Any, actor: Any, destination: Any, source: str, *, forced: bool = True) -> None:
    """Free, evented movement without Opportunity Attacks (Needle and Evasion).

    ``forced=False`` preserves willing-movement terrain triggers independently of
    Opportunity Attack immunity. The default retains existing callers' behavior.
    Callers moving along a path must revalidate after each step's zone effects.
    """
    start = actor.position
    if destination == start:
        return
    actor.position = destination
    engine._append_event("MOVEMENT_COMMITTED", source, actor_id=actor.entity_id,
                         payload={"destination": destination.model_dump(mode="json"), "cost_ft": 0, "footprint_step": True,
                                  "path": [start.model_dump(mode="json"), destination.model_dump(mode="json")]})
    from .. import zones

    zones.on_moved(engine, actor, start, destination, forced=forced)


def cell_options(engine: Any, actor: Any, cells: dict[Any, int], reach_of: Any | None = None, cap: int = 16) -> tuple[list[str], dict[str, str]]:
    """Shared cell labels for Needle, Force, Shadow and Monkey movement choices."""
    ordered = sorted(cells, key=lambda cell: (cells[cell], cell.z, cell.y, cell.x))[:cap]
    labels = {cell_id(cell): f"Step to {cell.x},{cell.y}" + (f", {cell.z * engine.grid.square_size_ft} feet high" if cell.z else "") + (f" ({cells[cell]} ft)" if cells[cell] else " — stay where you are") for cell in ordered}
    return [cell_id(cell) for cell in ordered], labels


def position_of(option: str) -> Any:
    from ..gate2_runtime_models import Position

    x, y, z = parse_cell(option)
    return Position(x=x, y=y, z=z)


def _reposition_cells(engine: Any, actor: Any, target: Any, reach: int = 5) -> list[Any]:
    """Unoccupied squares the target could be moved to: within 5 feet of it and within the fencer's reach (a melee attack's)."""
    return [cell for cell in free_cells(engine, target, 5) if cell != target.position
            and engine.grid.distance_ft(actor.position, cell) <= max(5, int(reach or 5))]


def _size_ok(engine: Any, actor: Any, target: Any, larger: int) -> bool:
    return engine._footprint(target).width_cells <= engine._footprint(actor).width_cells + larger


@effect("needle_reposition")
def reposition(ctx: Any, eff: dict[str, Any]) -> None:
    """Repositioning Strike: if the target is no more than one size larger than you, move it up to 5 feet to an unoccupied space
    within your reach, without Opportunity Attacks."""
    engine, actor, target = ctx.engine, ctx.actor, ctx.target
    if target is None or not target.active:
        return
    size_ok = _size_ok(engine, actor, target, 1)
    if eff.get("size_category_gate"):
        from ..dynamic_size import CATEGORIES, current_category
        size_ok = CATEGORIES.index(current_category(engine, target)) <= CATEGORIES.index(current_category(engine, actor)) + 1
    if not size_ok:
        return
    label = str(eff.get("label") or "Repositioning Strike")
    cells = _reposition_cells(engine, actor, target, ctx.action.range_ft)
    if not cells:
        from ..typed_executor import run_effects
        run_effects(ctx, eff.get("on_blocked") or [])
        return
    options = [cell_id(cell) for cell in sorted(cells, key=lambda cell: (cell.y, cell.x))][:16]
    away = max(cells, key=lambda cell: (engine.grid.distance_ft(actor.position, cell), -cell.y, -cell.x))
    picked = ask(engine, ctx.intent, checkpoint_id(engine, "REPOSITION", actor.entity_id, target.entity_id), actor, CHOICE + "reposition", options,
                 labels={o: f"Move it to {o.split(':', 1)[1]}" for o in options}, preferred=[cell_id(away)] if cell_id(away) in options else [],
                 prompt=f"{label}: where does {target.display_name} go?", target_id=target.entity_id)
    if picked:
        previous = target.position
        step_to(engine, target, position_of(picked[0]), ctx.source)
        if target.position == previous:
            from ..typed_executor import run_effects
            run_effects(ctx, eff.get("on_blocked") or [])
            return
        _say(engine, ctx.source, actor, f"{label}: {actor.display_name} moves {target.display_name} to {picked[0].split(':', 1)[1]}.", (target.entity_id,))
