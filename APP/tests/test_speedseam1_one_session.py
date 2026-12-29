"""One saved session and one square choice per table action (SPEEDSEAM1)."""
from tests.table_act_support import row_aim
import inspect


from combat import placement_menu
from combat.choice_presentation import option_cell
from combat import needle
from combat.gate2_runtime_models import Position
from combat.gate4_engine import Gate4ControllerEngine
from tests.test_tabletop_speed import _Counter
from tests.worker2_support import fixture


class TraceCounter(_Counter):
    """The tabletop counter plus the caller of each expensive operation."""
    def __init__(self, monkeypatch):
        self.load_sites, self.build_sites, self.slow_sites = [], [], []
        super().__init__(monkeypatch)
        counted = Gate4ControllerEngine.legal_candidates

        def generate(engine):
            self.build_sites.append(self.site())
            return counted(engine)

        monkeypatch.setattr(Gate4ControllerEngine, 'legal_candidates', generate)
        resolve = placement_menu.resolve

        def binding(engine, actor, action, root, intent):
            if root.metadata.get('placement_picker') and intent.placement_destination is None:
                self.slow_sites.append(self.site())
            return resolve(engine, actor, action, root, intent)

        monkeypatch.setattr(placement_menu, 'resolve', binding)

    @staticmethod
    def site():
        return ' <- '.join(f'{f.function}:{f.lineno}' for f in inspect.stack()[2:8])

    def watch(self, combat):
        load = combat.persistence.load_match

        def loading(*args, **kwargs):
            self.load_sites.append(self.site())
            return load(*args, **kwargs)

        self.monkeypatch.setattr(combat.persistence, 'load_match', loading)
        return self

    def reset(self):
        self.load_sites.clear()
        self.build_sites.clear()
        self.slow_sites.clear()

    def counts(self):
        return (f'loads={len(self.load_sites)} {self.load_sites}; '
                f'builds={len(self.build_sites)} {self.build_sites}; '
                f'slow={len(self.slow_sites)} {self.slow_sites}')


def test_area_picker_answer_then_commit_does_not_rechoose(tmp_path, monkeypatch):
    monkeypatch.setenv('CF_EMBED_MENU', '0')
    combat, table, mid = fixture(tmp_path, ['tianxia.talent.air.court_of_the_four_winds_air_domain'])
    menu = table.state(mid)['menu']
    root = next(c for c in combat._legal_candidates(table.fights.session(mid))
                if c.metadata.get('placement_picker') and 'Gather Current: Press' in c.display_name)
    first = table.act(mid, root.candidate_id, menu['decision_id'], menu['state_version'], 0, **row_aim(root))
    assert first['status'] == 'REACTION_REQUIRED'
    prompt = first['reaction']
    assert prompt['context']['reaction_source_id'] == placement_menu.CHOICE
    # Choose a real offered square, not necessarily the recommendation.
    options = [row['id'] for row in prompt['choice']['options']]
    option = next(value for value in reversed(options) if value not in prompt['choice']['preferred'])
    answer = {**prompt['context'], 'selection': 'USE', 'option_ids': [option]}
    selected_cells = []
    ask = needle.ask

    def capture_ask(engine, intent, checkpoint, chooser, choice_id, *args, **kwargs):
        selected = ask(engine, intent, checkpoint, chooser, choice_id, *args, **kwargs)
        if choice_id == placement_menu.CHOICE:
            selected_cells.extend(selected)
        return selected

    monkeypatch.setattr(needle, 'ask', capture_ask)
    result = table.act(mid, root.candidate_id, menu['decision_id'], menu['state_version'], 0, [answer], **row_aim(root))
    assert result['status'] == 'COMMITTED'
    # The square is already bound into the intent, so the continuation does
    # not ask the picker again; the supplied option is the chosen square.
    assert selected_cells == []
    session = table.fights.session(mid)
    journal, _ = session.store.read_journal()
    commit = next(row for row in reversed(journal) if row['record_type'] == 'COMMIT')
    prepare = next(row for row in reversed(journal) if row['record_type'] == 'PREPARE')
    selected_position = Position.model_validate(option_cell(option))
    assert Position.model_validate(commit['intent']['placement_destination']) == selected_position
    assert Position.model_validate(prepare['intent']['placement_destination']) == selected_position
    assert any(z.center == selected_position for z in session.engine.state.zones.values())


def test_readers_reuse_the_warm_session_without_changing_it(tmp_path, monkeypatch):
    monkeypatch.setenv('CF_EMBED_MENU', '0')
    combat, table, mid = fixture(tmp_path, [], ask=False)
    table.prewarm_menus = False
    menu = table.state(mid)['menu']
    session = table.fights.session(mid)
    before = session.engine.state.model_dump(mode='json')
    grid = session.engine.grid
    geometry = (set(grid.blocked), set(grid.opaque), set(grid.cover), dict(grid.base_movement_cost))
    counts = TraceCounter(monkeypatch).watch(combat)
    source = menu['actions'][0]['source_definition_id']
    move = next(m for m in menu['moves'] if m['movement_mode'] == 'walk')
    calls = [
        ('expand_action', lambda: table.expand_action(mid, source, menu['decision_id'], menu['state_version'])),
        ('preview_destination', lambda: table.preview_destination(mid, menu['decision_id'], menu['state_version'],
                                                                   menu['actor_id'], move['destination'])),
        ('preview_move_path', lambda: table.preview_move_path(mid, menu['decision_id'], menu['state_version'],
                                                               menu['actor_id'], move['path'])),
        ('summary', lambda: table.summary(mid)),
        ('state with menu', lambda: table.state(mid, fog=True)),
    ]
    # Every reader reuses the warm session (no disk load) and leaves its
    # state and grid contents unchanged. Container identity is not kept:
    # preview_destination's sync_walls rebuilds equal wall containers on the
    # engine it now shares (zones.sync_walls), which is content, not change.
    for name, call in calls:
        counts.reset()
        call()
        assert len(counts.load_sites) == 0, f'{name}: {counts.counts()}'
        assert table.fights.session(mid) is session, name
        assert session.engine.state.model_dump(mode='json') == before, name
        assert (grid.blocked, grid.opaque, grid.cover, grid.base_movement_cost) == geometry, name

    # Exercise the worker synchronously; no background test jobs. It too
    # reuses the warm session instead of loading the fight again.
    counts.reset()
    table._warm_requests[mid] = menu['state_version']
    table._warm_menus()
    assert len(counts.load_sites) == 0, f'warm_menus: {counts.counts()}'
    assert table.fights.session(mid) is session
    assert session.engine.state.model_dump(mode='json') == before
