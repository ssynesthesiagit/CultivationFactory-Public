"""Calls of six families against real fighters: what waits, answers, lies on the ground or is shared."""
import json

from combat import life_state, typed_executor, zones
from combat.living_sources import AWAKE, DEAD
from tests import h1_support as h
from tests.test_gun import PATH, bout, brood, insect, keeper, landholder, names, plain_keeper, use

DATA = h.ROOT / "authority/typed_mechanics"
FAMILIES = {"Earth", "Wind", "Fire", "Bone", "Blood", "Silk"}
KINDS = {key: [f"tianxia.gun.{key}", *(f"tianxia.gun.{key}.{breed}" for breed in row["breeds"])]
         for key, row in json.loads((DATA / "gun/kinds.json").read_text()).items() if row["family"] in FAMILIES}
ROWS = {key: value for file in (DATA / "abilities").glob("gun*.json")
        for key, value in json.loads(file.read_text()).items()}


def stock(kind, *calls):
    """A Heart beside a kind and its breeds, or beside the named calls of it alone."""
    sheet = plain_keeper()
    sheet["path_and_subpath"]["feature_build_choices"] = {PATH + ".feature.crowned_heart": {"choice": "shells"}}
    sheet["gun"] = [insect("bellows_flea" if kind == "anvil_beetle" else "anvil_beetle", heart=True),
                   *(row for row in brood(kind) if not calls or ROWS[row["kind"]]["name"] in calls)]
    sheet["path_and_subpath"]["joined_moves"] = [{"name": "United", "lead": 0, "supporters": [1]}]
    return sheet


def said(events, kind, name):
    """Whether one of these events is of this kind and comes from the call of this name."""
    return any(e.event_type == kind and ROWS.get("tianxia." + e.source_definition_id.rpartition("tianxia.")[2].partition("@")[0], {}).get("name") == name
               for e in events)


def call(engine, name):
    sources = {a.source_definition_id for a in engine.action_catalog.values()
               if a.owner_id == h.ME and a.display_name.split(" · ")[-1] == name}
    candidates = engine._generate_legal_candidates(sources=sources)
    assert candidates, name
    return h.use(engine, candidates[0].display_name, candidates=candidates)


def team(kind, sheet=None):
    bundle = h.compile_character(sheet or stock(kind), actor_id=h.ME)
    engine = h.Gate4ControllerEngine(h.ROOT, match_seed="Jar",
        typed_bundles=(bundle, h.bundle([], actor_id=h.ALLY, cl=20), h.foe_bundle(cl=12)),
        roster_setup={"primary_actor_ids": [h.ME, h.ALLY, h.FOE],
                      "team_by_actor": {h.ME: "a", h.ALLY: "a", h.FOE: "b"},
                      "starting_positions": {h.ME: {"x": 3, "y": 6}, h.ALLY: {"x": 3, "y": 7},
                                             h.FOE: {"x": 5, "y": 6}}})
    h.finish_direct_setup(engine)
    take_turn(engine, h.ME)
    foe = engine.state.actors[h.FOE]
    foe.maximum_hp = foe.current_hp = 200
    return engine, engine.state.actors[h.ME]


def stock_with_wall(kind):
    sheet = stock(kind)
    sheet["gun"].append(insect("gate_snail"))
    return sheet


