"""Origin Insights and Background Talents work in a fight from their data alone, the way every other ability does."""
import pytest

from combat import life_state, stealth
from combat.ability_checks import contest_against
from combat.effect_kinds import skill_check
from combat.event_filters import in_place
from combat.factory_compiler import _background_talents
from combat.gate4_engine import Gate4ControllerEngine
from combat.tabletop import normalize_map, to_battlefield
from tests.foundation_fight import *
from tests.h1_support import ROOT, bundle, foe_bundle, rewrites

ORIGIN = "tianxia.origin_insight."
PUSH = [{"type": "forced_movement", "applies_to": "target", "distance_ft": 5, "direction": "away"}]
PRONE = [{"type": "condition", "condition": "prone", "applies_to": "target"}]


def on_map(insight, **fields):
    """Me with one Origin Insight and a foe beside me, on a plain map with these fields."""
    board = to_battlefield(normalize_map({"display_name": "Place", "width_squares": 20, "height_squares": 12, "walls": [], "terrain": [],
                                          "starts": {"team1": [[3, 6]], "team2": [[4, 6]]}, **fields}))
    return Gate4ControllerEngine(ROOT, match_seed="H1", typed_bundles=(bundle([ORIGIN + insight]), foe_bundle()), battlefield=board,
                                 roster_setup={"primary_actor_ids": [ME, FOE], "team_by_actor": {ME: "team:a", FOE: "team:b"},
                                               "starting_positions": {ME: {"x": 3, "y": 6}, FOE: {"x": 4, "y": 6}}})


def harm(kind):
    return [{"type": "damage", "applies_to": "target", "flat": 1, "formula": "none", "damage_types": [kind]}]


@pytest.mark.parametrize("insight, ability, against, times", [
    ("no_one_saves_you", "STR", "restrained", 1), ("breath_before_thought", "WIS", "frightened", 1), ("hold_the_line", "STR", "prone", 1),
    ("poison_familiarity", "CON", "poisoned", 1), ("drill_instinct", "WIS", "frightened", 2), ("open_sky_nerve", "WIS", "frightened", 2),
    ("used_to_the_collar", "STR", "grappled", 2), ("low_center", "STR", "prone", 2), ("low_center", "STR", PUSH, 2),
    ("strong_stomach", "CON", "diseased", 2), ("hair_on_end", "DEX", harm("lightning"), 2), ("hair_on_end", "DEX", harm("thunder"), 2)])
def test_saves(insight, ability, against, times):
    """A failed save of the printed kind is rolled again: once a Long Rest, or every time for Advantage; no other save is."""
    f = Fight([ORIGIN + insight])
    failing = {"on_fail": against} if isinstance(against, list) else {"condition": against}
    for _ in range(3):
        f.save(ME, ability, False, **failing)
    assert len(rewrites(f.e)) == {1: 1, 2: 3}[times]
    f.save(ME, "INT", False, condition="stunned"), f.save(ME, "DEX", False, on_fail=harm("fire"))
    assert len(rewrites(f.e)) == {1: 1, 2: 3}[times]


@pytest.mark.parametrize("insight, times", [("quiet_footsteps", 2), ("vanishing_step", 1), ("low_center", 0)])
def test_hiding(insight, times):
    """Hide tells the engine it is a Stealth check with a target number, so a rule about Stealth checks can act on it."""
    f = Fight([ORIGIN + insight])
    f.foe.active = False  # nobody watches
    f.next_round()  # the AI keeps what works once a fight past the first round
    for _ in range(2):
        f.me.conditions.clear()
        script(f.e, [2, 1]), stealth.hide(f.e, f.me, 0, "test:hide")
    assert len(rewrites(f.e)) == times


@pytest.mark.parametrize("insight, losing, changed", [("low_center", PUSH, True), ("low_center", PRONE, True), ("hold_the_line", PRONE, True),
                                                      ("low_center", harm("fire"), False)])
