"""Read-only button explanations for TabletopService and connected sheets.

Costs and restrictions use the engine's public availability query. A batch shares
one isolated candidate pass, with the same per-source reasons. Shared object
actions use exact source/target queries. Older callers
without the query retain the quote/payment fallback and neutral unknown reason.
"""
from __future__ import annotations

from .alternative_payments import shortfall
from .resource_labels import exhausted_uses_reason, resource_name
from . import chosen_system, loadout, wheel_moves
from .area_safety import builtin_harmful_effect
from .speech import needs_voice
from .typed_executor import condition_rules, walk_effects
from .source_expressions import mechanic_of


UNKNOWN_REASON = "Unavailable now: this action has no legal option under the current combat rules."


def describe(engine, menu, *, presentation=None):
    """Explain every disabled projected action, even without an engine diagnosis.

    The issued projection is authoritative about availability. An independent
    query can disagree (for example after a final menu filter); never leave that
    disabled button without words. This does not grant or remove any option.
    """
    actor = (engine.state.actors.get(menu.get("actor_id"))
             if engine is not None and menu and menu.get("manual") else None)
    selected = loadout.button_action_sources(engine, actor) if actor is not None else {}
    reasons = _describe(engine, menu, actor, selected) if actor is not None else {}
    fallback = {
        "actor_inactive": "This fighter cannot act while inactive.",
        "not_current_actor": "Wait for this fighter's turn.",
    }
    for projected in (presentation or {}).get("actors") or []:
        rows = {row["action_definition_id"]: row for row in projected.get("action_availability") or []}
        for source, row in rows.items():
            row = rows.get(selected.get(source), row)
            if row.get("legal_now"):
                continue
            reason = next((fallback[code] for code in row.get("disabled_reason_codes") or []
                           if code in fallback), UNKNOWN_REASON)
            reasons.setdefault("act:" + source, reason)
    return reasons


def _describe(engine, menu, actor, selected):
    available = {g.get("source_definition_id") for g in menu.get("actions") or []}
    available.update(g["alias_of"] for g in menu.get("actions") or [] if g.get("alias_of"))
    pending = []
    for button_action in engine.action_catalog.values():
        if (button_action.parameters or {}).get("before_fight"):
            continue
        source = button_action.source_definition_id
        action = engine.action_catalog[selected[source]] if source in selected else button_action
        shared_object_action = (action.owner_id == "*" and source.startswith("system:")
                                and str(getattr(action.target_kind, "value", action.target_kind)) == "OBJECT")
        if (not shared_object_action and action.owner_id != actor.entity_id) \
                or (not shared_object_action and (source in available or action.source_definition_id in available)):
            continue
        scopes = tuple(engine.state.objects) if shared_object_action else (None,)
        pending.append((source, action, scopes, shared_object_action))
    batch_query = getattr(engine, "action_availabilities", None)
    query = getattr(engine, "action_availability", None)
    target_query = getattr(engine, "action_target_availability", None)
    target_batch = getattr(engine, "action_target_availabilities", None)
    batch_sources = [action.source_definition_id for _, action, scopes, _ in pending
                     if scopes == (None,)]
    answers = batch_query(actor.entity_id, batch_sources) if batch_query is not None and batch_sources else {}
    target_pairs = [(action.source_definition_id, object_id)
                    for _, action, scopes, _ in pending
                    if scopes != (None,) for object_id in scopes]
    target_answers = (target_batch(actor.entity_id, target_pairs)
                      if target_batch is not None and target_pairs else {})
    reasons = {}
    for source, action, scopes, shared_object_action in pending:
        if shared_object_action and target_batch is not None:
            answers_for_scope = {object_id: target_answers[(action.source_definition_id, object_id)]
                                 for object_id in scopes}
        elif shared_object_action and target_query is not None:
            answers_for_scope = {
                object_id: target_query(actor.entity_id, action.source_definition_id, object_id)
                for object_id in scopes
            }
        elif batch_query is not None or query is not None:
            answer = (answers[action.source_definition_id] if batch_query is not None
                      else query(actor.entity_id, action.source_definition_id))
            answers_for_scope = {object_id: answer for object_id in scopes}
        else:
            answers_for_scope = {}
        if answers_for_scope:
            for object_id, answer in answers_for_scope.items():
                if answer["available"] or not answer.get("reason"):
                    continue
                key = f"act:{source}:{object_id}" if object_id is not None else f"act:{source}"
                reasons[key] = answer["reason"]
            # Targeted answers are authoritative for this object. Do not fall back
            # to a source-wide answer, which could belong to another object.
            if shared_object_action and (target_batch is not None or target_query is not None):
                continue
            answer = next(iter(answers_for_scope.values()))
            if answer["available"]:
                continue
            if answer.get("reason"):
                continue
        economy = str(getattr(action.economy, "value", action.economy))
        spent = {"ACTION": actor.action_available, "BONUS_ACTION": actor.bonus_action_available,
                 "REACTION": actor.reaction_available}.get(economy) is False
        if spent:
            name = {"ACTION": "action", "BONUS_ACTION": "bonus action", "REACTION": "reaction"}[economy]
            reason = f"Used: your {name} is spent; it returns at the start of your next turn."
        else:
            costs = engine.effective_costs(actor, action.source_definition_id, action.costs)
            missing = shortfall(actor, costs)
            if missing:
                from .alternative_payments import totals
                required = totals(costs)
                parts = []
                for resource in missing:
                    if resource.startswith("resource:uses."):
                        # Compiled uses counters initialize for each fight; rest/day
                        # limits are once per fight under the owner's combat ruling.
                        parts.append(exhausted_uses_reason())
                    else:
                        parts.append(f"Not enough {resource_name(resource)} (needs {required[resource]}, you have {actor.resources.get(resource, 0)})")
                reason = "; ".join(parts) + "."
            else:
                reason = UNKNOWN_REASON
        for object_id in scopes:
            key = f"act:{source}:{object_id}" if object_id is not None else f"act:{source}"
            reasons[key] = reason
    return reasons


