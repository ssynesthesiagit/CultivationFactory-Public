"""AUTO77 (Fire sphere): the printed fire effects the table now runs, at the table.

Every test here plays the real compiled character through the real engine (tests.test_auto_support._engine over
combat.factory_compiler.compile_character), so it fails if the printed effect stops happening in a fight, not only if a
helper changes. The printed text is the owner's, in APP/authority/typed_mechanics/rules_text.json.
"""

from __future__ import annotations

import copy
import json
from functools import lru_cache
from pathlib import Path

import pytest

from combat.factory_compiler import compile_character
from combat.gate2_runtime_content import AN
from combat.gate2_runtime_models import ActionIntent, ReactionDecision
from combat.gate4_engine import Gate4ControllerEngine
from tests.h1_support import sheet
from tests.test_auto_support import ME, _engine
from tests.test_zones import SHEET

ROOT = Path(__file__).resolve().parents[1]
AUTH = json.loads((ROOT / 'authority/Tianxia_Typed_Mechanics_Authority_R1.json').read_text())['mechanics']
RULES_TEXT = json.loads((ROOT / 'authority/typed_mechanics/rules_text.json').read_text())
SPHERE = 'tianxia.sphere.fire'
FIRE = 'tianxia.talent.fire.'
SECOND = 'actor:factory.auto77f1-second'
KIT = {'starting_kit': {'items': [{'item_id': 'tianxia.mortal.weapon.fu', 'name': 'Fu (Short Axe)', 'quantity': 1}]}}


def _printed_line(record_id: str, prefix: str) -> str:
    return next(line for line in RULES_TEXT[record_id].splitlines() if line.startswith(prefix))
AXE = 'Fu (Short Axe) attack'
BASE_ABILITIES = sorted(key for key, row in AUTH.items() if row.get('sphere_id') == SPHERE and row.get('kind') == 'base_ability')


@lru_cache(maxsize=None)
def compiled(keys: tuple[str, ...], cl: int = 20, dc: int = 50):
    sheet = {**SHEET, 'equipment': [KIT], 'identity': {**SHEET['identity'], 'cultivation_level': cl},
             'ability_scores_and_statistics': {**SHEET['ability_scores_and_statistics'], 'technique_save_dc': dc,
                                              'technique_attack_bonus': 40,
                                              'primary_resource': {'name': 'Qi', 'maximum': 100}},
             'spheres_and_talents': {'sphere_record_ids': [SPHERE],
                                     'learned_talent_record_ids': list(dict.fromkeys([*BASE_ABILITIES, *keys]))}}
    return compile_character(sheet, actor_id=ME)


def fight(*keys: str, cl: int = 20, dc: int = 50, foe_at: tuple[int, int] = (4, 6)):
    bundle = copy.deepcopy(compiled(tuple(keys), cl, dc))
    engine = _engine(bundle, foe_at=foe_at)
    me, foe = engine.state.actors[ME], engine.state.actors[AN]
    foe.maximum_hp = foe.current_hp = 2000
    foe.armor_class = -50
    me.resources['resource:core.martial_focus'] = 1
    return bundle, engine, me, foe


def cast(engine, prefix: str, contains: str = '', exclude: tuple[str, ...] = (), dest: tuple[int, int] | None = None,
         target: str | None = None):
    """Press one button: the first whose printed name starts with ``prefix`` (and holds ``contains``), skipping any
    longer button the caller names in ``exclude``; ``dest`` pins the square a line or area is aimed at."""
    found = [c for c in engine.legal_candidates()
             if c.display_name.startswith(prefix) and contains in c.display_name
             and not c.display_name.startswith(exclude)
             and (target is None or target in (c.target_ids or ()))
             and (dest is None or (c.destination is not None and (c.destination.x, c.destination.y) == dest))]
    assert found, (prefix, contains, dest, sorted({c.display_name for c in engine.legal_candidates()}))
    aim = engine.state.actors[AN].position
    chosen = min(found, key=lambda c: 0 if c.destination is None
                 else abs(c.destination.x - aim.x) + abs(c.destination.y - aim.y))
    engine.execute_intent(ActionIntent(intent_id='auto77', decision_id=chosen.decision_id, candidate_id=chosen.candidate_id,
                                       state_version=chosen.state_version, actor_id=chosen.actor_id, target_ids=chosen.target_ids,
                                       destination=chosen.destination))
    return chosen.display_name


def payloads(engine, kind: str):
    return [dict(event.payload) for event in engine.events if event.event_type == kind]


def expressions(engine):
    return [row['expression'].removesuffix('+0') for row in payloads(engine, 'DAMAGE_ROLLED')]


