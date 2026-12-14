# One Frame for Hermes

One Frame lets a GUI agent use a private Linux desktop. Applications that wait
for Wayland frame callbacks can stop drawing between screenshots. This provider
uses the existing Hermes `computer_use` tool, approval flow and CUA Driver. It
registers no new tools and never starts a display when imported.

## Setup

Use Hermes 1.0.4 or newer with computer use installed, a working Linux CUA
Driver, and a dedicated local profile. The provider needs in-process execution.
It cannot run under `plugins.isolation: host`. Keep your existing approval policy.
Install the provider directory as `$HERMES_HOME/plugins/oneframe` using the
[One Frame installation instructions](https://github.com/t520z520/oneframe/tree/main/plugins#hermes).
The launcher is installed separately.

Stop that profile's managed desktop and merge these settings into its config.yaml.

```yaml
plugins:
  enabled: [oneframe]
  isolation: in_process
computer_use:
  backend: oneframe
bot_desktop:
  auto_start: false
  placement: gateway
```

With Nix flakes enabled, start a new session inside the intended sandbox.

```sh
nix run github:t520z520/oneframe#desktop -- --native -- hermes
```

Start GUI applications inside that session. For older X11 applications omit
`--native`. The plugin rejects terminal/sandbox placement on a different host.
If the agent needs a sandbox, run the launcher, Hermes and its apps together
inside it. Stop the launcher to end the session.

## Preview and control

Add `--vnc preview` or `--vnc takeover` before the second `--` to enable a
local viewer. Use the private Unix socket printed by the launcher. Preview is
read-only. During takeover, agent desktop operations are refused until the
viewer disconnects. Neither mode patches Hermes or requires Bot Screen.
For the optional Hermes Desktop panel, set `HERMES_HOME` to an absolute
profile path, use `--native --panel hermes` and enable One Frame in Desktop.
[Panel setup](https://github.com/t520z520/oneframe/tree/main/plugins#hermes-desktop)
covers the gateway launcher and permissions. Agent View reuses the latest
provider screenshot. Live Preview and Take Over request new images. The
authenticated dashboard route `/api/plugins/oneframe/screen` forwards these
requests and manual input to `$HERMES_HOME/oneframe/panel.sock`. Anyone
with this dashboard access can view or control the shared desktop. Hand Back
clears cached images. Lost control connections expire after ten seconds.

## Access and compatibility

- The provider reads display and launcher environment variables, checks the
  current desktop placement and driver environment, and contacts the private
  One Frame control socket for each operation. The launcher supplies these
  variables. There are no user-supplied secrets or environment settings.
- Hermes starts its normal CUA Driver. It can read screen contents, window
  titles and accessibility data, focus applications and send keyboard and
  pointer input. Driver installation, update checks, recording and telemetry
  follow the host and driver settings. The plugin has no downloads, network
  client, background service, credential store or automatic updates.
- The separate launcher runs a compositor and D-Bus session. Optional viewers
  run WayVNC or x11vnc. Native pacing can preload One Frame's EGL shim and
  set Mesa presentation options for child processes. Use `--no-pacing` to
  disable these overrides. X11 compatibility starts Xwayland and Openbox.
- Anyone with access to the viewer socket can view the desktop and, in
  takeover mode, control it. Keep the runtime directory private. All sessions
  in one host share the same screen. The lease does not restrict shell tools.
- Registration uses `ctx.register_computer_use_provider`. The provider subclasses
  Hermes's CUA backend to preserve target tracking, permissions and transport.
  Hermes flags the backend, driver availability, driver environment, and placement
  imports as private. These dependencies may change across
  releases. The provider never replaces Hermes functions or replaces Bot Screen.
