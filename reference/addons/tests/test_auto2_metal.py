"""Metal second pass through session execute_intent, table choices and cold reload.

The Insight is compiled from its finalized sheet. Synthetic hostile actions
provide exact pending save consequences; no live engine state is edited.
"""
import pytest

from combat.gate5_service import CombatService
from combat.tabletop_service import TabletopService
from tests import auto_worker1_support as H

INSIGHT = "insight.hard-meridian-breathing"


def table_fight(tmp_path, monkeypatch, ability="STR", hazard="prone", *, owned=True,
                dc=100, primary="Qi", drain=False, repeat=False, already_restrained=False):
    original = H.sheet

    def sheet(*args, **kwargs):
        doc = original(*args, **kwargs)
        if owned:
            doc.setdefault("spheres_and_talents", {})["cultivation_insight_record_ids"] = [INSIGHT]
        return doc

    monkeypatch.setattr(H, "sheet", sheet)
    effect = ({"type": "forced_movement", "direction": "away", "distance_ft": 5}
              if hazard == "forced_movement" else
              {"type": "condition", "condition": hazard, "duration": "until_start_of_next_turn"})
    if repeat:
        effect = {**effect, "duration": "one_minute", "repeat_save": {"ability": ability, "when": "end"}}
    cause = [{"type": "save", "ability": ability, "on_fail": [effect], "on_success": []}]
    c, t, m = H.fight(tmp_path, [], cause=cause, cause_save_dc=dc, left_resource=primary,
                      spheres=("tianxia.sphere.metal",) if owned else (),
                      right_spheres=("tianxia.sphere.metal",) if owned else (),
                      prepare=[{"type": "condition", "condition": "restrained", "applies_to": "self",
                                "duration": "one_minute"}] if already_restrained else
                              [{"type": "spend_resource", "resource_id": "resource:core.qi",
                                "flat": 100, "applies_to": "self"}] if drain else [],
                      prepare_target="SELF")
    if drain or already_restrained:
        H.resolve(lambda answers: H.act(t, m, "Prepare", answers))
    H.turn(t, m, H.RIGHT)
    return c, t, m


def cause(t, m, *, accept=True, source="Cause"):
    answers, prompts = [], []
    for _ in range(8):
        result = H.act(t, m, source, answers, target_id=H.LEFT if source == "Cause" else None)
        if result["status"] != "REACTION_REQUIRED":
            assert result["status"] == "COMMITTED", result
            return prompts
        prompt = result["reaction"]
        assert prompt["context"]["reaction_source_id"] == "reaction:typed." + INSIGHT, prompt
        prompts.append(prompt)
        answers.append({**prompt["context"], "selection": "USE" if accept else "DECLINE"})
    raise AssertionError("too many prompts")


def cold(c, m):
    before = c._load_session(m).engine.state.model_dump(mode="json")
    fresh = CombatService(H.ROOT, c.userdata_root)
    loaded = fresh._load_session(m)
    assert loaded.engine.state.model_dump(mode="json") == before
    assert loaded.verify()["status"] == "PASS"
    assert loaded.mechanical.replay()["status"] == "PASS"
    return fresh, TabletopService(fresh, c.userdata_root), loaded.engine


@pytest.mark.parametrize("case", ["missing", "DEX", "WIS", "unrelated", "success", "empty_pool"])
def test_hard_meridian_ineligible_saves_are_inert(tmp_path, monkeypatch, case):
    c, t, m = table_fight(tmp_path, monkeypatch,
        ability=case if case in ("DEX", "WIS") else "STR",
        hazard="frightened" if case == "unrelated" else "prone",
        owned=case != "missing", dc=-100 if case == "success" else 100,
        drain=case == "empty_pool")
    before = c._load_session(m).engine.state.actors[H.LEFT].resources.copy()
    assert not cause(t, m)
    _, _, e = cold(c, m)
    assert not any(v.event_type == "D20_REWRITTEN" and v.source_definition_id == INSIGHT for v in e.events)
    assert e.state.actors[H.LEFT].resources == before


def test_existing_restraint_does_not_qualify_an_unrelated_save(tmp_path, monkeypatch):
    c, t, m = table_fight(tmp_path, monkeypatch, hazard="frightened", already_restrained=True)
    assert not cause(t, m)
    _, _, e = cold(c, m)
    assert not any(v.event_type == "D20_REWRITTEN" and v.source_definition_id == INSIGHT for v in e.events)
