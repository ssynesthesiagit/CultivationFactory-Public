"""Puppetry: a puppet stands on the map, its owner strikes from its space, and it takes blows for others (combat/summons.py)."""
import pytest

from combat import summons, typed_reactions
from combat.gate2_runtime_models import ActionIntent, Position
from combat.typed_executor import mark_condition_id
from tests.foundation_fight import DiceSpec, script
from tests.test_summons import FOE, OWNER, _engine, _sheet, _turn_of, compile_character

P = "tianxia.talent.puppetry."
RAISE, STRIKE = "PUPPETRY_BASE_RAISE_THE_VESSEL", "PUPPETRY_BASE_PUPPET_STRIKE"
SWAPS, VESSELS = P + "core_stagecraft_substitutions#", P + "multi_vessel_control_ranged_marionettes#"
THEATER, THOUSAND = P + "puppet_theater_domain", P + "thousand_puppet_incarnation_sovereign_form"


def _fight(*talents, foe_cl=10, puppet=(4, 6), foe=(3, 5)):
    engine = _engine([RAISE, STRIKE, *talents], foe_cl=foe_cl)
    owner, enemy = engine.state.actors[OWNER], engine.state.actors[FOE]
    enemy.position = Position(x=foe[0], y=foe[1])
    enemy.maximum_hp = 300
    enemy.current_hp = 300
    _turn_of(engine, OWNER)
    summons.summon(engine, owner, "puppet_vessel", RAISE)
    vessel = next(row for row in summons.owned_by(engine, OWNER) if row.active)
    vessel.position = Position(x=puppet[0], y=puppet[1])
    return engine, owner, enemy, vessel


def _buttons(engine, name):
    return [row for row in engine.legal_candidates() if row.display_name.startswith(name)]


def _use(engine, name):
    row = _buttons(engine, name)[0]
    engine.execute_intent(ActionIntent(intent_id=name, decision_id=row.decision_id, candidate_id=row.candidate_id, state_version=row.state_version,
                                       actor_id=row.actor_id, target_ids=row.target_ids, destination=row.destination))


def test_a_puppet_is_as_tough_as_its_owners_level():
    for cl, body in {1: (13, 12, 25), 5: (14, 30, 30), 11: (15, 64, 30), 17: (16, 110, 35)}.items():
        puppet = compile_character(_sheet([RAISE], cl=cl), actor_id=OWNER)["summons"][0]["actor_template"]
        assert (puppet["armor_class"], puppet["maximum_hp"], puppet["speed_ft"]) == body


@pytest.mark.parametrize("name, talents", [("Puppet Strike", ()), ("Grasping Marionette", (P + "control_grapple_swarms#grasping_marionette",))])
def test_the_owner_acts_from_the_puppets_space_only(name, talents):
    engine, _owner, enemy, vessel = _fight(*talents, puppet=(9, 6), foe=(8, 6))
    assert {row.target_ids for row in _buttons(engine, name)} == {(FOE,)}
    enemy.position = Position(x=4, y=6)  # beside the owner, away from the puppet
    assert not _buttons(engine, name)
    vessel.position = Position(x=5, y=6)
    assert _buttons(engine, name)


@pytest.mark.parametrize("talents, form, most", [((), None, 1), ((VESSELS + "two_body_control",), None, 2), ((THEATER,), "Puppet Theater", 3),
                                                 ((THOUSAND,), "Thousand-Puppet Incarnation", 5)])
def test_how_many_puppets_may_be_out(talents, form, most):
    engine, owner, _enemy, _vessel = _fight(*talents)
    if form:
        assert not _buttons(engine, "Raise the Vessel")  # one, until the form runs
        _use(engine, form)
    for _ in range(9):
        summons.summon(engine, owner, "puppet_vessel", RAISE)
    assert sum(row.active for row in summons.owned_by(engine, OWNER)) == most


def test_a_form_offers_its_own_action_only_while_it_runs():
    engine, _owner, enemy, _vessel = _fight(THOUSAND)
    assert not _buttons(engine, "Thousand-Puppet Strikes")
    _use(engine, "Thousand-Puppet Incarnation")
    script(engine, [19, *[5] * 5, 19, *[5] * 5])
    _use(engine, "Thousand-Puppet Strikes")
    assert enemy.maximum_hp - enemy.current_hp == 2 * (25 + 2)


@pytest.mark.parametrize("talent, attack, marks, owner_loses, puppet_loses, swapped", [
    (VESSELS + "substitute_harm_body", {}, 1, 10, 14, False),  # 3d8 + 2 goes to the puppet
    (SWAPS + "puppet_drinks_the_blow", {}, 1, 10, 7, False),  # 3d8 + 2 taken off, half of it goes to the puppet
    (SWAPS + "puppet_drinks_the_blow", {}, 0, 24, 0, False),  # no Tension Mark to pay with: not offered
    (P + "puppet_screen_substitute_reaction", {"reach_ft": None, "range_ft": 60, "attack_bonus": -4}, 0, 0, 4, False),  # 15 against AC 14 and 2 of cover: the puppet absorbs PB
    (SWAPS + "marionette_substitution_body", {}, 0, 0, 24, True),
])
def test_a_puppet_takes_the_blow(talent, attack, marks, owner_loses, puppet_loses, swapped):
    engine, owner, enemy, vessel = _fight(talent, foe_cl=1)  # Match the vessel that can become the attack target.
    if marks:
        engine._apply_condition(enemy, mark_condition_id("Tension Mark", OWNER), "test", OWNER, expires_on="UNTIL_REMOVED")
    before = owner.position, vessel.position
    engine.state.current_actor_id = FOE
    script(engine, [19, 4, 4, 4, 4, 4])
    spec = {"attack_bonus": 40, "damage": DiceSpec(count=1, sides=4, modifier=20), "damage_type": "SLASHING", "reach_ft": 5,
            "source_definition_id": "test:attack", **attack}
    intent = ActionIntent(intent_id="x", decision_id="d", candidate_id="c", state_version=engine.state.state_version, actor_id=FOE, target_ids=(OWNER,))
    engine._active_intent = intent
    typed_reactions.on_attacked(engine, enemy, owner, spec, intent)
    engine._resolve_attack_spec(enemy, owner, spec, intent, source_definition_id="test:attack", attack_index=1)
    assert (owner.maximum_hp - owner.current_hp, vessel.maximum_hp - vessel.current_hp) == (owner_loses, puppet_loses)
    assert (owner.position, vessel.position) == (before[::-1] if swapped else before)


def test_the_puppet_itself_holds_what_it_grasps():
    engine, _owner, enemy, vessel = _fight(P + "control_grapple_swarms#grasping_marionette", puppet=(9, 6), foe=(8, 6))
    script(engine, [1])
    _use(engine, "Grasping Marionette")
    hold = next(held for held in enemy.conditions.values() if held.condition_id == "condition:typed.grappled")
    assert hold.source_actor_id == vessel.entity_id  # so it lasts far from the owner, and ends with the puppet
