"""Shaping an area with its talents, what it does to those inside, round areas, and hiding (owner 2026-09-27: "numbing
darkness isnt showing up in actions, also pure darkness and pitch black should be usable together with any of the
darknesses like numbing or hungry. also i dont see a way to do a stealth check"; "all the aoes are square and im pretty
sure a number of them are radious not square"). combat/factory_compiler.py _zone_shapes, combat/zones.py _shaped and
sync_inside, combat/stealth.py, combat/typed_executor.py in_area."""

import json
import zipfile
from pathlib import Path

import pytest

from combat import factory_compiler, player_text, stealth, zones
from combat.factory_compiler import compile_character
from combat.gate2_runtime_content import AN
from combat.gate2_runtime_models import ActionIntent, Position
from combat.gate4_context import build_decision_context
from combat.gate4_engine import Gate4ControllerEngine
from tests.lighting_darkness_support import use_printed_rules_file
from tests.test_zones import SHEET

ROOT = Path(__file__).resolve().parents[1]
ME = "actor:factory.nightshade"
QI = "resource:core.qi"


def _sheet() -> dict:
    return {**SHEET, "spheres_and_talents": {"sphere_record_ids": ["tianxia.sphere.dark"], "learned_talent_record_ids": [
        "DARK_BASE_DARKNESS", "TAL_DARK_NUMBING_DARKNESS", "TAL_DARK_PURE_DARKNESS", "TAL_DARK_PITCH_BLACK", "TAL_DARK_HUNGRY_DARKNESS"]}}


def _fight(me_at=(3, 6), foe_at=(10, 6)) -> Gate4ControllerEngine:
    engine = Gate4ControllerEngine(ROOT, match_seed="DARK", typed_bundles=(compile_character(_sheet(), actor_id=ME),),
                                   roster_setup={"primary_actor_ids": [ME, AN], "team_by_actor": {ME: "team:a", AN: "team:b"},
                                                 "starting_positions": {ME: {"x": me_at[0], "y": me_at[1]}, AN: {"x": foe_at[0], "y": foe_at[1]}}})
    engine.state.current_slot_index = engine.state.initiative_order.index(ME)
    engine.state.current_actor_id = ME
    engine._system_start_turn()
    return engine


def _do(engine, name, at=None):
    candidate = next(c for c in engine.legal_candidates() if c.display_name.split(" at ")[0] == name
                     and (at is None or (c.destination is not None and (c.destination.x, c.destination.y) == at)))
    engine.execute_intent(ActionIntent(intent_id=name, decision_id=candidate.decision_id, candidate_id=candidate.candidate_id,
                                       state_version=candidate.state_version, actor_id=ME, target_ids=candidate.target_ids,
                                       destination=candidate.destination))


def _names(engine) -> set[str]:
    return {c.display_name.split(" at ")[0] for c in engine.legal_candidates()}


def test_each_darkness_talent_and_pitch_black_pairs_are_one_free_choice_not_dozens_of_abilities():
    bundle = compile_character(_sheet(), actor_id=ME)
    names = {row["display_name"] for row in bundle["action_catalog"]}
    assert {"Shape Darkness: Numbing Darkness", "Shape Darkness: Pure Darkness", "Shape Darkness: Hungry Darkness",
            "Shape Darkness: Pure Darkness + Numbing Darkness", "Shape Darkness: Pure Darkness + Hungry Darkness",
            "Shape Darkness: plain Darkness"} <= names
    assert not any(name.startswith("Darkness + Numbing") or name.startswith("Darkness + Hungry") for name in names)
    pair = next(row for row in bundle["action_catalog"] if row["display_name"] == "Shape Darkness: Pure Darkness + Numbing Darkness")
    assert pair["parameters"]["shape_costs"] == {QI: 1}  # Pitch Black's 1 CP
    darkness = next(row for row in bundle["action_catalog"] if row["display_name"] == "Darkness")
    assert darkness["parameters"]["typed"]["zone_spec"]["default_shape"] == ["TAL_DARK_HUNGRY_DARKNESS"]


