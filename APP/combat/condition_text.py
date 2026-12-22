"""What each condition does, for the table's hover.

The mechanics are read from the rules the engine applies (combat/rules/typed_conditions.json: attack modes, speed 0, no
actions or reactions, saving-throw modes), so the text says what the fight will actually do; a short reading of the
condition (2024 rules, or the Tianxia talent that makes it) adds what the engine leaves to the GM.

The same two sources answer for every surface that has to show a condition without asking the API:
zone_readings() builds the lasting-area reader's copy from this module, so the sheet hover and the
area reader cannot drift apart (a second hand-written dictionary is what let them).
"""

from __future__ import annotations

import re
import functools
from pathlib import Path
from typing import Any

from non_aspect_authority.subpath_excerpts import bible_line_span, bible_section

from .typed_executor import rules
from .display_text import (ends_sentence, keep_owner_words_in_note, one_paragraph, reading as _player_reading,
                           rule_after_a_citation,
                           source_reading as _source_reading)

_BIBLE = Path(__file__).resolve().parents[1] / "authority/bible"
_ASPECTS, _TRADITIONS = "02_aspects_of_the_dao", "03_paths_and_subpaths/03_spirit_awakening_traditions"

# Where the Bible prints a condition's own entry: {condition key: (book, how the printed line starts)}.
PRINTED = {
    "battered": (f"{_ASPECTS}/09_berserker", "- **Batter:**"),
    "bitter_edge": (f"{_ASPECTS}/36_ice", "- **Bitter Edge "),
    "bound": (f"{_ASPECTS}/13_chains", "- **Bound:**"),
    "buried": (f"{_ASPECTS}/58_sand", "- **Buried:**"),
    "captivated": (f"{_ASPECTS}/08_beauty", "- **Captivated:**"),
    "choke_hold": (f"{_ASPECTS}/83_wrestling", "- **Choke Hold:**"),
    "confession_crack": (_TRADITIONS, "While cracked:"),
    "creeping_lethargy": (f"{_ASPECTS}/15_dark", "- **Creeping Lethargy "),
    "diamond_rime": (f"{_ASPECTS}/36_ice", "- **Diamond Rime Body "),
    "dizzying_combination": (f"{_ASPECTS}/21_dual_wielding", "- **Dizzying Combination:**"),
    "drowsy": (f"{_ASPECTS}/19_dreams", "- **Drowsy:**"),
    "far_sided": (_TRADITIONS, "While Far-Sided:"),
    "flustered": (f"{_ASPECTS}/41_jester", "- **Flustered:**"),
    "heat_pressure": (f"{_ASPECTS}/45_magma", "- **Heat Pressure:**"),
    "hollowed": (f"{_ASPECTS}/77_void", "- **Hollowed:**"),
    "kindled": (f"{_ASPECTS}/25_fire", "- **Kindled:**"),
    "meat_shield": (f"{_ASPECTS}/07_beastmastery", "- **Meat Shield "),
    "perfect_witness": (_TRADITIONS, "While under Perfect Witness"),
    "sickened": (f"{_ASPECTS}/18_disease", "- **Sickened:**"),
    "smothered": (f"{_ASPECTS}/03_ash", "- **Smothered:**"),
    "starpath_step": (f"{_ASPECTS}/70_stars", "- **Starpath Step "),
}


def _printed_readings() -> dict[str, str]:
    """{condition key: its printed text}: the shared conditions table, then each entry in PRINTED."""
    shared = bible_section(f"{_ASPECTS}/00_how_aspects_work.md", "Shared Combat Conditions & Terrain Hazards")
    readings = {}
    for names, text in re.findall(r"^\| \*\*(.+?)\*\* \| (.+) \|$", shared.text, re.M):
        if "Terrain" not in names:
            readings[names.split(" / ")[-1].lower()] = text
    for key, (book, start) in PRINTED.items():
        lines = (_BIBLE / f"{book}.md").read_text(encoding="utf-8").splitlines()
        first = last = next(no for no, line in enumerate(lines) if line.startswith(start))
        # The list printed under the entry belongs to it.
        bullet = "  - " if start.startswith("- ") else "- "
        while lines[last + 1].startswith(bullet) or (not lines[last + 1] and lines[last + 2].startswith(bullet)):
            last += 1
        text = bible_line_span(f"{book}.md", first + 1, last + 1).text
        readings[key] = re.sub(r"^- \*\*.+?:?\*\*:?\s*", "", text)
    return readings


READING: dict[str, str] = _printed_readings()


