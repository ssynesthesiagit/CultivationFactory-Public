"""Weather, Air, Glass, Ice and Lightning powers fire on their printed condition with the printed number. One table per shape."""
from combat import zones
from combat.factory_compiler import compile_character
from combat.gate2_runtime_models import Position
from tests.foundation_fight import *
from tests.h1_support import ready, script, sheet, use

W = "tianxia.talent.weather."
L = "tianxia.talent.lightning."
NASCENT = W + "nascent_weather_mandate_calamity_gates#"
MANTLE, SHROUD, GATHER = "WEATHER_BASE_SKY_MANTLE", "WEATHER_BASE_CLOUD_SHROUD", "WEATHER_BASE_GATHER_WEATHER"
LASH, CHARGE, CIRCUIT = "TAL_LIGHTNING_LIGHTNING_LASH", "TAL_LIGHTNING_GATHER_CHARGE", "TAL_LIGHTNING_FIRST_CIRCUIT_METHOD"
CONTROL = L + "meridian_stopping_spark_overload_ward_control_arts#"
STORM = L + "core_circuit_storm_techniques#"
SPARK = L + "spark_lattice_preservation_spark_instrument_method"
PALM = L + "thunderclap_palm_action_15_ft_cone_0_cp"
GUARD, TEMPER = "TAL_GLASS_GLASS_BONE_GUARD", "GLASS_BASE_TEMPER_GLASS_SURFACE"
PANE = "tianxia.talent.glass.walking_pane_body_lens_of_stored_pressure_refraction_of_the_obvious_blow#walking_pane_body"
BLOOM = "tianxia.talent.ice.shatter_bloom_ice_coffin#shatter_bloom"
CUT = "tianxia.talent.air.sky_cleaving_pressure_invisible_blade_vector_cutting#sky_cleaving_pressure"
VACUUM = "tianxia.talent.air.breath_stealing_palm_vacuum_needle_breath_cutting#vacuum_needle"
CP, SPARKS = "resource:core.qi", "resource:named.thunder_charge"


def mine(f):
    """My legal buttons on my turn."""
    f.e.state.current_actor_id = ME; ready(f.e); f.me.action_available = True
    return f.e.legal_candidates()


def press(f, prefix, target=None, dice=(), at=None, part=""):
    """Press my button that starts with ``prefix`` (aimed at a creature or a square) with these dice."""
    found = [c for c in mine(f) if c.display_name.startswith(prefix) and part in c.display_name
             and (not target or target in c.target_ids) and (not at or c.display_name.endswith(f"at {at.x},{at.y}"))]
    assert found, prefix
    script(f.e, dice)
    exact = [c for c in found if c.display_name == prefix]
    use(f.e, (exact or found)[0].display_name, target)


def pass_to(f, who, dice=(2,) * 12):
    for _ in range(8):
        script(f.e, dice); f.e.end_turn()
        if f.e.state.current_actor_id == who:
            return


def states(actor):
    return {c.condition_id.split(":")[1].split(".")[-1] for c in actor.conditions.values()}


def compiled(ids, cl, label):
    def rows(o):
        if isinstance(o, dict):
            if (o.get("display_name") or o.get("name")) == label and "range_ft" in o:
                yield o
            for v in o.values():
                yield from rows(v)
        elif isinstance(o, (list, tuple)):
            for v in o:
                yield from rows(v)
    return next(rows(compile_character(sheet(ids, cl=cl), actor_id=ME)))


