"""Owned Ink base actions through real portable characters and cold table saves."""
import hashlib
import json

import pytest

from combat.gate5_service import CombatService
from tests.h1_support import ROOT
from tests.r1i_service_support import fixture, candidate, force_ai_candidate, OWNER, FOE, SECOND
from tests.test_r1i_round3 import resolve, reload

LASH = "INK_BASE_INK_LASH"
MARK = "INK_BASE_PRESS_MARK"


def test_exact_controlling_sources():
    text = json.loads((ROOT / "authority/typed_mechanics/rules_text.json").read_text())
    for mid, digest in {
        MARK: "9fd6868f0da3b4350f74766d3115733a199171096ff35889a2004d4063e01212",
        LASH: "815dcb924de33a678ede379f9b44d350b4e0adb298d0148484b7689c84682495",
    }.items():
        assert hashlib.sha256(text[mid].encode()).hexdigest() == digest


def test_lash_and_mark_are_native_sphere_grants_not_learned_talent_choices(tmp_path):
    import zipfile

    combat, table, mid, send, commit = fixture(tmp_path, ["tianxia.talent.ink.binding_script"], seed="INK-BASE-DELIVERY")
    archive = tmp_path / "portable_characters" / OWNER.removeprefix("actor:factory.") / "current.zip"
    with zipfile.ZipFile(archive) as source:
        doc = json.loads(source.read("Tianxia_Owner_Character_Sheet_v1.json"))
    learned = doc["spheres_and_talents"]["learned_talent_record_ids"]
    assert LASH not in learned and MARK not in learned
    engine = reload(tmp_path, mid)
    sources = {(a.parameters.get("typed") or {}).get("source") for a in engine.action_catalog.values() if a.owner_id == OWNER}
    assert {LASH, MARK} <= sources
    resolve(combat, mid, send, candidate(table, mid, "Ink Lash", FOE),
            {"choice:needle.ink_lash_damage": "PSYCHIC"})
    assert any(e.event_type == "DAMAGE_COMMITTED" and FOE in e.target_ids for e in reload(tmp_path, mid).events)


def map_objects(monkeypatch):
    original = CombatService.factory_arenas

    def arenas(service, *args, **kwargs):
        result = original(service, *args, **kwargs)
        arena = result["battlefield:factory_pillar_arena"]
        arena["map_objects"] = [
            {"id": 714, "kind": "crate", "x": 3, "y": 7,
             "ac": 1, "hp": 200, "unattended": True},
            {"id": 715, "kind": "crate", "x": 2, "y": 6,
             "ac": 1, "hp": 200, "unattended": False},
        ]
        return result

    monkeypatch.setattr(CombatService, "factory_arenas", arenas)






def test_lash_ai_declares_without_private_defense_choice(tmp_path):
    combat, table, mid, send, commit = fixture(tmp_path, [LASH], seed="INK-BASE-DELIVERY")
    cid = candidate(table, mid, "Ink Lash", FOE)
    force_ai_candidate(combat, mid, OWNER, cid)
    before, prompts = resolve(combat, mid, send, cid, {}, auto=True)
    assert not prompts
    engine = reload(tmp_path, mid)
    damage = next(e for e in engine.events if e.event_type == "DAMAGE_COMMITTED" and FOE in e.target_ids)
    assert "SLASHING" in str(damage.payload)




def test_lash_range_boundary_is_native_for_both_types(tmp_path):
    combat, table, mid, send, commit = fixture(tmp_path, [LASH], wide=True,
        positions={OWNER: {"x": 3, "y": 6}, FOE: {"x": 15, "y": 6}, SECOND: {"x": 16, "y": 6}})
    engine = reload(tmp_path, mid)
    targets = {tid for c in engine.legal_candidates() if c.display_name == "Ink Lash" for tid in c.target_ids}
    assert FOE in targets
    assert SECOND not in targets


