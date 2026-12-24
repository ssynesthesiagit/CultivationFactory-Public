"""What every fight process shares: the program and its rule files, loaded once.

``multiprocessing``'s fork server imports this module when the game starts and copies itself for each fight, so a
fight opens with everything already in memory. The provider keys stay with the web process (see ``fight_channel``).
"""
import gc
import importlib
import os
from pathlib import Path
import pkgutil

import app.main  # noqa: F401 - a copy also visits the web process's main module
import app.fight_worker  # noqa: F401
from app.fight_channel import PROVIDER_KEYS
from canonical_catalog import CanonicalCatalogAuthorityService
from canonical_catalog.service import talent_aspect_ids
from character_creation import feature_choices
import combat
from combat.action_variants import special_ids
from combat.area_knowledge import bind_origin_permissions
from combat.area_recipient_rules import martial_catalogue
from combat.condition_text import condition_table
from combat.history_text import history_name
from combat.option_text import setting_display
from combat.status_text import printed_rules
from combat.table_levelup import source
from combat.typed_numbers import authority_mechanics
from factory_authoring import aspect_dao
from non_aspect_authority import NonAspectAuthorityService
from non_aspect_authority.subpath_excerpts import BIBLE_ROOT, bible_index

for _name in PROVIDER_KEYS:
    os.environ.pop(_name, None)
for _module in pkgutil.iter_modules(combat.__path__):
    importlib.import_module(f"combat.{_module.name}")  # most are first needed deep inside a turn or a picture of the table
ROOT = Path(__file__).resolve().parents[1]
NonAspectAuthorityService(root_dir=ROOT)  # the paths, backgrounds and Aspect catalogue
CanonicalCatalogAuthorityService(ROOT).aspect_display_names(())  # every Aspect and talent
bible_index(BIBLE_ROOT), talent_aspect_ids(), feature_choices.contracts(), source(), aspect_dao.authority()  # what a computer fighter's Dao is read from
condition_table()  # the combat rules and their printed words
special_ids()  # which abilities are Special Attacks
authority_mechanics(), printed_rules(), martial_catalogue()  # what every fighter is put together from
setting_display({})  # the words on its buttons
bind_origin_permissions(ROOT), history_name("a.name", {})  # and what the log of a fight reads
gc.collect()
gc.freeze()  # the garbage collector never walks, and so never copies, the shared part
