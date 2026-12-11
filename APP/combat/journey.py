"""Persisted, elapsed-time travel outside combat.

Consumers: CombatService and travel ability plug-ins. Journey state is separate
from combat rounds. A scene supplies its base pace and mapped travel obstacles.
Commands use optimistic revisions plus a file lock and atomic replace. No command
can reset a spent ability by reopening the same journey.
"""
from __future__ import annotations

import copy
import fcntl
import hashlib
import json
import os
import re
import secrets
import threading
from fractions import Fraction
from contextlib import contextmanager
from pathlib import Path

from .ability_scores import ability_modifiers as ability_modifiers
from .gate2_grid import SquareGrid
from .gate2_runtime_models import Position
from .maximum_hp import reconcile_equipment_hp


def require(ok, message):
    if not ok:
        raise ValueError(message)


def integer(value, minimum=0):
    return type(value) is int and value >= minimum


def state_digest(state):
    """Canonical primitive-state digest for native journey command replay."""
    return hashlib.sha256(json.dumps(state, sort_keys=True, separators=(',', ':'),
                                     ensure_ascii=False).encode('utf-8')).hexdigest()


def validate_source_states(value, depth=0):
    """Public source-state persistence boundary; only JSON primitives and containers."""
    require(depth <= 64, 'Source continuation state is nested too deeply.')
    if value is None or type(value) in (str, int, bool):
        return
    if isinstance(value, list):
        for item in value:
            validate_source_states(item, depth + 1)
        return
    require(isinstance(value, dict) and all(type(k) is str for k in value),
            'Source continuation state uses only string keys and JSON values (null, true/false, integers, strings, lists and documents).')
    for item in value.values():
        validate_source_states(item, depth + 1)


TRAVEL_KINDS = ('cliff', 'river', 'forest', 'broken_terrain', 'water', 'vertical_surface', 'burrowable')

# A printed once-per-Long-Rest limit, either word order ("once per creature per long rest" /
# "once per long rest per creature"), read from a compiled action's typed use_limit.
_ONCE_PER_LONG_REST = re.compile(r'\bonce per (?:(?:target|creature) per )?long rest\b'
                                 r'|\bonce per long rest per (?:target|creature)\b', re.I)


def normalize_travel_regions(regions, width, height):
    """Authored travel facts, never inferred from decorative artwork.

    Consumers: TabletopMapStore and JourneyStore. Missing data is neutral.
    Cells use map coordinates, altitude bounds use whole five-foot steps.
    movement_cost is the scene's ordinary travel surcharge; requires_support
    distinguishes a water/vertical route from terrain merely slowing a walk.
    """
    require(isinstance(regions, list), 'Travel regions must be a list.')
    result = []
    for row in regions:
        require(isinstance(row, dict) and row.get('kind') in TRAVEL_KINDS, 'Choose a known travel terrain kind.')
        require(set(row) <= {'kind', 'cells', 'movement_cost', 'ordinary', 'requires_support', 'min_z', 'max_z'}, 'Unknown travel terrain field.')
        cells = row.get('cells')
        require(isinstance(cells, list) and cells, 'A travel region needs mapped cells.')
        for cell in cells:
            require(isinstance(cell, list) and len(cell) == 2
                    and integer(cell[0]) and integer(cell[1])
                    and cell[0] < width and cell[1] < height, 'Travel terrain must stay on the map.')
        cost = row.get('movement_cost', 1)
        low, high = row.get('min_z', 0), row.get('max_z', 0)
        ordinary, support = row.get('ordinary', True), row.get('requires_support', False)
        require(integer(cost, 1) and integer(low) and integer(high, low)
                and type(ordinary) in (bool, int) and ordinary in (0, 1)
                and type(support) in (bool, int) and support in (0, 1), 'Travel terrain costs/bounds must be whole numbers and flags must be booleans.')
        result.append({'kind': row['kind'], 'cells': [list(c) for c in sorted({tuple(c) for c in cells})],
                       'movement_cost': cost, 'ordinary': int(ordinary), 'requires_support': int(support),
                       'min_z': low, 'max_z': high})
    return result


