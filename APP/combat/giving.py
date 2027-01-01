"""Transfers from one fighter to a patient, on the normal healing and movement paths."""
from dataclasses import replace

from . import save_context, typed_executor as te
from .gate2_engine import lose_hp


def hit_dice_left(engine, subject):
    from .needle import numbers_of
    return subject.resources.get("resource:named.hit_dice", numbers_of(engine, subject)["cl"] - subject.turn_flags.get("_round_hit_dice_spent", 0))


def restore_dice(ctx, subject, count):
    pool, spent = "resource:named.hit_dice", "_round_hit_dice_spent"
    if pool in subject.resources:
        ctx.engine._gain_resource(subject, pool, count, ctx.source)
    elif spent in subject.turn_flags:
        subject.turn_flags[spent] = max(0, subject.turn_flags[spent] - count)


def spend_hit_dice(ctx, row):
    """One of the user's own Hit Dice is gone without being rolled, and ``effects`` follow."""
    if hit_dice_left(ctx.engine, ctx.actor):
        te._spent_hit_dice(ctx, {"hit_dice": 1, "maximum": True}, ctx.actor)
        te.run_effects(ctx, row["effects"])


def recover_die(ctx, row):
    key = "typed_once_turn:recover_die"
    for subject in te.default_subjects(ctx, row):
        if row.get("once") and (subject.turn_flags.get(key) or ctx.engine.state.current_actor_id != subject.entity_id):
            continue
        restore_dice(ctx, subject, 1)
        if row.get("once"):
            subject.turn_flags[key] = True


def blood_gift(ctx, row):
    subject = ctx.engine.state.actors[ctx.typed["protects"]]
    amounts = [str(i) for i in range(min(ctx.actor.current_hp - 1, ctx.numbers["cl"]), 0, -1)]
    if subject is not ctx.actor and amounts and (chosen := save_context.pick(ctx.engine, ctx.actor, "give", ctx.action.display_name, amounts, subject=subject)):
        amount = lose_hp(ctx.engine, ctx.actor, int(chosen[0]), ctx.source, floor=1, tests_concentration=False)
        act = replace(ctx, target=subject, targets=[subject])
        te.block_healing(act, {**row["restore"], "flat": amount})
        next_beat(act, row)


def donation(ctx, row, patients):
    actor, pb, terms = ctx.actor, ctx.numbers["pb"], row["donation"]
    key = "typed_once_turn:donation"
    others = {p.entity_id: p.display_name for p in patients if p is not actor}
    if not others or actor.turn_flags.get(key):
        return None, 0, False
    labels = {}
    if hit_dice_left(ctx.engine, actor):
        labels["die"] = terms["die"]
        if row.get("maximize") and not actor.turn_flags.get("_round_max_die"):
            labels["max"] = row["maximize"]
    if actor.current_hp > pb:
        labels["blood"] = terms["blood"].format(hp=pb)
    extra = row.get("double_payment")
    if extra and actor.resources.get(extra["pool"], 0) >= extra["price"]:
        labels.update({str(i): extra["label"].format(hp=i, amount=i * extra["factor"], price=extra["price"])
                       for i in range(min(actor.current_hp - 1, ctx.formula(extra["maximum"])), 0, -1)})
    if row.get("keep"):
        labels.update({key + ":keep": row["keep"].format(gift=label) for key, label in labels.items()})
    if not labels:
        return None, 0, False
    pick = save_context.pick
    recipients = list(others) if len(others) == 1 else pick(ctx.engine, actor, "beneficiary", ctx.action.display_name, list(others), labels=others, subject=actor)
    if not recipients:
        return None, 0, False
    patient = ctx.engine.state.actors[recipients[0]]
    picked = pick(ctx.engine, actor, "donation", ctx.action.display_name, list(labels), labels=labels, subject=patient, optional=not row.get("required"), intent=ctx.intent)
    if not picked:
        return None, 0, False
    actor.turn_flags[key] = True
    value, _, keep = picked[0].partition(":")
    if keep:
        row["excess"] = {**row["excess"], "applies_to": "self"}
    if value in ("die", "max"):
        if value == "max":
            actor.turn_flags["_round_max_die"] = True
        return patient, te._spent_hit_dice(ctx, {"hit_dice": 1, "formula": terms["formula"], "maximum": value == "max"}, actor), False
    double = value.isdigit()
    if double:
        ctx.engine._spend_resource(actor, extra["pool"], extra["price"], ctx.source)
    paid = lose_hp(ctx.engine, actor, int(value) if double else pb, ctx.source, floor=1, tests_concentration=False)
    te.run_effects(ctx, row.get("on_payment", []))
    return patient, paid * (extra["factor"] if double else 1), double


def treat(ctx, row):
    if row.get("give_die"):
        amount = te._spent_hit_dice(ctx, {**row, "hit_dice": 1}, ctx.actor)
        if amount:
            te.apply_healing(ctx, row, amount)
            next_beat(ctx, row)
        return
    row = dict(row)
    patients = te.default_subjects(ctx, row)
    chosen, gift, paid = donation(ctx, row, patients)
    if row.get("required") and not gift:
        return
    base = te.healing_roll(ctx, row)
    healed = []
    for patient in patients:
        act = replace(ctx, target=patient, targets=[patient])
        amount = base + (gift if patient is chosen else 0)
        if row.get("shift"):
            amount = max(1, amount + ctx.numbers["pb"] * (-1 if patient is ctx.actor else 1))
        for _ in range(row.get("patient_dice", 0)):
            if not hit_dice_left(ctx.engine, patient):
                break
            options = row["shares"] if patient is chosen else row["shares"][:1]
            answer = save_context.pick(ctx.engine, patient, "add_die", ctx.action.display_name, options, subject=patient)
            if not answer:
                break
            die = te._spent_hit_dice(ctx, {"hit_dice": 1}, patient)
            if answer[0] == options[0]:
                amount += die
            else:
                te.apply_healing(ctx, {"applies_to": "self"}, die)
        restored = te.apply_healing(act, row, amount)
        if restored:
            healed.append(patient)
        after_gift(act, row, patient is chosen and restored, paid, patients, amount)
    if row.get("after_group") and chosen in healed:
        te.run_effects(replace(ctx, targets=[p for p in healed if p is not chosen], target=None), row["after_group"])


