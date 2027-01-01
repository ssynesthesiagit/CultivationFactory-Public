import json
import re
from tests.test_gu import bout, keeper, insect, h, plain_keeper, grown, PATH
from combat import zones, typed_executor
from combat.living_sources import AWAKE, DEAD

DATA = h.ROOT / "authority/typed_mechanics"
FAMILIES = {"Stone", "Wing & Wind", "Ember", "Bone & Sinew", "Blood", "Silk"}
KINDS = {key.split(".")[-1]: value for key, value in json.loads((DATA / "living_aspects.json").read_text()).items()
         if value["family"] in FAMILIES}
ROWS = {key: value for file in (DATA / "abilities").glob("gu*.json")
        for key, value in json.loads(file.read_text()).items()}


def stock(kind, grade="Ancient"):
    sheet = plain_keeper()
    sheet["path_and_subpath"]["feature_build_choices"] = {PATH + ".feature.crowned_heart": {"choice": "shells"}}
    lead = "bellows_flea" if kind == "anvil_beetle" else "anvil_beetle"
    sheet["gu"] = [insect(lead, heart=True), insect(kind, grade), insect(kind, grade, awake=False)]
    sheet["aspects_and_talents"]["learned_talent_record_ids"] = KINDS[kind]["lessons"]
    sheet["path_and_subpath"]["joined_moves"] = [
        {"name": "United", "lead": 0, "call": KINDS[lead]["base"], "supporters": [1]}]
    return sheet


def call(engine, name):
    sources = {a.source_definition_id for a in engine.action_catalog.values()
               if a.owner_id == h.ME and a.display_name == name}
    candidates = engine._generate_legal_candidates(sources=sources)
    assert candidates, name
    return h.use(engine, candidates[0].display_name, candidates=candidates)


def tables(value):
    if isinstance(value, dict):
        yield value
        for key, item in value.items():
            if key != "variants":  # compared separately against each lesson
                yield from tables(item)
    elif isinstance(value, list):
        for item in value:
            yield from tables(item)


