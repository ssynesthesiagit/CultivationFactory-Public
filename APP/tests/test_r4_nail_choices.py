"""Nail save-result choices through transactional table previews and reload."""
from tests.table_act_support import menu_aim
import json

import pytest

from combat.factory_compiler import compile_character
from combat.flight import profile
from combat.gate5_service import CombatService, FACTORY_ACTOR_PREFIX
from combat.tabletop_service import TabletopService
from combat.typed_executor import condition_rules
from tests.h1_support import ROOT, sheet
from tests.persistence_support import replays

P, F = [FACTORY_ACTOR_PREFIX + "r4-" + name for name in ("player", "foe")]

def fixture(tmp_path, mids, *, seed, foe_score, configure):
    documents = [sheet(mids, cl=20, dc=50), sheet((), cl=20, score=foe_score)]
    ids = [P, F]
    for document in documents:
        document["equipment"] = [{"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon.jian", "quantity": 1}]}}]
    bundles = []
    for aid, document in zip(ids, documents):
        document["identity"]["display_name"] = {P: "Rider Player", F: "Rider Foe"}[aid]
        document["ability_scores_and_statistics"]["hit_points"]["maximum"] = 2000
        document["ability_scores_and_statistics"]["technique_attack_bonus"] = 100
        sheet_file = tmp_path / "character_sheets" / f"{aid.removeprefix(FACTORY_ACTOR_PREFIX)}.json"
        sheet_file.parent.mkdir(parents=True, exist_ok=True)
        sheet_file.write_text(json.dumps(document))
        bundles.append(compile_character(document, actor_id=aid, reaction_plan={"all": "ask"}))
    configure(bundles)
    combat = CombatService(ROOT, tmp_path)
    table = TabletopService(combat, tmp_path)
    mid = combat._finish_factory_match(
        bundles, ids, {P: "team:factory", F: "team:opponents"},
        {P: {"x": 3, "y": 6}, F: {"x": 6, "y": 6}},
        combat.factory_arena("battlefield:factory_pillar_arena", include_retired=True), [P], [F],
        control_modes={i: "MANUAL" for i in ids}, match_seed=seed,
        display_name="R4 integration", maximum_rounds=10)["match_id"]
    return combat, table, mid

def send(table, mid, cid, answers=()):
    menu = table.state(mid)["menu"]
    return table.act(mid, cid, menu["decision_id"], menu["state_version"], 0, list(answers), **menu_aim(menu, cid))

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


def fly_configure(bundles):
    # The foe must really fly before the pin, or "Fly Speed 0" is never tested (its Speed is 0 either way).
    bundles[1]["actor_template"].update(fly_speed_ft=30)


@pytest.mark.parametrize("failed", [True, False])
def test_nail_pins_a_creature_that_fails_and_only_halves_on_a_success(tmp_path, failed):
    combat, table, mid = fixture(tmp_path, [NAIL], foe_score=14 if failed else 500, seed="R4-NAIL", configure=fly_configure)
    reach(table, mid, P)
    before = combat._load_session(mid).engine.state.actors
    assert profile(combat._load_session(mid).engine, before[F]).speed_ft > 0, "the foe must fly before the pin"
    assert send(table, mid, candidate(table, mid, NAME, F))["status"] == "COMMITTED"
    loaded = CombatService(ROOT, tmp_path)._load_session(mid)
    actor, target = loaded.engine.state.actors[P], loaded.engine.state.actors[F]
    assert actor.resources["resource:core.qi"] == before[P].resources["resource:core.qi"] - 8
    assert not any(e.event_type == "ATTACK_ROLLED" for e in loaded.engine.events)
    assert sum(e.event_type == "SAVE_ROLLED" for e in loaded.engine.events) == 1
    rolled, = [e.payload for e in loaded.engine.events if e.event_type == "DAMAGE_ROLLED"]
    assert rolled["expression"].startswith("16d10")
    assert before[F].current_hp - target.current_hp == (rolled["total"] if failed else rolled["total"] // 2)
    pinned = {f"condition:typed.{name}" for name in ("restrained", "cannot_teleport", "escape_option", f"mark.iron_in_the_wound.{P}")} if failed else set()
    assert {c.condition_id for c in target.conditions.values()} == pinned
    assert replays(loaded)
    reach(table, mid, F)
    reach(table, mid, P)
    loaded = CombatService(ROOT, tmp_path)._load_session(mid)
    target = loaded.engine.state.actors[F]
    # Pinned until an Action Strength save frees it: turn ends change nothing.
    assert {c.condition_id for c in target.conditions.values()} == pinned
    if failed:
        assert profile(loaded.engine, target).speed_ft == 0
        assert any(r.get("no_teleport") for r in condition_rules(target))
