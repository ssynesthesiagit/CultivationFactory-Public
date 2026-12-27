"""Tied creatures keep their actual other end until either end is released."""
from combat import links, typed_executor, voluntary_movement
from tests.foundation_fight import ALLY, ME, Fight


def test_a_link_shortens_in_place_and_ends_together():
    f = Fight(["CHAINS_BASE_SET_THE_TETHER"])
    action = next(a for a in f.e.action_catalog.values() if a.owner_id == ME)
    ctx = typed_executor.Context(f.e, f.me, action, f._intent(ME, ALLY), {}, [f.ally], f.ally)
    typed_executor.run_effects(ctx, [{"type": "tie", "name": "line", "who": "hostile", "tether_ft": 30,
                                      "duration": "until_start_of_your_next_turn"}])
    first, second = [links.links(f.e, f.me, body, "line")[0] for body in (f.ally, f.foe)]
    assert not links.links(f.e, f.me, f.me, "line")
    typed_executor.run_effects(ctx, [{"type": "tied", "name": "line", "reel_ft": 5}])
    assert voluntary_movement.tether(f.e, first) == (f.foe.position, 5)
    assert second.data["tether_ft"] == 5 and first.expires_on == "START_OF_SOURCE_NEXT_TURN"
    f.e._remove_condition_instance(f.foe, second.instance_id, ctx.source)
    assert first.instance_id not in f.ally.conditions


def test_a_second_save_uses_only_the_partner_on_this_hit():
    f = Fight(["CHAINS_BASE_SET_THE_TETHER"])
    action = next(a for a in f.e.action_catalog.values() if a.owner_id == ME)
    f.ally.team_id = f.foe.team_id
    ctx = typed_executor.Context(f.e, f.me, action, f._intent(ME, f.foe.entity_id), {}, [f.foe], f.foe)
    f.e._event_told = {}
    typed_executor.run_effects(ctx, [{"type": "extra_targets", "who": "hostile", "choose": False, "exclude_first": True,
                                      "remember_as": "second", "count": 1}])
    save = {"type": "save", "applies_to": "target", "dc": 100, "also_linked": "second", "swap_instead": "forced_movement", "on_fail": []}
    start = f.foe.position, f.ally.position
    typed_executor.run_effects(ctx, [save])
    assert (f.foe.position, f.ally.position) == start
    from dataclasses import replace
    typed_executor.run_effects(replace(ctx, actor=f.ally), [{"type": "state", "applies_to": "target", "name": "banner", "duration": "one_minute"}])
    typed_executor.run_effects(ctx, [save])
    assert (f.ally.position, f.foe.position) == start


def test_selected_body_supplies_hp_and_only_its_grant_enables_the_button():
    from combat import blessings, summons
    f = Fight(['PUPPETRY_BASE_RAISE_THE_VESSEL', 'tianxia.talent.puppetry.long_silk_thread_thread_projected'], cl=33)
    action = next(a for a in f.e.action_catalog.values() if a.owner_id == ME)
    ctx = typed_executor.Context(f.e, f.me, action, f._intent(ME, ALLY), {}, [f.ally], f.ally)
    summons.summon(f.e, f.me, 'puppet_vessel', ctx.source)
    body = summons.in_command(f.e, f.me, 'puppet_vessel')[0]
    assert body.summon['command_range_ft'] == 180
    body.current_hp = 11
    typed_executor.run_effects(ctx, [{'type': 'on_summon', 'summon': 'puppet_vessel', 'in_command': True, 'choose': 'Fold',
        'for_target': [{'type': 'temp_hp', 'applies_to': 'target', 'formula': 'hp_of_puppet_vessel'},
                       {'type': 'state', 'name': 'armor', 'applies_to': 'target', 'duration': 'one_minute'}]}])
    button = {'giver': ME, 'state': 'armor', 'while_grant': True}
    assert f.ally.temporary_hp == 11 and blessings._usable(f.e, f.ally, button)
    f.e._grant_temp_hp(f.ally, 19, 'other', ME)
    assert not blessings._usable(f.e, f.ally, button)


def test_the_claimant_heals_for_the_mark_damage():
    f = Fight(["CHAINS_BASE_SET_THE_TETHER"])
    action = next(a for a in f.e.action_catalog.values() if a.owner_id == ME)
    ctx = typed_executor.Context(f.e, f.me, action, f._intent(ME, ALLY), {"triggering_source_id": ALLY}, [f.foe], f.foe)
    f.ally.current_hp = 10
    f.e._apply_condition(f.foe, typed_executor.mark_condition_id("opening", ME), ctx.source, ME, expires_on="UNTIL_REMOVED", data={"claimant": ALLY})
    typed_executor.run_effects(ctx, [{"type": "spend_mark", "mark": "opening", "heal_claimant": True},
                                     {"type": "damage", "applies_to": "target", "flat": 12, "damage_types": ["radiant"]}])
    assert f.ally.current_hp == 22


