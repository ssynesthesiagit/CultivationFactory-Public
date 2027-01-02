"""Doors, walls and structures, and powers with a mode, an upgrade or an answer. Scripted dice are ones unless a row says otherwise."""
import pytest

from combat import object_interaction, objects, zones
from tests.foundation_fight import Fight
from tests.h1_support import ALLY, FOE, ME, ready, script, use
from tests.test_powers_wax_sand import RANGED, buttons, marked, pick, press

T = "tianxia.talent."
DOOR = "object:map.1"
ONES = [1] * 40
HUMBLE, STAR = T + "earth.humble_wall_action_30_ft_1_min_1_cp", T + "stars.core_stellar_arts#falling_star"
STAFF, CHOSEN = T + "monkey_style.sovereign_monkey_techniques#heaven_uprooting_staff", T + "wax.sovereign_seal_of_the_chosen_shape_seal_talent"
FLAMES = ["FIRE_BASE_IGNITE", "FIRE_TAL_FIREBALL_ART", "FIRE_TAL_INCINERATING_LANCE"]


def fight(ids, *, door=None, buried=False, frightened=False, **kw):
    f = Fight(ids, **{"cl": 17, "qi": 30, **kw})
    if door:
        f.e.battlefield_document = {**(f.e.battlefield_document or {}), "map_objects": [
            {"id": 1, "kind": "door", "name": "Oak Door", "x": door[0], "y": door[1], "interaction": "simple_door", "door_open": 0, "door_locked": 0, "door_jammed": 0}]}
        object_interaction.install_doors(f.e)
        objects.seed(f.e)
    for word, on in (("buried", buried), ("frightened", frightened)):
        if on: f.e._apply_condition(f.foe, f"condition:typed.{word}", "test", ME, expires_on="CONCENTRATION_END")
    return f


def starts(f, who, dice=ONES):
    """A new round comes and this creature's turn starts."""
    f.next_round()
    script(f.e, list(dice))
    zones.on_turn_start(f.e, who)


# Each door seal holds the door and names the checks that force it open.
@pytest.mark.parametrize("ability, button, force", [
    (T + "ice.ice_seals_the_door_action_1_cp", "Ice Seals the Door", None),
    (T + "ink.seals_scripts#seal_the_passage", "Seal the Passage", None),
    (T + "source.dragon_vein_mantle_world_nailing_seals#world_nail_source_seal", "World-Nail Source Seal", None),
    ("TAL_WAX_PRESS_SEAL", "Press Seal: Closing Seal", ["strength", "tools"]),
    (CHOSEN, "Sovereign Seal of the Chosen Shape: Shape of Closure", ["cultivation"]),
], ids=["ice", "ink", "source", "wax", "chosen-shape"])
def test_a_sealed_door_is_forced_open(monkeypatch, ability, button, force):
    pick(monkeypatch)
    f = fight([ability], door=(2, 6))
    press(f, button, target=DOOR)
    seal = next(z.trigger_profile["seal"] for z in f.e.state.zones.values() if z.trigger_profile.get("seal"))
    assert seal["object"] == DOOR and (force is None or seal["force"] == force)
    ways = buttons(f, "Force the Sealed Door")
    assert len(ways) == len(seal["force"])
    contest = seal["opposed"] and "Cultivation" in ways[0]  # the sealer rolls first
    for opened, dice in ((0, [19, 2] if contest else [2]), (1, [2, 19] if contest else [20])):
        ready(f.e)
        script(f.e, dice)
        use(f.e, ways[0], DOOR)
        assert bool(f.e.state.objects[DOOR].component["door_open"]) == bool(opened)


# A seal for a door stays one when another talent gives its user something on the same button.
def test_a_door_seal_is_not_offered_at_a_creature(monkeypatch):
    pick(monkeypatch)
    f = fight(["TAL_WAX_PRESS_SEAL", T + "wax.guiding_candle_wick_talent"], door=(2, 6))
    ready(f.e)
    aims = {t for c in f.e.legal_candidates() if "Closing Seal" in c.display_name for t in c.target_ids}
    assert aims == {DOOR}


