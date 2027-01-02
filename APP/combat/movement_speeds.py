"""Live per-mode Speed composition for flight, climbing and mapped travel.

Independent grants receive all-Speeds bonuses once. Walking-derived grants
declare the walking contribution already included, so Focus and restrictions
are not frozen in an activation snapshot or applied a second time. A snapshot's
other components retain their source's existing snapshot semantics.
Consumers: speed_contributions.effective_speed, flight.profile,
roof_movement.profile and mounts.

The walking contribution is Afflictions plus the mounted base replacement
(see _compose); main's deleted `speed` hooks have no provider left.
"""
from contextlib import contextmanager
from contextvars import ContextVar

from . import carry, motion
from .read_queries import shared_query
from .speed_contributions import composing, SpeedReading
from .stuck import things
from .typed_executor import condition_rules, condition_rule_instances

MODES = ('walk', 'fly', 'climb', 'swim', 'burrow')
_GRANT_BASIS = ContextVar('movement_grant_basis', default=frozenset())


@contextmanager
def grant_basis(engine, actor):
    """Flight/climb/mapped providers derive grants without another mode's keyed penalty."""
    token = _GRANT_BASIS.set(_GRANT_BASIS.get() | {(id(engine), id(actor))})
    try:
        yield
    finally:
        _GRANT_BASIS.reset(token)


def walking_bonus(engine, actor):
    """All-Speeds contribution to walking: no provider remains, so none."""
    return 0


def land_speed_grant(engine, actor, mode='fly', numerator=1, denominator=1):
    """Public provenance for a grant equal to live walking Speed.

    Persisted leaves are integers. Replace only the all-Speeds contribution
    when Focus changes, including its actual amount after walking restrictions;
    preserve every other component of the source's recorded grant. Live source
    providers continue to recompute their whole grant as before.
"""
    if mode not in MODES[1:]:
        raise ValueError('Choose a native movement mode')
    if (type(numerator) is not int or numerator <= 0 or
            type(denominator) is not int or denominator <= 0):
        raise ValueError('Movement Speed ratios require positive integers')
    with grant_basis(engine, actor):
        walk = max(0, engine._effective_speed(actor))
    bonus = min(walk, walking_bonus(engine, actor))
    amount = (walk - bonus) * numerator // denominator + bonus
    return {mode + '_speed_ft': amount,
            mode + '_speed_bonus_included_ft': bonus,
            mode + '_speed_uses_walk_bonus': 1}


def as_fast_as_it_walks(engine, actor, data):
    """The Speeds that a state gives as "walk", in feet, as their readers take them."""
    return {key: feet for mode in MODES[1:] if data.get(mode + '_speed_ft') == 'walk'
            for key, feet in land_speed_grant(engine, actor, mode).items()}


def _mapped_rows(engine, actor):
    from .read_queries import memo
    from .source_compilation import speed_grants

    def collect():
        with grant_basis(engine, actor):
            rows = [condition.data for condition in actor.conditions.values()]
        return actor, rows + speed_grants(engine, actor, ('swim', 'burrow'))

    return memo(engine, ('mapped_speed_rows', id(actor)), collect)[1]


def has_swim_speed(engine, actor):
    """Whether a Swim Speed source exists, even if its live allowance is zero."""
    return actor.swim_speed_ft > 0 or any('swim_speed_ft' in row for row in _mapped_rows(engine, actor))


