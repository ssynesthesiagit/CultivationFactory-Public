"""Fight setup copies only what it changes (SETUPA1 review, findings 3, 4, 5 and 6).

SETUPA1 stopped deep-copying whole sheets, bundles and action parameters at nine setup
sites. What a site did not change now travels by reference, so two things have to hold
everywhere, and this file checks both:

  * what a site changed is a container of its own, so no change to a result can reach the
    caller's sheet, bundle or action; and
  * the branch's real compile_action chain and its compile_skill_bonuses seam run against
    those shared rows and the caller's live owner sheet without writing to them.

tests/test_setup_no_deepcopy.py asserts each site's own identity and copy count. These
cases answer the SETUPA1F1 review's open questions: the providers the branch actually ships
against the caller's live owner sheet (finding 3), the effect rows option_payments now shares
instead of copying and the whole compile_action chain that carries them (findings 4 and 5),
and every branch of the Life seal (finding 2), including the Purify and Read-the-Pulse
treatment rows the branch comparison never reached.
"""
from __future__ import annotations

import copy
import json

from combat import ext, factory_compiler
from combat.ext import damage_labels, escape_checks, life_treatment, needle_read_foe, option_payments, ryujin
from combat.gate2_runtime_models import ActionDefinition
from combat.typed_executor import mark_condition_id
from tests.test_setup_no_deepcopy import InputChanged, _DeepcopyCounter, _read_only

P = "tianxia.talent.life."
MEND = "LIFE_BASE_MEND_THE_PULSE"
PURIFY = "LIFE_BASE_PURIFY_THE_PULSE"
MECHANICS = {MEND: {"effects": [{"type": "healing", "dice": "1d8"}]},
             PURIFY: {"options": [{"label": "Remove Blinded",
                                   "effects": [{"type": "remove_condition", "condition": "blinded"}]}]}}


class _Action:
    """The ActionDefinition members the compile_action plug-ins read, and the copy they return."""

    def __init__(self, **fields):
        self.__dict__.update({"range_ft": 5, "owner_id": "actor:test", "costs": (), "display_name": "Test option",
                              "source_definition_id": "action:typed.test", **fields})

    def model_copy(self, *, update):
        return _Action(**{**self.__dict__, **update})

    def model_dump(self, **_kwargs):
        return {key: value for key, value in self.__dict__.items()}


def _branch_chain():
    """Every compile_action provider SETUPA1 changed, in registration order."""
    return [damage_labels.label_riders, option_payments.option_payment, ryujin.classify_storm_step_movement,
            escape_checks.seal_escape_choices, life_treatment.seal_treatment]


def _sealed_action():
    return _Action(parameters=_read_only({"typed": {"source": MEND, "effects": [
        {"type": "life_more_targets", "choose_patients": True, "kind": "array"}, {"type": "healing"}]}}))


def test_option_payment_rows_shared_with_the_chain_are_never_written(monkeypatch):
    """SETUPA1 review finding 5: option_payments keeps unchanged effect rows instead of deep-copying."""
    ext.load_plug_ins()  # every real plug-in is registered before the branch chain replaces them
    typed = {"option_of": "mechanic:test",
             "effects": [{"type": "spend_resource", "applies_to": "self", "resource_id": "resource:core.qi", "flat": 2},
                         {"type": "heal", "dice": "1d8"}]}
    costs = (("resource:core.stamina", 1),)
    # A read-only action is the point: an in-place write anywhere in the chain raises.
    shared = _Action(parameters=_read_only({"typed": typed}), costs=costs)
    copied = _Action(parameters={"typed": copy.deepcopy(typed)}, costs=costs)
    monkeypatch.setitem(ext._HOOKS, "compile_action", _branch_chain())
    info = {"owner_sheet": {"identity": {}, "ability_scores_and_statistics": {"skills": []}}, "owned_ids": (),
            "mechanics": {}, "numbers": {"cl": 5}, "mods": {}, "pb": 2, "carrying": {}, "passives": []}

    from_shared = ext.transform("compile_action", shared, info)
    from_copied = ext.transform("compile_action", copied, info)
    # The same definition comes out whether the row arrived by reference or as a copy.
    assert from_shared.model_dump() == from_copied.model_dump()
    assert from_shared.costs == (("resource:core.stamina", 1), ("resource:core.qi", 2))
    assert from_shared.parameters["typed"]["effects"] == [{"type": "heal", "dice": "1d8"}]
    # ... and the surviving row really is the caller's own row, not a copy of it.
    assert from_shared.parameters["typed"]["effects"][0] is shared.parameters["typed"]["effects"][1]
    assert shared.parameters["typed"]["effects"][0]["flat"] == 2  # the price stays on the input row


