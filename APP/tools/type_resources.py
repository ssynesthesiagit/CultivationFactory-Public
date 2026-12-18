'Name the resources each Aspect, Foundation, Path and Subpath uses.\n\nCombat tracked only Qi, Resonance, Stamina, Martial Focus and each Foundation\'s own pool; Devoured Essence,\nCharges, Merit Dice, Waning Marks and the rest were rules text. This pass reads, per owner, the printed text\naround every capitalised thing its abilities gain, spend or place, and asks the model which are real\nresources -- a "pool" the character holds or a "mark" placed on a creature -- with the printed maximum,\nstarting amount, per-creature limit and duration. Every definition must quote the text that states it.\nThe authority builder records them (tools/build_typed_mechanics_authority.py); the combat compiler turns\neach pool a character uses into a combat resource and each mark into mark tracking.\n\nRuns through the owner\'s Command Code login (only DeepSeek V4.1 Flash):\n\n    HOME=$HOME/.local/state/commandcode-github PATH=$HOME/.local/bin:$PATH \\\n        python tools/type_resources.py --batch 5 --workers 5\n'

from __future__ import annotations

import argparse
import collections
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

def _call(model: str, prompt: str, timeout: int, workdir: Path, keys: list[str]) -> tuple[dict, float, dict]:
    """One headless Command Code call; the answer is the JSON object keyed by the requested ids."""
    import subprocess

    workdir.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    completed = subprocess.run(
        ["commandcode", "-p", prompt, "-m", model, "--max-turns", "2", "--no-session", "--skip-onboarding",
         "--no-auto-update", "--output-format", "json"],
        cwd=workdir, capture_output=True, text=True, timeout=timeout,
    )
    result = next((json.loads(line) for line in reversed(completed.stdout.splitlines())
                   if line.startswith('{"type":"result"')), None)
    text = (result or {}).get("finalText") or ""
    if completed.returncode not in (0, 8) or not result or "{" not in text:
        raise RuntimeError(f"commandcode exit {completed.returncode}: {(completed.stderr or '')[-300:]}")
    decoder, best, wanted = json.JSONDecoder(), None, set(keys)
    for index, char in enumerate(text):
        if char != "{":
            continue
        try:
            value, _end = decoder.raw_decode(text[index:])
        except ValueError:
            continue
        if isinstance(value, dict) and wanted & set(value):
            if best is None or len(wanted & set(value)) > len(wanted & set(best)):
                best = value
    if best is None:
        raise ValueError("no JSON object keyed by the requested ids")
    return best, time.monotonic() - started, result.get("usage") or {}


AUTHORITY = APP / "authority/Tianxia_Typed_Mechanics_Authority_R1.json"
OUT = APP / "authority/typed_mechanics/resource_definitions.jsonl"
SCHEMA = "TianxiaFoundry.ResourceDefinitionProposal.v1"
COMMANDCODE_MODEL = "deepseek/deepseek-v4.1-flash"  # the only model to run through Command Code (owner 2026-09-26)
# Tracked already, or ordinary game terms rather than an owner's own resource.
NOT_RESOURCES = {
    "Qi", "CP", "Stamina", "Resonance", "Martial Focus", "Cultivation Point", "Cultivation Points", "Hit Point", "Hit Points", "HP",
    "Temporary Hit Points", "Temporary HP", "Hit Die", "Hit Dice", "Bonus Action", "Action", "Reaction", "Advantage", "Disadvantage",
    "Fly Speed", "Swim Speed", "Burrow Speed", "Climb Speed", "Speed", "Proficiency Bonus", "Exhaustion", "Inspiration", "Resistance",
}
_CAP = r"[A-Z][\w'’-]*"
_MENTION = re.compile(
    rf"\b(?:[Gg]ains?|[Ss]pends?|[Ee]xpends?|[Cc]onsumes?|[Pp]laces?|[Aa]ppl(?:y|ies)|[Rr]emoves?|[Ll]oses?|[Rr]egains?|[Ss]tores?|"
    rf"[Bb]ears?|[Hh]olds?)[ \t]+(?:\d+|one|two|three|a|an|up to (?:your |\w+ )?\w+|your|its|that|the)[ \t]+((?:{_CAP}[ \t]?){{1,3}})")
VALUES = ("pb", "cl", "key_ability_modifier", "half_pb", "pb+key_ability_modifier", "none")

