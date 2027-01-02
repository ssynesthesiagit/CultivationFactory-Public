"""Pure attack reach shared by native menus, attacks and reactions.

No catalog rewriting, query cache or new saved schema is needed.
"""
from .event_filters import suits


def melee(action):
    typed = action.parameters.get('typed') or {}
    attacks = [row for row in typed.get('effects') or [] if row.get('type') == 'attack']
    if attacks:
        return not any('ranged' in str(row.get('attack_kind')) or 'thrown' in str(row.get('attack_kind'))
                       for row in attacks) and not typed.get('range_ft')
    return action.resolution_kind == 'ATTACK' and action.range_ft is None


def maximum(engine, actor, action, *, base=None, opportunity=False, reaction=False):
    """Current attack range/reach in feet; None retains an unbounded base query."""
    if action.parameters.get("needs_target") == ["held reach"]:
        from .event_filters import widest
        return widest(engine, actor, {"within_ft": "weapon_range"}, "within_ft")
    bound = action.parameters.get("range_from_action")
    if bound:
        # A harmless reach-based technique may use a particular held weapon's
        # current reach without pretending to be an attack itself.
        linked = engine.action_catalog.get(str(bound))
        if linked is None or linked.owner_id != actor.entity_id or linked.parameters.get("range_from_action"):
            raise ValueError("range_from_action requires an owned, direct action binding")
        return current_reach(engine, actor, linked, opportunity=opportunity)
    if base is None:
        base = action.range_ft if action.range_ft is not None else action.reach_ft
    if base is not None:
        # A held condition or a passive trait may lengthen Opportunity Attacks alone with one weapon group ("opportunity_reach";
        # with ``reactions`` every attack made as a Reaction; ``answers`` lists the reactions a trait extends),
        # or stretch ranged weapon attacks out to a printed distance ("ranged_range_ft").
        from .source_compilation import _traits
        from .typed_executor import condition_rules

        typed = (action.parameters or {}).get('typed') or {}
        rows = condition_rules(actor, engine=engine)
        plus = sum(row['melee_plus_ft'] for row in rows if row.get('melee_plus_ft')
                   and ('melee_plus_for' not in row or suits(typed, set(row['melee_plus_for'])))) if rows and melee(action) else 0
        if rows and engine.labyrinth and melee(action):
            for row in rows:
                if "melee_reach_ft" in row:
                    return row["melee_reach_ft"]
        if opportunity:
            longer = [*(row['opportunity_reach'] for row in rows if row.get('opportunity_reach')), *_traits(engine, actor, 'opportunity_reach')]
            base = int(base) + sum(int(row['ft']) for row in longer if suits(typed, {row['group']}))
        elif reaction and (longer := [*(row['opportunity_reach'] for row in rows if (row.get('opportunity_reach') or {}).get('reactions')),
                                     *(row for row in _traits(engine, actor, 'opportunity_reach') if action.source_definition_id in row.get('answers', ()))]):
            base = int(base) + sum(int(row['ft']) for row in longer if suits(typed, {row['group']}))
        elif typed.get('weapon') and int(typed.get('range_ft') or 0) > 5:
            base = max([int(base)] + [int(row['ranged_range_ft']) for row in rows if row.get('ranged_range_ft')])
            base = farther(engine, actor, int(base), typed)
        elif engine.state.current_actor_id == actor.entity_id and typed.get('weapon') and melee(action) \
                and (longer := [row for row in _traits(engine, actor, 'turn_reach') if suits(typed, {row['group']})]):
            base = int(base) + sum(int(row['ft']) for row in longer) + plus
        elif plus:
            base = max(min(5, int(base)), int(base) + plus)
        elif int(base) > 5 and suits(typed, {'reach'}) and any('reach' in (row.get('weapon_loses') or ()) for row in rows):
            base = int(base) - 5
        if is_unarmed(action):
            from .path_numbers import _rows
            from .item_charges import stores
            for rule in _rows(engine, actor, "charged_reach"):
                if any(rule["kind_item"] in item.data["kinds"] for item in stores(engine, actor, actor)):
                    base += rule["ft"]
        if rows and not opportunity and engine.state.current_actor_id == actor.entity_id and is_unarmed(action):
            base += sum(row.get('unarmed_turn_ft', 0) for row in rows)
        if not opportunity and any(isinstance(e, dict) and e.get('shield_disc') for e in typed.get('effects') or []):
            base = int(base) + sum(int(row.get('shield_throw_ft') or 0) for row in rows)
        if not opportunity and (paid_reach := list(_traits(engine, actor, 'aspect_paid_reach'))):
            from .typed_reactions import _aspect

            aspect = typed.get('aspect') or _aspect(typed.get('source')) or _aspect((typed.get('modifier') or {}).get('id'))
            pools = {r for r, amt in (action.costs or ()) if amt > 0}
            base = int(base) + sum(int(row['ft']) for row in paid_reach if row['aspect'] == aspect and row['pool'] in pools)
        if str(action.target_kind).startswith('HOSTILE'):  # "every other creature counts as 30 feet farther away from it"
            for row in rows:
                if row.get('farther_ft') and not row.get('farther_from'):
                    base = max(int(base) - int(row['farther_ft']), min(int(base), int(row.get('farther_least_ft') or 0)))
    return None if base is None else int(base)


