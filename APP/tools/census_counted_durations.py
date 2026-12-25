"""Read-only census of printed and structured counted durations / repeat saves.

Run from any directory:
    python APP/tools/census_counted_durations.py
    python APP/tools/census_counted_durations.py --details

JSON goes to stdout. This program uses only the standard library, reads the
checked-in authority/text/rules files, and never imports or runs combat code,
rebuilds authority, opens a service, writes a file, or calls a model.

The printed-text count is a lexical census, not a rules interpretation: a
mechanic mentioning preparation time, another ability's duration, or a granted
repeat save is included. Static save/on_fail/condition candidates are not a
count of broken runtime outcomes. See the accompanying P20261005-15 report.
"""

from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
from typing import Any, Iterator


APP = Path(__file__).resolve().parents[1]
BASELINE = "a147d26ad7546720d3727bcb21fcfe7e2ad557dc"
_NUMBER = r"(?:\d+(?:d\d+)?|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|twenty|a|an)"
_COUNTED_TEXT = re.compile(rf"\b({_NUMBER})(?:\s+|[-\u2011\u2013])(rounds?|minutes?|hours?)(?:\b|(?=Concentration:))", re.I)
_NEXT_INTERVAL = re.compile(r"\bfor the next (round|minute|hour)\b", re.I)
_VARIABLE_INTERVAL = re.compile(r"\b(rounds|minutes|hours)\s+equal to\b", re.I)
# A lexical repeat mention includes an ally's granted re-save. The second arm
# also catches a saving throw printed at each turn without the word 'repeat'.
_REPEAT_TEXT = re.compile(
    r"\brepeat(?:s|ed|ing)?\b[^.\n!?]{0,180}\b(?:saves?|saving throws?)\b"
    r"|\b(?:saves?|saving throws?)\b[^.\n!?]{0,180}\b(?:each|every)\b[^.\n!?]{0,80}\bturns?\b", re.I)
_TURN_SCHEDULE = re.compile(r"\b(?:start|end) of (?:each|every)\b[^.\n!?]{0,50}\bturns?\b", re.I)
_WORD_NUMBER = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
                "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11,
                "twelve": 12, "twenty": 20, "a": 1, "an": 1}

# These are the baseline _turn_phrase lexical patterns, intentionally local:
# this audit can report pre-fix metadata collisions without importing combat
# code or changing its meaning when the runtime precedence is repaired.
_WHOSE = r"(?P<who>your|its|their|his|her|the \w+(?:'|\u2019)s|that \w+(?:'|\u2019)s)"
_LEAD = r"(?:until|before|expires at|ends at)"
_BASELINE_TURN_PHRASES = (
    re.compile(rf"\b{_LEAD} the end of {_WHOSE} (?:next|following) turn\b", re.I),
    re.compile(rf"\b{_LEAD} (?:the start of )?{_WHOSE} (?:next|following) turn\b", re.I),
    re.compile(r"\b(?:(?:until|before) the end of (?:the current|this|that|the|your|its|their)|"
               r"(?:for )?the rest of (?:the|this|that)(?: current)?) turn\b", re.I),
)


def read_json(path: Path) -> tuple[Any, str]:
    raw = path.read_bytes()
    return json.loads(raw), hashlib.sha256(raw).hexdigest()


def duration_kind(value: Any) -> str:
    return str(value.get("kind") if isinstance(value, dict) else value or "").strip().lower()


def printed_counts(text: str) -> list[str]:
    counts = set()
    for found in _COUNTED_TEXT.finditer(text):
        number = found[1].lower()
        number = str(_WORD_NUMBER.get(number, number))
        counts.add(f"{number} {found[2].lower().rstrip('s')}")
    # The text export occasionally joins 'minuteConcentration:'. The lookahead
    # above recognizes that header boundary without modifying the source file.
    counts.update(f"1 {found[1].lower()}" for found in _NEXT_INTERVAL.finditer(text))
    counts.update(f"variable {found[1].lower().rstrip('s')}" for found in _VARIABLE_INTERVAL.finditer(text))
    return sorted(counts)


def repeat_sentences(text: str) -> list[str]:
    return [line.strip() for line in re.split(r"[.\n!?]+", text)
            if _REPEAT_TEXT.search(line)]


def baseline_turn_phrase(row: dict[str, Any]) -> str | None:
    for field in ("evidence", "on"):
        text = re.sub(r"\s+", " ", str(row.get(field) or ""))
        found = [match for pattern in _BASELINE_TURN_PHRASES for match in pattern.finditer(text)]
        if found:
            return min(found, key=lambda match: match.start()).group(0)
    return None


