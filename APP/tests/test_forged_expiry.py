"""Forged Techniques' expiry names (hunt 2, bugs 1 and 2, 2026-09-28).

Bug 1: the Severe Hindrance Augment ("a severe condition until the end of its next turn, repeating the save at the end of each
of its turns") copied the bare name END_OF_TARGET_NEXT_TURN out of combat/rules/forged_techniques.json. Nothing in the engine or
combat/effect_endings.py removes that name, so Stunned / Paralyzed / Incapacitated lasted until the target's repeat save
succeeded: a stun-lock. It now states the duration in the words the executor reads (``until_end_of_next_turn``: the end of the
affected creature's next turn).

Bug 2: the Ignore Resistance Augment ("the damage ignores Resistance") became a ``suppress_resistance`` modifier on the target
that expired with the unknown name END_OF_SOURCE_TURN: permanent, so every later hit of that damage type by anyone ignored the
Resistance. It is now the ``ignore_resistance`` effect the executor reads from the action's own typed effects (Targeted
Assault's shape): that technique's damage only, and nothing is left on the target.
"""

import pytest

from combat import forged, typed_executor
from combat.factory_compiler import compile_character
from combat.gate2_runtime_models import ActionDefinition
from combat.gate4_engine import Gate4ControllerEngine
from tests.generic_reactions_support import foe_bundle
from tests.h1_support import FOE as H1_FOE
from tests.test_auto_docket import DARK, ME, ROOT, _my_turn, _sheet
from tests.test_effect_durations import _conditions, _ctx, _modifiers
from tests.turn_support import end_turn as _end_turn

PRIMARY_ID = "talent:fake.fire"


def _fight(seed):
    """Same fight as test_effect_durations._fight, with the foe's own bundle: the roster names the foe, so it must be compiled."""
    engine = Gate4ControllerEngine(ROOT, match_seed=seed,
                                   typed_bundles=(compile_character(_sheet([*DARK]), actor_id=ME), foe_bundle(cl=10)),
                                   roster_setup={"primary_actor_ids": [ME, H1_FOE], "team_by_actor": {ME: "team:a", H1_FOE: "team:b"},
                                                 "starting_positions": {ME: {"x": 3, "y": 6}, H1_FOE: {"x": 10, "y": 6}}})
    _my_turn(engine)
    return engine, engine.state.actors[ME], engine.state.actors[H1_FOE]


def _committed(engine, target, amount, kind, source="src.palm", attacker=None):
    hp = target.current_hp
    engine._commit_damage(target, amount, kind, source, attacker, None, reaction_depth=0)
    taken = hp - target.current_hp
    target.current_hp = hp
    return taken


def _attack_primary():
    return {"mechanic_id": PRIMARY_ID, "name": "Fake Bolt", "aspect_id": "tianxia.aspect.fake",
            "activation": {"economy": "action", "trigger": None},
            "effects": [{"type": "attack", "attack_kind": "cultivation_ranged", "count": 1,
                         "on_hit": [{"type": "damage", "dice": {"count": 2, "sides": 8}, "damage_types": ["fire"]}]}],
            "duration": {"kind": "instant"}, "range": {"kind": "feet", "feet": 60}}


def _save_primary():
    return {"mechanic_id": PRIMARY_ID, "name": "Fake Wave", "aspect_id": "tianxia.aspect.fake",
            "activation": {"economy": "action", "trigger": None},
            "effects": [{"type": "save", "ability": "DEX", "dc": "technique_save_dc",
                         "on_fail": [{"type": "damage", "dice": {"count": 2, "sides": 8}, "damage_types": ["fire"]},
                                     {"type": "condition", "condition": "prone", "applies_to": "target"}],
                         "on_success": [{"type": "half_damage", "applies_to": "target"}]}],
            "duration": {"kind": "instant"}, "range": {"kind": "feet", "feet": 60}}


def _walk(effects):
    for effect in effects or []:
        if isinstance(effect, dict):
            yield effect
            for key in ("on_hit", "on_fail", "on_success", "effects"):
                yield from _walk(effect.get(key))


def _technique(form, *augments, **choices):
    return {"technique_id": "forged:test.expiry", "name": "Test Expiry", "primary_aspect_effect": {"talent_id": PRIMARY_ID},
            "base_form": {"form_id": form}, "drawbacks": [], "augments": [{"augment_id": name} for name in augments],
            "table_choices": choices, "action_type": "action"}


