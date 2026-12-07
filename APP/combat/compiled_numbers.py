"""Read actor-wide casting numbers and ordinary modifiers from the sealed build.

These numbers belong to the creature. They do not depend on which scoped
action is examined and do not need to be copied into mutable fight state.
"""
from typing import Any


def body_key(engine: Any, actor: Any) -> tuple[str, int] | None:
    """"Your Body Refining key ability": the sealed body_key_ability (path_keys.feature_key) and its modifier.

    Used by the plug-ins that print it (phoenix_rebirth, parasite_vessel, serpent_coils,
    oni_blood, steel_forms, elephant_sovereign, sword_sphere's Iron Sword Body). An actor
    with no sealed build (a summon) has no Body Refining features: None.
    """
    sealed = sealed_actor_numbers(engine, actor) or {}
    ability = sealed.get("body_key_ability")
    if not ability:
        return None
    return str(ability), int((sealed.get("ability_mods") or {}).get(ability) or 0)


def body_key_mod(engine: Any, actor: Any) -> int:
    """The Body Refining key ability modifier (body_key); 0 for an actor with no sealed build."""
    found = body_key(engine, actor)
    return found[1] if found else 0


def sealed_actor_numbers(engine: Any, actor: Any) -> dict[str, Any] | None:
    for bundle in getattr(engine, "typed_bundle_documents", ()) or ():
        if bundle.get("actor_id") == actor.entity_id and isinstance(bundle.get("actor_numbers"), dict):
            return dict(bundle["actor_numbers"])
    return None
