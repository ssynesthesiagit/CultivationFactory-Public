"""Structured choices must survive real table commits without changing their rules.

The Meld, Protection, Mandate and Culinary ration families this file once committed with were add-ons
retired into the reference tree (STRIP0A/STRIP0B): combat/ext/protection.py, combat/ext/imbuement_mandates.py,
combat/ext/guardian.py and combat/ext/culinary_rations.py no longer exist, so the engine no longer compiles
"Meld: Darkvision", "Aegis: Armored Aegis", "Place Mandate" or ration rows. The identity contract itself is
engine code (combat/action_variants.py) and is still exercised through the families the live compiler does
build -- the Darkness augment family, the pre-fight Borrowed Breath family -- plus plain test-only rows for the
parts that used to be plug-in specific.
"""
import subprocess
from pathlib import Path

import pytest

from combat import zones
from combat.action_variants import choice, cost_delta, settle_families, variant, with_variant
from combat.factory_compiler import compile_character
from combat.gate2_runtime_models import ActionDefinition, EconomyKind
from combat.recipe_options import compose_payment_variants
from combat.tabletop import auto_buttons
from tests.h1_support import sheet
from tests.synthetic_printed_rules_support import use_synthetic_printed_rules
from tests.worker2_support import OWNER, fixture, reload, settle

QI = "resource:core.qi"
ROOT = Path(__file__).resolve().parents[1]
PERSISTENT = "modifier:TAL_DARK_PERSISTENT_DARKNESS"
GREATER = "modifier:TAL_DARK_GREATER_DARKNESS"
# Synthetic printed wording for the Darkness family (written for this test, not the owner's rules text).
DARK_PRINTED = {
    "DARK_BASE_DARKNESS": "## Darkness (Concentration)\n\nA synthetic base technique.\n",
    "TAL_DARK_PERSISTENT_DARKNESS": "## Persistent Darkness - Augment\n\nAugment - 2 CP: the Darkness lasts for its remaining duration without Concentration.\n",
    "TAL_DARK_GREATER_DARKNESS": "## Greater Darkness - Augment\n\nAugment - 1 CP: the Darkness covers a wider area.\n",
}


def _darkness_rows(engine, label="Darkness"):
    return [a for a in engine.action_catalog.values()
            if a.owner_id == OWNER and a.variant and a.variant.base_label == label]