# ------------------------------------------------------------------ bug 1: Severe Hindrance
@pytest.mark.parametrize("condition", ["stunned", "paralyzed", "incapacitated"])
def test_a_severe_hindrance_ends_with_the_end_of_the_targets_next_turn(condition):
    engine, me, foe = _fight("FORGED-SEVERE")
    foe.saving_throws.update({"CON": -100, "WIS": -100})  # fails the technique's save, and the repeat at the end of its turn
    mechanic = forged.mechanic_for(_technique("projection", "severe_hindrance", severe_hindrance=condition), {PRIMARY_ID: _attack_primary()})
    typed_executor.run_effects(_ctx(engine, me, foe), mechanic["augment_effects"])
    held = _conditions(foe, condition)
    assert len(held) == 1 and held[0].data["repeat_save"]["when"] == "end"  # the repeated save stays part of it
    assert _end_turn(engine) == H1_FOE
    assert _conditions(foe, condition)  # through the whole of its next turn ...
    assert _end_turn(engine) == ME
    assert not _conditions(foe, condition), "the condition never ended: an expiry name nothing removes (stun-lock)"


def test_a_severe_hindrance_lands_from_a_reaction_on_the_targets_own_turn_too():
    engine, me, foe = _fight("FORGED-SEVERE-REACTION")
    foe.saving_throws.update({"CON": -100, "WIS": -100})
    mechanic = forged.mechanic_for(_technique("projection", "severe_hindrance"), {PRIMARY_ID: _attack_primary()})
    assert _end_turn(engine) == H1_FOE  # a Counter answers on the target's own turn: "its next turn" is the one after this
    typed_executor.run_effects(_ctx(engine, me, foe), mechanic["augment_effects"])
    assert _conditions(foe, "stunned")
    assert _end_turn(engine) == ME
    assert _conditions(foe, "stunned")  # this turn ending is not the end of its next turn
    assert _end_turn(engine) == H1_FOE
    assert _conditions(foe, "stunned")
    assert _end_turn(engine) == ME
    assert not _conditions(foe, "stunned")


# ------------------------------------------------------------------ bug 2: Ignore Resistance
_IGNORE_SHAPES = [("projection", _attack_primary), ("strike", _save_primary), ("burst", _save_primary)]


def _resisting_fight(seed, form, primary, augment="ignore_resistance"):
    """Use full action records for the reviewed hunt32 turn-start subscriber.

    fix/hunt32 (8ee9c696, approved FIX32r2.review.md, merged 3e7cbf31)
    legitimately reads catalog ownership; resistance/later-hit checks are intact.
    """
    engine, me, foe = _fight(seed)
    mechanic = forged.mechanic_for(_technique(form, augment), {PRIMARY_ID: primary()})
    # fix/hunt32 (8ee9c696; approved FIX32r2.review.md, merged 3e7cbf31)
    # queries owned catalog actions at turn start. Use the native catalog schema,
    # rather than incomplete stubs that crash before the later-hit assertion.
    for source, effects in (("src.forged", mechanic["effects"]),
                            ("src.palm", [{"type": "attack", "attack_kind": "unarmed"}])):
        engine.action_catalog[source] = ActionDefinition(
            source_definition_id=source, display_name=source, owner_id=ME,
            economy="ACTION", resolution_kind="TYPED", target_kind="CREATURE",
            parameters={"typed": {"effects": effects, "numbers": {"cl": 5}}})
    engine.typed_actor_ids.add(H1_FOE)  # the engine applies typed Resistance to typed fighters only
    engine.typed_passive_rows[H1_FOE] = [{"feature_id": "f.crown", "block": "defense", "kind": "resistance", "damage_types": ["FIRE"]}]
    return engine, me, foe, mechanic


@pytest.mark.parametrize("form, primary", _IGNORE_SHAPES)
def test_ignore_resistance_is_the_techniques_own_damage(form, primary):
    engine, _, foe, _ = _resisting_fight("FORGED-IGNORE", form, primary)
    assert _committed(engine, foe, 20, "FIRE", "src.palm", ME) == 10  # the Resistance is real
    assert _committed(engine, foe, 20, "FIRE", "src.forged", ME) == 12  # FOE has 12 max HP (generic_reactions_support FOE_SHEET), so 20 is capped at 12; Resistance would give 10. "the damage ignores Resistance" -- this technique's


