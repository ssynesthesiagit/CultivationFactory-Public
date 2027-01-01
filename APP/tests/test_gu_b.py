"""Book of Jars calls in an ordinary keeper duel."""
import json
import re

from combat.factory_compiler import TYPED_AUTHORITY
from combat.living_sources import AWAKE, DEAD, GRADES, POOL
from tests import h1_support as h
from tests.test_gu import bout, grown, insect, plain_keeper


BOOK = json.loads(TYPED_AUTHORITY.read_bytes())["living_aspects"]
FAMILIES = {"Tide & Frost", "Voice", "Smoke & Dream", "Jar & Venom", "Lamp", "Hours & Luck"}


def stock(kind, grade="Ancient", *, lessons=False):
    sheet = plain_keeper()
    item = insect(kind, grade)
    sheet["gu"] = [item]
    sheet["aspects_and_talents"]["learned_talent_record_ids"] = BOOK[item["kind"]]["lessons"] if lessons else []
    return sheet


def kinds():
    return [(key.split(".")[-1], entry) for key, entry in BOOK.items() if entry["family"] in FAMILIES]


def check_words(words, effects):
    def visit(node):
        if isinstance(node, list):
            for item in node:
                visit(item)
        if not isinstance(node, dict):
            return
        if "dice" in node:
            dice = node["dice"]
            assert f"{dice['count']}d{dice['sides']}" in words, (words, dice)
        if "condition" in node:
            label = node.get("condition_data", {}).get("label", node["condition"].replace("_", " "))
            assert label.lower() in words.lower(), (words, node)
        if node.get("type") == "save":
            assert any(s.upper().startswith(node["ability"]) for s in re.findall(r"(\w+) save", words)), words
        for key, value in node.items():
            if isinstance(value, int) and not isinstance(value, bool) and key in {
                    "distance_ft", "range_ft", "amount", "speed_ft", "climb_speed_ft", "radius_ft", "flat",
                    "blindsight", "darkvision", "truesight", "tremorsense", "forced_movement_ft"}:
                assert not value or re.search(rf"\b{abs(value)}\b", words), (words, key, value)
            visit(value)

    visit(effects)


def section(entry):
    book = (h.ROOT / "authority/bible" / entry["book"]).read_text()
    return book.split(entry["heading"])[1].split("\n### ")[0]


def test_each_grade_matches_the_printed_calls():
    for kind, entry in kinds():
        base, lessons = section(entry).split("**Lessons**")
        lines = [base.split("\n\n")[1], *[s for s in lessons.splitlines() if s.startswith("- **")]]
        for rank, grade in enumerate(GRADES, 1):
            if GRADES[grade] < h.mechanics()[entry["base"]]["grade"]:
                continue
            engine, me = bout(stock(kind, grade, lessons=True))
            actions = {a.parameters["typed"]["source"]: a for a in engine.action_catalog.values()
                       if a.parameters.get("typed", {}).get("source") and " · " not in a.display_name}
            replies = {r["feature_id"]: r for r in engine.typed_reaction_rows[h.ME]}
            for source, line in zip([entry["base"], *entry["lessons"]], lines, strict=True):
                row = h.mechanics()[source]
                key = source + "@0"
                assert "**" + row["name"] in line, (key, line)
                if row["grade"] > GRADES[grade]:
                    assert key not in actions and key not in replies
                    continue
                words = line if source == entry["base"] else grown(line, row["grade"], grade)
                words = re.sub(r"\d+(?:d\d+)?(?: / \d+(?:d\d+)?)+",
                               lambda m: m[0].split(" / ")[rank - 5], words)
                if "*Outside fights.*" in words or "**Passive**" in words:
                    assert key not in actions and key not in replies
                    if "**Passive**" in words:
                        check_words(words, h.held(me, AWAKE)[0].data["rule"])
                    continue
                if "**Reaction**" in words:
                    call = replies[key]
                    price = sum(c["amount"] for c in call["costs"] if c["resource_id"] == POOL)
                else:
                    action = actions[key]
                    call = action.parameters["typed"]
                    price = dict(action.costs).get(POOL, 0)
                assert price == int((re.findall(r"(\d+) Nectar", words) or [0])[0]), words
                limit = re.findall(r"once per (?:long rest|scene|round)", words.lower())
                assert (call.get("use_limit") or "") == (limit or [""])[0], words
                reach = re.search(r"Range:\*\* (\d+) ft", words)
                if reach:
                    assert call["range_ft"] == int(reach[1]), words
                check_words(words, [call["effects"], call.get("area")])