"""Ability lockout: one creature cannot use one named ability for a while, or pays a printed price if it uses it again
Shared helper module: the typed effect ``ability_lockout`` below (Technique-
Closing Point, Smothering Mandate, Flaw Within the Golden Technique); any plug-in may call ``used`` / ``last_used`` /
``triggering`` / ``lock``. (Unmaking's own "no Unmaking talents but Black Trace" self-lockout, unmaking_forms.unmaking_lockout,
is an Aspect-wide one on the user and stays where it is.)

Which ability. The printed "same named spell, Aspect talent, forged technique, monster action, or cultivation ability" is the
printed ability a compiled action resolves (source_expressions.mechanic_of): an action compiled from a typed mechanic (it carries
``ability``). The table's own buttons (Dash, Hide, escapes, Attack an object, weapon and unarmed attacks,
summon commands) are not named abilities and are never locked. What a creature has used is read from the fight's own
INTENT_ACCEPTED events, so nothing extra is stored to remember it.

Record: ``condition:typed.ability_lockout`` on the creature (one per locked ability), filed under its user, ending at the printed
duration's expiry name. Data (JSON only):
  {"ability": mechanic id, "name": its display name, "mode": "barred" | "watch", "when": "before" | "after",
   "on_reuse": [typed rows] (watch only), "source": the locking action id, "label": plain text for the table}
"barred": the creature is not offered that ability (candidate_allowed) -- a player and the AI alike. "watch": it may use it, but its
first use before the record ends runs ``on_reuse`` (the locking user's rows, aimed at the creature) and ends the record --
"before": as the use is accepted, before it resolves (Technique-Closing Point: Disadvantage on the first attack roll of that
activation); "after": once it has resolved (resolution_final; Seal the Repetition's "immediately after the repeated ability
resolves").
Before-reuse NEXT_ATTACK modifiers belong only to that activation. Their exact IDs are tracked in a short-lived condition
and any unconsumed modifiers are removed at resolution_final; unrelated modifiers are left alone. The native transaction
rolls this tracking back along with the reuse on pause/error. Existing saved watch records use the same scope.

Typed effect:
  {"type": "ability_lockout", "applies_to": "target", "pick": "triggering" | "last_used" | "seen", "mode": "barred" | "watch",
   "when": "before" | "after", "on_reuse": [...], "duration": <a typed duration kind> | "expires_on": <name>,
   "excludes": ["domain", "path"]}
"triggering": the ability the creature is using right now (a Reaction to its technique); "last_used": the latest named ability it
used this fight; "seen": one it used this fight -- the user picks (the AI: the latest). "mode": "choose" only picks (before a save:
Technique-Closing Point's "Choose one ... you have seen the target use"), and the save's branches lock it with "pick": "chosen". "whole": true: all of its Aspect or Subpath; "all": true: with "any", every power that fits;
"while": it holds only while the creature is in this named state. "excludes": "domain" (an ability named a
Domain) and "path" (a Path, Subpath or Foundation feature) are never chosen. "pick": "dearest": the technique with the
highest price in Cultivation Points that it still has; "last_paid": the latest it used that has one; "made_it" (on effect_ended,
structure_destroyed or any_drop_to_zero): what a foe made the thing with that has just ended. Nothing to pick: a plain log line, no record.
Inert: with no record on a creature, the hooks return at once.
"""

import copy
from dataclasses import replace
import re
from typing import Any

from .history_feed import note

LOCKOUT = "condition:typed.ability_lockout"
ACTIVATION = "condition:typed.ability_lockout_activation"


# ------------------------------------------------------------------------------------------------ which ability
def key_of(action: Any) -> str:
    """The printed ability a compiled action resolves, or "" for the table's own buttons and attacks."""
    typed = ((getattr(action, "parameters", None) or {}).get("typed") or {}) if action is not None else {}
    if not typed.get("ability"):
        return ""
    return mechanic_of(action)