def test_pure_and_numbing_darkness_together_weigh_on_those_inside_until_they_leave():
    engine = _fight()
    me, foe = engine.state.actors[ME], engine.state.actors[AN]
    _do(engine, "Shape Darkness: Pure Darkness + Numbing Darkness")
    qi = me.resources[QI]
    _do(engine, "Darkness", at=(10, 6))
    assert me.resources[QI] == qi - 1
    [zone] = zones.typed_zones(engine)
    assert zone.trigger_profile["talents"] == ["Pure Darkness", "Numbing Darkness"]
    effects = [c for c in foe.conditions.values() if c.condition_id == zones.ZONE_EFFECT]
    assert {c.data["name"] for c in effects} == {"Pure Darkness", "Numbing Darkness"} and zones.muffled(engine, foe)
    assert engine._roll_save(foe, "DEX", 10, "test").mode == "DISADVANTAGE"
    assert engine._roll_save(foe, "WIS", 10, "test").mode == "NORMAL"
    start, foe.position = foe.position, Position(x=18, y=6)  # out of the 15-foot radius
    zones.on_moved(engine, foe, start, foe.position)
    assert not [c for c in foe.conditions.values() if c.condition_id == zones.ZONE_EFFECT]
    assert engine._roll_save(foe, "DEX", 10, "test").mode == "NORMAL"


def test_the_effect_ends_with_the_concentration_that_holds_the_darkness():
    engine = _fight()
    _do(engine, "Shape Darkness: Numbing Darkness")
    _do(engine, "Darkness", at=(10, 6))
    foe = engine.state.actors[AN]
    assert any(c.condition_id == zones.ZONE_EFFECT for c in foe.conditions.values())
    engine._end_concentration(engine.state.actors[ME], "TEST")
    assert not zones.typed_zones(engine) and not any(c.condition_id == zones.ZONE_EFFECT for c in foe.conditions.values())


def test_a_sphere_is_round():
    engine = _fight()
    _do(engine, "Shape Darkness: plain Darkness")
    _do(engine, "Darkness", at=(12, 7))
    [zone] = zones.typed_zones(engine)
    cells = {(cell.x, cell.y) for cell in zone.affected_cells}
    assert {(15, 7), (12, 10), (14, 9), (13, 9)} <= cells  # 15 ft out along a side, 10 ft on a diagonal
    assert (15, 10) not in cells and (15, 8) not in cells  # the square's corners are outside the circle
    assert len(cells) == 29


def test_hide_only_out_of_sight_and_it_ends_with_an_attack_or_a_search():
    engine = _fight()
    assert "Hide" not in _names(engine)  # in plain view of the foe
    _do(engine, "Shape Darkness: plain Darkness")
    _do(engine, "Darkness", at=(3, 6))  # on itself: magical darkness hides it
    engine._system_start_turn()
    assert "Hide" in _names(engine)
    me, foe = engine.state.actors[ME], engine.state.actors[AN]
    _do(engine, "Hide")
    iid = stealth.hidden(me)
    if iid is None:  # the check failed on this seed: hide again next turn until it lands
        for _ in range(6):
            engine._system_start_turn()
            _do(engine, "Hide")
            if stealth.hidden(me):
                break
    iid = stealth.hidden(me)
    assert iid is not None and me.conditions[iid].data["stealth_total"] >= stealth.HIDE_DC
    assert "Hide" not in _names(engine)
    assert stealth.search(engine, foe, 40, "test") == [ME]  # a +40 Perception finds it, even with Disadvantage
    assert stealth.hidden(me) is None


def test_stepping_into_plain_view_ends_hiding():
    engine = _fight()
    me = engine.state.actors[ME]
    engine._apply_condition(me, stealth.HIDDEN, "test", ME, expires_on="UNTIL_REMOVED", data={"stealth_total": 20})
    zones.on_moved(engine, me, me.position, me.position)
    assert stealth.hidden(me) is None  # nothing hides it from the foe