def paid(events):
    return sum(e.payload["amount"] for e in events if e.event_type == "RESOURCE_SPENT"
               and e.actor_id == h.ME and e.payload["resource_id"] == POOL)


def test_each_part_joins_a_real_hit():
    from creation.gu import Joined

    for kind, entry in kinds():
        sheet = stock(kind)
        sheet["gu"].append(insect("anvil_beetle", heart=True))
        sheet["path_and_subpath"]["joined_moves"] = [
            dict(name="On the Ferry", lead=1, call="tianxia.base.anvil_beetle.sit_down", supporters=[0])]
        engine, me = bout(sheet)
        joined = next(a for a in engine.action_catalog.values() if a.display_name == "On the Ferry")
        part, = joined.parameters["parts"]
        assert part["applies_to"] == "self"
        printed = Joined(20, sheet["gu"], []).part(0)
        check_words(printed, part)
        if "dice" in part:
            first = h.mechanics()[entry["base"]]["grade"]
            rolls = sum(level >= first for level in GRADES.values())
            assert part["dice"]["count"] == entry["part"][0]["dice"]["count"] * rolls
            assert f"{part['dice']['count']}d{part['dice']['sides']}" in printed
        me.current_hp = 20
        if part["type"] == "remove_condition":
            condition = "condition:typed." + part["condition"]
            engine._apply_condition(me, condition, "test", h.ME, expires_on=None, data={})
        h.script(engine, [18, 18] + [2] * 10)
        events = h.use(engine, "On the Ferry", h.FOE)
        assert any(e.event_type == "DAMAGE_COMMITTED" for e in events), kind
        assert paid(events) == 2 and not h.held(me, DEAD)
        if part["type"] == "remove_condition":
            assert not h.held(me, condition), kind
        elif part["type"] == "healing":
            assert me.current_hp > 20
        elif part["type"] == "temp_hp":
            assert me.temporary_hp > 0


def face(kind, source, opening=None, *, miss=False, save=False, ally=False):
    sheet = stock(kind)
    sheet["aspects_and_talents"]["learned_talent_record_ids"] = [source]
    rival = stock("lock_snail" if save else "rime_flea", lessons=save)
    team = {h.ME: "a", h.FOE: "b"}
    positions = {h.ME: {"x": 3, "y": 6}, h.FOE: {"x": 4, "y": 6}}
    bundles = [h.compile_character(sheet, actor_id=h.ME), h.compile_character(rival, actor_id=h.FOE)]
    if ally:
        team[h.ALLY] = "a"
        positions[h.ALLY] = {"x": 3, "y": 7}
        bundles.append(h.compile_character(stock("lock_snail"), actor_id=h.ALLY))
    engine = h.Gate4ControllerEngine(h.ROOT, match_seed="Jar replies", typed_bundles=tuple(bundles),
        roster_setup={"primary_actor_ids": list(team), "team_by_actor": team, "starting_positions": positions})
    victim = h.ALLY if ally else h.ME
    h.finish_direct_setup(engine)
    me, foe = engine.state.actors[h.ME], engine.state.actors[h.FOE]
    me.maximum_hp = foe.maximum_hp = me.current_hp = foe.current_hp = 200
    for actor in ([me, foe] if opening else [foe]):
        if engine.state.current_actor_id != actor.entity_id:
            engine.state.current_slot_index = engine.state.initiative_order.index(actor.entity_id)
            engine.state.current_actor_id = actor.entity_id
            engine._system_start_turn()
        if actor is me:
            me.current_hp = 100
            h.use(engine, opening, h.FOE if kind == "tab_beetle" else victim if ally else None)
    h.script(engine, ([1, 20, 4, 4, 4, 4] if save else [1 if miss else 18] * 2) + [2] * 40)
    events = h.use(engine, "Stop the Wheel" if save else "Bite the Heel", victim, actor_id=h.FOE)
    return engine, me, foe, events


