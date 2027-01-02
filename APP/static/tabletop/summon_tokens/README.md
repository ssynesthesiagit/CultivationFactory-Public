# Summon token art

The pictures the table draws for summoned creatures and companions, one folder per creature kind, matching
the kind keys in `APP/combat/rules/summons.json` (the folder name is the last part of a summon group, so
`corpse_servant`, `beast0.wolf` and `mount.warhorse` all use `wolf` and `warhorse`).

## Where a token comes from

`TabletopService._summon_token_pool` (`APP/combat/tabletop_service.py`) looks in three places, in order:

1. **The owner's own art** — `<data>/tabletop_tokens/summons/<kind>/`. Anything the owner drops in here wins,
   and keeps winning, so hand-added art is never overwritten.
2. **These pictures** — the pool that ships with the program, so a fresh install has a face for every kind.
3. **`generic/`** — one plain hooded spirit used for any kind with no art of its own, so a summon is never
   left as bare initials.

Which creature gets which face is decided by hashing its id, so the same creature keeps the same face for
the whole fight and different creatures of the same kind differ.

## Style

One square picture per kind, the subject seen from above and filling the circle, dark vignetted
background, no frame and no text. The table masks the picture with a round token
(`border-radius: 50%` in `APP/static/tabletop/tabletop.css`), so the pictures are cut square with the
subject centred and sized at 256 px — the token face is drawn at 64 px, so this is comfortably above
what is displayed.

## Provenance

These pictures were generated for this repository on 2026-10-03 from written descriptions of each creature's
own rules text, using the text-to-image tool available in the agent runtime, and cropped here. They are
original to this project and carry no third-party rights. They are **new art for kinds that previously had
none**: 15 of the 30 kinds in `summons.json`, the Lesser Corpse Servant among them, had no
picture at all.

The pictures for `dream_beast`, `firebird_avatar`, `flying_sword`, `formation_flying_sword`, `lava_beast`, `magma_wyrm`,
`minor_vessel`, `paper_clone`, `raised_pane`, `shadow_twin`, `sword_soul`, `water_clone` and `wax_attendant` were generated the
same way on 2026-12-22, and the one for `puppet_vessel` on 2026-12-23.

The other 27 kinds added on 2026-12-23 (from `ancestral_legion` to `unquiet_echo`) were generated the same way that day.

The picture for `the_tall_one` is three copies of the one for `puppet_vessel`, standing on each other.

The pictures for `paper_crane`, `paper_fox`, `paper_hound` and `paper_turtle` were generated on 2026-12-26 from written descriptions with a
picture program that runs on this computer, and cropped here.