def test_compile_skill_bonuses_reads_the_live_sheet_and_copies_only_what_it_writes(monkeypatch):
    """SETUPA1 review finding 3: the seam hands providers the caller's own owner_sheet, with no copy."""
    ext.load_plug_ins()
    feature = needle_read_foe.READ_FOE
    sheet = {"identity": {"display_name": "Test Cultivator"},
             "spheres_and_talents": {"learned_talent_record_ids": [feature]},
             "ability_scores_and_statistics": {
                 "abilities": [{"ability": "WIS", "modifier": 1, "score": 12}],
                 "skills": [{"skill": "Insight", "bonus": 5, "proficiency": "proficient", "proficiency_multiplier": 1}]}}
    wrapped = _read_only(sheet)
    seen, refused = {}, []

    def provider(info):
        seen["owner_sheet"], seen["rows"] = info["owner_sheet"], info["skill_rows"]
        try:
            info["owner_sheet"]["identity"]["display_name"] = "Changed"
        except InputChanged:
            refused.append("identity")
        return {"skills": [{"skill": "Insight", "bonus": 9, "proficiency": "expertise", "proficiency_multiplier": 2}],
                "handled_features": [feature], "notes": ["Read Foe: Insight is Expertise."]}

    monkeypatch.setitem(ext._HOOKS, "compile_skill_bonuses", [provider])
    notes = []
    projected, handled = factory_compiler.compiled_skill_sheet(wrapped, [feature], {}, {"WIS": 1}, 2, notes)
    # The provider saw the caller's sheet itself, and could not write to it.
    assert seen["owner_sheet"] is wrapped and refused == ["identity"]
    assert seen["rows"]["Insight"].total == 5 and seen["rows"]["Insight"].rank == 1
    assert wrapped["identity"]["display_name"] == "Test Cultivator"
    # Only the containers the seam writes are copied; everything else stays shared.
    assert projected is not wrapped
    assert projected["identity"] is wrapped["identity"]
    assert projected["ability_scores_and_statistics"] is not wrapped["ability_scores_and_statistics"]
    assert projected["ability_scores_and_statistics"]["skills"] == [
        {"skill": "Insight", "bonus": 9, "proficiency": "expertise", "proficiency_multiplier": 2}]
    assert handled == [feature] and notes == ["Read Foe: Insight is Expertise."]
    assert wrapped["ability_scores_and_statistics"]["skills"][0]["bonus"] == 5

    # No reply keeps the historical result and object identity.
    monkeypatch.setitem(ext._HOOKS, "compile_skill_bonuses", [])
    quiet, none_handled = factory_compiler.compiled_skill_sheet(wrapped, [feature], {}, {"WIS": 1}, 2, [])
    assert quiet is wrapped and none_handled == []

    # The reply contract the live sheet is now exposed to is still enforced.
    monkeypatch.setitem(ext._HOOKS, "compile_skill_bonuses", [lambda info: {"handled_features": ["not.owned"]}])
    try:
        factory_compiler.compiled_skill_sheet(wrapped, [feature], {}, {"WIS": 1}, 2, [])
    except ValueError as error:
        assert "owned feature" in str(error)
    else:
        raise AssertionError("a provider claimed a feature the character does not own")


