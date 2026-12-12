"""Trigger readings (owner 2026-09-26: "i want all the reactions usable ... remember we can update the phrasing").

authority/typed_mechanics/trigger_readings.jsonl holds a reviewed reading of each reaction trigger the phrase classifier
could not place: one or more events (a combat moment plus its limits), or none when combat can't observe it. The compiler
turns each event into its own row of the one reaction, and the hooks check the limits a reading adds.
"""

import hashlib
from pathlib import Path

from combat import reaction_triggers, typed_executor, typed_reactions
from combat.factory_compiler import compile_character
from combat.gate2_engine import Gate2Engine
from combat.gate2_runtime_content import AN, LEE

ROOT = Path(__file__).resolve().parents[1]
REACTOR = "actor:factory.readings"


def _reaction(key: str, trigger: str, effects: list) -> dict:
    return {"mechanic_id": key, "name": key.title(), "sphere_id": "tianxia.sphere.test", "kind": "talent",
            "activation": {"economy": "reaction", "trigger": trigger}, "effects": effects, "riders": [],
            "range": None, "area": None, "duration": {"kind": "instant"}, "cost": []}


SHEET = {
    "identity": {"key_ability": "INT", "proficiency_bonus": 4, "cultivation_level": 10, "path": "Qi Cultivation"},
    "ability_scores_and_statistics": {
        "abilities": [{"ability": a, "score": 14, "modifier": 2} for a in ("STR", "DEX", "CON", "INT", "WIS", "CHA")],
        "primary_resource": {"name": "Qi", "maximum": 20}, "armor_class": {"base_value": 14}, "hit_points": {"maximum": 60},
        "speed": {"walking_ft": 30}, "technique_save_dc": 15, "technique_attack_bonus": 7,
    },
    "spheres_and_talents": {"learned_talent_record_ids": ["BRACE"]},
}
BRACE_TRIGGER = "You are knocked Prone, pushed, or struck by an attack"


def test_a_reading_with_two_events_compiles_one_reaction_with_two_rows(monkeypatch):
    import hashlib

    reading = {"mechanic_id": "BRACE", "text_sha256": hashlib.sha256(BRACE_TRIGGER.encode()).hexdigest(), "reading": "You are hit or damaged",
               "status": "auto", "events": [{"kind": "hit"}, {"kind": "damaged", "damage_types": ["fire"]}]}
    monkeypatch.setattr(reaction_triggers, "_reading_rows", lambda: {("BRACE", reading["text_sha256"]): reading})
    authority = {"mechanics": {"BRACE": _reaction("BRACE", BRACE_TRIGGER, [{"type": "ac_bonus", "amount": 2}])}}
    bundle = compile_character(SHEET, actor_id=REACTOR, typed_authority=authority)
    rows = [row for row in bundle["typed_reactions"] if row.get("feature_id") == "BRACE"]
    # The compiled row carries the engine's uppercase damage identifiers (typed_reactions._generic_damage_type_ok compares upper case);
    # the readings file states them lowercase, so a lowercase row would never match "take Fire damage" at runtime (sw-qiweaving review).
    assert [(row["kind"], row["damage_types"]) for row in rows] == [("hit", []), ("damaged", ["FIRE"])]
    assert [choice["id"] for choice in bundle["reaction_plan"]["choices"]].count("BRACE") == 1  # one reaction in the plan

    manual = {**reading, "status": "manual", "events": []}
    monkeypatch.setattr(reaction_triggers, "_reading_rows", lambda: {("BRACE", reading["text_sha256"]): manual})
    bundle = compile_character(SHEET, actor_id=REACTOR, typed_authority=authority)
    assert not any(row.get("feature_id") == "BRACE" for row in bundle["typed_reactions"])
    assert "Brace" in bundle["diagnostics"]["skipped"]["reaction"]


