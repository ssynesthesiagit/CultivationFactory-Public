"""How well a fighter plays, from 1 (somebody who can hold a sword) to 4 (a master). This is skill, not temper: a common fighter can be cold and a master can rage."""
import zlib

import numpy as np

from .nature import C

MASTER = 4
ANIMAL = 5  # no Dao and no plan: it does what its body makes worth doing
# notice: how many of the decent moves come to mind, the obvious ones sooner. slip: how badly it misjudges those. team: how much it minds whom its friends are after, and at
# 0 it does not even hear them. whole: it has the whole fight in mind, or lives from turn to turn.
SKILLS = {1: {"notice": 2, "slip": 25.0, "team": 0.0, "whole": False},   # common
          2: {"notice": 3, "slip": 15.0, "team": 0.5, "whole": True},    # trained
          3: {"notice": 4, "slip": 6.0, "team": 0.75, "whole": True},    # seasoned
          MASTER: {"notice": None, "slip": 0.0, "team": 1.0, "whole": True},
          ANIMAL: None}


def slips(y, obvious, cand, no, skill, question):
    """The numbers of the moves as somebody less than a master sees them: only what comes to mind, and misjudged. To end the turn always comes to mind. The same question gets the same answer."""
    dice = np.random.default_rng(zlib.crc32(question.encode()))
    y = np.where(no, y, y + skill["slip"] * dice.normal(size=len(y)))
    if skill["notice"] < (~no).sum():
        minded = np.where(no, -np.inf, obvious + dice.gumbel(size=len(y))); minded[(cand[:, C["end"]] > 0) & ~no] = np.inf
        y = np.where(minded >= np.sort(minded)[::-1][skill["notice"] - 1 + (minded.max() == np.inf)], y, -99.0 - no)
    return y
