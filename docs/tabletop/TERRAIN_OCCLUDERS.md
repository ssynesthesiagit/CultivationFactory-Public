# Terrain sight geometry

Map walls, trees and painted material rows may set `occluder` to `cell` or
`centerline`. A centre-line cell has a horizontal and a vertical segment through
its centre, each reaching both edges. Segment tips block sight and join adjacent
crosses. A ray can pass through a corner without crossing either segment.
Ordinary solid walls default to whole cells; trees and whole bamboo stands
default to crosses. Explicit map values override those defaults. Tree movement
blocking, bamboo difficult terrain/light obscurement, cover and dynamic
smoke/darkness rules are unchanged. Isolated painted bamboo squares retain their
existing light obscurement; only whole stands produce sight barriers.

Saving a painted map preserves the winning sight mode on each square, grouping
only rows with the same material and mode. Separate stands can therefore use
opposite modes; later painting changes only the squares it paints, and an empty
row cannot change an existing stand.

`to_battlefield` seals the modes into terrain regions. Overlapping full walls
win over crosses. Region `height_ft`/`base_altitude_ft` describe integer vertical
spans with an exclusive top; the server tests altitude at each actual crossing.
No runtime ability IDs or engine patches participate in this geometry.

New fights with crosses record `terrain_occlusion_policy: cross-v1` in the
existing hashed `MATCH_CREATED` event. Other maps add no genesis metadata.
Unstamped historical fights always use `cell-v1`. Gate 3/4 restoration binds that
policy before queries, and compatibility continuations record the inherited
policy in `SAVED_FIGHT_CONTINUED`. Original histories and map documents are
never rewritten. Invalid recorded policies fail explicitly.

The tabletop reads its fight's bound policy and regions, rather than applying
current editor defaults. The fog polygon casts from those crosses, exposing
their near side and terrain art while keeping the far-side shadow. A viewer's
own cross is omitted, matching the server's visible endpoint rule. Perceived
creatures remain server-authoritative. The map editor uses the same defaults.
Dynamic obscuring walls and destructible objects still use full barriers;
merged cloud drawing is unchanged.

Ground hover cards read that same bound geometry. Crosses describe centre-line
blocking, the visible near side and corner gaps; predecessor whole-cell fights
retain their whole-square descriptions. Movement costs and the material's
terrain effects appear alongside the geometry in both the table and editor.

Browser verification is opt-in: outside the sandbox, set `SOL154_BROWSER_URL`
to an isolated bamboo fight's tabletop URL and run
`tests/test_sol154_browser.py` with a disk-backed pytest basetemp. This uses
`/usr/bin/chromium` with `--no-sandbox`. Review the screenshot for visible bamboo
on the near side and continuous shadows beyond it; automated geometry tests do
not establish visual acceptance of the owner's screenshot.
