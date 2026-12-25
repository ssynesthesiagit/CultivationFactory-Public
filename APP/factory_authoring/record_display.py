"""Read-only record presentation for combat hovers, sheets and builder responses.

All three consumers use record_display; compilation and saved
evidence retain their full text. File identities invalidate the small lazy cache
when the owner edits display wording during play.
"""
from functools import lru_cache
from pathlib import Path
import re

from rule_files import rule_json

from .player_rules import (build_player_text, card_default_text, display_prose, project_player_card,
                           render_player_card)

DATA = Path(__file__).resolve().parents[1] / "authority/typed_mechanics"
# What a sheet says for a record the game no longer has.
OLDER_VERSION_LINE = "Made with an older version of the game."


@lru_cache(maxsize=1)
def _catalogue(data):
    rules = rule_json(data / "rules_text.json")
    names = {}
    for key, text in rules.items():
        title = re.sub(r"^#+\s*|\*\*", "", text.splitlines()[0] if text else "")
        title = re.sub(r"^CL\s*\d+\s*[-—–]\s*", "", title)
        names.setdefault(_words(title), []).append(key)
    return rules, names, rule_json(data / "record_sections.json")


def _words(text):
    return " ".join(re.findall(r"[a-z0-9]+", text.casefold()))


def _rule_section(text, name):
    """Return a uniquely named section, or None for an absent or ambiguous heading."""
    headings = [(m.start(), len(m[1]), _words(m[2])) for m in
                re.finditer(r"(?m)^(#{1,6})\s+(.+)$", text)]
    wanted = _words(name)
    matches = [(start, depth) for start, depth, title in headings
               if wanted and (title == wanted or title.startswith(wanted + " "))]
    if len(matches) != 1:
        return None
    start, depth = matches[0]
    end = next((pos for pos, level, _ in headings if pos > start and level <= depth), len(text))
    return text[start:end].strip()


def rule_section(text, name):
    """Select one uniquely named heading including upgrades, never its siblings."""
    section = _rule_section(text, name)
    return text if section is None else section


def _inline_option(text: str, option: str) -> str:
    """Scope a uniquely named rider in a printed inline Choose-one list.

    Retain the surrounding trigger, cost and limits. Ambiguous labels keep the
    original text; this never generates mechanics from prose.
    """
    match = re.search(r"(?:Then\s+)?choose one(?: rider| effect)?:\s*([^\n]+)", text, re.I)
    if not match:
        return text
    options, dot, rest = match[1].partition(". ")
    parts = re.split(r";\s*(?:or\s+)?", options)
    if len(parts) < 2:
        return text
    def words(value: str) -> set[str]:
        value = re.sub(r"\bft\b", "feet", value.casefold())
        return set(re.findall(r"[a-z]+|\d+", value)) - {"no", "the", "a", "or", "on", "off"}
    wanted = words(option)
    scores = [len(wanted & words(part)) for part in parts]
    best = max(scores)
    if not best or scores.count(best) != 1:
        return text
    selected = parts[scores.index(best)].strip().rstrip(".") + "."
    context = text[:match.start()] + (rest if dot else "") + text[match.end():]
    return selected + "\n\n" + context.strip()


def _selected_evidence(text, evidence):
    """Scope an explicitly labelled multiline choice, retaining trigger/cost/save context."""
    lines = text.splitlines()
    start = next((i for i, line in enumerate(lines) if re.search(r"Choose one:\s*$", line)), None)
    if start is None:
        return text
    end = next((i for i in range(start + 1, len(lines)) if re.match(
        r"^(?:Successful Save|Success|Miss|Hit|Duration|Limit|Use limit):", lines[i])), len(lines))
    # Repeated identical evidence is one displayed clause, not an ambiguity.
    matches = list(dict.fromkeys(line for line in lines[start + 1:end]
                                 if _words(line) == _words(evidence)))
    if len(matches) != 1:
        return text
    selected = matches[0]
    qualifier = lines[start].rsplit("Choose one:", 1)[0].strip()
    selected = re.sub(r"^\s*[-*•]\s+", "", selected).rstrip(";")
    return "\n".join([" ".join(part for part in (qualifier, selected) if part),
                      *lines[:start], *lines[end:]])


