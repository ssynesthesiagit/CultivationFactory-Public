"""Pure packet classification and identity for cover and weapon-hit riders.

attack_provenance adapts native/spec packets; the typed-hit adapters at the
end of this module adapt typed hit Contexts. Hand occupancy shares the physical-weapon ancestry queries. None of
these callers owns another copy of the delivery or identity rules.
"""
from .read_queries import shared_query


def weapon_variant_base(parameters):
    """Physical parent of an attack variant, including saved reach catalogs.

    Reach generation, weapon-hit provenance and hand occupancy share this
    public metadata contract. An unmarked action remains its own weapon.
    """
    parameters = parameters or {}
    return (parameters.get('variant_of') or (parameters.get('typed') or {}).get('variant_of')
            or (parameters.get('reach_bonus') or {}).get('base') or None)


def physical_weapon_id(source, parameters=None):
    """One physical id for off-hand/reach modes; used by hand occupancy and weapon-hit helpers.

    Share the existing variant-parent contract so newer and saved reach modes
    agree without duplicating ancestry rules in an ability plug-in.
    """
    return str(weapon_variant_base(parameters) or source).split('#', 1)[0]


def delivery_kind(typed, effect, parameters=None):
    """Only an actual weapon packet or weapon-damage cultivation hit is a weapon.

    Native packets without an effect may retain explicit equipment metadata: a
    stat block that names the physical weapon an attack delivers
    (``parameters.delivered_by``) is that weapon's packet, and the same
    declaration is its weapon identity. Unarmed/cultivation packets do not
    inherit that fallback from held gear.
    """
    kind = str((effect or {}).get('attack_kind') or (parameters or {}).get('attack_kind') or '')
    weapon = (kind in {'weapon', 'weapon_melee', 'weapon_ranged'}
              or (kind.startswith('cultivation') and bool(typed.get('weapon'))
                  and any(row.get('weapon_damage') for row in (effect or {}).get('on_hit') or ())))
    if effect is None and not kind:
        weapon = bool(typed.get('weapon') or (parameters or {}).get('delivered_by'))
    return 'weapon' if weapon else 'unarmed' if kind == 'unarmed' else 'cultivation' if kind.startswith('cultivation') else 'unknown'


def weapon_disabled(actor, source):
    """Whether a condition on this actor disables this weapon action: a Disarm, a Drop, a taken, bound or destroyed weapon.

    The engine's one comparison, shared by action legality and the melee reach
    query: the action's definition id (root before "#") against each
    condition's ``disables_action``.
    """
    weapon = str(source).split("#", 1)[0]
    return any(c.data.get("disables_action") == weapon for c in actor.conditions.values())


def available_weapons(engine, actor, words=(), *, include_busy=False, include_native=False):
    words = tuple(words)
    return shared_query(engine, ('available_weapons', id(actor), words, include_busy, include_native),
                        lambda: _available_weapons(engine, actor, words, include_busy=include_busy,
                                                   include_native=include_native), refs=(actor,))


def _weapon_actions(catalog):
    """Each owner's actions that are a weapon itself, or a native attack that names the weapon it delivers:
    no variants of one, no maneuvers or other attacks made with one."""
    weapons = {}
    for action in catalog.values():
        parameters = action.parameters or {}
        typed = parameters.get("typed") or {}
        if "#" in action.source_definition_id or weapon_variant_base(parameters):
            continue
        row = typed if typed.get("weapon") else parameters
        if (typed.get("weapon") and typed.get("delivered_by") or not typed.get("weapon") and not parameters.get("delivered_by")
                or any(row.get(key) for key in ("weapon_source_id", "maneuver_of", "opportunity_of"))):
            continue
        weapons.setdefault(action.owner_id, []).append(action)
    return weapons


def _own_and_borrowed(catalog):
    """Each owner's weapon actions as (its own, {another fighter's weapon: those it can use while it holds that one}), numbered
    in catalog order."""
    rows = {}
    for owner, actions in _weapon_actions(catalog).items():
        own, borrowed = rows[owner] = [], {}
        for number, action in enumerate(actions):
            required = action.parameters.get("requires_held_weapon")
            (borrowed.setdefault(required, []) if required else own).append((number, action))
    return rows


