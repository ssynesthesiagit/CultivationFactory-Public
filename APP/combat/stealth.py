"""Hiding and finding in a fight (owner 2026-09-27: "i dont see a way to do a stealth check").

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
    return [other for other in engine.state.actors.values() if other.active and other.team_id != actor.team_id]


def in_own_area(engine: Any, actor: ActorState, name: str | None) -> bool:
    """Whether it stands inside an area of its own of that kind (Hide in Darkness: "inside an area of your Darkness")."""
    from . import senses, zones

    if name and not senses.meld_active(engine, actor, "TAL_DARK_HIDE_IN_DARKNESS"):
        return False  # Hide in Darkness is a Meld: only while this fighter has Hide in Darkness's own Meld active. Several Melds may
                      # be active at once (owner 2026-09-29 struck the one-Meld rule); this asks only about this one (combat/senses.py).
    return bool(name) and any(zone.owner_id == actor.entity_id and str(zone.trigger_profile.get("name") or "").lower() == str(name).lower()
                              and zones._inside(engine, actor, zone) for zone in zones.typed_zones(engine))


def concealment_permission(engine: Any, actor: ActorState, inside: str | None = None) -> bool:
    """Live, ability-defined permission to Hide in lesser concealment.

    The same permission prevents movement from revealing an already hidden creature
    while the qualifying concealment remains. It does not bypass Search or senses.
    """
    from .zones import lesser_concealment

    return in_own_area(engine, actor, inside) or bool(lesser_concealment(engine, actor))


def can_hide(engine: Any, actor: ActorState, inside: str | None = None) -> bool:
    """No enemy can see it -- or, with Hide in Darkness, it stands in its own Darkness ("even while clearly visible") --
    and it is not hidden already."""
    if not actor.active or hidden(actor) is not None:
        return False
    return concealment_permission(engine, actor, inside) or not any(sees(engine, foe, actor) for foe in foes(engine, actor))


def can_search(engine: Any, actor: ActorState) -> bool:
    return actor.active and any(hidden(foe) for foe in foes(engine, actor))


def reveal(engine: Any, actor: ActorState, source: str, why: str) -> None:
    iid = hidden(actor)
    if iid is None:
        return
    condition = actor.conditions.pop(iid)
    engine._append_event("CONDITION_REMOVED", source, actor_id=actor.entity_id, target_ids=(actor.entity_id,),
                         payload={"condition_id": condition.condition_id, "instance_id": iid, "reason": why})


def after_move(engine: Any, mover: ActorState) -> None:
    """A hidden creature that ends a move where an enemy can see it is found (table ruling) -- not while it stays in the
    area it hid in with Hide in Darkness."""
    iid = hidden(mover)
    if iid is None or concealment_permission(engine, mover, (mover.conditions[iid].data or {}).get("inside")):
        return
    if any(sees(engine, foe, mover) for foe in foes(engine, mover)):
        reveal(engine, mover, "move", "seen")


def _check(engine: Any, actor: ActorState, bonus: int, mode: str, source: str, skill: str, dc: int | None = None):
    from .ext.d20_floor import floored
    from . import ext  # a d20 floor on skill checks (Complete Mandala Auspice, combat/ext/d20_floor.py)

    roll = engine.roller.d20(modifier=bonus, actor_id=actor.entity_id, reason=f"CHECK:{source}:{skill}", mode=mode)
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
                **({"inside": inside} if in_own_area(engine, actor, inside) else {})}
        engine._apply_condition(actor, HIDDEN, source, actor.entity_id, expires_on="UNTIL_REMOVED", data=data)
    return success


def search_modes(engine: Any, actor: ActorState, target: ActorState | None = None) -> set[str]:
    """Shared by ordinary Search and single-check Sweep; resolve only after all sources."""
    from . import zones
    from .ability_checks import SOUND_RELIANCE
    from .ext.charm_rules import notice
    from .lighting import dim_search
    from .typed_executor import check_modes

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
        noticed = notice(engine, actor, target)  # a captivated searcher, against anyone but its charmer
        if noticed in ("ADVANTAGE", "DISADVANTAGE"):
            modes.add(noticed)
    return modes


def resolved_search_mode(engine: Any, actor: ActorState, target: ActorState | None = None) -> str:
    """Cancel opposing modes once, including target-qualified protections."""
    modes = search_modes(engine, actor, target)
    return next(iter(modes)) if len(modes) == 1 else "NORMAL"


def pending_search_modes(engine: Any, actor: ActorState, target: ActorState, source: str) -> set[str]:
    """The modes of a Search check that will actually roll (``source`` names the Search).

    No engine rule adds a pre-roll target response, so this is search_modes; callers
    that roll keep using this name.
    """
    return search_modes(engine, actor, target)


def search_roll_view(roll: Any, mode: str) -> Any:
    """Single-check Search consumers reuse dice, never reroll for a different target.

    A normal view uses the first die; Advantage/Disadvantage uses the max/min.
    Preserve any total adjustment made by the shared d20 rewrite callback.
    Consumers apply skill floors after selecting their view.
    """
    if mode == roll.mode:
        return roll
    natural = roll.dice[0] if mode == "NORMAL" else (max(roll.dice) if mode == "ADVANTAGE" else min(roll.dice))
    original = roll.dice[0] if roll.mode == "NORMAL" else (max(roll.dice) if roll.mode == "ADVANTAGE" else min(roll.dice))
    if roll.natural_result != original:
        natural = int(roll.natural_result)  # a shared rewrite replaces the check, not just one target's view
    delta = roll.total - int(roll.natural_result or 0) - roll.modifier
    discarded = () if mode == "NORMAL" else (min(roll.dice) if mode == "ADVANTAGE" else max(roll.dice),)
    return roll.model_copy(update={"mode": mode, "natural_result": natural,
                                  "total": natural + roll.modifier + delta, "discarded": discarded})


def search(engine: Any, actor: ActorState, bonus: int, source: str) -> list[str]:
    """The Search action: a Wisdom (Perception) check against each hidden enemy's Stealth total; the ones it beats are
    found. Where sound is dimmed around either of them (Pure Darkness) the check has Disadvantage."""
    found = []
    for foe in foes(engine, actor):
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
        modes = pending_search_modes(engine, actor, foe, source)
        roll = _check(engine, actor, bonus, next(iter(modes)) if len(modes) == 1 else "NORMAL", source, "Perception", dc)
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
    from .typed_executor import _default_subject, effect_expiry

    for target in _default_subject(ctx, row, harmful=True):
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
