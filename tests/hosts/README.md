# Desktop integration tests

Run from the repository root. `nix flake check -L` builds the compositor and both packages, runs the native client tests, and tests VNC preview and takeover on both display backends. It does not download the two agent frameworks.

For the host tests, supply the directory of an installed OpenClaw npm package, a Python interpreter with Hermes and its computer-use extra installed, and a CUA Driver executable. Use absolute paths. The harness creates temporary profiles, starts a local GTK entry dialog and installs the working-tree plugins in those profiles. It forwards no model keys. The Hermes test profile selects native image delivery locally. No inference is requested.

```sh
nix build .#desktop -o result-desktop
nix develop
export OPENCLAW_PACKAGE=/path/to/node_modules/openclaw
export HERMES_PYTHON=/path/to/hermes/venv/bin/python
export CUA_BINARY=/path/to/cua-driver
result-desktop/bin/oneframe-desktop --native -- python3 tests/hosts/run.py \
  --openclaw "$OPENCLAW_PACKAGE" --hermes-python "$HERMES_PYTHON" --driver "$CUA_BINARY"
```

Omit `--native` to repeat on X11. Pass only the arguments for the framework you want to test. Add `--input` on X11 to submit the test form. This checks the focused PID before typing. The Hermes input test requires an interactive terminal and asks for individual approval. The OpenClaw worker test talks to the desktop worker directly and must run on a disposable private display.

## Results on Linux x86-64 under WSL2

| Test | Result |
| --- | --- |
| OpenClaw 2026.12.11 Gateway worker | Matched the stock provider's 38 advertised actions, feature flags, targets, observation types and delivery modes. |
| Hermes f53fea45 | Matched public backend method signatures. The real provider loader selected One Frame and the `computer_use` dispatcher returned a multimodal image. |
| Native Wayland and X11 | Both hosts listed the GTK window and captured it. OpenClaw also queried the accessibility tree, cursor, applications, recording state and window state. |
| X11 input | Yad submitted `OPENCLAW` and `HERMES`. The Hermes test used AT-SPI text input and foreground Return. A separate click on the GTK entry activated it and closed the dialog. |
| OpenClaw trajectory | Recorded text input, replayed it and checked both insertions in GTK. Video file contents were not validated. |
| Native clients | Foot, grim, wtype, wlrctl and wl-clipboard exercised input, focus switching, clipboard transfer, window close and screenshots. |
| VNC | Read 1280 × 720 raw frames on both backends. Preview rejected keyboard input. Takeover accepted a test form submission, blocked plugin leases and restored them after disconnect. |

## All 38 Linux actions

Run as a non-root user on a disposable Linux host with Chromium sandbox support. Use an installed OpenClaw package readable by this account. The Nix wrapper supplies the GTK fixture, Chromium, Node.js and the One Frame plugin.

```sh
nix run .#action-tests -- "$OPENCLAW_PACKAGE"
```

[See the per-action results](actions.md). The suite starts a native Wayland display without Xwayland and an HTTP fixture bound to loopback. The app lifecycle test copies Yad under a unique name and checks the target executable before closing the test window. The optional browser adapter uses the Playwright dependency resolved from OpenClaw.

## Web panels

Use a disposable local environment with no account credentials. Set `OF_DEPS` to an absolute directory containing the following npm dependencies, and `OF_HERMES_SRC` to the original Hermes component directory. The Hermes interpreter needs dashboard dependencies including FastAPI, uvicorn, websockets and Pillow.

```sh
export OF_DEPS="$(mktemp -d)"
npm install --prefix "$OF_DEPS" --ignore-scripts openclaw@2026.12.11 playwright-core@1.66.0 \
  esbuild@0.28.2 react@19.3.1 react-dom@19.3.1 nanostores@1.5.5 @nanostores/react@2.0.1 @novnc/novnc@1.7.0
export OF_HERMES_SRC=/path/to/hermes-agent/apps/desktop/src/plugins/hermes-bots
export HERMES_PYTHON=/path/to/hermes/venv/bin/python
nix build .#desktop -o result-desktop
nix build .#hermes-panel -o result-hermes-panel
nix build .#openclaw -o result-openclaw
export OF_PLUGIN="$(realpath result-openclaw)"
export PATH="$PWD/result-desktop/bin:$PWD/result-hermes-panel/bin:$PATH"
nix build --inputs-from . nixpkgs#chromium -o result-chromium
export OF_CHROMIUM="$PWD/result-chromium/bin/chromium"
nix develop -c bash tests/hosts/panels/run.sh openclaw
nix develop -c bash tests/hosts/panels/run.sh hermes
```

The OpenClaw test starts the actual gateway, loads the packaged Control UI with a temporary token, and opens the gateway's desktop control route. The Hermes test mounts upstream BotScreenPane, screen-state and screen-connection using a small [test shell](panels/sdk.jsx) in Chromium. It connects the pane to real display RPC handlers, single-use tickets, a local dashboard WebSocket router and the viewer lease. The shell supplies profile routing, UI primitives and translation keys. It does not run the whole Electron application.

Both tests checked the native Wayland client PID and focus with DISPLAY unset, saw the fixture on a 1280 × 720 canvas, typed v and pressed Enter through the viewer. Yad returned v. Hermes also returned a JPEG thumbnail and completed Take over and Hand back. The tests use temporary profiles and shut down the wrapped process on exit.