def attack_key(action: Any) -> str:
    """The weapon (its own or a held one) this plain attack is made with, or "": every attack with it answers to this key."""
    typed = ((getattr(action, "parameters", None) or {}).get("typed") or {}) if action is not None else {}
    return str(typed.get("source") or "") if typed.get("weapon") and not typed.get("ability") and any(row.get("type") == "attack" for row in typed.get("effects") or ()) else ""


def _excluded(engine: Any, action: Any, excludes: Any) -> bool:
    from .source_expressions import is_path_or_subpath_feature

    excludes = set(excludes or ())
    typed = ((action.parameters or {}).get("typed") or {})
    if "domain" in excludes and "domain" in f"{action.display_name} {key_of(action)}".lower():
        return True
    return "path" in excludes and not typed.get("aspect") and (
        is_path_or_subpath_feature(key_of(action)) or "foundation." in key_of(action))


def used(engine: Any, creature: Any, excludes: Any = (), attacks: bool = False) -> list[tuple[str, str]]:
    """(ability key, catalog action id) of every named ability (``attacks``: and every weapon) ``creature`` used this fight, latest first, one per ability."""
    seen: dict[str, str] = {}
    for event in reversed(engine.events):
        if event.event_type != "INTENT_ACCEPTED" or event.actor_id != creature.entity_id:
            continue
        action = engine.action_catalog.get(event.source_definition_id)
        key = key_of(action) or attacks and attack_key(action)
        if key and key not in seen and not _excluded(engine, action, excludes):
            seen[key] = event.source_definition_id
    return list(seen.items())


def expected(engine: Any, action_id: str) -> int:
    """The average damage of one use of it: what the computer fears most of what it has seen."""
    return int(engine.action_catalog[action_id].parameters.get("expected_damage") or 0)


def last_used(engine: Any, creature: Any, excludes: Any = ()) -> tuple[str, str] | None:
    rows = used(engine, creature, excludes)
    return rows[0] if rows else None


def paid_techniques(engine: Any, creature: Any) -> list[tuple[str, str]]:
    """(ability key, catalog action id) of every technique with a price in Cultivation Points that it can still use, the dearest first."""
    from .roll_modifiers import cp_pool

    pool, shut = cp_pool(creature), {row.data["ability"] for row in records(creature) if row.data["mode"] == "barred"}
    price = {key: dict(engine.action_catalog[key].costs).get(pool, 0) for key in creature.action_ids if key in engine.action_catalog}
    return [(name, key) for key in sorted(price, key=lambda key: -price[key]) if price[key] and (name := key_of(engine.action_catalog[key])) and name not in shut]


def triggering(engine: Any, creature: Any) -> tuple[str, str] | None:
    """The named ability ``creature`` is using right now (its accepted action this transaction), if it is the one acting."""
    source = str(getattr(engine, "_active_action_source_id", "") or "")
    intent = getattr(engine, "_active_intent", None)
    if not source or (intent is not None and getattr(intent, "actor_id", None) != creature.entity_id):
        return None
    key = key_of(engine.action_catalog.get(source))
    return (key, source) if key else None


def records(creature: Any) -> list[Any]:
    return [c for c in creature.conditions.values() if c.condition_id == LOCKOUT]


def _drop(engine: Any, creature: Any, record: Any, reason: str) -> None:
    """Remove exactly this record (another ability's lockout on the same creature stays), with the ordinary removal event."""
    for iid, condition in list(creature.conditions.items()):
        if condition is record:
            del creature.conditions[iid]
            engine._append_event("CONDITION_REMOVED", condition.source_definition_id, actor_id=condition.source_actor_id,
                                 target_ids=(creature.entity_id,), payload={"condition_id": LOCKOUT, "instance_id": iid, "reason": reason})


# ------------------------------------------------------------------------------------------------ the record
def _effect_name(ctx: Any) -> str:
    return str(ctx.typed.get("effect_name") or ctx.action.display_name)


def lock(ctx: Any, creature: Any, key: str, action_id: str, row: dict[str, Any]) -> None:
    """Put one lockout record on ``creature`` for ability ``key`` (its catalog action ``action_id``), as ``ctx``'s user."""
    from .typed_executor import effect_expiry, parent_instance_id

    engine = ctx.engine
    name = str(getattr(engine.action_catalog.get(action_id), "display_name", "") or key)
    mode = "watch" if row.get("mode") == "watch" else "barred"
    expires = effect_expiry(ctx, row, creature, condition=True) or (None if row.get("duration") else "END_OF_HOLDER_NEXT_TURN")
    for old in records(creature):  # the same user locking the same ability again replaces it
        if (old.data or {}).get("ability") == key and old.source_actor_id == ctx.actor.entity_id:
            _drop(engine, creature, old, "REPLACED")
    source_name = _effect_name(ctx)
    label_text = (f"{source_name}: {creature.display_name} cannot use {name}" if mode == "barred" else
                  f"{source_name}: if {creature.display_name} uses {name} again, " + str(row.get("reuse_text") or "a price is paid"))
    label = label_text + f" ({_until_words(engine, expires, ctx.actor, creature)})"
    engine._apply_condition(creature, LOCKOUT, ctx.source, ctx.actor.entity_id, expires_on=expires,
                            data={"ability": key, "name": name, "mode": mode, "when": "before" if row.get("when") == "before" else "after",
                                  "on_reuse": copy.deepcopy(row.get("on_reuse") or []), "source": ctx.source, "while": row.get("while"), "label": label,
                                  "label_text": label_text, "source_name": source_name,
                                  **({"ends_with_instance": parent_instance_id(creature, row["parent_condition"], ctx.source, ctx.actor.entity_id)}
                                     if row.get("parent_condition") else {})})
    note(engine, ctx.source, ctx.actor, label + ".", (creature,))


