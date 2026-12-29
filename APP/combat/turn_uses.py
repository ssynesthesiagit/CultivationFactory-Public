"""Typed per-turn usage clocks shared by native turns and typed consumers.

Only explicitly per-turn namespaces participate. Ordinary owner-turn flags,
round counters and untyped historical modifier gates retain their clocks.
"""

import json
import re

PER_TURN_PREFIXES = ("typed_once_turn:", "once_per_turn:", "creature_kind_once:")


def current_turn_key(engine):
    """Stable scalar identity for the currently active creature turn."""
    state = engine.state
    return f"{state.round_number}:{state.current_slot_index}:{state.current_actor_id}"


def modifier_period(mechanic, modifier):
    """Preserve the printed owner-turn qualification, independent of ability ID."""
    import re
    if modifier.get('limit') != 'once_per_turn':
        return None  # old round/unspecified modifier records keep their existing gate
    trigger = str((mechanic.get('activation') or {}).get('trigger') or '').lower()
    return 'owner_turn' if re.search(r'\b(?:each of your turns|your turn|your own turn)\b', trigger) else 'turn'


def usage_explanations(typed, names=None, action_name='This action'):
    """Shared player-facing refresh wording for Table and sheet action descriptions."""
    rows = set()
    names = names or {}
    def visit(node, nested=False):
        if isinstance(node, list):
            for child in node:visit(child, nested)
        elif isinstance(node, dict):
            label = node.get('source_modifier_name') or names.get(node.get('source_modifier')) or node.get('name')
            if not label:
                kinds = node.get('damage_types') or []
                label = ' and '.join(str(k).replace('_',' ').title() for k in kinds) + ' damage' if kinds else 'This effect'
            label = label + ' bonus' if nested else action_name
            period = 'turn' if node.get('once_per_turn') else node.get('modifier_once_period') or node.get('once')
            if period in ('turn','owner_turn','round'):rows.add((label,period,nested))
            for key in ('effects','on_hit','on_miss','on_fail','on_success'):visit(node.get(key), True)
    visit(typed)
    wording = {'turn': "Once per turn: available again at the start of the next creature's turn.",
               'owner_turn': "Once on your turn only: available again at the start of your next turn.",
               'round': "Once per round: available again at the start of the next round."}
    text = ' '.join(f'{label}: {wording[period]}' for label,period,_ in sorted(rows))
    if rows and all(nested for _,_,nested in rows):
        text += ' The underlying action keeps its normal action and reaction rules.'
    return text


def reset_at_turn_start(engine):
    """Reset all creatures' typed per-turn uses, recording each changed key set.

Called before start-of-turn expiry/triggers, including skipped creature turns.
No matching flags means no event and no change. Keys are sorted for replay.
The historical once_per_turn:_round_ namespace belongs to the round clock;
retain it for old saves as well as current Initiative checkpoints.
"""
    for actor_id, actor in sorted(engine.state.actors.items()):
        keys = sorted(key for key in actor.turn_flags if key.startswith(PER_TURN_PREFIXES)
                      and not key.startswith('once_per_turn:_round_'))
        if not keys:
            continue
        for key in keys:
            del actor.turn_flags[key]
        engine._append_event("PER_TURN_USES_RESET", "system:combat.turn", actor_id=actor_id,
                             payload={"keys": keys, "turn_actor_id": engine.state.current_actor_id})


from typing import Any

CONDITION = 'condition:typed.response_round'


# {"type": "response_use", "group": "verdant_response", "name": "Verdant Response", "per": "turn"}: abilities of one group share one
# use a round (or a turn). "second_while": two uses (or this many "times") while the user is in this state (a list: one more use for each held; {state: how many more}); without it "times" is how many uses there are (a number, "pb", "double_pb"); "after": only once this group was used;
# "while": this limit counts only in this state.
# "different_while": in this state none of the group may be used twice.


def _attack(engine):
    return next(event.payload["roll_id"] for event in reversed(engine.events) if event.event_type == "ATTACK_ROLLED")


