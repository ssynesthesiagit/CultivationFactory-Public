"""Synthetic structured domains for provider transport and overlay contract tests."""
import pytest

from app.core import canonical_json, sha256_file, sha256_json
from factory_authoring import command4_provider as provider


@pytest.fixture(autouse=True)
def synthetic_field_domains(monkeypatch):
    original_identity = provider._field_domain_identity
    original_project = provider._structured_fields_from_typed
    original_domain = provider._provider_field_domain

    def identity(candidate):
        if "fixture_mechanics" not in candidate:
            return original_identity(candidate)
        return {"record_id": candidate["record_id"], "mechanics_sha256": sha256_json(candidate["fixture_mechanics"])}

    def project(record_id, candidate):
        if "fixture_mechanics" not in candidate:
            return original_project(record_id, candidate)
        mechanics = candidate["fixture_mechanics"]
        if mechanics.get("cost") is None:
            return {"action_type": mechanics["action_type"], "cost": None}
        return {"action_type": mechanics["action_type"], **mechanics["cost"]}

    def domain(candidate, field):
        if "fixture_mechanics" not in candidate:
            return original_domain(candidate, field)
        options = candidate["fixture_mechanics"]["fields"][field]
        if options is None:
            raw = provider._domain_record((), kind="server_proven_not_applicable")
        else:
            raw = provider._domain_record(tuple(options), kind="source_quote")
        return provider._domain_with_selection_tokens(candidate, field, raw)

    monkeypatch.setattr(provider, "_field_domain_identity", identity)
    monkeypatch.setattr(provider, "_structured_fields_from_typed", project)
    monkeypatch.setattr(provider, "_provider_field_domain", domain)


def with_fixture_mechanics(candidate):
    candidate["fixture_mechanics"] = {
        "action_type": candidate["action_type"],
        "cost": {
            "cost": "None",
            "resource_costs": [],
            "resource_gains": [],
            "resource_requirements": [],
            "resource_cost_options": [],
        },
        "fields": {field: [candidate[field]] for field in provider._PROVIDER_AUTHORABLE_FIELDS},
    }
    candidate["resource_cost_options"] = []
    candidate["mechanics_source"] = {"authority": "sealed_test_lock"}
    return candidate


def seal_command4_workspace(root, documents, packets):
    """Write a synthetic sealed workspace with no store or installed packet inputs."""
    (root / "Command_4").mkdir(parents=True)
    (root / "Command_2").mkdir()
    paths = {
        **{f"Command_4/{name}": doc for name, doc in documents.items()},
        "Command_2/Rules_Selection_Packets.json": {"packets": packets},
        "Workspace_Manifest.json": {"workspace_status": "FACTORY_COMMAND_1_TO_4_WORKSPACE_COMPLETE"},
    }
    for path, doc in paths.items():
        (root / path).write_text(canonical_json(doc), encoding="utf-8")
    (root / "SHA256SUMS.txt").write_text(
        "".join(f"{sha256_file(root / path)}  {path}\n" for path in sorted(paths)), encoding="utf-8",
    )