def compare_book(engine, entry):
    family = entry["family"].lower().replace(" & ", "_and_")
    page = (DATA.parent / "bible/08_book_of_jars" / (family + ".md")).read_text()
    section = page.split(entry["heading"])[1].split("### ")[0]
    assert section.count("*Outside fights.*") <= 2
    compiled = {a.parameters["typed"]["source"]: a.parameters["typed"]
                for a in engine.action_catalog.values() if a.owner_id == h.ME
                and a.parameters.get("typed", {}).get("source", "").endswith("@1") and not a.parameters.get("step")}
    reactions = {r["feature_id"]: r for r in engine.typed_reaction_rows.get(h.ME, [])}
    for key in [entry["base"], *entry["lessons"]]:
        source = key + "@1"
        record = ROWS[key]
        name = record["name"]
        line = next(s for s in section.splitlines() if s.startswith(("**" + name + ".**", "- **" + name + "**")))
        cost = re.search(r"Cost:\*\* (\d+) Nectar", line)
        assert sum(c["amount"] for way in record["cost"] for c in way) == (int(cost[1]) if cost else 0), name
        if record["activation"]["economy"] == "passive":
            assert source not in compiled and ("*Outside fights.*" in line or record.get("worn")), name
            continue
        if record.get("offered_as"):
            assert source not in compiled and "When you call " in line
            base = compiled[entry["base"] + "@1"]
            menu = base["effects"][0]["variants"]
            option, = [o for o in menu["options"] if o.get("rider") == source]
            assert option["display_label"] == name and not option["costs"]
            row = {**base, "effects": option["effects"]}
        else:
            row = compiled[source] if source in compiled else reactions[source]
        assert record.get("use_limit") == next((lim for lim in ("once per scene", "once per long rest")
                                                 if lim in line.lower()), None), name
        if source in compiled or record.get("offered_as"):
            assert row.get("use_limit") == record.get("use_limit"), name
            distance = int((re.findall(r"Range:\*\* (?:\d+ / )*(\d+) ft", line) or [0])[0])
            # Self-origin lines and teleports use their printed extent for menu targeting.
            if not distance and (row.get("area") or {}).get("shape") == "line":
                distance = row["area"]["size_ft"]
            if not distance:
                distance = next((e["distance_ft"] for e in row["effects"] if e["type"] == "teleport"), 0)
            assert (row.get("range_ft") or 0) == distance, name
        if "When you call " in line:
            base = compiled[entry["base"] + "@1"]
            assert ROWS[entry["base"]]["name"] in line
            attack, = row["effects"]
            strike, = base["effects"]
            assert attack["attack_kind"] == strike["attack_kind"] and attack["count"] == strike["count"]
            if "instead of dealing damage" not in line:
                assert attack["on_hit"][0] == strike["on_hit"][0]
                line += " " + next(s for s in section.splitlines() if s.startswith("**" + ROWS[entry["base"]]["name"] + ".**"))
        effects = list(tables(row["effects"]))
        # The Ancient keeper uses the final entry of every printed progression.
        if key != entry["base"] and not record.get("offered_as"):  # a variant rolls the dice of its base
            line = grown(line, record["grade"])
        last = re.sub(r"(?:\d+(?:d\d+)? / )+", "", line)
        assert sorted(re.findall(r"\b\d+d\d+\b", last)) == sorted(
            f"{e['count']}d{e['sides']}" for e in effects if "sides" in e and "count" in e), name
        assert [s[:3].lower() for s in re.findall(r"(Strength|Dexterity|Constitution|Wisdom) save", line)] == [
            e["ability"] for e in effects if e.get("type") == "save"], name
        for effect in effects:
            if effect.get("type") in ("condition", "remove_condition"):
                word = effect["condition"].title()
                assert word in line or (word == "Prone" and "stand" in line.lower()), name
            if effect.get("type") == "response_use":
                assert "once per " + effect["per"] in line.lower(), name
            for field in ("distance_ft", "speed_ft", "amount", "size_ft", "flat", "radius_ft"):
                number = effect.get(field)
                if isinstance(number, int) and number and effect.get("kind") != "minutes":
                    assert re.search(rf"\b{abs(number)}\b", last), (name, field, number)


