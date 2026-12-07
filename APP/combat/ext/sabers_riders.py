"""Shared effect types and hit seams (any ability's typed rows may use them; each is inert unless a row names it):
  if_target_state   {"marks": [...], "conditions": [...], "bloodied": bool, "effects": [...]}: the nested rows run only against a target
                    that bears one of the user's named marks, one of the typed conditions, or is Bloodied.
  if_adjacent       {"effects": [...]}: only when the user ends within 5 feet of the target.
  cone_passage      on a failed save of an area technique: allies who move through the area do not provoke Opportunity Attacks from
                    creatures that failed the save until the start of the user's next turn (a condition read by opportunity_allowed).
  choose_hit_target {"effects": [...]}: the rows run on one creature this activation hit (asked of a player; the AI takes the first),
                    including zero-damage hits.
Hooks: attack_result (remember_choice_hits), opportunity_allowed (cone_passage), and hit_snapshot / hit_final, the native receipt
adapter for stance hit riders marked ``target_at_hit`` (combat/stances.py hit_target_receipt).

The old add-on is kept read-only in reference/addons/combat/ext/sabers_riders.py (STRIPALL 2026-12-07).
"""

from __future__ import annotations

import copy
from typing import Any

from . import effect, hook

PASSAGE = "condition:typed.cone_passage"


@effect("if_target_state")
def if_target_state(ctx: Any, eff: dict[str, Any]) -> None:
    from ..typed_executor import mark_condition_id, run_effects

    target = ctx.target
    if target is None or not target.active:
        return
    wanted = {f"condition:typed.{name}" for name in eff.get("conditions") or []}
    wanted |= {mark_condition_id(name, ctx.actor.entity_id) for name in eff.get("marks") or []}
    bloodied = bool(eff.get("bloodied")) and target.current_hp * 2 <= target.maximum_hp
    if bloodied or any(c.condition_id in wanted for c in target.conditions.values()):
        run_effects(ctx, copy.deepcopy(eff.get("effects") or []))


@effect("if_adjacent")
def if_adjacent(ctx: Any, eff: dict[str, Any]) -> None:
    from ..typed_executor import run_effects

    target = ctx.target
    if target is not None and target.active and ctx.engine._distance_actor_to_actor(ctx.actor, target) <= 5:
        run_effects(ctx, copy.deepcopy(eff.get("effects") or []))


@effect("cone_passage")
def cone_passage(ctx: Any, eff: dict[str, Any]) -> None:
    from ..typed_executor import area_cells

    target = ctx.target
    area = ctx.typed.get("area") or {}
    aim = ctx.damage_cache.get("_checkpoint_aim")
    if target is None or not target.active or aim is None or not area.get("size_ft"):
        return
    cells = area_cells(ctx.engine, ctx.actor.position, aim, area) or ()
    extra = {}
    if eff.get("choose_allies"):
        from .needle import CHOICE, ask, checkpoint_id
        key = "_sabers_passage_allies"
        if key not in ctx.damage_cache:
            allies = sorted((a for a in ctx.engine.state.actors.values() if a.active
                             and a.entity_id != ctx.actor.entity_id and a.team_id == ctx.actor.team_id),
                            key=lambda a: a.entity_id)
            ids = [a.entity_id for a in allies]
            ctx.damage_cache[key] = ask(ctx.engine, ctx.intent, checkpoint_id(ctx.engine, key, ctx.source),
                ctx.actor, CHOICE + "sabers_passage_allies", ids, minimum=0, maximum=len(ids),
                labels={a.entity_id: a.display_name for a in allies}, allow_decline=True, preferred=ids,
                name=ctx.action.display_name,
                prompt=f"{ctx.action.display_name}: choose allies who can move through the line without "
                       f"Opportunity Attacks from creatures that failed the save until your next turn starts. No extra cost.") if ids else []
        extra["allies"] = list(ctx.damage_cache[key] or [])
    ctx.engine._apply_condition(target, PASSAGE, ctx.source, ctx.actor.entity_id, expires_on="START_OF_SOURCE_NEXT_TURN",
                                data={"team": ctx.actor.team_id, **extra, "cells": ";".join(f"{cell.x},{cell.y}" for cell in cells),
                                      "label": f"Makes no Opportunity Attacks against {ctx.actor.display_name}'s allies moving through the cut"})


@effect("choose_hit_target")
def choose_hit_target(ctx: Any, eff: dict[str, Any]) -> None:
    from dataclasses import replace

    from ..typed_executor import run_effects
    from .choice_prompt import action_context
    from .needle import CHOICE, ask, checkpoint_id

    hit = []
    for target_id in ctx.damage_cache.get("_choose_hit_targets", ()):
        creature = ctx.engine.state.actors.get(target_id)
        if creature is not None and creature.active and creature.entity_id != ctx.actor.entity_id:
            hit.append(creature)
    if not hit:
        return
    ids = [creature.entity_id for creature in hit]
    picked = ask(ctx.engine, ctx.intent, checkpoint_id(ctx.engine, "CHOOSE_HIT", ctx.source), ctx.actor, CHOICE + "choose_hit_target", ids,
                 labels={creature.entity_id: creature.display_name for creature in hit}, name=ctx.action.display_name,
                 prompt=f"{ctx.action.display_name}: {eff.get('prompt') or 'choose one creature you hit'}.",
                 prompt_context=action_context(ctx.engine, ctx.actor, ctx.source, hit[0]))
    chosen = next((creature for creature in hit if creature.entity_id == (picked or ids)[0]), hit[0])
    run_effects(replace(ctx, targets=[chosen], target=chosen), copy.deepcopy(eff.get("effects") or []))


@hook("attack_result")
def remember_choice_hits(ctx: Any, target: Any, hit: bool, critical: bool) -> None:
    """Resolution-local successful attacks for the opt-in choose_hit_target effect; no fight-history lookup."""
    if not hit or not any(row.get("type") == "choose_hit_target" for row in ctx.typed.get("effects") or []):
        return
    targets = ctx.damage_cache.setdefault("_choose_hit_targets", [])
    if target.entity_id not in targets:
        targets.append(target.entity_id)


@hook("opportunity_allowed")
def passage_no_opportunity(engine: Any, reactor: Any, mover: Any) -> bool | None:
    for condition in reactor.conditions.values():
        if condition.condition_id != PASSAGE or (condition.data or {}).get("team") != mover.team_id:
            continue
        if "allies" in condition.data and mover.entity_id not in condition.data["allies"]:
            continue
        if f"{mover.position.x},{mover.position.y}" in str((condition.data or {}).get("cells") or "").split(";"):
            return False
    return None


@hook("hit_snapshot")
def stance_target_snapshot(engine: Any, actor: Any, target: Any, attack_context: Any, intent: Any) -> dict[str, Any] | None:
    from ..stances import hit_target_receipt
    receipt = hit_target_receipt(engine, actor, target)
    return {"stance_targets_at_hit": receipt} if receipt else None


@hook("hit_final")
def stance_target_final(ctx: Any, target: Any, kind: str) -> None:
    if "stance_targets_at_hit" in ctx.hit_snapshots:
        ctx.damage_cache.setdefault("_stance_hit_targets", {})[target.entity_id] = copy.deepcopy(ctx.hit_snapshots["stance_targets_at_hit"])