def farther(engine, actor, base, typed):
    """A range of its ranged weapon attacks as conditions change it (rules "ranged_plus_ft", and "ranged_percent": 150 for half
    again as far; "named_plus_ft" {"of", "ft", "thrown", "while"}: only this ability's attacks, a thrown weapon's by its own number),
    and the passive trait "range_reach" for one kind of weapon."""
    from .event_filters import _in_state, suits, weapon_words
    from .source_compilation import _traits
    from .typed_executor import condition_rules

    rows = condition_rules(actor, engine=engine)
    for row in rows:
        base = base * (row.get('ranged_percent') or 100) // 100
        if typed.get('thrown_equipment'):
            base *= row.get('thrown_times', 1)
    for more in (row['named_plus_ft'] for row in rows if row.get('named_plus_ft')):
        if more['of'] in (typed.get('source'), typed.get('option_of')) and (not more.get('while') or _in_state(engine, actor, actor, more['while'])):
            base += more['thrown'] if more.get('thrown') and 'bow' not in weapon_words(typed) else more['ft']
    return base + sum(int(row.get('ranged_plus_ft') or 0) for row in rows) + sum(int(row['ft']) for row in _traits(engine, actor, 'range_reach') if suits(typed, {row['group']}))


def spec_maximum(engine, actor, source, spec):
    """Current reach during declaration and after reactions; never cache totals."""
    base = int(spec.get('range_ft') or spec.get('reach_ft') or 5)
    action = spec.get('reach_action') or engine.action_catalog.get(source)
    return base if action is None else maximum(engine, actor, action, base=base)


from typing import Any

from .catalog_queries import catalog_fact, owned_actions

KIND = "reach_bonus"
MARK = "reach_bonus"


def _feet(row: dict[str, Any], cl: int) -> int:
    """A reach row's feet at this fighter's CL: ``feet_by_cl`` bands ([[low, high, feet], ...], the
    dice_by_cl shape) when printed ("+5 feet, +10 feet at CL 11"), else the row's single ``feet``."""
    for low, high, feet in row.get("feet_by_cl") or []:
        if int(low) <= cl <= int(high):
            return int(feet)
    return int(row.get("feet") or 0)


def _rows(mechanics: dict[str, Any], owned: list[str]) -> list[tuple[str, dict[str, Any]]]:
    out = []
    for mid in owned:
        for row in (mechanics.get(mid) or {}).get("effects") or []:
            if isinstance(row, dict) and row.get("type") == "path_passive" and row.get("kind") == KIND:
                # Several expressions can teach the same reach increase.
                item = (mid.rpartition("::")[2].partition("+")[0], row)
                if item not in out:
                    out.append(item)
    return out


