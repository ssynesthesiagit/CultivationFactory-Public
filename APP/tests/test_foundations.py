"""Foundation sheets, growth, printed dice and ally benefits at the table."""
import pytest

from combat import table_advance
from combat.factory_compiler import compile_character
from non_aspect_authority import foundation_mechanics as fm
from non_aspect_authority.foundation_features import features_for_stage, owned_features
from path_keys import PATHS
from stage2.formulas import evaluate_formula
from tests import foundation_table_support as at_table, worker2_support as crew
from tests.foundation_fight import ME, Fight, _fighter, mechanics
from tests.h1_support import sheet

BOOK = fm.verified_foundation_records()
FID = "sword_bones_v0_2B"


@pytest.mark.parametrize("fid", BOOK)
def test_everything_a_page_prints_is_in_the_fight_or_on_the_sheet(fid):
    there, printed = _fighter(Fight(fid, "Perfected")), features_for_stage(fid, "Perfected")
    body = fm.resolve_initial_foundation_mechanics(BOOK[fid], list(PATHS), cl=15)
    pools = body["resource_modifiers"]
    numbers = {row["feature_name"] for row in (*body["hp_maximum_modifiers"], *pools)}
    assert [r["name"] for r in printed if r["id"] not in there and r["name"] not in numbers and not mechanics()[r["id"]].get("upgrades")] == []
    effects = [r["fields"].get("Effect", "") for r in printed]
    gains = [text for text in effects if text.startswith("Your maximum Hit Points increase by")]
    assert sum(evaluate_formula(m["formula"]["root"], {"pb": 5}).value for m in body["hp_maximum_modifiers"]) == sum(10 if "by twice" in text else 5 for text in gains)
    assert bool(pools) == any(text.startswith("Your maximum CP increases by your Proficiency Bonus.") for text in effects)


def test_a_foundation_grows_with_its_bearer_and_is_silent_while_strained():
    """Refined from level 10, Perfected from 15, each stage on top of the last; a strained Foundation gives a fight nothing."""
    owned = [[r["name"] for r in owned_features({"identity": {"cultivation_level": cl}, "foundation": {"foundation_id": FID, "stage": "Awakened"}})] for cl in (9, 10, 15)]
    assert owned == [[r["name"] for r in features_for_stage(FID, stage)] for stage in ("Awakened", "Refined", "Perfected")]
    assert len(owned[0]) < len(owned[1]) < len(owned[2])
    doc = {**sheet([], cl=9), "foundation": {"foundation_id": FID, "stage": "Awakened", "resource": {
        "name": "Severance Edge", "resource_id": "foundation.resource." + FID, "maximum": 1, "current": 1}}}
    whole, strained = (str(compile_character(table_advance.apply(doc, {**table_advance.normalized({}), "foundation_status": status}), actor_id=ME))
                       for status in ("", "strained"))
    assert "sheath_bone_guard" in whole and "sheath_bone_guard" not in strained


GUARD, BLOW = "guard", "blow"


@pytest.mark.parametrize("fid, stage, act, kind, points", [
    ("sword_bones_v0_2B", "Awakened", GUARD, "FIRE", 14), ("sword_bones_v0_2B", "Refined", GUARD, "FIRE", 18),
    ("heavy_gold_body_v0_2C", "Awakened", GUARD, "FIRE", 14), ("heavy_gold_body_v0_2C", "Awakened", GUARD, "NECROTIC", 18),
    ("nine_red_gates_body_v0_2D", "Awakened", GUARD, "FIRE", 14), ("ash_born_remnant_core_v0_2B", "Awakened", GUARD, "FIRE", 18),
    ("black_seam_second_skin_v0_2B", "Awakened", GUARD, "FIRE", 14),
    ("sword_bones_v0_2B", "Awakened", BLOW, None, 12), ("sword_bones_v0_2B", "Refined", BLOW, None, 16),
    ("heavy_gold_body_v0_2C", "Awakened", BLOW, None, 12), ("nine_red_gates_body_v0_2D", "Awakened", BLOW, None, 12),
    ("black_seam_second_skin_v0_2B", "Awakened", BLOW, None, 12), ("ash_born_remnant_core_v0_2B", "Awakened", BLOW, None, 12)])
def test_a_point_buys_the_printed_dice(fid, stage, act, kind, points):
    """A guard takes one die per point of PB (4 here) + the key ability (2) off the damage; a blow adds one die per point of PB. Every such die rolls 3."""
    taken = []
    for held in (0, 1):
        f = Fight(fid, stage)
        f.e.roller._die = lambda sides, r=f.e.roller: (3, r.counter)
        f.me.resources[f._pool()] = held
        f.foe_hits(24, kind) if act is GUARD else f.me_hits()
        taken.append(f.me.maximum_hp - f.me.current_hp if act is GUARD else 2000 - f.foe.current_hp)
    assert abs(taken[1] - taken[0]) == points


def test_a_boon_for_an_ally_goes_to_the_ally(tmp_path):
    """Still Lake Breath at the table: the ally gains the temporary Hit Points and the Advantage, its maker neither."""
    combat, table, mid = at_table.setup(tmp_path, "mirror", initial=1)
    crew.turn(table, mid, crew.OWNER)
    at_table.use(combat, table, mid, "Still Lake Breath", crew.ALLY)
    actors = crew.reload(tmp_path, mid).state.actors
    better = {who: [c.data["rule"]["save_against"]["mode"] for c in actors[who].conditions.values() if c.condition_id == "condition:typed.save_against"]
              for who in (crew.ALLY, crew.OWNER)}
    assert (actors[crew.ALLY].temporary_hp, actors[crew.OWNER].temporary_hp) == (6, 0) and better == {crew.ALLY: ["ADVANTAGE"], crew.OWNER: []}
