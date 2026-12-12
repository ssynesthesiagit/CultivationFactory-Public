"""Spark-Instrument Method at the table: the uncharged Flash variant applies no spark."""

import json
import zipfile

from combat.factory_compiler import compile_character
from combat.gate5_service import CombatService, FACTORY_ACTOR_PREFIX
from combat.tabletop_service import TabletopService
from tests.h1_support import ROOT, sheet

CASTER = FACTORY_ACTOR_PREFIX + "l21-caster"
OTHER = FACTORY_ACTOR_PREFIX + "l21-other"
LISTENER = FACTORY_ACTOR_PREFIX + "l21-listener"
TARGET = FACTORY_ACTOR_PREFIX + "l21-target"
HIDERS = [FACTORY_ACTOR_PREFIX + f"l21-hidden-{i}" for i in range(3)]
SPARK = "TAL_LIGHTNING_SPARK_INSTRUMENT_METHOD"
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
    _act(table, mid, _candidate(table, mid, "Lightning Lash: Flash + Spark-Instrument Method", TARGET))
    _combat, _table, engine = _reload(tmp_path, mid)
    assert not _sparks(engine)