def mechanics(rule: dict[str, Any]) -> list[str]:
    """The engine's rule for a condition, in words."""
    lines: list[str] = []
    mode = {"ADVANTAGE": "Advantage", "DISADVANTAGE": "Disadvantage"}
    if rule.get("no_actions"):
        lines.append("It can't take actions")
    if rule.get("critical_hit_within_ft"):
        lines.append(f"A hit by an attacker within {rule['critical_hit_within_ft']} feet is a critical hit")
    if rule.get("no_reactions"):
        lines.append("It can't take Reactions")
    if rule.get("speed_zero"):
        lines.append("Its Speed is 0")
    if rule.get("attacks_have") in mode:
        qualifier = ' while it can see the source of its fear' if rule.get('roll_modes_require_source_visible') else ''
        lines.append(f"Its attack rolls have {mode[rule['attacks_have']]}{qualifier}")
    if rule.get("attacks_others_have") in mode:
        lines.append(f"Its attacks against anyone but its grappler have {mode[rule['attacks_others_have']]}")
    if rule.get("attacked_with") in mode:
        lines.append(f"Attack rolls against it have {mode[rule['attacked_with']]}")
    if rule.get("attacked_with_if_attacker_visible") in mode:
        lines.append(f"Attack rolls against it have {mode[rule['attacked_with_if_attacker_visible']]} if it can see the attacker")
    if rule.get("disabled_if_incapacitated_or_speed_zero"):
        lines.append("These benefits are lost if it is Incapacitated or its Speed is 0")
    if rule.get("attacked_within_5ft") in mode:
        lines.append(f"Attacks against it from within 5 feet have {mode[rule['attacked_within_5ft']]}")
    if rule.get("attacked_beyond_5ft") in mode:
        lines.append(f"Attacks against it from farther away have {mode[rule['attacked_beyond_5ft']]}")
    saves = rule.get("save_mode") or {}
    fails = [ability for ability, how in saves.items() if how == "AUTO_FAIL"]
    if fails:
        lines.append(f"It automatically fails {' and '.join(_ability(ability) for ability in fails)} saving throws")
    for ability, how in saves.items():
        if how in mode:
            lines.append(f"{mode[how]} on {_ability(ability)} saving throws")
    if rule.get("cant_hear"):
        lines.append("It can't hear: effects that need hearing don't reach it")
    if rule.get("ends_on_stand_up"):
        lines.append("Standing up ends it and costs half its Speed (round down); it can't stand with Speed 0")
    if rule.get("damage_resistances") == ["ALL"]:
        lines.append("It takes half damage from every damage type")
    elif kinds := [str(kind).title() for kind in (rule.get("damage_resistances") or ())]:
        # A condition that names its resisted kinds, as data rather than as prose (the damage_defenses reader is
        # combat/ext/standard_conditions.condition_defenses): say which, so the pill tells the player what it does.
        lines.append("It takes half damage from " + _listed(kinds) + " damage")
    if "poisoned" in (rule.get("condition_immunities") or ()):
        lines.append("It can't become Poisoned")
    if rule.get("no_cp_regain"):
        lines.append("It can't regain CP (Qi, Stamina, Resonance)")
    if rule.get("no_dash"):
        lines.append("It can't benefit from the Dash action")
    if rule.get("no_bonus_actions"):
        lines.append("It can't take Bonus Actions")
    if rule.get("muffles"):
        lines.append("Disadvantage to hear it; its heavy armor gives no Stealth Disadvantage")
    if rule.get("no_teleport"):
        lines.append("It can't teleport, and can't be teleported or summoned")
    if rule.get("no_willing_teleport") and not rule.get("no_teleport"):
        lines.append("It can't teleport willingly, but can be teleported against its will")
    if rule.get("no_cp_reactions"):
        lines.append("It can't spend CP on Reactions, Counter effects or defensive Aspect effects")
    for skill, how in (rule.get("check_mode") or {}).items():
        if how in mode:
            label = 'ability' if skill == 'ALL' else _ability(skill)
            qualifier = ' while it can see the source of its fear' if rule.get('roll_modes_require_source_visible') else ''
            lines.append(f"{mode[how]} on {label} checks{qualifier}")
    if rule.get("concentration_mode") in mode:
        lines.append(f"{mode[rule['concentration_mode']]} on Concentration saving throws")
    if rule.get("healing_halved"):
        lines.append("Hit Points it regains are halved")
    if rule.get("no_disengage"):
        lines.append("It can't take the Disengage action")
    companions = {"no_temp_hp": "It can't gain Temporary Hit Points", "no_invisible": "It can't turn Invisible"}
    lines.extend(companions[name] for name in rule.get("companions") or [] if name in companions)
    return lines


def _listed(words: list[str]) -> str:
    """A readable list: "Acid and Cold", "Acid, Cold and Fire"."""
    if len(words) <= 1:
        return "".join(words)
    return ", ".join(words[:-1]) + " and " + words[-1]


def _ability(code: str) -> str:
    return {"STR": "Strength", "DEX": "Dexterity", "CON": "Constitution", "INT": "Intelligence", "WIS": "Wisdom", "CHA": "Charisma"}.get(code, code)


def extension_readings() -> dict[str, str]:
    from factory_authoring.record_display import display_version
    return _extension_readings(display_version())


@functools.lru_cache(maxsize=1)
def _extension_readings(version) -> dict[str, str]:
    """One shared record card for each mapped extension status, never raw prose.

    Native conditions keep their engine readings. Selected instances override
    this unselected catalogue with the same record's selected section.
    """
    return {}

_ALL_CONDITIONS: dict[str, Any] = {}
_ALL_CONDITIONS_LOCK = __import__("threading").Lock()


def all_conditions() -> dict[str, dict[str, Any]]:
    """Memoised :func:`_all_conditions` (2026-10-06: the character sheet rebuilt the whole table -- ~240 readings through
    the player-text cleaner -- once per attack button, 27,000 cleanups and most of a 13 s sheet load). The answer depends
    only on the owner-editable rules (``rules()`` returns the same object until its file changes), the READING
    lines and the extensions' cached readings, so it is cached per rules/reading snapshot and handed out as a deep copy."""
    import copy

    return copy.deepcopy(condition_table())


def condition_reading(key: str) -> tuple[str, str] | None:
    """Read one condition's name and player text without copying the whole catalog.

    Attack-modifier descriptions use this shared read seam. Both returned values
    are immutable strings; mutable mechanics stay private or go through the copied
    all_conditions() API. Rules and handwritten-reading edits use the same cache
    invalidation as the full catalog, including cached missing entries.
    """
    row = condition_table().get(key)
    return (row["name"], row["reading"]) if row else None