@pytest.mark.parametrize("persistent,greater", [(False, False), (False, True), (True, False)])
def test_darkness_family_every_choice_commits_reloads_and_pays(tmp_path, monkeypatch, persistent, greater):
    """One family, one base key, and the printed augment costs are paid for real.

    Darkness is the live replacement for the retired "Meld: Darkvision" family: choosing Persistent
    Darkness keeps the technique off Concentration for 2 CP, Greater Darkness widens it for 1 CP, and the
    base row is free and concentrating.
    """
    use_synthetic_printed_rules(tmp_path, monkeypatch, DARK_PRINTED)
    combat, table, mid = fixture(tmp_path, ["DARK_BASE_DARKNESS", "TAL_DARK_PERSISTENT_DARKNESS",
                                            "TAL_DARK_GREATER_DARKNESS"])
    engine = reload(tmp_path, mid)
    rows = _darkness_rows(engine)
    assert len({a.variant.base_key for a in rows}) == 1
    assert len({(p.axis, p.costs) for a in rows for p in a.variant.choices}) == 2
    wanted = {axis for axis, on in ((PERSISTENT, persistent), (GREATER, greater)) if on}
    action = next(a for a in rows if {p.axis for p in a.variant.choices} == wanted)
    assert dict(action.costs).get(QI, 0) == 2 * persistent + greater
    assert action.concentration is (not persistent)
    assert all(p.costs == ((QI, 2),) for p in action.variant.choices if p.axis == PERSISTENT)
    assert all(p.costs == ((QI, 1),) for p in action.variant.choices if p.axis == GREATER)
    menu = table.state(mid)["menu"]
    offered = [g for g in menu["actions"] if (g.get("variant") or {}).get("base_label") == "Darkness"]
    assert offered, menu["actions"]
    assert {g["source_definition_id"] for g in offered} <= {a.source_definition_id for a in rows}
    assert {g["variant"]["base_key"] for g in offered} == {rows[0].variant.base_key}
    # The same choices reach the sheet, not just the fight menu.
    buttons = auto_buttons({"action_catalog": [a.model_dump(mode="json") for a in rows]}, {"cultivation_level": 15})
    variant_buttons = [b for b in buttons if b.get("variant")]
    # The sheet offers a family once, on its base row: the augment rows are not separate buttons of their own.
    assert [b["combat"]["source_definition_id"] for b in variant_buttons] == [rows[0].variant.base_key]
    assert variant_buttons[0]["variant"]["base_key"] == rows[0].variant.base_key
    before = engine.state.actors[OWNER].resources[QI]
    selected = next(c for c in engine.legal_candidates()
                    if c.source_definition_id == action.source_definition_id and c.target_ids == ())
    assert selected.metadata["variant"] == action.variant.model_dump(mode="json")
    # Adding presentation data cannot manufacture or remove legal candidates.
    original = {c.candidate_id for c in engine.legal_candidates()}
    saved = dict(engine.action_catalog)
    try:
        engine.action_catalog.update({key: a.model_copy(update={"variant": None}) for key, a in saved.items()})
        assert {c.candidate_id for c in engine.legal_candidates()} == original
    finally:
        engine.action_catalog.update(saved)
    settle(table, mid, selected.candidate_id)
    after = reload(tmp_path, mid)
    assert after.state.actors[OWNER].resources[QI] == before - (2 * persistent + greater)
    placed = next(z for z in zones.typed_zones(after) if z.source_definition_id == action.source_definition_id)
    assert placed.trigger_profile["augments"] == [label for on, label in
                                                  ((persistent, "Persistent Darkness"), (greater, "Greater Darkness")) if on]
    assert placed.trigger_profile["numbers"]["_cp_cost"] == 2 * persistent + greater
    assert placed.concentration_link is (not persistent)
    assert placed.duration_rounds == 10
    assert after.action_catalog[action.source_definition_id].variant == action.variant


def test_prefight_options_carry_the_same_family_and_costs():
    """A pre-fight option is the same row the sheet lists, not a copy with its own identity."""
    bundle = compile_character(sheet(["tianxia.talent.life.greater_invigorate",
                                      "tianxia.talent.life.restorative_mend",
                                      "tianxia.talent.life.pulse_array_treatment",
                                      "tianxia.talent.life.life_seal_reach"], cl=18), actor_id=OWNER)
    choices = [row for row in bundle["prefight"]["options"]
               if (row.get("variant") or {}).get("base_label") == "Borrowed Breath"]
    assert len(choices) == 5
    assert len({row["variant"]["base_key"] for row in choices}) == 1
    assert sorted(sum(cost for pool, cost in row["costs"] if pool == QI) for row in choices) == [0, 0, 1, 1, 2]
    catalog = {row["source_definition_id"]: row for row in bundle["action_catalog"]}
    for row in choices:
        assert row["variant"] == catalog[row["action_id"]]["variant"]


def test_compiler_modifier_combinations_carry_identity_and_actual_pool_deltas():
    bundle = compile_character(sheet(["TAL_DARK_NUMBING_DARKNESS", "TAL_DARK_PURE_DARKNESS",
                                      "TAL_DARK_PERSISTENT_DARKNESS", "TAL_DARK_GREATER_DARKNESS"], cl=17),
                               actor_id=OWNER)
    rows = [a for a in bundle["action_catalog"] if a.get("variant")]
    compiler = [a for a in rows if (a.get("parameters") or {}).get("augment_of")]
    assert compiler
    catalog = {a["source_definition_id"]: a for a in bundle["action_catalog"]}
    for row in compiler:
        identity = row["variant"]
        assert identity["choices"]
        base = catalog[identity["base_key"]]
        deltas = [cost for p in identity["choices"] for cost in p["costs"]]
        assert cost_delta(deltas) == cost_delta(row["costs"], base["costs"])
        assert ActionDefinition.model_validate(row).model_dump(mode="json")["variant"] == identity
    # Only the family's own base may be choice-less under the family's key.
    for row in rows:
        if not row["variant"]["choices"]:
            assert row["source_definition_id"] == row["variant"]["base_key"]


