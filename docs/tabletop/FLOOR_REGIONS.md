# Authoring floor regions

Floor rows are explicit painted cells. The renderer draws those cells, including
outdoor paving; it cannot infer that a brick square was intended for indoors.
An indoor floor must use the walkable room's cells, excluding its wall squares,
rather than a rectangle around the building. Roads and forecourts need their own
exterior material.

Map generators can call `tools.map_floor_regions.confine_floor_to_rooms` before
saving through `TabletopMapStore`. The helper uses the existing authored room
detector, including wall sections, closed door footprints, and short entrance
gaps. It keeps the selected floor in fully floored indoor rooms and replaces its
other cells with an explicitly chosen exterior surface. It does not mutate the
input or change a fight. This is opt-in: deliberate outdoor paving stays valid.
The room must already have indoor flooring throughout for detection to succeed.

Check a generated map before shipping it (from `APP/`):

```sh
python -m tools.map_floor_regions combat/maps/builtin-willow-village-compound.json \
  --floor herringbone_brick --outside packed_dirt --check
```

Without `--check`, the command emits a corrected map document to standard output
for review. It never writes the input file or live data. To preview a corrected
shipped map, start a new fight or open a copy in the editor; an existing fight
retains the battlefield document sealed when it was created.
