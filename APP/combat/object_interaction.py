"""One evented free-interaction budget shared by ordinary doors and weapon grabs.

The existing once-per-turn receipt is an integer and replays through the reducer;
the existing turn-start reset removes it. No state changes until a consumer claims it.
"""

from __future__ import annotations

from itertools import product

from .history_feed import note
from .object_rules import label, simple_door_state

SCOPE = 'system:object_interaction'
FORCE = {'strength': "Strength", 'tools': "Thieves' Tools", 'cultivation': 'Cultivation Check'}  # ways a seal may name
FLAG = 'once_per_turn:' + SCOPE


def used(actor):
    """Whether this actor has spent its free object interaction this turn."""
    return actor.turn_flags.get(FLAG) == actor.turns_started


def claim(engine, actor, source):
    """Record the same persisted receipt regardless of which interaction used it."""
    if used(actor):
        raise ValueError('Your free object interaction has already been used this turn.')
    from .creature_passage import come_back
    come_back(engine, actor, source)
    actor.turn_flags[FLAG] = int(actor.turns_started)
    engine._append_event('ONCE_PER_TURN_CLAIMED', source, actor_id=actor.entity_id,
                         payload={'scope': SCOPE, 'turns_started': int(actor.turns_started)})



USE = 'system:object.consume'


def install_doors(engine):
    from .gate2_runtime_models import ActionDefinition
    if any(isinstance(action.parameters.get('delay'), dict) for action in engine.action_catalog.values()):
        engine.action_catalog[USE] = ActionDefinition(source_definition_id=USE, display_name='Use a stored charge', owner_id='*',
            economy='ACTION', resolution_kind='TYPED', target_kind='OBJECT', range_ft=5,
            parameters={'description': 'Release one nearby friendly charge at its original targets.'})
    rows = (getattr(engine, 'battlefield_document', None) or {}).get('map_objects') or []
    if not any(simple_door_state(row) is not None for row in rows):
        return
    for operation, payment in product(('open', 'close'), ('free', 'utilize')):
        source = f'system:door.{operation}.{payment}'
        engine.action_catalog[source] = ActionDefinition(
            source_definition_id=source,
            display_name=f'{operation.title()} Door ({"free interaction" if payment == "free" else "Utilize action"})',
            owner_id='*', economy='NONE' if payment == 'free' else 'ACTION',
            resolution_kind='TYPED', target_kind='OBJECT', range_ft=5,
            parameters={'door_interaction': operation, 'door_payment': payment, **({'player_only': True} if operation == 'close' else {}),
                        # Match-start catalog entries bypass the compiler's owned-builder seal.
                        'free_primary': payment == 'free',
                        'description': f'{operation.title()} an unlocked, unstuck door within 5 feet. '
                        + ('Uses your one free object interaction this turn.' if payment == 'free'
                           else 'Uses your Action because your free object interaction is already used.')})
    for way, name in FORCE.items():
        engine.action_catalog['system:door.force.' + way] = ActionDefinition(
            source_definition_id='system:door.force.' + way, display_name=f'Force the Sealed Door ({name})',
            owner_id='*', economy='ACTION', resolution_kind='TYPED', target_kind='OBJECT', range_ft=5,
            parameters={'door_interaction': 'force', 'seal_way': way, 'player_only': True,
                        'description': f"Break a seal within 5 feet: {name} against the seal's DC. A success opens the door."})


def seals(engine, obj):
    """The seals holding this door shut: areas on its square, so duration, Concentration and dispelling end them."""
    return [zone for zone in engine.state.zones.values()
            if zone.active and (zone.trigger_profile.get('seal') or {}).get('object') == obj.object_id]


def seal_object(ctx, row):
    """Shut a door and hold it: {"type": "seal_object", "dc": "save_dc+2", "force": ["strength", "cultivation"],
    "strength_skill": "Athletics", "opposed": the Cultivation Check is rolled against the sealer's own, "teleport_save": "CHA" (to teleport past it)}."""
    from . import zones
    from .object_geometry import target_cells

    engine, obj = ctx.engine, ctx.engine.state.objects[ctx.damage_cache['_object'].object_id]
    if obj.component['door_open']:
        change_door(engine, ctx.actor, obj, False, ctx.source)
    dc = formula(row.get('dc') or 'save_dc', ctx.numbers)
    zones.create(ctx, {'name': ctx.action.display_name, 'cells': tuple(target_cells(engine, obj)), 'size_ft': 5,
                       'duration': ctx.typed.get('duration'),
                       'triggers': row.get('triggers'),
                       'seal': {'object': obj.object_id, 'dc': dc, 'force': list(row['force']),
                                'strength_skill': row.get('strength_skill') or '', 'teleport_save': row.get('teleport_save') or '',
                                'opposed': int(bool(row.get('opposed'))),
                                'check_mode': row.get('check_mode'),
                                'check': int(ctx.numbers['pb']) + int(ctx.numbers['key_mod'])}})
    note(engine, ctx.source, ctx.actor, f'{ctx.action.display_name}: {label(obj)} is sealed shut (DC {dc} to force).',
         targets=(obj.object_id,))


def force_seal(engine, actor, obj, way, source):
    from . import zones
    from .ability_checks import ordinary_check_bonus
    from .compiled_numbers import sealed_actor_numbers
    from .source_expressions import cultivation_check_detail
    from .typed_executor import check_modes

    zone = next(row for row in seals(engine, obj) if way in row.trigger_profile['seal']['force'])
    seal, numbers = zone.trigger_profile['seal'], sealed_actor_numbers(engine, actor) or {}
    dc, modes = seal['dc'], ()
    if way == 'cultivation':
        if seal['opposed']:
            against = engine.roll_check(modifier=seal['check'], actor_id=zone.owner_id, reason=f'CHECK:{source}:SEAL', modes=())
            engine._record_roll(against)
            dc = against.total
    else:
        ability, skill = ('STR', seal['strength_skill']) if way == 'strength' else ('DEX', FORCE['tools'])
        numbers = {'key_mod': ordinary_check_bonus(engine, actor, ability, skill) or 0}
        modes = check_modes(actor, ability, skill or None, engine=engine)
    if seal.get("check_mode"):
        modes = {*modes, seal["check_mode"]}
    if cultivation_check_detail(engine, actor, numbers, dc, source, FORCE[way], modes, foe=zone if way == "cultivation" else None)[1]:
        zones.fire_trigger(engine, zone, actor, 'forced_open')
        zones.remove(engine, zone, 'FORCED')
        if not seals(engine, obj):
            change_door(engine, actor, obj, True, source)


