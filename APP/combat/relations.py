"""Current relations for native combat, recipient rules and AI; GM journal commands.

Riders call relation(engine, actor, other), never compare team identifiers for
friendship. Identifiers remain useful for roster grouping. The same pure query
accepts a sealed DecisionContext. Pair overrides are symmetric and take priority
over team overrides; self is always an ally. A neutral team is neutral to every
other actor by default, including its own members. Attacks never change sides.
"""
from __future__ import annotations

from typing import Any

from .relation_models import RelationChange, Relations

ALLY, ENEMY, NEUTRAL = 'ALLY', 'ENEMY', 'NEUTRAL'
NEUTRAL_TEAM = 'team:neutral'
SOURCE = 'system:combat.relations'


def ordinary_turn(candidates):
    """Shared phase guard for relation filtering in context and controller.

    Setup and accepted follow-up windows must finish before ordinary retreat,
    Dodge and neutral-target policy applies. Uses the existing candidate kinds;
    no new saved field or inferred actor state is needed.
    """
    from .fight_setup import SOURCE as SETUP
    return not any(c.source_definition_id == SETUP or c.kind in
                   {'OPTIONAL_RIDER', 'TAKE_NO_OPTIONAL_ACTION'} for c in candidates)


def relation(engine, a, b):
    """Return ALLY, ENEMY or NEUTRAL without mutating or caching fight state."""
    if a.entity_id == b.entity_id:
        return ALLY
    state = getattr(engine, 'state', engine)
    actors = getattr(state, 'actors', None)
    if isinstance(actors, dict) and a.entity_id in actors:  # the fight itself; the computer player's view of it carries no rules
        for held in actors[a.entity_id].conditions.values():  # a deluded creature's own view: the rule "mistakes" {creature id: "ENEMY"}
            if mistaken := ((held.data or {}).get("rule") or {}).get("mistakes", {}).get(b.entity_id):
                return mistaken
    table = getattr(state, 'relations', None)
    if table is not None:
        left, right = sorted((a.entity_id, b.entity_id))
        value = table.actors.get(left, {}).get(right)
        if value is not None:
            return value
        left, right = sorted((a.team_id, b.team_id))
        value = table.teams.get(left, {}).get(right)
        if value is not None:
            return value
    if NEUTRAL_TEAM in (a.team_id, b.team_id):
        return NEUTRAL
    return ALLY if a.team_id == b.team_id else ENEMY


def enabled(engine):
    """Allegiance rows or a neutral side switch on relation rules; scene evidence alone grants nothing.

    A SCENE_OPPOSITION record lives in its own table and must leave legacy fights (team checks, area
    counts, victory routing) exactly as they were.
    """
    state = getattr(engine, 'state', engine)
    actors = state.actors.values() if isinstance(state.actors, dict) else state.actors
    table = getattr(state, 'relations', None)
    has_allegiance = table is not None and bool(table.teams or table.actors)
    return has_allegiance or any(a.team_id == NEUTRAL_TEAM for a in actors)


def scene_opposition(engine, a, b):
    """The recorded GENUINE/STAGED/UNKNOWN evidence for this pair, or None when none was recorded."""
    table = engine.state.relations
    if table is None:
        return None
    left, right = sorted((a.entity_id, b.entity_id))
    return table.opposition.get(left, {}).get(right)


def genuinely_opposing(engine, a, b):
    """Require explicit current-scene evidence as well as an enemy relation.

    Used by timing/reward consumers that exclude staged hostility. An enemy
    team, attack or display name is not evidence. Missing input stays unknown.
    Evidence comes from the table question asked by Chimera Meridian Network
    (beast_aspects.chimera_swap) or the owner/GM SCENE_OPPOSITION command; it is
    symmetric, replayed, and scoped to this match, never inferred by AI.
    """
    return relation(engine, a, b) == ENEMY and scene_opposition(engine, a, b) == 'GENUINE'


def bystander(engine, actor):
    """Default neutral/mortal noncombatants retreat and Dodge.

    A new enemy immediately restores the ordinary combat policy. Explicit
    creature type 'mortal' is honored; no species or display-name inference.
    """
    if any(a.active and relation(engine, actor, a) == ENEMY for a in engine.state.actors.values()):
        return False
    return actor.team_id == NEUTRAL_TEAM or 'mortal' in actor.creature_types


def validate_change(engine, change):
    state = engine.state
    if state.terminal_result is not None or state.pending_resolution is not None or state.setup_tasks:
        raise ValueError('Finish the current choice or fight setup before changing sides.')
    if change.kind == 'TEAM_RELATION':
        teams = {a.team_id for a in state.actors.values()}
        if not {change.subject, change.other} <= teams:
            raise ValueError('Choose teams present in this fight.')
    elif change.subject not in state.actors or (change.kind in {'ACTOR_RELATION', 'SCENE_OPPOSITION'} and change.other not in state.actors):
        raise ValueError('Choose creatures present in this fight.')
    elif change.kind == 'ACTOR_SIDE' and not change.other.startswith('team:'):
        raise ValueError('A side needs a team identifier.')


def command_candidate(engine, change):
    """A bound GM command, never offered in an actor's or AI's legal menu."""
    from .canonical import canonical_sha256
    from .gate2_runtime_models import CandidateKind
    validate_change(engine, change)
    actor = engine.state.actors[engine.state.current_actor_id]
    candidate = engine._candidate(CandidateKind.ACTION, actor, SOURCE, 'Change sides or relations')
    document = change.model_dump(mode='json')
    return candidate.model_copy(update={
        'candidate_id': 'candidate:' + canonical_sha256([candidate.candidate_id, document])[:24],
        'metadata': {'relation_change': document},
    })


def command_intent(engine, change, *, expected_state_version):
    from .gate2_runtime_models import ActionIntent
    if expected_state_version != engine.state.state_version:
        raise ValueError('The fight changed. Refresh it before changing sides.')
    change = RelationChange.model_validate(change)
    candidate = command_candidate(engine, change)
    return ActionIntent(intent_id=f'relations:{candidate.candidate_id}',
        candidate_id=candidate.candidate_id, decision_id=candidate.decision_id,
        actor_id=candidate.actor_id, state_version=expected_state_version, relation_change=change)


