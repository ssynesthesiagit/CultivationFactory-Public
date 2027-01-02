"""Qiweaving, Source, Space, Force and Illusion powers fire on their printed condition with the printed number. One table per shape."""
from combat import needle, placement_menu, typed_reactions
from combat.gate2_runtime_models import ActionIntent
from tests.foundation_fight import *
from tests.h1_support import duel, ready, script, use

T = "tianxia.talent."
PLANT, RESPOND = "ILLUSION_BASE_PLANT_FALSE_PREMISE", "TAL_ILLUSION_MISDIRECTION_RESPONSES"
CHAIN = T + "illusion.sensory_aura_tactical_illusions#premise_transfer_premise_chain"
PULSE = "SOURCE_BASE_SOURCE_PULSE"
WOMB = T + "source.dragon_vein_mantle_world_nailing_seals#stone_womb_preservation"


def qi(f):
    return f.me.resources["resource:core.qi"]


def has(f, who, ending):
    return any(c.condition_id.split(".actor:")[0].endswith(ending) for c in f.e.state.actors[who].conditions.values())


def act(f, name, target, *dice, who=ME):
    f.e.state.actors[who].action_available = True
    f.e.state.current_actor_id = who
    ready(f.e) if who == ME else None
    script(f.e, dice)
    n = len(f.e.events)
    use(f.e, name, target, actor_id=who)
    return f.e.events[n:]


def modes(events):
    return [e.payload.get("mode") for e in events if e.event_type == "ATTACK_ROLLED"]


def test_false_premise_loop():
    """The Illusion core loop: a failed save plants the mark, the marked foe's attack spends it on one printed response."""
    for option, ids, target, save, mode, keeps, price in [
            (0, [], ME, 2, "DISADVANTAGE", False, 0), (0, [], ALLY, 2, "DISADVANTAGE", False, 0),
            (1, [], ME, 2, "NORMAL", False, 0), (2, [], ME, 2, "NORMAL", False, 0), (3, [], ME, 2, "NORMAL", False, 0),
            (0, [CHAIN], ME, 2, "DISADVANTAGE", True, 1), (0, [CHAIN], ME, 19, "NORMAL", False, 0)]:
        f = Fight([PLANT, RESPOND, *ids], cl=10, qi=20)
        for row in f.e.typed_reaction_rows[ME]:
            for effect in row.get("effects") or []:
                if effect["type"] == "choose_effects":
                    effect["options"] = effect["options"][option:] + effect["options"][:option]
        act(f, "Plant False Premise", FOE, save)
        assert has(f, FOE, "mark.false_premise") == (save < 10)
        assert not has(f, FOE, "reaction_denied")
        before, feet = qi(f), f.foe.movement_remaining_ft
        events = act(f, "Unarmed Strike", target, 15, 3, 4, 4, who=FOE)
        assert modes(events) == [mode], (option, ids, target, save)
        assert has(f, FOE, "false_premise") == keeps and before - qi(f) == price, (option, ids)
        assert has(f, FOE, "reaction_denied") == (option == 1)
        assert feet - f.foe.movement_remaining_ft == (15 if option == 2 else 0)
        if option == 3:
            assert modes(act(f, "Unarmed Strike", FOE, 9, 3, 4, 4, who=ALLY)) == ["ADVANTAGE"]


def test_after_my_hit():
    """A rider on the owner's own hit: it needs the printed kind of hit, and Conductive Touch allows the Con save."""
    for ability, known, button, save, bonded, price in [
            (T + "qiweaving.foundation_weave_arts#conductive_touch", [], "Unarmed Strike", 2, True, 1),
            (T + "qiweaving.foundation_weave_arts#conductive_touch", [], "Unarmed Strike", 19, False, 1),
            (T + "qiweaving.foundation_weave_arts#conductive_touch", [PULSE], "Source Pulse", 2, False, 0)]:
        f = Fight([ability, *known], cl=10, qi=20)
        f.e.battlefield_document = {"base_ground": "stone"}
        before = qi(f)
        act(f, button, FOE, 15, save, 3, 3)
        assert has(f, FOE, "mark.qi_bond") == bonded, (button, save)
        assert before - qi(f) == price, (button, save)
    asked, real = [], needle.ask

    def step(engine, intent, checkpoint, chooser, choice_id, options, **kw):
        if choice_id != "choice:needle.rider_step":
            return real(engine, intent, checkpoint, chooser, choice_id, options, **kw)
        asked.append(kw.get("prompt"))
        return [options[-1]]

    needle.ask = step
    try:
        for button, steps in (("Source Pulse", True), ("Unarmed Strike", False)):
            f = Fight([PULSE, T + "source.vein_step_footwork"], cl=10, qi=20)
            f.e.battlefield_document = {"base_ground": "stone"}
            start = f.me.position
            asked.clear()
            act(f, button, FOE, 18, 4, 4, 4)
            assert bool(asked) == steps and (f.me.position != start) == steps, button
            assert not steps or f.e.grid.distance_ft(start, f.me.position) <= 10
    finally:
        needle.ask = real