# Table-owner (GM) commands are journaled under this id; no actor can use it.
GM_ID = 'table_owner'
class JourneySession:
    """One cold-loadable scene session; all clocks and balances are integers."""

    def __init__(self, state, *, encounter_loader=None):
        self.state = state
        self.grid = SquareGrid(state['battlefield'])
        self.encounter_loader = encounter_loader

    def properties(self, actor_id):
        result = {}
        reply = pending_display(self, actor_id)
        if reply:
            result.update(reply)
        return result

    def spend_resource(self, actor_id, resource, amount, source):
        """Spend a journey resource through the one native seam; never negative."""
        actor = self.state['actors'][actor_id]
        require(integer(amount, 1) and resource in actor['resources'] and actor['resources'][resource] >= amount,
                'Not enough resource for this journey action.')
        before = actor['resources'][resource]
        actor['resources'][resource] = before - amount
        stamina_to_zero(self, actor_id, resource, before, before - amount, source)

    def pending_decision(self):
        """True while any creature owes a player decision (checks, choices, prompts)."""
        return any(block_auto(self, aid) is True for aid in self.state['actors'])

    def gm(self, kind, payload):
        """Table-owner journal commands: committed world facts. Scene endings go only through end_scene."""
        from .journey_replay import world
        require(isinstance(payload, dict), 'Choose structured table-owner input.')
        if kind == 'world_fact':
            world(self, payload)
        else:
            require(False, 'That table-owner action is not available.')

    def movement_projection(self):
        """Read current sourced movement capabilities with the native engine.

        The projection has no store, controller transport or model client. It
        reconstructs source bundles and durable encounter facts exactly as
        journey_start_combat does; it cannot spend journey resources or time.
        Cache only identical inputs within this cold session, never on disk.
        """
        actors = self.state['actors']
        key = json.dumps([{k: a.get(k) for k in ('resources', 'position',
                          'incapacitated', 'exhaustion', 'encounter_snapshot')}
                          for a in actors.values()], sort_keys=True)
        if getattr(self, '_movement_projection_key', None) != key:
            from .gate4_engine import Gate4ControllerEngine
            from .canonical import canonical_sha256
            bundles = []
            for aid, actor in actors.items():
                bundle = copy.deepcopy(actor['bundle'])
                for pool in bundle['actor_template']['resources']:
                    pool['initial'] = actor['resources'].get(pool['resource_id'], pool['initial'])
                bundle['journey_setup'] = {'incapacitated': actor['incapacitated'],
                                           'exhaustion': actor['exhaustion']}
                if 'encounter_snapshot' in actor:
                    bundle['journey_setup']['encounter_snapshot'] = actor['encounter_snapshot']
                bundle.pop('bundle_sha256', None)
                bundle['bundle_sha256'] = canonical_sha256(bundle)
                bundles.append(bundle)
            self._movement_projection = Gate4ControllerEngine(Path(__file__).resolve().parents[1],
                match_seed='journey-movement', typed_bundles=tuple(bundles),
                battlefield=self.state['battlefield'],
                roster_setup={'primary_actor_ids': list(actors),
                    'team_by_actor': {b['actor_id']: b['actor_template']['team_id'] for b in bundles},
                    'starting_positions': {aid: a['position'] for aid, a in actors.items()}})
            self._movement_projection_key = key
        return self._movement_projection

    def movement_speed(self, aid, mode='walk'):
        """The public combat Speed query, with journey's current Focus/state."""
        from .movement_speeds import speed
        engine = self.movement_projection()
        return speed(engine, engine.state.actors[aid], mode)

    def emit(self, kind, actor_id, **data):
        self.state['events'].append({'kind': kind, 'actor_id': actor_id,
                                     'seconds': self.state['seconds'], **data})

    def ability_modifier(self, actor_id, ability):
        """Read an ordinary check modifier from the actor's current compiled build."""
        numbers = self.state['actors'][actor_id]['bundle'].get('actor_numbers', {})
        return numbers.get('ability_mods', {}).get(ability, 0)

    def clock(self):
        """Exact elapsed seconds, persisted as integer numerator/denominator."""
        return Fraction(self.state['seconds']) + Fraction(self.state.get('subsecond_num', 0), self.state.get('subsecond_den', 1))

    def tick(self, seconds):
        require((integer(seconds) or isinstance(seconds, Fraction)) and seconds >= 0,
                'Elapsed time must be nonnegative.')
        now = self.clock() + seconds
        self.state['seconds'] = now.numerator // now.denominator
        fraction = now - self.state['seconds']
        self.state['subsecond_num'], self.state['subsecond_den'] = fraction.numerator, fraction.denominator

    def complete_long_rest(self, actor_id, seconds, text):
        """A completed Long Rest of ``seconds``: the ordinary eight hours, or a plug-in's shorter rest (Ascetic Body's four hours
        of meditation). Both share this one path, so no variant skips the rest bookkeeping."""
        actor = self.state['actors'][actor_id]
        self.tick(seconds)
        actor['long_rests'] += 1
        self._recover_long_rest_uses(actor_id)
        self.emit('LONG_REST', actor_id, text=text)

    def _recover_long_rest_uses(self, actor_id):
        """Restore this creature's once-per-Long-Rest use counters to their compiled maximum.

        A fight-limited ability's ``resource:uses.*`` counter is carried between
        encounters as a spent balance, so only a real Long Rest brings a printed
        "once per Long Rest" use back; scene/day limits keep their spent balance.
        The limit is read from the compiled action's typed use_limit (structured
        authority data), not printed rules text, so the check works on scrambled
        public copies too. No other pool (CP, Focus, HP) is touched.
        """
        actor = self.state['actors'][actor_id]
        bundle = actor.get('bundle') or {}
        pools = {row['resource_id']: row for row in
                 (bundle.get('actor_template') or {}).get('resources') or []}
        targets = {}
        for action in bundle.get('action_catalog') or []:
            typed = ((action.get('parameters') or {}).get('typed') or {})
            source = typed.get('source') or typed.get('option_of')
            if not source:
                continue
            use_limit = str(typed.get('use_limit') or '').lower().removeprefix('text:').replace('_', ' ')
            if not _ONCE_PER_LONG_REST.search(use_limit):
                continue
            for cost in action.get('costs') or []:
                if len(cost) == 2 and str(cost[0]).startswith('resource:uses.') and int(cost[1]) == 1:
                    targets[(str(source), str(cost[0]))] = str(action.get('display_name') or source)
        for (source, pool), name in sorted(targets.items()):
            if pool not in pools or pool not in actor['resources']:
                continue
            maximum = int(pools[pool]['maximum'])
            if actor['resources'][pool] >= maximum:
                continue
            actor['resources'][pool] = maximum
            self.emit('LONG_REST_USE_RECOVERED', actor_id, source=source, resource=pool,
                      text=f"{name} is available again after your Long Rest.")

    def menu(self, actor_id):
        require(actor_id in self.state['actors'], 'Choose a creature in this journey.')
        actor = self.state['actors'][actor_id]
        # The order these menus always appeared in: the material ledger and journey
        # rolls are loaded by the modules that use them, ahead of their own names.
        menu_options = [row for reply in (material_options(self, actor_id), activity_options(self, actor_id),
                                     roll_options(self, actor_id), check_options(self, actor_id),
                                     check_choices(self, actor_id), requested_checks(self, actor_id))
                   for row in (reply or [])]
        if actor.get('pending_roll'):
            # An open after-roll window (combat/journey.py): the roll is decided before anything else.
            menu_options = [row for row in menu_options if row['kind'] == 'roll_decide']
            return {'revision': self.state['revision'], 'actor_id': actor_id, 'seconds': self.state['seconds'],
                    'phase': self.state['phase'], 'options': menu_options, 'properties': self.properties(actor_id),
                    'resources': copy.deepcopy(actor['resources'])}
        from .map_actions import options as map_options
        menu_options.extend(map_options(self, actor_id))
        if self.state['phase'] == 'travel' and not actor['incapacitated'] and not actor.get('carried_by'):
            from .movement_speeds import MODES
            for cell in self.adjacent(actor_id):
                for mode in MODES:
                    if mode != 'walk' and not self.movement_speed(actor_id, mode):
                        continue
                    try:
                        self.step_profile(actor_id, Position.model_validate(actor['position']),
                                          Position.model_validate(cell), mode=mode)
                    except ValueError:
                        continue
                    menu_options.append({'id': 'move:' + ','.join(str(cell.get(k, 0)) for k in ('x', 'y', 'z'))
                                              + (':' + mode if mode != 'walk' else ''),
                                    'kind': 'move', 'payload': {'path': [cell], **({'mode': mode} if mode != 'walk' else {})},
                                    'label': f"{actor['name']}: {mode} to square ({cell['x']}, {cell['y']}), {cell.get('z', 0) * 5} feet high; uses travel time at your current Speed."})
        return {'revision': self.state['revision'], 'actor_id': actor_id,
                'seconds': self.state['seconds'], 'phase': self.state['phase'],
                'options': menu_options, 'properties': self.properties(actor_id),
                'resources': copy.deepcopy(actor['resources'])}

    def adjacent(self, aid):
        old = Position.model_validate(self.state['actors'][aid]['position'])
        for dz in (-1, 0, 1):
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    if (dx or dy or dz) and old.z + dz >= 0 and self.grid.in_bounds((old.x + dx, old.y + dy)):
                        cell = {'x': old.x + dx, 'y': old.y + dy}
                        if old.z + dz:
                            cell['z'] = old.z + dz
                        yield cell

    def near_visible(self, aid, target_id):
        if target_id == aid or target_id not in self.state['actors']:
            return False
        old = Position.model_validate(self.state['actors'][aid]['position'])
        target = Position.model_validate(self.state['actors'][target_id]['position'])
        return (self.grid.distance_cells(old, target) <= 1
                and self.grid.line_of_sight(old, target)
                and self.grid.line_of_physical_transmission(old, target))

    def regions(self, cell):
        return [row for row in self.state['battlefield'].get('travel_regions', ())
                if [cell.x, cell.y] in row['cells'] and row['min_z'] <= cell.z <= row['max_z']]

    def step_profile(self, aid, old, nxt, *, occupied=True, mode='walk'):
        actor = self.state['actors'][aid]
        require(self.grid.distance_cells(old, nxt) == 1, 'Each route step must reach an adjacent square.')
        require(self.grid.in_bounds((nxt.x, nxt.y)), 'The route must stay on this map.')
        require(not self.grid.terrain_at(nxt, 'BLOCKED'), 'A solid wall blocks this route.')
        require(self.grid.line_of_physical_transmission(old, nxt), 'A solid obstacle blocks that step.')
        # Combat flight and climbing refuse to cross a sealed roof slab
        # (volume_step_legal -> roof_step_blocked). Mapped steps use the same
        # grid query so travel cannot rise through a ceiling combat closes.
        require(not self.grid.roof_step_blocked(old, nxt), 'A roof slab blocks that step.')
        if actor['control_mode'] == 'LOCAL_AUTO':
            require(self.grid.line_of_sight(old, nxt), 'Automatic travel uses only visible squares.')
        if old.z == nxt.z:
            require(self.grid.step_legal(old, nxt), 'A wall or blocked corner prevents that route.')
        if occupied:
            require(not any(other_id != aid and not other.get('carried_by')
                            and other['position'] == nxt.model_dump(mode='json')
                            for other_id, other in self.state['actors'].items()), 'Another creature occupies that square.')
        rows = self.regions(nxt)
        allowed = set()
        if mode != 'walk':
            from .movement_speeds import MODES, terrain_supports, step_restriction
            require(mode in MODES and self.movement_speed(aid, mode) > 0,
                    'This creature does not have that movement Speed.')
            # Mapped travel shares the same live capability restrictions that
            # combat enforces per step: physical climbing still needs a free
            # grip, and restricted altitude gain is restricted off a fight
            # too. Journey terrain pricing and elapsed time stay below.
            engine = self.movement_projection()
            restriction = step_restriction(engine, engine.state.actors[aid], mode,
                                           ascending=nxt.z > old.z)
            require(restriction is None, restriction)
            if mode in ('swim', 'burrow'):
                require(terrain_supports(self.state['battlefield'], nxt, mode),
                        'This movement needs mapped water or burrowable ground.')
                allowed.add('water' if mode == 'swim' else 'burrowable')
            elif mode == 'climb':
                allowed.update(('vertical_surface', 'cliff'))
            elif mode == 'fly':
                allowed.update(TRAVEL_KINDS)
        require(all(not row['requires_support'] or row['kind'] in allowed for row in rows), 'This terrain requires a travel capability this creature does not have.')
        require(mode == 'fly' or nxt.z == 0 or self.grid.roof_supported(nxt)
                or any(row['kind'] in ('vertical_surface', 'cliff') and row['kind'] in allowed for row in rows),
                'There is no supporting surface at that altitude.')
        require(mode == 'fly' or old.z == nxt.z or any(row['kind'] in ('vertical_surface', 'cliff')
                                     and row['kind'] in allowed for row in rows), 'This route needs a mapped vertical travel surface.')
        from .motion import terrain_cost
        cost = max([terrain_cost(self.grid, (nxt.x, nxt.y)),
                    *(row['movement_cost'] for row in rows)])
        if self._named_difficult(nxt):
            # Named map ground that is difficult for everyone (loose rubble,
            # terrain.json difficult "all") costs the ordinary difficult price.
            cost = max(cost, 2)
        return cost

    def _named_difficult(self, cell):
        from .zones import terrain_rules
        terrains = terrain_rules().get('terrains', {})
        return any([cell.x, cell.y] in row['cells']
                   and (terrains.get(row.get('terrain')) or {}).get('difficult') == 'all'
                   for row in self.state['battlefield'].get('map_terrain', ()))

    def command(self, actor_id, kind, payload):
        require(isinstance(actor_id, str) and isinstance(kind, str) and isinstance(payload, dict), 'Choose a creature, action and structured parameters.')
        require(actor_id in self.state['actors'], 'Choose a creature in this journey.')
        require(not self.state['actors'][actor_id].get('pending_roll') or kind == 'roll_decide',
                'Decide your open roll before doing anything else.')
        if kind in ('finish', 'enter_combat'):
            require(not any(actor.get('pending_roll') for actor in self.state['actors'].values()),
                    'Decide all open rolls before ending travel or entering combat.')
        # Strict pre-mutation checks: activities may cancel themselves before any command.
        activity_interrupt(self, actor_id, kind, payload)
        pending_check(self, actor_id, kind, payload)
        if kind == 'finish':
            require(not payload and (self.state['phase'] == 'travel' or
                    (self.state['phase'] == 'combat' and not self.state.get('match_id'))),
                    'Resume the completed bound fight before finishing this journey.')
            require(not self.pending_decision(), 'Resolve the pending player decision before finishing this journey.')
            self.state['phase'] = 'finished'
            self.state.pop('carry_request', None)
            for creature in self.state['actors'].values():
                creature.pop('carried_by', None)
            self.emit('JOURNEY_FINISHED', actor_id, text='Journey finished; its creatures may begin another journey.')
            return
        require(self.state['phase'] == 'travel', 'This journey has already entered combat.')
        actor = self.state['actors'][actor_id]
        from .map_actions import command as map_command
        if map_command(self, actor_id, kind, payload):
            return
        if kind == 'wait':
            require(set(payload) == {'seconds'} and integer(payload['seconds']), 'Choose whole seconds to wait.')
            self.tick(payload['seconds'])
        elif kind == 'long_rest':
            require(not payload, 'Long Rest takes eight hours; it has no instant shortcut.')
            require(not actor['incapacitated'], 'An incapacitated creature cannot start this rest.')
            self.complete_long_rest(actor_id, 28800, f"{actor['name']} finishes an eight-hour Long Rest.")
        elif kind == 'short_rest':
            # The Short Rest boundary for rest-scoped effects (UNTIL_SHORT_REST). A saved fight carries them
            # in its encounter snapshot; the rest is the only point they can end outside a live engine.
            require(not payload, 'Short Rest takes one hour; it has no instant shortcut.')
            require(not actor['incapacitated'], 'An incapacitated creature cannot start this rest.')
            self.tick(3600)
            actor['short_rests'] = actor.get('short_rests', 0) + 1
            end_rest_scoped_conditions(self, actor_id)
            self.emit('SHORT_REST', actor_id, text=f"{actor['name']} finishes a one-hour Short Rest.")
        elif kind == 'incapacitated':
            require(set(payload) == {'value'} and type(payload['value']) is bool, 'Choose the incapacitated state.')
            require(payload['value'] or not encounter_incapacitated(actor.get('encounter_snapshot')),
                    f"{actor['name']} is still incapacitated by their saved encounter HP or conditions. "
                    'Resolve that health or condition in combat before clearing travel incapacitation; '
                    'this action does not heal or remove conditions.')
            actor['incapacitated'] = int(payload['value'])
        elif kind == 'travel_exhaustion':
            require(set(payload) in ({'levels', 'ordinary'}, {'levels', 'ordinary', 'cause'}) and integer(payload['levels'], 1)
                    and type(payload['ordinary']) is bool
                    and ('cause' not in payload or isinstance(payload['cause'], str) and payload['cause']),
                    'Record a sourced travel exhaustion exposure.')
            ignored = (payload['ordinary'] and payload.get('cause') in
                       self.properties(actor_id).get('ignore_travel_exhaustion_causes', ())) or (
                       payload['ordinary'] and 'cause' not in payload and self.properties(actor_id).get('ignore_ordinary_travel_exhaustion'))
            if not ignored:
                from .typed_executor import MAX_LEVEL
                require(actor['exhaustion'] + payload['levels'] < MAX_LEVEL,
                        'Six levels of Exhaustion kill a creature. Resolve this lethal exposure '
                        'in combat before continuing the journey; no exposure has been saved.')
                actor['exhaustion'] += payload['levels']
            applied = 0 if ignored else payload['levels']
            self.emit('TRAVEL_EXHAUSTION', actor_id, levels=applied, ordinary=int(payload['ordinary']))
        elif kind == 'enter_combat':
            require(not payload, 'Combat entry takes no travel parameters.')
            require(not self.pending_decision(), 'Resolve the pending player decision before entering combat.')
            self.state['phase'] = 'combat'
            self.emit('ENTER_COMBAT', actor_id)
        elif kind == 'move':
            self.move(actor_id, payload)
        else:
            from .fact_consent_admission import admission_command
            handled = (admission_command(self, actor_id, kind, payload), collect(self, actor_id, kind, payload),
                       activity_command(self, actor_id, kind, payload), roll_command(self, actor_id, kind, payload),
                       check_command(self, actor_id, kind, payload))
            require(any(reply is True for reply in handled), 'That journey action is not available.')

    def move(self, actor_id, payload):
        require(set(payload) <= {'path', 'mode'} and isinstance(payload.get('path'), list)
                and payload['path'], 'Choose a nonempty route on the map.')
        actor = self.state['actors'][actor_id]
        mode = payload.get('mode', 'walk')
        from .movement_speeds import MODES
        require(mode in MODES, 'Choose a native movement mode; teleportation has no travel Speed.')
        require(not actor['incapacitated'], 'An incapacitated creature cannot travel.')
        require(not actor.get('carried_by'), 'A carried creature must be set down before moving itself.')
        for cell in payload['path']:
            nxt = Position.model_validate(cell)
            old = Position.model_validate(actor['position'])
            self.step_profile(actor_id, old, nxt, mode=mode)
            distance_units = Fraction(self.grid.distance_ft(old, nxt) * 3600)
            started = self.clock()
            while distance_units > 0:
                props = self.properties(actor_id)
                cost = self.step_profile(actor_id, old, nxt, mode=mode)
                carrying = any(other.get('carried_by') == actor_id for other in self.state['actors'].values())
                base = actor['base_pace_ft_hour'] if props.get('carry_without_slowing') or not carrying else actor['loaded_pace_ft_hour']
                pace = base * int(props.get('pace_multiplier', 1))
                # The scene's sourced pace is for its unmodified walking
                # Speed. Scale by the same live Speed combat uses; this adds
                # no invented feet/hour conversion or second talent bonus.
                # A source imported above carrying capacity already has a
                # capped template. Its carrying metadata retains the ordinary
                # unburdened Speed; using the cap as the denominator would
                # cancel the carrying restriction in travel time.
                baseline = (actor['bundle'].get('carrying') or {}).get(
                    'speed_ft', actor['bundle']['actor_template']['speed_ft'])
                governing_mode = ('walk' if mode == 'climb' and old.z == nxt.z
                                  and (nxt.z == 0 or self.grid.roof_supported(nxt)) else mode)
                live = self.movement_speed(actor_id, governing_mode)
                require(baseline > 0 and live > 0, 'This creature has no usable travel Speed.')
                pace = Fraction(pace * live, baseline)
                require(pace > 0, 'This creature cannot travel at a zero pace.')
                seconds = distance_units * cost / pace
                if props.get('expiry_num') is not None:
                    remaining = Fraction(props['expiry_num'], props['expiry_den']) - self.clock()
                    require(remaining > 0, 'The travel benefit has expired; refresh before moving.')
                    seconds = min(seconds, remaining)
                distance_units = max(Fraction(0), distance_units - Fraction(seconds * pace, cost))
                self.tick(seconds)
            duration = self.clock() - started
            seconds = duration.numerator // duration.denominator
            actor['position'] = nxt.model_dump(mode='json')
            for other in self.state['actors'].values():
                if other.get('carried_by') == actor_id:
                    other['position'] = dict(actor['position'])
            self.emit('TRAVEL_STEP', actor_id, position=actor['position'], seconds_taken=seconds,
                      elapsed_num=duration.numerator, elapsed_den=duration.denominator)


