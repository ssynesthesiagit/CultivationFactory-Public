"""Shared pieces of the Stamina Guard reward tests: the fighters, the pinned dice, the table fight and one play step.

A test file takes these from here, never from another test file. No printed rule text belongs in this module.
"""
import pytest

from combat.gate2_engine import SYSTEM_OPPORTUNITY
from combat.gate2_rolls import DeterministicRollAuthority
from tests.h1_support import FOE as H1_FOE
from combat.gate5_service import CombatService
from combat.tabletop_service import TabletopService
from tests.body_refining_support import ROOT, sheet
from tests.iron_fist_support import answering_iron_fist

BODY = "tianxia.path.body_refining"
GUARD = f"{BODY}.feature.stamina_guard"
IRON = f"{BODY}.feature.iron_fist"
WARD, FOE, OTHER = ("actor:factory.guard-" + k for k in ("ward", "foe", "bystander"))


def _fighter(name, *, sphere=None, features=(), weapon=None, cl=7):
    doc = sheet(cl=cl, spheres=[f"tianxia.sphere.{sphere}"] if sphere else [])
    doc["identity"].update(name=name, display_name=name)
    doc["path_and_subpath"] = {"path_feature_record_ids": list(features)}
    doc["ability_scores_and_statistics"]["abilities"][0].update(score=18, modifier=4)
    if weapon:
        doc["equipment"] = [{"starting_kit": {"items": [{"item_id": weapon, "quantity": 1}]}}]
    return doc


@pytest.fixture
def fixed_dice(monkeypatch):
    """Hit without a critical; put the ward between the two enemies in initiative."""
    draw, damage = DeterministicRollAuthority.raw_d20, DeterministicRollAuthority.roll

    def pinned(roller, value, method, *args, **kwargs):
        def die(sides):
            counter = roller.counter
            roller.counter += 1
            return min(sides, value), counter

        with monkeypatch.context() as patch:
            patch.setattr(roller, "_die", die)
            return method(roller, *args, **kwargs)

    initiative = {FOE: 20, WARD: 11, OTHER: 2}

    def d20(roller, **kwargs):
        actor, reason = kwargs["actor_id"], kwargs["reason"]
        # Pin the foe's native OA hit, not initiative or any other stock roll
        # (persistence constructs a stock engine before copying in the roster).
        if actor == H1_FOE and reason == f"ATTACK:{SYSTEM_OPPORTUNITY}:1":
            return pinned(roller, 19, draw, **kwargs)
        if actor not in initiative:
            return draw(roller, **kwargs)
        value = initiative[actor] if reason == "INITIATIVE" else 19
        return pinned(roller, value, draw, **kwargs)

    def roll(roller, dice, **kwargs):
        if kwargs["actor_id"] not in initiative:
            return damage(roller, dice, **kwargs)
        value = 10 if kwargs["reason"].startswith("DAMAGE_SOAK:") else 5
        return pinned(roller, value, damage, dice, **kwargs)

    monkeypatch.setattr(DeterministicRollAuthority, "raw_d20", d20)
    monkeypatch.setattr(DeterministicRollAuthority, "roll", roll)


def _observed(events, options):
    order = [(e.sequence, e.event_type, e.source_definition_id, e.actor_id, e.target_ids) for e in events]
    candidates = [(c.source_definition_id, c.target_ids, c.destination) for c in options
                  if c.target_ids or c.kind == "MOVE"]
    return f"events={order}; candidates={candidates}"


def _play(table, mid, *, target=None, source_suffix=None, move_to=None, answers=()):
    state = table.state(mid)
    menu = state["menu"]
    engine = table.combat._load_session(mid).engine
    options = engine.legal_candidates() if source_suffix is not None or move_to is not None else ()
    if move_to is not None:
        picked = next((c for c in options if c.kind == "MOVE" and c.destination == move_to), None)
    elif source_suffix is not None:
        picked = next((c for c in options if c.source_definition_id.endswith(source_suffix)
                       and c.target_ids == (target,)), None)
    else:
        picked = None
    if source_suffix is not None or move_to is not None:
        assert picked, _observed(engine.events[-12:], options)
    cid = picked.candidate_id if picked is not None else menu["end_turn"]
    result = answering_iron_fist(lambda replies: table.act(mid, cid, menu["decision_id"], menu["state_version"],
                                                           state["last_sequence"], replies))(answers)
    assert result["status"] == "COMMITTED", (result, _observed(engine.events[-12:], options))
    return result


def _table_fight(tmp_path, mine, *, foe=None, foe_at=(4, 4), other=None):
    combat = CombatService(ROOT, tmp_path)
    table = TabletopService(combat, tmp_path)
    foe_id = foe["actor_id"] if foe is not None else H1_FOE
    bundles = [mine] + [bundle for bundle in (foe, other) if bundle is not None]
    opponents = [foe_id] + ([OTHER] if other is not None else [])
    actors = [WARD, *opponents]
    yard = combat.tabletop_maps.save({"display_name": "Guard reward yard", "width_squares": 12, "height_squares": 9,
                                    "walls": [], "starts": {"team1": [[3, 4]], "team2": [list(foe_at)]}})
    arena = combat.factory_arenas()[f"battlefield:map.{yard['map_id']}"]
    positions = {WARD: {"x": 3, "y": 4}, foe_id: {"x": foe_at[0], "y": foe_at[1]}}
    if other is not None:
        positions[OTHER] = {"x": 3, "y": 5}
    mid = combat._finish_factory_match(
        bundles, actors, {WARD: "team:factory", **dict.fromkeys(opponents, "team:opponents")},
        positions, arena, [WARD], opponents, control_modes=dict.fromkeys(actors, "MANUAL"),
        match_seed="IRON-GUARD-REWARD", display_name="Guard reward regression", maximum_rounds=10)["match_id"]
    return combat, table, mid
