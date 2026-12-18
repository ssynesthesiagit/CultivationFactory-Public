"""Shared, read-only player-facing text helpers for the owner's printed records.

Shared by combat/status_text.py, combat/tabletop.py, combat/factory_compiler.py,
combat/condition_text.py, combat/history_text.py and the other combat builders
that show printed text to a player. It only reformats text that already exists:
it reads no engine state, prices nothing, resolves no effect and never changes
what a button does. Every helper here is general -- it works from the printed
text and the ability's name, never from an ability id -- so one implementation
serves every ability.

Jobs:

  * ``printed_headers`` tidies the printed "Key: value" block that every printed
    ability carries (Action Type / Range / Area / Duration / Cost / Concentration /
    Tags...).  Two defects come from the same place: a free ability prints its cost
    as the literal ``None``, which reads as a broken value rather than "this costs
    nothing", and a few printed records lost the line break between two header
    lines, so the owner reads one run-together word (``Cost: NoneConcentration:
    Not required``).  Both are fixed here, once, for every ability.
  * ``augment_toggle_label`` names the fight button for an augment toggle, including
    the one that clears every augment back off an ability.
  * ``clean`` / ``plain`` / ``reading`` and the log forms below remove build
    detail (source files, factory routing codes, developer notes) from any
    player-facing sentence while keeping the rule and its line structure.
"""
from __future__ import annotations

import re
from functools import lru_cache
from typing import Any

#: What a free ability costs, said the way a player would say it. Printed as the whole
#: header line in place of a missing/``None`` cost, so it never shows a code value.
#:
#: It says only what it knows: no *resource* cost. An ability can cost no resources and
#: still take an Action, a Bonus Action or a Reaction -- Darkness, Minor Illusion, Shadow
#: Stash and Carry Voice are all printed with a missing cost *and* a timing
#: requirement -- so promising "no action" here would tell a player to use them for
#: free. The ability's own ``Action Type`` / ``Timing Detail`` header lines say what it
#: costs to use, and they are never touched.
FREE_COST_LINE = "Cost: no resource cost"
#: The same words, for a printed cost that goes on to explain itself ("None, or 1 CP
#: for extended use"): the owner's own words after it are kept.
FREE_COST_VALUE = "no resource cost"

#: Header keys the owner's printed records use. Only these split a run-together line,
#: so ordinary prose that happens to contain a colon is never touched.
HEADER_KEYS = (
    "Action Type", "Area", "Concentration", "Duration", "Effect", "Prerequisite",
    "Range", "Requirement", "Save", "Tag", "Tags", "Target", "Time", "Trigger",
    "Use Limit",
)

#: A printed header line: "Key: value" at the start of a line. The owner's records write
#: some headers in markdown bold ("**Cost:** 2 CP"), so the emphasis markers are allowed
#: around the key and the value is matched on the raw line.
_HEADER_LINE = re.compile(r"^[ \t]{0,3}(?:\*\*|__|`)*[A-Z][A-Za-z ]{0,28}(?:\*\*|__|`)*:")
#: The next header key appearing with no separator, e.g. "...None" + "Concentration: ".
_RUN_TOGETHER = re.compile(r"(?<=[A-Za-z0-9])(?=(?:%s): )" % "|".join(re.escape(key) for key in HEADER_KEYS))
#: A cost header line: the key up to its colon, and the value after it.  The key is
#: captured rather than matched literally because the owner writes the colon inside the
#: markdown bold ("**Cost:** None"), and both that and a bare "Cost: None" must be read.
_COST_LINE = re.compile(r"^(?P<indent>\s*)(?P<key>[^:\n]{0,24}):(?P<close>\*+|_+|`+)?(?P<value>.*)$")
#: Markdown emphasis, dropped before a header key or cost value is read.
_MARKUP = str.maketrans("", "", "*_`")
#: Values that mean the printed record never gave a cost. Text that already reads
#: correctly ("Cost: 0", "Cost: free") is left exactly as the owner printed it.
_MISSING_COST = {"", "none", "null", "nil", "-", "--", "—", "n/a", "na"}
#: A missing value at the start of a cost, but not the start of a longer word
#: ("Noneconcentration" is not a missing cost).
_LEADING_MISSING = re.compile(
    r"^(?:%s)(?=\W|$)" % "|".join(re.escape(marker) for marker in sorted(_MISSING_COST, key=len, reverse=True) if marker),
    re.I,
)


