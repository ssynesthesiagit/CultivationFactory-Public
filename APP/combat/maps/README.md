# Built-in tabletop maps

These shipped maps use `TianxiaTabletopMap.v1`, exactly like owner maps under
`combat_maps`. `CombatService.tabletop_maps` supplies this directory to
`TabletopMapStore`; both sources use the editor's rasterizer, material validation,
and battlefield conversion. Owner maps remain in their own data directory.

Built-in map ids are reserved and read-only. In the map editor, choose **Copy of**
an arena, give it a new name, and save to create an editable owner map. A saved
fight seals its arena; later edits to a shipped map affect only new fights.
New fights and Quick Build tournaments start on the Sect Trial Platform.

## Where they come from

Every file here is written by the map maker (`combat/land`), the same one that makes
a player's wish into a map. **Do not edit the files by hand.** Change the plan or the
seed of a map in `combat/land/shipped.json` and run, from `APP`:

    python -m combat.land.shipped [map id ...]

A better maker improves all of them the same way: run it without ids and look at the
pictures. Each map has twelve starts a side; the maker checks that everybody can reach
everybody by two different ways, that neither side is better off, that the middle is
neither a bare field nor a maze, and mends what is wrong by moving things.

Simple cover comes only from objects whose entry in `static/scene/catalog.json` says
`"sight": "low"`, on the squares they lie on. Bushes, crates, fences and low rocks give
it because the catalogue says so; grass, flowers, rugs and litter never do.

| Order | Name | Id | Squares | What it is |
|---|---|---|---|---|
| 2 | Sect Trial Platform | `builtin-sect-trial-platform` | 30 × 24 | A round stage of pale stone in the court of a sect, under the steps of its great hall. |
| 3 | Bamboo Forest Ravine | `builtin-bamboo-forest-ravine` | 32 × 24 | A stream cuts through thick bamboo between grey crags. One wooden bridge carries the path across. |
| 4 | Ruined Spirit Shrine | `builtin-ruined-spirit-shrine` | 32 × 24 | A shrine still stands among spirit trees at dusk; the halls beside it have fallen in. |
| 5 | Mountain Pass | `builtin-mountain-pass` | 32 × 24 | Mist hangs in a stone pass. Two crags and a row of cairns split the way between the cliffs. |
| 6 | Willow Village | `builtin-willow-village-compound` | 44 × 32 | Farm houses, kitchen gardens and a lily pond along a winding lane. |
| 7 | Emerald Canopy | `builtin-emerald-canopy` | 56 × 40 | Three trodden paths wind through dense jungle, past a statue and a fallen shrine, over a shallow stream. |
| 8 | Cloudwater Crossing | `builtin-cloudwater-crossing` | 48 × 32 | A paved road crosses a deep river on one wooden bridge, in a forest of old pines. |
| 9 | Jade Sutra Hall | `builtin-jade-sutra-hall` | 36 × 28 | The long nave of a sutra hall with rows of pillars and shelves, and reading rooms along both sides. |
| 10 | River Delta Isles | `builtin-river-delta-isles` | 56 × 36 | Green islands ring a small one in the middle. Boardwalks join them over deep water. |
| 11 | Ruined Sect Terraces | `builtin-ruined-sect-terraces` | 48 × 34 | The great court of a fallen sect. Its halls have lost their roofs and the forest is coming in. |
| 12 | Ricefield Valley | `builtin-ricefield-bamboo-valley` | 60 × 34 | A few farm houses among flooded rice paddies, with one bridge over the stream. |
| 13 | Sunken Cavern Lake | `builtin-sunken-cavern-lake` | 50 × 34 | Glowing crystals light the shore of a deep lake far below the ground. |
| 14 | Frontier Fortress Wall | `builtin-frontier-fortress-wall` | 60 × 40 | A great wall with one gate and two breaches, the besiegers' engines before it and the garrison's yard behind. |
| 50 | Sunken Marsh | `builtin-realm-sunken-marsh` | 48 × 32 | Dark pools between reeds and willows. Boardwalks cross the water, a causeway goes round it. |
| 51 | Market Quarter | `builtin-realm-market-quarter` | 52 × 34 | Shops and stalls along a paved street, and a bridge over the canal. |
| 52 | River Gorge | `builtin-realm-waterfall-gorge` | 50 × 36 | A deep river winds between high cliffs. One bridge joins the banks. |
| 53 | Maple Shrine | `builtin-realm-maple-shrine` | 48 × 36 | A shrine pavilion in a red maple wood, by a river with one bridge. |
| 60 | Ironfang Bandit Camp | `builtin-frontier-bandit-camp` | 48 × 34 | Tents, two halls and watchtowers behind a palisade in the woods, at dusk. Three gates lead in. |
| 61 | Saltflat Caravanserai | `builtin-frontier-salt-caravanserai` | 48 × 34 | A walled inn on the salt road with a well in its wide court. Two of its halls lie in ruins. |
| 62 | Imperial Tomb | `builtin-frontier-bamboo-imperial-tomb` | 48 × 34 | Dark burial chambers round a lit sarcophagus. One of them is full of open pits. |
| 63 | Frozen Fishing Lake | `builtin-frontier-frozen-fishing-lake` | 44 × 32 | A frozen lake among snowy firs, with two fishermen's huts on its shore. |

`description` and `picker_order` (2–999) are for the fight pickers and change no rule.

## Drawn ground: `features` and partial squares

A map may list `features`: each row is one shape with its look and its rule
together, for example
`{"floor": "shallows", "terrain": "DIFFICULT", "path": [[21, 0], [22, 7], ...], "width": 4}`
(a band with round ends and joins) or `{"floor": "wood", "area": [[x, y], ...]}`
(a closed outline). Points are in squares and may be fractional; an optional
`look` scatters that terrain look inside the shape (drawing only). Later rows lie
on top of earlier ones: a boardwalk without terrain laid across water removes
the water's rule under it.

**A square counts as a terrain (or a floor) when more than half of it is
covered by that terrain.** Exactly half does not count. Kinds add up across
shapes: two difficult shapes covering 30% each make a square 60% difficult.
`combat/tabletop.py feature_coverage` is the only place this is decided; the map
expands into ordinary cell rows (`from_features: true`) before anything else
reads it, so fights, sealing, fog, AI and sight read cells as before. The board
draws the shapes themselves; the rules overlay shows which squares count.

Backgrounds paint low-contrast ground only. Water, pits and headstones that a
background used to paint had no rule; a map that wants a pond draws it as a
feature. The map editor shows `map_warnings`, and
`tests/test_builtin_arenas.py` holds every shipped map to none: every feature
counts for at least one square, no wall covers no square, and no terrain or
zone square lies on a blocked square.
