"""The Story: one persistent world, played as a mortal or cultivator with an AI game master.

The game is the memory. Every person, place, item, promise and event is a record in one SQLite file (``world.py``); the
game master model holds nothing between turns. Each turn ``gm.py`` rebuilds what it needs to know from the records,
lets it write a short passage, and saves the record lines that came with it. Dice, wounds, coin and time are the game's
(``mortal.py``).
"""
