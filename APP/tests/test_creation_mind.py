"""The local AI designs a character: whatever it writes inside the shape it is given becomes a whole, legal draft."""
import json
import random
import re

import pytest

from app.api import create_app
from character_creation import feature_choices
from combat import table_advance, table_growth
from combat.factory_compiler import compile_character, equipment_list
from creation import advice, core, mind, sheet
from creation.climb import INSIGHTS
from creation.dice import Dice
from creation.forging import FIRST, LISTS
from creation.immortal import Workshop
from creation.leveling import Leveling
from creation.menus import finds, jobs
from story import models
from story.body import Bodies
from creation.rows import numbers
from creation.walk import BUDGET, POINTS, Walk


def writer(rng):
    """Stands in for the model: writes at random whatever the shape allows."""
    def ways(tokens, at):
        found = [[]]
        while at < len(tokens) and tokens[at] != ")":
            if tokens[at] == "|":
                found.append([])
                at += 1
                continue
            node, at = ways(tokens, at + 1) if tokens[at] == "(" else (tokens[at], at)
            found[-1].append(node)
            at += 1
        return found, at

    def ask(row, system, talk, heard, *, limit, shape):
        rules = dict(re.fullmatch(r"(\w+) ::= (.*)", line).groups() for line in shape.strip().split("\n"))
        plain = {"said": "A plain sentence.", "told": "A plain sentence. And one more.", "title": "Old Oar", "image": "An oar laid across the knees"}
        trees = {name: ways(re.findall(r'"(?:[^"\\]|\\.)*"|[()|]|\w+', rule), 0)[0] for name, rule in rules.items() if name not in plain}

        def write(node):
            if isinstance(node, list):
                return "".join(map(write, rng.choice(node)))
            return json.loads(node) if node[0] == '"' else plain.get(node) or write(trees[node])

        answer = write(trees["root"])
        heard(answer)
        return answer
    return ask


def careless(rng):
    """Stands in for a model that no shape holds: it greets, leaves a line out, forgets its capitals and its semicolons."""
    def ask(row, system, talk, heard, *, limit, shape):
        lines = writer(rng)(row, system, talk, lambda text: None, limit=limit, shape=shape).split("\n")
        written = ["Here you are:", *(line.replace("; ", ", ") if line.startswith("ARTS") else line.partition(" | ")[0] + " | " + line.partition(" | ")[2].lower()
                                      for line in lines if not line.startswith("WHY PATH"))]
        for end in range(1, len(written) + 1):
            heard("\n".join(written[:end]))
        return "\n".join(written)
    return ask


def test_what_the_ai_designs_is_legal_whole_and_leaves_alone_what_the_player_keeps(catalog_environment, monkeypatch):
    rules = create_app(catalog_environment["settings"]).state.creation.rules()
    qwen, deepseek = (next(row for row in models.DEFAULTS if row["id"] == name) for name in ("qwen4-tabik", "deepseek"))
    for seed, (level, power, model, hand) in enumerate([(1, "heroic", qwen, writer), (8, "rival/boss", qwen, writer), (20, "supporting", qwen, writer), (20, "heroic", deepseek, careless), (40, "heroic", qwen, writer)]):
        random.seed(seed)
        monkeypatch.setattr(models, "ask", hand(random.Random(seed)))
        draft = {"id": "x", "level": level, "power": power, "idea": "a ferryman who fights with his oar", "name": "", "title": "", "story": {}, "choices": {}, "kept": []}
        heard = []
        made = mind.imagine(rules, draft, heard.append, model)
        walk = Walk(rules, rules.menus, made)
        assert not walk.missing and not walk.dropped
        assert made["name"] and made["title"] and made["story"].keys() == {"concept", "fights", "looks", "manner", "past"}
        told = {slot: picks for event in heard for slot, picks in event["choices"].items()}
        assert told == made["choices"]  # the page has heard of every choice
        own = sheet.made(made, "forged")  # its techniques are made of the arts it chose
        smith = core.smith(rules, made)
        assert not any(map(smith.why_not, own))
        assert len({design["job"] for design in own}) == len(own) == min(Dice.forged(level), len(smith.leaning))

        made["kept"] = ["aspect", "background", "name", "concept"]
        other = mind.imagine(rules, made, heard.append, model, wish="older, and sly")
        assert not Walk(rules, rules.menus, other).missing
        assert all(other["choices"][slot] == made["choices"][slot] for slot in ("aspect", "background"))
        assert other["name"] == made["name"] and other["story"]["concept"] == made["story"]["concept"]

        person = mind.imagine(rules, made, heard.append, model, chapters=["person"])
        assert {slot for slot, picks in person["choices"].items() if picks != made["choices"][slot]} == set()

    monkeypatch.setattr(models, "ask", lambda *asked, **how: "I cannot help with that.")
    with pytest.raises(OSError):  # an answer without a single line of the design is none
        mind.imagine(rules, draft, heard.append, deepseek)


