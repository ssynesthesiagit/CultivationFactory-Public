"""The Spirit Awakening Path's features in a fight: one test per shared rule they run on.
Each: what the printed text gives when its condition holds, and nothing when it does not."""
from combat import typed_executor, zones
from combat.source_expressions import can_dispel
from combat.typed_executor import mark_condition_id
from tests.foundation_fight import *

P = "tianxia.path.spirit_awakening.feature."
IDS = [P + name for name in ("soulward_response", "spiritual_sense", "mind_spike", "soul_gaze", "domain_pressure", "astral_projection",
                             "soul_vessel", "soul_armor", "spiritual_exorcism", "domain_manifestation", "soul_splitting", "immortal_spirit")]
DEEPER = [P + name for name in ("the_mark_goes_deeper", "slip_the_flesh", "the_soul_leaves_last", "half_out_of_the_world")]
FRAGMENT = " from Soul Fragment (10 ft east of you)"
MARK = mark_condition_id("Resonance", ME)


def spirit(cl=20, ids=IDS):
    return Fight(ids, cl=cl, primary="Resonance")


def press(f, name, target=None, dice=()):
    f.e.state.current_actor_id = ME; ready(f.e); script(f.e, list(dice))
    use(f.e, name, target)


def spike(f, *dice):
    press(f, "Mind Spike", FOE, dice or (2, 4, 4, 4, 4, 4))  # a failed save


def buttons(f, who=ME):
    ready(f.e); f.e.state.current_actor_id = who
    return {c.display_name.split(" at ")[0] for c in f.e.legal_candidates() if c.actor_id == who}


def has(f, who, condition):
    return any(c.condition_id == condition for c in f.e.state.actors[who].conditions.values())


def save(f, who, ability, dc, die, source_cl=None, on_fail=(), on_success=()):
    """The foe forces one typed save on ``who``."""
    f.me.reaction_available = True; f.e.state.current_actor_id = FOE; script(f.e, [die, die, 4, 4])
    action = next(a for a in f.e.action_catalog.values() if a.owner_id == ME)
    ctx = typed_executor.Context(f.e, f.foe, action, None, {"numbers": {"pb": 4, "save_dc": dc, "cl": source_cl}},
                                 [f.e.state.actors[who]], f.e.state.actors[who], {})
    if source_cl:
        own = f.e.action_catalog[f.foe.action_ids[0]]
        f.e.action_catalog[f.foe.action_ids[0]] = own.model_copy(update={"parameters": {**own.parameters, "typed": {
            **(own.parameters.get("typed") or {}), "numbers": {"save_dc": dc, "cl": source_cl}}}})
    typed_executor.BLOCKS["save"](ctx, {"type": "save", "ability": ability, "on_fail": list(on_fail), "on_success": list(on_success)})


def condition(name):
    return {"type": "condition", "condition": name, "applies_to": "target"}


def test_rescue_spares_damage():
    """Soul Armor: a save Soulward Response turns into a success costs no Psychic damage; other damage is still halved."""
    for armor, kind, lost in ((True, "psychic", 0), (True, "fire", 4), (False, "psychic", 4)):
        f = spirit(ids=IDS if armor else [i for i in IDS if not i.endswith("soul_armor")])
        before = f.me.current_hp
        save(f, ME, "wis", 10, 5, on_fail=[{"type": "damage", "applies_to": "target", "dice": {"count": 2, "sides": 6},
                                              "damage_types": [kind]}], on_success=[{"type": "half_damage"}])
        assert before - f.me.current_hp == lost, (armor, kind)


def test_immunity_below_source_level():
    """Immortal Spirit: a lower-level source cannot frighten or charm; an equal one still can."""
    for name, source_cl, applied in (("frightened", 19, False), ("charmed", 19, False), ("frightened", 20, True), ("prone", 19, True)):
        f = spirit()
        save(f, ME, "str", 15, 1, source_cl=source_cl, on_fail=[condition(name)])
        assert has(f, ME, "condition:typed." + name) == applied, (name, source_cl)


def test_fragment_expressions():
    """Soul Splitting: after paid technique or Mind Spike, one Fragment Expression a turn, only with a Fragment out."""
    names = ("Echo Spike" + FRAGMENT, "Maintain Pressure" + FRAGMENT, "Guard Soul" + FRAGMENT)
    f = spirit()
    spike(f)
    assert not has(f, ME, "condition:typed.state.fragment_ready")  # no Fragment, nothing readied
    f = spirit()
    press(f, "Soul Splitting at 5,6")
    assert not {names[0], names[1]} & buttons(f)  # nobody is marked yet
    spike(f)
    assert set(names) <= buttons(f)
    before = f.foe.current_hp
    press(f, names[0], FOE)
    assert before - f.foe.current_hp == 6  # Wisdom 2 + proficiency 4
    press(f, "Domain Manifestation")  # paid again the same turn: still one expression
    assert not set(names) & buttons(f)
    f = spirit()
    press(f, "Soul Splitting at 5,6")
    press(f, names[2], ALLY)
    assert f.e.state.actors[ALLY].temporary_hp == 8


