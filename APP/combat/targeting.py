"""The targeting rule, shared by recipients and attacks.

Sight delegates to target_knowledge/senses (the tabletop fog policy). Effect
paths reuse effect_cover.rays' physical geometry, ignoring visual obscurement.
Candidate generation, attack resolution and area origins use this one policy.
"""
from .gate2_runtime_models import DiceSpec
from dataclasses import replace
from functools import lru_cache
import json
from pathlib import Path
from .read_queries import pure, shared_query
from .rule_help import printed_rule_text
from .source_expressions import mechanic_of
from .effect_cover import point, rays
import re
from .motion import activation_geometry as move_attack_geometry
from .attack_reach import maximum, melee
from .shot_geometry import route


@lru_cache(maxsize=1)
def rules():
    return json.loads((Path(__file__).parent / 'rules' / 'targeting.json').read_text())


POLICY_KEYS = ('concealment_miss_percent', 'total_concealment_miss_percent')


def policy(engine):
    """Fight-scoped settings shared by attacks, menus and zone hover cards.

    The creation event binds the configured integers without changing the state
    schema. Saved settings are data, independent of the installed source files.
    Engines without saved history (including portable previews) use rule data.
    """
    bound = None
    for event in reversed(getattr(engine, 'events', ())):
        if event.event_type == 'MATCH_CREATED':
            bound = event.payload.get('targeting_policy')
            break
    return dict(bound if bound is not None else rules())


def remembered_square_label(engine, actor, target):
    """General candidate wording; an optional percentage follows fight policy."""
    percent = policy(engine).get('total_concealment_miss_percent', 0)
    from .attack_modes import presentation_modes
    modes = presentation_modes(engine, actor, target)
    if modes == {'ADVANTAGE', 'DISADVANTAGE'}:
        mode = 'normal roll: your Advantage cancels it'
    elif modes == {'DISADVANTAGE'}:
        mode = 'Disadvantage'
    elif modes == {'ADVANTAGE'}:
        mode = 'Advantage'
    else:
        mode = 'normal roll: no Disadvantage applies'
    label = (f'Attack the square where you last saw {target.display_name} — '
             f'{mode}; a miss if nobody is there')
    if percent > 0:
        label += f'; {percent}% miss chance because you cannot see the target'
    return label


def line_of_effect(engine, actor, *, target=None, destination=None):
    """Any clear footprint ray, including finite-height solid obstacles."""
    starts = engine._effect_volume(actor)
    ends = engine._actor_volume(target) if target is not None else (destination,)
    if target is not None:
        routed = route(engine, actor, target)
        if routed:
            from .gate2_runtime_models import Position
            path = [Position(**p) for p in routed['path']]
            return all(next(rays(engine, (a,), (b,), purpose='effect'), None) is not None
                       for a, b in zip(path, path[1:]))
    # Whatever the ability is: the same two places are asked for by every one of them.
    return shared_query(engine, ('line_of_effect', id(engine.grid), frozenset(map(point, starts)), frozenset(map(point, ends))),
                        lambda: next(rays(engine, starts, ends, purpose='effect'), None) is not None, refs=(engine.grid,))


def through_solid(action):
    """Whether the ability passes through walls and solid ground to its target (record key ``through_solid``)."""
    return bool(((action.parameters or {}).get('typed') or {}).get('through_solid'))


def open_road(actor, target, action):
    """Whether an effect of the target's making on the attacker (rule ``strikes_giver``) lets its melee attacks reach the
    target from anywhere, whatever stands between them, or one of the attacker's on the target (rules ``in_reach_of`` an
    Aspect and ``through_solid``) every art of that Aspect."""
    from .typed_executor import condition_rule_instances
    if action is None:
        return False
    return bool(actor.conditions) and melee(action) and any(
        rule.get("strikes_giver") and held.source_actor_id == target.entity_id for held, rule in condition_rule_instances(actor)) or grasped(actor, target, action)