def plain_json(value, depth=0):
    """Only values that round-trip exactly into a replay journal: no floats, sets or objects."""
    if depth > 12:
        return False
    if value is None or type(value) in (bool, int, str):
        return True
    if type(value) is list:
        return all(plain_json(item, depth + 1) for item in value)
    if type(value) is dict:
        return all(type(key) is str and plain_json(item, depth + 1) for key, item in value.items())
    return False


_HELD_BY_ROOT = {}
_HELD_GUARD = threading.Lock()


def _held_for(root):
    """One thread-local depth counter per State.json directory, shared by every JourneyStore over it.

    journeys is rebuilt on each access, so a nested save() from a locked() caller is a new instance;
    keying the depth on the file lets that nested call proceed instead of blocking on its own flock.
    """
    key = str(Path(root).resolve())
    with _HELD_GUARD:
        return _HELD_BY_ROOT.setdefault(key, threading.local())


class JourneyStore:
    """Journey registry in one State.json file.

    Every writer (save, update_preparation, and the journey-level locks) runs under
    the single registry lock, because save() rewrites the whole file from its own read.
    """

    def __init__(self, root, *, encounter_loader=None):
        """Optionally load an exclusively owned engine from an immutable saved fight.

        Rest subscribers use this same loader in admission and read-only replay;
        only the journey saves their resulting snapshots and combat event receipts.
        No loader is needed for travel without an encounter snapshot.
        """
        self.root = Path(root)
        self.encounter_loader = encounter_loader
        self._held = _held_for(self.root)

    def actor_preparations(self, actor_id):
        """Durable completed-rest products; pending session plans are excluded."""
        path = self.root / 'State.json'
        if not path.exists():
            return {}
        registry = json.loads(path.read_text())
        return copy.deepcopy(registry.get('actors', {}).get(actor_id, {}).get('rest_preparations', {}))

    def update_preparation(self, actor_id, source_id, product, ancestry=None):
        """Synchronize a committed item's state without creating a product.

        Runs under the registry lock, the same lock every journey save takes, so a
        concurrent save cannot rewrite State.json from a read taken before this write.
        Item providers call this only with committed encounter state. Immutable
        creation identity/ownership/source fields must match an existing product.
        Update live journey snapshots too, so their next save cannot undo it.

        `ancestry` lists the lineages the writer's encounter passed through. Returns False, and
        writes nothing, unless the durable lineage is one of them and the product's state_revision
        advances past the durable one.
        """
        with self.registry_lock():
            path = self.root / 'State.json'
            require(path.exists(), 'A completed rest must create this product first.')
            registry = json.loads(path.read_text())
            actor = registry.get('actors', {}).get(actor_id, {})
            prior = actor.get('rest_preparations', {}).get(source_id)
            require(prior and all(prior.get(k) == product.get(k) for k in
                    ('item_instance_id', 'owner_id', 'source_id', 'source_sha256', 'completed_rest', 'completed_seconds')),
                    'The committed product must retain its completed-rest identity.')
            require(all(type(v) in (int, str) for v in product.values()), 'Product state must contain primitive fields.')
            # Fence against the durable product under this lock: the durable lineage must be one the
            # writer actually descends from, and the revision must advance. A stale parallel encounter
            # that never passed through the durable product is refused whatever its counter.
            if ancestry is not None and (str(prior.get('lineage') or '') not in set(ancestry)
                    or int(product.get('state_revision') or 0) <= int(prior.get('state_revision') or 0)):
                return False
            actor['rest_preparations'][source_id] = copy.deepcopy(product)
            for scene in registry['sessions'].values():
                if actor_id in scene['actors']:
                    scene['actors'][actor_id].setdefault('rest_preparations', {})[source_id] = copy.deepcopy(product)
            temporary = path.with_suffix('.new')
            try:
                with temporary.open('w') as stream:
                    json.dump(registry, stream, ensure_ascii=False, sort_keys=True)
                    stream.flush()
                    os.fsync(stream.fileno())
                os.replace(temporary, path)
            finally:
                temporary.unlink(missing_ok=True)
            return True

    @staticmethod
    def view(state, viewer_id=None):
        """Actor projection; source providers redact their own private inputs.

        Every JourneyStore method that hands session state back to a caller
        returns this projection, never the raw saved session: the saved state
        also holds the replay genesis and command journal.
        """
        from .item_uses import journey_inventory
        out = copy.deepcopy(state)
        replacement = journey_inventory(out, viewer_id)
        if replacement is not None:
            out = replacement
        replacement = project(out, viewer_id)
        if replacement is not None:
            out = replacement
        replacement = roll_view(out, viewer_id)
        if replacement is not None:
            out = replacement
        out.pop('replay_base', None)
        out.pop('command_journal', None)
        return out

    def path(self, journey_id):
        require(isinstance(journey_id, str) and re.fullmatch(r'journey-[0-9a-f]{24}', journey_id), 'Invalid journey id.')
        return self.root / 'State.json'

    @contextmanager
    def locked(self, journey_id):
        """Lock the registry for a journey. The lock is shared by all journeys, since State.json is shared."""
        self.path(journey_id)
        with self.registry_lock():
            yield

    @contextmanager
    def registry_lock(self):
        """The one exclusive lock over State.json, reentrant within the holding thread.

        gate5 takes locked(journey_id) and then calls save(), which takes this lock again;
        the depth count lets that nested call proceed instead of deadlocking on its own flock.
        """
        if getattr(self._held, 'depth', 0):
            self._held.depth += 1
            try:
                yield
            finally:
                self._held.depth -= 1
            return
        self.root.mkdir(parents=True, exist_ok=True)
        with (self.root / 'State.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self._held.depth = 1
            try:
                yield
            finally:
                self._held.depth = 0

    def load(self, journey_id):
        registry = json.loads(self.path(journey_id).read_text())
        require(journey_id in registry['sessions'], 'That journey does not exist.')
        state = registry['sessions'][journey_id]
        # Saves written before a provider's durable actor field existed load with it empty.
        for actor in state['actors'].values():
            actor.setdefault('rest_preparations', {})
        for key in shared():
            if key in registry:
                state[key] = copy.deepcopy(registry[key])
        return JourneySession(state, encounter_loader=self.encounter_loader)

    def registered_actor(self, actor_id):
        """Persisted cross-journey record for one creature (empty when none)."""
        path = self.root / 'State.json'
        if not path.exists():
            return {}
        try:
            registry = json.loads(path.read_text())
        except ValueError:
            raise ValueError('Saved journey data cannot be read safely. Restore a known good copy; nothing was deleted.')
        return copy.deepcopy(registry.get('actors', {}).get(actor_id, {}))

    def journal_started(self, journey_id):
        path = self.path(journey_id)
        return path.exists() and bool(json.loads(path.read_text()).get('replays', {}).get(journey_id))

    def save(self, session, *, command=None, checkpoint=None):
        """Persist the journey under the registry lock, so no product write can interleave."""
        with self.registry_lock():
            self._save_locked(session, command=command, checkpoint=checkpoint)

    def _save_locked(self, session, *, command=None, checkpoint=None):
        path = self.path(session.state['journey_id'])
        registry = json.loads(path.read_text()) if path.exists() else {'sessions': {}, 'actors': {}}
        require(registry['sessions'].get(session.state['journey_id'], {}).get('phase') != 'finished',
                'This journey is finished; continue the newer journey.')
        for jid, prior in registry['sessions'].items():
            require(jid == session.state['journey_id'] or prior['phase'] == 'finished'
                    or not set(session.state['actors']).intersection(prior['actors']),
                    'A creature is already in another active journey; resolve its ownership first.')
        for actor in session.state['actors'].values():
            if 'source_states' in actor:validate_source_states(actor['source_states'])
        journey_id = session.state['journey_id']
        segments = registry.setdefault('replays', {}).setdefault(journey_id, [])
        if command is None:
            # Admission and native encounter transitions are checkpoints.
            # Combat owns the intervening encounter's mechanical journal;
            # map commands replay from each durable travel boundary.
            segments.append({'initial': copy.deepcopy(session.state), 'commands': []})
        else:
            if not segments:
                # Journeys saved before replay journals existed have no admission
                # checkpoint. Their first command under this build starts one from
                # the state just before that command, so they keep accepting moves;
                # replay then covers only commands recorded from here on.
                require(checkpoint is not None, 'This journey has no replay admission checkpoint.')
                segments.append({'initial': copy.deepcopy(checkpoint), 'commands': []})
            segments[-1]['commands'].append({**copy.deepcopy(command),
                                             'state_sha256': state_digest(session.state)})
        registry['sessions'][journey_id] = session.state
        for actor in session.state['actors'].values():
            if 'source_states' in actor:
                validate_source_states(actor['source_states'])
        # Declared shared fields (e.g. material_sources) live at the registry's top level, so every
        # journey and later load sees one copy; a per-session copy would silently go stale.
        for key in shared():
            if key in session.state:
                registry[key] = copy.deepcopy(session.state[key])
        extra = persistent()
        for aid, actor in session.state['actors'].items():
            registry['actors'][aid] = {key: copy.deepcopy(actor[key]) for key in
                                      ('resources', 'long_rests', 'short_rests', 'travel_uses', 'exhaustion',
                                       'incapacitated', 'encounter_snapshot', 'encounter_match_id',
                                       'source_states', *extra)
                                      if key in actor}
        temporary = path.with_suffix('.new')
        try:
            with temporary.open('w') as stream:
                json.dump(registry, stream, ensure_ascii=False, sort_keys=True)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)

    def replay(self, journey_id):
        """Replay committed map intents, without writes or duplicate benefits.

        Consumers: CombatService.journey_replay and native scene acceptance.
        Encounter boundary checkpoints do not certify combat: its own verify
        and mechanical replay remain authoritative for those transitions.
        Missing history fails closed instead of manufacturing a receipt.
        """
        registry = json.loads(self.path(journey_id).read_text())
        segments = registry.get('replays', {}).get(journey_id, [])
        require(bool(segments), 'This journey has no mechanical replay journal.')
        count = 0
        for segment in segments:
            session = JourneySession(copy.deepcopy(segment['initial']), encounter_loader=self.encounter_loader)
            for command in segment['commands']:
                if command['actor_id'] == GM_ID:
                    session.gm(command['kind'], copy.deepcopy(command['payload']))
                else:
                    session.command(command['actor_id'], command['kind'], copy.deepcopy(command['payload']))
                session.state['revision'] += 1
                require(state_digest(session.state) == command['state_sha256'],
                        'Journey replay diverged from its committed map state.')
                count += 1
        digest = state_digest(session.state)
        require(digest == state_digest(registry['sessions'][journey_id]),
                'Journey replay does not match the saved scene.')
        # Combat segments are verified by their own match replay; the travel
        # proof still reports the durable match links from completed resumptions.
        bound_matches = [event['match_id'] for event in registry['sessions'][journey_id].get('events', [])
                         if event.get('kind') == 'TRAVEL_RESUMED' and isinstance(event.get('match_id'), str)]
        return {'status': 'PASS', 'commands': count, 'segments': len(segments), 'state_sha256': digest,
                'previous_segments': len(bound_matches), 'bound_matches': bound_matches}

    def create(self, bundles, battlefield, positions, base_paces, control_modes=None, loaded_paces=None, *, recompile=None, source_sheets=None, compile_source_sheet=None):
        """Open one journey, carrying each creature's continuation with it.

        ``recompile``: the caller's compiler for carried-over creatures
        (Consumers: CombatService.create_journey). It receives the session and
        returns {actor_id: bundle} for creatures whose persisted acquisition
        changes their compiled build, so opening the next journey applies what
        the creature actually learned instead of the installed build alone.
        Creatures it omits keep their freshly compiled bundle.
        ``source_sheets``/``compile_source_sheet``: an alternate submission of
        installed source sheets and their owner-aware compiler; the compiler is
        required when sheets are given. No sheet overlay changes them, so
        installed bundles stand.
        Every creature's equipment HP is reconciled before the replay checkpoint.
        """
        require(bundles and len({b['actor_id'] for b in bundles}) == len(bundles), 'Choose distinct journey creatures.')
        grid = SquareGrid(battlefield)
        battlefield = copy.deepcopy(battlefield)
        battlefield['travel_regions'] = normalize_travel_regions(battlefield.get('travel_regions', []), grid.width, grid.height)
        actors = {}
        for bundle in bundles:
            aid = bundle['actor_id']
            template = bundle['actor_template']
            pos = Position.model_validate(positions[aid])
            require(pos.z == 0 and grid.placement_legal(pos, occupied_cells=set()), 'Choose an open starting square.')
            require(integer(base_paces[aid], 1), 'Supply a positive whole-foot base overland pace per hour.')
            loaded = (loaded_paces or {}).get(aid, base_paces[aid])
            require(integer(loaded, 1), 'Supply a positive sourced loaded travel pace.')
            mode = (control_modes or {}).get(aid, 'MANUAL')
            require(mode in ('MANUAL', 'LOCAL_AUTO'), 'Choose Manual or local automatic travel control.')
            actors[aid] = {'bundle': copy.deepcopy(bundle), 'name': template['display_name'],
                           'position': pos.model_dump(mode='json'), 'base_pace_ft_hour': base_paces[aid],
                           'loaded_pace_ft_hour': loaded, 'size': template.get('size_category', 'Medium'),
                           'resources': {r['resource_id']: r['initial'] for r in template['resources']},
                           'control_mode': mode, 'incapacitated': 0, 'exhaustion': 0,
                           'long_rests': 0, 'short_rests': 0, 'travel_effects': {}, 'travel_uses': {},
                           'rest_preparations': {}}
        require(len({json.dumps(a['position'], sort_keys=True) for a in actors.values()}) == len(actors), 'Starting squares must be distinct.')
        journey_id = 'journey-' + secrets.token_hex(12)
        session = JourneySession({'schema': 'TianxiaJourney.v1', 'journey_id': journey_id,
                                  'revision': 0, 'seconds': 0, 'phase': 'travel',
                                  'scene_id': journey_id + ':scene:0', 'scene_number': 0,
                                  'battlefield': copy.deepcopy(battlefield), 'actors': actors, 'events': []},
                                 encounter_loader=self.encounter_loader)
        with self.locked(journey_id):
            path = self.path(journey_id)
            registry = json.loads(path.read_text()) if path.exists() else {'sessions': {}, 'actors': {}}
            for key in shared():
                if key in registry:
                    session.state[key] = copy.deepcopy(registry[key])
            for prior in registry['sessions'].values():
                require(prior['phase'] == 'finished' or not set(actors).intersection(prior['actors']),
                        'A creature is already in an active journey; continue that session.')
            # Permanent source state (learning, ritual, duty ledgers) and the rest of a
            # creature's durable record survive across journeys. A creature with no
            # registered state keeps no source_states key at all: providers create
            # their own ledger when they first record something.
            for aid, actor in actors.items():
                actor.update(copy.deepcopy(registry['actors'].get(aid, {})))
            if source_sheets:
                require(callable(compile_source_sheet), 'Source sheets require the owner-aware compiler.')
            for aid, bundle in (recompile(session) if recompile is not None else {}).items():
                require(aid in actors, 'A continuation bundle must name a creature in this journey.')
                actor = actors[aid]
                actor['bundle'] = copy.deepcopy(bundle)
                # Same balance rule as a native acquisition: the carried build
                # re-publishes its resource pools, and the creature keeps what
                # it actually spent, never above a compiled maximum.
                actor['resources'] = {pool['resource_id']: min(pool['maximum'], actor['resources'].get(pool['resource_id'], pool['initial']))
                                      for pool in bundle['actor_template']['resources']}
            for actor in actors.values():
                reconcile_equipment_hp(actor)
            # The replay genesis is the fully initialized scene, so replay
            # starts from the same state the first command sees.
            session.state['replay_base'] = copy.deepcopy(session.state)
            session.state['command_journal'] = []
            self.save(session)
        return self.view(session.state)

    def act(self, journey_id, revision, actor_id, kind, payload=None):
        with self.locked(journey_id):
            session = self.load(journey_id)
            require(type(revision) is int and revision == session.state['revision'], 'The journey changed; refresh before acting.')
            payload = {} if payload is None else payload
            require(isinstance(payload, dict) and plain_json(payload) and len(json.dumps(payload, sort_keys=True)) <= 4096,
                    'Journey commands take plain whole-number, text, true/false or list/object parameters within 4 KB.')
            # Only a journey without a replay journal needs its pre-command state.
            before = copy.deepcopy(session.state) if not self.journal_started(journey_id) else None
            session.command(actor_id, kind, payload)
            session.state['revision'] += 1
            self.save(session, command={'actor_id': actor_id, 'kind': kind, 'payload': payload}, checkpoint=before)
            # Same projection as journey_state/journey_resume: never the raw session
            # (replay genesis, command journal, GM material sources, other seats' inputs).
            return self.view(session.state, actor_id)

    def admit(self, journey_id, revision, actor_id, kind, payload, *, gm=False, reason=''):
        """GM-authorized typed scene fact, revision-bound and saved as a replay checkpoint.

        Consumers: CombatService.journey_admit (the only entry point; the HTTP
        surface does not expose it, because this local API has no GM sign-in).
        The journey roll and material ledger admitters each check the fact; a
        fact none of them accepts is refused and nothing is written.
        """
        require(gm is True, 'Only the GM can admit a journey fact.')
        require(isinstance(reason, str) and reason.strip() and len(reason) <= 1000,
                'Give the source of this fact in up to 1000 characters.')
        with self.locked(journey_id):
            session = self.load(journey_id)
            require(type(revision) is int and revision == session.state['revision'], 'The journey changed; refresh before acting.')
            require(isinstance(actor_id, str) and actor_id in session.state['actors'], 'Choose a creature in this journey.')
            require(isinstance(kind, str) and isinstance(payload, dict), 'Choose a fact kind and structured parameters.')
            require(isinstance(payload, dict) and plain_json(payload) and len(json.dumps(payload, sort_keys=True)) <= 4096,
                    'Journey facts take plain whole-number, text, true/false or list/object parameters within 4 KB.')
            fact, source = copy.deepcopy(payload), reason.strip()
            handled = (admit(session, actor_id, kind, fact, source),
                       admit_task(session, actor_id, kind, fact, source),
                       admit_cancel(session, actor_id, kind, fact, source))
            require(any(reply is True for reply in handled), 'That journey fact is not available.')
            session.state['revision'] += 1
            self.save(session)
            return self.view(session.state)

    def acquire(self, journey_id, revision, actor_id, source, payload, owner_sheet, *, compile_owner_actor):
        """Native source acquisition: the request is validated, then refused.

        No source provider exists to validate costs and answer, so nothing is
        compiled, installed or saved.
        """
        with self.locked(journey_id):
            session = self.load(journey_id)
            require(type(revision) is int and revision == session.state['revision'], 'The journey changed; refresh before acquiring a source.')
            require(session.state['phase'] == 'travel', 'Resume the completed encounter before acquiring a source.')
            require(actor_id in session.state['actors'], 'That creature is not part of this journey.')
            require(type(source) is str and bool(source.strip()), 'Name the source to acquire.')
            require(isinstance(payload, dict) and plain_json(payload) and len(json.dumps(payload, sort_keys=True)) <= 4096,
                    'Source acquisition parameters are plain whole-number, text, true/false or list/object values within 4 KB.')
            require(False, 'Exactly one source provider must answer this acquisition.')

    def end_scene(self, journey_id, revision, reason):
        """Table-owner declaration that this meaningful situation ended.

        Only this durable declaration opens a new scene: a rest, an encounter
        roll or a repeated command keeps the current `scene_id` and every
        allowance it consumed.
        """

        with self.locked(journey_id):
            session = self.load(journey_id)
            require(type(revision) is int and revision == session.state['revision'],
                    'The journey changed; refresh before ending its scene.')
            require(session.state['phase'] == 'travel', 'Resume the completed encounter before ending the scene.')
            require(type(reason) is str and bool(reason.strip()) and len(reason) <= 2000,
                    'Give the table owner\u2019s reason this meaningful situation ended.')

            previous = session.state.get('scene_id', session.state['journey_id'])
            from .fact_consent_admission import declare_world
            subject = next(iter(session.state['actors']))
            receipt = declare_world(session, {'source': 'system:journey.scene', 'subject': subject, 'kind': 'scene_end',
                'scope': previous + ':' + str(revision), 'value': reason.strip(), 'expires_at': int(session.clock()) + 1,
                'readers': list(session.state['actors'])})
            number = int(session.state.get('scene_number', 0)) + 1
            current = session.state['journey_id'] + ':scene:' + str(number)
            session.state['scene_id'] = current
            session.state['scene_number'] = number
            session.emit('SCENE_ENDED', next(iter(session.state['actors'])), authority='table_owner',
                         previous_scene=previous, next_scene=current, reason=reason.strip(), declaration_receipt=receipt)
            session.state['revision'] += 1
            self.save(session)
            return self.view(session.state)

    def record_world_fact(self, journey_id, revision, payload):
        """Trusted table-owner input, separate from every creature command.

        The one world-fact path. The commit itself is JourneySession.gm, so this
        service call and a cold replay run the same code, and it dispatches the
        documented journey_world_fact_committed notification that effect
        consumers read. The command is journaled under GM_ID, so a replay
        reproduces the fact instead of finding a bare checkpoint.
        """
        with self.locked(journey_id):
            session = self.load(journey_id)
            require(type(revision) is int and revision == session.state['revision'],
                    'The journey changed; refresh before recording a world fact.')
            require(session.state['phase'] == 'travel',
                    'Resume the completed encounter before recording a world fact.')
            before = copy.deepcopy(session.state) if not self.journal_started(journey_id) else None
            session.gm('world_fact', copy.deepcopy(payload))
            session.state['revision'] += 1
            self.save(session, command={'actor_id': GM_ID, 'kind': 'world_fact',
                                        'payload': copy.deepcopy(payload)}, checkpoint=before)
            # The caller compares this reply with journey_state (the same
            # projection), so return the view rather than the stored state
            # that still carries replay_base and the command journal.
            return self.view(session.state)


