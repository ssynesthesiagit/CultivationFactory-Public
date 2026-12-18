"""Exercise the stock replay importer with a synthetic Git tree and no project history."""
import os
import subprocess
import sys
from textwrap import dedent

from tests.wall_height_stock_capture import APP as SOURCE_APP


def test_revision_sources_imports_namespace_from_git_tree(tmp_path):
    repo = tmp_path / 'repo'
    app = repo / 'APP'
    package = app / 'catalog_authority'
    package.mkdir(parents=True)
    (app / 'combat').mkdir()
    probe = package / 'tree_probe.py'
    probe.write_text('VALUE = "from Git"\n', encoding='utf-8')

    env = {key: value for key, value in os.environ.items() if not key.startswith('GIT_')}
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM='1')

    def git(*args):
        return subprocess.check_output(['git', *args], cwd=repo, env=env, text=True, timeout=30).strip()

    git('init', '-q')
    git('add', 'APP')
    revision = git('write-tree')
    probe.write_text('VALUE = "from checkout"\n', encoding='utf-8')
    # A checkout-only module shares a prefix with the tracked one.
    (package / 'tree.py').write_text('VALUE = "not tracked"\n', encoding='utf-8')

    script = dedent("""
        import sys
        from pathlib import Path

        source_app, fixture_app, revision, scratch = sys.argv[1:]
        sys.path.insert(0, source_app)
        from tests import wall_height_stock_capture as capture

        capture.APP = Path(fixture_app)
        capture.revision_sources(revision, Path(scratch))

        from catalog_authority import tree_probe
        assert tree_probe.VALUE == 'from Git', tree_probe.VALUE
        try:
            import catalog_authority.tree
        except ModuleNotFoundError as exc:
            assert str(exc) == f'catalog_authority.tree is absent from Git tree {revision}', exc
        else:
            raise AssertionError('the importer loaded a checkout-only module')
    """)
    result = subprocess.run(
        [sys.executable, '-I', '-B', '-c', script, str(SOURCE_APP),
         str(app), revision, str(tmp_path / 'scratch')],
        cwd=tmp_path, env=env, capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 0, result.stderr
