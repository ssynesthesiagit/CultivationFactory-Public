"""Build presentation-only resource references from the pinned Bible, never mechanics.

The UI uses these references for named counters. Each paragraph keeps its ability
name: mentioning a rule does not grant that ability. Every text comes from a
Bible-sourced input read through the existing readers
(combat.status_text.printed_rules, non_aspect_authority bible_section_at_line),
the Bible foundation catalog, and the Bible path chassis tables. The typed
authority and resource definitions supply names only (typed ids), never prose:
every text written here is the Bible passage's own words.
Regenerate newcomer-data.js by importing build_data(); tests check exact equality.
"""
from pathlib import Path
import json
import re
import sys

APP = Path(__file__).resolve().parents[1]

sys.path.insert(0, str(APP))

from combat.display_text import clean  # noqa: E402


def plain(text):
    """The one player-facing cleaner, shared with the in-fight hovers.

    This builder and combat/status_text used to carry two cleaners for the same
    printed records, and only this one removed the internal factory fields, so
    the in-fight button hover printed "Split Review Decision: ..." to the player.
    """
    lines = []
    for line in clean(text).splitlines():
        if line.strip().startswith("|"):
            cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
            if all(re.fullmatch(r"[:\-\s]+", cell) for cell in cells):
                continue
            line = cells[0] + ": " + "; ".join(cells[1:])
        lines.append(line)
    return "\n".join(lines)


def build_data():
    # Pin text only, through the existing readers (OLDDATAALL5E): the printed
    # rules come from combat.status_text.printed_rules (the typed builder
    # writes that file from Bible passages), and the Foundation resource
    # sections come from the pinned Bible through bible_section_at_line.
    from combat.status_text import printed_rules
    from non_aspect_authority.subpath_excerpts import bible_section_at_line

    rules = printed_rules()
    # Names only (typed ids): the label a feature is gathered under. No prose
    # from this record is written; texts are the printed passages above.
    authority = json.loads((APP / "authority/Tianxia_Typed_Mechanics_Authority_R1.json").read_text())
    display_names = {key: row.get("name") for key, row in authority["mechanics"].items()}
    names = {"Qi", "Stamina", "Resonance", "Martial Focus", "Meld"}
    foundation_source = "authority/bible/04_methods_and_foundations/02_foundations_rules_and_catalog.md"
    foundation_rel = "04_methods_and_foundations/02_foundations_rules_and_catalog.md"
    foundation_rules = {}
    for line_no, line in enumerate((APP / foundation_source).read_text().splitlines(), 1):
        if not line.startswith("### Resource"):
            continue
        section_text = bible_section_at_line(foundation_rel, line_no).text
        name_match = re.search(r"\*\*Name:\*\*\s*(.+)", section_text)
        if name_match:
            name = name_match.group(1).strip()
            names.add(name)
            body = re.sub(r"^### Resource\s*\n", "", section_text, count=1)
            foundation_rules.setdefault(name, []).append({"source": foundation_source,
                "name": name, "text": plain(body)})
    # Counter names only (typed ids): which printed passages to gather. No
    # prose from this file is written; every text below is Bible-sourced.
    for line in (APP / "authority/typed_mechanics/resource_definitions.jsonl").read_text().splitlines():
        names.update(row["name"] for row in json.loads(line).get("resources", []))
    result = {}
    for name in sorted(names):
        pattern = re.compile(r"(?<!\w)" + re.escape(name).replace("'", "['’]") + r"(?!\w)", re.I)
        references = []
        for key, text in sorted(rules.items()):
            if not pattern.search(text):
                continue
            # Include the whole printed rule, preserving prerequisites, limits and
            # counterplay. Extracting only a 'regain' sentence loses its trigger.
            references.append({"source": key, "name": plain(display_names.get(key) or text.splitlines()[0]), "text": plain(text)})
        # A counter definition is useful on every surface. Ability-specific
        # references are already supplied by sheet buttons; do not ship the
        # whole catalogue for a generic word such as 'Mark' or 'CP'.
        exact = [row for row in references if row["name"].casefold() == name.casefold()]
        examples = sorted(references, key=lambda row: (name.casefold() not in row["name"].casefold(), len(row["text"]), row["source"]))[:2]
        if name in foundation_rules:
            spending = [row for row in references if re.search(r"^Cost:.*" + pattern.pattern, row["text"], re.I | re.M)]
            spending.sort(key=lambda row: (len(row["text"]), row["source"]))
            for definition in foundation_rules[name]:
                if spending:
                    definition["text"] += "\n\n" + "\n\n".join(row["text"] for row in spending[:2])
        result[name] = foundation_rules.get(name) or exact or (examples if name not in {"CP", "Mark", "Trace", "Charge", "Bearing"} else [])
    from non_aspect_authority.subpath_excerpts import bible_line_span

    for chapter, name in (("04_body_refining", "Stamina"), ("05_qi_cultivation", "Qi"),
                          ("06_spirit_awakening", "Resonance")):
        source = f"authority/bible/01_cultivators_handbook/{chapter}.md"
        rel = f"01_cultivators_handbook/{chapter}.md"
        found = [no for no, line in enumerate((APP / source).read_text().splitlines(), 1)
                 if line.startswith("| **Cultivation Points**") or line.startswith("| **Recovery**")]
        if len(found) != 2:
            raise ValueError(f"Missing printed resource rule: {name}")
        lines = [bible_line_span(rel, no, no).text for no in found]
        result[name] = [{"source": source, "name": name, "text": plain("\n".join(lines))}]
    # The generic CP row and the two printed entries the glossary defines by name, through
    # the same Bible readers (OLDDATAALL5): no hand-written glossary prose is generated.
    cp_lines = [bible_line_span("01_cultivators_handbook/04_body_refining.md", no, no).text
                for no, line in enumerate((APP / "authority/bible/01_cultivators_handbook/04_body_refining.md").read_text().splitlines(), 1)
                if line.startswith("| **Cultivation Points**")]
    if len(cp_lines) == 1:
        result["CP"] = [{"source": "authority/bible/01_cultivators_handbook/04_body_refining.md",
                         "name": "CP", "text": plain(cp_lines[0])}]
    # Heaven's Notice definition: the one Core Fate Rules bullet that defines
    # the counter (24_fate.md, Core Fate Rules), through bible_line_span.
    notice_lines = [bible_line_span("02_aspects_of_the_dao/24_fate.md", no, no).text
                    for no, line in enumerate((APP / "authority/bible/02_aspects_of_the_dao/24_fate.md").read_text().splitlines(), 1)
                    if line.startswith("- **Heaven's Notice:**")]
    if len(notice_lines) == 1:
        result["Heaven's Notice"] = [{"source": "authority/bible/02_aspects_of_the_dao/24_fate.md",
                                      "name": "Heaven's Notice", "text": plain(notice_lines[0])}]
    # Martial Focus definition: the general rule bullet in the Aspects of the Dao
    # (00_how_aspects_work.md, Shared World Terms), not one Aspect's printed ability.
    mf_lines = [bible_line_span("02_aspects_of_the_dao/00_how_aspects_work.md", no, no).text
                for no, line in enumerate((APP / "authority/bible/02_aspects_of_the_dao/00_how_aspects_work.md").read_text().splitlines(), 1)
                if line.startswith("- **Martial Focus:**")]
    if len(mf_lines) == 1:
        result["Martial Focus"] = [{"source": "authority/bible/02_aspects_of_the_dao/00_how_aspects_work.md",
                                    "name": "Martial Focus", "text": plain(mf_lines[0])}]
    # CL definition: the Core Cultivation Vocabulary row that defines the term
    # (01_welcome_and_core_rules.md), through bible_line_span.
    cl_lines = [bible_line_span("01_cultivators_handbook/01_welcome_and_core_rules.md", no, no).text
                for no, line in enumerate((APP / "authority/bible/01_cultivators_handbook/01_welcome_and_core_rules.md").read_text().splitlines(), 1)
                if line.startswith("| **CL (Cultivation Level)**")]
    if len(cl_lines) == 1:
        result["CL"] = [{"source": "authority/bible/01_cultivators_handbook/01_welcome_and_core_rules.md",
                         "name": "CL", "text": plain(cl_lines[0])}]
    gather = rules.get("TAL_LIGHTNING_GATHER_CHARGE")
    if gather:
        result["Charge"] = [{"source": "TAL_LIGHTNING_GATHER_CHARGE", "name": "Charge", "text": plain(gather)}]
    return result


