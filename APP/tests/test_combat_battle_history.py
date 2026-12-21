from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from combat.gate2_runtime_models import ActionIntent
from combat.gate3_storage import Gate3Persistence
from combat.gate5_service import CombatService
from combat.history_feed import format_history_feed
from tests.factory_character_support import ACTOR, factory_match

ROOT = Path(__file__).resolve().parents[1]


from tests.tree_hash_support import _tree_hashes  # noqa: E402  (shared helper, public)


def _first_intent(session, step_index: int, kind: str = "ACTION") -> ActionIntent:
    """ACTOR's first legal candidate of ``kind`` (an ACTION must name a target, so it is an attack), else END_TURN.
    The practice-fighter script is retired: the fight is the factory_match pair."""
    candidates = session.engine.legal_candidates()
    pick = next((c for c in candidates if c.actor_id == ACTOR and c.kind == kind and (kind != "ACTION" or c.target_ids)), None)
    if pick is None:
        pick = next(c for c in candidates if c.kind == "END_TURN")
    return ActionIntent(
        intent_id=f"intent:history-test:{step_index:04d}",
        decision_id=pick.decision_id,
        candidate_id=pick.candidate_id,
        state_version=pick.state_version,
        actor_id=pick.actor_id,
        target_ids=pick.target_ids,
        destination=pick.destination,
        option_ids=[],
        reaction_decisions=[],
    )


def test_visual_manifest_declares_public_safe_fallback_without_uncertain_artwork() -> None:
    root = ROOT / "static/combat_visuals"
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["schema"] == "TianxiaFactoryBattleVisualAssets.v1"
    assert manifest["default_map_asset_id"] is None
    assert manifest["maps"] == []
    assert manifest["tokens"] == []
    assert manifest["artwork_policy"]["status"] == "EXCLUDED_PENDING_POSITIVE_PROVENANCE"
    assert set(manifest["artwork_policy"]["excluded_legacy_paths"]) == {
        "heavenly_arena_r1.png", "an_eui_r1.png", "lee_jia_r1.png", "ling_qi_r1.png", "bai_meizhen_r1.png"
    }
    assert manifest["fallback"]["kind"] == "INITIALS"
    assert "Cui" in manifest["fallback"]["note"]
    assert not list(root.glob("*.png"))
    script = (ROOT / "static/app.js").read_text(encoding="utf-8")
    assert "stable_actor_ids || []).includes(actorId)" in script
    assert "fallback:initials" in script
    assert "display_name.toLowerCase" not in script


def test_read_only_history_uses_ordered_commit_reducer_boundaries(tmp_path: Path) -> None:
    persistence = Gate3Persistence(ROOT, tmp_path / "UserData")
    session = factory_match(persistence, "TIANXIA-GATE2-MANUAL-0001", maximum_rounds=20)
    session.execute_intent(_first_intent(session, 1))
    session.execute_intent(_first_intent(session, 2, "END_TURN"))
    before = _tree_hashes(session.store.match_dir)
    history = persistence.history_boundaries(session.match_id)
    after = _tree_hashes(session.store.match_dir)
    replay = session.replay()

    assert before == after
    assert history["read_only"] is True
    assert history["commit_count"] == 2
    assert len(history["boundaries"]) == 3
    assert [row["boundary_kind"] for row in history["boundaries"]] == ["GENESIS", "COMMIT", "COMMIT"]
    assert [row["record_sequence"] for row in history["boundaries"]] == [0, 2, 4]
    assert history["canonical_final_state_sha256"] == replay["canonical_state_sha256"]
    assert history["canonical_event_log_sha256"] == replay["canonical_event_log_sha256"]
    assert history["canonical_roll_log_sha256"] == replay["canonical_roll_log_sha256"]
    assert history["boundaries"][-1]["state"] == replay["state"]


def test_movement_history_reports_reducer_before_and_after_coordinates(tmp_path: Path) -> None:
    persistence = Gate3Persistence(ROOT, tmp_path / "UserData")
    session = factory_match(persistence, "TIANXIA-GATE2-MANUAL-0001", maximum_rounds=20)
    session.execute_intent(_first_intent(session, 1, "MOVE"))
    history = persistence.history_boundaries(session.match_id)
    movement_index = next(
        index for index, boundary in enumerate(history["boundaries"])
        if any(event["event_type"] == "MOVEMENT_COMMITTED" for event in boundary["events"])
    )
    boundary = history["boundaries"][movement_index]
    movement = next(event for event in boundary["events"] if event["event_type"] == "MOVEMENT_COMMITTED")
    actor_id = movement["actor_id"]
    before = history["boundaries"][movement_index - 1]["state"]["actors"][actor_id]["position"]
    after = boundary["state"]["actors"][actor_id]["position"]
    assert before != after
    assert after == movement["payload"]["destination"]