@pytest.mark.parametrize("form, primary", _IGNORE_SHAPES)
def test_ignore_resistance_leaves_nothing_on_the_target(form, primary):
    engine, me, foe, mechanic = _resisting_fight("FORGED-IGNORE-KEPT", form, primary)
    # Resolve every resistance effect the technique carries, as it would on a hit: nothing may stay on the target ...
    carried = [row for row in _walk(mechanic["effects"]) if "resistance" in str(row.get("type"))]
    assert carried
    typed_executor.run_effects(_ctx(engine, me, foe), carried)
    assert not _modifiers(foe, "resistance_suppressed")
    # ... so a later hit of the same type from anything else is still resisted, this turn and after.
    assert _committed(engine, foe, 20, "FIRE", "src.palm", ME) == 10
    _end_turn(engine)
    _end_turn(engine)
    assert _committed(engine, foe, 20, "FIRE", "src.palm", ME) == 10


def test_a_ward_forged_from_a_weapon_talent_resists_that_weapons_kinds():
    """Catches: a Ward whose Primary deals its weapon's own damage and that resists nothing."""
    from tests.foundation_fight import Fight
    from tests.h1_support import mechanics
    primary = "tianxia.talent.sabers.cleaves_hewing_entries_cruel_edges#circle_cleaving_saber"
    technique = {**_technique("ward"), "primary_aspect_effect": {"talent_id": primary}}
    kit = {"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon.dao", "name": "Dao", "quantity": 1}]}}
    f = Fight([], cl=5, kit=kit)
    typed_executor.run_effects(_ctx(f.e, f.me, f.ally), forged.mechanic_for(technique, mechanics())["effects"])
    f.ally.temporary_hp = 0
    assert [_committed(f.e, f.ally, 20, kind) for kind in ("SLASHING", "FIRE")] == [10, 20]


def test_a_ward_gives_one_amount_of_temporary_hit_points():
    """Catches: the Ward's own Temporary Hit Points beside those of its art, where only the greater can count."""
    from tests.h1_support import mechanics
    technique = {**_technique("ward"), "primary_aspect_effect": {"talent_id": "tianxia.talent.axes.hewing_intent_realm_evolution"}}
    shield = [row for row in forged.mechanic_for(technique, mechanics())["effects"] if row["type"] == "temp_hp"]
    assert [row["formula"] for row in shield] == ["2*pb"]


def test_a_technique_repeats_the_one_save_it_asks_for():
    """Catches: a technique that is saved against once with Dexterity and whose Blinded is then shaken off with Constitution."""
    technique = {**_technique("burst", "major_condition", major_condition="blinded"), "design_policy": "single_resolution_v1"}
    [save] = [row for row in _walk(forged.mechanic_for(technique, {PRIMARY_ID: _save_primary()})["effects"]) if row["type"] == "save"]
    assert [row["repeat_save"]["ability"].upper() for row in save["on_fail"] if row.get("repeat_save")] == [save["ability"].upper()]


def test_forged_law_binds_only_enemies_and_preparation_requires_a_turn():
    from tests.foundation_fight import Fight, FOE, ME, ALLY
    from combat.typed_executor import condition_rules

    primary = 'SAND_BASE_SCOURING_HAND'
    art = {'name': 'Silent Court', 'technique_id': 'court', 'action_type': 'action', 'base_form': {'form_id': 'aura'},
           'primary_aspect_effect': {'talent_name': 'Scouring Hand', 'talent_id': primary}, 'design_policy': 'single_resolution_v1',
           'augments': [{'augment_id': 'domain_effect'}], 'drawbacks': [{'drawback_id': 'preparation'}]}
    f = Fight([primary], cl=17, forged=[art], qi=16)
    assert not any(c.display_name == 'Silent Court' for c in f.e.legal_candidates())
    f.my_turn_ends()
    f.me_uses('Silent Court')
    for who in (ME, ALLY, FOE):
        assert any(rule.get('no_reactions') for rule in condition_rules(f.e.state.actors[who])) == (who == FOE)


def test_conceptual_blow_halves_immunity_for_itself_alone():
    engine, _, foe, _ = _resisting_fight('CONCEPT', 'projection', _attack_primary, 'conceptual_effect')
    engine.typed_passive_rows[H1_FOE][0]['kind'] = 'immunity'
    assert _committed(engine, foe, 10, 'FIRE', 'src.palm', ME) == 0
    assert _committed(engine, foe, 10, 'FIRE', 'src.forged', ME) == 5