# A technique that breaks structures breaks doors and walls raised by powers alike.
@pytest.mark.parametrize("button", ["Falling Star", "Heaven-Uprooting Staff"])
def test_a_blast_breaks_a_door_and_a_raised_wall(monkeypatch, button):
    pick(monkeypatch)
    f = fight([STAR, STAFF, HUMBLE], door=(8, 6))
    press(f, "Humble Wall", target=None, at=(5, 6))
    raised = lambda: [z for z in f.e.state.zones.values() if z.active and z.trigger_profile.get("wall")]
    assert raised()
    press(f, button, dice=[4] * 60, target=None, at=(7, 6))
    assert not raised() and f.e.state.objects[DOOR].destroyed


# Overheat costs its user 2 x PB hit points; a talent's paid upgrade may name the talent itself.
@pytest.mark.parametrize("name", ["Fireball Art", "Incinerating Lance"])
def test_overheat_burns_its_user(monkeypatch, name):
    pick(monkeypatch)
    lost = []
    for button in (name, name + " + Overheat"):
        f = fight(FLAMES)
        me = f.me.current_hp
        press(f, button, dice=ONES, target=None, at=(6, 6))
        lost.append((f.foe.maximum_hp - f.foe.current_hp, me - f.me.current_hp))
    assert lost[1][0] == lost[0][0] + 5
    # The caster is inside the Fireball, but not in their own line.
    for overheat, (foe, caster) in enumerate(lost):
        blast = foe if name == "Fireball Art" else 0
        assert caster == blast + overheat * 2 * f.me.proficiency_bonus


# A button that strikes everyone inside the user's own area, by the area's ability.
@pytest.mark.parametrize("ability, button, at, follow, aim, taken", [
    ("sand.core_dune_glass_arts#devouring_dune_mouth", "Devouring Dune Mouth", (5, 6), "Compress the Dune", None, 3),
    ("sand.court_of_ten_thousand_dunes_domain", "Court of Ten Thousand Dunes", None, "Deepen the Dunes: To Storming Sand Terrain", (5, 6), 2),
    ("weather.court_of_changing_skies_domain", "Court of Changing Skies: Cold", None, "Lash", None, 3),
], ids=["compress", "storming", "lash"])
def test_a_strike_on_everyone_in_the_area(monkeypatch, ability, button, at, follow, aim, taken):
    pick(monkeypatch)
    f = fight([T + ability], buried=True)
    press(f, button, dice=ONES, target=None, at=at)
    hp, ally = f.foe.current_hp, f.ally.current_hp
    press(f, follow, dice=ONES, target=None, at=aim)
    assert hp - f.foe.current_hp >= taken and f.ally.current_hp == ally


# Burial: 10d8 each turn while Restrained, half of it while only Buried.
@pytest.mark.parametrize("die, taken", [(1, 10), (20, 5)])
def test_burial_of_the_nameless_army(monkeypatch, die, taken):
    pick(monkeypatch, "Foe")
    f = fight([T + "sand.sovereign_desert_cataclysms#burial_of_the_nameless_army"])
    press(f, "Burial of the Nameless Army", dice=[die] + ONES, target=None, at=(4, 6))
    starts(f, f.foe)
    assert 2000 - f.foe.current_hp == taken


# Glass Prison and Sand Coffin take only a Buried creature.
@pytest.mark.parametrize("ability, button", [("core_dune_glass_arts#glass_prison", "Glass Prison"), ("glass_burial_mirage_arts#sand_coffin", "Sand Coffin")])
def test_only_a_buried_creature(ability, button):
    assert [any(c.display_name == button for c in fight([T + "sand." + ability], buried=b).e.legal_candidates()) for b in (False, True)] == [False, True]


# Shape Current: free from a Water Source, 1 CP conjured; each form does its own thing.
@pytest.mark.parametrize("form, at, who, choice, read", [
    ("Flowing Current", (4, 6), FOE, "Push", lambda f: f.foe.position.x == 6),
    ("Pressure Basin", (4, 6), FOE, "", lambda f: f.e._effective_speed(f.foe) == 20),
    ("Cleansing Basin", (3, 6), ME, "Advantage", lambda f: marked(f.me, "save_against")),
])
def test_shape_current(monkeypatch, form, at, who, choice, read):
    from combat import needle

    pick(monkeypatch, choice)
    for button, left in ((f"Shape Current: {form} (Water Source)", 30), (f"Shape Current: {form}", 29)):
        f = fight(["WATER_BASE_SHAPE_CURRENT"])
        if form == "Flowing Current":  # who is dragged, then which way
            monkeypatch.setattr(needle, "ask", lambda *a, **k: [next((o for o in a[5] if o == FOE), a[5][0])])
        press(f, button, dice=ONES, target=None, at=at)
        starts(f, f.e.state.actors[who])
        assert f.pool("qi") == left and read(f), button