def after_gift(ctx, row, given, paid, group, amount):
    if row.get("excess") and ctx.engine._typed_excess:
        te.block_temp_hp(ctx, row["excess"])
    te.run_effects(ctx, row.get("after_treatment", []))
    event = getattr(ctx.engine, "_event_told", None)
    if row.get("push_on") and event and row["push_on"] in str(event.get("source_id")):
        te.run_effects(replace(ctx, actor=ctx.target, target=event["subject"], targets=[event["subject"]]), [row["push"]])
    if given:
        te.run_effects(ctx, row.get("after_gift", []))
    if given or row.get("reaction_step") and ctx.target is not ctx.actor:
        from .path_numbers import _rows
        from .event_filters import _in_state
        recipient = ctx.target
        if given and (relay := _rows(ctx.engine, ctx.actor, "pass_beat")):
            nearby = {a.entity_id: "Pass the Next beat to " + a.display_name for a in ctx.engine.state.actors.values()
                      if a.active and _in_state(ctx.engine, ctx.target, a, ["ally", "living"])
                      and ctx.engine._distance_actor_to_actor(ctx.target, a) <= relay[0]["range_ft"]}
            if nearby and (pick := save_context.pick(ctx.engine, ctx.target, "pass_beat", row["beat"]["name"],
                                                   list(nearby), labels=nearby, subject=ctx.target, intent=ctx.intent)):
                recipient = ctx.engine.state.actors[pick[0]]
        beat = next_beat(replace(ctx, target=recipient, targets=[recipient]), row, given=given, paid=paid, passed=recipient is not ctx.target)
        if given and row.get("spread"):
            share_gift(ctx, row, group, amount, beat)


def share_gift(ctx, row, group, amount, beat):
    from .extra_targets import _pick
    extra, key = row["spread"], "once_per_round:spread"
    if ctx.actor.resources.get(extra["pool"], 0) >= extra["price"] and ctx.actor.turn_flags.get(key) != ctx.engine.state.round_number:
        if chosen := _pick(ctx, extra, group):
            ctx.engine._spend_resource(ctx.actor, extra["pool"], extra["price"], ctx.source)
            ctx.actor.turn_flags[key] = ctx.engine.state.round_number
            act = replace(ctx, targets=chosen, target=None)
            te.apply_healing(act, extra["restore"], amount)
            next_beat(act, row, repeat=beat)


def next_beat(ctx, row, *, given=True, paid=False, repeat=None, passed=False):
    from .effect_choose_from import picked_options
    from .effect_kinds import _WHEN
    from .granted_movement import step_choices
    from .typed_reactions import can_react, spend_reaction
    menu = row["beat"]
    selected = None
    for patient in te.default_subjects(ctx, {"applies_to": row.get("applies_to", "target")}):
        if patient is ctx.actor and not passed or patient.current_hp <= 0:
            continue
        if label := row.get("spend_die"):
            if not hit_dice_left(ctx.engine, ctx.actor) or not save_context.pick(
                    ctx.engine, ctx.actor, "spend_die", menu["name"], [label], subject=patient, intent=ctx.intent):
                continue
            te._spent_hit_dice(ctx, {"hit_dice": 1, "maximum": True}, ctx.actor)
        act = replace(ctx, target=patient, targets=[patient])
        both = row.get("both") or any(c.source_actor_id == ctx.actor.entity_id and c.data.get("rule", {}).get("both") for c in patient.conditions.values())
        options = []
        reacts = can_react(ctx.engine, patient)
        if given and paid and reacts and ctx.actor.current_hp * 2 <= ctx.actor.maximum_hp and _WHEN["melee_or_unarmed"](ctx.engine, patient):
            options.append({**row["double_payment"]["attack"], "reaction": True, "attack": True})
        if given and repeat != "step":
            options.append(menu["aim"])
        if given and (both or repeat != "aim"):
            options.extend(step_choices(act, patient, menu["step"], carry=row.get("carry_name") if any(c.data.get("rule", {}).get("remote_touch") for c in patient.conditions.values()) else None))
        if not repeat and reacts and row.get("reaction_step"):
            options.extend(step_choices(act, patient, row["reaction_step"], reaction=True))
        if not options:
            continue
        choices = picked_options(act, {"name": menu["name"], "result": "can decline to skip this benefit", "chooser": "target", "options": options, "allow_decline": True})
        for choice in choices:
            before = patient.position
            if choice.get("reaction"):
                spend_reaction(ctx.engine, patient, {"feature_id": ctx.source})
            selected = "step" if choice.get("walk") else "aim"
            if given and not choice.get("attack") and (both and selected == "step" or choice.get("reaction")):
                te.run_effects(act, menu["aim"]["effects"])
            te.run_effects(replace(act, actor=patient) if choice.get("attack") else act, choice["effects"])
            if patient.position != before:
                te.run_effects(act, row.get("follow", []))
    return selected