def _variants(info: dict[str, Any], actions: list[Any], owned: list[str], skip: set[str] | None = None,
              *, unarmed_only: bool = False) -> list[Any]:
    """One menu variant per matching melee attack, plus the combined-reach entry.  ``skip`` are base actions that already
    have their variant in the catalog (so a second pass never adds the same action twice).  ``unarmed_only`` keeps the late
    pass to attacks that carry no weapon, whose dice are therefore already final at that point."""
    mechanics = info.get("mechanics") or {}
    cl = int(((info.get("numbers") or {}).get("cl")) or 1)
    rows = _rows(mechanics, list(owned))
    if not rows:
        return []
    from .factory_compiler import body_key_name, constitution_typed, integrated_bases

    # An integrated weapon's "(Constitution)" form (combat/factory_compiler.py) gets its reach variant too: this hook does not
    # see the variants that one adds, so it builds the Constitution form of each integrated base here.
    skip = skip or set()
    pool = [action for action in actions
            if not unarmed_only or ({str(row.get("attack_kind") or "") for row in _attacks(action)} & {"unarmed", "natural"}
                                    or ".natural." in action.source_definition_id)]
    integrated = {base.source_definition_id for base in integrated_bases({**info, "owned_ids": list(owned), "actions": pool})}
    made = []
    for action in pool:
        if action.source_definition_id in skip:
            continue
        matched = [(mid, row) for mid, row in rows
                   if _feet(row, cl) > 0 and _matches(action, row.get("attacks") or "unarmed")]
        if not matched:
            continue
        combined_forms = None
        for mid, row in matched:
            feet = _feet(row, cl)
            rule = {"feature_id": mid, "feet": feet, "own_turn": bool(row.get("own_turn")), "state": row.get("state"),
                    "min_resource": list(row.get("min_resource") or []), "base": action.source_definition_id}
            forms = [("", "", action.parameters)]
            if action.source_definition_id in integrated:
                typed = (action.parameters or {}).get("typed") or {}
                forms.append(("#integrated_con", f" ({body_key_name(info)})", {**action.parameters, "typed": constitution_typed(info, typed)}))
            if combined_forms is None:
                combined_forms = forms
            for suffix, label, parameters in forms:
                made.append(action.model_copy(update={
                    "source_definition_id": f"{action.source_definition_id}{suffix}.reach_{feet}.{mid.rsplit('.', 1)[-1]}",
                    "display_name": f"{action.display_name}{label} (reach +{feet} ft)",
                    "range_ft": int(action.range_ft or 5) + feet,
                    "parameters": {**parameters, "variant_of": action.source_definition_id, MARK: {**rule, "menu_variant": False}},
                }))
        persistent: dict[str, int] = {}
        turn_bonus = 0
        for mid, row in matched:
            feet = _feet(row, cl)
            if row.get("own_turn"):
                turn_bonus = max(turn_bonus, feet)
            else:
                persistent[mid] = max(persistent.get(mid, 0), feet)
        maximum = int(action.range_ft or 5) + turn_bonus + sum(persistent.values())
        rule = {"base": action.source_definition_id, "menu_variant": True}
        for suffix, label, parameters in combined_forms or [("", "", action.parameters)]:
            made.append(action.model_copy(update={
                "source_definition_id": f"{action.source_definition_id}{suffix}.combined_reach",
                "display_name": f"{action.display_name}{label} (extended reach)",
                "range_ft": maximum,
                "parameters": {**parameters, "variant_of": action.source_definition_id, MARK: rule},
            }))
    return made


def reach_variants(info: dict[str, Any]) -> list[Any] | None:
    return _variants(info, list(info["actions"]), list(info["owned_ids"])) or None


def late_reach_variants(info: dict[str, Any]) -> dict[str, Any] | None:
    """The same variants for the unarmed and natural attacks another plug-in added as actions of its own (a
    granted Batter): ``compile_actions`` only sees the catalog as it stood when the hooks began, and those
    actions are in the fight by the time maneuvers are built.  Weapon attacks keep the variants the earlier pass built --
    their dice are only bound after maneuvers -- so each source id still has exactly one owner, and any attack that already
    carries its variant is left alone."""
    actions = list(info.get("actions") or [])
    carried = {str((rule or {}).get("base")) for action in actions for rule in [(action.parameters or {}).get(MARK)] if rule}
    made = _variants(info, actions, list(info.get("owned") or []), skip=carried, unarmed_only=True)
    return {"actions": made, "rows": []} if made else None


