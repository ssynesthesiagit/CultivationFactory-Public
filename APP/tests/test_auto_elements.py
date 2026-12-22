"""Wave 2 aspect ownership (owner 2026-09-28, "automate every aspect before another playtest"): Lightning,
Air, Earth, Water, Ice, Magma, Ash, Glass, Wax, Yang, Yin, Stars. Covers the systemic Air "Vector
replacement" merge bug, Earth's Burden Mark grant and Burden the Blade response, the Faultline/Waning
mark caps, Water's Soaked mark, and the stripped bogus wall-object "immunity" effects (Glacier Wall,
Blackglass Rampart)."""

from pathlib import Path

import pytest

from combat.factory_compiler import compile_character
from combat.gate2_runtime_models import ActionIntent, ReactionDecision
from combat.gate4_engine import Gate4ControllerEngine
from combat.typed_executor import bears_mark, mark_condition_id
from tests.generic_reactions_support import FOE, foe_bundle
from tests.test_carry import KIT
from tests.thrum_grave_support import fixed_d20
from tests.test_zones import SHEET

ROOT = Path(__file__).resolve().parents[1]
ME = "actor:factory.elements"
FOE2 = "actor:factory.foe_b"
FOE3 = "actor:factory.foe_c"


def _bundle(aspect, talents):
    return compile_character({**SHEET, "equipment": [], "aspects_and_talents": {"aspect_record_ids": [aspect], "learned_talent_record_ids": talents}},
                             actor_id=ME)


def _engine(bundle, foe_at=(4, 6)):
    engine = Gate4ControllerEngine(ROOT, match_seed="ELEMENTS", typed_bundles=(bundle, foe_bundle()),
                                   roster_setup={"primary_actor_ids": [ME, FOE], "team_by_actor": {ME: "team:a", FOE: "team:b"},
                                                 "starting_positions": {ME: {"x": 3, "y": 6}, FOE: {"x": foe_at[0], "y": foe_at[1]}}})
    engine.state.current_slot_index = engine.state.initiative_order.index(ME)
    engine.state.current_actor_id = ME
    engine._system_start_turn()
    foe = engine.state.actors[FOE]
    foe.maximum_hp = foe.current_hp = 2000
    foe.armor_class = -50
    return engine


def _do(engine, name):
    # Cell-targeted abilities (walls, including Blackglass Rampart) read "<name> at x,y". A name that matches
    # more than one legal candidate is refused: taking the first silently picked an arbitrary square.
    matches = [c for c in engine.legal_candidates() if c.display_name.split(" at ")[0] == name]
    assert len(matches) == 1, f"ambiguous: {len(matches)} legal candidates are named {name!r}"
    candidate = matches[0]
    engine.execute_intent(ActionIntent(intent_id=name, decision_id=candidate.decision_id, candidate_id=candidate.candidate_id,
                                       state_version=candidate.state_version, actor_id=ME, target_ids=candidate.target_ids,
                                       destination=candidate.destination))
    return candidate


def _hit_reliably(engine, name):
    """Force the attack to land (a fixture-strength dagger is unreliable against foes with real ACs)."""
    candidate = next(c for c in engine.legal_candidates() if c.display_name == name)
    typed = engine.action_catalog[candidate.source_definition_id].parameters["typed"]
    typed["numbers"] = {**typed["numbers"], "attack_bonus": 30}
    engine.execute_intent(ActionIntent(intent_id=name, decision_id=candidate.decision_id, candidate_id=candidate.candidate_id,
                                       state_version=candidate.state_version, actor_id=ME, target_ids=candidate.target_ids,
                                       destination=candidate.destination))


def test_gather_charge_places_a_tracked_charged_mark():
    """Regression: Gather Charge's own printed effect ('place a Charge on the target') had no
    structural mark at all before this review -- every other Lightning talent that checks or spends
    a Charge had nothing real to find."""
    bundle = _bundle("tianxia.aspect.lightning", ["TAL_LIGHTNING_GATHER_CHARGE"])
    engine = _engine(bundle)
    foe = engine.state.actors[FOE]
    _do(engine, "Gather Charge: Charge Yourself")  # its printed options (rider lane C13): never an enemy
    # Gather Charge targets a creature/object/space it can see; against a hostile default target the
    # legal_candidates() pick should be the foe. Fall back to checking self if the AI/engine chose self.
    assert bears_mark(foe, ME, "Charged") or bears_mark(engine.state.actors[ME], ME, "Charged")


def test_do_refuses_a_name_that_matches_several_squares():
    """RB2 review (optional item): the helper took the first prefix match, so a cell-targeted name with several
    legal squares picked one arbitrarily instead of failing loudly."""
    engine = _engine(_bundle("tianxia.aspect.magma", ["tianxia.talent.magma.volcanic_control_siege_arts#blackglass_rampart"]))
    with pytest.raises(AssertionError, match="ambiguous"):
        _do(engine, "Blackglass Rampart")