def team_label(engine, team_id, *, exclude=None):
    """Describe a side by its fighters, never by an opaque storage identifier."""
    if team_id == NEUTRAL_TEAM:
        return 'Neutral'
    members = sorted((a for a in engine.state.actors.values()
                      if a.team_id == team_id and a.entity_id != exclude),
                     key=lambda a: (not a.primary_combatant, a.entity_id))
    return f"the side with {members[0].display_name}" if members else 'a new side'


def apply_change(engine, change):
    """Apply one validated command inside the native recorded transaction.

    Existing effects and recipient lists remain intact. Actor pair overrides
    survive a side change; change those pairs explicitly when desired. Owned
    companions do not silently follow an owner: change each creature explicitly.
    """
    validate_change(engine, change)
    if change.kind == 'SCENE_OPPOSITION':
        record_scene_opposition(engine, change.subject, change.other, change.opposition)
        return
    actors = tuple(engine.state.actors.values())
    def opposed():
        return any(relation(engine, a, b) == ENEMY for a in actors for b in actors)
    was_opposed = opposed()
    if change.kind == 'ACTOR_SIDE':
        actor = engine.state.actors[change.subject]
        previous = actor.team_id
        side = team_label(engine, change.other, exclude=actor.entity_id)
        actor.team_id = change.other
        engine._append_event('ACTOR_SIDE_CHANGED', SOURCE, actor_id=actor.entity_id,
            payload={'team_id': actor.team_id, 'previous_team_id': previous,
                     'log': f'{actor.display_name} joins {side} until their side changes again. This costs no action; effects already on creatures stay on them.'})
    else:
        table = (engine.state.relations or Relations()).model_copy(deep=True)
        pairs = table.teams if change.kind == 'TEAM_RELATION' else table.actors
        left, right = sorted((change.subject, change.other))
        pairs.setdefault(left, {})[right] = change.relation
        engine.state.relations = table
        def label(value):
            if change.kind == 'ACTOR_RELATION':
                return engine.state.actors[value].display_name
            return team_label(engine, value)
        wording = {'ALLY': 'allies', 'ENEMY': 'enemies', 'NEUTRAL': 'neutral toward each other'}[change.relation]
        engine._append_event('RELATION_CHANGED', SOURCE,
            payload={**change.model_dump(mode='json'), 'relations_after': table.model_dump(mode='json'),
                     'log': f'{label(left)} and {label(right)} are now {wording} until changed again. This costs no action; effects already on creatures stay on them.'})
    if was_opposed and not opposed():
        from .gate2_runtime_models import TerminalKind
        engine._end_match(TerminalKind.DRAW_SIMULTANEOUS, None, 'No opposing primary combatants remain.')
    else:
        engine._check_victory()


def record_scene_opposition(engine, subject, other, opposition):
    """Store GENUINE/STAGED/UNKNOWN evidence for one pair (symmetric), with a log event.

    Shared by the GM command (apply_change) and the table question Chimera Meridian Network asks
    the owner on a hostile turn end. Costs no action and changes neither sides nor completed actions.
    """
    table = (engine.state.relations or Relations()).model_copy(deep=True)
    left, right = sorted((subject, other))
    table.opposition.setdefault(left, {})[right] = opposition
    engine.state.relations = table
    a, b = (engine.state.actors[x].display_name for x in (left, right))
    wording = {'GENUINE': 'genuinely opposing each other', 'STAGED': 'staging their opposition',
               'UNKNOWN': 'of unknown genuine opposition'}[opposition]
    engine._append_event('RELATION_CHANGED', SOURCE,
        payload={'kind': 'SCENE_OPPOSITION', 'subject': left, 'other': right, 'opposition': opposition,
                 'relations_after': table.model_dump(mode='json'),
                 'log': f'{a} and {b} are {wording} in this fight, until the GM changes this evidence. '
                        'This costs no action and does not change their sides or completed actions.'})


