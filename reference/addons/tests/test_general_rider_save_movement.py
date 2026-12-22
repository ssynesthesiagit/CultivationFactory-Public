"""General source recipes, printed table outcomes, and persisted ownership.

The live-ability tests compile real source records into ordinary Factory
characters and use TabletopService decisions.  Only dice are controlled;
neither effect results nor committed state are mocked.
"""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path

import pytest

from factory_authoring.rider_patterns_save_movement import convert


def _printed_rule(key: str, start: str, end: str) -> str:
    """Text from start up to end in the shipped rules text, read at run time (never pasted here)."""
    text = json.loads((Path(__file__).resolve().parents[1] / "authority" / "typed_mechanics" / "rules_text.json").read_text(encoding="utf-8"))[key]
    at = text.index(start)
    return text[at:text.index(end, at)]


ROOT = Path(__file__).resolve().parents[1]
ANCHOR = "tianxia.talent.chains.heavenly_anchor"
CAGE = "TAL_MAGMA_OBSIDIAN_CAGE"
STEP = "TAL_SWORD_SWORD_QI_STEP"
LASH = "WATER_BASE_WATER_LASH"
THROW = "tianxia.talent.gravity.weight_borrowing_throw"


@pytest.fixture(scope="module")
def corpus():
    from tools.build_typed_mechanics_authority import build, source_texts

    return build(include_general_riders=False), source_texts()


@pytest.mark.parametrize("mid,pattern", [
    (ANCHOR, "repeat_save_end_turn"), (CAGE, "repeat_save_end_turn"),
    ("TAL_DARK_BLINDFOLD", "repeat_save_end_turn"),
    ("TAL_MAGMA_MAGMA_PRISON", "repeat_save_end_turn"),
    (STEP, "movement_no_opportunity_attacks"), (LASH, "movement_no_opportunity_attacks"),
])
def test_real_source_conversion_is_precise_pure_and_idempotent(corpus, mid, pattern):
    authority, sources = corpus
    reviewed = copy.deepcopy(authority["mechanics"][mid])
    before = copy.deepcopy(reviewed)
    if mid == "TAL_DARK_BLINDFOLD":
        # auto/dark already reviewed the recipe's result. Exercise the old
        # input as well, retaining purity, conversion receipt and idempotence.
        condition = before["effects"][0]["on_fail"][0]
        assert condition["repeat_save"] == {"ability": "WIS", "when": "end"}
        assert convert(before, sources[mid]) == (before, [])
        del condition["repeat_save"]
        before["riders"].append(_printed_rule("TAL_DARK_BLINDFOLD", "The creature repeats the saving throw", ".") + ".")
    if mid in (ANCHOR, "TAL_MAGMA_MAGMA_PRISON"):
        # The reviewed row already types this repeat save (Chains 09-29; the
        # Lightning merge 10-31 removed only the duplicate printed sentence).
        # The reviewed row itself must need no conversion.
        condition = before["effects"][0]["on_fail"][0]
        assert condition["repeat_save"]["when"] == "end"
        assert convert(before, sources[mid]) == (before, [])
        # Exercise the recipe on the pre-typed shape, which still prints the sentence.
        del condition["repeat_save"]
        before["riders"].append(re.search(r"At the end of each of its turns[^.]*\.", sources[mid]).group(0))
    if mid == LASH:
        # A2WATER (10-10) retyped this row to the native water_lash_shift choice,
        # which the caster answers and which provokes no Opportunity Attacks by
        # itself. The current row must need no conversion. The pre-10-10
        # forced_movement shape still exercises the recipe.
        movement = before["effects"][0]["on_hit"][1]["effects"][0]
        assert movement["type"] == "water_lash_shift"
        assert convert(before, sources[mid]) == (before, [])
        before["effects"][0]["on_hit"][1]["effects"] = [{
            "type": "forced_movement", "applies_to": "target", "flat": 5, "distance_ft": 5,
            "duration": "instant", "origin": "elements-review",
            "evidence": "If the target is already Soaked, you may move it 5 feet into a legal unoccupied space after the hit (no Opportunity Attacks)."}]
        before["riders"].append("This forced movement does not provoke Opportunity Attacks.")
    unconverted = copy.deepcopy(before)
    changed, records = convert(before, sources[mid])
    assert before == unconverted and authority["mechanics"][mid] == reviewed
    assert len(records) == 1 and records[0]["pattern"] == pattern
    if mid in (ANCHOR, "TAL_MAGMA_MAGMA_PRISON", "TAL_DARK_BLINDFOLD"):
        assert changed == reviewed
    if mid == LASH:
        assert changed["effects"][0]["on_hit"][1]["effects"][0]["no_opportunity_attacks"] is True
    removed = records[0]["rider"]
    assert changed["riders"] == [r for r in before["riders"] if r != removed]
    assert records[0]["path"].startswith("/riders/") and records[0]["effect_paths"]
    again, second = convert(changed, sources[mid])
    assert again == changed and second == []