# Typed GM-origin outside-combat afflictions, shared by rest consumers.
#
# A declaration describes an actual external effect. The native world-owner path
# commits it; creature commands cannot impersonate this producer. Names never
# infer severity. Mechanical encounter effects retain their native save metadata.
from copy import deepcopy
import json

SOURCE = 'journey:external_effect'
KEY = 'journey:effects'
CATEGORIES = ('frightened', 'ordinary_nightmare', 'minor_sleep_disturbance', 'minor_mental_stress', 'other')


def schema(session, source, subject, kind):
    if source == SOURCE and kind in ('effect','classification'):
        return {'value_type':'document', 'authority':'table_owner', 'maximum_seconds':31536000,
                'description':'Actual externally sourced affliction with explicit severity and original saving throw.'}


def produce(session, receipt):
    if receipt['source'] != SOURCE:return
    row = receipt['value']
    if receipt['kind']=='classification':
        require(set(row)=={'effect_id','minor_category','evidence'} and row['minor_category'] in ('','ordinary_nightmare','minor_sleep_disturbance','minor_mental_stress')
                and type(row['evidence']) is str and bool(row['evidence'].strip()), 'Classify an actual effect with explicit ordinary/minor evidence.')
        stored=effects(session,receipt['subject'])
        require(row['effect_id'] in stored,'Classification needs an actual active effect identity.')
        stored[row['effect_id']]['minor_category']=row['minor_category']
        stored[row['effect_id']]['classification_receipt']=receipt['receipt_id']
        session.emit('EXTERNAL_EFFECT_CLASSIFIED',receipt['subject'],effect_id=row['effect_id'],receipt_id=receipt['receipt_id'])
        return
    if receipt['kind']!='effect':return
    require({'id','label','category','source','save_ability','save_dc'} <= set(row)
            <= {'id','label','category','source','save_ability','save_dc','source_actor_id'}
            and type(row.get('source_actor_id','')) is str
            and all(type(row[k]) is str and row[k].strip() for k in ('id','label','source'))
            and row['category'] in CATEGORIES and row['save_ability'] in ('','STR','DEX','CON','INT','WIS','CHA')
            and integer(row['save_dc']), 'Supply an actual named effect, explicit category and original saving throw.')
    require(row['category'] != 'frightened' or row['save_ability'] and integer(row['save_dc'],1), 'Frightened repeat requires its original saving throw.')
    stored = session.state['actors'][receipt['subject']].setdefault('source_states',{}).setdefault(KEY,{})
    require(row['id'] not in stored, 'An active effect identity cannot be overwritten.')
    stored[row['id']] = {**deepcopy(row), 'receipt':receipt['receipt_id']}
    session.emit('EXTERNAL_EFFECT_APPLIED', receipt['subject'], effect_id=row['id'], source=row['source'])


