"""Exercise the printed actions against real fighters with fixed rolls."""
import json

import pytest

from combat import carry, creatures, falling, flight, typed_executor as effects, typed_reactions, zones
from combat.gate2_runtime_models import ActionIntent, Position
from tests import h1_support as h1


def test_a_beast_carries_the_gun_it_is_given():
    given = [{"kind": "tianxia.gun." + kind, "rank": rank, "awake": True, "heart": False, "temper": "Nosy"} for kind, rank in (("anvil_beetle", 2), ("clot_beetle", 1))]
    build = {"animal": "wolf", "core": "base", "gun": "nested", "lodgers": given}
    for saved in (build, json.loads(json.dumps(build))):
        beast = creatures.beast.build(**saved)
        assert beast["gun"] == given and beast["infestation"]["stage"] == "nested"
        assert beast["body"]["hp"] > creatures.beast.build("wolf", core="base")["body"]["hp"]


@pytest.mark.parametrize("animal,name,result,ally", [
    ("coal_heel", "Heel Print", "fire", None),
    ("long_stocking", "Pin the Tail", "cannot_stand", None),
    ("red_skipping_rope", "Over the Rope", "attack", "coal_heel"),
    ("the_bottom_wick", "Open a Spring", "steam", None),
    ("the_bottom_wick", "Slip the Skin", "escape", None),
    ("dust_bib", "Shake the Bib", "no_reactions", None),
    ("bonnet_shrike", "Break the Cap", "blinded", None),
    ("yellow_apron", "Roll the Turf", "burrow", "dust_bib"),
    ("mother_of_morels", "Seed the Trail", "poisoned", None),
    ("milk_tooth_pika", "Spit a Root", "slow", None),
    ("splint_harrier", "Fold the Toes", "hold", None),
    ("old_chisel", "Three Taps", "beside", "milk_tooth_pika"),
    ("the_marrow_dredge", "Sift the Valley", "pull down", None),
    ("whistle_snipe", "False Note", "disadvantage", "whistle_snipe"),
    ("wide_yawn", "Draw Fog", "pull", None),
    ("pipe_major", "Wheel Left", "advantage", "whistle_snipe"),
    ("cloud_quilt", "Spread Flat", "glide", None),
    ("cloud_quilt", "Shake Out", "push", None),
    ("basket_quail", "Catch a Chick", "catch", "milk_tooth_pika"),
    ("egg_spoon", "Lift from the Nest", "lift", None),
    ("first_hen", "Under Wing", "cover", "basket_quail"),
    ("the_ninth_summer", "Open the Beds", "beds", None),
    ("eave_spitter", "Knock Loose", "disarm", None),
    ("bell_diver", "Ring the Bubble", "thunder", None),
    ("rain_mouth", "Fire in Order", "attack", "eave_spitter"),
    ("plug_nose", "Pull the Plug", "pull down", None),
    ("plug_nose", "Seal", "sealed", None),
    ("candle_chick", "Drip Oil", "prone", None),
    ("lace_spitter", "Cross the Jets", "restrained", None),
    ("lantern_cock", "Douse the Row", "gun", "candle_chick"),
    ("house_within", "Draw Inside", "grappled", None),
    ("house_within", "Shut the House", "shell", None),
    ("penny_back", "Show Copper", "shield", "penny_back"),
    ("star_drill", "Vent", "push down", None),
    ("the_green_buck", "Knock Once", "push attack", "penny_back"),
    ("millstone_clam", "Split the Seam", "crystal", None),
])
def test_printed_action(monkeypatch, animal, name, result, ally):
    if result == "disarm":
        equipped = h1.sheet([], kit={"starting_kit": {"items": [
            {"item_id": "tianxia.mortal.weapon.longsword", "name": "Longsword", "quantity": 1}]}})
        monkeypatch.setattr(h1, "foe_bundle", lambda **_: h1.compile_character(equipped, actor_id=h1.FOE))
    monkeypatch.setattr(h1, "sheet", lambda key, **_: creatures.sheet({"animal": key, "core": "base"}))
    engine = h1.duel(animal, ally_mids=ally)
    me, foe = (engine.state.actors[k] for k in (h1.ME, h1.FOE))
    friend = engine.state.actors.get(h1.ALLY)
    me.position = Position(x=0, y=0)
    foe.position = Position(x=3 if result == "thunder" else 5, y=0)
    if friend:
        friend.position = Position(x=3 if animal == "rain_mouth" else 4, y=0)
        friend.reaction_available = True
    if result == "gun":
        assert "Draw the Shade" in creatures.beast.spirit_body(animal)["reactions"]
        assert not any(a.display_name == name for a in engine.action_catalog.values())
        return
    if result in ("catch", "glide"):
        who = friend or me
        who.position = Position(x=1, y=0, z=6)
        if friend:
            me.position = Position(x=0, y=0, z=6)
    if result == "escape":
        me.reaction_available = False
        engine._apply_condition(me, "condition:typed.restrained", "test:net", foe.entity_id, expires_on=None)
        me.reaction_available = True
    if result == "disarm":
        item = carry.possessions(engine, foe)[0]
        hand = next(iter(carry.hand_parts(engine, foe)))
        engine._apply_condition(foe, "condition:typed.held_object", "test", h1.FOE, expires_on="UNTIL_REMOVED",
                                data={"item_key": item["key"], "item_name": "Longsword", "owner": h1.FOE,
                                      "object_id": item["object"], "held_by": h1.FOE, "hand": hand, "object_location": "hand:" + hand})
        assert carry.held_possessions(engine, foe)
    before, speed = foe.position, engine._effective_speed(foe)
    h1.script(engine, [19 if "attack" in result else 1] + [1] * 50)
    action = next((a for a in engine.action_catalog.values() if a.owner_id == h1.ME and a.display_name == name), None)
    if action:
        if name in ("Fire in Order", "Three Taps"):
            assert action.target_kind == "HOSTILE_ENTITY"
        typed = action.parameters["typed"]
        intent = ActionIntent(intent_id="gun", decision_id="d", candidate_id="c", state_version=engine.state.state_version,
                              actor_id=h1.ME, destination=foe.position)
        target = friend if result == "burrow" else foe
        ctx = effects.Context(engine, me, action, intent, typed, [target], target, destination=foe.position)
        effects.run_effects(ctx, typed["effects"])
    else:
        row = next(r for r in engine.typed_reaction_rows[h1.ME] if r["name"] == name)
        other = friend if result == "catch" else me if result == "glide" else foe
        spec = {"attack_bonus": 5}
        if result in ("catch", "glide"):
            falling.settle(engine)
            assert not me.reaction_available
        elif result == "shell":
            typed_reactions.on_attack_hit(engine, foe, me, spec, 24, 19, me.armor_class)
        else:
            typed_reactions._run_generic_effects(engine, me, other, row, row["effects"], protects=friend,
                                                  recipient=friend if result == "shield" else None, attack_spec=spec)
    if result in ("poisoned", "fire", "prone", "steam", "beds"):
        zone, = zones.typed_zones(engine)
        if result in ("fire", "prone", "poisoned"):
            foe.position = zone.center
            zones.fire_trigger(engine, zone, foe, "enter" if result == "fire" else "start")
            assert zone.active == (result == "poisoned")
    def held(actor, word):
        return any(word in c.condition_id for c in actor.conditions.values())
    if result in ("steam", "beds", "crystal", "pull down", "thunder", "fire", "attack", "push attack"):
        assert foe.current_hp < foe.maximum_hp
    if result in ("steam", "beds", "pull down", "push down", "prone", "cannot_stand"):
        assert held(foe, "prone")
    if result in ("push", "push down", "push attack"):
        assert foe.position.x > before.x
    if result in ("pull", "pull down", "lift", "grappled"):
        assert foe.position.x < before.x
    if result in ("poisoned", "blinded", "sealed", "cannot_stand", "restrained", "grappled"):
        assert held(foe, result)
    if result in ("lift", "no_reactions", "thunder"):
        assert not typed_reactions.can_react(engine, foe)
    if result == "steam":
        assert zone.trigger_profile["obscured"] == "heavy"
    if result in ("beds", "poisoned"):
        assert zone.trigger_profile["difficult"]
    if result == "crystal":
        assert held(foe, "restrained")
    if result == "slow":
        assert engine._effective_speed(foe) == speed - 10
    if result == "hold":
        assert held(foe, "grappled") and flight.profile(engine, me).speed_ft == 20
    if result == "escape":
        assert not held(me, "restrained") and me.position != Position(x=0, y=0)
    if result == "shell":
        assert me.turn_flags["typed_hit_reduction:" + h1.FOE] == 40
        assert engine._effective_speed(me) == 0 and held(me, "closed_shell")
    if result == "shield":
        assert spec["attack_only_ac"] == [(friend.entity_id, row["feature_id"], 5)]
    if result == "disarm":
        assert any(c.data.get("dropped_at") == foe.position.model_dump() for c in foe.conditions.values())
    if result in ("advantage", "disadvantage"):
        assert any(result.upper() in str(m.value) for m in (me if friend and result == "advantage" else foe).modifiers.values())
    if result == "cover":
        assert held(friend, "under_cover")
    if result == "burrow":
        assert friend.position != Position(x=4, y=0) and not typed_reactions.can_react(engine, foe)
    if result == "beside":
        assert not friend.reaction_available and engine._distance_actor_to_actor(friend, foe) == 5
    if result == "catch":
        assert not friend.position.z and friend.current_hp == friend.maximum_hp
    if result == "glide":
        assert not me.position.z and me.current_hp == me.maximum_hp


def test_computer_values_a_push_without_damage(monkeypatch):
    from combat.ai_worth import Worth
    from combat.gate4_context import build_decision_context
    from combat.gate4_policy import PolicyLibrary

    monkeypatch.setattr(h1, "sheet", lambda key, **_: creatures.sheet({"animal": key, "core": "base"}))
    engine = h1.duel("cloud_quilt")
    context = build_decision_context(engine, PolicyLibrary(h1.ROOT).fallback(), for_ai=True)
    push = next(c for c in context.legal_candidates if c.display_name.startswith("Shake Out"))
    assert not push.metadata.get("unavoidable_allies_in_area")
    assert Worth(context).ability(push)["control"] > 0
