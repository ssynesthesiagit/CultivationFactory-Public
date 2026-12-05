"""Run one warm table and its seats as a child of the HTTP service."""
import argparse
import asyncio
from contextvars import ContextVar
import json
import os
from pathlib import Path
import socket
import stat
import threading
import time

from app.fight_channel import Disconnected, FightChannel


_request_id = ContextVar('fight_request_id', default=None)


class FrontProvider:
    def __init__(self, channel):
        self.channel = channel

    def status(self):
        return self.channel.call('provider-status')

    def complete_json(self, *, prompt_text, system_message, purpose):
        return self.channel.call('provider-completion', request_id=_request_id.get(), prompt_text=prompt_text,
                                 system_message=system_message, purpose=purpose)


def serve(match_id, path):
    directory = path.parent.stat()
    if directory.st_uid != os.getuid() or stat.S_IMODE(directory.st_mode) != 0o700:
        raise ValueError('The fight socket requires a private service directory.')
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    sock.connect(str(path))
    # The first frame names filesystem settings and withheld variables. No web-app
    # startup, schema migrations, deletion processing or model service in a child.
    with sock.makefile('rb', buffering=0) as stream:
        config = json.loads(stream.readline())
    import httpx
    from fastapi import FastAPI, Response

    from agent_seats.providers import complete
    from app.api import build_seats, match_routes, register_error_handlers
    from app.core import Database, Settings
    from canonical_catalog import CanonicalCatalogAuthorityService
    from combat import fight_stream
    from combat.ext import load_plug_ins
    from combat.fight_host import IDLE_S
    from combat.gate5_service import CombatService
    from non_sphere_authority import NonSphereAuthorityService

    settings = Settings(**{k: Path(v) if v is not None else None for k, v in config['paths'].items()})
    load_plug_ins()
    db = Database(settings)
    authority = NonSphereAuthorityService(db)
    catalog = CanonicalCatalogAuthorityService(settings.root_dir, evidence_resolver=authority.resolve_evidence)
    catalog.sphere_display_names(())  # Authenticate and load the compiled CAT3 store.
    app = FastAPI(openapi_url=None)
    register_error_handlers(app, db)
    prefix = f'/api/tabletop/matches/{match_id}'
    guard = threading.Lock()
    active = 0
    last_used = time.monotonic()

    def idle():
        # Retirement needs only work ownership. It must also work when a
        # damaged save cannot supply a player-facing seat status.
        with seats._guard, seats.table._warm_guard:
            return not active and match_id not in seats._running and not seats.table._warm_running

    async def request(method, suffix, query, body, content_type):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
                                     base_url='http://fight') as client:
            # Construct the path from the owned id, never from a caller-supplied URL.
            url = httpx.URL(path=prefix + suffix, query=query.encode('latin1'))
            response = await client.request(method, url, content=body,
                                            headers={'content-type': content_type} if content_type else {})
            return Response(response.content, status_code=response.status_code,
                            media_type=response.headers.get('content-type'))

    def handle(operation, *, request_id=None, **args):
        nonlocal active, last_used
        with guard:
            if operation == 'ready':
                return True
            if operation == 'idle':
                return idle()
            if operation != 'request' or args['suffix'] not in suffixes:
                raise ValueError('Unknown fight operation')
            active += 1
        token = _request_id.set(request_id)
        try:
            return asyncio.run(request(**args))
        finally:
            _request_id.reset(token)
            with guard:
                last_used = time.monotonic()
                active -= 1

    channel = FightChannel(sock, handle)
    combat = CombatService(settings.root_dir, settings.data_dir, ai_provider=FrontProvider(channel), authority=authority)

    def seat_completion(profile, prompt, png):
        if (profile.get('key_env') in config['withheld']
                or (profile['kind'] == 'cli' and config['withheld'])):
            return channel.call('provider-completion', seat_id=profile['id'], prompt=prompt,
                                options=profile.get('request_options', {}), timeout_s=profile['timeout_s'],
                                body=png)
        return complete(profile, prompt, png)

    seats = build_seats(combat, settings.data_dir, catalog, provider=seat_completion)
    routes = match_routes(seats)
    suffixes = {route.path.split('{match_id}', 1)[1] for route in routes.routes}
    app.include_router(routes)

    def relay(mid, message):
        nonlocal last_used
        if mid == match_id:
            last_used = time.monotonic()
            try:
                channel.send({'event': [message.kind, message.payload]})
            except Disconnected:
                pass  # The front has already closed the stream.

    fight_stream._relay_to_front(relay)
    threading.Thread(target=channel.listen, name='fight-front', daemon=True).start()
    try:
        while not channel.closed.wait(60):
            with guard:
                if time.monotonic() - last_used >= IDLE_S and idle():
                    break
    finally:
        channel.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--match', required=True)
    parser.add_argument('--socket', required=True, type=Path)
    args = parser.parse_args()
    serve(args.match, args.socket)