def test_upgrades_change_reach_area_or_economy():
    """A talent that changes how far, how wide or how fast one of my buttons is."""
    for ability, base, cl, label, field, value in [
            ("TAL_WEATHER_QUICK_MANTLE", MANTLE, 10, "Sky Mantle: Wind", "economy", "BONUS_ACTION"),
            (W + "foundation_weather_field_storm_birth#foundation_weather_field", GATHER, 10, "Gather Weather: Rain", "area", 30),
            (W + "core_stormlord_arts#core_weather_field", GATHER, 15, "Gather Weather: Rain", "area", 60),
            (NASCENT + "nascent_weather_mandate", GATHER, 17, "Gather Weather: Rain", "area", 120),
            (W + "scent_of_coming_rain_sky_bound_range_weather_cut", SHROUD, 10, "Cloud Shroud: Cold", "range_ft", 180),
            (SPARK, LASH, 10, "Lightning Lash + Spark Lattice Preservation & Spark-Instrument Method", "range_ft", 90),
            (SPARK, PALM, 10, "Thunderclap Palm", "range_ft", 15),  # the 90 feet is Lash's alone
    ]:
        row = compiled([base, ability], cl, label)
        got = row["parameters"]["typed"]["area"]["size_ft"] if field == "area" else row[field]
        assert got == value, ability


def test_button_protects_or_boosts():
    """Pressing it puts the printed benefit on me or an ally."""
    for ability, ids, button, who, check in [
            (MANTLE, [MANTLE], "Sky Mantle: Wind", ALLY, lambda f, a, was: f.e._effective_speed(a) == was + 20),  # CL 10: Core
            (TEMPER, [TEMPER], "Temper Glass Surface", None, lambda f, a, was: "tempered_glass_body" in states(a)),
            (W + "core_stormlord_arts#twin_season_conjunction", [MANTLE, W + "core_stormlord_arts#twin_season_conjunction"],
             "Sky Mantle: Wind and Thunder", ALLY,
             lambda f, a, was: f.e._effective_speed(a) == was + 20 and len(a.conditions) >= 1),
    ]:
        f = Fight(ids, cl=10, qi=10)
        actor = f.ally if who else f.me
        was = f.e._effective_speed(actor)
        press(f, button, who)
        assert check(f, actor, was), ability


def test_lingering_mantle_frees_concentration():
    ability = W + "lingering_mantle_persistent_shroud_2_cp"
    f = Fight([MANTLE, ability], cl=10, qi=10)
    speed = f.e._effective_speed(f.ally)
    press(f, "Sky Mantle: Wind", ALLY)
    assert f.me.concentration
    before = f.me.resources[CP]
    press(f, "Lingering Mantle")
    assert not f.me.concentration and f.e._effective_speed(f.ally) == speed + 20 and f.me.resources[CP] == before - 2, ability


def test_shroud_and_gates_hurt_the_foe():
    """A zone or a curse I place does its printed damage."""
    for ability, ids, button, dice, lost, condition in [
            (NASCENT + "typhoon_haboob_gate", [NASCENT + "typhoon_haboob_gate"], "Typhoon-Haboob Gate: Typhoon", (2,) * 12, None, "prone"),
            (NASCENT + "blizzard_sun_furnace_mandate", [NASCENT + "blizzard_sun_furnace_mandate"],
             "Blizzard-Sun Furnace Mandate: Blizzard", (2,) * 12, None, None),
    ]:
        f = Fight(ids, cl=17, qi=17)
        press(f, button, at=f.foe.position)
        assert f.me.resources[CP] == 17 - 10, ability
        hp = f.foe.current_hp
        pass_to(f, FOE, dice)
        assert f.foe.current_hp < hp and (not condition or condition in states(f.foe)), ability
    f = Fight([SHROUD], cl=10, qi=10)
    hp = f.foe.current_hp
    press(f, "Cloud Shroud: Cold", FOE, (2, 5, 5, 5))
    pass_to(f, FOE, (2, 5, 5, 5))
    assert f.foe.current_hp < hp, SHROUD
    f = Fight([GATHER], cl=10, qi=10)
    press(f, "Gather Weather: Rain", at=f.foe.position)
    assert f.e.state.zones, GATHER


