"""Offline remembered-ground regressions, including the table snapshot/reload path."""
from pathlib import Path
import json
import os
import subprocess

import pytest


@pytest.mark.parametrize("name", ["fog_memory_board", "fog_memory", "fog_memory_store", "fog_polygon", "floor-art-indoor", "scenery-reuse", "board"])
def test_remembered_ground_node(name):
    root = Path(__file__).resolve().parents[2]
    result = subprocess.run(
        ["/usr/bin/node", "--test", "--test-isolation=none", "--test-reporter=tap", f"APP/static/tabletop/{name}.test.mjs"],
        cwd=root, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        timeout=180,
    )
    print(result.stdout)
    assert result.returncode == 0, result.stdout


@pytest.mark.parametrize("mutation,pattern", [
    ("footprint", "natural background and diagonal"),
    ("plain", "plain ground and its transparent"),
    ("readiness", "delayed image readiness"),
    ("border", "exact border seam"),
    ("blend", "exact blended boundary"),
    ("quota", "table captures survive a quota-limited reload"),
    ("upload-backdrop", "transparent uploaded ground"),
    ("upload-theme-cache", "transparent uploaded ground"),
])
def test_regression_rejects_missing_fix(mutation, pattern, tmp_path):
    """Mutate only a subprocess module load; never edit production files."""
    root = Path(__file__).resolve().parents[2]
    target = "fog_memory_store.js" if mutation == "quota" else "board.js"
    source = (root / f"APP/static/tabletop/{target}").read_text()
    if mutation == "quota":
        old = "else await backend.set(key, snapshot);"
        assert old in source
        source = source.replace(old, "else saveMemory(storage, key, snapshot);", 1)
    elif mutation == "footprint":
        start = source.index("        for (const [x, y] of row.cells) {", source.index("inexactFloorCells = new Set(hardCells)"))
        end = source.index("\n      }\n      if (!floor.hidden", start)
        source = source[:start] + "        for (const [x, y] of row.cells) inexactFloorCells.add(`${x},${y}`);" + source[end:]
    else:
        old, new = {
            "plain": ('context.drawImage(painted, 0, 0);', 'if (background.style !== "plain") context.drawImage(painted, 0, 0);'),
            "readiness": ('handlers.onFloorReady?.();', '/* missing readiness snapshot */'),
            "border": ('context.stroke();', '/* missing border stroke */'),
            "blend": ('if (!blend || isArtificial(row.style)) {', 'if (true) {'),
            "upload-backdrop": ('context.fillRect(0, 0, destW, destH);', '/* missing sight-time backdrop */'),
            "upload-theme-cache": (":${backdrop.join(',')}`", '`'),
        }[mutation]
        assert old in source
        source = source.replace(old, new, 1)
    loader = tmp_path / "mutation-loader.mjs"
    loader.write_text(
        "import {registerHooks} from 'node:module';\nregisterHooks({load(url, context, nextLoad) {\n"
        "const result = nextLoad(url, context);\n"
        "if (url.startsWith('file:') && new URL(url).pathname.endsWith('/" + target + "')) "
        "return {...result, source: " + json.dumps(source) + "};\n"
        "return result;\n}});\n"
    )
    result = subprocess.run(
        ["/usr/bin/node", "--import", str(loader), "--test", "--test-isolation=none", "--test-reporter=tap", "--test-name-pattern", pattern,
         "APP/static/tabletop/fog_memory_board.test.mjs"],
        cwd=root, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=180,
    )
    print(f"NEGATIVE CONTROL {mutation}\n{result.stdout}")
    assert result.returncode != 0, "regression passed with its fix removed"
    assert "not ok" in result.stdout and "AssertionError" in result.stdout, result.stdout
    if mutation == "quota":
        assert "all accumulated sight-time pixels reload exactly" in result.stdout, result.stdout
    elif mutation == "upload-backdrop":
        assert "transparent pixels preserve the sight-time backdrop" in result.stdout, result.stdout
    elif mutation == "upload-theme-cache":
        assert "new visible captures refresh the theme-sensitive composition cache" in result.stdout, result.stdout


