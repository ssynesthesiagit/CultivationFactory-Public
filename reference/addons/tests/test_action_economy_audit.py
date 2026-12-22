"""Action slot and source regressions, using real compiler and table boundaries."""
import json
from pathlib import Path
import subprocess

from combat.action_economy import GROUPS, LABELS
from combat.action_text import describe_action, action_digest
from tools.action_economy_audit import ROOT, apply_allowlist, apply_printed_scopes, audit_bundle, check_browser_contract, printed_economy, prose_alternatives, required_derivations, run_audit, write_report


def test_activation_parser_does_not_guess_conditional_costs():
    assert printed_economy('Action Type: Bonus Action')[0] == 'BONUS_ACTION'
    assert printed_economy('**Casting Time:** Reaction')[0] == 'REACTION'
    assert printed_economy('Casting Time: 1 action')[0] == 'ACTION'
    assert printed_economy('**Bonus Action**  \nCost: 2 Qi')[0] == 'BONUS_ACTION'
    assert printed_economy('As a Reaction, protect your ally.')[0] == 'REACTION'
    assert printed_economy('Action: Action or Bonus Action')[0] is None
    assert printed_economy('Action Type: Special Trigger')[0] is None
    assert prose_alternatives('Use Set the Scene without spending a Bonus Action.') == {
        'NONE': 'Use Set the Scene without spending a Bonus Action.'}


def test_ambiguity_allowlist_is_exact_and_reopens_when_owner_text_changes():
    import hashlib
    from combat.status_text import printed_rules
    allowed = json.loads((ROOT / 'tools/action_economy_audit_allowlist.json').read_text())
    for entry in allowed:
        text = printed_rules()[entry['source']]
        assert hashlib.sha256(text.encode()).hexdigest() == entry['text_sha256']
        row = {**entry, 'printed_text': text, 'issues': ['printed_compiled']}
        apply_allowlist([row])
        assert row['issues'] == [] and row['allowlist_reason']
        changed = {**entry, 'printed_text': text + '\nChanged timing.', 'issues': ['printed_compiled']}
        apply_allowlist([changed])
        assert changed['issues'] == ['printed_compiled']
        reprice_to_parent = {**entry, 'compiled': entry['printed'], 'printed_text': text, 'issues': []}
        apply_allowlist([reprice_to_parent])
        assert reprice_to_parent['issues'] == ['ambiguity_budget_changed']
        if entry.get('absent_records'):
            newly_printed = {**printed_rules(), entry['absent_records'][0]: 'Action Type: Bonus Action'}
            future = {**entry, 'printed_text': text, 'issues': ['printed_compiled']}
            apply_allowlist([future], newly_printed)
            assert future['issues'] == ['printed_compiled']


def test_printed_procedure_scopes_are_independent_expectations_not_waivers():
    import hashlib
    from combat.status_text import printed_rules
    texts = printed_rules()
    scopes = json.loads((ROOT / 'tools/action_economy_audit_scopes.json').read_text())
    for scope in scopes:
        for record in scope['records']:
            assert hashlib.sha256(texts[record['id']].encode()).hexdigest() == record['text_sha256']
        row = {'source': scope['source'], 'name': scope['names'][0], 'entry_kind': scope['entry_kind'],
               'compiled': scope['expected_economy'], 'printed': 'PARENT_HEADER', 'issues': ['printed_compiled']}
        apply_printed_scopes([row])
        assert row['printed'] == scope['expected_economy'] and row['issues'] == []
        wrong = {**row, 'compiled': 'ACTION' if scope['expected_economy'] != 'ACTION' else 'NONE', 'issues': []}
        apply_printed_scopes([wrong])
        assert wrong['issues'] == ['printed_compiled']


def test_move_fragrance_has_its_own_bonus_action_rules():
    from tests.h1_support import sheet
    from combat.factory_compiler import compile_character
    bundle = compile_character(sheet(['FLOWERS_BASE_FRAGRANCE']), actor_id='actor:factory.audit-fragrance')
    action = next(row for row in bundle['action_catalog'] if row['display_name'] == 'Move Fragrance')
    assert action['economy'] == 'BONUS_ACTION'
    text = describe_action(action)
    assert 'Bonus Action' in text and 'up to 10 feet' in text
    assert 'Create a drifting spiritual fragrance' not in text


def test_damage_caption_ignores_named_outcomes_and_keeps_real_damage():
    from combat.tabletop import damage_text
    typed = {'effects': [{'type': 'plugin_outcome', 'on_fail': 'prone', 'on_hit': {'label': 'named outcome'}},
                         {'type': 'damage', 'flat': 3, 'damage_types': ['FIRE']}]}
    assert damage_text(typed, 10) == '3 fire'