def _held_weapons(engine):
    """Which weapons of others each creature holds; one stuck in its body (combat/stuck.py) is not in its hand."""
    from .item_uses import is_destroyed

    held = {}
    for owner in engine.state.actors.values():
        for condition in owner.conditions.values():
            holder, weapon = condition.data.get("held_by"), condition.data.get("disables_action")
            if holder and not condition.data.get("stuck_in") and not is_destroyed(owner, key=str(condition.data.get("item_key") or ""), weapon=str(weapon or "")):
                held.setdefault(holder, set()).add(weapon)
    return held


def holds_taken(engine, actor, weapon):
    """Whether this creature has that weapon of somebody else's in hand."""
    return weapon in shared_query(engine, ('held_weapons',), lambda: _held_weapons(engine)).get(actor.entity_id, ())


def _available_weapons(engine, actor, words=(), *, include_busy=False, include_native=False):
    """Weapons currently in this actor's possession, optionally filtered by name.

    Own equipment is available unless disabled on its owner. Synthetic borrowed
    equipment additionally needs the engine's possession condition on any actor.
    Conditions remain the source of truth after table commit/reload and recovery.
    ``include_busy`` is for physical occupancy: a bound or otherwise unusable
    weapon still occupies its grip. Dropped, disarmed and taken weapons do not.
    Attack/delivery consumers retain the default usable-weapon query.
    ``include_native`` also names the physical weapon a legacy native stat block
    attack delivers (``parameters.delivered_by``), keyed by that item, with the
    declaring action as its catalogue row. A native attack is not a wielded
    catalogue weapon, so grip, draw/stow and proficiency queries keep the default.
    """
    from .catalog_queries import catalog_fact
    from .condition_requirements import condition_present
    from .item_uses import retirement_record
    from .typed_executor import condition_rules

    gear_inactive = not include_busy and any(rule.get("gear_inactive") for rule in condition_rules(actor))
    disabled = {c.data.get("disables_action") for c in actor.conditions.values()
                if retirement_record(c) or not include_busy or c.data.get("dropped_at") or c.data.get("held_by")
                or c.condition_id == "condition:typed.disarmed"}
    owned, borrowed = catalog_fact(engine, 'own_and_borrowed_weapons', _own_and_borrowed).get(actor.entity_id, ((), {}))
    if borrowed:
        held = shared_query(engine, ('held_weapons',), lambda: _held_weapons(engine)).get(actor.entity_id, ())
        owned = sorted([*owned, *(row for weapon in held for row in borrowed.get(weapon, ()))], key=lambda row: row[0])
    weapons = {}
    from . import carry
    carrying = carry.carrying_of(engine, actor.entity_id)
    by_weapon = {}
    for item in (carrying or {}).get("items") or []:
        if item.get("weapon_action"):
            by_weapon.setdefault(item["weapon_action"], item)
    for _number, action in owned:
        # Ownership is independent of possession and variant hooks: only this
        # actor's own catalog rows are read; all own-weapon checks stay live.
        source = action.source_definition_id
        item = by_weapon.get(source.split("#", 1)[0])
        if item is not None and carry.quantity_exhausted(engine, actor, item):
            continue
        parameters = action.parameters or {}
        typed = parameters.get("typed") or {}
        if source in disabled or gear_inactive and (item is not None or parameters.get("requires_held_weapon")):
            continue
        if not typed.get("weapon"):
            if include_native and (not words or any(word in action.display_name.lower() for word in words)):
                weapons.setdefault(str(parameters["delivered_by"]).split("#", 1)[0], action)
            continue
        state = parameters.get("requires_condition")
        if state and not condition_present(actor, state) or parameters.get("drawn") and (
                include_busy or not drawable(engine, actor, None, action)):
            continue  # an improvised weapon nobody grabbed; one drawn out of another's hand is never in this one's grip
        if words and not any(word in action.display_name.lower() for word in words):
            continue
        weapons[source] = action
    return weapons


