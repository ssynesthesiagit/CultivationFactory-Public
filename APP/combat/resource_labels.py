"""Player-facing resource labels shared by engine notices and payment errors."""
from path_keys import BY_RESOURCE, PATHS, POOL_NAMES
from string import capwords

# Counters of how often an ability can still be used, not pools a player spends from.
COUNTERS = ('resource:uses.', 'resource:item.alchemy.', 'resource:alchemy.place')


def exhausted_uses_reason() -> str:
    """Compiled per-fight counter explanation for native and Table fallback errors."""
    return ("No uses of this ability remain in this fight; a new fight starts with fresh uses "
            "unless your character starts it with this ability already used up")


def resource_name(resource_id: str, amount=None) -> str:
    if resource_id in BY_RESOURCE or resource_id in POOL_NAMES:
        pool = POOL_NAMES[resource_id] if resource_id in POOL_NAMES else PATHS[BY_RESOURCE[resource_id]]["points"]
        return pool.removesuffix("s") if amount == 1 and pool.endswith(" Points") else pool
    known = {'resource:core.cp': 'Cultivation Points (CP)',
             'resource:core.martial_focus': 'Martial Focus'}
    if resource_id in known:
        return known[resource_id]
    if resource_id.startswith(COUNTERS):
        return 'use of this ability' if amount == 1 else 'uses of this ability'
    if resource_id.rsplit('.', 1)[-1] == 'cp':
        return 'Cultivation Points (CP)'
    label = resource_id.rsplit(':', 1)[-1].rsplit('.', 1)[-1]
    return capwords(label.replace('_s_', "'s ").replace('_', ' ').replace('-', ' ')) or 'this resource'


import re

POOLS = POOL_NAMES
POOL_IDS = {*POOLS, "resource:core.cp"}
CP_TOKEN = re.compile(r"\bCP\b(?: \(your Path resource\))*|\bcultivation points?(?: \(your Path resource\))+", re.I)


def _record_pools(catalog):
    pools = {}
    for action in catalog.values():
        source = (action.parameters.get("typed") or {}).get("source")
        if source:
            pools.setdefault((action.owner_id, source), set()).update(r for r, _ in getattr(action, "costs", ()) if r in POOL_IDS)
    return pools


def paying_pool(engine, holder, row, record=""):
    catalog = getattr(engine, "action_catalog", {})
    action = catalog.get(row.get("source_definition_id"))
    owner_id = action.owner_id if action else row.get("source_actor_id") or row.get("owner_id")
    owner = engine.state.actors.get(owner_id) if owner_id else None
    bound = {r for r, _ in getattr(action, "costs", ()) if r in POOL_IDS} if action else set()
    if bound:
        return next(iter(bound)) if len(bound) == 1 else ""
    if record and owner is not None and catalog:
        from .catalog_queries import catalog_fact
        related = catalog_fact(engine, "record_pools", _record_pools).get((getattr(owner, "entity_id", owner_id), record))
        if related:
            return next(iter(related)) if len(related) == 1 else ""
    retained = set(getattr(owner, "resources", {})) & POOL_IDS
    return next(iter(retained)) if len(retained) == 1 else ""


def expand_cp(text, pool):
    name = POOLS.get(pool)
    replacement = (name + " (points from the paying Path resource pool)" if name else
                   "cultivation points (paying Path resource pool unavailable in this saved fight)")
    return CP_TOKEN.sub(replacement, text)
