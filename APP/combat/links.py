"""Links an ability ties between two creatures, or a creature and a fixed point, and later uses, reels in or cuts.

  tie   {"name": "tether", "range_ft": 30, "within_ft_of_first": 30, "duration": ..., "tether_ft": 30, "save": "str", "condition": "bound", "ground": true}
        The user picks the other end by target_selection's words. Without ``tether_ft`` only the first creature carries the link;
        with it both ends do, neither moves farther apart than that, and an end that goes takes the other with it. ``save``: each
        enemy among the ends rolls, and one success leaves nothing tied; ``condition``: what an enemy end suffers for it;
        ``ground``: a fixed point may be the other end. ``split_damage``: both ends share damage without limiting movement.
        ``goes_along`` instead of ``tether_ft``: neither holds the other back, for where one goes, is thrown, falls or teleports, the
        other goes too and ends within 5 ft. Who does it on foot pays double, unless the other is its friend. ``rule``: what each end bears
  tied  {"name": "tether", "effects": [...], "reel_ft": 5, "instead": true, "ends": true}
        ``effects`` reach the other end. ``reel_ft`` pulls the first end that close and keeps the link that short (``instead``: a
        willing other end may be pulled, and nothing is shortened); ``ends`` cuts the link. ``agreed``: only if the other end wants it too.

The first end is the target ("applies_to": "protected": the ally a Reaction shields). "tied <name>" is the state of an end (event_filters)."""
from __future__ import annotations

from dataclasses import replace
from typing import Any

from .relation_models import is_friend, opposed


def links(engine: Any, owner: Any, who: Any, name: str | None) -> list[Any]:
    """The live links of this name that this owner tied to this creature; None for any name or owner."""
    return [held for held in who.conditions.values() if (owner is None or held.source_actor_id == owner.entity_id)
            and held.data.get("link") and (name is None or held.data["link"] == name)
            and (held.data.get("tether_at") or engine.state.actors[held.data["other_end"]].active)]


def _first(ctx: Any, row: dict[str, Any]) -> Any:
    return ctx.engine.state.actors[ctx.typed.get("protects", ctx.actor.entity_id)] if row.get("applies_to") == "protected" else ctx.target or ctx.actor


def tie(ctx: Any, row: dict[str, Any]) -> None:
    from .extra_targets import _burst_center
    from .save_context import pick
    from .target_knowledge import actors_for, can_see
    from .target_selection import select_targets

    engine, actor, name = ctx.engine, ctx.actor, row["name"]
    first = _first(ctx, row)
    options = {other.entity_id: other.display_name for other in select_targets(ctx, row, actors_for(engine, actor))
               if other is not first and other.active and (other is actor or can_see(engine, actor, other))
               and (not row.get("range_ft") or engine._distance_actor_to_actor(actor, other) <= row["range_ft"])}
    if row.get("ground"):
        options["ground"] = "A fixed point"
    chosen = pick(engine, actor, "link", name, list(options), labels=options, subject=first,
                  preferred=[actor.entity_id] if actor.entity_id in options else [], optional=False)
    if not chosen:
        return
    other = engine.state.actors.get(chosen[0])
    shared = {"link": name, **{key: row[key] for key in ("tether_ft", "goes_along", "rule", "label", "ends_if_unconscious") if row.get(key)}}
    if other is None:
        shared["tether_at"] = _burst_center(ctx, {"name": name, "within_ft": row["range_ft"]}).model_dump(mode="json")
    if row.get("split_damage"):
        shared["split_damage"] = True
    ends = [first, other] if other and (row.get("tether_ft") or row.get("goes_along") or row.get("split_damage") or row.get("both_ends")) else [first]
    if row.get("save"):
        dc = int(ctx.numbers["save_dc"])
        if any(opposed(end, actor) and engine._roll_save(end, row["save"].upper(), dc, ctx.source).total >= dc for end in ends):
            return
    held = [_bind(ctx, row, end, {**shared, "other_end": (other if end is first else first).entity_id if other else None}) for end in ends]
    if len(ends) == 2:
        for end, mine, theirs in zip(ends, held, reversed(held)):
            if mine and theirs:
                engine._update_condition_data(end, mine, {**mine.data, "ends_with_instance": theirs.instance_id}, ctx.source)
            elif mine:  # the other end cannot be bound
                engine._remove_condition_instance(end, mine.instance_id, ctx.source)


