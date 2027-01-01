"""Printed ranges and movement direction in the ability records and in combat."""
import json
import re
from functools import lru_cache
from pathlib import Path

import pytest

import combat.factory_compiler as factory_compiler
from combat import typed_executor, typed_reactions, zones
from combat.factory_compiler import compile_character
from combat.gate2_engine import Gate2Engine
from combat.gate2_runtime_models import ActionIntent, Position
from combat.gate4_engine import Gate4ControllerEngine
from tests import test_forced_movement_reactions as pushes
from tests import test_zones
from tests.generic_reactions_support import FOE, foe_bundle
from tools import typed_mechanics_helpers as bible_helper

ROOT = Path(__file__).resolve().parents[1]
ME = "actor:factory.pulls"
FAIL, PASS = 50, -40  # technique save DC that makes the foe fail / succeed every save
KIT = {"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon.fu", "name": "Fu (Short Axe)", "quantity": 1}]}}
CHAINS, VOID, TALISMANS, EARTH = ("tianxia.aspect.chains", "tianxia.aspect.void", "tianxia.aspect.talismans", "tianxia.aspect.earth")
CHAIN_COUNTER, CHAIN_ARMOR = "tianxia.talent.chains.grappling_chain_chain_counter_lash#chain_counter", "tianxia.talent.chains.chain_armor_rescue_line_chain_the_door_chain_script_seal#chain_armor"
COLLAPSING_GAP, DEEP_ROOT_STANCE = "tianxia.talent.void.core_void_nullification#collapsing_gap", "tianxia.talent.earth.deep_root_stance_body_bonus_action"
EMBER, BINDING = "tianxia.talent.talismans.common_formulae_each_talent_teaches_1_formula#ember_talisman", "tianxia.talent.talismans.advanced_crafting_battle_stroke_uncommon_formulae#binding_talisman"


# ------------------------------------------------------------------------------------------------------- harness


@lru_cache(maxsize=1)
def _authority() -> dict:
    return json.loads(factory_compiler.TYPED_AUTHORITY.read_bytes())["mechanics"]


@lru_cache(maxsize=1)
def _printed() -> dict:
    return json.loads((ROOT / "authority" / "typed_mechanics" / "rules_text.json").read_bytes())


def _sheet(aspect: str, talents: list[str], *, dc: int = 16) -> dict:
    return {
        "identity": {"proficiency_bonus": 4, "cultivation_level": 10, "path": "Body Refining", "key_ability": "STR"},
        "ability_scores_and_statistics": {
            "abilities": [{"ability": a, "score": 16, "modifier": 3} for a in ("STR", "DEX", "CON", "INT", "WIS", "CHA")],
            "primary_resource": {"name": "Stamina", "maximum": 60}, "armor_class": {"base_value": 14}, "hit_points": {"maximum": 80},
            "speed": {"walking_ft": 30}, "technique_save_dc": dc, "technique_attack_bonus": 8,
        },
        "path_and_subpath": {"path_record_ids": ["tianxia.path.qi_cultivation"]},
        "equipment": [KIT],
        "aspects_and_talents": {"aspect_record_ids": [aspect], "learned_talent_record_ids": list(talents),
                                "automatic_aspect_component_record_ids": []},
    }


def _bundle(aspect: str, talents: list[str], *, dc: int = 16, **kwargs) -> dict:
    return compile_character(_sheet(aspect, talents, dc=dc), actor_id=ME, **kwargs)


def _engine(bundle: dict, *, foe_at: tuple[int, int]) -> Gate4ControllerEngine:
    """The caster at 3,6 on its own turn (every action ready), the foe at ``foe_at`` with an AC nothing misses."""
    engine = Gate4ControllerEngine(ROOT, match_seed="PULLS", typed_bundles=(bundle, foe_bundle(cl=bundle["cl"])),
                                   roster_setup={"primary_actor_ids": [ME, FOE], "team_by_actor": {ME: "team:a", FOE: "team:b"},
                                                 "starting_positions": {ME: {"x": 3, "y": 6}, FOE: {"x": foe_at[0], "y": foe_at[1]}}})
    engine.state.current_slot_index = engine.state.initiative_order.index(ME)
    engine.state.current_actor_id = ME
    engine._system_start_turn()
    engine.state.actors[FOE].armor_class = -50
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
    foe = engine.state.actors[FOE]
    return foe.position.x, foe.position.y


