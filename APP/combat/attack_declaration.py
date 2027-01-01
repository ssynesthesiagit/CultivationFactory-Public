"""Attack declaration checkpoint shared by typed, fixture and C3 attacks."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from .relation_models import opposed


def can_target(engine, actor, target, source_id, *, action=None, effect=None, typed_profile=None, range_ft=None):
    """Voluntary attack-recipient query for Challenge and reaction consumers.

    Supply the actual typed profile for generic reactions; the catalog entry may
    only describe their activation. The transient attack copy never changes the
    catalog or profile. Forced redirection retains its separate existing rules.
    """
    from copy import deepcopy
    from .gate2_runtime_models import ActionDefinition, EconomyKind
    from .recipients import allowed

    if typed_profile is not None and (type(range_ft) is not int or range_ft < 0):
        raise ValueError('a typed attack recipient query requires its actual range')
    action = action if action is not None else engine.action_catalog.get(source_id)
    if action is None:
        if typed_profile is None:
            return False
        action = ActionDefinition(source_definition_id=source_id, display_name='Reaction attack',
            owner_id=actor.entity_id, economy=EconomyKind.REACTION, resolution_kind='TYPED', target_kind='HOSTILE_ENTITY')
    actual_typed = typed_profile if typed_profile is not None else action.parameters.get('typed') or {}
    effect = effect or {}
    if range_ft is None:
        if actual_typed.get('reaction_attack'):
            from .typed_reactions import attack_reaches
            if not attack_reaches(engine, actor, target, effect, actual_typed.get('reaction_range_ft')):
                return False
        else:
            reach = action.range_ft if action.range_ft is not None else action.reach_ft
            if reach is not None:
                range_ft = max(int(reach), int(actual_typed.get('range_ft') or 0), int(actual_typed.get('long_range_ft') or 0))
    if typed_profile is not None:
        # The attack payload, not the reaction activation's SELF/ALLY descriptor.
        action = action.model_copy(deep=True, update={'target_kind': 'HOSTILE_ENTITY', 'resolution_kind': 'TYPED',
            'parameters': {**deepcopy(action.parameters), 'typed': deepcopy(typed_profile)}})
    if range_ft is not None:
        action = action.model_copy(update={'range_ft': range_ft, 'reach_ft': None})
    if not allowed(engine, actor, target, action):
        return False
    from .gate2_runtime_models import CandidateKind
    kind = {EconomyKind.ACTION: CandidateKind.ACTION, EconomyKind.REACTION: CandidateKind.REACTION}.get(action.economy, CandidateKind.BONUS_ACTION)
    candidate = engine._candidate(kind, actor, source_id, action.display_name, target_ids=(target.entity_id,))
    from .action_legality import vetoed
    return not vetoed(engine, actor, candidate, action)


def declare(engine, actor, target, source, intent, index=1, *, range_ft=None, context=None):
    trigger = {**(context or {}), "actor_id": actor.entity_id, "target_id": target.entity_id,
               "source_id": source, "attack_index": index, "range_ft": range_ft}
    # Typed callers supply their future resolver spec explicitly. Native callers
    # own a declaration scratch frame bounded by the existing roll_context_end.
    if "attack_spec" not in trigger:
        from .attack_provenance import declaration_spec

        trigger["attack_spec"] = declaration_spec(engine, actor, source, index)
    answer = retarget(engine, actor, target, intent, trigger)
    if answer is None:
        return target, 0
    if not isinstance(answer, dict):
        raise ValueError("attack redirection must return a mapping or None")
    redirected = engine.state.actors.get(answer.get("target_id"))
    cover = answer.get("cover_bonus", 0)
    if not isinstance(answer.get("source_id"), str) or not answer["source_id"]:
        raise ValueError("redirection requires a source_id")
    if (redirected is None or not redirected.active or redirected.entity_id == actor.entity_id
            or not engine._line_of_sight_actor_to_actor(actor, redirected)
            or (range_ft is not None and engine._effect_distance(actor, redirected) > answer.get("within_ft", range_ft))):
        raise ValueError("illegal redirected attack target")
    if type(cover) is not int or cover not in {0, 2, 5}:
        raise ValueError("redirection cover must be 0, 2 or 5")
    engine._append_event("ATTACK_RETARGETED", answer["source_id"], actor_id=actor.entity_id,
        target_ids=(redirected.entity_id,), payload={"original_target_id": target.entity_id,
            "attack_source_id": source, "attack_index": index, "cover_bonus": cover})
    return redirected, cover


# --- Who the attack is aimed at when it is rolled ---
# Two rules can change that, in this order. A declaration save (combat/relations.py declaration_redirect) says whom the
# attacker may aim at. Then an ally of the creature it is aimed at may answer with "become the attack's target instead":
# an ``ally_attacked`` row whose effects hold ``redirect_attack``.


def legal_target(engine: Any, attacker: Any, target: Any, range_ft: int | None) -> bool:
    """An active creature that is not the attacker, in sight, and within the attack's range or reach."""
    return (target is not None and target.active and target.entity_id != attacker.entity_id
            and bool(engine._line_of_sight_actor_to_actor(attacker, target))
            and (range_ft is None or engine._distance_actor_to_actor(attacker, target) <= range_ft))


