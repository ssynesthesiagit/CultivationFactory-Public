"""Pure observer-only information transport used by perception and decision contexts.

Providers project only facts their observer is entitled to learn. Results never
enter team observations, targeting, public events or the underlying actor roster.
"""


def _direction(here, there):
    dx, dy, dz = [(value > 0) - (value < 0) for value in (there.x - here.x, there.y - here.y, there.z - here.z)]
    horizontal = ({-1: "north", 0: "", 1: "south"}[dy] + {-1: "west", 0: "", 1: "east"}[dx]) or "this space"
    return (dx, dy, dz), horizontal + (" above" if dz > 0 else " below" if dz < 0 else "")


def reveal(ctx, row):
    from .action_geometry import point
    target = ctx.target
    if target is None:
        return
    (dx, dy, dz), direction = _direction(target.position, point(ctx.engine, ctx.actor))
    ctx.engine._remove_condition(target, "condition:typed.attack_direction", ctx.source)
    ctx.engine._apply_condition(target, "condition:typed.attack_direction", ctx.source,
        ctx.actor.entity_id, expires_on="UNTIL_REMOVED",
        data={"dx": dx, "dy": dy, "dz": dz,
              "label": f"Last attack came from {direction}",
              "reading": "You know the direction of that attack, not the attacker's hidden location."})


def _effect_text(engine, held):
    """One effect on a creature: its name, its source's Cultivation Level, and whether the creature's next turn ends it."""
    from .condition_names import condition_label
    from .unmaking import cultivation_level

    source = engine.state.actors.get(held.source_actor_id or "")
    soon = str(held.expires_on or "").endswith("TARGET_NEXT_TURN")
    return condition_label(held.condition_id) + (f" (CL {cultivation_level(engine, source)}{', ends on its next turn' if soon else ''})" if source else "")


def read_creature(ctx, row):
    """What an ability that inspects a creature tells its user, as one line in the fight log. ``facts`` names the only ones it
    tells: "condition_immunities", "compared_ac", "compared_attack" (higher or lower than the reader's), "ac", "cl", "wounds", "half" (whether it
    is below half its Hit Points), "creature_type", "conditions", "cultivation_points" (above half, at or below it, or none), "body_saves" or "body" (which of them is best and which worst),
    "guard" (which of STR, DEX and WIS resists best), "pools" (each Path pool: full, above half, below half or empty), "direction", "concealed", "hurt_us" (whether it has
    damaged the reader's side in this fight), "warded" (whether an area of its own side covers it).
    ``about``: "links": how it is joined to its own side; "cultivation": its Cultivation Points and what runs in it; "direction": only where
    it is from the user; "karma": what it has done to others in this fight, and to whom most."""
    from .deeds import karma
    from .roll_modifiers import cp_pool
    from .unmaking import cultivation_level

    engine, own = ctx.engine, cultivation_level(ctx.engine, ctx.actor)
    if row.get("facts"):
        for creature in ctx.targets:
            _tell(ctx, creature, [_FACTS[fact](engine, ctx.actor, creature) for fact in row["facts"]])
        return
    if row.get("what") == "attack":  # the attack being answered
        spec, creature = ctx.typed["triggering_attack_spec"], ctx.target
        action = engine.action_catalog.get(spec["source_definition_id"])
        kinds = " and ".join(str(kind).title() for kind in spec.get("damage_types") or [spec["damage_type"]])
        engine._append_event("PASSIVE_TRIGGERED", ctx.source, actor_id=ctx.actor.entity_id, target_ids=(creature.entity_id,),
                             payload={"log": f"{action.display_name if action else 'The attack'}: {kinds} damage, Source CL {cultivation_level(engine, creature)}."})
        return
    for creature in ctx.targets:
        points = cp_pool(creature)
        cl = cultivation_level(engine, creature)
        named = lambda values: ", ".join(sorted({str(value).title() for value in values or ()})) or "none"
        held = lambda kind: [m.value for m in creature.modifiers.values() if m.target_field.startswith(kind)]
        saves = ", ".join(f"{ability} {bonus:+d}" for ability, bonus in creature.saving_throws.items())
        facts = [f"{creature.current_hp} of {creature.maximum_hp} HP", f"Armor Class {creature.armor_class}",
                 _creature_type(engine, ctx.actor, creature),
                 f"Cultivation Level {'equal to' if cl == own else 'higher than' if cl > own else 'lower than'} yours",
                 f"Resistances {named([*creature.damage_resistances, *held('damage_resistance')])}", f"Immunities {named(held('damage_immunity'))}",
                 f"Vulnerabilities {named(held('damage_vulnerability'))}",
                 f"saves {saves}",
                 *([f"{creature.resources.get(points, 0)} of {creature.resource_maximums.get(points, 0)} Cultivation Points"] if points else []),
                 "concentrating" if creature.concentration else "not concentrating",
                 "can take a Reaction" if creature.reaction_available else "cannot take a Reaction",
                 _conditions(engine, ctx.actor, creature)]
        if row.get("about") == "cultivation":
            facts = _cultivation(engine, creature)
        if row.get("about") == "direction":
            facts = [_FACTS["direction"](engine, ctx.actor, creature)]
        if row.get("about") == "karma":
            facts = karma(engine, ctx.actor, creature)
        if row.get("about") == "links":
            facts = _links(engine, ctx.actor, creature, facts[3], int(row["range_ft"]))
        _tell(ctx, creature, facts)


