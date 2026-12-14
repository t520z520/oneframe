# One Frame

One Frame runs a Wayland application on a private display and returns a PNG when you ask for one. It was built for GUI agents that spend seconds between observations. While the agent is busy, the compositor holds frame callbacks and continues to process client requests. Applications that wait for those callbacks can skip drawing intermediate frames.

The useful distinction is whether the application waits. A scrolling terminal can keep reading its input without repainting every line. A 3D application that swaps buffers as fast as possible can still keep the GPU busy.

**Experimental.** Tested on WSL2 with Foot, a GTK progress dialog and glmark2. The compositor uses wlroots 0.18 and Pixman. A client can use hardware acceleration if it can present through shared memory. See the [Weston comparison](benchmarks/README.md) for measurements and limits.

## Monorepo

Run builds and tests from the repository root. Each component has its own Nix output.

| Component | Purpose | Build |
| --- | --- | --- |
| [compositor](compositor/) | C server, Wayland scheduling and PNG encoding | `nix build .#compositor` |
| [runtime](runtime/) | Python session lifecycle, CLI and observation requests | `nix build .#runtime` |
| [OpenClaw adapter](plugins/openclaw/) | TypeScript client for the CLI | `nix build .#openclaw` |
| [Hermes adapter](plugins/hermes/) | Python interface to the same runtime | `nix build .#hermes` |

The [adapters](plugins/README.md) support observation only. Framework registration and input control are pending. The [benchmarks](benchmarks/) and [integration tests](tests/) use the same runtime.

## Try it with Nix

On Linux with flakes enabled, run these commands from the checkout.

```sh
nix build
nix run . -- --help
nix flake check -L
nix develop
make -B test test-plugins
python3 -m benchmarks.experiment
./result/bin/oneframe --width 320 --height 320 --frames 3 --interval 1 -- weston-simple-shm
```

The lock file pins nixpkgs 25.11 for wlroots 0.18.3. The default package includes the Python controller and compositor. The development shell adds Weston, its sample clients and Foot. Force a rebuild with `make -B` when switching toolchains.

One Frame creates a private display socket. Applications retain the permissions of the process that launches them. For isolation, run the compositor and applications together inside the sandbox selected by the agent framework. One Frame does not start containers or require a container runtime.

## Try it on Debian without Nix

On Debian 13 (trixie), including a Debian WSL2 distro, install the build dependencies as root.

```sh
apt-get update
apt-get install -y build-essential pkg-config python3 libwlroots-0.18-dev \
    libwayland-bin wayland-protocols libpng-dev weston
```

As a regular user, run these from the checkout.

```sh
make test
python3 -m benchmarks.experiment
python3 oneframe.py --width 320 --height 320 --frames 3 --interval 1 -- weston-simple-shm
```

Open `frames/0001.png` through `0003.png`. The CLI overwrites matching filenames. Choose another directory with `--output`. The JSON lines report counters and whether any new buffer arrived during each observation.

## Python API

Python 3.10+ and the standard library are sufficient after building the server.

```python
from pathlib import Path
from oneframe import Display

with Display(640, 480) as desktop:
    desktop.launch("weston-simple-shm")
    desktop.wait_mapped(timeout=5)
    png, updated = desktop.observe(timeout=0.1)
    Path("snapshot.png").write_bytes(png)
    print(updated, desktop.stats())
```

- `step(timeout)` releases one batch of pending callbacks on mapped surfaces. If there are no pending callbacks, it returns immediately. Otherwise it waits for the first new buffer anywhere on this display, up to the supplied timeout in seconds. It skips composition.
- `capture()` returns a PNG without issuing callbacks. It reuses the previous PNG if no surface has committed, unmapped or been destroyed since capture.
- `observe(timeout)` calls both. A false update flag means no new buffer was detected during the wait. The PNG still shows the latest available state. The timeout covers waiting for a commit. Encoding takes additional time.
- `stats()` reports mapped surface count, pending callback count, cumulative callbacks sent, buffer commits, successful capture requests, actual PNG encodes and the scene revision. A buffer commit does not guarantee a pixel change.
- Use several steps before capturing for a frame-count-based animation. No virtual clock is supplied. Time-based animations can jump ahead after a long pause.

Each Display has a private runtime directory and one server process. The parent environment, WSLg and other sessions are untouched. Calls are synchronous. Use a single caller per Display. Closing it terminates direct clients launched by the wrapper. The private socket does not sandbox applications.

## Chromium benchmark

See the [Chromium comparison](benchmarks/chromium/README.md) for identical CDP screenshot requests on One Frame, Xvfb and native headless Chromium. It includes a software-only Canvas control and a separate hardware-accelerated headless test.

## Small callback experiment

`benchmarks/experiment.py` runs the same unmodified `weston-simple-shm` animation in two fresh sessions. Both save the PNGs in memory at one-second intervals. The first also pulses between captures. Counts exclude startup. On WSL2 with wlroots 0.18.2 and Weston 14.0.2, one run produced

```text
60 Hz, 3.007s callbacks=180 buffers=180 captures=3 distinct_pngs=3 missed=0
1 Hz, 3.007s callbacks=3 buffers=3 captures=3 distinct_pngs=3 missed=0
```

These rates are requested by the harness. They compare two schedules on One Frame. They do not measure another compositor, energy, GPU usage, or agent accuracy. Different runs may vary. The tests also exercise `weston-simple-damage` with rotating buffer transforms, idle captures, disconnects, timeouts and concurrent displays.

## How it works

The [server](compositor/src/server.c) and [Python controller](runtime/oneframe/__init__.py) communicate over private pipes. Only an explicit capture triggers composition. The C event loop waits for a new buffer or a deadline without polling the client. A changed scene gets a full Pixman redraw and fast lossless PNG encoding. Fast encoding trades larger files for less CPU time.

A step releases callbacks on **all mapped surfaces**. The first buffer commit can come from an unrelated window. Use a single trusted app per display. The update flag confirms a commit during the wait, not that a task is complete. For a clock-driven client that submits on its own, a capture may change even if the flag is false.

## Limits

- [Wayland frame callbacks](https://wayland.freedesktop.org/docs/html/apa.html#protocol-spec-wl_surface-request-frame) are pacing hints. Independent timers, GPU jobs and clients that ignore callbacks can keep running. Clients also draw an initial buffer before observation.
- Clients must connect to One Frame at launch. Another compositor's existing windows cannot be paced this way. An initial buffer is required for `wait_mapped`.
- One output, up to 4096 × 4096, little-endian Linux. No keyboard or pointer injection, XWayland, GPU DMA-BUF import, Vulkan layer or desktop window management. Apps requiring these features may fail to start.
- Native dependencies target the wlroots 0.18 API. Newer releases need a port. Use the Debian environment above when your distro has a different ABI.