def offer_doors(engine, actor):
    return [source for source in ('system:door.open.free', 'system:door.close.free',
                                 'system:door.open.utilize', 'system:door.close.utilize',
                                 *('system:door.force.' + way for way in FORCE))
            if source in engine.action_catalog and door_targets(engine, actor, engine.action_catalog[source])]


def describe_door(action):
    params = action.get('parameters') or {}
    return params.get('description') if params.get('door_interaction') else None


def door_targets(engine, actor, action):
    params = action.parameters or {}
    operation = params.get('door_interaction')
    if not operation:
        return []
    if operation == 'force':
        return [obj.object_id for obj in engine.state.objects.values() if not obj.destroyed
                and any(params['seal_way'] in zone.trigger_profile['seal']['force'] for zone in seals(engine, obj))]
    if used(actor) != (params['door_payment'] == 'utilize'):
        return []
    result = []
    for obj in engine.state.objects.values():
        state = simple_door_state(obj.component or {})
        if (state is None or obj.destroyed or state['door_locked'] or state['door_jammed'] or seals(engine, obj)
                or bool(state['door_open']) == (operation == 'open')
                or (operation == 'close' and closing_blocked(engine, obj))):
            continue
        result.append(obj.object_id)
    return result


def openable(engine):
    """Floor square -> the shut door on it that anybody can simply open."""
    from .object_geometry import target_cells
    return {(cell.x, cell.y): obj.object_id for obj in engine.state.objects.values()
            if (state := simple_door_state(obj.component or {})) and not obj.destroyed and not state['door_open']
            and not state['door_locked'] and not state['door_jammed'] and not seals(engine, obj)
            for cell in target_cells(engine, obj)}


def interact(engine, actor, action, obj, candidate, intent):
    params = action.parameters or {}
    if not params.get('door_interaction'):
        return None
    if obj.object_id not in door_targets(engine, actor, action):
        raise ValueError('This door interaction is no longer available.')
    if params['door_interaction'] == 'force':
        force_seal(engine, actor, obj, params['seal_way'], action.source_definition_id)
        return True
    opening = params['door_interaction'] == 'open'
    change_door(engine, actor, obj, opening, action.source_definition_id)
    if params['door_payment'] == 'free':
        claim(engine, actor, action.source_definition_id)
    note(engine, action.source_definition_id, actor,
         f'{actor.display_name} {"opens" if opening else "closes"} {label(obj)} '
         f'using {"their free object interaction" if params["door_payment"] == "free" else "their Utilize action"}.',
         targets=(obj.object_id,))
    return True


def closing_blocked(engine, obj):
    """A closing door must not occupy a creature or another standing object."""
    from .object_geometry import target_cells
    cells = {(p.x, p.y) for p in target_cells(engine, obj)}
    return (any(cells.intersection(engine.grid.footprint_cells(a.position, engine._footprint(a)))
                for a in engine.state.actors.values() if a.active)
            or any(cells.intersection((p.x, p.y) for p in target_cells(engine, other))
                   and (obj.position.z == other.position.z
                        or (obj.position.z * 5 < other.position.z * 5 + (other.height_ft or 5)
                            and other.position.z * 5 < obj.position.z * 5 + (obj.height_ft or 5)))
                   for other in engine.state.objects.values()
                   if other.object_id != obj.object_id and not other.destroyed))


def change_door(engine, actor, obj, opening, source):
    """Event the integer door state and immediately rebuild movement/sight/effect blockers."""
    from . import zones
    state = simple_door_state(obj.component or {})
    if state is None or obj.destroyed:
        raise ValueError("This is not a simple door.")
    if state['door_locked']:
        raise ValueError("Locked: this door cannot be opened or closed by simple interaction.")
    if state['door_jammed']:
        raise ValueError("Stuck: this door cannot be opened or closed by simple interaction.")
    if not opening and closing_blocked(engine, obj):
        raise ValueError("There is no space to close this door: a creature or object is in the opening.")
    component = {**obj.component, 'door_open': int(opening), 'blocks': not opening}
    engine._update_object(obj.model_copy(update={'component': component}), source, actor.entity_id)
    zones.sync_walls(engine)


"""Shared sealed object properties: inspection evidence and removable afflictions.

Consumers: objects.seed and tabletop map normalization use map_object_components;
talismans' Read the Script uses the shared evidence/learn helpers, and
talisman_preparation.library_read_mode uses evidence for its family check.
Purifying Talisman uses the generic
remove_object_affliction typed effect. Future readers/cleansers use these same
hooks and effects, not a second object store. All mutations use OBJECT_UPDATED.

Map input properties.inspection={kind,dc?,facts:{key:string|integer},...} records world
evidence, never a player's desired answer. Additional inspection fields remain
private and are not automatically revealed. afflictions={id:{kind,grade,...}}
records independent contaminants/curses/etc. Missing metadata means unknown,
not a fabricated clean object. JSON values are strings, integers, lists/dicts.
Learned facts use information_results' private, owner-only replay journal.
"""
from copy import deepcopy



def _json_value(value):
    if type(value) in (int, str):
        return True
    if isinstance(value, list):
        return all(_json_value(v) for v in value)
    return isinstance(value, dict) and all(isinstance(k, str) and _json_value(v) for k, v in value.items())


def properties(engine, row):
    row = row.get("properties") or {}
    if not isinstance(row, dict):
        raise ValueError("object properties must be a dictionary")
    out = {}
    for key in ("inspection", "afflictions"):
        if key not in row:
            continue
        value = row[key]
        if not isinstance(value, dict) or not _json_value(value):
            raise ValueError(key + " requires string/integer JSON object properties")
        if key == "inspection":
            if not isinstance(value.get("kind"), str) or not isinstance(value.get("facts"), dict):
                raise ValueError("inspection requires kind and facts")
            if "dc" in value and (type(value["dc"]) is not int or value["dc"] < 0):
                raise ValueError("inspection dc must be a nonnegative integer")
            if "proficiencies" in value and (not isinstance(value["proficiencies"], list)
                    or any(not isinstance(v, str) or not v for v in value["proficiencies"])):
                raise ValueError("inspection proficiencies must name relevant checks")
            if any(type(v) not in (str, int) for v in value["facts"].values()):
                raise ValueError("inspection facts must be strings or integers")
        elif any(not isinstance(v, dict) or not all(isinstance(v.get(k), str) for k in ("kind", "grade"))
                 for v in value.values()):
            raise ValueError("afflictions require kind and grade")
        out[key] = deepcopy(value)
    return out or None


