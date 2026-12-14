# OpenClaw and Hermes

One Frame starts a private Linux desktop for a host process. Put the **host and its GUI applications in the same session**. Each launcher invocation creates a separate display and D-Bus session. Sessions inside a single host share that display. Use a separate launcher and upstream sandbox per trust boundary.

The plugins use each host's existing CUA Driver. Keep its normal permissions, approval settings and binary verification. One Frame does not install a driver, start a container or provide a security sandbox.

## Choose a display

Build from the repository root with Nix flakes enabled.

```sh
nix build .#desktop -o result-desktop
nix build .#openclaw -o result-openclaw
nix build .#hermes -o result-hermes
```

- **Native Wayland** uses `result-desktop/bin/oneframe-desktop --native -- COMMAND`. This is the mode to test for drawing savings. Screen copies use wlroots screencopy. Window captures use ext-image-copy-capture. Both release pending callbacks on demand. A client can submit a buffer independently or miss the capture deadline.
- **X11 compatibility** uses `result-desktop/bin/oneframe-desktop -- COMMAND`. This starts rootful Xwayland with MIT cookies, a local Unix socket, Openbox and AT-SPI support. CUA reads X11 pixels directly. The plugin requests a Wayland step before observation. X11 applications may keep drawing internally, so the native CPU results do not carry over.

Run the launcher in the foreground. An already-running gateway will keep its old environment until it is restarted inside the launcher. Existing windows on other displays cannot be imported.

## OpenClaw

Tested with the npm distribution of OpenClaw 2026.12.11 and its bundled CUA SDK 0.37.0. Use the same distribution for the CLI and Gateway worker. The plugin loads that version's bundled extension from its installed path. A host layout change can break this integration.

Run `realpath result-openclaw` and use the printed directory below. Merge these keys into your profile, preserving other entries and allowed plugins. Keep the Nix output link so the store path stays available.

```json
{
  "plugins": {
    "allow": ["oneframe"],
    "load": { "paths": ["/absolute/path/to/result-openclaw"] },
    "entries": {
      "oneframe": { "enabled": true },
      "cua-computer": { "enabled": false }
    }
  },
  "desktop": { "host": { "managed": false } }
}
```

```sh
result-desktop/bin/oneframe-desktop --native -- openclaw plugins inspect oneframe --runtime
result-desktop/bin/oneframe-desktop --native -- openclaw gateway run
```

The two providers register the same commands. Enable only one. The One Frame plugin forwards the stock provider's risk policy, availability checks, execution IDs and frame references. Host tool allowlists and approval requirements still apply.

## Hermes

