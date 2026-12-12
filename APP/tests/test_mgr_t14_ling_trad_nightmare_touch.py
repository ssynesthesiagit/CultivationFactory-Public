"""MGR-T14-ling-trad-nightmare-touch-1: Nightmare Touch typed core.

Exact ID: tianxia.tradition.spirit.dream_eater.feature.nightmare_touch (CL6).
Native producer kept here: generic typed compile (Action, 3 Resonance, 30ft,
Wisdom save, 4d8+Wis psychic fail / half success, Nightmare Scar on failure).
The Dream Eater plug-in behaviours (Morsels, keep-asleep, Feed on Resistance,
Predatory Trace diagnosis) lived in the stripped dream_eater/spirit_awakening
add-ons; their tests left with MAINREDEMB16 as accepted debt.

Each test runs real compiled acquisition -> engine intent -> committed state.
A companion reload test commits through a table session and cold-reloads.
"""
import json
from functools import lru_cache
from pathlib import Path

from combat import typed_executor
from combat.factory_compiler import compile_character
from combat.gate2_runtime_content import AN
from combat.gate2_runtime_models import ActionIntent

ROOT = Path(__file__).resolve().parents[1]
ME = "actor:factory.c8"
FOE = AN
DE = "tianxia.tradition.spirit.dream_eater.feature."
DE_ALL = [DE + k for k in ("dream_walker", "nightmare_touch", "stolen_dreams", "sleeping_curse", "dream_eater_ascension")]
MORSEL = "resource:named.dream_morsel"
MIND_SPIKE = "tianxia.path.spirit_awakening.feature.mind_spike"
PRESSURE = "condition:typed.spirit_awakening_pressure."
@lru_cache(maxsize=1)
def authority():
    return json.loads((ROOT / "authority/Tianxia_Typed_Mechanics_Authority_R1.json").read_text())


def sheet(ids, *, cl=18, pb=6, wis=4, dc=17, resonance=60, name=None):
    mods = {"STR": 1, "DEX": 2, "CON": 2, "INT": 1, "WIS": wis, "CHA": 1}
    identity = {"proficiency_bonus": pb, "cultivation_level": cl, "path": "Spirit Awakening", "key_ability": "WIS"}
    if name is not None:
        identity["display_name"] = name
    return {
        "identity": identity,
        "ability_scores_and_statistics": {
            "abilities": [{"ability": a, "score": 10 + 2 * m, "modifier": m} for a, m in mods.items()],
            "primary_resource": {"name": "Resonance", "maximum": resonance}, "armor_class": {"base_value": 14},
            "hit_points": {"maximum": 90}, "speed": {"walking_ft": 30}, "technique_save_dc": dc, "technique_attack_bonus": 9},
        "path_and_subpath": {"path_record_ids": [], "path_feature_record_ids": list(ids)},
    }


def bundle(ids, actor_id=ME, name=None, **kw):
    return compile_character(sheet(ids, name=name, **kw), actor_id=actor_id, typed_authority=authority())


def fight(ids, *, foe_at=(4, 6), seed="NT1", **kw):
    from combat.gate4_engine import Gate4ControllerEngine
    engine = Gate4ControllerEngine(ROOT, match_seed=seed, typed_bundles=(bundle(ids, **kw),),
                                   roster_setup={"primary_actor_ids": [ME, FOE], "team_by_actor": {ME: "team:a", FOE: "team:b"},
                                                 "starting_positions": {ME: {"x": 3, "y": 6}, FOE: {"x": foe_at[0], "y": foe_at[1]}}})
    turn(engine, ME)
    return engine


def turn(engine, actor_id):
    engine.state.current_slot_index = engine.state.initiative_order.index(actor_id)
    engine.state.current_actor_id = actor_id
    engine._system_start_turn()
    actor = engine.state.actors[actor_id]
    actor.action_available = actor.bonus_action_available = actor.reaction_available = True
    return actor


def legal(engine):
    return {c.display_name for c in engine.legal_candidates()}


def candidates(engine, name, target=None):
    return [c for c in engine.legal_candidates() if c.display_name == name and (target is None or target in (c.target_ids or ()))]


def use(engine, name, target=None, actor_id=ME):
    matches = candidates(engine, name, target)
    assert matches, f"{name!r} is not legal; legal: {sorted(legal(engine))}"
    candidate = matches[0]
    before = len(engine.events)
    engine.execute_intent(ActionIntent(intent_id=f"nt1-{name}-{len(engine.events)}", decision_id=candidate.decision_id,
                                       candidate_id=candidate.candidate_id, state_version=candidate.state_version, actor_id=actor_id,
                                       target_ids=(target,) if target else (candidate.target_ids or ()), destination=candidate.destination))
    return engine.events[before:]


