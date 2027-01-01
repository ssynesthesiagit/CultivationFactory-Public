"""What a fighter sees when it has to choose, in plain numbers.

`jot` turns the decision context and the computer player's scores into a small record: who stands where, what may be done and what each of it is
worth. Of hundreds of legal moves it keeps the decent ones (at most K). It reads nothing but the context, so a fighter never knows more than it may.
"""
from ..relations import ALLY, ENEMY, relation

K = 24
# Moves that settle themselves: searching, standing up, landing in time. Nothing is left to choose beside them.
SETTLED = {"flight_support", "flight_expiry", "search_unknown_opponent", "free_preparation", "no_pacing_in_contact", "bystander", "posture", "stand", "way"}
ART = ("damage", "attack", "control", "area_control", "hit_percent", "range", "attack_bonus", "defense", "guard", "this_turn", "harms_friend", "aspect")


def _place(q): return None if q is None else (q.x, q.y, q.z)


def _cells(a, b): return max(abs(a.x - b.x), abs(a.y - b.y))


def _row(c, s, art):
    view = c.metadata.get("placement_evaluation") or {}
    f, d = view.get("metadata") or c.metadata, view.get("destination")
    return {"id": s.candidate_id, "o": tuple(s.option_ids), "k": c.kind.value, "s": c.source_definition_id, "t": tuple(view.get("target_ids") or c.target_ids),
            "d": (d["x"], d["y"], d.get("z", 0)) if d else _place(c.destination), "ft": c.movement_cost_ft, "tot": s.total, "c": {p.component: p.value for p in s.components if p.value},
            "dmg": int(f.get("expected_damage") or 0), "rider": int(f.get("rider_utility") or 0), "caught": dict(f.get("hostile_damage_by_id") or {}),
            "ally_n": int(f.get("unavoidable_allies_in_area") or 0), "friends": int(f.get("unavoidable_allies_in_area") or 0) + int(f.get("nonenemy_area_count") or 0),
            "rec": [(r["target_id"], int(r["healing_hp"]), int(r["temporary_hp"])) for r in f.get("useful_recovery") or ()],
            "opp": len(f.get("reaction_exposure") or ()), "cov": int(f.get("cover_from_nearest_hostile") or 0),
            "tele": bool(f.get("teleport")), "haz": bool(f.get("hazard_exposure") or f.get("zone_hazard_exposure")), "a": {k: art[k] for k in ART if art.get(k)}}


def _decent(ctx, scored, by, foes, pals):
    """The best form of every art against every target, the best places to stand, and the end of the turn."""
    top = scored[0]
    parts = {id(s): {p.component: p.value for p in s.components} for s in scored}
    ends = [s for s in scored if by[s.candidate_id].kind == "END_TURN"][:1]
    clean = max([s.total for s in scored if parts[id(s)].get("allies", 0) >= 0] or [0])
    idle, floor, arts, moves = max(0, ends[0].total if ends else 0), -30 - 0.05 * max(0, top.total), {}, []
    for s in scored:
        c = by[s.candidate_id]
        if s.total < floor: break
        if c.kind == "MOVE": moves.append((s, c)); continue
        if c.kind in ("END_TURN", "HOLD_POSITION") or s.total <= idle: continue      # an art that does no good is a waste
        hurt = parts[id(s)].get("allies", 0)
        if hurt < 0 and (s.total < 2 * max(20, clean) or -hurt > 250): continue      # never spend a friend cheaply, never fell one
        key = c.source_definition_id.split("#opt")[0], c.target_ids or tuple(sorted((c.metadata.get("placement_evaluation") or {}).get("metadata", {}).get("hostile_damage_by_id") or ()))
        if key not in arts or (len(arts[key]) < 2 and c.metadata.get("teleport")): arts.setdefault(key, []).append(s)
    kept = [top, *(s for rows in arts.values() for s in rows)]
    if moves:
        def far(q, who): return min(_cells(q.destination, a.position) for a in who)
        kept += [s for s, _ in moves[:5]]
        kept += [max(moves, key=lambda r: (far(r[1], foes), r[0].total))[0], min(moves, key=lambda r: (far(r[1], foes), -r[0].total))[0]]
        if pals:
            need = min(pals, key=lambda a: a.current_hp / max(1, a.maximum_hp))
            kept.append(min(moves, key=lambda r: (far(r[1], [need]), -r[0].total))[0])
    kept = sorted({(s.candidate_id, s.option_ids): s for s in kept}.values(), key=lambda s: -s.total)
    kept = kept[:K - len(ends)] + [s for s in ends if s not in kept]
    if top not in kept: kept[-1] = top
    return kept