def speed(engine, actor, mode, *, native=None, rows=None,
          include_all_movement_bonus=True, prior_overloaded=None):
    """The one mode-Speed reader used by walking, flight, climbing and mounts.

    A modifier with no mode key has WALK scope: walking, and every grant
    derived from walking, exactly as today. A modifier with a key applies only
    to that mode. Grant providers read an unkeyed walking basis so a keyed
    walk penalty cannot leak into their Fly/Climb/etc. grants.
    Each mode keeps its existing native/provider bases, bonus provenance,
    restrictions and carrying order. rows/native are capability inputs from
    flight.profile and roof_movement.profile, not alternative composers.
    """
    from .souls import FLIGHT_SQUARES, view
    if state := view(actor):
        return SpeedReading(FLIGHT_SQUARES * engine.grid.square_size_ft if mode in ("walk", "fly") and not state["holder"] else 0)
    if any(rule.get("held_within_ft") and engine._distance_actor_to_actor(actor, engine.state.actors[c.source_actor_id]) <= rule["held_within_ft"]
           for c, rule in condition_rule_instances(actor)):
        return SpeedReading(0, keyed_zero=True)
    if mode not in MODES:
        raise ValueError('Unknown movement Speed')
    if mode != 'walk':
        if any(lost is True or mode in lost for rule in condition_rules(actor) if (lost := rule.get('special_speeds_lost'))):
            return 0
    if mode != 'walk' and rows is None:
        if mode == 'fly':
            from .flight import profile
            return profile(engine, actor).speed_ft
        if mode == 'climb':
            from .roof_movement import profile
            capability = profile(engine, actor)
            with grant_basis(engine, actor):
                mobile = engine._effective_speed(actor) > 0
            return 0 if not mobile else capability.speed_ft
        with grant_basis(engine, actor):
            if engine._effective_speed(actor) <= 0:
                return 0
        rows = _mapped_rows(engine, actor)
        native = getattr(actor, mode + '_speed_ft', 0)

    apply_keyed = (id(engine), id(actor)) not in _GRANT_BASIS.get() or mode != 'walk'
    if mode != 'walk':
        return _compose(engine, actor, mode, native=native, rows=rows,
                        apply_keyed=apply_keyed)
    reentry = (id(engine), actor.entity_id) in composing()
    # No Speed rule reads the square the creature is on.
    key = ('mode_speed', id(actor), mode, include_all_movement_bonus,
           reentry, prior_overloaded, apply_keyed)
    return shared_query(engine, key, lambda: _compose(
        engine, actor, mode, include_all_movement_bonus=include_all_movement_bonus,
        prior_overloaded=prior_overloaded, apply_keyed=apply_keyed), refs=(actor,))


def can_move(engine, actor):
    """Whether any composed movement Speed is positive, before route and pool checks.

    The walking read is the most common case. The other modes retain their
    own capabilities and the composer's existing global immobilization rules.
    """
    return engine._effective_speed(actor) > 0 or any(
        speed(engine, actor, mode) > 0 for mode in MODES[1:])