def lesson(kind, row):
    engine, me = team(kind)
    foe = engine.state.actors[h.FOE]
    if (row.get("range") or {}).get("feet") == 5:
        foe.position = foe.position.model_copy(update={"x": 4})
    me.current_hp = 40
    foe.current_hp = 95
    engine.state.actors[h.ALLY].current_hp = 20
    target = row.get("target", {})
    state = target.get("requires_state")
    if state == "at most 40 hp":
        foe.current_hp = 32
    if state == "temp_hp":
        foe.temporary_hp = 5
    if state == "burning":
        engine._apply_condition(me, "condition:typed.burning", "test", h.FOE, expires_on="END_OF_SCENE")
    if state == "tied kin":
        h.script(engine, [1] * 3)
        call(engine, "A Family Matter" if target["kind"] == "enemy" else "Read as Kin")
        h.ready(engine)
    if state == "prone":
        engine._apply_condition(foe if target["kind"] == "enemy" else me, "condition:typed.prone",
                                "test", h.FOE, expires_on="END_OF_SCENE")
    if mark := target.get("requires_mark"):
        engine._apply_condition(foe, typed_executor.mark_condition_id(mark, h.ME), "test", h.ME, expires_on="END_OF_SCENE")
    if state in ("hurt_us", "hurt_team") or row["name"] == "Joint Debtors":
        engine._commit_damage(me, 15, "FIRE", "test:fire", h.FOE, None, reaction_depth=0)
    needs = row["activation"].get("needs", [])
    if "temp_hp" in needs:
        me.temporary_hp = 6
    if "marked Heat" in needs:
        call(engine, "Between the Claws")
        h.ready(engine)
    if any("Crossing" in need for need in needs):
        engine._apply_condition(me, typed_executor.mark_condition_id("Crossing", h.ME), "test", h.ME,
                                expires_on="END_OF_SCENE", data={"count": 2})
    if row["name"] == "Mind the China":
        engine, me = team(kind, stock_with_wall(kind))
        use(engine, "Close the Gap at 4,6")
        h.ready(engine)
    if row["name"] in ("Veer", "Strip the Roof", "Knotted End", "Cut Underfoot") or any(e["type"] == "each_area" for e in row["effects"]):
        base = ROWS[KINDS[kind][0]]["name"]
        # Aim along the row through the foe, from the keeper rather than the ally.
        use(engine, base if kind == "weathercock_mantis" else base + " at 5,6")
        h.ready(engine)
        area, = zones.owned(engine, me, base)
        assert zones.actor_inside_zone(engine, foe, area), base
    h.script(engine, ([18] if any(e["type"] == "attack" for e in row["effects"]) else []) + [1] * 80)
    for effect in row["effects"]:
        if effect["type"] == "remove_condition" and effect["condition"] != "unconscious":
            engine._apply_condition(me, "condition:typed." + effect["condition"], "test", h.FOE, expires_on="END_OF_SCENE")
    events = call(engine, row["name"])
    if target.get("other_ally"):
        assert any(h.ALLY in event.target_ids for event in events), row["name"]
    if row["cost"]:
        assert any(event.event_type == "RESOURCE_SPENT" for event in events), row["name"]
    assert not any("FAULT" in event.event_type for event in events), row["name"]
    return engine


def test_every_kind_and_breed_resolves_in_the_fight():
    for kind, keys in KINDS.items():
        for key in keys:
            row = ROWS[key]
            if row["activation"]["economy"] not in ("passive", "reaction") and row["name"] != "Wicket":
                lesson(kind, row)


def test_a_call_to_all_the_dead_waits_for_a_dead_friend_not_a_dead_enemy():
    engine, _ = team(None, landholder("everyone_up", level=37))
    ally = engine.state.actors[h.ALLY]
    ally.current_hp = 0
    life_state.die(engine, ally, "test", "test")
    ally.team_id = "b"
    assert not any("Everyone Up" in c.display_name for c in engine._generate_legal_candidates())
    ally.team_id = "a"
    call(engine, "Everyone Up")
    assert not life_state.is_dead(ally) and ally.current_hp == 55


def test_open_and_close_a_wicket_in_the_same_wall():
    engine, me = bout(stock("gate_snail"))
    use(engine, "Close the Gap at 4,6")
    wall, = zones.owned(engine, me, "Close the Gap")
    call(engine, "Wicket")
    assert len(wall.trigger_profile["openings"]) == 1
    h.ready(engine)
    call(engine, "Wicket")
    assert not wall.trigger_profile["openings"]


def test_waiting_healing_and_last_hit_protection_are_spent_once():
    for kind, name, damage in [("clot_beetle", "Hold the Stitch", 24), ("rib_slug", "Last Rib", 90)]:
        engine, me = bout(stock(kind))
        me.current_hp = 40
        call(engine, name)
        h.script(engine, [1] * 20)
        engine._commit_damage(me, damage, "FIRE", "test:fire", h.FOE, None, reaction_depth=0)
        if name == "Last Rib":
            assert me.current_hp == 1 and me.temporary_hp == 5
        else:
            # Crown of Shells absorbs 6 first, then the waiting beetle restores 4.
            assert me.current_hp == 26
        assert not h.held(me, typed_executor.RIDER_DAMAGE_PREFIX)