# --------------------------------------------------------------------------------------------------------- charm bars
# Moved from the former ext charm module (ENGINFINAL3); the text below is that module's docstring, verbatim.
"""What a Charmed, Captivated or otherwise "barred" creature may not do, and what ends it early (rider lane 3, 2026-09-29).

The Bible's Beauty text (Core Beauty Rules): a Charmed creature cannot willingly attack you, and damaging it lets it repeat its Wisdom save.
A Captivated creature has Disadvantage on Perception checks to notice anyone other than you, cannot make Opportunity Attacks against anyone other
than you, and takes Psychic damage the first time each turn it targets anyone other than you.

A condition (or the ``creature_bar`` effect's own condition) carries a ``bar`` in its data, put there by the effect that imposed it
(``condition_data`` on a ``condition`` row, typed_executor.block_condition); the creature that imposed it is the condition's source ("you").

  attack            "source": may not attack the source (its attack candidates aimed at it are not offered, nor an opportunity attack against it)
                    "any": may not make attacks at all ("cannot willingly make attacks")
                    "others": may not attack or harm anyone but the source while the source is within reach of that ability
  mark              with attack "source" or "others": the nearest other bearer of this mark of the source's stands for the source
  damaging_saves    with attack "any": nor an ability that forces a saving throw that deals damage
  aimed             true: nor anything else aimed at a single creature
  unless            lifts an additional ban: "harmed_since_turn" -- it or one of its allies was damaged since the end of its last turn
  fragile           ends the condition when damaged: "source" (by the source), "source_side" (by the source or one of the source's allies), "any" (by
                    anyone); "repeat": it repeats its save instead, whoever damages it; "repeat_source": only when the source does
  penalty           {"mode": "DISADVANTAGE", "vs": "others", "first": "turn" | "once"}: Disadvantage on its attack rolls against every creature but the
                    source -- all of them, the first each of its turns ("turn"), or only the first before the condition ends ("once")
  captivated        true (every Captivated carries it, ``captivate``): Disadvantage on its Perception checks to search for a hidden creature other than
                    the source, no Opportunity Attacks against anyone but the source, and ``toll``, the dice of Psychic damage it takes the first
                    time each turn it targets anyone else
  repeat_on_ally_harm  repeats its original save when the source's side damages its ally (Tears Like Pearls)
  immune_on_save    grants immunity to this source ability after a successful repeated save (Beauty That Ends War)
  joins_side       true: the creature fights on the source's side, as one of its Beast Allies, until the condition ends
  ability          the id of one ability it cannot use (choose_effects ``options_from: {"used": ...}`` picks it)
  one_activity     only move OR Action OR Bonus Action on its turn (Overwhelmed by Splendor)
  declare_save     {"ability", "dc", "vs", "perception", "on_success", "immune_until", "passes", "resists", "remedy"}: the first
                    time each turn it targets you with an attack it saves or loses that attack; ``remedy`` "new_target":
                    or aims it at someone else. See "the declaration save" below.
  retaliate        {"damage" and/or "dice": [count, sides], "damage_type", "vs", "first", "no_reaction"}: what it takes when it damages a
                    creature other than you ("vs": "any": anyone at all), each time or the first time a turn; "no_reaction": it also
                    loses its Reaction. See "the judged wound" below.

THE DECLARATION SAVE.  A bar's ``declare_save`` keys, all optional: ``ability`` (default "wis"), ``dc`` (the applier's
Cultivation Save DC; rows omit it and ``declare_dc`` below stamps the caster's own onto the bar when the condition lands, as
``repeat_save`` does), ``vs`` ("others", the default, for a creature other than the applier; "source" for the applier itself),
"anyone" for whomever the bar's bearer aims at), ``perception`` (the attacker must be able to perceive the applier when it declares), ``on_success`` ("end_condition" ends the
bar), ``immune_until`` ("start_of_source_next_turn"), ``resists`` (the ability name immunity is keyed to, when it differs from
the bar's own source), ``beyond_ft`` (only what is aimed farther than this), ``techniques`` (also an ability without an
attack roll that is used on one enemy alone, ``declare_technique``) and ``passes`` (how many successful declarations make the attacker immune).  Which side carries the bar
decides where it is read: a ``vs: "others"`` bar is that creature's own rule about what it declares and is read only when it is
the attacker; a ``vs: "source"`` bar (Awe Before Violence's self aura) is a rule about the creature being attacked and is read
only on the defender.  ``turn_flags`` are the once-each-turn clock.

The save is asked at the attack's declaration -- the engine's ``retarget_attack`` checkpoint, reached by native, typed and
opportunity attacks alike -- because only this checkpoint can change a target before the die is rolled.  With ``remedy``
"new_target" a failure aims the attack at another creature it can legally reach (its player picks which); with none in reach, or
without the remedy, the ``before_attack`` answer turns this one attack into the documented ``{"force_miss": True}`` miss.  The
loss is spent on the attack whose save failed, whoever that attack ends up facing.

THE JUDGED WOUND (AUTO52).  Beauty That Judges: "While judged, the first time on each of its turns that it damages a
creature other than you, it takes Psychic damage equal to your Proficiency Bonus + your key ability modifier".  A bar's
``retaliate`` carries the amount already resolved by ``judged_wound`` (the caster's numbers at the time the condition
landed, stored as an integer on the bar, so it survives a table commit and reload) and the damage type.  It is answered
from ``damage_dealt``, the typed damage pipeline after defences, so the wound is ordinary damage with its own
Resistance, Temporary HP, Concentration check and defeat -- and because it is not raised inside an event hook, the
downstream damage riders still see it.

``creature_bar`` {"applies_to": "target", "bar": {...}, "duration": ..., "label": "..."} puts a bar on a creature that has no Charmed to carry it
("cannot willingly attack you until the start of its next turn"); with ``attack`` "any", ``saves`` also bars every ability that forces a save.  ``if_perceives`` {"effects": [...]} runs the nested effects only for the targets that
can see the creature using the ability ("when a hostile creature starts its turn in the aura and can perceive you, it must make a Wisdom saving throw").  Hooks: ``candidate_allowed``, ``opportunity_allowed``, ``attack_mode``,
``stealth_search_mode``, ``event`` (fragile; a spent "once"), ``turn_start``; nothing new in the framework.
"""


CONDITION = "condition:typed.bar"
CHARMED, CAPTIVATED = "condition:typed.charmed", "condition:typed.captivated"


def bars(actor: Any):
    """(instance id, condition, bar) for each bar on the creature.

    Only a dict is a charm bar. Other conditions may use the same ``bar`` data key for a
    plain string (protection's Ward ``ward_apron`` stores "keep_out" / "no_closer"); those are
    not charm bars and must not reach the ``.get`` calls below (MAINREDGT5)."""
    for instance_id, held in actor.conditions.items():
        bar = (held.data or {}).get("bar")
        if isinstance(bar, dict) and bar and ".suppressed." not in held.condition_id:  # held down, it binds nobody
            yield instance_id, held, bar


def creature_bar(ctx: Any, row: dict[str, Any]) -> None:
    from .typed_executor import _default_subject, effect_expiry

    for subject in _default_subject(ctx, row, harmful=True):
        if subject.active:
            ctx.engine._apply_condition(subject, CONDITION, ctx.source, ctx.actor.entity_id,
                                        expires_on=effect_expiry(ctx, row, subject, condition=True) or "START_OF_SOURCE_NEXT_TURN",
                                        data={"bar": dict(row.get("bar") or {}), "label": str(row.get("label") or "Barred")})


# --------------------------------------------------------------------------------------------------------- what happened lately
def _since(engine: Any, sequence: int, kinds: tuple[str, ...]) -> list[Any]:
    """The events of these kinds after ``sequence`` (a cache per event count: the hooks ask at every decision)."""
    cache = engine.__dict__.setdefault("_bar_events", {})
    stamp = len(engine.events)
    if cache.get("stamp") != stamp:
        cache.clear()
        cache["stamp"] = stamp
    key = (sequence, kinds)
    if key not in cache:
        cache[key] = [event for event in engine.events if event.sequence > sequence and event.event_type in kinds]
    return cache[key]


