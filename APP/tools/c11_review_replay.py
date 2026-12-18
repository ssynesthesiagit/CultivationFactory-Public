"""Opt-in offline C11 evidence runner; loads historical combat Python from Git.

Stock runtime fixtures and policies are unchanged between a9d0770f and C11.
Historical imports use an in-memory archive, not another checkout. No browser,
service, live store or engine monkey-patch is involved. Emits deterministic
complete captures on stdout; the comparison parent checks actual bytes.

Usage: python tools/c11_review_replay.py --compare
       python tools/c11_review_replay.py --revision 6536cafb --pytest <test paths>
"""
import argparse
import importlib.abc
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import sys
import tarfile

ROOT = Path(__file__).resolve().parents[1]


class GitModules(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    def __init__(self, revision):
        archive = subprocess.check_output(["git", "archive", revision, "APP/combat"], cwd=ROOT.parent)
        with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
            self.sources = {m.name: tar.extractfile(m).read() for m in tar.getmembers() if m.isfile() and m.name.endswith(".py")}

    def find_spec(self, fullname, path=None, target=None):
        if fullname != "combat" and not fullname.startswith("combat."):
            return None
        stem = "APP/" + fullname.replace(".", "/")
        package = stem + "/__init__.py"
        key = package if package in self.sources else stem + ".py"
        if key not in self.sources:
            raise ModuleNotFoundError(fullname)
        spec = importlib.util.spec_from_loader(fullname, self, origin=str(ROOT.parent / key), is_package=key == package)
        spec.loader_state = key
        if key == package:
            spec.submodule_search_locations = [str(ROOT.parent / stem)]
            if fullname == "combat.ext":
                # pkgutil scans this virtual path through GitExtPath; new C11
                # modules on disk must not register in the historical run.
                spec.submodule_search_locations = ["c11-git-ext"]
        return spec

    def create_module(self, spec):
        return None

    def exec_module(self, module):
        module.__file__ = module.__spec__.origin
        exec(compile(self.sources[module.__spec__.loader_state], module.__file__, "exec"), module.__dict__)


class GitExtPath:
    def __init__(self, modules):
        self.modules = modules

    def iter_modules(self, prefix=""):
        for key in sorted(self.modules.sources):
            if key.startswith("APP/combat/ext/") and key.count("/") == 3 and not key.endswith("/__init__.py"):
                yield prefix + Path(key).stem, False


def install_revision(revision):
    modules = GitModules(revision)
    sys.meta_path.insert(0, modules)
    def virtual_path(path):
        if path != "c11-git-ext":
            raise ImportError
        return GitExtPath(modules)
    sys.path_hooks.insert(0, virtual_path)


def capture(seed):
    from combat.gate4_engine import Gate4ControllerEngine
    from combat.gate4_controller import LocalDeterministicController
    from combat.gate4_context import build_decision_context, build_reaction_context
    from combat.gate4_policy import PolicyLibrary

    engine = Gate4ControllerEngine(ROOT, match_seed=seed, maximum_rounds=8)
    controller, policies = LocalDeterministicController(), PolicyLibrary(ROOT)
    decisions = []
    def reaction(request):
        policy, _ = policies.for_actor(str(request["reactor_id"]))
        choice = controller.choose_reaction(build_reaction_context(engine, policy, request))
        record = choice.record.model_dump(mode="json", by_alias=True)
        decisions.append(record)
        return choice.decision, record
    engine.set_reaction_provider(reaction)
    for _ in range(1500):
        if engine.state.terminal_result is not None:
            break
        policy, _ = policies.for_actor(engine.state.current_actor_id)
        choice = controller.choose_primary_action(build_decision_context(engine, policy, for_ai=True))
        decisions.append(choice.record.model_dump(mode="json", by_alias=True))
        engine.execute_intent(choice.intent)
    assert engine.state.terminal_result is not None, "bounded AI fight did not terminate"
    return {"seed": seed, "state": engine.state.model_dump(mode="json"),
            "events": [e.model_dump(mode="json") for e in engine.events],
            "rolls": [r.model_dump(mode="json") for r in engine.rolls], "decisions": decisions}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--revision")
    parser.add_argument("--compare", action="store_true")
    parser.add_argument("--pytest", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    sys.path.insert(0, str(ROOT))
    if args.revision:
        install_revision(args.revision)
    if args.pytest is not None:
        import pytest
        return pytest.main(args.pytest)
    if args.compare:
        import hashlib
        captures = {}
        for revision in ("a9d0770f", "6536cafb", "WORKTREE"):
            command = [sys.executable, str(Path(__file__).resolve())]
            if revision != "WORKTREE":
                command += ["--revision", revision]
            captures[revision] = subprocess.check_output(command, cwd=ROOT)
        original = captures["a9d0770f"]
        for revision, data in captures.items():
            assert data == original, f"unaffected AI capture changed at {revision}"
        summaries = []
        for row in json.loads(original):
            encoded = json.dumps(row, sort_keys=True, separators=(",", ":")).encode()
            summaries.append({"seed": row["seed"], "sha256": hashlib.sha256(encoded).hexdigest(),
                              "bytes": len(encoded), "events": len(row["events"]), "rolls": len(row["rolls"]),
                              "decisions": len(row["decisions"]), "terminal": row["state"]["terminal_result"]})
        print(json.dumps({"status": "BYTE_IDENTICAL", "revisions": list(captures), "captures": summaries,
                          "combined_sha256": hashlib.sha256(original).hexdigest()}, indent=2))
        return 0
    print(json.dumps([capture(seed) for seed in ("C11-UNAFFECTED-A", "C11-UNAFFECTED-B", "C11-UNAFFECTED-C")],
                     sort_keys=True, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
