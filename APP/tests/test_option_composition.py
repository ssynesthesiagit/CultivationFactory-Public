"""Local drafts retain the engine's full legal choices and commit through the table.

The retired ``combat.ext.blossom`` plug-in owned its own setup condition and its own scene fixture. The live
storage-only chooser contract is ``combat.ext.setting_choices.composition_spec``: the compiler seals a
``shape_zone``/``toggle_augment`` effect on a free self action and the manifest is read back off that action's own
parameters, so the same drafts can be exercised with any character that owns one kind of area and one augment.
"""
import json
import os
import re
import subprocess
from itertools import product
from pathlib import Path

import pytest

from combat import factory_compiler, option_text, status_text, zones
from combat.factory_compiler import compile_character
from combat.option_composition import prepare
from combat.tabletop import TabletopError, auto_buttons
from tests.hunt36_support import LEFT, fight, turn
from tests.option_tooltip_support import OWNER, sheet

ROOT = Path(__file__).resolve().parents[1]

# One kind of area with two talents that change it (so Shape has more than one option), an augment on that same
# technique, and a second kind of area with its own shape -- three independent stored choices in one draft.
TALENTS = ['DARK_BASE_DARKNESS', 'TAL_DARK_NUMBING_DARKNESS', 'tianxia.talent.dark.pure_darkness_pitch_black', 'TAL_DARK_THICK_DARKNESS',
           'TAL_DARK_PERSISTENT_DARKNESS', 'FLOWERS_BASE_FRAGRANCE', 'TAL_FLOWERS_LINGERING_FRAGRANCE']
NUMBING = 'Shape Darkness: Numbing Darkness'
PERSISTENT = 'Augment Darkness: Persistent Darkness'
FRAGRANT = 'Shape Fragrance: Fragrant Veil'


def reload(root, mid):
    """Read the committed match back from disk in a fresh service, and prove the journal replays."""
    from combat.gate5_service import CombatService
    loaded = CombatService(ROOT, root)._load_session(mid)
    assert loaded.verify()["status"] == loaded.mechanical.replay()["status"] == "PASS"
    return loaded.engine


def _manifest(menu: dict) -> dict:
    return menu.get('composition') or {}


def _pick(menu: dict, label: str) -> dict:
    """One manifest entry by the label the fight button shows."""
    return next(spec for spec in _manifest(menu).values() if spec['label'] == label)


@pytest.fixture
def draft_fight(tmp_path, monkeypatch):
    monkeypatch.setenv('CF_EMBED_MENU', '0')
    combat, table, mid = fight(tmp_path, TALENTS, cl=5, seed='OPTCOMP')
    turn(combat, table, mid)
    menu = table.state(mid)['menu']
    shape, augment, fragrance = _pick(menu, NUMBING), _pick(menu, PERSISTENT), _pick(menu, FRAGRANT)
    sources = [shape['source'], augment['source'], fragrance['source']]
    payload = dict(actor_id=LEFT, decision_id=menu['decision_id'], state_version=menu['state_version'],
                   sources=sources, source_definition_id=shape['family'], request_id='three-choices')
    return combat, table, mid, payload


def _conditions(engine, condition_id):
    return [c.data for c in engine.state.actors[LEFT].conditions.values() if c.condition_id == condition_id]