def test_stone_womb_and_its_scripture():
    """Womb aims only at a downed ally; its scripture pays PB + key Temp HP when the shell ends, and only with it."""
    for scripture in (True, False):
        ids = [WOMB] + ([T + "source.source_womb_scripture"] if scripture else [])
        f = Fight(ids, cl=16, qi=20)
        ally = f.e.state.actors[ALLY]
        f.e.state.current_actor_id = ME; ready(f.e)
        assert not [c for c in f.e.legal_candidates() if "Womb" in c.display_name]
        ally.current_hp = 0
        f._give(ALLY, {"type": "condition", "condition": "unconscious", "applies_to": "target",
                       "duration": {"kind": "minutes", "amount": 1}})
        before = qi(f)
        act(f, "Stone Womb Preservation", ALLY)
        assert before - qi(f) == 4 and has(f, ALLY, "stone_shell") and not ally.temporary_hp
        f.e._remove_condition(ally, next(c.condition_id for c in ally.conditions.values() if "stone_shell" in c.condition_id), "test")
        action = next(a for a in f.e.action_catalog.values() if a.display_name == "Stone Womb Preservation")
        numbers = action.parameters["typed"]["numbers"]
        assert ally.temporary_hp == (numbers["pb"] + numbers["key_mod"] if scripture else 0), ally.temporary_hp


def test_answers():
    """Reactions that answer a push or a save: the printed trigger only, with the printed range, price and limit."""
    sleeve = T + "space.blink_guard_close_gate_spatial_displacement#sleeve_of_a_hundred_steps"
    f = Fight([sleeve], cl=10, qi=20)
    foe, ally = f.e.state.actors[FOE], f.e.state.actors[ALLY]
    ally.position = ally.position.model_copy(update={"y": 11})
    f.me.reaction_available = True
    assert typed_reactions.on_forced_movement(f.e, ally, foe, 30) == 30
    assert typed_reactions.on_forced_movement(f.e, f.me, foe, 30) == 10
    f.me.reaction_available = True
    assert typed_reactions.on_forced_movement(f.e, f.me, foe, 30) == 30
    for ability, cl, save_ability, on_fail, condition, price in [
            (T + "qiweaving.quiet_the_flaw_turbulence_reaction_1_cp", 10, "CON", None, "turbulent", 1),
            (T + "qiweaving.quiet_the_flaw_turbulence_reaction_1_cp", 10, "CON", None, "prone", 0),
            (T + "space.sovereign_dimensional_arts#return_from_elsewhere", 16, "CHA",
             [{"type": "teleport", "applies_to": "target", "distance_ft": 30}], None, 5),
            (T + "space.sovereign_dimensional_arts#return_from_elsewhere", 16, "CHA", None, "prone", 0)]:
        f = Fight([ability], cl=cl, qi=20)
        before, n = qi(f), len(f.e.events)
        f.save(ALLY, save_ability, success=False, condition=condition, on_fail=on_fail)
        rolled = [e.payload.get("mode") for e in f.e.events[n:] if e.event_type == "SAVE_ROLLED"]
        assert before - qi(f) == price and rolled == ["ADVANTAGE" if price else "NORMAL"], (ability, condition)


def test_sundering_pressure():
    """The augment adds two Impact dice against a Construct only, for 1 CP."""
    ability = T + "force.sundering_pressure_impact_augment_1_cp"
    for kind, button, dice, price in [("Construct", "Impact: Melee + Sundering Pressure", ["3d10+2", "2d10+0"], 1),
                                      ("Construct", "Impact: Melee", ["3d10+2"], 0),
                                      ("Humanoid", "Impact: Melee + Sundering Pressure", ["3d10+2"], 1)]:
        f = Fight(["TAL_FORCE_IMPACT", ability], cl=10, qi=20)
        f.e.state.actors[FOE].creature_types = (kind,)
        before = qi(f)
        events = act(f, button, FOE, 18, 4, 4, 4, 4, 4, 4)
        assert [e.payload.get("expression") for e in events if e.event_type == "DAMAGE_ROLLED"] == dice, (kind, button)
        assert before - qi(f) == price


