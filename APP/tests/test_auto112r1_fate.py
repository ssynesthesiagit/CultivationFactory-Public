"""AUTO112r1: the Hallow Mandate review regressions that still run on live code.

STRIPALL (MAINREDMUSE14): the category menu, the source-qualified gating and the base-blanket
drop lived only in the stripped Fate plug-in (reference/addons/combat/ext/fate_riders.py).
Those cases moved byte-identical to reference/addons/tests/test_auto112r1_fate.py with their
add-on. What stays here runs on live code alone: the typed row carries no blanket save
advantage, a legacy aura keeps its own blanket and invents no chosen kind, and the row's
coverage label stays honest (CORE_WITH_RIDERS).

Each remaining case runs through TabletopService and reloads through a fresh service (mechanical replay PASS).
"""
import pytest

from tests.cw2_service_support import add_action, seal
from tests.worker2_support import ALLY, FOE, OWNER, candidate, fixture, reload, settle, turn

HALLOW = 'TAL_FATE_HALLOW_MANDATE_EDICT'
CHARM = [{'type': 'save', 'ability': 'CHA', 'on_fail': [{'type': 'condition', 'condition': 'charmed', 'applies_to': 'target'}]}]
BLANKET = 'condition:typed.save_against'


def _prepare(bundles, foe_kind, *, cl=15, ally_save=100):
    for bundle, initiative in zip(bundles, [100, -100, 0]):
        bundle['actor_template']['initiative_bonus'] = initiative
        bundle['actor_template']['maximum_hp'] = 300
        seal(bundle)
    bundles[2]['actor_template']['creature_types'] = [foe_kind]
    bundles[2]['actor_template']['saving_throws']['CHA'] = ally_save
    add_action(bundles[2], 'Foe strike', [{'type': 'attack', 'attack_bonus': 100, 'attack_kind': 'cultivation',
                                            'on_hit': [{'type': 'damage', 'damage_type': 'FORCE', 'flat': 4}]}],
               target='HOSTILE_ENTITY')
    add_action(bundles[2], 'Foe charm', CHARM)
    seal(bundles[2])


def _legacy(bundles):
    """Rewind the owner's compiled Hallow row to its pre-AUTO112 shape: the blanket save advantage, no marker."""
    for action in bundles[0]['action_catalog']:
        if ((action.get('parameters') or {}).get('typed') or {}).get('source') != HALLOW:
            continue
        zone = [eff for eff in action['parameters']['typed']['effects'] if eff.get('type') == 'zone'][0]
        action['parameters']['typed']['effects'] = [
            {k: v for k, v in zone.items() if k != 'kind_choice'},
            {"roll_target": {'kind': 'save', 'next': False, 'against': ['charmed', 'frightened'], 'abilities': [], 'preview': {'kind': 'save', 'group': 'saving throws against being charmed, frightened, or possessed by creatures of the chosen kind'}}, 'type': 'advantage', 'applies_to': 'ally', 'flat': 0, 'formula': 'none', 'damage_types': [],
             'ability': 'none', 'condition': 'none', 'distance_ft': 0, 'min_cl': 10, 'duration': 'concentration',
             'on': 'saving throws against being Charmed, Frightened, or possessed by creatures of the chosen kind',
             'evidence': 'At CL 10, allies in this aura gain Advantage on saves against charm, fear, or possession from the chosen kind',
             'origin': 'model_v2'}]
    seal(bundles[0])


def _zones(engine):
    return [z for z in engine.state.zones.values() if z.active]


def _charm_save(engine):
    return next(e for e in reversed(engine.events) if e.event_type == 'SAVE_ROLLED' and e.actor_id == ALLY)


# ------------------------------------------------------------------------------------ finding 2: one implementation
def test_hallow_typed_row_no_longer_carries_a_blanket_save_advantage():
    """The typed core cannot say "of the chosen kind"; it must not carry a blanket one either.

    A second implementation in reviewed_final.d left the same benefit reachable twice, and which one won
    depended on hook order (AUTO112r1 review finding 2).
    """
    from tests.h1_support import ROOT
    import json
    from pathlib import Path

    path = Path(ROOT) / 'authority' / 'typed_mechanics' / 'reviewed_final.d' / 'review_sw-earth.json'
    row = json.loads(path.read_text())['mechanics'][HALLOW]
    assert [eff.get('type') for eff in row['effects']] == ['zone'], row['effects']
    # The riders are the printed category menu's own wording; none of them is a save-advantage effect, which
    # is what this case pins. (AUTO112r2 finding 3 added the category-menu rider, so they are no longer empty;
    # the honest-coverage case below is what checks them.)
    assert not [text for text in row['riders'] if 'Advantage' in text or 'saving throw' in text], row['riders']