def test_what_the_ai_designs_for_a_gun_keeper_is_legal_whole_and_has_moves_of_several_gun(catalog_environment, monkeypatch):
    rules = create_app(catalog_environment["settings"]).state.creation.rules()
    qwen, deepseek = (next(row for row in models.DEFAULTS if row["id"] == name) for name in ("qwen4-tabik", "deepseek"))
    for level, model, hand in ((9, qwen, writer), (33, deepseek, careless)):
        random.seed(level)
        monkeypatch.setattr(models, "ask", hand(random.Random(level)))
        draft = {"id": "x", "level": level, "power": "supporting", "idea": "a Gun keeper who cooks", "name": "", "title": "", "story": {}, "choices": {}, "kept": []}
        heard = []
        made = mind.imagine(rules, draft, heard.append, model)
        walk = Walk(rules, rules.menus, made)
        assert not walk.missing and not walk.dropped
        assert {slot: picks for event in heard for slot, picks in event["choices"].items()} == made["choices"]
        bench = core.bench(walk)
        assert made["designs"]["joined"] and not any(map(bench.why_not, made["designs"]["joined"]))


def test_the_ideas_to_begin_from_are_new_people_whatever_the_model_writes_around_them(catalog_environment, monkeypatch):
    rules, asked = create_app(catalog_environment["settings"]).state.creation.rules(), []
    monkeypatch.setattr(models, "ask", lambda row, system, talk, **how: asked.append(talk[0]) or "Here they are:\n\n1 | A ferryman whose oar comes when he calls.\n**2.** A laundress with a knife in every sleeve\n3) A beggar, rich in bees\n4 | The hangman's shy son")
    assert mind.ideas(rules, 15, "rival/boss", {}) == ["A ferryman whose oar comes when he calls", "A laundress with a knife in every sleeve", "A beggar, rich in bees", "The hangman's shy son"]
    mind.ideas(rules, 15, "rival/boss", {})
    assert asked[0].startswith("Level 15, Nascent Soul Realm, rival or boss.\n1. ") and asked[0] != asked[1]


def test_whatever_is_put_into_a_technique_or_taken_out_shows_in_its_words(catalog_environment):
    rules = create_app(catalog_environment["settings"]).state.creation.rules()
    smith = core.smith(rules, core.fill(rules, {"id": "x", "level": 15, "power": "heroic", "choices": {"path": ["tianxia.path.qi_cultivation"]}}, seed=1))
    words = lambda design: [smith.named(smith.fitted({**design, "idea": "", "picture": ""}))[key] for key in ("idea", "picture")]
    tried = set()
    for design in smith.compose(4, random.Random(1)):
        for group in smith.groups(design):
            for row in group["rows"]:
                if group["key"] in LISTS and (row["id"], design["job"]) not in tried and not row["why_not"]:
                    tried.add((row["id"], design["job"]))
                    others = [key for key in design[group["key"]] if key != row["id"]]
                    assert words({**design, group["key"]: others if row["chosen"] else [*others, row["id"]]}) != words(design), row["name"]
    assert len(tried) > 40


def test_an_art_says_what_it_does_and_what_a_technique_gets_and_fits_more_than_a_ward(catalog_environment):
    """The one part of Killing Pounce the forge had no words for closed every form but the Ward, which takes nothing from it."""
    rules = create_app(catalog_environment["settings"]).state.creation.rules()
    smith = core.smith(rules, core.fill(rules, {"id": "x", "level": 15, "power": "heroic", "choices": {"path": ["tianxia.path.chakra"], "aspect": ["tianxia.aspect.predator"]}}, seed=1))

    def asked(art, form):
        answer = smith.answer({**FIRST, "primary": art, "form": form, "job": "finish"})
        return answer["design"]["form"], *({group["key"]: group[part] for group in answer["groups"]} for part in ("rows", "hint"))

    pounce = "tianxia.talent.predator.killing_pounce"
    form, rows, hints = asked(pounce, "ward")
    strike, card = (next(row for row in rows[key] if row["id"] == one) for key, one in (("form", "strike"), ("primary", pounce)))
    assert form == "ward" and not strike["why_not"]  # its Resistance comes from the blow, and the way out is open
    assert asked("tianxia.talent.predator.name_the_prey", "ward")[0] != "ward"  # a mark gives a Ward nothing
    assert "reduce its Speed by 10 feet" in card["line"] and "if it bears your Prey mark, it takes" in card["gives"]
    single = []
    for art in smith.fitting:  # where an art leaves no choice of form, the page says so
        _, rows, hints = asked(art, "strike")
        single.append(sum(not row["why_not"] for row in rows["form"]) == 1)
        assert bool(hints["form"]) == single[-1], art
    assert any(single) and not all(single)


def test_silver_buys_what_it_can_pay_for(catalog_environment):
    rules = create_app(catalog_environment["settings"]).state.creation.rules()
    draft = core.fill(rules, {"id": "x", "level": 1, "power": "heroic", "choices": {}}, seed=1)
    kept = {slot: picks for slot, picks in draft["choices"].items() if slot != "wielded" and not slot.startswith("kit")}
    dear = [row["id"] for row in rules.menus.goods if row["group"] == "Armour" and row["price"] > 1000]
    sword = "tianxia.mortal.weapon.jian"
    walk = Walk(rules, rules.menus, {**draft, "choices": {**kept, "kit": ["option_b"], "bought": [sword, *dear], "wielded": [sword]}})
    assert walk.choices["bought"] == [sword] and len(walk.dropped) == len(dear) > 0
    assert walk.choices["wielded"] == [sword]
    kit = sheet.starting_kit({**draft, "choices": {**walk.assumed, **walk.choices}}, "x")["resolved"]
    assert [row["name"] for row in kit["items"] if row["source"] == "purchase"] == ["Jian (Straight Sword)"]