def test_three_choices_preview_is_read_only_and_scoped_then_commit_reloads(draft_fight, tmp_path, monkeypatch):
    combat, table, mid, payload = draft_fight
    session = combat._load_session(mid)
    journal = session.store.journal_path.read_bytes()
    def forbidden(*args, **kwargs):
        raise AssertionError('A chooser rebuilt the full menu/state/ranking')
    with monkeypatch.context() as m:
        m.setattr(table, 'state', forbidden)
        m.setattr(table, '_rank_menu', forbidden)
        m.setattr(combat, 'decision', forbidden)
        from combat.gate4_engine import Gate4ControllerEngine
        m.setattr(Gate4ControllerEngine, 'legal_candidates', forbidden)
        result = table.preview_composition(mid, payload)
    assert session.store.journal_path.read_bytes() == journal
    probe, expected = prepare(table, mid, payload)
    assert expected
    sources = {c.source_definition_id for c in expected}
    native = [c for c in probe.legal_candidates() if c.source_definition_id in sources]
    assert [c.model_dump(mode='json') for c in expected] == [c.model_dump(mode='json') for c in native]
    options = [o for g in result['menu']['actions'] for o in g['options']]
    assert all(o['destination'] is not None for o in options)
    assert not any(g.get('placement_picker') for g in result['menu']['actions'])
    assert {o['candidate_id'] for o in options} == {c.candidate_id for c in native}
    chosen = next(o for o in options if o['destination'] is not None)
    reply = table.commit_composition(mid, payload, chosen['candidate_id'], 0)
    assert reply['status'] == 'COMMITTED'
    engine = reload(tmp_path, mid)
    # All three stored choices landed, each on its own key: the shaped talents of the Darkness, its augment, and the
    # second kind of area's own shape.
    shapes = {row['zone']: row['talents'] for row in _conditions(engine, zones.SHAPING)}
    assert shapes == {'DARK_BASE_DARKNESS': ['TAL_DARK_NUMBING_DARKNESS'],
                      'FLOWERS_BASE_FRAGRANCE': ['TAL_FLOWERS_FRAGRANT_VEIL']}, shapes
    assert [row['augments'] for row in _conditions(engine, 'condition:typed.augments')] == [
        ['TAL_DARK_PERSISTENT_DARKNESS']]
    zone = next(z for z in zones.typed_zones(engine) if z.owner_id == LEFT)
    assert zone.trigger_profile['talents'] == ['Numbing Darkness']
    assert zone.trigger_profile['augments'] == ['Persistent Darkness']


def test_invalid_and_stale_drafts_cannot_write(draft_fight):
    combat, table, mid, payload = draft_fight
    path = combat._load_session(mid).store.journal_path
    before = path.read_bytes()
    with pytest.raises(TabletopError):
        table.preview_composition(mid, {**payload, 'sources': ['turn:end']})
    with pytest.raises(TabletopError):
        table.preview_composition(mid, {**payload, 'state_version': payload['state_version'] + 1})
    with pytest.raises(TabletopError):
        table.commit_composition(mid, payload, 'candidate:made-up', 0)
    assert path.read_bytes() == before


def test_client_choice_combinations_equal_server_validated_set(draft_fight):
    from combat.canonical import canonical_sha256
    from combat.settings_service import COMPOSITION_KIND, validate_batch
    from combat.gate2_runtime_models import ActionIntent
    combat, table, mid, payload = draft_fight
    engine = combat._load_session(mid).engine
    menu = table.state(mid)['menu']
    family = _pick(menu, NUMBING)['family']
    groups = {}
    for cid, spec in _manifest(menu).items():
        # A clear row is not an independent choice: it retires the family's toggles instead of setting one.
        if spec['mode'] != 'clear' and spec['family'] == family:
            groups.setdefault(tuple(spec['key']), []).append(cid)
    assert len(groups) == 2, groups
    combinations = list(product(*groups.values()))
    expected = []
    for ids in combinations:
        sources = [_manifest(menu)[cid]['source'] for cid in ids]
        binding = {'kind': COMPOSITION_KIND, 'sources': sources}
        intent = ActionIntent(intent_id='test:choices', decision_id='settings:v1',
            candidate_id=canonical_sha256(binding), actor_id=LEFT, target_ids=(LEFT,), state_version=engine.state.state_version)
        assert len(validate_batch(engine, intent, binding)) == len(sources)
        expected.append(sources)
    script = """
      import {OptionDraft} from './static/tabletop/option-composition.js';
      let text=''; for await (const part of process.stdin) text+=part;
      const {menu, combinations} = JSON.parse(text);
      console.log(JSON.stringify(combinations.map(ids=>{
        const draft = new OptionDraft(menu,'fight'); ids.forEach(id=>draft.choose(id));
        return draft.request('ability','request').sources;
      })));
    """
    result = subprocess.run(['node', '--input-type=module', '-e', script], cwd=str(ROOT),
        input=json.dumps({'menu': menu, 'combinations': combinations}), text=True, capture_output=True)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == expected