def test_each_kind_at_each_grade_and_as_a_supporter(monkeypatch):
    from combat import needle

    ordinary = needle.ask

    def choose_step(engine, intent, checkpoint, chooser, choice_id, options, **kwargs):
        if choice_id == "choice:needle.rider_step":
            return [options[1]]  # first destination after Stay
        return ordinary(engine, intent, checkpoint, chooser, choice_id, options, **kwargs)

    monkeypatch.setattr(needle, "ask", choose_step)
    for kind, entry in KINDS.items():
        base = ROWS[entry["base"]]
        for rank, (grade, level) in enumerate(zip(("Wild", "Tended", "Crowned", "Ancient"), (1, 5, 10, 15)), 1):
            if level < base["grade"]:
                continue
            sheet = stock(kind, grade)
            sheet["aspects_and_talents"]["learned_talent_record_ids"] = []
            engine, me = team(kind, sheet) if kind in ("pack_ant", "glove_snail", "straw_heir") else bout(sheet)
            foe = engine.state.actors[h.FOE]
            assert engine._has_condition(me, AWAKE + "1")
            if entry["manner"] != "Grown in":
                assert not engine._has_condition(me, AWAKE + "2")
            if base.get("worn"):
                worn = h.held(me, AWAKE + "1")[0].data["rule"]
                assert worn and "$" not in str(worn), kind
            elif base["activation"]["economy"] == "reaction":
                answer = next(r for r in engine.typed_reaction_rows[h.ME] if r["feature_id"] == entry["base"] + "@1")
                if base["name"] == "Nobody Leaves":
                    assert answer["effects"][0]["flat"] == 4
                else:
                    assert answer["effects"][0]["dice"]["count"] == rank
            else:
                me.current_hp = 35
                if kind == "latch_leech":
                    foe.current_hp -= 1
                if kind == "brand_ant":
                    foe.position = foe.position.model_copy(update={"x": 4})
                attack = any(e["type"] == "attack" for e in base["effects"])
                h.script(engine, ([18] if attack else []) + [1] * 40)
                before = set(me.conditions) | set(foe.conditions)
                if kind == "moving_day_ant":
                    h.use(engine, base["name"] + " at 5,6")
                    assert foe.position.y < 6
                    continue
                events = call(engine, base["name"])
                assert not any("FAULT" in e.event_type for e in events), kind
                if attack and kind != "latch_leech":
                    # A keeper of a higher realm deals double damage to the lower-realm foe.
                    assert foe.current_hp == 200 - 2 * (rank + 3), (kind, grade, foe.current_hp)
                elif kind in ("hat_thief", "landlords_flea"):
                    assert foe.current_hp == 200 - 2 * rank
                elif kind == "glove_snail":
                    assert typed_executor._states(engine.state.actors[h.ALLY])
                elif kind in ("clot_beetle", "peg_cricket"):
                    assert me.current_hp == 35 + (rank + 3 if kind == "clot_beetle" else 2 * (rank - 1))
                elif entry["manner"] == "Set out" or kind == "weathercock_mantis":
                    assert zones.owned(engine, me, base["name"]), kind
                elif kind == "brand_ant":
                    assert any("hp" in str(e.payload).lower() for e in events)
                elif kind == "latch_leech":
                    assert me.position.x != 3 or me.position.y != 6
                elif kind in ("far_grasshopper", "springtail", "pack_ant"):
                    assert (me.position.x, me.position.y) != (3, 6), kind
                else:
                    assert len((set(me.conditions) | set(foe.conditions)) - before) >= 1, kind
        engine, me = team(kind)
        part, = entry["part"]
        joined = next(a for a in engine.action_catalog.values() if a.display_name == "United")
        compiled, = joined.parameters["parts"]
        from combat.living_sources import part_rolls
        rolls = part_rolls(base["grade"], "Ancient")
        assert all(compiled[k] == v for k, v in part.items() if k not in ("triggers", "dice")), kind
        if "dice" in part:
            assert compiled["dice"] == {**part["dice"], "count": rolls}
        foe = engine.state.actors[h.FOE]
        foe.position = foe.position.model_copy(update={"x": 4})
        me.current_hp = 40
        start = me.position
        h.script(engine, [18, 18] + [1] * 30)
        if part["type"] == "remove_condition":
            engine._apply_condition(me, "condition:typed.prone", "test", h.FOE, expires_on="END_OF_SCENE")
        events = call(engine, "United")
        t = part["type"]
        if t == "temp_hp":
            assert me.temporary_hp == part.get("flat", rolls), kind
        elif t == "healing":
            assert me.current_hp == 40 + part.get("flat", rolls), kind
        elif t == "remove_condition":
            assert not engine._has_condition(me, "condition:typed.prone"), kind
        elif t == "rider_step":
            assert me.position != start, kind
        elif t == "zone":
            zone, = zones.owned(engine, me, part["name"])
            assert len(zone.affected_cells) == 1
        elif t in ("ac_bonus", "resistance", "speed"):
            recipient = h.FOE if t == "speed" else h.ME
            amount = part["damage_types"][0].upper() if t == "resistance" else part["amount"]
            assert any(ev.event_type == "MODIFIER_APPLIED" and recipient in ev.target_ids
                       and ev.payload.get("value") == amount for ev in events), kind
        else:
            who = h.FOE if t == "reaction_denied" else h.ALLY if kind == "red_twin" else h.ME
            assert any(c.source_definition_id == joined.source_definition_id
                       for c in engine.state.actors[who].conditions.values()), kind
        assert engine.state.actors[h.FOE].current_hp < 200, kind
        assert not engine._has_condition(me, DEAD + "1"), kind
        assert "1" in me.turn_flags["once_per_turn:joined"], kind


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


