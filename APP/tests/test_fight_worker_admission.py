"""Fight routes remain available while another child starts or stops."""
from concurrent.futures import ThreadPoolExecutor
import threading
from types import SimpleNamespace

from starlette.responses import Response

from app import fight_router
from combat.saved_fight_format import UNSUPPORTED_CODE, UNSUPPORTED_MESSAGE
from test_fight_worker import seeded, server
from test_fight_worker_lifecycle import request, router, warm


def test_unreadable_journal_keeps_its_state_error_and_can_be_deleted(tmp_path, monkeypatch):
    monkeypatch.setenv('CF_EMBED_MENU', '0')
    mid = seeded(tmp_path)
    path = f'/api/tabletop/matches/{mid}'
    for workers in (False, True):
        with server(tmp_path, monkeypatch, workers) as (app, client):
            directory = app.state.combat._match_dir(mid)
            if not workers:
                (directory / 'Journal.ndjson').write_text('invalid journal record\n')
            response = client.get(path + '/state')
            assert response.status_code == 409, response.text
            error = response.json()['error']
            assert (error['code'], error['message']) == (UNSUPPORTED_CODE, UNSUPPORTED_MESSAGE)
            if workers:
                assert mid in app.state.fight_router.workers
                assert client.delete(path).status_code == 200
                assert not directory.exists()
                assert mid not in app.state.fight_router.workers


def answering_worker(mid, *_):
    channel = SimpleNamespace(closed=threading.Event(), call=lambda *a, **kw: Response(mid.encode()))
    return SimpleNamespace(channel=channel, requests=0, used=0)


def test_cold_fights_start_concurrently_with_free_slots(router, monkeypatch):
    starting, ready = threading.Event(), threading.Event()

    def start(mid, *args):
        if mid == 'first':
            starting.set()
            assert ready.wait(10)
        return answering_worker(mid)

    monkeypatch.setattr(fight_router, 'Worker', start)
    with ThreadPoolExecutor(2) as threads:
        first = threads.submit(request, router, 'first')
        try:
            assert starting.wait(5)
            assert threads.submit(request, router, 'second').result(3).body == b'second'
        finally:
            ready.set()
        assert first.result(5).body == b'first'


def test_slow_eviction_leaves_another_free_slot_available(router, monkeypatch):
    stopping, release = threading.Event(), threading.Event()

    def stop():
        stopping.set()
        assert release.wait(10)

    first = warm(router, 'first', lambda *a, **kw: True)
    first.stop = stop
    second = warm(router, 'second', None)
    second.process = SimpleNamespace(returncode=0)
    warm(router, 'third', None)
    directory = router.match_dir('fifth')
    directory.mkdir()
    (directory / 'Manifest.json').write_text('{}')
    monkeypatch.setattr(fight_router, 'Worker', answering_worker)
    with ThreadPoolExecutor(2) as threads:
        fourth = threads.submit(request, router, 'fourth')
        try:
            assert stopping.wait(5)
            router._exited('second', second)
            assert threads.submit(request, router, 'fifth').result(3).body == b'fifth'
        finally:
            release.set()
        assert fourth.result(5).body == b'fourth'