def test_scent_bonus_matches_the_sign():
    scent = W + "scent_of_coming_rain_sky_bound_range_weather_cut"
    for sign, kind in [("Wind", "SLASHING"), ("Heat", "FIRE"), ("Thunder", "LIGHTNING")]:
        f = Fight([SHROUD, scent], cl=10, qi=10)
        n = len(f.e.events)
        press(f, f"Cloud Shroud: {sign}", FOE, (2, 5, 5, 5, 5))
        hits = [(e.payload["damage_type"], e.payload["hp_damage"]) for e in f.e.events[n:] if e.event_type == "DAMAGE_COMMITTED"]
        assert [h[0] for h in hits] == [kind, kind] and hits[1][1] == 4, scent  # PB, once


def test_lash_of_wind_augments():
    for ability, part, kind, hurled in [(VACUUM, "Vacuum", "slashing", False), (CUT, "Sky-Cleaving", None, True)]:
        f = Fight(["AIR_BASE_WIND_LASH", ability], cl=10, qi=10)
        n, at = len(f.e.events), f.foe.position.x
        press(f, "Wind Lash", FOE, (15, 4) + (2,) * 12, part=part)
        hits = [e.payload for e in f.e.events[n:] if e.event_type == "DAMAGE_COMMITTED"]
        assert hits and (not kind or kind.upper() in {h["damage_type"] for h in hits}), ability
        assert not hurled or f.foe.position.x > at, ability


def test_shatter_bloom_needs_my_ice():
    for lattice, lost in [(True, 9 * 3 + 4), (False, 0)]:  # CL 10: 9d6 + twice the key modifier
        f = Fight(["ICE_BASE_CRYSTALLIZE_PATH", BLOOM], cl=10, qi=10)
        if lattice:
            press(f, "Crystallize Path", at=f.foe.position)
            for _ in range(3):
                f.e.end_turn()
        hp = f.foe.current_hp
        if any(c.display_name.startswith("Shatter Bloom") for c in mine(f)):
            press(f, "Shatter Bloom", FOE, (2,) + (3,) * 12)
        assert hp - f.foe.current_hp == lost and ("prone" in states(f.foe)) == lattice, BLOOM


def second_foe(f):
    f.ally.team_id = f.foe.team_id
    f.ally.position = Position(x=f.foe.position.x + 2, y=f.foe.position.y)


def test_rider_on_my_hit():
    """What rides my hit, what it pays, and what the foe (or a second foe) takes."""
    pb = 4
    for ability, ids, button, held, other, left, condition in [
            (LASH, [LASH, CHARGE], "Lightning Lash", 1, pb, 1, None),                  # gains a Charge, Arc spends one
            ("TAL_LIGHTNING_ELECTRIC_FIST_METHOD", [LASH, "TAL_LIGHTNING_ELECTRIC_FIST_METHOD"],
             "Unarmed Strike + Electric Fist Method: Gain 1 Charge", 1, pb, 1, None),
            (CONTROL + "meridian_stopping_spark", [LASH, CONTROL + "meridian_stopping_spark"],
             "Lightning Lash + Meridian", 0, pb, 0, "stopped_meridian"),
    ]:
        f = Fight(ids, cl=10, qi=10)
        second_foe(f)
        f.me.resources[SPARKS] = held
        hp = f.ally.current_hp
        press(f, button, FOE, (18, 5, 5, 5, 2, 2))
        assert hp - f.ally.current_hp == other and f.me.resources[SPARKS] == left, ability
        assert not condition or condition in states(f.foe), ability
    heart = STORM + "storm_heart_engine"
    f = Fight([LASH, heart], cl=15, qi=15)
    f.me.resources[SPARKS] = 3
    n = len(f.e.events)
    press(f, "Lightning Lash + Storm-Heart", FOE, (18,) + (5,) * 12)
    assert f.me.resources[SPARKS] == 0 and any("6d8" in str(e.payload.get("expression")) for e in f.e.events[n:]), heart


def foe_punches_me(f, damage=6):
    f.e.state.current_actor_id = FOE; f.foe.action_available = True
    script(f.e, (18, damage, 3, 3, 3))
    hp = f.foe.current_hp
    use(f.e, "Unarmed Strike", ME, actor_id=FOE)
    return hp - f.foe.current_hp


