# Built-in tabletop maps

These shipped maps use `TianxiaTabletopMap.v1`, exactly like owner maps under
`combat_maps`. `CombatService.tabletop_maps` supplies this directory to
`TabletopMapStore`; both sources use the editor's rasterizer, material validation,
and battlefield conversion. Owner maps remain in their own data directory.

Built-in map ids are reserved and read-only. In the map editor, choose **Copy of**
an arena, give it a new name, and save to create an editable owner map. A saved
fight seals its arena; later edits to a shipped map affect only new fights.

`retired: true` on a shipped map removes it from both fight pickers, the editor's
**Copy of** list, and new-fight creation (including explicit requests for its id).
The file and direct `TabletopMapStore.get` lookup remain available for historical
references. Retirement is listing metadata only: it does not enter normalized
maps or sealed battlefields. Owner maps, including Bamboo Road (`bamboo-road`)
and Wooden Dungeon (`wooden-dungeon`), are not filtered.
New fights default to Sect Trial Platform. Quick Build tournament fights use
the same default when no arena is supplied.

- Retired: `builtin-pillar-arena.json` (`battlefield:map.builtin-pillar-arena`): a marble
  ring around sand, five blocking stone pillars, tree corners, and loose rubble.
  West/east tiled staging lanes hold three starts each.
- Retired: `builtin-mist-courtyard.json` (`battlefield:map.builtin-mist-courtyard`): a
  flagstone courtyard with tiled crossings, four stone tree planters, rubble,
  and lightly obscured mist. West/east starts hold two or three fighters.

Filled walls use the tabletop's existing stone texture. Backgrounds and floors
use seeded procedural textures; no external artwork is required. Loose rubble
costs double movement; courtyard mist lightly obscures everyone in its painted
squares. Both are natural scenery throughout a fight, without costs or damage.
Their effects are ordinary entries in `combat/rules/terrain.json`.

The classic Pillar Arena and Mist Courtyard under `combat/rules/arenas` are also
retired with the same flag. They are absent from every selection catalog and
new-fight creation. Historical sealed saves retain their names and geometry.
`factory_arenas(include_retired=True)` is reserved for historical rule-arena
fixture writers; it strips the flag before sealing, preserving original hashes.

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
`tests/test_map_materials.py` holds every shipped map to none: every feature
counts for at least one square, no wall covers no square, and no terrain or
zone square lies on a blocked square.

Optional `description` text supplies flavour and tactics in both fight pickers;
`picker_order` (2–999) orders available maps, starting with Sect Trial Platform.
Both fields survive editor copies; neither changes combat mechanics.

- `builtin-sect-trial-platform.json`: a square white-marble jade stage, gold
  edge marking and teal courtyard lanes, pavilion pillars, incense burners,
  low spectator rails (+2 AC cover), and loose courtyard rubble. The stage is
  visually raised only; its painted boundary introduces no ring-out or fall rule.
- `builtin-bamboo-forest-ravine.json`: dense bamboo screens, blocking trunks and
  stone banks, low-bank cover, a shallow stream costing double movement, and a
  wooden bridge that crosses without extra movement cost. No depth or fall rules.
- `builtin-ruined-spirit-shrine.json`: broken prayer-hall walls, central shrine,
  fallen-masonry cover, rubble fields and sparse brazier fire paint. Existing
  map fire supplies lightly obscured heat shimmer only; the map-zone adapter
  does not apply Fire Terrain's ability-triggered entry damage or conditions.
- `builtin-mountain-pass.json`: a cliff-wall corridor with offset spurs and
  blocking boulders, low-rock cover, scree and two lightly obscured mist pockets.
  Mist introduces no automatic hiding; there are no altitude or falling rules.

## Additional arenas

These four arenas have different, hand-designed sizes, with six distinct starts
on each side. Picker orders 6–9 place them after the originals. Each first pair
of starts is 13 squares apart along an open route, and every start can reach an
opposing start within 24 squares of movement, counting difficult terrain twice.
That gives ordinary 30-foot-speed teams room to engage within two rounds of
combined movement; the extra space supplies flanks, rooms and retreat routes.
They use the existing procedural top-down art: biome trees, natural floor
blending, crisp indoor floors, wall styles and catalog objects. Rule information
remains in the table's hover text and overlays. No external art is required.

