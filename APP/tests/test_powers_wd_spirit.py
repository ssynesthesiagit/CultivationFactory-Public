"""The Spirit traditions' features in a fight: one test per shared rule they run on, each with what must not happen."""
from combat import mark_limits, typed_reactions
from tests.foundation_fight import *
from tests.test_powers_answers import declared
from tests.test_powers_path_spirit import buttons, has, press

S = "tianxia.tradition.spirit."
SPIKE = "tianxia.path.spirit_awakening.feature.mind_spike"
STRING, WICK = "Choreography String", "Soul-Wick Mark"


def fight(tradition, *names, cl=20, also=(), **kw):
    f = Fight([f"{S}{tradition}.feature.{name}" for name in names] + list(also), cl=cl, primary="Resonance", **kw)
    for pool in f.me.resources:
        if "resource:named." in pool: f.me.resources[pool] = 2
    return f


def mark(f, name, times=1, who=FOE):
    for _ in range(times):
        f._give(who, {"type": "mark", "mark": name, "applies_to": "target", **({"stacking": 3} if name in (STRING, WICK) else {})})


def turn_start(f, who):
    f.e.state.current_actor_id = who
    typed_reactions.on_turn_start(f.e, f.e.state.actors[who])


def named(f, who, name):
    return any(name in c.condition_id for c in f.e.state.actors[who].conditions.values())


def lost(f, act):
    before = f.foe.current_hp
    act()
    return before - f.foe.current_hp


def test_counted_marks():
    """A power that asks for two or three marks on one creature is offered at that number, not below."""
    for tradition, feature, name, need, button, state in (
            ("soulstring_dancer", "dance_of_borrowed_limbs", STRING, 2, "Dance of Borrowed Limbs", None),
            ("soulstring_dancer", "theater_of_strings", STRING, 3, "Final Choreography", "Theater of Strings"),
            ("candlemaker", "thousand_year_lantern", WICK, 3, "Last Wick Extinguishes", "Thousand-Year Lantern")):
        for held in (need - 1, need):
            f = fight(tradition, feature, *(["wick_of_the_self"] if name == WICK else []))
            mark(f, "Resonance"); mark(f, name, held); f.foe.current_hp //= 2
            if state: press(f, state)
            assert (button in buttons(f)) is (held == need), (button, held)


def test_three_strings_are_consumed():
    """Stolen Rhythm: "if it bears three Strings, consume all three: Speed 0 instead"; with two it takes one and does the usual."""
    for held, left in ((2, 1), (3, 0)):
        f = fight("soulstring_dancer", "stolen_rhythm")
        mark(f, STRING, held)
        with picking("Catch the Beat"):
            press(f, "Stolen Rhythm", FOE, (2, 2))
        assert mark_limits.count(f.e, f.me, f.foe, STRING) == left, held
        assert (f.e._effective_speed(f.foe) == 0) is (left == 0), held


def test_aura_follows_and_acts_on_turn_start():
    """An aura that lasts the scene stands around me; what it does at a turn's start needs its state, its area and its mark."""
    for running, marked, near, placed in ((True, True, True, True), (False, True, True, False), (True, False, True, False), (True, True, False, False)):
        f = fight("soulstring_dancer", "theater_of_strings")
        if marked: mark(f, "Resonance")
        if running: press(f, "Theater of Strings")
        if not near: f.foe.position = f.foe.position.model_copy(update={"x": f.me.position.x + 8})
        turn_start(f, FOE)
        assert named(f, FOE, "choreography_string") is placed, (running, marked, near)


def test_buttons_of_a_running_power_make_no_area():
    """A button takes its area from its own effects, not from the words of the power that offers it."""
    f = fight("yokai_channeler", "yokai_lord", "yokai_mask#kappa")
    press(f, "Yokai Lord: Kappa, resist cold")
    zones = {c.display_name: bool(c.parameters["typed"].get("zone_spec")) for c in f.e.action_catalog.values()
             if c.owner_id == ME and "yokai_lord+" in c.source_definition_id}
    assert {name for name, area in zones.items() if area} == {"Court Beneath the River"} and len(zones) > 4


def test_chosen_form_only():
    """A build choice gives its own part: Feather Scar saves better against fear, Halo Bruise does not."""
    first = S + "seraphic_molter.feature.first_molt"
    for pick, better in (("feather-scar", True), ("halo-bruise", False)):
        f = Fight([first], cl=20, primary="Resonance", picks={first: pick})
        script(f.e, [2, 19, 19]); f.e.state.current_actor_id = FOE
        force_save(f.e, ME, "WIS", dc=15, typed=True, condition="frightened", forcer=FOE)
        assert has(f, ME, "condition:typed.frightened") is not better, pick


def test_lineage_weapon_bites_once_a_turn():
    """Unmasking: the first natural-weapon hit of my turn deals the extra damage, a second does not; the lineage gift is its own."""
    for lineage, gift in (("Kappa", "grappled"), ("Jorogumo", "silk_thread"), ("Tengu", None)):
        f = fight("yokai_channeler", "unmasking", "yokai_mask#" + lineage.lower())
        press(f, "Unmasking: " + lineage)
        hits = [lost(f, lambda: press(f, lineage + " Natural Weapon", FOE, (15, 4, 4))) for _ in range(2)]
        assert hits[0] > hits[1] > 0, (lineage, hits)
        assert [named(f, FOE, name) for name in ("grappled", "silk_thread")] == [gift == "grappled", gift == "silk_thread"], lineage


