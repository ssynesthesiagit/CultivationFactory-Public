"""Who a fighter is, in numbers: its Dao, its temper, and what each move says about whoever makes it.

The network was trained with exactly these numbers in exactly these places (C, WH): a change here needs new training.
"""
import numpy as np
COMP = ("harm", "control", "command", "setup", "help", "guard", "reach", "danger", "ground", "escape", "stand", "way", "cost", "step", "risk", "own_harm", "allies", "wait")
CF, WF = 63, 33
# places of the numbers that the deeds are read from
C = {n: k for k, n in enumerate(("move", "action", "bonus", "end", *COMP, "total", "gap", "rank", "self", "ally", "foe", "nfoes", "nallies", "dealt", "chance", "kill", "strike", "range", "melee", "wide", "ctrl", "prep", "dodge", "slip", "heal", "shield", "feint", "spend", "again", "used", "thisturn", "sametarget",
    "grudge", "fgrudge", "focus", "near0", "near1", "closing", "palnear", "covered", "opp", "beset", "far", "toneed", "hazard", "blink"))}
WH = {n: k for k, n in enumerate(("self", "ally", "foe", "summon", "hp", "half", "quarter", "shield", "up", "top", "rtop", "ac", "dist", "adj", "inreach", "fdist", "nadj", "bound", "rea", "conc", "grudge", "hurtme", "fgrudge", "menace", "mydeal", "mytarget", "many", "lasthurt", "focused", "palstarget", "tokill", "dodging", "down"))}
# What a fighter still knows about somebody from earlier fights (past.py): shares of a full life, or yes and no.
BOND = {n: k for k, n in enumerate(("met", "foes", "pals", "harm", "felled", "fharm", "ffelled", "helped", "saved", "mine", "ifelled", "won", "reach", "blow", "healer", "last"))}; PF = len(BOND)
# How much of each is left after every later fight: wounds heal, being struck down and being saved stay.
FADE = np.array([1, .9, .9, .7, .9, .7, .9, .7, .9, .7, .9, .9, .95, .95, .95, .6], np.float32)
TRAITS = ("bold", "wrath", "shield", "patient", "fixed", "cunning", "ruthless", "showy")
def deeds_of(c, w, g, target):
    """How much each move says about who makes it: eight numbers, about -1..1. (Last axis = numbers.)"""
    n = lambda k: c[..., C[k]]; clip = np.clip
    low = 1 - g[..., 6:7]; hold = n("end") * (g[..., 1:2] > 0); foe, st = n("foe"), n("strike"); hpt = 1 - clip(n("dealt"), 0, 1); known = (g[..., 0:1] > .1) * 1.
    bold = st * (.4 + .4 * n("melee")) + clip(n("closing"), -1, 1) * n("move") * (.6 + .6 * low) + .3 * n("beset") * n("move") - .9 * (n("dodge") + n("slip")) - .4 * hold
    wrath = foe * (st + .5 * (n("ctrl") > 0)) * clip(1.6 * n("grudge") + 1.1 * n("fgrudge"), 0, 1)
    shield = clip(n("ally") * (.5 + 2 * n("heal") + 1.5 * n("shield")), 0, 1.3) + .5 * n("move") * clip(n("toneed"), -1, 1) + foe * st * .8 * clip(2 * n("fgrudge"), 0, 1) + .3 * n("focus") * st - 1.5 * n("nallies")
    patient = .7 * ((n("prep") + n("dodge")) > 0) + .5 * (n("ctrl") > .2) * (1 - st) - .7 * clip(n("spend"), 0, 1) + .3 * hold - .4 * n("opp")
    fixed = foe * (st + .5 * (n("ctrl") > 0)) * (1.2 * n("sametarget") - .5) * known
    cunning = .5 * clip(n("ctrl"), 0, 1) * foe + .8 * n("feint") + n("move") * (.6 * n("covered") * 2.5 + .5 * (n("near1") > .1) * (n("near0") <= .1) - .5 * n("beset")) + .4 * st * (1 - n("melee")) + .6 * n("blink")
    ruthless = foe * st * (n("kill") + .9 * clip(n("dealt"), 0, 1)) - .5 * n("ally")
    showy = (1 - n("move")) * (1 - n("end")) * (.6 * (n("used") == 0) - .9 * n("again")) + .3 * n("wide") + .3 * clip(n("spend"), 0, 1)
    return np.stack([bold, wrath, shield, patient, fixed, cunning, ruthless, showy], -1)