def retarget(engine: Any, attacker: Any, defender: Any, intent: Any, context: dict[str, Any]) -> dict[str, Any] | None:
    from .relations import declaration_redirect

    if getattr(engine, "_redirection_busy", False):
        return None
    engine._redirection_busy = True  # an attack made by an answer to a redirection is not itself redirected again
    try:
        forced = declaration_redirect(engine, attacker, defender, intent, context)
        aimed_at = engine.state.actors[forced["target_id"]] if forced else defender
        return take_the_attack(engine, attacker, aimed_at, intent, context) or forced
    finally:
        engine._redirection_busy = False


def who_else(engine: Any, holder: Any, aimed: Any, maker: Any, onto: dict[str, Any]) -> list[Any]:
    """Who else it could be aimed at: every creature but its maker in all the states ``is`` lists as the holder sees it, in the maker's
    sight; the one with the fewest Hit Points first. ``random``: the creature it is aimed at is among them."""
    from .event_filters import _in_state

    return sorted((who for who in engine.state.actors.values() if who.active and who is not maker and (who is not aimed or onto.get("random"))
                   and _in_state(engine, holder, who, onto["is"]) and engine._line_of_sight_actor_to_actor(maker, who)),
                  key=lambda who: (who.current_hp, who.entity_id))


def another(engine: Any, holder: Any, aimed: Any, maker: Any, onto: dict[str, Any], name: str) -> Any:
    """Who takes it instead: one of ``who_else``, by chance or as the holder picks."""
    found = who_else(engine, holder, aimed, maker, onto)
    if onto.get("random"):
        from .labyrinth import Dice
        return Dice(engine, holder).choice(found)
    if len(found) < 2:
        return found[0] if found else None
    from .save_context import pick
    picked = pick(engine, holder, "another_target", name, [who.entity_id for who in found], labels={who.entity_id: who.display_name for who in found},
                  subject=aimed, optional=False, prompt=f"{name}: whom does it strike instead of {aimed.display_name}?")
    return engine.state.actors[picked[0]]


def take_the_attack(engine: Any, attacker: Any, ally: Any, intent: Any, context: dict[str, Any]) -> dict[str, Any] | None:
    """"Move up to 10 feet into an open space adjacent to the ally and become the attack's target instead" (Interpose).

    ``move_ft`` is how far the reactor may step for it; without one it takes the attack where it stands. It is offered
    only from a space where the attack can still reach it. A computer fighter takes the blow for a weaker ally only,
    never for a summoned body.
    With ``onto`` "another" the attack goes to a foe of the reactor's instead; {"is": [states]}: to such a creature, wherever it
    stands (:func:`another`; "random": by chance).
    With ``summon`` the reactor's nearest creature of that group within ``within_ft`` takes it: it steps in (``move_ft``), or changes
    places with the target; ``destroyed``: that creature is gone once the attack is over, hit or miss; ``after`` runs on the destroyed creature."""
    from .reaction_moment import Moment

    return Moment(engine, "ATTACK_DECLARED", _redirect_answers,
                  {"actor_id": attacker.entity_id, "target_id": ally.entity_id, "source_id": context.get("source_id")},
                  attacker=attacker, ally=ally, intent=intent, context=context).run()


