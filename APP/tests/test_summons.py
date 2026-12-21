"""Summoned creatures and companions:
each is a fighter of its own on its summoner's side, acting right after it; commanded by a Bonus Action, it takes one
action, otherwise it Dodges and its turn passes by itself (combat/summons.py, combat/rules/summons.json).
"""

from pathlib import Path

from combat import summons, typed_executor, typed_reactions
from combat.factory_compiler import compile_character
from combat.gate2_engine import Gate2Engine
from combat.gate4_engine import Gate4ControllerEngine
from combat.gate2_runtime_models import ActionIntent, CandidateKind, Position
from tests.generic_reactions_support import FOE, foe_bundle

ROOT = Path(__file__).resolve().parents[1]
OWNER = "actor:factory.summoner"


def _sheet(talents: list[str], pb: int = 4, cl: int = 10) -> dict:
    return {
        "identity": {"proficiency_bonus": pb, "cultivation_level": cl, "path": "Qi Cultivation", "key_ability": "WIS"},
        "ability_scores_and_statistics": {
            "abilities": [{"ability": a, "score": 14, "modifier": 2} for a in ("STR", "DEX", "CON", "INT", "WIS", "CHA")],
            "primary_resource": {"name": "Qi", "maximum": 30}, "armor_class": {"base_value": 14}, "hit_points": {"maximum": 60},
            "speed": {"walking_ft": 30}, "technique_save_dc": 15, "technique_attack_bonus": 8,
        },
        "aspects_and_talents": {"learned_talent_record_ids": talents},
    }


def _engine(talents: list[str], **plan) -> Gate2Engine:
    bundle = compile_character(_sheet(talents), actor_id=OWNER, summon_plan=plan or None)
    engine = Gate2Engine(ROOT, match_seed="SUMMONS", typed_bundles=(bundle, foe_bundle()),
                         roster_setup={"primary_actor_ids": [OWNER, FOE], "team_by_actor": {OWNER: "team:a", FOE: "team:b"},
                                       "starting_positions": {OWNER: {"x": 3, "y": 6}, FOE: {"x": 12, "y": 6}}})
    return engine


def _turn_of(engine: Gate2Engine, actor_id: str) -> None:
    engine.state.current_slot_index = engine.state.initiative_order.index(actor_id)
    engine.state.current_actor_id = actor_id
    engine._system_start_turn()


def _use(engine: Gate2Engine, actor_id: str, action_suffix: str) -> None:
    candidate = next(c for c in engine.legal_candidates() if c.source_definition_id.endswith(action_suffix))
    engine.execute_intent(ActionIntent(intent_id=f"use-{action_suffix}", decision_id=candidate.decision_id, candidate_id=candidate.candidate_id,
                                       state_version=candidate.state_version, actor_id=actor_id, target_ids=candidate.target_ids,
                                       destination=candidate.destination))


def test_servants_are_on_the_summoners_side_right_after_it():
    engine = _engine(["tianxia.talent.death.corpse_servant_corpse_command"])
    servants = summons.owned_by(engine, OWNER, "corpse_servant")
    assert len(servants) == 4  # the Death Control Limit is the Proficiency Bonus
    order = engine.state.initiative_order
    assert order[order.index(OWNER) + 1: order.index(OWNER) + 5] == [s.entity_id for s in servants]
    owner = engine.state.actors[OWNER]
    for servant in servants:
        assert servant.team_id == owner.team_id and not servant.primary_combatant and servant.active
        assert engine.grid.distance_ft(servant.position, owner.position) <= 10
        assert servant.armor_class == 16 and servant.maximum_hp == 52  # 12 + PB; 5 x CL + key modifier


def test_an_uncommanded_servant_dodges_and_a_commanded_one_attacks():
    engine = _engine(["tianxia.talent.death.corpse_servant_corpse_command"], corpse_servant=1)
    servant = summons.owned_by(engine, OWNER)[0]
    _turn_of(engine, OWNER)
    engine.end_turn()  # no command: the servant Dodges and its turn passes by itself
    assert engine.state.current_actor_id != servant.entity_id
    assert any(c.condition_id == "condition:core.dodge" for c in servant.conditions.values())
    _turn_of(engine, OWNER)
    _use(engine, OWNER, ".command.death")  # Commanding Death Servants: one command for every Death servant (rider lane C14)
    engine.end_turn()
    assert engine.state.current_actor_id == servant.entity_id and servant.action_available and not servant.bonus_action_available
    assert any(c.kind == CandidateKind.MOVE for c in engine.legal_candidates())