# ------------------------------------------------------------------------------------------------ bug 1: pulls


def test_collapsing_gap_pulls_toward_the_centre_and_stops_on_it():
    """"Pull the creature up to 20 feet toward the center" of the 20-foot sphere it is aimed at.  The pull is measured from the
    point the sphere is aimed at, not from the caster, and a creature that reaches the centre stops there."""
    for aim, foe_at, dc, expected in (
        ((8, 6), (11, 6), FAIL, (8, 6)),   # 15 feet from the centre, pulled up to 20: it arrives (the caster is on the far side)
        ((13, 6), (11, 6), FAIL, (13, 6)),  # the centre lies beyond the foe: pulled away from the caster, toward the centre
        ((9, 5), (11, 6), FAIL, (9, 5)),   # diagonal: one step each way, then along the column
        ((8, 6), (11, 6), PASS, (10, 6)),  # a successful save pulls 5 feet
    ):
        engine = _engine(_bundle(VOID, [COLLAPSING_GAP], dc=dc), foe_at=foe_at)
        engine.grid.qi_hazard.clear()  # Isolate the intended centre/distance geometry.
        events = _use(engine, "Collapsing Gap", aim=aim)
        assert "MOVEMENT_COMMITTED" in _kinds(events), (aim, foe_at, dc)
        assert _at(engine) == expected, (aim, foe_at, dc)


def test_a_zone_trigger_pulls_toward_the_centre_of_its_zone():
    """Cyclone Prison and Gate of the Inner Sea leave zones that pull "toward the center": a zone's trigger has no aim point of its
    own, so the zone's centre is what the pull is measured from (combat/zones._run)."""
    engine = test_zones._engine()
    test_zones._cast(engine, "Ashfall", Position(x=13, y=6))
    [zone] = zones.typed_zones(engine)
    foe = engine.state.actors[FOE]
    foe.position = Position(x=16, y=6)
    pull = {"id": "test:pull", "name": "Pull", "effects": [{"type": "forced_movement", "applies_to": "target", "distance_ft": 10,
                                                            "direction": "toward_center", "evidence": "pulled 10 feet toward the center"}]}
    zones._run(engine, zone, foe, pull, "test")
    assert (foe.position.x, foe.position.y) == (14, 6)  # the owner is at 3,6: an undirected push would have run it out to 18,6


def _pusher(engine: Gate2Engine, *, caster: tuple[int, int], centre: tuple[int, int] | None) -> typed_executor.Context:
    engine.state.actors[pushes.ALLY].position = Position(x=0, y=0)  # out of the way
    engine.state.actors[FOE].position = Position(x=caster[0], y=caster[1])
    actor = engine.state.actors[FOE]
    action = next(engine.action_catalog[a] for a in actor.action_ids)
    typed = {"numbers": {}, "effects": []}
    if centre:
        typed["_area_centre"] = centre
    return typed_executor.Context(engine, actor, action, None, typed, [], None, {})


@pytest.mark.parametrize("pull, centred, caster, centre, expected", [
    # the target stands at 9,6 and is moved up to four squares
    (True, True, (12, 6), (6, 6), (6, 6)),    # toward the centre: arrives after three squares, and stops there
    (True, False, (12, 6), (6, 6), (11, 6)),  # toward the caster instead (the same row, no centre asked for): stops against it
    (False, True, (2, 6), (12, 6), (5, 6)),   # away from the centre (east of it): four squares west, past the caster's side
    (False, False, (2, 6), (12, 6), (13, 6)),  # away from the caster (west of it): four squares east, through the centre
    (True, True, (12, 6), None, (11, 6)),     # centred, but the effect has no centre (a line, a cone, one target): the caster
])
def test_a_push_or_pull_aims_at_the_caster_or_the_centre_of_the_area(pull, centred, caster, centre, expected):
    engine = pushes._engine([])
    engine.grid.qi_hazard.clear()  # Isolate direction and distance from damaging terrain.
    ctx = _pusher(engine, caster=caster, centre=centre)
    target = engine.state.actors[pushes.REACTOR]
    target.position = Position(x=9, y=6)
    typed_executor._push(ctx, target, 20, pull=pull, centred=centred)
    assert (target.position.x, target.position.y) == expected


