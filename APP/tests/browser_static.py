"""Playwright route for inline test pages that load the real APP/static/tabletop modules.

Browser tests build one HTML page and answer its requests with `tabletop_route(html)`.
The page's own path gets the HTML. Any file directly in static/tabletop is served
with its bytes and a content type from its extension: `.js`/`.mjs` as text/javascript,
`.json` as application/json (board modules import JSON files), `.css` as text/css.
Everything else is aborted, so no test reaches the network.
Used by: test_builtin_arenas_browser, test_sol35_browser, test_lighting_sky_browser_optin,
test_foggrey_browser, test_mmx110_darkness_visuals_browser_optin, test_fog_altitude_browser,
test_fogmem1_browser.
"""
import mimetypes
from pathlib import Path
from urllib.parse import urlparse

STATIC = Path(__file__).resolve().parents[1] / "static" / "tabletop"
FIXED_TYPES = {".js": "text/javascript", ".mjs": "text/javascript",
               ".json": "application/json", ".css": "text/css"}


def content_type(name):
    suffix = Path(name).suffix
    return FIXED_TYPES.get(suffix) or mimetypes.guess_type(name)[0] or "application/octet-stream"


def tabletop_route(html):
    """Return a Playwright route handler that serves `html` at the page path and static/tabletop files."""

    def serve(route):
        name = urlparse(route.request.url).path.lstrip("/")
        if not name:
            route.fulfill(body=html, content_type="text/html")
        elif "/" not in name and (STATIC / name).is_file():
            route.fulfill(body=(STATIC / name).read_bytes(), content_type=content_type(name))
        else:
            route.abort()

    return serve