def condition_table() -> dict[str, dict[str, Any]]:
    """The shared table: read it, never change it (all_conditions() hands out a copy)."""
    source = rules()
    readings = dict(READING)
    from factory_authoring.record_display import display_version
    reading_key = (tuple(readings.items()), display_version())
    with _ALL_CONDITIONS_LOCK:
        cached = _ALL_CONDITIONS.get("entry")
        if cached is None or cached[0] is not source or cached[2] != reading_key:
            # Built and stored as one (source, table) pair, so a request holding an older rules snapshot can never be
            # handed a table built from a newer one (or the reverse) by a concurrent request.
            cached = (source, _all_conditions_from(source, readings=readings), reading_key)
            _ALL_CONDITIONS["entry"] = cached
            _ALL_CONDITIONS["builds"] = _ALL_CONDITIONS.get("builds", 0) + 1
        return cached[1]


def _all_conditions() -> dict[str, dict[str, Any]]:
    """The uncached build against the current rules (tests compare the cache with it)."""
    return _all_conditions_from(rules())


def _all_conditions_from(source: dict[str, Any], *, readings: dict[str, str] | None = None) -> dict[str, dict[str, Any]]:
    """{condition key: {"name", "reading", "mechanics": [...]}} for the mapped condition sources.

    A row without its own detail needs a resolvable entry here for its hover text.
    Three sources supply them: the engine rules in ``typed_conditions.json``, the short
    ``READING`` lines, and the extensions' own catalog for the settings and trackers they
    create. ``tests/test_condition_tooltips.py`` guards their mapped readings,
    exempting internal markers that do not appear as chips. Dotted catalog keys
    still need a separate client lookup fix when a row has no detail.

    That guarantee is about the keys this function serves, not about every status the
    engine can produce: a condition invented outside all three (an ad-hoc tracker, a
    scratch audit status) still reaches a chip with a blank hover. Those are tracked
    separately rather than papered over with filler text, because inventing a reading for
    a rule nobody has written down is worse than showing nothing.
    """
    readings = READING if readings is None else readings
    table = source.get("conditions") or {}
    aliases = source.get("condition_aliases") or {}
    extension = extension_readings()
    from factory_authoring.player_rules import plain_card_text
    from factory_authoring.record_display import record_display
    keys = sorted(set(table) | set(readings) | set(aliases) | set(extension))
    out = {}
    for key in keys:
        canonical = aliases.get(key, key)
        rule = dict(table.get(canonical) or {})
        # Colour metadata is not a condition description. These trackers already
        # receive their owning plug-in's row-specific detail; adding an empty
        # catalog entry would falsely advertise a fallback reading for them.
        if set(rule) == {"pill_tone"} and canonical not in readings and canonical not in extension:
            continue
        lines = mechanics(rule)
        # The printed entry already says everything the engine applies.
        shown = [] if readings.get(canonical) else lines
        # The raw evidence sentence the engine falls back on cites the file that typed
        # the condition, so it goes through the cleaner before the table can show it.
        raw_rule = rule.get("_rule") or ""
        source_text = readings.get(canonical) or (plain_reading(raw_rule) if raw_rule else "") or extension.get(canonical, "")
        # An extension entry is a quote of the printed record, so it keeps the
        # printed wording instead of being reflowed as a player card.
        if not readings.get(canonical) and not raw_rule and canonical in extension:
            text = _source_reading(source_text)
        else:
            text = _player_reading(source_text)
        display = record_display(None)
        out[key] = {"name": canonical.replace("_", " ").title(), "reading": plain_card_text(display["text"]) if display else text,
                    **({"player_card": display} if display else {}), "mechanics": shown,
                    "automated": bool(lines), "rule": rule}
    return out



# A parenthetical that names the workshop rather than the fight: a file, a lane, a rule key, a
# collector class or a book. A player hovers a zone to learn what will happen to them, so these go.
_SOURCE_NOTE = re.compile(r"combat/|tools/|\.py\b|gate[1-9]|typed_|reviewed_final|model_v2|Factory|rider|block_|"
                          r"subpath|lane\b|owner 20|Cultivator|Compendium|Source Record|Master Ledger|"
                          r"this table|the table|the engine", re.I)
# The same, for a whole sentence: only what talks about the implementation, so a printed word that
# merely shares a name with the workshop ("a Banner Cultivator set its Stance") still reaches a player.
_IMPLEMENTATION = re.compile(r"combat/|tools/|\.py\b|gate[1-9]|typed_|reviewed_final|model_v2|block_|subpath|"
                             r"this table|the table|the engine|adjudicated|no generic|lane\b|owner 20", re.I)
_PARENTHETICAL = re.compile(r"\s*\((?:[^()]|\([^()]*\))*\)")
# The workshop named as the actor of something a fight does. "The table applies the penalties" is
# the owner saying the fight already tracks them, so the sentence is kept with the fight as its
# actor instead of dropped: what it does, to whom, and when is the part a player plans around.
_FIGHT_SUBJECT = re.compile(r"\b(?:this|the) (?:table|engine)\b", re.I)
# What the workshop cannot do, or what it only has for itself, which is the other way a sentence can
# open with it. Either is a fact about the build and not about the creature, so a sentence carrying
# one still goes whole: "the table blocks its own self-teleport abilities" tells a player nothing
# they can act on, and "the table cannot distinguish hands" is a limit they should never be shown.
_WORKSHOP_LIMIT = re.compile(r"\bcannot\b|\bcan\s?not\b|\bhas\s+no\b|\bhave\s+no\b|\blacks?\b|"
                             r"\bno \w+ (?:system|rule|trigger|row|hook)\b|\bdoes\s+not\b|\bdo\s+not\b|"
                             r"\bis\s+not\b|\bare\s+not\b|\bnot (?:modelled|implemented|registered|typed|"
                             r"carried|supported|enforced)\b|\bnothing\s|\bits own\b|\btheir own\b|"
                             r"\bitself\b|\binternal\b", re.I)
