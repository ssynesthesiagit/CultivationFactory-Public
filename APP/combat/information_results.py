"""Pure observer-only information transport used by perception and decision contexts.

Providers project only facts their observer is entitled to learn. Results never
enter team observations, targeting, public events or the underlying actor roster.
"""

from path_keys import PATHS, POOLS, POOL_NAMES
from .borrowed_traits import held


def _direction(here, there):
    dx, dy, dz = [(value > 0) - (value < 0) for value in (there.x - here.x, there.y - here.y, there.z - here.z)]
    horizontal = ({-1: "north", 0: "", 1: "south"}[dy] + {-1: "west", 0: "", 1: "east"}[dx]) or "this space"
    return (dx, dy, dz), horizontal + (" above" if dz > 0 else " below" if dz < 0 else "")


def _effect_text(engine, held, reader=None):
    """One effect on a creature: its name, its source's Cultivation Level, and whether the creature's next turn ends it."""
    from .condition_names import condition_label
    from .unmaking import cultivation_level

    source = engine.state.actors.get(held.source_actor_id or "")
    name = held.data.get("name") or held.data.get("label") or condition_label(held.condition_id)
    if reader and source:
        return name + " (" + _compared("Source CL", cultivation_level(engine, source), cultivation_level(engine, reader)) + ")"
    soon = str(held.expires_on or "").endswith("TARGET_NEXT_TURN")
    return name + (f" (CL {cultivation_level(engine, source)}{', ends on its next turn' if soon else ''})" if source else "")


def read_creature(ctx, row):
    """What an ability that inspects a creature tells its user, as one line in the fight log. ``facts`` names the only ones it
    tells: "condition_immunities", "compared_ac", "compared_attack" (higher or lower than the reader's), "ac", "cl", "wounds", "half" (whether it
    is below half its Hit Points), "creature_type", "conditions", "cultivation_points" (above half, at or below it, or none), "body_saves" or "body" (which of them is best and which worst),
    "guard" (which of STR, DEX and WIS resists best), "pools" (each Path pool: full, above half, below half or empty), "direction", "concealed", "hurt_us" (whether it has
    damaged the reader's side in this fight), "warded" (whether an area of its own side covers it).
    "hp", "current_hp", "current_cp", "compared_cl", "effects" (relative Source CL), "path", "systems", "defenses", "weaknesses", "saves" (best and worst), "attack", "speeds", "body_state" and "poison".
    ``about``: "links": how it is joined to its own side; "cultivation": its Cultivation Points and what runs in it; "direction": only where
    it is from the user; "karma": what it has done to others in this fight, and to whom most."""
    from .deeds import karma
    from .roll_modifiers import cp_pool
    from .unmaking import cultivation_level

    engine, own = ctx.engine, cultivation_level(ctx.engine, ctx.actor)
    if row.get("inspect"):
        return _inspect(ctx, row)
    if "facts" in row:
        if not row["facts"]:
            return
        for creature in ctx.targets:
            _tell(ctx, creature, [_FACTS[fact](engine, ctx.actor, creature) for fact in row["facts"]])
            if row.get("approach") and not ctx.actor.turn_flags.get("typed_once_turn:approach"):
                from .granted_movement import step
                start = ctx.actor.position
                step(ctx, {"now": True, "toward_id": creature.entity_id, "closer": True, "no_oa": True, "distance_ft": 5})
                if start != ctx.actor.position:
                    ctx.actor.turn_flags["typed_once_turn:approach"] = True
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
                             payload={"audience_actor_ids": [ctx.actor.entity_id], "log": f"{creature.display_name}: " + "; ".join(facts) + "."})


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


def _conditions(engine, reader, creature, relative=False):
    return "under " + (", ".join(sorted({_effect_text(engine, held, reader if relative else None) for held in creature.conditions.values()})) or "no effect")


def _level(engine, creature):
    from .unmaking import cultivation_level

    return cultivation_level(engine, creature)


def _points(engine, reader, creature, exact=False):
    from .roll_modifiers import cp_pool

    pool = cp_pool(creature)
    now = creature.resources.get(pool, 0) if pool else 0
    if exact:
        return f"{now} Cultivation Points"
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


def _bled(engine, reader, creature):
    from .event_filters import _bled as hurt

    return ("damaged" if hurt(engine, reader, creature) else "not damaged") + " since your last turn began"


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