def evidence(obj, kind=None):
    """World evidence for a reader (Talismans), not an observer projection."""
    value = (obj.component or {}).get("inspection")
    return value if isinstance(value, dict) and (kind is None or value.get("kind") == kind) else None


def findings(engine, observer):
    # Own journal only: never project sealed object facts or another reader's results.
    from .information_results import private_records
    from .object_rules import label
    from .senses import perceives_object
    features = {row.get("feature") for event in engine.events
                if (row := event.payload.get("private_information") or {}).get("owner") == observer.entity_id
                and row.get("kind") == "object_inspection"}
    labels = {"family": "Formula family", "rank": "Rank", "activation": "Activation",
              "integrity": "Condition of the writing", "connection": "Connected to",
              "safe_touch": "Safe to touch", "trigger_avoidance": "Safe way to avoid triggering"}
    out = []
    for feature in sorted(features):
        for record in private_records(engine, observer, feature, "object_inspection").values():
            result = record["public"]
            def describe(key, value):
                if key == "safe_touch" and type(value) is int:
                    value = "yes" if value else "no"
                return labels.get(key, key) + ": " + str(value)
            obj = engine.state.objects.get(result["object_id"])
            subject = label(obj) if obj is not None and perceives_object(engine, observer, obj) else "The writing"
            out.append({**result, "text": subject + ": " + "; ".join(
                describe(k, v) for k, v in result["facts"].items())})
    return out


def _rows(action):
    return ((action.parameters or {}).get("typed") or {}).get("effects") or []


def _matching(obj, row):
    return [key for key, value in ((obj.component or {}).get("afflictions") or {}).items()
            if value.get("kind") in row.get("kinds", []) and value.get("grade") == row.get("grade")]


def inspection_target(action, info):
    if any(row.get("type") == "inspect_object" for row in _rows(action)):
        return action.model_copy(update={"target_kind": "OBJECT"})
    return None


def targets(engine, actor, action):
    if action.source_definition_id == USE:
        return [obj.object_id for obj in engine.state.objects.values() if not obj.destroyed and not obj.suppressed
                and (held := bound(obj)) and held.get('consumable') and engine.state.actors[held['owner']].team_id == actor.team_id]
    if action.owner_id != actor.entity_id:
        return []
    rows = [row for row in _rows(action) if row.get("type") in {"inspect_object", "remove_object_affliction"}]
    if not rows:
        return []
    from .senses import perceives_object
    return [obj.object_id for obj in engine.state.objects.values() if not obj.destroyed and any(
        (row.get("type") == "inspect_object" and evidence(obj, row.get("kind")) is not None
         and perceives_object(engine, actor, obj))
        or (row.get("type") == "remove_object_affliction" and _matching(obj, row)) for row in rows)]


def inspect(ctx, row):
    """Inspect sealed evidence with the reader's check (e.g. ability INT, skill History)."""
    from .ability_checks import ordinary_check_bonus

    selected = ctx.damage_cache.get("_object")
    if selected is None:
        raise ValueError("inspection needs an actual object")
    obj = ctx.engine.state.objects.get(selected.object_id)
    if obj is None or obj.destroyed:
        return
    info = evidence(obj, row["kind"])
    ability, skill = row["ability"], row["skill"]
    bonus = ordinary_check_bonus(ctx.engine, ctx.actor, ability, skill, numbers=ctx.numbers)
    roll = ctx.engine.roll_check(modifier=bonus, actor_id=ctx.actor.entity_id, reason=f"CHECK:{ctx.source}", ability=ability, skill=skill)
    ctx.engine._record_roll(roll)
    success = roll.total >= info.get("dc", 0)
    payload = {"actor": roll.model_dump(mode="json"), "ability": ability, "skill": skill, "dc": info.get("dc"), "success": success}
    if success:
        payload["private_information"] = {"owner": ctx.actor.entity_id, "feature": row["reader"], "kind": "object_inspection",
                                          "key": obj.object_id, "public": {"object_id": obj.object_id, "facts": info["facts"]}}
    ctx.engine._append_event("CHECK_ROLLED", ctx.source, actor_id=ctx.actor.entity_id, target_ids=(obj.object_id,), payload=payload)


def cleanse(ctx, row):
    obj = ctx.damage_cache.get("_object")
    if obj is None:
        return  # creature delivery has its own typed condition effects
    obj = ctx.engine.state.objects[obj.object_id]
    matches = sorted(_matching(obj, row))
    if not matches:
        return
    from .needle import ask, checkpoint_id, CHOICE
    from .object_rules import label
    from .senses import perceives_object
    subject = label(obj) if perceives_object(ctx.engine, ctx.actor, obj) else "this object"
    chosen = ask(ctx.engine, ctx.intent, checkpoint_id(ctx.engine, "object_affliction", obj.object_id),
                 ctx.actor, CHOICE + "object_affliction", matches,
                 labels={key: "Remove " + obj.component["afflictions"][key]["grade"] + " "
                              + obj.component["afflictions"][key]["kind"].replace("_", " ") for key in matches},
                 preferred=matches[:1], name=ctx.action.display_name, target_id=obj.object_id,
                 prompt=ctx.action.display_name + ": which " + str(row.get("grade") or "") +
                        " contamination do you end on " + subject + "? " +
                        str(row.get("cost_label") or "Uses the action and resource cost displayed for this ability."))
    if not chosen:
        return
    afflictions = dict(obj.component["afflictions"])
    del afflictions[chosen[0]]
    ctx.engine._update_object(obj.model_copy(update={"component": {**obj.component, "afflictions": afflictions}}),
                              ctx.source, ctx.actor.entity_id)


def resolve(engine, actor, action, obj, candidate, intent):
    if action.source_definition_id == USE:
        from .typed_executor import expired
        record = bound(obj)
        maker = engine.state.actors[record['owner']]
        held = maker.conditions[record['conditions'][0]]
        engine._remove_condition_instance(maker, held.instance_id, USE)
        expired(engine, maker, held)
        return True
    rows = [row for row in _rows(action) if row.get("type") in {"inspect_object", "remove_object_affliction"}]
    if not rows:
        return None
    from .typed_executor import Context, activation_reactions, run_effects
    from .paid_relocation import technique_completed
    ctx = Context(engine, actor, action, intent, action.parameters["typed"], [], None)
    ctx.damage_cache["_object"] = obj
    from .objects import _technique_start_refused

    if _technique_start_refused(engine, actor, action):
        return True
    if not activation_reactions(ctx):
        return True
    run_effects(ctx, rows)
    from .typed_executor import _technique_used

    _technique_used(ctx)
    technique_completed(ctx)
    return True