def grasped(actor, target, action):
    """"Your Wax arts reach it at any distance and around any cover"."""
    from .typed_executor import condition_rule_instances
    aspect = ((action.parameters or {}).get("typed") or {}).get("aspect")
    return bool(aspect and target.conditions) and any(
        rule.get("through_solid") and rule.get("in_reach_of") == aspect and held.source_actor_id == actor.entity_id
        for held, rule in condition_rule_instances(target))


def directional_area_aim(action):
    """Whether a cell selects only the direction of a self-originating area.

    A self-originating line or cone uses its aim cell only to choose a direction;
    the effect itself propagates from the actor and area geometry clips it at
    solid obstacles. A placed line or cone starts at the selected cell, so that
    cell is an actual origin. Explicit typed sight requirements still apply.
    """
    parameters = action.parameters or {}
    typed = parameters.get('typed') or {}
    area = typed.get('area') or {}
    return (area.get('shape') in {'line', 'cone'} and not area.get('placed')
            and typed.get('requires_seen_origin') is not True
            and not typed.get('requires_seen_target')
            and not parameters.get('requires_seen_target'))


def aim_requires_line_of_effect(action):
    """Whether choosing a cell requires a clear effect path to that cell."""
    return not directional_area_aim(action)


def activation_geometry(engine, actor, target, action, *, destination=None):
    """Optional pre-attack movement geometry; knowledge/relations remain native.

    The provider (move_attack) must prove a legal route and an attack from the SAME reachable
    square, with real reach and line of effect. ``destination`` is the known
    square of a remembered target, so no provider reads a hidden creature's
    current position. None preserves ordinary geometry.
    This query is not consulted by actual attack resolution.
    """
    from .dao_image import distance
    from .target_knowledge import is_attack
    if is_attack(action) and (gap := distance(engine, actor, target)) is not None:
        limit = maximum(engine, actor, action)
        return gap < float("inf") and (limit is None or gap <= limit)
    reply = move_attack_geometry(engine, actor, target, action, destination=destination)
    if reply is not None and type(reply) is not bool:
        raise ValueError("activation_target_geometry must return bool or None")
    return reply


@pure
def reason(engine, actor, target, action):
    """Pure recipient denial; self and area recipients are unaffected."""
    from .target_knowledge import perceives_target, is_attack, knowledge, sight_bypassed
    if target is actor or action.target_kind in {'SELF', 'CELL'}:
        return None
    if (actor.summon or {}).get("unbound") and is_attack(action):
        from .target_knowledge import actors_for
        distance = engine._distance_actor_to_actor(actor, target)
        if any(other.active and other is not actor and engine._distance_actor_to_actor(actor, other) < distance
               for other in actors_for(engine, actor)):
            return "It attacks the nearest creature."
    from .stealth import veil
    if veil(engine, actor, target) and not perceives_target(engine, actor, target, action):
        return "Can't target: Search to pierce the veil first."
    bypassed = sight_bypassed(engine, actor, target, action, include_hooks=False)
    if not is_attack(action) and not bypassed and not perceives_target(engine, actor, target, action):
        return "Can't target: no line of sight."
    known = knowledge(engine, actor, target, action)
    if known is None:
        return "Can't target: no line of sight or known square to attack."
    clear = activation_geometry(engine, actor, target, action,
                                destination=known.position if known.mode == 'LAST_OBSERVED' else None)
    if clear is False:
        return "Can't target: no legal move within this ability's movement brings the target within attack reach and line of effect."
    if clear is None and not bypassed and not through_solid(action) and not open_road(actor, target, action):
        clear = (line_of_effect(engine, actor, destination=known.position) if known.mode == 'LAST_OBSERVED'
                 else line_of_effect(engine, actor, target=target))
    if clear is False:
        return "Can't target: no line of effect; a solid obstacle blocks the path."
    return None


def through_mark(actor, target, action):
    """An owned signature can supply distance, but never sight or line of effect."""
    if routes := action.parameters.get("routes"):
        from .typed_executor import condition_rule_instances
        return next((held for held, rule in condition_rule_instances(target) if held.source_actor_id == actor.entity_id
                     and rule.get("reach_once") in routes), None)


