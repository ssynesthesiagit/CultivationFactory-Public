"""Hunt 3 (2026-09-29), bugs 1, 7 and 8: pulls that ran as pushes, "reduce forced movement" typed as free movement, and ranges the
parser never read.

1. A forced_movement row without a ``direction`` moves its target away from the caster, and the models' rows have no direction, so
   Chain Counter, Chain Lash, Wind Lash, Cyclone Prison, Collapsing Gap and Gate of the Inner Sea "pulled" by pushing.  The build now
   reads the direction off the printed words (factory_authoring/typed_structure.derive_forced_movement_directions): "toward you" and
   "away from you" are the caster, "toward the center" and "away from the point of origin" are the centre of the area the effect fills
   (combat/typed_executor passes it through as ``_area_centre``; combat/zones does the same for a zone's triggers).
2. "Reduce forced movement affecting you by 10 feet" was typed as ``movement`` and granted free movement (Chain Armor +10 feet, Deep Root
   Stance -5).  The engine reduces a push or pull only in the forced_moved reaction, so the row is now a GM rider
   (typed_structure.movement_that_reduces_forced_movement).
3. Ember Talisman ("Range: 60 feet") and Binding Talisman ("Range: 30 feet, or thrown 20/60 feet") print Rank / Family / Activation lines
   above their Range; every unrecognised header line ended the header, so the range was never read and the attack was classed melee
   (5 feet).  factory_authoring/typed_mechanics.parse_header now knows those lines.

The engine tests run the real authority through the real compiler; the old rows are checked against the build's own passes.
"""

import copy
import json
import re
from functools import lru_cache
from pathlib import Path

import pytest

import combat.factory_compiler as factory_compiler
from combat import typed_executor, typed_reactions, zones
from combat.factory_compiler import compile_character
from combat.gate2_engine import Gate2Engine
from combat.gate2_runtime_content import AN, LEE
from combat.gate2_runtime_models import ActionIntent, Position
from combat.gate4_engine import Gate4ControllerEngine
from factory_authoring import typed_structure
from factory_authoring.typed_mechanics import _range, parse_header, type_mechanic
from tests import test_forced_movement_reactions as pushes
from tests import test_zones

ROOT = Path(__file__).resolve().parents[1]
ME = "actor:factory.pulls"
FAIL, PASS = 50, -40  # technique save DC that makes the foe fail / succeed every save
KIT = {"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon.fu", "name": "Fu (Short Axe)", "quantity": 1}]}}
CHAINS, VOID, TALISMANS, EARTH = ("tianxia.sphere.chains", "tianxia.sphere.void", "tianxia.sphere.talismans", "tianxia.sphere.earth")
CHAIN_COUNTER, CHAIN_ARMOR = "tianxia.talent.chains.chain_counter", "tianxia.talent.chains.chain_armor"
COLLAPSING_GAP, DEEP_ROOT_STANCE = "TAL_VOID_COLLAPSING_GAP", "TAL_EARTH_DEEP_ROOT_STANCE"
EMBER, BINDING = "tianxia.talent.talismans.ember_talisman", "tianxia.talent.talismans.binding_talisman"


# ------------------------------------------------------------------------------------------------------- harness


@lru_cache(maxsize=1)
def _authority() -> dict:
    return json.loads(factory_compiler.TYPED_AUTHORITY.read_bytes())["mechanics"]


@lru_cache(maxsize=1)
def _printed() -> dict:
    return json.loads((ROOT / "authority" / "typed_mechanics" / "rules_text.json").read_bytes())


def _sheet(sphere: str, talents: list[str], *, dc: int = 16) -> dict:
    return {
        "identity": {"proficiency_bonus": 4, "cultivation_level": 10, "path": "Body Refining", "key_ability": "STR"},
        "ability_scores_and_statistics": {
            "abilities": [{"ability": a, "score": 16, "modifier": 3} for a in ("STR", "DEX", "CON", "INT", "WIS", "CHA")],
            "primary_resource": {"name": "Stamina", "maximum": 60}, "armor_class": {"base_value": 14}, "hit_points": {"maximum": 80},
            "speed": {"walking_ft": 30}, "technique_save_dc": dc, "technique_attack_bonus": 8,
        },
        "path_and_subpath": {"path_record_ids": ["tianxia.path.body_refining"]},
        "equipment": [KIT],
        "spheres_and_talents": {"sphere_record_ids": [sphere], "learned_talent_record_ids": list(talents),
                                "automatic_sphere_component_record_ids": []},
    }


def _bundle(sphere: str, talents: list[str], *, dc: int = 16, **kwargs) -> dict:
    return compile_character(_sheet(sphere, talents, dc=dc), actor_id=ME, **kwargs)


def _engine(bundle: dict, *, foe_at: tuple[int, int]) -> Gate4ControllerEngine:
    """The caster at 3,6 on its own turn (every action ready), the foe at ``foe_at`` with an AC nothing misses."""
    engine = Gate4ControllerEngine(ROOT, match_seed="PULLS", typed_bundles=(bundle,),
                                   roster_setup={"primary_actor_ids": [ME, AN], "team_by_actor": {ME: "team:a", AN: "team:b"},
                                                 "starting_positions": {ME: {"x": 3, "y": 6}, AN: {"x": foe_at[0], "y": foe_at[1]}}})
    engine.state.current_slot_index = engine.state.initiative_order.index(ME)
    engine.state.current_actor_id = ME
    engine._system_start_turn()
    engine.state.actors[AN].armor_class = -50
    me = engine.state.actors[ME]
    me.action_available, me.bonus_action_available, me.reaction_available = True, True, True
    return engine


