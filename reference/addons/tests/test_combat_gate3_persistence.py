from __future__ import annotations

import copy
import gc
import hashlib
import json
import os
import shutil
from pathlib import Path

import pytest

from combat.canonical import canonical_sha256
from combat.gate2_runtime_models import ActionIntent, Position
from combat.gate2_scripted import _matches, load_script
from combat.gate3_reducer import (
    GATE2_EVENT_TYPES,
    Gate3EventReducer,
    reducer_coverage_document,
)
from combat.gate3_scripted import execute_persistent_script
from combat.gate3_storage import (
    Gate3InjectedCrash,
    Gate3MatchStore,
    Gate3Persistence,
    TYPED_BUNDLES_FILE,
    _match_lock_deterministic_hash,
)
from combat.saved_fight_format import UnsupportedSavedFight

ROOT = Path(__file__).resolve().parents[1]
SCRIPT_PATH = ROOT / "combat_gate2/scripted/Gate2_Scripted_Fight_Input.json"
SEED = "TIANXIA-GATE2-MANUAL-0001"


@pytest.fixture(autouse=True)
def _collect_gate3_test_garbage():
    """Keep the deliberately large crash fixtures independent in one pytest process."""
    gc.collect()
    yield
    gc.collect()


class CrashAt:
    def __init__(self, stage: str):
        self.stage = stage
        self.hit = False

    def __call__(self, stage: str, context: dict) -> None:
        if stage == self.stage and not self.hit:
            self.hit = True
            raise Gate3InjectedCrash(stage)


def exact_intent(session, step_index: int) -> ActionIntent:
    script = load_script(SCRIPT_PATH)
    step = script.steps[step_index - 1]
    matches = [candidate for candidate in session.engine.legal_candidates() if _matches(candidate, step)]
    assert len(matches) == 1
    candidate = matches[0]
    return ActionIntent(
        intent_id=f"intent:script:{step_index:04d}",
        decision_id=candidate.decision_id,
        candidate_id=candidate.candidate_id,
        state_version=candidate.state_version,
        actor_id=candidate.actor_id,
        target_ids=candidate.target_ids,
        destination=candidate.destination,
        option_ids=step.option_ids,
        reaction_decisions=step.reaction_decisions,
    )


def run_prefix(persistence: Gate3Persistence, count: int):
    session = persistence.create_match(match_seed=SEED, maximum_rounds=20)
    for index in range(1, count + 1):
        session.execute_intent(exact_intent(session, index))
    return session


def state_identity(session) -> tuple[str, str, str, object]:
    replay = session.replay()
    return (
        replay["canonical_state_sha256"],
        replay["canonical_event_log_sha256"],
        replay["canonical_roll_log_sha256"],
        replay["terminal_result"],
    )


def strip_gate3_fields(event: dict) -> dict:
    row = copy.deepcopy(event)
    payload = row.get("payload") or {}
    row["payload"] = {
        key: value for key, value in payload.items() if not key.startswith("gate3_")
    }
    return row


def diagnostic_code(exc: BaseException) -> str | None:
    diagnostic = getattr(exc, "diagnostic", None)
    return getattr(diagnostic, "code", None)




