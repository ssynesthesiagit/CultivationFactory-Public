"""The owner gives the printed pills. Only an eaten pill changes a fighter."""
import pytest

from app.core import FoundryError
from combat import concentration, lifetime, senses, typed_executor, typed_reactions
from factory_authoring import owner_items as items
from path_keys import CP_POOLS
from tests import h1_support as H


def pill(name, choice=""):
    row = items.make_item({"kind": "consumable", "item_name": name})
    if "action" not in row["record"]["lifetime"]:
        row.update(kind="mark", choice=choice, day="1")
    return row


def test_unpriced_gifts_and_immutable_history(tmp_path):
    rows = [r for r in items.catalog()["consumables"] if "lifetime" in r]
    assert len(rows) == 27
    assert all(r["grade"] == "Immortal" and "*Recipe:* DC" in r["text"] and "batch_price_gt" not in r for r in rows)
    store = items.OwnerItemStore(tmp_path)
    sheet = H.sheet([])
    def eat(name):
        given = store.give("a", {"kind": "consumable", "item_name": name})
        store.eat("a", given["item_uid"], sheet, day="Day 5")
        store.remove("a", given["item_uid"])
    eat("The Quiet Heart")
    with pytest.raises(FoundryError):
        eat("The Quiet Heart")
    eat("The Empty Bowl")
    eat("The Flesh Remembers")
    with pytest.raises(FoundryError):
        eat("The Breath Between")
    marks = lifetime.project(sheet, store.items("a"))["lifetime_marks"]
    assert len(marks) == 3 and marks[0]["day"] == "Day 5"
    assert not any(a["display_name"] == "The Last Lamp Oil" for a in
                   H.bundle([], owner_items=[*marks, pill("The Last Lamp Oil")])["action_catalog"])


def test_lamp_oil_action_and_last_turn(tmp_path):
    store = items.OwnerItemStore(tmp_path)
    store.give("h1", {"kind": "consumable", "item_name": "The Last Lamp Oil"})
    e = H.duel([], owner_items=store.items("h1"))
    a = H.ready(e)
    maximum = a.maximum_hp
    a.current_hp = 2
    store.record_uses(H.use(e, "The Last Lamp Oil"))
    assert store.items("h1")[0]["kind"] == "mark"
    assert a.current_hp == a.maximum_hp == 2 * maximum and a.action_available
    assert not e.effective_costs(a, "test:art", [(CP_POOLS[0], 9)])
    e._commit_damage(a, 500, "SLASHING", "test:hit", H.FOE, None, reaction_depth=0)
    assert a.current_hp == 1 and a.active
    e.state.round_number += 9
    e._system_start_turn()
    H.use(e, "Dodge")
    assert a.action_available
    H.use(e, "Dash")
    assert not a.action_available
    e.state.round_number += 1
    e._system_start_turn()
    assert not a.active and a.current_hp == 0


def test_blood_and_recovery():
    e = H.duel([], owner_items=[pill("The Flesh Remembers"), pill("Ten Thousand Small Deaths"), pill("The Quiet Heart")])
    a = H.ready(e)
    a.current_hp = a.maximum_hp // 2
    e._system_start_turn()
    assert a.current_hp == a.maximum_hp // 2 + 8
    assert all(typed_executor.condition_immune(e, a, kind) for kind in ("poisoned", "charmed", "frightened", "disease"))
    assert not e._commit_damage(a, 50, "POISON", "test:poison", H.FOE, None, reaction_depth=0)
    H.script(e, [18, 3, 17, 2])
    for index in (1, 2):
        assert H.attack(e, H.FOE, H.ME, bonus=20, index=index)
    assert e.state.actors[H.FOE].current_hp == 1990


def test_double_concentration_extra_response_and_sight():
    e = H.duel([], cl=1, owner_items=[pill("Two Thoughts at Once"), pill("The Breath Between"), pill("Eyes From the Bottom of the Well")])
    a = H.ready(e)
    assert senses.reach(e, a, "truesight", e.state.actors[H.FOE]) == 60
    a.reaction_available = False
    assert typed_reactions.reaction_waived(e, a, {}, commit=True)
    assert not typed_reactions.reaction_waived(e, a, {})
    for source in ("action:a", "action:b"):
        e._start_concentration(a, source)
    assert len(concentration.sources(a)) == 2
    a.saving_throws["CON"] = -100
    mark = len(e.events)
    e._commit_damage(a, 1, "SLASHING", "test:hit", H.FOE, None, reaction_depth=0)
    assert not concentration.sources(a)
    assert sum(row.event_type == "SAVE_ROLLED" for row in e.events[mark:]) == 1