def _redirect_answers(m: Any) -> Any:
    from . import summons, typed_reactions as reactions
    from .activation_settlement import known_level
    from .reaction_moment import Answer
    from .typed_executor import commit_reaction_walk, reaction_walks

    engine, attacker, ally, intent, context = m.engine, m.attacker, m.ally, m.intent, m.context
    spec, range_ft = context["attack_spec"], context.get("range_ft")
    declared = {**spec, "range_ft": range_ft, "source_definition_id": context.get("source_id")}
    # "not_redirected": a creature of lower Cultivation Level cannot take this attack for another
    level = known_level(engine, attacker) if any(row.get("not_redirected") for row in reactions._typed(engine, context.get("source_id")).get("effects") or ()) else 0
    for bystander, row in reactions.ally_attacked_rows(engine, ally, attacker, declared, takes_the_attack=True):
        if (known_level(engine, bystander) or 0) < level:
            continue
        step = next(effect for effect in row["effects"] if effect.get("type") == "redirect_attack")
        if isinstance(step.get("onto"), dict):
            if who_else(engine, bystander, ally, attacker, step["onto"]) and (yield Answer(row, bystander)):
                with reactions._reaction_activation(engine, bystander, attacker, row) as permitted:
                    if permitted and reactions._spend_generic(engine, bystander, row):
                        taker = another(engine, bystander, ally, attacker, step["onto"], str(row.get("name") or "It goes elsewhere"))
                        return {"source_id": row["feature_id"], "target_id": taker.entity_id, "within_ft": 10 ** 6}
            continue
        elif step.get("onto") == "another":  # contest: win the opposed roll first; otherwise take an unsecured item when alone
            others = sorted((foe for foe in engine.state.actors.values() if foe is not ally and opposed(foe, bystander)
                             and legal_target(engine, attacker, foe, step.get("within_ft", range_ft))), key=lambda foe: (foe.current_hp, foe.entity_id))
            taker = others[0] if others else None
        else:
            taker = summons.nearest(engine, bystander, step["summon"], ally, step.get("within_ft")) if step.get("summon") else bystander
        if taker is None:
            from .theft import reachable
            if not step.get("otherwise") or not reachable(engine, attacker, step["otherwise"]):
                continue
            taker = attacker
        steps = taker is bystander or "move_ft" in step  # else it changes places with the target
        stood, path = taker.position, None if steps else [taker.position]
        walks = reaction_walks(engine, taker, int(step.get("move_ft") or 0)) if steps else {}
        for square in walks:
            taker.position = square
            if (legal_target(engine, attacker, taker, range_ft)
                    and (not step.get("move_ft") or engine._distance_actor_to_actor(taker, ally) <= 5)):
                path = walks[square]
                break
        taker.position = stood
        if path is None or not (yield Answer(row, bystander, lambda: taker is bystander and (
                not ally.primary_combatant or bystander.current_hp <= ally.current_hp))):
            continue
        with reactions._reaction_activation(engine, bystander, attacker, row) as permitted:
            if not permitted:
                continue
            reactions._open(engine, row, bystander, (attacker.entity_id, ally.entity_id), "ATTACK_DECLARED", {"protects": ally.entity_id})
            if not reactions._spend_generic(engine, bystander, row):
                continue
            reactions.spend_reaction(engine, bystander, row)
            if check := step.get("contest"):
                from .ability_checks import select_check
                from .typed_executor import resolve_opposed_check, run_effects
                from .save_context import pick
                ctx = reactions.generic_reaction_context(engine, bystander, attacker, row, intent)
                ours = select_check(ctx, bystander, attacker, check, "actor", opposing=step["against"])
                theirs = select_check(ctx, attacker, bystander, step["against"], "target", opposing=ours)
                if not resolve_opposed_check(ctx, attacker, ours, theirs).success:
                    return None
                if not others:
                    run_effects(ctx, [step["otherwise"]])
                    return None
                chosen = pick(engine, bystander, "redirect", row["name"], [a.entity_id for a in others], subject=attacker,
                              labels={a.entity_id: a.display_name for a in others}, optional=False)
                return {"source_id": row["feature_id"], "target_id": chosen[0], "within_ft": step["within_ft"]}
            commit_reaction_walk(engine, taker, row["feature_id"], path)
            reactions._run_generic_effects(engine, bystander, attacker, row, [e for e in row["effects"] if e is not step],
                                           intent, protects=ally, recipient=taker, attack_spec=spec)
            engine._append_event("REACTION_RESOLVED", row["feature_id"], actor_id=bystander.entity_id, target_ids=(attacker.entity_id,),
                                 payload={"checkpoint": "ATTACK_DECLARED", "protects": ally.entity_id})
            if step.get("destroyed"):
                taker.summon["destroyed_by_attack"] = (bystander.entity_id, row, step.get("after"))
            return {"source_id": row["feature_id"], "target_id": taker.entity_id}
    return None


