"""Ordered JSON frames on the one full-duplex Unix connection for a warm fight."""
from concurrent.futures import Future
from itertools import count
import json
from selectors import DefaultSelector, EVENT_WRITE
import socket
import threading
import time

from starlette.responses import Response

from app.core import FoundryError


# These credentials belong to the application-wide provider in the front.
PROVIDER_KEYS = ('API_PROVIDER_API_KEY', 'OPENAI_API_KEY', 'DEEPSEEK_API_KEY', 'CUSTOM_API_KEY')


class Disconnected(ConnectionError):
    pass


class FightChannel:
    def __init__(self, sock, handle, *, on_event=None):
        self.sock = sock
        self.handle = handle
        self.on_event = on_event
        self.closed = threading.Event()
        self._writer = threading.Lock()
        self._guard = threading.Lock()
        self._ids = count()
        self._pending = {}

    def send(self, frame, body=None):
        # A large state response crosses as its already-encoded HTTP bytes. Only
        # the small envelope and the provider/event payloads use the JSON codec.
        if body is not None:
            frame['length'] = len(body)
        data = json.dumps(frame, separators=(',', ':')).encode() + b'\n'
        with self._writer:
            self._write(data, body)

    def _write(self, data, body=None):
        try:
            self.sock.sendall(data)
            if body:
                self.sock.sendall(body)
        except OSError as exc:
            raise Disconnected() from exc

    def _probe(self, frame, deadline):
        # Idle and ready are single small Unix-socket frames. Wait for space
        # under the writer lock so other callers cannot consume it first.
        if not self._writer.acquire(timeout=max(0, deadline - time.monotonic())):
            raise TimeoutError()
        try:
            try:
                with DefaultSelector() as selector:
                    selector.register(self.sock, EVENT_WRITE)
                    writable = selector.select(max(0, deadline - time.monotonic()))
            except (ValueError, OSError) as exc:
                raise Disconnected() from exc
            if not writable:
                raise TimeoutError()
            self._write(json.dumps(frame).encode() + b'\n')
        finally:
            self._writer.release()

    def call(self, operation, *, body=None, timeout=None, **args):
        future = Future()
        with self._guard:
            if self.closed.is_set():
                raise Disconnected()
            key = next(self._ids)
            self._pending[key] = future
        try:
            frame = {"call": key, "op": operation, "args": args}
            if timeout is None:
                self.send(frame, body)
                return future.result()
            if body is not None or args:
                raise ValueError('Only control probes support a timeout.')
            deadline = time.monotonic() + timeout
            self._probe(frame, deadline)
            return future.result(timeout=max(0, deadline - time.monotonic()))
        finally:
            with self._guard:
                self._pending.pop(key, None)

    def _answer(self, frame):
        body = None
        try:
            result = self.handle(frame['op'], **frame['args'])
            if isinstance(result, Response):
                body = result.body
                reply = {'status': result.status_code, 'type': result.headers.get('content-type')}
            else:
                reply = {'result': result}
        except FoundryError as exc:
            reply = {'error': [exc.code, exc.message, exc.details, exc.status_code]}
        except Exception as exc:
            reply = {'error': ['FIGHT_WORKER_ERROR', str(exc), None, 500]}
        try:
            self.send({'reply': frame['call'], **reply}, body)
        except Disconnected:
            pass  # The peer may have exited while the provider was answering.

    def listen(self):
        try:
            with self.sock.makefile('rb') as stream:
                for line in stream:
                    frame = json.loads(line)
                    if 'length' in frame:
                        length = frame['length']
                        body = stream.read(length)
                        if len(body) != length:
                            break
                        if 'reply' in frame:
                            frame['result'] = Response(body, status_code=frame['status'], media_type=frame['type'])
                        else:
                            frame['args']['body'] = body
                    if 'event' in frame:
                        # Deliver inline, before any subsequent event or route reply.
                        self.on_event(*frame['event'])
                    elif 'reply' in frame:
                        with self._guard:
                            future = self._pending.get(frame['reply'])
                            if future is not None and not future.done():
                                if 'error' in frame:
                                    code, message, details, status = frame['error']
                                    future.set_exception(FoundryError(code, message, details=details, status_code=status))
                                else:
                                    future.set_result(frame['result'])
                    else:
                        # Receiving must continue while a route calls back into the provider.
                        threading.Thread(target=self._answer, args=(frame,), daemon=True).start()
        except (OSError, ValueError):
            pass
        finally:
            self.close()

    def close(self):
        with self._guard:
            if self.closed.is_set():
                return
            self.closed.set()
            for future in self._pending.values():
                if not future.done():
                    future.set_exception(Disconnected())
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.sock.close()