def _own(w):
    """What the fighter's own strikes are worth, and what it could do from where it stands: also while nobody is in reach."""
    if not w.enabled: return None
    rows = [i for r in w.strikes.values() for i in r]
    return {"s1": w.strongest["ACTION"], "s2": w.strongest["BONUS_ACTION"], "here": w.here_parts.get("reach", 0),
            "range": max([5, *(i.get("range") or 5 for i in rows)]) // 5, "strong": max([1, *(i["damage"] for i in rows)])}


def _true(craft, c, s, real):
    """What the move is worth to somebody who knows what these arts really do (craft.py). The heart goes on seeing the numbers it was trained with."""
    if craft: s = real[s.candidate_id, s.option_ids][0] if real else craft.score(c, s)
    return {"true": s.total, "of": {p.component: p.value for p in s.components if p.value}}


def _blow(e):
    p = e["payload"]; hp = int(p.get("hp_damage") or 0)
    return e["sequence"], e.get("actor_id"), e["target_ids"][0], hp + int(p.get("temporary_hp_absorbed") or 0), e.get("source_definition_id"), int(p.get("hp_before") or 0), hp


def _life(e):
    """What else changed somebody's life: (number, whom, how much; None for struck down)."""
    p = e["payload"]
    return e["sequence"], e["target_ids"][0], None if e["event_type"] == "ENTITY_DEFEATED" else max(0, int(p.get("after") or 0) - int(p.get("before") or 0))


def jot(ctx, record, worth, craft=None):
    """(the record, the place of the best scored move in it); one move only when there is nothing to choose."""
    by, arts = {c.candidate_id: c for c in ctx.legal_candidates}, ctx.tactics.get("actions", {})
    me = next(a for a in ctx.actors if a.entity_id == ctx.active_actor_id)
    rel = {a.entity_id: {ALLY: "A", ENEMY: "E"}.get(relation(ctx, me, a), "N") for a in ctx.actors}; rel[me.entity_id] = "S"
    foes, pals = ([a for a in ctx.actors if a.active and rel[a.entity_id] == side] for side in "EA")
    top, pol = record.scored_alternatives[0], ctx.policy
    settled = {p.component for p in top.components} & SETTLED and (top.total >= 900 or top.total <= -1000) or not foes or ctx.bystander
    settled = bool(settled); rows = record.scored_alternatives; real = {}
    if not settled and craft and (craft.tempo or craft.reserve):  # a mastermind looks for its moves with its own eyes
        real = {(s.candidate_id, s.option_ids): (craft.score(by[s.candidate_id], s), s) for s in rows}
        mine = _decent(ctx, sorted((r for r, _ in real.values()), key=lambda s: -s.total), by, foes, pals); kept = [real[s.candidate_id, s.option_ids][1] for s in mine]
        kept += [top] * (top not in kept)
    else: kept = [top] if settled else _decent(ctx, rows, by, foes, pals)
    if craft and craft.age and pals and not settled and len(kept) >= K:
        # A crowd can fill the whole shortlist with attacks before the fighter remembers whom it owes.
        aid = next((s for s in rows if any(rel[r["target_id"]] == "A" for r in by[s.candidate_id].metadata.get("useful_recovery", ()))), None)
        if aid and aid not in kept:
            kept.remove(next(s for s in reversed(kept) if s is not top and by[s.candidate_id].kind != "END_TURN"))
            kept.insert(1, aid)
    return {"r": ctx.round_number, "me": me.entity_id, "sv": ctx.state_version, "rel": rel,
            "actors": [(a.entity_id, a.team_id, a.owner_id is not None, a.primary_combatant, a.active, a.current_hp, a.maximum_hp, a.temporary_hp, a.armor_class, a.position.x, a.position.y, a.position.z,
                        a.speed_ft, a.movement_remaining_ft, a.action_available, a.bonus_action_available, a.reaction_available, a.conditions, a.concentration_source_id is not None) for a in ctx.actors],
            "res": me.resources, "max": ctx.tactics.get("maximums", {}), "foes": {r[0]: tuple(r[1:]) for r in ctx.tactics.get("foes", ())},
            "cands": [{**_row(by[s.candidate_id], s, arts.get(by[s.candidate_id].source_definition_id) or {}), **_true(craft, by[s.candidate_id], s, real)} for s in kept],
            "settled": settled, "own": None if settled else _own(worth),
            "pol": {"role": pol.role, "aspects": pol.dao_aspects, "verbs": pol.dao_verbs, "w": pol.weights, "sw": pol.stress_weights or {}, "tw": pol.tactic_weights or {}, "band": pol.preferred_range_bands_ft[0] if pol.preferred_range_bands_ft else (5, 30)},
            "now": max([-1, *(e["sequence"] for e in ctx.recent_events)]), "ev": [_blow(e) for e in ctx.recent_events if e["event_type"] == "DAMAGE_COMMITTED" and e.get("target_ids")],
            "life": [_life(e) for e in ctx.recent_events if e["event_type"] in ("HEALING_APPLIED", "ENTITY_DEFEATED") and e.get("target_ids")]}, kept.index(top)
