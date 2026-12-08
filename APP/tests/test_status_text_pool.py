"""Owner-pool catalogue and observed status checks."""
import copy
import json
import os
import zipfile
import pytest
from combat.condition_text import all_conditions
from combat.factory_compiler import compile_character
from combat.gate5_service import CombatService, FACTORY_ACTOR_PREFIX
from combat.status_text import describe
from combat.tabletop_service import TabletopService
from tests.factory_character_support import SHEET
from tests.test_prefight import SHEET as MELD_SHEET
from tests.character_pool_support import pool_archives
from tests.status_text_support import ROOT, _install, _rows, assert_specific_status


def _pool_sheets():
    paths = pool_archives()
    sheets = []
    for path in paths:
        with zipfile.ZipFile(path) as archive:
            sheets.append(json.loads(archive.read("Tianxia_Owner_Character_Sheet_v1.json")))
    # Compilable sheet fixtures in addition to the owner pool. They exercise
    # baseline combat and the ritual/concentration status path missing in AI picks.
    sheets.extend([copy.deepcopy(SHEET), copy.deepcopy(MELD_SHEET)])
    for path in sorted((ROOT / "tests/fixtures").rglob("*.json")):
        document = json.loads(path.read_text())
        if isinstance(document, dict) and document.get("schema") == SHEET.get("schema") and document.get("identity"):
            sheets.append(document)
    return sheets


# Cut (owner 12-08): read the private owner pool (pool_archives); cannot run off-host.


# Cut (owner 12-08): read the private owner pool (pool_archives), which exists only on the host.
