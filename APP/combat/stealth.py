"""Hiding and finding in a fight.

The 2024 Hide action: a DC 15 Dexterity (Stealth) check while no enemy can see you -- heavily obscured (darkness, a thick
cloud), behind a wall of smoke or darkness, or out of its line of sight. On a success you are Hidden (the Invisible
condition: your attacks have Advantage, attacks against you Disadvantage), and the check's total is the DC to find you.
It ends when you make an attack roll or an enemy finds you: its Search action, a Wisdom (Perception) check against that
total -- with Disadvantage where sound is dimmed (Pure Darkness) -- or, a table ruling, when you end a move in plain view
of an enemy. Senses change who sees whom (combat/senses.py): Darkvision, Blindsight and Truesight within their range, and
a Search finds with no roll a hidden creature its senses reach.
"""

from __future__ import annotations

from typing import Any

from .relation_models import opposed
from .gate2_runtime_models import ActorState

HIDDEN = "condition:typed.hidden"
HIDE_DC = 15


def hidden(actor: ActorState) -> str | None:
    """The instance of its Hidden condition, if it is hidden."""
    return next((iid for iid, condition in actor.conditions.items() if condition.condition_id == HIDDEN), None)


def sees(engine: Any, viewer: ActorState, target: ActorState) -> bool:
    """Whether the shared perception rules let ``viewer`` see ``target``."""
    from . import senses

    return senses.perceives(engine, viewer, target)


def foes(engine: Any, actor: ActorState) -> list[ActorState]:
    return [other for other in engine.state.actors.values() if other.active and opposed(other, actor)]


def watchers(engine: Any, actor: ActorState) -> list[ActorState]:
    """The enemies that could notice it: those who are not unconscious."""
    return [foe for foe in foes(engine, actor) if not any(held.condition_id.endswith("unconscious") for held in foe.conditions.values())]


def concealment_permission(engine: Any, actor: ActorState, inside: str | None = None) -> bool:
    """Live, ability-defined permission to Hide in lesser concealment.

    The same permission prevents movement from revealing an already hidden creature
    while the qualifying concealment remains. It does not bypass Search or senses.
    """
    from . import motion
    from .zones import lesser_concealment

    if inside and inside.startswith("covered "):
        from .event_filters import _in_state
        return _in_state(engine, actor, actor, inside)
    return inside == "obscured" and motion.obscured(engine, actor) or bool(lesser_concealment(engine, actor))


def in_cover(engine: Any, actor: ActorState) -> bool:
    """Every enemy that sees it sees it past cover."""
    return all(engine._cover_bonus_actor_to_actor(foe, actor) for foe in watchers(engine, actor) if sees(engine, foe, actor))


def stalks(engine: Any, actor: ActorState) -> bool:
    """Whether its Stalker talents work: it is Hidden, or a "hidden_also" rule counts what conceals it."""
    from . import motion
    from .zones import _heavy, _inside

    if hidden(actor) is not None:
        return True
    if not motion._rows(engine, actor, "hidden_also"):
        return False
    return (any(c.condition_id == INVISIBLE for c in actor.conditions.values())
            or any(_inside(engine, actor, zone) for zone in _heavy(engine))
            or bool(actor.resources.get(motion.FOCUS, 0)) and motion.obscured(engine, actor))


def watched(engine: Any, actor: ActorState) -> bool:
    """A condition keeps it from hiding within so many feet of whoever set it (rule ``no_hide_near_source_ft``) without Total Cover."""
    for condition in actor.conditions.values():
        feet = ((condition.data or {}).get("rule") or {}).get("no_hide_near_source_ft")
        source = engine.state.actors.get(condition.source_actor_id) if feet else None
        if source and engine._distance_actor_to_actor(source, actor) <= feet and engine._line_of_sight_actor_to_actor(source, actor):
            return True
    return False