def test_cloud_shroud_one_strike_is_free():
    f = fight(["WEATHER_BASE_CLOUD_SHROUD"])
    press(f, "Cloud Shroud: Wind (one strike)", dice=ONES)
    assert f.pool("qi") == 30 and f.foe.current_hp < 2000 and not marked(f.foe, "cloud_shroud")


# One chosen result of a mode power.
@pytest.mark.parametrize("ability, button, dice, target, word, read", [
    (T + "void.sovereign_erasure_arts#ten_thousand_empty_needles", "Ten-Thousand Empty Needles", RANGED, FOE, "Empty Vitality", lambda f: marked(f.foe, "no_temp_hp")),
    (T + "monkey_style.core_monkey_mastery#hundred_handed_trickster", "Hundred-Handed Trickster", ONES, None, "Laughing", lambda f: marked(f.foe, "prone")),
], ids=["needles", "trickster"])
def test_a_chosen_result(monkeypatch, ability, button, dice, target, word, read):
    pick(monkeypatch, word)
    f = fight([ability])
    press(f, button, dice=dice + ONES, target=target)
    assert read(f)


# Frightful Roar: up to one minute, and harder to resist for a creature that was already Frightened.
@pytest.mark.parametrize("already", [False, True])
def test_frightful_roar(already):
    f = fight([T + "warleader.frightful_roar_shout_expend_focus"], focus=1, frightened=already)
    before = set(f.foe.conditions)
    press(f, "Frightful Roar", dice=ONES, target=None)
    ends = {held.expires_on for key, held in f.foe.conditions.items() if key not in before and "frightened" in held.condition_id}
    assert ends == {"START_OF_SLOT_AT:11:0"}
    save = next(e.payload for e in f.e.events if e.event_type == "SAVE_ROLLED" and e.actor_id == FOE)
    assert (save["mode"] == "DISADVANTAGE") == already


# World-Circuit Severance ends an enemy's helpful effect, or silences it for a round when the check fails.
@pytest.mark.parametrize("die, left", [(20, []), (1, ["suppressed:armor_class"])])
def test_world_circuit_severance(monkeypatch, die, left):
    pick(monkeypatch)
    f = fight([T + "qiweaving.sovereign_weave_arts#world_circuit_severance"])
    f._give(FOE, {"type": "ac_bonus", "applies_to": "target", "flat": 2, "duration": "one_minute"})
    f.foe.modifiers = {k: m.model_copy(update={"source_actor_id": FOE}) for k, m in f.foe.modifiers.items()}
    press(f, "World-Circuit Severance", dice=[die] * 4, target=None)
    assert [m.target_field for m in f.foe.modifiers.values()] == left


# Clones: the strike comes from the clones' spaces, so it needs the state the summoning left on its user.
def test_the_uprising_strikes_through_its_clones(monkeypatch):
    pick(monkeypatch)
    f = fight([T + "monkey_style.sovereign_monkey_techniques#thousand_monkey_uprising"])
    assert not buttons(f, "Shared Monkey Strikes")
    press(f, "Thousand-Monkey Uprising", dice=ONES, target=None)
    assert sum("clone" in a.display_name.lower() for a in f.e.state.actors.values()) == 4 and buttons(f, "Shared Monkey Strikes")


def test_dawn_gate_stops_the_unclean(monkeypatch):
    pick(monkeypatch)
    crossed = []
    for kind in ("Undead", "Humanoid"):
        f = fight([T + "radiance.core_solar_exorcism_arts#dawn_gate_ward"])
        press(f, "Dawn Gate Ward", target=None, at=(5, 6))
        f.foe.creature_types, f.foe.position = (kind,), f.foe.position.model_copy(update={"x": 7, "y": 5})
        f.e.state.current_actor_id = FOE
        script(f.e, ONES)
        step = next(c for c in f.e.legal_candidates() if c.display_name.startswith("Move") and c.destination and (c.destination.x, c.destination.y) == (7, 6))
        use(f.e, step.display_name, actor_id=FOE)
        crossed.append(f.foe.position.y == 6)
    assert crossed == [False, True]