def _attacks(action: Any) -> list[dict[str, Any]]:
    typed = (action.parameters or {}).get("typed") or {}
    return [e for e in typed.get("effects") or [] if isinstance(e, dict) and e.get("type") == "attack"]


def is_unarmed(action: Any) -> bool:
    """Shared body-attack classification for reach variants and natural reach."""
    kinds = {str(e.get("attack_kind") or "") for e in _attacks(action)}
    return "unarmed" in kinds or ".natural." in action.source_definition_id


def _matches(action: Any, attacks: Any) -> bool:
    rows = _attacks(action)
    if not rows or (action.parameters or {}).get(MARK) or int(action.range_ft or 5) > 15:
        return False
    kinds = {str(e.get("attack_kind") or "") for e in rows}
    if any("ranged" in kind or "thrown" in kind for kind in kinds):
        return False
    typed = (action.parameters or {}).get("typed") or {}
    if typed.get("reaction_attack") or typed.get("opportunity_of"):
        return False
    unarmed = is_unarmed(action)
    if attacks == "unarmed":
        return unarmed
    if attacks == "melee":
        return True
    if isinstance(attacks, dict) and attacks.get("groups"):  # weapon groups or weapon properties

        return suits(typed, set(attacks["groups"]))
    if isinstance(attacks, dict) and attacks.get("group"):
        from .factory_compiler import in_group

        return in_group(typed, str(attacks["group"]))
    words = [str(word).lower() for word in (attacks or [])]
    return bool(typed.get("weapon")) and any(word in action.display_name.lower() for word in words)


def _reaches(catalog: Any) -> tuple[dict, dict, dict, dict]:
    """By owner and id: every action, and the reach rules of the longer forms of each attack. By owner: how far its base melee attacks
    without a longer form reach, and the list of those with one."""
    by_id, longer = {}, {}
    for action in catalog.values():
        by_id.setdefault((action.owner_id, action.source_definition_id), action)
        rule = (action.parameters or {}).get(MARK)
        if rule:
            longer.setdefault((action.owner_id, rule.get("base")), []).append(rule)
    plain, lengthened = {}, {}
    for action in catalog.values():
        typed = (action.parameters or {}).get("typed") or {}
        # A fighter reaches as far as its weapon or its body; an art or a modifier that strikes farther lengthens only itself.
        if (action.parameters.get(MARK) or not _is_melee(action) or action.costs or typed.get("ability") or typed.get("variant_of")
                or typed.get("through_after_move") or typed.get("target_requires_mark")):
            continue
        if (action.owner_id, action.source_definition_id) in longer:
            lengthened.setdefault(action.owner_id, []).append(action)
        else:
            plain[action.owner_id] = max(plain.get(action.owner_id, 5), int(action.range_ft or 5))
    return by_id, longer, plain, lengthened


def current_reach(engine: Any, actor: Any, action: Any, *, opportunity: bool = False) -> int:
    """Shared by White Heron's sweeps/guard/strikes and natural_reach_ft. Resolve catalog reach once.

    Turn-only variants are alternative totals (White Wing includes Integration);
    active persistent increases add to that total. Inactive variants grant nothing.
    This helper does not change the catalog or other actors' attack menus.
    """
    rule = (action.parameters or {}).get(MARK) or {}
    base_id = rule.get("base") or action.source_definition_id
    by_id, longer, _, _ = catalog_fact(engine, "reaches", _reaches)
    base = by_id.get((actor.entity_id, base_id))
    reach = int(base.range_ft or 5) if base is not None else int(action.range_ft or 5) - int(rule.get("feet") or 0)
    turn_bonus, persistent = 0, {}
    for other_rule in longer.get((actor.entity_id, base_id), ()):
        if not applies(engine, actor, other_rule, opportunity=opportunity):
            continue
        feet = int(other_rule.get("feet") or 0)
        if other_rule.get("own_turn"):
            turn_bonus = max(turn_bonus, feet)
        else:
            key = str(other_rule.get("feature_id"))
            persistent[key] = max(persistent.get(key, 0), feet)
    return reach + turn_bonus + sum(persistent.values())