def effects(session, aid):
    return session.state['actors'][aid].get('source_states',{}).get(KEY,{})


def end(session, aid, effect_id, source):
    require(effect_id in effects(session, aid), 'Choose an active effect.')
    del effects(session, aid)[effect_id]
    # Encounter snapshots remain the native source of imported afflictions.
    snapshot = session.state['actors'][aid].get('encounter_snapshot',{})
    for iid, encoded in list(snapshot.get('conditions',{}).items()):
        row=json.loads(encoded)
        if iid==effect_id or row.get('data',{}).get('journey_effect_id')==effect_id:
            del snapshot['conditions'][iid]
    session.emit('JOURNEY_EFFECT_ENDED', aid, effect_id=effect_id, source=source)


def export(bundle, session, aid):
    if not effects(session,aid): return None
    bundle = deepcopy(bundle); bundle['journey_external_effects'] = deepcopy(effects(session,aid))
    return bundle


def setup(engine):
    for bundle in engine.typed_bundle_documents:
        actor = engine.state.actors.get(bundle['actor_id'])
        if actor is None: continue
        # journey_setup restores these native instances after this subscriber.
        # Do not synthesize a second copy while that restoration is still pending.
        snapshot = bundle.get('journey_setup',{}).get('encounter_snapshot',{})
        restored = {iid:json.loads(encoded) for iid,encoded in snapshot.get('conditions',{}).items()}
        for iid,row in bundle.get('journey_external_effects',{}).items():
            if iid in restored or any(c.get('data',{}).get('journey_effect_id') == iid for c in restored.values()):
                continue
            if row['category'] == 'frightened' and not any(c.data.get('journey_effect_id') == iid for c in actor.conditions.values()):
                engine._apply_condition(actor,'condition:typed.frightened',row['source'],row.get('source_actor_id',''),expires_on='UNTIL_REMOVED',
                    data={'label':row['label'],'journey_effect_id':iid,'origin_save':{'ability':row['save_ability'],'dc':row['save_dc']}})


def import_effects(session, aid, engine, creature):
    from .save_adjustments import save_of
    from .gate2_runtime_models import ConditionInstance
    # Settlement follows snapshot admission, including explicit GM resolution
    # of timed effects. The immutable terminal creature still has those effects
    # and must not be used to recreate them in the next encounter.
    conditions = {iid:ConditionInstance.model_validate(json.loads(encoded))
                  for iid,encoded in session.state['actors'][aid]['encounter_snapshot']['conditions'].items()}
    eligible=[(iid,c,save_of(c)) for iid,c in conditions.items()
              if c.condition_id in ('frightened','condition:typed.frightened') and save_of(c) is not None]
    if not effects(session,aid) and not eligible:return
    stored=session.state['actors'][aid].setdefault('source_states',{}).setdefault(KEY,{})
    active_ids={c.data.get('journey_effect_id') for c in conditions.values()}
    for iid,row in list(stored.items()):
        if row['category']=='frightened' and iid not in active_ids and iid not in conditions:del stored[iid]
    for iid,c,save in eligible:
        key=c.data.get('journey_effect_id',iid)
        stored.setdefault(key,{'id':key,'label':str(c.data.get('label','Frightened')),'category':'frightened',
            'source':c.source_definition_id,'source_actor_id':c.source_actor_id or '',
            'save_ability':str(save['ability']).upper(),'save_dc':int(save['dc']),
            'receipt':str(engine.state.match_id)+':'+str(c.applied_sequence)+':'+iid})
        stored[key]['source_actor_id'] = c.source_actor_id or ''


def minor_eligible(row):
    """Explicit latest GM classification; no severity guessed from effect names."""
    return row.get('minor_category',row['category']) in ('ordinary_nightmare','minor_sleep_disturbance','minor_mental_stress')


# ---- folded from combat/ext/journey_activities.py (ENGINEIN4B): Default-inert elapsed work protocol for source-owned outside-combat procedures. ----
from .journey_decisions import autonomous

ACTIVITY_KEY = 'journey:activity'


def activity_current(session, aid):
    return session.state['actors'][aid].get('source_states', {}).get(ACTIVITY_KEY)


def activity_command(session, aid, kind, payload):
    if kind not in ('activity_start', 'activity_work', 'activity_cancel'):
        return None
    actor = session.state['actors'][aid]
    require(not actor['incapacitated'], 'An incapacitated creature cannot perform an activity.')
    states = actor.setdefault('source_states', {})
    row = activity_current(session, aid)
    if kind == 'activity_start':
        require(not row and set(payload) == {'source', 'parameters'} and type(payload['source']) is str
                and isinstance(payload['parameters'], dict), 'Choose one available activity and its parameters.')
        specs = []
        require(len(specs) == 1, 'That activity is not available to this creature.')
        spec = specs[0]
        require(integer(spec['seconds'], 1) and type(spec['label']) is str, 'An activity needs a positive elapsed work duration.')
        row = {'source': payload['source'], 'parameters': deepcopy(payload['parameters']),
               'required_seconds': spec['seconds'], 'worked_seconds': 0, 'label': spec['label'],
               'started_at': int(session.clock()), 'journey_id': session.state['journey_id']}
        states[ACTIVITY_KEY] = row
        session.emit('ACTIVITY_STARTED', aid, activity=deepcopy(row))
    elif kind == 'activity_cancel':
        require(row is not None and not payload, 'Choose the current activity to cancel.')
        del states[ACTIVITY_KEY]
        session.emit('ACTIVITY_INTERRUPTED', aid, source=row['source'])
    else:
        require(row is not None and set(payload) == {'seconds'} and integer(payload['seconds'], 1)
                and payload['seconds'] <= row['required_seconds'] - row['worked_seconds'], 'Work only the remaining whole seconds of the current activity.')
        session.tick(payload['seconds'])
        row['worked_seconds'] += payload['seconds']
        session.emit('ACTIVITY_WORKED', aid, source=row['source'], seconds_worked=payload['seconds'], total=row['worked_seconds'])
        if row['worked_seconds'] == row['required_seconds']:
            del states[ACTIVITY_KEY]
            session.emit('ACTIVITY_FINISHED', aid, activity=deepcopy(row))
    return True


def activity_interrupt(session, aid, kind, payload):
    # Work is deliberately exclusive. A command can cancel first; declarations
    # and recipient choices do not themselves claim work or interrupt it.
    for who, actor in session.state['actors'].items():
        row=activity_current(session,who)
        if not row: continue
        ordinary=(kind in ('wait','move','long_rest','short_rest','incapacitated') and who==aid
                  or kind in ('enter_combat','finish'))
        if ordinary:
            del actor['source_states'][ACTIVITY_KEY]
            session.emit('ACTIVITY_INTERRUPTED',who,source=row['source'])


def activity_options(session, aid):
    row = activity_current(session, aid)
    if not row or session.state['phase'] != 'travel':
        return None
    return [{'id': 'activity:work', 'kind': 'activity_work', 'auto_select': int(autonomous(session,aid)),
             'payload': {'seconds': row['required_seconds'] - row['worked_seconds']},
             'label': session.state['actors'][aid]['name']+': work '+str(row['required_seconds']-row['worked_seconds'])+' more seconds to finish '+row['label']},
            {'id': 'activity:cancel', 'kind': 'activity_cancel', 'auto_select': 0,
             'payload': {}, 'label': 'Stop '+row['label']+'; unfinished work is interrupted'}]


def activity_auto_priority(session,aid,option):
    if option['kind']=='activity_work': return -80


# ---- folded from combat/ext/journey_checks.py (ENGINEIN4B): Native non-combat checks with typed GM requests and controller-owned spending. ----
from .fact_consent_admission import read
from .gate2_rolls import DeterministicRollAuthority
from .sheet_fields import canonical_skill_name

CHECK_SOURCE = 'journey:noncombat_check'
CHECK_KEY = 'journey:check'


def seal_tools(bundle, info):
    """Seal native tool training once, independent of any particular Aspect."""
    import json
    tools = (info['owner_sheet'].get('ability_scores_and_statistics') or {}).get('tool_proficiencies',[])
    if isinstance(tools,str): tools = json.loads(tools)
    names = sorted({name for name in tools if type(name) is str and name.strip()})
    if not names: return None
    bundle = deepcopy(bundle)
    bundle['journey_tool_proficiencies'] = names
    return bundle


def check_schema(session, source, subject, kind):
    if source == CHECK_SOURCE and kind == 'request':
        return {'value_type': 'document', 'authority': 'table_owner', 'maximum_seconds': 31536000,
                'description': 'Noncombat check purpose, DC, ability, skill and explicit institutional/recovery context.'}


