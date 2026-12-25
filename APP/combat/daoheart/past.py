"""What a fighter keeps from one fight for the next: a page about every fight that counts, and a little of its own stream.

A page tells only what that fighter's side noticed, and only of people who can be met again: the game's own characters. Whoever tells the
story keeps the pages with the person. What a fighter still feels about somebody is worked out from them each time, so a page can be changed
or taken out.
"""
import numpy as np

from .nature import BOND, FADE, PF

PERSON = "actor:factory."
SUMS = ("harm", "fharm", "helped", "mine")                                       # shares of a full life, added up over the fights
MOST = ("felled", "ffelled", "saved", "ifelled", "reach", "blow", "healer")      # the most of any one fight
TOLD = ("felled", "ffelled", "saved", "helped", "harm", "friend")                # what why.py can say about it
HEALED = ("HEALING_APPLIED", "TEMP_HP_GRANTED")
FORGIVEN = ("felled", "ffelled", "friend", "harm", "fharm")                      # nobody holds a blow in a friendly bout against anybody


def person(actor):
    """The character behind a fighter, or None for somebody without a lasting identity."""
    return actor.removeprefix(PERSON) if actor.startswith(PERSON) else None


def chapter(events, people, owner, far):
    """What happened between everybody in one fight: {fighter: {other: {...}}}. people: {fighter: (name, side, full life)}."""
    dealt, healed, felled, saved, blow, life = {}, {}, set(), set(), {}, {}
    for e in events:
        p, src = e["payload"], owner.get(e["actor_id"], e["actor_id"]); dst = next((t for t in e["target_ids"] or () if t in people), None)
        if dst is None or src not in people or src == dst: continue
        if e["event_type"] == "DAMAGE_COMMITTED":
            real, shield, had = p.get("hp_damage") or 0, p.get("temporary_hp_absorbed") or 0, p.get("hp_before") or 0; hp = real + shield
            if not hp: continue
            took = min(real, had) + shield if had else hp; life[dst] = max(0, had - real)
            dealt[src, dst] = dealt.get((src, dst), 0) + took; blow[src, dst] = max(blow.get((src, dst), 0), took)
            if 0 < had <= real: felled.add((src, dst))
        elif e["event_type"] in HEALED:
            hp = max(0, (p.get("after") or 0) - (p.get("before") or 0)); healed[src, dst] = healed.get((src, dst), 0) + hp
            if e["event_type"] == "HEALING_APPLIED":
                if hp and life.get(dst, 1e9) < .25 * people[dst][2]: saved.add((src, dst))
                life[dst] = life.get(dst, 0) + hp
    out = {}
    for i, (_, team, top) in people.items():
        friends = [a for a in people if a != i and people[a][1] == team]; out[i] = {}
        for j, (name, side, top_j) in people.items():
            if i == j: continue
            foe = side != team; lost = [a for a in friends if (j, a) in felled]
            row = {"harm": dealt.get((j, i), 0) / top, "felled": (j, i) in felled, "helped": healed.get((j, i), 0) / top, "saved": (j, i) in saved,
                   "fharm": sum(dealt.get((j, a), 0) / people[a][2] for a in friends if a != j), "ffelled": bool(lost), "friend": people[lost[0]][0] if lost else None,
                   "mine": dealt.get((i, j), 0) / top_j, "ifelled": (i, j) in felled, "healer": any(a == j for a, _ in healed),
                   "blow": max([0, *(x for (a, b), x in blow.items() if a == j and (b in (i, *friends) or not foe))]) / top, "reach": min(1.5, far.get(j, 0) / 12)}
            out[i][j] = {"name": name, "foe": foe, **{k: round(v, 3) if isinstance(v, float) else v for k, v in row.items() if v}}
    return out


def met(page, other):
    """What a page tells about one person, or None."""
    p = page["people"].get(other)
    return {k: v for k, v in p.items() if k not in FORGIVEN} if p and page.get("bout") else p


def bond(pages, other):
    """The numbers of nature.BOND about one person."""
    x = np.zeros(PF, np.float32); at = BOND
    for page in pages:
        x = x * FADE; p = met(page, other)
        if p is None: continue
        x[at["met"]] = min(1, x[at["met"]] + .34); x[at["foes" if p["foe"] else "pals"]] = x[at["last"]] = 1
        for k in SUMS: x[at[k]] = min(1.5, x[at[k]] + p.get(k, 0))
        for k in MOST: x[at[k]] = max(x[at[k]], min(1.5, p.get(k, 0)))
        if p["foe"]: x[at["won"]] = page["won"]
    return x


def about(pages, others):
    """({fighter: its numbers}, {fighter: what can be said about it}) of whoever is in this fight and was met before."""
    near, said = {}, {}
    for actor in others:
        rows = [p for page in pages if (p := met(page, person(actor)))]
        if rows: near[actor] = bond(pages, person(actor)); said[actor] = {k: p[k] for p in rows for k in TOLD if p.get(k)}
    return near, said


def feeling(pages, size):
    """What stayed of its stream from the fights before."""
    return np.array(next((p["feeling"] for p in reversed(pages) if "feeling" in p), [0] * size), np.float32)
