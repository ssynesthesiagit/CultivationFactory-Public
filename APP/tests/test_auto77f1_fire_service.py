"""AUTO77f1 (the AUTO77 pre-merge review) at the service: Burning Weapon really pauses a manual table with its weapon
choice, and the option picked is the one that burns.

The table-level rules live in tests/test_auto77_fire.py; this drives the same printed effect through the real
CombatService + TabletopService (MANUAL control modes, so the owner of the choice is really asked).
"""

from __future__ import annotations

from tests.r1i_service_support import OWNER, fixture

BURN = 'FIRE_TAL_BURNING_WEAPON'
KIT = {'starting_kit': {'items': [{'item_id': 'tianxia.mortal.weapon.fu', 'name': 'Fu (Short Axe)', 'quantity': 1}]}}


def _run(table, mid, cid, answer):
    """Press one table button and answer every pause it raises with ``answer(choice, ids)``; None declines."""
    answers = []
    for _ in range(24):
        menu = table.state(mid)['menu']
        result = table.act(mid, cid, menu['decision_id'], menu['state_version'], 0, list(answers))
        if result['status'] == 'COMMITTED':
            return result
        assert result['status'] == 'REACTION_REQUIRED', result
        prompt = result['reaction']
        reply = {**prompt['context'], 'selection': 'DECLINE'}
        choice = prompt.get('choice')
        if choice is not None:
            ids = list(choice.get('preferred') or [row['id'] for row in choice['options']])
            chosen = answer(prompt, choice, ids)
            if chosen is not None:
                reply.update(selection='USE', option_ids=tuple(chosen))
        answers.append(reply)
    raise AssertionError('too many prompts')


def _candidate(combat, table, mid, label, near=None):
    """The first table option on the button(s) named by ``label``; ``near`` keeps the ones aimed at that creature (a
    creature target) or nearest that square (an area aimed at a cell)."""
    groups = [group for group in table.state(mid)['menu']['actions'] if group['label'].startswith(label)]
    assert groups, sorted({group['label'] for group in table.state(mid)['menu']['actions']})
    # A square-placed row is one picker row since 0b7a87b01; its squares are the engine's exact candidates for that
    # row's source, which is what the square picker submits.
    engine = combat._load_session(mid).engine
    squares = {group['source_definition_id']: [
        {'candidate_id': c.candidate_id, 'destination': c.destination.model_dump(mode='json'), 'target_ids': list(c.target_ids)}
        for c in engine.legal_candidates()
        if c.source_definition_id == group['source_definition_id'] and c.destination is not None and c.destination.z == 0]
        for group in groups}
    rows = [row for group in groups
            for row in (squares[group['source_definition_id']]
                        if not any(o.get('destination') or o.get('target_ids') for o in group['options'])
                        and squares[group['source_definition_id']] else group['options'])]
    if near is None:
        return rows[0]['candidate_id']
    here = combat._load_session(mid).engine.state.actors[near].position if near else None
    if here is None:
        return rows[0]['candidate_id']
    def distance(row):
        cell = row.get('destination')
        if cell is None:
            return 0 if near in (row.get('target_ids') or ()) else 99
        return abs(cell['x'] - here.x) + abs(cell['y'] - here.y)
    return min(rows, key=distance)['candidate_id']


def _condition(actor, name):
    return [row for row in actor.conditions.values() if row.condition_id == f'condition:typed.{name}']


def test_burning_weapon_asks_the_owner_which_strike_burns_and_the_answer_is_honoured(tmp_path):
    """The printed "one weapon, unarmed strike, or natural weapon" is a real table question with real answers: the pause
    carries the bearer's weapons by name, and the option picked is the one that burns.

    Before this the plug-in raised a choice id nothing owned, so combat/choice_checkpoints.py supplied no option
    specification and the engine fell back to legacy reaction handling that never offers these weapons."""
    combat, table, mid, _send, _commit = fixture(tmp_path, [BURN], owner_kit=KIT, owner_dc=30)
    asked = []

    def watch(prompt, choice, ids):
        asked.append((prompt['context']['reaction_source_id'], [row.get('label') for row in choice['options']]))
        return ['unarmed']

    assert _run(table, mid, _candidate(combat, table, mid, 'Burning Weapon', OWNER), watch)['status'] == 'COMMITTED'
    assert [source for source, _labels in asked] == ['choice:fire.imbue_weapon'], asked
    labels = [str(label) for _source, rows in asked for label in rows]
    assert any('Fu (Short Axe)' in label for label in labels), labels
    assert not any('tianxia.mortal' in label for label in labels), labels
    assert any('unarmed strike' in label for label in labels), labels
    (state,) = _condition(combat._load_session(mid).engine.state.actors[OWNER], 'state.burning_weapon')
    assert state.data['numbers']['weapon'] == 'unarmed', state.data
    assert state.expires_on == 'CONCENTRATION_END', state.expires_on
