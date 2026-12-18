"""Extract the Factory's terminology rules from the Bible rename table.

Usage: python APP/tools/build_aspect_terms.py PATH/rename_table.json
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path


def build(source: Path) -> dict:
    table = json.loads(source.read_text(encoding="utf-8"))
    keys = (
        "names", "aliases_other_spellings_to_short_name", "generic_term_map",
        "titles", "heading_suffixes", "articles",
    )
    rules = {key: table[key] for key in keys}
    rules["short_lists"] = table["short_lists"]["map"]
    rules["entry_names_that_changed"] = table["entry_names_that_changed"]["map"]
    rules["kept_shape_rule"] = {
        key: value for key, value in table["kept_shape_rule"].items()
        if key.startswith("regex_")
    }
    # Shape contexts confirmed by the final pin, beyond the measured-area
    # examples in the original table.
    rules["kept_shape_rule"]["regex_shape_word_before"] += (
        r"|antimagic field\**\s+$"
    )
    other_shape = r"\b(?:cones?|cubes?|cylinders?|domes?|lines?)\b"
    separator = r"(?:,[ \t]*(?:(?:and|or)[ \t]+)?|[ \t]+(?:and|or)[ \t]+)"
    rules["kept_shape_rule"]["regex_shape_list_before"] = other_shape + separator + "$"
    rules["kept_shape_rule"]["regex_shape_list_after"] = "^" + separator + other_shape
    rules["kept_shape_rule"]["regex_word"] = (
        r"(?!(?:aspect of Ashfall|aspect is your \*\*Hall of Spoken Deeds Domain"
        r"|spheres and cylinders|aspect as difficult terrain)\b)" + rules["kept_shape_rule"]["regex_word"]
    )
    # Bare legacy "Aspect" uses need a source-context decision, not a global
    # substitution. Keep only forms that identify their meaning by themselves.
    rules["dao_divinity"] = {
        old: new for old, new in table["dao_divinity"].items()
        if old != "scope" and "(Book 7 sense)" not in old
    }
    features = {}
    for feature in table["feature_renames"]:
        for old, new in zip(feature["old"].split(" / "), feature["new"].split(" / "), strict=True):
            if old in {"bare Aspect(s)", "an Aspect", "the chosen Aspect"}:
                continue
            features[old.replace("(s)", "")] = new.replace("(s)", "")
            if "(s)" in old:
                features[old.replace("(s)", "s")] = new.replace("(s)", "s")
        if "table_header" in feature:
            old, new = feature["table_header"].split(" -> ")
            features[old] = new
    rules["feature_renames"] = features
    # Old-term mapping keys convert retired input only; no live input
    # carries the capitalised term any more, so they are not kept.
    def _old_term(key: str) -> bool:
        return any(tok[:1].isupper() and tok.casefold() in {"aspect", "aspects"}
                   for tok in re.findall(r"[A-Za-z]+", key))
    for key in ("generic_term_map", "titles", "heading_suffixes"):
        rules[key] = {old: new for old, new in rules[key].items() if not _old_term(old)}
    rules["entry_names_that_changed"] = {
        old: new for old, new in rules["entry_names_that_changed"].items() if not _old_term(old)
    }
    rules["kept_shape_rule"]["regex_word"] = rules["kept_shape_rule"]["regex_word"].replace("[Ss]pheres?", "aspects?")
    # The example in the apply order is also a protected phrase on a rerun:
    # its new "Dao Aspect" names a game Aspect, not a Book 7 Divinity.
    rules["kept_aspect_phrases"] = [
        phrase for step in table["apply_order"]
        for phrase in re.findall(r"'([^']+ Aspects?)' \(was '[^']+'\)", step)
    ]
    rules["kept_aspect_phrases"] += [
        phrase for entry in table["left_alone_on_purpose"]
        for phrase in re.findall(r"'([^']+ Aspects modules)'", entry)
    ]
    return rules


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    args = parser.parse_args()
    output = Path(__file__).resolve().parents[1] / "authority/aspect_terms.json"
    output.write_text(json.dumps(build(args.source), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
