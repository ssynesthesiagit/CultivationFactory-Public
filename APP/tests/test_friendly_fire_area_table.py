"""Friendly-fire recipient rules through accepted table actions and reloads."""

import pytest

from combat.gate4_adapters import ManualControllerAdapter
from combat.gate5_service import CombatService
from tests.h1_support import ROOT
from tests.tabletop_support import table_fight, LEFT, ALLY, RIGHT
from tests.persistence_support import replays
from tests.r10_fixup_support import cast_sender, commit


def _commit_area_action(table, mid, group_name, destination, reactions=()):
    state = table.state(mid)
    menu = state["menu"]
    groups = [group for group in menu["actions"] if group_name in group["label"]]
    group = next((group for group in groups if group["label"] == group_name), groups[0])
    option = (group["options"][0] if destination is None else
              next((option for option in group["options"] if option.get("destination") == destination), None))
    if destination is None and any("choose a square" in str(o.get("label", "")).lower() for o in group["options"]):
        actor = table.combat._load_session(mid).engine.state.actors[menu["actor_id"]]
        destination = {"x": actor.position.x, "y": actor.position.y, "z": actor.position.z}
        option = None
    if option is None:
        # Current menus defer square choices. The table's exact legacy-square
        # transport still validates the full native candidate through act().
        engine = table.combat._load_session(mid).engine
        candidate = next(c for c in engine.legal_candidates()
                         if c.source_definition_id == group["source_definition_id"] and c.destination
                         and (c.destination.x, c.destination.y, c.destination.z)
                         == (destination["x"], destination["y"], destination.get("z", 0)))
        option = {**candidate.model_dump(mode="json"), "label": candidate.display_name}
    result = table.act(mid, option["candidate_id"], menu["decision_id"], menu["state_version"],
                       state["last_sequence"], list(reactions))
    return result, option


def test_generic_creature_aspect_hits_ally_and_replays_after_reload(tmp_path):
    combat, table, mid = table_fight(tmp_path, ["tianxia.talent.stars.core_stellar_arts"])
    result, option = _commit_area_action(table, mid, "Falling Star", {"x": 4, "y": 2})
    assert result["status"] == "COMMITTED", result

    loaded = CombatService(ROOT, combat.userdata_root)._load_session(mid)
    saves = [event.actor_id for event in loaded.engine.events
             if event.event_type == "SAVE_ROLLED" and "tianxia.talent.stars.core_stellar_arts" in (event.source_definition_id or "")]
    # Bible: Cultivator's Handbook Areas, Targeting & Friendly Fire
    assert set(saves) == {LEFT, ALLY, RIGHT}
    assert replays(loaded)


def test_hostile_area_prompts_only_for_enemy_and_spares_ally_after_reload(tmp_path):
    combat, table, mid = table_fight(tmp_path, ["tianxia.talent.sand.sovereign_desert_cataclysms#burial_of_the_nameless_army"])
    result, option = _commit_area_action(table, mid, "Burial of the Nameless Army", {"x": 4, "y": 2})
    assert result["status"] == "REACTION_REQUIRED", result
    prompt = result["reaction"]
    assert "Right" in prompt["moment"] and "Ally" not in prompt["moment"]
    state = table.state(mid)
    committed = table.act(mid, option["candidate_id"], state["menu"]["decision_id"], state["menu"]["state_version"],
                          state["last_sequence"], [{**prompt["context"], "selection": "USE", "option_ids": [RIGHT]}])
    assert committed["status"] == "COMMITTED", committed

    loaded = CombatService(ROOT, combat.userdata_root)._load_session(mid)
    saves = [event.actor_id for event in loaded.engine.events
             if event.event_type == "SAVE_ROLLED" and "burial_of_the_nameless_army" in (event.source_definition_id or "")]
    assert saves == [RIGHT]  # Printed text: “Hostile creatures of your choice in the area make a Strength saving throw.”
    assert replays(loaded)


@pytest.mark.parametrize("ability,label,destination,phrases", [
    ("tianxia.talent.force.shockwave_action_origin_self_or_anchor_within_60_ft_10_ft_sphere_enemies_only_2_cp", "Shockwave", None,
     ("Strength save", "3d6 Force/Bludgeoning", "pushed 10 feet", "half damage only", "2 CP")),
])
def test_area_recipient_prompt_shows_the_printed_rule(tmp_path, ability, label, destination, phrases):
    combat, table, mid = table_fight(tmp_path, [ability])
    result, _option = _commit_area_action(table, mid, label, destination)
    assert result["status"] == "REACTION_REQUIRED", result
    moment = result["reaction"]["moment"]
    for phrase in phrases:
        assert phrase in moment