def test_the_painted_beast_is_called_and_leaves_with_concentration():
    engine = _engine(["tianxia.talent.ink.painted_beast_ink_doppelganger_scripture_wall#painted_beast"])
    beast = summons.owned_by(engine, OWNER, "painted_beast")[0]
    assert not beast.active and beast.summon["status"] == "waiting"
    owner = engine.state.actors[OWNER]
    _turn_of(engine, OWNER)
    _use(engine, OWNER, ".tianxia.talent.ink.painted_beast_ink_doppelganger_scripture_wall#painted_beast")
    assert beast.active and beast.summon["status"] == "present" and beast.current_hp == beast.maximum_hp
    assert engine.grid.distance_ft(beast.position, owner.position) <= 30
    assert owner.armor_class == 14  # the beast's AC is no longer given to Ning Kai
    owner.action_available = True
    assert not any(c.source_definition_id.endswith(".tianxia.talent.ink.painted_beast_ink_doppelganger_scripture_wall#painted_beast") for c in engine.legal_candidates())  # already out
    assert any(c.source_definition_id.endswith(".command.painted_beast") for c in engine.legal_candidates())
    engine._end_concentration(owner, "TEST")
    assert not beast.active and beast.summon["status"] == "dismissed"


def test_the_lava_beast_is_called_with_its_printed_statistics():
    engine = _engine(["tianxia.talent.magma.core_volcanic_cataclysms#lava_beast"])  # PB 4, CL 10 in _sheet
    beast = summons.owned_by(engine, OWNER, "lava_beast")[0]
    assert not beast.active and beast.summon["status"] == "waiting"
    owner = engine.state.actors[OWNER]
    _turn_of(engine, OWNER)
    _use(engine, OWNER, "tianxia.talent.magma.core_volcanic_cataclysms#lava_beast")
    assert beast.active and beast.summon["status"] == "present"
    assert beast.armor_class == 18 and beast.maximum_hp == 70 and beast.speed_ft == 30  # AC 14+PB; HP 7xCL; Speed 30
    assert beast.summon["size"] == "large"
    order = engine.state.initiative_order
    assert order[order.index(OWNER) + 1] == beast.entity_id  # acts immediately after your turn
    assert engine.grid.distance_ft(beast.position, owner.position) <= 30
    owner.action_available = True
    assert not any(c.source_definition_id.endswith("tianxia.talent.magma.core_volcanic_cataclysms#lava_beast") for c in engine.legal_candidates())  # only one at a time: already out
    slam = next(row for row in engine.action_catalog.values()
               if row.owner_id == beast.entity_id and row.display_name == "Molten Slam")
    assert slam.range_ft == 10
    assert typed_reactions.defend(engine, beast, 20, "FIRE", "test:fire", FOE) == 0  # Immunity: Fire, Poison, Psychic
    assert typed_reactions.defend(engine, beast, 20, "PSYCHIC", "test:psychic", FOE) == 0
    from types import SimpleNamespace
    engine.action_catalog["test:mundane_club"] = SimpleNamespace(parameters={"typed": {"effects": [{"type": "attack", "attack_kind": "weapon"}], "mundane": True}})
    engine.action_catalog["test:flaming_club"] = SimpleNamespace(parameters={"typed": {"effects": [{"type": "attack", "attack_kind": "weapon"}], "mundane": False}})
    assert typed_reactions.defend(engine, beast, 20, "BLUDGEONING", "test:mundane_club", FOE) == 10  # Resistance to nonmagical Bludgeoning, Piercing, Slashing
    assert typed_reactions.defend(engine, beast, 20, "BLUDGEONING", "test:flaming_club", FOE) == 20  # a magical source is not held back
def test_the_shadow_doppelganger_twin_is_summoned_with_its_printed_stats():
    # OLDDATAODRC13F1 (review finding 3): the printed twin (61_shadow.md:91 -- AC 15,
    # HP 5 x CL, Speed 35, Bonus Action command) is a real summons.json source and
    # creature, called by the talent's own action.
    engine = _engine(["tianxia.talent.shadow.core_shadow_arts#shadow_doppelganger"])
    twin = summons.owned_by(engine, OWNER, "shadow_twin")[0]
    assert not twin.active and twin.summon["status"] == "waiting"
    owner = engine.state.actors[OWNER]
    _turn_of(engine, OWNER)
    _use(engine, OWNER, "tianxia.talent.shadow.core_shadow_arts#shadow_doppelganger")
    assert twin.active and twin.summon["status"] == "present"
    assert twin.maximum_hp == 50  # 5 x CL 10
    assert twin.armor_class == 15
    assert engine.grid.distance_ft(twin.position, owner.position) <= 30
    assert any(a.owner_id == twin.entity_id and "Shadow Twin Strike" in a.display_name
               for a in engine.action_catalog.values())