def test_pool_shortfall_no_exhaustion_and_one_rewrite():
    e = H.duel([], owner_items=[pill("Two Rivers, One Bed"), pill("The Empty Bowl"), pill("The Sky Owes You One")])
    a = H.ready(e)
    qi, stamina = CP_POOLS[:2]
    a.resources[qi], a.resources[stamina] = 2, 7
    e._spend_costs(a, [(qi, 5)], "test:art")
    assert (a.resources[qi], a.resources[stamina]) == (0, 4)
    assert not typed_executor.level(a)
    e.state.round_number = 2
    H.script(e, [1, 1])
    assert [H.force_save(e, H.ME, "DEX").natural_result for _ in range(2)] == [20, 1]


def test_open_choices_and_companion():
    from combat.immortal import art_slots
    from combat.summons import compile_summons, rules
    from non_aspect_authority.foundation_features import owned_features
    sheet = H.sheet([])
    sheet["identity"]["path_ids"] = ["tianxia.path.qi_cultivation"]
    keys = [next(iter(lifetime.choices(sheet, kind))) for kind in ("foundation", "outside_aspect", "spiritual_body")]
    out = lifetime.project(sheet, [pill(name, key) for name, key in zip(
        ("Second Hearth", "The Door Nobody Drew", "Somebody Else's Bones"), keys)])
    assert owned_features(out) and out["being"]["spiritual_body"] == keys[2]
    assert out["aspects_and_talents"]["automatic_aspect_component_record_ids"]
    out = lifetime.project(sheet, [pill("One More Room"), dict(pill("Called by Name", "bonded_spirit"), given_name="River")])
    assert art_slots(out)[0] == 1 and out["places"] == 1 and out["joined_moves"] == 2
    key, source = next((k, v) for k, v in rules()["sources"].items() if v.get("creature") == "bonded_spirit")
    group, _ = compile_summons([key, *source["requires"]], {}, owner_id=H.ME, short="h1", numbers={}, pb=4, cl=10, owner_sheet=out)
    spirit = group[0]["actor_template"]
    assert spirit["display_name"] == "River" and spirit["maximum_hp"] == 10 + 9 * 13


def test_halves_once_each_round_and_alchemy_floor(tmp_path):
    store = items.OwnerItemStore(tmp_path)
    given = store.give("h1", {"kind": "consumable", "item_name": "Bread for Two"})
    store.eat("h1", given["item_uid"], H.sheet([]), "h1_ally")
    assert store.items("h1_ally")[0]["choice"] == "h1"
    e = H.duel([], ally_mids=[], owner_items=[*store.items("h1"), pill("The Cook's Tongue")])
    a, b = e.state.actors[H.ME], e.state.actors[H.ALLY]
    a.current_hp = 20
    for left in (15, 5):
        e._commit_damage(a, 10, "SLASHING", "test:hit", H.FOE, None, reaction_depth=0)
        assert (a.current_hp, b.current_hp) == (left, 55)
    from combat.life_state import die
    die(e, a, "test", "test:death")
    assert b.current_hp == 1
    e = H.duel([], owner_items=[pill("The Cook's Tongue")])
    H.script(e, [3, 14])
    with e.d20_scope({"kind": "check", "actor_id": H.ME, "skill": "Alchemy", "ability": "INT", "dc": 16, "reason": "CHECK:alchemy"}):
        assert [e.roller.d20(modifier=2, actor_id=H.ME, reason="CHECK:alchemy", mode="NORMAL").total for _ in range(2)] == [12, 16]


def test_dao_type_is_immune_and_pierces_immunity():
    e = H.duel([], cl=21, owner_items=[pill("A Tooth of the Storm", "fire")])
    a = H.ready(e)
    assert not e._commit_damage(a, 10, "FIRE", "test:hit", H.FOE, None, reaction_depth=0)
    assert e._commit_damage(a, 10, "FIRE", "test:hit", H.ME, None, reaction_depth=0) == 10


def test_computer_saves_fatal_action_for_mortal_danger():
    from combat.gate4_context import build_decision_context
    from combat.gate4_controller import LocalDeterministicController
    from combat.gate4_policy import PolicyLibrary
    policy, _ = PolicyLibrary(H.ROOT).for_actor(H.ME)
    for hp in (60, 3):
        e = H.duel([], owner_items=[pill("The Last Lamp Oil")])
        H.ready(e).current_hp = hp
        ctx = build_decision_context(e, policy, for_ai=True)
        chosen = LocalDeterministicController().choose_primary_action(ctx)
        name = next(r.display_name for r in ctx.legal_candidates if r.candidate_id == chosen.intent.candidate_id)
        assert (name == "The Last Lamp Oil") == (hp == 3)
