"""Source-backed tooltips through the table boundary, including the owner's portable pool.

Everything here runs against the shipped engine: the compiled actions a character really learns, the
table's own presentation rows, and the printed records the owner edits. Nothing in this file asks for a
retired plug-in framework: the status descriptions are the direct providers combat/status_text.py calls
(combat/ext/docket_walls.py, .../response_limits.py, .../resistance_bypass.py and the rest), and a
provider that raises surfaces to its caller instead of being swallowed by a dispatch table that no longer
exists (combat/ext/__init__.py is a docstring; the hook framework was removed by HOOKCUT5A).
"""
import json
import os
import subprocess
import zipfile
from pathlib import Path

import pytest

from combat.canonical import canonical_sha256
from combat.condition_text import all_conditions
from combat.factory_compiler import compile_character
from combat.gate5_service import CombatService, FACTORY_ACTOR_PREFIX
from combat.status_text import describe, duration_text, printed_excerpt
from combat.tabletop_service import TabletopService
from tests.synthetic_printed_rules_support import use_synthetic_printed_rules

ROOT = Path(__file__).resolve().parents[1]
SEER = FACTORY_ACTOR_PREFIX + "seer"
NIGHT_SIGHT = "tianxia.talent.stars.night_sight_meridian"  # 1 Qi, 1 hour, no Concentration
KARMIC_SIGHT = "tianxia.talent.karma.karmic_sight"  # 1 Qi, Concentration, up to 10 minutes
SHEET = {
    "identity": {"proficiency_bonus": 4, "cultivation_level": 10, "path": "Qi Cultivation", "key_ability": "CON"},
    "ability_scores_and_statistics": {
        "abilities": [{"ability": a, "score": 14, "modifier": 2} for a in ("STR", "DEX", "CON", "INT", "WIS", "CHA")],
        "primary_resource": {"name": "Qi", "maximum": 30}, "armor_class": {"base_value": 14}, "hit_points": {"maximum": 60},
        "speed": {"walking_ft": 30}, "technique_save_dc": 30, "technique_attack_bonus": 8,
    },
    "spheres_and_talents": {"sphere_record_ids": ["tianxia.sphere.ash"],
                            "learned_talent_record_ids": ["ASH_BASE_ASHFALL", "ASH_TAL_SOOT_IN_LUNGS"]},
}
DARK = ["DARK_BASE_DARKNESS", "TAL_DARK_MELD", "TAL_DARK_RAPID_MELD", "TAL_DARK_PERSISTENT_MELD"]


def _sheet(talents, spheres=None, **extra):
    return {**SHEET, "spheres_and_talents": {"sphere_record_ids": spheres or ["tianxia.sphere.dark"], "learned_talent_record_ids": talents}, **extra}


SEER_SHEET = _sheet([*DARK, NIGHT_SIGHT, KARMIC_SIGHT],
                    spheres=["tianxia.sphere.dark", "tianxia.sphere.stars", "tianxia.sphere.karma"])

# Synthetic printed wording for the records these tests read. Written for these tests, not the owner's rules text.
PRINTED_RULES = {
    "TAL_DARK_HIDE_IN_DARKNESS": "## Hide in Darkness - Meld\n\nSynthetic clause: the hidden creature stays hidden even while clearly visible, and a line-of-sight requirement applies.\n\n## Rapid Hide - Meld\n\nSynthetic clause: a 10 minutes duration applies to this other option.\n",
    NIGHT_SIGHT: "## Night-Sight Meridian\n\nStarlight opens a quiet meridian behind your eyes. You see normally through nonmagical darkness out to 60 feet. Dim Light does not impose Disadvantage on sight checks.\n\n## Dim Sight\n\nSynthetic other option.\n",
    KARMIC_SIGHT: "## Karmic Sight\n\nYou read oaths, contracts, curses, and Karmic Imprints left on a creature.\n",
    "tianxia.mortal.weapon.jian": "## Jian\n\nSynthetic weapon: the holder holds it in one hand.\n",
    "tianxia.mortal.focus.qi_focus_jade_orb": "## Qi Focus\n\nSynthetic focus: the holder holds it in one hand.\n",
    "tianxia.mortal.armor.shield": "## Shield\n\nSynthetic shield: carried, and equipped in a free hand.\n",
}