def test_reactions_and_waiting_calls_follow_real_attacks_and_saves():
    for kind, entry in kinds():
        for source in [entry["base"], *entry["lessons"]]:
            row = h.mechanics()[source]
            if row["activation"]["economy"] != "reaction":
                continue
            triggers = row["activation"]["classification"]["kinds"]
            engine, me, foe, events = face(kind, source, "On the Slate" if kind == "tab_beetle" else None, miss="missed" in triggers, ally="ally_damaged" in triggers)
            assert any(e.event_type == "REACTION_RESOLVED" and e.source_definition_id == source + "@0"
                       for e in events), (row["name"], [e.event_type for e in events])
            assert paid(events) == row["cost"][0][0]["amount"], source
            assert not me.reaction_available
    for kind, name, miss in (("pillow_grub", "Nod Off", False), ("pillow_grub", "Share a Pillow", False),
                             ("pillow_grub", "Light Sleeper", True), ("hecklers_beetle", "Fine Swing", True),
                             ("second_pulse", "Try Again", False)):
        entry = BOOK["tianxia.aspect." + kind]
        source = next(k for k in [entry["base"], *entry["lessons"]] if h.mechanics()[k]["name"] == name)
        engine, me, foe, events = face(kind, source, name, miss=miss, save=kind == "second_pulse",
                                        ally=name == "Share a Pillow")
        assert not h.held(engine.state.actors[h.ALLY] if name == "Share a Pillow" else me,
                          "condition:typed.rider_damage_state."), name
        if kind == "pillow_grub":
            assert h.held(foe, "condition:typed.unconscious"), name
        elif kind == "hecklers_beetle":
            assert h.held(foe, "condition:typed.roll_modifier")[0].data["amount"] == -7
        else:
            assert me.current_hp == 116 and not h.held(me, "condition:typed.restrained")


def test_waiting_benefits_are_spent_by_the_strike_that_wakes_them():
    for kind, name, miss, result in (
            ("hecklers_beetle", "Stand and Bow", True, "prone"),
            ("hecklers_beetle", "Name the Champion", True, "reaction_denied"),
            ("hecklers_beetle", "Bring the House Down", True, "frightened"),
            ("wake_moth", "Forget My Face", True, "frightened"),
            ("cradle_spider", "Carry Mother", False, "restrained"),
            ("porch_moth", "Take the Latch", True, "reaction_denied"),
            ("witness_fly", "Drying Line", False, "mark.reflection."),
            ("second_pulse", "Heart Starts Late", False, "prone"),
            ("loaded_weevil", "Bet the House", False, "prone"),
            ("supper_fly", "Set a Place", True, None)):
        entry = BOOK["tianxia.aspect." + kind]
        source = next(k for k in entry["lessons"] if h.mechanics()[k]["name"] == name)
        engine, me, foe, events = face(kind, source, name, miss=miss, ally=name == "Take the Latch")
        bearer = engine.state.actors[h.ALLY] if name == "Take the Latch" else me
        assert not h.held(bearer, "condition:typed.rider_damage_state."), name
        if result:
            assert h.held(me if name == "Bet the House" else foe, "condition:typed." + result), name
        if name in ("Set a Place", "Heart Starts Late"):
            assert any(e.event_type == "HEALING_APPLIED" for e in events), name


def test_winter_boot_keeps_its_save_and_its_damage():
    engine, _ = bout(stock("rime_flea", lessons=True))
    h.script(engine, [4] + [5] * 10)
    foe = engine.state.actors[h.FOE]
    h.use(engine, "Winter Boot", h.FOE)
    assert h.last(engine, "DAMAGE_ROLLED").payload["total"] == 50
    assert foe.current_hp < 200
    assert h.held(foe, "condition:typed.restrained")[0].data["repeat_save"]["ability"] == "CON"


