"""Nail save-result choices through transactional table previews and reload."""
import json
import zipfile

import pytest

from combat.factory_compiler import compile_character
from combat.flight import profile
from combat.gate5_service import CombatService, FACTORY_ACTOR_PREFIX
from combat.tabletop_service import TabletopService
from combat.typed_executor import condition_rules
from tests.h1_support import ROOT, sheet

BINDING = "tianxia.talent.thread.qi_thread_scripture_meridian_snares_silk_webs#binding_sleeve_method"

P, F, S = [FACTORY_ACTOR_PREFIX + "r4-" + name for name in ("player", "foe", "second")]

def fixture(tmp_path, mids, second=(), *, bow=False, miss=False, seed="R4-INTEGRATION", foe_mids=(), foe_score=14, foe_ac=None, configure=None):
    documents = [sheet(mids, cl=20, dc=50), sheet(foe_mids, cl=20, score=foe_score), sheet(second, cl=20, dc=50)]
    if foe_ac is not None:
        documents[1]["ability_scores_and_statistics"]["armor_class"]["base_value"] = foe_ac
    ids = [P, F, S] if second else [P, F]
    for document in documents:
        document["equipment"] = [{"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon.jian", "quantity": 1}]}}]
    if bow:
        for document in documents:
            document["equipment"] = [{"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon.gong_jian", "quantity": 1}]}}]
        for document in (documents[0], documents[2]):
            document["ability_scores_and_statistics"]["abilities"] = [
                {"ability": a, "score": 100, "modifier": 45} for a in ("STR", "DEX", "CON", "INT", "WIS", "CHA")]
    if miss:
        documents[1]["ability_scores_and_statistics"]["armor_class"]["base_value"] = 1000
    if BINDING in mids:
        documents[1]["ability_scores_and_statistics"]["abilities"] = [
            {"ability": a, "score": 500, "modifier": 245} for a in ("STR", "DEX", "CON", "INT", "WIS", "CHA")]
    bundles = []
    for aid, document in zip(ids, documents):
        document["identity"]["display_name"] = {P: "Rider Player", F: "Rider Foe", S: "Second Binder"}[aid]
        document["ability_scores_and_statistics"]["hit_points"]["maximum"] = 2000
        document["ability_scores_and_statistics"]["technique_attack_bonus"] = 100
        folder = tmp_path / "portable_characters" / aid.removeprefix(FACTORY_ACTOR_PREFIX)
        folder.mkdir(parents=True)
        with zipfile.ZipFile(folder / "current.zip", "w") as archive:
            archive.writestr("Tianxia_Owner_Character_Sheet_v1.json", json.dumps(document))
        bundles.append(compile_character(document, actor_id=aid, reaction_plan={"ask": True}))
    if configure is not None:
        configure(bundles)
    combat = CombatService(ROOT, tmp_path)
    table = TabletopService(combat, tmp_path)
    mid = combat._finish_factory_match(
        bundles, ids, {P: "team:a", F: "team:b", S: "team:a"},
        {P: {"x": 3, "y": 6}, F: {"x": 4 if second else 6, "y": 6}, S: {"x": 4, "y": 7}},
        combat.factory_arenas(include_retired=True)["battlefield:factory_pillar_arena"], [i for i in ids if i != F], [F],
        control_modes={i: "MANUAL" for i in ids}, match_seed=seed,
        display_name="R4 integration", maximum_rounds=10)["match_id"]
    return combat, table, mid

def send(table, mid, cid, answers=()):
    menu = table.state(mid)["menu"]
    return table.act(mid, cid, menu["decision_id"], menu["state_version"], 0, list(answers))

def auto_candidate(combat, mid, actor, cid):
    from tests.fixed_controller import force_primary

    force_primary(combat, mid, actor, cid)

def reach(table, mid, actor):
    for _ in range(8):
        menu = table.state(mid)["menu"]
        if menu["actor_id"] == actor:
            return
        assert send(table, mid, menu["end_turn"])["status"] == "COMMITTED"
    raise AssertionError("actor turn not reached")

