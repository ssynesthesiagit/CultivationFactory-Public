"""Pure packet classification and identity for cover and weapon-hit riders.

attack_provenance adapts native/spec packets; ext.weapon_hits adapts typed hit
Contexts. Hand occupancy shares the physical-weapon ancestry queries. None of
these callers owns another copy of the delivery or identity rules.
"""


def weapon_variant_base(parameters):
    """Physical parent of an attack variant, including saved reach catalogs.

    Reach generation, weapon-hit provenance and hand occupancy share this
    public metadata contract. An unmarked action remains its own weapon.
    """
    parameters = parameters or {}
    parent = parameters.get('variant_of') or (parameters.get('typed') or {}).get('variant_of') or (parameters.get('reach_bonus') or {}).get('base')
    if parent:
        return parent
    from . import ext
    return next((value for value in ext.query('weapon_variant_parent', parameters)
                 if isinstance(value, str) and value), None)


def physical_weapon_id(source, parameters=None):
    """One physical id for off-hand/reach modes; used by hand occupancy and weapon-hit helpers.

    Share the existing variant-parent contract so newer and saved reach modes
    agree without duplicating ancestry rules in an ability plug-in.
    """
    return str(weapon_variant_base(parameters) or source).split('#', 1)[0]


def weapon_item(engine, weapon):
    """The physical item behind a weapon name: the implement a catalogue weapon action is, or the name itself.

    A typed weapon action is keyed by its action (``action:typed.<hash>.weapon.dao``) while a legacy native stat
    block names the item its attacks deliver (``tianxia.mortal.weapon.dao``), so one dao has two names. Any
    comparison of weapon identity (whose Vessel is this?) goes through here, the same way delivery does.
    """
    name = str(weapon or '').split('#', 1)[0]
    action = (getattr(engine, 'action_catalog', {}) or {}).get(name)
    typed = ((action.parameters or {}).get('typed') or {}) if action is not None else {}
    item = str((typed.get('weapon') or {}).get('implement_id') or '')
    return item.split('#', 1)[0] or name


def is_typed_weapon(engine, weapon):
    """Whether a weapon name is a compiled typed weapon action: one physical instance, not merely a catalogue item.

    Two copies of one catalogue weapon (an ordinary dagger and a treasure dagger) are two actions with two keys, so
    per-instance identity (a Mandate's Vessel, one chosen weapon) compares these keys. `weapon_item` is the shared
    catalogue type and is the wrong answer to that question.
    """
    name = str(weapon or '').split('#', 1)[0]
    action = (getattr(engine, 'action_catalog', {}) or {}).get(name)
    return action is not None and bool(((action.parameters or {}).get('typed') or {}).get('weapon'))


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
    from .read_queries import shared_query
    words = tuple(words)
    return shared_query(engine, ('available_weapons', id(actor), words, include_busy, include_native),
                        lambda: _available_weapons(engine, actor, words, include_busy=include_busy,
                                                   include_native=include_native), refs=(actor,))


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
    from .catalog_queries import owned_actions
    from .ext.item_lifecycle import is_destroyed, retirement_record
    disabled = {c.data.get("disables_action") for c in actor.conditions.values()
                if retirement_record(c) or not include_busy or c.data.get("dropped_at") or c.data.get("held_by")
                or c.condition_id == "condition:typed.disarmed"}
    owned = owned_actions(engine, actor.entity_id)
    # Borrowed equipment is the only reader of other creatures' possession conditions: only an actor
    # with a requires_held_weapon action asks which items it holds.
    held = {c.data.get("disables_action") for owner in engine.state.actors.values()
            for c in owner.conditions.values() if c.data.get("held_by") == actor.entity_id
            and not is_destroyed(owner, key=str(c.data.get("item_key") or ""),
                                 weapon=str(c.data.get("disables_action") or ""))
            } if any((action.parameters or {}).get("requires_held_weapon") for action in owned) else set()
    weapons = {}
    from . import carry
    carrying = carry.carrying_of(engine, actor.entity_id)
    by_weapon = {}
    for item in (carrying or {}).get("items") or []:
        if item.get("weapon_action"):
            by_weapon.setdefault(item["weapon_action"], item)
    for action in owned:
        # Ownership is independent of possession and variant hooks: only this
        # actor's own catalog rows are read; all own-weapon checks stay live.
        source = action.source_definition_id
        item = by_weapon.get(source.split("#", 1)[0])
        if item is not None and carry.quantity_exhausted(engine, actor, item):
            continue
        parameters = action.parameters or {}
        typed = parameters.get("typed") or {}
        if "#" in source or source in disabled or weapon_variant_base(parameters):
            continue
        if not typed.get("weapon"):
            declared = str(parameters.get("delivered_by") or "").split("#", 1)[0]
            if (include_native and declared
                    and not any(parameters.get(key) for key in ("weapon_source_id", "maneuver_of", "opportunity_of"))
                    and (not words or any(word in action.display_name.lower() for word in words))):
                weapons.setdefault(declared, action)
            continue
        if any(typed.get(key) for key in ("delivered_by", "weapon_source_id", "maneuver_of", "opportunity_of")):
            continue
        required = parameters.get("requires_held_weapon")
        if required and required not in held:
            continue
        if words and not any(word in action.display_name.lower() for word in words):
            continue
        weapons[source] = action
    return weapons


def ready_weapons(engine, actor, words=()):
    """Usable weapons in drawn grips; historical unmanaged catalogs keep their policy.

    This opt-in query is for newly sealed wielded-weapon contracts. Possession
    queries and legacy saved attachments remain unchanged. Actor equipment readiness
    is authoritative after Draw/Stow, service commit and cold reload.
    """
    from .ext.hand_occupancy import supports_grips, weapon_grips
    weapons = available_weapons(engine, actor, words)
    if not supports_grips(engine, actor):
        return weapons
    grips = weapon_grips(engine, actor)
    return {key: weapon for key, weapon in weapons.items() if key in grips}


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
