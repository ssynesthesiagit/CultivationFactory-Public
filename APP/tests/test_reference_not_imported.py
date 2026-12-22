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
