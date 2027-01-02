"""Aspect Insights: what each one does in a small fight, with its number, and that it stays quiet otherwise."""
import pytest

from combat import typed_reactions, zones
from tests.foundation_fight import Fight, force_save
from tests.h1_support import (ALLY, FOE, ME, ROOT, Gate4ControllerEngine, bundle, foe_bundle, ready, script,
                              use)

T = "tianxia.talent."
I = "insight."
WEIGHT = T + "gravity.heaven_s_weight"
EDICT = T + "ink.scripture_prison_black_seal_edict_living_illustration#black_seal_edict"
DEMON = T + "daemonic_cultivation.black_claw_manifestation_dread_appetite_demon_mark#demon_mark"
SHARDS = T + "magma.cinderglass_shards_bonus_action_1_cp"
WARD = T + "void.void_ward_reaction_when_you_ally_within_30_ft_takes_damage_1_cp_stamina"
BODY = T + "lightning.lightning_god_body_flash_step#lightning_god_body"
CHANT = T + "sound.counter_chant_reaction_within_60_ft_when_foe_casts_verbal_spell_or_uses_voice_chant_2_cp"


def since(f, start, kind):
    return [e.payload for e in f.e.events[start:] if str(e.event_type).endswith(kind)]


def hurt(f, start):
    return [(p.get("damage_type"), p.get("hp_damage")) for p in since(f, start, "DAMAGE_COMMITTED")]


def press(f, name, target=FOE, dice=(19, 4, 4, 4, 4, 4, 4, 4)):
    f.me.action_available, f.me.bonus_action_available = True, True
    f.e.state.current_actor_id = ME
    script(f.e, list(dice))
    start = len(f.e.events)
    use(f.e, name, target)
    return start


def has(who, word):
    return any(word in condition for condition in who.conditions)


def speed_changes(who):
    mods = who.modifiers.values() if isinstance(who.modifiers, dict) else who.modifiers
    return [m.value for m in mods if m.target_field == "speed_ft"]


@pytest.mark.parametrize("owned", [True, False])
def test_gravitic_soul_shakes_concentration_on_a_failed_gravity_save(owned):
    f = Fight([WEIGHT] + [I + "gravitic-soul"] * owned, qi=20)
    press(f, "Heaven's Weight", dice=[1, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4])
    assert has(f.foe, "concentration_mode") is owned


@pytest.mark.parametrize("owned", [True, False])
def test_red_seal_burns_the_first_failed_save_only(owned):
    f = Fight([EDICT] + [I + "red-seal-authority"] * owned, qi=20)
    press(f, "Press Mark: Creature", dice=[1])
    start = press(f, "Black-Seal Edict", dice=[1] * 12)
    for _ in range(3):  # the repeat save at the end of the foe's turn fails too, and adds nothing
        use(f.e, "End turn", None, actor_id=f.e.state.current_actor_id)
    assert hurt(f, start) == ([("PSYCHIC", 6)] if owned else []) + [("PSYCHIC", 11)]


@pytest.mark.parametrize("owned", [True, False])
def test_name_chain_answers_the_first_hit_back(owned):
    f = Fight([DEMON] + [I + "name-sealing-demon-chain"] * owned, qi=20)
    press(f, "Demon Seed", ME)
    press(f, "Demon Mark", dice=[1, 1, 1, 4, 4, 4])
    bites = []
    for _ in range(2):
        f.foe.action_available, f.e.state.current_actor_id = True, FOE
        script(f.e, [19, 3, 3, 3])
        start = len(f.e.events)
        use(f.e, "Unarmed Strike", ME, actor_id=FOE)
        bites.append(("PSYCHIC", 4) in hurt(f, start))
    assert bites == [owned, False]


def test_world_devouring_maw_leaves_a_whole_demon_mark():
    """Maw alone: its mark hurts and feeds like the one Demon Mark leaves."""
    f = Fight([T + "daemonic_cultivation.world_devouring_maw_hell_opens_beneath_the_sect_gate#world_devouring_maw"], qi=20)
    press(f, "Demon Seed", ME)
    spot = f.foe.position
    press(f, f"World-Devouring Maw at {spot.x},{spot.y}", None, dice=[1] * 20)
    assert has(f.foe, "mark.demon_mark")
    assert any(row.target_field == "typed_watch" for row in f.me.modifiers.values())  # the Essence at its death
    f.me.action_available = True
    script(f.e, [19] + [3] * 9)
    start = len(f.e.events)
    use(f.e, "Unarmed Strike", FOE)
    assert ("UNTYPED", f.me.proficiency_bonus) in hurt(f, start)