def duel(kind, *calls):
    sheet = stock(kind, *calls)
    sheet["gun"] += [insect("knuckle_borer", 5), insect("debt_leech"), insect("anvil_beetle", 5)]
    engine = h.Gate4ControllerEngine(h.ROOT, match_seed="Sleeve", typed_bundles=tuple(
        h.compile_character(sheet, actor_id=who) for who in (h.ME, h.FOE)),
        roster_setup={"primary_actor_ids": [h.ME, h.FOE], "team_by_actor": {h.ME: "a", h.FOE: "b"},
                      "starting_positions": {h.ME: {"x": 3, "y": 6}, h.FOE: {"x": 5, "y": 6}}})
    h.finish_direct_setup(engine)
    return engine, *engine.state.initiative_order[:2]


def take_turn(engine, who):
    engine.state.current_slot_index = engine.state.initiative_order.index(who)
    engine.state.current_actor_id = who
    engine._system_start_turn()


def test_waiting_calls_and_melee_reaction(monkeypatch):
    from combat import needle
    from combat.roll_modifiers import DEFENSE_RECORD
    ordinary = needle.ask

    def step(engine, intent, checkpoint, chooser, choice_id, options, **kwargs):
        if choice_id == "choice:needle.rider_step":
            return [options[1]]
        return ordinary(engine, intent, checkpoint, chooser, choice_id, options, **kwargs)

    monkeypatch.setattr(needle, "ask", step)
    for kind, name, attack in [
        ("hem_moth", "Turn the Edge", "Extra Knuckle"), ("hem_moth", "Baste", "Extra Knuckle"),
        ("sleeve_gnat", "Loose Cuff", "Sit Down"), ("sleeve_gnat", "Snag", "Extra Knuckle"),
        ("sleeve_gnat", "Cloud of Sleeves", "Sit Down"), ("rib_slug", "Shut the Ribs", "Sit Down"),
        ("rib_slug", "Cup the Heart", "First Payment"),
        *(("tailcoat_flea", n, "Sit Down") for n in ("Catch the Draught", "Into the Teeth", "Last Button",
                                                    "Take a Passenger", "Coats on the Line")),
        ("marrow_worm", "Raise the Roof", "Extra Knuckle"),
        ("red_twin", "Keep Time", "Sit Down"), ("red_twin", "Other Hand", "Sit Down")
    ]:
        engine, bearer, attacker = duel(kind, name)
        target = engine.state.actors[bearer]
        h.script(engine, [2] * 10)
        if name != "Turn the Edge":
            use(engine, name, actor_id=bearer)
        if kind == "marrow_worm":
            h.script(engine, [18] + [3] * 12)
            events = use(engine, attack, attacker, actor_id=bearer)
            assert said(events, "DAMAGE_COMMITTED", "Raise the Roof")
            continue
        if kind == "red_twin":
            h.script(engine, [18] + [3] * 12)
            use(engine, attack, attacker, actor_id=bearer)
            assert target.temporary_hp == 3, name
            continue
        before = target.position
        if name == "Baste":
            target.reaction_available = False
        if name != "Turn the Edge":
            assert typed_executor._states(target) or h.held(target, DEFENSE_RECORD), name
        take_turn(engine, attacker)
        miss = kind == "tailcoat_flea" and name != "Last Button"
        h.script(engine, ([1] if miss else [18]) + [6] * 16)
        events = use(engine, attack, bearer, actor_id=attacker)
        if kind == "tailcoat_flea":
            assert target.position != before and not typed_executor._states(target), name
        elif name == "Turn the Edge":
            assert said(events, "REACTION_RESOLVED", name)
        else:
            assert not any(c.data.get("next") for c in h.held(target, DEFENSE_RECORD)), name


def test_the_gnat_waits_through_a_melee_hit_for_a_ranged_hit():
    engine, bearer, attacker = duel("sleeve_gnat", "Turn the Shaft", "Give It Back")
    target = engine.state.actors[bearer]
    h.script(engine, [2] * 4)
    use(engine, "Turn the Shaft", actor_id=bearer)
    take_turn(engine, attacker)
    h.script(engine, [18] + [1] * 5 + [18] + [8] * 5 + [18, 18])
    use(engine, "Extra Knuckle", bearer, actor_id=attacker)
    assert any(c.data.get("ranged_only") for c in target.conditions.values())
    engine.state.actors[attacker].action_available = True
    use(engine, "Sit Down", bearer, actor_id=attacker)
    assert not any(c.data.get("ranged_only") for c in target.conditions.values())

    # The crown takes 6 from each blow: 2 of the first 8 land, then 32 of 43 after the gnat takes 5 more.
    assert target.current_hp == 80 - 2 - 32
    returned, = [e for e in engine.events if e.event_type == "DAMAGE_ROLLED" and "give_it_back" in e.source_definition_id]
    assert returned.payload["expression"] == "1d4+5"


