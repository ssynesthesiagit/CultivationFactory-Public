"""The Cultivation Level bands of the ten printed realms, in the one table everything reads. Pure: no imports and no engine
state, so the catalogs and the rules math can read it without pulling in the sheet code.
"""

# (realm, lowest Cultivation Level in it), lowest first.
REALMS = (("Mortal", 1), ("Foundation", 5), ("Core Formation", 10), ("Nascent Soul", 15), ("Immortal", 20),
          ("Void", 21), ("Dao Lord", 26), ("Heavenly Emperor", 31), ("Primordial", 36), ("Transcendence", 40))
TOP = 40  # the last printed level


def realm_of(cl: int) -> str:
    return [name for name, least in REALMS if cl >= least][-1] if cl >= 1 else "Mortal"


def higher(cl: int, than: int) -> bool:
    order = [name for name, _ in REALMS]
    return order.index(realm_of(cl)) > order.index(realm_of(than))
