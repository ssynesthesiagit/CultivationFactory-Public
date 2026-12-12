"""Source-qualified Immunity conversion shared by Venom and Maw defenses.

Legacy True replies convert all matching Immunity. A mapping may instead name
exact modifier_ids / feature_ids; it cannot convert an unselected overlapping
source. Inputs are the defenses that the native resolver already found legal.
This pure fold creates no immunity, condition, duration, or acquisition right.
"""

from __future__ import annotations

from typing import Any


def immunity_result(modifier_ids, feature_ids, replies):
    modifiers, features = set(modifier_ids), set(feature_ids)
    selected_modifiers, selected_features = set(), set()
    all_sources = False
    for reply in replies:
        if type(reply) is bool:
            all_sources = all_sources or reply
            continue
        if not isinstance(reply, dict) or set(reply) - {'modifier_ids', 'feature_ids'}:
            raise ValueError('Immunity conversion requires bool or source-qualified identifiers')
        for key, selected in (('modifier_ids', selected_modifiers), ('feature_ids', selected_features)):
            values = reply.get(key, [])
            if not isinstance(values, list) or any(not isinstance(v, str) or not v for v in values):
                raise ValueError('Immunity conversion identifiers must be nonempty strings')
            selected.update(values)
    if all_sources:
        return False, bool(modifiers or features)
    converted = bool(modifiers & selected_modifiers or features & selected_features)
    remains = bool(modifiers - selected_modifiers or features - selected_features)
    return remains, converted


# ---- folded from combat/ext/resistance_bypass.py (ENGINEIN3B) ----
CONDITION = "condition:typed.resistance_bypass"

#: Whose damage may ignore the bypass.  Both are printed sentences; neither is the default by accident.
SCOPE_CHOOSER = "chooser"     # "does not apply to your Spear talents against it"
SCOPE_ANYONE = "anyone"       # "does not apply", with no source named
SCOPES = (SCOPE_CHOOSER, SCOPE_ANYONE)


def scope_of(row: dict[str, Any]) -> str:
    """The printed attacker scope of one row or saved record: ``chooser`` unless it says ``anyone``."""
    value = str(row.get("attacker_scope") or "").strip().lower()
    if value not in SCOPES:
        return SCOPE_CHOOSER
    return value


def records(engine: Any, actor: Any) -> list[dict[str, Any]]:
    """The ignored-Resistance records on ``actor``, newest last.  Empty for every other creature.

    Public so a shared helper (or a test) can read a bypass without touching a private function.
    """
    if actor is None:
        return []
    return [{"instance_id": key, **(condition.data or {})} for key, condition in actor.conditions.items()
            if condition.condition_id == CONDITION]


def _names(kinds: Any) -> str:
    """``["piercing", "force"]`` or ``"PIERCING|FORCE"`` -> "Piercing and Force"."""
    if isinstance(kinds, (list, tuple, set)):
        parts = [str(kind) for kind in kinds]
    else:
        parts = [part for part in str(kinds or "").replace("|", ",").split(",") if part.strip()]
    return " and ".join(part.strip().title() for part in parts)


def _reading(who: str, name: str, kinds: Any, until: str, sphere: str, scope: str = SCOPE_CHOOSER) -> str:
    """One plain sentence: whose Resistance is set aside, to what, and until when."""
    named = _names(kinds)
    if not sphere:
        clause = f"Resistance to {named} damage does not apply against {name}"
    elif scope == SCOPE_ANYONE:
        clause = (f"Any {_sphere_word(sphere)} technique's {named} damage ignores {name}'s Resistance")
    else:
        clause = f"{who}'s {_sphere_word(sphere)} techniques ignore {name}'s Resistance to {named} damage"
    return f"{clause} {until}." if until else f"{clause}."