def _bare(text: str) -> str:
    """A header key or cost value with its markdown emphasis removed."""
    return str(text).translate(_MARKUP).strip()


def _split_run_together(line: str) -> str:
    """Put back the line break a printed record lost between two of its header lines.

    Only a line that is itself a header line is split, and only before one of
    ``HEADER_KEYS``, so "Duration: Concentration, up to 1 minute" is left alone.
    """
    if not _HEADER_LINE.match(line.strip()):
        return line
    return _RUN_TOGETHER.sub("\n", line)


def _readable_cost(line: str) -> str:
    """Say what a missing cost means instead of printing ``None``.

    A cost that is only a missing value becomes the plain ``FREE_COST_LINE``. A cost
    that then goes on to explain itself ("None, or 1 CP for extended use") keeps the
    header and the owner's own words, and only the missing word is put into English.
    """
    match = _COST_LINE.match(line)
    if match is None or _bare(match["key"]).casefold() != "cost":
        return line
    value = _bare(match["value"])
    if not _LEADING_MISSING.match(value):
        return line
    if value.rstrip(".,;:").strip().casefold() in _MISSING_COST:
        return f"{match['indent']}{FREE_COST_LINE}"
    replaced = _LEADING_MISSING.sub(FREE_COST_VALUE, value, count=1)
    return f"{match['indent']}{match['key']}:{match['close'] or ''} {replaced}"


def printed_headers(text: Any) -> str:
    """Tidy the printed header block of an ability's rules for a player.

    A missing or ``None`` cost reads as ``FREE_COST_LINE`` and two header lines that
    ran together are split back apart. The rules themselves are never changed, and
    text with no printed header block is returned unchanged apart from that cleanup.
    """
    lines = str(text or "").split("\n")
    out = []
    for line in lines:
        line = _split_run_together(line)
        for piece in line.split("\n"):
            out.append(_readable_cost(piece))
    return "\n".join(out)


def augment_toggle_label(ability_name: str, augment_name: str | None) -> str:
    """The fight button's label for an augment toggle on an ability.

    ``augment_name`` is the augment's printed name for one of the real choices, and
    ``None`` for the single button that clears every augment back off the ability.
    The clear button used to read "Augment Darkness: none", which reads as a broken
    value rather than the button that removes them all; it now says what it does.
    Every augmentable ability gets the same wording, and the real choices are
    unchanged. Display only: the label is not part of a candidate's identity.
    """
    name = str(ability_name or "this ability")
    if augment_name:
        return f"Augment {name}: {augment_name}"
    return f"Augment {name}: no augments (clears all of them)"


# --- Player-text cleaner ---

SOURCE_RECORD_ID = re.compile(r"\btianxia\.[a-z_]+\.[\w.#-]*[\w#-]")


def display_text(text: str) -> str:
    """Resolve builder-authored display wording without modifying saved evidence.

    Legacy prose uses the same field projection as the printed record. Runtime
    diagnostics stay in raw events and server logs; they are not rules or
    player decisions.
    """
    from factory_authoring.player_rules import RAW_ID, display_prose

    if re.search(r"combat\.ext\.[\w.]+.*\bfailed:\s*\w+(?:Error|Exception)", text):
        return ""
    out = display_prose(text)
    if RAW_ID.search(out) or SOURCE_RECORD_ID.search(out):
        from .history_text import history_name
        out = RAW_ID.sub(lambda m: history_name(m[0], {}), out)
        out = SOURCE_RECORD_ID.sub(lambda m: history_name(m[0], {}), out)
    return out

