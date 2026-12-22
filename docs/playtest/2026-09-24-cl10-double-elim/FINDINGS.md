# CL10 playtest batch, 2026-09-24: findings

Four CL10 characters: Jiang Xi and Wen Xue (seeded, no AI, Spirit Awakening), Lingfeng Ironclad (local AI, Body Refining), and Lianhui of the Tidal Veil (local AI, Qi Cultivation). They fought a double elimination (bracket seed `CL10-DE-20260924`, best of 3, Pillar Arena). Tools: `../2026-09-24-cl5-double-elim/tools/`.

| Run | Champion | Runner-up | Fights at the round limit |
|---|---|---|---|
| `run1-before-cl-dice` | Wen Xue (seeded) | Lianhui of the Tidal Veil (local AI) | 5 of 18 |
| `run2-after-b8a0e85` | Wen Xue (seeded) | Lianhui of the Tidal Veil (local AI) | 0 of 13 |

## Bugs found and fixed

| # | Found by | Problem | Fix |
|---|---|---|---|
| 1 | Jiang Xi dealt 4.5 damage per fight | CL-scaled damage was untyped. Mind Spike's damage is a CL table ("the listed dice"): 1d8 / 2d8 / 3d8 / 4d8 plus WIS. Only the modifier landed, and the AI valued the ability at 0. The same held for 47 abilities with a CL table or "increases by XdY at CL ..." | b8a0e85: the parser reads both forms and the authority attaches `dice_by_cl`; combat rolls the row for the character's CL. 27 mechanics fixed. Jiang Xi now deals 30.5 per fight |
| 2 | Lingfeng Ironclad: 1,405 GM calls in 11 fights | Every untyped line of every ability produced its own GM call on each use | b8a0e85: one GM call per ability use (about 23 per fight now) |
| 3 | Local-AI build Lingfeng Ashblade stopped at CANONICAL_CREATOR_GRANT_PLAN_INVALID | The constructed-training menu offered Borrowed Furnace Method (requires Qi Cultivation or Spirit Awakening) to a character on neither Path. The walk's gate list dropped Path prerequisites for all 13 such talents | c727514: Path predicates are gated in every walk menu |

## Open

- About 20 abilities print a CL dice table but have no damage or healing typed at all (e.g. Destructive Blast has only GM notes). They need typing before combat can use them.
- Wen Xue (Spirit Awakening, AC 9) won both runs on damage (80 per fight, mostly Dawn-Cleansing Wave). Both Spirit Awakening builds here predate the DEX-second fix (d4a6f2a), so they have AC 9 and 11.
- Body Refining (Lingfeng Ironclad: 133 HP, AC 20) is very hard to kill but deals about 52 per fight; it drew 5 fights before the fix and none after.
- The local AI names characters "Lingfeng" often (Lingfeng Mirrorblade, Ironclad, Ashblade).