@pure
def in_range(engine, actor, target, action, known=None):
    """Recipient and portable range queries measure a remembered aim, never hidden movement."""
    from .target_knowledge import knowledge
    known = known or knowledge(engine, actor, target, action)
    if known is None:
        return False
    if known.mode == 'LAST_OBSERVED':
        approach = activation_geometry(engine, actor, target, action, destination=known.position)
        if approach is not None:
            return approach
        limit = maximum(engine, actor, action)
        return limit is None or engine._effect_distance_to_cell(actor, known.position) <= limit
    approach = activation_geometry(engine, actor, target, action)
    return approach if approach is not None else engine._target_in_range(actor, target, action)


def required_mark(action):
    parameters = getattr(action, 'parameters', None) or {}
    typed = parameters.get('typed') or {}
    if typed.get('target_requires_mark'):
        return typed['target_requires_mark']
    if parameters.get('target_requires_condition'):
        return None  # Explicit reviewed eligibility already has the engine's gate.
    source = mechanic_of(action)
    if not source:
        return None

    match = re.search(r'^Target:\s*One creature(?: within range)? (?:bearing|with) your ([^\n.]+)\.?\s*$',
                      printed_rule_text(source), re.MULTILINE | re.IGNORECASE)
    if not match:
        match = re.search(r'^Choose one creature carrying your ([^\n.]+)\.',
                          printed_rule_text(source), re.MULTILINE | re.IGNORECASE)
    if not match:
        return None
    names = [name.strip().rstrip('.') for name in match.group(1).split(' or ')]
    # Preserve the original named-Mark grammar, also accepting named Trace and
    # Radiance's two printed mark names; never interpret arbitrary target prose.
    if not all(re.fullmatch(r'(?:[\w -]+ (?:Mark|Trace|Imprint)|Glow|Dawnmark)', name, re.I) for name in names):
        return None
    return names[0] if len(names) == 1 else names


def mark_target_contract(action, info):
    import copy

    mark = required_mark(action)
    if not mark or isinstance(mark, list) or (action.parameters or {}).get('target_requires_condition'):
        return None
    from .typed_executor import mark_condition_id

    parameters = copy.deepcopy(action.parameters)
    parameters['typed']['target_requires_mark'] = mark
    parameters['target_requires_condition'] = mark_condition_id(mark, action.owner_id)
    return action.model_copy(update={'parameters': parameters})


def mark_target_admission(engine, actor, candidate, action):
    if (getattr(action, 'parameters', None) or {}).get('target_requires_condition'):
        return None  # Preserve the existing reviewed engine contract.
    mark = required_mark(action)
    if not mark:
        return None
    from .typed_executor import bears_mark

    subjects = [engine.state.actors.get(t) for t in candidate.target_ids]
    names = mark if isinstance(mark, list) else [mark]
    if not subjects or any(t is None or not any(bears_mark(t, actor.entity_id, name) for name in names) for t in subjects):
        return False
    return None


def record_targeting_policy(engine):
    for event in engine.events:
        if event.event_type == 'MATCH_CREATED':
            from .knowledge_policy import KEY, VERSION
            event.payload[KEY] = VERSION
            event.payload['targeting_policy'] = {key: rules().get(key, 0) for key in POLICY_KEYS}
            return


def concealment_percent(engine, actor, target):
    """Optional fight-bound visual concealment check; absent/zero is inert."""
    from .target_knowledge import can_see
    from . import senses, zones
    configured = policy(engine)
    if not any(configured.get(key, 0) for key in POLICY_KEYS):
        return 0
    if not can_see(engine, actor, target):
        return configured.get('total_concealment_miss_percent', 0)
    if senses.perceives_without_sight(engine, actor, target):
        return 0
    from .effect_cover import in_cloud
    if in_cloud(engine, target, actor):
        return configured.get('concealment_miss_percent', 0)
    for zone in concealment_zones(engine):
        profile = zone.trigger_profile
        lightly_obscured = (profile.get('lightly_obscured') is True or profile.get('obscured') == 'light'
                            or (profile.get('visual') or {}).get('light') == 'dim')
        if lightly_obscured and zones._inside(engine, target, zone):
            return configured.get('concealment_miss_percent', 0)
        if (actor.entity_id in profile.get('lightly_obscured_viewer_ids', ())
                and zones._inside(engine, target, zone)):
            return configured.get('concealment_miss_percent', 0)
        # Smoke's chosen allies see its heavy veil as lightly obscured.
        if profile.get('obscured') == 'heavy' and profile.get('team_sees') and zones._inside(engine, target, zone):
            owner = engine.state.actors.get(zone.owner_id)
            if owner is not None and owner.team_id == actor.team_id and actor.entity_id != owner.entity_id:
                return configured.get('concealment_miss_percent', 0)
    return 0