def test_animated_shadow_gives_the_lurk_its_commanded_strike():
    # OLDDATAODRC13F1 (review finding 3 and whole-record list): Animated Shadow doubles
    # the lurk's HP and adds its commanded 1d8 + key mod strike (61_shadow.md:72).
    # OLDDATAODRC13F2 (review finding 1): the strike is made only on the owner's Bonus Action
    # command -- an uncommanded lurk (whose own scout actions stay free) cannot make it, and the
    # owner's one Command Bonus Action unlocks it for that round.
    engine = _engine(["tianxia.talent.shadow.shadow_ambush_binding_lurks#shadow_lurk", "tianxia.talent.shadow.shadow_ambush_binding_lurks#animated_shadow"])
    lurk = summons.owned_by(engine, OWNER, "shadow_lurk")[0]
    assert lurk.maximum_hp == 20  # 2 x CL 10: base CL plus the improvement's CL
    assert any(a.owner_id == lurk.entity_id and "Shadow Strike" in a.display_name
               for a in engine.action_catalog.values())
    strike_id = next(a.source_definition_id for a in engine.action_catalog.values()
                     if a.owner_id == lurk.entity_id and "Shadow Strike" in a.display_name)
    _turn_of(engine, OWNER)
    _use(engine, OWNER, "tianxia.talent.shadow.shadow_ambush_binding_lurks#shadow_lurk")
    assert lurk.active and lurk.summon["status"] == "present"
    engine.state.actors[FOE].position = Position(x=lurk.position.x + 1, y=lurk.position.y, z=lurk.position.z)
    _turn_of(engine, lurk.entity_id)  # uncommanded: the free scout acts, but cannot strike
    assert engine.legal_candidates()
    assert not any(c.source_definition_id == strike_id for c in engine.legal_candidates())
    _turn_of(engine, OWNER)
    _use(engine, OWNER, ".command.shadow_lurk")  # the owner's Bonus Action command
    assert lurk.summon["commanded"] is True
    _turn_of(engine, lurk.entity_id)
    assert any(c.source_definition_id == strike_id for c in engine.legal_candidates())
    plain = _engine(["tianxia.talent.shadow.shadow_ambush_binding_lurks#shadow_lurk"])
    plain_lurk = summons.owned_by(plain, OWNER, "shadow_lurk")[0]
    assert plain_lurk.maximum_hp == 10
    assert not any(a.owner_id == plain_lurk.entity_id and "Shadow Strike" in a.display_name
                   for a in plain.action_catalog.values())


def test_a_destroyed_servant_leaves_and_the_fight_goes_on():
    engine = _engine(["tianxia.talent.death.corpse_servant_corpse_command"], corpse_servant=1)
    servant = summons.owned_by(engine, OWNER)[0]
    engine._defeat(servant, "test")
    assert servant.summon["status"] == "destroyed" and engine.state.terminal_result is None
    _turn_of(engine, OWNER)
    assert not any(c.source_definition_id.endswith(".command.death") for c in engine.legal_candidates())


def test_servants_are_immune_to_fear_and_the_lantern_is_not_armour():
    engine = _engine(["tianxia.talent.death.corpse_servant_corpse_command", "tianxia.talent.death.bone_bastion_ghost_lantern_deathly_passage_soul_hook#ghost_lantern"], corpse_servant=1)
    servant = summons.owned_by(engine, OWNER, "corpse_servant")[0]
    assert typed_executor.condition_immune(engine, servant, "frightened")
    lantern = next(a for a in engine.action_catalog.values() if a.source_definition_id.endswith(".tianxia.talent.death.bone_bastion_ghost_lantern_deathly_passage_soul_hook#ghost_lantern"))
    assert lantern.parameters["typed"]["effects"] == [{"type": "summon", "group": "ghost_lantern"}]
    assert lantern.parameters.get("inert")  # nothing to fight with: left to a player, not the AI


def test_a_formation_below_half_uses_its_weaker_assault():
    engine = _engine(["tianxia.talent.ink.ten_thousand_illustrated_soldiers"], painted_formation=1)
    formation = summons.owned_by(engine, OWNER)[0]
    foe = engine.state.actors[FOE]
    foe.position = Position(x=formation.position.x + 1, y=formation.position.y)
    engine.state.current_actor_id = formation.entity_id
    formation.action_available = True
    attacks = lambda: {c.source_definition_id.rsplit(".", 1)[-1] for c in engine.legal_candidates() if "attack" in c.source_definition_id}  # noqa: E731
    assert attacks() == {"attack0"}
    formation.current_hp = formation.maximum_hp // 2
    assert attacks() == {"weak"}


