"""Trap, Smoke, Verdant Growth, Hunger and Dark powers fire on their printed condition with the printed number. One table per shape."""
from combat.effect_cover import granted
from combat.gate2_runtime_models import ActionIntent
from tests.foundation_fight import *
from tests.h1_support import use

T = "tianxia.talent."
SMOKE = ["SMOKE_BASE_SMOKE_VEIL", "SMOKE_BASE_SMOKE_TRACE", "SMOKE_BASE_SMOKE_RESPONSES"]
WISP = "TAL_SMOKE_CINDER_WISP"
ARTS = T + "smoke.core_incense_smothering_arts#"
CALM = T + "smoke.incense_calm_bonus_action_1_cp"
STRIKE = "TAL_VERDANT_GROWTH_SEED_THORN_STRIKE"


def fight(ids, cl=16):
    return Fight(ids, qi=9, cl=cl)


def lost(f, before, who=FOE):
    return before - f.e.state.actors[who].current_hp


def marks(f):
    return [c for c in f.foe.conditions.values() if ".mark." in c.condition_id]


def strike(f, times=1):
    for _ in range(times):
        f.e.state.current_actor_id, f.me.action_available = ME, True
        script(f.e, [15, 15, 1, 1, 1, 1])
        f.me_uses("Seed-Thorn Strike", FOE)


def sow(f, beside):
    if beside:
        f.me.bonus_action_available, at = True, f.e.state.actors[beside].position
        use(f.e, f"Sow Living Claim at {at.x},{at.y}")


def legal(f, name):
    return any(c.display_name == name for c in f.e.legal_candidates() if c.actor_id == ME)


def veil(f):
    f.me_uses("Smoke Veil at 4,5")
    f.me.action_available = True


def foe_walks(f, to, dice, who=FOE):
    f.e.state.current_actor_id = who
    f.e.state.actors[who].movement_remaining_ft = 30
    f.me.reaction_available = f.ally.reaction_available = False
    step = next(c for c in f.e.legal_candidates() if c.actor_id == who and c.kind == "MOVE" and c.destination
                and (c.destination.x, c.destination.y) == to)
    script(f.e, list(dice))
    f.e.execute_intent(ActionIntent(intent_id=f"m{len(f.e.events)}", decision_id=step.decision_id,
                                    candidate_id=step.candidate_id, state_version=step.state_version,
                                    actor_id=who, destination=step.destination))


def test_traps_spring_when_a_foe_walks_in():
    wire = T + "trap.razor_wire_snare"
    rows = (  # ids, button, the foe's way in, dice, damage at CL 5, prone
        (["TRAP_BASE_SET_TRAP", "TRAP_BASE_DART_MECHANISM"], "Dart Mechanism: Dart", (18, 3, 2), 7, False),
        (["TRAP_BASE_SET_TRAP", "TRAP_BASE_TRIPWIRE"], "Tripwire", (1,), 0, True),
        (["TRAP_BASE_SET_TRAP", "TRAP_BASE_TRIPWIRE", wire], "Tripwire", (1, 6, 6), 12, True),
        (["TRAP_BASE_SET_TRAP", "TRAP_BASE_TRIPWIRE", wire], "Tripwire", (20,), 0, False),
    )
    for ids, button, dice, damage, prone in rows:
        f = fight(ids, cl=5)
        assert not any(c.display_name == "Set Trap" for c in f.e.legal_candidates())
        f.foe.position = f.foe.position.model_copy(update={"x": 7, "y": 5})
        f.me_uses(f"{button} at 4,5")
        hp = f.foe.current_hp
        assert lost(f, hp) == 0
        foe_walks(f, (4, 5), dice)
        assert lost(f, hp) == damage, (ids, dice)
        assert any(c.condition_id.endswith("prone") for c in f.foe.conditions.values()) is prone, (ids, dice)