def can_hide(engine: Any, actor: ActorState, inside: str | None = None) -> bool:
    """No enemy can see it -- or, with Hide in Darkness, it stands in its own Darkness ("even while clearly visible") --
    and it is not hidden already. An ability may lower the bar with ``inside``: "obscured" (any lightly obscured or dim
    square), "covered" (that, or cover from every enemy that sees it), "anywhere"."""
    from .typed_executor import condition_rules
    if any(rule.get("no_hide") for rule in condition_rules(actor)):
        return False
    if not actor.active or hidden(actor) is not None or hiding_denied(actor, ("visual_concealment", "sound_reliance")) or watched(engine, actor):
        return False
    if inside == "cover_or_ally":
        return in_cover(engine, actor) or any(a is not actor and a.active and a.team_id == actor.team_id
                and engine._distance_actor_to_actor(actor, a) <= 5 for a in engine.state.actors.values())
    if inside == "anywhere" or inside == "covered" and in_cover(engine, actor):
        return True
    return concealment_permission(engine, actor, "obscured" if inside == "covered" else inside) or not any(sees(engine, foe, actor) for foe in watchers(engine, actor))


def veil(engine, viewer, target, *, search=False, sense="sight"):
    """The next veil this observer must pierce. Search tracks each observer separately from physical Stealth."""
    from .zones import actor_inside_zone
    from .typed_executor import bears_mark

    for held in target.conditions.values():
        data = held.data
        if not (data.get("rule") or {}).get("veil") or not (data["rule"].get("viewers") or opposed(viewer, target)):
            continue
        if any(c.condition_id.startswith("condition:typed.exposed.hidden_or_invisible.") and c.source_actor_id == viewer.entity_id
               for c in target.conditions.values()):
            continue
        if search and data["rule"].get("unsearchable"):
            continue
        if (viewers := data["rule"].get("viewers")) and viewer.entity_id not in viewers:
            continue
        if (mark := data["rule"].get("veil_against")) and not bears_mark(viewer, held.source_actor_id, mark):
            continue
        if data["rule"].get("veil_sense", sense) != sense:
            continue
        if data.get("zone_id") and actor_inside_zone(engine, viewer, engine.state.zones[data["zone_id"]]):
            continue
        level, last = data.get("detection", {}).get(viewer.entity_id, (0, None))
        if level < 4 and not (search and last == engine.state.round_number):
            return held


def sign_hidden(viewer, target, kind, *, round_number=None):
    """A hidden sign is not a hidden body. Track Search separately for each observer and sign."""
    if target.conditions and opposed(viewer, target):
        for held in target.conditions.values():
            if (held.data.get("rule") or {}).get("mask") != kind:
                continue
            level, last = held.data.get("detection", {}).get(viewer.entity_id, (0, None))
            if level < {"route": 4, "origin": 3, "prepared": 6, "sound": 5}[kind] and (round_number is None or last != round_number):
                return held


def _signs(engine, actor, foe):
    for kind in ("route", "origin", "prepared", "sound"):
        if layer := sign_hidden(actor, foe, kind, round_number=engine.state.round_number):
            yield layer


def can_search(engine: Any, actor: ActorState) -> bool:
    return actor.active and any(hidden(foe) or veil(engine, actor, foe, search=True) or any(_signs(engine, actor, foe)) for foe in foes(engine, actor))


def reveal(engine: Any, actor: ActorState, source: str, why: str) -> None:
    iid = hidden(actor)
    if iid is None:
        return
    condition = actor.conditions.pop(iid)
    engine._append_event("CONDITION_REMOVED", source, actor_id=actor.entity_id, target_ids=(actor.entity_id,),
                         payload={"condition_id": condition.condition_id, "instance_id": iid, "reason": why})