@pytest.mark.parametrize('mid,ability', [('TAL_DEATH_MORTALITY_SEAL', 'CON'), ('TAL_DEATH_SOUL_HOOK', 'CHA')])
def test_reviewed_death_save_replaces_the_obsolete_conversion(corpus, mid, ability):
    authority, sources = corpus
    original = authority['mechanics'][mid]
    assert 'at the end of each of its turns' in sources[mid]
    effect = original['effects'][0]['on_fail'][0]
    assert effect['type'] == 'ongoing'
    assert effect['repeat_save']['ability'] == ability
    assert effect['repeat_save'].get('when', 'end') == 'end'
    assert convert(original, sources[mid]) == (original, [])


def test_reviewed_gravity_throw_replaces_the_obsolete_no_oa_receipt(corpus):
    from combat import ext
    from combat.ext.gravity import weight_borrowing_throw

    authority, sources = corpus
    original = authority['mechanics'][THROW]
    assert 'forced movement and does not provoke Opportunity Attacks' in sources[THROW]
    ext.effects()
    assert ext._HOOKS['after_save_resolved'].count(weight_borrowing_throw) == 1
    assert convert(original, sources[THROW]) == (original, [])


def test_repeat_recipe_rejects_ambiguous_or_different_saves(corpus):
    data, sources = corpus
    baseline = data["mechanics"][ANCHOR]
    source = sources[ANCHOR]
    for mutate in (
        lambda m: m["effects"][0].update(ability="STR_OR_DEX"),
        lambda m: m["effects"][0].update(on_fail=[]),
        lambda m: m["effects"][0]["on_fail"].append({"type": "condition", "condition": "blinded"}),
        lambda m: m["effects"].append(copy.deepcopy(m["effects"][0])),
        lambda m: m["effects"][0]["on_fail"][0].update(repeat_save={"ability": "CHA", "when": "start"}),
        lambda m: m["effects"][0]["on_fail"][0].update(repeat_save={"ability": "WIS", "when": "end"}),
    ):
        original = copy.deepcopy(baseline)
        mutate(original)
        changed, records = convert(original, source)
        assert changed == original and not records
    altered = source.replace("repeats the Charisma saving throw", "repeats the Wisdom saving throw")
    assert convert(baseline, altered) == (baseline, [])


@pytest.mark.parametrize("save_word", ["save", "saving throw"])
def test_repeat_recipe_preserves_explicit_named_save_ability(corpus, save_word):
    data, _ = corpus
    original = copy.deepcopy(data["mechanics"][ANCHOR])
    rider = (f"At the end of each of its turns, the target repeats the Strength {save_word}, "
             "ending the effect on itself on a success.")
    original["riders"] = [rider]
    assert original["effects"][0]["ability"].upper() == "CHA"
    assert convert(original, rider) == (original, [])
    # The reviewed CHA repeat save is typed, and a Strength rider must not overwrite it;
    # the Strength input is the pre-typed shape.
    original["effects"][0]["on_fail"][0].pop("repeat_save", None)
    original["effects"][0]["ability"] = "STR"
    changed, records = convert(original, rider)
    assert len(records) == 1 and not changed["riders"]
    assert changed["effects"][0]["on_fail"][0]["repeat_save"] == {"ability": "STR", "when": "end"}


@pytest.mark.parametrize("mid", [
    "TAL_DUAL_WIELDING_DIZZYING_COMBINATION",  # missing speed condition, not a repeatable effect
    "TAL_FLOWING_RIVER_CURRENT_CARRIES_THE_ALLY",  # other creature, Reaction, scoped exemption
    "TAL_SCOUNDREL_CUT_AND_RUN",  # source-target-only immunity, no represented step
    "TAL_DRUNKEN_STYLE_BROKEN_GOURD_RECOVERY",  # movement after a successful reroll
    "TAL_SCOUNDREL_FANCY_FOOTWORK",  # size qualification absent from typed movement
    "TAL_LIGHTNING_RIDE_THE_RETURN_STROKE",  # specific visible route is still unresolved
    "TAL_WRESTLING_THE_HOLD_HEAVEN_COULD_NOT_ESCAPE",  # multiple conditions, choice of save
])
def test_unsupported_real_cases_remain_riders(corpus, mid):
    data, sources = corpus
    original = data["mechanics"][mid]
    assert convert(original, sources[mid]) == (original, [])


