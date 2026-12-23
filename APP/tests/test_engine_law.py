"""Engine law: no ability or talent id checked by name in core engine code.

Ported from reference/addons/tests/test_architecture_guards.py
(test_core_has_no_new_ability_special_cases) after HOOKCUT5B moved that file
out of APP/tests. Ability behaviour is typed data read by general engine
code, so a new ability-id string in a core module is a failure, not debt.
Existing sites below are frozen exceptions: remove an entry when its site
moves to typed data or a general seam, never add one to silence a new site.
"""
from __future__ import annotations

import ast
import re
from collections import Counter
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1]
CORE = ("typed_executor", "typed_reactions", "factory_compiler", "zones", "summons",
        "tabletop_service", "gate5_service")

# Frozen sites that predate this law. Generic namespace prefixes are not
# abilities; retain those two conventions.
CORE_ID_DEBT = {
    "factory_compiler": Counter({
        "resource:foundation.": 1, "tianxia.talent.": 2,
        "TAL_DUAL_WIELDING_GREATER_BLADES": 2,
        "TAL_DUAL_WIELDING_AMBIDEXTERITY": 2,
        "TAL_DUAL_WIELDING_PAIRED_RHYTHM": 2,
        "tianxia.talent.dual_wielding.pair_talents_modify_or_replace_paired_strike#synchronous_accuracy": 2,
        "tianxia.talent.dual_wielding.pair_talents_modify_or_replace_paired_strike#following_strike": 2,
        "TAL_DUAL_WIELDING_TANDEM_OFFENSIVE": 2,
        "TAL_DUAL_WIELDING_TWIN_WEAPON_TRAINING": 2,
        "tianxia.talent.the_piercing_needle.lunge_thrust_1_turn": 1,
    }),
    "summons": Counter({"tianxia.talent.death.deathless_guard_corpse_command": 2,
                         "tianxia.talent.beastmastery.lookout_mount_training": 1,
                         "BEASTMASTERY_BASE_RIDER_PACKAGE": 2}),
}
ID_PATTERN = re.compile(r"TAL_[A-Z0-9_]+|tianxia\.talent\.|foundation\.|[A-Z0-9_]+_BASE_[A-Z0-9_]+")


def core_id_sites(tree):
    docstrings = {id(n.body[0].value) for n in ast.walk(tree) if isinstance(n, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.body and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant) and isinstance(n.body[0].value.value, str)}
    return [(n.value, n.lineno) for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docstrings and ID_PATTERN.search(n.value)]


def _ratchet(found, allowed, remedy):
    extra = Counter(key for key, _ in found) - allowed
    assert not extra, remedy + "\n" + "\n".join(f"{key}: line {line}" for key, line in found if key in extra)
    stale = allowed - Counter(key for key, _ in found)
    assert not stale, f"Remove resolved exceptions from the commented allow-list: {dict(stale)}"


@pytest.mark.parametrize("module", CORE)
def test_core_has_no_new_ability_special_cases(module):
    tree = ast.parse((APP / "combat" / (module + ".py")).read_text())
    found = core_id_sites(tree)
    _ratchet(found, CORE_ID_DEBT.get(module, Counter()), f"combat/{module}.py: put ability-specific IDs/behavior in typed data; add only general documented seams to core.")