def walk(value: Any, path: str = "", ancestors: tuple = ()) -> Iterator[tuple[dict, str, tuple]]:
    """Every effect dictionary, with enclosing effect types and child fields.

    Walking all child fields includes conditional/zone/plugin storage. Such
    storage is reported as a structural candidate, never assumed to execute.
    """
    if isinstance(value, list):
        for index, child in enumerate(value):
            yield from walk(child, f"{path}[{index}]", ancestors)
    elif isinstance(value, dict):
        is_effect = isinstance(value.get("type"), str)
        if is_effect:
            yield value, path, ancestors
        for key, child in value.items():
            ancestry = (*ancestors, (value["type"], key, path)) if is_effect else ancestors
            yield from walk(child, f"{path}.{key}" if path else key, ancestry)


def effect_rows(mechanic: dict) -> Iterator[tuple[dict, str, tuple]]:
    for field in ("effects", "options", "modifier"):
        yield from walk(mechanic.get(field), field)


def scope(path: str) -> str:
    return "modifier" if path.startswith("modifier") else "option" if path.startswith("options") else "effects"


def amount_status(row: dict, mechanic: dict) -> dict:
    """Resolve only the baseline's numeric amount selection, without execution."""
    duration, ability = row.get("duration"), mechanic.get("duration") or {}
    kind = duration_kind(duration)
    amount = duration.get("amount") if isinstance(duration, dict) else None
    if not amount and ability.get("kind") == kind:
        amount = ability.get("amount")
    amount = amount or 1
    try:
        numeric = int(amount)
    except (TypeError, ValueError):
        numeric = None
    return {"effective_amount": amount, "positive_integer_amount": numeric is not None and numeric > 0,
            "amount_formula": duration.get("amount_formula") if isinstance(duration, dict) else None,
            "ability_concentration": bool(ability.get("concentration"))}


def fail_route(ancestors: tuple) -> dict[str, Any] | None:
    saves = [i for i, (kind, _, _) in enumerate(ancestors) if kind == "save"]
    if not saves:
        return None
    index = saves[-1]
    if ancestors[index][1] != "on_fail":
        return None
    before, after = ancestors[:index], ancestors[index + 1:]
    # These are separate axes: a direct child of save.on_fail can itself be
    # inside an attack or conditional gate, and can belong to a reaction.
    return {
        "save_path": ancestors[index][2],
        "condition_placement": "direct" if not after else "nested",
        "save_placement": "root" if not before else "attack" if all(k == "attack" for k, _, _ in before) else "conditional_or_plugin",
        "before_save": [f"{kind}.{branch}" for kind, branch, _ in before],
        "after_save": [f"{kind}.{branch}" for kind, branch, _ in after],
        "attack_after_save_resets_context": any(kind == "attack" for kind, _, _ in after),
    }


