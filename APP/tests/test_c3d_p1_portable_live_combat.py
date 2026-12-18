from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_c3d_p1_api_ui_contract_includes_martial_focus_and_owner_labels():
    models = (ROOT / "app/models.py").read_text(encoding="utf-8")
    javascript = (ROOT / "static/app.js").read_text(encoding="utf-8")
    html = (ROOT / "static/index.html").read_text(encoding="utf-8")
    assert "martial_focus_current" in models
    assert 'martial_focus_current: resourceValue("martial_focus")' in javascript
    assert '"Installed Character · Combat Ready · Primary Combatant when selected"' in javascript
    assert 'badge.textContent = "Ready for setup"' in javascript
    assert 'badge.textContent = "Unavailable"' in javascript
    assert 'advancedSummary.textContent = "Advanced Details"' in javascript
    assert "select any installed <strong>combat ready</strong> primary combatants" in html.casefold()


