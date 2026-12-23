"""What every fight process shares: the program and its rule files, loaded once.

``multiprocessing``'s fork server imports this module when the game starts and copies itself for each fight, so a
fight opens with everything already in memory. The provider keys stay with the web process (see ``fight_channel``).
"""
import gc
import os
from pathlib import Path

import app.main  # noqa: F401 - a copy also visits the web process's main module
import app.fight_worker  # noqa: F401
from app.fight_channel import PROVIDER_KEYS
from combat.action_variants import special_ids
from combat.condition_text import condition_table
from non_aspect_authority import NonAspectAuthorityService

for _name in PROVIDER_KEYS:
    os.environ.pop(_name, None)
NonAspectAuthorityService(root_dir=Path(__file__).resolve().parents[1])  # the paths, backgrounds and Aspect catalogue
condition_table()  # the combat rules and their printed words
special_ids()  # which abilities are Special Attacks
gc.collect()
gc.freeze()  # the garbage collector never walks, and so never copies, the shared part
