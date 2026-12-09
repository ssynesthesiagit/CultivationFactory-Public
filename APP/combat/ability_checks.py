"""Ability-check modifiers shared by restraint, skill, Hidden Eye and mount checks.

Summons persist their own score modifiers separately from saves, which may use
their owner's statistics. Older compiled checks and roster templates retain
their historical numbers when no separate modifier source is available.
"""
from typing import Any

from .sheet_fields import canonical_skill_name


def passive_score(skill_bonus: int) -> int:
    """The standing passive check, before any situational bonuses or overrides."""
    return 10 + skill_bonus


def ordinary_check_bonus(engine: Any, actor: Any, ability: str, skill: str, *,
                         numbers: dict[str, Any] | None = None) -> int | None:
    """Recorded skill or ordinary modifier; None means the check is unsupported.

    Used by optional Study actions, including native and older catalogues.
    Saving-throw proficiency cannot reveal an ordinary ability modifier.
    No missing statistic is invented and existing legacy callers stay unchanged.
    """
    value = _listed_skill_bonus(engine, actor, skill)
    return value if value is not None else _recorded_modifier(actor, ability, engine=engine, numbers=numbers)


def _recorded_modifier(actor: Any, ability: str, *, engine: Any = None,
                       numbers: dict[str, Any] | None = None) -> int | None:
    from .compiled_numbers import sealed_actor_numbers

    if (summon := getattr(actor, "summon", None)) and "ability_mods" in summon:
        numbers = summon
    elif engine is not None and "ability_mods" not in (numbers or {}):
        numbers = sealed_actor_numbers(engine, actor)
    value = ((numbers or {}).get("ability_mods") or {}).get(ability.upper())
    return int(value) if value is not None else None


def proficiency_rank(row: dict[str, Any]) -> int | None:
    """Explicit skill proficiency for the compiler, Expertise grants and roll exclusions.

    Totals cannot distinguish proficiency from unrelated bonuses. Unknown legacy
    ranks remain unknown; no caller may infer Expertise from a large modifier.
    """
    rank = row.get("proficiency_multiplier")
    if type(rank) is int and rank in (0, 1, 2):
        return rank
    label = str(row.get("proficiency") or "").lower()
    if label in {"expertise", "proficient", "untrained", "none"}:
        return {"expertise": 2, "proficient": 1, "untrained": 0, "none": 0}[label]
    if row.get("expertise") is True:
        return 2
    if row.get("proficient") is False:
        return 0
    return None


def roll_skill_proficiency(engine: Any, actor: Any, roll: Any) -> int | None:
    """Read the rolled skill's provenance, for Fate and other PB stacking exclusions.

    Scoped opposed checks name their skill; native Hide/Search encode it in the
    reason. Old bundles without ranks and unnamed reaction checks stay unknown.
    """
    context = engine.d20_context(roll) or {}
    skill = context.get("skill")
    bundle = next((row for row in getattr(engine, "typed_bundle_documents", ()) or ()
                   if row.get("actor_id") == actor.entity_id), {})
    ranks = bundle.get("skill_proficiency") or {}
    if not skill and str(roll.reason).startswith("CHECK:"):
        skill = str(roll.reason).rpartition(":")[2]
    return ranks.get(canonical_skill_name(skill))


def _listed_skill_bonus(engine: Any, actor: Any, name: str) -> int | None:
    bundle = next((row for row in getattr(engine, "typed_bundle_documents", ()) or ()
                   if row.get("actor_id") == actor.entity_id), {})
    key = canonical_skill_name(name)
    value = (bundle.get("skills") or {}).get(key, (actor.skills or {}).get(key))
    return int(value) if value is not None else None


def skill_bonus(engine: Any, actor: Any, name: str, fallback: int) -> int:
    """Sheet skill total shared by Scoundrel and general opposed checks.

    Compiled bundle skills precede native actor skills; neither adds proficiency
    twice. The supplied ability modifier is used only when no skill is recorded.
    """
    value = _listed_skill_bonus(engine, actor, name)
    return value if value is not None else int(fallback)


def key_modifier(engine: Any, actor: Any, *, numbers: dict[str, Any] | None = None) -> int:
    """The creature's own Key Ability modifier, the spellcasting ability this system casts from.

    Owner text, Minor Qi Arts: "Use your Key Ability as the spellcasting ability". Used by
    combat/typed_executor.resolve_opposed_check's ``kind: "key_ability"`` target check (a
    printed "its spellcasting ability check") and by combat/ext/contests.py, which ranks the
    printed alternatives a defender may choose between. A creature that compiled no numbers
    falls back to +2, the same default combat/ext/needle.py uses. Read-only.
    """
    if numbers is None:
        from .ext.needle import numbers_of

        numbers = numbers_of(engine, actor)
    value = (numbers or {}).get("key_mod")
    return int(value) if value is not None else 2


def ability_modifier(actor: Any, ability: str, *, engine: Any = None, numbers: dict[str, Any] | None = None,
                     fallback: int | None = None) -> int:
    """Read the check's modifier source, not a mutable copy on the actor.

    Summons use their own modifiers. Scoped packets may supply a complete
    modifier map (including an empty one); otherwise callers with an engine
    can read the actor's sealed build. Without a recorded modifier, callers
    retain their score or legacy fallback.
    """
    modifier = _recorded_modifier(actor, ability, engine=engine, numbers=numbers)
    if modifier is not None:
        return modifier
    return int(actor.saving_throws.get(ability.upper(), 0) if fallback is None else fallback)


VISUAL_CONCEALMENT = "visual_concealment"
# The hazard a check carries when its outcome turns on sound: a Stealth check made
# to avoid being heard, a Perception check made by hearing. The engine's own
# checks declare it (combat/stealth.py: the Hide check avoids detection, which
# this engine models by sight and sound -- its detection counterpart, the Search
# check, is hearing-sensitive, since muffled sound gives it Disadvantage), so a
# scoped check mode (a check_against rule, or a check_mode rule's "hazards" list,
# typed_executor.check_modes) reaches exactly the checks that rely on sound and
# never an unrelated one. Any printed hazard name may be used; this one is the
# shared spelling for Sound-Aspect abilities.
SOUND_RELIANCE = "sound_reliance"


def hide_check_mode(engine: Any, actor: Any) -> str:
    """The mode for a Dexterity (Stealth) check made to hide, from every source, including the scoped ones.

    Used by combat/stealth.py ``hide`` and by the two Hide attempts that roll their own die
    (combat/ext/eye_reflexive_stealth.py, combat/ext/riders14_eye.py ``vanish``). A Hide check is by its nature
    a check that relies on visual concealment, so it is the one Stealth check that carries the
    ``visual_concealment`` hazard: a printed "Disadvantage on Dexterity (Stealth) checks relying on visual
    concealment" (Radiance's Expose False Form) is filed as a ``check_against`` condition naming that hazard, and
    a Stealth check made for any other reason -- sneaking past on sound, or scent -- never names it and is left
    alone. ``check_mode`` itself is unchanged, so every other check and every existing saved fight is.
    """
    from .typed_executor import check_mode

    return check_mode(actor, "DEX", "Stealth", engine=engine, hazards=(VISUAL_CONCEALMENT,))