MEAN = np.array([0.1131, 0.1811, 0.3112, 0.3789, 0.2799, 0.263, 0.2792, 0.1198], np.float32)      # the average fighter's nature: what stands out is what differs from it
def pull_of(c, past, temper):
    """How much earlier fights draw this fighter to each move: a wrathful or single-minded one to an old enemy, a bold one to whoever once struck it
    down, and a protector to help whoever once saved it. Never away from a move: the forgiving just do not care. past: BOND of each move's target."""
    n, p, z = (lambda k: c[..., C[k]]), (lambda k: past[..., BOND[k]]), np.clip((temper - MEAN) / .3, 0, 1); t = lambda k: z[TRAITS.index(k)]
    grudge = np.clip(.8 * p("harm") + .7 * p("felled") + .35 * p("fharm") + .6 * p("ffelled"), 0, 1); debt = np.clip(.7 * p("helped") + .8 * p("saved"), 0, 1)
    return (n("foe") * (n("strike") + .5 * (n("ctrl") > 0)) * np.maximum(grudge * max(t("wrath"), .6 * t("fixed")), .5 * t("bold") * p("felled"))
            + n("ally") * ((n("heal") + n("shield")) > 0) * debt * (.25 + .75 * t("shield")))
def drawn(y, c, pull, most=4.0):
    """The past has its say in the choice: a full pull brings a move level with the best one and a little above, half of it only halfway. But nobody ruins
    the fight for it: the move must be worth at least 60 % of the best one, and all of it when the pull is slight."""
    p = np.clip(pull, 0, 1); top = y.argmax(); worth = c[:, C["total"]]
    return y + ((worth > 0) & (worth >= (1 - .4 * p) * worth[top])) * p * (y[top] - y + most)
def doubt(shown):
    """How unsure somebody watching would still be about who this fighter is. Once it is plain, the fighter is free to simply win."""
    return 1 / (1 + np.exp(1.3 * shown - 2))
def waste_of(c):
    """1 where a move gives away a blow that is on offer: preparing, dodging or ending the turn instead, or walking out of reach first. That earns nothing for character:
    who a fighter is shows in whom it strikes, with what, from where and what it does besides, not in whether it fights."""
    n = lambda k: c[..., C[k]]; big = lambda x: x.max(-1, keepdims=True); blow = n("strike") * n("foe"); o1, o2 = big(blow * n("action")), big(blow * n("bonus"))
    idle = (n("move") + n("end") + blow == 0) & (n("ctrl") * n("foe") <= .1) & (n("heal") + n("shield") <= 0) & (n("action") * o1 + n("bonus") * o2 > 0)
    return idle | ((n("end") > 0) | ((n("move") > 0) & (n("reach") < -.1))) & (o1 + o2 > 0)
def style_of(deeds, temper, c): st = ((temper - MEAN) * deeds).sum(-1); st = np.where(waste_of(c), np.minimum(st, 0), st); return st - st.mean()

TRI = ("qian", "zhen", "kan", "gen", "kun", "xun", "li", "dui")
#            bold wrath shield patient fixed cunning ruthless showy        what each trigram means for a fighter (factory_authoring/aspect_dao.py)
TEMPER = {"qian": (.7, .2, .1, .0, .4, .0, 1., .2), "zhen": (1., .7, .0, -.4, .1, .0, .3, .6), "kan": (-.5, .0, .1, .4, .0, 1., .4, .1), "gen": (-.1, .0, .6, .9, .3, .1, -.2, -.3),
          "kun": (-.2, .1, 1., .5, .1, .0, -.4, .0), "xun": (-.3, .0, .2, .8, .1, .7, .5, .2), "li": (.4, .6, .0, -.1, 1., .0, .2, .2), "dui": (.3, .3, .8, -.1, -.1, .2, .0, .8)}
TM = np.array([TEMPER[t] for t in TRI], np.float32)
W_KEYS = ("ally_support", "avoidable_risk", "finish", "immediate_effect", "position", "resource_use", "survival", "cover", "surround_avoid")
T_KEYS = ("control", "setup", "withdraw", "darkness", "brightness")
DAO_N = 24 + len(W_KEYS) + len(T_KEYS) + 2

def trigrams(role):
    """(natural, stress, shadow) from the policy's own words."""
    out = {}
    for line in role:
        for key, word in (("n", "default posture:"), ("s", "stress posture:"), ("h", "shadow:")):
            if line.startswith(word): out[key] = line[len(word):].split("/")[0].split(" Line")[0].strip().lower()
    get = lambda k: TRI.index(out[k]) if out.get(k) in TRI else -1
    return get("n"), get("s"), get("h")

def dao_vector(pol):
    n, s, h = trigrams(pol["role"]); v = np.zeros(DAO_N, np.float32)
    for off, i in ((0, n), (8, s), (16, h)):
        if i >= 0: v[off + i] = 1
    v[24:24 + 9] = [pol["w"].get(k, 0) / 20 for k in W_KEYS]; v[33:38] = [pol["tw"].get(k, 0) / 20 for k in T_KEYS]
    v[38:40] = pol["band"][0] / 30, min(120, pol["band"][1]) / 60
    return v

def tempers(role):
    """(calm, wounded, desperate): the natural trigram leads; wounded, the stress posture takes over; near death the shadow shows."""
    n, s, h = trigrams(role); z = np.zeros(8, np.float32); N, S, H = (TM[i] if i >= 0 else z for i in (n, s, h))
    if s < 0: S = N
    return np.stack([.75 * N + .25 * S, .3 * N + .7 * S, .2 * N + .45 * S + .5 * H])
