"""Every combat/ext plug-in imports cleanly, so a removed name cannot crash a release at runtime."""
import importlib
import pkgutil

import pytest

import combat.ext as ext

MODULES = sorted(m.name for m in pkgutil.iter_modules(ext.__path__))


@pytest.mark.parametrize("name", MODULES)
def test_combat_ext_module_imports(name):
    importlib.import_module(f"combat.ext.{name}")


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


def test_thrown_equipment_has_no_removed_grip_name():
    from combat import carry
    from combat.ext import thrown_equipment

    assert not hasattr(carry, "GRIP")
    source = open(thrown_equipment.__file__, encoding="utf-8").read()
    assert "import GRIP" not in source
