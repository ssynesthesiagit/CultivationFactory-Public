"""The last Qi subpaths: one table per rule that several abilities share, played in a real fight."""
import pytest

from tests.foundation_fight import *
from tests.h1_support import ActionIntent, duel, give, mechanics
from tests.test_powers_points_masks import choose, conditions
from combat import prefight, typed_executor as T, typed_reactions
from combat.mark_limits import count

QI = "tianxia.subpath.qi."
ARMAMENT = "tianxia.path.qi_cultivation.feature.domain_armament"
ARMAMENTS = [ARMAMENT + part for part in ("", "#manifest", "#move", "#assault", "#guard")] + [ARMAMENT.replace("domain_armament", "domain_armament_link")]
WHIP = "tianxia.talent.water.living_current_water_pressure#water_whip"
QI_POOL = "resource:core.qi"


@pytest.fixture(autouse=True)
def says_yes(monkeypatch):
    """Everybody takes every Reaction and answer offered."""
    monkeypatch.setattr(typed_reactions, "_consent", lambda *a, **k: True)


def own(subpath, *names):
    """These abilities of a subpath, or all of them."""
    start = f"{QI}{subpath}.feature."
    return [start + name for name in names] or [key for key in mechanics() if key.startswith(start) and "#" not in key]


def fight(ids, weapon=None, cl=18, theirs=(), **kw):
    """My abilities, a Domain Armament and a Water technique; `theirs` makes the ally a second foe who owns them."""
    kit = {"kit": {"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon." + weapon, "name": weapon, "quantity": 1}]}}} if weapon else {}
    f = Fight.__new__(Fight)
    f.loud, f.name = False, None
    f.e = duel([*ARMAMENTS, *ids, WHIP], ally_mids=[*ARMAMENTS, *theirs, WHIP], cl=cl, **kit, **kw)
    f.me, f.ally, f.foe = (f.e.state.actors[who] for who in (ME, ALLY, FOE))
    f.ally.team_id = (f.foe if theirs else f.me).team_id
    f.mark = 0
    for actor in (f.me, f.ally, f.foe):
        give(f.e, actor.entity_id, qi=30)
        actor.armor_class = 1
        actor.maximum_hp = actor.current_hp = 2000
    put(f, ME, 3, 6), put(f, FOE, 4, 6), put(f, ALLY, 3, 8)
    return f


def put(f, who, x, y):
    f.e.state.actors[who].position = f.me.position.model_copy(update={"x": x, "y": y})


def legal(f, part, who=ME, target=None, at=None):
    ready(f.e)
    f.e.state.current_actor_id = who
    if QI_POOL in f.e.state.actors[who].resources:
        give(f.e, who, qi=30)
    f.e.state.state_version += 1
    return [c for c in f.e.legal_candidates() if part in c.display_name and target in (None, *c.target_ids)
            and at in (None, c.destination and (c.destination.x, c.destination.y))]


def press(f, part, who=ME, target=None, at=None, dice=()):
    """Press the first button of this name; what it wrote."""
    found = legal(f, part, who, target, at)
    assert found, (part, sorted({c.display_name for c in legal(f, "", who) if not c.display_name.startswith("Move")}))
    c, before = found[0], len(f.e.events)
    script(f.e, [*dice, *[3] * 40])
    f.e.execute_intent(ActionIntent(intent_id=f"i{before}", decision_id=c.decision_id, candidate_id=c.candidate_id, state_version=c.state_version,
                                    actor_id=who, target_ids=c.target_ids or (), destination=c.destination))
    return f.e.events[before:]


def rows(f, target, *effects, by=FOE):
    """`by` does this to the target."""
    action = next(a for a in f.e.action_catalog.values() if a.owner_id == by)
    creature, before = f.e.state.actors[target], len(f.e.events)
    creature.reaction_available = f.me.reaction_available = True
    f.e._active_intent = f._intent(by, target)
    ctx = T.Context(f.e, f.e.state.actors[by], action, None, {"numbers": {"pb": 6, "save_dc": 15, "cl": 18, "key_mod": 4}}, [creature], creature, {})
    T.run_effects(ctx, [{"applies_to": "target", **effect} for effect in effects])
    f.e._active_intent = None
    return f.e.events[before:]