def test_the_captive_alone_is_asked_and_can_refuse():
    from types import SimpleNamespace
    f = Fight(["CHAINS_BASE_SET_THE_TETHER"])
    action = next(a for a in f.e.action_catalog.values() if a.owner_id == ME)
    obj = SimpleNamespace(component={"bound": {"holder": f.foe.entity_id}})
    ctx = typed_executor.Context(f.e, f.me, action, f._intent(ME, ALLY), {}, [f.me], f.me, {"_object": obj})
    effect = {"type": "extra_targets", "choose": False, "count": "any", "captive": True, "range_ft": 60,
              "effects": [{"type": "temp_hp", "flat": 6, "applies_to": "target"}]}
    typed_executor.run_effects(ctx, [{**effect, "willing": True}])
    assert not f.foe.temporary_hp
    typed_executor.run_effects(ctx, [effect])
    assert f.foe.temporary_hp == 6 and not f.ally.temporary_hp


def test_a_party_is_all_the_bearers_of_the_selected_grant_only():
    f = Fight(["CHAINS_BASE_SET_THE_TETHER"])
    action = next(a for a in f.e.action_catalog.values() if a.owner_id == ME)
    ctx = typed_executor.Context(f.e, f.me, action, f._intent(ME, ALLY), {}, [f.ally], f.ally)
    for who in [f.me, f.ally]:
        f.e._apply_condition(who, typed_executor.PREFIX + "accepted", ctx.source, ME, expires_on="UNTIL_REMOVED")
    typed_executor.run_effects(ctx, [{"type": "extra_targets", "count": 1, "party": "accepted", "range_ft": 60,
        "choice_name": "Parties", "effects": [{"type": "temp_hp", "applies_to": "target", "flat": 8}]}])
    assert f.me.temporary_hp == f.ally.temporary_hp == 8 and not f.foe.temporary_hp


def test_only_the_destroyed_ally_slot_is_restored():
    from combat import summons
    f = Fight(['tianxia.subpath.qi.paper_cultivator.feature.paper_clone'], cl=33)
    key = next(k for k, v in f.e.summon_records.items() if v['group'] == 'paper_clone')
    f.e.summon_records = {key: {**f.e.summon_records[key], 'group': 'guards', 'per_ally': True}}
    f.foe.team_id = f.me.team_id
    actors = {a.entity_id: a for a in (f.me, f.ally, f.foe)}
    slots = summons.add_to_match(f.e, actors, list(actors), {})
    assert len(slots) == 2
    f.e.state.actors.update(actors)
    for who in (f.ally, f.foe):
        assert len(summons.summon(f.e, f.me, 'guards', key, for_ally=who.entity_id)) == 1
    f.e._defeat(actors[slots[0]], 'test')
    assert not summons.summon(f.e, f.me, 'guards', key, for_ally=f.foe.entity_id, restore=True)
    assert summons.summon(f.e, f.me, 'guards', key, for_ally=ALLY, restore=True) == slots[:1]


def test_a_parked_attack_reaches_from_the_saved_place_only_once():
    kit = {"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon.jian", "name": "jian", "quantity": 1}]}}
    f = Fight(["CHAINS_BASE_SET_THE_TETHER"], kit=kit)
    action = next(a for a in f.e.action_catalog.values() if a.owner_id == ME)
    ctx = typed_executor.Context(f.e, f.me, action, f._intent(ME, f.foe.entity_id), {}, [f.foe], f.foe)
    typed_executor.run_effects(ctx, [{"type": "state", "applies_to": "self", "name": "left", "duration": "one_minute",
                                      "keep_place": f.me.position.model_dump(mode="json")}])
    f.me.position = f.me.position.model_copy(update={"x": 10})
    strike = {"type": "granted_weapon_attack", "at": "target", "from_state": "left"}
    typed_executor.run_effects(ctx, [strike, strike])
    assert len([e for e in f.e.events if e.event_type == "ATTACK_ROLLED"]) == 1


def test_a_removed_condition_still_identifies_its_other_end():
    f = Fight(["CHAINS_BASE_SET_THE_TETHER"])
    action = next(a for a in f.e.action_catalog.values() if a.owner_id == ME)
    ctx = typed_executor.Context(f.e, f.me, action, f._intent(ME, f.foe.entity_id), {"source": "test"}, [f.foe], f.foe)
    f.e._apply_condition(f.foe, "condition:typed.possessed", ctx.source, ALLY, expires_on="UNTIL_REMOVED")
    typed_executor.run_effects(ctx, [{"type": "choose_effects", "name": "Release", "count": 1,
        "options": [{"label": "Possession", "connection": "source", "effects": [
            {"type": "end_effect", "conditions": ["possessed"], "select": "any", "count": "all", "applies_to": "target"}]}],
        "both_ends": [{"type": "temp_hp", "applies_to": "target", "flat": 5}]}])
    assert f.ally.temporary_hp == f.foe.temporary_hp == 5 and not f.me.temporary_hp
