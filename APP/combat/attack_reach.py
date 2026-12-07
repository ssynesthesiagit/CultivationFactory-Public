"""Pure attack reach shared by native menus, attacks and reactions.

No catalog rewriting, query cache or new saved schema is needed.
"""


def melee(action):
    typed = action.parameters.get('typed') or {}
    attacks = [row for row in typed.get('effects') or [] if row.get('type') == 'attack']
    if attacks:
        return not any('ranged' in str(row.get('attack_kind')) or 'thrown' in str(row.get('attack_kind'))
                       for row in attacks) and not typed.get('range_ft')
    return action.resolution_kind == 'ATTACK' and action.range_ft is None


def bonus(engine, actor, action, *, opportunity=False):
    """Condition-bound reach additions in feet: no engine rule adds any, so zero."""
    return 0


def maximum(engine, actor, action, *, base=None, opportunity=False):
    """Current attack range/reach in feet; None retains an unbounded base query."""
    bound = action.parameters.get("range_from_action")
    if bound:
        # A harmless reach-based technique may use a particular held weapon's
        # current reach without pretending to be an attack itself.
        linked = engine.action_catalog.get(str(bound))
        if linked is None or linked.owner_id != actor.entity_id or linked.parameters.get("range_from_action"):
            raise ValueError("range_from_action requires an owned, direct action binding")
        from .ext.reach_bonus import current_reach
        return current_reach(engine, actor, linked, opportunity=opportunity)
    if base is None:
        base = action.range_ft if action.range_ft is not None else action.reach_ft
    return None if base is None else int(base)


def opportunity_distance(engine, actor, row):
    """Reach of the bound OA attack, independent of whether Reaction is available."""
    action = engine.action_catalog.get(row.get('action_id'))
    if action is None:
        return int(row.get('reach_ft') or 5)
    return maximum(engine, actor, action, base=int(row.get('reach_ft') or 5), opportunity=True)


def spec_maximum(engine, actor, source, spec):
    """Current reach during declaration and after reactions; never cache totals."""
    base = int(spec.get('range_ft') or spec.get('reach_ft') or 5)
    action = spec.get('reach_action') or engine.action_catalog.get(source)
    return base if action is None else maximum(engine, actor, action, base=base)