Install Hermes with its computer-use dependencies and a working CUA binary. Tested with [Hermes f53fea45](https://github.com/NousResearch/hermes-agent/tree/f53fea45ee6e5a74cd44d80b1ee448a0a74877dd) and cua-driver 0.73.1. Install the provider into a fresh profile or an unused plugin directory.

```sh
profile="${HERMES_HOME:-$HOME/.hermes}"
mkdir -p "$profile/plugins"
ln -sT "$(realpath result-hermes/share/hermes/plugins/oneframe)" "$profile/plugins/oneframe"
```

Merge the following into the active profile's `config.yaml`.

```yaml
computer_use:
  backend: oneframe
bot_desktop:
  auto_start: false
```

```sh
result-desktop/bin/oneframe-desktop --native -- hermes
```

Hermes must allow in-process user providers. The provider checks the resolved desktop placement and driver environment. If the desktop belongs to a remote terminal or a separate container, it refuses to act on the gateway host. Start the entire session inside the intended environment. A user provider cannot replace the sandbox's built-in desktop launcher.

For X11 applications, omit `--native`. When CUA reports that background keyboard delivery is unavailable, use foreground delivery after verifying the intended window. An accessibility activation can submit a GTK entry even when a mouse click would only focus it.

## Preview and human control

Add `--vnc preview` or `--vnc takeover` before `--`. The launcher prints a private Unix socket path and exports `ONEFRAME_VNC` to the host. Connect a Unix-socket-capable VNC client. No TCP listener is created. Keep the socket private because local access grants screen access.

Preview is read-only. Takeover rejects new plugin operations while the viewer is connected. Active requests finish before takeover. Reconnect if the first connection is refused during an operation. Disconnecting returns control to the plugin. This gate covers the two desktop adapters only. Other tools such as shell commands run independently.

## Web panels

Both panels support native Wayland through WayVNC. The two hosts use different authentication and control protocols. Run one host per display. A connected viewer can keep capturing frames and increase CPU use. Close the panel when observation is no longer needed.

### OpenClaw Control UI

Merge this block into the OpenClaw profile above. Keep the environment reference literal in the JSON file. The launcher creates an eight-character random VNC password in a private file for each run. Choose an unused loopback port and use the same number in both places.

```json
{
  "desktop": {
    "host": {
      "enabled": true,
      "managed": false,
      "port": 5917,
      "passwordFile": "${ONEFRAME_VNC_PASSWORD_FILE}"
    }
  }
}
```

```sh
nix run .#desktop -- --native --panel openclaw --panel-port 5917 -- openclaw gateway run
```

Open the authenticated Control UI at `/focus/desktop/source/gateway` to watch, or `/focus/desktop/control/source/gateway` for input. Keep the VNC port on loopback. The viewer connects through the gateway. The gateway probes the display before connecting. The loopback bridge offers only VncAuth because the gateway interprets WayVNC's additional Apple authentication option as macOS Screen Sharing. WayVNC verifies the challenge response. This legacy protocol has weak authentication and no transport encryption. Never expose the port outside the host. Without `--panel-port`, read the allocated port from `ONEFRAME_VNC_PORT` when generating a temporary host config.

The desktop is an external source to OpenClaw. Its normal viewer permissions apply. Pause agent work before manual input. This mode does not provide the exclusive lock of `--vnc takeover`.

### Hermes Bot Screen

Use a dedicated local profile. Stop its existing managed desktop before launching One Frame. Set `bot_desktop.auto_start: false`, `bot_desktop.placement: gateway`, and `bot_desktop.geometry: 1280x720` in the profile. Use the same profile for the host and the pane.

```sh
export HERMES_HOME="$HOME/.hermes"
export HERMES_PYTHON="/absolute/path/to/hermes/venv/bin/python"
nix run .#hermes-panel -- gateway run
```

Open **Bot Screen** in Hermes Desktop. **Take over** and **Hand back** use the original viewer lease. The dashboard authenticates viewers with single-use tickets and filters RFB input. One Frame publishes its real launcher PID, start time, Wayland environment and private RFB socket under `$HERMES_HOME/bot-desktop`. It refuses to overwrite an existing registration. Keep this directory private. A local process with access to the Unix socket can bypass the web viewer.

Hermes f53fea45 normally requires DISPLAY and captures thumbnails via Xlib. The [launcher adapter](hermes/wayland.py) wraps status, environment, running-state and thumbnail functions inside the Hermes process. It checks the published sockets and uses grim for JPEG thumbnails. Run the process handling display RPCs through this adapter. Separately launched processes keep upstream behavior. This integration depends on Hermes internals. Launch through One Frame each time. The upstream Start button still launches the stock desktop. Stopping the registered desktop ends the session and its wrapped command.

## Isolated browser actions on Linux

By default the plugin delegates browser actions to CUA. The bundled Linux driver refused some background pointer and download operations in testing. To use the browser path tested in the [38-action suite](../tests/hosts/actions.md), set the One Frame entry to the following and run the host as a non-root user on native Wayland.

```json
{
  "oneframe": {
    "enabled": true,
    "config": { "isolatedChromium": "/absolute/path/to/chromium" }
  }
}
```

Use a trusted Chromium executable. The plugin uses the host's `playwright-core` with the Chromium sandbox enabled. Open a Chromium window in the private display, pass its window reference to `browser_prepare`, then list windows and bind the new window by the title returned by the action. The new browser has a fresh profile and no public debugging port. The plugin never silently retries a rejected CUA action through another driver.

This optional path supports one active page, HTTP(S), `isolated_new`, and `dom_refs_v1` for common controls in the main document. Refresh references after mutations. It does not import cookies, provide named profiles or implement semantic snapshots. Only downloads from the current execution can be attached to a file input. The retained files are limited to 16 files and 16 MiB total. Chromium can write larger temporary downloads before that check. Apply storage and network limits in the upstream sandbox. The plugin closes the browser on execution teardown.

## Native OpenClaw input

The plugin uses CUA for window discovery and accessibility. It matches unique toplevel titles to compositor handles. Refresh the window list after a title change or if two titles collide. The compositor handles focus and pointer events. Use the latest screen frame or a fresh image of the active window. Pointer modifiers, element-targeted pointer operations and background clicks are unsupported on this path. Native pointer operations bypass the CUA recorder. Use the [action matrix](../tests/hosts/actions.md) to check which operations were verified.

## Verification

See the [host test instructions and coverage](../tests/hosts/README.md). The TypeScript `openSession()` and Python `open_session()` helpers remain available for standalone capture. Host registration lives in `plugin.mjs` and `hermes/__init__.py`.