def fire_damage(engine):
    return [row for row in payloads(engine, 'DAMAGE_COMMITTED') if row.get('damage_type') == 'FIRE']


def condition(actor, name: str):
    return [c for c in actor.conditions.values() if c.condition_id == f'condition:typed.{name}']


def fire_only_picks(engine, **picks):
    """Immediate answer provider for this module's own ``choice:fire.*`` questions only; every other reaction is left to
    the engine (returning None), so unrelated questions behave exactly as they do in a real fight. Returns the requests
    seen, in order."""
    seen = []

    def provider(request):
        if not str(request['reaction_source_id']).startswith('choice:fire.'):
            return None, None
        seen.append(request)
        options = list(request['legal_option_ids'])
        choose = picks.get(str(request['reaction_source_id'])) or picks.get(str(request['reaction_source_id']).split('.')[-1])
        chosen = choose(options) if choose is not None else options[:1]
        return ReactionDecision(checkpoint=request['checkpoint'], reactor_id=request['reactor_id'],
                                reaction_source_id=request['reaction_source_id'],
                                selection='DECLINE' if chosen is None else 'USE',
                                option_ids=tuple(chosen or ())), None

    engine.set_reaction_provider(provider)
    return seen


# --------------------------------------------------------------------------- Burning Weapon
def test_burning_weapon_does_not_burn_the_bearer_or_a_creature_it_never_hit():
    """The flame rides the bearer's own hit; the Talent does not burn whoever it is used on."""
    _, engine, me, foe = fight('FIRE_TAL_BURNING_WEAPON')
    cast(engine, 'Burning Weapon')
    assert not condition(me, 'burning') and not condition(foe, 'burning')


def test_a_character_without_burning_weapon_never_gets_the_added_fire_damage():
    """Default-inert: the added roll and Burn need this character's own compiled row."""
    _, engine, me, foe = fight(FIRE + 'blazing_armor')
    assert not [name for name in {c.display_name for c in engine.legal_candidates()} if name.startswith('Burning Weapon')]
    cast(engine, AXE)
    assert '3d6' not in expressions(engine)
    assert not condition(foe, 'burning')


# --------------------------------------------------------------------------- a countered cast (AUTO77r1f1)
COUNTERWEAVE = 'TAL_QIWEAVING_COUNTERWEAVE'


def countered(talents, cl=20, dc=50):
    """The owner's Fire talents against a fighter whose own Counterweave wins every contest it is offered
    ("Use Unweave Pattern against the triggering technique ... On a success, the technique fails"): the talent the owner
    uses is read as countered and resolves nothing at all. A real technique_used reaction, answered by the engine from that
    fighter's own compiled reaction plan -- not a stubbed engine flag."""
    bundle = copy.deepcopy(compiled(tuple(talents), cl, dc))
    foe_sheet = sheet([COUNTERWEAVE], cl=cl, dc=dc)
    foe_sheet['identity']['display_name'] = 'Unweaver'
    foe_sheet['ability_scores_and_statistics']['technique_attack_bonus'] = 100   # the contest is won, every time
    other = {**SHEET, 'identity': {**SHEET['identity'], 'display_name': 'Second Enemy'}}
    engine = Gate4ControllerEngine(ROOT, match_seed='AUTO77R1F1-COUNTER',
                                   typed_bundles=(bundle, compile_character(foe_sheet, actor_id=AN),
                                                  compile_character(other, actor_id=SECOND)),
                                   roster_setup={'primary_actor_ids': [ME, AN, SECOND],
                                                 'team_by_actor': {ME: 'team:a', AN: 'team:b', SECOND: 'team:b'},
                                                 'starting_positions': {ME: {'x': 3, 'y': 6}, AN: {'x': 4, 'y': 6},
                                                                        SECOND: {'x': 4, 'y': 7}}})
    engine.state.current_slot_index = engine.state.initiative_order.index(ME)
    engine.state.current_actor_id = ME
    engine._system_start_turn()
    me, foe, enemy = engine.state.actors[ME], engine.state.actors[AN], engine.state.actors[SECOND]
    for actor in (me, foe, enemy):
        actor.maximum_hp = actor.current_hp = 2000
        actor.armor_class = -50
    me.resources['resource:core.martial_focus'] = 1
    return engine, me, foe, enemy


def riders(engine):
    return [str(row.get('rider') or '') for row in payloads(engine, 'GM_RIDER')]


