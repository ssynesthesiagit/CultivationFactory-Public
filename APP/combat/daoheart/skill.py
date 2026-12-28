"""How well a fighter plays, from 1 (somebody who can hold a sword) to 5 (a mastermind). This is skill, not temper: a common fighter can be cold and a master can rage."""
import zlib

import numpy as np

from .nature import C

MASTER = 4
MASTERMIND = 5
ANIMAL = -1  # no Dao and no plan: it does what its body makes worth doing
# notice: how many decent moves come to mind beside the best scored one, the obvious ones sooner. team: how much it minds whom its friends are after, and at 0 it does not even
# hear them. lore: how well it knows what its arts really do (craft.py). whole: it has the whole fight in mind, or lives from turn to turn.
# Only a mastermind: tries, how often it plays each of its best ideas out before it moves (trial.py; 0: never, and then it knows only what it has seen); tempo, how much it minds giving away the first blow (craft.py); worth, how strongly it keeps to what a move is worth; floor, how much worse than the best a move may be and still be a choice of character. Nobody errs at random: that looks stupid and says nothing about who a fighter is.
SKILLS = {1: {"notice": 2, "team": 0.0, "lore": 0.0, "whole": False},   # common
          2: {"notice": 3, "team": 0.5, "lore": 0.5, "whole": True},    # trained
          3: {"notice": 4, "team": 0.75, "lore": 0.75, "whole": True},   # seasoned
          MASTER: {"notice": None, "team": 1.0, "lore": 1.0, "whole": True},
          MASTERMIND: {"notice": None, "team": 1.0, "lore": 1.0, "whole": True, "tries": 3, "tempo": 1.0, "worth": 3.0, "floor": 1.0},
          ANIMAL: None}


def minded(y, obvious, cand, no, best, notice, question):
    """The numbers of the moves that come to mind of somebody less than a master. The best scored one and ending the turn always do. The same question gets the same answer."""
    sure = cand[:, C["end"]] > 0; sure[best] = True; sure &= ~no; many = notice + sure.sum()
    if many >= len(y):
        return y
    seen = np.where(no, -np.inf, obvious + np.random.default_rng(zlib.crc32(question.encode())).gumbel(size=len(y))); seen[sure] = np.inf
    return np.where(seen >= np.sort(seen)[::-1][many - 1], y, -99.0 - no)