def _detect(engine, observer, target, layer, bonus, source, searched=None):
    """One check against a veil: a step nearer, two by 5, bare by 10; from step 4 the observer can target the veiled one.
    ``searched``: the round of its own Search, of which it has one."""
    from .source_expressions import numbers_of

    dc = numbers_of(engine, engine.state.actors[layer.source_actor_id])["save_dc"]
    levels = layer.data.setdefault("detection", {})
    old, last = levels.get(observer.entity_id, (0, None))
    modes = search_modes(engine, observer, target)
    roll = _check(engine, observer, bonus, next(iter(modes)) if len(modes) == 1 else "NORMAL", source, "Perception", dc, target)
    margin = roll.total - dc
    mask = layer.data["rule"].get("mask")
    step = old + (margin >= 0) + (margin >= 5)
    level = min(6, max(step, 5 if margin >= 10 else 0)) if mask else 5 if margin >= 10 else min(4, step)
    if mask == "origin" and margin >= 0:
        from .information_results import _direction
        level = max(level, 3 if margin >= 5 else 2)
        fact = target.display_name if level >= 3 else _direction(observer.position, target.position)[1]
        engine._append_event("PASSIVE_TRIGGERED", source, actor_id=observer.entity_id,
                             payload={"log": f"Origin: {fact}.", "audience_actor_ids": [observer.entity_id]})
    levels[observer.entity_id] = (level, searched or last)
    stage = ("Unrevealed", "Presence", "Direction", "Location", "Targetable", "Exposed", "Analyzed")[level]
    engine._append_event("CHECK_ROLLED", source, actor_id=observer.entity_id, target_ids=(target.entity_id,),
                         payload={"actor": roll.model_dump(mode="json"), "dc": dc, "success": margin >= 0, "check": "Perception", "detection": stage})
    return level


def break_veil(engine, actor, when, *, attack=False):
    """A veil can break on movement or a hostile act, either by its own rule or the caster's terms. Each enemy gets a check at once
    against one that outlasts a hostile act."""
    from .ability_checks import ordinary_check_bonus

    for layer in list(actor.conditions.values()):
        kind = (layer.data.get("rule") or {}).get("veil")
        if not kind or kind == "area":
            continue
        caster = engine.state.actors[layer.source_actor_id]
        if kind == "attack" and not attack and when != layer.data["rule"].get("veil_ends"):
            continue
        if kind in (when, "attack") or any(c.source_definition_id == layer.source_definition_id and (c.data.get("rule") or {}).get("veil_ends") == when
                               for c in caster.conditions.values()):
            engine._remove_condition_instance(actor, layer.instance_id, layer.source_definition_id)
        elif when == "hostile":
            for foe in foes(engine, actor):
                if veil(engine, foe, actor) is layer:
                    _detect(engine, foe, actor, layer, ordinary_check_bonus(engine, foe, "WIS", "Perception") or 0, layer.source_definition_id)


def after_move(engine: Any, mover: ActorState) -> None:
    """A hidden creature that ends a move where an enemy can see it is found (table ruling) -- not while it stays in the
    area it hid in with Hide in Darkness."""
    break_veil(engine, mover, "move")
    iid = hidden(mover)
    if iid is None or mover.turn_flags.get("stay_hidden") or concealment_permission(engine, mover, (mover.conditions[iid].data or {}).get("inside")):
        return
    if any(sees(engine, foe, mover) for foe in watchers(engine, mover)):
        reveal(engine, mover, "move", "seen")


