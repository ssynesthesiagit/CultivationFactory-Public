"""Fight setup copies only what it changes (SETUPA1, step A1 of the setup speed plan).

Fight setup used to deep-copy whole owner sheets and compiled bundles to change one or two
keys, and the compile_action providers deep-copied every action's parameters before checking
that the action was theirs. These checks give the setup read-only inputs, so changing a shared
sheet, bundle or action in place raises, and they count the containers copy.deepcopy touches
(recursion included) for the setup sites that main 29c2f27dc4 keeps on APP. The treasure armour,
Ryujin and Life seal sites moved to reference/addons with their add-ons and are not counted here.
"""
from __future__ import annotations

import copy
import json
import sys
import threading
import zipfile
from collections import Counter
from pathlib import Path

from combat import table_advance
from combat.ext import item_cultivation
from combat import ability_checks
from combat import alternative_payments
from combat.gate5_service import FACTORY_ACTOR_PREFIX, CombatService
from tests.setup_copy_support import SHEET, _read_only

ROOT = Path(__file__).resolve().parents[1]
OWNER = "Tianxia_Owner_Character_Sheet_v1.json"

# (module file stem, function) of the setup sites that copy sheets, bundles or parameters on APP.
SITES = {
    ("source_acquisition", "load_into"), ("table_advance", "memorized"), ("factory_compiler", "compiled_skill_sheet"),
    ("item_cultivation", "seal_properties"), ("escape_checks", "seal_escape_choices"),
    ("option_payments", "option_payment"),
}


class _DeepcopyCounter:
    """copy.deepcopy work, recursion included, keyed by the function that started each top-level copy.

    The recursion has to be counted here or the bound means nothing: CPython's dispatch table
    (`copy._deepcopy_dispatch`) calls the `deepcopy` it captured when the module was imported, so
    a patched `copy.deepcopy` only ever sees the outermost call of a copy. Counting just those made
    one whole sheet cost 1 and "all sites together spend less than one sheet" read as "the setup
    makes no copies at all" (SETUPA1F2). Each nested dict, list and tuple is counted instead, so one
    sheet costs the containers it holds and a whole-sheet copy is dear to every site that makes one.
    """

    def __init__(self, monkeypatch):
        self.calls: Counter = Counter()
        local = threading.local()
        original = copy.deepcopy

        def entered():
            local.depth = getattr(local, "depth", 0) + 1
            self.calls[local.owner] += 1

        def counted(value, memo=None):
            if getattr(local, "depth", 0) == 0:
                code = sys._getframe(1).f_code
                local.owner = (Path(code.co_filename).stem, code.co_name)
            entered()
            try:
                return original(value, memo)
            finally:
                local.depth -= 1

        def recursed(copier):
            """One nested container: the dispatch table's own copier, counted for the caller's site."""
            def counted_container(value, memo):
                entered()
                try:
                    return copier(value, memo)
                finally:
                    local.depth -= 1
            return counted_container

        table = dict(copy._deepcopy_dispatch)
        monkeypatch.setattr(copy, "_deepcopy_dispatch", {
            **table, **{cls: recursed(copier) for cls, copier in table.items()
                        if copier.__name__ != "_deepcopy_atomic"}})
        monkeypatch.setattr(copy, "deepcopy", counted)
        # Modules that bound `from copy import deepcopy` at import time.
        for name, module in list(sys.modules.items()):
            if module is not None and name.split(".")[0] in {"combat", "factory_authoring", "character_creation"} \
                    and vars(module).get("deepcopy") is original:
                monkeypatch.setattr(module, "deepcopy", counted)

    def by_sites(self) -> dict:
        return {site: self.calls[site] for site in SITES if self.calls[site]}

    def cost(self, value) -> int:
        before = sum(self.calls.values())
        copy.deepcopy(value)
        return sum(self.calls.values()) - before


class _Action:
    """The ActionDefinition members the compile_action providers read, and the copy they return."""

    def __init__(self, **fields):
        self.__dict__.update({"range_ft": 5, "owner_id": "actor:test", "costs": (), **fields})

    def model_copy(self, *, update):
        return _Action(**{**self.__dict__, **update})


def _install(userdata: Path, project_id: str) -> None:
    folder = userdata / "portable_characters" / project_id
    folder.mkdir(parents=True)
    with zipfile.ZipFile(folder / "current.zip", "w") as archive:
        archive.writestr(OWNER, json.dumps(SHEET))


