"""Analyze marks a foe on a good check, and every power that asks for an Analyzed foe works on that foe and on no other."""
from combat import attack_modes, stealth
from tests.foundation_fight import *
from tests.test_powers_blasts_growth import press

ANALYZE, EYE, FOCUS = "THE_HIDDEN_EYE_BASE_ANALYZE", "tianxia.talent.the_hidden_eye.", "resource:core.martial_focus"
RESEARCH = EYE + "research_talents_combat_payoffs_vs_analyzed_foes#"
STALK, COURT = EYE + "ambush_precision_evolutions#", EYE + "court_of_the_hidden_eye_martial_domain"
ARTS = EYE + "core_reconnaissance_counter_stalker_arts#"


def fight(*ids, cl=9, analyzed=True, die=19):
    """Me beside a foe, holding Focus; the foe Analyzed first unless told otherwise."""
    f = Fight([ANALYZE, *ids], focus=1, cl=cl)
    f.foe.position = f.me.position.model_copy(update={"x": f.me.position.x + 1})
    if analyzed:
        f.checks = [x.payload for x in press(f, "Analyze", FOE, dice=[die]) if x.event_type == "CHECK_ROLLED"]
        f.me.resources[FOCUS] = 1
    return f


def damage(events):
    strike_id = next(x.source_definition_id for x in events if x.event_type == "ATTACK_ROLLED")
    return [x.payload["expression"] for x in events if x.event_type == "DAMAGE_ROLLED" and x.source_definition_id != strike_id]


def strike(f, die=15, extra=()):
    f.me.turn_flags.pop("attack_action", None)
    return press(f, "Unarmed Strike", FOE, dice=(die, *extra, *[1] * 14))


def test_analyze():
    f = fight(cl=9)
    assert f.checks[0]["dc"] == 12 and damage(strike(f)) == ["2d6+0"] and damage(strike(f)) == [], "first hit each turn"
    assert not [c for c in f.e.legal_candidates() if c.display_name == "Analyze"], "once per creature"
    assert damage(strike(fight(cl=9, die=2))) == damage(strike(fight(cl=9, analyzed=False))) == [], "a failed check marks nobody"
    for ids, cl, economy, feet, skills in [
            ([], 9, "ACTION", 60, ["Investigation", "Perception"]), ([], 10, "BONUS_ACTION", 60, ["Investigation", "Perception"]),
            (["TAL_THE_HIDDEN_EYE_FAR_SIGHT_ANALYSIS"], 9, "ACTION", 120, ["Investigation", "Perception"]),
            ([EYE + "analysis_coordination_awareness_evolutions#rapid_analysis"], 9, "BONUS_ACTION", 60, ["Investigation", "Perception"]),
            ([EYE + "approach_talents_alternate_ways_to_analyze#social_read"], 9, "ACTION", 60, ["Investigation", "Perception", "Insight"])]:
        action = next(a for a in fight(*ids, cl=cl, analyzed=False).e.action_catalog.values() if a.display_name == "Analyze")
        check = action.parameters["typed"]["effects"][0]["actor_check"]
        assert (action.economy, action.range_ft, [row["skill"] for row in check["options"]]) == (economy, feet, skills), (ids, cl)


