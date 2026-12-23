"""Work that a restart of the game would cut off: a character being designed, a picture being painted."""
from contextlib import contextmanager
from typing import Iterator

_running: list[None] = []


@contextmanager
def busy() -> Iterator[None]:
    _running.append(None)
    try:
        yield
    finally:
        _running.pop()


def rows() -> list[dict]:
    """The one line that keeps an update waiting, in the same words as a fight that is being played."""
    return [{"match_id": None, "seconds_since_change": 0, "finished": False}] if _running else []
