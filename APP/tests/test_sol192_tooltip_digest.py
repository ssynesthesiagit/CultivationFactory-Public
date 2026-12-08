"""SOL192: compact ability-card digests, generated from the owner's printed rules and hash-keyed to them."""
import json
import sys
import re
import subprocess
from pathlib import Path

from combat import tooltip_digest as td

APP = Path(__file__).resolve().parents[1]
RULES = json.loads((APP / "authority/typed_mechanics/rules_text.json").read_text(encoding="utf-8"))


def section(record, name):
    return next(s for s in td.digest_text(RULES[record]) if s["name"] == name)


def words(text):
    return " ".join(re.sub(r"\*\*|`", "", str(text)).split())


def assert_owner_words(record, digest):
    """Every summary, outcome, rule and list item is the owner's words: nothing invented or rewritten."""
    owner = words(RULES[record]).casefold()
    for line in [digest.get("summary", ""), *digest.get("rules", []),
                 *[value for _, value in digest.get("outcomes", [])],
                 *[item for group in digest.get("groups", []) for item in [group.get("lead", ""), *group["items"]]]]:
        if not line or line.startswith(("Damage by ", "Cone Length by ")):
            continue
        assert words(line).casefold() in owner, line
        assert not line.lstrip().startswith("#"), line


# Expected values below are read by record id from RULES (the text the game
# digests) through the generator's own cleaning/outcome patterns, never copied
# as literal sentences: a wording change in the record moves both sides, while
# a digest that drops, reorders or misfiles the line still fails.
def _clean_lines(record):
    return [td._clean(line) for line in RULES[record].splitlines()]


def _value_after(record, label):
    for line in _clean_lines(record):
        if line.startswith(label + ":"):
            value = line.split(":", 1)[1].strip()
            return value if label == "Trigger" else value.rstrip(".")
    raise AssertionError(f"no {label}: line in {record}")


def _expected_outcomes(record):
    out = []
    for line in _clean_lines(record):
        for rx, label in td.OUTCOMES:
            match = rx.match(line)
            if match:
                value = match[1].strip()
                out.append([label, value[:1].upper() + value[1:]])
                break
    return out


def _expected_group_items(record, lead):
    lines = _clean_lines(record)
    items = []
    for line in lines[lines.index(lead) + 1:]:
        if not line:
            continue
        if items and not items[-1].endswith(";") and not line[:1].islower():
            break
        items.append(line)
    return items


def _expected_condition_names(digest):
    applied = " ".join(value for _label, value in digest.get("outcomes", []))
    other = " ".join([digest.get("summary", ""), *digest.get("rules", []),
                      *[" ".join([group.get("lead", ""), *group.get("items", [])])
                        for group in digest.get("groups", [])]])
    return [name for name in td.CONDITION_NAMES
            if re.search(rf"^\s*{name}\b|\b(?:becomes?|knock(?:ed|s)?|falls?|is|are|be)\s+(?:\w+\s+){{0,2}}{name}\b", applied)
            or re.search(rf"\b(?:becomes?|knock(?:ed|s)?|falls?|is|are|be)\s+(?:\w+\s+){{0,2}}{name}\b", other)]


def test_challenge_card_facts_outcomes_and_challenged_rules():
    digest = section("GUARDIAN_BASE_CHALLENGE_PRACTICE", "Challenge")
    # SOL192r5 allowlist: Challenge's "While ... Challenged" list and scoped clauses make it an OPEN card; the
    # parsed section below is still the generator's faithful reading.
    assert digest["status"] == "open"
    assert td.digest_for("GUARDIAN_BASE_CHALLENGE_PRACTICE", "Challenge")["status"] == "open"
    record = "GUARDIAN_BASE_CHALLENGE_PRACTICE"
    facts = dict(digest["facts"])
    assert set(facts) == {"Action", "Range", "Target", "Duration", "Cost"}
    assert facts["Action"] == _value_after(record, "Action Type")
    assert facts["Range"] == _value_after(record, "Range")
    assert facts["Target"] == _value_after(record, "Target")
    assert facts["Duration"] == _value_after(record, "Duration")
    assert facts["Cost"] == _value_after(record, "Cost")
    assert digest["outcomes"] == _expected_outcomes(record)
    group = digest["groups"][0]
    assert group["lead"] == next(line for line in _clean_lines(record) if line.endswith(":")
                                  and "Challenged by you" in line)
    assert group["items"] == _expected_group_items(record, group["lead"])
    assert len(group["items"]) == 4
    # The "unwilling" qualifier decides who saves at all: it stays a rule, never folded into a bare "Save" fact.
    unwilling = next(line for line in _clean_lines(record) if "saving throw" in line and line.startswith("An "))
    assert unwilling in digest["rules"]
    # Review fix 2: exceptions are rules. Every printed Challenge line reaches the card.
    for line in _clean_lines(record):
        if any(word in line for word in ("perceive, reach, or target", "has Challenged it")):
            assert line in json.dumps(digest, ensure_ascii=False), line
    assert "fine_print" not in digest
    # The parent heading's own sentence is kept, and a button named for the parent also gets the Challenge section.
    assert td.digest_for("GUARDIAN_BASE_CHALLENGE_PRACTICE", "Challenge Practice")["status"] == "open"
    assert_owner_words("GUARDIAN_BASE_CHALLENGE_PRACTICE", digest)