def test_minute_summon_duration_is_evented_and_expires_on_its_tenth_round():
    bundle = compile_character(_sheet(["tianxia.subpath.body.bone_monarch.feature.bone_guard_manifestation"], cl=10),
                               actor_id=OWNER)
    engine = Gate4ControllerEngine(ROOT, match_seed="SUMMON-DURATION", typed_bundles=(bundle, foe_bundle()),
        roster_setup={"primary_actor_ids": [OWNER, FOE], "team_by_actor": {OWNER: "team:a", FOE: "team:b"},
                      "starting_positions": {OWNER: {"x": 3, "y": 6}, FOE: {"x": 12, "y": 6}}})
    guard = summons.owned_by(engine, OWNER, "bone_guard")[0]
    owner = engine.state.actors[OWNER]
    summons.summon(engine, owner, "bone_guard", "test:bone_guard")
    duration = next(c for c in guard.conditions.values() if c.source_definition_id == "system:combat.summon_duration")
    assert duration.expires_on.startswith("START_OF_SLOT_AT:")
    from combat import effect_endings
    expiry_round = int(duration.expires_on.split(":")[1])
    engine.state.round_number = expiry_round - 1
    effect_endings.sweep(engine, guard, "START_OF_TURN")
    assert guard.active  # the body is present through the round immediately before this turn starts
    engine.state.round_number = expiry_round
    effect_endings.sweep(engine, guard, "START_OF_TURN")
    assert not guard.active
    assert any(e.event_type == "SUMMON_DISMISSED" and e.payload.get("reason") == "DURATION_ENDED" for e in engine.events)


def test_talisman_spirit_duration_is_present_before_and_gone_at_expiry_turn_start():
    bundle = compile_character(_sheet(["tianxia.talent.talismans.talisman_spirits_bombs_permanent_jade#talisman_spirit"], cl=10), actor_id=OWNER)
    engine = Gate4ControllerEngine(ROOT, match_seed="TALISMAN-SPIRIT-DURATION", typed_bundles=(bundle, foe_bundle()),
        roster_setup={"primary_actor_ids": [OWNER, FOE], "team_by_actor": {OWNER: "team:a", FOE: "team:b"},
                      "starting_positions": {OWNER: {"x": 3, "y": 6}, FOE: {"x": 12, "y": 6}}})
    spirit = summons.owned_by(engine, OWNER, "talisman_spirit")[0]
    owner = engine.state.actors[OWNER]
    expiry_round = engine.state.round_number + 10  # printed one minute = ten rounds
    expiry_slot = engine.state.current_slot_index
    summons.summon(engine, owner, "talisman_spirit", "test:talisman_spirit")
    duration = next(c for c in spirit.conditions.values() if c.source_definition_id == "system:combat.summon_duration")
    from combat import effect_endings
    assert duration.expires_on == f"START_OF_SLOT_AT:{expiry_round}:{expiry_slot}"
    engine.state.round_number = expiry_round - 1
    effect_endings.sweep(engine, spirit, "START_OF_TURN")
    assert spirit.active
    engine.state.round_number = expiry_round
    effect_endings.sweep(engine, spirit, "START_OF_TURN")
    assert not spirit.active


def test_companions_inherit_the_owners_ask_me_reaction_policy():
    bundle = compile_character(_sheet(["tianxia.subpath.body.bone_monarch.feature.bone_guard_manifestation"], cl=10),
                               actor_id=OWNER, reaction_plan={"ask": True})
    guard = next(row for row in bundle["summons"] if row["summon"]["group"] == "bone_guard")
    assert any(row["name"] == "Guard the Sovereign" and row["ask"] for row in guard["typed_reactions"])


def test_bone_guard_uses_owner_save_totals_including_recorded_proficiency():
    owner = _sheet(["tianxia.subpath.body.bone_monarch.feature.bone_guard_manifestation"], cl=10)
    recorded = {"STR": 6, "DEX": 7, "CON": 8, "INT": 5, "WIS": 6, "CHA": 4}
    owner["ability_scores_and_statistics"]["saving_throws"] = recorded
    bundle = compile_character(owner, actor_id=OWNER)
    guard = next(row for row in bundle["summons"] if row["summon"]["group"] == "bone_guard")
    assert bundle["actor_template"]["saving_throws"] == recorded
    assert guard["actor_template"]["saving_throws"] == recorded


