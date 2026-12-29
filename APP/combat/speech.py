"""Silenced (silencing made real). A Silenced creature cannot speak clearly or provide Verbal components,
so it cannot use an ability that needs its own voice -- a roar, kiai, shout, chant, song, spoken command or Verbal
component. The abilities that do are listed in combat/rules/speech.json ("needs_voice": record id -> its name, and the
options that need it when only some do); the Pressure Points talents that silence (Breath Seal, Locked Breath Method,
The Point Between Heartbeats, Pressure-Point Strike's whisper) give the condition, and Speech-Knot Point makes the next
voiced ability a saving throw (this module).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from rule_files import rule_json
from .typed_executor import condition_rules

SILENCED = "condition:typed.silenced"
_RULES = Path(__file__).resolve().parent / "rules" / "speech.json"


def rules() -> dict[str, Any]:
    return rule_json(_RULES)


def silenced(actor: Any) -> bool:
    """Silenced, or inside an area whose rule silences (Quiet Mandate Edict's zone "inside" rule {"silenced": true})."""
    return any(condition.condition_id == SILENCED for condition in actor.conditions.values()) or any(
        rule.get("silenced") for rule in condition_rules(actor))


def _record(action: Any) -> tuple[str, str]:
    typed = ((getattr(action, "parameters", None) or {}).get("typed") or {}) if action is not None else {}
    return str(typed.get("option_of") or typed.get("source") or ""), str(typed.get("option_label") or "")


def needs_voice(action: Any) -> bool:
    """Whether using this action needs its user's voice. A ``voiceless`` upgrade makes it silent instead."""
    if action is not None and (action.parameters.get("typed") or {}).get("announcement"):
        return True
    if action is not None and (action.parameters.get("typed") or {}).get("voiceless"):
        return False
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
    return bool(row.get("announcement") or (rules().get("needs_voice") or {}).get(str(row.get("feature_id") or "")))


def announce(engine, actor, source, words):
    """The words carry even if the creature that spoke them is invisible."""
    from .senses import EARSHOT_FT
    from .stealth import reveal
    from .zones import muffled

    reveal(engine, actor, source, "spoke")
    listeners = [other.entity_id for other in engine.state.actors.values() if other.active and other is not actor
                 and engine._distance_actor_to_actor(actor, other) <= EARSHOT_FT
                 and not muffled(engine, other) and can_hear_from(engine, actor, other, source)]
    if listeners and not muffled(engine, actor):
        engine._append_event("PASSIVE_TRIGGERED", source, actor_id=actor.entity_id,
                             payload={"audience_actor_ids": listeners, "log": f"Heard {actor.display_name}: {words}"})


def _through_silence(engine: Any, actor: Any, aspect: str | None) -> bool:
    from .source_compilation import _traits

    return bool(aspect and any(row["aspect"] == aspect for row in _traits(engine, actor, "through_silence")))


def voiceless(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    if action is not None and silenced(actor) and needs_voice(action) and not _through_silence(engine, actor, ((action.parameters or {}).get("typed") or {}).get("aspect")):
        return False
    return None


def stifled(engine: Any, actor: Any, typed: dict[str, Any]) -> bool:
    """"Verbal techniques fail unless the caster passes a save" (rule ``voice_save``, the ability, on a condition or an area's inside row)."""
    from .history_feed import note
    from .source_expressions import numbers_of
    from .typed_executor import condition_rule_instances
    from .typed_reactions import _spoken

    if _through_silence(engine, actor, typed.get("aspect")):
        return False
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

    for subject in typed_executor.effect_subjects(ctx, eff, harmful=True):
        concentration.end_all_held(ctx.engine, subject, "SEALED")
        ctx.engine._end_concentration(subject, "SEALED")


def concentration_save(ctx: Any, eff: dict[str, Any]) -> None:
    """"If the target is concentrating, it immediately makes a Concentration saving throw against your Save DC" (Locked
    Breath Method): a failure ends its most recent Concentration technique (combat/concentration.py).

    """
    from . import concentration, typed_executor
    from .gate2_engine import SYSTEM_CONCENTRATION

    dc = int(ctx.numbers.get("save_dc") or 10)
    for subject in typed_executor.effect_subjects(ctx, eff, harmful=True):
        if not subject.active or subject.concentration is None:
            continue
        modes = concentration.save_contributions(ctx.engine, subject)
        asked = str(eff.get("mode") or "").upper()
        if asked in ("ADVANTAGE", "DISADVANTAGE"):
            modes.add(asked)
        roll = ctx.engine._roll_save(subject, "CON", dc, SYSTEM_CONCENTRATION,
                                     roll_context={"save_modes": sorted(modes)})
        if roll.total < dc:
            ctx.engine._end_concentration(subject, "FAILED_SAVE")


def can_hear_from(engine: Any, speaker: Any, listener: Any, source: str = '') -> bool:
    """Native hearing plus sound-blocking condition rules, shared by recipient routes.

    The listener's Deafened rule remains authoritative. No query consumes a use.
    """
    from .typed_executor import cant_hear, condition_rules
    if source:
        from .typed_reactions import _aspect

        action = engine.action_catalog.get(source)
        aspect = ((getattr(action, "parameters", None) or {}).get("typed") or {}).get("aspect") or _aspect(source)
        if _through_silence(engine, speaker, aspect):
            return True
    seen = {shout for rule in condition_rules(speaker) for shout in rule.get('seen_shouts') or ()}  # whoever sees this Shout takes it in
    if seen and listener.team_id == speaker.team_id:
        from .target_knowledge import can_see

        action = engine.action_catalog.get(source)
        if action is not None and action.parameters["typed"]["source"] in seen and can_see(engine, listener, speaker):
            return True
    from .stealth import sign_hidden

    return not cant_hear(listener) and not sign_hidden(listener, speaker, "sound")
