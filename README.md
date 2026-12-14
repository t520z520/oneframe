# One Frame

One Frame is a headless Wayland compositor for Linux. It runs an application on a private display and lets you request a PNG whenever you need one.

For example, a GUI agent might spend five seconds deciding what to do next. During that time, One Frame holds back [Wayland frame callbacks](https://wayland.freedesktop.org/docs/html/apa.html#protocol-spec-wl_surface-request-frame). Applications that wait for those callbacks can skip drawing intermediate frames.

**Experimental.** One Frame can launch applications and capture their windows. It cannot send keyboard or mouse input, attach to existing windows, or run X11 clients.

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

## When does it help?

The biggest savings come from applications that would otherwise redraw between screenshots. On a single-vCPU VPS, a scrolling Foot terminal used **2.52% of one core with One Frame and 16.23% with Weston**. The measurement includes the application, compositor and capture tools. Both setups returned one 800 × 600 PNG per second.

An idle window may already cost almost nothing to draw. Timers, video decoding and GPU work can also continue independently of frame callbacks. A screenshot request waits up to 100 ms by default for a new buffer when callbacks are pending, then captures the latest available image. It can return the same image twice.

See the [Weston test setup and raw results](benchmarks/README.md#single-core-vps) and the [Chromium comparison with Xvfb and headless mode](benchmarks/chromium/README.md).

## Running applications safely

A private display separates windows. Applications still have the permissions of the user who launches them. For untrusted workloads, run One Frame and the application together inside your sandbox.

## Development

Run `nix flake check -L` to test the compositor, CLI and adapters. See the [build guide](docs/build.md) for individual packages and local development.