def _tell(ctx, creature, facts):
    ctx.engine._append_event("PASSIVE_TRIGGERED", ctx.source, actor_id=ctx.actor.entity_id, target_ids=(creature.entity_id,),
                             payload={"log": f"{creature.display_name}: " + "; ".join(facts) + "."})


_CONDITIONS = ("blinded", "charmed", "deafened", "exhaustion", "frightened", "grappled", "incapacitated", "paralyzed", "petrified",
               "poisoned", "prone", "restrained", "stunned", "unconscious")


def _compared(name, theirs, own):
    return f"{name} {'equal to' if theirs == own else 'higher than' if theirs > own else 'lower than'} yours"


def _condition_immunities(engine, reader, creature):
    from .typed_executor import condition_immune

    return "Condition Immunities " + (", ".join(name.title() for name in _CONDITIONS if condition_immune(engine, creature, name)) or "none")


def _compared_attack(engine, reader, creature):
    from .source_expressions import numbers_of

    return _compared("attack bonus", *(int(numbers_of(engine, who).get("attack_bonus") or 0) for who in (creature, reader)))


def _wounds(engine, reader, creature):
    share = creature.current_hp / creature.maximum_hp
    return "more than half its HP" if share > .5 else "half its HP or less" if share > .25 else "close to death"


def _body(engine, reader, creature):
    saves = sorted(("STR", "DEX", "CON"), key=lambda ability: creature.saving_throws.get(ability, 0))
    return f"its best body save is {saves[-1]}, its worst {saves[0]}"


def _creature_type(engine, reader, creature):
    return "creature type " + (", ".join(sorted(str(kind).title() for kind in creature.creature_types)) or "none")


def _conditions(engine, reader, creature):
    return "under " + (", ".join(sorted({_effect_text(engine, held) for held in creature.conditions.values()})) or "no effect")


def _level(engine, creature):
    from .unmaking import cultivation_level

    return cultivation_level(engine, creature)


def _points(engine, reader, creature):
    from .roll_modifiers import cp_pool

    pool = cp_pool(creature)
    now = creature.resources.get(pool, 0) if pool else 0
    share = "at 0" if not now else "above half" if now * 2 > creature.resource_maximums.get(pool, 0) else "at or below half"
    return f"Cultivation Points {share}"


def _pools(engine, reader, creature):
    from .typed_executor import CP_POOLS

    held = {pool: (creature.resources.get(pool, 0), creature.resource_maximums[pool]) for pool in CP_POOLS if creature.resource_maximums.get(pool)}
    return ", ".join(f"{pool.rsplit('.', 1)[-1].title()} " + ("empty" if not now else "full" if now >= most else "above half" if now * 2 > most else "at or below half")
                     for pool, (now, most) in held.items()) or "no Path resource"


