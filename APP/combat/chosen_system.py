"""One whole system of a creature's cultivation: an Aspect, its Subpath, its Foundation, or one feature of its Path.

  choose_system  {"applies_to": "target", "name": ..., "effects": rows}: the user picks one of the systems this creature uses in a
                 fight, then the rows run with "$system" (its id) and "$label" (its name) filled in. "of": "techniques" lists its
                 single abilities instead ("aspects": only those of these systems, ["any"]: only an Aspect's), "of": "creatures" the others in the fight,
                 "of": "immunities" the damage types it is Immune to.

The condition rule ``bars_system`` [ids] closes a system, and ``true`` every one of them: its buttons, Reactions and passive answers are gone for as long as the
condition lasts. What it built into the body (scores, Hit Points, proficiencies) stays.
"""
from __future__ import annotations

from collections import Counter
from typing import Any


def system_of(ability: str) -> str:
    from .typed_numbers import authority_mechanics

    aspect = (authority_mechanics().get(ability) or {}).get("aspect_id")
    base = ability.split("#")[0]
    if aspect or base.startswith("tianxia.path."):  # a Path's features (a Golden Core, a Domain Armament) are systems of their own
        return aspect or base
    return base.rsplit(".", 1)[0].removesuffix(".feature")


def label(system: str) -> str:
    kind, _, name = system.partition(".")
    return ("Foundation" if kind == "foundation" else system.rsplit(".", 1)[-1].replace("_", " ").title()) if name else system


def _used(engine: Any, actor: Any, named: Any = system_of) -> Counter:
    from .typed_numbers import authority_mechanics

    typed = [((action.parameters or {}).get("typed") or {}).get("source") for action in engine.action_catalog.values() if action.owner_id == actor.entity_id]
    rows = [row.get("feature_id") for rows in (engine.typed_reaction_rows, engine.typed_passive_rows) for row in rows.get(actor.entity_id, ())]
    return Counter(named(ability) for ability in (*typed, *rows) if ability and ability.split("#")[0] in authority_mechanics())


def _choices(engine: Any, actor: Any, row: dict[str, Any]) -> dict[str, str]:
    if "of" not in row:
        return {system: label(system) for system, _count in _used(engine, actor).most_common() if system not in barred(actor)}
    if row["of"] == "creatures":
        return {other.entity_id: other.display_name for other in engine.state.actors.values() if other.active and other is not actor}
    if row["of"] == "immunities":
        from .factory_compiler import _DAMAGE_TYPES
        from .typed_reactions import target_immune

        return {kind: kind.title() for kind in _DAMAGE_TYPES if target_immune(engine, actor, kind, {})}
    names = {typed["source"].split("#")[0]: action.display_name.split(":")[0] for action in engine.action_catalog.values()
             if action.owner_id == actor.entity_id and (typed := (action.parameters or {}).get("typed") or {}).get("source")}
    return {ability: names[ability] for ability in _used(engine, actor, lambda ability: ability.split("#")[0]) if ability in names
            and (not row.get("aspects") or system_of(ability) in row["aspects"] or row["aspects"] == ["any"] and ".aspect." in system_of(ability))}


def _filled(value: Any, picked: str, name: str) -> Any:
    """The rows with this pick in them; the rows of a further pick inside them wait for that one."""
    if isinstance(value, dict):
        return {key: item if key == "effects" and value.get("type") == "choose_system" else _filled(item, picked, name) for key, item in value.items()}
    if isinstance(value, list):
        return [_filled(item, picked, name) for item in value]
    return value.replace("$system", picked).replace("$label", name) if isinstance(value, str) else value


def choose(ctx: Any, row: dict[str, Any]) -> None:
    from .needle import CHOICE, ask, checkpoint_id
    from .typed_executor import effect_subjects, run_effects

    for subject in effect_subjects(ctx, row, harmful=True):
        systems = _choices(ctx.engine, subject, row)
        if not systems:
            continue
        picked = ask(ctx.engine, ctx.intent, checkpoint_id(ctx.engine, "CHOOSE_SYSTEM", ctx.source, subject.entity_id), ctx.actor, CHOICE + "system",
                     list(systems), labels=systems, preferred=list(systems)[:1], required=True, target_id=subject.entity_id, name=row["name"],
                     prompt=f"{row['name']}: choose one of {subject.display_name}.")[0]
        run_effects(ctx, _filled(row["effects"], picked, systems[picked]))


def barred(actor: Any) -> set[Any]:
    return {system for held in actor.conditions.values() if (named := ((held.data or {}).get("rule") or {}).get("bars_system"))
            for system in ([True] if named is True else named)}


def closes(closed: set[Any], ability: str) -> bool:
    return True in closed or bool({system_of(ability), ability.split("#")[0]} & closed)
