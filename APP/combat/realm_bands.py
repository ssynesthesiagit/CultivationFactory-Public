"""The Cultivation Level bands of the four printed realms, in one table.

Users: combat/table_advance.py (realm_of, and the Realm check in its constraint reader) and
combat/forced_movement_rules.py (the Force Limit, which is keyed by realm). Pure: no imports and no
engine state, so the rules math can read it without pulling in the sheet code.
"""

# (realm, lowest Cultivation Level in it), lowest first.
REALMS = (("Mortal", 1), ("Foundation", 5), ("Core Formation", 10), ("Nascent Soul", 15), ("Immortal", 20))


def realm_of(cl: int) -> str:
    return [name for name, least in REALMS if cl >= least][-1] if cl >= 1 else "Mortal"


def higher(cl: int, than: int) -> bool:
    order = [name for name, _ in REALMS]
    return order.index(realm_of(cl)) > order.index(realm_of(than))
