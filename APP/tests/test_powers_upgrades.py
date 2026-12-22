"""Abilities that change another ability: one table per shape, so a lost upgrade or trigger is caught."""
import pytest

from combat import typed_reactions
from tests.foundation_fight import Fight
from tests.h1_support import FOE, ME, ready, script, use

T = "tianxia.talent."
SHIELD = {"starting_kit": {"items": [
    {"item_id": "tianxia.mortal.armor.shield", "name": "Shield", "quantity": 1},
    {"item_id": "tianxia.mortal.weapon.bi_shou", "name": "Bi Shou (Dagger)", "quantity": 1}]}}
FACE = T + "shield.projected_shield_face_returning_shield_disc#projected_shield_face"
NULL = "insight.null-script-adept"
RETURN = T + "void.core_void_nullification#return_to_zero"
REVERSAL = T + "void.sovereign_erasure_arts#cause_emptying_reversal"
VOICE = "insight.voice-that-carries"
CRIES = T + "warleader.core_shouts_morale_miracles#"
SPEECHES = T + "warleader.rallying_speech_harangue_rousing_claxon_shouts_expend_focus_1_sr_per_ally#"
WRESTLING = "insight.wrestling-body-adept"
LEDGER = T + "fate.words#marked_by_the_ledger"
FLASH = T + "athletics.flash_step_motion"


def act(f, name, target=None):
    f.e.state.current_actor_id = ME
    ready(f.e)
    script(f.e, [1] * 8)  # a save or a contest against me fails
    use(f.e, name, target)


@pytest.mark.parametrize("extra, used", [([], False), ([FACE], True)], ids=["cover-ally", "projected-face"])
def test_upgraded_reaction_reaches_an_ally_15_ft_away(extra, used):
    f = Fight(["TAL_SHIELD_COVER_ALLY", *extra], kit=SHIELD)
    f.ally.position = f.ally.position.model_copy(update={"y": 9})
    typed_reactions.on_attacked(f.e, f.foe, f.ally, {"attack_bonus": 5, "reach_ft": 30})
    assert (not f.me.reaction_available, any(m.value == 2 for m in f.ally.modifiers.values())) == (used, used)


@pytest.mark.parametrize("ability, name, before, after", [
    (RETURN, "Return to Zero", 60, 90),
    (REVERSAL, "Cause-Emptying Reversal", 90, 120),
], ids=["return-to-zero", "cause-emptying"])
def test_upgraded_reaction_range(ability, name, before, after):
    def reach(ids):
        f = Fight(ids, cp=20, stamina=20)
        return next(r["range_ft"] for r in f.e.typed_reaction_rows[ME] if name in r["name"])

    assert (reach([ability]), reach([ability, NULL])) == (before, after)


@pytest.mark.parametrize("shout", [
    "WARLEADER_BASE_FIERCE_SHOUT", T + "warleader.call_attention_shout", T + "warleader.focusing_cry_shout_expend_focus",
    T + "warleader.frightful_roar_shout_expend_focus", CRIES + "darklands_cry", CRIES + "recall_spirit",
    CRIES + "thunder_banner_cry", SPEECHES + "harangue", SPEECHES + "rallying_speech", SPEECHES + "rousing_claxon",
], ids=lambda k: k.rsplit(".", 1)[-1].rsplit("#", 1)[-1])
def test_upgraded_shout_area(shout):
    def area(ids):
        f = Fight(ids, qi=9, cp=9, focus=1)
        return next(a.parameters["typed"]["area"] for key, a in f.e.action_catalog.items()
                    if a.owner_id == ME and key.endswith("." + shout))

    plain, wider = area([shout]), area([shout, VOICE])
    assert wider == {**plain, "size_ft": 20}  # who it affects stays as built
    assert plain["size_ft"] == 15


@pytest.mark.parametrize("ids, damage", [([], 0), ([WRESTLING], 4)], ids=["plain", "wrestling-body"])
def test_damage_on_a_grapple(ids, damage):
    f = Fight(ids)
    act(f, "Grapple", FOE)
    assert (2000 - f.foe.current_hp, any("grappled" in str(c) for c in f.foe.conditions)) == (damage, True)


def test_chosen_check_takes_disadvantage():
    f = Fight([LEDGER], qi=9, cp=9)
    act(f, "Marked by the Ledger", FOE)
    modes = [c.data["rule"]["check_mode"] for c in f.foe.conditions.values() if "check_mode" in c.data.get("rule", {})]
    assert modes == [{"STR": "DISADVANTAGE"}]  # nobody answers the question here, so the first option


@pytest.mark.parametrize("pools, button, spent", [
    ({"focus": 1}, "Flash Step to 7,6", ("focus", 0)),
    ({"cp": 3, "focus": 0}, "Flash Step (3 Qi) to 7,6", ("qi", 0)),
], ids=["focus", "cp"])
def test_teleport_for_focus_or_cp(pools, button, spent):
    f = Fight([FLASH], **pools)
    f.foe.position = f.foe.position.model_copy(update={"x": 8})
    act(f, button)
    assert ((f.me.position.x, f.me.position.y), f.pool(spent[0])) == ((7, 6), spent[1])
