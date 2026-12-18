"""SOL180 separates knowledge previews from actual legal area resolution."""
import json

import pytest

from combat import area_knowledge, area_safety, candidate_knowledge, placement_menu, senses, target_knowledge
from combat.gate2_runtime_models import Position
from combat.gate4_context import build_decision_context
from combat.gate4_policy import PolicyLibrary
from combat.gate5_service import CombatService
from combat.tabletop_service import TabletopService
from tests.placement_support import PLACEMENT_SQUARE, square_of
from tests.h1_support import ROOT
from tests.r10_fixup_support import cast_sender, commit
from tests.test_hidden_targeting import hidden_fight, LEFT, RIGHT

FIRE = 'FIRE_TAL_FIREBALL_ART'


def area_context(engine, ability):
    # Verbatim from tests/test_sol142_area_knowledge.py, slated for deletion
    # in the ruthless test cut; this file is its only importer.
    policy, _ = PolicyLibrary(ROOT).for_actor(LEFT)
    return [candidate for candidate in build_decision_context(engine, policy, for_ai=True).legal_candidates
            if ability in candidate.source_definition_id]


def action_of(engine, source=FIRE):
    return next(a for a in engine.action_catalog.values()
                if a.owner_id == LEFT and (a.parameters.get('typed') or {}).get('source') == source)


def test_unknown_occupancy_changes_neither_preview_nor_ai_metadata(tmp_path, monkeypatch):
    combat, table, mid = hidden_fight(tmp_path, monkeypatch, left_abilities=(FIRE,), left_primary='Stamina', greater_darkness=False)
    engine = combat._load_session(mid).engine
    actor, target = engine.state.actors[LEFT], engine.state.actors[RIGHT]
    engine.state.observations[actor.team_id].pop(RIGHT)
    assert target_knowledge.knowledge(engine, actor, target) is None
    action = action_of(engine)
    destination = Position(x=11, y=11)
    assert senses.perceives_cell(engine, actor, destination)
    before = area_context(engine, FIRE)
    preview = area_safety.preview(engine, actor, action, destination)
    assert preview[0] == 0
    # Counterfactual observations are intentionally not committed. Exercise the
    # actual player menu adapter on that view; a cold service read would restore
    # the saved observation and correctly count the remembered creature instead.
    from combat.gate4_context import build_decision_context
    from combat.gate4_policy import PolicyLibrary
    context = build_decision_context(engine, PolicyLibrary(ROOT).fallback())
    menu = TabletopService._menu({'context': context.model_dump(mode='json'), 'control_mode': 'MANUAL'},
        {a.entity_id: a.display_name for a in engine.state.actors.values()},
        {a.source_definition_id: a.display_name for a in engine.action_catalog.values()}, engine)
    group = next(g for g in menu['actions'] if g['label'] == 'Fireball Art')
    option = next(o for o in group['options'] if o['destination'] == {'x': 11, 'y': 11})
    assert option['expected_damage'] == 0
    target.position = Position(x=17, y=12)
    assert target_knowledge.knowledge(engine, actor, target) is None
    assert area_safety.preview(engine, actor, action, destination) == preview
    assert area_context(engine, FIRE) == before


def test_player_origin_and_preview_use_square_sight_and_remembered_location(tmp_path, monkeypatch):
    combat, table, mid = hidden_fight(tmp_path, monkeypatch, move=True, left_abilities=(FIRE,), left_primary='Stamina', greater_darkness=False)
    # A cold table read includes the remembered creature at (15,11), not its
    # hidden live (16,11). Center (11,11) catches only the remembered footprint.
    combat = CombatService(ROOT, tmp_path)
    table = TabletopService(combat, tmp_path)
    engine = combat._load_session(mid).engine
    actor = engine.state.actors[LEFT]
    state = table.state(mid)
    group = next(g for g in state['menu']['actions'] if g['label'] == 'Fireball Art')
    assert group['options']
    # The table menu is lazy: one picker root carries no destination, and its
    # squares are offered by the saved square-choice prompt (placement_support).
    result = table.act(mid, group['options'][0]['candidate_id'], state['menu']['decision_id'],
                       state['menu']['state_version'], state['last_sequence'], [])
    assert result['status'] == 'REACTION_REQUIRED'
    prompt = result['reaction']
    assert prompt['context']['reaction_source_id'] == PLACEMENT_SQUARE
    offered = [square_of(o) for o in prompt['choice']['options']]
    assert (11, 11, 0) in offered
    assert (15, 11, 0) not in offered
    for x, y, z in offered:
        assert senses.perceives_cell(engine, actor, Position(x=x, y=y, z=z))
    assert table.cancel_placement(mid, **prompt['cancel_action'])['status'] == 'CANCELLED'
    # The preview counts the remembered footprint at (15,11), not the live (16,11).
    caught, safety, _ = area_safety.preview(engine, actor, action_of(engine), Position(x=11, y=11))
    assert caught == 1
    assert safety['hostile_damage_by_id'] == {RIGHT: 21}
    # The AI picker expands to the same legal squares under observed knowledge.
    picker = next(c for c in area_context(engine, FIRE) if c.metadata.get('placement_picker'))
    with candidate_knowledge.query(engine):
        rows = [(c.destination, c.metadata) for c in placement_menu.cells(engine, picker)]
    option = next(m for destination, m in rows if destination == Position(x=11, y=11))
    assert option['hostiles_in_area'] == 1
    assert option['expected_damage'] == 21
    assert not area_knowledge.origin_allowed(engine, actor, action_of(engine), Position(x=15, y=11))