@pytest.mark.parametrize("owned", [True, False])
def test_epidemic_master_slows_a_newly_infected_creature(owned):
    f = Fight(["DISEASE_BASE_SOW_THE_FEVER_SEED"] + [I + "epidemic-master"] * owned, qi=20)
    press(f, "Sow the Fever Seed")
    assert speed_changes(f.foe) == ([-5] if owned else [])


def step_through_shards(f):
    f.e.state.current_actor_id = ME
    script(f.e, [1, 1, 1] + [4] * 40)
    source = next(c for c in f.e.action_catalog if "cinderglass_shards" in c)
    zones.place(f.e, f.me, source=source, tag="obsidian", cells=[f.foe.position], name="Obsidian Terrain", terrain=["obsidian terrain"])
    start = len(f.e.events)
    use(f.e, f"Cinderglass Shards at {f.foe.position.x},{f.foe.position.y}", None)
    for _ in range(3):
        use(f.e, "End turn", None, actor_id=f.e.state.current_actor_id)
    return start


@pytest.mark.parametrize("owned", [True, False])
def test_blackglass_executioner_adds_pb_slashing_to_shards(owned):
    f = Fight([SHARDS] + [I + "blackglass-executioner"] * owned, qi=20)
    start = step_through_shards(f)
    assert (("SLASHING", 4) in hurt(f, start)) is owned


@pytest.mark.parametrize("kind, silenced", [("Spirit", True), ("Humanoid", False)])
def test_furnace_soul_only_troubles_spirits(kind, silenced):
    f = Fight([SHARDS, I + "furnace-soul-awakening"], qi=20)
    f.foe.creature_types = (kind,)
    start = step_through_shards(f)
    applied = [p["condition_id"] for p in since(f, start, "CONDITION_APPLIED")]
    assert any("reaction_denied" in c for c in applied) is silenced


@pytest.mark.parametrize("owned", [True, False])
def test_counter_script_returns_martial_focus_at_initiative(owned):
    f = Fight([I + "counter-script-reflex"] if owned else [], qi=5)
    f.me.resource_maximums["resource:core.martial_focus"] = 1
    f.me.resources["resource:core.martial_focus"] = 0
    typed_reactions.on_own_event(f.e, f.me, None, "initiative")
    assert f.me.resources.get("resource:core.martial_focus", 0) == int(owned)


@pytest.mark.parametrize("insight, kind, damage, first, second", [
    ("corpse-tempered-body", "NECROTIC", 20, 10, 10),  # resistance for its minute, the triggering hit included
    ("corpse-tempered-body", "FIRE", 20, 20, 20),
    ("grounded-rod-body", "LIGHTNING", 30, 5, 15),  # Resistance on firm ground, then CL 10 off once a fight
    ("grounded-rod-body", "FIRE", 30, 30, 30),
])
def test_body_reactions_to_damage(insight, kind, damage, first, second):
    f = Fight([I + insight], qi=20)
    taken = []
    for _ in range(2):
        f.me.current_hp = f.me.maximum_hp
        f.foe_hits(damage, kind)
        taken.append(f.me.maximum_hp - f.me.current_hp)
    assert taken == [first, second]


@pytest.mark.parametrize("owned", [True, False])
def test_merciful_reaper_shields_an_ally_when_an_enemy_dies(owned):
    second = "actor:factory.x"
    mine = [I + "merciful-reaper"] * owned
    bundles = [bundle(mine, cl=10), bundle([], actor_id=ALLY, cl=10), bundle([], actor_id=second, cl=10)]
    e = Gate4ControllerEngine(ROOT, match_seed="H1", typed_bundles=(*bundles, foe_bundle()), roster_setup={
        "primary_actor_ids": [ME, ALLY, second, FOE],
        "team_by_actor": {ME: "team:a", ALLY: "team:a", second: "team:b", FOE: "team:b"},
        "starting_positions": {ME: {"x": 3, "y": 6}, ALLY: {"x": 3, "y": 7}, second: {"x": 2, "y": 6},
                               FOE: {"x": 4, "y": 6}}})
    e.state.current_slot_index = e.state.initiative_order.index(ME)
    e.state.current_actor_id = ME
    e._system_start_turn()
    ready(e)
    e.state.actors[second].current_hp, e.state.actors[second].armor_class = 1, 5
    script(e, [19] + [4] * 20)
    use(e, "Unarmed Strike", second)
    assert e.state.actors[ALLY].temporary_hp == (4 if owned else 0)


