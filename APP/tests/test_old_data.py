"""The game's data says what its rule books print: the pinned Bible, and the bestiary for the creatures.

Every sentence in the shipped JSON is printed there, or its file and key are listed
with a reason in printed_prose_allowlist.json.

Every number typed in an ability is printed in that ability's own section, or its record is listed
with a reason in unprinted_number_allowlist.json.
"""
import json
import re
from fnmatch import fnmatch
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
BIBLE = APP / "authority/bible"
BESTIARY = APP / "creatures"
OUT_OF_SCOPE = {"tests", "fixtures", "packaging", "bible", "vendor", "story"}  # story: the campaign's own places and people
RUN = 5  # a passage counts as printed when every run of five words is
PROSE = re.compile(r"[a-z]{3} [a-z]{3}", re.I)
PARTS = re.compile(r"\n| (?:>|::|/|\||—|·) |(?<=[.!?:;)]) | (?=\()")


def words(text):
    return re.findall(r"[a-z0-9]+", text.lower().replace("’", "'").replace("'", ""))


def runs(items, size):
    return zip(*(items[start:] for start in range(size)))


def strings(value, key="*"):
    """Each string with the nearest plain field name above it."""
    if isinstance(value, str):
        yield key, value
    elif isinstance(value, dict):
        for name, item in value.items():
            yield from strings(item, name if re.fullmatch(r"[a-z_]+", name) else key)
    elif isinstance(value, list):
        for item in value:
            yield from strings(item, key)


def unprinted():
    """(file, key) -> the sentences there that no rule book prints."""
    book = words("\n".join([*(page.read_text(encoding="utf-8") for page in BIBLE.rglob("*.md")),
                            *(text for page in BESTIARY.glob("*.json") for _, text in strings(json.loads(page.read_text(encoding="utf-8"))))]))
    printed = {size: set(runs(book, size)) for size in range(1, RUN + 1)}

    def is_printed(text):
        found = words(text)
        size = min(RUN, len(found))
        return not found or all(run in printed[size] for run in runs(found, size))

    seen, result = {}, {}
    for path in APP.rglob("*.json"):
        name = path.relative_to(APP)
        if OUT_OF_SCOPE & set(name.parts) or path.name.endswith(".schema.json"):
            continue
        for key, text in strings(json.loads(path.read_text(encoding="utf-8"))):
            if text not in seen:
                seen[text] = len(text) < 25 or all(is_printed(part) for part in PARTS.split(text) if PROSE.search(part))
            if not seen[text]:
                result.setdefault((name.as_posix(), key), []).append(text)
    return result


def test_every_sentence_is_printed_or_listed_with_a_reason():
    allowed = json.loads((APP / "tests/printed_prose_allowlist.json").read_text(encoding="utf-8"))
    found, used = unprinted(), set()
    for (file, key), texts in list(found.items()):
        for number, row in enumerate(allowed):
            if key in row["keys"] and any(fnmatch(file, pattern) for pattern in row["files"]):
                used.add((number, key))
                found.pop((file, key), None)
    assert not {place: texts[:3] for place, texts in found.items()}
    assert not [(row["files"], key) for number, row in enumerate(allowed) for key in row["keys"] if (number, key) not in used]


WORD_NUMBERS = {"touch": 5, "touched": 5, "melee": 5, "reach": 5, "beside": 5, "adjacent": 5, "mile": 5280, "minute": 10, "twice": 2, "double": 2, "triple": 3, "thrice": 3}
WORD_NUMBERS |= {word: number for number, word in enumerate(
    "two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen "
    "eighteen nineteen twenty".split(), 2)}
WORD_NUMBERS |= {word: number for number, word in enumerate("third fourth fifth sixth seventh eighth ninth tenth".split(), 3)}
REALM_LEVELS = {"foundation": {5}, "core": {10}, "nascent": {15}, "immortal": {20}, "by realm": {5, 10, 15, 20}}


def typed_numbers(value, key=""):
    """(number, is it a level) for every number under value. 0 and 1 say nothing, neither do a band's last level, a path into another record
    ("part") and what a part is worth to the computer's fighters."""
    if isinstance(value, dict):
        for name, item in value.items():
            if name not in ("max_cl", "part", "worth") and (name, item) not in (("width_ft", 5), ("size_ft", 5), ("within_ft", 5), ("within_ft_of_target", 5), ("reach_ft", 5), ("max_hp_divisor", 2)):  # one square, half
                yield from typed_numbers(item, name)
    elif isinstance(value, list):
        if key.endswith("by_cl") and isinstance(value[0], int):  # [first level, last level, number, ...]
            yield from typed_numbers(value[0], "min_cl")
            value = value[2:]
        for item in value:
            yield from typed_numbers(item, key)
    elif isinstance(value, str) and (key in ("hp", "ac") or key.endswith("formula")):
        yield from ((int(number), False) for number in re.findall(r"(?<![a-z_])\d+", value) if int(number) > 1)
    elif isinstance(value, int) and abs(value) > 1:
        yield abs(value), key == "min_cl"