def drawable(engine, actor, candidate, action):
    """"drawn" {"weapon", "within_ft", "needs"}: a weapon struck with out of its holder's hand (rules "made_weapon"). It is there
    once a round, while its owner has it in hand, near and in sight, and the one who draws meets ``needs`` and has the hands."""
    drawn = (getattr(action, "parameters", None) or {}).get("drawn")
    if not drawn:
        return None
    from .carry import free_hands
    from .condition_requirements import condition_present
    from .event_filters import _in_state
    from .stealth import sees

    owner = engine.state.actors[engine.action_catalog[drawn["weapon"]].owner_id]
    return bool(not actor.turn_flags.get("drawn:" + drawn["weapon"]) and owner.active and not condition_present(owner, "unconscious")
                and engine._effect_distance(actor, owner) <= drawn["within_ft"] and sees(engine, actor, owner)
                and all(_in_state(engine, actor, actor, state) for state in drawn["needs"])
                and len(free_hands(engine, actor)) >= int(action.parameters.get("requires_hands") or 1)
                and drawn["weapon"] in ready_weapons(engine, owner))


def ready_weapons(engine, actor, words=()):
    """Usable weapons in drawn grips; historical unmanaged catalogs keep their policy.

    This opt-in query is for newly sealed wielded-weapon contracts. Possession
    queries and legacy saved attachments remain unchanged. Actor equipment readiness
    is authoritative after Draw/Stow, service commit and cold reload.
    """
    from .carry import supports_grips, weapon_grips
    weapons = available_weapons(engine, actor, words)
    if not supports_grips(engine, actor):
        return weapons
    grips = weapon_grips(engine, actor)
    return {key: weapon for key, weapon in weapons.items() if key in grips}


def triggering_weapon(ctx):
    """The physical weapon of the attack a reaction answers."""
    source = (ctx.typed.get("triggering_attack_spec") or {}).get("source_definition_id")
    params = getattr(ctx.engine.action_catalog.get(source), "parameters", None) or {}
    return weapon_identity(ctx.engine, source, params.get("typed") or {}, params) if source else None


def weapon_identity(engine, source, typed, parameters=None, *, owner_id=None):
    """Follow explicit delivery, maneuvers, physical variants and opportunity ancestry once.

    A resolving packet may pass its typed metadata separately from parameters;
    its actual variant ancestry must remain available to the shared resolver.
    """
    parameters = parameters or {}
    initial = (getattr(engine, 'action_catalog', {}) or {}).get(source)
    owner_id = owner_id or getattr(initial, 'owner_id', None)
    seen = set()
    while source not in seen:
        seen.add(source)
        delivery = typed.get("weapon_source_id") or typed.get("delivered_by") or parameters.get("weapon_source_id") or parameters.get("delivered_by")
        if delivery:
            return str(delivery).split("#", 1)[0]
        maneuver = typed.get('maneuver_of') or parameters.get('maneuver_of')
        if maneuver:
            parent = (getattr(engine, 'action_catalog', {}) or {}).get(maneuver)
            parent_typed = ((parent.parameters or {}).get('typed') or {}) if parent else {}
            if not typed.get('source') or typed.get('source') == parent_typed.get('source'):
                return str(maneuver).split('#', 1)[0]
            # Legacy Mixed Barrage tracks the primary weapon in maneuver_of,
            # but its attack may use another item. Resolve an unambiguous base
            # item on the same actor; do not infer a weapon from a label.
            owner = (getattr(getattr(engine, 'state', None), 'actors', {}) or {}).get(owner_id)
            matches = [row.source_definition_id for row in available_weapons(engine, owner, include_busy=True).values()
                       if '.weapon.' in row.source_definition_id
                       and ((row.parameters or {}).get('typed') or {}).get('source') == typed.get('source')] if owner else []
            if len(matches) == 1:
                return matches[0]
        parent_id = weapon_variant_base({**parameters, "typed": typed}) or typed.get("opportunity_of") or parameters.get("opportunity_of")
        if not parent_id:
            break
        source = str(parent_id)
        action = (getattr(engine, "action_catalog", {}) or {}).get(source)
        parameters = action.parameters if action else {}
        typed = parameters.get("typed") or {}
    return str(source).split("#", 1)[0] if source else None