def test_printed_calls():
    for kind, entry in KINDS.items():
        compare_book(team(kind)[0], entry)


def stock_with_wall(kind):
    sheet = stock(kind)
    sheet["gu"].append(insect("gate_snail"))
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
        h.use(engine, "Close the Gap at 4,6")
        h.ready(engine)
    if row["name"] in ("Veer", "Strip the Roof", "Knotted End", "Cut Underfoot") or any(e["type"] == "each_area" for e in row["effects"]):
        base = ROWS[KINDS[kind]["base"]]["name"]
        # Aim along the row through the foe, from the keeper rather than the ally.
        h.use(engine, base if kind == "weathercock_mantis" else base + " at 5,6")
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


def test_lessons_resolve_in_the_fight():
    for kind, entry in KINDS.items():
        for key in entry["lessons"]:
            row = ROWS[key]
            if row.get("offered_as"):
                continue  # chosen inside the base, exercised below
            if row["activation"]["economy"] not in ("passive", "reaction") and row["name"] != "Wicket":
                lesson(kind, row)


def test_open_and_close_a_wicket_in_the_same_wall():
    engine, me = bout(stock("gate_snail"))
    h.use(engine, "Close the Gap at 4,6")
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
            # Crown of Shells absorbs 5 first, then the waiting beetle restores 8.
            assert me.current_hp == 29
        assert not h.held(me, typed_executor.RIDER_DAMAGE_PREFIX)


def duel(kind, name):
    sheet = stock(kind)
    sheet["gu"] += [insect("knuckle_borer", "Ancient"), insect("debt_leech", "Ancient")]
    sheet["aspects_and_talents"]["learned_talent_record_ids"] = [
        key for key in KINDS[kind]["lessons"] if ROWS[key]["name"] == name]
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
            h.use(engine, name, actor_id=bearer)
        if kind == "marrow_worm":
            h.script(engine, [18] + [3] * 12)
            events = h.use(engine, attack, attacker, actor_id=bearer)
            assert any(e.event_type == "DAMAGE_COMMITTED" and "raise_the_roof" in e.source_definition_id
                       for e in events)
            continue
        if kind == "red_twin":
            h.script(engine, [18] + [3] * 12)
            h.use(engine, attack, attacker, actor_id=bearer)
            assert target.temporary_hp == 9, name
            continue
        before = target.position
        if name == "Baste":
            target.reaction_available = False
        if name != "Turn the Edge":
            assert typed_executor._states(target) or h.held(target, DEFENSE_RECORD), name
        take_turn(engine, attacker)
        miss = kind == "tailcoat_flea" and name != "Last Button"
        h.script(engine, ([1] if miss else [18]) + [6] * 16)
        events = h.use(engine, attack, bearer, actor_id=attacker)
        if kind == "tailcoat_flea":
            assert target.position != before and not typed_executor._states(target), name
        elif name == "Turn the Edge":
            assert any(e.event_type == "REACTION_RESOLVED" and "turn_the_edge" in e.source_definition_id
                       for e in events), [(e.event_type, e.source_definition_id) for e in events]
        else:
            assert not any(c.data.get("next") for c in h.held(target, DEFENSE_RECORD)), name


def test_the_gnat_waits_through_a_melee_hit_for_a_ranged_hit():
    engine, bearer, attacker = duel("sleeve_gnat", "Give It Back")
    target = engine.state.actors[bearer]
    h.script(engine, [2] * 4)
    h.use(engine, "Turn the Shaft", actor_id=bearer)
    take_turn(engine, attacker)
    h.script(engine, [18, 1, 1, 1, 1, 18, 8, 8, 8, 8, 18, 18])
    h.use(engine, "Extra Knuckle", bearer, actor_id=attacker)
    assert any(c.data.get("ranged_only") for c in target.conditions.values())
    engine.state.actors[attacker].action_available = True
    h.use(engine, "Sit Down", bearer, actor_id=attacker)
    assert not any(c.data.get("ranged_only") for c in target.conditions.values())

    # The crown takes 5 from each blow: 2 of the first 7 land, then 19 of 35 after the gnat takes 11 more.
    assert target.current_hp == 80 - 2 - 19
    returned, = [e for e in engine.events if e.event_type == "DAMAGE_ROLLED" and "give_it_back" in e.source_definition_id]
    assert returned.payload["expression"] == "2d4+11"


