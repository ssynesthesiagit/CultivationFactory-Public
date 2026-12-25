from __future__ import annotations

from pathlib import Path

from combat.gate2_runtime_models import ActionIntent
from combat.gate3_storage import Gate3Persistence
from combat.history_feed import format_history_feed
from tests.factory_character_support import ACTOR, factory_match
from tests.generic_reactions_support import FOE
from tests.persistence_support import replays

ROOT = Path(__file__).resolve().parents[1]


def test_history_feed_words_recorded_rolls() -> None:
    # Hand-built attack, damage roll and damage commit: the feed reads the engine's recorded fields directly.
    def recorded(sequence, event_type, payload):
        return {
            "sequence": sequence,
            "event_type": event_type,
            "source_definition_id": "test:hand_built_attack",
            "trigger_or_intent_id": "test:hand_built_attack",
            "transaction_id": "test:hand_built_attack",
            "actor_id": ACTOR,
            "target_ids": [FOE],
            "payload": payload,
        }
    attack, damage_roll, damage = format_history_feed(
        [
            recorded(1000, "ATTACK_ROLLED", {"expression": "1d20+5", "dice": [14], "modifier": 5, "total": 19,
                                             "target_ac": 15, "provisional_hit": True, "attack_sequence_index": 1}),
            recorded(1001, "DAMAGE_ROLLED", {"expression": "2d6+3", "dice": [4, 5], "modifier": 3, "total": 12}),
            recorded(1002, "DAMAGE_COMMITTED", {"hp_damage": 12, "remaining_hp": 8, "damage_type": "slashing"}),
        ],
        [],
        post_state={"actors": {}},
        actor_names={ACTOR: "Test Fighter", FOE: "Foe"},
        definition_names={},
    )
    assert "(AC 15)" in attack["summary"] and "total 19" in attack["summary"]
    assert attack["summary"].endswith("— Hit.")
    assert "damage against Foe" in damage_roll["summary"] and "total 12" in damage_roll["summary"]
    assert "dealt 12 slashing" in damage["summary"] and "8 HP remained" in damage["summary"]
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
        post_state={"actors": {}},
        actor_names={},
        definition_names={},
    )[0]
    assert fallback["detailed_breakdown_recorded"] is False
    assert fallback["summary"] == "Detailed breakdown was not recorded for this event."