def rite(f, name):
    """Cast before the fight."""
    bundle = next(b for b in f.e.typed_bundle_documents if b.get("actor_id") == ME)
    bundle["prefight"]["picks"] = [o["action_id"] for o in bundle["prefight"]["options"] if name in o["name"]]
    prefight.cast(f.e, f.me, bundle)


def round_passes(f, turns=3):
    for _ in range(turns):
        press(f, "End turn", f.e.state.current_actor_id, dice=[2] * 20)


def bears(creature, word):
    return any(word in name for name in conditions(creature))


def damage(events, target=FOE):
    return [e.payload["damage_type"] for e in events if e.event_type == "DAMAGE_COMMITTED" and target in e.target_ids]


def fields(f, name):
    return [z for z in f.e.state.zones.values() if z.active and name in str(z.trigger_profile.get("name"))]


@pytest.mark.parametrize("ability,weapon,button", [
    (own("formation_breaking_halberd_cultivator", "three_edges_doctrine"), "ji", "through your halberd"),
    (own("heaven_anvil_maul_cultivator", "heaven_anvil_impact"), "da_chui", "through your maul"),
    (own("mountain_cleaving_greatblade_cultivator", "mountain_weight_stroke"), "zhan_ma_dao", "through your greatblade"),
])
def test_a_weapon_carries_a_technique(ability, weapon, button):
    """The technique lands with the weapon's own hit: both damages, one attack roll."""
    f = fight(ability, weapon, cl=11)
    done = press(f, button, target=FOE, dice=[15])
    assert len([e for e in done if e.event_type == "ATTACK_ROLLED"]) == 1
    assert len(damage(done)) >= 2 and f.me.resources[QI_POOL] < 30


@pytest.mark.parametrize("flight", [60, 0])
def test_committed_descent_strikes_before_speed_is_lost_and_lands_safely(flight):
    f = fight(own("mountain_cleaving_greatblade_cultivator", "mountain_weight_stroke", "heaven_weight_descent"), "zhan_ma_dao", cl=14)
    f.me.fly_speed_ft, f.foe.hover = flight, True
    f.foe.position = f.foe.position.model_copy(update={"z": 6})
    done = press(f, "Heaven-Weight Descent", target=FOE, dice=[15])
    assert any(e.event_type == "ATTACK_ROLLED" for e in done) and f.foe.current_hp < 2000
    assert f.e._effective_speed(f.me) == 0 and f.me.position.z == 0 and f.me.current_hp == 2000
    assert not f.e._has_condition(f.me, "condition:typed.prone")


def test_a_line_opens_the_marks_of_everyone_it_crosses(monkeypatch):
    """A line attack is one strike at each creature in it, so what a hit of that weapon leaves is left on all of them."""
    f = fight(own("spear_meridian_cultivator"), "duan_qiang")
    put(f, FOE, 5, 6), put(f, ALLY, 6, 6)
    f.ally.team_id = f.foe.team_id
    press(f, "Long Dragon Thrust", at=(7, 6), dice=[5] * 3)
    assert bears(f.foe, "meridian_gate") and bears(f.ally, "meridian_gate")


def test_a_creature_can_be_the_armament():
    """The Assault moves the creature that serves as the Armament, and the Armament is gone when that creature is."""
    f = fight(own("kite_cultivator", "spirit_kite"), cl=9)
    press(f, "Spirit Kite")
    kite = next(a for a in f.e.state.actors.values() if a.summon)
    press(f, "as your Domain")
    put(f, FOE, 6, 6)
    before = kite.position
    press(f, "Domain Armament: Assault", target=FOE, dice=[15])
    assert kite.position != before and fields(f, "Armament")
    rows(f, kite.entity_id, {"type": "damage", "damage_types": ["force"], "flat": 900})
    assert not fields(f, "Armament")


