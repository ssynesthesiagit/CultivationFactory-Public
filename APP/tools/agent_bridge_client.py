#!/usr/bin/env python3
"""Agent bridge client: answer one Foundry authoring request with any agent.

Stdlib only.  The tool never calls a model itself: it reads a pending request
from the running Foundry app, renders exactly what a model would have received,
and posts back the JSON your own harness produced.

    # what is waiting?
    python APP/tools/agent_bridge_client.py list
    python APP/tools/agent_bridge_client.py list --state PENDING

    # fetch one request and write request.json / prompt.md / schema.json
    python APP/tools/agent_bridge_client.py show <request_id> --out DIR

    # hand back your answer (validated by the app against the same schema)
    python APP/tools/agent_bridge_client.py answer <request_id> \
        --file DIR/response.json --agent-id luna --model claude-sonnet-4.5

    # decline one step
    python APP/tools/agent_bridge_client.py reject <request_id> --reason "..."

    # poll forever, printing new ids and writing their files
    python APP/tools/agent_bridge_client.py watch --out DIR

Every command talks to the loopback app only (default http://127.0.0.1:8766).
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

DEFAULT_BASE = "http://127.0.0.1:8766"
DEFAULT_WATCH_INTERVAL = 5.0
REQUEST_TIMEOUT_SECONDS = 60


class BridgeError(RuntimeError):
    """One bounded client-side failure with the server's own code."""

    def __init__(self, message: str, *, status: int | None = None, code: str | None = None, details=None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.details = details


def _raw_call(base: str, method: str, path: str, body: dict | None = None, token: str | None = None) -> dict:
    url = base.rstrip("/") + path
    payload = None
    headers = {"Accept": "application/json"}
    if token:
        # Loopback session token for mutating requests.  It is held only in
        # this process's memory and never printed, logged, or written to disk.
        headers["x-foundry-token"] = token
    if body is not None:
        payload = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=payload, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
            raw = response.read()
    except urllib.error.HTTPError as error:
        raw = error.read()
        try:
            document = json.loads(raw.decode("utf-8"))
            detail = document.get("error") or document.get("detail") or document
        except (UnicodeDecodeError, ValueError):
            detail = {"message": raw[:400].decode("utf-8", "replace")}
        if isinstance(detail, dict):
            raise BridgeError(
                str(detail.get("message") or detail),
                status=error.code,
                code=detail.get("code"),
                details=detail.get("details"),
            ) from None
        raise BridgeError(str(detail), status=error.code) from None
    except urllib.error.URLError as error:
        raise BridgeError(f"{url} is unreachable: {error.reason}") from None
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as error:
        raise BridgeError(f"{url} returned non-JSON content: {type(error).__name__}") from None


# The local session token is per-process state; it is never echoed, stored, or
# passed to another host.
_SESSION_TOKEN: str | None = None


def session_token(base: str, *, refresh: bool = False) -> str:
    """Read the loopback session token the app requires for mutations."""

    global _SESSION_TOKEN
    if _SESSION_TOKEN is None or refresh:
        document = _raw_call(base, "GET", "/api/session")
        token = document.get("token") if isinstance(document, dict) else None
        if not isinstance(token, str) or not token:
            raise BridgeError("The app did not return a local session token.")
        _SESSION_TOKEN = token
    return _SESSION_TOKEN


def call(base: str, method: str, path: str, body: dict | None = None) -> dict:
    """Call one bridge route, supplying the loopback token for mutations."""

    mutating = method.upper() in {"POST", "PUT", "PATCH", "DELETE"}
    if not mutating:
        return _raw_call(base, method, path, body)
    try:
        return _raw_call(base, method, path, body, token=session_token(base))
    except BridgeError as error:
        if error.code != "CSRF_TOKEN_REQUIRED":
            raise
        # The app restarted or rotated its token; read the current one once.
        return _raw_call(base, method, path, body, token=session_token(base, refresh=True))


def render_prompt(document: dict) -> str:
    """Render the request's messages exactly as the model would see them."""

    request_json = document.get("request_json") or {}
    lines = [
        f"# Agent bridge request {document.get('request_id')}",
        "",
        f"- state: {document.get('state')}",
        f"- prompt_id: {document.get('prompt_id')}",
        f"- purpose: {document.get('purpose')}",
        f"- schema_name: {document.get('schema_name')}",
        f"- model label: {request_json.get('model')}",
        f"- max_tokens: {request_json.get('max_tokens')}",
        f"- request_sha256: {document.get('request_sha256')}",
        "",
        "The app validates your answer against the same JSON schema a configured",
        "provider answer must satisfy. Answer with one JSON object only.",
        "",
    ]
    for message in request_json.get("messages") or []:
        role = message.get("role") if isinstance(message, dict) else None
        content = message.get("content") if isinstance(message, dict) else None
        lines.extend([f"## {role or 'message'}", "", str(content or ""), ""])
    response_format = request_json.get("response_format")
    if isinstance(response_format, dict):
        schema = (response_format.get("json_schema") or {}).get("schema")
        if schema is not None:
            lines.extend(
                [
                    "## response schema",
                    "",
                    "```json",
                    json.dumps(schema, indent=2, sort_keys=True),
                    "```",
                    "",
                ]
            )
    return "\n".join(lines)


def write_request(document: dict, out_dir: Path) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    request_json = document.get("request_json") or {}
    schema = document.get("schema")
    paths = {}
    for name, value in (
        ("request.json", request_json),
        ("schema.json", schema if schema is not None else {}),
    ):
        target = out_dir / name
        target.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        paths[name] = str(target)
    prompt_path = out_dir / "prompt.md"
    prompt_path.write_text(render_prompt(document), encoding="utf-8")
    paths["prompt.md"] = str(prompt_path)
    meta_path = out_dir / "meta.json"
    meta_path.write_text(
        json.dumps({key: value for key, value in document.items() if key not in {"request_json", "schema"}}, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    paths["meta.json"] = str(meta_path)
    return paths


def summary_line(row: dict) -> str:
    return (
        f"{row.get('request_id')}  {row.get('state'):<9} {row.get('prompt_id')}  "
        f"{row.get('project_id') or '-'}  {row.get('created_at')}  "
        f"agent={row.get('agent_id') or '-'}"
    )


def command_list(args: argparse.Namespace) -> int:
    query = f"?state={args.state}" if args.state else ""
    document = call(args.base, "GET", f"/api/ai-provider/agent/requests{query}")
    rows = document.get("requests") or []
    counts = document.get("counts") or {}
    print(f"counts: " + ", ".join(f"{key}={value}" for key, value in sorted(counts.items())))
    for row in rows:
        print(summary_line(row))
    if not rows:
        print("(no requests)")
    return 0


def command_show(args: argparse.Namespace) -> int:
    document = call(args.base, "GET", f"/api/ai-provider/agent/requests/{args.request_id}")
    print(summary_line(document))
    if args.out:
        paths = write_request(document, Path(args.out))
        for name, path in sorted(paths.items()):
            print(f"wrote {path}")
    else:
        print(json.dumps(document, indent=2, sort_keys=True))
    return 0


def command_answer(args: argparse.Namespace) -> int:
    response_text = Path(args.file).read_text(encoding="utf-8")
    document = call(args.base, "GET", f"/api/ai-provider/agent/requests/{args.request_id}")
    body = {
        "agent_id": args.agent_id,
        "agent_model": args.model,
        "request_sha256": args.request_sha256 or document.get("request_sha256"),
        "response_text": response_text,
    }
    result = call(args.base, "POST", f"/api/ai-provider/agent/requests/{args.request_id}/answer", body)
    print(
        f"answered {args.request_id}: state={result.get('state')} "
        f"agent={result.get('agent_id')} model={result.get('agent_model')} "
        f"response_sha256={result.get('response_sha256')}"
    )
    return 0


def command_reject(args: argparse.Namespace) -> int:
    result = call(
        args.base,
        "POST",
        f"/api/ai-provider/agent/requests/{args.request_id}/reject",
        {"agent_id": args.agent_id, "reason": args.reason},
    )
    print(f"rejected {args.request_id}: state={result.get('state')} reason={args.reason}")
    return 0


def command_watch(args: argparse.Namespace) -> int:
    seen: set[str] = set()
    out_dir = Path(args.out) if args.out else None
    state = args.state or "PENDING"
    print(f"watching {args.base} for {state} requests every {args.interval}s (Ctrl-C to stop)")
    while True:
        try:
            document = call(args.base, "GET", f"/api/ai-provider/agent/requests?state={state}")
            for row in document.get("requests") or []:
                request_id = str(row.get("request_id"))
                if request_id in seen:
                    continue
                seen.add(request_id)
                if args.once_per_state and row.get("state") != state:
                    continue
                print(summary_line(row), flush=True)
                if out_dir is not None:
                    full = call(args.base, "GET", f"/api/ai-provider/agent/requests/{request_id}")
                    paths = write_request(full, out_dir / request_id)
                    print(f"  wrote {paths['prompt.md']}", flush=True)
        except BridgeError as error:
            print(f"watch: {error}", file=sys.stderr, flush=True)
        time.sleep(max(0.5, float(args.interval)))
        if args.count is not None:
            args.count -= 1
            if args.count <= 0:
                return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base", default=DEFAULT_BASE, help=f"loopback app base URL (default {DEFAULT_BASE})")
    subparsers = parser.add_subparsers(dest="command", required=True)

    listing = subparsers.add_parser("list", help="list agent requests (summaries only)")
    listing.add_argument("--state", default=None, help="PENDING|CLAIMED|ANSWERED|CONSUMED|REJECTED|EXPIRED")
    listing.set_defaults(handler=command_list)

    show = subparsers.add_parser("show", help="show one request and optionally write its files")
    show.add_argument("request_id")
    show.add_argument("--out", default=None, help="directory for request.json, prompt.md, schema.json")
    show.set_defaults(handler=command_show)

    answer = subparsers.add_parser("answer", help="post one JSON answer for a request")
    answer.add_argument("request_id")
    answer.add_argument("--file", required=True, help="file containing one JSON object")
    answer.add_argument("--agent-id", required=True)
    answer.add_argument("--model", required=True, help="the model your harness used")
    answer.add_argument("--request-sha256", default=None, help="override the request hash the answer is bound to")
    answer.set_defaults(handler=command_answer)

    reject = subparsers.add_parser("reject", help="decline one request")
    reject.add_argument("request_id")
    reject.add_argument("--agent-id", required=True)
    reject.add_argument("--reason", required=True)
    reject.set_defaults(handler=command_reject)

    watch = subparsers.add_parser("watch", help="poll for new requests and write their files")
    watch.add_argument("--out", default=None, help="directory to write each new request into")
    watch.add_argument("--state", default="PENDING")
    watch.add_argument("--interval", type=float, default=DEFAULT_WATCH_INTERVAL)
    watch.add_argument("--count", type=int, default=None, help="stop after this many polls")
    watch.add_argument("--once-per-state", action="store_true")
    watch.set_defaults(handler=command_watch)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.handler(args))
    except BridgeError as error:
        suffix = f" [{error.code}]" if error.code else ""
        print(f"error{suffix}: {error}", file=sys.stderr)
        if error.details:
            print(json.dumps(error.details, indent=2, sort_keys=True), file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
