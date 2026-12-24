"""Download the CC0 pictures and models named in sources.json and props.json. Usage: fetch.py <download dir>
Everything comes from Poly Haven (CC0); the raw downloads stay outside the repository."""
import json, sys, urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

OUT = Path(sys.argv[1])
HERE = Path(__file__).parent
SRC = json.loads((HERE / "sources.json").read_text())
MODELS = {p["from"] for p in json.loads((HERE / "props.json").read_text()) if "from" in p}


def get(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 asset-fetch"}), timeout=300)


def save(url, path):
    if path.exists():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    with get(url) as r, part.open("wb") as f:
        while chunk := r.read(1 << 20):
            f.write(chunk)
    part.rename(path)


def jobs(asset):
    files = json.load(get(f"https://api.polyhaven.com/files/{asset}"))
    if asset in MODELS:
        row = files["blend"]["1k"]["blend"]
        yield row["url"], OUT / asset / f"{asset}.blend"
        for name, inc in row["include"].items():
            yield inc["url"], OUT / asset / name
        return
    for kind, name in (("Diffuse", "diff"), ("nor_gl", "nor"), ("Displacement", "disp"), ("AO", "ao"), ("Rough", "rough")):
        if kind in files:
            yield files[kind]["2k"]["jpg"]["url"], OUT / asset / f"{name}.jpg"


assets = sorted({g["src"] for g in SRC["ground"].values()} | MODELS | set(SRC["materials"]))
with ThreadPoolExecutor(6) as pool:
    todo = [j for rows in pool.map(lambda a: list(jobs(a)), assets) for j in rows]
    list(pool.map(lambda j: save(*j), todo))
print(len(assets), "assets,", len(todo), "files")
