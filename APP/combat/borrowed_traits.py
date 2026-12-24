"""``steal_trait``: one physical trait leaves the target and serves the user for as long as the row lasts.

``trait``: "resistances", "speeds" (Fly, Climb, Swim, Burrow), "senses", "regeneration" or "skill" (one it is proficient in, that the user names). The target's own trait is read as it
stands now, switched off on it and given to the user. ``one``: only one of its kinds, which the user picks."""
from __future__ import annotations

from typing import Any

MODES = ("fly", "climb", "swim", "burrow")


def _regeneration(engine: Any, target: Any) -> list[dict[str, Any]]:
    return [{**effect, "applies_to": "target"} for row in getattr(engine, "typed_reaction_rows", {}).get(target.entity_id, [])
            for effect in row.get("effects") or [] if effect.get("type") == "healing" and effect.get("regeneration")]


def held(engine: Any, target: Any, trait: str) -> Any:
    """What there is to take: damage types, {way of moving: feet}, {sense: feet} or the healing rows; empty when none."""
    if trait == "resistances":
        from .factory_compiler import _DAMAGE_TYPES
        from .typed_reactions import _defenses

        return [kind for kind in _DAMAGE_TYPES if _defenses(engine, target, kind, None, None, native=True)["resist"]]
    if trait == "speeds":
        from .movement_speeds import speed

        return {mode: feet for mode in MODES if (feet := int(speed(engine, target, mode)))}
    if trait == "senses":
        from .senses import of

        return {sense: row["range_ft"] for sense, row in of(engine, target).items()}
    if trait == "skill":
        from .ability_checks import _bundle

        return {name: rank for name, rank in (_bundle(engine, target).get("skill_proficiency") or {}).items() if rank}
    return _regeneration(engine, target)


def steal_trait(ctx: Any, eff: dict[str, Any]) -> None:
    from .save_context import pick
    from .typed_executor import run_effects

    trait, lasts = eff["trait"], {"duration": eff["duration"]}
    found = held(ctx.engine, ctx.target, trait)
    if not found:
        return
    name = ctx.action.display_name
    if (eff.get("one") or trait == "skill") and len(found) > 1:
        kept = pick(ctx.engine, ctx.actor, f"choice:steal_{trait}", name, sorted(found), subject=ctx.target,
                    labels={key: key.replace("_", " ").capitalize() for key in found}, trigger=f"{name}: which one?")[0]
        found = {kept: found[kept]} if isinstance(found, dict) else [kept]

    def lose(rule: str, label: str, value: Any = True) -> dict[str, Any]:
        return {"type": "condition", "applies_to": "target", "condition": f"stolen_{trait}", **lasts,
                "condition_data": {"label": f"{name}: {label}", "rule": {rule: value}}}

    if trait == "resistances":
        rows = [{"type": "suppress_resistance", "applies_to": "target", "damage_types": found, **lasts},
                {"type": "resistance", "applies_to": "self", "damage_types": found, **lasts}]
    elif trait == "speeds":
        rows = [lose("special_speeds_lost", "it only walks"),
                {"type": "condition", "applies_to": "self", "condition": "stolen_speeds_held", **lasts,
                 "condition_data": {"label": f"{name}: " + ", ".join(f"{mode.title()} Speed {feet} feet" for mode, feet in found.items()),
                                    **{f"{mode}_speed_ft": feet for mode, feet in found.items()}}}]
    elif trait == "senses":
        rows = [lose("loses_senses", "its special senses are gone", sorted(found))]
        from .senses import _grant
        for sense, feet in found.items():
            _grant(ctx, sense, feet, duration=eff["duration"])
    elif trait == "skill":
        from .ability_checks import skill_rank
        from .needle import numbers_of

        skill, = found
        better = max(0, found[skill] - (skill_rank(ctx.engine, ctx.actor, skill) or 0))
        rows = [{"type": "condition", "applies_to": to, "condition": f"stolen_skill_{to}", **lasts,
                 "condition_data": {"label": f"{name}: {skill} {'lost' if to == 'target' else 'gained'}", "rule": {"check_bonus": {skill: bonus}}}}
                for to, bonus in (("target", -found[skill] * int(numbers_of(ctx.engine, ctx.target)["pb"])), ("self", better * int(ctx.numbers["pb"])))]
    else:
        rows = [lose("no_regeneration", "it does not regenerate"),
                {"type": "ongoing", "applies_to": "self", "condition": "stolen_regeneration", "label": f"{name}: you regenerate", **lasts,
                 "turn_start_effects": found}]
    run_effects(ctx, rows)