def test_data_driven_uncommanded_movement_follows_owner_before_dodge():
    bundle = compile_character(_sheet(["tianxia.subpath.body.bone_monarch.feature.bone_guard_manifestation"], cl=10),
                               actor_id=OWNER)
    engine = Gate4ControllerEngine(ROOT, match_seed="SUMMON-FOLLOW", typed_bundles=(bundle, foe_bundle()),
        roster_setup={"primary_actor_ids": [OWNER, FOE], "team_by_actor": {OWNER: "team:a", FOE: "team:b"},
                      "starting_positions": {OWNER: {"x": 3, "y": 6}, FOE: {"x": 19, "y": 6}}})
    owner = engine.state.actors[OWNER]
    guard = summons.owned_by(engine, OWNER, "bone_guard")[0]
    summons.summon(engine, owner, "bone_guard", "test:bone_guard")
    owner.position = Position(x=14, y=6)
    before = engine._distance_actor_to_actor(owner, guard)
    engine.state.current_actor_id = guard.entity_id
    guard.movement_remaining_ft = guard.speed_ft
    engine._append_event("TURN_STARTED", "system:test.turn", actor_id=guard.entity_id, payload={"round": 2, "slot": 1})
    assert engine._distance_actor_to_actor(owner, guard) == before
    assert not any(e.event_type == "MOVEMENT_COMMITTED" and e.actor_id == guard.entity_id for e in engine.events)
    summons.on_turn_start(engine, guard)
    after = engine._distance_actor_to_actor(owner, guard)
    assert after < before and after <= 30
    assert any(row.condition_id == "condition:core.dodge" for row in guard.conditions.values())
    assert any(e.event_type == "MOVEMENT_COMMITTED" and e.actor_id == guard.entity_id for e in engine.events)


def test_follow_policy_stays_when_frightened_from_approaching_owner():
    bundle = compile_character(_sheet(["tianxia.subpath.body.bone_monarch.feature.bone_guard_manifestation"], cl=10),
                               actor_id=OWNER)
    engine = Gate4ControllerEngine(ROOT, match_seed="SUMMON-FOLLOW-FRIGHTENED", typed_bundles=(bundle, foe_bundle()),
        roster_setup={"primary_actor_ids": [OWNER, FOE], "team_by_actor": {OWNER: "team:a", FOE: "team:b"},
                      "starting_positions": {OWNER: {"x": 3, "y": 6}, FOE: {"x": 19, "y": 6}}})
    owner, foe = engine.state.actors[OWNER], engine.state.actors[FOE]
    guard = summons.owned_by(engine, OWNER, "bone_guard")[0]
    summons.summon(engine, owner, "bone_guard", "test:bone_guard")
    guard.position, owner.position, foe.position = (Position(x=5, y=6), Position(x=15, y=6), Position(x=20, y=6))
    engine._apply_condition(guard, "condition:typed.frightened", "system:test.frightened", foe.entity_id,
                            expires_on="UNTIL_REMOVED")
    engine.state.current_actor_id = guard.entity_id
    guard.movement_remaining_ft = guard.speed_ft
    before = guard.position
    from combat.summons import move_toward_owner
    move_toward_owner(engine, guard, owner, 30)
    assert guard.position == before
    assert not any(event.event_type == "MOVEMENT_COMMITTED" and event.actor_id == guard.entity_id
                   for event in engine.events)


def test_a_tamer_gets_a_beast_that_needs_no_command():
    assert compile_character(_sheet(["tianxia.talent.beastmastery.mounted_offense"]), actor_id=OWNER)["summons"] == []  # a Rider only
    engine = _engine(["tianxia.talent.beastmastery.beast_tamer_tamer_coercive"], beasts=["tiger"])
    beast = summons.owned_by(engine, OWNER)[0]
    assert beast.display_name == "Tiger" and beast.maximum_hp == 37 and beast.summon["command"] == "free"
    assert not any(".command." in a.source_definition_id for a in engine.action_catalog.values() if a.owner_id == OWNER)
    _turn_of(engine, OWNER)
    engine.end_turn()  # "Giving ordinary commands requires no Action": its own turn, unasked
    assert engine.state.current_actor_id == beast.entity_id and beast.action_available