- `builtin-willow-village-compound.json` — **Willow Village Compound** (6).
  **40 × 30 squares (200 × 150 feet)**: a rammed-earth compound with four
  furnished homes, gardens, a well and market lanes around a wooden-floored
  ancestral hall. Stalls stand along lane edges, homes have two-square open
  entrances, shelves and beds sit against walls, and tables have walking room.
  Starts face each other across the hall forecourt, with north and south routes.
  Every enclosure uses one wall style on all four sides. The hall perimeter,
  from (14, 3) through (25, 10), is made entirely of independently
  destructible `wall_section` objects: Large resilient stone, **27 HP, AC 17**.
  Its south door at (19, 10) is a Medium resilient wooden `door`: **18 HP, AC 15**,
  initially closed, unlocked and unjammed. Opening or destroying the door opens
  its square; destroying a wall opens that section alone. No permanent vector
  wall overlaps the hall perimeter. The outer compound walls are permanent
  scenery, as are the home walls. The well, carts and stalls use ordinary catalog
  object rules. Low courtyard stones give +2 AC cover; rubble costs double movement.
- `builtin-emerald-canopy.json` — **Emerald Canopy** (7).
  **56 × 40 squares (280 × 200 feet)**: 100 authored trees in irregular groves,
  three clearings, a central trail, north and south paths and two connecting
  woodland routes. Starts occupy the central clearing, leaving useful forest
  flanks instead of a long approach from the map edges. Moss and ferns blend
  naturally; bamboo screens, root patches and fallen-log cover surround the paths.
  The spring and herbs are decoration, with no healing effect. Bamboo and roots
  cost double movement, bamboo blocks sight, and logs give +2 AC cover.
- `builtin-cloudwater-crossing.json` — **Cloudwater Crossing** (8).
  **48 × 32 squares (240 × 160 feet)**: a winding river runs the full map length
  between pine banks, rock spurs, low-rock cover and terrace paths. A broad stone
  crossing at rows 8–10, a timber bridge at rows 20–21, and a pebbled ford at
  rows 26–28 connect the banks. Water, including the ford, costs double movement;
  the bridges do not. Starts face across the river near the stone crossing.
  There are no added falling, drowning or elevation rules.
- `builtin-jade-sutra-hall.json` — **Jade Sutra Hall** (9).
  **32 × 24 squares (160 × 120 feet)**: a broad jade assembly aisle, three north
  reading rooms and three south meditation rooms. All perimeter and partition
  walls use the same red-palace style. Six wooden doors at (6, 8), (15, 8),
  (25, 8), (6, 15), (15, 15), (25, 15), each **18 HP, AC 15**, are initially
  closed, unlocked and unjammed. Mounted doors cut openings in their partitions;
  the remaining vector walls are permanent scenery. Shelves stand against the
  north wall, reading tables have walking room, and both sides of every doorway
  stay clear. Starts face across the assembly aisle. Shelves, screens and temple
  furnishings use the existing object catalog; incense gives +2 AC cover.
  Crisp rugs, bamboo floors, tatami and prayer mats are scenery.

## Big arenas (MAPS1)

These five arenas are larger still, with six starts on each side at least
25 squares (125 feet) apart by path and no start in the far side's line of sight. Each has several
routes between the starts (never one corridor), a chokepoint and open ground, cover clusters, and
at least one terrain feature that costs extra movement. Picker orders 10–14 place them after the
originals and the four additional arenas above. They use the same seeded procedural top-down art
as every other shipped map; no external artwork is required.

- `builtin-river-delta-isles.json` — **River Delta Isles** (10).
  **280 × 180 feet (56 × 36 squares)**: a wide river channel splits the map. Shallow water costs
  double movement everywhere except its three crossings -- a north stone ford, a middle timber
  bridge and a south plank bridge -- which cost ordinary movement. Two mid-river islets and bank
  mangroves block sight and movement; fallen logs give +2 AC cover on the open floodplains. Both
  sides start on their own home bank, screened from the far bank by their own mangrove stand.
- `builtin-ruined-sect-terraces.json` — **Ruined Sect Terraces** (11).
  **240 × 170 feet (48 × 34 squares)**: a ruined mountain valley stepped by two broken retaining
  walls, each with three gaps offset so no single straight lane crosses both -- west and east
  stairs are sheltered routes, while the aligned central breach is a wide-open rubble shortcut.
  Rubble fields and the central breach cost double movement; broken pillars and statue plinths
  give +2 AC cover. Both sides start in a courtyard at their own end of the valley.
- `builtin-ricefield-bamboo-valley.json` — **Ricefield Bamboo Valley** (12).
  **300 × 160 feet (60 × 32 squares)**: three bands of flooded rice paddies cross the width, each
  costing double movement, broken by raised dirt dikes every ten feet that cost ordinary movement
  -- several parallel lanes, not one crossing. Bamboo groves at the north and south edges are
  dense stands that really block sight (the same large-stand rule as Bamboo Forest Ravine) and
  cost double movement. A village square of four wattle huts sits at the valley's centre, blocking
  sight and movement with a single open doorway each; low garden walls give +2 AC cover near its
  corners. Both sides start at their own end of the valley.
