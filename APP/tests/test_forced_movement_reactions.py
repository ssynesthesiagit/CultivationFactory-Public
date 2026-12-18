"""Reactions to being pushed or pulled. Before a typed push or pull moves a creature, its own forced_moved reaction and an ally's
ally_forced_moved reaction may answer; "reduce that movement by 10 feet" shortens it, down to none. An ally about to gain
a condition (knocked Prone) can be answered by ally_condition_gained.
"""

import json
from pathlib import Path

from combat import typed_executor
from combat.factory_compiler import compile_character
from combat.gate2_engine import Gate2Engine
from combat.gate2_runtime_content import AN, LEE
from combat.gate2_runtime_models import Position

ROOT = Path(__file__).resolve().parents[1]
REACTOR = "actor:factory.pushed"
SHEET = {
    "identity": {"key_ability": "INT", "proficiency_bonus": 4, "cultivation_level": 10, "path": "Qi Cultivation"},
    "ability_scores_and_statistics": {
        "abilities": [{"ability": a, "score": 14, "modifier": 2} for a in ("STR", "DEX", "CON", "INT", "WIS", "CHA")],
        "primary_resource": {"name": "Qi", "maximum": 20}, "armor_class": {"base_value": 14}, "hit_points": {"maximum": 60},
        "speed": {"walking_ft": 30}, "technique_save_dc": 15, "technique_attack_bonus": 7,
    },
    "aspects_and_talents": {"learned_talent_record_ids": []},
}


def _engine(rows: list[dict]) -> Gate2Engine:
    bundle = compile_character(SHEET, actor_id=REACTOR, typed_authority={"mechanics": {}})
    engine = Gate2Engine(ROOT, match_seed="PUSHED", typed_bundles=(bundle,),
                         roster_setup={"primary_actor_ids": [REACTOR, LEE, AN], "team_by_actor": {REACTOR: "team:a", LEE: "team:a", AN: "team:b"}})
    engine.typed_reaction_rows[REACTOR] = rows
    engine.typed_actor_ids = {*engine.typed_actor_ids, LEE}
    for actor_id, x in ((AN, 4), (REACTOR, 5), (LEE, 5)):
        engine.state.actors[actor_id].position = Position(x=x, y=6 if actor_id != LEE else 7)
    return engine


def _row(kind: str, **extra) -> dict:
    return {"block": "generic", "feature_id": f"TEST_{kind.upper()}", "name": kind, "kind": kind, "costs": [], "numbers": {"pb": 4},
            "effects": [{"type": "forced_movement", "distance_ft": 10, "flat": 0, "applies_to": "self",
                         "evidence": "reduce that movement by 10 feet"}], **extra}


def _push(engine: Gate2Engine, target_id: str, feet: int) -> None:
    pusher = engine.state.actors[AN]
    action = next(engine.action_catalog[a] for a in pusher.action_ids)
    ctx = typed_executor.Context(engine, pusher, action, None, {"numbers": {}, "effects": []}, [], None, {})
    typed_executor._push(ctx, engine.state.actors[target_id], feet, pull=False)


def test_your_own_reaction_shortens_a_push_to_nothing():
    engine = _engine([_row("forced_moved")])
    me = engine.state.actors[REACTOR]
    _push(engine, REACTOR, 10)
    assert (me.position.x, me.position.y) == (5, 6) and not me.reaction_available  # 10 ft reduced by 10: no move
    engine = _engine([])
    _push(engine, REACTOR, 10)
    assert engine.state.actors[REACTOR].position.x == 7  # no reaction: pushed 10 ft away from the pusher


def test_an_ally_in_range_shortens_the_push_on_its_ally():
    engine = _engine([_row("ally_forced_moved", range_ft=10)])
    ally = engine.state.actors[LEE]
    start = ally.position.x
    _push(engine, LEE, 15)
    assert ally.position.x == start + 1 and not engine.state.actors[REACTOR].reaction_available  # 15 ft - 10 ft = 5 ft
    far = _engine([_row("ally_forced_moved", range_ft=5)])
    far.state.actors[REACTOR].position = Position(x=12, y=6)
    _push(far, LEE, 15)
    assert far.state.actors[REACTOR].reaction_available  # out of its range: no answer


def test_an_ally_about_to_be_knocked_prone_can_be_answered():
    row = {**_row("ally_condition_gained", conditions=["prone"]),
           "effects": [{"type": "temp_hp", "flat": 4, "applies_to": "target", "evidence": "the ally gains 4 temporary HP"}]}
    engine = _engine([row])
    ally = engine.state.actors[LEE]
    from combat import typed_reactions

    typed_reactions.offer_condition_gained(engine, ally, engine.state.actors[AN], "frightened")
    assert engine.state.actors[REACTOR].reaction_available  # not the named condition
    typed_reactions.offer_condition_gained(engine, ally, engine.state.actors[AN], "prone")
    assert not engine.state.actors[REACTOR].reaction_available and ally.temporary_hp == 4


# ENGPUSH175F2: the movement-qualifier case below lived in the 7291-line
# tests/test_typed_executor.py, whose whole-file host run timed out before the
# MOVEPERM1 rows near its end ("no result in time", review 211632 finding 1),
# so the case could never be measured green on a tip (10a). It now runs in
# this small file, which already builds the same Gate2 engine the case needs;
# the case body and its engine helpers are unchanged from ENGPUSH175F1.
MOVE_AUTHORITY = ROOT / "authority" / "Tianxia_Typed_Mechanics_Authority_R1.json"
MOVE_MOVER = "actor:factory.move-mover"


