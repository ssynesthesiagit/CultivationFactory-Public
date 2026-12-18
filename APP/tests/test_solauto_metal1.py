"""Synthetic Metal clauses through compilation, table commit and cold replay.

The Hundred Needles Fan scrap choice and the Ninefold Adamant Body vent,
counter, Sharpen-doubling and pressure clauses were delivered by the Metal
add-on STRIPALL moved to reference/addons/combat/ext/metal_material_body.py;
their tests were removed as accepted debt (see lane report). The tests left
here cover what the typed data itself delivers today.
"""
import pytest

from combat.gate5_service import CombatService
from combat.tabletop_service import TabletopService
from tests import auto_worker1_support as H

FAN = "tianxia.talent.metal.iron_bone_internal_method_hundred_needles_fan"
BODY = "tianxia.talent.metal.ninefold_adamant_body_grounded_juggernaut_apex"
STOCK = "resource:named.metal_scrap_pouches"
STATE = "condition:typed.ninefold_adamant_body"


def cold(c, m):
    before = c._load_session(m).engine.state.model_dump(mode="json")
    c = CombatService(H.ROOT, c.userdata_root)
    session = c._load_session(m)
    assert session.engine.state.model_dump(mode="json") == before
    assert session.verify()["status"] == "PASS"
    assert session.mechanical.replay()["status"] == "PASS"
    return c, TabletopService(c, c.userdata_root), session.engine


def send(t, m, source, *, target=H.RIGHT, destination=None, option=None):
    def act(answers):
        session = t.combat._load_session(m)
        e = session.engine
        candidates = []
        for candidate in e.legal_candidates():
            action = e.action_catalog.get(candidate.source_definition_id)
            typed = (action.parameters or {}).get("typed") or {} if action else {}
            if typed.get("source") != source or (option is not None and typed.get("option") != option):
                continue
            if target is not None and target not in candidate.target_ids:
                # Cone/line activations select an aim cell rather than an entity.
                if candidate.destination != e.state.actors[target].position:
                    continue
            if destination is not None and (candidate.destination is None or
                    (candidate.destination.x, candidate.destination.y) != destination):
                continue
            candidates.append(candidate)
        assert candidates, (source, option)
        candidate = candidates[0]
        state = t.state(m)
        menu = state["menu"]
        return t.act(m, candidate.candidate_id, menu["decision_id"], menu["state_version"],
                     state["last_sequence"], answers)
    return act


def picks(p):
    source = p["context"]["reaction_source_id"]
    if source == "choice:needle.metal_fan_scrap":
        return ["scatter"]
    if source == "choice:needle.rider_targets":
        return [H.RIGHT]
    if source == "choice:needle.ninefold_vent":
        return ["resource:core.qi"]
    if source == "choice:needle.ninefold_counter":
        return ["counter"]
    return [p["choice"]["options"][0]["id"]]


def stock_sheet(count):
    def edit(doc, aid):
        if aid == H.LEFT:
            doc.setdefault("equipment", []).append({"metal_scrap_pouches": count})
    return edit


def test_fan_without_recorded_material_has_no_material_choice(tmp_path):
    c, t, m = H.fight(tmp_path, [FAN])
    _, prompts = H.settle(send(t, m, FAN), picks)
    assert not any(p["context"]["reaction_source_id"] == "choice:needle.metal_fan_scrap"
                   for p in prompts)
    assert STOCK not in cold(c, m)[2].state.actors[H.LEFT].resources


def test_ninefold_strength_and_constitution_saves_not_dexterity(tmp_path):
    c, t, m = H.fight(tmp_path, [BODY], cause=[
        {"type": "save", "ability": a, "on_fail": [], "on_success": []}
        for a in ("str", "con", "dex")])
    H.settle(send(t, m, BODY, target=None), picks)
    H.turn(t, m, H.RIGHT)
    H.settle(lambda answers: H.act(t, m, "Cause", answers, target_id=H.LEFT), picks)
    _, _, e = cold(c, m)
    assert [v.payload["mode"] for v in e.events if v.event_type == "SAVE_ROLLED"] == [
        "ADVANTAGE", "ADVANTAGE", "NORMAL"]
