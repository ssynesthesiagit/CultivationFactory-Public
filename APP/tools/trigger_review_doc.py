"""Rebuild docs/rules/TRIGGER_NORMALIZATION_REVIEW.md from the normalized-trigger overlay (owner 2026-09-26).

Reads authority/typed_mechanics/trigger_normalization.jsonl (rule-based rows), and lists
first what the owner should check: rows combat uses although the rewrite simplified the wording, then
rows combat does not use.  The style guide at the top of the existing document is kept as written.

    python tools/trigger_review_doc.py
"""

from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))

from combat.trigger_overlay import OVERLAY_PATH, enforceable, from_model, own_action, trigger_hash, usable  # noqa: E402

DOC = APP.parent / "docs/rules/TRIGGER_NORMALIZATION_REVIEW.md"
AUTHORITY = APP / "authority/Tianxia_Typed_Mechanics_Authority_R1.json"


def _cell(value: object) -> str:
    return " ".join(str(value or "").split()).replace("|", "\\|")[:220]


def main() -> int:
    authority = json.loads(AUTHORITY.read_text(encoding="utf-8"))
    mechanics, aspects = authority["mechanics"], authority.get("aspect_names") or {}
    rows: dict[tuple[str, str], dict] = {}
    if OVERLAY_PATH.is_file():
        for line in OVERLAY_PATH.read_text(encoding="utf-8").splitlines():
            if line.strip():
                row = json.loads(line)
                rows[(row["mechanic_id"], row["text_sha256"])] = row
    current = []
    for (mechanic_id, text_sha), row in rows.items():
        mechanic = mechanics.get(mechanic_id)
        if mechanic is None or trigger_hash((mechanic.get("activation") or {}).get("trigger")) != text_sha:
            continue  # stale: the printed trigger changed since it was normalized
        group = (aspects.get(mechanic.get("aspect_id")) or mechanic.get("aspect_id")
                 or ("Foundation features" if mechanic.get("kind") == "foundation_feature" else "Path / Subpath features"))
        used = usable(row)
        status = ("used, wording simplified" if used and row.get("intent_changed") else "used" if used
                  else "not used: " + ("wording the grammar can't express" if row.get("event") in (None, "", "other")
                                       else "your own action, not an attack on you" if own_action(row)
                                       else "has a limit combat can't check yet" if not enforceable(row)
                                       else f"{row.get('confidence')} confidence"))
        current.append({**row, "_name": mechanic["name"], "_group": group, "_status": status})
    header = DOC.read_text(encoding="utf-8").split("\n## Summary", 1)[0] if DOC.is_file() else "# Trigger Normalization Review\n"
    by_status = Counter(row["_status"] if not row["_status"].startswith("not used") else "not used" for row in current)
    by_source = Counter("DeepSeek V4.1 Flash" if from_model(row) else "rule-based" for row in current)
    events = Counter(row.get("event") for row in current)
    lines = [header.rstrip(), "", "## Summary", "",
             f"{len(current)} normalized triggers ({', '.join(f'{n} {k}' for k, n in by_source.most_common())}).",
             f"Combat uses {by_status['used'] + by_status['used, wording simplified']}: {by_status['used']} as written and "
             f"{by_status['used, wording simplified']} where the rewrite simplified the wording (check these first). "
             f"{by_status['not used']} are not used.",
             "", "Events: " + ", ".join(f"`{k}` {n}" for k, n in events.most_common()), ""]
    columns = "| Name | Original trigger | Normalized trigger | Event | Subject | Status | Source |\n|---|---|---|---|---|---|---|"

    def table(items: list[dict]) -> list[str]:
        return [columns] + [f"| {_cell(r['_name'])} | {_cell(r.get('original_trigger'))} | {_cell(r.get('normalized_trigger'))} | "
                            f"`{r.get('event')}` | {_cell(r.get('subject'))} | {r['_status']} | "
                            f"{'DeepSeek' if from_model(r) else 'rules'} |" for r in sorted(items, key=lambda r: (r['_group'], r['_name']))]

    simplified = [r for r in current if r["_status"] == "used, wording simplified"]
    unused = [r for r in current if r["_status"].startswith("not used")]
    lines += [f"## Check first: used, wording simplified ({len(simplified)})", "",
              "Combat uses these; the rewrite says it simplified the printed trigger. Fix the rule text or the row if the intent changed.", "",
              *table(simplified), "", f"## Not used ({len(unused)})", "",
              "Not used: the grammar can't express them yet, they describe your own action, or they carry a limit combat can't check yet (a damage or save type, a mark, a zone, a weapon), so using them would make the reaction fire more often than its rule allows.", "", *table(unused), ""]
    groups: dict[str, list[dict]] = defaultdict(list)
    for row in current:
        if row["_status"] == "used":
            groups[row["_group"]].append(row)
    lines += [f"## Used as written, by Aspect / source ({sum(len(v) for v in groups.values())})", ""]
    for group in sorted(groups):
        lines += [f"### {group} ({len(groups[group])})", "", *table(groups[group]), ""]
    DOC.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"{DOC.relative_to(APP.parent)}: {len(current)} rows; used {by_status['used']} + simplified {by_status['used, wording simplified']}; not used {by_status['not used']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