# Internal build fields the typed factory writes into a printed record. They
# route the build; a player never decides anything with them. Kept as a named
# tuple so the newcomer builder and the in-fight builder stay in step.
FACTORY_FIELDS = (
    "Factory Combat Bucket",
    "Canonical Action Type",
    "Split Candidate Buckets",
    "Split Review Decision",
    "Recommended Factory Realization",
    "Factory Routing",
    "Factory Metadata",
    "Source Record ID",
    "Typed Record ID",
)

# The real printed fields that end an internal field's value. An internal field
# runs to the next genuine label, the next heading, or the end of the text.
_PRINTED_LABELS = ("Action Type", "Timing Detail", "Range", "Target", "Area",
                   "Duration", "Cost", "Use Limit", "Tags", "Concentration")

# A build stamp inside a note: "subpaths worker 2026-09-28",
# "worker w2-support 2026-09-28". The name between "worker" and the date
# varies, so the whole phrase is matched, not one spelling of it.
_WORKER_STAMP = r"\b(?:subpaths\s+)?worker\s+[\w-]*\s*\d{4}-\d{2}-\d{2}\b"

# Parenthetical notes that describe the BUILD rather than the rule, anywhere
# they appear: "GM adjudicates", "not modelled", "riders lane 4", a source file,
# a build date. A note is judged part by part, so a rule printed inside the same
# bracket survives.
_DEVELOPER_NOTE = (r"no generic|blocked\s*:|GM[- ]adjudicat|GM[- ]?(?:reminder|note)|GM-only|GM line|"
                   r"not model|not implement|no (?:registered|compile|engine) (?:registry|row|mechanism)|"
                   rf"this (?:table|engine)\b|{_WORKER_STAMP}")

# Build talk that makes ONE part of a note unusable while its neighbours stand.
_BUILD_TALK = (r"riders? lane|which also carries|nothing clears it on rest|"
               r"not in the rules file|see the source")

# A Python literal in a player sentence. "None" is a cost, not a word.
_LITERAL = r"\b(?:None|True|False|null)\b"

# Internal names of engine hooks and typed rows ("hook speed", "row_allowed").
# Ordinary English that merely sounds like one is not listed: "Tremorsense
# pinpoints eligible creatures" is the owner's own printed rule, and dropping
# that clause took a targeting restriction away from the player.
_CODE_NAME = (r"\bhook speed\b|\brow_allowed\b|\bcandidate_allowed\b|\bblock_save\b|"
              r"\bblock_movement\b|\bblock_condition\b|\bignores_difficult\b|"
              r"\bmasked_conditions\b|\bteleport_check\b")

# A source file, the way a build record spells one.
_SOURCE_FILE = r"(?:combat|APP|tools|authority|tests|static|catalog_authority)/[\w/]+\.\w+"

# A Python identifier ("_rule", "block_movement", "riders_lane2").
_INTERNAL_NAME = r"\b\w+_[\w.]+\b"

# A build date, with or without the worker or lane stamp in front of it.
_BUILD_DATE = r"\b20\d\d-\d\d-\d\d\b"

# Printed text keeps the Bible's own words: PB and CP stay as printed
# (OLDDATAALL5WORD). No shorthand expansion happens in this cleaner.

# A capitalised word pair that cannot be a field label, so it ends an internal
# factory field without swallowing the prose that follows it.
_LABELLED_PROSE = r"(?=[A-Z][a-z]+\s+[a-z]+[,.;])"


def _drop_build_stamp(text: str) -> str:
    """Remove a build stamp in place, keeping whatever else the note said.

    "(Space, worker w2-support 2026-09-28)" is an Aspect name plus build noise,
    so only the stamp goes; a note left with nothing but punctuation goes whole.
    """
    text = re.sub(rf",?\s*{_WORKER_STAMP}", "", text, flags=re.I)
    return re.sub(r"\(\s*[,;:]?\s*\)", "", text)


def _is_citation(text: str) -> bool:
    """True when a fragment is a source file, a build date or a code name."""
    return bool(re.search(_SOURCE_FILE, text) or re.search(_INTERNAL_NAME, text)
                or re.search(_WORKER_STAMP, text, re.I))


