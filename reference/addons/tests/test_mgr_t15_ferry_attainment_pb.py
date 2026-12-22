"""Ferry pays "your Proficiency Bonus", not the Proficiency Bonus of a lower Subpath.

A CL11 character (PB 4) whose Riverway Cultivator is only attained to CL6 still
owns Ferry the Wounded (a CL6 feature) and still reads "your Proficiency Bonus"
on its card, so the arrival reward is 4 Temporary Hit Points. The CL6 attainment
only supplies the numbers a record states as CL tiers.
"""
from copy import deepcopy

import pytest

from combat.factory_compiler import compile_character
from combat.subpath_acquisition import acquired_features
from tests.h1_support import ROOT
from tests.worker2_support import ALLY, FOE, OWNER, candidate, fixture, reload, settle, turn


# FERRY/REACTION/acquired/wounded_table/damage_ally/create_passage copied verbatim
# from the ferry-wounded donor test (REFHELPB2: donor moved to
# reference/addons/tests/; the only other APP importer borrowed a test_ function
# and moved with the donors under step 1 of the brief).
PREFIX = 'tianxia.subpath.qi.riverway_cultivator.feature.'
FERRY = PREFIX + 'ferry_the_wounded'
REACTION = 'reaction:typed.' + FERRY
AXE = {'starting_kit': {'items': [
    {'item_id': 'tianxia.mortal.weapon.fu', 'name': 'Fu (Short Axe)', 'quantity': 1}
]}}


@pytest.fixture(scope='module')
def acquired():
    # Keep this combat regression independent of the non-Sphere authority
    # package, which is not present in every public-CI source export.  The
    # parent-bound selected Subpath is synthetic; the compiler still resolves
    # its printed feature progression from the shipped public Subpath index.
    from tests.h1_support import sheet
    doc = sheet([], cl=6, primary='Qi', name='Wren')
    doc['path_and_subpath'] = {
        'paths': [{
            'path_id': 'tianxia.path.qi_cultivation',
            'attainment': 6,
            'effective_cl': 6,
            'status': 'ACTIVE',
        }],
        'subpaths': [{
            'subpath_id': 'tianxia.subpath.qi.riverway_cultivator',
            'owning_path_id': 'tianxia.path.qi_cultivation',
        }],
    }
    doc['ability_scores_and_statistics']['primary_resource']['maximum'] = 100
    return doc


def wounded_table(tmp_path, *, owned=True, distant=False, acquired=None, battlefield_transform=None,
                  ally_talents=(), owner_position=None, bundle_transform=None):
    """Compile ordinary sheet records and attack with a genuinely compiled weapon.

    This intentionally tests the combat adapter below character acquisition;
    do not describe the sheet's supplied ownership as a native acquisition receipt.
    """
    bundle = None
    if acquired is not None:
        from combat.factory_compiler import compile_character
        bundle = compile_character(acquired, actor_id=OWNER, reaction_plan={'ask': True})
    combat, table, mid = fixture(
        tmp_path, [FERRY] if owned else [], cl=6, named=True, foe_kit=AXE,
        positions={OWNER: owner_position or {'x': 11 if distant else 3, 'y': 6},
                   ALLY: {'x': 4, 'y': 6}, FOE: {'x': 5, 'y': 6}},
        owner_bundle=bundle, battlefield_transform=battlefield_transform, ally_talents=ally_talents,
        bundle_transform=bundle_transform,
        seed='MGR-T14-FERRY-SETTLEMENT')
    turn(table, mid, FOE)
    return combat, table, mid


def damage_ally(combat, table, mid, tmp_path, *, choices=None):
    """Find a real damaging attack, declining unrelated reactions along the way."""
    for _ in range(12):
        before = len(reload(tmp_path, mid).events)
        prompts = settle(table, mid,
            candidate(combat, mid, 'Fu (Short Axe) attack', target=ALLY).candidate_id,
            choices={REACTION: ['cell:4,7']} if choices is None else choices)
        engine = reload(tmp_path, mid)
        events = engine.events[before:]
        if any(e.event_type == 'DAMAGE_COMMITTED' and ALLY in e.target_ids
               and int(e.payload.get('hp_damage') or 0)
               + int(e.payload.get('temporary_hp_absorbed') or 0) > 0 for e in events):
            return engine, events, prompts
        # A miss still spends the Action. Advance the actual turn before
        # looking for another weapon attack by this same creature.
        settle(table, mid, table.state(mid)['menu']['end_turn'])
        turn(table, mid, FOE)
    pytest.fail('The bounded stock-weapon probe never dealt damage')


def create_passage(combat, table, mid, *, owner=OWNER, at=(4, 7)):
    turn(table, mid, owner)
    settle(table, mid, candidate(combat, mid, 'Flowing Passage', at=at).candidate_id,
        choices={'choice:needle.flowing_passage_cell.1': ['end'],
                 'choice:needle.flowing_passage_allies': [OWNER, ALLY]})
    turn(table, mid, FOE)


def mixed_attainment(acquired):
    """The same CL11 / PB 4 / CL6 Riverway sheet the passive regression builds."""
    doc = deepcopy(acquired)
    doc["identity"].update(cultivation_level=11, proficiency_bonus=4)
    path = next(p for p in doc["path_and_subpath"]["paths"]
                if p["path_id"] == "tianxia.path.qi_cultivation")
    path.update(attainment=6, effective_cl=6)
    return doc


def test_ferry_arrival_reward_is_the_characters_pb_below_full_attainment(tmp_path, acquired):
    doc = mixed_attainment(acquired)
    assert acquired_features(doc, ROOT)[FERRY] == {"cl": 6, "min_cl": 6}
    combat, table, mid = wounded_table(tmp_path, acquired=doc)
    create_passage(combat, table, mid)
    engine, events, prompts = damage_ally(combat, table, mid, tmp_path,
                                         choices={REACTION: ["cell:4,7"]})
    assert any(p["context"]["reaction_source_id"] == REACTION for p in prompts)
    ally = engine.state.actors[ALLY]
    assert (ally.position.x, ally.position.y) == (4, 7)
    assert engine.state.actors[OWNER].proficiency_bonus == 4
    reward = next(e for e in events if e.event_type == "TEMP_HP_GRANTED"
                  and e.source_definition_id == FERRY)
    assert reward.payload["after"] == 4
    assert ally.temporary_hp == 4
    # The granted number is stored in the fight, so it survives a cold reload.
    assert reload(tmp_path, mid).state.actors[ALLY].temporary_hp == 4

    # The bundle the fight was built from: the attainment level still drives the
    # numbers a record states as CL tiers, and only those.
    bundle = compile_character(doc, actor_id=OWNER, reaction_plan={"ask": True})
    row = next(r for r in bundle["typed_reactions"] if r["feature_id"] == FERRY)
    assert bundle["actor_template"]["proficiency_bonus"] == 4
    assert row["numbers"]["cl"] == 6, "the attainment level still drives CL tiers"
    assert row["numbers"]["pb"] == 4, "the card reads 'your Proficiency Bonus'"
