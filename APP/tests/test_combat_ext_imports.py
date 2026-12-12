"""Every combat/ext plug-in imports cleanly, so a removed name cannot crash a release at runtime.

The engine modules that import from combat.ext are imported too, and their
import lists are checked statically: most of those imports are lazy (inside a
function), so importing the module alone cannot catch a name that was removed
from combat.ext. That dangling-name failure is what ENGINFINAL8 shipped: seven
multi-name ``from .ext import ..., objects, ...`` lines still named the moved
objects module and crashed every fight at runtime.
"""
import ast
import importlib
import pkgutil
from pathlib import Path

import pytest

import combat
import combat.ext as ext

MODULES = sorted(m.name for m in pkgutil.iter_modules(ext.__path__))

# Engine modules whose ``from .ext import ...`` lists must keep resolving.
ENGINE_MODULES = (
    "combat.effect_kinds",
    "combat.gate2_engine",
    "combat.gate4_engine",
    "combat.action_legality",
    "combat.roll_checkpoints",
    "combat.typed_reactions",
)


@pytest.mark.parametrize("name", MODULES)
def test_combat_ext_module_imports(name):
    importlib.import_module(f"combat.ext.{name}")


@pytest.mark.parametrize("name", ENGINE_MODULES)
def test_engine_module_that_imports_from_ext_imports(name):
    importlib.import_module(name)


def _ext_provided_names(combat_dir: Path) -> set[str]:
    """Names ``from .ext import <name>`` can resolve: ext submodules, plus any
    name ext/__init__.py itself binds."""
    provided = {path.stem for path in (combat_dir / "ext").glob("*.py")}
    init_tree = ast.parse((combat_dir / "ext" / "__init__.py").read_text(encoding="utf-8"))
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


def test_thrown_equipment_has_no_removed_grip_name():
    from combat import carry
    from combat.ext import thrown_equipment

    assert not hasattr(carry, "GRIP")
    source = open(thrown_equipment.__file__, encoding="utf-8").read()
    assert "import GRIP" not in source