def test_enemies_only_plague_asks_no_recipients_and_spares_the_ally(tmp_path):
    # 18_disease.md prints "30-ft sphere, enemies only": every enemy saves, nobody is chosen.
    combat, table, mid = table_fight(tmp_path, ["tianxia.talent.disease.thousand_symptom_plague_world_of_pestilence#thousand_symptom_plague"])
    result, _option = _commit_area_action(table, mid, "Thousand-Symptom Plague", None)
    assert result["status"] == "COMMITTED", result
    loaded = CombatService(ROOT, combat.userdata_root)._load_session(mid)
    saves = [event.actor_id for event in loaded.engine.events
             if event.event_type == "SAVE_ROLLED" and "thousand_symptom_plague" in (event.source_definition_id or "")]
    assert saves and set(saves) == {RIGHT}


def test_chosen_area_can_select_nobody_and_commits_no_saves(tmp_path):
    combat, table, mid = table_fight(tmp_path, ["tianxia.talent.daemonic_cultivation.world_devouring_maw_hell_opens_beneath_the_sect_gate"])
    commit(cast_sender(combat, table, mid, "Demon Seed"))
    result, option = _commit_area_action(table, mid, "World-Devouring Maw", {"x": 4, "y": 2})
    assert result["status"] == "REACTION_REQUIRED", result
    first = result["reaction"]
    answers = [{**first["context"], "selection": "USE", "option_ids": []}]
    for _ in range(12):
        state = table.state(mid)
        result = table.act(mid, option["candidate_id"], state["menu"]["decision_id"],
                           state["menu"]["state_version"], state["last_sequence"], answers)
        if result["status"] == "COMMITTED":
            break
        assert result["status"] == "REACTION_REQUIRED", result
        answers.append({**result["reaction"]["context"], "selection": "DECLINE"})
    assert result["status"] == "COMMITTED", result
    loaded = CombatService(ROOT, combat.userdata_root)._load_session(mid)
    assert not [event for event in loaded.engine.events
                if event.event_type == "SAVE_ROLLED" and "world_devouring_maw" in (event.source_definition_id or "")]
    assert replays(loaded)


@pytest.mark.parametrize("ability,label,destination,expected", [
    ("tianxia.subpath.qi.dust_cultivator.feature.sandstorm_field", "Sandstorm Field", {"x": 4, "y": 2}, {RIGHT}),
    # Bible: Cultivator's Handbook Areas, Targeting & Friendly Fire
    ("tianxia.talent.radiance.sovereign_dawn_arts#world_of_revealed_morning", "World of Revealed Morning", {"x": 3, "y": 7}, {RIGHT}),
    ("tianxia.subpath.qi.iron_cloth_cultivator.feature.silken_prison", "Silken Prison", {"x": 4, "y": 4}, {LEFT, ALLY, RIGHT}),
    ("TAL_BRUTE_EARTHQUAKE_STOMP", "Earthquake Stomp", None, {ALLY, RIGHT}),
    ("tianxia.subpath.body.black_thorn_demon_body.feature.impaling_garden", "Impaling Garden", None, {RIGHT}),
])
def test_effect_recipient_scope_commits_reloads_and_replays(tmp_path, monkeypatch, ability, label, destination, expected):
    # Owner 2026-09-27: round radii use cell centres. Keep the ally beside
    # Silken Prison's aim, rather than diagonally beyond its five-foot radius.
    starts = {'team1': [[3, 4], [4, 3]], 'team2': [[4, 4]]} if ability.endswith('silken_prison') else None
    combat, table, mid = table_fight(tmp_path, [ability], cl=20, ally_talents=[],
                                   starts=starts,
                                   primary="Stamina" if ability.endswith("impaling_garden") else "Qi")
    if ability.endswith("impaling_garden"):
        from tests.tabletop_support import on_hold, HOLD
        from tests.lock2_support import act
        def supply_costs(engine):
            actor = engine.state.actors[LEFT]
            engine._gain_resource(actor, "resource:named.demon_spine", 2, "test:fixture")
        on_hold(monkeypatch, supply_costs)
        assert act(table, mid, HOLD)["status"] == "COMMITTED"
    result, option = _commit_area_action(table, mid, label, destination)
    answers = []
    for _ in range(16):
        if result["status"] == "COMMITTED":
            break
        assert result["status"] == "REACTION_REQUIRED", result
        answers.append({**result["reaction"]["context"], "selection": "DECLINE"})
        state = table.state(mid)
        result = table.act(mid, option["candidate_id"], state["menu"]["decision_id"], state["menu"]["state_version"], state["last_sequence"], answers)
    assert result["status"] == "COMMITTED", result
    if ability.endswith(("sandstorm_field", "world_of_revealed_morning")):
        # Creatures already inside have not entered; the zone triggers on the
        # hostile's next turn start, not when it is created.
        from tests.worker2_support import settle
        for _ in range(3):
            settle(table, mid, table.state(mid)["menu"]["end_turn"])
            if table.state(mid)["menu"]["actor_id"] == RIGHT:
                break
        else:
            pytest.fail("Right did not start a turn inside the zone")
    loaded = CombatService(ROOT, combat.userdata_root)._load_session(mid)
    saves = {event.actor_id for event in loaded.engine.events if event.event_type == "SAVE_ROLLED" and ability in event.source_definition_id}
    assert saves == expected
    if ability.endswith("sandstorm_field"):
        assert loaded.engine.state.actors[ALLY].current_hp == loaded.engine.state.actors[ALLY].maximum_hp
        assert any(event.event_type == "DAMAGE_COMMITTED" and event.target_ids == (RIGHT,) and ability in event.source_definition_id for event in loaded.engine.events)
    assert replays(loaded)