def test_the_built_in_ai_is_not_offered_hiding_or_shaping_but_a_player_is():
    from combat.gate4_policy import PolicyLibrary

    engine = _fight()
    _do(engine, "Shape Darkness: plain Darkness")
    _do(engine, "Darkness", at=(3, 6))
    engine._system_start_turn()
    policy, _ = PolicyLibrary(ROOT).for_actor(ME)
    names = lambda context: {row.display_name.split(" at ")[0] for row in context.legal_candidates}  # noqa: E731
    ai = build_decision_context(engine, policy, for_ai=True)
    player = build_decision_context(engine, policy, include_item_actions=True)
    assert "Hide" in names(player) and "Shape Darkness: Numbing Darkness" in names(player)
    assert not {"Hide", "Search"} & names(ai) and not any(name.startswith("Shape ") for name in names(ai))


def test_hide_in_darkness_hides_in_your_own_darkness_and_moving_inside_it_keeps_you_hidden():
    sheet = _sheet()
    sheet["spheres_and_talents"]["learned_talent_record_ids"].append("TAL_DARK_HIDE_IN_DARKNESS")
    bundle = compile_character(sheet, actor_id=ME)
    hide = next(row for row in bundle["action_catalog"] if row["display_name"] == "Hide")
    assert hide["parameters"]["hide_inside"] == "Darkness"
    engine = _fight()
    me = engine.state.actors[ME]
    _do(engine, "Shape Darkness: plain Darkness")
    _do(engine, "Darkness", at=(3, 6))
    assert stealth.can_hide(engine, me, "Darkness") and stealth.in_own_area(engine, me, "Darkness")
    engine._apply_condition(me, stealth.HIDDEN, "test", ME, expires_on="UNTIL_REMOVED", data={"stealth_total": 20, "inside": "Darkness"})
    start, me.position = me.position, Position(x=4, y=6)
    zones.on_moved(engine, me, start, me.position)
    assert stealth.hidden(me) is not None


def _augmented_fight():
    from combat.gate4_engine import Gate4ControllerEngine as Engine

    sheet = _sheet()
    sheet["spheres_and_talents"]["learned_talent_record_ids"] += ["TAL_DARK_GREATER_DARKNESS", "TAL_DARK_PERSISTENT_DARKNESS"]
    engine = Engine(ROOT, match_seed="AUG", typed_bundles=(compile_character(sheet, actor_id=ME),),
                    roster_setup={"primary_actor_ids": [ME, AN], "team_by_actor": {ME: "team:a", AN: "team:b"},
                                  "starting_positions": {ME: {"x": 3, "y": 6}, AN: {"x": 10, "y": 6}}})
    engine.state.current_slot_index = engine.state.initiative_order.index(ME)
    engine.state.current_actor_id = ME
    engine._system_start_turn()
    return engine


def test_any_number_of_augments_on_one_use_each_paid_and_only_the_chosen_combination_is_offered():
    engine = _augmented_fight()
    me = engine.state.actors[ME]
    # Not chosen yet: the ability and each single augment, as before.
    assert {"Darkness", "Darkness + Greater Darkness", "Darkness + Persistent Darkness"} <= _names(engine)
    assert "Darkness + Greater Darkness + Persistent Darkness" not in _names(engine)
    _do(engine, "Augment Darkness: Greater Darkness")
    _do(engine, "Augment Darkness: Persistent Darkness")
    names = _names(engine)
    assert "Darkness + Greater Darkness + Persistent Darkness" in names
    assert not {"Darkness", "Darkness + Greater Darkness", "Darkness + Persistent Darkness"} & names
    _do(engine, "Shape Darkness: plain Darkness")
    qi = me.resources[QI]
    _do(engine, "Darkness + Greater Darkness + Persistent Darkness", at=(10, 6))
    assert me.resources[QI] == qi - 3  # 1 + 2 CP
    [zone] = zones.typed_zones(engine)
    assert zone.radius_cells == 6 and not zone.concentration_link and me.concentration is None  # 30 ft; no Concentration
    _do(engine, "Augment Darkness: no augments (clears all of them)")
    engine._system_start_turn()  # its Action was spent on the Darkness
    assert "Darkness" in _names(engine) and "Darkness + Greater Darkness" not in _names(engine)


