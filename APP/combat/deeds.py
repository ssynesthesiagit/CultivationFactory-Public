"""What the creatures of this fight have done to each other so far, read from the fight's own record."""
from __future__ import annotations

from collections import Counter
from typing import Any


def harm_done(engine: Any, actor: Any, whom: Any = None) -> Counter:
    """The damage it has dealt to other creatures (to ``whom``) in this fight, by damage type."""
    dealt: Counter = Counter()
    for event in engine.events:
        if event.event_type == "DAMAGE_COMMITTED" and event.actor_id == actor.entity_id and actor.entity_id not in event.target_ids \
                and (whom is None or whom.entity_id in event.target_ids):
            dealt[str(event.payload.get("damage_type"))] += int(event.payload.get("hp_damage") or 0)
    return dealt


def helped(engine: Any, helper: Any, whom: Any) -> bool:
    """Whether ``helper`` has healed, shielded or protected this creature in this fight."""
    return helper is not whom and any(
        event.actor_id == helper.entity_id and (
            whom.entity_id in event.target_ids and (
                event.event_type in ("HEALING_APPLIED", "TEMP_HP_GRANTED") or event.event_type == "MODIFIER_APPLIED" and helper.team_id == whom.team_id)
            or event.payload.get("protects") == whom.entity_id)
        for event in engine.events)


def began_turn_at(engine: Any, actor: Any) -> Any:
    """Where it stood when its latest turn began."""
    from .gate2_runtime_models import Position

    first = None
    for event in reversed(engine.events):
        if event.event_type == "TURN_STARTED" and event.actor_id == actor.entity_id:
            break
        if event.event_type == "MOVEMENT_COMMITTED" and event.actor_id == actor.entity_id and event.payload.get("path"):
            first = event.payload["path"][0]
    return Position(**first) if first else actor.position


def answer_harm(ctx: Any, row: dict[str, Any]) -> None:
    """"It takes damage equal to all the damage it dealt to others": ``most`` limits it, the user picks one of the types it dealt
    unless the row names it. ``to_me``: only what it dealt the user; ``regained``: the user gets as many Hit Points back."""
    from .typed_executor import effect_subjects, run_effects

    for subject in effect_subjects(ctx, row, harmful=True):
        dealt = harm_done(ctx.engine, subject, ctx.actor if row.get("to_me") else None)
        if total := sum(dealt.values()):
            run_effects(ctx, [{"damage_types": [kind for kind, _ in dealt.most_common()], "owner_chooses_type": True, **row, "type": "damage", "flat": total}])
            if row.get("regained"):
                run_effects(ctx, [{"type": "healing", "applies_to": "self", "flat": total, "most": row["most"]}])


def return_stolen(ctx: Any, row: dict[str, Any]) -> None:
    """What the creature took from others goes back to them; ``own``: what others took from it comes back."""
    from . import carry
    from .typed_executor import effect_subjects

    actors = ctx.engine.state.actors
    for subject in effect_subjects(ctx, row, harmful=not row.get("own")):
        for owner in [subject] if row.get("own") else list(actors.values()):
            for iid, held in list(owner.conditions.items()):
                holder = (held.data or {}).get("held_by")
                if holder and holder != owner.entity_id and (row.get("own") or holder == subject.entity_id):
                    carry._remove(ctx.engine, owner, iid, ctx.source, ctx.actor.entity_id)
                    for who in (owner, actors[holder]):
                        carry.refresh(ctx.engine, who, ctx.source)


def transfer_burden(ctx: Any, row: dict[str, Any]) -> None:
    """One wound or harmful condition leaves another creature the user picks and lands on the subject.
    ``from: "user"``: one harmful condition leaves the user itself; ``drop``: it lands on nobody."""
    from .effect_endings import found, may_change
    from .needle import CHOICE, ask, checkpoint_id
    from .typed_executor import run_effects

    engine, subject = ctx.engine, ctx.target
    burdens: dict[str, tuple[Any, Any]] = {}
    labels = {}
    own = row.get("from") == "user"
    for bearer in [ctx.actor] if own else engine.state.actors.values():
        if not bearer.active or bearer is subject:
            continue
        for kind, key, held in found(engine, bearer, {"select": "hostile"}):
            if kind != "condition" or ".mark." in held.condition_id:
                continue
            burdens[key], labels[key] = (bearer, held), f"{bearer.display_name}: {(held.data or {}).get('label') or held.condition_id.split('.')[-1].replace('_', ' ').title()}"
        wounds = not own and [event for event in engine.events if event.event_type == "DAMAGE_COMMITTED" and bearer.entity_id in event.target_ids]
        if wounds and bearer.current_hp < bearer.maximum_hp:
            worst = max(wounds, key=lambda event: event.payload["hp_damage"])
            burdens[f"wound:{bearer.entity_id}"], labels[f"wound:{bearer.entity_id}"] = (bearer, worst), f"{bearer.display_name}: its worst wound ({worst.payload['hp_damage']} {str(worst.payload['damage_type']).title()})"
    if not burdens:
        return
    picked = ask(engine, ctx.intent, checkpoint_id(engine, "TRANSFER_BURDEN", ctx.source, subject.entity_id), ctx.actor, CHOICE + "burden", list(burdens), labels=labels,
                 required=True, target_id=subject.entity_id, name=row["name"], prompt=f"{row['name']}: what does {subject.display_name} take over?")[0]
    bearer, burden = burdens[picked]
    if picked.startswith("wound:"):
        engine._heal(bearer, burden.payload["hp_damage"], ctx.source, ctx.actor.entity_id)
        run_effects(ctx, [{"type": "damage", "applies_to": "target", "flat": burden.payload["hp_damage"], "damage_types": [burden.payload["damage_type"]]}])
    elif may_change(ctx, bearer, burden):
        engine._remove_condition_instance(bearer, picked, ctx.source, expected=burden, actor_id=ctx.actor.entity_id)
        if not row.get("drop"):
            engine._apply_condition(subject, burden.condition_id, ctx.source, ctx.actor.entity_id, expires_on=burden.expires_on, data=burden.data)