@pytest.mark.skipif(os.environ.get("CF_REMEMBERED_GROUND_BROWSER") != "1",
                    reason="lead must set CF_REMEMBERED_GROUND_BROWSER=1 outside the sandbox")
def test_uploaded_map_features_remembered_ground_pixels():
    """Moved from test_remembered_ground_browser.py (TESTCUT14 deleted that file on
    main; MAPPARTIAL1RB5 keeps this branch's added check in this existing file).
    Lead-only native canvas/PNG verification; never launch a GUI in the lane sandbox."""
    import functools
    import threading
    from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

    from playwright.sync_api import sync_playwright

    static = Path(__file__).resolve().parents[2] / "APP/static"

    class QuietHandler(SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(QuietHandler, directory=str(static)))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(executable_path="/usr/bin/chromium", args=["--no-sandbox"])
            try:
                page = browser.new_page()
                base = f"http://127.0.0.1:{server.server_port}"
                page.goto(base + "/tabletop/tabletop.css")
                page.set_content(f'<link rel="stylesheet" href="{base}/themes.css">'
                                 f'<link rel="stylesheet" href="{base}/tabletop/tabletop.css">'
                                 '<body class="tt-app"><div id="host"></div></body>')
                uploaded = page.evaluate("""async base => {
                  const {createBoard} = await import(base + '/tabletop/board.js');
                  const host = document.createElement('div'); document.body.appendChild(host);
                  const board = createBoard(host);
                  const source = document.createElement('canvas'); source.width=4; source.height=2;
                  const src = source.getContext('2d'); src.fillStyle='#ef39c0'; src.fillRect(0,0,4,2);
                  const background = {url: source.toDataURL(), fit:'stretch', seed:1};
                  const map = {width:4,height:2,walls:[],trees:[],display:{},background,
                    cells:{blocked:[],cover:[],hazard:[],difficult:[],sightGhost:[]},ruleTerrain:[]};
                  const water = {floor:'shallows',terrain:'DIFFICULT',look:'roots',
                    area:[[0,0],[3,0],[3,2],[0,2]]};
                  const walk = {floor:'wood',area:[[1,0],[2,0],[2,2],[1,2]]};
                  const pixels = async record => {
                    const image = new Image(); image.src=record.swatch; await image.decode();
                    const c=document.createElement('canvas'); c.width=c.height=16;
                    const ctx=c.getContext('2d'); ctx.drawImage(image,0,0);
                    return Array.from(ctx.getImageData(0,0,16,16).data);
                  };
                  board.setMap({...map,features:[water,walk]});
                  await board.element.querySelector('.tt-bg-image').decode();
                  const canvas=board.element.querySelector('.tt-bg-floor');
                  const visible=!canvas.hidden && canvas.previousElementSibling.classList.contains('tt-bg-image');
                  const waterRecord=board.floorRecordAt(0,0), walkRecord=board.floorRecordAt(1,0), bareRecord=board.floorRecordAt(3,0);
                  const waterPixels=await pixels(waterRecord), walkPixels=await pixels(walkRecord), barePixels=await pixels(bareRecord);
                  const scatter=!!board.element.querySelector('mask polygon');
                  board.setMap({...map,features:[water]});
                  const withoutWalk=await pixels(board.floorRecordAt(1,0));
                  board.setMap({...map,features:[]});
                  const hidden=canvas.hidden;
                  board.setRemembered({cells:{1:{floor:walkRecord,terrain:[],zones:[],tokens:[],objects:[]}},ghosts:[1],changed:[1],width:4});
                  const frozen=await pixels({swatch:board.element.querySelector('.tt-remembered-floor').getAttribute('href')});
                  return {visible,scatter,hidden,water:JSON.stringify(waterPixels)!==JSON.stringify(barePixels),
                    walk:JSON.stringify(walkPixels)!==JSON.stringify(withoutWalk),
                    frozen:JSON.stringify(frozen)===JSON.stringify(walkPixels)};
                }""", base)
                print("UPLOADED FEATURE RESULT", uploaded)
                assert all(uploaded.values())
            finally:
                browser.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