def test_legal_blast_hits_hidden_recipient_through_table_commit_and_reload(tmp_path, monkeypatch):
    combat, table, mid = hidden_fight(tmp_path, monkeypatch, left_abilities=(FIRE,), left_primary='Stamina', greater_darkness=False)
    engine = combat._load_session(mid).engine
    actor, target = engine.state.actors[LEFT], engine.state.actors[RIGHT]
    assert not target_knowledge.located(engine, actor, target)
    before_hp = target.current_hp
    assert senses.perceives_cell(engine, actor, Position(x=11, y=11))
    commit(cast_sender(combat, table, mid, 'Fireball Art', at=(11, 11)))
    fresh = CombatService(ROOT, tmp_path)._load_session(mid)
    assert fresh.engine.state.actors[RIGHT].current_hp < before_hp
    assert any(e.event_type == 'DAMAGE_COMMITTED' and RIGHT in e.target_ids
               for e in fresh.engine.events)
    assert area_knowledge.enabled(fresh.engine)
    assert fresh.verify()['status'] == 'PASS'


def test_explicit_unseen_permission_remains_and_old_policy_is_inert(tmp_path, monkeypatch):
    combat, table, mid = hidden_fight(tmp_path, monkeypatch, left_abilities=(FIRE, 'DARK_BASE_DARKNESS'), left_primary='Stamina', greater_darkness=False)
    engine = combat._load_session(mid).engine
    actor = engine.state.actors[LEFT]
    at = Position(x=15, y=11)
    assert not senses.perceives_cell(engine, actor, at)
    assert area_knowledge.origin_allowed(engine, actor, action_of(engine, 'DARK_BASE_DARKNESS'), at)
    assert not area_knowledge.origin_allowed(engine, actor, action_of(engine), at)
    for event in engine.events:
        event.payload.pop(area_knowledge.STAMP, None)
    assert not area_knowledge.enabled(engine)
    assert area_knowledge.origin_allowed(engine, actor, action_of(engine), at)
    assert area_safety.preview(engine, actor, action_of(engine), at)[0] == 1


def test_stamp_validation():
    events = [{'event_type': 'MATCH_CREATED', 'payload': {'area_knowledge_policy': 1}}]
    assert area_knowledge.saved_policy(events) == 1
    events[-1]['payload']['area_knowledge_policy'] = True
    with pytest.raises(ValueError):
        area_knowledge.saved_policy(events)


def test_area_policy_survives_commit_and_cold_reload(tmp_path, monkeypatch):
    from combat.gate4_persistence import Gate4Persistence
    from tests.persistence_support import end_turn
    old = Gate4Persistence(ROOT, tmp_path).create_match(match_seed='area-policy-persistence')
    end_turn(old)
    assert area_knowledge.enabled(old.engine)
    permissions = area_knowledge.saved_origin_permissions(old.engine.events)
    # The fresh binding must really read the patched source, not a cached file version.
    monkeypatch.setattr(area_knowledge, '_BINDINGS', {})
    monkeypatch.setattr(area_knowledge, 'printed_rules', lambda root: {})
    fresh = Gate4Persistence(ROOT, tmp_path).load_match(old.match_id)
    assert area_knowledge.enabled(fresh.engine)
    assert area_knowledge.saved_origin_permissions(fresh.engine.events) == permissions
    assert fresh.verify()['status'] == 'PASS'