def _defenses(engine, reader, creature, weaknesses=False):
    from .factory_compiler import _DAMAGE_TYPES
    from .typed_reactions import _defenses as defenses

    live = {kind: defenses(engine, creature, kind, None, None, native=True) for kind in sorted(_DAMAGE_TYPES)}
    return "; ".join(label + " " + (", ".join(kind.title() for kind, row in live.items() if row[key]) or "none")
                     for key, label in (("resist", "Resistances"), ("immune", "Immunities"), ("vulnerable", "Vulnerabilities"))
                     if not weaknesses or key == "vulnerable")


def _attack(engine, reader, creature):
    actions = [engine.action_catalog[key] for key in creature.action_ids if key in engine.action_catalog]
    attacks = [a for a in actions if (a.attack_bonus is not None or (a.parameters.get("typed") or {}).get("weapon"))
               and not a.parameters.get("requires_condition") and not a.parameters.get("requires_held_weapon")]
    return "primary attack: " + (max(attacks, key=lambda a: a.parameters.get("expected_damage") or 0).display_name if attacks else "none")


def _body_state(engine, reader, creature):
    from .event_filters import _in_state
    from .typed_reactions import _ordered_generic_rows

    projected = any(c.data.get("returns_to") for c in creature.conditions.values())
    body = "projected" if projected else next((label for state, label in (("possessed", "possessed"), ("transformation", "transformed"))
                                             if _in_state(engine, reader, creature, state)), "ordinary")
    protected = _ordered_generic_rows(engine, creature.entity_id, "drop_to_zero")
    return "; ".join((body + " body", "regenerating" if held(engine, creature, "regeneration") else "no regeneration",
                      "protected at 0 HP" if protected else "no protection at 0 HP"))


def _poison(engine, reader, creature):
    from .typed_reactions import _typed

    toxins = [c for c in creature.conditions.values() if c.condition_id == "condition:typed.poisoned"]
    kinds = {"cultivation-grade" if _typed(engine, c.source_definition_id).get("aspect") else "ordinary" for c in toxins}
    return "poison: " + (", ".join(sorted(kinds)) or "none")


def _systems(engine, reader, creature):
    from .chosen_system import _used, label

    return "cultivates " + (", ".join(label(system) for system in _used(engine, creature)) or "nothing you can name")


def _recovery(engine, reader, creature):
    from .life_state import _record
    from .giving import hit_dice_left
    from .typed_executor import level
    return f"{hit_dice_left(engine, creature)} Hit Dice, Exhaustion {level(creature)}, {_record(creature)['bad']} failed death saves"


def _ailments(engine, reader, creature):
    return ", ".join(name for name in ("poisoned", "diseased", "possessed")
                     if any(c.condition_id.endswith("." + name) for c in creature.conditions.values())) or "No poison, disease or possession"


from .living_sources import audible

_FACTS = {"ailments": _ailments, "awake": audible, "recovery": _recovery, "defenses": _defenses, "attack": _attack, "poison": _poison, "body_state": _body_state,
          "weaknesses": lambda e, r, c: _defenses(e, r, c, weaknesses=True),
          "hp": lambda e, r, c: f"{c.current_hp} of {c.maximum_hp} HP", "current_hp": lambda e, r, c: f"{c.current_hp} HP",
          "hp_percent": lambda e, r, c: f"{-(-100 * c.current_hp // c.maximum_hp)}% HP",
          "resistances": lambda e, r, c: _defenses(e, r, c).split(";")[0],
          "point_balances": lambda e, r, c: ", ".join(f"{c.resources[pool]} {name}" for pool, name in POOL_NAMES.items() if pool in c.resources) or "no pools",
          "current_cp": lambda e, r, c: _points(e, r, c, exact=True), "compared_cl": lambda e, r, c: _compared("Cultivation Level", _level(e, c), _level(e, r)),
          "effects": lambda e, r, c: _conditions(e, r, c, relative=True), "systems": _systems,
          "path": lambda e, r, c: "Path: " + (", ".join(path for pool, path in ((pool, PATHS[key]["name"].split()[0]) for key, pool in POOLS.items()) if c.resource_maximums.get("resource:core." + pool)) or "none"),
          "saves": lambda e, r, c: f"highest save {max(c.saving_throws, key=c.saving_throws.get)}, lowest {min(c.saving_throws, key=c.saving_throws.get)}",
          "size": lambda e, r, c: str(c.transformed_size_category or c.size_category),
          "speeds": lambda e, r, c: ", ".join(f"{mode} {ft} ft" for mode, ft in {"walk": e._effective_speed(c), **held(e, c, "speeds")}.items()),
          "cultivation_points": _points, "pools": _pools, "guard": _guard, "concealed": _concealed, "bled": _bled, "hurt_us": _hurt_us, "warded": _warded,
          "direction": lambda engine, reader, creature: "to the " + _direction(reader.position, creature.position)[1] + " of you", "condition_immunities": _condition_immunities, "compared_attack": _compared_attack, "wounds": _wounds,
          "ac": lambda engine, reader, creature: f"Armor Class {creature.armor_class}", "body": _body,
          "cl": lambda engine, reader, creature: f"Cultivation Level {_level(engine, creature)}",
          "half": lambda engine, reader, creature: f"{'below' if creature.current_hp * 2 < creature.maximum_hp else 'at or above'} half its Hit Points",
          "body_saves": lambda engine, reader, creature: ", ".join(f"{ability} {creature.saving_throws.get(ability, 0):+d}" for ability in ("STR", "DEX", "CON")),
          "creature_type": _creature_type, "conditions": _conditions,
          "compared_ac": lambda engine, reader, creature: _compared("Armor Class", creature.armor_class, reader.armor_class)}