def test_a_pull_stops_when_it_reaches_the_creature_pulling():
    engine = pushes._engine([])
    ctx = _pusher(engine, caster=(6, 6), centre=None)
    target = engine.state.actors[pushes.REACTOR]
    target.position = Position(x=9, y=6)
    typed_executor._push(ctx, target, 30, pull=True)  # six squares asked, the caster stands three away
    assert (target.position.x, target.position.y) == (7, 6)  # ... and its square is taken


# ---------------------------------------------- bug 1: the build reads the direction from the printed words


def _forced_movement_rows(node):
    if isinstance(node, dict):
        if node.get("type") == "forced_movement":
            yield node
        for child in node.values():
            yield from _forced_movement_rows(child)
    elif isinstance(node, list):
        for child in node:
            yield from _forced_movement_rows(child)


def test_no_row_that_says_pull_toward_or_away_from_you_or_the_centre_says_the_opposite():
    checks = ((r"\btowards? (?:you|yourself)\b", "toward"), (r"\baway from (?:you|yourself)\b", "away"),
              (r"\btowards? (?:the|that|this) (?:[a-z0-9]+ ){0,4}?(?:center|centre)\b", "toward_center"),
              (r"\baway from (?:the|that|this) (?:[a-z0-9]+ ){0,4}?(?:center|centre|origin)\b", "away_center"))
    wrong = []
    for mid, mechanic in _authority().items():
        for row in _forced_movement_rows(mechanic):
            words, direction = " ".join(str(row.get("evidence") or "").lower().split()), row.get("direction")
            if " or toward" in words or "push" in words and "pull" in words:
                continue  # two anchors, or a choice of pushing or pulling: left open on purpose
            wrong += [(mid, words, direction) for pattern, want in checks if re.search(pattern, words) and direction != want]
    assert not wrong, wrong[:6]


@pytest.mark.parametrize("mid, expected", [
    ("tianxia.talent.chains.grappling_chain_chain_counter_lash#chain_counter", {"toward"}),
    ("tianxia.talent.void.core_void_nullification#collapsing_gap", {"toward_center"}),
    ("tianxia.subpath.qi.black_sea_leviathan_womb.feature.gate_of_the_inner_sea", {"toward_center"}),
    ("TAL_CHAINS_CHAIN_LASH_BASE", {"toward", "away"}),
    ("AIR_BASE_WIND_LASH", {"toward", "away"}),  # the Air review (sw-air) made its object-moving Scatter row a rider
])
def test_the_pulls_the_hunt_named_are_typed_as_pulls(mid, expected):
    assert {row.get("direction") for row in _forced_movement_rows(_authority()[mid])} == expected


# ----------------------------------------------------- bug 7: "reduce forced movement" is not free movement


def test_ember_talisman_is_a_ranged_attack():
    """"Range: 60 feet" was never read, so the attack had no range (5 feet), was legal only against an adjacent creature and counted
    as a melee attack to every reaction and AC bonus that asks."""
    bundle = _bundle(TALISMANS, [EMBER], dc=FAIL)
    assert next(row for row in bundle["action_catalog"] if row["display_name"] == "Ember Talisman")["range_ft"] == 60
    for guard, hits in (("armor_class_vs_melee", True), ("armor_class_vs_ranged", False)):
        engine = _engine(bundle, foe_at=(11, 6))  # 40 feet away
        engine.typed_actor_ids = {*engine.typed_actor_ids, FOE}  # the engine asks a typed creature's AC guards (typed_reactions.on_attack_hit)
        foe = engine.state.actors[FOE]
        engine._add_modifier(foe, "test:guard", guard, "ADD", 200, "SELF", expires_on="UNTIL_REMOVED")  # a guard against one kind only
        events = _use(engine, "Ember Talisman")
        rolled = next(e for e in events if e.event_type == "ATTACK_ROLLED")
        assert rolled.payload["natural_result"] != 20  # (a natural 20 hits through any guard: the seed above rolls a 7)
        assert ("DAMAGE_COMMITTED" in _kinds(events)) is hits, guard  # a ranged attack ignores the melee guard, and meets the other
        assert ("PASSIVE_TRIGGERED" in _kinds(events)) is not hits, guard