def test_figment_description_is_inert_for_foreign_named_save_outcomes():
    from combat.ext.figment import control_description
    row = {'parameters': {'typed': {'effects': [{'type': 'save', 'on_fail': 'prone'}]}}}
    assert control_description(row) is None


def test_hold_position_sheet_badge_matches_its_free_table_use(tmp_path):
    from tests.r1i_service_support import OWNER, fixture
    from tests.h1_support import sheet
    from combat.factory_compiler import compile_character
    from combat.tabletop import auto_buttons
    combat, table, mid, send, commit = fixture(tmp_path, [])
    engine = combat._load_session(mid).engine
    actor = engine.state.actors[OWNER]
    before = (actor.action_available, actor.bonus_action_available, actor.movement_remaining_ft)
    hold = next(candidate for candidate in engine.legal_candidates() if candidate.source_definition_id == 'system:combat.hold_position')
    commit(hold.candidate_id)
    actor = combat._load_session(mid).engine.state.actors[OWNER]
    assert (actor.action_available, actor.bonus_action_available, actor.movement_remaining_ft) == before
    row = next(row for row in auto_buttons(compile_character(sheet([]), actor_id=OWNER), {}) if row['label'] == 'Hold Position')
    assert row['economy'] == 'NONE' and row['group'] == 'no_action'


def test_forged_button_uses_own_activation_and_does_not_digest_component():
    from tests.h1_support import sheet
    from tests.forged_button_support import PRIMARY, _technique
    from combat.factory_compiler import compile_character
    technique = _technique()
    doc = sheet([PRIMARY])
    doc['forged_techniques'] = [technique]
    bundle = compile_character(doc, actor_id='actor:factory.audit-forged')
    action = next(row for row in bundle['action_catalog'] if row['display_name'] == technique['name'])
    rows = audit_bundle(bundle, 'forged', doc)
    row = next(row for row in rows if row['name'] == technique['name'])
    assert row['printed'] == row['compiled'] == 'BONUS_ACTION'
    assert 'Bonus Action' in describe_action(action)
    assert action_digest(action) is None
    # An Attack-action continuation is priced before the forged header.
    import copy
    continuation = copy.deepcopy(action)
    continuation['source_definition_id'] += '.continuation'
    continuation['parameters']['attack_action_rest'] = True
    continuation['economy'] = 'NONE'
    bundle['action_catalog'].append(continuation)
    row = next(row for row in audit_bundle(bundle, 'forged', doc)
               if row['id'] == continuation['source_definition_id'])
    assert row['printed'] == 'NONE' and row['issues'] == []
    continuation['economy'] = 'ACTION'
    row = next(row for row in audit_bundle(bundle, 'forged', doc)
               if row['id'] == continuation['source_definition_id'])
    assert 'printed_compiled' in row['issues']


def test_named_bonus_option_is_checked_independently_of_compiled_budget():
    from tests.h1_support import sheet
    from combat.factory_compiler import compile_character
    doc = sheet(['BRUTE_BASE_BRUTE_MANEUVERS'])
    bundle = compile_character(doc, actor_id='actor:factory.audit-overrun')
    action = next(row for row in bundle['action_catalog'] if row['display_name'] == 'Overrun (Bonus Action)')
    assert action['economy'] == 'BONUS_ACTION'
    action['economy'] = 'ACTION'  # simulate the precise future menu-cost regression
    rows = audit_bundle(bundle, 'overrun', doc)
    row = next(row for row in rows if row['name'] == 'Overrun (Bonus Action)')
    assert row['printed'] == 'BONUS_ACTION' and 'printed_compiled' in row['issues']