def _cultivation(engine, creature):
    from .condition_names import condition_label
    from .resource_labels import resource_name

    points = [f"{amount} of {creature.resource_maximums.get(pool, amount)} {resource_name(pool)}"
              for pool, amount in creature.resources.items() if pool.startswith("resource:core.")]
    running = sorted({str((held.data or {}).get("label") or condition_label(held.condition_id)) for held in creature.conditions.values()
                      if held.source_actor_id == creature.entity_id})
    return [*(points or ["no Cultivation Points"]), _systems(engine, creature, creature),
            "running: " + (", ".join(running) or "nothing")]


def _links(engine, reader, creature, level, range_ft):
    from .condition_names import condition_label
    from .event_filters import linked
    from .zones import _inside, follows_now, typed_zones

    def label(zone):
        return str(getattr(engine.action_catalog.get(zone.source_definition_id), "display_name", "") or "an area")

    side = [a for a in engine.state.actors.values() if a.active and a is not creature and a.team_id == creature.team_id]
    ids = {a.entity_id for a in side}
    joined = [a for a in side if linked(engine, a) and engine._distance_actor_to_actor(reader, a) <= range_ft]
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
    from .living_sources import heard
    return [*rows, *({"kind": "living_sources", "details": {"heard": sounds, "creature_id": creature.entity_id}} for creature in engine.state.actors.values()
                     if creature is not observer and creature.active and (sounds := heard(engine, observer, creature)))]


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
        if kind == "living_sources":
            lines.append(f"{reference(details['creature_id'], 'Something nearby')} carries {details['heard']}.")
        elif kind == 'direction':
            line = f'A creature at half its maximum HP or less is {where}.'
        elif kind == 'resonance':
            line = 'You detect visible or audible supernatural resonance.'
        elif kind == 'injury':
            name = reference(fact.get('creature_id'), 'The visible creature')
            line = f'{name} is injured.' if fact.get('injured') else f'{name} is uninjured.'
        elif kind == 'declaration':
            line = fact.get('text') or ''
        if line:
            lines.append(f"{fact.get('ability') or 'Observation'}: {line}")
    return lines


def waiting(engine, creature):
    for held in creature.conditions.values():
        watch = (held.data.get('rule') or {}).get('on_act')
        if watch:
            yield held, 'use an attacking technique' if watch.get('attack_only') else {'technique': 'use a technique', 'hp': 'recover HP', 'temp_hp': 'gain temporary HP'}[watch['act']]
        elif held.data.get('on_expire') or held.data.get('technique'):
            yield held, 'let the timer expire' if held.data.get('on_expire') else 'release the stored technique'
    for zone in engine.state.zones.values():
        if zone.active and zone.owner_id == creature.entity_id:
            for trigger in zone.trigger_profile.get('triggers', ()):
                yield zone, ' or '.join(trigger['on']) + ' in the field'