def test_a_trap_gathers_one_of_its_dice_every_round_it_waits():
    from combat import prefight
    from combat.traps import owned
    lost_after = []
    for waits in (0, 2, 6, "set before the fight"):
        f = fight(["TRAP_BASE_SET_TRAP", "TRAP_BASE_DART_MECHANISM"], cl=5)
        if waits == "set before the fight":
            options = prefight.options(f.e.action_catalog.values(), ME)
            with picking("Dart Mechanism"):
                prefight.cast(f.e, f.me, {"prefight": {"picks": [options[0]["action_id"]], "options": options}})
            at = next(zone.center for zone in owned(f.e, f.me) if zone.trigger_profile["name"] == "Dart Mechanism")
        else:
            f.me_uses("Dart Mechanism: Dart at 4,5")
            for _ in range(waits):
                turns(f)
            at = f.me.position.model_copy(update={"x": 4, "y": 5})
        f.foe.position, hp = at.model_copy(update={"x": at.x + 1}), f.foe.current_hp
        foe_walks(f, (at.x, at.y), [18] + [1] * 9)
        lost_after.append(lost(f, hp))
    assert [amount - lost_after[0] for amount in lost_after] == [0, 2, 4, 4]  # at most the Proficiency Bonus


def test_a_trap_leaves_its_makers_side_alone():
    f = fight(["TRAP_BASE_SET_TRAP", "TRAP_BASE_TRIPWIRE"], cl=5)
    f.ally.position = f.ally.position.model_copy(update={"x": 4, "y": 7})
    f.me_uses("Tripwire at 4,5")
    foe_walks(f, (4, 5), (1,) * 6, who=f.ally.entity_id)
    assert not any(c.condition_id.endswith("prone") for c in f.ally.conditions.values())


def test_smoke_veil_grows_with_level():
    for cl, cells in ((1, 4), (5, 16), (11, 36)):
        f = fight(SMOKE, cl=cl)
        veil(f)
        assert len(list(f.e.state.zones.values())[-1].affected_cells) == cells, cl


def test_incense_calm_needs_the_veil():
    for inside, temp in ((True, 6), (False, 0)):
        f = fight(SMOKE + [CALM], cl=5)
        if inside:
            veil(f)
        f.me_uses("Incense Calm", ME)
        assert f.me.temporary_hp == temp, inside


def test_cinder_without_flame_is_stronger_in_the_veil():
    for inside, damage in ((True, 25), (False, 20)):
        f = fight(SMOKE + [WISP, ARTS + "cinder_without_flame"])
        if inside:
            veil(f)
        hp = f.foe.current_hp
        script(f.e, [15, 15, 5, 5, 5, 3, 3, 2, 2, 2])
        f.me_uses("Cinder Wisp", FOE)
        assert lost(f, hp) == damage, inside


def test_smoke_tags_and_trips_only_inside_the_area():
    from combat import typed_reactions

    mirror = T + "smoke.choking_clouds_walls_chimney_teleports#smoke_mirror_trail"
    for inside in (True, False):
        f = fight(SMOKE + [mirror])
        if inside:
            veil(f)
        f.e.state.current_actor_id = FOE
        typed_reactions.on_creature_event(f.e, f.foe, "became_hidden")
        assert bool(marks(f)) is inside

        domain = T + "smoke.smoke_domain_court_of_hidden_witnesses_domain"
        f = fight(SMOKE + [domain, ARTS + "ashen_court_record"])
        if inside:
            f.me_uses("Smoke Domain: Court of Hidden Witnesses at 4,5")
        f.foe.action_available = True
        f.e.state.current_actor_id = FOE
        f.me.reaction_available = f.ally.reaction_available = False
        script(f.e, [1, 1, 1])
        use(f.e, "Unarmed Strike", ME, actor_id=FOE)
        assert bool(marks(f)) is inside

        f = fight(SMOKE + [ARTS + "soot_eats_the_path"])
        if inside:
            veil(f)
        f._give(FOE, {"type": "mark", "mark": "Smoke Trace", "applies_to": "target",
                      "duration": {"kind": "until_end_of_your_next_turn"}})
        hp = f.foe.current_hp
        foe_walks(f, (4, 5), (2, 5, 5, 5))
        assert lost(f, hp) == (15 if inside else 0)
        assert bool(marks(f)) is not inside


def test_thorn_crown_spends_a_growth_mark():
    crown = T + "verdant_growth.core_botanical_mastery#thorn_crown_reversal"
    for hits, taken, back in ((0, 30, 0), (1, 26, 4)):
        f = fight([STRIKE, crown], cl=11)
        for _ in range(hits):
            f.me.action_available = True
            script(f.e, [15, 15, 1, 1, 1, 1, 1])
            f.me_uses("Seed-Thorn Strike", FOE)
        assert [c.data["count"] for c in marks(f)] == ([hits] if hits else [])
        hp, ally = f.foe.current_hp, f.ally.current_hp
        f.me.reaction_available = True
        f.foe_hits(30, who=ALLY)
        assert (lost(f, ally, ALLY), lost(f, hp)) == (taken, back), hits