def after_attack(engine: Any, actor: ActorState, target: ActorState, hit: bool, source: str) -> None:
    """An attack gives away where it came from, out of hiding or out of the dark (a veil keeps its own secret), unless a "hide_kept"
    rule holds: a miss ("on": "miss", once a turn), or a
    target it dropped ("on": "drop") when no other enemy's passive Perception reaches its Stealth,
    or a target bearing the attacker's mark ("on": "marked", "mark": "Quarry")."""
    from . import motion
    from .ability_checks import ordinary_check_bonus, passive_score
    from .event_filters import _names
    from .target_knowledge import learn, located
    from .typed_executor import bears_mark
    from .typed_reactions import _typed

    break_veil(engine, actor, "hostile", attack=True)
    iid = hidden(actor)
    for row in motion._active(engine, actor, "hide_kept") if iid is not None else ():
        if row.get("of") and not _names(_typed(engine, source)) & set(row["of"]):
            continue
        if row["on"] == "marked" and bears_mark(target, actor.entity_id, row["mark"]):
            return
        if row["on"] == "drop" and hit and target.current_hp <= 0:
            total = int((actor.conditions[iid].data or {}).get("stealth_total") or HIDE_DC)
            if all(passive_score(ordinary_check_bonus(engine, foe, "WIS", "Perception") or 0) < total
                   for foe in foes(engine, actor) if foe is not target):
                return
        if row["on"] == "miss" and not hit and not actor.turn_flags.get("typed_once_turn:hide_kept"):
            actor.turn_flags["typed_once_turn:hide_kept"] = True
            return
    if any((c.data.get("rule") or {}).get("mask") == "origin" and c.source_definition_id == source for c in actor.conditions.values()):
        return
    reveal(engine, actor, source, "attacked")
    if blind := [foe for foe in foes(engine, actor) if not located(engine, foe, actor) and not veil(engine, foe, actor)]:
        learn(engine, blind, actor)


def _check(engine: Any, actor: ActorState, bonus: int, mode: str, source: str, skill: str, dc: int | None = None,
           target: ActorState | None = None):
    from .roll_checkpoints import floored  # a d20 floor on skill checks (Complete Mandala Auspice)

    reason = f"CHECK:{source}:{skill}"
    with engine.d20_scope({"kind": "check", "actor_id": actor.entity_id, "target_id": (target or actor).entity_id, "source_id": source,
                           "reason": reason, "ability": "DEX" if skill == "Stealth" else "WIS", "skill": skill, "dc": dc}):
        roll = engine.roller.d20(modifier=bonus, actor_id=actor.entity_id, reason=reason, mode=mode)
    engine._record_roll(roll)
    return floored(engine, actor, roll, dc)


def hiding_denied(actor: ActorState, basis: tuple[str, ...]) -> bool:
    """Whether held rules deny every sense supporting this hiding attempt.

    Independent visual concealment survives a sound-only denial. Producers of
    exclusively auditory hiding must declare that basis explicitly.
    """
    from .typed_executor import condition_rules

    denied = {sense for row in condition_rules(actor) for sense in row.get("hiding_denied", [])}
    return bool(basis) and set(basis) <= denied


def hide(engine: Any, actor: ActorState, bonus: int, source: str, mode: str = "NORMAL", inside: str | None = None,
         *, basis: tuple[str, ...] = ("visual_concealment", "sound_reliance")) -> bool:
    """The Hide action: a Dexterity (Stealth) check against DC 15."""
    from .typed_executor import check_modes

    if not can_hide(engine, actor, inside) or hiding_denied(actor, basis):
        return False
    from . import motion

    # The one combat Stealth check is made to avoid being found, which this
    # engine models by sight and sound: its detection counterpart (the Search
    # check below) is hearing-sensitive, since muffled sound gives it
    # Disadvantage. Carrying both hazards lets a scoped check mode name
    # either sense (combat/ability_checks.SOUND_RELIANCE) without changing
    # what an unscoped one reaches.
    from .typed_reactions import on_creature_event
    on_creature_event(engine, actor, "starts_hiding", source_id=source)
    modes = check_modes(actor, "DEX", "Stealth", engine=engine, hazards=basis)
    # Denial removes an auditory hiding benefit, not an unrelated Stealth
    # bonus. Keep disadvantages and independently supported Advantage.
    denied_basis = tuple(sense for sense in basis if hiding_denied(actor, (sense,)))
    if denied_basis and "ADVANTAGE" in modes:
        independent = check_modes(actor, "DEX", "Stealth", engine=engine,
                                  hazards=tuple(sense for sense in basis if sense not in denied_basis))
        if "ADVANTAGE" not in independent:
            modes.discard("ADVANTAGE")
    modes.update(m for m in (mode, motion.hide_mode(engine, actor))
                 if m in ("ADVANTAGE", "DISADVANTAGE"))
    roll = _check(engine, actor, bonus, "NORMAL" if len(modes) != 1 else modes.pop(), source, "Stealth", HIDE_DC)
    total, success = roll.total, roll.total >= HIDE_DC
    engine._append_event("CHECK_ROLLED", source, actor_id=actor.entity_id, target_ids=(actor.entity_id,),
                         payload={"actor": roll.model_dump(mode="json"), "dc": HIDE_DC, "success": success, "check": "Stealth"})
    if success:
        data = {"stealth_total": total,
                **({"hiding_basis": ",".join(basis)} if basis != ("visual_concealment", "sound_reliance") else {}),
                **({"inside": "obscured"} if inside in ("obscured", "covered") else
                   {"inside": inside} if inside and inside.startswith("covered ") else {})}
        engine._apply_condition(actor, HIDDEN, source, actor.entity_id, expires_on="UNTIL_REMOVED", data=data)
        for row in motion._active(engine, actor, "hide_shared"):
            near = [ally for ally in engine.state.actors.values() if ally is not actor and ally.team_id == actor.team_id
                    and engine._distance_actor_to_actor(actor, ally) <= row["range_ft"] and can_hide(engine, ally, inside)]
            for ally in near[:actor.proficiency_bonus]:
                engine._apply_condition(ally, HIDDEN, source, actor.entity_id, expires_on="UNTIL_REMOVED", data=dict(data))
    return success


