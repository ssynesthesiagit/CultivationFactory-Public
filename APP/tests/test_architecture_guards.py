"""Combat architecture ratchet, restored by ARCHGUARD1 (NIGHTREV F5, Wang-signed).

This file is the trimmed live successor of the version archived in
``reference/addons/tests/`` when STRIPALL removed the per-ability add-on
framework. Dropped with that framework: the ``tests.hook_docs`` catalogue
checks, hook/effect ownership and documentation checks, private cross-plugin
dependency and shared-helper documentation checks, feature-block duplicate
checks, rider-text checks, action-source ownership checks and the service
fights. What stays is the smallest set that can fail on today's code base:

(a) no new file under ``combat/ext/`` (that folder only shrinks, Blanca
    2026-12-09; engine modules still living there move out, never in);
(b) no ``@hook``/``@effect`` handler or registration revival (the hook
    framework in ``combat/ext/__init__.py`` is deleted; ability behaviour is
    typed data read by general engine code, not per-ability plug-ins);
(c) no runtime patching of engine functions from combat code;
(d) engine code under ``combat/`` (outside ``ext/``) must not name one
    specific typed ability id.

Exceptions below are today's measured hits on main (2026-12-10), frozen as
debt: a new site fails, and removing a site fails until its exception is
deleted. Static AST checks only; no git history, so this file runs anywhere.
"""
from __future__ import annotations

import ast
import functools
import re
from collections import Counter
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
COMBAT = APP / "combat"
EXT = COMBAT / "ext"

# (a) Every file under combat/ext/ today. A file may leave (moved into the
# engine by ENGINEIN lanes); a file may never arrive. Update only by removal.
EXT_FILES = frozenset({
    "__init__.py", "ability_lockout.py", "ability_source.py", "afflictions.py",
    "after_technique.py", "ammunition.py", "approach_lock.py", "area_suppression.py",
    "ash_talents.py", "attack_modifiers.py", "benefit_suppression.py", "blood_riders.py",
    "bound_objects.py", "charm_rules.py", "choice_costs.py", "choice_prompt.py",
    "companion_movement.py", "condition_events.py", "condition_lifecycle.py",
    "condition_ownership.py", "creature_kinds.py", "d20_floor.py", "d20_rewrite.py",
    "docket_senses.py", "docket_terrain.py", "docket_walls.py", "effect_choices.py",
    "effect_durations.py", "end_effect.py", "ends_if_incapacitated.py", "escape_checks.py",
    "escape_dc_text.py", "escape_options.py", "exposed.py", "extra_targets.py",
    "free_uses.py", "general_combat_riders.py", "granted_movement.py", "grapple_parts.py",
    "help_policy.py", "hold_escapes.py", "hold_still.py", "item_cultivation.py",
    "journey_activities.py", "journey_checks.py", "journey_path_resources.py",
    "journey_rolls.py", "journey_setup.py", "life_state.py", "map_positions.py",
    "martial_focus_action.py", "material_ledger.py", "menus.py", "mounts.py",
    "move_attack.py", "named_condition_suppression.py", "needle.py", "next_attack_damage.py",
    "object_properties.py", "objects.py", "object_subjects.py", "option_payments.py",
    "outcome_gates.py", "owner_damage_type.py", "paid_option.py", "passive_traits.py",
    "path_riders.py", "persist_augment.py", "piercing_areas.py", "placed.py",
    "push_lengthening.py", "qiweaving_common.py", "reach_bonus.py", "reaction_economy.py",
    "redirection.py", "repeat_saves.py", "rider_choices.py", "rider_outcomes.py",
    "riders_shared.py", "rider_support.py", "save_against.py", "save_bonus_status.py",
    "save_damage.py", "save_trigger_riders.py", "scoped_checks.py", "scoundrel_riders.py",
    "second_attack.py", "source_eligibility.py", "source_records.py", "spirit_assets.py",
    "spirit_traditions.py", "summon_lifetime.py", "suppressed_effects.py",
    "surface_areas.py", "system_bookkeeping.py", "tabik_dark.py", "target_limits.py",
    "teleport_steps.py", "terrain_damage.py", "thrown_equipment.py", "trigger_occurrence.py",
    "typed_choice.py", "weapon_hits.py", "willing_targets.py", "zero_hp_triggers.py",
})