# A clause that hands an effect to the Game Master. Dropping it tells the player the fight does
# something it only asks the Game Master to do, so a filtered reading keeps the clause (or, when
# the source only says "GM-adjudicated", says plainly that the Game Master resolves it).
_MANUAL = re.compile(r"\b(?:Game Master|GM)\b")
# The file part of a workshop note, and the workshop's own word for a note it leaves itself. Both
# are bookkeeping: a player cannot act on a path, and "GM reminder" says nothing they can use.
_FILE_REFERENCE = re.compile(r"[\w./-]*\.py\b|combat/[\w./-]*|tools/[\w./-]*|\bgate[1-9]\b|"
                             r"\btyped_[\w]+\b|\bblock_[\w]+\b|\bthis table\b|\bthe table\b|\bthe engine\b", re.I)
_GM_JARGON = re.compile(r"\b(?:reminder|rider|adjudicated|judged|managed)\b", re.I)
# The Game Master's name on its own, and a bare "it": after both are gone, the clause had nothing
# but the name to say, which is what MANUAL_NOTE is for.
_ONLY_THE_NAME = re.compile(r"\b(?:your|the)?\s*game\s+master\b|\bit\b", re.I)
# The workshop's short form of the name, spelled out before a player reads it.
_GAMMASTER = re.compile(r"\bGM\b")
# The restatement for a source that named the Game Master only as a workshop word.
MANUAL_NOTE = "Your Game Master resolves it."
_WORDS = re.compile(r"[a-z0-9']+")
_FILLER = frozenset("it its on the a an has have with from to and of that are be they're their".split())


def _sentence(clause: str) -> str:
    """A clause a player reads as its own sentence, without lowercasing what the GM's name spells.

    The Game Master's name is spelled out rather than left as "GM": the readings a player meets
    use the full name everywhere, so a kept clause that says "the GM" is the one place a newcomer
    has to guess at a workshop abbreviation."""
    clause = _GAMMASTER.sub("Game Master", clause.strip(" .;,"))
    return f"{clause[:1].upper()}{clause[1:]}." if clause else ""


def _plain_manual(clause: str) -> str:
    """One Game Master instruction lifted out of a workshop parenthetical, said plainly.

    The workshop writes its instructions as a dash and then a note to itself ("nothing clears it
    on rest yet -- GM reminder"), so the text after the dash is the instruction. A file path and a
    workshop word go; the Game Master's name is spelled out, like everywhere else a player reads.
    What is left is either a sentence a player can plan around ("Until the Game Master ends it")
    or nothing but the name, and a bare name says nothing useful -- then the module's own
    restatement is used instead.
    """
    tail = re.split(r"\s*-{2,}\s*", clause)[-1]
    text = _FILE_REFERENCE.sub(" ", tail)
    text = _GM_JARGON.sub(" ", text)
    text = _GAMMASTER.sub("Game Master", re.sub(r"\s+", " ", text).strip(" .;,-"))
    sentence = _sentence(text)
    if not sentence:
        return ""
    if re.fullmatch(r"(?:your |the )?Game Master call\.?", sentence, re.I):
        return MANUAL_NOTE  # A bare adjudication label, not a distinct responsibility.
    return MANUAL_NOTE if not _ONLY_THE_NAME.sub("", sentence).strip(" .;,") else sentence


def _lift_manual_notes(text: str, lifted: list[str]) -> str:
    """The text with the workshop's own parts of each parenthetical removed, keeping what a player needs.

    A parenthetical that names a file often also says who still has to do the work, and dropping
    the whole thing would promise a plain reading the fight does not deliver: a condition that says
    it lasts "until a short or long rest (… -- GM reminder)" reads as if the rest ends it, while
    the stored condition waits for the Game Master to clear it. Each such instruction is appended
    to `lifted`, in order, for plain_reading() to keep once.

    A note can also carry the owner's own words beside the citation, and those are not workshop
    bookkeeping: "combat/ext/stone_womb.py ends it early on healing" is the build naming its
    subject, and the predicate after it is how the protection ends, while "Rest Hold,
    combat/ext/hold_still.py" is the ability that explains the rule. The shared player cleaner
    already judges a bracket a part at a time (display_text.keep_owner_words_in_note), so it answers
    here instead of a second set of rules that would drift. A clause that handed a duty to the Game
    Master is not offered to it, so a lifted instruction cannot also survive inside a rule.

    What comes back is dropped whole when it still names the workshop: "Way of Sand" or "the
    table" is provenance a player cannot act on, and half of a note is worse than none.
    """
    def drop(match: re.Match[str]) -> str:
        note = match.group(0)
        if not _SOURCE_NOTE.search(note):
            return note
        kept: list[str] = []
        for clause in note.strip().strip("()").split(";"):
            if _MANUAL.search(clause):
                lifted.append(_plain_manual(clause))
                continue
            kept.append(clause)
        if not kept:
            return ""
        kept_note = keep_owner_words_in_note(f" ({'; '.join(kept)})")
        return "" if _SOURCE_NOTE.search(kept_note) else kept_note

    return _PARENTHETICAL.sub(drop, text or "")


