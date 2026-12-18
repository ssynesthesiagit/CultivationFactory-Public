"""Build a retained revision's files from Git without writing into .git.

Used by the replay capture harnesses (``tests.sol150_replay_capture``) that need
a complete base tree, including data files opened relative to module files.
A registered worktree needs a writable .git, which the heavyq test sandbox does
not allow, so the tree is extracted with ``git archive`` (a read-only Git read).
"""
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile


def extract_revision(revision, repository, tree):
    """Write one retained revision's tracked files into ``tree``, only reading .git.

    Uses ``git archive``, which needs no index, ref or worktree registration, so a
    read-only .git is enough. An existing tree is replaced first, so repeated
    calls in one temporary directory always start from the same content.
    """
    tree = Path(tree)
    if tree.exists():
        shutil.rmtree(tree)
    tree.mkdir(parents=True)
    archive = subprocess.Popen(['git', 'archive', '--format=tar', revision], cwd=repository,
                               stdout=subprocess.PIPE, stderr=sys.stderr)
    failure = None
    try:
        with tarfile.open(fileobj=archive.stdout, mode='r|') as snapshot:
            try:
                snapshot.extractall(tree, filter='fully_trusted')  # this repo's own archive
            except TypeError:  # Python before 3.12 has no extraction filters
                snapshot.extractall(tree)
    except Exception as error:  # git failed, or the stream stopped early
        failure = error
    finally:
        archive.stdout.close()
        returncode = archive.wait()
    if returncode:
        raise subprocess.CalledProcessError(returncode, archive.args)
    if failure is not None:
        raise failure