- `builtin-sunken-cavern-lake.json` — **Sunken Cavern Lake** (13).
  **250 × 170 feet (50 × 34 squares)**: a cave system around a central underground lake; shallow
  water costs double movement. A solid stalagmite islet splits the lake and blocks sight. Rock
  walls divide each side's chamber from the lake cavern, each with one wide gap; the open lake
  itself, split by the islet, gives a second route choice around either bank. Qi-crystal clusters
  give +2 AC cover throughout. Both sides start in their own chamber.
- `builtin-frontier-fortress-wall.json` — **Frontier Fortress & Outer Wall** (14).
  **300 × 200 feet (60 × 40 squares)**: an outer wall runs the width of the map with a central
  gatehouse chokepoint and open flanks at both map edges -- attackers can push the gate or swing
  wide around either end. Churned siege mud south of the wall costs double movement; low sandbag
  walls and temple statues give +2 AC cover on both sides. Attackers start in the southern siege
  field, defenders in the northern courtyard.

`tests/test_builtin_arenas.py` checks these five the same way as the four additional arenas above,
plus a shared, data-driven check (all builtin maps with six-a-side starts) that every start can
path to every enemy start, the closest pair is at least 25 squares apart by path, and no start has
line of sight to an enemy start.

## Frontier arenas (MAPS4, owner 2026-10-13)

Four large arenas take the owner's "bigger areas, starting locations further away, interesting
layouts" direction. Each carries six starts per team; the closest start pair is at least **25 squares
(125 ft) apart by a walking route**, and every start is sheltered — by walls, trunks or dense bamboo —
so no fighter begins in an enemy's line of sight. They use the existing procedural top-down art and
only terrain that already exists in `combat/rules/terrain.json`; picker orders **60–63** place them
after the arenas above. As with every shipped map, rule information stays in the table's hover text and
overlays, never painted onto the map.

`tests/test_builtin_arenas.py` proves each frontier map end to end: it loads through
`TabletopMapStore`, seals a float-free battlefield, has six legal unoccupied starts per team, connects
every start to every enemy start, keeps the closest pair ≥ 25 squares apart by path, and blocks all
start-to-start lines of sight through the real combat grid. It also runs one representative AI fight
to a reload/replay PASS and records building one TableState and one AI step per map against
Mountain Pass. Browser visual previews are rendered by the lead; this repository has no Python
map-rasterizer (Pillow is used only for AI token portraits), so no PNG is shipped here.

- `builtin-frontier-bandit-camp.json` — **Ironfang Bandit Camp** (60).
  **44 × 32 squares (220 × 160 feet)**: a bandit fort of timber palisades stands on rocky hills,
  its west and east walls solid between the two start clearings and its north and south gates the
  way in. Team starts face each other across the fort (west and east bowls), with a north route
  over the rocks, a south route across a stream, a diagonal through the fort's side doors, and
  through the courtyard as the contested centre. Boulders, crags and low fences give +2 AC cover;
  palisades, trunks and the low board-room fences block sight and movement. Rocky scree
  (`loose rubble`) and the shallow southern stream cost double movement, while the plank bridge stays
  quick. No depth or falling rules.
- `builtin-frontier-salt-caravanserai.json` — **Saltflat Caravanserai Ruin** (61).
  **48 × 32 squares (240 × 160 feet)**: the broken stone shell of a roadside caravanserai on pale
  salt flats. Its standing walls and inner partitions make rooms and chokepoints; team starts sit in
  the shelter of the west and east wings. The old trade road runs east–west through the courtyard,
  with a north gate, a south gate and a stone crossing of the southern brine channel as the routes.
  Wrecked walls, sandstone and salt crust give +2 AC cover; standing ruins block sight and movement;
  salt crust, fallen masonry (`loose rubble`) and the shallow brine cost double movement, while the
  stone crossing stays quick. No water or drowning rules.
- `builtin-frontier-bamboo-imperial-tomb.json` — **Imperial Tomb Bamboo Grove** (62).
  **48 × 34 squares (240 × 170 feet)**: a walled imperial tomb complex in a dense bamboo grove. The
  tomb's red walls run from the south-west to the north-east start clearings with a north and a
  south gate and inner chambers; jade steles line the spirit paths. Team starts sit in the two groves,
  far apart across the map. The grove, the tomb walls and central plaza give more than one route and
  several chokepoints. Jade steles and mossy slab statues give +2 AC cover; tomb walls block sight and
  movement; the dense bamboo (`bamboo thicket`) blocks sight and costs double movement. No hidden depth
  rules; the offerings are decoration.