def test_a_finisher_needs_a_wound_or_a_debt():
    from tests.test_gu import names

    for kind, name in [("slaughterhouse_scale", "Butcher's Due"), ("debt_leech", "Settle in Full")]:
        engine, me = bout(stock(kind))
        foe = engine.state.actors[h.FOE]
        assert name not in names(engine)
        if kind == "debt_leech":
            engine._commit_damage(me, 15, "FIRE", "test:fire", h.FOE, None, reaction_depth=0)
        else:
            foe.current_hp = 101
            assert name not in names(engine)
            foe.current_hp = 100
        assert name in names(engine)
        h.script(engine, [1] * 25)
        hp = foe.current_hp
        call(engine, name)
        assert foe.current_hp < hp


def test_burst_kiln_needs_the_keepers_blood():
    engine, me = bout(stock("kiln_grub"))
    sources = {a.source_definition_id for a in engine.action_catalog.values() if a.display_name == "Burst Kiln"}
    assert not engine._generate_legal_candidates(sources=sources)
    engine._commit_damage(me, 6, "FIRE", "test:fire", h.FOE, None, reaction_depth=0)  # the crown takes 5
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
        assert not zones.owned(engine, me, ROWS[KINDS[kind]["base"]]["name"])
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
            h.use(engine, name, actor_id=bearer)
            assert typed_executor._states(user) or h.held(user, DEFENSE_RECORD), name
        before = user.position
        take_turn(engine, attacker)
        h.script(engine, [1] * 30 if miss else [18] + [6] * 4 + [1] * 20)
        events = h.use(engine, "Extra Knuckle" if melee else "Sit Down", bearer, actor_id=attacker)
        if reaction:
            assert any(ev.event_type == "REACTION_RESOLVED" and name.lower().replace(" ", "_") in ev.source_definition_id
                       for ev in events), name
        if name in ("Skip", "Over the Blade", "Quick Knees", "Gutter Run", "Loose Seam"):
            assert user.position != before, name
        if name in ("Hot Handle", "Firing Slit", "Whistle Past", "Rattle the Rungs", "Return Breath", "Catch the Wrist"):
            assert any(ev.event_type == "DAMAGE_ROLLED" and name.lower().replace(" ", "_") in ev.source_definition_id
                       for ev in events), name
        if name == "Latch":
            assert engine._has_condition(foe, "condition:typed.restrained")
        assert not typed_executor._states(user) and not h.held(user, DEFENSE_RECORD), name


def test_attack_lessons_are_picked_before_the_roll(monkeypatch):
    from combat import needle
    ordinary = needle.ask
    choices = []

    def choose(engine, intent, checkpoint, chooser, choice_id, options, **kwargs):
        if choice_id == "choice:needle.effect_choices":
            assert not any(ev.event_type == "ATTACK_ROLLED" for ev in engine.events)
            assert all("@2" not in option for option in options)  # the sleeping copy
            chosen, = [opt for opt in options if opt.startswith(key + "@1:")]
            choices.append(chosen)
            return [chosen]
        return ordinary(engine, intent, checkpoint, chooser, choice_id, options, **kwargs)

    monkeypatch.setattr(needle, "ask", choose)
    for kind, entry in KINDS.items():
        for key in entry["lessons"]:
            if not ROWS[key].get("offered_as"):
                continue
            engine, me = bout(stock(kind))
            h.script(engine, [18] + [1] * 20)
            events = call(engine, ROWS[entry["base"]]["name"])
            assert choices.pop().startswith(key)
            assert sum(ev.event_type == "ATTACK_ROLLED" for ev in events) == 1
            foe = engine.state.actors[h.FOE]
            if ROWS[key]["name"] == "Under the Heel":
                assert foe.current_hp == 200 and engine._has_condition(foe, "condition:typed.prone")
            else:
                assert foe.current_hp == 186, key