@pytest.mark.parametrize("automatic", [True, False])
def test_an_area_of_creatures_you_choose_harms_enemies_only(tmp_path, automatic):
    ability = "tianxia.talent.void.core_void_nullification#collapsing_gap"
    combat, table, mid = table_fight(tmp_path, [ability], ask=not automatic, ally_talents=[])
    if automatic:
        real = combat.controller
        group = next(group for group in table.state(mid)["menu"]["actions"] if "Collapsing Gap" in group["label"])

        class AreaController:
            def choose_primary_action(self, context):
                return ManualControllerAdapter(lambda _: (group["options"][0]["candidate_id"], ())).choose_primary_action(context)

            def __getattr__(self, name):
                return getattr(real, name)

        combat.controller = AreaController()
        combat.set_controller_mode(mid, actor_id=LEFT, controller_mode="LOCAL_AUTO")
        result = table.auto_step(mid, 0, [])
    else:
        result, option = _commit_area_action(table, mid, "Collapsing Gap", {"x": 4, "y": 2})
        prompt = result["reaction"]
        assert [row["id"] for row in prompt["choice"]["options"]] == [RIGHT]
        state = table.state(mid)
        result = table.act(mid, option["candidate_id"], state["menu"]["decision_id"], state["menu"]["state_version"], state["last_sequence"],
                           [{**prompt["context"], "selection": "USE", "option_ids": [RIGHT]}])
    assert result["status"] == "COMMITTED", result
    loaded = CombatService(ROOT, combat.userdata_root)._load_session(mid)
    saves = [event.actor_id for event in loaded.engine.events if event.event_type == "SAVE_ROLLED" and ability in event.source_definition_id]
    assert saves == [RIGHT]


@pytest.mark.parametrize("phrase,expected", [
    ("Hostile creatures in the area make Constitution saving throws.", {RIGHT}),
    # Bible: Cultivator's Handbook Areas, Targeting & Friendly Fire
    ("Creatures in the area make Constitution saving throws.", {ALLY, RIGHT}),
    ("Each creature in the area makes a Constitution saving throw.", {LEFT, ALLY, RIGHT}),
])
@pytest.mark.parametrize("shape", ["sphere", "cone", "line"])
def test_legacy_area_save_follows_roster_unless_print_restricts_or_includes(tmp_path, phrase, expected, shape):
    from combat import typed_executor as te

    combat, _, mid = table_fight(tmp_path, ["tianxia.talent.radiance.core_solar_exorcism_arts"])
    engine = combat._load_session(mid).engine
    actor = engine.state.actors[LEFT]
    action = next(action for action in engine.action_catalog.values()
                  if action.owner_id == LEFT and "dawn_cleansing_wave" in action.source_definition_id)
    # Probe the legacy save's own roster, not Dawn Wave's separate reviewed
    # hostile packet. Supply all possible subjects to test the save's filter.
    save = {"type": "save", "ability": "con", "recipient_text": phrase,
            "on_fail": [], "on_success": []}
    typed = {**action.parameters["typed"], "area": {"shape": shape, "size_ft": 30}, "effects": [save]}
    ctx = te.Context(engine, actor, action, None, typed,
                     list(engine.state.actors.values()), None, {})
    te.block_save(ctx, save)
    assert {event.actor_id for event in engine.events if event.event_type == "SAVE_ROLLED"} == (
        expected - {LEFT} if shape in {"cone", "line"} else expected)