def _inspect(ctx, row):
    """A private instant result, not permission to aim at an unseen creature."""
    from . import stealth, target_knowledge
    from .effect_endings import cultivation_dc
    from .on_hit_data import roll_aspect
    from .object_interaction import KEY

    engine, reader, target = ctx.engine, ctx.actor, ctx.target
    reach, kind = ctx.action.range_ft or 5, row['inspect']
    distance = engine._distance_actor_to_actor
    def tell(text, who=reader):
        engine._append_event('PASSIVE_TRIGGERED', ctx.source, actor_id=who.entity_id,
                             payload={'audience_actor_ids': [who.entity_id], 'log': text})

    if kind == 'presence':
        foes = [f for f in stealth.foes(engine, reader) if distance(reader, f) <= reach and
                (target_knowledge.concealed(f) or stealth.veil(engine, reader, f))]
        if not foes:
            return tell('No hidden foes in reach.')
        dc, foe = max(((max(cultivation_dc(engine, f), f.conditions[i].data.get('stealth_total', 0) if (i := stealth.hidden(f)) else 0), f)
                       for f in foes), key=lambda pair: pair[0])
        veil = stealth.veil(engine, reader, foe) or next((c for c in foe.conditions.values() if c.condition_id == stealth.INVISIBLE), None)
        margin = roll_aspect(ctx, row['check'], dc, foe=veil).total - dc
        if margin >= 0:
            text = f'Hidden foes: {len(foes)}' if margin >= 5 else 'Hidden presence'
            if margin >= 10:
                text += ': ' + ', '.join(_direction(reader.position, f.position)[1] for f in foes)
            tell(text + '.')
        return
    if kind == 'scanned':
        for who in ctx.targets:
            tell('You were scanned.', who)
        return
    if kind == 'broadcast':
        readers = {a.owner_id for a in engine.action_catalog.values() if a.parameters.get('family') in row['families']}
        for who in stealth.foes(engine, reader):
            if who.entity_id in readers:
                tell(f"Detected: {row['text']}", who)
        return
    if kind == 'notice':
        return tell('Someone tried to read your intent.', target)
    if kind == 'intent':
        if not target_knowledge.located(engine, reader, target):
            return
        enemies = [f for f in stealth.foes(engine, target) if target_knowledge.located(engine, target, f)]
        victim = min(enemies, key=lambda f: distance(target, f), default=None)
        intent = 'defend' if victim is None else 'attack' if distance(target, victim) <= 5 else 'pursue'
        if victim and ctx.save_result and ctx.save_dc - ctx.save_result.total >= 5:
            intent += ' ' + (victim.display_name if target_knowledge.located(engine, reader, victim) else 'an unseen target')
        return tell(f'{target.display_name}: likely to {intent}.')
    if kind == 'trigger':
        pending = next(waiting(engine, target), None)
        if not pending or stealth.sign_hidden(reader, target, 'prepared'):
            return tell('No readable trigger.')
        held, trigger = pending
        maker = engine.state.actors[getattr(held, 'source_actor_id', None) or target.entity_id]
    else:
        anchor = next((obj for obj in engine.state.objects.values() if not obj.destroyed and
                       (link := (obj.component or {}).get(KEY)) and target.entity_id in (link['holder'], link['owner'])), None)
        maker = engine.state.actors[anchor.component[KEY]['owner']] if anchor else target
    dc = cultivation_dc(engine, maker)
    margin = roll_aspect(ctx, row['check'], dc, foe=held if kind == 'trigger' else anchor and anchor.component[KEY]).total - dc
    if margin < 0:
        return
    if kind == 'trigger':
        tell(f'Trigger: {trigger}.' + (' Remove the effect before it fires.' if margin >= 5 else ''))
        if margin >= 10:
            for ally in engine.state.actors.values():
                if ally.team_id == reader.team_id and distance(reader, ally) <= reach:
                    engine._apply_condition(ally, 'condition:typed.trigger_warning', ctx.source, reader.entity_id,
                                            expires_on='END_OF_SCENE', unavoidable=True, data={'label': 'Trigger warning',
                                            'rule': {'warned': held.source_definition_id, 'bonus': ctx.numbers['pb']}})
    elif not anchor:
        tell('No anchor found.')
    else:
        at = anchor.position
        text = 'An anchor exists'
        if margin >= 5:
            text += ': ' + _direction(reader.position, at)[1]
        if margin >= 10 and engine._distance_actor_to_cell(reader, at) <= reach:
            text += f' ({at.x}, {at.y}, {at.z})'
        tell(text + '.')
        component = {**anchor.component, 'opening': [reader.team_id, row['sides']]}
        engine._update_object(anchor.model_copy(update={'component': component}), ctx.source, reader.entity_id)