def _bind(ctx: Any, row: dict[str, Any], end: Any, data: dict[str, Any]) -> Any:
    from .typed_executor import block_condition

    before = set(end.conditions)
    block_condition(replace(ctx, target=end, targets=[end]), {
        "type": "condition", "condition": row["condition"] if row.get("condition") and opposed(end, ctx.actor) else row["name"],
        "applies_to": "target", "duration": row["duration"], "condition_data": data})
    return next((held for key, held in end.conditions.items() if key not in before and held.data.get("link") == row["name"]), None)


def tied(ctx: Any, row: dict[str, Any]) -> None:
    from .save_context import pick
    from .targeting import asks_consent
    from .typed_executor import run_effects

    engine, actor, first = ctx.engine, ctx.actor, _first(ctx, row)
    found = {held.instance_id: (held, engine.state.actors.get(held.data["other_end"])) for held in links(engine, actor, first, row["name"])}
    if row.get("instead"):
        found = {key: (held, other) for key, (held, other) in found.items() if other and other.team_id == actor.team_id}
    labels = {key: ("Reel in " if row.get("instead") else "") + (other.display_name if other else "Fixed point") for key, (_, other) in found.items()}
    chosen = list(found)
    if row.get("instead") or len(chosen) > 1:
        chosen = pick(engine, actor, "link", row["name"], chosen, labels=labels, subject=first, optional=bool(row.get("instead")))
    for key in chosen:
        held, other = found[key]
        if row.get("agreed") and not asks_consent(engine, ctx.intent, other, row["name"], f"Shall {ctx.action.display_name} happen?",
                                                  prefer_accept=is_friend(engine, other, actor), asker=actor):
            continue
        if row.get("reel_ft"):
            _reel(ctx, held, first, other, row["reel_ft"], bool(row.get("instead")))
        if row.get("ends"):
            engine._remove_condition_instance(first, key, ctx.source)
        if other and row.get("give_hp"):
            # A willing donor chooses a direct loss it can survive; no other end may pay.
            most = min(row["give_hp"], first.current_hp - 1, other.maximum_hp - other.current_hp)
            if most > 0:
                amounts = [str(n) for n in range(most, 0, -1)]
                gift = pick(engine, first, "give_hp", row["name"], amounts, subject=other, intent=ctx.intent,
                            labels={n: f"Give {n} HP to {other.display_name}" for n in amounts}, preferred=amounts[:1])
                if gift:
                    run_effects(replace(ctx, actor=first, target=other, targets=[other]),
                                [{"type": "hp_cost", "amount": int(gift[0]), "restore_times": 1}])
        if other and row.get("effects"):
            run_effects(replace(ctx, target=other, targets=[other]), row["effects"])
            if row.get("also_mover"):
                run_effects(replace(ctx, target=first, targets=[first]), row["effects"])


def partners(engine: Any, actor: Any) -> list[Any]:
    """Whoever is tied to it so that the two go everywhere together."""
    return [other for held in actor.conditions.values() if held.data.get("goes_along") and (other := engine.state.actors[held.data["other_end"]]).active]


def follow(engine: Any, kwargs: dict[str, Any]) -> None:
    """It is somewhere else now: whoever is tied to it comes along, and falls for itself if it fell."""
    from .falling import _fall
    from .movement_paths import to_nearest_space

    mover, source = engine.state.actors[kwargs["actor_id"]], kwargs["source_definition_id"]
    for other in partners(engine, mover):
        if kwargs["payload"].get("fall_distance_ft") and other.position.z > mover.position.z:
            edge = mover.position.model_copy(update={"z": other.position.z})
            to_nearest_space(engine, other, source, by=mover, near=edge, avoid=frozenset((c[0], c[1]) for c in engine._actor_cells(mover)))
            _fall(engine, other, source, None, None, False)
        if engine._distance_actor_to_actor(mover, other) > 5:
            to_nearest_space(engine, other, source, by=mover, near=mover.position)


