"""Loopback-only d1 service. Start explicitly on the model host; no game imports."""
import argparse
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import time

MAX_BODY = 65536
INSTRUCTIONS = ("Choose the offered combat plan, follow-up, or reaction that best helps this fighter's team. "
                "Use only what the fighter perceives. Respect costs and fighting style. "
                "Turn plans end the turn; follow-ups and reactions resolve the current trigger. "
                "The table rechecks every action.")


def decide(model, payload):
    if not isinstance(payload, dict) or set(payload) != {"state", "options"}:
        raise ValueError("Expected state and options.")
    state, options = payload["state"], payload["options"]
    if (not isinstance(state, str) or not isinstance(options, dict) or not 1 <= len(options) <= 12
            or any(not isinstance(k, str) or not k or len(k) > 80
                   or not isinstance(v, str) or not v for k, v in options.items())):
        raise ValueError("Expected text state and one to twelve named text options.")
    questions = {"action": {"type": "choice", "instructions": INSTRUCTIONS, "criteria": options}}
    started = time.perf_counter()
    answer = model.system_one(state, questions)["answers"]["action"]
    return {"choice": answer["choice"], "confidence": float(answer["confidence"]),
            "probabilities": {k: float(v) for k, v in answer["probabilities"].items()},
            "ms": (time.perf_counter() - started) * 1000}


def handler_for(model):
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            self.connection.settimeout(10)
            if self.path != "/decide":
                self.send_error(404)
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= MAX_BODY:
                    raise ValueError("Body size out of range.")
                payload = json.loads(self.rfile.read(length))
                reply = decide(model, payload)
                body = json.dumps(reply, allow_nan=False).encode()
            except (ValueError, KeyError, TypeError):
                self.send_error(400, "Invalid decision request or model answer")
                return
            except Exception:
                self.send_error(503, "Decision model unavailable")
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass  # A timed-out seat already used its built-in fallback.

        def log_message(self, *args):
            pass  # Do not retain perceptions or request contents on the model host.
    return Handler


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True)
    parser.add_argument("--port", type=int, default=11450)
    args = parser.parse_args()
    import torch
    from transformers import AutoModel
    model = AutoModel.from_pretrained(args.model, trust_remote_code=True,
                                     dtype=torch.float16).to("cuda").eval()
    # Disable gradients for every synchronous inference in the serving thread.
    with torch.inference_mode(), HTTPServer(("127.0.0.1", args.port), handler_for(model)) as server:
        print(f"d1 ready on 127.0.0.1:{args.port}", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
