"""What the network sees of one decision, in the numbers it was trained with, and what each side remembers of a fight.

The places and scales of these numbers belong to the trained network (heart.npz): a change here needs new training.
"""
import math, re
import numpy as np
from ..condition_tone import condition_name, declared_rule, hurts
from .nature import C, CF, COMP, FIT, PF, WF, dao_vector, dear, deeds_of, doubt, pull_of, style_of, tempers

SEATS = 8
LIFE = 500.0
ENDS = ("END_TURN", "HOLD_POSITION")
POOLS = ("resource:core.qi", "resource:core.stamina", "resource:core.resonance")


def share(a, left, top): a = min(a, left); return LIFE * (a / max(1, top) + (a / max(1, left)) ** 2) if a > 0 else 0.0
def base(source): return source.split("#")[0]
def art(source): return re.sub(r"^action:typed\.[0-9a-f]+\.", "", source or "").split("#")[0].split("+")[0]
def cells(a, b): return max(abs(a[0] - b[0]), abs(a[1] - b[1]), abs(a[2] - b[2]))
def bound(a): return any(hurts(declared_rule(condition_name(c))) for c in a[17])  # a condition that costs whoever carries it
def lean(value): return (10 + min(20, max(0, value))) / 20
def took(e): return min(e[6], e[5]) + e[3] - e[6] if e[5] else e[3]  # what a blow cost: no more life than there was, and what a shield swallowed


def fallen(raw):
    """Enemies already beaten. The game goes on listing them as active, only their life reads 0."""
    return {i for i, q in raw["foes"].items() if q[0] <= 0}


def wasteful(raw, best, hits):
    """What throws the turn away. With a blow worth taking on offer a fighter strikes first and walks afterwards, and does not end the turn. Nothing
    worth less than a quarter of the best of its kind, or nothing at all: no weak use of the action, no walking about instead of closing in. The best scored move always stays.
    A blow that would hit a friend (hits) is no reason to stand still."""
    cands, top = raw["cands"], {}; real = [c for c, hit in zip(cands, hits) if not hit]
    blow = any(c["a"].get("attack") and c["true"] > 40 and c["k"] in ("ACTION", "BONUS_ACTION") for c in real)
    for c in real: top[c["k"]] = max(top.get(c["k"], 0), c["true"])
    rest = any(c["k"] in ENDS for c in cands)  # nothing has to be done
    out = np.array([blow and c["k"] in ("MOVE", *ENDS) or c["k"] not in ENDS and c["true"] < .25 * top.get(c["k"], 0) or rest and c["k"] in ("ACTION", "BONUS_ACTION") and c["true"] <= 0 for c in cands], bool); out[best] = False
    return out