def _move_engine() -> Gate2Engine:
    bundle = compile_character(SHEET, actor_id=MOVE_MOVER, typed_authority={"mechanics": {}})
    engine = Gate2Engine(
        ROOT, match_seed="MOVETYPE1AF2", typed_bundles=(bundle,),
        roster_setup={"primary_actor_ids": [MOVE_MOVER, LEE, AN],
                      "team_by_actor": {MOVE_MOVER: "team:a", LEE: "team:b", AN: "team:a"}},
    )
    engine.typed_actor_ids = {*engine.typed_actor_ids, MOVE_MOVER, LEE, AN}
    return engine


def _move_context(engine: Gate2Engine, actor, target=None) -> typed_executor.Context:
    action = next(engine.action_catalog[action_id] for action_id in actor.action_ids)
    return typed_executor.Context(engine, actor, action, None, {"numbers": {}, "effects": []}, [], target=target)


def _move_rows(mechanic_id: str) -> list[dict]:
    found: list[dict] = []

    def walk(node):
        if isinstance(node, dict):
            if node.get("type"):
                found.append(node)
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(json.loads(MOVE_AUTHORITY.read_text())["mechanics"][mechanic_id])
    return found


def _rider_rows(mechanic_id: str, row_type: str, **want) -> list[dict]:
    return [r for r in _move_rows(mechanic_id) if r.get("type") == row_type
            and all(r.get(key) == value for key, value in want.items())]


def test_engpush175_movement_qualifier_rows_carry_the_general_forms():
    # ENGPUSH175 (movement_qualifiers ledger jobs), fixed in ENGPUSH175F1:
    # Driving Heel's step is checked in play, not as generated data. The builder
    # derives no_opportunity_attacks from a self reaction_denied row
    # (build_typed_mechanics_authority._self_reaction_denials), so asserting the
    # generated rows cannot fail; what can fail is the player-facing outcome
    # (no step, a provoking step, or the user's Reactions taken away).
    # Flame-Wing Rush is parked: its ENGPUSH175 on_event healed/cinder_blood row
    # could never fire (no committed heal names its source, a generic on-event
    # context cannot carry the deferred extra_damage, and Cinder Blood is still
    # a dead path_passive), so its printed clauses ride as GM riders until
    # Karpal's forms land (see the row's reviewed_by). Shelter's threshold
    # clauses stay riders for the same reason; its Reaction reduction keeps the
    # general forced_movement row, and Mountain's Wrath keeps the sibling
    # difficult-terrain zone form with the repair_tools profile, its object
    # block doubling temporary barriers as printed.
    authority = json.loads(MOVE_AUTHORITY.read_text())["mechanics"]

    # Driving Heel, already-Opened branch, in play: the target takes its extra
    # 5 feet of push and the user steps 5 feet without provoking and keeps its
    # Reactions (no reaction-denied condition lands on the user).
    heel = authority["tianxia.talent.iron_fist.form_talents_apply_1_form_per_unarmed_strike#driving_heel"]
    branch = next(e for e in heel["modifier"]["effects"]
                  if e.get("type") == "if_marked" and e.get("mark") == "Opened")
    engine = _move_engine()
    mover, target = engine.state.actors[MOVE_MOVER], engine.state.actors[LEE]
    mover.position = Position(x=5, y=5)
    target.position = Position(x=6, y=5)
    engine.state.actors[AN].position = Position(x=15, y=15)
    before = mover.movement_remaining_ft
    typed_executor.run_effects(_move_context(engine, mover, target), branch["effects"])
    assert (target.position.x, target.position.y) == (6 + 5 // engine.grid.square_size_ft, 5)
    assert mover.movement_remaining_ft - before == 5
    assert int(mover.turn_flags.get("oa_free_ft") or 0) == 5
    assert not any("reaction_denied" in c.condition_id for c in mover.conditions.values())

    # Flame-Wing Rush parked: no row claims to fire; the printed clauses stay
    # on the record as riders for the lane that lands the missing forms.
    flame = "tianxia.subpath.body.phoenix_rebirth_body.feature.flame_wing_rush"
    assert not _rider_rows(flame, "on_event")
    assert not _rider_rows(flame, "path_passive")
    flame_riders = authority[flame]["riders"]
    assert len(flame_riders) == 3 and all(flame_riders)
    assert len(set(flame_riders)) == 3

    shelter = "tianxia.subpath.body.vermilion_gate_guardian_body.feature.shelter_behind_the_gate"
    authority = json.loads(MOVE_AUTHORITY.read_text())["mechanics"]
    assert not _rider_rows(shelter, "path_passive")
    cuts = _rider_rows(shelter, "forced_movement", applies_to="ally")
    assert len(cuts) == 1 and cuts[0]["flat"] == -15
    shelter_riders = authority[shelter]["riders"]
    assert len(shelter_riders) == 2 and all(shelter_riders)
    assert len(set(shelter_riders)) == 2

    wrath = "tianxia.subpath.body.yamabushi.feature.mountain_s_wrath"
    zones = _rider_rows(wrath, "zone", on="difficult terrain")
    assert len(zones) == 1
    assert "tianxia.mortal.gear.shovel" in zones[0]["profile"]["repair_tools"]
    blocks = json.loads((ROOT / "combat" / "rules" / "feature_blocks.d" / "riders_c7.json").read_text())
    assert "temporary_barrier" in blocks["features"][wrath]["double_for"]
