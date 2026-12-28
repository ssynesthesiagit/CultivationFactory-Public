"""A mastermind plays its ideas out before it moves.

The table hands it a copy of the fight as it stands (Trial). There it makes one of its moves with dice of its own and sees what comes of it: the block, the save
for half, the blow turned back on whoever struck it. The dice of the real fight stay unknown to it, and it only does this while it sees every enemy on their feet.
It also knows the schools of its enemies: from how far they strike, and how hard (arts). This is the one place where a fighter knows more than it has seen: without
a Trial (controller.py) a mastermind is as wise as before and has to guess like everybody else.
"""
from ..ai_tactics import _effects
from ..candidate_knowledge import prepared_binding
from ..tactics.calibration import accuracy, forecast

EVILS = {f"condition:typed.{x}" for x in ("charmed", "frightened", "poisoned", "stunned", "paralyzed", "restrained", "blinded", "deafened", "grappled", "prone", "incapacitated")}
IDEAS, NEAR = 6, 3.5  # at most so many moves, and only those not clearly worse than the best
BELIEF = 2            # what it knew before counts like so many tries


class Seen(Exception):
    """The move is over in the copy: what came of it was read, and the engine takes the whole step back, as it does with any step that cannot be finished."""


def marks(state, me):
    """Everything a preparation can bring about: a condition or a bonus on anybody, a place on the ground, a creature, a step, a guard, an evil taken away. Its price does not count."""
    team = state.actors[me].team_id; out = {*state.actors, *state.zones}
    for i, a in state.actors.items():
        out |= {(i, x) for x in (*a.conditions, *a.modifiers, (a.position.x, a.position.y, a.position.z), a.movement_remaining_ft, ("shield", a.temporary_hp), *((k, str(v)) for k, v in a.turn_flags.items() if not k.startswith("paid_")))}
        if a.team_id == team: out |= {(i, "free of", x) for x in EVILS - {c.condition_id for c in a.conditions.values()}}
    return out


