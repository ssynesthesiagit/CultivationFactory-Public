"""Character and fight harness for the sw-athletics review tests.

Consumers: tests/test_barrage_hits.py, tests/test_carry.py,
tests/test_equipment_armor_class.py,
tests/test_mgr_t14_ling_base_special_attacks.py, tests/test_mounts.py and
tests/character_fight_support.py (and through it the C13 rider tables).

It builds a character from a aspect and talents with the real compiler, starts a
Gate4 fight with one foe, and offers the small helpers those tests read. It is
not a test module: it holds no test functions and pytest does not collect it.
"""

import json
from functools import lru_cache
from pathlib import Path

import combat.factory_compiler as factory_compiler
from combat.factory_compiler import compile_character
from combat.gate2_runtime_models import ActionIntent
from combat.gate4_engine import Gate4ControllerEngine
from combat.typed_executor import mark_condition_id
from tests.generic_reactions_support import FOE, foe_bundle

ROOT = Path(__file__).resolve().parents[1]
ME = "actor:factory.sweep"
ATHLETICS, AXES, BARRAGE = "tianxia.aspect.athletics", "tianxia.aspect.axes", "tianxia.aspect.barrage"
AXE_KIT = {"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon.fu", "name": "Fu (Short Axe)", "quantity": 1}]}}
BOW_KIT = {"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon.gong_jian", "name": "Gong Jian", "quantity": 1},
                                      {"item_id": "tianxia.mortal.weapon.fei_biao", "name": "Fei Biao", "quantity": 1}]}}
FAIL, PASS = 50, -40  # technique save DC that makes the foe fail / succeed every save
HEWING = "TAL_AXES_HEWING_STRIKE"
STRIKE = "Fu (Short Axe) attack: Hewing Strike: "


# ------------------------------------------------------------------------------------------------------- harness


@lru_cache(maxsize=4)
def _load_mechanics(path):
    return json.loads(Path(path).read_bytes())["mechanics"]


def _mechanics():
    return _load_mechanics(str(factory_compiler.TYPED_AUTHORITY))  # read at call time: the module attribute may be swapped


def _sheet(aspect, talents, kit, *, cl=10, dc=16):
    bases = [key for key, mech in _mechanics().items() if mech.get("aspect_id") == aspect and mech.get("kind") == "base_ability"]
    return {
        "identity": {"proficiency_bonus": 4, "cultivation_level": cl, "path": "Body Refining", "key_ability": "STR"},
        "ability_scores_and_statistics": {
            "abilities": [{"ability": a, "score": 16, "modifier": 3} for a in ("STR", "DEX", "CON", "INT", "WIS", "CHA")],
            "primary_resource": {"name": "Stamina", "maximum": 60}, "armor_class": {"base_value": 14}, "hit_points": {"maximum": 80},
            "speed": {"walking_ft": 30}, "technique_save_dc": dc, "technique_attack_bonus": 8,
        },
        "path_and_subpath": {"path_record_ids": ["tianxia.path.body_refining"]},
        "equipment": [kit],
        "aspects_and_talents": {"aspect_record_ids": [aspect] if aspect else [], "learned_talent_record_ids": list(talents),
                                "automatic_aspect_component_record_ids": bases if aspect else []},
    }


def _bundle(aspect, talents, kit, *, cl=10, dc=16, actor_id=ME):
    return compile_character(_sheet(aspect, talents, kit, cl=cl, dc=dc), actor_id=actor_id)


def _rows(bundle):
    return {row["display_name"]: row for row in bundle["action_catalog"]}


def _costs(bundle, name):
    return [list(cost) for cost in _rows(bundle)[name]["costs"]]


def _engine(bundle, *, foe_at=(4, 6), foe_hp=None, sure_hit=True):
    engine = Gate4ControllerEngine(ROOT, match_seed="SWEEP", typed_bundles=(bundle, foe_bundle()),
                                   roster_setup={"primary_actor_ids": [ME, FOE], "team_by_actor": {ME: "team:a", FOE: "team:b"},
                                                 "starting_positions": {ME: {"x": 3, "y": 6}, FOE: {"x": foe_at[0], "y": foe_at[1]}}})
    engine.state.current_slot_index = engine.state.initiative_order.index(ME)
    engine.state.current_actor_id = ME
    engine._system_start_turn()
    foe = engine.state.actors[FOE]
    if sure_hit:
        foe.armor_class = -50
    if foe_hp:
        foe.maximum_hp = max(foe_hp, foe.maximum_hp)
        foe.current_hp = foe_hp
    _ready(engine)
    return engine


def _ready(engine):
    me = engine.state.actors[ME]
    engine.state.current_actor_id = ME
    me.action_available, me.bonus_action_available, me.reaction_available = True, True, True
    return me


def _legal(engine):
    return {c.display_name for c in engine.legal_candidates()}


def _use(engine, name, target=FOE):
    # Reviewed hands change c18f4990: ready the requested weapon legally.
    from tests.equipment_readiness import ready_weapon
    base_name, separator, aim = name.rpartition(' at ')
    requested = base_name if separator else name
    ready_weapon(engine, requested, ME)
    matches = [c for c in engine.legal_candidates() if c.display_name == name
               or (c.display_name.partition(" — ")[0] == name
                   and c.display_name.partition(" — ")[2].startswith(("Hits allies too", "Allies you can choose")))]
    assert matches, f"{name!r} is not a legal action; legal: {sorted(_legal(engine))}"
    candidate = matches[0]
    before = len(engine.events)
    engine.execute_intent(ActionIntent(intent_id=f"i-{name}", decision_id=candidate.decision_id, candidate_id=candidate.candidate_id,
                                       state_version=candidate.state_version, actor_id=ME,
                                       target_ids=candidate.target_ids or ((target,) if target else ()), destination=candidate.destination))
    return engine.events[before:]


def _bite(engine):
    """The foe already bears the caster's Bite."""
    engine._apply_condition(engine.state.actors[FOE], mark_condition_id("Bite", ME), "test:bite", ME, expires_on="UNTIL_REMOVED")


def _cast(aspect, talents, name, kit, *, dc=16, cl=10, foe_at=(4, 6), foe_hp=None, marked=False, target=FOE, bundle=None):
    engine = _engine(bundle or _bundle(aspect, talents, kit, cl=cl, dc=dc), foe_at=foe_at, foe_hp=foe_hp)
    if marked:
        _bite(engine)
    events = _use(engine, name, target)
    return engine, events


def _payloads(events, event_type):
    return [getattr(e, "payload", None) or {} for e in events if e.event_type == event_type]


def _foe(engine):
    return engine.state.actors[FOE]


def _me(engine):
    return engine.state.actors[ME]


def _conditions(actor):
    return {c.condition_id.removeprefix("condition:") for c in actor.conditions.values()}


def _modifiers(actor):
    return [(m.target_field, m.value) for m in actor.modifiers.values()]


def _resource(actor, suffix):
    return next(value for key, value in actor.resources.items() if key.endswith(suffix))


def _damage_expressions(events):
    return [payload.get("expression") for payload in _payloads(events, "DAMAGE_ROLLED")]


def _axes_cast(talents, name, **kw):
    return _cast(AXES, [HEWING, *talents], name, AXE_KIT, **kw)