def _until_words(engine: Any, expires: str | None, source: Any = None, holder: Any = None) -> str:
    from .effect_endings import parse

    if expires is None:
        return "for the rest of the fight"
    row = parse(expires)
    if row is None and source is not None:
        if expires == "START_OF_SOURCE_NEXT_TURN":
            row = ("start", source.entity_id, int(source.turns_started) + 1)
        elif expires.startswith("END_OF_SOURCE_TURN_AT:"):
            number = expires.rsplit(":", 1)[-1]
            if number.isdigit():
                row = ("end", source.entity_id, int(number))
    if row is None and expires == "END_OF_HOLDER_NEXT_TURN" and holder is not None:
        row = ("end", holder.entity_id, int(holder.turns_started) + (
            engine.state.current_actor_id != holder.entity_id))
    who = engine.state.actors.get(row[1]) if row else None
    if who is None:
        return "for now"
    started = int(who.turns_started)
    turn = "next turn" if row[2] == started + 1 else "turn" if row[2] == started else f"turn {row[2]}"
    return f"until the {row[0]} of {who.display_name}'s {turn}"


def _made(engine: Any) -> tuple[Any, str]:
    """Who made what has just ended (a wall, an effect, a creature that was called), and with which of its abilities."""
    from .effect_endings import ability_of

    told = engine._event_told
    if told["kind"] == "structure_destroyed":
        return told["subject"], ability_of(engine, told["source_id"])
    if gone := told.get("ended_effect"):
        return engine.state.actors.get(gone["source_actor_id"]), ability_of(engine, gone["source_definition_id"])
    called = told["subject"].summon or {}
    return engine.state.actors.get(called.get("owner")), called.get("source")


def ability_lockout(ctx: Any, row: dict[str, Any]) -> None:
    from .typed_executor import effect_subjects
    from .needle import CHOICE, ask, checkpoint_id

    if row.get("pick") == "made_it":
        maker, key = _made(ctx.engine)
        for action in ctx.engine.action_catalog.values():
            if maker is not None and action.owner_id == maker.entity_id and maker.team_id != ctx.actor.team_id and key_of(action) == key:
                lock(ctx, maker, key, action.source_definition_id, row)
                break
        return
    for creature in effect_subjects(ctx, row, harmful=True):
        if creature is None or not creature.active:
            continue
        pick = str(row.get("pick") or "last_used")
        if pick == "dearest" and not (left := paid_techniques(ctx.engine, creature)):
            continue
        memo = f"ability_lockout:{creature.entity_id}"
        if pick == "chosen":
            found = ctx.damage_cache.get(memo)
        elif pick == "triggering":
            found = triggering(ctx.engine, creature)
            found = found if found and not _excluded(ctx.engine, ctx.engine.action_catalog.get(found[1]), row.get("excludes")) else None
        elif pick == "dearest":  # of its own techniques, the one that costs most
            found = left[0]
        elif pick == "last_paid":  # the latest of its techniques with a price
            paid = {name for name, _ in paid_techniques(ctx.engine, creature)}
            found = next((one for one in used(ctx.engine, creature, row.get("excludes")) if one[0] in paid), None)
        elif pick in ("seen", "any"):  # "any": whatever it has; "only": of these powers, by their printed names
            options = used(ctx.engine, creature, row.get("excludes"), bool(row.get("attacks"))) if pick == "seen" else [
                (key_of(ctx.engine.action_catalog[one]), one) for one in creature.action_ids if key_of(ctx.engine.action_catalog.get(one))
                and any(word in f"{ctx.engine.action_catalog[one].display_name} {key_of(ctx.engine.action_catalog[one])}".lower() for word in row["only"])]
            if row.get("all"):  # every one of them, without a question
                for key, action_id in options:
                    lock(ctx, creature, key, action_id, row)
                continue
            found = options[0] if options else None
            if len(options) > 1:
                labels = {key: str(ctx.engine.action_catalog[action_id].display_name) for key, action_id in options}
                picked = ask(ctx.engine, ctx.intent, checkpoint_id(ctx.engine, "ability_lockout", creature.entity_id), ctx.actor,
                             CHOICE + "ability_lockout", list(labels), labels=labels, preferred=[max(options, key=lambda one: expected(ctx.engine, one[1]))[0]], target_id=creature.entity_id,
                             name=_effect_name(ctx),
                             prompt=f"{_effect_name(ctx)}, delivered by {ctx.action.display_name}: choose one ability "
                                    f"{'you have seen ' if pick == 'seen' else 'of '}{creature.display_name}{' use this fight' if pick == 'seen' else ''}. This choice costs no extra action or resource.")
                found = next((row_ for row_ in options if picked and row_[0] == picked[0]), found)
        else:
            found = last_used(ctx.engine, creature, row.get("excludes"))
        if row.get("mode") == "choose":  # chosen before a save; the save's branches lock it with "pick": "chosen"
            ctx.damage_cache[memo] = found
        if found is None:
            if pick != "chosen":
                note(ctx.engine, ctx.source, ctx.actor, f"{_effect_name(ctx)}: {creature.display_name} has used no ability "
                     "it could lock.", (creature,))
            continue
        if row.get("mode") != "choose":
            key = found[0]
            if row.get("whole"):  # its whole family: the Subpath's features, or the Aspect's talents
                key = key.split(".feature.")[0] if ".feature." in key else ".".join(key.split(".")[:3])
            lock(ctx, creature, key, tuple(found)[1], row)