def test_life_seal_fills_patient_contact_and_array_reach_without_writing_the_input():
    """SETUPA1 review finding 2: the Life seal, including the Purify and Read-the-Pulse rows."""
    permission = {P + "pulse_array_treatment": {"talent_id": P + "pulse_array_treatment",
                                                "record_id": "test:thread",
                                                "note": "A physical Life thread remains attached to the sealed patient."}}
    for kind, granted, reach in (("array", True, 60), ("array", False, 5), ("hand", False, 5)):
        feature = P + ("pulse_array_treatment" if kind == "array" else "shared_infirmary_hand")
        params = _read_only({"typed": {"source": MEND, "effects": [
            {"type": "life_more_targets", "choose_patients": True, "kind": kind,
             "name": "Pulse Array Treatment" if kind == "array" else "Shared Infirmary Hand"},
            {"type": "healing", "dice": "1d8"}]}})
        action = _Action(parameters=params)
        info = {"owner_sheet": _read_only({"identity": {"path": "Body Refining"},
                                           "path_and_subpath": {"life_contact_permissions":
                                                                {feature: permission[feature]} if granted else {}}}),
                "mechanics": MECHANICS, "numbers": {"cl": 10}}

        treated = life_treatment.seal_treatment(action, info)
        seal = treated.parameters["typed"]["effects"][0]
        assert seal["body_contact"] is True                     # a Body Refiner is in contact
        assert seal["remote_contact"] is granted                # only a recorded thread is remote
        assert seal["base_effects"] == [{"type": "healing", "dice": "1d8"}]
        assert seal["base_is_purify"] is False
        assert [option["label"] for option in seal["purify_options"]] == ["Remove Blinded"]
        # The unchanged base treatment row is still the caller's row.
        assert treated.parameters["typed"]["effects"][1] is params["typed"]["effects"][1]
        assert treated.range_ft == reach
        if kind == "array":
            assert treated.parameters["typed"]["range_ft"] == reach
            assert treated.parameters["target_requires_condition"] == mark_condition_id("Pulse Seal", action.owner_id)
        else:
            assert "target_requires_condition" not in treated.parameters
            assert "range_ft" not in treated.parameters["typed"]
        # The seal filled the row it copied; the read-only input row is untouched.
        assert "base_effects" not in params["typed"]["effects"][0]

    # A Purify or Read-the-Pulse treatment row: the base keeps its own effects, the seal lists the treatments.
    for source in (PURIFY, "LIFE_BASE_READ_THE_PULSE", MEND):
        purify = _Action(parameters=_read_only({"typed": {"source": source, "effects": [
            {"type": "purify_one", "choose_treatment": True},
            {"type": "remove_condition", "condition": "blinded"}]}}))
        treated = life_treatment.seal_treatment(purify, {"owner_sheet": _read_only({"identity": {"path": "Body Refining"}}),
                                                         "mechanics": MECHANICS, "numbers": {"cl": 10}})
        row = treated.parameters["typed"]["effects"][0]
        assert [option["label"] for option in row["purify_options"]] == ["Remove Blinded"]
        assert "base_effects" not in row and "base_is_purify" not in row
        assert treated.parameters["typed"]["effects"][1] is purify.parameters["typed"]["effects"][1]
        assert treated.range_ft == 5 and "range_ft" not in treated.parameters["typed"]
        assert "target_requires_condition" not in treated.parameters

    # A row without a patient choice never reaches the seal, so its parameters stay shared.
    plain = _Action(parameters=_read_only({"typed": {"source": MEND, "effects": [{"type": "healing"}]}}))
    assert life_treatment.seal_treatment(plain, {"owner_sheet": {}, "mechanics": {}, "numbers": {}}) is None


def test_a_life_seal_costs_only_the_rows_it_writes(monkeypatch):
    """The nine sites stopped copying the whole tree: this work must not grow with what is not written.

    main 355fea8c84 deep-copied the whole `action.parameters` here, so a row carrying 500 unused keys
    cost it 2018 containers against 18 for a bare row; the branch copies the three containers it
    writes and the two effect rows, then stops, so the same row costs 8 either way.
    """
    counter = _DeepcopyCounter(monkeypatch)
    sheet = {"identity": {"path": "Body Refining"}, "path_and_subpath": {"life_contact_permissions": {}}}
    spent = []
    for pad in (0, 500):
        action = _Action(parameters=_read_only({
            "typed": {"source": MEND, "effects": [
                {"type": "life_more_targets", "choose_patients": True, "kind": "array"}, {"type": "healing"}]},
            **{f"unused_{index}": [index, {"n": index}] for index in range(pad)}}))
        before = sum(counter.calls.values())
        sealed = life_treatment.seal_treatment(action, {"owner_sheet": _read_only(sheet), "mechanics": MECHANICS,
                                                      "numbers": {"cl": 10}})
        spent.append(sum(counter.calls.values()) - before)
        # The seal still fills the row it was asked about.
        assert sealed.parameters["typed"]["effects"][0]["body_contact"] is True
        assert sealed.parameters["typed"]["effects"][0]["base_effects"] == [{"type": "healing", "dice": "1d8"}]
        # ... and the caller's own row is untouched.
        assert action.parameters["typed"]["effects"][0] == {"type": "life_more_targets", "choose_patients": True,
                                                           "kind": "array"}
    assert spent[0] == spent[1] <= 10, spent  # fixed by what the seal writes, not by the row's size


