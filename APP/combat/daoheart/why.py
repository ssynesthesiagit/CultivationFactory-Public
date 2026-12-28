"""One plain line about why, taken from the same numbers the heart chose with (nothing is made up: every sentence needs its fact to be true)."""
import numpy as np
from .nature import C, MEAN, TRAITS
def foiled(raw, c):
    """Another blow at the same enemy promised more, and turned out worthless when it was tried."""
    return any(z is not c and z.get("seen") and set(z["t"]) & set(c["t"]) and z["seen"][0] > 1.2 * c["seen"][0] and z["seen"][1] < .3 * z["seen"][0] for z in raw["cands"]) if c.get("seen") else False


def why(raw, o, i, best, mem, names, before):
    """None when nothing stands out: then the sentence of the scores is kept. before: what this fighter remembers of the move's target, if that decided."""
    c = raw["cands"][i]; x = o["cand"][i]; n = lambda k: float(x[C[k]]); t = o["seat"][int(o["target"][i])]; T = names.get(t, "the enemy"); me = names.get(raw["me"], "it"); foe = n("foe") > 0
    share = (o["temper"] - MEAN) * o["deeds"][i]; share = share - ((o["temper"] - MEAN) * o["deeds"]).mean(0); lead = [TRAITS[k] for k in np.argsort(-share) if share[k] > .08]
    pals = {a[0]: names.get(a[0], "a friend") for a in raw["actors"] if raw["rel"].get(a[0]) == "A"}
    act = {a[0]: a for a in raw["actors"]}; part = lambda q: act[q][5] / max(1, act[q][6]) if q in act else 1.; up = lambda q: q in act and act[q][4] and act[q][5] > 0; apart = lambda a: max(abs(a[9] - act[raw["me"]][9]), abs(a[10] - act[raw["me"]][10]))
    clear = all(apart(a) > 1 for a in raw["actors"] if raw["rel"].get(a[0]) == "E" and a[3] and up(a[0]) and raw["foes"].get(a[0], (1,))[0] > 0); weak = min((part(q) for q in pals if up(q)), default=1.)
    since = mem.mark.get(raw["me"], -1); hurt = {}  # whom the target hurt since this fighter's last turn
    for q, src, dst, hp, *_ in mem.blows.values():
        if q > since and hp and src == t and dst in pals: hurt[dst] = hurt.get(dst, 0) + hp
    friend = pals[max(hurt, key=hurt.get)] if hurt else None; helped = next((pals[a] for a in pals if mem.mine(a)["target"] == t and up(a)), None) if foe else None
    say = {"wrath": f"{T} hurt {friend}, and that is not forgiven" if foe and n("fgrudge") > .03 and friend else f"{T} drew blood, and gets an answer" if foe and n("grudge") > .03 else None,
           "shield": f"{names.get(t, 'a friend')} needs help more than an enemy needs hurting" if n("ally") and n("heal") > 0 and part(t) < .9 else f"covers {names.get(t, 'a friend')} before the next blow falls" if n("ally") and n("shield") > 0 else f"{T} is hurting {friend}, so this one draws the blows" if foe and n("fgrudge") > .03 and friend else "goes to the friend who needs it most" if n("move") and n("toneed") > .1 and weak < .7 else None,
           "ruthless": f"{T} can be finished now" if foe and n("kill") else f"one heavy blow at {T} decides more than caution" if foe and n("dealt") > .35 else None,
           "fixed": f"stays on {T} until it is done" if foe and n("sametarget") else None,
           "bold": "closes in instead of waiting" if n("move") and n("closing") > .1 else f"meets {T} face to face" if foe and n("melee") and n("strike") else None,
           "cunning": f"takes away what {T} can do before striking" if foe and n("ctrl") > .1 and not n("strike") else "looks for the angle nobody watches" if n("move") and (n("covered") > 0 or n("near1") > n("near0")) else "strikes from a distance, with nobody close to it" if n("strike") and not n("melee") and clear else "a trick first, the blow after" if n("feint") else None,
           "patient": "prepares now to win later" if n("prep") else "holds and waits for the mistake" if n("end") or n("dodge") else None,
           "showy": "shows something it has not shown yet" if not n("move") and not n("end") and n("used") == 0 else None}
    if before and foe and n("strike"):
        if before.get("ffelled"): return f"{T} once struck down {before['friend']}, and that is not forgotten"
        if before.get("felled"): return f"{T} once struck it down, and that is not forgotten" if (o["temper"] - MEAN)[1] > (o["temper"] - MEAN)[0] else f"faces {T}, who once struck it down"
        if before.get("harm", 0) > .4: return f"{T} hurt it badly before, and it remembers"
    if before and n("ally"):
        if before.get("saved"): return f"{T} once saved its life"
        if before.get("helped", 0) > .1: return f"{T} helped it before"
    if c["k"] == "MOVE" and c["of"].get("danger", 0) >= 40: return f"steps out of {T}'s reach" if foe or T != "the enemy" else "steps out of reach"
    if raw.get("lure") and (c["k"] == "END_TURN" or n("dodge")): return "lets the enemy come, and means to strike first"
    told, seen, _ = c.get("seen") or (0, 0, 0)  # a mastermind tried this move out before it made it
    if foe and seen > 40 and seen > 1.4 * told: return f"it has thought this through, and {T} has no answer to it"
    if foe and foiled(raw, c): return f"the obvious blow would come to nothing against {T}, and it knows"
    school = (c["a"].get("aspect") or "") == (raw["pol"]["aspects"] or ("?",))[0]
    if school and float(o["cand"][:, C["total"]].max()) > n("total") and not n("kill"): return f"stays with the way of {c['a']['aspect'].rsplit('.', 1)[-1].replace('_', ' ').title()}, its first and oldest"
    for k in lead:
        if say.get(k): return say[k]
    if helped and n("focus"): return f"joins {helped} against {T}"
    if i != best and foe and n("kill"): return f"{T} can be finished now"
    return None