def test_loaded_weevil_rolls_decide_the_direction_and_fall():
    for die, x in ((18, 6), (17, 4)):
        engine, _ = bout(stock("loaded_weevil"))
        h.script(engine, [die] + [2] * 4)
        h.use(engine, "Heavy Side Down", h.FOE)
        assert engine.state.actors[h.FOE].position.x == x
    engine, _ = bout(stock("loaded_weevil", lessons=True))
    h.script(engine, [1] + [4] * 10)
    h.use(engine, "Knuckle Bones", h.FOE)
    assert h.held(engine.state.actors[h.FOE], "condition:typed.prone")


def test_object_calls_cleanse_and_damage_the_selected_cup():
    from combat.gate2_runtime_models import RuntimeObjectState

    for kind, name in (("bitter_gnat", "Taste Test"), ("pot_cicada", "Test the Ware")):
        engine, me = bout(stock(kind, lessons=True))
        engine.state.objects["cup"] = RuntimeObjectState(
            object_id="cup", object_kind="cup", position=me.position.model_copy(update={"x": 4}),
            unattended=True, flammable=False, ac=10, current_hp=100, maximum_hp=100,
            component={"afflictions": {"dose": {"kind": "poison", "grade": "ordinary"}}})
        h.use(engine, name, "cup")
        cup = engine.state.objects["cup"]
        if kind == "bitter_gnat":
            assert not cup.component.get("afflictions") and cup.current_hp == 100
        else:
            assert cup.current_hp < 100


def test_calls_that_wait_for_a_turn_land_once_at_the_printed_edge():
    for kind, name, attack, end, total in (
            ("late_bell_spider", "Strike Late", True, False, 11),
            ("late_bell_spider", "After the Blow", True, True, 11),
            ("late_bell_spider", "Set the Bell", False, False, 18),
            ("late_bell_spider", "Dinner Gong", False, False, 16),
            ("blue_widow", "Hatch Inside", False, False, 24),
            ("widows_hourglass", "Slow Drip", True, True, 11),
            ("widows_hourglass", "One Grain Left", True, False, 11),
            ("pallbearers_watch", "Burial Detail", False, False, 20)):
        engine, me = bout(stock(kind, lessons=True))
        h.script(engine, [18 if attack else 1] + [2] * 40)
        h.use(engine, name, None if name == "Dinner Gong" else h.FOE)
        assert not h.events(engine, "DAMAGE_ROLLED"), name
        engine.end_turn()
        assert len(h.events(engine, "DAMAGE_ROLLED")) == int(not end), name
        foe = engine.state.actors[h.FOE]
        if name == "Hatch Inside":
            assert h.held(foe, "condition:typed.poisoned")
        engine.end_turn()
        if name == "Hatch Inside":
            assert not h.held(foe, "condition:typed.poisoned")
        assert [e.payload["total"] for e in h.events(engine, "DAMAGE_ROLLED")] == [total], name


def party(kind, *, enemies=False, close=False):
    ids = [h.ME, h.FOE, h.ALLY]
    bundles = tuple(h.compile_character(stock(k, lessons=i == h.ME), actor_id=i)
                    for i, k in zip(ids, [kind, "lock_snail", "lock_snail"]))
    engine = h.Gate4ControllerEngine(h.ROOT, match_seed="B", typed_bundles=bundles,
        roster_setup={"primary_actor_ids": ids, "team_by_actor": dict(zip(ids, ["a", "b", "b" if enemies else "a"])),
                      "starting_positions": {h.ME: {"x": 3, "y": 6}, h.FOE: {"x": 4 if close else 7, "y": 6}, h.ALLY: {"x": 3, "y": 7}}})
    h.finish_direct_setup(engine)
    while engine.state.current_actor_id != h.ME:
        engine.end_turn()
    me, foe, other = (engine.state.actors[i] for i in ids)
    for actor in (me, foe, other):
        actor.maximum_hp, actor.current_hp = 300, 100
    return engine, me, foe, other