def _rule_whose_subject_was_a_file(segment: str) -> str:
    """Rescue a rule whose written subject was the file that implements it.

    Evidence often reads "combat/ext/stone_womb.py ends it early on healing, a
    dismissal, or damage equal to 10 + the Source key modifier + PB". The file
    is the build's way of naming the subject; the rest is the rule the player
    needs, so the file goes and the predicate is left as a sentence of its own.
    Only a citation in *subject* position is rescued, a citation anywhere else
    is build talk, and a bare fragment ("hook speed") is not a rule.
    """
    match = re.match(rf"^(?:{_SOURCE_FILE}|{_INTERNAL_NAME}|{_WORKER_STAMP})[,:;]?\s+", segment, re.I)
    if not match:
        return ""
    rest = segment[match.end():].strip(" ,;:")
    words = rest.split()
    # Fewer than four words is a name, not a rule, and a tail that stops on a
    # preposition or a conjunction is a half-sentence the file was hiding.
    if len(words) < 4 or re.search(r"\b(?:in|on|at|of|to|for|with|by|from|and|or|that|which|the)$", words[-1], re.I):
        return ""
    # What is left still has to be player prose: "ignores_difficult reads the
    # rule" is the build talking about itself, not a rule with a file for a
    # subject, so nothing is rescued and the clause goes.
    if re.search(rf"{_SOURCE_FILE}|{_INTERNAL_NAME}|{_CODE_NAME}|{_BUILD_TALK}|{_BUILD_DATE}", rest):
        return ""
    # The rescued subject is "It", so a predicate that already carries its own
    # object must not read "It ends it early".
    rest = re.sub(r"^(\w+)\s+(?:it|them|its|their)\b", r"\1", rest, flags=re.I)
    return f"It {rest}"


def _owner_words(inner: str) -> list[str]:
    """The player's own words inside one parenthetical, judged a part at a time.

    A note is kept only when every part of it is about the fight. When the owner's rule and the
    build note share one bracket the parts are judged separately, so "Rest Hold,
    combat/ext/hold_still.py" keeps the ability name and loses the file, and the Stone Womb ending
    rule survives beside the file that implements it. Returns the parts, in order, for the caller to
    put back however it needs them.
    """
    kept = []
    for part in re.split(r"\s*;\s*", inner):
        part = part.strip()
        if not part:
            continue
        # A citation in subject position is the build's way of naming the
        # subject, so the whole remainder of that part is the rule and is kept
        # as one sentence: "ends it early on healing, a dismissal, or ...".
        rescued = _rule_whose_subject_was_a_file(part)
        if rescued:
            kept.append(rescued)
            continue
        # Otherwise the parts are judged one at a time, so "Rest Hold,
        # combat/ext/hold_still.py" keeps the ability name and loses the file.
        for segment in re.split(r"\s*,\s*", part):
            segment = segment.strip()
            if not segment or re.search(rf"{_DEVELOPER_NOTE}|{_BUILD_TALK}|{_BUILD_DATE}|{_CODE_NAME}", segment, re.I) \
                    or _is_citation(segment):
                continue
            kept.append(segment)
    return kept


def _keep_paren(match: re.Match[str]) -> str:
    """Keep the rule inside a parenthetical, drop only the build talk in it."""
    kept = _owner_words(match[1])
    if not kept:
        return ""
    return f" ({', '.join(kept)})"


def _drop_developer_note(text: str) -> str:
    """Remove parenthetical notes that talk about the build rather than the rule."""
    # One line at a time: a printed record is full of brackets the author did not
    # pair, and a match that could cross a line break would swallow whole
    # paragraphs of the rule between them.
    return re.sub(r"\s?\(([^()\n]*)\)", _keep_paren, text)


# A whole parenthetical, so a caller holding one note can hand it over unchanged.
_ONE_NOTE = re.compile(r"\s?\(([^()\n]*)\)")


