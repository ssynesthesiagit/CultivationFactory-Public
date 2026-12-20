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


# ---- Engine modules must not import names combat.ext no longer provides ----
# Moved here from tests/test_combat_ext_imports.py (deleted on main by SDCUT4;
# the fold added these checks there). Most engine imports from combat.ext are
# lazy (inside a function), so importing the module alone cannot catch a name
# that was removed from combat.ext. That dangling-name failure is what
# ENGINFINAL8 shipped: seven multi-name ``from .ext import ..., objects, ...``
# lines still named the moved objects module and crashed every fight at runtime.
ENGINE_MODULES = (
    "combat.effect_kinds",
    "combat.gate2_engine",
    "combat.gate4_engine",
    "combat.action_legality",
    "combat.roll_checkpoints",
    "combat.typed_reactions",
)


@pytest.mark.parametrize("name", ENGINE_MODULES)
def test_engine_module_that_imports_from_ext_imports(name):
    import importlib

    importlib.import_module(name)


def _ext_provided_names(combat_dir: Path) -> set[str]:
    """Names ``from .ext import <name>`` can resolve: ext submodules, plus any
    name ext/__init__.py itself binds."""
    ext_dir = combat_dir / "ext"
    init_path = ext_dir / "__init__.py"
    if not init_path.exists():
        return set()  # ADDONSOUT1: the empty combat/ext package was deleted; it binds no names.
    provided = {path.stem for path in ext_dir.glob("*.py")}
    init_tree = ast.parse(init_path.read_text(encoding="utf-8"))
    for node in init_tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            provided.add(node.name)
        elif isinstance(node, ast.Assign):
            provided.update(t.id for t in node.targets if isinstance(t, ast.Name))
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            provided.add(node.target.id)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            provided.update(alias.asname or alias.name.split(".")[0] for alias in node.names)
    return provided


def test_engine_from_ext_import_names_exist():
    import combat

    combat_dir = Path(combat.__file__).resolve().parent
    provided = _ext_provided_names(combat_dir)
    dangling = []
    for path in sorted(combat_dir.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.ImportFrom):
                continue
            from_ext = (node.module == "ext" and node.level == 1) or node.module in {
                "combat.ext", "APP.combat.ext",
            }
            if not from_ext:
                continue
            for alias in node.names:
                if alias.name != "*" and alias.name not in provided:
                    dangling.append(f"{path.name}:{node.lineno}: {alias.name}")
    assert not dangling, "engine modules import names combat.ext no longer provides: " + ", ".join(dangling)


def test_engine_modules_have_no_unbound_global_names():
    """A fold that drops a local import leaves a NameError in a normal path (ENGINEIN4B).

    Static, so it needs no fight: a name a function uses but neither binds itself
    nor finds at module scope (and that is not a builtin) is unbound.
    """
    import builtins
    import symtable
    from pathlib import Path

    root = Path(__file__).resolve().parents[1] / "combat"
    allowed = set(dir(builtins)) | {"__file__", "__name__", "__doc__", "__package__",
                                    "__spec__", "__loader__", "__builtins__", "__path__"}
    problems = []
    for path in sorted(root.rglob("*.py")):
        table = symtable.symtable(path.read_text(encoding="utf-8"), str(path), "exec")
        if any(s.is_imported() and s.get_name() == "*" for s in table.get_symbols()):
            continue
        module_names = {s.get_name() for s in table.get_symbols()
                        if s.is_assigned() or s.is_imported() or s.is_namespace()} | allowed

        def walk(scope):
            for child in scope.get_children():
                for symbol in child.get_symbols():
                    if (symbol.is_referenced() and symbol.is_global()
                            and symbol.get_name() not in module_names):
                        problems.append(f"{path.relative_to(root.parent)}:{child.get_lineno()}: "
                                        f"{child.get_name()} uses unbound {symbol.get_name()}")
                walk(child)

        walk(table)
    assert not problems, "\n".join(problems[:20])