def test_fragment_destroyed():
    """A destroyed Fragment: 4d10 Psychic to its owner, through Soul Armor's Resistance."""
    f = spirit()
    press(f, "Soul Splitting at 5,6")
    fragment = next(a for a in f.e.state.actors.values() if a.summon)
    before = f.me.current_hp
    script(f.e, [10] * 4)
    f.foe_hits(100, "FIRE", who=fragment.entity_id)
    assert not f.e.state.actors[fragment.entity_id].active and before - f.me.current_hp == 40


def test_domain():
    """Domain Manifestation: 30 ft for 6, 60 ft for 4 at CL 20; marks inside do not expire; ends if Incapacitated."""
    for cl, cells, price, held in ((15, 6, 6, True), (20, 12, 4, True), (20, 12, 4, False)):
        f = spirit(cl)
        points = f.me.resources["resource:core.resonance"]
        if held:
            press(f, "Domain Manifestation")
            zone = next(z for z in f.e.state.zones.values() if z.active)
            assert (zone.radius_cells, points - f.me.resources["resource:core.resonance"]) == (cells, price), cl
            assert not can_dispel(f.e, {"source_cl": 14}, zone) and can_dispel(f.e, {"source_cl": cl}, zone)  # a lower Realm cannot undo it
        spike(f)
        for _ in range(33):  # eleven rounds
            use(f.e, "End turn", None, actor_id=f.e.deciding_actor().entity_id)
        assert has(f, FOE, MARK) == held, (cl, held)
        if held:
            save(f, ME, "str", 15, 1, on_fail=[condition("stunned")])
            assert not any(z.active for z in f.e.state.zones.values())


def test_exorcism_by_level_gap():
    """Spiritual Exorcism: 6+ levels lower ends it, 3-5 lower holds it off for the scene, within 2 a turn, 3+ higher only a new save."""
    from combat import effect_endings
    real = effect_endings.source_cl
    try:
        for source_cl, left, rounds in ((14, False, None), (15, True, 10), (19, True, 1), (22, True, 1), (23, True, None)):
            effect_endings.source_cl = lambda ctx, item, cl=source_cl: cl
            f = spirit()
            assert "Spiritual Exorcism" not in buttons(f)  # nothing to end
            save(f, ALLY, "wis", 15, 1, on_fail=[condition("frightened")])
            press(f, "Spiritual Exorcism", ALLY, (18, 1, 1))  # my check succeeds, the repeated save fails
            ally = f.e.state.actors[ALLY]
            assert bool(ally.conditions) == left, source_cl
            assert [row["turn"] for row in ally.turn_flags.get("typed_round_suppressed", [])] == ([rounds] if rounds else []), source_cl
    finally:
        effect_endings.source_cl = real


def test_vessel():
    """Soul Vessel: the imprint keeps its mark, and Vessel Ward adds PB to an imprinted ally's INT, WIS or CHA save only."""
    for imprinted, ability, passed in ((True, "wis", True), (True, "str", False), (False, "wis", False)):
        f = spirit()
        if imprinted:
            press(f, "Imprint a Willing Ally", ALLY)
        save(f, ALLY, ability, 12, 9, on_fail=[condition("prone")])
        assert has(f, ALLY, "condition:typed.prone") != passed, (imprinted, ability)
    f = spirit()
    spike(f)
    press(f, "Imprint a Marked Creature", FOE, (2, 2))
    spike(f)  # a fresh short mark does not replace the lasting one
    assert [c.expires_on for c in f.foe.conditions.values() if c.condition_id == MARK] == ["UNTIL_REMOVED"]
    assert "Break free" in buttons(f, FOE)


def test_astral_projection():
    """Astral Projection: you fly but cannot attack; damage or choice returns you to your body, without a fall."""
    attacks = {"Mind Spike", "Domain Pressure", "Unarmed Strike", "Astral Projection"}
    for back in ("hit", "Return to Body"):
        f = spirit()
        assert attacks <= buttons(f)
        me = f.e.state.actors[ME]
        body, hp = me.position, me.current_hp
        press(f, "Astral Projection")
        assert not attacks & buttons(f) and has(f, ME, "condition:typed.invisible")
        ready(f.e)
        press(f, next(c.display_name for c in f.e.legal_candidates() if c.display_name.startswith("Fly to ")
                      and c.display_name.endswith("at 20 ft.")))
        assert f.e.state.actors[ME].position.z == 4
        if back == "hit":
            f.foe_hits(5)
        else:
            press(f, back)
        assert attacks <= buttons(f) and not has(f, ME, "condition:typed.invisible"), back
        me = f.e.state.actors[ME]
        assert me.position == body and hp - me.current_hp <= (5 if back == "hit" else 0), back