def test_whoever_is_too_weak_for_the_weapons_of_their_aspect_still_rolls_a_treasure_weapon(catalog_environment):
    rules = create_app(catalog_environment["settings"]).state.creation.rules()
    choices = {"path": ["tianxia.path.spirit_awakening"], "aspect": ["tianxia.aspect.axes"]}
    rolled = core.fill(rules, {"id": "x", "level": 10, "power": "heroic", "choices": choices}, seed=1)["choices"]
    assert "STR:8" in rolled["scores"] and rolled["treasure_weapon"]


# Why: a grade that the purse is not told of, or the kit, would sell a fine weapon at the price of a plain one. The best one stands until the player says otherwise.
def test_the_grade_the_player_chose_sets_the_price_the_purse_and_the_kit(catalog_environment):
    rules = create_app(catalog_environment["settings"]).state.creation.rules()
    draft = core.fill(rules, {"id": "x", "level": 15, "power": "heroic", "choices": {"path": ["tianxia.path.body_refining"], "background": ["tianxia.background.clan_heir"], "wondrous": [], "consumables": []}}, seed=1)
    shop = lambda **said: Walk(rules, rules.menus, {**draft, "choices": {**draft["choices"], "treasure_weapon_material": [], "treasure_weapon_enchantments": [], **said}})
    slot = lambda walk, name: next(slot for slot in walk.chapters["gear"] if slot["slot"] == name)
    best, lower = shop(), shop(treasure_weapon_grade=["Spiritual"])
    assert slot(best, "treasure_weapon_grade")["picked"] == ["Sovereign"] and slot(best, "treasure_weapon_grade")["suggested"] and "treasure_weapon_grade" not in best.choices
    assert slot(lower, "wondrous")["line"].startswith("94,600 of") and slot(best, "wondrous")["line"].startswith("74,800 of")
    assert slot(lower, "treasure_weapon")["line"].startswith("Of Spiritual grade, it takes 200 of")


# Why: a build that cannot find who stands in the dark, or does nothing at all for one job of a fight, loses to whoever knows it. A sense counts
# only if it pinpoints or sees the hidden.
def test_an_art_is_known_by_the_jobs_it_does_and_the_dice_want_the_missing_ones(catalog_environment):
    assert jobs("FIRE_TAL_FIREBALL_ART") == ["strike", "many"] and "find" in jobs("tianxia.path.spirit_awakening.feature.spiritual_sense")
    assert finds({"sense": "tremorsense", "range_ft": 30}) and not finds([{"sense": "darkvision"}, {"sense": "see_invisible"}])
    rules = create_app(catalog_environment["settings"]).state.creation.rules()
    assert set(Dice.lacks(Walk(rules, rules.menus, {"id": "x", "level": 1, "power": "heroic", "choices": {}}))) >= {"many", "find"}


def test_a_rolled_fighter_leaves_at_home_what_it_cannot_carry(catalog_environment):
    state = create_app(catalog_environment["settings"]).state
    rules, table = state.creation.rules(), state.agent_seats.table
    news = "tianxia.treasure.consumable.146.news_sheet_dated_tomorrow"  # counted in sheets; its unit is no filler text
    choices = {"path": ["tianxia.path.body_refining"], "aspect": ["tianxia.aspect.scoundrel"], "training:1": ["tianxia.aspect.fire"], "consumables": [news],
               "scores": ["STR:8", "DEX:15", "CON:14", "INT:8", "WIS:14", "CHA:12"], "treasure_armor": ["tianxia.mortal.armor.mountain_pattern_half_armor"]}  # too weak for both its armours
    draft = core.fill(rules, {"id": "x", "level": 8, "power": "heroic", "choices": choices}, seed=2)
    assert all(draft["choices"][slot][:len(picks)] == picks for slot, picks in choices.items())
    made = state.creation.make(draft)
    carried = equipment_list(table.combat._factory_owner_sheet(made))
    home = table.buttons.get(made)["left_behind"]
    assert carried["over"] and any(".armor." in key for key in home) and not table.sheet(made)["carrying"]["over"]
    assert all(row["key"] not in home for row in carried["items"] if row["worn"] or ".weapon." in row["item_id"])