# ------------------------------------------------------------------------------------------------ a whole system
SEALED = "system_sealed_"
OPENED = "system_opened_"  # forced open again (:func:`open_system`), whatever closed it
_CORE_SYSTEMS = {"golden_core": "Golden Core", "nascent_soul": "Nascent Soul", "domain_armament": "Domain Armament"}


def system_of(mechanic: str, aspect: Any = None) -> str:
    """The cultivation system an ability belongs to: "aspect:<id>", "subpath", "foundation", "golden_core", "nascent_soul",
    "domain_armament", "path" (its other Path features), or "" for what belongs to none."""
    from .source_expressions import is_path_or_subpath_feature
    from .typed_reactions import _aspect

    if is_path_or_subpath_feature(mechanic):
        return next((key for key in _CORE_SYSTEMS if key in mechanic), "path") if ".path." in mechanic else "subpath"
    if mechanic.startswith("foundation."):
        return "foundation"
    aspect = "" if mechanic.startswith(("insight.", "tianxia.origin_insight.")) else aspect or _aspect(mechanic)
    return f"aspect:{aspect}" if aspect else ""


def is_sealed(creature: Any, mechanic: str, aspect: Any = None) -> bool:
    """Whether a ``suppress_system`` effect, or a condition whose rule ``suppresses`` it (["aspect", "domain_armament"]: every one of
    these), has closed the system this ability belongs to."""
    closed = {c.condition_id.removeprefix("condition:typed." + SEALED) for c in creature.conditions.values()
              if c.condition_id.startswith("condition:typed." + SEALED)}
    closed.update(word for c in creature.conditions.values() for word in ((c.data or {}).get("rule") or {}).get("suppresses") or ())
    return bool(closed) and _shut(closed, system_of(mechanic, aspect)) and not is_opened(creature, mechanic, aspect)


def _shut(closed: set[str], system: str) -> bool:
    return bool(system) and not closed.isdisjoint({"all", _slug(system), system.split(":")[0]})


def is_opened(creature: Any, mechanic: str, aspect: Any = None) -> bool:
    """Whether the ability belongs to a closed system that its owner has forced open."""
    opened = "condition:typed." + OPENED
    return any(c.condition_id.startswith(opened) for c in creature.conditions.values()) \
        and (system := system_of(mechanic, aspect)) != "" and any(c.condition_id == opened + _slug(system) for c in creature.conditions.values())


def openable(engine: Any, giver: Any, creature: Any) -> dict[str, str]:
    """The creature's closed systems that ``giver`` can help it force open: whatever closes them has a Source CL no higher than theirs."""
    from types import SimpleNamespace

    from .cultivation_access import cl
    from .effect_endings import source_cl

    ctx, most = SimpleNamespace(engine=engine), cl(engine, giver.entity_id)
    closers = [({row.condition_id.removeprefix("condition:typed." + SEALED)} if row.condition_id.startswith("condition:typed." + SEALED)
                else set(((row.data or {}).get("rule") or {}).get("suppresses") or ()), row) for row in creature.conditions.values()]
    found = {}
    for system, label in _systems(engine, creature).items():
        shut = [row for closed, row in closers if _shut(closed, system)]
        if shut and all(source_cl(ctx, row) <= most for row in shut) \
                and not any(row.condition_id == "condition:typed." + OPENED + _slug(system) for row in creature.conditions.values()):
            found[system] = label
    return found


def open_system(ctx: Any, row: dict[str, Any]) -> None:
    """The user forces one of its own closed systems open, as far as the giver's Source CL allows (:func:`openable`):

      {"type": "open_system", "duration": ..., "lasts_while": <a state of the user>}
    """
    from .needle import CHOICE, ask, checkpoint_id
    from .typed_executor import run_effects

    giver = ctx.engine.state.actors[ctx.typed.get("giver") or ctx.actor.entity_id]
    options = openable(ctx.engine, giver, ctx.actor)
    if not options:
        return
    picked = ask(ctx.engine, ctx.intent, checkpoint_id(ctx.engine, "open_system"), ctx.actor, CHOICE + "open_system", list(options),
                 labels=options, name=_effect_name(ctx), prompt=f"{_effect_name(ctx)}: which closed system do you force open?") \
        if len(options) > 1 else list(options)
    system = picked[0] if picked else next(iter(options))
    run_effects(ctx, [{"type": "condition", "applies_to": "self", "condition": OPENED + _slug(system), "duration": row["duration"],
                       "condition_data": {"label": f"Forced open: {options[system]}", "lasts_while": row["lasts_while"]}}])