def test_every_site_produces_the_same_values_from_a_shared_or_a_copied_input(tmp_path):
    """SETUPA1 review finding 6: behaviour, not just identity. Each site runs on shared and copied input."""
    from combat import source_acquisition, table_advance
    from combat.ext import item_cultivation, treasure_armor

    def both(make, run):
        """Run the site on a shared read-only input and on a private copy of it."""
        shared = make()
        return run(shared, True), run(copy.deepcopy(make()), False)

    # table_advance.memorized
    def memory_sheet():
        return {"identity": {"cultivation_level": 6},
                "spheres_and_talents": {"learned_talent_record_ids": ["t.a"], "sphere_record_ids": ["s"]},
                "training_sources": [{"contents": {
                    "manual_collection": {"content_record_bindings": [{"record_id": "t.a"}, {"record_id": "t.b"},
                                                                     {"record_id": "t.c"}, {"record_id": "t.d"}]},
                    "recorded_art_details": [{"minimum_cl": 1}, {"minimum_cl": 4}, {"minimum_cl": 6},
                                             {"minimum_cl": 9}]}}]}

    shared_out, copied_out = both(memory_sheet, lambda sheet, shared: table_advance.memorized(
        _read_only(sheet) if shared else sheet))
    assert shared_out == copied_out
    # At CL 6 the manual adds the talents whose minimum CL is 4 and 6; the CL 9 one is not known yet.
    assert shared_out["spheres_and_talents"]["learned_talent_record_ids"] == ["t.a", "t.b", "t.c"]
    assert shared_out["memorized_from_manuals"] == ["t.b", "t.c"]

    # item_cultivation.seal_properties, one record per carrying row
    def item_bundle():
        return {"carrying": {"items": [{"key": "treasure_weapon", "name": "Jade Sword"},
                                      {"key": "treasure_armor", "name": "Jade Plate"}, {"key": "dao"}]},
                "action_catalog": [{"action_id": "a"}]}

    def item_info():
        return {"owner_items": [], "kit": {
            "resolved_treasure_weapon": {"refinement_bonus": 2, "enchantments": [{"enchantment_id": "keen", "name": "Keen"}]},
            "resolved_treasure_armor": {"chassis": {"armor_category": "heavy"}, "refinement_bonus": 1,
                                        "enhancements": [{"enhancement_id": "guarded", "name": "Guarded"}]}}}

    shared_out, copied_out = both(item_bundle, lambda bundle, shared: item_cultivation.seal_properties(
        _read_only(bundle) if shared else bundle, item_info()))
    assert shared_out == copied_out
    assert shared_out["carrying"]["items"][0]["cultivated_properties"][0]["name"] == "Refinement (+2 to attack and damage rolls)"
    assert shared_out["carrying"]["items"][1]["cultivated_properties"][0]["name"] == "Refinement (+1 to AC)"

    # treasure_armor.compile_armor, every implemented enhancement that changes weight, senses or capacity
    def armour_bundle():
        return {"carrying": {"items": [{"key": "treasure_armor", "worn": True, "kind": "armor", "category": "heavy",
                                        "weight_lb": "80"}, {"key": "dao", "weight_lb": "3"}],
                             "weight_lb": "83", "capacity_lb": 100, "speed_ft": 30, "over": False,
                             "stealth_disadvantage": True},
                "typed_passives": [], "action_catalog": [
                    {"action_id": "hide", "parameters": {"basic": True, "stealth": "hide",
                                                         "typed": {"effects": [{"type": "hide", "mode": "DISADVANTAGE"}]}}}],
                "actor_template": {"speed_ft": 30}, "diagnostics": {"notes": ["Carrying 83 lb, over the 100 lb capacity"]}}

    def armour_info():
        return {"owner_items": [], "numbers": {"cl": 9, "pb": 4},
                "owner_sheet": {"ability_scores_and_statistics": {"abilities": [{"ability": "STR", "score": 8}],
                                                                  "speed": {"walking_ft": 30}}},
                "kit": {"resolved_treasure_armor": {
                    "name": "Test", "chassis": {"strength": "STR 15"},
                    "enhancements": [{"enhancement_id": treasure_armor.PREFIX + kind, "name": kind}
                                     for kind in ("weightless_harness", "dark_sight_visor", "silent_lacing",
                                                  "immovable_mountain_grand_shell")]}}}

    shared_out, copied_out = both(armour_bundle, lambda bundle, shared: treasure_armor.compile_armor(
        _read_only(bundle) if shared else bundle, armour_info()))
    assert shared_out == copied_out
    assert shared_out["carrying"]["capacity_lb"] == 200 and shared_out["carrying"]["weight_lb"] == "43"
    assert shared_out["carrying"]["items"][1] == {"key": "dao", "weight_lb": "3"}

    # source_acquisition.load_into with no stored receipt: the sheet is read, never rewritten.
    def admission_sheet():
        return {"identity": {"cultivation_level": 3}, "spheres_and_talents": {"sphere_record_ids": ["s"]}}

    store = source_acquisition.SourceAcquisitionStore(tmp_path / "acquisitions")
    shared_out, copied_out = both(admission_sheet, lambda sheet, shared: store.load_into(
        _read_only(sheet) if shared else sheet, actor_id="actor:test"))
    assert shared_out == copied_out == admission_sheet()

    # The four compile_action plug-ins return the same definition for a shared and a copied action.
    def action(**fields):
        return _Action(parameters={"typed": {"effects": [{"type": "movement"}], **fields}}, costs=(("p", 1),))

    cases = [
        (ryujin.classify_storm_step_movement, action(source=ryujin.PREFIX + "storm_step",
                                                     effects=[{"type": "storm_step"}, {"type": "move"}]), {}),
        (escape_checks.seal_escape_choices, action(effects=[{"type": "escape_binding"}], basic=True),
         {"owner_sheet": {"ability_scores_and_statistics": {"skills": [{"skill": "Athletics", "bonus": 7}]}},
          "mods": {"DEX": 3}}),
        (life_treatment.seal_treatment, _sealed_action(),
         {"owner_sheet": {"identity": {"path": "Body Refining"}}, "mechanics": MECHANICS, "numbers": {"cl": 16}}),
        (option_payments.option_payment, action(option_of="mechanic:test", effects=[
            {"type": "spend_resource", "applies_to": "self", "resource_id": "resource:core.qi", "flat": 3},
            {"type": "heal"}]), {}),
    ]
    for provider, made, info in cases:
        # A fresh copy each time, so the two runs start from identical, independent actions.
        shared_out, copied_out = both(lambda made=made: copy.deepcopy(made),
                                      lambda act, shared: provider(
                                          _Action(parameters=_read_only(act.parameters), costs=act.costs) if shared
                                          else act, info))
        assert shared_out is not None and shared_out.model_dump() == copied_out.model_dump()

    # compiled_skill_sheet, with a real reply-returning plug-in.
    sheet = {"identity": {}, "spheres_and_talents": {"learned_talent_record_ids": ["TAL_FENCING_READ_FOE"]},
             "ability_scores_and_statistics": {"abilities": [{"ability": "WIS", "modifier": 2, "score": 14}],
                                               "skills": [{"skill": "Insight", "bonus": 4, "proficiency": "proficient"}]}}
    shared_out, copied_out = both(lambda: sheet, lambda value, shared: factory_compiler.compiled_skill_sheet(
        _read_only(value) if shared else value, ["TAL_FENCING_READ_FOE"], {}, {"WIS": 2}, 3, []))
    assert shared_out == copied_out
    assert shared_out[0]["ability_scores_and_statistics"]["skills"][0]["bonus"] == 7
    assert shared_out[0]["ability_scores_and_statistics"]["skills"][0]["proficiency"] == "expertise"


