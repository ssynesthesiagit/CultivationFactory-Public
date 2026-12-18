from __future__ import annotations

import argparse
import hashlib
import json
import re
import unicodedata
from collections import Counter, defaultdict
from copy import deepcopy
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Iterable

from catalog_authority.aspect_identity import (
    ASPECT_ID_PREFIX, UnknownAspectLabel, aspect_display_label, resolve_aspect_id, aspect_heading_label, talent_identity_name,
)
from non_aspect_authority.subpath_excerpts import BibleEntry, bible_entries, bible_entry_by_name, bible_line_span, bible_section, bible_sections, resolve_bible
from tools.aspect_terms import aspect_terms


SCHEMA = "Tianxia.CAT3.CanonicalCatalogAuthority.v1"
COMPILER_VERSION = "CAT3-BIBLE-R1"
BIBLE_REL_DIR = "authority/bible"
FACTORY_SHA256 = "0e4ddc4a15d7"
SOURCE_PACK = "Tianxia Bible (pinned)"
SOURCE_VERSION = "2026-12-05T22:30:57Z"
EXPECTED_ASPECTS = 85
CAT3_SOURCE_DIR = Path(__file__).resolve().parent / "source"
INSIGHT_GROUPING_INVENTORY_PATH = CAT3_SOURCE_DIR / "INSIGHT_GROUPING_INVENTORY.json"
ASPECT_BOOK_PREFIX = "02_aspects_of_the_dao/"
INSIGHT_BOOK_PREFIX = "05_cultivation_insights/"
REALM_ENTRY_CL = {"Mortal": 1, "Foundation": 5, "Core Formation": 10, "Nascent Soul": 15, "Immortal": 20}
NONCANONICAL_LABELS = {
    "Chains / Meridian": ("content_family_label", "Chains"),
    "Chakra Imbuement": ("generated_coverage_grouping", "Imbuement"),
    "Chakra Universal": ("generated_coverage_grouping", None),
    "Drain": ("route_label", None),
    "Fencing": ("alias", "The Piercing Needle"),
    "Harvesting-Gathering": ("alias", "Harvesting Gathering"),
    "Phasing": ("route_label", None),
    "Predator": ("route_label", None),
    "Pressure Points / Meridian": ("content_family_label", "Pressure Points"),
    "Universal": ("generated_coverage_grouping", None),
    "Universal C09": ("generated_coverage_grouping", None),
    "Universal Martial": ("generated_coverage_grouping", None),
    "Vitality": ("route_label", None),
}

# Generic authored section grammar. These are semantic section families, not a
# six-record blacklist. Descendants of blocker sections are never selectable.
STRUCTURAL_EXACT = {
    "cultivation insights", "path synergies", "aspect synergies", "automation notes",
    "path expression", "path expression notes", "character sheet notes", "player notes",
    "weapon catalogue", "weapon catalog", "weapon profiles", "axe profiles",
    "armor traditions", "source traditions", "axe traditions", "legal weapon profiles",
    "optional mechanical insights", "training", "realm evolutions", "realm progression",
    "domain talents", "realm evolution talents", "base aspect abilities", "aspect boundaries",
    "aspect boundary", "aspect sentence", "talent tags", "rules baseline",
    "player facing rules", "strategic project seeds", "forged technique examples",
    "realm feature", "nascent soul form", "domain", "limitations", "limitation",
    "benefit", "benefits", "drawback", "drawbacks", "failed save", "successful save",
    "failed initial save", "successful initial save", "object barrier or effect",
    "creature", "allies", "enemies", "you", "you and allies",
}
STRUCTURAL_CONTAINS = (
    "drawbacks and variant", "optional cultivation variant", "cultivation variants", "secret inheritance",
    "variant scriptures", "path synerg", "aspect synerg", "cultivation insight",
    "automation note", "acquisition guidance", "talent acquisition", "training rules",
    "save dc", "key ability", "realm feature", "realm evolution", "realm progression",
    "weapon catalogue", "weapon catalog", "character sheet note", "path expression note",
    "formation anchors", "source limitations", "player notes", "cross-aspect notes",
    "crafting results", "refinement results", "infection effects", "maintaining fate effects",
    "objects cover and targeting", "barrier domain", "barriers domains",
)
STRUCTURAL_PREFIXES = (
    "you and allies", "allies", "enemies when", "creature make", "object or barrier deal",
    "object barrier or effect", "failed save", "successful save", "benefits", "benefit",
)
ACCESS_FIELD_RE = re.compile(
    r"(?i)^(?:classification|talent\s+type|access(?:\s+category)?|inheritance\s+type)\s*:\s*(.+?)\s*$"
)
PREREQUISITE_LABEL_RE = re.compile(r"(?i)^(?:prerequisites?|requirements?|requires?|available\s+at)$")
# Authored fields are tokenized before prerequisite extraction. Several source
# rows append a following field without a newline (and sometimes without
# whitespace, e.g. ``CL 5+Augment - 1 CP``).
STRUCTURED_FIELD_LABELS = (
    "Compatible Proposition", "Prerequisites", "Prerequisite", "Requirements", "Requirement",
    "Available at", "Action Type", "Use Limit", "Saving Throw", "Attack Roll", "Cultivation Cost",
    "Activation Cost", "Augment", "Requires", "Trigger", "Target", "Targets", "Cost", "Range",
    "Area", "Duration", "Effect", "Frequency", "Special", "Limit", "Upkeep", "Recovery",
)
STRUCTURED_FIELD_RE = re.compile(
    r"(?i)(?<![a-z0-9])(?P<label>" + "|".join(
        re.escape(label).replace(r"\ ", r"\s+") for label in sorted(STRUCTURED_FIELD_LABELS, key=len, reverse=True)
    ) + r")\s*(?P<separator>:|[-–—])\s*"
)
REALM_RE = re.compile(r"(?i)\b(Mortal|Foundation|Core\s+Formation|Nascent\s+Soul|Immortal)\s+Realm\b")
CL_RE = re.compile(r"(?i)\bCL\s*(\d+)\s*(?:\+|or\s+(?:higher|above)|and\s+(?:higher|above))?")


