"""The game masters a world can choose from.

The list can be changed in ``story/models.json`` in the data folder. A row has ``url`` (an OpenAI-style server, which is a
local one if it needs no ``key``, a file in that folder; it is sent the ``options``, and the ``prose`` ones with every passage), ``chatgpt`` (a model of a ChatGPT plan, whose sign-in is the ``key``,
with the ``effort`` it thinks with) or ``argv`` (an official command-line login, run unmodified on this computer).
"""
from __future__ import annotations

import json
from pathlib import Path
import shutil
from urllib.request import Request, urlopen
from uuid import uuid4

from . import chatgpt

# Some models copy old text out of a long prompt. This makes ten words in a row that were already there less and less likely.
FRESH = {"dry_multiplier": 0.8, "dry_allowed_length": 10, "dry_penalty_last_n": 16384}
QWEN = {"chat_template_kwargs": {"enable_thinking": False}, **FRESH,
        "logit_bias": [[" user", False], [248069, False]]}  # with this word, or the mark that ends its thinking, it now and then begins to think aloud in the middle of a passage

DEFAULTS = [
    {"id": "qwen4-tabik", "name": "Qwen 4", "about": "Local, on Tabik", "url": "http://127.0.0.1:11449/v1", "model": "qwen4-35b-a3b",
     "options": QWEN},
    {"id": "qwen4-swarmlord", "name": "Qwen 4", "about": "Local, on Swarmlord", "url": "http://127.0.0.1:8187/v1", "model": "qwen4-35b-a3b",
     "options": QWEN},
    {"id": "glimmer", "name": "Muse Glimmer", "about": "Local, on Swarmlord. While it runs, there are no new pictures", "url": "http://127.0.0.1:8193/v1", "model": "muse-glimmer-1.5-30b",
     "prose": FRESH},  # in what it writes down, it would misspell names and turn facts around to say them differently
    {"id": "sundance", "name": "Sundance", "about": "Local, on Tabik, made for role-playing", "url": "http://127.0.0.1:8197/v1", "model": "sundance-26b-dpo"},
    {"id": "deepseek-friends", "name": "DeepSeek", "about": "Your Command Code plan, for playing with friends", "url": "https://api.commandcode.ai/provider/v1", "model": "deepseek/deepseek-v4.1-flash-fast",
     "key": "commandcode.key", "headers": {"CommandCode-Session-Id": str(uuid4())}, "options": {"reasoning_effort": "off"}},
    {"id": "deepseek", "name": "DeepSeek", "about": "Your own OpenCode plan, for playing alone", "url": "https://opencode.ai/inference/go/openai/v1", "model": "deepseek-v4.1-flash-fast",
     "key": "opencode.key", "headers": {"x-opencode-session": "story"}, "options": {"thinking": {"type": "disabled"}}},
    {"id": "claude", "name": "Claude", "about": "Your own account, for playing alone", "account": "claude"},
    *({"id": name.lower(), "name": name, "about": "Your own ChatGPT plan, for playing alone" + more, "chatgpt": model, "key": "codex/auth.json"} for name, model, more in (
        ("Luna", "gpt-6-luna", ""), ("Terra", "gpt-6.1-terra", ". Uses up more of it than Luna"), ("Astra", "gpt-6.3-astra", ". The best writer and the slowest, and it uses up the most"))),
    {"id": "astra-other", "name": "Astra (other account)", "about": "Your other ChatGPT plan, for playing alone. The best writer and the slowest", "chatgpt": "gpt-6.3-astra", "key": "codex-2/auth.json"},
    {"id": "sol", "name": "Sol", "about": "Your other ChatGPT plan, for playing alone. Thinks longer before it writes", "chatgpt": "gpt-6.2-sol", "effort": "medium", "key": "codex-2/auth.json"},
]


def listed(folder: Path) -> list[dict]:
    own = folder / "models.json"
    rows = json.loads(own.read_text(encoding="utf-8")) if own.exists() else DEFAULTS
    return [{**row, "key": folder / row["key"]} if "key" in row else row for row in rows]


def local(row: dict) -> bool:
    return "url" in row and "key" not in row


def starting(folder: Path) -> str | None:
    """The game master new worlds begin with."""
    choice = folder / "master"
    return choice.read_text(encoding="utf-8") if choice.exists() else None


def chosen(folder: Path, named: str | None = None) -> dict:
    """The world's choice, otherwise the one for new worlds. Until someone chooses, the first local one running."""
    rows, named = listed(folder), named or starting(folder)
    return next((row for row in rows if row["id"] == named), None) or next((row for row in rows if local(row) and ready(row)), rows[0])