def keep_owner_words_in_note(note: str) -> str:
    """One whole parenthetical, rebuilt from the player's own words, or "" when it held none.

    ``plain()`` judges every bracket it meets through ``_keep_paren``, so it never loses the rule
    printed next to a citation. ``combat.condition_text.plain_reading()`` reads the same evidence
    first, to lift out the duties the note hands the Game Master, and it needs the same judgement for
    the rest of the note rather than a second copy of the rules that would drift. Both callers see
    the same note, so the ability name and the rule it explains survive the file in either one.

    The note comes back with its brackets, because the caller puts it back where it was.
    """
    match = _ONE_NOTE.fullmatch(note.strip())
    if match is None:
        return ""
    kept = _owner_words(match[1])
    return f" ({', '.join(kept)})" if kept else ""


def rule_after_a_citation(clause: str) -> str:
    """The rule that followed a citation the build wrote as the clause's subject, or "".

    ``_drop_citation_clauses`` rescues it where the clause stood; ``combat.condition_text`` cuts a
    sentence at the same citation and would drop the rule with the clause, so it asks here rather
    than keeping a second copy of what counts as a rule with a file for a subject.
    """
    return _rule_whose_subject_was_a_file((clause or "").strip())


def _drop_citation_clauses(text: str) -> str:
    """Drop the clause that is about the build, not about the creature.

    Clause by clause, and line by line: a printed record is a list of fields, so
    filtering the whole text as one run of sentences would also collapse its line
    structure, and dropping a whole line would throw away the rule printed next
    to the note. A clause that names a source file or an internal row name is
    build talk and goes; the rest of the line stays exactly where it was.
    """
    kept = []
    for line in text.splitlines():
        # Split on the author's own punctuation, keeping the separator, so a
        # line that loses nothing is rejoined exactly as it was written.
        parts = re.split(r"([.;:])\s+", line)
        clauses, dropped = [], False
        for index in range(0, len(parts), 2):
            clause = parts[index]
            if re.search(_SOURCE_FILE, clause) or re.search(_WORKER_STAMP, clause, re.I) \
                    or re.search(_CODE_NAME, clause):
                # A clause that lost its file may still be a rule whose subject
                # was that file, so the rule is rescued where it stood before
                # the clause goes.
                rescued = _rule_whose_subject_was_a_file(clause.rstrip(";,"))
                clause = rescued if rescued else ""
            elif re.search(rf"{_BUILD_TALK}|{_BUILD_DATE}|GM-only\b", clause, re.I):
                # "riders lane 4, 2026-09-29" is build bookkeeping, not a rule.
                clause = ""
            if not clause.strip():
                dropped = True
                continue
            clauses.append((clause.rstrip(), parts[index + 1] if index + 1 < len(parts) else ""))
        if clauses:
            # Dropping a clause takes its neighbour's ";" with it: what is left
            # has to end a sentence, not trail off into one. A line that loses
            # nothing is rejoined exactly as the owner wrote it, so a ";" the
            # author chose still reads as the author wrote it. A ":" is kept
            # either way, because a label that introduces the rule is doing its
            # job, and only a ";" this code replaced capitalises what follows.
            words, capitalise = [], False
            for clause, separator in clauses:
                if dropped and separator == ";":
                    words.append(clause + ".")
                    capitalise = True
                    continue
                if capitalise and clause[:1].islower():
                    clause = clause[0].upper() + clause[1:]
                capitalise = False
                # The separator stays glued to the clause it ended, so a label
                # like "Cost:" is still one word for the readers that come
                # after this one.
                words.append(clause + separator)
            kept.append(" ".join(words).rstrip())
    return "\n".join(kept)


def _drop_factory_fields(text: str) -> str:
    """Remove internal build-routing fields, wherever they sit in a record."""
    # Constructed records carry a labelled, indented identity block before
    # their rules. Preserve that block in source evidence, never in player text.
    text = re.sub(r"(?im)^Record identity:[ \t]*\n(?:[ \t]+[^\n]*(?:\n|$))+", "", text)
    # The generic field-to-sentence projection may already have transformed
    # the Action Type portion of this internal duplicate header.
    text = re.sub(r"(?im)^Canonical Use this as[^\n]*(?:\n|$)", "", text)
    names = "|".join(re.escape(name) for name in FACTORY_FIELDS)
    following = "|".join(re.escape(name) for name in _PRINTED_LABELS)
    pattern = re.compile(
        rf"(?:{names}):[^\n]*?(?=(?:{following})\s*:|\n|$|{_LABELLED_PROSE})", re.I)
    return pattern.sub("", text)


