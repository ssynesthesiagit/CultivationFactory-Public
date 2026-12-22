"""Reed Slip's synthetic setup must not import unrelated integration tests."""
import ast
from pathlib import Path


def test_reed_slip_setup_imports_helpers_not_other_test_modules():
    root = Path(__file__).parent
    pending = [root / "test_reed_slip_parent.py"]
    seen = set()
    while pending:
        path = pending.pop()
        if path in seen:
            continue
        seen.add(path)
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            modules = ([node.module or ""] if isinstance(node, ast.ImportFrom) else
                       [alias.name for alias in node.names] if isinstance(node, ast.Import) else [])
            for module in modules:
                if not module.startswith("tests."):
                    continue
                name = module.split(".")[1]
                assert not name.startswith("test_"), (
                    f"{path.name}:{node.lineno} imports {module}; use a synthetic support helper "
                    "rather than pulling another integration test into the public export"
                )
                pending.append(root / f"{name}.py")
