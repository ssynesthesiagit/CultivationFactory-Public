"""HTTP placement and lifetime of the at most three warm fight children."""
from concurrent.futures import Future
from contextlib import contextmanager
from dataclasses import asdict
from itertools import count
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import time
from urllib.parse import urlencode

from fastapi import Request, Response
from fastapi.routing import APIRoute
from starlette.concurrency import run_in_threadpool

from app.core import FoundryError
from app.fight_channel import PROVIDER_KEYS, Disconnected, FightChannel
from combat import fight_stream
from combat.table_state_cache import folder_files


STARTUP_TIMEOUT_S = 60
STOP_TIMEOUT_S = 5
ADMISSION_TIMEOUT_S = 5
IDLE_PROBE_TIMEOUT_S = 0.25


class Worker:
    def __init__(self, match_id, settings, callback, on_exit):
        started = self.used = time.monotonic()
        self.requests = 0
        self.channel = None
        self.process = None
        try:
            self._start(match_id, settings, callback, on_exit)
        except BaseException as exc:
            if self.process is not None:
                self.stop()
            code = self.process.returncode if self.process is not None else 'not started'
            print(f"Fight worker startup failed for {match_id} (exit code {code}): "
                  f"{str(exc) or type(exc).__name__}. See inherited stderr for the child error.",
                  file=sys.stderr, flush=True)
            raise
        print(f"Fight worker ready for {match_id} in {time.monotonic() - started:.3f}s",
              file=sys.stderr, flush=True)

    def _start(self, match_id, settings, callback, on_exit):
        # Only the rendezvous needs a pathname. Closing/unlinking the listener
        # after accept leaves exactly one full-duplex connection to this child.
        with tempfile.TemporaryDirectory(prefix='fight-') as directory, socket.socket(socket.AF_UNIX) as listener:
            path = str(Path(directory) / 'front')
            listener.bind(path)
            listener.listen(1)
            listener.settimeout(0.25)
            env = os.environ.copy()
            withheld = [name for name in PROVIDER_KEYS if name in env]
            for name in withheld:
                del env[name]
            # Keep the service's cwd for relative seat registries and CLI commands.
            code = str(Path(__file__).resolve().parents[1])
            env['PYTHONPATH'] = os.pathsep.join(filter(None, (code, env.get('PYTHONPATH'))))
            self.process = subprocess.Popen(
                [sys.executable, '-m', 'app.fight_worker', '--match', match_id, '--socket', path],
                env=env, stdin=subprocess.DEVNULL)
            deadline = self.used + STARTUP_TIMEOUT_S
            while True:
                try:
                    sock, _ = listener.accept()
                    break
                except TimeoutError:
                    if self.process.poll() is not None or time.monotonic() >= deadline:
                        raise Disconnected('The fight worker did not connect.')

            def publish(kind, payload):
                self.used = time.monotonic()
                fight_stream.publish(match_id, kind, payload)

            self.channel = FightChannel(sock, callback, on_event=publish)
            config = {'paths': asdict(settings), 'withheld': withheld}
            sock.sendall(json.dumps(config, default=str).encode() + b'\n')

        def listen():
            try:
                self.channel.listen()
            finally:
                self.process.wait()
                on_exit(match_id, self)

        threading.Thread(target=listen, name='fight-worker-socket', daemon=True).start()

        try:
            self.channel.call('ready', timeout=max(0, deadline - time.monotonic()))
        except TimeoutError as exc:
            raise Disconnected('The fight worker did not finish loading.') from exc

    def stop(self):
        if self.channel is not None:
            self.channel.close()
        self.process.terminate()
        try:
            self.process.wait(timeout=STOP_TIMEOUT_S)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()


