"""Writes the maps the game ships with, from the plans in shipped.json:  python -m combat.land.shipped [map id ...]"""
import json
import sys
from pathlib import Path

from ..tabletop import TabletopMapStore
from . import build

for map_id, row in json.loads(Path(__file__).with_name("shipped.json").read_text(encoding="utf-8")).items():
    if not sys.argv[1:] or map_id in sys.argv[1:]:
        doc, _, wrong = build(row["plan"], row["seed"])
        TabletopMapStore(Path(__file__).parents[1] / "maps").save({**doc, "map_id": map_id, "picker_order": row["picker_order"]})
        print(map_id, wrong or "")