# (c) Engine-internal state wiring the patch detector cannot tell from a
# plugin patch (measured 2026-12-10): the service layer binding
# ``legal_candidates``, reaction/healing frames hung on the engine, and plain
# constructor attribute writes. Debt, never permission for a new site.
PATCH_DEBT = Counter({
    ("combat/gate3_storage.py", "self.match_id"): 1,
    ("combat/gate5_service.py", "engine.legal_candidates"): 1,
    ("combat/movement_menu.py", "self.kind"): 1,
    ("combat/native_reactions.py", "engine._native_reaction_attack"): 1,
    ("combat/typed_reactions.py", "engine._pending_healing"): 1,
    ("combat/typed_reactions.py", "engine._typed_answered_reaction"): 1,
    ("combat/typed_reactions.py", "self.frame"): 1,
})

# (d) Sites where engine code still names a specific typed ability today
# (measured 2026-12-10). Move the behaviour into typed data / a general seam
# and delete the entry; never add one to silence a new special case.
# Two entries are bare namespace prefixes, not specific abilities:
# "resource:foundation." and "tianxia.talent." match the generic-prefix
# alternatives in ID_PATTERN; they stay only while code writes those
# namespaces, and are not ability debt to remove on their own.
CORE_ID_DEBT = {
    "combat/activation_settlement.py": Counter({"tianxia.talent.": 1}),
    "combat/armour.py": Counter({
        "SHIELD_BASE_SHIELD_TRAINING": 1,
        "tianxia.talent.equipment.shield_training": 1,
    }),
    "combat/character_adapter_service.py": Counter({
        "FIRE_TAL_BURNING_WEAPON": 1, "FIRE_TAL_FLAME_LASH": 1, "FIRE_TAL_FIRE_WARD": 1,
        "FIRE_TAL_COMBUSTIVE_STEP": 1, "FIRE_TAL_HEAT_HAZE": 1, "FIRE_TAL_FIREBALL_ART": 1,
        "TAL_SCOUNDREL_HIDDEN_TOOL_CACHE": 1,
    }),
    "combat/critical_attacks.py": Counter({"TAL_DUAL_WIELDING_CRITICAL_FOLLOW_UP": 2}),
    "combat/factory_compiler.py": Counter({
        "resource:foundation.": 1, "tianxia.talent.": 2,
        "TAL_DUAL_WIELDING_GREATER_BLADES": 2, "TAL_DUAL_WIELDING_AMBIDEXTERITY": 2,
        "TAL_DUAL_WIELDING_PAIRED_RHYTHM": 2, "TAL_DUAL_WIELDING_SYNCHRONOUS_ACCURACY": 2,
        "TAL_DUAL_WIELDING_FOLLOWING_STRIKE": 2, "TAL_DUAL_WIELDING_TANDEM_OFFENSIVE": 2,
        "TAL_DUAL_WIELDING_TWIN_WEAPON_TRAINING": 2, "TAL_FENCING_LUNGE": 1,
    }),
    "combat/stealth.py": Counter({"TAL_DARK_HIDE_IN_DARKNESS": 1}),
    "combat/summons.py": Counter({
        "tianxia.talent.beastmastery.mount_training": 1,
        "BEASTMASTERY_BASE_RIDER_PACKAGE": 2, "TAL_DEATH_DEATHLESS_GUARD": 2,
    }),
    "combat/unmaking.py": Counter({"passive:TAL_UNMAKING_LAST_INCH_CONTROL": 1}),
}
ID_PATTERN = re.compile(r"TAL_[A-Z0-9_]+|tianxia\.talent\.|foundation\.|[A-Z0-9_]+_BASE_[A-Z0-9_]+")


