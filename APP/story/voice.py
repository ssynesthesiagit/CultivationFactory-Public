"""The Story read aloud. Breeze TTS 2 speaks a passage on this computer's second card, and one listens while it is still speaking.

It starts for the first passage somebody wants to hear and ends a quarter of an hour after the last one. The voices in ``voices`` belong to nobody: each was made
up from a description and then saved. What has been read once lies in the world's folder under ``voice``.
"""
from __future__ import annotations

import asyncio
from contextlib import suppress
from http.client import HTTPConnection, HTTPException
import os
from pathlib import Path
from socket import SHUT_RDWR
import subprocess
from threading import Lock, Thread, Timer
import time
from typing import AsyncIterator
from urllib.parse import urlencode
from urllib.request import urlopen

from combat.busy import busy

AT, UNIT = ("127.0.0.1", 8196), "tianxia-voice"
ENGINE, MODEL = Path.home() / ".local/opt/breeze-tts-2.cpp/build/breeze-server", Path.home() / ".local/share/breeze-tts-2/breeze-tts-2-q8_0.gguf"
CARD = 0  # as Vulkan counts them. The painter has the other one
IDLE = 900
VOICES = {"baritone": "A deep, warm man", "elder": "An old man by the fire", "lady": "A calm woman", "night": "A husky young woman"}
MP3 = ("ffmpeg", "-v", "error", "-y", "-f", "s16le", "-ar", "24000", "-ac", "1", "-i", "-", "-b:a", "160k", "-flush_packets", "1", "-f", "mp3")  # a browser takes a stream in pieces of 32 KB: with fewer bits to the second one waits longer for the first word
SECOND = 20_000  # so many bytes of it
LETTERS = 15  # that are read in a second
PAUSE = bytes(24000)  # half a second of silence

_starting, _speaking = Lock(), Lock()  # it says one thing at a time
_readings: dict[Path, "Reading"] = {}
_rest: Timer | None = None


def ready() -> bool:
    """Start the voice if it is not there yet. False if it cannot run, for example because the card is full."""
    with _starting:
        if _answers():
            return True
        started = subprocess.run(["systemd-run", "--user", "--quiet", "--collect", f"--unit={UNIT}", "--property=MemoryMax=8G", "--property=RuntimeMaxSec=4h", f"--setenv=GGML_VK_VISIBLE_DEVICES={CARD}",
                                  "--setenv=GGML_VK_DISABLE_HOST_VISIBLE_VIDMEM=1", str(ENGINE), str(MODEL), "--port", str(AT[1]), "--ws-port", "-1",
                                  "--chunk-max", "40", "--voices-dir", str(Path(__file__).with_name("voices"))], check=False)
        while started.returncode == 0 and subprocess.run(["systemctl", "--user", "--quiet", "is-active", UNIT], check=False).returncode == 0:
            if _answers():
                return True
            time.sleep(0.2)
        return False


def _answers() -> bool:
    try:
        with urlopen("http://{}:{}/health".format(*AT), timeout=1):
            return True
    except OSError:
        return False


class Reading:
    """One passage on its way into a file. It goes on for as long as somebody listens."""

    def __init__(self, path: Path, text: str, voice: str):
        path.parent.mkdir(exist_ok=True)
        self.path, self.text, self.voice, self.over = path, text, voice, False
        self.listeners: set[tuple] = set()  # the player, and which of their requests
        self.line = None  # to the voice
        self.began = 0.0
        self.part = path.with_suffix(".part")
        self.part.write_bytes(b"")

    def read(self) -> None:
        with _speaking, busy():
            if _rest:
                _rest.cancel()
            self.began = time.monotonic()
            sound = subprocess.Popen([*MP3, str(self.part)], stdin=subprocess.PIPE)
            try:
                whole = all(self._say(paragraph, sound.stdin) for paragraph in paragraphs(self.text))
            except (OSError, HTTPException):
                whole = False  # nobody listens any more, or the voice was stopped
            sound.stdin.close()
            sound.wait()
            self.part.replace(self.path) if whole else self.part.unlink()
            del _readings[self.path]
            self.over = True
            _sleep_later()

    def _say(self, paragraph: str, sound) -> bool:
        """Whether it was said to the end. One paragraph at a time: a blank line sometimes ends its speech."""
        while self.listeners:
            voice = HTTPConnection(*AT, timeout=60)
            voice.connect()
            self.line = voice.sock
            voice.request("POST", "/v1/audio/speech", urlencode({"text": paragraph, "voice_id": self.voice}), {"Content-Type": "application/x-www-form-urlencoded"})
            speech = voice.getresponse()
            if speech.status == 200:
                while piece := speech.read1(65536):
                    sound.write(piece)
                    sound.flush()
                sound.write(PAUSE)
                return True
            time.sleep(0.1)  # it is still finishing a word that nobody waits for any more
        return False

    def ahead(self, spoken: float) -> bool:
        """Whether one can listen from here to the end without a pause, with so many seconds spoken. On a busy computer the voice is hardly faster than the listener and needs a lead, but nobody waits for more than ten seconds of it."""
        if self.over or not self.began:
            return self.over
        pace = spoken / (time.monotonic() - self.began)
        return spoken > min(10, 2 + max(0, len(self.text) / LETTERS * (1 - 0.95 * pace)))

    def leave(self, *who: tuple) -> None:
        """Somebody has stopped listening. After the last one the voice is cut off, so that it is free for something else."""
        self.listeners.difference_update(who)
        if not self.listeners and self.line:
            with suppress(OSError):  # it had just finished
                self.line.shutdown(SHUT_RDWR)


def paragraphs(text: str) -> list[str]:
    return [part.strip() for part in text.replace("*", "").replace("◇", "").split("\n") if part.strip()]


def _sleep_later() -> None:
    global _rest
    _rest = Timer(IDLE, lambda: subprocess.run(["systemctl", "--user", "stop", UNIT], check=False))
    _rest.daemon = True
    _rest.start()


async def listen(player: int, path: Path, text: str, voice: str) -> AsyncIterator[bytes]:
    """The sound of a passage, as it comes. Whoever wants to hear another one has done with the last: from a phone, word of that comes late."""
    new = path not in _readings
    reading = _readings[path] = Reading(path, text, voice) if new else _readings[path]
    me = (player, object())
    reading.listeners.add(me)
    for other in list(_readings.values()):
        if other is not reading:
            other.leave(*[one for one in other.listeners if one[0] == player])
    if new:
        Thread(target=reading.read, daemon=True).start()
    try:
        with reading.part.open("rb") as sound:
            while not reading.ahead(os.fstat(sound.fileno()).st_size / SECOND):
                await asyncio.sleep(0.1)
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
