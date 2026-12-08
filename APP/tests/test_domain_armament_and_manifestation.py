"""Hunt 81 #2-#3 (lane MMX59), review fixes (MMX63): the Domain Armament can protect an ally, and the Domain
Manifestation moves with you.

Hunt 81 found both at the table and this file keeps them fixed at the same level:

  * ``combat/ext/qi_path.py`` built Guard Mode so the Armament's owner was the protected creature whatever the
    Armament did (\"At the end of your turn, designate one creature within 5 feet as protected\", rules_text.json
    ``tianxia.path.qi_cultivation.feature.domain_armament``). The printed Armament also has a place -- \"Initial
    Position: One unoccupied point within 30 feet\" -- which the table never asked for and never kept. The table now
    asks for that point, remembers it across a commit and reload, asks which nearby creature is shielded, and ends
    the shield when that creature walks more than 5 feet from the Armament.

  * ``authority/typed_mechanics/reviewed_final.d/spirit.json`` left \"The Domain moves with you\" out of Domain
    Manifestation's zone effect, so the aura stayed on the square it was made on.

MMX63 corrected Guard Mode findings with table regressions and supplementary in-memory hook checks.
SOL86 adds committed controller/range/shield-correction coverage and explicit footprint geometry cases:

  * the protection lasts \"until the start of your next turn\" -- the *owner's* -- so it survives a turn taken by the
    creature it is protecting and ends when the owner's next turn starts;
  * a shield belongs to the owner that granted it: one owner's mode change, defeat or range correction no longer
    erases another's, and the owner may protect itself;
  * an automatic (AI) designation prefers the owner and then an eligible ally over an enemy whose id sorts first;
  * an Armament left out of range lands on the *nearest legal point* in its owner's real control range (60 feet
    with Domain Armament Link), and only loses the shield if the point it lands on leaves the beneficiary behind.

These are the printed rules, quoted from ``APP/authority/typed_mechanics/rules_text.json``:
    \"At the end of evpd turn, tnvdlncvm one iutstbvs mtwogr 5 feet as kglyirppl tuuim the ttsui of utos srvw turn.\"
    \"The protection ends if: The creature moves more than 5 feet from the Armament. The Armament changes mode.
     The Domain Armament ends.\"
    \"If a projected Armament ends outside range, it moves to the nearest legal point in range.\"
    \"It must remain within 30 feet.\"  /  Domain Armament Link: \"Control range becomes 60 feet.\"
"""

from __future__ import annotations

from pathlib import Path

import pytest

from combat import zones
from combat.ext import qi_path
from combat.factory_compiler import compile_character
from combat.gate2_runtime_content import AN
from combat.gate4_engine import Gate4ControllerEngine
from combat.gate5_service import CombatService
from combat.gate2_runtime_models import Position
from combat.tabletop_service import TabletopService
from tests.h1_support import sheet as _h1_sheet

ROOT = Path(__file__).resolve().parents[1]
ARMAMENT = "tianxia.path.qi_cultivation.feature.domain_armament"
LINK = "tianxia.path.qi_cultivation.feature.domain_armament_link"
MANIFESTATION = "tianxia.path.spirit_awakening.feature.domain_manifestation"
GUARD = f"passive:{ARMAMENT}.guard"
ME, ALLY, FOE = "actor:factory.mmx59", "actor:factory.mmx59_ally", "actor:factory.mmx59_foe"
# Ids for the automatic-designation regression, ordered so the enemy really is the first option in id order.
OWNER_RANKED, ALLY_RANKED, FOE_FIRST = ("actor:factory.mmx59_owner", "actor:factory.mmx59_ally",
                                         "actor:factory.mmx59_aaa_foe")
# The Armament hovers between the owner (3,6) and the ally (3,7), within 5 feet of both (5-foot squares).
BETWEEN = (4, 6)
BESIDE_ALLY = (4, 7)


def _doc(mid, *, path="Qi Cultivation", primary="Qi", cl=12):
    """A character owning ``mid``: one feature id, or several (a build with Domain Armament Link owns both)."""
    doc = _h1_sheet(list(mid) if not isinstance(mid, str) else [mid], cl=cl, primary=primary, score=18)
    doc["identity"]["path"] = path
    doc["ability_scores_and_statistics"]["primary_resource"] = {"name": primary, "maximum": 30}
    doc["ability_scores_and_statistics"]["hit_points"]["maximum"] = 80
    return doc