PROMPT = """Return ONLY one JSON object, no prose, no code fences. Its keys are the OWNER IDS below. Each value:
{"resources": [ ... ]}

Each owner is an Aspect, Foundation, Path or Subpath of a tabletop RPG. Its excerpts show named things its
abilities gain, spend or place. List only the ones that are real tracked resources:
- "pool": a counter the character holds and spends (e.g. "You can hold up to your Proficiency Bonus Charges").
- "mark": a tag placed on a creature or object that a later ability reads or spends (e.g. "the target gains a
  Faultline Mark").
NOT resources: conditions (Frightened, Grappled, Prone...), speeds, movement modes, damage types, dice rolled
once, talents or abilities named in passing, and anything the excerpts only mention without gaining,
spending or placing it. Leave "resources" empty when there are none.

Every resource object has ALL of these fields:
"name": singular, exactly as printed (e.g. "Waning Mark", "Devoured Essence", "Charge").
"kind": "pool" or "mark".
"max": the most the character can hold (pool) or maintain at once (mark): one of pb | cl | key_ability_modifier |
  half_pb | pb+key_ability_modifier | a whole number | none (none = no printed limit).
"start": what the character has when a fight starts: 0 unless the text says otherwise, or "max", or a number,
  or pb+key_ability_modifier when the text says the fight starts with that sum.
"per_creature": marks only -- how many of your marks one creature can bear at once (a number), else null.
"duration": marks: until_end_of_your_next_turn | until_start_of_your_next_turn | one_minute | until_spent |
  until_removed | other. Pools: persistent | until_end_of_combat | other.
"evidence": the exact phrase from the excerpts that defines it or states its limit, copied word for word.

EXAMPLE (a DIFFERENT owner; never copy its names or values)
OWNER ID: EX
OWNER: Aspect: Frost Lotus
EXCERPTS:
You can maintain a number of Petal Marks equal to your Proficiency Bonus. A creature can bear only one Petal
Mark from you. A Petal Mark lasts until the end of your next turn. ... You gain 1 Chill when you hit ...
You can hold up to 3 Chill.
VALUE: {{"resources":[{{"name":"Petal Mark","kind":"mark","max":"pb","start":0,"per_creature":1,
"duration":"until_end_of_your_next_turn","evidence":"You can maintain a number of Petal Marks equal to your Proficiency Bonus"}},
{{"name":"Chill","kind":"pool","max":3,"start":0,"per_creature":null,"duration":"persistent","evidence":"You can hold up to 3 Chill"}}]}}

{owners}
"""


def _owner(mechanic: dict, aspect_names: dict) -> str:
    if mechanic.get("aspect_id"):
        return "Aspect: " + str(aspect_names.get(mechanic["aspect_id"]) or mechanic["aspect_id"])
    for key, label in (("foundation_id", "Foundation"), ("subpath_id", "Subpath"), ("path_id", "Path")):
        if mechanic.get(key):
            return f"{label}: {mechanic[key]}"
    return ""


def _flat(text: str) -> str:
    return " ".join(str(text or "").replace("`", "").replace("’", "'").split())


def owner_groups(authority: dict, texts: dict[str, str]) -> dict[str, dict]:
    """owner -> {"candidates": [names], "excerpts": text}: the base rules plus up to three sentences per name."""
    mechanics, aspect_names = authority["mechanics"], authority.get("aspect_names") or {}
    names: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    by_owner: dict[str, list[str]] = collections.defaultdict(list)
    for key, text in texts.items():
        owner = _owner(mechanics.get(key) or {}, aspect_names)
        if not owner:
            continue
        by_owner[owner].append(key)
        for match in _MENTION.finditer(text):
            name = re.sub(r"(?<=[a-z])s$", "", match.group(1).strip())
            if name in NOT_RESOURCES or name.split()[0] in NOT_RESOURCES or len(name) < 3:
                continue
            names[owner][name] += 1
    groups = {}
    for owner, counter in names.items():
        keys = by_owner[owner]
        base = [texts[key] for key in keys if (mechanics[key].get("name") or "").upper() in ("BASE ASPECT ABILITIES",)]
        sentences: list[str] = []
        for name in counter:
            found = 0
            for key in keys:
                for sentence in re.split(r"(?<=[.!?])\s+|\n", texts[key]):
                    if re.search(rf"\b{re.escape(name)}", sentence) and sentence.strip() not in sentences:
                        sentences.append(sentence.strip())
                        found += 1
                        if found >= 3:
                            break
                if found >= 3:
                    break
        # The sentences that name each candidate first, so a long base rules text cannot crowd them out (Yang's
        # Kindled and Overkindled Marks were missed); then the base rules.
        excerpts = "\n".join(sentences)[:5000] + ("\n...\n" + "\n".join(base)[:3000] if base else "")
        groups[owner] = {"candidates": sorted(counter), "excerpts": excerpts}
    return groups