def test_the_patient_and_the_keeper_receive_the_right_share():
    from combat.roll_modifiers import DEFENSE_RECORD

    for kind, name, who, damage, patient_hp, keeper_hp in [
        ("hearth_cricket", "Keep the Coals", h.ME, 22, 27, 27),
        ("debt_leech", "Sign for Another", h.ALLY, 25, 15, 30),
        ("red_twin", "Family Meal", h.ALLY, 5, 15, 44),
        ("mourning_match", "Next of Kin", h.ALLY, 5, 17, 42),
        ("red_twin", "Second Heartbeat", h.ALLY, 40, 5, 44),
        ("clot_beetle", "Stay With Me", h.ME, 90, 1, 1),
        ("hem_moth", "Funeral Coat", h.ME, 90, 1, 1),
    ]:
        engine, me = team(kind)
        ally = engine.state.actors[h.ALLY]
        me.current_hp, ally.current_hp = 40, 20
        h.script(engine, [1] * 25)
        h.use(engine, name, who)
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
        sources = {a.source_definition_id for a in engine.action_catalog.values() if a.display_name == name}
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
            assert foe.current_hp == 200 - {"Mind the Step": 0, "Across the Path": 8, "Bad Batch": 14,
                                            "One Too Many": 0, "Missing Step": 8}[name]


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
    h.use(engine, "United", actor_id=bearer)
    take_turn(engine, enemy)
    h.script(engine, [18] + [2] * 20)
    events = h.use(engine, "Extra Knuckle", bearer, actor_id=enemy)
    assert any(e.event_type == "DAMAGE_COMMITTED" and enemy in e.target_ids and e.actor_id == bearer for e in events)


def armed_party(kind, only=None):
    from tests.athletics_sweep_support import AXE_KIT

    sheet = stock(kind)
    sheet["equipment"] = [AXE_KIT]
    if only:
        sheet["aspects_and_talents"]["learned_talent_record_ids"] = [
            key for key in KINDS[kind]["lessons"] if ROWS[key]["name"] == only]
    other = keeper(15)
    other["gu"] = [insect("anvil_beetle", heart=True)]
    other["equipment"] = [AXE_KIT]
    other["aspects_and_talents"]["learned_talent_record_ids"] = []
    ids = [h.ME, h.ALLY, h.FOE]
    engine = h.Gate4ControllerEngine(h.ROOT, match_seed="Ally",
        typed_bundles=tuple(h.compile_character(sheet if who == h.ME else other, actor_id=who) for who in ids),
        roster_setup={"primary_actor_ids": ids, "team_by_actor": {h.ME: "a", h.ALLY: "a", h.FOE: "b"},
                      "starting_positions": {h.ME: {"x": 3, "y": 6}, h.ALLY: {"x": 3, "y": 7},
                                             h.FOE: {"x": 4, "y": 6}}})
    h.finish_direct_setup(engine)
    take_turn(engine, h.ME)
    return engine, *(engine.state.actors[who] for who in ids)


def reacted(engine, name):
    return any(e.event_type == "REACTION_RESOLVED" and name in e.source_definition_id for e in engine.events)


