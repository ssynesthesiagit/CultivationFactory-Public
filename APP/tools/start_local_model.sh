#!/usr/bin/env bash
# Start a local model the Factory app can actually trust.
#
# Why this exists
# ---------------
# The Factory binds a run to a model identity it can PROVE belongs to the same
# user the app runs as. It reads /proc to match the listening socket's uid to
# its own uid, then digests the exact GGUF and server binary behind it. A model
# served by root (for example from inside a Docker container) can never satisfy
# that, so the app refuses it with DCC_SELECTED_AI_UNAVAILABLE. That is a
# deliberate guarantee, not a bug: nothing local becomes an authority just
# because it is listening on loopback.
#
# The same model served by your own user passes immediately.
#
# Usage
# -----
#   ./start_local_model.sh                 # start the default model, verify it
#   ./start_local_model.sh --status        # report what is usable right now
#   ./start_local_model.sh --stop          # stop the server this script started
#   MODEL=/path/to/other.gguf ALIAS=foo ./start_local_model.sh
#
# Defaults to Qwen3.5-9B Q4_K_M on port 11443, which is inside the port range
# the app scans (11434-11450), so the Factory finds it with "Find running local
# models" and no configuration at all.

set -euo pipefail

MODEL="${MODEL:-/run/media/$(id -un)/Tabik/AI/Models/Qwen3.5-9B-Q4_K_M/Qwen3.5-9B-Q4_K_M.gguf}"
ALIAS="${ALIAS:-qwen3.5-9b-q4km}"
PORT="${PORT:-11443}"
CTX="${CTX:-65536}"
LLAMA_DIR="${LLAMA_DIR:-$HOME/.local/opt/llama.cpp/b10675-rocm}"
LOG="${LOG:-/tmp/tianxia-local-model-$PORT.log}"
PIDFILE="/tmp/tianxia-local-model-$PORT.pid"
FACTORY_URL="${FACTORY_URL:-http://127.0.0.1:8766}"

find_server() {
  for candidate in "$LLAMA_DIR/llama-server" \
                   "$HOME/.local/opt/llama.cpp/b10675/llama-server" \
                   "$HOME/.local/opt/llama.cpp/b10672/llama-server"; do
    [ -x "$candidate" ] && { echo "$candidate"; return 0; }
  done
  command -v llama-server 2>/dev/null && return 0
  return 1
}

port_owner() {
  # Prints "pid uid" for the process listening on $PORT, or nothing.
  local pid
  pid=$(ss -ltnp 2>/dev/null | grep -F ":$PORT " | grep -o 'pid=[0-9]*' | head -1 | cut -d= -f2 || true)
  [ -n "$pid" ] || return 1
  local uid
  uid=$(ps -o uid= -p "$pid" 2>/dev/null | tr -d ' ' || true)
  echo "$pid ${uid:-unknown}"
}

verify_identity() {
  local venv_python="$1"
  "$venv_python" - "$PORT" "$ALIAS" "$APP_DIR" <<'PY' 2>&1
import sys
port, alias = sys.argv[1], sys.argv[2]
sys.path.insert(0, sys.argv[3])
try:
    from ai_provider.identity import derive_provider_identity
    ident = derive_provider_identity(
        "local", alias, endpoint=f"http://127.0.0.1:{port}/v1/chat/completions"
    )
    print("OK " + ident.get("identity_assurance", "?"))
except Exception as exc:
    print("FAIL " + str(exc))
    sys.exit(1)
PY
}

status() {
  echo "Local model status on port $PORT:"
  local owner
  if owner=$(port_owner); then
    set -- $owner
    echo "  listening: pid $1, uid $2  (you are uid $(id -u))"
    if [ "$2" = "$(id -u)" ]; then
      echo "  verdict  : usable by the Factory (owned by your user)"
    else
      echo "  verdict  : NOT usable — served by uid $2, but the app runs as uid $(id -u)."
      echo "             The app will refuse it with DCC_SELECTED_AI_UNAVAILABLE."
    fi
  else
    echo "  listening: nothing on $PORT"
    echo "  verdict  : not running; start it with $0"
  fi
}

if [ "${1:-}" = "--status" ]; then
  status
  exit 0
fi

if [ "${1:-}" = "--stop" ]; then
  if [ -f "$PIDFILE" ]; then
    pid=$(cat "$PIDFILE")
    if kill -0 "$pid" 2>/dev/null; then
      kill -TERM "$pid" && echo "stopped pid $pid"
    else
      echo "pid $pid already gone"
    fi
    rm -f "$PIDFILE"
  else
    echo "no pidfile at $PIDFILE; nothing started by this script is tracked"
  fi
  exit 0
fi

if owner=$(port_owner); then
  set -- $owner
  if [ "$2" = "$(id -u)" ]; then
    echo "Already serving on $PORT as your user (pid $1). Nothing to do."
    status
    exit 0
  fi
  echo "Port $PORT is held by uid $2 (not you)."
  echo "Pick another free port in 11434-11450 and re-run, e.g.: PORT=11446 $0"
  exit 1
fi

[ -f "$MODEL" ] || { echo "Model not found: $MODEL"; exit 1; }
SERVER=$(find_server) || { echo "No llama-server binary found under $LLAMA_DIR"; exit 1; }

echo "Starting $ALIAS on 127.0.0.1:$PORT as $(id -un) (uid $(id -u))"
echo "  server: $SERVER"
echo "  model : $MODEL"
echo "  log   : $LOG"

setsid nohup "$SERVER" \
  --model "$MODEL" --alias "$ALIAS" \
  --host 127.0.0.1 --port "$PORT" \
  --ctx-size "$CTX" --parallel 1 --gpu-layers 99 --flash-attn on \
  --cache-type-k q8_0 --cache-type-v q8_0 --batch-size 256 --ubatch-size 128 \
  --threads 8 --threads-batch 8 --jinja --reasoning on --reasoning-budget -1 \
  --n-predict -1 --no-context-shift --reasoning-format deepseek --no-mmproj \
  >"$LOG" 2>&1 < /dev/null &
echo $! > "$PIDFILE"

echo -n "waiting for it to load"
for _ in $(seq 1 90); do
  if curl -sf "http://127.0.0.1:$PORT/v1/models" >/dev/null 2>&1; then
    echo " — up."
    break
  fi
  echo -n "."
  sleep 2
done

APP_DIR="$(cd "$(dirname "$0")/.." && pwd)"
VENV_PYTHON="${VENV_PYTHON:-$(cd "$APP_DIR/.." && pwd)/.venv/bin/python}"
if [ -x "$VENV_PYTHON" ]; then
  echo "Checking the Factory can prove this model's identity:"
  result=$(verify_identity "$VENV_PYTHON" || true)
  echo "  $result"
  case "$result" in
    OK*) echo "  => the app can use it. In the builder: Find running local models -> Use this AI." ;;
    *)   echo "  => the app will NOT accept it. Send me this output." ;;
  esac
fi

echo
status
echo
echo "Factory UI: $FACTORY_URL  (builder -> step 3 -> Find running local models)"