def test_the_real_skill_providers_never_write_the_live_owner_sheet_they_receive():
    """SETUPA1F1 review finding 3: `compiled_skill_sheet` hands providers the caller's own sheet.

    The hook doc (s083_p20261005_11) says a provider never mutates its input. That rule is what
    makes the shared sheet safe, so it is checked against the providers the branch actually ships
    rather than against a wrapper: a whole compiled character is built from a read-only sheet, and
    the same character from a private copy, and the two bundles, the recorded skill rows and the
    sheet itself must all agree.
    """
    ext.load_plug_ins()
    sheet = {
        "identity": {"display_name": "Guard", "cultivation_level": 5, "proficiency_bonus": 3, "key_ability": "WIS"},
        "ability_scores_and_statistics": {
            "abilities": json.dumps([{"ability": "WIS", "modifier": 2, "score": 14}]),
            "skills": json.dumps([{"skill": "Insight", "bonus": 4, "proficiency": "proficient",
                                   "proficiency_multiplier": 1}]),
            "hit_points": json.dumps({"maximum": 30})},
        "spheres_and_talents": {"sphere_record_ids": [], "learned_talent_record_ids": [needle_read_foe.READ_FOE]},
        "equipment": [{"starting_kit": {"items": []}}],
    }
    # Any in-place write to the sheet the seam shares raises through this wrapper.
    shared = factory_compiler.compile_character(_read_only(sheet), actor_id="actor:factory.guard")
    copied = factory_compiler.compile_character(copy.deepcopy(sheet), actor_id="actor:factory.guard")
    assert shared["bundle_sha256"] == copied["bundle_sha256"]
    # Read Foe's projection is on the bundle: Insight was proficient, a copy of the talent makes it Expertise.
    assert shared["skills"] == copied["skills"] == {"Insight": 7}
    assert shared["skill_proficiency"] == copied["skill_proficiency"] == {"Insight": 2}
    assert shared["diagnostics"] == copied["diagnostics"]
    # ... and the caller's sheet still says what it said.
    assert json.loads(sheet["ability_scores_and_statistics"]["skills"]) == [
        {"skill": "Insight", "bonus": 4, "proficiency": "proficient", "proficiency_multiplier": 1}]


