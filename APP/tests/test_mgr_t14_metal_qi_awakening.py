"""Metal Qi Awakening (METAL_BASE_METAL_QI_AWAKENING), the Metal sphere's automatic base row, keeps its
three printed clauses honest: the automatic grant a table-gained Sphere hands out, the medium permission
that makes Metal talents usable, and the explicit non-grants.

Native producers and receipts only: TabletopService.add_advancement persisted through ButtonStore, the
CombatService owner-sheet path through combat/table_advance.py, compilation and _sorted_skipped in
combat/factory_compiler.py, the sheet's own features read-out in combat/tabletop_service.py, and the
definition label from combat/rules/feature_status.d/metal_qi_awakening.json. No browser, no model, no GPU.
"""
import copy
import hashlib
import json
import zipfile

import pytest

from canonical_catalog.service import CanonicalCatalogAuthorityService
from combat.factory_compiler import compile_character, feature_status
from combat.gate5_service import CombatService, FACTORY_ACTOR_PREFIX
from combat.tabletop_service import TabletopService
from tests.h1_support import ROOT, mechanics, sheet

ID = "METAL_BASE_METAL_QI_AWAKENING"
NAME = "Metal Qi Awakening"
METAL = "tianxia.sphere.metal"
QI = "tianxia.path.qi_cultivation"
# ButtonStore ids must look like a finished character's (hex), so the table accepts them.
PLAYER, BYSTANDER = "a1140001", "a1140002"
P, O = FACTORY_ACTOR_PREFIX + PLAYER, FACTORY_ACTOR_PREFIX + BYSTANDER
MEDIUM_LINE = "mineral dust, ore-bearing ground"
RULES_SHA = "23e1d9c1bd002b115562d9c8666c14346c5c79580cbd80390e6a784e61f1fa44"


@pytest.fixture(scope="module")
def catalog():
    return CanonicalCatalogAuthorityService(ROOT)


def _install(tmp_path):
    """Two finished characters on disk; neither owns a Sphere yet."""
    for project, name in ((PLAYER, "Awakened"), (BYSTANDER, "Bystander")):
        doc = sheet([], cl=5, name=name)
        doc["identity"]["display_name"] = name
        doc["identity"]["path_ids"] = [QI]
        doc["path_and_subpath"] = {"path_record_id": QI, "path_record_ids": [QI]}
        doc["equipment"] = [{"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon.jian", "quantity": 1}]}}]
        if project == PLAYER:
            doc["equipment"] = []  # use the body, with no supplied metal medium
        folder = tmp_path / "portable_characters" / project
        folder.mkdir(parents=True)
        with zipfile.ZipFile(folder / "current.zip", "w") as archive:
            archive.writestr("Tianxia_Owner_Character_Sheet_v1.json", json.dumps(doc))


def _table(tmp_path, catalog):
    _install(tmp_path)
    combat = CombatService(ROOT, tmp_path)
    table = TabletopService(combat, tmp_path)
    table.canonical_catalog = catalog
    return combat, table


def _field(row, key):
    return row.get(key) if isinstance(row, dict) else getattr(row, key)


def test_the_awakening_adds_no_button_pool_or_engine_row_and_keeps_both_printed_lines(tmp_path, catalog):
    """Clause 3 (non-grants): removing the row from the same owner's automatic list changes nothing it
    compiles to -- no new button, pool or runtime row, nothing whose name smells of proficiency, Blacksmith
    tools, crafting or control over metal -- while both printed clauses stay on the record, word for word,
    under the exact rules text the lane's controlling hash names."""
    combat, table = _table(tmp_path, catalog)
    table.add_advancement(PLAYER, "sphere", METAL)
    owner = combat._factory_owner_sheet(PLAYER)
    full = compile_character(owner, actor_id=P)
    control = copy.deepcopy(owner)
    control["spheres_and_talents"]["automatic_sphere_component_record_ids"] = [
        key for key in control["spheres_and_talents"]["automatic_sphere_component_record_ids"] if key != ID]
    bare = compile_character(control, actor_id=P)

    def buttons(bundle):
        rows = bundle["action_catalog"].values() if isinstance(bundle["action_catalog"], dict) else bundle["action_catalog"]
        return sorted(str(_field(row, "display_name")) for row in rows)

    def pools(bundle):
        rows = bundle["actor_template"].get("resources") or []
        return sorted(str(_field(row, "resource_id")) for row in rows)

    assert buttons(full) == buttons(bare)  # the row itself adds no button at all
    forbidden = ("proficien", "blacksmith", "craft", "control over", "forging")
    assert not [name for name in buttons(full) if any(word in name.lower() for word in forbidden)]
    assert pools(full) == pools(bare)  # and no new resource pool
    # nothing claims it as a runtime row: no plugin passives, reactions or applied modifiers
    for key in ("typed_passives", "typed_reactions", "modifiers"):
        assert ID not in [_field(row, "feature_id") or _field(row, "id") for row in full.get(key) or []]
        assert NAME not in [_field(row, "name") for row in full.get(key) or []]

    printed = mechanics()[ID]
    assert hashlib.sha256(json.dumps(printed["riders"], ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest() == (
        "5592cf2ff99242a82a8dec804aa2ae947ffac39de16d4e0a26ff4d8077a367d2")
    rules = json.loads((ROOT / "authority/typed_mechanics/rules_text.json").read_bytes())[ID]
    assert hashlib.sha256(rules.encode("utf-8")).hexdigest() == RULES_SHA  # the lane's controlling record
    why = feature_status()[ID]["why"]
    assert "a touched metal object" in why
    assert "a touched object" not in why
    assert MEDIUM_LINE in why and "no weapon proficiency" in why \
        and "Blacksmith tools" in why and "permanent item crafting" in why and "broad control" in why