def _compose(engine, actor, mode, *, native=None, rows=None,
             include_all_movement_bonus=True, prior_overloaded=None, apply_keyed=True):
    """One final composer. A modifier with no mode key has WALK scope: walking,
    and every grant derived from walking, exactly as today. Keyed rows affect
    only their named mode.
    """
    key = (id(engine), actor.entity_id)
    entered = mode == 'walk' and key not in composing()
    if entered:
        composing().add(key)
    try:
        sources = []
        if mode == 'walk':
            from .gate2_engine import Gate2Engine
            feet = Gate2Engine.base_speed(engine, actor)
            if feet <= 0:
                return SpeedReading(feet)
            if entered:
                from .mounts import mounted_base
                mounted = mounted_base(engine, actor)
                if mounted is not None:
                    replacement, source, name = mounted
                    if type(replacement) is not int or replacement < 0:
                        raise ValueError('A replacement movement Speed must be nonnegative integer feet')
                    # Preserve the rider's own fixed slowing around a replaced base.
                    base = max(0, replacement + feet - actor.speed_ft) if replacement > 0 else 0
                    sources.append((source, name, base - feet))
                    feet = base
            feet += motion.speed_bonus(engine, actor)
            if entered:
                from .condition_text import speed as affliction_speed
                for value in (affliction_speed(engine, actor),):
                    if value is not None:
                        feet += int(value)
                        sources.extend(getattr(value, 'sources', ()))
            # include_all_movement_bonus is inert: no all-Speeds provider remains.
            halves = {m.movement_mode for m in actor.modifiers.values()
                      if m.target_field == 'speed_halved' and not m.consumed}
            if halved_by_state(engine, actor):
                halves.add(None)
            before_keyed = feet // 2 if None in halves else feet
            if apply_keyed:
                # Adjust the mode's complete Speed, including a mounted base,
                # rather than flooring against the rider's unmounted Speed.
                feet += motion.speed_adjustment(engine, actor, movement_mode=mode)
            feet = max(0, feet)
            if None in halves or (apply_keyed and mode in halves):
                feet //= 2
            return SpeedReading(carry.prior_speed_limit(engine, actor, capped_by_state(engine, actor, feet), prior_overloaded), sources,
                                keyed_zero=before_keyed > 0 and feet == 0)

        grants = [native] if native > 0 else []
        for row in rows:
            amount = row.get(mode + '_speed_ft', 0)
            included = row.get(mode + '_speed_bonus_included_ft', 0)
            walk_bonus = row.get(mode + '_speed_uses_walk_bonus', 0)
            if (type(amount) is not int or amount < 0 or type(included) is not int
                    or included < 0 or included > amount or type(walk_bonus) is not int
                    or walk_bonus not in (0, 1)):
                raise ValueError('Movement grants require nonnegative integer feet and included bonus provenance')
            if amount > 0:
                grants.append(max(0, amount - included + (walking_bonus(engine, actor) if walk_bonus else 0)))
        feet = carry.speed_limit(engine, actor, max(grants, default=0))
        if mode == 'fly':
            percent = 100
            for row in rows:
                value = row.get('fly_speed_percent', 100)
                if type(value) is not int or not 1 <= value <= 100:
                    raise ValueError('fly_speed_percent must be an integer percentage of Fly Speed')
                percent = min(percent, value)
            feet = feet * percent // 100
            for limit in motion._active(engine, actor, "fly_cap"):
                feet = min(feet, limit["ft"])
            with grant_basis(engine, actor):
                if engine._effective_speed(actor) <= 0:
                    feet = 0
        before_keyed = feet
        if apply_keyed:
            feet = max(0, feet + motion.speed_adjustment(engine, actor, movement_mode=mode)) if feet > 0 else 0
            if halved_by_state(engine, actor) or any(m.target_field == 'speed_halved' and m.movement_mode == mode and not m.consumed
                                                     for m in actor.modifiers.values()):
                feet //= 2
        if engine.labyrinth and (limit := engine.ruin(actor, "speed_cap")):
            feet = min(feet, limit)
        return SpeedReading(carry.speed_limit(engine, actor, capped_by_state(engine, actor, feet)), keyed_zero=before_keyed > 0 and feet == 0)
    finally:
        if entered:
            composing().discard(key)


def capped_by_state(engine, actor, feet):
    """The same Speed under what it stands under (the rule word ``speed_at_most``: no Speed of its is higher), and with what is stuck in it."""
    feet = max(min(feet, 5), feet - 5 * len(things(engine, actor)))
    return min([feet, *(row['speed_at_most'] for row in condition_rules(actor, engine=engine) if 'speed_at_most' in row)])


def halved_by_state(engine, actor):
    """Whether a state it bears halves every Speed (the rule word ``speed_halved``)."""
    return any(row.get('speed_halved') for row in condition_rules(actor, engine=engine))


def choose_mode(ctx, row, chooser):
    """Typed speed operations use Needle's shared transactional choice transport."""
    from .needle import ask, checkpoint_id
    subject = ctx.target
    options = [mode for mode in MODES if speed(ctx.engine, subject, mode) > 0]
    return ask(ctx.engine, ctx.intent,
               checkpoint_id(ctx.engine, 'movement-mode', ctx.source, subject.entity_id,
                             row['pre_save_choice']['key']),
               chooser, 'choice:needle.movement_mode', options,
               labels={mode: mode.title() for mode in options}, target_id=subject.entity_id,
               required=True, name=ctx.action.display_name,
               prompt=(f'{ctx.action.display_name}: choose one movement mode for {subject.display_name} '
                       f'before its saving throw. {row.get("choice_prompt", "")}'))
