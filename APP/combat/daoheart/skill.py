"""How well a fighter plays, from 1 (somebody who can hold a sword) to 4 (a master). This is skill, not temper: a common fighter can be cold and a master can rage."""
import zlib

import numpy as np

from .nature import C

MASTER = 4
ANIMAL = 5  # no Dao and no plan: it does what its body makes worth doing
# notice: how many decent moves come to mind beside the best scored one, the obvious ones sooner. team: how much it minds whom its friends are after, and at 0 it does not even
# hear them. whole: it has the whole fight in mind, or lives from turn to turn. Nobody errs at random: that looks stupid and says nothing about who a fighter is.
SKILLS = {1: {"notice": 2, "team": 0.0, "whole": False},   # common
          2: {"notice": 3, "team": 0.5, "whole": True},    # trained
          3: {"notice": 4, "team": 0.75, "whole": True},   # seasoned
          MASTER: {"notice": None, "team": 1.0, "whole": True},
          ANIMAL: None}


def minded(y, obvious, cand, no, best, notice, question):
    """The numbers of the moves that come to mind of somebody less than a master. The best scored one and ending the turn always do. The same question gets the same answer."""
    sure = cand[:, C["end"]] > 0; sure[best] = True; sure &= ~no; many = notice + sure.sum()
    if many >= len(y):
        return y
    seen = np.where(no, -np.inf, obvious + np.random.default_rng(zlib.crc32(question.encode())).gumbel(size=len(y))); seen[sure] = np.inf
    return np.where(seen >= np.sort(seen)[::-1][many - 1], y, -99.0 - no)
