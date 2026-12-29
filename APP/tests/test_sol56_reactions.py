"""SOL56: printed reaction economy and chains through saved Tabletop actions.

Natural dice, real compiled talents, transactional Ask-me answers, commit,
fresh-load verification and mechanical replay. AI primary-action transport
uses the supported controller interface; its reaction controller is unchanged.
"""
import pytest

from combat import typed_reactions
from tests.sol56_support import IDS, run

ARROW = "tianxia.talent.barrage.cascading_barrage_arrow_catching_reversal"
SHOT = "tianxia.talent.barrage.intercepting_shot_guard"
GUARD = "tianxia.talent.lightning.static_guard_reaction_when_hit_in_melee_0_cp_or_1_charge"


def checked(result):
    assert "error" not in result, result.get("error")
    assert result["reload_equal"]
    assert result["replays"]
    return result["events"]


def resolved(events, source, actor=None):
    return [e for e in events if e["event_type"] == "REACTION_RESOLVED"
            and e["source_definition_id"] == source and (actor is None or e["actor_id"] == actor)]


def eligible(result, step, reactor):
    actors = next(s["actors"] for s in result["mechanics_states"] if s["step"] == step)
    assert actors[reactor]["reaction_available"]


@pytest.mark.parametrize("auto", [True])
def test_reaction_follow_up_cannot_spend_an_already_spent_reaction(tmp_path, monkeypatch, auto):
    if auto:
        monkeypatch.setenv("H56_FOCUSED_FORCE_TRIGGER", "1")
    result = run(tmp_path, "arrow", auto)
    events = checked(result)
    assert resolved(events, SHOT, IDS[0])
    assert not resolved(events, ARROW, IDS[0])
    assert not any(p["reaction"] == "Arrow-Catching Reversal" for p in result["prompts"])


@pytest.mark.parametrize("auto", [False])
def test_manual_factory_opportunity_attack_can_be_answered(tmp_path, monkeypatch, auto):
    if auto:
        monkeypatch.setenv("H56_FOCUSED_FORCE_TRIGGER", "1")
    monkeypatch.setenv("H56_FOCUSED_SEED", "SOL56-BLOOD-OPPORTUNITY-92")  # Owner's Opportunity Attack hits.
    result = run(tmp_path, "guard_opportunity", auto)
    events = checked(result)
    trigger = next(p for p in result["prompts"] if p["reaction"] == "Opportunity Attack" and p["reactor"] == "Owner")
    eligible(result, trigger["step"], IDS[2])
    assert resolved(events, GUARD, IDS[2])
    if auto:
        assert not any(p['context']['reactor_id'] == IDS[2] for p in result['prompts'])
    else:
        assert any(p["reaction"] == "Static Guard" for p in result["prompts"])


def test_one_manual_player_can_answer_an_ai_opportunity_attack_on_their_turn(tmp_path, monkeypatch):
    monkeypatch.setenv("H56_FOCUSED_SEED", "F-chain-0-1-0")
    result = run(tmp_path, "guard_player")
    events = checked(result)
    counter_prompt = next(p for p in result['prompts'] if p['context']['reactor_id'] == IDS[0] and p['reaction'] == 'Static Guard')
    eligible(result, counter_prompt['step'], IDS[0])
    assert resolved(events, "system:combat.opportunity_attack", IDS[2])
    assert any(p["context"]["reactor_id"] == IDS[0] and p["reaction"] == "Static Guard"
               for p in result["prompts"])


