"""Group E powers, one table per shape. Attack die 15; every other scripted die is a 1 unless a row says otherwise."""
import pytest

from combat import needle
from combat.gate2_runtime_models import ActionIntent
from tests.foundation_fight import Fight, picking
from tests.h1_support import FOE, ME, ready, script, use

T = "tianxia.talent."
WAX = T + "wax."
HIT = [15] + [1] * 12
RANGED = [15] + HIT  # beside the foe a ranged attack rolls two d20s
SCALD, KINDLE, SEAL, MOLD = "WAX_BASE_SCALDING_WAX", "WAX_BASE_KINDLE_WAX", "TAL_WAX_PRESS_SEAL", "TAL_WAX_MOLD_WAX"
ESSENCE = "resource:named.devoured_essence"


def press(f, name, dice=HIT, target=FOE, at=None):
    f.e.state.current_actor_id = ME
    ready(f.e)
    script(f.e, list(dice))
    if at is None:
        use(f.e, name, target)
        return
    c = next(c for c in f.e.legal_candidates() if c.display_name.split(" at ")[0] == name and c.destination and (c.destination.x, c.destination.y) == at)
    f.e.execute_intent(ActionIntent(intent_id="z%d" % f.e.state.state_version, decision_id=c.decision_id, candidate_id=c.candidate_id,
                                    state_version=c.state_version, actor_id=ME, target_ids=c.target_ids, destination=c.destination))


def buttons(f, word):
    ready(f.e)
    f.e.state.current_actor_id = ME
    return sorted({c.display_name.split(" at ")[0] for c in f.e.legal_candidates() if word in c.display_name})


def pick(monkeypatch, word=""):
    """Answer each choice with the first option whose label has the word; return what was asked."""
    asked = []

    def ask(*a, **k):
        labels = k.get("labels") or {}
        asked.append((k.get("name"), labels))
        return [next((key for key in a[5] if word and word in str(labels.get(key, key))), a[5][0])]

    monkeypatch.setattr(needle, "ask", ask)
    return asked


def here(f, who, dx=0):
    return (who.position.x + dx, who.position.y)


def marked(actor, word):
    return any(word in c.condition_id.lower().replace(" ", "_") for c in actor.conditions.values())


def walls(f):
    return [(z.trigger_profile["wall"], len(z.affected_cells)) for z in f.e.state.zones.values() if z.trigger_profile.get("wall")]


def lost(f, hp):
    return hp - f.foe.current_hp


# Scalding Wax: 2d8 + 2 at CL 9 and Impressed, then one chosen extra.
@pytest.mark.parametrize("choice, read, expected", [
    ("Slow", lambda f: f.e._effective_speed(f.foe), 20),
    ("Soft Wax", lambda f: len(f.e.state.zones), 1),
    ("already Impressed", lambda f: 2000 - f.foe.current_hp, 4),  # not Impressed yet: no extra Fire
])
def test_scalding_wax(monkeypatch, choice, read, expected):
    pick(monkeypatch, choice)
    f = Fight([SCALD], cl=9, qi=9)
    press(f, "Scalding Wax", dice=RANGED)
    assert read(f) == expected and marked(f.foe, "impressed")


def test_scalding_wax_fire_on_an_impressed_foe(monkeypatch):
    pick(monkeypatch, "already Impressed")
    f = Fight([SCALD], cl=9, qi=9)
    press(f, "Scalding Wax", dice=RANGED)
    f.next_round()
    hp = f.foe.current_hp
    press(f, "Scalding Wax", dice=RANGED)
    assert lost(f, hp) == 8


@pytest.mark.parametrize("cl, fire", [(3, 3), (9, 4), (19, 6), (20, 7)])  # the dice rolled as ones, plus the key modifier 2
def test_scalding_wax_by_level(monkeypatch, cl, fire):
    pick(monkeypatch, "Slow")
    f = Fight([SCALD], cl=cl, qi=9)
    press(f, "Scalding Wax", dice=RANGED)
    assert 2000 - f.foe.current_hp == fire


# Kindle Wax spends a Wax Seal; with none on the field there is no button.
@pytest.mark.parametrize("option, target, read", [
    ("Release Seal (enemy)", FOE, lambda f: 2000 - f.foe.current_hp == 6),
    ("Release Seal (ally)", "ally", lambda f: f.ally.temporary_hp == 10),
    ("Candleflare", FOE, lambda f: f.foe.current_hp < 2000),
    ("Smoke Puff", FOE, lambda f: len(f.e.state.zones) == 1),
])
def test_kindle_wax(monkeypatch, option, target, read):
    pick(monkeypatch)
    f = Fight([KINDLE, SEAL], cl=9, qi=9)
    assert not buttons(f, "Kindle")
    target = f.ally.entity_id if target == "ally" else target
    seal = next(b for b in buttons(f, "Press Seal") if ("ally" in b) == (target != FOE))
    press(f, seal, target=target)
    holder = f.e.state.actors[target]
    assert marked(holder, "wax_seal")
    f.next_round()
    press(f, "Kindle Wax: " + option, target=target, dice=[1] * 8)
    assert read(f) and not marked(holder, "wax_seal")