def _install(root, project, sheet):
    folder = root / "portable_characters" / project
    folder.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(folder / "current.zip", "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("Tianxia_Owner_Character_Sheet_v1.json", json.dumps(sheet))


def _rows(table, combat, mid):
    """Every presentation condition row, plus rows rebuilt from the events for statuses already consumed.

    Building the rows must not write to the fight: the state and the event log are hashed before and after.
    """
    engine = combat._load_session(mid).engine
    before = canonical_sha256(engine.state.model_dump(mode="json"))
    events = canonical_sha256([e.model_dump(mode="json") for e in engine.events])
    state = table.state(mid)
    assert canonical_sha256(engine.state.model_dump(mode="json")) == before
    assert canonical_sha256([e.model_dump(mode="json") for e in engine.events]) == events
    rows = [row for actor in state["presentation"]["actors"] for row in actor["conditions"]]
    actors, definitions = table._names_for(mid, engine)
    rules = all_conditions()
    for event in engine.events:
        if event.event_type != "CONDITION_APPLIED":
            continue
        event_row = {"condition_id": event.payload["condition_id"], "source_definition_id": event.source_definition_id,
                     "source_actor_id": event.actor_id, "expires_on": event.payload.get("expires_on")}
        event_row.update(describe(engine, engine.state.actors.get(event.target_ids[0]), event_row, {}, actors, definitions,
                                  condition_rules=rules, mark_readings=table.MARK_READINGS))
        rows.append(event_row)
    return rows


def _tooltip_table(tmp_path):
    """A real match whose loaded session is reused, so the test can inject statuses a saved fight still holds."""
    _install(tmp_path, "left", SHEET)
    combat = CombatService(ROOT, tmp_path)
    mid = combat.create_factory_match(project_ids=["left"], match_seed="P6-WORDING")["match_id"]
    session = combat._load_session(mid)
    table = TabletopService(combat, tmp_path)
    original = table._load_state_session
    table._load_state_session = lambda match_id: session if match_id == mid else original(match_id)
    return table, mid, session.engine


def assert_specific_status(row, *, require_rule=True):
    if require_rule:
        assert row["rule_text"]
    assert "No automatic effect; see its source" not in row["detail"]
    assert row["duration"] and row["applied_by"] and row["source_ability"]


def test_prefight_tooltip_uses_the_selected_printed_option_at_the_table_and_after_reload(tmp_path, monkeypatch):
    use_synthetic_printed_rules(tmp_path, monkeypatch, PRINTED_RULES)
    bundle = compile_character(SEER_SHEET, actor_id=SEER)
    named = {option["name"]: option["action_id"] for option in bundle["prefight"]["options"]}
    picks = [named["Night-Sight Meridian"], named["Karmic Sight"]]
    _install(tmp_path, "seer", SEER_SHEET)
    combat = CombatService(ROOT, tmp_path)
    mid = combat.create_factory_match(project_ids=["seer"], prefight={SEER: picks}, match_seed="P6-SEER")["match_id"]
    table = TabletopService(combat, tmp_path)
    rows = _rows(table, combat, mid)
    sight = next(row for row in rows if row["condition_id"] == "condition:typed.sense")
    assert sight["display_name"] == "Darkvision 60 ft"
    assert "see normally through nonmagical darkness out to 60 feet" in sight["rule_text"]
    assert "Dim Light does not impose Disadvantage" in sight["rule_text"]
    assert sight["source_ability"] == "Night-Sight Meridian"
    assert sight["duration"].startswith("1 hour; until the start") and "round 601" in sight["duration"]
    assert "Applied by" in sight["detail"] and "Night-Sight Meridian" in sight["detail"]
    karma = next(row for row in rows if row["condition_id"] == "condition:typed.check_mode")
    assert karma["source_ability"] == "Karmic Sight"
    assert "oaths, contracts, curses" in karma["rule_text"]
    assert karma["duration"] == "while concentrating, up to 10 minutes"
    # The two cards are distinct records: neither borrows the other's printed option.
    assert "Karmic Imprints" not in sight["rule_text"] and "meridian behind your eyes" not in karma["rule_text"]
    # Execute the actual BroadcastChannel message builder and sheet renderer:
    # matching JS source strings alone cannot prove the element has a tooltip.
    rendered = subprocess.run(
        ["node", "--test", str(ROOT / "tests/sheet_status_tooltips_dom.test.mjs")],
        env={**os.environ, "P6_TOOLTIP_ROWS": json.dumps([sight, karma])},
        capture_output=True, text=True,
    )
    assert rendered.returncode == 0, rendered.stdout + rendered.stderr
    # The same detail is shipped by conditionText to both map hover and actorMessage.
    js = (ROOT / "static/tabletop/tabletop.js").read_text()
    assert "if (row?.detail) return row.detail" in js
    assert js.count("text: conditionText(row)") >= 2
    combat.local_step(mid)  # normal table commit
    resumed = CombatService(ROOT, tmp_path)
    reloaded = _rows(TabletopService(resumed, tmp_path), resumed, mid)
    for row in (sight, karma):
        assert next(item for item in reloaded if item["condition_id"] == row["condition_id"])["detail"] == row["detail"]


def test_a_printed_option_rule_is_scoped_by_its_heading(monkeypatch, tmp_path):
    # The printed record holds a header block and several options; the card takes the one it names.
    use_synthetic_printed_rules(tmp_path, monkeypatch, PRINTED_RULES)
    text = printed_excerpt("TAL_DARK_HIDE_IN_DARKNESS", "Meld: Hide in Darkness")
    assert "even while clearly visible" in text and "line-of-sight requirement" in text
    assert "10 minutes" not in text
    night = printed_excerpt(NIGHT_SIGHT, "Night-Sight Meridian")
    assert "Starlight opens a quiet meridian behind your eyes" in night
    assert "Karmic Imprints" not in night


def test_a_failing_presentation_provider_surfaces_without_writing_fight_events(tmp_path, monkeypatch):
    from combat.ext import response_limits

    _install(tmp_path, "left", SHEET)
    combat = CombatService(ROOT, tmp_path)
    mid = combat.create_factory_match(project_ids=["left"], match_seed="P6-BROKEN-DESCRIPTOR")["match_id"]
    _rows(TabletopService(combat, tmp_path), combat, mid)  # load the ordinary providers first
    engine = combat._load_session(mid).engine
    before = canonical_sha256(engine.state.model_dump(mode="json"))
    events = canonical_sha256([e.model_dump(mode="json") for e in engine.events])

    def broken(*_args, **_kwargs):
        raise ValueError("deliberately broken presentation provider")

    # combat/status_text.describe() calls each provider directly now that the hook
    # framework is gone, so a broken descriptor reaches its caller instead of a
    # dispatch table. Reading statuses still cannot write to the fight.
    monkeypatch.setattr(response_limits, "tracker_status_description", broken)
    with pytest.raises(ValueError, match="deliberately broken presentation provider"):
        TabletopService(combat, tmp_path).state(mid)
    assert canonical_sha256(engine.state.model_dump(mode="json")) == before
    assert canonical_sha256([e.model_dump(mode="json") for e in engine.events]) == events


@pytest.mark.parametrize("expiry, expected", [
    ("START_OF_SOURCE_NEXT_TURN", "until the start of Mei's next turn"),
    ("START_OF_TARGET_NEXT_TURN", "until the start of Bo's next turn"),
    ("END_OF_HOLDER_NEXT_TURN", "until the end of Bo's next turn"),
    ("STAND_UP", "until it stands up"),
    ("UNTIL_REMOVED", "until removed"),
])
def test_expiry_in_words(expiry, expected):
    assert duration_text(expiry, {}, {}, "Mei", "Bo", {}, None) == expected


def test_concentration_and_minutes_are_explained():
    assert duration_text("CONCENTRATION_END", {}, {"duration": {"kind": "minutes", "amount": 1}},
                         "Mei", "Bo", {}, None) == "while concentrating, up to 1 minute"


def test_instance_rule_overrides_the_condition_category():
    from types import SimpleNamespace

    actor = SimpleNamespace(entity_id="bo", turns_started=3)
    engine = SimpleNamespace(action_catalog={}, state=SimpleNamespace(actors={"bo": actor}))
    row = {"condition_id": "condition:typed.concentration_mode", "expires_on": "END_OF_TURN_AT:bo:4"}
    text = describe(engine, actor, row, {"rule": {"concentration_mode": "DISADVANTAGE", "next": True}},
                    {"bo": "Bo"}, {}, condition_rules=all_conditions())
    assert "Disadvantage on Concentration saving throws" in text["rule_text"]
    assert "used up by the next applicable roll" in text["rule_text"]
    assert text["duration"] == "until the end of Bo's next turn"


def test_suppressed_benefit_status_does_not_describe_its_stored_rule_as_active():
    from types import SimpleNamespace

    actor = SimpleNamespace(entity_id="bo", turns_started=3)
    engine = SimpleNamespace(action_catalog={}, state=SimpleNamespace(actors={"bo": actor}))
    row = {"condition_id": "condition:typed.suppressed.d20_floor", "display_name": "Complete Mandala Auspice",
           "expires_on": "UNTIL_REMOVED"}
    text = describe(engine, actor, row,
                    {"label": "Complete Mandala Auspice", "reading": "A low d20 roll counts as a 10.",
                     "rule": {"d20_floor": {"floor": 10}}},
                    {"bo": "Bo"}, {}, condition_rules=all_conditions())
    assert text["display_name"] == "Suppressed: Complete Mandala Auspice"
    assert text["rule_text"] == "This effect is temporarily suppressed and provides no benefit."
    assert "counts as a 10" not in text["detail"]
    assert "restores it when the suppression expires" in text["detail"]


def test_exhaustion_names_the_source_ability_owner_even_when_the_marker_is_filed_under_its_holder():
    from types import SimpleNamespace

    source = "action:test.exhaust"
    engine = SimpleNamespace(action_catalog={source: SimpleNamespace(owner_id="mei", parameters={})},
        state=SimpleNamespace(actors={"mei": SimpleNamespace(display_name="Mei"), "bo": SimpleNamespace(display_name="Bo")}))
    row = {"condition_id": "condition:typed.exhaustion", "source_definition_id": source,
           "source_actor_id": "bo", "expires_on": "UNTIL_REMOVED"}
    text = describe(engine, SimpleNamespace(entity_id="bo"), row, {"level": 2}, {"mei": "Mei", "bo": "Bo"}, {source: "Darklands Cry"})
    assert text["applied_by"] == "Mei"
    assert "Exhaustion level 2" in text["rule_text"] and "from Darklands Cry" in text["detail"]


def test_terrain_tooltip_has_rule_provenance_and_lifetime_and_resources_do_not_share_the_fallback(tmp_path):
    _install(tmp_path, "left", SHEET)
    combat = CombatService(ROOT, tmp_path)
    document = combat.tabletop_maps.save({"display_name": "P6 ground", "width_squares": 18, "height_squares": 12,
                                         "materials": [{"material": "terrain:bamboo thicket", "cells": [[3, 3], [3, 4], [4, 4]]}]})
    mid = combat.create_factory_match(project_ids=["left"], arena_id=f"battlefield:map.{document['map_id']}",
                                      match_seed="P6-GROUND")["match_id"]
    state = TabletopService(combat, tmp_path).state(mid)
    zones = state["presentation"].get("zones") or []
    assert zones
    for row in zones:
        assert row["rule_text"] and row["detail"] and row["duration"]
    js = (ROOT / "static/tabletop/zones.js").read_text()
    assert "if (zone?.detail) lines.push(zone.detail)" in js
    for path in ["static/tabletop/tabletop.js", "static/tabletop/sheet.js"]:
        assert "No automatic effect; see its source" not in (ROOT / path).read_text()


@pytest.mark.parametrize("owner_turn, expected_turn", [(3, "next turn"), (4, "current turn")])
def test_zone_table_tooltip_anchors_expiry_to_owner_not_current_actor(tmp_path, owner_turn, expected_turn):
    from combat.gate2_runtime_models import ZoneState
    from combat.ext.effect_durations import turn_ended

    table, mid, engine = _tooltip_table(tmp_path)
    owner = engine.state.actors[FACTORY_ACTOR_PREFIX + "left"]
    other = next(a for a in engine.state.actors.values() if a.entity_id != owner.entity_id)
    owner.turns_started = owner_turn
    other.turns_started = 9
    engine.state.current_actor_id = other.entity_id
    engine.state.zones["zone:test.deadline"] = ZoneState(
        zone_id="zone:test.deadline", source_definition_id="action:old.area", owner_id=owner.entity_id,
        center=owner.position, radius_cells=1, affected_cells=(owner.position,), concentration_link=False,
        created_round=engine.state.round_number,
        trigger_profile={"kind": "TYPED", "name": "Protective area", "end_after_owner_turn": 4})
    row = next(z for z in table.state(mid)["presentation"]["zones"] if z["zone_id"] == "zone:test.deadline")
    assert row["duration"] == f"until the end of {owner.display_name}'s {expected_turn}"
    assert f"Lasts {row['duration']}." in row["detail"]
    turn_ended(engine, other)
    assert engine.state.zones["zone:test.deadline"].active
    owner.turns_started = 4
    turn_ended(engine, owner)
    assert not engine.state.zones["zone:test.deadline"].active


def test_old_status_table_tooltips_have_player_readings_and_no_internal_sources(tmp_path):
    table, mid, engine = _tooltip_table(tmp_path)
    actor = engine.state.actors[FACTORY_ACTOR_PREFIX + "left"]
    for cid in ("bound_hand", "cannot_teleport"):
        engine._apply_condition(actor, "condition:typed." + cid, "action:typed.old.internal_id", actor.entity_id,
                                expires_on="UNTIL_REMOVED")
    rows = {r["condition_id"]: r for a in table.state(mid)["presentation"]["actors"] for r in a["conditions"]}
    hand = rows["condition:typed.bound_hand"]
    seal = rows["condition:typed.cannot_teleport"]
    assert "until the creature escapes" in hand["rule_text"]
    assert "applies Disadvantage to all of that creature's attack rolls" in hand["rule_text"]
    assert "blocks its own self-teleport abilities" in seal["rule_text"]
    assert "GM handles the printed restrictions on portals, extradimensional storage, pocket spaces" in seal["rule_text"]
    for row in (hand, seal):
        assert row["source_ability"] == "Source ability unavailable in this saved fight"
        for internal in ("combat/", "worker", "w2-support", "2026-09-28", "action:typed", "internal_id", "_rule"):
            assert internal not in row["detail"]


@pytest.mark.parametrize("reading, expected", [
    ("Disadvantage on attacks using the bound hand (the table applies it to all attack rolls); combat/ext/thread_lines.py.",
     "Disadvantage on attacks using the bound hand (the table applies it to all attack rolls)."),
    ("Dimensional Seal (Space, worker w2-support 2026-09-28): blocks self-teleport abilities (combat/typed_executor.py block_movement).",
     "Dimensional Seal (Space): blocks self-teleport abilities."),
])
def test_saved_readings_strip_annotations_but_keep_mechanical_limits_at_table(tmp_path, reading, expected):
    table, mid, engine = _tooltip_table(tmp_path)
    actor = engine.state.actors[FACTORY_ACTOR_PREFIX + "left"]
    engine._apply_condition(actor, "condition:typed.old_saved_status", "action:old.unknown", actor.entity_id,
                            expires_on="UNTIL_REMOVED", data={"reading": reading})
    row = next(r for a in table.state(mid)["presentation"]["actors"] for r in a["conditions"]
               if r["condition_id"] == "condition:typed.old_saved_status")
    assert row["rule_text"] == expected
    assert expected in row["detail"]
    assert "combat/" not in row["detail"] and "worker" not in row["detail"] and "action:old" not in row["detail"]


def test_equipment_and_death_statuses_have_specific_table_rules(tmp_path, monkeypatch):
    use_synthetic_printed_rules(tmp_path, monkeypatch, PRINTED_RULES)
    from factory_authoring.starting_kits import item_definition
    from tests.h1_support import sheet

    W = "tianxia.mortal.weapon."
    SHIELD = "tianxia.mortal.armor.shield"

    def owner(items):
        return sheet([], cl=18, score=30, kit={"starting_kit": {"items": [
            {"item_id": key, "name": item_definition(key)["name"], "quantity": 1} for key in items]}})

    # Starting loadouts create a held focus and a carried shield in real matches.
    for project, items, expected in (
        ("focus", [W + "jian", "tianxia.mortal.focus.qi_focus_jade_orb"], "held_object"),
        ("shield", [W + "qiang", SHIELD], "shield_equipped"),
    ):
        root = tmp_path / project
        root.mkdir()
        _install(root, project, owner(items))
        combat = CombatService(ROOT, root)
        mid = combat.create_factory_match(project_ids=[project], match_seed="P6-" + project)["match_id"]
        rows = _rows(TabletopService(combat, root), combat, mid)
        row = next(r for r in rows if r["condition_id"] == "condition:typed." + expected)
        assert_specific_status(row)
        # The owner's condition prose is scrambled in the public export, so read the
        # expected words from the same condition entry the table builds the row from.
        reading = all_conditions()[expected]["reading"].split(".")[0]
        assert reading.strip()
        assert reading in row["rule_text"]

    table, mid, engine = _tooltip_table(tmp_path)
    actor = engine.state.actors[FACTORY_ACTOR_PREFIX + "left"]
    # These producers need specialized feature setups; retain their actual instance data.
    sources = {
        "body_scene": ("system:body_modes_scene_resources", {"source": "body:test", "scene_id": "match:test",
                                                             "source_cl": 1, "label": "Body scene"}),
        "blacksmith_current_item": ("action:typed.blacksmith.current_item.equipment",
                                    {"owner": actor.entity_id, "key": "hammer", "kind": "tool",
                                     "label": "Current workpiece: hammer"}),
        "treasure_armor_element_choice": (
            "tianxia.treasure.armor_enhancement.sovereign_resistance_matrix",
            {"feature_id": "tianxia.treasure.armor_enhancement.sovereign_resistance_matrix",
             "item_key": "armor", "damage_types": ["fire", "cold"]}),
    }
    for name, (source, data) in sources.items():
        engine._apply_condition(actor, "condition:typed." + name, source, actor.entity_id,
                                expires_on="UNTIL_REMOVED", data=data)
    engine._commit_damage(actor, actor.maximum_hp * 3, "FORCE", "system:damage", actor.entity_id, None, reaction_depth=0)
    rows = _rows(table, table.combat, mid)
    for name in ("body_scene", "blacksmith_current_item", "treasure_armor_element_choice", "death_finalized"):
        row = next(r for r in rows if r["condition_id"] == "condition:typed." + name)
        assert_specific_status(row)
        # Each of these snippets ("scene", "workpiece", "damage types", "died") is the
        # condition's own prose, which the public export scrambles: read it from the
        # same condition entry the table builds the row from.
        reading = all_conditions()[name]["reading"].split(".")[0]
        assert reading.strip()
        assert reading in row["rule_text"]


def test_weapon_readiness_descriptions_survive_table_commit_reload_and_event_projection(tmp_path):
    from tests.hunt51_grapple_support import fight, on_turn, verify_reloaded

    W = "tianxia.mortal.weapon."

    user, service, table, mid, ids = fight(tmp_path, "p6-readiness", equipment=(W + "dao",))
    foe = ids[0]
    on_turn(table, mid, foe)
    for held, verb in ((False, "stows"), (True, "draws")):
        state = table.state(mid)
        engine = service._load_session(mid).engine
        candidate = next(candidate for candidate in engine.legal_candidates()
                         if candidate.actor_id == foe
                         and (action := engine.action_catalog.get(candidate.source_definition_id)) is not None
                         and (grip := action.parameters.get("equipment_grip"))
                         and grip["held"] == held)
        result = table.act(mid, candidate.candidate_id, candidate.decision_id,
                           candidate.state_version, state["last_sequence"])
        assert result["status"] == "COMMITTED"
        verify_reloaded(user, service, mid)
        reloaded = CombatService(ROOT, user)
        session = reloaded._load_session(mid)
        engine = session.engine
        assert session.verify()["status"] == "PASS"
        rows = _rows(TabletopService(reloaded, user), reloaded, mid)
        assert not any(row.get("condition_id") == "condition:typed.equipment_grip" for row in rows)
        assert engine.state.actors[foe].equipment_readiness[grip["weapon"]] == int(held)
        changes = [e for e in engine.events if e.event_type == "EQUIPMENT_READINESS_SET"
                   and e.source_definition_id == candidate.source_definition_id]
        assert len(changes) == 1
        assert f" {verb} " in changes[0].payload["log"]
