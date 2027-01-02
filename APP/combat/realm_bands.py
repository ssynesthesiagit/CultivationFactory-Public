"""The Cultivation Level bands of the ten printed realms, in the one table everything reads. Pure: no imports and no engine
state, so the catalogs and the rules math can read it without pulling in the sheet code.
"""

# (realm, lowest Cultivation Level in it), lowest first.
REALMS = (("Mortal", 1), ("Foundation", 5), ("Core Formation", 10), ("Nascent Soul", 15), ("Immortal", 20),
          ("Void", 21), ("Dao Lord", 26), ("Heavenly Emperor", 31), ("Primordial", 36), ("Transcendence", 40))
TOP = 40  # the last printed level


def rank(cl: int) -> int:
    """How many realms lie below this level's own."""
    return sum(cl >= least for _name, least in REALMS[1:])


def realm_of(cl: int) -> str:
    return REALMS[rank(cl)][0]


def higher(cl: int, than: int) -> bool:
    return rank(cl) > rank(than)


def next_realm(cl: int) -> int:
    """The first level of the realm above, or this level where there is none."""
    return next((least for _name, least in REALMS if least > cl), cl)
