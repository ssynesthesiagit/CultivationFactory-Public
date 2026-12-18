"""SOL150 retained-base captures with read-only-Git baseline trees.

The baseline subprocess imports from a complete retained Git archive tree, so
no repository write (worktree registration) is required and these captures also
run where .git is read-only (the heavyq sandbox). The compiler reads the
retained authority file supplied by the parent test. All capture data stays
inside the test's disk-backed temporary directory.
"""
import json
from pathlib import Path
import shutil
import subprocess
import sys

from tests.git_baseline_tree import extract_revision

APP = Path(__file__).resolve().parents[1]


def baseline(revision, authority):
    """Load a complete retained tree, including rules data, in an isolated process.

    Extract the revision from Git's object store rather than registering a
    worktree, so the capture needs no write access to .git. Importing Python
    blobs alone cannot restore resources opened relative to module files. The
    supplied authority is retained for callers that intentionally snapshot that
    input.
    """
    global APP
    repository = APP.parent
    worktree = Path(authority).parent / 'baseline-tree'
    extract_revision(revision, repository, worktree)
    APP = worktree / 'APP'
    sys.path.insert(0, str(APP))
    from combat import factory_compiler, typed_executor
    assert Path(factory_compiler.__file__).is_relative_to(worktree)
    assert typed_executor.RULES_PATH.is_relative_to(worktree)
    expected_rules = subprocess.check_output(
        ['git', 'show', f'{revision}:APP/combat/rules/typed_conditions.json'], cwd=repository)
    assert typed_executor.RULES_PATH.read_bytes() == expected_rules
    factory_compiler.TYPED_AUTHORITY = Path(authority)
    return repository, worktree


ME, FOE, CASTER = (f"actor:factory.sol150-{name}" for name in ("tabik", "wen", "lingfeng"))


def fight(path, mids=(), *, actions=(), third=False, third_ally=False, action_owner=ME):
    from combat.factory_compiler import compile_character
    from combat.gate2_runtime_models import ActionDefinition
    from combat.gate5_service import CombatService
    from combat.tabletop_service import TabletopService
    from tests.h1_support import ROOT, sheet

    docs = [sheet(list(mids), cl=12, primary="Stamina"), sheet([], cl=12)]
    ids = [ME, FOE]
    if third:
        docs.append(sheet(["DISEASE_BASE_RAISE_THE_QUARANTINE_VEIL"], cl=12))
        ids.append(CASTER)
    bundles = []
    for aid, doc, name in zip(ids, docs, ("Tabik", "Wen Xue", "Lingfeng")):
        doc["identity"]["display_name"] = name
        bundles.append(compile_character(doc, actor_id=aid, reaction_plan={"ask": True}))
    for label, effects, duration in actions:
        action = ActionDefinition(source_definition_id=f"action:typed.sol150.{label.replace(' ', '_')}",
            display_name=label, owner_id=action_owner, economy="ACTION", resolution_kind="TYPED", target_kind="SELF",
            concentration=bool(duration.get("concentration")),
            parameters={"typed": {"effects": effects, "duration": duration, "riders": [], "numbers": {"cl": 12}}})
        bundle = bundles[ids.index(action_owner)]
        bundle["action_catalog"].append(action.model_dump(mode="json"))
        bundle["actor_template"]["action_ids"].append(action.source_definition_id)
    combat = CombatService(ROOT, path)
    table = TabletopService(combat, path)
    bundles = [combat._with_prefight(bundle, {aid: [] for aid in ids}) for bundle in bundles]
    teams = {aid: "team:factory" if aid == ME or (third_ally and aid == CASTER) else "team:opponents" for aid in ids}
    positions = {ME: {"x": 3, "y": 6}, FOE: {"x": 4, "y": 6}, CASTER: {"x": 2, "y": 7}}
    mid = combat._finish_factory_match(bundles, ids, teams, {aid: positions[aid] for aid in ids},
        combat.factory_arenas(include_retired=True)["battlefield:factory_pillar_arena"],
        [aid for aid in ids if teams[aid] == "team:factory"], [aid for aid in ids if teams[aid] == "team:opponents"],
        control_modes={aid: "MANUAL" for aid in ids}, match_seed="SOL150", display_name="Text regression",
        maximum_rounds=10)["match_id"]
    return combat, table, mid