def _sources_used(engine: Any, actor: Any, group: str) -> list:
    turn = current_turn_key(engine)
    return next((c.data['sources'] for c in actor.conditions.values() if c.condition_id == CONDITION and c.data.get('group') == group
                 and c.data.get('round') == engine.state.round_number and c.data.get('turn', turn) == turn
                 and ('attack' not in c.data or c.data['attack'] == _attack(engine))), [])


def _times_used(engine: Any, actor: Any, group: str) -> int:
    return len(_sources_used(engine, actor, group))


def available(engine: Any, actor: Any, row: dict, source: str | None = None) -> bool:
    from .event_filters import _holds_state
    if row.get('while') and not _holds_state(engine, actor, row['while']):
        return True
    if row.get('different_while') and source in _sources_used(engine, actor, row['group']) and _holds_state(engine, actor, row['different_while']):
        return False
    states = row.get('second_while') or []
    if states:
        more = states if isinstance(states, dict) else dict.fromkeys([states] if isinstance(states, str) else states, row.get('times', 2) - 1)
        limit = 1 + sum(uses for state, uses in more.items() if _holds_state(engine, actor, state))
    else:
        times = row.get('times', 1)
        limit = {'pb': 1, 'double_pb': 2}[times] * actor.proficiency_bonus if isinstance(times, str) else times
    return _times_used(engine, actor, row['group']) < limit and (not row.get('after') or _times_used(engine, actor, row['after']) > 0)


def response_rows(value: Any):
    if isinstance(value, dict):
        if value.get('type') == 'response_use':
            yield value
        for child in value.values():
            yield from response_rows(child)
    elif isinstance(value, list):
        for child in value:
            yield from response_rows(child)


def use(ctx: Any, row: dict) -> None:
    from .condition_requirements import remove_instance
    from .event_filters import _holds_state
    engine, actor, group = ctx.engine, ctx.actor, row['group']
    if row.get('while') and not _holds_state(engine, actor, row['while']):
        return
    sources = [*_sources_used(engine, actor, group), ctx.source]
    for iid, c in list(actor.conditions.items()):
        if c.condition_id == CONDITION and c.data.get('group') == group:
            remove_instance(engine, actor, iid, ctx.source)
    per = row.get('per', 'round')
    engine._apply_condition(actor, CONDITION, ctx.source, actor.entity_id, expires_on='UNTIL_REMOVED',
        data={'group': group, 'round': engine.state.round_number, 'sources': sources, **({'turn': current_turn_key(engine)} if per == 'turn' else {}),
              **({'attack': _attack(engine)} if per == 'attack' else {}),
              'label': f"{row.get('name', 'Response')}: already used this {per}"})


def reaction_allowed(engine: Any, actor: Any, row: dict) -> bool | None:
    return False if any(not available(engine, actor, use, row.get('feature_id')) for use in response_rows(row.get('effects') or [])) else None