class Memory:
    """What one side remembers of a fight. Friends tell each other what they saw; nothing comes from the other side."""
    def __init__(s): s.blows, s.life, s.body, s.spot, s.top, s.mark, s.me, s.burnt, s.far, s.past, s.said, s.held = {}, {}, {}, {}, -1, {}, {}, set(), {}, {}, {}, {}  # body, spot: everybody as last seen, and where; far: from how far everybody was seen to strike; past, said: what each fighter knows of the others from before (past.py); held: the rounds in which it let the enemy come

    def mine(s, i): return s.me.setdefault(i, {"used": {}, "turn": {}, "last": None, "target": None, "many": {}, "count": 0, "round": None, "hp": None, "shown": 0.0, "style": None, "walked": False})

    def snapshot(s, i): return {k: dict(v) if isinstance(v, dict) else v for k, v in s.mine(i).items()}, s.mark.get(i, -1)

    def restore(s, i, was): s.me[i], s.mark[i] = was

    def fill(s, raw):
        """The game hides whoever the fighter cannot see right now: a friend out of sight reads 100 of 100 life, an enemy has no life at all or is not listed. What its side saw of them
        last, and the blows it has heard of since, take that place. Returns the record put right; the fighter knows nothing that its side has not seen."""
        foes, out, unseen = dict(raw["foes"]), [], set()
        for e in raw["life"]: s.life[e[0]] = e
        heard = sorted([(e[0], e[2], -e[6], e[5]) for e in {**s.blows, **{e[0]: e for e in raw["ev"]}}.values()] + [(q, i, x, 0) for q, i, x in s.life.values()], key=lambda e: e[0])
        for a in raw["actors"]:
            if raw["rel"][a[0]] == "E" and a[3] and (a[0] in foes or a[0] not in s.spot): s.spot[a[0]] = a
        gone = [a for i, a in s.spot.items() if i not in raw["rel"]]
        raw = {**raw, "actors": [*raw["actors"], *gone], "rel": {**raw["rel"], **{a[0]: "E" for a in gone}}}
        for a in raw["actors"]:
            i, foe = a[0], raw["rel"][a[0]] == "E"; hidden = i not in foes if foe else a[5] == a[6] == 100 and a[8] == 0 and a[12] == 0
            if not hidden: s.body[i] = raw["now"], (*a[:5], *foes[i][:2], 0, foes[i][2], *a[9:]) if foe else a  # one form for friend and enemy: people change sides
            elif i in s.body:
                at, was = s.body[i]; life, full = was[5:7]
                for q, whom, x, had in heard:
                    if q > at and whom == i: life = 0 if x is None else max(0, had + x) if had else max(0, min(full, life + x))
                if foe: foes[i] = (life, full, was[8]); a = (*a[:9], *s.spot[i][9:12], *a[12:]) if i in s.spot else a
                else: a = (*was[:5], life, *was[6:]); unseen.add(i)
            out.append(a)
        return {**raw, "actors": out, "foes": foes, "unseen": unseen}

    def see(s, raw):
        at = {a[0]: a[9:12] for a in raw["actors"]}; s.top = max(s.top, raw["now"])
        for e in raw["ev"]:
            if e[0] in s.blows: continue
            s.blows[e[0]] = e; src, dst, hp, source = e[1:5]
            if hp and src in at and dst in at and src != raw["me"]: s.far[src] = max(s.far.get(src, 0), cells(at[src], at[dst]))  # from how far it was seen to strike
            # An art that was seen to hurt a friend is not used near one again (view).
            if hp and src != dst and (source or "").startswith("action:") and raw["rel"].get(src) in ("S", "A") and raw["rel"].get(dst) in ("S", "A"): s.burnt.add(art(source))
        m = s.mine(raw["me"])
        if m["round"] != raw["r"]: m.update(round=raw["r"], turn={}, count=0, walked=False)
        if m["hp"] is None: m["hp"] = next(a[5] for a in raw["actors"] if a[0] == raw["me"])
        return m

    def did(s, raw, row):
        m = s.mine(raw["me"]); m["count"] += 1; m["walked"] = row["k"] == "MOVE"
        if m["style"] is not None: m["shown"] += m["style"].get((row["id"], row["o"]), 0.0); m["style"] = None
        if row["k"] in ENDS: s.mark[raw["me"]] = s.top; m["hp"] = next(a[5] for a in raw["actors"] if a[0] == raw["me"]); return
        if row["k"] == "MOVE": return
        b = base(row["s"]); m["last"] = b; m["used"][b] = m["used"].get(b, 0) + 1; m["turn"][b] = m["turn"].get(b, 0) + 1
        foe = next((t for t in (*row["t"], *row["caught"]) if raw["rel"].get(t) == "E"), None)
        if foe: m["target"] = foe; m["many"][foe] = m["many"].get(foe, 0) + 1


