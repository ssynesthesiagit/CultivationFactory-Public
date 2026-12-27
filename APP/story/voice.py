"""The Story read aloud. Phonon speaks a passage on the processor (speaks.py; it would say "qi" as "Q"), and one listens while it is still speaking. What has been read once lies in the world's folder under ``voice``."""
from __future__ import annotations

import asyncio
from pathlib import Path
import subprocess
from threading import Thread
from typing import AsyncIterator

from combat.busy import busy

PYTHON = Path.home() / ".local/opt/phonon/venv/bin/python"
SPEAKS = (PYTHON, Path(__file__).with_name("speaks.py"))
VOICES = {"mortlake": "A raspy gravedigger", "aldric": "A wise old man", "preston": "A steady, low man", "hugh": "A soft-spoken man", "queen": "A cool, elegant woman", "godmother": "A warm old woman"}  # each a file beside the model, the first for whoever has not chosen

_readings: dict[Path, "Reading"] = {}


class Reading:
    """One passage on its way into a file. It goes on for as long as somebody listens."""

    def __init__(self, path: Path, text: str, voice: str):
        path.parent.mkdir(exist_ok=True)
        self.path, self.part, self.over = path, path.with_suffix(".part"), False
        self.part.write_bytes(b"")
        self.listeners: set[tuple] = set()  # the player, and which of their requests
        self.speaker = subprocess.Popen([*SPEAKS, voice, self.part], stdin=subprocess.PIPE)
        Thread(target=self._read, args=(text.replace("*", "").replace("◇", "").replace("qi", "chi").replace("Qi", "Chi"),), daemon=True).start()

    def _read(self, text: str) -> None:
        with busy():
            self.speaker.communicate(text.encode())
            self.part.unlink() if self.speaker.returncode else self.part.replace(self.path)
            del _readings[self.path]
            self.over = True

    def leave(self, *who: tuple) -> None:
        """Somebody has stopped listening. After the last one it stops speaking."""
        self.listeners.difference_update(who)
        if not self.listeners:
            self.speaker.kill()


async def listen(player: int, path: Path, text: str, voice: str) -> AsyncIterator[bytes]:
    """The sound of a passage, as it comes. Whoever wants to hear another one has done with the last: from a phone, word of that comes late."""
    if path not in _readings:
        _readings[path] = Reading(path, text, voice)
    reading, me = _readings[path], (player, object())
    reading.listeners.add(me)
    for other in list(_readings.values()):
        if other is not reading:
            other.leave(*[one for one in other.listeners if one[0] == player])
    try:
        with reading.part.open("rb") as sound:
            while True:
                over = reading.over
                if piece := sound.read(65536):
                    yield piece
                elif over:
                    return
                else:
                    await asyncio.sleep(0.1)
    finally:
        reading.leave(me)
