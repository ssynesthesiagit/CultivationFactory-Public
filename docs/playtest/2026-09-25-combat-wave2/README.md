# Combat wave 2 reruns (2026-09-25)

These reruns use the same rosters and bracket seeds as the earlier runs (`../2026-09-24-cl5-double-elim`, `../2026-09-25-cl20-double-elim`), on combat code e25e233:
- Extra Attack, Body Tempering, Guard-Cutting Parry and Conductive Strike are automated.
- Forged Techniques compile as actions.
- Destructive Blast and Stomping Step have checked typings.

The tool is `tournament_de.py` in `../2026-09-24-cl5-double-elim/tools/`: best of 3, sides alternate, Pillar Arena, local Dao AI.

## CL20 (`cl20/`)

| Fighter | Before: place, dmg/round | Now: place, dmg/round |
|---|---|---|
| Ning Kai (Body Refining, 4 attacks now) | 3rd, 31.6 | **1st (6-0 in fights)**, 38.6 |
| Lingfeng Frostblade | 1st, 54.2 | 2nd, 51.6 |
| Lingyue Frostveil | 2nd, 57.5 | 3rd, 55.9 (uses the bonus-action Forged cone 9×) |
| Ye Yi | 4th, 41.9 | 4th, 41.1 |

Fights still end in rounds 2–5. The biggest hitters are already fully typed (Heaven-Splitting Gale and World-Nerve Judgment, 8d8 for 3 CP).

## CL5 (`cl5/`)

- **Champion: Tang Zhenfeng** (seeded, Body Refining); runner-up Lian Feng. Before, Lian Feng won and Tang was runner-up.
- Fights at the round limit dropped from 12 of 76 to 9 of 74.
- Damage per fighter-round went from 2.9 to 4.0. That is still low; most turns deal no damage.
- The Body Refining mirror stalls: two of the five grand-final fights reached the 21-round limit.
- Su Daohui used Stomping Step (Dash) 172 times, and six of his fights were draws. He moves a lot but rarely lands hits. Look at this next.
- Destructive Blast was used 11 times by Lianhui of the Tidal Scroll.

## Grand finals are in the live Factory

The Combat tab's "Saved fights" list has the grand-final fights with their bracket seeds, ready to watch with Run Auto or One Turn. They should replay as they did in the bracket (the characters have no given items).

## Not automated yet

- Immortal Arts. Their factors (temporary_hp_fortification, speed_reduction, detect_presence) are untyped.
- Reaction Forged Techniques.
- Wrap the Head / Return the Edge counters (need Edge Momentum).
- Saber-Line Pressure.
- The Conductive condition.
