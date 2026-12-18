"""Walkable-roof table fixtures: an authored roof map, a compiled two-actor fight and the
route/commit/reload helpers. Used by test_climb_grip_shared.py, test_roof_movement.py and
test_roof_route_onto.py."""
import json
import zipfile

from app.models import TabletopRouteCommitRequest, TabletopRoutePreviewRequest
from combat import flight
from combat.gate2_runtime_models import Position
from combat.gate5_service import CombatService, FACTORY_ACTOR_PREFIX
from combat.movement_routes import explicit_candidate
from combat.tabletop_service import TabletopService
from tests.h1_support import ROOT, sheet

OWNER_PROJECT = "55550001"

FOE_PROJECT = "55550002"

OWNER, FOE = [FACTORY_ACTOR_PREFIX + project for project in (OWNER_PROJECT, FOE_PROJECT)]

WIND = "tianxia.talent.air.wind_borne_body_sky_step_sky_step"

GATHER = "AIR_BASE_GATHER_CURRENT"

def roof_document(*, owner_start=(3, 3), foe_start=(10, 6), opening=None, door_open=True,
                  climb_check="none", hazards=(), roof_height_ft=10):
    walls = []
    for name, points in (
        ("north", [[4, 1], [8, 1]]),
        ("east", [[8, 1], [8, 5]]),
        ("south", [[4, 5], [8, 5]]),
        ("west", [[4, 1], [4, 5]]),
    ):
        walls.append({"id": name, "shape": "line", "points": points,
                      "blocks": "sight_and_movement", "height_ft": 10})
    roofs = {"enabled": True, "height_ft": roof_height_ft}
    if climb_check != "none":
        roofs["climb_check"] = climb_check
    if opening is not None:
        roofs["openings"] = [{"x": 6, "y": 3, **opening}]
    document = {
        "display_name": "Walkable roofs service yard", "width_squares": 12,
        "height_squares": 8, "walls": walls,
        "materials": [{"material": "floor:wood",
                       "cells": [[x, y] for y in range(2, 5) for x in range(5, 8)]}],
        "objects": [{"id": 1, "kind": "door", "x": 4, "y": 3,
                     "mount_axis": "v", "mount_line": 400, "height_ft": 10,
                     "interaction": "simple_door", "door_open": int(door_open),
                     "door_locked": 0, "door_jammed": 0}],
        "starts": {"team1": [list(owner_start)], "team2": [list(foe_start)]},
        "roofs": roofs,
    }
    if hazards:
        document["terrain"] = [{"type": "QI_HAZARD", "cells": [list(cell) for cell in hazards]}]
    return document

