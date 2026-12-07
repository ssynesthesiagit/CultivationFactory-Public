"""Afterimage attack harness for the kept intercept/object-line files.

Copied from the moved test_mgr_t14_afterimage_attacks donor. The donor's
``producer`` fixture patched the deleted hook registry to run a SETUP effect;
the afterimage is now seeded inside a committed Hold action (condition + map
image, the same records the deleted add-on wrote), so the interception code
under test is the engine's own.
"""

from combat import motion
from combat.factory_compiler import compile_character
from combat.gate2_runtime_models import Position, RuntimeObjectState
from combat.gate5_service import CombatService
from combat.tabletop_service import TabletopService
from tests import event_hook_support
from tests.h1_support import ROOT, sheet as h1_sheet
from tests.hunt15_support import act, reload, turn

OWNER = "actor:factory.afterimage-owner"
ATTACKER = "actor:factory.afterimage-attacker"
IMAGE = "object:test.afterimage"

def _sheet(talents=(), cl=10):
    return h1_sheet(list(talents), cl=cl)


def table_fixture(tmp_path, sheets, positions, *, seed="C2-REVIEW", foes=(ATTACKER,), configure=None):
    bundles = [compile_character(sheet, actor_id=aid, reaction_plan={"ask": True}) for aid, sheet in sheets.items()]
    if configure:
        configure(bundles)
    combat = CombatService(ROOT, tmp_path)
    table = TabletopService(combat, tmp_path)
    mid = combat._finish_factory_match(
        bundles, list(sheets), {aid: "team:b" if aid in foes else "team:a" for aid in sheets},
        {aid: {"x": xy[0], "y": xy[1]} for aid, xy in positions.items()},
        combat.factory_arenas(include_retired=True)["battlefield:factory_pillar_arena"],
        [aid for aid in sheets if aid not in foes], list(foes),
        control_modes={aid: "MANUAL" for aid in sheets}, match_seed=seed,
        display_name="Afterimage attack regression", maximum_rounds=20)["match_id"]
    return combat, table, mid


def image(engine):
    owner = engine.state.actors[OWNER]
    held = next((c for c in owner.conditions.values() if c.condition_id == motion.AFTERIMAGE), None)
    if held is not None and held.data.get("image_object_id") in engine.state.map_images:
        return engine.state.map_images[held.data["image_object_id"]]
    return next(o for o in engine.state.map_images.values() if o.owner_id == OWNER)


def seed_image(engine, image_xy=(3, 5)):
    owner = engine.state.actors[OWNER]
    source = "test:afterimage"
    engine._apply_condition(owner, motion.AFTERIMAGE, "passive:afterimage", owner.entity_id,
                            expires_on="START_OF_SOURCE_NEXT_TURN", data={"label": "Afterimage"})
    held = next(c for c in owner.conditions.values() if c.condition_id == motion.AFTERIMAGE)
    object_id = held.data.get("image_object_id", IMAGE)
    engine._update_condition_data(owner, held, {**held.data, "image_object_id": object_id}, source)
    original = engine.state.map_images.get(object_id)
    engine._update_object(RuntimeObjectState(
        object_id=object_id, object_kind="TEMPORARY_IMAGE", position=Position(x=image_xy[0], y=image_xy[1]),
        unattended=True, flammable=False, owner_id=owner.entity_id,
        component={**(original.component if original else {}), "map_marker": 1, "condition_instance_id": held.instance_id,
                   "source_definition_id": held.source_definition_id, "peer_field": "preserved"}), source, owner.entity_id)


def setup(tmp_path, seed, monkeypatch, *, route="native", owned=True, image_xy=(3, 5), count=1, bonus=100, attacker_turn=True):
    def configure(bundles):
        for bundle in bundles:
            aid = bundle["actor_id"]
            if aid != ATTACKER:
                continue
            source = "action:test.afterimage." + aid
            action = {"source_definition_id": source, "display_name": "Test strike", "owner_id": aid,
                "economy": "ACTION", "resolution_kind": "ATTACK", "target_kind": "HOSTILE_ENTITY",
                "costs": [["resource:core.stamina", 1]], "reach_ft": 5, "attack_bonus": bonus,
                "damage": {"count": 1, "sides": 6, "modifier": 4}, "damage_type": "SLASHING"}
            if route == "typed":
                action.update(resolution_kind="TYPED", parameters={"typed": {
                    "numbers": {"attack_bonus": bonus, "cl": 10, "pb": 4}, "riders": [],
                    "effects": [{"type": "attack", "attack_kind": "melee", "count": count,
                        "on_hit": [{"type": "damage", "dice": "1d6+4", "damage_types": ["slashing"]}]}]}})
            bundle["actor_template"]["action_ids"].append(source)
            bundle["action_catalog"].append(action)

    combat, table, mid = table_fixture(tmp_path,
        {OWNER: _sheet(), ATTACKER: _sheet()},
        {OWNER: (3, 6), ATTACKER: (4, 6)}, seed=seed, foes=(ATTACKER,), configure=configure)
    turn(table, mid, OWNER)

    def seed_on_hold(engine, event_type, kwargs):
        if event_type == "HOLD_POSITION_COMMITTED" and kwargs.get("actor_id") == OWNER:
            seed_image(engine, image_xy)

    event_hook_support.after_each_event(monkeypatch, seed_on_hold)
    assert act(table, mid, "system:combat.hold_position")["status"] == "COMMITTED"
    before = reload(combat, mid)
    assert image(before).component["peer_field"] == "preserved"
    if attacker_turn:
        turn(table, mid, ATTACKER)
    return combat, table, mid