def test_composed_setting_batch_is_journaled_once_across_retry_and_reload(draft_fight):
    from combat.settings_service import COMPOSITION_KIND
    from combat.settings_service import match_batch
    combat, table, mid, payload = draft_fight
    receipt = match_batch(table, mid, LEFT, payload['sources'], 'three-setting-choices', kind=COMPOSITION_KIND)
    journal = combat._load_session(mid).store.journal_path.read_bytes()
    assert match_batch(table, mid, LEFT, payload['sources'], 'three-setting-choices', kind=COMPOSITION_KIND) == receipt
    assert combat._load_session(mid).store.journal_path.read_bytes() == journal
    engine = reload(combat.userdata_root, mid)
    assert _conditions(engine, zones.SHAPING)[0]['talents'] == ['TAL_DARK_NUMBING_DARKNESS']
    assert _conditions(engine, 'condition:typed.augments')[0]['augments'] == ['TAL_DARK_PERSISTENT_DARKNESS']


def test_client_composition_and_real_click_handlers():
    result = subprocess.run(['node', '--test', 'tests/option_composition.test.mjs',
        'tests/mobile_option_composition.test.mjs', 'tests/optdraft_sheet_overlay.test.mjs'],
        cwd=str(ROOT), text=True, capture_output=True)
    assert result.returncode == 0, result.stdout + result.stderr


def test_http_scoped_preview_and_play_share_table_path(draft_fight, tmp_path, monkeypatch):
    import httpx
    from app.api import create_app
    from app.core import Settings
    from tests.h1_support import ROOT as APP_ROOT
    from tests.async_support import run_asgi
    _combat, _table, mid, payload = draft_fight
    app = create_app(Settings.from_env(APP_ROOT, tmp_path))
    app.state.agent_seats.background = False
    table = app.state.agent_seats.table
    def no_state(*args, **kwargs):
        raise AssertionError('Scoped HTTP preview requested the full state')
    monkeypatch.setattr(table, 'state', no_state)
    async def exercise():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1:8000') as client:
            token = (await client.get('/api/session')).json()['token']
            reply = await client.post(f'/api/tabletop/matches/{mid}/composition/preview',
                headers={'x-foundry-token': token}, json=payload)
            assert reply.status_code == 200, reply.text
            assert reply.json()['menu']['actions']
            assert b'play.js' in (await client.get('/play')).content
            assert b'tabletop.js' in (await client.get('/tabletop')).content
    run_asgi(exercise())


@pytest.mark.skipif(os.environ.get('OPTIONSPEED_BROWSER') != '1', reason='Lead runs Chromium outside the sandbox')
def test_browser_option_clicks():
    """Opt-in real UI request count, using a lead-supplied scratch fight URL."""
    from playwright.sync_api import sync_playwright
    url = os.environ['OPTIONSPEED_URL']
    assert ':8765' not in url
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path='/usr/bin/chromium', args=['--no-sandbox'])
        page = browser.new_page()
        page.goto(url)
        page.wait_for_function('window.tabletop?.app?.menu?.composition')
        actor_id = page.evaluate('window.tabletop.app.menu.actor_id')
        if not page.locator('#ttViewerPicker').evaluate('(dialog) => dialog.open'):
            gate = page.locator('#ttViewerGateChoose')
            (gate if gate.is_visible() else page.locator('#ttViewerChange')).click()
        page.locator(f'input[name="my-fighters"][value="{actor_id}"]').check()
        page.locator('#ttViewerApply').click()
        page.locator('#ttActionBar .tt-btn').first.wait_for()
        page.evaluate('window.optionRequests = []; const original = window.fetch; window.fetch = (...args) => { window.optionRequests.push(String(args[0])); return original(...args); };')
        for label in (NUMBING, PERSISTENT):
            page.evaluate('label => { const {app, runButton} = window.tabletop; const spec = Object.values(app.menu.composition).find(x => x.label === label); return runButton({label: spec.label, combat:{source_definition_id:spec.source}}, app.menu.actor_id); }', label)
        assert page.evaluate('window.optionRequests') == []
        selected = page.evaluate('window.tabletop.app.optionDraft?.request("unused", "test").sources')
        assert selected, 'Choose My fighters in the scratch browser view before testing'
        assert len(selected) == 2, selected
        browser.close()