class Trial:
    def __init__(self, service, engine, candidates): self.service, self.engine, self.candidates, self.copy, self.known = service, engine, candidates, None, {}

    def arts(self, who, armor):
        """What this fighter could do to somebody so well armoured in its next turn: [(feet, harm that arrives, Action or Bonus Action)]."""
        if who not in self.known:
            actor, book = self.engine.state.actors[who], self.engine.action_catalog; self.known[who] = rows = []; run = 0
            able = [a for a in map(book.get, actor.action_ids) if a and not a.parameters.get("inert") and all(actor.resources.get(pool, 0) >= n for pool, n in a.costs)]
            for action in able:
                p, d = action.parameters, action.damage; feet = int(action.range_ft or action.reach_ft or 5)
                if action.economy.value == "BONUS_ACTION":
                    way = [e.get("distance_ft") for e in _effects((p.get("typed") or {}).get("effects") or ()) if e.get("type") == "movement" and e.get("applies_to") == "self"]
                    run = max([run, *(actor.speed_ft if x == "speed" else x for x in way if x == "speed" or isinstance(x, int))])  # it can run first and strike all the same
                harm = p.get("expected_damage") if p.get("expected_damage") is not None else (d.count * (d.sides + 1) // 2 + d.modifier) * action.attack_count if d else 0
                if harm > 0 and action.economy.value in ("ACTION", "BONUS_ACTION"):
                    often, much, _ = forecast(action.source_definition_id, feet, action.attack_bonus is not None, accuracy({"attack_bonus": action.attack_bonus}, armor), min(feet, 30), armor)
                    rows.append((feet, harm * often * much, action.economy.value))
            rows[:] = [(feet + run * (slot == "ACTION"), harm, slot) for feet, harm, slot in rows]
        return self.known[who]

    def play(self, intent, dice):
        """{actor: (life, conditions)} after the move."""
        if self.copy is None:
            self.copy = copy = self.service._clone_engine(self.service.source_root, self.engine); copy.typed_ask_reactors = frozenset()
            copy.set_reaction_provider(self.service._ai_step_provider(copy, {}))

            def over(): self.after = {i: (a.current_hp + a.temporary_hp, set(a.conditions)) for i, a in copy.state.actors.items()}; self.marks = marks(copy.state, intent.actor_id); raise Seen
            copy._assert_invariants = over  # the last thing a step does before it counts
        self.copy.roller.seed = dice
        try:
            with prepared_binding(self.copy, self.candidates): self.copy.execute_intent(intent)
        except Seen: return self.after


def tried(ctx, raw, plan, trial, intent, tries):
    """The record with the harm and the control of its best ideas as the copies showed them: a few tries for each, then more for the two that did best.
    intent: the move of a row, ready to be made."""
    rows = raw["cands"]; seen = {a.entity_id for a in ctx.actors}; real = trial.engine.state.actors; top = max(1, max(c["true"] for c in rows))
    if raw["settled"] or not plan.enabled or any(a.primary_combatant and a.current_hp > 0 and i not in seen for i, a in real.items()): return raw
    was = marks(trial.engine.state, raw["me"])
    for c in sorted((c for c in rows if c["of"].get("setup", 0) > 0 and not c["of"].get("harm") and top - c["true"] <= 25 + .25 * top), key=lambda c: -c["true"])[:3]:
        try: idle = trial.play(intent(c), ctx.decision_id) is not None and trial.marks <= was  # this preparation prepares nothing here
        except Exception: continue
        if idle: rows = [{**z, "true": z["true"] - z["of"]["setup"], "of": {**z["of"], "setup": 0}} if z is c else z for z in rows]
    ideas = sorted((c for c in rows if c["k"] in ("ACTION", "BONUS_ACTION") and (c["a"].get("attack") or c["caught"] or c["of"].get("control")) and top - c["true"] <= NEAR * (25 + .25 * top)), key=lambda c: -c["true"])[:IDEAS]
    before = {i: (a.current_hp + a.temporary_hp, set(a.conditions)) for i, a in real.items()}; foes, notes = {f.entity_id: f for f in plan.foes}, {}

    def once(c, note):
        after = trial.play(intent(c), f"{ctx.decision_id}|{c['id']}|{note['n']}")
        for i, (was, _) in before.items():
            lost = was - after[i][0]
            if i in foes and lost: note["harm"] += plan.harm(lost, foes[i]) if lost > 0 else -plan.harm(-lost, foes[i])
            elif lost > 0 and i == raw["me"]: note["hurt"] += plan.own_harm(lost)
            elif lost > 0 and i in plan.friends: note["hurt"] += 1.2 * plan.own_harm(lost, plan.friends[i])
        note["held"] += any(after[t][1] - before[t][1] for t in (*c["t"], *c["caught"]) if t in foes); note["n"] += 1

    def told(c):
        note = notes.get(c["id"], {}).get(c["o"])
        if not note or not note["n"]: return c
        n = note["n"]; w = n / (n + BELIEF); parts = dict(c["of"]); parts["harm"] = (1 - w) * parts.get("harm", 0) + w * plan.scale * note["harm"] / n
        parts["own_harm"] = (1 - w) * (parts.get("own_harm", 0) + parts.pop("allies", 0)) - w * plan.scale * note["hurt"] / n
        if parts.get("control"): parts["control"] *= (1 - w) + w * min(1.6, note["held"] / n / .6)
        return {**c, "of": parts, "true": sum(parts.values()), "seen": (c["of"].get("harm", 0), plan.scale * note["harm"] / n, n)}

    for more, some in ((tries, ideas), (tries + 1, None)):
        for c in some or sorted(ideas, key=lambda c: -told(c)["true"])[:2]:
            note = notes.setdefault(c["id"], {}).setdefault(c["o"], {"n": 0, "harm": 0., "hurt": 0., "held": 0})
            try:
                for _ in range(more): once(c, note)
            except Exception:
                note["n"] = 0; ideas = [z for z in ideas if z is not c]  # a move that asks something on the way: the scores have to do
    return {**raw, "cands": [told(c) for c in rows]}