def test_source_fragment_or_scoped_immunity_cannot_certify_global_movement(corpus):
    data, sources = corpus
    original = copy.deepcopy(data["mechanics"][STEP])
    source = sources[STEP]
    original["riders"][0] += " from the target"
    source = source.replace("does not provoke opportunity attacks", "does not provoke opportunity attacks from the target")
    assert convert(original, source) == (original, [])
    original = copy.deepcopy(data["mechanics"][LASH])
    original["effects"].append({"type": "movement", "applies_to": "self", "distance_ft": 5})
    assert convert(original, sources[LASH]) == (original, [])


@pytest.fixture(scope="module")
def converted_authority(corpus, tmp_path_factory):
    data, sources = corpus
    converted = copy.deepcopy(data)
    for mid, mechanic in converted["mechanics"].items():
        converted["mechanics"][mid] = convert(mechanic, sources.get(mid, ""))[0]
    path = tmp_path_factory.mktemp("general-rider-authority") / "authority.json"
    path.write_text(json.dumps(converted), encoding="utf-8")
    return path


@pytest.fixture
def runtime(monkeypatch, converted_authority):
    from combat import factory_compiler
    from tests import h1_support

    monkeypatch.setattr(factory_compiler, "TYPED_AUTHORITY", converted_authority)
    h1_support._load_mechanics.cache_clear()
    yield
    h1_support._load_mechanics.cache_clear()


def _send(table, mid, state, candidate_id, *, pick=None):
    menu, answers = state["menu"], []
    for _ in range(16):
        result = table.act(mid, candidate_id, menu["decision_id"], menu["state_version"], state["last_sequence"], answers)
        if result["status"] == "COMMITTED":
            return result
        assert result["status"] == "REACTION_REQUIRED", result
        prompt = result["reaction"]
        answer = {**prompt["context"], "selection": "DECLINE", "option_ids": []}
        if prompt.get("choice"):
            options = [o["id"] for o in prompt["choice"]["options"]]
            if pick in options:
                answer.update(selection="USE", option_ids=[pick])
            elif pick is None:
                answer.update(selection="USE", option_ids=options[:1])
        answers.append(answer)
    pytest.fail("the table did not complete its bounded decision prompts")


def _act(table, mid, source, *, pick=None):
    state = table.state(mid)
    menu = state["menu"]
    if source == "end":
        candidate_id = menu["end_turn"]
    else:
        group = next(g for g in menu["actions"] if source in g["source_definition_id"] or source == g["label"])
        candidate_id = group["options"][0]["candidate_id"]
    return _send(table, mid, state, candidate_id, pick=pick)


def _turn(table, mid, actor_id):
    for _ in range(12):
        if table.state(mid)["menu"]["actor_id"] == actor_id:
            return
        assert _act(table, mid, "end")["status"] == "COMMITTED"
    pytest.fail("the requested actor's turn did not arrive")


def _reload(tmp_path, mid):
    from combat.gate5_service import CombatService
    from combat.tabletop_service import TabletopService

    service = CombatService(ROOT, tmp_path)
    session = service._load_session(mid)
    assert session.mechanical.replay()["status"] == "PASS"
    assert json.loads(json.dumps(session.engine.state.model_dump(mode="json"))) == session.engine.state.model_dump(mode="json")
    return session.engine, TabletopService(service, tmp_path)