def test_contests(insight, losing, changed):
    """An opposed check says what losing it brings, as a save does: a shove by contest is still a shove."""
    f = Fight([ORIGIN + insight])
    check = {"kind": "check", "ability": "STR", "skill": "Athletics"}
    action = next(a for a in f.e.action_catalog.values() if a.owner_id == ME)
    context = typed_executor.Context(f.e, f.foe, action, None, {"numbers": {"pb": 4, "save_dc": 15}}, [f.me], f.me, {})
    script(f.e, [1, 19])
    contest_against(context, {"type": "contest_against", "applies_to": "target", "harmful": True, "actor_check": check,
                              "target_check": check, "on_success": losing, "on_fail": []})
    assert bool(rewrites(f.e)) is changed


@pytest.mark.parametrize("skill, ability, times", [("Investigation", "INT", 1), ("Athletics", "STR", 0)])
def test_checks(skill, ability, times):
    """A check against an area says what failing it brings: Half-Awake helps to Study the illusion that holds you, not to break rope."""
    f = Fight([ORIGIN + "half_awake"])
    action = next(a for a in f.e.action_catalog.values() if a.owner_id == ME)
    context = typed_executor.Context(f.e, f.foe, action, None, {"numbers": {"pb": 4, "save_dc": 15}}, [f.me], f.me, {})
    script(f.e, [2, 1])
    skill_check(context, {"type": "skill_check", "applies_to": "target", "ability": ability, "skill": skill, "dc": 15,
                          "on_fail": [{"type": "condition", "condition": "restrained", "applies_to": "target"}]})
    assert len(rewrites(f.e)) == times


@pytest.mark.parametrize("insight, places, mode", [
    ("street_hardened", ["settlement"], "ADVANTAGE"), ("street_hardened", [], "NORMAL"), ("hair_on_end", [], "ADVANTAGE"),
    ("hair_on_end", ["settlement", "indoors"], "NORMAL"), ("quick_hands", ["settlement"], "NORMAL")])
def test_initiative(insight, places, mode):
    """Initiative is rolled for the place the map says it is."""
    assert [roll.mode for roll in on_map(insight, places=places).rolls if roll.reason == "INITIATIVE" and roll.actor_id == ME] == [mode]


def test_places():
    """Perception by lamplight needs a lamp, and the map's own fire is not somebody's fire."""
    lamp = {"id": "lamp", "name": "Lamp", "x": 3, "y": 6, "bright_ft": 10, "dim_ft": 20}
    for lights, lit in (([lamp], True), ([], False)):
        engine = on_map("night_watch", ambient={"time_of_day": "night"}, lights=lights)
        assert in_place(engine, engine.state.actors[ME], "lamplight") is lit
        engine._apply_condition(engine.state.actors[FOE], stealth.HIDDEN, "test:hide", FOE, expires_on="UNTIL_REMOVED", data={"stealth_total": 15})
        script(engine, [2, 1]), stealth.search(engine, engine.state.actors[ME], 0, "test:search")
        assert bool(rewrites(engine)) is lit
    engine = on_map("keep_the_flame", materials=[{"material": "terrain:fire terrain", "cells": [[3, 6]]}])
    engine.state.round_number += 1
    engine.state.current_actor_id = ME
    script(engine, [1, 1]), engine._system_start_turn()
    assert len(rewrites(engine)) == 1


def test_carried_rules():
    """Dragging costs no extra movement and death saves roll twice only with the Insight that says so."""
    drag = {}
    for insight in ("rope_and_shoulder", "quick_hands"):
        f = Fight([ORIGIN + insight])
        f.foe.conditions.clear()
        f._give(FOE, {"type": "condition", "condition": "grappled", "applies_to": "target"})
        drag[insight] = f.e._drag_multiplier(f.me)
    assert drag == {"rope_and_shoulder": 1, "quick_hands": 2}
    for insight, successes in (("should_be_dead", 1), ("quick_hands", 0)):
        f = Fight([ORIGIN + insight])
        life_state.reduce_to_dying(f.e, f.me, "test", FOE)
        script(f.e, (5, 15))
        life_state.death_save(f.e, f.me)
        assert life_state.encounter_death_saves(f.me)["ok"] == successes, insight


def test_background_talents():
    """Every Talent a Background offers is an ability the fight knows."""
    known = mechanics()
    for route, talent in _background_talents().items():
        assert talent in known, route