NATURAL_REACH_FT = 5


def natural_reach_ft(engine: Any, actor: Any) -> int:
    """How far ``actor`` reaches with its own body, in feet: 5 feet, plus whatever printed body form is on.

    "Natural reach" is a printed requirement several talents share -- Brute's Get Over Here applies Manhandle talents
    normally "but talents requiring natural reach function only if the target ends within natural reach" -- so the
    question is about the creature, not about one action being resolved. This is ``current_reach`` restricted to the
    creature's own unarmed and natural-weapon attacks, which is exactly where the printed body increases live:
    Calamity Briar Incarnation's "Unarmed reach +10 feet" while that state is on, Oni Form's +5, Crown of Black Thorns'
    +5 while it holds a Demon Spine on its own turn. Same rows, same state/turn/resource requirements, same stacking as
    the attack menus, so one printed increase is honoured everywhere it appears.

    It never reads a weapon's reach (``typed_reactions.physical_melee_reach``, the best melee weapon's reach) and never
    reads the range of the action being resolved, so a 10-foot reach spear and a 30-foot tether are not natural reach. A
    creature with no reach row on any of its own unarmed attacks reads 5 feet, which is what every creature without a
    printed body increase reads.

    Users: Manhandle's Takedown.
    """
    best = NATURAL_REACH_FT
    by_id = catalog_fact(engine, "reaches", _reaches)[0]
    for action in owned_actions(engine, actor.entity_id):
        rule = (action.parameters or {}).get(MARK) or {}
        # Only the per-feature records name the row that lengthens the body; the combined variant carries no feet of
        # its own, and a base action carries no rule at all.
        if rule.get("menu_variant") is not False:
            continue
        base = by_id.get((actor.entity_id, rule.get("base")))
        if base is None or not is_unarmed(base):
            continue
        best = max(best, current_reach(engine, actor, action))
    return best


def applies(engine: Any, actor: Any, rule: dict[str, Any], *, opportunity: bool = False) -> bool:
    if rule.get("own_turn") and (opportunity or engine.state.current_actor_id != actor.entity_id):
        return False
    if rule.get("state"):
        from .typed_executor import active

        if not active(engine, actor, str(rule["state"])):
            return False
    if rule.get("min_resource"):
        resource, amount = rule["min_resource"]
        if int(actor.resources.get(resource, 0) or 0) < int(amount):
            return False
    return True


def _is_melee(action: Any) -> bool:
    """A base (non-variant) catalog action that strikes in melee: reach, not range."""
    rows = _attacks(action)
    if not rows:
        return False
    if any("ranged" in str(row.get("attack_kind") or "") or "thrown" in str(row.get("attack_kind") or "") for row in rows):
        return False
    return not ((action.parameters or {}).get("typed") or {}).get("range_ft")


def melee_reach(engine: Any, actor: Any, *, opportunity: bool = False) -> int:
    """How far this fighter reaches in melee right now: the widest of its own base melee attacks plus the reach increases
    that are active for it (War-God Incarnation's "+5 feet" while the Incarnation is on).  For a printed "your reach" that
    is not about one named attack -- "when a hostile creature enters your reach" (Unyielding Advance).
    ``opportunity`` answers for an Opportunity Attack's reach, where a turn-only increase does not apply.  A fighter with
    no base melee attack reaches 5 feet.  Pure query: the catalog is only read and no state is written.
    """
    _, _, plain, lengthened = catalog_fact(engine, "reaches", _reaches)
    return max(plain.get(actor.entity_id, 5), 5, *(current_reach(engine, actor, action, opportunity=opportunity)
                                                   for action in lengthened.get(actor.entity_id, ())))


