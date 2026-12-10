"""Shared R4 table helpers moved out of tests/test_r4_integration.py.

That donor (which contained no tests of its own) is slated for deletion in
the ruthless test cut, but the sutra and nail choice tests import its
``fixture`` and table-driving helpers. The definitions below are verbatim
copies of the donor's, so no survivor imports a test module that is going
away.
"""
import json
import zipfile

from combat.factory_compiler import compile_character
from combat.gate5_service import CombatService, FACTORY_ACTOR_PREFIX
from combat.tabletop_service import TabletopService
from tests.h1_support import ROOT, sheet

BREATH = "TAL_SNIPER_BREATH_HELD_SHOT"
CANON = "TAL_METAL_WHITE_TIGER_SEVEN_SLAUGHTER_CANON"
MOUNTAIN = "TAL_METAL_MOUNTAIN_ORE_DICTATE"
BINDING = "TAL_THREAD_BINDING_SLEEVE_METHOD"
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


def place_at(table, mid, name, square):
    cid = candidate(table, mid, name + " — choose a square")
    result = send(table, mid, cid)
    assert result["status"] == "REACTION_REQUIRED"
    prompt = result["reaction"]
    assert prompt["context"]["reaction_source_id"] == "choice:placement_menu.square"
    option = next(o["id"] for o in prompt["choice"]["options"] if o["id"] in (f"cell:{square}", f"cell:{square},0"))
    return send(table, mid, cid, [{**prompt["context"], "selection": "USE", "option_ids": [option]}])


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




def configured_binding(combat, table, mid, option, target):
    """Use the approved persistent modifier controls, then the base attack."""
    engine = combat._load_session(mid).engine
    parent = next(a.source_definition_id for a in engine.action_catalog.values()
                  if a.display_name == "Binding Knot" and a.owner_id == engine.state.current_actor_id)
    for field, value in (("on", "toggle"), ("option", option), ("payment", "0")):
        engine = combat._load_session(mid).engine
        source = next(a.source_definition_id for a in engine.action_catalog.values()
                      if (a.parameters.get("attack_modifier_setting") or {}) == {
                          "family": parent, "modifier": BINDING, "name": "Binding Sleeve Method",
                          "field": field, "value": value})
        cid = next(c.candidate_id for c in engine.legal_candidates() if c.source_definition_id == source)
        assert send(table, mid, cid)["status"] == "COMMITTED"
    return next(c.candidate_id for c in combat._load_session(mid).engine.legal_candidates()
                if c.source_definition_id == parent and target in c.target_ids)
