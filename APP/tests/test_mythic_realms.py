"""The realm gifts of Cultivation Levels 21 to 40 (combat/mythic.py): every Aspect has its six, and they work in a fight."""
from combat import mythic, typed_reactions
from combat.gate2_runtime_models import ActionIntent
from tests.foundation_fight import FOE, ME, Fight
from tests.h1_support import bundle, mechanics

ASPECT = "tianxia.aspect."


def _talents(aspect, count):
    rows = mythic.rules()["aspects"][aspect]
    own = [key for key in (rows.get("domain"), *rows["origin"].get("of", [])) if key]
    return own + [key for key, row in mechanics().items() if row.get("aspect_id") == ASPECT + aspect and row.get("kind") == "talent" and key not in own][:count - len(own)]


def _turn_of(engine, who):
    engine.state.current_slot_index = engine.state.initiative_order.index(who)
    engine.state.current_actor_id = who
    engine._system_start_turn()


def _lost(fight, act):
    before = fight.foe.current_hp
    act()
    return before - fight.foe.current_hp


def test_every_aspect_gives_its_six_gifts_at_level_40():
    for aspect in mythic.rules()["aspects"]:
        shown = [row["display_name"] for row in bundle(_talents(aspect, 8), cl=40)["realm_gifts"]]
        assert [name.rpartition(": ")[2] for name in shown[:6]] == list(mythic.GIFTS), aspect


def test_the_territory_strikes_once_and_one_walk_breaks_the_decree_once():
    fight = Fight(_talents("shadow", 8), cl=40)
    engine = fight.e
    assert _lost(fight, lambda: _turn_of(engine, FOE)) > 0  # its turn starts in the Territory
    def walk():
        at = fight.foe.position
        step = next(c for c in engine.legal_candidates() if c.actor_id == FOE and c.destination and (c.destination.x, c.destination.y) == (at.x + 3, at.y))
        engine.execute_intent(ActionIntent(intent_id="walk", decision_id=step.decision_id, candidate_id=step.candidate_id, state_version=step.state_version,
                                           actor_id=FOE, target_ids=(), destination=step.destination))
    lost = _lost(fight, walk)
    assert 44 <= lost <= 440  # the Decree of level 40: 44d10, once for the fifteen feet


def test_a_natural_five_makes_a_foe_of_the_jester_stumble():
    fight = Fight(_talents("jester", 8), cl=40)
    prone = []
    for natural in (6, 5):
        typed_reactions.after_d20(fight.e, fight.foe, "check", success=True, natural=natural, other=None)
        prone.append(any(row.condition_id == "condition:typed.prone" for row in fight.foe.conditions.values()))
    assert prone == [False, True]


def test_a_beast_steps_in_front_of_its_keeper_only_where_the_blow_can_reach_it():
    fight = Fight(_talents("beastmastery", 8), cl=40)
    beast = next(actor for actor in fight.e.state.actors.values() if actor.summon)
    Position = type(beast.position)
    fight.me.conditions, beast.conditions = {}, {}  # nobody rides it
    far = beast.position = Position(x=9, y=9)
    fight.me.position = Position(x=17, y=1)
    fight.foe_hits(1)
    assert beast.position == far  # nowhere beside its keeper does the foe's arm reach
    fight.me.position = Position(x=5, y=6)
    fight.foe_hits(1)
    assert fight.e._distance_actor_to_actor(beast, fight.foe) == 5
