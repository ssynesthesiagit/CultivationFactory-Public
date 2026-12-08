"""Nothing in APP loads the retired ability add-ons kept in reference/addons/ (STRIPALL, owner 2026-12-07).

The old add-on modules and their tests sit read-only at the repository root, outside APP, so the
engine can be rebuilt from them as data. They must never run again: an APP file that imports the
``reference`` package (any form: import, from-import, importlib, __import__, runpy) or puts a
path containing ``reference/addons`` on sys.path brings an add-on back into the game, and the
public test export would start shipping it. This scan names the file and line of every such site.
"""
from __future__ import annotations

import ast
import os
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1]
PACKAGE = "reference"
SKIP_DIRS = {"__pycache__", "node_modules"}
LOADERS = {"import_module", "__import__", "spec_from_file_location", "run_path", "run_module", "SourceFileLoader"}
PATH_CALLS = {"insert", "append", "extend", "addsitedir"}


def _strings(node: ast.AST) -> list[str]:
    return [leaf.value for leaf in ast.walk(node) if isinstance(leaf, ast.Constant) and isinstance(leaf.value, str)]


def _names_reference(text: str) -> bool:
    return text == PACKAGE or text.startswith(PACKAGE + ".")


def _addons_path(node: ast.AST) -> bool:
    """A path to reference/addons, written whole ("reference/addons") or in parts (Path(...) / "reference" / "addons")."""
    parts = {part for text in _strings(node) for part in text.replace("\\", "/").split("/")}
    return any("reference/addons" in text.replace("\\", "/") for text in _strings(node)) \
        or {"reference", "addons"} <= parts


def _is_sys_path(node: ast.AST) -> bool:
    return isinstance(node, ast.Attribute) and node.attr == "path" \
        and isinstance(node.value, ast.Name) and node.value.id == "sys"


def offending_lines(source: str, filename: str = "<source>") -> list[int]:
    """Line numbers in ``source`` that import ``reference`` or put reference/addons on sys.path."""
    tree = ast.parse(source, filename)
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import) and any(_names_reference(alias.name) for alias in node.names):
            found.append(node.lineno)
        elif isinstance(node, ast.ImportFrom) and not node.level and _names_reference(node.module or ""):
            found.append(node.lineno)
        elif isinstance(node, ast.Call):
            func = node.func
            name = func.attr if isinstance(func, ast.Attribute) else func.id if isinstance(func, ast.Name) else ""
            if name in LOADERS and node.args and isinstance(node.args[0], ast.Constant) \
                    and isinstance(node.args[0].value, str) and _names_reference(node.args[0].value):
                found.append(node.lineno)
            elif name in LOADERS and any(_addons_path(arg) for arg in node.args):
                found.append(node.lineno)
            elif name in PATH_CALLS and (name == "addsitedir" or _is_sys_path(getattr(func, "value", None))) \
                    and any(_addons_path(arg) for arg in node.args):
                found.append(node.lineno)
        elif isinstance(node, (ast.Assign, ast.AugAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            if any(_is_sys_path(target) for target in targets) and _addons_path(node.value):
                found.append(node.lineno)
    return sorted(set(found))


def _python_files() -> list[Path]:
    out = []
    for root, dirs, files in os.walk(APP):
        dirs[:] = [name for name in dirs if name not in SKIP_DIRS and not name.startswith(".")]
        out.extend(Path(root) / name for name in files if name.endswith(".py"))
    return sorted(out)


def test_no_app_file_imports_the_retired_addons():
    sites = []
    for path in _python_files():
        text = path.read_text(encoding="utf-8", errors="replace")
        if PACKAGE not in text:
            continue  # cheap pre-filter: an import of the package or a path to it names the word
        try:
            lines = offending_lines(text, str(path))
        except SyntaxError:
            continue  # not Python this interpreter parses (a template or fixture), so it cannot import anything
        sites.extend(f"{path.relative_to(APP)}:{line}" for line in lines)
    assert sites == [], "APP must not load reference/addons (STRIPALL): " + ", ".join(sites)


@pytest.mark.parametrize("source", [
    "import reference",
    "import reference.addons.combat.ext.trap as trap",
    "from reference.addons.combat.ext import trap",
    "from reference import addons",
    "import importlib\nimportlib.import_module('reference.addons.combat.ext.trap')",
    "__import__('reference.addons')",
    "import sys\nsys.path.insert(0, '/repo/reference/addons')",
    "import sys\nfrom pathlib import Path\nsys.path.append(str(Path(__file__).parents[2] / 'reference' / 'addons'))",
    "import sys\nsys.path += ['../reference/addons']",
    "import site\nsite.addsitedir('reference/addons')",
    "import runpy\nrunpy.run_path('../reference/addons/combat/ext/trap.py')",
])
def test_detector_flags_every_import_form(source):
    assert offending_lines(source) != []


@pytest.mark.parametrize("source", [
    "from .reference import thing",          # a relative module named reference inside a package is not the root folder
    "reference = 'see the printed reference'",
    "import sys\nsys.path.insert(0, '/repo/APP')",
    "x = 'reference/addons is read-only'",   # naming the folder in text loads nothing
])
def test_detector_ignores_what_loads_nothing(source):
    assert offending_lines(source) == []


FOLDED = (
    "action_help", "forged_ability_text", "replacement_variants", "summon_ability_costs", "summon_command",
    "lighting", "setting_status_text", "turn_words", "resistance_bypass", "ai_restraint",
    "shield_possession", "shield_wielding",
)


def folded_import_lines(source: str) -> list[int]:
    """Lines that import a module ENGINEIN3B folded into an engine file, from its old combat.ext path."""
    found = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("combat.ext"):
            module = node.module.split(".")
            if (len(module) > 2 and module[2] in FOLDED) or any(alias.name in FOLDED for alias in node.names):
                found.append(node.lineno)
        elif isinstance(node, ast.Import):
            found += [node.lineno for alias in node.names
                      if alias.name.startswith("combat.ext.") and alias.name.split(".")[2] in FOLDED]
    return sorted(set(found))


@pytest.mark.parametrize("source", [
    "from combat.ext import action_help",
    "from combat.ext import ai_restraint",
    "from combat.ext import shield_possession",
    "from combat.ext.shield_wielding import wielding_a_shield",
    "import combat.ext.lighting",
])
def test_detector_flags_a_folded_add_on_import(source):
    assert folded_import_lines(source) != []


@pytest.mark.parametrize("source", [
    "from combat import ai_tactics",
    "from combat.armour import wielding_a_shield",
    "from combat.lighting import darkness_maker",
    "from combat import defense_conversion",
])
def test_destination_imports_are_not_folded_add_ons(source):
    assert folded_import_lines(source) == []
