"""The previously reviewed mode slots now come from one typed row."""
import pytest

from app.core import sha256_json
from combat.typed_numbers import authority_mechanics
from factory_authoring.command4_actions import produce_action_documents
from factory_authoring.command4_provider import _provider_authorable_fields, _provider_field_domain


@pytest.mark.parametrize("record_id", [
    "TAL_KARMA_INVOKE_THE_LEDGER",
    "TAL_KARMA_SETTLE_MINOR_ACCOUNT",
])
def test_typed_modes_and_domain_tokens_survive_a_display_text_rewrite(record_id):
    mechanic = authority_mechanics()[record_id]

    def candidate(text):
        docs = produce_action_documents([{
            "record_id": record_id,
            "display_name": mechanic["name"],
            "source_packet_ids": ["acquired"],
            "full_description": text,
        }], acquisition_packets=[{"packet_id": "acquired", "record_id": record_id}])
        assert docs["Complete_Action_Surface.json"]["unresolved"] == []
        [row] = docs["Complete_Action_Surface.json"]["actions"]
        return row

    before = candidate("Old display wording.")
    after = candidate("A rewrite with conflicting labels.\nCost: 99 Qi\nAction Type: Reaction")
    for row in (before, after):
        assert row["mechanics_source"] == {"record_id": record_id, "typed_row_sha256": sha256_json(mechanic)}
        assert _provider_authorable_fields(row) == ()
        assert "Debt" in row["effect"]
        assert "Grace" in row["effect"]
    assert _provider_field_domain(before, "effect") == _provider_field_domain(after, "effect")
