"""Count work at fight creation, exercise saved weapon options, prove the opening turn starts once, and prove rebinding a reloaded engine preserves the committed fight."""

from collections import Counter
import json
from pathlib import Path
from unittest.mock import patch
import zipfile

import pytest

from combat import factory_compiler, gate4_engine
from combat.canonical import canonical_sha256
from combat.factory_compiler import compile_character
from combat.fight_setup import SOURCE
from combat.gate2_runtime_models import ActionIntent, FightSetupTask
from combat.gate3_reducer import canonical_state_sha256
from combat.gate5_service import CombatService, FACTORY_ACTOR_PREFIX
from tests.generic_reactions_support import FOE, foe_bundle
from tests.h1_support import ME, sheet


ROOT = Path(__file__).resolve().parents[1]
PROJECTS = ("a0000001", "b0000002")
ACTORS = tuple(FACTORY_ACTOR_PREFIX + pid for pid in PROJECTS)


@pytest.fixture(scope="module")
def fight(tmp_path_factory):
    service = CombatService(ROOT, tmp_path_factory.mktemp("fight-start"))
    for pid, weapon in zip(PROJECTS, ("dao", "bi_shou")):
        sheet = {
            "identity": {"key_ability": "INT", "name": pid, "cultivation_level": 1, "proficiency_bonus": 2},
            "ability_scores_and_statistics": {
                "abilities": [{"ability": a, "score": 10, "modifier": 0} for a in ("STR", "DEX", "CON", "INT", "WIS", "CHA")],
                "armor_class": {"base_value": 12}, "hit_points": {"maximum": 20},
                "primary_resource": {"name": "Qi", "maximum": 8}, "speed": {"walking_ft": 30},
            },
            "equipment": [{"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon." + weapon}]}}],
        }
        folder = service.combatant_library.install_root / pid
        folder.mkdir(parents=True)
        with zipfile.ZipFile(folder / "current.zip", "w") as archive:
            archive.writestr("Tianxia_Owner_Character_Sheet_v1.json", json.dumps(sheet))

    service.tabletop_maps.save({
        "map_id": "weapon-yard", "display_name": "Weapon yard", "width_squares": 8, "height_squares": 8,
        "walls": [], "starts": {"team1": [[3, 4]], "team2": [[4, 4]]},
    })
    with (
        patch.object(service, "_factory_owner_sheet", wraps=service._factory_owner_sheet) as build_sheet,
        patch.object(factory_compiler, "compile_character", wraps=factory_compiler.compile_character) as compile_fighter,
        patch.object(factory_compiler, "register_bundle", wraps=factory_compiler.register_bundle) as register_bundle,
    ):
        match = service.create_factory_match(
            project_ids=[PROJECTS[0]], opponent_actor_ids=[ACTORS[1]],
            arena_id="battlefield:map.weapon-yard", match_seed="TWO-WEAPON-OWNERS",
        )
    calls = {
        "sheet": Counter(call.args[0] for call in build_sheet.call_args_list),
        "compile": Counter(call.kwargs["actor_id"] for call in compile_fighter.call_args_list),
        "validation": Counter(call.args[2]["actor_id"] for call in register_bundle.call_args_list),
    }
    return service, match["match_id"], calls


@pytest.mark.parametrize(("phase", "owners"), [
    pytest.param("sheet", PROJECTS, id="sheet"), pytest.param("compile", ACTORS, id="compile"),
    pytest.param("validation", ACTORS, id="validation"),
])
def test_fight_start_builds_each_fighter_once(fight, phase, owners):
    _, _, calls = fight
    assert calls[phase] == Counter(owners)


def _offers_attack(engine, sources, target):
    return any(candidate.source_definition_id in sources and candidate.target_ids == (target,)
               for candidate in engine.action_candidates_for_sources(sources))


