"""Force, formations, chains, fire and gravity: one table per shared rule, one row per ability.
Each row: what the printed text gives when its condition holds, and nothing when it does not."""
from combat import action_geometry, needle, typed_reactions, zones
from combat import typed_executor as T
from combat.gate2_runtime_models import Position
from tests.foundation_fight import *

T_ = "tianxia.talent."
ARRAYS = T_ + "formations.nine_palaces_killing_array_mountain_sealing_great_array_battlefield_reversal#mountain_sealing_great_array"
BOUND = T_ + "chains.world_bound_in_chains_heaven_dragging_chain#world_bound_in_chains"
LINKS = T_ + "chains.chains_domain_court_of_the_ten_thousand_links_chains_domain"
SPARK, STORM = T_ + "fire.first_spark_that_burned_the_sky", T_ + "fire.sun_devouring_firestorm"
SEED, GARDEN = T_ + "flowers.exploding_seed_blossom", T_ + "flowers.garden_of_infinite_blossoms_immortal_lotus_seed"
DIAGRAM, GATE = T_ + "formations.heaven_and_earth_become_the_diagram", T_ + "death.the_grave_emperor_opens_the_ninth_gate"


def fight(ability, cl=17):
    return Fight([ability] if isinstance(ability, str) else ability, cl=cl, qi=30, focus=1)


def offered(f, words, at="", target=None):
    f.e.state.current_actor_id = ME; ready(f.e)
    return [c for c in f.e.legal_candidates() if c.actor_id == ME and words in c.display_name and at in c.display_name
            and target in (None, *c.target_ids)]


def press(f, words, dice=(), target=None, at=""):
    c = offered(f, words, at, target)[0]
    script(f.e, list(dice))
    f.e.execute_intent(ActionIntent(intent_id=f"i{len(f.e.events)}", decision_id=c.decision_id, candidate_id=c.candidate_id, actor_id=ME,
                                    state_version=c.state_version, target_ids=c.target_ids or (), destination=c.destination))


def starts(f, who, dice=()):
    actor = f.e.state.actors[who]
    f.e.state.current_actor_id = who
    actor.turn_flags.clear(); script(f.e, list(dice))
    typed_reactions.on_turn_start(f.e, actor); zones.on_turn_start(f.e, actor)


def moved(f, who, how, *args):
    """How far a teleport or a push takes one creature, in feet."""
    actor = f.e.state.actors[who]
    action = next(a for a in f.e.action_catalog.values() if a.owner_id == ME)
    ctx = T.Context(f.e, f.e.state.actors[FOE], action, None, {"numbers": {"pb": 4, "save_dc": 15, "cl": 17}}, [actor], actor, {})
    before = actor.position
    how(ctx, actor, *args)
    return f.e.grid.distance_ft(before, actor.position)


def has(f, who, ending):
    return any(c.condition_id.endswith(ending) for c in f.e.state.actors[who].conditions.values())


def test_sealed_places():
    """Teleporting out takes a Charisma save; only the array that prints damage deals it, also at its edge."""
    for ability, words, hurt in ((ARRAYS, "Mountain-Sealing", 24), (BOUND, "World Bound", 0)):
        f = fight(ability); press(f, words, at=" at 5,6")
        away = (T.teleport_subject, Position(x=14, y=2))
        f.foe.turn_flags.clear(); script(f.e, [1] + [4] * 6); full = f.foe.current_hp
        assert moved(f, FOE, *away) == 0 and full - f.foe.current_hp == hurt, ability
        assert moved(f, ALLY, T.teleport_subject, Position(x=14, y=9)) > 0, ability
        f.foe.turn_flags.clear(); script(f.e, [20]); assert moved(f, FOE, *away) > 0, ability
    f = fight(ARRAYS); press(f, "Mountain-Sealing", at=" at 5,6"); script(f.e, [1] + [4] * 6); full = f.foe.current_hp
    assert zones.edge_save(f.e, f.foe, f.foe.position, Position(x=14, y=6)) and full - f.foe.current_hp == 24


def test_moved_less():
    """An ally inside is pushed 15 or 20 feet less, a foe the whole way; the free step after resisting a shove is not shortened."""
    for ability, words, at, less in ((LINKS, "Chains Domain: Court", "", 15), (BOUND, "World Bound", " at 5,6", 20)):
        f = fight(ability); f.ally.position = Position(x=5, y=6); press(f, words, at=at)
        f.me.resources["resource:core.qi"] = 0  # my own Reaction would shorten it too
        push = lambda ctx, who: T._push(ctx, who, 30, pull=False)
        assert moved(f, ALLY, push) == 30 - less, ability
        assert not any(r.get("forced_movement_ft") for r in T.condition_rules(f.foe)), ability


    f = fight(LINKS); press(f, "Chains Domain: Court"); f.foe.position = Position(x=4, y=7); before = f.ally.position
    chosen, needle.ask = needle.ask, lambda engine, intent, cp, chooser, cid, options, **kw: list(options)[-1:]
    try:
        f.e.state.current_actor_id = FOE; ready(f.e); f.e.state.current_actor_id = FOE
        script(f.e, [20] * 3); use(f.e, "Shove: Push 5 ft", ALLY, actor_id=FOE)
    finally:
        needle.ask = chosen
    assert f.e.grid.distance_ft(before, f.ally.position) == 5