def act(table, mid, label=None, *, answers=(), at=None):
    state = table.state(mid)
    menu = state["menu"]
    if label is None:
        cid = menu["end_turn"]
    else:
        groups = [g for g in menu["actions"] if g["label"] == label]
        assert groups, (label, [g["label"] for g in menu["actions"]])
        options = groups[0]["options"]
        matching = [o for o in options if at is None or (o.get("destination") is not None
                    and all(o["destination"].get(key, 0) == value for key, value in at.items()))]
        assert matching, (label, at, [o.get("destination") for o in options])
        cid = matching[0]["candidate_id"]
    return table.act(mid, cid, menu["decision_id"], menu["state_version"], state["last_sequence"], list(answers))


def my_turn(table, mid, actor_id=ME):
    for _ in range(8):
        if table.state(mid)["menu"]["actor_id"] == actor_id:
            return
        assert act(table, mid)["status"] == "COMMITTED"
    raise AssertionError("player's turn did not arrive")


def capture(data, scenario):
    from combat.gate5_service import CombatService
    checkpoint = None
    legal_choices = None
    if scenario.startswith('stock:'):
        from combat.gate4_context import build_decision_context
        service = CombatService(APP, data)
        session = service.persistence.create_match(match_seed=scenario.split(':')[1], maximum_rounds=3)
        choices, legal_choices = [], []
        for _ in range(120):
            if session.engine.state.terminal_result is not None:
                break
            legal_choices.append([[c.candidate_id, c.display_name] for c in session.engine.legal_candidates()])
            policy, _ = service.policies.for_actor(session.engine.state.current_actor_id)
            choice = service.controller.choose_primary_action(build_decision_context(session.engine, policy, for_ai=True))
            choices.append(choice.intent.model_dump(mode='json'))
            session.execute_controller_choice(choice, controller=service.controller, policy_library=service.policies)
        assert session.engine.state.terminal_result is not None, 'stock capture did not finish'
        session = CombatService(APP, data)._load_session(session.match_id)
    else:
        actions = []
        talents = ['FIRE_TAL_FIREBALL_ART'] if scenario == 'fireball' else [
            'TAL_DARK_MELD', 'TAL_DARK_DARKVISION', 'TAL_DARK_CLEARSIGHT']
        service, table, mid = fight(data, talents, actions=actions)
        my_turn(table, mid)
        if scenario == 'fireball':
            assert act(table, mid, 'Fireball Art', at={'x': 4, 'y': 6, 'z': 0})['status'] == 'COMMITTED'
        else:
            assert act(table, mid, 'Meld: Darkvision')['status'] == 'COMMITTED'
            act(table, mid); my_turn(table, mid)
            assert act(table, mid, 'Meld: Clearsight')['status'] == 'COMMITTED'
            act(table, mid); my_turn(table, mid)
            assert act(table, mid, 'End test concentration')['status'] == 'COMMITTED'
        engine = service._load_session(mid).engine
        checkpoint = {'state': engine.state.model_dump(mode='json'),
                      'events': [e.model_dump(mode='json') for e in engine.events],
                      'rolls': [r.model_dump(mode='json') for r in engine.rolls]}
        for actor in (ME, FOE):
            service.set_controller_mode(mid, actor_id=actor, controller_mode='LOCAL_AUTO')
        choices = []
        for _ in range(12):
            state = table.state(mid)
            if state['presentation']['terminal']:
                break
            response = table.auto_step(mid, state['last_sequence'])
            assert response['status'] == 'COMMITTED', response
        session = service._load_session(mid)
    assert session.verify()['status'] == session.mechanical.replay()['status'] == 'PASS'
    journal = session.store.match_dir / 'ControllerJournal.ndjson'
    records = [json.loads(line) for line in journal.read_text().splitlines()]
    if checkpoint is not None:
        choices = [row['primary_decision_record']['selected_candidate_id'] for row in records
                   if (row.get('primary_decision_record') or {}).get('controller_id') == 'controller:local_deterministic.gate4']
    result = {'choices': choices,
            'controller_journal': records,
            'events': [e.model_dump(mode='json') for e in session.engine.events],
            'rolls': [r.model_dump(mode='json') for r in session.engine.rolls],
            'state': session.engine.state.model_dump(mode='json')}
    if legal_choices is not None:
        result['legal_candidates'] = legal_choices
    if checkpoint is not None:
        result['ability_checkpoint'] = checkpoint
    return result


if __name__ == '__main__':
    retained = None
    try:
        if len(sys.argv) > 3:
            retained = baseline(sys.argv[3], sys.argv[4])
        print(json.dumps(capture(Path(sys.argv[1]), sys.argv[2]), sort_keys=True, separators=(',', ':')))
    finally:
        if retained is not None:
            _repository, worktree = retained
            shutil.rmtree(worktree, ignore_errors=True)