def test_modulations_one_a_use_and_on_forged_techniques():
    """One Modulation a use; Twin-Aspect allows two on a two-Aspect Forged Technique, Shared Cost Scripture takes 1 CP off it."""
    q = T + "qiweaving."
    forged = {"technique_id": "test.gale", "name": "Gale", "action_type": "action", "base_form": {"form_id": "burst"},
              "primary_aspect_effect": {"talent_id": "FIRE_BASE_CONFLAGRATION", "talent_name": "Conflagration"}, "secondary_aspect_effects": [{"talent_id": "AIR_BASE_WIND_LASH", "talent_name": "Wind Lash"}]}
    e = duel([q + "gentle_modulation_1_cp", q + "distant_modulation_1_cp", q + "shared_cost_scripture_harmonic",
              q + "core_unweaving_control#twin_aspect_modulation", "FIRE_BASE_CONFLAGRATION", "AIR_BASE_WIND_LASH"], forged=[forged])
    costs = {a.display_name: dict(a.costs).get("resource:core.qi") for a in e.action_catalog.values()}
    assert (costs["Gale + Distant Modulation + Gentle Modulation"], costs["Gale + Shared Cost Scripture"]) == (4, 1)
    assert "Conflagration + Gentle Modulation" in costs and "Conflagration + Distant Modulation + Gentle Modulation" not in costs


def test_a_loose_end_undoes_only_patterns_up_to_its_rank():
    """One pattern unravelled leaves a thread out: a turn's start pulls the next one loose, the strongest holds, an Action ties it off."""
    patterns = {"execution_platform": "sabers.battleline_arcs_execution_presence#execution_platform_presence",
                "diamond_rime": "ice.thousand_facet_prison_crystal_weather_script_diamond_rime_body#diamond_rime_body",
                "ninefold": "metal.ninefold_adamant_body_grounded_juggernaut_apex"}
    f = Fight(["TAL_QIWEAVING_UNWEAVE_PATTERN"], allies=[T + name for name in patterns.values()], cl=10, qi=20)
    f.ally.team_id = "team:b"

    def worn():
        return [name for name in patterns if any(name in str(c.condition_id) for c in f.ally.conditions.values())]

    def turn_of(who):
        while True:
            use(f.e, "End turn", None, actor_id=f.e.deciding_actor().entity_id)
            if f.e.deciding_actor().entity_id == who:
                return

    turn_of(ALLY)
    for word in ("Execution Platform", "Diamond Rime", "Ninefold"):
        f.ally.resources.update(f.ally.resource_maximums)
        f.ally.action_available = f.ally.bonus_action_available = True
        use(f.e, next(c.display_name for c in f.e.legal_candidates() if word in c.display_name), None, actor_id=ALLY)
    assert worn() == list(patterns)
    turn_of(ME)
    act(f, "Unweave Pattern: A pattern on a creature", ALLY, 19, 19)
    assert worn() == ["diamond_rime", "ninefold"]
    for _ in range(2):
        turn_of(ALLY)
        assert worn() == ["ninefold"]
    use(f.e, "Break free", None, actor_id=ALLY)
    assert not [c for c in f.ally.conditions.values() if "loose_end" in c.condition_id]


def test_two_patterns_one_breath_takes_another_aimed_art():
    """Its Action is for a different technique: the art it is spent on is not "used" while its square is being chosen."""
    hill, fire = "What the Hill Was Holding", "Conflagration"
    e = duel([T + "qiweaving.two_patterns_one_breath", T + "harvesting_gathering.what_the_hill_was_holding", "FIRE_BASE_CONFLAGRATION"], cl=17)

    def aim(name):
        with placement_menu.query():
            root = next((c for c in e.legal_candidates() if c.display_name == name + " — choose a square"), None)
        if root:
            square = next(c.destination for c in placement_menu.cells(e, root) if c.metadata["hostiles_in_area"])
            e.execute_intent(ActionIntent(intent_id=name, decision_id=root.decision_id, candidate_id=root.candidate_id, state_version=root.state_version,
                                          actor_id=ME, target_ids=(), placement_destination=square))
        return bool(root)

    assert aim(hill)
    use(e, "Two Patterns, One Breath")
    assert [aim(hill), aim(fire)] == [False, True]