def test_marked_places():
    """A mark set on a surface makes that place an origin of what starts from the mark, within its printed reach."""
    f = fight(["TAL_FORCE_SET_ANCHOR", "TAL_FORCE_IMPACT"])
    impact = next(a for a in f.e.action_catalog.values() if a.owner_id == ME and a.display_name.startswith("Impact"))
    assert not action_geometry.origins(f.e, f.me, impact)
    press(f, "Set Anchor", at=" at 1,6")
    assert [row["label"] for row in action_geometry.origins(f.e, f.me, impact)] == ["Pressure Anchor centred on 1,6"]
    f.me.position = Position(x=16, y=6); assert not action_geometry.origins(f.e, f.me, impact)
    f = fight("INK_BASE_PRESS_MARK"); press(f, "Surface or object", at=" at 2,5")
    assert [z.trigger_profile.get("mark") for z in f.e.state.zones.values()] == ["Ink Mark"]


def test_size_limits():
    """Gravitic Push moves a Large or smaller creature at CL 4 and a Huge one from CL 5."""
    for cl, size, feet in ((4, "Medium", 15), (4, "Huge", 0), (5, "Huge", 15), (17, "Huge", 20)):
        f = fight(T_ + "gravity.field_arts#gravitic_push", cl); f.foe.size_category = size
        before = f.foe.position; press(f, "Gravitic", [1] * 3, FOE)
        assert f.e.grid.distance_ft(before, f.foe.position) == feet, (cl, size)


def test_later_parts():
    """What an area does later is offered from the printed turn on, the printed number of times, and only where the area lies."""
    for ability, first, later, times, damage in ((SPARK, "Area", "First Spark erupts", 1, 20), (SEED, "end of your next turn", "Exploding Seed bursts", 1, 18),
                                                 (STORM, "Firestorm", "Fire Pillar", 3, 8)):
        f = fight(ability); f.ally.position = Position(x=15, y=1); f.ally.maximum_hp = f.ally.current_hp = 500
        press(f, first, [1] + [1] * 30, at=" at 5,6"); assert not offered(f, later), ability
        starts(f, ME, [1] * 5); apart = f.ally.current_hp
        for _ in range(times):
            before = f.foe.current_hp; press(f, later, [1] + [2] * 20, at=" at 4,6" if ability == STORM else "")
            assert before - f.foe.current_hp >= damage and f.ally.current_hp == apart, ability
        assert not offered(f, later), ability


def test_diagram():
    """Allies inside have +2 AC, a foe does not; the convergence is spent by one use."""
    f = fight(DIAGRAM); press(f, "Heaven and Earth"); assert offered(f, "Formation Step to")
    assert any(m.value == 2 for m in f.ally.modifiers.values()) and not f.foe.modifiers
    before = f.foe.current_hp; press(f, "Grand Convergence Pulse", [1] + [2] * 20)
    assert before - f.foe.current_hp == 30 and has(f, FOE, "restrained") and not offered(f, "Grand Convergence Pulse")


def test_orthodox_gate():
    """Two grave formations rise; an ally inside takes no Necrotic damage and cannot be Frightened, other damage still lands."""
    f = fight(GATE); press(f, "Orthodox Gate")
    assert sum(a.active and "ninth_gate_orthodox" in k and a.summon["status"] == "present" for k, a in f.e.state.actors.items()) == 2
    f.foe_hits(24, "NECROTIC", who=ALLY); f.save(ALLY, "WIS", False, "frightened")
    assert f.ally.current_hp == 60 and not has(f, ALLY, "frightened")
    f.foe_hits(24, "SLASHING", who=ALLY); assert f.ally.current_hp == 36


def test_garden_laws():
    """Each chosen law does its own thing at a turn's start inside."""
    f = fight(GARDEN); press(f, "Choose Garden of Infinite Blossoms: Drowsy"); press(f, "Garden", at=" at 5,6")
    starts(f, FOE, [20] * 40); assert any(r.get("no_reactions") for r in T.condition_rules(f.foe))
    f = fight(GARDEN); press(f, "Choose Garden of Infinite Blossoms: Clear a condition"); press(f, "Garden", at=" at 5,6")
    f.save(ALLY, "CON", False, "poisoned"); assert has(f, ALLY, "poisoned")
    starts(f, ALLY); assert not has(f, ALLY, "poisoned")


def test_magma_splatter():
    """One more CP spatters the proficiency bonus onto a second foe beside the first."""
    f = fight("TAL_MAGMA_MAGMA_GLOB", 10); f.ally.team_id = f.foe.team_id; f.ally.position = Position(x=5, y=6)
    before = f.pool("qi"); press(f, "Magma Glob", [15] + [2] * 10, FOE)
    assert (before - f.pool("qi"), 60 - f.ally.current_hp) == (1, 4)
