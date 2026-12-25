"""The computer player of the game: a fighter chooses as the character it is.

The rules list the legal moves, the scores of combat/ai_worth.py say what each is worth, eyes.py keeps the decent ones, and the fighter's own
trained heart picks one of those. Reactions, summoned creatures and the search for a hidden enemy need no heart: the scores decide them.
"""
from collections import OrderedDict
from functools import lru_cache
from pathlib import Path

import numpy as np

from ..ai_tactics import dao_note
from ..canonical import canonical_sha256
from ..gate2_runtime_models import Position
from ..gate4_controller import LocalDeterministicController
from .eyes import jot
from .lens import Memory, view, wasteful
from .nature import C
from .soul import Soul
from .why import why

DIAL = 0.5            # how much a fighter plays itself: 0 = only to win, 1 = as much as it dares
WORTH, TEAM = 2.0, 1.5  # how strongly it keeps to the scores; how much more a target counts because a friend is already on it
FIGHTS = 64


@lru_cache
def heart():
    return Soul(Path(__file__).with_name("heart.npz"))


class DaoheartController(LocalDeterministicController):
    def __init__(self, dial=DIAL):
        self.soul, self.dial, self.fights = heart(), dial, OrderedDict()

    def choose_primary_action(self, ctx):
        scored = super().choose_primary_action(ctx)
        raw, best = jot(ctx, scored.record)
        i, reason = self._pick(ctx, raw, best)
        return self._played(ctx, scored, raw["cands"][i], reason) if i != best or reason else scored

    def _pick(self, ctx, raw, best):
        sides, asked = self.fights.setdefault(ctx.match_id, ({}, {})); self.fights.move_to_end(ctx.match_id)
        if len(self.fights) > FIGHTS: self.fights.popitem(last=False)
        me = next(a for a in raw["actors"] if a[0] == raw["me"]); memory, streams = sides.setdefault(me[1], (Memory(), {}))
        # The same question can come twice (a suggestion, then the move): what this fighter took from the first time is given back.
        if raw["me"] in asked and asked[raw["me"]][0] == raw["sv"]:
            memory.restore(raw["me"], asked[raw["me"]][1]); streams[raw["me"]] = asked[raw["me"]][2]
        stream = streams.get(raw["me"], np.zeros(self.soul.H, np.float32)); asked[raw["me"]] = raw["sv"], memory.snapshot(raw["me"]), stream
        i, reason = best, None
        if len(raw["cands"]) < 2 or me[2] or not me[3]:
            memory.see(raw)
        else:
            o = view(raw, memory, self.dial); friends = [streams[a] for a in o["seat"][1:] if raw["rel"][a] == "A" and a in streams][:2]
            y, streams[raw["me"]] = self.soul.think(o, stream, friends)
            y = y + WORTH * o["prior"] + TEAM * o["cand"][:, C["focus"]]
            o["again"][best] = False; no = o["hits"] | o["again"] | wasteful(raw, best)  # a friend in the way; pacing up and down; a good blow thrown away
            i = int(np.where(no, -99.0, y).argmax()) if not no.all() else int(y.argmax())
            reason = why(raw, o, i, best, memory, {a.entity_id: a.display_name for a in ctx.actors})
        memory.did(raw, raw["cands"][i])
        return i, reason

    def _played(self, ctx, scored, row, reason):
        """The scored choice, with the heart's move and its reason in the place of the best scored one."""
        c = next(c for c in ctx.legal_candidates if c.candidate_id == row["id"]); place = c.metadata.get("placement_evaluation")
        intent = scored.intent.model_copy(update={
            "intent_id": f"intent:local:{canonical_sha256({'decision': ctx.decision_id, 'candidate': row['id'], 'options': row['o']})[:24]}",
            "candidate_id": row["id"], "target_ids": c.target_ids, "destination": c.destination,
            "placement_destination": Position.model_validate(place["destination"]) if place else None, "option_ids": row["o"]})
        rest = scored.record.scored_alternatives; mine = next(s for s in rest if s.candidate_id == row["id"] and s.option_ids == row["o"])
        if reason is None:
            from ..ai_tactics import choice_explanation
            said = choice_explanation(ctx, c, mine)
        else:
            said = f"{dao_note(ctx)}. Chose {c.display_name}: {reason}."
        record = scored.record.model_copy(update={"selected_candidate_id": row["id"], "selected_option_ids": row["o"],
                                                  "scored_alternatives": (mine, *(s for s in rest if s is not mine)), "explanation": said})
        return scored.model_copy(update={"intent": intent, "record": record})