def offered(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    if action and (action.parameters.get("typed") or {}).get("through_after_move"):
        flags = actor.turn_flags
        if not flags.get("used_move") or flags.get("through_strike") or engine.state.current_actor_id != actor.entity_id:
            return False
        start, end = actor.position, engine.state.actors[candidate.target_ids[0]].position
        if engine.grid.distance_ft(start, end) != 10 or not any(
                a.active and all(2 * getattr(a.position, k) == getattr(start, k) + getattr(end, k) for k in ("x", "y", "z"))
                for a in engine.state.actors.values()):
            return False
    if actor.conditions and len(candidate.target_ids) == 1 and candidate.target_ids[0] in engine.state.actors:
        from .typed_executor import condition_rule_instances

        for held, row in condition_rule_instances(actor):  # one creature alone counts as farther away
            if row.get("farther_from") == "source" and held.source_actor_id == candidate.target_ids[0] and engine._distance_actor_to_actor(
                    actor, engine.state.actors[held.source_actor_id]) + row["farther_ft"] > (maximum(engine, actor, action) or 5):
                return False
    rule = (getattr(action, "parameters", None) or {}).get(MARK)
    if not rule:
        return None
    if rule.get("menu_variant"):
        base = catalog_fact(engine, "reaches", _reaches)[0].get((actor.entity_id, rule.get("base")))
        if base is None:
            return False
        # This extra menu choice represents only the distance beyond the base strike.
        if len(candidate.target_ids) != 1:
            return False
        target = engine.state.actors.get(candidate.target_ids[0])
        if target is None:
            return False
        from .dao_image import attack_distance
        distance = attack_distance(engine, actor, target)
        return (int(base.range_ft or 5) < distance <= current_reach(engine, actor, action))
    if rule.get("menu_variant") is False:
        return False
    return None if applies(engine, actor, rule) else False


def attack_in_current_reach(ctx: Any, target: Any, effect: dict[str, Any]) -> bool | None:
    """Recheck an extended menu strike against the same active reach used to offer it."""
    rule = (ctx.action.parameters or {}).get(MARK) or {}
    if not rule.get("menu_variant"):
        return None
    from .dao_image import attack_distance
    return attack_distance(ctx.engine, ctx.actor, target) <= current_reach(ctx.engine, ctx.actor, ctx.action)


def opportunity(engine: Any, actor: Any, action: Any) -> Any | None:
    base = ((action.parameters or {}).get("typed") or {}).get("opportunity_of") or action.source_definition_id
    # Compilation may bind the generic Opportunity Attack to a reach-variant
    # action. Compare against that variant's original action so its active
    # reach rule is not lost at this second level of indirection.
    seen: set[str] = set()
    bound_reach_variant = False
    while base not in seen:
        seen.add(base)
        bound = engine.action_catalog.get(base)
        rule = ((bound.parameters or {}).get(MARK) or {}) if bound is not None and bound.owner_id == actor.entity_id else {}
        if not rule.get("base"):
            break
        bound_reach_variant = True
        base = str(rule["base"])
    persistent: dict[str, int] = {}
    owned = owned_actions(engine, actor.entity_id)
    for other in owned:
        rule = (other.parameters or {}).get(MARK)
        if not rule or rule.get("base") != base:
            continue
        if applies(engine, actor, rule, opportunity=True):
            feature = str(rule.get("feature_id") or other.source_definition_id)
            persistent[feature] = max(persistent.get(feature, 0), int(rule.get("feet") or 0))
    bonus = sum(persistent.values())
    if bonus <= 0 and not bound_reach_variant:
        return None
    # The compiler may already have copied a reach variant into the generic
    # Opportunity Attack. Start from the unmodified base range so this hook
    # applies the active rows exactly once.
    original = next((candidate for candidate in owned if candidate.source_definition_id == base), None)
    base_range = int(original.range_ft or 5) if original is not None else int(action.range_ft or 5)
    return action.model_copy(update={"range_ft": base_range + bonus})