def test_the_dice_choose_listed_chapters_anew_and_leave_what_the_player_keeps(catalog_environment):
    rules = create_app(catalog_environment["settings"]).state.creation.rules()
    first = core.fill(rules, {"id": "x", "level": 1, "power": "heroic", "choices": {}, "kept": ["path"]}, seed=1)
    assert core.fill(rules, first, seed=2) == first
    again = core.fill(rules, first, ["path", "dao", "origin", "body", "arts", "gear", "person"], seed=2)
    assert again["choices"]["path"] == first["choices"]["path"] and again["name"] != first["name"]
    assert again["choices"]["aspect"] != first["choices"]["aspect"] and not Walk(rules, rules.menus, again).missing
    gear = core.fill(rules, first, ["gear"], seed=3)
    # The arts of the first Aspect do not hold it when only the Dao is rolled; one the player keeps does.
    assert {tuple(core.fill(rules, first, ["dao"], seed=seed)["choices"]["aspect"]) for seed in range(6)} != {tuple(first["choices"]["aspect"])}
    kept = {**first, "kept": ["aspect_talent"]}
    assert all(core.fill(rules, kept, ["dao"], seed=seed)["choices"]["aspect_talent"] == first["choices"]["aspect_talent"] for seed in range(6))
    assert gear["name"] == first["name"] and gear["choices"]["aspect"] == first["choices"]["aspect"]
    news = ["tianxia.treasure.consumable.146.news_sheet_dated_tomorrow"]  # dearer than a tenth of what an orphan owns
    poor = {"id": "x", "level": 8, "power": "heroic", "choices": {"path": ["tianxia.path.spirit_awakening"], "background": ["tianxia.background.abandoned_orphan"], "consumables": news}, "kept": ["path", "background", "consumables"]}
    orphan = core.fill(rules, poor, seed=4)
    assert orphan["choices"]["consumables"] == news and orphan["choices"]["wondrous"] and not Walk(rules, rules.menus, orphan).dropped
    # Points that are left keep the scores open, and the dice spend them on top of what the player chose.
    chosen = {"STR": 10, "DEX": 12, "CON": 13, "INT": 8, "WIS": 14, "CHA": 8}
    sparing = {**first, "choices": {**first["choices"], "scores": [f"{name}:{score}" for name, score in chosen.items()]}}
    spent = numbers(core.fill(rules, sparing, seed=6)["choices"]["scores"])
    assert "scores" in Walk(rules, rules.menus, sparing).missing
    assert sum(POINTS[score] for score in spent.values()) == BUDGET and all(spent[name] >= score for name, score in chosen.items())
    # A chapter the player has finished stays as it is: Create buys nothing into it.
    bare = {**orphan, "choices": {slot: picks for slot, picks in orphan["choices"].items() if slot != "wondrous"}}
    assert {slot: set(picks) for slot, picks in core.fill(rules, bare, seed=5)["choices"].items() if picks} == {slot: set(picks) for slot, picks in bare["choices"].items() if picks}