def _test_row(source, label, costs=(), effects=()):
    return ActionDefinition(source_definition_id=source, display_name=label, owner_id=OWNER,
                            economy=EconomyKind.ACTION, resolution_kind="TYPED", target_kind="SELF",
                            costs=tuple(costs), parameters={"typed": {"effects": list(effects)}})


def test_augment_axis_keeps_its_own_effects_and_cost():
    """The retired Mandate augment axis, as plain data: one family, a choice that pays for its own effects."""
    base_key = "action:test.variant.mandate"
    axis = "modifier:test.variant.cannot_disengage"
    plain = with_variant(_test_row(base_key, "Fray Mandate"), base_key, "Fray Mandate")
    augmented = with_variant(
        _test_row(base_key + ".aug", "Fray Mandate + Cannot Disengage", [(QI, 1)],
                  [{"type": "condition", "condition": "no_disengage"}]),
        base_key, "Fray Mandate", [choice(axis, "cannot_disengage", "Cannot Disengage", [(QI, 1)])])
    assert plain.variant.base_key == augmented.variant.base_key == base_key
    assert plain.variant.choices == ()
    assert augmented.variant.choices[0].costs == ((QI, 1),)
    assert augmented.parameters["typed"]["effects"] != plain.parameters["typed"]["effects"]
    assert cost_delta(augmented.variant.choices[0].costs) == cost_delta(augmented.costs, plain.costs)


def test_a_plugin_clone_of_a_compiled_action_is_not_a_choice_of_its_source():
    """Swift Guardian offered Challenge without the Action (combat/ext/guardian.py, now in reference/).

    That copy is a separately named action; it must not inherit the compiled Challenge's identity and show
    up as a second "Standard" choice of the ordinary Challenge beside its own name (VARIANTS22: clones keep
    their own name, never the source's family). The rule is engine code, so it is checked here with the
    compiled rows plus a plain clone -- no retired plug-in needed.
    """
    base = with_variant(_test_row("action:test.clone.challenge", "Challenge"),
                        "action:test.clone.challenge", "Challenge",
                        [choice("payment", "std", "Standard", [(QI, 1)])])
    clone = base.model_copy(update={"source_definition_id": "action:test.clone.challenge#swift",
                                    "display_name": "Swift Challenge",
                                    "variant": variant("action:test.clone.challenge", "Challenge")})
    settled = {row.source_definition_id: row for row in settle_families([base, clone])}
    assert settled["action:test.clone.challenge"].variant.base_key == "action:test.clone.challenge"
    assert settled["action:test.clone.challenge"].variant.choices
    assert settled["action:test.clone.challenge#swift"].variant is None
    listed = {button["label"]: button for button in
              auto_buttons({"action_catalog": [row.model_dump(mode="json") for row in settled.values()]},
                           {"cultivation_level": 15})}
    assert listed["Swift Challenge"].get("variant") is None
    assert listed["Challenge"]["variant"]["base_label"] == "Challenge"


def test_target_count_choices_are_signed_cost_deltas():
    """A target-count axis says how much more the row costs; action.costs stays the only payment authority."""
    base_key = "action:test.variant.place_mandate"
    base = _test_row(base_key, "Place Mandate")
    mass = with_variant(_test_row(base_key + ".mass", "Place Mandate, up to 3 bearers", [(QI, 2)]),
                        base_key, "Place Mandate", [choice("targets", "mass", "Up to 3 bearers", [(QI, 2)])])
    assert cost_delta([cost for p in mass.variant.choices for cost in p.costs]) == cost_delta(mass.costs, base.costs)
    assert cost_delta([cost for p in mass.variant.choices for cost in p.costs]) == ((QI, 2),)


