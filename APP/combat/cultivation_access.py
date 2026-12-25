"""The Cultivation Level the rules compare."""


def cl(engine, actor_id):
    """The Cultivation Level of a creature with a sheet of its own; 1 for any other."""
    bundle = next((row for row in getattr(engine, "typed_bundle_documents", ()) or () if row.get("actor_id") == actor_id), None)
    return int((bundle or {}).get("cl") or 1)
