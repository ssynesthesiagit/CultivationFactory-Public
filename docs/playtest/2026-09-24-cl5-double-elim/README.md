# CL5 playtest batch, 2026-09-24

- `FINDINGS.md`: every bug and balance finding from building and fighting these 16 characters, with fixes and open items.
- `run1-before-stalemate-fix/` and `run2-after-85278c7/`: the same bracket before and after the stalemate fix. Each has `bracket.md` (bracket, standings, per-builder comparison), `fighters.csv` (one row per character; opens in a spreadsheet) and `results.json` (every fight: winner, rounds, HP, damage, actions used, GM calls).
- `roster16.json`: the 16 project IDs, with builder and seed.
- `tools/`: the scripts that ran the fights, in-process on copies of the installed characters: `tournament.py` (round robin) and `tournament_de.py` (double elimination).
  Run with `.venv/bin/python tools/tournament_de.py <out_dir> roster16.json <bracket_seed> <workers>`.
