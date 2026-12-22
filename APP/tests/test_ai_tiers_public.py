"""Public/offline tier and synthetic-fixture regressions; no combat runtime."""
from pathlib import Path

import pytest


from combat.ai_tiers import tier_for_power_band, tier_for_sheet


@pytest.mark.parametrize("band,tier", [(None, "TRICKY"), ("", "TRICKY"), ("supporting", "TRICKY"),
                                       ("heroic", "TRICKY"), ("rival/boss", "MASTERMIND"), ("unknown", "TRICKY")])
def test_tier_mapping(band, tier):
    assert tier_for_power_band(band) == tier
    assert tier_for_sheet({"advancement_history": {"all_owner_locks": [{"field": "power_band", "value": band}]}}) == tier



def test_creation_defaults_match_and_select_tricky(tmp_path, monkeypatch):
    from bs4 import BeautifulSoup
    from app.models import CharacterSheetCreateRequest, CreateProjectRequest, QuickBuildRequest
    from app.power_band import DEFAULT_POWER_BAND
    from character_builder.service import BUILDER_FORM_DEFAULT_POWER_BAND
    from character_creation.quick_build import QuickBuildQueue
    from inspect import signature
    from project_store.service import ProjectStore

    assert DEFAULT_POWER_BAND == "supporting"
    soup = BeautifulSoup((Path(__file__).resolve().parents[1] / "static/index.html").read_text(), "html.parser")
    for select_id in ("guidedPower", "quickBuildPower"):
        selected = soup.select(f"#{select_id} option[selected]")
        assert len(selected) == 1 and selected[0]["value"] == DEFAULT_POWER_BAND
    assert CharacterSheetCreateRequest().power_band == DEFAULT_POWER_BAND
    assert QuickBuildRequest(items=[{"seed": "one"}]).power_band == DEFAULT_POWER_BAND
    assert CreateProjectRequest(working_name="Test").quality_target == DEFAULT_POWER_BAND
    assert signature(ProjectStore.create_project).parameters["quality_target"].default == DEFAULT_POWER_BAND
    assert BUILDER_FORM_DEFAULT_POWER_BAND == DEFAULT_POWER_BAND

    queue = QuickBuildQueue(tmp_path, create_project=lambda **kw: None, lock_choices=lambda x: None,
                            start_run=lambda *a, **kw: None, finalize_run=lambda x: None)
    monkeypatch.setattr(queue, "_ensure_workers", lambda: None)
    batch = queue.submit(items=[{"seed": "one"}], target_cl=5)
    assert batch["power_band"] == DEFAULT_POWER_BAND
    assert tier_for_sheet({"power_band": batch["power_band"]}) == "TRICKY"
    assert tier_for_sheet({"power_band": "rival/boss"}) == "MASTERMIND"
    javascript = (Path(__file__).resolve().parents[1] / "static/app.js").read_text()
    assert 'document.getElementById("guidedCreate").reset()' in javascript
    assert 'document.getElementById("guidedPower").value = "rival/boss"' not in javascript