def choose(folder: Path, name: str) -> None:
    (folder / "master").write_text(name, encoding="utf-8")


def _argv(row: dict) -> list[str]:
    from ai_provider.service import ACCOUNT_CLI_PRESETS
    return row.get("argv") or ACCOUNT_CLI_PRESETS[row["account"]][1]


def ready(row: dict) -> bool:
    if "key" in row:
        return row["key"].exists()
    if "url" not in row:
        return bool(shutil.which(_argv(row)[0]))
    try:
        with urlopen(row["url"] + "/models", timeout=1.5) as answer:
            return answer.status == 200
    except OSError:
        return False


def helper(folder: Path) -> dict:
    """Who designs characters and maps: the Qwen 4 that is running, on Tabik or on Swarmlord, otherwise the game master one has chosen."""
    return next((row for row in DEFAULTS[:2] if ready(row)), None) or chosen(folder)


def writer(folder: Path, now: dict) -> dict | None:
    """Who writes new events while the story is read: this world's game master ``now``. A local model has its hands full with the story, so another one does it for it, if there is one."""
    return next((row for row in listed(folder) if row.get("key") and ready(row)), None) if local(now) else now


def silent(row: dict, problem: OSError) -> str:
    """What the player reads when no answer came. ChatGPT says itself what is wrong, and until when a plan is used up."""
    why = "chatgpt" in row and str(problem) or ("Start it." if local(row) else "Try again.")
    return f"{row['name']} is not answering. {why} You can also choose another game master."


def ahead(row: dict, system: str, page: str) -> None:
    """Let a local model read the page the next question begins with, so that the next answer starts at once."""
    if local(row):
        server, options, page = row["url"].removesuffix("/v1"), row.get("options", {}), page.rstrip()  # Sundance is given no empty lines at the end
        send = lambda path, body: json.load(urlopen(Request(server + path, json.dumps(body).encode(), {"Content-Type": "application/json"}), timeout=60))
        whole = send("/apply-template", {"messages": [{"role": "system", "content": system}, {"role": "user", "content": page}], **options})["prompt"]
        send("/completion", {"prompt": whole[:whole.index(page) + len(page)], "n_predict": 0})


def embed(texts: list[str], patience: float) -> list[list[float]]:
    """What each text means, as a list of numbers of length one."""
    request = Request("http://127.0.0.1:8188/v1/embeddings", json.dumps({"input": texts}).encode(), {"Content-Type": "application/json"})
    with urlopen(request, timeout=patience) as answer:
        return [row["embedding"] for row in json.load(answer)["data"]]


def ask(row: dict, system: str, talk: list[str], on_text=lambda text: None, *, limit: int = 900, heat: float = 0.6, shape: str = "", tells: bool = False) -> str:
    """The model's answer to ``talk`` (what was asked, its answer, what is asked now). ``on_text`` gets the answer so far
    as it arrives, and stops it by returning True. ``shape`` is a grammar that a local model cannot write outside of. ``tells`` if it is a passage of the story."""
    if "chatgpt" in row:
        return chatgpt.ask(row["key"].parent, row["chatgpt"], row.get("effort", "low"), system, talk, on_text)
    if "url" not in row:
        from provider_transport import cli_completion
        text = cli_completion(_argv(row), "\n\n".join([system, *talk]), timeout=240)
        on_text(text)
        return text
    messages = [{"role": "system", "content": system},
                *({"role": "assistant" if turn % 2 else "user", "content": text} for turn, text in enumerate(talk))]
    body = {"model": row["model"], "stream": True, "max_tokens": limit, "temperature": heat, "messages": messages, **row.get("options", {}), **(row.get("prose", {}) if tells else {})}
    headers = {"Content-Type": "application/json"}
    if local(row):
        body["grammar"] = shape
    else:
        headers |= {"Authorization": "Bearer " + row["key"].read_text().strip(), "User-Agent": "story/1.0", **row.get("headers", {})}
    request = Request(row["url"] + "/chat/completions", data=json.dumps(body).encode(), headers=headers)
    if local(row):
        return _written(request, on_text, 240)
    for wait in (6, 6):  # now and then the plan's service sits on a question for a minute, and answers it at once when it is asked again
        try:
            return _written(request, on_text, wait)
        except TimeoutError:
            pass
    return _written(request, on_text, 60)


def _written(request: Request, on_text, wait: float) -> str:
    text = ""
    with urlopen(request, timeout=wait) as answer:
        for line in answer:
            if line.startswith(b"data: {"):
                for choice in json.loads(line[6:]).get("choices", ()):
                    if piece := choice.get("delta", {}).get("content"):
                        text += piece
                        if on_text(text):
                            return text
    return text