def plain_reading(text: str) -> str:
    """A reading with the workshop's own bookkeeping removed, for a surface nobody can ask about:
    a parenthetical naming a file, a lane or a collector class is dropped, and a sentence that says
    what the table or the engine does or does not do loses that clause -- and, when the clause opens
    the sentence, the whole sentence, so no half of it is left standing. What the fight actually
    does arrives separately, through mechanics().

    Who resolves an effect is never workshop bookkeeping, though: a clause that gives a decision,
    damage or an expiry to the Game Master is kept, so a reading never promises a roll the fight
    only asks the Game Master to make. That holds inside a parenthetical too: the instruction is
    lifted out before the note around it is judged (_lift_manual_notes). Nor is a rule printed
    beside a citation: the note is asked what the owner wrote rather than dropped whole, so how a
    protection ends survives the file that implements it."""
    lifted: list[str] = []
    stripped = _lift_manual_notes(text, lifted)
    kept: list[str] = []

    def manual_key(clause: str) -> str:
        # Deduplicate wording, not the actor: an expiry and a damage roll are different duties.
        normalized = _sentence(clause).casefold().rstrip(".")
        return re.sub(r"\b(?:your|the) game master\b", "game master", normalized)

    def keep_manual(clause: str) -> None:
        instruction = _sentence(clause)
        said = {manual_key(part) for text in kept
                for part in re.split(r"(?<=\.)\s+|;", text) if _MANUAL.search(part)}
        if instruction and manual_key(instruction) not in said:
            kept.append(instruction)

    for sentence in re.split(r"(?<=\.)\s+", one_paragraph(stripped)):
        sentence = sentence.strip()
        if not sentence:
            continue
        marker = _IMPLEMENTATION.search(sentence)
        if marker is None:
            kept.append(sentence)
            continue
        if not sentence[:marker.start()].strip(" ,;:"):
            # The whole sentence is about the implementation; keep only what it says the Game
            # Master still resolves, which is the part a player acts on.
            for clause in sentence.split(";"):
                if _MANUAL.search(clause):
                    keep_manual(clause)
            # Unless it says what the fight itself already does, which is a fact about the
            # creature, not about the build: "the table applies the penalties" told a player the
            # fight tracks Exhaustion for them, and dropping it left them to work that out. A
            # clause that handed work to the Game Master is left out, because the loop above
            # already restated it and saying it twice would be worse than not saying it.
            restated = " ".join(clause.strip() for clause in sentence.split(";")
                                if not _MANUAL.search(clause))
            if _FIGHT_SUBJECT.search(restated) and not _WORKSHOP_LIMIT.search(restated):
                kept.append(_sentence(_FIGHT_SUBJECT.sub("the fight", restated)))
            continue
        cut = sentence.find(";", marker.end())
        part = re.sub(r"[,;:]?\s*(?:which|and)?\s*$", "", sentence[:marker.start() if cut < 0 else cut]).strip()
        # The cut clause may be the only thing that said a Game Master still resolves the effect.
        note = bool(_MANUAL.search(sentence[cut + 1 if cut >= 0 else marker.start():]))
        # A clause cut for naming the build can still be a rule whose subject was that file, which
        # is what display_text.plain() rescues before it drops the clause. Without the rescue
        # "…; combat/ext/silken_whip.py offers its attack while it stands" lost the whole rule.
        rescued = rule_after_a_citation(sentence[marker.start():])
        if note or rescued:
            # Whatever survived the cut is its own sentence: the source only said "GM-adjudicated",
            # or a rule now follows the citation that was cut away with the author's ";".
            part = _sentence(part)
        if part:
            kept.append(part)
        if rescued:
            kept.append(_sentence(rescued))
        if note:
            keep_manual(MANUAL_NOTE)
    for instruction in lifted:
        keep_manual(instruction)
    # A generic workshop reminder adds nothing once a specific responsibility is stated.
    generic = manual_key(MANUAL_NOTE)
    if any(_MANUAL.search(part) and manual_key(part) != generic for part in kept):
        kept = [part for part in kept if manual_key(part) != generic]
    return one_paragraph("\n".join(kept))


def _said(line: str) -> set[str]:
    return {word for word in _WORDS.findall(line.casefold()) if word not in _FILLER}


def _together(gloss: str, lines: list[str]) -> str:
    """The reading first, then what the engine applies, as whole sentences and without saying it twice."""
    out = [gloss] if gloss else []
    said = _said(gloss)
    said_text = gloss.casefold()
    for line in lines:
        flat = line.casefold().rstrip(".")
        head = re.split(r"[:,]", line, 1)[0].casefold().rstrip(".")
        words = _said(line)
        if flat in said_text or (head and head in said_text) or (words and words <= said):
            continue  # the reading already says this one
        out.append(line)
        said |= words
        said_text += f" {flat}"
    # Zone readings are complete sentences even when the last mechanic is a label.
    reading = one_paragraph("\n".join(out)).rstrip(" ;,")
    return reading + "." if reading and not ends_sentence(reading) else reading


def zone_readings() -> dict[str, str]:
    """{condition key: what a lasting area says about it} for every condition the table may show.

    Built from the same reading and the same engine mechanics the sheet hover uses, so a player
    reading an area and a player reading a condition pill are told the same thing. A condition with
    neither a printed entry nor an engine rule has no line here: the area shows its name."""
    aliases = rules().get("condition_aliases") or {}
    out: dict[str, str] = {}
    for key, row in condition_table().items():
        printed = aliases.get(key, key) in READING
        text = row["reading"] if printed else _together(plain_reading(row["reading"]), row["mechanics"])
        if text:
            out[key] = text
    return out