def test_history_service_formats_recorded_rolls_and_preserves_legacy_metadata_absence(tmp_path: Path) -> None:
    userdata = tmp_path / "UserData"
    persistence = Gate3Persistence(ROOT, userdata)
    session = factory_match(persistence, "TIANXIA-GATE2-MANUAL-0001", maximum_rounds=20)
    # Play until the fight has recorded an attack, a damage roll and a damage commit for the feed to show.
    needed = {"ATTACK_ROLLED", "DAMAGE_ROLLED", "DAMAGE_COMMITTED"}
    for step_index in range(1, 121):
        if session.engine.state.terminal_result is not None or needed <= {e.event_type for e in session.engine.events}:
            break
        session.execute_intent(_first_intent(session, step_index, "END_TURN" if step_index % 2 == 0 else "ACTION"))
    assert needed <= {e.event_type for e in session.engine.events}
    service = CombatService(ROOT, userdata)
    metadata_path = session.store.match_dir / "FactoryIntegration.json"
    assert not metadata_path.exists()
    before = _tree_hashes(session.store.match_dir)
    view = service.history(session.match_id)
    after = _tree_hashes(session.store.match_dir)

    assert before == after
    assert not metadata_path.exists()
    assert view["read_only"] is True
    assert view["metadata"]["read_only_default"] is True
    assert view["boundaries"][-1]["state"]["actors"]
    feed = [item for boundary in view["boundaries"] for item in boundary["feed"]]
    attack = next(item for item in feed if item["event_type"] == "ATTACK_ROLLED")
    damage_roll = next(item for item in feed if item["event_type"] == "DAMAGE_ROLLED")
    damage = next(item for item in feed if item["event_type"] == "DAMAGE_COMMITTED")
    assert "AC " in attack["summary"] and "total " in attack["summary"]
    assert attack["summary"].endswith(("— Hit.", "— Miss."))
    assert "damage against" in damage_roll["summary"] and "total " in damage_roll["summary"]
    assert "HP remained" in damage["summary"]
    # One hand-built save record: the feed reads its recorded roll, dc and success directly.
    save = format_history_feed(
        [{
            "sequence": 1001,
            "event_type": "SAVE_ROLLED",
            "source_definition_id": "test:hand_built_save",
            "trigger_or_intent_id": "test:hand_built_save",
            "transaction_id": "test:hand_built_save",
            "actor_id": ACTOR,
            "target_ids": [ACTOR],
            "payload": {"expression": "1d20+3", "dice": [12], "modifier": 3, "total": 15, "dc": 14, "success": True},
        }],
        [],
        pre_state=None,
        post_state={"actors": {}},
        actor_names={},
        definition_names={},
    )[0]
    assert save["summary"].endswith("— Success.")
    assert "(DC 14)" in save["summary"] and "total 15" in save["summary"]

    fallback = format_history_feed(
        [{
            "sequence": 999,
            "event_type": "OLDER_UNDETAILED_EVENT",
            "source_definition_id": "legacy:unknown",
            "trigger_or_intent_id": "legacy",
            "transaction_id": "legacy",
            "actor_id": None,
            "target_ids": [],
            "payload": {},
        }],
        [],
        pre_state=None,
        post_state={"actors": {}},
        actor_names={},
        definition_names={},
    )[0]
    assert fallback["detailed_breakdown_recorded"] is False
    assert fallback["summary"] == "Detailed breakdown was not recorded for this event."


def test_history_ui_is_scrubbable_read_only_and_responsive() -> None:
    html = (ROOT / "static/index.html").read_text(encoding="utf-8")
    script = (ROOT / "static/app.js").read_text(encoding="utf-8")
    css = (ROOT / "static/styles.css").read_text(encoding="utf-8")
    ids = set(re.findall(r'\bid="([^"]+)"', html))
    assert {
        "combatHistoryPanel", "combatHistorySlider", "combatHistoryPrevious", "combatHistoryNext",
        "combatHistoryJump", "combatReturnLive", "combatHistoricalBanner", "combatHistoryRaw",
        "combatDecisionPanel", "combatControllerPanel", "combatAIBridgePanel",
    }.issubset(ids)
    assert 'type="range"' in html
    assert "combatIsHistorical()" in script
    assert 'document.getElementById(panelId).hidden = historical' in script
    assert 'Historical view is read-only. Return to Live before submitting an action.' in script
    assert '/history`' in script
    assert "ArrowLeft" in script and "ArrowRight" in script
    assert "grid-template-columns: repeat(var(--board-columns), minmax(0, 1fr))" in css
    assert "min-width: 620px" not in css
    assert "overflow-x: clip" in css