def concealment_zones(engine):
    """Active stored, map and hook zones, regardless of their producer's kind.

    Only attack resolution calls this query; it adds no table-refresh work.
    Deduplicate typed stored zones already included by the shared zone query.
    """
    from . import zones
    represented = {zone.zone_id: zone for zone in zones.typed_zones(engine)}
    represented.update((zone.zone_id, zone) for zone in engine.state.zones.values() if zone.active)
    return represented.values()


def concealment_missed(engine, actor, target, source, index=1):
    """One evented percentile roll per attack attempt, before its d20 roll."""
    percent = concealment_percent(engine, actor, target)
    if not percent:
        return False
    roll = engine.roller.roll(DiceSpec(count=1, sides=100, modifier=0),
                              actor_id=actor.entity_id, reason='CONCEALMENT_MISS_CHANCE')
    engine._record_roll(roll)
    missed = roll.total <= percent
    from .target_knowledge import can_see
    engine._append_event('PASSIVE_TRIGGERED', source, actor_id=actor.entity_id,
        target_ids=(target.entity_id,), payload={'roll_id': roll.roll_id, 'attack_index': index,
        'miss_chance_percent': percent, 'missed': missed,
        'log': f'{actor.display_name} attacks {target.display_name} with {percent}% miss chance '
               f'because the target is {"unseen" if not can_see(engine, actor, target) else "partly obscured"}: '
               f'rolled {roll.total} out of 100; ' + ('the attack misses before the attack roll.' if missed else 'make the attack roll.')})
    return missed


def attack_line_of_effect(engine, actor, target, source):
    """Area attacks need effect to their origin; area selection clips propagation.

    Creature attacks use the defender ray. CELL Aspects use the chosen cell;
    self emanations and directional areas originate at the acting source.
    """
    action = engine.action_catalog.get(source)
    if action is not None and action.target_kind in {'SELF', 'CELL'}:
        area = (action.parameters.get('typed') or {}).get('area') or {}
        if area.get('size_ft') or action.radius_ft is not None:
            from .action_geometry import point
            candidate = getattr(engine, '_active_candidate', None)
            origin = point(engine, actor)
            if (area.get('shape', 'sphere') not in {'line', 'cone', 'wall'}
                    and candidate is not None and candidate.actor_id == actor.entity_id
                    and candidate.source_definition_id == source and candidate.destination is not None):
                origin = candidate.destination
            return line_of_effect(engine, actor, destination=origin)
    from .dao_image import distance
    if (gap := distance(engine, actor, target)) is not None:
        return gap < float("inf")
    return action is not None and through_solid(action) or open_road(actor, target, action) or line_of_effect(engine, actor, target=target)


def attack_missed(engine, actor, target, source, index=1, *, spec=None):
    """Native and portable final targeting checkpoint; no d20 on failure.

    An optional transient spec['before_attack_d20'] callback receives
    (engine, actor, target, spec) only after all targeting checks pass. It may
    shape that upcoming roll or pause for consent; absent callbacks are inert.
    This seam is shared by every typed attack, never persisted in fight state.
    """
    from .target_knowledge import location_missed
    if location_missed(engine, actor, target, source, index):
        return True
    if not attack_line_of_effect(engine, actor, target, source):
        engine._append_event('PASSIVE_TRIGGERED', source, actor_id=actor.entity_id,
            payload={'log': 'The attack misses: a solid obstacle blocks line of effect.'})
        return True
    missed = concealment_missed(engine, actor, target, source, index)
    if missed and spec is not None:
        spec['concealment_missed'] = True  # An actual miss, with no attack d20.
    if not missed and spec is not None and spec.get('before_attack_d20'):
        spec['before_attack_d20'](engine, actor, target, spec)
    return missed