def test_second_pulse_changes_a_roll_and_heals_the_right_patient():
    for name, healed, shared in (("Steady Hand", 0, 8), ("Hold Your Breath", 0, 8),
                                 ("Pass the Beat On", 10, 0), ("Count to Two", 8, 8)):
        engine, me, foe, ally = party("second_pulse")
        h.use(engine, name, h.ALLY)
        h.script(engine, [1, 20] + [2] * 30)
        if name == "Steady Hand":
            h.attack(engine, h.ALLY, h.FOE)
        else:
            h.force_save(engine, h.ALLY, "CON", typed=True)
        assert (me.current_hp, ally.current_hp) == (100 + healed, 100 + shared), name
        assert not h.held(ally, "condition:typed.second_chance")


def test_the_two_cups_and_the_wrong_foot_move_the_right_fighters():
    engine, me, foe, other = party("loaded_weevil", enemies=True)
    places = other.position, foe.position
    h.script(engine, [1] * 30)
    h.use(engine, "Two Cups", h.FOE)
    assert (foe.position, other.position) == places
    assert foe.current_hp == other.current_hp == 94

    engine, me, foe, ally = party("odd_shoe")
    start = me.position
    h.script(engine, [1, 1])
    h.use(engine, "Wrong Foot", h.FOE)
    assert me.position == start and engine._distance_actor_to_actor(ally, foe) == 5
    assert foe.current_hp == 100


def test_a_dose_waits_for_the_patient_or_their_melee_hit():
    for kind, name in (("pot_cicada", "Ringing Handle"), ("pickle_louse", "Long Spoon"),
                       ("milk_maggot", "Under the Tongue")):
        engine, me, foe, ally = party(kind, close=True)
        h.use(engine, name, h.ALLY)
        waiting = "condition:typed.rider_damage_state."
        assert h.held(ally, waiting), name
        while engine.state.current_actor_id != h.ALLY:
            engine.end_turn()
        if kind == "milk_maggot":
            assert ally.current_hp > 100
        else:
            h.script(engine, [18, 18] + [2] * 20)
            events = h.use(engine, "Unarmed Strike", h.FOE, actor_id=h.ALLY)
            assert any(e.event_type == "DAMAGE_ROLLED" and e.actor_id == h.ME for e in events), name
        assert not h.held(ally, waiting), name


def test_blindsight_from_another_square_finds_who_stands_by_it():
    """A Part can set the sense down away from the keeper: it sees from there, in the dark too, and not from the keeper."""
    from combat import senses

    sheet = stock("anvil_beetle")
    sheet["gu"] = [insect("door_spider"), insect("anvil_beetle", heart=True)]
    sheet["path_and_subpath"]["joined_moves"] = [
        dict(name="On the Ferry", lead=1, call="tianxia.base.anvil_beetle.sit_down", supporters=[0])]
    engine, me = bout(sheet)
    foe = engine.state.actors[h.FOE]
    h.script(engine, [18, 18] + [2] * 10)
    h.use(engine, "On the Ferry", h.FOE)
    place, = [c.data["rule"]["sense_origin"] for c in me.conditions.values() if (c.data.get("rule") or {}).get("sense_origin")]
    me.position = me.position.model_copy(update={"x": place["x"] + 8, "y": place["y"]})
    engine._apply_condition(foe, "condition:typed.invisible", "test", h.FOE, expires_on=None, data={})
    for squares, seen in ((2, True), (3, False)):
        foe.position = foe.position.model_copy(update={"x": place["x"], "y": place["y"] + squares})
        assert senses.perceives(engine, me, foe) is seen
        senses.pinpoints(engine, me, foe)


