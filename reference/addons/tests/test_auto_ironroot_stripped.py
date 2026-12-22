"""Archived by MAINREDMUSE21 (2026-12-09): the Devour Essence compile test and
the Demon Bone Regeneration turn-start test from APP/tests/test_auto_ironroot.py,
moved unchanged (only the imports above them are new).

STRIPALL moved both owners to reference/addons/, read-only and never imported:
compile_block for "devour_essence" (combat/ext/devour_essence.py, rider lane
C13) and the turn_start_choice hook for "ironroot_demon_bone_regen"
(combat/ext/ironroot_daemonic.py). No live APP code registers either block --
combat/typed_reactions.compile_blocks drops a block no engine compiler owns,
tests/test_automation_truth_plugin_proofs.py asserts the Demon Bone block has
no family and no proof, and the typed Devour Essence record carries no
effects -- so neither test can pass on the live engine. They stay here as
accepted debt until both abilities are restored as typed data.
"""

from tests.test_auto_ironroot import DEMON_SEED_STANCE, DEVOURED_ESSENCE, ME, _bundle, _engine


def test_devour_essence_compiles_as_one_owned_feature_for_its_printed_triggers():
    # Since rider lane C13 the whole ability is combat/ext/devour_essence.py (every printed trigger, Bonus Action on your own turn,
    # Reaction off it, once a round): its compiled feature row replaces the generic drop-to-zero reaction, which answered only the
    # first trigger and always spent the Reaction. Its firing: tests/test_riders_c13.py (Devour Essence tests).
    bundle = _bundle([])
    assert not [r for r in bundle["typed_reactions"] if r["name"] == "Devour Essence"]
    row = next(r for r in bundle["typed_passives"] if r.get("block") == "devour_essence")
    assert row["feature_id"] == "TAL_DAEMONIC_CULTIVATION_DEVOUR_ESSENCE" and row["cl"] == bundle["cl"]


def test_demon_bone_regeneration_heals_at_the_start_of_her_turn_while_hurt_and_seeded():
    bundle = _bundle(["TAL_DAEMONIC_CULTIVATION_DEMON_BONE_REGENERATION"])
    engine = _engine(bundle)
    me = engine.state.actors[ME]
    me.current_hp = max(1, me.maximum_hp - 20)
    me.resources[DEVOURED_ESSENCE] = 2
    engine._apply_condition(me, DEMON_SEED_STANCE, "TEST", me.entity_id, expires_on="END_OF_SOURCE_TURN_AT:999")
    hp_before, essence_before = me.current_hp, me.resources[DEVOURED_ESSENCE]
    engine._system_start_turn()
    assert me.current_hp > hp_before
    assert me.resources[DEVOURED_ESSENCE] == essence_before - 1