def record_display(record, section="", *, fallback="", feature_section=""):
    """One display source: clarified text from the printed record; Rules collapsed.

    A selected named subsection retains only its own reviewed choice bullets
    (including nested upgrades). No new wording or mechanical values are inferred.
    Returns None for non-records so native controls keep their own instructions.
    """
    if not record and not fallback:
        return None
    display = _record_display(DATA, str(record or ""), str(section or ""), str(feature_section or ""))
    if display or not fallback:
        return display
    clarified = display_prose(fallback)
    title, separator, body = clarified.partition("\n")
    card = {"title": title if separator else "", "summary": body if separator else title, "facts": [], "groups": {}, "rules": fallback}
    return {"record_id": str(record or ""), "text": card_default_text(card), "facts": [], "title": card["title"], "html": render_player_card(card)}


@lru_cache(maxsize=8192)
def _record_display(data, record, section, feature_section):
    rules, names, sections = _catalogue(data)
    if record not in rules:
        matches = names.get(_words(record), []) if record else []
        if len(matches) != 1:
            return None
        record = matches[0]
    printed = rules[record]
    # The card is projected from the printed (Bible) text on every read; no
    # stored clarified copy is kept.
    try:
        clarified = build_player_text({record: printed})["records"][record]
    except ValueError:
        clarified = display_prose(printed)
    # A rule printed as one bullet, "- Name (cost): text" or "1. Name: text", is headed by its name, not by the section it opens.
    lone, own = re.fullmatch(r"(?:CL ?\d+.*? — )?(?!- |\d+\. )(.+)\n((?:-|\d+\.) ([^:(\n]+)[^:\n]*: .+)", clarified), _words(record)
    if lone and (_words(lone[3]) in own or _words(lone[1]) not in own):
        clarified = lone[2]
    clarified = re.sub(r"\A(?:-|\d+\.) ([^:(\n]+?)(?: \((.+?)\))?: ", lambda m: "\n".join(filter(None, m.groups())) + "\n", clarified)
    card = project_player_card(clarified, printed)
    # A section name is a printed heading, not an internal effect/condition id.
    section, _, evidence = section.partition(" — ")
    section = section.strip()
    section = re.sub(r"\s*\((?:Concentration|Persistent|\d+ CP)\)$", "", section)
    # Unnamed choices use explicit label -> printed-clause provenance, never
    # word-overlap guesses. The same clause identifies its reviewed Choices bullet.
    evidence = sections.get(record, {}).get(section, evidence)
    scoped = _rule_section(printed, section) if section else None
    if scoped is None and feature_section:
        feature_scoped = _rule_section(printed, feature_section)
        if feature_scoped is not None and feature_scoped != printed:
            section, scoped = feature_section, feature_scoped
    if scoped is None:
        scoped = printed
    if scoped != printed:
        headings = [_words(m) for m in re.findall(r"(?m)^#+\s+(.+)$", scoped)]
        chosen = [item for items in card["groups"].values() for item in items
                  if _words(item.partition(":")[0]) in headings and ":" in item]
        if card["reviewed"] and chosen:
            card = {**card, "title": scoped.splitlines()[0].lstrip("# "),
                    "summary": chosen[0].partition(":")[2].strip(), "facts": [],
                    "groups": {"Effect": chosen[1:]} if len(chosen) > 1 else {},
                    "rules": scoped}
        else:
            # Clarified headings preserve the printed names even without Markdown.
            names = re.findall(r"(?m)^#+\s+(.+)$", printed)
            start_name = re.findall(r"(?m)^#+\s+(.+)$", scoped)[0]
            start = next((i for i, line in enumerate(clarified.splitlines())
                          if _words(line) == _words(start_name)), None)
            if start is not None:
                lines = clarified.splitlines()[start:]
                siblings = set(names) - set(re.findall(r"(?m)^#+\s+(.+)$", scoped))
                end = next((i for i, line in enumerate(lines[1:], 1) if line in siblings), len(lines))
                clarified = "\n".join(lines[:end]).strip()
            card = {**card, "title": start_name, "summary": clarified.partition("\n")[2].strip(),
                    "facts": [], "groups": {}, "rules": scoped}
    elif section:
        choices = card["groups"].get("Choices", [])
        chosen = [item for item in choices if _words(item.partition(":")[0]) == _words(section)
                  or (evidence and _words(item) == _words(evidence))]
        if chosen:
            siblings = [_words(item.partition(":")[0]) for item in choices if item not in chosen and ":" in item]
            printed = "\n".join(line for line in printed.splitlines() if not any(
                _words(line.replace("**", "").lstrip("- ").partition(":")[0]) == name for name in siblings))
            card = {**card, "title": f"{card['title']}: {section}",
                    "groups": {**card["groups"], "Choices": chosen},
                    "rules": _selected_evidence(printed, evidence) if evidence else printed}
        elif not card["reviewed"]:
            scoped = _selected_evidence(clarified, evidence) if evidence else _inline_option(clarified, section)
            card = {**card, "summary": scoped.replace(card["title"] + "\n", "", 1) if scoped != clarified else clarified.partition("\n")[2].strip(),
                    "facts": [], "groups": {}, "rules": _selected_evidence(printed, evidence) if evidence else _inline_option(printed, section)}
    elif not card["reviewed"]:
        # Unreviewed records show the clarified wording losslessly, not an
        # automatically invented overview. CLARITYPRO2 owns their future cards.
        card = {**card, "summary": clarified.partition("\n")[2].strip() if "\n" in clarified else clarified,
                "facts": [], "groups": {}}
    return {"record_id": record, "text": card_default_text(card), "facts": [list(pair) for pair in card["facts"]], "title": card["title"],
            "html": render_player_card(card)}


