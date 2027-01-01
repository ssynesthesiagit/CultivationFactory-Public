"""Martial manuals: books that teach finished techniques."""
from collections import Counter

from app.api import create_app
from combat import manuals
from combat.factory_compiler import compile_character
from creation import core, sheet
from tests.test_forged_expiry import _sheet

ARMS = ("weapon.jian", "weapon.bi_shou", "weapon.gun", "weapon.qiang", "weapon.shou_fu", "weapon.gong")


def armed(talents=()):
    return {**_sheet(list(talents)), "equipment": [{"starting_kit": {"items": [{"item_id": f"tianxia.mortal.{arm}", "wielded": True} for arm in ARMS]}}]}


def fighter(keys, talents=()):
    return compile_character({**armed(talents), "manuals": [{"id": "x", "learned": keys}]}, actor_id="actor:me")


def ways(bundle):
    """The actions of each technique; one for each weapon it can be done with counts once."""
    found = {(row["parameters"]["typed"].get("source"), row["display_name"].split(":")[0]) for row in bundle["action_catalog"] if row["parameters"].get("typed")}
    return Counter(source for source, _ in found if source in manuals.techniques())


def test_every_technique_is_one_thing_to_do():
    keys = list(manuals.techniques())
    found = sum((ways(fighter(keys[at:at + 64])) for at in range(0, len(keys), 64)), Counter())
    assert {key: found[key] for key in keys if found[key] != 1} == {}


def test_a_technique_stays_as_its_manual_has_it_and_teaches_nothing_else():
    key, base, built = "manual.dark.night_that_eats", "DARK_BASE_DARKNESS", "TAL_DARK_HUNGRY_DARKNESS"

    def by(bundle, source):
        return [(row["display_name"], row["costs"], row["parameters"]["typed"]) for row in bundle["action_catalog"] if (row["parameters"].get("typed") or {}).get("source") == source]

    alone, master = fighter([key]), fighter([key], [base, built, "TAL_DARK_SNAGGING_DARKNESS"])
    assert len(by(alone, key)) == 1 and by(alone, key) == by(master, key)
    assert by(master, base) and not by(alone, base) and not by(alone, built)


def test_a_rolled_character_has_learned_from_its_manuals_and_the_first_out_of_each_of_five_cost_nothing(catalog_environment):
    rules = create_app(catalog_environment["settings"]).state.creation.rules()
    draft = core.fill(rules, {"id": "x", "level": 12, "power": "rival/boss", "choices": {}}, seed=3)
    owned, grown = draft["choices"]["manuals"], sheet.grown(rules, draft, "x")[0]
    learned = manuals.learned(grown)
    assert 3 <= len(owned) <= 18 and [row["id"] for row in grown["manuals"]] == owned
    assert len({manuals.techniques()[key]["book"] for key in learned}) >= min(manuals.ACTIVE, len(owned))
    opened = set()
    for cl in range(1, 13):
        picked = draft["choices"].get(f"study:{cl}", [])
        books = [manuals.techniques()[key]["book"] for key in picked]
        assert manuals.price(opened, books) + len(draft["choices"].get(f"training:{cl}", [])) == 5
        opened |= {*books}
    draft = core.fill(rules, {"id": "x", "level": 1, "power": "rival/boss", "choices": {}}, seed=3)
    able = {row["id"] for row in rules.menus.manuals if row["cl"] == 1 and row["id"] in core.look(rules, draft)["lists"]["manuals"]}
    first = {row["book"]: row["id"] for row in rules.menus.techniques if row["book"] in able and row["cl"] == 1}
    six = [*first][:6]
    draft["choices"].update({"manuals": six, "study:1": [first[book] for book in six]})
    said = core.look(rules, draft)
    study, training = ([slot for chapter in said["chapters"] for slot in chapter["slots"] if slot["slot"] == name][0] for name in ("study:1", "training:1"))
    assert study["picked"] == [first[book] for book in six] and training["needs"] == 4  # the sixth takes the place of an extra art
    known = {*grown["aspects_and_talents"]["learned_talent_record_ids"], *grown["aspects_and_talents"]["aspect_record_ids"]}
    assert not known & {*owned, *learned}
    assert next(row["cl"] for row in rules.menus.techniques if row["name"] == "The Court Is Laughing") == 10  # its Domain is printed for level 10, its book for level 1