def test_slots_and_badges_cover_all_economies_without_losing_options():
    from combat.menu_rank import bounded_slots, slot_for
    from combat.action_economy import SPEND
    ranked = bounded_slots(list(LABELS), {key: slot_for(key) for key in LABELS})
    assert sorted(key for keys in ranked.values() for key in keys) == sorted(LABELS)
    from agent_seats.menu_pages import slot_candidate_keys
    options = {key: {'candidate_id': key} for key in LABELS}
    assert sorted(slot_candidate_keys(ranked, options, 'ACTION')) == sorted(LABELS)
    code = """
import {ECONOMY_GROUPS, ECONOMY_SLOTS, ECONOMY_SPEND, economyPills} from './static/tabletop/action-economy.js';
import {slotRows} from './static/tabletop/ranked-menu.js';
console.log(JSON.stringify({groups:ECONOMY_GROUPS,slots:ECONOMY_SLOTS,spend:ECONOMY_SPEND,
 rows:slotRows({actions:Object.keys(ECONOMY_SLOTS).map(economy=>({economy,label:economy,
 options:[{candidate_id:economy}]}))}),
 pills:economyPills({action:false,bonus_action:true,reaction:true})}));
"""
    result = subprocess.run(['node', '--input-type=module', '-e', code], cwd=ROOT,
                            text=True, capture_output=True, check=True)
    actual = json.loads(result.stdout)
    assert actual['groups'] == GROUPS
    assert actual['slots'] == LABELS
    assert actual['spend'] == SPEND
    ids = [row['id'] for rows in actual['rows'].values() for row in rows]
    assert sorted(ids) == sorted(LABELS)
    # Every surface's pill builder says in words whether each slot is ready or spent, and never drops Reaction.
    pills = actual['pills']
    assert 'Action: used' in pills and 'Bonus Action: ready' in pills and 'Reaction: ready' in pills
    assert pills.count('tt-pill') == 3