@pytest.mark.parametrize("mid,condition_name,ability", [(ANCHOR, "anchored", "CHA"), (CAGE, "restrained", "DEX")])
def test_real_repeat_save_table_casts_keep_dc_holder_turn_and_other_caster(runtime, monkeypatch, tmp_path, mid, condition_name, ability):
    from combat.gate4_engine import Gate4ControllerEngine
    from tests import test_tabletop_hunt6 as table_support
    from tests.h1_support import script

    LEFT, ALLY, RIGHT = table_support.LEFT, table_support.ALLY, table_support.RIGHT
    original_sheet, sheet_calls = table_support.sheet, []
    def unequal_dc_sheet(*args, **kwargs):
        document = original_sheet(*args, **kwargs)
        sheet_calls.append(1)
        if len(sheet_calls) == 2:
            document["ability_scores_and_statistics"]["technique_save_dc"] = 23
        return document
    monkeypatch.setattr(table_support, "sheet", unequal_dc_sheet)
    outcome = {LEFT: 1, ALLY: 1}
    original_save = Gate4ControllerEngine._roll_save
    def roll_save(engine, subject, stat, dc, source, *args, **kwargs):
        action = engine.action_catalog.get(source)
        if subject.entity_id == RIGHT and action is not None and source.endswith(mid):
            script(engine, [outcome.get(action.owner_id, 1)] * 8)
        return original_save(engine, subject, stat, dc, source, *args, **kwargs)
    monkeypatch.setattr(Gate4ControllerEngine, "_roll_save", roll_save)

    combat, table, fight_id = table_support.table_fight(tmp_path, [mid])
    assert _act(table, fight_id, mid)["status"] == "COMMITTED"
    engine, table = _reload(tmp_path, fight_id)
    def held(engine):
        return [c for c in engine.state.actors[RIGHT].conditions.values()
                if c.condition_id == "condition:typed." + condition_name and c.source_definition_id.endswith(mid)]
    first = held(engine)
    assert len(first) == 1 and first[0].source_actor_id == LEFT
    assert first[0].data["repeat_save"] == {"ability": ability, "when": "end", "dc": 16}
    assert not any(c.condition_id == first[0].condition_id for c in engine.state.actors[ALLY].conditions.values())
    first_id = first[0].instance_id
    _turn(table, fight_id, ALLY)
    assert _act(table, fight_id, mid)["status"] == "COMMITTED"
    engine, table = _reload(tmp_path, fight_id)
    assert {c.source_actor_id for c in held(engine)} == {LEFT, ALLY}
    assert {c.data["repeat_save"]["dc"] for c in held(engine)} == {16, 23}

    # Failure at the holder's next end turn leaves both independent casts.
    _turn(table, fight_id, RIGHT)
    assert _act(table, fight_id, "end")["status"] == "COMMITTED"
    engine, table = _reload(tmp_path, fight_id)
    assert len(held(engine)) == 2
    outcome[LEFT] = 20
    _turn(table, fight_id, RIGHT)
    assert _act(table, fight_id, "end")["status"] == "COMMITTED"
    engine, _ = _reload(tmp_path, fight_id)
    left = held(engine)
    assert len(left) == 1 and left[0].source_actor_id == ALLY and left[0].data["repeat_save"]["dc"] == 23
    removals = [e for e in engine.events if e.event_type == "CONDITION_REMOVED" and e.payload.get("instance_id") == first_id]
    assert len(removals) == 1 and removals[0].payload.get("repeat_save") is True
    assert removals[0].payload["checkpoint"] == "END_OF_TURN" and removals[0].target_ids == (RIGHT,)


def test_unowned_conditions_do_not_acquire_repeat_saves(runtime, monkeypatch, tmp_path):
    from tests.test_tabletop_hunt6 import table_fight, on_hold, HOLD, LEFT, ALLY, RIGHT

    _, table, fight_id = table_fight(tmp_path, [], ally_talents=[])
    on_hold(monkeypatch, lambda e: e._apply_condition(e.state.actors[RIGHT], "condition:typed.anchored",
            "test:ordinary_anchor", ALLY, expires_on="UNTIL_REMOVED"))
    assert _act(table, fight_id, HOLD)["status"] == "COMMITTED"
    _turn(table, fight_id, RIGHT)
    assert _act(table, fight_id, "end")["status"] == "COMMITTED"
    engine, _ = _reload(tmp_path, fight_id)
    held = [c for c in engine.state.actors[RIGHT].conditions.values() if c.source_definition_id == "test:ordinary_anchor"]
    assert len(held) == 1 and "repeat_save" not in held[0].data
    assert not any(e.event_type == "SAVE_ROLLED" and e.source_definition_id == "test:ordinary_anchor" for e in engine.events)
    assert not any(ANCHOR in action_id for action_id in engine.state.actors[LEFT].action_ids)


def _move(table, mid, x, y):
    state = table.state(mid)
    movement = next(m for m in state["menu"]["moves"] if m["destination"]["x"] == x and m["destination"]["y"] == y
                    and not m["destination"].get("z"))
    return _send(table, mid, state, movement["candidate_id"])