class FightRouter:
    def __init__(self, settings, provider, seats, match_dir):
        self.enabled = os.environ.get('FACTORY_FIGHT_WORKERS') == '1'
        self.settings = settings
        self.provider = provider
        self.seats = seats
        self.match_dir = match_dir
        self.workers = {}
        self._starting = set()
        self._stopping = set()
        self._changed = threading.Condition()
        self._closed = False
        self._request_ids = count()
        self._completions = {}

    def _callback(self, operation, *, request_id=None, **args):
        if operation == 'provider-status':
            return self.provider.status()
        if operation != 'provider-completion':
            raise ValueError('Unknown front operation')
        if 'seat_id' in args:
            # A model seat may explicitly use the same environment credential,
            # or a CLI that consumes it. Only its authenticated I/O stays here.
            profile = self.seats.registry.load()[args['seat_id']]
            profile = dict(profile, timeout_s=min(profile['timeout_s'], args['timeout_s']),
                           request_options=args['options'])
            try:
                return self.seats.provider(profile, args['prompt'], args.get('body') or None)
            except Exception as exc:
                # The worker cannot redact a credential it never received.
                from agent_seats.runner import failure_detail
                raise ValueError(failure_detail(exc, 'provider', profile)['message']) from None
        # A request can outlive its worker. Its retry joins the original paid
        # completion, even when that call is still in flight. A placement prompt
        # is a separate completion; a new HTTP request always has a new id.
        key = (args['purpose'], args['system_message'], args['prompt_text'])
        with self._changed:
            calls = self._completions.get(request_id)
            if request_id is not None and calls is None:
                raise Disconnected('The request has ended.')
            prior = calls.get(key) if calls is not None else None
            if calls is not None and prior is None:
                calls[key] = future = Future()
        if calls is None:  # Background seat work has no HTTP request to retry.
            return self.provider.complete_json(**args)
        if prior is not None:
            return prior.result()
        try:
            result = self.provider.complete_json(**args)
        except Exception as exc:
            future.set_exception(exc)
            raise
        future.set_result(result)
        return result

    def _exited(self, mid, worker):
        with self._changed:
            removed = self.workers.get(mid) is worker
            if removed:
                del self.workers[mid]
                self._changed.notify_all()
        if removed and worker.process.returncode != 0:
            fight_stream._reconnect_browsers(mid)

    def _retire(self, mid, worker):
        # Caller owns _changed. The retiring process still occupies a slot until reaped.
        if self.workers.get(mid) is not worker:
            return False
        del self.workers[mid]
        self._stopping.add(mid)
        self._changed.notify_all()
        return True

    def _stop_retired(self, mid, worker):
        try:
            worker.stop()
        finally:
            with self._changed:
                self._stopping.remove(mid)
                self._changed.notify_all()

    def _full(self):
        # Caller owns _changed. A slot stays occupied through startup and teardown.
        return len(self.workers) + len(self._starting) + len(self._stopping) >= 3

    def _make_room(self, opening_mid, deadline):
        with self._changed:
            oldest = sorted((worker.used, mid, worker) for mid, worker in self.workers.items()
                            if not worker.requests)
        for used, mid, worker in oldest:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return
            try:
                if not worker.channel.call('idle', timeout=min(IDLE_PROBE_TIMEOUT_S, remaining)):
                    continue
            except TimeoutError:
                continue
            except Disconnected:
                pass
            with self._changed:
                if (not self._full() or self._stopping or opening_mid in self.workers
                        or opening_mid in self._starting):
                    return
                if worker.requests or worker.used != used or not self._retire(mid, worker):
                    continue
            self._stop_retired(mid, worker)
            return

    def _acquire_warm(self, mid):
        # Caller owns _changed.
        if self._closed:
            raise Disconnected('The service is closing.')
        worker = self.workers.get(mid)
        if worker is not None:
            worker.requests += 1
            worker.used = time.monotonic()
        return worker

    def _open(self, mid):
        with self._changed:
            worker = self._acquire_warm(mid)
            if worker is not None:
                return worker
        deadline = None
        manifest = self.match_dir(mid) / 'Manifest.json'
        while True:
            if not manifest.is_file():
                raise FoundryError('TABLETOP_MATCH_NOT_FOUND', 'That fight does not exist.', status_code=404)
            with self._changed:
                worker = self._acquire_warm(mid)
                if worker is not None:
                    return worker
                if mid in self._starting or mid in self._stopping or (self._stopping and self._full()):
                    deadline = None
                    self._changed.wait()
                    continue
                if not self._full():
                    self._starting.add(mid)
                    break
                if deadline is None or self._starting:
                    # Only three busy, admitted fights can exhaust this deadline.
                    deadline = time.monotonic() + ADMISSION_TIMEOUT_S
                if time.monotonic() >= deadline:
                    raise FoundryError('FIGHT_WORKER_BUSY', 'The fight workers are busy. Try again in a moment.',
                                       status_code=503)
            self._make_room(mid, deadline)
            with self._changed:
                if self._full() and mid not in self.workers:
                    self._changed.wait(min(0.25, max(0, deadline - time.monotonic())))
        worker = None
        try:
            worker = Worker(mid, self.settings, self._callback, self._exited)
        finally:
            with self._changed:
                self._starting.remove(mid)
                admitted = worker is not None and not self._closed and not worker.channel.closed.is_set()
                if admitted:
                    self.workers[mid] = worker
                    worker.requests = 1
                elif worker is not None:
                    self._stopping.add(mid)
                self._changed.notify_all()
        if admitted:
            return worker
        self._stop_retired(mid, worker)
        raise Disconnected()

    @contextmanager
    def _lease(self, mid):
        worker = self._open(mid)
        try:
            yield worker
        finally:
            with self._changed:
                worker.requests -= 1
                worker.used = time.monotonic()
                self._changed.notify_all()

    def _request(self, mid, method, suffix, query, body, content_type):
        directory = self.match_dir(mid)
        # An unbound auto-step may have committed before its response was lost.
        # Retry it only at the original durable boundary (including seat/settings files).
        mutation = method not in ('GET', 'HEAD')
        before = folder_files(directory, content=False) if mutation else None
        with self._changed:
            request_id = next(self._request_ids)
            self._completions[request_id] = {}
        try:
            for attempt in range(2):
                try:
                    with self._lease(mid) as worker:
                        if attempt and mutation and folder_files(directory, content=False) != before:
                            raise FoundryError('TABLETOP_STALE', 'The fight changed. Refresh the table before acting again.',
                                               status_code=409)
                        try:
                            response = worker.channel.call(
                                'request', request_id=request_id, method=method, suffix=suffix,
                                query=query, body=body, content_type=content_type)
                        except Disconnected:
                            with self._changed:
                                stopping = self._retire(mid, worker)
                            if stopping:
                                try:
                                    fight_stream._reconnect_browsers(mid)
                                finally:
                                    self._stop_retired(mid, worker)
                            else:
                                # Another request owns teardown. Reap before checking the journal.
                                worker.process.wait()
                            if mutation and not (directory / 'Manifest.json').is_file():
                                raise FoundryError('TABLETOP_STALE', 'The fight changed. Refresh the table before acting again.',
                                                   status_code=409) from None
                            raise
                        if method == 'DELETE' and not suffix and 200 <= response.status_code < 300:
                            with self._changed:
                                stopping = self._retire(mid, worker)
                            if stopping:
                                self._stop_retired(mid, worker)
                        return response
                except Disconnected:
                    if attempt:
                        raise FoundryError('FIGHT_WORKER_UNAVAILABLE', 'The fight could not be opened. Try again.',
                                           status_code=503) from None
        finally:
            with self._changed:
                self._completions.pop(request_id, None)

    async def route(self, mid, local, *, request=None, suffix, query):
        if not self.enabled:
            return await local()
        method = request.method if request is not None else 'GET'
        body = await request.body() if request is not None else b''
        content_type = request.headers.get('content-type') if request is not None else None
        return await run_in_threadpool(self._request, mid, method, suffix, query, body, content_type)

    def route_class(self):
        router = self

        class MatchRoute(APIRoute):
            def get_route_handler(self):
                local = super().get_route_handler()
                suffix = self.path.split('{match_id}', 1)[1]

                async def handle(request: Request):
                    return await router.route(request.path_params['match_id'], lambda: local(request),
                                              request=request, suffix=suffix,
                                              query=request.scope['query_string'].decode('latin1'))
                return handle

        return MatchRoute

    async def read(self, mid, name, query, local):
        result = await self.route(mid, lambda: run_in_threadpool(local), suffix='/' + name, query=urlencode(query))
        if isinstance(result, Response) and result.status_code == 200:
            return json.loads(result.body)
        return result

    def close(self):
        with self._changed:
            self._closed = True
            retiring = list(self.workers.items())
            for mid, worker in retiring:
                self._retire(mid, worker)
            self._changed.notify_all()
        for mid, worker in retiring:
            self._stop_retired(mid, worker)
