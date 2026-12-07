"""Fight setup copies only what it changes (SETUPA1, step A1 of the setup speed plan).

Fight setup used to deep-copy whole owner sheets and compiled bundles to change one
or two keys, and four compile_action plug-ins deep-copied every action's parameters
before checking that the action was theirs. These checks give the setup read-only
inputs, so changing a shared sheet, bundle or action in place raises, and they count
the containers copy.deepcopy touches (recursion included) for the nine setup sites.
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
from combat.ext import escape_checks, item_cultivation, life_treatment, option_payments, ryujin, treasure_armor
from combat.gate5_service import FACTORY_ACTOR_PREFIX, CombatService

from tests.test_factory_combat_compiler import SHEET

ROOT = Path(__file__).resolve().parents[1]

# (module file stem, function) of the nine setup sites that deep-copied whole sheets, bundles or parameters.
SITES = {
    ("source_acquisition", "load_into"), ("table_advance", "memorized"), ("factory_compiler", "compiled_skill_sheet"),
    ("item_cultivation", "seal_properties"), ("treasure_armor", "compile_armor"),
    ("ryujin", "classify_storm_step_movement"), ("escape_checks", "seal_escape_choices"),
    ("life_treatment", "seal_treatment"), ("option_payments", "option_payment"),
}


class InputChanged(TypeError):
    """A setup step changed a shared input in place instead of copying what it changes."""


def _refuse(*_args, **_kwargs):
    raise InputChanged("fight setup changed a shared read-only input in place")


class _ReadOnlyDict(dict):
    __setitem__ = __delitem__ = __ior__ = popitem = clear = _refuse

    def update(self, *args, **kwargs):
        if args or kwargs:
            _refuse()

    def setdefault(self, key, default=None):
        if key in self:
            return self[key]
        _refuse()

    def pop(self, key, *default):
        if key not in self and default:
            return default[0]
        _refuse()

    def __deepcopy__(self, memo):  # a deep copy is an ordinary, writable dict
        out = memo[id(self)] = {}
        for key, value in self.items():
            out[key] = copy.deepcopy(value, memo)
        return out

    def __copy__(self):
        return dict(self)

    def __reduce_ex__(self, protocol):
        return dict, (dict(self),)


class _ReadOnlyList(list):
    __setitem__ = __delitem__ = __iadd__ = __imul__ = _refuse
    append = extend = insert = remove = pop = clear = sort = reverse = _refuse

    def __deepcopy__(self, memo):
        out = memo[id(self)] = []
        out.extend(copy.deepcopy(value, memo) for value in self)
        return out

    def __copy__(self):
        return list(self)

    def __reduce_ex__(self, protocol):
        return list, (list(self),)


def _read_only(value):
    if isinstance(value, dict):
        return _ReadOnlyDict({key: _read_only(item) for key, item in value.items()})
    if isinstance(value, list):
        return _ReadOnlyList(_read_only(item) for item in value)
    return value


class _DeepcopyCounter:
    """copy.deepcopy work, recursion included, keyed by the function that started each top-level copy.

    The recursion has to be counted here or the bound means nothing: CPython's dispatch table
    (`copy._deepcopy_dispatch`) calls the `deepcopy` it captured when the module was imported, so
    a patched `copy.deepcopy` only ever sees the outermost call of a copy. Counting just those made
    one whole sheet cost 1 and "all nine sites together spend less than one sheet" read as "the setup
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
    """The ActionDefinition members the compile_action plug-ins read, and the copy they return."""

    def __init__(self, **fields):
        self.__dict__.update({"range_ft": 5, "owner_id": "actor:test", "costs": (), **fields})

    def model_copy(self, *, update):
        return _Action(**{**self.__dict__, **update})


