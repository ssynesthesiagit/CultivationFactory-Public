"""Sword Saint activation registers hit damage instead of hurting its caster."""
import pytest
from tests.hunt12_support import ME, FOE, STAMINA, candidate, fight, hit_dice, reload, send

SWORD = "tianxia.subpath.body.kensei.feature.sword_saint_incarnation"


@pytest.mark.parametrize("auto", [False, True])
@pytest.mark.parametrize("option", ["Deny Reactions", "Reduce Speed"])
def test_activation_and_first_hit_survive_table_reload(tmp_path, monkeypatch, auto, option):
    combat, table, mid = fight(tmp_path, [SWORD, "TAL_IRON_FIST_IRON_FIST_TRAINING"], dc=18)
    # riders/c7 (merge de0c0817) asks for the reach result after a failed save,
    # not at activation; one state/zone plug-in replaces the old typed options.
    chosen = candidate(combat, mid, lambda c: c.display_name == "Sword Saint Incarnation")
    before = combat._load_session(mid).engine.state.actors[ME]
    hp, stamina = before.current_hp, before.resources[STAMINA]
    if auto:
        combat.set_controller_mode(mid, actor_id=ME, controller_mode="LOCAL_AUTO")
    result = send(combat, table, mid, chosen, auto=auto)
    assert result["status"] == "COMMITTED"
    engine = reload(tmp_path, mid)
    assert engine.state.actors[ME].current_hp == hp
    assert engine.state.actors[ME].resources[STAMINA] == stamina - 7
    assert any(c.condition_id == "condition:typed.state.sword_saint_incarnation"
               for c in engine.state.actors[ME].conditions.values())
    assert not any(e.event_type == "DAMAGE_COMMITTED" and ME in e.target_ids for e in engine.events)
    hit_dice(monkeypatch)
    chosen = candidate(combat, mid, lambda c: ".natural.iron_fist" in c.source_definition_id and "#" not in c.source_definition_id and tuple(c.target_ids) == (FOE,))
    assert send(combat, table, mid, chosen, auto=auto)["status"] == "COMMITTED"
    engine = reload(tmp_path, mid)
    bonus = [e for e in engine.events if e.event_type == "DAMAGE_ROLLED" and e.payload.get("expression") == "3d8+0"]
    assert len(bonus) == 1 and bonus[0].target_ids == (FOE,)

    # The owner chooses separately when the enemy starts its turn in reach.
    # Keep both old option cases, now at the printed failed-save checkpoint.
    combat.set_controller_mode(mid, actor_id=ME, controller_mode="MANUAL")
    hit_dice(monkeypatch, save_roll=1)
    chosen = candidate(combat, mid, lambda c: c.kind.value == "END_TURN")
    before = combat._load_session(mid).engine.state.model_dump(mode="json")
    result = send(combat, table, mid, chosen)
    assert result["status"] == "REACTION_REQUIRED"
    prompt = result["reaction"]
    assert prompt["context"]["reaction_source_id"] == "choice:needle.path_results.sword_saint"
    assert prompt["context"]["reactor_id"] == ME
    assert "Sword Saint Incarnation" in prompt["moment"] and "failed its save" in prompt["moment"]
    assert {o["id"] for o in prompt["choice"]["options"]} == {"No Reactions", "Speed -10"}
    assert combat._load_session(mid).engine.state.model_dump(mode="json") == before
    assert send(combat, table, mid, chosen)["reaction"] == prompt
    selected = "No Reactions" if option == "Deny Reactions" else "Speed -10"
    answer = {**prompt["context"], "selection": "USE", "option_ids": [selected]}
    assert send(combat, table, mid, chosen, [answer])["status"] == "COMMITTED"
    engine = reload(tmp_path, mid)
    foe = engine.state.actors[FOE]
    assert engine.state.current_actor_id == FOE
    assert engine.state.actors[ME].resources[STAMINA] == stamina - 7
    reach_damage = [e for e in engine.events if e.event_type == "DAMAGE_ROLLED"
                    and e.payload.get("expression") == "3d8+0" and e.target_ids == (FOE,)]
    assert len(reach_damage) == 2  # one hit rider, one independent failed reach save
    if option == "Deny Reactions":
        rows = [c for c in foe.conditions.values() if c.condition_id == "condition:typed.reaction_denied"]
        assert not any(m.target_field == "speed_ft" and m.value == -10 for m in foe.modifiers.values())
    else:
        rows = [m for m in foe.modifiers.values() if m.target_field == "speed_ft" and m.value == -10]
        assert not any(c.condition_id == "condition:typed.reaction_denied" for c in foe.conditions.values())
    assert len(rows) == 1
    if option == "Deny Reactions":
        assert rows[0].expires_on == f"START_OF_TURN_AT:{FOE}:{foe.turns_started + 1}"
        stored_id = rows[0].instance_id
    else:
        # A Speed reduction is filed under the creature that applied it: the
        # Sword Saint, whose reach ran the save, not the enemy whose turn it is.
        # "Until the start of its next turn" is the enemy's turn, so the row
        # names that turn exactly instead of the native source-turn expiry.
        assert rows[0].source_actor_id == ME
        assert rows[0].expires_on == f"START_OF_TURN_AT:{FOE}:{foe.turns_started + 1}"
        stored_id = rows[0].modifier_id
    from tests.lock2_support import act

    assert act(table, mid, "end")["status"] == "COMMITTED"
    foe = reload(tmp_path, mid).state.actors[FOE]
    assert stored_id in {**foe.conditions, **foe.modifiers}
    # Passing the next save avoids a second failed-save choice and must remove
    # the previous result, replacing it only with the printed 5-foot slowdown.
    monkeypatch.undo()  # restore the saving-roll helper before scripting success
    hit_dice(monkeypatch, save_roll=20)
    assert act(table, mid, "end")["status"] == "COMMITTED"
    foe = reload(tmp_path, mid).state.actors[FOE]
    assert stored_id not in {**foe.conditions, **foe.modifiers}
    assert not any(c.condition_id == "condition:typed.reaction_denied" for c in foe.conditions.values())
    assert [m.value for m in foe.modifiers.values() if m.target_field == "speed_ft"] == [-5]