@pytest.mark.parametrize("owned", [True, False])
def test_anchor_stops_a_push(owned):
    f = Fight([I + "anchor-between-heaven-and-earth"] * owned, qi=20)
    before = (f.me.position.x, f.me.position.y)
    f.me.reaction_available, f.e.state.current_actor_id = True, FOE
    script(f.e, [1])
    force_save(f.e, ME, "STR", dc=15, typed=True, condition=None, forcer=FOE, on_fail=[
        {"type": "forced_movement", "applies_to": "target", "distance_ft": 15, "direction": "away"}])
    assert ((f.me.position.x, f.me.position.y) == before) is owned
    assert f.pool("qi") == (18 if owned else 20)


@pytest.mark.parametrize("damage, pressed", [(3, True), (40, False)], ids=["warded-to-zero", "got-through"])
def test_void_ward_adept_presses_only_on_a_full_ward(damage, pressed):
    f = Fight([WARD, I + "void-ward-adept"], qi=20)
    f.foe_hits(damage)
    assert has(f.foe, "no_temp_hp") is pressed


def lightning_body(choice):
    f = Fight([BODY, I + "lightning-god-disciple"], qi=20, cl=10)
    name = next(c.display_name for c in f.e.legal_candidates()
                if c.display_name.startswith("Lightning-God Body: " + choice))
    press(f, name, target=None)
    return f


@pytest.mark.parametrize("order", [("Unarmed Strike", "Lightning Lash"),
                                   ("Lightning Lash", "Unarmed Strike")], ids=["strike-first", "lash-first"])
def test_lightning_god_shock_adds_one_d8_a_turn(order):
    f = lightning_body("Shock")
    body = []
    for name in order:
        start = press(f, name)
        body.append(sum(e.event_type == "DAMAGE_COMMITTED" and "lightning-god" in e.source_definition_id.replace("_", "-") for e in f.e.events[start:]))
    assert body == [2, 0]  # the body's own bonus and the d8, then nothing more that turn


@pytest.mark.parametrize("choice, speed, saved", [("Speed", [15, 5], [False, False]),
                                                  ("Reflex", [15], [True, False])])
def test_lightning_god_speed_and_reflex(choice, speed, saved):
    f = lightning_body(choice)
    assert speed_changes(f.me) == speed
    results = []
    for _ in range(2):
        f.me.reaction_available, f.e.state.current_actor_id = True, FOE
        script(f.e, [2, 2, 18, 18])
        start = len(f.e.events)
        force_save(f.e, ME, "DEX", dc=15, typed=True, condition=None, forcer=FOE, on_fail=[
            {"type": "damage", "applies_to": "target", "flat": 5, "damage_types": ["fire"]}])
        results.append(since(f, start, "SAVE_ROLLED")[0]["success"])
    assert results == saved


@pytest.mark.parametrize("owned, dice, balance", [(False, [], 20), (True, [18, 17, 2], 18), (True, [18, 2, 10], 19)])
def test_counter_chant_reaches_seventy_feet(owned, dice, balance):
    f = Fight([CHANT] + [I + "counter-chant-specialist"] * owned, qi=20, foe_cl=1)
    f.foe.position = f.foe.position.model_copy(update={"x": 17})
    f.me.reaction_available, f.e.state.current_actor_id = True, FOE
    start = len(f.e.events)
    script(f.e, dice)  # CL 1 rolls twice against CL 10, then the specialist answers
    typed_reactions.on_creature_event(f.e, f.foe, "technique_used", by=f.foe,
                                      source_id="TAL_SOUND_THUNDER_CLAP", hearing=True)
    assert [p["amount"] for p in since(f, start, "RESOURCE_SPENT")] == ([2] if owned else [])
    checks = since(f, start, "CHECK_ROLLED")
    assert len(checks) == int(owned)
    if owned:
        assert checks[0]["target"]["mode"] == "DISADVANTAGE"
        assert checks[0]["success"] is (balance == 19)  # only a win refunds 1 Qi
    assert f.pool("qi") == balance


@pytest.mark.parametrize("owned", [True, False])
def test_battlefield_physician_moves_after_reading_the_pulse(owned):
    f = Fight(["LIFE_BASE_READ_THE_PULSE"] + [I + "battlefield-physician"] * owned, qi=20)
    start = press(f, "Read the Pulse", target=ALLY)
    assert [p["distance_ft"] for p in since(f, start, "MOVEMENT_GRANTED")] == ([10] if owned else [])