# ------------------------------------------------------------------------------------------------ typed-hit adapters
# These adapt a typed hit Context to the queries above. ``weapon_identity`` above already is the
# one identity query (engine, source, typed, parameters), so the old weapon_hits ctx wrapper
# is inlined at its call sites. ``delivered_weapon_item`` is the old weapon_hits ``weapon_item``
# ctx query; it cannot keep that name here because ``weapon_item(engine, weapon)`` above already is
# the shared catalogue-type query. An attached weapon counts only on a cultivation attack that
# delivers weapon damage; an unarmed attack never becomes a weapon hit just because its Context
# has a weapon.
def triggered_melee_weapon(engine, actor, *, unarmed=False, exclude=()):
    """Shared selection for independent triggered attacks and Moon-Falling Counter.

    Choose the strongest usable, readied melee attack. Explicit Unarmed Strikes
    prefer the actor's natural attack. Historical catalogs without managed grips
    retain their existing hand policy through weapon_allowed's inert result.
    """
    from .carry import weapon_allowed
    own = [action for action in available_weapons(engine, actor).values()
           if action.source_definition_id not in exclude and not action.parameters['typed'].get('range_ft')
           and weapon_allowed(engine, actor, action) is not False]
    if unarmed:
        natural = next((action for action in own if '.natural.' in action.source_definition_id), None)
        if natural is not None:
            return natural
    return max(own, key=lambda action: int(action.parameters.get('expected_damage') or 0), default=None)


def own_strike(engine, actor, strike):
    """The attack of the creature's own that a power is made with (an attack row's ``strike_with``): "weapon" its best
    melee attack, "unarmed" its Unarmed Strike, "ranged" its best attack with a ranged or thrown weapon ("thrown": only that), "other_form" its best
    melee attack of another Weapon Form than its latest attack this turn, "other_weapon" its best with another weapon than its latest hit, "off_hand" that weapon's off-hand attack, "armament" its floating Domain Armament's (with_own_strike), any other word its
    best melee weapon of that kind ("blade"; words of event_filters.weapon_words), or its Unarmed Strike without one."""
    if isinstance(strike, dict):
        return next((action for key in actor.action_ids if (action := engine.action_catalog[key]).parameters.get("typed", {}).get("source") == strike["source"]), None)
    if strike == "last_strike":
        from .event_filters import arms_used
        return engine.action_catalog.get(next(iter(arms_used(engine, actor, misses=True)), None))
    if strike in ("off_hand", "other_weapon"):
        from .carry import weapon_allowed
        from .event_filters import arms_used
        lead = arms_used(engine, actor)[:1]
        own = [other for key, action in available_weapons(engine, actor).items() if key not in lead and weapon_allowed(engine, actor, action) is not False
               for other in [action if strike == "other_weapon" else engine.action_catalog.get(f"{key}#offhand")] if other is not None]
        return max(own, key=lambda action: int(action.parameters.get("expected_damage") or 0), default=None)
    if strike == "other_form":
        from .carry import weapon_allowed
        from .event_filters import weapon_form
        own = [action for action in available_weapons(engine, actor).values() if weapon_allowed(engine, actor, action) is not False
               and not action.parameters["typed"].get("range_ft") and weapon_form(action.parameters["typed"]) not in ("none", actor.turn_flags.get("weapon_form"))]
        return max(own, key=lambda action: int(action.parameters.get("expected_damage") or 0), default=None)
    if strike not in ("weapon", "unarmed", "ranged", "thrown"):
        from .event_filters import suits
        own = [action for action in available_weapons(engine, actor).values()
               if not action.parameters["typed"].get("range_ft") and suits(action.parameters["typed"], {strike})]
        return max(own, key=lambda action: int(action.parameters.get("expected_damage") or 0), default=None) \
            or triggered_melee_weapon(engine, actor, unarmed=True)
    if strike not in ("ranged", "thrown"):
        return triggered_melee_weapon(engine, actor, unarmed=strike == "unarmed")
    from .carry import weapon_allowed
    from .event_filters import weapon_words
    own = [shot for key, action in available_weapons(engine, actor).items()
           for shot in (action, engine.action_catalog.get(f"{key}#thrown"))
           if shot is not None and shot.parameters["typed"].get("range_ft") and weapon_allowed(engine, actor, shot) is not False
           and (strike == "ranged" or "thrown" in weapon_words(shot.parameters["typed"]))]
    return max(own, key=lambda action: int(action.parameters.get("expected_damage") or 0), default=None)