def test_factory_setup_copies_no_whole_sheet_and_changes_no_input(tmp_path, monkeypatch):
    for project_id in ("left", "right"):
        _install(tmp_path, project_id)
    installed = CombatService._factory_installed_sheet
    monkeypatch.setattr(CombatService, "_factory_installed_sheet",
                        lambda self, project_id, **kwargs: _read_only(installed(self, project_id, **kwargs)))
    service = CombatService(ROOT, tmp_path)
    counter = _DeepcopyCounter(monkeypatch)
    view = service.create_factory_match(project_ids=["left"], opponent_actor_ids=[FACTORY_ACTOR_PREFIX + "right"],
                                        match_seed="SETUPA1-NO-DEEPCOPY")
    fighters = {actor["entity_id"] for actor in view["state"]["actors"]}
    assert {FACTORY_ACTOR_PREFIX + "left", FACTORY_ACTOR_PREFIX + "right"} <= fighters
    spent = counter.by_sites()
    one_sheet = counter.cost(SHEET)
    # Bound: all surviving sites together spend less than ONE deep copy of the C1A owner sheet for the whole duel.
    # Copies are counted per container, recursion included (see _DeepcopyCounter); one_sheet is every dict, list and
    # tuple the sheet holds, so the bound scales with the sheet. A whole-sheet copy per fighter or per admission
    # overlay costs at least one_sheet each, so it fails here.
    assert sum(spent.values()) < one_sheet, spent


def test_manual_talents_and_item_seals_copy_only_what_they_change(monkeypatch):
    counter = _DeepcopyCounter(monkeypatch)
    sheet = _read_only({
        "identity": {"cultivation_level": 3},
        "spheres_and_talents": {"learned_talent_record_ids": ["t.a"], "sphere_record_ids": ["s"]},
        "training_sources": [{"contents": {
            "manual_collection": {"content_record_bindings": [{"record_id": "t.a"}, {"record_id": "t.b"}, {"record_id": "t.c"}]},
            "recorded_art_details": [{"minimum_cl": 1}, {"minimum_cl": 2}, {"minimum_cl": 9}]}}],
    })
    known = table_advance.memorized(sheet)
    assert known["spheres_and_talents"]["learned_talent_record_ids"] == ["t.a", "t.b"]
    assert known["spheres_and_talents"]["sphere_record_ids"] == ["s"]
    assert known["memorized_from_manuals"] == ["t.b"]
    assert known["training_sources"] is sheet["training_sources"]

    bundle = _read_only({"carrying": {"items": [{"key": "treasure_weapon", "name": "Jade Sword"}, {"key": "dao"}]},
                         "action_catalog": [{"action_id": "a"}]})
    assert item_cultivation.seal_properties(bundle, {"kit": {}, "owner_items": []}) is None
    sealed = item_cultivation.seal_properties(bundle, {"owner_items": [], "kit": {"resolved_treasure_weapon": {
        "refinement_bonus": 1, "enchantments": [{"enchantment_id": "keen", "name": "Keen"}]}}})
    assert sealed["carrying"]["items"][0]["cultivated_properties"] == [
        {"key": "refinement", "name": "Refinement (+1 to attack and damage rolls)", "bonus": 1},
        {"key": "keen", "name": "Keen"}]
    assert sealed["carrying"]["items"][1] is bundle["carrying"]["items"][1]
    assert sealed["action_catalog"] is bundle["action_catalog"]
    # table_advance.memorized and item_cultivation.seal_properties copy nothing with copy.deepcopy.
    assert counter.by_sites() == {}


def test_compile_action_providers_copy_only_their_own_rows(monkeypatch):
    owner = _read_only({"ability_scores_and_statistics": {"abilities": [], "skills": []}})
    counter = _DeepcopyCounter(monkeypatch)
    plain = _Action(parameters=_read_only({"typed": {"source": "other", "effects": [{"type": "damage"}]}}))
    assert ability_checks.seal_escape_choices(plain, {"owner_sheet": owner, "mods": {}}) is plain
    assert alternative_payments.option_payment(plain, {}) is None
    # main 355fea8c84: the escape and option plug-ins are the ones that copied before checking the action was theirs.
    assert counter.by_sites() == {}

    params = _read_only({"typed": {"effects": [{"type": "escape_grapple"}]}, "basic": True})
    escape = ability_checks.seal_escape_choices(_Action(parameters=params),
                                               {"owner_sheet": owner, "mods": {"STR": 4, "DEX": 2}})
    assert escape.parameters["typed"]["escape_check_choices"] == {"STR": {"skill": "Athletics", "bonus": 4},
                                                                  "DEX": {"skill": "Acrobatics", "bonus": 2}}
    assert escape.parameters["typed"]["effects"] is params["typed"]["effects"] and escape.parameters["basic"] is True

    price = {"type": "spend_resource", "applies_to": "self", "resource_id": "resource:core.qi", "flat": 2}
    params = _read_only({"typed": {"option_of": "x", "effects": [price, {"type": "heal"}]}})
    paid = alternative_payments.option_payment(_Action(parameters=params, costs=(("resource:core.stamina", 1),)), {})
    assert paid.costs == (("resource:core.stamina", 1), ("resource:core.qi", 2))
    assert paid.parameters["typed"]["effects"] == [{"type": "heal"}]