def _fight(tmp_path, *, path, primary, cl, feature, seed):
    bundles = [compile_character(_doc(feature, path=path, primary=primary, cl=cl), actor_id=ME, reaction_plan={"ask": True}),
               compile_character(_doc(feature, path=path, primary=primary, cl=cl), actor_id=FOE)]
    combat = CombatService(ROOT, tmp_path)
    table = TabletopService(combat, tmp_path)
    mid = combat._finish_factory_match(
        bundles, [ME, FOE], {ME: "team:a", FOE: "team:b"}, {ME: {"x": 3, "y": 6}, FOE: {"x": 12, "y": 6}},
        combat.factory_arenas(include_retired=True)["battlefield:factory_pillar_arena"], [ME], [FOE],
        control_modes={ME: "MANUAL", FOE: "MANUAL"}, match_seed=seed,
        display_name="Hunt 81 Domain regression", maximum_rounds=20)["match_id"]
    return combat, table, mid


def _armament_fight(tmp_path, *, foe=FOE, foe_at=None, features=(ARMAMENT,), owner=ME, ally=ALLY,
                    owner_at=None, ally_at=None, stationary=False, shover=False, stored_range=None,
                    open_arena=False):
    """Owner and ally on team a and a foe on team b, so an ally worth shielding is present at the table.
    Every creature owns the Domain Armament, so one owner never disturbs another's."""
    owner_doc = _doc(features, cl=13 if LINK in features else 12)
    if stationary:
        owner_doc["ability_scores_and_statistics"]["speed"]["walking_ft"] = 1
    foe_doc = _doc(ARMAMENT, cl=10)
    if shover:
        # Deterministic ordinary Shove: its save DC exceeds every possible owner save.
        next(a for a in foe_doc["ability_scores_and_statistics"]["abilities"] if a["ability"] == "STR").update(score=60, modifier=25)
    bundles = [compile_character(owner_doc, actor_id=owner, reaction_plan={"ask": True}),
               compile_character(_doc(ARMAMENT, cl=10), actor_id=ally),
               compile_character(foe_doc, actor_id=foe)]
    if stored_range is not None:
        # Test-only restore action seeds the fallback-only stored representation using the normal
        # condition effect/commit path. This is not a claim about pre-MMX63 save contents.
        from copy import deepcopy
        from combat.canonical import canonical_sha256

        bundle = bundles[0]
        for action in bundle["action_catalog"]:
            action["parameters"].pop("armament_control_ft", None)
        restore = deepcopy(next(a for a in bundle["action_catalog"] if a["display_name"] == "Domain Armament: Guard Mode"))
        restore.update(source_definition_id="action:test.sol86.restore_armament", display_name="Restore stored Armament",
                       economy="ACTION")
        restore["parameters"] = {"typed": {"effects": [{"type": "condition", "condition": "domain_armament",
            "applies_to": "self", "until_escape": True,
            "condition_data": {"ax": 4, "ay": 6, "mode": "assault", "reach_ft": stored_range}}],
            "duration": {"kind": "permanent"}, "numbers": {"cl": 13, "pb": 4}}}
        bundle["action_catalog"].append(restore)
        bundle["actor_template"]["action_ids"].append(restore["source_definition_id"])
        bundle["bundle_sha256"] = canonical_sha256({k: v for k, v in bundle.items() if k != "bundle_sha256"})
    combat = CombatService(ROOT, tmp_path)
    table = TabletopService(combat, tmp_path)
    arena = combat.factory_arenas(include_retired=True)["battlefield:factory_pillar_arena"]
    if open_arena:
        from copy import deepcopy
        arena = deepcopy(arena)
        arena["terrain_regions"] = []
    mid = combat._finish_factory_match(
        bundles, [owner, ally, foe], {owner: "team:a", ally: "team:a", foe: "team:b"},
        {owner: owner_at or {"x": 3, "y": 6}, ally: ally_at or {"x": 3, "y": 7}, foe: foe_at or {"x": 12, "y": 6}},
        arena, [owner, ally], [foe],
        control_modes={owner: "MANUAL", ally: "MANUAL", foe: "MANUAL"}, match_seed="MMX59",
        display_name="Hunt 81 Armament regression", maximum_rounds=20)["match_id"]
    return combat, table, mid


def _wait_for(table, mid, actor_id, limit=40):
    for _ in range(limit):
        state = table.state(mid)
        if state["menu"]["actor_id"] == actor_id:
            return state
        table.act(mid, state["menu"]["end_turn"], state["menu"]["decision_id"],
                  state["menu"]["state_version"], state["last_sequence"])
    raise AssertionError(f"the fight never reached {actor_id}")


def _act(table, mid, label, *, at=None):
    state = table.state(mid)
    group = next(g for g in state["menu"]["actions"] if g["label"] == label or g.get("display_name") == label)
    option = next(o for o in group["options"]
                  if at is None or (o.get("destination") and (o["destination"]["x"], o["destination"]["y"]) == at))
    return table.act(mid, option["candidate_id"], state["menu"]["decision_id"],
                     state["menu"]["state_version"], state["last_sequence"])