def search_modes(engine: Any, actor: ActorState, target: ActorState | None = None) -> set[str]:
    """Shared by ordinary Search and single-check Sweep; resolve only after all sources."""
    from . import motion, zones
    from .ability_checks import SOUND_RELIANCE
    from .relations import notice
    from .lighting import dim_search
    from .typed_executor import bears_mark, check_modes, condition_rules

    # The engine's Perception check is made by sight and hearing: muffled
    # sound (Pure Darkness) already gives it Disadvantage, so it carries the
    # sound hazard and a scoped check mode may name hearing
    # (combat/ability_checks.SOUND_RELIANCE).
    modes = check_modes(actor, "WIS", "Perception", engine=engine, hazards=(SOUND_RELIANCE,))
    dim = dim_search(engine, actor)  # dim light gives a sight Perception check Disadvantage
    if dim in ("ADVANTAGE", "DISADVANTAGE"):
        modes.add(dim)
    if zones.muffled(engine, actor) or (target is not None and zones.muffled(engine, target)):
        modes.add("DISADVANTAGE")
    if target is not None:
        if zones.veiled_from_outside(engine, actor, target) or any(
                bears_mark(actor, target.entity_id, row["mark"]) for row in motion._active(engine, target, "found_worse")):
            modes.add("DISADVANTAGE")
        noticed = notice(engine, actor, target)  # a captivated searcher, against anyone but its charmer
        if noticed in ("ADVANTAGE", "DISADVANTAGE"):
            modes.add(noticed)
        far = {rule["searched_beyond"]["mode"] for rule in condition_rules(target) if rule.get("searched_beyond")
               and engine._distance_actor_to_actor(actor, target) >= rule["searched_beyond"]["feet"]}
        modes |= far  # "Perception checks from 30+ ft away have Disadvantage"
    return modes


