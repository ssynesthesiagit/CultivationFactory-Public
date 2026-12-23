"""Pure observer-only information transport used by perception and decision contexts.

Providers project only facts their observer is entitled to learn. Results never
enter team observations, targeting, public events or the underlying actor roster.
"""


def reveal(ctx, row):
    from .action_geometry import point
    target = ctx.target
    if target is None:
        return
    origin = point(ctx.engine, ctx.actor)
    delta = [origin.x - target.position.x, origin.y - target.position.y, origin.z - target.position.z]
    dx, dy, dz = [(value > 0) - (value < 0) for value in delta]
    horizontal = ({-1: "north", 0: "", 1: "south"}[dy]
                  + {-1: "west", 0: "", 1: "east"}[dx]) or "this space"
    direction = horizontal + (" above" if dz > 0 else " below" if dz < 0 else "")
    ctx.engine._remove_condition(target, "condition:typed.attack_direction", ctx.source)
    ctx.engine._apply_condition(target, "condition:typed.attack_direction", ctx.source,
        ctx.actor.entity_id, expires_on="UNTIL_REMOVED",
        data={"dx": dx, "dy": dy, "dz": dz,
              "label": f"Last attack came from {direction}",
              "reading": "You know the direction of that attack, not the attacker's hidden location."})


def read_creature(ctx, row):
    """What an ability that inspects a creature tells its user, as one line in the fight log."""
    from .condition_names import condition_label
    from .unmaking import cultivation_level

    engine, own = ctx.engine, cultivation_level(ctx.engine, ctx.actor)
    for creature in ctx.targets:
        cl = cultivation_level(engine, creature)
        named = lambda values: ", ".join(sorted({str(value).title() for value in values or ()})) or "none"
        held = lambda kind: [m.value for m in creature.modifiers.values() if m.target_field.startswith(kind)]
        saves = ", ".join(f"{ability} {bonus:+d}" for ability, bonus in creature.saving_throws.items())
        facts = [f"{creature.current_hp} of {creature.maximum_hp} HP", f"Armor Class {creature.armor_class}",
                 f"creature type {named(creature.creature_types)}",
                 f"Cultivation Level {'equal to' if cl == own else 'higher than' if cl > own else 'lower than'} yours",
                 f"Resistances {named([*creature.damage_resistances, *held('damage_resistance')])}", f"Immunities {named(held('damage_immunity'))}",
                 f"Vulnerabilities {named(held('damage_vulnerability'))}",
                 f"saves {saves}",
                 "under " + (", ".join(sorted({condition_label(c.condition_id) for c in creature.conditions.values()})) or "no effect")]
        engine._append_event("PASSIVE_TRIGGERED", ctx.source, actor_id=ctx.actor.entity_id, target_ids=(creature.entity_id,),
                             payload={"log": f"{creature.display_name}: " + "; ".join(facts) + "."})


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