def _engine(rows: list[dict]) -> Gate2Engine:
    bundle = compile_character({**SHEET, "spheres_and_talents": {"learned_talent_record_ids": []}}, actor_id=REACTOR,
                               typed_authority={"mechanics": {}})
    engine = Gate2Engine(ROOT, match_seed="READINGS", typed_bundles=(bundle,),
                         roster_setup={"primary_actor_ids": [REACTOR, LEE, AN], "team_by_actor": {REACTOR: "team:a", LEE: "team:a", AN: "team:b"}})
    engine.typed_reaction_rows[REACTOR] = rows
    engine.typed_actor_ids = {*engine.typed_actor_ids, LEE}  # the ally hooks offer to Factory fighters; LEE stands in as one
    return engine


def _row(kind: str, **extra) -> dict:
    return {"block": "generic", "feature_id": f"TEST_{kind.upper()}", "name": kind, "kind": kind, "costs": [], "numbers": {"pb": 4},
            "effects": [{"type": "damage_modifier", "flat": 5, "applies_to": "self"}], **extra}  # "reduce the damage by 5"


def _mark(engine: Gate2Engine, actor_id: str, name: str) -> None:
    engine._apply_condition(engine.state.actors[actor_id], typed_executor.mark_condition_id(name, REACTOR), "test:setup", REACTOR,
                            expires_on="UNTIL_REMOVED")


def test_an_ally_hook_checks_the_required_mark_on_the_attacker_or_on_the_harmed_ally():
    by_attacker = _row("ally_damaged", requires_mark="Debt Imprint")
    engine = _engine([by_attacker])
    reactor, ally, foe = (engine.state.actors[x] for x in (REACTOR, LEE, AN))
    assert typed_reactions._offer_ally_damaged(engine, ally, foe, 12, 0, AN) == 12  # the attacker bears no Debt Imprint
    _mark(engine, AN, "Debt Imprint")
    assert typed_reactions._offer_ally_damaged(engine, ally, foe, 12, 0, AN) == 7 and not reactor.reaction_available

    on_ally = _row("ally_damaged", requires_mark="Grace Imprint", mark_on="subject")
    engine = _engine([on_ally])
    ally, foe = engine.state.actors[LEE], engine.state.actors[AN]
    _mark(engine, AN, "Grace Imprint")  # on the attacker: not the creature the reading names
    assert typed_reactions._offer_ally_damaged(engine, ally, foe, 12, 0, AN) == 12
    _mark(engine, LEE, "Grace Imprint")
    assert typed_reactions._offer_ally_damaged(engine, ally, foe, 12, 0, AN) == 7 and not engine.state.actors[REACTOR].reaction_available


def test_an_opportunity_only_reading_answers_only_an_opportunity_attack():
    row = {**_row("attacked", opportunity_only=True), "effects": [{"type": "ac_bonus", "amount": 5}]}
    engine = _engine([row])
    reactor, foe = engine.state.actors[REACTOR], engine.state.actors[AN]
    spec = {"attack_bonus": 5, "range_ft": None, "parameters": {}}
    typed_reactions.on_attacked(engine, foe, reactor, spec, None)
    assert reactor.reaction_available  # an ordinary attack
    engine._typed_oa_attacker = AN
    typed_reactions.on_attacked(engine, foe, reactor, spec, None)
    assert not reactor.reaction_available


def test_an_allies_only_technique_reading_answers_an_allys_technique_not_an_enemys():
    row = {**_row("technique_used", allies_only=True), "effects": [{"type": "temp_hp", "flat": 3, "applies_to": "self"}]}
    engine = _engine([row])
    reactor = engine.state.actors[REACTOR]
    typed = {"numbers": {"pb": 4}, "effects": []}
    typed_reactions.on_technique_start(engine, engine.state.actors[AN], [], dict(typed))
    assert reactor.reaction_available and reactor.temporary_hp == 0  # an enemy's technique
    typed_reactions.on_technique_start(engine, engine.state.actors[LEE], [], dict(typed))
    assert not reactor.reaction_available and reactor.temporary_hp == 3