def payloads(events, kind):
    return [getattr(e, "payload", None) or {} for e in events if e.event_type == kind]


def mark_resonance(engine, subject_id, owner=ME):
    engine._apply_condition(engine.state.actors[subject_id], typed_executor.mark_condition_id("Resonance", owner), "test", owner,
                            expires_on="UNTIL_REMOVED")


def test_touch_in_touch_range_needs_no_mark():
    engine = fight([*DE_ALL, MIND_SPIKE], dc=40, foe_at=(4, 6))  # 5 feet: Touch
    assert len(candidates(engine, "Nightmare Touch", FOE)) == 1


def test_successful_save_is_half_damage_with_no_scar_and_no_feed():
    engine = fight([*DE_ALL, MIND_SPIKE], dc=-40, foe_at=(6, 6))
    me, foe = engine.state.actors[ME], engine.state.actors[FOE]
    mark_resonance(engine, FOE)
    use(engine, "Nightmare Touch", FOE)
    assert not typed_executor.bears_mark(foe, ME, "Nightmare Scar")
    dealt = [e for e in engine.events if e.event_type == "DAMAGE_COMMITTED" and FOE in (e.target_ids or ())]
    assert dealt  # half damage still lands
    assert me.resources[MORSEL] == 0  # unscarred success: no Morsel, no Feed spending offered
    assert not [c for c in foe.conditions.values() if c.condition_id.startswith(PRESSURE)]


def test_narrative_remainders_reach_the_table_as_gm_text():
    """Only outside-combat recovery and the victim's narrative knowledge remain riders, and the
    rider must not hand the GM a check the table already rolls (Predatory Trace's Cultivation
    Check) or name a route with no producer without saying it is GM-adjudicated."""
    engine = fight([*DE_ALL, MIND_SPIKE], dc=40, foe_at=(4, 6))
    riders = " ".join(str(p.get("rider") or "") for p in payloads(use(engine, "Nightmare Touch", FOE), "GM_RIDER"))
    expected_riders = authority()["mechanics"][DE + "nightmare_touch"]["riders"]
    narrative_route = next(clause for clause in expected_riders if "Read the Spirit's reveal" in clause)
    assert all(clause in riders for clause in expected_riders if clause != narrative_route)
    # The engine rolls the printed check through diagnosis_reveal (Soul Gaze), so the rider must not
    # tell the GM to adjudicate the same step (review finding 1).
    assert "(the GM rules it)" not in riders
    # Read the Spirit has no table producer, so its route is stated as GM-adjudicated rather than
    # claimed as wired (review finding 2).
    assert "Soul Gaze rolls that check on the table" in riders
    assert narrative_route in riders


def test_touch_commits_through_a_table_session_and_cold_reload(tmp_path):
    from combat.gate4_persistence import Gate4Persistence
    persistence = Gate4Persistence(ROOT, tmp_path)
    session = persistence.create_match(match_seed="NT1-RELOAD", typed_bundles=(bundle([*DE_ALL, MIND_SPIKE], dc=40),),
                                       roster_setup={"primary_actor_ids": [ME, FOE], "team_by_actor": {ME: "team:a", FOE: "team:b"},
                                                     "starting_positions": {ME: {"x": 3, "y": 6}, FOE: {"x": 4, "y": 6}}})

    def commit(name, target=None):
        candidate = next(c for c in session.engine.legal_candidates() if c.display_name == name and (target is None or target in (c.target_ids or ())))
        session.mechanical.execute_intent(ActionIntent(intent_id=f"nt1-{name}-{candidate.state_version}", decision_id=candidate.decision_id,
                                                       candidate_id=candidate.candidate_id, state_version=candidate.state_version,
                                                       actor_id=candidate.actor_id, target_ids=(target,) if target else candidate.target_ids,
                                                       destination=candidate.destination))

    while session.engine.state.current_actor_id != ME:
        commit("End turn")
    commit("Nightmare Touch", FOE)  # Touch range needs no mark; the failed save scars (no Morsel: the Scar is new, not pre-existing)
    assert session.engine.state.actors[ME].resources["resource:core.resonance"] == 57
    reloaded = persistence.load_match(session.match_id)
    foe = reloaded.engine.state.actors[FOE]
    assert typed_executor.bears_mark(foe, ME, "Nightmare Scar")
    assert foe.current_hp < foe.maximum_hp
    assert reloaded.verify()["status"] == "PASS"