def test_a_technique_does_what_its_ability_does_and_offers_the_steps_that_come_after_it():
    bundle = fighter(["manual.wax.bend_do_not_break", "manual.ash.grey_snow", "manual.the_hidden_eye.you_limp_sir", "manual.destruction.set_it_down_gently"])
    does = {row["display_name"]: row["parameters"]["typed"]["effects"] for row in bundle["action_catalog"] if row["parameters"].get("typed")}
    assert does["Grey Snow"][0]["type"] == "zone" and "Throw the Sealed Pearl" in does
    assert "part_of" not in str(does["You Limp, Sir"])
    assert "Bend, Do Not Break" in does and not {"Switch to Set Body", "Switch to Wick Body"} & does.keys()


def test_a_book_written_in_play_teaches_whoever_owns_a_copy_its_techniques_of_several_aspects():
    book = {"id": "manual.own.1", "name": "Two Lamps", "aspect": "tianxia.aspect.dark", "cl": 1, "about": "A few pages.", "techniques": [
        {"id": "manual.own.1.a", "name": "Lamp Out", "base": "DARK_BASE_DARKNESS", "with": ["TAL_DARK_HUNGRY_DARKNESS"], "says": "The light goes."},
        {"id": "manual.own.1.b", "name": "Short Breath", "aspect": "tianxia.aspect.air", "base": "AIR_BASE_WIND_LASH", "option": "Push 5 ft", "says": "You blow."}]}
    owner = {**_sheet([]), "manuals": [{"id": book["id"], "learned": ["manual.own.1.a", "manual.own.1.b"], "book": book}]}
    found = {row["display_name"] for row in compile_character(owner, actor_id="actor:me")["action_catalog"]}
    assert {"Lamp Out", "Short Breath"} <= found
    assert "Lamp Out" in manuals.contents(book["id"], owner) and manuals.techniques(owner)["manual.own.1.b"]["aspect"] == "tianxia.aspect.air"


def test_a_technique_has_the_real_words_and_numbers_of_an_ability_its_writer_does_not_own():
    written = {
        "Felling Cut": ("TAL_AXES_HEWING_STRIKE", ["tianxia.talent.axes.mountain_felling_axe_body_sovereign_incarnation"]),  # two records that refer to each other
        "Sickroom Veil": ("DISEASE_BASE_RAISE_THE_QUARANTINE_VEIL", ["tianxia.talent.disease.enlarged_quarantine_veil"]),
        "Empty the Chest": ("tianxia.talent.drain.draw_breath", []),  # its dice are those of the Aspect
        "Run Them Down": ("TAL_BRUTE_FORTRESS_LINE_BREAKER", []),  # as long as the fighter is fast
    }
    book = {"id": "manual.own.1", "name": "Four Moves", "aspect": "tianxia.aspect.axes", "cl": 12, "about": "", "techniques": [
        {"id": f"manual.own.1.{at}", "name": name, "base": base, "with": more, "says": "x",
         **({"option": "Outbreak Mode"} if name == "Sickroom Veil" else {})} for at, (name, (base, more)) in enumerate(written.items())]}
    owner = {**armed(), "manuals": [{"id": book["id"], "learned": [row["id"] for row in book["techniques"]], "book": book}]}
    owner["ability_scores_and_statistics"] = {**owner["ability_scores_and_statistics"], "speed": {"walking_ft": 45}}
    does = {row["display_name"].split(":")[0]: row["parameters"] for row in compile_character(owner, actor_id="actor:me")["action_catalog"] if book["id"] in str((row["parameters"].get("typed") or {}).get("source"))}
    assert written.keys() <= does.keys()
    assert not [name for name, row in does.items() if "part_of" in str(row) or "'$" in str(row)]
    assert does["Run Them Down"]["typed"]["area"]["size_ft"] == 45
