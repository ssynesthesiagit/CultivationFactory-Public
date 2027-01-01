"""The computer player of the game: a fighter chooses as the character it is.

The rules list the legal moves, the scores of combat/ai_worth.py say what each is worth, eyes.py keeps the decent ones, and the fighter's own
trained heart picks one of those. Reactions, summoned creatures and the search for a hidden enemy need no heart: the scores decide them.

A fight of the Story has a past (canon, remember): its fighters know what happened between them before. Every other fight has none.
"""
import json
from collections import OrderedDict
from functools import lru_cache
from pathlib import Path

import numpy as np

from ..ai_tactics import dao_note, make_plan
from ..ai_worth import _feet
from ..canonical import canonical_sha256
from ..gate2_runtime_models import Position
from ..gate4_controller import LocalDeterministicController
from ..target_knowledge import recent_events
from .craft import Craft
from .eyes import jot
from .immortal import weigh
from .lens import Memory, view, wasteful
from .nature import C, TRAITS, drawn, tempers
from .past import about, chapter, feeling, person
from .skill import MASTERMIND, SKILLS, minded
from .soul import Soul
from .trial import tried
from .why import why

DIAL = 0.5            # how much a fighter plays itself: 0 = only to win, 1 = as much as it dares
WORTH, TEAM = 2.0, 1.5  # how strongly it keeps to the scores; how much more a target counts because a friend is already on it
FIGHTS = 64
PAST = ".past.json"  # beside the fight itself: at the board every fight runs in a process of its own. The dot: it changes nothing the table shows


@lru_cache
def heart():
    return Soul(Path(__file__).with_name("heart.npz"))