def test_source_change_cannot_change_saved_origins_through_table_commit_reload(tmp_path, monkeypatch):
    # Only the mutable prose file is copied. Everything else stays symlinked to
    # the checkout; no private fixture or complete app copy is required.
    source = tmp_path / 'source'
    rules_relative = 'authority/typed_mechanics/rules_text.json'
    rules_path = source / rules_relative
    rules_path.parent.mkdir(parents=True)
    for parent in ('', 'authority', 'authority/typed_mechanics'):
        excluded = {'': 'authority', 'authority': 'typed_mechanics',
                    'authority/typed_mechanics': 'rules_text.json'}[parent]
        for path in (ROOT / parent).iterdir():
            if path.name != excluded:
                (source / parent / path.name).symlink_to(path, target_is_directory=path.is_dir())
    prose = json.loads((ROOT / rules_relative).read_text())
    # Synthetic initial prose through the one loader seam (status_text.RULES_TEXT_PATH):
    # the printed Darkness text no longer carries the unseen-origin sentence (OLDDATAOD10).
    prose['DARK_BASE_DARKNESS'] = 'Create Darkness centered anywhere within range.'
    prose[FIRE] = 'Create fire at a point you can see within range.'
    rules_path.write_text(json.dumps(prose))
    from combat import status_text
    monkeypatch.setattr(status_text, 'RULES_TEXT_PATH', rules_path)
    status_text.printed_rules.cache_clear()
    from tests import test_hidden_targeting
    monkeypatch.setattr(test_hidden_targeting, 'ROOT', source)
    data = tmp_path / 'data'
    combat, table, mid = hidden_fight(data, monkeypatch,
        left_abilities=(FIRE, 'DARK_BASE_DARKNESS'), left_primary='Stamina', greater_darkness=False)
    engine = combat._load_session(mid).engine
    permissions = area_knowledge.saved_origin_permissions(engine.events)
    at = Position(x=15, y=11)
    assert not senses.perceives_cell(engine, engine.state.actors[LEFT], at)
    assert permissions['DARK_BASE_DARKNESS'] == 0
    assert area_knowledge.origin_allowed(engine, engine.state.actors[LEFT], action_of(engine, 'DARK_BASE_DARKNESS'), at)
    assert not area_knowledge.origin_allowed(engine, engine.state.actors[LEFT], action_of(engine), at)
    # Simulate a new process reading changed authority: reverse both permissions.
    prose['DARK_BASE_DARKNESS'] = 'Create Darkness at a point you can see within range.'
    prose[FIRE] = 'Create fire centered anywhere within range.'
    rules_path.write_text(json.dumps(prose))
    assert area_knowledge.bind_origin_permissions(source).get('DARK_BASE_DARKNESS', 1) == 1
    assert area_knowledge.bind_origin_permissions(source)[FIRE] == 0
    combat = CombatService(source, data)
    table = TabletopService(combat, data)
    fresh = combat._load_session(mid)
    assert area_knowledge.saved_origin_permissions(fresh.engine.events) == permissions
    state = table.state(mid)
    groups = {g['label']: g for g in state['menu']['actions']}
    offered = {}
    for label in ('Darkness', 'Fireball Art'):
        cid = groups[label]['options'][0]['candidate_id']
        result = table.act(mid, cid, state['menu']['decision_id'], state['menu']['state_version'], state['last_sequence'], [])
        assert result['status'] == 'REACTION_REQUIRED'
        prompt = result['reaction']
        assert prompt['context']['reaction_source_id'] == PLACEMENT_SQUARE
        offered[label] = {square_of(o) for o in prompt['choice']['options']}
        assert table.cancel_placement(mid, **prompt['cancel_action'])['status'] == 'CANCELLED'
    assert (at.x, at.y, at.z) in offered['Darkness']
    assert (at.x, at.y, at.z) not in offered['Fireball Art']
    commit(cast_sender(combat, table, mid, 'Darkness', at=(15, 11)))
    reloaded = CombatService(source, data)._load_session(mid)
    assert area_knowledge.saved_origin_permissions(reloaded.engine.events) == permissions
    assert reloaded.verify()['status'] == 'PASS'


def test_missing_or_invalid_saved_origin_binding_is_not_reinferred():
    with pytest.raises(ValueError, match='no saved area origin permissions'):
        area_knowledge.saved_origin_permissions([])
    with pytest.raises(ValueError, match='invalid'):
        area_knowledge.saved_origin_permissions([{'event_type': 'MATCH_CREATED',
            'payload': {area_knowledge.ORIGIN_AUTHORITY: {'source': False}}}])


def test_folded_suppression_lazy_imports_resolve_and_run():
    """ENGINLIVE20F1: folded suppression code must not import collapsed .ext<module> names.

    Moved here from test_sol90_magical_suppression.py in ENGINEINR1RB2:
    main deleted that file (owner test cuts) while the branch had added
    this check; main's delete stands and the new test lives on here.
    """
    import ast
    import importlib
    from pathlib import Path
    from types import SimpleNamespace

    engine = SimpleNamespace(state=SimpleNamespace(zones={}, round_number=1, current_slot_index=0))
    by = SimpleNamespace(entity_id='actor:x', turns_started=2, display_name='X')
    assert area_safety._until(engine, by, {'rounds': 1})[1] == 'for 1 rounds'
    area_safety.binding_restores(engine, 'CONDITION_REMOVED', {})
    area_safety.sweep(engine)  # every turn start: a bad lazy import here kills the fight

    # The multi-area choice in suppress_area is not reached above, so check every
    # lazy relative import in this file resolves to a real module and name.
    tree = ast.parse(Path(area_safety.__file__).read_text(encoding='utf-8'))
    checked = 0
    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom) or node.level != 1:
            continue
        dotted = 'combat.' + node.module if node.module else 'combat'
        module = importlib.import_module(dotted)
        for alias in node.names:
            if alias.name == '*':
                continue
            if not hasattr(module, alias.name):
                importlib.import_module(f'{dotted}.{alias.name}')
        checked += 1
    assert checked > 0