def _lifted(engine: Any, holder: Any, held: Any, bar: dict[str, Any]) -> bool:
    unless = bar.get("unless")
    if unless == "harmed_since_turn":
        ended = max((event.sequence for event in engine.events if event.event_type == "TURN_ENDED" and event.actor_id == holder.entity_id), default=0)
        allies = {other.entity_id for other in engine.state.actors.values() if other.team_id == holder.team_id}
        return any(_damage(event.payload or {}) > 0 and set(event.target_ids or ()) & allies
                   for event in _since(engine, ended, ("DAMAGE_COMMITTED",)))
    return False


def _rows(action: Any) -> list[dict[str, Any]]:
    from .typed_executor import _walk_rows

    typed = ((action.parameters or {}).get("typed") or {}) if action is not None else {}
    return list(_walk_rows(typed.get("effects") or []))


def _attacks(action: Any) -> bool:
    return any(row.get("type") == "attack" for row in _rows(action))


def _forces_damaging_save(action: Any) -> bool:
    from .typed_executor import has_damage

    rows = _rows(action)
    typed = ((action.parameters or {}).get("typed") or {}) if action is not None else {}
    return any(row.get("type") == "save" for row in rows) and has_damage(typed.get("effects"))


def _spares(engine: Any, actor: Any, source_id: str, candidate: Any, action: Any) -> bool:
    """Whether it is aimed at an enemy, and not at the source although the source is within its reach."""
    aimed = [engine.state.actors.get(target) for target in candidate.target_ids or ()]
    source = engine.state.actors.get(source_id)
    return (source is not None and source.active and source not in aimed and any(who is not None and who.team_id != actor.team_id for who in aimed)
            and engine._distance_actor_to_actor(actor, source) <= max(5, action.range_ft or 0))


def silenced(engine: Any, actor: Any, source: str) -> bool:
    """Whether a bar's ``ability`` keeps the creature from using this ability."""
    from .effect_eligibility import source_ability

    return any(bar.get("ability") == source_ability(engine, source) for _, _, bar in bars(actor))


def _spared(engine: Any, holder: Any, held: Any, bar: dict[str, Any]) -> str | None:
    """The creature the bar is about: whoever laid it, or the other bearer of its mark."""
    if not bar.get("mark"):
        return held.source_actor_id
    from .action_geometry import marked_partner

    partner = marked_partner(engine, held.source_actor_id, bar["mark"], holder)
    return partner.entity_id if partner is not None else None