# Mold Wax walls, plain and with the talents that change them (CL, talents, squares, cover, hit points).
@pytest.mark.parametrize("cl, talents, option, squares, cover, hp, immune, qi_left", [
    (9, [], "Set Shape", 4, None, "10+3*cl", False, 8),
    (3, ["wax_rampart_mold_talent"], "Set Shape", 2, True, "10+3*cl+2*cl", False, 8),
    (9, ["wax_rampart_mold_talent"], "Set Shape", 4, "three_quarters", "10+3*cl+2*cl", False, 8),
    (9, ["palace_raised_from_one_drip_effigy_of_the_absent_unmelting_scripture_sealed_archive#unmelting_scripture"],
     "Set Shape + Unmelting Scripture", 4, None, "10+3*cl", True, 7),
])
def test_wax_walls(monkeypatch, cl, talents, option, squares, cover, hp, immune, qi_left):
    pick(monkeypatch)
    f = Fight([MOLD, *(WAX + t for t in talents)], cl=cl, qi=9)
    press(f, "Mold Wax: " + option, at=here(f, f.foe, 2))
    (wall, cells), = walls(f)
    assert cells == squares and f.me.resources["resource:core.qi"] == qi_left
    assert wall.get("cover") == cover and wall["object"]["hp"] == hp
    assert ("FIRE" in str(wall["object"]["immune"]).upper()) == immune


def test_molten_snare(monkeypatch):
    pick(monkeypatch)
    f = Fight([MOLD, WAX + "molten_snare_mold_talent"], cl=9, qi=9)
    press(f, "Mold Wax: Soft Spread + Molten Snare", at=here(f, f.foe), dice=[1] * 12)
    hp = f.foe.current_hp
    f.e.state.current_actor_id = FOE
    script(f.e, [1] * 12)
    f.e._system_start_turn()  # the foe starts its turn in the wax
    assert f.me.resources["resource:core.qi"] == 7 and lost(f, hp) == 4


# Upgrades that add a condition or a benefit to an ability already on the sheet.
def test_clinging_lock(monkeypatch):
    pick(monkeypatch)
    f = Fight([SEAL, KINDLE, WAX + "clinging_lock_seal_augment", "TAL_WAX_CLINGING_SEAL"], cl=9, qi=9)
    may = lambda: {name for name in ("Dash", "Disengage") for row in f.e.legal_candidates() if row.display_name == name}
    press(f, "Press Seal: Clinging Seal + Clinging Lock", dice=[1] * 12)
    assert f.e._effective_speed(f.foe) == 15 and f.me.resources["resource:core.qi"] == 7
    ready(f.e)
    f.e.state.current_actor_id, f.foe.action_available = FOE, True
    assert not may()
    f.e.state.current_actor_id = ME
    f.next_round()
    press(f, "Kindle Wax: Release Seal (enemy)", dice=[1] * 8)  # the seal burns away, and what it held with it
    ready(f.e)
    f.e.state.current_actor_id, f.foe.action_available = FOE, True
    assert f.e._effective_speed(f.foe) == 30 and may() == {"Dash", "Disengage"}


@pytest.mark.parametrize("base, button", [("TAL_WAX_SEAL_WOUND", "Seal Wound"), ("TAL_WAX_WAXEN_SHELL", "Waxen Shell")])
def test_medicinal_wax(monkeypatch, base, button):
    asked = pick(monkeypatch)
    f = Fight([base, WAX + "medicinal_wax_augment"], cl=9, qi=9)
    press(f, button, target=ME)
    assert f.me.temporary_hp > 0 and asked


def test_wax_attendants():
    f = Fight([WAX + "procession_of_wax_attendants_effigy_talent"], cl=9, qi=9)
    press(f, "Procession of Wax Attendants", target=None)
    made = [a for a in f.e.state.actors.values() if a.summon]
    assert [(a.armor_class, a.maximum_hp) for a in made] == [(17, 27)] * 3


# Dune Bank answers an attack only beside the owner's sand.
BANK = T + "sand.dune_bank_reaction_when_you_ally_within_5_ft_of_sand_terrain_is_attacked_0_cp"