def _drop_scaling_lookup(text: str) -> str:
    """Remove a run of "CL 1-4: 1d8. CL 5-10: 2d8" band lookups.

    Fight log only -- see ``log_text``. On a printed card the same table is the
    rule the ability deals, not a lookup, and a card that says "deal the damage
    below" has to show what "below" is.
    Only a run of two or more bands is removed, so "CL 11 or higher" survives,
    and the label introducing the run goes with it, so no "Damage:" is left
    pointing at nothing.
    """
    band = r"(?:CL\s*)?\d+\s*[-\u2013]\s*\d+\s*:\s*[^\n.;]*"
    # "Damage:" introduces a band run in printed cards too, so it leaves with it.
    labels = "|".join(re.escape(name) for name in _PRINTED_LABELS + ("Damage",))
    out, removed = re.subn(rf"(?:(?:{labels})\s*:\s*)?(?:{band}\s*\.?\s*){{2,}}", "", text)
    if not removed:
        return out
    # A pointer to the run just removed ("the damage below", "listed below")
    # now points at nothing, so the pointer goes and the noun stays: "deal the
    # damage below" reads as "deal the damage".
    out = re.sub(r"\s*(?:shown|listed|given|set out|printed|provided)?\s*"
                 r"(?:in|on)\s+(?:the\s+)?(?:table\s+|list\s+|row\s+)?below\b", "", out, flags=re.I)
    return re.sub(r"\s+below\b", "", out, flags=re.I)


def _fix_glued_labels(text: str) -> str:
    """Separate a field label glued to the word before it.

    Typed data has produced "Cost: NoneConcentration: Not required" and
    "Duration: 1 minuteConcentration: Required"; a player reads one run-on word.
    """
    labels = "|".join(re.escape(name) for name in _PRINTED_LABELS)
    return re.sub(rf"(?<=[a-z0-9])(?=(?:{labels})\s*:)", ". ", text)


def collapse_doubled(text: str) -> str:
    """Remove an immediately repeated word ("damage damage", "the the").

    Two guards keep this off real rule text. A compound name is not a doubled
    word: in "Five-Venom Venom Effects" the first Venom belongs to the name, so
    only a word that starts a phrase can be doubled. And "had had" is correct
    English, so it is left alone.
    """
    return re.sub(r"(?<![\w/-])(?!had\b)([A-Za-z]{2,})(?:\s+\1\b)+", r"\1", text, flags=re.I)


def clean(text: Any) -> str:
    """Remove build detail and jargon, keeping the rule and its line structure.

    One implementation for every player-facing builder; see the module docstring
    for the callers. Markdown emphasis is dropped, so callers can keep their own
    sentence assembly.
    """
    return _clean_string(str(text or ""))


@lru_cache(maxsize=4096)
def _clean_string(out: str) -> str:
    """Pure cleanup keyed by the entire input string, never an actor or rule ID.

    Normalize at the public boundary so mutable/unhashable inputs keep working
    and changes to their rendered text cannot reuse an old answer. Only immutable
    strings are retained; changed printed rules naturally have different keys.
    """
    return _clean_body(display_text(out))


@lru_cache(maxsize=4096)
def _source_string(out: str) -> str:
    """The same cleanup without a reviewed whole-record display replacement.

    A condition chip's catalogue entry must quote the owner's printed rule. The
    reviewed cards reorder and relabel that rule for a button, so
    resolving the whole record through them here would make the hover drift from
    the text it says it quotes. Owner evidence replacements are still resolved by
    their own callers; this path only removes build detail from the printed text.
    """
    return _clean_body(out)