def _slug(system: str) -> str:
    return system.rsplit(".", 1)[-1]


def _systems(engine: Any, creature: Any) -> dict[str, str]:
    """What the creature has to close, by system: its buttons, its standing features, its pool, its flight."""
    from .fighter_picker import aspect_name
    from .movement_speeds import speed
    from .roll_modifiers import cp_pool
    from .typed_reactions import _rows

    own = [(key_of(a), ((a.parameters or {}).get("typed") or {}).get("aspect")) for a in engine.action_catalog.values()
           if a.owner_id == creature.entity_id and key_of(a)]
    own += [(str(row.get("feature_id") or ""), None) for row in _rows(engine, creature.entity_id, "on_event")]
    words = {**_CORE_SYSTEMS, "subpath": "Subpath", "foundation": "Foundation", "path": "Path features"}
    found = {system: words.get(system) or aspect_name(system[7:]) for system in sorted({system_of(*row) for row in own} - {""})}
    if cp_pool(creature):
        found["resource"] = "Path resource: no CP regained"
    if speed(engine, creature, "fly"):
        found["flight"] = "Flight"
    return found


def suppress_system(ctx: Any, row: dict[str, Any]) -> None:
    """The user closes one of the creature's cultivation systems for the row's duration ("Suppress one Aspect and all its talents").

      {"type": "suppress_system", "applies_to": "target", "of": ["aspect", "golden_core", ...], "duration": ..., "repeat_save": ...}

    ``of`` limits the choice (absent: any system it has); ["all"]: its whole cultivation, CP and all, without a choice. Its
    buttons, Reactions and standing features stop; the condition carries the duration and any repeated save.
    """
    from .needle import CHOICE, ask, checkpoint_id
    from .typed_executor import effect_subjects, run_effects

    for creature in effect_subjects(ctx, row, harmful=True):
        if creature is None or not creature.active:
            continue
        wanted = row.get("of")
        if wanted == ["all"]:
            chosen, label = "all", "Its whole cultivation"
        else:
            options = {key: text for key, text in _systems(ctx.engine, creature).items() if not wanted or key.split(":")[0] in wanted}
            if not options:
                note(ctx.engine, ctx.source, ctx.actor, f"{_effect_name(ctx)}: {creature.display_name} has no such cultivation system.", (creature,))
                continue
            picked = ask(ctx.engine, ctx.intent, checkpoint_id(ctx.engine, "suppress_system", creature.entity_id), ctx.actor,
                         CHOICE + "suppress_system", list(options), labels=options, target_id=creature.entity_id, name=_effect_name(ctx),
                         prompt=f"{_effect_name(ctx)}: choose the cultivation system of {creature.display_name} to suppress.")
            chosen = picked[0] if picked else next(iter(options))
            label = options[chosen]
        from .prefight import numbers
        if (refined := creature.turn_flags.get("once_per_round:refinement")) and refined[0] == "Ignore suppression" and ctx.numbers["cl"] < numbers(ctx.engine, creature)["cl"] and (chosen == "all" or any(system_of(key_of(ctx.engine.action_catalog[k])) == chosen for k in refined[1])):
            creature.turn_flags.pop("once_per_round:refinement")
            continue
        rule = {"all": {"no_cp_spend": True, "no_cp_regain": True}, "resource": {"no_cp_regain": True},
                "flight": {"flight_disabled": True}}.get(chosen, {})
        keep = {key: row[key] for key in ("duration", "expires_on", "repeat_save") if key in row}
        from .typed_reactions import _rows
        from .typed_executor import block_reaction_move
        sub = replace(ctx, target=creature, targets=[creature])
        delay = False
        if chosen in ("golden_core", "golden_core_form", "all") and creature.team_id != ctx.actor.team_id and creature.turn_flags.get("once_per_round:shelter") != ctx.engine.state.round_number and any("core_suppression" in d.get("against", ()) for d in _rows(ctx.engine, creature.entity_id, "defense")):
            qi = "resource:core.qi"
            choices = (["Delay (2 Qi)"] if creature.resources.get(qi, 0) >= 2 else []) + ["Shorten", "Move 10 feet"]
            if any(z.active and z.owner_id == creature.entity_id and z.trigger_profile.get("name") == "Domain Armament" for z in ctx.engine.state.zones.values()):
                choices.append("Domain Armament")
            pick = ask(ctx.engine, ctx.intent, checkpoint_id(ctx.engine, "shelter", creature.entity_id), creature, CHOICE + "suppress_system", choices, name="Shelter the Core", allow_decline=True)
            if pick:
                creature.turn_flags["once_per_round:shelter"] = ctx.engine.state.round_number
                if pick[0] == "Domain Armament":
                    chosen, label, rule = "domain_armament", "Domain Armament", {}
                elif pick[0] == "Move 10 feet":
                    block_reaction_move(replace(sub, actor=creature, target=ctx.actor), {"distance_ft": 10, "direction": "away"})
                elif pick[0] == "Shorten" and isinstance(duration := keep.get("duration"), dict) and duration["kind"] == "rounds":
                    keep["duration"] = {**duration, "amount": max(1, duration["amount"] - 1)}
                elif pick[0].startswith("Delay"):
                    ctx.engine._spend_resource(creature, qi, 2, ctx.source)
                    delay = True
        seal = {"type": "condition", "applies_to": "target", "condition": SEALED + _slug(chosen), **keep,
                "condition_data": {"label": f"Suppressed: {label}", "rule": rule, **({"lasts_while": row["lasts_while"]} if "lasts_while" in row else {})}}
        run_effects(sub, [{"type": "state", "name": "pending_seal", "applies_to": "target", "expires_on": "END_OF_CURRENT_TURN", "on_expire": [seal]} if delay else seal])


