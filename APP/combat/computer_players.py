"""Which computer player plays a fighter, and how well. Daoheart plays the people: named characters, rivals, companions, bosses.
Tactics is the commander: soldiers, crowds, summoned helpers, and the advice a player asks for."""
from hashlib import blake2s

HEART, TACTICS, MIXED = "daoheart", "tactics", "mixed"
HIGHEST = 5


def _drawn(actor_id, what):
    """A number from 0 to 255 that belongs to this fighter for good, whatever else about it changes."""
    return blake2s(actor_id.encode(), person=what, digest_size=1).digest()[0]


def assignment(actor_id):
    """Mixed: a toss of the coin, once and for all."""
    return (TACTICS, HEART)[_drawn(actor_id, b"txmix-v1") & 1]


def effort(actor_id):
    """A fighter's own effort, 1 to 5: of 32 fighters 4, 8, 10, 7 and 3."""
    return 1 + sum(_drawn(actor_id, b"txeff-v1") & 31 >= edge for edge in (4, 12, 22, 29))
