"""Contract fixtures follow the inspected import; these do not run DM V0 itself."""

from copy import deepcopy
import json
import unittest

from game_engine import EngineError
from game_engine.dm_controller import ControllerRevision, read_player_state


class ControllerFixture:
    def __init__(self):
        self.count = 10
        self.digest = "a" * 64
        self.mutate_during_read = False
        self.document = {
            "campaign": {"campaign_id": "campaign:test", "title": "Test", "seed": 7,
                         "clock": {"tick": 9, "step": 1}},
            "characters": [
                {"character_id": "character:a", "name": "Lin", "location_id": "location:gate",
                 "resources": [{"name": "health", "current": 7, "maximum": 10, "private_note": "SECRET_RESOURCE"}],
                 "statuses": [{"status_id": "status:fatigue", "duration": 3}],
                 "knowledge": [{"fact_id": "SECRET_KNOWLEDGE"}],
                 "private_note": "SECRET_CHARACTER"},
                {"character_id": "character:b", "name": "SECRET_OTHER", "resources": []},
            ],
            "world_facts": [
                {"fact_id": "fact:gate", "subject_id": "location:gate", "predicate": "state", "value": "open", "public": True, "provenance": "SECRET_SOURCE"},
                {"fact_id": "fact:hidden", "subject_id": "location:gate", "predicate": "SECRET_HIDDEN", "value": "SECRET_HIDDEN", "public": False},
                {"fact_id": "fact:remote", "subject_id": "location:remote", "predicate": "SECRET_REMOTE", "value": "SECRET_REMOTE", "public": True},
            ],
            "scenes": [{"dialogue": "SECRET_SCENE"}],
            "canon": [{"content": "SECRET_CANON"}],
            "threads": [{"content": "SECRET_PLOT"}],
        }

    def campaign_id(self):
        return "campaign:test"

    def event_count(self):
        return self.count

    def state_digest(self):
        return self.digest

    def view(self):
        result = deepcopy(self.document)
        if self.mutate_during_read:
            self.count += 1
        return result


class ControllerReadTests(unittest.TestCase):
    def read(self, controller, **kwargs):
        return read_player_state(controller, "character:a", controlled_actor_ids=frozenset({"character:a"}), **kwargs)

    def test_allowlisted_view_does_not_disclose_hidden_or_other_character_state(self):
        controller = ControllerFixture()
        result = self.read(controller)
        self.assertNotIn("SECRET_", json.dumps(result))
        self.assertEqual(result["public_facts_here"], [{"fact_id": "fact:gate", "predicate": "state", "value": "open"}])
        self.assertEqual(result["character"]["resources"], [{"name": "health", "current": 7, "maximum": 10}])
        self.assertEqual(result["revision"]["state_digest"], "a" * 64)

    def test_tick_and_opaque_status_are_not_invented_dnd_mechanics(self):
        result = self.read(ControllerFixture())
        self.assertEqual(result["clock"], {"controller_tick": 9, "elapsed_minutes": None})
        self.assertEqual(result["character"]["statuses"], [{"status_id": "status:fatigue", "duration": 3}])
        self.assertIn("sourced_conditions", result["mechanics_mapping_required"])

    def test_revoked_actor_access_and_stale_version_are_rejected(self):
        controller = ControllerFixture()
        with self.assertRaisesRegex(EngineError, "ACCESS_DENIED"):
            read_player_state(controller, "character:b", controlled_actor_ids=frozenset({"character:a"}))
        revision = ControllerRevision.read(controller)
        controller.count += 1
        with self.assertRaisesRegex(EngineError, "STALE_CONTROLLER_REVISION"):
            self.read(controller, expected=revision)

    def test_concurrent_read_is_rejected_and_output_cannot_mutate_controller(self):
        controller = ControllerFixture()
        result = self.read(controller)
        result["character"]["resources"][0]["current"] = 999
        self.assertEqual(controller.document["characters"][0]["resources"][0]["current"], 7)
        controller.mutate_during_read = True
        with self.assertRaisesRegex(EngineError, "CONTROLLER_CHANGED_DURING_READ"):
            self.read(controller)

    def test_bad_campaign_and_malformed_resources_fail_closed(self):
        controller = ControllerFixture()
        controller.document["campaign"]["campaign_id"] = "wrong"
        with self.assertRaisesRegex(EngineError, "CONTROLLER_CAMPAIGN_MISMATCH"):
            self.read(controller)
        controller = ControllerFixture()
        controller.document["characters"][0]["resources"][0]["current"] = 99
        with self.assertRaisesRegex(EngineError, "INVALID_CONTROLLER_RESOURCE"):
            self.read(controller)


if __name__ == "__main__":
    unittest.main()