# ------------------------------------------------------------------------------------ finding 1: legacy auras
@pytest.mark.parametrize('foe_kind,expect', [('undead', 'ADVANTAGE'), ('fey', 'ADVANTAGE')])
def test_legacy_hallow_aura_keeps_its_own_blanket_save_advantage(tmp_path, foe_kind, expect):
    """A pre-change saved aura is left alone: the old blanket Advantage survives, whatever the foe's kind.

    AUTO112r1 review finding 1: the old code deleted that blanket for every ally and only replaced it when
    the aura had a chosen kind, so the first save in an upgraded fight lost its protection for good.
    """
    combat, table, mid = fixture(tmp_path, [HALLOW], cl=15,
                                 bundle_transform=lambda bs: (_prepare(bs, foe_kind), _legacy(bs)))
    # The saved row asks no question of its own, so casting it commits without a prompt.
    prompts = settle(table, mid, candidate(combat, mid, 'Hallow Mandate Edict').candidate_id)
    assert not [p for p in prompts if 'hallow_kind' in p['context']['reaction_source_id']], prompts
    engine = reload(tmp_path, mid)
    zone = _zones(engine)[0]
    # Not asked, not rewritten: no chosen category is invented for a saved aura.
    assert 'fate_hallow_kind' not in zone.trigger_profile
    turn(table, mid, FOE)
    settle(table, mid, candidate(combat, mid, 'Foe charm', target=ALLY).candidate_id)
    engine = reload(tmp_path, mid)
    assert _charm_save(engine).payload['mode'] == expect
    # The legacy blanket itself is still on the ally: Fate did not delete it (or any other) condition.
    ally = engine.state.actors[ALLY]
    assert any(c.condition_id == BLANKET for c in ally.conditions.values()), \
        sorted({c.condition_id for c in ally.conditions.values()})


def test_legacy_hallow_aura_gains_no_new_attack_disadvantage(tmp_path):
    """The saved aura keeps its old reach too: no chosen kind means no invented Disadvantage."""
    combat, table, mid = fixture(tmp_path, [HALLOW],
                                 bundle_transform=lambda bs: (_prepare(bs, 'undead'), _legacy(bs)))
    settle(table, mid, candidate(combat, mid, 'Hallow Mandate Edict').candidate_id)
    turn(table, mid, FOE)
    settle(table, mid, candidate(combat, mid, 'Foe strike', target=ALLY).candidate_id)
    engine = reload(tmp_path, mid)
    strike = next(e for e in reversed(engine.events) if e.event_type == 'ATTACK_ROLLED' and e.actor_id == FOE)
    assert strike.payload['mode'] == 'NORMAL'


# ------------------------------------------------- AUTO112r2 finding 3: coverage matches what the row can do
def test_hallow_coverage_is_honest_while_a_campaign_category_is_the_tables_call():
    """The printed list is automated; naming a campaign category no creature here carries is not.

    AUTO112r2 review finding 3: the row claimed FULL while the menu could only offer the categories present in
    the fight. Either it supports the choice or it says so; this row says so, and the builder derives the
    coverage from that rider instead of overstating it.
    """
    from tests.h1_support import ROOT
    import json
    from pathlib import Path

    reviewed = json.loads((Path(ROOT) / 'authority' / 'typed_mechanics' / 'reviewed_final.d'
                           / 'review_sw-earth.json').read_text())['mechanics'][HALLOW]
    record = json.loads((Path(ROOT) / 'authority' / 'Tianxia_Typed_Mechanics_Authority_R1.json').read_text())
    record = record['mechanics'][HALLOW]
    assert reviewed['riders'], 'the unsupported choice must stay disclosed in the row'
    assert record['coverage'] == 'CORE_WITH_RIDERS', record['coverage']
    # Plain wording for a player who knows only basic D&D: no ability ids, no code names.
    for text in record['riders']:
        assert 'TAL_' not in text and 'fate_hallow' not in text, text