# ---- folded from combat/ext/afflictions.py ----
"""Shared helper module: combat/ext/qi_path.py uses repeat_one_effect.

Chosen afflictions that last together (combat/ext/menus.py).

Shared public helper: consumed by qi_path.py (repeat_one_effect). Its exported functions are
the stable cross-plugin API; private helpers stay private.

"Failed Save: Choose two symptoms. The symptoms last for the duration. At the end of each of the target's turns, it repeats the
saving throw, ending both symptoms on itself on a success" (Symptom Cascade), "Choose two Venom Effects ... ending all Venom
Effects from this talent on a success" (Five-Venom Formula), "Choose three seals ... ending one seal of its choice on a success"
(Nine-Bell Meridian Palm).  The picks come from the ability's choose-N menu (menus.py); what makes them ONE thing is that a
single repeat saving throw ends them (all of them, or one of them), so the picks are put on the target as ONE condition
("condition:typed.affliction") that carries everything the picks do:

    {"type": "affliction", "applies_to": "target", "menu": "<menu id>", "duration": "concentration",
     "repeat_save": {"ability": "con", "ends": "all"|"one"},           # optional: the repeat saving throw at the end of its turns
     "menu_success": true,                                             # "Successful Save: choose one" -- the first pick only
     "parts": {"<option label>": {"rule": {...}, "speed": -20, "ac": -1, "healing_minus": "pb",
                                  "periodic": {"dice": {"count": 2, "sides": 8}, "types": ["necrotic"]}}}}

What a part may carry (each is read where the engine already reads it; nothing here rolls a save or damage on its own account
except the two turn hooks below):
- ``rule``: a condition rule row (combat/typed_executor.py condition_rules): ``no_reactions``, ``attacks_have``, ``save_mode``
  ({"DEX": "DISADVANTAGE"}), ``concentration_mode``.  Rules of several picks are merged.
- ``speed`` / ``ac``: feet / points added (negative reduces) -- the ``speed`` and ``ac`` hooks read them.
- ``healing_minus``: "pb" or a number taken off each healing it receives (typed_executor._reduced_healing reads the rule row).
- ``periodic``: dice of damage taken at the start of each of its turns (the ``turn_start`` hook below).
- ``start_effects``: reviewed typed effect rows resolved on the holder at each turn
  start by the original caster; stored only with the selected part.
- ``next_concentration``: ADVANTAGE or DISADVANTAGE on the next Concentration
  save while that part remains; its consumed state survives repeat-one saves.

"ends: all" is the engine's own repeat saving throw on the one condition (gate2_engine, ``data.repeat_save``): a success removes
the condition, so every pick ends with it.  "ends: one" is rolled here at the end of its turn (``turn_end``): a success takes
off one pick -- the first still there in the order printed, since nothing printed says which the target would choose -- and
the rest stay.  Concentration, the start of the applier's next turn and the rest end the whole condition, as for any condition.
"""


import copy
from typing import Any

from . import effect_eligibility as menus

NAME = "affliction"


def condition_id() -> str:
    from .typed_executor import CONDITION_PREFIX

    return CONDITION_PREFIX + NAME


def merged(chosen: list[str], parts: dict[str, Any], pb: int) -> dict[str, Any]:
    """What the picked parts add up to: {"rule", "speed", "ac", "periodic", "parts"} for the condition's data."""
    rule: dict[str, Any] = {}
    speed = ac = 0
    periodic: list[dict[str, Any]] = []
    for label in chosen:
        part = parts.get(label) or {}
        for key, value in (part.get("rule") or {}).items():
            if isinstance(value, dict):
                rule[key] = {**(rule.get(key) or {}), **value}
            else:
                rule[key] = value
        speed += int(part.get("speed") or 0)
        ac += int(part.get("ac") or 0)
        minus = part.get("healing_minus")
        if minus:
            rule["healing_minus"] = int(rule.get("healing_minus") or 0) + (pb if minus == "pb" else int(minus))
        if part.get("periodic"):
            periodic.append({"label": label, **copy.deepcopy(part["periodic"])})
    return {"rule": rule, "speed": speed, "ac": ac, "periodic": periodic}


def _data(chosen: list[str], parts: dict[str, Any], pb: int, name: str, menu_id: str) -> dict[str, Any]:
    return {**merged(chosen, parts, pb), "menu": menu_id, "picks": list(chosen), "parts": {label: parts.get(label) or {} for label in chosen},
            "pb": pb, "name": name, "label": f"{name}: {'; '.join(chosen)}"}


def _chosen(ctx: Any, eff: dict[str, Any]) -> list[str]:
    menu_id = str(eff.get("menu"))
    chosen = menus.picks(ctx.engine, ctx.actor, menu_id)
    if not eff.get("menu_success"):
        return chosen
    menu = menus.catalog(ctx.engine).get(menu_id) or {}
    allowed = menu.get("success_options") or menu.get("options") or []
    if eff.get("choose_success"):
        from .save_context import pick
        return pick(ctx.engine, ctx.actor, str(eff.get("menu")) + "_success", str(eff.get("name") or "Symptoms"),
                    list(allowed), labels=eff.get("choice_labels"), subject=ctx.target, optional=False,
                    trigger="The target succeeded on its saving throw; choose one symptom until the start of your next turn",
                    preferred=chosen[:1])
    first = next((label for label in allowed if label in chosen), None)  # "Successful Save: Choose one": the first pick, as menus.picked
    return [first] if first else []