def roof_fight(tmp_path, *, owner_talents=(WIND,), foe_talents=(),
               seed="P20261010-05-ROOF-SERVICE", owner_strength=None, owner_fly_speed_ft=0,
               **map_options):
    for project, name, talents, initiative in (
        (OWNER_PROJECT, "Roof walker", owner_talents, 100),
        (FOE_PROJECT, "Roof opponent", foe_talents, -100),
    ):
        document = sheet(talents, cl=11)
        if project == OWNER_PROJECT and owner_fly_speed_ft:
            # Wind-Borne Body's temporary Fly Speed grant is add-on automation that no longer
            # ships in APP (it lives in reference/addons/combat/ext/altitude_abilities.py), so a
            # fixture that needs a flyer carries the source sheet's native Fly Speed instead --
            # the same field the compiler reads for the actor's fly_speed_ft. The roof-routing
            # tests then exercise route admission rather than the moved plug-in.
            document["ability_scores_and_statistics"]["speed"]["flying_ft"] = owner_fly_speed_ft
        if project == OWNER_PROJECT and owner_strength is not None:
            strength = next(row for row in document['ability_scores_and_statistics']['abilities']
                            if row['ability'] == 'STR')
            strength.update(score=owner_strength, modifier=(owner_strength - 10) // 2)
        document["identity"]["display_name"] = name
        document["ability_scores_and_statistics"]["initiative"] = {"bonus": initiative}
        folder = tmp_path / "portable_characters" / project
        folder.mkdir(parents=True)
        with zipfile.ZipFile(folder / "current.zip", "w") as archive:
            archive.writestr("Tianxia_Owner_Character_Sheet_v1.json", json.dumps(document))
    combat = CombatService(ROOT, tmp_path)
    saved_map = combat.tabletop_maps.save(roof_document(**map_options))
    arena_id = "battlefield:map." + saved_map["map_id"]
    match = combat.create_factory_match(
        project_ids=[OWNER_PROJECT], opponent_actor_ids=[FOE],
        control_modes={OWNER: "MANUAL", FOE: "MANUAL"},
        arena_id=arena_id, match_seed=seed, maximum_rounds=5,
    )
    mid = match["match_id"]
    assert combat._load_session(mid).engine.state.current_actor_id == OWNER
    return combat, TabletopService(combat, tmp_path), mid

def _payload(candidate):
    document = candidate.model_dump(mode="json")
    return {key: document[key] for key in (
        "candidate_id", "decision_id", "state_version", "actor_id", "target_ids",
        "destination", "option_ids",
    )}

def perform(combat, mid, predicate):
    session = combat._load_session(mid)
    candidate = next(candidate for candidate in session.engine.legal_candidates() if predicate(candidate))
    before = session.engine.state.state_version
    result = combat.submit_intent(mid, _payload(candidate), [], None, session=session)
    assert "preview_divergence" not in result
    assert session.engine.state.state_version > before
    return session, candidate

def gather(combat, mid):
    engine = combat._load_session(mid).engine
    sources = {action.source_definition_id for action in engine.action_catalog.values()
               if action.owner_id == engine.state.current_actor_id
               and action.parameters.get("typed", {}).get("source") == GATHER}
    session, _ = perform(combat, mid, lambda candidate: candidate.source_definition_id in sources)
    assert flight.profile(session.engine, session.engine.state.actors[session.engine.state.current_actor_id]).speed_ft == 30

def end_turn(combat, mid):
    return perform(combat, mid, lambda candidate: candidate.kind == "END_TURN")[0]

def route(combat, table, mid, points, *, mode="walk", answer=None):
    session = combat._load_session(mid)
    engine = session.engine
    path = tuple(Position(x=x, y=y, z=z) for x, y, z in points)
    candidate = explicit_candidate(engine, engine.state.current_actor_id, path, mode)
    before = engine.state.model_dump(mode="json")
    # Exercise the HTTP request-model boundary as well as the service seam;
    # otherwise an accepted native mode could still be rejected by the route API.
    preview_request = TabletopRoutePreviewRequest(
        decision_id=candidate.decision_id, state_version=candidate.state_version,
        actor_id=candidate.actor_id, waypoints=[point.model_dump(mode="json") for point in path],
        movement_mode=mode,
    )
    quoted = table.preview_move_path(mid, **preview_request.model_dump(mode="json"))
    assert quoted["status"] == "ROUTE_PREVIEW"
    assert quoted["candidate"]["candidate_id"] == candidate.candidate_id
    assert combat._load_session(mid).engine.state.model_dump(mode="json") == before
    # A route that pauses for a player-owned decision (for example which Motion
    # talent this movement sequence applies) is answered by the caller's
    # ``answer`` callback and resubmitted with the accumulated answers. Without a
    # callback the pause fails the caller, as before.
    answers = []
    for _ in range(12):
        commit_request = TabletopRouteCommitRequest(
            **preview_request.model_dump(mode="json"), candidate_id=candidate.candidate_id,
            reactions=answers,
        )
        result = table.commit_move_path(mid, **commit_request.model_dump(mode="json"))
        if result["status"] == "COMMITTED":
            break
        assert result["status"] == "REACTION_REQUIRED", {
            "status": result.get("status"), "reaction": result.get("reaction")}
        assert answer is not None, result["reaction"]
        answers.append(answer(result["reaction"]))
    assert result["status"] == "COMMITTED", {
        "status": result.get("status"), "reaction": result.get("reaction")}
    assert "divergence_diagnostic" not in result
    return candidate

def cold(combat, tmp_path, mid):
    before = combat._load_session(mid).engine
    fresh = CombatService(ROOT, tmp_path)
    session = fresh._load_session(mid)
    assert session.engine.state.model_dump(mode="json") == before.state.model_dump(mode="json")
    assert [event.model_dump(mode="json") for event in session.engine.events] == [
        event.model_dump(mode="json") for event in before.events]
    assert [roll.model_dump(mode="json") for roll in session.engine.rolls] == [
        roll.model_dump(mode="json") for roll in before.rolls]
    assert session.verify()["status"] == "PASS"
    assert session.mechanical.replay()["status"] == "PASS"
    return fresh, TabletopService(fresh, tmp_path), session
