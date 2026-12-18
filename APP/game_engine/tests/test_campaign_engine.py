"""Scratch-only regression suite. No Factory services, keys, models or archives."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from copy import deepcopy
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
from threading import Barrier
import unittest

from game_engine import (
    Actor, CampaignEngine, Command, Condition, EngineError, HitDice, Item,
    Membership, PathPool, Scene, World,
)
from game_engine.models import Reduction
from game_engine.rules import transition


def sample_world() -> World:
    abilities = {"str": 10, "dex": 12, "con": 14, "int": 10, "wis": 14, "cha": 10}
    a = Actor("a", "Lin", "courtyard", 20, 44, abilities,
              {"primary": HitDice(12, 4, 3), "secondary": HitDice(6, 1, 1)},
              paths={"body": PathPool("body", 4, 20, 3), "qi": PathPool("qi", 2, 10, 1),
                     "spirit": PathPool("spirit", 3, 9, 0)},
              cultivation_paths=["body", "qi", "spirit"], light_cultivation=True)
    b = Actor("b", "Mei", "courtyard", 13, 24, dict(abilities), {"primary": HitDice(8, 3, 2)})
    return World("test-world", {"a": a, "b": b},
                 {"courtyard": Scene("courtyard", "Quiet courtyard", ["A brass lantern stands by the gate."],
                                     gm_notes="SECRET_GM_PLOT", cultivation_allowed=True),
                  "vault": Scene("vault", "SECRET_VAULT", gm_notes="SECRET_VAULT_NOTE")},
                 {"host": Membership("gm"), "alice": Membership("player", ["a"]),
                  "bob": Membership("player", ["b"])},
                 items={"potion": Item("potion", "Healing potion", "srd-5.2.potion-of-healing",
                                       kind="healing_potion", owner_id="a"),
                        "lantern": Item("lantern", "brass lantern", "fixture.lantern", scene_id="courtyard"),
                        "secret": Item("secret", "SECRET_RELIC", "SECRET_RELIC_SOURCE", scene_id="courtyard", visible_to=[]),
                        "b-private": Item("b-private", "SECRET_B_INVENTORY", "fixture.private", owner_id="b")})


class CampaignTests(unittest.TestCase):
    def setUp(self):
        self.scratch = tempfile.TemporaryDirectory(prefix="factory-campaign-tests-")
        self.addCleanup(self.scratch.cleanup)
        self.path = Path(self.scratch.name) / "campaign.sqlite3"
        self.world = sample_world()
        self.rolls = []
        self.calls = []
        self.counter = 0
        self.engine = CampaignEngine(self.path, roll_die=self.roll)

    def roll(self, sides):
        self.calls.append(sides)
        return self.rolls.pop(0) if self.rolls else 1

    def bootstrap(self):
        self.engine.create_world(self.world)

    def snapshot(self):
        return self.engine.gm_snapshot("test-world", "host")

    def actor(self, key="a"):
        return World.from_dict(self.snapshot()).actors[key]

    def send(self, kind, payload=None, actor="a", subject="alice", **overrides):
        self.counter += 1
        revision = self.snapshot()["revision"]
        command = Command(overrides.get("command_id", f"command-{self.counter}"),
                          overrides.get("revision", revision), kind, actor, payload or {})
        return self.engine.execute("test-world", subject, command)

    def advance(self, minutes, modes=None):
        if modes is None:
            modes = {}
            for key, actor in World.from_dict(self.snapshot()).actors.items():
                if actor.activity and actor.activity.status == "active":
                    kind = actor.activity.kind
                    modes[key] = "sleep" if kind == "long_rest" else "cultivation" if "cultivation" in kind else "light"
        return self.send("advance_time", {"minutes": minutes, "modes": modes}, actor=None, subject="host")

    def start(self, kind="short_rest", actor="a", subject="alice"):
        payload = {"kind": kind}
        if "cultivation" in kind:
            payload["path_ids"] = ["body", "qi", "spirit"]
        return self.send("start_activity", payload, actor, subject)

    def assert_code(self, code, fn):
        with self.assertRaises(EngineError) as raised:
            fn()
        self.assertEqual(raised.exception.code, code)

    def test_roundtrip_and_transition_do_not_mutate_callers(self):
        before = self.world.to_dict()
        result, _ = transition(self.world, "a", "start_activity", {"kind": "short_rest"}, "test-id", self.roll)
        self.assertEqual(self.world.to_dict(), before)
        self.assertEqual(World.from_dict(result.to_dict()).to_dict(), result.to_dict())

    def test_start_is_only_a_schedule_and_other_actor_can_act(self):
        self.bootstrap()
        self.start("short_rest_cultivation")
        self.assertEqual((self.actor().hp, self.snapshot()["minute"]), (20, 0))
        self.send("take_item", {"item_id": "lantern"}, "b", "bob")
        self.assertEqual(self.snapshot()["items"]["lantern"]["owner_id"], "b")
        self.assertEqual(self.actor().activity.elapsed, 0)

    def test_ordinary_short_rest_requires_a_full_hour(self):
        self.bootstrap()
        self.start()
        self.advance(59)
        self.assert_code("NO_RECOVERY_WINDOW", lambda: self.send("spend_hit_die", {"pool_id": "primary"}))
        self.advance(1)
        a = self.actor()
        self.assertEqual(a.activity.status, "completed")
        self.assertEqual(a.hp, 20)
        self.assertEqual((a.paths["body"].current, a.paths["qi"].current, a.paths["spirit"].current), (13, 3, 3))

    def test_combined_has_one_short_milestone_and_one_cultivation_milestone(self):
        self.bootstrap()
        self.start("short_rest_cultivation")
        self.advance(60)
        self.assertEqual(self.actor().activity.status, "active")
        self.assertEqual(self.actor().paths["body"].current, 13)
        self.rolls = [3]
        self.send("spend_hit_die", {"pool_id": "primary"})
        self.advance(60)
        a = self.actor()
        self.assertEqual(a.hp, 25)
        self.assertEqual(a.hit_dice["primary"].remaining, 2)
        self.assertTrue(all(p.current == p.maximum and p.cultivation_used for p in a.paths.values()))
        self.assertEqual([p.short_recoveries for p in a.paths.values()], [1, 1, 1])
        kinds = [e["kind"] for e in self.engine.gm_events("test-world", "host")]
        self.assertEqual(kinds.count("short_rest_qualified"), 1)
        self.assertEqual(kinds.count("cultivation_completed"), 1)

    def test_cultivation_alone_does_not_grant_hp_hit_dice_or_short_rest(self):
        self.bootstrap()
        self.start("cultivation")
        self.advance(120)
        a = self.actor()
        self.assertEqual((a.hp, a.hit_dice["primary"].remaining), (20, 3))
        self.assertIsNone(a.recovery_activity_id)
        self.assertTrue(all(p.short_recoveries == 0 for p in a.paths.values()))

    def test_practice_can_repeat_without_repeating_full_recovery(self):
        for pool in self.world.actors["a"].paths.values():
            pool.cultivation_used = True
        self.bootstrap()
        self.start("cultivation")
        self.advance(120)
        self.assertEqual(self.actor().paths["body"].current, 3)
        self.start("short_rest_cultivation")
        self.advance(120)
        self.assertEqual(self.actor().paths["body"].current, 13)

    def test_short_rest_counters_are_per_path_between_long_rests(self):
        self.bootstrap()
        for _ in range(3):
            self.start()
            self.advance(60)
        a = self.actor()
        self.assertEqual([a.paths[p].current for p in ("body", "qi", "spirit")], [20, 3, 3])
        self.assertEqual([a.paths[p].short_recoveries for p in ("body", "qi", "spirit")], [2, 1, 1])

    def test_hit_dice_are_optional_typed_and_spent_one_at_a_time(self):
        self.bootstrap()
        self.start()
        self.advance(60)
        self.rolls = [3, 1]
        first = self.send("spend_hit_die", {"pool_id": "primary"})
        self.assertEqual(self.actor().hp, 25)
        self.assertEqual(first["events"][0]["roll"], 3)
        self.send("spend_hit_die", {"pool_id": "secondary"})
        self.assertEqual(self.actor().hp, 28)
        self.assertEqual(self.calls, [12, 6])
        self.assert_code("HIT_DICE_UNAVAILABLE", lambda: self.send("spend_hit_die", {"pool_id": "secondary"}))
        self.assertEqual(self.actor().hit_dice["primary"].remaining, 2)

    def test_hit_dice_minimum_one_and_effective_hp_cap(self):
        self.world.actors["a"].abilities["con"] = 3
        self.world.actors["a"].hp = 38
        self.world.actors["a"].reductions["curse"] = Reduction("curse", "fixture.curse", "hp_max", 5, False)
        self.bootstrap()
        self.start()
        self.advance(60)
        self.send("spend_hit_die", {"pool_id": "primary"})
        self.assertEqual(self.actor().hp, 39)
        self.rolls = [12]
        self.send("spend_hit_die", {"pool_id": "primary"})
        self.assertEqual(self.actor().hp, 39)

    def test_hd_are_not_reset_by_additional_short_rests_or_midnight(self):
        self.world.minute = 1430
        self.world.actors["a"].hit_dice["primary"].remaining = 1
        self.bootstrap()
        self.start()
        self.advance(60)
        self.send("spend_hit_die", {"pool_id": "primary"})
        self.start()
        self.advance(60)
        self.assert_code("HIT_DICE_UNAVAILABLE", lambda: self.send("spend_hit_die", {"pool_id": "primary"}))

    def test_long_rest_restores_all_hd_and_current_path_rules(self):
        for pool in self.world.actors["a"].paths.values():
            pool.cultivation_used = True
            pool.short_recoveries = 1
        self.world.actors["a"].hit_dice["primary"].remaining = 0
        self.bootstrap()
        self.start("long_rest")
        self.advance(360, {"a": "sleep"})
        self.advance(120, {"a": "light"})
        a = self.actor()
        self.assertEqual((a.hp, a.hit_dice["primary"].remaining, a.last_long_rest_at), (44, 4, 480))
        self.assertEqual([a.paths[p].current for p in ("body", "qi", "spirit")], [20, 6, 4])
        self.assertTrue(all(p.short_recoveries == 0 and not p.cultivation_used for p in a.paths.values()))

    def test_long_rest_requires_sleep_and_preserves_source_exceptions(self):
        a = self.world.actors["a"]
        a.conditions = {"tired": Condition("tired", "exhaustion", "fixture.tired", levels=2, long_rest_recovery=True),
                        "food": Condition("food", "exhaustion", "fixture.malnutrition", long_rest_recovery=False),
                        "toxin": Condition("toxin", "poisoned", "fixture.toxin")}
        a.reductions = {"hp": Reduction("hp", "fixture.drain", "hp_max", 4),
                        "con": Reduction("con", "fixture.drain", "con", 2),
                        "curse": Reduction("curse", "fixture.curse", "hp_max", 5, False)}
        self.bootstrap()
        self.start("long_rest")
        self.advance(480)
        a = self.actor()
        self.assertEqual(a.hp, 39)
        self.assertEqual(a.score("con"), 14)
        self.assertEqual(set(a.reductions), {"curse"})
        self.assertEqual(a.exhaustion, 2)
        self.assertEqual(a.conditions["food"].levels, 1)
        self.assertIn("toxin", a.conditions)

    def test_long_rest_cannot_be_completed_by_eight_hours_light_activity(self):
        self.bootstrap()
        self.start("long_rest")
        self.advance(480, {"a": "light"})
        self.assertEqual(self.actor().activity.status, "interrupted")
        self.assertEqual(self.actor().hp, 20)
        self.assertIsNone(self.actor().last_long_rest_at)

    def test_long_rest_cooldown_is_from_actual_completion_not_end_of_large_tick(self):
        self.bootstrap()
        self.start("long_rest")
        self.advance(1000)
        self.assertEqual(self.actor().last_long_rest_at, 480)
        self.assert_code("LONG_REST_COOLDOWN", lambda: self.start("long_rest"))
        self.advance(440)
        self.start("long_rest")

    def test_interrupting_short_rest_grants_no_benefits(self):
        self.bootstrap()
        self.start()
        self.advance(59)
        self.send("damage", {"amount": 2, "source_id": "fixture.damage"}, subject="host")
        self.assertIsNone(self.actor().recovery_activity_id)
        self.assertEqual(self.actor().paths["body"].current, 3)
        self.advance(60)
        self.assertEqual(self.actor().hp, 18)

    def test_combined_interruption_keeps_earned_short_benefit_but_not_cultivation(self):
        self.bootstrap()
        self.start("short_rest_cultivation")
        self.advance(90)
        self.send("interrupt_activity", {"reason": "cultivation_disrupted"}, subject="host")
        self.assertEqual(self.actor().paths["body"].current, 13)
        self.assertFalse(self.actor().paths["body"].cultivation_used)
        self.assertIsNone(self.actor().recovery_activity_id)
        self.start("cultivation")
        self.advance(119)
        self.assertFalse(self.actor().paths["body"].cultivation_used)
        self.advance(1)
        self.assertTrue(self.actor().paths["body"].cultivation_used)

    def test_long_rest_interruption_has_partial_short_rest_and_resumption_cost(self):
        self.bootstrap()
        self.start("long_rest")
        self.advance(60)
        self.send("interrupt_activity", {"reason": "initiative", "resume_long_rest": True}, subject="host")
        a = self.actor()
        self.assertEqual((a.paths["body"].current, a.activity.required_minutes), (13, 540))
        self.advance(420)
        self.assertIsNone(self.actor().last_long_rest_at)
        self.advance(60)
        self.assertEqual(self.actor().last_long_rest_at, 540)

    def test_missing_observations_and_player_time_skip_are_rejected(self):
        self.bootstrap()
        self.start()
        before = self.snapshot()
        self.assert_code("REST_OBSERVATION_REQUIRED", lambda: self.advance(60, {}))
        self.assert_code("ACCESS_DENIED", lambda: self.send("advance_time", {"minutes": 60, "modes": {"a": "light"}}, actor=None))
        self.assertEqual(self.snapshot(), before)
        self.advance(60, {"a": "unobserved"})
        self.assertIsNone(self.actor().recovery_activity_id)

    def test_players_have_independent_activity_progress_on_one_clock(self):
        self.bootstrap()
        self.start("short_rest_cultivation")
        self.advance(30)
        self.start("short_rest", "b", "bob")
        self.advance(60)
        self.assertEqual((self.actor().activity.elapsed, self.actor("b").activity.elapsed), (90, 60))
        self.assertEqual((self.actor().activity.status, self.actor("b").activity.status), ("active", "completed"))

    def test_ineligible_hp_practice_and_simultaneous_activities_fail(self):
        self.world.actors["b"].hp = 0
        self.world.actors["a"].light_cultivation = False
        self.bootstrap()
        self.assert_code("ACTOR_CANNOT_ACT", lambda: self.start("short_rest", "b", "bob"))
        self.assert_code("PRACTICE_NOT_LIGHT", lambda: self.start("short_rest_cultivation"))
        self.assert_code("PRACTICE_NOT_ADMITTED", lambda: self.send("start_activity", {"kind": "cultivation", "path_ids": ["unknown"]}))
        self.start()
        self.assert_code("ACTIVITY_IN_PROGRESS", lambda: self.start())

    def test_cancel_does_not_restore_resources_and_external_action_closes_hd_window(self):
        self.bootstrap()
        self.start()
        self.advance(30)
        self.send("cancel_activity")
        self.assertEqual(self.actor().paths["body"].current, 3)
        self.start()
        self.advance(60)
        self.send("take_item", {"item_id": "lantern"})
        self.assert_code("NO_RECOVERY_WINDOW", lambda: self.send("spend_hit_die", {"pool_id": "primary"}))

    def test_poison_exhaustion_affect_context_but_not_hit_die_math(self):
        a = self.world.actors["a"]
        a.conditions = {"poison": Condition("poison", "poisoned", "SECRET_POISON_SOURCE"),
                        "tired": Condition("tired", "exhaustion", "fixture.tired", 2, long_rest_recovery=True)}
        self.bootstrap()
        ctx = self.engine.context("test-world", "alice", "a")
        effects = ctx["actor"]["mechanics"]
        self.assertEqual((effects["d20_modifier"], effects["speed"]), (-4, 20))
        self.assertEqual(effects["disadvantage_on"], ["attack", "ability_check"])
        search = next(c for c in ctx["suggestions"] if c["kind"] == "controller_intent")
        self.assertEqual(search["ability_check"], {"modifier_from_conditions": -4, "disadvantage": True})
        self.assertNotIn("SECRET_POISON_SOURCE", json.dumps(ctx))
        self.start()
        self.advance(60)
        self.rolls = [3]
        self.send("spend_hit_die", {"pool_id": "primary"})
        self.assertEqual(self.actor().hp, 25)

    def test_condition_sources_expire_independently(self):
        self.bootstrap()
        self.send("apply_condition", {"instance_id": "one", "kind": "poisoned", "source_id": "fixture.one", "expires_at": 10}, subject="host")
        self.send("apply_condition", {"instance_id": "two", "kind": "poisoned", "source_id": "fixture.two"}, subject="host")
        self.advance(10)
        self.assertEqual(set(self.actor().conditions), {"two"})
        self.send("remove_condition", {"instance_id": "two", "source_id": "fixture.antidote"}, subject="host")
        self.assertEqual(self.engine.context("test-world", "alice", "a")["actor"]["mechanics"]["disadvantage_on"], [])

    def test_six_exhaustion_is_death_and_removal_does_not_resurrect(self):
        self.bootstrap()
        self.send("apply_condition", {"instance_id": "fatal", "kind": "exhaustion", "source_id": "fixture.fatigue", "levels": 6}, subject="host")
        self.send("remove_condition", {"instance_id": "fatal", "source_id": "fixture.cure"}, subject="host")
        self.assertTrue(self.actor().dead)
        self.assertEqual(self.actor().hp, 0)
        self.assert_code("ACTOR_CANNOT_ACT", lambda: self.start("long_rest"))

    def test_potion_is_consumed_and_does_not_cure_conditions_or_refill_hd(self):
        self.world.actors["a"].conditions["poison"] = Condition("poison", "poisoned", "fixture.poison")
        self.bootstrap()
        self.rolls = [3, 2]
        self.send("drink_potion", {"item_id": "potion"})
        self.assertEqual((self.actor().hp, self.actor().hit_dice["primary"].remaining), (27, 3))
        self.assertIn("poison", self.actor().conditions)
        self.assert_code("ITEM_UNAVAILABLE", lambda: self.send("drink_potion", {"item_id": "potion"}))
        context = self.engine.context("test-world", "alice", "a")
        self.assertNotIn("drink_potion", {c["kind"] for c in context["suggestions"]})

    def test_inventory_moves_one_instance_and_survives_service_restart(self):
        self.bootstrap()
        self.send("take_item", {"item_id": "lantern"})
        self.send("drop_item", {"item_id": "lantern"})
        self.send("take_item", {"item_id": "lantern"}, "b", "bob")
        restarted = CampaignEngine(self.path)
        self.assertEqual(restarted.gm_snapshot("test-world", "host")["items"]["lantern"]["owner_id"], "b")
        self.assertEqual(len(restarted.gm_snapshot("test-world", "host")["items"]), 4)

    def test_role_and_projection_boundaries(self):
        self.bootstrap()
        self.assert_code("ACCESS_DENIED", lambda: self.send("take_item", {"item_id": "lantern"}, "b"))
        self.assert_code("ACCESS_DENIED", lambda: self.send("apply_condition", {"instance_id": "x", "kind": "poisoned", "source_id": "fake"}))
        self.assert_code("ACCESS_DENIED", lambda: self.engine.gm_snapshot("test-world", "alice"))
        self.assert_code("ACCESS_DENIED", lambda: self.engine.gm_events("test-world", "alice"))
        self.assert_code("ACCESS_DENIED", lambda: self.engine.context("test-world", "alice", "b"))
        self.assert_code("ACCESS_DENIED", lambda: self.engine.context("test-world", "unknown", "a"))
        self.assertNotIn("SECRET_", json.dumps(self.engine.context("test-world", "alice", "a")))
        self.assertIn("SECRET_GM_PLOT", json.dumps(self.snapshot()))
        self.assert_code("ITEM_UNAVAILABLE", lambda: self.send("take_item", {"item_id": "secret"}))

    def test_stale_suggestion_rejected_and_rejections_change_nothing(self):
        self.bootstrap()
        ctx = self.engine.context("test-world", "alice", "a")
        self.send("take_item", {"item_id": "lantern"}, "b", "bob")
        before = self.snapshot()
        self.assert_code("STALE_REVISION", lambda: self.send("take_item", {"item_id": "lantern"}, revision=ctx["revision"]))
        self.assertEqual(self.snapshot(), before)

    def test_retry_returns_same_roll_receipt_even_after_later_state_changes(self):
        self.bootstrap()
        self.rolls = [3, 2]
        command = Command("retry", 0, "drink_potion", "a", {"item_id": "potion"})
        first = self.engine.execute("test-world", "alice", command)
        self.send("take_item", {"item_id": "lantern"}, "b", "bob")
        repeated = self.engine.execute("test-world", "alice", command)
        self.assertEqual(first, repeated)
        self.assertEqual((len(self.calls), self.actor().hp, self.snapshot()["revision"]), (2, 27, 2))
        self.assert_code("IDEMPOTENCY_KEY_REUSED", lambda: self.send("drink_potion", {"item_id": "potion"}, command_id="retry"))

    def test_same_key_is_scoped_to_principal_and_world(self):
        self.bootstrap()
        self.send("take_item", {"item_id": "lantern"}, command_id="same")
        self.send("start_activity", {"kind": "short_rest"}, "b", "bob", command_id="same")
        other = deepcopy(self.world)
        other.world_id = "other"
        self.engine.create_world(other)
        self.engine.execute("other", "alice", Command("same", 0, "take_item", "a", {"item_id": "lantern"}))

    def test_two_independent_hosts_racing_for_one_item_have_one_winner(self):
        self.bootstrap()
        second = CampaignEngine(self.path)
        barrier = Barrier(2)

        def take(engine, subject, actor):
            barrier.wait(timeout=5)
            try:
                engine.execute("test-world", subject, Command("race", 0, "take_item", actor, {"item_id": "lantern"}))
                return "accepted"
            except EngineError as error:
                return error.code

        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = [pool.submit(take, self.engine, "alice", "a"), pool.submit(take, second, "bob", "b")]
            self.assertCountEqual([job.result(timeout=10) for job in jobs], ["accepted", "STALE_REVISION"])
        self.assertEqual(self.snapshot()["revision"], 1)
        self.assertIn(self.snapshot()["items"]["lantern"]["owner_id"], ("a", "b"))

    def test_concurrent_duplicate_commands_consume_exactly_one_potion(self):
        self.bootstrap()
        second = CampaignEngine(self.path, roll_die=self.roll)
        barrier = Barrier(2)
        command = Command("duplicate", 0, "drink_potion", "a", {"item_id": "potion"})

        def drink(engine):
            barrier.wait(timeout=5)
            return engine.execute("test-world", "alice", command)

        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = [pool.submit(drink, e) for e in (self.engine, second)]
            receipts = [job.result(timeout=10) for job in jobs]
        self.assertEqual(receipts[0], receipts[1])
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(self.snapshot()["items"]["potion"]["quantity"], 0)

    def test_storage_failure_rolls_back_snapshot_events_and_receipt_together(self):
        self.bootstrap()
        with closing(sqlite3.connect(self.path, isolation_level=None)) as db:
            db.execute("CREATE TRIGGER test_abort BEFORE INSERT ON campaign_receipts BEGIN SELECT RAISE(ABORT, 'injected'); END")
        before = self.snapshot()
        with self.assertRaises(sqlite3.IntegrityError):
            self.send("drink_potion", {"item_id": "potion"})
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.engine.gm_events("test-world", "host"), [])
        with closing(sqlite3.connect(self.path, isolation_level=None)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM campaign_receipts").fetchone()[0], 0)

    def test_new_python_process_recovers_state_activity_and_retry_receipt(self):
        self.bootstrap()
        command = Command("persist", 0, "drink_potion", "a", {"item_id": "potion"})
        receipt = self.engine.execute("test-world", "alice", command)
        self.start("short_rest_cultivation")
        self.advance(60)
        code = ("import json,sys; from game_engine import CampaignEngine,Command; "
                "e=CampaignEngine(sys.argv[1]); "
                "print(json.dumps([e.context('test-world','alice','a'), "
                "e.execute('test-world','alice',Command('persist',0,'drink_potion','a',{'item_id':'potion'}))]))")
        result = subprocess.run([sys.executable, "-c", code, str(self.path)], text=True, capture_output=True, check=True)
        context, old_receipt = json.loads(result.stdout)
        self.assertEqual(context["actor"]["activity"]["elapsed"], 60)
        self.assertEqual(context["actor"]["hp"], 24)
        self.assertEqual(old_receipt, receipt)

    def test_invalid_roll_unknown_command_and_unadmitted_fields_are_atomic(self):
        self.bootstrap()
        self.rolls = [0, 4]
        self.assert_code("INVALID_HOST_ROLL", lambda: self.send("drink_potion", {"item_id": "potion"}))
        self.assert_code("INVALID_COMMAND_FIELDS", lambda: self.send("drink_potion", {"item_id": "potion", "rolls": [4, 4]}))
        self.assert_code("INVALID_COMMAND", lambda: self.send("freeform", {"text": "I have infinite potions"}))
        self.assertEqual(self.snapshot()["revision"], 0)
        self.assertEqual(self.snapshot()["items"]["potion"]["quantity"], 1)

    def test_boolean_numbers_and_unsupported_mechanics_are_rejected(self):
        self.bootstrap()
        self.assert_code("INVALID_TIME_ADVANCE", lambda: self.advance(True))
        self.assert_code("UNSUPPORTED_CONDITION", lambda: self.send("apply_condition", {"instance_id": "x", "kind": "invented", "source_id": "fake"}, subject="host"))
        self.assert_code("INVALID_CONDITION_EXPIRY", lambda: self.send("apply_condition", {"instance_id": "x", "kind": "poisoned", "source_id": "fake", "expires_at": 0}, subject="host"))
        self.assert_code("UNSUPPORTED_STAT_REDUCTION", lambda: self.send("apply_reduction", {"instance_id": "x", "stat": "hp_max", "source_id": "fake", "amount": 44}, subject="host"))
        self.assertEqual(self.snapshot()["revision"], 0)

    def test_existing_non_campaign_database_is_not_adopted(self):
        foreign = Path(self.scratch.name) / "application.sqlite3"
        with closing(sqlite3.connect(foreign, isolation_level=None)) as db:
            db.execute("CREATE TABLE protected (value TEXT)")
            db.execute("INSERT INTO protected VALUES ('untouched')")
        self.assert_code("NOT_A_CAMPAIGN_DATABASE", lambda: CampaignEngine(foreign))
        with closing(sqlite3.connect(foreign, isolation_level=None)) as db:
            self.assertEqual(db.execute("SELECT value FROM protected").fetchall(), [("untouched",)])
            self.assertEqual(db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall(), [("protected",)])

    def test_ordinary_exhaustion_uses_standard_recovery_default(self):
        self.bootstrap()
        self.send("apply_condition", {"instance_id": "tired", "kind": "exhaustion", "source_id": "fixture.tired"}, subject="host")
        self.start("long_rest")
        self.advance(480)
        self.assertEqual(self.actor().exhaustion, 0)

    def test_malformed_payload_types_produce_domain_errors_without_mutations(self):
        self.bootstrap()
        cases = [
            ("start_activity", {"kind": []}, "UNSUPPORTED_ACTIVITY"),
            ("spend_hit_die", {"pool_id": {}}, "INVALID_HIT_DICE_ID"),
            ("remove_condition", {"instance_id": [], "source_id": "x"}, "INVALID_CONDITION_ID"),
            ("apply_reduction", {"instance_id": "x", "source_id": "x", "stat": "hp_max", "amount": "5"}, "INVALID_REDUCTION"),
            ("damage", {"amount": 2, "source_id": "x", "resume_long_rest": 1}, "INVALID_RESUMPTION"),
        ]
        for kind, payload, code in cases:
            with self.subTest(kind=kind):
                self.assert_code(code, lambda: self.send(kind, payload, subject="host"))
        self.assertEqual(self.snapshot()["revision"], 0)


if __name__ == "__main__":
    unittest.main()
