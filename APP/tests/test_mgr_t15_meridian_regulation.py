"""Meridian Regulation through native portable import, table intents and cold replay.

The initial sheets are deterministic source-backed combat starting fixtures, not
seeded afflictions or successful treatment receipts. Every impairment below is
produced by committing its printed source action. These fixtures do not certify
the complete character-creation UI/export pipeline.
"""
import json
import zipfile
from hashlib import sha256
from pathlib import Path

import pytest

from combat.gate5_service import CombatService
from combat.tabletop_service import TabletopService
from combat.tabletop import ButtonStore
from tests.h1_support import sheet

ROOT = Path(__file__).resolve().parents[1]
MERIDIAN = "tianxia.path.qi_cultivation.feature.meridian_regulation"
LUNG = "TAL_AIR_EMPTY_LUNG_EDICT"
SLOW = "TAL_ALCHEMY_BINDING_DREGS"
OWNER, TARGET, SOURCE = ("actor:factory.00000000-0000-0000-0000-00000000000" + s for s in ("1", "2", "3"))
# Literal declarations make runtime rule inputs visible to the safe exporter.
RUNTIME_INPUTS = ("authority/typed_mechanics/rules_text.json",
                  "authority/Tianxia_Typed_Mechanics_Authority_R1.json",
                  "combat/rules/affliction_sources.json")


