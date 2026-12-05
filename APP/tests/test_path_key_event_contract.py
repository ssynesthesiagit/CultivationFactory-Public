"""The canonical event must preserve exactly one recorded Path key."""
import json
from pathlib import Path

from jsonschema import Draft202012Validator


def test_path_acquisition_event_requires_exactly_one_ability_code():
    schema_path = Path(__file__).resolve().parents[1] / "schemas/Advancement_Event_v3.schema.json"
    validator = Draft202012Validator(json.loads(schema_path.read_text(encoding="utf-8")))
    path_id = "tianxia.path.body_refining"
    digest = "0" * 64
    binding = {"pack_id": "test-pack", "pack_version": "1", "pack_hash": digest, "record_hash": digest}
    source = {"source_id": "test-source", "source_hash": digest, "source_anchor": "path", "source_path": "path.md"}
    event = {
        "schema_version": "TianxiaFoundry.AdvancementEvent.v3",
        "event_id": "path-event", "project_id": "test-project", "project_revision": 1, "sequence": 1,
        "event_type": "acquire", "legal_channel": "path-selection", "created_at": "2026-12-02T00:00:00Z",
        "effective_point": {"kind": "background_creation", "character_cl": 1, "order": 1},
        "subject": {"record_id": path_id, "content_type": "path"},
        "content_binding": {**binding, "catalog_build_id": "test-build"},
        "source_evidence": [source],
        "created_records": [path_id], "updated_records": [], "retired_records": [],
        "idempotency_key": "test-1", "previous_event_hash": digest,
        "state_before_hash": digest, "state_after_hash": digest, "event_hash": digest,
        "advancement": {
            "kind": "path_acquisition", "target_cl": 1, "details": {"key_ability": "DEX"},
            "calculation": {"rule_id": "path-selection", "formula": None, "inputs": {}, "outputs": {}, "trace": {}},
            "authority_bindings": [{
                **binding, **source, "record_id": path_id, "role": "path", "causal_event_id": None,
            }],
        },
    }
    validator.validate(event)
    for details in ({}, {"key_ability": "XYZ"}, {"key_ability": "DEX", "amount": 1}):
        event["advancement"]["details"] = details
        errors = list(validator.iter_errors(event))
        assert errors, details
        assert all(list(error.absolute_path)[:2] == ["advancement", "details"] for error in errors)