- `builtin-frontier-frozen-fishing-lake.json` — **Frozen Fishing Lake** (63).
  **44 × 30 squares (220 × 150 feet)**: a frozen lake between two pine camps. Frozen ice is quick to
  cross; the north-west and south-east start corners sit behind pine groves and huts on snowy banks,
  a rocky central islet between them carrying dead trees and a plank bridge over the ice. The open
  centre is contested by ranged, flyers and melee alike. Boulders, ice shards and snowdrifts give +2 AC
  cover; pine trunks and huts block sight, trunks and low fences block movement; thin-ice floes and
  open water (`mundane ice`, plus painted open water) cost double movement, while frozen ice, the
  plank bridge and boardwalks stay quick. No cold, falling or drowning rules.

`tests/test_maps3_new_arenas.py` checks these four maps (alongside the realm
arenas below): normalization, cached raster cells, material validation,
battlefield conversion, connected legal starts with no start reaching an enemy
start in more than 24 squares, journaled AI fights and cold reload, twelve-person
table turns, and ordinary table attacks destroying a hall wall and door before
moving into the breach. Browser visual inspection must be run by the lead
outside the sandbox.

## MAPS3 arenas (owner 2026-10-13: starting locations further apart, bigger areas,
interesting layouts)

These four arenas use `builtin-realm-` ids and picker orders 50-53, after every
other shipped map. Both camps start at least 25 squares (125 feet) apart by
movement path, each in its own sheltered start area: no square in one team's
start has line of sight to any square in the other team's start. Several
separate routes connect the two sides (an open route is never the only way
across), each map mixes chokepoints with open ground, and each has at least
one terrain feature that changes movement cost, using only existing
`combat/rules/terrain.json` entries and tabletop materials. They use the
existing procedural top-down art (biome trees, floor blending, wall styles);
no external art is required.

- `builtin-realm-sunken-marsh.json` — **Sunken Marsh** (50).
  **48 × 32 squares (240 × 160 feet)**: a flooded swamp split by a winding
  channel, with a stilt-house compound sheltering each camp. Each compound has
  a north and a south doorway onto the shore paths, instead of a door facing
  the enemy. Open shallow water crosses the whole channel and costs double
  movement to wade across; three wooden boardwalks cross it at no extra cost.
  Four shallow ponds on the shores also cost double. Root clumps give cover
  (+2 AC). The channel, ponds and boardwalks are `features` (below).
- `builtin-realm-market-quarter.json` — **Market Quarter** (51).
  **52 × 34 squares (260 × 170 feet)**: imperial city streets around an open
  market square. Brick building blocks are solid walls; each block has a
  one-square service alley cutting straight through it, besides the open
  avenues around it and the square itself, so there are several ways across.
  Market-stall rows and the plaza well give cover (+2 AC) without blocking
  movement. A collapsed stall row is difficult terrain, costing double
  movement. Both camps start in a walled courtyard with a north and a south
  gate onto the side streets.
- `builtin-realm-waterfall-gorge.json` — **Waterfall Gorge** (52).
  **50 × 36 squares (250 × 180 feet)**: a mountain gorge below a hidden
  waterfall. Cliff rims and boulders block sight and movement, narrowing
  travel to the dry ledges above and below a deep plunge pool. The pool costs
  double movement to wade; a stone-and-plank bridge crosses it dry down the
  middle, and the dry ledges give two more ways around. Low boulders give
  cover (+2 AC); drifting spray mist lightly obscures everyone near the pool
  for the whole fight, with no automatic hiding or altitude rule.
- `builtin-realm-maple-shrine.json` — **Maple Shrine** (53).
  **48 × 36 squares (240 × 180 feet)**: an autumn maple forest climbing to a
  hillside shrine. Maple trunks block sight and movement exactly like a wall
  square; both camps start in a clearing ringed by trees, with a north and a
  south gap onto the woodland paths instead of a straight line at the enemy.
  Root-tangled drifts of fallen leaves cost double movement. A stone stairway
  (scenery only, no climbing rule) leads up to the shrine platform, where
  stone pillars block like tree trunks and lanterns and offering tables give
  cover (+2 AC) around the clearest ground on the map.

`tests/test_maps3_new_arenas.py` checks this data-driven, across every shipped
arena where the assertion applies: normalization and cached raster cells,
material and terrain validation, battlefield conversion, that every start can
path to every enemy start at 25 squares or more (the four maps above instead
cap that reach at 24 squares), that no start has line of sight to an enemy
start, a journaled AI fight and cold reload on each new map, and a
build/AI-step timing comparison against Mountain Pass.
