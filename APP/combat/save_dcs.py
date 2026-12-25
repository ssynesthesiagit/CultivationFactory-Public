"""The printed Save DCs a creature defends a check with, and nothing else.

Owner 2026-10-05 (AUTO16f1 review, finding 1): "Make a Sound Check against the triggering
creature's Save DC, Cultivation Save DC, or named Aspect Save DC" is a comparison with a
number. Rolling a defending saving throw instead (what ``kind: save`` does) uses a stat the
printed line never names and adds a second die. This module is the one place that answers
"what is that creature's Save DC", so a printed DC and a rolled save can never be confused
for one another again.

Who uses it:
  * combat/typed_executor.resolve_opposed_check -- the ``kind: "dc"`` branch of a target check
    (any printed "your check against X's <name> Save DC").
  * combat/ext/contests.py -- ``select_check``, so a defender picking between several printed
    DC alternatives ranks them, and combat/ext/contests.py's own prompt names the one used.

Five bases, all read from the defender's own sealed numbers (``combat/ext/needle.numbers_of``
-- the compiled numbers that survive a table commit and reload):
  ``save_dc``      the creature's own Save DC: the Save DC its sheet records, else
                   8 + Proficiency Bonus + Key Ability modifier.
  ``cultivation`` 8 + Proficiency Bonus + Key Ability modifier. The Cultivation Save DC a
                   Aspect save uses.
  ``Aspect``      the same 8 + Proficiency Bonus + Key Ability modifier, because a named
                   Aspect's talent casts from the Key Ability too; it can differ from
                   ``save_dc`` only where a sheet records a Save DC of its own.
  ``strength``     8 + Proficiency Bonus + Strength modifier: a Shove.
  ``ten_plus_pb``  10 + Proficiency Bonus: how hard the creature is to read (Analyze).
  ``passive_perception``  10 + Wisdom (Perception): what a creature that does not notice the attempt answers with.

A creature with no compiled numbers falls back to Proficiency Bonus + 2, the same default
combat/ext/needle.py uses. This is a pure query: it reads no state, writes none, and rolls
nothing, so a saved fight reloads to the same number.
"""

from __future__ import annotations

from typing import Any

from .sheet_fields import published_total

# The printed names a typed row may use for a target check. Unknown names read as "own Save DC".
BASES = ("save_dc", "cultivation", "aspect", "ten_plus_pb", "strength", "dexterity", "passive_perception")
DEFAULT = "save_dc"


def numbers(engine: Any, actor: Any) -> dict[str, Any]:
    """The creature's own sealed combat numbers; ``{}`` when it compiled none."""
    from .needle import numbers_of

    return dict(numbers_of(engine, actor) or {})


def save_dc(engine: Any, actor: Any, basis: str = DEFAULT, *, aspect_id: str | None = None) -> int:
    """The number a check is compared against for this printed basis (see the module docstring)."""
    from .ability_checks import ability_modifier, key_modifier

    # No engine provider names a per-Aspect Save DC (STRIPALL); ``aspect_id``
    # stays accepted, and every basis uses the historical formula.
    sealed = numbers(engine, actor)
    pb = published_total(sealed.get("pb") if sealed.get("pb") is not None else getattr(actor, "proficiency_bonus", None), default=2)
    if str(basis) == "ac":
        return published_total(getattr(actor, "armor_class", None), default=10)
    if str(basis) == "passive_perception":
        from .ability_checks import ordinary_check_bonus, passive_score

        lent = [held.data["holds"] for held in actor.conditions.values() if (held.data or {}).get("holds") and (held.data.get("rule") or {}).get("passive_perception")]
        return max(passive_score(ordinary_check_bonus(engine, actor, "WIS", "Perception", numbers=sealed) or 0), *lent, 0)  # an ally's roll in its place
    if str(basis) == "ten_plus_pb":
        return 10 + pb
    if str(basis) in ("strength", "dexterity"):
        return 8 + pb + ability_modifier(actor, str(basis)[:3].upper(), engine=engine, numbers=sealed)
    formula = 8 + pb + key_modifier(engine, actor, numbers=sealed)
    if str(basis) in ("cultivation", "aspect"):
        return formula
    return published_total(sealed.get("save_dc"), default=formula)