"""Player-facing resource labels shared by engine notices and payment errors."""
from string import capwords


def exhausted_uses_reason() -> str:
    """Compiled per-fight counter explanation for native and Table fallback errors."""
    return ("No uses of this ability remain in this fight; a new fight starts with fresh uses "
            "unless your character starts it with this ability already used up")


def resource_name(resource_id: str) -> str:
    known = {'resource:core.cp': 'Cultivation Points (CP)', 'resource:core.qi': 'Qi',
             'resource:core.stamina': 'Stamina', 'resource:core.resonance': 'Resonance',
             'resource:core.martial_focus': 'Martial Focus'}
    if resource_id in known:
        return known[resource_id]
    if resource_id.startswith('resource:uses.'):
        return 'uses of this ability'
    if resource_id.rsplit('.', 1)[-1] == 'cp':
        return 'Cultivation Points (CP)'
    label = resource_id.rsplit(':', 1)[-1].rsplit('.', 1)[-1]
    return capwords(label.replace('_s_', "'s ").replace('_', ' ').replace('-', ' ')) or 'this resource'


import re

POOLS = {"resource:core.qi": "Qi", "resource:core.stamina": "Stamina",
         "resource:core.resonance": "Resonance"}
POOL_IDS = {*POOLS, "resource:core.cp"}
CP_TOKEN = re.compile(r"\bCP\b(?: \(your Path resource\))*|\bcultivation points?(?: \(your Path resource\))+", re.I)


def paying_pool(engine, holder, row, record=""):
    catalog = getattr(engine, "action_catalog", {})
    action = catalog.get(row.get("source_definition_id"))
    owner_id = action.owner_id if action else row.get("source_actor_id") or row.get("owner_id")
    owner = engine.state.actors.get(owner_id) if owner_id else None
    def pools(actions):
        return {r for a in actions for r, _ in getattr(a, "costs", ()) if r in POOL_IDS}
    bound = pools([action]) if action else set()
    if bound:
        return next(iter(bound)) if len(bound) == 1 else ""
    if record and owner is not None and catalog:
        from .catalog_queries import owned_actions
        related = pools(a for a in owned_actions(engine, getattr(owner, "entity_id", owner_id))
                        if ((a.parameters or {}).get("typed") or {}).get("source") == record)
        if related:
            return next(iter(related)) if len(related) == 1 else ""
    retained = set(getattr(owner, "resources", {})) & POOL_IDS
    return next(iter(retained)) if len(retained) == 1 else ""


def expand_cp(text, pool):
    name = POOLS.get(pool)
    replacement = (name + " (points from the paying Path resource pool)" if name else
                   "cultivation points (paying Path resource pool unavailable in this saved fight)")
    return CP_TOKEN.sub(replacement, text)
