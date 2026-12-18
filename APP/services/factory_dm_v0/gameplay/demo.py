"""Provider-free two-player controller scene. All characters are synthetic."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path

from ..domain import (Ability, CampaignIdentity, Character, CharacterBrief, CharacterKind,
                      DeterministicClock, Faction, Location, Resource, SceneState, Trait, WorldFact)
from ..engine import CampaignController, EngineError
from .character_adapter import build_level0_admission, level0_fixture_export
from .integration import character_admission, effect_payload
from .models import Actor, HitDice, Item, PathPool
from .profile import identity, manifest


def fixture(*, bind=True):
    c = CampaignController.new()
    c.create_campaign(CampaignIdentity("gameplay-demo", "Synthetic courtyard", 7, DeterministicClock()))
    c.add_location(Location("courtyard", "Quiet courtyard", "rest"))
    c.add_location(Location("vault", "SECRET_VAULT", "private"))
    c.add_faction(Faction("party", "Party", "Synthetic fixture"))
    scores = {"str": 10, "dex": 12, "con": 14, "int": 10, "wis": 14, "cha": 10}
    actors = [
        Actor("lin", "Lin", "courtyard", 20, 44, scores,
              {"primary": HitDice(12, 4, 3), "secondary": HitDice(6, 1, 1)},
              paths={"body": PathPool("body", 4, 20, 3), "qi": PathPool("qi", 2, 10, 1),
                     "spirit": PathPool("spirit", 3, 9, 0)},
              cultivation_paths=["body", "qi", "spirit"], light_cultivation=True),
        Actor("mei", "Mei", "courtyard", 13, 24, dict(scores), {"primary": HitDice(8, 3, 2)}),
    ]
    admissions = []
    for actor in actors:
        resources = (Resource("health", actor.hp, actor.base_hp_max),
                     *(Resource("stamina" if k == "body" else k, p.current, p.maximum)
                       for k, p in actor.paths.items()),
                     *((Resource("stamina", 1, 1),) if "body" not in actor.paths else ()))
        character = Character(actor.actor_id, actor.name, CharacterKind.PLAYER, "party", "courtyard",
                              (Trait("brave", 3),), (Ability("strike", 1, 1, 1),), resources, (), (), ())
        brief = CharacterBrief(actor.actor_id, CharacterKind.PLAYER, "party", "courtyard",
                               ("brave",), ("strike",), 4, 4, 100, 100)
        admissions.append(character_admission(character, actor,
            {"hp": "health", "paths": {k: "stamina" if k == "body" else k for k in actor.paths}},
            authority_id="synthetic-" + actor.actor_id))
    items = {i.instance_id: asdict(i) for i in [
        Item("lantern", "Brass lantern", "items", scene_id="courtyard"),
        Item("potion", "Healing potion", "potion", kind="healing_potion", owner_id="lin"),
        Item("hidden", "SECRET_RELIC", "items", scene_id="courtyard", visible_to=[]),
        Item("mei-private", "SECRET_MEI_ITEM", "items", owner_id="mei"),
    ]}
    binding = {"profile": manifest(), "admissions": admissions,
               "locations": {"courtyard": {"rest_allowed": True, "cultivation_allowed": True},
                             "vault": {"rest_allowed": False, "cultivation_allowed": False}},
               "members": {"host": {"role": "gm", "actor_ids": []},
                           "alice": {"role": "player", "actor_ids": ["lin"]},
                           "bob": {"role": "player", "actor_ids": ["mei"]}},
               "items": items}
    if bind:
        c.bind_gameplay(**binding)
        c.add_world_fact(WorldFact("lantern-fact", "courtyard", "lantern", "A brass lantern is by the gate.", True, "fixture"))
        c.add_world_fact(WorldFact("secret", "mei", "private", "SECRET_MEI_FACT", False, "fixture"))
        c.open_scene(SceneState("courtyard-scene", "courtyard", ("lin", "mei"), ("lantern-fact",), (), ()))
    return c, binding


def send(c, kind, payload=None, *, actor_id="lin", principal_id="alice", roll=1):
    return c.execute_gameplay(principal_id=principal_id, request_id="request-" + str(c.event_count()),
        expected_revision=c.event_count(), actor_id=actor_id, kind=kind, payload=payload or {},
        profile=identity(), roll_die=lambda sides: roll)


def advance(c, seconds, modes):
    return send(c, "advance_time", {"seconds": seconds, "modes": modes}, actor_id=None, principal_id="host")


def acceptance_scene(*, interrupted=True):
    c, _ = fixture()
    for iid, definition in [("venom-a", "poison"), ("fatigue-a", "exhaustion")]:
        send(c, "apply_condition", effect_payload(definition, instance_id=iid, source_id=iid), principal_id="host")
    send(c, "start_activity", {"kind": "short_rest_cultivation", "path_ids": ["body", "qi", "spirit"]})
    assert c.gameplay_view(principal_id="alice", actor_id="lin")["elapsed_seconds"] == 0
    advance(c, 1800, {"lin": "cultivation"})
    stale_revision = c.event_count()
    send(c, "take_item", {"item_id": "lantern"}, actor_id="mei", principal_id="bob")
    try:
        c.execute_gameplay(principal_id="alice", request_id="competing-pickup", expected_revision=stale_revision,
            actor_id="lin", kind="take_item", payload={"item_id": "lantern"}, profile=identity())
    except EngineError as exc:
        assert exc.code == "STALE_REVISION"
    else:
        raise AssertionError("stale pickup accepted")
    for subject, aid in [("alice", "lin"), ("bob", "mei")]:
        view = c.gameplay_view(principal_id=subject, actor_id=aid)
        assert next(i for i in view["public_items"] if i["instance_id"] == "lantern")["owner_id"] == "mei"
    advance(c, 1800, {"lin": "cultivation"})
    lin = c.gameplay_view(principal_id="alice", actor_id="lin")["actor"]
    assert lin["hp"] == 20 and [lin["paths"][k]["current"] for k in ("body", "qi", "spirit")] == [13, 3, 3]
    send(c, "spend_hit_die", {"pool_id": "primary"}, roll=3)
    advance(c, 1800, {"lin": "cultivation"})
    if interrupted:
        send(c, "interrupt_activity", {"reason": "cultivation_disrupted"}, principal_id="host")
    else:
        advance(c, 1800, {"lin": "cultivation"})
        send(c, "start_activity", {"kind": "cultivation", "path_ids": ["body", "qi", "spirit"]})
        advance(c, 7200, {"lin": "cultivation"})
        send(c, "drink_potion", {"item_id": "potion"})
        send(c, "start_activity", {"kind": "long_rest"})
        advance(c, 28800, {"lin": "sleep"})
    return c


def multi_interruption_scene():
    """Exercise repeated Long Rest resumptions and persisted partial IDs."""
    c, _ = fixture()
    send(c, "start_activity", {"kind": "long_rest"})
    advance(c, 3600, {"lin": "sleep"})
    send(c, "interrupt_activity", {"reason": "initiative", "resume_long_rest": True}, principal_id="host")
    advance(c, 3599, {"lin": "sleep"})
    send(c, "interrupt_activity", {"reason": "initiative", "resume_long_rest": True}, principal_id="host")
    advance(c, 3600, {"lin": "sleep"})
    send(c, "damage", {"amount": 1, "source_id": "multi-rest-hit", "resume_long_rest": True}, principal_id="host")
    view = c.gameplay_view(principal_id="alice", actor_id="lin")
    assert view["actor"]["activity"]["required_seconds"] == 39600
    assert len(view["actor"]["activity"]["short_benefit_ids"]) == 2
    advance(c, 28800, {"lin": "sleep"})
    assert c.gameplay_view(principal_id="alice", actor_id="lin")["actor"]["activity"]["status"] == "active"
    advance(c, 1, {"lin": "sleep"})
    assert c.gameplay_view(principal_id="alice", actor_id="lin")["actor"]["activity"]["status"] == "completed"
    return c


def level0_admission_scene():
    """Provider-free level-0 contract, persistent play, and replay scene."""
    c = CampaignController.new()
    c.create_campaign(CampaignIdentity("level0-admission-demo", "Mortal admission", 17, DeterministicClock()))
    c.add_location(Location("courtyard", "Quiet courtyard", "rest"))
    c.add_faction(Faction("party", "Party", "Level-0 fixture"))
    admission = build_level0_admission(level0_fixture_export())
    c.bind_gameplay(
        profile=manifest(), admissions=[admission],
        locations={"courtyard": {"rest_allowed": True, "cultivation_allowed": False}},
        members={"host": {"role": "gm", "actor_ids": []},
                 "alice": {"role": "player", "actor_ids": ["mortal-lin"]}},
        items={"token": asdict(Item("token", "Mortal token", "items", scene_id="courtyard"))},
    )

    def command(kind, payload, *, principal="alice", actor_id="mortal-lin", roll=1):
        return c.execute_gameplay(
            principal_id=principal, request_id="level0-" + str(c.event_count()),
            expected_revision=c.event_count(), actor_id=actor_id, kind=kind,
            payload=payload, profile=identity(), roll_die=lambda sides: roll,
        )

    command("take_item", {"item_id": "token"})
    command("apply_condition", effect_payload("poison", instance_id="venom", source_id="venom"), principal="host")
    command("start_activity", {"kind": "short_rest"})
    command("advance_time", {"seconds": 3600, "modes": {"mortal-lin": "light"}}, principal="host", actor_id=None)
    command("spend_hit_die", {"pool_id": "primary"})
    command("damage", {"amount": 1, "source_id": "admitted-demo-injury"}, principal="host")
    return c


def run_level0_admission(output):
    output = Path(output)
    if output.exists():
        raise ValueError("admission demo output must be a new scratch directory")
    controller = level0_admission_scene()
    saved = controller.save(output)
    loaded = CampaignController.load(output)
    replayed = CampaignController.replay(output)
    assert controller.view() == loaded.view() == replayed.view()
    assert controller.events_view() == loaded.events_view() == replayed.events_view()
    actor_view = controller.gameplay_view(principal_id="alice", actor_id="mortal-lin")["actor"]
    report = {
        **saved, "authority_kind": "validated_level0_fixture", "load_replay_equal": True,
        "profile": identity(), "actor": actor_view,
        "contract": controller.view()["gameplay"]["bindings"]["mortal-lin"]["contract"],
    }
    print(json.dumps(report, sort_keys=True, indent=2))
    return report


def run(output):
    output = Path(output)
    if output.exists():
        raise ValueError("demo output must be a new scratch directory")
    interrupted = acceptance_scene()
    alternate = acceptance_scene(interrupted=False)
    multi = multi_interruption_scene()
    reports = {}
    for name, controller in [("interrupted", interrupted), ("alternate", alternate), ("multi-interruption", multi)]:
        saved = controller.save(output / name)
        loaded = CampaignController.load(output / name)
        replayed = CampaignController.replay(output / name)
        assert controller.view() == loaded.view() == replayed.view()
        assert controller.events_view() == loaded.events_view() == replayed.events_view()
        reports[name] = {**saved, "load_replay_equal": True,
                         "lin": controller.gameplay_view(principal_id="alice", actor_id="lin")["actor"]}
    print(json.dumps(reports, sort_keys=True, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    run(parser.parse_args().output)