def test_shadow_bolt_adds_a_die_in_darkness():
    for dark, damage in ((False, 12), (True, 16)):
        f = fight(["DARK_BASE_DARKNESS", "DARK_BASE_SHADOW_BOLT"], cl=5)
        if dark:
            f.me_uses("Darkness at 4,7")
            f.me.action_available = True
        hp = f.foe.current_hp
        script(f.e, [15] * (1 if dark else 2) + [5, 5, 4, 4])  # beside the foe: Disadvantage, but neither sees the other in the dark
        f.me_uses("Shadow Bolt", FOE)
        assert lost(f, hp) == damage, dark


def test_eternal_darkness_stays():
    f = fight(["DARK_BASE_DARKNESS", T + "dark.eternal_darkness_shadow_walker#eternal_darkness"], cl=12)
    f.me_uses("Darkness + Eternal Darkness at 4,7")
    zone = list(f.e.state.zones.values())[-1]
    assert zone.duration_rounds is None and not zone.concentration_link
    assert f.me.resources["resource:core.qi"] == 7


def test_growth_marks_pay_for_responses():
    """Growth Marks within 60 feet, on whoever bears them, pay for one Verdant Response a turn; a mark set beside a Living Claim feeds it."""
    feed, grafts = "TAL_VERDANT_GROWTH_FEED_THE_ROOT", T + "verdant_growth.rooted_lineage_overgrowth_medicinal_grafts#"
    for owned, hits, response, who, damage, ends, speed, defense in (
            ([], 1, "Thorn", FOE, 2 + 4, 0, 0, (0, 0)), ([], 1, "Root", FOE, 0, 0, 15, (0, 0)), ([], 2, "Bind", FOE, 0, 0, 0, (0, 0)),
            ([], 1, "Shelter", ALLY, 0, 0, 0, (2, 0)), ([grafts + "shelter_grove_posture"], 1, "Shelter", ALLY, 0, 0, 0, (2, 4))):
        f = Fight([STRIKE, feed, *owned], cl=6)
        name, target = f"Verdant Response: {response}", f.e.state.actors[who]
        assert not legal(f, name)
        for _ in range(hits):
            assert response != "Bind" or not legal(f, name)
            strike(f)
        hp, feet = f.foe.current_hp, f.e._effective_speed(target)
        script(f.e, [2, 4])
        use(f.e, name, who)
        assert (hp - f.foe.current_hp, sum(c.data["count"] for c in marks(f) if "growth" in c.condition_id), feet - f.e._effective_speed(target)) == (damage, ends, speed if response != "Bind" else feet), response
        assert (granted(f.e, FOE, target), target.temporary_hp) == defense, owned
        strike(f, 3)
        assert not legal(f, "Verdant Response: Thorn")  # one a turn


def test_living_claims_feed_and_guard():
    feed, claim = "TAL_VERDANT_GROWTH_FEED_THE_ROOT", "TAL_VERDANT_GROWTH_SOW_LIVING_CLAIM"
    refusal = T + "verdant_growth.rooted_lineage_overgrowth_medicinal_grafts#bramble_refusal"
    spill = T + "verdant_growth.rooted_lineage_overgrowth_medicinal_grafts#hungry_root_drinks_the_spill"
    for beside, fed in ((FOE, 1), (None, 0)):
        f = Fight([STRIKE, feed, claim], cl=6)
        sow(f, beside)
        strike(f, 2)
        assert f.me.resources["resource:named.root_feed"] == fed  # once a turn
    for beside, damage, mode in ((ME, 4 + 4, "DISADVANTAGE"), (None, 0, "NORMAL")):
        f = Fight([STRIKE, claim, refusal], cl=6)
        sow(f, beside)
        strike(f)
        hp, start = f.foe.current_hp, len(f.e.events)
        f.e.state.current_actor_id, f.foe.action_available = FOE, True
        script(f.e, [4, 2, 15, 15, 1, 1])
        use(f.e, "Unarmed Strike", ME, actor_id=FOE)
        assert (hp - f.foe.current_hp, [e.payload["mode"] for e in f.e.events[start:] if e.event_type == "ATTACK_ROLLED"]) == (damage, [mode])
    for beside, fed in ((ALLY, 1), (None, 0)):
        f = Fight([feed, claim, spill], cl=6)
        sow(f, beside)
        f.heal(ALLY, 5)
        assert f.me.resources["resource:named.root_feed"] == fed