def test_a_finisher_needs_a_wound_or_a_debt():
    for kind, name in [("slaughterhouse_scale", "Butcher's Due"), ("debt_leech", "Settle in Full")]:
        engine, me = bout(stock(kind))
        foe = engine.state.actors[h.FOE]
        assert not offered(engine, name)
        if kind == "debt_leech":
            engine._commit_damage(me, 15, "FIRE", "test:fire", h.FOE, None, reaction_depth=0)
        else:
            foe.current_hp = 101
            assert not offered(engine, name)
            foe.current_hp = 100
        assert offered(engine, name)
        h.script(engine, [1] * 25)
        hp = foe.current_hp
        call(engine, name)
        assert foe.current_hp < hp


def test_burst_kiln_needs_the_keepers_blood():
    engine, me = bout(stock("kiln_grub"))
    sources = {a.source_definition_id for a in engine.action_catalog.values() if a.display_name.endswith("· Burst Kiln")}
    assert not engine._generate_legal_candidates(sources=sources)
    engine._commit_damage(me, 7, "FIRE", "test:fire", h.FOE, None, reaction_depth=0)  # the crown takes 6
    assert engine._generate_legal_candidates(sources=sources)


def test_draw_now_loose_next_turn():
    engine, me = bout(stock("bowstring_spider"))
    foe = engine.state.actors[h.FOE]
    call(engine, "Draw to the Ear")
    assert foe.current_hp == 200
    take_turn(engine, h.FOE)
    assert foe.current_hp == 200
    h.script(engine, [1] * 20)
    take_turn(engine, h.ME)
    assert foe.current_hp == 174
    assert not typed_executor._states(me)


def test_roads_and_nets_act_on_their_occupants():
    for kind, name in [("toll_slug", "Close for Repairs"), ("apron_spider", "Shake Out")]:
        engine = lesson(kind, next(row for row in ROWS.values() if row["name"] == name))
        me, foe = (engine.state.actors[who] for who in (h.ME, h.FOE))
        assert not zones.owned(engine, me, ROWS[KINDS[kind][0]]["name"])
        if kind == "toll_slug":
            assert foe.current_hp == 79
        else:
            assert engine._has_condition(foe, "condition:typed.prone")


def test_hits_and_misses_answered_in_play(monkeypatch):
    from combat import needle
    from combat.roll_modifiers import DEFENSE_RECORD

    ordinary = needle.ask

    def step(engine, intent, checkpoint, chooser, choice_id, options, **kwargs):
        if choice_id == "choice:needle.rider_step":
            return [options[1]]
        return ordinary(engine, intent, checkpoint, chooser, choice_id, options, **kwargs)

    monkeypatch.setattr(needle, "ask", step)
    for kind, name, melee, miss in [
        ("knuckle_borer", "Catch the Wrist", True, True), ("far_grasshopper", "Over the Blade", True, True),
        ("gate_snail", "Firing Slit", False, False), ("bellows_flea", "Return Breath", True, False),
        ("rib_slug", "Latch", True, False), ("hearth_cricket", "Hot Handle", True, False),
        ("ladder_centipede", "Rattle the Rungs", True, False), ("tailcoat_flea", "Whistle Past", False, True),
        ("springtail", "Quick Knees", False, True), ("weathercock_mantis", "Gutter Run", False, True),
        ("sleeve_gnat", "Skip", False, False), ("hem_moth", "Loose Seam", True, False),
        ("bowstring_spider", "Finger Guard", False, False), ("rib_slug", "Borrow a Rib", False, False),
    ]:
        engine, bearer, attacker = duel(kind, name)
        user, foe = (engine.state.actors[who] for who in (bearer, attacker))
        h.script(engine, [2] * 20)
        reaction = name in ("Catch the Wrist", "Over the Blade")
        if not reaction:
            use(engine, name, actor_id=bearer)
            assert typed_executor._states(user) or h.held(user, DEFENSE_RECORD), name
        before = user.position
        take_turn(engine, attacker)
        h.script(engine, [1] * 30 if miss else [18] + [6] * 4 + [1] * 20)
        events = use(engine, "Extra Knuckle" if melee else "Sit Down", bearer, actor_id=attacker)
        if reaction:
            assert said(events, "REACTION_RESOLVED", name), name
        if name in ("Skip", "Over the Blade", "Quick Knees", "Gutter Run", "Loose Seam"):
            assert user.position != before, name
        if name in ("Hot Handle", "Firing Slit", "Whistle Past", "Rattle the Rungs", "Return Breath", "Catch the Wrist"):
            assert said(events, "DAMAGE_ROLLED", name), name
        if name == "Latch":
            assert engine._has_condition(foe, "condition:typed.restrained")
        assert not typed_executor._states(user) and not h.held(user, DEFENSE_RECORD), name