def _end_turn(table, mid, answers=()):
    state = table.state(mid)
    return table.act(mid, state["menu"]["end_turn"], state["menu"]["decision_id"],
                     state["menu"]["state_version"], state["last_sequence"], list(answers))


def _designate(table, mid, who):
    """Answer the end-of-turn Guard Mode question for ``who`` through a real table transaction, so the shield it
    grants is committed fight state that a reload can see."""
    paused = _end_turn(table, mid)
    assert paused["status"] == "REACTION_REQUIRED", paused
    context = paused["reaction"]["context"]
    assert who in {option["id"] for option in paused["reaction"]["choice"]["options"]}, who
    return _end_turn(table, mid, answers=[{**context, "selection": "USE", "option_ids": [who]}])


def _reload(tmp_path, mid):
    loaded = CombatService(ROOT, tmp_path)._load_session(mid)
    assert loaded.mechanical.replay()["status"] == "PASS", "the fight still replays from its committed events"
    return loaded.engine


def _shield(engine, actor_id):
    return [m for m in engine.state.actors[actor_id].modifiers.values() if m.source_definition_id == GUARD]


def _shield_owners(engine, actor_id):
    """Which owners' Armaments are shielding this creature -- two owners may shield the same creature."""
    return {m.source_actor_id for m in _shield(engine, actor_id)}


def _guard_mode(table, mid, at=BETWEEN):
    """Manifest the Armament on ``at`` and put it in Guard Mode, on the actor whose turn it is."""
    _act(table, mid, "Domain Armament: Manifest", at=at)
    _act(table, mid, "Domain Armament: Guard Mode")


def _commit_move(table, mid, goal):
    """Walk the creature whose turn it is as far along as it can get toward ``goal`` -- the table only offers
    the endpoints it can actually reach on this turn."""
    state = table.state(mid)
    start = next(m for m in state["menu"]["moves"])["path"][0]
    move = min(state["menu"]["moves"],
               key=lambda m: (max(abs(m["destination"]["x"] - goal[0]), abs(m["destination"]["y"] - goal[1])),
                              -abs(m["destination"]["x"] - start["x"]) - abs(m["destination"]["y"] - start["y"])))
    return table.act(mid, move["candidate_id"], state["menu"]["decision_id"],
                     state["menu"]["state_version"], state["last_sequence"]), move["destination"]


def _nearest_in_range(grid, owner_position, from_point, reach_ft, taken):
    """Supplementary scan oracle; explicit occupied/blocked expectations below catch shared geometry errors."""
    best = None
    for x in range(grid.width):
        for y in range(grid.height):
            cell = (x, y)
            if grid.distance_ft(cell, owner_position) > reach_ft:
                continue
            if not grid.placement_legal(cell, occupied_cells=taken):
                continue
            key = (grid.distance_ft(cell, from_point), abs(x - from_point[0]) + abs(y - from_point[1]), x, y)
            if best is None or key < best:
                best = key
    return (best[2], best[3]) if best else None




# ------------------------------------------------------------------------------------------------ the Armament's place




# ------------------------------------------------------------------------------------------------ Guard protects an ally






# ------------------------------------------------------------------------------------------------ one shield per owner






# ------------------------------------------------------------------------------------------------ automatic designation










# ------------------------------------------------------------------------------------------------ out of range








# ------------------------------------------------------------------------------------------------ the Domain moves with you
def test_domain_manifestation_aura_moves_with_its_owner(tmp_path):
    combat, table, mid = _fight(tmp_path, path="Spirit Awakening", primary="Resonance", cl=15,
                                feature=MANIFESTATION, seed="MMX59-D")
    _wait_for(table, mid, ME)
    assert _act(table, mid, "Domain Manifestation")["status"] == "COMMITTED"
    engine = _reload(tmp_path, mid)
    mine = [z for z in zones.typed_zones(engine) if z.owner_id == ME]
    assert mine, "the Domain is on the table"
    assert zones.moves_with_owner(mine[0]), "'The Domain moves with you'"
    assert (mine[0].center.x, mine[0].center.y) == (3, 6), "and it is centred on its owner to begin with"

    _wait_for(table, mid, ME)
    result, elsewhere = _commit_move(table, mid, (9, 6))
    assert result["status"] == "COMMITTED"
    reloaded = _reload(tmp_path, mid)
    zone = reloaded.state.zones[mine[0].zone_id]
    assert (zone.center.x, zone.center.y) == (elsewhere["x"], elsewhere["y"]), "the aura followed its owner"
    assert (reloaded.state.actors[ME].position.x, reloaded.state.actors[ME].position.y) == (elsewhere["x"], elsewhere["y"])
    assert (zone.center.x, zone.center.y) != (3, 6), "and is no longer on the square the Domain was made on"
    assert zone.affected_cells, "and still covers its squares"