def test_every_unsupported_reaction_has_a_reading_tied_to_its_current_trigger():
    """Owner 2026-09-28 (auto-ironclad): SMOKE_BASE_SMOKE_RESPONSES's row is removed (276 -> 275). Its
    reviewed_final.d/ironclad.json trigger fix (rewording to escape a stale DeepSeek overlay classification,
    see test_generic_reactions.test_distribution_over_the_real_authority) makes it classify as kind "attacked"
    directly through the plain phrase matcher, so it is no longer one of the unsupported reactions this reading
    system exists for; keeping the old reading, keyed to the pre-fix trigger text's hash, would just be stale.

    Owner 2026-09-29 ("i want everything we can automated"; sys/menus-forms, combat/ext/jester.py): 275 -> 280. The five Jester
    Punchlines answer a marked Foil ("Compatible Proposition: Show Your Hand / Come Closer / Ignore the Fool"), a trigger no phrase
    classifier can place, so each got a reading with the Foil mark as its requirement: Excellent Idea and Absurd Agreement (Show Your
    Hand: technique_used), After You, Honored Guest (Come Closer: enters_range), Applaud the Master and The Audience Chooses the Hero
    (Ignore the Fool: ally_attacked). The last two assertions below check that all five are tied to their current trigger text.

    Round 23: riders/c13 (merge 51edf97d; approving C13r3.review.md) adds two current readings, 294 -> 296:
    Swaying Guard (07f2950f) answers an attack against its owner, correcting the overlay's any-ally interpretation;
    Complete Aim (5f1b4add) answers a Kindled Mark subject's attack roll. Both carry status "reviewed", descriptive
    provenance consumed like the other readings by reaction_triggers.readings_for, not a new runtime status.
    The exact events and reviewed-row identities below guard these additions as well as their trigger hashes.
    MGR-T14 later reviewed Smoke Responses too. The current inventory excludes two obsolete empty readings whose
    hashes no longer match their compiled activations; every retained row still has to match its source below."""
    import json

    authority = json.loads((ROOT / "authority" / "Tianxia_Typed_Mechanics_Authority_R1.json").read_bytes())["mechanics"]
    rows = [json.loads(line) for line in (ROOT / "authority/typed_mechanics/trigger_readings.jsonl").read_text().splitlines() if line.strip()]
    # riders/c7 (merge de0c0817) added eight rows: Crown of Black Thorns,
    # Counter-Resonance, Circle of Uncounted Arms, Crowned Serpent,
    # Empty-Scabbard Step, Eye beneath the Skin, One-Legged Guard, and
    # Store the Collision. The last replaces its earlier reading: movement
    # now belongs to momentum_body.py, leaving the damage reading here.
    # C7 also superseded four older readings: Swallow Hostile Power and
    # Swallow the Technique now classify their reviewed "You take damage."
    # trigger directly; Hell-Tempered and Guardian at the Gate are passive
    # parents whose owned plug-ins handle their printed subfeatures.
    # 291 + 8 - 1 replaced row - 4 obsolete rows = 294 readings before C13's two additions.
    # AUTO85 (2026-10-05) replaced Laughing Theft of Timing's reading: its printed trigger "a creature you affected
    # with a Monkey Style Trick, Finish, or feint this turn" had been read as requiring any mark (requires_mark "*"),
    # a mark Monkey Style never places, so the Reaction could never fire. It now answers any enemy d20, and the printed
    # scope is kept by combat/ext/monkey.py (reaction_subject_allowed: a creature you hit, forced to save, or made to
    # miss this turn). A replacement, not an addition: 296 readings still.
    # Dream-Mirror and Smoke added two, Wax-Tempered Body added one, and
    # the two obsolete empty readings were removed: 296 + 2 + 1 - 2 = 297.
    assert len(rows) == 297
    identities = [(row["mechanic_id"], row["text_sha256"]) for row in rows]
    assert len(set(identities)) == len(rows)  # no silent last-row-wins replacement
    assert all(row["text_sha256"] == hashlib.sha256(
        str(authority[row["mechanic_id"]]["activation"]["trigger"] or "").encode("utf-8")
    ).hexdigest() for row in rows)  # validate each row, not just the cached lookup
    assert {row["mechanic_id"] for row in rows if row["mechanic_id"].startswith("TAL_YANG_")} >= {
        "TAL_YANG_KINDLED_RESPONSES#complete_breath", "TAL_YANG_KINDLED_RESPONSES#complete_resolve",
        "TAL_YANG_OVERKINDLED_RESPONSES#overcommit_step", "TAL_YANG_OVERKINDLED_RESPONSES#overgrown_recovery",
        "TAL_YANG_APPLYING_A_RISING_MARK#force_the_rising", "TAL_YANG_OVERKINDLED_RESPONSES#overexpose",
        "TAL_YANG_OVERKINDLED_RESPONSES#overstrain_technique",
    }
    assert all(reaction_triggers.readings_for(authority[row["mechanic_id"]]) is not None for row in rows)  # none stale
    reviewed_events = {
        "TAL_DRUNKEN_STYLE_SWAYING_GUARD": [{"kind": "attacked"}],
        "TAL_YANG_KINDLED_RESPONSES#complete_aim": [
            {"includes_self": False, "kind": "creature_d20", "requires_mark": "Kindled Mark", "rolls": ["attack"]},
        ],
        "SMOKE_BASE_SMOKE_RESPONSES": [
            {"kind": "attacked", "requires_mark": "Smoke Trace"},
            {"kind": "ally_attacked", "any_subject": True, "includes_self": False, "requires_mark": "Smoke Trace"},
        ],
    }
    assert {row["mechanic_id"] for row in rows if row["status"] == "reviewed"} == set(reviewed_events)
    for row in rows:
        if row["mechanic_id"] in reviewed_events:
            assert row["events"] == reviewed_events[row["mechanic_id"]]
        else:
            assert row["status"] in {"auto", "hook", "manual", "zone"}



