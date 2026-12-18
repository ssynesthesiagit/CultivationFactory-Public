"""Lead-only GHOSTMARK1 desktop viewport screenshots. Not a test: it launches Chromium, so run it outside the sandbox.

Usage (lead):
    GHOSTMARK1_BASELINE_BOARD=/path/to/board_before.js python APP/tools/ghostmark1_screenshots.py

The "before" board is the pre-fix board.js, exported by the lead (for example with
`git show <pre-fix-commit>:APP/static/tabletop/board.js > /path/to/board_before.js`). This script never reads git
history itself, so it stays out of the public CI snapshot.
Output goes to GHOSTMARK1_EVIDENCE (default /var/tmp/auto-audit/fix/GHOSTMARK1-evidence).
"""
import os
from pathlib import Path
from urllib.parse import urlparse


HTML = '''<!doctype html><link rel="stylesheet" href="/tabletop.css">
<style>body{margin:0;background:#141821}#host{width:1024px;height:768px}</style>
<div id="host"></div><script type="module">
import {createBoard} from '/board.js';
const board=createBoard(document.querySelector('#host'));
board.setMap({width:8,height:6,background:{style:'plain'},walls:[],trees:[],objects:[]});
board.setFog(new Uint8Array(48),new Uint8Array(48).fill(1));
board.setRemembered({cells:{19:{tokens:[{name:'Sun Taitian',label:'ST'}]}},ghosts:[19],changed:[]});
board.fit();window.ready=true;
</script>'''


def main():
    from playwright.sync_api import sync_playwright
    root = Path(__file__).resolve().parents[2]
    static = root / 'APP' / 'static' / 'tabletop'
    evidence = Path(os.environ.get('GHOSTMARK1_EVIDENCE', '/var/tmp/auto-audit/fix/GHOSTMARK1-evidence'))
    evidence.mkdir(parents=True, exist_ok=True)
    baseline = Path(os.environ['GHOSTMARK1_BASELINE_BOARD']).read_text(encoding='utf-8')
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path='/usr/bin/chromium', args=['--no-sandbox'])
        try:
            for stage in ('before', 'after'):
                page = browser.new_page(viewport={'width': 1024, 'height': 768}, device_scale_factor=1)
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))

                def serve(route):
                    name = urlparse(route.request.url).path.lstrip('/')
                    if not name:
                        route.fulfill(body=HTML, content_type='text/html')
                    elif name == 'board.js' and stage == 'before':
                        route.fulfill(body=baseline, content_type='text/javascript')
                    elif '/' not in name and (static / name).is_file():
                        route.fulfill(path=str(static / name),
                                      content_type='text/css' if name.endswith('.css') else 'text/javascript')
                    else:
                        route.abort()

                page.route('**/*', serve)
                page.goto('http://ghostmark1.test/')
                page.wait_for_function('window.ready === true')
                assert not errors, errors
                if stage == 'after':
                    ghost = page.locator('.tt-remembered-token')
                    assert ghost.count() == 1
                    assert ghost.evaluate("node => getComputedStyle(node).pointerEvents") == 'none'
                    ghost.hover(force=True)
                    page.locator('.tt-zone-tip').filter(has_text='They may have moved.').wait_for(state='visible')
                page.screenshot(path=str(evidence / f'{stage}.png'))
                page.close()
        finally:
            browser.close()


if __name__ == '__main__':
    main()