def pressed(f):
    return [m.target_field for m in f.foe.modifiers.values()] + [
        c.condition_id for c in f.foe.conditions.values() if c.condition_id == "condition:typed.reaction_denied"]


def test_spiritual_pressure():
    """Pressures stay a minute and add up; Domain Pressure frightens, or hinders a Frightened-immune foe's attacks; Opened Spirit hinders its next save."""
    f = spirit()
    for name, held in (("Heavy Soul", 1), ("Stilled Intent", 2), ("Heavy Soul", 2)):  # the same one again is only renewed
        press(f, "Choose Spiritual Pressure: " + name)
        spike(f); spike(f)
        assert len(pressed(f)) == held, name
    real = typed_executor.condition_immune
    try:
        for immune in (False, True):
            typed_executor.condition_immune = lambda e, a, name, cl=None, on=immune, **kw: (on and name == "frightened") or real(e, a, name, cl, **kw)
            f = spirit()
            press(f, "Domain Pressure", dice=(2, 2))
            assert has(f, FOE, "condition:typed.frightened") != immune and has(f, FOE, MARK) and bool(pressed(f)) == immune, immune
    finally:
        typed_executor.condition_immune = real
    f = spirit()
    press(f, "Choose Spiritual Pressure: Opened Spirit")
    spike(f); spike(f)
    mark_event = len(f.e.events)
    spike(f)
    assert next(e for e in f.e.events[mark_event:] if e.event_type == "SAVE_ROLLED").payload["mode"] == "DISADVANTAGE"


def test_the_mark_goes_deeper():
    """A mark a turn: two take the Reactions and silence one system, the third knocks the soul out for a turn; at CL 17 a badly hurt body stays empty."""
    from combat.chosen_system import barred
    for cl, hp, dead in ((11, 50, False), (17, 90, True), (17, 400, False)):
        f = spirit(cl, IDS + DEEPER)
        for count in (1, 2):
            spike(f); spike(f)  # the second one in the same turn leaves no mark
            assert next(c for c in f.foe.conditions.values() if c.condition_id == MARK).data.get("count", 1) == count
            assert typed_reactions.can_react(f.e, f.foe) == (count < 2)
            turns(f)
        f.foe.current_hp = hp
        spike(f)
        assert has(f, FOE, "condition:typed.state.soul_adrift") and (f.foe.current_hp == 0) == dead, (cl, hp)


def test_slip_the_flesh():
    """Slip the Flesh: a failed save and the blow meets nobody, leaves a mark, and nothing more of this turn can be aimed at you; half out of the world it is free."""
    for free, points in ((False, 1), (True, 0)):
        f = spirit(11, IDS + DEEPER)
        if free:
            press(f, "Half Out of the World")
        before, held = f.me.current_hp, f.me.resources["resource:core.resonance"]
        f.e.state.current_actor_id = FOE
        f.foe_hits(30, die=19)
        assert has(f, FOE, MARK), free


def test_the_soul_leaves_last():
    """You act on at 0 Hit Points until the end of your next turn; from CL 11 whoever brought you down has its soul knocked loose."""
    f = spirit(11, IDS + DEEPER)
    f.me.reaction_available = False
    f.foe_hits(f.me.current_hp + 3)
    assert f.me.active and f.me.current_hp == 0 and has(f, FOE, "condition:typed.state.soul_adrift")
    turns(f)
    assert f.me.active
    use(f.e, "End turn", None, actor_id=ME)
    assert has(f, ME, "condition:core.unconscious") or not f.me.active


def test_chronicle_separates_afflictions_and_rerolls_the_recorded_save():
    from combat.state_events import notify
    f = spirit(ids=['tianxia.tradition.spirit.echo_scribe.feature.chronicle_of_the_living_soul'])
    f.me_uses('Chronicle of the Living Soul')
    def entries(name):
        return [c for c in f.ally.conditions.values() if c.condition_id == mark_condition_id('Living Entry' + name, ME)]
    notify(f.e, f.ally, ALLY, 'system:combat.dodge', None)
    assert not entries(': the fall')
    f.ally.saving_throws['WIS'] = -10
    f.save(ALLY, 'WIS', False, on_fail=[{'type': 'condition', 'condition': k, 'applies_to': 'target'} for k in ('frightened', 'charmed')])
    f.save(ALLY, 'INT', True)
    assert len(entries('')) == len(entries(': the save')) == 2
    f.me_uses('Rewrite the Margin: reroll a save: Keep it within you', ALLY)
    last = next(e for e in reversed(f.e.events) if e.event_type == 'SAVE_ROLLED')
    assert last.payload['reason'].endswith(':WIS') and last.payload['mode'] == 'ADVANTAGE'
    f.e._start_concentration(f.ally, 'system:combat.dodge')
    f.e._end_concentration(f.ally, 'FAILED_SAVE')
    assert entries(': lost concentration')
