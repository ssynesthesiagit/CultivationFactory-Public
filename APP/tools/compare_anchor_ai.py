"""Compare existing seeded AI fixtures with Git-selected source and data.

Usage: python tools/compare_anchor_ai.py <git-ref|workspace> <capture.json>
       python tools/compare_anchor_ai.py <git-ref> --regression

No checkout, live data, browser, or engine replacement is used. The import
loader and source-file reader select immutable Git blobs before combat is
imported. Captures preserve every accepted action, event, roll and final
state field; only JSON key ordering/whitespace is canonicalized.
Adapted from the existing C4 native-AI comparison harness.
"""
import builtins
import gzip
import importlib.abc
import importlib.util
import io
import json
import os
from pathlib import Path
import pkgutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parent
ref, output = sys.argv[1:]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT))

if ref != "workspace":
    tree = subprocess.check_output(["git", "-C", str(REPO), "ls-tree", "-rz", ref, "APP"])
    entries = {}
    for row in tree.split(b"\0"):
        if row:
            meta, path = row.split(b"\t", 1)
            entries[path.decode()] = meta.split()[2].decode()
    cache = {}

    def relative(path):
        try:
            return Path(os.fspath(path)).absolute().relative_to(REPO).as_posix()
        except (TypeError, ValueError):
            return None

    def blob(path):
        if path not in entries:
            raise FileNotFoundError(path)
        if path not in cache:
            cache[path] = subprocess.check_output(["git", "-C", str(REPO), "cat-file", "blob", entries[path]])
        return cache[path]

    real_open = builtins.open

    def source_open(path, mode="r", buffering=-1, encoding=None, errors=None, newline=None, closefd=True, opener=None):
        key = relative(path)
        if key and key.startswith("APP/") and "r" in mode and "+" not in mode and key in entries:
            raw = io.BytesIO(blob(key))
            return raw if "b" in mode else io.TextIOWrapper(raw, encoding=encoding or "utf-8", errors=errors, newline=newline)
        return real_open(path, mode, buffering, encoding, errors, newline, closefd, opener)

    builtins.open = io.open = source_open
    real_glob = Path.glob
    Path.glob = lambda self, pattern: (p for p in real_glob(self, pattern)
        if not (relative(p) or "").startswith("APP/") or relative(p) in entries)

    class GitLoader(importlib.abc.MetaPathFinder, importlib.abc.Loader):
        def find_spec(self, fullname, path=None, target=None):
            stem = "APP/" + fullname.replace(".", "/")
            for key, package in ((stem + "/__init__.py", True), (stem + ".py", False)):
                if key in entries:
                    spec = importlib.util.spec_from_loader(fullname, self, origin=str(REPO / key), is_package=package)
                    spec.has_location = True
                    if package:
                        spec.submodule_search_locations = [str(REPO / stem)]
                    return spec
            return None

        def create_module(self, spec):
            return None

        def exec_module(self, module):
            exec(compile(blob(relative(module.__file__)), module.__file__, "exec"), module.__dict__)

    sys.meta_path.insert(0, GitLoader())
    real_iter = pkgutil.iter_modules

    def git_modules(path=None, prefix=""):
        if path and len(path) == 1 and relative(path[0]) == "APP/combat/ext":
            for key in sorted(entries):
                if key.startswith("APP/combat/ext/") and key.count("/") == 3 and key.endswith(".py") and not key.endswith("__init__.py"):
                    yield pkgutil.ModuleInfo(None, prefix + Path(key).stem, False)
        else:
            yield from real_iter(path, prefix)

    pkgutil.iter_modules = git_modules

if output == "--regression":
    import pytest
    raise SystemExit(pytest.main(["-q", "-p", "no:cacheprovider", "--basetemp=/var/tmp/anchor1f-pytest",
        "tests/test_anchor_range_reference.py", "-k", "at_table or self_range"]))

from combat.gate4_engine import Gate4ControllerEngine
from combat.gate4_context import build_decision_context, build_reaction_context
from combat.gate4_controller import LocalDeterministicController
from combat.gate4_policy import PolicyLibrary
from combat.factory_compiler import compile_character
from combat.gate2_runtime_content import AN
from tests.generic_reactions_support import AUTHORITY, REACTOR, REACTOR_SHEET

results = {}
for seed in ("GATE4-TEST", "GATE4-AN-1", "GATE4-LEE", "GENERIC-AI"):
    setup = {}
    if seed == "GENERIC-AI":
        bundle = compile_character(REACTOR_SHEET, actor_id=REACTOR, typed_authority=AUTHORITY)
        setup = {"typed_bundles": (bundle,), "roster_setup": {
            "primary_actor_ids": [REACTOR, AN], "team_by_actor": {REACTOR: "team:a", AN: "team:b"},
            "starting_positions": {REACTOR: {"x": 3, "y": 6}, AN: {"x": 4, "y": 6}}}}
    engine = Gate4ControllerEngine(ROOT, match_seed=seed, maximum_rounds=3, **setup)
    controller, policies = LocalDeterministicController(), PolicyLibrary(ROOT)

    def react(request):
        policy, _ = policies.for_actor(request["reactor_id"])
        choice = controller.choose_reaction(build_reaction_context(engine, policy, request))
        return choice.decision, choice.record.model_dump(mode="json")

    engine.set_reaction_provider(react)
    actions = []
    for _ in range(150):
        if engine.state.terminal_result:
            break
        policy, _ = policies.for_actor(engine.state.current_actor_id)
        choice = controller.choose_primary_action(build_decision_context(engine, policy, for_ai=True))
        actions.append(choice.intent.model_dump(mode="json"))
        engine.execute_intent(choice.intent)
    assert engine.state.terminal_result, "bounded fight did not complete"
    results[seed] = {"actions": actions, "events": [x.model_dump(mode="json") for x in engine.events],
        "rolls": [x.model_dump(mode="json") for x in engine.rolls], "state": engine.state.model_dump(mode="json")}

capture = (json.dumps(results, sort_keys=True, separators=(",", ":")) + "\n").encode()
Path(output).write_bytes(gzip.compress(capture, mtime=0) if output.endswith(".gz") else capture)
if ref != "workspace":
    modules = {name: module for name, module in sys.modules.items() if name == "combat" or name.startswith("combat.")}
    assert all(isinstance(module.__spec__.loader, GitLoader) for module in modules.values())
    Path(output + ".provenance.json").write_text(json.dumps({
        "commit": subprocess.check_output(["git", "-C", str(REPO), "rev-parse", ref], text=True).strip(),
        "loaded_combat_modules": sorted(modules), "git_blobs_read": {key: entries[key] for key in sorted(cache)},
    }, sort_keys=True, indent=2) + "\n")
print(json.dumps({seed: {"actions": len(row["actions"]), "events": len(row["events"]), "rolls": len(row["rolls"]),
    "reactions": sum(e["event_type"] == "REACTION_RESOLVED" for e in row["events"])}
    for seed, row in results.items()}, sort_keys=True))