def _clean(rows: object, excerpts: str) -> tuple[list[dict], list[dict]]:
    accepted, rejected = [], []
    source = _flat(excerpts).lower()
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        name = _flat(row.get("name"))
        evidence = _flat(row.get("evidence")).lower()
        problem = ("no name" if not name else "name not in text" if name.lower() not in source
                   else "kind" if row.get("kind") not in ("pool", "mark")
                   else "evidence not in text" if not evidence or evidence not in source else None)
        maximum = row.get("max")
        if not problem and not (isinstance(maximum, int) or maximum in VALUES):
            problem = "max"
        if problem:
            rejected.append({**row, "rejected": problem})
            continue
        accepted.append({**{key: row.get(key) for key in ("kind", "max", "start", "per_creature", "duration", "evidence")}, "name": name})
    return accepted, rejected


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default=COMMANDCODE_MODEL)
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--batch", type=int, default=5)
    parser.add_argument("--workers", type=int, default=5)
    parser.add_argument("--timeout", type=int, default=600)
    parser.add_argument("--dry-run", action="store_true", help="list the owners and candidates; call nothing")
    parser.add_argument("--owners", nargs="*", default=[], help="retype only owners whose name contains one of these")
    args = parser.parse_args()
    if args.model != COMMANDCODE_MODEL:
        parser.error(f"Command Code runs use only {COMMANDCODE_MODEL} (owner rule); got {args.model}")

    from typed_mechanics_helpers import source_texts

    authority = json.loads(AUTHORITY.read_text(encoding="utf-8"))
    groups = owner_groups(authority, source_texts())
    done: set[tuple[str, str]] = set()
    if args.out.exists():
        for line in args.out.read_text(encoding="utf-8").splitlines():
            if line.strip():
                row = json.loads(line)
                done.add((row["owner"], row["excerpts_sha256"]))
    sha = {owner: hashlib.sha256(group["excerpts"].encode("utf-8")).hexdigest() for owner, group in groups.items()}
    queue = [owner for owner in sorted(groups) if (owner, sha[owner]) not in done]
    if args.owners:
        queue = [owner for owner in sorted(groups) if any(part in owner for part in args.owners)]
    queue = queue[:args.limit] if args.limit else queue
    print(f"{len(groups)} owners with candidates, {len(queue)} to type", flush=True)
    if args.dry_run:
        for owner in queue:
            print(f"  {owner}: {groups[owner]['candidates']}")
        return 0
    prompt_sha = hashlib.sha256(PROMPT.encode()).hexdigest()
    lock, stop = threading.Lock(), threading.Event()
    batches = [queue[i:i + args.batch] for i in range(0, len(queue), args.batch)]
    totals = {"done": 0, "resources": 0, "input": 0, "output": 0, "errors": 0}

    def work(numbered):
        number, owners = numbered
        if stop.is_set():
            return
        ids = {f"O{index}": owner for index, owner in enumerate(owners, 1)}
        blocks = [f"OWNER ID: {oid}\nOWNER: {owner}\nCANDIDATES: {', '.join(groups[owner]['candidates'])}\nEXCERPTS:\n{groups[owner]['excerpts']}"
                  for oid, owner in ids.items()]
        prompt = PROMPT.replace("{owners}", "\n\n".join(blocks))
        output = None
        for attempt in range(2):
            try:
                output, seconds, usage = _call(args.model, prompt, args.timeout,
                                               Path("/var/tmp/cf-commandcode-work") / f"resw{number % args.workers}", list(ids))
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
        for oid, owner in ids.items():
            value = output.get(oid)
            if not isinstance(value, dict):
                continue
            accepted, rejected = _clean(value.get("resources"), groups[owner]["excerpts"])
            rows.append({"schema": SCHEMA, "owner": owner, "excerpts_sha256": sha[owner], "model": f"{args.model} via commandcode",
                         "prompt_sha256": prompt_sha, "resources": accepted, "rejected": rejected})
        with lock:
            with args.out.open("a", encoding="utf-8") as sink:
                for row in rows:
                    sink.write(json.dumps(row, ensure_ascii=False) + "\n")
            totals["done"] += len(rows)
            totals["resources"] += sum(len(row["resources"]) for row in rows)
            totals["input"] += int(usage.get("inputTokens") or 0)
            totals["output"] += int(usage.get("outputTokens") or 0)
            print(f"[batch {number}/{len(batches)}] {len(rows)}/{len(owners)} in {seconds:.0f}s | total {totals['done']} "
                  f"resources {totals['resources']} errors {totals['errors']} | tokens in {totals['input']} out {totals['output']}", flush=True)

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        list(pool.map(work, enumerate(batches, 1)))
    print(f"done: {totals}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