def _install(userdata: Path, project_id: str) -> None:
    folder = userdata / "portable_characters" / project_id
    folder.mkdir(parents=True)
    with zipfile.ZipFile(folder / "current.zip", "w") as archive:
        archive.writestr("Tianxia_Owner_Character_Sheet_v1.json", json.dumps(SHEET))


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
    # Bound: all nine sites together spend less than ONE deep copy of this small sheet for the whole duel.
    # Copies are counted per container, recursion included (see _DeepcopyCounter): one_sheet is the dozen
    # dicts/rows SHEET holds. main 355fea8c84 needs thousands of them, because load_into and compiled_skill_sheet
    # deep-copied the whole sheet once per fighter plus once per admission overlay, and the Ryujin, escape and
    # Life plug-ins deep-copied every compiled action's parameters. Now the only work left is
    # compiled_skill_sheet's two copies per fighter (the skill rows it projects from, and SHEET lists none).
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

    prefix = treasure_armor.PREFIX
    armour = {"name": "Test treasure armour", "chassis": {"strength": ""}, "enhancements": [
        {"enhancement_id": prefix + kind, "name": kind} for kind in ("silent_lacing", "weightless_harness", "dark_sight_visor")]}
    bundle = _read_only({
        "carrying": {"items": [{"key": "treasure_armor", "worn": True, "kind": "armor", "category": "heavy", "weight_lb": "60"},
                               {"key": "dao", "weight_lb": "3"}],
                     "weight_lb": "63", "capacity_lb": 150, "speed_ft": 30, "over": False, "stealth_disadvantage": True},
        "typed_passives": [{"block": "other"}],
        "action_catalog": [
            {"action_id": "hide", "parameters": {"basic": True, "stealth": "hide",
                                                 "typed": {"effects": [{"type": "hide", "mode": "DISADVANTAGE", "dc": 10}]}}},
            {"action_id": "strike", "parameters": {"typed": {"effects": [{"type": "damage"}]}}}],
        "actor_template": {"speed_ft": 30},
        "diagnostics": {"notes": ["kept"]},
    })
    info = {"kit": {"resolved_treasure_armor": armour}, "owner_items": [], "numbers": {"cl": 5},
            "owner_sheet": _read_only({"ability_scores_and_statistics": {"abilities": [{"ability": "STR", "score": 16}]}})}
    armoured = treasure_armor.compile_armor(bundle, info)
    assert armoured["typed_passives"][0] is bundle["typed_passives"][0]
    assert [row["kind"] for row in armoured["typed_passives"][1:]] == ["silent_lacing", "weightless_harness", "dark_sight_visor"]
    assert "stealth_disadvantage" not in armoured["carrying"]
    assert armoured["action_catalog"][0]["parameters"]["typed"]["effects"] == [{"type": "hide", "dc": 10}]
    assert armoured["action_catalog"][1] is bundle["action_catalog"][1]
    assert armoured["carrying"]["items"][0]["weight_lb"] == "30"
    assert armoured["carrying"]["items"][1] is bundle["carrying"]["items"][1]
    assert armoured["carrying"]["weight_lb"] == "33" and armoured["carrying"]["over"] is False
    assert armoured["actor_template"]["speed_ft"] == 30 and armoured["diagnostics"]["notes"] == ["kept"]
    assert armoured["senses"] == {"rows": [{"sense": "darkvision", "range_ft": 60, "or_add_ft": 30, "when": "always",
                                            "feature_id": prefix + "dark_sight_visor"}], "melds": [], "meld_start": None}
    # main 355fea8c84 deep-copied the whole sheet in memorized and the whole bundle in both seals.
    assert counter.by_sites() == {}


def test_compile_action_plugins_copy_only_their_own_rows(monkeypatch):
    sheet = _read_only(SHEET)
    counter = _DeepcopyCounter(monkeypatch)
    plain = _Action(parameters=_read_only({"typed": {"source": "other", "effects": [{"type": "damage"}]}}))
    assert ryujin.classify_storm_step_movement(plain, {}) is None
    assert escape_checks.seal_escape_choices(plain, {"owner_sheet": sheet, "mods": {}}) is plain
    assert life_treatment.seal_treatment(plain, {"owner_sheet": sheet, "mechanics": {}, "numbers": {}}) is None
    assert option_payments.option_payment(plain, {}) is None
    # main 355fea8c84: the Ryujin, escape and Life plug-ins deep-copied the parameters of every action first.
    assert counter.by_sites() == {}

    params = _read_only({"typed": {"source": ryujin.PREFIX + "storm_step", "effects": [{"type": "storm_step"}, {"type": "move"}]}})
    step = ryujin.classify_storm_step_movement(_Action(parameters=params), {})
    assert step.parameters["typed"]["effects"] == [{"type": "storm_step", "self_movement": True}, {"type": "move"}]
    assert step.parameters["typed"]["effects"][1] is params["typed"]["effects"][1]

    params = _read_only({"typed": {"effects": [{"type": "escape_grapple"}]}, "basic": True})
    escape = escape_checks.seal_escape_choices(_Action(parameters=params), {"owner_sheet": sheet, "mods": {"STR": 4, "DEX": 2}})
    assert escape.parameters["typed"]["escape_check_choices"] == {"STR": {"skill": "Athletics", "bonus": 4},
                                                                  "DEX": {"skill": "Acrobatics", "bonus": 2}}
    assert escape.parameters["typed"]["effects"] is params["typed"]["effects"] and escape.parameters["basic"] is True

    params = _read_only({"typed": {"source": "LIFE_BASE_MEND_THE_PULSE", "effects": [
        {"type": "life_more_targets", "choose_patients": True, "kind": "hand"}, {"type": "heal"}]}})
    mechanics = _read_only({"LIFE_BASE_MEND_THE_PULSE": {"effects": [{"type": "heal", "dice": "1d8"}]}})
    treated = life_treatment.seal_treatment(_Action(parameters=params), {"owner_sheet": sheet, "mechanics": mechanics,
                                                                        "numbers": {"cl": 5}})
    row = treated.parameters["typed"]["effects"][0]
    assert row["base_effects"] == [{"type": "heal", "dice": "1d8"}] and row["purify_options"] == []
    assert row["body_contact"] is False and row["remote_contact"] is False and row["base_is_purify"] is False
    assert treated.parameters["typed"]["effects"][1] is params["typed"]["effects"][1] and treated.range_ft == 5

    price = {"type": "spend_resource", "applies_to": "self", "resource_id": "resource:core.qi", "flat": 2}
    params = _read_only({"typed": {"option_of": "x", "effects": [price, {"type": "heal"}]}})
    paid = option_payments.option_payment(_Action(parameters=params, costs=(("resource:core.stamina", 1),)), {})
    assert paid.costs == (("resource:core.stamina", 1), ("resource:core.qi", 2))
    assert paid.parameters["typed"]["effects"] == [{"type": "heal"}]