def _guard(engine, reader, creature):
    return "resists best with " + max(("STR", "DEX", "WIS"), key=lambda ability: creature.saving_throws.get(ability, 0))


def _concealed(engine, reader, creature):
    from .stealth import INVISIBLE, hidden

    veiled = hidden(creature) or any(held.condition_id == INVISIBLE for held in creature.conditions.values())
    return "hidden or invisible" if veiled else "under no concealment"


def _hurt_us(engine, reader, creature):
    team = {actor.entity_id for actor in engine.state.actors.values() if actor.team_id == reader.team_id}
    harmed = any(event.event_type == "DAMAGE_COMMITTED" and event.actor_id == creature.entity_id and team & set(event.target_ids) for event in engine.events)
    return "has damaged your side in this fight" if harmed else "has not damaged your side in this fight"


def _warded(engine, reader, creature):
    here = (creature.position.x, creature.position.y)
    names = sorted({zone.trigger_profile.get("name") or "an area" for zone in engine.state.zones.values()
                    if zone.active and (owner := engine.state.actors.get(zone.owner_id)) and owner.team_id == creature.team_id
                    and any((cell.x, cell.y) == here for cell in zone.affected_cells)})
    return "stands in " + ", ".join(names) + " of its own side" if names else "stands in no area of its own side"


_FACTS = {"cultivation_points": _points, "pools": _pools, "guard": _guard, "concealed": _concealed, "hurt_us": _hurt_us, "warded": _warded,
          "direction": lambda engine, reader, creature: "to the " + _direction(reader.position, creature.position)[1] + " of you", "condition_immunities": _condition_immunities, "compared_attack": _compared_attack, "wounds": _wounds,
          "ac": lambda engine, reader, creature: f"Armor Class {creature.armor_class}", "body": _body,
          "cl": lambda engine, reader, creature: f"Cultivation Level {_level(engine, creature)}",
          "half": lambda engine, reader, creature: f"{'below' if creature.current_hp * 2 < creature.maximum_hp else 'at or above'} half its Hit Points",
          "body_saves": lambda engine, reader, creature: ", ".join(f"{ability} {creature.saving_throws.get(ability, 0):+d}" for ability in ("STR", "DEX", "CON")),
          "creature_type": _creature_type, "conditions": _conditions,
          "compared_ac": lambda engine, reader, creature: _compared("Armor Class", creature.armor_class, reader.armor_class)}


def _cultivation(engine, creature):
    from .chosen_system import _used, label
    from .condition_names import condition_label
    from .resource_labels import resource_name

    points = [f"{amount} of {creature.resource_maximums.get(pool, amount)} {resource_name(pool)}"
              for pool, amount in creature.resources.items() if pool.startswith("resource:core.")]
    running = sorted({str((held.data or {}).get("label") or condition_label(held.condition_id)) for held in creature.conditions.values()
                      if held.source_actor_id == creature.entity_id})
    return [*(points or ["no Cultivation Points"]), "cultivates " + (", ".join(label(system) for system in _used(engine, creature)) or "nothing you can name"),
            "running: " + (", ".join(running) or "nothing")]