def test_binding_talisman_reaches_thirty_feet_and_no_farther():
    bundle = _bundle(TALISMANS, [BINDING], dc=FAIL)
    assert next(row for row in bundle["action_catalog"] if row["display_name"] == "Binding Talisman")["range_ft"] == 30
    near = _engine(bundle, foe_at=(9, 6))  # six squares: 30 feet
    events = _use(near, "Binding Talisman")
    assert "SAVE_ROLLED" in _kinds(events) and "typed.restrained" in {c.condition_id.removeprefix("condition:") for c in near.state.actors[FOE].conditions.values()}
    far = _engine(bundle, foe_at=(10, 6))  # 35 feet
    assert "Binding Talisman" not in {c.display_name for c in far.legal_candidates()}


def test_no_printed_range_line_is_left_untyped():
    """Every "Range: N feet" the printed text gives an ability is its range.  (Daemonic Cultivation's base abilities are separate
    records now, each carrying its own printed range when it prints one.)"""
    import re

    printed_range = re.compile(r"^[ \t]*Range:[ \t]*(\d+)[ \t]*(?:feet|ft)\b", re.I | re.M)
    untyped = {mid for mid, mechanic in _authority().items()
               if mechanic.get("range") is None and printed_range.search(_printed().get(mid) or "")}
    assert untyped == set(), untyped


def test_a_second_cost_line_does_not_close_the_header_before_its_range():
    """Explosive Pill prints an Ingredient "Cost:" and then a Refinement "Cost:" above its Action Type, Range and Area."""
    mechanic = _authority()["tianxia.talent.alchemy.explosive_pill_recipe_volatile"]
    assert mechanic["range"]["feet"] == 90
    assert mechanic["area"]["shape"] == "sphere" and mechanic["area"]["size_ft"] == 20


_range_header = re.compile(r"\*\*Range:\*\*[ \t]*([^\n]+)")
_printed_feet = re.compile(r"(\d+)\s*(?:feet|ft)\b", re.I)


@lru_cache(maxsize=1)
def _bible_range_rows() -> list[tuple[str, str, tuple[str, int], dict]]:
    """(mechanic id, printed Range value, printed kind/feet, typed range row) for every comparable mechanic.

    Comparable means: the pinned Bible entry resolves and its first **Range:** header leads with "N feet/ft"
    (kind "feet"), "Touch" (5 feet) or "Self" (0 feet), and the typed row's range kind is one of those three.
    Rows with no pinned Bible entry, no Range header, a compound printed value (an alternative reach joined
    by "or", a span, a mile) or no typed feet/touch/self kind to compare against are skipped, not passed.
    """
    texts = bible_helper.source_texts()
    rows = []
    for mid, mechanic in _authority().items():
        resolved = bible_helper.resolve_bible(mid, texts.get(mid, ""))
        if resolved is None:
            continue
        match = _range_header.search(resolved[0])
        if not match:
            continue
        printed = match.group(1).split(" | ")[0].strip().rstrip("|").strip()
        feet = _printed_feet.match(printed)
        touch = re.match(r"Touch\b", printed, re.I)
        self_match = re.match(r"Self\b", printed, re.I)
        if feet:
            want, lead_end = ("feet", int(feet.group(1))), feet.end()
        elif touch:
            want, lead_end = ("touch", 5), touch.end()
        elif self_match:
            want, lead_end = ("self", 0), self_match.end()
        else:
            continue
        if re.search(r"\bor\b[^()]*?(?:\d+\s*(?:feet|ft)\b|Touch\b|Self\b|Melee reach\b)", printed[lead_end:], re.I):
            continue  # compound value: the printed header names an alternative reach (Touch or 30 ft, 30 ft or Melee reach)
        typed = mechanic.get("range") or {}
        if typed.get("kind") not in ("feet", "touch", "self"):
            continue
        rows.append((mid, printed, want, typed))
    return rows