def with_own_strike(ctx, strike, reach_ft=None, *, alternate=None):
    """The context of an attack inside a power, holding the weapon it is made with (``strike``: see own_strike).
    ``reach_ft``: the power carries the blow that far ("any": anywhere), whatever the weapon reaches."""
    from dataclasses import replace

    from .typed_executor import movement_distance_ft

    reach_ft = movement_distance_ft(ctx.engine, ctx.actor, reach_ft)
    if alternate:
        from .event_filters import arms_used, suits
        last = arms_used(ctx.engine, ctx.actor, misses=True)[:1]
        pick = next((a for key, a in ready_weapons(ctx.engine, ctx.actor).items()
                     if key not in last and suits(a.parameters["typed"], {alternate})), None)
    else:
        pick = own_strike(ctx.engine, ctx.actor, strike)
    if pick is None:
        return ctx
    own = pick.parameters["typed"]
    typed = {**ctx.typed, "weapon": own["weapon"], "weapon_source": own.get("source"), "weapon_source_id": pick.source_definition_id, "range_ft": own.get("range_ft"), "reaction_range_ft": own.get("range_ft"),
             "numbers": {**(ctx.typed.get("numbers") or {}), "attack_bonus": int(own["numbers"].get("attack_bonus") or 0)}}
    return replace(ctx, typed=typed, action=ctx.action.model_copy(update={
        "reach_ft": reach_ft or pick.reach_ft or 5, "range_ft": None if reach_ft else pick.range_ft,
        **({} if reach_ft or own.get("range_ft") else {"parameters": {**ctx.action.parameters, "range_from_action": pick.source_definition_id}})}))


def damage_left(engine, actor, action):
    """The average damage of the attacks left after a Grapple or Shove, made with what the fighter can use now (typed_executor does the same)."""
    from .carry import weapon_allowed
    expected = int(action.parameters.get("expected_damage") or 0)
    left = next((row for row in action.parameters["typed"]["effects"] if row["type"] == "attack"), None)
    if left is None or weapon_allowed(engine, actor, action, effect=left) is not False:
        return expected
    strike = own_strike(engine, actor, "weapon").parameters
    return int(strike["expected_damage"]) * left["count"] // int(strike["typed"]["effects"][0].get("count") or 1)


def is_weapon_hit(ctx, attack):
    return delivery_kind(ctx.typed, attack, ctx.action.parameters) == 'weapon'


def delivered_weapon_item(ctx):
    """Shared catalog metadata for weapon-family queries and Gravity proficiency.

    Resolve delivered attacks and opportunity attacks to their actual weapon;
    non-weapons and unknown catalog entries return an empty dictionary.
    """
    from factory_authoring.starting_kits import item_definition
    action = ctx.engine.action_catalog.get(weapon_identity(
        getattr(ctx, 'engine', None), ctx.action.source_definition_id, ctx.typed,
        getattr(ctx.action, 'parameters', None), owner_id=getattr(ctx.action, 'owner_id', None)))
    typed = ((action.parameters or {}).get('typed') or {}) if action is not None else {}
    if not typed.get('weapon'):
        return {}
    return item_definition(str(typed.get('source') or ''))


def weapon_has_family(ctx, family):
    """Match an authoritative weapon-family word across deliveries and OAs."""
    import re
    item = delivered_weapon_item(ctx)
    return str(family).lower() in re.findall(r'[a-z]+', str(item.get('weapon_family') or '').lower())