def test_build_seals_every_trigger_source_against_presentation_rewrites(monkeypatch):
    import copy
    from combat.factory_compiler import _generic_reaction
    from factory_authoring.trigger_mechanics import seal_trigger_events

    trigger = "You or an ally within 30 feet you can see is hit by an attack"
    for source in ("parsed", "reading", "classification", "evidence"):
        record = _reaction("BRACE", trigger, [{"type": "ac_bonus", "amount": 2}])
        readings = {}
        if source == "reading":
            readings[("BRACE", hashlib.sha256(trigger.encode()).hexdigest())] = {
                "reading": "two moments", "events": [{"kind": "hit"}, {"kind": "damaged"}]}
        if source == "classification":
            record["activation"]["classification"] = {"kinds": ["ally_hit"]}
        if source == "evidence":
            record["activation"] = {"economy": "no_action", "trigger": None}
            record["effects"] = [{"type": "gain_resource", "resource_id": "resource:test", "evidence": "When you hit a creature, gain one Echo"}]
        monkeypatch.setattr(reaction_triggers, "_reading_rows", lambda: readings)

        def compiled():
            result = _generic_reaction("BRACE", record, pb=4, numbers={"pb": 4}, primary="Qi",
                                       pools={}, diagnostics=[], free=source == "evidence")
            assert result is not None, source
            return [{k: row.get(k) for k in ("kind", "range_ft", "requires_sight", "includes_self",
                    "min_move_ft", "requires_zone_los", "once", "reading")} for row in result[0]]

        before = compiled()
        seal_trigger_events({"BRACE": record}, readings)
        assert record["activation"]["trigger_events_source"] == source
        assert compiled() == before
        if source == "evidence":
            record["effects"][0]["evidence"] = "Unrelated presentation wording."
        else:
            record["activation"]["trigger"] = "Unrelated presentation wording."
        assert compiled() == before


def test_trigger_match_event_round_trip_covers_all_fields():
    from dataclasses import fields
    from combat.reaction_triggers import TriggerMatch, _match_from_event, event_from_match
    values = {
        "kind": "hit", "melee_only": True, "ranged_only": True, "requires_sight": True,
        "range_ft": 30, "natural_reach": True, "save_abilities": frozenset({"DEX"}),
        "damage_types": frozenset({"FIRE"}), "conditions": frozenset({"prone"}),
        "requires_resource": "focus", "requires_mark": "mark", "requires_zone_los": "zone",
        "includes_self": True, "any_subject": True, "allies_only": True, "self_only": True,
        "mark_on": "subject", "opportunity_only": True, "teleport_only": True, "min_move_ft": 10,
        "at_step": True, "source_within_reach": True, "requires_hearing_technique": True,
        "rolls": frozenset({"attack"}), "outcome": "hit", "toward": True, "needs": "missing",
        "economies": frozenset({"ACTION"}), "natural": frozenset({20}), "action": "dodge",
        "source_name": "test", "min_cost": 2, "grappling": True, "reading": "label",
    }
    assert set(values) == {field.name for field in fields(TriggerMatch)}
    match = TriggerMatch(**values)
    assert _match_from_event(event_from_match(match), None) == match