def test_a_guarding_servant_takes_the_edge_off_a_blow_beside_it():
    from combat import typed_reactions

    engine = _engine(["tianxia.talent.death.corpse_servant_corpse_command", "tianxia.talent.death.deathless_guard_corpse_command"], corpse_servant=1)
    servant, owner = summons.owned_by(engine, OWNER)[0], engine.state.actors[OWNER]
    servant.position = Position(x=owner.position.x, y=owner.position.y + 1)
    foe = engine.state.actors[FOE]
    assert typed_reactions._offer_ally_damaged(engine, owner, foe, 20, 0, FOE) == 20  # not Guarding: no reaction
    engine.state.current_actor_id = servant.entity_id
    servant.action_available = True
    _use(engine, servant.entity_id, ".guard")
    reduced = typed_reactions._offer_ally_damaged(engine, owner, foe, 20, 0, FOE)
    assert max(0, 20 - 28) <= reduced <= 20 - 7 and not servant.reaction_available  # 3d8 + PB at CL 10


def test_the_owner_picks_how_many_come_and_which_beasts(tmp_path):
    import pytest

    from combat.tabletop import ButtonStore, TabletopError

    talents = ["tianxia.talent.beastmastery.beast_tamer_tamer_coercive", "tianxia.talent.death.corpse_servant_corpse_command"]
    options = compile_character(_sheet(talents), actor_id=OWNER)["summon_options"]
    store, pid = ButtonStore(tmp_path), "0123abcd-0000"
    saved = store.save_summons(pid, {"counts": {"corpse_servant": 2}, "beasts": ["tiger", "hawk"]}, options)["summons"]
    assert store.save_summons(pid, {"counts": {"corpse_servant": 1}}, options)["summons"]["beasts"] == ["tiger", "hawk"]  # kept
    bundle = compile_character(_sheet(talents), actor_id=OWNER, summon_plan=saved)
    assert sorted(row["actor_template"]["display_name"] for row in bundle["summons"]) == ["Corpse Servant 1", "Corpse Servant 2", "Hawk", "Tiger"]
    for bad in ({"counts": {"corpse_servant": 5}}, {"counts": {"painted_beast": 1}}, {"beasts": ["dragon"]}):
        with pytest.raises(TabletopError):
            store.save_summons(pid, bad, options)


def test_the_bone_guard_and_specter_use_the_summoners_numbers():
    engine = _engine(["tianxia.subpath.body.bone_monarch.feature.bone_guard_manifestation",
                      "tianxia.tradition.spirit.soul_warden_necromancer.feature.raise_specter"])
    guard = summons.owned_by(engine, OWNER, "bone_guard")[0]
    specter = summons.owned_by(engine, OWNER, "predatory_specter")[0]
    assert guard.armor_class == 18 and guard.maximum_hp == 50 and not guard.active  # 14 + PB, 5 x CL, called by its action
    assert specter.armor_class == 15 and specter.maximum_hp == 24  # the Cultivation save DC, 6 x PB
    strike = engine.action_catalog[guard.action_ids[0]].parameters["typed"]["weapon"]["damage"]
    assert strike == {"count": 2, "sides": 8, "modifier": 2}  # 2d8 + Constitution modifier


def test_a_command_is_worth_what_the_whole_group_does():
    """Fight audit 2026-09-29: four Corpse Servants on one command were valued as one, so a single Bonded Spirit's command
    always won and the servants Dodged all fight."""
    bundle = compile_character(_sheet(["tianxia.talent.death.corpse_servant_corpse_command"]), actor_id=OWNER)
    each = [creature["summon"]["expected_damage"] for creature in bundle["summons"] if creature["summon"]["group"] == "corpse_servant"]
    command = next(a for a in bundle["action_catalog"] if a["display_name"] == "Command Death servants")  # one command for all Death servants
    assert len(each) == 4 and command["parameters"]["expected_damage"] == sum(each) > each[0]


LIVING_PAINTING = "tianxia.subpath.qi.painting_cultivator.feature.living_painting"