def test_cross_the_threshold(monkeypatch):
    from combat import typed_reactions
    h.no_saving_up(monkeypatch)
    # Decline the ordinary Opportunity Attack so the keeper can shut the door.
    monkeypatch.setattr(typed_reactions, "wants_opportunity_attack", lambda *args, **kwargs: False)
    for kind, start, end, reaction in [("thirteenth_stair", 5, 4, "count_again"),
                                       ("last_guest", 4, 6, "shut_the_door")]:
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
    assert reacted(engine, "a_fallen_hand")
    assert any(ev.event_type == "ATTACK_ROLLED" and ev.actor_id == h.ME for ev in engine.events)

    for name, nectar, hp in [("Nobody Leaves", 16, 40), ("Flowers for the Dead", 6, 43)]:
        sheet = stock("last_guest")
        sheet["aspects_and_talents"]["learned_talent_record_ids"] = [
            key for key in KINDS["last_guest"]["lessons"] if ROWS[key]["name"] == name]
        engine, me = team("last_guest", sheet)
        me.resources[POOL], me.current_hp = 12, 40
        foe = engine.state.actors[h.FOE]
        foe.current_hp = 5
        h.script(engine, [1] * 20)
        engine._commit_damage(foe, 20, "FIRE", "test:fire", h.ALLY, None, reaction_depth=0)
        assert reacted(engine, name.lower().replace(" ", "_"))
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
        h.use(engine, name, actor_id=bearer)
        take_turn(engine, enemy)
        before = foe.current_hp
        hp = []
        first, other = ("Extra Knuckle", "Sit Down") if name == "Turn the Coat" else ("Sit Down", "Extra Knuckle")
        for attack in (first, other, first, first):
            foe.action_available = True
            h.script(engine, [18] + [3] * 30)
            h.use(engine, attack, bearer, actor_id=enemy)
            hp.append(me.current_hp)
        assert hp[0] > hp[1] == hp[2]
        assert (hp[3] == hp[2]) == (name == "A Whole Day")
        # The coat prevents all 15 of the repeat and deals them back, where the attacker's own crown takes 5.
        assert before - foe.current_hp == (10 if name == "The Patch Remembers" else 0)


def test_kin_trade_places_and_split_a_blow():
    engine, me, ally, foe = armed_party("straw_heir")
    h.use(engine, "Read as Kin", h.ALLY)
    standing = me.position, ally.position
    take_turn(engine, h.FOE)
    h.script(engine, [18, 18] + [3] * 20)
    h.use(engine, "Sit Down", h.ALLY, actor_id=h.FOE)
    assert reacted(engine, "mistaken_for_the_heir") and (ally.position, me.position) == standing

    engine, me = team("straw_heir")
    ally = engine.state.actors[h.ALLY]
    h.use(engine, "Read as Kin", h.ALLY)
    me.current_hp = ally.current_hp = 50
    engine._commit_damage(ally, 40, "FIRE", "test:fire", h.FOE, None, reaction_depth=0)
    assert (ally.current_hp, me.current_hp) == (30, 35)  # Crown of Shells absorbs 5 of the keeper's 20.


def test_a_borrowed_hand_and_a_hot_axe():
    engine, me, ally, foe = armed_party("glove_snail")
    h.use(engine, "Try My Hand", h.ALLY)
    take_turn(engine, h.ALLY)
    h.script(engine, [18, 18] + [3] * 30)
    events = h.use(engine, "Fu (Short Axe) attack", h.FOE, actor_id=h.ALLY)
    roll = next(e for e in events if e.event_type == "ATTACK_ROLLED")
    assert roll.payload["modifier"] == 8 and not typed_executor._states(ally)

    engine, me, ally, foe = armed_party("tongs_crab")
    h.use(engine, "Between the Claws")
    h.script(engine, [18] + [2] * 22)
    h.use(engine, "Sit Down", h.FOE)
    heat = typed_executor.mark_condition_id("Heat", h.ME)
    assert engine._has_condition(me, heat)
    take_turn(engine, h.ME)
    h.script(engine, [18, 18] + [2] * 30)
    events = h.use(engine, "Fu (Short Axe) attack", h.FOE)
    assert any(e.event_type == "DAMAGE_COMMITTED" and "between_the_claws" in e.source_definition_id for e in events)
    assert not engine._has_condition(me, heat)


