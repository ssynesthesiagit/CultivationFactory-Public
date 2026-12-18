"""Normalize every reaction/triggered-feature trigger into one shared canonical grammar (owner 2026-09-26).

The owner made these Aspects over many sessions; trigger wording drifted ("targets you with an
attack" vs "makes an attack roll against you" vs "is targeted by an attack"). This tool asks DeepSeek
V4.1 Flash (via the owner's second Command Code account -- the only model/route used here, per owner
rule) to rewrite each trigger into the shared grammar below -- same wording as used by
combat/reaction_triggers.py's classify_mechanic overlay (combat/trigger_overlay.py) and the sibling
agent's new engine hooks -- while keeping the owner's intent. It does NOT edit the rulebook sources,
the catalog, or character creation: it only appends rows to
authority/typed_mechanics/trigger_normalization.jsonl, resumed by (mechanic_id, text_sha256), so a
run can stop and pick back up. See docs/rules/TRIGGER_NORMALIZATION_REVIEW.md for the grammar's owner
-facing write-up and the current review queue.

Scope (three groups, de-duplicated by mechanic_id -- printed by --scope before any call):
  1. every mechanic whose activation.economy is "reaction";
  2. foundation_feature mechanics that are triggered (economy "no_action", or any activation.trigger);
  3. passive mechanics whose trigger starts with When/Whenever and have typed effects.

    python tools/normalize_triggers.py --scope                      # counts only, no calls
    python tools/normalize_triggers.py --model deepseek/deepseek-v4.1-flash --batch 12 --workers 5
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))
sys.path.insert(0, str(APP / "tools"))

from typed_mechanics_helpers import source_texts  # noqa: E402
from type_resources import _call  # noqa: E402  (reuse the owner's Command Code call pattern)

AUTHORITY = APP / "authority/Tianxia_Typed_Mechanics_Authority_R1.json"
OUT = APP / "authority/typed_mechanics/trigger_normalization.jsonl"
SCHEMA = "TianxiaFoundry.TriggerNormalization.v1"
COMMANDCODE_MODEL = "deepseek/deepseek-v4.1-flash"  # the only model to run through Command Code (owner 2026-09-26)

EVENTS = [
    "attacked", "hit", "missed", "damaged", "drop_to_zero", "bloodied",
    "save_made", "save_failed", "save_succeeded", "condition_gained",
    "technique_targets", "technique_used", "critical_hit", "natural_1",
    "moved", "own_action", "other",
]
SUBJECTS_HINT = "you | an ally | a creature | a hostile creature | a creature bearing your <Mark name>"
CONFIDENCES = ("high", "medium", "low")

GRAMMAR = """Canonical trigger grammar (use exactly these event ids):
"When <subject> <event> [within N feet] [with a melee|ranged attack] [while <condition>]"
subjects: {subjects}
events:
- makes an attack roll against <subject> [attacked]; hits <subject> with an attack [hit]; misses <subject> with an attack [missed]
- <subject> takes damage [damaged]; <subject> would be reduced to 0 HP [drop_to_zero]; <subject> is reduced below half HP [bloodied]
- <subject> makes / fails / succeeds on a saving throw [save_made / save_failed / save_succeeded]
- <subject> gains the <Condition> condition [condition_gained]
- a creature uses a technique that targets <subject> [technique_targets]; a creature within N feet uses a technique [technique_used]
- scores a critical hit against <subject> [critical_hit]; rolls a natural 1 [natural_1]
- enters / leaves <subject>'s reach, moves within N feet [moved]
- <subject> hits / deals damage / spends <resource> / uses <ability> [own_action]
- anything else: keep the owner's wording verbatim and use event "other"
""".format(subjects=SUBJECTS_HINT)

PROMPT = GRAMMAR + """
Return ONLY one JSON object, no prose, no code fences. Its keys are the MECHANIC IDs below. Each value:
{"normalized_trigger": "When ...", "event": "...", "subject": "...", "range_ft": null, "attack_filter": "none",
 "condition": "", "mark_name": "", "extra_conditions": "", "intent_changed": false, "confidence": "high", "note": ""}