def _links(engine, reader, creature, level, range_ft):
    from .condition_names import condition_label
    from .event_filters import linked
    from .zones import _inside, follows_now, typed_zones

    def label(zone):
        return str(getattr(engine.action_catalog.get(zone.source_definition_id), "display_name", "") or "an area")

    side = [a for a in engine.state.actors.values() if a.active and a is not creature and a.team_id == creature.team_id]
    ids = {a.entity_id for a in side}
    joined = [a for a in side if linked(engine, a) and engine.grid.distance_ft(reader.position, a.position) <= range_ft]
    shares = lambda names: ", ".join(sorted(names)) or "nothing"
    gets = {condition_label(c.condition_id) for c in creature.conditions.values() if c.source_actor_id in ids}
    gives = {condition_label(c.condition_id) for a in side for c in a.conditions.values() if c.source_actor_id == creature.entity_id}
    for zone in typed_zones(engine):
        if zone.owner_id in ids and _inside(engine, creature, zone):
            gets.add(label(zone))
        if zone.owner_id == creature.entity_id and (follows_now(engine, zone) or any(_inside(engine, a, zone) for a in side)):
            gives.add(label(zone))
    return ["linked to its side" if gets or gives else "not linked to its side", f"{len(joined)} other linked creatures within {range_ft} feet",
            f"receives {shares(gets)}", f"grants {shares(gives)}", level]


def record_private(engine, observer, source, feature, kind, key, public, *, identity=None):
    """Journal an owner-only learned record, optionally with private identity.

    Used by Appraise findings/profiles; other information providers can retain
    learned observations through the same native commit/replay transport. This
    is a producer API, never an intent input or a grant of revelation authority.
    The owning provider supplies an allowlisted public projection. Internal
    identity stays in the authoritative journal and is never returned by the
    observer projection or recent-events context. None retires an exact key.
    """
    from .canonical import canonical_sha256
    if observer.entity_id not in engine.state.actors or not all(
            isinstance(v, str) and v for v in (feature, kind, key)):
        raise ValueError('A private observation requires its owner and stable source identity')
    record = {'owner': observer.entity_id, 'feature': feature, 'kind': kind,
              'key': key, 'public': public, 'identity': identity or {}}
    canonical_sha256(record)
    engine._append_event('PASSIVE_TRIGGERED', source, actor_id=observer.entity_id,
                         payload={'history_hidden': 1, 'private_information': record})


def private_records(engine, observer, feature, kind):
    """Latest live value per owner/source/key; pure, cold-reload-safe query."""
    records = {}
    for event in engine.events:
        row = event.payload.get('private_information') or {}
        if (row.get('owner'), row.get('feature'), row.get('kind')) != (observer.entity_id, feature, kind):
            continue
        if row.get('public') is None:
            records.pop(row['key'], None)
        else:
            records[row['key']] = row
    return records


def for_observer(engine, observer):
    from .object_interaction import findings
    rows = findings(engine, observer)
    if rows is None:
        return []
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise ValueError('observer_information must return a list of fact dictionaries')
    return list(rows)


def creature_name(engine, observer, creature_id, fallback='The selected creature'):
    """Viewer-safe reference shared by information findings and Duel status cards.

    Pinpointing supplies a location, not a visible identity. Missing actors and
    unobserved identities use plain fallback prose, never raw persistent IDs.
    """
    from .senses import ordinary_sight_perceives
    actor = engine.state.actors.get(creature_id)
    if actor is not None and observer is not None and ordinary_sight_perceives(engine, observer, actor):
        return actor.display_name
    return fallback