def test_living_painting_forms_carry_shared_stats_and_form_bodies():
    """Shared Living Painting statistics (AC 13 + PB, HP 4 x CL, Darkvision 60) with each form's own body:
    Tiger Speed 50, Crane Fly 70 with Hover over a 40-foot walk, Tortoise Large at Speed 25 and AC +2,
    Serpent Climb and Swim 40. The creature data row is the only place these numbers live, so a dropped
    field silently gives the player a walking Crane and a Medium Tortoise."""
    from combat import senses

    bundle = compile_character(_sheet([LIVING_PAINTING]), actor_id=OWNER)
    by_group = {row["summon"]["group"]: row for row in bundle["summons"]}
    assert set(by_group) == {f"living_painting_{form}" for form in ("tiger", "crane", "tortoise", "serpent")}
    for row in by_group.values():
        template = row["actor_template"]
        assert template["maximum_hp"] == 40  # 4 x CL 10
        assert template["armor_class"] == 19 if "tortoise" in row["summon"]["group"] else template["armor_class"] == 17  # 13 + PB (Tortoise +2)
    tiger, crane = by_group["living_painting_tiger"]["actor_template"], by_group["living_painting_crane"]["actor_template"]
    tortoise, serpent = by_group["living_painting_tortoise"]["actor_template"], by_group["living_painting_serpent"]["actor_template"]
    assert tiger["speed_ft"] == 50 and not tiger.get("fly_speed_ft")
    assert crane["speed_ft"] == 40 and crane["fly_speed_ft"] == 70 and crane["hover"] is True
    assert tortoise["speed_ft"] == 25 and tortoise["size_category"] == "Large"
    assert serpent["speed_ft"] == 40 and serpent["climb_speed_ft"] == 40 and serpent["swim_speed_ft"] == 40

    engine = _engine([LIVING_PAINTING])
    crane_actor = summons.owned_by(engine, OWNER, "living_painting_crane")[0]
    serpent_actor = summons.owned_by(engine, OWNER, "living_painting_serpent")[0]
    tortoise_actor = summons.owned_by(engine, OWNER, "living_painting_tortoise")[0]
    assert crane_actor.fly_speed_ft == 70 and crane_actor.hover is True and crane_actor.speed_ft == 40
    assert serpent_actor.climb_speed_ft == 40 and serpent_actor.swim_speed_ft == 40
    assert tortoise_actor.size_category == "Large"
    for form in ("tiger", "crane", "tortoise", "serpent"):
        actor = summons.owned_by(engine, OWNER, f"living_painting_{form}")[0]
        assert senses.of(engine, actor)["darkvision"]["range_ft"] == 60


def test_living_painting_form_abilities_are_typed_effects():
    """Coiling Stroke and the Shell Ward damage reduction as data on the creature's own actions, not the
    dead form_rider/shell_ward_cover kinds the stripped add-on answered: a Serpent hit must carry the
    Strength save (Large or smaller, escape by repeated Strength save) and Shell Ward must carry its
    damage reduction. The Tiger's straight-run Pouncing Stroke and Shell Ward's Half Cover stay parked
    whole-record clauses; this case checks only the live damage and reduction, not their absence."""
    import json

    bundle = compile_character(_sheet([LIVING_PAINTING]), actor_id=OWNER)
    by_group = {row["summon"]["group"]: row for row in bundle["summons"]}

    def strike(group):
        return next(a for a in by_group[group]["action_catalog"] if a["display_name"] == "Painted Strike")

    tiger_hit = strike("living_painting_tiger")["parameters"]["typed"]["effects"][0]["on_hit"]
    assert any(row["type"] == "damage" for row in tiger_hit)  # live Painted Strike damage; Pouncing Stroke stays parked missing

    serpent_hit = strike("living_painting_serpent")["parameters"]["typed"]["effects"][0]["on_hit"]
    coiling = next(row for row in serpent_hit if row.get("type") == "save")
    assert coiling["ability"] == "STR" and coiling["max_size_larger"] == 1
    grip = coiling["on_fail"][0]
    assert grip["condition"] == "grappled" and grip["escape_save"] == "STR"
    assert grip["expires_on"] == "START_OF_SUMMON_OWNER_NEXT_TURN"

    ward = next(row for row in by_group["living_painting_tortoise"]["typed_reactions"] if row["name"] == "Shell Ward")
    assert any(row["type"] == "damage_modifier" for row in ward["effects"])  # live reduction; Half Cover stays parked missing

    # No newly added combat rider may carry the parked clauses by hand (owner GM-rider rule):
    # the creation-time damage choice, Painted Passage and the Serpent strike bar stay missing
    # in the whole-record list instead of being resolved manually in player-facing text.
    living = [a for a in bundle["action_catalog"]
              if ((a.get("parameters") or {}).get("typed") or {}).get("source") == LIVING_PAINTING]
    assert living
    whole = json.dumps(living)
    assert "resolved by hand" not in whole and "Painted Strike damage type: choose" not in whole