def test_the_patient_and_the_keeper_receive_the_right_share():
    from combat.roll_modifiers import DEFENSE_RECORD

    for kind, name, who, damage, patient_hp, keeper_hp in [
        ("hearth_cricket", "Keep the Coals", h.ME, 22, 25, 25),
        ("debt_leech", "Sign for Another", h.ALLY, 25, 15, 30),
        ("red_twin", "Family Meal", h.ALLY, 5, 15, 42),
        ("mourning_match", "Next of Kin", h.ALLY, 5, 17, 42),
        ("red_twin", "Second Heartbeat", h.ALLY, 40, 5, 44),
        ("clot_beetle", "Stay With Me", h.ME, 90, 1, 1),
        ("hem_moth", "Funeral Coat", h.ME, 90, 1, 1),
    ]:
        engine, me = team(kind)
        ally = engine.state.actors[h.ALLY]
        me.current_hp, ally.current_hp = 40, 20
        h.script(engine, [1] * 25)
        use(engine, name, who)
        patient = engine.state.actors[who]
        engine._commit_damage(patient, damage, "FIRE", "test:fire", h.FOE, None, reaction_depth=0)
        assert (patient.current_hp, me.current_hp) == (patient_hp, keeper_hp), name
        assert not typed_executor._states(patient) and not h.held(patient, DEFENSE_RECORD)


def test_walk_into_trip_stones_shards_and_threads():
    for kind, name, aim in [
        ("anvil_beetle", "Mind the Step", (6, 6)),
        ("kiln_grub", "Bad Batch", (9, 6)),
        ("bowstring_spider", "Across the Path", (3, 3)),
        ("door_spider", "Mind the Door", (3, 3)),
        ("bridge_spider", "A Thread Across", (3, 3)),
        ("thirteenth_stair", "One Too Many", (6, 6)),
        ("thirteenth_stair", "Missing Step", (6, 6)),
    ]:
        engine, me = team(kind)
        foe = engine.state.actors[h.FOE]
        sources = {a.source_definition_id for a in engine.action_catalog.values() if a.display_name.endswith("· " + name)}
        candidates = engine._generate_legal_candidates(sources=sources)
        cast = next(c for c in candidates if (c.destination.x, c.destination.y) == aim)
        h.use(engine, cast.display_name, candidates=[cast])
        zone, = zones.owned(engine, me, name)
        assert not zones.actor_inside_zone(engine, foe, zone)
        take_turn(engine, h.FOE)
        h.script(engine, [1] * 20)
        step = next(c for c in engine.legal_candidates() if c.kind == "MOVE" and c.destination in zone.affected_cells)
        h.use(engine, step.display_name, actor_id=h.FOE, candidates=[step])
        if name == "A Thread Across":
            assert engine._has_condition(me, typed_executor.mark_condition_id("Crossing", h.ME))
            take_turn(engine, h.ME)
            call(engine, "Safety Line")
            assert not engine._has_condition(me, typed_executor.mark_condition_id("Crossing", h.ME))
        elif name == "Mind the Door":
            assert engine._has_condition(foe, typed_executor.mark_condition_id("Door Thread", h.ME))
        else:
            assert not zones.owned(engine, me, name)
            if name not in ("Bad Batch", "Missing Step"):
                assert engine._has_condition(foe, "condition:typed.prone")
            assert foe.current_hp == 200 - {"Mind the Step": 0, "Across the Path": 4, "Bad Batch": 9,
                                            "One Too Many": 0, "Missing Step": 4}[name]


