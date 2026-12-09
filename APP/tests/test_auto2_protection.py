"""Sanctuary's native Ward lifetime through a table commit and reload."""
from combat import zones
from combat.canonical import canonical_sha256
from tests.fixture_actions import free_setup_action
from tests.r1i_service_support import FOE, OWNER, SECOND, candidate, fixture, reload

PR = "tianxia.talent.protection."
SANCTUARY = PR + "sanctuary_without_borders"
TALENTS = [PR + "peacebound", SANCTUARY]
LABEL = "Sanctuary Without Borders"


def add_setup(bundle, label, effects, *, targets_foe=False):
    actor_id = bundle["actor_id"]
    source_id = f"action:test.{actor_id}.{label.lower().replace(' ', '_')}"
    bundle["action_catalog"].append(free_setup_action(
        actor_id, source_id, label, effects,
        target_kind="HOSTILE_ENTITY" if targets_foe else "SELF",
        range_ft=60 if targets_foe else None,
    ))
    bundle["actor_template"]["action_ids"].append(source_id)


def seal(bundle):
    bundle.pop("bundle_sha256", None)
    bundle["bundle_sha256"] = canonical_sha256(bundle)


def to_actor(table, mid, commit, who):
    for _ in range(12):
        if table.state(mid)["menu"]["actor_id"] == who:
            return
        commit(table.state(mid)["menu"]["end_turn"])
    raise AssertionError("actor never reached")


def active_ward(engine, owner=OWNER):
    (ward,) = (zone for zone in zones.typed_zones(engine) if zone.owner_id == owner)
    return ward


def conditions(engine, who):
    return {c.condition_id.removeprefix("condition:typed.") for c in engine.state.actors[who].conditions.values()}


