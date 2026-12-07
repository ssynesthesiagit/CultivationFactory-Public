"""Sanctuary Without Borders from reviewed authority, through the real table."""
import pytest

from tests.r1i_service_support import FOE, OWNER, SECOND, candidate, fixture, reload
from tests.test_auto2_protection import LABEL, TALENTS, active_ward, add_setup, conditions, seal, to_actor
from tests.test_r1i_round3 import resolve

BLOSSOM = "tianxia.talent.flowers.blossom_of_the_final_breath"
BINDING = "TAL_FATE_BINDING_WORD"
QI = "resource:core.qi"


@pytest.mark.parametrize("prior_ward", [False, True])
def test_sanctuary_raises_one_paid_ward(prior_ward, tmp_path):
    combat, table, mid, _, commit = fixture(tmp_path, TALENTS, allies=[SECOND], wide=True)
    prior_id = None
    if prior_ward:
        commit(candidate(table, mid, "Ward: Peacebound (Persistent)"))
        prior_id = active_ward(reload(tmp_path, mid)).zone_id
        commit(table.state(mid)["menu"]["end_turn"])
        to_actor(table, mid, commit, OWNER)

    qi_before = combat._load_session(mid).engine.state.actors[OWNER].resources[QI]
    groups = [group for group in table.state(mid)["menu"]["actions"] if LABEL in group["label"]]
    assert len(groups) == 1 and len(groups[0]["options"]) == 1
    commit(groups[0]["options"][0]["candidate_id"])
    engine = reload(tmp_path, mid)
    ward = active_ward(engine)
    owner = engine.state.actors[OWNER]
    assert ward.zone_id != prior_id
    assert ward.center == owner.position and ward.duration_rounds == 10
    assert ward.trigger_profile["name"] == LABEL + " Ward"
    assert owner.concentration.zone_id == ward.zone_id
    assert owner.resources[QI] == qi_before - 5

    # The normal Ward path must also recognize and replace this standalone Ward.
    commit(table.state(mid)["menu"]["end_turn"])
    to_actor(table, mid, commit, OWNER)
    commit(candidate(table, mid, "Ward: Peacebound (Persistent)"))
    engine = reload(tmp_path, mid)
    assert active_ward(engine).trigger_profile["name"] == "Peacebound Ward"


def _setup(bundles):
    for bundle in bundles:
        who = bundle["actor_id"]
        if who == OWNER:
            continue
        # Only the real source's save DC changes. Its compiled effects, costs,
        # delivery and condition lifetime all run intact.
        for action in bundle["action_catalog"]:
            typed = action["parameters"].get("typed") or {}
            if typed.get("source") in {BLOSSOM, BINDING}:
                typed["numbers"]["save_dc"] = 60
        if who == FOE:
            add_setup(bundle, "Setup conditions", [
                {"type": "condition", "condition": condition, "applies_to": "target", "duration": "one_minute"}
                for condition in ("grappled", "frightened", "frightened", "poisoned")
            ], targets_foe=True)
        add_setup(bundle, "Setup fear", [
            {"type": "condition", "condition": "frightened", "applies_to": "self", "duration": "one_minute"},
        ])
        if who == SECOND:
            add_setup(bundle, "Setup teleport", [{"type": "teleport", "applies_to": "self", "distance_ft": 30}])
        seal(bundle)


def _ward_triggers(engine, ward, who):
    return [e.payload["moment"] for e in engine.events
            if e.event_type == "PASSIVE_TRIGGERED" and e.payload.get("zone_id") == ward.zone_id and who in e.target_ids]


def test_ally_start_ends_every_effect_and_reentry_shares_the_turn_limit(tmp_path):
    pb = 5  # deliberately different from the recipient's PB
    combat, table, mid, send, commit = fixture(tmp_path, TALENTS, foe_talents=[BLOSSOM], allies=[SECOND], wide=True,
                                               owner_pb=pb, bundle_transform=_setup, seed="SANCTUARY-ALLY")
    commit(candidate(table, mid, LABEL))
    to_actor(table, mid, commit, FOE)
    commit(candidate(table, mid, "Setup conditions", SECOND))
    commit(candidate(table, mid, "Blossom of the Final Breath", SECOND))
    engine = reload(tmp_path, mid)
    ward = active_ward(engine)
    present = conditions(engine, SECOND)
    assert {"grappled", "frightened", "final_breath_blossom"} <= present
    assert sum(c.condition_id.endswith(".frightened") for c in engine.state.actors[SECOND].conditions.values()) == 2
    prior = _ward_triggers(engine, ward, SECOND)

    to_actor(table, mid, commit, SECOND)
    engine = reload(tmp_path, mid)
    assert {"grappled", "frightened", "final_breath_blossom"}.isdisjoint(conditions(engine, SECOND))
    assert "poisoned" in conditions(engine, SECOND)
    assert engine.state.actors[SECOND].temporary_hp == pb
    assert _ward_triggers(engine, ward, SECOND) == [*prior, "start"]

    commit(candidate(table, mid, "Setup fear"))
    for x in (8, 7):  # Leave and re-enter on the same turn, across separate commits.
        resolve(combat, mid, send, candidate(table, mid, "Setup teleport"),
                {"choice:needle.teleport_destination": f"cell:{x},6"})
        assert combat._load_session(mid).engine.state.actors[SECOND].position.x == x
    engine = reload(tmp_path, mid)
    assert "frightened" in conditions(engine, SECOND)
    assert _ward_triggers(engine, ward, SECOND) == [*prior, "start"]

    commit(table.state(mid)["menu"]["end_turn"])
    to_actor(table, mid, commit, SECOND)
    engine = reload(tmp_path, mid)
    assert "frightened" not in conditions(engine, SECOND)
    assert engine.state.actors[SECOND].temporary_hp == pb
    assert _ward_triggers(engine, ward, SECOND) == [*prior, "start", "start"]


def test_sanctuary_ends_a_curse_source_and_does_not_benefit_the_enemy(tmp_path):
    combat, table, mid, _, commit = fixture(tmp_path, TALENTS, foe_talents=[BINDING], allies=[SECOND], wide=True,
                                            bundle_transform=_setup, seed="SANCTUARY-CURSE")
    commit(candidate(table, mid, LABEL))
    to_actor(table, mid, commit, FOE)
    # Binding Word is a printed Fate curse. It is still live at the target's
    # next start, as its own expiry is the source's next start.
    commit(candidate(table, mid, "Binding Word", SECOND))
    commit(candidate(table, mid, "Setup fear"))
    engine = reload(tmp_path, mid)
    (restrained,) = (c for c in engine.state.actors[SECOND].conditions.values() if c.condition_id.endswith(".restrained"))
    assert engine.action_catalog[restrained.source_definition_id].parameters["typed"]["source"] == BINDING

    to_actor(table, mid, commit, SECOND)
    engine = reload(tmp_path, mid)
    ward = active_ward(engine)
    assert "restrained" not in conditions(engine, SECOND)
    assert engine.state.actors[SECOND].temporary_hp == 4

    to_actor(table, mid, commit, FOE)
    engine = reload(tmp_path, mid)
    assert "frightened" in conditions(engine, FOE)
    assert engine.state.actors[FOE].temporary_hp == 0
    assert not _ward_triggers(engine, ward, FOE)
