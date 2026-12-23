"""Abilities that change another ability: one table per shape, so a lost upgrade or trigger is caught."""
import pytest

from combat import typed_reactions
from combat.gate2_runtime_models import ActionIntent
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


PLACE, FRAY = "IMBUEMENT_BASE_PLACE_MANDATE", "IMBUEMENT_BASE_FRAY_MANDATE"
IMBUE = T + "imbuement."
PAIRED = IMBUE + "paired_mandate_families#"
COMMAND = IMBUE + "mass_mandate_true_tempering_heavy_light_field#true_tempering_command"
DAGGER = "Bi Shou (Dagger) attack"


def strike(f, who, die, button):
    f.e.state.current_actor_id = who
    ready(f.e)
    script(f.e, [die, 1, 1, 1])  # the attack, then the lowest damage dice
    foe = f.foe if who == ME else f.me
    before, seen = foe.current_hp, len(f.e.events)
    use(f.e, button, foe.entity_id, actor_id=who)
    return before - foe.current_hp, any(e.event_type == "ATTACK_CRITICAL_RESOLVED" and e.payload["critical"] for e in f.e.events[seen:])


@pytest.mark.parametrize("talent, button, die, first, second", [
    (PAIRED + "tempered_equipment", "Temper a weapon", 15, (2, False), (2, False)),
    (PAIRED + "sharpen_and_dull", "Sharpen: extra damage once per turn", 15, (4, False), (0, False)),
    (COMMAND, "Temper a weapon: Hungry Edge", 15, (4, False), (2, False)),
    (PAIRED + "sharpen_and_dull", "Sharpen: critical hits on 19-20", 19, (1, True), (1, True)),
], ids=["temper", "sharpen-damage", "hungry-edge", "sharpen-critical"])
def test_mandate_on_my_dagger(talent, button, die, first, second):
    f = Fight([PLACE, talent], cp=9, qi=9, kit=SHIELD)
    plain = strike(f, ME, 15, DAGGER)[0]
    act(f, "Place Mandate: " + button, ME)
    hits = [strike(f, ME, die, DAGGER) for _ in range(2)]
    assert [(damage - plain, critical) for damage, critical in hits] == [first, second]


def opportunity(dulled):
    f = Fight([FRAY, PAIRED + "sharpen_and_dull"], cp=9, qi=9)
    if dulled:
        act(f, "Fray Mandate: Dull", FOE)
    f.foe.reaction_available = True
    script(f.e, [20, 1, 1])
    intent = ActionIntent(intent_id="i", decision_id="d", candidate_id="c", state_version=f.e.state.state_version, actor_id=ME, target_ids=())
    typed_reactions.opportunity_attack(f.e, f.foe, f.me, intent)
    rolled = [e.payload for e in f.e.events if e.event_type == "DAMAGE_ROLLED"][-1]
    return bool(rolled.get("critical")), rolled["total"]


def test_dulled_weapon_never_crits():
    assert (opportunity(False)[0], opportunity(True)[0]) == (True, False)


@pytest.mark.parametrize("die, damage, slowed", [(1, 5, True), (20, 2, False)], ids=["failed-save", "made-save"])
def test_fray_shocks_and_its_option_needs_a_failed_save(die, damage, slowed):
    f = Fight([FRAY, PAIRED + "lighten_and_burden"], cp=9, qi=9)
    f.e.state.current_actor_id = ME
    ready(f.e)
    script(f.e, [die, *[1] * 5])
    use(f.e, "Fray Mandate: Burden", FOE)
    assert (2000 - f.foe.current_hp, any(m.target_field == "speed_ft" for m in f.foe.modifiers.values())) == (damage, slowed)


def test_qi_written_mandate_outlasts_concentration():
    f = Fight([PLACE, PAIRED + "quicken_and_slow", IMBUE + "qi_written_mandate_automatic_realm_evolution_at_cl_5"], cp=9, qi=9)
    act(f, "Place Mandate: Quicken", ME)
    act(f, "Qi-Written Mandate")
    assert (f.me.concentration, f.pool("qi"), [m.value for m in f.me.modifiers.values() if m.target_field == "speed_ft"]) == (None, 7, [15])
