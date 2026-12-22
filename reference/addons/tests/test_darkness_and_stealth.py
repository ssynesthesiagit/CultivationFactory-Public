"""Shaping an area with its talents, what it does to those inside, round areas, and hiding (owner 2026-09-27: "numbing
darkness isnt showing up in actions, also pure darkness and pitch black should be usable together with any of the
darknesses like numbing or hungry. also i dont see a way to do a stealth check"; "all the aoes are square and im pretty
sure a number of them are radious not square"). combat/factory_compiler.py _zone_shapes, combat/zones.py _shaped and
sync_inside, combat/stealth.py, combat/typed_executor.py in_area."""

import json
import zipfile
from pathlib import Path

import pytest

from combat import stealth, zones
from combat.factory_compiler import compile_character
from combat.gate2_runtime_content import AN
from combat.gate2_runtime_models import ActionIntent, Position
from combat.gate4_context import build_decision_context
from combat.gate4_engine import Gate4ControllerEngine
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