def _printed_opening(choice):
    """The printed opening of a creation choice that is a whole section: an Aspect, Path, Subpath or Tradition."""
    from non_aspect_authority.subpath_excerpts import bible_opening_at_line, subpath_excerpt

    kind = choice.get("content_type") if "choice_id" in choice else None
    if kind in ("subpath", "spirit_tradition"):
        return subpath_excerpt(choice["choice_id"])  # the Subpath catalog already holds exactly the opening
    if kind == "aspect":
        path, line = choice["source_reference"]["source_path"], choice["source_reference"]["source_line"]
    elif kind == "path":
        place = choice["ns1r_authority"]["source"]
        path, line = place["corpus_path"], place["line_start"]
    else:
        return None
    return bible_opening_at_line(path.removeprefix("authority/bible/"), line)


def _opening_card(record_id, opening):
    """An opening is shown whole and held once: no plain copy beside the HTML and nothing under Rules."""
    title, _, body = display_prose(opening).partition("\n")
    card = {"title": title, "summary": body.strip(), "facts": [], "groups": {}, "rules": ""}
    return {"record_id": record_id, "html": render_player_card(card)}


def present_records(value):
    """Decorate response copies only; builder choices and library entries share this seam."""
    if isinstance(value, list):
        return [present_records(item) for item in value]
    if not isinstance(value, dict):
        return value
    out = {key: present_records(item) for key, item in value.items()}
    if opening := _printed_opening(value):
        out["player_card"] = _opening_card(value["choice_id"], opening)
        return out
    display = next((display for key in ("record_id", "candidate_record_id", "base_ability_id",
                    "canonical_talent_id", "preserved_legacy_id", "choice_id", "id")
                    if value.get(key) and (display := record_display(value[key]))), None)
    if not display:
        text = next((value.get(key) for key in ("player_rules_text", "full_description", "short_description", "description")
                     if isinstance(value.get(key), str) and value[key]), "")
        if text:
            display = record_display("", fallback=text)
    if display:
        out["player_card"] = display
    return out