# --- A missed attack turned on another creature ---
# "Redirect the exact same attack roll against another creature": an answer to a miss whose effects hold ``redirect_miss``.
# ``at`` "attacker" sends it back at whoever made it.
# ``range_ft`` is how far from its owner the new target may stand; without one, the attack must be able to reach it.
# ``on_hit`` and ``on_miss`` add to what the attack does to it; ``foes`` is how many it tries until it hits one;
# ``otherwise`` is what the answer does when nobody is there.
# typed_executor makes the attack again with that roll; a redirected attack is not redirected again.


def turn_targets(engine: Any, reactor: Any, attacker: Any, spec: dict[str, Any], effect: dict[str, Any]) -> list[Any]:
    """The foes a missed attack can be turned on, the weakest first."""
    if spec.get("turned"):
        return []
    if effect.get("at") == "attacker":
        return [attacker]
    near, reach = (reactor, effect["range_ft"]) if effect.get("range_ft") else (
        attacker, effect.get("from_attacker_ft") or spec.get("range_ft") or spec.get("reach_ft"))
    return sorted((foe for foe in engine.state.actors.values()
                   if opposed(foe, reactor) and foe is not attacker and legal_target(engine, near, foe, reach)
                   and (not effect.get("other_in_reach") or legal_target(engine, attacker, foe, spec.get("reach_ft") or 5))),
                  key=lambda foe: (foe.current_hp, foe.entity_id))


def answerable(engine: Any, reactor: Any, attacker: Any, spec: dict[str, Any], row: dict[str, Any]) -> bool:
    """False for an answer that only turns the attack when there is nobody to turn it on."""
    return all(effect.get("otherwise") or turn_targets(engine, reactor, attacker, spec, effect)
               for effect in row.get("effects") or [] if effect.get("type") == "redirect_miss" or effect.get("other_in_reach"))


def avert_hit(ctx, effect):
    """Cancel an already rolled attack against the protected creature (including native attacks)."""
    ctx.engine._typed_negated.add((ctx.typed["triggering_source_id"], ctx.typed.get("protects", ctx.actor.entity_id)))