def test_on_my_hit():
    """Beyond Analyze's own dice: what each power adds, the Focus it leaves, and nothing against a foe not Analyzed."""
    for ability, cl, prone, rolled, focus in [
            (RESEARCH + "exploit_weakness", 9, False, "3d6+0", 1), (STALK + "fatal_opening", 9, False, "4d6+0", 0),
            (STALK + "fatal_opening", 10, False, "6d6+0", 0), (ARTS + "unseen_execution", 10, True, "5d8+0", 0),
            (ARTS + "unseen_execution", 10, False, None, 1)]:
        own = {9: "2d6+0", 10: "3d6+0"}[cl]
        for analyzed in (True, False):
            f = fight(ability, cl=cl, analyzed=analyzed)
            if prone:
                f._give(FOE, {"type": "condition", "condition": "prone", "applies_to": "target"})  # Advantage beside it
            expected = [own] + [rolled] * bool(rolled) if analyzed else []
            assert sorted(damage(strike(f))) == sorted(expected), (ability, analyzed)
            assert f.me.resources[FOCUS] == (focus if analyzed else 1), ability
    # Fatal Opening ignores Resistance to the strike's type for just that hit.
    f = fight(STALK + "fatal_opening")
    f.e.typed_passive_rows[FOE] = [{"feature_id": "ward", "block": "defense", "kind": "resistance", "damage_types": ["BLUDGEONING"]}]
    for expected in (7, 1):
        hit = next(x.payload for x in strike(f) if x.event_type == "DAMAGE_COMMITTED")
        assert (hit["damage_type"], hit["hp_damage"]) == ("BLUDGEONING", expected)
    f = fight(COURT, cl=10); f.me_uses("Court of the Hidden Eye"); f.me.resources[FOCUS] = 0
    assert sorted(damage(strike(f))) == ["2d8+0", "3d6+0"] and f.me.resources[FOCUS] == 1
    for ability, speed in ((RESEARCH + "sabotage_mobility", 20), (RESEARCH + "part_breaker", 15)):  # 5 x key modifier 2; halved
        for analyzed in (True, False):
            f = fight(ability, analyzed=analyzed); strike(f)
            assert f.e._effective_speed(f.foe) == (speed if analyzed else 30), ability
    for analyzed in (True, False):  # Prognosis: a failed Constitution save stops healing
        f = fight(RESEARCH + "prognosis", analyzed=analyzed); strike(f, extra=(1,)); f.foe.current_hp -= 20; before = f.foe.current_hp
        f._give(FOE, {"type": "healing", "flat": 10, "applies_to": "target"})
        assert f.foe.current_hp == before + 10 * (not analyzed)


def test_critical_range():
    def critical(f, die, hidden=False):
        if hidden:
            f.e._apply_condition(f.me, stealth.HIDDEN, "test", ME, expires_on="UNTIL_REMOVED")
        return any(x.payload.get("critical") for x in strike(f, die, (die,) * hidden) if x.event_type == "DAMAGE_ROLLED")
    gap, stalker = RESEARCH + "find_gap", STALK + "shadow_stalker"
    assert critical(fight(gap), 19) and not critical(fight(gap), 18) and not critical(fight(gap, analyzed=False), 19)
    assert critical(fight(stalker), 19, True) and not critical(fight(stalker), 19) and not critical(fight(stalker, analyzed=False), 19, True)
    assert critical(fight(stalker, cl=15), 18, True) and not critical(fight(stalker), 18, True)


def test_when_the_foe_acts():
    for ability, mode, ac, focus in [(RESEARCH + "identify_rhythms", "NORMAL", 2, 1), (ARTS + "perfect_counter_read", "DISADVANTAGE", 0, 0)]:
        for analyzed in (True, False):
            f = fight(ability, analyzed=analyzed)
            roll = next(x.payload for x in press(f, "Unarmed Strike", ME, dice=(12, 12, 1), who=FOE)
                        if x.event_type == "ATTACK_ROLLED" and x.payload["actor_id"] == FOE)  # not my strike back
            assert (roll["mode"], roll["target_ac"]) == ((mode, f.me.armor_class + ac) if analyzed else ("NORMAL", f.me.armor_class)), ability
            assert f.me.resources[FOCUS] == (focus if analyzed else 1), ability
    for analyzed, held, walked in ((True, 1, 30), (True, 0, 15), (False, 1, 0)):  # half my Speed, or all of it for Focus
        f = fight(RESEARCH + "follow_footwork", analyzed=analyzed); start = f.me.position; f.me.resources[FOCUS] = held
        f.foe.position = start.model_copy(update={"x": start.x + 6, "y": start.y}); f.me.reaction_available = True
        press(f, "Move to 11,6", who=FOE)
        assert f.e.grid.distance_ft(start, f.me.position) == walked, (analyzed, held)
    for analyzed, removed in ((True, ["ADVANTAGE"]), (False, None)):
        f = fight(RESEARCH + "discern_tells", analyzed=analyzed)
        assert attack_modes.owned_removals(f.e, f.foe, f.me, False) == removed
        assert attack_modes.owned_removals(f.e, f.me, f.foe, False) is None, "only attacks against me"


def test_persistent_analysis_counts_failed_attempts_against_the_same_foe():
    f = fight(RESEARCH + "persistent_analysis", analyzed=False)
    for _ in range(f.me.proficiency_bonus):
        press(f, "Analyze", FOE, dice=[1])
        f.me.resources[FOCUS] = 1
    ready(f.e)
    assert not any(c.display_name == "Analyze" for c in f.e.legal_candidates())