def _handling(who: str, name: str, kinds: Any, sphere: str, scope: str, until: str) -> str:
    """The pill's second line: exactly whose damage may ignore it, in the same plain words as the first line.

    The first line names the creature whose Resistance is set aside; this one names the creature that *benefits*
    and must not promise more than execution does.  ``ignores_chosen_creature_resistance`` ignores a packet only
    when its attacker is the chooser (unless the sentence named no source), its ability is in the named Aspect when
    the row names one, and its damage is one of the named types -- so an Aspect-limited ``anyone`` sentence promises
    every creature's Spear techniques, not every creature's damage, and an Aspect-less ``chooser`` sentence promises
    the chooser's own techniques of those types, not only the technique that placed it.
    """
    named = _names(kinds)
    when = f" {until}" if until else ""
    only = (f"Only {name}'s Resistance to {named} damage is set aside{when}; nothing else about "
            f"{name}'s defences changes")
    if scope == SCOPE_ANYONE:
        if sphere:
            return f"{only}. Every creature's {_sphere_word(sphere).lower()} techniques deal their {named} damage " \
                   f"through that Resistance"
        return f"{only}. Any creature's {named} damage goes through that Resistance"
    if sphere:
        return f"{only}. Only the {_sphere_word(sphere).lower()} techniques of {who} deal their {named} damage " \
               f"through that Resistance, never {name}'s own"
    return f"{only}. Only the techniques of {who} deal their {named} damage through that Resistance, " \
           f"never {name}'s own"


def _sphere_word(sphere: str) -> str:
    """The printed Aspect's own name for a source's abilities ("Spear techniques")."""
    tail = str(sphere or "").rsplit(".", 1)[-1].replace("_", " ")
    return tail.title() if tail else ""


def target_resistance_ignored(ctx: Any, effect_row: dict[str, Any]) -> None:
    """Put the printed bypass on every declared subject.  No subject, no condition and no rider."""
    from .typed_executor import effect_subjects, stated_expiry

    # the printed order, not an alphabetical one: the sentence a player reads names them as written
    kinds = list(dict.fromkeys(str(kind).upper() for kind in effect_row.get("damage_types") or []))
    if not kinds:
        return
    sphere = str(effect_row.get("by_sphere") or "")
    scope = scope_of(effect_row)
    for subject in effect_subjects(ctx, effect_row, harmful=True):
        who = ctx.actor.display_name
        expires = stated_expiry(ctx, effect_row, subject, condition=True) or ctx.expires_on()
        from .status_text import until_words
        until = until_words(ctx.engine, expires, actor=ctx.actor, holder=subject)
        reading = _reading(who, subject.display_name, kinds, until, sphere, scope)
        data = {"anchor_id": ctx.actor.entity_id, "damage_types": "|".join(kinds), "by_sphere": sphere,
                "attacker_scope": scope, "label": "Resistance ignored", "until": until, "reading": reading}
        ctx.engine._apply_condition(subject, CONDITION, ctx.source, ctx.actor.entity_id,
                                    expires_on=expires, data=data)


def ignores_chosen_creature_resistance(engine: Any, kind: str, typed: dict[str, Any],
                                       source_actor_id: str | None, target: Any = None, ordinary: bool = False) -> bool | None:
    """True only for the creature that was chosen, a source inside the printed scope and a named damage type.

    ``kind`` is upper case, ``typed`` is the incoming packet's own ability.  The printed attacker scope is read
    from the record: ``chooser`` (the sentence named "your" talents) needs the creature that chose it, ``anyone``
    (the sentence named no source) does not, which is what World-Transfixing Point says.  A named ``by_sphere``
    still limits the packet's own Aspect either way.
    """
    if target is None or not source_actor_id:
        return None
    for record in records(engine, target):
        if str(record.get("anchor_id") or "") != source_actor_id \
                and scope_of(record) != SCOPE_ANYONE:
            continue
        if kind not in str(record.get("damage_types") or "").split("|"):
            continue
        sphere = str(record.get("by_sphere") or "")
        if sphere and str((typed or {}).get("sphere") or "") != sphere:
            continue
        return True
    return None


def ignored_resistance_text(engine: Any, holder: Any, row: dict[str, Any],
                            data: dict[str, Any]) -> dict[str, str] | None:
    """Say on the condition pill whose Resistance is set aside, to what, and until when."""
    if str(row.get("condition_id") or "") != CONDITION:
        return None
    record = {**(data or {})}
    anchor = engine.state.actors.get(str(record.get("anchor_id") or "")) if engine is not None else None
    who = anchor.display_name if anchor is not None else "the creature that chose it"
    sphere, scope = str(record.get("by_sphere") or ""), scope_of(record)
    reading = str(record.get("reading") or _reading(who, getattr(holder, "display_name", "it"),
                                                   record.get("damage_types"), str(record.get("until") or ""),
                                                   sphere, scope))
    return {"text": reading, "handling": _handling(who, getattr(holder, "display_name", "it"), record.get("damage_types"),
                                                   sphere, scope, str(record.get("until") or ""))}