# --- Willing-target consent ---

def willing_non_allies(info):
    """Opt-in any-willing-creature targeting, preserving the ally/self action."""
    actions = []
    for action in info["actions"]:
        typed = (action.parameters or {}).get("typed") or {}
        rows = [row for row in typed.get("effects") or []
                if row.get("type") == "choose_willing" and row.get("target_only") and row.get("allow_hostile_target")]
        if action.target_kind != "ALLY_OR_SELF" or not rows:
            continue
        actions.append(action.model_copy(update={
            "source_definition_id": action.source_definition_id + "#willing_non_ally",
            "display_name": action.display_name + " (willing creature)",
            "target_kind": "HOSTILE_ENTITY", "parameters": dict(action.parameters)}))
    return actions or None


def willing_options(engine, intent, checkpoint, reactor_id, choice_id, context):
    if choice_id not in ("choice:willing.targets", "choice:willing.consent", "choice:willing.optional") or not context.get("willing_options"):
        return None
    return {"option_ids": context["willing_options"], "minimum_selections": 1,
            "maximum_selections": 1, "allow_decline": True, "automatic_use": True,
            "preferred_option_ids": context["preferred"]}


def _pick(engine, intent, chooser, kind, options, labels, preferred, prompt, ability, actor_id):
    """Put one ``choice:willing.*`` question to ``chooser`` and read the answer. The single place this
    transport is called, so ``choose_willing`` and ``asks_consent`` cannot drift apart."""
    if intent is None or not hasattr(engine, "_gate4_reaction_cache"):
        return preferred[:1]
    prefix = "TYPED:" if chooser.entity_id in getattr(engine, "typed_ask_reactors", ()) else "CHOICE:"
    checkpoint = f"{prefix}{ability} {kind}@{engine.state.event_sequence}:{chooser.entity_id}"
    context = {"actor_id": actor_id, "target_id": chooser.entity_id,
               "ability": ability, "willing_options": options,
               "labels": labels, "preferred": preferred, "prompt": prompt}
    decision = engine._reaction_decision(intent, checkpoint, chooser.entity_id,
                                         f"choice:willing.{kind}", context=context)
    if decision is None:
        return preferred[:1]
    return [] if decision.selection == "DECLINE" else list(decision.option_ids)


def _choose(ctx, chooser, kind, options, labels, preferred, prompt):
    return _pick(ctx.engine, ctx.intent, chooser, kind, options, labels, preferred, prompt,
                 ctx.action.display_name, ctx.actor.entity_id)


def asks_consent(engine, intent, subject, ability, prompt, *, prefer_accept, asker=None):
    """Whether ``subject`` consents to a beneficial offer named by ``ability``. True only on an explicit accept.

    The shared consent transport of this module, for a plug-in that has to read a recipient's answer outside a
    typed effect row. "Willing" and "unwilling" in a printed rule are the affected creature's answer, so it is
    asked of that creature rather than guessed from which side it stands on: an AI-controlled subject decides
    for itself (an allied asker is accepted and a hostile one refused -- the default ``choose_willing`` already
    uses), and a player controlling it is asked, on its own turn and on somebody else's. With no choice
    transport at all (a headless probe) ``prefer_accept`` stands.

    ``asker`` is the creature making the offer; it rides the question as its subject so the table names who is
    asking, and defaults to ``subject`` itself.

    Used for Puppet-Line Correction ("If the creature is willing, it adds your
    Proficiency Bonus to the roll. If the creature is unwilling, it makes a Wisdom saving throw.") and for Borrow
    the Ally's Arm ("A willing ally connected to one of your Thread Lines...").
    """
    return _pick(engine, intent, subject, "consent", ["accept", "refuse"],
                 {"accept": "Accept", "refuse": "Refuse"},
                 ["accept" if prefer_accept else "refuse"], prompt, ability,
                 asker.entity_id if asker is not None else subject.entity_id) == ["accept"]