def test_no_compile_action_hook_writes_the_parameters_another_hook_shares():
    """SETUPA1F1 review findings 4 and 5: `option_payments` keeps unchanged effect rows, and
    `life_treatment` and `ryujin` edit the row they were handed through a copy of it. Those surviving rows travel on down
    the compile_action chain, so every registered hook is run over every action of a real compiled
    character with the parameters wrapped read-only: a hook that reaches back into the shared rows
    raises here instead of quietly changing another talent's action.
    """
    ext.load_plug_ins()  # all shifted/copied rows in the bundle below meet the real chain
    bundle = factory_compiler.compile_character(_read_only(_character_sheet()), actor_id="actor:factory.test")
    actions = [ActionDefinition.model_validate(row) for row in bundle["action_catalog"]]
    assert len(actions) > 20  # a real menu, not a fixture that happens to be empty
    info = {"owner_sheet": {}, "owned_ids": (), "numbers": {"cl": 5}, "mods": {}, "pb": 2, "carrying": {},
            "mechanics": {}, "passives": [], "short": "test", "actor_id": "actor:factory.test",
            "implemented_action_ids": (), "actions": []}
    for action in actions:
        shared = action.model_copy(update={"parameters": _read_only(copy.deepcopy(action.parameters))})
        # Raises InputChanged if any hook writes a container it did not copy, and the same definition
        # must come out of the shared and the privately copied action.
        assert ext.transform("compile_action", shared, info).model_dump() == \
               ext.transform("compile_action", copy.deepcopy(action), info).model_dump()
        # The caller's own rows are whole afterwards.
        assert shared.parameters == action.parameters


def _character_sheet():
    """The compiled character above: Body Refining, one trained skill, and a talent the chain knows."""
    return {
        "identity": {"display_name": "Chain Walker", "cultivation_level": 5, "proficiency_bonus": 3,
                     "key_ability": "WIS", "path": "Body Refining"},
        "ability_scores_and_statistics": {
            "abilities": json.dumps([{"ability": "WIS", "modifier": 2, "score": 14},
                                     {"ability": "STR", "modifier": 1, "score": 12}]),
            "skills": json.dumps([{"skill": "Insight", "bonus": 4, "proficiency": "proficient",
                                   "proficiency_multiplier": 1}, {"skill": "Athletics", "bonus": 3,
                                   "proficiency": "proficient", "proficiency_multiplier": 1}]),
            "hit_points": json.dumps({"maximum": 40})},
        "spheres_and_talents": {"sphere_record_ids": [], "learned_talent_record_ids": [
            needle_read_foe.READ_FOE, "TAL_BRUTE_MOUNTAIN_MOVING_PALM"]},
        "path_and_subpath": {"life_contact_permissions": {}},
        "equipment": [{"starting_kit": {"items": []}}],
    }
