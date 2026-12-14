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

### Hermes provider and takeover

Use a tagged Hermes release that reports version 1.0.4 or later. A source archive without version metadata can report 0.0.0. Run the official checks in the Hermes environment.

```sh
hermes plugins validate --install-deps plugins/hermes/oneframe
result-desktop/bin/oneframe-desktop --native --vnc takeover -- python3 tests/hosts/run.py \
  --hermes-python "$HERMES_PYTHON" --driver "$CUA_BINARY" --takeover
```

This loads the manifest and provider from a temporary profile, compares the four original Hermes function identities before and after registration and capture, rejects mismatched session variables, and checks that a viewer blocks capture and window listing. An aborted RFB handshake must return control to the provider. Omit `--native` to test X11. The ordinary VNC suite tests a completed connection and form submission.

## Results on Linux x86-64 under WSL2

| Test | Result |
| --- | --- |
| OpenClaw 2026.12.11 Gateway worker | Matched the stock provider's 38 advertised actions, feature flags, targets, observation types and delivery modes. |
| Hermes 1.0.4 | Matched public backend method signatures. The real provider loader selected One Frame and the `computer_use` dispatcher returned a multimodal image. |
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

Use a disposable local environment with no account credentials. Set `OF_DEPS` to an absolute directory containing the following npm dependencies. Set `CUA_BINARY` to the absolute path of the Linux CUA Driver. The Hermes interpreter needs dashboard dependencies including FastAPI, uvicorn, websockets and Pillow.

```sh
export OF_DEPS="$(mktemp -d)"
npm install --prefix "$OF_DEPS" --ignore-scripts openclaw@2026.12.11 playwright-core@1.66.0 \
  esbuild@0.28.2 react@19.3.1 react-dom@19.3.1
export HERMES_PYTHON=/path/to/hermes/venv/bin/python
nix build .#desktop -o result-desktop
nix build .#hermes -o result-hermes
export OF_HERMES_PLUGIN="$(realpath result-hermes/share/hermes/plugins/oneframe)"
nix build .#openclaw -o result-openclaw
export OF_PLUGIN="$(realpath result-openclaw)"
export PATH="$PWD/result-desktop/bin:$PATH"
nix build --inputs-from . nixpkgs#chromium -o result-chromium
export OF_CHROMIUM="$PWD/result-chromium/bin/chromium"
nix develop -c bash tests/hosts/panels/run.sh openclaw
nix develop -c bash tests/hosts/panels/run.sh hermes
```

The OpenClaw test starts the actual gateway, loads the packaged Control UI with a temporary token, and opens the gateway's desktop control route.

The [Hermes Chromium test](panels/hermes.mjs) renders the plugin with a minimal Desktop SDK shell. It sends requests through the real Hermes dashboard using FastAPI TestClient and exercises CUA through `computer_use`. It checks authentication, screenshot reuse, read-only preview, exclusive input, handback and resumed capture. It does not launch Electron or test desktop plugin discovery.

Both tests check the native Wayland window PID and focus with DISPLAY unset. The GTK entry must return `v` after browser keyboard input. Temporary profiles are removed on exit.