def test_optdraft_overlay_test_wired_into_runner():
    """Finding: optdraft_sheet_overlay.test.mjs was not referenced by any runner."""
    source = Path(__file__).read_text()
    assert 'tests/optdraft_sheet_overlay.test.mjs' in source, \
        'optdraft_sheet_overlay.test.mjs is not in the node --test runner list'


def test_option_composition_browser_modules_are_cache_busted():
    """Finding: option-composition.js import and changed HTML script tags lack version bumps."""
    tabletop_js = (ROOT / 'static/tabletop/tabletop.js').read_text()
    assert 'option-composition.js?v=' in tabletop_js, \
        'tabletop.js imports option-composition.js without a ?v= cache-bust tag'
    tabletop_html = (ROOT / 'static/tabletop/tabletop.html').read_text()
    assert re.search(r'<script[^>]*src="/static/tabletop/tabletop\.js\?v=[^"]+"', tabletop_html), \
        'tabletop.html does not load /static/tabletop/tabletop.js with a non-empty ?v= cache-bust tag'
    sheet_html = (ROOT / 'static/tabletop/sheet.html').read_text()
    assert re.search(r'<script[^>]*src="/static/tabletop/sheet\.js\?v=[^"]+"', sheet_html), \
        'sheet.html does not load /static/tabletop/sheet.js with a non-empty ?v= cache-bust tag'


# Moved from tests/test_option_compiler_rules_seam.py (SDMERGE23): MUTUALKO1F13 finding 2 --
# the compiler used to classify an area talent by the "### Numbing Darkness - Darkness"
# heading in its own private copy of rules_text.json. On the public export the printed prose
# is scrambled, so the heading vanished and the legal "Shape Darkness: Numbing Darkness"
# option silently disappeared. The compiler now reads the live printed-rules file and takes
# the family from the typed record's catalog tags, so a redacted heading still offers the
# option. Uses only synthetic rules prose and the public real-sheet fixture, so it runs on
# the scrambled public copy where the bug appeared.
def test_shape_option_survives_a_synthetic_printed_rules_file(tmp_path, monkeypatch):
    # The export also scrambles typed description prose, which used to be the
    # only evidence that a lasting area is a zone. Keep the typed area and
    # duration and remove the prose, exactly as the public copy does.
    monkeypatch.setattr(factory_compiler, "_texts", lambda mechanic, **kwargs: "")
    rules = {
        # The public export replaces the printed heading with this marker. The typed
        # record's tags still say the talent belongs to Darkness, and its typed
        # area and duration still make it a zone, so the option stands.
        "TAL_DARK_NUMBING_DARKNESS": "[text redacted: public export]",
        "printed_option:Numbing Darkness": (
            "###### Numbing Darkness\nApply Numbing Darkness to the selected area."),
    }
    path = tmp_path / "synthetic-rules.json"
    path.write_text(json.dumps(rules))
    monkeypatch.setattr(status_text, "RULES_TEXT_PATH", path)
    option_text._names.cache_clear()
    try:
        compiled = compile_character(sheet(), actor_id=OWNER)
        labels = [button["label"] for button in auto_buttons(compiled, {"cultivation_level": 10})]
        assert "Shape Darkness: Numbing Darkness" in labels
    finally:
        option_text._names.cache_clear()