def test_chain_armor_keeps_every_benefit_and_every_sentence():
    record = "tianxia.talent.chains.chain_armor"
    digest = section(record, "Chain Armor")
    lines = [line for line in _clean_lines(record) if line]
    cost_at = next(i for i, line in enumerate(lines) if line.startswith("Cost:"))
    assert digest["summary"] == lines[cost_at + 1]
    assert digest["groups"][0]["lead"] == next(line for line in lines if line.endswith(":")
                                                and "you gain" in line)
    assert digest["groups"][0]["items"] == _expected_group_items(record, digest["groups"][0]["lead"])
    assert ["Duration", _value_after(record, "Duration")] in digest["facts"]
    # Lead decision: no sentence is ever classified away, not even the GM appearance note.
    gm_line = next(line for line in lines if "GM" in line and "appearance" in line)
    assert gm_line in digest["rules"]
    assert "conditions" not in digest  # protects against Prone; does not apply it
    assert_owner_words("tianxia.talent.chains.chain_armor", digest)


def test_save_or_suck_explains_the_condition_it_applies():
    record = "tianxia.talent.chains.shackling_chain"
    digest = section(record, "Shackling Chain")
    assert ["Save", "Strength"] not in digest["facts"]  # "Choose one creature ... The target makes" is the summary line
    assert digest["outcomes"] == _expected_outcomes(record)
    repeat = next(line for line in _clean_lines(record) if "repeats" in line and "saving throw" in line)
    assert repeat in digest["rules"]
    assert digest["conditions"] == _expected_condition_names(digest) == ["Restrained"]
    # Shackling Chain has a second (repeat/escape) procedure: open. Ashen Burial is a compact save-or-suck card.
    assert td.digest_for("tianxia.talent.chains.shackling_chain", "Shackling Chain")["status"] == "open"
    served = td.digest_for("ASH_TAL_ASHEN_BURIAL", "Ashen Burial")
    assert served["status"] == "full"
    assert [name for name, _gist in served["conditions"]] == _expected_condition_names(served) == ["Restrained"]
    assert "Speed is 0" in served["conditions"][0][1]
    assert_owner_words("tianxia.talent.chains.shackling_chain", digest)


def test_area_attack_keeps_scaling_and_half_damage():
    record = "ASH_TAL_CINDER_BURST"
    digest = section(record, "Cinder Burst")
    assert dict(digest["facts"])["Area"] == _value_after(record, "Area")
    save_line = next(line for line in _clean_lines(record) if "saving throws" in line)
    ability = re.search(r"make (\w+) saving", save_line).group(1)
    assert dict(digest["facts"])["Save"] == ability
    assert ["Successful save", _expected_outcomes(record)[1][1]] in digest["outcomes"]
    assert digest["outcomes"][1][0] == "Successful save"
    table_rows = [line for line in RULES[record].splitlines() if line.strip().startswith("|")]
    assert digest["rules"] == [td._table(table_rows)]
    line = section("tianxia.talent.gravity.falling_line", "Falling Line")
    assert any("4d8 at CL 17" in rule for rule in line["rules"])
    assert_owner_words("ASH_TAL_CINDER_BURST", digest)