def candidate_allowed(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    typed = (getattr(action, 'parameters', None) or {}).get('typed') or {}
    if typed.get("move") and not typed.get("extra_use") and actor.turn_flags.get("once_per_round:typed." + typed["move_source"]) == engine.state.round_number:
        return False
    return False if any(not available(engine, actor, use, action.source_definition_id) for use in response_rows(typed.get('effects') or [])) else None


def clear_old_round(engine: Any, event: Any) -> None:
    """Retire stale display trackers when the next actual round begins."""
    if event.event_type != 'ROUND_STARTED':
        return
    from .condition_requirements import remove_instance
    for actor in engine.state.actors.values():
        for iid, c in list(actor.conditions.items()):
            if c.condition_id == CONDITION and c.data.get('round') != engine.state.round_number:
                remove_instance(engine, actor, iid, 'system:response_round.expiry')


def tracker_status_description(engine: Any, holder: Any, row: dict, data: dict) -> dict | None:
    """Say on the tracker card which response is spent, and when it comes back. Built from the stored label only."""
    if str(row.get('condition_id') or '') != CONDITION:
        return None
    label = str((data or {}).get('label') or '')
    name, _, per = label.partition(': already used this ')
    return {'text': f'{name} has already been used this {per}; it is available again when the next {per} begins.',
            'duration': f'until the next {per} begins'}



from typing import Any



_NICK_USED = "weapon_mastery_nick_extra_attack_used"


def _is_nick_extra(action: Any) -> bool:
    """A Nick weapon's off-hand attack, or an action compiled to replace one (typed.replaces_attack provenance)."""
    typed = (getattr(action, "parameters", {}) or {}).get("typed") or {}
    replaced = typed.get("replaces_attack") or {}
    if replaced:
        source, mastery = str(replaced.get("source_definition_id") or ""), replaced.get("mastery")
    else:
        source, mastery = str(getattr(action, "source_definition_id", "")), typed.get("mastery")
    return "#offhand" in source and mastery == "Nick"


def nick_extra_attack_available(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    """All Nick off-hand buttons and their replacements share one Attack-action use during the actor's turn."""
    if _is_nick_extra(action) and actor.turn_flags.get(_NICK_USED):
        return False
    return None


def spend_nick_extra_attack(engine: Any, actor: Any, action: Any) -> None:
    """Spend the shared Nick use when its extra attack (or a replacement for it, attack roll or save) is made."""
    if _is_nick_extra(action):
        actor.turn_flags[_NICK_USED] = True
    return None


def choose_cleave_target(ctx: Any, effect: dict[str, Any], eligible_targets: list[Any], preferred_target_id: str) -> str | None:
    """Ask for the optional Cleave target; None for any other effect that uses this seam."""
    if effect.get("type") != "cleave":
        return None
    from .needle import ask, checkpoint_id

    first = ctx.target
    options = [actor.entity_id for actor in eligible_targets]
    labels = {actor.entity_id: actor.display_name for actor in eligible_targets}
    picked = ask(
        ctx.engine, ctx.intent,
        checkpoint_id(ctx.engine, "cleave", ctx.actor.entity_id, first.entity_id, ctx.source),
        ctx.actor, "choice:needle.cleave", options, labels=labels,
        prompt=(f"After your {ctx.action.display_name} hits {first.display_name}, use Cleave to make one extra attack "
                "against a different creature within 5 feet of it and within your reach? Cleave works once per turn; "
                "declining keeps it for a later hit this turn. It costs no extra action or resource."),
        preferred=[preferred_target_id], allow_decline=True, automatic=True,
        target_id=first.entity_id, name="Cleave", feature_id=ctx.source,
        prompt_context={"source_definition_id": ctx.source, "action_name": ctx.action.display_name,
                       "action_actor_id": ctx.actor.entity_id, "affected_id": first.entity_id})
    return picked[0] if picked else ""


# A benefit "a creature can receive once per Long Rest" (Meridian Stitch's CP restoration, Life-Line
# Stitch): the ability's typed effects carry a ``mark`` row flagged ``"once_per_creature": true`` that lasts until removed
# (the fight); a creature that already bears that mark, from anyone, is not a legal target of the ability again.
#
# The engine has no rests between fights, so the Long Rest is the fight -- the same reading as
# for Regulated Breathing's "once per short rest".  The mark is an ordinary condition (block_mark), so a saved fight replays it.
# Hooks: candidate_allowed (an action) and reaction_subject_allowed (a reaction row), which never turn a benefit on.
# ``once_per_caster`` scopes the same record to the acting cultivator instead of
# granting target-wide immunity; used by Empty-Lung Edict.
from typing import Any



def _walk(rows: Any):
    for row in rows or []:
        if isinstance(row, dict):
            yield row
            for value in row.values():
                if isinstance(value, list):
                    yield from _walk(value)


def limited_marks(effects: Any) -> list[str]:
    return [str(row["mark"]) for row in _walk(effects) if row.get("type") == "mark" and row.get("once_per_creature") and row.get("mark")]


def caster_marks(effects: Any) -> list[str]:
    return [str(row["mark"]) for row in _walk(effects) if row.get("type") == "mark" and row.get("once_per_caster") and row.get("mark")]


def _used(holder: Any, effects: Any, owner: Any) -> bool:
    from .typed_executor import mark_condition_id

    ids = {mark_condition_id(name, owner.entity_id) for name in caster_marks(effects)}
    return _received(holder, limited_marks(effects)) or any(c.condition_id in ids for c in holder.conditions.values())


def _received(holder: Any, names: list[str]) -> bool:
    from .typed_executor import mark_condition_id

    prefixes = tuple(mark_condition_id(name, "") for name in names)  # every owner's
    return any(condition.condition_id.startswith(prefixes) for condition in holder.conditions.values())


def action_allowed(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    effects = ((getattr(action, "parameters", None) or {}).get("typed") or {}).get("effects")
    if not limited_marks(effects) and not caster_marks(effects):
        return None
    for target_id in candidate.target_ids or ():
        holder = engine.state.actors.get(target_id)
        if holder is not None and _used(holder, effects, actor):
            return False
    return None


def once_reaction_allowed(engine: Any, reactor: Any, other: Any, row: dict[str, Any]) -> bool | None:
    return False if other is not None and _used(other, row.get("effects"), reactor) else None

# --- Free uses ---
"""Use an ability "without an action" while a talent's state is on.

"Once on each of your turns, you may use Gather Charge without an action" (Court of Charged Paths), "... Lightning Lash or Gather
Charge without an action" (Lightning Sovereign Incarnation): a free copy of the ability that is offered while the state is running
and once used is gone for the turn (or the round).  It is declared on the talent's own ``state`` effect:

  {"type": "state", "name": "court_of_charged_paths", "duration": "one_minute",
   "free_use": [{"of": ["Gather Charge"], "once": "turn"}]}          # its name or its id; "once": "turn" (default), "round" or "fight"

A declaration may add ``"costless": true`` (the copy costs nothing) and ``"keep_economy": true`` (the copy keeps the ability's own
Action/Bonus Action, or Reaction, sharing the same counter) for "use Empty Step once per turn without spending CP or Stamina" (Void's Court of the Empty
Horizon and Void-Sovereign Incarnation); such a copy is named "... (no cost)". ``"economy": "bonus_action"`` makes the copy that ("use Dirty Trick as a Bonus Action"), and
``"once": null`` leaves it unlimited, and ``"cp": 2`` is what the copy costs instead, ``"less": 2`` takes that much off its cost (at least 1 is paid). ``range_for`` also sets how far a teleport goes.
``"techniques": 4`` in place of ``of`` means every Aspect technique of a base cost of 1 to 4 (true: of any) that takes an Action or a Bonus Action, and
``"other_aspect": true`` offers only those of another Aspect than the technique used before. Without them a copy is as before.
``"bonus_actions": true`` in place of ``of`` means every ability of the user's that takes a Bonus Action.

At compile time each named ability of the character (an option of a choose-one ability, "Lightning Lash: Arc", counts as that
ability) gets a sibling action with no economy ("... (free)") that costs what the ability costs and does what it does.  Every
sibling of one declaration shares its one use; it is offered only while ``typed_executor.active`` says the state is on
(``candidate_allowed``), and ``technique_used`` spends the use.
"""


import re
from typing import Any


# Other plug-ins add printed grants this module owns the machinery for. A provider
# receives compile-time ``info`` and returns declarations with the same keys:
#   {"of": ["Gather Current"], "once": "turn", "state": "<label>", "key": "<unique>",
#    "source_record": "<required source id>", "always": True, "available": callable(engine, actor) -> bool}
# ``source_record`` is required; ``declarations`` adds the ``origin`` tag, not the provider.
# ``always`` means the grant belongs to an owned feature rather than a running
# state; ``available`` is an optional pure gate (for example "after the Attack
# action").
PROVIDERS: list = []
PREDICATES: dict = {}


def provider_origin(provider) -> str:
    """Stable identity of a registered declaration provider."""
    return f"{provider.__module__}.{provider.__qualname__}"


def declarations(info: dict[str, Any]) -> list[dict[str, Any]]:
    """State grants include those on options and while_active follow-up buttons."""
    from .factory_compiler import _every_row

    out = []
    for key in info["owned_ids"]:
        mechanic = info["mechanics"].get(key) or {}
        if mechanic.get("free_moves"):
            out.append({"state": mechanic["name"], "mechanic": key, "source_record": key, "origin": "move",
                        "of": mechanic["free_moves"], "always": True, "once": "round"})
        for row in _every_row([mechanic.get(key) for key in ("effects", "options", "while_active")]):
            if row.get("type") == "state" and row.get("free_use"):
                # mechanic feeds the funding key; source_record is provenance. Equal here, but distinct fields.
                every = [{"state": str(row["name"]), "mechanic": key, "source_record": key, "range_for": row.get("range_for") or {}, **spec, "origin": "state"}
                         for spec in row["free_use"]]
                out.extend([one for one in every if one not in out])  # each option of a choice may give the same state: that is one grant; twice in one list is two
    for provider in PROVIDERS:
        out.extend({**spec, "origin": provider_origin(provider)} for spec in provider(info) or [])
    return out


def _live(engine: Any, actor: Any, grant: dict[str, Any]) -> bool:
    """Whether this grant is running and still has its once-per limit free."""
    if grant["once"] and actor.turn_flags.get(_flag(engine, grant)):
        return False
    if grant.get("always"):
        gate = grant.get("requires")
        if not gate:
            return True
        predicate = PREDICATES.get(gate)  # an unregistered gate fails closed, never raises (BRS1F12R 6)
        return bool(predicate(engine, actor)) if predicate else False
    from .event_filters import used_aspects
    from .typed_executor import active

    return active(engine, actor, grant["state"]) is not None and not (
        grant.get("other_aspect") and grant["other_aspect"] == [aspect for aspect in used_aspects(engine, actor) if aspect][-1])


def _aspect_technique(action: Any, up_to: int | bool) -> bool:
    from .typed_executor import CP_POOLS

    return bool(((action.parameters or {}).get("typed") or {}).get("aspect")) and action.economy.value in ("ACTION", "BONUS_ACTION") \
        and 0 < (paid := sum(amount for pool, amount in action.costs if pool in CP_POOLS)) and (up_to is True or paid <= up_to)


def _free_copies(info: dict[str, Any], reactions: Any) -> list[Any] | None:
    declared = declarations(info)
    if not declared:
        return None
    from .gate2_runtime_models import EconomyKind

    made = []
    for index, spec in enumerate(declared):
        wanted = [str(name) for name in spec.get("of") or ["an Aspect technique"]]
        grant = {"state": spec["state"], "once": spec.get("once", "turn"),
                 "key": f"{spec.get('mechanic') or spec.get('key') or 'free_use'}:{index}", "of": wanted,
                 "source_record": spec["source_record"]}
        if spec.get("origin") == "move":
            for row in reactions:
                if row["feature_id"] in wanted and not row.get("free"):
                    row["free_economy"] = grant
        if spec.get("costless") is True and spec.get("keep_economy") and spec.get("origin") == "state":
            for row in reactions:
                if row["feature_id"] in wanted or row.get("name") in wanted:
                    row.setdefault("free_uses", []).append(grant)
        for action in info["actions"]:
            name, typed = str(action.display_name), dict((action.parameters or {}).get("typed") or {})
            source = typed.get("option_of") or typed.get("source")
            if action.economy == EconomyKind.NONE or not (
                    _aspect_technique(action, spec["techniques"]) if spec.get("techniques")
                    else action.economy.value == "BONUS_ACTION" and "typed" in (action.parameters or {}) if spec.get("bonus_actions")
                    else any(want in (name, source) or name.startswith(want + ":") for want in wanted)):
                continue
            if spec.get("distinct_source"):
                # Both orders count. Two ordinary uses are still governed by the property itself.
                action.parameters["distinct_source"] = source
            feet = (spec.get("range_for") or {}).get(typed.get("source"))
            if feet is not None:
                typed["range_ft"] = int(feet)
                typed["effects"] = [{**row, "distance_ft": int(feet)} if row.get("type") == "teleport" else row for row in typed.get("effects") or []]
            # "without spending CP or Stamina" (Void's Empty Step in a Court or Incarnation): the same economy, no cost.
            costless, keep = bool(spec.get("costless")), bool(spec.get("keep_economy"))
            # "with one free Formula Intensification option": the CP one of this ability's own improvements adds
            waived = spec["waives"]["cp"] if spec.get("waives") and spec["waives"]["modifier"] in json.dumps(typed) else 0
            economy = action.economy if keep else EconomyKind(spec["economy"].upper()) if spec.get("economy") else EconomyKind.NONE
            costs = (tuple(cost for cost in action.costs if isinstance(spec["costless"], str) and cost[0] != "resource:core." + spec["costless"]) if costless
                     else tuple((pool, int(spec["cp"])) for pool, _ in action.costs) if spec.get("cp")
                     else tuple((pool, max(1, amount - spec["less"])) for pool, amount in action.costs) if spec.get("less")
                     else tuple((pool, amount - waived) for pool, amount in action.costs if amount > waived))
            if costs != action.costs and typed.get("attack_modifier_selected"):  # one price for the whole copy: its modifiers ask nothing more on the hit
                typed["attack_modifier_selected"] = {key: {**taken, "payment": []} for key, taken in typed["attack_modifier_selected"].items()}
            made.append(action.model_copy(update={
                "source_definition_id": f"{action.source_definition_id}+free{index}",
                "display_name": f"{name} (no Bonus Action)" if spec.get("origin") == "move" else
                                f"{name} ({'no cost' if costless and keep else spec['economy'].replace('_', ' ') if spec.get('economy') else f"{spec['cp']} CP" if spec.get('cp') else 'free'})",
                "economy": economy, "costs": costs,
                "range_ft": int(feet) if feet is not None else action.range_ft,
                "parameters": {**action.parameters, "typed": typed, "free_use": {**grant,
                                                                  **({"other_aspect": typed["aspect"]} if spec.get("other_aspect") else {}),
                                                                  **({"always": True} if spec.get("always") else {}),
                                                                  **({"title": str(spec["title"])} if spec.get("title") else {}),
                                                                  **({"requires": spec["requires"]} if spec.get("requires") else {})},
                               **({"state_range_rule": {"state": spec["state"]}} if feet is not None else {})}}))
    # A menu row describes an effect, not its grant. Keep independent grants
    # (and their once-per limits) behind one mechanically identical action.
    from .canonical import canonical_sha256
    unique = {}
    for action in made:
        parameters = dict(action.parameters)
        rule = parameters.pop("free_use")
        # Range-granted rows must not merge with ordinary-range rows. Within
        # each ranged group, preserve the source gates as alternatives below.
        range_rule = parameters.pop("state_range_rule", None)
        identity = action.model_dump(mode="json")
        identity.pop("source_definition_id")
        identity["parameters"] = parameters
        identity["range_requires_grant"] = range_rule is not None
        key = canonical_sha256(identity)
        previous = unique.get(key)
        grants = [rule] if previous is None else [*previous.parameters["free_use"]["grants"], rule]
        # Range gates belong to their source states, which can differ from the
        # free-use grant (for example a free copy of a state-range variant).
        # Keep ranged/unranged rows distinct and union only actual range gates.
        ranged_states = list((previous.parameters.get("state_range_rule") or {}).get("states", [])) if previous else []
        if range_rule is not None:
            ranged_states.extend(range_rule.get("states", [range_rule.get("state")]))
        ranged_states = list(dict.fromkeys(state for state in ranged_states if state))
        base = action if previous is None else previous
        unique[key] = base.model_copy(update={"parameters": {
            **parameters, "free_use": {**grants[0], "grants": grants},
            **({'state_range_rule': {'states': ranged_states}} if ranged_states else {})}})
    return list(unique.values()) or None


def _flag(engine: Any, rule: dict[str, Any]) -> str:
    return f"free_use_{rule['key']}" + {"round": f"_round_{engine.state.round_number}", "fight": "_round_fight"}.get(rule["once"], "")


def _available_grant(engine: Any, actor: Any, rule: dict[str, Any]) -> dict[str, Any] | None:
    return next((grant for grant in rule.get("grants", [rule]) if _live(engine, actor, grant)), None)


def _offered_while_the_state_lasts(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    rule = ((action.parameters or {}).get("free_use") if action is not None else None)
    if action and (source := action.parameters.get("distinct_source")):
        used = actor.turn_flags.get(f"typed_once_turn:source:{source}")
        if used == "grant" or used and rule:
            return False
    if not rule:
        return None
    return False if _available_grant(engine, actor, rule) is None else None


def _spend_the_free_use(ctx: Any) -> None:
    rule = (ctx.action.parameters or {}).get("free_use")
    if source := ctx.action.parameters.get("distinct_source"):
        ctx.actor.turn_flags[f"typed_once_turn:source:{source}"] = "grant" if rule else "ordinary"
    if rule:
        from .needle import ask
        available = [grant for grant in rule.get('grants', [rule]) if grant['once'] and _live(ctx.engine, ctx.actor, grant)]
        if not available:
            return
        # Spend the least flexible grant by default; all alternatives remain
        # available through a journaled choice for human and model seats.
        preferred = sorted(available, key=lambda g: (len(g.get('of', [])), g['state'], g['key']))
        labels = {g['key']: grant_label(g) + f' — spend this {g.get("once", "turn")}\'s free use of ' + ' or '.join(g.get('of', [ctx.action.display_name]))
                  for g in available}
        selected = ([available[0]['key']] if len(set(labels.values())) == 1 else
                    ask(ctx.engine, getattr(ctx, 'intent', None), 'free-use:' + ctx.action.source_definition_id,
                        ctx.actor, CHOICE, [g['key'] for g in available],
                        preferred=[g['key'] for g in preferred],
                        labels=labels,
                        name=ctx.action.display_name,
                        prompt=f'Choose which free use funds {ctx.actor.display_name}\'s {ctx.action.display_name}.',
                        prompt_context={'action_name': ctx.action.display_name, 'affected_id': ctx.actor.entity_id}))
        grant = next((g for g in available if selected and g['key'] == selected[0]), None)
        if grant is not None:
            ctx.actor.turn_flags[_flag(ctx.engine, grant)] = True


def grant_label(grant: dict) -> str:
    """Player-facing source name for a grant: its declared title, else its state name in plain words.

    The compiled declaration carries the printed ability name (the
    variant's picker label as ``title``), so combat reads the name from its own data and never resolves
    an internal state key against the authoring files (BRS1F25 lead review). The state key itself is an
    engine identifier (``br_variant:<authority id>``), so it is never shown raw: a grant without a title
    (a talent's own state, such as "court_of_charged_paths") reads as "Court Of Charged Paths".
    """
    title = grant.get('title')
    if title:
        return str(title)
    raw = str(grant.get('state') or '')
    if raw.startswith('br_variant:'):
        # No compiled title: describe the ability in plain words; the authority id is never player text.
        return 'Body Refining variant'
    state = raw.split(':')[-1]
    words = re.sub(r'[_\-\s]+', ' ', state).strip()
    return words.title() if words else 'Active talent state'


# Persisted in saved fights as reaction_source_id; keep the pre-move literal
# so recorded funding answers still match after the module move.
CHOICE = 'choice:free_uses.funding'