def test_what_starts_from_an_area_is_measured_from_there(monkeypatch):
    """A ward protects who stands beside the ward, however far away its owner is."""
    f = fight(own("orbiting_shield_warden", "raise_the_orbiting_ward"), cl=8)
    choose(monkeypatch, "ally")
    press(f, "Raise", at=(4, 6))
    put(f, FOE, 12, 12), put(f, ALLY, 5, 6), put(f, ME, 1, 1)
    press(f, "End turn")
    assert bears(f.ally, "ward")


@pytest.mark.parametrize("condition,mode", [("prone", "ADVANTAGE"), ("poisoned", "NORMAL")])
def test_a_save_says_what_it_is_against(condition, mode, monkeypatch):
    """A Layer answers a save against being knocked down, not every save."""
    f = fight(own("orbiting_shield_warden", "raise_the_orbiting_ward", "shield_constellation"), cl=13)
    choose(monkeypatch, "at 4,5", "at 3,5", "at 2,5")
    press(f, "Shield Constellation")
    press(f, "End turn")
    done = rows(f, ME, {"type": "save", "ability": "str", "dc": 15, "on_fail": [{"type": "condition", "condition": condition, "applies_to": "target", "duration": "instant"}], "on_success": []})
    assert next(e for e in done if e.event_type == "SAVE_ROLLED").payload["mode"] == mode


def test_every_bonus_action_can_be_made_free(monkeypatch):
    """Distributed Court gives the Assault without the Bonus Action; the Bonus Action is still there for another."""
    f = fight(own("living_quicksilver_immortal_embryo"))
    f.me.resources["resource:named.quicksilver_mass"] = 2
    press(f, "Divide the Immortal")
    press(f, "Undying Prima")
    round_passes(f), round_passes(f)
    press(f, "Three Bodies, One Immortal: Distr")
    f.me.bonus_action_available = True
    press(f, "Domain Armament: Slashing (free)")
    assert f.me.bonus_action_available


@pytest.mark.parametrize("trigger,sigil,who,shows", [
    ("hostile", "Spark", FOE, lambda f: f.foe.current_hp < 2000),
    ("ally", "Ward", ALLY, lambda f: f.ally.temporary_hp > 0),
    ("hostile", "Spark", ALLY, lambda f: f.ally.current_hp == 2000 and fields(f, "Sigil")),
])
def test_a_trap_waits_for_its_trigger(trigger, sigil, who, shows, monkeypatch):
    """A Sigil goes off for the creature its trigger names, on that creature's turn, and only then."""
    f = fight(own("sigil_scribe"), cl=5)
    choose(monkeypatch, trigger, "An " + trigger, "A " + trigger)
    put(f, ME, 3, 8), put(f, FOE, 12, 12), put(f, ALLY, 12, 2)
    press(f, "Quick Sigil: " + sigil, at=(4, 9))
    put(f, who, 8, 9)
    press(f, "Move to 5,9", who, dice=[1] * 9)
    assert shows(f)


def test_a_cultivator_goes_inside_the_treasure():
    """Inside it you cannot be struck, and you come out beside it, wherever it hangs."""
    f = fight(own("soul_bound_artifact_cultivator"), cl=10)
    press(f, "Domain Armament", at=(9, 5))
    press(f, "Enter the Treasure: your floating")
    assert bears(f.me, "in_treasure") and not legal(f, "Unarmed Strike", FOE, ME)
    treasure = fields(f, "Armament")[0].center
    press(f, "Manifest")
    assert not bears(f.me, "in_treasure") and max(abs(f.me.position.x - treasure.x), abs(f.me.position.y - treasure.y)) <= 1