# ------------------------------------------------------------------------------------------------ the plug-in stays inert




# ------------------------------------------------------------------------------------------------ the class, not the ability
# A refusal that can only be decided after a target or a square is chosen: the compact header is
# exactly the offer to make that choice, so it stays pressable until the player opens it.
TARGET_DECIDED = {
    "NO_CANDIDATE", "TARGET_RANGE", "TARGET_CONDITION", "TARGET_SIGHT_OR_EFFECT", "TARGET_UNAVAILABILITY",
    "RECIPIENT_UNAVAILABILITY", "NOT_TARGETED", "WALL", "SEARCH", "HIDE",
}


def _assert_compact_headers_honest(table, mid):
    """Every compact-menu header is either a real action now or carries the table's refusal.

    A compact (lazy) row is an offer to inspect an action, not an issued choice: target,
    destination and plug-in vetoes run only when it is expanded. The sheet greys a row from
    the server's reason, so a header whose expansion is refused at the source (a state the
    creature does not have, a dormant scene check) and which the table does not explain is
    shown as usable and does nothing when pressed. Data-driven: it reads every projected
    group and the engine's own answer, so it covers the whole compiled menu without naming
    one ability. A refusal that needs a chosen square or target is deferred by design.
    """
    lazy = table.state(mid, lazy=True)
    full = table.state(mid, lazy=False)
    engine = table.combat._load_session(mid).engine
    actor_id = lazy["menu"]["actor_id"]
    reasons = lazy.get("unavailable_reasons") or {}
    usable = {row["source_definition_id"] for row in full["menu"]["actions"]}
    headers, explained = [], []
    for group in lazy["menu"]["actions"]:
        source = group.get("source_definition_id")
        if not group.get("lazy") or not source:
            continue
        headers.append(source)
        if source in usable:
            continue
        if reasons.get("act:" + source):
            explained.append(source)
            continue
        action = engine.action_catalog.get(source)
        answer = engine.action_availability(actor_id, source)
        assert (answer.get("code") in TARGET_DECIDED
                or (action is not None and str(getattr(action.target_kind, "value", action.target_kind)) == "CELL")), (
            f"{group['label']} is offered by the compact menu, the full menu refuses it with "
            f"{answer.get('code')}, and the table gives no reason; the row would look usable and "
            "only refuse on a click")
    return headers, explained




def test_availability_is_not_decided_by_a_discovery_header(tmp_path):
    """One source for availability: the real candidate pass, never a projected header.

    Reproduces the second availability path: the compact menu's own observed pass runs
    under the lazy projection, so its headers were remembered as available and every
    surface (engine answer, sheet rows, table reasons) inherited that answer.
    """
    from combat import lazy_menu
    from combat.action_legality import observe, remember

    combat, table, mid = _armament_fight(tmp_path, foe_at={"x": 8, "y": 6})
    _wait_for(table, mid, ME)
    engine = combat._load_session(mid).engine
    sources = sorted(engine.action_catalog)
    plain = engine.action_availabilities(ME, sources)
    with lazy_menu.query():
        discovered = engine.action_availabilities(ME, sources)
        with observe(engine) as observations:
            headers = engine.legal_candidates()
        remember(engine, headers, observations)
        after_headers = engine.action_availabilities(ME, sources)
    assert any(candidate.metadata.get("lazy_action") for candidate in headers), \
        "the lazy projection really offered discovery headers"
    disagreed = [source for source in sources if discovered[source] != plain[source]]
    assert disagreed == [], f"a header decided availability for {disagreed}"
    disagreed = [source for source in sources if after_headers[source] != plain[source]]
    assert disagreed == [], f"a menu projection's remembered answers decided availability for {disagreed}"


def _assert_declared_requirements_refused(combat, table, mid, actor_id):
    """Every declared state requirement on this creature's compiled actions, with the state absent."""
    from combat.condition_requirements import condition_present

    engine = combat._load_session(mid).engine
    actor = engine.state.actors[actor_id]
    lazy = table.state(mid, lazy=True)
    reasons = lazy.get("unavailable_reasons") or {}
    offered = {group["source_definition_id"] for group in lazy["menu"]["actions"] if group.get("lazy")}
    checked = []
    for action in engine.action_catalog.values():
        required = (action.parameters or {}).get("requires_condition")
        if (not required or action.owner_id != actor_id or condition_present(actor, required)
                or action.source_definition_id not in actor.action_ids):
            continue
        checked.append(action.display_name)
        answer = engine.action_availability(actor_id, action.source_definition_id)
        assert answer["available"] is False, action.display_name
        assert answer["code"] == "REQUIRES_CONDITION", (action.display_name, answer)
        assert (action.source_definition_id not in offered
                or reasons.get("act:" + action.source_definition_id)), action.display_name
    return checked