def test_waiting_parts_answer_entry_and_the_marked_attacker():
    engine, me = team("kiln_grub")
    foe = engine.state.actors[h.FOE]
    h.script(engine, [18] + [1] * 20)
    call(engine, "United")
    brick, = zones.owned(engine, me, "Hot Brick")
    square, = brick.affected_cells
    for who in (me, foe):
        if who.position == square:
            take_turn(engine, who.entity_id)
            step = next(c for c in engine.legal_candidates() if c.kind == "MOVE" and c.destination.x == 2)
            h.use(engine, step.display_name, actor_id=who.entity_id, candidates=[step])
    take_turn(engine, h.FOE)
    step = next(c for c in engine.legal_candidates() if c.kind == "MOVE" and c.destination == square)
    before = foe.current_hp
    h.use(engine, step.display_name, actor_id=h.FOE, candidates=[step])
    assert foe.current_hp == before - 5

    engine, bearer, enemy = duel("debt_leech", "Witness")
    h.script(engine, [18] + [1] * 20)
    use(engine, "United", actor_id=bearer)
    take_turn(engine, enemy)
    h.script(engine, [18] + [2] * 20)
    events = use(engine, "Extra Knuckle", bearer, actor_id=enemy)
    assert any(e.event_type == "DAMAGE_COMMITTED" and enemy in e.target_ids and e.actor_id == bearer for e in events)


def armed_party(kind, *only):
    from tests.athletics_sweep_support import AXE_KIT

    sheet = stock(kind, *only)
    sheet["equipment"] = [AXE_KIT]
    other = keeper(15)
    other["gun"] = [insect("anvil_beetle", heart=True)]
    other["equipment"] = [AXE_KIT]
    ids = [h.ME, h.ALLY, h.FOE]
    engine = h.Gate4ControllerEngine(h.ROOT, match_seed="Ally",
        typed_bundles=tuple(h.compile_character(sheet if who == h.ME else other, actor_id=who) for who in ids),
        roster_setup={"primary_actor_ids": ids, "team_by_actor": {h.ME: "a", h.ALLY: "a", h.FOE: "b"},
                      "starting_positions": {h.ME: {"x": 3, "y": 6}, h.ALLY: {"x": 3, "y": 7},
                                             h.FOE: {"x": 4, "y": 6}}})
    h.finish_direct_setup(engine)
    take_turn(engine, h.ME)
    return engine, *(engine.state.actors[who] for who in ids)


def offered(engine, name):
    return any(n.endswith("· " + name) for n in names(engine))


def reacted(engine, name):
    return said(engine.events, "REACTION_RESOLVED", name)


def test_cross_the_threshold(monkeypatch):
    from combat import typed_reactions
    h.no_saving_up(monkeypatch)
    # Decline the ordinary Opportunity Attack so the keeper can shut the door.
    monkeypatch.setattr(typed_reactions, "wants_opportunity_attack", lambda *args, **kwargs: False)
    for kind, start, end, reaction in [("thirteenth_stair", 5, 4, "Count Again"),
                                       ("last_guest", 4, 6, "Shut the Door")]:
        engine, me = team(kind)
        foe = engine.state.actors[h.FOE]
        foe.position = foe.position.model_copy(update={"x": start})
        take_turn(engine, h.FOE)
        step = next(c for c in engine.legal_candidates() if c.kind == "MOVE"
                    and (c.destination.x, c.destination.y) == (end, 6))
        h.use(engine, step.display_name, actor_id=h.FOE, candidates=[step])
        assert reacted(engine, reaction) and foe.position.x == start