def canonical_bytes(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()

def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(canonical_bytes(value))


def _read_json_file(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Unable to read CAT3 authority input {path}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"CAT3 authority input must be an object: {path}")
    return value


def _component_slug(value: str) -> str:
    return re.sub(r"[^A-Z0-9]+", "_", unicodedata.normalize("NFKD", value).upper()).strip("_")


def _bible_pin(source_root: Path) -> tuple[str, str, dict[str, str]]:
    """The pinned Bible id, stamp and file digests from authority/bible/PIN.txt."""
    lines = (source_root / BIBLE_REL_DIR / "PIN.txt").read_text(encoding="utf-8").splitlines()
    pin_id, stamp = lines[0].split()[:2]
    pinned = {}
    for line in lines[1:]:
        if line.strip():
            digest, relative = line.split("  ", 1)
            pinned[relative] = digest
    return pin_id, stamp, pinned


def _bible_provenance(
    pin: tuple[str, str, dict[str, str]],
    rel_path: str,
    section: str,
    line_start: int,
    line_end: int,
    span_sha256: str,
    *,
    column: int = 1,
) -> dict[str, Any]:
    pin_id, stamp, pinned = pin
    return {
        "source_pack": pin_id,
        "source_version": stamp,
        "source_path": f"{BIBLE_REL_DIR}/{rel_path}",
        "source_section": section,
        "source_anchor": f"line:{line_start}:column:{column}",
        "source_line": line_start,
        "source_column": column,
        "source_line_start": line_start,
        "source_line_end": line_end,
        "source_file_sha256": pinned[rel_path],
        "source_authority_sha256": pinned[rel_path],
        "source_context_sha256": span_sha256,
        "source_matrix_record_commitment_sha256": None,
    }


def _clean_headed_name(raw: str) -> tuple[str, str | None]:
    """(name, qualifier) from a printed heading: drop italic tags, keep a plain qualifier."""
    title = raw.strip()
    qualifier: str | None = None
    match = re.match(r"^(.+?)\s*\(([^()]*)\)\s*(?:\*.*)?$", title)
    if match and "*" not in match.group(2):
        title = match.group(1).strip().rstrip("*").strip()
        qualifier = match.group(2).strip() or None
    else:
        title = re.sub(r"\s*\*.*$", "", title).strip()
    return title, qualifier


TRAILING_NAME_TAG_RE = re.compile(r"\s*\(([^()]*)\)\s*\*?\s*$")


def split_name_tag(name: str) -> tuple[str, str | None]:
    """(display name, printed tag) for one card name.

    A card's printed heading or bold lead has one trailing parenthesized tag,
    italic or plain ("Beast Tamer *(Tamer, Coercive)*", "Lava Spit (Action,
    15-ft cone, 1 CP)"). The display name is the text before that tag; the
    tag keeps its parentheses and loses only markdown emphasis.
    """
    match = TRAILING_NAME_TAG_RE.search(name)
    if not match:
        return name, None
    tag = match.group(1).replace("*", "").strip()
    stem = name[:match.start()].strip().rstrip("*").strip()
    if not tag or not stem:
        return name, None
    return stem, f"({tag})"


def _split_combined_names(name: str) -> list[str]:
    """Split a combined printed lead ("A / B", "A & B", "A, B") into its names."""
    parts = re.split(r",?\s+(?:&|/)\s+", name.strip().strip("*").strip())
    names: list[str] = []
    for part in parts:
        names.extend(head.strip() for head in part.split(",") if head.strip())
    return [item.strip().strip("*").strip() for item in names if item.strip()]


def _prerequisite_from_lines(lines: list[str]) -> str | None:
    """Prerequisite text from an entry's first lines, as the Bible reader reads it."""
    body_lines = lines[1:] if lines and lines[0].lstrip().startswith("#") else lines
    probes: list[str] = []
    for line in body_lines:
        if line.strip():
            probes.append(line)
        if len(probes) >= 2:
            break
    for line in probes:
        match = re.match(r"\s*\*\*Prerequisite:\*\*\s*(.*)$", line) or re.match(r"\s*Requires:\s*(.*)$", line)
        if match:
            text = match.group(1).strip()
            cuts = [index for index in (text.find(" | "), text.find(" · ")) if index != -1]
            if cuts:
                text = text[: min(cuts)].strip()
            return text or None
    return None


def _bible_clause(
    pin: tuple[str, str, dict[str, str]], entry: BibleEntry, *, suffix: str,
    scope_basis: str, body: str, raw_text: str,
) -> dict[str, Any]:
    """One prerequisite clause citing one printed Bible span of an entry."""
    return {
        "clause_id": f"bible-prerequisite{suffix}:{entry.rel_path}:{entry.line_start}:{entry.entry_sha256[:12]}",
        "source_field_id": f"bible-prerequisite{suffix}-field:{entry.rel_path}:{entry.line_start}:{entry.entry_sha256[:12]}",
        "source_field_raw_text": raw_text,
        "source_field_label": "Prerequisite",
        "source_field_partition": 1,
        "label": "Prerequisite",
        "scope": "acquisition",
        "scope_basis": scope_basis,
        "raw_text": raw_text,
        "body": body,
        "source_provenance": _bible_provenance(
            pin, entry.rel_path, entry.name, entry.line_start, entry.line_end, entry.entry_sha256,
        ),
    }


def _bible_prerequisite_clause(
    pin: tuple[str, str, dict[str, str]], entry: BibleEntry,
) -> dict[str, Any] | None:
    """One prerequisite clause from a Bible entry's printed Prerequisite line.

    The printed line is the whole prerequisite authority for the talent:
    no printed line means no clause (see OLDDATAOD21PREREQ).
    """
    printed = entry.prerequisite
    if not printed:
        return None
    # A digit-led parenthetical in the printed line is a cost rider on the
    # prerequisite (the fate talents' Heaven's Notice bracket), not
    # prerequisite text: it stays in raw_text, out of the clause body, so
    # the clause's CL span is always minimum_cl.
    body = re.sub(
        r"\s*\(([^()]*)\)",
        lambda match: "" if re.match(r"\s*\+?\d", match.group(1)) else match.group(0),
        printed,
    )
    body = re.sub(r"\s+", " ", body).strip().rstrip("*").strip()
    if not body:
        return None
    return _bible_clause(
        pin, entry, suffix="", scope_basis="printed_bible_prerequisite_line",
        body=body, raw_text=f"Prerequisite: {printed}",
    )


def _minimum_cl_from_prerequisite(text: str | None) -> int | None:
    if not text:
        return None
    match = re.search(r"(?i)\bCL\s*(\d+)\s*\+?", text)
    if match:
        return int(match.group(1))
    for word, level in (("Immortal", 20), ("Nascent Soul", 15), ("Core Formation", 10), ("Foundation", 5)):
        if re.search(rf"(?i)\b{re.escape(word)}\b", text):
            return level
    return None


_BULLET_LEAD_RE = re.compile(r"^([ \t]*)- \*\*(.+?)(?:[:.]\*\*|\*\*[:.])")
_USAGE_ACTION_STARTS = (
    "bonus action", "free action", "no action", "magic action", "action", "reaction",
    "passive", "procedure", "ritual procedure", "object interaction", "interact", "replace ",
)


def _bible_lead_candidates(name_part: str) -> list[str]:
    """Printed forms of one lead, as the Bible reader reads them (whole, &-parts, split names)."""
    whole = name_part.strip().strip("*").strip()
    parts = re.split(r",?\s+(?:&|/)\s+", whole)
    out: list[str] = []
    for cand in [whole, *parts, *(head.strip() for part in parts for head in part.split(",") if head.strip())]:
        cand = cand.strip().strip("*").strip()
        if cand and cand not in out:
            out.append(cand)
    return out


def _printed_lead_forms(name_part: str) -> set[str]:
    """Name forms a printed heading/bullet lead carries: whole, &-/,/comma parts, colon and dash parts."""
    forms: set[str] = set()

    def add(text: str) -> None:
        for cand in _bible_lead_candidates(text):
            forms.add(cand)
            for part in cand.split(":", 1) if ":" in cand else ():
                forms.update(_bible_lead_candidates(part.strip()))
            for dash in (" — ", " – "):
                if dash in cand:
                    for part in cand.split(dash):
                        forms.update(_bible_lead_candidates(part.strip()))

    add(name_part)
    return {form for form in forms if form.strip()}


def _printed_name_forms(
    source_root: Path, pin: tuple[str, str, dict[str, str]],
    base_components: dict[str, dict[str, Any]],
) -> dict[str, list[tuple[str, str, int]]]:
    """Index of printed talent/base-ability name forms by normalized name.

    Hits are (rel_path, printed form, line). Sources are entry names, heading
    and bullet lead forms, and printed base-ability component names in the
    Book 2 aspect files only; loose body words are never indexed.
    """
    forms: dict[str, list[tuple[str, str, int]]] = {}

    def register(rel_path: str, form: str, line: int) -> None:
        key = normalize(form)
        if key:
            forms.setdefault(key, []).append((rel_path, form, line))

    aspect_files = [
        relative for relative in sorted(pin[2])
        if relative.startswith(ASPECT_BOOK_PREFIX) and not Path(relative).name.startswith("00_")
    ]
    for rel_path in aspect_files:
        for entry in bible_entries(rel_path):
            register(rel_path, entry.name, entry.line_start)
        text = (source_root / BIBLE_REL_DIR / rel_path).read_text(encoding="utf-8")
        for line_number, line in enumerate(text.splitlines(), 1):
            heading = re.match(r"^#{2,3}\s+(.+?)\s*$", line)
            bullet = None if heading else re.match(r"^\s*- \*\*(.+?)(?:[:.]\*\*|\*\*[:.])", line)
            lead = heading.group(1) if heading else (bullet.group(1) if bullet else None)
            if lead is None:
                continue
            name_part, _inside, _italic = _bible_lead_parts(lead)
            for form in _printed_lead_forms(name_part):
                register(rel_path, form, line_number)
    for info in base_components.values():
        for component in info["components"]:
            register(info["rel_path"], component["component_name"], component["source_global_line_start"])
    return forms


def _match_printed_name(
    forms: dict[str, list[tuple[str, str, int]]], name: str, own_rel_path: str | None,
) -> tuple[str, str, int] | None:
    """One printed-name hit for a span: own aspect file first, then the rest of Book 2."""
    hits = forms.get(normalize(name), [])
    if own_rel_path:
        own = [hit for hit in hits if hit[0] == own_rel_path]
        if own:
            return own[0]
    return hits[0] if hits else None


def _bible_lead_parts(text: str) -> tuple[str, str | None, bool]:
    """Split a lead/heading into name text, trailing parenthetical, italic-paren flag (as the Bible reader)."""
    stripped = text.strip()
    match = re.match(r"^(.*?)\s*(\*?\(.*\)\*?)\s*$", stripped)
    if not match:
        return stripped, None, False
    segment = match.group(2)
    inside = segment[segment.index("(") + 1:segment.rindex(")")]
    return match.group(1).strip(), inside, segment.startswith("*(")


def _bible_lead_segment(entry: BibleEntry) -> tuple[str | None, bool]:
    """(trailing parenthetical inside, italic-paren flag) of an entry's printed lead."""
    for line in entry.text.splitlines():
        if entry.kind == "bullet":
            match = _BULLET_LEAD_RE.match(line)
            if match:
                _name, inside, italic_paren = _bible_lead_parts(match.group(2))
                return inside, italic_paren
        elif line.lstrip().startswith("#"):
            _name, inside, italic_paren = _bible_lead_parts(line.lstrip().lstrip("#").strip())
            return inside, italic_paren
    return None, False


def _is_usage_span(span: str) -> bool:
    """True when the 2MFIX header reader reads this span as the talent's own usage.

    Categories: action type, range or area, cost, duration, uses, Expend
    Focus, plus when/on-hit trigger spans (the header reader's trigger field).
    """
    low = span.strip().strip("*").strip().lower()
    if not low:
        return False
    for action in _USAGE_ACTION_STARTS:
        if low == action or low.startswith(action + " ") or low.startswith(action + "-") or low.startswith(action + "/"):
            return True
    if low.startswith("when "):
        return True
    if low.startswith("on ") and ("hit" in low or "save" in low or "miss" in low):
        return True
    if re.search(r"\bexpend\s+focus\b", low):
        return True
    if re.search(r"\+?\d+\s*(cp|stamina|resource|qi|gt)\b", low):
        return True
    if re.search(r"\b\d+\s*/\s*(lr|sr)\b", low):
        return True
    if re.search(r"\bconc\b", low):
        return True
    if re.search(r"\d+\s*-\s*(min|minute|hour|day|hr)\b", low):
        return True
    if re.search(r"\b\d+\s+(min|mins|minute|minutes|hour|hours|day|days|week|weeks|hr|hrs|rounds?)\b", low):
        return True
    if low.startswith("until "):
        return True
    if re.search(r"\b\d+\s*(ft|feet|miles?)\b", low) or re.search(r"\b\d+-(ft|foot)\b", low):
        return True
    if low in ("reach", "touch", "self", "sphere", "aura", "melee") or low.startswith(("touch ", "self/", "reach ", "sight")):
        return True
    return False


def _split_prereq_spans(text: str) -> list[str]:
    """Comma/semicolon spans at bracket depth zero."""
    parts, depth, current = [], 0, ""
    for char in text:
        if char in "([{":
            depth += 1
        elif char in ")]}":
            depth = max(0, depth - 1)
        if char in ",;" and depth == 0:
            parts.append(current)
            current = ""
        else:
            current += char
    parts.append(current)
    return [part.strip() for part in parts if part.strip()]


def _clean_prereq_span(span: str) -> str:
    return re.sub(r"\s+", " ", span.replace("*", "")).strip()


def _span_matches_printed(
    forms: dict[str, list[tuple[str, str, int]]], span: str, own_rel_path: str,
) -> bool:
    """True when every or/+ alternative of a prerequisite span exactly matches a printed name (CL spans pass)."""
    clean = _clean_prereq_span(span)
    if re.fullmatch(r"CL\s*\d+\+?", clean, re.I):
        return True
    for part in re.split(r"\s+or\s+", clean, flags=re.I):
        for alt in part.split(" + "):
            alt = _clean_prereq_span(alt)
            if not alt or re.fullmatch(r"CL\s*\d+\+?", alt, re.I):
                continue
            if _match_printed_name(forms, alt, own_rel_path) is None:
                return False
    return True


def _bible_lead_clauses(
    pin: tuple[str, str, dict[str, str]], entry: BibleEntry,
    forms: dict[str, list[tuple[str, str, int]]],
) -> tuple[list[dict[str, Any]], str | None, str | None]:
    """Lead-segment prerequisite clauses for one entry: (clauses, unparsed text, form-c tag X).

    Italic "*(Prereq: ...)*" segments (and plain-paren Prereq segments on
    bullets): the prerequisite is the spans before the first usage span; a
    CL span among them stays in the body. Heading segments count only when
    they start with "Prereq"; other heading segments are tags. Bullet form
    "- **Name (*X*):**" (plain paren, whole inside italic): X split on
    " or ", "," and " + " must all match printed names for a clause; no part
    matching is a tag; some matching is unparsed.
    """
    inside, italic_paren = _bible_lead_segment(entry)
    if inside is None:
        return [], None, None
    prereq_match = re.search(r"Prereq\s*:", inside, re.I)
    if prereq_match is not None:
        if entry.kind != "bullet" and not re.match(r"\s*Prereq\s*:", inside, re.I):
            return [], None, None
        content = inside[prereq_match.end():].strip()
        spans = _split_prereq_spans(content)
        cut = next((index for index, span in enumerate(spans) if _is_usage_span(span)), len(spans))
        cleaned = [_clean_prereq_span(span) for span in spans[:cut]]
        cleaned = [span for span in cleaned if span]
        if not cleaned:
            return [], None, None
        if all(_span_matches_printed(forms, span, entry.rel_path) for span in cleaned):
            return [_bible_clause(
                pin, entry, suffix="-prereq-paren", scope_basis="printed_bible_prereq_paren",
                body=", ".join(cleaned), raw_text=f"Prereq: {content}",
            )], None, None
        return [], content, None
    if entry.kind == "bullet" and not italic_paren:
        text = inside.strip()
        if text.startswith("*") and text.endswith("*") and len(text) > 2 and "*" not in text[1:-1]:
            printed_x = text[1:-1].strip()
            parts: list[str] = []
            for part in re.split(r"\s+or\s+", printed_x, flags=re.I):
                for comma_part in part.split(","):
                    parts.extend(piece.strip() for piece in comma_part.split(" + ") if piece.strip())
            hits = [_match_printed_name(forms, part, entry.rel_path) for part in parts]
            if parts and all(hit is not None for hit in hits):
                return [_bible_clause(
                    pin, entry, suffix="-bullet", scope_basis="printed_bible_bullet_prerequisite",
                    body=printed_x, raw_text=f"(*{printed_x}*)",
                )], None, None
            if parts and all(hit is None for hit in hits):
                return [], None, printed_x
            if parts:
                return [], f"(*{printed_x}*)", None
    return [], None, None


_ABILITY_BONUS_RE = re.compile(r"(?:\*\*)?Ability Bonus \(\+1\):(?:\*\*)?\s*([^·\n|]+)")
_ABILITY_INCREASE_RE = re.compile(r"(?:\*\*)?Ability Increase \(Level Selection\):(?:\*\*)?\s*Increase your (.+?) score by 1")
_REPEATABLE_RE = re.compile(r"\*\*Repeatable:\*\*\s*(.+?)(?:\n|$)")


def _insight_printed_fields(body: str) -> tuple[list[str], str]:
    """Ability options and repeatability exactly as the Insight entry prints them."""
    options: list[str] = []
    bonus = _ABILITY_BONUS_RE.search(body)
    increase = _ABILITY_INCREASE_RE.search(body)
    source_text = bonus.group(1) if bonus else (increase.group(1) if increase else "")
    if source_text:
        options = [part.strip() for part in re.split(r",|\bor\b", source_text) if part.strip()]
    repeatable = "No"
    match = _REPEATABLE_RE.search(body)
    if match:
        repeatable = match.group(1).split(" · ")[0].strip() or "No"
    return options, repeatable


def _base_component_fields(text: str) -> dict[str, Any]:
    """Structured fields from a printed base component's lead stat line."""
    lead_lines: list[str] = []
    all_lines = text.splitlines()
    body_lines = all_lines[1:] if all_lines and all_lines[0].lstrip().startswith("#") else all_lines
    for line in body_lines:
        if not line.strip():
            if lead_lines:
                break
            continue
        lead_lines.append(line.strip())
        if len(lead_lines) >= 3:
            break
    lead = "\n".join(lead_lines).replace("**", "")
    fields: dict[str, Any] = {}
    first_segment = lead.split("|", 1)[0].strip()
    action = re.match(r"(Bonus Action|Action|Reaction|Free Action|No Action|Passive)\b", first_segment)
    if action:
        fields["action_type"] = action.group(1)
    key_by_label = {"Range": "range", "Duration": "duration", "Cost": "cost", "Target": "target", "Trigger": "trigger", "Area": "area"}
    for label, body, _start, _end in _structured_field_segments(lead):
        key = key_by_label.get(label.title() if len(label.split()) == 1 else label)
        body = body.strip().strip("|").strip()
        if key and body:
            fields[key] = body
    return fields


def _reviewed_identities(
    source_root: Path, aspect_ids: Iterable[str],
) -> dict[tuple[str, str], str]:
    """Reviewed mechanics by (Aspect, normalized name): the identity authority.

    The typed lane's reviewed finals (``authority/typed_mechanics``) are the
    hand-reviewed record of which mechanics exist. A name the Bible prints
    as its own entry in the ability's own aspect file is rebuilt from that
    passage and keeps the reviewed record's id; a name the Bible does not
    print that way stays out. CAT1 rows may only supply an alias id for
    such a printed name, never the minting itself. Full reviewed rows carry
    ``name``/``aspect_id``; partial rows derive both from the mechanic id
    (``TAL_<Aspect>_...``, ``<Aspect>_BASE_...``, ``tianxia.talent.<aspect>.``
    ``<slug>``), with the Aspect alias table for legacy labels (Fencing).
    """
    slug_to_aspect = {
        aspect_id.removeprefix(ASPECT_ID_PREFIX): aspect_id
        for aspect_id in aspect_ids
        if aspect_id.startswith(ASPECT_ID_PREFIX)
    }
    prefixes = sorted(
        ((slug.upper(), aspect_id) for slug, aspect_id in slug_to_aspect.items()),
        key=lambda pair: -len(pair[0]),
    )

    def derive(mechanic_id: str) -> tuple[str | None, str | None]:
        if mechanic_id.startswith("tianxia.talent."):
            slug, sep, name_slug = mechanic_id.removeprefix("tianxia.talent.").partition(".")
            if sep and slug in slug_to_aspect and name_slug:
                return slug_to_aspect[slug], name_slug.replace("_", " ")
            return None, None
        rest = mechanic_id.removeprefix("TAL_")
        for slug_upper, aspect_id in prefixes:
            if rest.startswith(f"{slug_upper}_BASE_"):
                return aspect_id, rest[len(slug_upper) + 6:]
            if rest.startswith(f"{slug_upper}_"):
                name = rest[len(slug_upper) + 1:]
                return aspect_id, name[:-5] if name.endswith("_BASE") else name
        try:
            aspect_id = resolve_aspect_id(rest.split("_", 1)[0].title(), root=source_root)
        except UnknownAspectLabel:
            return None, None
        name = rest.split("_", 1)[1] if "_" in rest else ""
        return aspect_id, (name[:-5] if name.endswith("_BASE") else name) or None

    identities: dict[tuple[str, str], list[str]] = defaultdict(list)
    reviewed_dir = source_root / "authority" / "typed_mechanics"
    paths = ([reviewed_dir / "reviewed_final.json"] if (reviewed_dir / "reviewed_final.json").is_file() else [])
    paths += sorted((reviewed_dir / "reviewed_final.d").glob("*.json"))
    for path in paths:
        for mechanic_id, row in (json.loads(path.read_text(encoding="utf-8")).get("mechanics") or {}).items():
            if "#" in mechanic_id or not isinstance(row, dict):
                continue
            derived_aspect, derived_name = derive(mechanic_id)
            aspect_id = row.get("aspect_id") or derived_aspect
            name = row.get("name") or derived_name
            if aspect_id in slug_to_aspect.values() and name and normalize(name):
                identities[(aspect_id, normalize(name))].append(mechanic_id)
    # One id per (Aspect, name); a slug-form id beats a legacy TAL_ alias id.
    return {
        key: sorted(ids, key=lambda mechanic_id: (mechanic_id.startswith("TAL_"), mechanic_id))[0]
        for key, ids in identities.items()
    }


def _bible_base_components(
    source_root: Path, pin: tuple[str, str, dict[str, str]],
    *,
    candidates_by_aspect: dict[str, list[str]] | None = None,
    exclude_names_by_aspect: dict[str, set[str]] | None = None,
) -> dict[str, dict[str, Any]]:
    """Each Aspect's printed base components from its Book 2 Base Abilities section(s).

    A component prints as a ``###`` heading, a numbered item, or a bold
    bullet in the section. Combined leads split on ``&``/``/``/commas, an
    em-dash suffix is a subtitle (an italic feature name after an em-dash in
    a numbered lead names the component), and names compare through the one
    ``normalize`` (case, punctuation, spacing). A bullet is its own
    component when it matches a part of its combined heading, when its
    heading prints nothing but bullets, or when a candidate name (a reviewed
    mechanic or a CAT1 base row for the Aspect) names it; a candidate the
    base sections did not reach is then looked up as a printed lead (a
    heading, a bold bullet, or a bold line start) anywhere in the Aspect's
    aspect file (the file ``resolve_aspect_id`` chooses through the CAT1
    alias table), unless the name is already drafted as a Talent there.
    Core Rules sections print aspect mechanics the same way and are scanned
    with the Base Abilities sections. Mentions inside other text are not
    entries and never mint.
    """
    _pin_id, _stamp, pinned = pin
    candidates_by_aspect = candidates_by_aspect or {}
    aspect_files = [
        relative for relative in sorted(pinned)
        if relative.startswith(ASPECT_BOOK_PREFIX) and not Path(relative).name.startswith("00_")
    ]
    by_aspect: dict[str, dict[str, Any]] = {}
    numbered_re = re.compile(r"^\s*\d+\.\s+\*\*(.+?)\*\*:?\s*(.*)$")
    bullet_re = re.compile(r"^- \*\*(.+?)(?:[:.]\*\*|\*\*[:.])")
    nested_bullet_re = re.compile(r"^[ \t]*- \*\*(.+?)(?:[:.]\*\*|\*\*[:.])")
    bold_start_re = re.compile(r"^\*\*(.+?)\*\*")
    any_heading_re = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
    economy_words = {"action", "bonus action", "reaction", "passive", "free action", "no action"}

    def lead_parts(raw: str, *, bullet: bool = False) -> list[str]:
        if bullet:
            # A bullet lead ends in its stat/tag parenthetical, which may
            # itself contain asterisks the headed-name cleaner would cut at.
            name = re.sub(r"\s*\([^()]*\)\s*\*?\s*$", "", raw.strip()).strip().rstrip("*").strip()
        else:
            name, _qualifier = _clean_headed_name(raw)
        name = re.split(r"\s+[—–]\s+", name)[0].strip()
        return _split_combined_names(name) or ([name] if name else [])

    def numbered_name(raw: str) -> str:
        raw_name = re.sub(r"\s*\([^()]*\)\s*$", "", raw.strip()).strip()
        if " — " in raw_name:
            left, right = raw_name.split(" — ", 1)
            raw_name = right.strip().strip("*").strip() if "*" in right else left.strip()
        name, _qualifier = _clean_headed_name(raw_name.strip().strip("*").strip())
        return name

    def trimmed_span(lines: list[str], start: int, end: int) -> list[str]:
        span = list(lines[start:end])
        while span and not span[-1].strip():
            span.pop()
        while span and span[-1].strip() == "---":
            span.pop()
            while span and not span[-1].strip():
                span.pop()
        return span

    for rel_path in aspect_files:
        aspect_id = resolve_aspect_id(next(iter(bible_sections(rel_path, 1))), root=source_root)
        candidate_names = list(dict.fromkeys(
            name for name in candidates_by_aspect.get(aspect_id, []) if normalize(name)
        ))
        candidate_keys = {normalize(name) for name in candidate_names}
        components: list[dict[str, Any]] = []
        seen: set[str] = set()

        def emit(name: str, lines: list[str], start: int, end: int,
                 title: str, line_offset: int, file_sha256: str) -> None:
            key = normalize(name)
            if not name or not key or key in seen:
                return
            span = trimmed_span(lines, start, end)
            text = "\n".join(span).rstrip()
            if not text:
                return
            seen.add(key)
            components.append({
                "component_name": name,
                "exact_source_excerpt": text,
                "source_heading": name,
                "source_global_line_start": line_offset + start,
                "source_global_line_end": line_offset + start + len(span) - 1,
                "source_file_sha256": file_sha256,
                "section_title": title,
                "rel_path": rel_path,
                "structured_fields": _base_component_fields(text),
            })

        for title, section in bible_sections(rel_path, 2).items():
            section_key = normalize(title)
            if "base ab" not in section_key and not (section_key.startswith("core ") and "rules" in section_key):
                continue
            lines = section.text.splitlines()
            events: list[tuple[int, str, list[str]]] = []
            for index, line in enumerate(lines):
                heading = re.match(r"^###\s+(.+?)\s*$", line)
                numbered = numbered_re.match(line)
                bullet = bullet_re.match(line)
                if heading:
                    events.append((index, "heading", lead_parts(heading.group(1))))
                elif numbered:
                    events.append((index, "numbered", [numbered_name(numbered.group(1))]))
                elif bullet:
                    events.append((index, "bullet", lead_parts(bullet.group(1), bullet=True)))

            def entry_end(position: int) -> int:
                for nxt_index, nxt_kind, _parts in events[position + 1:]:
                    if nxt_kind in ("heading", "numbered"):
                        return nxt_index
                return len(lines)

            def bullet_only_heading(heading_index: int) -> bool:
                for line in lines[heading_index + 1:]:
                    if line.strip():
                        return bool(bullet_re.match(line))
                return False

            for position, (index, kind, parts) in enumerate(events):
                if kind == "heading":
                    end = entry_end(position)
                    child_keys = {
                        normalize(part)
                        for child_index, child_kind, child_parts in events[position + 1:]
                        if child_kind == "bullet" and child_index < end
                        for part in child_parts
                    }
                    for part in parts:
                        if len(parts) > 1 and normalize(part) in child_keys:
                            continue
                        emit(part, lines, index, end, title, section.line_start, section.file_sha256)
                elif kind == "numbered":
                    emit(parts[0], lines, index, entry_end(position), title,
                         section.line_start, section.file_sha256)
                else:
                    parent = next(
                        (event for event in reversed(events[:position]) if event[1] == "heading"),
                        None,
                    )
                    parent_parts = parent[2] if parent else []
                    part_keys = [normalize(part) for part in parts]
                    if not (
                        (len(parent_parts) > 1 and any(key in {normalize(p) for p in parent_parts} for key in part_keys))
                        or (parent is not None and bullet_only_heading(parent[0]))
                        or any(key in candidate_keys for key in part_keys)
                    ):
                        continue
                    end = next(
                        (nxt_index for nxt_index, nxt_kind, _parts in events[position + 1:]
                         if nxt_kind in ("heading", "numbered", "bullet")),
                        len(lines),
                    )
                    for part in parts:
                        if normalize(part) in economy_words:
                            continue
                        emit(part, lines, index, end, title, section.line_start, section.file_sha256)

        excluded_keys = (exclude_names_by_aspect or {}).get(aspect_id, set())
        unmatched = [
            name for name in candidate_names
            if normalize(name) not in seen and normalize(name) not in excluded_keys
        ]
        if unmatched:
            file_lines = (source_root / BIBLE_REL_DIR / rel_path).read_text(encoding="utf-8").splitlines()
            heading_levels = [
                (index, len(match.group(1)))
                for index, line in enumerate(file_lines)
                if (match := any_heading_re.match(line))
            ]

            def heading_span_end(index: int, level: int) -> int:
                for head_index, head_level in heading_levels:
                    if head_index > index and head_level <= level:
                        return head_index
                return len(file_lines)

            def lead_span_end(index: int) -> int:
                for nxt in range(index + 1, len(file_lines)):
                    line = file_lines[nxt]
                    if (any_heading_re.match(line) or nested_bullet_re.match(line)
                            or numbered_re.match(line) or bold_start_re.match(line)):
                        return nxt
                return len(file_lines)

            def section_title_at(index: int) -> str:
                found = ""
                for line in file_lines[:index + 1]:
                    match = re.match(r"^##\s+(.+?)\s*$", line)
                    if match:
                        found = match.group(1).strip()
                return found or "Base Abilities"

            for candidate in unmatched:
                candidate_key = normalize(candidate)
                matches: list[tuple[int, str, int]] = []
                for index, line in enumerate(file_lines):
                    heading = any_heading_re.match(line)
                    if heading:
                        got = [part for part in lead_parts(heading.group(2)) if normalize(part) == candidate_key]
                        if got:
                            matches.append((index, got[0], heading_span_end(index, len(heading.group(1)))))
                        continue
                    bullet = nested_bullet_re.match(line)
                    if bullet:
                        got = [part for part in lead_parts(bullet.group(1), bullet=True) if normalize(part) == candidate_key]
                        if got:
                            matches.append((index, got[0], lead_span_end(index)))
                        continue
                    numbered = numbered_re.match(line)
                    if numbered and normalize(numbered_name(numbered.group(1))) == candidate_key:
                        matches.append((index, numbered_name(numbered.group(1)), lead_span_end(index)))
                        continue
                    bold_start = bold_start_re.match(line)
                    if bold_start:
                        got = [part for part in lead_parts(bold_start.group(1).rstrip(":. "), bullet=True)
                               if normalize(part) == candidate_key]
                        if got:
                            matches.append((index, got[0], lead_span_end(index)))
                if len({match[0] for match in matches}) != 1:
                    continue
                index, part, end = matches[0]
                emit(part, file_lines, index, end, section_title_at(index), 1, pinned[rel_path])

        by_aspect[aspect_id] = {"rel_path": rel_path, "components": components}
    return by_aspect


def _bible_insight_entries(
    pin: tuple[str, str, dict[str, str]],
) -> tuple[dict[str, dict[str, Any]], dict[tuple[str, str], dict[str, Any]]]:
    """Book 5 printed Insights by cleaned name, and by (cleaned name, qualifier)."""
    _pin_id, _stamp, pinned = pin
    insight_files = [
        relative for relative in sorted(pinned)
        if relative.startswith(INSIGHT_BOOK_PREFIX) and not Path(relative).name.startswith("00_")
    ]
    by_name: dict[str, dict[str, Any]] = {}
    by_qualified: dict[tuple[str, str], dict[str, Any]] = {}
    for rel_path in insight_files:
        for raw_title, section in bible_sections(rel_path, 3).items():
            cleaned, qualifier = _clean_headed_name(raw_title)
            lines = section.text.splitlines()
            first_line = lines[0] if lines else ""
            body = "\n".join(lines[1:]) if first_line.lstrip().startswith("#") else section.text
            body = body.strip("\n").rstrip()
            prerequisite = _prerequisite_from_lines(lines)
            entry = {
                "name": cleaned,
                "qualifier": qualifier,
                "rel_path": rel_path,
                "line_start": section.line_start,
                "line_end": section.line_end,
                "file_sha256": section.file_sha256,
                "section_sha256": section.section_sha256,
                "body": body,
                "prerequisite": prerequisite,
                "minimum_cl": _minimum_cl_from_prerequisite(prerequisite),
            }
            if qualifier:
                by_qualified[(normalize(cleaned), normalize(qualifier))] = entry
                continue
            full_key = normalize(cleaned)
            if full_key not in by_name:
                by_name[full_key] = entry
            for name in _split_combined_names(cleaned):
                key = normalize(name)
                if key == full_key:
                    continue
                if key in by_name and by_name[key] is not entry:
                    raise ValueError(f"Bible Book 5 prints Insight name twice: {name} ({rel_path})")
                by_name[key] = entry
    return by_name, by_qualified








def _insight_prerequisite_relations(
    raw: dict[str, Any],
    *,
    aspect_ids_by_name: dict[str, str],
    unique_insight_ids_by_name: dict[str, str],
    canonical_id: str | None = None,
    talent_ids_by_name: dict[str, list[str]] | None = None,
    base_ability_aspect_ids_by_name: dict[str, str] | None = None,
    non_aspect_ids_by_name: dict[str, tuple[str, str]] | None = None,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Type an Insight's printed prerequisite line clause by clause.

    Commas and semicolons separate required clauses; ``or`` inside a clause
    gives alternatives (``one_of``, listed in ``value``).  Each name resolves
    to a Path, Aspect, Talent, Aspect automatic ability (which requires its
    Aspect) or Insight.  A clause that names nothing the Factory can verify
    (a bonded companion, a survived Tribulation, sect trust) becomes a
    ``narrative_condition`` whose target no character holds, so every
    evaluator fails closed and the Factory never auto-selects it.
    """
    text = str(raw.get("prerequisites") or "").strip()
    talent_ids_by_name = talent_ids_by_name or {}
    base_ability_aspect_ids_by_name = base_ability_aspect_ids_by_name or {}
    non_aspect_ids_by_name = non_aspect_ids_by_name or {}
    relations: dict[tuple[str, str], dict[str, Any]] = {}
    source_terms: list[str] = [text] if text else []
    path_ids = {
        normalize("Body Refining"): "tianxia.path.body_refining",
        normalize("Qi Cultivation"): "tianxia.path.qi_cultivation",
        normalize("Spirit Awakening"): "tianxia.path.spirit_awakening",
    }
    for value in raw.get("legal_path_requirements") or []:
        target = path_ids.get(normalize(str(value)))
        if target:
            relations[("path", target)] = {"kind": "path", "target_id": target, "operator": "requires"}
    if raw.get("path"):
        target = path_ids.get(normalize(str(raw["path"])))
        if target:
            relations[("path", target)] = {"kind": "path", "target_id": target, "operator": "requires"}

    def resolve_one(name: str) -> list[tuple[str, str]]:
        key = normalize(name)
        key = re.sub(r"^(access to|legal access to|the|a|an|one|any)\s+", "", key)
        key = re.sub(r"^(access to|the|a|an|one|any)\s+", "", key)
        # "a Way of the Barrage talent" / "one Domain talent": knowing any Talent of
        # an Aspect requires knowing that Aspect.
        aspect_talent = re.sub(r"\s+(aspect\s+)?talents?$", "", key)
        base = re.sub(r"\s+(aspect|path)$", "", key)
        candidates = [
            key,
            base,
            re.sub(r"^way of\s+", "", key),
            re.sub(r"\band\b", " ", key),
            re.sub(r"\band\b", " ", base),
            re.sub(r"\band\b", " ", re.sub(r"^way of\s+", "", key)),
            aspect_talent,
            re.sub(r"\s+aspect$", "", aspect_talent),
            re.sub(r"\band\b", " ", re.sub(r"\s+aspect$", "", aspect_talent)),
        ]
        for candidate in candidates:
            candidate = re.sub(r"\s+", " ", candidate).strip()
            if not candidate:
                continue
            if candidate in path_ids:
                return [("path", path_ids[candidate])]
            if candidate in aspect_ids_by_name:
                return [("aspect", aspect_ids_by_name[candidate])]
            if candidate in talent_ids_by_name:
                return [("talent", talent_id) for talent_id in talent_ids_by_name[candidate]]
            if candidate in base_ability_aspect_ids_by_name:
                return [("aspect", base_ability_aspect_ids_by_name[candidate])]
            if candidate in non_aspect_ids_by_name:
                return [non_aspect_ids_by_name[candidate]]
            insight_id = unique_insight_ids_by_name.get(candidate)
            if insight_id and insight_id != canonical_id and len(candidate) >= 5:
                return [("insight", insight_id)]
        return []

    def resolve(name: str) -> list[list[tuple[str, str]]]:
        """Resolve one alternative to the groups it requires (all groups needed).

        ``X and Y`` that is not itself a name requires both X and Y.
        """
        whole = resolve_one(name)
        if whole:
            return [whole]
        parts = [part for part in re.split(r"\s+and\s+|\s*&\s*", name, flags=re.IGNORECASE) if part.strip()]
        if len(parts) > 1:
            groups = [resolve_one(part) for part in parts]
            if all(groups):
                return groups
        return []

    cleaned = re.sub(r"\*+", "", text)
    # A roleplay sentence often enumerates with commas ("Survive a Sword,
    # Saber, Blade ... Tribulation"); its short fragments belong to it.
    roleplay_line = bool(_ROLEPLAY_CONDITION.search(cleaned))
    for clause in re.split(r"[;,]", cleaned):
        clause = re.sub(r"\bCL\s*\d+\s*\+?", "", clause, flags=re.IGNORECASE)
        clause = re.sub(r"^\s*(and|or)\s+", "", clause.strip(), flags=re.IGNORECASE).strip(" .:")
        if not clause or re.match(r"^(none|no prerequisite)", clause, flags=re.IGNORECASE):
            continue
        # A Realm is a CL threshold; the Insight's own minimum CL covers it.
        realm_entry = {"foundation realm": 5, "foundation": 5, "core formation": 10, "core formation realm": 10, "nascent soul": 15, "nascent soul realm": 15}.get(normalize(clause))
        minimum_cl = raw.get("minimum_cl") if isinstance(raw.get("minimum_cl"), int) else None
        if realm_entry is not None and minimum_cl is not None and minimum_cl >= realm_entry:
            continue
        alternatives = [part.strip(" .") for part in re.split(r"\s+or\s+", clause, flags=re.IGNORECASE) if part.strip(" .")]
        resolved_alternatives = [resolve(alternative) for alternative in alternatives]
        if len(alternatives) == 1 and resolved_alternatives[0]:
            # One alternative: every group it names is required.
            for group in resolved_alternatives[0]:
                if len(group) == 1:
                    kind, target = group[0]
                    relations[(kind, target)] = {"kind": kind, "target_id": target, "operator": "requires"}
                else:
                    targets = [target for _kind, target in group]
                    relations[("any_of", "|".join(targets))] = {"kind": "any_of", "target_id": targets[0], "operator": "one_of", "value": targets}
            continue
        # Several alternatives: only single-group alternatives can be offered as
        # a one_of; a compound alternative is dropped (the others still apply).
        resolved = [target for groups in resolved_alternatives if len(groups) == 1 for target in groups[0]]
        if not resolved and (_ROLEPLAY_CONDITION.search(clause) or (roleplay_line and len(clause.split()) <= 4)):
            # Owner ruling 2026-09-23: story/roleplay requirements cannot be met
            # by the Factory, so they are allowed by default (text kept in
            # source_terms); only mechanical conditions fail closed.
            continue
        if not resolved:
            condition = f"tianxia.condition.unverifiable.{slug(clause)[:120]}"
            relations[("narrative_condition", condition)] = {
                "kind": "narrative_condition",
                "target_id": condition,
                "operator": "requires",
                "value": clause,
            }
            continue
        unique = list(dict.fromkeys(resolved))
        if len(unique) == 1:
            kind, target = unique[0]
            relations[(kind, target)] = {"kind": kind, "target_id": target, "operator": "requires"}
        else:
            targets = [target for _kind, target in unique]
            relations[("any_of", "|".join(targets))] = {
                "kind": "any_of",
                "target_id": targets[0],
                "operator": "one_of",
                "value": targets,
            }
    return list(relations.values()), source_terms


_ROLEPLAY_CONDITION = re.compile(
    r"\b(survive[ds]?|survival|tribulation|bond(ed)?|trust|inherit(ed|ance)?|approv(al|ed)|permission|authori[sz]ation|"
    r"recogni[sz](ed|ition)|examination|academy|memor(y|ies)|previous life|former[- ]life|reincarnat\w*|heritage|"
    r"bloodline event|aid\b|initiation|exposure|teacher|lineage|discover|release|awaken|earn|willing cultivator|"
    r"karmic|oath|narrative access|gm\b|equivalent)",
    re.IGNORECASE,
)


def _non_aspect_ids_by_name(source_root: Path) -> dict[str, tuple[str, str]]:
    """Subpath/Tradition, Method and Foundation names Stage 2 tracks in state."""
    authority = source_root / "non_aspect_authority" / "authority"
    result: dict[str, tuple[str, str]] = {}

    def rows(document: Any, key: str) -> list[dict[str, Any]]:
        value = document.get(key) if isinstance(document, dict) else None
        value = list(value.values()) if isinstance(value, dict) else value
        return [row for row in value or [] if isinstance(row, dict)]

    subpaths = json.loads((authority / "Tianxia_Subpath_Tradition_Index_Master_P2B.json").read_text(encoding="utf-8"))
    for row in rows(subpaths, "entries"):
        if isinstance(row.get("display_name"), str) and isinstance(row.get("canonical_id"), str):
            result.setdefault(normalize(row["display_name"]), ("subpath_or_tradition", row["canonical_id"]))
    methods = json.loads((authority / "Tianxia_Methods_Typed_Registry_v0_6.json").read_text(encoding="utf-8"))
    for row in rows(methods, "methods"):
        if isinstance(row.get("name"), str) and isinstance(row.get("method_id"), str):
            result.setdefault(normalize(row["name"]), ("method", row["method_id"]))
    foundations = json.loads((authority / "Foundation_Trait_Reference_v0_6.json").read_text(encoding="utf-8"))
    for row in rows(foundations, "foundations"):
        if isinstance(row.get("display_name"), str) and isinstance(row.get("foundation_id"), str):
            result.setdefault(normalize(row["display_name"]), ("foundation", row["foundation_id"]))
    return result


def _repeatable_maximum(raw: dict[str, Any]) -> int | None:
    value = raw.get("repeatable")
    if value is None:
        return None
    text = str(value).casefold()
    if text in {"no", "none", "never", "false"}:
        return 1
    if "twice" in text or "two" in text:
        return 2
    match = re.search(r"\b(\d+)\b", text)
    return int(match.group(1)) if match else None


def _insight_group(row: dict[str, Any], aspect_ids: list[str]) -> dict[str, Any]:
    type_name = str(row["type"])
    if type_name == "Path":
        leaf = {"Body": "Body Refining", "Qi": "Qi Cultivation", "Spirit": "Spirit Awakening"}[str(row["subgroup"])]
        return {
            "type": "Path", "owning_group": str(row["subgroup"]), "leaf_label": leaf,
            "hierarchy_path": ["Path", leaf], "facet_ids": [],
        }
    if type_name == "Aspect":
        return {
            "type": "Aspect", "owning_group": "Exact current canonical Aspect stable ID(s)",
            "leaf_label": "Aspect", "hierarchy_path": ["Aspect"],
            "facet_ids": [f"aspect:{aspect_id}" for aspect_id in aspect_ids],
        }
    return {
        "type": type_name, "owning_group": type_name, "leaf_label": type_name,
        "hierarchy_path": [type_name], "facet_ids": [],
    }


def _compile_insights(
    aspect_ids_by_name: dict[str, str],
    *,
    source_root: Path,
    pin: tuple[str, str, dict[str, str]],
    talent_ids_by_name: dict[str, list[str]] | None = None,
    base_ability_aspect_ids_by_name: dict[str, str] | None = None,
    non_aspect_ids_by_name: dict[str, tuple[str, str]] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    inventory = _read_json_file(INSIGHT_GROUPING_INVENTORY_PATH)
    inventory_rows = [row for row in inventory.get("insights") or [] if isinstance(row, dict)]
    selectable_ids = set(inventory.get("authority_record_ids") or [])
    by_name, by_qualified = _bible_insight_entries(pin)
    aspect_name_by_id = {aspect_id: name for name, aspect_id in aspect_ids_by_name.items()}
    name_counts = Counter(normalize(str(item["name"])) for item in inventory_rows)
    unique_insight_ids_by_name = {
        normalize(str(item["name"])): str(item["stable_id"])
        for item in inventory_rows
        if name_counts[normalize(str(item["name"]))] == 1
    }

    def resolve_entry(row: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        name_key = normalize(str(row["name"]))
        entry = by_name.get(name_key)
        if entry is not None:
            return entry, "exact"
        entry = by_name.get(normalize(aspect_terms(str(row["name"]))))
        if entry is not None:
            return entry, "aspect_terms"
        entry = by_name.get(normalize(f"Legacy {row['name']}"))
        if entry is not None:
            return entry, "legacy_prefix"
        inv_clean, inv_qualifier = _clean_headed_name(str(row["name"]))
        if inv_qualifier:
            entry = by_qualified.get((normalize(inv_clean), normalize(inv_qualifier)))
            if entry is not None:
                return entry, "qualified"
        facet_names = [aspect_name_by_id.get(sid, "") for sid in row.get("aspect_ids") or []]
        qualifiers = [qualifier for facet_name in facet_names for qualifier in (facet_name, f"Way of {facet_name}")]
        if str(row["stable_id"]).startswith("insight.legacy-"):
            qualifiers.append("Legacy Restored")
        for qualifier in qualifiers:
            entry = by_qualified.get((name_key, normalize(qualifier)))
            if entry is not None:
                return entry, "qualified"
        return None, "unmapped"

    compiled: list[dict[str, Any]] = []
    unmapped: list[str] = []
    join_kinds: Counter[str] = Counter()
    used_entries: set[tuple[str, int]] = set()
    type_counts: Counter[str] = Counter()
    aspect_facet_count = 0
    for row in sorted(inventory_rows, key=lambda item: str(item["stable_id"])):
        canonical_id = str(row["stable_id"])
        entry, join_kind = resolve_entry(row)
        if entry is None:
            unmapped.append(canonical_id)
            continue
        join_kinds[join_kind] += 1
        used_entries.add((entry["rel_path"], entry["line_start"]))
        aspect_ids = list(row.get("aspect_ids") or [])
        if row["type"] == "Aspect" and not aspect_ids and row.get("owning_group"):
            try:
                aspect_ids = [resolve_aspect_id(str(row["owning_group"]), root=source_root)]
            except UnknownAspectLabel:
                aspect_ids = []
        selectable = canonical_id in selectable_ids
        group = _insight_group(row, aspect_ids)
        authority_type = str(row["type"])
        leaf_label = group["leaf_label"]
        ability_options, repeatable = _insight_printed_fields(entry["body"])
        prerequisite_text = entry["prerequisite"] or ""
        minimum_cl = entry["minimum_cl"]
        relations_raw = {
            "prerequisites": prerequisite_text,
            "minimum_cl": minimum_cl,
            "legal_path_requirements": [leaf_label] if authority_type == "Path" else [],
            "path": leaf_label if authority_type == "Path" else None,
        }
        prerequisites, source_prerequisites = _insight_prerequisite_relations(
            relations_raw,
            aspect_ids_by_name=aspect_ids_by_name,
            unique_insight_ids_by_name=unique_insight_ids_by_name,
            canonical_id=canonical_id,
            talent_ids_by_name=talent_ids_by_name,
            base_ability_aspect_ids_by_name=base_ability_aspect_ids_by_name,
            non_aspect_ids_by_name=non_aspect_ids_by_name,
        )
        printed_record = {
            "full_rules_text": entry["body"],
            "prerequisites": prerequisite_text,
            "ability_options": ability_options,
            "repeatable": repeatable,
        }
        if minimum_cl is not None:
            printed_record["minimum_cl"] = minimum_cl
        printed_sha = sha256_bytes(canonical_bytes(printed_record))
        rel_path = entry["rel_path"]
        bible_path = f"{BIBLE_REL_DIR}/{rel_path}"
        file_sha = entry["file_sha256"]
        source_reference = {
            "source_file": bible_path,
            "source_file_sha256": file_sha,
            "source_anchor": f"line:{entry['line_start']}",
            "source_record_id": canonical_id,
            "source_status": "Pinned Bible Book 5",
            "source_record_sha256": printed_sha,
        }
        nonselectable_reason = None
        if not selectable:
            nonselectable_reason = (
                "This retained Insight is not selectable: its pinned Bible entry prints no Cultivation Level."
                if minimum_cl is None
                else "This retained Insight is not selectable in the pinned Bible grouping."
            )
        if selectable:
            type_counts[authority_type] += 1
            if authority_type == "Aspect":
                aspect_facet_count += len(aspect_ids)
        source_raw = {
            "record_id": canonical_id,
            "canonical_id": canonical_id,
            "display_name": str(row["name"]),
            "name": str(row["name"]),
            "full_rules_text": entry["body"],
            "prerequisites": prerequisite_text,
            "ability_options": ability_options,
            "repeatable": repeatable,
            "selectable": selectable,
            "nonselectable_reason": nonselectable_reason,
            "compiler_version": COMPILER_VERSION,
            "source_occurrences": [{
                "raw_record": {"record_id": canonical_id},
                "source_reference": source_reference,
            }],
            "source_occurrence_count": 1,
            "source_record_ids": [canonical_id],
            "insight_authority_type": authority_type,
            "insight_group": group,
            "owning_canonical_aspect_ids": aspect_ids,
            "owning_canonical_aspect_id": aspect_ids[0] if aspect_ids else None,
            "compiled_prerequisite_ledger": {
                "source_text": prerequisite_text,
                "resolved_relations": prerequisites,
                "source_terms_preserved": source_prerequisites,
                "normalization_boundary": "Exact path and Aspect IDs are typed; remaining printed prerequisite text remains source/manual authority.",
            },
            "repeatable_maximum": _repeatable_maximum({"repeatable": repeatable}),
            "ability_option_requirements": deepcopy(ability_options),
            "source_authority": {
                "source_path": bible_path,
                "source_file_sha256": file_sha,
                "source_record_sha256": printed_sha,
            },
        }
        if minimum_cl is not None:
            source_raw["minimum_cl"] = minimum_cl
        if aspect_ids:
            source_raw["owning_aspect_facet_ids"] = list(aspect_ids)
        record_payload = {
            "record_id": canonical_id,
            "canonical_insight_id": canonical_id,
            "display_name": str(row["name"]),
            "insight_authority_type": authority_type,
            "insight_group": group,
            "insight_group_label": leaf_label,
            "hierarchy_path": list(group["hierarchy_path"]),
            "owning_canonical_aspect_ids": aspect_ids,
            "owning_canonical_aspect_id": aspect_ids[0] if aspect_ids else None,
            "source_occurrences": [{
                "source_record_id": canonical_id,
                "canonical_id": canonical_id,
                "source_family": authority_type,
                "source_file": bible_path,
                "source_status": "Pinned Bible Book 5",
                "execution_status": None,
                "selectable": selectable,
                "superseded_by": None,
                "source_record_sha256": printed_sha,
            }],
            "source_occurrence_count": 1,
            "source_record_ids": [canonical_id],
            "collision_disposition": "UNIQUE_CANONICAL_INSIGHT",
            "selectable": selectable,
            "nonselectable_reason": nonselectable_reason,
            "restoration_lineage": (
                "restored_r2_legacy_authority" if canonical_id.startswith("insight.legacy-")
                else "preserved_current_authority"
            ),
            "source_provenance": {
                **source_reference,
                "source_line": entry["line_start"],
                "source_line_end": entry["line_end"],
                "source_context_sha256": entry["section_sha256"],
                "source_path": bible_path,
            },
            "source_record_commitment_sha256": printed_sha,
            "prerequisites": prerequisites,
            "compiler_version": COMPILER_VERSION,
            "raw_source_record": source_raw,
        }
        compiled.append(committed(record_payload))

    printed_without_id = sorted(
        f"{entry['rel_path']}:{entry['line_start']}:{entry['name']}"
        for entry in [*by_name.values(), *by_qualified.values()]
        if (entry["rel_path"], entry["line_start"]) not in used_entries
    )
    selectable_compiled = {row["record_id"] for row in compiled if row["selectable"]}
    legacy_selectable = sorted(cid for cid in selectable_compiled if cid.startswith("insight.legacy-"))
    audit = {
        "schema": "Tianxia.CAT3.InsightAuthorityAudit.v1",
        "source_path": "catalog_authority/cat3/source/INSIGHT_GROUPING_INVENTORY.json",
        "source_sha256": sha256_file(INSIGHT_GROUPING_INVENTORY_PATH),
        "current_selectable_count": len(selectable_compiled) - len(legacy_selectable),
        "current_selectable_ids": sorted(selectable_compiled - set(legacy_selectable)),
        "preserved_selectable_count": len(selectable_compiled) - len(legacy_selectable),
        "preserved_selectable_ids": sorted(selectable_compiled - set(legacy_selectable)),
        "restored_selectable_count": len(legacy_selectable),
        "restored_selectable_ids": legacy_selectable,
        "selectable_canonical_count": len(selectable_compiled),
        "selectable_canonical_ids": sorted(selectable_compiled),
        "selectable_source_occurrence_count": len(selectable_compiled),
        "retained_nonselectable_count": sum(1 for row in compiled if not row["selectable"]),
        "retained_nonselectable_ids": sorted(row["record_id"] for row in compiled if not row["selectable"]),
        "unique_source_catalog_id_count": len(compiled),
        "total_source_occurrence_count": len(compiled),
        "duplicate_occurrence_groups": {},
        "name_collision_records": {},
        "changed_mechanic_coexistence_count": 0,
        "old_carried_forward_count": 0,
        "formal_superseded_source_occurrence_count": 0,
        "canonical_ids_superseded_by_different_id": 0,
        "type_counts": dict(sorted(type_counts.items())),
        "aspect_facet_membership_count": aspect_facet_count,
        "join_kinds": dict(sorted(join_kinds.items())),
        "unmapped_ids": sorted(unmapped),
        "printed_without_id": printed_without_id,
        "authority_input_hashes": {
            "grouping_inventory": sha256_file(INSIGHT_GROUPING_INVENTORY_PATH),
        },
    }
    return compiled, audit

def _aspect_base_contract() -> dict[str, bool]:
    return {
        "automatic_grant": True,
        "owner_removable": False,
        "counts_as_talent_choice": False,
        "counts_as_advancement_talent": False,
        "counts_as_training_talent": False,
    }


def _compile_aspect_base_ability_authority(
    *,
    aspect_records: list[dict[str, Any]],
    source_root: Path,
    pin: tuple[str, str, dict[str, str]],
    base_abilities: list[dict[str, Any]],
    talent_names_by_aspect: dict[str, set[str]] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any], dict[str, Any]]:
    """Bind every printed Book 2 base component to an owner-facing packet.

    ``automatic_base_abilities`` remains the P1A source-row compatibility lane
    (including the Dark alias).  The returned component list is the resolved
    85-Aspect package lane, compiled from the pinned Bible's Base Abilities
    sections.  A printed name mints from its Bible passage (the matcher);
    its id is the reviewed mechanic's id where a reviewed final names it,
    else the CAT1 alias row's id where one exists, otherwise the
    deterministic Aspect slug id.
    """
    pin_id, stamp, pinned = pin
    reviewed_identities = _reviewed_identities(
        source_root, [row["canonical_aspect_id"] for row in aspect_records]
    )
    prior_mixed = {
        row["candidate_record_id"]: row
        for row in load_prior(source_root, "mixed_candidate_classification.v1.json")["records"]
    }
    candidates_by_aspect: dict[str, list[str]] = defaultdict(list)
    for row in base_abilities:
        candidates_by_aspect[str(row.get("mapped_canonical_aspect_id"))].append(
            str(row.get("display_name") or "")
        )
    for (reviewed_aspect, reviewed_name), reviewed_id in reviewed_identities.items():
        if reviewed_id.startswith("tianxia.talent."):
            continue
        if (prior_mixed.get(reviewed_id) or {}).get("qa2_prior_classification") == "actual_talent":
            continue
        candidates_by_aspect[reviewed_aspect].append(reviewed_name)
    bible_by_aspect = _bible_base_components(
        source_root, pin, candidates_by_aspect=dict(candidates_by_aspect),
        exclude_names_by_aspect=talent_names_by_aspect,
    )
    aspect_by_id = {row["canonical_aspect_id"]: row for row in aspect_records}
    expected_ids = set(aspect_by_id)
    if set(bible_by_aspect) != expected_ids:
        raise ValueError("Bible Book 2 Aspect files do not exactly cover the canonical Aspect set")
    inventory_digest = sha256_bytes(canonical_bytes({
        relative: pinned[relative] for relative in sorted(pinned) if relative.startswith(ASPECT_BOOK_PREFIX)
    }))

    legacy_by_key: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in base_abilities:
        legacy_by_key[(str(row.get("mapped_canonical_aspect_id")), normalize(str(row.get("display_name") or "")))].append(row)

    enriched_rows: dict[str, dict[str, Any]] = {}
    resolved_by_aspect: dict[str, list[dict[str, Any]]] = {aspect_id: [] for aspect_id in expected_ids}
    resolved_by_runtime_id: dict[str, dict[str, Any]] = {}
    matrix_audit_rows: list[dict[str, Any]] = []
    unmatched_cat1: list[str] = []

    for aspect_id in sorted(expected_ids):
        aspect_name = aspect_by_id[aspect_id]["display_name"]
        rel_path = bible_by_aspect[aspect_id]["rel_path"]
        components = bible_by_aspect[aspect_id]["components"]

        # A component's locator is its own "### Name" heading inside its Base Abilities section. emit() keeps the first
        # same-named line, which can be a rules bullet in an earlier Core Rules section (Blood Thread, line 21).
        # A compound heading ("Dream Seed & Drowsy Thought") names several components: match on each "&" part.
        heading_lines: dict[str, int] = {}
        heading_ranges: list[tuple[int, int]] = []
        for base_title, base_section in bible_sections(rel_path, 2).items():
            if "base ab" in normalize(base_title):
                for sub_title, sub_section in bible_sections(rel_path, 3, within=base_section).items():
                    heading_ranges.append((sub_section.line_start, sub_section.line_end))
                    for part in [sub_title, *re.split(r"\s+&\s+", sub_title)]:
                        heading_lines.setdefault(normalize(part), sub_section.line_start)

        def component_fields(component: dict[str, Any]) -> dict[str, Any]:
            text = component["exact_source_excerpt"]
            provenance = _bible_provenance(
                pin, rel_path,
                f"{aspect_by_id[aspect_id]['display_name']} > {component['section_title']} > {component['component_name']}",
                int(component["source_global_line_start"]),
                int(component["source_global_line_end"]),
                sha256_bytes(text.encode("utf-8")),
            )
            own_heading = heading_lines.get(normalize(component["component_name"]))
            if own_heading is not None and not any(lo <= provenance["source_line"] <= hi for lo, hi in heading_ranges):
                provenance["source_line"] = own_heading
            provenance["source_column"] = 1
            return {
                "source_component_name": component["component_name"],
                "source_component_structured_fields": deepcopy(component["structured_fields"]),
                "full_exact_source_text": text,
                "full_description": text,
                "player_rules_text": text,
                "effect": text,
                "source_heading": component["component_name"],
                "source_global_line_start": int(component["source_global_line_start"]),
                "source_global_line_end": int(component["source_global_line_end"]),
                "source_provenance": provenance,
                "source_matrix": {
                    "matrix_path": f"{BIBLE_REL_DIR}/{rel_path}",
                    "matrix_sha256": component["source_file_sha256"],
                    "classification": "BIBLE_BASE_ABILITY",
                    "current_projection_state": "BIBLE",
                    "current_projection_component_count": 1,
                    "implementation_path": "bible_section",
                    "source_matrix_record_commitment_sha256": None,
                },
                "source_matrix_classification": "BIBLE_BASE_ABILITY",
                "source_matrix_projection_state": "BIBLE",
                "source_matrix_implementation_path": "bible_section",
                "source_matrix_provenance": provenance,
            }

        resolved_ids: list[str] = []
        matched_cat1_ids: set[str] = set()
        for component in components:
            key = (aspect_id, normalize(component["component_name"]))
            matches = legacy_by_key.get(key, [])
            for match_row in matches:
                matched_cat1_ids.add(str(match_row.get("candidate_record_id")))
            canonical_match = next(
                (row for row in matches if row.get("runtime_component_id") == row.get("candidate_record_id")),
                matches[0] if matches else None,
            )
            reviewed_id = reviewed_identities.get(key)
            runtime_component_id = str(
                reviewed_id
                or (canonical_match or {}).get("runtime_component_id")
                or f"{aspect_id.removeprefix(ASPECT_ID_PREFIX).upper()}_BASE_{_component_slug(component['component_name'])}"
            )
            source_fields = component_fields(component)
            source_refs = [f"{BIBLE_REL_DIR}/{rel_path} :: {component['section_title']} > {component['component_name']}"]
            legacy_source_rows = [
                {
                    "candidate_record_id": row.get("candidate_record_id"),
                    "source_row_id": row.get("source_row_id"),
                    "runtime_component_id": row.get("runtime_component_id"),
                    "source_provenance": deepcopy(row.get("source_provenance") or {}),
                }
                for row in matches
            ]
            packet_payload = deepcopy(canonical_match) if canonical_match else {}
            packet_payload.pop("record_commitment_sha256", None)
            packet_payload.update({
                "candidate_record_id": reviewed_id or packet_payload.get("candidate_record_id") or runtime_component_id,
                "source_row_id": reviewed_id or packet_payload.get("source_row_id") or packet_payload.get("candidate_record_id") or runtime_component_id,
                "runtime_component_id": runtime_component_id,
                "display_name": component["component_name"],
                "source_label": aspect_name,
                "mapped_canonical_aspect_id": aspect_id,
                "cat1_classification": "BASE_ASPECT_ABILITY",
                "qa2_prior_classification": "aspect_base_ability",
                "catalog_role": packet_payload.get("catalog_role") or "source_verified_base_ability_packet",
                "packet_type": packet_payload.get("packet_type") or "source_verified_base_ability_packet",
                "confirmed_selectable_talent": False,
                "owner_selectable_output": False,
                "reason": f"Pinned Bible base ability component in {rel_path}.",
                "source_refs": source_refs,
                "source_context": {"declared_source_refs": list(source_refs)},
                "source_component_name": component["component_name"],
                "source_component_structured_fields": deepcopy(source_fields["source_component_structured_fields"]),
                "legacy_source_rows": legacy_source_rows,
                **{key: value for key, value in source_fields.items() if key not in {"source_component_name", "source_component_structured_fields"}},
                **_aspect_base_contract(),
            })
            packet_payload.pop("owner_ruling", None)
            packet_payload.pop("owner_ruling_id", None)
            packet = committed(packet_payload)

            if runtime_component_id in resolved_by_runtime_id:
                previous = resolved_by_runtime_id[runtime_component_id]
                if previous["mapped_canonical_aspect_id"] != aspect_id or previous["display_name"] != component["component_name"]:
                    raise ValueError(f"Automatic Aspect component runtime ID is owned by multiple source components: {runtime_component_id}")
            else:
                resolved_by_runtime_id[runtime_component_id] = packet
                resolved_by_aspect[aspect_id].append(packet)
            resolved_ids.append(runtime_component_id)

            for legacy_row in matches:
                enriched = deepcopy(legacy_row)
                enriched.pop("record_commitment_sha256", None)
                enriched["legacy_source_provenance"] = deepcopy(legacy_row.get("source_provenance") or {})
                for field in (
                    "full_exact_source_text", "full_description", "player_rules_text", "effect", "source_heading",
                    "source_global_line_start", "source_global_line_end", "source_component_name",
                    "source_component_structured_fields", "source_matrix", "source_matrix_classification",
                    "source_matrix_projection_state", "source_matrix_implementation_path", "source_matrix_provenance",
                ):
                    if field in packet_payload:
                        enriched[field] = deepcopy(packet_payload[field])
                enriched["source_provenance"] = deepcopy(source_fields["source_provenance"])
                enriched["source_refs"] = source_refs
                enriched["source_context"] = deepcopy(packet_payload["source_context"])
                enriched["reason"] = packet_payload["reason"]
                for field, value in _aspect_base_contract().items():
                    enriched[field] = value
                enriched.pop("owner_ruling", None)
                enriched.pop("owner_ruling_id", None)
                enriched_rows[str(legacy_row.get("candidate_record_id"))] = committed(enriched)

        for row in base_abilities:
            if (
                str(row.get("mapped_canonical_aspect_id")) == aspect_id
                and str(row.get("candidate_record_id")) not in matched_cat1_ids
            ):
                unmatched_cat1.append(str(row.get("candidate_record_id")))

        first = components[0] if components else None
        matrix_audit_rows.append({
            "canonical_aspect_id": aspect_id,
            "display_name": aspect_name,
            "classification": "BIBLE_BASE_ABILITY",
            "current_projection_state": "BIBLE",
            "implementation_path": "bible_section",
            "source_path": f"{BIBLE_REL_DIR}/{rel_path}",
            "source_section": first["section_title"] if first else "Base Abilities",
            "source_line_start": int(first["source_global_line_start"]) if first else 0,
            "source_line_end": int(components[-1]["source_global_line_end"]) if components else 0,
            "source_file_sha256": pinned[rel_path],
            "source_authority_sha256": pinned[rel_path],
            "source_component_names": [component["component_name"] for component in components],
            "source_component_count": len(components),
            "resolved_component_ids": resolved_ids,
            "resolved_component_count": len(resolved_ids),
            "package_resolution": "bible_extracted",
            "owner_ruling": None,
            "automatic_grant_contract": _aspect_base_contract(),
        })

    enriched_base_abilities = [enriched_rows.get(str(row.get("candidate_record_id")), row) for row in base_abilities]
    component_authority = [resolved_by_runtime_id[key] for key in sorted(resolved_by_runtime_id)]
    if len(resolved_by_aspect) != EXPECTED_ASPECTS or any(not rows for rows in resolved_by_aspect.values()):
        empty = [aspect_id for aspect_id, rows in resolved_by_aspect.items() if not rows]
        raise ValueError(f"Every canonical Aspect must have a resolved automatic base package: {empty}")
    audit = {
        "schema": "Tianxia.CAT3.AspectBaseAbilityAuthorityAudit.v1",
        "matrix_path": f"{BIBLE_REL_DIR}/{ASPECT_BOOK_PREFIX} (Base Abilities sections)",
        "matrix_sha256": inventory_digest,
        "canonical_aspect_count": len(matrix_audit_rows),
        "resolved_aspect_count": len(resolved_by_aspect),
        "source_component_count": sum(row["source_component_count"] for row in matrix_audit_rows),
        "resolved_unique_component_count": len(component_authority),
        "classification_counts": {"BIBLE_BASE_ABILITY": len(matrix_audit_rows)},
        "current_projection_state_counts": {"BIBLE": len(matrix_audit_rows)},
        "preserved_complete_reference_aspects": [],
        "enriched_existing_packet_aspect_count": 0,
        "extracted_source_packet_aspect_count": len(matrix_audit_rows),
        "owner_ruling_aspect_count": 0,
        "owner_rulings": [],
        "unmatched_cat1_base_row_ids": sorted(unmatched_cat1),
        "aspects": matrix_audit_rows,
        "automatic_grant_contract": _aspect_base_contract(),
    }
    return enriched_base_abilities, component_authority, audit, resolved_by_aspect

def normalize(value: str) -> str:
    folded = unicodedata.normalize("NFKD", value).replace("’", "'").replace("‘", "'")
    return re.sub(r"[^a-z0-9]+", " ", folded.casefold()).strip()


def slug(value: str) -> str:
    return normalize(value).replace(" ", "_")


def realm_for_cl(minimum_cl: int) -> str:
    if minimum_cl >= 20:
        return "Immortal"
    if minimum_cl >= 15:
        return "Nascent Soul"
    if minimum_cl >= 10:
        return "Core Formation"
    if minimum_cl >= 5:
        return "Foundation"
    return "Mortal"


def committed(record: dict[str, Any]) -> dict[str, Any]:
    payload = {key: value for key, value in record.items() if key != "record_commitment_sha256"}
    return {**payload, "record_commitment_sha256": sha256_bytes(canonical_bytes(payload))}


@dataclass(frozen=True)
class SourceToken:
    index: int
    source_line: int
    source_column: int
    text: str


@dataclass(frozen=True)
class Heading:
    token_index: int
    line: int
    column: int
    level: int
    title: str
    raw_text: str
    inline_body: str = ""


@dataclass(frozen=True)
class Candidate:
    aspect_name: str
    aspect_heading: Heading
    heading: Heading
    section_heading: Heading
    realm: str
    default_minimum_cl: int
    acquisition_route: str
    access_category: str


def tokenize_source(lines: list[str]) -> list[SourceToken]:
    """Split appended Markdown headings into real logical source boundaries."""
    tokens: list[SourceToken] = []
    for line_number, line in enumerate(lines, 1):
        starts = [0]
        # A Markdown heading marker after prose is a new logical token. Require
        # whitespace before the marker to avoid splitting ordinary hash text.
        starts.extend(match.end() for match in re.finditer(r"(?<=\S)\s+(?=#{1,6}\s)", line))
        starts = sorted(set(starts))
        for offset, start in enumerate(starts):
            end = starts[offset + 1] if offset + 1 < len(starts) else len(line)
            text = line[start:end].strip()
            if text:
                leading = len(line[start:end]) - len(line[start:end].lstrip())
                tokens.append(SourceToken(len(tokens), line_number, start + leading + 1, text))
    return tokens


def _structured_field_segments(text: str) -> list[tuple[str, str, int, int]]:
    """Return exact field segments without crossing a following field."""
    matches = list(STRUCTURED_FIELD_RE.finditer(text))
    if not matches:
        # A separator-less ``Requires X`` field is historical authored syntax,
        # but lowercase prose such as ``require mission reports`` is not a
        # field boundary and must not become an acquisition prerequisite.
        legacy = re.match(r"^\s*(?P<label>Requires?)\s+(?P<body>.+)$", text)
        if legacy is None:
            legacy = re.match(r"(?i)^\s*(?P<label>Available\s+at)\s+(?P<body>.+)$", text)
        if legacy:
            return [(legacy.group("label"), legacy.group("body").strip(), legacy.start("label"), len(text))]
        return []
    rows: list[tuple[str, str, int, int]] = []
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        body = text[match.end():end].strip().strip("-–— ")
        rows.append((match.group("label"), body, match.start(), end))
    return rows


def _top_level_dash(text: str):
    """The first spaced dash in text that sits outside parentheses, or None.

    A dash inside a printed tag ("Star Palace Seed *(Realm Feature — CL 10+)*")
    is part of the title, not a split point."""
    depth = 0
    for match in re.finditer(r"[()]|\s+[-–—]\s+", text):
        token = match.group(0)
        if token == "(":
            depth += 1
        elif token == ")":
            depth = max(0, depth - 1)
        elif depth == 0:
            return match
    return None


def _split_heading_title_and_body(raw_title: str) -> tuple[str, str]:
    title = raw_title.strip()
    package_root = re.match(r"(?i)^(.+?\bPackage)\s+([A-Z][\s\S]+)$", title)
    if package_root:
        return package_root.group(1).strip(), package_root.group(2).strip()
    # Exact structural roots often have explanatory prose appended on the same
    # physical line. Stop at the authored section label.
    structural_root = re.match(
        r"(?i)^(.+?\b(?:TALENTS|VARIANTS|SCRIPTURES|SYNERGIES|INSIGHTS|NOTES|CATALOGUE|CATALOG|TRADITIONS))\s+([A-Z][\s\S]+)$",
        title,
    )
    if structural_root and normalize(structural_root.group(1)) != normalize(title):
        return structural_root.group(1).strip(), structural_root.group(2).strip()
    # Some source rows place the complete effect after the heading name using
    # the same dash glyph normally used for tags.  A lowercase continuation is
    # prose, not a tag list, and belongs in the Talent description.
    dash = _top_level_dash(title)
    if dash:
        continuation = title[dash.end():].strip()
        prose_continuation = continuation[:1].islower() or (
            continuation.endswith((".", "!", "?")) and len(continuation.split()) >= 4
        )
        if prose_continuation:
            return title[:dash.start()].strip(), continuation

    # Preserve tags in the heading while separating obvious prose or explicit
    # prerequisite fields authored on the same line.
    marker = re.search(
        r"\s+(?=(?:Prerequisites?|Requirements?|Requires?|Available\s+at|Use|While|When|You|This|The|An?|If|Once|After|Before|Choose|Gain|Make|Spend)\b)",
        title,
        re.I,
    )
    if marker and _top_level_dash(title[: marker.start()]):
        return title[: marker.start()].strip(), title[marker.end() :].strip()
    quote = re.search(r"\s+[“\"]", title)
    if quote:
        return title[: quote.start()].strip(), title[quote.start() :].strip()
    return title, ""


def parse_heading(token: SourceToken) -> Heading | None:
    match = re.match(r"^(#{1,6})\s+(.+?)\s*$", token.text)
    if not match:
        return None
    title, inline_body = _split_heading_title_and_body(match.group(2).strip())
    return Heading(
        token_index=token.index,
        line=token.source_line,
        column=token.source_column,
        level=len(match.group(1)),
        title=title,
        raw_text=token.text,
        inline_body=inline_body,
    )


def realm_from_heading(title: str) -> str | None:
    folded = title.casefold()
    if "talent" not in folded:
        return None
    for realm in ("Core Formation", "Nascent Soul", "Foundation", "Immortal", "Mortal"):
        if realm.casefold() in folded:
            return realm
    return None


def is_realm_talent_heading(title: str) -> bool:
    return realm_from_heading(title) is not None


def structural_role(title: str) -> str:
    folded = normalize(title)
    if folded == "realm evolutions" or "separate talents" in folded:
        return "category"
    # A printed parenthetical tag ("*(Realm Evolution)*") does not make the name a blocker.
    bare = re.sub(r"[*_]*\([^()]*\)[*_]*", "", title).strip()
    if bare != title.strip() and bare and structural_role(bare) == "candidate":
        return "candidate"
    has_tag_separator = bool(re.search(r"\s[-–—]\s", title))
    if any(folded.startswith(normalize(prefix)) for prefix in STRUCTURAL_PREFIXES):
        return "blocker"
    if folded in STRUCTURAL_EXACT:
        return "blocker"
    if (folded.startswith("secret ") and "inheritance" in folded) or (
        folded.startswith("optional ") and "variant" in folded
    ):
        return "blocker"
    if any(token in folded for token in STRUCTURAL_CONTAINS):
        # Tagged actual Talents such as "Court ... - Domain" remain candidates;
        # untagged section/domain headings remain structure.
        if not has_tag_separator or any(token in folded for token in ("realm feature", "realm evolution talents")):
            return "blocker"
    if (not has_tag_separator and re.search(r"(?i)\btalents\s*$", title)) or folded in {
        "domain", "realm evolutions", "nascent soul form",
    }:
        return "category"
    if re.fullmatch(r"(?:foundation|core formation|nascent soul|immortal) realm evolution", folded):
        return "blocker"
    return "candidate"


_LEGACY_BROAD_USE_CUE_RE = re.compile(
    r"(?i)\b(?:you\s+(?:are|must|cannot|can|have|wear|wield|use)|"
    r"target|creature|object|surface|wall|cliff|structure|ammunition|"
    r"remains|corpse|workpiece|weapon|armor|shield|item|tool|"
    r"while|when|during|after|before|not\s+exhausted|unused|enough|"
    r"wielding|proficien(?:t|cy)|action|reaction|"
    r"bound|grappled|restrained|tethered|bonded\s+companion|adjacent|within\s+range)\b"
)


def _explicit_prerequisite_use_semantics(body: str) -> str | None:
    """Return an exact use-only basis for a mislabeled authored prerequisite.

    The source corpus contains three narrow cases where an authored
    ``Prerequisite`` field includes execution authority. These exceptions are
    recognized by complete clause semantics, never by generic body words.
    """
    folded = normalize(body)
    if folded == "the target is bound grappled restrained or attached to one of your tethers":
        return "exact_target_state_prerequisite"
    if folded == "discovery of the target s true name":
        return "exact_true_name_discovery_subclause"
    if folded.startswith("at the start of your turn while wielding an approved spear weapon choose one posture"):
        return "exact_timing_and_wielding_subclause"
    return None


def _requirement_scope(label: str, body: str) -> str:
    """Separate acquisition authority from state/use requirements.

    An authenticated ``Prerequisite``/``Prerequisites`` field is acquisition
    authority by default. Generic words in its body cannot erase that label.
    Separately tokenized ``Requirement``/``Requires`` fields may be use-scoped
    when their exact semantics describe actor, target, equipment, timing, or
    execution state. Three narrow source-authenticated prerequisite exceptions
    are handled by complete-clause semantics above.
    """
    folded_label = normalize(label)
    if "prerequisite" in folded_label:
        return "use_condition" if _explicit_prerequisite_use_semantics(body) else "acquisition"
    if folded_label.startswith("available at"):
        return "acquisition"
    if folded_label in {"requirement", "requirements", "require", "requires"}:
        return "use_condition" if _LEGACY_BROAD_USE_CUE_RE.search(body) else "acquisition"
    return "acquisition"




def talent_name_and_tags(title: str) -> tuple[str, list[str]]:
    split_at = _top_level_dash(title)
    if split_at is None:
        return title.strip(), []
    name = title[:split_at.start()].strip()
    tag_text = title[split_at.end():].strip()
    tags = [part.strip() for part in tag_text.split(",") if part.strip()]
    return name, tags


def source_block(tokens: list[SourceToken], headings: list[Heading], heading: Heading) -> tuple[str, str, int, int, list[SourceToken]]:
    end_token = len(tokens)
    for following in headings:
        if following.token_index <= heading.token_index:
            continue
        if following.level <= heading.level:
            end_token = following.token_index
            break
    if heading.raw_text.startswith("- "):
        # A bullet card ends at the next top-level bullet.
        for position in range(heading.token_index + 1, end_token):
            if tokens[position].source_column == 1 and tokens[position].text.startswith("- "):
                end_token = position
                break
    block_tokens = tokens[heading.token_index:end_token]
    exact = "\n".join(token.text for token in block_tokens).rstrip()
    description_parts: list[str] = []
    if heading.inline_body:
        description_parts.append(heading.inline_body)
    heading_by_token = {row.token_index: row for row in headings}
    for token in block_tokens[1:]:
        nested = heading_by_token.get(token.index)
        if nested:
            # Nested effect/target/save/result structure remains readable, but
            # Markdown heading markers are not allowed to leak into the runtime
            # description projection.
            description_parts.append(nested.title)
            if nested.inline_body:
                description_parts.append(nested.inline_body)
        else:
            description_parts.append(token.text)
    description = "\n".join(description_parts).strip()
    end_line = block_tokens[-1].source_line if block_tokens else heading.line
    end_column = (block_tokens[-1].source_column + len(block_tokens[-1].text) - 1) if block_tokens else heading.column
    return exact, description, end_line, end_column, block_tokens


def _aspect_label(heading: Heading) -> str:
    label = aspect_heading_label(heading.title)
    if label is None:
        raise UnknownAspectLabel(f"Unknown Aspect heading at line {heading.line}: {heading.title!r}")
    return label


def _category_bullet_candidates(
    tokens: list[SourceToken], category: Heading, end_token: int,
    aspect_name: str, aspect_heading: Heading, root: Heading, realm: str,
) -> dict[int, Candidate]:
    """Top-level bold bullets under a category heading, each one a candidate talent."""
    bullet_re = re.compile(r"^- \*\*(.+?)(?:[:.]\*\*|\*\*[:.])")
    prerequisite_re = re.compile(r"^(?:\*\*)?Prerequisites?(?::\*\*|\*\*:|:)\s*(.*)$")
    minimum_cl = REALM_ENTRY_CL[realm]
    found: dict[int, Candidate] = {}
    seen_bullet = False
    for token in tokens[category.token_index + 1 : end_token]:
        prerequisite = prerequisite_re.match(token.text)
        if prerequisite and not seen_bullet:
            minimum_cl = explicit_minimum_cl(prerequisite.group(1)) or REALM_ENTRY_CL[realm]
        match = bullet_re.match(token.text) if token.source_column == 1 else None
        if not match:
            continue
        seen_bullet = True
        bullet = Heading(
            token_index=token.index,
            line=token.source_line,
            column=token.source_column,
            level=category.level + 1,
            title=match.group(1),
            raw_text=token.text,
            inline_body=token.text[match.end():].strip(),
        )
        found[token.index] = Candidate(
            aspect_name=aspect_name,
            aspect_heading=aspect_heading,
            heading=bullet,
            section_heading=root,
            realm=realm,
            default_minimum_cl=minimum_cl,
            acquisition_route="ordinary-aspect-talent",
            access_category="Open",
        )
    return found


def parse_realm_candidates(tokens: list[SourceToken], headings: list[Heading], aspects: list[Heading]) -> list[Candidate]:
    output: list[Candidate] = []
    for aspect_index, aspect_heading in enumerate(aspects):
        aspect_name = _aspect_label(aspect_heading)
        aspect_end = aspects[aspect_index + 1].token_index if aspect_index + 1 < len(aspects) else len(tokens)
        local = [heading for heading in headings if aspect_heading.token_index < heading.token_index < aspect_end]
        roots = [(index, heading) for index, heading in enumerate(local) if is_realm_talent_heading(heading.title)]
        selected: dict[int, Candidate] = {}
        for root_index, root in roots:
            realm = realm_from_heading(root.title)
            assert realm is not None
            boundary_token = aspect_end
            # Any sibling/ancestor heading closes the realm section. This is the
            # central structural fix that prevents later notes/traditions from
            # leaking into the last realm's Talent output.
            for following in local[root_index + 1 :]:
                if following.level < root.level or (
                    following.level == root.level
                    and (is_realm_talent_heading(following.title) or structural_role(following.title) != "candidate")
                ):
                    boundary_token = following.token_index
                    break
            next_heading = min([h.token_index for h in local if h.token_index > root.token_index] + [boundary_token])
            selected.update(_category_bullet_candidates(tokens, root, next_heading, aspect_name, aspect_heading, root, realm))
            stack: list[tuple[int, str]] = []
            for child in local[root_index + 1 :]:
                if child.token_index >= boundary_token:
                    break
                while stack and stack[-1][0] >= child.level:
                    stack.pop()
                parent_role = stack[-1][1] if stack else "root"
                role = structural_role(child.title)
                if child.level == root.level:
                    parent_role = "root"
                if parent_role in {"candidate", "blocker"}:
                    role = "blocker"
                if role == "candidate":
                    selected[child.token_index] = Candidate(
                        aspect_name=aspect_name,
                        aspect_heading=aspect_heading,
                        heading=child,
                        section_heading=root,
                        realm=realm,
                        default_minimum_cl=REALM_ENTRY_CL[realm],
                        acquisition_route="ordinary-aspect-talent",
                        access_category="Open",
                    )
                if role == "category":
                    next_heading = min([h.token_index for h in local if h.token_index > child.token_index] + [boundary_token])
                    selected.update(_category_bullet_candidates(tokens, child, next_heading, aspect_name, aspect_heading, root, realm))
                stack.append((child.level, role))
        output.extend(selected.values())
    return output


def parse_named_talent_section(
    *, tokens: list[SourceToken], headings: list[Heading], aspects: list[Heading],
    section_title: str, realm: str, acquisition_route: str,
) -> list[Candidate]:
    output: list[Candidate] = []
    for aspect_index, aspect_heading in enumerate(aspects):
        aspect_end = aspects[aspect_index + 1].token_index if aspect_index + 1 < len(aspects) else len(tokens)
        local = [heading for heading in headings if aspect_heading.token_index < heading.token_index < aspect_end]
        for index, root in enumerate(local):
            if normalize(root.title) != normalize(section_title):
                continue
            boundary = aspect_end
            for following in local[index + 1 :]:
                if following.level <= root.level:
                    boundary = following.token_index
                    break
            stack: list[tuple[int, str]] = []
            for child in local[index + 1 :]:
                if child.token_index >= boundary:
                    break
                while stack and stack[-1][0] >= child.level:
                    stack.pop()
                parent_role = stack[-1][1] if stack else "root"
                role = structural_role(child.title)
                if parent_role in {"candidate", "blocker"}:
                    role = "blocker"
                if role == "candidate":
                    output.append(Candidate(
                        aspect_name=_aspect_label(aspect_heading),
                        aspect_heading=aspect_heading,
                        heading=child,
                        section_heading=root,
                        realm=realm,
                        default_minimum_cl=REALM_ENTRY_CL[realm],
                        acquisition_route=acquisition_route,
                        access_category="Open",
                    ))
                stack.append((child.level, role))
    return output


def secret_root_name(title: str) -> str | None:
    match = re.match(r"(?i)^secret\b.*?\binheritances?\b\s*[:–—-]\s*(.+?)\s*$", title)
    if not match:
        return None
    suffix = match.group(1).strip()
    if re.fullmatch(r"(?i)(?:CL\s*\d+\s*(?:\+|or\s+higher)?|(?:Mortal|Foundation|Core\s+Formation|Nascent\s+Soul|Immortal)\s+Realm)", suffix):
        return None
    return suffix


def explicit_minimum_cl(*values: str) -> int | None:
    minimums: list[int] = []
    for value in values:
        minimums.extend(int(match.group(1)) for match in CL_RE.finditer(value))
        for match in REALM_RE.finditer(value):
            key = re.sub(r"\s+", " ", match.group(1)).title()
            if key == "Core Formation":
                realm = key
            elif key == "Nascent Soul":
                realm = key
            else:
                realm = key
            minimums.append(REALM_ENTRY_CL[realm])
    return max(minimums) if minimums else None


def parse_secret_candidates(tokens: list[SourceToken], headings: list[Heading], aspects: list[Heading]) -> list[Candidate]:
    output: list[Candidate] = []
    for aspect_index, aspect_heading in enumerate(aspects):
        aspect_name = _aspect_label(aspect_heading)
        aspect_end = aspects[aspect_index + 1].token_index if aspect_index + 1 < len(aspects) else len(tokens)
        local = [heading for heading in headings if aspect_heading.token_index < heading.token_index < aspect_end]
        roots: list[tuple[int, Heading]] = []
        for index, heading in enumerate(local):
            if not re.match(r"(?i)^secret\b.*\binheritances?\b", heading.title):
                continue
            if any(root.token_index < heading.token_index and root.level < heading.level for _, root in roots):
                continue
            roots.append((index, heading))
        for root_index, root in roots:
            root_minimum = explicit_minimum_cl(root.title) or REALM_ENTRY_CL["Nascent Soul"]
            root_realm = realm_for_cl(root_minimum)
            named = secret_root_name(root.title)
            if named:
                synthetic = replace(root, title=named)
                output.append(Candidate(
                    aspect_name=aspect_name, aspect_heading=aspect_heading, heading=synthetic,
                    section_heading=root, realm=root_realm, default_minimum_cl=root_minimum,
                    acquisition_route="secret-inheritance", access_category="Secret Inheritance",
                ))
                continue
            boundary = aspect_end
            for following in local[root_index + 1 :]:
                if following.level <= root.level:
                    boundary = following.token_index
                    break
            stack: list[tuple[int, str]] = []
            direct_children: list[Heading] = []
            for child in local[root_index + 1 :]:
                if child.token_index >= boundary:
                    break
                while stack and stack[-1][0] >= child.level:
                    stack.pop()
                parent_role = stack[-1][1] if stack else "root"
                role = structural_role(child.title)
                if parent_role in {"candidate", "blocker"}:
                    role = "blocker"
                if parent_role == "root" and role == "candidate":
                    direct_children.append(child)
                stack.append((child.level, role))
            plural_root = bool(re.search(r"(?i)\binheritances\b", root.title))
            selected = [child for child in direct_children if normalize(child.title) != "inheritance limits"] if plural_root else direct_children[:1]
            for child in selected:
                child_name = secret_root_name(child.title)
                if child_name:
                    child = replace(child, title=child_name)
                child_minimum = explicit_minimum_cl(child.title, child.inline_body, root.title) or root_minimum
                output.append(Candidate(
                    aspect_name=aspect_name, aspect_heading=aspect_heading, heading=child,
                    section_heading=root, realm=realm_for_cl(child_minimum), default_minimum_cl=child_minimum,
                    acquisition_route="secret-inheritance", access_category="Secret Inheritance",
                ))
    return output


def read_authority(source_root: Path) -> tuple[bytes, list[str]]:
    book = source_root / BIBLE_REL_DIR / "02_aspects_of_the_dao"
    payload = "\n".join(path.read_text(encoding="utf-8") for path in sorted(book.glob("*.md"))).encode("utf-8")
    return payload, payload.decode("utf-8").splitlines()


def bible_book_file_index(source_root: Path) -> list[tuple[str, int, int]]:
    """(rel_path, first_line, last_line) of each file in read_authority's concatenated book."""
    index: list[tuple[str, int, int]] = []
    first = 1
    for path in sorted((source_root / BIBLE_REL_DIR / "02_aspects_of_the_dao").glob("*.md")):
        count = len(path.read_text(encoding="utf-8").split("\n"))
        index.append((f"02_aspects_of_the_dao/{path.name}", first, first + count - 1))
        first += count
    return index


def bible_book_to_file(index: list[tuple[str, int, int]], book_line: int) -> tuple[str, int]:
    for rel_path, first, last in index:
        if first <= book_line <= last:
            return rel_path, book_line - first + 1
    raise ValueError(f"book line {book_line} is outside 02_aspects_of_the_dao")


def load_prior(source_root: Path, name: str) -> dict[str, Any]:
    return json.loads((source_root / "catalog_authority" / "cat1" / "data" / name).read_text(encoding="utf-8"))


def source_provenance(line: int, column: int, section: str, *, exact_text: str | None = None) -> dict[str, Any]:
    # Draft provenance only: the concatenated-book line is an internal
    # matching anchor. Shipped records get their Bible file/line/hash from
    # _rebind_talent_provenance, or carry no citation fields at all.
    result = {
        "source_pack": SOURCE_PACK,
        "source_version": SOURCE_VERSION,
        "source_authority_sha256": FACTORY_SHA256,
        "source_anchor": f"line:{line}:column:{column}",
        "source_line": line,
        "source_column": column,
        "source_section": section,
    }
    if exact_text is not None:
        result["source_context_sha256"] = sha256_bytes(exact_text.encode("utf-8"))
    return result


def _bible_citation(record_id: str, text: str) -> dict[str, Any] | None:
    """Pinned-Bible provenance for a record's printed text, or None if it does not map.

    Records are compiled from the concatenated pinned-Bible Aspect book; the
    shipped citation must name the live pinned-Bible file that holds the
    text. Resolution is the engine's own pinned-Bible matcher
    (``resolve_bible``), never a mapping table (SRCREBIND1).
    """
    if not record_id or not (text or "").strip():
        return None
    try:
        resolved = resolve_bible(record_id, text)
    except Exception:
        return None
    return resolved[1] if resolved else None


def _bible_printed_talent_name(
    record_id: str, text: str, compendium_name: str,
) -> tuple[str | None, dict[str, Any] | None]:
    """Printed Bible name for a slug talent the Bible matcher cannot find by slug.

    Renamed talents are aliased in the Bible matcher by their TAL_ id, so a
    slug talent whose compendium name no longer prints in the Bible stays
    unresolved and kept its old compendium heading as its display name.
    When the TAL-form id resolves to a Bible heading printing one different
    name, that printed name is the talent's name and its citation is the
    talent's Bible provenance. Talents the slug matcher does resolve keep
    their name (their Bible match is by that very name, or a part of a
    combined heading), and a TAL resolution whose heading prints several
    names or a bullet under a shared heading changes nothing.
    """
    parts = record_id.split(".")
    if len(parts) < 4 or parts[:2] != ["tianxia", "talent"]:
        return None, None
    try:
        resolved = resolve_bible(record_id, text)
    except Exception:
        resolved = None
    if resolved is not None:
        return None, resolved[1]
    try:
        resolved = resolve_bible("TAL_" + "_".join(parts[2:]).upper(), text)
    except Exception:
        return None, None
    if resolved is None:
        return None, None
    bible_text, citation = resolved
    lines = bible_text.splitlines()
    match = re.match(r"^#{1,6}\s+(.*)$", lines[0].strip()) if lines else None
    if not match:
        return None, None
    printed, _qualifier = _clean_headed_name(match.group(1))
    names = _split_combined_names(printed)
    if len(names) != 1 or normalize(names[0]) == normalize(compendium_name):
        return None, None
    return names[0], citation


def _rebind_talent_provenance(
    provenance: dict[str, Any], record_id: str, text: str,
    citation: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """A talent's shipped provenance citing its pinned-Bible file, when it maps there.

    A record with no passage in the pinned Bible ships no citation fields
    (no path, line, anchor or file hash); callers must not demand them.
    """
    if citation is None:
        citation = _bible_citation(record_id, text)
    if citation is None:
        return {
            key: value for key, value in provenance.items()
            if key not in ("source_path", "source_file_sha256", "source_anchor", "source_line", "source_column")
        }
    rebound = dict(provenance)
    rebound["source_path"] = citation["path"]
    rebound["source_line"] = citation["line"]
    rebound["source_file_sha256"] = citation["file_sha256"]
    rebound["source_anchor"] = f"line:{citation['line']}:column:{provenance.get('source_column') or 1}"
    return rebound


def choose_preserved_id(rows: list[dict[str, Any]], display_name: str) -> dict[str, Any]:
    expected_suffix = slug(display_name).upper()
    return sorted(rows, key=lambda row: (
        not str(row["canonical_talent_id"]).upper().endswith(expected_suffix),
        -len(str(row["canonical_talent_id"])), str(row["canonical_talent_id"]),
    ))[0]


def _load_entity_indexes(source_root: Path) -> dict[str, dict[str, list[dict[str, Any]]]]:
    indexes: dict[str, dict[str, list[dict[str, Any]]]] = {}

    def add(kind: str, name: str, target_id: str, aliases: Iterable[str] = (), **metadata: Any) -> None:
        for label in [name, *aliases]:
            key = normalize(label)
            if not key:
                continue
            indexes.setdefault(kind, {}).setdefault(key, []).append({"target_id": target_id, "display_name": name, **metadata})

    paths = json.loads((source_root / "non_aspect_authority" / "authority" / "Tianxia_Path_Index_Master_P2A.json").read_text(encoding="utf-8"))
    for row in paths["paths"]:
        add("path", row["display_name"], row["canonical_id"], [row["display_name"] + " Path"])
    subpaths = json.loads((source_root / "non_aspect_authority" / "authority" / "Tianxia_Subpath_Tradition_Index_Master_P2B.json").read_text(encoding="utf-8"))
    for row in subpaths["entries"]:
        add("subpath_or_tradition", row["display_name"], row["canonical_id"], row.get("aliases") or [])
    methods = json.loads((source_root / "non_aspect_authority" / "authority" / "Tianxia_Methods_Typed_Registry_v0_6.json").read_text(encoding="utf-8"))
    for row in methods["methods"]:
        add("method", row["name"], row["method_id"])
    foundations = json.loads((source_root / "non_aspect_authority" / "authority" / "Foundation_Runtime_Authority_v0_4C.json").read_text(encoding="utf-8"))
    for row in [*foundations["orthodox"], *foundations["theoretical_chakra"]]:
        add("foundation_or_feature", row["display_name"], row["foundation_id"])
        for feature in row.get("feature_labels") or []:
            add("foundation_or_feature", feature, row["foundation_id"])
    return indexes


def _add_structural_authority_indexes(
    source_root: Path, indexes: dict[str, dict[str, list[dict[str, Any]]]], *,
    headings: list[Heading], aspects: list[Heading], candidate_tokens: set[int],
) -> None:
    """Index exact source-backed structure without promoting it to Talents."""
    def add(name: str, target_id: str, *, aspect_name: str | None = None, source_line: int | None = None) -> None:
        key = normalize(name)
        if not key:
            return
        row = {"target_id": target_id, "display_name": name, "aspect_name": aspect_name, "source_line": source_line}
        bucket = indexes.setdefault("structural_authority", {}).setdefault(key, [])
        if any(
            normalize(existing["display_name"]) == normalize(name)
            and normalize(existing.get("aspect_name") or "") == normalize(aspect_name or "")
            for existing in bucket
        ):
            return
        if not any(existing["target_id"] == target_id for existing in bucket):
            bucket.append(row)

    legacy = json.loads((source_root / "catalog" / "aspect_talent_authority_v1.json").read_text(encoding="utf-8"))
    for row in legacy["records"].values():
        if not row.get("selectable_talent"):
            add(row["display_name"], row["record_id"], aspect_name=row.get("aspect_name"))

    for aspect_index, aspect in enumerate(aspects):
        aspect_name = _aspect_label(aspect)
        aspect_suffix = resolve_aspect_id(aspect_name, root=source_root).removeprefix(ASPECT_ID_PREFIX)
        end = aspects[aspect_index + 1].token_index if aspect_index + 1 < len(aspects) else 10**9
        for heading in headings:
            if not (aspect.token_index < heading.token_index < end) or heading.token_index in candidate_tokens:
                continue
            name, _ = talent_name_and_tags(heading.title)
            aliases: list[tuple[str, bool, str | None]] = [(name, False, None)]
            base = re.match(r"(?i)^BASE\s+ABILITY\s+\d+\s*:\s*(.+)$", name)
            if base:
                feature = base.group(1).strip()
                aliases.append((
                    feature,
                    True,
                    f"tianxia.structural.feature.{slug(feature)}",
                ))
            if normalize(name).endswith(" talents"):
                aliases.append((re.sub(r"(?i)\s+TALENTS\s*$", "", name).strip(), False, None))
                realm_category = re.match(
                    r"(?i)^(?:MORTAL|FOUNDATION|CORE\s+FORMATION|NASCENT\s+SOUL|IMMORTAL)\s+REALM\s+(.+?)\s+TALENTS$",
                    name,
                )
                if realm_category:
                    category = realm_category.group(1).strip()
                    aliases.append((
                        category,
                        True,
                        f"tianxia.structural.{aspect_suffix}.talent_category.{slug(category)}",
                    ))
            if normalize(name) == "extra attack and multiattack":
                aliases.extend([("Extra Attack", False, None), ("Multiattack", False, None)])
            for alias, explicit_single_word_alias, target_override in aliases:
                if len(normalize(alias).split()) < 2 and not explicit_single_word_alias:
                    continue
                add(
                    alias,
                    target_override or f"tianxia.structural.{aspect_suffix}.{slug(alias)}",
                    aspect_name=aspect_name,
                    source_line=heading.line,
                )
    # This authenticated structural heading defines two distinct feature names.
    # Preserve both exact names even though the combined heading sits outside
    # the selectable-Talent set.
    for heading in headings:
        if normalize(heading.title) == "extra attack and multiattack":
            for alias in ("Extra Attack", "Multiattack"):
                add(
                    alias,
                    f"tianxia.structural.feature.{slug(alias)}",
                    source_line=heading.line,
                )




def _phrase_occurs(normalized_body: str, phrase: str) -> bool:
    return f" {phrase} " in f" {normalized_body} "


def _exact_reference_occurs(raw_text: str, normalized_body: str, phrase: str) -> bool:
    if not _phrase_occurs(normalized_body, phrase):
        return False
    words = phrase.split()
    if len(words) != 1:
        exact = r"[\s'’\-–—]+".join(re.escape(word) for word in words)
        return re.search(rf"(?i)(?<!\w){exact}(?!\w)", raw_text) is not None
    # A one-word stable name embedded in a hyphenated compound (for example
    # ``world-root pact``) is not an authored reference to the Talent ``Root``.
    return re.search(rf"(?i)(?<![\w-]){re.escape(phrase)}(?![\w-])", raw_text) is not None


def _exact_named_reference_occurs(raw_text: str, normalized_body: str, phrase: str, display_name: str) -> bool:
    """Allow comma separators only for an authority name that contains them."""
    if _exact_reference_occurs(raw_text, normalized_body, phrase):
        return True
    if "," not in display_name or not _phrase_occurs(normalized_body, phrase):
        return False
    words = phrase.split()
    exact = r"[\s,'’\-–—]+".join(re.escape(word) for word in words)
    return re.search(rf"(?i)(?<!\w){exact}(?!\w)", raw_text) is not None


def _consume_phrase(normalized_body: str, phrase: str) -> str:
    return (" " + normalized_body + " ").replace(" " + phrase + " ", " ", 1).strip()


def _compile_prerequisites(
    *, clauses: list[dict[str, Any]], minimum_cl: int, aspect_id: str, aspect_name: str,
    talent_id: str, talent_tags: list[str], talent_source_line: int,
    entity_indexes: dict[str, dict[str, list[dict[str, Any]]]],
    talent_indexes: dict[str, dict[str, list[dict[str, Any]]]],
    drop_unresolved: bool = False,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], str, bool, str | None]:
    predicates: list[dict[str, Any]] = [
        {
            "predicate_id": f"implicit:{talent_id}:minimum_cl",
            "clause_id": None, "alternative_id": None, "scope": "acquisition",
            "kind": "minimum_cl", "value": minimum_cl, "resolution_status": "resolved",
            "source_basis": "strictest explicit numeric/realm constraint or exact authored realm-section entry CL",
        },
        {
            "predicate_id": f"implicit:{talent_id}:owning_aspect",
            "clause_id": None, "alternative_id": None, "scope": "acquisition",
            "kind": "owning_aspect", "target_id": aspect_id, "display_name": aspect_name,
            "resolution_status": "resolved", "source_basis": "exact Aspect section containment",
        },
    ]
    compiled_clauses: list[dict[str, Any]] = []
    unresolved_acquisition: list[str] = []
    unresolved_use: list[str] = []
    all_indexes = {**entity_indexes, "talent": talent_indexes.get(normalize(aspect_name), {})}
    global_talents = talent_indexes.get("*", {})

    for clause in clauses:
        # Preserve authored alternatives. Every alternative is all-of; the clause
        # is any-of. This is deterministic and fail-closed for ambiguous text.
        branch_texts = [part.strip() for part in re.split(r"(?i)\s+or\s+(?!higher\b|above\b)", clause["body"]) if part.strip()]
        if not branch_texts:
            branch_texts = [clause["body"]]
        alternative_rows: list[dict[str, Any]] = []
        clause_unresolved = False
        clause_predicate_ids: list[str] = []
        for branch_index, branch in enumerate(branch_texts, 1):
            alternative_id = f"{clause['clause_id']}:alt:{branch_index}"
            normalized = normalize(branch)
            matched_spans: list[tuple[int, int]] = []
            matched_talent_phrases: list[str] = []
            branch_predicates: list[str] = []

            def add_predicate(kind: str, *, target_id: str | None = None, display_name: str | None = None, value: Any = None, exact: str, status: str = "resolved", reason: str | None = None) -> None:
                pred_id = f"predicate:{sha256_bytes((alternative_id + '|' + kind + '|' + exact + '|' + str(target_id or value)).encode('utf-8'))[:20]}"
                row: dict[str, Any] = {
                    "predicate_id": pred_id, "clause_id": clause["clause_id"], "alternative_id": alternative_id,
                    "scope": clause["scope"], "kind": kind, "resolution_status": status,
                    "raw_text": exact, "source_provenance": clause["source_provenance"],
                }
                if target_id is not None:
                    row["target_id"] = target_id
                if display_name is not None:
                    row["display_name"] = display_name
                if value is not None:
                    row["value"] = value
                if reason:
                    row["owner_reason"] = reason
                predicates.append(row)
                branch_predicates.append(pred_id)

            for match in CL_RE.finditer(branch):
                add_predicate("minimum_cl", value=int(match.group(1)), exact=match.group(0))
                matched_spans.append(match.span())
            for match in REALM_RE.finditer(branch):
                realm = re.sub(r"\s+", " ", match.group(1)).title()
                add_predicate("realm", value=realm, exact=match.group(0))
                matched_spans.append(match.span())

            # Typed counts over an exact authored same-Aspect Talent tag are
            # acquisition authority, not an unresolved text fragment.
            same_aspect_rows = {
                row["target_id"]: row
                for rows in talent_indexes.get(normalize(aspect_name), {}).values()
                for row in rows
            }
            exact_tags = {
                normalize(tag): tag
                for row in same_aspect_rows.values()
                for tag in row.get("tags") or []
                if normalize(tag)
            }
            count_words = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5}
            for match in re.finditer(
                r"(?i)\b(?:at\s+least\s+)?(?P<count>one|two|three|four|five|\d+)\s+(?P<tag>[A-Za-z][A-Za-z '\-–—]+?)\s+talents?\b",
                branch,
            ):
                tag_key = normalize(match.group("tag"))
                if tag_key not in exact_tags:
                    continue
                raw_count = match.group("count").casefold()
                minimum = count_words.get(raw_count, int(raw_count) if raw_count.isdigit() else 0)
                display_tag = exact_tags[tag_key]
                add_predicate(
                    "talent_tag_count", target_id=f"tag:{slug(display_tag)}",
                    display_name=display_tag, value=minimum, exact=match.group(0),
                )
                normalized = _consume_phrase(normalized, normalize(match.group(0)))

            # Exact Talent names are authoritative before any generic Aspect or
            # other catalog alias may consume a word from the name. Same-Aspect
            # exact names win; only a globally unique exact name is a fallback.
            longer_exact_authority = {
                phrase
                for kind, index in entity_indexes.items()
                if kind != "aspect"
                for phrase in index
                if _exact_reference_occurs(branch, normalized, phrase)
            }
            explicit_aspect_names = {
                phrase
                for phrase in entity_indexes.get("aspect", {})
                if _phrase_occurs(normalized, phrase + " aspect")
                or _phrase_occurs(normalized, "aspect of " + phrase)
            }
            talent_candidates: list[tuple[str, dict[str, Any]]] = []
            candidate_phrases = set(all_indexes.get("talent", {})).union(global_talents)
            for phrase in candidate_phrases:
                indexed_rows = [
                    *all_indexes.get("talent", {}).get(phrase, []),
                    *global_talents.get(phrase, []),
                ]
                if not any(
                    _exact_named_reference_occurs(branch, normalized, phrase, row["display_name"])
                    for row in indexed_rows
                ):
                    continue
                if any(
                    longer != phrase and len(longer) > len(phrase) and _phrase_occurs(longer, phrase)
                    for longer in longer_exact_authority.union(explicit_aspect_names)
                ):
                    continue
                same = {
                    row["target_id"]: row for row in all_indexes.get("talent", {}).get(phrase, [])
                    if row["target_id"] != talent_id
                    and _exact_named_reference_occurs(branch, normalized, phrase, row["display_name"])
                }
                global_unique = {
                    row["target_id"]: row for row in global_talents.get(phrase, [])
                    if row["target_id"] != talent_id
                    and _exact_named_reference_occurs(branch, normalized, phrase, row["display_name"])
                }
                target: dict[str, Any] | None = next(iter(same.values())) if len(same) == 1 else None
                pool = same or global_unique
                if target is None and len(pool) > 1:
                    current_tags = {normalize(tag) for tag in talent_tags}
                    tagged = [
                        row for row in pool.values()
                        if current_tags.intersection(normalize(tag) for tag in row.get("tags") or [])
                    ]
                    if len(tagged) == 1:
                        target = tagged[0]
                    else:
                        preceding = [row for row in pool.values() if int(row.get("source_line") or 0) < talent_source_line]
                        if preceding:
                            nearest = sorted(preceding, key=lambda row: (-int(row.get("source_line") or 0), row["target_id"]))
                            if len(nearest) == 1 or nearest[0].get("source_line") != nearest[1].get("source_line"):
                                target = nearest[0]
                if target is None and len(global_unique) == 1:
                    target = next(iter(global_unique.values()))
                if target is not None:
                    talent_candidates.append((phrase, target))
            for phrase, target in sorted(talent_candidates, key=lambda item: (-len(item[0]), item[0])):
                if not _exact_named_reference_occurs(branch, normalized, phrase, target["display_name"]):
                    continue
                add_predicate("talent", target_id=target["target_id"], display_name=target["display_name"], exact=target["display_name"])
                matched_talent_phrases.append(phrase)
                normalized = _consume_phrase(normalized, phrase)

            # Longest exact non-Aspect authority names follow Talent names.
            index_kinds = ["path", "subpath_or_tradition", "method", "foundation_or_feature", "structural_authority"]
            for kind in index_kinds:
                for phrase in sorted(all_indexes.get(kind, {}), key=lambda item: (-len(item), item)):
                    if not _exact_reference_occurs(branch, normalized, phrase):
                        continue
                    matches = all_indexes[kind][phrase]
                    if kind == "structural_authority" and len(phrase.split()) == 1:
                        # A one-word structural name is safe only when it is the
                        # entire authored prerequisite after ordinary CL/realm
                        # syntax is removed.  This admits exact source-backed
                        # features such as ``Interpose`` while still rejecting
                        # incidental prose such as ``comparable source`` and
                        # hyphen compounds such as ``world-root pact``.
                        category_clause = normalize(REALM_RE.sub(" ", CL_RE.sub(" ", branch)))
                        category_clause = re.sub(
                            r"\b(?:and|or|the|a|an|to|of|with|access|must|have|has|requires|required|"
                            r"requirement|prerequisite|aspect|path|realm|talent|talents|one|any|either|"
                            r"higher|above|at|least)\b",
                            " ", category_clause,
                        )
                        category_clause = re.sub(r"\s+", " ", category_clause).strip()
                        if category_clause != phrase:
                            continue
                    if kind == "structural_authority":
                        explicit_feature = [
                            row for row in matches
                            if str(row.get("target_id") or "").startswith("tianxia.structural.feature.")
                        ]
                        if explicit_feature:
                            matches = explicit_feature
                    unique = {row["target_id"]: row for row in matches}
                    same_aspect = {
                        row["target_id"]: row for row in matches
                        if not row.get("aspect_name") or normalize(row["aspect_name"]) == normalize(aspect_name)
                    }
                    target = next(iter(same_aspect.values())) if len(same_aspect) == 1 else (next(iter(unique.values())) if len(unique) == 1 else None)
                    if target is not None:
                        add_predicate(kind, target_id=target["target_id"], display_name=target["display_name"], exact=target["display_name"])
                        normalized = _consume_phrase(normalized, phrase)

            # Generic Aspect aliases are deliberately last.
            for phrase in sorted(entity_indexes.get("aspect", {}), key=lambda item: (-len(item), item)):
                aspect_phrase = phrase + " aspect"
                aspect_of_phrase = "aspect of " + phrase
                if _phrase_occurs(normalized, aspect_phrase) or _phrase_occurs(normalized, aspect_of_phrase):
                    matches = entity_indexes["aspect"][phrase]
                    if len({row["target_id"] for row in matches}) == 1:
                        target = matches[0]
                        add_predicate("aspect", target_id=target["target_id"], display_name=target["display_name"], exact=target["display_name"])
                        normalized = _consume_phrase(normalized, aspect_phrase)
                        normalized = _consume_phrase(normalized, aspect_of_phrase)

            # Remove numeric/realm tokens and ordinary connective language before
            # determining whether authored authority remains unresolved.
            residual = CL_RE.sub(" ", branch)
            residual = REALM_RE.sub(" ", residual)
            for predicate_id in branch_predicates:
                row = next(item for item in predicates if item["predicate_id"] == predicate_id)
                exact = row.get("raw_text") or row.get("display_name") or ""
                if exact:
                    residual = re.sub(re.escape(exact), " ", residual, flags=re.I)
            # A renamed talent matched by its compendium phrase: the shipped
            # display name is not in the branch, so remove the matched phrase
            # itself or its words read as residual equipment/provenance.
            for phrase in matched_talent_phrases:
                words = phrase.split()
                if words:
                    residual = re.sub(
                        r"[\s,'’\-–—]+".join(re.escape(word) for word in words),
                        " ", residual, flags=re.I,
                    )
            # Use the already-consumed normalized branch for the resolution
            # decision. Raw-text removal is retained only for owner-readable
            # evidence; it cannot reintroduce punctuation fragments.
            normalized_residual = CL_RE.sub(" ", normalized)
            normalized_residual = REALM_RE.sub(" ", normalized_residual)
            normalized_residual = re.sub(
                r"\b(?:and|or|the|a|an|to|of|with|access|must|have|has|requires|required|requirement|prerequisite|aspect|path|realm|talent|one|any|either|higher|above|at|least)\b",
                " ", normalized_residual,
            )
            normalized_residual = re.sub(r"\s+", " ", normalized_residual).strip()

            provenance_terms = re.findall(
                r"(?i)\b(?:teacher|master|scripture|inheritance|revelation|permission|gm|story|sect|manual|lineage|bloodline|authority|initiation)\b",
                residual,
            )
            equipment_terms = re.findall(
                r"(?i)\b(?:supplies|cauldron|weapon|armor|shield|tool|instrument|item|talisman|forge|workshop|material|equipment)\b",
                residual,
            )
            if provenance_terms:
                add_predicate(
                    "acquisition_provenance", value=sorted({normalize(term) for term in provenance_terms}), exact=branch,
                    reason="Exact teacher/scripture/inheritance/story provenance must be recorded.",
                )
                normalized_residual = ""
            elif equipment_terms:
                add_predicate(
                    "equipment_or_use_condition", value=branch, exact=branch,
                    reason="The exact authored equipment or use condition must be evidenced when relevant.",
                )
                normalized_residual = ""

            if normalized_residual:
                reason = f"Unresolved exact authority phrase: {normalized_residual}"
                add_predicate("unresolved", value=normalized_residual, exact=branch, status="unresolved", reason=reason)
                clause_unresolved = True
                if not drop_unresolved:
                    (unresolved_acquisition if clause["scope"] == "acquisition" else unresolved_use).append(reason)
            clause_predicate_ids.extend(branch_predicates)
            alternative_rows.append({
                "alternative_id": alternative_id,
                "operator": "all_of",
                "raw_text": branch,
                "predicate_ids": branch_predicates,
            })
        compiled_clauses.append({
            **clause,
            "operator": "any_of",
            "alternatives": alternative_rows,
            "resolution_status": "unresolved" if any(
                next(pred for pred in predicates if pred["predicate_id"] == pid)["resolution_status"] == "unresolved"
                for alt in alternative_rows for pid in alt["predicate_ids"]
            ) else "resolved",
        })
        if drop_unresolved and clause_unresolved:
            # A printed Bible prerequisite this typed form cannot express is
            # not enforced: the line stays as text (raw_prerequisite_text)
            # and neither its clause nor its predicates are published.
            drop_ids = set(clause_predicate_ids)
            predicates[:] = [row for row in predicates if row["predicate_id"] not in drop_ids]
            compiled_clauses.pop()

    if unresolved_acquisition:
        status = "UNRESOLVED_FAIL_CLOSED"
        safe = False
        unresolved_reason = "; ".join(sorted(set(unresolved_acquisition)))
    elif unresolved_use:
        status = "TYPED_ACQUISITION_USE_CONDITION_UNRESOLVED"
        safe = True
        unresolved_reason = "; ".join(sorted(set(unresolved_use)))
    else:
        status = "TYPED"
        safe = True
        unresolved_reason = None
    return predicates, compiled_clauses, status, safe, unresolved_reason


def _secret_child_options(candidate: Candidate, headings: list[Heading]) -> list[dict[str, Any]]:
    """Project sibling result modes as child choices of one singular inheritance."""
    if candidate.acquisition_route != "secret-inheritance":
        return []
    if re.search(r"(?i)\binheritances\b", candidate.section_heading.title):
        return []
    rows: list[dict[str, Any]] = []
    for heading in headings:
        if heading.token_index <= candidate.heading.token_index:
            continue
        if heading.level < candidate.heading.level:
            break
        if heading.level != candidate.heading.level:
            continue
        if normalize(heading.title) == "inheritance limits":
            break
        rows.append({
            "choice_id": f"{slug(candidate.heading.title)}.{slug(heading.title)}",
            "display_name": heading.title,
            "source_provenance": source_provenance(
                heading.line,
                heading.column,
                f"{aspect_display_label(candidate.aspect_name)}",
                exact_text=heading.raw_text,
            ),
        })
    return rows


def _explicit_access_category(candidate: Candidate, tags: list[str], block_tokens: list[SourceToken]) -> tuple[str, list[dict[str, Any]]]:
    category = candidate.access_category
    evidence: list[dict[str, Any]] = []
    explicit_values: list[tuple[str, int, int]] = []
    for tag in tags:
        folded = normalize(tag)
        if folded in {"forbidden", "forbidden legacy", "restricted", "secret", "secret inheritance"}:
            explicit_values.append((tag, candidate.heading.line, candidate.heading.column))
    for token in block_tokens:
        plain = re.sub(r"[*_`]", "", token.text).strip()
        match = ACCESS_FIELD_RE.match(plain)
        if match:
            explicit_values.append((match.group(1), token.source_line, token.source_column))
        elif normalize(plain) in {"forbidden", "forbidden legacy", "restricted", "secret", "secret inheritance"}:
            explicit_values.append((plain, token.source_line, token.source_column))
    for value, line, column in explicit_values:
        folded = normalize(value)
        if "forbidden" in folded:
            category = "Forbidden Legacy"
        elif "secret" in folded or "inheritance" in folded:
            category = "Secret Inheritance"
        elif "restricted" in folded:
            category = "Restricted"
        evidence.append({"value": value, "source_provenance": source_provenance(line, column, f"{aspect_display_label(candidate.aspect_name)}", exact_text=value)})
    if category != "Open" and not evidence:
        evidence.append({
            "value": candidate.section_heading.title,
            "source_provenance": source_provenance(candidate.section_heading.line, candidate.section_heading.column, f"{aspect_display_label(candidate.aspect_name)}", exact_text=candidate.section_heading.raw_text),
        })
    return category, evidence


def _migration_evidence(*, aspect: str, display_name: str, source_provenance_row: dict[str, Any], exact_text: str, record_commitment: str | None = None) -> dict[str, Any]:
    evidence = {
        "source_pack": SOURCE_PACK,
        "source_path": source_provenance_row.get("source_path") or "",
        "source_file_sha256": source_provenance_row.get("source_file_sha256") or "",
        "source_authority_sha256": FACTORY_SHA256,
        "source_anchor": source_provenance_row.get("source_anchor") or "",
        "source_context_sha256": sha256_bytes(exact_text.encode("utf-8")),
        "owning_aspect": aspect,
        "display_name": display_name,
    }
    if record_commitment:
        evidence["canonical_record_commitment_sha256"] = record_commitment
    return evidence


def build(source_root: Path, output_root: Path) -> dict[str, Any]:
    _, physical_lines = read_authority(source_root)
    tokens = tokenize_source(physical_lines)
    headings = [heading for token in tokens if (heading := parse_heading(token))]
    aspects = [heading for heading in headings if heading.level == 1 and aspect_heading_label(heading.title)]
    aspect_ids = {_aspect_label(heading): resolve_aspect_id(heading.title, root=source_root) for heading in aspects}
    if len(aspects) != EXPECTED_ASPECTS:
        raise ValueError(f"Expected 85 exact Aspect sections, found {len(aspects)}")
    if len(set(aspect_ids.values())) != EXPECTED_ASPECTS:
        raise ValueError("Duplicate canonical Aspect heading identities")

    candidates = parse_realm_candidates(tokens, headings, aspects)
    candidates.extend(parse_named_talent_section(tokens=tokens, headings=headings, aspects=aspects, section_title="BASIC SHADOW TALENTS", realm="Mortal", acquisition_route="ordinary-aspect-talent"))
    candidates.extend(parse_named_talent_section(tokens=tokens, headings=headings, aspects=aspects, section_title="SCRIPT-SEALED MECHANIST TALENTS", realm="Mortal", acquisition_route="variant-specific-talent"))
    candidates.extend(parse_secret_candidates(tokens, headings, aspects))
    unique_candidates = {(row.aspect_name, row.heading.token_index): row for row in candidates}
    candidates = sorted(unique_candidates.values(), key=lambda row: (row.aspect_heading.token_index, row.heading.token_index))

    prior_aspect_names = {
        row["canonical_aspect_id"]: row["display_name"]
        for row in load_prior(source_root, "canonical_aspects.v1.json")["records"]
    }
    names_to_ids = {**{name: aspect_id for aspect_id, name in prior_aspect_names.items()}, **aspect_ids}
    old_talents = load_prior(source_root, "canonical_talents.v1.json")["records"]
    old_by_key: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in old_talents:
        old_by_key[(row["owning_canonical_aspect_id"], normalize(talent_identity_name(row["display_name"])))].append(row)
    # A printed Talent keeps its reviewed final's id (the identity authority);
    # the CAT1 prior only supplies an alias id where no final names it.
    reviewed_talent_ids = _reviewed_identities(source_root, aspect_ids.values())

    entity_indexes = _load_entity_indexes(source_root)
    entity_indexes["aspect"] = {}
    for name, aspect_id in names_to_ids.items():
        labels = [name]
        if name.casefold().startswith("the "):
            labels.append(name[4:])
        for label in labels:
            entity_indexes["aspect"].setdefault(normalize(label), []).append({"target_id": aspect_id, "display_name": name})
    for row in load_prior(source_root, "aspect_aliases_and_labels.v1.json")["records"]:
        if row.get("canonical_aspect_id") in aspect_ids.values():
            entity_indexes["aspect"].setdefault(normalize(row["label"]), []).append({
                "target_id": row["canonical_aspect_id"],
                "display_name": row.get("canonical_display_name") or row["label"],
            })

    pin = _bible_pin(source_root)
    base_components = _bible_base_components(source_root, pin)
    bible_file_by_aspect = {
        aspect_id: info["rel_path"]
        for aspect_id, info in base_components.items()
    }
    printed_name_forms = _printed_name_forms(source_root, pin, base_components)

    drafts: list[dict[str, Any]] = []
    book_index = bible_book_file_index(source_root)
    used_ids: set[str] = set()
    preserved_by_candidate: dict[int, list[dict[str, Any]]] = {}
    for candidate in candidates:
        display_name, tags = talent_name_and_tags(candidate.heading.title)
        exact_text, description, end_line, end_column, block_tokens = source_block(tokens, headings, candidate.heading)
        aspect_id = aspect_ids[candidate.aspect_name]
        bible_entry: BibleEntry | None = None
        bible_rel_path = bible_file_by_aspect.get(aspect_id)
        if bible_rel_path:
            try:
                bible_entry = bible_entry_by_name(bible_rel_path, display_name)
            except ValueError:
                bible_entry = None
        bible_clause = _bible_prerequisite_clause(pin, bible_entry) if bible_entry else None
        clauses = [bible_clause] if bible_clause else []
        if bible_entry:
            clauses.extend(_bible_lead_clauses(pin, bible_entry, printed_name_forms)[0])
        printed_cl_values = [
            value for value in (_minimum_cl_from_prerequisite(clause["body"]) for clause in clauses)
            if value is not None
        ]
        minimum_cl = max(printed_cl_values) if printed_cl_values else None
        if minimum_cl is None and bible_entry is not None:
            minimum_cl = bible_entry.cultivation_level
        if minimum_cl is None:
            minimum_cl = candidate.default_minimum_cl
        identity_name = talent_identity_name(display_name)
        preserved_rows = old_by_key.get((aspect_id, normalize(identity_name)), [])
        preserved = choose_preserved_id(preserved_rows, identity_name) if preserved_rows else None
        aspect_suffix = aspect_id.removeprefix(ASPECT_ID_PREFIX)
        reviewed_talent_id = reviewed_talent_ids.get((aspect_id, normalize(identity_name)))
        talent_id = reviewed_talent_id or (preserved["canonical_talent_id"] if preserved else f"tianxia.talent.{aspect_suffix}.{slug(identity_name)}")
        if talent_id in used_ids:
            talent_id = f"{talent_id}.{slug(candidate.realm)}"
        if talent_id in used_ids:
            talent_id = f"{talent_id}.{sha256_bytes((candidate.heading.title + str(candidate.heading.token_index)).encode('utf-8'))[:10]}"
        if talent_id in used_ids:
            raise ValueError(f"Canonical Talent ID collision: {talent_id}")
        used_ids.add(talent_id)
        access_category, access_evidence = _explicit_access_category(candidate, tags, block_tokens)
        provenance = source_provenance(candidate.heading.line, candidate.heading.column, candidate.aspect_heading.title, exact_text=exact_text)
        compendium_name = display_name
        printed_name, _ = _bible_printed_talent_name(talent_id, exact_text, display_name)
        # The card's own printed lines: heading line to block end, both book lines.
        book_rel, line_start = bible_book_to_file(book_index, candidate.heading.line)
        _, line_end = bible_book_to_file(book_index, end_line)
        span = bible_line_span(book_rel, line_start, line_end)
        bible_citation = {
            "path": "authority/bible/" + span.rel_path, "line": span.line_start, "end_line": span.line_end,
            "file_sha256": span.file_sha256, "text_sha256": span.section_sha256,
        }
        if printed_name is not None:
            display_name = printed_name
        drafts.append({
            "candidate": candidate, "canonical_talent_id": talent_id, "display_name": display_name,
            "compendium_name": compendium_name, "bible_citation": bible_citation,
            "tags": tags, "exact_text": exact_text, "description": description, "end_line": end_line,
            "end_column": end_column, "clauses": clauses, "minimum_cl": minimum_cl,
            "access_category": access_category, "access_evidence": access_evidence,
            "bible_entry": bible_entry, "bible_rel_path": bible_rel_path,
            "source_provenance": provenance, "preserved": preserved,
            "child_options": _secret_child_options(candidate, headings),
        })
        preserved_by_candidate[candidate.heading.token_index] = preserved_rows

    # One printed trailing tag becomes the card's own name_tag.  A tag stays
    # in the display name only when another card in the same Aspect would
    # otherwise have the same display name.
    card_name_groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for draft in drafts:
        short_name, name_tag = split_name_tag(draft["display_name"])
        draft["card_name"] = short_name
        draft["name_tag"] = name_tag
        aspect_id = aspect_ids[draft["candidate"].aspect_name]
        card_name_groups[(aspect_id, normalize(short_name))].append(draft)
    for group in card_name_groups.values():
        if len(group) < 2:
            continue
        for draft in group:
            draft["card_name"] = draft["display_name"]

    _add_structural_authority_indexes(
        source_root, entity_indexes, headings=headings, aspects=aspects,
        candidate_tokens={row.heading.token_index for row in candidates},
    )

    talent_indexes: dict[str, dict[str, list[dict[str, Any]]]] = {"*": {}}
    for draft in drafts:
        row = {
            "target_id": draft["canonical_talent_id"], "display_name": draft["display_name"],
            "tags": draft["tags"], "source_line": draft["source_provenance"]["source_line"],
            "aspect_name": draft["candidate"].aspect_name,
        }
        labels = [draft["display_name"]]
        if normalize(draft["compendium_name"]) != normalize(draft["display_name"]):
            labels.append(draft["compendium_name"])
        if draft["display_name"].casefold().startswith("the "):
            labels.append(draft["display_name"][4:])
        if ":" in draft["display_name"]:
            prefix, suffix = (part.strip() for part in draft["display_name"].split(":", 1))
            labels.extend([prefix, suffix])
        if "domain" in normalize(draft["display_name"]):
            labels.extend(draft["tags"])
            labels.extend(f"{draft['display_name']} {tag}" for tag in draft["tags"])
        # Printed-name resolution: a prerequisite span names the talent as
        # printed in the Bible, which is not always the candidate display
        # name. Register the printed entry name for this draft. When no
        # entry matched by display name, the printed entry whose lead
        # parenthetical is exactly this candidate's display name in the
        # same aspect file is the same talent under its printed name
        # (one such entry only; never guessed from loose words).
        if draft.get("bible_entry") is not None:
            labels.append(draft["bible_entry"].name)
        elif draft.get("bible_rel_path"):
            aliased = [
                entry for entry in bible_entries(draft["bible_rel_path"])
                if normalize(_bible_lead_segment(entry)[0] or "") == normalize(draft["display_name"])
                and normalize(draft["display_name"])
            ]
            if len(aliased) == 1:
                labels.append(aliased[0].name)
        aspect_key = normalize(draft["candidate"].aspect_name)
        for label in labels:
            key = normalize(label)
            if not key:
                continue
            talent_indexes.setdefault(aspect_key, {}).setdefault(key, []).append(row)
            talent_indexes["*"].setdefault(key, []).append(row)

    talents: list[dict[str, Any]] = []
    migrations: list[dict[str, Any]] = []
    candidate_by_key: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for draft in drafts:
        candidate: Candidate = draft["candidate"]
        predicates, compiled_clauses, status, safe, unresolved_reason = _compile_prerequisites(
            clauses=draft["clauses"], minimum_cl=draft["minimum_cl"],
            aspect_id=aspect_ids[candidate.aspect_name], aspect_name=candidate.aspect_name,
            talent_id=draft["canonical_talent_id"], talent_tags=draft["tags"],
            talent_source_line=draft["source_provenance"]["source_line"],
            entity_indexes=entity_indexes, talent_indexes=talent_indexes,
            drop_unresolved=True,
        )
        if draft["access_category"] != "Open" and not any(
            row["kind"] == "acquisition_provenance" and row["scope"] == "acquisition"
            for row in predicates
        ):
            predicates.append({
                "predicate_id": f"implicit:{draft['canonical_talent_id']}:access_provenance",
                "clause_id": None, "alternative_id": None, "scope": "acquisition",
                "kind": "acquisition_provenance", "value": draft["access_category"],
                "resolution_status": "resolved",
                "owner_reason": f"{draft['access_category']} content requires exact acquisition provenance.",
                "source_basis": "authenticated access classification on the canonical Talent record",
            })
        aliases: list[str] = []
        talent_citation = draft["bible_citation"]
        shipped_access_evidence = [
            {**evidence, "source_provenance": _rebind_talent_provenance(
                evidence["source_provenance"], draft["canonical_talent_id"], draft["exact_text"],
                citation=talent_citation)}
            for evidence in draft["access_evidence"]
        ]
        shipped_child_options = []
        for child in draft["child_options"]:
            child_citation = None
            if draft.get("bible_rel_path"):
                try:
                    child_entry = bible_entry_by_name(draft["bible_rel_path"], child["display_name"])
                except ValueError:
                    child_entry = None
                if child_entry is not None:
                    child_citation = {
                        "path": "authority/bible/" + child_entry.rel_path,
                        "line": child_entry.line_start,
                        "file_sha256": child_entry.file_sha256,
                    }
            shipped_child_options.append({
                **child,
                "source_provenance": _rebind_talent_provenance(
                    child["source_provenance"], "", "", citation=child_citation),
            })
        record_payload = {
            "canonical_talent_id": draft["canonical_talent_id"],
            "display_name": draft["card_name"],
            "exact_heading": candidate.heading.raw_text,
            "owning_canonical_aspect_id": aspect_ids[candidate.aspect_name],
            "owning_canonical_aspect_name": candidate.aspect_name,
            "membership_kind": "exact-authored-aspect-membership",
            "minimum_cl": draft["minimum_cl"],
            "realm_band": realm_for_cl(draft["minimum_cl"]),
            "section_realm": candidate.realm,
            "tags": draft["tags"],
            "raw_prerequisite_text": "\n".join(dict.fromkeys(clause.get("source_field_raw_text", clause["raw_text"]) for clause in draft["clauses"])),
            "prerequisite_clauses": compiled_clauses,
            "typed_prerequisites": predicates,
            "prerequisite_evaluation_status": status,
            "creator_selectability_can_be_evaluated_safely": safe,
            "unresolved_reason": unresolved_reason,
            "access_category": draft["access_category"],
            "access_classification_evidence": shipped_access_evidence,
            "acquisition_provenance_required": draft["access_category"] != "Open" or any(p["kind"] == "acquisition_provenance" and p["scope"] == "acquisition" for p in predicates),
            "creator_access_semantics": "RECORD_PROVENANCE_ON_INITIAL_SELECTION; REQUIRE_EXACT_EVIDENCE_POST_CREATION",
            "acquisition_routes": [candidate.acquisition_route],
            "child_options": shipped_child_options,
            "ordinary_talent": candidate.acquisition_route == "ordinary-aspect-talent",
            "free_aspect_talent_eligible": candidate.acquisition_route == "ordinary-aspect-talent" and draft["access_category"] == "Open",
            "automatic_grant": "(Automatic" in candidate.heading.title,
            "background_only": False,
            "full_exact_source_text": draft["exact_text"],
            "full_description": draft["description"],
            "source_text_end_line": draft["end_line"],
            "source_text_end_column": draft["end_column"],
            # The draft keeps the concatenated-book line for
            # prerequisite/migration matching; the shipped record cites the
            # pinned Bible file, or carries no citation fields.
            "source_provenance": _rebind_talent_provenance(
                draft["source_provenance"], draft["canonical_talent_id"], draft["exact_text"],
                citation=talent_citation),
            "preserved_legacy_id": draft["canonical_talent_id"] if draft["preserved"] else None,
            "migration_aliases": aliases,
            "compiler_version": COMPILER_VERSION,
        }
        if draft["name_tag"] is not None:
            record_payload["name_tag"] = draft["name_tag"]
        record = committed(record_payload)
        # Exact duplicate legacy IDs bind only after the canonical record has a
        # commitment, so migration evidence can identify the precise target.
        preserved_rows = preserved_by_candidate[candidate.heading.token_index]
        for duplicate in preserved_rows:
            duplicate_id = duplicate["canonical_talent_id"]
            if duplicate_id == record["canonical_talent_id"]:
                continue
            aliases.append(duplicate_id)
            migrations.append({
                "legacy_id": duplicate_id, "canonical_id": record["canonical_talent_id"],
                "record_type": "talent", "migration_kind": "EXACT_DUPLICATE_ALIAS",
                "evidence": _migration_evidence(
                    aspect=candidate.aspect_name, display_name=draft["display_name"],
                    source_provenance_row=record_payload["source_provenance"], exact_text=draft["exact_text"],
                    record_commitment=record["record_commitment_sha256"],
                ),
            })
        if aliases:
            record_payload["migration_aliases"] = sorted(aliases)
            record = committed(record_payload)
            # Refresh target commitment in those migration rows.
            for migration in migrations[-len(aliases):]:
                migration["evidence"]["canonical_record_commitment_sha256"] = record["record_commitment_sha256"]
        talents.append(record)
        candidate_by_key[(aspect_ids[candidate.aspect_name], normalize(talent_identity_name(draft["display_name"])))].append(record)
        if normalize(draft["compendium_name"]) != normalize(draft["display_name"]):
            candidate_by_key[(aspect_ids[candidate.aspect_name], normalize(talent_identity_name(draft["compendium_name"])))].append(record)

    # Unmatched prior Talent IDs ship no legacy finding: they are retired
    # prior projections that no runtime reader selects, and old saves start
    # fresh. They are never guessed onto a containing record.

    old_mixed = load_prior(source_root, "mixed_candidate_classification.v1.json")["records"]
    quarantined_prior = [row for row in old_mixed if row["cat1_classification"] == "AMBIGUOUS_REQUIRES_AUTHORITY_DECISION"]
    quarantine: list[dict[str, Any]] = []
    draft_by_id = {draft["canonical_talent_id"]: draft for draft in drafts}
    draft_line_by_id = {
        draft["canonical_talent_id"]: draft["source_provenance"]["source_line"] for draft in drafts
    }
    for row in quarantined_prior:
        aspect_name = {"Fencing": "The Piercing Needle", "Chains / Meridian": "Chains", "Pressure Points / Meridian": "Pressure Points"}.get(row.get("source_label") or "", row.get("source_label") or "")
        try:
            aspect_id = resolve_aspect_id(aspect_name, root=source_root)
        except UnknownAspectLabel:
            aspect_id = None  # Non-Aspect labels in the mixed catalog stay quarantined.
        identity_key = (aspect_id, normalize(talent_identity_name(row["display_name"])))
        matches = candidate_by_key.get(identity_key, [])
        # Exact resolution additionally requires a source-context anchor/hash. A
        # name-only match remains quarantined.
        context = row.get("source_context") or {}
        heading_lines = {
            int(hit["line"])
            for hit in (context.get("exact_name_heading_hits") or [])
            if isinstance(hit, dict) and str(hit.get("line") or "").isdigit()
        } if isinstance(context, dict) else set()
        # Heading hits cite compendium lines; shipped records cite Bible
        # lines, so match on each draft's compendium line.
        exact_matches = [
            target for target in matches
            if draft_line_by_id.get(target["canonical_talent_id"]) in heading_lines
        ]
        if len(exact_matches) == 1:
            target = exact_matches[0]
            alias = row["candidate_record_id"]
            payload = {key: value for key, value in target.items() if key != "record_commitment_sha256"}
            payload["migration_aliases"] = sorted(set(payload["migration_aliases"] + [alias]))
            refreshed = committed(payload)
            talents[talents.index(target)] = refreshed
            candidate_by_key[identity_key] = [refreshed if item is target else item for item in matches]
            migrations.append({
                "legacy_id": alias, "canonical_id": refreshed["canonical_talent_id"], "record_type": "talent",
                "migration_kind": "EXACT_QUARANTINE_IDENTITY_RESOLUTION",
                "evidence": _migration_evidence(
                    aspect=aspect_name, display_name=row["display_name"],
                    source_provenance_row=refreshed["source_provenance"],
                    exact_text=refreshed["full_exact_source_text"],
                    record_commitment=refreshed["record_commitment_sha256"],
                ),
            })
        else:
            quarantine.append(committed({
                "candidate_record_id": row["candidate_record_id"], "display_name": row["display_name"],
                "source_label": row.get("source_label"), "status": "QUARANTINED_EXACT_DECISION_REQUIRED",
                "reason": row.get("reason"), "source_context": row.get("source_context"),
                "resolution_attempt": "Exact source identity was not uniquely established; normalized display-name equality is insufficient.",
            }))

    memberships = [committed({
        "membership_id": f"membership:{row['canonical_talent_id']}:{row['owning_canonical_aspect_id']}",
        "canonical_talent_id": row["canonical_talent_id"], "canonical_aspect_id": row["owning_canonical_aspect_id"],
        "canonical_aspect_name": row["owning_canonical_aspect_name"], "edge_kind": row["membership_kind"],
        "source_provenance": row["source_provenance"],
    }) for row in talents]

    by_aspect = Counter(row["owning_canonical_aspect_name"] for row in talents)
    ordinary_by_aspect = Counter(row["owning_canonical_aspect_name"] for row in talents if row["ordinary_talent"])
    aspect_records: list[dict[str, Any]] = []
    for index, aspect_heading in enumerate(aspects):
        name = _aspect_label(aspect_heading)
        end_token = aspects[index + 1].token_index if index + 1 < len(aspects) else len(tokens)
        exact_section = "\n".join(token.text for token in tokens[aspect_heading.token_index:end_token]).rstrip()
        aspect_id = aspect_ids[name]
        aliases_for_aspect: list[str] = []
        if aspect_id == "tianxia.aspect.the_piercing_needle":
            aliases_for_aspect.append("Fencing")
        if aspect_id == "tianxia.aspect.harvesting_gathering":
            aliases_for_aspect.extend(["Harvesting", "Harvesting-Gathering", "Harvesting and Gathering"])
        aspect_citation = None
        aspect_rel_path = bible_file_by_aspect.get(aspect_id)
        if aspect_rel_path:
            try:
                aspect_section = bible_section(aspect_rel_path, aspect_heading.title)
            except ValueError:
                aspect_section = None
            if aspect_section is not None:
                aspect_citation = {
                    "path": "authority/bible/" + aspect_section.rel_path,
                    "line": aspect_section.line_start,
                    "file_sha256": aspect_section.file_sha256,
                }
        aspect_records.append(committed({
            "canonical_aspect_id": aspect_id, "display_name": name, "aliases": aliases_for_aspect,
            "talent_count": by_aspect[name], "ordinary_talent_count": ordinary_by_aspect[name],
            "automatic_base_abilities": [], "full_exact_source_text": exact_section,
            "source_section_end_line": tokens[end_token - 1].source_line if end_token else aspect_heading.line,
            "source_provenance": _rebind_talent_provenance(source_provenance(aspect_heading.line, aspect_heading.column, aspect_heading.title, exact_text=exact_section), aspect_id, exact_section, citation=aspect_citation),
            "compiler_version": COMPILER_VERSION,
        }))

    aliases = [committed({
        "label": label, "label_classification": classification,
        "canonical_aspect_id": names_to_ids.get(target) if target else None, "canonical_aspect_name": target,
        "owner_ruling": "Fencing is a legacy/content-family alias of The Piercing Needle." if label == "Fencing" else "Noncanonical label is classified without promotion to an Aspect.",
    }) for label, (classification, target) in sorted(NONCANONICAL_LABELS.items())]

    background_routes = load_prior(source_root, "background_origin_talent_routes.v1.json")["records"]
    raw_base_abilities = [row for row in old_mixed if row["cat1_classification"] == "BASE_ASPECT_ABILITY"]
    # Some exact compendium base-ability headings entered CAT1 as confirmed
    # non-Talents before automatic Aspect components had a dedicated runtime
    # projection.  Promote only rows whose source path explicitly places the
    # heading under a Base ... Abilities section, then bind the complete exact
    # source block.  This is source metadata, never a name-only inference.
    explicit_base_rows = [
        row for row in old_mixed
        if row["cat1_classification"] != "BASE_ASPECT_ABILITY"
        and any(re.search(r"(?i)::\s*Base(?:\s+Aspect|\s+[A-Za-z][A-Za-z -]*)?\s+Abilities\s*>", ref) for ref in row.get("source_refs") or [])
    ]
    aspect_bounds: dict[str, tuple[int, int]] = {}
    for index, aspect_heading in enumerate(aspects):
        aspect_id = aspect_ids[_aspect_label(aspect_heading)]
        aspect_bounds[aspect_id] = (
            aspect_heading.token_index,
            aspects[index + 1].token_index if index + 1 < len(aspects) else len(tokens),
        )
    for raw in explicit_base_rows:
        try:
            aspect_id = resolve_aspect_id(raw.get("source_label") or "", root=source_root)
        except UnknownAspectLabel:
            continue  # The mixed catalog also carries non-Aspect source labels.
        bounds = aspect_bounds.get(aspect_id)
        matching_headings = [
            heading for heading in headings
            if bounds and bounds[0] < heading.token_index < bounds[1]
            and normalize(heading.title) == normalize(raw["display_name"])
        ]
        if len(matching_headings) != 1:
            continue
        heading = matching_headings[0]
        exact_text, description, end_line, end_column, _ = source_block(tokens, headings, heading)
        labels: dict[str, str] = {}
        for line in exact_text.splitlines()[1:]:
            match = re.match(r"^([A-Za-z][A-Za-z /-]{1,40}):\s*(.+)$", line.strip())
            if match:
                labels[normalize(match.group(1))] = match.group(2).strip()
        narrative = [
            line.strip() for line in exact_text.splitlines()[1:]
            if line.strip() and not re.match(r"^[A-Za-z][A-Za-z /-]{1,40}:\s*", line.strip())
        ]
        scaling = [line for line in narrative if re.search(r"(?i)\bAt CL\s+\d+", line)]
        payload = {key: deepcopy(value) for key, value in raw.items() if key != "record_commitment_sha256"}
        payload.update({
            "cat1_classification": "BASE_ASPECT_ABILITY",
            "qa2_prior_classification": "aspect_base_ability",
            "reason": f"Exact source path places this heading under Base Abilities at authenticated compendium line {heading.line}.",
            "full_description": exact_text,
            "action_type": labels.get(normalize("Action Type")),
            "factory_combat_bucket": labels.get(normalize("Factory Combat Bucket")),
            "factory_routing": labels.get(normalize("Factory Routing")),
            "range": labels.get(normalize("Range")), "cost": labels.get(normalize("Cost")),
            "target": labels.get(normalize("Target")), "trigger": labels.get(normalize("Trigger")),
            "use_limit": labels.get(normalize("Use Limit")),
            "effect": "\n".join(narrative), "scaling": scaling,
            "tags": sorted(set([str(raw.get("packet_type") or "source_verified"), "automatic_aspect_component"])),
            "source_provenance": source_provenance(heading.line, heading.column, f"{aspect_display_label(raw['source_label'])} > Base Abilities > {raw['display_name']}", exact_text=exact_text),
            "source_block_end_line": end_line, "source_block_end_column": end_column,
        })
        raw_base_abilities.append(payload)
    base_alias_source = "TAL_DARK_DARKNESS"
    base_alias_target = "DARK_BASE_DARKNESS"
    base_abilities: list[dict[str, Any]] = []
    for raw in raw_base_abilities:
        payload = {key: value for key, value in raw.items() if key != "record_commitment_sha256"}
        payload["source_row_id"] = raw["candidate_record_id"]
        payload["runtime_component_id"] = base_alias_target if raw["candidate_record_id"] == base_alias_source else raw["candidate_record_id"]
        payload["runtime_alias_of"] = base_alias_target if raw["candidate_record_id"] == base_alias_source else None
        base_abilities.append(committed(payload))
    base_aliases = [committed({
        "legacy_id": base_alias_source, "canonical_component_id": base_alias_target,
        "migration_kind": "AUTOMATIC_BASE_COMPONENT_ALIAS",
        "reason": "Both exact source rows identify the same Dark — Darkness automatic base component; source provenance is preserved while runtime/UI grant once.",
        "source_row_count_preserved": 2,
    })]
    migrations.append({
        "legacy_id": base_alias_source, "canonical_id": base_alias_target,
        "record_type": "automatic_base_component", "migration_kind": "AUTOMATIC_BASE_COMPONENT_ALIAS",
        "evidence": {"source_pack": SOURCE_PACK, "source_path": next((r["source_provenance"].get("source_path") or "" for r in base_abilities if r["candidate_record_id"] == base_alias_source), ""), "source_file_sha256": next((r["source_provenance"].get("source_file_sha256") or "" for r in base_abilities if r["candidate_record_id"] == base_alias_source), ""), "owning_aspect": "Dark", "display_name": "Darkness"},
    })

    pin = _bible_pin(source_root)
    aspect_ids_by_name = {
        normalize(row["display_name"]): row["canonical_aspect_id"]
        for row in aspect_records
    }
    for prior_row in load_prior(source_root, "canonical_aspects.v1.json")["records"]:
        for alias in prior_row.get("aliases") or []:
            aspect_ids_by_name.setdefault(normalize(str(alias)), prior_row["canonical_aspect_id"])
    talent_names_by_aspect: dict[str, set[str]] = defaultdict(set)
    for talent_row in talents:
        aspect_id = str(talent_row["owning_canonical_aspect_id"])
        name, _qualifier = _clean_headed_name(str(talent_row["display_name"]))
        for printed_name in _split_combined_names(name) or ([name] if name else []):
            talent_names_by_aspect[aspect_id].add(normalize(printed_name))
    base_abilities, aspect_base_ability_authority, aspect_base_ability_audit, resolved_base_by_aspect = _compile_aspect_base_ability_authority(
        aspect_records=aspect_records,
        source_root=source_root,
        pin=pin,
        base_abilities=base_abilities,
        talent_names_by_aspect=dict(talent_names_by_aspect),
    )
    refreshed_aspects: list[dict[str, Any]] = []
    for aspect in aspect_records:
        payload = {key: value for key, value in aspect.items() if key != "record_commitment_sha256"}
        resolved = deepcopy(resolved_base_by_aspect[aspect["canonical_aspect_id"]])
        payload["automatic_base_abilities"] = resolved
        payload["resolved_automatic_base_abilities"] = deepcopy(resolved)
        payload["automatic_base_ability_package"] = {
            "status": "resolved_source_bound",
            "component_count": len(resolved),
            "automatic_grant_contract": _aspect_base_contract(),
        }
        refreshed_aspects.append(committed(payload))
    aspect_records = refreshed_aspects
    talent_ids_by_name: dict[str, list[str]] = defaultdict(list)
    for talent in talents:
        talent_ids_by_name[normalize(talent["display_name"])].append(talent["canonical_talent_id"])
    base_ability_aspect_ids_by_name = {
        normalize(row["display_name"]): row["mapped_canonical_aspect_id"]
        for row in base_abilities
        if isinstance(row.get("display_name"), str) and isinstance(row.get("mapped_canonical_aspect_id"), str)
    }
    insights, insight_authority_audit = _compile_insights(
        aspect_ids_by_name,
        source_root=source_root,
        pin=pin,
        non_aspect_ids_by_name=_non_aspect_ids_by_name(source_root),
        talent_ids_by_name={name: sorted(set(ids)) for name, ids in talent_ids_by_name.items()},
        base_ability_aspect_ids_by_name=base_ability_aspect_ids_by_name,
    )

    legacy_manifest = json.loads((source_root / "catalog" / "aspect_talent_authority_v1.json").read_text(encoding="utf-8"))
    legacy_non_talent_findings = [committed({
        "record_id": row["record_id"], "display_name": row["display_name"],
        "legacy_source_aspect_name": row["aspect_name"], "source_role": row["classification"],
        "source_role_reason": row["reason"], "source_citation": list(row.get("declared_source_refs") or []),
        "source_path": row["source_citation"]["path"], "source_hash": row["source_citation"]["file_sha256"],
        "source_anchor": f"record:{row['record_id']}",
    }) for row in sorted(legacy_manifest["records"].values(), key=lambda item: item["record_id"]) if not row.get("selectable_talent")]
    legacy_non_talent_findings = sorted(
        {row["record_id"]: row for row in legacy_non_talent_findings}.values(),
        key=lambda row: row["record_id"],
    )

    unique_base_components = {row["runtime_component_id"] for row in base_abilities}
    counts = {
        "canonical_aspects": len(aspect_records), "canonical_talents": len(talents),
        "ordinary_talents": sum(row["ordinary_talent"] for row in talents),
        "restricted_or_secret_talents": sum(row["access_category"] != "Open" for row in talents),
        "memberships": len(memberships), "background_only_routes": len(background_routes),
        "automatic_base_ability_records": len(base_abilities),
        "automatic_base_ability_unique_components": len(unique_base_components),
        "automatic_base_ability_aliases": len(base_aliases),
        "resolved_aspect_base_ability_source_components": aspect_base_ability_audit["source_component_count"],
        "resolved_aspect_base_ability_unique_components": aspect_base_ability_audit["resolved_unique_component_count"],
        "resolved_aspect_base_ability_aspects": aspect_base_ability_audit["resolved_aspect_count"],
        "canonical_insights": len(insights),
        "selectable_insights": insight_authority_audit["selectable_canonical_count"],
        "selectable_insight_source_occurrences": insight_authority_audit["selectable_source_occurrence_count"],
        "insight_source_occurrences": insight_authority_audit["total_source_occurrence_count"],
        "insight_unique_source_catalog_ids": insight_authority_audit["unique_source_catalog_id_count"],
        "migration_aliases": len(migrations), "quarantined_records": len(quarantine),
        "legacy_non_talent_compatibility_records": len(legacy_non_talent_findings),
        "unresolved_acquisition_talents": sum(not row["creator_selectability_can_be_evaluated_safely"] for row in talents),
        "inline_heading_boundaries_tokenized": sum(heading.column > 1 for heading in headings),
    }
    body: dict[str, Any] = {
        "schema": SCHEMA, "compiler_version": COMPILER_VERSION,
        "deterministic_serialization": "UTF-8 canonical JSON; sorted keys; compact separators; LF terminator",
        "source_authority": {"source_pack": pin[0], "source_version": pin[1], "source_path": BIBLE_REL_DIR, "pinned_file_count": len(pin[2]), "bible_pin": FACTORY_SHA256},
        "counts": counts, "aspects": aspect_records, "talents": talents, "memberships": memberships,
        "aspect_aliases_and_noncanonical_labels": aliases, "automatic_base_abilities": base_abilities,
        "automatic_base_ability_aliases": base_aliases, "background_only_routes": background_routes,
        "aspect_base_ability_authority": aspect_base_ability_authority,
        "aspect_base_ability_authority_matrix": aspect_base_ability_audit,
        "insights": insights,
        "insight_authority_audit": insight_authority_audit,
        "stable_id_migrations": sorted(migrations, key=lambda row: (row.get("record_type", ""), row["legacy_id"])),
        "quarantined_decision_packets": sorted(quarantine, key=lambda row: row["candidate_record_id"]),
        "legacy_non_talent_findings": legacy_non_talent_findings,
    }
    body["registry_commitment_sha256"] = sha256_bytes(canonical_bytes(body))
    write_json(output_root / "catalog_authority.v1.json", body)

    write_json(output_root / "matrices" / "aspect_matrix.json", [{
        "canonical_aspect_id": row["canonical_aspect_id"], "display_name": row["display_name"],
        "ordinary_talent_count": row["ordinary_talent_count"], "total_talent_count": row["talent_count"],
        "source_line": row["source_provenance"].get("source_line"),
    } for row in aspect_records])
    write_json(output_root / "matrices" / "talent_prerequisite_matrix.json", [{
        "canonical_talent_id": row["canonical_talent_id"], "display_name": row["display_name"],
        "aspect": row["owning_canonical_aspect_name"], "minimum_cl": row["minimum_cl"],
        "realm_band": row["realm_band"], "raw_prerequisite_text": row["raw_prerequisite_text"],
        "prerequisite_clauses": row["prerequisite_clauses"], "typed_prerequisites": row["typed_prerequisites"],
        "prerequisite_evaluation_status": row["prerequisite_evaluation_status"],
        "creator_selectability_can_be_evaluated_safely": row["creator_selectability_can_be_evaluated_safely"],
        "access_category": row["access_category"],
    } for row in talents])
    write_json(output_root / "matrices" / "stable_id_migration_ledger.json", body["stable_id_migrations"])
    write_json(output_root / "matrices" / "quarantine_disposition_matrix.json", body["quarantined_decision_packets"])
    write_json(output_root / "matrices" / "noncanonical_label_matrix.json", aliases)
    write_json(output_root / "matrices" / "automatic_base_component_matrix.json", {
        "source_rows": base_abilities, "runtime_aliases": base_aliases,
        "source_row_count": len(base_abilities), "unique_component_count": len(unique_base_components),
    })
    write_json(output_root / "matrices" / "aspect_base_ability_authority_matrix.json", aspect_base_ability_audit)
    write_json(output_root / "matrices" / "insight_authority_matrix.json", insight_authority_audit)
    prior_coverage = json.loads((source_root / "catalog" / "aspect_talent_authority_v1.json").read_text(encoding="utf-8"))["aspect_coverage"]
    historical_coverage = []
    for row in aspect_records:
        aspect_id = row["canonical_aspect_id"]
        prior_name = "Fencing" if aspect_id == "tianxia.aspect.the_piercing_needle" else prior_aspect_names[aspect_id]
        prior_count = len(prior_coverage.get(prior_name, {}).get("selectable_talent_ids") or [])
        historical_coverage.append({
            "canonical_aspect_id": aspect_id, "display_name": row["display_name"],
            "prior_selectable_talent_count": prior_count,
            "compiled_ordinary_talent_count": ordinary_by_aspect[row["display_name"]],
            "restored_from_prior_zero_membership": not bool(prior_count),
        })
    write_json(output_root / "matrices" / "aspect_restoration_matrix.json", historical_coverage)
    write_json(output_root / "compiler_run.json", {
        "schema": "Tianxia.CAT3.CompilerRun.v1", "compiler_version": COMPILER_VERSION,
        "bible_pin": pin[0], "bible_stamp": pin[1],
        "counts": counts, "registry_commitment_sha256": body["registry_commitment_sha256"],
        "insight_authority_audit": insight_authority_audit,
        "aspect_base_ability_authority_audit": aspect_base_ability_audit,
    })
    return body


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-root", required=True)
    parser.add_argument("--output-root", required=True)
    args = parser.parse_args()
    result = build(Path(args.source_root).resolve(), Path(args.output_root).resolve())
    print(json.dumps({"result": "PASS", "counts": result["counts"], "registry_commitment_sha256": result["registry_commitment_sha256"], "output_root": str(Path(args.output_root).resolve())}, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