def test_built_trigger_records_are_sealed():
    import json
    from combat.reaction_triggers import trigger_text
    authority = json.loads((ROOT / "authority/Tianxia_Typed_Mechanics_Authority_R1.json").read_bytes())
    empty_hash = hashlib.sha256(b"").hexdigest()
    rows = [json.loads(line) for line in (ROOT / "authority/typed_mechanics/trigger_readings.jsonl").read_text().splitlines() if line.strip()]
    empty_readings = {row["mechanic_id"] for row in rows if row["text_sha256"] == empty_hash}
    for key, record in authority["mechanics"].items():
        activation = record.get("activation") or {}
        # This structural guard uses only presence, never the trigger's prose.
        trigger, printed = trigger_text(record, free=activation.get("economy") in ("no_action", "passive"))
        if trigger or activation.get("classification") or activation.get("trigger_reading") or (not printed and key in empty_readings):
            assert "trigger_events" in activation, key
            assert "trigger_qualifiers" in activation, key
            assert "trigger_events_source" in activation, key
    for key, kind in (("TAL_BEASTMASTERY_DEFENSIVE_TEAMWORK", "ally_attacked"),
                      ("TAL_BEASTMASTERY_DOUBLE_TEAM", "ally_grapple_succeeded")):
        activation = authority["mechanics"][key]["activation"]
        assert activation["trigger_events_source"] == "reading"
        assert kind in [event["kind"] for event in activation["trigger_events"]]


def test_a_sealed_trigger_without_sealed_qualifiers_compiles(monkeypatch):
    """Hand-written fixtures carry ``trigger_events`` and no ``trigger_qualifiers``.

    The build is the only writer that seals both keys together, so any other input (a synthetic
    fixture, a partial record, a reviewed override that names its own events) reaches the compiler
    with events alone. The compiler read ``activation["trigger_qualifiers"]`` and raised
    ``KeyError`` on the next main merge, breaking every reaction compiled from such a record
    (APP/tests/test_triggering_attack_ac_reactions.py builds exactly this shape). Sealed events
    keep deciding the matches; the qualifiers fall back to the same derivation an unsealed record
    uses, so the shape compiles to the same rows either way.
    """
    from combat.factory_compiler import _generic_reaction

    monkeypatch.setattr(reaction_triggers, "_reading_rows", lambda: {})
    record = _reaction("BRACE", "You or an ally within 30 feet you can see is hit by an attack", [
        {"type": "movement", "applies_to": "ally", "distance_ft": 5, "evidence": "move 5 feet"}])
    record["activation"]["trigger_events"] = [{"kind": "hit"}, {"kind": "ally_hit"}]

    def compiled(mechanic):
        result = _generic_reaction("BRACE", mechanic, pb=4, numbers={"pb": 4}, primary="Qi", pools={}, diagnostics=[])
        assert result is not None
        return [(row["kind"], row["includes_self"], row["min_move_ft"]) for row in result[0]]

    # The qualifiers are derived (the record carries none), so the rows still compile.
    assert compiled(record) == [("hit", True, 0), ("ally_hit", True, 0)]
    # Sealed qualifiers are still authoritative when the record does carry them.
    record["activation"]["trigger_qualifiers"] = {**reaction_triggers.trigger_qualifiers(
        record["activation"]["trigger"], record["activation"]["trigger"], None), "includes_self": False}
    assert compiled(record) == [("hit", False, 0), ("ally_hit", False, 0)]