def test_reaction_trigger_and_outcomes():
    record = "BEAUTY_BASE_TURN_THE_BLADE_ASIDE"
    digest = section(record, "Turn the Blade Aside")
    facts = dict(digest["facts"])
    assert facts["Action"] == _value_after(record, "Action Type")
    assert facts["Trigger"] == _value_after(record, "Trigger")
    assert digest["outcomes"] == _expected_outcomes(record)
    # A line printed after the outcomes is a rule, not the summary.
    immune = next(line for line in _clean_lines(record) if "immune" in line and "Charmed" in line)
    assert immune in digest["rules"]
    # The summary is the first body sentence before any outcome: the first
    # cleaned line that is no heading, economy line or labelled header fact.
    summary = next(line for line in _clean_lines(record)
                   if line and not line.startswith("#") and line.casefold() not in td.ECONOMY_LINES
                   and not re.match(r"^[A-Z][A-Za-z ]{0,30}:\s*\S", line)
                   and not any(rx.match(line) for rx, _label in td.OUTCOMES))
    assert digest["summary"] == summary  # every printed sentence is kept
    assert_owner_words("BEAUTY_BASE_TURN_THE_BLADE_ASIDE", digest)


def test_markdown_headings_never_reach_card_fields():
    parsed = td.digest_text(RULES["tianxia.path.spirit_awakening.feature.domain_pressure"])[0]
    assert parsed["name"] == "Domain Pressure"
    # The one-line header block is the summary with its markup cleaned off.
    header = next(line for line in RULES["tianxia.path.spirit_awakening.feature.domain_pressure"].splitlines()
                  if line.strip() and not line.startswith("#"))
    assert parsed["summary"] == td._clean(header)
    for record in RULES:
        served = td.digest_for(record, "\u0000 no such button")
        if served and served.get("status") not in ("open", "pending"):
            assert "#" not in json.dumps({k: v for k, v in served.items() if k != "record"}), record


def test_changed_owner_text_serves_pending_never_a_stale_summary():
    record = "ASH_TAL_ASHEN_BURIAL"
    assert td.digest_for(record, "Ashen Burial")["status"] == "full"
    edited = {record: RULES[record].replace("Range: 60 feet", "Range: 30 feet")}
    assert td.digest_for(record, "Ashen Burial", edited) == {"status": "pending", "record": record}
    assert td.digest_for("NO_SUCH_RECORD", "Challenge") is None


def test_committed_digests_match_the_generator():
    """The committed file is exactly what tools/build_tooltip_digests.py writes for today's rules text."""
    stored = json.loads(td.DIGESTS_PATH.read_text(encoding="utf-8"))
    built = td.build_all(RULES)
    assert stored["schema"] == td.SCHEMA
    assert stored["records"] == json.loads(json.dumps(built["records"]))


