"""Read actor-wide casting numbers and ordinary modifiers from the sealed build.

These numbers belong to the creature. They do not depend on which scoped
action is examined and do not need to be copied into mutable fight state.
"""
from typing import Any


def sealed_actor_numbers(engine: Any, actor: Any) -> dict[str, Any] | None:
    for bundle in getattr(engine, "typed_bundle_documents", ()) or ():
        if bundle.get("actor_id") == actor.entity_id and isinstance(bundle.get("actor_numbers"), dict):
            return dict(bundle["actor_numbers"])
    return None