def test_persistent_retained_fight_replays_exact_gate2_mechanics(tmp_path: Path) -> None:
    session, decisions = execute_persistent_script(ROOT, tmp_path / "UserData", SCRIPT_PATH)
    assert len(decisions) == 31
    verify = session.verify()
    assert verify["status"] == "PASS"
    assert verify["journal_record_count"] == 63
    assert verify["commit_count"] == 31
    # Lock round 3 item 7 retains End Turn's accepted intent during turn-start
    # damage. Steps 4 and 8 now record the previously skipped reaction declines.
    # Lead F49 H2 (2026-11-19): Water Lash aftermath and the ordinary turn close precede MATCH_ENDED.
    assert verify["event_count"] == 202
    assert verify["roll_count"] == 38

    retained_events = json.loads((ROOT / "combat_gate2/final/Gate2_Final_Event_Log.json").read_text())["events"]
    retained_rolls = json.loads((ROOT / "combat_gate2/final/Gate2_Final_Roll_Log.json").read_text())["rolls"]
    replay = session.replay()
    actual_events = [strip_gate3_fields(event) for event in replay["events"]]
    assert [(actual_events[i]["event_type"], actual_events[i]["actor_id"],
             actual_events[i]["trigger_or_intent_id"], actual_events[i]["payload"])
            for i in (38, 63)] == [
        ("REACTION_DECLINED", "an_eui_early_book1_cl5", "intent:script:0004", {"pending_damage": 10}),
        ("REACTION_DECLINED", "lee_jia_early_book1_cl5", "intent:script:0008", {"pending_damage": 4}),
    ]
    # Lock round 1 also intentionally changed equal-cost paths; endpoints still
    # match and rolls below remain exactly historical. Round6 adds observation
    # bookkeeping and the owner-authorized Qi Armor +5. The exact byte pins
    # (SHA-256 of the projected state and events) live in
    # tests/test_gate3_golden_hashes.py; they are environment-independent (they
    # leave out values derived from printed prose), and here we keep the
    # structural checks.
    mechanical_state = copy.deepcopy(replay["state"])
    assert mechanical_state.pop("observations")
    assert {actor["ai_tier"] for actor in mechanical_state["actors"].values()} == {"TRICKY"}
    armor = [e["payload"] for e in actual_events if e["event_type"] == "REACTION_RESOLVED"
             and e["source_definition_id"] == "reaction:ling_qi.qi_armor"]
    assert armor == [{"ac_bonus": 5, "hit_after_recheck": True, "new_ac": 18}] * 2
    historical_events = copy.deepcopy(actual_events)
    for event in historical_events:
        event["payload"].pop("observations_after", None)
        event["payload"].pop("observed_by", None)
        if event["event_type"] == "REACTION_RESOLVED" and event["source_definition_id"] == "reaction:ling_qi.qi_armor":
            event["payload"].update(ac_bonus=3, new_ac=16)
    # Check main's policy stamps and receipt additions alongside the replay pins.
    genesis = historical_events[0]["payload"]
    assert {key: genesis[key] for key in ("ai_knowledge_policy", "ai_search_policy",
            "area_knowledge_policy", "cover_anchor_expiry_policy", "subject_repositioning_policy")} == {
        "ai_knowledge_policy": 1, "ai_search_policy": 1, "area_knowledge_policy": 1,
        "cover_anchor_expiry_policy": 1, "subject_repositioning_policy": 1,
    }
    permissions = genesis["area_origin_permissions"]
    assert isinstance(permissions, dict)
    assert all(type(value) is int and value == 0 for value in permissions.values())
    damage = [event["payload"] for event in historical_events if event["event_type"] == "DAMAGE_COMMITTED"]
    assert damage and all(isinstance(payload["hp_before"], int) for payload in damage)
    for payload in damage:
        payload.pop("hp_before")
    # A damage receipt states pre-blow standing, bloodied and conditions, plus confirmed hit roll id and packet label.
    for payload in damage:
        for key in ("standing_before", "bloodied_before"):
            assert type(payload[key]) is int and payload[key] in (0, 1)
        conditions = payload["condition_ids_before"]
        assert isinstance(conditions, list) and all(isinstance(value, str) for value in conditions)
        assert conditions == sorted(conditions)
        for key in ("hit_roll_id", "damage_label"):
            assert payload[key] is None or isinstance(payload[key], str)
        for key in ("standing_before", "bloodied_before", "condition_ids_before", "hit_roll_id", "damage_label"):
            payload.pop(key)
    # 37e7e496: a chosen move states that the mover consented; the two drag events
    # (no receipt) keep no such field.
    moves = [event["payload"] for event in historical_events if event["event_type"] == "MOVEMENT_COMMITTED"]
    assert [payload.get("forced") for payload in moves] == [None, False, False, False, None, False]
    for payload in moves:
        payload.pop("forced", None)
        path = payload.get("path")
        if path and not payload.get("teleport"):
            points = [Position.model_validate(point) for point in path]
            expected_distance = sum(session.engine.grid.distance_ft(a, b) for a, b in zip(points, points[1:]))
            assert payload.pop("distance_ft") == expected_distance
        else:
            assert "distance_ft" not in payload
    # SOL146 binds new fights' zero-percent targeting policy in genesis.
    assert len(historical_events) == verify["event_count"]
    assert historical_events[0]["event_type"] == "MATCH_CREATED"
    assert historical_events[0]["payload"].pop("targeting_policy") == {
        "concealment_miss_percent": 0, "total_concealment_miss_percent": 0,
    }
    actual_moves = [e for e in actual_events if e["event_type"] == "MOVEMENT_COMMITTED" and "path" in e["payload"]]
    retained_moves = [e for e in retained_events if e["event_type"] == "MOVEMENT_COMMITTED" and "path" in e["payload"]]
    for actual, retained in zip(actual_moves, retained_moves, strict=True):
        assert actual["payload"]["path"][0] == retained["payload"]["path"][0]
        assert actual["payload"]["path"][-1] == retained["payload"]["path"][-1]
    assert replay["rolls"] == retained_rolls
    # The decisive turn closes through the ordinary turn close (lead 2026-11-17); MATCH_ENDED is the last event.
    assert [(event["event_type"], event["actor_id"]) for event in replay["events"][-2:]] == [
        ("TURN_ENDED", "bai_meizhen_early_outer_sect_cl5"), ("MATCH_ENDED", None),
    ]

    loaded = Gate3Persistence(ROOT, tmp_path / "UserData").load_match(session.match_id)
    assert loaded.engine.state == session.engine.state
    assert loaded.verify()["canonical_state_sha256"] == replay["canonical_state_sha256"]




