def test_clearsight_keeps_its_own_darkness_talents_off_the_caster_but_not_off_a_foe():
    from combat.gate4_engine import Gate4ControllerEngine as Engine

    sheet = _sheet()
    sheet["spheres_and_talents"]["learned_talent_record_ids"] += ["TAL_DARK_CLEARSIGHT"]
    bundle = compile_character(sheet, actor_id=ME)
    assert bundle["clearsight"] == ["Darkness"]
    engine = Engine(ROOT, match_seed="CLEAR", typed_bundles=(bundle,),
                    roster_setup={"primary_actor_ids": [ME, AN], "team_by_actor": {ME: "team:a", AN: "team:b"},
                                  "starting_positions": {ME: {"x": 3, "y": 6}, AN: {"x": 5, "y": 6}}})
    engine.state.current_slot_index = engine.state.initiative_order.index(ME)
    engine.state.current_actor_id = ME
    engine._system_start_turn()
    _do(engine, "Shape Darkness: Pure Darkness + Numbing Darkness")
    _do(engine, "Darkness", at=(4, 6))  # both of them inside
    me, foe = engine.state.actors[ME], engine.state.actors[AN]
    assert not any(c.condition_id == zones.ZONE_EFFECT for c in me.conditions.values())
    assert {c.data["name"] for c in foe.conditions.values() if c.condition_id == zones.ZONE_EFFECT} == {"Pure Darkness", "Numbing Darkness"}


# --------------------------------------------------------------------------- Clearsight at the table (owner playtest round 24)
DARKNESS_KIT = ["DARK_BASE_DARKNESS", "TAL_DARK_PURE_DARKNESS", "TAL_DARK_HUNGRY_DARKNESS", "TAL_DARK_PITCH_BLACK",
                "TAL_DARK_GREATER_DARKNESS", "TAL_DARK_PERSISTENT_DARKNESS"]
MELD_SOURCE = "TAL_DARK_MELD"  # the source a table-granted Meld is filed under (its Concentration is held on the same one)