# ------------------------------------------------------------------------------------------------ enforcing it
def named_with(action: Any, words: Any) -> bool:
    """Whether one of these words stands in the ability's name or tags."""
    named = " ".join([action.display_name, *(((action.parameters or {}).get("typed") or {}).get("tags") or ())]).lower()
    return any(re.search(rf"\b{word}\b", named) for word in words)


def family_barred(actor, params):
    return bool(params.get("family")) and any(rule.get("bars_family") == params["family"] for rule in condition_rules(actor))


def _technique_barred(actor: Any, action: Any) -> bool:
    """Condition or area rules: ``bars_techniques`` is true for every Aspect technique, or names the effect kinds it keeps from being
    used ("weapon": delivered with one; "somatic": worked with the hands, so neither a weapon's attack nor a spoken one); ``bars_system``: whole systems (combat/chosen_system.py); ``bars_named``: abilities of any kind
    with one of these words in their name or tags ("rage"); ``bars_damage_types`` stops a technique whose only damage type is one of these.
    ``no_concentration`` stops whatever needs Concentration. ``bars_features`` stops any feature that is one of these: "any" (of a cultivation system),
    "harmful", "field" (it lays an area), or has an effect of this kind."""
    if ((action.parameters or {}).get("blessing") or {}).get("giver", actor.entity_id) != actor.entity_id:
        return False  # a button somebody else's ability hands it ("Break the Seal") is no cultivation of its own
    typed = (action.parameters or {}).get("typed") or {}
    if typed.get("move") and wheel_moves.barred(actor, typed["move"]):
        return True
    if family_barred(actor, action.parameters) or is_sealed(actor, key_of(action), typed.get("aspect")):
        return True
    if (closed := chosen_system.barred(actor)) and typed.get("source") and chosen_system.closes(closed, typed["source"]):
        return True
    words = [word for rule in condition_rules(actor) for word in rule.get("bars_named") or ()]
    if words and named_with(action, words) or (typed.get("duration") or {}).get("concentration") and any(rule.get("no_concentration") for rule in condition_rules(actor)):
        return True
    if any(rule.get("no_incorporeal") for rule in condition_rules(actor)) \
            and any(row.get("type") == "creature_passage" and row.get("solid") for row in walk_effects(typed.get("effects"))):
        return True
    bars = {word for rule in condition_rules(actor) for word in rule.get("bars_features") or ()}
    if bars:
        whole = list(walk_effects(typed.get("effects")))
        if "any" in bars and system_of(key_of(action), typed.get("aspect")) or "field" in bars and (typed.get("zone_spec") or any(row.get("type") == "zone" for row in whole)) \
                or "harmful" in bars and any(builtin_harmful_effect(row) for row in whole) or any(row.get("type") in bars for row in whole):
            return True
    if not typed.get("aspect"):
        return False
    rules = [rule for rule in condition_rules(actor) if rule.get("bars_techniques") or rule.get("bars_damage_types")]
    rows = list(walk_effects(typed.get("effects"))) if rules else []
    types = {str(kind).lower() for row in rows if row.get("type") == "damage" for kind in row.get("damage_types") or ()}
    for rule in rules:
        bar = rule.get("bars_techniques")
        if bar and bar is not True and "somatic" in bar and not typed.get("weapon") and not needs_voice(action):
            return True
        if bar is True or bar and ("weapon" in bar and typed.get("delivered_by") or any(row.get("type") in bar or "weapon" in bar and row.get("strike_with") == "weapon" for row in rows)):
            return True
        if len(types) == 1 and types <= set(rule.get("bars_damage_types") or ()):
            return True
    return False