def search(engine: Any, actor: ActorState, bonus: int, source: str) -> list[str]:
    """The Search action: a Wisdom (Perception) check against each hidden enemy's Stealth total; the ones it beats are
    found. Where sound is dimmed around either of them (Pure Darkness) the check has Disadvantage."""
    from .deeds import draw_linked
    draw_linked(engine, actor)
    found = []
    for foe in foes(engine, actor):
        for sign in _signs(engine, actor, foe):
            _detect(engine, actor, foe, sign, bonus, source, engine.state.round_number)
        if layer := veil(engine, actor, foe, search=True):
            level = _detect(engine, actor, foe, layer, bonus, source, engine.state.round_number)
            if level >= 4 and not hidden(foe):
                found.append(foe.entity_id)
        iid = hidden(foe)
        if iid is None:
            continue
        dc = int((foe.conditions[iid].data or {}).get("stealth_total") or HIDE_DC)
        from . import senses

        if senses.finds(engine, actor, foe):
            # Blindsight or Truesight sees it, Tremorsense pinpoints it (proposed ruling, combat/rules/senses.json): found.
            engine._append_event("CHECK_ROLLED", source, actor_id=actor.entity_id, target_ids=(foe.entity_id,),
                                 payload={"dc": dc, "success": True, "check": "Perception", "by_sense": senses.summary(engine, actor)})
            reveal(engine, foe, source, "found")
            found.append(foe.entity_id)
            continue
        modes = search_modes(engine, actor, foe)
        roll = _check(engine, actor, bonus, next(iter(modes)) if len(modes) == 1 else "NORMAL", source, "Perception", dc, foe)
        success = roll.total >= dc
        engine._append_event("CHECK_ROLLED", source, actor_id=actor.entity_id, target_ids=(foe.entity_id,),
                             payload={"actor": roll.model_dump(mode="json"), "dc": dc, "success": success, "check": "Perception"})
        if success:
            reveal(engine, foe, source, "found")
            found.append(foe.entity_id)
    return found


# ------------------------------------------------------------------------------------------------ exposure
# "Cannot benefit from being Hidden or Invisible against you" (Yang's Overexpose, Overbright Trail, Radiant
# Overpressure, Sovereign Yang Incarnation, Court of Unfinished Noon, Noon Reveals the Hidden Work; the Stars
# talents that print the same words), and the moment a creature "becomes Hidden or Invisible" that those
# reactions answer.
#
#     {"type": "exposed", "applies_to": "target", "duration": "until_start_of_next_turn", "benefits":
#      "hidden_or_invisible" | "hidden" | "invisible", "against": "you" | "anyone", "range_ft": 60,
#      "requires_visible_light": false, "light": <mechanic id>}
#
# puts ``condition:typed.exposed`` on the creature, filed under its user (its ``data`` holds what it may not
# benefit from, against whom, and within what range of the user). While it stands, ``masked_conditions``
# (combat/senses.py, read by the engine's attack-mode rule) tells the engine that the creature's Hidden or
# Invisible condition gives no Advantage or Disadvantage in an attack between it and the user (or anyone, for
# ``against: anyone``): an attacker it hides from no longer has Disadvantage, and it gets no Advantage from
# being unseen. It ends at the printed deadline like any condition, and a second one from the same user
# replaces the first.
#
# ``light`` is optional: the mechanic id of a printed light (combat/rules/light_sources.json,
# docs/specs/LIGHTING_SPEC.md §8.2) that this exposure makes the creature shed, because the ability that pays
# for the exposure is the one that prints it (Radiant Overpressure: "The marked creature emits bright light in
# a 10-foot radius..."). The light is the model's own ``condition:typed.light`` on the same clock, so it lasts
# exactly as long as the exposure and carries the curated radii. Absent, an exposure sheds no light.
#
# Also: when a creature gains the Hidden or Invisible condition, the reactions whose trigger is "becomes
# Hidden or Invisible" (kind ``became_hidden``, combat/typed_reactions.on_creature_event) are offered to the
# fighters in range; an enemy's only.
#
# Deterministic and evented: the condition is applied with the engine's own method; the hooks change no
# state of their own. (HIDDEN above is the same id this section used as ``condition:typed.hidden``.)
EXPOSED = "condition:typed.exposed"  # the id of every exposure starts with this; one per kind (what it takes away, against whom), per user
INVISIBLE = "condition:typed.invisible"