def _clean_body(out: str) -> str:
    """Clean one already-resolved string; shared by ``_clean_string``/``_source_string``."""
    from factory_authoring.player_rules import drop_markup

    out = re.sub(r"^#+\s*", "", out, flags=re.M)
    # Markdown first: a printed field can be bolded, as in "**Cost:** None",
    # and every rule below has to see the label and its value as the player does.
    out = drop_markup(out)
    out = re.sub(r"<[^>]+>", "", out)
    out = re.sub(r"\(owner[^)]*\)", "", out)
    # A source file the build wrote in parentheses or after a comma is build talk.
    out = re.sub(rf"\s*\(\s*{_SOURCE_FILE}\s*\)", "", out)
    out = re.sub(rf"[,;]?\s*{_SOURCE_FILE}\b", "", out)
    out = _drop_factory_fields(out)
    out = _drop_build_stamp(out)
    out = _drop_developer_note(out)
    out = _drop_citation_clauses(out)
    out = _fix_glued_labels(out)
    # A Python literal where a player needs a word.
    out = re.sub(rf"(Cost:\s*){_LITERAL}\b", r"\1no cost", out)
    out = re.sub(rf"(Duration:\s*){_LITERAL}\b", r"\1unlimited", out)
    out = collapse_doubled(out)
    out = re.sub(r"[ \t]{2,}", " ", out)
    out = re.sub(r"\s+([,.;:])", r"\1", out)
    # The owner's own line structure is kept verbatim, indentation and blank
    # lines included: an indented line in a printed rule is content, not
    # formatting, and plain() joins everything for the single-paragraph
    # surfaces that do not care.
    return out.strip()


def ends_sentence(text: str) -> bool:
    """Recognize terminal punctuation inside closing quotes and brackets."""
    return text.rstrip(")]\"”’'").endswith((".", "!", "?", ":"))


def one_paragraph(text: str) -> str:
    """Keep a sentence boundary when folding nonempty display lines into prose."""
    lines = [" ".join(line.split()) for line in text.splitlines() if line.strip()]
    for index, line in enumerate(lines[:-1]):
        if not ends_sentence(line):
            lines[index] = line.rstrip(";,") + "."
    return " ".join(lines)


def plain(text: Any) -> str:
    """clean() with the record's line structure joined into one paragraph.

    Hovers and log lines are single paragraphs; use clean() where a caller
    builds its own list of lines and wants them kept apart.
    """
    return _plain_string(str(text or ""))


@lru_cache(maxsize=4096)
def _plain_string(text: str) -> str:
    return one_paragraph(_clean_string(text))


def source_plain(text: Any) -> str:
    """``plain`` for a printer's quote: the owner's printed words, not a player card.

    Used where a surface promises to quote the printed source (a condition chip's
    catalogue entry), so a reviewed card projection cannot silently reorder or
    relabel the rule. The same build-detail cleanup applies; only the whole-record
    reviewed-card replacement is skipped.
    """
    return _source_plain_string(str(text or ""))


@lru_cache(maxsize=4096)
def _source_plain_string(text: str) -> str:
    return one_paragraph(_source_string(text))


def log_text(text: Any) -> str:
    """clean() plus the one suppression that belongs to the fight log alone.

    A run of Cultivation Level damage bands is a lookup on a card and a rule in
    a log the player cannot roll, so ``history_text.rider_text`` and the battle
    log use this and every hover, card and reference catalogue uses ``clean``.
    """
    return _drop_scaling_lookup(clean(text))


def log_plain(text: Any) -> str:
    """log_text() as the single paragraph a log line is."""
    return one_paragraph(log_text(text))


def reading(text: Any) -> str:
    """A condition-pill hover: clean, plain, and never addressed to the GM.

    ``all_conditions`` falls back to the engine's raw evidence sentence for
    keys with no hand-written reading. That sentence cites the file that typed
    the condition and sometimes an internal row name, so it is cleaned here
    before it can reach the table.
    """
    return plain(text)


def source_reading(text: Any) -> str:
    """``reading`` for a printer's quote: cleaned evidence, without a card reflow."""
    return source_plain(text)
