"""What only a mastermind does: it plays its ideas out before it moves, and it minds who gets the first blow."""
import pytest

from combat.ai_worth import Worth
from combat.daoheart import DaoheartController
from combat.daoheart.craft import Craft
from combat.daoheart.skill import MASTER, MASTERMIND, SKILLS
from combat.daoheart.trial import Trial
from combat.gate2_runtime_models import Position
from combat.gate5_service import CombatService
from tests.ai_tiers_native_support import FOE, OWNER, ROOT, fight
from tests.persistence_support import replays
from tests.test_tactics import option, situation, strike


def test_only_the_highest_level_thinks_ahead():
    extra = {"tries", "tempo", "worth", "floor"}
    assert all(SKILLS[MASTERMIND][k] for k in extra) and not any(extra & set(SKILLS[level]) for level in range(1, MASTER + 1))


@pytest.mark.parametrize("level, plays", [(MASTER, False), (MASTERMIND, True)])
def test_a_mastermind_tries_its_ideas_in_a_copy_and_the_real_fight_never_notices(tmp_path, monkeypatch, level, plays):
    service, match, session = fight(tmp_path, ["FIRE_TAL_FIREBALL_ART", "FIRE_TAL_FLAME_LASH"], foe_at={"x": 10, "y": 5})
    engine, seen, play = session.engine, [], Trial.play
    monkeypatch.setattr(Trial, "play", lambda self, intent, dice: seen.append(play(self, intent, dice)) or seen[-1])
    ctx = service.ai_decision_context(session, progress_guard=True); before = engine.state.model_dump_json(), len(engine.events)
    player = DaoheartController(); trial = Trial(service, engine, engine.legal_candidates())
    first = player.choose_primary_action(ctx, skill=level, trial=trial)
    assert bool(seen) is plays and all(seen)
    assert not plays or any(after[FOE][0] < engine.state.actors[FOE].current_hp for after in seen)  # some of the tries hurt the enemy, in the copy
    assert (engine.state.model_dump_json(), len(engine.events)) == before
    assert first == player.choose_primary_action(ctx, skill=level, trial=trial)  # asked twice, it answers the same


def test_the_table_hands_a_mastermind_its_copies(tmp_path, monkeypatch):
    service, mid, session = fight(tmp_path, ["FIRE_TAL_FIREBALL_ART", "FIRE_TAL_FLAME_LASH"], foe_at={"x": 10, "y": 5})
    service._write_metadata(mid, {**service._read_metadata(mid, session), "computer_skill": {OWNER: 5}, "computer_players": {OWNER: "daoheart"}})
    service.set_controller_mode(mid, actor_id=OWNER, controller_mode="LOCAL_AUTO")
    again = CombatService(ROOT, tmp_path); session = again._load_session(mid); seen, play = [], Trial.play
    monkeypatch.setattr(Trial, "play", lambda self, intent, dice: seen.append(1) or play(self, intent, dice))
    result = again.local_step(mid, session=session, include_match=False)
    assert seen and result["record"]["controller_id"] == DaoheartController.controller_id
    assert replays(CombatService(ROOT, tmp_path)._load_session(mid))


def apart(feet, arts=None):
    arts = arts or {"sword": {**strike(20), "range": 5}}  # the sword is an offer only to somebody it can reach
    ctx = situation(arts, options=[option(k, slot=v["economy"]) for k, v in arts.items() if v["range"] >= feet] or [option("system:combat.dodge", None)]); me, foe, *rest = ctx.actors
    return ctx.model_copy(update={"actors": (me, foe.model_copy(update={"position": Position(x=me.position.x + feet // 5, y=me.position.y)}), *rest)})


def test_it_minds_the_ground_an_enemy_can_walk_up_and_strike_on():
    known = lambda who, armor: [(5, 12.0, "ACTION"), (60, 2.0, "BONUS_ACTION")]
    craft = Craft(apart(80), tempo=1.0, arts=known); foe = craft.foes[0]
    assert craft.threat(foe) == 35 and not craft.offered  # thirty to walk and a sword: the weak long blow does not count
    assert craft.fear(foe, 35) > craft.fear(foe, 40) > craft.fear(foe, 95) == 0
    assert craft._exposed(foe, 35) > craft._exposed(foe, 40)
    assert craft._exposed(foe, 35) > Craft(apart(80), arts=known)._exposed(foe, 35)  # a master does not think of it


def test_with_a_blow_on_offer_it_strikes_first_and_minds_nothing():
    craft = Craft(apart(5), tempo=1.0, arts=lambda who, armor: [(5, 12.0, "ACTION")]); foe = craft.foes[0]
    assert craft.offered and craft._exposed(foe, 5) == Craft(apart(5))._exposed(foe, 5)


def test_what_it_has_not_seen_it_guesses_and_what_it_saw_it_knows():
    from combat.daoheart.immortal import withdrew

    ctx = apart(80); foe = ctx.actors[1].entity_id
    assert Craft(ctx, tempo=1.0).threat(Craft(ctx).foes[0]) == 95 and Craft(ctx, tempo=1.0, seen={foe: 12}).threat(Craft(ctx).foes[0]) == 95
    assert Craft(ctx, tempo=1.0, seen={foe: 1}).threat(Craft(ctx).foes[0]) == 40
    turn = {"actor_id": foe, "event_type": "TURN_STARTED"}
    hit = {"actor_id": foe, "event_type": "DAMAGE_COMMITTED", "payload": {"hp_damage": 7}}
    step = {"actor_id": foe, "event_type": "MOVEMENT_COMMITTED", "payload": {"forced": False}}
    assert withdrew(foe, [hit, turn, step]) and not withdrew(foe, [turn, hit, step])


def test_what_it_prepared_twice_for_nothing_it_does_not_prepare_again():
    arts = {"stance": {**strike(0), "attack": False, "economy": "BONUS_ACTION", "sets_up": True}, "sword": {**strike(20), "range": 5}}

    def worth(times, monkey):
        done = tuple({"event_type": "INTENT_ACCEPTED", "actor_id": OWNER, "source_definition_id": "stance", "target_ids": [OWNER]} for _ in range(times))
        ctx = apart(5, arts).model_copy(update={"recent_events": done}); monkey.setattr(Worth, "ability", lambda self, c: {"setup": 10.0})
        return Craft(ctx).ability(next(c for c in ctx.legal_candidates if c.source_definition_id == "stance"))["setup"]
    with pytest.MonkeyPatch.context() as monkey:
        assert [worth(n, monkey) for n in range(4)] == [10, 5, 0, 0]


def test_a_hindrance_without_a_roll_is_worth_to_a_master_what_it_says():
    arts = {"mark": {**strike(4), "hit_percent": 100, "attack_bonus": None, "range": 60, "control": 6}}
    ctx = apart(5, arts); laid = next(c for c in ctx.legal_candidates if c.source_definition_id == "mark")
    sheet = Worth(ctx).ability(laid)["control"]
    assert sheet > 0 and Craft(ctx).ability(laid)["control"] == pytest.approx(sheet)