def test_melee_attacker_is_answered():
    """A state I put up answers whoever hits me in melee."""
    f = Fight([CHARGE], cl=10, qi=10)
    press(f, "Gather Charge: Charge Yourself")
    assert f.me.resources[SPARKS] == 2 and foe_punches_me(f) == 4, CHARGE
    for ability, ids, button in [
            (GUARD, [GUARD, TEMPER], "Temper Glass Surface: Guard: mark"),
            (PANE, [GUARD, TEMPER, PANE], "Temper Glass Surface: Two boons: AC and soak"),
    ]:
        f = Fight(ids, cl=10, qi=10)
        press(f, button)
        n = len(f.e.events)
        foe_punches_me(f)
        assert any(e.event_type == "CONDITION_APPLIED" and e.source_definition_id in ids for e in f.e.events[n:]), ability


def test_circuit_adds_its_own_charge_damage():
    def two_lashes(button):
        f = Fight([CHARGE, CIRCUIT, LASH], cl=10, qi=10)
        press(f, button)
        lost = []
        for _ in range(2):
            hp = f.foe.current_hp
            press(f, "Lightning Lash", FOE, (18, 5, 5, 5))
            lost.append(hp - f.foe.current_hp)
        return lost
    plain, edge = two_lashes("Gather Charge: Charge Yourself"), two_lashes("Gather Charge: Charge Yourself: Edge Circuit")
    assert [e - p for e, p in zip(edge, plain)] == [4, 0], CIRCUIT  # PB, once a round


def test_thunderhead_shocks_whoever_moves_through():
    ability = STORM + "thunderhead_lattice"
    f = Fight([ability], cl=15, qi=15)
    press(f, "Thunderhead", at=f.foe.position)
    start = f.foe.position
    f.foe.position = Position(x=start.x + 2, y=start.y)
    hp = f.foe.current_hp
    script(f.e, (2,) + (3,) * 10)
    zones.on_moved(f.e, f.foe, start, f.foe.position)
    assert hp - f.foe.current_hp == 18, ability


def test_free_offers():
    """Offered without an action: the flight on my turn, the counter-bolt's price."""
    wings = CONTROL + "lightning_wings_burst"
    for qi, flying in [(10, True), (0, False)]:
        f = Fight([wings], cl=10, qi=qi)
        pass_to(f, ME)
        assert f.me.resources.get(CP, 0) == qi and "general_flight" not in states(f.me), wings  # nothing is paid unasked
        offered = [c for c in mine(f) if c.display_name == "Lightning Wings Burst"]
        assert bool(offered) == flying, wings
        if flying:
            use(f.e, "Lightning Wings Burst", None)
            assert "general_flight" in states(f.me) and f.me.action_available and f.me.resources[CP] == qi - 1, wings
    counter = CONTROL + "charged_countermeasure"
    rows = Fight([counter], cl=10, qi=10).e.typed_reaction_rows[ME]
    row = next(r for r in rows if r.get("name") == "Charged Countermeasure")
    assert row["costs"] == [{"resource_id": SPARKS, "amount": 2}], counter


def test_an_area_that_rides_a_creature_grows_with_it_and_goes_with_what_carries_it():
    """The Front Widens: 5 feet further at the end of each turn of the Shroud's bearer, up to 20, gone with the Shroud."""
    f = Fight([GATHER, SHROUD], cl=9)
    press(f, "Gather Weather: Rain"); ready(f.e)
    press(f, "Cloud Shroud: Rain", FOE, [1] * 20)
    wide = []
    for _ in range(5):
        pass_to(f, FOE, [1] * 40); pass_to(f, ME, [1] * 40)
        wide.append([z.radius_cells * 5 for z in zones.typed_zones(f.e) if z.trigger_profile["name"] == "Rain Front"])
    assert wide == [[5], [10], [15], [20], [20]]
    f.e._end_concentration(f.me, "TEST"); zones.sync_inside(f.e)
    assert not [z for z in zones.typed_zones(f.e) if z.trigger_profile["name"] == "Rain Front"]
