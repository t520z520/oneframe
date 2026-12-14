#!/usr/bin/env bash
# Run only against an isolated, disposable profile.
set -euo pipefail
cd "$(dirname "$0")"
: "${OF_DEPS:?directory containing node_modules}" "${OF_CHROMIUM:?Chromium executable}"
if [[ ${1:-} != --inside ]]; then
    export HOME
    HOME=$(mktemp -d)
    trap 'rm -rf -- "$HOME"' EXIT
    export GSETTINGS_BACKEND=memory HERMES_HOME="$HOME/hermes"
    mkdir -m 700 "$HERMES_HOME"
    printf 'bot_desktop:\n  geometry: 1280x720\n  auto_start: false\n' > "$HERMES_HOME/config.yaml"
    case "${1:-}" in
      openclaw)
        : "${OF_PLUGIN:?path to the One Frame OpenClaw plugin}"
        oneframe-desktop --native --panel openclaw -- bash "$PWD/run.sh" --inside openclaw ;;
      hermes)
        : "${HERMES_PYTHON:?Hermes Python}" "${CUA_BINARY:?CUA Driver}"
        export HERMES_CUA_DRIVER_CMD="$CUA_BINARY" CUA_DRIVER_RS_TELEMETRY_ENABLED=0
        export HERMES_INTERACTIVE=0
        mkdir "$HERMES_HOME/plugins"
        cp -R "${OF_HERMES_PLUGIN:-../../../plugins/hermes/oneframe}" "$HERMES_HOME/plugins/oneframe"
        cat > "$HERMES_HOME/config.yaml" <<'YAML'
bot_desktop:
  auto_start: false
  placement: gateway
plugins:
  enabled: [oneframe]
  isolation: in_process
computer_use:
  backend: oneframe
terminal:
  backend: local
agent:
  image_input_mode: native
model:
  default: gpt-4o
  provider: openai
YAML
        oneframe-desktop --native --panel hermes -- bash "$PWD/run.sh" --inside hermes ;;
      *) echo "Usage: run.sh openclaw|hermes" >&2; exit 2 ;;
    esac
    exit 0
fi
: "${ONEFRAME_CONTROL:?no private display}"
yad --entry --width=480 --height=200 --title=PanelTest >"$HOME/proof" &
pid=$!
sleep 1
grim - >/dev/null
test -z "${DISPLAY:-}"
python3 - "$pid" <<'PY'
import os,json,socket,sys
with socket.socket(socket.AF_UNIX) as s:
    s.connect(os.environ["ONEFRAME_CONTROL"])
    s.sendall(b'i')
    view,=[v for v in json.load(s.makefile())["views"] if v["active"]]
    assert view["pid"]==int(sys.argv[1]) and bytes.fromhex(view["titleHex"])==b"PanelTest",view
PY
if [[ $2 = openclaw ]]; then
    node openclaw.mjs
else
    "$HERMES_PYTHON" hermes_panel.py "$PWD/hermes.mjs"
fi
for _ in {1..50}; do
    kill -0 "$pid" 2>/dev/null || break
    sleep .1
done
if kill -0 "$pid" 2>/dev/null; then
    echo "No submission" >&2
    exit 1
fi
wait "$pid"
test "$(cat "$HOME/proof")" = v
echo "$2 input verified"
