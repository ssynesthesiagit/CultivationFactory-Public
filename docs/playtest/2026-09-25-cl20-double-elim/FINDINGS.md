# CL20 playtest batch, 2026-09-25: findings

Four CL20 characters: Ye Yi (seeded, Spirit Awakening), Ning Kai (seeded, Body Refining), Lingyue Frostveil and Lingfeng Frostblade (both local AI, Qi Cultivation). Double elimination, bracket seed `CL20-DE-20260925`, best of 3, Pillar Arena, local Dao AI. Tools: `../2026-09-24-cl5-double-elim/tools/`.

**Champion: Lingyue Frostveil** (local AI). Runner-up: Lingfeng Frostblade (local AI). 3rd: Ye Yi. 4th: Ning Kai. No fight hit the round limit; fights lasted 2–4 rounds, with about 165 damage per fight against 143–231 HP.

## Bug found and fixed

| Found by | Problem | Fix |
|---|---|---|
| Seeded build Ning Kai (QB-C15BAA) stopped at CG1_STAGE2_INVALID | At the CL8 Insight milestone the walk took Brush-Armed Guard, which requires Brushstroke Shield. That talent came from constructed training at CL8, which Stage 2 orders after the milestone. The walk already treated ordinary Talents this way but counted same-CL training. Body Refining's CL8 milestone then failed too, as a knock-on | 62effbe: the Insight menu counts training only from earlier CLs. The same seed rebuilt cleanly (same character) |

## Observations

- Qi Cultivation won both top places by opening with Heaven-Splitting Gale, an area attack the AI aims at squares that catch the enemy. High-level fights are alpha strikes.
- Body Refining (Ning Kai: 231 HP, AC 23) has the most staying power but the least damage (117 per fight), and finished last. At CL5 Body Refining dominated.
- Builders: the local AI's two took 1st and 2nd; the seeded two took 3rd and 4th.
- GM calls: about 2–15 per fight after b8a0e85.
