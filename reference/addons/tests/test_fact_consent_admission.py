"""Hook-documentation checks cut from APP/tests/test_fact_consent_admission.py (ENGINEIN1B)."""

import pytest

from tests.hook_docs import catalogue


@pytest.mark.parametrize('signature', [
    'journey_source_sheet(sheet, session, actor_id)',
    'journey_acquisition(session, actor_id, source, payload, sheet)',
    'journey_initialize(session, actor_id)',
    'journey_initialized(session)',
    'journey_snapshot_actor(creature, session, actor_id, engine)',
    'journey_encounter_settled(session, actor_id, engine, creature)',
    'journey_scene_end(session, previous_scene_id, current_scene_id)',
    'fact_admission_schema(session, source, subject, kind)',
])
def test_native_admission_and_continuation_contracts_are_in_registry(signature):
    """New providers must find the native contracts in the catalogue itself."""
    registry = catalogue()
    assert signature in registry
