"""Shared rules of Formations, Qiweaving, Imbuement and the other inscribed arts: one test per rule, one row per printed case."""
import pytest

from combat import zones
from combat.factory_compiler import with_added
from tests.foundation_fight import *
from tests.test_powers_ue_force import offered, press

RETUNE = "tianxia.talent.qiweaving.foundation_weave_arts#retune_current"
BASE = ["FORMATIONS_BASE_" + name for name in ("SET_ARRAY", "COLLAPSE_ARRAY", "LOCKING_GATE", "VEILED_ROAD", "KILLING_LINE")]


def find(tail):
    return next(key for key in mechanics() if key.endswith(tail))


def lay(pattern, *ids, at="4,6", cl=10):
    f = Fight([*BASE, *ids], cl=cl, qi=30)
    press(f, "Set Array: " + pattern, at=" at " + at)
    return f


def test_an_area_plays_by_its_owners_pattern():
    """One area: the laid pattern decides its rule, its Pulse and whom it slows; collapsing it takes all of that away."""
    for pattern, slowed in (("Locking Gate", True), ("Killing Line", False)):
        f = lay(pattern)
        assert (bool(zones.difficult_cells(f.e, f.foe)), bool(zones.difficult_cells(f.e, f.ally))) == (slowed, False)
        assert offered(f, pattern, target=FOE) and not offered(f, "Veiled Road", target=ALLY)
        press(f, "Collapse")
        assert not zones.owned(f.e, f.me, "array") and not offered(f, pattern, target=FOE)


def test_a_pulse_reaches_only_creatures_in_the_area():
    for at, reached in (("4,6", True), ("12,6", False)):
        assert bool(offered(lay("Killing Line", at=at), "Killing Line", target=FOE)) == reached


@pytest.mark.parametrize("pattern, mark", [("Binding Array", "pulsed_binding_array"), ("Sealing Gate", "pulsed_sealing_gate")])
def test_pulse_array_sets_off_a_learned_pattern(pattern, mark):
    """Formations, Pulse Array: whatever pattern stands answers it, a learned one like the first three."""
    f = lay(pattern, "FORMATIONS_BASE_PULSE_ARRAY", *[key for key in mechanics() if "#" + pattern.lower().replace(" ", "_") in key])
    press(f, "Pulse Array", [2] * 4)
    assert any(mark in c for c in f.me.conditions)


def test_a_talent_makes_the_same_area_wider():
    """Expanded Geometry: 5 ft more on a size that already grows by CL."""
    sizes = [zones.owned(f.e, f.me, "array")[0].trigger_profile["size_ft"]
             for f in (lay("Killing Line"), lay("Killing Line", find("expanded_geometry_node_up_to_2")))]
    assert sizes[1] - sizes[0] == 5


def test_everyone_standing_in_my_area_gets_its_button():
    """Formation Step: an ally in the array may use it, one outside may not, and it lands inside the array."""
    for at, lent in (("4,6", True), ("12,6", False)):
        f = lay("Killing Line", find("#formation_step"), at=at)
        f.e.state.current_actor_id = ALLY
        f.ally.action_available = f.ally.bonus_action_available = True
        steps = [(c.destination.x, c.destination.y) for c in f.e.legal_candidates() if "Formation Step" in c.display_name]
        assert bool(steps) == lent and set(steps) <= {(p.x, p.y) for p in zones.owned(f.e, f.me, "array")[0].affected_cells}


def test_a_rule_on_repeated_saves_spares_the_first():
    """Binding Array: Disadvantage on saves against the hold only while already held by it."""
    f = lay("Binding Array", find("#binding_array"))
    modes = []
    for _ in range(2):
        mark = len(f.e.events)
        press(f, "Binding Array", [2, 2], target=FOE)
        modes += [e.payload["mode"] for e in f.e.events[mark:] if e.event_type == "SAVE_ROLLED"]
        f.me.conditions = {key: held for key, held in f.me.conditions.items() if "pulsed" not in held.condition_id}  # a later turn
    assert modes == ["NORMAL", "DISADVANTAGE"]


def test_retune_takes_a_type_another_aspect_deals():
    for more, kinds in (([], None), (["ICE_BASE_SHARD_NEEDLE"], "COLD")):
        f = Fight([RETUNE, "FIRE_BASE_IGNITE", *more], cl=10, qi=30)
        assert bool(offered(f, "Push Target + Retune")) == bool(kinds)
        if kinds:
            mark = len(f.e.events)
            press(f, "Push Target + Retune", [15, 15, 5, 5, 5, 5], target=FOE)
            assert [e.payload["damage_type"] for e in f.e.events[mark:] if e.event_type == "DAMAGE_COMMITTED"] == [kinds]


def test_a_technique_is_beaten_as_it_is_cast():
    """Formation Devours Technique: the check decides; a win here cuts the damage, a loss leaves it whole."""
    lost = []
    for check in (18, 6):
        e = duel([*BASE, find("#formation_devours_technique")], ally_mids=["FIRE_BASE_IGNITE"], cl=17)
        caster, me = e.state.actors[ALLY], e.state.actors[ME]
        caster.team_id, me.maximum_hp, me.current_hp = "team:b", 1000, 1000
        give(e, ME, qi=30), give(e, ALLY, qi=30)
        use(e, next(c.display_name for c in e.legal_candidates() if c.display_name.startswith("Set Array: Killing Line at 3,6")))
        caster.position = caster.position.model_copy(update={"x": 12, "y": 6})
        ready(e); e.state.current_actor_id = ALLY
        e.state.initiative_order = [ALLY, ME, FOE]  # no other foe acts before its own turn
        script(e, [check] + [18] * 13)
        use(e, next(c.display_name for c in e.legal_candidates() if "Push Target" in c.display_name and ME in c.target_ids), ME, actor_id=ALLY)
        lost.append(1000 - me.current_hp)
    assert lost[0] < lost[1]


def test_a_borrowed_choice_lasts_as_its_new_ability_prints():
    """The Court's Mandates last one minute without Concentration; a Mandate that hinders Concentration saves still does."""
    records = mechanics()
    rows = str(with_added([key for key in records if key.startswith(("tianxia.talent.imbuement", "IMBUEMENT"))], records, 20)
               ["tianxia.talent.imbuement.court_of_ten_thousand_mandates_domain"])
    assert "'duration': 'one_minute'" in rows and "'duration': 'concentration'" not in rows
    assert "'kind': 'concentration'" in rows and "'kind': 'one_minute'" not in rows.replace("'duration': {'kind': 'one_minute'}", "")
