"""Qi Armor through table persistence.

Synthetic saves live only in pytest's disk-backed task directory. Historical
bundles retain their stored +3; new bundles read the owner's current +5 rule.
"""
import pytest

from combat.factory_compiler import compile_character
from combat.gate4_engine import Gate4ControllerEngine
from combat.gate5_service import CombatService
from combat.tabletop_service import TabletopService
from tests.h1_support import ROOT, sheet, script
from tests.lock2_support import act

QI_ARMOR = "tianxia.path.qi_cultivation.feature.qi_armor"
QI = "resource:core.qi"
ATTACKER, DEFENDER = "actor:factory.qa5f-attacker", "actor:factory.qa5f-defender"
REACTION = "reaction:qi.qi_armor"


@pytest.mark.parametrize("cl,cost", [(5, 2), (10, 1)])
@pytest.mark.parametrize("bonus", [5, 3], ids=["current", "stored-before-edit"])
def test_qi_armor_table_commit_reload_and_next_turn_expiry(tmp_path, monkeypatch, cl, cost, bonus):
    original = Gate4ControllerEngine._resolve_attack_spec

    def ordinary_hit(engine, attacker, target, spec, *args, **kwargs):
        # The Factory offers AC reactions only when they can prevent the hit.
        # +4 over base AC requires current +5; +2 lets historical +3 activate.
        natural = target.armor_class + bonus - 1 - spec["attack_bonus"]
        assert 1 < natural < 20
        script(engine, [natural, *([1] * 40)])
        return original(engine, attacker, target, spec, *args, **kwargs)

    monkeypatch.setattr(Gate4ControllerEngine, "_resolve_attack_spec", ordinary_hit)
    bundles = [compile_character(sheet(["INK_BASE_INK_LASH"], cl=5), actor_id=ATTACKER),
               compile_character(sheet([QI_ARMOR], cl=cl), actor_id=DEFENDER)]
    row = next(row for row in bundles[1]["typed_reactions"] if row["feature_id"] == QI_ARMOR)
    assert row["ac"] == 5 and row["cost"] == cost
    if bonus == 3:
        row["ac"] = 3  # Public synthetic historical bundle, never a private save.
    combat = CombatService(ROOT, tmp_path)
    table = TabletopService(combat, tmp_path)
    mid = combat._finish_factory_match(
        bundles, [ATTACKER, DEFENDER], {ATTACKER: "team:a", DEFENDER: "team:b"},
        {ATTACKER: {"x": 2, "y": 6}, DEFENDER: {"x": 8, "y": 6}},
        combat.factory_arenas(include_retired=True)["battlefield:factory_pillar_arena"], [ATTACKER], [DEFENDER],
        control_modes={ATTACKER: "MANUAL", DEFENDER: "MANUAL"},
        match_seed="QA5F-PERSISTENCE", display_name="Qi Armor regression", maximum_rounds=20,
    )["match_id"]
    for _ in range(2):
        if table.state(mid)["menu"]["actor_id"] == ATTACKER:
            break
        assert act(table, mid, "end")["status"] == "COMMITTED"
    state = table.state(mid)
    engine = combat._load_session(mid).engine
    before = engine.state.actors[DEFENDER]
    hp, qi = before.current_hp, before.resources[QI]
    candidate = next(c for c in engine.legal_candidates()
                     if c.display_name.startswith("Ink Lash") and c.target_ids == (DEFENDER,))

    def submit(reactions):
        return table.act(mid, candidate.candidate_id, state["menu"]["decision_id"],
                         state["menu"]["state_version"], state["last_sequence"], reactions)

    result = submit([])
    if result["status"] == "REACTION_REQUIRED":
        assert result["reaction"]["reaction"] == "Qi Armor"
        result = submit([{**result["reaction"]["context"], "selection": "USE"}])
    assert result["status"] == "COMMITTED"
    fresh = CombatService(ROOT, tmp_path)
    loaded = fresh._load_session(mid)
    defender = loaded.engine.state.actors[DEFENDER]
    [modifier] = [m for m in defender.modifiers.values() if m.source_definition_id == QI_ARMOR]
    assert modifier.value == bonus and isinstance(modifier.value, int)
    assert modifier.expires_on == "START_OF_SELF_NEXT_TURN"
    assert loaded.engine._ac_modifier(defender) == bonus
    assert defender.resources[QI] == qi - cost and not defender.reaction_available
    boundary = fresh.history(mid)["boundaries"][-1]
    [reaction] = [e["payload"] for e in boundary["events"]
                  if e["event_type"] == "REACTION_RESOLVED" and e["source_definition_id"] == QI_ARMOR]
    [attack] = [e["payload"] for e in boundary["events"] if e["event_type"] == "ATTACK_ROLLED"]
    assert attack["provisional_hit"] and attack["total"] - attack["target_ac"] == bonus - 1
    assert {key: reaction[key] for key in ("ac_bonus", "new_ac", "hit_after_recheck")} == {
        "ac_bonus": bonus, "new_ac": attack["target_ac"] + bonus, "hit_after_recheck": False}
    assert defender.current_hp == hp
    assert not any(e["event_type"] == "DAMAGE_COMMITTED" and DEFENDER in e["target_ids"]
                   for e in boundary["events"])

    # End the attacker turn through the table, then reload the committed expiry.
    fresh_table = TabletopService(fresh, tmp_path)
    assert fresh_table.state(mid)["menu"]["actor_id"] == ATTACKER
    assert act(fresh_table, mid, "end")["status"] == "COMMITTED"
    expired = CombatService(ROOT, tmp_path)._load_session(mid)
    assert expired.engine.state.current_actor_id == DEFENDER
    defender = expired.engine.state.actors[DEFENDER]
    assert not [m for m in defender.modifiers.values() if m.source_definition_id == QI_ARMOR]
    assert expired.engine._ac_modifier(defender) == 0 and defender.reaction_available
    assert defender.resources[QI] == qi - cost
    assert expired.mechanical.replay()["status"] == "PASS"