def _install(root, project, sheet):
    """The portable character sheet a factory match is built from."""
    folder = root / "portable_characters" / project
    folder.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(folder / "current.zip", "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("Tianxia_Owner_Character_Sheet_v1.json", json.dumps(sheet))


def _darkness_at_the_table(tmp_path, *, clearsight, running_meld, meld_concentration=False):
    """A real table fight: Tabik Damu's Darkness shaped as Pure Darkness + Hungry Darkness and cast over himself.
    The compiled character can pick Clearsight before the fight. The stale-bundle cases reproduce the older
    playtest's self-grant through the Meld effect, after all journaled commands: the table has no command to
    add this grant to a fighter whose sealed bundle does not own Clearsight."""
    from combat.ext import docket_senses
    from combat.gate5_service import CombatService, FACTORY_ACTOR_PREFIX

    actor, foe = FACTORY_ACTOR_PREFIX + "tabik", FACTORY_ACTOR_PREFIX + "foe"
    learned = DARKNESS_KIT + ([MELD_SOURCE, "TAL_DARK_CLEARSIGHT", "TAL_DARK_PERSISTENT_MELD"] if clearsight else [])
    sheet = {**SHEET, "identity": {**SHEET["identity"], "name": "Tabik Damu"},
             "spheres_and_talents": {"sphere_record_ids": ["tianxia.sphere.dark"], "learned_talent_record_ids": learned}}
    _install(tmp_path, "tabik", sheet)
    _install(tmp_path, "foe", SHEET)
    combat = CombatService(ROOT, tmp_path)
    combat.tabletop_maps.save({"map_id": "clearsight", "display_name": "Clearsight Yard",
                              "width_squares": 8, "height_squares": 8,
                              "starts": {"team1": [[3, 6]], "team2": [[4, 5]]}})
    picks = []
    if clearsight and running_meld:
        name = "Meld: Clearsight" if meld_concentration else "Meld: Clearsight (Persistent)"
        picks = [next(row["action_id"] for row in combat.factory_prefight_options("tabik")["options"] if row["name"] == name)]
    mid = combat.create_factory_match(project_ids=["tabik"], opponent_actor_ids=[foe], match_seed="MMX84",
                                      control_modes={actor: "MANUAL", foe: "MANUAL"},
                                      arena_id="battlefield:map.clearsight", prefight={actor: picks, foe: []})["match_id"]
    session = combat._load_session(mid)
    engine = session.engine

    def cast(name, at=None):
        candidate = next(c for c in engine.legal_candidates() if c.display_name.split(" at ")[0] == name
                         and (at is None or (c.destination is not None and (c.destination.x, c.destination.y) == at)))
        session.mechanical.execute_intent(ActionIntent(
            intent_id=name, decision_id=candidate.decision_id, candidate_id=candidate.candidate_id,
            state_version=candidate.state_version, actor_id=candidate.actor_id, target_ids=candidate.target_ids,
            destination=candidate.destination))

    if engine.state.current_actor_id != actor:
        cast("End turn")  # one opponent; follow the saved initiative to Tabik's turn
    assert engine.state.current_actor_id == actor
    cast("Augment Darkness: Greater Darkness")
    cast("Augment Darkness: Persistent Darkness")
    cast("Shape Darkness: Pure Darkness + Hungry Darkness")
    cast("Darkness + Greater Darkness + Persistent Darkness", at=(4, 6))  # he is inside his own Darkness

    if running_meld and not clearsight:
        # Keep the existing live-session coverage without writing an intent on top of unjournaled state.
        me = engine.state.actors[actor]
        if meld_concentration:
            engine._start_concentration(me, MELD_SOURCE)
        docket_senses.meld_set(type("Grant", (), {"engine": engine, "actor": me, "source": MELD_SOURCE})(),
                               {"talent": "TAL_DARK_CLEARSIGHT", "name": "Clearsight", "concentration": meld_concentration})
    return mid, actor, foe, engine


def _inside_readings(engine, actor_id):
    return sorted(str(c.data.get("reading") or c.data.get("name")) for c in engine.state.actors[actor_id].conditions.values()
                  if c.condition_id == zones.ZONE_EFFECT)


def _darkness_zone(engine):
    """The Darkness he made, not the battlefield terrain the table also carries."""
    return next(zone for zone in zones.typed_zones(engine) if zone.source_definition_id != "system:battlefield.terrain")


def test_clearsight_leaves_the_caster_untouched_even_in_a_fight_compiled_before_the_talent(tmp_path):
    """Owner playtest round 24: "Tabik Damu is inside Pure Darkness: Wisdom (Perception) checks relying on hearing
    have Disadvantage" while Meld: Clearsight was active. The immunity used to be decided by a display-name list
    compiled into the fight's bundle, so a fight made before the talent was recorded silently lost it while the
    table still showed the Meld as running. No journaled path makes this state, and old saves start fresh."""

    mid, actor, foe, engine = _darkness_at_the_table(tmp_path, clearsight=False, running_meld=True)
    assert _inside_readings(engine, actor) == []  # his own Darkness talents do not touch him
    assert [row for row in _inside_readings(engine, foe) if "hearing" in row] == [
        "Wisdom (Perception) checks relying on hearing have Disadvantage."]  # the foe still gets it


def test_clearsight_also_spares_the_caster_the_hungry_darkness_saving_throw_damage(tmp_path):
    """Hungry Darkness reaches a creature through the area's start-of-turn trigger, not the inside rows, and the
    caster must be spared that too (a fight compiled with the talent, the ordinary case)."""
    _mid, actor, _foe, engine = _darkness_at_the_table(tmp_path, clearsight=True, running_meld=True)
    hp = engine.state.actors[actor].current_hp
    engine._system_start_turn()  # he starts a turn inside his own Pure Darkness
    assert engine.state.actors[actor].current_hp == hp  # "Take Necrotic damage equal to your Cultivation Level"
    assert _inside_readings(engine, actor) == []


def test_without_clearsight_the_caster_still_takes_its_own_darkness_talents(tmp_path):
    """The negative control: immunity belongs to Clearsight, not to making a Darkness."""
    _mid, actor, _foe, engine = _darkness_at_the_table(tmp_path, clearsight=False, running_meld=False)
    assert [row for row in _inside_readings(engine, actor) if "hearing" in row] == [
        "Wisdom (Perception) checks relying on hearing have Disadvantage."]


def test_a_stale_bundle_loses_clearsight_when_its_concentration_meld_ends(tmp_path):
    """MMX84 review, P1: a Meld is stored until it is removed, so a fight compiled before the character learned
    Clearsight found the immunity on a stored row and kept it after the Meld's Concentration ended -- dropped, or
    broken by damage. The immunity has to follow the Meld that is actually running.
    No journaled path makes this state, and old saves start fresh."""

    mid, actor, foe, engine = _darkness_at_the_table(tmp_path, clearsight=False, running_meld=True, meld_concentration=True)
    me = engine.state.actors[actor]
    assert me.concentration is not None and me.concentration.source_definition_id == MELD_SOURCE
    assert _inside_readings(engine, actor) == []  # while he holds the Meld's Concentration his own Darkness leaves him be
    assert [row for row in _inside_readings(engine, foe) if "hearing" in row] == [
        "Wisdom (Perception) checks relying on hearing have Disadvantage."]

    engine._end_concentration(me, "TEST")  # the live engine drops the unjournaled Meld
    assert me.concentration is None
    assert [row for row in _inside_readings(engine, actor) if "hearing" in row] == [
        "Wisdom (Perception) checks relying on hearing have Disadvantage."]  # now it reaches him


def test_a_persistent_meld_keeps_clearsight_through_the_end_of_a_concentration(tmp_path):
    """The positive control for the one above: a Persistent Meld is not a Concentration Meld ("2 CP, no
    Concentration"), so a Concentration ending must not take its immunity with it. Without this the fix could pass by
    refusing every stale-bundle immunity. No journaled path makes this state, and old saves start fresh."""

    mid, actor, _foe, engine = _darkness_at_the_table(tmp_path, clearsight=False, running_meld=True)
    me = engine.state.actors[actor]
    engine._start_concentration(me, "test:an.unrelated.technique")  # something else he is concentrating on
    engine._end_concentration(me, "TEST")
    assert _inside_readings(engine, actor) == []  # the stored Meld is still running, so it still protects him


@pytest.mark.parametrize("meld_concentration", [False, True])
def test_a_picked_clearsight_meld_survives_a_cold_reload(tmp_path, meld_concentration):
    from combat.gate5_service import CombatService

    mid, actor, foe, engine = _darkness_at_the_table(
        tmp_path, clearsight=True, running_meld=True, meld_concentration=meld_concentration)
    fresh = CombatService(ROOT, tmp_path)._load_session(mid).engine
    assert _darkness_zone(fresh).active
    assert _inside_readings(fresh, actor) == []
    assert [row for row in _inside_readings(fresh, foe) if "hearing" in row] == [
        "Wisdom (Perception) checks relying on hearing have Disadvantage."]
    if meld_concentration:
        held = engine.state.actors[actor].concentration
        assert held is not None
        assert fresh.state.actors[actor].concentration.source_definition_id == held.source_definition_id


# --------------------------------------------------------------------------- ZONEPAIR1: a pair comes from the augment's typed row
# Which two talents one area may carry is typed data on the augment's own reviewed row (``zone_pair``, read in
# combat/factory_compiler.py _zone_shapes), so the choices cannot change when the same rule is worded another way. The
# other wording used here is the pinned Bible's own line for the talent, read from the Bible file by how the line starts.
BIBLE = ROOT / "authority/bible/02_spheres_of_the_dao"
DARKNESS, PITCH_BLACK = "DARK_BASE_DARKNESS", "TAL_DARK_PITCH_BLACK"
PURE, NUMBING, HUNGRY = "TAL_DARK_PURE_DARKNESS", "TAL_DARK_NUMBING_DARKNESS", "TAL_DARK_HUNGRY_DARKNESS"


def bible_line(name: str, heading: str) -> str:
    """The one line of a pinned Bible file that starts with ``heading``."""
    if not (BIBLE.parent / "PIN.txt").is_file():
        pytest.skip("The public snapshot does not include the pinned source Bible")
    [line] = [line for line in (BIBLE / name).read_text(encoding="utf-8").splitlines() if line.startswith(heading)]
    return line


def reworded(tmp_path, monkeypatch, mechanic_id: str, sentence: str) -> None:
    """Replace the talent's printed rules text via status_text.RULES_TEXT_PATH and its reviewed wording lookup
    via player_text._display_evidence. The compiler and the players["records"] lookup are not patched."""
    shown = dict(player_text._display_evidence())
    folder = tmp_path / "reworded"
    folder.mkdir(exist_ok=True)
    use_printed_rules_file(folder, monkeypatch, {**factory_compiler._rules_text(), mechanic_id: sentence})
    monkeypatch.setattr(player_text, "_display_evidence", lambda: {**shown, sentence: sentence})
    assert factory_compiler._rules_text().get(mechanic_id) == sentence and player_text.reviewed_wording(sentence) == sentence


def shape_rows(engine, family: str) -> list[tuple]:
    """Every way this fight lets one kind of area be shaped: (name, id, talents, price), in a fixed order."""
    return sorted((row.display_name, row.source_definition_id, tuple(row.parameters["shape_talents"]),
                   tuple(sorted(row.parameters["shape_costs"].items())))
                  for row in engine.action_catalog.values() if row.parameters.get("zone_shape") == family)


def shape_offers(engine, family: str) -> dict[str, str]:
    """Raw engine shape candidates, before controller filtering: candidate id by row id."""
    return {candidate.source_definition_id: candidate.candidate_id for candidate in engine.legal_candidates()
            if getattr(engine.action_catalog.get(candidate.source_definition_id), "parameters", {}).get("zone_shape") == family}


def shape_pairs(rows: list[tuple]) -> dict[tuple, tuple]:
    """The two-talent choices among ``shape_rows``: (id, price) by the two talents."""
    return {talents: (source, costs) for _name, source, talents, costs in rows if len(talents) == 2}


def compiled_pair(sheet: dict, actor_id: str, family: str):
    """The pairing compiled into this character's area of one kind (the "pair" of its zone_spec)."""
    specs = [(row["parameters"].get("typed") or {}).get("zone_spec") or {}
             for row in compile_character(sheet, actor_id=actor_id)["action_catalog"]]
    return next(spec for spec in specs if spec.get("family") == family)["pair"]


def table_fight(root, sheet: dict, mode: str):
    """A real table fight for ``sheet`` with both fighters under one control mode, at its fighter's turn."""
    from combat.gate5_service import CombatService, FACTORY_ACTOR_PREFIX

    actor, foe = FACTORY_ACTOR_PREFIX + "shaper", FACTORY_ACTOR_PREFIX + "foe"
    # Start with the shaper in the saved initiative order, without mutating the loaded fight.
    stats = {**sheet["ability_scores_and_statistics"], "initiative": {"bonus": 100}}
    _install(root, "shaper", {**sheet, "ability_scores_and_statistics": stats})
    _install(root, "foe", SHEET)
    combat = CombatService(ROOT, root)
    mid = combat.create_factory_match(project_ids=["shaper"], opponent_actor_ids=[foe], match_seed="ZONEPAIR1",
                                      control_modes={actor: mode, foe: mode})["match_id"]
    session = combat._load_session(mid)  # the live table session; a commit must go through it
    engine = session.engine
    assert engine.typed_control_modes.get(actor) == mode
    assert engine.state.current_actor_id == actor
    return mid, actor, session


def shape_intent(engine, actor: str, source: str) -> ActionIntent:
    candidate = next(c for c in engine.legal_candidates() if c.source_definition_id == source)
    return ActionIntent(intent_id="shape", decision_id=candidate.decision_id, candidate_id=candidate.candidate_id,
                        state_version=candidate.state_version, actor_id=actor, target_ids=candidate.target_ids,
                        destination=candidate.destination)


def test_pitch_black_pairs_do_not_depend_on_how_its_text_is_worded(tmp_path, monkeypatch):
    """Shape choices keep their candidate ids and prices when the Bible line replaces the rules and reviewed wording.
    Before ZONEPAIR1 the older wording was used to find the pairing, so this lost both pairs."""
    wording = bible_line("15_dark.md", "- **Pitch Black ")
    printed = _fight()
    rows, offers = shape_rows(printed, DARKNESS), shape_offers(printed, DARKNESS)
    pairs = shape_pairs(rows)
    assert {(PURE, NUMBING), (PURE, HUNGRY)} <= set(pairs) and all(talents[0] == PURE for talents in pairs)
    assert pairs[(PURE, NUMBING)][1] == ((QI, 1),)  # Pitch Black's 1 CP
    assert {source for source, _costs in pairs.values()} <= set(offers)
    reworded(tmp_path, monkeypatch, PITCH_BLACK, wording)
    bible = _fight()
    assert shape_rows(bible, DARKNESS) == rows and shape_offers(bible, DARKNESS) == offers
    assert compiled_pair(_sheet(), ME, DARKNESS) == {"with": PURE, "via": PITCH_BLACK, "costs": [[QI, 1]]}


def test_pitch_black_makes_no_pair_without_pure_darkness():
    """The control: the talent Pitch Black's row names is not owned, so there is nothing to pair."""
    sheet = _sheet()
    sheet["spheres_and_talents"]["learned_talent_record_ids"].remove(PURE)
    catalog = compile_character(sheet, actor_id=ME)["action_catalog"]
    shapes = {tuple(row["parameters"]["shape_talents"]) for row in catalog if row["parameters"].get("zone_shape") == DARKNESS}
    assert {(), (NUMBING,), (HUNGRY,)} <= shapes and not any(len(talents) > 1 or PURE in talents for talents in shapes)
    assert compiled_pair(sheet, ME, DARKNESS) is None


def test_pitch_black_shape_rows_and_raw_offers_match_across_controls_and_player_pick_survives_reload(tmp_path, monkeypatch):
    """Player- and AI-controlled fights with the Bible wording build the same shape rows and raw offers as the
    printed-text fight. Reloading the player fight keeps those rows, raw offers, and the journaled pick."""
    from combat.gate5_service import CombatService

    wording = bible_line("15_dark.md", "- **Pitch Black ")
    _mid, _actor, printed = table_fight(tmp_path / "printed", _sheet(), "MANUAL")
    rows, offers = shape_rows(printed.engine, DARKNESS), sorted(shape_offers(printed.engine, DARKNESS))
    pairs = shape_pairs(rows)
    assert {(PURE, NUMBING), (PURE, HUNGRY)} <= set(pairs) and {source for source, _costs in pairs.values()} <= set(offers)
    reworded(tmp_path, monkeypatch, PITCH_BLACK, wording)
    mid, actor, session = table_fight(tmp_path / "player", _sheet(), "MANUAL")
    _mid, _actor, ai = table_fight(tmp_path / "ai", _sheet(), "LOCAL_AUTO")
    for engine in (session.engine, ai.engine):
        assert shape_rows(engine, DARKNESS) == rows and sorted(shape_offers(engine, DARKNESS)) == offers
    engine = session.engine
    session.mechanical.execute_intent(shape_intent(engine, actor, pairs[(PURE, NUMBING)][0]))
    assert zones.shaping_of(engine.state.actors[actor], DARKNESS) == [PURE, NUMBING]
    offered = sorted(shape_offers(engine, DARKNESS))
    fresh = CombatService(ROOT, tmp_path / "player")._load_session(mid).engine
    assert shape_rows(fresh, DARKNESS) == rows and sorted(shape_offers(fresh, DARKNESS)) == offered
    assert zones.shaping_of(fresh.state.actors[actor], DARKNESS) == [PURE, NUMBING]