def test_each_fighter_can_attack_with_the_other_fighters_weapon_while_holding_it(fight):
    service, match_id, _ = fight
    engine = service.persistence.load_match(match_id).engine
    own_weapon = {b["actor_id"]: b["weapons"][0]["owner_action"] for b in engine.typed_bundle_documents}
    for turn, holder in enumerate(engine.state.initiative_order):
        assert engine.state.current_actor_id == holder
        owner = next(aid for aid in ACTORS if aid != holder)
        borrowed = {action.source_definition_id for action in engine.action_catalog.values()
                    if action.owner_id == holder and action.parameters.get("requires_held_weapon") == own_weapon[owner]}

        assert borrowed
        assert not _offers_attack(engine, borrowed, owner)
        engine._apply_condition(engine.state.actors[owner], "condition:typed.disarmed", "test:disarm", holder,
                                expires_on="UNTIL_REMOVED", data={"disables_action": own_weapon[owner], "held_by": holder})
        assert _offers_attack(engine, borrowed, owner)
        if turn == 0:
            end = next(c for c in engine.legal_candidates() if c.kind == "END_TURN")
            engine.execute_intent(ActionIntent(intent_id="test:next-fighter", decision_id=end.decision_id,
                                               candidate_id=end.candidate_id, actor_id=holder,
                                               state_version=end.state_version, target_ids=end.target_ids))


MARK = "test_opening_turn_count"


@pytest.mark.parametrize("pending_setup", [False, True], ids=["ordinary", "pending_setup"])
def test_opening_actor_receives_turn_start_once(tmp_path, monkeypatch, pending_setup):
    calls = []
    real_turn_started = gate4_engine.turn_started

    def on_start(engine, actor):
        real_turn_started(engine, actor)
        calls.append((engine.state.match_id, actor.entity_id))
        actor.turn_flags[MARK] = actor.turn_flags.get(MARK, 0) + 1

    monkeypatch.setattr(gate4_engine, "turn_started", on_start)
    if pending_setup:
        def collect(engine):
            actor = engine.state.actors[engine.state.current_actor_id]
            return (FightSetupTask(actor_id=actor.entity_id, source_id=actor.action_ids[0]),)

        monkeypatch.setattr("combat.fight_setup.collect", collect)
        monkeypatch.setattr("combat.fight_setup.resolve_ask_initiative", lambda *args: True)

    service = CombatService(ROOT, tmp_path)
    view = service.create_match(encounter_id=service.catalog()["encounters"][0]["stable_id"],
                                display_name="Opening turn", match_seed="OPENING-TURN", control_modes={})
    match_id = view["match_id"]
    opener = view["state"]["current_actor_id"]
    if pending_setup:
        session = service.persistence.load_match(match_id)
        assert calls == []
        setup, = session.engine.legal_candidates()
        assert setup.source_definition_id == SOURCE
        intent = ActionIntent(intent_id="test:finish-setup", decision_id=setup.decision_id,
                              candidate_id=setup.candidate_id, state_version=setup.state_version,
                              actor_id=setup.actor_id, target_ids=setup.target_ids, option_ids=setup.option_ids)
        session.submit_intent(intent, primary_decision_record=None, reaction_provider=None)

    assert calls == [(match_id, opener)]
    reopened = CombatService(ROOT, tmp_path)
    state = reopened.persistence.load_match(match_id).engine.state
    replay = reopened.replay(match_id)
    assert state.actors[opener].turn_flags[MARK] == replay["state"]["actors"][opener]["turn_flags"][MARK] == 1
    assert [e["actor_id"] for e in replay["events"] if e["event_type"] == "TURN_STARTED"] == [opener]
    assert calls == [(match_id, opener)]