# Recorded 2026-12-10 (COVMAP2R evidence): printed-vs-typed disagreements to fix in the typed
# data, one lane each. A new disagreement fails this test; fixing one removes it from this set in
# the same change. Compound printed values (Touch or 30 ft) are skipped in _bible_range_rows.
_KNOWN_BIBLE_RANGE_MISMATCHES = {
    "tianxia.talent.chakra_imbuement.living_circuit_armory",  # choose bearers within 30 feet in the extra-target step
    "tianxia.talent.chakra_imbuement.living_stone_rampart",  # touch the charged item, then emanate from the user
    "tianxia.talent.predator.no_den_in_the_world",  # the user's scent extends the existing hunt on its marked quarry
    "TAL_GRAVITY_WEIGHT_SHIFT_BASE",
    "tianxia.talent.equipment.mirror_bright_armor_guard",  # itself first; the ally within 30 feet is its extra target
    "tianxia.subpath.qi.mercurial_cultivator.feature.quicksilver_step",  # its own 60-foot teleport: aimed at a square, not at a target
    "tianxia.tradition.spirit.law_of_near_and_far.feature.collapse_the_interval",  # its own 120-foot teleport
    "tianxia.subpath.qi.ten_thousand_sword_array_cultivator.feature.sword_seed",  # prints Touch for binding a real sword only
    "tianxia.subpath.qi.incense_cultivator.feature.incense_pavilion",  # a ritual laid before the fight, around its user
    "tianxia.subpath.qi.onmyoji.feature.spirit_ward",  # the same
    "tianxia.talent.blacksmith.seven_hammer_revision_quench",  # a Reaction: its rule row holds the 30 feet
    "tianxia.subpath.qi.sigil_scribe.feature.sigil_array",  # its array asks for its place itself, within the printed 60 feet
    "tianxia.subpath.qi.sigil_scribe.feature.breathing_sigil",  # Touch is for making it, hours before the fight
    "tianxia.subpath.qi.sigil_scribe.feature.stored_technique",  # the same
    "tianxia.subpath.qi.soul_bound_artifact_cultivator.feature.bind_the_living_treasure",  # the same
    "tianxia.subpath.qi.soul_collateral_contract_cultivator.feature.major_soul_covenant",  # the same
    "tianxia.subpath.qi.tea_sage_cultivator.feature.ceremony_of_honest_steam",  # a ritual laid before the fight, around its user
    "tianxia.subpath.qi.venomous_poison_cultivator.feature.venomous_incarnation",  # a form of its user; the 30 feet belong to Venom Possession inside it
    "tianxia.subpath.qi.yin_yang_cultivator.feature.balanced_flow",  # a stance; Touch belongs to Restorative Palm inside it
    "tianxia.talent.wax.hundred_seal_conflagration_wick_talent",  # its seals burn within the printed 90 feet of its user, who sets them off
    "tianxia.talent.earth.turn_the_mountain_over",  # a wall within the printed 120 feet falls; the 30 is the length of its fall
    "tianxia.talent.source.wake_the_jade_fault",  # from a Seal within the printed 150 feet runs a 90-foot line
    "tianxia.tradition.spirit.candlemaker.feature.thousand_year_lantern",  # measured from the Lantern, which its user carries
    "tianxia.talent.primal_chaos.call_a_shape",  # the Shape's square is asked for inside the summon, within the printed 60 feet
    "tianxia.talent.primal_chaos.reshape",  # the same, for the new form's square
    "tianxia.talent.primal_chaos.seven_days_in_one_breath",  # acts on the Shape within the printed 60 feet; the summon holds the reach
    "tianxia.talent.primal_chaos.wear_the_nothing",  # the same
    "tianxia.talent.primal_chaos.the_guest_who_was_here_first",  # the Guest's square is asked for inside the summon, within the printed 60 feet
    "tianxia.talent.primal_chaos.a_handful_of_nothing",  # the object is kneaded in the user's own hands; Touch would ask for an ally
}


def test_the_typed_range_is_the_range_the_pinned_bible_prints():
    """The typed range kind and feet are the ones the pinned Bible entry's Range header prints."""
    rows = _bible_range_rows()
    assert rows, "no comparable Bible Range rows: the pinned Bible reader resolved nothing"
    def same_range(want, typed):
        actual = (typed.get("kind"), typed.get("feet"))
        return actual == want or (want == ("touch", 5) and actual == ("feet", 5))

    mismatches = [(mid, printed, f"{typed.get('kind')}/{typed.get('feet')}")
                  for mid, printed, want, typed in rows
                  if not same_range(want, typed)]
    found = {mid for mid, _, _ in mismatches}
    assert found == _KNOWN_BIBLE_RANGE_MISMATCHES, {
        "new mismatches": [m for m in mismatches if m[0] not in _KNOWN_BIBLE_RANGE_MISMATCHES],
        "now matching (remove from the pin)": sorted(_KNOWN_BIBLE_RANGE_MISMATCHES - found),
    }
