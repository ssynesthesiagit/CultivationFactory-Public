"""Connect the Dao's invested verbs to opportunities in the current fight."""
from __future__ import annotations

from functools import lru_cache

# Controlled vocabulary from the game's Aspect Dao authority. A school
# contributes in proportion to its share of the character's verb slots.
# One move earns at most one motive, even if it serves several purposes.
VOCABULARY = {
    "defend": "shields interposes shelters wards bears deflects covers guards protects sacrifices",
    "mend": "heals restores stabilizes nurtures tends repairs renews supports rallies feeds",
    "answer": "punishes repays counters answers judges returns redirects ripostes reverses reflects",
    "strike": "charges closes advances pursues strikes cleaves chops batters thrusts bashes hews",
    "finish": "ends fells severs devours consumes exploits overpowers pierces cuts stalks",
    "press": "tracks follows stalks targets marks pressures overwhelms connects chains",
    "restrain": "pins locks freezes restrains binds disables slows interrupts stills weakens captures traps seals",
    "sweep": "blasts scatters erupts shatters volleys rains surrounds flurries spreads",
    "distant": "aims marks snipes volleys screens waits",
    "prepare": "prepares reinforces fortifies tempers imbues grounds roots arrays",
    "partner": "commands delegates organizes bonds summons animates hosts",
    "switch": "adapts changes switches reads exploits deceives misdirects",
    "evade": "evades outpaces yields escapes slips tumbles hides conceals",
    "twin": "pairs flurries",
}


@lru_cache(maxsize=1024)
def motives(verbs):
    words = set(verbs)
    return {name: min(.19, .10 + .04 * n) for name, group in VOCABULARY.items()
            if (n := len(words.intersection(group.split())))}


def expression(turn, offer, info):
    """A motive helps choose between credible plans. It cannot authorize a move."""
    wants = turn.motives
    if not wants:
        return 0.
    parts = offer.parts
    target = offer.target
    log = turn.log
    active = []
    if parts.get("help"):
        active.extend(("mend", "defend"))
    if parts.get("command"):
        active.append("partner")
    if parts.get("setup"):
        active.append("prepare")
    if parts.get("control"):
        active.append("restrain")
    if offer.blows:
        if info.get("melee"):
            active.append("strike")
        if info.get("ranged"):
            active.append("distant")
        if info.get("uses") or info.get("opens"):
            active.append("twin")
        if len(offer.blows) > 1:
            active.append("sweep")
        if any(b.hp <= .40 * b.maximum or b.amount >= b.hp for b in offer.blows):
            active.append("finish")
        if target and target == log.last_target:
            active.append("press")
        for hit in offer.blows:
            victim = log.aimed_at.get(hit.target)
            if victim == turn.me.entity_id:
                active.append("answer")
            elif victim in turn.allies:
                active.append("defend")
        if turn.level >= 2 and any(t == target and count >= 2 and art != offer.source
                                   for (art, t), count in log.attempted.items()):
            active.append("switch")
    return max((wants.get(k, 0.) for k in active), default=0.)