def test_a_countered_burning_weapon_imbues_nothing_and_never_burns():
    """"Duration: Concentration, up to 1 minute": a Burning Weapon the table reads as countered never began that
    Concentration, so the printed flame never existed -- no question, no state, and no added Fire damage on any later turn.

    Before this the state was filed with UNTIL_REMOVED whenever the Concentration was absent, so a failed cast became a
    buff with no deadline at all: fight-long extra Fire damage and Burn from a talent that did nothing."""
    engine, me, foe, _enemy = countered(('FIRE_TAL_BURNING_WEAPON',))
    seen = fire_only_picks(engine)
    cast(engine, 'Burning Weapon')
    assert any('the technique is countered' in text for text in riders(engine)), riders(engine)
    assert [row['reaction_source_id'] for row in seen] == [], 'a cast that failed is asked nothing'
    assert not condition(me, 'state.burning_weapon')
    assert me.concentration is None, 'the printed Concentration was never begun'
    cast(engine, AXE)
    assert not fire_damage(engine), fire_damage(engine)
    assert not condition(foe, 'burning'), sorted(foe.conditions)


# --------------------------------------------------------------------------- White-Hot Focus
FOCUS_MODES = ('Disadvantage', 'key ability modifier', 'Advantage on one attack roll', "ignore one target's Resistance")


@pytest.mark.parametrize('reads', FOCUS_MODES)
def test_white_hot_focus_offers_one_button_per_benefit_the_table_resolves(reads):
    """"The next Fire talent you use this turn gains one:" -- one button per printed benefit the table can run."""
    _, engine, _me, _foe = fight(FIRE + 'white_hot_focus')
    names = {c.display_name for c in engine.legal_candidates() if c.display_name.startswith('White-Hot Focus')}
    assert any(reads in name for name in names), sorted(names)
    assert all('CP' in name for name in names if reads in name)


def test_white_hot_focus_does_nothing_for_a_character_that_does_not_own_it():
    """Default-inert for everyone else."""
    _, engine, me, _foe = fight(FIRE + 'blazing_armor')
    assert not [name for name in {c.display_name for c in engine.legal_candidates()} if name.startswith('White-Hot Focus')]
    cast(engine, 'Ignite: Push Target')
    assert not [c for c in me.conditions.values() if 'white_hot_focus' in c.condition_id]


# --------------------------------------------------------------------------- the retired reminder lines
RETIRED = {
    'FIRE_TAL_BURNING_WEAPON': [],
    'FIRE_TAL_SCORCHING_RAY_ART': [],
    'FIRE_TAL_FIREBALL_ART': ["Unattended flammable objects ignite."],
    'FIRE_TAL_FLAME_LASH': ["Make a melee or ranged Cultivation Attack."],
    'FIRE_TAL_INCINERATING_LANCE': [],
    FIRE + 'fire_ward': [],
    FIRE + 'explosive_combustion': [],
    FIRE + 'combustive_step': [],
    FIRE + 'white_hot_focus': ["If you use a Fire fhwrmp as a Rhccagty pyvbvu vhks Feglf lnno, krbthhc its hhoknf vpcwwft and the Fire rflo-aoegso at the dtipu."],
    FIRE + 'furnace_heart': [
        _printed_line(FIRE + 'furnace_heart', "Furnace Heart ends early if you are Incapacitated")],
    FIRE + 'fire_sovereign_incarnation': [
        "Use Limit: Once per long rest",
        "Burn damage becomes 2d6 + Proficiency Bonus",
        _printed_line(FIRE + 'fire_sovereign_incarnation', "once per turn, use Ignite without spending an Action").removesuffix(";"),
        "ordinary flammable unattended objects ignite when you pass within 5 feet",
        _printed_line(FIRE + 'fire_sovereign_incarnation', "You cannot benefit from being Hidden")],
}


@pytest.mark.parametrize('mechanic_id,expected', sorted(RETIRED.items()))
def test_only_the_lines_the_table_still_leaves_to_the_gm_are_reminders(mechanic_id, expected):
    """The retired printed lines are not the GM's to read any more; the ones still listed are, exactly."""
    assert AUTH[mechanic_id]['riders'] == expected, AUTH[mechanic_id]['riders']


def test_a_compiled_fire_fighter_is_offered_no_printed_overheat_reminder():
    """No "Augment - N CP" or Cultivation Level damage line survives on the Fire buttons the table now serves."""
    _, engine, _me, _foe = fight('FIRE_TAL_FIREBALL_ART', 'FIRE_TAL_INCINERATING_LANCE', 'FIRE_TAL_SCORCHING_RAY_ART',
                                 'FIRE_TAL_BURNING_WEAPON', FIRE + 'white_hot_focus')
    shown = set()
    for action in engine.action_catalog.values():
        shown.update(((action.parameters or {}).get('typed') or {}).get('riders') or [])
    assert not [line for line in shown if line.startswith('Augment -') or 'Cultivation Level' in line], sorted(shown)