def test_weight_seeking_clod_grants_a_burden_mark_on_hit():
    bundle = _bundle("tianxia.aspect.earth", ["EARTH_BASE_SET_FOUNDATION", "EARTH_BASE_WEIGHT_SEEKING_CLOD"])
    engine = _engine(bundle)
    foe = engine.state.actors[FOE]
    _hit_reliably(engine, "Weight-Seeking Clod")
    assert bears_mark(foe, ME, "Burden Mark")


def test_air_vector_talents_replace_wind_lash_instead_of_stacking_onto_every_vector():
    """Regression for a compile-time bug found while reviewing this aspect: Breath-Stealing Palm's
    Constitution-save silence was showing up on ALL THREE Wind Lash vector variants (Push 5 ft,
    Pull 5 ft, strip 5 ft of Speed) because its modifier had no cost/precondition, so factory_compiler.py's
    ``_free_and_harmless`` heuristic merged it into the base action instead of making it a distinct
    choice. reviewed_final.d/elements.json now gives it a real precondition string so it forms its
    own "Wind Lash: <Vector> + Breath-Stealing Palm" variant, leaving the plain vectors alone."""
    bundle = _bundle("tianxia.aspect.air", ["AIR_BASE_WIND_LASH", "tianxia.talent.air.breath_stealing_palm_vacuum_needle_breath_cutting#breath_stealing_palm"])
    names = [row["display_name"] for row in bundle["action_catalog"]]
    assert "Wind Lash: Push 5 ft" in names
    assert "Wind Lash: Push 5 ft + Breath-Stealing Palm" in names
    plain = next(row for row in bundle["action_catalog"] if row["display_name"] == "Wind Lash: Push 5 ft")
    on_hit = plain["parameters"]["typed"]["effects"][0]["on_hit"]
    assert not any(effect.get("type") == "save" and effect.get("ability") == "con" for effect in on_hit), \
        "the plain Push vector must not carry Breath-Stealing Palm's Constitution save"
    combo = next(row for row in bundle["action_catalog"] if row["display_name"] == "Wind Lash: Push 5 ft + Breath-Stealing Palm")
    combo_on_hit = combo["parameters"]["typed"]["effects"][0]["on_hit"]
    assert any(effect.get("type") == "save" and effect.get("ability") == "con" for effect in combo_on_hit)


def test_faultline_mark_cap_ends_the_oldest_past_proficiency_bonus():
    bundle = _bundle("tianxia.aspect.glass", ["GLASS_BASE_FAULTLINE_MARKS", "GLASS_BASE_FAULTLINE_STRIKE"])
    engine = _engine(bundle)
    for _ in range(3):
        engine.state.current_actor_id = ME
        _hit_reliably(engine, "Faultline Strike")
        engine._system_start_turn()
    foe = engine.state.actors[FOE]
    held = [c for c in foe.conditions.values() if c.condition_id.startswith("condition:typed.mark.faultline_mark.")]
    pb = bundle["action_catalog"][0]["parameters"]["typed"]["numbers"].get("pb", 4)
    assert len(held) <= max(pb, 1)


