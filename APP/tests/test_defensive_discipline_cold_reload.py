"""DEFDISC1 finding 1: a Defensive Discipline recorded on the sheet governs the real failed save.

The pick is stored on the character sheet (a build choice), the fight is compiled from that sheet, the fight is
cold reloaded from disk, and a real failed save is rolled. The chosen ability is rescued; the other is not.
Nothing is asked in the fight.
"""
import pytest

from character_creation.feature_choices import resolve
from combat.gate5_service import CombatService
from tests.h1_support import script
from tests.h48_table_support import OWNER, fixture

TEMPERED = "tianxia.path.body_refining.feature.tempered_response"
STAMINA = "resource:core.stamina"


@pytest.mark.parametrize("ability,other", [("DEX", "CON")])
def test_a_recorded_pick_rescues_its_save_after_a_cold_reload(tmp_path, ability, other):
    picks = resolve([{"canonical_id": TEMPERED, "display_name": "Tempered Response"}],
                    {TEMPERED: ability.lower()}, required=False)
    combat, _table, match_id, _send, _commit = fixture(
        tmp_path, [], seed=f"DEFDISC1-RT-{ability}", path_features=[TEMPERED], feature_build_choices=picks)
    engine = CombatService(combat.source_root, tmp_path)._load_session(match_id).engine
    me = engine.state.actors[OWNER]
    row = next(r for r in engine.typed_reaction_rows[OWNER] if r.get("feature_id") == TEMPERED)
    assert row["abilities"] == [ability]

    me.resources[STAMINA] = 10
    me.turn_flags.clear()
    engine.typed_ask_reactors = frozenset()  # automatic engine saves: nothing is asked in the fight
    script(engine, [8] * 20)
    original_total = 8 + me.saving_throws[ability]
    rescued = engine._roll_save(me, ability, original_total + 1, TEMPERED)
    assert rescued.total == original_total + row["bonus"]

    # The other ability's failed save is never answered while this discipline is recorded.
    me.turn_flags.clear()
    script(engine, [8] * 20)
    untouched = engine._roll_save(me, other, 8 + me.saving_throws[other] + 1, TEMPERED)
    assert untouched.total == 8 + me.saving_throws[other]


@pytest.mark.parametrize("proficient", [False, True])
def test_two_recorded_disciplines_respect_save_proficiency_after_reload(tmp_path, proficient):
    from combat.canonical import canonical_sha256

    indomitable = "tianxia.path.body_refining.feature.indomitable_body"
    features = [{"canonical_id": key, "display_name": key} for key in (TEMPERED, indomitable)]
    picks = resolve(features, {TEMPERED: "dex", indomitable: "con"})

    def configure(bundles):
        bundle = bundles[0]
        bundle["save_proficiencies"] = ["DEX"] if proficient else []
        bundle.pop("bundle_sha256", None)
        bundle["bundle_sha256"] = canonical_sha256(bundle)

    combat, _, match_id, _, _ = fixture(
        tmp_path, [], seed=f"BODYRIDERS-{proficient}", path_features=[TEMPERED, indomitable],
        feature_build_choices=picks, bundle_transform=configure)
    engine = CombatService(combat.source_root, tmp_path)._load_session(match_id).engine
    me = engine.state.actors[OWNER]
    row = next(r for r in engine.typed_reaction_rows[OWNER] if r.get("feature_id") == TEMPERED)
    assert set(row["abilities"]) == {"DEX", "CON"}
    me.resource_maximums[STAMINA] = me.resources[STAMINA] = 10  # this Qi sheet has no Stamina pool of its own
    engine.typed_ask_reactors = frozenset()
    for ability, applies in (("DEX", not proficient), ("CON", True), ("STR", False)):
        me.turn_flags.clear()
        script(engine, [8] * 20)
        original = 8 + me.saving_throws[ability]
        result = engine._roll_save(me, ability, original + 1, TEMPERED)
        assert result.total == original + (row["bonus"] if applies else 0)


def test_iron_fist_damage_types_match_the_printed_line_and_skip_a_resisted_type():
    """Iron Fist's printed choice ("Choose the damage type when you make the attack") is made by
    the shared typed engine under the owner's 2026-09-26 rule, not by a per-strike prompt or a
    GM rider: every Iron Fist damage row carries exactly the printed types, and
    ``choose_damage_type`` returns a type that lands on the target instead of the resisted one.
    """
    import json
    import re

    from combat.gate2_runtime_models import ActionIntent
    from combat.typed_executor import Context, choose_damage_type
    from tests.h1_support import FOE, ME, ROOT, duel

    IRON_FIST = "tianxia.path.body_refining.feature.iron_fist"
    from combat.status_text import printed_rules

    assert "Bludgeoning, Piercing, or Slashing" in printed_rules()[IRON_FIST]
    printed = ["bludgeoning", "piercing", "slashing"]

    record = json.loads(
        (ROOT / "authority/Tianxia_Typed_Mechanics_Authority_R1.json").read_text()
    )["mechanics"][IRON_FIST]
    damage_rows = [record["effects"][0], record["effects"][1]["on_hit"][0], record["modifier"]["effects"][0]]
    for row in damage_rows:
        assert row["damage_types"] == printed

    engine = duel([IRON_FIST])
    foe = engine.state.actors[FOE]
    resisted = printed[0].upper()
    engine._add_modifier(foe, "test:resist_iron_fist_first_type", "damage_resistance", "SET", resisted, "ALL",
                         expires_on=None)
    action = next(row for row in engine.action_catalog.values()
                  if row.owner_id == ME and row.source_definition_id.endswith(".natural.iron_fist"))
    intent = ActionIntent(intent_id="iron-fist-damage-type", decision_id="iron-fist-damage-type",
                          candidate_id="iron-fist-damage-type", state_version=0, actor_id=ME,
                          target_ids=(FOE,))
    ctx = Context(engine=engine, actor=engine.state.actors[ME], action=action, intent=intent,
                  typed=action.parameters.get("typed") or {}, targets=[foe], target=foe)
    chosen = choose_damage_type(ctx, [kind.upper() for kind in printed], [foe])
    assert chosen != resisted
    assert chosen in [kind.upper() for kind in printed]


def test_a_second_pick_from_the_same_printed_list_is_a_different_one():
    """"Choose a second Core Tempering Expression": the first one is neither offered nor taken again, picked or not."""
    from character_creation.feature_choices import menu, picked

    first = "tianxia.path.body_refining.feature.core_tempering_expression"
    second = "tianxia.path.body_refining.feature.second_core_tempering_expression"
    row = {"canonical_id": second, "display_name": "Second Core Tempering Expression"}
    built = resolve([{"canonical_id": first, "display_name": "Core Tempering Expression"}], {first: "blood_furnace"})
    assert "blood_furnace" not in [option["id"] for option in menu([row], built)[0]["options"]]
    with pytest.raises(Exception, match="Choose an offered option"):
        resolve([row], {second: "blood_furnace"}, existing=built)
    assert picked({}, first) != picked({}, second)