def redirect_hit(ctx: Any, effect: dict[str, Any]) -> None:
    """The attack that hit its user strikes this creature instead, with the same roll, if it could have been aimed at it.
    ``range_ft``: a foe of the user's choice this near the user ("attack": as far as the attack itself carries), whoever attacked it among
    them, and ``then`` befalls it; ``sure``: it hits.
    ``from_area``: the range is measured from any of the user's own areas of this name.
    ``behind``: it goes through the user and strikes the next creature, whoever that is, this many feet on in the same line; nobody there: it is lost.
    ``swap``: it hit an ally instead: the user changes places with that ally and becomes the attack's target."""
    engine, spec = ctx.engine, ctx.typed["triggering_attack_spec"]
    attacker = engine.state.actors[ctx.typed["triggering_source_id"]]
    if spec.get("turned"):
        return
    hit = ctx.actor
    if effect.get("swap"):
        from .effect_kinds import swap_places

        hit, stood = engine.state.actors[ctx.typed["protects"]], ctx.actor.position
        swap_places(replace(ctx, target=hit, targets=[hit]), {"applies_to": "target"})
        if ctx.actor.position == stood:
            return  # one of the two spaces cannot hold the one who would take it
        ctx = replace(ctx, target=ctx.actor, targets=[ctx.actor])
    if effect.get("behind"):
        from .extra_targets import next_behind

        after = next_behind(ctx, attacker, hit, effect["behind"])
        if after is None:
            engine._typed_negated = {*engine._typed_negated, (attacker.entity_id, hit.entity_id)}
            return
        ctx = replace(ctx, target=after, targets=[after])
    elif feet := effect.get("range_ft"):
        from . import zones
        from .needle import CHOICE, ask, checkpoint_id

        feet = (spec.get("range_ft") or spec.get("reach_ft")) if feet == "attack" else feet
        foes = {attacker.entity_id: attacker, **{foe.entity_id: foe for foe in engine.state.actors.values()
                                                 if opposed(foe, ctx.actor) and (legal_target(engine, ctx.actor, foe, feet) if not effect.get("from_area") else foe.active
                                                     and any(engine._distance_actor_to_cell(foe, place.center) <= feet for place in zones.owned(engine, ctx.actor, effect["from_area"])))}}
        if effect.get("other_in_reach"):
            foes = {foe.entity_id: foe for foe in turn_targets(engine, hit, attacker, spec, effect)}
        picked = ask(engine, ctx.intent, checkpoint_id(engine, "TURN", ctx.source), ctx.actor, CHOICE + "redirect_hit", list(foes),
                     labels={key: foe.display_name for key, foe in foes.items()}, name=ctx.action.display_name,
                     prompt=f"{ctx.action.display_name}: choose who the attack strikes instead.") if len(foes) > 1 else []
        target = foes[(picked or [next(iter(foes))])[0]]
        if save := effect.get("attacker_save"):
            from .typed_executor import run_effects
            fail = {"type": "redirect_hit", "chosen": target.entity_id, "then": effect["then"]}
            run_effects(ctx, [{**save, "on_fail": [fail]}])
            return
        ctx = replace(ctx, target=target, targets=[target])
    elif effect.get("chosen"):
        ctx = replace(ctx, target=engine.state.actors[effect["chosen"]])
    elif effect.get("at") == "attacker":
        ctx = replace(ctx, target=attacker, targets=[attacker])
    elif not effect.get("swap") and not legal_target(engine, attacker, ctx.target, spec.get("range_ft") or spec.get("reach_ft")):
        return  # (after a swap the user stands where the attack already reached)
    engine._typed_negated = {*engine._typed_negated, (attacker.entity_id, hit.entity_id)}
    spec["turned_on"] = {**effect, "foes": [ctx.target.entity_id]}
    engine._append_event("ATTACK_RETARGETED", ctx.source, actor_id=attacker.entity_id, target_ids=(ctx.target.entity_id,),
        payload={"original_target_id": hit.entity_id, "attack_source_id": spec.get("source_definition_id"), "cover_bonus": 0})
    if effect.get("then"):
        from .typed_executor import run_effects

        run_effects(ctx, effect["then"])


def redirect_miss(ctx: Any, effect: dict[str, Any]) -> None:
    """The attack that missed strikes a foe near enough instead, or the one ``applies_to`` names: "target" (e.g. a failed saver), "collided_creature" the one its attacker was thrown into."""
    from .needle import CHOICE, ask, checkpoint_id
    from .typed_executor import effect_subjects, run_effects

    spec, named = ctx.typed["triggering_attack_spec"], effect.get("applies_to")
    attacker = ctx.engine.state.actors[ctx.typed["triggering_source_id"]] if named else ctx.target
    foes = turn_targets(ctx.engine, ctx.actor, attacker, spec, effect) if not named else [
        foe for foe in effect_subjects(ctx, effect, harmful=True) if foe.team_id != ctx.actor.team_id and not spec.get("turned")]
    if not foes:
        run_effects(ctx, effect.get("otherwise") or [])
        return
    ids = [foe.entity_id for foe in foes]
    picked = ids if named else ask(ctx.engine, ctx.intent, checkpoint_id(ctx.engine, "TURN", ctx.source), ctx.actor, CHOICE + "redirect_miss", ids,
                 labels={foe.entity_id: foe.display_name for foe in foes}, name=ctx.action.display_name,
                 prompt=f"{ctx.action.display_name}: choose who the missed attack strikes instead.")
    first = (picked or ids)[0]
    spec["turned_on"] = {**effect, "foes": [first, *(foe for foe in ids if foe != first)][:effect.get("foes") or 1]}
    ctx.engine._append_event("ATTACK_RETARGETED", ctx.source, actor_id=attacker.entity_id, target_ids=(first,),
        payload={"original_target_id": spec.get("resolved_target_id", ctx.actor.entity_id), "attack_source_id": spec.get("source_definition_id"), "cover_bonus": 0})
