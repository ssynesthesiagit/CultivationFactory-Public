"""Silenced (owner 2026-09-29: silencing made real). A Silenced creature cannot speak clearly or provide Verbal components,
so it cannot use an ability that needs its own voice -- a roar, kiai, shout, chant, song, spoken command or Verbal
component. The abilities that do are listed in combat/rules/speech.json ("needs_voice": record id -> its name, and the
options that need it when only some do); the Pressure Points talents that silence (Breath Seal, Locked Breath Method,
The Point Between Heartbeats, Pressure-Point Strike's whisper) give the condition, and Speech-Knot Point makes the next
voiced ability a saving throw (combat/ext/speech.py).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from rule_files import rule_json

SILENCED = "condition:typed.silenced"
SPEECH_KNOT = "condition:typed.speech_knot"
_RULES = Path(__file__).resolve().parent / "rules" / "speech.json"


def rules() -> dict[str, Any]:
    return rule_json(_RULES)


def silenced(actor: Any) -> bool:
    """Silenced, or inside an area whose rule silences (rider lane 9: Quiet Mandate Edict's zone "inside" rule {"silenced": true})."""
    from .typed_executor import condition_rules

    return any(condition.condition_id == SILENCED for condition in actor.conditions.values()) or any(
        rule.get("silenced") for rule in condition_rules(actor))


def _record(action: Any) -> tuple[str, str]:
    typed = ((getattr(action, "parameters", None) or {}).get("typed") or {}) if action is not None else {}
    return str(typed.get("option_of") or typed.get("source") or ""), str(typed.get("option_label") or "")


def needs_voice(action: Any) -> bool:
    """Whether using this action needs its user's voice."""
    record, option = _record(action)
    return record_needs_voice(record, option)


def record_needs_voice(record: str, option: str = "") -> bool:
    """Whether the ability named by (record, option) needs its user's own voice.

    The same test ``needs_voice`` gives an action, for a caller that holds only the compiled
    typed row: a reaction whose printed trigger is "a creature ... speaks a command word, uses a
    Voice talent, casts a spell with a verbal component, or begins a supernatural chant" asks
    whether the ability that just started was spoken (combat/typed_reactions.on_technique_start).
    """
    entry = (rules().get("needs_voice") or {}).get(str(record or ""))
    if not entry:
        return False
    options = entry.get("options")
    return not options or str(option or "") in options


def row_needs_voice(row: dict[str, Any]) -> bool:
    """A Reaction or passive row (combat/typed_reactions.py) whose ability needs its user's voice."""
    return bool((rules().get("needs_voice") or {}).get(str(row.get("feature_id") or "")))


def voiceless(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    if action is not None and silenced(actor) and needs_voice(action):
        return False
    return None


def stifled(engine: Any, actor: Any, typed: dict[str, Any]) -> bool:
    """"Verbal techniques fail unless the caster passes a save" (rule ``voice_save``, the ability, on a condition or an area's inside row)."""
    from .history_feed import note
    from .source_expressions import numbers_of
    from .typed_executor import condition_rule_instances
    from .typed_reactions import _spoken

    for held, rule in condition_rule_instances(actor, engine=engine):
        owner = engine.state.actors.get(held.source_actor_id)
        if not rule.get("voice_save") or owner is actor or not _spoken(typed):
            continue
        dc = numbers_of(engine, owner)["save_dc"]
        if engine._roll_save(actor, rule["voice_save"], dc, held.source_definition_id).total < dc:
            note(engine, held.source_definition_id, owner, f"{actor.display_name}'s voice dies and the technique fails.", (actor,))
            return True
    return False


def lose_concentration(ctx: Any, eff: dict[str, Any]) -> None:
    """"It loses Concentration" (The Point Between Heartbeats): every Concentration technique it holds ends."""
    from . import concentration, typed_executor

    for subject in typed_executor._default_subject(ctx, eff, harmful=True):
        concentration.end_all_held(ctx.engine, subject, "SEALED")
        ctx.engine._end_concentration(subject, "SEALED")


def concentration_save(ctx: Any, eff: dict[str, Any]) -> None:
    """"If the target is concentrating, it immediately makes a Concentration saving throw against your Save DC" (Locked
    Breath Method): a failure ends its most recent Concentration technique (combat/concentration.py).

    World-Nerve uses ``choose_held`` for one exact held instance. Its optional
    ``manual_check`` mapping (label, rider) adds a GM-run alternative for checks
    not represented by Concentration. Selecting it emits only that rider, never
    a Concentration save or consumption of next-save modifiers. Other callers
    omit the mapping and retain their Concentration-only behavior.
    """
    from . import concentration, typed_executor
    from .gate2_engine import SYSTEM_CONCENTRATION

    dc = int(ctx.numbers.get("save_dc") or 10)
    for subject in typed_executor._default_subject(ctx, eff, harmful=True):
        manual_check = eff.get("manual_check") if eff.get("choose_held") else None
        if not subject.active or (subject.concentration is None and not manual_check):
            continue
        # World-Nerve Judgment says "for each active effect", including older held techniques.
        checks = [*(concentration.held(subject) if eff.get("all_held") or eff.get("choose_held") else []), (None, subject.concentration)]
        if eff.get("choose_held"):
            from . import needle

            # Instance-bound IDs distinguish repeated copies of the same source.
            by_id = {iid or f"current:{state.started_sequence}": (iid, state) for iid, state in checks if state is not None}
            labels = {}
            for key, (_, state) in by_id.items():
                action = ctx.engine.action_catalog.get(state.source_definition_id)
                labels[key] = f"{action.display_name if action else state.source_definition_id} (held #{state.started_sequence})"
            manual_id = "gm:maintenance_check"
            options = list(by_id)
            if manual_check:
                options.append(manual_id)
                labels[manual_id] = manual_check["label"]
            preferred = ([f"current:{subject.concentration.started_sequence}"] if subject.concentration else [manual_id])
            chosen = needle.ask(ctx.engine, ctx.intent, needle.checkpoint_id(ctx.engine, "held_effect", subject.entity_id),
                                ctx.actor, needle.CHOICE + "held_effect", options, labels=labels, preferred=preferred,
                                prompt=f"{ctx.action.display_name}: choose the sustained effect {subject.display_name} must check after its successful save",
                                target_id=subject.entity_id, name=ctx.action.display_name, feature_id=ctx.source)
            if manual_id in chosen:
                ctx.engine._append_event("GM_RIDER", ctx.source, actor_id=ctx.actor.entity_id, target_ids=(subject.entity_id,),
                                         payload={"rider": f"{ctx.action.display_name} — {subject.display_name}: {manual_check['rider']}"})
                continue
            checks = [by_id[key] for key in chosen]
        for instance_id, state in checks:
            if state is None:
                continue
            # Consume next-save modifiers once, and re-read persistent modes
            # after an earlier failed check ends the technique supplying one.
            modes, support_bonus = concentration.save_contributions(ctx.engine, subject)
            asked = str(eff.get("mode") or "").upper()
            if asked in ("ADVANTAGE", "DISADVANTAGE"):
                modes.add(asked)
            roll = ctx.engine._roll_save(subject, "CON", dc, SYSTEM_CONCENTRATION,
                                         roll_context={"save_modes": sorted(modes), "additional_bonus": support_bonus})
            if roll.total < dc:
                if instance_id is None:
                    ctx.engine._end_concentration(subject, "FAILED_SAVE")
                else:
                    concentration.end_held(ctx.engine, subject, instance_id, "FAILED_SAVE")


def can_hear_from(engine: Any, speaker: Any, listener: Any, source: str = '') -> bool:
    """Native hearing plus sound-blocking condition rules, shared by recipient routes.

    The listener's Deafened rule remains authoritative. No query consumes a use.
    """
    from .typed_executor import cant_hear, condition_rules
    seen = {shout for rule in condition_rules(speaker) for shout in rule.get('seen_shouts') or ()}  # whoever sees this Shout takes it in
    if seen and listener.team_id == speaker.team_id:
        from .target_knowledge import can_see

        action = engine.action_catalog.get(source)
        if action is not None and action.parameters["typed"]["source"] in seen and can_see(engine, listener, speaker):
            return True
    if cant_hear(listener) or any(rule.get('sound_blocked') for rule in condition_rules(listener)):
        return False
    return not any(rule.get('sound_blocked') for rule in condition_rules(speaker))