def choose_willing(ctx, row):
    """Ask consent of everyone the ability is aimed at (``target_only``), or of one creature the user picks, then run its effects on each."""
    engine, me = ctx.engine, ctx.actor
    if row.get("target_only"):
        subjects = [ctx.target] if ctx.target else ctx.targets or [me]
    else:
        subjects = sorted(engine.state.actors.values(), key=lambda a: (a is not me, a.entity_id))
    # Out of the row's own range_ft (a target_only Touch reach can be longer) nothing is applied.
    subjects = [a for a in subjects if a.active and engine._distance_actor_to_actor(me, a) <= int(row["range_ft"])]
    if not row.get("target_only"):
        picked = _choose(ctx, me, "targets", [a.entity_id for a in subjects], {a.entity_id: a.display_name for a in subjects}, [me.entity_id],
                         f"{me.display_name} uses {ctx.action.display_name}: choose yourself or one willing creature.")
        subjects = [a for a in subjects if a.entity_id in picked[:1]]
    for subject in subjects:
        _offer(ctx, row, subject)


def _offer(ctx, row, subject):
    from .typed_executor import run_effects

    scoped = replace(ctx, targets=[subject], target=subject)
    if subject is not ctx.actor and not (row.get("requires_state") == "passenger" and
            (subject.life_state or any(c.condition_id.endswith(".unconscious") for c in subject.conditions.values()))):
        accepted = _choose(ctx, subject, "consent", ["accept", "refuse"],
                           {"accept": f"Accept: {ctx.actor.display_name} uses {ctx.action.display_name} on {subject.display_name}",
                            "refuse": f"Refuse: {subject.display_name} is not affected by {ctx.action.display_name}"},
                           ["accept" if subject.team_id == ctx.actor.team_id else "refuse"],
                           f"{ctx.actor.display_name} uses {ctx.action.display_name} on {subject.display_name}: accept or refuse?"
                           + (f" {row['consent_text']}" if row.get("consent_text") else ""))
        if accepted != ["accept"]:
            save = row.get("unwilling_save")
            if save:
                run_effects(scoped, [{"type": "save", "ability": str(save.get("ability") or "CON").upper(), "applies_to": "target",
                                      "evidence": str(save.get("evidence") or ""), "on_fail": list(row.get("effects") or []),
                                      "on_success": list(save.get("on_success") or [])}])
            return
    run_effects(scoped, _willing_rows(row))


def _willing_rows(row):
    """The rows the willing branch runs: the printed repeat save belongs to the refusal branch.

    Only a row carrying ``unwilling_save`` made anyone save at all -- its own printed refusal path --
    so only such a row drops ``repeat_save`` here: "a target that was never made to save has no save
    to repeat", while a refusing target keeps it ("an unwilling target repeats the saving throw"). A
    row without that key is the plain consent case, where every field of its effects is left exactly
    as authored: a consented effect may legitimately carry a condition with its own recurring save,
    and that escape mechanism is none of this module's business to delete.
    """
    rows = row.get("effects") or []
    if not row.get("unwilling_save"):
        return list(rows)
    return [{key: value for key, value in effect.items() if key != "repeat_save"}
            if isinstance(effect, dict) and effect.get("repeat_save") else effect for effect in rows]


def optional_recipient(ctx, row):
    """Ask the affected recipient whether to apply a beneficial optional effect.

    Used by Harmonic Healing Tone; no prompt when its relevant condition is absent.
    """
    from .typed_executor import run_effects

    subject = ctx.target
    if subject is None or not any(c.condition_id == row["condition_id"] for c in subject.conditions.values()):
        return
    chosen = _choose(ctx, subject, "optional", ["accept"], {"accept": row["label"]}, ["accept"],
                     f"{ctx.actor.display_name} uses {ctx.action.display_name} on {subject.display_name}: {row['label']}?")
    if chosen:
        run_effects(ctx, row.get("effects") or [])