def fixture(tmp_path, source, *, con=14, strength=14, seed="MGR-MERIDIAN", owner_cl=2, owns=True,
            extra_sources=(), source_at=(5, 6)):
    prerequisite_ids = (["TAL_AIR_BREATH_STEALING_PALM", "TAL_AIR_BREATHLESS_CHAMBER"] if source == LUNG else [])
    if source == "TAL_IRON_FIST_NINE_BELL_MERIDIAN_PALM":
        prerequisite_ids = ["TAL_IRON_FIST_MERIDIAN_SEALING_PALM", "TAL_IRON_FIST_MERIDIAN_LOCK"]
    # The actual Qi profile chooses Intelligence or Charisma (not h1's generic
    # Constitution default), and has a minimum pool of twice its own Path CL.
    docs = [sheet([MERIDIAN] if owns else [], cl=owner_cl, key="INT", name="Regulator"),
            sheet([], cl=15, key="INT", name="Patient"),
            sheet([*prerequisite_ids, source, *extra_sources], cl=15, key="INT", dc=12, name="Afflictor")]
    for aid, doc, dex in zip((OWNER, TARGET, SOURCE), docs, (18, 8, 20)):
        cl = owner_cl if aid == OWNER else 15
        pb = 2 if cl < 5 else 3 if cl < 10 else 4 if cl < 15 else 5
        doc["identity"]["proficiency_bonus"] = pb
        for ability in doc["ability_scores_and_statistics"]["abilities"]:
            score = dex if ability["ability"] == "DEX" else (
                8 if aid == SOURCE and ability["ability"] == "INT" else
                con if aid == TARGET and ability["ability"] == "CON" else
                strength if aid == TARGET and ability["ability"] == "STR" else ability["score"])
            ability.update(score=score, modifier=(score - 10) // 2)
        key_modifier = -1 if aid == SOURCE else 2
        stats = doc["ability_scores_and_statistics"]
        stats["primary_resource"]["maximum"] = max(2 * cl, cl * key_modifier)
        stats["technique_save_dc"] = 8 + pb + key_modifier
        stats["technique_attack_bonus"] = pb + key_modifier
        folder = tmp_path / "portable_characters" / aid.removeprefix("actor:factory.")
        folder.mkdir(parents=True)
        with zipfile.ZipFile(folder / "current.zip", "w") as archive:
            archive.writestr("Tianxia_Owner_Character_Sheet_v1.json", json.dumps(doc))
    combat = CombatService(ROOT, tmp_path)
    buttons = ButtonStore(tmp_path / "tabletop_buttons")
    for aid in (OWNER, TARGET, SOURCE):
        buttons.save_reactions(aid.removeprefix("actor:factory."), {"mode": "ask"}, set())
    combat.tabletop_maps.save({"map_id": "meridian-yard", "display_name": "Meridian Yard",
        "width_squares": 10, "height_squares": 10,
        "starts": {"team1": [[3, 6], [4, 6]], "team2": [list(source_at)]}})
    mid = combat.create_factory_match(project_ids=[aid.removeprefix("actor:factory.") for aid in (OWNER, TARGET)],
        opponent_actor_ids=[SOURCE], control_modes={aid: "MANUAL" for aid in (OWNER, TARGET, SOURCE)},
        arena_id="battlefield:map.meridian-yard", match_seed=seed, maximum_rounds=20)["match_id"]
    return combat, TabletopService(combat, tmp_path), mid


def cold(tmp_path, mid):
    session = CombatService(ROOT, tmp_path)._load_session(mid)
    assert session.verify()["status"] == "PASS"
    assert session.mechanical.replay()["status"] == "PASS"
    return session.engine


def act(table, mid, cid, choose=None):
    menu = table.state(mid)["menu"]
    answers, prompts = [], []
    for _ in range(24):
        reply = table.act(mid, cid, menu["decision_id"], menu["state_version"], 0, answers)
        if reply["status"] != "REACTION_REQUIRED":
            assert reply["status"] == "COMMITTED", reply
            return prompts
        prompt = reply["reaction"]
        prompts.append(prompt)
        options = (prompt.get("choice") or {}).get("options") or []
        selected = choose(prompt, options) if choose else (
            [o["id"] for o in options[:max(1, (prompt.get("choice") or {}).get("minimum", 1))]] if options else None)
        answers.append({**prompt["context"], "selection": "USE" if selected else "DECLINE",
                        "option_ids": selected if isinstance(selected, list) else [selected] if selected else []})
    raise AssertionError("unresolved native choices")


def turn(table, mid, aid):
    for _ in range(8):
        menu = table.state(mid)["menu"]
        if menu["actor_id"] == aid:
            return
        act(table, mid, menu["end_turn"])
    raise AssertionError("missing turn")


def test_controlling_source_hash():
    rules = json.loads((ROOT / RUNTIME_INPUTS[0]).read_text())
    assert sha256(rules[MERIDIAN].encode()).hexdigest() == (
        "0fcbfd9b041418c40913be6da6a819a9cac917794c35909b06018c7ed750a092")


@pytest.mark.parametrize("cl,owns,offered", [(1, True, False), (2, False, False), (2, True, True)])
def test_native_import_requires_owned_record_and_cl2(tmp_path, cl, owns, offered):
    combat, table, mid = fixture(tmp_path, SLOW, owner_cl=cl, owns=owns)
    turn(table, mid, OWNER)
    engine = cold(tmp_path, mid)
    rows = [c for c in engine.legal_candidates()
            if engine.action_catalog.get(c.source_definition_id) is not None
            and engine.action_catalog[c.source_definition_id].display_name == "Meridian Regulation"]
    assert bool(rows) is offered
    if offered:
        assert any(TARGET in c.target_ids for c in rows), "an adjacent creature is outside actual Touch"
        assert not any(SOURCE in c.target_ids for c in rows), "a creature ten feet away is inside Touch"


def test_native_touch_includes_self_ally_and_foe(tmp_path):
    combat, table, mid = fixture(tmp_path, SLOW, source_at=(4, 5))
    turn(table, mid, OWNER)
    engine = cold(tmp_path, mid)
    targets = {target for c in engine.legal_candidates()
               if engine.action_catalog.get(c.source_definition_id) is not None
               and engine.action_catalog[c.source_definition_id].display_name == "Meridian Regulation"
               for target in c.target_ids}
    assert {OWNER, TARGET, SOURCE} <= targets