def test_serpent_coiling_stroke_grapples_on_a_failed_save_and_the_held_creature_can_repeat_it_to_escape():
    """Gameplay execution of Coiling Stroke through the engine: a Serpent Painted Strike hit that the
    target fails its Strength save against leaves the target Grappled by the Serpent, and the target's
    own Escape grapple Action repeats that Strength save (the printed escape) and frees it on a success.
    Data inspection alone passes even when the save dispatcher, the grapple condition, its escape data
    or its expiry anchor are wrong, which is how the dead form_rider kind looked fine for years."""
    from tests.h1_support import script

    # The victim is a second compiled character, not the native stock foe: a compiled character owns
    # the Escape grapple Action the printed escape is pressed through.
    enemy_id = "actor:factory.enemy"
    bundles = (compile_character(_sheet([LIVING_PAINTING]), actor_id=OWNER),
               compile_character(_sheet([]), actor_id=enemy_id))
    engine = Gate2Engine(ROOT, match_seed="SUMMONS", typed_bundles=bundles,
                         roster_setup={"primary_actor_ids": [OWNER, enemy_id],
                                       "team_by_actor": {OWNER: "team:a", enemy_id: "team:b"},
                                       "starting_positions": {OWNER: {"x": 3, "y": 6}, enemy_id: {"x": 16, "y": 6}}})
    owner, foe = engine.state.actors[OWNER], engine.state.actors[enemy_id]
    serpent = summons.owned_by(engine, OWNER, "living_painting_serpent")[0]
    summons.summon(engine, owner, "living_painting_serpent", "test:serpent")
    foe.position = Position(x=serpent.position.x + 1, y=serpent.position.y)
    foe.saving_throws["STR"] = -20  # the printed save must fail: DC 15 against at most 0
    owner_turns_started = owner.turns_started  # the grip ends at the owner's next turn, stored as that exact-turn token
    engine.state.current_actor_id = serpent.entity_id
    serpent.action_available = True
    script(engine, [20, 6, 6, 6, 6, 1, 1, 1, 1, 1, 1, 1, 1])  # hit, damage dice, then a failing save die
    _use(engine, serpent.entity_id, ".attack0")
    grips = [c for c in foe.conditions.values() if c.condition_id == "condition:typed.grappled"]
    assert grips and grips[0].data.get("escape_save") == "STR"
    # typed_executor.stated_expiry turns the summon row's START_OF_SUMMON_OWNER_NEXT_TURN source name into
    # effect_endings.token("start", owner, turns+1); the condition never stores the source name itself.
    assert grips[0].expires_on == f"START_OF_TURN_AT:{OWNER}:{owner_turns_started + 1}"

    foe.saving_throws["STR"] = 20  # the repeated save must succeed: at least DC 15 on any die
    engine.state.current_actor_id = enemy_id
    foe.action_available = True
    script(engine, [10, 10, 10])
    _use(engine, enemy_id, "escape_grapple")
    assert not any(c.condition_id == "condition:typed.grappled" for c in foe.conditions.values())


def test_shell_ward_reaction_reduces_the_damage_of_a_real_attack_on_an_adjacent_ally():
    """Gameplay execution of Shell Ward through the engine: the foe's real attack on the owner is hit,
    and the Tortoise beside the owner spends its Reaction to cut that damage by its owner's Proficiency
    Bonus. Checking the reaction row alone passes even when the ally-damaged offer never reaches the
    Tortoise, its range check fails, or the reduction is never committed."""
    from tests.h1_support import script

    engine = _engine([LIVING_PAINTING])
    owner, foe = engine.state.actors[OWNER], engine.state.actors[FOE]
    tortoise = summons.owned_by(engine, OWNER, "living_painting_tortoise")[0]
    summons.summon(engine, owner, "living_painting_tortoise", "test:tortoise")
    tortoise.position = Position(x=owner.position.x, y=owner.position.y + 1)
    foe.position = Position(x=owner.position.x + 1, y=owner.position.y)
    engine.state.current_actor_id = FOE
    foe.action_available = True
    candidate = next(c for c in engine.legal_candidates()
                     if c.source_definition_id.endswith(".natural.unarmed_strike") and list(c.target_ids) == [OWNER])
    script(engine, [20] + [4] * 20)  # a hit; the shared foe's unarmed strike is a flat 1 (1+0), so no dice matter
    before = owner.current_hp
    engine.execute_intent(ActionIntent(intent_id="use-shell-ward-target", decision_id=candidate.decision_id,
                                       candidate_id=candidate.candidate_id, state_version=candidate.state_version,
                                       actor_id=FOE, target_ids=candidate.target_ids, destination=candidate.destination))
    wards = [e for e in engine.events if e.event_type == "REACTION_RESOLVED" and e.actor_id == tortoise.entity_id
             and e.payload.get("checkpoint") == "DAMAGE_APPLICATION"]
    # Reduction is min(the owner's Proficiency Bonus 4, the blow's damage 1) = 1 (A2: the shared foe's unarmed strike is 1 damage).
    assert wards and wards[-1].payload.get("reduction") == 1
    assert not tortoise.reaction_available  # once per round: the Reaction is spent
    assert owner.current_hp == before  # the single point of damage is absorbed by the ward