def test_paid_when_my_hit_lands_on_a_trace():
    """Between-Thought Strike: 2 Resonance and the Trace, only against a creature that bears it."""
    for traced in (True, False):
        f = fight("unwritten_footprint", "knife_between_thoughts")
        if traced: mark(f, "Unwritten Trace")
        held = f.me.resources["resource:core.resonance"]
        f.me_hits()
        assert (held - f.me.resources["resource:core.resonance"], named(f, FOE, "reaction_denied")) == ((2, True) if traced else (0, False))
        assert not named(f, FOE, "unwritten_trace")


def test_delayed_strike_once_a_round():
    """Hourglass Mark: 1 Resonance takes 1d6 off the marked foe's attack, once a round, and leaves 1 Time Debt."""
    f = fight("well_of_hours", "hourglass_mark")
    press(f, "Hourglass Mark", FOE, (2, 2))
    held, debt = f.me.resources["resource:core.resonance"], f.me.resources["resource:named.time_debt"]
    just = f.me.armor_class - 10
    assert [declared(f, ME, just, 10), declared(f, ME, just, 10)] == [False, True]
    assert (held - f.me.resources["resource:core.resonance"], f.me.resources["resource:named.time_debt"] - debt) == (1, 1)


def test_form_changes():
    """Molt the Mortal Name: the third Anatomy opens at half Hit Points, not before; the Husk keeps me at 1."""
    f = fight("seraphic_molter", "molt_the_mortal_name")
    with picking("Crown", "Mercyless", "Swordless"):
        press(f, "Molt the Mortal Name")
        opened = []
        for left in (f.me.maximum_hp, f.me.maximum_hp // 2 + 1):
            f.me.current_hp = left
            f.foe_hits(5)
            opened.append(named(f, ME, "anatomy_judgment"))
    assert opened == [False, True] and named(f, ME, "anatomy_crown") and named(f, ME, "anatomy_purity")
    f.me.current_hp = 10
    f.foe_hits(20)
    assert f.me.current_hp == 1


def test_repeated_saves_are_counted():
    """An effect that lasts "until two successful saves" outlives the first."""
    f = fight("law_of_near_and_far", "world_without_between")
    ready(f.e); script(f.e, [2, 2])
    use(f.e, next(c.display_name for c in f.e.legal_candidates() if c.display_name.startswith("World Without Between at")), None)
    for left in (True, False):
        iid, held = next((i, c) for i, c in f.foe.conditions.items() if "far_constellation" in c.condition_id)
        script(f.e, [20, 20]); f.e.resolve_repeat_save(f.foe, iid, held, held.data["repeat_save"], "TURN_END")
        assert named(f, FOE, "far_constellation") is left


def test_summons_fight_for_me():
    """Each new summoned creature appears with its own attack or buttons, and one use calls as many as it says."""
    for tradition, feature, button, group, count in (
            ("ancestral_channeler", "ancestral_legion", "Ancestral Legion", "ancestral_legion", 3),
            ("sovereign_will", "retainer_of_the_empty_throne", "Retainer of the Empty Throne", "empty_throne_retainer", 1),
            ("thrum_of_the_grave", "call_the_unquiet", "Call the Unquiet: Mourner's Cry", "unquiet_echo", 1),
            ("miko", "kami_s_messenger", "Kami’s Messenger", "kami_messenger", 1),
            ("mirror_speaker", "borrowed_reflection", "Borrowed Reflection", "reflection_double", 1)):
        f = fight(tradition, feature)
        ready(f.e)
        use(f.e, next(c.display_name for c in f.e.legal_candidates() if c.actor_id == ME and c.display_name.startswith(button)), None)
        assert len([a for a in f.e.state.actors.values() if a.owner_id == ME and group in str(a.model_dump())]) == count, group


def test_compass_strike_only_evades_the_pole():
    for bearing, step in [('orbit', '3,5'), ('depart', '2,5')]:
        f = fight('compass_breaking_hand', 'three_bearing_footwork')
        f.ally.team_id = f.foe.team_id
        mark(f, 'Pole')
        f._give(ME, {'type': 'state', 'name': 'line_' + bearing, 'applies_to': 'self', 'duration': 'until_end_of_turn'})
        with picking('Walk to ' + step):
            press(f, 'Unarmed Strike', FOE, (15, 1, 1, 1, 1))
        assert f.me.position.y == 5
        assert f.foe.reaction_available and not f.ally.reaction_available


def test_motion_measure_only_evades_the_target():
    for feature, button in (("receive_and_return", "Unarmed Strike"),
                            ("threefold_recompense", "Threefold Recompense: A weapon or unarmed strike")):
        f = fight("equal_measure_scripture", feature)
        f.ally.team_id = f.foe.team_id
        mark(f, "Resonance")
        f._give(ME, {"type": "state", "name": "measure_motion", "applies_to": "self", "duration": "until_end_of_turn"})
        with picking("Spend Motion", "Move 10 feet yourself", "The Measure of Motion", "Walk to 3,5"):
            press(f, button, FOE, (15,) + (1,) * 7)
        assert f.me.position.y == 5
        assert f.foe.reaction_available and not f.ally.reaction_available


def test_undertow_waits_for_the_first_attack_and_only_asks_once():
    f = fight("well_of_hours", "the_well_has_no_bottom")
    f.me_uses("The Well Has No Bottom at 7,6")
    f.foe.saving_throws["WIS"] = -40
    turn_start(f, FOE)
    def saves():
        return [e for e in f.e.events if e.event_type == "SAVE_ROLLED" and e.actor_id == FOE]
    assert not saves()
    f.foe_hits(5)
    f.foe_hits(5)
    assert len(saves()) == 1 and named(f, FOE, "mark.delayed_strike")