def candidate(table, mid, name, target=None):
    options = [(g["label"], o) for g in table.state(mid)["menu"]["actions"] for o in g["options"]]
    found = [o["candidate_id"] for label, o in options
             if name in o.get("label", label) and not o.get("label", label).startswith("Choose ")
             and (target is None or target in o.get("target_ids", []))]
    assert found, [(label, o.get("label"), o.get("target_ids")) for label, o in options]
    return found[0]



NAIL = "tianxia.talent.metal.sovereign_metal_techniques#heaven_piercing_nail"
NAME = "Heaven-Piercing Nail"
FAIL = [
    ("Speed becomes 0", "speed_becomes"),
    ("Cannot teleport", "cannot_teleport"),
    ("Cannot take Reactions", "reaction_denied"),
    ("Cannot benefit from unsupported flight (GM)", None),
    ("Pinned to the ground (Restrained, Fly Speed 0, teleportation blocked until freed by a Strength save)", "restrained"),
]
SUCCESS = [("Speed reduced by 10 feet", None),
           ("Cannot take Opportunity Attacks", "no_opportunity_attacks")]


def preference_candidate(table, mid, label):
    name = "Choose Heaven-Piercing Nail: " + label
    return next(o["candidate_id"] for g in table.state(mid)["menu"]["actions"] for o in g["options"]
                if o.get("label", g["label"]) == name)


def fly_configure(bundles):
    # The foe must really fly before the pin, or "Fly Speed 0" is never tested (its Speed is 0 either way).
    bundles[1]["actor_template"].update(fly_speed_ft=30)


@pytest.mark.parametrize("success,label,slug", [(False, *row) for row in FAIL] + [(True, *row) for row in SUCCESS])
def test_nail_asks_after_actual_save_and_commits_only_selected_effect(tmp_path, success, label, slug):
    combat, table, mid = fixture(tmp_path, [NAIL], foe_ac=1,
                                 foe_score=500 if success else 14, seed="R4-NAIL",
                                 configure=fly_configure if slug == "restrained" else None)
    reach(table, mid, P)
    if slug == "restrained":
        engine = combat._load_session(mid).engine
        assert profile(engine, engine.state.actors[F]).speed_ft > 0, "the foe must fly before the pin"
    # Standing choices must not silently answer the player's later save choice.
    preference = preference_candidate(table, mid, "Cannot teleport")
    assert send(table, mid, preference)["status"] == "COMMITTED"
    cid = candidate(table, mid, NAME, F)
    before = combat._load_session(mid).engine.state.model_dump(mode="json")
    result = send(table, mid, cid)
    assert result["status"] == "REACTION_REQUIRED"
    prompt = result["reaction"]
    for text in (NAME, "Rider Foe", "successful Constitution save" if success else "failed Constitution save"):
        assert text in prompt["moment"]
    assert prompt["context"]["reactor_id"] == P
    assert prompt["choice"]["minimum"] == prompt["choice"]["maximum"] == 1
    assert not prompt["choice"]["allow_decline"]
    assert {o["id"] for o in prompt["choice"]["options"]} == {row[0] for row in (SUCCESS if success else FAIL)}
    assert combat._load_session(mid).engine.state.model_dump(mode="json") == before
    assert send(table, mid, cid)["reaction"] == prompt
    answer = {**prompt["context"], "selection": "USE", "option_ids": [label]}
    assert send(table, mid, cid, [answer])["status"] == "COMMITTED"
    loaded = CombatService(ROOT, tmp_path)._load_session(mid)
    actor, target = loaded.engine.state.actors[P], loaded.engine.state.actors[F]
    assert actor.resources["resource:core.qi"] == before["actors"][P]["resources"]["resource:core.qi"] - 8
    assert target.current_hp < before["actors"][F]["current_hp"]
    assert len([e for e in loaded.engine.events if e.event_type == "ATTACK_ROLLED"]) == 1
    assert len([e for e in loaded.engine.events if e.event_type == "SAVE_ROLLED"]) == 1
    expected = {f"condition:typed.{slug}"} if slug and slug != "speed_becomes" else set()
    if slug == "restrained":  # the pin is Restrained + teleport block + the Str save escape (GMTYPE1F1)
        expected = {"condition:typed.restrained", "condition:typed.cannot_teleport", "condition:typed.escape_option"}
    assert {c.condition_id for c in target.conditions.values()} == expected
    if slug == "restrained":
        # Bible (46_metal.md Heaven-Piercing Nail): pinned to the ground: Restrained,
        # Fly Speed 0, teleportation blocked until freed via an Action Strength save.
        held = [c for c in target.conditions.values() if c.condition_id == "condition:typed.restrained"]
        assert held and "action_escape" not in held[0].data, target.conditions
        escape = [c for c in target.conditions.values() if c.condition_id == "condition:typed.escape_option"]
        assert escape and escape[0].data["kind"] == "save" and escape[0].data["abilities"] == ["STR"], target.conditions
        assert profile(loaded.engine, target).speed_ft == 0, "Bible: Fly Speed 0 while pinned"
        assert any(r.get("no_teleport") for r in condition_rules(target)), "Bible: teleportation blocked while pinned"
    else:
        assert loaded.engine._effective_speed(target) == (0 if slug == "speed_becomes" else target.speed_ft - 10
                                                         if label == "Speed reduced by 10 feet" else target.speed_ft)
    lines = [e.payload.get("rider", "") for e in loaded.engine.events if e.event_type == "GM_RIDER"]
    assert any("unless supported by wings" in line for line in lines) == ("unsupported flight" in label)
    assert any("technique of the GM's choice" in line for line in lines) == ("GM-chosen" in label)
    assert loaded.mechanical.replay()["status"] == "PASS"
    reach(table, mid, F)
    reach(table, mid, P)
    target = CombatService(ROOT, tmp_path)._load_session(mid).engine.state.actors[F]
    if slug == "no_opportunity_attacks":
        assert not target.conditions
    elif slug:
        assert target.conditions or target.modifiers  # failure ends at source turn END, not START
    assert send(table, mid, table.state(mid)["menu"]["end_turn"])["status"] == "COMMITTED"
    loaded = CombatService(ROOT, tmp_path)._load_session(mid)
    foe = loaded.engine.state.actors[F]
    if slug == "restrained":
        # UNTIL_REMOVED: still pinned after the user's next turn ends; only the Action Str escape frees it.
        assert any(c.condition_id == "condition:typed.restrained" for c in foe.conditions.values()), foe.conditions
    else:
        assert not foe.conditions
        assert loaded.engine._effective_speed(foe) == target.speed_ft
    assert loaded.mechanical.replay()["status"] == "PASS"