"""Objects an effect makes and depends on: prisons, shells, cages, shelters (shared helper).

Many printed effects make an object with its own numbers and tie the effect to it: "The shell is also an object with AC 12 +
your Proficiency Bonus and Hit Points equal to 10 + twice your Cultivation Level. If the shell is destroyed, the effect ends"
(Ice Coffin), Thousand-Facet Prison, Void Prison, Glass Prison, Glass Coffin Without Death, Stone-Lung Shelter. Objects
already exist on the table (RuntimeObjectState, combat/object_rules.py, "Attack an object" in combat/objects.py); what
was missing was one shared way for a typed ability to say which effect the object guards. This module is that helper; any
plug-in may call ``place`` directly, typed data uses the ``bound_object`` effect.

Typed row (put it right after the condition row or zone row it guards, inside the same save branch):

  {"type": "bound_object", "name": "Ice Coffin shell", "material": "ice", "ac": "12+pb", "hp": "10+2*cl",
   "guards": ["restrained"],              condition names (typed conditions) on the held creature this activation just
                                          applied; the newest instance of each, from this user and this ability
   "applies_to": "self",                  the guarded conditions are the user's own ("guards": ["state.shared_dream"])
   "guards_zone": false,                  true: the area this activation just made (the newest of this user and ability)
   "native_lifecycle": true,              opt in to native state_event cleanup; missing keeps the old Gate4 lifecycle
   "at": "holder",                        "holder" (the held creature's space), "zone" (the area's centre), "self", "cardinals"
                                          (one post at each of the area's four outermost points; the area ends with the last),
                                          "north", "east", "south" or "west" (one of those four), "parts" (one in the middle of each part of the divided area), "beside" (a free space next to the held creature)
   "holds": {"least": 3, "free": 5},      several objects carry the area: with fewer than ``least`` left it ends, with fewer
                                          than ``free`` left its owner has to concentrate on it
   "resist": ["FORCE"], "vulnerable": ["FIRE"], "immune": [...]   besides the Poison/Psychic immunity every object has
   "threshold": "2*pb",                   less damage than this does nothing to it
   "resists_while": "seal_warden",        Resistance to all damage while its owner is in this state
   "shares_hp": true,                     damage to it is dealt to its owner instead (a body left behind)
   "on_destroyed": [typed rows]}          run as the user against the held creature when the object is destroyed
                                          (Glass Prison: "the target is freed and takes Piercing damage equal to your PB")

Formulas use the user's numbers: whole numbers, "pb", "half_pb" (rounded down), "cl", "save_dc", "key_mod", joined with "+"
and "*" ("20+3*cl", "15+half_pb").

Lifecycle (both directions are evented, so a saved fight replays them):
  destroyed first    any damage that brings the object to 0 HP (Attack an object, an area that damages objects, ...) ends
                     exactly the guarded condition instances and areas, runs ``on_destroyed``, and says so in the log;
                     the held creature's freedom is reported (``destroyer``: who broke it)
  effect ends first  when none of the guarded instances/areas is left (a successful repeat save, Concentration lost,
                     expiry), the object is removed (destroyed, no damage), so nothing is left standing on the map

The object is unattended, never blocks its square (the held creature stands in it) and is a legal target of "Attack an
object" for anyone who can reach it -- the held creature included, as the printed prisons allow. Nothing here runs for a
creature or ability that has no ``bound_object`` row: the event hook returns at once when the fight has no bound object.
Stored data is strings and integers only.
"""

import re
from fnmatch import fnmatchcase
from typing import Any

from .history_feed import note

KEY = "bound"
SOURCE = "system:bound_object"
_TERM = re.compile(r"\d+|pb|half_pb|cl|save_dc|key_mod")


def formula(text: Any, numbers: dict[str, Any]) -> int | None:
    """"12+pb", "10+2*cl", "save_dc", "10*pb" with the user's numbers; None when the text is not such a formula."""
    if text is None:
        return None
    if isinstance(text, int) and not isinstance(text, bool):
        return text
    total = 0
    for term in str(text).replace(" ", "").lower().split("+"):
        value = 1
        for factor in term.split("*"):
            if not _TERM.fullmatch(factor or ""):
                return None
            if factor == "half_pb":  # "half your Proficiency Bonus, rounded down" (the Way of Chains's Chain Object AC)
                value *= int(numbers.get("pb") or 0) // 2
            else:
                value *= int(factor) if factor.isdigit() else int(numbers.get(factor) or 0)
        total += value
    return total


def _condition_id(name: str) -> str:
    name = str(name).strip()
    return name if name.startswith("condition:") else f"condition:typed.{name.lower()}"


def bound(obj: Any) -> dict[str, Any] | None:
    """The guarded-effect record of a bound object, or None for any other object."""
    component = getattr(obj, "component", None) or {}
    record = component.get(KEY)
    return record if isinstance(record, dict) else None


def holding(engine: Any, creature: Any) -> Any | None:
    """The standing object whose guarded effect holds this creature."""
    return next((obj for obj in engine.state.objects.values() if not obj.destroyed and (bound(obj) or {}).get("holder") == creature.entity_id), None)


def set_up(engine: Any, owner: Any, name: str, *, within_ft: int | None = None, holder: str = "", broken: bool = False, choose: str = "") -> list[Any]:
    """Standing objects of the owner ("object": "Ward"), optionally within reach; ``broken`` includes their ruins. A creature under the
    rule ``is_object`` is that object of its own."""
    from .typed_executor import condition_rules

    if any(rule.get("is_object") == name for rule in condition_rules(owner)):
        return [owner]
    found = [obj for obj in engine.state.objects.values()
             if (broken or not obj.destroyed) and (bound(obj) or {}).get("owner") == owner.entity_id and str(obj.component["name"]).lower() == name.lower()
             and (not holder or bound(obj)["holder"] == holder) and (within_ft is None or engine._distance_actor_to_cell(owner, obj.position) <= within_ft)]
    if not found or not choose:
        return found
    from .save_context import pick

    labels = {obj.object_id: f"{name} ({obj.position.x},{obj.position.y}): {obj.current_hp} HP" for obj in found}
    return [engine.state.objects[key] for key in pick(engine, owner, "object", name, list(labels), labels=labels, subject=owner,
                                                      optional=choose == "many", maximum=len(found) if choose == "many" else 1)]