def test_immediate_opening_uses_owner_setup_prefight_and_sheet_preset(tmp_path):
    """The opening turn starts after genesis setup, the prefight cast and the sheet preset.

    Public-record fixture: Karmic Sight is a compiled Concentration prefight buff
    (1 Qi, up to 10 minutes) and the Body-Conducted Impact rider's damage setting
    is the live sheet-preset action recorded_sheet_presets applies at genesis.
    The lineage-gift and root-opening add-ons this case used before STRIPALL no
    longer compile a preset or a turn-start effect, so the ordering is now read
    from the genesis placement and pool, the prefight Concentration stamp, the
    preset condition stamp and the TURN_STARTED sequence.
    """
    owner = "actor:factory.opening"
    qi = "resource:core.qi"
    starting_qi = 5
    placed = {"x": 5, "y": 6}
    character = sheet(
        ["tianxia.talent.force.body_conducted_impact_1_turn_on_melee_hit_1_cp", "tianxia.talent.karma.karmic_sight_action_60_ft_conc_10_min_1_cp"],
        cl=10, primary="Qi",
        kit={"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon.bi_shou",
                                          "name": "Bi Shou (Dagger)", "quantity": 1}]}},
    )
    character["ability_scores_and_statistics"]["initiative"] = {"bonus": 30}
    bundle = compile_character(character, actor_id=owner)
    karmic, = (o["action_id"] for o in bundle["prefight"]["options"]
               if o["name"] == "Karmic Sight" and o["concentration"])
    preset_row, = (a for a in bundle["action_catalog"]
                   if (spec := (a.get("parameters") or {}).get("attack_modifier_setting"))
                   and spec.get("modifier") == "tianxia.talent.force.body_conducted_impact_1_turn_on_melee_hit_1_cp"
                   and spec.get("field") == "damage" and spec.get("value") == "force")
    preset = preset_row["source_definition_id"]
    preset_family = preset_row["parameters"]["attack_modifier_setting"]["family"]
    service = CombatService(ROOT, tmp_path)
    session = service.persistence.create_match(
        match_seed="OPENING-AFTER-SETUP", typed_bundles=(service._with_prefight(bundle, {owner: [karmic]}), foe_bundle()),
        roster_setup={"primary_actor_ids": [owner, FOE], "team_by_actor": {owner: "team:a", FOE: "team:b"},
                      "starting_positions": {owner: {"x": 3, "y": 6}},
                      "settings_presets_v1": {owner: [preset]}, "participant_control_modes": {owner: "LOCAL_AUTO"}},
        genesis_setup={owner: {"placement": placed, "resources": {qi: starting_qi}}},
    )

    opening, = (e for e in session.engine.events if e.event_type == "TURN_STARTED")
    assert opening.actor_id == owner
    actor = session.engine.state.actors[owner]
    assert (actor.position.x, actor.position.y) == (placed["x"], placed["y"])
    assert actor.resources[qi] == starting_qi - 1  # genesis set the pool, then the prefight cast paid 1 Qi
    assert actor.concentration is not None
    assert actor.concentration.source_definition_id == karmic
    preset_condition, = (c for c in actor.conditions.values()
                         if c.condition_id == "condition:typed.attack_modifiers"
                         and c.data.get("family") == preset_family
                         and c.data.get("modifier") == "tianxia.talent.force.body_conducted_impact_1_turn_on_melee_hit_1_cp")
    assert preset_condition.data.get("damage") == "force"
    assert actor.concentration.started_sequence < preset_condition.applied_sequence < opening.sequence


def test_binding_preserves_committed_fight_and_journal(tmp_path):
    sword = "tianxia.mortal.weapon.jian"
    character = sheet(
        [],
        primary="Qi", cl=15,
        kit={"starting_kit": {"items": [{"item_id": sword, "name": "Jian", "quantity": 1}]}},
    )
    character["ability_scores_and_statistics"]["initiative"] = {"bonus": 30}
    service = CombatService(ROOT, tmp_path)
    bundle = compile_character(character, actor_id=ME)
    arena = service.factory_arenas(include_retired=True)["battlefield:factory_pillar_arena"]
    door = {"id": 1, "kind": "door", "x": 4, "y": 6, "interaction": "simple_door",
            "door_open": 0, "door_locked": 0, "door_jammed": 0}
    session = service.persistence.create_match(
        match_seed="BIND-SAVED-FIGHT", typed_bundles=(bundle, foe_bundle()), battlefield={**arena, "map_objects": [door]},
        roster_setup={"primary_actor_ids": [ME, FOE], "team_by_actor": {ME: "team:a", FOE: "team:b"},
                      "starting_positions": {ME: {"x": 3, "y": 6}, FOE: {"x": 8, "y": 6}}},
    )
    engine = session.engine
    actor = engine.state.actors[ME]
    assert actor.equipment_readiness[bundle["carrying"]["starting_loadout"]["primary_weapon"]] == 1
    assert engine.state.objects["object:map.1"].component["door_open"] == 0
    committed_hash = canonical_state_sha256(engine.state)
    committed_sequence = engine.state.event_sequence

    reloaded = CombatService(ROOT, tmp_path).persistence.load_match(session.match_id).engine
    assert canonical_state_sha256(reloaded.state) == committed_hash
    assert reloaded.state.event_sequence == committed_sequence
    assert "system:door.open.free" in reloaded.action_catalog
    assert (door["x"], door["y"]) in reloaded.grid.blocked

    history = canonical_sha256([e.model_dump(mode="json") for e in reloaded.events])
    reloaded._bind_engine()
    assert canonical_state_sha256(reloaded.state) == committed_hash
    assert reloaded.state.event_sequence == committed_sequence
    assert canonical_sha256([e.model_dump(mode="json") for e in reloaded.events]) == history