def _resolved_module(rel, node):
    """Dotted module an ``ImportFrom`` in the APP-relative file ``rel`` names.

    Relative levels resolve against the file's own package: level 1 is that
    package, level 2 its parent, and so on. An engine file such as
    ``combat/gate2_engine.py`` therefore resolves ``from . import
    typed_executor`` to ``combat.typed_executor`` (not ``combat.ext...``),
    while a file inside ``combat/ext/`` resolves the same import to
    ``combat.ext.typed_executor``. ``rel=None`` keeps the archived ext-only
    assumption for callers that pass a bare tree.
    """
    if node.level == 0:
        return node.module or ""
    package = Path(rel).parent.parts if rel else ("combat", "ext")
    base = package[: max(len(package) - (node.level - 1), 0)]
    parts = tuple(base) + (tuple(node.module.split(".")) if node.module else ())
    return ".".join(part for part in parts if part)


def _imports(tree, rel=None):
    aliases = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                aliases[alias.asname or alias.name.split('.')[0]] = alias.name if alias.asname else alias.name.split('.')[0]
        elif isinstance(node, ast.ImportFrom):
            module = _resolved_module(rel, node)
            for alias in node.names:
                aliases[alias.asname or alias.name] = (module.rstrip(".") + "." + alias.name).lstrip(".")
    return aliases


def _qualified(node, aliases):
    if isinstance(node, ast.Name):
        return aliases.get(node.id, node.id)
    if isinstance(node, ast.Attribute):
        return _qualified(node.value, aliases) + "." + node.attr
    return ast.unparse(node)


def patch_sites(tree, rel=None):
    """Find imported core writes and method replacements, including simple aliases.

    Instance state writes are legal. A callable assigned to an engine method is
    not. This is a source ratchet, not a security sandbox for arbitrary Python.
    ``rel`` is the APP-relative path of the file ``tree`` came from, used to
    resolve relative imports against that file's own package.
    """
    aliases = _imports(tree, rel)
    engine_names = {"engine", "engine_type", "self"}
    class_names = {"engine_type"}
    functions = {n.name for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and isinstance(node.value, (ast.Name, ast.Attribute)):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    aliases[target.id] = _qualified(node.value, aliases)
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call) and isinstance(node.value.func, ast.Name) and node.value.func.id == "type":
            for target in node.targets:
                if isinstance(target, ast.Name):
                    engine_names.add(target.id)
                    class_names.add(target.id)

    def is_patch(target, value):
        if isinstance(target, ast.Subscript) and isinstance(target.value, ast.Attribute) and target.value.attr == "__dict__" and isinstance(target.slice, ast.Constant) and isinstance(target.slice.value, str):
            target = ast.Attribute(value=target.value.value, attr=target.slice.value, ctx=ast.Store())
        if not isinstance(target, ast.Attribute):
            return False
        base = _qualified(target.value, aliases)
        imported_core = base.startswith("combat.") and not base.startswith("combat.ext.")
        callable_value = (isinstance(value, ast.Lambda) or
                          isinstance(value, ast.Attribute) and (value.attr in functions or _qualified(value, aliases).startswith("combat.") or value.attr.startswith('_') and _qualified(value.value, aliases) in engine_names) or
                          isinstance(value, ast.Name) and (_qualified(value, aliases) in functions or _qualified(value, aliases).startswith("combat.")) or
                          isinstance(value, ast.Call) and _qualified(value.func, aliases).endswith("MethodType"))
        engine = base in engine_names or base.endswith(".engine")
        return imported_core or base in class_names or base.startswith("type(engine)") or engine and callable_value

    sites = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            for target in node.targets if isinstance(node, ast.Assign) else [node.target]:
                if is_patch(target, node.value):
                    sites.append((ast.unparse(target), node.lineno))
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "setattr" and len(node.args) == 3 and isinstance(node.args[1], ast.Constant) and isinstance(node.args[1].value, str):
            target = ast.Attribute(value=node.args[0], attr=node.args[1].value, ctx=ast.Store())
            if is_patch(target, node.args[2]):
                sites.append((ast.unparse(target), node.lineno))
    return sites


@functools.cache
def _combat_trees():
    """Parse every combat module once per test session, keyed by APP-relative path."""
    return {p.relative_to(APP).as_posix(): ast.parse(p.read_text(encoding="utf-8"))
            for p in sorted(COMBAT.rglob("*.py"))}