def _typed_bundle_match(persistence: Gate3Persistence):
    """A real saved fight whose compiled Factory characters live in ``Typed_Character_Bundles.json``."""
    from combat.factory_compiler import compile_character
    from tests.h1_support import sheet

    actor_ids = ("actor:gate3-bundle-owner", "actor:gate3-bundle-foe")
    documents = [
        sheet(["SMOKE_BASE_SMOKE_VEIL", "SMOKE_BASE_SMOKE_RESPONSES", "SMOKE_BASE_SMOKE_TRACE",
               "TAL_SMOKE_BLACKEN_THE_FLAME"], cl=11, dc=50, primary="Stamina"),
        sheet([], cl=11, dc=50, primary="Stamina"),
    ]
    bundles = [compile_character(document, actor_id=actor_id)
               for actor_id, document in zip(actor_ids, documents)]
    return persistence.create_match(
        match_seed="GATE3-TYPED-BUNDLES",
        roster_setup={
            "primary_actor_ids": list(actor_ids),
            "team_by_actor": {actor_ids[0]: "team:a", actor_ids[1]: "team:b"},
            "starting_positions": {actor_ids[0]: {"x": 1, "y": 1}, actor_ids[1]: {"x": 5, "y": 5}},
            "rules": {"zero_hp": "dying_2024", "finalized_turns": "skip_finalized_v1"},
            "participant_control_modes": {actor_ids[0]: "MANUAL", actor_ids[1]: "LOCAL_AUTO"},
        },
        typed_bundles=tuple(bundles),
    )


def _rewrite_saved_bundles(session, edit, *, reseal: bool = False) -> None:
    """Edit this save's compiled-character file, as an older file or as a changed one.

    ``reseal`` re-signs the save the way a genuinely older save already is: its recorded immutable
    identity is the hash of its own bytes, so the file and the lock agree. Without ``reseal`` the bytes
    no longer match the identity the fight was saved with, which is a changed saved input and must be
    refused (``MATCH_CONTENT_VERSION_MISMATCH``).
    """
    path = session.store.match_dir / TYPED_BUNDLES_FILE
    bundles = json.loads(path.read_text(encoding="utf-8"))
    edit(bundles)
    path.write_text(json.dumps(bundles, sort_keys=True, separators=(",", ":")) + "\n", encoding="utf-8")
    if not reseal:
        return
    lock_path = session.store.match_lock_path
    lock = json.loads(lock_path.read_text(encoding="utf-8"))
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    for row in lock["content_identities"]:
        if row["relative_path"] == TYPED_BUNDLES_FILE:
            row["sha256"] = digest
    lock["deterministic_payload_sha256"] = _match_lock_deterministic_hash(lock)
    lock_path.write_text(json.dumps(lock, sort_keys=True, separators=(",", ":")) + "\n", encoding="utf-8")


def test_a_pre_number_bundle_save_still_loads_with_its_own_compiled_numbers(tmp_path: Path) -> None:
    """A fight saved before a ``compile_block`` hook stored its numbers still loads and keeps them.

    The rewound row is exactly the shape an older save has: the compile hook's own ``dice`` and
    ``key_mod`` are absent, and nothing else in the bundle changed. ``reseal`` makes the save what an
    older save already is -- the file it stores and the immutable identity it recorded agree -- so the
    loader accepts it (the owner rule that old saves load and behave). The changed-input cases below are
    not resealed and must still be refused, because saved-bundle integrity never accepts a hash mismatch.
    """
    persistence = Gate3Persistence(ROOT, tmp_path / "UserData")
    session = _typed_bundle_match(persistence)

    def rewind(bundles) -> None:
        rewound = 0
        for bundle in bundles:
            for row in bundle.get("typed_passives") or []:
                if row.get("block") == "smoke_fire_soot" and (row.get("dice") or row.get("key_mod")):
                    row.pop("dice", None)
                    row.pop("key_mod", None)
                    rewound += 1
        assert rewound == 1, f"exactly the owner's Blacken the Flame row is rewound: {rewound}"

    _rewrite_saved_bundles(session, rewind, reseal=True)
    reloaded = Gate3Persistence(ROOT, tmp_path / "UserData").load_match(session.match_id)
    row = next(row for row in reloaded.engine.typed_passive_rows["actor:gate3-bundle-owner"]
               if row.get("block") == "smoke_fire_soot")
    assert row.get("dice") is None and row.get("key_mod") is None, \
        f"the older fight keeps the row without the hook's stored numbers: {row}"
    assert reloaded.verify()["status"] == "PASS", reloaded.verify()


