def check_command(session, aid, kind, payload):
    if kind not in ('check_start', 'check_settle'): return None
    actor = session.state['actors'][aid]
    require(not actor['incapacitated'], 'An incapacitated creature cannot attempt this check.')
    states = actor.setdefault('source_states', {})
    if kind == 'check_start':
        require(set(payload) == {'scope'} and CHECK_KEY not in states, 'Choose a new requested check before rolling.')
        receipt = read(session, CHECK_SOURCE, aid, 'request', payload['scope'], aid)
        require(receipt is not None, 'The GM must request this non-combat check.')
        spec = {**receipt['value'], 'check_kind':receipt['value'].get('check_kind','ability'),
                'person':receipt['value'].get('person',''),'problem':receipt['value'].get('problem','')}
        require(set(spec) == {'purpose', 'ability', 'skill', 'dc', 'sect_context', 'role', 'duty', 'institution', 'recovery','check_kind','person','problem'}
                and all(type(spec[k]) is str for k in ('purpose', 'ability', 'skill', 'role', 'duty', 'institution', 'recovery','check_kind','person','problem'))
                and bool(spec['purpose'].strip()) and spec['ability'] in ('STR','DEX','CON','INT','WIS','CHA')
                and spec['check_kind'] == 'ability' and integer(spec['dc']) and type(spec['sect_context']) is int and spec['sect_context'] in (0,1)
                and spec['recovery'] in ('', 'ordinary_exhaustion', 'stress', 'mental_fatigue'), 'Supply a typed check request, with source-qualified context.')
        used = states.setdefault('journey:used_checks', [])
        require(receipt['receipt_id'] not in used, 'This requested check has already been rolled.')
        bonus = 0
        mode = 'NORMAL'
        template = actor['bundle']['actor_template']
        # Saves can include proficiency; plain ability checks use the score's modifier.
        modifier = session.ability_modifier(aid, spec['ability'])
        skills = actor['bundle'].get('skills', template.get('skills', {}))
        skill = canonical_skill_name(spec['skill'])
        if skill in skills:
            modifier = skills[skill]
        elif spec['skill'] in actor['bundle'].get('journey_tool_proficiencies',()):
            modifier += template['proficiency_bonus']
        pending = {'scope': payload['scope'], 'spec': deepcopy(spec), 'mode': mode, 'receipt': receipt['receipt_id']}
        roller = DeterministicRollAuthority(session.state['journey_id'], session.state.get('roll_counter', 0))
        result = roller.d20(modifier=modifier + bonus - 2*actor['exhaustion'], actor_id=aid, reason=CHECK_SOURCE + ':' + payload['scope'], mode=mode)
        session.state['roll_counter'] = roller.counter
        pending['total'] = result.total
        pending['natural'] = result.natural_result
        used.append(receipt['receipt_id'])
        states[CHECK_KEY] = pending
        session.emit('JOURNEY_CHECK_ROLLED', aid, scope=payload['scope'], roll=result.model_dump(mode='json'))
    else:
        require(set(payload) == set() and CHECK_KEY in states,
                'Settle the pending check before its result is declared.')
        pending = states[CHECK_KEY]
        total = pending['total']
        session.emit('JOURNEY_CHECK_RESOLVED', aid, scope=pending['scope'], total=total,
                     success=int(total >= pending['spec']['dc']))
        del states[CHECK_KEY]
    return True


def check_choices(session, aid):
    pending = session.state['actors'][aid].get('source_states', {}).get(CHECK_KEY)
    if not pending or session.state['phase'] != 'travel': return None
    rows = [{'id':'check:finish', 'kind':'check_settle','auto_select':0,'payload':{},
             'label':'Declare the check result'}]
    for row in rows: row['auto_select'] = int(autonomous(session,aid))
    return rows


def block_auto(session, aid):
    if not autonomous(session,aid) and session.state['actors'][aid].get('source_states',{}).get(CHECK_KEY): return True


def pending_check(session, aid, kind, payload):
    ids = session.state['actors'] if kind in ('enter_combat','finish') else (aid,)
    for target in ids:
        if session.state['actors'][target].get('source_states', {}).get(CHECK_KEY):
            require(target == aid and kind == 'check_settle', 'Resolve this pending check before beginning another activity.')


def check_auto_priority(session,aid,option):
    if option['kind'] == 'check_settle':
        return -100
    if option['kind'] == 'check_start': return -30


def pending_display(session,aid):
    pending=session.state['actors'][aid].get('source_states',{}).get(CHECK_KEY)
    if pending is None:return None
    return {'pending_check':{'purpose':pending['spec']['purpose'],'natural':pending['natural'],
        'total':pending['total']}}


def requested_checks(session,aid):
    actor=session.state['actors'][aid]
    if session.state['phase']!='travel' or actor['incapacitated'] or actor.get('source_states',{}).get(CHECK_KEY):return None
    from .fact_consent_admission import visible_records
    used=actor.get('source_states',{}).get('journey:used_checks',())
    return [{'id':'check:start:'+r['receipt_id'],'kind':'check_start','auto_select':int(autonomous(session,aid)),
        'payload':{'scope':r['scope']},
        'label':'Attempt '+r['value'].get('purpose','the requested non-combat check')+'; roll the d20, then declare the result'}
        for r in visible_records(session,CHECK_SOURCE,aid,'request',aid) if r['receipt_id'] not in used]


# The after-roll window of a journey check (moved from combat/ext/journey_rolls.py):
# "add a die after the d20, before the result is declared". Pending state is the
# actor's pending_roll and lives only for the open window.
RULES_PATH = Path(__file__).resolve().parents[0] / "rules" / "journey_rolls.json"
_CACHE: dict = {}
ABILITIES = ("STR", "DEX", "CON", "INT", "WIS", "CHA")


def rules() -> dict:
    mtime = RULES_PATH.stat().st_mtime_ns
    if _CACHE.get("mtime") != mtime:
        _CACHE.update(mtime=mtime, data=json.loads(RULES_PATH.read_text(encoding="utf-8")))
    return _CACHE["data"]


from .gate2_rolls import DeterministicRollAuthority
from .gate2_runtime_models import DiceSpec


def roll(session, aid, sides, source):
    roller = DeterministicRollAuthority(session.state['journey_id'], session.state.get('roll_counter', 0))
    result = roller.roll(DiceSpec(count=1, sides=sides, modifier=0), actor_id=aid, reason=source)
    session.state['roll_counter'] = roller.counter
    session.emit('JOURNEY_ROLL', aid, roll=result.model_dump(mode='json'))
    return result.total


def _owned(session, aid) -> set:
    return set(session.state["actors"][aid]["bundle"].get("journey_rolls", {}).get("owned", ()))


def _cp_resource(session, aid) -> str:
    primary = session.state["actors"][aid]["bundle"].get("journey_rolls", {}).get("primary", "qi")
    return rules()["cp_resources"][str(primary).lower()]


def seal(bundle, info):
    """Seal what a journey check needs for owners of an adding feature; never grants a feature."""
    ids = set(info["owned_ids"]) & {row["feature"] for row in rules()["adders"]}
    if not ids:
        return None
    return {**bundle, "journey_rolls": {"owned": sorted(ids), "primary": info["primary"], "pb": int(info["numbers"].get("pb", 0)),
                                        "ability_mods": dict(info["mods"])}}


def _cost(session, aid, row) -> list:
    cost = row["cost"]
    return [[_cp_resource(session, aid) if "cp" in cost else cost["resource"], cost.get("cp", cost.get("amount", 0))]]


def _fits(row, window) -> bool:
    context = window["context"]
    return (not row.get("abilities") or context.get("ability") in row["abilities"]) \
        and (not row.get("tags_any") or set(row["tags_any"]) & set(context.get("tags", ())))


def offers(session, window):
    """This module's own rows: owned feature, a check it names, the cost affordable, its group not yet used on this roll."""
    aid, actor = window["actor_id"], session.state["actors"][window["actor_id"]]
    used = {entry["group"] for entry in window["added"]}
    result = []
    for row in rules()["adders"]:
        if row["feature"] not in _owned(session, aid) or row["group"] in used or not _fits(row, window):
            continue
        cost = _cost(session, aid, row)
        if any(actor["resources"].get(resource, 0) < amount for resource, amount in cost):
            continue
        sides = row.get("sides")
        if not sides:  # a pool die sized by an add-on (the Merit Die's "sides_from") is not automated
            continue
        result.append({"id": row["id"], "label": row["label"], "sides": sides, "cost": cost, "group": row["group"]})
    return result


def _die(session, aid, sides: int, reason: str) -> int:
    from .gate2_rolls import DeterministicRollAuthority
    from .gate2_runtime_models import DiceSpec

    store = session.state["actors"][aid].setdefault("material_preparation", {})
    roller = DeterministicRollAuthority(json.dumps([session.state["journey_id"], aid, "afterroll"]))
    roller.counter = store.get("journey_roll_counter", 0)
    roll = roller.roll(DiceSpec(count=1, sides=sides, modifier=0), actor_id=aid, reason=reason)
    store["journey_roll_counter"] = roller.counter
    return int(roll.total)


def _all_offers(session, window) -> list:
    return [offer for offer in (offers(session, window) or ())]


def _apply(session, aid, window, offer) -> None:
    actor = session.state["actors"][aid]
    for resource, amount in offer["cost"]:
        require(actor["resources"].get(resource, 0) >= amount, "You cannot pay for that.")
        actor["resources"][resource] -= amount
    value = _die(session, aid, offer["sides"], "AFTERROLL:" + offer["id"])
    window["total"] += value
    window["added"].append({"offer": offer["id"], "group": offer["group"], "value": value})
    session.emit("ROLL_BONUS_ADDED", aid, offer=offer["id"], value=value, sides=offer["sides"],
                  dc_known=int(window["dc_known"]))


def _auto_pick(window, offers_now):
    """A seat that decides for itself: only a failure it can see, and the cheapest offer that could still reach the DC."""
    if not window["dc_known"] or window["total"] >= window["dc"]:
        return None
    useful = [o for o in offers_now if window["total"] + o["sides"] >= window["dc"]]
    return min(useful, key=lambda o: (sum(a for _, a in o["cost"]), o["sides"]), default=None)


def open_window(session, aid, *, consumer: str, roll: dict, dc: int, dc_known: bool, context: dict, data: dict | None = None) -> bool:
    """Open the window for a rolled check. True when it closed at once, False when the owner has to decide."""
    window = {"consumer": consumer, "actor_id": aid, "roll": roll, "total": int(roll["total"]), "natural": roll.get("natural_result"),
              "dc": int(dc), "dc_known": int(bool(dc_known)), "context": context, "added": [], "data": dict(data or {})}
    return _advance(session, aid, window)


def _advance(session, aid, window) -> bool:
    actor = session.state["actors"][aid]
    current = _all_offers(session, window)
    if current and actor["control_mode"] == "LOCAL_AUTO":
        while current:
            pick = _auto_pick(window, current)
            if pick is None:
                break
            _apply(session, aid, window, pick)
            current = _all_offers(session, window)
        current = []
    if current:
        actor["pending_roll"] = {**window, "offers": current}
        session.emit("ROLL_WINDOW_OPENED", aid, consumer=window["consumer"], dc_known=int(window["dc_known"]))
        return False
    actor.pop("pending_roll", None)
    window["added"] = list(window["added"])
    handled = (finish(session, aid, window),)
    require(any(reply is True for reply in handled), "Nothing finished that roll.")
    return True


def command(session, aid, kind, payload):
    if kind == "roll_check":
        return _roll_check(session, aid, payload)
    if kind != "roll_decide":
        return None
    actor = session.state["actors"][aid]
    pending = actor.get("pending_roll")
    require(pending is not None and set(payload) == {"offer"} and isinstance(payload["offer"], str), "There is no open roll to decide.")
    window = {key: value for key, value in pending.items() if key != "offers"}
    if payload["offer"]:
        offer = next((o for o in pending["offers"] if o["id"] == payload["offer"]), None)
        require(offer is not None, "Choose one of the offered additions, or decline.")
        _apply(session, aid, window, offer)
        actor.pop("pending_roll", None)
        _advance(session, aid, window)
    else:
        session.emit("ROLL_BONUS_DECLINED", aid, consumer=window["consumer"], dc_known=int(window["dc_known"]))
        actor.pop("pending_roll", None)
        window["declined"] = 1
        # Closing: no further offers are asked of a declined window.
        handled = (finish(session, aid, window),)
        require(any(reply is True for reply in handled), "Nothing finished that roll.")
    return True


