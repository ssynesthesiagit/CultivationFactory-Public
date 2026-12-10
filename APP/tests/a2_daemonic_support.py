"""Native-primary selection helper shared by the spirit-vessel and daemonic tests.

Copied verbatim from the donor test module moved to reference/addons/tests.
Used by the daemonic second-pass and spirit-vessel parent/value test modules.
"""


def select_native_primary(combat, mid, name, target):
    """Choose a legal visible primary; keep the shipped AI reaction controller.

    Synthetic native source IDs have no character policy priority. This fixture
    exercises LOCAL_AUTO transport/choices, not native primary policy ranking.
    """
    from combat.gate4_adapters import ManualControllerAdapter
    source = next(a.source_definition_id for a in combat._load_session(mid).engine.action_catalog.values()
                  if a.display_name == name)
    real = combat.controller

    class NativePrimary:
        def choose_primary_action(self, context):
            selected = next(c for c in context.legal_candidates
                            if c.source_definition_id == source and target in c.target_ids)
            return ManualControllerAdapter(lambda _context: (selected.candidate_id, ())).choose_primary_action(context)

        def __getattr__(self, name):
            return getattr(real, name)

    combat.controller = NativePrimary()