@pytest.mark.parametrize("use", [True], ids=["use"])
def test_bloodletting_on_saved_factory_opportunity_hit(tmp_path, monkeypatch, use):
    """Any melee hit qualifies, including a Reaction; no Countermeasure owner required."""
    # Natural dice: Owner hits, then Attacker fails the Bloodletting save.
    # The seed's rolls fail that save under either opportunity-attack order
    # (Owner first or Ally first), so a legitimate change in roll order
    # before the save does not flip the outcome the assertions rely on.
    monkeypatch.setenv("H56_FOCUSED_SEED", "SOL56-BLOOD-OPPORTUNITY-92")
    result = run(tmp_path, "blood_opportunity", use=use)
    events = checked(result)
    hit = [e for e in events if e["event_type"] == "ATTACK_ROLLED" and e["actor_id"] == IDS[0]]
    assert len(hit) == 1 and hit[0]["payload"]["provisional_hit"]
    prompts = [p for p in result["prompts"] if p["reaction"] == "Bloodletting Strike"]
    assert len(prompts) == 1, result["prompts"]
    prompt = prompts[0]
    assert prompt["context"]["reactor_id"] == IDS[0]
    assert "Attacker" in prompt["moment"]
    assert "Opportunity Attack" in prompt["moment"]
    assert any(s["step"] == prompt["step"] and s["status"] == "COMMITTED" for s in result["steps"])
    assert resolved(events, "system:combat.opportunity_attack", IDS[0])
    before = next(s["actors"] for s in result["mechanics_states"] if s["step"] == prompt["step"])
    after = result["final"]["actors"]
    assert before[IDS[0]]["resources"]["resource:core.qi"] - after[IDS[0]]["resources"]["resource:core.qi"] == int(use)
    paid = [e for e in events if e["event_type"] == "RESOURCE_SPENT"
            and e["source_definition_id"] == "tianxia.talent.blood.bloodletting_strike_thread_augment"]
    assert len(paid) == int(use)
    if use:
        assert paid[0]["payload"]["amount"] == 1
    damage = [e for e in events if e["event_type"] == "DAMAGE_COMMITTED"
              and e["actor_id"] == IDS[0] and IDS[2] in e["target_ids"]]
    # The 2d8 belongs to the opportunity hit. Only the start-of-turn burn is separate.
    assert len(damage) == 1 + int(use)
    blow = damage[0]["payload"]
    if use:
        base, added = blow["damage_components"]
        assert base["damage_type"] == "SLASHING" and base["amount"] > 0
        assert added["source_id"] == paid[0]["source_definition_id"]
        assert added["damage_type"] == "NECROTIC" and 2 <= added["dealt"] <= 16
        assert blow["hp_damage"] == base["amount"] + added["dealt"]
        burn = damage[1]["payload"]
        assert (burn["damage_type"], burn["hp_damage"]) == ("NECROTIC", 4)
    else:
        assert blow["damage_type"] == "SLASHING" and blow["hp_damage"] > 0
    saves = [e for e in events if e["event_type"] == "SAVE_ROLLED" and e["actor_id"] == IDS[2]]
    assert len(saves) == int(use)
    after_hit = next(s["actors"] for s in result["mechanics_states"] if s["step"] == prompt["step"] + 1)
    bleeding = [c for c in after_hit[IDS[2]]["conditions"].values()
                if c["condition_id"] == "condition:typed.bloodletting"]
    assert len(bleeding) == int(use)
    if use:
        assert not saves[0]["payload"]["success"]
        assert bleeding[0]["source_actor_id"] == IDS[0]
        assert bleeding[0]["data"]["burn"] == 4
        assert bleeding[0]["expires_on"] == f"START_OF_TURN_AT:{IDS[2]}:{before[IDS[2]]['turns_started'] + 1}"
    # One-shot: the condition is gone once its start-of-turn tick has dealt the burn.
    assert not [c for c in after[IDS[2]]["conditions"].values()
                if c["condition_id"] == "condition:typed.bloodletting"]
    # Skipping the rider consumes fewer dice, so Ally's later opportunity roll
    # can also hit. Account for all damage without misattributing it to Owner.
    total_damage = sum(e["payload"]["hp_damage"] for e in events
                       if e["event_type"] == "DAMAGE_COMMITTED" and IDS[2] in e["target_ids"])
    assert before[IDS[2]]["current_hp"] - after[IDS[2]]["current_hp"] == total_damage
    assert after[IDS[2]]["current_hp"] < before[IDS[2]]["current_hp"]  # base hit survives either choice
    assert not after_hit[IDS[0]]["reaction_available"]


def test_dispatch_depth_is_bounded_and_restored(monkeypatch):
    from types import SimpleNamespace

    engine = SimpleNamespace(state=SimpleNamespace(zones={}, objects={}))
    actor = SimpleNamespace(entity_id="test:actor")
    visits = []

    def refund_chain(engine, actor, kind):
        visits.append(engine._typed_reaction_used_depth)
        typed_reactions.publish_reaction_used(engine, actor, {"feature_id": f"test:{len(visits)}"})

    monkeypatch.setattr(typed_reactions, "on_creature_event", refund_chain)
    typed_reactions.publish_reaction_used(engine, actor, {"feature_id": "test:root"})
    assert visits == list(range(1, typed_reactions.MAX_REACTION_USED_DEPTH + 1))
    assert engine._typed_reaction_used_depth == 0
    assert engine._typed_answered_reaction is None