def test_a_finished_character_climbs_levels_with_a_second_path_and_comes_back_down(catalog_environment, monkeypatch):
    state = create_app(catalog_environment["settings"]).state
    qi, body = "tianxia.path.qi_cultivation", "tianxia.path.body_refining"
    rules, table, leveling = state.creation.rules(), state.agent_seats.table, Leveling(state.creation)
    yao = {"people": "Yao", "core": "flame.mend"}
    made = state.creation.make(core.fill(rules, {"id": "x", "level": 4, "power": "heroic", "choices": {"path": [qi], **{slot: [pick] for slot, pick in yao.items()}}}, seed=3))
    kept = table.buttons.get(made)
    owed = kept["advancement"]["feature_picks"].popitem()[0]  # an older choice still open: answered on the way, open again after the undo
    table.buttons._path(made).write_text(json.dumps(kept), encoding="utf-8")
    stood, record = leveling.stand(made)["sheet"], table.buttons.get(made).get("advancement")
    assert stood["being"] == yao and stood["identity"]["species"] == "Yao"
    asked = leveling.look(made, 5, {"second_path": [body]})
    assert not any("key:" in step["slot"] for step in leveling.look(made, 5, {})["steps"])
    assert "rise:8" in leveling.look(made, 8, {"rise:8": ["CON:1"]})["missing"]  # one +1 waits for its second
    # The model may pick only what the screen offers; while it works for somebody else the rules of thumb answer.
    step = next(step for step in asked["steps"] if step["slot"] == "talent:5")
    monkeypatch.setattr(advice, "state", lambda model: "ready")
    monkeypatch.setattr(advice.models, "ask", writer(random.Random(1)))
    told = leveling.suggest(made, 5, asked["choices"], "talent:5")
    assert set(told["picks"]) <= {option["id"] for option in step["options"]} and told["why"]
    # A changed technique is said anew; without the AI the page keeps the words of the rules.
    changed = {"name": "Old Oar", "made_of": ["Strike"], "own": {"idea": "A blow laced with fog.", "picture": "Fog follows."}, "lines": ["It hurts."]}, {"idea": "It held.", "picture": "A rope."}
    assert advice.said_anew(*changed, state.creation.writer()) == {"idea": "A plain sentence.", "picture": "A plain sentence. And one more."}
    monkeypatch.setattr(advice, "state", lambda model: "busy")
    assert not advice.said_anew(*changed, state.creation.writer())
    assert leveling.suggest(made, 5, asked["choices"], "talent:5") == {"picks": step["best"], "why": "", "ai": "busy"}

    whole = leveling.look(made, 6, asked["choices"], fill=True)
    technique, = whole["designs"]["forged"]  # one Forged Technique belongs to its new Realm, made as in creation
    assert not whole["missing"] and not whole["dropped"] and leveling.look(made)["choices"] == whole["choices"]  # the draft is kept
    monkeypatch.setattr(advice, "state", lambda model: "ready")
    told = leveling.suggest(made, 6, whole["choices"], "forged", whole["designs"])
    another, = told["designs"]
    assert another["primary"] != technique["primary"] and told["why"] == another["idea"]
    assert not leveling.look(made, 6, whole["choices"], {"forged": [technique, another]})["dropped"]
    leveling.rise(made, 6, whole["choices"], whole["designs"])
    assert owed in table.buttons.get(made)["advancement"]["feature_picks"]
    grown = leveling.stand(made)["sheet"]
    assert [row["name"] for row in grown["forged_techniques"]] == [technique["name"]]
    # The new Path begins at 1 with a pool of its own, whatever level the character has, and comes up by itself. Its features go
    # by its own level, and nothing that comes with the character's level is given twice.
    bodies = lambda sheet: {key for key in sheet["path_and_subpath"]["path_feature_record_ids"] if key.startswith(f"{body}.feature.")}
    stamina = lambda sheet: next(row["maximum"] for row in compile_character(sheet, actor_id=made)["actor_template"]["resources"] if row["resource_id"] == "resource:core.stamina")
    strength = max(table_advance.current_scores(grown)[whole["choices"][f"key:{body}"][0]] // 2 - 5, 0)
    assert grown["identity"]["path_levels"] == {qi: 6, body: 1} and stamina(grown) == strength > 0
    school = leveling.walk(made, 6, {f"raise:{body}": ["5"]}, quiet=True).rules.menus.subpaths(body)[0]["id"]
    leveling.rise(made, 6, {f"raise:{body}": ["5"], f"subpath:{body}": [school]})
    higher = leveling.stand(made)["sheet"]
    assert higher["identity"]["path_levels"] == {qi: 6, body: 5} and stamina(higher) == 5 * strength and table_advance.known(higher)["cl"] == 6
    assert bodies(grown) < bodies(higher) and school in higher["path_and_subpath"]["subpath_record_ids"]
    same = lambda sheet: (table_advance.known(sheet)["talents"], table_advance.current_scores(sheet), sheet["ability_scores_and_statistics"]["hit_points"]["maximum"])
    assert same(grown) == same(higher)
    table.change_core(made, "")  # the Core shattered: no level brings it back, and none is in the way of an undo
    table.undo_level(made)
    assert leveling.stand(made)["sheet"]["being"] == {**yao, "core": ""}
    table.change_core(made, yao["core"])
    assert table.sheet(made)["summary"]["path_summary"] == "Qi Cultivation 6 + Body Refining 1"
    assert set(whole["choices"]["talent:6"]) <= set(grown["aspects_and_talents"]["learned_talent_record_ids"])
    table.undo_level(made)
    table.undo_level(made)
    assert leveling.stand(made)["sheet"] == stood and table.buttons.get(made)["advancement"]["talents"] == record["talents"]

    # A second Path may also begin without a new level. Of two Paths at the top one may stay where it is, but not both.
    leveling.rise(made, 4, {"second_path": [body]})
    leveling.rise(made, 4, {f"raise:{body}": ["4"], f"subpath:{body}": [school]})
    leveling.rise(made, 6, {f"raise:{qi}": ["4"], f"raise:{body}": ["4"]})
    assert leveling.stand(made)["sheet"]["identity"]["path_levels"] == {qi: 4, body: 6}
    for _ in range(4):
        table.undo_level(made)
    assert leveling.stand(made)["sheet"] == stood

    # In the Story somebody grows by the same walk, but makes no technique of their own on the way.
    foe = {"id": 7, "name": "Shen", "data": {"project": made, "dao": "Way of Fire", "path": "Qi Cultivation"}}
    assert Bodies(state, table).foe(foe, 6)["project"] == made
    fought = leveling.stand(made)["sheet"]
    assert table_advance.known(fought)["cl"] == 6 and not table_advance.known(fought)["forged"]
    table.undo_level(made)
    table.undo_level(made)

    # In the Story a level offers only what the journal has open: an art of an Aspect that is not theirs is learned without the Aspect.
    menus, tale, known = rules.menus, Leveling(state.creation, story=True), table_advance.known(leveling.stand(made)["sheet"])["aspects"]
    aspect, art = next((row["id"], key) for row in menus.aspects if row["id"] not in known for key in menus.talents_of[row["id"]] if menus.talents[key]["open"] and menus.talents[key]["minimum"] == 1)
    offered = lambda: {aspect, art} & {option["id"] for step in tale.look(made, 5, {})["steps"] for option in step["options"]}
    assert not offered()
    leveling.ways.write(made, aspect, "heard")
    leveling.ways.write(made, art, "seen", "Shen")
    assert offered() == {art}
    tale.rise(made, 5, tale.look(made, 5, {"training:5": [art]}, fill=True)["choices"])
    learned = leveling.stand(made)["sheet"]["aspects_and_talents"]
    assert art in learned["learned_talent_record_ids"] and aspect not in learned["aspect_record_ids"]
    table.undo_level(made)

    # When the Aspects they know have no art left, the level's own art waits; it is owed as soon as another Aspect has one for them.
    water = "tianxia.aspect.water"  # eleven arts below level 10, including two learned through training
    before = next(row for one in menus.backgrounds for row in menus.routes(one["id"]) if row["canonical_aspect_id"] == water)
    chosen = {"path": ["tianxia.path.spirit_awakening"], "aspect": [water], "background_talent": [before["background_talent_choice_id"]], **{f"training:{cl}": [] for cl in range(1, 8)}}
    chosen["training:5"] = ["tianxia.talent.water.the_pool_counts_feet"]
    chosen["training:6"] = ["tianxia.talent.water.the_wave_comes_home"]
    few = state.creation.make(core.fill(rules, {"id": "few", "level": 7, "power": "heroic", "choices": chosen}, seed=3))
    leveling.rise(few, 8, leveling.look(few, 8, {"training:8": []}, fill=True)["choices"])
    assert leveling.stand(few)["saved"]["levels"][-1]["waiting"] == 1
    leveling.ways.write(few, "tianxia.aspect.sword", "taught", "Shen")
    owing, = (step for step in leveling.look(few, 9, {"training:9": ["tianxia.aspect.sword"]})["steps"] if step["slot"] == "talent:9")
    assert owing["needs"] == 2

    high = leveling.look(made, 16, {}, fill=True)  # each level from 15 on brings an Immortal Art, which may be raised from a technique of the same levels
    first, second = high["designs"]["immortal"]
    assert not high["missing"] and not high["dropped"] and first["source"] != second["source"]
    told = leveling.suggest(made, 16, high["choices"], "immortal", {**high["designs"], "immortal": [first]})
    raised, = told["designs"]
    assert told["why"] == raised["idea"] and raised["source"] != first["source"]
    leveling.rise(made, 16, high["choices"], {**high["designs"], "immortal": [first, raised]})
    assert [art["name"] for art in leveling.stand(made)["sheet"]["immortal_arts"]] == [first["name"], raised["name"]]
    many = Workshop(leveling.stand(made)["sheet"]).compose(26, random.Random(3))  # as many as level 40 has room for, each something new
    assert len({(art["source"], art["dao"]) for art in many}) == 26
    table.undo_level(made)  # it goes with its level
    assert [art["name"] for art in leveling.stand(made)["sheet"]["immortal_arts"]] == [first["name"]]


def test_a_version_of_an_aspect_closes_what_it_gives_up_and_brings_its_gift(catalog_environment):
    """Otherwise the player pays for a version and keeps what it should cost, or never gets the talent it promises."""
    state = create_app(catalog_environment["settings"]).state
    rules, table = state.creation.rules(), state.agent_seats.table
    version, home = "version.athletics.pure_physical_discipline", "tianxia.aspect.athletics"
    plain = core.fill(rules, {"id": "x", "level": 3, "power": "supporting", "choices": {"path": ["tianxia.path.body_refining"], "aspect": [home]}}, seed=3)
    assert "versions" not in plain["choices"]  # nobody gives something up unasked
    chosen = {**plain, "choices": {**plain["choices"], "versions": [version]}}
    draft = core.fill(rules, chosen, seed=3)
    gift, = (slot for slot in draft["choices"] if slot.startswith("gift:"))
    project = state.creation.make(draft)
    have = table_advance.known(table.combat._factory_owner_sheet(project))["talents"]
    assert version in have and draft["choices"][gift][0] in have
    offered = {row["id"]: row for row in table.advancement(project)["talents"]}
    closed, = (row for key, row in offered.items() if "flash_step" in key and row["aspect_id"] == home)
    others = [row for key, row in offered.items() if key.startswith("version.athletics.")]
    assert "closed by Pure Physical Discipline" in closed["reasons"] and not any(row["legal"] for row in others)


def test_only_the_picked_package_comes_along_and_who_never_picked_is_asked(catalog_environment):
    """Otherwise a tamer who wanted beasts rides into the fight with the other package for free, or is never asked at all."""
    state = create_app(catalog_environment["settings"]).state
    rules, pick = state.creation.rules(), "pick:BEASTMASTERY_BASE_RIDER_PACKAGE"
    chosen = {"path": ["tianxia.path.body_refining"], "aspect": ["tianxia.aspect.beastmastery"], pick: ["BEASTMASTERY_BASE_TAMER_PACKAGE"], "training:1": []}  # no more arts: one of them brings the other package
    project = state.creation.make(core.fill(rules, {"id": "x", "level": 1, "power": "heroic", "choices": chosen}, seed=3))
    sheet = state.agent_seats.table.combat._factory_owner_sheet(project)
    rides = lambda: "BEASTMASTERY_BASE_RIDER_PACKAGE#skillful_riding" in json.dumps(compile_character(sheet, actor_id=project)["typed_passives"])
    assert "BEASTMASTERY_BASE_TAMER_PACKAGE" in table_advance.known(sheet)["talents"] and not rides() and not feature_choices.acquisition_menu(sheet)
    del sheet["aspects_and_talents"]["beastmastery_packages"]
    asked, = feature_choices.acquisition_menu(sheet)
    assert rides()
    assert [option["name"] for option in asked["options"]] == ["Rider", "Tamer"]
    # A Formation pattern is picked by its own name, which is not the name of its record.
    parts = [f"FORMATIONS_BASE_{name}" for name in ("LOCKING_GATE", "SET_ARRAY", "VEILED_ROAD", "PAPER_WALL")]
    assert feature_choices.picked_components({"aspect_record_ids": ["tianxia.aspect.formations"], "formation_patterns": ["veiled_road", "paper_wall"],
                                              "automatic_aspect_component_record_ids": parts}) == parts[1:]
    # The Story asks it too, and offers no art that needs the form somebody cannot have.
    ways = Bodies(state, state.agent_seats.table).offer("Abandoned Orphan", ["Way of Beastmastery", "Way of the Sword"])["ways"]
    assert {form["name"] for asks in ways["Way of Beastmastery"]["Body Refining"]["firsts"].values() for form in asks} == {"Rider", "Tamer"}
    assert [path for path, row in ways["Way of the Sword"].items() if "TAL_SWORD_DUAL_PRACTICE" in row["arts"]] == ["Qi Cultivation", "Spirit Awakening"]


def test_a_way_begins_with_what_its_page_names(catalog_environment):
    """Otherwise a player starts with Harmonic and no other Aspect to blend, or with a talent of a Package they do not have."""
    rules, pick = create_app(catalog_environment["settings"]).state.creation.rules(), "pick:TAL_QIWEAVING_UNWEAVE_PATTERN"
    weaver = lambda **more: Walk(rules, rules.menus, {"level": 1, "power": "heroic", "choices": {"path": ["tianxia.path.qi_cultivation"], "aspect": ["tianxia.aspect.qiweaving"], **more}})
    assert [row["why"] for row in weaver(**{pick: ["QIWEAVING_BASE_HARMONIC_PACKAGE"]}).dropped] == ["Needs 2 other Aspects."]
    bond, field = ["TAL_QIWEAVING_QI_BOND"], [feature_choices.begins("TAL_QIWEAVING_TURBULENT_FIELD")[0]]
    assert weaver(**{pick: bond, "aspect_talent": field}).dropped and not weaver(**{pick: bond, "aspect_talent": ["TAL_QIWEAVING_READ_CURRENT"]}).dropped
    assert weaver(aspect_talent=field).taught["qiweaving_packages"] == ["TAL_QIWEAVING_TURBULENT_FIELD"]


def test_a_way_trains_and_teaches_something_else_to_the_trained(catalog_environment):
    """Otherwise somebody of the Hidden Eye sneaks untrained, or a smith's child gets from Blacksmith what it had before."""
    state = create_app(catalog_environment["settings"]).state
    rules, routes = state.creation.rules(), state.creation.rules().menus.routes
    smith = next(row["background_talent_choice_id"] for row in routes("tianxia.background.executioner_s_child"))  # brings Smith's Tools
    made = lambda **choices: state.agent_seats.table.combat._factory_owner_sheet(state.creation.make(core.fill(rules, {"id": "x", "level": 1, "power": "heroic", "choices": {
        "path": ["tianxia.path.qi_cultivation"], **choices}}, seed=3)))
    hidden = made(aspect=["tianxia.aspect.the_hidden_eye"])
    stealth, = (row for row in hidden["ability_scores_and_statistics"]["skills"] if row["skill"] == "Stealth")
    assert stealth["proficiency"] == "proficient"
    forge = made(aspect=["tianxia.aspect.blacksmith"], background=["tianxia.background.executioner_s_child"], background_talent=[smith], **{"pick:tianxia.aspect.blacksmith.training": ["mason_s_tools"]})
    assert {"Smith's Tools", "Mason's Tools"} <= set(table_growth.training(forge))


def test_who_was_never_asked_what_a_way_trains_is_asked_at_the_next_level(catalog_environment):
    """Otherwise a character from before never gets the training that its Way promises."""
    state = create_app(catalog_environment["settings"]).state
    rules, leveling, pick = state.creation.rules(), Leveling(state.creation), "tianxia.aspect.air.training"
    project = state.creation.make(core.fill(rules, {"id": "x", "level": 2, "power": "heroic", "choices": {"path": ["tianxia.path.qi_cultivation"], "aspect": ["tianxia.aspect.air"]}}, seed=3))
    saved = leveling.stand(project)["saved"]
    state.agent_seats.table.buttons.save_advancement(project, {**saved, "feature_choices": [row for row in saved["feature_choices"] if row["feature_id"] != pick]})
    asked, = (step for step in leveling.look(project, 3, {})["steps"] if step["slot"] == f"pick:{pick}")
    leveling.rise(project, 3, {f"pick:{pick}": [asked["options"][0]["id"]]})
    sheet = leveling.stand(project)["sheet"]
    assert asked["options"][0]["name"] in table_growth.training(sheet) and not feature_choices.acquisition_menu(sheet)


def test_an_art_that_holds_several_names_them_all(catalog_environment):
    """Otherwise nobody finds Greater Darkness: it is printed under "Darkness Augments & Utility"."""
    said = {row["id"]: row["line"] for row in create_app(catalog_environment["settings"]).state.creation.rules().menus.talent_options}
    assert "Greater Darkness; Obfuscation" in said["tianxia.talent.dark.darkness_augments_utility"]
    assert said["tianxia.talent.dark.eternal_darkness_shadow_walker"].startswith("Eternal Darkness")


def test_every_path_opens_its_own_chapter(catalog_environment):
    """Otherwise the card of a Path shows nothing but its name."""
    menus = create_app(catalog_environment["settings"]).state.creation.rules().menus
    assert menus.paths and all("**Key Ability**" in menus.text(row["id"])["text"] for row in menus.paths)


def test_the_table_offers_what_is_hard_to_come_by_and_the_story_only_what_was_found(catalog_environment):
    """Otherwise a restricted Aspect is missing from the character maker, or the Story gives it away."""
    creation = create_app(catalog_environment["settings"]).state.creation
    rules, table, tale = creation.rules(), Leveling(creation), Leveling(creation, story=True)
    ways = {"tianxia.aspect." + name for name in ("vitality", "predator", "phasing", "chakra_imbuement", "drain")}
    chakra = {"id": "x", "level": 3, "power": "heroic", "choices": {"path": ["tianxia.path.chakra"]}}
    offered = core.look(rules, core.fill(rules, chakra, seed=42))["lists"]["aspects"]
    assert all("cl" in offered[way] or offered[way]["why_not"] == "Already known." for way in ways)
    drain, predator = "tianxia.aspect.drain", "tianxia.aspect.predator"
    asked = {**chakra, "choices": {**chakra["choices"], "aspect": [drain], "training:3": [predator]}}
    filled = core.fill(rules, asked, seed=42)
    assert filled["choices"]["aspect"] == [drain] and predator in filled["choices"]["training:3"]
    made = creation.make(filled)
    way = "tianxia.aspect.vitality"

    def options(leveling):
        return {option["id"] for step in leveling.look(made, 4, {})["steps"] for option in step["options"]}

    found, inn = options(tale), options(table)
    assert way in inn and way not in found and len([key for key in inn if key in rules.menus.insights]) > INSIGHTS
    tale.ways.write(made, way, "taught")
    assert way in options(tale)
    secret = next(key for key, row in rules.menus.talents.items() if not row["open"] and row["minimum"] == 5 and row["aspect"] == "tianxia.aspect.equipment")
    smith = {"id": "x", "level": 5, "power": "heroic", "choices": {"path": ["tianxia.path.body_refining"], "aspect": ["tianxia.aspect.equipment"]}}
    assert Walk(rules, rules.menus, smith).look()["lists"]["talents"][secret]["cl"] == 5
    rolled = Walk(rules, rules.menus, smith, Dice(1))
    rolled.have["talents"].discard(secret)
    assert "secret inheritance" in rolled.why_talent(secret)  # the dice hand out no treasure of a sect


def test_the_story_rolls_an_elders_arts_and_gear_once_and_the_gear_can_be_taken(catalog_environment, tmp_path, monkeypatch):
    from story import body, forming, mortal
    from story.world import World
    state = create_app(catalog_environment["settings"]).state
    bodies, world = Bodies(state, state.agent_seats.table), World(tmp_path)
    monkeypatch.setattr(mortal, "chance", random.Random(18))
    monkeypatch.setattr(body, "Dice", lambda: Dice(36))
    with world.saving():
        world.set("clock", 0)
        elder = world.thing(world.add("person", "Ru", "A sect elder", region="empire", data={"level": 9, "dao": "Way of Fire", "path": "Qi Cultivation", "background": mortal.backgrounds()[0]["name"]}))
    bodies.outfit(world, elder)
    draft = elder["data"]["draft"]
    assert draft["power"] == "rival/boss" and len(draft["choices"]["training:1"]) == 5
    items = lambda: world.things("kind='item' AND holder=?", elder["id"])
    worn = items()
    assert {"weapon", "armour"} <= {row["data"]["treasure"]["kind"] for row in worn}
    elder["data"].update(bodies.foe(elder, 9))
    project = elder["data"]["project"]
    bodies.bears(elder, worn)
    assert bodies.of(elder)["foundation"]["grade"] not in (*forming.GREAT, "Forbidden")
    assert len(bodies.owned.items(project)) == len(worn)
    with world.saving():
        for item in worn:
            world.change(item["id"], holder=None)
    bodies.bears(elder, items())
    bodies.outfit(world, elder)
    assert not items() and not bodies.owned.items(project)
    assert not any(row.get("treasure") for row in equipment_list(bodies._sheet(project))["items"])
    world.db.close()


def test_strength_phase_waits_for_the_furnace_wheel(catalog_environment):
    rules = create_app(catalog_environment["settings"]).state.creation.rules()
    choices = {"path": ["tianxia.path.chakra"], "aspect": ["tianxia.aspect.phasing"],
               "pick:tianxia.path.chakra.feature.primary_wheel": ["water"]}
    for wheel, legal in (("root", False), ("furnace", True)):
        choices["pick:tianxia.path.chakra.feature.open_wheel_2"] = [wheel]
        walk = Walk(rules, rules.menus, {"level": 5, "choices": choices, "power": "heroic"})
        assert (walk.why_talent("tianxia.talent.phasing.strength_phase") is None) == legal
