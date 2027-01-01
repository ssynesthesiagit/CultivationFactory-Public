from __future__ import annotations

import argparse
import gc
import json
import os
import socket
import webbrowser
from pathlib import Path

import uvicorn

from app.api import create_app
from app.core import FoundryError, Settings
from product_bootstrap import ProductBootstrapService

gc.set_threshold(100_000)  # nearly nothing a fight drops needs the garbage collector: looked for rarely, not in the middle of every move


def listen(port: int) -> socket.socket:
    """The open port. The service hands it to systemd, which keeps it while the game restarts: a click in between waits."""
    if os.environ.get("LISTEN_FDS"):
        return socket.socket(fileno=3)
    sock = socket.create_server(("127.0.0.1", port))
    if "NOTIFY_SOCKET" in os.environ:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as systemd:
            systemd.connect(os.environ["NOTIFY_SOCKET"])
            socket.send_fds(systemd, [b"FDSTORE=1"], [sock.fileno()])
    return sock


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the Tianxia Factory clean-root Linux/source product.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--data-dir", "--data-root", dest="data_dir", type=Path)
    parser.add_argument("--open-browser", action="store_true", help="Open the local URL after bootstrap.")
    parser.add_argument("--bootstrap-report", type=Path, help="Optional path for the typed bootstrap report.")
    args = parser.parse_args()
    if args.host != "127.0.0.1":
        parser.error("Tianxia Factory binds only to 127.0.0.1")

    settings = Settings.from_env(data_dir=args.data_dir)
    try:
        bootstrap = ProductBootstrapService(settings).run()
    except FoundryError as exc:
        parser.exit(2, f"Bootstrap blocked [{exc.code}]: {exc.message}\n")
    if args.bootstrap_report:
        args.bootstrap_report.parent.mkdir(parents=True, exist_ok=True)
        args.bootstrap_report.write_text(json.dumps(bootstrap, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    app = create_app(settings)
    sock = listen(args.port)
    url = f"http://127.0.0.1:{sock.getsockname()[1]}/"
    print(f"Tianxia Factory is ready at {url}", flush=True)
    print(f"Writable data root: {settings.data_dir}", flush=True)
    if args.open_browser:
        webbrowser.open(url)
    uvicorn.Server(uvicorn.Config(app, log_level="info")).run(sockets=[sock])


if __name__ == "__main__":
    main()