def test_a_fallen_hand_and_the_last_guest(monkeypatch):
    from combat.living_sources import POOL

    h.no_saving_up(monkeypatch)
    engine, me, ally, foe = armed_party("glove_snail", "A Fallen Hand")
    ally.current_hp = 2
    engine._commit_damage(ally, 30, "FIRE", "test:fire", h.FOE, None, reaction_depth=0)
    assert reacted(engine, "A Fallen Hand")
    assert any(ev.event_type == "ATTACK_ROLLED" and ev.actor_id == h.ME for ev in engine.events)

    for name, nectar, hp in [("Nobody Leaves", 16, 40), ("Flowers for the Dead", 6, 43)]:
        sheet = stock("last_guest", name)
        engine, me = team("last_guest", sheet)
        me.resources[POOL], me.current_hp = 12, 40
        foe = engine.state.actors[h.FOE]
        foe.current_hp = 5
        h.script(engine, [1] * 20)
        engine._commit_damage(foe, 20, "FIRE", "test:fire", h.ALLY, None, reaction_depth=0)
        assert reacted(engine, name)
        assert (me.resources[POOL], me.current_hp) == (nectar, hp)

    engine, me = team("last_guest")
    me.reaction_available = False  # Save the ally with One More Round, not Flowers for the Dead.
    engine.state.rules["zero_hp"] = "dying_2024"
    ally = engine.state.actors[h.ALLY]
    ally.current_hp = 1
    engine._commit_damage(ally, 15, "FIRE", "test:fire", h.FOE, None, reaction_depth=0)
    assert ally.current_hp == 0
    h.script(engine, [1] * 20)
    call(engine, "One More Round")
    assert ally.current_hp == 6 and ally.active


def test_the_coat_remembers_only_the_learned_attack():
    for name in ("Cut to Fit", "The Patch Remembers", "A Whole Day", "Turn the Coat"):
        engine, bearer, enemy = duel("slow_coat", name)
        me, foe = engine.state.actors[bearer], engine.state.actors[enemy]
        use(engine, name, actor_id=bearer)
        take_turn(engine, enemy)
        before = foe.current_hp
        hp = []
        first, other = ("Extra Knuckle", "Sit Down") if name == "Turn the Coat" else ("Sit Down", "Extra Knuckle")
        for attack in (first, other, first, first):
            foe.action_available = True
            h.script(engine, [18] + [3] * 30)
            use(engine, attack, bearer, actor_id=enemy)
            hp.append(me.current_hp)
        assert hp[0] > hp[1] == hp[2]
        assert (hp[3] == hp[2]) == (name == "A Whole Day")
        # The coat prevents all 18 of the repeat and deals them back, where the attacker's own crown takes 6.
        assert before - foe.current_hp == (12 if name == "The Patch Remembers" else 0)


def test_kin_trade_places_and_split_a_blow():
    engine, me, ally, foe = armed_party("straw_heir")
    use(engine, "Read as Kin", h.ALLY)
    standing = me.position, ally.position
    take_turn(engine, h.FOE)
    h.script(engine, [18, 18] + [3] * 20)
    use(engine, "Sit Down", h.ALLY, actor_id=h.FOE)
    assert reacted(engine, "Mistaken for the Heir") and (ally.position, me.position) == standing

    engine, me = team("straw_heir")
    ally = engine.state.actors[h.ALLY]
    use(engine, "Read as Kin", h.ALLY)
    me.current_hp = ally.current_hp = 50
    engine._commit_damage(ally, 40, "FIRE", "test:fire", h.FOE, None, reaction_depth=0)
    assert (ally.current_hp, me.current_hp) == (30, 36)  # Crown of Shells absorbs 6 of the keeper's 20.


def test_a_borrowed_hand_and_a_hot_axe():
    engine, me, ally, foe = armed_party("glove_snail")
    use(engine, "Try My Hand", h.ALLY)
    take_turn(engine, h.ALLY)
    h.script(engine, [18, 18] + [3] * 30)
    events = use(engine, "Fu (Short Axe) attack", h.FOE, actor_id=h.ALLY)
    roll = next(e for e in events if e.event_type == "ATTACK_ROLLED")
    assert roll.payload["modifier"] == 9 and not typed_executor._states(ally)

    engine, me, ally, foe = armed_party("tongs_crab")
    use(engine, "Between the Claws")
    h.script(engine, [18] + [2] * 22)
    use(engine, "Sit Down", h.FOE)
    heat = typed_executor.mark_condition_id("Heat", h.ME)
    assert engine._has_condition(me, heat)
    take_turn(engine, h.ME)
    h.script(engine, [18, 18] + [2] * 30)
    events = use(engine, "Fu (Short Axe) attack", h.FOE)
    assert said(events, "DAMAGE_COMMITTED", "Between the Claws")
    assert not engine._has_condition(me, heat)