def _ratchet(found, allowed, remedy):
    extra = Counter(key for key, _ in found) - allowed
    assert not extra, remedy + "\n" + "\n".join(f"{key}: line {line}" for key, line in found if key in extra)
    stale = allowed - Counter(key for key, _ in found)
    assert not stale, f"Remove resolved exceptions from the inline list: {dict(stale)}"


def core_id_sites(tree):
    docstrings = {id(n.body[0].value) for n in ast.walk(tree) if isinstance(n, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.body and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant) and isinstance(n.body[0].value.value, str)}
    return [(n.value, n.lineno) for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docstrings and ID_PATTERN.search(n.value)]


def test_no_new_file_under_combat_ext():
    actual = {p.relative_to(EXT).as_posix() for p in EXT.rglob("*") if p.is_file()}
    added = sorted(actual - EXT_FILES)
    assert not added, (
        "combat/ext/ only shrinks (Blanca 2026-12-09): new file(s) "
        + ", ".join(added)
        + ". Put engine code in a module under combat/ outside ext/, and notes in APP/docs/."
    )
    stale = sorted(EXT_FILES - actual)
    assert not stale, (
        "combat/ext/ only shrinks (Blanca 2026-12-09): file(s) left ext/ "
        + ", ".join(stale)
        + ". Remove them from EXT_FILES in this test so the list tracks the folder."
    )


def test_no_hook_or_effect_registration_revived():
    violations = []
    for rel, tree in _combat_trees().items():
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if rel == "combat/ext/__init__.py" and node.name in ("hook", "effect", "run", "register"):
                    violations.append(f"{rel}:{node.lineno}: registry function {node.name!r} defined")
                for decorator in node.decorator_list:
                    target = decorator
                    while isinstance(target, ast.Call):
                        target = target.func
                    name = target.attr if isinstance(target, ast.Attribute) else target.id if isinstance(target, ast.Name) else None
                    if name in ("hook", "effect", "register"):
                        violations.append(f"{rel}:{node.lineno}: @{ast.unparse(decorator)} handler registration")
            elif isinstance(node, ast.ImportFrom):
                module = _resolved_module(rel, node)
                from_ext = module == "combat.ext" or module.startswith("combat.ext.")
                if from_ext and any(alias.name in ("hook", "effect", "run", "register", "_HOOKS") for alias in node.names):
                    violations.append(f"{rel}:{node.lineno}: imports the deleted hook registry ({ast.unparse(node)})")
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in ("hook", "effect", "run", "register"):
                base = ast.unparse(node.func.value)
                if base == "ext" or base == "combat.ext" or base.endswith(".ext"):
                    violations.append(f"{rel}:{node.lineno}: calls deleted registry {ast.unparse(node.func)}")
            elif isinstance(node, ast.Name) and node.id == "_HOOKS":
                violations.append(f"{rel}:{node.lineno}: uses _HOOKS, the deleted hook registry")
            elif isinstance(node, ast.Attribute) and node.attr == "_HOOKS":
                violations.append(f"{rel}:{node.lineno}: uses _HOOKS, the deleted hook registry")
    assert not violations, (
        "The combat.ext hook/effect framework is deleted (STRIPALL); ability behaviour is typed data "
        "read by general engine code. Revival found:\n" + "\n".join(violations)
    )


def test_no_runtime_patching_of_engine_functions():
    found = [((rel, target), line) for rel, tree in _combat_trees().items() for target, line in patch_sites(tree, rel)]
    _ratchet(found, PATCH_DEBT, "Do not patch engine/core methods. Use a general, documented seam or default-inert hook.")


def test_core_names_no_new_specific_typed_ability_id():
    allowed = Counter({(rel, value): count for rel, counts in CORE_ID_DEBT.items() for value, count in counts.items()})
    found = [((rel, value), line) for rel, tree in _combat_trees().items()
             if not rel.startswith("combat/ext/") for value, line in core_id_sites(tree)]
    _ratchet(found, allowed, "Engine code must not name one specific typed ability; put ability-specific "
                             "behaviour in typed data, and add only general documented seams to core.")