def test_offline_action_slot_and_card_renderers():
    result = subprocess.run(['node', '--test', '--test-isolation=none', '--test-reporter=tap',
                             'static/tabletop/ranked-menu.test.mjs', 'tests/tooltip_digest_dom.test.mjs'],
                            cwd=ROOT, text=True, capture_output=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr


def test_existing_seat_renderer_with_fallback_economy_sections():
    # Direct node:test execution retains individual assertion diagnostics;
    # node --test on Node 26 otherwise reports only a failing child filename.
    result = subprocess.run(['node', 'tests/seats_ui.test.mjs'], cwd=ROOT,
                            text=True, capture_output=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr


def test_shelter_uses_own_text_and_slot_at_table_and_reload(tmp_path):
    from tests.r1i_service_support import OWNER, fixture
    from tests.test_riders_c16 import SOWN
    from tests.test_r1i_round3 import reload
    from combat.tabletop import auto_buttons
    from combat.menu_rank import slot_for

    combat, table, mid, send, commit = fixture(tmp_path, [SOWN])
    engine = reload(tmp_path, mid)
    action = next(row.model_dump(mode='json') for row in engine.action_catalog.values()
                  if row.owner_id == OWNER and row.display_name == 'Verdant Response: Shelter')
    assert action['economy'] == 'NONE'
    assert 'description' not in action['parameters']  # correction also resolves sealed pre-fix rows
    assert 'Sow Living Claim' not in describe_action(action)
    assert 'Half Cover' in describe_action(action)
    assert action_digest(action) is None
    # Reload the stored compiled bundle via the service, as the sheet does.
    from tests.h1_support import sheet
    from combat.factory_compiler import compile_character
    bundle = compile_character(sheet([SOWN]), actor_id=OWNER)
    rows = audit_bundle(bundle, 'shelter')
    response = next(row for row in rows if row['name'] == 'Verdant Response: Shelter')
    assert response['sheet_group'] == 'no_action'
    assert slot_for(action['economy']) == 'No action'
    sow = next(row for row in rows if row['name'] == 'Sow Living Claim')
    assert sow['compiled'] == 'BONUS_ACTION' and sow['sheet_group'] == 'bonus'
    check_browser_contract(rows)
    assert response['badge'] == 'No action'
    commit(table.state(mid)['menu']['end_turn'])
    stored = reload(tmp_path, mid)
    persisted = stored.action_catalog[action['source_definition_id']].model_dump(mode='json')
    assert describe_action(persisted) == describe_action(action)


def test_full_action_economy_audit_guard(tmp_path):
    result = run_audit()
    write_report(result, tmp_path / 'audit.json')
    assert result['summary']['entries_audited'] > 0
    missing = required_derivations() - {row['derivation'] for row in result['entries']}
    assert not missing, f'Missing derivations: {sorted(missing)}; counts: {result["summary"]["derivations"]}'
    assert not result['errors'], result['errors']
    mismatches = [row for row in result['entries'] if row['issues']]
    assert not mismatches, (result['summary'], [(r['name'], r['issues'], r['printed'], r['compiled']) for r in mismatches])


def test_child_procedure_move_is_priced_independently_of_its_parent_header():
    from tests.h1_support import sheet
    from combat.factory_compiler import compile_character
    doc = sheet(['tianxia.subpath.qi.dust_cultivator.feature.dust_cloud'])
    bundle = compile_character(doc, actor_id='actor:factory.audit-dust')
    action = next(row for row in bundle['action_catalog'] if row['display_name'] == 'Dust Cloud: move')
    assert action['economy'] == 'NONE'
    # The move procedure shares the creation record's source: its own printed timing binds before comparison.
    row = next(row for row in audit_bundle(bundle, 'dust', doc) if row['name'] == 'Dust Cloud: move')
    assert row['printed'] == 'NONE' and row['comparison_basis'] == 'reviewed printed procedure scope'
    assert row['issues'] == []
    # The parent's Bonus Action creates the cloud; it must never become the moving procedure's price.
    action['economy'] = 'BONUS_ACTION'  # simulate the precise future reprice regression
    row = next(row for row in audit_bundle(bundle, 'dust', doc) if row['name'] == 'Dust Cloud: move')
    assert row['printed'] == 'NONE' and 'printed_compiled' in row['issues']


def test_child_heading_does_not_inherit_sibling_timing():
    from tests.h1_support import sheet
    from combat.factory_compiler import compile_character
    from tools.action_economy_audit import authority, child_section

    source = 'tianxia.subpath.qi.soul_collateral_contract_cultivator.feature.sovereign_soul_contract'
    doc = sheet([source], cl=20)
    bundle = compile_character(doc, actor_id='actor:factory.audit-sovereign')
    row = next(row for row in audit_bundle(bundle, 'sovereign', doc)
               if row['name'] == 'Sovereign Breach: Enforce the Pledged Penalty')
    assert row['printed'] is None and row['review_reason'] == 'No printed timing of its own: Sovereign Breach'
    assert 'printed_compiled' not in row['issues']
    heading, section = child_section('#### Breach\nAction: Action\n##### Breach detail\nReaction\n#### Next\nBonus Action', 'Breach detail: example')
    assert heading == 'Breach detail' and 'Bonus Action' not in section

    poison = sheet(['tianxia.talent.poison.coated_weapon'])
    poison_bundle = compile_character(poison, actor_id='actor:factory.audit-poison')
    row = next(row for row in audit_bundle(poison_bundle, 'poison', poison)
               if row['name'] == 'Coat a Weapon')
    assert row['printed'] == 'BONUS_ACTION' and row['issues'] == []

    mode = next(action for action in bundle['action_catalog']
                if (action.get('parameters', {}).get('typed') or {}).get('source') == source)
    mode['display_name'] = authority()[source]['name'] + ': test mode'
    mode['economy'] = 'NONE'
    # Use an explicit, unambiguous record header to check mode binding independent of the budget.
    from unittest.mock import patch
    from combat.status_text import printed_rules
    with patch('tools.action_economy_audit.printed_rules', return_value={**printed_rules(), source: 'Action: Action'}):
        row = next(row for row in audit_bundle(bundle, 'mode', doc) if row['name'] == mode['display_name'])
    assert row['printed'] == 'ACTION' and 'printed_compiled' in row['issues']


def test_use_confirmation_names_the_spent_slot_and_the_augment_ride():
    from tests.h1_support import sheet
    from combat.factory_compiler import compile_character
    from combat.history_feed import format_history_feed
    doc = sheet(['TAL_DAEMONIC_CULTIVATION_DEMON_MARK', 'TAL_DAEMONIC_CULTIVATION_DAEMONIC_AUGMENT'])
    bundle = compile_character(doc, actor_id='actor:factory.audit-daemonic')
    action = next(row for row in bundle['action_catalog']
                  if row['display_name'] == 'Demon Mark + Daemonic Augment: Bonus Damage')
    assert action['economy'] == 'BONUS_ACTION'
    # The card says Demon Mark is the Bonus Action and the augment rides on that same use.
    text = describe_action(action)
    assert 'Daemonic Augment: Bonus Damage rides on Demon Mark' in text
    assert 'together they spend your Bonus Action' in text
    # The log line for the use says which slot it spent (owner 2026-10-15).
    feed = format_history_feed(
        [{'event_type': 'INTENT_ACCEPTED', 'actor_id': 'guo', 'target_ids': ['foe'], 'sequence': 1,
          'source_definition_id': action['source_definition_id'], 'payload': {}}],
        [], pre_state=None, post_state={}, actor_names={'guo': 'Guo Yuan'},
        definition_names={action['source_definition_id']: action['display_name']},
        action_economies={action['source_definition_id']: 'BONUS_ACTION'})
    assert feed[0]['summary'] == ('Guo Yuan — Demon Mark + Daemonic Augment: Bonus Damage '
                                  '(used your Bonus Action).')
