"""Static truth-classifier regressions; no character build, fight, or model call."""
from __future__ import annotations

import ast
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from tools.automation_truth_effects import _SOURCE_PATHS, _expiry_routes, analyze_effects


ROOT = Path(__file__).resolve().parents[2]


class EffectTruthTests(unittest.TestCase):
    def inspect(self, effects, **kwargs):
        return analyze_effects(effects, repo_root=ROOT, **kwargs)

    def test_explicit_mark_has_source_backed_supported_form(self):
        effect = {"type": "mark", "mark": "Waning Mark", "applies_to": "target",
                  "expiry_turn": None,
                  "duration": {"kind": "until_end_of_your_next_turn", "expiry": {}}}
        result = self.inspect([effect])
        self.assertTrue(result["all_supported"])
        self.assertEqual(result["supported_count"], 1)
        self.assertTrue(result["records"][0]["evidence"])
        # A sealed end turn has a proved reader: block_mark hands its row to the one expiry
        # resolver, and that route joins the row's evidence.
        sealed = self.inspect([{**effect, "expiry_turn": {"edge": "start", "who": "source"}}])
        self.assertTrue(sealed["all_supported"], sealed["issues"])
        self.assertGreater(set(sealed["records"][0]["evidence"]), set(result["records"][0]["evidence"]))
        # Clock metadata nothing reads still needs a lifecycle proof and must not be silently ignored.
        unread = {**effect, "duration": {**effect["duration"], "expiry": {"scene": True}}}
        self.assertFalse(self.inspect([unread])["all_supported"])

    def test_a_sealed_end_turn_is_credited_where_the_resolver_reads_it(self):
        # effect_expiry is the one reader of expiry_turn. These handlers pass their own row to it
        # (ac_bonus, resistance and speed through _modifier, "becomes" through _speed_becomes), so a
        # sealed turn on them is consumed in every form the resolver reads.
        duration = {"kind": "until_end_of_your_next_turn"}
        routed = ({"type": "condition", "condition": "prone", "applies_to": "target"},
                  {"type": "ac_bonus", "flat": 2, "applies_to": "self"},
                  {"type": "speed", "flat": -10, "applies_to": "target"},
                  {"type": "speed", "becomes": 0, "applies_to": "target"},
                  {"type": "resistance", "damage_types": ["fire"], "applies_to": "self"},
                  {"type": "mark", "mark": "Audit Mark", "applies_to": "target"})
        sealed = ({"edge": "start", "who": "source"}, {"edge": "end", "who": "holder", "overrides_counted": True},
                  {"edge": "over", "who": "holder"}, {"triggering": True})
        for effect in routed:
            for turn in sealed:
                with self.subTest(effect=effect, turn=turn):
                    result = self.inspect([{**effect, "duration": duration, "expiry_turn": turn}])
                    self.assertTrue(result["all_supported"], result["issues"])

    def test_a_sealed_end_turn_nothing_reads_stays_unconsumed(self):
        # block_healing never hands its row to the resolver, so a sealed turn there is data nothing
        # reads; only the producer's "no turn stated" (None) is neutral. A value outside the forms
        # the resolver reads earns no credit on a routed handler either.
        turn = {"edge": "start", "who": "source"}
        healing = {"type": "healing", "flat": 3}
        self.assertTrue(self.inspect([{**healing, "expiry_turn": None}])["all_supported"])
        mark = {"type": "mark", "mark": "Audit Mark", "applies_to": "target"}
        rows = [{**healing, "expiry_turn": turn}]
        rows += [{**mark, "expiry_turn": malformed} for malformed in (
            {}, {"edge": "start"}, {"who": "source"}, {"edge": "middle", "who": "source"},
            {"edge": "start", "who": "anyone"}, {**turn, "note": "x"}, {"triggering": "yes"},
            {**turn, "overrides_counted": False}, "start", [turn])]
        for row in rows:
            with self.subTest(row=row):
                result = self.inspect([row])
                self.assertEqual(result["supported_count"], 0)
                self.assertEqual(result["issues"][0]["code"], "effect_parameters_unproven")
                self.assertIn("expiry_turn", result["issues"][0]["reason"])

    def test_the_route_to_the_resolver_is_proved_from_the_source(self):
        # The route table only names the calls to look for. Each link has to be in the executor
        # source, and the resolver has to keep what read_expiry_turn returns.
        guard = "    read_expiry_turn(effect)\n"
        keeps = ("def effect_expiry(ctx, effect, subject):\n"
                 "    expiry = read_expiry_turn(effect) or {}\n"
                 "    return expiry.get('edge')\n")
        hands_on = "    return effect_expiry(ctx, effect, None)\n"

        def proved(body, resolver=keeps):
            source = resolver + "def block_mark(ctx, effect):\n" + guard + body
            return "block_mark" in _expiry_routes(ast.parse(source))

        self.assertTrue(proved(hands_on))
        self.assertTrue(proved("    effect = {**effect, 'flat': 0}\n" + hands_on))
        for name, body in (
                ("the guard alone is a presence check", "    return 'UNTIL_REMOVED'\n"),
                ("another row is handed on", "    return effect_expiry(ctx, {'type': 'mark'}, None)\n"),
                ("the copy overwrites the sealed turn",
                 "    return effect_expiry(ctx, {**effect, 'expiry_turn': None}, None)\n"),
                ("the name is given another row", "    effect = ctx.other\n" + hands_on)):
            with self.subTest(name):
                self.assertFalse(proved(body))
        with self.subTest("the resolver throws the value away"):
            discards = "def effect_expiry(ctx, effect, subject):\n" + guard + "    return None\n"
            self.assertFalse(proved(hands_on, discards))

    def test_a_sealed_end_turn_loses_its_credit_when_the_source_stops_proving_the_read(self):
        effect = {"type": "mark", "mark": "Audit Mark", "applies_to": "target",
                  "expiry_turn": {"edge": "start", "who": "source"}}
        self.assertTrue(self.inspect([effect])["all_supported"])
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in _SOURCE_PATHS:
                target = root / name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(ROOT / name, target)
            executor = root / "APP/combat/typed_executor.py"
            text = executor.read_text(encoding="utf-8")
            gone = text.replace("def effect_expiry(", "def effect_expiry_gone(")
            self.assertNotEqual(gone, text)
            executor.write_text(gone, encoding="utf-8")
            result = analyze_effects([effect], repo_root=root)
            self.assertEqual(result["supported_count"], 0)
            self.assertIn("expiry_turn", result["issues"][0]["reason"])

    def test_the_compilers_terrain_table_is_no_part_of_an_effects_clock(self):
        # seal_terrain_expiry puts the compiler's sentence -> kind table on the ability's own
        # duration, and only the compiler's terrain synthesis reads it. A row that inherits that
        # duration is judged on the rest of it; the same key on a row's own duration, or in any
        # other shape, is still a field nothing reads.
        prone = {"type": "condition", "condition": "prone", "applies_to": "target"}
        table = {"The ground stays broken until the end of your next turn.": "until_end_of_next_turn"}
        for inherited in ({"kind": "instant", "terrain_expiry": table}, {"terrain_expiry": table}):
            with self.subTest(inherited=inherited):
                result = self.inspect([prone], mechanic={"duration": inherited})
                self.assertTrue(result["all_supported"], result["issues"])
        own = {**prone, "duration": {"kind": "rounds", "amount": 1, "terrain_expiry": table}}
        for name, effect, duration in (
                ("on the row's own duration", own, None),
                ("not a table", prone, {"kind": "instant", "terrain_expiry": "scene"}),
                ("an unknown kind", prone, {"kind": "instant", "terrain_expiry": {"A line.": "forever"}}),
                ("beside another unread field", prone, {"kind": "instant", "terrain_expiry": table, "zone_expiry": table})):
            with self.subTest(name):
                result = self.inspect([effect], mechanic={"duration": duration} if duration else {})
                self.assertEqual(result["supported_count"], 0)
                self.assertIn("unsupported field", result["issues"][0]["reason"])

    def test_real_waning_mark_is_not_classified_from_stored_coverage(self):
        path = ROOT / "APP/authority/Tianxia_Typed_Mechanics_Authority_R1.json"
        mechanics = json.loads(path.read_text(encoding="utf-8"))["mechanics"]
        mechanic = mechanics["TAL_YIN_MARKING_A_CREATURE#mark_the_waning"]
        modified = {**mechanic, "coverage": "MANUAL", "typing_status": "untrusted"}
        result = self.inspect(modified["effects"], mechanic=modified)
        self.assertTrue(result["all_supported"])

    def test_a_mark_duration_the_mark_route_cannot_reach_is_not_supported(self):
        # block_mark asks the expiry resolver with the fallback until removed, so a kind the resolver
        # finds no deadline in must not earn the credit the effect reader gives it.
        for kind in ("instant", "special"):
            with self.subTest(kind=kind):
                result = self.inspect([{"type": "mark", "mark": "Burden Mark", "applies_to": "target",
                                        "duration": {"kind": kind}}])
                self.assertEqual(result["supported_count"], 0)
                self.assertEqual(result["records"][0]["status"], "UNKNOWN")
                self.assertEqual(result["issues"][0]["code"], "effect_parameters_unproven")
                self.assertIn(kind, result["issues"][0]["reason"])
        # The resolver ends the two this-turn kinds with the current turn, for a mark as for any
        # other effect, and reads a bare kind name as that kind.
        for duration in ({"kind": "end_of_turn"}, {"kind": "this_attack"}, "until_start_of_your_next_turn"):
            with self.subTest(duration=duration):
                result = self.inspect([{"type": "mark", "mark": "Burden Mark", "applies_to": "target",
                                        "duration": duration}])
                self.assertTrue(result["all_supported"], result["issues"])

    def test_a_mark_is_not_judged_by_the_duration_of_its_ability(self):
        # A mark ends on its own duration only (block_mark asks the expiry resolver with the fallback
        # until removed, never the ability's duration). "Burden Mark" is a name the rules give an
        # end-of-your-next-turn default (typed_conditions.json mark_durations), so this fixture is
        # judged on that named default; what it must never be judged against is the ability's own
        # clock or the ability's Concentration.
        mark = {"type": "mark", "mark": "Burden Mark", "applies_to": "target"}
        result = self.inspect([mark], mechanic={"duration": {"kind": "minutes", "amount": 1,
                                                             "concentration": True}})
        self.assertTrue(result["all_supported"])
        self.assertEqual(result["issues"], [])
        for kind in ("concentration", "until_end_of_scene"):
            with self.subTest(kind=kind):
                result = self.inspect([{**mark, "duration": {"kind": kind}}])
                self.assertEqual(result["supported_count"], 1)
                self.assertEqual(result["issues"], [])

    def test_a_mark_concentration_flag_the_engine_never_reads_is_not_supported(self):
        # The expiry resolver reads a mark's duration kind and never its concentration flag. A mark
        # ends with its bearer's Concentration only when that kind is "concentration", so a true flag
        # beside any other kind promises a lifecycle nothing reads and must earn no credit; a flag that
        # contradicts the kind the resolver does read is unresolved rather than honoured.
        for kind in ("until_removed", "until_end_of_your_next_turn", "one_minute", "minutes"):
            with self.subTest(kind=kind):
                result = self.inspect([{"type": "mark", "mark": "Audit Mark", "applies_to": "target",
                                        "duration": {"kind": kind, "concentration": True}}])
                self.assertEqual(result["supported_count"], 0)
                self.assertEqual(result["records"][0]["status"], "UNKNOWN")
                self.assertEqual(result["issues"][0]["code"], "effect_parameters_unproven")
                self.assertIn("concentration", result["issues"][0]["reason"])
        for flag in (None, True):
            with self.subTest(kind="concentration", flag=flag):
                duration = {"kind": "concentration"}
                if flag is not None:
                    duration["concentration"] = flag
                self.assertTrue(self.inspect([{"type": "mark", "mark": "Qi Bond", "applies_to": "target",
                                               "duration": duration}])["all_supported"], duration)
        for duration in ({"kind": "concentration", "concentration": False},
                         {"kind": "until_removed", "concentration": "yes"},
                         {"kind": "until_removed", "concentration": 1}):
            with self.subTest(duration=duration):
                result = self.inspect([{"type": "mark", "mark": "Audit Mark", "applies_to": "target",
                                        "duration": duration}])
                self.assertEqual(result["supported_count"], 0, duration)
                self.assertEqual(result["issues"][0]["code"], "effect_parameters_unproven")
                self.assertIn("concentration", result["issues"][0]["reason"])

    def test_weapon_damage_does_not_honor_row_type_override(self):
        result = self.inspect([{"type": "damage", "weapon_damage": True,
                                "damage_types": ["radiant"]}])
        self.assertFalse(result["all_supported"])
        self.assertEqual(result["issues"][0]["code"], "weapon_damage_override")

    def test_supported_child_cannot_rescue_unknown_parent(self):
        result = self.inspect([{"type": "not_a_core_container", "effects": [
            {"type": "healing", "flat": 3}]}])
        self.assertEqual(result["supported_count"], 0)
        self.assertEqual(result["unknown_count"], 2)
        self.assertEqual(result["records"][1]["path"], "effects[0].effects[0]")

    def test_registered_plugin_is_not_execution_proof(self):
        plugin = SimpleNamespace(effects={"custom_heal": [{"evidence": ["APP/combat/ext/example.py:10"]}]})
        result = self.inspect([{"type": "custom_heal", "flat": 3}], plugin_index=plugin)
        self.assertFalse(result["all_supported"])
        self.assertEqual(result["records"][0]["status"], "UNKNOWN")
        self.assertIn("APP/combat/ext/example.py:10", result["records"][0]["evidence"])

    def test_deferred_healing_cannot_count_as_direct_healing(self):
        result = self.inspect([{"type": "healing", "formula": "pb", "deferred": True}])
        self.assertEqual(result["supported_count"], 0)
        self.assertEqual(result["issues"][0]["code"], "deferred_route_unproven")

    def test_bare_passive_effect_requires_entry_point(self):
        result = self.inspect([{"type": "healing", "flat": 4}], route="passive")
        self.assertFalse(result["all_supported"])
        self.assertEqual(result["supported_count"], 0)

    def test_half_damage_only_in_its_save_success_context(self):
        damage = {"type": "damage", "dice": {"count": 1, "sides": 6}, "damage_types": ["fire"]}
        half = {"type": "half_damage"}
        self.assertFalse(self.inspect([half])["all_supported"])
        result = self.inspect([{"type": "save", "ability": "DEX", "on_fail": [damage], "on_success": [half]}])
        self.assertTrue(result["all_supported"])
        self.assertEqual(result["supported_count"], 1)
        self.assertEqual(result["structural_count"], 2)

    def test_formula_and_flat_stat_fields_are_not_interchangeable(self):
        self.assertFalse(self.inspect([{"type": "ac_bonus", "formula": "pb"}])["all_supported"])
        self.assertFalse(self.inspect([{"type": "speed", "flat": 10, "amount": 20}])["all_supported"])
        self.assertFalse(self.inspect([{"type": "damage", "flat": 2, "flat_by_cl": [[1, 20, 8]],
                                       "damage_types": ["fire"]}])["all_supported"])

    def test_unknown_formula_and_unconsumed_field_block_full(self):
        self.assertFalse(self.inspect([{"type": "healing", "formula": "text:pb plus mystery"}])["all_supported"])
        self.assertFalse(self.inspect([{"type": "healing", "flat": 5, "only_when_new_rule": True}])["all_supported"])
        self.assertFalse(self.inspect([{"type": "temp_hp", "flat": 5, "duration": "one_minute"}])["all_supported"])

    def test_attack_flat_damage_exposes_weapon_fallback(self):
        result = self.inspect([{"type": "attack", "attack_kind": "cultivation_melee", "on_hit": [
            {"type": "damage", "flat": 5, "damage_types": ["force"]}]}])
        self.assertFalse(result["all_supported"])
        self.assertIn("attack_flat_damage_fallback", {row["code"] for row in result["issues"]})

    def test_malformed_tree_and_noop_cannot_be_full(self):
        self.assertFalse(self.inspect({"type": "healing", "flat": 2})["all_supported"])
        self.assertFalse(self.inspect([])["all_supported"])
        self.assertFalse(self.inspect([{"type": "hold_at_1hp"}])["all_supported"])
        self.assertFalse(self.inspect([{"type": "condition", "condition": "invented_unknown_condition"}])["all_supported"])

    def test_rider_keeps_partial_components_visible(self):
        result = self.inspect([{"type": "healing", "flat": 3}, {"type": "rider", "evidence": "GM resolves the clause."}])
        self.assertEqual(result["supported_count"], 1)
        self.assertEqual(result["manual_count"], 1)
        self.assertFalse(result["all_supported"])

    def test_inspection_does_not_import_combat_runtime(self):
        before = {name for name in sys.modules if name == "combat" or name.startswith("combat.")}
        self.inspect([{"type": "healing", "flat": 3}])
        after = {name for name in sys.modules if name == "combat" or name.startswith("combat.")}
        self.assertEqual(before, after)

    def test_missing_amount_dependency_cannot_keep_atomic_positive(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in _SOURCE_PATHS:
                if name == "APP/combat/typed_amounts.py":
                    continue
                target = root / name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(ROOT / name, target)
            result = analyze_effects([{"type": "healing", "flat": 3}], repo_root=root)
            self.assertFalse(result["all_supported"])
            self.assertEqual(result["issues"][0]["code"], "executor_source_unavailable")
            self.assertIn("typed_amounts.py", result["issues"][0]["reason"])


if __name__ == "__main__":
    unittest.main()