def test_sealed_events_serialize_in_the_same_key_order_in_every_process():
    """Generated authority bytes must not depend on the build process's str hash seed.

    event_from_match iterates a set of field names and the builder writes the resulting authority
    with sort_keys=False, so with the field set read in hash order every rebuild of the same tree
    produced different bytes (and docs/plans/RIDER_PATTERN_CENSUS.md's baseline hash churned with
    it). Four fresh processes with different fixed seeds must serialize a multi-field event
    identically.
    """
    import json
    import subprocess
    import sys

    code = ("import sys, json; sys.path.insert(0, sys.argv[1]); "
            "from combat.reaction_triggers import TriggerMatch, event_from_match; "
            "print(json.dumps(event_from_match(TriggerMatch("
            "kind='creature_save_failed', range_ft=30, requires_sight=True, requires_mark='Depth Mark', "
            "save_abilities=frozenset({'DEX'}), conditions=frozenset({'prone'}), min_move_ft=10, "
            "at_step=True, includes_self=True, reading='label'))))")
    runs = {subprocess.run([sys.executable, "-c", code, str(ROOT)], capture_output=True, text=True, check=True,
                           env={"PYTHONHASHSEED": seed, "PYTHONDONTWRITEBYTECODE": "1",
                                "PATH": "/usr/bin:/bin"}).stdout
            for seed in ("1", "2", "3", "4")}
    assert len(runs) == 1
    event = json.loads(runs.pop())
    assert list(event) == sorted(event)


def test_sealed_insight_pins_and_rescue_line_range_match_the_printed_sources():
    # Addendum 2 (2026-12-08): rescue_line's range is the Bible's printed 60 ft; the runtime reads only the sealed value.
    # The two Insight trigger rows must stay admissible: their pin is the canonical sha of the stored source record
    # (insight_sources._record_sha), so the export must re-point it to the public record (test_public_test_prose.py).
    import json
    from combat.factory_compiler import _reaction_range_ft
    authority = json.loads((ROOT / "authority" / "Tianxia_Typed_Mechanics_Authority_R1.json").read_bytes())["mechanics"]
    source = json.loads((ROOT / "catalog_authority/cat3/source/Tianxia_Central_Cultivation_Insights_AI_Reference_R5_Legacy_Restored.json").read_bytes())
    for mechanic_id in ("insight.folded-reflexes", "insight.wax-tempered-body"):
        pin = authority[mechanic_id]["source"]
        stored = [r for r in source["records"] if r.get("record_id") == pin["record_id"]]
        assert len(stored) == 1, mechanic_id
        canon = (json.dumps(stored[0], ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")
        assert hashlib.sha256(canon).hexdigest() == pin["record_sha256"], mechanic_id
        assert authority[mechanic_id]["activation"].get("trigger_events"), mechanic_id
    # Bible 02_aspects_of_the_dao/13_chains.md:97: "Rescue Line (Reaction, 60 ft, 2 CP): When an ally falls, is shoved ..."
    bible = (ROOT / "authority/bible/02_aspects_of_the_dao/13_chains.md").read_text(encoding="utf-8")
    assert "Rescue Line (Reaction, 60 ft, 2 CP)" in bible
    rescue = authority["tianxia.talent.chains.rescue_line"]
    assert rescue["range"] == {"kind": "feet", "feet": 60}
    assert _reaction_range_ft(rescue, None, 9) == 60 and _reaction_range_ft(rescue, None, 10) == 60


def test_source_edits_invalidate_reviewed_events_at_build_time():
    # Folded in from test_lighting_s3_reactions.py (main deleted that file in SDCUT6, 882c9a37f1;
    # the branch's updated expectations for seal_trigger_events move here so the check survives).
    import copy
    from factory_authoring.trigger_mechanics import seal_trigger_events

    trigger = "The marked subject moves at least 10 feet"
    record = {"mechanic_id": "test:movement", "activation": {"trigger": trigger}}
    event = {"kind": "moved", "requires_mark": "Overkindled Mark", "min_move_ft": 10}
    readings = {("test:movement", hashlib.sha256(trigger.encode()).hexdigest()): {"events": [event]}}
    seal_trigger_events({"test:movement": record}, readings)
    sealed = copy.deepcopy(record["activation"]["trigger_events"])
    assert sealed == [{**event, "reading": ""}]
    record["activation"]["trigger"] = "A different rule"
    seal_trigger_events({"test:movement": record}, readings)
    assert record["activation"]["trigger_events_source"] == "parsed"
    assert record["activation"]["trigger_events"] != sealed