def census(authority: dict, texts: dict, duration_rules: dict, hashes: dict) -> dict:
    mechanics = authority["mechanics"]
    counted_kinds = {key for key, value in duration_rules["duration_rounds"].items()
                     if isinstance(value, int) and not isinstance(value, bool) and value > 0}
    categories: dict[str, set[str]] = {}
    records, conditions, collisions, outcome_pairs, scaled_collisions = [], [], [], [], []
    poison_repeat_candidates, poison_fail_candidates = [], []
    phrases: Counter = Counter()
    scheduled_repeats: set[str] = set()
    own_counted_rows = own_repeat_rows = all_failed_condition_rows = 0

    def add(category: str, mechanic_id: str) -> None:
        categories.setdefault(category, set()).add(mechanic_id)

    for key, mechanic in sorted(mechanics.items()):
        text_key = key if key in texts else mechanic.get("split_of")
        text = texts.get(text_key, "")
        counts, repeats = printed_counts(text), repeat_sentences(text)
        counted_print, repeat_print = bool(counts), bool(repeats)
        if counted_print:
            add("printed_counted_time", key)
            phrases.update(counts)
        if repeat_print:
            add("printed_repeat_save", key)
        if any(_TURN_SCHEDULE.search(sentence) for sentence in repeats):
            scheduled_repeats.add(key)
        printed_signal = counted_print or repeat_print
        if printed_signal:
            add("printed_counted_or_repeat", key)
        rows = list(effect_rows(mechanic))
        ability_counted = duration_kind(mechanic.get("duration")) in counted_kinds
        if ability_counted:
            add("structured_ability_counted_duration", key)
        structured_counted = ability_counted
        structured_repeat = False
        for row, path, ancestors in rows:
            own_counted = duration_kind(row.get("duration")) in counted_kinds
            scaled_counted = any(isinstance(entry, list) and len(entry) == 3 and duration_kind(entry[2]) in counted_kinds
                                 for entry in row.get("duration_by_cl") or [])
            repeat_metadata = bool(row.get("repeat_save"))
            if row["type"] == "repeat_save":
                add("structured_granted_repeat_save_effect", key)
            if own_counted or scaled_counted:
                structured_counted = True
                own_counted_rows += 1
            if repeat_metadata:
                structured_repeat = True
                own_repeat_rows += 1
            phrase = baseline_turn_phrase(row) if own_counted or scaled_counted else None
            if own_counted and (phrase or row.get("expires_on")):
                collisions.append({"mechanic_id": key, "name": mechanic["name"], "path": path,
                                   "type": row["type"], "duration": row["duration"],
                                   "turn_phrase": phrase, "explicit_expiry": row.get("expires_on"),
                                   "evidence": row.get("evidence"), "repeat_save": row.get("repeat_save"),
                                   "failed_save_route": fail_route(ancestors),
                                   **amount_status(row, mechanic)})
            if scaled_counted and (phrase or row.get("expires_on")):
                scaled_collisions.append({"mechanic_id": key, "path": path, "duration_by_cl": row["duration_by_cl"],
                                          "turn_phrase": phrase, "explicit_expiry": row.get("expires_on")})
            if row["type"] == "save":
                for fail in row.get("on_fail") or []:
                    if not isinstance(fail, dict) or fail.get("type") != "condition" or not (duration_kind(fail.get("duration")) in counted_kinds or fail.get("repeat_save")):
                        continue
                    for success in row.get("on_success") or []:
                        if isinstance(success, dict) and success.get("type") == "condition" and success.get("condition") == fail.get("condition"):
                            outcome_pairs.append({"mechanic_id": key, "name": mechanic["name"], "save_path": path,
                                                  "condition": fail.get("condition"), "failed_duration": fail.get("duration"),
                                                  "failed_repeat_save": fail.get("repeat_save"), "success_duration": success.get("duration"),
                                                  "success_repeat_save": success.get("repeat_save")})
            if row["type"] != "condition":
                continue
            route = fail_route(ancestors)
            if str(row.get("condition") or "").lower() == "poisoned":
                poison_row = {"mechanic_id": key, "name": mechanic["name"], "path": path,
                              "scope": scope(path), "economy": mechanic["activation"]["economy"],
                              "duration": row.get("duration"), "repeat_save": row.get("repeat_save"),
                              "failed_save_route": route}
                if repeat_metadata:
                    poison_repeat_candidates.append(poison_row)
                if route is not None:
                    poison_fail_candidates.append(poison_row)
            if route is None:
                continue
            all_failed_condition_rows += 1
            add("save_on_fail_condition_any", key)
            if printed_signal:
                add("printed_signal_with_save_on_fail_condition", key)
            if own_counted or scaled_counted or repeat_metadata:
                add("save_on_fail_condition_own_counted_or_repeat", key)
            if own_counted or scaled_counted:
                add("save_on_fail_condition_own_counted", key)
            if repeat_metadata:
                add("save_on_fail_condition_repeat_metadata", key)
            if printed_signal or own_counted or scaled_counted or repeat_metadata:
                conditions.append({"mechanic_id": key, "name": mechanic["name"], "path": path,
                                   "scope": scope(path), "economy": mechanic["activation"]["economy"],
                                   "condition": row.get("condition"), "own_counted": own_counted or scaled_counted,
                                   "ability_counted": ability_counted, "duration": row.get("duration"),
                                   "repeat_save": row.get("repeat_save"), "printed_signal": printed_signal,
                                   "evidence": row.get("evidence"), "baseline_turn_phrase": phrase,
                                   "deferred": bool(row.get("deferred")), **route})
        if structured_counted:
            add("structured_any_counted_duration", key)
        if structured_repeat:
            add("structured_repeat_save_metadata", key)
        if structured_counted or structured_repeat:
            add("structured_counted_or_repeat", key)
        if printed_signal or structured_counted or structured_repeat:
            records.append({"mechanic_id": key, "name": mechanic["name"], "economy": mechanic["activation"]["economy"],
                            "text_key": text_key, "printed_counted_phrases": counts,
                            "printed_repeat_sentences": repeats, "structured_counted": structured_counted,
                            "structured_repeat_save": structured_repeat})

    for category in ("printed_counted_time", "printed_repeat_save", "printed_counted_or_repeat",
                     "structured_any_counted_duration", "structured_repeat_save_metadata", "structured_counted_or_repeat"):
        categories.setdefault(category, set())
    printed, structured = categories["printed_counted_or_repeat"], categories["structured_counted_or_repeat"]
    candidates = [row for row in conditions if row["printed_signal"]]
    own_candidates = [row for row in conditions if row["own_counted"] or row["repeat_save"]]

    def partition(rows: list[dict], field: str) -> dict:
        return {value: {"rows": sum(row[field] == value for row in rows),
                        "mechanics": len({row["mechanic_id"] for row in rows if row[field] == value})}
                for value in sorted({row[field] for row in rows})}

    return {
        "method": "static_source_census_v1", "baseline_for_turn_phrase_patterns": BASELINE,
        "inputs_sha256": hashes,
        "scope": {"mechanics": len(mechanics), "rules_text_entries": len(texts),
                  "inherited_split_text": sum(key not in texts and row.get("split_of") in texts for key, row in mechanics.items()),
                  "missing_text": sorted(key for key, row in mechanics.items() if key not in texts and row.get("split_of") not in texts),
                  "counted_kinds_from_rules": sorted(counted_kinds)},
        "mechanic_counts": {**{category: len(ids) for category, ids in sorted(categories.items())},
                            "printed_repeat_with_turn_schedule": len(scheduled_repeats),
                            "printed_and_structured_signal": len(printed & structured),
                            "printed_signal_without_structured_signal": len(printed - structured),
                            "structured_signal_without_printed_signal": len(structured - printed)},
        "printed_counted_phrases_mechanics": dict(sorted(phrases.items())),
        "printed_counted_units_mechanics": {unit: sum(any(phrase.endswith(" " + unit) for phrase in row["printed_counted_phrases"])
                                                     for row in records) for unit in ("round", "minute", "hour")},
        "effect_rows": {"own_counted_duration": own_counted_rows, "repeat_save_metadata": own_repeat_rows,
                        "all_save_on_fail_condition": all_failed_condition_rows,
                        "printed_signal_save_on_fail_condition": len(candidates),
                        "own_counted_or_repeat_save_on_fail_condition": len(own_candidates),
                        "own_counted_save_on_fail_condition": sum(row["own_counted"] for row in conditions),
                        "repeat_save_on_fail_condition": sum(bool(row["repeat_save"]) for row in conditions)},
        "printed_signal_failed_condition_partitions": {field: partition(candidates, field)
                                                       for field in ("scope", "economy", "condition_placement", "save_placement")},
        "own_signal_failed_condition_partitions": {field: partition(own_candidates, field)
                                                   for field in ("scope", "economy", "condition_placement", "save_placement")},
        "baseline_precedence_collision_rows": collisions,
        "baseline_scaled_precedence_collision_rows": scaled_collisions,
        # Reader classification below is source inspection, not an execution
        # claim. condition -> block_condition; state -> typed_executor.state.
        # pill_devouring_cost stores its own ten-round clock and is excluded.
        "baseline_precedence_collision_counts": {
            "rows": len(collisions), "mechanics": len({row["mechanic_id"] for row in collisions}),
            "shared_condition_or_state_expiry_readers": sum(row["type"] in ("condition", "state") for row in collisions),
            "save_on_fail_condition_readers": sum(row["type"] == "condition" and row["failed_save_route"] is not None for row in collisions),
            "independent_pill_devouring_clock": sum(row["type"] == "pill_devouring_cost" for row in collisions),
        },
        "delayed_poison_repeat_candidates": poison_repeat_candidates,
        "delayed_poison_candidate_counts": {
            "poisoned_with_repeat_metadata_rows": len(poison_repeat_candidates),
            "poisoned_with_repeat_metadata_mechanics": len({row["mechanic_id"] for row in poison_repeat_candidates}),
            "poisoned_failed_save_rows": len(poison_fail_candidates),
            "poisoned_failed_save_mechanics": len({row["mechanic_id"] for row in poison_fail_candidates}),
        },
        "outcome_condition_pair_counts": {"rows": len(outcome_pairs), "mechanics": len({row["mechanic_id"] for row in outcome_pairs})},
        "outcome_condition_pairs": outcome_pairs,
        "mechanic_ids_by_category": {category: sorted(ids) for category, ids in sorted(categories.items())},
        "records": records, "failed_condition_candidates": conditions,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--authority", type=Path, default=APP / "authority/Tianxia_Typed_Mechanics_Authority_R1.json")
    parser.add_argument("--rules-text", type=Path, default=APP / "authority/typed_mechanics/rules_text.json")
    parser.add_argument("--duration-rules", type=Path, default=APP / "combat/rules/typed_conditions.json")
    parser.add_argument("--details", action="store_true", help="also emit IDs, source phrases and every condition candidate")
    args = parser.parse_args()
    authority, authority_hash = read_json(args.authority)
    texts, text_hash = read_json(args.rules_text)
    rules, rules_hash = read_json(args.duration_rules)
    result = census(authority, texts, rules, {"authority": authority_hash, "rules_text": text_hash, "duration_rules": rules_hash})
    if not args.details:
        for key in ("mechanic_ids_by_category", "records", "failed_condition_candidates", "outcome_condition_pairs"):
            result.pop(key)
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