def options(session, aid):
    pending = session.state["actors"][aid].get("pending_roll")
    if pending is None:
        return None
    actor_name = session.state["actors"][aid]["name"]
    check_name = pending["context"].get("description", "Threadwork check")
    offered_names = ", ".join(o["label"].split(":")[0] for o in pending["offers"])
    rows = [{"id": "rolldecide:" + o["id"], "kind": "roll_decide", "auto_select": 0, "payload": {"offer": o["id"]},
             "label": f"{actor_name}'s {check_name}: roll {pending['total']}" + (f" against DC {pending['dc']}" if pending["dc_known"] else "")
             + f". {o['label']} (a d{o['sides']}, after the d20, before the result is declared)."} for o in pending["offers"]]
    rows.append({"id": "rolldecide:none", "kind": "roll_decide", "auto_select": 0, "payload": {"offer": ""},
                 "label": f"{actor_name}'s {check_name}: decline {offered_names} and keep the roll ({pending['total']})."})
    return rows


def view(state, viewer_id):
    """Redact this plug-in's private check facts.

    A check whose DC its owner does not know is that owner's business: the recorded task
    carries no DC for anyone, and the events of that check (the roll, the added die, the
    outcome) are shown to its owner alone. A check with a known DC stays open to the table.
    """
    if not any("pending_roll" in a or "check_tasks" in a for a in state["actors"].values()):
        return None
    out = deepcopy(state)
    for aid, actor in out["actors"].items():
        pending = actor.pop("pending_roll", None)
        if pending is not None and aid == viewer_id:
            if not pending["dc_known"]:
                pending["dc"] = None
            actor["pending_roll"] = pending
        for task in (actor.get("check_tasks") or {}).values():
            if not task.get("dc_known"):
                task["dc"] = None
    out["events"] = [event for event in out["events"]
                     if event.get("dc_known", 1) or event["actor_id"] == viewer_id]
    return out


def admit_task(session, aid, kind, payload, reason):
    """A GM-called ability check: ability, DC, whether the roller knows it, and the named situation tags."""
    if kind != "check_task":
        return None
    require("journey_rolls" in session.state["actors"][aid]["bundle"], "This creature has no feature that adds to journey checks.")
    require(set(payload) == {"id", "description", "ability", "dc", "dc_known", "tags", "proficient"} and isinstance(payload["id"], str) and payload["id"]
            and isinstance(payload["description"], str) and bool(payload["description"].strip())
            and payload["ability"] in ABILITIES and integer(payload["dc"], 1) and type(payload["dc_known"]) is bool
            and type(payload["proficient"]) is bool and isinstance(payload["tags"], list)
            and all(isinstance(t, str) and t for t in payload["tags"]), "Record a typed check: id, ability, DC, tags and proficiency.")
    tasks = session.state["actors"][aid].setdefault("check_tasks", {})
    require(payload["id"] not in tasks, "That check already exists.")
    tasks[payload["id"]] = {**payload, "done": 0}
    session.emit("CHECK_TASK_ADMITTED", aid, task_id=payload["id"], ability=payload["ability"],
                   dc_known=int(payload["dc_known"]))
    return True


def admit_cancel(session, aid, kind, payload, reason):
    """The scenario owner closes an open after-roll window: the roll stands as it is.

    A manual owner who never answers leaves the window open and that creature's journey
    commands refused, so the table needs one way out. The roll is settled with the total it
    already has: no new die is rolled, no offer is paid for, and the result is declared.
    """
    if kind != "cancel_check":
        return None
    require(not payload, "Closing an open roll takes no parameters.")
    actor = session.state["actors"][aid]
    pending = actor.get("pending_roll")
    require(pending is not None, "There is no open roll to close.")
    window = {key: value for key, value in pending.items() if key != "offers"}
    actor.pop("pending_roll", None)
    window["cancelled"] = 1
    session.emit("ROLL_WINDOW_CANCELLED", aid, consumer=window["consumer"], dc_known=int(window["dc_known"]))
    handled = (finish(session, aid, window),)
    require(any(reply is True for reply in handled), "Nothing finished that roll.")
    return True


def _roll_check(session, aid, payload):
    from .gate2_rolls import DeterministicRollAuthority

    require(set(payload) == {"task"} and isinstance(payload["task"], str), "Choose a recorded check.")
    actor = session.state["actors"][aid]
    task = actor.get("check_tasks", {}).get(payload["task"])
    require(task is not None and not task["done"], "Choose a recorded check you have not made.")
    require(not actor["incapacitated"], "An incapacitated creature cannot make a check.")
    sealed = actor["bundle"]["journey_rolls"]
    ability = task["ability"]
    proficient = task["proficient"]
    bonus = int(sealed["ability_mods"][ability]) + (int(sealed["pb"]) if proficient else 0)
    store = actor.setdefault("material_preparation", {})
    roller = DeterministicRollAuthority(json.dumps([session.state["journey_id"], aid, "scenecheck"]))
    roller.counter = store.get("scene_check_counter", 0)
    roll = roller.d20(modifier=bonus, actor_id=aid, reason="CHECK:Scene:" + task["id"])
    store["scene_check_counter"] = roller.counter
    task["done"] = 1
    session.emit("CHECK_ROLLED", aid, task_id=task["id"], roll=roll.model_dump(mode="json"),
                   dc_known=int(task["dc_known"]))
    open_window(session, aid, consumer="scene_check", roll=roll.model_dump(mode="json"), dc=task["dc"], dc_known=task["dc_known"],
                context={"ability": ability, "tags": list(task["tags"]), "task": task["id"], "description": task["description"]}, data={"task": task["id"]})
    return True


def finish(session, aid, window):
    if window["consumer"] != "scene_check":
        return None
    task = session.state["actors"][aid]["check_tasks"][window["data"]["task"]]
    session.emit("CHECK_RESOLVED", aid, task_id=task["id"], total=window["total"], success=int(window["total"] >= task["dc"]),
                 added=[entry["offer"] for entry in window["added"]], dc_known=int(window["dc_known"]))
    return True


def check_options(session, aid):
    actor = session.state["actors"][aid]
    if session.state["phase"] != "travel" or actor["incapacitated"] or actor.get("pending_roll"):
        return None
    return [{"id": "scenecheck:" + tid, "kind": "roll_check", "auto_select": int(actor["control_mode"] == "LOCAL_AUTO"), "payload": {"task": tid},
             "label": f"{actor['name']}: make the {task['description']} check."}
            for tid, task in sorted(actor.get("check_tasks", {}).items())
            if not task["done"]]

roll_command = command
roll_options = options
roll_view = view


# Native Path resource consequences, moved from ext/journey_path_resources.py.
def stamina_to_zero(session,aid,resource,before,after,source):
    if resource!='resource:core.stamina' or before<=0 or after!=0:return
    from .typed_executor import MAX_LEVEL
    actor=session.state['actors'][aid]
    actor['exhaustion']=min(MAX_LEVEL,actor['exhaustion']+1)
    session.emit('STAMINA_ZERO_EXHAUSTION',aid,source=source,level=actor['exhaustion'])
    if actor['exhaustion']>=MAX_LEVEL:
        # Six actual levels are lethal, never a fresh healthy combat actor.
        from .gate2_runtime_models import ConditionInstance
        from .ext.life_state import DEAD
        template=actor['bundle']['actor_template']
        snapshot=actor.setdefault('encounter_snapshot',{'current_hp':template['maximum_hp'],
            'maximum_hp':template['maximum_hp'],'temporary_hp':0,'active':1,'life_state':'',
            'conditions':{},'death_saves':{'ok':0,'bad':0}})
        snapshot['current_hp']=0;snapshot['active']=0;snapshot['life_state']=''
        key='journey:stamina_zero_death'
        condition=ConditionInstance(instance_id=key,condition_id=DEAD,source_definition_id=source,
            source_actor_id=aid,target_id=aid,applied_sequence=len(session.state['events']),expires_on='UNTIL_REMOVED',
            data={'label':'Death from six levels of Exhaustion'})
        snapshot['conditions'][key]=condition.model_dump_json()
        actor['incapacitated']=1
        session.emit('JOURNEY_DEATH',aid,source=source,cause='six_exhaustion_levels')


# ---- folded from combat/ext/journey_setup.py (ENGINEIN4B): Generic journey-to-combat condition binding. ----
import json

from .effect_endings import SHORT_REST_EXPIRY


def encounter_incapacitated(snapshot):
    """Pure saved-health/condition check shared by journey resume and commands.

    Missing snapshots are inert. Clearing a separate travel flag cannot recover
    zero HP or remove a permanent condition from an encounter snapshot.
    """
    if snapshot is None:
        return False
    from .gate2_runtime_models import ConditionInstance
    return snapshot['current_hp'] <= 0 or any(
        ConditionInstance.model_validate(json.loads(row)).condition_id in (
            'incapacitated', 'stunned', 'unconscious', 'paralyzed', 'petrified')
        for row in snapshot['conditions'].values())


def end_rest_scoped_conditions(session, aid):
    """Rest the saved encounter through its engine, never by editing condition rows.

    The terminal fight remains immutable. Its fresh engine is overlaid with the
    journey's latest survivor snapshots (including previous rests); the journey
    atomically saves the new snapshots and the actual combat events/rolls.
    Replaying the journey loads that same immutable fight and runs the same rest.
    """

    actors = session.state['actors']
    owner = actors[aid]
    if not owner.get('encounter_snapshot'):
        return None
    match_id = owner.get('encounter_match_id') or session.state.get('match_id')
    require(match_id and session.encounter_loader is not None,
            'The saved encounter is needed to finish this short rest.')
    engine = session.encounter_loader(match_id)
    survivors = {}
    for actor_id, saved in actors.items():
        snapshot = saved.get('encounter_snapshot')
        if snapshot is None or actor_id not in engine.state.actors:
            continue
        creature = engine.state.actors[actor_id]
        # Validate the carried HP pair together; neither total is authoritative
        # from the terminal fight. Keep only effects that survived the checkpoint.
        creature = type(creature).model_validate({
            **dict(creature),
            'current_hp': snapshot['current_hp'],
            'maximum_hp': snapshot['maximum_hp'],
            'maximum_hp_base': None,
            'maximum_hp_adjustments': {},
            'modifiers': {},
            'concentration': None,
            'transformed_size_category': None,
        })
        _restore_encounter_status(creature, snapshot, merge_conditions=False)
        creature.resources = dict(saved['resources'])
        creature.position = creature.position.model_validate(saved['position'])
        engine.state.actors[actor_id] = survivors[actor_id] = creature

    event_start, roll_start = len(engine.events), len(engine.rolls)
    engine.short_rest(aid)
    # Validate every subscriber consequence before changing the journey snapshot.
    snapshots = {actor_id: encounter_snapshot(creature) for actor_id, creature in survivors.items()}
    for actor_id, snapshot in snapshots.items():
        saved = actors[actor_id]
        was_incapacitated = encounter_incapacitated(saved['encounter_snapshot'])
        if bonus := saved['encounter_snapshot'].get('equipment_hp_bonus'):
            snapshot['equipment_hp_bonus'] = bonus
        saved['encounter_snapshot'] = snapshot
        saved['resources'] = {key: int(value) for key, value in survivors[actor_id].resources.items()}
        saved['incapacitated'] = int(encounter_incapacitated(snapshot)
                                     or (saved['incapacitated'] and not was_incapacitated))
    session.emit('ENCOUNTER_SHORT_REST', aid, match_id=match_id,
                 combat_events=[event.model_dump_json() for event in engine.events[event_start:]],
                 combat_rolls=[roll.model_dump_json() for roll in engine.rolls[roll_start:]],
                 text=f"{owner['name']} finishes resting; their short-rest effects end.")
    return None

