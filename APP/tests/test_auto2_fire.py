"""Printed Fire choices through the table, session execution and cold reload."""
from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest

from combat.gate3_reducer import canonical_state_document
from combat.gate5_service import CombatService
from tests.r1i_service_support import OWNER, FOE, SECOND, fixture, candidate
from tests.test_auto77f1_fire_service import _run, _candidate

FOCUS = "tianxia.talent.fire.white_hot_focus"
LANCE = "FIRE_TAL_INCINERATING_LANCE"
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


def resistant_fixture(tmp_path, talents, *, immune=False, dc=50, hidden=False):
    # Immunity is a declarative fixture condition on the defender's real Ward.
    def prepare(bundles):
        if not immune and not hidden:
            return
        from combat.canonical import canonical_sha256
        for b in bundles:
            for a in b["action_catalog"]:
                if a["display_name"].startswith("Blazing Armor"):
                    if immune and b["actor_id"] == FOE:
                        a["parameters"]["typed"]["effects"].append({"type": "immunity", "damage_types": ["fire"],
                            "applies_to": "self", "duration": "one_minute"})
                    if hidden and b["actor_id"] == SECOND:
                        a["parameters"]["typed"]["effects"].append({"type": "condition", "condition": "invisible",
                            "applies_to": "self", "duration": "one_minute"})
            b.pop("bundle_sha256", None)
            b["bundle_sha256"] = canonical_sha256(b)
    combat, table, mid, send, commit = fixture(tmp_path, talents, foe_talents=[WARD], second_talents=[WARD],
                                             owner_dc=dc, bundle_transform=prepare, seed="A2FIRE-CHOICES")
    commit(table.state(mid)["menu"]["end_turn"])
    while table.state(mid)["menu"]["actor_id"] != OWNER:
        who = table.state(mid)["menu"]["actor_id"]
        ward(table, mid, commit, who)
    return combat, table, mid, send, commit


@pytest.mark.parametrize("chosen", [FOE, SECOND])
@pytest.mark.parametrize("dc", [50, -20])
def test_lance_bypasses_only_chosen_creature_on_failed_or_successful_save(tmp_path, chosen, dc):
    combat, table, mid, send, commit = resistant_fixture(tmp_path, [LANCE], dc=dc)
    prompts = []
    def answer(prompt, choice, ids):
        if prompt["context"]["reaction_source_id"] == "choice:activation_resistance.target":
            prompts.append(choice)
            return [chosen]
        return ids[:1]
    _run(table, mid, _candidate(combat, table, mid, "Incinerating Lance", SECOND), answer)
    engine = cold(combat, mid, tmp_path)
    assert len(prompts) == 1
    # "One creature of your choice in the line": a line its user emits never includes that user
    # (combat/area_recipients.origin_shape_excludes_user, f1d17a562).
    assert {o["id"] for o in prompts[0]["options"]} == {FOE, SECOND}
    packets = {who: damage(engine, who)[-1] for who in (FOE, SECOND)}
    other = SECOND if chosen == FOE else FOE
    assert packets[chosen]["reduced_to"] > packets[other]["reduced_to"]
    assert packets[other]["reduced_to"] == packets[chosen]["reduced_to"] // 2
    # A later ordinary Ignite receives no bypass from the expired activation.
    commit(table.state(mid)["menu"]["end_turn"])
    while table.state(mid)["menu"]["actor_id"] != OWNER:
        who = table.state(mid)["menu"]["actor_id"]
        ward(table, mid, commit, who)
    commit(candidate(table, mid, "Ignite", chosen))
    engine = cold(combat, mid, tmp_path)
    assert damage(engine, chosen)[-1]["reduced_to"] == damage(engine, chosen)[-1]["rolled_or_pending_damage"] // 2


@pytest.mark.parametrize("immune", [False, True])
def test_focus_resistance_choice_applies_to_one_target_and_keeps_immunity(tmp_path, immune):
    combat, table, mid, send, commit = resistant_fixture(tmp_path, [FOCUS, "FIRE_TAL_FIREBALL_ART"], immune=immune)
    commit(candidate(table, mid, "ignore one target's Resistance"))
    assert not damage(combat._load_session(mid).engine, OWNER)
    cold(combat, mid, tmp_path)
    _run(table, mid, _candidate(combat, table, mid, "Fireball", FOE),
         lambda prompt, choice, ids: [FOE] if FOE in ids else ids[:1])
    engine = cold(combat, mid, tmp_path)
    first, second = damage(engine, FOE)[-1], damage(engine, SECOND)[-1]
    if immune:
        assert first["reduced_to"] == 0
    else:
        assert second["reduced_to"] == first["reduced_to"] // 2
    assert damage(engine, OWNER)[-1]["reduced_to"] == 4
    assert not any("white_hot_focus" in c.condition_id for c in engine.state.actors[OWNER].conditions.values())