def view(raw, mem, dial):
    m, me, rel = mem.see(raw), raw["me"], raw["rel"]; act = {a[0]: a for a in raw["actors"]}; I = act[me]; P = I[9:12]
    nearest = lambda a: (not a[3], cells(P, a[9:12]))
    beaten = fallen(raw); standing = lambda a: a[4] and a[5] > 0 and a[0] not in beaten
    here = [a for a in raw["actors"] if a[3] or a[4]]  # a summoned creature not called yet, or gone again, is nobody: not a fallen friend
    pals = sorted((a for a in here if rel[a[0]] == "A"), key=nearest); foes = sorted((a for a in here if rel[a[0]] == "E"), key=lambda a: (a[0] in beaten, nearest(a)))
    pals = pals[:max(2, SEATS - 1 - len(foes))]; foes = foes[:SEATS - 1 - len(pals)]
    seat = [I, *pals, *foes]; at = {a[0]: k for k, a in enumerate(seat)}
    # Who hurt whom: over the whole fight, and since this fighter's last turn.
    since = mem.mark.get(me, -1); side = {me, *(a for a in rel if rel[a] == "A")}
    dealt, recent, frec, focus, menace, mydeal, last = {}, {}, {}, {}, {}, {}, None
    def add(d, k, x): d[k] = d.get(k, 0) + x
    for q, src, dst, x in ((e[0], e[1], e[2], took(e)) for e in (mem.blows[q] for q in sorted(mem.blows))):
        if not x: continue
        if dst == me:
            add(dealt, src, x); last = src
            if q > since: add(recent, src, x)
        elif dst in side and q > since: add(frec, src, x)
        if dst in side: add(menace, src, x)
        if src == me: add(mydeal, dst, x)
        if src in side and q > since: add(focus, dst, x)
    mytop, w = max(1, I[6]), raw["pol"]["w"]; hurt = 1 - I[5] / mytop
    info = lambda a: raw["foes"].get(a[0]) or (max(1, a[5] + a[7]), max(1, a[6]), a[8] or 14)
    strikes = [(c["a"], c) for c in raw["cands"] if c["a"].get("attack")]
    if strikes:
        m["reach"] = max([m.get("reach", 1), *(a.get("range", 5) // 5 for a, _ in strikes)])
        m["strong"] = max([m.get("strong", 1), *(max([c["dmg"], a.get("damage", 0), *c["caught"].values()]) for a, c in strikes)])
    if own := raw["own"]: m.update(s1=own["s1"] or m.get("s1", 0), s2=own["s2"] or m.get("s2", 0), reach=max(1, own["range"]), strong=max(1, own["strong"]))
    reach, strong = m.get("reach", 1), m.get("strong", 1); live_p, live_f = [a for a in pals if standing(a)], [a for a in foes if standing(a)]
    # Everybody at the table that this fighter knows of.
    who, there = np.zeros((SEATS, WF), np.float32), np.zeros(SEATS, bool); palt = {mem.mine(a[0])["target"] for a in live_p if a[0] in mem.me}
    for k, a in enumerate(seat):
        i, foe = a[0], rel[a[0]] == "E"; left, top, ac = info(a) if foe else (max(1, a[5] + a[7]), max(1, a[6]), a[8])
        sh = min(1, left / top) * standing(a) if foe else min(1, max(0, a[5]) / max(1, a[6]))
        ds = [cells(a[9:12], b[9:12]) for b in seat if standing(b) and (rel[b[0]] == "E") != foe]; d = cells(P, a[9:12]); there[k] = True
        who[k] = [k == 0, rel[i] == "A", foe, a[2], sh, sh < .5, sh < .25, min(1, a[7] / top), standing(a), math.log(top) / 5, max(-2, min(2, math.log(top / mytop))), ac / 20,
                  min(2, d / 12), d <= 1 and k > 0, d <= min(12, reach), min([2, *(x / 12 for x in ds)]), sum(x <= 1 for x in ds) / 2, bound(a), a[16] and k == 0, 0,
                  min(1, recent.get(i, 0) / mytop), min(1.5, dealt.get(i, 0) / mytop), min(1, frec.get(i, 0) / mytop), min(2, menace.get(i, 0) / mytop), min(1, mydeal.get(i, 0) / top),
                  i == m["target"], min(1, m["many"].get(i, 0) / 5), i == last, min(1, focus.get(i, 0) / top), i in palt, min(5, left / strong) / 5, any("dodg" in c for c in a[17]), not standing(a)]
    # The fighter's own state.
    pool = {p: raw["res"].get(p, 0) / max(1, x) for p, x in raw["max"].items() if x}; main = max((p for p in POOLS if p in raw["max"]), key=lambda p: raw["max"][p], default=None)
    top = max(1, max(c["tot"] for c in raw["cands"])); lh = lambda r: sum(who[at[a[0]], 4] for a in r) / max(1, len(r))
    offered = lambda e: max([0, *(c["c"].get("harm", 0) for _, c in strikes if c["k"] == e)])
    deadly = LIFE * min(1, .2 * mytop / max(1, I[5] + I[7])) ** 2 * (.6 if live_p else .2); near = [cells(P, a[9:12]) for a in live_f]
    dang = 15 * max(0, sum(d <= 1 for d in near) - 1) * (1 + 2 * hurt) + sum(deadly * max(.3, 1 - 5 * d / 120) for d in near)
    care = lean((hurt >= .6 and raw["pol"]["sw"] or w).get("survival", 10))
    if not own: m["s1"], m["s2"] = offered("ACTION") or m.get("s1", 0), offered("BONUS_ACTION") or m.get("s2", 0)
    stand = own and own["here"] or (m["s1"] * (1 if I[14] else .5) + m["s2"] * (1 if I[15] else .5)) * .7  # what it could do from here
    glob = np.array([min(2, raw["r"] / 10), I[14], I[15], I[16], I[13] / 30, I[12] / 30, 1 - hurt, pool.get(main, 0), pool.get("resource:core.martial_focus", 0),
                     sum(a[3] for a in live_p) / 3, sum(a[3] for a in live_f) / 3, lh([I, *pals]), lh(foes), min(1, max(0, m["hp"] - I[5]) / mytop), m["count"] / 5, 0,
                     min(3, m["s1"] / 300), min(3, m["s2"] / 300), deadly / 500, min(3, dang * care / 200), min(3, stand / 300), min(3, top / 300), math.log(mytop) / 5, dial,
                     bound(I), bool(live_p), hurt >= .6, doubt(m["shown"])], np.float32)
    # Every move that is left.
    n = len(raw["cands"]); X, tgt, hits = np.zeros((n, CF), np.float32), np.zeros(n, int), np.zeros(n, bool); near0 = min([40, *near])
    need = min(live_p, key=lambda a: a[5] / max(1, a[6]), default=None); toneed0 = cells(P, need[9:12]) if need else 0
    for k, c in enumerate(raw["cands"]):
        kind, a, parts = c["k"], c["a"], c["c"]; mv, en = kind == "MOVE", kind in ENDS; isa = not mv and not en; b = base(c["s"])
        tl = [t for t in dict.fromkeys((*c["caught"], *(t for t in c["t"] if rel.get(t) == "E"))) if t in at]
        t = max(tl, key=lambda t: share(c["caught"].get(t, c["dmg"]), *info(act[t])[:2])) if tl else next((t for t in c["t"] if t in at), me); tgt[k] = at[t]
        isfoe = isa and rel[t] == "E"; left, _, ac = info(act[t]); st = bool(a.get("attack")) and isa
        dmg = c["caught"].get(t, c["dmg"]) or (a.get("damage", 0) if a.get("attack") else 0); expd = dmg * st
        ch = (max(5, min(95, (21 + a["attack_bonus"] - ac) * 5)) if a.get("attack_bonus") is not None else a.get("hit_percent", 65)) / 100
        Z = c["d"] if (mv or c["tele"]) and c["d"] else P; nr = [cells(Z, f[9:12]) for f in live_f]; near1 = min([40, *nr]); rng = a.get("range", 5) / 5 if isa else 0
        heal, shd = next(((h, s) for i, h, s in c["rec"] if i == t), (0, 0)); heal = heal or sum(h for _, h, _ in c["rec"])
        ctl = max(a.get("control", 0), c["rider"], a.get("area_control", 0) if c["caught"] else 0)
        hits[k] = isa and (c["friends"] > 0 or bool(a.get("harms_friend") and rel[t] in "AS" and dmg))
        X[k] = [mv, kind == "ACTION", isa and kind != "ACTION", en, *[max(-3, min(3, parts.get(z, 0) / 200)) for z in COMP], max(-3, min(3, c["tot"] / 200)), min(5, (top - c["tot"]) / (25 + .25 * top)), (15 if en else min(k, 15)) / 24,
                isa and t == me and not tl, isa and rel[t] == "A", isfoe, len(tl) / 3 * st, c["friends"] / 2, min(1.5, expd / max(1, left)) * isfoe, ch * isfoe, isfoe and expd >= left > 0, st,
                min(2, rng / 12), isa and rng <= 2, isa and bool(c["caught"] or c["ally_n"]),
                ctl / 8 * isa, isa and not st and not isfoe and not heal and not shd and not a.get("guard") and ctl > 0, bool(a.get("defense")), bool(a.get("guard")) and not a.get("defense") or c["s"].endswith("combat.dash"),
                min(1, heal / max(1, act[t][6])), min(1, shd / max(1, act[t][6])), bool(a.get("this_turn")), -parts.get("cost", 0) / 60,
                isa and b == m["last"], min(1, m["used"].get(b, 0) / 4) * isa, min(1, m["turn"].get(b, 0)) * isa, isfoe and t == m["target"], min(1, recent.get(t, 0) / mytop) * isfoe, min(1, frec.get(t, 0) / mytop) * isfoe, isfoe and t in palt,
                min(2, near0 / 12), min(2, near1 / 12), max(-2, min(2, (near0 - near1) / 6)), min([2, *(cells(Z, f[9:12]) / 12 for f in live_p)]) if live_p else 0, c["cov"] / 5 * mv, c["opp"] / 2 * mv, sum(x <= 1 for x in nr) / 3,
                c["ft"] / 30 * mv, max(-2, min(2, (toneed0 - cells(Z, need[9:12])) / 6)) if need else 0, c["haz"], c["tele"]]
        near_by = live_p if art(c["s"]) in mem.burnt else [f for f in live_p if f[0] in raw["unseen"]] if (c["caught"] or c["d"]) and not c["tele"] else []  # of a friend behind a wall the game does not warn; the fighter remembers where it stood
        if st and near_by:
            spots = [act[t][9:12] for t in tl] + ([c["d"]] if c["d"] else []); hits[k] |= any(cells(z, f[9:12]) <= 3 for z in spots for f in near_by)
    tem = tempers(raw["pol"]["role"], raw["pol"]["verbs"], me)[2 if hurt >= .8 else 1 if hurt >= .6 else 0]; deeds = deeds_of(X, who, glob, tgt); style = style_of(deeds, tem, X)
    m["style"] = {(c["id"], c["o"]): float(z) for c, z in zip(raw["cands"], style)}
    past = np.zeros((SEATS, PF), np.float32)
    for i, numbers in mem.past.get(me, {}).items():
        if i in at: past[at[i]] = numbers
    real = np.array([c["true"] for c in raw["cands"]], np.float32); deed = np.array([c["true"] > 0 and c["k"] not in ("MOVE", *ENDS) for c in raw["cands"]])
    near, liked = np.array([dear(raw["pol"], me, art(c["s"]), c["a"].get("aspect")) for c in raw["cands"]], np.float32).T; worth = real * (1 + liked * deed); top = max(1, worth.max())
    prior = near * deed * (real >= FIT * real.max()) - np.minimum(8, (top - worth) / (25 + .25 * top))  # its own school first, where that is no folly
    return dict(cand=X, past=past, pull=pull_of(X, past[tgt], tem), who=who, there=there, me=glob, dao=np.concatenate([dao_vector(raw["pol"]), tem]).astype(np.float32), target=tgt, prior=prior.astype(np.float32), hits=hits,
                seat=[a[0] for a in seat], temper=tem, deeds=deeds, again=np.array([m["walked"] and c["k"] == "MOVE" for c in raw["cands"]]))