def _newest_instances(holder: Any, names: list[str], source: str, owner_id: str) -> list[str]:
    found = []
    for name in names:  # "system_sealed_*": whichever of these the user chose
        wanted = _condition_id(name)
        rows = [(int(c.applied_sequence or 0), iid) for iid, c in holder.conditions.items()
                if fnmatchcase(c.condition_id, wanted) and c.source_definition_id == source and c.source_actor_id == owner_id]
        if rows:
            found.append(max(rows)[1])
    return found


def _newest_zone(engine: Any, source: str, owner_id: str) -> Any | None:
    zones = [zone for zone in engine.state.zones.values()
             if zone.active and zone.source_definition_id == source and zone.owner_id == owner_id]
    return max(zones, key=lambda zone: int(zone.zone_id.rsplit(":", 1)[-1])) if zones else None


def place(ctx: Any, spec: dict[str, Any], *, holder: Any = None, instance_ids: list[str] = (), zone_ids: list[str] = (),
          position: Any = None) -> Any | None:
    """Make one bound object for ``spec`` (the typed row's shape) guarding the given condition instances on ``holder`` and
    the given areas. "absorb": {"object": "Ward", "within_ft": 60} adds their remaining hit points and runs its effects for each.
    "instead": {"object": "Ward"} may take its damage. "area_beside": {"kind": "post", "of": [...]} stands only as long as that post.
    Its "on_end" runs from the departed object, with "linked" destinations beside surviving objects of that kind.
    Returns the object, or None when the printed numbers are missing or nothing is guarded."""
    from . import borrowed_abilities, object_rules, zones
    from .gate2_runtime_models import RuntimeObjectState

    if spec.get("kind") == "eye" and zone_ids and (ring := ctx.engine.state.zones[zone_ids[0]].trigger_profile.get("ring")):
        from .trades.formations import eye_hp
        spec = {**spec, "hp": eye_hp(ring, formula(spec["hp"], ctx.numbers))}
    if spec.get("improve"):
        from .object_layers import improved
        spec = improved(ctx, spec)
    numbers = dict(ctx.numbers)
    ac, hp = formula(spec.get("ac"), numbers), formula(spec.get("hp"), numbers)
    if ac is None or hp is None or hp <= 0 or not (instance_ids or zone_ids) or position is None:
        return None

    engine = ctx.engine
    if absorb := spec.get("absorb"):
        from .condition_requirements import remove_instance
        from .typed_executor import run_effects
        for obj in set_up(engine, ctx.actor, absorb["object"], within_ft=absorb["within_ft"], choose="many"):
            hp += obj.current_hp
            for iid in bound(obj)["conditions"]:
                remove_instance(engine, ctx.actor, iid, ctx.source)
            run_effects(ctx, absorb["effects"])
    name = str(spec.get("name") or "Prison")
    immune = sorted({str(kind).upper() for kind in [*object_rules.rules().get("immune", []), *(spec.get("immune") or [])]})
    keep = {key: int(numbers[key]) for key in ("pb", "cl", "save_dc", "key_mod") if isinstance(numbers.get(key), int)}
    record = {"holder": getattr(holder, "entity_id", "") or "", "owner": ctx.actor.entity_id, "source": ctx.source,
              "conditions": sorted(instance_ids), "zones": sorted(zone_ids), "numbers": keep,
              "on_destroyed": list(spec.get("on_destroyed") or [])}
    if spec.get("releases_occupants"):
        record["releases_occupants"] = True
    if spec.get("instead") and (others := set_up(engine, ctx.actor, spec["instead"]["object"], holder=record["holder"])):
        record["instead"] = others[0].object_id
    if (area := spec.get("area_beside")) and area["kind"] == spec["kind"]:
        from dataclasses import replace

        if area.get("on_end"):
            record["area"] = None
            record["link"] = area["kind"]
            record["on_end"] = area["on_end"]
        action = borrowed_abilities.techniques(engine, ctx.actor, area)[0]
        typed = action.parameters["typed"]
        nearby = engine.grid.cells_in_radius(position, area["within_ft"] // engine.grid.square_size_ft)
        if spot := next((cell for cell in nearby if cell != position and zones.free_square(engine, cell)), None):
            record["area"] = zones.create(replace(ctx, action=action, typed=typed, damage_cache={}), {**typed["zone_spec"], "duration": {}}, at=spot).zone_id
    if spec.get("turn_end"):
        record["turn_end"] = spec["turn_end"]
    if spec.get("consumable"):
        record["consumable"] = 1
    if spec.get("native_lifecycle"):
        record["native_lifecycle"] = 1
    if spec.get("rides"):  # the condition keeps this moving enclosure up, not the other way around
        record["area"] = record["zones"].pop()
    from .source_compilation import has_trait
    from .save_context import pick
    anchor = "anchor" in f"{spec.get('kind')} {name}".lower().split()
    if anchor and zone_ids and has_trait(engine, ctx.actor, "formation_node"):
        arms = zones.owned(engine, ctx.actor, "domain armament")
        if arms and pick(engine, ctx.actor, "object", name, ["Ride the Domain Armament"], subject=ctx.actor):
            record["ride_zone"], position = arms[0].zone_id, arms[0].center
            ac, hp = max(ac, numbers["save_dc"]), max(hp, 3 * numbers["cl"])
    if spec.get("auxiliary"):
        record["auxiliary"] = True
    elif zone_ids and (holder is None or spec.get("rides")):
        record["rides"] = 1  # it stands in its area's middle square and goes where that goes
    if spec.get("holds"):
        record["holds"] = dict(spec["holds"])
    if spec.get("outside"):  # to all but the creature it holds: "resist" (its Resistance is against them only) or "immune"
        record["outside"] = spec["outside"]
    if spec.get("resists_while"):  # Resistance to all damage while its owner is in this state
        record["resists_while"] = spec["resists_while"]
    if spec.get("shares_hp"):  # damage to it is dealt to its owner
        record["shares_hp"] = True
    object_id = f"object:bound.{engine.state.event_sequence + 1}"
    obj = RuntimeObjectState(object_id=object_id, object_kind="BOUND_" + re.sub(r"\W+", "_", str(spec.get("kind") or "prison")).upper(),
                             position=position, unattended=True, flammable=bool(spec.get("flammable")), ac=ac, current_hp=hp,
                             maximum_hp=hp, damage_immunities=tuple(immune), damage_threshold=formula(spec.get("threshold"), numbers), destroyed=False,
                             component={"name": name, "material": str(spec.get("material") or "magical"), "size": "medium",
                                        **{key: spec[key] for key in ("cover", "resist_mundane") if key in spec},
                                        "blocks": bool(spec.get("blocks")), "structure": False, "resilient": False, "artifact": False,
                                        "kind": "bound", "formation_anchor": anchor, "resist": sorted({str(k).upper() for k in spec.get("resist") or []}),
                                        "vulnerable": sorted({str(k).upper() for k in spec.get("vulnerable") or []}), KEY: record})
    engine._update_object(obj, ctx.source, ctx.actor.entity_id)
    note(engine, ctx.source, ctx.actor, f"{name}: an object with AC {ac} and {hp} hit points. Any creature that can reach it "
         f"(the one held inside too) can attack it; destroying it ends the effect.", targets=[holder] if holder is not None else ())
    return obj


def _raise(ctx: Any, row: dict[str, Any]) -> None:
    """"Your existing Stones receive the same AC and Hit Points if those are higher": the objects of the owner's areas of that name.
    ``plus_hp`` adds to what they have, ``threshold`` is the least Damage Threshold they get."""
    from . import zones

    engine = ctx.engine
    areas = {zone.zone_id for zone in zones.owned(engine, ctx.actor, row["raises"])}
    ac, hp, plus, threshold = (formula(row.get(key) or 0, ctx.numbers) for key in ("ac", "hp", "plus_hp", "threshold"))
    for obj in list(engine.state.objects.values()):
        if areas.intersection((bound(obj) or {}).get("zones") or ()) and not obj.destroyed:
            more = max(0, hp - obj.maximum_hp) + plus
            engine._update_object(obj.model_copy(update={"ac": max(ac, obj.ac), "damage_threshold": max(threshold, obj.damage_threshold or 0) or None, "maximum_hp": obj.maximum_hp + more, "current_hp": obj.current_hp + more}),
                                  ctx.source, ctx.actor.entity_id)


def bound_object(ctx: Any, row: dict[str, Any]) -> None:
    if row.get("raises"):
        _raise(ctx, row)
        return
    names = [str(name) for name in row.get("guards") or []]
    at = str(row.get("at") or ("zone" if row.get("guards_zone") and not names else "holder"))
    zone = _newest_zone(ctx.engine, ctx.source, ctx.actor.entity_id) if row.get("guards_zone") or at in SIDES else None
    zone_ids = [zone.zone_id] if zone is not None and row.get("guards_zone") else []
    from .typed_executor import effect_subjects

    holders = effect_subjects(ctx, row, harmful=False) if row.get("applies_to") in ("self", "ally") and names else [subject for subject in ([ctx.target] if ctx.target is not None else list(ctx.targets)) if subject is not None] if names else []
    if at in ("cardinals", "parts"):
        from .joined_areas import part_centres

        for post in _cardinal_points(zone) if at == "cardinals" else part_centres(zone):
            place(ctx, row, zone_ids=zone_ids, position=post)
        return
    if not names:
        place(ctx, row, zone_ids=zone_ids, position=zone.center if (zone is not None and at == "zone") else ctx.actor.position)
        return
    for holder in holders:
        instance_ids = _newest_instances(holder, names, ctx.source, ctx.actor.entity_id)
        if not instance_ids:
            continue  # it saved, or an immunity kept the condition off: no object
        if at == "beside":
            from .terrain_materials import free_square

            position = free_square(ctx, {"name": row["name"], "within_ft": row.get("within_ft", 5)}, holder.position) or holder.position
        elif at == "destination":
            position = ctx.intent.destination
        elif at in SIDES:
            position = _cardinal_points(zone)[SIDES.index(at)]
        else:
            position = {"holder": holder.position, "self": ctx.actor.position}.get(at, zone.center if zone is not None else holder.position)
        place(ctx, row, holder=holder, instance_ids=instance_ids, zone_ids=zone_ids, position=position)


SIDES = ("north", "east", "south", "west")


def _cardinal_points(zone: Any) -> list[Any]:
    centre = zone.center
    row = [cell for cell in zone.affected_cells if cell.y == centre.y]
    column = [cell for cell in zone.affected_cells if cell.x == centre.x]
    return [min(column, key=lambda cell: cell.y), max(row, key=lambda cell: cell.x),
            max(column, key=lambda cell: cell.y), min(row, key=lambda cell: cell.x)]


def standing_posts(engine: Any, zone_id: str) -> list[Any]:
    """The objects that still hold this area up."""
    return [obj for obj in engine.state.objects.values() if not obj.destroyed and zone_id in ((bound(obj) or {}).get("zones") or ())]


def carried(engine: Any, zone: Any) -> None:
    """The object an area is tied to goes with the area's centre, and so do the areas centered on it."""
    from .zones import follow_area

    follow_area(engine, zone)
    for obj in list(engine.state.objects.values()):
        record = bound(obj)
        if record and record.get("rides") and (zone.zone_id == record["ride_zone"] if record.get("ride_zone") else zone.zone_id in record["zones"] or zone.zone_id == record.get("area")) and not obj.destroyed and obj.position != zone.center:
            engine._update_object(obj.model_copy(update={"position": zone.center}), record["source"], record["owner"])
            if record.get("ride_zone"):
                _anchor_moved(engine, obj, record)


def _anchor_moved(engine, obj, record):
    from . import zones, stealth, typed_executor as tx
    from .effect_eligibility import once_gate
    from .save_context import pick
    from .typed_reactions import generic_reaction_context
    owner = engine.state.actors[record["owner"]]
    zones.follow_object(engine, engine.state.objects[obj.object_id])
    if once_gate(engine, owner, "formation_node", "turn"):
        return
    area, options = engine.state.zones[record["zones"][0]], {}
    for a in engine.state.actors.values():
        if a.active and a.team_id == owner.team_id and zones._inside(engine, a, area):
            options.update({verb + a.display_name: a for verb in ("Protect ", "Move ")})
        if stealth.hidden(a) and a.position in zones._edge(engine, area.affected_cells):
            options["Reveal " + a.display_name] = a
    if area.trigger_profile.get("shape") == "line":
        options["Extend line"] = owner
    if not options or not (choice := pick(engine, owner, "object", "Moving anchor", list(options), subject=owner)):
        return
    once_gate(engine, owner, "formation_node", "turn", spend=True)
    ally = options[choice[0]]
    ctx = generic_reaction_context(engine, owner, ally, {"feature_id": record["source"], "numbers": record["numbers"]})
    if choice[0].startswith("Protect"):
        tx.block_ac_bonus(ctx, {"applies_to": "target", "amount": 1, "expires_on": "START_OF_SOURCE_NEXT_TURN"})
    elif choice[0].startswith("Move"):
        from .granted_movement import move_without_provoking
        move_without_provoking(tx.replace(ctx, actor=ally), {"distance_ft": 5})
    elif choice[0].startswith("Reveal"):
        stealth.reveal(engine, ally, ctx.source, "At the formation edge")
    else:
        tx.state(ctx, {"name": "extended_line", "applies_to": "self", "expires_on": "START_OF_SOURCE_NEXT_TURN"})
        area.trigger_profile["size_while"] = [["extended_line", "+5"]]
        zones._resize(engine, area)



def withstands(engine: Any, obj: Any, amount: int) -> int:
    """What this object takes of a blow that would break it: its owner first answers (object_would_break) with ``repair``
    ("hold_at") or ``let_go``."""
    from .typed_reactions import dispatch_creature_reactions

    owner, breaker = engine.state.actors[bound(obj)["owner"]], engine.state.actors[engine.state.current_actor_id]
    engine._breaking = blow = {"object": obj, "amount": amount}
    try:
        dispatch_creature_reactions(engine, breaker, "object_would_break", source_id=bound(obj)["source"], event={
            "actor": breaker, "subject": owner, "source_id": bound(obj)["source"]})
    finally:
        engine._breaking = None
    return int(blow["amount"])


def successors(engine, owner, name):
    """Standing secondary posts of the very area whose named guard would break."""
    obj = engine._breaking["object"]
    if obj.component["name"] != name or bound(obj)["owner"] != owner.entity_id:
        return []
    return [post for zid in bound(obj)["zones"] for post in standing_posts(engine, zid) if bound(post).get("auxiliary")]


def promote_post(ctx, row):
    """One surviving post takes over the guard's duties, leaving the area itself untouched."""
    from .save_context import pick
    from .action_geometry import activate, _area_origin
    from .typed_executor import run_effects

    engine, owner = ctx.engine, ctx.actor
    old = engine._breaking["object"]
    posts = {p.object_id: p for p in successors(engine, owner, row["guard"])}
    labels = {key: f"{p.component['name']} at {p.position.x},{p.position.y}" for key, p in posts.items()}
    chosen, = pick(engine, owner, "successor", row["guard"], list(posts), subject=owner, labels=labels, optional=False)
    post = posts[chosen]
    hp = ctx.formula(row["hp"])
    record = dict(bound(old))
    record.pop("rides", None)
    area = engine.state.zones[record["zones"][0]]
    let_go(ctx, row)
    engine._update_object(old.model_copy(update={"object_id": chosen, "position": post.position, "current_hp": hp,
                          "maximum_hp": hp, "component": {**old.component, KEY: record}}), ctx.source, owner.entity_id)
    ctx.damage_cache["_promoted"] = post.position
    with activate(engine, owner, ctx.source, _area_origin(area, None)):
        run_effects(ctx, row["then"])


def let_go(ctx: Any, _row: dict[str, Any]) -> None:
    """The object about to break no longer carries its area: the area stands without it."""
    obj = ctx.engine._breaking["object"]
    record = {**bound(obj), "zones": [], "on_destroyed": [], "ended": 1}
    ctx.engine._update_object(obj.model_copy(update={"component": {**obj.component, KEY: record}}), SOURCE, record["owner"])


def _guarded_left(engine: Any, record: dict[str, Any]) -> bool:
    holder = engine.state.actors.get(record.get("holder") or "")
    conditions = [iid for iid in record.get("conditions") or [] if holder is not None and iid in holder.conditions]
    zones = [zid for zid in record.get("zones") or [] if zid in engine.state.zones and engine.state.zones[zid].active]
    return bool(conditions or zones)


def _end_guarded(engine: Any, obj: Any, record: dict[str, Any]) -> None:
    """The object was destroyed: end exactly what it guarded, then its printed consequence."""
    from . import typed_executor
    from .area_safety import end_area
    from .concentration import concentrating_on
    from .condition_requirements import remove_instance

    from .posture import escaped

    holder = engine.state.actors.get(record.get("holder") or "")
    owner = engine.state.actors.get(record.get("owner") or "")
    name = str((obj.component or {}).get("name") or "The object")
    freed = [holder.conditions[iid] for iid in record.get("conditions") or [] if holder is not None and iid in holder.conditions]
    for iid in record.get("conditions") or []:
        if holder is not None and iid in holder.conditions:
            remove_instance(engine, holder, iid, SOURCE)
    for zone_id in record.get("zones") or []:
        zone = engine.state.zones.get(zone_id)
        if zone and "ring" in zone.trigger_profile and record.get("auxiliary"):
            from .formation_gates import fallen
            fallen(engine, zone, obj)
        left, holds = sum(not bound(post).get("auxiliary") for post in standing_posts(engine, zone_id)), record.get("holds") or {"least": 1, "free": 0}
        if zone is not None and zone.active and left >= holds["least"]:
            note(engine, record.get("source") or SOURCE, owner or record.get("owner"), f"{name} is destroyed; {left} still hold the area.")
            if left < holds["free"] and not concentrating_on(owner, record["source"]):
                engine._start_concentration(owner, record["source"])
                owner.concentration.zone_id = zone_id
            return
        if zone is not None and zone.active:
            end_area(engine, zone, "OBJECT_DESTROYED")
    note(engine, record.get("source") or SOURCE, owner or record.get("owner"),
         f"{name} is destroyed, so its effect ends" + (f" and {holder.display_name} is free." if holder is not None else "."),
         targets=[holder] if holder is not None else ())
    blow = last_blow(engine, obj)
    by = blow and blow.actor_id
    if holder is not None and freed:  # the held creature breaking its own prison, or someone breaking it from outside
        escaped(engine, holder, freed, "physical" if by in (None, holder.entity_id) else "outside_assistance", by=by or holder,
                source=record.get("source") or SOURCE, way="object", object_id=obj.object_id)
    if by is not None and owner is not None:
        from .typed_reactions import on_creature_event, on_event

        engine._broken_at = obj.position
        on_event(engine, {"kind": "structure_destroyed", "actor": engine.state.actors[by], "subject": owner,
                          "source_id": record.get("source"), "struck_with": blow.source_definition_id, "at": obj.position})
        if freed:
            on_creature_event(engine, holder, "bound_object_broken", by=owner, source_id=record["source"], struck_with=blow.source_definition_id)
    if record.get("releases_occupants"):
        for creature in engine.state.actors.values():
            for held in list(creature.conditions.values()):
                if held.condition_id == typed_executor.RETURN and held.data.get("container") == obj.object_id:
                    engine._remove_condition_instance(creature, held.data["absence_id"], record["source"])
    rows = record.get("on_destroyed") or []
    action = engine.action_catalog.get(record.get("source") or "")
    held = holder or owner  # an object that holds nobody (it carries an area): its rows are its owner's
    if rows and action is not None and held is not None and held.active and owner is not None:
        typed = {"numbers": dict(record.get("numbers") or {}), "source": record.get("source"), "effects": rows}
        ctx = typed_executor.Context(engine, owner, action, getattr(engine, "_active_intent", None), typed, [held], held)
        typed_executor.run_effects(ctx, rows)


def last_blow(engine: Any, obj: Any) -> Any | None:
    """What brought a destroyed object to 0 hit points: its newest OBJECT_UPDATED that shows it destroyed."""
    for event in reversed(engine.events):
        if event.event_type == "OBJECT_UPDATED" and obj.object_id in (event.target_ids or ()):
            if ((event.payload or {}).get("object") or {}).get("destroyed") and event.source_definition_id != SOURCE:
                return event
    return None


def _sweep(engine: Any, *, native_only: bool = False) -> None:
    objects = [obj for obj in engine.state.objects.values() if bound(obj) is not None
               and bool(bound(obj).get("native_lifecycle") == 1) == native_only]
    if not objects:
        return
    for obj in objects:
        record = bound(obj)
        if "area" in record and not record.get("ended") and (obj.destroyed or not _guarded_left(engine, record)):
            from .zones import remove
            if record.get("area"):
                remove(engine, engine.state.zones[record["area"]], "OBJECT_ENDED")
            if record.get("link"):
                from .action_geometry import activate
                from .typed_executor import Context, run_effects
                owner, source = engine.state.actors[record["owner"]], record["source"]
                linked = [other.position for other in objects if not other.destroyed and other is not obj
                          and (peer := bound(other)).get("link") == record["link"] and peer["source"] == source and _guarded_left(engine, peer)]
                if linked:
                    typed = {"numbers": record["numbers"], "source": source, "linked": linked}
                    origin = {"id": obj.object_id, "position": obj.position.model_dump(), "fixed": 1}
                    with activate(engine, owner, source, origin):
                        run_effects(Context(engine, owner, engine.action_catalog[source], engine._active_intent, typed, [owner], owner), record["on_end"])
        if obj.destroyed:
            if not record.get("ended"):
                # Destroyed by damage (objects.deal): end the effect once, and remember that it was done.
                done = obj.model_copy(update={"component": {**obj.component, KEY: {**record, "ended": 1}}})
                engine._update_object(done, SOURCE, record.get("owner"))
                _end_guarded(engine, obj, record)
            continue
        if not _guarded_left(engine, record):
            # The effect ended first (a successful save, Concentration lost, expiry): the object goes with it.
            gone = obj.model_copy(update={"destroyed": True, "current_hp": 0,
                                          "component": {**obj.component, KEY: {**record, "ended": 1}}})
            engine._update_object(gone, SOURCE, record.get("owner"))
            note(engine, record.get("source") or SOURCE, record.get("owner"),
                 f"{(obj.component or {}).get('name') or 'The object'} is gone: the effect it held has ended.")


def _event(engine: Any, event_type: str, kwargs: Any) -> None:
    if event_type in ("OBJECT_UPDATED", "CONDITION_REMOVED", "ZONE_REMOVED", "CONCENTRATION_ENDED", "TURN_STARTED",
                      "TURN_ENDED", "ENTITY_DEFEATED"):
        if engine.__dict__.get("_bound_sweeping"):
            return
        engine.__dict__["_bound_sweeping"] = True
        try:
            _sweep(engine)
        finally:
            engine.__dict__["_bound_sweeping"] = False


def native_lifecycle(engine: Any, event: Any) -> None:
    """Newly sealed objects also expire at native lifecycle checkpoints."""
    if event.event_type in ("TURN_STARTED", "TURN_ENDED"):
        from .object_layers import expire
        expire(engine, event)
    if event.event_type not in ("OBJECT_UPDATED", "CONDITION_REMOVED", "ZONE_REMOVED",
                               "CONCENTRATION_ENDED", "TURN_STARTED", "TURN_ENDED", "ENTITY_DEFEATED"):
        return
    if engine.__dict__.get("_bound_sweeping"):
        return
    engine.__dict__["_bound_sweeping"] = True
    try:
        _sweep(engine, native_only=True)
    finally:
        engine.__dict__["_bound_sweeping"] = False


def alter_object(ctx, row):
    from .object_layers import alter
    alter(ctx, row)


def autonomous(engine, actor):
    """Each active frame acts from its own square, not from the creator's."""
    from .action_geometry import activate
    from .relations import relation, ENEMY
    from .typed_executor import Context, run_effects

    for obj in list(engine.state.objects.values()):
        record = bound(obj)
        if obj.destroyed or obj.suppressed or not record or record['owner'] != actor.entity_id or not record.get('turn_end'):
            continue
        source = record['source']
        origin = {'id': obj.object_id, 'position': obj.position.model_dump(), 'fixed': 1}
        with activate(engine, actor, source, origin):
            target = next((t for t in engine.state.actors.values() if t.active and relation(engine, actor, t) == ENEMY
                           and engine._distance_actor_to_cell(t, obj.position) <= 5), None)
            if target:
                ctx = Context(engine, actor, engine.action_catalog[source], engine._active_intent,
                              {'numbers': record['numbers'], 'source': source}, [target], target)
                run_effects(ctx, record['turn_end'])
