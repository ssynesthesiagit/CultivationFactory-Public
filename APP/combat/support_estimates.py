"""Pure useful recovery queries for controller scoring, sharing execution rules.

Only immediate executable effects count. Query-local preparation is reused for
an action's target variants; no cache or mutation is stored on the fight.
"""
from .effect_eligibility import eligible
from .temp_hp_terms import fold_temp_hp
from .typed_amounts import average_amount


def prepare(engine, actor, action):
    from .typed_executor import Context, rules
    typed = action.parameters.get('typed') or {}
    effects = [row for row in typed.get('effects') or () if isinstance(row, dict)
               and row.get('type') in {'healing', 'temp_hp'} and not row.get('deferred')]
    if not effects:
        return None
    ctx = Context(engine, actor, action, None, typed, [])
    ready, folded = [], set()
    for effect in effects:
        if id(effect) in folded or not eligible(ctx, effect):
            continue
        if effect['type'] == 'temp_hp':
            effect = fold_temp_hp(effects, effect, folded, eligible=lambda row: eligible(ctx, row))
        parts = (effect.get('parts') or [effect]) if effect['type'] == 'temp_hp' else [effect]
        amount = sum(average_amount(part, ctx.numbers,
            trigger_damage=getattr(engine, '_typed_trigger_damage', 0),
            unknown=rules()['defaults'].get('unknown_formula_value', 0))
            for part in parts)
        ready.append((effect, amount))
    return ready


def menu_recovery(engine, actor, candidate, action):
    """Preview the default choice of a simple single-recipient aid menu.

    Reuse the engine's idle-option test and recovery projection. Never call
    picked_options or ask. Random, paid, deferred and stateful menus need
    a real resolution and receive no estimate.
    """
    if action.target_kind not in {"SELF", "ALLY_OR_SELF", "ALLY"} or len(candidate.target_ids) != 1:
        return None
    typed = action.parameters.get("typed") or {}
    rows = typed.get("effects") or ()
    if len(rows) != 1 or not isinstance(rows[0], dict) or rows[0].get("type") != "choose_effects":
        return None
    spec = rows[0]
    if (not typed.get("source") or spec.get("chooser", "actor") != "actor" or spec.get("count", 1) != 1
            or any(spec.get(k) for k in ("of_menu", "rolled", "options_from", "more_while", "unlike",
                                        "same_for_all", "deferred", "added_to"))):
        return None
    target = engine.state.actors.get(candidate.target_ids[0])
    if target is None or target.team_id != actor.team_id or not target.active:
        return None
    from .typed_executor import Context
    from .effect_choose_from import nothing_to_act_on
    from .ai_worth import preferred_effects
    entries = {}
    ctx = Context(engine, actor, action, None, typed, [target], target)
    for row in spec.get("options") or ():
        effects = row.get("effects") or ()
        if (row.get("costs") or row.get("while") or row.get("while_target") or row.get("rider")
                or any(e.get("type") not in {"remove_condition", "healing", "temp_hp"} for e in effects)):
            return None
        if not nothing_to_act_on(ctx, target, effects):
            entries[row["label"]] = row
    if not entries:
        return None
    preferred = preferred_effects(ctx, actor, target, entries)
    chosen = entries[preferred[0]] if preferred else next(iter(entries.values()))
    simple = {**action.parameters, "typed": {**typed, "effects": chosen["effects"]}}
    return recovery(engine, actor, candidate, action.model_copy(update={"parameters": simple}))


def group_recovery(engine, actor, candidate, action):
    """The same estimate for the allies an `extra_targets` row reaches: as many as it counts, the neediest first."""
    from .extra_targets import _count, feet_from_user, fits
    from .typed_executor import Context
    typed = action.parameters.get("typed") or {}
    row = next((e for e in typed.get("effects") or () if e.get("type") == "extra_targets" and e.get("who") == "ally"), None)
    if row is None:
        return None
    reach = feet_from_user(engine, actor, action, row)
    if reach is None:
        return None
    single = action.model_copy(update={"parameters": {**action.parameters, "typed": {**typed, "effects": row["effects"]}}})
    found = []
    for ally in engine.state.actors.values():
        if (ally.team_id == actor.team_id and not (row.get("exclude_self") and ally is actor)
                and (not reach or not row.get("range_from_user", True) or engine._distance_actor_to_actor(actor, ally) <= reach)
                and fits(engine, actor, ally, row)):
            aimed = candidate.model_copy(update={"target_ids": (ally.entity_id,)})
            found += recovery(engine, actor, aimed, single) or menu_recovery(engine, actor, aimed, single) or ()
    found.sort(key=lambda gain: -gain["healing_hp"] - gain["temporary_hp"])
    return found[:_count(Context(engine, actor, action, None, typed, []), row, len(found))] or None


def recovery(engine, actor, candidate, action, *, cache=None):
    """Useful integer HP by recipient; None for actions without recovery rows.

    Existing Temporary HP is replaced, not added. Its increase is capped at
    missing HP as a conservative AI priority. Optional cache belongs to ONE
    context build only. No effect execution, spending, random roll or prompt.
    """
    if cache is not None:
        key = action.source_definition_id
        if key not in cache:
            cache[key] = prepare(engine, actor, action)
        effects = cache[key]
    else:
        effects = prepare(engine, actor, action)
    if effects is None:
        return group_recovery(engine, actor, candidate, action)
    from .typed_executor import Context, effect_subjects, _area_targets, stored_healing_reductions, condition_rules
    from .life_state import is_dead
    typed = action.parameters.get('typed') or {}
    targets = [engine.state.actors[aid] for aid in candidate.target_ids if aid in engine.state.actors]
    if candidate.destination and typed.get('area'):
        targets = _area_targets(engine, actor, candidate.destination, typed['area'], typed=typed)
    target = targets[0] if len(targets) == 1 else None
    ctx = Context(engine, actor, action, None, typed, targets, target)
    remaining, temps, values = {}, {}, {}
    for effect, amount in effects:
        for subject in effect_subjects(ctx, effect, harmful=False):
            if not subject.active or subject.team_id != actor.team_id or is_dead(subject):
                continue
            aid = subject.entity_id
            missing = remaining.setdefault(aid, max(0, subject.maximum_hp - subject.current_hp))
            row = values.setdefault(aid, {'target_id': aid, 'healing_hp': 0, 'temporary_hp': 0})
            if effect['type'] == 'healing':
                useful = min(missing, stored_healing_reductions(engine, subject, amount, consume=False))
                remaining[aid] -= useful
                row['healing_hp'] += useful
            elif not any(rule.get('temp_hp_denied') for rule in condition_rules(subject)):
                current = temps.setdefault(aid, subject.temporary_hp)
                grant = min(amount, missing) if effect.get('cap_at_missing_hp') else amount
                row['temporary_hp'] += min(max(0, missing - row['temporary_hp']), max(0, grant - current))
                temps[aid] = max(current, grant)
    return [values[aid] for aid in sorted(values)]