def run_affliction(ctx: Any, eff: dict[str, Any]) -> None:
    from . import typed_executor as te

    chosen = _chosen(ctx, eff)
    if not chosen:
        return
    menu = menus.catalog(ctx.engine).get(str(eff.get("menu"))) or {}
    parts = eff.get("parts") or {}
    pb = int(ctx.numbers.get("pb") or 2)
    for subject in te._default_subject(ctx, eff, harmful=True):
        if not subject.active:
            continue
        data = _data(chosen, parts, pb, str(eff.get("name") or menu.get("name") or "Afflictions"), str(eff.get("menu")))
        if any((parts.get(label) or {}).get("next_concentration") for label in chosen):
            data["affliction_token"] = f"{ctx.source}:{ctx.engine.state.event_sequence + 1}"
        repeat = eff.get("repeat_save")
        if repeat:
            check = {"ability": str(repeat.get("ability") or "con").upper(), "dc": int(ctx.numbers.get("save_dc") or 10)}
            if repeat.get("ends") == "one" and len(chosen) > 1:
                data["repeat_one"] = check
                if repeat.get("choice"):
                    data["repeat_one_choice"] = True
            else:  # one pick, or all of them: the engine's own repeat saving throw removes the condition
                data["repeat_save"] = {**check, "when": repeat.get("when", "end")}
        expires = te.effect_expiry(ctx, eff, subject, condition=True) or "END_OF_HOLDER_NEXT_TURN"
        for iid, old in list(subject.conditions.items()):  # the same ability again replaces what it put on before
            if old.condition_id == condition_id() and old.source_actor_id == ctx.actor.entity_id and (old.data or {}).get("menu") == data["menu"]:
                ctx.engine._remove_condition_instance(subject, iid, ctx.source, actor_id=ctx.actor.entity_id,
                    payload={"condition_id": old.condition_id, "instance_id": iid}, expected=old)
        ctx.engine._apply_condition(subject, condition_id(), ctx.source, ctx.actor.entity_id, expires_on=expires, data=data)
        if data["rule"].get("no_reactions"):
            subject.reaction_available = False  # as typed_executor.block_condition does for a condition that takes Reactions
        _companions(ctx.engine, subject, data, ctx.source, ctx.actor.entity_id, expires)


def _companions(engine: Any, actor: Any, data: dict[str, Any], source: str, setter: str, expires: str) -> None:
    from .effect_endings import apply_condition_preserving_clock
    from .typed_executor import CONDITION_PREFIX

    chosen, parts = data["picks"], data["parts"]
    parent = next((c for c in actor.conditions.values() if c.condition_id == condition_id()
                   and c.source_definition_id == source and c.source_actor_id == setter
                   and (c.data or {}).get("menu") == data["menu"]), None)
    for companion in {c for label in chosen for c in (parts.get(label) or {}).get("companions") or []}:
        apply_condition_preserving_clock(engine, actor, parent, CONDITION_PREFIX + companion, source, setter, expires_on=expires,
                                data={"companion_of": NAME, "companion_menu": data["menu"]})
    token = data.get("affliction_token")
    if token and not actor.turn_flags.get("affliction_round_concentration_used:" + token):
        for label in chosen:
            mode = (parts.get(label) or {}).get("next_concentration")
            if mode in ("ADVANTAGE", "DISADVANTAGE"):
                apply_condition_preserving_clock(engine, actor, parent, CONDITION_PREFIX + "concentration_mode", source, setter, expires_on=expires,
                                        data={"rule": {"concentration_mode": mode, "next": True},
                                              "companion_of": NAME, "companion_menu": data["menu"]})


def _held(actor: Any):
    for iid, condition in list(actor.conditions.items()):
        if condition.condition_id == condition_id():
            yield iid, condition


def speed(engine: Any, actor: Any) -> int:
    from .speed_contributions import SpeedContribution

    return SpeedContribution((condition.source_definition_id, condition.data.get("label") or "Affliction",
                              int(condition.data.get("speed") or 0)) for _, condition in _held(actor))


def ac(engine: Any, target: Any) -> int:
    return sum(int((condition.data or {}).get("ac") or 0) for _, condition in _held(target))


def periodic(engine: Any, actor: Any) -> None:
    """Damage taken at the start of each of its turns ("The target takes 2d8 Poison damage at the start of each of its turns")."""
    from .gate2_runtime_models import DiceSpec
    from .typed_executor import Context, run_effects
    from .save_context import intent_for
    from .damage_context import lasting

    for iid, condition in _held(actor):
        owner = engine.state.actors.get(condition.source_actor_id)
        action = engine.action_catalog.get(condition.source_definition_id)
        for part in (condition.data or {}).get("parts", {}).values():
            effects = part.get("start_effects") or []
            if not effects or owner is None or action is None:
                continue
            if not actor.active or iid not in actor.conditions:
                break
            typed = dict((action.parameters or {}).get("typed") or {})
            ctx = Context(engine, owner, action, intent_for(engine), typed, [actor], actor, {})
            with lasting(engine, condition.source_definition_id):
                run_effects(ctx, effects)

        for row in (condition.data or {}).get("periodic") or []:
            if not actor.active or iid not in actor.conditions:
                return
            dice = row.get("dice") or {}
            roll = engine.roller.roll(DiceSpec(count=int(dice.get("count") or 1), sides=int(dice.get("sides") or 6), modifier=0),
                                      actor_id=condition.source_actor_id, reason=f"DAMAGE:{condition.source_definition_id}:{row.get('label')}")
            engine._record_roll(roll)
            kind = str((row.get("types") or ["necrotic"])[0]).upper()
            with lasting(engine, condition.source_definition_id):
                engine._commit_damage(actor, roll.total, kind, condition.source_definition_id,
                                      condition.source_actor_id, intent_for(engine), reaction_depth=0)


