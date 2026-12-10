"""Real single-fight children, synthetic saves, and an in-memory remote provider."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import hashlib
import json
import os
import shutil
import subprocess
import threading

import httpx
import pytest
from fastapi.encoders import jsonable_encoder
from fastapi.testclient import TestClient

from ai_provider import InMemorySecretStore
from app.api import create_app
from app.core import Settings
from combat import fight_stream
from combat.gate5_service import CombatService
from combat.tabletop_service import TabletopService
from tools.table_speed_probe import ROOT, fixture


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setenv('CF_EMBED_MENU', '0')
    monkeypatch.setenv('FACTORY_SEAT_PROVIDERS', str(ROOT / 'agent_seats' / 'providers.json'))
    monkeypatch.setattr(fight_stream, 'HEARTBEAT_SECONDS', 0.1)


@contextmanager
def server(data, monkeypatch, workers, transport=None):
    with monkeypatch.context() as env:
        if workers:
            env.setenv('FACTORY_FIGHT_WORKERS', '1')
        else:
            env.delenv('FACTORY_FIGHT_WORKERS', raising=False)
        app = create_app(Settings.from_env(ROOT, data), ai_transport=transport,
                         ai_secret_store=InMemorySecretStore('synthetic-test-key'))
        with TestClient(app) as client:
            client.headers['x-foundry-token'] = client.get('/api/session').json()['token']
            yield app, client


def ok(response):
    assert response.status_code == 200, response.text
    return response.json()


def seeded(data, *, api=False, seed='FIGHT-WORKER'):
    combat = CombatService(ROOT, data)
    mid = fixture(combat, data, 2, seed)
    if api:
        actor = combat.decision(mid)['context']['active_actor_id']
        combat.set_controller_mode(mid, actor_id=actor, controller_mode='API_AUTO')
    return mid


async def stream_during(app, path, drive):
    # Observe the actual SSE response at its ASGI send boundary. Act only after
    # catch-up and initial status; the trailing heartbeat drains queued duplicates.
    frames = []
    opened = asyncio.Event()
    disconnect = asyncio.Event()
    drained = asyncio.Event()
    done = False
    first = True

    async def receive():
        nonlocal first
        if first:
            first = False
            return {'type': 'http.request', 'body': b'', 'more_body': False}
        await disconnect.wait()
        return {'type': 'http.disconnect'}

    async def send(message):
        if message['type'] == 'http.response.start':
            assert message['status'] == 200
        body = message.get('body', b'').decode()
        for frame in body.split('\n\n'):
            if frame.startswith(':'):
                if done:
                    drained.set()
            elif frame:
                frames.append(frame)
                if len(frames) == 2:
                    opened.set()

    scope = {'type': 'http', 'asgi': {'version': '3.0', 'spec_version': '2.3'}, 'http_version': '1.1',
             'scheme': 'http', 'method': 'GET', 'path': path, 'raw_path': path.encode(), 'root_path': '',
             'query_string': b'after=0', 'headers': [(b'host', b'testserver')],
             'server': ('testserver', 80), 'client': ('127.0.0.1', 1234)}
    task = asyncio.create_task(app(scope, receive, send))
    try:
        await asyncio.wait_for(opened.wait(), 120)
        responses = await asyncio.to_thread(drive)
        done = True
        await asyncio.wait_for(drained.wait(), 10)
    finally:
        disconnect.set()
        await asyncio.wait_for(task, 10)
    return frames, responses


def test_worker_matches_routes_journal_and_browser_stream(tmp_path, monkeypatch):
    original = tmp_path / 'seed'
    mid = seeded(original)
    path = f'/api/tabletop/matches/{mid}'
    arms = []
    for workers in (False, True):
        data = tmp_path / ('child' if workers else 'local')
        shutil.copytree(original, data)
        with server(data, monkeypatch, workers) as (app, client):
            if workers:
                # The setting must actually move the route. On the base this
                # assertion fires even though two in-process journals would agree.
                def front_wrote(*args):
                    pytest.fail('The ambient command ran in the front')
                monkeypatch.setattr(app.state.agent_seats.table, 'set_match_ambient', front_wrote)

            def drive():
                return [
                    ok(client.post(path + '/playback', json={'paused': True})),
                    ok(client.post(path + '/ambient', json={'time_of_day': 'night'})),
                    ok(client.get(path + '/events?after=0')),
                    ok(client.get(path + '/state')),
                ]

            frames, responses = asyncio.run(stream_during(app, path + '/stream', drive))
            kinds = [next(row for row in frame.splitlines() if row.startswith('event: ')) for frame in frames]
            assert kinds == ['event: events', 'event: seat-status', 'event: seat-status', 'event: events']
            journal = app.state.combat._match_dir(mid) / 'Journal.ndjson'
            assert journal.stat().st_size
            arms.append((responses, hashlib.sha256(journal.read_bytes()).hexdigest(), frames))
    assert arms[1] == arms[0]


def test_dead_worker_recovers_from_journal(tmp_path, monkeypatch):
    mid = seeded(tmp_path)
    path = f'/api/tabletop/matches/{mid}'
    with server(tmp_path, monkeypatch, True) as (app, client):
        ok(client.post(path + '/ambient', json={'level': 'dim'}))
        old = app.state.fight_router.workers[mid].process
        old.kill()
        old.wait(timeout=10)
        state = ok(client.get(path + '/state'))
        fresh = TabletopService(CombatService(ROOT, tmp_path), tmp_path)
        restored = fresh.combat._load_session(mid)
        assert restored.engine.state.ambient_override == {'level': 1}
        assert state == jsonable_encoder(fresh.state(mid, include_menu=False, _session=restored))
        assert app.state.fight_router.workers[mid].process.pid != old.pid


def test_fourth_fight_evicts_least_recently_used(tmp_path, monkeypatch):
    mids = [seeded(tmp_path, seed=f'CAP-{i}') for i in range(4)]
    with server(tmp_path, monkeypatch, True) as (app, client):
        processes = app.state.fight_router.workers

        def read(mid):
            return ok(client.get(f'/api/tabletop/matches/{mid}/events'))

        first, second, third, fourth = mids
        read(first)
        ok(client.post(f'/api/tabletop/matches/{second}/ambient', json={'level': 'dark'}))
        saved = read(second)
        victim = processes[second].process
        read(third)
        read(first)  # Second is older than first, despite its later launch.
        read(fourth)
        assert set(processes) == {first, third, fourth}
        assert victim.poll() is not None
        assert read(second) == saved
        assert processes[second].process.pid != victim.pid


def test_default_does_not_spawn_a_worker(tmp_path, monkeypatch):
    mid = seeded(tmp_path)
    with server(tmp_path, monkeypatch, False) as (_, client):
        original = subprocess.Popen

        def observe(args, *rest, **kwargs):
            assert 'app.fight_worker' not in args
            return original(args, *rest, **kwargs)

        monkeypatch.setattr(subprocess, 'Popen', observe)
        ok(client.get(f'/api/tabletop/matches/{mid}/events'))


def fake_transport(on_decision):
    def handle(request):
        assert os.getpid() == front_pid
        prompt = json.loads(request.content)['messages'][1]['content']
        if prompt == 'Return exactly {"connection":"ok"}.':
            value = {'connection': 'ok'}
        else:
            frame = json.loads(prompt.split('\n\n', 1)[1])
            choice = next(c for c in frame['legal_candidates'] if c['kind'] == 'END_TURN')
            on_decision(choice['candidate_id'])
            intent = {k: choice[k] for k in ('candidate_id', 'actor_id', 'target_ids', 'destination', 'option_ids')}
            value = {'schema': 'TianxiaFactoryCombatAIIntent.v1', 'action_intent': {
                **intent, 'decision_id': frame['decision_id'], 'state_version': frame['state_version']}}
        return httpx.Response(200, json={'choices': [{'message': {'content': json.dumps(value)},
                                                      'finish_reason': 'stop'}],
                                         'usage': {'prompt_tokens': 2, 'completion_tokens': 2, 'total_tokens': 4}})
    front_pid = os.getpid()
    return httpx.MockTransport(handle)


def configure(client):
    status = ok(client.post('/api/ai-provider/configure', json={
        'enabled': True, 'data_sharing_acknowledged': True, 'acknowledged_by': 'fixture'}))
    assert status['readiness_state'] == 'CONNECTION_NOT_TESTED'


def test_worker_observes_front_connection_test_and_same_api_move(tmp_path, monkeypatch):
    original = tmp_path / 'seed'
    mid = seeded(original, api=True)
    path = f'/api/tabletop/matches/{mid}/auto-step'
    arms = []
    for workers in (False, True):
        data = tmp_path / ('child' if workers else 'local')
        shutil.copytree(original, data)
        moves = []
        with server(data, monkeypatch, workers, fake_transport(moves.append)) as (app, client):
            configure(client)
            unavailable = client.post(path, json={})
            assert unavailable.status_code == 409
            error = unavailable.json()['error']
            assert error['code'] == 'COMBAT_SERVICE_UNAVAILABLE'
            assert error['details']['provider']['readiness_state'] == 'CONNECTION_NOT_TESTED'
            assert moves == []
            ready = client.post('/api/ai-provider/test', json={})
            ok(ready)
            step = ok(client.post(path, json={}))
            assert step['status'] == 'COMMITTED'
            assert len(moves) == 1
            journal = app.state.combat._match_dir(mid) / 'Journal.ndjson'
            arms.append((moves, step, hashlib.sha256(journal.read_bytes()).hexdigest()))
    assert arms[1] == arms[0]


def test_kill_during_provider_call_keeps_front_usable(tmp_path, monkeypatch):
    mid = seeded(tmp_path, api=True)
    entered, release = threading.Event(), threading.Event()
    moves = []

    def answer(candidate):
        moves.append(candidate)
        entered.set()
        assert release.wait(120)

    with server(tmp_path, monkeypatch, True, fake_transport(answer)) as (app, client):
        configure(client)
        ok(client.post('/api/ai-provider/test', json={}))
        path = f'/api/tabletop/matches/{mid}'
        with ThreadPoolExecutor(max_workers=1) as caller:
            pending = caller.submit(client.post, path + '/auto-step', json={})
            try:
                assert entered.wait(120)
                old = app.state.fight_router.workers[mid].process
                old.kill()
                old.wait(timeout=10)
            finally:
                release.set()
            assert ok(pending.result(timeout=120))['status'] == 'COMMITTED'
        assert len(moves) == 1
        assert app.state.fight_router.workers[mid].process.pid != old.pid
        ok(client.get(path + '/state'))
        ok(client.post('/api/ai-provider/test', json={}))