def unprinted_numbers():
    """record id -> the typed numbers neither its Bible section (heading to heading) prints nor one whose name or heading it names, capitals and all."""
    authority = json.loads((APP / "authority/Tianxia_Typed_Mechanics_Authority_R1.json").read_text(encoding="utf-8"))
    pages, result, texts = {}, {}, {}
    named = {"Iron Fist Dice": {12}, "Tug the Joint": {60}}  # 40_iron_fist.md:21, from Nascent Soul on; 53_puppetry.md:26, the Control Threads
    for record_id, record in authority["mechanics"].items():
        source = record.get("source") or {}
        if not source.get("path", "").startswith("authority/bible"):
            continue
        if source["path"] not in pages:
            pages[source["path"]] = (APP / source["path"]).read_text(encoding="utf-8").replace(",", "").splitlines()
        lines, first, last = pages[source["path"]], source["line"] - 1, source["end_line"]
        while first and not re.match("#{1,3} ", lines[first]):
            first -= 1
        while last < len(lines) and not re.match("#{1,3} ", lines[last]):
            last += 1
        texts[record_id] = "\n".join(lines[first:last])
        text = texts[record_id].lower()
        printed = {int(number) for number in re.findall(r"\d+", text)}
        printed |= {WORD_NUMBERS[word] for word in re.findall("[a-z]+", text) if word in WORD_NUMBERS}
        printed |= {fewer for most in re.findall("up to ([a-z]+)", text) for fewer in range(1, WORD_NUMBERS.get(most, 0))}
        for name in [record["name"].replace(",", ""), *re.findall("^####+ (.+)$", texts[record_id], re.M)]:
            if " " in name:
                named.setdefault(name, set()).update(printed)
        levels = printed.union(*(found for name, found in REALM_LEVELS.items() if re.search(rf"\b{name}\b", text)))
        typed = typed_numbers([record.get(part) for part in (
            "effects", "options", "modifier", "area", "range", "cost", "duration", "use_limit", "activation", "target")])
        missing = {number for number, is_level in typed if number not in (levels if is_level else printed)}
        if missing:
            result[record_id] = missing
    for record_id in result:
        for name, printed in named.items():
            if name in texts[record_id] and re.search(rf"{re.escape(name)}(?![a-z])", texts[record_id]):  # "Winter Store" is not "Winter Stores the Blow"
                result[record_id] -= printed
    return {record_id: sorted(missing) for record_id, missing in result.items() if missing}


def test_every_typed_number_is_printed_or_listed_with_a_reason():
    listed = json.loads(Path(__file__).with_name("unprinted_number_allowlist.json").read_text(encoding="utf-8"))
    assert unprinted_numbers() == {row["id"]: row["numbers"] for row in listed}


def level_tables(value):
    """Every table under value with rows of [first level, last level, number, ...]."""
    if isinstance(value, dict):
        for name, item in value.items():
            if name.endswith("by_cl") and isinstance(item, list) and len(item[-1]) > 2:
                yield item
            else:
                yield from level_tables(item)
    elif isinstance(value, list):
        for item in value:
            yield from level_tables(item)


def test_every_table_by_level_runs_to_the_last_level():
    """A table that ends at 20 leaves a level 21 character's power without its reach, dice or count."""
    files = [APP / "authority/Tianxia_Typed_Mechanics_Authority_R1.json", *(APP / "combat/rules").rglob("*.json")]
    tables = [table for path in files for table in level_tables(json.loads(path.read_text(encoding="utf-8")))]
    assert {last for *_, (_, last, *_) in tables if last < 40} == {9}  # Killer's Hand: a number up to level 9, dice from 10 on


def effect_kinds(value):
    """The kind of every effect row under value."""
    if isinstance(value, dict):
        yield from [value["type"]] if "type" in value else []
        for name, item in value.items():
            yield from effect_kinds(item) if name != "swap_types" else []  # damage types
    elif isinstance(value, list):
        for item in value:
            yield from effect_kinds(item)


def test_every_typed_effect_has_code_that_reads_it():
    """A kind in neither table of handlers does nothing in a fight, unless another module reads the row it stands in."""
    from combat.effect_kinds import EFFECTS
    from combat.typed_executor import BLOCKS

    # filled in when the character is built, or read by the row they stand in
    elsewhere = {"same_effects", "area_talents", "general_skill_expertise", "move_through", "summon_takes", "$gain"}
    records = json.loads((APP / "authority/Tianxia_Typed_Mechanics_Authority_R1.json").read_text(encoding="utf-8"))["mechanics"]
    kinds = set(effect_kinds([record.get("effects") or [] for record in records.values()]))
    assert kinds - BLOCKS.keys() - EFFECTS.keys() == elsewhere
