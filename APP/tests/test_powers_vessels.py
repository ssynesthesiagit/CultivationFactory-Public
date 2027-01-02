"""Interactions that cross turns, fighters or carried items in a Chakra fight."""
import pytest

from combat import armour, item_charges, needle, save_context, typed_reactions
from combat.gate2_runtime_models import ActionIntent, Position, ReactionDecision
from tests import h1_support as h
from tests.foundation_fight import Fight, FOE, ME, ALLY, picking

KIT = {"starting_kit": {"items": [
    {"item_id": "tianxia.mortal." + key, "name": key.split(".")[-1].title(), "quantity": 1}
    for key in ("weapon.dao", "armor.shield", "gear.bell")]}}


def duel(monkeypatch, cl, *talents, foundation="heart"):
    sheet = h.sheet

    def chakra(*args, **kw):
        kw["kit"] = KIT
        data = sheet(*args, **kw)
        data["identity"].update(path="Chakra", path_id="tianxia.path.chakra", path_ids=["tianxia.path.chakra"],
                                key_ability="CON", proficiency_bonus=2 + (cl - 1) // 4)
        data["path_and_subpath"] = {"wheels": dict(open="root water furnace heart throat eye crown".split() if cl >= 20 else ["root", "heart"], primary=["root"],
                                                   foundation=[foundation], deepened=[], apex=[], center=[])}
        data["proficiencies"] = {"armor": ["Shield"]}
        return data

    monkeypatch.setattr(h, "sheet", chakra)
    monkeypatch.setattr(save_context, "ask", lambda *a, **kw: needle.ask(*a, **kw))
    return Fight(["tianxia.talent." + name for name in talents], cl=cl, primary="Chakra", chakra=30)


@pytest.mark.parametrize("cl,count", [(1, 1), (10, 3), (20, 5)])
def test_return_through_shield(monkeypatch, cl, count):
    f = duel(monkeypatch, cl, "phasing.narrow_step_method", "phasing.breath_between_blows", "phasing.ground_slip_phase")
    f.ally.team_id, f.foe.position = f.foe.team_id, Position(x=12, y=12)
    ac = f.ally.armor_class + f.e._ac_modifier(f.ally)
    assert armour.shield_bonus_earning(f.e, f.ally) == 2
    f.me_uses("Slip the Body")
    h.use(f.e, "Move to 3,8")
    h.script(f.e, [15, 16])
    h.use(f.e, "Drive the Phase: Overphase", ALLY)
    attack = next(x.payload for x in f.e.events if x.event_type == "ATTACK_ROLLED")
    damage = next(x.payload for x in f.e.events if x.event_type == "DAMAGE_ROLLED")
    assert (attack["mode"], attack["target_ac"], len(damage["dice"])) == ("ADVANTAGE", ac - 3, count)  # its shield, and the seam it was crossed at
    assert f.pool("chakra") == 29


def test_separate_charge_and_relay(monkeypatch):
    f = duel(monkeypatch, 10, "chakra_imbuement.skin_battery_mark", "chakra_imbuement.brimming_weapon",
             "chakra_imbuement.ally_bearer_seal")
    for item, who in [("Dao", ME), ("Skin", ALLY), ("Bell", ME)]:
        with picking(item):
            f.me_uses("Saturate Vessel: Action ×2", who)
    with picking("Motion-Surge"):
        f.me_hits("Dao (Saber / Broadsword) attack")
    assert {item.data["kinds"][0]: item.data["charges"] for item in item_charges.stores(f.e, f.me)} == {
        "weapon": 1, "skin": 1, "bell": 2}
    assert f.me.turn_flags["released"] == f.ally.turn_flags["released"]
    assert not item_charges.stores(f.e, f.me, f.me, "voice")


def test_a_charged_item_is_an_answer_in_the_one_question_about_the_damage(monkeypatch):
    monkeypatch.setitem(KIT["starting_kit"], "items", [{"item_id": "tianxia.mortal.gear.scale", "name": "Scale", "quantity": 1}])
    f = duel(monkeypatch, 10, "chakra_imbuement.monster_material_battery", "chakra_imbuement.skin_battery_mark")
    with picking("Scale"):
        f.me_uses("Saturate Vessel: Action ×2", ME)
    f.e.typed_reaction_rows[ME].append({"feature_id": "BRACE", "name": "Brace", "block": "generic", "kind": "damaged", "ask": True, "costs": [], "numbers": {},
                                        "effects": [{"type": "damage_modifier", "flat": 3, "applies_to": "self"}]})
    f.e.typed_ask_reactors, asked = frozenset({ME}), []

    def decide(intent, checkpoint, reactor_id, source, context=None):
        answers = f.e._reaction_trigger["window"]["answers"]
        asked.append([one["name"] for one in answers])
        return ReactionDecision(checkpoint=checkpoint, reactor_id=reactor_id, reaction_source_id=source, selection="USE",
                                option_ids=(answers[0]["usual"],))

    monkeypatch.setattr(f.e, "_reaction_decision", decide)
    f.e._active_intent = ActionIntent(intent_id="blow", decision_id="d", candidate_id="c", state_version=0, actor_id=FOE, target_ids=(ME,))
    assert typed_reactions.on_damage(f.e, f.me, 20, 0, "test", FOE, damage_type="FIRE") == 10
    assert asked == [["Monster-Material Battery", "Brace"]] and not f.me.reaction_available


@pytest.mark.parametrize("cl,count", [(1, 1), (10, 3), (20, 5)])
def test_stolen_reaction_and_payment(monkeypatch, cl, count):
    f = duel(monkeypatch, cl, "drain.bitter_pulse_tolerance", "drain.fear_sweat_opening")
    f.temp(ME, 12)
    h.script(f.e, [1, 15])
    with picking("Steal the flinch"):
        f.me_uses("Draw Breath", FOE)
    rolls = [x.payload for x in f.e.events if x.event_type == "DAMAGE_ROLLED"]
    assert len(rolls[0]["dice"]) == count
    assert not f.foe.reaction_available and f.me.reaction_available
    assert f.me.current_hp == 60 - (2 + (cl - 1) // 4) and f.me.temporary_hp == 12
    assert len([x for x in f.e.events if x.event_type == "ATTACK_ROLLED" and x.actor_id == ME]) == 1
    hp = f.me.current_hp
    h.script(f.e, [1])
    f.me_uses("Draw Breath", FOE)
    assert f.me.current_hp == hp
    f.e.state.current_actor_id = FOE
    h.script(f.e, [1])
    f.temp(FOE, 8)
    assert f.me.current_hp < hp and not f.me.reaction_available and f.pool("chakra") == 29


@pytest.mark.parametrize("cl", [20, 30])
def test_failed_save_return(monkeypatch, cl):
    f = duel(monkeypatch, cl, "phasing.seven_wheel_no_place_body")
    f.save(ME, "DEX", False, on_fail=[{"type": "damage", "applies_to": "target",
                                       "dice": {"count": 3, "sides": 8}, "damage_types": ["fire"]}])
    assert f.me.current_hp == 60 and f.foe.current_hp < 2000
    assert f.pool("chakra") == 15 and not f.me.reaction_available


def test_one_pulse_from_several_failed_saves(monkeypatch):
    f = duel(monkeypatch, 15, "drain.living_mandala_leech", "drain.gasping_knot")
    f.ally.team_id = f.foe.team_id
    f.me_uses("Living Mandala Leech")
    h.script(f.e, [1] * 18)
    with picking("Gasping Knot", "Affect the other"):
        f.me_uses("Draw Breath")
    assert f.ally.current_hp < 60 and f.foe.current_hp < 2000
    assert f.me.current_hp == 55 and f.pool("chakra") == 17
    assert all(h.held(a, "condition:typed.silenced") for a in (f.ally, f.foe))


@pytest.mark.parametrize("cl,loan", [(5, True), (31, False)])
def test_bearer_and_payer(monkeypatch, cl, loan):
    f = duel(monkeypatch, cl, "chakra_imbuement." + ("brimming_armor" if loan else "living_stone_rampart"))
    with picking("Shield"):
        f.me_uses("Saturate Vessel: Action ×2", ME if loan else ALLY)
    if loan:
        f.e.state.current_actor_id = ALLY
        f.ally.bonus_action_available = True
        h.use(f.e, "Voice-Surge", FOE, actor_id=ALLY)
        assert f.ally.turn_flags.get("released") and not f.me.turn_flags.get("released")
        f.e.state.current_actor_id = ME
        assert not item_charges.available(f.e, f.me, f.ally, "voice")
    else:
        assert f.e._ac_modifier(f.ally) == 3
        f.me_uses("Living Stone Rampart")
        assert f.ally.temporary_hp > 0 and not f.me.temporary_hp
    item, = item_charges.stores(f.e, f.me)
    assert item.data["charges"] == 1


@pytest.mark.parametrize("cl,word", [(1, "Quiet Leaving Method"), (15, "Stolen Eternal Now")])
def test_pulse_source_at_zero(monkeypatch, cl, word):
    f = duel(monkeypatch, cl, "drain." + word.lower().replace(" ", "_"))
    if cl == 1:
        f.ally.team_id = f.foe.team_id
        f.foe.current_hp = 2
    h.script(f.e, [1] * 20)
    with picking(word, "Walk to 3,4"):
        f.me_uses("Draw Breath", FOE)
    if cl == 1:
        assert f.foe.life_state == "STABLE" and f.me.current_hp == 60
        assert f.me.position == Position(x=3, y=4)
    else:
        f.foe_hits(100)
        assert f.me.current_hp > 0 and all(h.held(a, "condition:typed.exhaustion") for a in (f.me, f.foe))


def test_echo_before_hook(monkeypatch):
    from combat.typed_reactions import on_event
    f = duel(monkeypatch, 20, "drain.closed_court_of_empty_breaths")
    h.script(f.e, [1] * 30)
    f.me_uses("Closed Court of Empty Breaths")
    f.e.state.current_actor_id = FOE
    f.e._active_intent = f._intent(FOE, ME)
    before = len(f.e.events)
    pool = "resource:core.stamina"
    initial = f.foe.resources[pool]
    on_event(f.e, dict(kind="paid", actor=f.foe, subject=f.foe, source_id="test:paid", spent=[pool], amounts={pool: 2}))
    saves = [e.source_definition_id.rsplit(".", 1)[-1] for e in f.e.events[before:] if e.event_type == "SAVE_ROLLED"]
    assert saves == ["closed_court_of_empty_breaths", "hook_the_overflow"]
    assert f.foe.resources[pool] == initial - 1 and f.pool("chakra") == 15
    assert f.me.current_hp == 60 - 15 - 6


def test_critical_damage_followup(monkeypatch):
    f = duel(monkeypatch, 1, "drain.leeching_palm")
    f._strike(20)
    save = h.last(f.e, "SAVE_ROLLED")
    assert save.actor_id == FOE and save.payload["mode"] == "DISADVANTAGE"
    assert f.pool("chakra") == 29


@pytest.mark.parametrize("blocker,expected", [((5, 5), [(6, 5), (7, 4), (7, 3)]), ((7, 4), [(7, 5)])])
def test_drag_follows_walk(monkeypatch, blocker, expected):
    f = duel(monkeypatch, 31, "drain.hungry_banyan_root_canon")
    f.me.position = Position(x=5, y=6)
    f.foe.position = Position(x=7, y=6)
    f.ally.position = Position(x=blocker[0], y=blocker[1])
    h.script(f.e, [1] * 30)
    with picking("Root", "Walk to 5,3", "Sparring"):
        f.me_uses("Hungry Banyan Root Canon")
    drag = h.last(f.e, "MOVEMENT_COMMITTED")
    assert drag.actor_id == FOE
    assert [(p["x"], p["y"]) for p in drag.payload["path"][1:]] == expected


@pytest.mark.parametrize("plugin", [False, True])
@pytest.mark.parametrize("damage", [4, 7])
def test_healing_before_the_answer(monkeypatch, plugin, damage):
    from combat import life_state
    f = duel(monkeypatch, 5, "drain.hook_the_overflow")
    f.ally.team_id = f.foe.team_id
    f.e.state.rules["zero_hp"] = "dying_2024"
    f.foe.current_hp = 0
    f.e._set_life_state(f.foe, "STABLE", "test:drop")
    f.e.state.current_actor_id = FOE
    f.e._active_intent = f._intent(FOE, FOE)
    h.script(f.e, [1, 1, damage - 1])
    if plugin:
        restored = life_state.heal_to(f.e, f.foe, 7, "test:heal", FOE)
    else:
        restored = f.e._heal(f.foe, 7, "test:heal", FOE, notify_healed=True)
    assert restored == 7 and f.foe.current_hp == 7 - damage
    assert f.foe.life_state == ("DYING" if damage == 7 else None)
    assert life_state._record(f.foe)["bad"] == 0


def test_scroll_base_attacks(monkeypatch):
    from combat.borrowed_abilities import techniques

    f = duel(monkeypatch, 10, "chakra_imbuement.saturate_vessel", "predator.killing_pounce")
    actions = techniques(f.e, f.me, {"realms": ["base", "Mortal"], "economies": ["ACTION", "BONUS_ACTION"]})
    names = {a.parameters["typed"]["source"].split(".")[-1] for a in actions}
    assert "killing_pounce" in names and "saturate_vessel" not in names


def test_adjacent_source_keeps_the_bonus_and_can_trade_places(monkeypatch):
    f = duel(monkeypatch, 20, "drain.leeching_palm", foundation="furnace")
    f.e.typed_control_modes = {ME: "LOCAL_AUTO"}
    h.script(f.e, [1] * 20)
    with picking("Furnace"):
        f.me_uses("Draw Breath", FOE)
    assert f.me.temporary_hp == 6
    before = f.me.position, f.foe.position
    with picking("Pull the source"):
        f.me_hits()
    assert (f.foe.position, f.me.position) == before


def test_every_bearer_releases_at_once_besides_its_own_release(monkeypatch):
    """Catches: a Release out of turn that uses up the one of the turn, or a shield that is emptied for nothing."""
    f = duel(monkeypatch, 10, "chakra_imbuement.all_hands_on_the_beat_release")
    for item, who in [("Shield", ME), ("Dao", ALLY)]:
        with picking(item):
            f.me_uses("Saturate Vessel: Action ×2", who)
    f.foe.position = Position(x=f.ally.position.x + 1, y=f.ally.position.y)
    h.script(f.e, [15] * 9)
    f.me_uses("All Hands on the Beat")
    left = {item.data["kinds"][0]: (item.data["charges"], item.data["brim"]) for item in item_charges.stores(f.e, f.me)}
    assert left == {"shield": (2, True), "weapon": (1, False)}
    assert f.foe.current_hp < f.foe.maximum_hp and not f.ally.turn_flags.get("released")
