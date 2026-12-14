# One Frame

One Frame is a headless Wayland compositor for Linux. It runs an application on a private display and lets you request a PNG whenever you need one.

For example, a GUI agent might spend five seconds deciding what to do next. During that time, One Frame holds back [Wayland frame callbacks](https://wayland.freedesktop.org/docs/html/apa.html#protocol-spec-wl_surface-request-frame). Applications that wait for those callbacks can skip drawing intermediate frames.

**Experimental.** [OpenClaw and Hermes plugins](plugins/README.md) support desktop observation and input through CUA Driver. Start applications inside the new session. One Frame cannot take over windows already running on another desktop.

## Take your first screenshot

From the repository root on Linux with Nix flakes enabled, run the bundled demo with a moving pattern. No GPU or desktop session is required.

```sh
nix shell . .#test-clients -c oneframe --width 320 --height 320 --frames 1 -- weston-simple-shm
```

Open `frames/0001.png`. The process exits after saving the image. Use `--output DIR` to choose another directory. Existing files with matching names are overwritten.

For your own application, put its launch command after `--`. This example takes three screenshots two seconds apart.

```sh
nix run . -- --frames 3 --interval 2 -- your-wayland-app
```

[Build without Nix](docs/build.md#debian-13-without-nix) · [Python API](docs/api.md) · [OpenClaw and Hermes adapter status](plugins/README.md)

## Run an agent desktop

After [configuring the plugin](plugins/README.md), start the host inside a private session.

```sh
nix run .#desktop -- --native -- hermes
nix run .#desktop -- --native -- openclaw gateway run
```

Native clients get [EGL and Mesa frame pacing](docs/api.md#client-frame-pacing) by default. Add `--no-pacing` before `--` to leave the application graphics settings alone. See the [paired hardware runs](benchmarks/README.md#integrated-native-runtime).

Choose one host per session. Omit `--native` for X11 applications using Xwayland and Openbox. Add `--vnc preview` for a read-only local viewer. Add `--vnc takeover` instead for manual control. Both VNC modes leave the host unchanged. The [web panel launchers](plugins/README.md#web-panels) support OpenClaw Control UI and a dedicated One Frame panel in Hermes Desktop. Its Agent View shows the last agent screenshot without requesting another frame. See the [38-action test matrix](tests/hosts/actions.md) for the tested Linux configuration and known limitations.

## When does it help?

The biggest savings come from applications that would otherwise redraw between screenshots. On a single-vCPU VPS, a scrolling Foot terminal used **2.52% of one core with One Frame and 16.23% with Weston**. The measurement includes the application, compositor and capture tools. Both setups returned one 800 × 600 PNG per second.

On [WSL2 with software-rendered Chromium](benchmarks/chromium/README.md#native-wayland-on-wsl2), an animated page captured once per second used **3.09% of one core with One Frame and 17.76% with Weston**. Keeping a WayVNC preview connected raised One Frame to 12.93%. Median capture latency without preview rose from 62 ms on Weston to 93 ms on One Frame.

An idle window may already cost almost nothing to draw. Timers, video decoding and GPU work can also continue independently of frame callbacks. The Python controller waits up to 100 ms by default for a new buffer when callbacks are pending, then captures the latest available image. It can return the same image twice.

See the [Weston test setup and raw results](benchmarks/README.md#single-core-vps) and the [Chromium comparison with Xvfb and headless mode](benchmarks/chromium/README.md).

## Running applications safely

The display exposes input, clipboard and capture protocols to all connected clients. Only run mutually trusted clients together. Applications still have the permissions of the user who launches them. For untrusted workloads, run One Frame and the application together inside your sandbox.

## Development

Run `nix flake check -L` to test the compositor, CLI and adapters. See the [build guide](docs/build.md) for individual packages and local development.

## License

[MIT](LICENSE)