def test_printed_sword_step_moves_now_without_oa_and_later_walk_provokes(runtime, tmp_path):
    from combat.gate2_runtime_models import Position
    from tests.test_tabletop_hunt6 import table_fight, LEFT, RIGHT

    combat, table, fight_id = table_fight(tmp_path, [STEP], ask=True, ally_talents=[])
    before = combat._load_session(fight_id).engine.state.actors[LEFT].movement_remaining_ft
    assert _act(table, fight_id, STEP, pick="cell:2,4")["status"] == "COMMITTED"
    engine, table = _reload(tmp_path, fight_id)
    mover, enemy = engine.state.actors[LEFT], engine.state.actors[RIGHT]
    assert mover.position == Position(x=2, y=4) and mover.movement_remaining_ft == before
    assert enemy.reaction_available and not mover.turn_flags.get("oa_free_ft") and not mover.turn_flags.get("disengaged")
    assert not any(e.event_type == "ATTACK_ROLLED" and e.actor_id == RIGHT for e in engine.events)
    assert _move(table, fight_id, 3, 4)["status"] == "COMMITTED"
    assert _move(table, fight_id, 2, 4)["status"] == "COMMITTED"
    engine, _ = _reload(tmp_path, fight_id)
    assert not engine.state.actors[RIGHT].reaction_available
    assert any(e.event_type == "ATTACK_ROLLED" and e.actor_id == RIGHT and e.target_ids == (LEFT,) for e in engine.events)


def test_visible_step_excludes_hidden_destination_without_filtering_later_walks(runtime, monkeypatch, tmp_path):
    from combat.tabletop import TabletopMapStore
    from tests.test_tabletop_hunt6 import table_fight

    original_save = TabletopMapStore.save
    def screened_map(store, document, *args, **kwargs):
        # A sight-only screen is physically traversable by ordinary movement.
        document = {**document, "walls": [{"shape": "rect", "points": [[2, 3], [3, 6]],
                                          "filled": True, "blocks": "sight"}]}
        return original_save(store, document, *args, **kwargs)
    monkeypatch.setattr(TabletopMapStore, "save", screened_map)
    combat, table, fight_id = table_fight(tmp_path, [STEP], ask=True, ally_talents=[])
    state = table.state(fight_id)
    assert any(m["destination"]["x"] == 1 and m["destination"]["y"] == 4 for m in state["menu"]["moves"])
    group = next(g for g in state["menu"]["actions"] if STEP in g["source_definition_id"])
    cid = group["options"][0]["candidate_id"]
    before = combat._load_session(fight_id).engine.state.model_dump(mode="json")
    paused = table.act(fight_id, cid, state["menu"]["decision_id"], state["menu"]["state_version"], state["last_sequence"], [])
    assert paused["status"] == "REACTION_REQUIRED"
    offered = [option["id"] for option in paused["reaction"]["choice"]["options"]]
    assert "cell:1,4" not in offered and "cell:3,3" in offered
    assert combat._load_session(fight_id).engine.state.model_dump(mode="json") == before
    assert _send(table, fight_id, state, cid, pick="decline")["status"] == "COMMITTED"
    _, table = _reload(tmp_path, fight_id)
    assert any(m["destination"]["x"] == 1 and m["destination"]["y"] == 4 for m in table.state(fight_id)["menu"]["moves"])


