"""Shared Fire table helpers for tests.test_auto2_fire_r1.

The two choice tests that lived here (Incinerating Lance's resistance
choice and White-Hot Focus's resistance choice) were removed in
MAINREDMUSE117: both behaviours were implemented only by STRIPALL add-ons
(combat/ext/activation_resistance.py and combat/ext/fire_sphere.py, now in
reference/addons/), and no live engine code reads the
``activation_resistance_choice`` effect or the ``white_hot_focus_*`` states.
"""
from __future__ import annotations

import os
import shutil
from pathlib import Path

from combat.gate3_reducer import canonical_state_document
from combat.gate5_service import CombatService
from tests.r1i_service_support import candidate

FOCUS = "tianxia.talent.fire.white_hot_focus"
WARD = "tianxia.talent.fire.blazing_armor"


def cold(combat, mid, tmp_path):
    before = canonical_state_document(combat._load_session(mid).engine.state)
    fresh = CombatService(combat.source_root, tmp_path)._load_session(mid)
    assert canonical_state_document(fresh.engine.state) == before
    assert fresh.verify()["status"] == "PASS"
    assert fresh.mechanical.replay()["status"] == "PASS"
    if os.environ.get("A2_FIRE_CAPTURE"):
        dest = Path(os.environ["A2_FIRE_CAPTURE"]) / tmp_path.name
        shutil.copytree(tmp_path, dest, dirs_exist_ok=True)
    return fresh.engine


def damage(engine, target):
    return [e.payload for e in engine.events if e.event_type == "DAMAGE_COMMITTED" and target in e.target_ids]


def ward(table, mid, commit, target):
    # Each combatant's real Blazing Armor grants the defense; no direct engine mutation.
    commit(candidate(table, mid, "Blazing Armor", target))
    commit(table.state(mid)["menu"]["end_turn"])
