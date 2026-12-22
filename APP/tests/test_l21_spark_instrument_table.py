"""Spark-Instrument Method at the table: the uncharged Flash variant applies no spark."""

import json
import zipfile

from combat.factory_compiler import compile_character
from combat.gate5_service import CombatService, FACTORY_ACTOR_PREFIX
from combat.tabletop_service import TabletopService
from tests.h1_support import ROOT, sheet
from tests.r1i_service_support import FOE, candidate, fixture

CASTER = FACTORY_ACTOR_PREFIX + "l21-caster"
OTHER = FACTORY_ACTOR_PREFIX + "l21-other"
LISTENER = FACTORY_ACTOR_PREFIX + "l21-listener"
TARGET = FACTORY_ACTOR_PREFIX + "l21-target"
HIDERS = [FACTORY_ACTOR_PREFIX + f"l21-hidden-{i}" for i in range(3)]
SPARK = "tianxia.talent.lightning.spark_lattice_preservation_spark_instrument_method"
LASH = "TAL_LIGHTNING_LIGHTNING_LASH"


def _fixture(tmp_path):
    # A hidden enemy stands behind the arena's northwest pillars. High Stealth
    # guarantees Hide succeeds and ordinary Search cannot reveal it, so the
    # caster's turn is reached through real Hide and End Turn commits.
    ids = [*HIDERS[:1], CASTER, OTHER, LISTENER, TARGET]
    positions = {CASTER: {"x": 3, "y": 3}, OTHER: {"x": 3, "y": 4},
                 LISTENER: {"x": 5, "y": 4}, TARGET: {"x": 5, "y": 3},
                 **{aid: {"x": 8 + i // 2, "y": 3 + i % 2} for i, aid in enumerate(HIDERS)}}
    bonuses = {CASTER: 60, OTHER: 40, LISTENER: 20, TARGET: -40,
               **{aid: 200 + i * 30 for i, aid in enumerate(HIDERS)}}
    bundles = []
    for aid in ids:
        talents = [LASH, SPARK] if aid in (CASTER, OTHER) else []
        doc = sheet(talents, cl=17, dc=50)
        doc["identity"]["display_name"] = aid.removeprefix(FACTORY_ACTOR_PREFIX).removeprefix("l21-").title()
        stats = doc["ability_scores_and_statistics"]
        stats["initiative"] = {"bonus": bonuses[aid]}
        stats["hit_points"]["maximum"] = 500
        stats["technique_attack_bonus"] = 100
        stats["skills"] = [{"skill": "Stealth", "bonus": 50}, {"skill": "Perception", "bonus": 0}]
        folder = tmp_path / "portable_characters" / aid.removeprefix(FACTORY_ACTOR_PREFIX)
        folder.mkdir(parents=True)
        with zipfile.ZipFile(folder / "current.zip", "w") as archive:
            archive.writestr("Tianxia_Owner_Character_Sheet_v1.json", json.dumps(doc))
        bundles.append(compile_character(doc, actor_id=aid, reaction_plan={"ask": True}))
    combat = CombatService(ROOT, tmp_path)
    table = TabletopService(combat, tmp_path)
    mid = combat._finish_factory_match(
        bundles, ids, {aid: "team:b" if aid in (LISTENER, TARGET) else "team:a" for aid in ids},
        {aid: positions[aid] for aid in ids}, combat.factory_arenas(include_retired=True)["battlefield:factory_pillar_arena"],
        ids, [], control_modes={aid: "MANUAL" for aid in ids}, match_seed="SOL21-SPARK",
        display_name="Spark table regression", maximum_rounds=10)["match_id"]
    for aid in reversed(HIDERS[:1]):
        assert table.state(mid)["menu"]["actor_id"] == aid
        _act(table, mid, _candidate(table, mid, "Hide"))
        _end(table, mid)
    assert table.state(mid)["menu"]["actor_id"] == CASTER
    return combat, table, mid


def _candidate(table, mid, label, target=None):
    return next(option["candidate_id"] for group in table.state(mid)["menu"]["actions"]
                if group["label"] == label for option in group["options"]
                if target is None or target in option.get("target_ids", []))


def _act(table, mid, cid):
    answers = []
    for _ in range(16):
        menu = table.state(mid)["menu"]
        result = table.act(mid, cid, menu["decision_id"], menu["state_version"], 0, answers)
        if result["status"] == "COMMITTED":
            return result
        assert result["status"] == "REACTION_REQUIRED", result
        prompt = result["reaction"]
        answers.append({**prompt["context"], "selection": "DECLINE"})
    raise AssertionError("too many prompts")


def _end(table, mid):
    _act(table, mid, table.state(mid)["menu"]["end_turn"])


def _reload(tmp_path, mid):
    combat = CombatService(ROOT, tmp_path)
    session = combat._load_session(mid)
    assert session.mechanical.replay()["status"] == "PASS"
    return combat, TabletopService(combat, tmp_path), session.engine


def _sparks(engine):
    return sorted((condition for condition in engine.state.actors[LISTENER].conditions.values()
                   if (condition.data or {}).get("spark_instrument")), key=lambda c: c.applied_sequence)


def test_spark_uncharged_flash_has_no_penalty(tmp_path):
    _combat, table, mid = _fixture(tmp_path)
    _act(table, mid, _candidate(table, mid, "Lightning Lash: Flash + Spark Lattice Preservation & Spark-Instrument Method", TARGET))
    _combat, _table, engine = _reload(tmp_path, mid)
    assert not _sparks(engine)


def test_charged_needle_does_not_ride_lightning_lash_after_table_reload(tmp_path):
    combat, table, match_id, _send, commit = fixture(
        tmp_path, ["TAL_LIGHTNING_LIGHTNING_LASH", "tianxia.talent.lightning.crackling_arrow_charged_needle_0_cp_or_1_charge#charged_needle"], seed="L21-NEEDLE")
    commit(candidate(table, match_id, "Lightning Lash: Flash", FOE))
    loaded = CombatService(ROOT, tmp_path)._load_session(match_id)
    assert loaded.mechanical.replay()["status"] == "PASS"
    assert not any(e.source_definition_id.endswith("CHARGED_NEEDLE") for e in loaded.engine.events)
    lash_events = [e.event_type for e in loaded.engine.events if "Lightning Lash" in e.source_definition_id]
    assert "SAVE_ROLLED" not in lash_events
    assert all(c.condition_id != "condition:no_cp_regain" for actor in loaded.engine.state.actors.values()
               for c in actor.conditions.values())


def test_flash_advantage_is_applied_once_after_table_reload(tmp_path):
    combat, table, match_id, _send, commit = fixture(
        tmp_path, ["TAL_LIGHTNING_LIGHTNING_LASH", "tianxia.talent.lightning.flash_reveal_bonus_action_0_cp"], seed="L21-FLASH")
    commit(candidate(table, match_id, "Lightning Lash: Flash", FOE))
    loaded = CombatService(ROOT, tmp_path)._load_session(match_id)
    assert loaded.mechanical.replay()["status"] == "PASS"
    modifiers = [e for e in loaded.engine.events if e.event_type == "MODIFIER_APPLIED" and FOE in e.target_ids
                 and e.payload.get("target_field") == "incoming_attack_mode" and e.payload.get("value") == "ADVANTAGE"]
    assert not modifiers  # neither Lightning Lash nor Flash Reveal prints Advantage