def _reel(ctx: Any, held: Any, first: Any, other: Any, feet: int, instead: bool) -> None:
    from .typed_executor import _push, condition_immune
    from .voluntary_movement import tether

    engine, actor = ctx.engine, ctx.actor
    pulled, anchor = (other, first.position) if instead else (first, tether(engine, held, first)[0])
    distance = engine.grid.distance_ft(pulled.position, anchor) - feet
    willing = pulled.team_id == actor.team_id
    if distance > 0 and (willing or not condition_immune(engine, pulled, "forced_movement", source=actor)):
        _push(ctx, pulled, distance, pull=True, spot=anchor, willing=willing)
    if instead or held.instance_id not in first.conditions:
        return
    engine._update_condition_data(first, held, {**held.data, "tether_ft": feet}, ctx.source)
    if other:
        far = other.conditions[held.data["ends_with_instance"]]
        engine._update_condition_data(other, far, {**far.data, "tether_ft": feet}, ctx.source)


def cut(ctx: Any, spec: dict, row: dict) -> None:
    """Run a connection cut. Only effects actually removed by this cut identify the other end.
    ``both_ends`` affects all live ends; ``either_end`` offers one paid follow-up, or ``pull_area`` instead."""
    from .effect_choose_from import picked_options
    from .effect_kinds import _recenter, republish
    from .gate2_engine import _areas_of, _legal_center
    from .gate2_runtime_models import Position
    from .needle import cell_id
    from .save_context import pick
    from .typed_executor import run_effects

    engine, target, kind = ctx.engine, ctx.target, row['connection']
    actors, ends = engine.state.actors, {target.entity_id: target}
    if kind in ('summoner', 'tied'):
        others = {target.summon['owner']} if target.summon else set()
        if kind == 'tied':
            others.update(c.data['other_end'] for c in links(engine, None, target, None) if c.data['other_end'])
        if not others and kind == 'summoner':
            return
        if len(others) > 1:
            others = pick(engine, ctx.actor, 'link', spec['name'], sorted(others), subject=target, optional=False,
                          labels={key: actors[key].display_name for key in others})
        ends.update((key, actors[key]) for key in others)
    start = len(engine.events)
    run_effects(ctx, row['effects'])
    if kind in ('source', 'concentration'):
        events, lost = engine.events[start:], set()
        if kind == 'source':
            other_ids = {e.payload['gate3_condition_before']['source_actor_id'] for e in events if e.event_type == 'CONDITION_REMOVED'
                         and target.entity_id in e.target_ids and e.payload['gate3_condition_before']['condition_id'].split('.')[-1] in row['effects'][0]['conditions']}
        else:
            lost = {e.source_definition_id for e in events if e.event_type == 'CONCENTRATION_ENDED' and e.actor_id == target.entity_id}
            other_ids = {key for e in events if e.event_type in ('CONDITION_REMOVED', 'MODIFIER_REMOVED') and e.source_definition_id in lost for key in e.target_ids}
        if not other_ids and not lost:
            return
        ends.update((key, actors[key]) for key in other_ids if key in actors)
    if not pick(engine, ctx.actor, 'both_ends', spec['name'], ['Affect both ends'], subject=target):
        return
    live = {key: other for key, other in ends.items() if other.active}
    for other in live.values():
        run_effects(ctx.on_hit_context(other), spec['both_ends'])
    if not (follow := spec.get('either_end')):
        return
    options = [dict(follow, label=key, display_label=f"{follow['name']}: {other.display_name}") for key, other in live.items()]
    if kind == 'area' and (zones := _areas_of(engine, target, spec['pull_area']['source'])):
        options.append({'label': spec['pull_area']['name'], 'effects': []})
    for choice in picked_options(ctx, {'name': spec['name'] + ': follow up', 'options': options, 'allow_decline': True}):
        if choice['label'] in live:
            run_effects(ctx.on_hit_context(live[choice['label']]), choice['effects'])
            return
        zone, cells = zones[0], {}
        for x, y, z in engine.grid.effect_ray_cells(zone.center, ctx.actor.position)[1:]:
            cell = Position(x=x, y=y, z=z)
            if not _legal_center(engine, cell) or engine.grid.distance_ft(zone.center, cell) > spec['pull_area']['distance_ft']:
                break
            cells[cell_id(cell)] = cell
        for key in pick(engine, ctx.actor, 'pull_area', choice['label'], list(cells), subject=target):
            _recenter(engine, zone, cells[key])
            republish(engine, zone, ctx.source)