def barred(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    if action is not None and (source := action.parameters.get("field_release")):
        from .keyed_fields import charged
        if not charged(engine, source):
            return False
    if action is not None and (action.parameters.get("exchange_stock") or action.parameters.get("transfer_pool")):
        from .living_sources import allowed
        if not allowed(engine, actor, action):
            return False
    if action is not None and _technique_barred(actor, action):
        return False
    if action is not None and any(row.get("minimum_speed_ft") and engine._effective_speed(actor) < row["minimum_speed_ft"]
                                  for row in (action.parameters.get("typed") or {}).get("effects", ())):
        return False
    rows = records(actor)
    if not rows or action is None:
        return None
    from .typed_executor import active

    key = key_of(action) or attack_key(action)
    if key and any(c.data["mode"] == "barred" and (key == c.data["ability"] or key.startswith(c.data["ability"] + "."))
                   and (not c.data.get("while") or active(engine, actor, c.data["while"])) for c in rows):
        return False
    return None


def _run_reuse(engine: Any, creature: Any, record: Any) -> None:
    from . import typed_executor
    from .effect_endings import token

    data = record.data or {}
    user = engine.state.actors.get(record.source_actor_id)
    action = engine.action_catalog.get(str(data.get("source") or record.source_definition_id))
    _drop(engine, creature, record, "USED")
    if user is None or action is None:
        return
    typed = copy.deepcopy((action.parameters or {}).get("typed") or {})
    ctx = typed_executor.Context(engine, user, action, getattr(engine, "_active_intent", None), typed, [creature], creature, {})
    note(engine, action.source_definition_id, user, f"{creature.display_name} uses {data.get('name')} again: {data.get('source_name') or action.display_name} "
         "takes effect.", (creature,))
    before = set(creature.modifiers)
    typed_executor.run_effects(ctx, copy.deepcopy(list(data.get("on_reuse") or [])))
    if data.get("when") == "before":
        ids = [mid for mid, modifier in creature.modifiers.items() if mid not in before
               and modifier.target_field == "attack_mode" and modifier.applies_to == "NEXT_ATTACK"]
        if ids:
            engine._apply_condition(creature, ACTIVATION, ctx.source, user.entity_id,
                                    expires_on=token("end", creature.entity_id, int(creature.turns_started)),
                                    data={"intent": str(engine._active_intent_id), "modifiers": ids})


def _finish_activation(engine: Any, creature: Any, intent: Any) -> None:
    """Remove only unused next-attack modifiers installed by this activation's before-reuse rows."""
    for iid, record in list(creature.conditions.items()):
        data = record.data or {}
        if record.condition_id != ACTIVATION or data.get("intent") != getattr(intent, "intent_id", None):
            continue
        for mid in data.get("modifiers") or []:
            modifier = creature.modifiers.pop(mid, None)
            if modifier is not None:
                engine._append_event("MODIFIER_REMOVED", modifier.source_definition_id, actor_id=creature.entity_id,
                                     target_ids=(creature.entity_id,), payload={"modifier_id": mid, "reason": "ACTIVATION_ENDED"})
        del creature.conditions[iid]
        engine._append_event("CONDITION_REMOVED", record.source_definition_id, actor_id=record.source_actor_id,
                             target_ids=(creature.entity_id,), payload={"condition_id": ACTIVATION, "instance_id": iid,
                                                                      "reason": "ACTIVATION_ENDED"})


def reused_before(engine: Any, event_type: str, kwargs: dict[str, Any]) -> None:
    """A watched ability being used again: "before" rows run as the use is accepted."""
    if event_type != "INTENT_ACCEPTED":
        return
    creature = engine.state.actors.get(str(kwargs.get("actor_id") or ""))
    if creature is None or not records(creature) or not engine.events or engine.events[-1].event_type != event_type:
        return
    key = key_of(engine.action_catalog.get(engine.events[-1].source_definition_id))  # the event just recorded
    for record in records(creature):
        data = record.data or {}
        if key and data.get("mode") == "watch" and data.get("when") == "before" and data.get("ability") == key:
            _run_reuse(engine, creature, record)


def reused_after(engine: Any, actor: Any, action: Any, candidate: Any, intent: Any) -> None:
    """A watched ability used again: "after" rows run once it has resolved."""
    if actor is not None:
        from .effect_eligibility import done_after

        _finish_activation(engine, actor, intent)
        done_after(engine, actor)
    if actor is None or not records(actor):
        return
    key = key_of(action)
    for record in records(actor):
        data = record.data or {}
        if key and data.get("mode") == "watch" and data.get("when") != "before" and data.get("ability") == key:
            _run_reuse(engine, actor, record)


def describe_lockout(engine: Any, holder: Any, row: Any, data: Any) -> dict[str, Any] | None:
    if (row or {}).get("condition_id") != LOCKOUT:
        return None
    data = data or {}
    source = engine.state.actors.get((row or {}).get("source_actor_id"))
    label = str(data.get("label_text") or data.get("label") or "An ability is locked.")
    text = label + f" ({_until_words(engine, str((row or {}).get('expires_on') or ''), source, holder)})"
    return {"text": text, "display_name": text,
            "source_ability": str(data.get("source_name") or
                getattr(engine.action_catalog.get(str(data.get("source") or "")), "display_name", "") or "")}