class DaoheartController(LocalDeterministicController):
    def __init__(self, dial=DIAL, folder=None):
        """folder: where a fight is kept, for the fights that have a past."""
        self.soul, self.dial, self.fights, self.folder = heart(), dial, OrderedDict(), folder

    def canon(self, match_id, pages):
        """This fight really happens: its fighters remember the fights before it. pages: {character: [page, ...]}, see past.py."""
        self._keep(match_id, {"pages": pages, "feeling": {}, "far": {}})

    def _keep(self, match_id, past): (self.folder(match_id) / PAST).write_text(json.dumps(past), encoding="utf-8")

    def _past(self, match_id):
        """{pages: what they come with, feeling: what stays of their streams if it ends now, far: {side: from how far it saw everybody strike}}, or None."""
        file = self.folder and self.folder(match_id) / PAST
        return json.loads(file.read_text(encoding="utf-8")) if file and file.exists() else None

    def remember(self, engine):
        """The fight is over. Returns {character: its page about it}, for everybody who can be met again, from what their own side noticed."""
        state = engine.state; past, out = self._past(state.match_id), {}
        cast = {a.entity_id: (a.display_name, a.team_id, a.maximum_hp) for a in state.actors.values() if a.primary_combatant}
        owner = {a.entity_id: a.owner_id for a in state.actors.values() if a.owner_id}; won = state.terminal_result.winning_team_id
        for team in {side for _, side, _ in cast.values()}:
            ours = [i for i in cast if cast[i][1] == team and person(i)]
            seen = {e["sequence"]: e for i in ours for e in recent_events(engine, state.actors[i], engine.events)}  # friends tell each other what they saw
            told = chapter([seen[k] for k in sorted(seen)], cast, owner, past["far"].get(team, {}))
            for i in ours:
                kept = past["feeling"].get(i) or feeling(past["pages"].get(person(i), []), self.soul.kept)
                out[person(i)] = {"won": 0 if won is None else 1 if won == team else -1, "people": {person(j): p for j, p in told[i].items() if person(j)}, "feeling": [round(float(x), 3) for x in kept]}
        return out

    def choose_primary_action(self, ctx, skill=MASTERMIND, trial=None):
        """trial: copies of this fight in which a mastermind tries its ideas out first (trial.py)."""
        skill, plan = SKILLS[skill], make_plan(ctx); scored = self._primary_choice(ctx, planner=plan); me, craft = ctx.active_actor_id, None
        if skill and plan.enabled:
            memory = self._sides(ctx.match_id)[0].get(next(a.team_id for a in ctx.actors if a.entity_id == me)); seen = memory[0].far if memory else {}
            craft = Craft(ctx, skill["lore"], self._tempo(ctx, skill, memory and memory[0]), seen, trial.arts if skill.get("tries") and trial else None)
            if craft.tempo and memory and not craft.offered and craft.close():
                memory[0].held.setdefault(me, {}).setdefault(ctx.round_number, (max([0, *(e["sequence"] for e in ctx.recent_events)]), {f.entity_id: f.position for f in craft.foes}))
        raw, first = jot(ctx, scored.record, plan, craft); raw["lure"] = bool(craft and craft.tempo and not craft.offered and craft.close())  # it lets the enemy come
        if craft and skill.get("tries") and trial and len(raw["cands"]) > 1: raw = tried(ctx, raw, craft, trial, lambda c: self._intent(ctx, scored, c), skill["tries"])
        i, reason = self._pick(ctx, raw, first, skill, craft)
        return self._played(ctx, scored, raw["cands"][i], reason) if i != first or reason else scored

    def _tempo(self, ctx, skill, memory):
        """How much it minds giving away the first blow. It waits a turn or three for an enemy that does not come, the patient longer than the bold; blood on either side, or an
        enemy that comes, and it waits anew."""
        if not skill.get("tempo") or not memory: return skill.get("tempo", 0)
        me = next(a for a in ctx.actors if a.entity_id == ctx.active_actor_id); held = memory.held.get(me.entity_id, {}); now = {a.entity_id: a.position for a in ctx.actors}
        struck = max([0, *(e["sequence"] for e in ctx.recent_events if e["event_type"] == "DAMAGE_COMMITTED")]); waited = 0
        for r, (at, spots) in sorted(held.items()):
            after = held[r + 1][1] if r + 1 in held else now
            waited = 0 if at < struck or any(i in after and _feet(spot, me.position) - _feet(after[i], me.position) >= 15 for i, spot in spots.items()) else waited + (r < ctx.round_number)
        calm = tempers(ctx.policy.role, ctx.policy.dao_verbs, me.entity_id)[0]
        return skill["tempo"] if waited < 2 + (calm[TRAITS.index("patient")] > .5) - (calm[TRAITS.index("bold")] > .7) else 0

    def _sides(self, match_id):
        if match_id not in self.fights: self.fights[match_id] = {}, {}, self._past(match_id)
        self.fights.move_to_end(match_id)
        if len(self.fights) > FIGHTS: self.fights.popitem(last=False)
        return self.fights[match_id]

    def _pick(self, ctx, raw, first, skill, craft):
        sides, asked, past = self._sides(ctx.match_id)
        me = next(a for a in raw["actors"] if a[0] == raw["me"]); memory, streams = sides.setdefault(me[1], (Memory(), {}))
        # The same question can come twice (a suggestion, then the move): what this fighter took from the first time is given back.
        if raw["me"] in asked and asked[raw["me"]][0] == raw["sv"]:
            memory.restore(raw["me"], asked[raw["me"]][1]); stream = asked[raw["me"]][2]
        else:
            if raw["me"] not in memory.past and past and person(raw["me"]):  # the first time it is asked on this side of a fight that has a past
                pages = past["pages"].get(person(raw["me"]), []); kept = feeling(pages, self.soul.kept)
                memory.past[raw["me"]], memory.said[raw["me"]] = about(pages, [a[0] for a in raw["actors"] if a[3] and a[0] != raw["me"] and person(a[0])])
                if kept.any(): streams[raw["me"]] = self.soul.wake(kept)
            stream = streams.get(raw["me"], np.zeros(self.soul.H, np.float32))
        asked[raw["me"]] = raw["sv"], memory.snapshot(raw["me"]), stream
        if craft and craft.age and not raw["settled"] and craft.foes:
            weigh(craft, raw, memory)
        best = max(range(len(raw["cands"])), key=lambda k: raw["cands"][k]["true"]) if craft and not raw["settled"] else first
        raw = memory.fill(raw); i, reason = best, None
        if skill is None or me[2] or not me[3] or len(raw["cands"]) < 2 and raw["settled"]:
            memory.see(raw)
        else:
            o = view(raw, memory, self.dial); friends = [streams[a] for a in o["seat"][1:] if raw["rel"][a] == "A" and a in streams][:2] if skill["team"] else []
            if not skill["whole"] and raw["r"] > 1 and not memory.me[raw["me"]]["count"]: stream = np.zeros(self.soul.H, np.float32)  # a new turn, and what was before is gone
            o["again"][best] = False; no = o["hits"] | o["again"] | wasteful(raw, best, o["hits"])  # a friend in the way; pacing up and down; a good blow thrown away
            if skill.get("floor") and not no.all():  # what is clearly worse than the best is no choice of character any more
                real = np.array([c["true"] for c in raw["cands"]]); top = max(1, real[~no].max()); no |= top - real > skill["floor"] * (25 + .25 * top)
            if no.all(): no = o["hits"] & ~o["hits"].all()
            settled = lambda y: np.where(no, -99.0, y + skill.get("worth", WORTH) * o["prior"] + TEAM * skill["team"] * o["cand"][:, C["focus"]])
            y, streams[raw["me"]] = self.soul.think(o, stream, friends); y, lift = settled(y), None
            if o["past"].any():  # what it would have done, had it forgotten: only what the past decided is given as the reason
                plain = settled(self.soul.think({**o, "past": 0 * o["past"]}, stream, friends)[0]); y = drawn(y, o["cand"], o["pull"] * ~no)
                lift = y - plain; lift -= lift[plain.argmax()] if plain.argmax() != y.argmax() else lift[~no].mean()
            if skill["notice"]: y = minded(y, o["prior"] + 4 * o["pull"], o["cand"], no, best, skill["notice"], f"{ctx.decision_id}|{raw['me']}")
            i = int(y.argmax()); before = memory.said[raw["me"]].get(o["seat"][o["target"][i]]) if lift is not None and lift[i] > .5 else None
            if len(raw["cands"]) > 1: reason = why(raw, o, i, best, memory, {a.entity_id: a.display_name for a in ctx.actors}, before)  # one move left: nothing to explain, but its stream went on
        memory.did(raw, raw["cands"][i])
        if past and raw["me"] in streams:
            past["feeling"][raw["me"]] = self.soul.sleep(streams[raw["me"]], feeling(past["pages"].get(person(raw["me"]), []), self.soul.kept)).tolist()
            past["far"][me[1]] = memory.far; self._keep(ctx.match_id, past)
        return i, reason

    def _intent(self, ctx, scored, row):
        c = next(c for c in ctx.legal_candidates if c.candidate_id == row["id"]); place = c.metadata.get("placement_evaluation")
        return scored.intent.model_copy(update={
            "intent_id": f"intent:local:{canonical_sha256({'decision': ctx.decision_id, 'candidate': row['id'], 'options': row['o']})[:24]}",
            "candidate_id": row["id"], "target_ids": c.target_ids, "destination": c.destination,
            "placement_destination": Position.model_validate(place["destination"]) if place else None, "option_ids": row["o"]})

    def _played(self, ctx, scored, row, reason):
        """The scored choice, with the heart's move and its reason in the place of the best scored one."""
        intent = self._intent(ctx, scored, row); c = next(c for c in ctx.legal_candidates if c.candidate_id == row["id"])
        rest = scored.record.scored_alternatives; mine = next(s for s in rest if s.candidate_id == row["id"] and s.option_ids == row["o"])
        if reason is None:
            from ..ai_tactics import choice_explanation
            said = choice_explanation(ctx, c, mine)
        else:
            said = f"{dao_note(ctx)}. Chose {c.display_name}: {reason}."
        record = scored.record.model_copy(update={"selected_candidate_id": row["id"], "selected_option_ids": row["o"],
                                                  "scored_alternatives": (mine, *(s for s in rest if s is not mine)), "explanation": said})
        return scored.model_copy(update={"intent": intent, "record": record})