def repeat_one(engine: Any, actor: Any) -> None:
    """Resolve each native end-turn repeat-one affliction through its public delivery seam."""
    for iid, condition in _held(actor):
        repeat_one_effect(engine, actor, iid, condition)


def repeat_one_effect(engine: Any, actor: Any, iid: str, condition: Any, *,
                      extra_mode: str | None = None, roll_source: str | None = None) -> None:
    """Repeat one exact affliction save with its normal choose-one success result.

    Shared by native turn expiry and external repeat grants (Meridian Regulation).
    No effect on unrelated conditions. Original source, remaining parts and clocks
    survive; optional roll mode/source default to the ordinary native repeat.
    """
    from .effect_endings import apply_condition_preserving_clock, skipped_expiry_slots
    check = (condition.data or {}).get("repeat_one")
    if not check or not actor.active or iid not in actor.conditions:
        return
    roll = engine._roll_save(actor, str(check["ability"]), int(check["dc"]), condition.source_definition_id,
                             extra_mode=extra_mode, **({"receipt_source_id": roll_source} if roll_source else {}))
    if roll is None or roll.total < int(check["dc"]) or iid not in actor.conditions:
        return
    choices = list((condition.data or {}).get("picks") or [])
    removed = choices[:1]
    if condition.data.get("repeat_one_choice"):
        from .needle import ask, checkpoint_id
        removed = ask(engine, getattr(engine, "_active_intent", None),
                      checkpoint_id(engine, "End one seal", iid), actor,
                      "choice:needle.end_one_seal", choices, name=str(condition.data.get("name") or "Afflictions"),
                      prompt=f"{condition.data.get('name') or 'Afflictions'}: {actor.display_name} succeeds on its repeated saving throw; choose one seal to end",
                      target_id=actor.entity_id)
    left = [label for label in choices if label not in removed]
    skipped = skipped_expiry_slots(actor, condition)
    if not engine._remove_condition_instance(actor, iid, condition.source_definition_id,
            payload={"condition_id": condition.condition_id, "instance_id": iid, "repeat_save": True}, expected=condition):
        return
    if left:
        parts = (condition.data or {}).get("parts") or {}
        data = _data(left, parts, int((condition.data or {}).get("pb") or 2), str((condition.data or {}).get("name") or "Afflictions"),
                     str((condition.data or {}).get("menu")))
        if condition.data.get("affliction_token"):
            data["affliction_token"] = condition.data["affliction_token"]
        if len(left) > 1:
            data["repeat_one"] = check
            if condition.data.get("repeat_one_choice"):
                data["repeat_one_choice"] = True
        else:  # one left: the repeat saving throw ends it, as the engine's own does
            data["repeat_save"] = {**check, "when": "end"}
        apply_condition_preserving_clock(engine, actor, condition, condition_id(), condition.source_definition_id, condition.source_actor_id,
                                expires_on=condition.expires_on, data=data, skipped_slots=skipped)
        _companions(engine, actor, data, condition.source_definition_id, condition.source_actor_id, condition.expires_on)


def remove_companions(engine: Any, event_type: str, kwargs: dict[str, Any]) -> None:
    """Removing an affliction also removes the voice/other companion it supplied.

    Repeat-one reapplies companions for the surviving picks. Match source and menu
    so another ability's silence or another actor's affliction remains intact.
    """
    if event_type != "CONDITION_REMOVED":
        return
    payload = kwargs.get("payload") or {}
    ended = kwargs.get("ended_effect") or {}
    event = kwargs.get("originating_event")
    # Deadline events name the clock and its boundary actor. The removed
    # instance retains the affliction's actual source and caster.
    source = ended.get("source_definition_id") or kwargs.get("source_definition_id") or getattr(event, "source_definition_id", "")
    owner = ended.get("source_actor_id") or kwargs.get("actor_id")
    if payload.get("condition_id") == "condition:typed.concentration_mode" and payload.get("reason") == "CONSUMED":
        for aid in kwargs.get("target_ids") or ():
            actor = engine.state.actors.get(aid)
            if actor:
                for _, held in _held(actor):
                    token = held.data.get("affliction_token")
                    if held.source_definition_id == source and token:
                        actor.turn_flags["affliction_round_concentration_used:" + token] = True
        return
    if payload.get("condition_id") != condition_id():
        return
    for aid in kwargs.get("target_ids") or ():
        actor = engine.state.actors.get(aid)
        if actor is None:
            continue
        live = {(c.source_definition_id, c.source_actor_id, (c.data or {}).get("menu")) for _, c in _held(actor)}
        for iid, c in list(actor.conditions.items()):
            data = c.data or {}
            if data.get("companion_of") == NAME and data.get("companion_menu") and c.source_definition_id == source \
                    and c.source_actor_id == owner \
                    and (source, c.source_actor_id, data["companion_menu"]) not in live:
                engine._remove_condition_instance(actor, iid, source, actor_id=actor.entity_id,
                    payload={"condition_id": c.condition_id, "instance_id": iid}, expected=c)