def test_recipe_payment_composition_extends_identity_without_stale_costs():
    plain = {"action_id": "base", "name": "Formula", "costs": [(QI, 2)], "typed": {"recipe_id": "recipe"}}
    other = {"action_id": "other", "name": "Longer Range", "costs": [(QI, 3)],
             "typed": {"modifier": {"id": "range"}},
             "variant": variant("base", "Formula", [choice("modifier:range", "range", "Longer Range", [(QI, 1)])]),
             "_compose": {"key": "range", "modifier": {}}}
    replacement = {"action_id": "replacement", "name": "Use Stamina", "costs": [("resource:core.stamina", 2)],
                   "typed": {"modifier": {"id": "substitute"}},
                   "_compose": {"key": "substitute", "name": "Use Stamina", "spend": [],
                                "modifier": {"replace_cost": [{"from": "qi", "to": "stamina", "amount": 2}]}}}
    plain["variants"] = [other, replacement]
    compose_payment_variants(plain,
        lambda modifier, costs: [(0, [("resource:core.stamina", 3)], "3 Stamina")],
        lambda action, part: {"typed": {"modifier": {"id": "range"}}})
    composed = plain["variants"][-1]
    assert composed["variant"].base_key == "base"
    assert {p.axis for p in composed["variant"].choices} == {"modifier:range", "modifier:substitute"}
    assert cost_delta([cost for p in composed["variant"].choices for cost in p.costs]) == cost_delta(composed["costs"], plain["costs"])


def test_signed_resource_substitution_is_not_mislabelled_as_qi():
    assert cost_delta([("resource:core.stamina", 2)], [(QI, 2)]) == ((QI, -2), ("resource:core.stamina", 2))
    value = variant("base", "Ability", [choice("payment", "stamina", "Pay Stamina", cost_delta([("resource:core.stamina", 2)], [(QI, 2)]))])
    assert value.model_dump(mode="json")["choices"][0]["costs"] == [[QI, -2], ["resource:core.stamina", 2]]


# One node run per file: a red file names itself instead of hiding inside a concatenated report.
@pytest.mark.parametrize("script", ["tests/action_variants.test.mjs", "static/tabletop/ranked-menu.test.mjs",
                                    "tests/mobile_play.test.mjs", "tests/mobile_play_desktop_guard.test.mjs"])
def test_shared_variant_renderer_and_all_three_surfaces(script):
    result = subprocess.run(["node", "--test", "--test-reporter=tap", script], cwd=ROOT, capture_output=True, text=True)
    output = result.stdout + result.stderr
    # Put failed children first so public CI's compact summary identifies them.
    failures = [line.strip() for line in output.splitlines()
                if line.lstrip().startswith(("not ok ", "✖ ", "× "))]
    assert result.returncode == 0, f"{script}: " + "\n".join([*failures, output])


def test_variant_metadata_never_changes_the_sheet_option_list():
    """Structured identity is presentation: the sheet lists the same rows either way."""
    bundle = compile_character(sheet(["TAL_DARK_NUMBING_DARKNESS", "TAL_DARK_PURE_DARKNESS",
                                      "TAL_DARK_PERSISTENT_DARKNESS", "TAL_DARK_GREATER_DARKNESS"], cl=17),
                               actor_id=OWNER)
    assert any(row.get("variant") for row in bundle["action_catalog"])
    without = [{**row, "variant": None} for row in bundle["action_catalog"]]

    def listed(rows):
        return sorted((button["label"], (button.get("combat") or {}).get("source_definition_id") or "")
                      for button in auto_buttons({"action_catalog": rows}, {"cultivation_level": 17}))

    assert listed(without) == listed(bundle["action_catalog"])
