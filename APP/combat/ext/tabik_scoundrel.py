"""Shared skill query API: skill is a creature's skill bonus and modifier is one ability score's bonus, used by
tabik_dark; that public name pair is the entry point (effect_transfer, its former consumer, is cut).

The old Way of the Scoundrel add-on is kept read-only in reference/addons/combat/ext/tabik_scoundrel.py (STRIPALL
2026-12-07).
"""

from __future__ import annotations

from typing import Any


def modifier(score: int) -> int:
    return (int(score) - 10) // 2


def skill(engine: Any, creature: Any, name: str, fallback: int) -> int:
    """A fighter's skill bonus: its sheet's (a compiled character's bundle "skills"), else the fallback."""
    from ..ability_checks import skill_bonus

    return skill_bonus(engine, creature, name, fallback)
