"""Worker admission, shutdown and credential forwarding with offline peers."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
import json
from pathlib import Path
import socket
import subprocess
import sys
import threading
from types import SimpleNamespace

import pytest
from starlette.responses import Response

from app import fight_router, fight_worker
from app.core import FoundryError, Settings
from app.fight_channel import Disconnected, FightChannel
from combat import fight_stream


@pytest.fixture
def router(tmp_path):
    for mid in ('first', 'second', 'third', 'fourth'):
        directory = tmp_path / mid
        directory.mkdir()
        (directory / 'Manifest.json').write_text('{}')
    return fight_router.FightRouter(None, None, None, lambda mid: tmp_path / mid)


def request(router, mid, method='GET'):
    return router._request(mid, method, '', '', b'', None)


def warm(router, mid, call):
    worker = SimpleNamespace(requests=0, used=0, channel=SimpleNamespace(call=call))
    router.workers[mid] = worker
    return worker


def test_lost_commit_reply_reaps_before_retry_and_other_fights_keep_answering(router, monkeypatch):
    journal = router.match_dir('first') / 'Journal.ndjson'
    stopping, release, killed, reaped = (threading.Event() for _ in range(4))

    def lose_reply(operation, **kwargs):
        with journal.open('a') as output:
            output.write('command\n')
        raise Disconnected()

    def wait(timeout=None):
        assert release.wait(5)
        if timeout is not None:
            raise subprocess.TimeoutExpired('worker', timeout)
        assert killed.is_set()
        reaped.set()

    old = warm(router, 'first', lose_reply)
    old.process = SimpleNamespace(terminate=stopping.set, wait=wait, kill=killed.set)
    old.channel.close = lambda: None
    warm(router, 'second', lambda *args, **kwargs: Response(b'warm'))

    def replacement(*args):
        assert reaped.is_set()
        return SimpleNamespace(channel=SimpleNamespace(closed=threading.Event(), call=lose_reply))

    original_stop = fight_router.Worker.stop
    old.stop = lambda: original_stop(old)
    monkeypatch.setattr(fight_router, 'Worker', replacement)
    with ThreadPoolExecutor(2) as threads:
        mutation = threads.submit(request, router, 'first', 'POST')
        try:
            assert stopping.wait(5)
            assert threads.submit(request, router, 'second').result(2).body == b'warm'
        finally:
            release.set()
        with pytest.raises(FoundryError) as error:
            mutation.result(5)
    assert (error.value.status_code, error.value.code) == (409, 'TABLETOP_STALE')
    assert journal.read_text().splitlines() == ['command']


def test_three_busy_fights_survive_fourth_admission_and_unanswered_probe(router, monkeypatch):
    monkeypatch.setattr(fight_router, 'ADMISSION_TIMEOUT_S', 0.35, raising=False)
    release = threading.Event()

    def busy(operation, **args):
        if operation == 'idle':
            release.wait(5)
            return False
        return Response(b'warm')

    a, b = socket.socketpair()
    channel, child = FightChannel(a, None), FightChannel(b, busy)
    warm(router, 'first', channel.call)
    for mid in ('second', 'third'):
        warm(router, mid, lambda op, **kw: False if op == 'idle' else Response(b'warm'))
    original = dict(router.workers)
    with ThreadPoolExecutor(3) as threads:
        threads.submit(channel.listen)
        threads.submit(child.listen)
        try:
            fourth = threads.submit(request, router, 'fourth')
            with pytest.raises(FoundryError) as error:
                fourth.result(3)
            assert (error.value.status_code, error.value.code) == (503, 'FIGHT_WORKER_BUSY')
            assert router.workers == original
            for mid in original:
                assert request(router, mid).body == b'warm'
        finally:
            release.set()
            channel.close()
            child.close()
            # Let a router without an admission deadline leave its loop on teardown.
            with router._changed:
                router._closed = True
                router._changed.notify_all()


def test_clean_idle_exit_leaves_open_stream_subscribed(router):
    async def observe():
        sub = fight_stream.subscribe('first')
        try:
            worker = warm(router, 'first', None)
            worker.process = SimpleNamespace(returncode=0)
            router._exited('first', worker)
            assert not sub.closed
            assert not router.workers
        finally:
            sub.close()
    asyncio.run(observe())


def test_missing_manifest_preserves_warm_fights_and_successful_delete_releases_slot(router):
    (router.match_dir('fourth') / 'Manifest.json').unlink()
    stopped = []
    for mid in ('first', 'second', 'third'):
        worker = warm(router, mid, lambda op, **args: Response(status_code=204))
        worker.stop = lambda mid=mid: stopped.append(mid)
    with pytest.raises(FoundryError) as error:
        request(router, 'fourth')
    assert error.value.status_code == 404
    assert not stopped
    assert request(router, 'first', 'DELETE').status_code == 204
    assert stopped == ['first']
    assert set(router.workers) == {'second', 'third'}


def test_connected_child_that_never_finishes_loading_is_reaped(tmp_path, monkeypatch, capsys):
    script = tmp_path / 'wedged.py'
    script.write_text("import socket, sys, time\ns = socket.socket(socket.AF_UNIX)\n"
                      "s.connect(sys.argv[1])\ns.recv(4096)\ntime.sleep(30)\n")
    spawn = subprocess.Popen
    children = []

    def wedge(args, **kwargs):
        proc = spawn([sys.executable, str(script), args[-1]], **kwargs)
        children.append(proc)
        return proc

    monkeypatch.setattr(fight_router, 'STARTUP_TIMEOUT_S', 1, raising=False)
    monkeypatch.setattr(subprocess, 'Popen', wedge)
    try:
        with pytest.raises(Disconnected, match='finish loading'):
            fight_router.Worker('first', Settings.from_env(tmp_path, tmp_path), None, lambda *_: None)
        code = children[0].poll()
        assert code is not None
        lines = capsys.readouterr().err.splitlines()
        assert len(lines) == 1
        assert f'first (exit code {code})' in lines[0]
        assert 'finish loading' in lines[0] and 'stderr' in lines[0]
    finally:
        for proc in children:
            proc.kill()
            proc.wait()


def test_ready_worker_forwards_withheld_seat_completion_and_tolerates_stream_shutdown(tmp_path, monkeypatch):
    from app import api
    from combat.gate5_service import CombatService
    from tools.table_speed_probe import ROOT, fixture

    monkeypatch.setenv('CF_EMBED_MENU', '0')
    settings = Settings.from_env(ROOT, tmp_path)
    mid = fixture(CombatService(ROOT, tmp_path), tmp_path, 2, 'SEAT-RELAY')
    profile = {'id': 'seat', 'kind': 'local', 'key_env': 'OPENAI_API_KEY', 'timeout_s': 12}
    received = []

    def provider(row, prompt, png):
        received.append((row, prompt, png))
        return 'front answer'

    seats = SimpleNamespace(registry=SimpleNamespace(load=lambda: {'seat': profile}), provider=provider)
    router = fight_router.FightRouter(settings, None, seats, None)
    built = []
    build = api.build_seats

    def build_seats(*args, **kwargs):
        built.append(build(*args, **kwargs))
        return built[-1]

    monkeypatch.setattr(api, 'build_seats', build_seats)
    monkeypatch.setattr(fight_stream._stream, '_relay', None)
    # Keep the Unix socket address short, even under a long pytest base directory.
    monkeypatch.chdir(tmp_path)
    path = Path('socket/front')
    path.parent.mkdir(mode=0o700)
    with socket.socket(socket.AF_UNIX) as listener, ThreadPoolExecutor(2) as threads:
        listener.bind(str(path))
        listener.listen()
        listener.settimeout(10)
        serving = threads.submit(fight_worker.serve, mid, path)
        sock, _ = listener.accept()
        front = FightChannel(sock, router._callback)
        try:
            config = {'paths': asdict(settings), 'withheld': ['OPENAI_API_KEY'], 'started': 0}
            sock.sendall(json.dumps(config, default=str).encode() + b'\n')
            threads.submit(front.listen)
            assert front.call('ready', timeout=60) is True
            answer = built[0].provider(dict(profile, timeout_s=3), 'seat prompt', b'image')
            assert answer == 'front answer'
            assert received == [(dict(profile, timeout_s=3, request_options={}), 'seat prompt', b'image')]
        finally:
            front.close()
        serving.result(5)
        fight_stream.publish(mid, 'seat-status', {})  # A late seat update must finish normally.