def catch(ctx: Any, row: dict[str, Any]) -> None:
    """What foes put on a creature within ``within_ft`` of the target is on the target too, for as long as that creature has it; each thing
    once a fight. Only creatures within ``of_user_ft`` of the user pass it on, or (``of``) only those in this state. What Stuns or Paralyzes allows a Constitution save."""
    from .effect_endings import found
    from .reaction_triggers import rules
    from .event_filters import _in_state
    from .typed_executor import run_effects

    engine, subject = ctx.engine, ctx.actor if row["applies_to"] == "self" else ctx.target
    names = set(rules()["limits"]["conditions"]) - {"grappled"}
    had = subject.turn_flags.setdefault("_round_caught", [])
    for bearer in list(engine.state.actors.values()):
        if not bearer.active or bearer is subject or engine._distance_actor_to_actor(bearer, subject) > row["within_ft"] \
                or engine._distance_actor_to_actor(bearer, ctx.actor) > row["of_user_ft"] \
                or row.get("of") and not _in_state(engine, ctx.actor, bearer, row["of"]):
            continue
        for kind, _key, held in list(found(engine, bearer, {"select": "hostile"})):
            what, data = held.condition_id, getattr(held, "data", None) or {}
            if kind != "condition" or what.rpartition(".")[2] not in names and not {"rows", "ongoing_effects", "rule", "speed_delta"} & set(data) \
                    or what in had or any(c.condition_id == what for c in subject.conditions.values()):
                continue
            had.append(what)
            row_of = [{"type": "caught", "held": held}]
            if what.rpartition(".")[2] in ("stunned", "paralyzed"):
                row_of = [{"type": "save", "ability": "con", "applies_to": "target", "on_fail": row_of, "on_success": []}]
            run_effects(ctx.on_hit_context(subject), row_of)


def caught(ctx: Any, row: dict[str, Any]) -> None:
    held = row["held"]
    ctx.engine._apply_condition(ctx.target, held.condition_id, ctx.source, held.source_actor_id, expires_on=None,
                                data={**(held.data or {}), "ends_with_instance": held.instance_id})


def move_condition(ctx: Any, row: dict[str, Any]) -> None:
    """The user's condition of this name leaves whoever bears it and lands, with the time it has left, on the target
    ("jump the Shroud to another enemy", Lightning Chooses the Rod). ``from: first`` limits it to the original target, ``from: user`` to
    the user itself; ``copy``: the bearer keeps it too; ``drop``: it lands on nobody."""
    from .effect_endings import may_change
    engine = ctx.engine
    actors = engine.state.actors
    bearers = {"first": [ctx.damage_cache.get("_first_target")], "user": [ctx.actor.entity_id]}.get(row.get("from"), list(actors))
    for bearer in map(actors.get, bearers):
        for key, held in list(bearer.conditions.items()):
            if (bearer is not ctx.target or row.get("drop")) and held.source_actor_id == ctx.actor.entity_id and held.condition_id.split(".")[-1] == row["condition"]:
                if not may_change(ctx, bearer, held):
                    continue
                if not row.get("drop"):
                    engine._apply_condition(ctx.target, held.condition_id, held.source_definition_id, ctx.actor.entity_id, expires_on=held.expires_on, data=held.data)
                if not row.get("copy"):
                    engine._remove_condition_instance(bearer, key, ctx.source, expected=held, actor_id=ctx.actor.entity_id)


def karma(engine: Any, reader: Any, creature: Any) -> list[str]:
    """Whether it has done more harm or more good to others in this fight, and where the one it is tied to most stands."""
    from .information_results import _direction

    harm, good, ties = 0, 0, Counter()
    for event in engine.events:
        if event.actor_id == creature.entity_id and event.event_type in ("DAMAGE_COMMITTED", "HEALING_APPLIED", "TEMP_HP_GRANTED"):
            for other in {*event.target_ids} - {creature.entity_id}:
                hurt = event.event_type == "DAMAGE_COMMITTED"
                harm, good, ties[other] = harm + hurt, good + (not hurt), ties[other] + 1
    facts = ["more Burden than Merit" if harm > good else "more Merit than Burden" if good > harm else "Burden and Merit in balance"]
    if ties:
        other = engine.state.actors[ties.most_common(1)[0][0]]
        facts.append(f"its strongest thread runs {_direction(reader.position, other.position)[1]} of you")
    return facts


def draw_linked(engine, participant):
    """Either endpoint can trigger the same pull; spend the round before moving either one."""
    from .effect_eligibility import once_gate
    from .source_expressions import numbers_of
    from .typed_executor import run_effects
    from .zones import context

    for other in list(engine.state.actors.values()):
        for held in list(other.conditions.values()):
            if other is not participant and held.source_actor_id != participant.entity_id:
                continue
            if not (row := (held.data.get('rule') or {}).get('linked_motion')) or held.condition_id.startswith('condition:typed.suppressed.'):
                continue
            maker = engine.state.actors[held.source_actor_id]
            key = '_round_link:' + held.instance_id
            if maker.active and other.active and not once_gate(engine, maker, key, 'round'):
                once_gate(engine, maker, key, 'round', spend=True)
                ctx = context(engine, maker, held.source_definition_id, numbers_of(engine, maker), [other])
                run_effects(ctx, [row])