def test_builder_check_mode_reports_fresh():
    result = subprocess.run([sys.executable, "tools/build_tooltip_digests.py", "--check"],
                            cwd=APP, capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
    assert json.loads(result.stdout)["stale"] == 0


def test_digest_dom_and_card_renderer():
    result = subprocess.run(["node", "tests/tooltip_digest_dom.test.mjs"], cwd=APP, capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr


# ----------------------------------------------------------------------------------------------- review fixes
NORM = lambda t: " ".join(re.sub(r"[^\w+]+", " ", re.sub(r"\*\*|`", "", str(t))).split()).casefold()


def served_cards(record):
    """What digest_for actually serves for this record: the unnamed-button card, else one card per top section."""
    card = td.digest_for(record, "\u0000 no such button")
    if card is not None:
        return [card]
    sections = td.digest_text(RULES[record])
    if not sections:
        return []
    top = min(s["level"] for s in sections)
    return [td.digest_for(record, s["name"]) for s in sections if s["level"] == top]


def test_review_every_printed_line_reaches_the_served_card():
    """Lead decision (SOL192r2): EVERY printed line is on the card actually served, with no classification
    exemption. Structure only changes where a line sits: a heading becomes a section title, "Label: value" a fact,
    a table one line of cells. The sole omission is internal authoring fields (removed by the round-2 review).
    A record whose scope is ambiguous serves no digest, i.e. its complete rules open."""
    missing = []
    for record, text in RULES.items():
        cards = [card for card in served_cards(record) if card and card.get("status") not in ("pending", "open")]
        if not cards:
            continue  # no digest: the card shows the complete rules open
        blob = NORM(json.dumps(cards, ensure_ascii=False))
        for raw in text.split("\n"):
            line = td._clean(raw)
            if not line or re.fullmatch(r"-{3,}", line) or td.AUTHORING.match(line):
                continue
            heading = re.match(r"^\s*#{1,6}\s+(.*)$", raw)
            if heading:
                parts = [td._heading_name(td._clean(heading[1]))]
            elif line.startswith("|"):
                parts = [cell.strip() for cell in line.strip("|").split("|") if not re.fullmatch(r"\s*:?-{3,}:?\s*", cell)]
            else:
                label = re.match(r"^([A-Za-z][A-Za-z ]{0,22}?)\s*:\s*(.*)$", line)
                key = label[1].strip().casefold() if label else ""
                outcome = next((m for rx, _ in td.OUTCOMES if (m := rx.match(line))), None)
                trigger = td.TRIGGER.match(line)
                if outcome:
                    parts = [outcome[1]]
                elif trigger:
                    parts = [trigger[1]]
                elif label and label[2] and (key in td.FACT_LABELS or key in td.META_LABELS):
                    parts = [label[2]]
                else:
                    parts = [re.sub(r"^\s*(?:[-*\u2022]|\d+\.)\s+", "", line)]
            for part in parts:
                if NORM(part) and NORM(part).rstrip(".") not in blob:
                    missing.append((record, line))
    assert not missing, (len(missing), missing[:10])


def test_review_named_rules_are_kept():
    # Each named clause is read from its own record by a short invariant
    # selector (a number/unit or a short word) and must survive digesting whole.
    def kept(record, needle):
        line = next(line for line in _clean_lines(record) if needle in line)
        assert line in json.dumps(td.digest_text(RULES[record]), ensure_ascii=False), (record, line)

    kept("RADIANCE_TAL_JUDGMENT_RAY", "Half Cover")
    kept("TAL_ATHLETICS_SURE_GRIP", "never drop")
    kept("TAL_ATHLETICS_SURE_GRIP", "automatically end")
    kept("TAL_ILLUSION_PROGRAMMED_ILLUSION", "30 feet")
    kept("TAL_DRUNKEN_STYLE_UNRELIABLE_CENTER_STANCE", "merely because")


def test_review_no_internal_authoring_fields_in_any_digest():
    for record in ("BLACKSMITH_BASE_READ_THE_FLAW", "TAL_DAEMONIC_CULTIVATION_DEVOUR_ESSENCE"):
        text = json.dumps(td.digest_text(RULES[record]))
        for token in ("Split Review Decision", "Recommended Factory Realization", "BONUS_ACTION_DEVOUR", "->",
                      "single_combat_action", "ONE_MINUTE_EXAMINATION"):
            assert token not in text, (record, token)
    stored = json.loads(td.DIGESTS_PATH.read_text(encoding="utf-8"))["records"]
    leaks = [k for k, v in stored.items()
             if re.search(r"Split Review Decision|Recommended Factory Realization|Split Candidate Buckets|Typing Status|"
                          r"Structure Source|Factory Combat Bucket|->", json.dumps(v["sections"]))]
    assert not leaks, leaks[:10]


# --- SOL192r5: allowlist. This predicate is written here, independently of combat/tooltip_digest.py. -------------
_HEADER_LABELS = {"action type", "activation", "action", "casting time", "type", "range", "area", "origin", "target",
                  "targets", "duration", "cost", "save", "saving throw", "attack", "trigger", "use limit", "limit",
                  "frequency", "requirement", "requirements", "time", "prerequisite", "prerequisites", "tags", "tag",
                  "talent type"}
_ECONOMY = {"action", "bonus action", "reaction", "no action", "free action"}
_RESULT = re.compile(r"^(?:on an? )?(?:failed|successful) (?:saving throw|save)\s*[:,]|^on an? (?:success|failure|fail|hit|miss)\s*[:,]|"
                     r"^(?:hit|miss)\s*:", re.I)
_SCOPED = re.compile(r"^(?:if|when|whenever|at the (?:start|end)|once|while|after|before|each time|the first time|"
                     r"on (?:a|an|your|each|its)|until|instead|alternatively|or)\b", re.I)
_ROLL = re.compile(r"saving throws?|\bmakes? (?:a|an|one)\b[^.]*\battack|\bcultivation attack\b", re.I)
_INTERNAL = re.compile(r"^\W*(?:Factory [\w -]+|Recommended Factory Realization|Split Review Decision|"
                       r"Split Candidate Buckets|Typing Status|Structure Source)\W*:", re.I)


def allowlisted(section_text):
    """True only for: header facts, then plain prose sentences; at most one save/attack sentence; its results as one
    contiguous block right after it; no list, group, table, labelled body line, sub-heading or scoped clause."""
    lines = [" ".join(re.sub(r"\*\*|__|`", "", raw).split()) for raw in section_text.split("\n")]
    lines = [line for line in lines if line and not re.fullmatch(r"-{3,}", line) and not _INTERNAL.match(line)]
    if any(line.startswith("#") for line in lines):
        return False
    kinds, body_started = [], False
    for line in lines:
        label = re.match(r"^([A-Za-z][A-Za-z ]{0,22}?)\s*:\s*(\S.*)$", line)
        header = (line.rstrip(".").casefold() in _ECONOMY or re.match(r"^you can use this when\b", line, re.I)
                  or (label and label[1].strip().casefold() in _HEADER_LABELS))
        if header:
            if body_started:
                return False
            continue
        body_started = True
        if _RESULT.match(line):
            if line.endswith(":"):
                return False
            kinds.append("result")
            continue
        if (line.startswith("|") or re.match(r"^(?:[-*•]|\d+\.)\s", line) or line.endswith(":")
                or re.match(r"^[A-Za-z][A-Za-z ,'()-]{0,40}:\s", line) or not re.search(r"[.!?)”\"]$", line)
                or _SCOPED.match(line)):
            return False
        kinds.append("roll" if _ROLL.search(line) else "prose")
    rolls = [i for i, k in enumerate(kinds) if k == "roll"]
    results = [i for i, k in enumerate(kinds) if k == "result"]
    if len(rolls) > 1:
        return False
    if results and (not rolls or rolls[0] != results[0] - 1 or results != list(range(results[0], results[-1] + 1))):
        return False
    return True


def _section_text(record, name):
    """The printed section named `name` (up to the next heading), split here without the digest builder."""
    out, keep = [], False
    for raw in RULES[record].split("\n"):
        heading = re.match(r"^\s*#{1,6}\s+(.*)$", raw)
        if heading:
            if keep:
                break
            keep = bool(re.match(rf"^(?:CL\s*\d+\s*[-\u2013\u2014:]\s*)?(?:(?:core|base) ability:\s*)?{re.escape(name)}",
                                 heading[1].strip(), re.I))
            continue
        if keep or not re.search(r"(?m)^\s*#", RULES[record]):
            out.append(raw)
    return "\n".join(out)


def test_rereview5_every_compact_card_matches_the_independent_allowlist():
    compact = 0
    for record in RULES:
        for label in ["\u0000 no such button", *[s["name"] for s in td.digest_text(RULES[record])]]:
            served = td.digest_for(record, label)
            if not served or served.get("status") in ("open", "pending"):
                continue
            compact += 1
            assert not served.get("children"), (record, label)
            assert allowlisted(_section_text(record, served["name"])), (record, served["name"])
    assert compact > 300


# --- Owner-approved readable full rules -------------------------------------------------------------------------
READABLE_ALL = r"""
import {renderReadableRules, cleanRules} from './static/tabletop/rules.js';
import {readFileSync} from 'node:fs';
class N { constructor(t){this.tagName=t;this.children=[];this.attributes={};this.className='';}
  get nodeType(){return 1;} append(...k){this.children.push(...k);} setAttribute(k,v){this.attributes[k]=String(v);}
  hasAttribute(k){return k in this.attributes;} }
const doc={createElement:t=>new N(t),createTextNode:t=>String(t)};
// Text a reader can see with every Lore toggle expanded; the toggle's own "Lore" label is chrome, not rules text.
const INLINE=new Set(['b','span','i','em','strong']);
const text=n=>{ if(typeof n!=='object') return n; if(n.tagName==='summary'&&n.parent==='lore') return '';
  const inner=n.children.map(c=>{if(typeof c==='object'&&n.className==='tc-lore')c.parent='lore';return text(c);}).join('');
  return INLINE.has(n.tagName)?inner:' '+inner+' '; };
const rows=JSON.parse(readFileSync(process.argv[1],'utf8'));
const out={};
for (const [key,{rules}] of Object.entries(rows)) {
  out[key]={visible:text(renderReadableRules(doc,rules)),cleaned:cleanRules(rules)};
}
console.log(JSON.stringify(out));
"""


def readable_all(rows, tmp_path):
    path = tmp_path / "readable.json"
    path.write_text(json.dumps(rows), encoding="utf-8")
    return json.loads(subprocess.check_output(["node", "--input-type=module", "-e", READABLE_ALL, str(path)],
                                              cwd=APP, text=True))


def test_readable_full_rules_visible_text_equals_the_printed_text_for_every_record(tmp_path):
    """Owner 2026-10-08 ('Clarify the rules'): the readable full-rules view adds line breaks, bold and bullets only.
    For all 4,924 records its text (Lore expanded) is the printed text, word for word and in order, ignoring markup."""
    seen = readable_all({record: {"rules": text} for record, text in RULES.items()}, tmp_path)
    bad = [record for record, out in seen.items() if NORM(out["visible"]) != NORM(out["cleaned"])]
    assert not bad, (len(bad), bad[:10])