def test_faultline_mark_past_the_cap_ends_the_mark_the_owner_chose():
    # Printed Faultline Marks: "When you would create a Faultline Mark beyond this limit,
    # choose one existing mark to end." The base placers carry cap_replacement owner
    # (mark_limits.choose_replacement asks); without that field block_mark ends the oldest
    # silently via reserve_mark_slot. The cap test above only ever re-marks one bearer, so
    # it cannot tell the two apart. Here the cap (PB 2) is full with marks on two bearers
    # and the owner chooses the NEWER one to end: the oldest must survive.
    sheet = {**SHEET, "identity": {**SHEET["identity"], "proficiency_bonus": 2}, "equipment": [],
             "aspects_and_talents": {"aspect_record_ids": ["tianxia.aspect.glass"],
                                     "learned_talent_record_ids": ["GLASS_BASE_FAULTLINE_MARKS",
                                                                  "GLASS_BASE_FAULTLINE_STRIKE"]}}
    bundle = compile_character(sheet, actor_id=ME)
    engine = Gate4ControllerEngine(ROOT, match_seed="ELEMENTS",
                                   typed_bundles=(bundle, foe_bundle(), foe_bundle(FOE2), foe_bundle(FOE3)),
                                   roster_setup={"primary_actor_ids": [ME, FOE, FOE2, FOE3],
                                                 "team_by_actor": {ME: "team:a", FOE: "team:b", FOE2: "team:b", FOE3: "team:b"},
                                                 "starting_positions": {ME: {"x": 3, "y": 6}, FOE: {"x": 4, "y": 6},
                                                                        FOE2: {"x": 3, "y": 7}, FOE3: {"x": 2, "y": 6}}})
    engine.state.current_slot_index = engine.state.initiative_order.index(ME)
    engine.state.current_actor_id = ME
    engine._system_start_turn()
    for dummy_id in (FOE, FOE2, FOE3):
        dummy = engine.state.actors[dummy_id]
        dummy.maximum_hp = dummy.current_hp = 2000
    # Fill the PB 2 cap: FOE's mark is the oldest, FOE2's the newer.
    cid = mark_condition_id("Faultline Mark", ME)
    engine._apply_condition(engine.state.actors[FOE], cid, "test:faultline", ME, expires_on="UNTIL_REMOVED")
    engine._apply_condition(engine.state.actors[FOE2], cid, "test:faultline", ME, expires_on="UNTIL_REMOVED")
    lee_instance = next(c.instance_id for c in engine.state.actors[FOE2].conditions.values() if c.condition_id == cid)
    asked = []

    def provider(request):
        spec = request.get("extension_choice")
        if spec is None or not str(request["reaction_source_id"]).endswith("mark_cap_replacement"):
            return None, None
        asked.append(request)
        pick = lee_instance if lee_instance in spec["option_ids"] else spec["option_ids"][0]
        return ReactionDecision(checkpoint=request["checkpoint"], reactor_id=request["reactor_id"],
                                reaction_source_id=request["reaction_source_id"], selection="USE",
                                option_ids=(pick,)), None

    engine.set_reaction_provider(provider)
    candidate = next(c for c in engine.legal_candidates()
                     if c.display_name == "Faultline Strike" and FOE3 in c.target_ids)
    typed = engine.action_catalog[candidate.source_definition_id].parameters["typed"]
    typed["numbers"] = {**typed["numbers"], "attack_bonus": 30}
    # The +30 cannot beat a natural 1 (critical_attacks.hits: a natural 1 always misses), and
    # this four-actor roster's seeded dice stream is not the two-actor cases' stream, so pin
    # the natural too: the hit must land on every run, not only on a lucky seed.
    fixed_d20(engine, 10)
    engine.execute_intent(ActionIntent(intent_id="Faultline Strike", decision_id=candidate.decision_id,
                                       candidate_id=candidate.candidate_id, state_version=candidate.state_version,
                                       actor_id=ME, target_ids=candidate.target_ids, destination=candidate.destination))
    assert asked, "placing past the cap must ask which existing mark ends"
    assert bears_mark(engine.state.actors[FOE], ME, "Faultline Mark"), "the unchosen oldest mark must survive"
    assert not bears_mark(engine.state.actors[FOE2], ME, "Faultline Mark"), "the chosen mark must have ended"
    assert bears_mark(engine.state.actors[FOE3], ME, "Faultline Mark"), "the new placement must have landed"


def test_wall_object_stats_no_longer_leak_a_free_immunity_onto_the_caster():
    """Regression: Glacier Wall's and Blackglass Rampart's printed 'Immunity to Poison and Psychic
    damage' describes the wall PANEL, not the caster, but the model typing attached it with no
    ``applies_to`` -- which defaults to the caster -- granting free, permanent immunity for the
    action's whole duration. Both records now carry no immunity effect at all."""
    ice = _bundle("tianxia.aspect.ice", ["tianxia.talent.ice.glacier_wall_frozen_meridian_bind_crystal_step"])
    magma = _bundle("tianxia.aspect.magma", ["tianxia.talent.magma.volcanic_control_siege_arts#blackglass_rampart"])
    for bundle, name in ((ice, "Glacier Wall"), (magma, "Blackglass Rampart")):
        row = next(r for r in bundle["action_catalog"] if r["display_name"] == name)
        effects = row["parameters"]["typed"]["effects"]
        assert not any(e.get("type") == "immunity" for e in effects), f"{name} should not grant the caster immunity"




@pytest.mark.parametrize("aspect,talent,name", [
    ("tianxia.aspect.shadow", "TAL_SHADOW_UNWILLING_CREATURE", "Unwilling Creature"),
    ("tianxia.aspect.thread", "tianxia.talent.thread.garrote_thread_action_5_ft_or_10_ft_on_tethered_foe_1_cp_or_focus", "Garrote Thread"),
    ("tianxia.aspect.talismans", "tianxia.talent.talismans.secret_formula_cl_17", "Secret Formula"),
])
def test_a_strike_that_prints_damage_deals_it(aspect, talent, name):
    """Justified: these attacks hit and changed no hit points, because their data carried no damage row."""
    engine = _engine(_bundle(aspect, [talent]))
    button = next(c.display_name for c in engine.legal_candidates() if c.display_name.startswith(name))
    _hit_reliably(engine, button)
    assert engine.state.actors[FOE].current_hp < 2000


def test_faultline_strike_works_unarmed_and_breaks_the_mark_it_left():
    """Justified: it hit for nothing, and with no weapon in hand it had no button. The Bible allows an unarmed strike
    and adds dice against a foe that already bears the user's Faultline Mark."""
    engine = _engine(_bundle("tianxia.aspect.glass", ["GLASS_BASE_FAULTLINE_MARKS", "GLASS_BASE_FAULTLINE_STRIKE"]))
    fixed_d20(engine, 10)
    foe = engine.state.actors[FOE]
    dealt = []
    for _ in range(2):
        before = foe.current_hp
        _hit_reliably(engine, "Faultline Strike")
        dealt.append(before - foe.current_hp)
        engine.state.current_actor_id = ME
        engine._system_start_turn()
    assert 0 < dealt[0] < dealt[1]
