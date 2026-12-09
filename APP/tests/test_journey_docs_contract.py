"""Documentation contract for the shared journey hooks (architecture-guard regression).

Journey hooks are documented in the combat/ext/__init__.py module docstring (the guard reads only
that docstring), and a helper module imported by other plug-ins must say it is shared.
"""

import ast
from pathlib import Path

APP = Path(__file__).resolve().parents[1]


def _doc(rel):
    return ast.get_docstring(ast.parse((APP / rel).read_text(encoding="utf-8"))) or ""


def test_journey_activities_helper_is_documented_as_shared():
    doc = _doc("combat/ext/journey_activities.py")
    assert "shared" in doc.lower()
    assert "journey_institutions" in doc and "restful_dream_journey" in doc
