# Artwork provenance

No raster artwork is included. The audited source head contains five PNG files,
not six:

- `APP/static/combat_visuals/heavenly_arena_r1.png`
- `APP/static/combat_visuals/an_eui_r1.png`
- `APP/static/combat_visuals/lee_jia_r1.png`
- `APP/static/combat_visuals/ling_qi_r1.png`
- `APP/static/combat_visuals/bai_meizhen_r1.png`

Repository documentation describes the map as supplied/legacy and does not
identify a creator, commission, generation record, license, or public-use grant.
All five are therefore excluded as rights-uncertain. The checked-in manifest
deliberately contains no raster rows and declares the CSS-grid/initials
fallback. No neutral replacement image was created.

SOL219 adds original procedural SVG roof drawing code in
`APP/static/tabletop/roof-art.js`, authored for the owner's roof feature request.
The tiled pattern, hip/ridge geometry, eaves and shadow are constructed from
mathematical primitives; no reference image, downloaded asset, raster artwork
or third-party vector was used. The existing CSS-grid/initials fallback remains.