def apply(ctx: Any, row: dict[str, Any]) -> None:
    from .typed_executor import effect_subjects, effect_expiry

    for target in effect_subjects(ctx, row, harmful=True):
        if not target.active:
            continue
        benefits, against = str(row.get("benefits") or "hidden_or_invisible"), str(row.get("against") or "you")
        kind = f"{EXPOSED}.{benefits}.{against}"
        expiry = effect_expiry(ctx, row, target, condition=True)
        for iid, held in list(target.conditions.items()):
            if held.condition_id == kind and held.source_actor_id == ctx.actor.entity_id:  # the same exposure by the same user does not stack
                del target.conditions[iid]
                ctx.engine._append_event("CONDITION_REMOVED", ctx.source, actor_id=held.source_actor_id, target_ids=(target.entity_id,),
                                         payload={"condition_id": kind, "instance_id": iid})
        ctx.engine._apply_condition(target, kind, ctx.source, ctx.actor.entity_id, expires_on=expiry,
                                    data={"benefits": benefits, "against": against, "range_ft": int(row.get("range_ft") or 0),
                                          "requires_visible_light": bool(row.get("requires_visible_light")),
                                          "label": f"Cannot benefit from being {benefits.replace('_or_', ' or ').title()} against "
                                                   f"{'anyone' if against == 'anyone' else ctx.actor.display_name}"})
        printed = str(row.get("light") or "")
        if printed:  # "the marked creature emits bright light ..." (Radiant Overpressure): the curated printed light
            from . import light_sources
            from .lighting import LIGHT
            light, named = light_sources.light(printed), light_sources.row(printed)
            if light and named:
                for iid, held in list(target.conditions.items()):  # a re-paid exposure replaces its own light, never stacks one
                    if held.condition_id == LIGHT and held.source_actor_id == ctx.actor.entity_id and held.source_definition_id == ctx.source:
                        ctx.engine._remove_condition_instance(target, iid, ctx.source, expected=held)
                ctx.engine._apply_condition(target, LIGHT, ctx.source, ctx.actor.entity_id, expires_on=expiry,
                                            data={"name": named["name"], "source_id": printed, "magical": light["magical"],
                                                  "bright_ft": light["bright_ft"], "dim_ft": light["dim_ft"]})


def masked(engine: Any, attacker: Any, target: Any) -> dict[str, set[str]] | None:
    """The target's Hidden / Invisible do not count when an exposure names this attacker (or anyone) and it is within the printed range."""
    out: dict[str, set[str]] = {}
    for who, other in ((target, attacker), (attacker, target)):
        for held in who.conditions.values():
            if not held.condition_id.startswith(EXPOSED):
                continue
            data = held.data or {}
            if data.get("against") != "anyone" and held.source_actor_id != other.entity_id:
                continue
            if data.get("requires_visible_light"):
                from .typed_executor import condition_rules

                if any(c.condition_id == "condition:typed.blinded" for c in other.conditions.values()) or \
                        any(rule.get("cant_see") for rule in condition_rules(other)) or not engine._line_of_sight_actor_to_actor(other, who):
                    continue
            reach = int(data.get("range_ft") or 0)
            if reach and engine._distance_actor_to_actor(who, other) > reach:
                continue
            kinds = {"hidden": {HIDDEN}, "invisible": {INVISIBLE}}.get(str(data.get("benefits")), {HIDDEN, INVISIBLE})
            ids = {iid for iid, condition in who.conditions.items() if condition.condition_id in kinds}
            if ids:
                out.setdefault(who.entity_id, set()).update(ids)
    return out or None


def became_hidden(engine: Any, event_type: str, kwargs: dict[str, Any]) -> None:
    if event_type != "CONDITION_APPLIED" or (kwargs.get("payload") or {}).get("condition_id") not in (HIDDEN, INVISIBLE):
        return
    if not getattr(engine, "typed_actor_ids", None):
        return
    from . import typed_reactions

    for target_id in kwargs.get("target_ids") or ():
        subject = engine.state.actors.get(target_id)
        if subject is not None and subject.active:
            typed_reactions.on_creature_event(engine, subject, "became_hidden")