GOLDEN = "tianxia.subpath.body.goruden.feature.golden_aura"


def test_golden_aura_failed_save_asks_path_results_menu(tmp_path, monkeypatch):
    # The same path_results handler serves Golden Aura's hostile start-of-turn
    # Wisdom save: the owner picks one printed result, state waits for the pick.
    combat, table, mid = fight(tmp_path, [GOLDEN], dc=18)
    chosen = candidate(combat, mid, lambda c: c.display_name == "Golden Aura")
    assert send(combat, table, mid, chosen)["status"] == "COMMITTED"
    hit_dice(monkeypatch, save_roll=1)
    chosen = candidate(combat, mid, lambda c: c.kind.value == "END_TURN")
    before = combat._load_session(mid).engine.state.model_dump(mode="json")
    result = send(combat, table, mid, chosen)
    assert result["status"] == "REACTION_REQUIRED"
    prompt = result["reaction"]
    assert prompt["context"]["reaction_source_id"] == "choice:needle.path_results.golden_aura"
    assert "Golden Aura" in prompt["moment"] and "failed its Wisdom save" in prompt["moment"]
    assert {o["id"] for o in prompt["choice"]["options"]} == {
        "Disadvantage on its next attack", "Cannot benefit from Invisible", "No Reactions"}
    assert combat._load_session(mid).engine.state.model_dump(mode="json") == before
    answer = {**prompt["context"], "selection": "USE", "option_ids": ["No Reactions"]}
    assert send(combat, table, mid, chosen, [answer])["status"] == "COMMITTED"
    foe = reload(tmp_path, mid).state.actors[FOE]
    assert any(c.condition_id == "condition:typed.reaction_denied" for c in foe.conditions.values())


def test_path_results_fallback_prompt_names_no_ability(monkeypatch):
    # A path_results row with no prompt/name (Heaven-Breaking Knuckle's shape)
    # falls back to the triggering action's name, never a hard-coded ability.
    from types import SimpleNamespace

    from combat import needle, path_numbers, typed_executor

    seen, applied = {}, []

    def fake_ask(engine, intent, checkpoint, chooser, choice_id, options, **kw):
        seen.update(choice_id=choice_id, prompt=kw.get("prompt"))
        return [options[0]]

    monkeypatch.setattr(needle, "ask", fake_ask)
    monkeypatch.setattr(typed_executor, "run_effects",
                        lambda ctx, effects: applied.extend(effects))
    ctx = SimpleNamespace(
        engine=SimpleNamespace(state=SimpleNamespace(event_sequence=0)),
        intent=None, actor=SimpleNamespace(entity_id=ME),
        target=SimpleNamespace(entity_id=FOE, display_name="Ogre"),
        action=SimpleNamespace(display_name="Iron Fist Strike"))
    row = {"type": "path_results", "family": "heaven_breaking_knuckle", "count": 1,
           "options": [{"label": "Push 15 Feet", "effects": [{"type": "forced_movement"}]}]}
    path_numbers.choose_results(ctx, row)
    assert seen["choice_id"] == "choice:needle.path_results.heaven_breaking_knuckle"
    assert seen["prompt"] == "Iron Fist Strike: choose 1 result for Ogre."
    assert applied == [{"type": "forced_movement"}]