Rewrite ONLY the trigger into the grammar above; do not invent numbers, ranges, Mark names, or
conditions that are not in the printed trigger text. "event" must be exactly one of: {events}.
"subject" is the noun phrase filling <subject> (usually "you", "an ally", "a creature", "a hostile
creature", or "a creature bearing your <printed Mark name>"); if the owner's exact subject phrase does
not fit one of those, keep it verbatim and set "intent_changed": true.
"range_ft" is the integer from a "within N feet" clause in the ORIGINAL trigger, else null -- never a
number that is not printed. "attack_filter" is "melee", "ranged", or "none", only if that word is in
the original trigger. "condition" is a trailing "while ..." clause verbatim, else "". "mark_name" is
the exact printed "<...> Mark" phrase when the subject bears one, else "". "extra_conditions" is
anything in the original trigger the grammar above cannot express (extra alternative clauses, a second
range, etc.) -- copy it verbatim rather than dropping it; if you use this field, set
"intent_changed": true. "confidence" is "high" (a clean single-clause trigger), "medium" (mostly clean
but something moved to extra_conditions or subject is non-canonical), or "low" (you are not sure the
event/subject is right). "note" is a short reason when confidence is not high or intent_changed is
true, else "".

EXAMPLE 1 (a mark-bearer trigger; subject is the attacker, "you" is the fixed target of your own reaction)
MECHANIC ID: EX_1
NAME: Turn the Blade Aside
CURRENT TRIGGER: A creature bearing your Beauty Mark targets you with an attack
VALUE: {"normalized_trigger": "When a creature bearing your Beauty Mark makes an attack roll against you",
"event": "attacked", "subject": "a creature bearing your Beauty Mark", "range_ft": null, "attack_filter": "none",
"condition": "", "mark_name": "Beauty Mark", "extra_conditions": "", "intent_changed": false, "confidence": "high", "note": ""}

EXAMPLE 2 (a clean self-trigger with a range and a melee filter)
MECHANIC ID: EX_2
NAME: Iron Skin Ward
CURRENT TRIGGER: A creature within 10 feet of you hits you with a melee attack
VALUE: {"normalized_trigger": "When a creature hits you with an attack within 10 feet with a melee attack",
"event": "hit", "subject": "you", "range_ft": 10, "attack_filter": "melee", "condition": "", "mark_name": "",
"extra_conditions": "", "intent_changed": false, "confidence": "high", "note": ""}

EXAMPLE 3 (a compound trigger the grammar cannot fully express: pick the first/primary clause,
keep the rest verbatim in extra_conditions, and flag it for owner review)
MECHANIC ID: EX_3
NAME: Ember Ward
CURRENT TRIGGER: You take damage or fail a saving throw against Fire
VALUE: {"normalized_trigger": "When you take damage", "event": "damaged", "subject": "you", "range_ft": null,
"attack_filter": "none", "condition": "", "mark_name": "", "extra_conditions": "fail a saving throw against Fire",
"intent_changed": true, "confidence": "medium", "note": "original also triggers on a failed save against Fire; only the damage clause is structured."}

{items}
"""


def _has_typed_effects(mechanic: dict) -> bool:
    return bool(mechanic.get("effects") or mechanic.get("on_hit") or mechanic.get("on_miss")
                or mechanic.get("on_fail") or mechanic.get("on_success"))


def scope(authority: dict) -> dict[str, str]:
    """mechanic_id -> group ('reaction' | 'foundation' | 'passive'), de-duplicated (reaction wins ties)."""
    mechanics = authority["mechanics"]
    out: dict[str, str] = {}
    for key, mechanic in mechanics.items():
        if (mechanic.get("activation") or {}).get("economy") == "reaction":
            out[key] = "reaction"
    for key, mechanic in mechanics.items():
        if key in out:
            continue
        if mechanic.get("kind") == "foundation_feature":
            activation = mechanic.get("activation") or {}
            if activation.get("economy") == "no_action" or activation.get("trigger"):
                out[key] = "foundation"
    for key, mechanic in mechanics.items():
        if key in out:
            continue
        activation = mechanic.get("activation") or {}
        trigger = str(activation.get("trigger") or "").strip().lower()
        if activation.get("economy") == "passive" and trigger.startswith(("when", "whenever")) and _has_typed_effects(mechanic):
            out[key] = "passive"
    return out


def _hash(text: str) -> str:
    return hashlib.sha256((text or "").strip().encode("utf-8")).hexdigest()


def validate(result: dict, mechanic_id: str, name: str, original_trigger: str) -> tuple[dict, list[str]]:
    """The grounded fields for one answer, and rejection reasons (kept in the row for review)."""
    rejected: list[str] = []
    lowered = original_trigger.lower()
    event = str(result.get("event") or "other").strip().lower()
    if event not in EVENTS:
        rejected.append(f"event '{event}' not in the canonical list")
        event = "other"
    range_ft = result.get("range_ft")
    if isinstance(range_ft, bool) or not isinstance(range_ft, int):
        range_ft = None
    if range_ft is not None and str(range_ft) not in original_trigger:
        rejected.append(f"range_ft {range_ft} not printed in the trigger text")
        range_ft = None
    attack_filter = str(result.get("attack_filter") or "none").strip().lower()
    if attack_filter not in ("melee", "ranged", "none") or attack_filter not in lowered:
        if attack_filter != "none":
            rejected.append(f"attack_filter '{attack_filter}' not printed in the trigger text")
        attack_filter = "none"
    mark_name = str(result.get("mark_name") or "").strip()
    if mark_name and mark_name.lower() not in lowered:
        rejected.append(f"mark_name '{mark_name}' not printed in the trigger text")
        mark_name = ""
    condition = str(result.get("condition") or "").strip()
    if condition and re.sub(r"\s+", " ", condition.lower()) not in re.sub(r"\s+", " ", lowered):
        rejected.append("condition not printed in the trigger text")
        condition = ""
    confidence = str(result.get("confidence") or "low").strip().lower()
    if confidence not in CONFIDENCES:
        rejected.append(f"confidence '{confidence}' not high/medium/low")
        confidence = "low"
    intent_changed = bool(result.get("intent_changed", False))
    normalized_trigger = str(result.get("normalized_trigger") or "").strip()
    if not normalized_trigger.lower().startswith("when"):
        rejected.append("normalized_trigger does not start with 'When'")
        confidence = "low"
    if rejected:
        confidence = "low"
    checked = {
        "normalized_trigger": normalized_trigger or original_trigger, "event": event,
        "subject": str(result.get("subject") or "").strip(), "range_ft": range_ft,
        "attack_filter": attack_filter, "condition": condition, "mark_name": mark_name,
        "extra_conditions": str(result.get("extra_conditions") or "").strip(),
        "intent_changed": intent_changed or bool(rejected), "confidence": confidence,
        "note": str(result.get("note") or "").strip(),
    }
    return checked, rejected


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default=COMMANDCODE_MODEL)
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--ids", nargs="*", default=[])
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--batch", type=int, default=12)
    parser.add_argument("--workers", type=int, default=5)
    parser.add_argument("--timeout", type=int, default=600)
    parser.add_argument("--scope", action="store_true", help="print per-group counts and exit; no calls")
    args = parser.parse_args()
    if args.model != COMMANDCODE_MODEL:
        parser.error(f"Command Code runs use only {COMMANDCODE_MODEL} (owner rule); got {args.model}")

    authority = json.loads(AUTHORITY.read_text(encoding="utf-8"))
    groups = scope(authority)
    from collections import Counter
    counts = Counter(groups.values())
    print(f"scope: reaction={counts['reaction']} foundation={counts['foundation']} passive={counts['passive']} "
          f"total={len(groups)}", flush=True)
    if args.scope:
        return 0

    texts = source_texts()
    done: set[tuple[str, str]] = set()
    if args.out.exists():
        for line in args.out.read_text(encoding="utf-8").splitlines():
            if line.strip():
                row = json.loads(line)
                done.add((row["mechanic_id"], row.get("text_sha256")))

    keys = args.ids or sorted(groups, key=lambda k: (groups[k] != "reaction", groups[k] != "foundation", k))
    queue = []
    for key in keys:
        if key not in groups:
            continue
        mechanic = authority["mechanics"][key]
        trigger = (mechanic.get("activation") or {}).get("trigger") or ""
        if not trigger:
            continue  # a handful of null-trigger mechanics need a human to find the trigger sentence in the printed text
        if (key, _hash(trigger)) in done:
            continue
        queue.append(key)
    if args.limit:
        queue = queue[: args.limit]
    print(f"{len(queue)} triggers to normalize in this run", flush=True)
    if not queue:
        return 0

    lock = threading.Lock()
    batches = [queue[i:i + args.batch] for i in range(0, len(queue), args.batch)]
    totals = {"done": 0, "input": 0, "output": 0, "errors": 0}
    stop = threading.Event()
    prompt_sha = hashlib.sha256(PROMPT.encode()).hexdigest()

    def work(numbered):
        number, keys_ = numbered
        if stop.is_set():
            return
        blocks = []
        for key in keys_:
            mechanic = authority["mechanics"][key]
            trigger = (mechanic.get("activation") or {}).get("trigger") or ""
            printed = texts.get(key, "")
            blocks.append(f"MECHANIC ID: {key}\nNAME: {mechanic.get('name')}\nCURRENT TRIGGER: {trigger}\nPRINTED TEXT:\n{printed.strip()}")
        prompt = PROMPT.replace("{items}", "\n\n".join(blocks))
        output = None
        for attempt in range(2):
            try:
                output, seconds, usage = _call(args.model, prompt, args.timeout,
                                               Path("/var/tmp/cf-commandcode-work") / f"trigw{number % args.workers}", keys_)
                break
            except Exception as exc:
                print(f"[batch {number}] attempt {attempt + 1} error {type(exc).__name__}: {str(exc)[:200]}", flush=True)
                if "usage limit" in str(exc).lower():
                    print("usage limit reached: stopping; the rest resumes on the next run", flush=True)
                    stop.set()
                    break
                time.sleep(5)
        if output is None:
            with lock:
                totals["errors"] += 1
            return
        rows = []
        for key in keys_:
            result = output.get(key)
            mechanic = authority["mechanics"][key]
            trigger = (mechanic.get("activation") or {}).get("trigger") or ""
            if not isinstance(result, dict):
                continue
            checked, rejected = validate(result, key, mechanic.get("name") or "", trigger)
            approved = checked["confidence"] in ("high", "medium") and not checked["intent_changed"]
            # Stored rows are typed fields only, keyed by the printed source text hash
            # (OLDDATAALL5): the overlay parser reads no stored phrase, and a row whose
            # trigger carries a condition the typed fields cannot state is GM handling.
            if checked["condition"] or checked["extra_conditions"]:
                checked = {**checked, "event": "other"}
                approved = False
            rows.append({
                "schema": SCHEMA, "mechanic_id": key,
                "text_sha256": (mechanic.get("source") or {}).get("text_sha256"),
                "name": mechanic.get("name"), "aspect_id": mechanic.get("aspect_id"),
                "kind": mechanic.get("kind"), "group": groups[key],
                "event": checked["event"], "subject": checked["subject"],
                "range_ft": checked["range_ft"], "attack_filter": checked["attack_filter"],
                "mark_name": checked["mark_name"], "intent_changed": checked["intent_changed"],
                "confidence": checked["confidence"],
                "rejected": rejected, "approved": approved,
                "model": f"{args.model} via commandcode", "prompt_sha256": prompt_sha,
            })
        with lock:
            with args.out.open("a", encoding="utf-8") as sink:
                for row in rows:
                    sink.write(json.dumps(row, ensure_ascii=False) + "\n")
            totals["done"] += len(rows)
            totals["input"] += int(usage.get("inputTokens") or 0)
            totals["output"] += int(usage.get("outputTokens") or 0)
            print(f"[batch {number}/{len(batches)}] {len(rows)}/{len(keys_)} in {seconds:.0f}s | total {totals['done']} "
                  f"errors {totals['errors']} | tokens in {totals['input']} out {totals['output']}", flush=True)

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        list(pool.map(work, enumerate(batches, 1)))
    print(f"done: {totals}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