def encounter_snapshot(actor, *, effects_ended=False):
    """General CombatService continuation seam; reject unsupported timed state.

    Stored leaves are integers/strings. Conditions are JSON strings validated
    here, then reconstructed with their runtime model before the first turn.
    """
    if effects_ended:
        from .concentration import HELD
        # This is an explicit GM checkpoint, never inferred expiry or an AI
        # decision. Keep permanent conditions, wounds, temp HP and life state.
        # Returning to the unmodified maximum cannot grant current HP.
        actor = actor.model_copy(deep=True)
        actor.modifiers.clear()
        actor.concentration = None
        actor.transformed_size_category = None
        base = actor.maximum_hp_base if actor.maximum_hp_base is not None else actor.maximum_hp
        actor.current_hp = min(actor.current_hp, base)
        actor.maximum_hp = base
        actor.maximum_hp_base = None
        actor.maximum_hp_adjustments.clear()
        actor.conditions = {key: c for key, c in actor.conditions.items()
                            if c.expires_on in (None, 'UNTIL_REMOVED') and c.expires_turn_count is None
                            and c.condition_id != HELD}
    # A source-owned active Concentration may cross a short encounter break when
    # its owning plug-in answers the documented journey_continued_concentration
    # hook with "carry" and persists its own live state. With no subscriber (or
    # one that answers None) an active Concentration still requires the explicit
    # GM checkpoint, exactly as before.
    concentration_carried = actor.concentration is None
    require(not actor.modifiers and not actor.maximum_hp_adjustments
            and actor.transformed_size_category is None and concentration_carried,
            'This creature has encounter effects that cannot continue yet. A GM may confirm they have ended '
            'and give a reason when resuming the journey; this does not heal or recover resources.')
    conditions = {}
    def supported(value):
        if value is None or type(value) in (str, int):
            return True
        if isinstance(value, dict):
            return all(type(k) is str and supported(v) for k, v in value.items())
        if isinstance(value, (list, tuple)):
            return all(supported(v) for v in value)
        return False
    for key, condition in actor.conditions.items():
        if condition.data.get('journey_transient'):
            # Presentation/bookkeeping state an owning plug-in rebuilds for the
            # next encounter (combat/ext/concentration_duration's hidden deadline).
            # It is not a printed effect and must not force a GM checkpoint.
            continue
        row = condition.model_dump(mode='json', exclude_none=True)
        require(condition.expires_on in (None, 'UNTIL_REMOVED', SHORT_REST_EXPIRY) and condition.expires_turn_count is None
                and supported(row),
                'This creature has a timed or unsupported condition. A GM may confirm timed effects have ended '
                'and give a reason when resuming the journey; this does not heal or recover resources.')
        conditions[key] = json.dumps(row, sort_keys=True)
    from .ext.life_state import encounter_death_saves
    return {'current_hp': actor.current_hp, 'maximum_hp': actor.maximum_hp,
            'temporary_hp': actor.temporary_hp, 'active': int(actor.active),
            'life_state': actor.life_state or '', 'conditions': conditions,
            'death_saves': encounter_death_saves(actor)}


def restore_encounter(actor, encounter, *, merge_conditions=True):
    """Restore a survivor on encounter entry, keeping new setup conditions."""
    require(actor.maximum_hp == encounter['maximum_hp'],
            'This creature’s maximum HP changed; resolve its encounter snapshot before continuing.')
    actor.current_hp = encounter['current_hp']
    _restore_encounter_status(actor, encounter, merge_conditions=merge_conditions)


def _restore_encounter_status(actor, encounter, *, merge_conditions):
    """Restore non-HP state shared by entry and rest; a rest replaces old conditions."""
    from .gate2_runtime_models import ConditionInstance

    actor.temporary_hp = encounter['temporary_hp']
    actor.active = bool(encounter['active'])
    actor.life_state = encounter['life_state'] or None
    if 'death_saves' in encounter:
        from .ext.life_state import restore_encounter_death_saves
        restore_encounter_death_saves(actor, encounter['death_saves'])
    conditions = {key: ConditionInstance.model_validate(json.loads(row))
                  for key, row in encounter['conditions'].items()}
    if merge_conditions:
        actor.conditions.update(conditions)
    else:
        actor.conditions = conditions
    if not actor.active or actor.life_state in ('DYING', 'STABLE'):
        actor.action_available = actor.bonus_action_available = actor.reaction_available = False
        actor.movement_remaining_ft = 0


def setup_journey(engine):
    initialized = False
    for bundle in engine.typed_bundle_documents:
        snapshot = bundle.get('journey_setup')
        if snapshot is None:
            continue
        actor = engine.state.actors.get(bundle['actor_id'])
        if actor is None:
            continue  # preliminary/replay constructors may use another roster
        initialized = True
        encounter = snapshot.get('encounter_snapshot')
        if encounter is not None:
            restore_encounter(actor, encounter)
        if snapshot.get('incapacitated') and not (actor.current_hp <= 0 or any(
                c.condition_id in ('incapacitated', 'stunned', 'unconscious', 'paralyzed', 'petrified')
                for c in actor.conditions.values())):
            engine._apply_condition(actor, 'incapacitated', 'journey:condition_snapshot', actor.entity_id,
                                    expires_on='UNTIL_REMOVED', data={'label': 'Incapacitated before combat'})
        if snapshot.get('exhaustion'):
            from .typed_executor import add, level
            delta = int(snapshot['exhaustion']) - level(actor)
            if delta > 0:
                add(engine, actor, delta, 'journey:condition_snapshot')
    # The persistence constructor uses Gate2 genesis before controller upgrade;
    # snapshots require its first-turn subscribers to observe restored state.
    return True if initialized else None


# Finite, sourced holdings shared by Gathering and Alchemy, moved from
# ext/material_ledger.py. External sources enter only through
# CombatService.journey_admit (GM authority, revision and nonempty provenance
# required). This section owns identity, integer quantities and transfers, not
# ability outcomes. No source means no inventory.
# Public API: sources, holdings, take, consume and record.
# All transactions run inside JourneyStore's single locked atomic commit.
from copy import deepcopy
import re

KINDS = ('raw_material', 'common_reagents', 'currency', 'thread_tool', 'harvest_tool', 'container')
CONTEXTS = ('scene', 'downtime', 'market', 'sect_field', 'wilderness_route', 'strategic_project')


def text(value, label):
    require(isinstance(value, str) and 0 < len(value.strip()) <= 1000, f'Record {label}.')
    return value.strip()


def identity(value):
    require(isinstance(value, str) and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.:-]{0,119}', value),
            'Use a stable source identity (letters, digits, dot, colon, dash or underscore).')
    return value


def holdings(session, aid):
    return session.state['actors'][aid].setdefault('material_holdings', {})


def sources(session):
    return session.state.get('material_sources', {})


def record(session, aid, kind, **data):
    session.emit(kind, aid, **deepcopy(data))


def take(session, aid, source_id, amount):
    source = sources(session).get(source_id)
    require(source is not None and aid in source['known_to'] and integer(amount, 1)
            and source['remaining'] >= amount, 'Choose an admitted source with enough available material.')
    require(not source.get('exclusive_to') or source['exclusive_to'] == aid, 'This supply belongs to another creature.')
    source['remaining'] -= amount
    serial = source['quantity'] - source['remaining']
    key = f'{source_id}:{serial}'
    require(key not in holdings(session, aid), 'That portion was already collected.')
    row = {'id': key, 'source_id': source_id, 'name': source['name'], 'kind': source['kind'],
           'unit': source['unit'], 'quantity': amount, 'acquired_at': session.state['seconds'],
           'provenance': source['provenance']}
    holdings(session, aid)[key] = row
    record(session, aid, 'MATERIAL_COLLECTED', holding=key, source_id=source_id, quantity=amount)
    return row


def consume(session, aid, key, amount, *, kind=None):
    row = holdings(session, aid).get(key)
    require(row is not None and integer(amount, 1) and row['quantity'] >= amount
            and (kind is None or row['kind'] == kind), 'Choose enough of your own suitable recorded material.')
    row['quantity'] -= amount
    record(session, aid, 'MATERIAL_CONSUMED', holding=key, source_id=row['source_id'], quantity=amount)
    return row


def persistent():
    return ('material_holdings', 'gathering_learning', 'material_preparation')


def shared():
    return ('material_sources',)


def admit(session, aid, kind, payload, reason):
    if kind != 'material_source':
        return None
    required = {'id', 'name', 'kind', 'context', 'material', 'unit', 'quantity', 'known_to'}
    require(required <= set(payload) <= required | {'exclusive_to'}, 'Record a complete typed material source.')
    sid = identity(payload['id'])
    require(sid not in sources(session), 'This source identity already exists; it cannot be refilled by readmission.')
    require(payload['kind'] in KINDS and payload['context'] in CONTEXTS, 'Choose a known source kind and context.')
    require(integer(payload['quantity'], 1), 'Source quantities must be positive whole units.')
    known = payload['known_to']
    require(isinstance(known, list) and all(isinstance(a,str) and a in session.state['actors'] for a in known)
            and len(known) == len(set(known)), 'Name the journey creatures who actually know this source.')
    owner = payload.get('exclusive_to', '')
    require(isinstance(owner,str) and (owner == '' or owner in session.state['actors']), 'Choose the actual owner of a restricted supply.')
    row = {**deepcopy(payload), 'id': sid, 'exclusive_to': owner, 'remaining': payload['quantity'],
           'provenance': text(reason, 'the source provenance'), 'admitted_by': 'GM'}
    for field in ('name', 'material', 'unit'):
        row[field] = text(row[field], field)
    if row['kind'] == 'currency':
        require(row['unit'] == 'gp', 'Record currency in whole gold pieces.')
    session.state.setdefault('material_sources', {})[sid] = row
    record(session, aid, 'MATERIAL_SOURCE_ADMITTED', source_id=sid, reason=reason)
    return True


def collect(session, aid, kind, payload):
    if kind != 'collect_material':
        return None
    require(set(payload) == {'source', 'quantity'} and isinstance(payload['source'],str) and integer(payload['quantity'],1), 'Choose a source and whole quantity.')
    source = sources(session).get(payload['source'])
    require(source is not None and 'harvest' not in source,
            'Harvestable sources require Clean Harvest; collecting cannot bypass the check.')
    require(not session.state['actors'][aid]['incapacitated'], 'An incapacitated creature cannot collect supplies.')
    take(session, aid, payload['source'], payload['quantity'])
    return True


def options(session, aid):
    if session.state['phase'] != 'travel' or session.state['actors'][aid]['incapacitated']:
        return None
    return [{'id': 'collect:' + sid, 'kind': 'collect_material',
             'payload': {'source': sid, 'quantity': 1},
             'label': f"Collect one {s['unit']} of {s['name']} from its recorded source."}
            for sid, s in sorted(sources(session).items())
            if aid in s['known_to'] and s['remaining'] > 0 and 'harvest' not in s
            and (not s['exclusive_to'] or s['exclusive_to'] == aid)]


def project(state, viewer_id):
    if 'material_sources' not in state and not any('material_holdings' in a for a in state['actors'].values()):
        return None
    state = deepcopy(state)
    state.pop('replay_base', None)
    state.pop('command_journal', None)
    state.pop('material_sources', None)  # DC, hazards and unrevealed signs are GM facts.
    for aid, actor in state['actors'].items():
        if aid != viewer_id:
            for key in ('material_holdings', 'gathering_learning', 'material_preparation'):
                actor.pop(key, None)
    state['events'] = [e for e in state['events'] if not e['kind'].startswith(('MATERIAL_', 'HARVEST_', 'REAGENT_'))
                       or e['actor_id'] == viewer_id]
    return state

material_options = options