def build_mark_durations():
    """Presentation copy of the compiled mark defaults used by block_mark."""
    document = json.loads((APP / "combat/rules/typed_conditions.json").read_text())
    return {key: value for key, value in document["mark_durations"].items() if not key.startswith("_")}


def build_condition_readings():
    """Presentation copy of every condition's plain reading, for a surface that cannot ask the API.

    The area reader answers while a player hovers, so it cannot fetch /api/tabletop/conditions. Its
    copy is generated from combat.condition_text.zone_readings() -- the same readings and the same
    engine mechanics the sheet's condition hover shows -- so the two surfaces cannot disagree.
    Regenerate with `python -m tools.newcomer_text_data`; tests check exact equality."""
    from combat.condition_text import zone_readings
    # Sentences, not one joined paragraph: each engine-mechanics sentence is its own
    # presentation line, so the generated file carries the same sentences the Python
    # reader builds instead of a second joined copy of them.
    return {key: [part for part in re.split(r"(?<=[.!?])\s+", text.strip()) if part]
            for key, text in zone_readings().items()}


def build_gm_resolves():
    """The line the area reader shows for a condition nothing else can explain. From the same place
    as the readings, so the two languages cannot say it differently."""
    from combat.condition_text import GM_FALLBACK
    return GM_FALLBACK


def write_resource_text_data(path: Path | None = None) -> Path:
    """Rebuild the sheet's resource help from build_data(), alongside zone help."""
    target = path or (APP / "static/tabletop/newcomer-data.js")
    target.write_text(
        "// Generated from Bible-sourced rules by tools/newcomer_text_data.py.\n"
        "export const RESOURCE_RULES = {};\nObject.assign(RESOURCE_RULES, "
        + json.dumps(build_data(), indent=2, ensure_ascii=False) + ");\n", encoding="utf-8")
    return target


def write_zone_text_data(path: Path | None = None) -> Path:
    """Write static/tabletop/zone-text-data.js. Presentation data only; never hand-edited."""
    target = path or (APP / "static/tabletop/zone-text-data.js")
    parts = [("MARK_DURATIONS", build_mark_durations()), ("CONDITION_READINGS", build_condition_readings()),
             ("GM_RESOLVES", build_gm_resolves())]
    body = [f"export const {name} = {json.dumps(value, indent=2, ensure_ascii=False)};" for name, value in parts]
    target.write_text(
        "// Generated presentation data by tools/newcomer_text_data.py (build_mark_durations and\n"
        "// build_condition_readings). From combat/rules/typed_conditions.json and\n"
        "// combat/condition_text.py; never mechanics of its own. Regenerate, never hand-edit.\n"
        + "\n\n".join(body) + "\n", encoding="utf-8")
    return target


if __name__ == "__main__":  # pragma: no cover - the regeneration path
    import sys
    sys.path.insert(0, str(APP))
    print(write_resource_text_data())
    print(write_zone_text_data())
