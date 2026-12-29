"""Ground pictures, props and catalog.json for the scene renderer. Usage: build_catalog.py <downloads> <rendered props>
Every picture is one file with two halves, so that a map opens with half the requests: colour above, surface below (red/green = direction, blue = relief or height).
A ground's halves are 512 px wide, all that a map of 128 px a square can show of a ground four squares wide."""
import hashlib, json, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

DL, PROPS = Path(sys.argv[1]), Path(sys.argv[2])
HERE = Path(__file__).resolve().parent
OUT = HERE.parents[1] / "static" / "scene"
SOURCES = json.loads((HERE / "sources.json").read_text())
SRC = SOURCES["ground"]
ROWS = json.loads((HERE / "props.json").read_text())
WEBP = ["-define", "webp:use-sharp-yuv=1"]


def join(name):
    subprocess.run(["magick", "-background", "none", PROPS / f"{name}.webp", PROPS / f"{name}.n.webp", "-append", "-quality", "88", "-define", "webp:exact=true", *WEBP, OUT / "props" / f"{name}.webp"], check=True)


def ground(src):
    d, to = DL / src, OUT / "ground"
    if (to / f"{src}.webp").exists():
        return
    ao = [d / "ao.jpg", "-compose", "Multiply", "-composite"] if (d / "ao.jpg").exists() else []
    subprocess.run(["magick", "(", d / "diff.jpg", *ao, "-resize", "512x512", ")", "(", "(", d / "nor.jpg", "-channel", "R", "-separate", ")", "(", d / "nor.jpg", "-channel", "G", "-separate", ")",
                    "(", d / "disp.jpg", "-colorspace", "Gray", "-normalize", ")", "-set", "colorspace", "sRGB", "-combine", "-resize", "512x512", ")", "-append", "-quality", "74", *WEBP, to / f"{src}.webp"], check=True)


for sub in ("ground", "props"):
    (OUT / sub).mkdir(parents=True, exist_ok=True)
with ThreadPoolExecutor(4) as pool:
    list(pool.map(ground, sorted({g["src"] for g in SRC.values()})))
catalog = {"ground": [], "props": [], "walls": [], "roofs": SOURCES["roofs"]}
for gid, g in SRC.items():
    catalog["ground"].append({"id": gid, "label": g["label"], "file": f"ground/{g['src']}.webp", "squares": g["squares"], "biomes": g["biomes"], "family": g["family"], **{k: g[k] for k in ("tint", "aka") if k in g}})
joins = []
for p in ROWS:
    done = PROPS / f"{p['id']}.json"
    if not done.exists():
        print("not rendered:", p["id"])
        continue
    files = json.loads(done.read_text())
    for f in files:
        joins.append(f["file"])
    row = {k: p[k] for k in ("id", "label", "about", "kind", "material", "solid", "sight", "canopy", "biomes", "tags", "tone", "aka", "broken") if k in p}
    row.update(files=files, w=files[0]["w"], h=files[0]["h"], height_ft=files[0]["ft"])
    catalog["walls" if p["kind"] == "wall" else "props"].append(row)
with ThreadPoolExecutor(4) as pool:
    list(pool.map(join, joins))
# Browsers keep the pictures for good; a new version makes them fetch the pictures again.
catalog["version"] = hashlib.sha256(b"".join(f.read_bytes() for f in sorted(OUT.rglob("*.webp")))).hexdigest()[:12]
(OUT / "catalog.json").write_text(json.dumps(catalog, separators=(",", ":")))
taken = sorted({g["src"] for g in SRC.values()} - {"clouds"} | {p["from"] for p in ROWS if "from" in p} | set(SOURCES["materials"]))
own = sorted(p["label"] for p in ROWS if "script" in p)
(OUT / "SOURCES.md").write_text("# Where the scene pictures come from\n\nPoly Haven, licence CC0 (free for any use):\n\n"
    + "".join(f"- {name}: https://polyhaven.com/a/{name}\n" for name in taken)
    + "\nOur own models, made by APP/tools/scene/models.py, models_places.py, models_trades.py and models_traces.py (their surfaces come from the materials above), and the sea of clouds, drawn by clouds.py:\n\n" + "".join(f"- {label}\n" for label in own))
print({k: len(v) for k, v in catalog.items()}, round(sum(f.stat().st_size for f in OUT.rglob("*.webp")) / 1e6, 1), "MB")