def gate(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    if action is not None and silenced(engine, actor, action.source_definition_id):
        return False
    for _, held, bar in bars(actor):
        if bar.get("one_activity"):
            from .hold_position import moved_ft

            economy = getattr(getattr(action, "economy", None), "value", None)
            moving = str(getattr(candidate, "kind", "")).split(".")[-1] == "MOVE"
            if (moving and (not actor.action_available or not actor.bonus_action_available)) or (
                    economy == "ACTION" and (not actor.bonus_action_available or moved_ft(engine, actor) > 0)) or (
                    economy == "BONUS_ACTION" and (not actor.action_available or moved_ft(engine, actor) > 0)):
                return False
        if not bar.get("attack") or _lifted(engine, actor, held, bar):
            continue
        if bar["attack"] == "others":
            if _spares(engine, actor, _spared(engine, actor, held, bar), candidate, action):
                return False
            continue
        aimed = bar["attack"] == "any" or _spared(engine, actor, held, bar) in (candidate.target_ids or ())
        if aimed and (_attacks(action) or (bar.get("damaging_saves") and _forces_damaging_save(action)) or
                      bar.get("saves") and any(row.get("type") == "save" for row in _rows(action)) or bar.get("aimed") and len(candidate.target_ids) == 1):
            return False
    return None


def opportunity(engine: Any, reactor: Any, mover: Any) -> bool | None:
    for _, held, bar in bars(reactor):
        if bar.get("captivated") and mover.entity_id != held.source_actor_id:
            return False  # "it cannot make Opportunity Attacks against creatures other than you"
        if bar.get("attack") in ("any", "source") and not _lifted(engine, reactor, held, bar) and (
                bar["attack"] == "any" or mover.entity_id == _spared(engine, reactor, held, bar)):
            return False
    return None


def penalty(ctx: Any, target: Any) -> str | None:
    for instance_id, held, bar in bars(ctx.actor):
        rule = bar.get("penalty")
        if not rule or target.entity_id == held.source_actor_id:
            continue
        source = ctx.engine.state.actors.get(held.source_actor_id)
        if source is not None and not source.active:
            continue
        if rule.get("first") == "turn":
            if ctx.engine.state.current_actor_id != ctx.actor.entity_id:
                continue
            flag = f"bar_first:{instance_id}"
            if ctx.actor.turn_flags.get(flag):
                continue
            ctx.actor.turn_flags[flag] = True
        return str(rule.get("mode") or "DISADVANTAGE")
    return None


def notice(engine: Any, searcher: Any, hidden_foe: Any) -> str | None:
    for _, held, bar in bars(searcher):
        if bar.get("captivated") and hidden_foe.entity_id != held.source_actor_id:
            return "DISADVANTAGE"
    return None


def fragile_damaging_save(ctx: Any, subject: Any, ability: str, named: Any) -> None:
    """Beauty's default fragility includes forcing a damaging save, even if resistance absorbs the resulting damage."""
    if "damaging_save" not in (named or ()):
        return
    for iid, held, bar in list(bars(subject)):
        if held.condition_id != CHARMED:
            continue  # Captivated and non-charm bars end on actual damage, not merely a damaging save.
        source = ctx.engine.state.actors.get(held.source_actor_id)
        if source is not None and (bar.get("fragile") == "source" and ctx.actor.entity_id == source.entity_id or
                                   bar.get("fragile") == "source_side" and ctx.actor.team_id == source.team_id):
            _drop(ctx.engine, subject, iid, held, "bar.damaging_save")


def if_perceives(ctx: Any, row: dict[str, Any]) -> None:
    import copy
    from dataclasses import replace

    from . import stealth
    from .typed_executor import run_effects

    seers = [subject for subject in (list(ctx.targets) or ([ctx.target] if ctx.target else [])) if subject.active and stealth.sees(ctx.engine, subject, ctx.actor)]
    if seers:
        run_effects(replace(ctx, targets=seers, target=seers[0] if len(seers) == 1 else None), copy.deepcopy(row.get("effects") or []))


def _drop(engine: Any, holder: Any, instance_id: str, held: Any, why: str) -> None:
    if instance_id not in holder.conditions:
        return
    del holder.conditions[instance_id]
    engine._append_event("CONDITION_REMOVED", f"system:{why}", actor_id=held.source_actor_id, target_ids=(holder.entity_id,),
                         payload={"condition_id": held.condition_id, "instance_id": instance_id})


def _damage(payload: dict[str, Any]) -> int:
    return int(payload.get("hp_damage") or 0) + int(payload.get("temporary_hp_absorbed") or 0)


def _repeat(engine: Any, holder: Any, iid: str, held: Any) -> None:
    save = (held.data or {}).get("origin_save") or (held.data or {}).get("repeat_save") or {}
    # Event-triggered repeats share the final outcome, removal and transactional
    # choice scopes with turn-triggered repeats. Keep this bar's WIS default.
    engine.resolve_repeat_save(holder, iid, held, {"ability": str(save.get("ability") or "WIS"),
                               "dc": int(save.get("dc") or 10)}, "ALLY_HARM")


def _save_immunity(engine: Any, holder: Any, source: str) -> None:
    from .effect_eligibility import resist_ability_CONDITION as RESIST, source_ability

    for _, held, bar in list(bars(holder)):
        if bar.get("immune_on_save") and held.source_definition_id == source:
            engine._apply_condition(holder, RESIST, source, held.source_actor_id, expires_on="UNTIL_REMOVED",
                data={"ability": source_ability(engine, source), "mode": "immune", "label": "Immune to Beauty That Ends War"})


def _side_follows(engine: Any, event_type: str, kwargs: dict[str, Any]) -> None:
    """A creature under a "joins_side" bar changes sides as the bar begins and returns as it ends."""
    instance_id = kwargs["payload"].get("instance_id")
    for holder in [engine.state.actors[key] for key in kwargs.get("target_ids") or () if key in engine.state.actors]:
        held = holder.conditions.get(instance_id)
        if event_type == "CONDITION_APPLIED" and held is not None and ".suppressed." not in held.condition_id:
            side = engine.state.actors[held.source_actor_id].team_id if any(
                bar.get("joins_side") for key, _, bar in bars(holder) if key == instance_id) else None
        else:
            side = next((event.payload["previous_team_id"] for event in engine.events
                         if event.event_type == "ACTOR_SIDE_CHANGED" and event.payload.get("instance_id") == instance_id), None)
        if side and side != holder.team_id:
            previous, holder.team_id = holder.team_id, side
            engine._append_event("ACTOR_SIDE_CHANGED", SOURCE, actor_id=holder.entity_id,
                                 payload={"team_id": side, "previous_team_id": previous, "instance_id": instance_id,
                                          "log": f"{holder.display_name} now fights on {team_label(engine, side, exclude=holder.entity_id)}."})
            engine._check_victory()


def after_event(engine: Any, event_type: str, kwargs: dict[str, Any]) -> None:
    if event_type in ("CONDITION_APPLIED", "CONDITION_REMOVED"):
        _side_follows(engine, event_type, kwargs)
    if event_type == "DAMAGE_COMMITTED":
        payload = kwargs.get("payload") or {}
        if _damage(payload) <= 0:
            return
        damager = engine.state.actors.get(kwargs.get("actor_id") or "")
        for target_id in kwargs.get("target_ids") or ():
            holder = engine.state.actors.get(target_id)
            for instance_id, held, bar in list(bars(holder)) if holder is not None else ():
                fragile = bar.get("fragile")
                source = engine.state.actors.get(held.source_actor_id)
                if fragile == "repeat" or fragile == "repeat_source" and damager is source:
                    _repeat(engine, holder, instance_id, held)
                elif fragile == "any" or (fragile == "source" and damager is not None and damager.entity_id == held.source_actor_id) or (
                        fragile == "source_side" and damager is not None and source is not None and damager.team_id == source.team_id):
                    _drop(engine, holder, instance_id, held, "bar.damaged")
        targets = [engine.state.actors[t] for t in kwargs.get("target_ids") or () if t in engine.state.actors]
        for holder in list(engine.state.actors.values()):
            for iid, held, bar in list(bars(holder)):
                source = engine.state.actors.get(held.source_actor_id)
                if source is None:
                    continue
                if bar.get("repeat_on_ally_harm") and damager is not None and damager.team_id == source.team_id and any(
                        t.team_id == holder.team_id and t.entity_id != holder.entity_id for t in targets):
                    _repeat(engine, holder, iid, held)
    elif event_type == "INTENT_ACCEPTED":
        _toll(engine, engine.state.actors.get(kwargs.get("actor_id") or ""), set(kwargs.get("target_ids") or ()))
    elif event_type == "ATTACK_ROLLED":
        attacker = engine.state.actors.get(kwargs.get("actor_id") or "")
        for instance_id, held, bar in list(bars(attacker)) if attacker is not None else ():
            if (bar.get("penalty") or {}).get("first") == "once":
                _drop(engine, attacker, instance_id, held, "bar.spent")
    elif event_type == "SAVE_ROLLED" and (kwargs.get("payload") or {}).get("success"):
        holder = engine.state.actors.get(kwargs.get("actor_id") or "")
        if holder is not None:
            rolled = next((event for event in reversed(engine.events) if event.event_type == "SAVE_ROLLED" and event.actor_id == holder.entity_id
                           and (event.payload or {}).get("roll_id") == (kwargs.get("payload") or {}).get("roll_id")), None)
            from .typed_executor import active_save_pending

            # Active saves already grant immunity in their typed on_success
            # branch, after final outcome overrides. Only repeated/legacy saves
            # need this event fallback; do not duplicate the active effect.
            if rolled is not None and not active_save_pending(engine, rolled.source_definition_id, holder.entity_id):
                _save_immunity(engine, holder, rolled.source_definition_id)


def _toll(engine: Any, holder: Any, targets: set[str]) -> None:
    """A Captivated creature that targets anyone but its captor (or itself) pays for it, once a turn."""
    for instance_id, held, bar in list(bars(holder)) if holder is not None else ():
        paid = f"captivated:{held.source_actor_id}"
        if not bar.get("toll") or not targets - {held.source_actor_id, holder.entity_id} or holder.turn_flags.get(paid):
            continue
        holder.turn_flags[paid] = True
        _wound(engine, holder, {"dice": bar["toll"]}, held)


def captivate(ctx: Any, effect: dict[str, Any]) -> dict[str, Any]:
    """What every Captivated carries: the bar itself, with the dice of whoever captivates (rules/typed_conditions.json)."""
    from .typed_executor import rules

    if effect.get("condition") != "captivated":
        return {}
    level = int(ctx.numbers.get("cl") or 1)
    dice = next(row[2:] for row in rules()["conditions"]["captivated"]["toll_by_cl"] if row[0] <= level <= row[1])
    return {"bar": {"captivated": True, "toll": dice, **((effect.get("condition_data") or {}).get("bar") or {})}}


# --------------------------------------------------------------------------------------------------------- the declaration save
DECLARE = "declare_save"
FLAG = "bar_rule"         # actor.turn_flags prefix: the printed "the first time on each of its turns" clock
PASSES = "condition:typed.declaration_passes"


def _flag(instance_id: str) -> str:
    return f"{FLAG}:{instance_id}"


def _pending(instance_id: str) -> str:
    """The loss still owed to the attack being resolved. Cleared as soon as that attack takes it, so a second
    attack with the same source and index that turn is not lost by the first one's failure."""
    return f"{FLAG}_lost:{instance_id}"


def _declarations(engine: Any, attacker: Any, defender: Any) -> list[tuple[Any, str, Any, dict[str, Any]]]:
    """(holder, instance_id, held, rule) for every bar this declaration triggers, the attacker's own bars first.

    A bar rides the creature it was laid on: ``vs: "others"`` (Captivated, Charmed) is that creature's own rule about
    the actions it declares, so it is only read when that creature is the attacker -- being attacked is not a
    declaration. ``vs: "source"`` (a self aura, Awe Before Violence) is a rule about the creature being attacked, so
    it is only read on the defender.
    """
    from .effect_eligibility import resists, source_ability

    out = []
    for holder in (attacker, defender):
        if holder is None or not getattr(holder, "active", True):
            continue
        for instance_id, held, bar in bars(holder):
            rule = bar.get(DECLARE)
            if not isinstance(rule, dict) or held.source_actor_id not in engine.state.actors:
                continue
            aimed = defender is not None and defender.entity_id == held.source_actor_id
            if rule.get("vs") == "anyone":
                if holder is not attacker:
                    continue
            elif str(rule.get("vs") or "others").lower() == "source":
                if not aimed or holder is not defender:
                    continue
            elif aimed or holder is not attacker:
                continue
            if rule.get("beyond_ft") and engine._distance_actor_to_actor(attacker, defender) <= rule["beyond_ft"]:
                continue
            if resists(held.source_actor_id, attacker, source_ability(engine, held.source_definition_id), "immune"):
                continue
            out.append((holder, instance_id, held, rule))
    return out


def _ability_name(engine: Any, held: Any) -> str:
    """The readable name of the ability whose bar this is, for the forced-miss receipt and the condition labels."""
    from .effect_eligibility import source_ability

    printed = source_ability(engine, held.source_definition_id)
    action = next((a for a in engine.action_catalog.values()
                   if str(((a.parameters or {}).get("typed") or {}).get("source") or "") == printed), None)
    name = action.display_name if action is not None else printed
    return name.split("+")[0].split(":")[0].strip()


def _roll(engine: Any, attacker: Any, held: Any, rule: dict[str, Any]) -> bool:
    """The printed saving throw, rolled the way every other save on this table is (modes, bonuses, immunity apply)."""
    if not rule.get("ability"):  # it already failed the save that put this on it
        return True
    dc = int(rule.get("dc") or 10)
    roll = engine._roll_save(attacker, str(rule.get("ability") or "WIS").upper(), dc, held.source_definition_id)
    return roll is None or roll.total < dc


def _immune(engine: Any, subject: Any, held: Any, rule: dict[str, Any], label: str, expires_on: str) -> None:
    from .effect_eligibility import resist_ability_CONDITION as RESIST

    engine._remove_condition(subject, RESIST, held.source_definition_id)
    engine._apply_condition(subject, RESIST, held.source_definition_id, held.source_actor_id, expires_on=expires_on,
                            data={"ability": str(rule.get("resists") or held.source_definition_id), "mode": "immune",
                                  "label": f"Immune to {label}"})


def _tally(engine: Any, attacker: Any, held: Any, rule: dict[str, Any], label: str) -> None:
    """"succeeds on three saving throws against this talent during the same scene becomes immune ... for 24 hours":
    one evented pass per success, so the count survives a table commit and reload without a mutable counter."""
    wanted = max(1, int(rule.get("passes") or 0))
    passes = sorted((c for c in attacker.conditions.values() if c.condition_id == PASSES
                     and c.source_actor_id == held.source_actor_id and c.source_definition_id == held.source_definition_id),
                    key=lambda c: int((c.data or {}).get("count") or 0))
    if any(int((c.data or {}).get("count") or 0) >= wanted for c in passes):
        return
    for old in passes:
        engine._remove_condition(attacker, PASSES, old.source_definition_id)
    count = (int((passes[-1].data or {}).get("count") or 0) if passes else 0) + 1
    engine._apply_condition(attacker, PASSES, held.source_definition_id, held.source_actor_id, expires_on="UNTIL_REMOVED",
                            data={"count": count, "label": f"{label}: {attacker.display_name} has saved against it {count} time(s)"})
    if count >= wanted:
        _immune(engine, attacker, held, rule, label, "UNTIL_REMOVED")  # 24 hours is the rest of the fight


def declare_dc(ctx: Any, subject: Any, effect: dict[str, Any]) -> dict[str, Any] | None:
    """Put the applier's own Cultivation Save DC on a bar's declaration save, as ``repeat_save`` does, so the later
    save is the printed "its own" difficulty however the condition was reached. The only answer for a bar row."""
    bar = ((effect.get("condition_data") or {}).get("bar") or {})
    rule = bar.get(DECLARE)
    if not isinstance(rule, dict):
        return None
    return {"data": {"bar": {**bar, DECLARE: {**rule, "dc": int(ctx.numbers.get("save_dc") or 10),
                                               "resists": str(rule.get("resists") or ctx.typed.get("source") or ctx.source)}}}}


def _new_target(engine: Any, attacker: Any, defender: Any, held: Any, intent: Any, label: str, attack: str | None,
                reach: int | None) -> Any | None:
    """Another enemy this very attack could be aimed at, by the resolver's own tests; the attacker's player picks among several."""
    from .attack_declaration import can_target, legal_target
    from .choice_checkpoints import dynamic_choice

    action = engine.action_catalog.get(attack) if attack else None
    if (held.data["bar"][DECLARE]).get("pick") == "random":  # friend or foe, as a die falls
        from .gate2_runtime_models import DiceSpec

        others = sorted((other for other in engine.state.actors.values() if other is not defender and legal_target(engine, attacker, other, reach)),
                        key=lambda other: other.entity_id)
        if len(others) < 2:
            return others[0] if others else None
        roll = engine.roller.roll(DiceSpec(count=1, sides=len(others)), actor_id=attacker.entity_id, reason=f"RANDOM_TARGET:{held.source_definition_id}")
        engine._record_roll(roll)
        return others[roll.total - 1]
    others = [other for other in engine.state.actors.values()
              if other is not defender and relation(engine, attacker, other) == ENEMY and legal_target(engine, attacker, other, reach)
              and attack and can_target(engine, attacker, other, attack, action=action, range_ft=reach)]
    others.sort(key=lambda other: (engine._effect_distance(attacker, other), other.entity_id))
    if len(others) < 2 or intent is None or attacker.entity_id not in (getattr(engine, "typed_ask_reactors", ()) or ()):
        return others[0] if others else None
    options = [other.entity_id for other in others]
    context = {"actor_id": attacker.entity_id, "action_actor_id": attacker.entity_id, "target_id": defender.entity_id,
               "ability": label, "name": label, "labels": {other.entity_id: f"Attack {other.display_name} instead" for other in others},
               "prompt": f"{label}: {attacker.display_name} fails the Wisdom saving throw and must aim that attack at someone else."}
    _, decision = dynamic_choice(engine, intent, f"TYPED:{label} declaration@{engine.state.event_sequence}:{attacker.entity_id}",
                                 attacker.entity_id, f"choice:{held.source_definition_id}.declaration", context,
                                 spec_override={"option_ids": options, "minimum_selections": 1, "maximum_selections": 1,
                                                "allow_decline": False, "automatic_use": True, "preferred_option_ids": (options[0],)})
    return engine.state.actors[decision.option_ids[0]] if decision is not None and decision.option_ids else others[0]


def _outcome_key(source_id: Any, index: Any) -> str:
    """The clock entry naming this exact attack, so a lost declaration loses only the attack that failed."""
    return f"{source_id}#{int(index or 1)}"


def declaration_redirect(engine: Any, attacker: Any, defender: Any, intent: Any,
                         context: dict[str, Any]) -> dict[str, Any] | None:
    """The printed declaration save, asked once per attacking creature per turn at the attack's own declaration.

    This is the engine's attack-declaration checkpoint (combat/attack_declaration.py), reached by native, typed
    and opportunity attacks alike and the only point before the die is rolled at which the target can change.
    Captivated's printed "it must choose you if legal" therefore really re-aims that attack here instead of
    only being written in a log line, and a loss is recorded for the ``before_attack`` hook to apply.

    It is asked before any ally's "become the attack's target instead" (combat/attack_declaration.py retarget): the
    attacker's own rule settles whom it may aim at, and the ally then answers for the creature the attack now faces.

    Default-inert: no ``declare_save`` bar on the attacker or the declared target answers nothing.
    """
    from . import stealth

    attack = context.get("source_id")
    key = _outcome_key(attack, context.get("attack_index", 1))
    reach = context.get("range_ft")
    for holder, instance_id, held, rule in _declarations(engine, attacker, defender):
        if attacker.turn_flags.get(_flag(instance_id)):
            continue  # already asked on this creature's turn
        if rule.get("perception") and not stealth.sees(engine, attacker, engine.state.actors[held.source_actor_id]):
            continue  # "a creature that can perceive you"
        attacker.turn_flags[_flag(instance_id)] = "asking"
        label = _ability_name(engine, held)
        if _roll(engine, attacker, held, rule):
            other = _new_target(engine, attacker, defender, held, intent, label, attack, reach) if rule.get("remedy") == "new_target" else None
            if other is None and rule.get("pick") == "random":
                continue  # nobody else in reach: the attack goes where it was aimed
            attacker.turn_flags[_flag(instance_id)] = f"{'new_target' if other else 'lost'}@{key}"
            if other is not None:
                engine._append_event("PASSIVE_TRIGGERED", held.source_definition_id, actor_id=attacker.entity_id,
                                     target_ids=(defender.entity_id,),
                                     payload={"declaration_save": True, "target_id": other.entity_id, "remedy": "new_target",
                                              "log": f"{label}: {attacker.display_name} "
                                                     f"aims that attack at {other.display_name} instead of {defender.display_name}."})
                return {"source_id": held.source_definition_id, "target_id": other.entity_id, "cover_bonus": 0}
            attacker.turn_flags[_pending(instance_id)] = key
            engine._append_event("PASSIVE_TRIGGERED", held.source_definition_id, actor_id=attacker.entity_id,
                                 target_ids=(defender.entity_id,),
                                 payload={"declaration_save": True, "target_id": held.source_actor_id,
                                          "remedy": "lost",
                                          "log": f"{label}: {attacker.display_name} fails the saving throw and loses "
                                                 f"that attack against {defender.display_name}."})
            return None
        attacker.turn_flags[_flag(instance_id)] = f"saved@{key}"
        if rule.get("immune_until") == "start_of_source_next_turn":
            _immune(engine, attacker, held, rule, f"{label} until the start of its next turn", "START_OF_SOURCE_NEXT_TURN")
        if str(rule.get("on_success") or "") == "end_condition" and holder is attacker:
            _drop(engine, attacker, instance_id, held, "bar.declare_saved")
        if rule.get("passes"):
            _tally(engine, attacker, held, rule, label)
        break
    return None


def declare_technique(ctx: Any) -> bool:
    """The declaration save of a rule with ``techniques``, for an ability used on one enemy without an attack roll: it goes to the
    creature the failure turns it to, or is lost (False)."""
    engine, actor = ctx.engine, ctx.actor
    asked = {iid: rule for iid, _, bar in bars(actor) if (rule := bar.get(DECLARE)) and rule.get("techniques")}
    if not asked or len(ctx.targets) != 1 or ctx.targets[0] is None or ctx.targets[0].team_id == actor.team_id:
        return True
    source = ctx.action.source_definition_id
    turned = declaration_redirect(engine, actor, ctx.targets[0], ctx.intent, {"source_id": source, "range_ft": ctx.action.range_ft})
    if turned:
        ctx.targets = [engine.state.actors[turned["target_id"]]]
    return not any(actor.turn_flags.pop(_pending(iid), None) for iid in asked)


def _owed_loss(attacker: Any, defender: Any, key: str) -> tuple[str, Any, dict[str, Any]] | None:
    """The (instance id, bar, rule) this exact attack owes a loss to, matched on the recorded clock alone (AUTO52r3f1).

    The loss was decided at the attack's own declaration, where the printed predicate was true: this bar did
    ask this creature, with this attack, and the creature chose to lose it.  Re-deriving that predicate against
    the *current* defender let a later redirection cancel the answer instead of spending it -- when the captive
    chose "lose it" and the charmer's own Defensive Rider then pulled the attack onto the charmer, the
    declaration predicate no longer held (that bar only speaks for attacks aimed away from its applier), so the
    recorded loss was silently dropped, left unspent on the clock, and the charmer was hit by an attack the
    creature had been told it lost.

    So the clock is the authority here, not the predicate: the flag names this bar and this attack, it is only
    ever written by the declaration stage after a real failure and a real choice, and it is cleared the moment
    that one attack takes the loss.  Both carriers are scanned (an ``vs: "others"`` bar rides the attacker, a
    ``vs: "source"`` bar the creature being attacked) exactly as the declaration stage scans them, so a bar that
    qualifies is found wherever it sits -- and a bar that never recorded a loss is still inert.
    """
    for holder in (attacker, defender):
        if holder is None or not getattr(holder, "active", True):
            continue
        for instance_id, held, bar in bars(holder):
            if attacker.turn_flags.get(_pending(instance_id)) != key:
                continue
            rule = bar.get(DECLARE)
            if isinstance(rule, dict):
                return instance_id, held, rule
    return None


def declare(engine: Any, attacker: Any, defender: Any, intent: Any, context: dict[str, Any]) -> dict[str, Any] | None:
    """The printed loss, for the attack whose declaration just failed, as the documented forced-miss outcome.

    The save itself is asked at the attack's declaration (see the module docstring). This hook turns only that
    one recorded "lost" declaration into a miss, for typed, native and opportunity attacks alike, without
    touching the die or the Armor Class, and leaves the menu and every later attack of the turn alone.

    What it matches is the recorded clock entry for this attack (see :func:`_owed_loss`), not a fresh reading of
    the declaration predicate: an attack a redirection has since aimed somewhere else is still the attack whose
    save failed, so a loss the creature chose is honoured whoever the attack ends up facing.
    """
    key = _outcome_key(context.get("source_id"), context.get("attack_index", 1))
    owed = _owed_loss(attacker, defender, key)
    if owed is None:
        return None
    instance_id, held, _rule = owed
    attacker.turn_flags.pop(_pending(instance_id), None)   # this one attack takes the loss, and no other
    return {"force_miss": True, "source_id": held.source_definition_id,
            "label": _ability_name(engine, held)}


# --------------------------------------------------------------------------------------------------------- the judged wound
def _wound(engine: Any, attacker: Any, rule: dict[str, Any], held: Any) -> None:
    """The printed "it takes <damage> <damage_type> damage", as ordinary damage from the caster's own ability."""
    amount = int(rule.get("damage") or 0)
    if rule.get("dice"):
        from .gate2_runtime_models import DiceSpec

        count, sides = rule["dice"]
        roll = engine.roller.roll(DiceSpec(count=count, sides=sides, modifier=0), actor_id=held.source_actor_id, reason="BAR_WOUND")
        engine._record_roll(roll)
        amount += roll.total
    if rule.get("no_reaction"):
        attacker.reaction_available = False
    if amount <= 0 or not attacker.active:
        return
    kind = str(rule.get("damage_type") or "PSYCHIC").upper()
    from .damage_context import delivering, LASTING
    with delivering(engine, held.source_definition_id, hazard=LASTING):
        engine._commit_damage(attacker, amount, kind, held.source_definition_id, held.source_actor_id,
                              getattr(engine, "_active_intent", None), reaction_depth=1)


def judged(ctx: Any, target: Any, amount: int) -> None:
    """"the first time on each of its turns that it damages a creature other than you, it takes ... damage"."""
    damager = ctx.actor
    for instance_id, held, bar in bars(damager):
        rule = bar.get("retaliate")
        if not isinstance(rule, dict) or target is None or (target.entity_id == held.source_actor_id and rule.get("vs") != "any"):
            continue
        if damager.turn_flags.get(_flag(instance_id)) and str(rule.get("first") or "turn") == "turn":
            continue  # "the first time on each of its turns"
        damager.turn_flags[_flag(instance_id)] = True
        _wound(ctx.engine, damager, rule, held)
        break


def judged_wound(ctx: Any, subject: Any, effect: dict[str, Any]) -> dict[str, Any] | None:
    """The printed amount is the caster's own Proficiency Bonus + key ability modifier, resolved once when the
    condition lands and stored as an integer so it survives a table commit and reload. The only answer for a bar row."""
    bar = ((effect.get("condition_data") or {}).get("bar") or {})
    rule = bar.get("retaliate")
    if not isinstance(rule, dict):
        return None
    amount = int(rule.get("flat") or 0) + ctx.formula(rule.get("formula") or "none")
    return {"data": {"bar": {**bar, "retaliate": {**rule, "damage": amount,
                                                  "resists": str(rule.get("resists") or ctx.typed.get("source") or ctx.source)}}}}