@pytest.mark.parametrize("success,label,slug", [(False, "Cannot take Reactions", "reaction_denied"),
                                              (True, "Cannot take Opportunity Attacks", "no_opportunity_attacks")])
def test_ai_nail_resolves_automatically_using_standing_preference(tmp_path, success, label, slug):
    combat, table, mid = fixture(tmp_path, [NAIL], foe_ac=1,
                                 foe_score=500 if success else 14, seed="R4-NAIL")
    reach(table, mid, P)
    assert send(table, mid, preference_candidate(table, mid, label))["status"] == "COMMITTED"
    cid = candidate(table, mid, NAME, F)
    auto_candidate(combat, mid, P, cid)
    assert table.auto_step(mid, 0)["status"] == "COMMITTED"
    loaded = CombatService(ROOT, tmp_path)._load_session(mid)
    assert {c.condition_id for c in loaded.engine.state.actors[F].conditions.values()} == {f"condition:typed.{slug}"}
    assert loaded.mechanical.replay()["status"] == "PASS"


def test_nail_miss_does_not_ask_for_save_rider_or_log_gm_options(tmp_path):
    combat, table, mid = fixture(tmp_path, [NAIL], miss=True, seed="R4-NAIL")
    reach(table, mid, P)
    assert send(table, mid, candidate(table, mid, NAME, F))["status"] == "COMMITTED"
    loaded = CombatService(ROOT, tmp_path)._load_session(mid)
    assert not loaded.engine.state.actors[F].conditions
    assert not any(e.event_type == "SAVE_ROLLED" for e in loaded.engine.events)
    lines = [e.payload.get("rider", "") for e in loaded.engine.events if e.event_type == "GM_RIDER"]
    assert not any("unless supported by wings" in line or "technique of the GM's choice" in line for line in lines)
    assert loaded.mechanical.replay()["status"] == "PASS"