def test_only_the_first_guest_eats_and_gossip_reaches_a_neighbour():
    engine, _, foe, other = party("second_helping", enemies=True)
    h.script(engine, [2] * 32)
    h.use(engine, "Help Yourselves", h.FOE)
    engine.end_turn()
    first = engine.state.actors[engine.state.current_actor_id]
    assert first.current_hp == 84
    engine.end_turn()
    assert foe.current_hp + other.current_hp == 184

    engine, _, foe, other = party("neighbour_moth", enemies=True, close=True)
    h.use(engine, "Gossip", h.FOE)
    assert not h.held(other, "condition:typed.mark.gossip.")
    for _ in range(3):
        engine.end_turn()
    assert all(h.held(a, "condition:typed.mark.gossip.") for a in (foe, other))


def test_two_answers_use_the_last_die_and_the_third_roll_is_fresh():
    engine, _, _, _ = party("well_uncle")
    h.script(engine, [7, 2, 3, 4])
    def save():
        return h.force_save(engine, h.FOE, "STR", typed=True, forcer=h.ME).payload["natural_result"]
    assert save() == 7
    h.use(engine, "Drop the Penny")
    assert [save(), save(), save()] == [7, 7, 4]


def test_only_the_first_signer_to_break_a_promise_pays():
    engine, me, foe, _ = party("tab_beetle", enemies=True)
    h.use(engine, "Sign Here", h.FOE)
    h.script(engine, [1, 1] + [2] * 20)
    h.attack(engine, h.FOE, h.ME)
    h.attack(engine, h.ME, h.FOE)
    assert (me.current_hp, foe.current_hp) == (100, 100)
    for _ in range(4):
        engine.end_turn()
    assert (me.current_hp, foe.current_hp) == (100, 84)


def test_filed_damage_is_delivered_once_and_echoes_use_real_wounds():
    engine, me, foe, events = face("rain_clerk", "tianxia.base.rain_clerk.file_the_rain")
    saved = next(e.payload["rolled_or_pending_damage"] for e in events if e.event_type == "DAMAGE_COMMITTED")
    assert saved and me.current_hp == foe.current_hp == 200
    engine.end_turn()
    engine.end_turn()
    assert foe.current_hp == 200 - saved
    assert not h.held(me, "condition:typed.state.filed_rain")

    engine, me, foe, _ = party("yesterday_wasp", enemies=True)
    h.script(engine, [18] + [4] * 20)
    h.attack(engine, h.ME, h.FOE, bonus=100)
    hurt = 100 - foe.current_hp
    assert hurt > 1
    h.use(engine, "Yesterday at Noon at 7,6")
    h.use(engine, "Say It Now")
    assert foe.current_hp == 100 - hurt - hurt // 2
    for _ in range(4):
        engine.end_turn()
    assert foe.current_hp == 100 - hurt - hurt // 2


def test_a_veil_hides_its_bearer_only_from_the_named_side():
    from combat.stealth import sees

    engine, me, foe, ally = party("name_louse")
    h.use(engine, "Never Met", h.ME)
    assert not sees(engine, foe, me) and sees(engine, ally, me)
    engine, me, foe, friend = party("name_louse", enemies=True)
    h.script(engine, [1] * 8)
    h.use(engine, "Wrong Name", h.FOE)
    assert not sees(engine, friend, foe) and sees(engine, me, foe)


def test_the_lantern_moves_the_ally_and_the_tick_spends_rest():
    engine, me, _, ally = party("ditch_lantern")
    start, here = ally.position, me.position
    h.use(engine, "Never Been", h.ALLY)
    assert ally.position != start and me.position == here
    assert engine.grid.distance_ft(start, ally.position) <= 20
    assert not ally.turn_flags.get("ignore_difficult_ft")
    for prone in (True, False):
        engine, me, foe, _ = party("shut_eye_tick", enemies=True)
        if prone:
            engine._apply_condition(me, "condition:typed.prone", "test", h.FOE, expires_on=None, data={})
        speed = engine._effective_speed(foe)
        h.use(engine, "Heavy Lids", h.FOE)
        assert not h.held(me, "condition:typed.prone")
        assert me.current_hp == (100 if prone else 97)
        assert engine._effective_speed(foe) == speed - 20
