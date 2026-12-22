"""An unowned Rapid Analysis must create no fight-setup work at table creation."""
from tests.hunt24_support import table_fight

RAPID = 'TAL_THE_HIDDEN_EYE_RAPID_ANALYSIS'


def test_unowned_rapid_has_no_setup_or_new_events(tmp_path):
    svc, _, mid = table_fight(tmp_path)
    loaded = svc._load_session(mid)
    assert not loaded.engine.state.setup_tasks
    assert not any(e.source_definition_id == RAPID for e in loaded.engine.events)
