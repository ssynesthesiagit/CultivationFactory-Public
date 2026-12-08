from factory_authoring import command4_actions, command4_provider
from factory_authoring.final_compiler.compile_character_v2 import BUCKETS


def test_typed_activations_require_a_final_compiler_bucket(monkeypatch):
    owner = "sphere.test"
    expected = {
        "test.action": "action",
        "test.bonus_action": "bonus_action",
        "test.reaction": "reaction",
        "test.ritual": "procedure",
    }
    unbucketed = ("free_action", "special")
    economies = {
        **expected, "test.ritual": "ritual",
        **{f"test.{economy}": economy for economy in unbucketed},
    }
    mechanics = {
        record_id: {"kind": "base_ability", "sphere_id": owner, "activation": {"economy": economy}}
        for record_id, economy in economies.items()
    }
    monkeypatch.setattr(command4_actions, "authority_mechanics", lambda: mechanics)
    documents = command4_actions.produce_action_documents(
        [
            {
                "record_id": record_id,
                "display_name": "Test ability",
                "parent_sphere_id": owner,
                "source_packet_ids": ["acquired"],
                "full_description": "Action Type: Action",
            }
            for record_id in mechanics
        ],
        acquisition_packets=[{"packet_id": "acquired", "record_id": owner}],
    )

    candidates = documents["Action_Authoring_Candidates.json"]["candidates"]
    surface = documents["Complete_Action_Surface.json"]
    for rows in (candidates, surface["actions"] + surface["procedures"]):
        assert {row["record_id"]: row["bucket"] for row in rows} == expected
        assert all(row["bucket"] in BUCKETS for row in rows)
        assert all(command4_provider._candidate_action_type(row) == row["bucket"] for row in rows)
    assert surface["unresolved"] == []
    assert all(command4_provider._candidate_action_type({"action_type": economy}) is None for economy in unbucketed)
