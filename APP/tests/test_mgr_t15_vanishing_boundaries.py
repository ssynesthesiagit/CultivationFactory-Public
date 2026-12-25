"""The automatic seat can choose Vanishing."""

from combat.gate4_adapters import ManualControllerAdapter
from tests.vanishing_native_support import setup, held, is_vanishing
from tests.worker2_support import OWNER, settle, reload



def test_automatic_seat_can_choose_vanishing_without_a_model(tmp_path):
    combat, table, mid = setup(tmp_path, ask=False)
    combat.set_controller_mode(mid, actor_id=OWNER, controller_mode="LOCAL_AUTO")
    engine = combat._load_session(mid).engine
    chosen = next(c for c in engine.legal_candidates()
                  if c.source_definition_id in engine.action_catalog
                  and is_vanishing(c.source_definition_id))
    real = combat.controller

    class SelectedController:
        def choose_primary_action(self, context):
            return ManualControllerAdapter(lambda _: (chosen.candidate_id, ())).choose_primary_action(context)

        def __getattr__(self, name):
            return getattr(real, name)

    combat.controller = SelectedController()
    try:
        settle(table, mid, chosen.candidate_id, auto=True)
    finally:
        combat.controller = real
    assert held(reload(tmp_path, mid).state.actors[OWNER], "invisible")