@pytest.mark.parametrize("anchor,returns", [(True, True), (False, False)])
def test_a_soul_returns_only_to_a_standing_anchor(anchor, returns, monkeypatch):
    """Death inside the Anchor's reach becomes an absence; the Anchor broken meanwhile, there is nothing to return to."""
    f = fight(own("samsara_wheel_cultivator"), cl=14)
    rite(f, "Soul Returns")
    f.me.resources["resource:named.life_echo"], f.me.current_hp = 4, 1
    press(f, "Unarmed Strike", FOE, ME, dice=[15])
    if not anchor:
        fields(f, "Anchor")[0].active = False
    round_passes(f)
    assert (f.me.current_hp > 0) is returns


def test_a_noted_pull_can_be_undone(monkeypatch):
    """What an enemy did is remembered as it happened, so it can be walked back at the start of the next turn."""
    f = fight(own("samsara_wheel_cultivator", "karmic_return"), cl=14, theirs=[WHIP])
    put(f, ALLY, 5, 6), put(f, FOE, 12, 12)
    press(f, "Karmic Return: A powered", target=ALLY)
    choose(monkeypatch, "Reverse", "push becomes", "Pull")
    before = f.me.position
    press(f, "Water Whip", ALLY, ME, dice=[15])
    pulled = f.me.position
    round_passes(f)
    assert pulled != before == f.me.position


@pytest.mark.parametrize("empty,gone", [("its Domain Armament", True), ("Empty the Meridian", False)])
def test_a_touch_shuts_what_was_chosen(empty, gone, monkeypatch):
    """The Empty Palm silences the target's Armament or its meridians, whichever its user picks."""
    f = fight(own("void_touched_cultivator"), theirs=[ARMAMENT])
    press(f, "Domain Armament", ALLY, at=(3, 9))
    put(f, ME, 3, 7)
    choose(monkeypatch, empty)
    press(f, "Empty Palm", target=ALLY, dice=[18, 2, 2, 2, 2])
    assert bears(f.ally, "armament_hollowed") is gone


def test_all_strains_share_one_count():
    """Three Stages are three Stages, whichever Strains they are."""
    f = fight(own("venomous_poison_cultivator"))
    for strain in ("Frost", "Blood", "Bone", "Mind"):
        rows(f, FOE, {"type": "mark", "mark": strain + " Venom Stage", "stacking": {"cap": 3, "shared": "Venom Stage"}, "duration": {"kind": "until_removed"}}, by=ME)
    assert count(f.e, f.me, f.foe, "venom stage") == 3


@pytest.mark.parametrize("cup,given", [("Clear", "blinded"), ("Recenter", "prone")])
def test_a_remedy_answers_the_condition_it_names(cup, given, monkeypatch):
    """The Reaction names the conditions it can lift, and lifts those of the ally it is served to."""
    f = fight(own("tea_sage_cultivator"))
    choose(monkeypatch, cup)
    rows(f, ALLY, {"type": "condition", "condition": given, "duration": "one_minute"})
    assert given not in conditions(f.ally)


def test_a_contract_holds_a_foe_from_before_the_fight(monkeypatch):
    """A rite may bind an enemy: its breach is counted when that enemy strikes, and the claim takes what was pledged."""
    f = fight(own("soul_collateral_contract_cultivator"))
    choose(monkeypatch, "Its Hit Points")
    rite(f, "Sign")
    assert bears(f.foe, "contract_minor")
    press(f, "Unarmed Strike", FOE, ME, dice=[20, 5, 5])
    before = f.foe.current_hp
    press(f, "Foreclose Minor", target=FOE)
    assert f.foe.current_hp < before


def test_a_free_answer_leaves_the_reaction(monkeypatch):
    """The Great Wheel answers the drop to 0 Hit Points and costs no Reaction."""
    f = fight(own("samsara_wheel_cultivator"))
    press(f, "Ten Thousand Lives")
    f.me.resources["resource:named.life_echo"], f.me.current_hp = 4, 1
    choose(monkeypatch, "Great Wheel")
    press(f, "Unarmed Strike", FOE, ME, dice=[15])
    assert f.me.current_hp > 0 and f.me.reaction_available