def test_feed_a_gun_carrier_count_a_wound_and_shift_a_group():
    engine, me, ally, foe = armed_party("landlords_flea")
    call(engine, "Eat from My Hand")
    take_turn(engine, h.FOE)
    assert not any(h.ME in c.target_ids for c in engine.legal_candidates())
    engine._commit_damage(foe, 6, "FIRE", "test:fire", h.ME, None, reaction_depth=0)
    assert any(h.ME in c.target_ids and c.display_name.endswith("· Sit Down") for c in engine.legal_candidates())

    engine, me = team("tallyman_mite")
    foe = engine.state.actors[h.FOE]
    h.script(engine, [18] + [2] * 20)
    call(engine, "Take Stock")
    foe.current_hp = 37
    h.ready(engine)
    call(engine, "Round Down")
    assert foe.current_hp == 23  # Seven points doubled across realms.
    assert not engine._has_condition(foe, typed_executor.mark_condition_id("Count", h.ME))

    engine, me = team("moving_day_ant")
    ally, foe = engine.state.actors[h.ALLY], engine.state.actors[h.FOE]
    foe.position = foe.position.model_copy(update={"x": 4})
    stood = [(a.position.x, a.position.y) for a in (me, ally, foe)]
    use(engine, "A Hand's Breadth at 4,7")
    assert len({(a.position.x - x, a.position.y - y) for a, (x, y) in zip((me, ally, foe), stood)} - {(0, 0)}) == 1  # all the same way


def test_steal_part_of_a_hat_and_catch_a_projectile():
    engine, me = team("hat_thief")
    foe = engine.state.actors[h.FOE]
    foe.temporary_hp = 25
    call(engine, "Off With It")
    assert (me.temporary_hp, foe.temporary_hp) == (3, 22)
    engine, bearer, attacker = duel("hat_thief", "Catch It")
    take_turn(engine, attacker)
    h.script(engine, [18] + [3] * 30)
    use(engine, "Sit Down", bearer, actor_id=attacker)
    assert reacted(engine, "Catch It") and engine.state.actors[bearer].temporary_hp == 6


def test_inheritance_and_the_last_toast_keep_one_person_standing():
    for kind, name, shield in [("last_guest", "One Last Toast", 4), ("straw_heir", "Inheritance", 3)]:
        engine, me = team(kind)
        ally = engine.state.actors[h.ALLY]
        if kind == "straw_heir":
            use(engine, "Read as Kin", h.ALLY)
            use(engine, name, h.ME)
        else:
            use(engine, name, h.ALLY)
        ally.current_hp = 5
        h.script(engine, [1] * 30)
        engine._commit_damage(ally, 30, "FIRE", "test:fire", h.FOE, None, reaction_depth=0)
        assert (ally.current_hp, ally.temporary_hp) == (1, shield), name


def test_steady_stitches_wait_for_the_borrowers_own_hit():
    engine, me, ally, foe = armed_party("glove_snail")
    ally.current_hp = 15
    use(engine, "Steady Stitches", h.ALLY)
    assert ally.current_hp == 15
    take_turn(engine, h.ALLY)
    h.script(engine, [18] + [1] * 30)
    use(engine, "Fu (Short Axe) attack", h.FOE, actor_id=h.ALLY)
    assert ally.current_hp == 18
    assert not typed_executor._states(ally)


def test_the_button_of_a_call_tells_that_call_alone_with_the_dice_it_rolls():
    import re

    from combat.tabletop import engine_button_description

    for key in ("kiln_grub.white_heart", "anvil_beetle.hang_the_bell", "door_spider.carry_a_thread"):
        sheet = plain_keeper()
        sheet["gun"] = [insect("anvil_beetle", heart=True), insect(key, 5)]  # raised above its printed rank
        engine, _ = bout(sheet)
        action = next(a for a in engine.action_catalog.values() if a.parameters.get("typed", {}).get("source") == f"tianxia.gun.{key}@1")
        words = engine_button_description(action.model_dump(mode="json"))
        assert not re.search(r"\*|#| / \d", words)
        assert set(re.findall(r"\b\d+d\d+", words)) == {
            f"{d['count']}d{d['sides']}" for d in dice(action.parameters["typed"]["effects"])}


def dice(value):
    if isinstance(value, dict) and "sides" in value:
        yield value
    for item in value.values() if isinstance(value, dict) else value if isinstance(value, list) else ():
        yield from dice(item)
