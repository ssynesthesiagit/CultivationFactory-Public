"""OpenAI's models as game masters, on somebody's own ChatGPT plan, through the official Codex program.

``codex app-server`` stays open for as long as the game does and answers several questions at once. It has a sign-in of its own, in
``story/codex`` in the data folder (a second account in ``story/codex-2``), so that nothing of the player's own Codex, no instructions and no tools, gets into the story.
Signing in is done once: ``mkdir -p <that folder> && CODEX_HOME=<that folder> codex login``.
"""
from __future__ import annotations

from itertools import count
import json
import os
from pathlib import Path
from queue import Empty, SimpleQueue
import subprocess
from threading import Lock, Thread

OFF = ("apps", "browser_use", "browser_use_external", "computer_use", "goals", "hooks", "image_generation", "memories", "plugins", "shell_tool", "sleep_tool", "tool_suggest", "unbounded_connection_retries",
       "unified_exec", "view_image", "workspace_dependencies")
WORDS = {"web_search": "disabled", "agents.enabled": False, "include_environment_context": False, "include_permissions_instructions": False, "include_apps_instructions": False,
         "include_collaboration_mode_instructions": False, "skills.include_instructions": False, "tools.experimental_request_user_input.enabled": False} | {f"features.{tool}": False for tool in OFF}  # it only writes
PATIENCE = 60  # seconds without a word
PLAIN = str.maketrans("“”‘’", "\"\"''", "*")  # it typesets what it writes, and the story is plain text

_programs: dict[Path, _Program] = {}
_opening = Lock()


class _Program:
    def __init__(self, home: Path) -> None:
        self.runs = subprocess.Popen(["codex", "app-server"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, cwd=home, env={**os.environ, "CODEX_HOME": str(home)}, text=True)
        self.numbers, self.heard, self.writing = count(), {}, Lock()
        Thread(target=self._listen, daemon=True).start()
        self.call(SimpleQueue(), "initialize", clientInfo={"name": "story", "title": "The Story", "version": "1.0"}, capabilities={"experimentalApi": True})
        self.say(method="initialized")

    def _listen(self) -> None:
        """Everything it says goes to whoever asked: an answer by its number, and the rest by its thread."""
        for line in self.runs.stdout:
            said = json.loads(line)
            if asker := self.heard.get(said["params"].get("threadId") if "method" in said else said["id"]):
                asker.put(said)

    def say(self, **what) -> None:
        with self.writing:
            self.runs.stdin.write(json.dumps(what) + "\n")
            self.runs.stdin.flush()

    def call(self, asker: SimpleQueue, method: str, **params) -> dict:
        number = next(self.numbers)
        self.heard[number] = asker
        self.say(id=number, method=method, params=params)
        while (said := _next(asker)).get("id") != number:
            pass
        del self.heard[number]
        if "error" in said:
            raise OSError(said["error"]["message"])
        return said["result"]


def _next(asker: SimpleQueue) -> dict:
    try:
        return asker.get(timeout=PATIENCE)
    except Empty:
        raise TimeoutError from None


def _program(home: Path) -> _Program:
    with _opening:
        if home not in _programs or _programs[home].runs.poll() is not None:
            _programs[home] = _Program(home)
        return _programs[home]


def ask(home: Path, model: str, effort: str, system: str, talk: list[str], on_text) -> str:
    """The answer to ``talk``, as ``models.ask`` gives it."""
    program, asker, text = _program(home), SimpleQueue(), ""
    thread = program.call(asker, "thread/start", model=model, ephemeral=True, baseInstructions=system, developerInstructions="", sandbox="read-only", approvalPolicy="never", config=WORDS)["thread"]["id"]
    program.heard[thread] = asker
    try:
        if talk[1:]:
            program.call(asker, "thread/inject_items", threadId=thread, items=[
                {"type": "message", "role": ("user", "assistant")[turn % 2], "content": [{"type": ("input_text", "output_text")[turn % 2], "text": said}]} for turn, said in enumerate(talk[:-1])])
        turn = program.call(asker, "turn/start", threadId=thread, input=[{"type": "text", "text": talk[-1], "text_elements": []}], effort=effort, summary="none")["turn"]["id"]
        while (said := _next(asker)).get("method") != "turn/completed":
            if said.get("method") == "item/agentMessage/delta":
                text += said["params"]["delta"].translate(PLAIN)
                if on_text(text):
                    program.say(id=next(program.numbers), method="turn/interrupt", params={"threadId": thread, "turnId": turn})
                    return text
    finally:
        del program.heard[thread]
    if problem := said["params"]["turn"]["error"]:
        raise OSError(problem["message"])
    return text