@pytest.mark.parametrize("sand, spent, taken", [(True, True, False), (False, False, True)])
def test_dune_bank(monkeypatch, sand, spent, taken):
    pick(monkeypatch)
    f = Fight(["SAND_BASE_GATHER_SAND", BANK], cl=9, qi=9)
    if sand:
        press(f, "Gather Sand: Action, conjured", at=here(f, f.me), target=None)
        f.next_round()
    ready(f.e)
    f.e.state.current_actor_id = FOE
    hit = next(c for c in f.e.legal_candidates() if ME in (c.target_ids or ()) and c.display_name == "Unarmed Strike")
    f.me.reaction_available, hp = True, f.me.current_hp
    script(f.e, [12, 4, 4, 4])
    f.e.execute_intent(ActionIntent(intent_id="q", decision_id=hit.decision_id, candidate_id=hit.candidate_id,
                                    state_version=hit.state_version, actor_id=FOE, target_ids=hit.target_ids))
    assert (not f.me.reaction_available) == spent and (f.me.current_hp < hp) == taken


# Corpse-Lamellar Shell adds PB to Lamellar Flow from CL 5.
FORBIDDEN = T + "equipment.forbidden_armaments_branches_carry_corruption_sect_consequences"
VEST = {"starting_kit": {"items": [{"item_id": "tianxia.mortal.armor.light_lamellar_vest", "name": "Light Lamellar Vest", "quantity": 1}]}}


@pytest.mark.parametrize("cl, talents, kit, taken", [(9, [], VEST, 5), (9, [FORBIDDEN], VEST, 1), (3, [FORBIDDEN], VEST, 5), (9, [], None, 24)])
def test_corpse_lamellar(monkeypatch, cl, talents, kit, taken):
    pick(monkeypatch)
    f = Fight([T + "equipment.lamellar_flow_guard", *talents], cl=cl, qi=9, kit=kit)
    hp = f.me.current_hp
    f.foe_hits(damage=24, kind="SLASHING")
    assert hp - f.me.current_hp == taken


# Biting Wheel Kata: a 15-foot step after a Hewing Strike hit.
AXE = {"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon.fu", "name": "Fu (Short Axe)", "quantity": 1}]}}
WHEEL = T + "axes.law_of_the_falling_tree_biting_wheel_kata_hew"


@pytest.mark.parametrize("talents, offered", [([WHEEL], True), ([], False)])
def test_biting_wheel(monkeypatch, talents, offered):
    asked = pick(monkeypatch)
    f = Fight(["TAL_AXES_HEWING_STRIKE", *talents], cl=9, qi=9, kit=AXE)
    press(f, "Fu (Short Axe) attack: Hewing Strike: Hamper")
    steps = [labels for name, labels in asked if name == "Biting Wheel Kata"]
    assert bool(steps) == offered and (not offered or any("15 feet" in str(v) for v in steps[0].values()))


# Consume Fear, Refine Command changes Dread Appetite.
DREAD = T + "daemonic_cultivation.black_claw_manifestation_dread_appetite_demon_mark#dread_appetite"
CONSUME = T + "daemonic_cultivation.consume_fear_profane_breakthrough_pressure_demon_court_retainer#consume_fear_refine_command"


@pytest.mark.parametrize("talents, gained", [([], 0), ([CONSUME], 1)])
def test_consume_fear(monkeypatch, talents, gained):
    pick(monkeypatch, "Reactions")

    def essence_after_frighten(ids):
        f = Fight(ids, cl=9, qi=9)
        f.me.resource_maximums.setdefault(ESSENCE, 9)
        f.me.resources[ESSENCE] = 2
        press(f, "Demon Seed", target=ME)
        press(f, "Dread Appetite", dice=[1] * 8)
        return f

    plain, f = essence_after_frighten([DREAD]), essence_after_frighten([DREAD, *talents])
    assert f.me.resources[ESSENCE] - plain.me.resources[ESSENCE] == gained
    f.next_round()
    f.foe.reaction_available = True
    press(f, "Dread Appetite", dice=[1] * 8)
    assert marked(f.foe, "reaction_denied") == bool(talents)


def test_splitting_step_leaves_a_second_enemy_without_provoking():
    f = Fight(["TAL_AXES_HEWING_STRIKE", T + "axes.splitting_step_low_chop_movement_hew#splitting_step"], kit=AXE)
    f.ally.team_id = f.foe.team_id
    with picking("Splitting Step", "Walk to 3,5"):
        f.me_hits("Fu (Short Axe) attack: Hewing Strike: Hamper")
    assert here(f, f.me) == (3, 5) and f.ally.reaction_available