def _use(engine: Gate4ControllerEngine, name: str, *, aim: tuple[int, int] | None = None) -> list:
    """Uses the legal action ``name`` (an area action: the one aimed at ``aim``); returns the events it produced."""
    legal = [c for c in engine.legal_candidates() if c.display_name == name or (aim and c.display_name.startswith(f"{name} at "))]
    if aim:
        legal = [c for c in legal if c.destination is not None and (c.destination.x, c.destination.y) == aim]
    assert legal, f"{name!r} (aim {aim}) is not legal; legal: {sorted({c.display_name for c in engine.legal_candidates()})[:24]}"
    candidate = legal[0]
    before = len(engine.events)
    engine.execute_intent(ActionIntent(intent_id=f"i-{name}", decision_id=candidate.decision_id, candidate_id=candidate.candidate_id,
                                       state_version=candidate.state_version, actor_id=ME,
                                       target_ids=candidate.target_ids or (), destination=candidate.destination))
    return engine.events[before:]


def _kinds(events: list) -> list[str]:
    return [e.event_type for e in events]


def _at(engine: Gate4ControllerEngine) -> tuple[int, int]:
    foe = engine.state.actors[AN]
    return foe.position.x, foe.position.y


# ------------------------------------------------------------------------------------------------ bug 1: pulls


def test_chain_counter_pulls_the_attacker_it_answers_toward_the_holder():
    """"Pull 10 Feet": the attacker two squares away ended three squares farther, pushed 10 feet away from the chain that caught it.
    The pull stops against the holder instead of running on (the holder's square is taken)."""
    options = _authority()[CHAIN_COUNTER]["options"]
    pick = next(i for i, option in enumerate(options) if option["label"] == "Pull 10 Feet")
    for dc, label in ((FAIL, "failed save: 10 feet"), (PASS, "successful save: 5 feet")):
        bundle = _bundle(CHAINS, [CHAIN_COUNTER], dc=dc, reaction_plan={"options": {CHAIN_COUNTER: pick}})
        engine = _engine(bundle, foe_at=(5, 6))  # the holder is at 3,6: the attacker is 10 feet off, inside the reaction's range
        engine.state.current_actor_id = AN
        before = len(engine.events)
        typed_reactions.on_d20_pending(engine, engine.state.actors[AN], "attack")
        events = engine.events[before:]
        assert "REACTION_RESOLVED" in _kinds(events) and "MOVEMENT_COMMITTED" in _kinds(events), label
        assert _at(engine) == (4, 6), label  # pulled toward the holder; a push would have left it at 7,6 (or 6,6)
        assert not engine.state.actors[ME].reaction_available






def _pusher(engine: Gate2Engine, *, caster: tuple[int, int], centre: tuple[int, int] | None) -> typed_executor.Context:
    engine.state.actors[LEE].position = Position(x=0, y=0)  # out of the way
    engine.state.actors[AN].position = Position(x=caster[0], y=caster[1])
    actor = engine.state.actors[AN]
    action = next(engine.action_catalog[a] for a in actor.action_ids)
    typed = {"numbers": {}, "effects": []}
    if centre:
        typed["_area_centre"] = centre
    return typed_executor.Context(engine, actor, action, None, typed, [], None, {})






# ---------------------------------------------- bug 1: the build reads the direction from the printed words


def _direction(evidence: str, text: str = "") -> tuple[str | None, str]:
    return typed_structure.forced_movement_direction(evidence, typed_structure._read(text).lines)








def _mechanic() -> dict:
    row = lambda evidence, **extra: {"type": "forced_movement", "applies_to": "target", "distance_ft": 10, "evidence": evidence, **extra}  # noqa: E731
    return {"mechanic_id": "M", "effects": [{"type": "save", "on_fail": [row("pull the target 10 feet")],
                                             "on_success": [row("push or pull the target 5 feet")]}],
            "options": [{"label": "kept", "effects": [row("pull the target 5 feet", direction="away")]}],
            "modifier": {"effects": [row("Push the target 10 feet away from you")]}}










# ----------------------------------------------------- bug 7: "reduce forced movement" is not free movement


REDUCE = "reduce forced movement affecting you by 10 feet"


def test_chain_armor_and_deep_root_stance_grant_no_movement():
    """Chain Armor granted +10 feet of movement, Deep Root Stance -5: the row was typed ``movement``.

    Neither may hand out free movement. Both forced-movement reductions are resolved at the
    table: Chain Armor uses ``chains_anchor``, and Deep Root Stance uses
    ``earth_responses.earth_forced``. Neither line is a GM reminder.
    """
    for sphere, talent, name, foe_at, still_a_rider in (
            (CHAINS, CHAIN_ARMOR, "Chain Armor", (8, 6), False),
            (EARTH, DEEP_ROOT_STANCE, "Deep Root Stance", (4, 6), False)):
        engine = _engine(_bundle(sphere, [talent]), foe_at=foe_at)  # (the stance is aimed at an adjacent creature)
        me = engine.state.actors[ME]
        speed = me.movement_remaining_ft
        events = _use(engine, name)
        assert "MOVEMENT_GRANTED" not in _kinds(events), name
        assert me.movement_remaining_ft == speed, name
        riders = " / ".join(str((getattr(e, "payload", None) or {}).get("rider")) for e in events if e.event_type == "GM_RIDER")
        assert ("reduce forced movement" in riders.lower()) is still_a_rider, name












# ------------------------------------------------------------------------- bug 8: printed ranges are typed
















