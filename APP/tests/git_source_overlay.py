"""Git-source baseline loader for isolated replay-test child interpreters.

Used by integration replay controls to load a coherent combat/authority revision
without copying a checkout, touching saved fights, or patching engine methods.
Call before importing combat. Its import and resource overrides belong only in
the disposable child interpreter; production code never imports this helper.
"""
import importlib.abc
import importlib.util
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch


def load_git_sources(worktree: Path, revision: str) -> None:
    def git(*args):
        return subprocess.check_output(['git', '-C', str(worktree), *args], stderr=subprocess.PIPE)

    sources, resources = {}, {}
    for name in git('diff', '--name-only', revision, '--', 'APP/combat', 'APP/authority').decode().splitlines():
        try:
            content = git('show', revision + ':' + name)
        except subprocess.CalledProcessError:
            content = b''  # a plug-in added later has no baseline registrations
        if name.endswith('.py'):
            module = name.removeprefix('APP/').removesuffix('.py').replace('/', '.').removesuffix('.__init__')
            sources[module] = (name, content)
        elif content:
            resources[str(worktree / name)] = content

    class GitSource(importlib.abc.MetaPathFinder, importlib.abc.Loader):
        def find_spec(self, fullname, path=None, target=None):
            if fullname in sources:
                name, _ = sources[fullname]
                spec = importlib.util.spec_from_loader(fullname, self, origin=str(worktree / name),
                                                      is_package=name.endswith('__init__.py'))
                if name.endswith('__init__.py'):
                    spec.submodule_search_locations = [str((worktree / name).parent)]
                return spec

        def create_module(self, spec):
            return None

        def exec_module(self, module):
            name, content = sources[module.__name__]
            module.__file__ = str(worktree / name)
            exec(compile(content, module.__file__, 'exec'), module.__dict__)

    sys.meta_path.insert(0, GitSource())
    read_bytes, read_text = Path.read_bytes, Path.read_text
    patch.object(Path, 'read_bytes', lambda p: resources[str(p)] if str(p) in resources else read_bytes(p)).start()
    patch.object(Path, 'read_text', lambda p, *a, **kw: resources[str(p)].decode(kw.get('encoding') or 'utf-8')
                 if str(p) in resources else read_text(p, *a, **kw)).start()
