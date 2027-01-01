"""What is worth risking a long life for, and what is worth revealing to win."""
from ..ai_worth import LIFE
from ..condition_tone import condition_name
from .lens import base, cells
from .nature import tempers, ties


def withdrew(who, events):
    """A step away after shooting is still a fighting turn."""
    step = None
    for e in reversed(events):
        if e.get("actor_id") != who: continue
        if e["event_type"] == "TURN_STARTED": return bool(step)
        p = e["payload"]
        if e["event_type"] == "DAMAGE_COMMITTED" and (p.get("hp_damage") or p.get("temporary_hp_absorbed")): return False
        if e["event_type"] == "MOVEMENT_COMMITTED" and step is None:
            step = p.get("forced") is False and not p.get("forced_steps")
    return False


def weigh(plan, raw, memory):
    me, levels = raw["me"], plan.profile.get("levels", {})
    level = levels.get(me, 1)
    mine = memory.mine(me)
    care = 1 + plan.age / 5
    temper = tempers(raw["pol"]["role"], raw["pol"]["verbs"], me)[int(plan.missing >= .6) + int(plan.missing >= .8)]
    bonds = {i: ties(p, temper) for i, p in memory.past.get(me, {}).items()}
    need = {i: bonds[i][1] * max(0, 1 - 2 * f.current_hp / f.maximum_hp) for i, f in plan.friends.items() if i in bonds}
    danger = min(1, care * plan.missing * plan.dao["safety"])
    stakes = min(1, 2 * care * max(need.values(), default=0) * plan.dao["help"])
    # Compare with where the opponent stood when last seen. A retreat is voluntary, and ends with a fresh attack.
    here = next(a[9:12] for a in raw["actors"] if a[0] == me)
    spots = {a[0]: a[9:12] for a in raw["actors"] if a[0] in plan.life}
    if mine["round"] != raw["r"]: mine["before"] = mine.get("spots", {})
    last = mine.get("before", {})
    mine["spots"] = spots
    yielding = set()
    for foe in plan.foes:
        i = foe.entity_id
        if level - levels.get(i, 1) < 3:
            continue
        if any(condition_name(c) == "kneeling" for c in foe.conditions):
            yielding.add(i)
        if i in last and cells(here, spots[i]) > cells(here, last[i]) and withdrew(i, plan.context.recent_events):
            yielding.add(i)

    # How much of the gap to surviving the strongest blow seen could a heal cover?
    blow = max((hit for _, src, dst, hit, *_ in raw["ev"] if dst == me and src in spots), default=0)
    short = blow - plan.actor.current_hp - plan.actor.temporary_hp
    for c in raw["cands"]:
        parts = c["of"]
        targets = (set(c["t"]) | set(c["caught"])) & spots.keys()
        grudge = max((bonds[i][0] for i in targets if i in bonds), default=0)
        urgency = min(1, danger + stakes + care * grudge)
        gap = level - max(levels.get(i, 1) for i in targets or spots)
        info = plan.actions.get(c["s"], {})
        costs = info.get("costs", ())
        limited = any(pool.startswith("resource:uses.") and plan.profile["maximums"].get(pool) == 1
                      and pool not in plan.profile.get("renewing", ()) for pool, _ in costs)
        scarce = info.get("long_rest") or limited and (info.get("attack") or any(pool.startswith("resource:core.") for pool, _ in costs))
        if scarce and base(c["s"]) not in mine["used"]:
            saving = plan.reserve and info.get("long_rest")
            hidden = care * (.4 / raw["r"] ** 2 + min(.6, max(0, gap - 2) / 5))
            # The prospect of taking more than one life outweighs keeping an art secret.
            hidden /= max(1, (parts.get("harm", 0) + parts.get("setup", 0)) / LIFE)
            parts["cost"] = parts.get("cost", 0) - LIFE * max(hidden, 1 if saving else 0) * (1 - urgency)
        if targets and targets <= yielding:
            for key in ("harm", "control"):
                if key in parts: parts[key] *= min(1, stakes + care * grudge)
        if yielding == spots.keys() and parts.get("reach", 0) > 0:
            parts["reach"] *= stakes
        if parts.get("help"):
            debt = max((need.get(i, 0) for i, _, _ in c["rec"]), default=0)
            parts["help"] *= 1 + 6 * care * debt
            if short > 0 and c["k"] == "ACTION" and "ACTION" in plan.offered:
                for i, hp, shield in c["rec"]:
                    if i == me: parts["help"] *= min(1, (hp + shield) / short)
        if parts.get("danger"):
            parts["danger"] *= 1 + 4 * danger * (1 - stakes)
        c["true"] = sum(parts.values())