@pytest.mark.parametrize("setup,destination", [("flight", "cell:3,4,1"), ("invisible_blocker", "cell:4,4")])
def test_visible_step_preserves_native_altitude_and_observed_occupancy(runtime, monkeypatch, tmp_path, setup, destination):
    from combat.gate2_runtime_models import Position
    from tests.test_tabletop_hunt6 import table_fight, on_hold, HOLD, LEFT, RIGHT

    combat, table, fight_id = table_fight(tmp_path, [STEP], ask=True, ally_talents=[])
    def prepare(engine):
        if setup == "flight":
            # Native capability setup; the actual step still uses the printed
            # Sword ability, its accepted choice and the native flight path.
            engine._apply_condition(engine.state.actors[LEFT], "condition:typed.flight", "test:flight", LEFT,
                                    expires_on="UNTIL_REMOVED", data={"fly_speed_ft": 30, "flight_hover": 1})
        else:
            engine._apply_condition(engine.state.actors[RIGHT], "condition:typed.invisible", "test:invisible", RIGHT,
                                    expires_on="UNTIL_REMOVED")
    on_hold(monkeypatch, prepare)
    assert _act(table, fight_id, HOLD)["status"] == "COMMITTED"
    state = table.state(fight_id)
    xyz = (3, 4, 1) if setup == "flight" else (4, 4, 0)
    assert any((m["destination"]["x"], m["destination"]["y"], m["destination"].get("z", 0)) == xyz
               for m in state["menu"]["moves"])
    group = next(g for g in state["menu"]["actions"] if STEP in g["source_definition_id"])
    cid = group["options"][0]["candidate_id"]
    before = combat._load_session(fight_id).engine.state.model_dump(mode="json")
    paused = table.act(fight_id, cid, state["menu"]["decision_id"], state["menu"]["state_version"], state["last_sequence"], [])
    assert paused["status"] == "REACTION_REQUIRED"
    assert destination in {o["id"] for o in paused["reaction"]["choice"]["options"]}
    assert combat._load_session(fight_id).engine.state.model_dump(mode="json") == before
    assert _send(table, fight_id, state, cid, pick=destination)["status"] == "COMMITTED"
    engine, _ = _reload(tmp_path, fight_id)
    actor = engine.state.actors[LEFT]
    if setup == "flight":
        assert actor.position == Position(x=3, y=4, z=1)
    else:
        # The menu cannot disclose an invisible occupant. Native execution
        # discovers contact and stops safely before entering its actual cell.
        assert actor.position == Position(x=3, y=4)
        assert Position.model_validate(actor.turn_flags["unseen_blockers"][RIGHT]) == Position(x=4, y=4)
    assert actor.movement_remaining_ft == before["actors"][LEFT]["movement_remaining_ft"]


def test_printed_water_lash_moves_only_already_soaked_target_without_oa(runtime, monkeypatch, tmp_path):
    from combat.gate2_rolls import DeterministicRollAuthority
    from combat.gate2_runtime_models import Position
    from tests.test_tabletop_hunt6 import table_fight, LEFT, ALLY, RIGHT

    def fixed_die(roller, sides):
        count = roller.counter
        roller.counter += 1
        return (19 if sides == 20 else 1), count
    monkeypatch.setattr(DeterministicRollAuthority, "_die", fixed_die)
    _, table, fight_id = table_fight(tmp_path, [LASH], ally_talents=[])
    assert _act(table, fight_id, LASH)["status"] == "COMMITTED"
    engine, table = _reload(tmp_path, fight_id)
    assert engine.state.actors[RIGHT].position == Position(x=4, y=4)
    _turn(table, fight_id, LEFT)  # the first action spent this turn, so start another
    assert _act(table, fight_id, "end")["status"] == "COMMITTED"
    _turn(table, fight_id, LEFT)
    before = engine.state.actors[LEFT].movement_remaining_ft
    # The optional Water Lash choice is answered with the destination under test.
    assert _act(table, fight_id, LASH, pick="step:5,4")["status"] == "COMMITTED"
    engine, _ = _reload(tmp_path, fight_id)
    assert engine.state.actors[RIGHT].position == Position(x=5, y=4)
    assert engine.state.actors[LEFT].movement_remaining_ft == before
    assert engine.state.actors[LEFT].reaction_available and engine.state.actors[ALLY].reaction_available
    moves = [e for e in engine.events if e.event_type == "MOVEMENT_COMMITTED" and e.target_ids == () and e.actor_id == RIGHT]
    assert any(e.payload.get("forced") and e.payload["cost_ft"] == 0 for e in moves)
    assert not any(e.event_type == "REACTION_WINDOW_OPENED" and e.payload.get("checkpoint") == "LEAVE_REACH" for e in engine.events)


def test_nonowner_ordinary_movement_still_provokes(runtime, tmp_path):
    from tests.test_tabletop_hunt6 import table_fight, LEFT, RIGHT

    _, table, fight_id = table_fight(tmp_path, [], ally_talents=[])
    assert _move(table, fight_id, 2, 4)["status"] == "COMMITTED"
    engine, _ = _reload(tmp_path, fight_id)
    assert not engine.state.actors[RIGHT].reaction_available
    assert any(e.event_type == "ATTACK_ROLLED" and e.actor_id == RIGHT and e.target_ids == (LEFT,) for e in engine.events)
    assert not any(STEP in key for key in engine.state.actors[LEFT].action_ids)