def test_feed_a_gu_carrier_count_a_wound_and_shift_a_group():
    engine, me, ally, foe = armed_party("landlords_flea")
    call(engine, "Eat from My Hand")
    take_turn(engine, h.FOE)
    assert not any(h.ME in c.target_ids for c in engine.legal_candidates())
    engine._commit_damage(foe, 6, "FIRE", "test:fire", h.ME, None, reaction_depth=0)  # the crown takes 5
    assert any(h.ME in c.target_ids and c.display_name == "Sit Down" for c in engine.legal_candidates())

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
    h.use(engine, "A Hand’s Breadth at 4,7")
    assert [a.position.y for a in (me, ally, foe)] == [3, 4, 3]


def test_steal_part_of_a_hat_and_catch_a_projectile():
    engine, me = team("hat_thief")
    foe = engine.state.actors[h.FOE]
    foe.temporary_hp = 25
    call(engine, "Off With It")
    assert (me.temporary_hp, foe.temporary_hp) == (12, 13)
    engine, bearer, attacker = duel("hat_thief", "Catch It")
    take_turn(engine, attacker)
    h.script(engine, [18] + [3] * 30)
    h.use(engine, "Sit Down", bearer, actor_id=attacker)
    assert reacted(engine, "catch_it") and engine.state.actors[bearer].temporary_hp == 9


def test_keeper_stock_excludes_later_and_recipe_only_kinds():
    from creation.gu import kinds
    special = {"Last Guest", "Straw Heir", "Tallyman Mite"}
    assert special.isdisjoint(row["name"] for row in kinds("Ancient"))
    stock = kinds("Ancient", starting=False)
    assert special <= {row["name"] for row in stock}
    for row in stock:
        if entry := KINDS.get(row["id"].split(".")[-1]):
            assert ROWS[entry["base"]]["name"] in row["line"], row["name"]


def test_inheritance_and_the_last_toast_keep_one_person_standing():
    for kind, name, shield in [("last_guest", "One Last Toast", 4), ("straw_heir", "Inheritance", 5)]:
        engine, me = team(kind)
        ally = engine.state.actors[h.ALLY]
        if kind == "straw_heir":
            h.use(engine, "Read as Kin", h.ALLY)
            h.use(engine, name, h.ME)
        else:
            h.use(engine, name, h.ALLY)
        ally.current_hp = 5
        h.script(engine, [1] * 30)
        engine._commit_damage(ally, 30, "FIRE", "test:fire", h.FOE, None, reaction_depth=0)
        assert (ally.current_hp, ally.temporary_hp) == (1, shield), name


def test_steady_stitches_wait_for_the_borrowers_own_hit():
    engine, me, ally, foe = armed_party("glove_snail")
    ally.current_hp = 15
    h.use(engine, "Steady Stitches", h.ALLY)
    assert ally.current_hp == 15
    take_turn(engine, h.ALLY)
    h.script(engine, [18] + [1] * 30)
    h.use(engine, "Fu (Short Axe) attack", h.FOE, actor_id=h.ALLY)
    assert ally.current_hp == 21
    assert not typed_executor._states(ally)


def test_the_button_of_a_call_tells_that_call_alone_with_the_dice_it_rolls():
    from combat.tabletop import engine_button_description

    for kind, lesson in (("kiln_grub", "white_heart"), ("anvil_beetle", "hang_the_bell"), ("door_spider", "carry_a_thread")):
        engine, _ = bout(stock(kind, "Ancient"))
        for source in (KINDS[kind]["base"], f"tianxia.talent.{kind}.{lesson}"):
            action = next(a for a in engine.action_catalog.values() if a.parameters.get("typed", {}).get("source") == source + "@1")
            words = engine_button_description(action.model_dump(mode="json"))
            assert not re.search(r"\*|#| / \d|first seen", words)
            assert set(re.findall(r"\b\d+d\d+", words)) == {
                f"{e['count']}d{e['sides']}" for e in tables(action.parameters["typed"]["effects"]) if "sides" in e and "count" in e}