def describe(engine, observer, facts):
    """Plain own-observer findings for the table and model-seat consumers.

    Resolve references only through this observer's sight. Never expose source
    keys, unknown fact fields or a hidden creature's identity/position. The
    categorical vocabulary is shared; ability predicates remain in providers.
    Unknown kinds have no presentation until they define a safe description.
    """
    from .senses import perceives_object

    def reference(value, fallback):
        actor = engine.state.actors.get(value)
        if actor is not None:
            return creature_name(engine, observer, value, fallback)
        obj = engine.state.objects.get(value)
        if obj is not None:
            from .object_rules import label
            return label(obj) if perceives_object(engine, observer, obj) else fallback
        # Providers may author public labels for unanchored visible sources.
        if str(value).startswith(('actor:', 'object:')):
            return fallback
        return str(value or fallback)

    lines = []
    for fact in facts:
        kind = fact.get('kind')
        details = fact.get('details') or {}
        # A published reading stores its payload under details; a provider fact
        # may carry the same field at the top level. Both are one contract.
        direction = fact.get('direction') or details.get('direction')
        compass, _, vertical = str(direction).partition(' and ')
        where = ('here' if direction == 'here' else 'to the ' + compass
                 if compass in {'north', 'south', 'east', 'west', 'northeast',
                                'northwest', 'southeast', 'southwest'}
                 and vertical in {'', 'above', 'below'} else 'nearby')
        if direction in {'above', 'below'}:
            where = direction + ' you'
        elif where.startswith('to the ') and vertical:
            where += ', ' + vertical + ' you'
        line = None
        if isinstance(fact.get('text'), str):
            # Existing observer_information providers own permission and plain
            # wording. Their explicit text is never inferred from source IDs,
            # private identity or an arbitrary action/choice payload.
            lines.append(f"{fact.get('ability') or 'Observation'}: {fact['text']}")
            continue
        if kind == 'direction':
            line = f'A creature at half its maximum HP or less is {where}.'
        elif kind == 'mark_direction':
            line = f'Direction to a creature bearing your mark: {direction}.' if direction else None
        elif kind == 'resonance':
            line = 'You detect visible or audible supernatural resonance.'
        elif kind == 'concealment_exists':
            line = 'Concealment exists; its location and nature remain unknown.'
        elif kind == 'field_event':
            events = {'enters': 'entry', 'teleports_in': 'teleportation into the field',
                      'becomes_invisible': 'a creature becoming Invisible',
                      'begins_possession': 'a possession beginning',
                      'audible_technique': 'an audible technique being activated'}
            event = events.get(details.get('event_type'))
            if event and isinstance(details.get('direction'), str):
                allegiance = details.get('allegiance')
                relation = allegiance if allegiance in {'friendly', 'hostile'} else 'unidentified'
                line = f'Field watch: {event}, {details["direction"]} of the Anchor; {relation} source.'
        elif kind == 'injury':
            name = reference(fact.get('creature_id'), 'The visible creature')
            line = f'{name} is injured.' if fact.get('injured') else f'{name} is uninjured.'
        elif kind == 'recent_spill':
            line = f'Blood was spilled {where} within the last hour.'
        elif kind == 'corpse_cause':
            name = reference(fact.get('source'), 'The corpse')
            line = (f'{name} likely died from blood loss.' if fact.get('likely_blood_loss')
                    else f'{name} likely did not die from blood loss.')
        elif kind == 'sample_match':
            name = reference(fact.get('sample'), 'This blood sample')
            studied = reference(fact.get('studied_sample'), 'the previously studied sample')
            relation = 'the same creature as' if fact.get('same_creature') else 'a different creature from'
            line = f'{name} comes from {relation} {studied}, which you already studied.'
        elif kind == 'breach_direction':
            line = f'A breached party is {where}.'
        elif kind == 'declaration':
            line = fact.get('text') or ''


        elif kind == 'mantis_diagnosis':
            profile = fact.get('profile') or {}
            target = reference(fact.get('target_id'), 'The diagnosed creature')
            def listed(key):
                value = profile.get(key, [])
                if value == 'concealed': return 'concealed'
                return ', '.join(str(item).replace('_', ' ').title() for item in value or []) or 'none'
            lowest = listed('lowest_physical_saves')
            conditions = listed('physical_conditions')
            resistances = listed('resistances')
            immunities = listed('immunities')
            concentration = profile.get('concentration')
            concentration_text = 'concealed' if concentration == 'concealed' else ('yes' if concentration else 'no')
            line = (f'{target}: {profile.get("current_hp", "unknown")}/{profile.get("maximum_hp", "unknown")} Hit Points; '
                    f'Armor Class {profile.get("armor_class", "unknown")}; Resistances {resistances}; '
                    f'Immunities {immunities}; Concentrating: {concentration_text}; '
                    f'physical conditions: {conditions}; lowest physical saving throw: {lowest or "tied or unknown"}.')
        if line:
            lines.append(f"{fact.get('ability') or ('Eye of the Mantis' if kind == 'mantis_diagnosis' else 'Observation')}: {line}")
    return lines
